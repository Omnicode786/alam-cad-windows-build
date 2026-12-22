# SPDX-License-Identifier: GPL-3.0-or-later
"""Exact official-file evidence for declarations emitted by a trusted native KiCad writer.

No model files are opened or executed. Only the explicitly enrolled root is examined.
"""
from collections import Counter
import json
import math
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import stat
from uuid import UUID

LIMIT = 16 * 1024 * 1024
MAX_ROWS = 4096
MAX_DEPTH = 128
_TOKEN = re.compile(rb'\s+|\(|\)|"(?:[^"\\]|\\.)*"|[^\s()"]+', re.DOTALL)
_SAFE_PART = re.compile(r"[A-Za-z0-9_+., @#()-]{1,180}\Z")
_VAR = r"(?:KICAD[1-9][0-9]?_3DMODEL_DIR|KISYS3DMOD)"
_OFFICIAL = re.compile(r"^\$(?:\{" + _VAR + r"\}|\(" + _VAR + r"\))/(.+)$")
_REPARSE = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
FORMATS = frozenset(("wrl", "step", "stp"))
STATES = ("no_declaration","available","missing","unresolved","unsupported","native_body")
KINDS = ("none","official","embedded","project_local","external_or_custom","native_body","unknown_type")


def _link(st):
    return stat.S_ISLNK(st.st_mode) or bool(getattr(st, "st_file_attributes", 0) & _REPARSE)


def trusted_root(raw):
    path = Path(raw)
    if (not path.is_absolute() or str(path).startswith(("//","\\\\")) or ".." in path.parts):
        raise ValueError("Not an absolute local directory")
    for p in [*reversed(path.parents),path]:
        st = p.lstat()
        if _link(st) or not stat.S_ISDIR(st.st_mode):
            raise ValueError("Local model root must have ordinary directory components")
    return path


def exact_file(root, relative):
    """lstat the allowed two-component path; unresolved on errors other than proven absence."""
    if root is None:
        return "unresolved", "library_not_enrolled"
    try:
        trusted_root(root)
    except (OSError, ValueError):
        return "unresolved", "library_unavailable"
    cur = root
    for i, name in enumerate(relative.split("/")):
        cur = cur / name
        try:
            st = cur.lstat()
        except FileNotFoundError:
            return "missing", "exact_file_absent"
        except OSError:
            return "unresolved", "cannot_inspect_entry"
        if _link(st):
            return "unresolved", "linked_entry_not_followed"
        if i == 0 and not stat.S_ISDIR(st.st_mode):
            return "unresolved", "library_entry_not_directory"
    if not stat.S_ISREG(st.st_mode) or st.st_size <= 0:
        return "unresolved", "not_a_nonempty_regular_file"
    return "available", "nonempty_regular_file"


def safe_official(text):
    match = _OFFICIAL.fullmatch(text.replace("\\","/"))
    if not match:
        return None
    parts = match[1].split("/")
    if (len(parts) != 2 or not parts[0].endswith(".3dshapes") or len(parts[0]) <= len(".3dshapes")
            or any(not _SAFE_PART.fullmatch(p) or p.startswith(".") or p.endswith((".", " "))
                   or PureWindowsPath(p).is_reserved() for p in parts)):
        return None
    return "/".join(parts)


def classify(text, root, cache):
    rel = safe_official(text)
    if rel is None:
        if text.startswith(("kicad-embed://","kicad-embed:")):
            kind,reason="embedded","embedded_not_opened"
        elif text.startswith(("${KIPRJMOD}/","$(KIPRJMOD)/")) or (not text.startswith(("/","\\","$",":"))
                and not re.match(r"^[A-Za-z]:|^\w+:",text)):
            kind,reason="project_local","project_model_files_not_enrolled"
        else:
            kind,reason="external_or_custom","custom_or_absolute_path_not_followed"
        return kind,None,None,"unresolved",reason,[]
    if rel not in cache:
        fmt = PurePosixPath(rel).suffix.lower().lstrip(".")
        if fmt not in FORMATS:
            cache[rel]=("official",rel,None,"unsupported","unsupported_file_format",[])
        else:
            state,reason = exact_file(root,rel)
            alternatives=[]
            if state == "missing":
                for ext in sorted(FORMATS - {fmt}):
                    alternate = str(PurePosixPath(rel).with_suffix("."+ext))
                    if exact_file(root,alternate)[0]=="available":
                        alternatives.append(alternate)
            cache[rel]=("official",rel,fmt,state,reason,alternatives)
    return cache[rel]


def _value(raw):
    if raw.startswith(b'"'):
        # Decode native writer's quoted UTF-8 values. Do not interpret these values as paths here.
        return json.loads(raw)
    return raw.decode("utf8")


def declarations(data):
    """Project only immediate board/footprint/model and identity fields from canonical native output."""
    if len(data)>LIMIT:
        raise ValueError("canonical_board_limit")
    stack = []
    root_closed = False
    total = 0
    footprint_ids = set()
    pos = 0
    while pos < len(data):
        m = _TOKEN.match(data,pos)
        if not m: raise ValueError("invalid_token")
        start,pos = pos,m.end()
        ch = data[start:start+1]
        if ch.isspace(): continue
        if ch==b"(":
            if root_closed or len(stack)>=MAX_DEPTH: raise ValueError("invalid_depth")
            stack.append({"key":None,"v":[]})
            continue
        if ch==b")":
            if not stack: raise ValueError("invalid_close")
            f=stack.pop(); key,v=f["key"],f["v"]
            if key is None: raise ValueError("missing_type")
            if not stack:
                if key!=b"kicad_pcb":raise ValueError("not_board")
                root_closed=True
            if len(stack)==3 and stack[0]["key"]==b"kicad_pcb" and stack[1]["key"]==b"footprint" and stack[2]["key"]==b"model":
                model=stack[2]
                if key in (b"type",b"hide",b"opacity"):
                    if len(v)!=1:raise ValueError("malformed_model_metadata")
                    model[key]=_value(v[0])
            if len(stack)==2 and stack[0]["key"]==b"kicad_pcb" and stack[1]["key"]==b"footprint":
                fp=stack[1]
                if key==b"property" and len(v)>=2 and _value(v[0])=="Reference":
                    if "ref" in fp: raise ValueError("duplicate_reference_property")
                    ref=_value(v[1])
                    fp["ref"]=ref if re.fullmatch(r"[A-Za-z0-9_+?*.-]{1,64}",ref) else "[redacted]"
                elif key==b"uuid" and len(v)==1:
                    if "uuid" in fp: raise ValueError("duplicate_uuid")
                    fp["uuid"]=str(UUID(_value(v[0])))
                elif key==b"model":
                    model_type=f.get(b"type")
                    if model_type is None and len(v)!=1:raise ValueError("malformed_model_reference")
                    hidden=f.get(b"hide","no")
                    alpha=float(f.get(b"opacity","1"))
                    if hidden not in ("yes","no") or not math.isfinite(alpha) or not 0<=alpha<=1:
                        raise ValueError("malformed_visibility")
                    fp.setdefault("models",[]).append((model_type,_value(v[0]) if v else None,hidden!="yes",alpha))
                    if len(fp["models"])>MAX_ROWS: raise ValueError("model_count_limit")
            if len(stack)==1 and stack[0]["key"]==b"kicad_pcb" and key==b"footprint":
                if "ref" not in f or "uuid" not in f or f["uuid"] in footprint_ids:
                    raise ValueError("ambiguous_footprint")
                footprint_ids.add(f["uuid"])
                models=f.get("models",[])
                total+=max(1,len(models))
                if total>MAX_ROWS:raise ValueError("model_count_limit")
                yield f["ref"],f["uuid"],models
            continue
        if not stack:raise ValueError("unexpected_atom")
        f=stack[-1]
        if f["key"] is None:
            if pos-start>128:raise ValueError("unexpected_tag")
            f["key"]=data[start:pos]
        # Ignore large embedded data and all nested fields unrelated to declared footprint models.
        elif ((len(stack)==3 and stack[1]["key"]==b"footprint" and f["key"] in (b"uuid",b"model",b"property"))
              or (len(stack)==4 and stack[1]["key"]==b"footprint" and stack[2]["key"]==b"model"
                  and f["key"] in (b"type",b"hide",b"opacity"))):
            if len(f["v"])<3:
                if pos-start>2048:
                    # Other property values are unrelated to this audit; do not retain unbounded content.
                    if f["key"]==b"property" and f["v"] and _value(f["v"][0])!="Reference":
                        f["v"].append(b'""');continue
                    raise ValueError("oversize_model_metadata")
                f["v"].append(data[start:pos])
    if stack or not root_closed:raise ValueError("incomplete_board")


def rows(data,root):
    out=[]; cache={}; affected=set()
    for ref,uid,models in declarations(data):
        affected.add(uid)
        for i,(typ,text,show,alpha) in enumerate(models or [(None,None,None,None)]):
            if not models:
                kind,rel,fmt,state,reason,alt="none",None,None,"no_declaration","footprint_has_no_model_declaration",[]
            elif typ is not None:
                kind,rel,fmt,state,reason,alt=(("native_body",None,None,"native_body","extruded_body_not_rendered",[])
                    if typ=="extruded" else ("unknown_type",None,None,"unsupported","unknown_model_type",[]))
            else:
                if not text:raise ValueError("empty_model_reference")
                kind,rel,fmt,state,reason,alt=classify(text,root,cache)
            out.append(dict(reference=ref,footprint_uuid=uid,declaration_index=i if models else None,
                reference_kind=kind,official_relative=rel,declared_format=fmt,status=state,reason=reason,
                same_stem_files_not_verified=alt,declared_show=show,declared_opacity=alpha,
                loadability="not_tested"))
    return sorted(out,key=lambda r:(r["reference"].casefold(),r["footprint_uuid"],r["declaration_index"] or 0)),len(affected)


def inspect(adapter,engine,args,snap,scratch,design,revision,root):
    name=PurePosixPath(snap.project_file).with_suffix(".kicad_pcb")
    if name.as_posix() not in snap.files:
        raise adapter.DiagnosticError("missing_input","The primary saved board is not enrolled.")
    pcb=design.joinpath(*name.parts)
    exe=str(engine._binary)
    def invoke(cmd,tracked,bound):
        code,log=adapter._invoke([exe,*cmd],binary=engine._binary,scratch=scratch,report=tracked,
                                 seconds=engine._timeout_seconds,max_report_bytes=bound)
        if code!=0:raise adapter.DiagnosticError("native_failure","The native board inspection failed.",native_exit=code)
        return log
    versions=[x.strip() for x in invoke(["--version"],scratch/"version.log",adapter._MAX_REPORT_BYTES).splitlines()
              if re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+[A-Za-z0-9.+_-]{0,48}",x.strip())]
    if len(versions)!=1:raise adapter.DiagnosticError("native_version_unverified","Native reader version unavailable.")
    # Native KiCad reads and normalizes a private throwaway board. Never pass an original project path.
    invoke(["pcb","upgrade","--force",str(pcb)],pcb,LIMIT)
    try:
        st=pcb.lstat()
        if _link(st) or not stat.S_ISREG(st.st_mode) or st.st_size>LIMIT: raise ValueError
        with pcb.open("rb") as f:data=f.read(LIMIT+1)
        report,count=rows(data,root)
    except (ValueError,OverflowError,OSError,RecursionError):
        raise adapter.DiagnosticError("invalid_or_unsupported_model_report",
                                     "Canonical saved-board model declarations could not be projected within limits.") from None
    prefix=args.get("ref_prefix","").casefold()
    sel=[v for v in report if v["reference"].casefold().startswith(prefix)
         and ("status" not in args or v["status"]==args["status"])]
    meta={"project_id":args["project_id"],"snapshot_sha256":revision,"kicad_version":versions[0],
          "footprint_count":count,"declaration_count":sum(r["declaration_index"] is not None for r in report),
          "by_status":dict(sorted(Counter(r["status"] for r in report).items())),
          "library_scope":"enrolled_local_root" if root is not None else "not_enrolled",
          "render_verified":False}
    return meta,report,sel
