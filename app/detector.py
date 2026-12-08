"""Detect: rule-based slow-query + missing-index detection and IsolationForest anomaly detection."""
import re
import numpy as np
from sklearn.ensemble import IsolationForest
SLOW_MS = 20.0
def slow_queries(queries, slow_ms=SLOW_MS):
    return [x for x in queries if x["mean_exec_time"] >= slow_ms and x["calls"] >= 3]
def seq_scan_tables(tables, min_rows=10000, min_ratio=0.5):
    out = []
    for t in tables:
        tot = t["seq_scan"] + t["idx_scan"]
        if t["n_live_tup"] >= min_rows and tot and t["seq_scan"]/tot >= min_ratio and t["seq_scan"] >= 3:
            out.append(t)
    return out
def unused_indexes(indexes, min_bytes=1_000_000):
    return [i for i in indexes if i["idx_scan"] == 0 and i["bytes"] >= min_bytes and not i["indexrelname"].endswith("_pkey")]
def filter_columns(query, table=None):
    """Extract columns used in WHERE predicates (simple parser)."""
    m = re.search(r"\bwhere\b(.*?)(\border by\b|\bgroup by\b|\blimit\b|$)", query, re.I | re.S)
    if not m: return []
    body = m.group(1)
    cols = re.findall(r"\b([a-z_][a-z0-9_]*)\s*(?:=|<=|>=|<|>|\bbetween\b|\bin\b|\blike\b)", body, re.I)
    kw = {"and", "or", "not", "where", "select", "between", "in", "like"}
    seen = []
    for c in cols:
        if c.lower() not in kw and c not in seen:
            seen.append(c)
    if table:
        qualified = re.findall(r"\b([a-z_][a-z0-9_]*)\.([a-z_][a-z0-9_]*)", body, re.I)
        foreign = {col.lower() for rel, col in qualified if rel.lower() != table.lower()}
        own = {col.lower() for rel, col in qualified if rel.lower() == table.lower()}
        seen = [c for c in seen if c.lower() in own or c.lower() not in foreign]
    return seen
def anomalies(history):
    """history: latency values per snapshot. Flags the latest point if anomalous."""
    if len(history) < 8: return False
    x = np.array(history, dtype=float).reshape(-1, 1)
    m = IsolationForest(contamination=0.1, random_state=0).fit(x[:-1])
    return bool(m.predict(x[-1:])[0] == -1)
