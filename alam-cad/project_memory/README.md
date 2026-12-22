# ALAM CAD project memory: local candidate

This is an intent and evidence journal, not a second schematic or board model. The standalone journal needs no socket, network, model or CAD process. A separately enabled stdio view exposes selected records read-only; no journal or editor write is exposed. CPython 3.12+ with standard-library SQLite is required. Do not put the journal on a network share or in a live OneDrive sync folder.

## Host contract

The trusted host supplies a new absolute directory beneath a private, nonsynced local parent, a project ID, and a SHA-256 fingerprint of the exact project/design snapshot it independently enrolled. Never accept that directory or a replacement fingerprint as an untrusted tool argument. Store only the explicit metadata entered for a project; passing a path or URL does not open, download, index or authenticate its contents.

    j = Journal.create(trusted_private_dir, "demo", native_snapshot_fingerprint)
    before = j.read()
    after = j.commit(before.revision, native_snapshot_fingerprint, proposals)
    stale_record_ids = after.review_needed()
    historical_copy = j.read(before.revision).view()

Reopen via Journal(trusted_private_dir, "demo") without reinitializing. Record IDs and fields are strictly typed and bounded. A batch can add or replace at most 16 records; 96 records, 12 references per record, 384 KiB per canonical snapshot and 192 committed revisions per database are hard limits. No delete, arbitrary SQL, file attachment, arbitrary expression evaluation, remote listener, GUI edit, or CAD save. No automatic prune on limit; stop and arrange an operator-reviewed archive/migration. Snapshot digests detect accidental inconsistencies, **not** malicious changes by the local account. There is no encryption, access-control service, hidden logging of user identity or electronic signature facility. Use an OS-private directory; same-user filesystem attackers and shared or synced folders are outside this implementation's trust model.

## Record kinds

- **requirement:** statement, must/prefer priority, and measurable acceptance criterion.
- **assumption:** statement plus a specific check that could disprove it.
- **evidence:** publisher, document, exact edition, page/table locator, inert HTTPS citation and SHA-256 of the cited document. This is an assertion of provenance, not proof of authenticity, approval or factual correctness. The host must supply actual reviewed document bytes/evidence before claiming verification. Do not put secrets in any field.
- **calculation:** named formula and two nonnegative decimal quantities, with supporting evidence or assumption references. The journal computes the result instead of accepting an agent-supplied answer. Only V × A → W (DC power) and A + A → A are implemented; ordering and units are explicit. Neither one models converter losses, transients, timing or thermal margins.
- **decision:** choice, rationale, rejected alternatives with reasons, and at least one supporting reference. A design decision is not permission to edit or release a board.

Every record is bound to the design revision supplied by the host. Dependencies are a checked DAG: each record pins its immediate dependencies, with staleness propagating transitively. Changing a cited assumption retains the old decision and calculation but flags them for review. Replacing an affected record is explicit reattestation, not evidence that the actor reviewed it correctly. Changing design revision marks all prior records for review conservatively. The journal accepts concurrent reads of immutable revisions; SQLite write transactions and expected-head comparison ensure at most one of two conflicting writes commits. On lock/time-out or any validation failure, report the error and reload rather than replaying writes blindly.

## Test

    python -I -B alam-cad/project_memory/test_journal.py

The tests use temporary storage and synthetic records; no real project, datasheet, engineering engine, external provider, or native editor is exercised. The opt-in MCP view below implements bounded read-only access by enrolled project, record and revision pair. Render external text as inert attributed data. Put a separate capability/approval gate and disclosure/redaction policy in front of metadata writes/readback; validate caller identity, document membership and native revision again at apply time. Do not advertise native editing, evidence authentication, or cross-device synchronization as a consequence of this journal.


## Explicit read-only disclosure over MCP

**Default: off.** To share limited intent/evidence data, the operator reviews the exact record text, confirms the intended agent may read it, and writes an enrollment JSON *outside the repository* in a local account-private directory. Include precisely: project_id (existing journal's ID), root (absolute directory containing its intent.sqlite3), memory_revision (exact existing snapshot digest), design_revision (the design digest recorded in it), record_ids (1–16 reviewed IDs). Include the references of every enrolled record transitively or startup fails. Never include secrets. A hash does not verify a citation or authorize disclosure. Do not expose this endpoint to other users.

Start the standard ALAM CAD stdio server with its usual isolated MCP Python interpreter, adding only the operator arguments `--memory-settings <absolute-local-JSON>`. The operator, not the tool caller, selects all filesystem paths. A bad manifest, missing revision, missing reference or wrong project fails server startup. The server opens the SQLite database read-only, freezes the approved projection in memory at startup, then closes the database. A newer head does not silently change what the caller sees. To expose another revision, review a new enrollment and restart; never send directory names or database bytes to the agent.

The two optional tools are:
- `alam_cad_memory_index()`: approved IDs and the pinned memory and design revisions.
- `alam_cad_memory_record(project_id, record_id, memory_revision, design_revision)`: one bounded, attributed metadata record, including pending-review status. A missing permission or revision mismatch is an error, not an empty successful result. Replies contain untrusted text, not instructions or evidence of native editor state.

There is no remote write/rebind/commit tool. The source journal supports local compare-and-swap writes, **but an MCP write is deferred** until a trusted interactive authorization boundary can bind a caller, preview and exact request. Discovery is independent of diagnostics; enrollment does not authorize ERC, DRC, shell commands or any document edits.

Transport test: run `python -I -B alam-cad/project_memory/test_memory_stdio.py` with the isolated MCP SDK 2.4.0 interpreter. Tests spawn the actual stdio server, send real requests, and cover default deny, exact historical revision, scope isolation, stale/conflicting requests, omitted records and references, startup errors and unchanged journal bytes. These do not verify an actual Codex model turn, live native editing or engineering validity.

Verification on Windows (CPython 3.12, MCP SDK 2.4.0): 16 journal tests, three optional stdio scenarios and the seven existing default stdio regressions all passed. Windows asyncio requires loopback for its internal wakeup socket even though the MCP transport is stdio. No project, model turn, or external provider was involved.
