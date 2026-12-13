#!/usr/bin/env python3
"""World daily: borrow a public item -> walk it home -> use it -> walk it back.

One character walks the existing autonomous daily chain end to end, with the
same temporary data root, controlled selection over the real candidate lists, and
a rebuild of the owners between stages.  Nothing is force-fed through the phone
API and nothing is written straight into the owners to *impersonate* a decision --
every stage is ``collect -> event -> settle`` on the production entry points and
only the choice of candidate is scripted (the same pattern the courtyard-loop
suite uses).

The round trip is genuinely physical (v0.4 Ch.39 §三 出行 / Ch.42 §三 借还):

* the shared shelf stands at the **street corner**, so an ``on_shelf`` item only
  offers a borrow *after* she has really walked there -- from home the daily loop
  offers the ordinary ``start_journey`` outing instead;
* the hand-over puts the borrowed thing into her own portable bag, never onto the
  home desk; the v0.4 lender record and the matter object both move, and the two
  place vocabularies are reported separately rather than conflated;
* walking home is a real in-transit segment: mid-walk there is no ``home`` desk
  to cut paper on (``SUBJECT_NOT_PRESENT``), a reload of the data root finds the
  same object in the same unfinished trip, and only an arrival at home makes the
  desk reachable;
* using it at home is an existing ``PLACE_OR_MOVE`` + ``SPLIT_MATERIAL`` pair: the
  cut piece records ``cut_with_id``, the source units stay conserved, the borrowed
  tool itself is untouched -- and a borrowed thing that cannot cut (a pack of
  clips, a book) never becomes a cutting tool;
* the return is a hand-over at the same spot: nothing goes back on the shelf from
  home or from mid-walk, the object must be carried, and only standing at the
  corner ends the loan (``on_shelf`` again, mirror ``returned_out``);
* replaying an identical event neither duplicates nor loses anything, a stale
  v0.4 return with a live mirror routes through the matter engine (both slices),
  a legacy loan with no mirror keeps the historical v0.4-only fallback, and an
  acutely ill woman is never sent out to borrow.

Run (WSL)::

    PYTHONDONTWRITEBYTECODE=1 /root/nya-venv/bin/python -B \\
        -m unittest tests.test_world_daily_borrow_use_return -v
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for _entry in (
    str(ROOT),
    str(ROOT / "components"),
    str(ROOT / "components" / "life" / "scripts"),
    str(ROOT / "components" / "world" / "scripts"),
    str(ROOT / "tests"),
):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

import v02_v03_daily_loop_bridge as bridge  # noqa: E402
from components.phone.v04_neighborhood_view import (  # noqa: E402
    mutate_v04_neighborhood_view,
)
from components.world.scripts import v08_universal_matter as engine  # noqa: E402
from components.world.scripts import v04_neighborhood_living as v04  # noqa: E402

T0 = "2026-11-16T09:00:00+08:00"
T_WALK1 = "2026-11-16T09:10:00+08:00"      # arrived at the street corner
T_BACK = "2026-11-16T09:15:00+08:00"       # leaving the corner for home
T_HOME = "2026-11-16T09:30:00+08:00"       # actually back home
T_USE = "2026-11-16T10:00:00+08:00"
# Borrow uses a 48h loan; +~44h lands inside the 12h "due soon" window so the
# return cue is live without faking anything.
T_RETURN = "2026-11-18T05:00:00+08:00"
T_RETURN_AT = "2026-11-18T05:10:00+08:00"  # back at the shelf with it

OID = "nb_shared_shelf_paper_ruler"


class BorrowUseReturnTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="v08-daily-borrow-")
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        (self.root / "phone").mkdir()
        (self.root / "world").mkdir()
        self.log: list[str] = []

    # -- owners / fixtures ---------------------------------------------------
    def init_neighborhood(self, now_iso: str = T0) -> None:
        code, body = mutate_v04_neighborhood_view(
            self.root,
            {"action": "set_local_weather", "weather": "clear", "airflow": "medium"},
            actor_side="partner",
            now_iso=now_iso,
        )
        self.assertEqual(code, 200, body)
        self.assertEqual(body["status"], "applied")

    def prep_desk(self, now_iso: str = T0) -> None:
        """Make room on the desk and lay her own paper supply out (a real act)."""

        receipt = engine.compose_open_act(
            self.root,
            {
                "intent_cn": "收拾书桌：把画笔和杯子挪开，放一叠裁纸草稿",
                "steps": [
                    {"op": "PLACE_OR_MOVE", "object_id": "pen_01", "target_parent_id": "home_staging_corner"},
                    {"op": "PLACE_OR_MOVE", "object_id": "pen_02", "target_parent_id": "home_staging_corner"},
                    {"op": "PLACE_OR_MOVE", "object_id": "ceramic_cup_01", "target_parent_id": "kitchen_counter"},
                    {
                        "op": "INTRODUCE_ITEM",
                        "object_id": "paper_stock_01",
                        "label_cn": "一叠裁纸草稿",
                        "item_kind": "paper",
                        "paper_like": True,
                        "material_units": 2,
                        "target_parent_id": "home_desk",
                    },
                ],
            },
            actor_side="subject",
            now_iso=now_iso,
        )
        self.assertEqual(receipt["status"], "applied")
        self.assertEqual(receipt["steps_applied"], 4)

    def prep_bag(self, now_iso: str = T0) -> None:
        """A real 出门准备 (Ch.39 §六): pack her own canvas bag at home.

        Only a bag she really took out may be used at the corner, so a positive
        borrow has to prepare one.  ``PACK_FOR_OUTING`` is the existing home entry
        that materialises the preset carrier at the right place (the entry door).
        """

        receipt = engine.compose_open_act(
            self.root,
            {
                "intent_cn": "出门前把参考画纸收进帆布挎包，背上包",
                "steps": [{
                    "op": "PACK_FOR_OUTING",
                    "carrier_id": "canvas_bag",
                    "item_ids": ["sketch_sheet_01"],
                }],
            },
            actor_side="subject",
            now_iso=now_iso,
        )
        self.assertEqual(receipt["step_results"][0]["status"], "packed", receipt)

    # -- production entry points --------------------------------------------
    def collect(self, now_iso: str) -> dict:
        return bridge.collect_v02_v03_loop_candidates(self.root, now_iso=now_iso)

    def find_ref(self, collected: dict, prefix: str) -> str | None:
        for desc in collected.get("descriptors", {}).values():
            ref = str(desc.get("source_ref") or "")
            if ref.startswith(prefix):
                return ref
        return None

    def event(self, collected: dict, source_ref: str, *, decision_id: str, now_iso: str) -> dict:
        event = bridge.v02_v03_round_event_for_selected_candidate(
            collected, source_ref, now_iso=now_iso, decision_id=decision_id
        )
        self.assertIsNotNone(event, f"no event for {source_ref!r}")
        return event

    def settle(self, event: dict, now_iso: str) -> dict:
        return bridge.settle_v02_v03_round_consequences(self.root, event, now_iso=now_iso)

    def take(self, collected: dict, prefix: str, *, decision_id: str, now_iso: str) -> dict:
        ref = self.find_ref(collected, prefix)
        self.assertIsNotNone(ref, f"no candidate for {prefix!r}")
        return self.settle(self.event(collected, ref, decision_id=decision_id, now_iso=now_iso), now_iso)

    # -- owner reads (rebuilt each stage) -----------------------------------
    def shelf_items(self, now_iso: str) -> dict:
        proj = v04.project_v04_neighborhood(
            self.root, has_subject_capability=True, now_iso=now_iso
        )
        return proj["data"]["public_life"]["shared_shelf"]["items_by_id"]

    def journey(self) -> dict:
        return v04.project_v04_neighborhood(
            self.root, has_subject_capability=True, now_iso=T0
        )["data"]["journey"]

    def objects(self, now_iso: str) -> dict:
        space = engine.read_matter_space_view(self.root, now_iso=now_iso)
        return {row["object_id"]: row for row in space["objects"]}

    def raw_object(self, object_id: str) -> dict:
        return dict(engine._read_state_zero_write(self.root)["matter_objects"][object_id])

    def has_object(self, object_id: str) -> bool:
        return object_id in (engine._read_state_zero_write(self.root).get("matter_objects") or {})

    def phone_walk(
        self, target_place: str, depart_iso: str, arrive_iso: str, *, carry: list[str] | None = None
    ) -> None:
        """A real walk through the product command, with an explicit carry list.

        Used where the daily bridge would otherwise auto-pack her bag -- here we
        control exactly what she takes, to prove that *not* taking it is honest.
        """

        payload: dict = {"action": "start_journey", "target_place": target_place}
        if carry is not None:
            payload["carry_item_ids"] = list(carry)
        code, body = mutate_v04_neighborhood_view(
            self.root, payload, actor_side="subject", now_iso=depart_iso
        )
        self.assertEqual(code, 200, body)
        code, body = mutate_v04_neighborhood_view(
            self.root,
            {"action": "advance_or_turnback_journey", "operation": "advance"},
            actor_side="subject",
            now_iso=arrive_iso,
        )
        self.assertEqual(code, 200, body)
        self.assertEqual(self.journey()["current_place_id"], target_place)

    # -- the real round trip ------------------------------------------------
    def borrow_at_the_corner(self) -> dict:
        """Walk out, arrive, hand over -- all through the daily production doors."""

        walked = self.take(self.collect(T0), "v04_journey_go:", decision_id="demo:go", now_iso=T0)
        self.assertTrue(walked["settled"], walked)
        self.assertEqual(walked["details"]["v04_neighborhood"]["result"]["state"], "in_transit")
        self.assertIsNone(self.journey()["current_place_id"])  # genuinely walking

        arrived = self.take(
            self.collect(T_WALK1), "v04_journey_step:", decision_id="demo:arrive", now_iso=T_WALK1
        )
        self.assertTrue(arrived["settled"], arrived)
        self.assertEqual(self.journey()["current_place_id"], "street_corner")

        return self.take(
            self.collect(T_WALK1), "v08_matter:borrow_loan:paper_ruler",
            decision_id="demo:borrow", now_iso=T_WALK1,
        )

    # -- tests --------------------------------------------------------------
    def test_borrow_bring_home_use_and_return(self) -> None:
        self.init_neighborhood()
        self.prep_desk()
        self.prep_bag()

        # ---- stage 1: from home the shelf is a trip, not a delivery ----
        collected = self.collect(T0)
        shelf = self.shelf_items(T0)
        self.assertEqual(shelf["paper_ruler"]["status"], "on_shelf")
        ruler_label = shelf["paper_ruler"]["name"]
        self.assertIsNone(
            self.find_ref(collected, "v08_matter:borrow_loan:paper_ruler"),
            "the shelf is at the street corner: from home there is no hand-over yet",
        )
        go_ref = self.find_ref(collected, "v04_journey_go:")
        self.assertIsNotNone(go_ref, "a real shelf item must offer a real outing")
        go_desc = next(d for d in collected["descriptors"].values() if d["source_ref"] == go_ref)
        self.assertTrue(go_desc["requires_outing"], "going to the shelf is a real outing")
        self.assertEqual(go_desc["v04_action"], "start_journey")
        self.assertEqual(go_desc["v04_payload"]["target_place"], "street_corner")

        walked = self.settle(
            self.event(collected, go_ref, decision_id="demo:go", now_iso=T0), T0
        )
        self.assertTrue(walked["settled"], walked)
        self.assertEqual(walked["llm_calls"], 0)
        self.assertEqual(self.journey()["state"], "in_transit")
        self.assertIsNone(self.journey()["current_place_id"])
        self.log.append("[出门] home -> street_corner，途中 location=None")

        # Mid-walk nobody may hand anything over: the shelf is still ahead.
        with self.assertRaises(engine.V08MatterError) as mid:
            engine.compose_open_act(
                self.root,
                {"intent_cn": "路上就把尺子借来", "steps": [{
                    "op": "BORROW_NEIGHBORHOOD_ITEM",
                    "source_ring": "shared_shelf",
                    "neighborhood_item_id": "paper_ruler",
                }]},
                actor_side="subject",
                now_iso="2026-11-16T09:03:00+08:00",
            )
        self.assertEqual(mid.exception.reason_code, "NOT_AT_LENDER")

        arrived = self.take(
            self.collect(T_WALK1), "v04_journey_step:",
            decision_id="demo:arrive", now_iso=T_WALK1,
        )
        self.assertTrue(arrived["settled"], arrived)
        self.assertEqual(self.journey()["current_place_id"], "street_corner")

        # ---- stage 2: standing at the shelf, the loan changes hands ----
        collected = self.collect(T_WALK1)
        borrow_ref = self.find_ref(collected, "v08_matter:borrow_loan:paper_ruler")
        self.assertIsNotNone(borrow_ref, "at the corner the loan is offered")
        borrow_desc = next(
            d for d in collected["descriptors"].values() if d["source_ref"] == borrow_ref
        )
        step = borrow_desc["open_act_payload"]["steps"][0]
        self.assertEqual(step["op"], "BORROW_NEIGHBORHOOD_ITEM")
        self.assertEqual(step["neighborhood_item_id"], "paper_ruler")  # from real state
        self.assertEqual(step["source_ring"], "shared_shelf")

        borrowed = self.settle(
            self.event(collected, borrow_ref, decision_id="demo:borrow", now_iso=T_WALK1),
            T_WALK1,
        )
        self.assertTrue(borrowed["settled"], borrowed)
        self.assertEqual(borrowed["status"], "APPLIED")
        borrow_step = borrowed["details"]["v08_matter_act"]["step_results"][0]
        self.assertEqual(borrow_step["handover_place_id"], "street_corner")
        self.assertEqual(borrow_step["subject_place_id"], "street_corner")

        # Rebuild: re-read the owners from disk, not from the settlement dict.
        shelf1 = self.shelf_items(T_WALK1)
        self.assertEqual(shelf1["paper_ruler"]["status"], "borrowed")
        self.assertEqual(shelf1["paper_ruler"]["holder"], "subject")
        home = self.objects(T_WALK1)[OID]
        # It came to her hand, not to the home desk: she is still at the corner.
        self.assertEqual(home["parent_id"], "canvas_bag")
        self.assertEqual(home["effective_place_id"], "street_corner")
        self.assertTrue(home["carried_on_journey"])
        self.assertEqual(home["loan_meta"]["loan_status"], "borrowed")
        self.assertEqual(home["label_cn"], ruler_label)
        self.log.append(
            f"[借] {OID}「{home['label_cn']}」 lender@{shelf1['paper_ruler'].get('place_id')} "
            f"-> 帆布包@{home['effective_place_id']}, loan=borrowed"
        )

        # The one lender item is now in custody: its borrow cue disappears, and the
        # old v04-only return errand is withheld (matter door owns the return).
        after = self.collect(T_WALK1)
        self.assertIsNone(self.find_ref(after, "v08_matter:borrow_loan:paper_ruler"))
        self.assertNotIn(
            "v04_errand_return:paper_ruler",
            {d["source_ref"] for d in after["descriptors"].values()},
        )

        # ---- stage 3: carry it home through a real in-transit segment ----
        homebound = self.collect(T_BACK)
        go_home_ref = self.find_ref(homebound, "v04_journey_go:")
        self.assertEqual(go_home_ref, "v04_journey_go:home")
        go_home = next(
            d for d in homebound["descriptors"].values() if d["source_ref"] == go_home_ref
        )
        self.assertEqual(go_home["v04_payload"]["carry_item_ids"], [OID])
        left = self.settle(
            self.event(homebound, go_home_ref, decision_id="demo:back", now_iso=T_BACK), T_BACK
        )
        self.assertTrue(left["settled"], left)

        # Rebuild mid-walk: same object, same unfinished trip, no teleport home.
        mid_journey = self.journey()
        self.assertEqual(mid_journey["state"], "in_transit")
        self.assertIsNone(mid_journey["current_place_id"])
        carrying = self.objects(T_BACK)[OID]
        self.assertEqual(carrying["effective_place_id"], "in_transit")
        self.assertTrue(carrying["carried_on_journey"])
        self.assertEqual(carrying["object_id"], OID)

        # Mid-walk the home desk is simply not reachable -- named, zero writes.
        with self.assertRaises(engine.V08MatterError) as away:
            engine.compose_open_act(
                self.root,
                {"intent_cn": "路上顺手裁一下桌上的纸", "steps": [{
                    "op": "SPLIT_MATERIAL",
                    "object_id": "paper_stock_01",
                    "take_units": 1,
                    "output_label_cn": "裁下的一小块纸料",
                }]},
                actor_side="subject",
                now_iso="2026-11-16T09:16:00+08:00",
            )
        self.assertEqual(away.exception.reason_code, "SUBJECT_NOT_PRESENT")
        self.assertEqual(self.raw_object("paper_stock_01")["material_units"], 2)
        self.log.append("[途中] journey=in_transit, 尺子在帆布包里, 桌上纸料够不着（零写入）")

        arrived_home = self.take(
            self.collect(T_HOME), "v04_journey_step:",
            decision_id="demo:home", now_iso=T_HOME,
        )
        self.assertTrue(arrived_home["settled"], arrived_home)
        self.assertEqual(self.journey()["current_place_id"], "home")

        # ---- stage 4: at home, use it on a real-result activity ----
        collected2 = self.collect(T_USE)
        use_ref = self.find_ref(collected2, "v08_matter:craft_with_tool:")
        self.assertIsNotNone(use_ref, "the borrowed cutter beside her paper must reach the desk")
        use_desc = next(
            d for d in collected2["descriptors"].values() if d["source_ref"] == use_ref
        )
        use_steps = use_desc["open_act_payload"]["steps"]
        self.assertEqual([s["op"] for s in use_steps], ["PLACE_OR_MOVE", "SPLIT_MATERIAL"])
        self.assertEqual(use_steps[0]["object_id"], OID)         # it first leaves the bag
        self.assertEqual(use_steps[0]["target_parent_id"], "home_desk")
        self.assertEqual(use_steps[1]["helper_object_id"], OID)  # the actual borrowed thing
        self.assertIn(ruler_label, use_desc["title_hint"])       # real name, never hard-coded

        units_before = self.raw_object("paper_stock_01")["material_units"]
        used = self.settle(
            self.event(collected2, use_ref, decision_id="demo:use", now_iso=T_USE), T_USE
        )
        self.assertTrue(used["settled"], used)
        step_results = used["details"]["v08_matter_act"]["step_results"]
        split_result = step_results[1]
        self.assertEqual(split_result["op"], "SPLIT_MATERIAL")
        self.assertEqual(split_result["helper_object_id"], OID)
        self.assertEqual(split_result["cut_with_label_cn"], ruler_label)
        self.assertEqual(split_result["conserved_total_units"], units_before)

        # Rebuild again: the cut piece is real, the source dropped by exactly one
        # unit, and the borrowed tool itself is untouched (not consumed, no wear).
        out_id = split_result["output_object_id"]
        out_raw = self.raw_object(out_id)
        self.assertEqual(out_raw["cut_with_id"], OID)
        self.assertEqual(out_raw["cut_with_label_cn"], ruler_label)
        self.assertEqual(self.raw_object("paper_stock_01")["material_units"], units_before - 1)
        tool = self.raw_object(OID)
        self.assertEqual(tool["material_units"], 1)
        self.assertFalse(tool.get("consumed"))
        self.assertFalse(tool.get("discarded"))
        self.assertEqual(tool["loan_meta"]["loan_status"], "borrowed")  # still due back
        self.assertEqual(self.objects(T_USE)[OID]["parent_id"], "home_desk")
        self.assertNotIn("cut_with_id", self.raw_object("paper_stock_01"))
        self.log.append(
            f"[用] {out_id}「{out_raw['label_cn']}」 cut_with={OID}「{ruler_label}」 "
            f"@home_desk, stock {units_before}->{units_before - 1} units"
        )

        # ---- stage 5: carry it back; only the corner ends the loan ----
        collected3 = self.collect(T_RETURN)
        self.assertEqual(
            self.find_ref(collected3, "v08_matter:return_loan:"), None,
            "from home the due loan is an outing first, not a hand-over",
        )
        back_ref = self.find_ref(collected3, "v04_journey_go:street_corner")
        self.assertEqual(back_ref, "v04_journey_go:street_corner")
        back_desc = next(
            d for d in collected3["descriptors"].values() if d["source_ref"] == back_ref
        )
        self.assertEqual(back_desc["v04_payload"]["carry_item_ids"], [OID])

        # A return from home is a named refusal and loses nothing.
        with self.assertRaises(engine.V08MatterError) as early:
            engine.compose_open_act(
                self.root,
                {"intent_cn": "在家直接还回去", "steps": [{
                    "op": "RETURN_BORROWED_ITEM", "object_id": OID,
                }]},
                actor_side="subject",
                now_iso=T_RETURN,
            )
        self.assertEqual(early.exception.reason_code, "NOT_AT_LENDER")
        self.assertEqual(self.raw_object(OID)["loan_meta"]["loan_status"], "borrowed")

        # Dedup: the same loan is not offered as an old v04 errand while mirrored.
        self.assertNotIn(
            "v04_errand_return:paper_ruler",
            {d["source_ref"] for d in collected3["descriptors"].values()},
        )

        walking_back = self.settle(
            self.event(collected3, back_ref, decision_id="demo:return-go", now_iso=T_RETURN),
            T_RETURN,
        )
        self.assertTrue(walking_back["settled"], walking_back)
        self.assertIsNone(self.journey()["current_place_id"])
        self.assertEqual(self.objects(T_RETURN)[OID]["effective_place_id"], "in_transit")

        # Mid-walk it may not go back on the shelf early.
        with self.assertRaises(engine.V08MatterError) as early_mid:
            engine.compose_open_act(
                self.root,
                {"intent_cn": "路上就看到架子了，先放回去", "steps": [{
                    "op": "RETURN_BORROWED_ITEM", "object_id": OID,
                }]},
                actor_side="subject",
                now_iso="2026-11-18T05:02:00+08:00",
            )
        self.assertEqual(early_mid.exception.reason_code, "NOT_AT_LENDER")
        self.assertEqual(self.shelf_items("2026-11-18T05:02:00+08:00")["paper_ruler"]["status"], "borrowed")

        arrived_back = self.take(
            self.collect(T_RETURN_AT), "v04_journey_step:",
            decision_id="demo:return-arrive", now_iso=T_RETURN_AT,
        )
        self.assertTrue(arrived_back["settled"], arrived_back)
        self.assertEqual(self.journey()["current_place_id"], "street_corner")

        collected4 = self.collect(T_RETURN_AT)
        self.assertEqual(
            self.find_ref(collected4, "v08_matter:return_loan:"),
            f"v08_matter:return_loan:{OID}",
        )
        returned = self.take(
            collected4, "v08_matter:return_loan:",
            decision_id="demo:return", now_iso=T_RETURN_AT,
        )
        self.assertTrue(returned["settled"], returned)
        ret_step = returned["details"]["v08_matter_act"]["step_results"][0]
        self.assertEqual(ret_step["op"], "RETURN_BORROWED_ITEM")
        self.assertEqual(ret_step["loan_status"], "returned_received")
        self.assertEqual(ret_step["handover_place_id"], "street_corner")

        # Rebuild a final time: both custody records agree, physical custody left home.
        shelf3 = self.shelf_items(T_RETURN_AT)
        self.assertEqual(shelf3["paper_ruler"]["status"], "on_shelf")
        self.assertEqual(len(shelf3), 2)  # nothing copied, nothing lost
        raw = self.raw_object(OID)
        self.assertTrue(raw["returned_out"])
        self.assertIsNone(raw["parent_id"])
        self.assertEqual(raw["loan_meta"]["loan_status"], "returned_received")
        self.assertNotIn(OID, self.objects(T_RETURN_AT))  # gone from the active home space
        self.log.append(
            f"[还] {OID} 在街角交还 -> shared_shelf(on_shelf), mirror returned_out"
        )

        for line in self.log:
            print(line)

    def test_identical_replay_never_duplicates(self) -> None:
        self.init_neighborhood()
        self.prep_desk()
        self.prep_bag()
        borrow_ev_bundle = self.borrow_at_the_corner()
        self.assertTrue(borrow_ev_bundle["settled"], borrow_ev_bundle)

        homebound = self.collect(T_BACK)
        go_home_ref = self.find_ref(homebound, "v04_journey_go:")
        self.settle(
            self.event(homebound, go_home_ref, decision_id="replay:back", now_iso=T_BACK), T_BACK
        )
        self.take(
            self.collect(T_HOME), "v04_journey_step:",
            decision_id="replay:home", now_iso=T_HOME,
        )

        collected2 = self.collect(T_USE)
        use_ref = self.find_ref(collected2, "v08_matter:craft_with_tool:")
        use_ev = self.event(collected2, use_ref, decision_id="replay:use", now_iso=T_USE)
        self.settle(use_ev, T_USE)
        object_count = len(engine._read_state_zero_write(self.root)["matter_objects"])

        # Replay the exact same events: no second mirror, no second cut piece.
        again_use = self.settle(use_ev, T_USE)
        self.assertTrue(again_use["settled"], again_use)
        self.assertEqual(
            len(engine._read_state_zero_write(self.root)["matter_objects"]), object_count
        )
        self.assertEqual(len(self.shelf_items(T_USE)), 2)
        self.assertEqual(self.raw_object("paper_stock_01")["material_units"], 1)

        # Re-walking out and re-borrowing the same lender item is refused, not copied.
        self.take(
            self.collect(T_RETURN), "v04_journey_go:",
            decision_id="replay:return-go", now_iso=T_RETURN,
        )
        self.take(
            self.collect(T_RETURN_AT), "v04_journey_step:",
            decision_id="replay:return-arrive", now_iso=T_RETURN_AT,
        )
        at_corner = self.collect(T_RETURN_AT)
        self.assertIsNone(
            self.find_ref(at_corner, "v08_matter:borrow_loan:paper_ruler"),
            "a live loan never offers itself for borrowing again",
        )
        ret_ref = self.find_ref(at_corner, "v08_matter:return_loan:")
        ret_ev = self.event(at_corner, ret_ref, decision_id="replay:return", now_iso=T_RETURN_AT)
        self.settle(ret_ev, T_RETURN_AT)
        again_return = self.settle(ret_ev, T_RETURN_AT)
        self.assertTrue(again_return["settled"], again_return)
        self.assertEqual(self.shelf_items(T_RETURN_AT)["paper_ruler"]["status"], "on_shelf")
        self.assertEqual(len(self.shelf_items(T_RETURN_AT)), 2)
        self.assertEqual(
            len(engine._read_state_zero_write(self.root)["matter_objects"]), object_count
        )

    def test_stale_v04_return_routes_through_matter_and_legacy_falls_back(self) -> None:
        # (a) A stale v0.4 return event while the home mirror is still out: both
        #     custody records move together, and both slices are reported.  The
        #     hand-over still needs her at the shelf, so she walks there first.
        self.init_neighborhood()
        walk_out = self.take(self.collect(T0), "v04_journey_go:", decision_id="stale:go", now_iso=T0)
        self.assertTrue(walk_out["settled"], walk_out)
        self.take(
            self.collect(T_WALK1), "v04_journey_step:",
            decision_id="stale:arrive", now_iso=T_WALK1,
        )
        engine.compose_open_act(
            self.root,
            {
                "intent_cn": "在共享架把尺子借到手上",
                "steps": [{
                    "op": "BORROW_NEIGHBORHOOD_ITEM",
                    "source_ring": "shared_shelf",
                    "neighborhood_item_id": "paper_ruler",
                    "loan_hours": 48,
                }],
            },
            actor_side="subject",
            now_iso=T_WALK1,
        )
        stale = {
            "actor_side": "life_resident",
            "effect_state": "APPLIED",
            "action_kind": "RETURN_NEIGHBORHOOD_LOAN",
            "v04_action": "shared_shelf_loan",
            "v04_payload": {"operation": "return", "item_id": "paper_ruler"},
            "source_ref": "v04_errand_return:paper_ruler",
            "receipt_ref": "test:stale-return",
            "operation_key": "test_stale_return",
        }
        routed = self.settle(stale, T_WALK1)
        self.assertTrue(routed["settled"], routed)
        self.assertIn("v04_neighborhood", routed["slices_updated"])
        self.assertIn("world.v08_matter_space", routed["slices_updated"])
        self.assertEqual(
            routed["details"]["v04_neighborhood"]["routed_via"], "v08_matter"
        )
        self.assertEqual(self.shelf_items(T_WALK1)["paper_ruler"]["status"], "on_shelf")
        self.assertTrue(self.raw_object(OID)["returned_out"])

        # (b) A legacy loan made through the old v0.4-only path (no home mirror)
        #     still returns through the historical v0.4 route, and its section-6
        #     errand candidate is the one on offer (no mirror to dedup against).
        legacy_root = Path(tempfile.mkdtemp(prefix="v08-daily-legacy-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(legacy_root, ignore_errors=True))
        (legacy_root / "phone").mkdir()
        (legacy_root / "world").mkdir()
        code, body = mutate_v04_neighborhood_view(
            legacy_root,
            {"action": "shared_shelf_loan", "item_id": "paper_ruler", "operation": "borrow"},
            actor_side="subject",
            now_iso=T0,
        )
        self.assertEqual(code, 200, body)
        legacy_collected = bridge.collect_v02_v03_loop_candidates(legacy_root, now_iso=T0)
        legacy_refs = {d["source_ref"] for d in legacy_collected["descriptors"].values()}
        self.assertIn("v04_errand_return:paper_ruler", legacy_refs)  # legacy candidate survives
        self.assertNotIn("v08_matter:borrow_loan:paper_ruler", legacy_refs)  # already borrowed
        legacy_ev = bridge.v02_v03_round_event_for_selected_candidate(
            legacy_collected, "v04_errand_return:paper_ruler", now_iso=T0, decision_id="legacy:return"
        )
        legacy_ret = bridge.settle_v02_v03_round_consequences(legacy_root, legacy_ev, now_iso=T0)
        self.assertTrue(legacy_ret["settled"], legacy_ret)
        self.assertIn("v04_neighborhood", legacy_ret["slices_updated"])
        # No matter mirror was ever created on the legacy path.
        self.assertNotIn(
            OID,
            engine._read_state_zero_write(legacy_root).get("matter_objects") or {},
        )

    def test_tool_must_be_at_hand_and_plain_split_still_works(self) -> None:
        self.init_neighborhood()
        # Paper stock out in the staging corner, but the only tool (pen_01) is left
        # far away in the kitchen -- so it is genuinely *not* beside the material.
        engine.compose_open_act(
            self.root,
            {
                "intent_cn": "把画笔放到厨房，暂放角放一叠纸",
                "steps": [
                    {"op": "PLACE_OR_MOVE", "object_id": "pen_01", "target_parent_id": "kitchen_counter"},
                    {
                        "op": "INTRODUCE_ITEM",
                        "object_id": "paper_stock_01",
                        "label_cn": "一叠裁纸草稿",
                        "item_kind": "paper",
                        "paper_like": True,
                        "material_units": 3,
                        "target_parent_id": "home_staging_corner",
                    },
                ],
            },
            actor_side="subject",
            now_iso=T0,
        )
        # A tool that is not beside the material is a named, zero-write refusal.
        with self.assertRaises(engine.V08MatterError) as ctx:
            engine.compose_open_act(
                self.root,
                {
                    "intent_cn": "用一支不在手边的笔画",
                    "steps": [{
                        "op": "SPLIT_MATERIAL",
                        "object_id": "paper_stock_01",
                        "take_units": 1,
                        "output_label_cn": "裁下的一小块纸料",
                        "helper_object_id": "pen_01",  # actually at kitchen_counter
                    }],
                },
                actor_side="subject",
                now_iso=T0,
            )
        self.assertEqual(ctx.exception.reason_code, "TOOL_NOT_AT_HAND")
        self.assertEqual(self.raw_object("paper_stock_01")["material_units"], 3)  # nothing changed

        # A plain split with no tool still works exactly as before.
        plain = engine.compose_open_act(
            self.root,
            {
                "intent_cn": "徒手从纸料上裁下一小块",
                "steps": [{
                    "op": "SPLIT_MATERIAL",
                    "object_id": "paper_stock_01",
                    "take_units": 1,
                    "output_label_cn": "裁下的一小块纸料",
                }],
            },
            actor_side="subject",
            now_iso=T0,
        )
        self.assertEqual(plain["status"], "applied")
        self.assertNotIn("helper_object_id", plain["step_results"][0])
        self.assertEqual(self.raw_object("paper_stock_01")["material_units"], 2)

    def test_borrowed_thing_only_cuts_when_it_really_can(self) -> None:
        self.init_neighborhood()
        self.prep_desk()
        self.prep_bag()
        self.borrow_at_the_corner()
        # She walks the clips home instead of the ruler.
        self.take(
            self.collect(T_WALK1), "v08_matter:borrow_loan:craft_clips",
            decision_id="use:clips", now_iso=T_WALK1,
        )
        self.take(
            self.collect(T_BACK), "v04_journey_go:", decision_id="use:back", now_iso=T_BACK
        )
        self.take(
            self.collect(T_HOME), "v04_journey_step:", decision_id="use:home", now_iso=T_HOME
        )
        # The borrowed ruler is a cutting edge, the borrowed clips are not: only
        # the ruler may lend a hand with the paper.
        collected = self.collect(T_USE)
        use_ref = self.find_ref(collected, "v08_matter:craft_with_tool:")
        self.assertEqual(use_ref, f"v08_matter:craft_with_tool:paper_stock_01:{OID}")

        with self.assertRaises(engine.V08MatterError) as wrong:
            engine.compose_open_act(
                self.root,
                {"intent_cn": "拿固定夹裁纸", "steps": [{
                    "op": "SPLIT_MATERIAL",
                    "object_id": "paper_stock_01",
                    "take_units": 1,
                    "output_label_cn": "裁下的一小块纸料",
                    "helper_object_id": "nb_shared_shelf_craft_clips",
                }]},
                actor_side="subject",
                now_iso=T_USE,
            )
        self.assertEqual(wrong.exception.reason_code, "TOOL_NOT_AT_HAND")
        self.assertEqual(self.raw_object("paper_stock_01")["material_units"], 2)

    def test_sick_woman_is_not_sent_out_to_borrow(self) -> None:
        self.init_neighborhood()
        # A real acute-illness ecology: blocks_strenuous_outing is on.
        (self.root / "phone" / "v03_ecology.json").write_text(
            json.dumps({
                "schema": "v03.ecology.bridge.v1",
                "schema_version": 1,
                "revision": 1,
                "illness": {
                    "phase": "acute_illness",
                    "severity": 0.6,
                    "strain_load": 0.5,
                    "rest_active": False,
                },
            }),
            encoding="utf8",
        )
        collected = self.collect(T0)
        filtered = collected["gating"]["filtered_candidates"]
        blocked = [
            row for row in filtered
            if str(row.get("source_ref", "")).startswith("v04_journey_go:")
        ]
        self.assertTrue(blocked, "the shelf outing must be gated while acutely ill")
        self.assertTrue(all(
            row["reason_code"] == "ILLNESS_BLOCKS_STRENUOUS_OUTING" for row in blocked
        ))
        self.assertIsNone(
            self.find_ref(collected, "v08_matter:borrow_loan:"),
            "no hand-over is offered without the walk that reaches it",
        )

    # -- 出门准备与忘带: no bag is not the same as a bag -------------------
    def test_go_out_empty_handed_still_walks_and_borrows_in_hand(self) -> None:
        """With no bag ever made, she still walks out and carries the loan in hand.

        This is the honest "didn't prepare a bag" case: nothing is materialised,
        the borrowed ruler is held in her hand (not in a conjured bag), and the
        same real object is carried home, used, and carried back to return.
        """

        self.init_neighborhood()
        self.prep_desk()
        self.assertFalse(self.has_object("canvas_bag"), "no bag was ever prepared")

        # She really walks out -- empty-handed is a legal outing, not a refusal.
        collected0 = self.collect(T0)
        go_ref = self.find_ref(collected0, "v04_journey_go:")
        self.assertIsNotNone(go_ref, "a real shelf item still offers a real outing")
        go_desc = next(d for d in collected0["descriptors"].values() if d["source_ref"] == go_ref)
        self.assertNotIn("carry_item_ids", go_desc["v04_payload"])  # nothing to carry
        walked = self.settle(
            self.event(collected0, go_ref, decision_id="hb:go", now_iso=T0), T0
        )
        self.assertTrue(walked["settled"], walked)
        self.take(self.collect(T_WALK1), "v04_journey_step:", decision_id="hb:arr", now_iso=T_WALK1)
        self.assertEqual(self.journey()["current_place_id"], "street_corner")

        # The bridge offers the borrow without naming any carrier: she holds it.
        borrow_ref = self.find_ref(self.collect(T_WALK1), "v08_matter:borrow_loan:paper_ruler")
        borrow_desc = next(
            d for d in self.collect(T_WALK1)["descriptors"].values() if d["source_ref"] == borrow_ref
        )
        self.assertNotIn("carry_carrier_id", borrow_desc["open_act_payload"]["steps"][0])

        borrowed = self.take(self.collect(T_WALK1), "v08_matter:borrow_loan:paper_ruler",
                             decision_id="hb:borrow", now_iso=T_WALK1)
        step = borrowed["details"]["v08_matter_act"]["step_results"][0]
        self.assertEqual(step["carried_in"], "hand")
        self.assertIsNone(step["carried_via"])
        self.assertFalse(step["carrier_created"], "borrow never conjures a bag")
        self.assertFalse(self.has_object("canvas_bag"))
        held = self.objects(T_WALK1)[OID]
        self.assertEqual(held["held_by"], "subject")
        self.assertNotIn(held["parent_id"], engine.OUTING_CARRIER_DEFAULTS)  # not in a bag
        self.assertTrue(held["carried_on_journey"])
        self.assertEqual(self.shelf_items(T_WALK1)["paper_ruler"]["status"], "borrowed")
        self.log.append("[空手借] 没带包，尺子拿在手上（无凭空造包）")

        # Carry it home in hand, cut with it (lay it down first), carry it back.
        self.take(self.collect(T_BACK), "v04_journey_go:", decision_id="hb:back", now_iso=T_BACK)
        self.take(self.collect(T_HOME), "v04_journey_step:", decision_id="hb:home", now_iso=T_HOME)
        collected = self.collect(T_USE)
        use_ref = self.find_ref(collected, "v08_matter:craft_with_tool:")
        self.assertEqual(use_ref, f"v08_matter:craft_with_tool:paper_stock_01:{OID}")
        use_desc = next(d for d in collected["descriptors"].values() if d["source_ref"] == use_ref)
        self.assertEqual(
            [s["op"] for s in use_desc["open_act_payload"]["steps"]],
            ["PLACE_OR_MOVE", "SPLIT_MATERIAL"],
        )
        used = self.settle(self.event(collected, use_ref, decision_id="hb:use", now_iso=T_USE), T_USE)
        self.assertTrue(used["settled"], used)
        self.assertEqual(self.objects(T_USE)[OID]["parent_id"], "home_desk")

        self.take(self.collect(T_RETURN), "v04_journey_go:street_corner",
                  decision_id="hb:rgo", now_iso=T_RETURN)
        self.take(self.collect(T_RETURN_AT), "v04_journey_step:",
                  decision_id="hb:rarr", now_iso=T_RETURN_AT)
        returned = self.take(self.collect(T_RETURN_AT), "v08_matter:return_loan:",
                             decision_id="hb:ret", now_iso=T_RETURN_AT)
        self.assertTrue(returned["settled"], returned)
        self.assertEqual(self.shelf_items(T_RETURN_AT)["paper_ruler"]["status"], "on_shelf")
        self.assertTrue(self.raw_object(OID)["returned_out"])

    def test_bag_left_at_home_is_refused_and_never_conscripted(self) -> None:
        """A bag sitting at home is not a bag in her hand at the corner.

        Naming it from the corner is a named refusal: the loan does not move (no
        copy, no stock deduction) and the far bag stays exactly where it was.
        This holds for a direct matter-door call, so no caller can bypass it.
        """

        self.init_neighborhood()
        self.prep_desk()
        self.prep_bag()  # canvas_bag now genuinely exists at the entry door (home)
        self.assertEqual(self.raw_object("canvas_bag")["parent_id"], "entry_door")

        # She deliberately walks out WITHOUT it (the phone door allows an empty carry).
        self.phone_walk("street_corner", T0, T_WALK1, carry=[])

        with self.assertRaises(engine.V08MatterError) as ctx:
            engine.compose_open_act(
                self.root,
                {"intent_cn": "把尺子收进落在家里的帆布包", "steps": [{
                    "op": "BORROW_NEIGHBORHOOD_ITEM",
                    "source_ring": "shared_shelf",
                    "neighborhood_item_id": "paper_ruler",
                    "carry_carrier_id": "canvas_bag",
                }]},
                actor_side="subject",
                now_iso=T_WALK1,
            )
        self.assertEqual(ctx.exception.reason_code, "CARRIER_NOT_WITH_SUBJECT")
        self.assertEqual(ctx.exception.status_code, 409)
        # Refusal copies nothing and deducts nothing.
        self.assertEqual(self.shelf_items(T_WALK1)["paper_ruler"]["status"], "on_shelf")
        self.assertFalse(self.has_object(OID))
        # The far bag never moved.
        self.assertEqual(self.raw_object("canvas_bag")["parent_id"], "entry_door")
        self.assertFalse(self.objects(T_WALK1)["canvas_bag"]["carried_on_journey"])

    def test_brought_non_default_container_receives_the_loan(self) -> None:
        """Any real carried container is used -- not a hard-coded single bag."""

        self.init_neighborhood()
        self.prep_desk()
        intro = engine.compose_open_act(
            self.root,
            {"intent_cn": "把藤编提篮放到顺手暂放角", "steps": [{
                "op": "INTRODUCE_ITEM",
                "object_id": "straw_basket",
                "label_cn": "藤编提篮",
                "item_kind": "everyday",
                "capacity_slots": 4,
                "target_parent_id": "home_staging_corner",
            }]},
            actor_side="subject",
            now_iso=T0,
        )
        self.assertEqual(intro["status"], "applied")
        self.assertFalse(self.has_object("canvas_bag"), "no canvas_bag involved at all")

        # She genuinely carries the basket out and borrows into it at the corner.
        self.phone_walk("street_corner", T0, T_WALK1, carry=["straw_basket"])
        borrowed = self.take(self.collect(T_WALK1), "v08_matter:borrow_loan:paper_ruler",
                             decision_id="nb:borrow", now_iso=T_WALK1)
        step = borrowed["details"]["v08_matter_act"]["step_results"][0]
        self.assertEqual(step["carried_via"], "straw_basket")
        self.assertEqual(step["carried_in"], "container")
        self.assertEqual(self.raw_object(OID)["parent_id"], "straw_basket")
        self.assertTrue(self.objects(T_WALK1)[OID]["carried_on_journey"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
