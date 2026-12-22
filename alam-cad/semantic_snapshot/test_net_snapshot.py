# SPDX-License-Identifier: GPL-3.0-or-later
"""Wire-contract tests, not KiCad connectivity-engine tests. See README for prerequisites."""

from contextlib import contextmanager
from dataclasses import asdict, replace
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from google.protobuf import descriptor_pb2, descriptor_pool

from native_netlist import (MAX_ITEM_REFS, MAX_NETS, MAX_PATH_DEPTH, MAX_REPLY_BYTES,
                     MAX_SHEET_GROUPS, RPC_TIMEOUT_SECONDS, SavedLease, SnapshotError,
                     Source, WireTypes, inspect_saved)


ROOT = "a0000000-0000-0000-0000-000000000001"
A = "a0000000-0000-0000-0000-000000000002"
B = "a0000000-0000-0000-0000-000000000003"
ITEM = "b0000000-0000-0000-0000-000000000004"
SHA = "d" * 64


def pinned_types():
    protoc = shutil.which("protoc")
    if not protoc:
        raise RuntimeError("This wire-contract suite requires protoc on PATH.")
    repo_protos = Path(__file__).resolve().parents[2] / "api" / "proto"
    wkt = Path(os.environ.get("PROTOBUF_INCLUDE", Path(protoc).resolve().parents[1] / "include"))
    with tempfile.TemporaryDirectory(prefix="alam-net-descriptors-") as scratch:
        output = Path(scratch) / "pinned.pb"
        subprocess.run([protoc, "-I", str(repo_protos), "-I", str(wkt), "--include_imports",
                        "--descriptor_set_out=" + str(output), "common/envelope.proto",
                        "schematic/schematic_commands.proto"], cwd=repo_protos, check=True)
        schema = descriptor_pb2.FileDescriptorSet.FromString(output.read_bytes())
    pool = descriptor_pool.DescriptorPool()
    for desc in schema.file:
        pool.Add(desc)
    return WireTypes.from_pool(pool)


class Contract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.wire = pinned_types()

    def setUp(self):
        self.request_count = 0
        self.calls = []
        self.mutate = None
        self.lease = SavedLease("demo", SHA, Source.ISOLATED_SAVED, "fixture", "/isolated/demo/",
                                "test-instance-123", self.exchange)

    @staticmethod
    def group(net, path, ids, human="/same display name"):
        g = net.sheets.add()
        g.path.path_human_readable = human
        for entry in path:
            g.path.path.add(value=entry)
        for item in ids:
            g.items.add(value=item)

    def exchange(self, packet, *, max_reply_bytes, timeout_seconds):
        self.request_count += 1
        self.assertEqual((max_reply_bytes, timeout_seconds), (MAX_REPLY_BYTES, RPC_TIMEOUT_SECONDS))
        req = self.wire.request.FromString(packet)
        self.assertEqual(req.header.kicad_token, self.lease.instance_token)
        self.assertTrue(req.header.client_name.startswith("alam-cad.net-snapshot-"))
        query = self.wire.query()
        self.assertTrue(req.message.Unpack(query))
        self.assertEqual(query.document.type, 1)
        self.assertIsNone(query.document.WhichOneof("identifier"))
        self.assertEqual(list(query.types), [])
        self.assertEqual(query.document.project.name, "fixture")
        self.assertEqual(query.document.project.path, "/isolated/demo/")
        model = self.wire.netlist()
        model.document.CopyFrom(query.document)
        net = model.nets.add(name="/3V3")
        self.group(net, (ROOT, B), (ITEM,))
        self.group(net, (ROOT, A), (ITEM,))
        # Separate subgraph record for same path (native response permits this).
        self.group(net, (ROOT, A), ())
        result = self.wire.response()
        result.header.kicad_token = self.lease.instance_token
        result.status.status = 1
        result.message.Pack(model)
        return self.mutate(result, model) if self.mutate else result.SerializeToString()

    @contextmanager
    def open(self, project):
        self.calls.append(("enter", project))
        try:
            yield self.lease
        finally:
            self.calls.append(("exit", project))

    def inspect(self, project="demo", rev=SHA):
        return inspect_saved(project, rev, wire=self.wire, open_saved=self.open)

    def assert_code(self, code, invoke=None):
        with self.assertRaises(SnapshotError) as error:
            (invoke or self.inspect)()
        self.assertEqual(error.exception.code, code)
        self.assertNotIn(self.lease.native_project_path, str(error.exception))

    def change_model(self, fn):
        def mutate(envelope, model):
            fn(model)
            envelope.message.Pack(model)
            return envelope.SerializeToString()
        self.mutate = mutate

    def test_unfiltered_read_preserves_instance_groups_and_native_ids(self):
        snap = self.inspect()
        self.assertEqual((snap.project_id, snap.snapshot_sha256, snap.document_type, snap.source),
                         ("demo", SHA, "schematic", Source.ISOLATED_SAVED))
        self.assertEqual(snap.native_project_name, "fixture")
        self.assertEqual([(n.name, len(n.sheets)) for n in snap.nets], [("/3V3", 3)])
        self.assertEqual([(g.sheet_kiids, g.item_kiids) for g in snap.nets[0].sheets],
                         [((ROOT, A), ()), ((ROOT, A), (ITEM,)), ((ROOT, B), (ITEM,))])
        self.assertNotIn(self.lease.native_project_path, str(asdict(snap)))
        self.assertNotIn(self.lease.instance_token, str(asdict(snap)))
        self.assertEqual(self.calls, [("enter", "demo"), ("exit", "demo")])
        self.assertEqual(self.request_count, 1)

    def test_empty_native_result(self):
        self.change_model(lambda m: m.ClearField("nets"))
        self.assertEqual(self.inspect().nets, ())

    def test_equal_name_does_not_merge_distinct_native_records(self):
        self.change_model(lambda m: m.nets.add().CopyFrom(m.nets[0]))
        self.assertEqual(len(self.inspect().nets), 2)

    def test_bad_id_or_revision_never_opens_host(self):
        for project, rev, code in [("..", SHA, "unknown_project"), ("demo", "v1", "invalid_revision")]:
            self.assert_code(code, lambda: self.inspect(project, rev))
        self.assertFalse(self.calls)

    def test_stale_or_unbound_lease_never_dispatches(self):
        orig = self.lease
        for changes, code in [({"snapshot_sha256": "c"*64}, "stale_revision"),
                              ({"project_id": "different"}, "unknown_project"),
                              ({"source": "live"}, "unbound_snapshot"),
                              ({"instance_token": ""}, "unbound_snapshot")]:
            self.lease = replace(orig, **changes)
            self.assert_code(code)
        self.assertEqual(self.request_count, 0)

    def test_invalid_unicode_in_host_binding_is_typed_and_never_dispatched(self):
        original = self.lease
        for field in ("native_project_name", "native_project_path", "instance_token"):
            with self.subTest(field=field):
                self.lease = replace(original, **{field: "invalid\ud800"})
                self.assert_code("unbound_snapshot")
        self.assertEqual(self.request_count, 0)

    def test_host_error_statuses_are_not_empty_nets(self):
        def respond(envelope, model):
            envelope.status.status = self.native_status
            envelope.status.error_message = self.lease.native_project_path + "private.log"
            return envelope.SerializeToString()
        self.mutate = respond
        for self.native_status, code in [(0, "native_failure"), (2, "timeout"), (3, "bad_request"),
                                         (4, "not_ready"), (5, "unsupported"), (6, "instance_mismatch"),
                                         (7, "busy"), (8, "unsupported"), (9, "native_failure")]:
            with self.subTest(code=code):
                self.assert_code(code)

    def test_instance_mismatch(self):
        def respond(e, m):
            e.header.kicad_token = "different"
            return e.SerializeToString()
        self.mutate = respond
        self.assert_code("instance_mismatch")

    def test_reject_other_any_type_even_with_parseable_bytes(self):
        def respond(e, m):
            e.message.Pack(self.wire.query())
            return e.SerializeToString()
        self.mutate = respond
        self.assert_code("unexpected_reply_type")

    def test_mismatched_echo_including_sheet_selector(self):
        for fn in [lambda m: setattr(m.document.project, "name", "other"),
                   lambda m: setattr(m.document.project, "path", "/other/"),
                   lambda m: setattr(m.document, "type", 3),
                   lambda m: m.document.sheet_path.path.add(value=ROOT)]:
            self.change_model(fn)
            self.assert_code("document_mismatch")

    def test_malformed_outer_inner_and_oversized_wire(self):
        def bad_inner(e, m):
            e.message.value = b"\x80"
            return e.SerializeToString()
        for mutate, code in [(lambda e, m: b"\x80", "invalid_response"), (bad_inner, "invalid_response"),
                             (lambda e, m: b"."*(MAX_REPLY_BYTES+1), "snapshot_limit")]:
            self.mutate = mutate
            self.assert_code(code)

    def test_bad_native_id_and_absent_sheet_identity(self):
        for mutate, code in [(lambda g: setattr(g.items[0], "value", "bad"), "invalid_kiid"),
                             (lambda g: setattr(g.path.path[0], "value", "bad"), "invalid_kiid"),
                             (lambda g: g.path.ClearField("path"), "invalid_sheet_path"),
                             (lambda g: g.ClearField("path"), "invalid_sheet_path")]:
            self.change_model(lambda m: mutate(m.nets[0].sheets[0]))
            self.assert_code(code)

    def test_native_order_is_not_identity(self):
        normal = self.inspect()
        def swap(m):
            m.nets[0].sheets.reverse()
        self.change_model(swap)
        self.assertEqual(self.inspect(), normal)

    def test_projection_budgets_fail_whole_read(self):
        def many_nets(m):
            for _ in range(MAX_NETS):
                m.nets.add()
        def many_sheets(m):
            for _ in range(MAX_SHEET_GROUPS):
                m.nets[0].sheets.add()
        def many_items(m):
            for _ in range(MAX_ITEM_REFS):
                m.nets[0].sheets[0].items.add(value=ITEM)
        def deep(m):
            for _ in range(MAX_PATH_DEPTH):
                m.nets[0].sheets[0].path.path.add(value=ROOT)
        for mutate in [many_nets, many_sheets, many_items, deep,
                       lambda m: setattr(m.nets[0], "name", "x"*1025),
                       lambda m: setattr(m.nets[0].sheets[0].path, "path_human_readable", "x"*2049)]:
            self.change_model(mutate)
            self.assert_code("snapshot_limit")

    def test_missing_net_group_is_not_a_success(self):
        self.change_model(lambda m: m.nets[0].ClearField("sheets"))
        self.assert_code("invalid_netlist")

    def test_transport_errors_close_the_lease_no_retry(self):
        for exc, code in [(TimeoutError(), "timeout"), (ConnectionError(), "native_unavailable")]:
            def fail(*args, **kwargs):
                raise exc
            self.lease = replace(self.lease, exchange=fail)
            self.assert_code(code)
            self.assertEqual(self.calls[-1], ("exit", "demo"))


if __name__ == "__main__":
    unittest.main()

