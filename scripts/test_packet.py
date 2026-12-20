"""Test server trust boundaries and all serialized layouts without any network."""

import struct
import unittest
import zlib
from pathlib import Path
from tempfile import TemporaryDirectory

from binding_view import binding_view, stripe_view
from continuity import repair, review_key
from packet import VLM_CHECK_KEYS, build, digest, rule_digest, verify_complete
from plan import LAYOUTS


def png(color, level=6):
    def chunk(kind, data):
        return (struct.pack(">I", len(data)) + kind + data
                + struct.pack(">I", zlib.crc32(kind + data)))
    return (bytes.fromhex("89504e470d0a1a0a")
            + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes([0, color, 30, 50]), level)) + chunk(b"IEND", b""))


class PacketTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        # Minimal decoded color fixtures, not evidence of visual quality.
        for name in ("original.jpg", "side.jpg", "body.jpg", "outfit.png", "pose.png"):
            (self.root / name).write_bytes(png(sum(name.encode()) % 256))
        self.order = {
            "gear": "board",
            "layout": "portrait",
            "sources": {"face_front":"original.jpg", "face_side":"side.jpg", "full_body":"body.jpg"},
            "face_visibility": "clear_front",
            "outfit": "outfit.png",
            "lock": "黑手套",
            "beauty": "轻修",
            "blue_sky": True,
            "directions": {"B04": "特定坐姿方向"},
            "pose_refs": {"B04": "pose.png"},
        }

    def packet(self, slot=5, history=None):
        return build(self.order, history or [], {"slot": slot}, self.root)

    def reviewed(self, packet):
        path = self.root / (packet["pose"] + ".png")
        path.write_bytes(packet["prompt"].encode())
        return {
            "slot": packet["slot"],
            "series": packet["series"],
            "file": path.name,
            "sha256": digest(path),
            "review": "accepted",
            "person_ok": True,
            "gear_ok": True,
            "pose_ok": True,
        }

    def test_fixed_prompt_and_roles(self):
        p = self.packet()
        self.assertEqual(p, self.packet())
        self.assertEqual(
            [r["file"] for r in p["references"]], ["original.jpg", "side.jpg", "body.jpg", "outfit.png", "pose.png"]
        )
        q = self.packet(1, [self.reviewed(p)])
        self.assertEqual(q["references"][-1]["file"], "B04.png")
        self.assertNotIn("特定坐姿方向", q["prompt"])
        self.assertNotIn("pose.png", [r["file"] for r in q["references"]])

    def test_no_agent_override_or_skip(self):
        for proposal in (
            {"slot": 5, "prompt": "change"},
            {"slot": 5, "approved": True},
            {"slot": 1},
            {"slot": True},
            {"slot": "5"},
        ):
            with self.assertRaises(ValueError):
                build(self.order, [], proposal, self.root)

    def test_block_unreviewed_changed_reference_and_revision(self):
        record = self.reviewed(self.packet())
        for field in ("person_ok", "gear_ok", "pose_ok", "review", "sha256", "series"):
            with self.assertRaises(ValueError):
                self.packet(1, [dict(record, **{field: False})])
        self.order["beauty"] = "加强"
        with self.assertRaises(ValueError):
            self.packet(1, [record])
        self.order["beauty"] = "轻修"
        (self.root / "original.jpg").write_bytes(png(195))
        with self.assertRaises(ValueError):
            self.packet(1, [record])

    def test_profile_sequence_and_review(self):
        profile = dict(lead="左", deck="顶部标记", base="底图甲", bindings="双绑带",
                       goggles="黄镜", rest="盔上")
        self.order.update(board_profile=profile, layout="series", pose_refs={}, directions={},
                          template="trendy-wide-snow")
        history = []
        for slot in (5, 1, 2, 3, 4, 6, 7, 8, 9):
            p = self.packet(slot, history)
            if slot == 5:
                self.assertIn("底图甲", p["prompt"])
                self.assertNotIn("顶部标记", p["prompt"])
                self.assertNotIn("盔上", p["prompt"])
                self.assertNotIn("底图甲", repair(p, ["goggles"]))
                for bad in ([], ["x"], ["pose", "pose"], "framing"):
                    with self.assertRaises(ValueError):
                        repair(p, bad)
            if slot in (2, 6, 9):
                self.assertNotIn("21-24mm", p["prompt"])
            if slot == 7:
                self.assertIn("顶部标记", p["prompt"])
                self.assertNotIn("底图甲", p["prompt"])
            r = self.reviewed(p)
            history.append(r)
            if slot == 5:
                with self.assertRaisesRegex(ValueError, "逐项"):
                    self.packet(1, history)
            r["observations"] = dict.fromkeys(p["review_targets"], "fixture")
        with self.assertRaisesRegex(ValueError, "当前九图"):
            verify_complete(self.order, history, self.root)
        group = dict(key=review_key(history), identity="a", gear="b", motion="c",
                     scene="d", decision="accepted")
        history[-1]["group_review"] = group
        verify_complete(self.order, history, self.root)
        group["key"] = "old"
        with self.assertRaisesRegex(ValueError, "当前九图"):
            verify_complete(self.order, history, self.root)

    def test_profile_projection(self):
        p = dict(lead="右", deck="顶部标记", base="底图甲", bindings="双绑带",
                 goggles="黄镜", rest="盔上")
        self.order.update(board_profile=p, layout="single", pose="B13", pose_refs={}, directions={})
        upright = self.packet(1)
        self.assertIn("画面右边", upright["review_targets"]["bindings"])
        self.assertIn(upright["review_targets"]["bindings"], binding_view(upright))
        with self.assertRaises(ValueError):
            stripe_view(upright)
        self.order["pose"] = "B12"
        seated = self.packet(1)
        self.assertIn("板头在画面左", seated["review_targets"]["bindings"])
        self.assertIn(seated["review_targets"]["surface"], stripe_view(seated))
        with self.assertRaises(ValueError):
            binding_view(seated)
        self.order["directions"] = {"B12": "相反"}
        with self.assertRaises(ValueError):
            self.packet(1)
        self.order["directions"] = {}
        for bad in ({}, dict(p, rest="x"), dict(p, lead="x"), dict(p, deck="")):
            self.order["board_profile"] = bad
            with self.assertRaises(ValueError):
                self.packet(1)

    def test_all_layouts_terminate(self):
        self.order.update(pose_refs={}, directions={})
        for gear, style in LAYOUTS:
            self.order.update(gear=gear, layout=style)
            history = []
            for slot in [5, 1, 2, 3, 4, 6, 7, 8, 9]:
                p = self.packet(slot, history)
                self.assertEqual(p["pose"], LAYOUTS[gear, style].split()[slot - 1])
                history.append(self.reviewed(p))
            with self.assertRaises(ValueError):
                self.packet(9, history)
            self.assertEqual(
                verify_complete(self.order, history, self.root)["status"], "records_verified"
            )
            with self.assertRaises(ValueError):
                verify_complete(self.order, history[:-1], self.root)
            history[-1]["person_ok"] = False
            with self.assertRaises(ValueError):
                verify_complete(self.order, history, self.root)

    def test_duplicate_bytes_blocked_even_with_different_name(self):
        first = self.reviewed(self.packet())
        second = self.reviewed(self.packet(1, [first]))
        for name in ("original.jpg", "outfit.png", "pose.png", first["file"]):
            path = self.root / second["file"]
            path.write_bytes((self.root / name).read_bytes())
            second["sha256"] = digest(path)
            with self.assertRaisesRegex(ValueError, "重复"):
                self.packet(2, [first, second])

    def test_portrait_requires_matched_pair_and_separate_resolution(self):
        self.order["portrait_checks"] = {"B04": "dark-collar"}
        p = self.packet()
        self.assertEqual(p["portrait_profile"], "dark-collar")
        r = self.reviewed(p)
        report = {
            "profile": "dark-collar",
            "version": 1,
            "human_review_required": True,
            "source_sha256": p["references"][0]["sha256"],
            "sha256": r["sha256"],
            "status": "uncertain",
            "flags": [],
            "uncertain": ["侧脸"],
            "evidence": {},
        }
        with self.assertRaises(ValueError):
            self.packet(1, [r])
        r.update(portrait=report, manual_resolution="装备已审")
        with self.assertRaises(ValueError):
            self.packet(1, [r])
        r["portrait_resolution"] = "核对可见侧脸与原片，另有同角度参考"
        self.packet(1, [r])
        for change in (
            {"sha256": "other"},
            {"source_sha256": "other"},
            {"profile": "visible"},
            {"status": "check", "uncertain": []},
        ):
            with self.assertRaises(ValueError):
                self.packet(1, [dict(r, portrait={**report, **change})])
        self.order.update(layout="motion", portrait_checks={"B09": "visible"})
        with self.assertRaises(ValueError):
            self.packet()

    def test_screening_bound_to_image_and_review(self):
        self.order["screening"] = {"B04": "walk"}
        with self.assertRaises(ValueError):
            self.packet()
        self.order["screening"] = {"B04": "seat"}
        p = self.packet()
        self.assertEqual(p["screen_profile"], "seat")
        r = self.reviewed(p)
        with self.assertRaises(ValueError):
            self.packet(1, [r])
        report = {
            "version": 1,
            "profile": "seat",
            "pose": "B04",
            "sha256": r["sha256"],
            "human_review_required": True,
            "flags": [],
            "uncertain": [],
            "evidence": {"support_side": "右"},
            "status": "check",
        }
        self.packet(1, [dict(r, screen=report)])
        for change in (
            {"sha256": "other"},
            {"pose": "B02"},
            {"profile": "seat-gold-left"},
            {"status": "accepted"},
            {"flags": ["support"]},
            {"human_review_required": False},
        ):
            with self.assertRaises(ValueError):
                self.packet(1, [dict(r, screen={**report, **change}, manual_resolution="复核")])
        for issue in (
            {"flags": ["support"], "status": "flag"},
            {"uncertain": ["腕部"], "status": "uncertain"},
        ):
            rec = dict(r, screen={**report, **issue}, manual_resolution=" ")
            with self.assertRaises(ValueError):
                self.packet(1, [rec])
            rec["manual_resolution"] = "核对手套压雪痕，右侧支撑，误报"
            self.packet(1, [rec])

    def test_multi_photo_sources_and_template(self):
        for name in ("front.jpg", "side.jpg", "body.jpg"):
            (self.root / name).write_bytes(png(sum(name.encode()) % 256))
        order = {
            "gear": "board",
            "layout": "portrait",
            "sources": {
                "face_front": "front.jpg",
                "face_side": "side.jpg",
                "full_body": "body.jpg",
            },
            "lock": "保留近视眼镜与圆润下颌",
            "beauty": "轻修",
            "blue_sky": True,
            "template": "trendy-wide-snow",
            "face_visibility": "clear_front",
        }
        p = build(order, [], {"slot": 5}, self.root)
        self.assertEqual([r["file"] for r in p["references"]], ["front.jpg", "side.jpg", "body.jpg"])
        self.assertEqual(p["template"], "trendy-wide-snow")
        self.assertEqual(p["min_delivery_resolution"], [2880, 3840])
        self.assertIn("21-24mm", p["prompt"])
        with self.assertRaises(ValueError):
            build({**order, "sources": {"invalid": "front.jpg"}}, [], {"slot": 5}, self.root)

    def test_single_layout_boundary_gate_and_vlm_audit(self):
        single_order = {
            "gear": "ski",
            "layout": "single",
            "pose": "S12",
            "sources": {"face_front":"original.jpg", "face_side":"side.jpg", "full_body":"body.jpg"},
            "motion": True,
            "lock": "黑灰拼接雪服与络腮胡侧影",
            "beauty": "原貌",
            "blue_sky": True,
            "template": "sunset-glow",
            "face_visibility": "low_side_profile_only",
            "require_vlm_audit": True,
        }
        p = build(single_order, [], {"slot": 1}, self.root)
        self.assertEqual(p["pose"], "S12")
        self.assertTrue(p["require_vlm_audit"])
        # Low face visibility must block frontal close-up C cards
        with self.assertRaisesRegex(ValueError, "禁止生成露脸近景"):
            build({**single_order, "pose": "C01"}, [], {"slot": 1}, self.root)
        with self.assertRaisesRegex(ValueError, "禁止生成露脸近景"):
            build({**self.order, "face_visibility": "occluded_or_back"}, [], {"slot": 5}, self.root)
        # VLM audit validation on verify_complete
        rec = self.reviewed(p)
        with self.assertRaisesRegex(ValueError, "VLM"):
            verify_complete(single_order, [rec], self.root)
        good_vlm = {
            "version": 1,
            "pose": "S12",
            "sha256": rec["sha256"],
            "reviewer_model": "qwen2.5-vl-72b",
            "verdict": "pass",
            "checks": {
                "identity_face": "unverifiable",
                "glasses_accessories": "pass",
                "body_clothing_volume": "pass",
                "pose_gravity_contact": "pass",
                "gear_bindings_poles": "pass",
                "background_crowd_clean": "pass",
                "aesthetic_lighting_4k": "pass",
            },
            "unverifiable": ["原片无正脸信息，眼部不可验"],
            "issues": [],
            "human_review_required": False,
        }
        rec["vlm_audit"] = good_vlm
        res = verify_complete(single_order, [rec], self.root)
        self.assertEqual(res["status"], "records_verified")
        bad_vlm = {**good_vlm, "checks": {**good_vlm["checks"], "gear_bindings_poles": "fail"}}
        with self.assertRaisesRegex(ValueError, "VLM"):
            verify_complete(single_order, [{**rec, "vlm_audit": bad_vlm}], self.root)

    def test_custom_nine_pose_layout(self):
        custom = {
            "gear": "board",
            "layout": "custom",
            "motion": True,
            "poses": ["B11", "C01", "B05", "B02", "B09", "C02", "B12", "B06", "B13"],
            "sources": {"face_front":"original.jpg", "face_side":"side.jpg", "full_body":"body.jpg"},
            "face_visibility": "clear_front",
            "lock": "黑盔粉镜",
            "beauty": "轻修",
            "blue_sky": True,
        }
        p = build(custom, [], {"slot": 5}, self.root)
        self.assertEqual(p["pose"], "B09")


    def test_three_separate_photos_and_extra_references(self):
        for role in self.order["sources"]:
            sources = {k: v for k, v in self.order["sources"].items() if k != role}
            with self.assertRaisesRegex(ValueError, "sources"):
                build(dict(self.order, sources=sources), [], {"slot": 5}, self.root)
        with self.assertRaisesRegex(ValueError, "sources"):
            build(dict(self.order, source="original.jpg"), [], {"slot": 5}, self.root)
        (self.root / "extra.png").write_bytes(png(22))
        self.order.update(additional_sources=[{"role": "face_side", "file": "extra.png"}])
        packet = self.packet()
        self.assertEqual(packet["references"][3]["file"], "extra.png")
        self.assertEqual(packet["max_references_needed"], 6)
        self.order["max_reference_images"] = 5
        with self.assertRaisesRegex(ValueError, "容量"):
            self.packet()

    def test_decoding_and_pixel_duplicates(self):
        for data in (b"bad", png(sum(b"original.jpg") % 256, 1), (self.root / "original.jpg").read_bytes()):
            (self.root / "side.jpg").write_bytes(data)
            with self.assertRaisesRegex(ValueError, "解码|重复"):
                self.packet()

    def test_before_first_frame(self):
        for update in ({"motion": "false"}, {"pose_refs": []}, {"directions": {"B02": None}},
                       {"face_visibility": None}, {"face_visibility": "occluded_or_back"},
                       {"layout": "single", "pose": "C04", "template": "sunset-glow", "blue_sky": False}):
            with self.subTest(update=update), self.assertRaises(ValueError):
                build(dict(self.order, **update), [], {"slot": 1 if "pose" in update else 5}, self.root)
        self.order.update(layout="single", pose_refs={}, directions={}, face_visibility="low_side_profile_only")
        for code in ("B03", "B12", "B13"):
            self.order["pose"] = code
            with self.assertRaisesRegex(ValueError, "补拍"):
                self.packet(1)
        self.order.update(pose="B11", motion=True)
        self.assertTrue(self.packet(1)["recommend_frontal_reshoot"])

    def test_review_not_bypassed(self):
        self.order.update(require_vlm_audit=True)
        p = self.packet()
        rec = self.reviewed(p)
        audit = dict(version=1, reviewer_model="mock", pose="B04", sha256=rec["sha256"],
                     verdict="pass", human_review_required=True, issues=[], unverifiable=[],
                     checks=dict.fromkeys(VLM_CHECK_KEYS, "pass"))
        rec["vlm_audit"] = audit
        with self.assertRaisesRegex(ValueError, "人工"):
            self.packet(1, [rec])
        rec["human_review"] = dict(reviewer="reviewer", decision="accepted", reason="核对握点", sha256=rec["sha256"])
        self.packet(1, [rec])
        audit["checks"] = dict.fromkeys(VLM_CHECK_KEYS, "unverifiable")
        audit["unverifiable"] = ["不可见"]
        with self.assertRaisesRegex(ValueError, "VLM"):
            self.packet(1, [rec])
        rec["human_review"]["decision"] = "rejected"
        del rec["vlm_audit"]
        self.order["require_vlm_audit"] = False
        # Recreate the image/series under manual-only policy.
        denied = self.reviewed(self.packet())
        denied["human_review"] = rec["human_review"]
        with self.assertRaisesRegex(ValueError, "拒绝"):
            self.packet(1, [denied])

    def test_rule_digest_only_normalizes_newlines(self):
        rule = self.root / "fixture.py"
        rule.write_bytes(b"a\nb\n")
        key = rule_digest(rule)
        rule.write_bytes(b"a\r\nb\r\n")
        self.assertEqual(rule_digest(rule), key)
        rule.write_bytes(b"a\r\nc\r\n")
        self.assertNotEqual(rule_digest(rule), key)


if __name__ == "__main__":
    unittest.main()
