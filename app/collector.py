"""Observe: read-only collector for query, resource, schema and reliability signals."""
import time, sqlite3, json
from pathlib import Path
from .db import q
STORE = str(Path(__file__).resolve().parent.parent / "metrics.sqlite")
def store():
    s = sqlite3.connect(STORE)
    s.execute("CREATE TABLE IF NOT EXISTS snap(ts REAL, kind TEXT, payload TEXT)")
    return s
def query_stats():
    return q("""SELECT queryid::text, query, calls, total_exec_time, mean_exec_time, rows
                FROM pg_stat_statements WHERE query NOT ILIKE '%pg_stat%' AND query NOT ILIKE '%hypopg%'
                AND query ILIKE 'select%'
                AND dbid=(SELECT oid FROM pg_database WHERE datname=current_database())
                ORDER BY total_exec_time DESC LIMIT 50""")
def table_stats():
    return q("""SELECT relname, seq_scan, seq_tup_read, COALESCE(idx_scan,0) idx_scan, n_live_tup
                FROM pg_stat_user_tables""")
def index_usage():
    return q("""SELECT relname, indexrelname, idx_scan, pg_relation_size(indexrelid) bytes
                FROM pg_stat_user_indexes""")
def cache_hit():
    r = q("""SELECT sum(blks_hit)::float/NULLIF(sum(blks_hit)+sum(blks_read),0) AS ratio
             FROM pg_stat_database WHERE datname=current_database()""")
    return r[0]["ratio"] or 0.0
def lock_waits():
    return q("SELECT count(*) AS n FROM pg_locks WHERE NOT granted")[0]["n"]
def connections():
    return q("SELECT count(*) AS n FROM pg_stat_activity WHERE datname=current_database()")[0]["n"]
def snapshot():
    snap = {"queries": query_stats(), "tables": table_stats(), "indexes": index_usage(),
            "cache_hit": cache_hit(), "lock_waits": lock_waits(), "connections": connections()}
    s = store(); s.execute("INSERT INTO snap VALUES(?,?,?)", (time.time(), "full", json.dumps(snap, default=str))); s.commit(); s.close()
    return snap
