
"""Create synthetic e-commerce workload (no real user data)."""
from app.db import conn


def main():
    c = conn()
    cur = c.cursor()

    try:
        cur.execute("""
            DROP TABLE IF EXISTS orders;
            DROP TABLE IF EXISTS customers;

            CREATE TABLE customers(
                id serial PRIMARY KEY,
                email text,
                city text,
                created_at timestamp
            );

            CREATE TABLE orders(
                id serial PRIMARY KEY,
                customer_id int,
                status text,
                amount numeric,
                created_at timestamp
            );

            INSERT INTO customers
            SELECT
                g,
                'u' || g || '@example.com',
                'city' || (g % 500),
                now() - (g || ' minutes')::interval
            FROM generate_series(1, 100000) g;

            INSERT INTO orders
            SELECT
                g,
                (random() * 99999)::int + 1,
                (ARRAY['new','paid','shipped','returned'])[1 + (random() * 4)::int],
                round((random() * 500)::numeric, 2),
                now() - ((random() * 100000)::int || ' minutes')::interval
            FROM generate_series(1, 1000000) g;

            CREATE INDEX idx_unused_amount ON orders(amount, created_at);
            ANALYZE;
        """)

        cur.execute("""
            SELECT pg_stat_statements_reset(
                (SELECT oid FROM pg_roles WHERE rolname = current_user),
                (SELECT oid FROM pg_database WHERE datname = current_database()),
                0
            )
        """)

        cur.fetchall()

    finally:
        cur.close()
        c.close()

    print("seeded")


if __name__ == "__main__":
    main()
