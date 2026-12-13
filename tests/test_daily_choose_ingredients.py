#!/usr/bin/env python3
"""Two real ingredients -> tonight's cooking is an executable open choice.

Drives the real daily bridge and the real ``v08_universal_matter`` physics
engine (0 product-model calls):

* two declared raw ingredients in the fridge produce two separately named
  ``v08_matter:cook:*`` opportunities, one per real object id;
* an ordinary daily selection can name the *second* one, cook exactly that
  ingredient, and leave the first one untouched and still cookable;
* not selecting writes nothing; a bounded number of ingredients never fans
  out into one model call per item;
* a source taken away after the choice is a hard refusal -- never a quiet
  fallback to the other ingredient;
* the finished dish records the real source ids and is not written as eaten;
* a non-ingredient raw-looking object is never promoted to cookable food.

Run: ``python -B -m unittest tests.test_daily_choose_ingredients -v``.
"""

from __future__ import annotations

import copy
import hashlib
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
    str(ROOT / "components" / "world" / "service"),
    str(ROOT / "components" / "phone"),
    str(ROOT / "tests"),
):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

import v02_v03_daily_loop_bridge as bridge  # noqa: E402
from components.world.scripts import v08_universal_matter as engine  # noqa: E402

T0 = "2026-11-16T09:00:00+08:00"
MATTER_SLICE = "world.v08_matter_space"


def _snapshot(root: Path) -> dict[str, tuple[int, int, str]]:
    snap: dict[str, tuple[int, int, str]] = {}
    if not root.exists():
        return snap
    for path in sorted(root.rglob("*")):
        rel = str(path.relative_to(root)).replace("\\", "/")
        stat = path.lstat()
        if path.is_file() and not path.is_symlink():
            snap[rel] = (
                int(stat.st_size),
                int(stat.st_mtime_ns),
                hashlib.sha256(path.read_bytes()).hexdigest(),
            )
        else:
            snap[rel] = (0, int(stat.st_mtime_ns), "dir")
    return snap


class ChooseTonightIngredientsTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="v08-choose-ingredients-")
        self.root = Path(self._tmp.name)
        (self.root / "phone").mkdir()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    # -- real object introduction / collection -------------------------------
    def act(self, payload: dict, *, now: str = T0) -> dict:
        return engine.compose_open_act(self.root, payload, now_iso=now)

    def introduce(
        self, object_id: str, label: str, kind: str, target: str, **extra: Any
    ) -> dict:
        step = {
            "op": "INTRODUCE_ITEM",
            "object_id": object_id,
            "label_cn": label,
            "item_kind": kind,
            "target_parent_id": target,
        }
        step.update(extra)
        return self.act({"intent_cn": f"放入{label}", "steps": [step]})

    def introduce_raw(self, object_id: str, label: str, *, target: str = "home_fridge") -> None:
        receipt = self.introduce(
            object_id, label, "ingredient", target,
            cook_state="raw", portions=1, shelf_life_hours=48,
        )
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

    def matter_refs(self, collected: dict) -> list[str]:
        return [
            str(desc.get("source_ref") or "")
            for desc in self.descriptors(collected)
            if str(desc.get("source_ref") or "").startswith("v08_matter:")
        ]

    def cook_refs(self, collected: dict) -> list[str]:
        return [
            ref for ref in self.matter_refs(collected)
            if ref == "v08_matter:cook" or ref.startswith("v08_matter:cook:")
        ]

    def descriptor(self, collected: dict, source_ref: str) -> dict:
        for desc in self.descriptors(collected):
            if desc.get("source_ref") == source_ref:
                return desc
        raise AssertionError(f"missing candidate {source_ref!r}")

    def cook_source(self, collected: dict, source_ref: str) -> str:
        steps = self.descriptor(collected, source_ref)["open_act_payload"]["steps"]
        sources = list(steps[0].get("source_object_ids") or [])
        self.assertEqual(len(sources), 1, steps)
        return str(sources[0])

    def event(self, collected: dict, source_ref: str, *, decision_id: str) -> dict:
        event = bridge.v02_v03_round_event_for_selected_candidate(
            collected, source_ref, decision_id=decision_id
        )
        self.assertIsInstance(event, dict, source_ref)
        return event

    def settle(self, event: dict, *, now: str = T0) -> dict:
        return bridge.settle_v02_v03_round_consequences(self.root, event, now_iso=now)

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

    # -- tests ---------------------------------------------------------------
    def test_two_ingredients_offer_two_choices_and_choosing_the_second_keeps_the_first(self) -> None:
        self.introduce_raw("green_pepper_01", "青椒")
        self.introduce_raw("tofu_01", "嫩豆腐")

        collected = self.collect()
        refs = self.cook_refs(collected)
        self.assertEqual(len(refs), 2, refs)
        self.assertEqual(len(set(refs)), 2, refs)

        by_source = {self.cook_source(collected, ref): ref for ref in refs}
        self.assertEqual(set(by_source), {"green_pepper_01", "tofu_01"})
        tofu_ref = by_source["tofu_01"]
        self.assertTrue(tofu_ref.startswith("v08_matter:cook:"), tofu_ref)

        # The ordinary daily selection names the second ingredient; it is the
        # second in deterministic order, so this is not a "always take [0]" path.
        tofu_event = self.event(collected, tofu_ref, decision_id="choose-tofu-1")
        self.assertEqual(tofu_event["action_kind"], "OPEN_MATTER_ACT")
        self.assertEqual(
            tofu_event["open_act_payload"]["steps"][0]["source_object_ids"],
            ["tofu_01"],
        )
        cooked = self.settle(tofu_event)
        self.assertEqual(cooked["status"], "APPLIED", cooked)
        self.assertIn(MATTER_SLICE, cooked["slices_updated"])
        self.assertEqual(cooked["llm_calls"], 0)

        foods = self.foods()
        self.assertEqual(len(foods), 1, foods)
        dish = foods[0]
        self.assertEqual(dish["cook_state"], "cooked")
        self.assertEqual(dish["thermal"], "hot")
        self.assertEqual(dish["portions_left"], 2)
        # The dish records where it really came from, and was not eaten.
        self.assertEqual(dish["made_from_object_ids"], ["tofu_01"])
        self.assertFalse(dish.get("consumed"))
        self.assertEqual(self.state().get("pending_body_reliefs"), [])

        tofu = self.obj("tofu_01")
        self.assertTrue(tofu["consumed"])
        self.assertEqual(tofu["portions_left"], 0)
        pepper = self.obj("green_pepper_01")
        self.assertFalse(pepper["consumed"])
        self.assertEqual(pepper["cook_state"], "raw")
        self.assertEqual(pepper["parent_id"], "home_fridge")
        self.assertEqual(pepper["portions_left"], 1)

        # The untouched ingredient is still the next real choice, not silently
        # consumed by the first decision.
        next_collected = self.collect()
        next_refs = self.cook_refs(next_collected)
        self.assertEqual(len(next_refs), 1, next_refs)
        self.assertEqual(self.cook_source(next_collected, next_refs[0]), "green_pepper_01")

    def test_not_choosing_writes_nothing_and_many_ingredients_stay_bounded(self) -> None:
        self.introduce_raw("ing_a", "西葫芦")
        self.introduce_raw("ing_b", "香菇")
        self.introduce_raw("ing_c", "南瓜")

        before = _snapshot(self.root)
        first = self.collect()
        second = self.collect()
        self.assertEqual(_snapshot(self.root), before, "collect must stay zero-write")

        refs = self.cook_refs(first)
        self.assertLessEqual(len(refs), 2, refs)
        self.assertEqual(sorted(refs), sorted(self.cook_refs(second)))
        for ref in refs:
            self.assertTrue(ref.startswith("v08_matter:cook:"), ref)

        selected = bridge.select_deterministic_loop_action(first)
        self.assertEqual(selected["llm_calls"], 0)
        self.assertEqual(self.foods(), [])
        for oid in ("ing_a", "ing_b", "ing_c"):
            row = self.obj(oid)
            self.assertFalse(row["consumed"], oid)
            self.assertEqual(row["cook_state"], "raw", oid)

    def test_selected_ingredient_taken_before_action_never_falls_back_to_the_other(self) -> None:
        self.introduce_raw("ing_a", "番茄")
        self.introduce_raw("ing_b", "生乌冬")

        collected = self.collect()
        by_source = {
            self.cook_source(collected, ref): ref for ref in self.cook_refs(collected)
        }
        stale_b_event = self.event(
            collected, by_source["ing_b"], decision_id="stale-pick-b"
        )

        # Before the stale decision settles, the chosen ingredient is really
        # taken away by another ordinary cooking act (a different Decision).
        first_cook = self.event(collected, by_source["ing_b"], decision_id="first-real-cook-b")
        applied = self.settle(first_cook)
        self.assertEqual(applied["status"], "APPLIED", applied)
        self.assertTrue(self.obj("ing_b")["consumed"])

        refused = self.settle(copy.deepcopy(stale_b_event))
        self.assertEqual(refused["status"], "REFUSED", refused)
        self.assertEqual(refused["reason_code"], "OBJECT_NOT_FOUND", refused)
        self.assertTrue(refused.get("soft_landed"), refused)
        self.assertEqual(refused["optimistic_writes"], 0)
        self.assertEqual(len(self.foods()), 1, "no second dish from a gone ingredient")

        # No quiet substitution: the other ingredient is untouched and raw.
        untouched = self.obj("ing_a")
        self.assertFalse(untouched["consumed"])
        self.assertEqual(untouched["cook_state"], "raw")
        self.assertEqual(untouched["parent_id"], "home_fridge")

        # Replaying the *same* decision never cooks a second serving.
        replay = self.settle(copy.deepcopy(first_cook))
        self.assertTrue(replay.get("already_applied"), replay)
        self.assertEqual(len(self.foods()), 1)

    def test_raw_looking_non_ingredient_is_not_offered(self) -> None:
        # ``everyday`` is a real declared kind, but not a declared food source.
        self.introduce(
            "river_stone_01", "河边的石头", "everyday", "home_fridge",
            cook_state="raw", portions=1,
        )
        self.introduce_raw("tofu_01", "嫩豆腐")

        collected = self.collect()
        refs = self.cook_refs(collected)
        self.assertEqual(len(refs), 1, refs)
        self.assertEqual(self.cook_source(collected, refs[0]), "tofu_01")
        self.assertNotIn("v08_matter:cook:river_stone_01", refs)

    def test_choice_is_name_and_id_agnostic_in_a_temporary_world(self) -> None:
        # A different temporary world only changes names and ids; the same
        # generic scan/selection/settle path must still work unchanged.
        self.introduce_raw("peel_x9", "晒过的橘皮")
        self.introduce_raw("plum_x9", "腌梅干")

        collected = self.collect()
        refs = self.cook_refs(collected)
        self.assertEqual(len(refs), 2, refs)
        by_source = {self.cook_source(collected, ref): ref for ref in refs}
        self.assertEqual(set(by_source), {"peel_x9", "plum_x9"})

        chosen = self.event(
            collected, by_source["plum_x9"], decision_id="temp-world-plum-1"
        )
        settled = self.settle(chosen)
        self.assertEqual(settled["status"], "APPLIED", settled)
        dishes = self.foods()
        self.assertEqual(len(dishes), 1)
        self.assertEqual(dishes[0]["made_from_object_ids"], ["plum_x9"])
        self.assertTrue(self.obj("plum_x9")["consumed"])
        self.assertFalse(self.obj("peel_x9")["consumed"])


if __name__ == "__main__":
    unittest.main()
