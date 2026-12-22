# SPDX-License-Identifier: GPL-3.0-or-later
"""Reconstruct the pinned small Windows CI overlay from cloneable source blobs. No upload."""
import argparse, base64, hashlib, io, json, subprocess, zipfile
from pathlib import Path, PurePosixPath

parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument("output",type=Path,help="new local output directory")
args=parser.parse_args()
root=Path(__file__).resolve().parents[2]
m=json.loads((Path(__file__).resolve().parent/"GitHub-Upload/ci/overlay-manifest.json").read_text(encoding="utf-8-sig"))
if m["checkpoint"]!="e32e91311edddf724db754602f2acd6a40c5ce9d" or len(m["members"])!=31: raise SystemExit("Unexpected approved manifest")
out=io.BytesIO()
with zipfile.ZipFile(out,"w") as z:
    for name, expected in sorted(m["members"].items()):
        p=PurePosixPath(name)
        if p.is_absolute() or ".." in p.parts or ":" in name or "\\" in name: raise SystemExit("Invalid member")
        data=subprocess.check_output(["git","-C",str(root),"cat-file","blob","HEAD:"+name])
        if hashlib.sha256(data).hexdigest()!=expected.lower(): raise SystemExit(f"Source no longer matches checked manifest: {name}")
        info=zipfile.ZipInfo(name,(2026,12,22,0,0,0))
        info.compress_type=zipfile.ZIP_DEFLATED
        info.create_system=0
        z.writestr(info,data)
blob=out.getvalue()
expected="ecdf3d589a1ec085c4dfb15f244702bfe99a8215b17a324806fce08c24c26cb1"
if hashlib.sha256(blob).hexdigest()!=expected or m["overlay"].lower()!=expected: raise SystemExit("ZIP bytes do not match reviewed CI input (including zlib version); no outputs written")
args.output.mkdir(exist_ok=False,parents=True)
(args.output/"source-overlay.zip").write_bytes(blob)
(args.output/"source-overlay.zip.b64").write_bytes(base64.b64encode(blob))
print(f"31 inputs and final SHA256 verified: {expected}")
