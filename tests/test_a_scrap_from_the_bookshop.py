#!/usr/bin/env python3
"""Ch.40 §三/§四: one free offcut really changes hands at the bookshop counter.

The bookshop is not a shop for this errand.  At the open public counter the
shopkeeper is standing at his own tasks, the shop declares a finite stack of
trimmed paper ends it is giving away, and she may ask for exactly one sheet when
she actually needs paper.  The sheet is not ordered, not paid for, not borrowed
with a due date, and it creates no debt or closeness.  It becomes one real v0.8
object in her hand/bag, comes home, can carry one line she writes, and can be
used in the existing half-finished handcraft as patch material.

The whole chain runs in a temporary role directory through the production
entries (v0.4 journey/bookstore commands and v0.8 ``compose_open_act`` /
``scan_matter_opportunities_zero_write``).  No product model or network is used.

Run (WSL)::

    /root/nya-venv/bin/python -B -m unittest tests.test_a_scrap_from_the_bookshop -v
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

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

from components.phone.v04_neighborhood_view import (  # noqa: E402
    mutate_v04_neighborhood_view,
)
from components.world.scripts import v04_neighborhood_living as v04  # noqa: E402
from components.world.scripts import v08_universal_matter as matter  # noqa: E402

TZ8 = timezone(timedelta(hours=8))
T0 = datetime(2026, 11, 24, 10, 30, tzinfo=TZ8)
DAY2 = datetime(2026, 11, 25, 10, 30, tzinfo=TZ8)
DAY3 = datetime(2026, 11, 26, 10, 30, tzinfo=TZ8)
OFFCUT_ID = "trimmed_paper_offcuts"
OFFCUT_LABEL = "裁余的边角纸"


def _at(base: datetime, minutes: int) -> str:
    return (base + timedelta(minutes=minutes)).isoformat(timespec="seconds")


class AScrapFromTheBookshopTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="bookshop-scrap-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "phone").mkdir()
        (self.root / "world").mkdir()

    # -- production entries / reads ---------------------------------------

    def start_day(self, base: datetime = T0) -> None:
        code, body = mutate_v04_neighborhood_view(
            self.root,
            {"action": "set_local_weather", "weather": "clear", "airflow": "medium"},
            actor_side="partner",
            now_iso=base.isoformat(timespec="seconds"),
        )
        self.assertEqual(code, 200, body)

    def walk(self, target: str, depart: str, arrive: str, *, carry: list[str] | None = None) -> None:
        payload: dict = {"action": "start_journey", "target_place": target}
        if carry:
            payload["carry_item_ids"] = list(carry)
        code, body = mutate_v04_neighborhood_view(
            self.root, payload, actor_side="subject", now_iso=depart
        )
        self.assertEqual(code, 200, body)
        code, body = mutate_v04_neighborhood_view(
            self.root,
            {"action": "advance_or_turnback_journey", "operation": "advance"},
            actor_side="subject",
            now_iso=arrive,
        )
        self.assertEqual(code, 200, body)
        self.assertEqual(self.projection(arrive)["journey"]["current_place_id"], target)

    def v04_command(
        self, payload: dict, now: str, *, actor: str = "subject"
    ) -> tuple[int, dict]:
        return mutate_v04_neighborhood_view(
            self.root, payload, actor_side=actor, now_iso=now
        )

    def act(self, payload: dict, now: str) -> dict:
        receipt = matter.compose_open_act(self.root, payload, now_iso=now)
        self.assertEqual(receipt["llm_calls"], 0)
        return receipt

    def scan(self, now: str) -> list[dict]:
        return matter.scan_matter_opportunities_zero_write(self.root, now_iso=now)

    def has_basis(self, basis: str, now: str) -> bool:
        return any(row.get("availability_basis") == basis for row in self.scan(now))

    def candidate(self, basis: str, now: str) -> dict:
        for row in self.scan(now):
            if row.get("availability_basis") == basis:
                return row
        raise AssertionError(f"no candidate with basis {basis!r}")

    def projection(self, now: str) -> dict:
        return v04.project_v04_neighborhood(
            self.root, has_subject_capability=True, now_iso=now
        )["data"]

    def giveaway(self, now: str) -> dict:
        rows = self.projection(now)["public_life"]["bookstore"]["counter_giveaways"]
        for row in rows:
            if row["material_id"] == OFFCUT_ID:
                return row
        raise AssertionError("counter offcut row missing")

    def objects(self, now: str) -> dict[str, dict]:
        space = matter.read_matter_space_view(self.root, now_iso=now)
        return {row["object_id"]: row for row in space["objects"]}

    def raw_object(self, object_id: str) -> dict:
        state = matter._read_state_zero_write(self.root)
        return dict(state["matter_objects"][object_id])

    def raw_v04_state(self) -> dict:
        return json.loads(v04.state_file_path(self.root).read_text(encoding="utf8"))

    def shop_memories(self) -> list[dict]:
        state = self.raw_v04_state()
        life = (
            state.get("public_life", {})
            .get("bookstore", {})
            .get("shopkeeper_life", {})
        )
        return list(life.get("remembered_interactions") or [])

    def waste_object_count(self) -> int:
        state = matter._read_state_zero_write(self.root)
        return sum(
            1
            for obj in (state.get("matter_objects") or {}).values()
            if isinstance(obj, dict) and obj.get("gift_meta")
        )

    # -- authored home need / real craft ----------------------------------

    def clear_desk_and_make_an_oversized_part(self, base: datetime = T0) -> None:
        """A real paper need: an oversized declared insert with no paper beside it."""

        introduced = self.act({
            "intent_cn": "把桌面腾开，做一块隔板",
            "steps": [
                {"op": "PLACE_OR_MOVE", "object_id": "pen_02",
                 "target_parent_id": "dining_table"},
                {"op": "PLACE_OR_MOVE", "object_id": "sketch_sheet_01",
                 "target_parent_id": "dining_table"},
                {"op": "PLACE_OR_MOVE", "object_id": "ceramic_cup_01",
                 "target_parent_id": "kitchen_counter"},
                {"op": "INTRODUCE_ITEM", "object_id": "box_narrow",
                 "label_cn": "窄口旧木盒", "item_kind": "everyday",
                 "target_parent_id": "home_desk",
                 "assembly_role": "host_frame",
                 "accepts_insert_size_classes": ["small"]},
                {"op": "INTRODUCE_ITEM", "object_id": "stock_blue",
                 "label_cn": "整张厚卡纸", "item_kind": "paper",
                 "target_parent_id": "home_desk", "paper_like": True,
                 "material_units": 3},
            ],
        }, now=_at(base, 1))
        self.assertEqual(introduced["status"], "applied", introduced)
        split = self.act({
            "intent_cn": "裁一块隔板出来",
            "steps": [{
                "op": "SPLIT_MATERIAL", "object_id": "stock_blue",
                "take_units": 1, "output_object_id": "divider_half",
                "output_label_cn": "裁好的隔板",
                "assembly_role": "insert_part", "fit_size_class": "medium",
            }],
        }, now=_at(base, 2))
        self.assertEqual(split["step_results"][0]["conserved_total_units"], 3)
        discarded = self.act({
            "intent_cn": "剩下的卡纸先收走，桌上不另留补料",
            "steps": [{"op": "DISCARD_ITEM", "object_id": "stock_blue",
                       "reason_cn": "这块隔板就先这样试，不留补料"}],
        }, now=_at(base, 3))
        self.assertEqual(discarded["status"], "applied", discarded)
        tried = self.act({
            "intent_cn": "试着把隔板装进窄口旧木盒",
            "steps": [{
                "op": "ASSEMBLE_OR_DETACH_PART", "mode": "assemble",
                "host_object_id": "box_narrow", "part_object_id": "divider_half",
                "part_fits": True,
            }],
        }, now=_at(base, 4))
        self.assertFalse(tried["step_results"][0]["fitted"])
        self.assertEqual(tried["step_results"][0]["fit_status"], "oversized_unfitted")

    def take_offcut_through_matter(self, now: str) -> dict:
        receipt = self.act({
            "intent_cn": "在旧书店柜台问一声，拿一张裁余纸",
            "steps": [{"op": "RECEIVE_BOOKSHOP_OFFCUT", "material_id": OFFCUT_ID}],
        }, now=now)
        self.assertEqual(receipt["status"], "applied", receipt)
        return receipt["step_results"][0]

    # ------------------------------------------------------------------
    # 1. the real chain: ask at the open counter -> one sheet -> home -> use
    # ------------------------------------------------------------------

    def test_one_free_scrap_comes_home_and_serves_the_real_craft(self) -> None:
        self.start_day()
        self.clear_desk_and_make_an_oversized_part()

        # The offer is not at home: it is a counter fact, and only when needed.
        self.assertFalse(self.has_basis("BOOKSHOP_COUNTER_OFFCUT_AVAILABLE", _at(T0, 5)))

        self.walk("bookstore", _at(T0, 6), _at(T0, 18))
        cue = self.candidate("BOOKSHOP_COUNTER_OFFCUT_AVAILABLE", _at(T0, 19))
        self.assertEqual(
            cue["target_ref"], f"v08_matter:bookshop_offcut:{OFFCUT_ID}"
        )
        self.assertEqual(
            [step["op"] for step in cue["open_act_payload"]["steps"]],
            ["RECEIVE_BOOKSHOP_OFFCUT"],
        )

        step = self.take_offcut_through_matter(_at(T0, 20))
        scrap_id = step["object_id"]

        # Who actually handed it over, and what the receipt promises.
        self.assertEqual(step["label_cn"], OFFCUT_LABEL)
        self.assertEqual(step["item_kind"], "paper")
        self.assertTrue(step["paper_like"])
        self.assertEqual(step["material_units"], 1)
        self.assertEqual(step["handed_to"], "subject")
        self.assertEqual(step["handed_by"], v04.SHOPKEEPER_NAME)
        self.assertEqual(step["handover_place_id"], "bookstore")
        self.assertFalse(step["payment_required"])
        self.assertEqual(step["price_jpy"], 0)
        self.assertFalse(step["is_loan"])
        self.assertIsNone(step["due_at"])
        self.assertFalse(step["relationship_changed"])
        self.assertFalse(step["debt_created"])
        self.assertEqual(step["remaining_units"], 1)

        # Exactly one real sheet, currently in her hand at the counter.
        obj = self.objects(_at(T0, 20))[scrap_id]
        self.assertEqual(obj["label_cn"], OFFCUT_LABEL)
        self.assertTrue(obj["paper_like"])
        self.assertEqual(obj["material_units"], 1)
        self.assertEqual(obj["parent_id"], "bookstore")
        self.assertEqual(obj["held_by"], "subject")
        raw = self.raw_object(scrap_id)
        self.assertEqual(raw["gift_meta"]["given_to"], "subject")
        self.assertEqual(raw["gift_meta"]["handover_place_id"], "bookstore")
        self.assertEqual(
            raw["gift_meta"]["handover_kind"], "in_person_at_public_counter"
        )
        self.assertFalse(raw["gift_meta"]["is_loan"])
        self.assertNotIn("loan_meta", raw)

        # The shop ledger really gave one sheet away, and the old option is spent.
        after_take = self.giveaway(_at(T0, 20))
        self.assertEqual(after_take["remaining_units"], 1)
        self.assertEqual(after_take["given_units"], 1)
        self.assertTrue(after_take["taken_today"])
        self.assertFalse(after_take["available_now"])
        self.assertFalse(self.has_basis("BOOKSHOP_COUNTER_OFFCUT_AVAILABLE", _at(T0, 21)))

        # A fresh caller key cannot milk the same old option for another sheet:
        # v0.8 reconciles to the one real object it already made.
        retry = self.act({
            "intent_cn": "再把柜台那张裁余纸拿一次",
            "operation_key": "bookshop-scrap-retry",
            "steps": [{"op": "RECEIVE_BOOKSHOP_OFFCUT", "material_id": OFFCUT_ID}],
        }, now=_at(T0, 22))
        self.assertEqual(retry["step_results"][0]["status"], "already_applied")
        self.assertTrue(retry["step_results"][0]["no_new_object"])
        self.assertEqual(self.waste_object_count(), 1)
        self.assertEqual(self.giveaway(_at(T0, 22))["remaining_units"], 1)

        # The v0.4 ledger itself also refuses a second ask the same day.
        code, body = self.v04_command(
            {"action": "bookstore_service", "service": "take_counter_offcut"},
            _at(T0, 23),
        )
        self.assertEqual(code, 409, body)
        self.assertEqual(body["reason_code"], "OFFCUT_ALREADY_TAKEN_TODAY")
        self.assertEqual(self.waste_object_count(), 1)
        self.assertEqual(self.giveaway(_at(T0, 23))["remaining_units"], 1)

        # Carry it home and lay it on the dining table: this is what she sees.
        self.walk("home", _at(T0, 24), _at(T0, 36), carry=[scrap_id])
        placed = self.act({
            "intent_cn": "把要来的裁余纸放到餐桌上",
            "steps": [{"op": "PLACE_OR_MOVE", "object_id": scrap_id,
                       "target_parent_id": "dining_table"}],
        }, now=_at(T0, 37))
        self.assertEqual(placed["status"], "applied", placed)
        on_table = self.objects(_at(T0, 37))[scrap_id]
        self.assertEqual(on_table["parent_id"], "dining_table")
        self.assertEqual(on_table["effective_zone_id"], "dining_table")
        self.assertEqual(on_table["effective_place_id"], "home")
        self.assertEqual(on_table["label_cn"], OFFCUT_LABEL)

        # It can carry one line she writes on it (the existing association path).
        line = "柜台上顺手给的一张边角纸，记一句：慢一点裁。"
        written = self.act({
            "intent_cn": "在拿回来的裁余纸上写一句",
            "steps": [{"op": "NOTE_ASSOCIATION", "target_id": scrap_id, "text": line}],
        }, now=_at(T0, 38))
        self.assertEqual(written["step_results"][0]["subject_association"]["text"], line)
        self.assertEqual(
            self.objects(_at(T0, 38))[scrap_id]["subject_association"]["text"], line
        )

        # It is real paper for the existing handcraft: patch the oversized part.
        patched = self.act({
            "intent_cn": "用这张裁余纸修一下偏大的隔板",
            "steps": [{
                "op": "PATCH_OR_REPAIR", "object_id": "divider_half",
                "patch_material_id": scrap_id,
                "patch_note_cn": "用书店铺柜台给的边角纸垫薄一点",
                "fixes_fit": True,
            }],
        }, now=_at(T0, 39))
        patch_step = patched["step_results"][0]
        self.assertEqual(patch_step["patch_units_before"], 1)
        self.assertEqual(patch_step["patch_units_after"], 0)
        self.assertTrue(patch_step["patch_material_consumed"])
        self.assertTrue(patch_step["fit_trimmed"])
        self.assertEqual(patch_step["fit_size_class_before"], "medium")
        self.assertEqual(patch_step["fit_size_class_after"], "small")
        self.assertFalse(matter._is_active(self.raw_object(scrap_id)))

        fitted = self.act({
            "intent_cn": "再试装一次",
            "steps": [{
                "op": "ASSEMBLE_OR_DETACH_PART", "mode": "assemble",
                "host_object_id": "box_narrow", "part_object_id": "divider_half",
                "part_fits": True,
            }],
        }, now=_at(T0, 40))
        self.assertTrue(fitted["step_results"][0]["fitted"])

        # No purchase, debt, closeness or loan was ever recorded alongside it.
        self.assertEqual(self.waste_object_count(), 1)
        self.assertEqual(
            [m["kind"] for m in self.shop_memories()], ["give_counter_offcut"]
        )
        self.assertIn(OFFCUT_LABEL, self.shop_memories()[0]["note_cn"])

    # ------------------------------------------------------------------
    # 2. absent body / closed shop: no paper, no invented conversation
    # ------------------------------------------------------------------

    def test_closed_or_absent_counter_gives_no_paper_and_no_fake_talk(self) -> None:
        self.start_day()
        stock_before = self.giveaway(_at(T0, 1))
        self.assertEqual(stock_before["remaining_units"], 2)

        # At home: open hours, but she is nowhere near the counter.
        code, body = self.v04_command(
            {"action": "bookstore_service", "service": "take_counter_offcut"},
            _at(T0, 2),
        )
        self.assertEqual(code, 409, body)
        self.assertEqual(body["reason_code"], "NOT_AT_COUNTER")
        self.assertEqual(self.giveaway(_at(T0, 2))["remaining_units"], 2)
        self.assertEqual(self.shop_memories(), [])
        self.assertEqual(self.waste_object_count(), 0)

        # Walk out late enough to arrive after the 19:00 close.
        late = T0.replace(hour=19, minute=50)
        self.walk("bookstore", late.isoformat(timespec="seconds"),
                  (late + timedelta(minutes=12)).isoformat(timespec="seconds"))
        closed_at = (late + timedelta(minutes=13)).isoformat(timespec="seconds")
        code, body = self.v04_command(
            {"action": "bookstore_service", "service": "take_counter_offcut"},
            closed_at,
        )
        self.assertEqual(code, 409, body)
        self.assertEqual(body["reason_code"], "BOOKSTORE_CLOSED")
        self.assertEqual(self.giveaway(closed_at)["remaining_units"], 2)
        self.assertEqual(self.shop_memories(), [])
        self.assertEqual(self.waste_object_count(), 0)

    # ------------------------------------------------------------------
    # 3. finite stock: one per day, then honestly nothing left
    # ------------------------------------------------------------------

    def test_finite_stock_and_one_sheet_per_day(self) -> None:
        ids: list[str] = []
        for day in (T0, DAY2):
            self.start_day(day)
            self.walk("bookstore", _at(day, 1), _at(day, 13))
            step = self.take_offcut_through_matter(_at(day, 14))
            ids.append(step["object_id"])
            self.walk("home", _at(day, 15), _at(day, 27))
        self.assertNotEqual(ids[0], ids[1])
        self.assertEqual(self.waste_object_count(), 2)
        self.assertEqual(self.giveaway(_at(DAY2, 27))["remaining_units"], 0)

        # The next day the counter still has nothing left to give.
        self.start_day(DAY3)
        self.walk("bookstore", _at(DAY3, 1), _at(DAY3, 13))
        with self.assertRaises(matter.V08MatterError) as ctx:
            self.take_offcut_through_matter(_at(DAY3, 14))
        self.assertEqual(ctx.exception.reason_code, "OFFCUT_NONE_LEFT")
        self.assertEqual(ctx.exception.status_code, 409)
        self.assertEqual(self.waste_object_count(), 2)
        self.assertEqual(self.giveaway(_at(DAY3, 14))["remaining_units"], 0)
        self.assertFalse(self.has_basis("BOOKSHOP_COUNTER_OFFCUT_AVAILABLE", _at(DAY3, 14)))

    # ------------------------------------------------------------------
    # 4. no real paper need, no counter offer
    # ------------------------------------------------------------------

    def test_no_paper_need_means_no_offer(self) -> None:
        self.start_day()
        # Materialise a real matter space so the scan is not trivially empty.
        self.act({
            "intent_cn": "把画笔挪到顺手的位置",
            "steps": [{"op": "PLACE_OR_MOVE", "object_id": "pen_01",
                       "target_parent_id": "home_staging_corner"}],
        }, now=_at(T0, 1))
        self.walk("bookstore", _at(T0, 2), _at(T0, 14))
        # The counter is open and stocked, but no pending paper craft needs it.
        row = self.giveaway(_at(T0, 15))
        self.assertTrue(row["available_now"])
        self.assertFalse(self.has_basis("BOOKSHOP_COUNTER_OFFCUT_AVAILABLE", _at(T0, 15)))


if __name__ == "__main__":
    unittest.main()
