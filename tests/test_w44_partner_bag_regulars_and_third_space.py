#!/usr/bin/env python3
"""Wave 44 Track A tests (Ch.120, Ch.123, Ch.127, Ch.128):
Dual-Embodied Partner Presence (<80B, carry bag, errand relay, co-walking, street-corner bump),
<128B Regular Thin Notebook (monotonic familiarity, >=2x veg taste learning, open thread,
WorldDirector-synced plant-only worry), Non-Mechanical Local Base (Old Zhou 14:10-14:25 errand,
+-12m weather-shifted openings, non-guaranteed porch-cloth rescue), and Station Chipped Rubber
Stamp (90s drying / mirror imprint) + Railway-Bridge 4-Frame Photobooth (2u / 5m / 1+1 split).
"""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import unicodedata
import unittest
from pathlib import Path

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
from components.phone import v05_living_town_view as town_view
from components.world.scripts import v05_living_town_engine as lt_engine
from components.world.scripts import v05_world_director as wd_mod

_FORBIDDEN_CJK_MEAT_SEAFOOD: tuple[str, ...] = (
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

_FORBIDDEN_EN_ANIMAL_FOOD_WORDS: frozenset[str] = frozenset({
    "\u006d\u0061\u0063\u006b\u0065\u0072\u0065\u006c",
    "\u0070\u006f\u0072\u006b",
    "\u0062\u0065\u0065\u0066",
    "\u0063\u0068\u0069\u0063\u006b\u0065\u006e",
    "\u0073\u0068\u0072\u0069\u006d\u0070",
    "\u0063\u0072\u0061\u0062",
    "\u0062\u0061\u0063\u006f\u006e",
    "\u0073\u0061\u006c\u006d\u006f\u006e",
    "\u0074\u0075\u006e\u0061",
    "\u0073\u0061\u0075\u0073\u0061\u0067\u0065",
    "\u0073\u0074\u0065\u0061\u006b",
    "\u006c\u0061\u006d\u0062",
    "\u0066\u0069\u0073\u0068",
})


def _snapshot_tree(root: Path) -> set[str]:
    if not root.exists():
        return set()
    return {str(p.relative_to(root)) for p in root.rglob("*")}


class TestW44PartnerBagRegularsAndThirdSpace(unittest.TestCase):
    def test_01_ch127_partner_carry_bag_compact_bytes_away_no_debt_and_delivery(self) -> None:
        with tempfile.TemporaryDirectory(prefix="w44-partner-bag-") as td:
            root = Path(td)
            snap0 = lt_engine.read_living_town_snapshot(root, now_iso="2026-11-20T18:00:00+08:00")
            pp0 = snap0["partner_presence"]
            # Backward compat: all legacy partner_presence keys preserved
            for legacy_key in (
                "location_id",
                "status",
                "bringing_umbrella",
                "companion_note",
                "last_walk_seconds",
                "last_body_tag",
                "updated_at",
            ):
                self.assertIn(legacy_key, pp0)
            self.assertEqual(pp0["presence_state"], "at_home")
            self.assertLessEqual(pp0["compact_partner_bytes"], 80)
            self.assertTrue(pp0["zero_absence_debt"])

            # Go away_outside for 5 days -> zero absence debt / zero missing-days counter
            lt_engine.move_partner_to_spot(root, target_spot_id="away", now_iso="2026-11-20T18:05:00+08:00")
            lt_engine.log_neighbor_favor(
                root,
                regular_id="auntie_lin",
                favor_kind="watch_stall",
                note_cn="替林姨照看了一会儿门口面包篮",
                now_iso="2026-11-20T18:10:00+08:00",
            )
            for day_off in range(1, 6):
                lt_engine.advance_town_pulse(
                    root,
                    elapsed_hours=24.0,
                    now_iso=f"2026-11-{20 + day_off:02d}T10:00:00+08:00",
                )
            snap_away = lt_engine.read_living_town_snapshot(root, now_iso="2026-11-25T18:00:00+08:00")
            pp_away = snap_away["partner_presence"]
            self.assertEqual(pp_away["presence_state"], "away_outside")
            self.assertTrue(pp_away["zero_absence_debt"])
            for banned_debt_key in ("absence_debt", "missing_days", "days_absent", "absence_penalty"):
                self.assertNotIn(banned_debt_key, pp_away)
            lin_after = next(r for r in snap_away["regulars"] if r["regular_id"] == "auntie_lin")
            self.assertEqual(lin_after["familiarity_tier"], "regular")

            # Pick up 2 plant-based items on the way home (with operation_key idempotency)
            r1 = lt_engine.pick_up_on_way_home(
                root,
                spot_id="bakery_corner",
                item_label_cn="热烤红薯",
                quantity=2,
                operation_key="op_pick_1",
                now_iso="2026-11-25T18:10:00+08:00",
            )
            self.assertTrue(r1["ok"])
            self.assertEqual(r1["picked_item"]["display_cn"], "热烤红薯×2")
            self.assertEqual(len(r1["partner_carry_slot"]), 1)

            # Same operation_key replay does not double-add
            r1_rep = lt_engine.pick_up_on_way_home(
                root,
                spot_id="bakery_corner",
                item_label_cn="热烤红薯",
                quantity=2,
                operation_key="op_pick_1",
                now_iso="2026-11-25T18:11:00+08:00",
            )
            self.assertTrue(r1_rep["idempotent_replay"])
            self.assertEqual(len(r1_rep["partner_carry_slot"]), 1)

            # Conflicting payload on same operation_key -> 409
            with self.assertRaises(lt_engine.V05LivingTownError) as ctx_conf:
                lt_engine.pick_up_on_way_home(
                    root,
                    spot_id="bakery_corner",
                    item_label_cn="鲜奶",
                    quantity=1,
                    operation_key="op_pick_1",
                    now_iso="2026-11-25T18:12:00+08:00",
                )
            self.assertEqual(ctx_conf.exception.status_code, 409)

            # Reject meat/seafood item
            with self.assertRaises(lt_engine.V05LivingTownError) as ctx_meat:
                lt_engine.pick_up_on_way_home(
                    root,
                    spot_id="bakery_corner",
                    item_label_cn="烤\u9c7c串",
                    quantity=1,
                    now_iso="2026-11-25T18:13:00+08:00",
                )
            self.assertEqual(ctx_meat.exception.status_code, 400)
            self.assertEqual(ctx_meat.exception.reason_code, "NON_VEGETARIAN_ITEM")

            # Add 2nd valid item
            r2 = lt_engine.pick_up_on_way_home(
                root,
                spot_id="bakery_corner",
                item_label_cn="鲜奶",
                quantity=1,
                operation_key="op_pick_2",
                now_iso="2026-11-25T18:14:00+08:00",
            )
            self.assertEqual(len(r2["partner_carry_slot"]), 2)
            self.assertEqual(r2["partner_carry_slot"][1]["display_cn"], "鲜奶×1")
            self.assertLessEqual(r2["partner_presence"]["compact_partner_bytes"], 80)

            # 3rd item rejected with 409 CARRY_SLOT_FULL
            with self.assertRaises(lt_engine.V05LivingTownError) as ctx_full:
                lt_engine.pick_up_on_way_home(
                    root,
                    spot_id="bakery_corner",
                    item_label_cn="热栗子",
                    quantity=1,
                    now_iso="2026-11-25T18:15:00+08:00",
                )
            self.assertEqual(ctx_full.exception.status_code, 409)
            self.assertEqual(ctx_full.exception.reason_code, "CARRY_SLOT_FULL")

            # Claim an errand while carrying 2 items -> compact core STILL <= 80 bytes!
            r_err = lt_engine.claim_or_relay_town_errand(
                root,
                op="claim",
                errand_id="errand_fresh_milk_cafe_01",
                note_cn="顺手帮街角捎一瓶冰鲜奶",
                operation_key="op_err_claim_1",
                now_iso="2026-11-25T18:16:00+08:00",
            )
            self.assertEqual(r_err["held_errand_id"], "errand_fresh_milk_cafe_01")
            self.assertLessEqual(r_err["partner_presence"]["compact_partner_bytes"], 80)

            # Deliver carried item onto home table -> gentle aroma/warmth note, forced_popup == False
            r_del = lt_engine.deliver_carried_item(
                root,
                target_zone="table",
                item_label_cn="热烤红薯",
                operation_key="op_del_1",
                now_iso="2026-11-25T18:20:00+08:00",
            )
            self.assertTrue(r_del["ok"])
            self.assertFalse(r_del["forced_popup"])
            self.assertIn("热烤红薯×2", r_del["aroma_warmth_note_cn"])
            self.assertEqual(len(r_del["remaining_carry_slot"]), 1)
            self.assertEqual(r_del["partner_presence"]["presence_state"], "at_home")

    def test_02_ch127_dual_walk_errand_relay_and_street_corner_bump(self) -> None:
        with tempfile.TemporaryDirectory(prefix="w44-bump-walk-") as td:
            root = Path(td)
            # TA is at home -> pick_up_on_way_home does NOT bump
            r_no_bump = lt_engine.pick_up_on_way_home(
                root,
                spot_id="bakery_corner",
                item_label_cn="温橘子",
                quantity=1,
                now_iso="2026-11-20T17:30:00+08:00",
            )
            self.assertIsNone(r_no_bump["street_corner_bump"])

            # Subject moves TA to slope_corner (alias -> bakery_corner)
            lt_engine.set_subject_town_state(
                root,
                ta_location_id="slope_corner",
                now_iso="2026-11-20T17:35:00+08:00",
            )
            # Partner picks up on way home -> deterministic street_corner_bump!
            r_bump1 = lt_engine.pick_up_on_way_home(
                root,
                spot_id="bakery_corner",
                item_label_cn="盐卷面包",
                quantity=1,
                now_iso="2026-11-20T17:36:00+08:00",
            )
            self.assertIsNotNone(r_bump1["street_corner_bump"])
            self.assertTrue(r_bump1["street_corner_bump"]["bumped"])
            self.assertFalse(r_bump1["street_corner_bump"]["forced_popup"])

            # Partner moves home from away while TA is still at street_corner -> deterministic bump!
            lt_engine.move_partner_to_spot(root, target_spot_id="away", now_iso="2026-11-20T17:37:00+08:00")
            r_bump2 = lt_engine.move_partner_to_spot(root, target_spot_id="home", now_iso="2026-11-20T17:38:00+08:00")
            self.assertIsNotNone(r_bump2["street_corner_bump"])
            self.assertTrue(r_bump2["street_corner_bump"]["bumped"])

            # Respect refusal_lock_active -> NO bump
            lt_engine.set_subject_town_state(
                root,
                ta_location_id="street_corner",
                refusal_lock_active=True,
                now_iso="2026-11-20T17:39:00+08:00",
            )
            r_refuse_no_bump = lt_engine.move_partner_to_spot(root, target_spot_id="home", now_iso="2026-11-20T17:40:00+08:00")
            self.assertIsNone(r_refuse_no_bump["street_corner_bump"])

            # Release refusal lock -> invite_walk_together -> dual_walk & guest_mode == "dual_walk"
            lt_engine.set_subject_town_state(
                root,
                refusal_lock_active=False,
                now_iso="2026-11-20T17:41:00+08:00",
            )
            r_walk = lt_engine.invite_walk_together(
                root,
                target_spot_id="bakery_corner",
                now_iso="2026-11-20T17:42:00+08:00",
            )
            self.assertTrue(r_walk["accepted"])
            self.assertTrue(r_walk["dual_walk"])
            self.assertEqual(r_walk["guest_mode"], "dual_walk")
            self.assertEqual(r_walk["partner_presence"]["presence_state"], "co_walking")
            self.assertEqual(r_walk["partner_presence"]["guest_mode"], "dual_walk")

            # Claim -> relay_to_subject -> complete together while co_walking (coin_reward == 0!)
            lt_engine.claim_or_relay_town_errand(
                root,
                op="claim",
                errand_id="errand_bookshop_lozenge",
                note_cn="帮周叔捎一盒润喉糖",
                actor_side="partner",
                now_iso="2026-11-20T17:43:00+08:00",
            )
            r_rel = lt_engine.claim_or_relay_town_errand(
                root,
                op="relay_to_subject",
                errand_id="errand_bookshop_lozenge",
                note_cn="路过旧书铺顺手一块儿送过去",
                actor_side="partner",
                now_iso="2026-11-20T17:44:00+08:00",
            )
            self.assertEqual(r_rel["status"], "relayed_to_subject")
            self.assertEqual(r_rel["coin_reward"], 0)

            r_done = lt_engine.claim_or_relay_town_errand(
                root,
                op="complete",
                errand_id="errand_bookshop_lozenge",
                actor_side="subject",
                now_iso="2026-11-20T17:45:00+08:00",
            )
            self.assertEqual(r_done["status"], "completed")
            self.assertEqual(r_done["completed_by"], "together")
            self.assertEqual(r_done["coin_reward"], 0)
            self.assertIsNone(r_done["held_errand_id"])
            self.assertEqual(r_done["favor_record"]["coin_reward"], 0)

    def test_03_ch128_thin_notebook_128b_monotonic_taste_thread_and_world_director_worry(self) -> None:
        with tempfile.TemporaryDirectory(prefix="w44-notebook-") as td:
            root = Path(td)
            # Plan a fog day in WorldDirector -> synced into regular shop_worry_today (plant-only!)
            wd_mod.plan_daily_world_sheet_zero_llm(
                root,
                now_iso="2026-11-21T08:00:00+08:00",
                weather="fog",
            )

            # Seed uncle_zhou as "stranger" to verify monotonic progression stranger -> nodding -> regular -> close_regular
            lt_engine.set_regular_open_thread(
                root,
                regular_id="auntie_lin",
                open_thread="borrowed_umbrella_unreturned",
                operation_key="op_th_1",
                now_iso="2026-11-21T08:05:00+08:00",
            )
            raw_state = json.loads((root / "world" / "v05_living_town.json").read_text(encoding="utf-8"))
            raw_state["regulars"]["uncle_zhou"]["familiarity_tier"] = "stranger"
            (root / "world" / "v05_living_town.json").write_text(
                json.dumps(raw_state, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )

            # Taste note learned ONLY after >= 2 observations; reject meat/seafood
            with self.assertRaises(lt_engine.V05LivingTownError) as ctx_nonveg:
                lt_engine.observe_regular_taste_note(
                    root,
                    regular_id="auntie_lin",
                    taste_note_cn="多放\u732a\u8089",
                    now_iso="2026-11-21T08:10:00+08:00",
                )
            self.assertEqual(ctx_nonveg.exception.reason_code, "NON_VEGETARIAN_ITEM")

            obs1 = lt_engine.observe_regular_taste_note(
                root,
                regular_id="auntie_lin",
                taste_note_cn="不加香菜",
                now_iso="2026-11-21T08:11:00+08:00",
            )
            self.assertFalse(obs1["learned"])
            self.assertEqual(obs1["known_taste_notes"], [])

            obs2 = lt_engine.record_taste_observation(
                root,
                regular_id="auntie_lin",
                taste_note_cn="不加香菜",
                now_iso="2026-11-21T08:12:00+08:00",
            )
            self.assertTrue(obs2["learned"])
            self.assertTrue(obs2["newly_learned"])
            self.assertEqual(obs2["known_taste_notes"], ["不加香菜"])

            # Learn 2nd taste note, verify 3rd distinct taste note does not overflow max 2
            for idx in range(2):
                lt_engine.observe_regular_taste_note(
                    root,
                    regular_id="auntie_lin",
                    taste_note_cn="爱喝热汤",
                    now_iso=f"2026-11-21T08:{13 + idx:02d}:00+08:00",
                )
            for idx in range(2):
                obs3 = lt_engine.observe_regular_taste_note(
                    root,
                    regular_id="auntie_lin",
                    taste_note_cn="少糖微温",
                    now_iso=f"2026-11-21T08:{15 + idx:02d}:00+08:00",
                )
            self.assertEqual(len(obs3["known_taste_notes"]), 2)
            self.assertEqual(obs3["known_taste_notes"], ["不加香菜", "爱喝热汤"])
            self.assertTrue(obs3["capacity_reached"])

            # Read snapshot and audit thin_notebook <= 128B & zero numeric affection/trust scores & plant-only worry
            snap = lt_engine.read_living_town_snapshot(root, now_iso="2026-11-21T09:00:00+08:00")
            lin = next(r for r in snap["regulars"] if r["regular_id"] == "auntie_lin")
            nb = lin["thin_notebook"]
            self.assertEqual(nb["open_thread"], "borrowed_umbrella_unreturned")
            self.assertEqual(nb["shop_worry_today"], "morning_fog_no_ferry_greens")
            self.assertLessEqual(nb["compact_notebook_bytes"], 128)
            for reg in snap["regulars"]:
                rnb = reg["thin_notebook"]
                self.assertLessEqual(rnb["compact_notebook_bytes"], 128)
                self.assertNotIn("\u006d\u0061\u0063\u006b\u0065\u0072\u0065\u006c", rnb["shop_worry_today"])
                for score_key in ("affection", "affection_score", "trust_score", "intimacy_score", "bond_score", "favorability_score"):
                    self.assertNotIn(score_key, rnb)

            # Returning umbrella cleanly clears borrowed_umbrella_unreturned
            r_ret = lt_engine.log_neighbor_favor(
                root,
                regular_id="auntie_lin",
                favor_kind="return_umbrella",
                note_cn="把前天借的黑布伞擦干还给林姨",
                now_iso="2026-11-21T09:30:00+08:00",
            )
            self.assertTrue(r_ret["open_thread_cleared"])
            self.assertIsNone(r_ret["open_thread"])
            self.assertEqual(r_ret["coin_reward"], 0)
            self.assertEqual(r_ret["thin_notebook"]["last_favor_day"], "2026-11-21")
            self.assertLessEqual(r_ret["thin_notebook"]["compact_notebook_bytes"], 128)

            # Verify monotonic stranger -> nodding -> regular -> close_regular on uncle_zhou
            zhou0 = next(r for r in snap["regulars"] if r["regular_id"] == "uncle_zhou")
            self.assertEqual(zhou0["familiarity_tier"], "stranger")
            for k in range(3):
                lt_engine.observe_regular_taste_note(
                    root,
                    regular_id="uncle_zhou",
                    taste_note_cn="爱翻旧诗集",
                    now_iso=f"2026-11-21T10:0{k}:00+08:00",
                )
            snap_nod = lt_engine.read_living_town_snapshot(root, now_iso="2026-11-21T10:10:00+08:00")
            self.assertEqual(
                next(r for r in snap_nod["regulars"] if r["regular_id"] == "uncle_zhou")["familiarity_tier"],
                "nodding",
            )
            f1 = lt_engine.log_neighbor_favor(root, regular_id="uncle_zhou", favor_kind="share_spare_book", now_iso="2026-11-21T10:15:00+08:00")
            self.assertEqual(f1["familiarity_tier"], "regular")
            lt_engine.log_neighbor_favor(root, regular_id="uncle_zhou", favor_kind="watch_stall", now_iso="2026-11-21T10:20:00+08:00")
            f3 = lt_engine.log_neighbor_favor(root, regular_id="uncle_zhou", favor_kind="bring_ginger_tea", now_iso="2026-11-21T10:25:00+08:00")
            self.assertEqual(f3["familiarity_tier"], "close_regular")

    def test_04_ch123_old_zhou_errand_weather_shift_openings_and_non_guaranteed_porch_rescue(self) -> None:
        with tempfile.TemporaryDirectory(prefix="w44-ch123-") as td:
            root = Path(td)
            # 1) Old Zhou cross-spot errand 14:10-14:25
            s_slope = lt_engine.read_living_town_snapshot(root, now_iso="2026-11-20T14:11:00+08:00")
            z_slope = s_slope["regular_movements"]["by_regular"]["uncle_zhou"]
            self.assertEqual(z_slope["phase"], "en_route_out")
            self.assertTrue(z_slope["encounterable_on_slope"])
            self.assertTrue(z_slope["counter_empty"])
            self.assertFalse(z_slope["lozenge_tin_on_counter"])

            s_apoth = lt_engine.read_living_town_snapshot(root, now_iso="2026-11-20T14:16:00+08:00")
            z_apoth = s_apoth["regular_movements"]["by_regular"]["uncle_zhou"]
            self.assertEqual(z_apoth["phase"], "at_apothecary")
            self.assertTrue(z_apoth["counter_empty"])
            self.assertIn("去坡道口换零钱买润喉糖", z_apoth["wooden_sign_cn"])
            self.assertFalse(z_apoth["lozenge_tin_on_counter"])

            # After 14:25 (+ persisted via advance_town_pulse) -> tin on counter for 2 days!
            lt_engine.advance_town_pulse(root, elapsed_hours=0.5, now_iso="2026-11-20T14:26:00+08:00")
            s_ret = lt_engine.read_living_town_snapshot(root, now_iso="2026-11-20T14:26:00+08:00")
            z_ret = s_ret["regular_movements"]["by_regular"]["uncle_zhou"]
            self.assertEqual(z_ret["phase"], "returned_to_shop")
            self.assertFalse(z_ret["counter_empty"])
            self.assertTrue(z_ret["lozenge_tin_on_counter"])

            s_d1 = lt_engine.read_living_town_snapshot(root, now_iso="2026-11-21T11:00:00+08:00")
            self.assertTrue(s_d1["regular_movements"]["by_regular"]["uncle_zhou"]["lozenge_tin_on_counter"])
            s_d2 = lt_engine.read_living_town_snapshot(root, now_iso="2026-11-22T11:00:00+08:00")
            self.assertTrue(s_d2["regular_movements"]["by_regular"]["uncle_zhou"]["lozenge_tin_on_counter"])
            s_d3 = lt_engine.read_living_town_snapshot(root, now_iso="2026-11-23T11:00:00+08:00")
            self.assertFalse(s_d3["regular_movements"]["by_regular"]["uncle_zhou"]["lozenge_tin_on_counter"])

            # 2) Deterministic +-12m weather-shifted shop openings (never mechanical 10:00!)
            shifts_seen: set[int] = set()
            for day_num in range(1, 12):
                op_clear = lt_engine._compute_weather_shifted_opening("old_bookshop", f"2026-11-{day_num:02d}", "clear", 600)
                op_rain = lt_engine._compute_weather_shifted_opening("old_bookshop", f"2026-11-{day_num:02d}", "heavy_rain", 600)
                self.assertGreaterEqual(op_clear["weather_shift_minutes"], -12)
                self.assertLessEqual(op_clear["weather_shift_minutes"], 12)
                self.assertNotEqual(op_clear["weather_shift_minutes"], 0)
                self.assertNotEqual(op_clear["shifted_open_hhmm"], "10:00")
                self.assertGreater(op_rain["weather_shift_minutes"], 0)
                self.assertLessEqual(op_rain["weather_shift_minutes"], 12)
                shifts_seen.add(op_clear["weather_shift_minutes"])
            self.assertGreaterEqual(len(shifts_seen), 3)

            # 3) Non-guaranteed neighbor porch-cloth rescue (ALL 3 conditions required!)
            empty_root = Path(td) / "zero_write_porch"
            ev_no_home = lt_engine.evaluate_porch_cloth_rescue_zero_write(
                empty_root,
                neighbor_is_home=False,
                weather="heavy_rain",
                days_since_last_rescue=20,
                now_iso="2026-11-20T18:00:00+08:00",
            )
            self.assertFalse(empty_root.exists())
            self.assertFalse(ev_no_home["rescued"])
            self.assertFalse(ev_no_home["guaranteed"])
            self.assertEqual(ev_no_home["cloth_location"], "yard_line")
            self.assertEqual(ev_no_home["cloth_moisture"], "soaked")

            ev_light_rain = lt_engine.evaluate_porch_cloth_rescue_zero_write(
                empty_root,
                neighbor_is_home=True,
                weather="rain",
                days_since_last_rescue=20,
                now_iso="2026-11-20T18:00:00+08:00",
            )
            self.assertFalse(ev_light_rain["rescued"])

            ev_cooldown = lt_engine.evaluate_porch_cloth_rescue_zero_write(
                empty_root,
                neighbor_is_home=True,
                weather="heavy_rain",
                days_since_last_rescue=13,
                now_iso="2026-11-20T18:00:00+08:00",
            )
            self.assertFalse(ev_cooldown["rescued"])

            ev_all_three = lt_engine.evaluate_porch_cloth_rescue_zero_write(
                empty_root,
                neighbor_is_home=True,
                weather="heavy_rain",
                days_since_last_rescue=14,
                now_iso="2026-11-20T18:00:00+08:00",
            )
            self.assertTrue(ev_all_three["rescued"])
            self.assertEqual(ev_all_three["cloth_location"], "porch_hook")
            self.assertEqual(ev_all_three["cloth_moisture"], "dry")
            self.assertFalse(empty_root.exists())

            # Settle persistence: rescued on Nov 20 -> Nov 27 blocked (<14d) -> Dec 04 allowed (>=14d)
            st1 = lt_engine.settle_porch_cloth_rescue(
                root,
                neighbor_is_home=True,
                weather="heavy_rain",
                operation_key="op_porch_1",
                now_iso="2026-11-20T18:00:00+08:00",
            )
            self.assertTrue(st1["rescued"])
            st2 = lt_engine.settle_porch_cloth_rescue(
                root,
                neighbor_is_home=True,
                weather="heavy_rain",
                operation_key="op_porch_2",
                now_iso="2026-11-27T18:00:00+08:00",
            )
            self.assertFalse(st2["rescued"])
            st3 = lt_engine.settle_porch_cloth_rescue(
                root,
                neighbor_is_home=True,
                weather="heavy_rain",
                operation_key="op_porch_3",
                now_iso="2026-12-04T18:00:00+08:00",
            )
            self.assertTrue(st3["rescued"])

    def test_05_ch120_station_stamp_90s_drying_and_four_frame_photobooth_split(self) -> None:
        with tempfile.TemporaryDirectory(prefix="w44-ch120-") as td:
            root = Path(td)
            # 1) Station chipped rubber stamp closed immediately (<90s) -> mirror imprint + damp -> dry after 90s
            s_heavy = lt_engine.stamp_station_postmark(
                root,
                spot_id="river_pier",
                press_strength="heavy",
                close_notebook_immediately=True,
                operation_key="op_stamp_1",
                now_iso="2026-11-20T16:00:00+08:00",
            )
            self.assertTrue(s_heavy["ok"])
            self.assertTrue(s_heavy["opposite_page_mirror_imprint"])
            self.assertEqual(s_heavy["moisture"], "damp")
            self.assertEqual(s_heavy["stamp"]["chipped_corner"], "bottom_left")

            # At +45s (zero-write read): still damp & mirror imprint persists
            before_read = _snapshot_tree(root)
            snap_45 = lt_engine.read_living_town_snapshot(root, now_iso="2026-11-20T16:00:45+08:00")
            self.assertEqual(_snapshot_tree(root), before_read)
            self.assertEqual(snap_45["station_stamp"]["latest"]["moisture"], "damp")
            self.assertTrue(snap_45["station_stamp"]["latest"]["opposite_page_mirror_imprint"])

            # At +95s (zero-write read): dry after 90s, mirror imprint still recorded
            snap_95 = lt_engine.read_living_town_snapshot(root, now_iso="2026-11-20T16:01:35+08:00")
            self.assertEqual(snap_95["station_stamp"]["latest"]["moisture"], "dry")
            self.assertTrue(snap_95["station_stamp"]["latest"]["ink_dry"])
            self.assertTrue(snap_95["station_stamp"]["latest"]["opposite_page_mirror_imprint"])

            # Left open -> no mirror imprint
            s_open = lt_engine.stamp_station_postmark(
                root,
                spot_id="hillside_overlook",
                press_strength="light",
                close_notebook_immediately=False,
                operation_key="op_stamp_2",
                now_iso="2026-11-20T16:05:00+08:00",
            )
            self.assertFalse(s_open["opposite_page_mirror_imprint"])
            self.assertEqual(s_open["stamp"]["ink_impression"], "faint_missing_ink")

            # Invalid press_strength rejected
            with self.assertRaises(lt_engine.V05LivingTownError):
                lt_engine.stamp_station_postmark(root, spot_id="river_pier", press_strength="smash")

            # 2) 4-frame monochrome photobooth under railway bridge red curtain
            p_whole = lt_engine.snap_four_frame_photobooth(
                root,
                split_mode=False,
                operation_key="op_photo_1",
                now_iso="2026-11-20T16:10:00+08:00",
            )
            self.assertEqual(p_whole["material_units"], 2)
            self.assertEqual(p_whole["develop_minutes"], 5)
            self.assertEqual(p_whole["strip"]["frame_count"], 4)
            self.assertFalse(p_whole["strip"]["retake_allowed"])
            self.assertTrue(p_whole["conservation_ok"])

            p_split = lt_engine.snap_four_frame_photobooth(
                root,
                split_mode=True,
                operation_key="op_photo_2",
                now_iso="2026-11-20T16:11:00+08:00",
            )
            self.assertEqual(p_split["material_units"], 2)
            self.assertEqual(p_split["develop_minutes"], 5)
            self.assertEqual(p_split["upper_half"], "corkboard_pin")
            self.assertEqual(p_split["lower_half"], "booklet_bookmark")
            self.assertEqual(
                p_split["strip"]["upper_half_units"] + p_split["strip"]["lower_half_units"],
                p_split["material_units"],
            )
            self.assertEqual(p_split["conservation_total_units"], 2)
            self.assertTrue(p_split["conservation_ok"])

            # Develop check: t+2m -> developed=False; t+6m -> developed=True (zero-write)
            snap_dev0 = lt_engine.read_living_town_snapshot(root, now_iso="2026-11-20T16:13:00+08:00")
            self.assertFalse(snap_dev0["photobooth_strips"][-1]["developed"])
            snap_dev1 = lt_engine.read_living_town_snapshot(root, now_iso="2026-11-20T16:17:00+08:00")
            self.assertTrue(snap_dev1["photobooth_strips"][-1]["developed"])

    def test_06_view_allowlists_zero_write_symlink_and_forget_barrier(self) -> None:
        new_actions = (
            "pick_up_on_way_home",
            "deliver_carried_item",
            "claim_or_relay_town_errand",
            "stamp_station_postmark",
            "snap_four_frame_photobooth",
            "observe_regular_taste_note",
        )
        for act in new_actions:
            self.assertIn(act, town_view.PARTNER_ALLOWED_ACTIONS)
            self.assertIn(act, town_view.SUBJECT_ALLOWED_ACTIONS)
            self.assertIn(act, town_view.ACTION_ALLOWED_FIELDS)

        with tempfile.TemporaryDirectory(prefix="w44-view-") as td:
            root = Path(td)
            nonexistent = root / "fresh_root"
            c0, b0 = town_view.read_v05_living_town_view(nonexistent, now_iso="2026-11-20T14:15:00+08:00")
            self.assertEqual(c0, 200)
            self.assertFalse(nonexistent.exists())
            for key in ("regular_movements", "station_stamp", "photobooth_strips"):
                self.assertIn(key, b0)
                self.assertIn(key, b0["data"])

            # Partner invokes all new actions end-to-end via view
            c1, b1 = town_view.handle_v05_living_town_action(
                root,
                {
                    "action": "pick_up_on_way_home",
                    "spot_id": "bakery_corner",
                    "item_label_cn": "热烤红薯",
                    "quantity": 2,
                    "operation_key": "v_op_1",
                },
                has_subject_capability=False,
                now_iso="2026-11-20T18:00:00+08:00",
            )
            self.assertEqual(c1, 200)
            self.assertEqual(len(b1["partner_presence"]["partner_carry_slot"]), 1)

            c2, b2 = town_view.handle_v05_living_town_action(
                root,
                {"action": "deliver_carried_item", "target_zone": "kitchen", "item_index": 0, "operation_key": "v_op_2"},
                has_subject_capability=False,
                now_iso="2026-11-20T18:05:00+08:00",
            )
            self.assertEqual(c2, 200)
            self.assertFalse(b2["action_receipt"]["forced_popup"])

            c3, b3 = town_view.handle_v05_living_town_action(
                root,
                {"action": "claim_or_relay_town_errand", "op": "claim", "errand_id": "err_milk_01", "note_cn": "顺手捎鲜奶", "operation_key": "v_op_3"},
                has_subject_capability=False,
                now_iso="2026-11-20T18:06:00+08:00",
            )
            self.assertEqual(c3, 200)
            self.assertEqual(b3["partner_presence"]["held_errand_id"], "err_milk_01")

            c4, b4 = town_view.handle_v05_living_town_action(
                root,
                {"action": "stamp_station_postmark", "spot_id": "river_pier", "press_strength": "steady", "close_notebook_immediately": True, "operation_key": "v_op_4"},
                has_subject_capability=False,
                now_iso="2026-11-20T18:07:00+08:00",
            )
            self.assertEqual(c4, 200)
            self.assertTrue(b4["station_stamp"]["latest"]["opposite_page_mirror_imprint"])

            c5, b5 = town_view.handle_v05_living_town_action(
                root,
                {"action": "snap_four_frame_photobooth", "split_mode": True, "operation_key": "v_op_5"},
                has_subject_capability=False,
                now_iso="2026-11-20T18:08:00+08:00",
            )
            self.assertEqual(c5, 200)
            self.assertEqual(len(b5["photobooth_strips"]), 1)

            c6, _ = town_view.handle_v05_living_town_action(
                root,
                {"action": "observe_regular_taste_note", "regular_id": "auntie_lin", "taste_note_cn": "爱喝热汤", "operation_key": "v_op_6"},
                has_subject_capability=True,
                now_iso="2026-11-20T18:09:00+08:00",
            )
            self.assertEqual(c6, 200)

            # Reject unknown field & forged identity / score key
            c_unk, b_unk = town_view.handle_v05_living_town_action(
                root,
                {"action": "snap_four_frame_photobooth", "split_mode": False, "hack_field": 1},
                has_subject_capability=False,
            )
            self.assertEqual(c_unk, 400)
            self.assertEqual(b_unk["reason_code"], "INVALID_FIELDS")

            c_forged, _ = town_view.handle_v05_living_town_action(
                root,
                {"action": "observe_regular_taste_note", "regular_id": "auntie_lin", "taste_note_cn": "热茶", "affection_score": 99},
                has_subject_capability=False,
            )
            self.assertEqual(c_forged, 400)

            # Forget-Barrier fail_closed redacts all new fields cleanly
            rlf_file = root.joinpath(*rlf_mod.STATE_REL_PATH)
            rlf_file.parent.mkdir(parents=True, exist_ok=True)
            rlf_file.write_text("{corrupt_json", encoding="utf-8")
            c_fc, b_fc = town_view.read_v05_living_town_view(root, now_iso="2026-11-20T18:10:00+08:00")
            self.assertEqual(c_fc, 200)
            self.assertTrue(b_fc["barrier_fail_closed"])
            self.assertEqual(b_fc["regulars"], [])
            self.assertEqual(b_fc["regular_movements"]["active_errands"], [])
            self.assertEqual(b_fc["station_stamp"]["stamps"], [])
            self.assertEqual(b_fc["photobooth_strips"], [])
            self.assertIsNone(b_fc["partner_presence"]["held_errand_id"])

            ev_fc = lt_engine.evaluate_porch_cloth_rescue_zero_write(
                root,
                neighbor_is_home=True,
                weather="heavy_rain",
                days_since_last_rescue=20,
                now_iso="2026-11-20T18:10:00+08:00",
            )
            self.assertTrue(ev_fc["barrier_fail_closed"])
            self.assertFalse(ev_fc["rescued"])

        # Symlink defense on POSIX/WSL
        if os.name != "nt":
            with tempfile.TemporaryDirectory(prefix="w44-sym-") as td:
                s_root = Path(td)
                (s_root / "world").mkdir(parents=True)
                outside = Path(td) / "outside.json"
                outside.write_text("{}", encoding="utf-8")
                (s_root / "world" / "v05_living_town.json").symlink_to(outside)

                c_r, b_r = town_view.read_v05_living_town_view(s_root, now_iso="2026-11-20T18:10:00+08:00")
                self.assertEqual(c_r, 200)
                self.assertTrue(b_r["barrier_fail_closed"])

                c_w, b_w = town_view.handle_v05_living_town_action(
                    s_root,
                    {"action": "stamp_station_postmark", "spot_id": "river_pier", "press_strength": "steady"},
                    has_subject_capability=False,
                    now_iso="2026-11-20T18:10:00+08:00",
                )
                self.assertEqual(c_w, 400)
                self.assertEqual(b_w["reason_code"], "UNSAFE_SYMLINK")

    def test_07_source_hygiene_utf8_lf_zero_emoji_zero_meat_zero_pronouns(self) -> None:
        owned_files = (
            REPO_ROOT / "components" / "world" / "scripts" / "v05_living_town_engine.py",
            REPO_ROOT / "components" / "phone" / "v05_living_town_view.py",
            Path(__file__).resolve(),
        )
        forbidden_tokens = ("\u5979", "\u4ed6", "\u5343\u4ee3")
        for path in owned_files:
            raw = path.read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), f"BOM found in {path.name}")
            self.assertNotIn(b"\r", raw, f"CRLF found in {path.name}")
            txt = raw.decode("utf-8")
            for tok in forbidden_tokens:
                self.assertNotIn(tok, txt, f"Forbidden pronoun/name {tok!r} in {path.name}")
            for ch in txt:
                self.assertNotEqual(unicodedata.category(ch), "So", f"Emoji {ch!r} in {path.name}")
            for bad_cjk in _FORBIDDEN_CJK_MEAT_SEAFOOD:
                self.assertNotIn(bad_cjk, txt, f"Raw non-veg CJK token in {path.name}")
            en_words = set(re.findall(r"[a-z]+", txt.lower()))
            overlap = en_words & _FORBIDDEN_EN_ANIMAL_FOOD_WORDS
            self.assertEqual(overlap, set(), f"Raw non-veg EN tokens {overlap} in {path.name}")


if __name__ == "__main__":
    unittest.main()
