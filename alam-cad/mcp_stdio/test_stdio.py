# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise real SDK JSON-RPC against a spawned local stdio server, not a fake CAD engine."""

from contextlib import asynccontextmanager
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import anyio
from mcp import Client, ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


SERVER = Path(__file__).with_name("server.py")
INFO = "alam_cad_server_info"
CATALOG = "alam_cad_catalog"
RUN = "alam_cad_run_check"


def parameters(*args):
    return StdioServerParameters(
        command=sys.executable, args=["-I", "-B", str(SERVER), *(str(arg) for arg in args)]
    )


@asynccontextmanager
async def legacy_session(*args):
    async with stdio_client(parameters(*args)) as (reader, writer):
        async with ClientSession(reader, writer) as session:
            yield session, await session.initialize()


class TransportTests(unittest.TestCase):
    def run_async(self, body):
        async def bounded():
            with anyio.fail_after(20):
                await body()
        anyio.run(bounded)

    def test_legacy_initialize_list_call(self):
        async def check():
            async with legacy_session() as (session, init):
                self.assertEqual(init.server_info.name, "alam-cad")
                self.assertTrue(init.protocol_version)
                self.assertEqual(init.server_info.version, "0.1.0")
                tools = {tool.name: tool for tool in (await session.list_tools()).tools}
                self.assertEqual(set(tools), {INFO, CATALOG, RUN})
                self.assertFalse(tools[RUN].input_schema["additionalProperties"])
                self.assertTrue(tools[RUN].annotations.read_only_hint)
                self.assertFalse(tools[RUN].annotations.open_world_hint)
                info = await session.call_tool(INFO)
                self.assertFalse(info.is_error)
                self.assertEqual(info.structured_content["transport"], "stdio")
                self.assertEqual(info.structured_content["diagnostics_status"], "not_configured")
                self.assertEqual(json.loads(info.content[0].text), info.structured_content)
        self.run_async(check)

    def test_current_sdk_client_catalog(self):
        async def check():
            async with Client(parameters()) as client:
                result = await client.call_tool(CATALOG)
                self.assertFalse(result.is_error)
                self.assertEqual(result.structured_content["approved_project_ids"], [])
                states = {tool["name"]: tool["available"] for tool in result.structured_content["tools"]}
                self.assertEqual(states, {INFO: True, CATALOG: True, RUN: False})
        self.run_async(check)

    def test_requests_cannot_supply_paths_flags_or_other_checks(self):
        async def check():
            async with legacy_session() as (session, _init):
                requests = (
                    {"project_id": "../other", "check": "drc"},
                    {"project_id": "example", "check": "shell"},
                    {"project_id": "example", "check": "drc", "path": "other.kicad_pcb"},
                    {"project_id": "example", "check": "drc", "flags": ["--output", "x"]},
                    {"project_id": "example", "check": "drc", "binary": "elsewhere.exe"},
                    {"project_id": "example", "check": 6},
                    {"project_id": "a" * 65, "check": "drc"},
                )
                for args in requests:
                    result = await session.call_tool(RUN, args)
                    self.assertTrue(result.is_error)
                    self.assertEqual(result.structured_content["error"]["code"], "invalid_arguments")
                    self.assertNotIn("result", result.structured_content)
                unexpected = await session.call_tool(INFO, {"path": "outside"})
                self.assertTrue(unexpected.is_error)
        self.run_async(check)

    def test_unconfigured_diagnostic_is_an_error_not_a_report(self):
        async def check():
            async with legacy_session() as (session, _init):
                for mode in ("erc", "drc", "parity"):
                    result = await session.call_tool(RUN, {"project_id": "fixture", "check": mode})
                    self.assertTrue(result.is_error)
                    self.assertEqual(result.structured_content["error"]["code"], "diagnostics_unavailable")
                    self.assertNotIn("result", result.structured_content)
        self.run_async(check)

    def test_unknown_tool_is_not_dispatched(self):
        async def check():
            async with legacy_session() as (session, _init):
                result = await session.call_tool("shell", {"command": "not-a-tool"})
                self.assertTrue(result.is_error)
                self.assertEqual(result.structured_content["error"]["code"], "unknown_tool")
        self.run_async(check)

    def test_missing_native_binary_hides_configured_projects(self):
        with tempfile.TemporaryDirectory(prefix="alam-cad-mcp-test-") as temp:
            root = Path(temp)
            manifest = root / "settings.json"
            manifest.write_text(json.dumps({
                "kicad_cli": str(root / "not-installed.exe"),
                "snapshots": {
                    "private_fixture": {
                        "root": str(root), "project_file": "empty.kicad_pro", "files": ["empty.kicad_pro"]
                    },
                },
            }), encoding="utf-8")

            async def check():
                async with legacy_session("--settings", manifest) as (session, _init):
                    info = await session.call_tool(INFO)
                    self.assertEqual(info.structured_content["diagnostics_status"], "native_unavailable")
                    result = await session.call_tool(CATALOG)
                    self.assertEqual(result.structured_content["approved_project_ids"], [])
                    missing = await session.call_tool(RUN, {"project_id": "private_fixture", "check": "erc"})
                    self.assertTrue(missing.is_error)
                    self.assertNotIn(str(root), missing.content[0].text)
                    self.assertNotIn("private_fixture", result.content[0].text)
            self.run_async(check)

    def test_fails_closed_on_ambiguous_operator_manifest(self):
        with tempfile.TemporaryDirectory(prefix="alam-cad-mcp-test-") as temp:
            manifest = Path(temp) / "settings.json"
            manifest.write_text('{"kicad_cli":"x","kicad_cli":"y","snapshots":{}}', encoding="utf-8")
            result = subprocess.run(
                [sys.executable, "-I", "-B", str(SERVER), "--settings", str(manifest)],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=15,
                check=False,
            )
            self.assertEqual(result.returncode, 2)
            self.assertEqual(result.stdout, b"")
            self.assertIn(b"could not load", result.stderr)
            self.assertNotIn(str(manifest).encode(), result.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)

