"""Pack an already validated CircuitDeck-16 review set. All inputs read-only."""
import argparse, csv, hashlib, json, pathlib, re, shutil, struct, zipfile

def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def pack(src, models, release, dest, archive):
    src, models, release, dest, archive = map(lambda p: pathlib.Path(p).resolve(), (src, models, release, dest, archive))
    if dest.exists() or archive.exists():
        raise FileExistsError("Supply fresh destination and archive paths")
    s = "CircuitDeck-16"
    data = json.loads((src/"validation.json").read_bytes())
    assert data["clean"] and data["assembly_3d"]["present_named_instances"] == 45
    assert not data["connectivity_oracle"]["net_membership_differences"] and data["connectivity_oracle"]["schematic_nets"] == 41
    assert all(data["seeded_witnesses"].values())
    assert digest(release/"bin/kicad-cli.exe") == data["native_cli_sha256"]
    saved = json.loads((src/"review/saved-drc.json").read_bytes())
    assert not any(saved[k] for k in ("ignored_checks","violations","schematic_parity","unconnected_items"))
    e = json.loads((src/"review/erc.json").read_bytes())
    assert not e["ignored_checks"] and not any(sh["violations"] for sh in e["sheets"])
    geom = (src/(s+".kicad_pcb")).read_text(encoding="utf8")
    declared = set(re.findall(r'\(model "\$\{KICAD10_3DMODEL_DIR\}/([^"]+)"', geom))
    inv = json.loads((models/"ALAM-MODEL-INVENTORY.json").read_bytes())
    subset = [obj for obj in inv["unmodified_files"] if obj["path"] in declared or obj["path"] == "LICENSE.md"]
    assert len(declared) == 5 and len(subset) == 6 and all(digest(models/o["path"]) == o["sha256"] for o in subset)
    glb = (src/"review/full-assembly.glb").read_bytes()
    magic,version,total,length,tag = struct.unpack("<4sIIII",glb[:20])
    assert (magic,version,total,tag) == (b"glTF",2,len(glb),0x4e4f534a)
    g = json.loads(glb[20:20+length])
    names = set(data["assembly_3d"]["named_references"])
    def hasmesh(idx):
        node = g["nodes"][idx]
        return ("mesh" in node and len(g["meshes"][node["mesh"]]["primitives"]) > 0) or any(hasmesh(x) for x in node.get("children", ()))
    actual = {n["name"] for i,n in enumerate(g["nodes"]) if n.get("name") in names and hasmesh(i)}
    assert len(actual) == 45 and actual == names
    dest.mkdir(parents=True)
    def cp(base, p, q=None):
        q=dest/(q or p); q.parent.mkdir(parents=True,exist_ok=True); shutil.copyfile(base/p,q)
    for fname in ["Bank_A.kicad_sch","Bank_B.kicad_sch","fp-lib-table","sym-lib-table","design-intent.json","validation.json"]+[s+x for x in (".kicad_pcb",".kicad_pro",".kicad_sch",".kicad_dru")]:
        cp(src,fname)
    for fname in ("erc.json","drc.json","saved-drc.json","full-assembly.glb","top-copper.svg",s+"-schematic.pdf"):
        cp(src, "review/"+fname)
    plots = data["manufacturing_plots"]
    assert len(plots["gerbers"]) == 11 and len(plots["drills"]) == 2
    for fname in plots["gerbers"]+plots["drills"]+["bom.csv","assembly-positions.csv",s+"-job.gbrjob"]:
        assert pathlib.Path(fname).name == fname
        cp(src,"fabrication-review/"+fname)
    for o in subset:
        cp(models, o["path"],"models/"+o["path"])
    (dest/"models"/"inventory.json").write_text(json.dumps({"upstream":inv["upstream"],"files":subset},indent=2)+"\n",encoding="utf8")
    for key in ("kicad-symbols","kicad-footprints"):
        cp(release,"licenses/"+key+"/LICENSE.md")
    pins=json.loads((release/"BUILD-IDENTITY.json").read_bytes())["libraries"]
    (dest/"PROVENANCE.md").write_text("# CircuitDeck-16 library provenance\n\nOriginal ALAM CAD board and schematic; generated design independently checked by its native CLI. The embedded symbol and footprint sources are the KiCad libraries: https://gitlab.com/kicad/libraries/kicad-symbols/-/tree/"+pins["kicad-symbols"]+" and https://gitlab.com/kicad/libraries/kicad-footprints/-/tree/"+pins["kicad-footprints"]+". Their licenses are in licenses/. Five unmodified KiCad STEP models and their original notices are in models/, including the upstream URL, commit and SHA-256 per file. Four mounting holes are intentionally unpopulated. No claim that these nominal models are manufacturer tolerance drawings.\n",encoding="utf8")
    cp(pathlib.Path(__file__).parent,"README.md")
    launcher = '''@echo off
setlocal
set "ROOT=%~dp0"
set "KICAD10_3DMODEL_DIR=%ROOT%models"
set "KICAD11_3DMODEL_DIR=%ROOT%models"
set "EDA=%~1"
if not defined EDA set "EDA=%ROOT%..\\ALAM-CAD-Windows-x64-50994183715\\bin\\kicad.exe"
if not exist "%EDA%" goto missing
start "" "%EDA%" "%ROOT%CircuitDeck-16.kicad_pro"
exit /b
:missing
echo Supply the path to your ALAM CAD kicad.exe as the first argument.
echo Or open CircuitDeck-16.kicad_pro directly and set the model directory to models.
pause
exit /b 1
'''
    (dest/"OPEN-WITH-MODELS.cmd").write_bytes(launcher.replace("\n","\r\n").encode("ascii"))
    (dest/"OPEN-WITH-MODELS.sh").write_text('#!/bin/sh\nset -eu\nHERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)\nexport KICAD10_3DMODEL_DIR="$HERE/models" KICAD11_3DMODEL_DIR="$HERE/models"\nexec "${1:-kicad}" "$HERE/CircuitDeck-16.kicad_pro"\n',encoding="utf8",newline="\n")
    files=sorted(x for x in dest.rglob("*") if x.is_file())
    (dest/"SHA256SUMS.txt").write_text("".join(digest(x)+"  "+x.relative_to(dest).as_posix()+"\n" for x in files),encoding="ascii",newline="\n")
    with zipfile.ZipFile(archive,"x",compression=zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        for x in files+[dest/"SHA256SUMS.txt"]: z.write(x, (pathlib.Path(dest.name)/x.relative_to(dest)).as_posix())
    with zipfile.ZipFile(archive) as z:
        assert z.testzip() is None
        assert all(hashlib.sha256(z.read((pathlib.Path(dest.name)/x.relative_to(dest)).as_posix())).hexdigest()==digest(x) for x in files)
    return {"file_count":len(files)+1, "zip_bytes":archive.stat().st_size, "zip_sha256":digest(archive),"verified_mesh_refs":len(actual)}

if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("src","models","release","dest","archive"):p.add_argument("--"+n,required=True)
    print(json.dumps(pack(**vars(p.parse_args())),indent=2))
