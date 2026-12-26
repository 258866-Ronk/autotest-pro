"""Verify the rendered HTTP input independently of a permissive mock server."""
import tempfile
import unittest
from pathlib import Path

from autotest.models import Assertion, RequestConfig, TestCase as Case
from autotest.parser import expand_data, load_case_file
from autotest.runner import run
from autotest.variable import VariableContext


class Client:
    def __init__(self):
        self.bodies = []

    def execute(self, case, ctx):
        body = ctx.render_obj(case.request.body)
        self.bodies.append(body)
        return dict(status=200, json={"data": {"user": body.get("username"), "id": 12}},
                    text="", error="", ms=1)


class DataFlowTests(unittest.TestCase):
    def test_csv_values_reach_client_and_stay_local(self):
        root = Path(__file__).resolve().parents[1] / "testcases"
        cases = expand_data([load_case_file(root / "04_login_csv.yaml")], root)
        for mode in ("sequential", "parallel"):
            client = Client()
            ctx = VariableContext({"user": "environment"})
            results = run(cases, client, ctx, mode)
            self.assertEqual(client.bodies, [
                {"username": f"demo_{i:02d}", "password": f"mock_value_{i:02d}"}
                for i in range(1, 4)])
            self.assertTrue(all(r.passed for r in results))
            self.assertEqual(ctx.get("user"), "environment")
            self.assertIsNone(ctx.get("pwd"))

    def test_missing_extraction_blocks_dependent_request(self):
        cases = [Case("producer", request=RequestConfig(body={}),
                      extract={"id": "$.data.id", "token": "$.data.missing"}),
                 Case("consumer", request=RequestConfig(body={"payload": ["${id}"]}))]
        for mode in ("sequential", "parallel"):
            client = Client()
            results = run(cases, client, VariableContext({"id": "old"}), mode)
            self.assertEqual([r.passed for r in results], [False, False])
            self.assertIn("id", results[1].error)
            self.assertEqual(client.bodies, [{}])

    def test_failed_assertion_does_not_publish_values(self):
        ctx = VariableContext({"id": "old"})
        case = Case("producer", request=RequestConfig(body={}), extract={"id": "$.data.id"},
                    assertions=[Assertion("status_code", expected=201)])
        self.assertFalse(run([case], Client(), ctx)[0].passed)
        self.assertIsNone(ctx.get("id"))

    def test_empty_csv_cannot_silently_remove_cases(self):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "rows.csv").write_text("user,pwd\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "No data rows"):
                expand_data([Case("empty", data_source="rows.csv")], folder)
