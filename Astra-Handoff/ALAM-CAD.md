# ALAM CAD: foundation and integration contract

This is an independent application evolving from KiCad's native C++ code, not an upstream submission, a GUI wrapper, or a Python plugin. Preserve native files and libraries, proven algorithms, notices, licensing, and engineering semantics. Do not publish, install system-wide packages, or order fabrication as part of this milestone.

## Start here

- [Local verification checkpoint](LOCAL-VERIFICATION.md) records what actually passed and what remains blocked.

- [Requirement traceability](REQUIREMENTS.json) captures both product briefs and their acceptance gates.

- [Capability register](CAPABILITY-REGISTER.json) inventories operations with pinned source, entry points, dependencies, models, algorithms, current access, proposed access and adjacent tests. It is version 0.1, not a claim every requirement is implemented or every test has run.
- [Checkout and toolchain baseline](FORK-BASELINE.json) and [native build runbook](BUILD-BASELINE-RUNBOOK.md) distinguishes declared settings from effective configuration and runtime evidence.
- [Shared task registry](FORK-TASKS.json) records owners, prerequisites, non-overlapping edit areas and acceptance gates.
- [Existing feature map](01-FEATURE-MAP.md) and [architecture](02-ARCHITECTURE.md) are the primary source navigation guides; refresh only impacted anchors.

## Decisions and milestones

| Gate | Scope | Evidence before marking done |
| --- | --- | --- |
| M0 Repository and toolchain baseline | Pin source, licenses, dependencies and build parameters. Prefer a known Linux build environment; keep Windows and macOS compatibility paths. | A clean build from the pinned commit, real check executable version, enumerated CTest suites, baseline outcomes, wall time and hardware/toolchain. A PATH check is not a build. |
| M1 Native read-only diagnostics | Use the exact installed version's typed native async checks where the host supports them. CLI is a separately tested saved-file adapter, not a duplicate engine. Connect a real Codex client over local stdio with bounded inputs and no remote service. | From one allowlisted reference project and immutable saved revision, inspect project/net data and run real ERC/DRC. Same results as direct KiCad on good and intentionally broken fixtures, explicit errors/cancel/missing dependency behavior, no design-file changes. |
| M2 Shared state, perception and reversible write | Expose a revision-bound graph derived from the native document, plus renderer mapping from visual picks to native coordinates and object IDs. Do not create a second authoritative database. | Query, mapped view and checks share one revision. Preview and approve one narrowly scoped edit, validate preconditions again, commit once, reload and undo. Crash/reconnect reads back the native state before retrying. |
| M3 Professional UI and broader capability parity | Add contextual native UI, searchable catalog, validated batches, sourced design intent, safe parallel snapshot reviews and measured interchangeability. | Publish an internal per-operation coverage matrix for GUI/CLI/IPC/MCP/headless. Measure results and resource use on reference projects. No dynamic execution or arbitrary project paths. |
| M4 Engineering and ecosystem | Separately gate parameter blocks, optimization, solver and plugin interfaces, assembly/testability and manufacturing outputs. | Verified component evidence, numerical benchmarks, hard constraints not relaxed, artifacts independently reviewed, reproducible package and licensing review before distribution. |

## Contracts A01–A04 (proposed, not implemented)

- **A01 identity and units:** The native document and its commit/undo system remain authoritative. All query, finding, visual pick and proposal payloads carry project/document identity and revision. Use native UUID and hierarchical instance identity, named coordinate frame, units, axis convention and layer IDs. Pixel coordinates alone do not mutate a board.
- **A02 saved versus live:** A saved snapshot and unsaved editor buffer are distinct sources. Never silently save or use one in place of the other. Preserve relative child sheets, project settings, rules and resource context. Preserve source evidence and native item IDs where supported. Missing data and engine errors must not be reported as success.
- **A03 boundary:** A typed, versioned engineering service shared by interactive UI and headless callers. Reuse supported IPC runners before adding code. MCP is a narrow, local-by-default adapter. Treat all external text as data, enforce permissions in the server, bound work, and distinguish inspection, proposal and commit. Compatibility claims require actual client negotiation and runtime tests.
- **A04 collaboration:** Concurrent analysis uses immutable snapshots; conflicting changes serialize. Proposed changes carry expected revision and deterministic validation policy. Commit only exact authorized operations; native transaction or no mutation. Use structured provenance without secrets; test approval, stale requests, failure, rollback and recovery.

## Release boundary

A passing ERC or DRC does not certify circuit behavior, signal integrity, thermal behavior, EMC, fabrication, assembly or test coverage. Engineering references require revision and source fidelity, verified limits rather than typical values, and test criteria beyond CAD checks. Preserve upstream notices and applicable source and third-party redistribution obligations. No upstream issue, push, fork publish or release is implied by this local work.


## Advanced acceptance benchmark

[Six-layer Artix-7 board](BENCHMARK-ARTIX7.json): staged requirements-to-manufacturing workflow with live review. This is a future benchmark, not a completed design or an acceptance claim.


[Native live preview and Undo contract](LIVE-PREVIEW-CONTRACT.md) specifies exact approval and a pinned PCB verification fixture. It is not an implemented GUI feature.


[Read-only schematic net snapshot](../alam-cad/semantic_snapshot/README.md) is a bounded projection of KiCad protobuf messages, validated on fixtures with the pinned descriptors. An immutable native KiCad host, direct engine parity and MCP exposure are not verified.
