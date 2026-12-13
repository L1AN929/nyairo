"""Mode prerequisites use the same real owner for all named/configured objects."""
import copy
import tempfile
import unittest
import uuid
from pathlib import Path

from components.world.scripts import v08_general_object_use as use
from components.world.scripts import v08_universal_matter as matter

NOW = "2026-12-08T12:00:00+08:00"


def profile(off="休眠", on="阅读", cid="power"):
    return {"capabilities": [
        {"kind": "readable", "capability_id": "pages", "pages": ["第一页", "第二页", "第三页"],
         "allowed_actors": ["subject", "partner"], "requires_modes": [{"capability_id": cid, "modes": [on]}]},
        {"kind": "device", "capability_id": cid, "modes": [off, on], "label_cn": "运行模式",
         "resource_initial": 8, "resource_cost": 1, "allowed_actors": ["subject", "partner"]},
    ]}


class ObjectPrerequisitesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def act(self, *steps, key=None):
        payload = {"intent_cn": "使用当前物件", "steps": list(steps)}
        if key: payload["operation_key"] = key
        return matter.compose_open_act(self.root, payload, now_iso=NOW)

    def add(self, oid, p, kind="everyday"):
        self.act({"op": "INTRODUCE_ITEM", "object_id": oid, "label_cn": oid,
                  "item_kind": kind, "target_parent_id": "home_staging_corner", "use_profile": p})

    def row(self, oid, actor="partner"):
        return next(o for o in matter.read_matter_space_view(self.root, actor_side=actor, now_iso=NOW)["objects"] if o["object_id"] == oid)

    def test_real_owner_gate_replay_restart_and_new_configuration(self):
        for oid, off, on, cid in [("手机", "锁屏", "备忘录", "screen"), ("电脑", "关机", "桌面", "system"),
                                  ("configured_" + uuid.uuid4().hex[:6], "折叠", "展开", "mode_" + uuid.uuid4().hex[:6])]:
            self.add(oid, profile(off, on, cid))
            before = matter.state_path(self.root).read_bytes()
            for actor in ("subject", "partner"):
                with self.assertRaises(matter.V08MatterError) as error:
                    if actor == "subject": self.act({"op": "USE_OBJECT", "object_id": oid, "capability_id": "pages"})
                    else: matter.partner_use_shared_object(self.root, {"object_id": oid, "capability_id": "pages"}, now_iso=NOW)
                self.assertEqual(error.exception.reason_code, "USE_CONDITION_UNMET")
                self.assertEqual(before, matter.state_path(self.root).read_bytes())
            result = self.act({"op": "USE_OBJECT", "object_id": oid, "capability_id": cid, "mode": on},
                              {"op": "USE_OBJECT", "object_id": oid, "capability_id": "pages"}, key="open-"+oid)
            self.assertEqual(result["step_results"][1]["current_page"], 1)
            self.assertTrue(self.act({"op": "USE_OBJECT", "object_id": oid, "capability_id": cid, "mode": on},
                                     {"op": "USE_OBJECT", "object_id": oid, "capability_id": "pages"}, key="open-"+oid)["already_applied"])
            matter.partner_use_shared_object(self.root, {"object_id": oid, "capability_id": cid, "mode": off}, now_iso=NOW)
            row = self.row(oid)
            self.assertFalse(row["use_profile"]["capabilities"][0]["availability"]["available"])
            self.assertEqual(row["use_state"]["by_capability"]["pages"]["current_page"], 1)
            # The subject must observe the partner's mode change before acting on it.
            self.act({"op": "OBSERVE_OBJECT", "object_id": oid})
            self.act({"op": "USE_OBJECT", "object_id": oid, "capability_id": cid, "mode": on})
            self.assertEqual(self.act({"op": "USE_OBJECT", "object_id": oid, "capability_id": "pages"})["step_results"][0]["current_page"], 2)
            self.act({"op": "DISCARD_ITEM", "object_id": oid})  # free finite physical space

    def test_candidates_use_known_state_execution_checks_actual_state(self):
        self.add("device", profile())
        refs = lambda: [r["target_ref"] for r in matter.scan_matter_opportunities_zero_write(self.root, now_iso=NOW)]
        self.assertFalse(any(r.endswith(":pages") for r in refs()))
        self.act({"op": "USE_OBJECT", "object_id": "device", "capability_id": "power", "mode": "阅读"})
        self.assertTrue(any(r.endswith(":pages") for r in refs()))
        matter.partner_use_shared_object(self.root, {"object_id": "device", "capability_id": "power", "mode": "休眠"}, now_iso=NOW)
        # Partner's unobserved change does not become subject knowledge for free.
        self.assertTrue(any(r.endswith(":pages") for r in refs()))
        with self.assertRaises(matter.V08MatterError) as e:
            self.act({"op": "USE_OBJECT", "object_id": "device", "capability_id": "pages"})
        self.assertEqual(e.exception.reason_code, "USE_CONDITION_UNMET")
        self.act({"op": "OBSERVE_OBJECT", "object_id": "device"})
        before = matter.state_path(self.root).read_bytes()
        self.assertFalse(any(r.endswith(":pages") for r in refs()))
        self.row("device")
        self.assertEqual(before, matter.state_path(self.root).read_bytes())

    def test_multiple_conditions_and_direct_consumption_cannot_bypass(self):
        p = profile()
        p["capabilities"][0] = {"kind": "consume", "capability_id": "intake", "need_effects": {"thirst": 0.2},
                                "requires_modes": [{"capability_id": "power", "modes": ["阅读"]}]}
        self.add("drink", p, "drink")
        before = matter.state_path(self.root).read_bytes()
        with self.assertRaises(matter.V08MatterError) as e:
            self.act({"op": "CONSUME_PORTION", "object_id": "drink", "portions": 1})
        self.assertEqual(e.exception.reason_code, "USE_CONDITION_UNMET")
        self.assertEqual(before, matter.state_path(self.root).read_bytes())
        p = profile()
        p["capabilities"].append({"kind": "device", "capability_id": "latch", "modes": ["闭合", "打开"]})
        p["capabilities"][0]["requires_modes"].append({"capability_id": "latch", "modes": ["打开"]})
        p = use.normalize_use_profile(p)
        obj = {"use_profile": p, "use_state": use.initial_use_state(p)}
        obj["use_state"]["by_capability"]["power"]["current_mode"] = "阅读"
        self.assertFalse(use.capability_availability(obj, p["capabilities"][0])["available"])
        obj["use_state"]["by_capability"]["latch"]["current_mode"] = "打开"
        self.assertTrue(use.capability_availability(obj, p["capabilities"][0])["available"])

    def test_invalid_conditions_and_legacy_compatibility(self):
        cases = [[], None, [{"capability_id": "pages", "modes": ["阅读"]}],
                 [{"capability_id": "missing", "modes": ["阅读"]}],
                 [{"capability_id": "power", "modes": ["unknown"]}],
                 [{"capability_id": "power", "modes": ["阅读"], "available": True}],
                 [{"capability_id": "power", "modes": ["阅读", "阅读"]}]]
        for condition in cases:
            p = profile(); p["capabilities"][0]["requires_modes"] = condition
            with self.assertRaises(use.GeneralUseValidationError): use.normalize_use_profile(p)
        p = profile()
        p["capabilities"].append({"kind": "device", "capability_id": "other", "modes": ["on"], "requires_modes": [{"capability_id": "power", "modes": ["阅读"]}]})
        p["capabilities"][1]["requires_modes"] = [{"capability_id": "other", "modes": ["on"]}]
        with self.assertRaises(use.GeneralUseValidationError): use.normalize_use_profile(p)
        old = profile(); del old["capabilities"][0]["requires_modes"]
        self.add("legacy", old)
        self.assertEqual(self.act({"op": "USE_OBJECT", "object_id": "legacy", "capability_id": "pages"})["step_results"][0]["current_page"], 1)
        with self.assertRaises(matter.V08MatterError):
            self.act({"op": "USE_OBJECT", "object_id": "legacy", "capability_id": "pages", "availability": {"available": True}})
