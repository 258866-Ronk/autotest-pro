"""Concurrent requests to an isolated local MockAPI. No external traffic."""
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from autotest.mock_server import MockAPI, TOK


def send(api, key, amount):
    with requests.Session() as client:
        client.trust_env = False
        headers = {"Authorization": "Bearer " + TOK}
        if key is not None:
            headers["Idempotency-Key"] = key
        r = client.post(api.base_url + "/api/orders", headers=headers,
                        json={"amount": amount}, timeout=10)
        return r.status_code, r.json().get("data", {})


def burst(n=20):
    api = MockAPI()
    api.start()
    barrier = Barrier(n, timeout=15)

    def client(_):
        barrier.wait()
        try:
            return send(api, "retry-42", 250)
        except requests.RequestException as exc:
            return type(exc).__name__, {}

    try:
        with ThreadPoolExecutor(n) as pool:
            replies = list(pool.map(client, range(n)))
        with api.orders.lock:
            rows = api.orders.db.execute("SELECT COUNT(*), SUM(amount) FROM orders").fetchone()
        return dict(requests=n, successful=sum(code == 200 for code, _ in replies),
                    order_ids=sorted({row.get("id", "") for code, row in replies if code == 200}),
                    failed=[code for code, _ in replies if code != 200],
                    db_rows=rows[0], amount_sum=rows[1])
    finally:
        api.close()


if __name__ == "__main__":
    data = burst()
    print(json.dumps(data, indent=2))
    sys.exit(0 if data["successful"] == data["requests"] and
             len(data["order_ids"]) == data["db_rows"] == 1 and data["amount_sum"] == 250 else 1)
