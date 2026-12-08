"""Run the synthetic workload repeatedly."""
import random, sys
from app.db import conn

def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 60
    c = conn()
    try:
        cur = c.cursor()
        for _ in range(n):
            cur.execute("SELECT count(*), sum(amount) FROM orders WHERE customer_id = %s", (random.randint(1, 100000),)); cur.fetchall()
            cur.execute("SELECT * FROM customers WHERE email = %s", (f"u{random.randint(1,100000)}@example.com",)); cur.fetchall()
            cur.execute("SELECT * FROM orders WHERE id = %s", (random.randint(1, 1000000),)); cur.fetchall()
    finally:
        c.close()

if __name__ == "__main__":
    main()
