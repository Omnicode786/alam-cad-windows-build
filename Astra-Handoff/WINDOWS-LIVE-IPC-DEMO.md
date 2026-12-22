# Windows native editing: first live Codex demonstration

**Result:** A real Codex prompt moved one existing silkscreen label in an open Windows ALAM CAD PCB editor, using MCP and the editor’s native IPC interface. This was an isolated experiment on a disposable copy of the public [basic test board](../qa/data/cli/basic_test/basic_test.kicad_pcb), **not** a production editing capability.

## What happened

| Check | Observed result |
| --- | --- |
| Refuse an unsafe starting point | The first open demo contained unsaved changes. Inspection refused to prepare a write. Its editor and unsaved work were left intact; nothing was saved, closed or discarded to get a passing result. |
| Bind an independent editor | A fresh copy of the fixture was opened under a distinct name, process, settings directory and process-local `TEMP`/`TMP`. The GUI created its own local NNG IPC endpoint. Read-only checks matched the expected application image, native peer process, instance, exact project directory, board filename and one fixture item. |
| Preview the edit | The SDK discovered `inspect_demo_label` and `move_demo_label`. Inspection returned a scoped preview: `AWESOME LPF`, front silkscreen, **(207, 140) → (209, 140) mm**. No board write occurred during preview. |
| Apply from Codex | Codex called the disposable MCP wrapper for the exact preview. Native `BeginCommit`, a one-item `UpdateItems`, and `EndCommit(CMA_COMMIT)` completed. Native readback matched the expected serialized item with only its X position changed. |
| Check the result | The running model reported **(209, 140) mm** and unsaved changes. The fixture board’s on-disk SHA-256 matched its pre-edit value; the demonstrated action did not save the board. A read-only follow-up also identified a visible native `3D Viewer` window in the same editor process. |

## Reproduction prerequisites and gates

1. Use the verified Windows candidate based on KiCad `1f667ac525d6b29f66e28f75daefec7ee619c571`, a running GUI PCB editor, and a **fresh disposable** project/board/schematic from the public fixture. Keep the original fixture read-only. The trial used a local, demo-only MCP stdio wrapper with the [Python SDK pinned to 2.4.0](../alam-cad/mcp_stdio/requirements.txt), the packaged native NNG transport, and protobuf descriptors generated from that same [API source](../api/proto). The wrapper and one-shot client were local QA tools, not part of the installed product.
2. Enable the native IPC server only in the disposable editor’s isolated profile. Launch that editor with a unique child-process temp directory, rather than reusing an existing GUI socket or changing system settings. Never use the first editor to answer as proof of identity. Verify the native peer belongs to the expected process and build, bind the returned instance, and use `GetOpenDocuments` to check the exact project path and board name before inspecting anything else.
3. Use `GetDocumentModifiedState` to require a clean starting model. `GetItemsById` must resolve precisely the expected fixture UUID, parent, front-silkscreen text, unlocked state and starting position. Compare the complete serialized item, not screen coordinates or text alone. Reject an unexpected document, busy editor, stale preview, wrong item, or changed fixture. Do not edit the disposable board concurrently with the test.
4. Through Codex, inspect first; then request only the reviewed +2 mm X move. The demo wrapper accepts no paths, layers, arbitrary commands, replacement items, or requested positions. Recheck the bound state immediately before and after beginning the native transaction. Require success on the individual update, not just the outer response. Check the staged item, then push a single named commit. A known failed staged postcondition may be dropped through the matching transaction; an ambiguous transport or commit reply is not grounds to retry or issue Undo. A one-shot guard prevents replay.
5. Independently verify the same instance, document, item identity, and final serialized state via native IPC, and compare the board file hash before/after. Record GUI presence, rendered pixels, undo history, and persisted-file status as **separate** results. No save or Undo is required to observe this in-memory demonstration.

API anchors: [editor protobuf commands](../api/proto/common/commands/editor_commands.proto), [transaction handling](../common/api/api_handler_editor.cpp), [PCB item access, update and push](../pcbnew/api/api_handler_board.cpp), [open-document identity](../pcbnew/api/api_handler_pcb.cpp), and [socket selection](../common/api/api_server.cpp). See the [live-preview contract](LIVE-PREVIEW-CONTRACT.md) and the separate [detached native rehearsal](../alam-cad/editing/README.md).

## What this does not prove

- The preview is bound to an observed editor instance and item snapshot; it is **not an atomic model-revision compare-and-swap**. Native begin, update and end are separate requests. Nothing here makes concurrent edits to a real user board safe.
- This is not a production write tool. The distributed ALAM CAD MCP diagnostics interface remains read-only. The one-shot demo does not implement general schematic creation, placement, routing, FPGA-board generation or manufacturing signoff.
- A native commit and correct model readback do not prove that a particular frame was rendered, that a 3D model loaded, or that exactly one usable GUI Undo entry exists. Pixel/presentation and Undo/Redo round-trip acceptance were not established by this experiment. The native IPC schema does not expose an Undo-stack query.
- This did not establish a successful disk save, a new DRC result for the edited in-memory state, or any electrical change. Saved-snapshot ERC/DRC/parity and their fixtures have [separate evidence](NATIVE-TRANSPORT-VERIFICATION.md).
