# SPDX-License-Identifier: GPL-3.0-or-later
"""Offline contracts for declaration extraction, scoped presence, and conservative indeterminate results."""
from pathlib import Path
import json
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parent))
import engineering as engineering
m=engineering.models

PREFIX="$"+"{KICAD6_3DMODEL_DIR}/"
REL="Resistor_SMD.3dshapes/R_1206.step"
UID="1390739f-0b91-4d50-b8ae-92acd725ec51"


def board(models="",extra=""):
    return ('(kicad_pcb (footprint "fixture" (uuid "'+UID+'") (property "Reference" "R1") '
            +models+extra+'))').encode()


class Cases(unittest.TestCase):
    def setUp(self):
        self.root=Path(self.enterContext(tempfile.TemporaryDirectory()))
    def test_multiple_models_and_hidden_body(self):
        text='(model "'+PREFIX+REL+'" (hide yes) (opacity 0.5)) (model (type extruded) (opacity 0.75))'
        rows,footprints=m.rows(board(text),None)
        self.assertEqual((len(rows),footprints),(2,1))
        self.assertEqual((rows[0]["declared_show"],rows[0]["declared_opacity"],rows[0]["official_relative"]),
                         (False,0.5,REL))
        self.assertEqual(rows[1]["status"],"native_body");self.assertEqual(rows[1]["loadability"],"not_tested")
    def test_zero_and_nondeclaration_false_positives(self):
        rows,count=m.rows(board(extra='(fp_text user "(model fictitious)" (uuid "x"))'),self.root)
        self.assertEqual((count,len(rows),rows[0]["status"],rows[0]["declaration_index"]),(1,1,"no_declaration",None))
        self.assertEqual(m.rows(b"(kicad_pcb)",self.root),([],0))
    def test_absence_is_not_unknown_and_alternative_is_not_same(self):
        model=board('(model "'+PREFIX+REL+'")')
        row=lambda root:m.rows(model,root)[0][0]
        self.assertEqual(row(None)["status"],"unresolved")
        self.assertEqual(row(self.root)["status"],"missing")
        p=self.root/REL; p.parent.mkdir()
        p.with_suffix(".wrl").write_bytes(b"test-only marker, not geometry")
        self.assertEqual(row(self.root)["same_stem_files_not_verified"],[REL[:-4]+"wrl"])
        self.assertEqual(row(self.root)["status"],"missing")
        p.touch();self.assertEqual(row(self.root)["reason"],"not_a_nonempty_regular_file")
        p.write_bytes(b"not a STEP file; file presence never implies loadability")
        self.assertEqual((row(self.root)["status"],row(self.root)["loadability"]),("available","not_tested"))
    def test_redaction_and_no_global_or_project_path_follow(self):
        for raw in ("/private/example.step","C:/private/example.step","../elsewhere.step",
                    "https://vendor.example/a.step","kicad-embed://a.step","$"+"{KIPRJMOD}/a.step",
                    PREFIX+"../a.step",PREFIX+"lib.3dshapes/../a.step",PREFIX+"lib.3dshapes/a:alternate.step"):
            with self.subTest(path=raw),patch.object(m,"exact_file",side_effect=AssertionError("path lookup")):
                row=m.rows(board('(model "'+raw+'")'),self.root)[0][0]
                self.assertIn(row["status"],("unsupported","unresolved")); self.assertIsNone(row["official_relative"])
                self.assertNotIn(raw,json.dumps(row))
    def test_unknown_extension_and_pending_root(self):
        model=board('(model "'+PREFIX+'Test.3dshapes/Foo.unknown")')
        self.assertEqual(m.rows(model,self.root)[0][0]["status"],"unsupported")
        self.assertEqual(m.exact_file(self.root/"not-enrolled",REL),("unresolved","library_unavailable"))
    def test_root_policy_and_filesystem_failures(self):
        for path in (Path("relative"),self.root/".."/"not-trusted",self.root/"absent"):
            with self.assertRaises((ValueError,OSError)):m.trusted_root(path)
        self.assertEqual(m.trusted_root(self.root),self.root)
        with patch.object(m,"trusted_root",return_value=self.root),patch.object(Path,"lstat",side_effect=PermissionError):
            self.assertEqual(m.exact_file(self.root,REL),("unresolved","cannot_inspect_entry"))
        with patch.object(m,"_link",return_value=True):
            self.assertEqual(m.exact_file(self.root,REL),("unresolved","library_unavailable"))
    def test_canonical_shape_fails_closed(self):
        for value in (b"(kicad_pcb",b"(symbol)",board('(model "")'),board('(model "'+PREFIX+REL+'" (opacity NaN))'),
                      board('(model "'+PREFIX+REL+'" (hide maybe))'),b"(kicad_pcb (footprint))",
                      b"("+b"(x "*150+b")"*151,board(extra='(uuid "'+UID+'")')):
            with self.subTest(x=value[:20]),self.assertRaises(ValueError):
                m.rows(value,self.root)
    def test_filters_and_source_scope(self):
        base={"project_id":"fixture","expected_revision":"c"*64}
        self.assertTrue(engineering.valid(engineering.MODELS,dict(base,status="available",ref_prefix="J")))
        for value in (dict(base,model_root="/elsewhere"),dict(base,download=True),dict(base,status="loaded")):
            self.assertFalse(engineering.valid(engineering.MODELS,value))


if __name__=="__main__":unittest.main(verbosity=2)
