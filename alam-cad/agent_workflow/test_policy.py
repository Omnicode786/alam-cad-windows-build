# SPDX-License-Identifier: GPL-3.0-or-later
"""Host policy tests with a double; they do not run native KiCad or prove an editor mutation."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest

from agent_workflow.policy import (Approval, Checkpoint, CheckReport, Live, Pose, Readback,
                                   Receipt, Stale, Stop, Workflow)


P, D = "test-project", "test-board"
ITEM = "41f58f26-69b2-4013-9ced-ce45d37609b2"
A, B, C, E = "a"*64, "b"*64, "c"*64, "e"*64


class Host:
    def __init__(self):
        self.live = Live(P,D,"epoch-1",1,A,B,False)
        self.pose = Pose(5,7)
        self.available = True
        self.can_move = True
        self.disposition = "committed"
        self.calls = 0
        self.ack = True
        self.durable_receipt = None
        self.on_send = None
        self.gate = None
        self.previous = None
        self.isolated = False
        self.outcomes = {}
        self.checks = []
        self.check_hook = None

    def inspect(self, project, document):
        if not self.available:
            raise OSError("disconnected")
        return self.live

    def read_item(self, project, document, item):
        return Readback(self.live,item,self.pose)

    def allows(self, live, kind):
        return self.can_move

    def approval(self, i):
        if self.gate:
            self.gate.wait(timeout=10)
        return Approval("approval-"+i.operation,i.operation,i.plan_sha)

    def dispatch_once(self, i, a):
        self.calls += 1
        if self.on_send:
            self.on_send()
        # Stand-in for the native final CAS; never implement this as a Python-only check in production.
        if self.live != i.base or self.pose != i.before:
            raise RuntimeError("base changed")
        if self.disposition == "committed":
            self.live = replace(self.live,revision=self.live.revision+1,dirty=True)
            self.pose = i.after
        elif self.disposition == "rolled_back":
            self.live = replace(self.live,revision=self.live.revision+1)
        self.previous = i
        self.durable_receipt = Receipt("receipt-"+i.operation, i.operation, i.plan_sha, i.item,
                                       i.base,self.live,self.disposition)
        if not self.ack:
            raise OSError("acknowledgment lost")

    def receipt(self, i):
        return self.durable_receipt if self.ack else None

    def checkpoint(self, live):
        if self.isolated:
            return Checkpoint(live,C,"authorized_isolated")
        if live.dirty:
            return None
        return Checkpoint(live,live.saved_sha,"saved")

    def check(self, kind, cp):
        self.checks.append(kind)
        r = CheckReport(kind,cp.live,cp.manifest_sha,E,B,self.outcomes.get(kind,"clean"))
        return self.check_hook(r) if self.check_hook else r


class Fixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name).resolve()
        self.h = Host()
        self.w = Workflow(self.h,self.dir)
        self.g = self.w.start(P,D,E)

    def v(self):
        return self.w.status(self.g)[0]

    def state(self):
        return self.w.status(self.g)[1]

    def plan(self):
        return self.w.propose_move(self.g,self.v(),ITEM,2_000_000,0)

    def commit(self):
        self.plan()
        return self.w.apply(self.g,self.v())

    def test_discover_explicit_project_only(self):
        self.assertEqual(self.w.resume(P,D),self.g)
        self.assertIsNone(self.w.resume(P,"new"))
        with self.assertRaisesRegex(Stop,"wrong_native_document"):
            self.w.start(P,"other",A)
        with self.assertRaisesRegex(Stop,"open_goal"):
            self.w.start(P,D,B)

    def test_controlled_parameters_only(self):
        for item,dx,dy in [(ITEM,0,0),(ITEM,5_000_001,0),(ITEM,True,0),("../relative",1,0)]:
            with self.subTest(dx=dx,item=item), self.assertRaises(Stop):
                self.w.propose_move(self.g,0,item,dx,dy)
        self.h.pose = Pose(1_000_000_000,2)
        with self.assertRaisesRegex(Stop,"coordinate"):
            self.plan()
        self.assertEqual(self.state(),"inspect")

    def test_disabled_capability(self):
        self.h.can_move = False
        with self.assertRaisesRegex(Stop,"not_advertised"):
            self.plan()
        self.assertEqual(self.h.calls,0)

    def test_approval_cannot_be_replaced_by_tool_boolean_or_old_plan(self):
        self.plan()
        for approval in [True,None,Approval("valid","other",B)]:
            self.h.approval = lambda i: approval
            with self.assertRaisesRegex(Stop,"bound_approval"):
                self.w.apply(self.g,self.v())
        self.assertEqual(self.h.calls,0)

    def test_single_dispatch_durable_before_native_readback(self):
        self.plan()
        def peek():
            fresh = Workflow(self.h,self.dir)
            self.assertEqual(fresh.status(self.g)[1],"in_flight")
            self.assertEqual(fresh.history(self.g)[-1][1],"intent_durable")
        seen = []
        def observe():
            peek()
            seen.append(True)
        self.h.on_send = observe
        self.w.apply(self.g,self.v())
        self.assertEqual(seen,[True])
        self.assertEqual((self.h.calls,self.state(),self.h.pose),(1,"readback",Pose(2_000_005,7)))
        self.assertEqual([e[1] for e in self.w.history(self.g)],
                         ["bound","planned","intent_durable","native_committed"])
        with self.assertRaises(Stop):
            self.w.apply(self.g,self.v())

    def test_native_editor_concurrent_change_during_approval(self):
        self.plan()
        original = self.h.approval
        def raced(i):
            self.h.pose = Pose(4,8)
            self.h.live = replace(self.h.live,revision=2)
            return original(i)
        self.h.approval = raced
        with self.assertRaisesRegex(Stop,"stale_native_preview"):
            self.w.apply(self.g,self.v())
        self.assertEqual(self.h.calls,0)

    def test_host_reconnect_planned_can_use_same_ticket_base(self):
        self.plan()
        self.w = Workflow(self.h,self.dir)
        self.assertEqual(self.w.resume(P,D),self.g)
        self.w.apply(self.g,self.v())
        self.assertEqual((self.state(),self.h.calls),("readback",1))

    def test_two_host_connections_race(self):
        v = self.plan()
        other = Workflow(self.h,self.dir)
        self.h.gate = threading.Barrier(2)
        def run(w):
            try:
                return w.apply(self.g,v)
            except Stale:
                return "stale"
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(run,(self.w,other)))
        self.assertEqual(results.count("stale"),1)
        self.assertEqual((self.state(),self.h.calls),("readback",1))

    def test_lost_ack_never_replays_even_after_process_reopen(self):
        self.h.ack = False
        self.commit()
        self.assertEqual(self.state(),"reconcile")
        other = Workflow(self.h,self.dir)
        v = self.v()
        self.assertEqual(other.reconcile(self.g,v),v)
        for op in (other.apply,other.close,other.rebind):
            with self.assertRaises(Stop):
                op(self.g,v)
        with self.assertRaises(Stop):
            other.propose_move(self.g,v,ITEM,-1,0)
        self.h.ack = True
        other.reconcile(self.g,v)
        self.assertEqual((self.h.calls,self.state()),(1,"readback"))

    def test_ack_return_without_receipt_does_not_prove_commit(self):
        self.h.receipt = lambda i: None
        self.commit()
        self.assertEqual(self.state(),"reconcile")
        self.assertEqual(self.h.calls,1)

    def test_receipt_for_other_operation_or_item_or_revision_is_not_evidence(self):
        self.h.ack = False
        self.commit()
        r = self.h.durable_receipt
        bad = [replace(r,operation="wrong"),replace(r,item="other"),replace(r,plan_sha=A),
               replace(r,post=replace(r.post,epoch="other")),replace(r,outcome="unknown")]
        for candidate in bad:
            self.h.receipt = lambda i: candidate
            self.w.reconcile(self.g,self.v())
            self.assertEqual(self.state(),"reconcile")
        self.h.receipt = lambda i: r
        self.h.pose = Pose(12,14)
        self.w.reconcile(self.g,self.v())
        self.assertEqual(self.state(),"reconcile")

    def test_offline_or_editor_reopen_with_unresolved_intent_blocks(self):
        self.h.ack = False
        self.commit()
        self.h.ack = True
        self.h.available = False
        self.w.reconcile(self.g,self.v())
        self.assertEqual(self.w.resume(P,D),self.g)
        self.h.available = True
        self.h.live = replace(self.h.live,epoch="epoch-2",revision=1)
        self.w.reconcile(self.g,self.v())
        with self.assertRaises(Stop):
            self.w.rebind(self.g,self.v())
        self.assertEqual(self.state(),"reconcile")

    def test_known_denial_and_rollback_each_require_fresh_proposals(self):
        for outcome in ("denied","rolled_back"):
            self.h.disposition = outcome
            self.commit()
            self.assertEqual(self.state(),"retryable")
            self.assertEqual(self.h.pose,Pose(5,7))
            with self.assertRaises(Stop):
                self.w.apply(self.g,self.v())
        operations = [e[2]["operation"] for e in self.w.history(self.g) if e[1] == "intent_durable"]
        self.assertEqual(len(set(operations)),2)

    def test_rollback_receipt_cannot_hide_unrestored_saved_state(self):
        self.h.disposition = "rolled_back"
        self.h.ack = False
        self.commit()
        self.h.ack = True
        self.h.live = replace(self.h.live,saved_sha=C)
        self.h.durable_receipt = replace(self.h.durable_receipt,post=self.h.live)
        self.w.reconcile(self.g,self.v())
        self.assertEqual(self.state(),"reconcile")

    def test_explicit_rebind_invalidates_plan_and_uses_clean_saved_epoch(self):
        v = self.plan()
        self.h.live = replace(self.h.live,epoch="epoch-2")
        with self.assertRaisesRegex(Stop,"stale_native_base"):
            self.w.apply(self.g,v)
        self.h.live = replace(self.h.live,saved_sha=C)
        with self.assertRaisesRegex(Stop,"checkpoint_recovery"):
            self.w.rebind(self.g,v)
        self.h.live = replace(self.h.live,saved_sha=A)
        self.w.rebind(self.g,v)
        with self.assertRaises(Stale):
            self.w.apply(self.g,v)
        self.assertNotIn("plan",self.w.status(self.g)[2])

    def test_dirty_editor_cannot_verify_old_disk_snapshot(self):
        self.commit()
        with self.assertRaisesRegex(Stop,"verification_blocked"):
            self.w.verify_saved(self.g,self.v())
        self.assertEqual(self.state(),"blocked")
        self.assertEqual(self.h.checks,[])
        self.h.isolated = True
        self.w.verify_saved(self.g,self.v())
        cp = self.w.status(self.g)[2]["checks"]["checkpoint"]
        self.assertEqual((self.state(),cp["mode"],cp["manifest_sha"]),("checked","authorized_isolated",C))
        self.assertEqual(cp["live"]["saved_sha"],A)

    def test_explicit_save_same_revision_then_exact_native_reports_and_close(self):
        self.commit()
        self.h.live = replace(self.h.live,saved_sha=C,dirty=False)
        self.w.verify_saved(self.g,self.v())
        self.assertEqual(self.h.checks,["erc","drc","parity"])
        self.assertEqual(self.state(),"checked")
        self.w.close(self.g,self.v())
        self.assertIsNone(self.w.resume(P,D))
        self.assertNotEqual(self.w.start(P,D,A),self.g)

    def test_wrong_digest_even_same_revision_blocks(self):
        self.h.check_hook = lambda r: replace(r,manifest_sha=C)
        with self.assertRaisesRegex(Stop,"verification_blocked"):
            self.w.verify_saved(self.g,self.v())
        self.assertEqual(self.state(),"blocked")
        with self.assertRaises(Stop):
            self.w.close(self.g,self.v())

    def test_failed_reverification_invalidates_previous_clean_pass(self):
        self.w.verify_saved(self.g,0)
        self.h.check_hook = lambda r: replace(r,live=replace(r.live,revision=2))
        with self.assertRaises(Stop):
            self.w.verify_saved(self.g,self.v())
        self.assertEqual(self.state(),"blocked")
        self.assertNotIn("checks",self.w.status(self.g)[2])

    def test_unknown_and_findings_remain_distinct(self):
        self.h.outcomes = {"drc":"findings"}
        self.w.verify_saved(self.g,self.v())
        self.assertEqual(self.state(),"findings")
        self.h.outcomes = {"parity":"unavailable"}
        self.w.verify_saved(self.g,self.v())
        self.assertEqual(self.state(),"blocked")
        with self.assertRaises(Stop):
            self.w.close(self.g,self.v())

    def test_changed_project_during_readonly_checks_cannot_reach_review(self):
        def race(r):
            if r.kind == "parity":
                self.h.live = replace(self.h.live,revision=2)
            return r
        self.h.check_hook = race
        with self.assertRaisesRegex(Stop,"verification_blocked"):
            self.w.verify_saved(self.g,0)
        self.assertEqual(self.state(),"blocked")

    def test_external_disk_changes_require_explicit_rebind(self):
        self.h.live = replace(self.h.live,saved_sha=C)
        with self.assertRaises(Stop):
            self.w.verify_saved(self.g,self.v())
        self.w.rebind(self.g,self.v())
        self.w.verify_saved(self.g,self.v())
        self.h.live = replace(self.h.live,saved_sha=A)
        with self.assertRaisesRegex(Stop,"checkpoint_changed_before_close"):
            self.w.close(self.g,self.v())

    def test_real_process_death_after_durable_intent_no_automatic_replay(self):
        self.plan()
        script = """import sys
sys.path.insert(0,sys.argv[3])
from agent_workflow.test_policy import Host
from agent_workflow.policy import Workflow
import os,sys
from pathlib import Path
h=Host()
h.dispatch_once=lambda *x:os._exit(73)
w=Workflow(h,Path(sys.argv[1]))
w.apply(sys.argv[2],1)
"""
        r = subprocess.run([sys.executable,"-I","-B","-c",script,str(self.dir),self.g,str(Path(__file__).resolve().parents[1])],
                           cwd=Path(__file__).resolve().parents[1],timeout=45)
        self.assertEqual(r.returncode,73)
        other = Workflow(self.h,self.dir)
        self.assertEqual(other.status(self.g)[1],"in_flight")
        other.reconcile(self.g,self.v())
        self.assertEqual((self.state(),self.h.calls),("reconcile",0))
        with self.assertRaises(Stop):
            other.apply(self.g,self.v())

    def test_used_approval_ticket_never_authorizes_another_operation(self):
        self.h.disposition = "denied"
        self.h.approval = lambda i: Approval("same-ticket",i.operation,i.plan_sha)
        self.commit()
        self.plan()
        with self.assertRaisesRegex(Stop,"ticket_already_consumed"):
            self.w.apply(self.g,self.v())
        self.assertEqual(self.h.calls,1)

    def test_catalog_changes_between_sessions_invalidate_plan(self):
        self.plan()
        self.h.live = replace(self.h.live,catalog_sha=A)
        with self.assertRaisesRegex(Stop,"stale_native_base"):
            self.w.apply(self.g,self.v())
        self.assertEqual(self.h.calls,0)

    def test_cannot_chain_commits_or_evade_postchecks_by_rebinding(self):
        self.commit()
        with self.assertRaisesRegex(Stop,"verify_last_revision"):
            self.plan()
        self.w.rebind(self.g,self.v())
        with self.assertRaisesRegex(Stop,"verify_last_revision"):
            self.plan()
        self.h.isolated = True
        self.h.outcomes = {"drc":"findings"}
        self.w.verify_saved(self.g,self.v())
        self.plan()
        self.assertEqual(self.state(),"planned")

    def test_no_model_write_or_receipt_endpoints_registered(self):
        public = {name for name in vars(Workflow) if not name.startswith("_")}
        self.assertEqual(public,{"start","resume","status","history","propose_move",
                                 "apply","reconcile","rebind","verify_saved","close"})
        self.assertFalse(hasattr(Workflow,"accept_receipt"))
        self.assertFalse(hasattr(Workflow,"mark_success"))


if __name__ == "__main__":
    unittest.main()
