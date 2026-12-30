"""Regression tests for native and organizer routing, using invented catalogs."""

import importlib.util
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from fiwb_core.runtime import contract, route  # noqa: E402

CATALOG = ["gpt-6.3-astra", "gpt-6.2-sol", "gpt-6.1-terra"]


def native(**changes: object) -> dict:
    return route({"host": "codex", "tools": ["spawn_agent"], "models": CATALOG,
                  "reviewer_available": True, **changes})


class Routing(unittest.TestCase):
    def test_numeric_catalog_order_and_removed_minimum(self):
        result = native(models=CATALOG + ["gpt-6.10-sol", "gpt-7-sol-preview", "gpt-8-luna"])
        self.assertEqual(result["models"], {
            "implementation": "gpt-6.10-sol", "judgment": "gpt-6.3-astra", "trivial": "gpt-6.1-terra"
        })
        self.assertEqual(result["question"], "plain-text")
        self.assertEqual(result["effective"], "INLINE")
        self.assertEqual(result["reviewer"], "gpt-6.10-sol")

    def test_inclusive_floor_and_incompatible_effort(self):
        mins = ["gpt-6-astra", "gpt-5.6-terra", "gpt-5.6-sol"]
        self.assertTrue(native(models=mins)["ok"])
        for bad in ("gpt-5.5-sol", "gpt-5.6-luna", {"slug": "gpt-7-sol", "efforts": ["high"]}):
            with self.subTest(bad=bad):
                self.assertEqual(native(models=mins[:2] + [bad])["reason"], "incomplete-adapter")

    def test_missing_adapter_or_reviewer_never_becomes_inline(self):
        self.assertFalse(route({"host": "codex", "tools": ["spawn_agent"], "models": CATALOG})["ok"])
        for fields in ({"tools": []}, {"models": CATALOG[:-1]}, {"reviewer_available": False}):
            result = native(**fields)
            self.assertFalse(result["ok"])
            self.assertEqual(result["effective"], "parked: needs-user")

    def test_claude_aliases_and_question_selection_are_independent(self):
        req = {"host": "claude", "models": ["haiku", "sonnet", "opus"],
               "tools": ["Agent", "spawn_agent", "AskUserQuestion"], "viable": 4, "reviewer_available": True}
        result = route(req)
        self.assertEqual(result["effective"], "SDD")
        self.assertEqual(result["agent"], "Agent")
        self.assertEqual(result["question"], "AskUserQuestion")
        self.assertEqual(result["implementer"], "sonnet")
        self.assertEqual(native(tools=["spawn_agent", "AskUserQuestion"])["question"], "AskUserQuestion")

    def test_judgment_applies_to_implementation_even_with_complete_spec(self):
        result = native(kind="authz", viable=1)
        self.assertEqual(result["effective"], "SDD")
        self.assertEqual(result["implementer"], "gpt-6.3-astra")
        self.assertEqual(result["reviewer"], "gpt-6.3-astra")
        self.assertEqual(native(kind="authz", main_judgment=True)["effective"], "INLINE")
        self.assertFalse(native(kind="security", session_only=True)["ok"])

    def test_modes_are_total_and_keep_the_batch(self):
        self.assertEqual(native(viable=3)["selected"], "SDD")
        self.assertEqual(native(viable=2, batch="SDD")["effective"], "SDD")
        self.assertEqual(native(viable=4, files=2, tests=False)["effective"], "INLINE")
        self.assertEqual(native(viable=6, units=5)["selected"], "SDD")
        for key in ("pipeline", "durable"):
            result = native(**{key: True})
            self.assertEqual((result["selected"], result["effective"]), ("WORKFLOW", "SDD"))
        self.assertEqual(native(viable=3, session_only=True, batch="SDD")["selected"], "INLINE")
        self.assertEqual(native(kind="trivial", viable=4)["implementer"], "gpt-6.1-terra")

    def test_workflow_requires_all_prerequisites(self):
        req = {"host": "claude", "models": ["haiku", "sonnet", "opus"], "viable": 6, "units": 6,
               "tools": ["Agent", "Workflow"], "workflow_fields": ["effort", "model"],
               "workflow_prepared": True, "reviewer_available": True}
        self.assertEqual(route(req)["effective"], "WORKFLOW")
        for field in ({"tools": ["Agent"]}, {"workflow_fields": ["model"]}, {"workflow_prepared": False}):
            result = route({**req, **field})
            self.assertEqual((result["selected"], result["effective"]), ("WORKFLOW", "SDD"))

    def test_uds_requires_host_go_and_never_dispatches_native(self):
        req = {"host": "organizer", "tools": ["spawn_agent"], "models": CATALOG,
               "assigned": True, "compatible": True, "quota": True, "taken": True, "go": True,
               "reviewer_available": True}
        result = route(req)
        self.assertEqual(result["effective"], "UDS")
        self.assertNotIn("agent", result)
        for key in ("assigned", "compatible", "quota", "taken", "go", "reviewer_available"):
            self.assertFalse(route({**req, key: False})["ok"])
        self.assertFalse(route({"host": "organizer"})["ok"])
        with self.assertRaises(ValueError):
            native(assigned=True, go=False, viable=3)

    def test_malformed_inputs_fail_instead_of_guessing(self):
        for fields in ({"viable": True}, {"units": 3, "viable": 1}, {"files": -1},
                       {"host": "unknown"}, {"tools": "Agent"}, {"models": [42]},
                       {"workflow_prepared": "false"}, {"kind": "unknown"}, {"typo": True}):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                native(**fields)

    def test_corrupt_contract_is_a_validation_error(self):
        text = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        for bad in ('[]', '{"schema":2}', '{"schema":2,"models":null}'):
            left, block = text.split("<!-- fiwb-runtime-contract:start -->")
            _, right = block.split("<!-- fiwb-runtime-contract:end -->")
            fixture = left + "<!-- fiwb-runtime-contract:start -->\n```json\n" + bad
            fixture += "\n```\n<!-- fiwb-runtime-contract:end -->" + right
            with patch.object(Path, "read_text", return_value=fixture), self.assertRaises(ValueError):
                contract.cache_clear()
                native()
        with patch.object(Path, "read_text", return_value=text.replace('"5.6"', '5.6')), self.assertRaises(ValueError):
            contract.cache_clear()
            native()
        contract.cache_clear()


class EntryPoint(unittest.TestCase):
    @staticmethod
    def module():
        spec = importlib.util.spec_from_file_location("fiwb_cli", ROOT / "scripts/fiwb.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def call(self, op: str, payload: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, "-I", "-B", str(ROOT / "scripts/fiwb.py"), op],
                              input=payload, text=True, capture_output=True, timeout=15)

    def test_public_route_from_isolated_python(self):
        payload = {"host": "codex", "tools": ["spawn_agent"], "models": CATALOG, "viable": 2,
                   "reviewer_available": True}
        result = self.call("route", json.dumps(payload))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["effective"], "INLINE")
        refusal = self.call("route", json.dumps({**payload, "reviewer_available": False}))
        self.assertEqual(refusal.returncode, 1)
        self.assertEqual(json.loads(refusal.stdout)["reason"], "reviewer-unavailable")

    def test_rejects_unknown_duplicate_nonfinite_and_malformed_json(self):
        for op, text in (("invent", "{}"), ("route", "[]"), ("route", '{"host":"claude","host":"codex"}'),
                         ("route", '{"units":NaN}'), ("route", "INVALID PRIVATE INPUT")):
            result = self.call(op, text)
            self.assertEqual(result.returncode, 2)
            self.assertFalse(json.loads(result.stdout)["ok"])
            self.assertNotIn("PRIVATE", result.stdout + result.stderr)

    def test_parse_non_finite_and_ambiguous_numbers(self):
        module = self.module()
        for token in ("NaN", "Infinity", "-Infinity", "1e9999"):
            with self.assertRaises(ValueError):
                module.parse_request(('{"value":' + token + '}').encode())

    def test_read_only_protocol_across_all_operations(self):
        cli = self.module()
        plan = "- [ ] T1 One unit\n"
        scanned = cli.dispatch("scan", {"text": plan})
        self.assertEqual(cli.dispatch("schedule", {"tasks": scanned["tasks"]})["ready"], ["T1"])
        self.assertEqual(cli.dispatch("route", {"host": "codex"})["reason"], "incomplete-adapter")
        self.assertEqual(cli.dispatch("close", {"action": "finish"})["status"], "hold")
        with tempfile.TemporaryDirectory() as root:
            payload = {"root": root, "plan": "entry.md", "state_dir": str(Path(root) / "state")}
            self.assertIsNone(cli.dispatch("journal", {"op": "read", **payload})["state"])
            view = cli.dispatch("resume", {**payload, "text": plan, "owner": "session-1"})
            self.assertEqual(view["status"], "initialize")
            self.assertFalse(Path(payload["state_dir"]).exists())

    def test_return_codes_and_invalid_data_redaction(self):
        cli = self.module()
        for command, data, code in [
            ("scan", b'{"text":"- [ ] T1 compute"}', 0),
            ("route", b'{"host":"codex"}', 1),
            ("schedule", b'{"tasks":false}', 2),
            ("journal", b'{"op":"read","op":"init"}', 2),
            ("unknown", b'{"private":"never-echo"}', 2),
            ("scan", b'[]', 2),
        ]:
            output = io.StringIO()
            with patch.object(sys, "argv", ["fiwb", command]), \
                    patch.object(sys, "stdin", io.TextIOWrapper(io.BytesIO(data))), \
                    patch.object(sys, "stdout", output):
                self.assertEqual(cli.main(), code)
            self.assertIsInstance(json.loads(output.getvalue()), dict)
            self.assertNotIn("never-echo", output.getvalue())
