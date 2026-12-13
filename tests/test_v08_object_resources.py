import copy
import tempfile
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

from components.world.scripts import v08_universal_matter as matter
from components.world.scripts import v08_general_object_use as use

NOW = "2026-12-08T12:00:00+08:00"


def profile(key="墨水·1份", initial=0, capacity=5, cost=1, actors=None):
    return {"capabilities": [{"kind":"device", "capability_id":"pool", "modes":["待用","使用"],
        "resource_key":key,"resource_capacity":capacity,"resource_initial":initial,"resource_cost":cost,
        "allowed_actors": actors or ["subject","partner"]}]}


class ObjectResourcesTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.root=Path(self.tmp.name)

    def tearDown(self): self.tmp.cleanup()

    def act(self,*steps,key=None):
        return matter.compose_open_act(self.root,{"intent_cn":"使用补充资源","steps":list(steps),"operation_key":key or uuid.uuid4().hex},now_iso=NOW)

    def add(self,oid,**kwargs):
        parent=kwargs.pop("parent","home_staging_corner")
        self.act({"op":"INTRODUCE_ITEM","object_id":oid,"label_cn":oid,"item_kind":"everyday","target_parent_id":parent,"use_profile":profile(**kwargs)})

    def transfer(self,source="source",target="target",amount=1,key=None,**kw):
        return matter.partner_transfer_resource(self.root,{"source_object_id":source,"object_id":target,
            "capability_id":"pool","source_capability_id":"pool","amount":amount,"operation_key":key or uuid.uuid4().hex,**kw},now_iso=NOW)

    def balance(self,oid):
        row=next(o for o in matter.read_matter_space_view(self.root,actor_side="partner",now_iso=NOW)["objects"] if o["object_id"]==oid)
        return row["use_state"]["by_capability"]["pool"]["resource_left"]

    def test_depletion_refill_use_replay_and_random_specs(self):
        for i,key in enumerate(["墨水·1份","替换电芯·1枚","spec-"+uuid.uuid4().hex[:7]]):
            target,source=f"target_{i}",f"source_{i}"
            self.add(target,key=key,initial=1); self.add(source,key=key,initial=4,cost=0)
            self.act({"op":"USE_OBJECT","object_id":target,"mode":"使用"})
            with self.assertRaises(matter.V08MatterError) as e: self.act({"op":"USE_OBJECT","object_id":target,"mode":"待用"})
            self.assertEqual(e.exception.reason_code,"RESOURCE_EXHAUSTED")
            self.transfer(source,target,2,key="refill-"+key)
            replay=self.transfer(source,target,2,key="refill-"+key)
            self.assertTrue(replay["already_applied"])
            self.assertEqual((self.balance(source),self.balance(target)),(2,2))
            self.act({"op":"USE_OBJECT","object_id":target,"mode":"待用"})
            self.assertEqual(self.balance(target),1)
            self.act({"op":"DISCARD_ITEM","object_id":source},{"op":"DISCARD_ITEM","object_id":target})

    def test_invalid_transfers_leave_both_balances_unchanged(self):
        self.add("target"); self.add("source",initial=4)
        self.add("different",key="不同资源",initial=4,parent="kitchen_counter")
        for args,reason in [({"amount":0},"INVALID_FIELDS"),({"amount":True},"INVALID_FIELDS"),
                            ({"amount":5},"RESOURCE_SOURCE_INSUFFICIENT"),({"target":"source"},"INVALID_RESOURCE_TRANSFER"),
                            ({"source":"different"},"RESOURCE_NOT_COLOCATED")]:
            before=matter.state_path(self.root).read_bytes()
            with self.assertRaises(matter.V08MatterError) as e:self.transfer(**args)
            self.assertEqual(e.exception.reason_code,reason)
            self.assertEqual(before,matter.state_path(self.root).read_bytes())
        self.act({"op":"PLACE_OR_MOVE","object_id":"different","target_parent_id":"home_staging_corner"})
        with self.assertRaises(matter.V08MatterError) as e:self.transfer("different")
        self.assertEqual(e.exception.reason_code,"RESOURCE_INCOMPATIBLE")
        self.transfer(amount=4)
        self.transfer(source="target",target="source",amount=1)
        with self.assertRaises(matter.V08MatterError) as e:self.transfer(amount=3)
        self.assertIn(e.exception.reason_code,("RESOURCE_SOURCE_INSUFFICIENT","RESOURCE_CAPACITY_EXCEEDED"))
        with self.assertRaises(matter.V08MatterError):self.transfer(expected_revision=0)

    def test_permission_atomic_failure_and_concurrent_conservation(self):
        self.add("target",capacity=4); self.add("other",capacity=4); self.add("source",initial=5)
        before=matter.state_path(self.root).read_bytes()
        with mock.patch.object(matter,"_atomic_write_state",side_effect=OSError("synthetic write failure")):
            with self.assertRaises(OSError): self.transfer(amount=4,key="retry")
        self.assertEqual(before,matter.state_path(self.root).read_bytes())
        def attempt(target):
            try: self.transfer(target=target,amount=4,key=target); return True
            except matter.V08MatterError as e:
                self.assertEqual(e.reason_code,"RESOURCE_SOURCE_INSUFFICIENT"); return False
        with ThreadPoolExecutor(max_workers=2) as pool: results=list(pool.map(attempt,["target","other"]))
        self.assertEqual(sum(results),1)
        self.assertEqual(sum(self.balance(x) for x in ("source","target","other")),5)
        self.act({"op":"DISCARD_ITEM","object_id":"other"})
        self.add("private_pool",initial=3,actors=["subject"],parent="subject_private_drawer")
        before=matter.state_path(self.root).read_bytes()
        with self.assertRaises(matter.V08MatterError) as e:self.transfer("private_pool")
        self.assertEqual(e.exception.reason_code,"OBJECT_NOT_FOUND")
        self.assertEqual(before,matter.state_path(self.root).read_bytes())

    def test_candidate_real_transfer_and_validation(self):
        self.add("target");self.add("source",initial=4,cost=0)
        before=matter.state_path(self.root).read_bytes()
        rows=matter.scan_matter_opportunities_zero_write(self.root,now_iso=NOW)
        refill=next(r for r in rows if r.get("availability_basis")=="MATTER_USE_PROFILE_RESOURCE_TRANSFER")
        self.assertEqual(before,matter.state_path(self.root).read_bytes())
        self.act(*refill["open_act_payload"]["steps"])
        self.assertEqual((self.balance("source"),self.balance("target")),(3,1))
        self.assertFalse(any(r.get("availability_basis")=="MATTER_USE_PROFILE_RESOURCE_TRANSFER" for r in matter.scan_matter_opportunities_zero_write(self.root,now_iso=NOW)))
        for initial,capacity in [(None,4),(5,4),(0,0),(True,4)]:
            with self.assertRaises(use.GeneralUseValidationError):use.normalize_use_profile(profile(initial=initial,capacity=capacity))
