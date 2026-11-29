#!/usr/bin/env python3
"""Wave 43 Track B tests (Ch.118, Ch.119, Ch.122):
Local Town Bylaws, 3-Outcome Blank-Lot Evolution, North-Wall Ivy Enamel Plaque,
Punctual :00/:30 Ferry Timetable, Dusk Sodium Streetlamp Cascade, Rare Spectacles
with >=12d Calm Cooldown, and v05_living_town_view / world_director / set_smoke_knob.
"""

from __future__ import annotations

import json
import os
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
from components.world.scripts import v05_season_solar_pulse as ssp
from components.worldgen import generator as wg_generator
from components.worldgen import procedural as wg_procedural
from components.worldgen import schema as wg_schema
from components.worldgen import validator as wg_validator

_FORBIDDEN_ANIMAL_ESCAPES: tuple[str, ...] = (
    "\u9c7c",
    "\u8089",
    "\u867e",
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


class TestW43TownBylawsAndFerryLamps(unittest.TestCase):
    def test_01_procedural_bylaws_determinism_coverage_and_plant_only_trust_corners(self) -> None:
        b1 = wg_procedural.synthesize_local_bylaws("4242")
        b2 = wg_procedural.synthesize_local_bylaws(4242)
        templ = wg_procedural.synthesize_procedural_template(4242)
        self.assertEqual(b1, b2)
        self.assertEqual(templ["local_bylaws"], b1)
        self.assertIn("blank_lot_evolution", templ)
        self.assertEqual(templ["blank_lot_evolution"]["days_lived_threshold"], 14)
        self.assertEqual(templ["blank_lot_evolution"]["visits_threshold"], 5)

        seen_supply: set[str] = set()
        seen_bio: set[str] = set()
        seen_arcade: set[bool] = set()
        for seed in range(1, 40):
            bylaws = wg_procedural.synthesize_local_bylaws(str(seed))
            seen_supply.add(bylaws["supply_lifeline"])
            seen_bio.add(bylaws["town_biorhythm"])
            seen_arcade.add(bool(bylaws["rain_covered_arcade"]))

            if bylaws["supply_lifeline"] == "island_ferry_0900":
                cfg = bylaws["supply_lifeline_config"]
                self.assertEqual(cfg["arrival_time"], "09:00")
                self.assertEqual(cfg["fog_max_consecutive_suspension_days"], 1)
                self.assertTrue(cfg["free_ginger_tea_urn"])
            else:
                cfg = bylaws["supply_lifeline_config"]
                self.assertEqual(cfg["arrival_time"], "23:30")
                self.assertEqual(cfg["peak_restock_window"], "00:00-02:00")
                self.assertEqual(cfg["coupling_chime_time"], "23:30")

            bio_cfg = bylaws["town_biorhythm_config"]
            self.assertGreaterEqual(bio_cfg["min_all_night_open_spots"], 1)
            self.assertTrue(bio_cfg["all_night_open_spots"])
            if bylaws["town_biorhythm"] == "siesta_bamboo_curtain_13_15":
                self.assertEqual(bio_cfg["siesta_window"], "13:00-15:00")
                self.assertEqual(bio_cfg["summer_night_close"], "22:30")
                self.assertLess(bio_cfg["walk_pace_multiplier"], 1.0)
            else:
                self.assertEqual(bio_cfg["morning_open"], "05:30")
                self.assertEqual(bio_cfg["evening_close"], "18:30")

            trust = bylaws["street_trust_corners"]
            self.assertEqual(set(trust["seasonal_items"]), {"figs", "bamboo_shoots", "lemongrass"})
            serialized = json.dumps(bylaws, ensure_ascii=False)
            for bad in _FORBIDDEN_ANIMAL_ESCAPES:
                self.assertNotIn(bad, serialized)

        self.assertEqual(seen_supply, {"island_ferry_0900", "midnight_freight_2330"})
        self.assertEqual(seen_bio, {"siesta_bamboo_curtain_13_15", "early_mist_market_0530"})
        self.assertEqual(seen_arcade, {True, False})

    def test_02_worldgen_generator_and_schema_backward_compat_8key_world_json(self) -> None:
        # Classic 8-key world.json stays strictly 8 keys
        classic_docs = wg_generator.generate_world(seed=929711, theme="coastal_town")
        validated_classic = wg_schema.validate_world_doc(classic_docs["world.json"])
        self.assertEqual(len(validated_classic), 8)
        self.assertNotIn("local_bylaws", validated_classic)
        self.assertNotIn("blank_lot_evolution", validated_classic)

        # Procedural world.json preserves local_bylaws & blank_lot_evolution through package roundtrip
        proc_docs = wg_generator.generate_world(seed=929711, theme="procedural")
        self.assertEqual(wg_validator.validate_package(proc_docs), [])
        self.assertIn("local_bylaws", proc_docs["world.json"])
        self.assertIn("blank_lot_evolution", proc_docs["world.json"])

        with tempfile.TemporaryDirectory(prefix="w43-pkg-") as td:
            pkg_dir = Path(td) / "pkg"
            wg_schema.write_package(pkg_dir, proc_docs)
            loaded = wg_schema.load_package(pkg_dir, verify=True)
            self.assertEqual(loaded["world.json"]["local_bylaws"], proc_docs["world.json"]["local_bylaws"])
            self.assertEqual(loaded["world.json"]["blank_lot_evolution"], proc_docs["world.json"]["blank_lot_evolution"])

        # Reject invalid supply_lifeline or animal token in street_trust_corners
        bad_doc = json.loads(json.dumps(proc_docs["world.json"]))
        bad_doc["local_bylaws"]["supply_lifeline"] = "helicopter_noon"
        with self.assertRaises(wg_schema.WorldPackageError):
            wg_schema.validate_world_doc(bad_doc)

        bad_meat_doc = json.loads(json.dumps(proc_docs["world.json"]))
        bad_meat_doc["local_bylaws"]["street_trust_corners"]["title_cn"] = "\u9c7c\u5e72\u7bee"
        with self.assertRaises(wg_schema.WorldPackageError):
            wg_schema.validate_world_doc(bad_meat_doc)

    def test_03_blank_grove_three_outcomes_including_tea_normalization(self) -> None:
        # Unsettled when <14 days or <5 visits
        unsettled = lt_engine._evolve_blank_grove_extended(13, [{"carried_kind": "hot_tea"}] * 6)
        self.assertEqual(unsettled["grove_outcome_id"], "unsettled")
        self.assertEqual(unsettled["grove_stage"], "老树下的留白空坪")

        # 1) Tea / hot_tea / warm_tea / book -> reading_pavilion
        with tempfile.TemporaryDirectory(prefix="w43-grove-tea-") as td:
            root = Path(td)
            (root / "world").mkdir(parents=True)
            (root / "world" / "world_state.json").write_text(
                json.dumps({"days_lived": 16, "weather": "heavy_rain"}),
                encoding="utf-8",
            )
            for idx, kind in enumerate(("tea", "hot_tea", "warm_tea", "book", "stationery")):
                lt_engine.visit_third_space(
                    root,
                    spot_id="blank_grove",
                    carried_kind=kind,
                    now_iso=f"2026-11-21T10:{10 + idx:02d}:00+08:00",
                )
            snap = lt_engine.read_living_town_snapshot(root, now_iso="2026-11-21T11:00:00+08:00")
            gs = snap["ground_strata"]
            self.assertEqual(gs["grove_outcome_id"], "reading_pavilion")
            self.assertEqual(gs["grove_stage"], "老树遮雨读书廊")
            self.assertEqual(gs["days_lived_threshold"], 14)
            self.assertEqual(gs["visits_threshold"], 5)
            self.assertTrue(gs["rain_sheltered_reading"])
            self.assertFalse(gs["saturday_market_active"])
            self.assertFalse(gs["sunlit_cat_steps_active"])

        # 2) Food / drink -> picnic_stone_table (Saturday morning market active)
        with tempfile.TemporaryDirectory(prefix="w43-grove-picnic-") as td:
            root = Path(td)
            (root / "world").mkdir(parents=True)
            (root / "world" / "world_state.json").write_text(
                json.dumps({"days_lived": 15, "weather": "clear"}),
                encoding="utf-8",
            )
            for idx in range(5):
                lt_engine.visit_third_space(
                    root,
                    spot_id="blank_grove",
                    carried_kind="food" if idx % 2 == 0 else "ingredient",
                    now_iso=f"2026-11-20T10:{10 + idx:02d}:00+08:00",
                )
            # 2026-11-21 is Saturday
            sat_snap = lt_engine.read_living_town_snapshot(root, now_iso="2026-11-21T10:00:00+08:00")
            self.assertEqual(sat_snap["ground_strata"]["grove_outcome_id"], "picnic_stone_table")
            self.assertTrue(sat_snap["ground_strata"]["saturday_market_active"])
            # 2026-11-22 is Sunday -> market inactive outside Saturday morning
            sun_snap = lt_engine.read_living_town_snapshot(root, now_iso="2026-11-22T10:00:00+08:00")
            self.assertFalse(sun_snap["ground_strata"]["saturday_market_active"])

        # 3) Empty walk -> sunny_cat_steps
        with tempfile.TemporaryDirectory(prefix="w43-grove-steps-") as td:
            root = Path(td)
            (root / "world").mkdir(parents=True)
            (root / "world" / "world_state.json").write_text(
                json.dumps({"days_lived": 20, "weather": "clear"}),
                encoding="utf-8",
            )
            for idx in range(5):
                lt_engine.visit_third_space(
                    root,
                    spot_id="blank_grove",
                    carried_kind="empty",
                    now_iso=f"2026-11-20T15:{10 + idx:02d}:00+08:00",
                )
            snap_steps = lt_engine.read_living_town_snapshot(root, now_iso="2026-11-21T14:00:00+08:00")
            self.assertEqual(snap_steps["ground_strata"]["grove_outcome_id"], "sunny_cat_steps")
            self.assertTrue(snap_steps["ground_strata"]["sunlit_cat_steps_active"])

    def test_04_north_wall_boston_ivy_accumulated_temp_and_winter_enamel_plaque(self) -> None:
        with tempfile.TemporaryDirectory(prefix="w43-ivy-") as td:
            root = Path(td)
            (root / "world").mkdir(parents=True)
            (root / "world" / "world_state.json").write_text(
                json.dumps({"days_lived": 400, "weather": "clear"}),
                encoding="utf-8",
            )
            expectations = (
                ("2026-04-15T12:00:00+08:00", "spring_sprout", False),
                ("2026-07-15T12:00:00+08:00", "summer_canopy", False),
                ("2026-10-28T12:00:00+08:00", "autumn_crimson", False),
                ("2026-12-20T12:00:00+08:00", "winter_bare", True),
            )
            prev_temp = -1.0
            for iso_ts, exp_stage, exp_plaque in expectations:
                snap = lt_engine.read_living_town_snapshot(root, now_iso=iso_ts)
                gs = snap["ground_strata"]
                self.assertEqual(gs["north_wall_ivy_stage"], exp_stage)
                self.assertEqual(gs["enamel_town_plaque_visible"], exp_plaque)
                self.assertEqual(gs["north_wall_ivy"]["second_year_eave_extension_cm"], 16)
                if exp_stage != "winter_bare":
                    self.assertGreater(gs["north_wall_ivy_accumulated_temp_c"], prev_temp)
                    prev_temp = gs["north_wall_ivy_accumulated_temp_c"]
                else:
                    self.assertEqual(gs["north_wall_ivy_accumulated_temp_c"], 0.0)

    def test_05_ferry_timetable_prep_whistle_missed_boat_and_1825_last_return(self) -> None:
        with tempfile.TemporaryDirectory(prefix="w43-ferry-") as td:
            root = Path(td)
            # 16:28 prep whistle audible at bakery_corner
            s_28 = lt_engine.read_living_town_snapshot(root, now_iso="2026-11-19T16:28:00+08:00")
            ft_28 = s_28["ferry_and_lamps"]["ferry_timetable"]
            self.assertTrue(ft_28["prep_whistle_active"])
            self.assertIn("bakery_corner", ft_28["audible_at"])
            self.assertTrue(s_28["third_spaces"]["river_pier"]["ferry_running"])
            self.assertEqual(s_28["third_spaces"]["river_pier"]["next_ferry_minutes"], 2)

            # 16:30 punctual departure
            s_30 = lt_engine.read_living_town_snapshot(root, now_iso="2026-11-19T16:30:00+08:00")
            ft_30 = s_30["ferry_and_lamps"]["ferry_timetable"]
            self.assertTrue(ft_30["boarding_now"])
            self.assertFalse(ft_30["missed_boat"])

            # 16:31 missed boat -> wait on pier bench or take bay gravel road
            s_31 = lt_engine.read_living_town_snapshot(root, now_iso="2026-11-19T16:31:00+08:00")
            ft_31 = s_31["ferry_and_lamps"]["ferry_timetable"]
            self.assertTrue(ft_31["missed_boat"])
            self.assertTrue(ft_31["just_departed"])
            self.assertEqual(ft_31["choices"], ["wait_on_pier_bench", "take_bay_gravel_road"])
            self.assertFalse(ft_31["error_popup"])

            # 18:25 last ferry 3-whistle auto return -> nobody stranded overnight
            s_last = lt_engine.read_living_town_snapshot(root, now_iso="2026-11-19T18:25:00+08:00")
            ft_last = s_last["ferry_and_lamps"]["ferry_timetable"]
            self.assertTrue(ft_last["last_ferry_three_whistles"])
            self.assertEqual(ft_last["whistle_count"], 3)
            self.assertTrue(ft_last["auto_board_last_ferry_return"])
            self.assertFalse(ft_last["stranded_overnight_possible"])

    def test_06_dusk_sodium_streetlamp_cascade_90s_warmup_and_single_flickering_lamp(self) -> None:
        with tempfile.TemporaryDirectory(prefix="w43-lamps-") as td:
            root = Path(td)
            # Autumn (2026-10-19) sunset_min == 1050 (17:30). Low alley ignites at 17:25, hilltop at 17:35 (~10m spread).
            self.assertEqual(ssp.SEASON_MICROCLIMATE_PROFILES["autumn"]["sunset_min"], 1050)

            s_pre = lt_engine.read_living_town_snapshot(root, now_iso="2026-10-19T17:24:30+08:00")
            self.assertEqual(s_pre["ferry_and_lamps"]["season"], "autumn")
            self.assertEqual(s_pre["ferry_and_lamps"]["zones"]["low_alley"]["state"], "off")
            self.assertEqual(s_pre["ferry_and_lamps"]["zones"]["low_alley"]["lit_ratio"], 0.0)

            # 17:25:30 -> 30s into low_alley ignition -> dim_orange_warmup_90s
            s_warm = lt_engine.read_living_town_snapshot(root, now_iso="2026-10-19T17:25:30+08:00")
            fl_warm = s_warm["ferry_and_lamps"]
            self.assertEqual(fl_warm["zones"]["low_alley"]["state"], "dim_orange_warmup_90s")
            self.assertEqual(fl_warm["zones"]["hilltop_overlook"]["state"], "off")
            self.assertAlmostEqual(fl_warm["low_alley_lead_minutes"], 10.0, places=1)
            self.assertEqual(fl_warm["flickering_lamp_count"], 1)

            # 17:30:00 (exact sunset) -> low_alley warm_amber (1.0), hilltop_overlook still off (0.0)
            s_sunset = lt_engine.read_living_town_snapshot(root, now_iso="2026-10-19T17:30:00+08:00")
            fl_sun = s_sunset["ferry_and_lamps"]
            self.assertEqual(fl_sun["zones"]["low_alley"]["state"], "warm_amber")
            self.assertEqual(fl_sun["zones"]["low_alley"]["lit_ratio"], 1.0)
            self.assertEqual(fl_sun["zones"]["hilltop_overlook"]["state"], "off")
            self.assertEqual(fl_sun["zones"]["hilltop_overlook"]["lit_ratio"], 0.0)
            self.assertGreater(fl_sun["total_lit_ratio"], 0.0)
            self.assertLess(fl_sun["total_lit_ratio"], 1.0)

            # 17:38:00 -> hilltop_overlook finished 90s warmup -> all zones warm_amber
            s_post = lt_engine.read_living_town_snapshot(root, now_iso="2026-10-19T17:38:00+08:00")
            self.assertEqual(s_post["ferry_and_lamps"]["zones"]["hilltop_overlook"]["state"], "warm_amber")
            self.assertEqual(s_post["ferry_and_lamps"]["total_lit_ratio"], 1.0)

            # Winter (2026-11-19 after Lidong) sunset_min == 990 (16:30) -> low alley lights ~16:25
            s_win_sunset = lt_engine.read_living_town_snapshot(root, now_iso="2026-11-19T16:30:00+08:00")
            self.assertEqual(s_win_sunset["ferry_and_lamps"]["season"], "winter")
            self.assertEqual(s_win_sunset["ferry_and_lamps"]["zones"]["low_alley"]["lit_ratio"], 1.0)
            self.assertEqual(s_win_sunset["ferry_and_lamps"]["zones"]["hilltop_overlook"]["lit_ratio"], 0.0)

    def test_07_rare_spectacles_12d_cooldown_first_snow_dampening_and_east_double_rainbow(self) -> None:
        with tempfile.TemporaryDirectory(prefix="w43-spec-") as td:
            root = Path(td)
            # Day 0 (2026-11-20): first_snow_hush triggers with >50% noise dampening & 0 outbound push
            res_d0 = lt_engine.advance_town_pulse(
                root,
                elapsed_hours=1.0,
                weather_override="snow",
                now_iso="2026-11-20T21:00:00+08:00",
            )
            spec0 = res_d0["rare_spectacle"]
            self.assertIsNotNone(spec0)
            assert spec0 is not None
            self.assertEqual(spec0["spectacle_id"], "first_snow_hush")
            self.assertGreater(spec0["noise_dampening_ratio"], 0.5)
            self.assertFalse(spec0["outbound_push_allowed"])

            # Day +5 (2026-11-25, <12d cooldown): morning fog does NOT trigger hillside_sea_of_clouds
            res_d5 = lt_engine.advance_town_pulse(
                root,
                elapsed_hours=1.0,
                weather_override="fog",
                now_iso="2026-11-25T06:30:00+08:00",
            )
            self.assertIsNone(res_d5["rare_spectacle"])

            # Day +12 (2026-12-02, >=12d cooldown): hillside_sea_of_clouds allowed again!
            res_d12 = lt_engine.advance_town_pulse(
                root,
                elapsed_hours=1.0,
                weather_override="fog",
                now_iso="2026-12-02T06:30:00+08:00",
            )
            self.assertIsNotNone(res_d12["rare_spectacle"])
            self.assertEqual(res_d12["rare_spectacle"]["spectacle_id"], "hillside_sea_of_clouds")
            self.assertFalse(res_d12["rare_spectacle"]["outbound_push_allowed"])

        # East-facing-only sunshower double rainbow
        with tempfile.TemporaryDirectory(prefix="w43-rainbow-") as td:
            root = Path(td)
            (root / "world").mkdir(parents=True)
            (root / "world" / "world_state.json").write_text(
                json.dumps({"weather": "sunshower", "season": "summer"}),
                encoding="utf-8",
            )
            _, west_view = town_view.read_v05_living_town_view(
                root,
                now_iso="2026-07-18T17:40:00+08:00",
                facing_direction="west",
            )
            west_spec = west_view["rare_spectacle"]
            self.assertIsNotNone(west_spec)
            self.assertTrue(west_spec["window_tint_cue_only"])
            self.assertFalse(west_spec["double_rainbow_visible"])
            self.assertNotEqual(west_spec["spectacle_id"], "sunshower_double_rainbow")

            _, east_view = town_view.read_v05_living_town_view(
                root,
                now_iso="2026-07-18T17:40:00+08:00",
                facing_direction="east",
            )
            east_spec = east_view["rare_spectacle"]
            self.assertIsNotNone(east_spec)
            self.assertEqual(east_spec["spectacle_id"], "sunshower_double_rainbow")
            self.assertTrue(east_spec["double_rainbow_visible"])
            self.assertFalse(east_spec["window_tint_cue_only"])
            self.assertFalse(east_spec["outbound_push_allowed"])

        # August new moon bioluminescent surf
        with tempfile.TemporaryDirectory(prefix="w43-surf-") as td:
            root = Path(td)
            (root / "world").mkdir(parents=True)
            (root / "world" / "world_state.json").write_text(
                json.dumps({"weather": "clear", "season": "summer"}),
                encoding="utf-8",
            )
            snap_surf = lt_engine.read_living_town_snapshot(root, now_iso="2026-08-13T22:00:00+08:00")
            self.assertIsNotNone(snap_surf["rare_spectacle"])
            self.assertEqual(snap_surf["rare_spectacle"]["spectacle_id"], "august_new_moon_bioluminescent_surf")
            self.assertTrue(snap_surf["rare_spectacle"]["requires_unlit_dark_beach"])
            self.assertFalse(snap_surf["rare_spectacle"]["bottle_collectible_allowed"])

    def test_08_town_bylaws_live_fog_max_1d_ginger_tea_and_midnight_freight(self) -> None:
        # Island ferry: thick fog Day 1 suspends stock + free ginger tea urn; Day 2 fog resumes (max 1d)
        with tempfile.TemporaryDirectory(prefix="w43-bylaw-ferry-") as td:
            root = Path(td)
            (root / "world").mkdir(parents=True)
            bylaws_island = wg_procedural.synthesize_local_bylaws("island_test")
            bylaws_island["supply_lifeline"] = "island_ferry_0900"
            bylaws_island["town_biorhythm"] = "siesta_bamboo_curtain_13_15"
            bylaws_island["rain_covered_arcade"] = True
            (root / "world" / "world_state.json").write_text(
                json.dumps({"weather": "fog", "fog_streak_days": 1, "local_bylaws": bylaws_island}),
                encoding="utf-8",
            )
            s_day1 = lt_engine.read_living_town_snapshot(root, now_iso="2026-07-15T14:00:00+08:00")
            live1 = s_day1["town_bylaws"]["live_status"]
            self.assertTrue(live1["ferry_stock_suspended_today"])
            self.assertTrue(live1["free_ginger_tea_urn"])
            self.assertTrue(live1["bamboo_curtains_down_now"])
            self.assertEqual(live1["walk_pace_multiplier"], 0.75)

            # Consecutive fog day 2 -> max 1d cap prevents 2nd consecutive suspension
            (root / "world" / "world_state.json").write_text(
                json.dumps({"weather": "fog", "fog_streak_days": 2, "local_bylaws": bylaws_island}),
                encoding="utf-8",
            )
            s_day2 = lt_engine.read_living_town_snapshot(root, now_iso="2026-07-16T21:30:00+08:00")
            live2 = s_day2["town_bylaws"]["live_status"]
            self.assertFalse(live2["ferry_stock_suspended_today"])
            self.assertTrue(live2["summer_night_open_until_2230"])

        # Midnight freight 23:30 + early mist market 05:30
        with tempfile.TemporaryDirectory(prefix="w43-bylaw-freight-") as td:
            root = Path(td)
            (root / "world").mkdir(parents=True)
            bylaws_fr = wg_procedural.synthesize_local_bylaws("freight_test")
            bylaws_fr["supply_lifeline"] = "midnight_freight_2330"
            bylaws_fr["town_biorhythm"] = "early_mist_market_0530"
            (root / "world" / "world_state.json").write_text(
                json.dumps({"weather": "clear", "local_bylaws": bylaws_fr}),
                encoding="utf-8",
            )
            s_2330 = lt_engine.read_living_town_snapshot(root, now_iso="2026-10-15T23:30:00+08:00")
            self.assertTrue(s_2330["town_bylaws"]["live_status"]["freight_coupling_chime_now"])
            self.assertGreaterEqual(s_2330["town_bylaws"]["live_status"]["all_night_open_count"], 1)

            s_0100 = lt_engine.read_living_town_snapshot(root, now_iso="2026-10-16T01:00:00+08:00")
            self.assertTrue(s_0100["town_bylaws"]["live_status"]["bakery_convenience_fullest_now"])

    def test_09_view_world_director_set_smoke_knob_zero_write_symlink_and_forget_barrier(self) -> None:
        with tempfile.TemporaryDirectory(prefix="w43-view-") as td:
            root = Path(td)
            nonexistent = root / "does_not_exist"
            c0, b0 = town_view.read_v05_living_town_view(nonexistent, now_iso="2026-11-19T18:00:00+08:00")
            self.assertEqual(c0, 200)
            self.assertFalse(nonexistent.exists())
            self.assertIn("world_director", b0)
            self.assertIn("town_bylaws", b0)
            self.assertIn("ferry_and_lamps", b0)
            self.assertEqual(b0["world_director"]["smoke_knob"], "offline_zero")

            # Partner sets smoke_knob to light_ink + idempotent operation_key replay
            self.assertIn("set_smoke_knob", town_view.PARTNER_ALLOWED_ACTIONS)
            c_set, b_set = town_view.handle_v05_living_town_action(
                root,
                {"action": "set_smoke_knob", "smoke_knob": "light_ink", "operation_key": "op_knob_1"},
                has_subject_capability=False,
                now_iso="2026-11-19T18:05:00+08:00",
            )
            self.assertEqual(c_set, 200)
            self.assertEqual(b_set["world_director"]["smoke_knob"], "light_ink")

            c_rep, b_rep = town_view.handle_v05_living_town_action(
                root,
                {"action": "set_smoke_knob", "smoke_knob": "light_ink", "operation_key": "op_knob_1"},
                has_subject_capability=False,
                now_iso="2026-11-19T18:06:00+08:00",
            )
            self.assertEqual(c_rep, 200)
            self.assertEqual(b_rep["world_director"]["smoke_knob"], "light_ink")

            # Invalid smoke_knob rejected with 400
            c_bad, b_bad = town_view.handle_v05_living_town_action(
                root,
                {"action": "set_smoke_knob", "smoke_knob": "cloud_giant"},
                has_subject_capability=False,
                now_iso="2026-11-19T18:07:00+08:00",
            )
            self.assertEqual(c_bad, 400)
            self.assertEqual(b_bad["reason_code"], "INVALID_SMOKE_KNOB")

            # Zero-write check on populated root
            before_tree = _snapshot_tree(root)
            c_read, b_read = town_view.read_v05_living_town_view(root, now_iso="2026-11-19T18:10:00+08:00")
            self.assertEqual(c_read, 200)
            self.assertEqual(_snapshot_tree(root), before_tree)
            self.assertEqual(b_read["world_director"]["smoke_knob"], "light_ink")

        # Forget-Barrier fail_closed check (corrupt RLF state)
        with tempfile.TemporaryDirectory(prefix="w43-barrier-") as td:
            b_root = Path(td)
            rlf_file = b_root.joinpath(*rlf_mod.STATE_REL_PATH)
            rlf_file.parent.mkdir(parents=True, exist_ok=True)
            rlf_file.write_text("{corrupt_json", encoding="utf-8")
            c_fc, b_fc = town_view.read_v05_living_town_view(b_root, now_iso="2026-11-19T18:10:00+08:00")
            self.assertEqual(c_fc, 200)
            self.assertTrue(b_fc["barrier_fail_closed"])
            self.assertTrue(b_fc["world_director"]["barrier_fail_closed"])
            self.assertEqual(b_fc["regulars"], [])

        # Symlink defense on world/v05_world_director.json (POSIX/WSL)
        if os.name != "nt":
            with tempfile.TemporaryDirectory(prefix="w43-sym-") as td:
                s_root = Path(td)
                (s_root / "world").mkdir(parents=True)
                outside = Path(td) / "outside.json"
                outside.write_text("{}", encoding="utf-8")
                (s_root / "world" / "v05_world_director.json").symlink_to(outside)
                c_sym, b_sym = town_view.read_v05_living_town_view(s_root, now_iso="2026-11-19T18:10:00+08:00")
                self.assertEqual(c_sym, 200)
                self.assertTrue(b_sym["barrier_fail_closed"])
                c_wsym, _ = town_view.handle_v05_living_town_action(
                    s_root,
                    {"action": "set_smoke_knob", "smoke_knob": "offline_zero"},
                    now_iso="2026-11-19T18:10:00+08:00",
                )
                self.assertEqual(c_wsym, 400)

    def test_10_source_hygiene_utf8_lf_zero_emoji_zero_meat_zero_pronouns(self) -> None:
        owned_files = (
            REPO_ROOT / "components" / "worldgen" / "procedural.py",
            REPO_ROOT / "components" / "worldgen" / "generator.py",
            REPO_ROOT / "components" / "worldgen" / "schema.py",
            REPO_ROOT / "components" / "world" / "scripts" / "v05_living_town_engine.py",
            REPO_ROOT / "components" / "phone" / "v05_living_town_view.py",
            Path(__file__).resolve(),
        )
        forbidden_she = "\u5979"
        forbidden_chiyo = "\u5343\u4ee3"
        forbidden_he = "\u4ed6"

        for path in owned_files:
            raw = path.read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), f"BOM found in {path.name}")
            self.assertNotIn(b"\r", raw, f"CRLF found in {path.name}")
            txt = raw.decode("utf-8")
            self.assertNotIn(forbidden_she, txt, f"Forbidden pronoun in {path.name}")
            self.assertNotIn(forbidden_chiyo, txt, f"Forbidden name in {path.name}")
            for ch in txt:
                self.assertNotEqual(unicodedata.category(ch), "So", f"Emoji {ch!r} in {path.name}")

        for strict_path in (
            REPO_ROOT / "components" / "world" / "scripts" / "v05_living_town_engine.py",
            REPO_ROOT / "components" / "phone" / "v05_living_town_view.py",
            Path(__file__).resolve(),
        ):
            txt = strict_path.read_text(encoding="utf-8")
            self.assertNotIn(forbidden_he, txt, f"Unexpected pronoun in {strict_path.name}")

        this_txt = Path(__file__).resolve().read_text(encoding="utf-8")
        for bad in _FORBIDDEN_ANIMAL_ESCAPES:
            self.assertNotIn(bad, this_txt)


if __name__ == "__main__":
    unittest.main()
