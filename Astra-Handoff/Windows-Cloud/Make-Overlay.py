"""Prepare a candidate overlay from named files committed in a reviewed checkpoint; never upload it."""
import argparse, hashlib, io, json, re, subprocess, zipfile
from pathlib import Path, PurePosixPath

BASE = "1f667ac525d6b29f66e28f75daefec7ee619c571"
NATIVE = {
    "common/startwizard/startwizard.cpp", "kicad/kicad.cpp", "kicad/kicad_manager_frame.cpp",
    "include/alam_cad_branding.h", "qa/tests/pcbnew/CMakeLists.txt",
}
# Deliberately does not include private handoff docs, actual project journals or design files.
PACKAGES = {"diagnostics", "mcp_stdio", "semantic_snapshot", "editing", "project_memory"}
def git(*args):
    return subprocess.check_output(["git", *args])
def valid(p):
    path=PurePosixPath(p)
    if p!=str(path) or not path.parts or path.is_absolute() or "\\" in p or ":" in p or any(x.startswith(".") for x in path.parts):
        return False
    if p in NATIVE: return True
    return (len(path.parts)==3 and path.parts[0]=="alam-cad" and path.parts[1] in PACKAGES
            and (path.suffix in {".py",".cpp",".h",".cmake",".md"} or path.name in {"requirements.txt","requirements-win-py312.lock"}))
def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument("commit");ap.add_argument("manifest",type=Path)
    ap.add_argument("output",type=Path,help="new directory; outputs are never overwritten")
    args=ap.parse_args()
    if not re.fullmatch(r"[a-f0-9]{40}", args.commit): raise ValueError("Full checkpoint SHA required")
    subprocess.run(["git","merge-base","--is-ancestor",BASE,args.commit],check=True)
    names=json.loads(args.manifest.read_text(encoding="utf-8-sig"))
    if not isinstance(names,list) or not names or len(names)>256 or any(not isinstance(p,str) or not valid(p) for p in names) or len(set(names))!=len(names):
        raise ValueError("Expected deduplicated explicit runtime/test allowlist")
    members=(git("diff","--no-renames","--name-only",BASE,args.commit).decode().splitlines())
    missing=[p for p in members if valid(p) and p not in names]
    if missing: raise ValueError(f"Reviewed runtime changes omitted: {missing!r}")
    out=io.BytesIO();audit={}
    with zipfile.ZipFile(out,"w") as z:
        for p in sorted(names):
            entry=git("ls-tree",args.commit,"--",p)
            if not entry.startswith(b"100644 blob "): raise ValueError(f"Not a regular Git blob: {p}")
            b=git("cat-file","blob",args.commit+":"+p)
            if len(b)>2_000_000 or b"\0" in b: raise ValueError(f"Unexpected size or binary: {p}")
            if re.search(rb"-----BEGIN (?:RSA |OPENSSH |EC )?PRIVATE KEY|ghp_[A-Za-z0-9]{36}|AKIA[A-Z0-9]{16}",b): raise ValueError(f"Review potentially sensitive content: {p}")
            audit[p]=hashlib.sha256(b).hexdigest()
            zi=zipfile.ZipInfo(p,(2026,12,22,0,0,0));zi.compress_type=zipfile.ZIP_DEFLATED
            z.writestr(zi,b)
    blob=out.getvalue()
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        if any(hashlib.sha256(z.read(p)).hexdigest()!=h for p,h in audit.items()): raise ValueError("Archive mismatch")
    result={"upstream":BASE,"checkpoint":args.commit,"overlay":hashlib.sha256(blob).hexdigest(),"members":audit}
    args.output.mkdir(exist_ok=False)
    (args.output/"source-overlay.zip").write_bytes(blob)
    (args.output/"audit.json").write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8")
    print(f"{len(audit)} source blobs verified; checkpoint {args.commit}; overlay {result['overlay']}")
if __name__=="__main__": main()

