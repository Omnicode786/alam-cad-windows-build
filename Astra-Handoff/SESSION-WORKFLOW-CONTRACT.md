# One-prompt, resumable native engineering workflow

The AI initiates a bounded goal, not a command dump. ALAM CAD's native design model remains authoritative. Each substep must be observable, revision-bound, independently verified and recoverable. The model may use distinct MCP transports or reconnect, but it cannot treat a new connection as a new design or repeat an uncertain write. A long-running goal should survive a process restart; uninterrupted transport is not guaranteed.

## Required state machine

| State | Native evidence and next permitted action |
| --- | --- |
| Discover | Bind exact allowed project/document ID, editor epoch and live model revision, separate saved snapshot SHA-256, and current capability catalog. Unknown or changed identity stops writes. |
| Inspect | Read native objects, connectivity, constraints and existing findings. Saved-snapshot tools cannot assert unsaved editor state. |
| Plan | Prepare a single typed native operation with bounded parameters, exact base live revision and projected changes. Bind a one-use proposal ID and policy approval. |
| Apply in flight | Persist the operation identity before dispatch, then call the native editor transaction once. Native validation, review, staging and commit execute in the correct GUI thread. |
| Reconcile | If the result is lost, stale or ambiguous, query the actual editor/receipt and compare readback before proceeding. No automatic retry or Undo on an unknown outcome. |
| Readback | Native editor returns committed or restored state, exact item IDs/new revision and transaction status. The model cannot supply its own success assertion. One native commit per step; validate actual Undo/Redo in integration testing. |
| Verify | Check geometry and layer rules after each relevant change. Use native ERC/DRC/parity against the exact verified saved checkpoint, never against a stale cache. If live changes are unsaved, either run verified live native checking or explicitly make an operator-authorized isolated checkpoint before saved-snapshot tests. |
| Refine | Explain new/persistent findings, propose one next change from the latest verified state. Reject stale approvals and changed assumptions. |
| Review | Check all required diagnostics, 3D geometry/model coverage, BOM, manufacturer pin/footprint evidence, stack-up, manufacturing exports and engineering calculations. No unexplained findings, excluded or ignored rule categories. A clean DRC is necessary but not sufficient for hardware fabrication readiness. |

## Persistence and MCP boundary

- Use an operator-private nonsynced local journal (SQLite transaction and compare-and-swap). Persist step identity, plan digest, document/epoch/live revision, acknowledged native encounter, saved digest, check receipt and explicit status. Retain intent/evidence journal separately from native board data. No source paths, credentials or design data in public logs.
- Distinguish transport connection IDs, operation IDs, actual native editor revisions and serialized snapshot hashes. A tool result digest binds its report/query projection; it is not a native mutating receipt.
- MCP callers should be able to discover capabilities, inspect progress, propose exactly one operation, and request a native review, readback and verification. The trusted host, not a model-supplied result, binds native receipts. No arbitrary command/run-action, paths, file injection, hidden model-written state, or broad unauthenticated writes.
- A second concurrent agent cannot apply against the same revision. Reject stale proposal or document identity; read native state again. A verified refused or rolled-back operation may lead to a new proposal; uncertain publication always requires reconciliation.
- Stop if editor is closed, busy or disconnected; reconnect and compare native state before resuming. Keep the last verified journal checkpoint across app restarts. Reopening a design creates a new editor epoch, requiring explicit reconciliation with the disk snapshot. Record known test coverage separately from unsupported checks.

## Acceptance test

Use the original four-layer ALAM CAD benchmark, not a personal board. Begin one Codex goal and monitor ordered native editor actions (placement/rotation, routing when supported, and inspection). Test recoverability with a forced MCP reconnect between preview and apply, loss of acknowledgement after a real commit, an independent stale edit, second caller, native denial, and Undo/Redo. The test must verify native state at each step, no duplicate commits, exact saved revision for checks, and the final real electrical and manufacturing reports. The GUI must actually render the committed design. No passing grade for stock-file generation, mock model output or a process exit alone.

The previous real live +2 mm silkscreen demo and actual native read-only engineering tests prove individual slices, not this full autonomous loop. Current edit V2/V3 remains build-and-test gated; general route and schematic authoring are not verified.

Implementation and fixture-specific native acceptance: [native placement V3](MCP-NATIVE-PLACEMENT-V3.md), [session workflow test evidence](SESSION-WORKFLOW-VERIFICATION.md).
