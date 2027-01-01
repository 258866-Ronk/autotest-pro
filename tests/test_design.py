import json
from pathlib import Path
from unittest.mock import Mock

import pytest

from autotest import design
from autotest.assertions import evaluate
from autotest.cli import execute, parse_args
from autotest.models import Assertion
from autotest.orders import Orders

DRAFT = json.loads((Path(__file__).parents[1] / "examples/amounts.json").read_text())


def test_optional_generator_only_sends_contract(monkeypatch):
    provider = Mock()
    provider.return_value.status_code = 200
    provider.return_value.json.return_value = {"choices": [{"message": {"content": json.dumps(DRAFT)}}]}
    monkeypatch.setattr(design.requests, "post", provider)
    assert design.generate("test-placeholder") == DRAFT
    assert provider.call_count == 1
    assert provider.call_args.kwargs["json"]["messages"] == [{"role": "user", "content": design.PROMPT}]


def test_filter_then_manual_denial(tmp_path):
    offered = []
    def decide(index, row):
        offered.append(index)
        return index == 2
    accepted = design.review(DRAFT, decide)
    assert offered == list(range(1, 12))
    assert [i for i, _ in accepted] == [2]
    target = tmp_path / "review"
    design.export(accepted, target)
    assert sorted(f.name for f in target.iterdir()) == ["00_login.yaml", "02.yaml"]
    with pytest.raises(FileExistsError):
        design.export(accepted, target)
    with pytest.raises(ValueError):
        design.export([], tmp_path / "empty")
    with pytest.raises(ValueError, match="built-in mock"):
        execute(parse_args(["--root", str(target), "--no-mock"]))


@pytest.mark.parametrize("x", ["${token}", ["x"], {}, float("inf"), "a\nb"])
def test_model_cannot_supply_templates_or_nested_objects(x):
    assert design.classify({"amount": x, "status": 400}, set())


@pytest.mark.parametrize("mode", ["sequential", "parallel"])
def test_reviewed_cases_over_real_http(tmp_path, mode):
    cases, out = tmp_path / "cases", tmp_path / "reports"
    selected = design.review(DRAFT, lambda i, row: i <= 11)
    design.export(selected, cases)
    assert execute(parse_args(["--root", str(cases), "--out", str(out), "--mode", mode])) == 0
    report = json.loads((out / "report.json").read_text())
    assert report["passed"] == report["total"] == 12
    checks = [a for c in report["cases"] for a in c["assertions"] if a["type"] == "db_order"]
    assert len(checks) == 5 and all(a["passed"] for a in checks)


def test_order_consistency_fails_closed():
    orders = Orders()
    try:
        row = orders.add(7)
        def check(data, db=orders):
            return evaluate(200, "", {"data": data}, 0, [Assertion("db_order")], orders=db)[0].passed
        assert check(row)
        assert not check(row, None)
        assert not check(dict(row, id="ORD0099"))
        assert not check(dict(row, amount=8))
        assert not check(dict(row, status="CANCELLED"))
        assert not check(None)
    finally:
        orders.close()
