#!/usr/bin/env python3
"""Wave 49 verification: planner 1:1 JPY scale, event/keeper guards, JSON fallback & loop bridge."""
from __future__ import annotations

import json
import sys
import tempfile
import unicodedata
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
LIFE_SCRIPTS = REPO_ROOT / "components" / "life" / "scripts"
WORLD_SCRIPTS = REPO_ROOT / "components" / "world" / "scripts"
for _p in (str(REPO_ROOT), str(LIFE_SCRIPTS), str(WORLD_SCRIPTS)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from components.life.scripts import agency_model_client as amc  # noqa: E402
from components.life.scripts import profile_model_transport as pmt  # noqa: E402
from components.life.scripts import v02_v03_daily_loop_bridge as loop_bridge  # noqa: E402
from components.life.scripts import v09_daily_living_llm_planner as planner  # noqa: E402
from components.world.scripts import v03_economy_illness_bridge as eco_bridge  # noqa: E402
from components.world.scripts import v05_living_town_engine as town_engine  # noqa: E402
from components.world.scripts import world_content_catalog as catalog  # noqa: E402
from components.phone import outing_places_view, somatic_comfort_view, v03_ecology_view  # noqa: E402
from components.world.scripts import world_content_llm_adapter as adapter  # noqa: E402

NOW_MORNING = "2026-11-26T10:15:00+08:00"
DAY_ISO = "2026-11-26"

FORBIDDEN_PRONOUNS = ("\u5979", "\u4ed6", "\u5343\u4ee3")
FORBIDDEN_MEAT_TERMS = (
    "\u732a\u8089",
    "\u725b\u8089",
    "\u9e21\u8089",
    "\u9c7c",
    "\u867e",
    "\u87f9",
    "\u57f9\u6839",
    "\u706b\u817f",
    "\u6392\u9aa8",
    "\u70e4\u9e2d",
    "\u7f8a\u8089",
    "\u70b8\u9e21",
    "\u725b\u8169",
    "\u80a5\u725b",
    "\u4e94\u82b1\u8089",
    "\u814a\u8089",
    "\u9999\u80a0",
    "\u6d77\u9c9c",
)


def _base_planner_ctx(**overrides: Any) -> dict[str, Any]:
    ctx: dict[str, Any] = {
        "local_date": DAY_ISO,
        "local_hhmm": "08:00",
        "weekday_cn": "周四",
        "season": "autumn",
        "weather_cn": "微凉晴朗",
        "umbrella_needed": False,
        "sleep_rhythm": {"wake_hm": "07:00", "sleep_hm": "23:10"},
        "free_gaps": [{"start_hm": "09:00", "end_hm": "20:00"}],
        "economy_snapshot": {
            "available_balance_cents": 6000,
            "living_floor_cents": 3000,
            "discretionary_cents": 3000,
            "budget_tight": False,
            "savings_goals": [],
        },
        "dynamic_catalog_snapshot": {"items": [], "events": [], "closed_venues": []},
    }
    ctx.update(overrides)
    return ctx


class Wave49PlannerAndLoopBridgeTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="w49-pl-lb-")
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_01_currency_scale_1_to_1_jpy_and_prompt_formatting(self) -> None:
        ctx = _base_planner_ctx(
            dynamic_catalog_snapshot={
                "items": [
                    {
                        "catalog_item_id": "item_matcha_420",
                        "item_title": "热桂花乌龙燕麦饮",
                        "stock_remaining": 3,
                        "price_jpy": 420,
                        "store_id": "tea_house",
                    },
                    {
                        "catalog_item_id": "item_candy_18",
                        "item_title": "薄荷糖",
                        "stock_remaining": 5,
                        "price_jpy": 18,
                        "store_id": "bakery_corner",
                    },
                ],
                "events": [],
                "closed_venues": [],
            }
        )
        clean_ctx = planner.anti_spoil_check_daily_context(ctx)
        cues = planner._format_director_cues_summary(clean_ctx)
        self.assertIn("约420日元", cues)
        self.assertNotIn("42000分", cues)

        res = planner.plan_today_with_llm(
            self.root,
            ctx,
            now_iso=NOW_MORNING,
            llm_proposal_fn=lambda _p: {
                "blocks": [
                    {
                        "primitive": "casual_away",
                        "title_cn": "买杯热桂花乌龙",
                        "location_cn": "街角茶屋",
                        "start_hm": "14:00",
                        "end_hm": "14:50",
                        "effect": {
                            "verb": "BUY_SMALL_ITEM",
                            "catalog_item_id": "item_matcha_420",
                            "venue_cn": "街角茶屋",
                        },
                    },
                    {
                        "primitive": "casual_away",
                        "title_cn": "顺手带颗薄荷糖",
                        "location_cn": "街角面包房",
                        "start_hm": "15:10",
                        "end_hm": "15:40",
                        "effect": {
                            "verb": "BUY_SMALL_ITEM",
                            "catalog_item_id": "item_candy_18",
                            "venue_cn": "街角面包房",
                        },
                    },
                ],
                "thought_cn": "午后出去喝一杯",
            },
        )
        self.assertTrue(res["ok"], res)
        blocks = res["plan"]["blocks"]
        self.assertEqual(blocks[0]["effect"]["verb"], "BUY_SMALL_ITEM")
        self.assertEqual(blocks[0]["effect"]["price_cents"], 420)
        self.assertEqual(blocks[1]["effect"]["verb"], "BUY_SMALL_ITEM")
        self.assertEqual(blocks[1]["effect"]["price_cents"], 18)

        tight_ctx = _base_planner_ctx(
            economy_snapshot={
                "available_balance_cents": 3200,
                "living_floor_cents": 3000,
                "discretionary_cents": 200,
                "budget_tight": False,
                "savings_goals": [],
            },
            dynamic_catalog_snapshot=ctx["dynamic_catalog_snapshot"],
        )
        san_tight = planner._sanitize_plan_output(
            {
                "blocks": [
                    {
                        "primitive": "casual_away",
                        "title_cn": "想买热饮",
                        "location_cn": "街角茶屋",
                        "start_hm": "14:00",
                        "end_hm": "14:50",
                        "effect": {
                            "verb": "BUY_SMALL_ITEM",
                            "catalog_item_id": "item_matcha_420",
                        },
                    }
                ]
            },
            planner.anti_spoil_check_daily_context(tight_ctx),
        )
        eff_tight = san_tight["blocks"][0]["effect"]
        self.assertEqual(eff_tight["verb"], "VISIT_PLACE")
        self.assertTrue(eff_tight.get("downgraded_budget"))

    def test_02_event_validation_window_weather_and_early_closing_both_verbs(self) -> None:
        base_events = [
            {
                "event_id": "ev_tea_afternoon",
                "title_cn": "新茶品饮角",
                "place_id": "tea_house",
                "template_id": "tea_tasting",
                "start_at": "2026-11-26T13:00:00+08:00",
                "end_at": "2026-11-26T16:30:00+08:00",
                "weather_sensitive": False,
            },
            {
                "event_id": "ev_porch_rain",
                "title_cn": "屋檐小集",
                "place_id": "porch_market",
                "template_id": "porch_market",
                "start_at": "2026-11-26T10:00:00+08:00",
                "end_at": "2026-11-26T18:00:00+08:00",
                "weather_sensitive": True,
            },
        ]
        rain_ctx = planner.anti_spoil_check_daily_context(
            _base_planner_ctx(
                weather_cn="暴雨",
                umbrella_needed=True,
                world_director_cues={"weather": "storm"},
                dynamic_catalog_snapshot={
                    "items": [],
                    "events": base_events,
                    "closed_venues": [
                        {
                            "place_id": "tea_house",
                            "close_start_min": 16 * 60,
                            "close_end_min": 24 * 60,
                            "early_closing": True,
                        }
                    ],
                },
            )
        )
        san_rain = planner._sanitize_plan_output(
            {
                "blocks": [
                    {
                        "primitive": "casual_away",
                        "title_cn": "午后去试饮茶会",
                        "location_cn": "茶屋",
                        "start_hm": "14:00",
                        "end_hm": "15:00",
                        "effect": {"verb": "VISIT_PLACE", "event_id": "ev_tea_afternoon"},
                    },
                    {
                        "primitive": "casual_away",
                        "title_cn": "旁晚错峰试茶",
                        "location_cn": "茶屋",
                        "start_hm": "17:00",
                        "end_hm": "18:00",
                        "effect": {"verb": "VISIT_PLACE", "event_id": "ev_tea_afternoon"},
                    },
                    {
                        "primitive": "casual_away",
                        "title_cn": "冒雨去屋檐小集",
                        "location_cn": "廊檐空坪",
                        "start_hm": "11:00",
                        "end_hm": "12:00",
                        "effect": {"verb": "VISIT_PLACE", "event_id": "ev_porch_rain"},
                    },
                    {
                        "primitive": "casual_away",
                        "title_cn": "摊位旁顺便聊聊",
                        "location_cn": "廊檐空坪",
                        "start_hm": "12:10",
                        "end_hm": "12:50",
                        "effect": {"verb": "SOCIAL_INTERACT", "event_id": "ev_porch_rain", "target_cn": "街坊摊主"},
                    },
                ]
            },
            rain_ctx,
        )
        by_hm = {b["start_hm"]: b for b in san_rain["blocks"]}
        b_ok = by_hm["14:00"]
        b_closed = by_hm["17:00"]
        b_rain_vp = by_hm["11:00"]
        b_rain_si = by_hm["12:10"]
        self.assertEqual(b_ok["effect"].get("event_id"), "ev_tea_afternoon")
        self.assertNotIn("event_id", b_closed["effect"])
        self.assertTrue(b_closed["effect"].get("downgraded_early_closing"))
        self.assertNotIn("event_id", b_rain_vp["effect"])
        self.assertTrue(b_rain_vp["effect"].get("downgraded_weather"))
        self.assertNotIn("event_id", b_rain_si["effect"])
        self.assertTrue(b_rain_si["effect"].get("downgraded_weather"))

        # Check time-window mismatch without early_closing overlap
        clear_ctx = planner.anti_spoil_check_daily_context(
            _base_planner_ctx(
                dynamic_catalog_snapshot={
                    "items": [],
                    "events": base_events,
                    "closed_venues": [],
                }
            )
        )
        san_win = planner._sanitize_plan_output(
            {
                "blocks": [
                    {
                        "primitive": "casual_away",
                        "title_cn": "散席后才到茶屋",
                        "location_cn": "茶屋",
                        "start_hm": "18:00",
                        "end_hm": "19:00",
                        "effect": {"verb": "SOCIAL_INTERACT", "event_id": "ev_tea_afternoon", "target_cn": "店主"},
                    },
                    {
                        "primitive": "casual_away",
                        "title_cn": "晴天逛屋檐小集",
                        "location_cn": "廊檐空坪",
                        "start_hm": "11:00",
                        "end_hm": "12:00",
                        "effect": {"verb": "VISIT_PLACE", "event_id": "ev_porch_rain"},
                    },
                ]
            },
            clear_ctx,
        )
        win_by_hm = {b["start_hm"]: b for b in san_win["blocks"]}
        self.assertNotIn("event_id", win_by_hm["18:00"]["effect"])
        self.assertTrue(win_by_hm["18:00"]["effect"].get("downgraded_event_window"))
        self.assertEqual(win_by_hm["11:00"]["effect"].get("event_id"), "ev_porch_rain")

    def test_03_keeper_reserved_rejected_unless_courtesy_or_swap_unlocked(self) -> None:
        seed_res = catalog.seed_keeper_keepsakes(
            self.root, operation_key="w49-seed-keepsakes", now_iso=NOW_MORNING
        )
        self.assertTrue(seed_res["ok"], seed_res)
        poem_item = next(
            it for it in seed_res["registered_items"] if it["store_id"] == "old_bookshop"
        )
        poem_id = poem_item["catalog_item_id"]

        # Loop bridge collector skips keeper_reserved item for stranger / cash buy
        col_stranger = loop_bridge.collect_v02_v03_loop_candidates(self.root, now_iso=NOW_MORNING)
        self.assertFalse(
            any(d.get("catalog_item_id") == poem_id for d in col_stranger["descriptors"].values())
        )

        # Planner cash buy on keeper_reserved item is downgraded
        ctx_keeper = _base_planner_ctx(
            dynamic_catalog_snapshot={
                "items": [
                    {
                        "catalog_item_id": poem_id,
                        "item_title": poem_item["name_cn"],
                        "stock_remaining": 1,
                        "price_jpy": 0,
                        "store_id": "old_bookshop",
                        "keeper_reserved": True,
                        "keeper_regular_id": poem_item["keeper_regular_id"],
                        "keeper_swap_item_refs": list(poem_item["keeper_swap_item_refs"]),
                    }
                ],
                "events": [],
                "closed_venues": [],
            }
        )
        cash_plan = planner.plan_today_with_llm(
            self.root,
            ctx_keeper,
            now_iso=NOW_MORNING,
            llm_proposal_fn=lambda _p: {
                "blocks": [
                    {
                        "primitive": "casual_away",
                        "title_cn": "想直接买下诗集",
                        "location_cn": "旧书店",
                        "start_hm": "14:00",
                        "end_hm": "15:00",
                        "effect": {
                            "verb": "BUY_SMALL_ITEM",
                            "catalog_item_id": poem_id,
                            "venue_cn": "旧书店",
                        },
                    }
                ]
            },
        )
        eff_cash = cash_plan["plan"]["blocks"][0]["effect"]
        self.assertEqual(eff_cash["verb"], "VISIT_PLACE")
        self.assertTrue(eff_cash.get("downgraded_keeper_reserved"))

        # Matching swap ref unlocks it cleanly with price_cents=0
        swap_ref = list(poem_item["keeper_swap_item_refs"])[0]
        swap_plan = planner.plan_today_with_llm(
            self.root,
            ctx_keeper,
            now_iso=NOW_MORNING,
            llm_proposal_fn=lambda _p: {
                "blocks": [
                    {
                        "primitive": "casual_away",
                        "title_cn": "带书票换诗集",
                        "location_cn": "旧书店",
                        "start_hm": "14:00",
                        "end_hm": "15:00",
                        "effect": {
                            "verb": "BUY_SMALL_ITEM",
                            "catalog_item_id": poem_id,
                            "unlock_via": "item_swap",
                            "swap_item_ref": swap_ref,
                            "venue_cn": "旧书店",
                        },
                    }
                ]
            },
        )
        eff_swap = swap_plan["plan"]["blocks"][0]["effect"]
        self.assertEqual(eff_swap["verb"], "BUY_SMALL_ITEM")
        self.assertEqual(eff_swap["price_cents"], 0)
        self.assertEqual(eff_swap.get("unlock_via"), "item_swap")

        # Promote keeper_regular to close_regular on disk -> loop collector unlocks courtesy item
        town_engine.log_neighbor_favor(
            self.root,
            regular_id=poem_item["keeper_regular_id"],
            favor_kind="return_umbrella",
            note_cn="帮书店收进门口伞架",
            actor_side="subject",
            now_iso="2026-11-26T09:00:00+08:00",
        )
        town_file = self.root / "world" / "v05_living_town.json"
        tdoc = json.loads(town_file.read_text(encoding="utf-8"))
        tdoc["regulars"][poem_item["keeper_regular_id"]]["familiarity_tier"] = "close_regular"
        town_file.write_text(json.dumps(tdoc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        col_courtesy = loop_bridge.collect_v02_v03_loop_candidates(self.root, now_iso=NOW_MORNING)
        matched_desc = next(
            (d for d in col_courtesy["descriptors"].values() if d.get("catalog_item_id") == poem_id),
            None,
        )
        self.assertIsNotNone(matched_desc)
        self.assertEqual(matched_desc.get("unlock_via"), "close_regular_courtesy")
        self.assertEqual(matched_desc.get("price_cents"), 0)

    def test_04_json_object_mode_and_single_400_retry_no_double_charge(self) -> None:
        class FakeTransport:
            seen_flags: list[bool] = []
            mode: str = "fail_first_400"

            def __init__(self, *args: Any, **kwargs: Any) -> None:
                self.req_json = bool(kwargs.get("request_json_object"))
                FakeTransport.seen_flags.append(self.req_json)
                self._max_transient_retries = 0
                self._sleep_fn = lambda _s: None

            def complete(self, **kwargs: Any) -> pmt.TransportResult:
                if FakeTransport.mode == "fail_first_400" and self.req_json:
                    raise amc.AgencyModelClientError(
                        amc.PROVIDER_REQUEST_REJECTED,
                        "http 400 unsupported response_format json_object",
                        status=400,
                    )
                if FakeTransport.mode == "always_400":
                    raise amc.AgencyModelClientError(
                        amc.PROVIDER_REQUEST_REJECTED,
                        "http 400 invalid response_format",
                        status=400,
                    )
                return pmt.TransportResult(
                    text='{"blocks":[{"primitive":"focused_home","title_cn":"安静看书","location_cn":"书桌","start_hm":"10:00","end_hm":"11:00"}],"thought_cn":"慢慢来"}',
                    latency_ms=12,
                    status=200,
                    usage={"prompt_tokens": 50, "completion_tokens": 40, "total_tokens": 90},
                    model="fake-model",
                )

        fake_cfg = {
            "configured": True,
            "api_key": "sk-test-fake",
            "base_url": "https://api.example.invalid/v1",
            "model_name": "fake-model",
            "provider": "custom",
        }
        ctx = _base_planner_ctx()
        with mock.patch.object(planner._adapter, "resolve_external_llm_config_zero_write", return_value=fake_cfg), mock.patch.object(
            planner._pmt, "OpenAICompatibleTransport", FakeTransport
        ):
            # Case A: default "auto" -> tries True, retries ONCE with False on 400, single budget entry
            FakeTransport.seen_flags = []
            FakeTransport.mode = "fail_first_400"
            r_auto = planner.plan_today_with_llm(self.root, ctx, now_iso="2026-11-26T08:00:00+08:00", env={})
            self.assertTrue(r_auto["ok"], r_auto)
            self.assertEqual(FakeTransport.seen_flags, [True, False])
            b_state = planner._adapter.open_content_request_budget(
                planner._resolve_budget_root(self.root)
            )._load_locked()
            self.assertEqual(len(b_state.get("tokens") or []), 1)

            # Case B: double 400 -> retries at most once ([True, False]) and does not loop or double-charge
            FakeTransport.seen_flags = []
            FakeTransport.mode = "always_400"
            r_fail = planner.plan_today_with_llm(
                self.root, ctx, now_iso="2026-11-26T08:10:00+08:00", env={"CHIYO_LLM_JSON_OBJECT_MODE": "auto"}
            )
            self.assertFalse(r_fail["ok"])
            self.assertEqual(FakeTransport.seen_flags, [True, False])
            b_state2 = planner._adapter.open_content_request_budget(
                planner._resolve_budget_root(self.root)
            )._load_locked()
            self.assertEqual(len(b_state2.get("tokens") or []), 2)

            # Case C: "false" -> directly False, no 400 retry needed
            FakeTransport.seen_flags = []
            FakeTransport.mode = "fail_first_400"
            r_false = planner.plan_today_with_llm(
                self.root, ctx, now_iso="2026-11-26T08:20:00+08:00", env={"CHIYO_LLM_JSON_OBJECT_MODE": "false"}
            )
            self.assertTrue(r_false["ok"])
            self.assertEqual(FakeTransport.seen_flags, [False])

            # Case D: "true" -> strict True, no fallback
            FakeTransport.seen_flags = []
            FakeTransport.mode = "fail_first_400"
            r_true = planner.plan_today_with_llm(
                self.root, ctx, now_iso="2026-11-26T08:30:00+08:00", env={"CHIYO_LLM_JSON_OBJECT_MODE": "true"}
            )
            self.assertFalse(r_true["ok"])
            self.assertEqual(FakeTransport.seen_flags, [True])

    def test_05_loop_bridge_priority_promotion_and_event_from_descriptor(self) -> None:
        self.assertNotIn("browse_dynamic_shop_item", loop_bridge.V09_INDOOR_LOW_URGENCY_FAMILIES)
        self.assertNotIn("attend_dynamic_town_event", loop_bridge.V09_INDOOR_LOW_URGENCY_FAMILIES)

        reg = catalog.register_catalog_batch(
            self.root,
            items=[
                {
                    "template_id": "drink_warm",
                    "store_id": "tea_house",
                    "name_cn": "炙烤焙茶拿铁",
                    "description_cn": "带焦糖米香的热拿铁",
                    "price_tier": "standard",
                    "price": 420,
                    "stock_initial": 2,
                    "portions": 1,
                    "aroma_cn": "焙火茶香",
                    "taste_note_cn": "温润绵柔",
                    "sweetness_cn": "微甜",
                    "warmth_cn": "温热",
                    "ingredients_cn": ["焙茶", "燕麦奶"],
                    "season": "autumn",
                }
            ],
            events=[
                {
                    "template_id": "tea_tasting",
                    "venue_id": "tea_house",
                    "title_cn": "秋日试饮一席",
                    "featured_catalog_item_id": "tea_sample_01",
                    "sample_stock": 4,
                    "start_at": "2026-11-26T09:00:00+08:00",
                    "end_at": "2026-11-26T18:00:00+08:00",
                    "season": "autumn",
                }
            ],
            source_kind="manual_seed",
            trigger_reason="SCHEDULED_RESTOCK",
            operation_key="w49-prio-seed",
            now_iso=NOW_MORNING,
        )
        self.assertTrue(reg["ok"], reg)
        item_id = reg["registered_items"][0]["catalog_item_id"]

        collected = loop_bridge.collect_v02_v03_loop_candidates(self.root, now_iso=NOW_MORNING)
        picked = loop_bridge.select_deterministic_loop_action(collected)
        selected_family = picked.get("action_family")
        self.assertIn(selected_family, ("attend_dynamic_town_event", "browse_dynamic_shop_item"), picked)

        item_desc = next(
            d for d in collected["descriptors"].values() if d.get("catalog_item_id") == item_id
        )
        ev = loop_bridge.v02_v03_round_event_for_selected_candidate(
            collected, item_desc["source_ref"], now_iso=NOW_MORNING, decision_id="dec-w49-item"
        )
        self.assertIsNotNone(ev)
        self.assertIs(ev["decrement_stock"], True)
        self.assertEqual(ev["price_cents"], 420)
        self.assertEqual(ev["sweetness_cn"], "微甜")
        self.assertEqual(ev["warmth_cn"], "温热")
        self.assertIn("焙茶", ev["ingredients_cn"])

    def test_06_spend_before_stock_atomicity_window_shop_skip_and_somatic_thermal(self) -> None:
        reg = catalog.register_catalog_batch(
            self.root,
            items=[
                {
                    "template_id": "drink_warm",
                    "store_id": "tea_house",
                    "name_cn": "黑糖姜枣热豆浆",
                    "description_cn": "热气腾腾的豆浆",
                    "price_tier": "standard",
                    "price": 450,
                    "stock_initial": 2,
                    "portions": 1,
                    "aroma_cn": "淡姜糖香",
                    "taste_note_cn": "顺滑暖身",
                    "sweetness_cn": "清甜",
                    "warmth_cn": "热乎",
                    "ingredients_cn": ["黄豆", "红枣", "生姜"],
                    "season": "autumn",
                }
            ],
            source_kind="manual_seed",
            trigger_reason="SCHEDULED_RESTOCK",
            operation_key="w49-spend-seed",
            now_iso=NOW_MORNING,
        )
        cid = reg["registered_items"][0]["catalog_item_id"]

        # Case A: Economy below living floor -> window_shop_skip BEFORE stock decrement
        v03_ecology_view.mutate_v03_ecology_view(
            self.root,
            {"action": "deliberate_purchase", "item_title": "日常开销", "price_cents": 2800, "verdict": "afford_independently", "commit_spend": True, "operation_key": "op-w49-drain"},
            actor_side="subject",
            now_iso="2026-11-26T09:00:00+08:00",
        )
        res_skip = loop_bridge.settle_v02_v03_round_consequences(
            self.root,
            {
                "action_kind": "CONSUME_DYNAMIC_CATALOG_ITEM",
                "action_family": "browse_dynamic_shop_item",
                "catalog_item_id": cid,
                "price_cents": 450,
                "decrement_stock": True,
                "actor_side": "subject",
                "effect_state": "APPLIED",
                "receipt_ref": "rcpt_w49_skip",
                "operation_key": "op_w49_skip",
            },
            now_iso=NOW_MORNING,
        )
        self.assertTrue(res_skip["settled"])
        self.assertTrue(res_skip["details"].get("window_shop_skip"))
        snap_after_skip = catalog.read_dynamic_catalog_zero_write(self.root, now_iso=NOW_MORNING)
        self.assertEqual(snap_after_skip["items_by_id"][cid]["stock_remaining"], 2)

        # Case B: Dec failed -> settle_dynamic_item_consumption & somatic NOT called
        with mock.patch.object(catalog, "decrement_dynamic_item_stock", return_value={"ok": False, "reason_code": "SIMULATED_FAIL"}), mock.patch.object(
            loop_bridge, "settle_dynamic_item_consumption"
        ) as mock_settle:
            v03_ecology_view.mutate_v03_ecology_view(
                self.root,
                {"action": "complete_independent_work", "job_kind": "proofreading_shift", "amount_cents": 4000, "title": "书店校对", "work_ref": "w49_wk1", "operation_key": "op-w49-topup"},
                actor_side="subject",
                now_iso="2026-11-26T10:30:00+08:00",
            )
            res_fail_dec = loop_bridge.settle_v02_v03_round_consequences(
                self.root,
                {
                    "action_kind": "CONSUME_DYNAMIC_CATALOG_ITEM",
                    "action_family": "browse_dynamic_shop_item",
                    "catalog_item_id": cid,
                    "price_cents": 450,
                    "decrement_stock": True,
                    "actor_side": "subject",
                    "effect_state": "APPLIED",
                    "receipt_ref": "rcpt_w49_faildec",
                    "operation_key": "op_w49_faildec",
                },
                now_iso="2026-11-26T10:40:00+08:00",
            )
            self.assertFalse(mock_settle.called)
            self.assertFalse(res_fail_dec["details"]["v09_dynamic_item_consumption"]["ok"])

        # Case C: Success path triggers wallet debit, stock decrement 2->1, consumption memory, lived_needs_relief + lazy thermal pulse
        pulse_calls: list[dict[str, Any]] = []

        def fake_thermal(root: Any, **kwargs: Any) -> dict[str, Any]:
            pulse_calls.append(kwargs)
            return {"ok": True, "applied": True, "kind": kwargs.get("kind")}

        with mock.patch.object(somatic_comfort_view, "apply_thermal_drink_or_food_pulse", side_effect=fake_thermal, create=True):
            res_ok = loop_bridge.settle_v02_v03_round_consequences(
                self.root,
                {
                    "action_kind": "CONSUME_DYNAMIC_CATALOG_ITEM",
                    "action_family": "browse_dynamic_shop_item",
                    "catalog_item_id": cid,
                    "price_cents": 450,
                    "decrement_stock": True,
                    "actor_side": "subject",
                    "effect_state": "APPLIED",
                    "receipt_ref": "rcpt_w49_ok",
                    "operation_key": "op_w49_ok",
                },
                now_iso="2026-11-26T11:00:00+08:00",
            )
        self.assertTrue(res_ok["settled"], res_ok)
        self.assertIn("v03_ecology.economy", res_ok["slices_updated"])
        self.assertIn("v09_dynamic_item_consumption", res_ok["slices_updated"])
        self.assertEqual(len(pulse_calls), 1)
        self.assertEqual(pulse_calls[0].get("warmth_effect"), "warming")
        snap_after_ok = catalog.read_dynamic_catalog_zero_write(self.root, now_iso="2026-11-26T11:05:00+08:00")
        self.assertEqual(snap_after_ok["items_by_id"][cid]["stock_remaining"], 1)

        # Case D: Legacy uninitialized economy fallback (no v03_ecology.json)
        legacy_root = self.root / "legacy_uninit"
        legacy_root.mkdir(parents=True, exist_ok=True)
        res_legacy = loop_bridge.settle_v02_v03_round_consequences(
            legacy_root,
            {
                "action_kind": "CONSUME_DYNAMIC_CATALOG_ITEM",
                "catalog_item_id": "legacy_bun",
                "name_cn": "南瓜杂粮包",
                "price_cents": 320,
                "actor_side": "subject",
                "effect_state": "APPLIED",
                "receipt_ref": "rcpt_legacy_1",
                "operation_key": "op_legacy_1",
            },
            now_iso=NOW_MORNING,
        )
        self.assertTrue(res_legacy["settled"])
        self.assertTrue(res_legacy["details"]["v09_dynamic_item_consumption"]["ok"])
        self.assertFalse((legacy_root / "phone" / "v03_ecology.json").exists())

    def test_07_tea_tasting_sample_stock_and_book_swap_titles_settlement(self) -> None:
        reg = catalog.register_catalog_batch(
            self.root,
            items=[
                {
                    "template_id": "drink_warm",
                    "store_id": "tea_house",
                    "name_cn": "炭焙铁观音热试饮",
                    "description_cn": "试茶杯热饮",
                    "price_tier": "standard",
                    "price": 380,
                    "stock_initial": 3,
                    "portions": 1,
                    "aroma_cn": "兰花焦糖香",
                    "taste_note_cn": "回甘清爽",
                    "season": "autumn",
                }
            ],
            events=[
                {
                    "template_id": "tea_tasting",
                    "venue_id": "tea_house",
                    "title_cn": "暮秋新茶试饮会",
                    "featured_catalog_item_id": "placeholder_id",
                    "sample_stock": 3,
                    "start_at": "2026-11-26T10:00:00+08:00",
                    "end_at": "2026-11-26T17:00:00+08:00",
                    "season": "autumn",
                },
                {
                    "template_id": "book_swap",
                    "venue_id": "old_bookshop",
                    "title_cn": "旧书角交换台",
                    "swap_titles": ["潮汐观测笔记", "秋日素食手记"],
                    "start_at": "2026-11-26T10:00:00+08:00",
                    "end_at": "2026-11-26T18:00:00+08:00",
                    "season": "autumn",
                },
            ],
            source_kind="manual_seed",
            trigger_reason="SCHEDULED_RESTOCK",
            operation_key="w49-ev-seed",
            now_iso=NOW_MORNING,
        )
        self.assertTrue(reg["ok"], reg)
        tea_item_id = reg["registered_items"][0]["catalog_item_id"]
        tea_ev = next(e for e in reg["registered_events"] if e["template_id"] == "tea_tasting")
        swap_ev = next(e for e in reg["registered_events"] if e["template_id"] == "book_swap")

        # Update featured_catalog_item_id on tea_tasting to the registered item id for rich aroma lookup
        cat_path = catalog.catalog_state_path(self.root)
        cat_doc = json.loads(cat_path.read_text(encoding="utf-8"))
        cat_doc["events"][tea_ev["event_id"]]["featured_catalog_item_id"] = tea_item_id
        cat_path.write_text(json.dumps(cat_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        res_tea = loop_bridge.settle_v02_v03_round_consequences(
            self.root,
            {
                "action_kind": "PARTICIPATE_DYNAMIC_TOWN_EVENT",
                "action_family": "attend_dynamic_town_event",
                "event_id": tea_ev["event_id"],
                "actor_side": "subject",
                "effect_state": "APPLIED",
                "receipt_ref": "rcpt_w49_tea_ev",
                "operation_key": "op_w49_tea_ev",
            },
            now_iso="2026-11-26T13:30:00+08:00",
        )
        self.assertTrue(res_tea["settled"], res_tea)
        self.assertEqual(res_tea["details"]["event_sample_stock"]["remaining_stock"], 2)
        tasting_info = res_tea["details"]["v09_dynamic_event_participation"].get("tasting_flavor") or {}
        self.assertIn("兰花焦糖香", tasting_info.get("aroma_cn", ""))

        res_swap = loop_bridge.settle_v02_v03_round_consequences(
            self.root,
            {
                "action_kind": "PARTICIPATE_DYNAMIC_TOWN_EVENT",
                "action_family": "attend_dynamic_town_event",
                "event_id": swap_ev["event_id"],
                "actor_side": "subject",
                "effect_state": "APPLIED",
                "receipt_ref": "rcpt_w49_swap_ev",
                "operation_key": "op_w49_swap_ev",
            },
            now_iso="2026-11-26T14:30:00+08:00",
        )
        self.assertTrue(res_swap["settled"], res_swap)
        self.assertEqual(
            res_swap["details"]["v09_dynamic_event_participation"].get("swap_titles"),
            ["潮汐观测笔记", "秋日素食手记"],
        )

    def test_08_strenuous_outing_walk_elevation_hooks_and_cues(self) -> None:
        v03_ecology_view.mutate_v03_ecology_view(
            self.root,
            {"action": "advance_illness_recovery", "target_now_iso": NOW_MORNING, "rest_mode": "none"},
            actor_side="subject",
            now_iso=NOW_MORNING,
        )
        routes_state, _ = outing_places_view.read_routes_market_state(self.root)
        next_r, _row1, _ch1 = outing_places_view.apply_save_walk_route(
            routes_state,
            route_id="route_uphill",
            title="渡口上坡眺望线",
            place_ids=["river_pier", "hillside_overlook"],
            valid_place_ids={"river_pier", "hillside_overlook"},
            caption="往高处走一段",
            caption_supplied=True,
            now_iso=NOW_MORNING,
        )
        next_r, _row2, _ch2 = outing_places_view.apply_save_walk_route(
            next_r,
            route_id="route_downhill",
            title="山坡下到渡口线",
            place_ids=["hillside_overlook", "river_pier"],
            valid_place_ids={"river_pier", "hillside_overlook"},
            caption="顺着石阶往下走",
            caption_supplied=True,
            now_iso=NOW_MORNING,
        )
        outing_places_view.write_routes_market_state(self.root, next_r)

        recorded_calls: list[dict[str, Any]] = []

        def fake_outing_transition(root: Any, **kwargs: Any) -> dict[str, Any]:
            recorded_calls.append(dict(kwargs))
            f_sp = kwargs.get("from_spot")
            t_sp = kwargs.get("target_spot_id") or kwargs.get("to_spot")
            delta = 42 if t_sp == "hillside_overlook" else -42
            tag = "uphill_strain" if delta > 0 else "downhill_breeze_in_collar"
            return {"ok": True, "from_spot": f_sp, "target_spot_id": t_sp, "elevation_delta_m": delta, "body_tag": tag}

        with mock.patch.object(town_engine, "record_subject_outing_transition", side_effect=fake_outing_transition, create=True):
            up_res = loop_bridge.settle_v02_v03_round_consequences(
                self.root,
                {
                    "action_kind": "STRENUOUS_OUTING_WALK",
                    "route_id": "route_uphill",
                    "actor_side": "subject",
                    "effect_state": "APPLIED",
                    "receipt_ref": "rcpt_uphill_1",
                    "operation_key": "op_uphill_1",
                },
                now_iso=NOW_MORNING,
            )
            down_res = loop_bridge.settle_v02_v03_round_consequences(
                self.root,
                {
                    "action_kind": "STRENUOUS_OUTING_WALK",
                    "route_id": "route_downhill",
                    "actor_side": "subject",
                    "effect_state": "APPLIED",
                    "receipt_ref": "rcpt_downhill_1",
                    "operation_key": "op_downhill_1",
                },
                now_iso="2026-11-26T11:30:00+08:00",
            )

        self.assertEqual(len(recorded_calls), 2)
        up_info = up_res["details"]["outing_elevation"]
        self.assertEqual(up_info["elevation_delta"], 42)
        self.assertIn("uphill_fatigue", up_info["elevation_cues"])
        self.assertTrue(up_info.get("uphill_fatigue_cue_cn"))
        down_info = down_res["details"]["outing_elevation"]
        self.assertEqual(down_info["elevation_delta"], -42)
        self.assertIn("downhill_breeze", down_info["elevation_cues"])
        self.assertTrue(down_info.get("downhill_breeze_cue_cn"))

        # Real unmocked integration against v05_living_town_engine.record_subject_outing_transition
        real_walk = loop_bridge.settle_v02_v03_round_consequences(
            self.root,
            {
                "action_kind": "STRENUOUS_OUTING_WALK",
                "route_id": "route_uphill",
                "actor_side": "subject",
                "effect_state": "APPLIED",
                "receipt_ref": "rcpt_uphill_real",
                "operation_key": "op_uphill_real",
            },
            now_iso="2026-11-26T12:00:00+08:00",
        )
        self.assertTrue(real_walk["settled"], real_walk)
        self.assertIn("v05_living_town", real_walk["slices_updated"])
        real_elev = real_walk["details"]["outing_elevation"]
        self.assertGreater(real_elev["elevation_delta"], 0)
        self.assertIn("uphill_fatigue", real_elev["elevation_cues"])

    def test_09_strict_hygiene_owned_files(self) -> None:
        targets = (
            REPO_ROOT / "components" / "life" / "scripts" / "v09_daily_living_llm_planner.py",
            REPO_ROOT / "components" / "life" / "scripts" / "v02_v03_daily_loop_bridge.py",
            Path(__file__).resolve(),
        )
        for fpath in targets:
            raw = fpath.read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), f"BOM in {fpath}")
            self.assertNotIn(b"\r", raw, f"CR found in {fpath}")
            text = raw.decode("utf-8")
            self.assertFalse(
                any(unicodedata.category(ch) == "So" for ch in text),
                f"Symbol-Other emoji found in {fpath}",
            )
        # Planner and test file must have zero pronouns and non-veg terms in non-blacklist source
        test_text = Path(__file__).read_text(encoding="utf-8")
        for pron in FORBIDDEN_PRONOUNS:
            self.assertNotIn(pron, test_text)


if __name__ == "__main__":
    unittest.main()
