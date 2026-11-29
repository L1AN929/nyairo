#!/usr/bin/env python3
"""v0.9 Section 21 dynamic world loop, storefront bounds & lived-memory tests.

Covers (all with ``llm_calls == 0``):
1. Strict zero-write projections on absent roots: public store signals,
   refresh-window checks, dynamic shop/event opportunities and daily-living
   milestone sync never create files, dirs or ``.lock`` files.
2. Public store signals include only safe placed-order fields (never
   ``private_note`` or other private context) and wash through ``anti_spoil_guard``.
3. Deterministic per-tier / per-category price & stock bounds that never mutate
   the caller's candidate item.
4. ``settle_dynamic_item_consumption`` preserves aroma / taste notes in the
   canonical lived-memory record and is idempotent on repeat.
5. ``settle_dynamic_event_participation`` writes a participation receipt and
   memory exactly once, deduplicates repeats, and respects the Forget Barrier.
6. ``sync_daily_living_milestones_to_memory`` settles real completed milestones
   and deduplicates on rerun.
7. All four owned files stay pure LF, UTF-8 without BOM, zero emoji and free of
   hardcoded third-person / subject-name characters.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
import unicodedata
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
for _p in (
    REPO_ROOT,
    REPO_ROOT / "components",
    REPO_ROOT / "components" / "world" / "scripts",
    REPO_ROOT / "components" / "life" / "scripts",
):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import v02_representation_lease_forget as rlf  # noqa: E402
import v02_v03_daily_loop_bridge as bridge  # noqa: E402
import world_content_catalog as catalog  # noqa: E402
import world_content_generator as generator  # noqa: E402

OWNED_FILES = (
    REPO_ROOT / "components" / "world" / "scripts" / "world_content_generator.py",
    REPO_ROOT / "components" / "life" / "scripts" / "lived_memory_sink.py",
    REPO_ROOT / "components" / "life" / "scripts" / "v02_v03_daily_loop_bridge.py",
    Path(__file__).resolve(),
)

NOW_MORNING = "2026-11-23T12:00:00+08:00"
NOW_EVENING = "2026-11-23T19:30:00+08:00"


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def _snapshot_tree(root: Path) -> dict[str, tuple[int, int]]:
    snapshot: dict[str, tuple[int, int]] = {}
    if not root.exists():
        return snapshot
    for path in sorted(root.rglob("*")):
        try:
            stat = path.lstat()
        except OSError:
            continue
        snapshot[path.relative_to(root).as_posix()] = (stat.st_size, stat.st_mtime_ns)
    return snapshot


def _catalog_state(
    *,
    store_id: str = "tea_house",
    cooldowns: dict[str, str] | None = None,
    updated_at: str | None = NOW_MORNING,
) -> dict[str, Any]:
    return {
        "schema": catalog.SCHEMA,
        "revision": 1,
        "updated_at": updated_at,
        "items": {
            "itm_tea_01": {
                "catalog_item_id": "itm_tea_01",
                "template_id": "drink_warm",
                "store_id": store_id,
                "name_cn": "雨前明前绿茶",
                "description_cn": "当季头茬细嫩茶叶现冲的热茶",
                "category": "drink",
                "price_tier": "standard",
                "price": 360,
                "stock_initial": 4,
                "stock_remaining": 3,
                "aroma_cn": "清浅豆香",
                "taste_note_cn": "回甘利落微涩",
                "season": "spring",
            }
        },
        "events": {
            "evt_tea_01": {
                "event_id": "evt_tea_01",
                "template_id": "tea_tasting",
                "venue_id": store_id,
                "title_cn": "新茶小杯试饮",
                "status": "ANNOUNCED",
                "start_at": "2026-11-23T15:00:00+08:00",
                "end_at": "2026-11-23T18:00:00+08:00",
                "season": "spring",
            }
        },
        "store_cooldowns": dict(cooldowns or {}),
        "operations": {},
        "committed_op_ring": [],
        "next_op_seq": 0,
        "evicted_up_to_revision": 0,
    }


class _TempRootTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()


class ZeroWriteProjectionTests(_TempRootTestCase):
    def test_absent_public_store_signals_zero_write(self) -> None:
        before = _snapshot_tree(self.root)
        signals = generator.collect_public_store_signals_zero_write(self.root, "tea_house")
        self.assertTrue(signals["ok"])
        self.assertTrue(signals["zero_write"])
        self.assertEqual(signals["source"], "absent")
        self.assertEqual(signals["public_placed_orders_only"], [])
        self.assertEqual(signals["store_sales_counts"], {})
        self.assertEqual(signals["llm_calls"], 0)
        self.assertEqual(before, _snapshot_tree(self.root))

    def test_absent_refresh_window_is_false_zero_write(self) -> None:
        before = _snapshot_tree(self.root)
        due = generator.is_refresh_window_due_zero_write(
            self.root, "tea_house", NOW_MORNING, interval_hours=24
        )
        self.assertFalse(due)
        self.assertEqual(before, _snapshot_tree(self.root))

    def test_absent_dynamic_opportunities_zero_write(self) -> None:
        before = _snapshot_tree(self.root)
        result = bridge.read_dynamic_shop_and_event_opportunities_zero_write(
            self.root, now_iso=NOW_MORNING
        )
        self.assertTrue(result["zero_write"])
        self.assertEqual(result["shop_items"], [])
        self.assertEqual(result["events"], [])
        self.assertEqual(result["llm_calls"], 0)
        self.assertEqual(before, _snapshot_tree(self.root))

    def test_absent_daily_living_sync_zero_write(self) -> None:
        before = _snapshot_tree(self.root)
        result = bridge.sync_daily_living_milestones_to_memory(
            self.root, now_iso=NOW_EVENING
        )
        self.assertTrue(result["ok"])
        self.assertTrue(result["zero_write"])
        self.assertEqual(result["settled"], 0)
        self.assertEqual(result["reason_code"], "DAILY_LIVING_ABSENT")
        self.assertEqual(before, _snapshot_tree(self.root))


class PublicStoreSignalTests(_TempRootTestCase):
    def _write_orders(self) -> None:
        _write_json(
            self.root / "world" / "npc_commitments_state.json",
            {
                "schema": "world.v09.npc_commitments.v1",
                "commitments": {
                    "cmt_bookstore_01": {
                        "commitment_id": "cmt_bookstore_01",
                        "kind": "BOOK_OR_ITEM_RESERVATION",
                        "venue_id": "bookstore",
                        "title_cn": "旧港素描册",
                        "state": "ORDERED",
                        "arrival_due_at": NOW_MORNING,
                        "private_note": "这条私人备注不应外泄",
                    },
                    "cmt_bookstore_02": {
                        "commitment_id": "cmt_bookstore_02",
                        "kind": "BOOK_OR_ITEM_RESERVATION",
                        "venue_id": "cafe",
                        "title_cn": "别家店的预订",
                        "state": "ORDERED",
                    },
                    "cmt_appointment_01": {
                        "commitment_id": "cmt_appointment_01",
                        "kind": "SCHEDULED_APPOINTMENT",
                        "venue_id": "bookstore",
                        "title_cn": "不是预订",
                        "state": "PLANNED",
                    },
                },
            },
        )

    def test_public_orders_include_safe_fields_only(self) -> None:
        self._write_orders()
        signals = generator.collect_public_store_signals_zero_write(
            self.root, "bookstore"
        )
        self.assertEqual(signals["source"], "present")
        self.assertEqual(len(signals["public_placed_orders_only"]), 1)
        order = signals["public_placed_orders_only"][0]
        self.assertEqual(order["item_title_cn"], "旧港素描册")
        self.assertEqual(order["status"], "ORDERED")
        self.assertNotIn("private_note", order)
        self.assertNotIn("private_note", json.dumps(signals, ensure_ascii=False))

    def test_sales_counts_derive_from_store_items(self) -> None:
        _write_json(self.root / "world" / "dynamic_content_catalog.json", _catalog_state())
        _write_json(
            self.root / "world" / "world_property_economy.json",
            {
                "transactions": [
                    {"direction": "DEBIT", "catalog_item_id": "itm_tea_01"},
                    {"direction": "DEBIT", "catalog_item_id": "itm_tea_01"},
                    {"direction": "DEBIT", "catalog_item_id": "other_store_item"},
                    {"direction": "CREDIT", "catalog_item_id": "itm_tea_01"},
                ]
            },
        )
        signals = generator.collect_public_store_signals_zero_write(
            self.root, "tea_house"
        )
        self.assertEqual(signals["store_sales_counts"], {"itm_tea_01": 2})

    def test_anti_spoil_guard_blocks_poisoned_payload(self) -> None:
        with self.assertRaises(generator.AntiSpoilViolationError):
            generator.anti_spoil_guard(
                {"store_id": "tea_house", "public_placed_orders_only": [], "private_note": "x"}
            )
        with self.assertRaises(generator.AntiSpoilViolationError):
            generator.anti_spoil_guard(
                {
                    "store_id": "tea_house",
                    "public_placed_orders_only": [
                        {"order_id": "o1", "everyday_desires": ["hidden"]}
                    ],
                }
            )


class CatalogBoundsTests(unittest.TestCase):
    def test_bounds_are_deterministic_and_do_not_mutate_input(self) -> None:
        item = {
            "name_cn": "雨前明前绿茶",
            "category": "drink",
            "price_tier": "standard",
            "price": 999_999,
            "stock": 0,
        }
        original = json.loads(json.dumps(item))
        first = generator.apply_catalog_price_stock_bounds(item, store_tier="neighborhood")
        second = generator.apply_catalog_price_stock_bounds(item, store_tier="neighborhood")
        self.assertEqual(first, second)
        self.assertEqual(item, original)
        self.assertGreaterEqual(first["price"], 320)
        self.assertLessEqual(first["price"], 480)
        self.assertEqual(first["price"], first["price_jpy"])
        self.assertGreaterEqual(first["stock"], 2)
        self.assertEqual(first["stock"], first["initial_stock"])

    def test_store_tier_scales_price_and_stock(self) -> None:
        item = {"name_cn": "手冲热饮", "category": "drink", "price_tier": "standard"}
        corner = generator.apply_catalog_price_stock_bounds(item, store_tier="corner")
        boutique = generator.apply_catalog_price_stock_bounds(item, store_tier="boutique")
        self.assertLess(corner["price"], boutique["price"])
        self.assertGreaterEqual(corner["stock"], boutique["stock"])

    def test_unknown_tier_falls_back_to_neighborhood(self) -> None:
        item = {"name_cn": "热饮", "category": "drink"}
        fallback = generator.apply_catalog_price_stock_bounds(item, store_tier="unknown")
        default = generator.apply_catalog_price_stock_bounds(item, store_tier="neighborhood")
        self.assertEqual(fallback, default)


class DynamicItemSettlementTests(_TempRootTestCase):
    ITEM = {
        "item_id": "itm_tea_01",
        "name_cn": "雨前明前绿茶",
        "store_id": "tea_house",
        "aroma_cn": "清浅豆香",
        "taste_note_cn": "回甘利落微涩",
        "sweetness_cn": "几乎不甜",
        "warmth_cn": "温热",
        "ingredients_cn": ["头茬绿茶", "山泉水"],
    }

    def _recall_state(self) -> dict[str, Any]:
        path = self.root / "memory" / "v02_recall_projection_state.json"
        return json.loads(path.read_text(encoding="utf-8"))

    def test_settles_sensory_memory_once(self) -> None:
        result = bridge.settle_dynamic_item_consumption(
            self.root, self.ITEM, now_iso=NOW_MORNING
        )
        self.assertTrue(result["ok"])
        self.assertTrue(result["settled"])
        self.assertFalse(result["blocked"])
        self.assertEqual(result["domain"], "v09_world_event")
        self.assertEqual(result["llm_calls"], 0)

        state = self._recall_state()
        record = state["memories"][result["memory_id"]]
        self.assertIn("清浅豆香", record["exact_detail"])
        self.assertIn("回甘利落微涩", record["exact_detail"])
        self.assertIn("头茬绿茶", record["exact_detail"])
        self.assertEqual(record["episode_key"], result["episode_key"])
        self.assertEqual(record["category"], "动态好物与活动")

    def test_repeat_is_idempotent(self) -> None:
        bridge.settle_dynamic_item_consumption(self.root, self.ITEM, now_iso=NOW_MORNING)
        snapshot = _snapshot_tree(self.root)
        repeat = bridge.settle_dynamic_item_consumption(
            self.root, self.ITEM, now_iso=NOW_MORNING
        )
        self.assertTrue(repeat["duplicate"])
        self.assertFalse(repeat["settled"])
        self.assertEqual(snapshot, _snapshot_tree(self.root))

    def test_forget_barrier_blocks_with_zero_writes(self) -> None:
        code, res = rlf.submit_forget_command(
            self.root,
            command_text="删掉这条品尝记录",
            operation_id="op_forget_dyn_item_01",
            explicit_scope=["itm_tea_01"],
            explicit_confirmation=True,
            now_iso=NOW_MORNING,
        )
        self.assertEqual(code, 200, res)

        before = _snapshot_tree(self.root)
        result = bridge.settle_dynamic_item_consumption(
            self.root, self.ITEM, now_iso=NOW_MORNING
        )
        self.assertTrue(result["blocked"])
        self.assertFalse(result["settled"])
        self.assertEqual(result["reason_code"], "FORGET_BARRIER_BLOCKED")
        self.assertFalse(result["ok"])
        self.assertEqual(before, _snapshot_tree(self.root))
        self.assertFalse((self.root / "memory").exists())


class DynamicEventParticipationTests(_TempRootTestCase):
    EVENT = {
        "event_id": "evt_tea_01",
        "event_kind": "tea_tasting",
        "title_cn": "新茶小杯试饮",
        "location_cn": "tea_house",
    }

    def test_participation_receipt_and_memory_once(self) -> None:
        result = bridge.settle_dynamic_event_participation(
            self.root, self.EVENT, note_cn="喝到第二泡才回甘", now_iso=NOW_MORNING
        )
        self.assertTrue(result["ok"])
        self.assertTrue(result["settled"])
        self.assertFalse(result["duplicate"])
        receipt_path = self.root / "life" / "v09_world_event_participation.json"
        receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
        entry = receipt["receipts"]["evt_tea_01:2026-11-23"]
        self.assertEqual(entry["event_id"], "evt_tea_01")
        self.assertEqual(entry["event_kind"], "tea_tasting")
        self.assertEqual(entry["title_cn"], "新茶小杯试饮")
        self.assertEqual(entry["location_cn"], "tea_house")
        self.assertEqual(entry["participated_at"], NOW_MORNING)
        self.assertIn("喝到第二泡才回甘", entry["note_cn"])

    def test_repeat_participation_is_deduplicated(self) -> None:
        bridge.settle_dynamic_event_participation(
            self.root, self.EVENT, now_iso=NOW_MORNING
        )
        snapshot = _snapshot_tree(self.root)
        repeat = bridge.settle_dynamic_event_participation(
            self.root, self.EVENT, now_iso=NOW_MORNING
        )
        self.assertTrue(repeat["duplicate"])
        self.assertFalse(repeat["settled"])
        self.assertEqual(snapshot, _snapshot_tree(self.root))

    def test_forget_barrier_blocks_participation(self) -> None:
        code, res = rlf.submit_forget_command(
            self.root,
            command_text="删掉这場活动记录",
            operation_id="op_forget_dyn_event_01",
            explicit_scope=["evt_tea_01"],
            explicit_confirmation=True,
            now_iso=NOW_MORNING,
        )
        self.assertEqual(code, 200, res)

        before = _snapshot_tree(self.root)
        result = bridge.settle_dynamic_event_participation(
            self.root, self.EVENT, now_iso=NOW_MORNING
        )
        self.assertTrue(result["blocked"])
        self.assertEqual(result["reason_code"], "FORGET_BARRIER_BLOCKED")
        self.assertEqual(before, _snapshot_tree(self.root))
        self.assertFalse((self.root / "life" / "v09_world_event_participation.json").exists())


class DailyLivingMilestoneTests(_TempRootTestCase):
    def _write_daily_living_state(self) -> None:
        _write_json(
            self.root / "life" / "v09_daily_living_state.json",
            {
                "schema": "life.v09.daily_living.v1",
                "revision": 1,
                "created_at": "2026-11-23T07:00:00+08:00",
                "updated_at": "2026-11-23T19:00:00+08:00",
                "day_counters": {
                    "local_date": "2026-11-23",
                    "meals_today": 3,
                    "classes_done_today": 0,
                    "study_done_today": 0,
                    "treats_today": 1,
                },
                "treats": [
                    {
                        "item_name_cn": "红豆小糕",
                        "note_cn": "微甜绵软",
                        "recorded_at": "2026-11-23T15:00:00+08:00",
                    }
                ],
                "partner_notes": [
                    {
                        "kind": "outing_note",
                        "note_cn": "回来路上看到猫在檐下躲雨",
                        "recorded_at": "2026-11-23T16:00:00+08:00",
                    }
                ],
            },
        )

    def test_settles_done_milestones_and_deduplicates(self) -> None:
        self._write_daily_living_state()
        first = bridge.sync_daily_living_milestones_to_memory(
            self.root, now_iso=NOW_EVENING
        )
        self.assertTrue(first["ok"])
        self.assertFalse(first["zero_write"])
        self.assertGreaterEqual(first["settled"], 4)
        self.assertLessEqual(first["scanned"], 6)
        self.assertEqual(first["blocked"], 0)

        second = bridge.sync_daily_living_milestones_to_memory(
            self.root, now_iso=NOW_EVENING
        )
        self.assertEqual(second["settled"], 0)
        self.assertEqual(second["blocked"], 0)
        self.assertGreaterEqual(second["deduped"], first["settled"])

    def test_absent_state_short_circuits_without_projection(self) -> None:
        result = bridge.sync_daily_living_milestones_to_memory(
            self.root, now_iso=NOW_EVENING
        )
        self.assertEqual(result["reason_code"], "DAILY_LIVING_ABSENT")
        self.assertFalse((self.root / "life").exists())


class Wave4Section21HardeningTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="v09-w4-s21-")
        self.root = Path(self._tmp.name)
        (self.root / "world" / "state").mkdir(parents=True, exist_ok=True)
        (self.root / "life").mkdir(parents=True, exist_ok=True)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_01_meal_pool_strictly_meat_free_and_bounds_clean_without_price_jpy(self) -> None:
        pool_text = json.dumps(generator._MEAL_POOL, ensure_ascii=False)
        for bad in ("\u57f9\u6839", "\u725b\u8089", "\u732a\u8089", "\u9e21\u8089", "\u706b\u817f"):
            self.assertNotIn(bad, pool_text)

        bounded = generator.apply_catalog_price_stock_bounds(
            {"template_id": "snack_portable", "store_id": "tea_house", "name_cn": "土豆玉米奶油浓汤杯", "category": "snack", "price": 99999, "stock": 999},
            store_tier="neighborhood",
        )
        self.assertIn("price_jpy", bounded)
        clean_row = {
            k: bounded[k]
            for k in ("template_id", "store_id", "name_cn", "category", "price_tier", "price", "stock", "initial_stock", "stock_initial")
            if k in bounded
        }
        res = catalog.register_catalog_batch(
            self.root,
            items=[clean_row],
            events=[],
            source_kind="llm_scoped_generation",
            trigger_reason="wave4_bounds",
            operation_key="op_w4_bounds",
            now_iso=NOW_MORNING,
            allowed_store_ids=("tea_house",),
            allowed_venue_ids=("tea_house",),
        )
        self.assertTrue(res["ok"], res)
        self.assertEqual(len(res["registered_items"]), 1)

    def test_02_store_state_reads_world_state_dir_and_empty_store_sales_isolated(self) -> None:
        (self.root / "world" / "state" / "world_property_economy.json").write_text(
            json.dumps(
                {
                    "ledger": [
                        {"kind": "DEBIT", "item_id": "other_store_item", "amount": 500, "at": NOW_MORNING},
                    ]
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        sig = generator.collect_public_store_signals_zero_write(self.root, "empty_tea_house")
        self.assertTrue(sig["zero_write"])
        self.assertEqual(sig.get("recent_sales_counts") or {}, {})

    def test_03_opportunities_respect_barrier_fail_closed(self) -> None:
        (self.root / "world" / "storefront_batches").mkdir(parents=True, exist_ok=True)
        (self.root / "world" / "storefront_batches" / "sample.json").write_text(
            json.dumps({"items": [{"name_cn": "乌龙奶茶"}]}, ensure_ascii=False),
            encoding="utf-8",
        )
        link = self.root / "world" / "dynamic_content_catalog.json"
        if hasattr(link, "symlink_to"):
            try:
                link.symlink_to(self.root / "missing_target.json")
            except OSError:
                self.skipTest("symlink not permitted")
            opp = bridge.read_dynamic_shop_and_event_opportunities_zero_write(self.root, now_iso=NOW_MORNING)
            self.assertTrue(opp.get("barrier_fail_closed"))
            self.assertEqual(opp.get("shop_items"), [])
            self.assertEqual(opp.get("events"), [])

    def test_04_two_chinese_courses_same_day_produce_distinct_milestones(self) -> None:
        from components.life.scripts import v09_daily_living_routine as routine

        routine.apply_daily_living_action(
            self.root,
            {
                "action": "update_timetable",
                "weekday": 1,
                "courses": [
                    {"title": "现代视觉与设计史", "start_hm": "10:00", "end_hm": "11:35", "location_cn": "教学楼教室"},
                    {"title": "插画色彩构成", "start_hm": "14:00", "end_hm": "15:55", "location_cn": "教学楼教室"},
                ],
            },
            actor_side="partner",
            now_iso="2026-11-23T08:00:00+08:00",
        )
        routine.apply_daily_living_action(
            self.root,
            {"action": "bring_meal_treat", "treat_cn": "热豆浆"},
            actor_side="partner",
            now_iso="2026-11-23T08:05:00+08:00",
        )
        # Monday seeded schedule has 2 Chinese courses ending at 11:35 and 15:55; sync at 16:10
        res = bridge.sync_daily_living_milestones_to_memory(self.root, now_iso="2026-11-23T16:10:00+08:00")
        self.assertTrue(res["ok"])
        recall_path = self.root / "memory" / "v02_recall_projection_state.json"
        doc = json.loads(recall_path.read_text(encoding="utf-8"))
        blob = json.dumps(doc, ensure_ascii=False)
        self.assertIn("现代视觉与设计史", blob)
        self.assertIn("插画色彩构成", blob)

    def test_05_wave10_custom_price_bounded_and_evening_classes_notes_never_starved(self) -> None:
        from components.life.scripts import v09_daily_living_routine as routine

        reg = generator.generate_world_content_batch(
            self.root,
            store_id="tea_stall",
            trigger_reason="TEST_CUSTOM_PRICE",
            operation_key="op_w10_custom_price_1",
            world_context={"store_tier": "corner"},
            llm_proposal_fn=lambda _ctx: {
                "items": [
                    {
                        "template_id": "drink_warm",
                        "price_tier": "budget",
                        "name_cn": "热桂花乌龙",
                        "aroma_cn": "清甜桂花香",
                        "custom_price": 49999,
                        "stock_remaining": 0,
                    }
                ],
                "events": [],
            },
            now_iso="2026-11-23T09:00:00+08:00",
            force_cooldown_bypass=True,
        )
        self.assertTrue(reg["ok"])
        self.assertEqual(len(reg["registered_items"]), 1)
        stored = reg["registered_items"][0]
        self.assertLessEqual(int(stored["price"]), 760)
        self.assertGreater(int(stored["stock_remaining"]), 0)
        self.assertNotIn("custom_price", stored)

        # Evening with 3 meals + 3 treats + 2 classes + 2 same-minute partner notes: classes & notes must not starve.
        routine.apply_daily_living_action(
            self.root,
            {
                "action": "update_timetable",
                "weekday": 1,
                "courses": [
                    {"title": "现代视觉与设计史", "start_hm": "10:00", "end_hm": "11:35", "location_cn": "教学楼教室"},
                    {"title": "插画色彩构成", "start_hm": "14:00", "end_hm": "15:55", "location_cn": "教学楼教室"},
                ],
            },
            actor_side="partner",
            now_iso="2026-11-23T08:00:00+08:00",
        )
        for idx, snack in enumerate(("热豆浆", "烤红薯", "草莓酸奶碗")):
            routine.apply_daily_living_action(
                self.root,
                {"action": "bring_meal_treat", "treat_cn": snack},
                actor_side="partner",
                now_iso=f"2026-11-23T19:0{idx}:00+08:00",
            )
        routine.apply_daily_living_action(
            self.root,
            {"action": "leave_outing_note", "note_cn": "记得带伞"},
            actor_side="partner",
            now_iso="2026-11-23T19:05:10+08:00",
        )
        routine.apply_daily_living_action(
            self.root,
            {"action": "leave_outing_note", "note_cn": "路上慢走"},
            actor_side="partner",
            now_iso="2026-11-23T19:05:40+08:00",
        )
        first = bridge.sync_daily_living_milestones_to_memory(self.root, now_iso="2026-11-23T19:10:00+08:00")
        second = bridge.sync_daily_living_milestones_to_memory(self.root, now_iso="2026-11-23T19:11:00+08:00")
        self.assertTrue(first["ok"])
        self.assertTrue(second["ok"])
        recall_path = self.root / "memory" / "v02_recall_projection_state.json"
        blob = recall_path.read_text(encoding="utf-8")
        self.assertIn("现代视觉与设计史", blob)
        self.assertIn("记得带伞", blob)
        self.assertIn("路上慢走", blob)


class SourceHygieneTests(unittest.TestCase):
    def test_owned_files_pure_lf_no_bom_zero_emoji_neutral_ta(self) -> None:
        pronoun_female = chr(0x5979)
        pronoun_male = chr(0x4ED6)
        subject_name = chr(0x5343) + chr(0x4EE3)
        for path in OWNED_FILES:
            raw = path.read_bytes()
            self.assertNotIn(b"\r", raw, f"{path.name} must be pure LF")
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), f"{path.name} has a BOM")
            text = raw.decode("utf-8")
            self.assertEqual(text.count(pronoun_female), 0, f"{path.name} has a pronoun")
            self.assertEqual(text.count(pronoun_male), 0, f"{path.name} has a pronoun")
            self.assertEqual(text.count(subject_name), 0, f"{path.name} has a subject name")
            emojis = [ch for ch in text if unicodedata.category(ch) == "So"]
            self.assertEqual(emojis, [], f"{path.name} contains unicode.So characters")


if __name__ == "__main__":
    unittest.main()
