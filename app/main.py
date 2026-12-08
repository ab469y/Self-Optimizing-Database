
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse
from pathlib import Path
import psycopg2
from . import collector, detector, recommender, control

app = FastAPI(title="Self-Optimizing AI DB Management - MVP")

@app.exception_handler(psycopg2.Error)
async def pg_error(_, exc):
    return JSONResponse(
        status_code=500,
        content={"detail": str(exc).strip().splitlines()[0]}
    )

_cache = {"recs": []}


@app.get("/api/snapshot")
def snapshot():
    s = collector.snapshot()
    return {
        "cache_hit": s["cache_hit"],
        "lock_waits": s["lock_waits"],
        "connections": s["connections"],
        "slow_queries": detector.slow_queries(s["queries"]),
        "seq_scan_tables": detector.seq_scan_tables(s["tables"])
    }


@app.get("/api/queries")
def queries():
    return {"queries": collector.query_stats()}


@app.get("/api/recommendations")
def recs():
    s = collector.snapshot()
    r = recommender.recommend(s)
    _cache["recs"] = r

    return {
        "index_recommendations": r,
        "unused_indexes": recommender.unused(s)
    }


@app.post("/api/approve/{i}")
def approve(i: int, user: str = "dba"):
    r = _cache["recs"]
    if i >= len(r):
        raise HTTPException(404, "no such recommendation")
    return control.apply(r[i], r[i]["query"], user)


@app.post("/api/rollback/{table}/{column}")
def rb(table: str, column: str, user: str = "dba"):
    try:
        control.rollback({"table": table, "column": column}, user)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"ok": True}


@app.get("/api/audit")
def audit():
    return control.history()


@app.get("/", response_class=HTMLResponse)
def dash():
    return (Path(__file__).parent / "dashboard.html").read_text()
