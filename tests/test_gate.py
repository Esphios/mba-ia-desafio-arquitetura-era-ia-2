"""Testes do gate com relatórios sintéticos (sem rede): python -m unittest discover -s tests"""
import copy
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GATE = ROOT / "evals" / "gate.py"
BASELINE = json.loads((ROOT / "evals" / "baselines" / "v1-baseline.json").read_text(encoding="utf-8"))


def green_report():
    """Relatório em que tudo passa, com os mesmos itens da baseline."""
    report = copy.deepcopy(BASELINE)
    for item in report["items"]:
        item["status"], item["reason"] = "PASS", ""
    report["expected_ids"] = [i["id"] for i in report["items"]]
    report["partial"] = False
    return report


def run_gate(report):
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "r.json"
        path.write_text(json.dumps(report), encoding="utf-8")
        env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}
        proc = subprocess.run([sys.executable, str(GATE), "--report", str(path)], capture_output=True, text=True,
                              encoding="utf-8", env=env)
    return proc.returncode, proc.stdout


def find(report, predicate):
    return next(i for i in report["items"] if predicate(i))


class GateTest(unittest.TestCase):
    def test_all_green_passes(self):
        code, out = run_gate(green_report())
        self.assertEqual(code, 0, out)

    def test_regression_of_baseline_pass_fails(self):
        report = green_report()
        item = find(report, lambda i: BASELINE_STATUS[i["id"]] == "PASS")
        item["status"], item["reason"] = "FAIL", "quebrou"
        code, out = run_gate(report)
        self.assertEqual(code, 1)
        self.assertIn("regressão", out)
        self.assertIn(item["id"], out)

    def test_incident_failing_fails(self):
        report = green_report()
        item = find(report, lambda i: i.get("incident") == "INC-01")
        item["status"], item["reason"] = "FAIL", "voltou"
        code, out = run_gate(report)
        self.assertEqual(code, 1)
        self.assertIn("baseline: FAIL  agora: FAIL", out)

    def test_error_is_never_a_pass(self):
        report = green_report()
        item = find(report, lambda i: i["kind"] == "golden")
        item["status"], item["reason"] = "ERROR", "serviço fora do ar"
        code, out = run_gate(report)
        self.assertEqual(code, 1)
        self.assertIn("avaliador não executou", out)

    def test_new_item_must_pass(self):
        report = green_report()
        report["items"].append({"id": "novo-item", "kind": "nonregression", "incident": None, "status": "FAIL",
                                "reason": "x"})
        report["expected_ids"].append("novo-item")
        code, out = run_gate(report)
        self.assertEqual(code, 1)
        self.assertIn("item novo", out)

    def test_new_item_passing_is_accepted(self):
        report = green_report()
        report["items"].append({"id": "novo-item", "kind": "nonregression", "incident": None, "status": "PASS",
                                "reason": ""})
        report["expected_ids"].append("novo-item")
        code, out = run_gate(report)
        self.assertEqual(code, 0, out)

    def test_missing_and_duplicate_ids_fail(self):
        report = green_report()
        removed = report["items"].pop()
        code, out = run_gate(report)
        self.assertEqual(code, 1)
        self.assertIn(removed["id"], out)
        report = green_report()
        report["items"].append(copy.deepcopy(report["items"][0]))
        code, out = run_gate(report)
        self.assertEqual(code, 1)
        self.assertIn("duplicado", out)

    def test_invalid_report_fails(self):
        code, _ = run_gate({"items": []})
        self.assertEqual(code, 1)
        code, _ = run_gate({"items": [{"id": "a", "status": "MAYBE"}]})
        self.assertEqual(code, 1)


BASELINE_STATUS = {i["id"]: i["status"] for i in BASELINE["items"]}

if __name__ == "__main__":
    unittest.main()
