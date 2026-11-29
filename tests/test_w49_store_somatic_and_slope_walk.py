#!/usr/bin/env python3
"""Wave 49 tests: Storefront extended item_meta & sensory_profile, calm_quiet passing-cart gate,
Somatic thermal drink/food pulse & WorldResolver CONSUME thermal/memory loop (with spoiled refusal),
and Ch.117 subject outing slope walk transition, mossy shortcuts, midway umbrella check & z_elev alias.
"""

from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import unicodedata
import unittest
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
for _p in (
    REPO_ROOT,
    REPO_ROOT / "components" / "world" / "scripts",
    REPO_ROOT / "components" / "life" / "scripts",
    REPO_ROOT / "components" / "phone",
):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from components.life.scripts import v02_representation_lease_forget as rlf_mod
from components.phone import somatic_comfort_view as somatic_view
from components.world.scripts import body_lived_needs as bln
from components.world.scripts import body_runtime as br
from components.world.scripts import v05_living_town_engine as lt_engine
from components.world.scripts import v05_world_director as wd_mod
from components.world.scripts import world_action_resolver as war
from components.world.scripts import world_body_substrate as wbs
from components.world.scripts import world_consumable_contract as wcc_contract
from components.world.scripts import world_content_catalog as dyn_catalog
from components.world.scripts import world_foundation as wf
from components.world.scripts import world_open_storefront as storefront
from components.world.scripts import world_property_economy as wpe

_FORBIDDEN_CJK_NON_VEG: tuple[str, ...] = (
    "\u732a\u8089",
    "\u725b\u8089",
    "\u9e21\u8089",
    "\u9c7c",
    "\u867e",
    "\u8783",
    "\u87f9",
    "\u57f9\u6839",
    "\u706b\u817f",
    "\u6392\u9aa8",
    "\u70e4\u9e2d",
    "\u7f8a\u8089",
    "\u70b8\u9e21",
    "\u725b\u8169",
    "\u6d77\u9c9c",
    "\u9e2d\u8089",
    "\u8089\u4e38",
    "\u8089\u4e1d",
    "\u8089\u677e",
    "\u9999\u80a0",
    "\u814a\u8089",
    "\u7f8a\u6392",
    "\u725b\u6392",
    "\u9e21\u7fc5",
    "\u9e21\u817f",
    "\u8d1d\u7c7b",
)

_FORBIDDEN_EN_NON_VEG: frozenset[str] = frozenset(
    {
        "\u006d\u0061\u0063\u006b\u0065\u0072\u0065\u006c",
        "\u0070\u006f\u0072\u006b",
        "\u0062\u0065\u0065\u0066",
        "\u0063\u0068\u0069\u0063\u006b\u0065\u006e",
        "\u0073\u0068\u0072\u0069\u006d\u0070",
        "\u0063\u0072\u0061\u0062",
        "\u0073\u0065\u0061\u0066\u006f\u006f\u0064",
        "\u0062\u0061\u0063\u006f\u006e",
        "\u0073\u0061\u006c\u006d\u006f\u006e",
        "\u0074\u0075\u006e\u0061",
        "\u0073\u0061\u0075\u0073\u0061\u0067\u0065",
        "\u0073\u0074\u0065\u0061\u006b",
        "\u006c\u0061\u006d\u0062",
        "\u0066\u0069\u0073\u0068",
        "\u006d\u0065\u0061\u0074",
        "\u0070\u0072\u0061\u0077\u006e",
        "\u0073\u0071\u0075\u0069\u0064",
        "\u006c\u006f\u0062\u0073\u0074\u0065\u0072",
    }
)


def _snapshot_tree(root: Path) -> set[str]:
    if not root.exists():
        return set()
    return {str(p.relative_to(root)) for p in root.rglob("*")}


class TestW49StoreSomaticAndSlopeWalk(unittest.TestCase):
    def test_01_item_meta_backward_compat_extended_fields_and_veg_validation(self) -> None:
        legacy_in = {
            "name": "现烤红豆面包",
            "category": "food",
            "price_tier": "budget",
            "store_id": "bakery_corner",
        }
        legacy_meta = storefront.build_item_meta(legacy_in)
        self.assertEqual(legacy_meta, legacy_in)
        ok_leg, parsed_leg = storefront.validate_item_meta(legacy_meta)
        self.assertTrue(ok_leg)
        self.assertEqual(parsed_leg, legacy_in)

        rich_entry: dict[str, Any] = {
            "name": "桂花红糖老姜茶",
            "category": "drink",
            "price_tier": "standard",
            "store_id": "bakery_corner",
            "template_id": "drink_warm",
            "catalog_item_id": "shop_item:bakery_corner:drink:a1b2c3d4",
            "aroma_cn": "辛香老姜混着清甜干桂花气",
            "taste_note_cn": "入口温润微辣，回甘顺滑",
            "sweetness_cn": "三分红糖微甜",
            "warmth_cn": "捧手温热",
            "warmth_effect": "warming",
            "ingredients_cn": ["高山老姜", "古法红糖", "秋日干桂花", "山泉水"],
            "portions": 2,
            "shelf_life_hours": 12,
            "reusable_container_spec": {
                "container_kind": "ceramic_jar",
                "label_cn": "粗陶桂花小罐",
                "capacity_slots": 4,
                "drinkware": True,
                "supported_capabilities": ["STORE_ITEMS", "BREW_OR_DRINK"],
                "material_cn": "粗陶",
            },
        }
        built = storefront.build_item_meta(rich_entry)
        ok_rich, validated = storefront.validate_item_meta(built)
        self.assertTrue(ok_rich)
        self.assertEqual(validated, built)
        for key in (
            "template_id",
            "catalog_item_id",
            "aroma_cn",
            "taste_note_cn",
            "sweetness_cn",
            "warmth_cn",
            "warmth_effect",
            "ingredients_cn",
            "portions",
            "shelf_life_hours",
            "reusable_container_spec",
        ):
            self.assertEqual(validated[key], rich_entry[key])

        too_many_ing = dict(built, ingredients_cn=[f"草本原料{i}" for i in range(9)])
        self.assertEqual(storefront.validate_item_meta(too_many_ing), (False, {}))

        non_veg_ing = dict(built, ingredients_cn=["豆腐", "\u732a\u8089"])
        self.assertEqual(storefront.validate_item_meta(non_veg_ing), (False, {}))

        non_veg_aroma = dict(built, aroma_cn="煎\u9c7c气味")
        self.assertEqual(storefront.validate_item_meta(non_veg_aroma), (False, {}))

        bad_warmth = dict(built, warmth_effect="boiling_lava")
        self.assertEqual(storefront.validate_item_meta(bad_warmth), (False, {}))

        unknown_key = dict(built, hack_bonus=99)
        self.assertEqual(storefront.validate_item_meta(unknown_key), (False, {}))

    def test_02_consumable_declaration_sensory_profile_preserves_lived_needs(self) -> None:
        self.assertEqual(bln.NEEDS, ("hunger", "thirst", "toilet"))

        bare = storefront.consumable_declaration_for("drink", "standard")
        self.assertEqual(
            set(bare.keys()),
            {"consumable", "free_to_consume", "consumption_permit", "lived_need_effects"},
        )
        self.assertEqual(bln.declaration_effects(bare), {"thirst": 0.80})

        meta = {
            "name": "青柠薄荷气泡饮",
            "category": "drink",
            "price_tier": "budget",
            "aroma_cn": "鲜爽青柠皮与碎薄荷凉气",
            "taste_note_cn": "气泡细密清冽",
            "sweetness_cn": "微酸少糖",
            "warmth_cn": "沁凉冰镇",
            "ingredients_cn": ["鲜薄荷叶", "青柠汁", "气泡水"],
        }
        decl_sf = storefront.resolve_consumable_declaration(item_meta=meta)
        decl_wc = wcc_contract.resolve_consumable_declaration(item_meta=meta)
        self.assertEqual(decl_sf, decl_wc)
        self.assertEqual(bln.declaration_effects(decl_sf), {"thirst": 0.55})
        for need_k, need_v in decl_sf["lived_need_effects"].items():
            self.assertIn(need_k, bln.NEEDS)
            self.assertGreaterEqual(need_v, 0.0)
            self.assertLessEqual(need_v, 1.0)
        sp = decl_sf["sensory_profile"]
        self.assertEqual(sp["aroma_cn"], "鲜爽青柠皮与碎薄荷凉气")
        self.assertEqual(sp["warmth_effect"], "cooling")
        self.assertEqual(sp["ingredients_cn"], ["鲜薄荷叶", "青柠汁", "气泡水"])

    def test_03_passing_street_stall_calm_quiet_gate_and_director_hold(self) -> None:
        hit_day = next(
            d for d in range(1, 30)
            if storefront.compute_daily_passing_cart_window("seed_w49", d, "autumn") is not None
        )
        win = storefront.compute_daily_passing_cart_window("seed_w49", hit_day, "autumn")
        assert win is not None
        h = win["start_minute_of_day"] // 60
        m = win["start_minute_of_day"] % 60
        in_win_iso = f"2026-11-18T{h:02d}:{m + 3:02d}:00+08:00"

        open_proj = storefront.project_passing_street_stall(
            "seed_w49",
            now_iso=in_win_iso,
            season="autumn",
            current_location="home_alley",
            window_state="closed",
            day_index=hit_day,
            calm_quiet=False,
        )
        self.assertTrue(open_proj["purchasable"])
        self.assertFalse(open_proj["calm_quiet"])
        self.assertEqual(open_proj["llm_calls"], 0)

        held_proj = storefront.project_passing_street_stall(
            "seed_w49",
            now_iso=in_win_iso,
            season="autumn",
            current_location="home_alley",
            window_state="open",
            day_index=hit_day,
            calm_quiet=True,
        )
        self.assertFalse(held_proj["purchasable"])
        self.assertFalse(held_proj["audible"])
        self.assertFalse(held_proj["active"])
        self.assertTrue(held_proj["calm_quiet"])
        self.assertTrue(held_proj["held_back_by_calm_gate"])
        self.assertEqual(held_proj["reason_code"], "CALM_QUIET_DAY")
        self.assertEqual(held_proj["suppression_reason"], "calm_quiet")

        item_held, err_held = storefront.resolve_passing_cart_purchase(
            "seed_w49",
            now_iso=in_win_iso,
            season="autumn",
            current_location="home_alley",
            day_index=hit_day,
            calm_quiet=True,
        )
        self.assertIsNone(item_held)
        self.assertEqual(err_held, "CALM_QUIET_DAY")

        with tempfile.TemporaryDirectory(prefix="w49-calm-cart-") as td:
            root = Path(td)
            wd_mod.plan_daily_world_sheet_zero_llm(
                root,
                now_iso=in_win_iso,
                weather="clear",
                recent_quiet_dates=[],
            )
            wd_snap = wd_mod.read_daily_world_sheet_zero_write(root, now_iso=in_win_iso)
            self.assertTrue(wd_snap["calm_gate"]["is_quiet_day"])

            before_files = _snapshot_tree(root)
            wd_held = storefront.project_passing_street_stall(
                "seed_w49",
                now_iso=in_win_iso,
                season="autumn",
                current_location="home_alley",
                day_index=hit_day,
                day_root=root,
            )
            self.assertEqual(_snapshot_tree(root), before_files)
            self.assertFalse(wd_held["purchasable"])
            self.assertTrue(wd_held["calm_quiet"])
            self.assertEqual(wd_held["reason_code"], "CALM_QUIET_DAY")

    def test_04_somatic_thermal_pulse_clamping_body_runtime_and_spoiled_zero_effect(self) -> None:
        with tempfile.TemporaryDirectory(prefix="w49-thermal-empty-") as td:
            empty_root = Path(td) / "fresh_day"
            sp_res = somatic_view.apply_thermal_drink_or_food_pulse(
                empty_root,
                warmth_effect="warming",
                item_title="隔夜变质姜茶",
                freshness="spoiled",
                now_iso="2026-11-20T19:00:00+08:00",
            )
            self.assertFalse(sp_res["ok"])
            self.assertFalse(sp_res["applied"])
            self.assertEqual(sp_res["warmth_delta"], 0.0)
            self.assertEqual(sp_res["reason_code"], "ITEM_SPOILED")
            self.assertEqual(sp_res["llm_calls"], 0)
            self.assertFalse(empty_root.exists())

            neu_res = somatic_view.apply_thermal_drink_or_food_pulse(
                empty_root,
                warmth_effect="neutral",
                item_title="常温苏打饼干",
                freshness="fresh",
                now_iso="2026-11-20T19:05:00+08:00",
            )
            self.assertTrue(neu_res["ok"])
            self.assertFalse(neu_res["applied"])
            self.assertEqual(neu_res["warmth_delta"], 0.0)
            self.assertEqual(neu_res["reason_code"], "NO_THERMAL_EFFECT")
            self.assertFalse(empty_root.exists())

        with tempfile.TemporaryDirectory(prefix="w49-thermal-br-") as td:
            root = Path(td)
            body_dir = root / "data" / "body"
            store = br.BodyStore(body_dir)
            store.save_profile(br.build_profile())
            store.save_runtime(br.initial_runtime(at="2026-11-20T18:00:00+08:00"))

            w1 = somatic_view.apply_thermal_drink_or_food_pulse(
                root,
                warmth_effect="warming",
                item_title="红糖老姜茶",
                freshness="fresh",
                operation_key="op_ginger_1",
                now_iso="2026-11-20T18:10:00+08:00",
            )
            self.assertTrue(w1["ok"])
            self.assertTrue(w1["applied"])
            self.assertEqual(w1["authority"], "body_runtime")
            self.assertEqual(w1["llm_calls"], 0)
            self.assertGreater(w1["after_warmth"], w1["before_warmth"])
            self.assertLessEqual(w1["after_warmth"], 1.0)

            w1_rep = somatic_view.apply_thermal_drink_or_food_pulse(
                root,
                warmth_effect="warming",
                item_title="红糖老姜茶",
                freshness="fresh",
                operation_key="op_ginger_1",
                now_iso="2026-11-20T18:11:00+08:00",
            )
            self.assertTrue(w1_rep["replayed"])
            self.assertFalse(w1_rep["changed"])
            self.assertEqual(w1_rep["warmth_delta"], 0.0)

            for idx in range(25):
                r_up = somatic_view.apply_thermal_drink_or_food_pulse(
                    root,
                    warmth_effect="warming",
                    item_title="热焙麦茶",
                    freshness="fresh",
                    now_iso=f"2026-11-20T18:{12 + idx:02d}:00+08:00",
                )
                self.assertGreaterEqual(r_up["after_warmth"], 0.0)
                self.assertLessEqual(r_up["after_warmth"], 1.0)
            self.assertEqual(r_up["after_warmth"], 1.0)

            c1 = somatic_view.apply_thermal_drink_or_food_pulse(
                root,
                warmth_effect="cooling",
                item_title="薄荷青柠气泡水",
                freshness="fresh",
                now_iso="2026-11-20T19:00:00+08:00",
            )
            self.assertLess(c1["after_warmth"], c1["before_warmth"])
            self.assertGreaterEqual(c1["after_warmth"], 0.0)

            rt_after = store.load_runtime()
            assert rt_after is not None
            self.assertGreaterEqual(rt_after["somatic"]["warmth"], 0.0)
            self.assertLessEqual(rt_after["somatic"]["warmth"], 1.0)
            transitions = store.read_transitions()
            self.assertTrue(any(t["cause_class"] == br.CAUSE_ENVIRONMENT for t in transitions))

            st_cur, st_err = somatic_view.read_state(root)
            self.assertIsNone(st_err)
            fake_world = {
                "ok": True,
                "data": {
                    "location": {"status": "available", "place_id": "home", "area_id": "study", "home": True},
                    "world": {"local_date": "2026-11-20", "local_time": "2026-11-20T19:05:00+08:00", "revision": 1},
                },
            }
            block_active = somatic_view.somatic_block(
                world_result=fake_world,
                body_view={"status": "available", "data": {"pose": "seated"}},
                state=st_cur,
                state_reason=st_err,
                now_iso="2026-11-20T19:05:00+08:00",
            )
            self.assertEqual(block_active["modalities"]["thermal"]["status"], "available")
            self.assertEqual(block_active["modalities"]["thermal"]["quality"], "cool")

            block_faded = somatic_view.somatic_block(
                world_result=fake_world,
                body_view={"status": "available", "data": {"pose": "seated"}},
                state=st_cur,
                state_reason=st_err,
                now_iso="2026-11-20T19:45:00+08:00",
            )
            self.assertNotEqual(block_faded["modalities"]["thermal"]["status"], "available")

    def test_05_world_resolver_consume_sensory_memory_thermal_loop_and_spoiled_refusal(self) -> None:
        with tempfile.TemporaryDirectory(prefix="w49-consume-loop-") as td:
            home = Path(td)
            env = {
                "HERMES_HOME": str(home),
                wbs.FEATURE_ENV: "1",
                wpe.FEATURE_ENV: "1",
                wpe.WORLD_FEATURE_ENV: "1",
                wpe.DAILY_FEATURE_ENV: "1",
            }
            t_now = datetime(2026, 11, 20, 5, 0, 0, tzinfo=timezone.utc)
            now_iso = t_now.isoformat()

            (home / "data" / "world").mkdir(parents=True, exist_ok=True)
            (home / "data" / "world" / "world_state.json").write_text(
                json.dumps(
                    {
                        "facts": [],
                        "location": {"area_id": wpe.STORE_LOCATION_ID, "place_id": wpe.STORE_LOCATION_ID},
                        "revision": 5,
                        "scene": {"revision": 5, "scene_id": wpe.STORE_LOCATION_ID},
                        "schema_version": "world.foundation.v0",
                        "timezone": "Asia/Tokyo",
                        "world_id": "shiomi_city",
                    },
                    sort_keys=True,
                )
                + "\n",
                encoding="utf-8",
            )
            (home / "data" / "world" / "world_timeline.json").write_text(
                json.dumps(
                    {
                        "schema_version": "world.timeline.v1",
                        "revision": 1,
                        "world_id": "shiomi_city",
                        "processes": [],
                    },
                    sort_keys=True,
                )
                + "\n",
                encoding="utf-8",
            )
            (home / "data" / "life_execution.jsonl").write_text("", encoding="utf-8")

            sub_store = wbs.SubstrateStore(wbs.substrate_path(home))
            sub_state = wbs.initial_substrate(
                world_id="shiomi_city",
                body_id="chiyo_body",
            )
            sub_state["pose"] = "standing"
            sub_state["orientation"] = "south"

            body_store = br.BodyStore(home / "data" / "body")
            body_store.save_profile(br.build_profile())
            body_store.save_runtime(br.initial_runtime(at=now_iso))

            wpe.initialize_genesis(hermes_home=home, environment=env, created_at=now_iso)

            batch = dyn_catalog.register_catalog_batch(
                home,
                items=[
                    {
                        "template_id": "drink_warm",
                        "store_id": wpe.STORE_LOCATION_ID,
                        "name_cn": "热桂花姜茶",
                        "price": 360,
                        "stock_initial": 3,
                        "aroma_cn": "浓厚老姜与甜桂花暖香",
                        "taste_note_cn": "温热顺喉微辛回甜",
                        "warmth_cn": "温热暖手",
                        "warmth_effect": "warming",
                        "ingredients_cn": ["老姜", "干桂花", "红糖"],
                        "portions": 1,
                        "shelf_life_hours": 12,
                    }
                ],
                operation_key="seed_w49_tea",
                now_iso=now_iso,
                skip_tier_bounds=True,
            )
            self.assertTrue(batch["ok"], batch)
            reg_item = batch["registered_items"][0]
            reg_cat_id = str(reg_item.get("catalog_item_id") or reg_item["item_id"])

            buy1 = wpe.purchase_item(
                catalog_item_id=reg_cat_id,
                purchase_intent_id="buy_tea_fresh",
                main_self_verified=True,
                hermes_home=home,
                environment=env,
                source_turn_id="turn_w49_1",
                source_message_id="msg_w49_1",
                now=t_now,
            )
            self.assertEqual(buy1["status"], "applied", buy1)
            inst_fresh = buy1["item_instance_id"]

            buy2 = wpe.purchase_item(
                catalog_item_id=reg_cat_id,
                purchase_intent_id="buy_tea_spoiled",
                main_self_verified=True,
                hermes_home=home,
                environment=env,
                source_turn_id="turn_w49_2",
                source_message_id="msg_w49_2",
                now=t_now,
            )
            self.assertEqual(buy2["status"], "applied", buy2)
            inst_spoiled = buy2["item_instance_id"]

            eco_saved = json.loads(wpe.state_path(home).read_text(encoding="utf-8"))
            saved_fresh = next(it for it in eco_saved["items"] if it["item_instance_id"] == inst_fresh)
            self.assertEqual(saved_fresh["item_meta"]["template_id"], "drink_warm")
            self.assertEqual(saved_fresh["item_meta"]["warmth_effect"], "warming")
            self.assertEqual(saved_fresh["item_meta"]["aroma_cn"], "浓厚老姜与甜桂花暖香")

            (home / "data" / "world" / "world_state.json").write_text(
                json.dumps(
                    {
                        "facts": [],
                        "location": {"area_id": "home", "place_id": "home"},
                        "revision": 6,
                        "scene": {"revision": 6, "scene_id": "home"},
                        "schema_version": "world.foundation.v0",
                        "timezone": "Asia/Tokyo",
                        "world_id": "shiomi_city",
                    },
                    sort_keys=True,
                )
                + "\n",
                encoding="utf-8",
            )

            sub_state = wbs.place_object(sub_state, inst_fresh, {"kind": "hand", "slot_id": "right_hand"})
            sub_state = wbs.place_object(
                sub_state,
                inst_spoiled,
                {"kind": "room", "location_id": "home", "area_id": "home"},
            )
            sub_store.save(sub_state)
            (home / "state").mkdir(parents=True, exist_ok=True)
            (home / "state" / "world_object_capabilities.json").write_text(
                json.dumps(
                    {
                        "schema_version": wbs.CAPABILITIES_SCHEMA,
                        "objects": {},
                        "consumables": {},
                    },
                    ensure_ascii=False,
                    sort_keys=True,
                )
                + "\n",
                encoding="utf-8",
            )

            (home / "world").mkdir(parents=True, exist_ok=True)
            (home / "world" / "v08_matter_space.json").write_text(
                json.dumps(
                    {
                        "matter_objects": {
                            inst_spoiled: {
                                "object_id": inst_spoiled,
                                "freshness": "spoiled",
                            }
                        }
                    },
                    ensure_ascii=False,
                )
                + "\n",
                encoding="utf-8",
            )

            resolver = war.WorldResolver(home, environment=env, now=lambda: t_now)

            res_spoiled = resolver.resolve(
                {
                    "action": "CONSUME",
                    "execution_id": "exec_w49_spoiled_1",
                    "authority": war.AUTHORITY_VERIFIED_MAIN_SELF,
                    "confirm_apply": True,
                    "params": {"object_id": inst_spoiled},
                }
            )
            self.assertEqual(res_spoiled["status"], "rejected", res_spoiled)
            self.assertEqual(res_spoiled["reason_code"], war.CODE_NOT_CONSUMABLE)
            self.assertIn("ITEM_SPOILED", str(res_spoiled.get("legacy_reason_code") or ""))
            self.assertIsNotNone(wbs.placement_of(sub_store.load(), inst_spoiled))
            self.assertFalse((home / "memory" / "v02_recall_projection_state.json").exists())

            res_fresh = resolver.resolve(
                {
                    "action": "CONSUME",
                    "execution_id": "exec_w49_fresh_1",
                    "authority": war.AUTHORITY_VERIFIED_MAIN_SELF,
                    "confirm_apply": True,
                    "params": {"object_id": inst_fresh},
                }
            )
            self.assertEqual(res_fresh["status"], "applied", res_fresh)
            self.assertEqual(res_fresh["lived_need_effects"], {"thirst": 0.80})
            self.assertEqual(res_fresh["sensory_profile"]["aroma_cn"], "浓厚老姜与甜桂花暖香")
            self.assertEqual(res_fresh["sensory_profile"]["warmth_effect"], "warming")

            rcpt_id = res_fresh["consumption_receipt"]["receipt_id"]
            expected_op_key = f"world_consume:{rcpt_id}"
            self.assertEqual(res_fresh["dynamic_consumption_settlement"]["operation_key"], expected_op_key)
            self.assertTrue(res_fresh["dynamic_consumption_settlement"]["ok"])
            self.assertTrue(res_fresh["thermal_pulse"]["applied"])
            self.assertGreater(res_fresh["thermal_pulse"]["after_warmth"], 0.50)

            recall_doc = json.loads(
                (home / "memory" / "v02_recall_projection_state.json").read_text(encoding="utf-8")
            )
            mem_id = res_fresh["dynamic_consumption_settlement"]["memory_id"]
            self.assertIn("浓厚老姜与甜桂花暖香", recall_doc["memories"][mem_id]["exact_detail"])

            rt_v_after_first = body_store.load_runtime()["version"]
            res_replay = resolver.resolve(
                {
                    "action": "CONSUME",
                    "execution_id": "exec_w49_fresh_1",
                    "authority": war.AUTHORITY_VERIFIED_MAIN_SELF,
                    "confirm_apply": True,
                    "params": {"object_id": inst_fresh},
                }
            )
            self.assertEqual(res_replay["status"], "already_applied")
            self.assertEqual(body_store.load_runtime()["version"], rt_v_after_first)

            dup_settle = lt_engine.settle_dynamic_item_consumption(
                home,
                {"item_id": reg_cat_id, "name_cn": "热桂花姜茶"},
                operation_key=expected_op_key,
                now_iso=now_iso,
            )
            self.assertTrue(dup_settle["duplicate"])
            self.assertFalse(dup_settle["settled"])

    def test_06_ch117_slope_walk_transition_shortcuts_midway_umbrella_and_z_elev(self) -> None:
        with tempfile.TemporaryDirectory(prefix="w49-slope-walk-") as td:
            root = Path(td)
            t0 = "2026-11-20T16:00:00+08:00"

            before_empty = _snapshot_tree(root)
            for non_town in ("bedroom", "home/study", "living_room", "office", "away", "", "gibberish_xyz_99"):
                skip_res = lt_engine.record_subject_outing_transition(
                    root,
                    target_spot_id=non_town,
                    now_iso=t0,
                )
                self.assertFalse(skip_res["ok"])
                self.assertTrue(skip_res["skipped"])
                self.assertEqual(skip_res["llm_calls"], 0)
            self.assertEqual(_snapshot_tree(root), before_empty)

            with self.assertRaises(lt_engine.V05LivingTownError) as ctx_bad_spot:
                lt_engine.set_subject_town_state(root, ta_location_id="gibberish_xyz_99", now_iso=t0)
            self.assertEqual(ctx_bad_spot.exception.status_code, 400)
            self.assertEqual(ctx_bad_spot.exception.reason_code, "INVALID_SPOT_ID")

            with self.assertRaises(lt_engine.V05LivingTownError) as ctx_pick_home:
                lt_engine.pick_up_on_way_home(
                    root,
                    spot_id="home",
                    item_label_cn="热烤红薯",
                    now_iso=t0,
                )
            self.assertEqual(ctx_pick_home.exception.status_code, 400)
            self.assertEqual(ctx_pick_home.exception.reason_code, "INVALID_SPOT_ID")

            r_lvl = lt_engine.record_subject_outing_transition(
                root,
                target_spot_id="home",
                now_iso="2026-11-20T16:05:00+08:00",
            )
            self.assertTrue(r_lvl["ok"])
            self.assertEqual(r_lvl["elevation_delta_m"], 0)
            self.assertEqual(r_lvl["z_elev"], 12)
            self.assertEqual(r_lvl["body_tag"], "level")

            r_up1 = lt_engine.record_subject_outing_transition(
                root,
                target_spot_id="bakery_corner",
                carried_heavy_count=1,
                now_iso="2026-11-20T16:10:00+08:00",
            )
            self.assertTrue(r_up1["ok"])
            self.assertEqual(r_up1["elevation_delta_m"], 4)
            self.assertEqual(r_up1["z_elev"], 16)
            self.assertEqual(r_up1["body_tag"], "uphill_strain")
            self.assertEqual(r_up1["newly_unlocked_shortcuts"], [])
            self.assertFalse(r_up1["midway_umbrella_met"])

            r_down2 = lt_engine.record_subject_outing_transition(
                root,
                target_spot_id="home",
                now_iso="2026-11-20T16:25:00+08:00",
            )
            self.assertEqual(r_down2["elevation_delta_m"], -4)
            self.assertEqual(r_down2["z_elev"], 12)
            self.assertEqual(r_down2["body_tag"], "downhill_breeze_in_collar")
            self.assertEqual(len(r_down2["newly_unlocked_shortcuts"]), 1)
            self.assertEqual(r_down2["newly_unlocked_shortcuts"][0]["shortcut_id"], "moss_home_bakery")

            r_up3 = lt_engine.record_subject_outing_transition(
                root,
                target_spot_id="bakery_corner",
                now_iso="2026-11-20T16:40:00+08:00",
            )
            self.assertTrue(r_up3["walk"]["shortcut_applied"])
            self.assertLess(r_up3["walk_seconds"], r_up3["walk"]["base_walk_seconds"])
            self.assertEqual(r_up3["newly_unlocked_shortcuts"], [])

            r_peak = lt_engine.record_subject_outing_transition(
                root,
                target_spot_id="hillside_overlook",
                carried_heavy_count=2,
                now_iso="2026-11-20T17:00:00+08:00",
            )
            self.assertEqual(r_peak["z_elev"], 42)
            self.assertEqual(r_peak["elevation_delta_m"], 26)
            self.assertEqual(r_peak["body_tag"], "uphill_strain")

            r_pier = lt_engine.record_subject_outing_transition(
                root,
                target_spot_id="river_pier",
                now_iso="2026-11-20T17:20:00+08:00",
            )
            self.assertEqual(r_pier["z_elev"], 0)
            self.assertEqual(r_pier["elevation_delta_m"], -42)
            self.assertEqual(r_pier["body_tag"], "downhill_breeze_in_collar")

            (root / "world" / "v04_neighborhood_state.json").write_text(
                json.dumps({"environment": {"weather": "rain", "season": "autumn"}}, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
            lt_engine.move_partner_to_spot(
                root,
                target_spot_id="bakery_corner",
                bringing_umbrella=True,
                now_iso="2026-11-20T17:30:00+08:00",
            )
            lt_engine.set_subject_town_state(root, solo_walk_lock=True, now_iso="2026-11-20T17:31:00+08:00")
            r_locked = lt_engine.record_subject_outing_transition(
                root,
                target_spot_id="old_bookshop",
                now_iso="2026-11-20T17:32:00+08:00",
            )
            self.assertFalse(r_locked["midway_umbrella_met"])

            lt_engine.set_subject_town_state(root, solo_walk_lock=False, now_iso="2026-11-20T17:33:00+08:00")
            r_umb = lt_engine.record_subject_outing_transition(
                root,
                target_spot_id="home",
                now_iso="2026-11-20T17:35:00+08:00",
            )
            self.assertTrue(r_umb["midway_umbrella_met"])
            self.assertTrue(r_umb["umbrella_reunion"]["met_midway"])

            proj = lt_engine.project(root, now_iso="2026-11-20T17:40:00+08:00")
            self.assertEqual(proj["overlook_sightlines"]["z_elev"], 42)
            self.assertEqual(proj["ta_presence"]["z_elev"], 12)
            for spot_row in proj["elevation_map"]["spots"]:
                self.assertEqual(spot_row["z_elev"], spot_row["elevation_m"])
            for ts_key in ("coin_laundromat", "hillside_overlook", "river_pier", "blank_grove"):
                self.assertEqual(
                    proj["third_spaces"][ts_key]["z_elev"],
                    proj["third_spaces"][ts_key]["elevation_m"],
                )
            direct_sight = lt_engine.resolve_overlook_sightlines(
                42,
                "clear",
                [{"spot_id": "river_pier", "z_elev": 0, "macro_activity_cn": "渡口水波平展"}],
            )
            self.assertEqual(direct_sight, ["渡口水波平展"])

            rlf_path = root.joinpath(*rlf_mod.STATE_REL_PATH)
            rlf_path.parent.mkdir(parents=True, exist_ok=True)
            rlf_path.write_text("{corrupt", encoding="utf-8")
            fc_snap = lt_engine.read_living_town_snapshot(root, now_iso="2026-11-20T17:45:00+08:00")
            self.assertTrue(fc_snap["barrier_fail_closed"])
            fc_trans = lt_engine.record_subject_outing_transition(
                root,
                target_spot_id="bakery_corner",
                now_iso="2026-11-20T17:46:00+08:00",
            )
            self.assertFalse(fc_trans["ok"])
            self.assertTrue(fc_trans["skipped"])
            self.assertTrue(fc_trans["barrier_fail_closed"])

    def test_07_source_hygiene_utf8_lf_zero_bom_zero_cr_zero_emoji(self) -> None:
        all_six_owned = (
            REPO_ROOT / "components" / "world" / "scripts" / "world_open_storefront.py",
            REPO_ROOT / "components" / "world" / "scripts" / "world_consumable_contract.py",
            REPO_ROOT / "components" / "world" / "scripts" / "world_action_resolver.py",
            REPO_ROOT / "components" / "phone" / "somatic_comfort_view.py",
            REPO_ROOT / "components" / "world" / "scripts" / "v05_living_town_engine.py",
            Path(__file__).resolve(),
        )
        for path in all_six_owned:
            raw = path.read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), f"BOM found in {path.name}")
            self.assertNotIn(b"\r", raw, f"CR found in {path.name}")
            txt = raw.decode("utf-8")
            for ch in txt:
                self.assertNotEqual(unicodedata.category(ch), "So", f"Emoji {ch!r} in {path.name}")

        strict_veg_pronoun_files = (
            REPO_ROOT / "components" / "world" / "scripts" / "v05_living_town_engine.py",
            Path(__file__).resolve(),
        )
        forbidden_pronouns = ("\u5979", "\u4ed6", "\u5343\u4ee3")
        for path in strict_veg_pronoun_files:
            txt = path.read_text(encoding="utf-8")
            for tok in forbidden_pronouns:
                self.assertNotIn(tok, txt, f"Forbidden pronoun {tok!r} in {path.name}")
            for bad_cjk in _FORBIDDEN_CJK_NON_VEG:
                self.assertNotIn(bad_cjk, txt, f"Forbidden CJK non-veg {bad_cjk!r} in {path.name}")
            en_words = set(re.findall(r"[a-z0-9_]+", txt.lower()))
            self.assertEqual(en_words & _FORBIDDEN_EN_NON_VEG, set(), f"Forbidden EN non-veg in {path.name}")


if __name__ == "__main__":
    unittest.main()
