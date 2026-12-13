#!/usr/bin/env python3
"""A real home dinner is settled only by an attended cooking slot.

The same temporary resident walks the official phone actions and the official
daily clock (no hand-written slot projection):

* without an interruption, ``prepare_meal`` -> ``start_meal`` improvises one
  dish from the real pantry, consumes each chosen ingredient exactly once and
  leaves one meal trace plus one progress count;
* when the host disappears for longer than the allowed gap, the ended cooking
  slot is not settled as eaten -- no dish, no ingredient deduction, no meal
  trace -- and nothing is backfilled when the host returns;
* after returning, the same resident really cooks again with attendance and
  the dinner is still consumed exactly once (no double deduction, no remote
  dish).

Run (WSL): ``/root/nya-venv/bin/python -B -m unittest tests.test_dinner_after_interruption -v``.
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
for _entry in (
    str(REPO_ROOT),
    str(REPO_ROOT / "components"),
    str(REPO_ROOT / "components" / "life" / "scripts"),
    str(REPO_ROOT / "components" / "world" / "scripts"),
    str(REPO_ROOT / "components" / "phone"),
):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

from components.life.scripts import v09_daily_living_routine as dl  # noqa: E402
from components.phone import v09_daily_living_view as phone  # noqa: E402
from components.world.scripts import v08_universal_matter as matter  # noqa: E402

D1 = "2026-11-23"
INGREDIENTS = ("rice_dinner", "tofu_dinner", "greens_dinner")


def _iso(hm: str) -> str:
    return f"{D1}T{hm}:00+08:00"


def _ensure_kitchen(root: Path) -> None:
    state = matter._load_for_write(root)
    zones = state.setdefault("zones", {})
    for zid, label, cap, water in (
        ("fridge_main", "冰箱主格", 10, False),
        ("pantry", "干货储物柜", 10, False),
        ("hearth_table", "餐桌暖灯旁", 6, False),
        ("kitchen_sink", "厨房水槽", 6, True),
    ):
        if zid not in zones:
            zones[zid] = matter._zone_row(
                zid, label, ambient_zone="cold_storage" if zid == "fridge_main" else "room",
                water_source=water, capacity_slots=cap,
            )
    matter._atomic_write_state(root, state)
    for oid, label, portions in (
        ("rice_dinner", "新收粳米", 6),
        ("tofu_dinner", "嫩豆腐", 4),
        ("greens_dinner", "小白菜", 4),
    ):
        matter.compose_open_act(
            root,
            {
                "intent_cn": f"安放{label}",
                "steps": [{
                    "op": "INTRODUCE_ITEM",
                    "object_id": oid,
                    "label_cn": label,
                    "item_kind": "ingredient",
                    "target_parent_id": "pantry",
                    "portions": portions,
                }],
            },
            now_iso=_iso("08:00"),
        )


class DinnerAfterInterruptionTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="v09-dinner-interruption-")
        self.root = Path(self._tmp.name)
        (self.root / "phone").mkdir()
        _ensure_kitchen(self.root)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    # -- official entries ---------------------------------------------------
    def act(self, hm: str, action: str, **fields: Any) -> dict[str, Any]:
        code, body = phone.mutate_v09_daily_living_view(
            self.root, {"action": action, **fields}, actor_side="subject", now_iso=_iso(hm),
        )
        self.assertEqual(code, 200, json.dumps(body, ensure_ascii=False)[:400])
        return body

    def tick(self, hm: str, **kwargs: Any) -> dict[str, Any] | None:
        return dl.tick_daily_living_routine(
            self.root, _iso(hm), release_autonomy=False, **kwargs,
        )

    # -- real persisted state ----------------------------------------------
    def daily_state(self) -> dict[str, Any]:
        return json.loads(dl.daily_living_state_path(self.root).read_text(encoding="utf-8"))

    def portions(self) -> dict[str, int]:
        state = matter._read_state_zero_write(self.root)
        return {
            oid: int(state["matter_objects"][oid].get("portions_left") or 0)
            for oid in INGREDIENTS
        }

    def prepared_foods(self) -> list[dict[str, Any]]:
        state = matter._read_state_zero_write(self.root)
        return [
            row for row in state.get("matter_objects", {}).values()
            if isinstance(row, dict) and str(row.get("item_kind") or "") == "prepared_food"
        ]

    def cook_with_attendance(self, start_hm: str, meal_hm: str) -> dict[str, Any] | None:
        """Prepare and start dinner while the host is really polling the clock."""
        self.act(start_hm, "prepare_meal")
        start_min = int(start_hm.split(":")[0]) * 60 + int(start_hm.split(":")[1])
        for offset in (8, 16, 24):
            minutes = start_min + offset
            self.tick(f"{minutes // 60:02d}:{minutes % 60:02d}")
        self.act(meal_hm, "start_meal", meal_slot="dinner")
        return self.tick(meal_hm)

    # -- cases --------------------------------------------------------------
    def test_attended_dinner_consumes_each_ingredient_once(self) -> None:
        before = self.portions()
        out = self.cook_with_attendance("17:55", "18:20")
        self.assertIsNotNone(out)
        events = list(out["settled_events"])
        self.assertTrue(any(e.startswith("meal_improvised:") for e in events), events)

        state = self.daily_state()
        counts = state.get("improvised_dish_counts") or {}
        self.assertEqual(list(counts.values()), [1], counts)
        summaries = [str(t.get("summary_cn") or "") for t in state.get("settled_traces") or []]
        self.assertTrue(any("现做了一份" in s for s in summaries), summaries)
        self.assertTrue(any(s.startswith("吃了") for s in summaries), summaries)

        after = self.portions()
        used = 0
        for oid in INGREDIENTS:
            delta = before[oid] - after[oid]
            self.assertIn(delta, (0, 1), (oid, before, after))
            used += delta
        self.assertGreaterEqual(used, 1, (before, after))
        foods = self.prepared_foods()
        self.assertEqual(len(foods), 1, foods)
        self.assertEqual(foods[0]["parent_id"], "hearth_table")
        self.assertEqual(int(foods[0]["portions_left"]), 1)

        # A replay on the same clock is zero-write and never cooks a second dish.
        self.assertIsNone(self.tick("18:20"))
        self.assertEqual(self.portions(), after)
        self.assertEqual(len(self.prepared_foods()), 1)

    def test_interrupted_dinner_is_not_eaten_and_next_attended_dinner_cooks_once(self) -> None:
        before = self.portions()
        self.act("17:55", "prepare_meal")
        self.tick("17:55")
        # The host vanishes until after the cooking slot ended: no heartbeat kept
        # the slot attended, so the transition at 18:20 must not settle a meal.
        self.act("18:20", "start_meal", meal_slot="dinner")
        interrupted = self.tick("18:20")
        self.assertIsNotNone(interrupted)
        events = list(interrupted["settled_events"])
        self.assertFalse(any(e.startswith("meal_improvised:") for e in events), events)
        self.assertEqual(self.portions(), before)
        self.assertEqual(self.prepared_foods(), [])
        state = self.daily_state()
        self.assertFalse(state.get("improvised_dish_counts") or {})
        self.assertEqual(state.get("settled_traces") or [], [])

        # Back home, the same resident really cooks again with attendance.
        self.act("18:25", "finish_meal")
        out = self.cook_with_attendance("18:30", "18:55")
        self.assertIsNotNone(out)
        events = list(out["settled_events"])
        self.assertTrue(any(e.startswith("meal_improvised:") for e in events), events)

        after = self.portions()
        used_total = 0
        for oid in INGREDIENTS:
            delta = before[oid] - after[oid]
            self.assertIn(delta, (0, 1), (oid, before, after))
            used_total += delta
        self.assertGreaterEqual(used_total, 1, (before, after))
        self.assertEqual(len(self.prepared_foods()), 1)
        state = self.daily_state()
        self.assertEqual(list((state.get("improvised_dish_counts") or {}).values()), [1])
        summaries = [str(t.get("summary_cn") or "") for t in state.get("settled_traces") or []]
        self.assertEqual(
            len([s for s in summaries if "现做了一份" in s]), 1, summaries,
        )
        self.assertEqual(len([s for s in summaries if s.startswith("吃了")]), 1, summaries)


if __name__ == "__main__":
    unittest.main()
