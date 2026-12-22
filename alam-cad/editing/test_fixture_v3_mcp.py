# SPDX-License-Identifier: GPL-3.0-or-later
"""Durability/guard tests with an explicit fake editor + SDK stdio fail-closed discovery."""
from pathlib import Path
from types import SimpleNamespace as N
import importlib.util, json, shutil, sys, tempfile, unittest, uuid
ROOT=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location("placement_qa",ROOT/"fixture_v3_mcp.py")
host=importlib.util.module_from_spec(spec);spec.loader.exec_module(host)
T=host.T
class FP:
    def __init__(self,p):
        x,y,a=p;self.position=N(x_nm=x,y_nm=y);self.orientation=N(value_degrees=a)
    def SerializeToString(self,deterministic=False):return f"{self.position.x_nm}:{self.position.y_nm}:{self.orientation.value_degrees}".encode()
def pos(p):return N(position=N(x_nm=p[0],y_nm=p[1]),degrees=p[2])
class Fake:
    def __init__(self,r):
        self.root=r;self.project=r/"fixture";shutil.copytree(T.FIX,self.project)
        self.token="test-epoch";self.rev=1;self.p=host.START;self.sent=0;self.mode="ok";self.cb=None
    def document(self):return FP((0,0,0))
    def read(self,d):return FP(self.p)
    def modified(self,d):return 1 if self.rev==1 else 2
    def step(self,kind,d=None,revision=None,op=None,proposal=None):
        before=self.p;after=self.p;ticket=""
        if kind=="InspectReviewFootprintV3":s=1
        elif kind=="PreviewReviewFootprintStepV3":
            s=2;self.ticket=ticket=str(uuid.uuid4());self.next=after=host.MOVED if op=="move" else host.TURNED
        else:
            assert proposal==self.ticket;self.sent+=1
            if self.cb:self.cb()
            if self.mode=="cancel":s=9
            else:
                self.p=after=self.next;self.rev+=1;s=3;ticket=self.ticket
                if self.mode=="lost_reply":raise T.Stop("test lost native reply")
        return N(status=s,item=N(value=T.ITEM),proposal_id=ticket,observed_revision=self.rev,before=pos(before),destination=pos(after))
class Receipts(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.ch=Fake(Path(self.tmp.name));self.w=host.Workflow(self.ch)
    def tearDown(self):self.w.db.close();self.tmp.cleanup()
    def test_ordered_move_rotate_readback(self):
        with self.assertRaises(T.Stop):self.w.preview("rotate")
        for op,pose in [("move",host.MOVED),("rotate",host.TURNED)]:
            r=self.w.preview(op);self.assertEqual(self.w.apply(r["review_id"])["pose_nm_degrees"],list(pose))
            with self.assertRaises(T.Stop):self.w.apply(r["review_id"])
        self.assertEqual(self.ch.sent,2)
    def test_crash_after_native_commit_stops_restart_replay(self):
        r=self.w.preview("move")["review_id"];self.ch.mode="lost_reply"
        with self.assertRaises(T.Stop):self.w.apply(r)
        other=host.Workflow(self.ch)
        try:
            self.assertEqual(other.inspect()["steps"][0]["phase"],"uncertain")
            with self.assertRaises(T.Stop):other.apply(r)
            with self.assertRaises(T.Stop):other.preview("rotate")
        finally:other.db.close()
        self.assertEqual(self.ch.sent,1)
    def test_second_submitter_cannot_dispatch(self):
        r=self.w.preview("move")["review_id"];other=host.Workflow(self.ch)
        def concurrent():
            with self.assertRaises(T.Stop):other.apply(r)
        self.ch.cb=concurrent
        try:self.w.apply(r)
        finally:other.db.close()
        self.assertEqual(self.ch.sent,1)
    def test_changed_epoch_refuses_before_dispatch(self):
        r=self.w.preview("move")["review_id"];self.ch.token="another"
        with self.assertRaises(T.Stop):self.w.apply(r)
        self.assertEqual(self.ch.sent,0)
    def test_cancel_and_stale_refuse(self):
        r=self.w.preview("move")["review_id"];self.ch.mode="cancel"
        self.assertEqual(self.w.apply(r)["status"],"refused")
        with self.assertRaises(T.Stop):self.w.apply(r)
        self.assertEqual(self.ch.sent,1)
    def test_disk_edit_refused(self):
        r=self.w.preview("move")["review_id"];(self.ch.project/T.BOARD).write_text("changed synthetic copy")
        with self.assertRaises(T.Stop):self.w.apply(r)
        self.assertEqual(self.ch.sent,0)
class SDK(unittest.TestCase):
    def test_real_stdio_without_bound_editor(self):
        import anyio
        from mcp import Client,StdioServerParameters
        async def verify():
            p=StdioServerParameters(command=sys.executable,args=["-I","-B",str(ROOT/"fixture_v3_mcp.py"),"serve"])
            with anyio.fail_after(30):
                async with Client(p) as cli:
                    tools=await cli.list_tools()
                    self.assertEqual(set(x.name for x in tools.tools),set(host.NAMES))
                    res=await cli.call_tool("fixture_inspect");self.assertTrue(res.is_error)
                    self.assertEqual(res.structured_content["status"],"no_bound_fixture")
        anyio.run(verify)
if __name__=="__main__":unittest.main(verbosity=2)
