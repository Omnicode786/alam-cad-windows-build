"""Local, read-only KiCad diagnostics adapter. No network or MCP transport."""

from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import stat
import subprocess
import tempfile
import time
from contextlib import contextmanager
from uuid import UUID
from dataclasses import dataclass
from enum import Enum
from types import MappingProxyType
from typing import Mapping


_ID = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}\Z")
_SCHEMA = "https://schemas.kicad.org/"
_PARITY_COUNT = re.compile(r"(?m)^Found ([0-9]{1,9}) schematic parity issues[ \t\r]*$")
_ALLOWED_EXTENSIONS = frozenset({
    ".kicad_pro", ".kicad_pcb", ".kicad_sch", ".kicad_dru", ".kicad_wks",
    ".kicad_sym", ".kicad_mod",
})
_MAX_FILES = 128
_MAX_FILE_BYTES = 16 * 1024 * 1024
_MAX_SNAPSHOT_BYTES = 64 * 1024 * 1024
_MAX_REPORT_BYTES = 2 * 1024 * 1024
_MAX_LOG_BYTES = 128 * 1024
_MAX_FINDINGS = 100
_MAX_ITEMS_PER_FINDING = 8
_MAX_IGNORED_RULES = 128
_REPARSE = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)


class Check(str, Enum):
    ERC = "erc"
    DRC = "drc"
    PARITY = "parity"


class Outcome(str, Enum):
    CLEAN = "clean"
    VIOLATIONS = "violations"
    PARITY_UNVERIFIED = "parity_unverified"


class DiagnosticError(Exception):
    """Machine-readable failure without raw file paths or subprocess output."""

    def __init__(self, code: str, message: str, *, native_exit: int | None = None):
        super().__init__(message)
        self.code = code
        self.native_exit = native_exit


@dataclass(frozen=True, slots=True)
class Snapshot:
    """Trusted local setup, not request data. Relative member paths use '/'."""

    root: Path
    project_file: str
    files: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ItemEvidence:
    uuid: str
    x: float
    y: float


@dataclass(frozen=True, slots=True)
class Coverage:
    coordinate_units: str
    requested_severities: tuple[str, ...]
    included_severities: tuple[str, ...] | None
    ignored_rule_ids: tuple[str, ...] | None
    ignored_rule_count: int | None
    zones: str | None


@dataclass(frozen=True, slots=True)
class Finding:
    category: str
    rule: str
    severity: str
    description: str
    sheet_uuid_path: str | None
    affected_items: tuple[ItemEvidence, ...]
    affected_item_count: int


@dataclass(frozen=True, slots=True)
class Result:
    project_id: str
    check: Check
    outcome: Outcome
    snapshot_sha256: str
    kicad_version: str
    native_exit: int
    total_findings: int
    parity_verified: bool | None
    coverage: Coverage
    findings: tuple[Finding, ...]


def _member(name: str) -> PurePosixPath:
    if not isinstance(name, str) or not name or len(name) > 240:
        raise DiagnosticError("invalid_setup", "Snapshot member must be a short relative path.")
    parts = name.split("/")
    for part in parts:
        if (
            not part or part in {".", ".."} or part.endswith((".", " "))
            or any(ord(c) < 32 or c in '\\:*?"<>|' for c in part)
            or PureWindowsPath(part).is_reserved()
        ):
            raise DiagnosticError("invalid_setup", "Invalid or ambiguous snapshot member path.")
    member = PurePosixPath(name)
    if member.suffix.lower() not in _ALLOWED_EXTENSIONS:
        raise DiagnosticError("invalid_setup", "Snapshot member type is not supported.")
    return member


def _local_absolute(path: Path) -> bool:
    return path.is_absolute() and not str(path).startswith(("\\\\", "//"))


def _normalize(snapshot: Snapshot) -> Snapshot:
    if not isinstance(snapshot, Snapshot) or not _local_absolute(snapshot.root):
        raise DiagnosticError("invalid_setup", "Snapshot root must be a trusted absolute local path.")
    try:
        source = snapshot.root.resolve(strict=True)
    except OSError:
        raise DiagnosticError("invalid_setup", "Snapshot root is unavailable.") from None
    if not _local_absolute(source) or not source.is_dir():
        raise DiagnosticError("invalid_setup", "Snapshot root is not a local directory.")
    if not isinstance(snapshot.files, tuple) or not 1 <= len(snapshot.files) <= _MAX_FILES:
        raise DiagnosticError("invalid_setup", "Snapshot must have 1 to 128 explicitly listed files.")
    names = tuple(_member(n).as_posix() for n in snapshot.files)
    if len(set(n.casefold() for n in names)) != len(names):
        raise DiagnosticError("invalid_setup", "Snapshot contains duplicate or case-colliding names.")
    project = _member(snapshot.project_file)
    if project.suffix != ".kicad_pro" or project.as_posix() not in names:
        raise DiagnosticError("invalid_setup", "The approved .kicad_pro must be listed.")
    if sum(PurePosixPath(n).suffix.lower() == ".kicad_pro" for n in names) != 1:
        raise DiagnosticError("invalid_setup", "Use exactly one project per snapshot.")
    return Snapshot(source, project.as_posix(), tuple(sorted(names)))


def _copy_snapshot(snapshot: Snapshot, dest: Path) -> str:
    digest = hashlib.sha256()
    remaining = _MAX_SNAPSHOT_BYTES
    for name in snapshot.files:
        member = PurePosixPath(name)
        source = snapshot.root
        try:
            for part in member.parts:
                source /= part
                info = source.lstat()
                if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & _REPARSE:
                    raise DiagnosticError("snapshot_escape", "Snapshot members cannot traverse links.")
            if not stat.S_ISREG(info.st_mode) or not source.resolve(strict=True).is_relative_to(snapshot.root):
                raise DiagnosticError("snapshot_escape", "Snapshot member is not a regular in-root file.")
            budget = min(_MAX_FILE_BYTES, remaining)
            if info.st_size > budget:
                raise DiagnosticError("snapshot_limit", "Snapshot exceeds the copy size limit.")
            with source.open("rb") as f:
                content = f.read(budget + 1)
            if len(content) > budget:
                raise DiagnosticError("snapshot_limit", "Snapshot exceeds the copy size limit.")
            remaining -= len(content)
            target = dest.joinpath(*member.parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as f:
                f.write(content)
        except OSError:
            raise DiagnosticError("snapshot_unavailable", "An approved snapshot member is unavailable.") from None
        name_bytes = name.encode("utf-8")
        digest.update(len(name_bytes).to_bytes(4, "big"))
        digest.update(name_bytes)
        digest.update(len(content).to_bytes(8, "big"))
        digest.update(content)
    return digest.hexdigest()


def _child_env(scratch: Path, binary: Path) -> dict[str, str]:
    # Project library tables are not copied; the default user's configuration is not used.
    env = {
        key: os.environ[key] for key in ("SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "PROGRAMFILES")
        if key in os.environ
    }
    for key, section in (
        ("HOME", "home"), ("USERPROFILE", "home"), ("KICAD_CONFIG_HOME", "config"),
        ("KICAD_DOCUMENTS_HOME", "docs"), ("KICAD_CACHE_HOME", "cache"),
        ("LOCALAPPDATA", "appdata"), ("APPDATA", "appdata"),
        ("TEMP", "temp"), ("TMP", "temp"), ("TMPDIR", "temp"),
    ):
        path = scratch / section
        path.mkdir(exist_ok=True)
        env[key] = str(path)
    env.update({"PATH": str(binary.parent) + os.pathsep + os.defpath, "LC_ALL": "C",
                "LANG": "C", "LANGUAGE": "en"})
    return env


def _invoke(args: list[str], *, binary: Path, scratch: Path, report: Path,
            seconds: float, max_report_bytes: int = _MAX_REPORT_BYTES) -> tuple[int, str]:
    log_path = scratch / "native.log"
    limit = time.monotonic() + seconds
    child_env = _child_env(scratch, binary)
    try:
        with log_path.open("w+b") as log, subprocess.Popen(
            args, executable=str(binary), cwd=scratch, env=child_env, shell=False,
            stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        ) as process:
            try:
                while True:
                    if log_path.stat().st_size > _MAX_LOG_BYTES or (
                          report.exists() and report.stat().st_size > max_report_bytes
                    ):
                        raise DiagnosticError("output_limit", "KiCad exceeded the output limit.")
                    remaining = limit - time.monotonic()
                    if remaining <= 0:
                        raise DiagnosticError("timeout", "KiCad exceeded the diagnostic time limit.")
                    try:
                        returncode = process.wait(timeout=min(0.05, remaining))
                        break
                    except subprocess.TimeoutExpired:
                        pass
                log.seek(0)
                raw_log = log.read(_MAX_LOG_BYTES + 1)
                if len(raw_log) > _MAX_LOG_BYTES:
                    raise DiagnosticError("output_limit", "KiCad exceeded the output limit.")
                return returncode, raw_log.decode("utf-8", errors="replace")
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait()
    except OSError:
        raise DiagnosticError("native_unavailable", "The configured KiCad executable could not run.") from None


def _objects(value: object) -> list[dict]:
    if not isinstance(value, list) or not all(isinstance(item, dict) for item in value):
        raise DiagnosticError("invalid_report", "KiCad report does not match the expected shape.")
    return value


def _text(value: object, limit: int) -> str:
    if not isinstance(value, str):
        raise DiagnosticError("invalid_report", "KiCad report does not match the expected shape.")
    return "".join(c if c.isprintable() else " " for c in value[:limit])


def _evidence(value: dict) -> ItemEvidence:
    pos = value.get("pos")
    try:
        uuid_text = str(UUID(_text(value.get("uuid"), 36)))
        if not isinstance(pos, dict) or any(type(pos.get(axis)) not in {int, float} for axis in ("x", "y")):
            raise ValueError
        x, y = float(pos["x"]), float(pos["y"])
        if not math.isfinite(x) or not math.isfinite(y):
            raise ValueError
    except (ValueError, OverflowError):
        raise DiagnosticError("invalid_report", "KiCad report contains invalid item coordinates or IDs.") from None
    return ItemEvidence(uuid_text, x, y)


def _coverage(data: dict, check: Check) -> Coverage:
    if data.get("coordinate_units") != "mm":
        raise DiagnosticError("invalid_report", "KiCad reported unexpected coordinate units.")
    expected = ("error", "warning")
    included = data.get("included_severities")
    if included is not None:
        if not isinstance(included, list) or sorted(_text(val, 16) for val in included) != list(expected):
            raise DiagnosticError("invalid_report", "KiCad reported unexpected severity coverage.")
    ignored = data.get("ignored_checks")
    ignored_rows = _objects(ignored) if ignored is not None else None
    return Coverage(
        coordinate_units="mm",
        requested_severities=expected,
        included_severities=expected if included is not None else None,
        ignored_rule_ids=tuple(_text(row.get("key"), 100) for row in ignored_rows[:_MAX_IGNORED_RULES])
        if ignored_rows is not None else None,
        ignored_rule_count=len(ignored_rows) if ignored_rows is not None else None,
        zones="saved_unmodified" if check is not Check.ERC else None,
    )


def _decode_report(report: Path, check: Check, native_exit: int,
                   log: str, *, complete: bool = False) -> tuple[str, int, bool | None, Coverage, tuple[Finding, ...]]:
    try:
        info = report.lstat()
        if not stat.S_ISREG(info.st_mode) or getattr(info, "st_file_attributes", 0) & _REPARSE:
            raise DiagnosticError("invalid_report", "KiCad report is not a regular file.")
        with report.open("rb") as f:
            content = f.read(_MAX_REPORT_BYTES + 1)
        if len(content) > _MAX_REPORT_BYTES:
            raise DiagnosticError("output_limit", "KiCad exceeded the report size limit.")
        data = json.loads(content)
    except (OSError, ValueError, RecursionError):
        raise DiagnosticError("invalid_report", "KiCad did not produce a valid JSON report.") from None
    expected_schema = _SCHEMA + ("erc.v1.json" if check is Check.ERC else "drc.v1.json")
    if not isinstance(data, dict) or data.get("$schema") != expected_schema:
        raise DiagnosticError("invalid_report", "KiCad report uses an unsupported schema.")
    version = _text(data.get("kicad_version"), 64)
    if not version:
        raise DiagnosticError("invalid_report", "KiCad report did not identify its version.")

    findings: list[Finding] = []
    total = 0

    def append(rows: list[dict], category: str, sheet: str | None = None) -> None:
        nonlocal total
        total += len(rows)
        if complete and total > 4096:
            raise DiagnosticError("query_limit", "Complete diagnostic query exceeds 4096 findings.")
        for row in rows:
            severity = _text(row.get("severity"), 16)
            if severity not in {"error", "warning"}:
                raise DiagnosticError("invalid_report", "KiCad report contains unexpected severities.")
            if row.get("excluded") is True:
                raise DiagnosticError("invalid_report", "KiCad returned unrequested excluded findings.")
            items = _objects(row.get("items"))
            if complete or len(findings) < _MAX_FINDINGS:
                findings.append(Finding(
                    category, _text(row.get("type"), 100), severity,
                    _text(row.get("description"), 500), sheet,
                    tuple(_evidence(item) for item in items[:_MAX_ITEMS_PER_FINDING]), len(items),
                ))

    parity_verified = None
    if check is Check.ERC:
        for sheet in _objects(data.get("sheets")):
            append(_objects(sheet.get("violations")), "erc", _text(sheet.get("uuid_path"), 240))
    else:
        parity = _objects(data.get("schematic_parity"))
        if check is Check.PARITY:
            # The pinned CLI may still produce ordinary DRC JSON when parity fails to run.
            counts = [int(count) for count in _PARITY_COUNT.findall(log)]
            parity_verified = counts == [len(parity)]
        elif parity:
            raise DiagnosticError("invalid_report", "Ordinary DRC returned unexpected parity issues.")
        append(parity, "schematic_parity")
        append(_objects(data.get("violations")), "drc")
        append(_objects(data.get("unconnected_items")), "unconnected")
    if (native_exit == 5) != (total > 0):
        raise DiagnosticError("inconsistent_report", "KiCad's status and report disagree.")
    return version, total, parity_verified, _coverage(data, check), tuple(findings)


class Diagnostics:
    """Run fixed diagnostics for approved IDs. Cannot take paths or arbitrary flags per call."""

    def __init__(self, binary: Path, snapshots: Mapping[str, Snapshot], *,
                 timeout_seconds: float = 30.0):
        binary = Path(binary)
        if not _local_absolute(binary):
            raise DiagnosticError("invalid_setup", "Specify an absolute local KiCad executable path.")
        try:
            binary = binary.resolve(strict=True)
        except OSError:
            raise DiagnosticError("native_unavailable", "The configured KiCad executable is unavailable.") from None
        if not _local_absolute(binary) or not binary.is_file() or (
            os.name == "nt" and binary.suffix.lower() != ".exe"
        ):
            raise DiagnosticError("invalid_setup", "The KiCad executable must be a local program.")
        if type(timeout_seconds) not in {int, float} or not 0.1 <= timeout_seconds <= 120:
            raise DiagnosticError("invalid_setup", "Diagnostic timeout must be 0.1 to 120 seconds.")
        if not snapshots or len(snapshots) > 64:
            raise DiagnosticError("invalid_setup", "Configure 1 to 64 snapshot IDs.")
        if any(not isinstance(name, str) or not _ID.fullmatch(name) for name in snapshots):
            raise DiagnosticError("invalid_setup", "Invalid snapshot ID.")
        self._binary = binary
        self._snapshots = MappingProxyType({k: _normalize(v) for k, v in snapshots.items()})
        self._timeout_seconds = timeout_seconds

    @contextmanager
    def saved_copy(self, project_id: str, expected_revision: str | None = None):
        """Provide only private copies of the explicitly enrolled members, including on rejection."""
        if not isinstance(project_id, str) or not _ID.fullmatch(project_id) or project_id not in self._snapshots:
            raise DiagnosticError("unknown_project", "Unknown or invalid snapshot ID.")
        with tempfile.TemporaryDirectory(prefix="alam-cad-diag-") as temp:
            scratch = Path(temp)
            design = scratch / "snapshot"
            snapshot = self._snapshots[project_id]
            revision = _copy_snapshot(snapshot, design)
            if expected_revision is not None and expected_revision != revision:
                raise DiagnosticError("revision_mismatch", "The saved design revision has changed; restart the query.")
            yield snapshot, scratch, design, revision

    def run(self, project_id: str, check: Check, *, expected_revision: str | None = None,
            complete: bool = False) -> Result:
        if not isinstance(project_id, str) or not _ID.fullmatch(project_id):
            raise DiagnosticError("unknown_project", "Unknown or invalid snapshot ID.")
        if project_id not in self._snapshots:
            raise DiagnosticError("unknown_project", "Unknown or invalid snapshot ID.")
        if not isinstance(check, Check):
            raise DiagnosticError("invalid_check", "Use ERC, DRC or parity.")
        snapshot = self._snapshots[project_id]
        project = PurePosixPath(snapshot.project_file)
        primary = project.with_suffix(".kicad_sch" if check is Check.ERC else ".kicad_pcb")
        if primary.as_posix() not in snapshot.files or (
            check is Check.PARITY and project.with_suffix(".kicad_sch").as_posix() not in snapshot.files
        ):
            raise DiagnosticError("missing_input", "Snapshot is missing the required co-located design files.")

        with self.saved_copy(project_id, expected_revision) as (_, scratch, design, revision):
            report = scratch / "report.json"
            mode = ["sch", "erc"] if check is Check.ERC else ["pcb", "drc"]
            args = [str(self._binary), *mode, "--format", "json", "--units", "mm",
                    "--severity-error", "--severity-warning", "--exit-code-violations",
                    "--output", str(report)]
            if check is Check.PARITY:
                args.append("--schematic-parity")
            args.append(str(design.joinpath(*primary.parts)))
            code, log = _invoke(args, binary=self._binary, scratch=scratch, report=report,
                                seconds=self._timeout_seconds)
            if code not in {0, 5}:
                raise DiagnosticError("native_failure", "KiCad could not complete the diagnostic.",
                                      native_exit=code)
            version, total, parity, coverage, findings = _decode_report(report, check, code, log, complete=complete)
        outcome = Outcome.VIOLATIONS if total else Outcome.CLEAN
        if check is Check.PARITY and not parity:
            outcome = Outcome.PARITY_UNVERIFIED
        return Result(project_id, check, outcome, revision, version, code, total, parity, coverage, findings)
