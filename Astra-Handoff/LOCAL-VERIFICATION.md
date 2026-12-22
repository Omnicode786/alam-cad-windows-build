# ALAM CAD local verification checkpoint

## Current verification

- **Focused native C++ compile passed on Debian x86_64.** CMake 3.31.6 configured and generated Ninja files with QA enabled for commit `1f667ac525d6b29f66e28f75daefec7ee619c571` plus the exact ALAM CAD branding overlay. The real CMake-generated GCC 14.2.0 commands each returned zero with only the output object path redirected: `startwizard.cpp` (471,416 bytes), `kicad.cpp` (573,384 bytes), `kicad_manager_frame.cpp` (2,693,680 bytes). No complete native link, GUI launch, Windows compilation, or Windows executable is verified.
- **Available automated suites passed:** 18 diagnostics and 8 MCP checks on Linux (including the stock native bridge), and 16 semantic snapshot checks on Windows. These are 42 distinct checks, not the entire native CTest suite. The registry validated 58 operations, 373 pinned source/test paths, and 9 tasks; see the [fork task register](FORK-TASKS.json).
- [Native transport verification](NATIVE-TRANSPORT-VERIFICATION.md) records real ERC and DRC through the ALAM CAD MCP stdio server to **stock KiCad**. This supersedes the older transport and cloud-access limits below. The Windows Codex metadata smoke check passed; native diagnostics initiated by Codex have not been verified.
- **Branding scope:** the manager and shared first-run wizard use ALAM CAD. Standalone editor titles and Windows/Linux OS-facing metadata still use KiCad. A complete installer or desktop rebrand is not verified.

## Historical checkpoint: 21 December 2026 (UTC)

The notes below preserve the measured results and constraints of that checkpoint, not the latest project state.

Source baseline: 1f667ac525d6b29f66e28f75daefec7ee619c571. Local changes are uncommitted; nothing was published. Native KiCad mathematics, project formats and packaging IDs are unchanged.

- Registry: 58 operations and 373 pinned tracked source/test paths; 8 tasks have an acyclic dependency graph. Negative checks reject duplicate operation IDs, unknown source files, cyclic or unknown task dependencies.
- Branding: non-generated manager and first-run source now displays ALAM CAD and preserves attribution. Source/diff checks passed; native binary build and visible launch not run.
- Read-only diagnostics: 18 contract tests, 16 passed, 2 skipped (native KiCad CLI unavailable on Windows, native symlink creation not permitted); captured upstream ERC fixture tested; no native results fabricated. Trusted self-contained project fixtures only. Temporary copies are not OS sandboxing.
- MCP: 7/7 tests using official Python MCP SDK 2.4.0 and real Windows stdio child processes. Checked initialization, catalog, calls and bounded/disabled diagnostics. The user's Codex settings were not changed. Installed Codex 0.179.0-alpha.5.1 app-server discovered all three tools and called server_info and catalog over stdio, in a temporary profile with zero model turns. The active desktop profile was not modified. Native ERC/DRC through the transport remains unverified. See alam-cad/mcp_stdio/smoke_codex.py.
- Build gate: Windows toolchain and free space are insufficient; Linux connection lacks native build prerequisites and reports a read-only workspace, blocking both build and CLI state/report operation. See BUILD-BASELINE-RUNBOOK.md. Inspect the native tool's version and keep first launch config private before testing an actual build.
- The Artix-7 board in BENCHMARK-ARTIX7.json is an advanced acceptance case, not a board design or a fabrication release.