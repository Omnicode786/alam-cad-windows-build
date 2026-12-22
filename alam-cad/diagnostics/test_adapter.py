"""Contract tests. Only the opt-in NativeSmoke case invokes actual KiCad."""

from dataclasses import asdict
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from adapter import Check, DiagnosticError, Diagnostics, Finding, Outcome, Snapshot, _invoke

REPO = Path(__file__).resolve().parents[2]
FIXTURE = REPO / "qa" / "data" / "cli" / "basic_test"
FILES = ("basic_test.kicad_pro", "basic_test.kicad_sch", "basic_test.kicad_pcb")
PYTHON = Path(sys.executable).resolve()
SCHEMA = "https://schemas.kicad.org/"


def _entry(description="Possible violation", severity="error"):
    return {
        "type": "example_rule", "severity": severity, "description": description,
        "items": [{"uuid": "5d45c028-0123-4311-b637-766f86258cf3", "pos": {"x": 1.25, "y": 2.5}}],
    }


def _erc(rows=()):
    return {
        "$schema": SCHEMA + "erc.v1.json", "kicad_version": "10.99.0",
        "coordinate_units": "mm", "included_severities": ["error", "warning"],
        "sheets": [{"uuid_path": "/project/sheet", "violations": list(rows)}],
    }


def _drc(*, violations=(), unconnected=(), parity=()):
    return {
        "$schema": SCHEMA + "drc.v1.json", "kicad_version": "10.99.0",
        "coordinate_units": "mm", "included_severities": ["error", "warning"],
        "violations": list(violations), "unconnected_items": list(unconnected),
        "schematic_parity": list(parity),
    }


def _simulate(payload, code=0, log=""):
    def run(args, *, binary, scratch, report, seconds):
        report.write_text(json.dumps(payload), encoding="utf-8")
        return code, log
    return run


class AdapterTests(unittest.TestCase):
    def setUp(self):
        self.scratch = self.enterContext(tempfile.TemporaryDirectory(prefix="alam-contract-"))
        self.root = Path(self.scratch) / "my project"
        self.root.mkdir()
        for path in FILES:
            (self.root / path).write_text(f"local fixture {path}", encoding="utf-8")
        self.snapshot = Snapshot(self.root, FILES[0], FILES)

    def _adapter(self):
        return Diagnostics(PYTHON, {"approved": self.snapshot})

    def assert_error(self, code, call, *args):
        with self.assertRaises(DiagnosticError) as captured:
            call(*args)
        self.assertEqual(captured.exception.code, code)
        return captured.exception

    def test_exact_erc_args_copy_cleanup_and_no_original_mutation(self):
        originals = {name: (self.root / name).read_bytes() for name in FILES}
        working_paths = []

        def runner(args, *, binary, scratch, report, seconds):
            self.assertEqual(report.parent, scratch)
            self.assertEqual(args, [
                str(PYTHON), "sch", "erc", "--format", "json", "--units", "mm",
                "--severity-error", "--severity-warning", "--exit-code-violations",
                "--output", str(report), str(scratch / "snapshot" / FILES[1]),
            ])
            self.assertEqual(seconds, 30)
            copied = Path(args[-1])
            self.assertEqual(copied.read_bytes(), originals[FILES[1]])
            copied.write_text("scratch-only test mutation", encoding="utf-8")
            working_paths.append(scratch)
            return _simulate(_erc())(args, binary=binary, scratch=scratch, report=report, seconds=seconds)

        with patch("adapter._invoke", side_effect=runner) as mock:
            result = self._adapter().run("approved", Check.ERC)
            mock.assert_called_once()
        self.assertEqual(result.outcome, Outcome.CLEAN)
        self.assertIsNone(result.parity_verified)
        self.assertEqual(len(result.snapshot_sha256), 64)
        self.assertFalse(working_paths[0].exists())
        self.assertEqual({name: (self.root / name).read_bytes() for name in FILES}, originals)

    def test_api_entries_are_fixed_and_parity_is_not_plain_drc(self):
        with patch("adapter._invoke", side_effect=_simulate(_drc())) as runner:
            self.assertEqual(self._adapter().run("approved", Check.DRC).outcome, Outcome.CLEAN)
            args = runner.call_args.args[0]
            self.assertEqual(args[1:3], ["pcb", "drc"])
            self.assertNotIn("--save-board", args)
            self.assertNotIn("--refill-zones", args)
            self.assertNotIn("--schematic-parity", args)
        with patch("adapter._invoke", side_effect=_simulate(_drc(),
                   log="Found 0 schematic parity issues\n")) as runner:
            result = self._adapter().run("approved", Check.PARITY)
            self.assertEqual(result.outcome, Outcome.CLEAN)
            self.assertIs(result.parity_verified, True)
            self.assertIn("--schematic-parity", runner.call_args.args[0])

    def test_demoted_parity_is_not_a_pass(self):
        for log in ("Failed to fetch schematic netlist for parity tests.",
                    "Schematic parity tests require a fully annotated schematic.",
                    "Found 2 schematic parity issues\n", ""):
            with self.subTest(log=log), patch("adapter._invoke", side_effect=_simulate(_drc(), log=log)):
                result = self._adapter().run("approved", Check.PARITY)
                self.assertEqual(result.outcome, Outcome.PARITY_UNVERIFIED)
                self.assertIs(result.parity_verified, False)

    def test_native_exit_5_and_categories_project_to_typed_violations(self):
        payload = _drc(violations=[_entry()], unconnected=[_entry()], parity=[_entry()])
        with patch("adapter._invoke", side_effect=_simulate(payload, 5,
                   "Found 1 schematic parity issues\r\n")):
            result = self._adapter().run("approved", Check.PARITY)
        self.assertEqual(result.outcome, Outcome.VIOLATIONS)
        self.assertIs(result.parity_verified, True)
        self.assertEqual(result.total_findings, 3)
        self.assertEqual([f.category for f in result.findings], ["schematic_parity", "drc", "unconnected"])
        self.assertTrue(all(isinstance(f, Finding) for f in result.findings))
        self.assertEqual(result.findings[0].affected_items[0].x, 1.25)
        self.assertEqual(result.findings[0].affected_items[0].uuid, "5d45c028-0123-4311-b637-766f86258cf3")
        self.assertEqual(result.coverage.zones, "saved_unmodified")

    def test_bounded_finding_projection(self):
        with patch("adapter._invoke", side_effect=_simulate(_erc([_entry("x" * 800 + "\n")] * 111), 5)):
            result = self._adapter().run("approved", Check.ERC)
        self.assertEqual(result.total_findings, 111)
        self.assertEqual(len(result.findings), 100)
        self.assertEqual(len(result.findings[0].description), 500)
        self.assertEqual(result.findings[0].sheet_uuid_path, "/project/sheet")

    def test_unexpected_file_shapes_and_exit_mismatch_fail_closed(self):
        for payload, code, expected in (
            ({"kicad_version": "10.99"}, 0, "invalid_report"),
            (_erc([_entry()]), 0, "inconsistent_report"),
            (_erc([]), 5, "inconsistent_report"),
            (_erc([_entry(severity="unknown")]), 5, "invalid_report"),
            (_erc([]), 4, "native_failure"),
        ):
            with self.subTest(payload=payload, code=code), patch(
                "adapter._invoke", side_effect=_simulate(payload, code)
            ):
                error = self.assert_error(expected, self._adapter().run, "approved", Check.ERC)
                self.assertEqual(error.native_exit, code if expected == "native_failure" else None)

    def test_overlarge_report_rejected(self):
        def runner(args, *, binary, scratch, report, seconds):
            report.write_bytes(b"x" * (2 * 1024 * 1024 + 1))
            return 0, ""

        with patch("adapter._invoke", side_effect=runner):
            self.assert_error("output_limit", self._adapter().run, "approved", Check.ERC)

    def test_rejects_request_path_flags_and_missing_design(self):
        with patch("adapter._invoke") as native:
            tool = self._adapter()
            self.assert_error("unknown_project", tool.run, "../approved", Check.ERC)
            self.assert_error("unknown_project", tool.run, "absent", Check.ERC)
            self.assert_error("invalid_check", tool.run, "approved", "--save-board")
            limited = Diagnostics(PYTHON, {"approved": Snapshot(self.root, FILES[0], FILES[:2])})
            self.assert_error("missing_input", limited.run, "approved", Check.PARITY)
            native.assert_not_called()

    def test_rejects_escaping_and_ambiguous_setup_paths(self):
        for path in ("../outside.kicad_sch", "C:/outside.kicad_sch", "folder\\outside.kicad_sch",
                     "zero//blank.kicad_sch", "con.kicad_sch", "side.py", "sym-lib-table",
                     FILES[0].upper()):
            with self.subTest(path=path):
                snapshot = Snapshot(self.root, FILES[0], (*FILES, path))
                self.assert_error("invalid_setup", Diagnostics, PYTHON, {"approved": snapshot})

    def test_rejects_link_in_snapshot_path(self):
        source = Path(self.scratch) / "outside.kicad_sch"
        source.write_text("outside", encoding="utf-8")
        try:
            (self.root / "link.kicad_sch").symlink_to(source)
        except OSError:
            self.skipTest("This Windows account cannot create symlinks")
        tool = Diagnostics(PYTHON, {"approved": Snapshot(self.root, FILES[0], (*FILES, "link.kicad_sch"))})
        with patch("adapter._invoke") as native:
            self.assert_error("snapshot_escape", tool.run, "approved", Check.ERC)
            native.assert_not_called()

    def test_rejects_reparse_marker_even_where_native_links_are_unavailable(self):
        # Unit-check the defensive branch independently of Windows symlink privilege.
        import adapter
        from types import SimpleNamespace

        lstat = Path.lstat

        def mocked(path):
            if path == self.root / FILES[0]:
                return SimpleNamespace(st_mode=0o100644, st_file_attributes=adapter._REPARSE)
            return lstat(path)

        tool = self._adapter()
        with patch.object(Path, "lstat", mocked), patch("adapter._invoke") as native:
            self.assert_error("snapshot_escape", tool.run, "approved", Check.ERC)
            native.assert_not_called()

    def test_digest_for_same_snapshot_is_deterministic_and_reflects_changes(self):
        with patch("adapter._invoke", side_effect=_simulate(_erc())):
            tool = self._adapter()
            one = tool.run("approved", Check.ERC)
            two = tool.run("approved", Check.ERC)
            (self.root / FILES[1]).write_text("revised fixture", encoding="utf-8")
            three = tool.run("approved", Check.ERC)
        self.assertEqual(one.snapshot_sha256, two.snapshot_sha256)
        self.assertNotEqual(two.snapshot_sha256, three.snapshot_sha256)

    def test_pinned_native_erc_report_fixture_shape(self):
        payload = json.loads((FIXTURE / "basic_test.erc.json").read_text(encoding="utf-8"))
        total = sum(len(s["violations"]) for s in payload["sheets"])
        self.assertGreater(total, 0)
        with patch("adapter._invoke", side_effect=_simulate(payload, 5)):
            result = self._adapter().run("approved", Check.ERC)
        self.assertEqual(result.total_findings, total)
        self.assertEqual(result.outcome, Outcome.VIOLATIONS)
        self.assertTrue(result.findings[0].affected_items)
        self.assertIn("footprint_link_issues", result.coverage.ignored_rule_ids)
        self.assertEqual(result.coverage.coordinate_units, "mm")
        self.assertNotIn(str(self.root), json.dumps(asdict(result)))

    def test_operator_cli_independently_errors_on_unknown_id(self):
        settings = Path(self.scratch) / "settings.json"
        settings.write_text(json.dumps({
            "kicad_cli": str(PYTHON),
            "snapshots": {"known": {"root": str(self.root), "project_file": FILES[0],
                                    "files": list(FILES)}},
        }), encoding="utf-8")
        cli = subprocess.run(
            [str(PYTHON), "-B", str(Path(__file__).resolve().parent), "--settings", str(settings),
             "unlisted", "erc"],
            shell=False, capture_output=True, text=True, timeout=5,
        )
        self.assertEqual(cli.returncode, 2, cli.stderr)
        self.assertEqual(json.loads(cli.stdout)["error"], "unknown_project")


class SubprocessContractTests(unittest.TestCase):
    def test_child_receives_argv_and_temp_config(self):
        with tempfile.TemporaryDirectory() as temp:
            scratch = Path(temp)
            code, log = _invoke(
                [str(PYTHON), "-c",
                 "import os,sys; print(sys.argv[1]); print(os.environ['KICAD_CONFIG_HOME'])",
                 "value with spaces; no shell"],
                binary=PYTHON, scratch=scratch, report=scratch / "report.json", seconds=5,
            )
            self.assertEqual(code, 0)
            self.assertIn("value with spaces; no shell", log)
            self.assertIn(str(scratch / "config"), log)

    def test_kills_child_on_timeout(self):
        with tempfile.TemporaryDirectory() as temp:
            scratch = Path(temp)
            with self.assertRaises(DiagnosticError) as captured:
                _invoke([str(PYTHON), "-c", "import time; time.sleep(10)"],
                        binary=PYTHON, scratch=scratch, report=scratch / "report.json", seconds=0.1)
            self.assertEqual(captured.exception.code, "timeout")

    def test_subprocess_log_limit(self):
        with tempfile.TemporaryDirectory() as temp:
            scratch = Path(temp)
            with self.assertRaises(DiagnosticError) as captured:
                _invoke([str(PYTHON), "-c", "print('z' * 150000)"],
                        binary=PYTHON, scratch=scratch, report=scratch / "report.json", seconds=5)
            self.assertEqual(captured.exception.code, "output_limit")


class NativeSmoke(unittest.TestCase):
    @unittest.skipUnless(os.environ.get("ALAM_NATIVE_KICAD_CLI"), "native KiCad CLI not configured")
    def test_real_erc_report_on_pinned_fixture(self):
        tool = Diagnostics(Path(os.environ["ALAM_NATIVE_KICAD_CLI"]),
                           {"fixture": Snapshot(FIXTURE, FILES[0], FILES)})
        result = tool.run("fixture", Check.ERC)
        self.assertIn(result.outcome, (Outcome.CLEAN, Outcome.VIOLATIONS))
        self.assertTrue(result.kicad_version)


if __name__ == "__main__":
    unittest.main()
