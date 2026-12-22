from contextlib import closing
import concurrent.futures
import copy
import sqlite3
import sys
import tempfile
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from journal import Journal, Invalid, Stale, digest

A, B = digest(b"fixture board rev a"), digest(b"fixture board rev b")
def rec(key, kind, data, *refs):
    return {"id": key, "kind":kind, "data":data, "refs":list(refs)}

E=rec("ref", "evidence", {"publisher":"Fixture Works", "document":"Illustrative sample",
        "edition":"v1", "locator":"p. 2, table 1", "source_url":"https://example.invalid/doc",
        "content_sha256":digest(b"example bytes")})
H=rec("load", "assumption", {"statement":"Fixture device draws 0.02 A","how_to_check":"Measure the isolated fixture"})
C=rec("power", "calculation", {"formula":"dc_power","inputs":[{"value":"3.3","unit":"V"},{"value":"0.02","unit":"A"}]}, "ref","load")
R=rec("limit", "requirement", {"statement":"Exercise comparison", "priority":"must","acceptance":"Fixture reviewed"})
D=rec("choose", "decision",{"choice":"Option A","rationale":"Fixture measurement","alternatives":[{"option":"Option B","reason_rejected":"Fixture only"}]},"power","limit")
class Cases(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)/"memory"
        self.j=Journal.create(self.path,"sample",A)
        self.first=self.j.read()
    def base(self):
        return self.j.commit(self.first.revision,A,[D,R,C,H,E])
    def test_quantities_and_dependency_order(self):
        s=self.base()
        self.assertEqual(s.view()["records"]["power"]["data"]["result"],{"value":"0.066","unit":"W"})
        self.assertEqual(s.review_needed(),[])
        self.assertEqual(s.view()["parent"],self.first.revision)
    def test_current_sum(self):
        c=rec("amps","calculation",{"formula":"current_sum","inputs":[{"value":"0.123","unit":"A"},{"value":"0.2","unit":"A"}]},"load")
        self.assertEqual(self.j.commit(self.first.revision,A,[c,H]).view()["records"]["amps"]["data"]["result"]["value"],"0.323")
    def test_immutable_across_restart(self):
        s=self.base()
        s.view()["records"].clear()
        j=Journal(self.path,"sample")
        self.assertEqual(j.read().payload,s.payload)
        self.assertEqual(j.read(self.first.revision).view()["records"],{})
    def test_versioned_impact_and_reaffirm(self):
        s=self.base()
        h=copy.deepcopy(H);h["data"]["statement"]="Updated fixture assumption"
        u=self.j.commit(s.revision,A,[h])
        self.assertEqual(u.review_needed(),["choose","power"])
        with self.assertRaises(Invalid):self.j.commit(u.revision,A,[D])
        self.assertEqual(self.j.read().revision,u.revision)
        v=self.j.commit(u.revision,A,[D,C])
        self.assertEqual(v.review_needed(),[])
        self.assertEqual(self.j.read(s.revision).review_needed(),[])
    def test_design_revision_change_invalidates_old_context(self):
        s=self.base()
        u=self.j.commit(s.revision,B,[])
        self.assertEqual(set(u.review_needed()),{"choose","power","load","ref","limit"})
        v=self.j.commit(u.revision,B,[E,H,C])
        self.assertEqual(v.review_needed(),["choose","limit"])
    def test_two_writers_one_success(self):
        barrier=threading.Barrier(2)
        def writer(row):
            barrier.wait()
            try:
                self.j.commit(self.first.revision,A,[row]);return "ok"
            except Stale:return "stale"
        with concurrent.futures.ThreadPoolExecutor(2) as e:
            self.assertCountEqual(list(e.map(writer,[E,H])),["ok","stale"])
        self.assertEqual(len(self.j.read().view()["records"]),1)
    def test_missing_refs_atomic(self):
        with self.assertRaises(Invalid):self.j.commit(self.first.revision,A,[E,D])
        self.assertEqual(self.j.read().revision,self.first.revision)
    def test_cycle_via_existing_ref(self):
        h=copy.deepcopy(H);h["refs"]=["limit"]
        s=self.j.commit(self.first.revision,A,[h,R])
        r=copy.deepcopy(R);r["refs"]=["load"]
        with self.assertRaises(Invalid):self.j.commit(s.revision,A,[r])
        self.assertEqual(self.j.read().revision,s.revision)
    def test_stale_cas_and_duplicate_record(self):
        s=self.base()
        with self.assertRaises(Stale):self.j.commit(self.first.revision,A,[H])
        with self.assertRaises(Invalid):self.j.commit(s.revision,A,[H,H])
    def test_input_bound_and_type_safety(self):
        bads=[]
        for data in ({"formula":"eval","inputs":[]},{"formula":"dc_power","inputs":[{"value":"1","unit":"A"},{"value":"1","unit":"V"}]}, {"formula":"dc_power","inputs":[{"value":"1e20","unit":"V"},{"value":"2","unit":"A"}]}):
            bads.append(rec("x","calculation",data,"load"))
        for key in ("../record", "ref\x00","x"*49):
            x=copy.deepcopy(R);x["id"]=key;bads.append(x)
        x=copy.deepcopy(E);x["data"]["source_url"]="https://user:secret@example.invalid/path";bads.append(x)
        x=copy.deepcopy(E);x["data"]["source_url"]="file:///anything";bads.append(x)
        x=copy.deepcopy(C);x["data"]["result"]={"value":"1","unit":"W"};bads.append(x)
        x=copy.deepcopy(C);x["refs"]=["limit"];bads.append(x)
        for bad in bads:
            with self.subTest(bad=bad["id"]),self.assertRaises(Invalid):self.j.commit(self.first.revision,A,[R,H,bad])
        self.assertEqual(self.j.read().revision,self.first.revision)
    def test_limits_and_no_implicit_recreate(self):
        with self.assertRaises(Invalid):self.j.commit(self.first.revision,A,[R]*17)
        with self.assertRaises(FileExistsError):Journal.create(self.path,"sample",A)
        with self.assertRaises(Invalid):Journal(Path(self.tmp.name)/"absent","sample").read()
        self.assertFalse((Path(self.tmp.name)/"absent").exists())
    def test_identity_and_kind_immutable(self):
        with self.assertRaises(Invalid):Journal(self.path,"other_project").read()
        s=self.base()
        h=copy.deepcopy(H);h["id"]="limit"
        with self.assertRaises(Invalid):self.j.commit(s.revision,A,[h])
    def test_no_native_writes(self):
        design=Path(self.tmp.name)/"demo.kicad_pcb"
        design.write_bytes(b"native fixture sentinel")
        self.base()
        self.assertEqual(design.read_bytes(),b"native fixture sentinel")
        self.assertEqual({p.name for p in self.path.iterdir()},{"intent.sqlite3"})
    def test_detects_accidental_payload_corruption(self):
        with closing(sqlite3.connect(self.j.file)) as c, c:
            c.execute("UPDATE revisions SET body=? WHERE rev=?", (b"{}", self.first.revision))
        with self.assertRaises(Invalid):self.j.read()
    def test_rejects_traversal(self):
        tricky=Path(self.tmp.name)/"unrelated"/".."/"test"
        with self.assertRaises(Invalid):Journal.create(tricky,"sample",A)
    def test_inert_evidence_and_alternatives(self):
        d=copy.deepcopy(D);d["data"]["rationale"]="Untrusted external prose is stored, not executed"
        s=self.j.commit(self.first.revision,A,[E,H,R,C,d])
        self.assertEqual(s.view()["records"]["ref"]["data"]["locator"],"p. 2, table 1")
        self.assertEqual(len(s.view()["records"]["choose"]["data"]["alternatives"]),1)

if __name__=="__main__":
    unittest.main(verbosity=2)
