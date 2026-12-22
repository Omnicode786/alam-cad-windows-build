# SPDX-License-Identifier: GPL-3.0-or-later
"""Smoke test ALAM CAD through a standalone installed Codex app-server process."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


_SERVER_ID = "alam_cad_smoke"
_TOOLS = {"alam_cad_server_info", "alam_cad_catalog", "alam_cad_run_check"}
_SERVER = Path(__file__).resolve().with_name("server.py")


class SmokeError(Exception):
    """Actionable failure without dumping process logs or saved settings."""


class AppServer:
    def __init__(self, process):
        self.process = process
        self.next_id = 0

    async def write(self, frame):
        self.process.stdin.write((json.dumps(frame) + "\n").encode("utf-8"))
        await self.process.stdin.drain()

    async def request(self, method, params):
        self.next_id += 1
        request_id = self.next_id
        await self.write({"id": request_id, "method": method, "params": params})
        async with asyncio.timeout(25):
            while True:
                line = await self.process.stdout.readline()
                if not line:
                    raise SmokeError(f"Codex closed stdio while handling {method}.")
                frame = json.loads(line)
                # The harness cannot approve prompts, elicitations, or account actions.
                if "method" in frame and "id" in frame:
                    await self.write({
                        "id": frame["id"],
                        "error": {"code": -32601, "message": "Not supported by the smoke client."},
                    })
                    continue
                if frame.get("id") != request_id:
                    continue
                if "error" in frame:
                    raise SmokeError(f"Codex rejected {method} (code {frame['error'].get('code')}).")
                return frame["result"]


def isolated_config(root: Path) -> tuple[dict, Path]:
    # Do not inherit credential variables or consult the user's active Codex home.
    env = {
        key: os.environ[key] for key in ("SystemRoot", "WINDIR", "COMSPEC", "SYSTEMDRIVE", "PROGRAMFILES")
        if key in os.environ
    }
    paths = {
        "CODEX_HOME": "codex-home",
        "HOME": "profile",
        "USERPROFILE": "profile",
        "APPDATA": "profile/roaming",
        "LOCALAPPDATA": "profile/local",
        "TEMP": "temp",
        "TMP": "temp",
        "TMPDIR": "temp",
        "XDG_CONFIG_HOME": "profile/config",
        "XDG_DATA_HOME": "profile/data",
        "XDG_CACHE_HOME": "profile/cache",
    }
    for key, relative in paths.items():
        path = root / relative
        path.mkdir(parents=True, exist_ok=True)
        env[key] = str(path)
    scratch = root / "workspace"
    scratch.mkdir()
    env["PATH"] = os.defpath

    home = Path(env["CODEX_HOME"])
    launch_args = ["-I", "-B", _SERVER.as_posix()]
    config = (
        'cli_auth_credentials_store = "file"\n'
        'check_for_update_on_startup = false\n'
        '[analytics]\n'
        'enabled = false\n'
        f'[mcp_servers.{_SERVER_ID}]\n'
        f'command = {json.dumps(Path(sys.executable).as_posix(), ensure_ascii=False)}\n'
        f'args = {json.dumps(launch_args, ensure_ascii=False)}\n'
        'startup_timeout_sec = 15\n'
        'tool_timeout_sec = 10\n'
    )
    (home / "config.toml").write_text(config, encoding="utf-8")
    return env, scratch


async def smoke(codex: Path, root: Path, call_tools: bool) -> dict:
    env, scratch = isolated_config(root)
    process = await asyncio.create_subprocess_exec(
        str(codex), "app-server", "--stdio",
        "--disable", "apps", "--disable", "plugins", "--disable", "remote_plugin",
        "--disable", "skill_mcp_dependency_install",
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
        cwd=scratch,
        env=env,
        limit=1024 * 1024,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )
    try:
        app = AppServer(process)
        init = await app.request("initialize", {
            "clientInfo": {"name": "alam_cad_stdio_smoke", "version": "0.1.0"},
            "capabilities": {"experimentalApi": True, "explicitGatewayOauth": True},
        })
        await app.write({"method": "initialized"})
        inventory = await app.request("mcpServerStatus/list", {
            "serverName": _SERVER_ID, "detail": "toolsAndAuthOnly",
        })
        server = next((row for row in inventory["data"] if row["name"] == _SERVER_ID), None)
        if server is None or server.get("toolsError") or set(server["tools"]) != _TOOLS:
            raise SmokeError("Codex did not discover ALAM CAD's three expected MCP tools.")
        if server.get("httpUrl") or server.get("httpOrigin"):
            raise SmokeError("The discovered registration was not stdio.")
        receipt = {
            "ok": True,
            "client": "codex-app-server",
            "user_agent": init.get("userAgent"),
            "server": _SERVER_ID,
            "transport": "stdio",
            "discovered_tools": sorted(server["tools"]),
            "called_tools": [],
            "model_turns": 0,
            "native_diagnostics_run": False,
        }
        if not call_tools:
            return receipt

        started = await app.request("thread/start", {
            "ephemeral": True,
            "cwd": str(scratch),
            "sandbox": "read-only",
            "approvalPolicy": "never",
        })
        thread_id = started["thread"]["id"]
        for tool in ("alam_cad_server_info", "alam_cad_catalog"):
            result = await app.request("mcpServer/tool/call", {
                "threadId": thread_id, "server": _SERVER_ID, "tool": tool, "arguments": {},
            })
            if result.get("isError"):
                raise SmokeError(f"Codex tool call returned an error from {tool}.")
            content = result.get("structuredContent")
            if content is None:
                # Old clients may preserve only the matching JSON text content block.
                content = json.loads(result["content"][0]["text"])
            if content.get("ok") is not True:
                raise SmokeError(f"Unexpected response from {tool}.")
            if tool == "alam_cad_server_info" and (
                content.get("transport") != "stdio"
                or content.get("diagnostics_status") != "not_configured"
            ):
                raise SmokeError("Unexpected transport or diagnostic state.")
            if tool == "alam_cad_catalog" and content.get("approved_project_ids") != []:
                raise SmokeError("The isolated Codex smoke process unexpectedly exposed project IDs.")
            receipt["called_tools"].append(tool)
        return receipt
    finally:
        process.stdin.close()
        try:
            await asyncio.wait_for(process.wait(), timeout=3)
        except TimeoutError:
            try:
                process.kill()
            except ProcessLookupError:
                pass
            await process.wait()


def main() -> int:
    parser = argparse.ArgumentParser(description="Discover ALAM CAD using the installed Codex app-server.")
    parser.add_argument("--codex", required=True, type=Path, help="Absolute local Codex executable.")
    parser.add_argument("--call", action="store_true",
                        help="Also call server-info and catalog through a temporary ephemeral Codex thread.")
    args = parser.parse_args()
    if sys.prefix == sys.base_prefix:
        parser.error("Run this smoke test from the isolated ALAM CAD Python environment.")
    if not args.codex.is_absolute() or str(args.codex).startswith(("\\\\", "//")) or not args.codex.is_file():
        parser.error("Specify an absolute local path to the installed Codex executable.")
    try:
        with tempfile.TemporaryDirectory(prefix="codex-smoke-", dir=sys.prefix) as temp:
            result = asyncio.run(smoke(args.codex, Path(temp), args.call))
    except (SmokeError, TimeoutError, OSError, KeyError, ValueError) as error:
        reason = str(error) if isinstance(error, SmokeError) else type(error).__name__
        print(f"ALAM CAD Codex smoke failed: {reason}", file=sys.stderr)
        return 1
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

