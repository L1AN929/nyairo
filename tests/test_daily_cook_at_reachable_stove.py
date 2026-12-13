#!/usr/bin/env python3
"""Tonight's cooking is offered only at a stove she can really reach.

Continues ``test_daily_choose_ingredients`` with a *real* v0.4 journey (no
hand-written landing point, no injected final state):

* at home two declared raw ingredients in the fridge are two separate,
  selectable cooking opportunities -- one is left as the choice to make later;
* on the road and at the bookshop the daily list no longer advertises the
  flat's fridge as a local meal (the same universal presence fact that already
  stops a remote reach);
* submitting that old home decision from the bookshop consumes nothing, turns
  into no other dish and leaves no finished food or eating memory behind;
* back at a reachable kitchen the cooking choice exists again and both
  ingredients are still real and raw, so she can really cook the one she meant.

Run (WSL): ``python -B -m unittest tests.test_daily_cook_at_reachable_stove -v``.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
for _entry in (
    str(ROOT),
    str(ROOT / "components"),
    str(ROOT / "components" / "life" / "scripts"),
    str(ROOT / "components" / "world" / "scripts"),
    str(ROOT / "components" / "phone"),
    str(ROOT / "tests"),
):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

import v02_v03_daily_loop_bridge as bridge  # noqa: E402
from components.phone.v04_neighborhood_view import mutate_v04_neighborhood_view  # noqa: E402
from components.world.scripts import v08_universal_matter as engine  # noqa: E402

# v0.4 travel takes a real POSIX file lock; native Windows degrades to a shim.
_POSIX_ONLY = unittest.skipIf(
    os.name == "nt", "real v0.4 travel needs POSIX file locks (run under WSL)"
)

T0 = "2026-11-20T09:00:00+08:00"
T_MID_WALK = "2026-11-20T09:07:00+08:00"
T_ARRIVE_STORE = "2026-11-20T09:14:00+08:00"
T_AT_STORE = "2026-11-20T09:20:00+08:00"
T_DEPART_HOME = "2026-11-20T09:30:00+08:00"
T_ARRIVE_HOME = "2026-11-20T09:50:00+08:00"
T_COOK = "2026-11-20T10:00:00+08:00"

PEPPER_ID = "green_pepper_01"
PEPPER_LABEL = "青椒"
TOFU_ID = "tofu_01"
TOFU_LABEL = "嫩豆腐"


class _CookStoveBase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="v08-cook-stove-")
        self.root = Path(self._tmp.name)
        (self.root / "phone").mkdir()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    # -- real object introduction / collection -------------------------------
    def act(self, payload: dict, *, now: str = T0) -> dict:
        return engine.compose_open_act(self.root, payload, now_iso=now)

    def introduce_raw(self, object_id: str, label: str, *, target: str = "home_fridge") -> None:
        receipt = self.act({
            "intent_cn": f"把{label}放进冰箱",
            "steps": [{
                "op": "INTRODUCE_ITEM",
                "object_id": object_id,
                "label_cn": label,
                "item_kind": "ingredient",
                "target_parent_id": target,
                "cook_state": "raw",
                "portions": 1,
                "shelf_life_hours": 48,
            }],
        })
        self.assertEqual(receipt["status"], "applied", receipt)

    def collect(self, *, now: str = T0) -> dict:
        return bridge.collect_v02_v03_loop_candidates(self.root, now_iso=now)

    @staticmethod
    def descriptors(collected: dict) -> list[dict]:
        return [
            dict(desc)
            for desc in (collected.get("descriptors") or {}).values()
            if isinstance(desc, dict)
        ]

    def cook_refs(self, collected: dict) -> list[str]:
        return [
            str(desc.get("source_ref") or "")
            for desc in self.descriptors(collected)
            if str(desc.get("source_ref") or "").startswith("v08_matter:cook")
        ]

    def cook_source(self, collected: dict, source_ref: str) -> str:
        for desc in self.descriptors(collected):
            if desc.get("source_ref") == source_ref:
                steps = desc["open_act_payload"]["steps"]
                sources = list(steps[0].get("source_object_ids") or [])
                self.assertEqual(len(sources), 1, steps)
                return str(sources[0])
        raise AssertionError(f"missing candidate {source_ref!r}")

    def cook_by_source(self, collected: dict) -> dict[str, str]:
        return {
            self.cook_source(collected, ref): ref
            for ref in self.cook_refs(collected)
        }

    def event(self, collected: dict, source_ref: str, *, decision_id: str) -> dict:
        event = bridge.v02_v03_round_event_for_selected_candidate(
            collected, source_ref, decision_id=decision_id
        )
        self.assertIsInstance(event, dict, source_ref)
        return event

    def settle(self, event: dict, *, now: str) -> dict:
        return bridge.settle_v02_v03_round_consequences(self.root, event, now_iso=now)

    # -- real travel path (product commands, not a hand-written journey) -----
    def travel(self, target: str, *, now: str) -> dict:
        code, body = mutate_v04_neighborhood_view(
            self.root,
            {"action": "start_journey", "target_place": target},
            actor_side="subject",
            now_iso=now,
        )
        self.assertEqual(code, 200, json.dumps(body, ensure_ascii=False)[:400])
        return body

    def arrive(self, *, now: str) -> dict:
        code, body = mutate_v04_neighborhood_view(
            self.root,
            {"action": "advance_or_turnback_journey", "operation": "advance"},
            actor_side="subject",
            now_iso=now,
        )
        self.assertEqual(code, 200, json.dumps(body, ensure_ascii=False)[:400])
        return body

    def presence(self) -> dict:
        return engine._subject_presence_zero_write(self.root)

    # -- state reading ------------------------------------------------------
    def state(self) -> dict:
        return engine._read_state_zero_write(self.root)

    def obj(self, object_id: str) -> dict:
        return self.state()["matter_objects"][object_id]

    def foods(self) -> list[dict]:
        return [
            obj
            for obj in self.state()["matter_objects"].values()
            if str(obj.get("item_kind")) == "prepared_food"
        ]


class CookAtReachableStoveTest(_CookStoveBase):
    @_POSIX_ONLY
    def test_01_away_from_home_offers_no_cooking_and_an_old_decision_consumes_nothing(self) -> None:
        self.introduce_raw(PEPPER_ID, PEPPER_LABEL)
        self.introduce_raw(TOFU_ID, TOFU_LABEL)

        # 1. At home both ingredients are real, separately selectable choices.
        home = self.collect()
        by_source = self.cook_by_source(home)
        self.assertEqual(set(by_source), {PEPPER_ID, TOFU_ID}, by_source)
        tofu_ref = by_source[TOFU_ID]
        self.assertTrue(tofu_ref.startswith("v08_matter:cook:"), tofu_ref)

        # The decision to make the tofu is formed at home and left unexecuted.
        old_decision = self.event(home, tofu_ref, decision_id="old-tofu-at-home")
        self.assertEqual(old_decision["action_kind"], "OPEN_MATTER_ACT")
        self.assertEqual(
            old_decision["open_act_payload"]["steps"][0]["source_object_ids"],
            [TOFU_ID],
        )

        # 2. She really leaves.  Mid-walk neither end is reachable.
        self.travel("bookstore", now=T0)
        mid = self.presence()
        self.assertTrue(mid["known"] and mid["in_transit"], mid)
        mid_walk = self.collect(now=T_MID_WALK)
        self.assertEqual(self.cook_refs(mid_walk), [], mid_walk)

        # 3. She arrives at the bookshop for real.
        arrived = self.arrive(now=T_ARRIVE_STORE)
        self.assertEqual(arrived["journey"]["state"], "arrived", arrived)
        self.assertEqual(arrived["journey"]["current_place_id"], "bookstore", arrived)
        here = self.presence()
        self.assertEqual(here["place_id"], "bookstore", here)

        # 4. The daily list no longer advertises the flat's fridge as a local
        #    meal: no cook cue and neither ingredient's name on offer.
        away = self.collect(now=T_AT_STORE)
        self.assertEqual(self.cook_refs(away), [], away)
        away_blob = json.dumps(self.descriptors(away), ensure_ascii=False)
        self.assertNotIn(PEPPER_LABEL, away_blob)
        self.assertNotIn(TOFU_LABEL, away_blob)

        # 5. Submitting that old home decision from the bookshop does nothing:
        #    no ingredient is consumed, no other dish appears, no meal memory.
        refused = self.settle(old_decision, now=T_AT_STORE)
        self.assertEqual(refused["status"], "REFUSED", refused)
        self.assertEqual(refused["reason_code"], "OBJECT_NOT_AT_EXPECTED_SPOT", refused)
        self.assertTrue(refused.get("soft_landed"), refused)
        self.assertEqual(self.foods(), [], "no dish from a distant stove")
        pepper = self.obj(PEPPER_ID)
        tofu = self.obj(TOFU_ID)
        for row, oid in ((pepper, PEPPER_ID), (tofu, TOFU_ID)):
            self.assertFalse(row["consumed"], oid)
            self.assertEqual(row["portions_left"], 1, oid)
            self.assertEqual(row["cook_state"], "raw", oid)
            self.assertEqual(row["parent_id"], "home_fridge", oid)
        self.assertEqual(self.state().get("pending_body_reliefs") or [], [])

        # 6. She really walks home.  Only then does cooking become selectable
        #    again, and both real ingredients are still there.
        self.travel("home", now=T_DEPART_HOME)
        home_again = self.arrive(now=T_ARRIVE_HOME)
        self.assertEqual(home_again["journey"]["state"], "arrived", home_again)
        self.assertEqual(home_again["journey"]["current_place_id"], "home", home_again)
        self.assertFalse(self.presence()["in_transit"], self.presence())

        collected = self.collect(now=T_ARRIVE_HOME)
        by_source_again = self.cook_by_source(collected)
        self.assertEqual(set(by_source_again), {PEPPER_ID, TOFU_ID}, by_source_again)

        # 7. She now really makes the tofu she had chosen; the pepper stays raw.
        cooked = self.settle(
            self.event(collected, by_source_again[TOFU_ID], decision_id="tofu-back-home"),
            now=T_COOK,
        )
        self.assertEqual(cooked["status"], "APPLIED", cooked)
        self.assertEqual(cooked["llm_calls"], 0)
        dishes = self.foods()
        self.assertEqual(len(dishes), 1, dishes)
        self.assertEqual(dishes[0]["made_from_object_ids"], [TOFU_ID])
        self.assertTrue(self.obj(TOFU_ID)["consumed"])
        pepper = self.obj(PEPPER_ID)
        self.assertFalse(pepper["consumed"])
        self.assertEqual(pepper["cook_state"], "raw")
        self.assertEqual(pepper["parent_id"], "home_fridge")
        self.assertEqual(pepper["portions_left"], 1)


class PureMatterCookTest(_CookStoveBase):
    def test_02_no_journey_instance_keeps_the_old_cooking_semantics(self) -> None:
        # A pure matter world never ran a v0.4 journey: there is no place to be
        # away from, so the legacy cooking opportunity is unchanged.
        self.introduce_raw(PEPPER_ID, PEPPER_LABEL)
        self.introduce_raw(TOFU_ID, TOFU_LABEL)
        self.assertFalse(self.presence()["known"], self.presence())

        collected = self.collect()
        by_source = self.cook_by_source(collected)
        self.assertEqual(set(by_source), {PEPPER_ID, TOFU_ID}, by_source)

        settled = self.settle(
            self.event(collected, by_source[TOFU_ID], decision_id="legacy-tofu"),
            now=T0,
        )
        self.assertEqual(settled["status"], "APPLIED", settled)
        self.assertEqual(len(self.foods()), 1)
        self.assertTrue(self.obj(TOFU_ID)["consumed"])


if __name__ == "__main__":
    unittest.main()
