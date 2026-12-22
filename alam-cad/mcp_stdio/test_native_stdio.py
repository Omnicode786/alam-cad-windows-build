# SPDX-License-Identifier: GPL-3.0-or-later
'''Opt-in smoke test: real MCP stdio and native saved-project diagnostics.

Set ALAM_NATIVE_KICAD_CLI to the full path of a trusted kicad-cli, then
run this file with the same isolated MCP test interpreter as test_stdio.py.
A stock executable proves transport compatibility only, not the fork build.
'''

import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

import anyio
from mcp import Client, StdioServerParameters


SERVER = Path(__file__).resolve().with_name("server.py")
FIXTURE = SERVER.parents[2] / "qa" / "data" / "cli" / "basic_test"
FILES = tuple(f"basic_test.kicad_{ext}" for ext in ("pro", "sch", "pcb"))
PROJECT = "pinned_basic_test"
RUN = "alam_cad_run_check"


class NativeStdioSmoke(unittest.TestCase):
    @unittest.skipUnless(os.environ.get("ALAM_NATIVE_KICAD_CLI"), "native KiCad CLI not configured")
    def test_pinned_fixture_erc_drc_and_parity_via_stdio(self):
        binary = Path(os.environ["ALAM_NATIVE_KICAD_CLI"])
        self.assertTrue(binary.is_absolute() and binary.is_file(), "configure an existing absolute CLI path")
        originals = {name: (FIXTURE / name).read_bytes() for name in FILES}
        with tempfile.TemporaryDirectory(prefix="alam-cad-native-test-") as temporary:
            root = Path(temporary).resolve()
            saved = root / "saved"
            saved.mkdir()
            for name, data in originals.items():
                (saved / name).write_bytes(data)
            manifest = root / "operator.json"
            manifest.write_text(json.dumps({
                "kicad_cli": str(binary),
                "snapshots": {PROJECT: {"root": str(saved), "project_file": FILES[0], "files": FILES}},
            }), encoding="utf-8")
            params = StdioServerParameters(
                command=sys.executable,
                args=["-I", "-B", str(SERVER), "--settings", str(manifest)],
            )

            async def verify():
                with anyio.fail_after(115):
                    async with Client(params) as client:
                        info = await client.call_tool("alam_cad_server_info")
                        self.assertFalse(info.is_error)
                        self.assertEqual(info.structured_content["diagnostics_status"], "configured_unverified")
                        self.assertFalse(info.structured_content["native_verified_at_startup"])
                        catalog = await client.call_tool("alam_cad_catalog")
                        self.assertFalse(catalog.is_error)
                        self.assertEqual(catalog.structured_content["approved_project_ids"], [PROJECT])
                        self.assertTrue(next(entry["available"] for entry in catalog.structured_content["tools"]
                                             if entry["name"] == RUN))
                        unknown = await client.call_tool(RUN, {"project_id": "not_approved", "check": "erc"})
                        self.assertTrue(unknown.is_error)
                        self.assertEqual(unknown.structured_content["error"]["code"], "unknown_project")
                        revisions, versions = set(), set()
                        for check, valid_categories in (
                            ("erc", {"erc"}),
                            ("drc", {"drc", "unconnected"}),
                            ("parity", {"schematic_parity", "drc", "unconnected"}),
                        ):
                            call = await client.call_tool(RUN, {"project_id": PROJECT, "check": check})
                            self.assertFalse(call.is_error, call.structured_content)
                            envelope = call.structured_content
                            self.assertEqual(json.loads(call.content[0].text), envelope)
                            self.assertTrue(envelope["ok"])
                            self.assertEqual(envelope["source_kind"], "saved_snapshot")
                            report = envelope["result"]
                            self.assertEqual(report["project_id"], PROJECT)
                            self.assertEqual(report["check"], check)
                            # This intentionally invalid fixture has findings; counts vary by engine.
                            self.assertEqual(report["outcome"], "violations")
                            self.assertEqual(report["native_exit"], 5)
                            self.assertGreater(report["total_findings"], 0)
                            self.assertGreater(len(report["findings"]), 0)
                            self.assertLessEqual(len(report["findings"]), report["total_findings"])
                            categories = {finding["category"] for finding in report["findings"]}
                            self.assertLessEqual(categories, valid_categories)
                            if check == "parity":
                                self.assertIs(report["parity_verified"], True)
                            else:
                                self.assertIsNone(report["parity_verified"])
                            self.assertRegex(report["snapshot_sha256"], r"^[0-9a-f]{64}$")
                            self.assertTrue(report["kicad_version"])
                            revisions.add(report["snapshot_sha256"])
                            versions.add(report["kicad_version"])
                        self.assertEqual(len(revisions), 1)
                        self.assertEqual(len(versions), 1)

            try:
                anyio.run(verify)
            finally:
                self.assertEqual(set(path.name for path in saved.iterdir()), set(FILES))
                for name, before in originals.items():
                    self.assertEqual(hashlib.sha256((saved / name).read_bytes()).digest(),
                                     hashlib.sha256(before).digest(), name)


if __name__ == "__main__":
    unittest.main(verbosity=2)
