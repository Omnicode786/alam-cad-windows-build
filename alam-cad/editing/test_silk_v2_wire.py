# SPDX-License-Identifier: GPL-3.0-or-later
"""Compile this checkout's actual descriptors and check the two experimental messages.
This verifies their wire contract, not that a given KiCad binary registers the handlers."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from google.protobuf import descriptor_pb2, descriptor_pool, message_factory

ROOT = Path(__file__).resolve().parents[2]

class Wire(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        protoc = shutil.which("protoc")
        if not protoc:
            raise RuntimeError("protoc is required")
        wkt = Path(os.environ.get("PROTOBUF_INCLUDE", Path(protoc).resolve().parents[1] / "include"))
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"descriptor.pb"
            subprocess.run([protoc,"-I",str(ROOT/"api/proto"),"-I",str(wkt),"--include_imports",
                            "--descriptor_set_out="+str(path),"common/envelope.proto","board/board_commands.proto"],
                           cwd=ROOT/"api/proto",check=True)
            pool=descriptor_pool.DescriptorPool()
            for f in descriptor_pb2.FileDescriptorSet.FromString(path.read_bytes()).file: pool.Add(f)
        cls.pool=pool
    def msg(self,name):
        return message_factory.GetMessageClass(self.pool.FindMessageTypeByName(name))()
    def test_preview_has_typed_document_item_absolute_destination(self):
        m=self.msg("kiapi.board.commands.PreviewSilkTextMoveV2")
        self.assertEqual(list(m.DESCRIPTOR.fields_by_name),["board","item","destination"])
        self.assertFalse(m.HasField("destination"))
        m.destination.x_nm=(1<<63)-1
        self.assertEqual(type(m).FromString(m.SerializeToString()).destination.x_nm,(1<<63)-1)
    def test_apply_is_only_a_one_use_server_proposal(self):
        m=self.msg("kiapi.board.commands.ApplySilkTextMoveV2")
        self.assertEqual(list(m.DESCRIPTOR.fields_by_name),["proposal_id"])
        m.proposal_id="example-not-a-real-proposal"
        env=self.msg("kiapi.common.ApiRequest");env.message.Pack(m)
        self.assertTrue(env.message.Unpack(type(m)()))
    def test_uncertainty_is_not_rollback_or_success(self):
        enum=self.pool.FindEnumTypeByName("kiapi.board.commands.SilkTextMoveStatusV2")
        codes=enum.values_by_name
        self.assertEqual(codes['STM_V2_UNSPECIFIED'].number,0)
        self.assertEqual(len({codes[k].number for k in [
            'STM_V2_COMMITTED','STM_V2_RECONCILE','STM_V2_ROLLED_BACK','STM_V2_STALE',
            'STM_V2_CANCELLED','STM_V2_UNKNOWN_OR_CONSUMED']}),6)
    def test_result_has_no_save_or_renderer_claim(self):
        r=self.msg("kiapi.board.commands.SilkTextMoveResultV2")
        self.assertEqual(set(r.DESCRIPTOR.fields_by_name),{"status","proposal_id","item","before","destination","observed_revision"})

    def test_v3_inspection_limited_to_one_typed_target(self):
        m=self.msg("kiapi.board.commands.InspectReviewFootprintV3")
        self.assertEqual(list(m.DESCRIPTOR.fields_by_name),["board","item"])
        r=self.msg("kiapi.board.commands.ReviewFootprintResultV3")
        self.assertEqual(list(r.before.DESCRIPTOR.fields_by_name), ["position","degrees"])
        self.assertNotIn("bytes",r.DESCRIPTOR.fields_by_name)

    def test_v3_one_command_one_gesture_not_both(self):
        m=self.msg("kiapi.board.commands.PreviewReviewFootprintStepV3")
        m.destination.x_nm=-10000
        self.assertEqual(m.WhichOneof("step"),"destination")
        m.turn=1
        self.assertEqual(m.WhichOneof("step"),"turn"); self.assertFalse(m.HasField("destination"))
        self.assertIn("expected_revision",m.DESCRIPTOR.fields_by_name)

    def test_v3_apply_only_token_and_no_route_or_save(self):
        m=self.msg("kiapi.board.commands.ApplyReviewFootprintStepV3")
        self.assertEqual(list(m.DESCRIPTOR.fields_by_name),["proposal_id"])
        enum=self.pool.FindEnumTypeByName("kiapi.board.commands.ReviewFootprintStatusV3")
        self.assertEqual(len(set(x.number for x in enum.values)),len(enum.values))
        self.assertIn("RFP_V3_RECONCILE",enum.values_by_name)
        self.assertNotEqual(enum.values_by_name["RFP_V3_INSPECTED"].number,
                            enum.values_by_name["RFP_V3_COMMITTED"].number)

if __name__=="__main__": unittest.main(verbosity=2)
