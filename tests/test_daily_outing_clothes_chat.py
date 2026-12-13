#!/usr/bin/env python3
"""Rainy-day outing chat: weather advice vs the one somatic outerwear fact.

The v0.9 daily-living projection only suggests what the weather makes suitable to
wear or carry.  What is actually on the body (or hung at home) belongs to the one
somatic outerwear owner.  These tests keep the two apart in the official chat
context, and prove re-reading the context writes nothing.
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
from components.phone import somatic_comfort_view as somatic  # noqa: E402

NOW_ISO = "2026-11-25T08:40:00+08:00"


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


class DailyOutingClothesChatTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="daily-outing-clothes-")
        self.root = Path(self._tmp.name)
        (self.root / "phone").mkdir(parents=True, exist_ok=True)
        world_dir = self.root / "world"
        world_dir.mkdir(parents=True, exist_ok=True)
        (world_dir / "weather_state.json").write_text(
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
        # A normal enabled instance: the daily-living projection exists.
        routine.apply_daily_living_action(
            self.root,
            {"action": "bring_meal_treat", "item_name_cn": "热豆浆"},
            now_iso=NOW_ISO,
        )

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _wear(self, label: str, dryness: str = "dry") -> None:
        state, _reason = somatic.read_state(self.root)
        next_state, changed, error = somatic.wear_outerwear(
            state,
            garment_id="daily_coat",
            label=label,
            dryness=dryness,
            now_iso=NOW_ISO,
        )
        self.assertIsNone(error)
        self.assertTrue(changed)
        somatic.write_state(self.root, next_state)

    def _hang(self, label: str, position: str = "门后衣帽架") -> None:
        state, _reason = somatic.read_state(self.root)
        next_state, changed, error = somatic.hang_outerwear(
            state,
            garment_id="daily_coat",
            hang_position=position,
            dryness="damp",
            now_iso=NOW_ISO,
        )
        self.assertIsNone(error)
        self.assertTrue(changed)
        somatic.write_state(self.root, next_state)

    def _render(self, incoming_text: str) -> str:
        return lcb.render_lived_companion_context(
            self.root,
            {},
            incoming_text=incoming_text,
            now_iso=NOW_ISO,
        )

    def test_01_weather_suggestion_and_actually_worn_outerwear_differ(self) -> None:
        self._wear("藏青风衣")
        ctx = self._render("你现在穿着什么？把什么带上了？")

        # Weather advice stays advice, with its own suggested outfit and carry items.
        self.assertIn("天气宜穿", ctx)
        self.assertIn("防水外套配长裤", ctx)
        self.assertIn("可带", ctx)
        self.assertIn("天气建议，不代表已穿或已带", ctx)

        # The real outerwear is the one the somatic owner recorded — not the suggestion.
        self.assertIn("实际外衣：穿着干爽「藏青风衣」", ctx)
        self.assertIn("外衣层，非全身", ctx)
        self.assertNotIn("实际外衣：穿着干爽「防水外套", ctx)
        self.assertNotEqual("藏青风衣", "防水外套配长裤")

    def test_02_worn_then_hung_chat_no_longer_claims_wearing(self) -> None:
        self._wear("藏青风衣")
        worn_ctx = self._render("你现在穿着什么？")
        self.assertIn("实际外衣：穿着干爽「藏青风衣」", worn_ctx)

        self._hang("藏青风衣")
        hung_ctx = self._render("你现在穿着什么？")
        self.assertIn("实际外衣：挂起晾着微潮「藏青风衣」", hung_ctx)
        self.assertIn("不在身上", hung_ctx)
        self.assertNotIn("实际外衣：穿着干爽「藏青风衣」", hung_ctx)
        # The weather suggestion itself did not change with the garment owner.
        self.assertIn("防水外套配长裤", hung_ctx)

    def test_03_umbrella_reminder_is_not_held_umbrella_or_carry_proof(self) -> None:
        self._wear("藏青风衣")
        ctx = self._render("外面下雨，你带伞了吗？手上拿着什么？")

        self.assertTrue(
            "提醒带伞不等于手上有伞" in ctx or "只是建议，不等于已带上" in ctx
        )
        # No real carry credential exists, so the context must not assert one.
        for absent in ("已经带上", "带着伞", "拿了伞", "随身清单：", "已带伞"):
            self.assertNotIn(absent, ctx)

    def test_04_no_garment_evidence_prefers_wardrobe_preference_and_is_zero_write(self) -> None:
        (self.root / "phone" / "wardrobe.json").write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "revision": 1,
                    "updated_at": NOW_ISO,
                    "selection": {
                        "homewear": {"style": None, "item_instance_id": None},
                        "outdoor": {"style": "深色外出长外套", "item_instance_id": None},
                        "hairband": {"style": None, "item_instance_id": None},
                        "hairclip": {"style": None, "item_instance_id": None},
                        "blanket_season": None,
                        "cushion_season": None,
                        "pairing_note": None,
                    },
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        before = _snapshot_tree(self.root)
        ctx = self._render("你现在穿着什么？把什么带上了？")
        again = self._render("你现在穿着什么？把什么带上了？")
        self.assertEqual(_snapshot_tree(self.root), before)
        self.assertEqual(ctx, again)

        self.assertIn("实际外衣：暂无穿戴记录，不作全身穿着推断", ctx)
        self.assertIn("搭配偏好：外出深色外出长外套（只是偏好，不是已穿）", ctx)
        # No invented full-body outfit.
        self.assertNotIn("全身穿着：", ctx)

    def test_05_weather_projection_labels_itself_as_advice_not_worn_or_carried(self) -> None:
        projection = routine.read_daily_living_projection(self.root, now_iso=NOW_ISO)
        weather = projection["weather_outfit"]
        self.assertEqual(weather["outfit_basis"], "weather_suggestion")
        self.assertEqual(weather["carry_items_basis"], "suggested_carry")
        self.assertEqual(weather["umbrella_basis"], "weather_reminder")
        self.assertTrue(weather["advisory_only"])
        self.assertFalse(weather["wearing_claim"])
        self.assertFalse(weather["carry_claim"])


if __name__ == "__main__":
    unittest.main()
