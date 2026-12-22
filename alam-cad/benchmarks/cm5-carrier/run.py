# SPDX-License-Identifier: GPL-3.0-or-later
"""Native, isolated ALAM CAD benchmark for a six-layer CM5 carrier engineering change."""
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import tempfile
import time
import xml.etree.ElementTree as ET

UPSTREAM = "1f667ac525d6b29f66e28f75daefec7ee619c571"
TREE = "eebb446163e39441b7a19b14b0b36d9b95cce498"
STEM = "CM5_MINIMA_3"
TRACK = "01edb793-a3bf-4437-9e99-a2ea4eb07a01"
WIRE = "92596099-ece5-4c10-9c2d-aad32a27660a"
RULE = "ALAM sensor bus width"
LAYERS = ["F.Cu", "In1.Cu", "In2.Cu", "In3.Cu", "In4.Cu", "B.Cu"]
PLOT = LAYERS + ["F.Mask", "B.Mask", "F.Silkscreen", "B.Silkscreen", "Edge.Cuts"]
CHECK = ("--format", "json", "--severity-error", "--severity-warning", "--exit-code-violations")
RULES = """(version 1)
(rule "ALAM sensor bus width"
  (condition "A.NetName == '/IO/SCL' || A.NetName == '/IO/SDA'")
  (constraint track_width (min 0.19mm) (max 0.25mm)))
"""


def need(condition, message):
    if not condition:
        raise ValueError(message)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def blocks(text, kind):
    # Anchored to the canonical serialization of this one hash-pinned demo only.
    return re.compile(r"^\t\(" + kind + r"(?=\s)[^\n]*\n.*?^\t\)", re.S | re.M).finditer(text)


def edit_one(text, kind, marker, old, new):
    matches = [m for m in blocks(text, kind) if marker in m[0]]
    need(len(matches) == 1, "Missing/ambiguous " + marker)
    m, = matches
    need(m[0].count(old) == 1, "Unexpected field in " + marker)
    return text[:m.start()] + m[0].replace(old, new) + text[m.end():]


def pin(repo):
    rel = "demos/cm5_minima"
    def git(*args):
        return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()
    need(git("rev-parse", "HEAD:" + rel) == TREE, "This checkout does not contain the pinned demo tree")
    need(not git("status", "--porcelain", "--untracked-files=all", "--", rel), "Source demo must be clean")


def make_project(source, target, variant):
    target.mkdir(exist_ok=False)
    allow = [*source.glob("*.kicad_sch"), *source.glob("*.kicad_pro"), *source.glob("*.kicad_sym"),
             *source.glob("*.kicad_pcb"), source/"fp-lib-table", source/"sym-lib-table",
             source/"LICENSE.txt", source/"README.md"]
    for f in allow:
        shutil.copyfile(f, target/f.name)
    shutil.copytree(source/"CM5IO.pretty", target/"CM5IO.pretty")
    board = target/(STEM + ".kicad_pcb")
    io = target/"IO.kicad_sch"
    pcb, sch = board.read_text("utf8"), io.read_text("utf8")
    if variant != "baseline":
        for ref in ("R501", "R502"):
            who = '(property "Reference" "' + ref + '"'
            sch = edit_one(sch, "symbol", who, '(property "Value" "2k2"', '(property "Value" "1k5"')
            pcbval = "3k3" if variant == "faults" and ref == "R501" else "1k5"
            pcb = edit_one(pcb, "footprint", who, '(property "Value" "2k2"', '(property "Value" "' + pcbval + '"')
        pcb = edit_one(pcb, "segment", TRACK, "(width 0.2)", "(width 0.10)" if variant == "faults" else "(width 0.19)")
        if variant == "faults":
            w, = [m for m in blocks(sch, "wire") if WIRE in m[0]]
            sch = sch[:w.start()] + sch[w.end():]
        io.write_text(sch, "utf8", newline="\n")
        board.write_text(pcb, "utf8", newline="\n")
        (target/(STEM + ".kicad_dru")).write_text(RULES, "utf8", newline="\n")
        shutil.copyfile(Path(__file__).with_name("MODIFICATIONS.md"), target/"ALAM-MODIFICATIONS.md")
    if variant == "eco":
        # Only copy models directly referenced by this board under its own KIPRJMOD.
        models = re.finditer(r'^\t\t\(model "\$\{KIPRJMOD\}/([^"]+)"\n.*?^\t\t\)', pcb, re.M | re.S)
        for s in sorted({m[1] for m in models if "(hide yes)" not in m[0]}):
            src = (source/s).resolve()
            need(src.is_relative_to(source.resolve()), "Project model outside demo")
            if src.is_file():
                (target/s).parent.mkdir(exist_ok=True, parents=True)
                shutil.copyfile(src, target/s)


def parse_netlist(path):
    data = ET.parse(path)
    comps = {c.attrib["ref"]: (c.findtext("value"), c.findtext("footprint"))
             for c in data.findall("./components/comp")}
    pins = {n.attrib["name"]: sorted((p.attrib["ref"], p.attrib["pin"]) for p in n.findall("node"))
            for n in data.findall("./nets/net")}
    return comps, pins


def metrology(folder):
    text = (folder/(STEM + ".kicad_pcb")).read_text("utf8")
    feats, bad, inspect = {}, [], {}
    for m in re.finditer(r'^\t\(footprint "([^"]+)"\n.*?^\t\)', text, re.S | re.M):
        name, block = m[1], m[0]
        ref = re.search(r'\(property "Reference" "([^"]+)"', block)[1]
        lib, mod = name.split(":")
        path = folder/(lib+".pretty")/(mod+".kicad_mod")
        vals = re.findall(r'^\t\t\(pad "([^"]*)"', block, re.M)
        valid = path.is_file() and sorted(vals) == sorted(re.findall(r'^\t\(pad "([^"]*)"', path.read_text("utf8"), re.M))
        if not valid:
            bad.append(ref)
        feats[ref] = name
        if ref in ("J502", "Module301", "R501", "R502"):
            inspect[ref] = {"id": name, "pad_count_including_repeated_numbers": len(vals), "matched_library_pad_numbers": valid}
    nets = re.findall(r'^\t\(net (\d+) "([^"]*)"\)', text, re.M)
    counts = {k: len(re.findall(r'^\t\(' + k + r'(?:\n| )', text, re.M))
              for k in ("segment", "via", "arc", "zone")}
    return {"footprints": len(feats), "unique_footprint_ids": len(set(feats.values())),
            "unresolved_or_mismatched_pad_lists": bad, "spot_checks": inspect,
            "declared_named_pcb_nets": sum(bool(name) for _,name in nets),
            "copper_layers": re.findall(r'^\t\t\(\d+ "([^"]+\.Cu)" signal\)', text, re.M),
            "schematic_files": len(list(folder.glob("*.kicad_sch"))), **counts}


def isolate(work, cli):
    env = {k:os.environ[k] for k in ("SYSTEMROOT","WINDIR","SYSTEMDRIVE","PROGRAMFILES",
           "LD_LIBRARY_PATH","DYLD_LIBRARY_PATH") if k in os.environ}
    for k, part in (("HOME","home"),("USERPROFILE","home"),("KICAD_CONFIG_HOME","config"),
                    ("KICAD_CACHE_HOME","cache"),("KICAD_DOCUMENTS_HOME","docs"),("APPDATA","appdata"),
                    ("LOCALAPPDATA","appdata"),("TMP","temp"),("TEMP","temp"),("TMPDIR","temp")):
        p = work/part
        p.mkdir(exist_ok=True, parents=True)
        env[k] = str(p)
    env.update(PATH=str(cli.parent)+os.pathsep+os.defpath, LANG="C", LC_ALL="C")
    return env


def enroll_libraries(cli, env, version, override):
    # Register only matching bundled public libs in this temporary config; no GUI profile changes.
    share = override.resolve() if override else cli.parent.parent/"share"/"kicad"
    base = Path(env["KICAD_CONFIG_HOME"])/".".join(version.split(".")[:2])
    base.mkdir(parents=True, exist_ok=True)
    for kind, libs, sub, ext, var in (
        ("sym", ["power"], "symbols", ".kicad_sym", "SYMBOL"),
        ("fp", ["Button_Switch_SMD", "Resistor_SMD", "TestPoint"], "footprints", ".pretty", "FOOTPRINT")):
        prefix = f"KICAD{version.split('.')[0]}_{var}_DIR"
        env[prefix] = str(share/sub)
        need(all((share/sub/(lib+ext)).exists() for lib in libs), f"Missing official {sub}; supply --share with matching data")
        entries = [f'  (lib (name "{lib}")(type "KiCad")(uri "${{{prefix}}}/{lib}{ext}")(options "")(descr ""))'
                   for lib in libs]
        (base/(kind+"-lib-table")).write_text("("+kind+"_lib_table\n  (version 7)\n"+"\n".join(entries)+"\n)\n", "utf8")


def glb_check(path):
    b = path.read_bytes()
    magic, ver, size, length, tag = struct.unpack("<4sIIII", b[:20])
    need((magic, ver, size, tag) == (b"glTF", 2, len(b), 0x4E4F534A), "Invalid GLB")
    d = json.loads(b[20:20+length])
    need(d["scenes"] and d["meshes"] and d["nodes"], "Empty 3D scene")
    return {"bytes": size, "nodes": len(d["nodes"]), "meshes": len(d["meshes"]),
            "primitives": sum(len(m["primitives"]) for m in d["meshes"])}


def run(args):
    repo, cli, out = args.source.resolve(), args.cli.resolve(), args.out.resolve()
    pin(repo)
    src = repo/"demos/cm5_minima"
    need(not out.exists(), "Output must be a NEW directory")
    need(not out.is_relative_to(repo), "Choose output outside the checkout")
    out.mkdir(parents=True)
    report = {"schema": 1, "benchmark": "cm5-i2c-eco", "upstream": UPSTREAM, "demo_git_tree": TREE,
              "cli_sha256": sha(cli), "native_runs": {}, "cases": {}}
    mode_sections = ("violations", "unconnected_items", "schematic_parity")
    with tempfile.TemporaryDirectory(prefix="alam-cm5-") as temp:
        scratch = Path(temp)
        env = isolate(scratch, cli)
        def call(label, *words, codes=(0,)):
            start = time.monotonic()
            p = subprocess.run([str(cli), *map(str, words)], cwd=scratch, env=env,
                               capture_output=True, text=True, encoding="utf8", errors="replace", timeout=300)
            report["native_runs"][label] = {"exit": p.returncode, "seconds": round(time.monotonic()-start, 3)}
            need(p.returncode in codes, label + " exit=" + str(p.returncode) + " " + (p.stdout+p.stderr)[-1200:])
            return p.stdout + p.stderr

        report["cli_version"] = call("version","version").strip()
        enroll_libraries(cli, env, report["cli_version"], args.share)
        (out/"README.md").write_bytes(Path(__file__).with_name("README.md").read_bytes())
        previous = {}
        full = {}
        for name in ("baseline", "eco", "faults"):
            folder = (scratch if name == "faults" else out)/name
            make_project(src, folder, name)
            original_files = {p.relative_to(folder): sha(p) for p in folder.rglob("*") if p.is_file()}
            case = report["cases"][name] = {}
            pcb, sch = folder/(STEM+".kicad_pcb"), folder/(STEM+".kicad_sch")
            net = scratch/(name+".xml")
            call(name+" netlist", "sch", "export", "netlist", "--format", "kicadxml", "-o", net, sch)
            comps, pins = parse_netlist(net)
            case["native_netlist"] = {"components":len(comps), "nets":len(pins),
                "pullups":{k:list(comps[k]) for k in ["R501","R502"]},
                "sensor_bus_members":{k:pins[k] for k in ["/IO/SCL","/IO/SDA"]}}
            for ref, sig in [("R501","/IO/SDA"),("R502","/IO/SCL")]:
                need(comps[ref] == ("2k2" if name=="baseline" else "1k5", "CM5IO:R_0402_1005Metric"), "Unexpected pull-up BOM")
                need((ref,"1") in pins["+3V3_PI"], "Pull-up supply lost")
                need(((ref,"2") in pins[sig]) == (ref != "R501" or name != "faults"), "Pull-up bus wiring mismatch")
            if name=="baseline":
                previous["pins"], previous["comps"] = pins, comps
            elif name=="eco":
                need(previous["pins"]==pins, "Topology changed in wiring-preserving ECO")
                need(sorted(k for k in set(comps)|set(previous["comps"]) if comps.get(k)!=previous["comps"].get(k))
                     == ["R501","R502"], "BOM changed outside scope")
                case["metrology"] = metrology(folder)
                need(case["metrology"]["copper_layers"]==LAYERS and case["metrology"]["footprints"] >= 100,
                     "Insufficient copper layers or board scale")
                need(not case["metrology"]["unresolved_or_mismatched_pad_lists"], "Footprint pad-list audit failed")
            for check, design, opts in (("erc",sch,("sch","erc")),("drc_and_parity",pcb,("pcb","drc","--schematic-parity"))):
                dest = scratch/(name+"-"+check+".json")
                log = call(name+" "+check,*opts,*CHECK,"-o",dest,design,codes=(0,5))
                need(not re.search(r"parity.{0,50}(disabled|skipped)|cannot.{0,50}(schematic|netlist)", log, re.I),
                     "Native checker could not establish parity context")
                data = json.loads(dest.read_bytes())
                rows = ([("erc",r) for sheet in data["sheets"] for r in sheet["violations"]] if check=="erc"
                        else [(k,r) for k in mode_sections for r in data[k]])
                full[name,check] = rows
                if name == "faults":
                    # Keep relative, sanitized evidence if an assertion fails; do not copy raw native reports.
                    witnesses = [{k:r.get(k) for k in ("type","severity","description","items")} for _,r in rows
                                 if "R501" in str(r) or RULE in str(r)]
                    (out/("observed-"+check+".json")).write_text(json.dumps(witnesses, indent=2), "utf8")
                case[check] = dict(sorted(Counter(k+"/"+r["severity"]+"/"+r["type"] for k,r in rows).items()))
                if check == "drc_and_parity":
                    case["ignored_checks"] = data.get("ignored_checks", [])
                case.setdefault("native_coverage", {})[check] = data.get("included_severities", [])
            need(all((folder/k).is_file() and sha(folder/k)==digest for k,digest in original_files.items()), "Native validation changed source")
        def get(case, mode, pred):
            return [r for sec,r in full[case,mode] if pred(sec,r)]
        # Witnesses must name the affected native item, not merely increase a total.
        def width_wit(sec,r):
            return r.get("type")=="track_width" and RULE in r["description"] and any(i.get("uuid")==TRACK for i in r["items"])
        def pin_wit(sec,r):
            return r.get("type")=="pin_not_connected" and any("R501" in i.get("description","") for i in r["items"])
        def mismatch(sec,r):
            return sec=="schematic_parity" and "R501" in json.dumps(r)
        for title,mode,predicate in [("narrow_SCL_trace","drc_and_parity",width_wit),("open_SDA_pullup","erc",pin_wit),
                                     ("R501_board_schematic_mismatch","drc_and_parity",mismatch)]:
            observed = {n:len(get(n,mode,predicate)) for n in ("baseline","eco","faults")}
            report.setdefault("fault_witnesses",{})[title] = observed
            need(observed["baseline"]==observed["eco"]==0 and observed["faults"]>0, title+" not independently detected: "+str(observed))
        for mode in ("erc","drc_and_parity"):
            need(report["cases"]["baseline"][mode]==report["cases"]["eco"][mode], "ECO introduced diagnostic count delta in "+mode)
            def identities(rows):
                return Counter((section, r["type"], r["severity"], tuple(sorted(i.get("uuid","") for i in r.get("items",[]))))
                               for section, r in rows)
            need(identities(full["baseline",mode]) == identities(full["eco",mode]),
                 "Native item-level diagnostic set changed in "+mode)
        f = out/"eco"
        pcb = f/(STEM+".kicad_pcb")
        fab = out/"review-exports"
        fab.mkdir()
        call("eco gerbers","pcb","export","gerbers","--no-protel-ext","--layers",",".join(PLOT),"-o",fab,pcb)
        gerbers = sorted(fab.glob("*.gbr"))
        need(len(gerbers)==len(PLOT) and all("M02*" in p.read_text("utf8")[-60:] for p in gerbers), "Incomplete Gerber set")
        call("eco drill","pcb","export","drill","--excellon-separate-th","-o",fab,pcb)
        drills = sorted(fab.glob("*.drl"))
        need(len(drills)>=2 and all("M48" in p.read_text("utf8")[:200] and "M30" in p.read_text("utf8")[-60:] for p in drills),
             "Missing PTH/NPTH Excellon data")
        meshes = {}
        for kind, opts in (("board",["--board-only"]),("connector",["--component-filter","J502"]),("assembly-subset",["--component-filter","J501,J502,J601,J701,J802,Module301,Module302"])):
            model = fab/(kind+".glb")
            call("eco glb "+kind,"pcb","export","glb",*opts,"-o",model,pcb)
            meshes[kind] = glb_check(model)
        need(meshes["assembly-subset"]["meshes"]>meshes["connector"]["meshes"]>meshes["board"]["meshes"], "J502 not represented in 3D export")
        report["review_exports"]={"gerber_files":[p.name for p in gerbers],"drill_files":[p.name for p in drills],"glb":meshes}
    report["pass"] = True
    (out/"result.json").write_text(json.dumps(report, indent=2, ensure_ascii=True)+"\n", "utf8")
    print(str(out/"result.json"))


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--source", type=Path, default=Path(__file__).resolve().parents[3], help="ALAM CAD checkout")
    ap.add_argument("--cli", type=Path, required=True, help="Trusted ALAM CAD kicad-cli.exe or Linux kicad-cli")
    ap.add_argument("--share", type=Path, help="Matching share/kicad directory with official libraries (default derived from native CLI path)")
    ap.add_argument("--out", type=Path, required=True, help="New output directory outside the checkout; never overwritten")
    run(ap.parse_args())
