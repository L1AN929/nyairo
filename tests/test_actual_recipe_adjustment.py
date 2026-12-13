#!/usr/bin/env python3
"""共同完善菜谱：真实做过一餐后，她本人留下一条下次调整，下次准备时带回来。

The closed loop under test:

1. raw ingredients are introduced through the published v08 open-act;
2. a real dish is cooked through the same published action (``TRANSFORM_CREATE`` heats it on
   the kitchen stove) and records its real source ids;
3. her own recipe card, written through the official phone recipe service, receives one
   concrete next-time adjustment bound to *that* cooking receipt;
4. another day, the ordinary ``prepare_meal`` action projects the card for dinner and the
   same adjustment is readable from ``recipe_prep`` -- not only from the recipe editor;
5. a partner may suggest, but cannot overwrite her adjustment; a similarly named card and an
   uncooked dish never inherit it; a missing pantry never debits or claims a successful cook.

No model, no network, no user profile.
"""
from __future__ import annotations

import hashlib
import json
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

from components.life.scripts import v09_daily_living_routine as routine  # noqa: E402
from components.phone import home_hearth_view as hearth  # noqa: E402
from components.phone import service as phone_service  # noqa: E402
from components.world.scripts import v08_universal_matter as matter  # noqa: E402

D1 = "2026-11-24"
D2 = "2026-11-25"
T_COOK = f"{D1}T17:30:00+08:00"
T_PREP_D2 = f"{D2}T18:00:00+08:00"
T_IDLE_D2 = f"{D2}T10:30:00+08:00"

RECIPE_A = "番茄嫩豆腐汤"
RECIPE_A_MEMO = "番茄先煸出沙，再下嫩豆腐。"
RECIPE_B = "番茄豆腐汤"
RECIPE_B_MEMO = "另一张名字相近、但没有做过一餐的卡。"
ADJUSTMENT = "下次番茄多煸两分钟，盐等出锅前再放。"


def _snapshot(root: Path) -> dict[str, tuple[int, str]]:
    if not root.exists():
        return {}
    out: dict[str, tuple[int, str]] = {}
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root).as_posix()
        if path.is_file() and not path.is_symlink():
            out[rel] = (int(path.stat().st_size),
                        hashlib.sha256(path.read_bytes()).hexdigest())
        else:
            out[rel] = (0, "dir")
    return out


def _service(root: Path) -> phone_service.PhoneService:
    return phone_service.PhoneService({
        "root": str(root),
        "subject": "chiyo",
        "world_home": str(root),
        "supply_socket": str(root / "run" / "supply.sock"),
        "private_items_artifact_id": "artifact:test",
        "artifact_grant_id": "grant:test",
        "workspace_id": "workspace:test",
    })


def _introduce(root: Path, object_id: str, label_cn: str, now_iso: str) -> None:
    receipt = matter.compose_open_act(root, {
        "intent_cn": "把生鲜放进冰箱",
        "steps": [{
            "op": "INTRODUCE_ITEM",
            "object_id": object_id,
            "label_cn": label_cn,
            "item_kind": "ingredient",
            "target_parent_id": "home_fridge",
            "cook_state": "raw",
            "portions": 1,
            "shelf_life_hours": 72,
        }],
    }, now_iso=now_iso)
    assert receipt["status"] == "applied", receipt


def _cook(root: Path, dish_cn: str, source_ids: list[str], now_iso: str) -> str:
    receipt = matter.compose_open_act(root, {
        "intent_cn": "照着菜谱做一餐",
        "steps": [{
            "op": "TRANSFORM_CREATE",
            "source_object_ids": source_ids,
            "output_label_cn": dish_cn,
            "output_portions": 2,
            "medium_object_id": "kitchen_stove",
        }],
    }, now_iso=now_iso)
    assert receipt["status"] == "applied", receipt
    step = (receipt.get("step_results") or [{}])[0]
    dish_id = str(step.get("output_object_id") or "")
    assert dish_id, receipt
    return dish_id


def _prepared_food_ids(root: Path) -> list[str]:
    state = matter._read_state_zero_write(root)
    return [
        str(oid) for oid, row in (state.get("matter_objects") or {}).items()
        if isinstance(row, dict) and str(row.get("item_kind")) == "prepared_food"
    ]


class ActualRecipeAdjustmentTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="actual-recipe-adjustment-")
        self.root = Path(self._tmp.name)
        self.service = _service(self.root)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    # -- helpers ---------------------------------------------------------------
    def _create_card(self, title: str, memo: str) -> str:
        result = self.service.home_recipe_upsert(
            recipe_id=None, title=title, memo=memo, author_side="her")
        self.assertTrue(result["ok"], result)
        return str(result["data"]["recipe"]["recipe_id"])

    def _cook_real_meal(self) -> tuple[str, list[str]]:
        _introduce(self.root, "tomato_01", "番茄", T_COOK)
        _introduce(self.root, "tofu_01", "嫩豆腐", T_COOK)
        dish_id = _cook(self.root, RECIPE_A, ["tomato_01", "tofu_01"], T_COOK)
        receipt = _adapters_receipt(self.root, dish_id)
        return dish_id, list(receipt["made_from_object_ids"])

    # -- the closed loop -------------------------------------------------------
    def test_real_cook_then_her_adjustment_is_bound_and_replayed(self) -> None:
        recipe_id = self._create_card(RECIPE_A, RECIPE_A_MEMO)
        dish_id, sources = self._cook_real_meal()
        self.assertEqual(sources, ["tomato_01", "tofu_01"])

        recorded = self.service.home_recipe_record_adjustment(
            recipe_id=recipe_id, adjustment_cn=ADJUSTMENT,
            receipt_object_id=dish_id, actor_is_her=True)
        self.assertTrue(recorded["ok"], recorded)
        adjustment = recorded["data"]["adjustment"]
        self.assertEqual(adjustment["text"], ADJUSTMENT)
        self.assertEqual(adjustment["author_side"], "her")
        self.assertEqual(adjustment["recipe_id"], recipe_id)
        self.assertEqual(adjustment["receipt_ref"]["dish_object_id"], dish_id)
        self.assertEqual(adjustment["receipt_ref"]["made_from_object_ids"], sources)
        self.assertEqual(adjustment["receipt_ref"]["cook_state"], "cooked")
        self.assertFalse(adjustment["consumption_claimed"])
        self.assertFalse(adjustment["tasted_claimed"])
        self.assertTrue(adjustment["auto_generated"] is False)

        state_bytes = hearth.recipes_path(self.root).read_bytes()
        replay = self.service.home_recipe_record_adjustment(
            recipe_id=recipe_id, adjustment_cn=ADJUSTMENT,
            receipt_object_id=dish_id, actor_is_her=True)
        self.assertEqual(replay["status"], phone_service.STATUS_ALREADY, replay)
        self.assertEqual(hearth.recipes_path(self.root).read_bytes(), state_bytes)

        # A second, explicit revision keeps the old note instead of rewriting history.
        revised = self.service.home_recipe_record_adjustment(
            recipe_id=recipe_id, adjustment_cn="下次番茄多煸两分钟，盐再少一点。",
            receipt_object_id=dish_id, actor_is_her=True)
        self.assertTrue(revised["ok"], revised)
        self.assertEqual(revised["data"]["adjustment"]["revision"], 2)
        card = hearth.read_recipes_state(self.root)[0]["recipes"][0]
        self.assertEqual(len(card["adjustment_history"]), 1)
        self.assertEqual(card["adjustment_history"][0]["text"], ADJUSTMENT)

    def test_next_ordinary_preparation_brings_the_note_back(self) -> None:
        recipe_id = self._create_card(RECIPE_A, RECIPE_A_MEMO)
        dish_id, _sources = self._cook_real_meal()
        self.assertTrue(self.service.home_recipe_record_adjustment(
            recipe_id=recipe_id, adjustment_cn=ADJUSTMENT,
            receipt_object_id=dish_id, actor_is_her=True)["ok"])

        # A plain daytime read is not a preparation and surfaces no note.
        idle = routine.read_daily_living_projection(self.root, now_iso=T_IDLE_D2)
        self.assertFalse(idle["recipe_prep"]["preparing"])
        self.assertIsNone(idle["recipe_prep"]["next_time_adjustment"])
        self.assertEqual(idle["recipe_prep"]["reason_code"], "NOT_PREPARING")

        # The rhythm's own 18:00 cooking window also counts as an ordinary preparation.
        routine.apply_daily_living_action(
            self.root, {"action": "update_schedule", "weekday": 3, "blocks": []},
            actor_side="partner", now_iso=f"{D1}T20:00:00+08:00")
        natural = routine.read_daily_living_projection(self.root, now_iso=T_PREP_D2)
        self.assertEqual(natural["current_activity"]["kind"], "cooking_prep")
        self.assertTrue(natural["recipe_prep"]["preparing"])
        self.assertEqual(natural["recipe_prep"]["next_time_adjustment"]["text"], ADJUSTMENT)

        # Another day, the ordinary "prepare dinner" action -- not the editor.
        routine.apply_daily_living_action(
            self.root, {"action": "prepare_meal"}, actor_side="subject", now_iso=T_PREP_D2)
        before = _snapshot(self.root)
        projection = routine.read_daily_living_projection(self.root, now_iso=T_PREP_D2)
        self.assertEqual(_snapshot(self.root), before, "the projection must stay zero-write")

        prep = projection["recipe_prep"]
        self.assertTrue(prep["preparing"], prep)
        self.assertEqual(prep["recipe_id"], recipe_id)
        self.assertEqual(prep["dish_cn"], RECIPE_A)
        self.assertEqual(prep["source"], "saved_recipe")
        self.assertIsNone(prep["reason_code"])
        shown = prep["next_time_adjustment"]
        self.assertEqual(shown["text"], ADJUSTMENT)
        self.assertEqual(shown["receipt_ref"]["dish_object_id"], dish_id)
        self.assertEqual(shown["provenance"], "actual_cook_receipt")
        self.assertFalse(shown["ingredients_debited"])
        self.assertFalse(shown["cooked_claimed"])
        self.assertFalse(shown["tasted_claimed"])
        self.assertTrue(shown["cooking_count_is_not_preference"])

        dinner = [meal for meal in projection["today_meals"] if meal["slot"] == "dinner"][0]
        self.assertEqual(dinner["recipe_id"], recipe_id)
        self.assertEqual(dinner["next_time_adjustment"]["text"], ADJUSTMENT)
        self.assertTrue(dinner["adjustment_is_guidance"])

    def test_similar_name_card_never_inherits_the_note(self) -> None:
        recipe_a = self._create_card(RECIPE_A, RECIPE_A_MEMO)
        recipe_b = self._create_card(RECIPE_B, RECIPE_B_MEMO)
        self.assertNotEqual(recipe_a, recipe_b)
        dish_id, _sources = self._cook_real_meal()
        self.assertTrue(self.service.home_recipe_record_adjustment(
            recipe_id=recipe_a, adjustment_cn=ADJUSTMENT,
            receipt_object_id=dish_id, actor_is_her=True)["ok"])

        cards = self.service.home_recipes()["data"]["recipes"]
        by_id = {str(card["recipe_id"]): card for card in cards}
        self.assertEqual(by_id[recipe_a]["adjustment"]["text"], ADJUSTMENT)
        self.assertIsNone(by_id[recipe_b]["adjustment"])
        self.assertEqual(by_id[recipe_b]["adjustment_history"], [])

        routine.apply_daily_living_action(
            self.root, {"action": "prepare_meal"}, actor_side="subject", now_iso=T_PREP_D2)
        projection = routine.read_daily_living_projection(self.root, now_iso=T_PREP_D2)
        for meal in projection["today_meals"]:
            if meal.get("recipe_id") == recipe_a:
                self.assertEqual(meal["next_time_adjustment"]["text"], ADJUSTMENT)
            elif meal.get("recipe_id") == recipe_b:
                self.assertIsNone(meal["next_time_adjustment"])
            else:
                self.assertIsNone(meal.get("recipe_id"))
                self.assertIsNone(meal.get("next_time_adjustment"))

        prep = projection["recipe_prep"]
        if prep["recipe_id"] == recipe_a:
            self.assertEqual(prep["next_time_adjustment"]["text"], ADJUSTMENT)
        else:
            self.assertEqual(prep["recipe_id"], recipe_b)
            self.assertIsNone(prep["next_time_adjustment"])
            self.assertEqual(prep["reason_code"], "NO_ADJUSTMENT")

        # The same receipt cannot be re-bound to the other card by a later write.
        rebound = self.service.home_recipe_record_adjustment(
            recipe_id=recipe_b, adjustment_cn="也记到这张卡上。",
            receipt_object_id=dish_id, actor_is_her=True)
        self.assertFalse(rebound["ok"], rebound)
        self.assertEqual(rebound["reason_code"], "RECEIPT_BOUND_TO_OTHER_RECIPE")

    def test_partner_suggestion_is_advice_and_cannot_edit_her_card(self) -> None:
        recipe_id = self._create_card(RECIPE_A, RECIPE_A_MEMO)
        dish_id, _sources = self._cook_real_meal()
        recorded = self.service.home_recipe_record_adjustment(
            recipe_id=recipe_id, adjustment_cn=ADJUSTMENT,
            receipt_object_id=dish_id, actor_is_her=True)
        self.assertTrue(recorded["ok"], recorded)

        suggested = self.service.home_recipe_suggest_adjustment(
            recipe_id=recipe_id, suggestion_cn="要不要试试起锅前撒点白胡椒？",
            author_side="partner")
        self.assertTrue(suggested["ok"], suggested)
        self.assertTrue(suggested["data"]["suggestion_only"])
        card = hearth.read_recipes_state(self.root)[0]["recipes"][0]
        self.assertEqual(card["adjustment"]["text"], ADJUSTMENT)
        self.assertEqual(card["partner_suggestion"]["text"], "要不要试试起锅前撒点白胡椒？")
        self.assertFalse(card["partner_suggestion"]["auto_applied"])
        self.assertFalse(card["partner_suggestion"]["adopted"])

        # A partner (no her capability) cannot author or overwrite the adjustment.
        refused = self.service.home_recipe_record_adjustment(
            recipe_id=recipe_id, adjustment_cn="替她改成清淡一点。",
            receipt_object_id=dish_id, actor_is_her=False)
        self.assertFalse(refused["ok"], refused)
        self.assertEqual(refused["reason_code"], "RECIPE_AUTHOR_FORBIDDEN")
        after = hearth.read_recipes_state(self.root)[0]["recipes"][0]
        self.assertEqual(after["adjustment"]["text"], ADJUSTMENT)
        self.assertEqual(after["adjustment_history"], [])

        # The existing author gate still refuses taking over her card by upsert.
        takeover = self.service.home_recipe_upsert(
            recipe_id=recipe_id, title=RECIPE_A, memo="抢过来。", author_side="partner")
        self.assertFalse(takeover["ok"], takeover)
        self.assertEqual(takeover["reason_code"], "RECIPE_AUTHOR_MISMATCH")

    def test_no_receipt_no_note_and_missing_materials_never_claim_a_cook(self) -> None:
        recipe_id = self._create_card(RECIPE_A, RECIPE_A_MEMO)
        _introduce(self.root, "tofu_01", "嫩豆腐", T_COOK)

        # A raw ingredient is not a cooking receipt.
        raw_refused = self.service.home_recipe_record_adjustment(
            recipe_id=recipe_id, adjustment_cn=ADJUSTMENT,
            receipt_object_id="tofu_01", actor_is_her=True)
        self.assertFalse(raw_refused["ok"], raw_refused)
        self.assertEqual(raw_refused["reason_code"], "RECEIPT_NOT_COOKED")

        missing_refused = self.service.home_recipe_record_adjustment(
            recipe_id=recipe_id, adjustment_cn=ADJUSTMENT,
            receipt_object_id="made_does_not_exist", actor_is_her=True)
        self.assertFalse(missing_refused["ok"], missing_refused)
        self.assertEqual(missing_refused["reason_code"], "RECEIPT_NOT_FOUND")

        # A never-cooked card has no adjustment and no history at all.
        card = hearth.read_recipes_state(self.root)[0]["recipes"][0]
        self.assertIsNone(card["adjustment"])
        self.assertEqual(card["adjustment_history"], [])

        # With no usable ingredients the published improvise action honestly says the pantry
        # is empty: the card's existence never debits food or fakes a successful dinner.
        matter.compose_open_act(self.root, {
            "intent_cn": "把这块豆腐收走",
            "steps": [{"op": "DISCARD_ITEM", "object_id": "tofu_01",
                       "reason_cn": "先空出冰箱"}],
        }, now_iso=f"{D1}T18:50:00+08:00")
        before = _snapshot(self.root)
        pantry = matter.improvise_home_meal_from_pantry(
            self.root, meal_slot="dinner", now_iso=f"{D1}T19:00:00+08:00")
        self.assertEqual(pantry["status"], "pantry_empty", pantry)
        self.assertEqual(_prepared_food_ids(self.root), [])
        self.assertEqual(_snapshot(self.root), before)

        routine.apply_daily_living_action(
            self.root, {"action": "prepare_meal"}, actor_side="subject", now_iso=T_PREP_D2)
        projection = routine.read_daily_living_projection(self.root, now_iso=T_PREP_D2)
        self.assertIsNone(projection["recipe_prep"]["next_time_adjustment"])
        self.assertEqual(projection["recipe_prep"]["reason_code"], "NO_ADJUSTMENT")
        self.assertFalse(projection["recipe_prep"]["cooked_claimed"])
        self.assertFalse(projection["recipe_prep"]["tasted_claimed"])

    def test_zero_write_projection_and_no_taste_or_like_fields(self) -> None:
        recipe_id = self._create_card(RECIPE_A, RECIPE_A_MEMO)
        dish_id, _sources = self._cook_real_meal()
        self.assertTrue(self.service.home_recipe_record_adjustment(
            recipe_id=recipe_id, adjustment_cn=ADJUSTMENT,
            receipt_object_id=dish_id, actor_is_her=True)["ok"])
        before = _snapshot(self.root)
        routine.read_daily_living_projection(self.root, now_iso=T_IDLE_D2)
        self.service.home_recipes()
        self.assertEqual(_snapshot(self.root), before)

        dumped = json.dumps(self.service.home_recipes(), ensure_ascii=False)
        self.assertNotIn('"likes"', dumped)
        self.assertNotIn('"tastier"', dumped)
        self.assertNotIn("更好吃", dumped)
        block = self.service.home_recipes()["data"]
        self.assertTrue(block["adjustments_are_explicit"])
        self.assertFalse(block["adjustment_auto_generated"])
        self.assertFalse(block["partner_suggestion_auto_applied"])
        self.assertTrue(block["cooking_count_is_not_preference"])


def _adapters_receipt(root: Path, dish_id: str) -> dict[str, Any]:
    """Read the real cooked-dish row back through the engine's read-only state port."""

    state = matter._read_state_zero_write(root)
    row = (state.get("matter_objects") or {}).get(dish_id) or {}
    return {
        "dish_object_id": dish_id,
        "dish_label_cn": row.get("label_cn"),
        "made_from_object_ids": list(row.get("made_from_object_ids") or []),
        "cook_state": row.get("cook_state"),
    }


if __name__ == "__main__":
    unittest.main()
