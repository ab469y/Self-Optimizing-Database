import sys
from pathlib import Path
import pytest
from app import detector, collector, recommender, control
from fastapi.testclient import TestClient
from app.main import app

ROOT = Path(__file__).resolve().parents[1]
RESET_STATS = """SELECT pg_stat_statements_reset(
    (SELECT oid FROM pg_roles WHERE rolname = current_user),
    (SELECT oid FROM pg_database WHERE datname = current_database()),
    0)"""

def test_filter_columns():
    assert detector.filter_columns("SELECT * FROM orders WHERE customer_id = $1 AND status = 'x'") == ["customer_id", "status"]
def test_filter_columns_ignores_other_tables():
    sql = "SELECT * FROM orders o JOIN customers ON true WHERE customers.email = 'a@b.c' AND customer_id = 1"
    assert detector.filter_columns(sql, "orders") == ["customer_id"]
    assert "email" in detector.filter_columns(sql, "customers")
def test_filter_columns_no_where():
    assert detector.filter_columns("SELECT 1") == []
def test_slow_query_threshold():
    qs = [{"mean_exec_time": 50, "calls": 10}, {"mean_exec_time": 5, "calls": 10}, {"mean_exec_time": 90, "calls": 1}]
    assert len(detector.slow_queries(qs)) == 1
def test_seq_scan_detection():
    t = [{"relname": "a", "seq_scan": 50, "idx_scan": 0, "n_live_tup": 100000}, {"relname": "b", "seq_scan": 1, "idx_scan": 90, "n_live_tup": 100000}]
    assert [x["relname"] for x in detector.seq_scan_tables(t)] == ["a"]
def test_unused_index_skips_pkey():
    i = [{"indexrelname": "x_pkey", "idx_scan": 0, "bytes": 5e6}, {"indexrelname": "idx_y", "idx_scan": 0, "bytes": 5e6}]
    assert [x["indexrelname"] for x in detector.unused_indexes(i)] == ["idx_y"]
def test_anomaly_detection():
    assert detector.anomalies([10, 11, 10, 12, 11, 10, 11, 10, 11, 200]) is True
    assert detector.anomalies([10, 11, 10, 12, 11, 10, 11, 10, 11, 10]) is False
def test_anomaly_needs_history():
    assert detector.anomalies([1, 2, 3]) is False
def test_collector_snapshot_keys():
    s = collector.snapshot()
    assert {"queries", "tables", "indexes", "cache_hit", "lock_waits"} <= set(s)
def test_collector_is_read_only():
    import psycopg2
    from app.db import conn
    c = conn(); cur = c.cursor(); cur.execute("SELECT count(*) FROM orders"); n1 = cur.fetchone()[0]; collector.snapshot()
    cur.execute("SELECT count(*) FROM orders"); assert cur.fetchone()[0] == n1
def test_recommender_finds_customer_id():
    from app.db import conn
    import subprocess
    c = conn(); cur = c.cursor()
    cur.execute("DROP INDEX IF EXISTS idx_orders_customer_id")
    cur.execute(RESET_STATS); cur.fetchall()
    subprocess.run([sys.executable, "-m", "scripts.workload", "30"], check=True, cwd=ROOT)
    recs = recommender.recommend(collector.snapshot())
    assert recs and recs[0]["column"] == "customer_id" and recs[0]["est_gain_pct"] > 90
def test_apply_and_rollback_cycle():
    from app.db import q
    recs = recommender.recommend(collector.snapshot())
    r = control.apply(recs[0], recs[0]["query"], "tester")
    assert r["kept"] and r["speedup"] > 10
    control.rollback(recs[0], "tester")
    assert q("select count(*) n from pg_indexes where indexname='idx_orders_customer_id'")[0]["n"] == 0
def test_approval_required():
    with pytest.raises(PermissionError):
        control.apply({"ddl": "", "table": "orders", "column": "x", "rollback": ""}, "SELECT 1", approved_by="")
def test_api_endpoints():
    c = TestClient(app)
    assert c.get("/api/snapshot").status_code == 200
    assert c.get("/api/recommendations").status_code == 200
    assert c.post("/api/approve/999").status_code == 404
    assert c.get("/").status_code == 200
