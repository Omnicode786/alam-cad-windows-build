"""Retrieve one immutable public ALAM CAD build artifact. Stdlib only."""
import argparse, hashlib, json, os, shutil, sys, zipfile
from pathlib import Path
from urllib import request, parse

REPO = "Omnicode786/alam-cad-windows-build"
RID = 50994183715
AID = 17533597968
OWNERID = 164224694
REPOID = 1506679932
COMMIT = "995ec815467f79f7c53d71de4dc8dbeabcb753cc"
NAME = "ALAM-CAD-Windows-x64-candidate"
OUTER = "2690cba617fd4dbb699cfcfca6f78f3c145c4c8289eb6f0820a0274f3e7120a2"
INNER = "e43ee347992c2247615a2a18b928a4f3a22068f719f66fe8526b317de5283aac"
INAME = "ALAM-CAD-Windows-x64.zip"
BASE = "https://api.github.com/repos/" + REPO

def check(b, reason):
    if not b: raise ValueError(reason)
def digest_reader(fd, dest=None):
    h=hashlib.sha256(); total=0
    for block in iter(lambda:fd.read(1<<20), b""):
        total+=len(block);check(total<=350_000_000,"unexpected artifact size")
        h.update(block)
        if dest is not None: dest.write(block)
    return h.hexdigest()
def validate_outer(path, dest):
    with path.open("rb") as fd: check(digest_reader(fd)==OUTER,"outer ZIP digest mismatch")
    with zipfile.ZipFile(path) as z:
        check(sorted(z.namelist())==sorted([INAME,"SHA256.txt"]),"unexpected outer ZIP layout")
        check(z.getinfo("SHA256.txt").file_size<256,"oversized manifest")
        check(z.read("SHA256.txt").decode("ascii").strip().lower()==INNER,"manifest digest mismatch")
        with z.open(INAME) as s, (dest/INAME).open("xb") as out: check(digest_reader(s,out)==INNER,"inner package digest mismatch")
class OfficialRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        parts=parse.urlsplit(newurl);name=parts.hostname or ""
        check(parts.scheme=="https" and (name=="github.com" or name.endswith((".github.com",".githubusercontent.com",".blob.core.windows.net"))),"unexpected artifact delivery host")
        nxt=super().redirect_request(req,fp,code,msg,headers,newurl)
        if nxt:
            nxt.remove_header("Authorization")
        return nxt
def main():
    ap=argparse.ArgumentParser();ap.add_argument("--delivery",type=Path,required=True)
    ap.add_argument("--verify-local-outer",type=Path,help="offline only: verify an existing archive without reading or using credentials")
    a=ap.parse_args();a.delivery.mkdir(exist_ok=False,parents=False)
    if a.verify_local_outer is not None: validate_outer(a.verify_local_outer,a.delivery);return
    event=json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8"))
    check(os.environ.get("GITHUB_EVENT_NAME")=="workflow_dispatch" and os.environ.get("GITHUB_REPOSITORY")==REPO and os.environ.get("GITHUB_REF")=="refs/heads/main"
          and os.environ.get("GITHUB_ACTOR")=="Omnicode786" and os.environ.get("GITHUB_TRIGGERING_ACTOR")=="Omnicode786"
          and event["repository"]["id"]==REPOID and event["repository"]["owner"]["id"]==OWNERID and event["repository"]["private"] is False
          and event["inputs"]["confirm_standard_public"] in ("true",True)
          and os.environ.get("RUNNER_ENVIRONMENT")=="github-hosted" and os.environ.get("RUNNER_OS")=="Windows","owner-only public hosted workflow required")
    api=request.build_opener(OfficialRedirect())
    def get(suffix):
        req=request.Request(BASE+suffix,headers={"Accept":"application/vnd.github+json","X-GitHub-Api-Version":"2022-11-28","User-Agent":"ALAM-CAD-Single-Candidate-QA"})
        req.add_unredirected_header("Authorization","Bearer "+os.environ["GH_TOKEN"])
        return api.open(req,timeout=90)
    with get(f"/actions/runs/{RID}") as r: run=json.load(r)
    check(run["id"]==RID and run["run_attempt"]==1 and run["head_sha"]==COMMIT and run["head_branch"]=="main" and run["workflow_id"]==463500584 and run["repository"]["id"]==REPOID,"wrong original workflow")
    with get(f"/actions/artifacts/{AID}") as r: art=json.load(r)
    check(art["id"]==AID and art["name"]==NAME and not art["expired"] and art["size_in_bytes"]==343614206
          and art["digest"]=="sha256:"+OUTER and art["workflow_run"]["id"]==RID and art["workflow_run"]["repository_id"]==REPOID
          and art["workflow_run"]["head_sha"]==COMMIT,"artifact expired or provenance mismatch")
    outer=a.delivery/"candidate.outer.zip"
    with get(f"/actions/artifacts/{AID}/zip") as r, outer.open("xb") as f:
        check(digest_reader(r,f)==OUTER,"download digest mismatch")
    validate_outer(outer,a.delivery)
if __name__=="__main__":
    main(); print("Both package hashes verified.")
