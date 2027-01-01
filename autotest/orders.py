"""One isolated SQLite database per mock, shared by its HTTP handlers and probes."""
import sqlite3
from threading import Lock


class KeyConflict(ValueError):
    """One order key cannot describe two different amounts."""


class Orders:
    def __init__(self):
        self.lock = Lock()
        self.db = sqlite3.connect(":memory:", check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("""CREATE TABLE orders (
            id INTEGER PRIMARY KEY, amount INTEGER NOT NULL, status TEXT NOT NULL,
            request_key TEXT UNIQUE)""")

    @staticmethod
    def _order(row):
        return dict(id=f"ORD{row['id']:04d}", amount=row["amount"], status=row["status"])

    def add(self, amount, key=None):
        # SQLite allows multiple NULLs in a UNIQUE column: legacy calls stay independent.
        # Serialize access to the shared connection, including the replay read.
        with self.lock, self.db:
            cur = self.db.execute(
                "INSERT INTO orders(amount,status,request_key) VALUES(?, 'CREATED', ?) "
                "ON CONFLICT(request_key) DO NOTHING", (amount, key))
            if cur.rowcount:
                return dict(id=f"ORD{cur.lastrowid:04d}", amount=amount, status="CREATED")
            old = self.db.execute("SELECT * FROM orders WHERE request_key=?", (key,)).fetchone()
            if old["amount"] != amount:
                raise KeyConflict("key reused with different amount")
            return self._order(old)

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
        return self._order(row)

    def close(self):
        with self.lock:
            self.db.close()
