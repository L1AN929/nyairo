#!/usr/bin/env python3
"""Wave 45 Track B acceptance tests: Ch.112 §二–五 Parallel Pulses, 24-Char Base32+CRC8
Shortwave Callsign, True Synodic Lunar Phase, 5-Theme 3s Distant Pulse, <=24 Two-Color
Pitfall Map Notes, and Weekly 3-Stop Evidence Chain.

Verifies (100% offline, llm_calls == 0, zero-write GET):
1. Ch.112 §二 24-Char Base32+CRC8 Shortwave Weather Callsign (`NY5-XXXX-XXXX-XXXX-XXXXX`):
   - `mint_shortwave_callsign` packs strictly fixed binary bitfields (`theme_idx`, `season_idx`,
     `solar_term_idx`, `weather_idx`, `wind_band`, `lunar_eighths`, `hour_bucket`, `town_hash16`
     + `crc8`) into exact 24 RFC 4648 Base32 chars with `0` free-text bits;
   - `tune_shortwave_callsign` rejects ANY single-char mutation, bad prefix/length, lowercase,
     invalid Base32 char, or prompt-injection attempt with `400 INVALID_CALLSIGN_CRC`;
   - Persists `shortwave_station` (`expires_at = tuned_at + 48h`), and `read_home_craft_snapshot`
     projects deterministic zero-write decay over 48h (`1.0 -> 0.5 -> 0.0`,
     `decayed_to_white_noise=True` at `>= 48h`).
2. Ch.112 §三 True Synodic Lunar Phase (`29.53059`d, `REF_NEW_MOON_UTC = 947182440.0`):
   - Returns `age_days`, `phase_ratio` (`0..1`), `phase_label_cn`, `is_full_moon = abs(phase_ratio - 0.5) <= 0.06`;
   - `floor_moonbeam_visible = bool(is_full_moon and weather == "clear" and is_night and not lamp_on)`
     (cloudy/rainy nights, daytime, or `lamp_on=True` honestly mask moonbeam);
   - `low_tide_white_conch_available = bool(is_full_moon and theme in ("coastal_town","coastal","seaside","harbor") and natural_tide == "low")`
     providing `"白海螺"` shore hint without collect-a-thon mechanics.
3. Ch.112 §四 5-Theme Daily 3-Second Distant Pulse (`compute_theme_distant_pulse_zero_write`):
   - Matches ±1m local HH:MM window (`duration_seconds == 3`, `once_per_day == True`) across all 5 themes:
     * `"railway_town"` -> `21:15` (`night_train_passing`, `teacup_concentric_ripple=True`)
     * `"coastal_town"` -> `22:00` (`outer_sea_foghorn_x2`)
     * `"mountain_town"` -> `18:00` (`valley_evening_bell_x3`)
     * `"urban"` / `"urban_apartment"` -> `23:10` (`last_subway_micro_tremor_1s`)
     * `"rural_farming"` / `"residential_town"` -> `19:30` (`distant_frog_and_windchime`)
   - Respects `muted` and `narrow_peep`: `audible=False`, `silent_suppressed=True` while preserving
     subtle visual `teacup_concentric_ripple=True` on `railway_town`.
4. Ch.112 §五 `<= 24` Two-Color Pencil Pitfall Map Notes & Weekly 3-Stop Evidence Chain:
   - `record_pitfall_map_note`: partner -> `"warm_blue_pen"`, subject -> `"light_gray_pencil"`
     requiring verified encounter `evidence_ref` (else `409 MISSING_ENCOUNTER_EVIDENCE`), capped at `24`;
   - `compute_weekly_evidence_chain_zero_write`: 100% zero-write, symlink-safe, Forget-Barrier
     `fail_closed`, reading `world/v04_neighborhood_state.json` (when present) across 3 stops
     (`florist` wrapping scraps -> `cafe` chamomile jar -> `bookstore` returned `《野花图鉴》`),
     `popup_alerts=False`, `quest_list=False`.
5. View wiring, Forget Barrier, Symlink guard, Live HTTP roundtrip & Hygiene:
   - `v05_home_craft_view` exposes `shortwave_station`, `lunar_pulse`, `distant_pulse`,
     `pitfall_map_notes`, `weekly_evidence_chain` and allowlists `mint_shortwave_callsign`,
     `tune_shortwave_callsign`, `record_pitfall_map_note`;
   - Pure UTF-8 no BOM, pure LF, zero `unicode.So` emojis, zero meat/seafood words, neutral TA.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import tempfile
import threading
import unicodedata
import unittest
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
for _p in (
    REPO_ROOT,
    REPO_ROOT / "chiyo_bundle",
    REPO_ROOT / "scripts",
    REPO_ROOT / "components" / "world" / "scripts",
    REPO_ROOT / "components" / "life" / "scripts",
    REPO_ROOT / "components" / "phone",
):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from chiyo_bundle import phone_tool  # noqa: E402
from components.life.scripts import v02_representation_lease_forget as forget_mod  # noqa: E402
from components.phone import server as phone_server  # noqa: E402
from components.phone import service as phone_service  # noqa: E402
from components.phone import v05_home_craft_view as craft_view  # noqa: E402
from components.world.scripts import v05_home_craft_engine as craft_engine  # noqa: E402
from components.world.scripts import v05_unified_world_fabric as fabric  # noqa: E402
from scripts import v02_wall_clock_soak as soak_runner  # noqa: E402


FORBIDDEN_MEAT_SEAFOOD_WORDS: tuple[str, ...] = (
    "\u732a\u8089",
    "\u725b\u8089",
    "\u9e21\u8089",
    "\u9c7c",
    "\u867e",
    "\u8783",
    "\u57f9\u6839",
    "\u706b\u817f",
    "\u6392\u9aa8",
    "\u70e4\u9e2d",
    "\u7f8a\u8089",
    "\u70b8\u9e21",
    "\u725b\u8169",
    "\u6d77\u9c9c",
)

CALLSIGN_24_PATTERN = re.compile(r"^NY5-[A-Z2-7]{4}-[A-Z2-7]{4}-[A-Z2-7]{4}-[A-Z2-7]{5}$")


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


class TestWave45ParallelPulsesCallsignAndMapNotes(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="nyairo-w45-craft-")
        self.tmp = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_01_shortwave_callsign_24char_crc8_zero_freetext_and_48h_decay(self) -> None:
        sender_root = self.tmp / "sender_coastal"
        receiver_root = self.tmp / "receiver_urban"
        _write_json_lf(
            sender_root / "world" / "world_state.json",
            {
                "theme": "coastal_town",
                "town_name_cn": "海雾灯塔镇",
                "weather": "drizzle",
                "season": "winter",
            },
        )

        # Mint via view action: exact 24 chars, NY5-XXXX-XXXX-XXXX-XXXXX, 0 free-text bits.
        c_mint, b_mint = craft_view.handle_v05_home_craft_action(
            sender_root,
            {
                "action": "mint_shortwave_callsign",
                "operation_key": "op_mint_sw_1",
            },
            has_subject_capability=False,
            now_iso="2026-11-24T21:30:00+08:00",
        )
        self.assertEqual(c_mint, 200)
        mint_rec = b_mint["action_receipt"]
        callsign = mint_rec["callsign"]
        self.assertEqual(len(callsign), 24)
        self.assertRegex(callsign, CALLSIGN_24_PATTERN)
        self.assertEqual(mint_rec["free_text_bits"], 0)
        for bf_key in (
            "theme_idx",
            "season_idx",
            "solar_term_idx",
            "weather_idx",
            "wind_band",
            "lunar_eighths",
            "hour_bucket",
            "town_hash16",
            "crc8",
        ):
            self.assertIn(bf_key, mint_rec["bitfields"])
            self.assertIsInstance(mint_rec["bitfields"][bf_key], int)

        # Idempotent replay on mint_shortwave_callsign
        c_mint_rep, b_mint_rep = craft_view.handle_v05_home_craft_action(
            sender_root,
            {"action": "mint_shortwave_callsign", "operation_key": "op_mint_sw_1"},
            has_subject_capability=False,
            now_iso="2026-11-24T21:31:00+08:00",
        )
        self.assertEqual(c_mint_rep, 200)
        self.assertTrue(b_mint_rep["action_receipt"]["idempotent_replay"])
        self.assertEqual(b_mint_rep["action_receipt"]["callsign"], callsign)

        # Every single Base32 symbol position tamper MUST fail with 400 INVALID_CALLSIGN_CRC!
        alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"
        for idx, ch in enumerate(callsign):
            if idx < 4 or ch == "-":
                continue
            alt_ch = alphabet[(alphabet.index(ch) + 1) % len(alphabet)]
            tampered = callsign[:idx] + alt_ch + callsign[idx + 1 :]
            self.assertEqual(len(tampered), 24)
            c_bad, b_bad = craft_view.handle_v05_home_craft_action(
                receiver_root,
                {"action": "tune_shortwave_callsign", "callsign": tampered},
                has_subject_capability=False,
            )
            self.assertEqual(c_bad, 400, f"Expected 400 at pos {idx}: {tampered}")
            self.assertEqual(b_bad["reason_code"], "INVALID_CALLSIGN_CRC")

        # Malformed, lowercase, invalid Base32 digits (0,1,8,9), or prompt smuggling -> 400 INVALID_CALLSIGN_CRC
        for bogus in (
            "",
            "NY4-AAAA-BBBB-CCCC-DDDDD",
            callsign.lower(),
            "NY5-0000-1111-8888-99999",
            "NY5-DROP-TABL-USER-S!!!!",
            "<script>alert(1)</script>",
            callsign[:-1],
            callsign + "A",
        ):
            c_bog, b_bog = craft_view.handle_v05_home_craft_action(
                receiver_root,
                {"action": "tune_shortwave_callsign", "callsign": bogus},
                has_subject_capability=True,
            )
            self.assertEqual(c_bog, 400, f"Expected 400 for {bogus!r}")
            self.assertEqual(b_bog["reason_code"], "INVALID_CALLSIGN_CRC")

        # Valid tune persists shortwave_station with 48h expiry and initial signal_strength == 1.0
        tune_iso = "2026-11-25T00:00:00+08:00"
        c_tune, b_tune = craft_view.handle_v05_home_craft_action(
            receiver_root,
            {
                "action": "tune_shortwave_callsign",
                "callsign": callsign,
                "operation_key": "op_tune_sw_1",
            },
            has_subject_capability=True,
            now_iso=tune_iso,
        )
        self.assertEqual(c_tune, 200)
        sw0 = b_tune["shortwave_station"]
        self.assertEqual(sw0["tuned_callsign"], callsign)
        self.assertEqual(sw0["tuned_at"], "2026-11-25T00:00:00+08:00")
        self.assertEqual(sw0["expires_at"], "2026-11-27T00:00:00+08:00")
        self.assertEqual(sw0["signal_strength"], 1.0)
        self.assertFalse(sw0["decayed_to_white_noise"])
        self.assertIn("海滨灯塔镇", sw0["decoded_summary_cn"])
        self.assertIn("细雨润檐", sw0["decoded_summary_cn"])
        # Sender's custom free-text town_name_cn ("海雾灯塔镇") is NOT transmitted verbatim (only 16-bit hash + fixed vocab)!
        self.assertNotIn("海雾灯塔镇", sw0["decoded_summary_cn"])

        # Deterministic zero-write decay over 48h (12h -> 0.75, 24h -> 0.5, 48h -> 0.0 + white noise, 72h -> 0.0)
        before_reads = _snapshot_tree(receiver_root)

        snap_12h = craft_engine.read_home_craft_snapshot(
            receiver_root, now_iso="2026-11-25T12:00:00+08:00"
        )
        self.assertAlmostEqual(snap_12h["shortwave_station"]["signal_strength"], 0.75, places=3)
        self.assertFalse(snap_12h["shortwave_station"]["decayed_to_white_noise"])

        snap_24h = craft_engine.read_home_craft_snapshot(
            receiver_root, now_iso="2026-11-26T00:00:00+08:00"
        )
        self.assertAlmostEqual(snap_24h["shortwave_station"]["signal_strength"], 0.5, places=3)
        self.assertFalse(snap_24h["shortwave_station"]["decayed_to_white_noise"])

        c_48h, body_48h = craft_view.read_v05_home_craft_view(
            receiver_root, now_iso="2026-11-27T00:00:00+08:00"
        )
        self.assertEqual(c_48h, 200)
        self.assertEqual(body_48h["shortwave_station"]["signal_strength"], 0.0)
        self.assertTrue(body_48h["shortwave_station"]["decayed_to_white_noise"])
        self.assertFalse(body_48h["shortwave_station"]["active"])

        snap_72h = craft_engine.read_home_craft_snapshot(
            receiver_root, now_iso="2026-11-28T00:00:00+08:00"
        )
        self.assertEqual(snap_72h["shortwave_station"]["signal_strength"], 0.0)
        self.assertTrue(snap_72h["shortwave_station"]["decayed_to_white_noise"])
        self.assertEqual(_snapshot_tree(receiver_root), before_reads)

    def test_02_synodic_lunar_phase_moonbeam_masking_and_coastal_white_conch(self) -> None:
        self.assertEqual(craft_engine.SYNODIC_PERIOD_DAYS, 29.53059)
        self.assertEqual(craft_engine.REF_NEW_MOON_UTC, 947182440.0)

        # 1. Exact reference new moon -> age_days == 0, phase_ratio == 0, 新月, not full moon
        new_moon_dt = datetime.fromtimestamp(craft_engine.REF_NEW_MOON_UTC, tz=timezone.utc)
        res_new = craft_engine.compute_true_lunar_phase_zero_write(
            new_moon_dt, weather="clear", lamp_on=False, theme="coastal_town", natural_tide="low"
        )
        self.assertAlmostEqual(res_new["age_days"], 0.0, places=4)
        self.assertAlmostEqual(res_new["phase_ratio"], 0.0, places=5)
        self.assertEqual(res_new["phase_label_cn"], "新月")
        self.assertFalse(res_new["is_full_moon"])
        self.assertFalse(res_new["floor_moonbeam_visible"])
        self.assertFalse(res_new["low_tide_white_conch_available"])

        # 2. Exact full moon (100 synodic cycles + 0.5 cycle), night hour (22:00 UTC+8), clear, lamp off, coastal low tide
        full_ts = craft_engine.REF_NEW_MOON_UTC + (100.5 * craft_engine.SYNODIC_PERIOD_DAYS * 86400.0)
        base_full_dt = datetime.fromtimestamp(full_ts, tz=craft_engine.DEFAULT_TZ)
        full_night_dt = base_full_dt.replace(hour=22, minute=0, second=0)
        # Ensure still well inside abs(phase_ratio - 0.5) <= 0.06 (max shift < 12h == 0.017 ratio)
        res_full = craft_engine.compute_true_lunar_phase_zero_write(
            full_night_dt,
            weather="clear",
            lamp_on=False,
            theme="coastal_town",
            natural_tide="low",
        )
        self.assertTrue(res_full["is_full_moon"])
        self.assertLessEqual(abs(res_full["phase_ratio"] - 0.5), 0.06)
        self.assertEqual(res_full["phase_label_cn"], "满月")
        self.assertTrue(res_full["floor_moonbeam_visible"])
        self.assertTrue(res_full["low_tide_white_conch_available"])
        self.assertEqual(res_full["white_conch_item_cn"], "白海螺")
        self.assertIn("白海螺", res_full["shore_hint_cn"])
        self.assertFalse(res_full["collectathon_mode"])

        # 3. Honest weather, lamp, and daytime masking on full-moon night
        for bad_weather in ("rain", "cloudy", "fog", "snow", "heavy_rain"):
            res_masked = craft_engine.compute_true_lunar_phase_zero_write(
                full_night_dt,
                weather=bad_weather,
                lamp_on=False,
                theme="coastal_town",
                natural_tide="low",
            )
            self.assertTrue(res_masked["is_full_moon"])
            self.assertFalse(res_masked["floor_moonbeam_visible"], f"Moonbeam leaked in {bad_weather}")

        res_lamp = craft_engine.compute_true_lunar_phase_zero_write(
            full_night_dt, weather="clear", lamp_on=True, theme="coastal_town", natural_tide="low"
        )
        self.assertFalse(res_lamp["floor_moonbeam_visible"])

        res_day = craft_engine.compute_true_lunar_phase_zero_write(
            full_night_dt.replace(hour=14),
            weather="clear",
            lamp_on=False,
            theme="coastal_town",
            natural_tide="low",
        )
        self.assertFalse(res_day["floor_moonbeam_visible"])

        # 4. White conch requires coastal theme AND low tide AND full moon
        for c_theme in ("coastal_town", "coastal", "seaside", "harbor"):
            r_ok = craft_engine.compute_true_lunar_phase_zero_write(
                full_night_dt, theme=c_theme, natural_tide="low"
            )
            self.assertTrue(r_ok["low_tide_white_conch_available"], c_theme)

        r_high_tide = craft_engine.compute_true_lunar_phase_zero_write(
            full_night_dt, theme="coastal_town", natural_tide="high"
        )
        self.assertFalse(r_high_tide["low_tide_white_conch_available"])

        r_mountain = craft_engine.compute_true_lunar_phase_zero_write(
            full_night_dt, theme="mountain_town", natural_tide="low"
        )
        self.assertFalse(r_mountain["low_tide_white_conch_available"])

        # Quarter moon (phase_ratio ~ 0.25) -> 上弦月, not full moon
        q1_ts = craft_engine.REF_NEW_MOON_UTC + (100.25 * craft_engine.SYNODIC_PERIOD_DAYS * 86400.0)
        res_q1 = craft_engine.compute_true_lunar_phase_zero_write(
            datetime.fromtimestamp(q1_ts, tz=craft_engine.DEFAULT_TZ)
        )
        self.assertFalse(res_q1["is_full_moon"])
        self.assertEqual(res_q1["phase_label_cn"], "上弦月")

    def test_03_five_theme_daily_distant_pulses_and_mute_narrow_peep_suppression(self) -> None:
        cases = (
            ("railway_town", "21:14", "21:15", "21:16", "21:13", "21:17", "night_train_passing", True),
            ("coastal_town", "21:59", "22:00", "22:01", "21:58", "22:02", "outer_sea_foghorn_x2", False),
            ("mountain_town", "17:59", "18:00", "18:01", "17:58", "18:02", "valley_evening_bell_x3", False),
            ("urban", "23:09", "23:10", "23:11", "23:08", "23:12", "last_subway_micro_tremor_1s", False),
            ("urban_apartment", "23:09", "23:10", "23:11", "23:08", "23:12", "last_subway_micro_tremor_1s", False),
            ("rural_farming", "19:29", "19:30", "19:31", "19:28", "19:32", "distant_frog_and_windchime", False),
            ("residential_town", "19:29", "19:30", "19:31", "19:28", "19:32", "distant_frog_and_windchime", False),
        )
        for theme_name, m_minus1, m_exact, m_plus1, m_before, m_after, exp_id, exp_ripple in cases:
            for active_hhmm in (m_minus1, m_exact, m_plus1):
                p_on = craft_engine.compute_theme_distant_pulse_zero_write(
                    f"2026-11-25T{active_hhmm}:00+08:00",
                    theme=theme_name,
                    muted=False,
                    narrow_peep=False,
                )
                self.assertTrue(p_on["active"], f"{theme_name} @ {active_hhmm}")
                self.assertEqual(p_on["pulse_id"], exp_id)
                self.assertEqual(p_on["duration_seconds"], 3)
                self.assertTrue(p_on["once_per_day"])
                self.assertTrue(p_on["audible"])
                self.assertFalse(p_on["silent_suppressed"])
                self.assertEqual(p_on["teacup_concentric_ripple"], exp_ripple)
                self.assertFalse(p_on["popup_alert"])
                self.assertFalse(p_on["auto_chat_interrupt"])

            for inactive_hhmm in (m_before, m_after):
                p_off = craft_engine.compute_theme_distant_pulse_zero_write(
                    f"2026-11-25T{inactive_hhmm}:00+08:00",
                    theme=theme_name,
                )
                self.assertFalse(p_off["active"], f"{theme_name} should be off @ {inactive_hhmm}")
                self.assertFalse(p_off["audible"])
                self.assertFalse(p_off["teacup_concentric_ripple"])

        # Muted & narrow_peep on railway_town 21:15 -> audible=False, silent_suppressed=True, teacup ripple preserved!
        p_muted = craft_engine.compute_theme_distant_pulse_zero_write(
            "2026-11-25T21:15:00+08:00",
            theme="railway_town",
            muted=True,
            narrow_peep=False,
        )
        self.assertTrue(p_muted["active"])
        self.assertFalse(p_muted["audible"])
        self.assertTrue(p_muted["silent_suppressed"])
        self.assertTrue(p_muted["teacup_concentric_ripple"])

        p_peep = craft_engine.compute_theme_distant_pulse_zero_write(
            "2026-11-25T21:15:00+08:00",
            theme="railway_town",
            muted=False,
            narrow_peep=True,
        )
        self.assertTrue(p_peep["active"])
        self.assertFalse(p_peep["audible"])
        self.assertTrue(p_peep["silent_suppressed"])
        self.assertTrue(p_peep["teacup_concentric_ripple"])

    def test_04_two_color_pitfall_map_notes_evidence_gate_and_cap_24(self) -> None:
        root = self.tmp / "pitfall_root"

        # 1. Partner records warm_blue_pen memo without needing encounter evidence
        c_p, b_p = craft_view.handle_v05_home_craft_action(
            root,
            {
                "action": "record_pitfall_map_note",
                "place_id": "river_pier",
                "note_cn": "傍晚石阶风大，记得多带围巾",
                "operation_key": "op_pmn_p1",
            },
            has_subject_capability=False,
            now_iso="2026-11-25T17:00:00+08:00",
        )
        self.assertEqual(c_p, 200)
        p_note = b_p["action_receipt"]["entry"]
        self.assertEqual(p_note["color_mode"], "warm_blue_pen")
        self.assertEqual(p_note["actor_side"], "partner")
        self.assertFalse(p_note["omniscient_nav"])

        # 2. Subject WITHOUT verified closed-shop/rain-shelter evidence_ref MUST fail with 409 MISSING_ENCOUNTER_EVIDENCE
        for bad_ev in ("", "   ", "none", "unverified", "omniscient_guess"):
            c_no_ev, b_no_ev = craft_view.handle_v05_home_craft_action(
                root,
                {
                    "action": "record_pitfall_map_note",
                    "place_id": "bakery_corner",
                    "note_cn": "周三店休，别白跑",
                    "evidence_ref": bad_ev,
                },
                has_subject_capability=True,
                now_iso="2026-11-25T18:00:00+08:00",
            )
            self.assertEqual(c_no_ev, 409, f"Expected 409 for evidence_ref={bad_ev!r}")
            self.assertEqual(b_no_ev["reason_code"], "MISSING_ENCOUNTER_EVIDENCE")

        # 3. Subject WITH verified closed-shop & rain-shelter evidence_ref -> 200 light_gray_pencil
        c_s1, b_s1 = craft_view.handle_v05_home_craft_action(
            root,
            {
                "action": "record_pitfall_map_note",
                "place_id": "bakery_corner",
                "note_cn": "周三店休，别白跑",
                "evidence_ref": "closed_shop:bakery_corner:2026-11-25",
            },
            has_subject_capability=True,
            now_iso="2026-11-25T18:05:00+08:00",
        )
        self.assertEqual(c_s1, 200)
        s1_note = b_s1["action_receipt"]["entry"]
        self.assertEqual(s1_note["color_mode"], "light_gray_pencil")
        self.assertEqual(s1_note["encounter_kind"], "closed_shop")
        self.assertEqual(s1_note["sketch_icon"], "closed_sign")

        c_s2, b_s2 = craft_view.handle_v05_home_craft_action(
            root,
            {
                "action": "record_pitfall_map_note",
                "place_id": "old_bookshop",
                "note_cn": "急雨可躲木廊屋檐下",
                "evidence_ref": "rain_shelter:old_bookshop:eaves",
            },
            has_subject_capability=True,
            now_iso="2026-11-25T18:10:00+08:00",
        )
        self.assertEqual(c_s2, 200)
        s2_note = b_s2["action_receipt"]["entry"]
        self.assertEqual(s2_note["color_mode"], "light_gray_pencil")
        self.assertEqual(s2_note["encounter_kind"], "rain_shelter")
        self.assertEqual(s2_note["sketch_icon"], "umbrella")

        # 4. Reject host path leaks (`400 PATH_LEAK_FORBIDDEN`) and forged actor_side (`400 INVALID_FIELDS`)
        c_leak, b_leak = craft_view.handle_v05_home_craft_action(
            root,
            {
                "action": "record_pitfall_map_note",
                "place_id": "old_bookshop",
                "note_cn": "路过 C:\\Users\\admin\\map",
            },
            has_subject_capability=False,
        )
        self.assertEqual(c_leak, 400)
        self.assertEqual(b_leak["reason_code"], "PATH_LEAK_FORBIDDEN")

        c_forge, b_forge = craft_view.handle_v05_home_craft_action(
            root,
            {
                "action": "record_pitfall_map_note",
                "place_id": "old_bookshop",
                "note_cn": "尝试伪造身份",
                "actor_side": "subject",
            },
            has_subject_capability=False,
        )
        self.assertEqual(c_forge, 400)
        self.assertEqual(b_forge["reason_code"], "INVALID_FIELDS")

        # 5. Ring cap at MAX_PITFALL_NOTES == 24
        self.assertEqual(craft_engine.MAX_PITFALL_NOTES, 24)
        for idx in range(26):
            c_n, b_n = craft_view.handle_v05_home_craft_action(
                root,
                {
                    "action": "record_pitfall_map_note",
                    "place_id": f"spot_{idx + 1}",
                    "note_cn": f"第{idx + 1}条手绘地图小记",
                    "evidence_ref": f"closed_shop:spot_{idx + 1}",
                },
                has_subject_capability=(idx % 2 == 1),
                now_iso="2026-11-25T19:00:00+08:00",
            )
            self.assertEqual(c_n, 200)
        self.assertEqual(len(b_n["pitfall_map_notes"]), 24)
        self.assertEqual(b_n["pitfall_map_notes"][-1]["note_cn"], "第26条手绘地图小记")
        self.assertEqual(b_n["pitfall_map_notes"][0]["note_cn"], "第3条手绘地图小记")

    def test_05_weekly_evidence_chain_zero_write_v04_poi_state_and_anti_quest(self) -> None:
        empty_root = self.tmp / "ev_empty_root"
        empty_root.mkdir(parents=True, exist_ok=True)
        before_empty = _snapshot_tree(empty_root)

        chain_am = craft_engine.compute_weekly_evidence_chain_zero_write(
            empty_root, now_dt="2026-11-25T09:30:00+08:00"
        )
        self.assertEqual(_snapshot_tree(empty_root), before_empty)
        self.assertFalse(chain_am["neighborhood_state_loaded"])
        self.assertFalse(chain_am["popup_alerts"])
        self.assertFalse(chain_am["quest_list"])
        self.assertFalse(chain_am["exclamation_markers"])
        self.assertEqual(chain_am["stop_count"], 3)
        self.assertEqual(
            [s["store_role"] for s in chain_am["stops"]],
            ["florist", "cafe", "bookshop"],
        )
        self.assertIn("浅黄包装纸", chain_am["stops"][0]["clue_cn"])
        self.assertIn("洋甘菊", chain_am["stops"][1]["clue_cn"])
        self.assertIn("《野花图鉴》", chain_am["stops"][2]["clue_cn"])
        self.assertEqual(chain_am["active_stop_place_id"], "florist")

        # Seed real `world/v04_neighborhood_state.json` with POI physical states and verify zero-write read
        nb_root = self.tmp / "ev_nb_root"
        _write_json_lf(
            nb_root / "world" / "v04_neighborhood_state.json",
            {
                "schema": "world.v04.neighborhood_living.v1",
                "places": {
                    "porch": {
                        "physical_states": [
                            {
                                "state_id": "st_florist_wrap_1",
                                "label": "木桶边剪剩一叠浅黄包装纸角",
                                "perception_tier": "near",
                                "retracted": False,
                            }
                        ]
                    },
                    "street_corner": {
                        "physical_states": [
                            {
                                "state_id": "st_cafe_jar_1",
                                "label": "烘豆窗台果酱瓶新添了洋甘菊",
                                "perception_tier": "near",
                                "retracted": False,
                            }
                        ]
                    },
                    "bookstore": {
                        "physical_states": [
                            {
                                "state_id": "st_book_return_1",
                                "label": "柜台搁着刚还回来的《野花图鉴》",
                                "perception_tier": "near",
                                "retracted": False,
                            }
                        ]
                    },
                },
            },
        )
        before_nb = _snapshot_tree(nb_root)
        chain_pm = craft_engine.compute_weekly_evidence_chain_zero_write(
            nb_root, now_dt="2026-11-25T18:30:00+08:00"
        )
        self.assertEqual(_snapshot_tree(nb_root), before_nb)
        self.assertTrue(chain_pm["neighborhood_state_loaded"])
        self.assertEqual(chain_pm["active_stop_place_id"], "bookstore")
        self.assertEqual(chain_pm["stops"][0]["poi_state_id"], "st_florist_wrap_1")
        self.assertEqual(chain_pm["stops"][1]["poi_state_id"], "st_cafe_jar_1")
        self.assertEqual(chain_pm["stops"][2]["poi_state_id"], "st_book_return_1")
        self.assertIn("柜台搁着刚还回来的《野花图鉴》", chain_pm["stops"][2]["clue_cn"])

        # Weekly hash changes deterministically across ISO weeks
        chain_next_wk = craft_engine.compute_weekly_evidence_chain_zero_write(
            nb_root, now_dt="2026-12-03T18:30:00+08:00"
        )
        self.assertNotEqual(chain_pm["week_key"], chain_next_wk["week_key"])
        self.assertNotEqual(chain_pm["week_hash"], chain_next_wk["week_hash"])

    def test_06_forget_barrier_symlink_live_http_and_hygiene(self) -> None:
        # 1. Verify legacy `v05_unified_world_fabric` functions remain 100% untouched
        legacy_cs = fabric.encode_shortwave_weather_callsign(1, 20, 3, 2)
        self.assertTrue(legacy_cs.startswith("NY-"))
        self.assertEqual(
            fabric.decode_shortwave_weather_callsign(legacy_cs)["solar_term_idx"], 20
        )
        legacy_lunar = fabric.compute_offline_lunar_phase(947182440.0, "clear")
        self.assertIn("lunar_age_days", legacy_lunar)

        # 2. Forget Barrier entity filtering + corrupt fail_closed on Wave 45 fields
        fg_root = self.tmp / "fg_w45_root"
        mint_r = craft_engine.mint_shortwave_callsign(
            fg_root, now_iso="2026-11-25T20:00:00+08:00"
        )
        craft_engine.tune_shortwave_callsign(
            fg_root, callsign=mint_r["callsign"], now_iso="2026-11-25T20:05:00+08:00"
        )
        n_blocked = craft_engine.record_pitfall_map_note(
            fg_root,
            place_id="bakery_corner",
            note_cn="周三店休小记",
            actor_side="partner",
            now_iso="2026-11-25T20:10:00+08:00",
        )
        n_kept = craft_engine.record_pitfall_map_note(
            fg_root,
            place_id="river_pier",
            note_cn="渡口木椅避风",
            actor_side="partner",
            now_iso="2026-11-25T20:12:00+08:00",
        )

        _write_json_lf(
            fg_root.joinpath(*forget_mod.STATE_REL_PATH),
            {
                "schema": forget_mod.SCHEMA_VERSION,
                "revision": 1,
                "holds": {
                    "hold_w45": {
                        "status": forget_mod.CASE_HOLD_PENDING,
                        "read_blocked": True,
                        "scoped_source_ids": [
                            mint_r["callsign"],
                            n_blocked["note_id"],
                            "florist",
                        ],
                    }
                },
                "sources": {},
                "derivations": {},
                "forget_cases": {},
            },
        )
        before_fg = _snapshot_tree(fg_root)
        c_fg, b_fg = craft_view.read_v05_home_craft_view(
            fg_root, now_iso="2026-11-25T21:00:00+08:00"
        )
        self.assertEqual(c_fg, 200)
        self.assertEqual(_snapshot_tree(fg_root), before_fg)
        self.assertIsNone(b_fg["shortwave_station"]["tuned_callsign"])
        self.assertEqual(
            [n["note_id"] for n in b_fg["pitfall_map_notes"]],
            [n_kept["note_id"]],
        )
        self.assertEqual(
            [s["place_id"] for s in b_fg["weekly_evidence_chain"]["stops"]],
            ["cafe", "bookstore"],
        )

        # Corrupt RLF -> fail_closed across both view and weekly_evidence_chain
        fg_root.joinpath(*forget_mod.STATE_REL_PATH).write_text("{bad_rlf", encoding="utf-8")
        before_fc = _snapshot_tree(fg_root)
        c_fc, b_fc = craft_view.read_v05_home_craft_view(
            fg_root, now_iso="2026-11-25T21:05:00+08:00"
        )
        self.assertEqual(c_fc, 200)
        self.assertTrue(b_fc["barrier_blocked"])
        self.assertEqual(b_fc["pitfall_map_notes"], [])
        self.assertIsNone(b_fc["shortwave_station"]["tuned_callsign"])
        self.assertEqual(b_fc["weekly_evidence_chain"]["stops"], [])
        self.assertTrue(b_fc["weekly_evidence_chain"]["fail_closed"])
        self.assertEqual(_snapshot_tree(fg_root), before_fc)

        # 3. Symlink guard on `v04_neighborhood_state.json` and `v05_home_craft.json`
        if os.name == "posix":
            outside_nb = self.tmp / "outside_nb.json"
            _write_json_lf(outside_nb, {"places": {}})
            sym_nb_root = self.tmp / "sym_nb_root"
            (sym_nb_root / "world").mkdir(parents=True, exist_ok=True)
            (sym_nb_root / "world" / "v04_neighborhood_state.json").symlink_to(outside_nb)
            before_sym = _snapshot_tree(sym_nb_root)

            ev_sym = craft_engine.compute_weekly_evidence_chain_zero_write(
                sym_nb_root, now_dt="2026-11-25T15:00:00+08:00"
            )
            self.assertTrue(ev_sym["barrier_blocked"])
            self.assertEqual(ev_sym["reason_code"], "UNSAFE_SYMLINK")
            self.assertEqual(ev_sym["stops"], [])
            self.assertEqual(_snapshot_tree(sym_nb_root), before_sym)

            c_sym_act, b_sym_act = craft_view.handle_v05_home_craft_action(
                sym_nb_root,
                {"action": "mint_shortwave_callsign"},
            )
            # Write to non-symlinked v05_home_craft.json works, now symlink v05_home_craft.json itself:
            self.assertEqual(c_sym_act, 200)
            (sym_nb_root / "world" / "v05_home_craft.json").unlink()
            (sym_nb_root / "world" / "v05_home_craft.json").symlink_to(outside_nb)
            c_sym_w, b_sym_w = craft_view.handle_v05_home_craft_action(
                sym_nb_root,
                {"action": "mint_shortwave_callsign"},
            )
            self.assertEqual(c_sym_w, 400)
            self.assertEqual(b_sym_w["reason_code"], "UNSAFE_SYMLINK")

        # 4. Frozen global route invariants + allowlist checks + Live PhoneHTTPServer roundtrip
        self.assertEqual(len(phone_tool.LIFE_UPDATE_SURFACES), 37)
        self.assertEqual(len(soak_runner.GET_ROUTES), 24)
        for act in (
            "mint_shortwave_callsign",
            "tune_shortwave_callsign",
            "record_pitfall_map_note",
        ):
            self.assertIn(act, craft_view.PARTNER_ALLOWED_ACTIONS)
            self.assertIn(act, craft_view.SUBJECT_ALLOWED_ACTIONS)
            self.assertIn(act, craft_view.ACTION_ALLOWED_FIELDS)

        http_root = self.tmp / "http_w45_root"
        _write_json_lf(
            http_root / "world" / "world_state.json",
            {"theme": "railway_town", "weather": "clear", "lamp_on": False},
        )
        _write_json_lf(
            http_root / "fastday" / "fastday_clock.json",
            {"logical_at": "2026-11-25T21:15:00+08:00"},
        )
        inst = {
            "root": str(http_root),
            "subject": "chiyo.global",
            "world_home": str(http_root / "world"),
            "supply_socket": str(http_root / "run" / "supply.sock"),
            "private_items_artifact_id": "art_private_items",
            "artifact_grant_id": "grant_private_items",
            "workspace_id": "ws_default",
        }
        svc = phone_service.PhoneService(inst)
        svc._somatic_now_iso = lambda: "2026-11-25T21:15:00+08:00"  # type: ignore[method-assign]
        csrf = "test-w45-craft-csrf"
        srv = phone_server.PhoneHTTPServer(("127.0.0.1", 0), service=svc, csrf_token=csrf)
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            url = f"http://127.0.0.1:{port}/api/phone/v05/home-craft"
            mint_req = urllib.request.Request(
                url,
                data=json.dumps({
                    "action": "mint_shortwave_callsign",
                    "now_iso": "2026-11-25T21:15:00+08:00",
                }).encode("utf-8"),
                headers={"Content-Type": "application/json", "X-CSRF-Token": csrf},
                method="POST",
            )
            with urllib.request.urlopen(mint_req, timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                mint_doc = json.loads(resp.read().decode("utf-8"))
                self.assertTrue(mint_doc["ok"])
                live_cs = mint_doc["action_receipt"]["callsign"]
                self.assertEqual(len(live_cs), 24)
                self.assertTrue(mint_doc["distant_pulse"]["active"])
                self.assertTrue(mint_doc["distant_pulse"]["teacup_concentric_ripple"])

            tune_req = urllib.request.Request(
                url,
                data=json.dumps({
                    "action": "tune_shortwave_callsign",
                    "callsign": live_cs,
                    "now_iso": "2026-11-25T21:15:00+08:00",
                }).encode("utf-8"),
                headers={"Content-Type": "application/json", "X-CSRF-Token": csrf},
                method="POST",
            )
            with urllib.request.urlopen(tune_req, timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                tune_doc = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(tune_doc["shortwave_station"]["tuned_callsign"], live_cs)
                self.assertIn("lunar_pulse", tune_doc)
                self.assertIn("weekly_evidence_chain", tune_doc)
        finally:
            srv.shutdown()
            srv.server_close()

        # 5. File hygiene on all 3 owned Wave 45 files
        owned_files = (
            REPO_ROOT / "components" / "world" / "scripts" / "v05_home_craft_engine.py",
            REPO_ROOT / "components" / "phone" / "v05_home_craft_view.py",
            REPO_ROOT / "tests" / "test_w45_parallel_pulses_callsign_and_map_notes.py",
        )
        for path in owned_files:
            raw = path.read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), f"BOM found in {path}")
            self.assertNotIn(b"\r", raw, f"CR byte found in {path}")
            text = raw.decode("utf-8")
            emojis = [ch for ch in text if unicodedata.category(ch) == "So"]
            self.assertEqual(emojis, [], f"unicode.So emoji found in {path}: {emojis[:5]}")
            self.assertNotIn("\u5979", text, f"Non-neutral pronoun found in {path}")
            self.assertNotIn("\u4ed6", text, f"Non-neutral male pronoun found in {path}")
            self.assertNotIn("\u5343\u4ee3", text, f"Hardcoded name found in {path}")
            for mw in FORBIDDEN_MEAT_SEAFOOD_WORDS:
                self.assertNotIn(mw, text, f"Forbidden meat/seafood token {mw!r} in {path}")

    def test_07_server_now_iso_prevents_client_clock_forgery_on_48h_decay(self) -> None:
        sender_root = self.tmp / "forge_sender"
        receiver_root = self.tmp / "forge_receiver"
        server_now = "2026-11-25T00:00:00+08:00"
        forged_future = "2099-01-01T00:00:00+08:00"

        # 1. Mint with forged future payload now_iso -> server clock must win
        c_m, b_m = craft_view.handle_v05_home_craft_action(
            sender_root,
            {
                "action": "mint_shortwave_callsign",
                "now_iso": forged_future,
                "operation_key": "op_forge_mint_1",
            },
            has_subject_capability=False,
            now_iso=server_now,
        )
        self.assertEqual(c_m, 200)
        cs = b_m["action_receipt"]["callsign"]
        self.assertEqual(b_m["action_receipt"]["minted_at"], server_now)

        # 2. Tune with forged future payload now_iso -> tuned_at/expires_at use server clock, 48h decay holds!
        c_t, b_t = craft_view.handle_v05_home_craft_action(
            receiver_root,
            {
                "action": "tune_shortwave_callsign",
                "callsign": cs,
                "now_iso": forged_future,
                "operation_key": "op_forge_tune_1",
            },
            has_subject_capability=False,
            now_iso=server_now,
        )
        self.assertEqual(c_t, 200)
        sw = b_t["shortwave_station"]
        self.assertEqual(sw["tuned_at"], "2026-11-25T00:00:00+08:00")
        self.assertEqual(sw["expires_at"], "2026-11-27T00:00:00+08:00")
        self.assertEqual(sw["signal_strength"], 1.0)

        # At +48h server time, signal MUST have decayed to white noise (forged 2099 did not stick).
        c_48, b_48 = craft_view.read_v05_home_craft_view(
            receiver_root, now_iso="2026-11-27T00:00:00+08:00"
        )
        self.assertEqual(c_48, 200)
        self.assertEqual(b_48["shortwave_station"]["signal_strength"], 0.0)
        self.assertTrue(b_48["shortwave_station"]["decayed_to_white_noise"])

        # 3. record_pitfall_map_note also obeys server now_iso over client payload now_iso.
        c_p, b_p = craft_view.handle_v05_home_craft_action(
            receiver_root,
            {
                "action": "record_pitfall_map_note",
                "place_id": "river_pier",
                "note_cn": "渡口长椅傍晚风凉",
                "now_iso": forged_future,
                "operation_key": "op_forge_pmn_1",
            },
            has_subject_capability=False,
            now_iso=server_now,
        )
        self.assertEqual(c_p, 200)
        self.assertEqual(b_p["action_receipt"]["entry"]["created_at"], server_now)

        # 4. When server now_iso is None, payload now_iso fallback still works cleanly.
        c_fb, b_fb = craft_view.handle_v05_home_craft_action(
            receiver_root,
            {
                "action": "record_pitfall_map_note",
                "place_id": "bakery_corner",
                "note_cn": "午后三点刚出炉",
                "now_iso": "2026-11-25T15:00:00+08:00",
                "operation_key": "op_forge_pmn_2",
            },
            has_subject_capability=False,
            now_iso=None,
        )
        self.assertEqual(c_fb, 200)
        self.assertEqual(b_fb["action_receipt"]["entry"]["created_at"], "2026-11-25T15:00:00+08:00")


if __name__ == "__main__":
    unittest.main()
