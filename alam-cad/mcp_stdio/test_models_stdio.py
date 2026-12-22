# SPDX-License-Identifier: GPL-3.0-or-later
"""Released native KiCad + actual stdio. The caller supplies a trusted CLI, never a personal project."""
from pathlib import Path
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

import anyio
from jsonschema import Draft202012Validator
from mcp import Client, StdioServerParameters

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
sys.path.insert(0,str(HERE))
import engineering as e

CASES={
    "basic":("qa/data/cli/basic_test","basic_test"),
    "complex":("demos/complex_hierarchy","complex_hierarchy"),
    "body":("qa/data/downgrade/golden/current","modern_metadata"),
}
def inventory(root):
    return {p.relative_to(root).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()
            for p in root.rglob("*") if p.is_file()}


@unittest.skipUnless(os.environ.get("ALAM_NATIVE_KICAD_CLI"),"native CLI not configured")
class Wire(unittest.TestCase):
    def setUp(self):
        self.w=Path(self.enterContext(tempfile.TemporaryDirectory(prefix="alam-models-wire-")))
        self.input=self.w/"corpus";self.input.mkdir()
        self.lib=self.w/"library";self.lib.mkdir()
        entries={}
        for key,(directory,stem) in CASES.items():
            src=ROOT/directory; dst=self.input/key;dst.mkdir()
            names=[stem+".kicad_pro",stem+".kicad_pcb"]
            for name in names:
                if (src/name).is_file():shutil.copyfile(src/name,dst/name)
                else:
                    self.assertEqual((key,name),("body","modern_metadata.kicad_pro"))
                    (dst/name).write_text("{}",encoding="ascii")
            entries[key]={"root":str(dst),"project_file":names[0],"files":names}
        self.manifest=self.w/"operator.json"
        self.manifest.write_text(json.dumps({"kicad_cli":str(Path(os.environ["ALAM_NATIVE_KICAD_CLI"]).resolve(strict=True)),
                                            "snapshots":entries}),encoding="utf8")
        self.before=inventory(self.input)
    def check(self,fn,lib=None):
        args=["-I","-B",str(HERE/"server.py"),"--engineering","--settings",str(self.manifest)]
        if lib is not None:args+=["--models-root",str(lib)]
        async def run():
            with anyio.fail_after(140):
                async with Client(StdioServerParameters(command=sys.executable,args=args)) as c:
                    await fn(c)
        anyio.run(run)
        self.assertEqual(inventory(self.input),self.before)
    async def snapshot(self,c,key):
        call=await c.call_tool(e.INFO,{"project_id":key});self.assertFalse(call.is_error,call.structured_content)
        return dict(project_id=key,expected_revision=call.structured_content["result"]["snapshot_sha256"])
    async def query(self,c,args,error=None):
        call=await c.call_tool(e.MODELS,args)
        msg=call.structured_content
        Draft202012Validator(e.OUTPUT_SCHEMAS[e.MODELS]).validate(msg)
        self.assertEqual(json.loads(call.content[0].text),msg)
        if error:
            self.assertTrue(call.is_error);self.assertEqual(msg["error"]["code"],error);return
        self.assertFalse(call.is_error,msg)
        out=msg["result"];self.assertFalse(out["render_verified"])
        self.assertTrue(all(x["loadability"]=="not_tested" for x in out["rows"]))
        self.assertNotIn(str(self.w),call.content[0].text)
        return out
    def test_without_model_root_is_not_a_missing_file_claim(self):
        async def run(c):
            tools={t.name:t for t in (await c.list_tools()).tools}
            self.assertEqual(tools[e.MODELS].output_schema,e.OUTPUT_SCHEMAS[e.MODELS])
            args=await self.snapshot(c,"basic")
            res=await self.query(c,args)
            self.assertEqual((res["footprint_count"],res["declaration_count"]),(9,5))
            self.assertEqual(res["by_status"],{"unresolved":5,"no_declaration":4})
            self.assertEqual(res["library_scope"],"not_enrolled")
            self.assertEqual({x["reference"] for x in res["rows"] if x["status"]=="no_declaration"},{"J1","J2","J3","J4"})
            for extra in ({"path":str(self.lib)},{"download":True},{"model_root":str(self.lib)}):
                await self.query(c,{**args,**extra},"invalid_arguments")
            await self.query(c,{**args,"expected_revision":"f"*64},"revision_mismatch")
        self.check(run)
    def test_scoped_presence_change_and_paging(self):
        async def run(c):
            args=await self.snapshot(c,"basic")
            result=await self.query(c,{**args,"status":"missing","limit":1})
            self.assertEqual(result["matched"],5)
            row=result["rows"][0]
            rel=row["official_relative"]
            p=self.lib/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b"presence-only test marker")
            await self.query(c,{**args,"status":"missing","offset":1,"expected_result":result["result_sha256"]},"result_changed")
            present=await self.query(c,{**args,"status":"available"})
            self.assertTrue(present["matched"]>=1);self.assertEqual(present["rows"][0]["official_relative"],rel)
            self.assertEqual(present["snapshot_sha256"],result["snapshot_sha256"])
        self.check(run,self.lib)
    def test_public_complex_two_pages_and_repeated_ids(self):
        async def run(c):
            args=await self.snapshot(c,"complex")
            one=await self.query(c,{**args,"limit":50})
            self.assertEqual((one["footprint_count"],one["declaration_count"],one["next_offset"]),(68,68,50))
            two=await self.query(c,{**args,"limit":50,"offset":50,"expected_result":one["result_sha256"]})
            self.assertEqual((len(two["rows"]),two["next_offset"]),(18,None))
            keys={(x["footprint_uuid"],x["declaration_index"]) for x in one["rows"]+two["rows"]}
            self.assertEqual(len(keys),68)
        self.check(run,self.lib)
    def test_native_typed_body_is_not_missing_external_asset(self):
        async def run(c):
            args=await self.snapshot(c,"body")
            rows=await self.query(c,args)
            self.assertEqual((rows["footprint_count"],rows["declaration_count"]),(2,3))
            self.assertEqual(rows["by_status"],{"native_body":1,"missing":2})
        self.check(run,self.lib)
    def test_root_requires_explicit_engineering_mode(self):
        proc=subprocess.run([sys.executable,"-I","-B",str(HERE/"server.py"),"--models-root",str(self.lib)],
                            stdin=subprocess.DEVNULL,capture_output=True,timeout=30)
        self.assertEqual(proc.returncode,2);self.assertEqual(proc.stdout,b"");self.assertNotIn(str(self.lib).encode(),proc.stderr)
    @unittest.skipUnless(os.environ.get("ALAM_TEST_OFFICIAL_MODELS_ROOT"),"explicit reviewed official reference pack not enrolled")
    def test_real_official_reference_pack(self):
        lib=Path(os.environ["ALAM_TEST_OFFICIAL_MODELS_ROOT"])
        async def run(c):
            res=await self.query(c,await self.snapshot(c,"basic"))
            self.assertEqual(res["by_status"],{"available":5,"no_declaration":4})
            self.assertEqual(len({r["official_relative"] for r in res["rows"] if r["status"]=="available"}),3)
        self.check(run,lib)
    @unittest.skipUnless(os.environ.get("ALAM_TEST_OFFICIAL_MODELS_ROOT") and os.environ.get("ALAM_TEST_FOUR_LAYER_PRO"),
                         "specific reviewed CircuitDeck-16 benchmark and pack not enrolled")
    def test_four_layer_review_board_exact_instances(self):
        # Developer acceptance fixture, not a tool argument. Never operate on the origin.
        origin=Path(os.environ["ALAM_TEST_FOUR_LAYER_PRO"]).resolve(strict=True)
        self.assertEqual(origin.name,"CircuitDeck-16.kicad_pro")
        dest=self.input/"four";dest.mkdir()
        names=[origin.name,origin.with_suffix(".kicad_pcb").name]
        for name in names:shutil.copyfile(origin.with_name(name),dest/name)
        config=json.loads(self.manifest.read_text())
        config["snapshots"]["four"]={"root":str(dest),"project_file":origin.name,"files":names}
        self.manifest.write_text(json.dumps(config))
        self.before=inventory(self.input)
        async def run(c):
            q=await self.query(c,{**await self.snapshot(c,"four"),"limit":50})
            self.assertEqual((q["footprint_count"],q["declaration_count"],q["by_status"]),
                             (49,45,{"available":45,"no_declaration":4}))
            available=[x for x in q["rows"] if x["status"]=="available"]
            self.assertEqual(len({x["official_relative"] for x in available}),5)
            self.assertTrue(all(x["declared_format"]=="step" for x in available))
        self.check(run,Path(os.environ["ALAM_TEST_OFFICIAL_MODELS_ROOT"]))


if __name__=="__main__": unittest.main(verbosity=2)
