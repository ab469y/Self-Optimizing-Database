"""End-to-end evaluation: baseline -> detect -> recommend -> approve -> after. Writes results.json"""
import json, time, random, statistics as st
from app import collector, recommender, control
from app.db import conn, q
def run(n=60, seed=1):
    random.seed(seed); c = conn(); cur = c.cursor(); lat = {"orders_by_customer": [], "customers_by_email": [], "orders_by_id": []}
    for _ in range(n):
        for k, sql, p in [("orders_by_customer", "SELECT count(*), sum(amount) FROM orders WHERE customer_id = %s", random.randint(1, 100000)),
                          ("customers_by_email", "SELECT * FROM customers WHERE email = %s", f"u{random.randint(1,100000)}@example.com"),
                          ("orders_by_id", "SELECT * FROM orders WHERE id = %s", random.randint(1, 1000000))]:
            t = time.perf_counter(); cur.execute(sql, (p,)); cur.fetchall(); lat[k].append((time.perf_counter()-t)*1000)
    c.close()
    return {k: {"mean": round(st.mean(v), 2), "p95": round(sorted(v)[int(.95*len(v))-1], 2)} for k, v in lat.items()}
if __name__ == "__main__":
    out = {}
    out["before"] = run()
    # collector overhead
    t = time.perf_counter(); [collector.snapshot() for _ in range(10)]; out["collector_ms_per_snapshot"] = round((time.perf_counter()-t)/10*1000, 1)
    snap = collector.snapshot()
    t = time.perf_counter(); recs = recommender.recommend(snap); out["recommend_ms"] = round((time.perf_counter()-t)*1000, 1)
    out["recommendations"] = recs; out["unused"] = recommender.unused(snap)
    out["apply"] = [control.apply(r, r["query"], "abhinav") for r in recs[:1]]
    out["after"] = run()
    sized = q("""SELECT round(pg_relation_size(c.oid)/1e6, 1)::float AS mb
                 FROM pg_class c WHERE c.relname = 'idx_orders_customer_id'""")
    out["index_size_mb"] = sized[0]["mb"] if sized else None
    json.dump(out, open("results.json", "w"), indent=1, default=str); print(json.dumps(out, indent=1, default=str))
