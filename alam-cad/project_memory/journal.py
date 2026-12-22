"""Local intent/evidence journal. It cannot open, change or attest a CAD design."""
from __future__ import annotations

from contextlib import closing
from dataclasses import dataclass
from decimal import Decimal, localcontext
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import unicodedata
from urllib.parse import urlsplit

ID = re.compile(r"[a-z][a-z0-9_-]{0,47}")
SHA = re.compile(r"[0-9a-f]{64}")
DEC = re.compile(r"(?:0|[1-9][0-9]{0,8})(?:\.[0-9]{1,9})?")
MAX_RECORDS, MAX_SNAPSHOTS, MAX_PAYLOAD = 96, 192, 384 * 1024


class Invalid(ValueError):
    pass


class Stale(Invalid):
    pass


def require(check, reason):
    if not check:
        raise Invalid(reason)


def keys(obj, *fields):
    require(type(obj) is dict and set(obj) == set(fields), "incorrect record fields")


def token(value, pattern=ID):
    require(type(value) is str and pattern.fullmatch(value), "invalid identifier or revision")
    return value


def label(s, limit=512):
    require(type(s) is str and 0 < len(s) <= limit and s == s.strip()
            and not any(unicodedata.category(c).startswith("C") for c in s), "invalid text")
    return s


def packed(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True,
                      separators=(",", ":")).encode("utf-8")


def digest(blob):
    return hashlib.sha256(blob).hexdigest()


def evaluate(data):
    """Tiny dimensional whitelist, not a simulator or an expression evaluator."""
    keys(data, "formula", "inputs")
    formula = token(data["formula"])
    units, output = {"dc_power": (("V", "A"), "W"),
                     "current_sum": (("A", "A"), "A")}.get(formula, (None, None))
    args = data["inputs"]
    require(units and type(args) is list and len(args) == 2, "unsupported formula or arity")
    values = []
    for arg, unit in zip(args, units):
        keys(arg, "value", "unit")
        require(arg["unit"] == unit and type(arg["value"]) is str
                and DEC.fullmatch(arg["value"]), "invalid quantity or unit")
        values.append(Decimal(arg["value"]))
    with localcontext() as ctx:
        ctx.prec = 48
        result = values[0] * values[1] if formula == "dc_power" else sum(values)
        return {"value": format(result, "f"), "unit": output}


def prepare(proposal):
    keys(proposal, "id", "kind", "data", "refs")
    record_id, kind = token(proposal["id"]), token(proposal["kind"])
    refs = proposal["refs"]
    require(type(refs) is list and len(refs) <= 12, "invalid references")
    for ref in refs:
        token(ref)
    require(len(set(refs)) == len(refs) and record_id not in refs, "duplicate or self reference")
    data = proposal["data"]
    if kind == "evidence":
        keys(data, "publisher", "document", "edition", "locator", "source_url", "content_sha256")
        for f in ("publisher", "document", "edition", "locator"):
            label(data[f], 160)
        url = label(data["source_url"], 512)
        try:
            u = urlsplit(url)
            ok = (u.scheme == "https" and u.hostname and u.username is None
                  and u.password is None and u.port in (443, None) and not u.query and not u.fragment
                  and "\\" not in url and " " not in url)
        except ValueError:
            ok = False
        require(ok, "expected inert HTTPS citation with no credentials, query or fragment")
        token(data["content_sha256"], SHA)
        require(not refs, "evidence cannot depend on other records")
    elif kind == "requirement":
        keys(data, "statement", "priority", "acceptance")
        require(data["priority"] in ("must", "prefer"), "invalid requirement priority")
        label(data["statement"]); label(data["acceptance"])
    elif kind == "assumption":
        keys(data, "statement", "how_to_check")
        label(data["statement"]); label(data["how_to_check"])
    elif kind == "calculation":
        require(refs, "calculation needs a source or assumption")
        result = evaluate(data)
        data = {**data, "result": result}
    elif kind == "decision":
        keys(data, "choice", "rationale", "alternatives")
        label(data["choice"]); label(data["rationale"])
        alternatives = data["alternatives"]
        require(type(alternatives) is list and 0 < len(alternatives) <= 6 and refs,
                "decision needs alternatives and supporting references")
        for option in alternatives:
            keys(option, "option", "reason_rejected")
            label(option["option"]); label(option["reason_rejected"])
    else:
        raise Invalid("unsupported kind")
    return record_id, {"kind": kind, "data": data, "refs": sorted(refs)}


@dataclass(frozen=True)
class Snapshot:
    revision: str
    payload: bytes

    def view(self):
        """Detached copy. Edits never affect journal history."""
        return json.loads(self.payload)

    def review_needed(self):
        v = self.view()
        records = v["records"]
        cache = {}
        def stale(key):
            if key not in cache:
                r = records[key]
                cache[key] = (r["at_design"] != v["design_revision"] or any(
                    digest(packed(records[ref])) != pin or stale(ref)
                    for ref, pin in r["basis"].items()))
            return cache[key]
        return sorted(k for k in records if stale(k))


class Journal:
    """Trusted host assigns a fresh dedicated private directory, not an MCP argument."""
    NAME = "intent.sqlite3"

    def __init__(self, root, project):
        self.root = Path(root)
        self.project = token(project)
        self.file = self.root / self.NAME

    def _safe(self):
        # Threat boundary: exclusive ownership by trusted local OS user is required.
        # Reject traversals, symbolic links and Windows junctions even within that root.
        p = self.root
        require(p.is_absolute() and ".." not in p.parts, "absolute trusted directory required")
        for parent in (p, *p.parents):
            require(not parent.is_symlink() and not parent.is_junction(), "linked root")
        for tail in ("", "-shm", "-wal", "-journal"):
            candidate = self.root / (self.NAME + tail)
            require(not candidate.is_symlink() and not candidate.is_junction(), "linked database")
            if candidate.exists():
                require(candidate.is_file() and candidate.stat().st_nlink == 1, "linked or special file")

    @classmethod
    def create(cls, root, project, design_revision):
        j = cls(root, project)
        token(design_revision, SHA)
        j._safe()
        j.root.mkdir(mode=0o700, parents=False, exist_ok=False)
        with closing(sqlite3.connect(j.file)) as conn, conn:
            conn.execute("CREATE TABLE revisions (n INTEGER PRIMARY KEY, rev TEXT UNIQUE NOT NULL, body BLOB NOT NULL)")
            payload = packed({"schema": 1, "project": project, "parent": None,
                              "design_revision": design_revision, "records": {}})
            conn.execute("INSERT INTO revisions(rev,body) VALUES (?,?)", (digest(payload), payload))
        return j

    def _connect(self, *, read_only=False):
        self._safe()
        require(self.file.is_file(), "no journal at enrolled location")
        return sqlite3.connect(self.file.as_uri() + ("?mode=ro" if read_only else "?mode=rw"), uri=True, timeout=5)

    def _read(self, conn, revision=None):
        if revision is None:
            row = conn.execute("SELECT rev,body FROM revisions ORDER BY n DESC LIMIT 1").fetchone()
        else:
            row = conn.execute("SELECT rev,body FROM revisions WHERE rev=?", (token(revision,SHA),)).fetchone()
        require(row is not None, "unknown revision")
        sha, payload = row
        require(type(payload) is bytes and len(payload) <= MAX_PAYLOAD and digest(payload) == sha,
                "invalid snapshot digest or size")
        view = json.loads(payload)
        require(view["schema"] == 1 and view["project"] == self.project, "journal identity mismatch")
        return Snapshot(sha, payload)

    def read(self, revision=None):
        with closing(self._connect(read_only=True)) as conn:
            return self._read(conn, revision)

    def commit(self, expected, design_revision, proposals):
        """Atomic CAS for intent metadata only. Even rebinding design requires CAS."""
        token(expected,SHA); token(design_revision,SHA)
        require(type(proposals) is list and len(proposals) <= 16, "batch too large")
        edits = dict(prepare(p) for p in proposals)
        require(len(edits) == len(proposals), "duplicate ID in batch")
        # Copy the bounded typed JSON, rather than retaining caller's mutable lists.
        edits = json.loads(packed(edits))
        with closing(self._connect()) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            old = self._read(conn)
            if old.revision != expected:
                raise Stale("journal head changed")
            oldview = old.view()
            require(edits or oldview["design_revision"] != design_revision, "empty transaction")
            records = oldview["records"]
            require(len(records.keys() | edits.keys()) <= MAX_RECORDS, "record limit")
            require(conn.execute("SELECT COUNT(*) FROM revisions").fetchone()[0] < MAX_SNAPSHOTS,
                    "snapshot limit")
            done, visiting = set(), set()
            def bind(k):
                require(k not in visiting, "dependency cycle")
                if k in done:
                    return
                require(k in edits or k in records, "unknown dependency")
                visiting.add(k)
                entry = edits.get(k, records.get(k))
                if k in edits and k in records:
                    require(entry["kind"] == records[k]["kind"], "record kind is immutable")
                for ref in entry["refs"]:
                    bind(ref)
                if k in edits:
                    if entry["kind"] == "calculation":
                        require(any(records[ref]["kind"] in ("evidence","assumption") for ref in entry["refs"]),
                                "calculation must cite an evidence or assumption record")
                    records[k] = {**entry, "at_design": design_revision,
                                  "basis": {ref: digest(packed(records[ref])) for ref in entry["refs"]}}
                visiting.remove(k); done.add(k)
            for k in sorted(edits):
                bind(k)
            body = packed({"schema":1, "project":self.project, "design_revision":design_revision,
                           "parent":expected, "records":records})
            require(len(body) <= MAX_PAYLOAD, "snapshot too large")
            rev = digest(body)
            snap = Snapshot(rev, body)
            require(not (set(edits) & set(snap.review_needed())), "cannot reattest stale dependencies")
            conn.execute("INSERT INTO revisions(rev,body) VALUES(?,?)", (rev,body))
            return snap
