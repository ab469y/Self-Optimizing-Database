"""Recommend indexes from planner cost, using HypoPG when it is installed.

HypoPG estimates an index without writing it. When the extension is missing,
the same before/after cost is measured with a real index that is created in a
transaction and rolled back, so nothing is kept.
"""
import json, re
import psycopg2
from psycopg2 import sql as psql
from .db import conn
from . import detector

def _plan(cur, query):
    cur.execute("EXPLAIN (FORMAT JSON) " + query)
    raw = cur.fetchone()[0]
    if isinstance(raw, (bytes, bytearray)):
        raw = raw.decode()
    if isinstance(raw, str):
        raw = json.loads(raw)
    return raw[0]["Plan"]

def _cost(cur, query):
    return float(_plan(cur, query)["Total Cost"])

def seq_scanned(plan, acc=None):
    """Relations the planner reads with a Seq Scan (evidence of a missing index)."""
    acc = set() if acc is None else acc
    if plan.get("Node Type") == "Seq Scan" and plan.get("Relation Name"):
        acc.add(plan["Relation Name"])
    for ch in plan.get("Plans", []):
        seq_scanned(ch, acc)
    return acc

def _fill(query):
    # pg_stat_statements stores $1, $2, ... A quoted literal has type unknown and
    # is coerced to the column type. A bare 1 makes text predicates fail to plan.
    return re.sub(r"\$\d+", "'1'", query)

def _has_hypopg(cur):
    cur.execute("SELECT EXISTS (SELECT 1 FROM pg_proc WHERE proname = 'hypopg_create_index')")
    return bool(cur.fetchone()[0])

def _column_exists(cur, table, column):
    cur.execute(
        """SELECT 1 FROM pg_attribute
           WHERE attrelid = %s::regclass AND attname = %s
             AND attnum > 0 AND NOT attisdropped""",
        (table, column),
    )
    return cur.fetchone() is not None

def _gain(cur, c, query, table, column, use_hypo):
    if use_hypo:
        cur.execute("SELECT hypopg_reset()")
        cur.fetchall()
        base = _cost(cur, query)
        stmt = psql.SQL("CREATE INDEX ON {} ({})").format(
            psql.Identifier(table), psql.Identifier(column)).as_string(c)
        cur.execute("SELECT hypopg_create_index(%s)", (stmt,))
        cur.fetchall()
        try:
            return base, _cost(cur, query)
        finally:
            cur.execute("SELECT hypopg_reset()")
            cur.fetchall()
    base = _cost(cur, query)
    cur.execute(psql.SQL("CREATE INDEX mvp_probe_idx ON {} ({})").format(
        psql.Identifier(table), psql.Identifier(column)))
    cur.execute(psql.SQL("ANALYZE {}").format(psql.Identifier(table)))
    try:
        return base, _cost(cur, query)
    finally:
        c.rollback()

def recommend(snap):
    recs = []
    tabs_all = {t["relname"]: t for t in snap["tables"]}
    c = conn()
    cur = c.cursor()
    try:
        cur.execute("DROP INDEX IF EXISTS mvp_probe_idx")
        use_hypo = _has_hypopg(cur)
        c.autocommit = False
        for qu in detector.slow_queries(snap["queries"]):
            sql = _fill(qu["query"])
            try:
                tabs = {n: tabs_all[n] for n in seq_scanned(_plan(cur, sql)) if n in tabs_all}
            except psycopg2.Error:
                c.rollback()
                continue
            for tname, t in tabs.items():
                for col in detector.filter_columns(sql, tname)[:3]:
                    try:
                        if not _column_exists(cur, tname, col):
                            continue
                        base, new = _gain(cur, c, sql, tname, col, use_hypo)
                    except psycopg2.Error:
                        c.rollback()
                        continue
                    gain = (base - new) / base if base else 0
                    if gain <= 0.3:
                        continue
                    idx = f"idx_{tname}_{col}"
                    how = "HypoPG" if use_hypo else "A rolled-back probe index"
                    recs.append({
                        "table": tname, "column": col,
                        "ddl": psql.SQL("CREATE INDEX CONCURRENTLY IF NOT EXISTS {} ON {} ({});").format(
                            psql.Identifier(idx), psql.Identifier(tname), psql.Identifier(col)).as_string(c),
                        "rollback": psql.SQL("DROP INDEX CONCURRENTLY IF EXISTS {};").format(
                            psql.Identifier(idx)).as_string(c),
                        "query": sql[:300], "calls": qu["calls"], "mean_ms": round(qu["mean_exec_time"], 2),
                        "est_gain_pct": round(gain * 100, 1),
                        "confidence": round(min(0.99, 0.5 + gain / 2), 2),
                        "priority": round(gain * qu["total_exec_time"], 1),
                        "risk": f"Extra write cost and storage on {tname}",
                        "reason": (
                            f"Query ran {qu['calls']}x at {qu['mean_exec_time']:.1f} ms avg; "
                            f"{tname} is mostly sequentially scanned ({t['seq_scan']} seq vs {t['idx_scan']} idx scans) "
                            f"and filters on {col}. {how} estimates a {gain * 100:.0f}% cost reduction."
                        ),
                    })
    finally:
        c.close()
    best = {}
    for r in recs:
        k = (r["table"], r["column"])
        if k not in best or r["priority"] > best[k]["priority"]:
            best[k] = r
    return sorted(best.values(), key=lambda r: -r["priority"])

def unused(snap):
    return [{"index": i["indexrelname"], "table": i["relname"], "size_mb": round(i["bytes"] / 1e6, 1),
             "ddl": f"DROP INDEX CONCURRENTLY {i['indexrelname']};",
             "reason": "Never scanned since stats reset; costs writes and storage."}
            for i in detector.unused_indexes(snap["indexes"])]
