"""Control: human approval, apply, before/after validation, auto-revert and one-click rollback."""
import re, time, json, sqlite3
from pathlib import Path
import psycopg2
from psycopg2 import sql as psql
from .db import conn

LOG = str(Path(__file__).resolve().parent.parent / "audit.sqlite")
_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,62}$")

def _log():
    s = sqlite3.connect(LOG)
    s.execute("CREATE TABLE IF NOT EXISTS audit(ts REAL, action TEXT, detail TEXT)")
    return s

def audit(action, detail):
    s = _log()
    s.execute("INSERT INTO audit VALUES(?,?,?)", (time.time(), action, json.dumps(detail)))
    s.commit()
    s.close()

def history():
    s = _log()
    rows = [{"ts": r[0], "action": r[1], "detail": json.loads(r[2])}
            for r in s.execute("SELECT * FROM audit ORDER BY ts DESC LIMIT 50")]
    s.close()
    return rows

def _check(rec):
    if not _IDENT.match(str(rec.get("table", ""))) or not _IDENT.match(str(rec.get("column", ""))):
        raise ValueError("invalid table or column")

def time_query(query, runs=5):
    c = conn()
    try:
        cur = c.cursor()
        ts = []
        for _ in range(runs):
            t = time.perf_counter()
            cur.execute(query)
            cur.fetchall()
            ts.append((time.perf_counter() - t) * 1000)
    finally:
        c.close()
    ts.sort()
    return ts[len(ts) // 2]

def apply(rec, sample_sql, approved_by):
    if not approved_by:
        raise PermissionError("Human approval required")
    _check(rec)
    ddl = rec["ddl"].replace(" CONCURRENTLY", "").strip()
    if not ddl.upper().startswith("CREATE INDEX"):
        raise ValueError("refusing to run a statement that is not CREATE INDEX")
    before = time_query(sample_sql)
    c = conn()
    try:
        cur = c.cursor()
        cur.execute(ddl)
        cur.execute(psql.SQL("ANALYZE {}").format(psql.Identifier(rec["table"])))
    finally:
        c.close()
    after = time_query(sample_sql)
    ok = after < before * 0.8
    if not ok:
        rollback(rec, approved_by="auto")
    res = {"table": rec["table"], "column": rec["column"], "before_ms": round(before, 2),
           "after_ms": round(after, 2), "speedup": round(before / after, 1) if after else None, "kept": ok}
    audit("apply" if ok else "apply_reverted", {**res, "by": approved_by})
    return res

def rollback(rec, approved_by):
    _check(rec)
    c = conn()
    try:
        cur = c.cursor()
        cur.execute(psql.SQL("DROP INDEX IF EXISTS {}").format(
            psql.Identifier(f"idx_{rec['table']}_{rec['column']}")))
    finally:
        c.close()
    audit("rollback", {"table": rec["table"], "column": rec["column"], "by": approved_by})
