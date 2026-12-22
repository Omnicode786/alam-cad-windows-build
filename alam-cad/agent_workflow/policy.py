# SPDX-License-Identifier: GPL-3.0-or-later
"""Private orchestration policy. The model is not a receipt authority.

No native or MCP implementation is registered here. TrustedHost must own native peer
validation, atomic compare-and-apply, readback, bound snapshots and diagnostic parsing.
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import asdict, dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import uuid
from typing import Protocol


CHECKS = ("erc", "drc", "parity")
MOVE = "move_silk_text"
LIMIT = 1_000_000_000  # nm
STEP = 5_000_000
TOP = (1 << 63) - 1


class Stop(Exception):
    """Typed, path-free stop code; never put transport logs into the public journal."""


class Stale(Stop):
    """Caller lost the journal compare-and-swap race."""


def need(condition, code):
    if not condition:
        raise Stop(code)


def ident(value):
    return type(value) is str and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,95}", value) is not None


def sha(value):
    return type(value) is str and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def integer(value, lo, hi):
    return type(value) is int and lo <= value <= hi


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def fingerprint(value):
    return hashlib.sha256(encode(value).encode("utf8")).hexdigest()


@dataclass(frozen=True)
class Live:
    project: str
    document: str
    epoch: str
    revision: int
    saved_sha: str  # full saved input manifest, *not* a live revision
    catalog_sha: str
    dirty: bool

    def validated(self):
        need(all(ident(x) for x in (self.project, self.document, self.epoch))
             and integer(self.revision, 1, TOP) and sha(self.saved_sha)
             and sha(self.catalog_sha) and type(self.dirty) is bool, "bad_native_identity")
        return self

    def identity(self):
        return self.project, self.document, self.epoch, self.revision, self.catalog_sha


@dataclass(frozen=True)
class Pose:
    x_nm: int
    y_nm: int

    def validated(self):
        need(all(integer(x, -LIMIT, LIMIT) for x in (self.x_nm, self.y_nm)), "coordinate_outside_policy")
        return self


@dataclass(frozen=True)
class Readback:
    live: Live
    item: str
    pose: Pose


@dataclass(frozen=True)
class Intent:
    operation: str   # journal generated; never reuse
    plan_sha: str
    base: Live
    item: str
    before: Pose
    after: Pose
    kind: str = MOVE


@dataclass(frozen=True)
class Approval:
    ticket: str
    operation: str
    plan_sha: str


@dataclass(frozen=True)
class Receipt:
    ticket: str
    operation: str
    plan_sha: str
    item: str
    base: Live
    post: Live
    outcome: str  # committed | denied | rolled_back


@dataclass(frozen=True)
class Checkpoint:
    live: Live
    manifest_sha: str  # digest of all inputs including schematic, board and rule/library inputs
    mode: str  # saved | authorized_isolated


@dataclass(frozen=True)
class CheckReport:
    kind: str
    live: Live
    manifest_sha: str
    engine_sha: str
    report_sha: str
    outcome: str  # clean | findings | unavailable (skipped/incomplete != clean)


class TrustedHost(Protocol):
    """Trusted embedding only; these functions MUST NOT accept caller-supplied success evidence."""
    def inspect(self, project: str, document: str) -> Live: ...
    def read_item(self, project: str, document: str, item: str) -> Readback: ...
    def allows(self, live: Live, kind: str) -> bool: ...
    def approval(self, intent: Intent) -> Approval | None: ...
    def dispatch_once(self, intent: Intent, approval: Approval) -> None: ...
    def receipt(self, intent: Intent) -> Receipt | None: ...
    def checkpoint(self, live: Live) -> Checkpoint | None: ...
    def check(self, kind: str, checkpoint: Checkpoint) -> CheckReport: ...


def default_directory():
    if os.name == "nt":
        base = os.getenv("LOCALAPPDATA")
        need(base and Path(base).is_absolute(), "private_local_state_unavailable")
        return Path(base) / "ALAM-CAD" / "workflow"
    return Path.home() / ".local" / "state" / "alam-cad" / "workflow"


def child_is_private(root):
    need(root.is_absolute() and root.resolve() == root and
         not str(root).startswith(("//", "\\\\")), "local_private_directory_required")
    if os.name != "nt":
        st = root.stat()
        need(st.st_uid == os.getuid() and st.st_mode & 0o077 == 0, "private_directory_permissions_required")


def native_live(host, project, document):
    state = host.inspect(project, document)
    need(isinstance(state, Live) and state.validated().project == project
         and state.document == document, "wrong_native_document")
    return state


def native_item(host, base, item):
    rb = host.read_item(base.project, base.document, item)
    need(isinstance(rb, Readback) and isinstance(rb.live, Live) and rb.live.validated() == base
         and rb.item == item and isinstance(rb.pose, Pose), "native_readback_mismatch")
    return rb.pose.validated()


def unpack_intent(plan):
    payload = {k: v for k, v in plan.items() if k != "plan_sha"}
    need(fingerprint(payload) == plan["plan_sha"] and payload["kind"] == MOVE,
         "journal_plan_integrity")
    return Intent(plan["operation"], plan["plan_sha"], Live(**plan["base"]).validated(),
                  plan["item"], Pose(**plan["before"]).validated(), Pose(**plan["after"]).validated())


class Workflow:
    """Open a host-owned, local journal. No RPC, network, design-file or editor writes here."""
    def __init__(self, host: TrustedHost, private_directory: Path | None = None):
        self.host = host
        root = Path(private_directory) if private_directory is not None else default_directory()
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        child_is_private(root)
        self.db = root / "session-workflows.sqlite3"
        for suffix in ("", "-wal", "-shm", "-journal"):
            p = Path(str(self.db) + suffix)
            need(not p.is_symlink() and (not p.exists() or p.is_file()), "ordinary_database_required")
        with self._sql() as c:
            v = c.execute("PRAGMA user_version").fetchone()[0]
            need(v in (0, 1), "unknown_journal_version")
            if v == 0:
                c.execute("""CREATE TABLE goals(id TEXT PRIMARY KEY, project TEXT NOT NULL,
                    document TEXT NOT NULL, generation INTEGER NOT NULL, state TEXT NOT NULL, data TEXT NOT NULL)""")
                # Never release an unresolved document by starting a second goal.
                c.execute("CREATE UNIQUE INDEX owner ON goals(project,document) WHERE state != 'closed'")
                c.execute("""CREATE TABLE events(goal TEXT NOT NULL, generation INTEGER NOT NULL,
                    label TEXT NOT NULL, data TEXT NOT NULL, PRIMARY KEY(goal,generation))""")
                c.execute("CREATE TABLE approvals(ticket TEXT PRIMARY KEY, op TEXT UNIQUE NOT NULL)")
                c.execute("CREATE TABLE receipts(ticket TEXT PRIMARY KEY, op TEXT UNIQUE NOT NULL)")
                c.execute("PRAGMA user_version=1")

    @contextmanager
    def _sql(self):
        c = sqlite3.connect(self.db, timeout=10, isolation_level=None)
        try:
            # FULL + rollback journal: atomic commits, no WAL checkpoint/pooling assumptions.
            c.execute("PRAGMA synchronous=FULL")
            c.execute("BEGIN IMMEDIATE")
            yield c
            c.execute("COMMIT")
        except BaseException:
            if c.in_transaction:
                c.execute("ROLLBACK")
            raise
        finally:
            c.close()

    def start(self, project, document, goal_sha):
        need(ident(project) and ident(document) and sha(goal_sha), "invalid_goal_binding")
        live = native_live(self.host, project, document)
        key = uuid.uuid4().hex
        data = dict(goal_sha=goal_sha, live=asdict(live))
        with self._sql() as c:
            try:
                c.execute("INSERT INTO goals VALUES(?,?,?,0,'inspect',?)", (key, project, document, encode(data)))
            except sqlite3.IntegrityError:
                raise Stop("document_has_open_goal") from None
            c.execute("INSERT INTO events VALUES(?,0,'bound',?)", (key, encode(data)))
        return key

    def resume(self, project, document):
        """Read-only discovery across sessions, including when the editor is disconnected."""
        need(ident(project) and ident(document), "invalid_goal_binding")
        with self._sql() as c:
            row = c.execute("SELECT id FROM goals WHERE project=? AND document=? AND state!='closed'",
                            (project,document)).fetchone()
        return row[0] if row else None

    def status(self, goal):
        need(ident(goal), "bad_goal")
        with self._sql() as c:
            row = c.execute("SELECT generation,state,data FROM goals WHERE id=?", (goal,)).fetchone()
        need(row is not None, "unknown_goal")
        return row[0], row[1], json.loads(row[2])

    def history(self, goal):
        self.status(goal)
        with self._sql() as c:
            return [(n, label, json.loads(data)) for n, label, data in
                    c.execute("SELECT generation,label,data FROM events WHERE goal=? ORDER BY generation", (goal,))]

    def _at(self, goal, version, states):
        gen, state, data = self.status(goal)
        if not integer(version, 0, TOP) or gen != version:
            raise Stale("stale_journal_generation")
        need(state in states, "action_not_permitted_in_state")
        return data

    def _next(self, goal, version, old_states, state, data, label, evidence=None, ticket=None):
        with self._sql() as c:
            old = c.execute("SELECT generation,state FROM goals WHERE id=?", (goal,)).fetchone()
            if not old or old[0] != version:
                raise Stale("stale_journal_generation")
            need(old[1] in old_states, "action_not_permitted_in_state")
            if ticket:
                table, ref, op = ticket
                need(table in ("approvals","receipts") and ident(ref) and ident(op), "bad_ticket")
                try:
                    c.execute(f"INSERT INTO {table} VALUES(?,?)", (ref,op))
                except sqlite3.IntegrityError:
                    raise Stop("ticket_already_consumed") from None
            count = c.execute("UPDATE goals SET generation=generation+1,state=?,data=? WHERE id=? AND generation=?",
                              (state,encode(data),goal,version)).rowcount
            need(count == 1, "journal_compare_and_swap_failed")
            c.execute("INSERT INTO events VALUES(?,?,?,?)", (goal,version+1,label,encode(evidence or {})))
        return version + 1

    def _live(self, data):
        base = Live(**data["live"]).validated()
        return native_live(self.host, base.project, base.document)

    def propose_move(self, goal, version, item, dx_nm, dy_nm):
        allowed = ("inspect", "readback", "findings", "checked", "retryable")
        data = self._at(goal, version, allowed)
        need(not data.get("needs_checks", False), "verify_last_revision_before_another_edit")
        need(type(item) is str and re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}",item)
             and integer(dx_nm,-STEP,STEP) and integer(dy_nm,-STEP,STEP)
             and (dx_nm != 0 or dy_nm != 0), "unsupported_operation_parameters")
        live = self._live(data)
        need(asdict(live) == data["live"], "stale_native_base")
        need(self.host.allows(live, MOVE) is True, "operation_not_advertised")
        before = native_item(self.host, live, item)
        after = Pose(before.x_nm + dx_nm, before.y_nm + dy_nm).validated()
        plan = dict(operation=uuid.uuid4().hex, base=asdict(live), kind=MOVE, item=item,
                    before=asdict(before), after=asdict(after))
        plan["plan_sha"] = fingerprint(plan)
        data["plan"] = plan
        data.pop("checks", None)
        return self._next(goal,version,allowed,"planned",data,"planned",plan)

    def apply(self, goal, version):
        data = self._at(goal, version, ("planned",))
        i = unpack_intent(data["plan"])
        need(self._live(data) == i.base and self.host.allows(i.base,MOVE) is True,
             "stale_native_base")
        a = self.host.approval(i)
        need(isinstance(a, Approval) and ident(a.ticket) and a.operation == i.operation
             and a.plan_sha == i.plan_sha, "bound_approval_required")
        need(self._live(data) == i.base and native_item(self.host,i.base,i.item) == i.before,
             "stale_native_preview")
        # The native adapter MUST also validate epoch+revision, item prestate, exact ticket and
        # plan atomically on its GUI thread. Python inspection alone does not prevent a GUI race.
        v = self._next(goal,version,("planned",),"in_flight",data,"intent_durable",
                       dict(operation=i.operation, plan_sha=i.plan_sha, approval=a.ticket),
                       ("approvals",a.ticket,i.operation))
        try:
            self.host.dispatch_once(i,a)
        except Exception:
            # Transport return is not evidence of either success or denial.
            pass
        # Do not replay, even if dispatch failed before handing bytes to the transport.
        return self.reconcile(goal,v)

    def reconcile(self, goal, version):
        allowed = ("in_flight", "reconcile")
        data = self._at(goal,version,allowed)
        i = unpack_intent(data["plan"])
        try:
            r = self.host.receipt(i)
            need(isinstance(r, Receipt) and ident(r.ticket) and r.operation == i.operation
                 and r.plan_sha == i.plan_sha and r.item == i.item and r.base == i.base,
                 "missing_or_mismatched_receipt")
            need(r.outcome in ("committed","denied","rolled_back") and isinstance(r.post,Live),
                 "unknown_native_disposition")
            now = self._live(data)
            need(r.post.validated() == now and
                 (now.project,now.document,now.epoch,now.catalog_sha) ==
                 (i.base.project,i.base.document,i.base.epoch,i.base.catalog_sha), "wrong_post_state")
            if r.outcome == "committed":
                need(now.revision > i.base.revision and native_item(self.host,now,i.item) == i.after,
                     "commit_not_observed")
            else:
                need(now.revision >= i.base.revision and native_item(self.host,now,i.item) == i.before,
                     "restore_not_observed")
                need(now.saved_sha == i.base.saved_sha and now.dirty == i.base.dirty,
                     "restored_checkpoint_changed")
                if r.outcome == "denied":
                    need(now == i.base, "denial_state_changed")
        except Exception:
            # Native response may become available later; never clear the saved operation here.
            if self.status(goal)[:2] == (version, "reconcile"):
                return version
            return self._next(goal,version,allowed,"reconcile",data,"native_reconciliation_required",
                              {"operation":i.operation})
        data["live"] = asdict(now)
        if r.outcome == "committed":
            data["needs_checks"] = True
        data.pop("plan")
        return self._next(goal,version,allowed,"readback" if r.outcome=="committed" else "retryable",
                          data,"native_"+r.outcome,asdict(r),("receipts",r.ticket,i.operation))

    def rebind(self, goal, version):
        """Trusted host explicitly accepts a newly inspected base, dropping all old approvals/results.
        Cannot abandon an unresolved dispatch; if reopening in a new epoch the saved manifest must
        still match and the last and new editor observations must both be clean.
        """
        allowed = ("inspect","planned","readback","findings","checked","retryable","blocked")
        data = self._at(goal,version,allowed)
        base = Live(**data["live"])
        now = self._live(data)
        if base.epoch != now.epoch:
            need(not base.dirty and not now.dirty and now.saved_sha == base.saved_sha,
                 "reopen_requires_checkpoint_recovery")
        else:
            need(now.revision >= base.revision, "regressed_native_revision")
        data = dict(goal_sha=data["goal_sha"], live=asdict(now),
                    needs_checks=(data.get("needs_checks",False) or base != now))
        return self._next(goal,version,allowed,"inspect",data,"operator_rebound",asdict(now))

    def verify_saved(self, goal, version):
        allowed = ("inspect","readback","retryable","blocked","findings","checked","verifying")
        data = self._at(goal,version,allowed)
        data.pop("checks",None)
        # Invalidate any former pass before rechecking. Restart can explicitly rerun this
        # read-only phase; neither this entry point nor its exception handling dispatch edits.
        v = self._next(goal,version,allowed,"verifying",data,"verification_started")
        try:
            state, now, evidence = self._collect_checks(data)
        except Exception:
            self._next(goal,v,("verifying",),"blocked",data,"verification_failed")
            raise Stop("verification_blocked") from None
        data.update(live=asdict(now), checks=evidence, needs_checks=(state == "blocked"))
        return self._next(goal,v,("verifying",),state,data,"verified_reports",evidence)

    def _collect_checks(self, data):
        old = Live(**data["live"])
        now = self._live(data)
        need(now.identity() == old.identity(), "stale_native_base")
        # A trusted explicit save of this very revision can update persisted bytes between
        # readback and Verify. An external disk change of a clean baseline cannot silently rebind.
        need(now.saved_sha == old.saved_sha or (old.dirty and not now.dirty),
             "saved_inputs_changed_rebind_required")
        cp = self.host.checkpoint(now)
        need(isinstance(cp,Checkpoint) and cp.live == now and sha(cp.manifest_sha)
             and ((cp.mode == "saved" and not now.dirty and cp.manifest_sha == now.saved_sha)
                  or cp.mode == "authorized_isolated"), "exact_checkpoint_required")
        reports = []
        for kind in CHECKS:
            r = self.host.check(kind,cp)
            need(isinstance(r,CheckReport) and r.kind == kind and r.live == now
                 and r.manifest_sha == cp.manifest_sha and sha(r.report_sha) and sha(r.engine_sha)
                 and r.outcome in ("clean","findings","unavailable"), "wrong_check_evidence")
            reports.append(asdict(r))
        need(self._live(data) == now and self.host.checkpoint(now) == cp, "checkpoint_changed_during_checks")
        outcomes = {r["outcome"] for r in reports}
        state = "blocked" if "unavailable" in outcomes else "findings" if "findings" in outcomes else "checked"
        evidence = dict(checkpoint=asdict(cp), reports=reports)
        return state, now, evidence

    def close(self, goal, version):
        """Release the per-document lease only after checked state and fresh checkpoint readback.
        A closed goal means this narrow diagnostic gate passed, not manufacturing approval.
        """
        data = self._at(goal,version,("checked",))
        now = self._live(data)
        cp = self.host.checkpoint(now)
        need(asdict(now) == data["live"] and isinstance(cp,Checkpoint)
             and asdict(cp) == data["checks"]["checkpoint"], "checkpoint_changed_before_close")
        return self._next(goal,version,("checked",),"closed",data,"diagnostic_gate_closed")
