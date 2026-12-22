# ALAM CAD: native diagnostics transport verification

**Result:** The local MCP transport ran real ERC and DRC checks through an upstream KiCad executable. This verifies the read-only diagnostics path on the cloud host, not a compiled ALAM CAD desktop application or a Windows build.

## Test inputs

| Layer | Verified identity |
|---|---|
| MCP client | Local MCP SDK client on the Linux cloud host |
| MCP server | Actual ALAM CAD stdio server from the overlay with SHA-256 `9d85c466bc0a9a7d8786221656a860e864643282ff003ff84746018f1a8c50fc` |
| Native engine | Stock KiCad CLI 10.0.8, commit `e432beac2668303194ba2040274f9e5efe773fc0` |
| Reference inputs | `basic_test.kicad_pro`, `basic_test.kicad_sch`, and `basic_test.kicad_pcb` from `qa/data/cli/basic_test` at checkout commit `1f667ac525d6b29f66e28f75daefec7ee619c571` |

## Observed results

- The SDK client called the actual ALAM CAD server over local stdio. The server invoked the stock native ERC and DRC engines and returned structured results.
- Direct ERC returned 15 findings. Direct DRC returned 9 findings. The combined parity check returned 18 findings and `parity_verified: true`; this is its own reported count, not the sum of the separate ERC and DRC counts.
- The fixture intentionally produces violations. The successful run confirms report delivery and the reported parity check, not a violation-free design.
- SHA-256 comparisons confirmed that all three inputs were byte-for-byte unchanged after the calls.

The positive run was also reproduced by the opt-in [native stdio regression](../alam-cad/mcp_stdio/test_native_stdio.py): one test passed on Linux with stock KiCad CLI 10.0.8. It checks ERC, DRC and parity, project allowlist enforcement, a shared snapshot revision, and unchanged input bytes. [Run the regression](../alam-cad/mcp_stdio/README.md#native-stdio-regression-opt-in).

## Not verified

- **Codex end to end:** The cloud Codex app-server discovered the MCP tools, but `thread/start` was rejected by a socket-directory ownership and permissions check, even when retried with private test temporary directories. No Codex-originated diagnostics call completed.
- **Fork-native Linux:** An earlier cloud build successfully configured and started compiling the ALAM CAD source. Its workspace and logs did not persist; no ALAM CAD executable, test suite, or GUI was verified from that attempt.
- **Fork-native Windows:** The Windows checkout remains blocked on build prerequisites: approximately 9.6 GiB free on the system volume and no usable MSVC or Windows SDK found. No Windows fork executable was built or launched.
- The stock CLI and the source checkout are different revisions. This run does not prove fork engine equivalence, live document state access, editor edits, undo, or desktop performance.

## Next acceptance gate

Build the exact fork on a suitably provisioned Windows host, run its native tests, and launch the ALAM CAD desktop app. Then issue these same read-only diagnostics from a real Codex session using the fork's native engine, check the structured results against the pinned fixture, and verify the source files remain unchanged.
