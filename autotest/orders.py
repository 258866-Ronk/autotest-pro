"""One isolated SQLite database per mock, shared by its HTTP handlers and probes."""
import sqlite3
from threading import Lock


class Orders:
    def __init__(self):
        self.lock = Lock()
        self.db = sqlite3.connect(":memory:", check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("CREATE TABLE orders (id INTEGER PRIMARY KEY, amount INTEGER, status TEXT)")

    def add(self, amount):
        with self.lock, self.db:
            number = self.db.execute(
                "INSERT INTO orders(amount,status) VALUES(?, 'CREATED')", (amount,)
            ).lastrowid
        return dict(id=f"ORD{number:04d}", amount=amount, status="CREATED")

    def get(self, order_id):
        if not isinstance(order_id, str) or not order_id.startswith("ORD"):
            return None
        digits = order_id[3:]
        if not (4 <= len(digits) <= 18 and digits.isascii() and digits.isdigit()):
            return None
        with self.lock:
            row = self.db.execute("SELECT * FROM orders WHERE id=?", (int(digits),)).fetchone()
        if row is None or order_id != f"ORD{row['id']:04d}":
            return None
        return dict(id=order_id, amount=row["amount"], status=row["status"])

    def close(self):
        with self.lock:
            self.db.close()
