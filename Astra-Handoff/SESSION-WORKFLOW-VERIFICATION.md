# Restartable edit workflow: evidence and remaining gates

The SQLite policy in `alam-cad/agent_workflow/policy.py` is a local host component, not a production editor writer. From the `alam-cad/` source directory run:

```text
python -B -m unittest -v agent_workflow.test_policy
```

On the Windows review host 27/27 tests passed on 22 December 2026. Coverage includes a second host racing the first, killing and restarting the host after durable in-flight intent, interrupted acknowledgement, invalid approvals, stale plan or editor epochs, changed disk checkpoints, lost/invalid receipts, and exact saved-revision tests. These tests use controlled fixture values, including for native approvals, receipts and checking. They do not establish working live edits in either the installed desktop product or the next candidate.

The [native V3 fixture](MCP-NATIVE-PLACEMENT-V3.md) and [overall acceptance contract](SESSION-WORKFLOW-CONTRACT.md) are distinct gates. Test actual native approval, exactly one editor change, state readback, GUI refresh, undo and redo, reconnect and saved-checkpoint diagnostics in a rebuilt, enrolled QA editor before enabling any general-purpose write path. Do not infer hardware safety, general routing or fabrication readiness from a policy test.
