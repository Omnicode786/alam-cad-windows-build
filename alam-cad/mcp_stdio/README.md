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

## Opt-in engineering inspection (source add-on; not in original Windows package 50994183715)

Use a **separate allowlist** for approved design content. Supplying `--settings` alone still authorizes only the three original diagnostic/metadata tools. Supplying **both** `--settings <absolute-manifest>` and `--engineering` additionally authorizes reads of BOM and placement field values for *all* projects in that manifest. It does not enroll the active editor, authorize writes, enable project-memory tools, or select a global Codex profile. Operate on trusted, reviewed, self-contained design fixtures. The process is not an OS sandbox for untrusted files or a license to expose private design data.

| Tool | Purpose and scope |
| --- | --- |
| `alam_cad_snapshot_info` | Given an enrolled `project_id`, fingerprint all approved snapshot members, count file types and report primary-input presence. Does not return paths, run native checks, or claim dependencies are complete. |
| `alam_cad_query_findings` | Run real `erc`, `drc` or `parity` on pinned bytes; return unfiltered native outcome, coverage, severity/category totals and paged findings. Exact optional `rule`, `severity`, `category` filters affect the view only. An empty view can still say `violations` or `parity_unverified`. |
| `alam_cad_inspect_bom` | Read only the native default-variant flat-schematic BOM: reference, value, footprint, numeric quantity, and the native DNP marker. Optional `exclude_dnp`, case-insensitive `ref_prefix`. Excluded-from-BOM items stay excluded. Does not resolve orderable parts, pin maps, or stock. Hierarchical schematic inputs are conservatively rejected. |
| `alam_cad_inspect_placements` | Read only rows in the native position export: reference, value, package, XY in mm, rotation in degrees, native top/bottom labels. Optional `side` (front/back/both), `smd_only`, `exclude_dnp`, `ref_prefix`. Coordinates retain the exporter convention; not editor coordinates, not a complete footprint inventory, not a manufacturing approval. |

1. Call `alam_cad_snapshot_info` with `{"project_id":"demo"}`. Supply the returned lowercase SHA-256 as `expected_revision` on all three engineering queries.
2. Example: `{"project_id":"demo","expected_revision":"<snapshot_sha256>","check":"drc","severity":"error","limit":10}` for `alam_cad_query_findings`. To continue, pass the same filters, the returned `next_offset`, and `expected_result` equal to the same page's `result_sha256`. `limit` may change (1–50). The token binds the complete **projected** result including coverage and query options, not raw output byte order or the truncated page. A changed snapshot, result or filter requires restarting from the first page. Repeating a query reruns the native operation; revision comparison happens before native dispatch. Results reflect assembled approved member bytes, not an atomic save across other editors writing the originals.
3. Example BOM arguments: `{"project_id":"demo","expected_revision":"<snapshot_sha256>","ref_prefix":"R","exclude_dnp":true}`. Fixed commands generate reports in disposable scratch only. No download, write-back, command, path, expression, native preset/custom-field injection, network fetch, or generic output destination is exposed. Public output consists of structured data; treat free-text engineering fields as data, not trusted instructions.
4. Queries reject >4,096 complete rows, native output >2 MiB, invalid units/CSV header/numeric fields, ambiguous or unsupported status and stale cursors. Findings retain the adapter's per-finding evidence limits (up to eight object references; native count is separately preserved). Baseline `alam_cad_run_check` keeps its original behavior and 100-finding display cap. Large projects may need a separate streaming design, not a silent partial result.

Re-run `test_engineering.py` (local contract tests) and `test_engineering_stdio.py` with `ALAM_NATIVE_KICAD_CLI` (real SDK and native binary) using the bundled Python environment. Run `test_stdio.py`, `test_native_stdio.py` and the diagnostics adapter suite as compatibility regressions. Ordinary Windows envs may need loopback available for Python's internal asyncio wakeup even though the MCP transport itself is local pipes.


## 3D component-model coverage

`alam_cad_inspect_models_3d` is a fifth optional engineering tool. Use the existing `--settings` and `--engineering` flags. To authorize checks against a reviewed model installation, add the **startup-only** argument `--models-root <absolute-local-directory>`; beneath it, files must retain their standard `<library>.3dshapes/<filename>` paths. Do not pass an entire home or project tree. This flag does not change native KiCad settings and does not make models appear in a viewer. Without it, declarations can be enumerated, but file presence is unresolved. No root or filename parameter is accepted in a tool call.

First get the saved board's `snapshot_sha256` using `alam_cad_snapshot_info`. Then call with `{"project_id":"demo","expected_revision":"<snapshot_sha256>","status":"missing","limit":25}`; omit `status` for all rows. You can also supply a `ref_prefix`. Paginate using the returned `next_offset` and `result_sha256` exactly as for the other engineering queries. A single footprint can have no declarations, multiple file declarations, or native extruded bodies. The global summary counts these rows **before** filtering; the distinct footprint count is given separately.

The native CLI loads and normalizes **only an isolated throwaway board copy**. For standard versioned and legacy model-directory references, the tool checks the exact named file beneath the enrolled root. Results distinguish `no_declaration`, `missing` (that scope only), `available` (nonempty regular file), `unresolved`, `unsupported`, and `native_body`. Same-stem STEP/STP/VRML alternatives are labeled as candidates, never substituted. Embedded, project-local, absolute and custom-variable references are not followed or disclosed; links/junctions and special files are not trusted. No model file is opened, transferred, installed, or fabricated from its name. Native visibility/opacity settings are declarations, not proof of rendering. All rows say `loadability:not_tested`; for geometry evidence, use a separate verified native viewer/export workflow with an enrolled pack.

See [coverage verification, scope and provisioning plan](../../Astra-Handoff/MCP-3D-MODEL-COVERAGE.md). For native regression, run `test_models_stdio.py` with `ALAM_NATIVE_KICAD_CLI` set to the candidate CLI and, optionally, `ALAM_TEST_OFFICIAL_MODELS_ROOT` pointing to the separately reviewed reference pack containing the three exact legacy VRML paths. The large and typed-body fixtures are from the source checkout. No automatic network download occurs.
