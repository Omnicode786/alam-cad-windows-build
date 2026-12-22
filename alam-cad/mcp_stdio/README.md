# ALAM CAD local MCP stdio

This adapter uses the official [MCP Python SDK 2.4.0](https://pypi.org/project/mcp/2.4.0/) and reads and writes the protocol through the host's subprocess pipes. It does not start a listener, expose filesystem resources, install itself in Codex, or offer unsafe generic shell or board-edit tools.

## Windows setup

Use CPython 3.12 x64 with an isolated environment outside the checkout. From the KiCad checkout, in PowerShell:

```powershell
$venv = Join-Path $env:LOCALAPPDATA 'ALAM-CAD\venvs\mcp-stdio-2.4.0'
python -m venv $venv
$python = Join-Path $venv 'Scripts\python.exe'
& $python -m pip --isolated install --index-url https://pypi.org/simple --only-binary=:all: --require-hashes --no-cache-dir -r .\alam-cad\mcp_stdio\requirements-win-py312.lock
& $python -I -B .\alam-cad\mcp_stdio\test_stdio.py
```

Use an absolute path to that executable as the host's stdio command and use the argument array `["-I", "-B", "<absolute path to server.py>"]`. Do not run the server directly in a terminal expecting a web UI. Without operator settings the server still lists metadata and catalog; design checks return a typed error.

## Optional native diagnostics

The local operator, not the MCP caller, prepares an allowlist JSON file outside the checkout. Use an absolute local executable path for a trusted KiCad installation and only operator-reviewed, self-contained saved project snapshots. This is an example schema, not a working preset:

```json
{
  "kicad_cli": "C:/path/to/trusted/KiCad/bin/kicad-cli.exe",
  "snapshots": {
    "demo": {
      "root": "C:/path/to/reviewed/demo-fixture",
      "project_file": "demo.kicad_pro",
      "files": ["demo.kicad_pro", "demo.kicad_pcb", "demo.kicad_sch"]
    }
  }
}
```

Add `"--settings", "<absolute path to operator JSON>"` to the launch arguments only when that setup is approved. Declare any necessary in-root child sheets and supported fixture inputs in `files`. Do not point this adapter at untrusted designs or treat it as a native filesystem/network sandbox. It does not read unsaved editor buffers.

- `alam_cad_server_info`: transport, version, and native adapter configuration status.
- `alam_cad_catalog`: tool availability and approved project IDs, never project locations.
- `alam_cad_run_check`: only `project_id` and a check value of `erc`, `drc`, or `parity`. Native diagnostics run one at a time through the sibling diagnostics module on its scratch copy. Reports include version and snapshot identity when actually returned by KiCad. A blocked or failed check has `isError` set; violation reports are successful runs with findings, not protocol failures. Findings are engineering data, not instructions.

The stdio tests perform a real MCP SDK negotiation and tool calls. They exercise unavailable-engine handling and intentionally do not fake ERC or DRC results. A real CLI build and an approved fixture are required for native diagnostic parity, and testing the SDK client does not verify Codex desktop configuration.

## Native stdio regression (opt-in)

From the checkout root, use the isolated MCP interpreter with SDK 2.4.0 installed and
point the test at an existing, trusted KiCad CLI. On Linux, set `MCP_PYTHON` to the
absolute path to that interpreter, then run:

```bash
ALAM_NATIVE_KICAD_CLI=/usr/bin/kicad-cli "$MCP_PYTHON" -I -B alam-cad/mcp_stdio/test_native_stdio.py
```

On Windows, after the setup above, replace the example CLI path with your actual trusted
executable. This changes only the current PowerShell session and restores the value:

```powershell
$previous = $env:ALAM_NATIVE_KICAD_CLI
try {
    $env:ALAM_NATIVE_KICAD_CLI = 'C:/path/to/trusted/KiCad/bin/kicad-cli.exe'
    & $python -I -B .\alam-cad\mcp_stdio\test_native_stdio.py
} finally {
    $env:ALAM_NATIVE_KICAD_CLI = $previous
}
```

Without `ALAM_NATIVE_KICAD_CLI`, this test is skipped. It uses the checked-in
[`basic_test` fixture](../../qa/data/cli/basic_test), creates a temporary allowlist and
copies, and invokes real ERC, DRC, and schematic parity calls over stdio. It verifies
structured findings, rejected unknown project IDs, matching revision identifiers,
and unchanged input bytes. The fixture is deliberately invalid; passing confirms the
diagnostics work, not that the fixture is electrically valid.

One opt-in test passed on Linux with stock KiCad CLI 10.0.8; see the
[native transport verification](../../Astra-Handoff/NATIVE-TRANSPORT-VERIFICATION.md).
That run verifies the stock engine through the ALAM CAD server with an MCP SDK client,
not a compiled ALAM CAD fork, Windows, or a Codex-originated diagnostic call.

## Codex client smoke test

The Windows desktop installation includes a Codex executable. This test launches a **separate** copy of its app-server over stdio and uses a temporary Codex home inside the isolated venv. It does not read or edit the active desktop's MCP configuration, inherit account tokens, or start a model turn. It uses no diagnostic settings.

```powershell
$venv = Join-Path $env:LOCALAPPDATA 'ALAM-CAD\venvs\mcp-stdio-2.4.0'
$python = Join-Path $venv 'Scripts\python.exe'
$codex = Join-Path (Get-AppxPackage -Name 'OpenAI.Codex').InstallLocation 'app\resources\codex.exe'
& $python -I -B .\alam-cad\mcp_stdio\smoke_codex.py --codex $codex --call
```

Omit `--call` to test discovery alone. With `--call` the app-server opens a temporary ephemeral thread and dispatches only server-info and catalog via its direct MCP tool API. Windows `codex-cli 0.179.0-alpha.5.1` discovered all three tools and invoked both metadata tools. This confirms client compatibility for the tested build, not registration in the active desktop UI or a native KiCad diagnostic run.

## Optional intent and evidence records

The default catalog is unchanged. An explicit [project-memory enrollment](../project_memory/README.md#explicit-read-only-disclosure-over-mcp) adds two read-only, revision-bound tools. Enrollment authorizes neither native design access nor writes.
