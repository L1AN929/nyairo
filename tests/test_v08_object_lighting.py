"""Configured local light through the real matter owner, with no model/network."""
import copy
import json
import tempfile
import unittest
import uuid
from pathlib import Path

from components.world.scripts import v08_general_object_use as use
from components.world.scripts import v08_universal_matter as matter
from components.world.scripts import v08_microzone_ecology as room
from components.world.scripts.v08_object_lighting import lighting_at_objects

NIGHT = "2026-12-08T21:00:00+08:00"


class ObjectLightingTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        room.adjust_microzone_comfort(self.root, {"lamp_on": False}, now_iso=NIGHT)
        self.act({"op": "DISCARD_ITEM", "object_id": "pen_02"})

    def tearDown(self):
        self.tmp.cleanup()

    def act(self, *steps, key=None):
        payload = {"intent_cn": "测试局部照明", "steps": list(steps)}
        if key: payload["operation_key"] = key
        return matter.compose_open_act(self.root, payload, now_iso=NIGHT)

    def add(self, oid, cap, parent="home_staging_corner"):
        return self.act({"op": "INTRODUCE_ITEM", "object_id": oid, "label_cn": oid,
                         "item_kind": "everyday", "target_parent_id": parent,
                         "use_profile": {"capabilities": [cap]}})

    def book(self, oid="book", **kw):
        self.add(oid, {"capability_id": "read", "kind": "readable", "requires_light": True,
                       "pages": ["真实第一页", "真实第二页"], "allowed_actors": ["subject", "partner"]}, **kw)

    def lamp(self, oid="lamp", **kw):
        self.add(oid, {"capability_id": "switch", "kind": "device", "modes": ["灭", "柔", "亮", "刺"],
                       "mode_light": {"灭": "off", "柔": "soft", "亮": "bright", "刺": "glare"},
                       "allowed_actors": ["subject", "partner"]}, **kw)

    def light(self, oid, actor="partner"):
        rows = matter.read_matter_space_view(self.root, actor_side=actor, now_iso=NIGHT)["objects"]
        return next(o["local_light"] for o in rows if o["object_id"] == oid)

    def test_local_mode_move_glare_restart_and_replay(self):
        self.book(); self.lamp()
        self.assertEqual(self.light("book"), "dim")
        before = matter.state_path(self.root).read_bytes()
        with self.assertRaises(matter.V08MatterError) as error:
            self.act({"op": "USE_OBJECT", "object_id": "book"})
        self.assertEqual(error.exception.reason_code, "READING_LIGHT_UNAVAILABLE")
        self.assertEqual(matter.state_path(self.root).read_bytes(), before)
        self.act({"op": "USE_OBJECT", "object_id": "lamp", "mode": "柔"})
        self.assertEqual(self.light("book"), "soft_lamp")
        result = self.act({"op": "USE_OBJECT", "object_id": "book"}, key="read-once")
        self.assertEqual(result["step_results"][0]["page_content_cn"], "真实第一页")
        replay = self.act({"op": "USE_OBJECT", "object_id": "book"}, key="read-once")
        self.assertTrue(replay["already_applied"])
        self.act({"op": "PLACE_OR_MOVE", "object_id": "lamp", "target_parent_id": "kitchen_counter"})
        self.assertEqual(self.light("book"), "dim")
        self.act({"op": "PLACE_OR_MOVE", "object_id": "lamp", "target_parent_id": "home_staging_corner"},
                 {"op": "USE_OBJECT", "object_id": "lamp", "mode": "刺"})
        with self.assertRaises(matter.V08MatterError) as error:
            matter.partner_use_shared_object(self.root, {"object_id": "book", "page": 2}, now_iso=NIGHT)
        self.assertEqual(error.exception.reason_code, "READING_GLARE")
        self.assertEqual(self.light("book"), "glare")
        # Re-read from disk, then use the same owner to continue from persisted page.
        self.act({"op": "USE_OBJECT", "object_id": "lamp", "mode": "亮"})
        self.assertEqual(self.act({"op": "USE_OBJECT", "object_id": "book"})["step_results"][0]["current_page"], 2)

    def test_generic_random_light_candidate_and_finite_scope(self):
        self.book()
        refs = lambda: [r["target_ref"] for r in matter.scan_matter_opportunities_zero_write(self.root, now_iso=NIGHT)]
        self.assertFalse(any(":book:" in r for r in refs()))
        oid = "source_" + uuid.uuid4().hex[:8]
        self.lamp(oid)
        self.act({"op": "USE_OBJECT", "object_id": oid, "mode": "亮"})
        self.assertTrue(any(":book:" in r for r in refs()))
        self.book("elsewhere", parent="dining_table")
        self.assertEqual(self.light("elsewhere"), "dim")
        before = matter.state_path(self.root).stat().st_mtime_ns
        self.light("book"); refs()
        self.assertEqual(matter.state_path(self.root).stat().st_mtime_ns, before)
        # A hidden partner move does not become advance knowledge in candidate scan.
        matter.partner_move_shared_object(self.root, {"object_id": oid, "target_parent_id": "kitchen_counter"}, now_iso=NIGHT)
        self.assertTrue(any(":book:" in r for r in refs()))
        with self.assertRaises(matter.V08MatterError):
            self.act({"op": "USE_OBJECT", "object_id": "book"})

    def test_no_private_source_leak_or_light_through_closed_container(self):
        self.book(); self.lamp("private", parent="subject_private_drawer")
        self.act({"op": "USE_OBJECT", "object_id": "private", "mode": "亮"})
        view = matter.read_matter_space_view(self.root, actor_side="partner", now_iso=NIGHT)
        self.assertFalse(any(r["object_id"] == "private" for r in view["objects"]))
        self.assertEqual(self.light("book"), "dim")
        objects = {
            "box": {"parent_id": "desk", "open_state": "closed"},
            "light": {"parent_id": "box", "use_profile": {"capabilities": [{"capability_id": "d", "kind": "device", "initial_mode": "on", "mode_light": {"on": "bright"}}]}},
            "book": {"parent_id": "desk"},
        }
        self.assertEqual(lighting_at_objects(objects, {"desk": {}}, {"desk": "dim"})["book"], "dim")
        objects["box"]["open_state"] = "open"
        self.assertEqual(lighting_at_objects(objects, {"desk": {}}, {"desk": "dim"})["book"], "comfortable")

    def test_configuration_validation_and_legacy(self):
        for cap in [
            {"kind": "readable", "requires_light": "false"},
            {"kind": "device", "modes": ["off"], "mode_light": {"not-a-mode": "bright"}},
            {"kind": "device", "modes": ["off"], "mode_light": {"off": "magic"}},
        ]:
            with self.assertRaises(use.GeneralUseValidationError):
                use.normalize_use_profile({"capabilities": [cap]})
        self.add("legacy", {"kind": "readable", "pages": ["自带显示能力的旧读物"]})
        self.assertEqual(self.act({"op": "USE_OBJECT", "object_id": "legacy"})["status"], "applied")
        self.book()
        with self.assertRaises(matter.V08MatterError):
            self.act({"op": "USE_OBJECT", "object_id": "book", "reading_light": "comfortable"})
