# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise real child-server stdio against a temporary, locally enrolled intent journal."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import anyio
from mcp import Client, StdioServerParameters

SERVER = Path(__file__).resolve().parents[1]/"mcp_stdio"/"server.py"
sys.path.insert(0,str(Path(__file__).resolve().parent))
from journal import Journal, digest

INDEX="alam_cad_memory_index"
READ="alam_cad_memory_record"
BASE={"alam_cad_server_info","alam_cad_catalog","alam_cad_run_check"}

def params(*args):
    return StdioServerParameters(command=sys.executable,args=["-I","-B",str(SERVER),*map(str,args)])

class WireTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.design=digest(b"synthetic design")
        self.j=Journal.create(self.root/"journal","demo",self.design)
        self.db=self.j.file
        a={"id":"r1","kind":"assumption","refs":[],"data":{"statement":"Marked fixture text","how_to_check":"Consult fixture"}}
        p={"id":"r2","kind":"assumption","refs":[],"data":{"statement":"PRIVATE OMITTED RECORD","how_to_check":"Not enrolled"}}
        self.snap=self.j.commit(self.j.read().revision,self.design,[a,p])
        self.settings=self.root/"enroll.json"
        self.man={"root":str(self.j.root),"project_id":"demo","record_ids":["r1"],
                  "memory_revision":self.snap.revision,"design_revision":self.design}
        self.settings.write_text(json.dumps(self.man),encoding="utf8")
        self.args={"project_id":"demo","memory_revision":self.snap.revision,
                   "design_revision":self.design,"record_id":"r1"}
    def check(self,func):
        async def bounded():
            with anyio.fail_after(45):
                await func()
        anyio.run(bounded)
    def test_off_by_default(self):
        async def run():
            async with Client(params()) as c:
                res=await c.call_tool("alam_cad_catalog")
                self.assertEqual({t["name"] for t in res.structured_content["tools"]},BASE)
                self.assertTrue((await c.call_tool(READ,self.args)).is_error)
        self.check(run)
    def test_enrolled_pinned_content_and_no_design_or_journal_writes(self):
        # Advance local head before launch: only the explicitly pinned historical copy may be read.
        changed={"id":"r1","kind":"assumption","refs":[],"data":{"statement":"NEW LOCAL HEAD","how_to_check":"other"}}
        later=self.j.commit(self.snap.revision,self.design,[changed])
        before=self.db.read_bytes()
        async def run():
            async with Client(params("--memory-settings",self.settings)) as c:
                result=await c.call_tool("alam_cad_catalog")
                self.assertEqual({t["name"] for t in result.structured_content["tools"]},BASE|{INDEX,READ})
                self.assertEqual(result.structured_content["approved_project_ids"],[])
                meta=(await c.call_tool(INDEX)).structured_content
                self.assertEqual(meta["record_ids"],["r1"])
                self.assertFalse(meta["live_editor_verified"])
                ok=await c.call_tool(READ,self.args)
                self.assertFalse(ok.is_error)
                self.assertEqual(ok.structured_content["record"]["data"]["statement"],"Marked fixture text")
                self.assertNotIn("PRIVATE OMITTED RECORD",ok.content[0].text)
                self.assertNotIn(str(self.root),ok.content[0].text)
                self.assertEqual((await c.call_tool(READ,{**self.args,"memory_revision":later.revision})).structured_content["error"]["code"],"revision_mismatch")
                self.assertEqual((await c.call_tool(READ,{**self.args,"design_revision":"0"*64})).structured_content["error"]["code"],"revision_mismatch")
                for bad in ({"project_id":"other"},{"record_id":"r2"},{"path":str(self.root)},{"record_id":"../outside"}):
                    res=await c.call_tool(READ,{**self.args,**bad})
                    self.assertTrue(res.is_error)
                    self.assertNotIn("PRIVATE",res.content[0].text)
                denied=await c.call_tool("alam_cad_memory_commit",{})
                self.assertTrue(denied.is_error)
        self.check(run)
        self.assertEqual(self.db.read_bytes(),before)
        self.assertEqual(self.j.read().revision,later.revision)
        self.assertEqual({p.name for p in self.j.root.iterdir()},{"intent.sqlite3"})
    def test_enrollment_fails_before_connection(self):
        child={"id":"dep","kind":"requirement","refs":["r2"],"data":{"statement":"Check","priority":"must","acceptance":"Check fixture"}}
        s=self.j.commit(self.snap.revision,self.design,[child])
        for mod in ({"design_revision":"f"*64},{"record_ids":["missing"]},{"memory_revision":s.revision,"record_ids":["dep"]}):
            self.settings.write_text(json.dumps({**self.man,**mod}))
            ret=subprocess.run([sys.executable,"-I","-B",str(SERVER),"--memory-settings",str(self.settings)],
                               stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=30)
            self.assertEqual(ret.returncode,2)
            self.assertFalse(ret.stdout)
            self.assertNotIn(str(self.root).encode(),ret.stderr)

if __name__=="__main__":
    unittest.main(verbosity=2)
