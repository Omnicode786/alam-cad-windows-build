# SPDX-License-Identifier: GPL-3.0-or-later
"""Release gate: public board fixture copied to a fresh directory. No GUI or user profile."""
import argparse
import gzip
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess
import tempfile
import zlib

def require(ok, detail):
    if not ok:
        raise RuntimeError(detail)

def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def png_size(path):
    b = path.read_bytes()
    require(b[:8] == bytes.fromhex("89504e470d0a1a0a") and b[12:16] == b"IHDR", path)
    require(int.from_bytes(b[29:33], "big") == zlib.crc32(b[12:29]), "bad IHDR CRC")
    return struct.unpack(">II", b[16:24])

def alpha_bounds(path):
    """Bounding rectangle of well-covered pixels in a native noninterlaced 8-bit RGBA PNG."""
    b=path.read_bytes();w,h=png_size(path)
    require(b[24:29]==bytes((8,6,0,0,0)), "expected 8-bit RGBA PNG")
    at=8;data=bytearray()
    while at<len(b):
        n=int.from_bytes(b[at:at+4],"big"); typ=b[at+4:at+8]
        if typ==b"IDAT": data.extend(b[at+8:at+8+n])
        at+=n+12
        if typ==b"IEND": break
    raw=zlib.decompress(data);stride=4*w
    require(len(raw)==(stride+1)*h, "unexpected decoded rows")
    prev=bytearray(stride);xmin=w;xmax=-1;ymin=h;ymax=-1
    for y in range(h):
        start=y*(stride+1);f=raw[start];row=bytearray(raw[start+1:start+1+stride])
        require(f<=4,"unknown PNG filter")
        for i in range(stride):
            l=row[i-4] if i>=4 else 0;u=prev[i];ul=prev[i-4] if i>=4 else 0
            if f==1: k=l
            elif f==2: k=u
            elif f==3: k=(l+u)//2
            elif f==4:
                pp=l+u-ul;pa,pb,pc=abs(pp-l),abs(pp-u),abs(pp-ul)
                k=l if pa<=pb and pa<=pc else u if pb<=pc else ul
            else: k=0
            row[i]=(row[i]+k)&255
        xs=[x for x in range(w) if row[4*x+3]>=128]
        if xs:
            xmin=min(xmin,xs[0]);xmax=max(xmax,xs[-1]);ymin=min(ymin,y);ymax=max(ymax,y)
        prev=row
    require(0<xmin<=xmax<w-1 and 0<ymin<=ymax<h-1,"subject missing or clipped")
    return xmin,ymin,xmax,ymax

def main():
    args = argparse.ArgumentParser()
    args.add_argument("--package", required=True, type=Path)
    args.add_argument("--baseline-source", type=Path,
                      help="v1 reproduction/report only; NEVER used by the strict candidate gate")
    a = args.parse_args()
    pkg = a.package.resolve()
    cli = pkg / "bin" / ("kicad-cli.exe" if os.name == "nt" else "kicad-cli")
    baseline = a.baseline_source is not None
    src = a.baseline_source.resolve() if baseline else pkg
    observations = {}
    with tempfile.TemporaryDirectory(prefix="alam-product-v2-") as td:
        w = Path(td)
        env = os.environ.copy()
        for k in ("HOME", "APPDATA", "LOCALAPPDATA", "TMPDIR", "TMP", "TEMP",
                  "XDG_CONFIG_HOME", "KICAD_CONFIG_HOME", "KICAD_CACHE_HOME", "KICAD_DOCUMENTS_HOME"):
            d = w / k.lower()
            d.mkdir(exist_ok=True)
            env[k] = str(d)
        env.update(LC_ALL="C", LANG="C")
        def run(*cmd):
            cp = subprocess.run([str(cli), *map(str, cmd)], cwd=w, env=env, capture_output=True, timeout=120)
            return cp.returncode, (cp.stdout + cp.stderr).decode(errors="replace")
        def ok(*cmd):
            rc, log = run(*cmd)
            require(rc == 0, (cmd, rc, log[-1000:]))
            return log
        def mismatch(key, condition):
            observations[key] = bool(condition)
            if not baseline:
                require(condition, key)
        data = src / "qa/data/cli/basic_test"
        gold = pkg / "qa/data/cli/basic_test/basic_test.erc.json"
        mismatch("exact_packaged_erc_golden", gold.is_file() and
                 sha(gold) == "645a30ea0acce4820f30f0b0398e4d0ea6dd1eae3906a47965cf6a6a5b7bb23d")
        bd = (data / "basic_test.kicad_pcb").read_bytes()
        project = (data / "basic_test.kicad_pro").read_bytes()
        original = b"${KICAD6_3DMODEL_DIR}/Resistor_SMD.3dshapes/R_1206_3216Metric.wrl"
        require(bd.count(original) == 3, "unexpected 1206 fixture layout")
        board = w / "basic_test.kicad_pcb"
        # Keep the negative independent of installed official models: do not rely on any ambient library miss.
        negative = bd.replace(original, b"${KIPRJMOD}/resistor.step")
        for external in (b"${KICAD6_3DMODEL_DIR}/Package_TO_SOT_SMD.3dshapes/SOT-23-5.wrl",
                         b"${KICAD6_3DMODEL_DIR}/Capacitor_SMD.3dshapes/C_1206_3216Metric.wrl"):
            require(negative.count(external)==1,"unexpected fixture model assignment")
            negative=negative.replace(external, b"${KIPRJMOD}/deliberately-absent.step")
        board.write_bytes(negative)
        (w / "basic_test.kicad_pro").write_bytes(project)
        board_sha = sha(board)
        model = src / "qa/data/pcbnew/step_embedded_alternates/R_1206_3216Metric.step.gz"
        require(sha(model) == "b6947fd966d96de42ae299772233d29a6b0262ecd28cbedd4662026154dfa389", model)
        (w / "resistor.step").write_bytes(gzip.decompress(model.read_bytes()))

        dims = []
        for width,height,bg in [(640,480,"transparent"),(640,480,"opaque"),(1024,768,"opaque"),
                                (641,479,"transparent"),(479,641,"opaque")]:
            ok("pcb","render","--width",width,"--height",height,"--background",bg,
               "--rotate","35,0,35","-o","angle.png", board)
            dims.append(png_size(w/"angle.png"))
        observations["actual_png_sizes"] = dims
        mismatch("exact_raster", dims == [(640,480),(640,480),(1024,768),(641,479),(479,641)])
        if not baseline:
            # At fixed height the native camera's scale is independent of width.
            # A wider viewport must translate the same board horizontally, not stretch or shrink it.
            for projection in ([],["--perspective"]):
                bounds=[]
                for width in (640,768):
                    ok("pcb","render",*projection,"--width",width,"--height",480,"--background","transparent",
                       "--rotate","35,0,35","--zoom","0.75","-o","aspect.png",board)
                    bounds.append(alpha_bounds(w/"aspect.png"))
                require(all(abs((right-left)-shift)<=2 for left,right,shift in
                            zip(bounds[0],bounds[1],(64,0,64,0))), ("altered camera framing",bounds))
            ok("pcb","render","--width","1","--height","1","-o","one.png", board)
            require(png_size(w/"one.png") == (1,1), "minimum supported output")
        gerbers = ("pcb","export","gerbers","--no-protel-ext")
        for label,options in [("mixed",["-l","F.Cu,NotALayer"]),("unknown",["-l","NotALayer"]),
                              ("common",["-l","F.Cu,B.Cu","--common-layers","Edge.Cuts,NotALayer"])]:
            out = w/label; out.mkdir()
            marker = out/"keep.txt";marker.write_bytes(b"do not remove")
            rc, _ = run(*gerbers,*options,"-o",out,board)
            mismatch("bad_layer_"+label, rc == 1 and list(out.iterdir()) == [marker])
            require(marker.read_bytes() == b"do not remove", "sentinel damaged")
        gd=w/"manifest-collision";gd.mkdir()
        collision=gd/"basic_test-job.gbrjob";collision.mkdir()
        sent=collision/"keep.txt";sent.write_bytes(b"unchanged")
        rc,_=run(*gerbers,"-l","F.Cu,B.Cu,Edge.Cuts","-o",gd,board)
        mismatch("reject_manifest_directory", rc == 4 and list(gd.iterdir()) == [collision])
        require(sent.read_bytes() == b"unchanged","pre-existing directory changed")
        good=w/"normal-unicode-Î©";good.mkdir()
        ok(*gerbers,"-l","F&B.Cu,Edge.Cuts","-o",good,board)
        manifest=json.loads((good/"basic_test-job.gbrjob").read_text(encoding="utf8"))
        refs=[v["Path"] for v in manifest["FilesAttributes"]]
        require(len(refs)==3 and all((good/f).is_file() for f in refs),"missing plotted files")

        for fmt in ("glb","step"):
            dst=w/("normal."+fmt)
            ok("pcb","export",fmt,"-o",dst,board)
            if fmt=="glb":
                b=dst.read_bytes()
                magic,ver,length,n,tag=struct.unpack_from("<4sIII4s",b)
                require((magic,ver,length,tag)==(b"glTF",2,len(b),b"JSON"),"bad GLB")
                refs={z.get("name") for z in json.loads(b[20:20+n])["nodes"]}
                require({"R1","R2","R3"} <= refs,"component placement missing")
            strict=w/("strict."+fmt);strict.write_bytes(b"old assembly")
            flag="--fail-on-missing-models"
            helptext=ok("pcb","export",fmt,"--help")
            mismatch("strict_flag_"+fmt,flag in helptext)
            if baseline:
                continue
            rc,_=run("pcb","export",fmt,flag,"--force","-o",strict,board)
            require(rc != 0 and strict.read_bytes()==b"old assembly","failed strict export overwrote output")
            ok("pcb","export",fmt,flag,"--component-filter","R*","-o",w/("selected."+fmt),board)
            ok("pcb","export",fmt,flag,"--board-only","-o",w/("body."+fmt),board)
        require(sha(board)==board_sha and (w/"basic_test.kicad_pro").read_bytes()==project,"input mutated")
        if not baseline:
            # Unmodified declared legacy models with known STEP companions, this time all are present.
            native=w/"official.kicad_pcb";native.write_bytes(bd)
            (w/"official.kicad_pro").write_bytes(project)
            env["KICAD11_3DMODEL_DIR"]=str(pkg/"share/kicad/3dmodels")
            glb=w/"official.glb"
            ok("pcb","export","glb","--subst-models","--fail-on-missing-models","-o",glb,native)
            payload=glb.read_bytes();sz=struct.unpack_from("<I",payload,12)[0];j=json.loads(payload[20:20+sz])
            require({"U1","C1","R1","R2","R3"}<={n.get("name") for n in j["nodes"]},"official component model missing")
        observations["mode"]="v1 baseline only: known defects are not a passing candidate" if baseline else "candidate"
        print(json.dumps(observations,indent=2))
if __name__=="__main__":
    main()
