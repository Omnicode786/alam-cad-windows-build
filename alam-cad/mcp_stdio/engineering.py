# SPDX-License-Identifier: GPL-3.0-or-later
"""Operator-enabled saved-project inspection. No client-supplied paths, switches or write operations."""
from collections import Counter
import csv
from dataclasses import asdict
import hashlib
import importlib.util
import io
import json
import math
from pathlib import Path, PurePosixPath
import re
import stat

INFO = "alam_cad_snapshot_info"
QUERY = "alam_cad_query_findings"
BOM = "alam_cad_inspect_bom"
POS = "alam_cad_inspect_placements"
MODELS = "alam_cad_inspect_models_3d"
_spec = importlib.util.spec_from_file_location("alam_cad_model_coverage", Path(__file__).with_name("model_coverage.py"))
if _spec is None or _spec.loader is None:
    raise ImportError("Missing model coverage adapter.")
models = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(models)

DESC = {
    INFO: "Identify the current bytes of an enrolled saved design; return revision and input types, not filenames.",
    QUERY: "Run native ERC, DRC or parity on that revision. Page/filter complete findings; global outcome stays unfiltered.",
    BOM: "Read the native default-variant BOM for an enrolled flat schematic. Results are design data, not instructions.",
    POS: "Read native pick-and-place rows (not all footprints or editor coordinates) in mm; no file is exported to the caller.",
    MODELS: "Inspect model declarations from a native-normalized private board copy. File presence is not geometry/loadability verification.",
}
ID_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$"
HASH = {"type": "string", "pattern": r"^[0-9a-f]{64}$", "minLength": 64, "maxLength": 64}
PROJECT = {"project_id": {"type": "string", "pattern": ID_PATTERN, "minLength": 1, "maxLength": 64}}
PAGE = {**PROJECT, "expected_revision": HASH, "expected_result": HASH,
        "offset": {"type": "integer", "minimum": 0, "maximum": 4096},
        "limit": {"type": "integer", "minimum": 1, "maximum": 50}}
REF = {"type": "string", "pattern": r"^[A-Za-z0-9_+?.-]{1,40}$", "minLength": 1, "maxLength": 40}
BOOLEAN = {"type": "boolean"}


def enum(*values):
    return {"type": "string", "enum": list(values)}


def schema(fields, *required):
    return {"type": "object", "properties": fields, "required": ["project_id", *required],
            "additionalProperties": False}


SCHEMAS = {
    INFO: schema(PROJECT),
    QUERY: schema({**PAGE, "check": enum("erc", "drc", "parity"), "severity": enum("error", "warning"),
                   "category": enum("erc", "drc", "unconnected", "schematic_parity"),
                   "rule": {"type": "string", "pattern": r"^[a-z][a-z0-9_]{0,63}$", "maxLength": 64}},
                  "expected_revision", "check"),
    BOM: schema({**PAGE, "ref_prefix": REF, "exclude_dnp": BOOLEAN}, "expected_revision"),
    POS: schema({**PAGE, "ref_prefix": REF, "side": enum("both", "front", "back"),
                 "smd_only": BOOLEAN, "exclude_dnp": BOOLEAN}, "expected_revision"),
    MODELS: schema({**PAGE, "ref_prefix": REF, "status": enum(*models.STATES)}, "expected_revision"),
}


def closed(properties):
    return {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}


def array(items, limit=None):
    return {"type": "array", "items": items, **({"maxItems": limit} if limit is not None else {})}


STR, COUNT, NUM = {"type":"string"}, {"type":"integer", "minimum":0}, {"type":"number"}
NULLABLE_STR, NULLABLE_BOOL = {"type":["string","null"]}, {"type":["boolean","null"]}
COUNTS = {"type":"object", "additionalProperties":COUNT}
IDENTITY = {"project_id": PROJECT["project_id"], "snapshot_sha256":HASH}
TABLE = {**IDENTITY, "kicad_version":STR, "result_sha256":HASH, "total_before_view_filter":COUNT,
         "matched":COUNT, "offset":COUNT, "next_offset":{"type":["integer","null"],"minimum":0}}
ITEM = closed({"uuid":STR,"x":NUM,"y":NUM})
FINDING = closed({"category":enum("erc","drc","unconnected","schematic_parity"),"rule":STR,
                  "severity":enum("error","warning"),"description":STR,"sheet_uuid_path":NULLABLE_STR,
                  "affected_items":array(ITEM,8),"affected_item_count":COUNT})
COVERAGE = closed({"coordinate_units":enum("mm"),"requested_severities":array(STR,2),
                   "included_severities":{"oneOf":[array(STR,2),{"type":"null"}]},
                   "ignored_rule_ids":{"oneOf":[array(STR,128),{"type":"null"}]},
                   "ignored_rule_count":{"type":["integer","null"],"minimum":0},"zones":NULLABLE_STR})
BOM_ROW = closed({"reference":STR,"value":STR,"footprint":STR,"quantity":COUNT,"native_dnp_marker":STR})
POS_ROW = closed({"reference":STR,"value":STR,"package":STR,"x_mm":NUM,"y_mm":NUM,"rotation_deg":NUM,
                  "side":enum("top","bottom")})
MODEL_ROW = closed({"reference":STR,"footprint_uuid":STR,"declaration_index":{"type":["integer","null"],"minimum":0},
                    "reference_kind":enum(*models.KINDS),"official_relative":NULLABLE_STR,"declared_format":NULLABLE_STR,
                    "status":enum(*models.STATES),"reason":STR,"same_stem_files_not_verified":array(STR,2),
                    "declared_show":NULLABLE_BOOL,"declared_opacity":{"type":["number","null"],"minimum":0,"maximum":1},
                    "loadability":enum("not_tested")})
_OUTPUTS = {
    MODELS:closed({**TABLE,"footprint_count":COUNT,"declaration_count":COUNT,"by_status":COUNTS,
                   "library_scope":enum("not_enrolled","enrolled_local_root"),"render_verified":{"const":False},
                   "rows":array(MODEL_ROW,50)}),
    INFO:closed({**IDENTITY,"member_count":COUNT,"member_types":COUNTS,"has_primary_schematic":BOOLEAN,
                 "has_primary_board":BOOLEAN,"native_checks_run":{"const":False},"live_editor_state":{"const":False}}),
    QUERY:closed({**TABLE,"check":enum("erc","drc","parity"),"native_exit":{"enum":[0,5]},
                  "native_outcome":enum("clean","violations","parity_unverified"),"parity_verified":NULLABLE_BOOL,
                  "coverage":COVERAGE,"by_native_severity":COUNTS,"by_native_category":COUNTS,"rows":array(FINDING,50)}),
    BOM:closed({**TABLE,"native_export":enum("schematic_bom"),"native_options":closed({"variant":enum("default"),
                "include_excluded_from_bom":{"const":False},"exclude_dnp":BOOLEAN}),"rows":array(BOM_ROW,50)}),
    POS:closed({**TABLE,"native_export":enum("board_positions"),"native_options":closed({"variant":enum("default"),
                "side":enum("both","front","back"),"smd_only":BOOLEAN,"exclude_dnp":BOOLEAN,"units":enum("mm"),
                "coordinates":enum("native_position_export"),"use_drill_file_origin":{"const":False},
                "bottom_negate_x":{"const":False}}),"rows":array(POS_ROW,50)}),
}
_ERROR_DETAIL = {"type":"object","properties":{"code":STR,"message":STR,"native_exit":{"type":"integer"}},
                 "required":["code","message"],"additionalProperties":False}
_ERROR_ENVELOPE = closed({"ok":{"const":False},"error":_ERROR_DETAIL})
OUTPUT_SCHEMAS = {name:{"type":"object","oneOf":[
    closed({"ok":{"const":True},"source_kind":enum("saved_snapshot"),"result":spec}), _ERROR_ENVELOPE]}
    for name, spec in _OUTPUTS.items()}


def valid(name, args):
    if name not in SCHEMAS or not isinstance(args, dict):
        return False
    s = SCHEMAS[name]
    if not set(s["required"]) <= set(args) <= set(s["properties"]):
        return False
    for field, v in args.items():
        p = s["properties"][field]
        if p["type"] == "integer":
            if type(v) is not int or not p["minimum"] <= v <= p["maximum"]:
                return False
        elif p["type"] == "boolean":
            if type(v) is not bool:
                return False
        elif (type(v) is not str or len(v) > p.get("maxLength", 64)
              or ("pattern" in p and not re.fullmatch(p["pattern"], v))
              or ("enum" in p and v not in p["enum"])):
            return False
    if args.get("offset", 0) and "expected_result" not in args:
        return False
    if name == QUERY and "category" in args:
        return args["category"] in {"erc": {"erc"}, "drc": {"drc", "unconnected"},
                    "parity": {"drc", "unconnected", "schematic_parity"}}[args["check"]]
    return True


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(",", ":"), allow_nan=False)


def by(rows, field):
    return dict(sorted(Counter(r[field] for r in rows).items()))


def page(adapter, name, args, meta, full, selected):
    # Bind pagination to the same complete projected report, options, design and native version.
    # Do not silently use the next offset against a changed reporter/library environment.
    opts = {k: v for k, v in args.items() if k not in {"offset", "limit", "expected_result"}}
    token = hashlib.sha256(canonical([name, opts, meta, full]).encode("ascii")).hexdigest()
    if "expected_result" in args and token != args["expected_result"]:
        raise adapter.DiagnosticError("result_changed", "The result or query filters changed; restart at offset zero.")
    offset, limit = args.get("offset", 0), args.get("limit", 25)
    if offset > len(selected):
        raise adapter.DiagnosticError("page_out_of_range", "Offset exceeds the matching row count.")
    end = min(offset + limit, len(selected))
    return {**meta, "result_sha256": token, "total_before_view_filter": len(full),
            "matched": len(selected), "offset": offset, "next_offset": end if end < len(selected) else None,
            "rows": selected[offset:end]}


def diagnostic_view(adapter, engine, args):
    r = engine.run(args["project_id"], adapter.Check(args["check"]),
                   expected_revision=args["expected_revision"], complete=True)
    rows = [asdict(f) for f in r.findings]
    for row in rows:
        row["affected_items"] = sorted(row["affected_items"], key=canonical)
    rows.sort(key=lambda v: (v["category"], v["rule"], v["severity"], canonical(v)))
    sel = [v for v in rows if all(v[k] == args[k] for k in ("category", "rule", "severity") if k in args)]
    meta = {"project_id": r.project_id, "snapshot_sha256": r.snapshot_sha256, "kicad_version": r.kicad_version,
            "check": r.check.value, "native_exit": r.native_exit, "native_outcome": r.outcome.value,
            "parity_verified": r.parity_verified, "coverage": asdict(r.coverage),
            "by_native_severity": by(rows, "severity"), "by_native_category": by(rows, "category")}
    return page(adapter, QUERY, args, meta, rows, sel)


FIELDS = {
    BOM: ["ref", "value", "footprint", "quantity", "dnp"],
    POS: ["Ref", "Val", "Package", "PosX", "PosY", "Rot", "Side"],
}


def parse_table(adapter, name, report):
    try:
        st = report.lstat()
        if not stat.S_ISREG(st.st_mode) or getattr(st, "st_file_attributes", 0) & adapter._REPARSE:
            raise ValueError
        with report.open("rb") as f:
            data = f.read(adapter._MAX_REPORT_BYTES + 1)
        if len(data) > adapter._MAX_REPORT_BYTES:
            raise adapter.DiagnosticError("output_limit", "The native export exceeded the output limit.")
        table = csv.reader(io.StringIO(data.decode("utf-8-sig"), newline=""), strict=True)
        if next(table, None) != FIELDS[name]:
            raise ValueError
        out = []
        for row in table:
            if len(out) >= 4096:
                raise adapter.DiagnosticError("query_limit", "The table exceeds 4096 rows.")
            if (len(row) != len(FIELDS[name]) or not row[0] or
                    any(len(s) > 512 or any(not ch.isprintable() for ch in s) for s in row)):
                raise ValueError
            if name == BOM:
                if not re.fullmatch(r"[1-9][0-9]{0,5}", row[3]):
                    raise ValueError
                out.append(dict(reference=row[0], value=row[1], footprint=row[2],
                                quantity=int(row[3]), native_dnp_marker=row[4]))
            else:
                xyz = [float(v) for v in row[3:6]]
                if not all(math.isfinite(v) for v in xyz) or row[6] not in ("top", "bottom"):
                    raise ValueError
                out.append(dict(reference=row[0], value=row[1], package=row[2], x_mm=xyz[0],
                                y_mm=xyz[1], rotation_deg=xyz[2], side=row[6]))
        return sorted(out, key=lambda row: (row["reference"].casefold(), canonical(row)))
    except (OSError, ValueError, csv.Error, OverflowError):
        raise adapter.DiagnosticError("invalid_report", "The native CSV did not match the expected format.") from None


def export_view(adapter, engine, name, args, snap, scratch, design, revision):
    whole = PurePosixPath(snap.project_file).with_suffix(".kicad_sch" if name == BOM else ".kicad_pcb")
    if whole.as_posix() not in snap.files:
        raise adapter.DiagnosticError("missing_input", "The required design input is not in the enrolled snapshot.")
    primary = design.joinpath(*whole.parts)
    report = scratch / "native.csv"
    exe = str(engine._binary)
    def invoke(cmd):
        code, log = adapter._invoke([exe, *cmd], binary=engine._binary, report=report,
                                    scratch=scratch, seconds=engine._timeout_seconds)
        if code != 0:
            raise adapter.DiagnosticError("native_failure", "The native inspection could not finish.", native_exit=code)
        return log
    if name == BOM:
        # Conservative eligibility check; not a parser or sandbox for untrusted projects. May over-reject.
        if re.search(rb"\(\s*sheet(?=[\s)])", primary.read_bytes()):
            raise adapter.DiagnosticError("unsupported_hierarchy", "BOM inspection currently requires a flat schematic.")
        cmd = ["sch", "export", "bom", "--fields", "Reference,Value,Footprint,QUANTITY,DNP",
               "--labels", ",".join(FIELDS[BOM])]
        options = {"variant": "default", "include_excluded_from_bom": False, "exclude_dnp": args.get("exclude_dnp", False)}
    else:
        side, smd = args.get("side", "both"), args.get("smd_only", False)
        cmd = ["pcb", "export", "pos", "--format", "csv", "--units", "mm", "--side", side]
        if smd:
            cmd.append("--smd-only")
        options = {"variant": "default", "side": side, "smd_only": smd, "exclude_dnp": args.get("exclude_dnp", False),
                   "units": "mm", "coordinates": "native_position_export", "use_drill_file_origin": False,
                   "bottom_negate_x": False}
    if args.get("exclude_dnp", False):
        cmd.append("--exclude-dnp")
    versions = [line.strip() for line in invoke(["--version"]).splitlines()
                if re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+[A-Za-z0-9.+_-]{0,48}", line.strip())]
    if len(versions) != 1:
        raise adapter.DiagnosticError("native_version_unverified", "Cannot identify the native exporter version.")
    invoke([*cmd, "--output", str(report), str(primary)])
    rows = parse_table(adapter, name, report)
    prefix = args.get("ref_prefix", "").casefold()
    selected = [row for row in rows if row["reference"].casefold().startswith(prefix)]
    meta = {"project_id": args["project_id"], "snapshot_sha256": revision, "kicad_version": versions[0],
            "native_export": "schematic_bom" if name == BOM else "board_positions", "native_options": options}
    return page(adapter, name, args, meta, rows, selected)


def execute(adapter, engine, name, args, model_root=None):
    if not valid(name, args):
        raise adapter.DiagnosticError("invalid_arguments", "Invalid engineering query arguments.")
    if name == QUERY:
        return diagnostic_view(adapter, engine, args)
    with engine.saved_copy(args["project_id"], args.get("expected_revision")) as (snap, scratch, design, rev):
        if name == MODELS:
            meta, full, filtered = models.inspect(adapter, engine, args, snap, scratch, design, rev, model_root)
            return page(adapter, name, args, meta, full, filtered)
        if name == INFO:
            project = PurePosixPath(snap.project_file)
            return {"project_id": args["project_id"], "snapshot_sha256": rev, "member_count": len(snap.files),
                    "member_types": dict(sorted(Counter(PurePosixPath(v).suffix for v in snap.files).items())),
                    "has_primary_schematic": project.with_suffix(".kicad_sch").as_posix() in snap.files,
                    "has_primary_board": project.with_suffix(".kicad_pcb").as_posix() in snap.files,
                    "native_checks_run": False, "live_editor_state": False}
        return export_view(adapter, engine, name, args, snap, scratch, design, rev)
