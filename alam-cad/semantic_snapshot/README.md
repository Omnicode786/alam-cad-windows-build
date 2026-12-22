# Read-only schematic net membership (contract v1)

This small Python adapter translates one pinned **native** operation: `GetSchematicNetlist`. It does not parse schematic drawings, match labels, infer connectivity or implement a second net engine. It neither modifies design files nor registers an MCP tool.

## What comes back

`inspect_saved(project_id, expected_sha256, *, open_saved, wire)` returns an immutable `NetSnapshot`: operator project ID, echoed native project name, schematic document kind, the saved manifest revision, and per-net native sheet/subgraph entries. Each entry preserves the sheet's ordered KIID path, human-readable sheet path and item KIIDs. The item's instance identity includes its sheet KIID path: two instances of a repeated sheet can contain the same item UUID. The project name is also display data, not the allowlist key. Sorting normalizes representation only; equal labels, item IDs or sheet paths never cause records to merge.

This is native **membership**, not a net ID, wire-to-pin edge list, bus graph, electrical proof, or pin metadata. No invented types, coordinates, persistent net UUIDs or per-edge explanations. An explicit successful reply can have zero nets. Unavailable, busy, corrupt, stale, oversized or failed results are errors, never successful empty data. Text in returned names and human-readable paths is project-authored data, not instructions.

## Trusted host boundary (not yet implemented)

- A trusted host supplies the generated wire descriptors and an `open_saved` context manager keyed by a server-side allowlist. The request specifies only a project alias and expected revision. Paths, credentials, descriptors, RPC methods and host selection are not client inputs.
- The host must compute the revision over the *same* approved saved file manifest as diagnostics, isolate the corresponding unmodified snapshot in an exclusive native instance, bind the exact project name/path and verified instance token, and keep the model immutable for the full lease. Native paths are used only for binding and not exposed in the resulting record. If the host cannot guarantee this, it must refuse the lease. Supplying `SavedLease` explicitly asserts that invariant; constructing it does not establish it. This is not for inspecting arbitrary mutable editors.
- The wire-level native request is unfiltered and does not select an individual sheet. The response must match instance token, success status, expected Any message type and the complete echoed document (including path). The pinned native API does **not** supply a revision; its instance token identifies a process, not a design version.
- Implementations of the one-shot `exchange` callback must enforce the supplied 10s deadline and 512 KiB cap at transport ingress, not after allocating a full response. The adapter rechecks the cap and bounds the projection at 1,024 nets, 2,048 sheet groups, 8,192 item references and hierarchy depth 64. Exceeding a bound rejects the whole snapshot; no implicit truncation. A host must separately bound native process resources and startup/lease lifetime. Do not log raw native messages, paths or instance tokens.
- No local daemon/GUI, sockets, MCP handler, trusted immutable host or live-editor revision protocol are configured by this module. File/hash immutability and native engine parity remain **unverified**; do not enable the semantic tool on the strength of fixture results alone.

## Check locally

From the repository root, use a Python with `protobuf` exposing `message_factory.GetMessageClass`, plus a matching `protoc` on PATH (set `PROTOBUF_INCLUDE` to the standard protobuf include directory if not autodetected):

```
python -B -m unittest discover -s alam-cad/semantic_snapshot -p test_net_snapshot.py -v
```

The tests compile descriptors **from this checkout** in a temporary directory, send actual serialized `ApiRequest` bytes through a synthetic local exchange, and decode actual `ApiResponse` bytes. No compiled files are checked in. Grouping, aliases, nested sheet KIIDs, deterministic output, native error statuses, wrong instance/document/type, stale/unbound revisions, malformed frames and limits are exercised. This tests the adapter's wire contract, **not** a running KiCad instance or real fixture connectivity.

## Pinned source anchors

Checkout `1f667ac525d6b29f66e28f75daefec7ee619c571`:

- `api/proto/common/envelope.proto`: request/response Any, instance tokens and status codes.
- `api/proto/common/types/base_types.proto`: document, project, sheet path and KIID.
- `api/proto/schematic/schematic_commands.proto` and `schematic_types.proto`: request, result and memberships.
- `eeschema/api/api_handler_sch.cpp`: `validateDocumentInternal`, `handleGetSchematicNetlist`. The chosen engine may rebuild its derived connectivity before responding; legacy and engine paths apply native filtering.
- `eeschema/api/api_sch_utils.cpp` and `common/api/api_utils.cpp`: native sheet instance KIID packing.
- `qa/tests/eeschema/test_sch_api_handler.cpp`: upstream C++ checks for hierarchy, filters, engine selection, error/retry. Source evidence only; these tests were not run for this adapter.

Next native test: an isolated instance on the pinned build, the `hierarchy_aliases` fixture, and membership comparisons against the C++ results from that same saved revision. Record the exact native executable build and effective connectivity backend (legacy vs. new engine) as provenance alongside the saved revision. Confirm the legacy graph is initialized and current before a legacy comparison, since only the new-engine handler rebuilds before answering. If both backends are supported, run and record these tests for each; unknown or mismatched backend provenance is not acceptable for enabling the live tool. Deliberately attempt a stale revision and a second same-name project in another location; neither should be accepted.

