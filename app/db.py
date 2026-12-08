import json, os
import psycopg2, psycopg2.extras

# EXPLAIN (FORMAT JSON) is only usable as a Python object when this is registered.
psycopg2.extras.register_default_json(globally=True, loads=json.loads)
psycopg2.extras.register_default_jsonb(globally=True, loads=json.loads)

DSN = os.getenv("TARGET_DSN", "host=localhost dbname=targetdb user=mvp password=mvp")

def conn():
    try:
        c = psycopg2.connect(DSN)
    except psycopg2.OperationalError as e:
        raise psycopg2.OperationalError(
            f"{e}\nCould not connect using TARGET_DSN={DSN!r}. "
            "Start the database with .\\run.ps1 or point TARGET_DSN at a server "
            "where targetdb exists and pg_stat_statements is loaded."
        ) from e
    c.autocommit = True
    return c

def q(sql, params=None):
    c = conn()
    try:
        with c.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute(sql, params)
            return cur.fetchall() if cur.description else []
    finally:
        c.close()
