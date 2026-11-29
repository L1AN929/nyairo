#!/usr/bin/env python3
"""Wave 52 Closure Tests: Ch.117 Stereo Vertical Town Layers & Town Vitality Moments (M20/M25/M27/M29/M30/M32/M33/M34/M36).

Covers:
1. M27 Late-Night Warm Beacon in ``world_daily_rhythm`` (preserving 07..23 OPEN/CLOSED contract) & ``town_moments``;
2. Ch.117 Stereo Vertical Town Layers (``night_terrace``, ``stepping_stones_passable``, ``viaduct_acoustic_layer``,
   downhill ``valley_mist`` / ``ridge_sunlight`` plant/bakery scent advection & ``sound_scent_map`` enrichment);
3. M20 (90s railway crossing barrier pause), M25 (2-min warm-drink bench pause & stroll rejoin),
   M29 (warm footbath spot + rising steam + somatic warmth pulse), M30 (rainy-day borrowed shop umbrella -> clear return),
   M32 (1h post-rain damp park bench -> wipe_handkerchief / shift_dry_pavilion), M33 (missed morning-market chalk arrows & crate),
   M34 (secondhand bookshop pencil margin note -> hidden moss_* stone-step shortcut),
   M36 (late-summer evening distant sea fireworks strictly suppressed in deep sleep + snow_acoustic_damping + sea_of_clouds_visible);
4. Zero-write reads, FORBIDDEN_IDENTITY_KEYS, operation_key idempotency, symlink defense, Forget Barrier fail_closed & file hygiene.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unicodedata
import unittest
from datetime import datetime, timedelta, timezone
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
from components.phone import somatic_comfort_view as somatic_view
from components.phone import v05_living_town_view as town_view
from components.world.scripts import body_runtime as br
from components.world.scripts import v05_living_town_engine as lt_engine
from components.world.scripts import world_daily_rhythm as wdr

TZ_LOCAL = timezone(timedelta(hours=8))

_FORBIDDEN_MEAT_SEAFOOD: tuple[str, ...] = (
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
)


def _snapshot_tree(root: Path) -> set[str]:
    if not root.exists():
        return set()
    return {str(p.relative_to(root)) for p in root.rglob("*")}


class TestW52TownVitalityMomentsClosure(unittest.TestCase):
    def test_01_m27_world_daily_rhythm_late_night_beacon_preserves_open_closed_contract(self) -> None:
        # 14:00 daytime -> convenience_store OPEN, beacon inactive
        t_day = datetime(2026, 11, 20, 14, 0, tzinfo=TZ_LOCAL)
        r_day = wdr.daily_rhythm(t_day, environment={})
        self.assertFalse(r_day["late_night_beacon_active"])
        self.assertEqual(r_day["beacon_note_cn"], "")

        cs_day = wdr.location_availability("convenience_store", t_day, environment={})
        self.assertEqual(cs_day["status"], "OPEN")
        self.assertEqual(cs_day["reason_code"], "WITHIN_OPEN_HOURS")
        self.assertFalse(cs_day["late_night_beacon_active"])

        # 22:59 -> still OPEN, beacon still False
        t_2259 = datetime(2026, 11, 20, 22, 59, tzinfo=TZ_LOCAL)
        cs_2259 = wdr.location_availability("convenience_store", t_2259, environment={})
        self.assertEqual(cs_2259["status"], "OPEN")
        self.assertFalse(cs_2259["late_night_beacon_active"])

        # 23:30 & 02:15 -> convenience_store CLOSED (OUTSIDE_OPEN_HOURS) AND late_night_beacon_active == True!
        for hr, mn in ((23, 0), (23, 30), (0, 15), (4, 45)):
            t_late = datetime(2026, 11, 20, hr, mn, tzinfo=TZ_LOCAL)
            r_late = wdr.daily_rhythm(t_late, environment={})
            self.assertTrue(r_late["late_night_beacon_active"])
            self.assertEqual(r_late["beacon_note_cn"], "便利店柜台边与街角自动贩卖机还亮着安静暖光")

            cs_late = wdr.location_availability("convenience_store", t_late, environment={})
            self.assertEqual(cs_late["status"], "CLOSED")
            self.assertEqual(cs_late["reason_code"], "OUTSIDE_OPEN_HOURS")
            self.assertTrue(cs_late["late_night_beacon_active"])
            self.assertEqual(cs_late["beacon_note_cn"], "便利店柜台边与街角自动贩卖机还亮着安静暖光")

            vc_late = wdr.location_availability("vending_corner", t_late, environment={})
            self.assertEqual(vc_late["status"], "OPEN")
            self.assertTrue(vc_late["late_night_beacon_active"])
            self.assertEqual(vc_late["beacon_note_cn"], "便利店柜台边与街角自动贩卖机还亮着安静暖光")

        # 05:30 -> convenience_store CLOSED, beacon False (05:00..06:59 dawn)
        t_dawn = datetime(2026, 11, 20, 5, 30, tzinfo=TZ_LOCAL)
        cs_dawn = wdr.location_availability("convenience_store", t_dawn, environment={})
        self.assertEqual(cs_dawn["status"], "CLOSED")
        self.assertFalse(cs_dawn["late_night_beacon_active"])

        # Builtin all_location_availability still returns the 6 canonical locations
        all_avail = wdr.all_location_availability(t_day, environment={})
        self.assertEqual(len(all_avail), 6)

        # Projected in town_moments zero-write
        with tempfile.TemporaryDirectory(prefix="w52-m27-") as td:
            empty_root = Path(td) / "unbootstrapped"
            c_late, b_late = town_view.read_v05_living_town_view(
                empty_root,
                now_iso="2026-11-20T23:40:00+08:00",
            )
            self.assertEqual(c_late, 200)
            self.assertFalse(empty_root.exists())
            self.assertTrue(b_late["town_moments"]["late_night_beacon_active"])
            self.assertEqual(
                b_late["town_moments"]["beacon_note_cn"],
                "便利店柜台边与街角自动贩卖机还亮着安静暖光",
            )
            self.assertEqual(b_late["town_moments"], b_late["data"]["town_moments"])

    def test_02_ch117_stereo_vertical_town_layers_and_downhill_scent_advection(self) -> None:
        with tempfile.TemporaryDirectory(prefix="w52-stereo-") as td:
            root = Path(td)
            before = _snapshot_tree(root)
            c_night, b_night = town_view.read_v05_living_town_view(
                root,
                now_iso="2026-10-20T20:30:00+08:00",
            )
            self.assertEqual(c_night, 200)
            self.assertEqual(_snapshot_tree(root), before)
            sl = b_night["stereo_layers"]
            self.assertEqual(sl, b_night["data"]["stereo_layers"])

            # 1. night_terrace active at night, harbor lights visible, cool ridge breeze
            self.assertTrue(sl["night_terrace"]["active"])
            self.assertTrue(sl["night_terrace"]["harbor_lights_visible"])
            self.assertEqual(sl["night_terrace"]["breeze_tag"], "cool_ridge_breeze")
            self.assertEqual(sl["night_terrace"]["elevation_m"], 42)

            # Daytime -> night_terrace inactive, ridge_sunlight advection active
            _, b_noon = town_view.read_v05_living_town_view(
                root,
                now_iso="2026-10-20T13:00:00+08:00",
            )
            self.assertFalse(b_noon["stereo_layers"]["night_terrace"]["active"])
            self.assertTrue(b_noon["stereo_layers"]["ridge_sunlight"]["active"])
            self.assertFalse(b_noon["stereo_layers"]["valley_mist"]["active"])
            self.assertEqual(b_noon["stereo_layers"]["microclimate_advection"]["mode"], "ridge_sunlight")
            self.assertEqual(
                set(b_noon["stereo_layers"]["microclimate_advection"]["advected_scent_tags"]),
                {"bakery", "roasted_chestnut", "osmanthus"},
            )

            # sound_scent_map mid-slope spots enriched with downhill plant/bakery scents & zero meat
            by_spot = {r["spot_id"]: r for r in b_noon["sound_scent_map"]}
            self.assertTrue(by_spot["home"]["advected_from_upper_slope"])
            self.assertIn("烤栗子", by_spot["home"]["scent_cn"])
            self.assertIn("桂花", by_spot["home"]["scent_cn"])
            dumped_ssm = json.dumps(b_noon["sound_scent_map"], ensure_ascii=False)
            for bad in _FORBIDDEN_MEAT_SEAFOOD:
                self.assertNotIn(bad, dumped_ssm)

            # 2. stepping_stones_passable: low tide + clear -> True; low tide + heavy_rain/storm -> False; high tide -> False
            (root / "world").mkdir(parents=True, exist_ok=True)
            (root / "world" / "world_state.json").write_text(
                json.dumps({"weather": "clear", "low_tide": True}),
                encoding="utf-8",
            )
            s_low_clear = lt_engine.read_living_town_snapshot(root, now_iso="2026-10-20T16:30:00+08:00")
            self.assertTrue(s_low_clear["stereo_layers"]["stepping_stones_passable"])

            (root / "world" / "world_state.json").write_text(
                json.dumps({"weather": "heavy_rain", "low_tide": True}),
                encoding="utf-8",
            )
            s_low_storm = lt_engine.read_living_town_snapshot(root, now_iso="2026-10-20T16:30:00+08:00")
            self.assertFalse(s_low_storm["stereo_layers"]["stepping_stones_passable"])

            # 3. viaduct_acoustic_layer: muffled overhead train rumble + sheltered dry underpass during rain
            via = s_low_storm["stereo_layers"]["viaduct_acoustic_layer"]
            self.assertTrue(via["muffled_overhead_train_rumble"])
            self.assertTrue(via["sheltered_dry_underpass"])
            self.assertTrue(via["sheltered_during_rain"])
            self.assertEqual(via["underpass_ground_state"], "dry")
            self.assertTrue(s_low_storm["stereo_layers"]["valley_mist"]["active"])

            (root / "world" / "world_state.json").write_text(
                json.dumps({"weather": "clear", "low_tide": False}),
                encoding="utf-8",
            )
            s_high_clear = lt_engine.read_living_town_snapshot(root, now_iso="2026-10-20T12:00:00+08:00")
            self.assertFalse(s_high_clear["stereo_layers"]["stepping_stones_passable"])

    def test_03_m20_railway_crossing_90s_pause_and_m25_bench_two_min_stroll_rejoin(self) -> None:
        with tempfile.TemporaryDirectory(prefix="w52-m20-m25-") as td:
            root = Path(td)
            snap0 = lt_engine.read_living_town_snapshot(root, now_iso="2026-11-20T17:00:00+08:00")
            self.assertEqual(snap0["town_moments"]["crossing_barrier_wait_s"], 90)
            self.assertTrue(snap0["town_moments"]["train_cars_passing_cn"])

            # M20 via view action + operation_key idempotency
            c_m20, b_m20 = town_view.handle_v05_living_town_action(
                root,
                {
                    "action": "interact_town_moment",
                    "moment_kind": "railway_crossing",
                    "spot_id": "river_pier",
                    "operation_key": "op_m20_1",
                },
                has_subject_capability=True,
                now_iso="2026-11-20T17:01:00+08:00",
            )
            self.assertEqual(c_m20, 200)
            rcpt20 = b_m20["action_receipt"]
            self.assertEqual(rcpt20["crossing_barrier_wait_s"], 90)
            self.assertEqual(rcpt20["frustration_penalty"], 0)
            self.assertEqual(rcpt20["impatience_penalty"], 0)
            self.assertTrue(rcpt20["calm_wait"])
            self.assertEqual(b_m20["town_moments"]["railway_crossing"]["pause_count"], 1)

            c_m20_rep, b_m20_rep = town_view.handle_v05_living_town_action(
                root,
                {
                    "action": "interact_town_moment",
                    "moment_kind": "railway_crossing",
                    "spot_id": "river_pier",
                    "operation_key": "op_m20_1",
                },
                has_subject_capability=True,
                now_iso="2026-11-20T17:02:00+08:00",
            )
            self.assertEqual(c_m20_rep, 200)
            self.assertTrue(b_m20_rep["action_receipt"]["idempotent_replay"])
            self.assertEqual(b_m20_rep["town_moments"]["railway_crossing"]["pause_count"], 1)

            # M25: 2-minute convenience-store warm-drink bench pause & spontaneous stroll rejoin
            c_m25, b_m25 = town_view.handle_v05_living_town_action(
                root,
                {
                    "action": "bench_two_min_pause",
                    "venue_id": "convenience_store",
                    "drink_label_cn": "热玉米浓汤罐",
                    "rejoin_stroll": True,
                    "operation_key": "op_m25_1",
                },
                has_subject_capability=False,
                now_iso="2026-11-20T17:10:00+08:00",
            )
            self.assertEqual(c_m25, 200)
            self.assertEqual(b_m25["action_receipt"]["pause_seconds"], 120)
            self.assertTrue(b_m25["action_receipt"]["stroll_rejoined"])
            self.assertEqual(b_m25["partner_presence"]["status"], "walking_together")
            self.assertTrue(b_m25["town_moments"]["bench_two_min_pause"]["spontaneous_stroll_rejoin"])

    def test_04_m29_footbath_warmth_and_m30_borrowed_shop_umbrella_state_machine(self) -> None:
        with tempfile.TemporaryDirectory(prefix="w52-m29-m30-") as td:
            root = Path(td)
            body_dir = root / "data" / "body"
            store = br.BodyStore(body_dir)
            store.save_profile(br.build_profile())
            store.save_runtime(br.initial_runtime(at="2026-11-20T18:00:00+08:00"))
            warmth_before = store.load_runtime()["somatic"]["warmth"]

            # M29: Warm footbath spot in cool autumn/winter evening -> rising steam + somatic warmth boost
            c_fb, b_fb = town_view.handle_v05_living_town_action(
                root,
                {
                    "action": "use_town_footbath",
                    "spot_id": "river_pier",
                    "duration_minutes": 12,
                    "operation_key": "op_fb_1",
                },
                has_subject_capability=True,
                now_iso="2026-11-20T18:10:00+08:00",
            )
            self.assertEqual(c_fb, 200)
            self.assertTrue(b_fb["action_receipt"]["foot_warmth_recovered"])
            self.assertTrue(b_fb["action_receipt"]["rising_steam_visible"])
            self.assertIsNotNone(b_fb["action_receipt"]["somatic_warmth_pulse"])
            self.assertGreater(store.load_runtime()["somatic"]["warmth"], warmth_before)
            self.assertTrue(b_fb["town_moments"]["footbath_spot"]["foot_warmth_recovered"])

            # M30: Clear sky -> borrow_shop_umbrella rejected cleanly (409)
            c_clear_umb, b_clear_umb = town_view.handle_v05_living_town_action(
                root,
                {"action": "borrow_shop_umbrella", "venue_id": "old_bookshop"},
                has_subject_capability=True,
                now_iso="2026-11-20T18:15:00+08:00",
            )
            self.assertEqual(c_clear_umb, 409)
            self.assertEqual(b_clear_umb["reason_code"], "UMBRELLA_NOT_NEEDED_CLEAR_SKY")

            # Rainy day -> borrow_shop_umbrella sets loaned_umbrella_venue_id with zero guilt/debt
            (root / "world").mkdir(parents=True, exist_ok=True)
            (root / "world" / "world_state.json").write_text(
                json.dumps({"weather": "rain"}),
                encoding="utf-8",
            )
            c_bor, b_bor = town_view.handle_v05_living_town_action(
                root,
                {
                    "action": "borrow_shop_umbrella",
                    "venue_id": "old_bookshop",
                    "operation_key": "op_umb_borrow_1",
                },
                has_subject_capability=True,
                now_iso="2026-11-20T18:20:00+08:00",
            )
            self.assertEqual(c_bor, 200)
            self.assertEqual(b_bor["town_moments"]["loaned_umbrella_venue_id"], "old_bookshop")
            self.assertEqual(b_bor["action_receipt"]["guilt_penalty"], 0)
            self.assertEqual(b_bor["action_receipt"]["debt_score"], 0)
            self.assertTrue(b_bor["action_receipt"]["zero_guilt_debt"])

            # Next clear/passing visit -> return_ready_on_clear_visit == True -> return_shop_umbrella clears loan
            (root / "world" / "world_state.json").write_text(
                json.dumps({"weather": "clear"}),
                encoding="utf-8",
            )
            _, b_next_clear = town_view.read_v05_living_town_view(
                root,
                now_iso="2026-11-21T10:30:00+08:00",
            )
            self.assertTrue(b_next_clear["town_moments"]["shop_umbrella"]["return_ready_on_clear_visit"])

            c_ret, b_ret = town_view.handle_v05_living_town_action(
                root,
                {
                    "action": "return_shop_umbrella",
                    "venue_id": "old_bookshop",
                    "operation_key": "op_umb_return_1",
                },
                has_subject_capability=True,
                now_iso="2026-11-21T10:35:00+08:00",
            )
            self.assertEqual(c_ret, 200)
            self.assertIsNone(b_ret["town_moments"]["loaned_umbrella_venue_id"])
            self.assertTrue(b_ret["action_receipt"]["returned_on_clear_visit"])
            self.assertEqual(b_ret["action_receipt"]["guilt_penalty"], 0)
            self.assertEqual(b_ret["town_moments"]["shop_umbrella"]["return_count"], 1)

            # Idempotent replay on return_shop_umbrella does not fail with NO_LOANED_UMBRELLA
            c_ret_rep, b_ret_rep = town_view.handle_v05_living_town_action(
                root,
                {
                    "action": "return_shop_umbrella",
                    "venue_id": "old_bookshop",
                    "operation_key": "op_umb_return_1",
                },
                has_subject_capability=True,
                now_iso="2026-11-21T10:36:00+08:00",
            )
            self.assertEqual(c_ret_rep, 200)
            self.assertTrue(b_ret_rep["action_receipt"]["idempotent_replay"])

    def test_05_m32_post_rain_damp_bench_m33_missed_market_chalk_and_m34_curio_shortcut(self) -> None:
        with tempfile.TemporaryDirectory(prefix="w52-m32-m33-m34-") as td:
            root = Path(td)
            # M32: Rain at 14:00, clears at 14:00 -> at 14:30 (30m <= 60m) bench_damp_after_rain == True
            lt_engine.advance_town_pulse(
                root,
                elapsed_hours=1.0,
                weather_override="rain",
                now_iso="2026-11-21T14:00:00+08:00",
            )
            lt_engine.advance_town_pulse(
                root,
                elapsed_hours=0.5,
                weather_override="clear",
                now_iso="2026-11-21T14:30:00+08:00",
            )
            s_30m = lt_engine.read_living_town_snapshot(root, now_iso="2026-11-21T14:30:00+08:00")
            self.assertTrue(s_30m["town_moments"]["bench_damp_after_rain"])
            self.assertEqual(
                s_30m["town_moments"]["damp_park_bench"]["fallback_options"],
                ["wipe_handkerchief", "shift_dry_pavilion"],
            )

            # Both wipe_handkerchief and shift_dry_pavilion succeed cleanly
            c_wipe, b_wipe = town_view.handle_v05_living_town_action(
                root,
                {
                    "action": "interact_town_moment",
                    "moment_kind": "damp_park_bench",
                    "choice": "wipe_handkerchief",
                    "operation_key": "op_m32_wipe",
                },
                has_subject_capability=False,
                now_iso="2026-11-21T14:35:00+08:00",
            )
            self.assertEqual(c_wipe, 200)
            self.assertEqual(b_wipe["action_receipt"]["choice"], "wipe_handkerchief")
            self.assertTrue(b_wipe["action_receipt"]["seat_dry_ready"])

            c_pav, b_pav = town_view.handle_v05_living_town_action(
                root,
                {
                    "action": "interact_town_moment",
                    "moment_kind": "damp_park_bench",
                    "choice": "shift_dry_pavilion",
                    "operation_key": "op_m32_pav",
                },
                has_subject_capability=False,
                now_iso="2026-11-21T14:40:00+08:00",
            )
            self.assertEqual(c_pav, 200)
            self.assertEqual(b_pav["action_receipt"]["choice"], "shift_dry_pavilion")

            # At 15:15 (75m > 60m after 14:00 rain clearing) -> bench_damp_after_rain == False (zero-write!)
            s_75m = lt_engine.read_living_town_snapshot(root, now_iso="2026-11-21T15:15:00+08:00")
            self.assertFalse(s_75m["town_moments"]["bench_damp_after_rain"])

            # M33: Next day Sunday (2026-11-22) after missed Saturday morning market -> chalk arrows & crate trace
            s_sun = lt_engine.read_living_town_snapshot(root, now_iso="2026-11-22T09:30:00+08:00")
            m33 = s_sun["town_moments"]["missed_market_chalk_trace"]
            self.assertTrue(m33["active"])
            self.assertTrue(m33["chalk_arrows_visible"])
            self.assertTrue(m33["leftover_crate_visible"])
            self.assertEqual(m33["guilt_penalty"], 0)
            self.assertIn("粉笔", m33["chalk_trace_cn"])

            # M34: Secondhand bookshop/curio margin pencil note unlocks moss_bookshop_overlook shortcut
            pre_state, _ = lt_engine._load_state_zero_write(
                root,
                lt_engine._extract_world_context_zero_write(root, lt_engine._parse_now("2026-11-22T11:00:00+08:00")),
            )
            walk_before = lt_engine._compute_walk_between(pre_state, "old_bookshop", "hillside_overlook")
            self.assertFalse(walk_before["shortcut_applied"])

            c_m34, b_m34 = town_view.handle_v05_living_town_action(
                root,
                {
                    "action": "unlock_shortcut_from_curio_note",
                    "shortcut_id": "moss_bookshop_overlook",
                    "book_title": "海坂植物写生旧册",
                    "margin_note_cn": "铅笔淡字记着：旧书铺后老电线杆旁石阶直通坡顶。",
                    "operation_key": "op_m34_1",
                },
                has_subject_capability=True,
                now_iso="2026-11-22T11:05:00+08:00",
            )
            self.assertEqual(c_m34, 200)
            self.assertTrue(b_m34["action_receipt"]["newly_unlocked"])
            self.assertEqual(b_m34["action_receipt"]["shortcut_id"], "moss_bookshop_overlook")
            unlocked_ids = [s["shortcut_id"] for s in b_m34["elevation_map"]["discovered_shortcuts"]]
            self.assertIn("moss_bookshop_overlook", unlocked_ids)
            self.assertTrue(b_m34["action_receipt"]["walk_preview"]["shortcut_applied"])
            self.assertLess(
                b_m34["action_receipt"]["walk_preview"]["walk_seconds"],
                walk_before["walk_seconds"],
            )

    def test_06_m36_distant_sea_fireworks_deep_sleep_suppression_snow_damping_and_sea_of_clouds(self) -> None:
        with tempfile.TemporaryDirectory(prefix="w52-m36-") as td:
            root = Path(td)
            # 1. Late-summer evening (Aug 20, 20:30) when awake -> distant_sea_fireworks active!
            c_awake, b_awake = town_view.read_v05_living_town_view(
                root,
                now_iso="2026-08-20T20:30:00+08:00",
            )
            self.assertEqual(c_awake, 200)
            fw_awake = b_awake["town_moments"]["distant_sea_fireworks"]
            self.assertTrue(fw_awake["active"])
            self.assertTrue(fw_awake["audible"])
            self.assertTrue(fw_awake["heard"])
            self.assertFalse(fw_awake["suppressed_by_deep_sleep"])
            self.assertFalse(fw_awake["outbound_push_allowed"])
            self.assertIn("花火", fw_awake["note_cn"])

            # 2. Non-evening (13:00) or non-late-summer (Nov 20, 20:30) -> inactive
            s_day = lt_engine.read_living_town_snapshot(root, now_iso="2026-08-20T13:00:00+08:00")
            self.assertFalse(s_day["town_moments"]["distant_sea_fireworks"]["active"])
            s_nov = lt_engine.read_living_town_snapshot(root, now_iso="2026-11-20T20:30:00+08:00")
            self.assertFalse(s_nov["town_moments"]["distant_sea_fireworks"]["active"])

            # 3. Deep sleep via sleeping=True kwarg -> STRICTLY suppressed/unheard!
            c_slp_kw, b_slp_kw = town_view.read_v05_living_town_view(
                root,
                now_iso="2026-08-20T20:30:00+08:00",
                sleeping=True,
            )
            self.assertEqual(c_slp_kw, 200)
            fw_kw = b_slp_kw["town_moments"]["distant_sea_fireworks"]
            self.assertFalse(fw_kw["active"])
            self.assertFalse(fw_kw["audible"])
            self.assertFalse(fw_kw["heard"])
            self.assertTrue(fw_kw["suppressed_by_deep_sleep"])
            self.assertEqual(fw_kw["note_cn"], "")

            # 4. Deep sleep via life/v09_daily_living_state.json -> STRICTLY suppressed/unheard & zero-write!
            (root / "life").mkdir(parents=True, exist_ok=True)
            (root / "life" / "v09_daily_living_state.json").write_text(
                json.dumps(
                    {
                        "schema": "nyairo.v09.daily_living.v1",
                        "live_override": {
                            "primitive": "sleeping",
                            "kind": "sleeping",
                            "quiet_sleep": True,
                            "started_at": "2026-08-20T20:00:00+08:00",
                            "ends_at": "2026-08-21T07:00:00+08:00",
                        },
                    }
                ),
                encoding="utf-8",
            )
            before_files = _snapshot_tree(root)
            c_slp_f, b_slp_f = town_view.read_v05_living_town_view(
                root,
                now_iso="2026-08-20T20:30:00+08:00",
            )
            self.assertEqual(c_slp_f, 200)
            self.assertEqual(_snapshot_tree(root), before_files)
            fw_file = b_slp_f["town_moments"]["distant_sea_fireworks"]
            self.assertFalse(fw_file["active"])
            self.assertFalse(fw_file["audible"])
            self.assertFalse(fw_file["heard"])
            self.assertTrue(fw_file["suppressed_by_deep_sleep"])
            self.assertEqual(fw_file["note_cn"], "")

            # 5. snow_acoustic_damping & sea_of_clouds_visible
            (root / "world").mkdir(parents=True, exist_ok=True)
            (root / "world" / "world_state.json").write_text(
                json.dumps({"weather": "snow", "season": "winter"}),
                encoding="utf-8",
            )
            s_snow = lt_engine.read_living_town_snapshot(root, now_iso="2026-12-20T21:00:00+08:00")
            self.assertTrue(s_snow["town_moments"]["snow_acoustic_damping"])
            self.assertFalse(s_snow["town_moments"]["sea_of_clouds_visible"])

            (root / "world" / "world_state.json").write_text(
                json.dumps({"weather": "fog", "season": "autumn"}),
                encoding="utf-8",
            )
            s_clouds = lt_engine.read_living_town_snapshot(root, now_iso="2026-10-20T07:00:00+08:00")
            self.assertFalse(s_clouds["town_moments"]["snow_acoustic_damping"])
            self.assertTrue(s_clouds["town_moments"]["sea_of_clouds_visible"])
            self.assertTrue(s_clouds["overlook_sightlines"]["sea_of_clouds_visible"])

    def test_07_security_gates_forbidden_identity_keys_forget_barrier_fail_closed_and_symlink(self) -> None:
        with tempfile.TemporaryDirectory(prefix="w52-sec-") as td:
            root = Path(td)
            for act_name in (
                "interact_town_moment",
                "bench_two_min_pause",
                "use_town_footbath",
                "borrow_shop_umbrella",
                "return_shop_umbrella",
                "unlock_shortcut_from_curio_note",
            ):
                c_bad, b_bad = town_view.handle_v05_living_town_action(
                    root,
                    {"action": act_name, "actor_side": "subject"},
                    has_subject_capability=False,
                )
                self.assertEqual(c_bad, 400)
                self.assertEqual(b_bad["reason_code"], "INVALID_FIELDS")

            # Operation key conflict (409)
            town_view.handle_v05_living_town_action(
                root,
                {"action": "use_town_footbath", "duration_minutes": 10, "operation_key": "op_conflict_1"},
                has_subject_capability=True,
                now_iso="2026-11-20T18:00:00+08:00",
            )
            c_conf, b_conf = town_view.handle_v05_living_town_action(
                root,
                {"action": "use_town_footbath", "duration_minutes": 25, "operation_key": "op_conflict_1"},
                has_subject_capability=True,
                now_iso="2026-11-20T18:01:00+08:00",
            )
            self.assertEqual(c_conf, 409)
            self.assertEqual(b_conf["reason_code"], "OPERATION_KEY_CONFLICT")

            # Forget Barrier fail_closed sanitizes stereo_layers & town_moments and blocks mutations
            rlf_file = root.joinpath(*rlf_mod.STATE_REL_PATH)
            rlf_file.parent.mkdir(parents=True, exist_ok=True)
            rlf_file.write_text("{corrupt_rlf_json", encoding="utf-8")

            c_fc, b_fc = town_view.read_v05_living_town_view(root, now_iso="2026-08-20T20:30:00+08:00")
            self.assertEqual(c_fc, 200)
            self.assertTrue(b_fc["barrier_fail_closed"])
            self.assertTrue(b_fc["stereo_layers"]["barrier_fail_closed"])
            self.assertTrue(b_fc["town_moments"]["barrier_fail_closed"])
            self.assertFalse(b_fc["town_moments"]["distant_sea_fireworks"]["active"])
            self.assertIsNone(b_fc["town_moments"]["loaned_umbrella_venue_id"])

            c_mut_fc, _ = town_view.handle_v05_living_town_action(
                root,
                {"action": "use_town_footbath", "duration_minutes": 10},
                has_subject_capability=True,
                now_iso="2026-08-20T20:31:00+08:00",
            )
            self.assertEqual(c_mut_fc, 409)

        if os.name != "nt":
            with tempfile.TemporaryDirectory(prefix="w52-sym-") as td:
                s_root = Path(td)
                (s_root / "life").mkdir(parents=True, exist_ok=True)
                outside = Path(td) / "outside_sleep.json"
                outside.write_text('{"sleeping": true}', encoding="utf-8")
                (s_root / "life" / "v09_daily_living_state.json").symlink_to(outside)

                c_sym, b_sym = town_view.read_v05_living_town_view(s_root, now_iso="2026-08-20T20:30:00+08:00")
                self.assertEqual(c_sym, 200)
                self.assertTrue(b_sym["barrier_fail_closed"])

                c_wsym, b_wsym = town_view.handle_v05_living_town_action(
                    s_root,
                    {"action": "bench_two_min_pause", "drink_label_cn": "热麦茶"},
                    now_iso="2026-08-20T20:31:00+08:00",
                )
                self.assertEqual(c_wsym, 400)
                self.assertEqual(b_wsym["reason_code"], "UNSAFE_SYMLINK")

    def test_08_source_hygiene_utf8_lf_zero_bom_zero_cr_zero_emoji_zero_pronouns_zero_meat(self) -> None:
        owned_files = (
            REPO_ROOT / "components" / "world" / "scripts" / "v05_living_town_engine.py",
            REPO_ROOT / "components" / "phone" / "v05_living_town_view.py",
            REPO_ROOT / "components" / "world" / "scripts" / "world_daily_rhythm.py",
            Path(__file__).resolve(),
        )
        forbidden_tokens = ("\u5979", "\u4ed6", "\u5343\u4ee3")

        for path in owned_files:
            raw = path.read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), f"BOM found in {path.name}")
            self.assertNotIn(b"\r", raw, f"CR found in {path.name}")
            txt = raw.decode("utf-8")
            for bad_tok in forbidden_tokens:
                self.assertNotIn(bad_tok, txt, f"Forbidden token {bad_tok!r} in {path.name}")
            for ch in txt:
                self.assertNotEqual(unicodedata.category(ch), "So", f"Emoji {ch!r} in {path.name}")

        this_txt = Path(__file__).resolve().read_text(encoding="utf-8")
        for bad_meat in _FORBIDDEN_MEAT_SEAFOOD:
            self.assertNotIn(bad_meat, this_txt)


if __name__ == "__main__":
    unittest.main()
