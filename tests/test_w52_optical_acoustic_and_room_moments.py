#!/usr/bin/env python3
"""Wave 52 acceptance tests: Ch.116 room micro-optics/acoustics, Ch.109/114-115
tangible everyday objects, indoor vitality moments (M05/M07/M08/M14/M18),
duplicate fridge carton collision, inverted plate-lid soup warmth retention,
Forget Barrier fail_closed, symlink hardening, zero-write reads & file hygiene.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import tempfile
import unicodedata
import unittest
from datetime import datetime, timedelta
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

from components.life.scripts import v02_representation_lease_forget as rlf_mod  # noqa: E402
from components.phone import v05_home_craft_view as craft_view  # noqa: E402
from components.world.scripts import v05_home_craft_engine as craft_engine  # noqa: E402
from components.world.scripts import v08_universal_matter as matter_engine  # noqa: E402

T0 = "2026-10-18T14:00:00+08:00"

FORBIDDEN_MEAT_SEAFOOD_WORDS: tuple[str, ...] = (
    "\u8089",
    "\u732a",
    "\u725b",
    "\u9e21",
    "\u9e2d",
    "\u7f8a",
    "\u9c7c",
    "\u867e",
    "\u87f9",
    "\u8d1d",
    "\u706b\u817f",
    "\u57f9\u6839",
    "\u9999\u80a0",
    "\u6392\u9aa8",
    "\u70b8\u732a\u6392",
    "\u8089\u677e",
    "\u6d77\u9c9c",
    "\u8783",
)

FORBIDDEN_PRONOUN_WORDS: tuple[str, ...] = (
    "\u5979",
    "\u4ed6",
    "\u5343\u4ee3",
)


def _at(minutes: int, base: str = T0) -> str:
    return (datetime.fromisoformat(base) + timedelta(minutes=minutes)).isoformat(timespec="seconds")


def _snapshot_tree(root: Path) -> dict[str, tuple[int, int, str]]:
    snap: dict[str, tuple[int, int, str]] = {}
    if not root.exists() and not root.is_symlink():
        return snap
    if root.is_symlink():
        st = root.lstat()
        snap["<root_symlink>"] = (0, int(st.st_mtime_ns), "symlink")
        return snap
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root).as_posix()
        st = p.lstat()
        if p.is_symlink():
            snap[rel] = (0, int(st.st_mtime_ns), "symlink")
        elif p.is_file():
            snap[rel] = (
                int(st.st_size),
                int(st.st_mtime_ns),
                hashlib.sha256(p.read_bytes()).hexdigest(),
            )
        else:
            snap[rel] = (0, int(st.st_mtime_ns), "dir")
    return snap


def _write_json_lf(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    path.write_bytes(raw)


class TestWave52RoomMicrophysicsAndMoments(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="nyairo-w52-room-")
        self.tmp = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_01_ch116_optics_acoustics_zero_write_glass_book_radio_dusk_chair_and_ring(self) -> None:
        # 1) Unbootstrapped nonexistent root stays 100% zero-write
        missing = self.tmp / "missing_room_root"
        opt_missing = craft_engine.project_room_micro_optics_and_acoustics_zero_write(
            missing, now_iso="2026-10-18T12:00:00+08:00"
        )
        self.assertFalse(missing.exists())
        self.assertTrue(opt_missing["zero_write"])
        self.assertEqual(opt_missing["llm_calls"], 0)
        self.assertEqual(opt_missing["reflection_mode"], "clear_daytime_exterior")
        self.assertGreater(opt_missing["outdoor_lux"], opt_missing["indoor_lux"])

        # 2) Night rain with warm lamp -> warm amber indoor reflection + sea-buoy shortwave
        root = self.tmp / "optics_room"
        _write_json_lf(
            root / "world" / "world_state.json",
            {"weather": "rain", "season": "autumn", "lamp_on": True},
        )
        before_read = _snapshot_tree(root)
        opt_night = craft_engine.project_room_micro_optics_and_acoustics_zero_write(
            root, now_iso="2026-10-18T21:30:00+08:00"
        )
        self.assertEqual(_snapshot_tree(root), before_read)
        self.assertEqual(opt_night["reflection_mode"], "warm_amber_indoor_reflection")
        self.assertGreater(opt_night["indoor_lux"], opt_night["outdoor_lux"])
        self.assertTrue(opt_night["window_glass_reflection"]["exterior_rain_streak_overlay"])
        self.assertTrue(opt_night["rainy_night_sea_buoy_active"])
        self.assertFalse(opt_night["cat_eye_glow"])
        self.assertFalse(opt_night["dusk_rim_glint_active"])

        # 3) Tune brass-knob desk radio -> cat_eye_glow True & warm paper-cone response
        c_mint, b_mint = craft_view.handle_v05_home_craft_action(
            root,
            {"action": "mint_shortwave_callsign", "operation_key": "op_w52_sw_mint"},
            has_subject_capability=False,
            now_iso="2026-10-18T21:30:00+08:00",
        )
        self.assertEqual(c_mint, 200)
        cs = b_mint["action_receipt"]["callsign"]
        c_tune, b_tune = craft_view.handle_v05_home_craft_action(
            root,
            {"action": "tune_shortwave_callsign", "callsign": cs, "operation_key": "op_w52_sw_tune"},
            has_subject_capability=True,
            now_iso="2026-10-18T21:31:00+08:00",
        )
        self.assertEqual(c_tune, 200)
        moa_tuned = b_tune["micro_optics_and_acoustics"]
        self.assertEqual(moa_tuned, b_tune["data"]["micro_optics_and_acoustics"])
        self.assertTrue(moa_tuned["cat_eye_glow"])
        self.assertGreater(moa_tuned["paper_cone_warmth"], 0.8)
        self.assertLess(moa_tuned["inter_station_static_grain"], 0.2)

        # Detune brass knob between stations -> cat_eye_glow off & high static grain
        c_detune, b_detune = craft_view.handle_v05_home_craft_action(
            root,
            {
                "action": "update_room_moment_state",
                "radio_tuning_offset": 0.65,
                "chair_tilt_deg": 45.0,
                "operation_key": "op_w52_detune",
            },
            has_subject_capability=True,
            now_iso="2026-10-18T21:35:00+08:00",
        )
        self.assertEqual(c_detune, 200)
        moa_detuned = b_detune["micro_optics_and_acoustics"]
        self.assertFalse(moa_detuned["cat_eye_glow"])
        self.assertGreater(moa_detuned["inter_station_static_grain"], 0.6)
        # Chair tilt strictly clamped to [-12.0, +12.0]
        self.assertEqual(moa_detuned["chair_tilt_deg"], 12.0)

        c_tilt_neg, b_tilt_neg = craft_view.handle_v05_home_craft_action(
            root,
            {
                "action": "update_room_moment_state",
                "chair_tilt_deg": -28.5,
                "operation_key": "op_w52_tilt_neg",
            },
            has_subject_capability=False,
            now_iso="2026-10-18T21:36:00+08:00",
        )
        self.assertEqual(c_tilt_neg, 200)
        self.assertEqual(b_tilt_neg["micro_optics_and_acoustics"]["chair_tilt_deg"], -12.0)

        # 4) Clear late afternoon / dusk -> 3s window-lattice scanline & ceramic mug rim glint
        _write_json_lf(
            root / "world" / "world_state.json",
            {"weather": "clear", "season": "autumn", "lamp_on": False},
        )
        opt_dusk = craft_engine.project_room_micro_optics_and_acoustics_zero_write(
            root, now_iso="2026-10-18T17:15:00+08:00"
        )
        self.assertTrue(opt_dusk["dusk_rim_glint_active"])
        self.assertTrue(opt_dusk["dusk_scanline_and_surfaces"]["lattice_scanline_active"])
        self.assertEqual(opt_dusk["dusk_scanline_and_surfaces"]["lattice_scanline_duration_s"], 3)
        self.assertTrue(opt_dusk["dusk_scanline_and_surfaces"]["ceramic_mug_rim_glint"])

        # 5) Wet tabletop tea ring center-outward drying progress in v08_universal_matter & Ch.116 projection
        matter_engine.compose_open_act(
            root,
            {
                "intent_cn": "桌上留下一圈湿茶渍",
                "steps": [
                    {
                        "op": "INTRODUCE_ITEM",
                        "object_id": "tea_ring_01",
                        "label_cn": "桌面茶水环印",
                        "item_kind": "everyday",
                        "target_parent_id": "dining_table",
                        "moisture": "wet",
                        "is_water_ring": True,
                    }
                ],
            },
            now_iso=T0,
        )
        before_ring_reads = _snapshot_tree(root)
        view_0 = matter_engine.read_matter_space_view(root, actor_side="subject", now_iso=T0)
        ring_0 = next(o for o in view_0["objects"] if o["object_id"] == "tea_ring_01")
        self.assertEqual(ring_0["ring_dry_center_ratio"], 0.0)

        view_60 = matter_engine.read_matter_space_view(root, actor_side="subject", now_iso=_at(60))
        ring_60 = next(o for o in view_60["objects"] if o["object_id"] == "tea_ring_01")
        self.assertAlmostEqual(ring_60["ring_dry_center_ratio"], 0.5, places=3)
        self.assertEqual(ring_60["moisture"], "wet")

        opt_ring_60 = craft_engine.project_room_micro_optics_and_acoustics_zero_write(
            root, now_iso=_at(60)
        )
        self.assertAlmostEqual(
            opt_ring_60["dusk_scanline_and_surfaces"]["active_ring_dry_center_ratio"],
            0.5,
            places=3,
        )
        self.assertEqual(_snapshot_tree(root), before_ring_reads)

        # Durable settle advances ring_dry_center_ratio to 0.75 at +90m and 1.0 (dry) at +120m
        counts_90 = matter_engine.settle_matter_physics(root, now_iso=_at(90))
        self.assertGreaterEqual(counts_90["settled_items"], 1)
        view_90 = matter_engine.read_matter_space_view(root, actor_side="subject", now_iso=_at(90))
        ring_90 = next(o for o in view_90["objects"] if o["object_id"] == "tea_ring_01")
        self.assertAlmostEqual(ring_90["ring_dry_center_ratio"], 0.75, places=3)

        counts_120 = matter_engine.settle_matter_physics(root, now_iso=_at(120))
        self.assertGreaterEqual(counts_120["dried"], 1)
        view_120 = matter_engine.read_matter_space_view(root, actor_side="subject", now_iso=_at(120))
        ring_120 = next(o for o in view_120["objects"] if o["object_id"] == "tea_ring_01")
        self.assertEqual(ring_120["moisture"], "dry")
        self.assertEqual(ring_120["ring_dry_center_ratio"], 1.0)

    def test_02_half_frame_12_exposure_film_roll_diptychs_idempotency_and_guards(self) -> None:
        root = self.tmp / "half_frame_room"
        self.assertIn("snap_half_frame_exposure", craft_view.SUBJECT_ALLOWED_ACTIONS)
        self.assertIn("develop_half_frame_roll", craft_view.SUBJECT_ALLOWED_ACTIONS)

        # Forged identity, path leak, non-veg term, and pronoun rejected cleanly
        for bad_payload in (
            {"action": "snap_half_frame_exposure", "scene_cn": "窗边光影", "actor_side": "partner"},
            {"action": "snap_half_frame_exposure", "scene_cn": "D:\\secret\\frame.py"},
            {"action": "snap_half_frame_exposure", "scene_cn": "烤\u9c7c小摊"},
            {"action": "snap_half_frame_exposure", "scene_cn": "\u5979在窗边"},
            {"action": "snap_half_frame_exposure", "scene_cn": "窗台", "unexpected_field": 1},
        ):
            code, _ = craft_view.handle_v05_home_craft_action(
                root, bad_payload, has_subject_capability=True, now_iso=T0
            )
            self.assertEqual(code, 400, bad_payload)

        # Develop before 12 exposures -> 409 ROLL_NOT_FULL
        c_early, b_early = craft_view.handle_v05_home_craft_action(
            root,
            {"action": "develop_half_frame_roll", "operation_key": "op_dev_early"},
            has_subject_capability=True,
            now_iso=T0,
        )
        self.assertEqual(c_early, 409)
        self.assertEqual(b_early["reason_code"], "ROLL_NOT_FULL")

        scenes = [
            "晨光里的窗台薄荷",
            "书桌边冒热气的粗陶杯",
            "街角旧书铺木招牌",
            "石阶缝里的青苔与落叶",
            "午后面包铺玻璃橱窗",
            "渡口木桩与浅青海水",
            "夕阳扫过百叶窗格",
            "雨停后的竹檐水滴",
            "暖灯下摊开的植物图鉴",
            "窗玻璃上的雨夜琥珀影",
            "玄关木架上的旧陶罐",
            "初雪清晨门廊的空白石阶",
        ]
        for idx, sc in enumerate(scenes, start=1):
            c_s, b_s = craft_view.handle_v05_home_craft_action(
                root,
                {
                    "action": "snap_half_frame_exposure",
                    "scene_cn": sc,
                    "operation_key": f"op_hf_{idx}",
                },
                has_subject_capability=True,
                now_iso=_at(idx * 5),
            )
            self.assertEqual(c_s, 200)
            roll = b_s["half_frame_roll"]
            self.assertEqual(roll["exposures_taken"], idx)
            self.assertEqual(roll["developable"], idx >= 12)
            self.assertFalse(roll["developed"])
            self.assertEqual(len(roll["diptych_pairs"]), idx // 2)

        # Idempotent replay on exposure #12 does not fail or advance count
        c_rep, b_rep = craft_view.handle_v05_home_craft_action(
            root,
            {
                "action": "snap_half_frame_exposure",
                "scene_cn": scenes[-1],
                "operation_key": "op_hf_12",
            },
            has_subject_capability=True,
            now_iso=_at(70),
        )
        self.assertEqual(c_rep, 200)
        self.assertTrue(b_rep["action_receipt"]["idempotent_replay"])
        self.assertEqual(b_rep["half_frame_roll"]["exposures_taken"], 12)

        # 13th shot before developing fails 409 ROLL_FULL
        c_over, b_over = craft_view.handle_v05_home_craft_action(
            root,
            {"action": "snap_half_frame_exposure", "scene_cn": "第十三张", "operation_key": "op_hf_13"},
            has_subject_capability=True,
            now_iso=_at(75),
        )
        self.assertEqual(c_over, 409)
        self.assertEqual(b_over["reason_code"], "ROLL_FULL")

        # Develop full 12-exposure roll -> 6 paired diptychs [left, right]
        c_dev, b_dev = craft_view.handle_v05_home_craft_action(
            root,
            {"action": "develop_half_frame_roll", "operation_key": "op_dev_final"},
            has_subject_capability=True,
            now_iso=_at(80),
        )
        self.assertEqual(c_dev, 200)
        dev_roll = b_dev["half_frame_roll"]
        self.assertTrue(dev_roll["developed"])
        self.assertFalse(dev_roll["developable"])
        self.assertEqual(len(dev_roll["diptych_pairs"]), 6)
        self.assertEqual(dev_roll["diptych_pairs"][0], [scenes[0], scenes[1]])
        self.assertEqual(dev_roll["diptych_pairs"][5], [scenes[10], scenes[11]])

        # Idempotent replay of develop succeeds; second distinct develop -> 409 ROLL_ALREADY_DEVELOPED
        c_dev_rep, b_dev_rep = craft_view.handle_v05_home_craft_action(
            root,
            {"action": "develop_half_frame_roll", "operation_key": "op_dev_final"},
            has_subject_capability=True,
            now_iso=_at(85),
        )
        self.assertEqual(c_dev_rep, 200)
        self.assertTrue(b_dev_rep["action_receipt"]["idempotent_replay"])

        c_dev_dup, b_dev_dup = craft_view.handle_v05_home_craft_action(
            root,
            {"action": "develop_half_frame_roll", "operation_key": "op_dev_second"},
            has_subject_capability=True,
            now_iso=_at(86),
        )
        self.assertEqual(c_dev_dup, 409)
        self.assertEqual(b_dev_dup["reason_code"], "ROLL_ALREADY_DEVELOPED")

        # Loading roll 2 with start_new_roll=True archives roll 1
        c_r2, b_r2 = craft_view.handle_v05_home_craft_action(
            root,
            {
                "action": "snap_half_frame_exposure",
                "scene_cn": "新胶卷第一张海风",
                "start_new_roll": True,
                "operation_key": "op_r2_1",
            },
            has_subject_capability=True,
            now_iso=_at(90),
        )
        self.assertEqual(c_r2, 200)
        self.assertEqual(b_r2["half_frame_roll"]["roll_id"], "roll_02")
        self.assertEqual(b_r2["half_frame_roll"]["exposures_taken"], 1)
        self.assertEqual(len(b_r2["half_frame_roll"]["developed_rolls_history"]), 1)

    def test_03_window_sun_jar_and_indoor_vitality_moments_m05_m07_m08_m14_m18(self) -> None:
        root = self.tmp / "room_moments_case"
        _write_json_lf(root / "world" / "world_state.json", {"weather": "clear", "season": "autumn"})

        # Window sun jar: sunny afternoon warm infusion vs rainy cool steep
        c_jar, b_jar = craft_view.handle_v05_home_craft_action(
            root,
            {
                "action": "update_room_moment_state",
                "sun_jar_active": True,
                "sun_jar_contents_cn": "洋甘菊薄荷叶茶",
                "operation_key": "op_sun_jar_1",
            },
            has_subject_capability=False,
            now_iso="2026-10-18T14:30:00+08:00",
        )
        self.assertEqual(c_jar, 200)
        jar_sun = b_jar["room_moments"]["window_sun_jar"]
        self.assertTrue(jar_sun["active"])
        self.assertEqual(jar_sun["steep_mode"], "sunny_afternoon_warm_infusion")
        self.assertEqual(jar_sun["water_warmth"], "sun_warmed")

        _write_json_lf(root / "world" / "world_state.json", {"weather": "rain", "season": "autumn"})
        _, b_jar_rain = craft_view.read_v05_home_craft_view(root, now_iso="2026-10-18T14:35:00+08:00")
        self.assertEqual(b_jar_rain["room_moments"]["window_sun_jar"]["steep_mode"], "rainy_cool_steep")
        self.assertEqual(b_jar_rain["room_moments"]["window_sun_jar"]["water_warmth"], "cool")

        # M05: Kettle 5-minute boil whistle/chime & automatic shutoff
        c_k, b_k = craft_view.handle_v05_home_craft_action(
            root,
            {
                "action": "update_room_moment_state",
                "kettle_start_boil": True,
                "operation_key": "op_m05_start",
            },
            has_subject_capability=True,
            now_iso="2026-10-18T15:00:00+08:00",
        )
        self.assertEqual(c_k, 200)
        self.assertEqual(b_k["room_moments"]["kettle"]["state"], "heating")
        self.assertTrue(b_k["room_moments"]["kettle"]["burner_on"])
        self.assertFalse(b_k["room_moments"]["kettle"]["whistle_chimed"])

        _, b_k3 = craft_view.read_v05_home_craft_view(root, now_iso="2026-10-18T15:03:00+08:00")
        self.assertEqual(b_k3["room_moments"]["kettle"]["state"], "heating")
        self.assertTrue(b_k3["room_moments"]["kettle"]["burner_on"])

        _, b_k5 = craft_view.read_v05_home_craft_view(root, now_iso="2026-10-18T15:05:00+08:00")
        kettle_done = b_k5["room_moments"]["kettle"]
        self.assertEqual(kettle_done["state"], "boiled_auto_off")
        self.assertTrue(kettle_done["whistle_chimed"])
        self.assertFalse(kettle_done["burner_on"])

        # M07: Open-book geometry + flip_count >= 5 sets spine_flattened: True
        craft_view.handle_v05_home_craft_action(
            root,
            {
                "action": "update_room_moment_state",
                "book_title_cn": "海岸野草手记",
                "book_current_page": 60,
                "book_total_pages": 240,
                "book_flip_count": 4,
                "operation_key": "op_m07_init",
            },
            has_subject_capability=True,
            now_iso="2026-10-18T15:10:00+08:00",
        )
        _, b_m07_4 = craft_view.read_v05_home_craft_view(root, now_iso="2026-10-18T15:11:00+08:00")
        self.assertAlmostEqual(b_m07_4["micro_optics_and_acoustics"]["left_pages_ratio"], 0.25, places=4)
        self.assertAlmostEqual(b_m07_4["micro_optics_and_acoustics"]["right_pages_ratio"], 0.75, places=4)
        self.assertFalse(b_m07_4["micro_optics_and_acoustics"]["spine_flattened"])

        _, b_m07_5 = craft_view.handle_v05_home_craft_action(
            root,
            {
                "action": "update_room_moment_state",
                "book_current_page": 72,
                "book_flip_delta": 1,
                "operation_key": "op_m07_flip5",
            },
            has_subject_capability=True,
            now_iso="2026-10-18T15:12:00+08:00",
        )
        self.assertEqual(b_m07_5["room_moments"]["open_book"]["flip_count"], 5)
        self.assertTrue(b_m07_5["room_moments"]["spine_flattened"])
        self.assertTrue(b_m07_5["micro_optics_and_acoustics"]["spine_flattened"])
        self.assertAlmostEqual(b_m07_5["micro_optics_and_acoustics"]["left_pages_ratio"], 0.3, places=4)
        self.assertAlmostEqual(b_m07_5["micro_optics_and_acoustics"]["right_pages_ratio"], 0.7, places=4)

        # M08: 2 consecutive cool autumn days (<= 16.0 C) drape folded fleece throw on sofa arm
        _, b_cool1 = craft_view.handle_v05_home_craft_action(
            root,
            {
                "action": "update_room_moment_state",
                "outdoor_temp_c": 15.0,
                "operation_key": "op_m08_day1",
            },
            has_subject_capability=False,
            now_iso="2026-10-18T18:00:00+08:00",
        )
        self.assertEqual(b_cool1["room_moments"]["autumn_throw"]["consecutive_cool_days"], 1)
        self.assertFalse(b_cool1["room_moments"]["sofa_fleece_draped"])

        _, b_cool2 = craft_view.handle_v05_home_craft_action(
            root,
            {
                "action": "update_room_moment_state",
                "outdoor_temp_c": 13.5,
                "operation_key": "op_m08_day2",
            },
            has_subject_capability=False,
            now_iso="2026-10-19T08:00:00+08:00",
        )
        self.assertEqual(b_cool2["room_moments"]["autumn_throw"]["consecutive_cool_days"], 2)
        self.assertTrue(b_cool2["room_moments"]["sofa_fleece_draped"])

        # M14: 20-minute post-rain eaves bamboo/slate residual water-drop cadence
        _write_json_lf(root / "world" / "world_state.json", {"weather": "cloudy", "season": "autumn"})
        craft_view.handle_v05_home_craft_action(
            root,
            {
                "action": "update_room_moment_state",
                "rain_stopped_at": "2026-10-19T10:00:00+08:00",
                "eaves_material": "bamboo_slate",
                "operation_key": "op_m14_stop",
            },
            has_subject_capability=True,
            now_iso="2026-10-19T10:00:00+08:00",
        )
        _, b_drip_8 = craft_view.read_v05_home_craft_view(root, now_iso="2026-10-19T10:08:00+08:00")
        ed8 = b_drip_8["room_moments"]["eaves_drip"]
        self.assertTrue(ed8["post_rain_eaves_drip_active"])
        self.assertAlmostEqual(ed8["remaining_minutes"], 12.0, places=2)
        self.assertGreater(ed8["drip_interval_seconds"], 0.0)

        _, b_drip_22 = craft_view.read_v05_home_craft_view(root, now_iso="2026-10-19T10:22:00+08:00")
        ed22 = b_drip_22["room_moments"]["eaves_drip"]
        self.assertFalse(ed22["post_rain_eaves_drip_active"])
        self.assertEqual(ed22["remaining_minutes"], 0.0)

        # M18: First-snow morning untouched porch snow -> stamped after first outdoor step
        _write_json_lf(root / "world" / "world_state.json", {"weather": "snow", "season": "winter"})
        _, b_snow_am = craft_view.read_v05_home_craft_view(root, now_iso="2026-12-10T07:30:00+08:00")
        self.assertTrue(b_snow_am["room_moments"]["porch_snow_untouched"])
        self.assertFalse(b_snow_am["room_moments"]["first_footprints_stamped"])

        _, b_snow_step = craft_view.handle_v05_home_craft_action(
            root,
            {
                "action": "update_room_moment_state",
                "outdoor_step_taken": True,
                "operation_key": "op_m18_step",
            },
            has_subject_capability=True,
            now_iso="2026-12-10T07:45:00+08:00",
        )
        self.assertFalse(b_snow_step["room_moments"]["porch_snow_untouched"])
        self.assertTrue(b_snow_step["room_moments"]["first_footprints_stamped"])

    def test_04_ch114_fridge_duplicate_carton_collision_and_plate_lid_soup_warmth(self) -> None:
        root = self.tmp / "kitchen_physics"

        # 1) Put first unopened soy milk carton into home_fridge -> no collision yet
        r1 = matter_engine.compose_open_act(
            root,
            {
                "intent_cn": "把刚买的原味豆乳放进冰箱",
                "steps": [
                    {
                        "op": "INTRODUCE_ITEM",
                        "object_id": "soy_milk_01",
                        "label_cn": "原味豆乳",
                        "item_kind": "drink",
                        "target_parent_id": "home_fridge",
                        "open_state": "closed",
                        "portions": 4,
                    }
                ],
            },
            now_iso=T0,
        )
        self.assertNotIn("fridge_duplicate_collision", r1)

        # Different flavor (oat milk) does NOT collide with soy milk
        r_oat = matter_engine.partner_bring_item(
            root,
            {
                "object_id": "oat_milk_01",
                "label_cn": "燕麦奶",
                "item_kind": "drink",
                "target_parent_id": "home_fridge",
                "open_state": "closed",
                "portions": 4,
            },
            now_iso=_at(5),
        )
        self.assertNotIn("fridge_duplicate_collision", r_oat)

        # Second unopened soy milk carton into home_fridge -> keeps BOTH honest bottles + humorous cue!
        r2 = matter_engine.compose_open_act(
            root,
            {
                "intent_cn": "又买了一盒未拆封豆乳放进冰箱",
                "steps": [
                    {
                        "op": "INTRODUCE_ITEM",
                        "object_id": "soy_milk_02",
                        "label_cn": "浓醇豆乳",
                        "item_kind": "drink",
                        "target_parent_id": "home_fridge",
                        "open_state": "closed",
                        "portions": 4,
                    }
                ],
            },
            now_iso=_at(10),
        )
        coll = r2.get("fridge_duplicate_collision")
        self.assertIsNotNone(coll)
        assert coll is not None
        self.assertTrue(coll["detected"])
        self.assertEqual(coll["flavor"], "soy_milk")
        self.assertEqual(coll["unopened_count"], 2)
        self.assertTrue(coll["both_kept"])
        self.assertIn("冰箱门后原来还有一盒没拆的", coll["cue_cn"])

        view_fridge = matter_engine.read_matter_space_view(root, actor_side="subject", now_iso=_at(12))
        fridge_ids = {
            o["object_id"] for o in view_fridge["objects"] if o["parent_id"] == "home_fridge"
        }
        self.assertIn("soy_milk_01", fridge_ids)
        self.assertIn("soy_milk_02", fridge_ids)
        self.assertIn("oat_milk_01", fridge_ids)
        self.assertEqual(view_fridge["fridge_duplicate_collision"]["flavor"], "soy_milk")

        # An already opened oat milk carton does NOT trigger unopened duplicate collision
        r_oat_open = matter_engine.partner_bring_item(
            root,
            {
                "object_id": "oat_milk_opened",
                "label_cn": "已开封燕麦奶",
                "item_kind": "drink",
                "target_parent_id": "home_fridge",
                "open_state": "open",
                "portions": 4,
            },
            now_iso=_at(15),
        )
        self.assertNotIn("fridge_duplicate_collision", r_oat_open)

        # 2) Inverted plate-lid soup warmth retention (50% slower cooling rate: 30m -> 60m)
        matter_engine.compose_open_act(
            root,
            {
                "intent_cn": "端出两碗热蔬菜浓汤，一碗盖上倒扣瓷盘",
                "steps": [
                    {
                        "op": "INTRODUCE_ITEM",
                        "object_id": "soup_uncovered",
                        "label_cn": "番茄蔬菜浓汤",
                        "item_kind": "prepared_food",
                        "target_parent_id": "dining_table",
                        "thermal": "hot",
                        "portions": 2,
                    },
                    {
                        "op": "INTRODUCE_ITEM",
                        "object_id": "soup_covered",
                        "label_cn": "南瓜蔬菜浓汤",
                        "item_kind": "prepared_food",
                        "target_parent_id": "kitchen_counter",
                        "thermal": "hot",
                        "portions": 2,
                    },
                ],
            },
            now_iso=T0,
        )
        cov_rec = matter_engine.cover_with_plate_lid(
            root,
            object_id="soup_covered",
            covered=True,
            operation_key="op_plate_lid_1",
            now_iso=T0,
        )
        self.assertTrue(cov_rec["ok"])
        self.assertTrue(cov_rec["plate_lid_covered"])
        self.assertEqual(cov_rec["cooling_rate_multiplier"], 0.5)
        self.assertEqual(cov_rec["effective_cool_minutes"], 60.0)

        # At +45m (> 30m uncovered, < 60m covered): uncovered cools to room, covered stays hot!
        before_45 = _snapshot_tree(root)
        view_45 = matter_engine.read_matter_space_view(root, actor_side="subject", now_iso=_at(45))
        self.assertEqual(_snapshot_tree(root), before_45)
        by_id_45 = {o["object_id"]: o for o in view_45["objects"]}
        self.assertEqual(by_id_45["soup_uncovered"]["thermal"], "room")
        self.assertEqual(by_id_45["soup_covered"]["thermal"], "hot")
        self.assertTrue(by_id_45["soup_covered"]["plate_lid_covered"])
        self.assertEqual(by_id_45["soup_covered"]["cooling_rate_multiplier"], 0.5)

        # Durable settle_matter_physics at +45m keeps covered soup hot while cooling uncovered soup
        matter_engine.settle_matter_physics(root, now_iso=_at(45))
        view_45_dur = matter_engine.read_matter_space_view(root, actor_side="subject", now_iso=_at(45))
        by_id_45_dur = {o["object_id"]: o for o in view_45_dur["objects"]}
        self.assertEqual(by_id_45_dur["soup_uncovered"]["thermal"], "room")
        self.assertEqual(by_id_45_dur["soup_covered"]["thermal"], "hot")

        # At +60m: covered soup honestly cools to room
        matter_engine.settle_matter_physics(root, now_iso=_at(60))
        view_60_dur = matter_engine.read_matter_space_view(root, actor_side="subject", now_iso=_at(60))
        by_id_60_dur = {o["object_id"]: o for o in view_60_dur["objects"]}
        self.assertEqual(by_id_60_dur["soup_covered"]["thermal"], "room")

        # Also works via compose_open_act COVER_WITH_PLATE_LID on host bowl wrapping hot soup inside
        matter_engine.compose_open_act(
            root,
            {
                "intent_cn": "把菌菇豆腐汤盛进瓷碗并倒扣盘子盖住",
                "steps": [
                    {
                        "op": "INTRODUCE_ITEM",
                        "object_id": "mushroom_soup_in_bowl",
                        "label_cn": "菌菇豆腐热汤",
                        "item_kind": "prepared_food",
                        "target_parent_id": "soup_bowl_01",
                        "thermal": "hot",
                        "portions": 2,
                    },
                    {
                        "op": "COVER_WITH_PLATE_LID",
                        "object_id": "soup_bowl_01",
                        "plate_lid_covered": True,
                    },
                ],
            },
            now_iso=_at(65),
        )
        view_bowl_110 = matter_engine.read_matter_space_view(root, actor_side="subject", now_iso=_at(110))
        by_id_110 = {o["object_id"]: o for o in view_bowl_110["objects"]}
        self.assertEqual(by_id_110["mushroom_soup_in_bowl"]["thermal"], "hot")
        self.assertTrue(by_id_110["mushroom_soup_in_bowl"]["plate_lid_covered"])

    def test_05_forget_barrier_fail_closed_symlink_guards_and_file_hygiene(self) -> None:
        root = self.tmp / "barrier_room"
        craft_view.handle_v05_home_craft_action(
            root,
            {
                "action": "snap_half_frame_exposure",
                "scene_cn": "私密旧照片场景",
                "operation_key": "op_fb_hf",
            },
            has_subject_capability=True,
            now_iso=T0,
        )
        craft_view.handle_v05_home_craft_action(
            root,
            {
                "action": "update_room_moment_state",
                "sun_jar_active": True,
                "sun_jar_contents_cn": "私密草药茶方",
                "book_title_cn": "私密手记",
                "book_current_page": 30,
                "book_total_pages": 120,
                "operation_key": "op_fb_rm",
            },
            has_subject_capability=True,
            now_iso=T0,
        )
        matter_engine.compose_open_act(
            root,
            {
                "intent_cn": "准备热蔬菜汤",
                "steps": [
                    {
                        "op": "INTRODUCE_ITEM",
                        "object_id": "soup_fb",
                        "label_cn": "热蔬菜清汤",
                        "item_kind": "prepared_food",
                        "target_parent_id": "dining_table",
                        "thermal": "hot",
                    }
                ],
            },
            now_iso=T0,
        )

        # 1) Corrupt Unified Forget Barrier MUST fail closed with ZERO leaks & ZERO writes
        gov_path = root / "governance" / "v02_representation_lease_forget_state.json"
        gov_path.parent.mkdir(parents=True, exist_ok=True)
        gov_path.write_text("{corrupt-forget-barrier", encoding="utf-8")
        before_fc = _snapshot_tree(root)

        opt_fc = craft_engine.project_room_micro_optics_and_acoustics_zero_write(root, now_iso=T0)
        self.assertTrue(opt_fc["barrier_blocked"])
        self.assertTrue(opt_fc["fail_closed"])
        self.assertEqual(opt_fc["open_book_geometry"]["title_cn"], "")

        c_v_fc, b_v_fc = craft_view.read_v05_home_craft_view(root, now_iso=T0)
        self.assertEqual(c_v_fc, 200)
        self.assertTrue(b_v_fc["barrier_fail_closed"])
        self.assertEqual(b_v_fc["half_frame_roll"]["exposures_taken"], 0)
        self.assertEqual(b_v_fc["half_frame_roll"]["frames"], [])
        self.assertTrue(b_v_fc["room_moments"]["fail_closed"])
        self.assertEqual(b_v_fc["room_moments"]["window_sun_jar"]["contents_cn"], "")

        # Writes refuse fail-closed with zero disk mutation
        c_w1, _ = craft_view.handle_v05_home_craft_action(
            root,
            {"action": "snap_half_frame_exposure", "scene_cn": "被拦下的快门"},
            has_subject_capability=True,
            now_iso=T0,
        )
        self.assertEqual(c_w1, 423)
        c_w2, _ = craft_view.handle_v05_home_craft_action(
            root,
            {"action": "update_room_moment_state", "kettle_start_boil": True},
            has_subject_capability=True,
            now_iso=T0,
        )
        self.assertEqual(c_w2, 423)
        with self.assertRaises(matter_engine.V08MatterError) as m_err:
            matter_engine.cover_with_plate_lid(root, object_id="soup_fb", covered=True, now_iso=T0)
        self.assertEqual(m_err.exception.reason_code, "FORGET_BARRIER_CLOSED")
        self.assertEqual(_snapshot_tree(root), before_fc)

        # 2) Active Forget Barrier hold filters blocked scene & title without fail-closing everything
        _write_json_lf(
            gov_path,
            {
                "schema": rlf_mod.SCHEMA_VERSION,
                "revision": 1,
                "holds": {
                    "hold_w52": {
                        "status": rlf_mod.CASE_HOLD_PENDING,
                        "read_blocked": True,
                        "scoped_source_ids": ["私密旧照片场景", "私密手记", "私密草药茶方"],
                    }
                },
                "sources": {},
                "derivations": {},
                "forget_cases": {},
            },
        )
        _, b_filt = craft_view.read_v05_home_craft_view(root, now_iso=T0)
        self.assertFalse(b_filt["barrier_fail_closed"])
        self.assertEqual(b_filt["half_frame_roll"]["frames"], [])
        self.assertNotIn("私密手记", b_filt["micro_optics_and_acoustics"]["open_book_geometry"]["title_cn"])
        self.assertNotIn("私密草药茶方", b_filt["room_moments"]["window_sun_jar"]["contents_cn"])

        # 3) Symlink guards on POSIX / WSL
        if os.name == "posix" and hasattr(os, "symlink"):
            sym_root = self.tmp / "sym_w52_root"
            os.symlink(root, sym_root)
            opt_sym = craft_engine.project_room_micro_optics_and_acoustics_zero_write(sym_root, now_iso=T0)
            self.assertTrue(opt_sym["barrier_blocked"])
            self.assertEqual(opt_sym["reason_code"], "UNSAFE_SYMLINK")
            with self.assertRaises(matter_engine.V08MatterError):
                matter_engine.cover_with_plate_lid(sym_root, object_id="soup_fb", covered=True, now_iso=T0)

        # 4) Full-file hygiene across all 4 Wave 52 owned files
        owned_files = (
            REPO_ROOT / "components" / "world" / "scripts" / "v05_home_craft_engine.py",
            REPO_ROOT / "components" / "phone" / "v05_home_craft_view.py",
            REPO_ROOT / "components" / "world" / "scripts" / "v08_universal_matter.py",
            Path(__file__).resolve(),
        )
        for path in owned_files:
            raw = path.read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), f"BOM found in {path}")
            self.assertNotIn(b"\r", raw, f"CR byte found in {path}")
            text = raw.decode("utf-8")
            emojis = [ch for ch in text if unicodedata.category(ch) == "So"]
            self.assertEqual(emojis, [], f"unicode.So emoji found in {path}: {emojis[:5]}")
            for mw in FORBIDDEN_MEAT_SEAFOOD_WORDS:
                self.assertNotIn(mw, text, f"Forbidden non-veg token {mw!r} found in {path}")
            if path.name != "v08_universal_matter.py":
                for pr in FORBIDDEN_PRONOUN_WORDS:
                    self.assertNotIn(pr, text, f"Forbidden pronoun/name {pr!r} found in {path}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
