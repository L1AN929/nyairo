import tempfile
import unittest
import uuid
from pathlib import Path

from components.world.scripts import v08_universal_matter as matter
from components.world.scripts import v08_microzone_ecology as room
from components.world.scripts import v08_general_object_use as use

START="2026-12-08T21:00:00+08:00"
BEFORE="2026-12-08T21:01:59+08:00"
END="2026-12-08T21:02:00+08:00"
LATER="2026-12-09T09:00:00+08:00"


def profile(minutes=2):
    return {"capabilities":[{"kind":"device","capability_id":"power","modes":["关闭","柔光"],
        "mode_timeouts":{"柔光":{"minutes":minutes,"next_mode":"关闭"}},"mode_light":{"关闭":"off","柔光":"soft"},
        "allowed_actors":["subject","partner"],"resource_initial":4,"resource_cost":1}]}


class ObjectTimersTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        room.adjust_microzone_comfort(self.root,{"lamp_on":False},now_iso=START)

    def tearDown(self):self.tmp.cleanup()

    def act(self,*steps,now=START,key=None):
        return matter.compose_open_act(self.root,{"intent_cn":"使用定时物件","steps":list(steps),"operation_key":key or uuid.uuid4().hex},now_iso=now)

    def add(self,oid="lamp",p=None):
        self.act({"op":"INTRODUCE_ITEM","object_id":oid,"label_cn":oid,"item_kind":"everyday","target_parent_id":"home_staging_corner","use_profile":p or profile()})

    def row(self,oid="lamp",now=START,actor="partner"):
        return next(o for o in matter.read_matter_space_view(self.root,actor_side=actor,now_iso=now)["objects"] if o["object_id"]==oid)

    def test_real_timeout_zero_write_reads_and_persisted_once(self):
        self.add()
        self.assertEqual(self.row()["use_state"]["by_capability"]["power"]["timer_status"],"inactive")
        self.act({"op":"USE_OBJECT","object_id":"lamp","mode":"柔光"},key="start")
        before=matter.state_path(self.root).read_bytes()
        state=self.row(now=BEFORE)["use_state"]["by_capability"]["power"]
        self.assertEqual(state["timer_status"],"running");self.assertEqual(state["mode_deadline_at"],END)
        state=self.row(now=END)["use_state"]["by_capability"]["power"]
        self.assertEqual((state["current_mode"],state["use_count"],state["resource_left"]),("关闭",1,3))
        self.assertEqual(state["last_auto_transition_at"],END)
        self.assertEqual(before,matter.state_path(self.root).read_bytes())
        self.assertGreater(matter.settle_matter_physics(self.root,now_iso=END)["settled_items"],0)
        settled=matter.state_path(self.root).read_bytes()
        self.assertEqual(matter.settle_matter_physics(self.root,now_iso=END)["settled_items"],0)
        self.assertEqual(settled,matter.state_path(self.root).read_bytes())
        self.assertTrue(self.act({"op":"USE_OBJECT","object_id":"lamp","mode":"柔光"},key="start",now=LATER)["already_applied"])
        self.assertEqual(self.row(now=LATER)["use_state"]["by_capability"]["power"]["current_mode"],"关闭")

    def test_timer_changes_real_illumination_and_prerequisite(self):
        p=profile();p["capabilities"].append({"kind":"readable","capability_id":"pages","pages":["A","B"],
            "allowed_actors":["subject","partner"],"requires_modes":[{"capability_id":"power","modes":["柔光"]}]})
        self.add(p=p)
        self.add("paper",{"capabilities":[{"kind":"readable","pages":["P","Q"],"requires_light":True,"allowed_actors":["subject","partner"]}]})
        self.act({"op":"USE_OBJECT","object_id":"lamp","capability_id":"power","mode":"柔光"})
        self.assertEqual(self.row("paper",now=BEFORE)["local_light"],"soft_lamp")
        self.assertEqual(self.row("paper",now=END)["local_light"],"dim")
        for oid,cap,reason in [("lamp","pages","USE_CONDITION_UNMET"),("paper","readable_1","READING_LIGHT_UNAVAILABLE")]:
            with self.assertRaises(matter.V08MatterError) as e:
                matter.partner_use_shared_object(self.root,{"object_id":oid,"capability_id":cap},now_iso=END)
            self.assertEqual(e.exception.reason_code,reason)
        rows=matter.scan_matter_opportunities_zero_write(self.root,now_iso=END)
        self.assertFalse(any(r.get("availability_basis")=="MATTER_USE_PROFILE_READABLE" for r in rows))

    def test_manual_stop_restart_and_private_knowledge(self):
        self.add()
        self.act({"op":"USE_OBJECT","object_id":"lamp","mode":"柔光"})
        matter.partner_use_shared_object(self.root,{"object_id":"lamp","mode":"关闭"},now_iso=BEFORE)
        # The subject can project her known old timer, without seeing partner actions.
        self.assertEqual(self.row(now=BEFORE,actor="subject")["use_state"]["by_capability"]["power"]["current_mode"],"柔光")
        self.assertEqual(self.row(now=END,actor="subject")["use_state"]["by_capability"]["power"]["current_mode"],"关闭")
        state=self.row(now=END)["use_state"]["by_capability"]["power"]
        self.assertNotIn("last_auto_transition_at",state)
        self.act({"op":"OBSERVE_OBJECT","object_id":"lamp"},now=END)
        self.act({"op":"USE_OBJECT","object_id":"lamp","mode":"柔光"},now=END)
        self.assertEqual(self.row(now=END)["use_state"]["by_capability"]["power"]["mode_deadline_at"],"2026-12-08T21:04:00+08:00")
        self.assertEqual(self.row(now=LATER)["use_state"]["by_capability"]["power"]["current_mode"],"关闭")

    def test_bad_configuration_and_caller_clock_refused(self):
        for rules in [{}, {"关闭":{"minutes":2,"next_mode":"柔光"}}, {"柔光":{"minutes":0,"next_mode":"关闭"}},
                      {"柔光":{"minutes":True,"next_mode":"关闭"}}, {"柔光":{"minutes":2,"next_mode":"柔光"}},
                      {"柔光":{"minutes":2,"next_mode":"不存在"}}]:
            p=profile();p["capabilities"][0]["mode_timeouts"]=rules
            with self.assertRaises(use.GeneralUseValidationError):use.normalize_use_profile(p)
        self.add()
        with self.assertRaises(matter.V08MatterError):self.act({"op":"USE_OBJECT","object_id":"lamp","mode":"柔光","mode_started_at":START})
        p=profile();del p["capabilities"][0]["mode_timeouts"]
        self.add("legacy",p)
        self.act({"op":"USE_OBJECT","object_id":"legacy","mode":"柔光"})
        self.assertEqual(self.row("legacy",now=LATER)["use_state"]["by_capability"]["power"]["current_mode"],"柔光")
