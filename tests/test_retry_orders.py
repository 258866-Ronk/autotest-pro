import pytest
from autotest.mock_server import MockAPI
from perf.probe import burst, send


@pytest.fixture
def api():
    service = MockAPI()
    service.start()
    try:
        yield service
    finally:
        service.close()


def test_parallel_retry_writes_once():
    result = burst(20)
    assert result == {"requests": 20, "successful": 20, "failed": [], "order_ids": ["ORD0001"],
                      "db_rows": 1, "amount_sum": 250}


def test_conflict_does_not_mutate(api):
    first = send(api, "key-1", 250)
    assert first[0] == 200
    assert send(api, "key-1", 251)[0] == 409
    assert send(api, "key-1", 250) == first
    assert api.orders.get(first[1]["id"]) == first[1]
    assert api.orders.get("ORD0002") is None


def test_separate_keys_and_legacy_orders(api):
    results = [send(api, key, 1) for key in ("a", "b", None, None, "a" * 128)]
    assert all(code == 200 for code, _ in results)
    assert len({order["id"] for _, order in results}) == 5


def test_invalid_input_does_not_reserve_key(api):
    for key in ("", "a" * 129, "a b"):
        assert send(api, key, 1)[0] == 400
    assert send(api, "new", 0)[0] == 400
    assert send(api, "new", 1)[1]["id"] == "ORD0001"


def test_metrics_count_failures_and_overlapping_windows():
    from perf.bench import metrics
    rows = [dict(timeStamp="1000", elapsed="100", success="true", responseCode="200"),
            dict(timeStamp="1020", elapsed="10", success="false", responseCode="200"),
            dict(timeStamp="1021", elapsed="20", success="true", responseCode="409")]
    values = metrics(rows)
    assert values["window_ms"] == 100 and values["tps"] == 10
    assert values["errors"] == 2 and values["error_pct"] == 66.6667
    assert (values["p50_ms"], values["p95_ms"], values["p99_ms"]) == (20, 100, 100)
