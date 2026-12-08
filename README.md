# Self-Optimizing AI Database Management - MVP (Milestone-2)
Setup (Ubuntu): `apt install postgresql postgresql-contrib postgresql-16-hypopg`; add `shared_preload_libraries='pg_stat_statements'`; restart.
Create user/db `mvp`/`targetdb`; `CREATE EXTENSION pg_stat_statements; CREATE EXTENSION hypopg;`
`pip install fastapi uvicorn psycopg2-binary scikit-learn pandas pytest httpx`
Run: `python -m scripts.seed` -> `python -m scripts.workload 60` -> `uvicorn app.main:app` -> http://localhost:8000
Evaluate: `python -m scripts.benchmark` (writes results.json); Tests: `pytest tests -q`
Override DB with env var TARGET_DSN.
