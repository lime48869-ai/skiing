"""Test server trust boundaries and all four serialized layouts without any network."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from packet import build, digest
from plan import LAYOUTS


class PacketTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        # These are digest fixtures, not decoded photographs.
        for name in ("original.jpg", "outfit.png", "pose.png"):
            (self.root / name).write_bytes(name.encode())
        self.order = dict(gear="board", layout="portrait", source="original.jpg",
                          outfit="outfit.png", lock="黑手套", beauty="轻修", blue_sky=True,
                          directions={"B04": "特定坐姿方向"}, pose_refs={"B04": "pose.png"})

    def packet(self, slot=5, history=None):
        return build(self.order, history or [], dict(slot=slot), self.root)

    def reviewed(self, packet):
        path = self.root / (packet["pose"] + ".png")
        path.write_bytes(packet["prompt"].encode())
        return dict(slot=packet["slot"], series=packet["series"], file=path.name,
                    sha256=digest(path), review="accepted", person_ok=True,
                    gear_ok=True, pose_ok=True)

    def test_fixed_prompt_and_roles(self):
        p = self.packet()
        self.assertEqual(p, self.packet())
        self.assertEqual([r["file"] for r in p["references"]],
                         ["original.jpg", "outfit.png", "pose.png"])
        q = self.packet(1, [self.reviewed(p)])
        self.assertEqual(q["references"][-1]["file"], "B04.png")
        self.assertNotIn("特定坐姿方向", q["prompt"])
        self.assertNotIn("pose.png", [r["file"] for r in q["references"]])

    def test_no_agent_override_or_skip(self):
        for proposal in (dict(slot=5, prompt="change"), dict(slot=5, approved=True),
                         dict(slot=1), dict(slot=True), dict(slot="5")):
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
        (self.root / "original.jpg").write_bytes(b"different")
        with self.assertRaises(ValueError):
            self.packet(1, [record])

    def test_all_layouts_terminate(self):
        self.order.update(pose_refs={}, directions={})
        for gear, style in LAYOUTS:
            self.order.update(gear=gear, layout=style)
            history = []
            for slot in [5, 1, 2, 3, 4, 6, 7, 8, 9]:
                p = self.packet(slot, history)
                self.assertEqual(p["pose"], LAYOUTS[gear,style].split()[slot-1])
                history.append(self.reviewed(p))
            with self.assertRaises(ValueError):
                self.packet(9, history)


if __name__ == "__main__":
    unittest.main()
