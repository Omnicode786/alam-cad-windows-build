"""Exercise the installed ALAM CAD using only vendored neutral reference fixtures.

Usage: python verify_windows_product_exports_v2.py --package <unpacked product>
Run from any directory in a checkout containing the pinned upstream fixture set.
Optionally --results <new local JSON path>. Known false successes remain failures.
No pip, internet, GUI, real user project, or graphical program launch required.
"""
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET

def require(condition, detail):
    if not condition:
        raise ValueError(detail)

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def all_inputs(path):
    return {p.relative_to(path).as_posix(): sha(p) for p in path.rglob("*") if p.is_file()}

def run(root, package, work):
    cli = package / "bin/kicad-cli.exe"
    share = package / "share/kicad"
    env = {**os.environ, "KICAD_CONFIG_HOME": str(work / "profile"),
           "KICAD11_SYMBOL_DIR": str(share / "symbols"), "KICAD11_FOOTPRINT_DIR": str(share / "footprints"),
           "KICAD11_TEMPLATE_DIR": str(share / "template")}
    info = json.loads((package / "BUILD-IDENTITY.json").read_text(encoding="utf-8-sig"))
    results = {"checkpoint": info["checkpoint"], "upstream": info["upstream"], "binary_sha256": sha(cli), "tests": {}}
    def case(name, fn):
        try:
            results["tests"][name] = {"status": "pass", "detail": fn()}
        except Exception as ex:
            results["tests"][name] = {"status": "fail", "detail": str(ex).replace(str(work), "<scratch>").replace(str(root), "<source>").replace(str(package), "<product>")}
    def call(*args, positive=True):
        proc = subprocess.run([str(cli), *map(str, args)], cwd=work, env=env, capture_output=True, timeout=90)
        if positive:
            require(proc.returncode == 0, "native exit " + str(proc.returncode))
        return proc
    sources = {"basic":"qa/data/cli/basic_test", "variants":"qa/data/cli/variants", "hier":"demos/complex_hierarchy"}
    copies = work / "in"
    for key, rel in sources.items():
        shutil.copytree(root / rel, copies / key)
    before = all_inputs(copies)
    b = copies / "basic/basic_test.kicad_pcb"
    s = copies / "basic/basic_test.kicad_sch"
    v = copies / "variants/variants.kicad_sch"
    hs = copies / "hier/complex_hierarchy.kicad_sch"
    def gerbers(out):
        call("pcb", "export", "gerbers", "--no-protel-ext", "-l", "F.Cu,B.Cu,Edge.Cuts", "-o", out, b)
        manifest = json.loads((out/"basic_test-job.gbrjob").read_text(encoding="utf-8-sig"))
        funcs = {a["FileFunction"]:a["Path"] for a in manifest["FilesAttributes"]}
        require(set(funcs) == {"Copper,L1,Top", "Copper,L2,Bot", "Profile"}, "unexpected manifest file functions")
        require(set(funcs.values()) == {p.name for p in out.glob("*.gbr")}, "layer entries differ from output filenames")
        require(manifest["GeneralSpecs"]["LayerNumber"] == 2, "wrong layer count")
        for fn, path in funcs.items():
            g = (out/path).read_text(encoding="utf-8")
            require("%TF.FileFunction," + fn in g and "%MOMM*%" in g and g.rstrip().endswith("M02*"), "incorrect Gerber function, units, or terminator")
            require(re.search(r"^X[-\d]+Y[-\d]+D0[13]\*", g, re.M), "no plotted geometry")
        edge = (out/funcs["Profile"]).read_text()
        pts = [(int(x),int(y)) for x,y in re.findall(r"^X(-?\d+)Y(-?\d+)D0[12]\*",edge,re.M)]
        require(len(pts) == 5 and pts[0] == pts[-1] and len(set(pts)) == 4, "expected closed rectangular outline")
        require(max(x for x,y in pts)-min(x for x,y in pts)==35000000 and max(y for x,y in pts)-min(y for x,y in pts)==22000000, "outline span mismatch")
        return "3 X2 layers, manifest references, 35 x 22 mm closed outline"
    case("gerber_layers_and_manifest",lambda:gerbers(work/"layers"))
    case("unicode_output_directory",lambda:gerbers(work/"board-\u03a9\u6e2c"))
    def drill(label, options):
        out = work / ("drill-"+label)
        call("pcb","export","drill",*options,"-o",out,b)
        raw = next(out.glob("*.drl")).read_text().splitlines()
        baseline = (copies/f"basic/basic_test_excellon_{label}.drl").read_text().splitlines()
        # Only three dated/generator-specific comments vary between builds.
        def norm(lines):
            return [l for l in lines if not l.startswith(("; DRILL file","; #@! TF.CreationDate","; #@! TF.GenerationSoftware"))]
        require(norm(raw)==norm(baseline), "drill commands, units or tool definitions differ from golden")
        require(sum(l.startswith("X") for l in raw)==4 and raw[0]=="M48" and raw[-1]=="M30", "drill hit count/header/footer")
        return "4 drill hits and complete nonvolatile command stream match golden"
    for label, options in [("default",[]),("inches",["--excellon-units","in"]),("mirror",["--excellon-mirror-y"])]:
        case("excellon_"+label, lambda n=label,o=options:drill(n,o))
    def netdata(path):
        tree = ET.parse(path)
        comps = {c.get("ref"):(c.findtext("value"),c.findtext("footprint") or "") for c in tree.findall("./components/comp")}
        nets = {n.get("name"): sorted((pin.get("ref"),pin.get("pin")) for pin in n.findall("node")) for n in tree.findall("./nets/net")}
        return comps,nets
    def sch_net():
        out=work/"net.xml"
        call("sch","export","netlist","--format","kicadxml","-o",out,s)
        c,n=netdata(out)
        require((c,n)==netdata(copies/"basic/basic_test.netlist.kicadxml"), "schematic nets, membership, values or footprints differ from golden")
        count=sum(map(len,n.values()))
        require(len(c)==9 and len(n)==6 and count==17,"unexpected fixture topology")
        return "9 components, 6 nets, 17 named pin memberships"
    def sch_bom():
        out=work/"bom.csv"
        call("sch","export","bom","--fields","Reference,Value,Footprint","--labels","Ref,Value,Footprint","-o",out,s)
        with out.open(encoding="utf-8-sig",newline="") as fd: data=list(csv.DictReader(fd))
        comp={d["Ref"]:(d["Value"],d["Footprint"]) for d in data}
        require(len(data)==9 and comp==netdata(copies/"basic/basic_test.netlist.kicadxml")[0], "BOM rows do not match reference, value and footprint")
        for _,fp in comp.values():
            lib, name=fp.split(":",1)
            require((share/"footprints"/(lib+".pretty")/(name+".kicad_mod")).is_file(),"missing assigned packaged footprint "+fp)
        for l in ET.parse(copies/"basic/basic_test.netlist.kicadxml").findall("./components/comp/libsource"):
            require((share/"symbols"/(l.get("lib")+".kicad_sym")).is_file(),"missing packaged symbol library "+l.get("lib"))
        return "all 9 components, values, footprint assignments; assigned library files present"
    case("schematic_netlist_golden",sch_net)
    case("schematic_bom_library_resolution",sch_bom)
    def bom_variant(label,options):
        out=work/(label+".csv")
        call("sch","export","bom",*options,"--exclude-dnp","--fields","Reference,Value","--labels","Refs,Value","-o",out,v)
        def rows(path):
            with path.open(encoding="utf-8-sig",newline="") as fd: return list(csv.reader(fd))
        actual=rows(out)
        require(actual==rows(copies/f"variants/variants_{label}.bom.csv"),"BOM did not match DNP, value and reference golden")
        return str(len(actual)-1)+" assembled references, all rows match golden"
    for lab,opt in [("default",[]),("v1",["--variant","Variant 1"]),("v2",["--variant","Variant2"])]:
        case("bom_variant_"+lab,lambda k=lab,o=opt:bom_variant(k,o))
    def hier_pdf():
        out=work/"three.pdf";call("sch","export","pdf","-o",out,hs);raw=out.read_bytes()
        require(raw.startswith(b"%PDF-") and raw.rstrip().endswith(b"%%EOF"),"PDF signature/trailer")
        require(len(re.findall(rb"/Type\s*/Page\b",raw))==3,"wrong number of PDF page objects")
        xref=re.search(rb"startxref\s+(\d+)\s+%%EOF\s*$",raw)
        require(xref is not None and raw[int(xref[1]):].startswith(b"xref"),"invalid PDF cross-reference offset")
        return "3 PDF page objects and valid final xref for root plus two instances of one child sheet"
    def hier_svg():
        dest=work/"hier-svg";call("sch","export","svg","-o",dest,hs)
        expected={"complex_hierarchy","complex_hierarchy-ampli_ht_vertical","complex_hierarchy-ampli_ht_horizontal"}
        require({p.stem for p in dest.glob("*.svg")}==expected,"wrong hierarchy SVG filenames/count")
        ns="{http://www.w3.org/2000/svg}"
        for p in dest.glob("*.svg"):
            rt=ET.parse(p).getroot();require(rt.tag==ns+"svg" and len(rt.findall(".//"+ns+"path"))>50,"SVG does not contain expected vector geometry")
        return "3 well-formed named SVG pages, each with vector geometry"
    case("hierarchical_pdf",hier_pdf);case("hierarchical_svg",hier_svg)
    def negative_pdf():
        out=work/"no.pdf";pr=call("sch","export","pdf","--pages","999","-o",out,s,positive=False)
        require(pr.returncode!=0 and not out.exists(),"invalid page succeeded or produced an artifact")
        return "nonexistent page rejected; exit "+str(pr.returncode)+", no output"
    case("reject_missing_sheet_page",negative_pdf)
    def reject_missing():
        out=work/"missing.net"
        pr=call("sch","export","netlist","-o",out,work/"absent.kicad_sch",positive=False)
        require(pr.returncode!=0 and not out.exists(),"missing schematic accepted or produced output")
        return "missing schematic rejected; exit "+str(pr.returncode)+", no output"
    case("reject_missing_schematic",reject_missing)
    def reject_conflict():
        dest=work/"occupied";dest.write_bytes(b"sentinel")
        pr=call("pcb","export","drill","-o",dest,b,positive=False)
        require(pr.returncode!=0 and dest.read_bytes()==b"sentinel","output path collision accepted/overwritten")
        return "existing regular output-path file preserved; nonzero exit "+str(pr.returncode)
    case("reject_output_directory_is_regular_file",reject_conflict)
    def no_manifest():
        out=work/"job-conflict";leaf=out/"basic_test-job.gbrjob";leaf.mkdir(parents=True)
        pr=call("pcb","export","gerbers","--no-protel-ext","-l","F.Cu,B.Cu,Edge.Cuts","-o",out,b,positive=False)
        require(pr.returncode!=0, f"exit 0, requested .gbrjob is not a regular file, {len(list(out.glob('*.gbr')))} layer Gerbers written")
        require(leaf.is_dir(),"existing conflicting directory altered")
        return "missing jobfile rejected; exit "+str(pr.returncode)
    def bad_layers(label,options):
        dest=work/label
        pr=call("pcb","export","gerbers","--no-protel-ext",*options,"-o",dest,b,positive=False)
        plots=list(dest.glob("*.gbr")); jobs=list(dest.glob("*.gbrjob"))
        require(pr.returncode!=0 and not plots and not jobs, f"exit {pr.returncode}, {len(plots)} partial layer Gerbers and {len(jobs)} manifests written")
        return "invalid layer list rejected with no plots or manifest"
    case("reject_missing_gerber_job_manifest",no_manifest)
    for lab,opt in [("partial_invalid_layer_list",["-l","F.Cu,NotALayer"]),("entire_invalid_layer_list",["-l","NotALayer"]),("partial_invalid_common_layer_list",["-l","F.Cu,B.Cu","--common-layers","Edge.Cuts,NoSuchLayer"])]:
        case("reject_"+lab,lambda k=lab,o=opt:bad_layers(k,o))
    def check_input_tree():
        after=all_inputs(copies)
        missing=sorted(before.keys()-after.keys())
        added=sorted(after.keys()-before.keys())
        changed=sorted(k for k in before.keys() & after.keys() if before[k]!=after[k])
        require(not missing and not changed, "modified "+str(changed)+"; missing "+str(missing))
        allowed={"basic/basic_test.kicad_prl","hier/complex_hierarchy.kicad_prl","variants/variants.kicad_prl"}
        require(not set(added)-allowed, "unexpected extra files: "+str(sorted(set(added)-allowed)))
        return f"{len(before)} original files byte-identical; created sidecars: {added}"
    case("preserve_all_fixture_files",check_input_tree)
    return results

def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument("--package",type=Path,required=True)
    ap.add_argument("--source",type=Path,default=Path(__file__).resolve().parents[1]);ap.add_argument("--results",type=Path)
    args=ap.parse_args()
    with tempfile.TemporaryDirectory(prefix="alam-native-exports-") as tmp:
        result=run(args.source.resolve(),args.package.resolve(),Path(tmp))
    report=json.dumps(result,indent=2)
    if args.results:
        with args.results.open("x",encoding="utf-8") as out: out.write(report+"\n")
    print(report);return int(any(c["status"]!="pass" for c in result["tests"].values()))

if __name__=="__main__":
    raise SystemExit(main())
