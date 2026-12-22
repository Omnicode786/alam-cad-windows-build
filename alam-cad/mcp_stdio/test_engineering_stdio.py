# SPDX-License-Identifier: GPL-3.0-or-later
"""Opt-in actual SDK and native KiCad regression. Only scratch copies of basic_test are enrolled."""
import csv
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

import anyio
from jsonschema import Draft202012Validator
from mcp import Client, StdioServerParameters

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import engineering as e

FILES = ("basic_test.kicad_pro", "basic_test.kicad_sch", "basic_test.kicad_pcb")
FIXTURE = HERE.parents[1] / "qa/data/cli/basic_test"
SERVER = HERE / "server.py"


@unittest.skipUnless(os.environ.get("ALAM_NATIVE_KICAD_CLI"), "native CLI not configured")
class Wire(unittest.TestCase):
    def setUp(self):
        self.tmp=Path(self.enterContext(tempfile.TemporaryDirectory(prefix="alam-engineering-")))
        self.binary=Path(os.environ["ALAM_NATIVE_KICAD_CLI"]).resolve(strict=True)
        self.snap=self.tmp/"fixture"
        self.snap.mkdir()
        for f in FILES:
            shutil.copyfile(FIXTURE/f,self.snap/f)
        self.before=self.inventory()
        self.config=self.tmp/"startup.json"
        self.config.write_text(json.dumps({"kicad_cli":str(self.binary),"snapshots":{"fixture":{
            "root":str(self.snap),"project_file":FILES[0],"files":FILES}}}))
    def inventory(self):
        return {f.name:hashlib.sha256(f.read_bytes()).hexdigest() for f in self.snap.iterdir() if f.is_file()}
    def params(self,enable=True):
        return StdioServerParameters(command=sys.executable,args=["-I","-B",str(SERVER),"--settings",str(self.config),
            *(["--engineering"] if enable else [])])
    def invoke(self,func,enable=True):
        async def scenario():
            with anyio.fail_after(180):
                async with Client(self.params(enable)) as client:
                    await func(client)
        anyio.run(scenario)
    async def result(self,c,tool,**kw):
        call=await c.call_tool(tool,kw)
        self.assertFalse(call.is_error,call.structured_content)
        msg=call.structured_content
        if tool in e.OUTPUT_SCHEMAS:
            Draft202012Validator(e.OUTPUT_SCHEMAS[tool]).validate(msg)
        self.assertEqual(json.loads(call.content[0].text),msg)
        self.assertEqual(msg["source_kind"],"saved_snapshot")
        self.assertNotIn(str(self.tmp),call.content[0].text)
        return msg["result"]
    async def args(self,c):
        inf=await self.result(c,e.INFO,project_id="fixture")
        self.assertTrue(inf["has_primary_schematic"] and inf["has_primary_board"])
        self.assertEqual(inf["member_count"],3)
        return {"project_id":"fixture","expected_revision":inf["snapshot_sha256"]}
    async def error(self,c,name,code,**kw):
        call=await c.call_tool(name,kw)
        self.assertTrue(call.is_error)
        if name in e.OUTPUT_SCHEMAS:
            Draft202012Validator(e.OUTPUT_SCHEMAS[name]).validate(call.structured_content)
        self.assertEqual(call.structured_content["error"]["code"],code)
        self.assertNotIn("result",call.structured_content)
    def direct(self,sub,side=None):
        # Independent oracle on a second fixture copy, without the MCP adapter or personal library configuration.
        w=self.tmp/("direct-"+sub)
        w.mkdir(); design=w/"design"; shutil.copytree(self.snap,design)
        child={k:os.environ[k] for k in ("SYSTEMROOT","SYSTEMDRIVE","WINDIR","PROGRAMFILES") if k in os.environ}
        for key in ("HOME","USERPROFILE","LOCALAPPDATA","APPDATA","TEMP","TMP","KICAD_CONFIG_HOME","KICAD_CACHE_HOME","KICAD_DOCUMENTS_HOME"):
            dr=w/key; dr.mkdir(); child[key]=str(dr)
        child.update(PATH=str(self.binary.parent)+os.pathsep+os.defpath,LANG="C",LC_ALL="C")
        out=w/"native.csv"
        args=(["sch","export","bom","--fields","Reference,Value,Footprint,QUANTITY,DNP","--labels","ref,value,footprint,quantity,dnp"]
              if sub=="bom" else ["pcb","export","pos","--format","csv","--units","mm","--side",side or "both"])
        rr=subprocess.run([str(self.binary),*args,"--output",str(out),str(design/FILES[1 if sub=="bom" else 2])],
                env=child,cwd=w,capture_output=True,timeout=30)
        self.assertEqual(rr.returncode,0)
        with out.open(encoding="utf-8-sig",newline="") as h:
            return list(csv.DictReader(h))
    def test_not_disclosed_without_operator_opt_in(self):
        async def run(c):
            cat=(await c.call_tool("alam_cad_catalog")).structured_content
            self.assertEqual({v["name"] for v in cat["tools"]},{"alam_cad_catalog","alam_cad_server_info","alam_cad_run_check"})
            await self.error(c,e.INFO,"unknown_tool",project_id="fixture")
        self.invoke(run,enable=False)
    def test_enrollment_validation_and_stale_revision(self):
        async def run(c):
            cat=(await c.call_tool("alam_cad_catalog")).structured_content
            self.assertTrue(set(e.DESC)<={v["name"] for v in cat["tools"] if v["available"]})
            tools={t.name:t for t in (await c.list_tools()).tools}
            for name in e.DESC:
                self.assertEqual(tools[name].input_schema,e.SCHEMAS[name])
                self.assertEqual(tools[name].output_schema,e.OUTPUT_SCHEMAS[name])
                self.assertTrue(tools[name].annotations.read_only_hint)
            args=await self.args(c)
            await self.error(c,e.INFO,"unknown_project",project_id="not_enrolled")
            await self.error(c,e.POS,"invalid_arguments",**args,output="do-not-create.csv")
            await self.error(c,e.QUERY,"invalid_arguments",**args,check="drc",limit=True)
            with (self.snap/FILES[0]).open("ab") as h: h.write(b"\n")
            for name,extra in ((e.BOM,{}),(e.POS,{}),(e.QUERY,{"check":"drc"})):
                await self.error(c,name,"revision_mismatch",**args,**extra)
        self.invoke(run)
    def test_full_findings_and_native_status_against_legacy_report(self):
        async def run(c):
            args=await self.args(c)
            for check in ("erc","drc","parity"):
                old=await self.result(c,"alam_cad_run_check",project_id="fixture",check=check)
                query=await self.result(c,e.QUERY,**args,check=check)
                self.assertEqual(query["total_before_view_filter"],old["total_findings"])
                self.assertEqual(query["native_outcome"],old["outcome"])
                self.assertEqual(query["parity_verified"],old["parity_verified"])
                self.assertEqual(query["snapshot_sha256"],old["snapshot_sha256"])
                self.assertEqual(sum(query["by_native_severity"].values()),old["total_findings"])
                self.assertEqual(sorted((x["category"],x["severity"],x["rule"]) for x in query["rows"]),
                    sorted((x["category"],x["severity"],x["rule"]) for x in old["findings"]))
            filtered=await self.result(c,e.QUERY,**args,check="erc",severity="error",limit=1)
            self.assertEqual(filtered["matched"],filtered["by_native_severity"]["error"])
            if filtered["next_offset"] is not None:
                second=await self.result(c,e.QUERY,**args,check="erc",severity="error",offset=1,
                    expected_result=filtered["result_sha256"],limit=1)
                self.assertEqual(second["result_sha256"],filtered["result_sha256"])
            none=await self.result(c,e.QUERY,**args,check="erc",rule="no_such_rule")
            self.assertEqual((none["rows"],none["native_outcome"]),([],"violations"))
        self.invoke(run); self.assertEqual(self.inventory(),self.before)
    def test_native_bom_exact_and_bounded_pages(self):
        oracle=self.direct("bom")
        async def run(c):
            args=await self.args(c)
            table=await self.result(c,e.BOM,**args)
            self.assertEqual(sorted((r["reference"],r["value"],r["footprint"],r["quantity"]) for r in table["rows"]),
                      sorted((r["ref"],r["value"],r["footprint"],int(r["quantity"])) for r in oracle))
            pref=await self.result(c,e.BOM,**args,ref_prefix="r",limit=2)
            self.assertEqual([r["reference"] for r in pref["rows"]],["R1","R2"])
            last=await self.result(c,e.BOM,**args,ref_prefix="r",offset=2,expected_result=pref["result_sha256"])
            self.assertEqual([r["reference"] for r in last["rows"]],["R3"]);self.assertIsNone(last["next_offset"])
            await self.error(c,e.BOM,"result_changed",**args,ref_prefix="C",offset=1,expected_result=pref["result_sha256"])
        self.invoke(run); self.assertEqual(self.inventory(),self.before)
    def test_native_positions_exact_and_side_filter(self):
        oracle=self.direct("pos")
        async def run(c):
            args=await self.args(c)
            table=await self.result(c,e.POS,**args)
            self.assertEqual(sorted((r["reference"],r["value"],r["package"],r["x_mm"],r["y_mm"],r["rotation_deg"],r["side"]) for r in table["rows"]),
                sorted((r["Ref"],r["Val"],r["Package"],float(r["PosX"]),float(r["PosY"]),float(r["Rot"]),r["Side"]) for r in oracle))
            back=await self.result(c,e.POS,**args,side="back",smd_only=True)
            self.assertEqual(back["rows"],[]);self.assertEqual(table["total_before_view_filter"],5)
        self.invoke(run);self.assertEqual(self.inventory(),self.before)
    def test_dnp_and_hierarchy_boundaries(self):
        sch=self.snap/FILES[1]
        data=sch.read_bytes()
        # Find the instance containing R1, not its embedded library symbol definition.
        end=data.index(b'(property "Reference" "R1"')
        pos=data.rindex(b"(dnp no)",0,end)
        sch.write_bytes(data[:pos]+data[pos:].replace(b"(dnp no)",b"(dnp yes)",1))
        async def run(c):
            args=await self.args(c)
            incl=await self.result(c,e.BOM,**args,ref_prefix="R1")
            omit=await self.result(c,e.BOM,**args,ref_prefix="R1",exclude_dnp=True)
            self.assertEqual(len(incl["rows"]),1);self.assertTrue(incl["rows"][0]["native_dnp_marker"])
            self.assertEqual(omit["matched"],0)
            # Add a hierarchy node to the mock input to exercise early eligibility rejection, not KiCad parsing.
            sch.write_bytes(sch.read_bytes()+b"\n(sheet )\n")
            args=await self.args(c)
            await self.error(c,e.BOM,"unsupported_hierarchy",**args)
        self.invoke(run)
    def test_no_manifest_fails_closed(self):
        rr=subprocess.run([sys.executable,"-I","-B",str(SERVER),"--engineering"],stdin=subprocess.DEVNULL,
                          capture_output=True,timeout=20)
        self.assertEqual(rr.returncode,2);self.assertEqual(rr.stdout,b"")


if __name__=="__main__":unittest.main(verbosity=2)
