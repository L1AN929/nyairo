#!/usr/bin/env python3
"""Asking "what did you bring?" reaches the real carried things, nothing more.

The v0.8 matter owner already records real hands and real carriers: a thing
``held_by="subject"`` is in her hand, a thing inside a carrier she really took
out is ``carried_on_journey``.  These tests wire that existing world fact into
the ordinary ``render_lived_companion_context`` only on the turns where the
partner genuinely asks, and keep it honest:

* a shared thing in hand is named; a carried open bag may list its visible
  contents; a shut bag is named but its inside is never enumerated;
* private carried things are absent (the partner door already omits them) and
  their absence never turns into a false "empty-handed" claim;
* after the thing is put back down it is no longer listed as carried;
* rain advice and the actual (different) carried object both stay true.

Every fixture is a real ``compose_open_act`` / v0.4 journey mutation; the final
state is never written by hand, and repeated context reads write nothing.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
for _entry in (
    str(REPO_ROOT),
    str(REPO_ROOT / "chiyo_bundle"),
    str(REPO_ROOT / "components"),
    str(REPO_ROOT / "components" / "life" / "scripts"),
    str(REPO_ROOT / "components" / "world" / "scripts"),
    str(REPO_ROOT / "components" / "phone"),
):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

from chiyo_bundle import lived_context_bridge as lcb  # noqa: E402
from components.life.scripts import v09_daily_living_routine as routine  # noqa: E402
from components.phone.v04_neighborhood_view import (  # noqa: E402
    mutate_v04_neighborhood_view,
)
from components.world.scripts import v08_universal_matter as engine  # noqa: E402

T0 = "2026-11-25T08:40:00+08:00"
T_ARRIVE = "2026-11-25T08:50:00+08:00"


def _snapshot_tree(root: Path) -> dict[str, bytes]:
    snapshot: dict[str, bytes] = {}
    for path in sorted(root.rglob("*")):
        rel = str(path.relative_to(root))
        if path.is_symlink():
            snapshot[rel] = b"<symlink>"
        elif path.is_file():
            snapshot[rel] = path.read_bytes()
        elif path.is_dir():
            snapshot[rel + "/"] = b""
    return snapshot


class DailyCarriedThingsChatTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="daily-carried-things-")
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        (self.root / "phone").mkdir(parents=True, exist_ok=True)
        (self.root / "world").mkdir(parents=True, exist_ok=True)
        code, body = mutate_v04_neighborhood_view(
            self.root,
            {"action": "set_local_weather", "weather": "clear", "airflow": "medium"},
            actor_side="partner",
            now_iso=T0,
        )
        self.assertEqual(code, 200, body)

    # -- real world fixtures -------------------------------------------------
    def _introduce(self, object_id: str, label: str, **fields) -> None:
        step = {
            "op": "INTRODUCE_ITEM",
            "object_id": object_id,
            "label_cn": label,
            "item_kind": fields.pop("item_kind", "everyday"),
            "target_parent_id": fields.pop("target_parent_id", "home_staging_corner"),
        }
        step.update(fields)
        receipt = engine.compose_open_act(
            self.root,
            {"intent_cn": "整理要用的东西", "steps": [step]},
            actor_side="subject",
            now_iso=T0,
        )
        self.assertEqual(receipt["status"], "applied", receipt)

    def _take(self, object_id: str) -> None:
        receipt = engine.compose_open_act(
            self.root,
            {"intent_cn": "把它拿在手里", "steps": [{"op": "TAKE_OBJECT", "object_id": object_id}]},
            actor_side="subject",
            now_iso=T0,
        )
        self.assertEqual(receipt["status"], "applied", receipt)

    def _put_down(self, object_id: str, target: str = "home_staging_corner") -> None:
        receipt = engine.compose_open_act(
            self.root,
            {
                "intent_cn": "先放回桌上",
                "steps": [{"op": "PLACE_OR_MOVE", "object_id": object_id, "target_parent_id": target}],
            },
            actor_side="subject",
            now_iso=T0,
        )
        self.assertEqual(receipt["status"], "applied", receipt)

    def _pack(self, carrier_id: str, item_ids: list[str]) -> None:
        receipt = engine.compose_open_act(
            self.root,
            {
                "intent_cn": "出门前收进随身包",
                "steps": [{
                    "op": "PACK_FOR_OUTING",
                    "carrier_id": carrier_id,
                    "item_ids": list(item_ids),
                }],
            },
            actor_side="subject",
            now_iso=T0,
        )
        self.assertEqual(receipt["step_results"][0]["status"], "packed", receipt)

    def _walk_out(self, carry: list[str]) -> None:
        code, body = mutate_v04_neighborhood_view(
            self.root,
            {
                "action": "start_journey",
                "target_place": "street_corner",
                "carry_item_ids": list(carry),
            },
            actor_side="subject",
            now_iso=T0,
        )
        self.assertEqual(code, 200, body)
        code, body = mutate_v04_neighborhood_view(
            self.root,
            {"action": "advance_or_turnback_journey", "operation": "advance"},
            actor_side="subject",
            now_iso=T_ARRIVE,
        )
        self.assertEqual(code, 200, body)

    def _render(self, incoming_text: str) -> str:
        return lcb.render_lived_companion_context(
            self.root,
            {},
            incoming_text=incoming_text,
            now_iso=T0,
        )

    # -- cases ---------------------------------------------------------------
    def test_01_shared_thing_in_hand_is_named_then_gone_after_put_down(self) -> None:
        self._introduce("paper_ruler", "纸尺")
        self._take("paper_ruler")

        before = _snapshot_tree(self.root)
        ctx = self._render("你带了什么呀？")
        again = self._render("你带了什么呀？")
        self.assertEqual(_snapshot_tree(self.root), before, "context reads must not write")
        self.assertEqual(ctx, again)

        self.assertIn("随身实况", ctx)
        self.assertIn("手上拿着「纸尺」", ctx)

        self._put_down("paper_ruler")
        later = self._render("你带了什么呀？")
        self.assertNotIn("随身实况", later)
        self.assertNotIn("纸尺", later)

    def test_02_carried_open_bag_lists_only_its_visible_contents(self) -> None:
        self._introduce("sketch_notebook", "速写本", item_kind="paper", paper_like=True)
        self._pack("canvas_bag", ["sketch_notebook"])
        self._walk_out(["canvas_bag"])

        ctx = self._render("出门带了什么？")
        self.assertIn("随身实况", ctx)
        self.assertIn("帆布挎包", ctx)
        self.assertIn("速写本", ctx)

    def test_03_shut_bag_is_named_but_contents_stay_unread(self) -> None:
        self._introduce(
            "closed_satchel",
            "帆布小挎包",
            target_parent_id="home_staging_corner",
            capacity_slots=4,
            open_state="closed",
        )
        self._introduce("folded_map", "折叠地图", item_kind="paper", paper_like=True)
        self._pack("closed_satchel", ["folded_map"])
        self._walk_out(["closed_satchel"])

        ctx = self._render("你包里装了什么？")
        self.assertIn("随身实况", ctx)
        self.assertIn("帆布小挎包", ctx)
        self.assertIn("关着，里面没展开", ctx)
        self.assertNotIn("折叠地图", ctx)

    def test_04_private_carried_thing_is_absent_without_claiming_empty_hands(self) -> None:
        self._introduce("private_diary", "私密记事本", visibility="private")
        self._take("private_diary")

        ctx = self._render("你带了什么呀？")
        self.assertNotIn("手上拿着「私密记事本」", ctx)
        self.assertNotIn("随身实况", ctx)
        for false_claim in ("空手", "什么都没带", "没带什么"):
            self.assertNotIn(false_claim, ctx)

    def test_05_rain_advice_and_actual_other_object_are_both_true(self) -> None:
        (self.root / "world" / "weather_state.json").write_text(
            json.dumps(
                {
                    "weather_cn": "小雨转阴",
                    "temperature_band_cn": "10-14 度 微凉",
                    "outfit_cn": "防水外套配长裤",
                    "carry_items_cn": ["校园卡", "保温杯"],
                    "umbrella_needed": True,
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        routine.apply_daily_living_action(
            self.root,
            {"action": "bring_meal_treat", "item_name_cn": "热豆浆"},
            now_iso=T0,
        )
        self._introduce("paper_ruler", "纸尺")
        self._take("paper_ruler")

        ctx = self._render("下雨了，你带了什么？")
        # Advice stays advice: bring an umbrella, without claiming one is held.
        self.assertIn("提醒带伞", ctx)
        for false_claim in ("带着伞", "已带伞", "拿了伞"):
            self.assertNotIn(false_claim, ctx)
        # The actual thing in her hand is a different, ordinary shared object.
        self.assertIn("随身实况", ctx)
        self.assertIn("手上拿着「纸尺」", ctx)

    def test_06_no_matter_space_keeps_the_old_silence(self) -> None:
        # No v08 matter state at all (object space never enabled).
        ctx = self._render("你带了什么呀？")
        self.assertNotIn("随身实况", ctx)


if __name__ == "__main__":
    unittest.main()
