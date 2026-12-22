# SPDX-License-Identifier: GPL-3.0-or-later
"""Argument, projection, and native-output contracts; only the separate stdio suite invokes KiCad."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "diagnostics"))
import adapter as a
import engineering as e

REV = "c" * 64
BASE = {"project_id":"fixture", "expected_revision": REV}


class Contracts(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.report = self.root / "report"
        self.snap = self.root / "data"
        self.snap.mkdir()
        for f in ("x.kicad_pro", "x.kicad_pcb"):
            (self.snap/f).write_text("fixture")
        self.engine = a.Diagnostics(Path(sys.executable), {"fixture":a.Snapshot(self.snap, "x.kicad_pro",
                                    ("x.kicad_pro","x.kicad_pcb"))})
        self.rev=e.execute(a,self.engine,e.INFO,{"project_id":"fixture"})["snapshot_sha256"]
    def rejected(self, code, fn, *args):
        with self.assertRaises(a.DiagnosticError) as err:
            fn(*args)
        self.assertEqual(err.exception.code,code)
    def test_argument_domains_and_paging(self):
        for k,v in (("limit",True),("limit",51),("limit",0),("limit",1.5),("offset",1),("offset",-1),
                    ("expected_result","x"),("expected_revision","A"*64),("rule","*"),("rule","a"*65),
                    ("category","erc"),("severity",["error"]),("fields",["anything"]),("unexpected","value")):
            with self.subTest(field=k,value=v):
                self.assertFalse(e.valid(e.QUERY,dict(BASE,check="drc",**{k:v})))
        self.assertTrue(e.valid(e.QUERY,dict(BASE,check="drc",offset=1,expected_result=REV)))
        self.assertFalse(e.valid(e.POS,dict(BASE,side="top")))
        self.assertFalse(e.valid(e.POS,dict(BASE,smd_only=1)))
        self.assertFalse(e.valid(e.BOM,dict(BASE,ref_prefix="R*")))
        self.assertFalse(e.valid(e.INFO,{**BASE}))
        self.assertFalse(e.valid(e.INFO,{"project_id":"../data"}))
        self.assertFalse(e.valid("other",{}))
    def test_stale_before_subprocess(self):
        with patch("adapter._invoke") as runner:
            self.rejected("revision_mismatch", e.execute,a,self.engine,e.POS,BASE)
            self.rejected("revision_mismatch", e.execute,a,self.engine,e.QUERY,dict(BASE,check="drc"))
            runner.assert_not_called()
    def test_snapshot_inventory_and_missing(self):
        info=e.execute(a,self.engine,e.INFO,{"project_id":"fixture"})
        self.assertEqual(info["member_types"],{".kicad_pcb":1,".kicad_pro":1})
        self.assertNotIn(str(self.root),json.dumps(info))
        self.assertFalse(info["native_checks_run"])
        self.rejected("missing_input", e.execute,a,self.engine,e.BOM,dict(BASE,expected_revision=self.rev))
        self.rejected("unknown_project", e.execute,a,self.engine,e.INFO,{"project_id":"other"})
    def test_scope_token_and_out_of_range(self):
        rows=[{"ref":"A"},{"ref":"B"}]
        view=e.page(a,e.BOM,{**BASE,"limit":1},{"v":1},rows,rows)
        self.assertEqual(view["next_offset"],1)
        args=dict(BASE,offset=1,expected_result=view["result_sha256"])
        self.assertEqual(e.page(a,e.BOM,args,{"v":1},rows,rows)["rows"],rows[1:])
        self.rejected("result_changed",e.page,a,e.BOM,dict(args,ref_prefix="A"),{"v":1},rows,rows)
        self.rejected("result_changed",e.page,a,e.BOM,args,{"v":2},rows,rows)
        self.rejected("page_out_of_range",e.page,a,e.BOM,dict(args,offset=3),{"v":1},rows,rows)
    def test_csv_quotes_and_inert_field_strings(self):
        self.report.write_text('ref,value,footprint,quantity,dnp\n"R1","10k, ""special""","","1",""\n',encoding="utf8")
        self.assertEqual(e.parse_table(a,e.BOM,self.report)[0]["value"],'10k, "special"')
    def test_invalid_csv_and_quantities_fail_closed(self):
        for text in ('unexpected\n','ref,value,footprint,quantity,dnp\nR1,v,f,0,\n',
                     'ref,value,footprint,quantity,dnp\nR1,v,f,1,more,extra\n',
                     'ref,value,footprint,quantity,dnp\nR1,"v\nv",f,1,\n',
                     'ref,value,footprint,quantity,dnp\nR1,"truncated\n'):
            self.report.write_text(text,encoding="utf8")
            self.rejected("invalid_report",e.parse_table,a,e.BOM,self.report)
    def test_invalid_placement_numbers_and_sides(self):
        for val in ("NaN,0,0,top","0,1e999,0,top","0,0,1,left"):
            self.report.write_text('Ref,Val,Package,PosX,PosY,Rot,Side\nR1,v,f,'+val+'\n')
            self.rejected("invalid_report",e.parse_table,a,e.POS,self.report)
    def test_table_bounds(self):
        self.report.write_text("ref,value,footprint,quantity,dnp\n" + "R1,v,f,1,\n"*4097)
        self.rejected("query_limit",e.parse_table,a,e.BOM,self.report)
        self.report.write_bytes(b'x'*(a._MAX_REPORT_BYTES+1))
        self.rejected("output_limit",e.parse_table,a,e.BOM,self.report)
    def test_complete_summary_includes_findings_beyond_legacy_page(self):
        def native(args,*,binary,scratch,report,seconds):
            facts=[dict(type="clearance",severity="warning",description="fixture",items=[]) for _ in range(115)]
            facts[-1].update(type="unconnected_items",severity="error")
            report.write_text(json.dumps({"$schema":"https://schemas.kicad.org/drc.v1.json","coordinate_units":"mm",
                "included_severities":["error","warning"],"kicad_version":"11.0.0","violations":facts[:-1],
                "schematic_parity":[],"unconnected_items":facts[-1:]}))
            return 5,""
        args=dict(BASE,expected_revision=self.rev,check="drc",category="unconnected")
        with patch("adapter._invoke",side_effect=native):
            res=e.execute(a,self.engine,e.QUERY,args)
            self.assertEqual((res["matched"],res["total_before_view_filter"]),(1,115))
            self.assertEqual(res["by_native_severity"],{"warning":114,"error":1})
            self.assertEqual(res["rows"][0]["category"],"unconnected")
            empty=e.execute(a,self.engine,e.QUERY,dict(args,rule="not_present"))
            self.assertEqual((empty["rows"],empty["native_outcome"]),([],"violations"))
    def test_complete_report_limit(self):
        data={"$schema":"https://schemas.kicad.org/drc.v1.json","kicad_version":"11.0.0","coordinate_units":"mm",
              "violations":[dict(type="rule",severity="error",description="fixture",items=[])]*4097,
              "schematic_parity":[],"unconnected_items":[]}
        self.report.write_text(json.dumps(data))
        with self.assertRaises(a.DiagnosticError) as err:
            a._decode_report(self.report,a.Check.DRC,5,"",complete=True)
        self.assertEqual(err.exception.code,"query_limit")


if __name__=="__main__":
    unittest.main(verbosity=2)
