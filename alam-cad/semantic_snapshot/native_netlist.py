# SPDX-License-Identifier: GPL-3.0-or-later
"""Read only the item memberships returned by KiCad's native schematic netlist API."""

from __future__ import annotations

from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from enum import Enum
import re
from typing import Callable, Protocol
from uuid import uuid4

from google.protobuf.descriptor_pool import DescriptorPool
from google.protobuf.message import DecodeError, Message
from google.protobuf.message_factory import GetMessageClass


MAX_REPLY_BYTES = 512 * 1024
MAX_NETS = 1024
MAX_SHEET_GROUPS = 2048
MAX_ITEM_REFS = 8192
MAX_PATH_DEPTH = 64
RPC_TIMEOUT_SECONDS = 10

_ID = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}\Z")
_SHA = re.compile(r"[0-9a-f]{64}\Z")
_UUID = re.compile(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}\Z")


class SnapshotError(Exception):
    """Path- and token-free machine error. No partial response accompanies failure."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


class Source(str, Enum):
    ISOLATED_SAVED = "isolated_saved"


@dataclass(frozen=True, slots=True)
class WireTypes:
    """Loaded from the trusted build's KiCad descriptor pool, never request data."""
    request: type[Message]
    query: type[Message]
    response: type[Message]
    netlist: type[Message]

    @classmethod
    def from_pool(cls, pool: DescriptorPool) -> WireTypes:
        return cls(*(GetMessageClass(pool.FindMessageTypeByName(name)) for name in (
            "kiapi.common.ApiRequest", "kiapi.schematic.commands.GetSchematicNetlist",
            "kiapi.common.ApiResponse", "kiapi.schematic.commands.SchematicNetlistResponse",
        )))


@dataclass(frozen=True, slots=True, order=True)
class SheetMembers:
    """One native sheet/subgraph entry; repeated entries for one path are valid."""
    sheet_kiids: tuple[str, ...]
    human_path: str
    item_kiids: tuple[str, ...]


@dataclass(frozen=True, slots=True, order=True)
class NetMembers:
    name: str
    sheets: tuple[SheetMembers, ...]


@dataclass(frozen=True, slots=True)
class NetSnapshot:
    schema_version: int
    project_id: str
    native_project_name: str
    document_type: str
    snapshot_sha256: str
    source: Source
    nets: tuple[NetMembers, ...]


class Exchange(Protocol):
    def __call__(self, request: bytes, *, max_reply_bytes: int, timeout_seconds: int) -> bytes:
        """One call to the leased local instance; enforce both limits at transport ingress."""
        ...


@dataclass(frozen=True, slots=True)
class SavedLease:
    """Trusted host metadata, not a request DTO. See README for the host invariant."""
    project_id: str
    snapshot_sha256: str
    source: Source
    native_project_name: str
    native_project_path: str = field(repr=False)
    instance_token: str = field(repr=False)
    exchange: Exchange = field(repr=False)


OpenSaved = Callable[[str], AbstractContextManager[SavedLease]]


def _text(value: object, limit: int, *, nonempty: bool = False) -> bool:
    if not isinstance(value, str) or (nonempty and not value) or len(value) > limit:
        return False
    try:
        return len(value.encode("utf-8")) <= limit
    except UnicodeEncodeError:
        return False


def _kiid(value: str) -> str:
    if _UUID.fullmatch(value) is None:
        raise SnapshotError("invalid_kiid")
    return value.lower()


def _project(reply: Message) -> tuple[NetMembers, ...]:
    if len(reply.nets) > MAX_NETS:
        raise SnapshotError("snapshot_limit")
    result = []
    groups = items = 0
    for net in reply.nets:
        groups += len(net.sheets)
        if groups > MAX_SHEET_GROUPS or not _text(net.name, 1024):
            raise SnapshotError("snapshot_limit")
        if not net.sheets:
            raise SnapshotError("invalid_netlist")
        sheets = []
        for group in net.sheets:
            if not group.HasField("path") or not group.path.path:
                raise SnapshotError("invalid_sheet_path")
            items += len(group.items)
            if (len(group.path.path) > MAX_PATH_DEPTH or items > MAX_ITEM_REFS
                    or not _text(group.path.path_human_readable, 2048)):
                raise SnapshotError("snapshot_limit")
            sheets.append(SheetMembers(
                tuple(_kiid(k.value) for k in group.path.path),
                group.path.path_human_readable,
                tuple(sorted(_kiid(k.value) for k in group.items)),
            ))
        result.append(NetMembers(net.name, tuple(sorted(sheets))))
    # Stabilize representation, not engineering semantics. Never merge entries by name or UUID.
    return tuple(sorted(result))


def _exchange(wire: WireTypes, lease: SavedLease) -> tuple[NetMembers, ...]:
    query = wire.query()
    query.document.type = 1  # DOCTYPE_SCHEMATIC in base_types.proto
    query.document.project.name = lease.native_project_name
    query.document.project.path = lease.native_project_path
    # Do not restrict types or supply a sheet selector: request all native net memberships.
    request = wire.request()
    request.header.kicad_token = lease.instance_token
    request.header.client_name = "alam-cad.net-snapshot-" + uuid4().hex
    request.message.Pack(query)
    packet = lease.exchange(request.SerializeToString(), max_reply_bytes=MAX_REPLY_BYTES,
                            timeout_seconds=RPC_TIMEOUT_SECONDS)
    if type(packet) is not bytes:
        raise SnapshotError("invalid_response")
    if len(packet) > MAX_REPLY_BYTES:
        raise SnapshotError("snapshot_limit")
    try:
        envelope = wire.response.FromString(packet)
        if envelope.header.kicad_token != lease.instance_token:
            raise SnapshotError("instance_mismatch")
        status = envelope.status.status
        if status != 1:  # AS_OK; the default (AS_UNKNOWN) is an error.
            code = {2: "timeout", 3: "bad_request", 4: "not_ready", 5: "unsupported",
                    6: "instance_mismatch", 7: "busy", 8: "unsupported"}.get(status, "native_failure")
            raise SnapshotError(code)
        reply = wire.netlist()
        if not envelope.message.Unpack(reply):
            raise SnapshotError("unexpected_reply_type")
        if reply.document != query.document:
            raise SnapshotError("document_mismatch")
        return _project(reply)
    except DecodeError:
        raise SnapshotError("invalid_response") from None


def inspect_saved(project_id: str, expected_sha256: str, *, open_saved: OpenSaved,
                  wire: WireTypes) -> NetSnapshot:
    """Inspect one operator-allowlisted project. The lease must pin an immutable native model.

    The native API echoes a document but no design revision. Never supply a mutable GUI
    session or bind disk hashes to an unrelated editor. The instance token is not a revision.
    """
    if not isinstance(project_id, str) or not _ID.fullmatch(project_id):
        raise SnapshotError("unknown_project")
    if not isinstance(expected_sha256, str) or not _SHA.fullmatch(expected_sha256):
        raise SnapshotError("invalid_revision")
    try:
        with open_saved(project_id) as lease:
            if not isinstance(lease, SavedLease) or lease.source is not Source.ISOLATED_SAVED:
                raise SnapshotError("unbound_snapshot")
            if lease.project_id != project_id:
                raise SnapshotError("unknown_project")
            if lease.snapshot_sha256 != expected_sha256:
                raise SnapshotError("stale_revision")
            if not (_text(lease.native_project_name, 256, nonempty=True)
                    and _text(lease.native_project_path, 2048, nonempty=True)
                    and _text(lease.instance_token, 256, nonempty=True)):
                raise SnapshotError("unbound_snapshot")
            nets = _exchange(wire, lease)
            return NetSnapshot(1, project_id, lease.native_project_name, "schematic",
                               expected_sha256, lease.source, nets)
    except TimeoutError:
        raise SnapshotError("timeout") from None
    except (ConnectionError, OSError):
        raise SnapshotError("native_unavailable") from None
    # A host context manager must not suppress a failed read.
    raise SnapshotError("unbound_snapshot")

