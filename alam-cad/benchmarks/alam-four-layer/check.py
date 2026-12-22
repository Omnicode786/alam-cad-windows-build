# SPDX-License-Identifier: GPL-3.0-or-later
"""Native sign-off driver for the *generated engineering prototype*. Never edits a user design.
Refuses prior checkouts as output: creates fixtures fresh, then writes zone fills only to the new board.
"""
from pathlib import Path
import argparse, collections, csv, hashlib, json, os, re, struct, subprocess, tempfile, time
from xml.etree import ElementTree as ET
import design
S=design.STEM
def run_native(cli,share,models,out,full=False):
    raw=design.generate(share,out)
    report={"design":S,"geometry":raw,"native_cli_sha256":hashlib.sha256(cli.read_bytes()).hexdigest(),"calls":{}}
    r=out/"review";r.mkdir(); logdir=out/"logs"; logdir.mkdir()
    with tempfile.TemporaryDirectory(prefix="circuitdeck-config-") as tmp:
        tmp=Path(tmp); env={k:v for k,v in os.environ.items() if k in ("SYSTEMROOT","WINDIR","PROGRAMFILES","SYSTEMDRIVE","LD_LIBRARY_PATH","DYLD_LIBRARY_PATH")}
        for k,d in {"HOME":"home","USERPROFILE":"home","APPDATA":"appdata","LOCALAPPDATA":"appdata","TEMP":"temp","TMP":"temp","TMPDIR":"temp","KICAD_CONFIG_HOME":"config","KICAD_CACHE_HOME":"cache","KICAD_DOCUMENTS_HOME":"docs"}.items():
            d=tmp/d;d.mkdir(exist_ok=True);env[k]=str(d)
        env.update(PATH=str(cli.parent)+os.pathsep+os.defpath,LANG="C",LC_ALL="C")
        def call(n,*a,allowed=(0,),private=False):
            t=time.monotonic();p=subprocess.run([str(cli),*map(str,a)],cwd=out,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding="utf8",errors="replace",timeout=180)
            msg=p.stdout.replace(str(out),"<project>").replace(str(share),"<libraries>").replace(str(cli.parent.parent),"<release>").replace(str(tmp),"<isolated-config>")
            (logdir/(n+".txt")).write_text(msg,"utf8")
            report["calls"][n]={"returncode":p.returncode,"seconds":round(time.monotonic()-t,3)}
            if p.returncode not in allowed: raise RuntimeError(n+" could not run: "+msg[-1800:])
            return msg
        ver=call("version","version").strip(); report["version"]=ver
        v=".".join(ver.split(".")[:2]); num=v.split(".")[0]
        cfg=Path(env["KICAD_CONFIG_HOME"])/v;cfg.mkdir(exist_ok=True)
        for kind,sub,ext,ids,vr in [("fp","footprints",".pretty",design.F.values(),"FOOTPRINT"),("sym","symbols",".kicad_sym",design.FAM.values(),"SYMBOL")]:
            key="KICAD"+num+"_"+vr+"_DIR";env[key]=str(share/sub)
            libs=sorted({f.split(":")[0] for f in ids})
            tab='('+kind+'_lib_table\n  (version 7)\n'+'\n'.join('  (lib (name "'+n+'")(type "KiCad")(uri "\u0024{'+key+'}/'+n+ext+'")(options "")(descr ""))' for n in libs)+'\n)\n'
            (cfg/(kind+"-lib-table")).write_text(tab,"utf8")
        if models:
            for major in (8,9,10,int(num)):env[f"KICAD{major}_3DMODEL_DIR"]=str(models)
        sch=out/(S+".kicad_sch");pcb=out/(S+".kicad_pcb"); xml=r/"native.net"
        call("netlist","sch","export","netlist","--format","kicadxml","-o",xml,sch)
        meta=ET.parse(xml); comps={c.attrib["ref"]:c for c in meta.findall("./components/comp")}
        nodes={n.attrib["name"]:{(p.attrib["ref"],p.attrib["pin"]) for p in n.findall("node")} for n in meta.findall("./nets/net")}
        intended=collections.defaultdict(set)
        for ref,c in design.manifest().items():
            if c["family"]=="flag":continue
            for i,n in c["pins"].items():intended[n].add((ref,i))
        report["connectivity_oracle"]={"intended_nets":len(intended),"schematic_nets":len(nodes),"net_membership_differences":{
            n:{"missing":sorted(intended.get(n,set())-nodes.get(n,set())),"extra":sorted(nodes.get(n,set())-intended.get(n,set()))}
            for n in sorted(set(intended)|set(nodes)) if nodes.get(n,set())!=intended.get(n,set())}}
        opts=("--format","json","--severity-all","--exit-code-violations")
        call("erc","sch","erc",*opts,"-o",r/"erc.json",sch,allowed=(0,5))
        call("drc","pcb","drc",*opts,"--refill-zones","--save-board","--schematic-parity","-o",r/"drc.json",pcb,allowed=(0,5))
        for n in ("erc","drc"):
            d=json.loads((r/(n+".json")).read_bytes())
            rows=[v for sh in d["sheets"] for v in sh["violations"]] if n=="erc" else [v for k in ("violations","unconnected_items","schematic_parity") for v in d[k]]
            report[n]={"findings":dict(sorted(collections.Counter(v["severity"]+"/"+v["type"] for v in rows).items())),
                       "ignored_checks":d.get("ignored_checks",[])}
        report["clean"] = not (report["erc"]["findings"] or report["erc"]["ignored_checks"] or report["drc"]["findings"] or report["drc"]["ignored_checks"] or report["connectivity_oracle"]["net_membership_differences"])
        if full and report["clean"]:
            if not models:raise RuntimeError("Supply the complete verified five-model pack via --models")
            expected=design.manifest(); phys={k:c for k,c in expected.items() if c["family"] not in ("hole","flag")}
            # Test faults on a separate native-generated fixture, never the candidate or a user project.
            fault=tmp/"fault";design.generate(share,fault)
            fb=fault/pcb.name;txt=fb.read_text("utf8")
            tk='(width 0.24)(layer "F.Cu")(net '
            segid=design.uid("track:0:A0_IN")
            pat=r'\(segment\(start [^)]*\)\(end [^)]*\)\(width 0\.24\)\(layer "F\.Cu"\)\(net \d+\)\(uuid "'+segid+r'"\)\)'
            txt,n=re.subn(pat,lambda m:m[0].replace("(width 0.24)","(width 0.10)"),txt)
            if n!=1:raise RuntimeError("Wrong SMD lead trace witness")
            fb.write_text(txt,"utf8")
            fs=fault/"Bank_A.kicad_sch"
            fs.write_text(fs.read_text("utf8").replace('(global_label "A0_IN"','(global_label "QA_OPEN_A0"',1),"utf8")
            call("fault-erc","sch","erc",*opts,"-o",tmp/"fault-e.json",fault/sch.name,allowed=(5,))
            call("fault-drc","pcb","drc",*opts,"--refill-zones","--schematic-parity","-o",tmp/"fault-d.json",fb,allowed=(5,))
            fe=json.loads((tmp/"fault-e.json").read_bytes()); fd=json.loads((tmp/"fault-d.json").read_bytes())
            er=[x for sh in fe["sheets"] for x in sh["violations"]]
            narrow=[x for x in fd["violations"] if x["type"]=="track_width" and any(i.get("uuid")==segid for i in x["items"])]
            parity=[x for x in fd["schematic_parity"] if x["type"]=="net_conflict" and ("A0_IN" in x["description"] or "QA_OPEN_A0" in x["description"])]
            no_label=[x for x in er if x["type"]=="single_global_label" and any("A0_IN" in i.get("description","") or "QA_OPEN_A0" in i.get("description","") for i in x["items"])]
            report["seeded_witnesses"]={"pcb_underwidth_by_track_uuid":len(narrow),"erc_open_channel_label":len(no_label),"parity_input_net_conflict":len(parity)}
            if min(report["seeded_witnesses"].values())<1:
                (out/"validation.json").write_text(json.dumps(report,indent=2),"utf8")
                raise RuntimeError("Missing intentional fault witness: "+str(report["seeded_witnesses"]))
            # The exact persisted board must also pass without a transient in-memory refill.
            call("saved-drc","pcb","drc",*opts,"--schematic-parity","-o",r/"saved-drc.json",pcb)
            saved=json.loads((r/"saved-drc.json").read_bytes())
            if any(saved[k] for k in ("ignored_checks","violations","schematic_parity","unconnected_items")):raise RuntimeError("Saved board does not reproduce the positive oracle")
            fab=out/"fabrication-review";fab.mkdir()
            plots="F.Cu,In1.Cu,In2.Cu,B.Cu,F.Mask,B.Mask,F.Paste,B.Paste,F.Silkscreen,B.Silkscreen,Edge.Cuts"
            call("gerbers","pcb","export","gerbers","--no-protel-ext","--layers",plots,"-o",fab,pcb)
            gs=list(sorted(fab.glob("*.gbr")))
            if len(gs)!=len(plots.split(",")) or not all("M02*" in g.read_text("utf8")[-32:] for g in gs):raise RuntimeError("Incomplete layer plots")
            call("drill","pcb","export","drill","--excellon-separate-th","-o",fab,pcb)
            drills=list(sorted(fab.glob("*.drl")))
            if len(drills)!=2 or not all("M48" in f.read_text()[:150] and "M30" in f.read_text()[-64:] for f in drills):raise RuntimeError("Incomplete NC drill plots")
            call("bom","sch","export","bom","--fields","Reference,Value,Footprint,MPN","--labels","Reference,Value,Footprint,MPN","--group-by","MPN,Value,Footprint","--ref-range-delimiter","","-o",fab/"bom.csv",sch)
            with (fab/"bom.csv").open("r",encoding="utf-8-sig",newline="") as file: bom=list(csv.DictReader(file))
            if {ref:row["MPN"] for row in bom for ref in row["Reference"].split(",")} != {ref:c["mpn"] for ref,c in phys.items()}:raise RuntimeError("Native BOM MPN/ref discrepancy")
            call("centroids","pcb","export","pos","--side","both","--format","csv","--units","mm","-o",fab/"assembly-positions.csv",pcb)
            with (fab/"assembly-positions.csv").open("r",encoding="utf-8-sig",newline="") as file: pos=list(csv.DictReader(file))
            if {row["Ref"] for row in pos}!=set(phys):raise RuntimeError("Native assembly-position reference discrepancy")
            call("schematic-pdf","sch","export","pdf","--exclude-pdf-metadata","-o",r/"CircuitDeck-16-schematic.pdf",sch)
            call("pcb-svg","pcb","export","svg","--mode-single","--fit-page-to-board","--exclude-drawing-sheet","--layers","F.Cu,F.Silkscreen,Edge.Cuts","-o",r/"top-copper.svg",pcb)
            model=r/"full-assembly.glb"
            glog=call("full-glb","pcb","export","glb","--include-silkscreen","--subst-models","-o",model,pcb)
            b=model.read_bytes();magic,ver3,n,l,tag=struct.unpack("<4sIIII",b[:20])
            if (magic,ver3,n,tag)!=(b"glTF",2,len(b),0x4E4F534A):raise RuntimeError("Invalid GLB container")
            g=json.loads(b[20:20+l]); instances={node.get("name","") for node in g["nodes"]} & set(phys)
            if instances!=set(phys):raise RuntimeError("3D instances missing: "+str(sorted(set(phys)-instances)))
            report["manufacturing_plots"]={"copper_layers":4,"gerbers":[p.name for p in gs],"drills":[p.name for p in drills],"bom_parts":len(phys),"bom_lines":len(bom),"position_rows":len(pos)}
            report["assembly_3d"]={"required_model_instances":len(phys),"present_named_instances":len(instances),"named_references":sorted(instances),"meshes":len(g["meshes"]),"nodes":len(g["nodes"]),"bytes":n,"four_mounting_holes_expect_no_component_model":True}
        (out/"validation.json").write_text(json.dumps(report,indent=2),"utf8")
    return report

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for k in ["cli","share","out"]:p.add_argument("--"+k,type=Path,required=True)
    p.add_argument("--models",type=Path)
    p.add_argument("--full",action="store_true",help="Require native negative controls and BOM/drill/Gerber/3D checks")
    a=p.parse_args();z=run_native(a.cli.resolve(),a.share.resolve(),a.models,a.out.resolve(),a.full)
    print(json.dumps({k:(v if k not in ("erc","drc") else v["findings"]) for k,v in z.items() if k!="calls"},indent=1))
