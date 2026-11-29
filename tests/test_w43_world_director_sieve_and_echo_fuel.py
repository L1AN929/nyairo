#!/usr/bin/env python3
"""Wave 43 Track A acceptance tests: WorldDirector, Calm Gate, Weather Veto, 3-Tier Smoke Knob,
1ms Numeric Gatekeeper Sieve, Piggyback <chalk> Extraction, Birth-Amber & Free Lived-Echo Fuel.

Covers Ch. 124, Ch. 125, and Ch. 126 with 100% offline deterministic verification (0 live LLM calls).
"""
from __future__ import annotations

import json
import os
import stat
import sys
import tempfile
import time
import unicodedata
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
WORLD_SCRIPTS = REPO_ROOT / "components" / "world" / "scripts"
LIFE_SCRIPTS = REPO_ROOT / "components" / "life" / "scripts"
for _p in (str(REPO_ROOT), str(WORLD_SCRIPTS), str(LIFE_SCRIPTS)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import v02_representation_lease_forget as forget_mod  # noqa: E402
import v05_world_director as director  # noqa: E402
import world_content_catalog as catalog  # noqa: E402
import world_content_generator as generator  # noqa: E402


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
)

FORBIDDEN_PRONOUN_OR_NAME_TOKENS: tuple[str, ...] = (
    "\u5979",
    "\u4ed6",
    "\u5343\u4ee3",
)


def _write_json_lf(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    path.write_bytes(raw)


def _snapshot_tree(root: Path) -> dict[str, tuple[int, int]]:
    out: dict[str, tuple[int, int]] = {}
    if not root.exists():
        return out
    for p in sorted(root.rglob("*")):
        try:
            st = p.lstat()
            out[str(p.relative_to(root))] = (st.st_size, st.st_mtime_ns)
        except OSError:
            pass
    return out


class TestWave43WorldDirectorSieveAndEchoFuel(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="nyairo-w43-director-")
        self.tmp = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_01_zero_write_reads_symlink_guard_and_forget_barrier_fail_closed(self) -> None:
        # 1. Non-existent day_root -> 100% zero-write (directory is never created).
        missing_root = self.tmp / "nonexistent_day_root"
        snap_missing = director.read_daily_world_sheet_zero_write(
            missing_root, now_iso="2026-11-26T08:30:00+08:00"
        )
        self.assertFalse(missing_root.exists())
        self.assertEqual(snap_missing["schema_version"], director.STATE_SCHEMA)
        self.assertTrue(snap_missing["zero_write"])
        self.assertEqual(snap_missing["llm_calls"], 0)
        self.assertEqual(snap_missing["smoke_knob"], "offline_zero")
        self.assertFalse(snap_missing["barrier_fail_closed"])
        self.assertEqual(snap_missing["daily_budget"]["light_ink_cap"], 5)
        self.assertEqual(snap_missing["daily_budget"]["daily_events_cap"], 2)
        self.assertIn("calm_gate", snap_missing)
        self.assertIn("weather_veto", snap_missing)
        self.assertIn("daily_sheet", snap_missing)
        self.assertIn("lived_echo_fuel", snap_missing)

        # 2. Empty existing day_root -> 0 files, 0 dirs, 0 .lock created.
        empty_root = self.tmp / "empty_day_root"
        empty_root.mkdir(parents=True, exist_ok=True)
        before_empty = _snapshot_tree(empty_root)
        snap_empty = director.read_daily_world_sheet_zero_write(
            empty_root, now_iso="2026-11-26T08:30:00+08:00"
        )
        self.assertTrue(snap_empty["zero_write"])
        self.assertEqual(snap_empty["llm_calls"], 0)
        self.assertEqual(_snapshot_tree(empty_root), before_empty)

        # 3. Populated day_root -> zero-write read mutates nothing.
        pop_root = self.tmp / "populated_root"
        pop_root.mkdir(parents=True, exist_ok=True)
        director.plan_daily_world_sheet_zero_llm(
            pop_root,
            now_iso="2026-11-26T08:00:00+08:00",
            weather="clear",
            recent_quiet_dates=["2026-11-20", "2026-11-22", "2026-11-24"],
        )
        before_pop = _snapshot_tree(pop_root)
        snap_pop = director.read_daily_world_sheet_zero_write(
            pop_root, now_iso="2026-11-26T09:00:00+08:00"
        )
        self.assertTrue(snap_pop["zero_write"])
        self.assertEqual(snap_pop["llm_calls"], 0)
        self.assertEqual(_snapshot_tree(pop_root), before_pop)
        self.assertGreaterEqual(len(snap_pop["daily_sheet"]["planned_errands"]), 1)

        # 4. Unified Forget Barrier fail_closed (corrupt RLF state) -> safe empty defaults, NEVER raw fallback!
        rlf_path = pop_root.joinpath(*forget_mod.STATE_REL_PATH)
        rlf_path.parent.mkdir(parents=True, exist_ok=True)
        rlf_path.write_text("{corrupt_rlf_json", encoding="utf-8")
        before_fc = _snapshot_tree(pop_root)
        snap_fc = director.read_daily_world_sheet_zero_write(
            pop_root, now_iso="2026-11-26T09:05:00+08:00"
        )
        self.assertEqual(_snapshot_tree(pop_root), before_fc)
        self.assertTrue(snap_fc["barrier_fail_closed"])
        self.assertEqual(snap_fc["daily_sheet"]["chalkboard_lines"], [])
        self.assertEqual(snap_fc["daily_sheet"]["planned_errands"], [])
        self.assertEqual(snap_fc["daily_sheet"]["menu_prices_jpy"], {})
        self.assertTrue(snap_fc["lived_echo_fuel"]["barrier_fail_closed"])

        # 5. Per-entity Forget Barrier filtering strips only blocked entities.
        _write_json_lf(
            rlf_path,
            {
                "schema_version": forget_mod.SCHEMA_VERSION,
                "revision": 1,
                "holds": {
                    "hold_soup": {
                        "status": forget_mod.CASE_HOLD_PENDING,
                        "read_blocked": True,
                        "scoped_source_ids": ["热海带豆腐汤", "今日海带豆腐汤 · 220"],
                    }
                },
                "sources": {},
                "derivations": {},
                "forget_cases": {},
            },
        )
        snap_held = director.read_daily_world_sheet_zero_write(
            pop_root, now_iso="2026-11-26T09:10:00+08:00"
        )
        self.assertFalse(snap_held["barrier_fail_closed"])
        self.assertNotIn("热海带豆腐汤", snap_held["daily_sheet"]["menu_prices_jpy"])
        self.assertIn("晨采鲜笋烤饭团", snap_held["daily_sheet"]["menu_prices_jpy"])

        # 6. Symlink guard on POSIX (WSL): symlinked file, world dir, and raw_root all fail closed!
        if os.name == "posix":
            outside = self.tmp / "outside_secret_director.json"
            _write_json_lf(
                outside,
                {
                    "schema_version": director.STATE_SCHEMA,
                    "smoke_knob": "light_ink",
                    "daily_sheet": {"local_date": "2026-11-26", "weather": "clear", "chalkboard_lines": ["泄露测试"]},
                },
            )
            sym_file_root = self.tmp / "sym_file_root"
            (sym_file_root / "world").mkdir(parents=True, exist_ok=True)
            (sym_file_root / "world" / "v05_world_director.json").symlink_to(outside)

            snap_sf = director.read_daily_world_sheet_zero_write(
                sym_file_root, now_iso="2026-11-26T09:15:00+08:00"
            )
            self.assertTrue(snap_sf["barrier_fail_closed"])
            self.assertEqual(snap_sf["reason_code"], "UNSAFE_SYMLINK")
            self.assertEqual(snap_sf["daily_sheet"]["chalkboard_lines"], [])

            with self.assertRaises(director.WorldDirectorError) as ctx_err:
                director.set_smoke_knob(sym_file_root, smoke_knob="light_ink")
            self.assertEqual(ctx_err.exception.reason_code, "UNSAFE_SYMLINK")

            sym_dir_root = self.tmp / "sym_dir_root"
            sym_dir_root.mkdir(parents=True, exist_ok=True)
            outside_dir = self.tmp / "outside_world_dir"
            outside_dir.mkdir(parents=True, exist_ok=True)
            (sym_dir_root / "world").symlink_to(outside_dir)
            snap_sd = director.read_daily_world_sheet_zero_write(
                sym_dir_root, now_iso="2026-11-26T09:15:00+08:00"
            )
            self.assertTrue(snap_sd["barrier_fail_closed"])
            self.assertEqual(snap_sd["reason_code"], "UNSAFE_SYMLINK")

            sym_raw_root = self.tmp / "sym_raw_root"
            sym_raw_root.symlink_to(pop_root)
            snap_sr = director.read_daily_world_sheet_zero_write(
                sym_raw_root, now_iso="2026-11-26T09:15:00+08:00"
            )
            self.assertTrue(snap_sr["barrier_fail_closed"])
            self.assertEqual(snap_sr["reason_code"], "UNSAFE_SYMLINK")

    def test_02_calm_gate_weather_veto_and_14_day_rolling_window_invariants(self) -> None:
        # 1. Fewer than 3 quiet days in rolling 7d -> forces is_quiet_day=True, 0 errands!
        calm_root = self.tmp / "calm_gate_root"
        calm_root.mkdir(parents=True, exist_ok=True)
        plan_q = director.plan_daily_world_sheet_zero_llm(
            calm_root,
            now_iso="2026-11-26T08:00:00+08:00",
            weather="clear",
            recent_quiet_dates=["2026-11-22", "2026-11-24"],  # only 2 < 3
            last_rare_spectacle_date="2026-11-21",  # 5 days ago (< 12d gap)
        )
        self.assertTrue(plan_q["ok"])
        self.assertEqual(plan_q["llm_calls"], 0)
        self.assertTrue(plan_q["calm_gate"]["is_quiet_day"])
        self.assertEqual(plan_q["calm_gate"]["quiet_days_in_7d"], 3)
        self.assertEqual(plan_q["calm_gate"]["rare_spectacle_cooldown_remaining_days"], 7)
        self.assertFalse(plan_q["calm_gate"]["rare_spectacle_allowed"])
        self.assertEqual(plan_q["daily_sheet"]["planned_errands"], [])
        self.assertEqual(plan_q["daily_budget"]["daily_events_planned"], 0)

        # Atomic persistence hygiene: pure LF, 0600 on POSIX, no BOM.
        state_file = director.director_state_path(calm_root)
        raw_bytes = state_file.read_bytes()
        self.assertFalse(raw_bytes.startswith(b"\xef\xbb\xbf"))
        self.assertNotIn(b"\r", raw_bytes)
        if os.name == "posix":
            self.assertEqual(stat.S_IMODE(state_file.stat().st_mode), 0o600)

        # 2. 12+ days since rare spectacle + 3 quiet days -> active day allowed, <= 2 errands.
        plan_ok = director.plan_daily_world_sheet_zero_llm(
            calm_root,
            now_iso="2026-11-26T08:05:00+08:00",
            weather="clear",
            recent_quiet_dates=["2026-11-20", "2026-11-22", "2026-11-24"],
            last_rare_spectacle_date="2026-11-10",  # 16 days ago (>= 12d)
        )
        self.assertFalse(plan_ok["calm_gate"]["is_quiet_day"])
        self.assertEqual(plan_ok["calm_gate"]["rare_spectacle_cooldown_remaining_days"], 0)
        self.assertTrue(plan_ok["calm_gate"]["rare_spectacle_allowed"])
        self.assertGreaterEqual(len(plan_ok["daily_sheet"]["planned_errands"]), 1)
        self.assertLessEqual(len(plan_ok["daily_sheet"]["planned_errands"]), director.MAX_DAILY_EVENTS)

        # 3. Weather Veto on storm/rain/fog: vetoes outdoor kinds & routes focus indoors.
        veto_root = self.tmp / "weather_veto_root"
        veto_root.mkdir(parents=True, exist_ok=True)
        catalog.register_catalog_batch(
            veto_root,
            items=[
                {
                    "template_id": "drink_warm",
                    "store_id": "bakery_corner",
                    "name_cn": "陈皮姜丝热茶",
                    "price": 320,
                    "stock_initial": 3,
                }
            ],
            now_iso="2026-11-26T07:00:00+08:00",
        )
        for bad_w in ("rain", "storm", "fog"):
            plan_w = director.plan_daily_world_sheet_zero_llm(
                veto_root,
                now_iso="2026-11-26T08:30:00+08:00",
                weather=bad_w,
                weather_changed=True,
                recent_quiet_dates=["2026-11-20", "2026-11-22", "2026-11-24"],
            )
            self.assertTrue(plan_w["weather_veto"]["active"], bad_w)
            self.assertIn("outdoor_picnic", plan_w["weather_veto"]["blocked_outdoor_kinds"])
            self.assertIn("sun_drying", plan_w["weather_veto"]["blocked_outdoor_kinds"])
            self.assertIn("sunlit_errand", plan_w["weather_veto"]["blocked_outdoor_kinds"])
            self.assertIn("indoor_hot_soup", plan_w["weather_veto"]["indoor_focus_kinds"])
            self.assertIn("coin_laundromat", plan_w["weather_veto"]["indoor_focus_kinds"])
            self.assertIn("covered_arcade", plan_w["weather_veto"]["indoor_focus_kinds"])
            self.assertIn("晨采鲜笋烤饭团", plan_w["daily_sheet"]["blocked_menu_items"])
            self.assertEqual(plan_w["daily_sheet"]["menu_prices_jpy"]["热海带豆腐汤"], 220)
            self.assertEqual(plan_w["daily_sheet"]["menu_prices_jpy"]["陈皮姜丝热茶"], 320)
            for er in plan_w["daily_sheet"]["planned_errands"]:
                self.assertTrue(er["indoor"], f"Non-indoor errand leaked under {bad_w}: {er}")
            dumped = json.dumps(plan_w, ensure_ascii=False)
            for mw in FORBIDDEN_MEAT_SEAFOOD_WORDS:
                self.assertNotIn(mw, dumped)

        # 4. 14 consecutive day simulation without explicit recent_quiet_dates:
        #    EVERY rolling 7-day window MUST have >= 3 quiet days & <= 2 daily events!
        sim_root = self.tmp / "sim_14d_root"
        sim_root.mkdir(parents=True, exist_ok=True)
        base_day = datetime(2026, 11, 1, 8, 0, tzinfo=timezone(timedelta(hours=8)))
        quiet_flags: list[bool] = []
        fallbacks: list[str] = []
        for offset in range(14):
            dt_iso = (base_day + timedelta(days=offset)).isoformat()
            w = "rain" if offset % 3 == 0 else "clear"
            res = director.plan_daily_world_sheet_zero_llm(sim_root, now_iso=dt_iso, weather=w)
            self.assertEqual(res["llm_calls"], 0)
            self.assertLessEqual(res["daily_budget"]["daily_events_planned"], director.MAX_DAILY_EVENTS)
            is_q = bool(res["calm_gate"]["is_quiet_day"])
            quiet_flags.append(is_q)
            if is_q:
                self.assertEqual(res["daily_sheet"]["planned_errands"], [])
            fb = res["daily_sheet"]["local_3part_fallback_cn"]
            self.assertTrue(fb)
            fallbacks.append(fb)

        for start in range(0, 14 - 6):
            window_quiet = sum(1 for q in quiet_flags[start : start + 7] if q)
            self.assertGreaterEqual(
                window_quiet,
                director.MIN_QUIET_DAYS_PER_7D,
                f"Window {start}..{start + 6} had only {window_quiet} quiet days: {quiet_flags}",
            )
        # 30-day dedup ring ensures zero repeated 3-part fallbacks over 14 days!
        self.assertEqual(len(set(fallbacks)), len(fallbacks))

    def test_03_smoke_knob_hot_switch_idempotency_archive_compat_and_5_call_cap(self) -> None:
        root = self.tmp / "smoke_knob_root"
        root.mkdir(parents=True, exist_ok=True)

        # Plan an initial daily sheet so we verify 100% archive state preservation.
        planned = director.plan_daily_world_sheet_zero_llm(
            root,
            now_iso="2026-11-26T08:00:00+08:00",
            weather="clear",
            recent_quiet_dates=["2026-11-20", "2026-11-22", "2026-11-24"],
            last_rare_spectacle_date="2026-11-18",
        )
        orig_sheet = planned["daily_sheet"]

        # Invalid knob rejected with 400 INVALID_SMOKE_KNOB.
        with self.assertRaises(director.WorldDirectorError) as bad_err:
            director.set_smoke_knob(root, smoke_knob="turbo_unlimited")
        self.assertEqual(bad_err.exception.status_code, 400)
        self.assertEqual(bad_err.exception.reason_code, "INVALID_SMOKE_KNOB")

        # Hot-switch offline_zero -> light_ink with operation_key idempotency.
        sw1 = director.set_smoke_knob(
            root,
            smoke_knob="light_ink",
            operation_key="knob-switch-01",
            now_iso="2026-11-26T08:10:00+08:00",
        )
        self.assertTrue(sw1["ok"])
        self.assertEqual(sw1["status"], "applied")
        self.assertEqual(sw1["previous_smoke_knob"], "offline_zero")
        self.assertEqual(sw1["smoke_knob"], "light_ink")
        self.assertGreater(sw1["monthly_cost_estimate"]["monthly_rmb"], 0.0)

        # Idempotent replay returns already_applied.
        sw1_replay = director.set_smoke_knob(
            root,
            smoke_knob="light_ink",
            operation_key="knob-switch-01",
            now_iso="2026-11-26T08:11:00+08:00",
        )
        self.assertTrue(sw1_replay["ok"])
        self.assertEqual(sw1_replay["status"], "already_applied")
        self.assertTrue(sw1_replay["idempotent_replay"])

        # Conflicting reuse of same operation_key raises 409 OPERATION_KEY_CONFLICT.
        with self.assertRaises(director.WorldDirectorError) as conf_err:
            director.set_smoke_knob(
                root,
                smoke_knob="local_small_model",
                operation_key="knob-switch-01",
                now_iso="2026-11-26T08:12:00+08:00",
            )
        self.assertEqual(conf_err.exception.status_code, 409)
        self.assertEqual(conf_err.exception.reason_code, "OPERATION_KEY_CONFLICT")

        # Switch to local_small_model and back to offline_zero -> daily sheet 100% preserved!
        sw2 = director.set_smoke_knob(
            root,
            smoke_knob="local_small_model",
            operation_key="knob-switch-02",
            now_iso="2026-11-26T08:15:00+08:00",
        )
        self.assertEqual(sw2["smoke_knob"], "local_small_model")
        self.assertEqual(sw2["monthly_cost_estimate"]["monthly_rmb"], 0.0)

        snap_after = director.read_daily_world_sheet_zero_write(
            root, now_iso="2026-11-26T08:16:00+08:00"
        )
        self.assertEqual(snap_after["smoke_knob"], "local_small_model")
        self.assertEqual(snap_after["daily_sheet"]["chalkboard_lines"], orig_sheet["chalkboard_lines"])
        self.assertEqual(snap_after["daily_sheet"]["planned_errands"], orig_sheet["planned_errands"])
        self.assertEqual(snap_after["calm_gate"]["last_rare_spectacle_date"], "2026-11-18")

        # Daily light-ink hard cap = 5 (1 heirloom + 1 errand_note + 3 counter_chats).
        for slot_kind in ("heirloom", "errand_note", "counter_chats", "counter_chats", "counter_chats"):
            res_slot = director.consume_light_ink_slot(
                root, slot_kind=slot_kind, now_iso="2026-11-26T09:00:00+08:00"
            )
            self.assertTrue(res_slot["allowed"], res_slot)
        over_cap = director.consume_light_ink_slot(
            root, slot_kind="counter_chats", now_iso="2026-11-26T09:05:00+08:00"
        )
        self.assertFalse(over_cap["allowed"])
        self.assertEqual(over_cap["reason_code"], "DAILY_LIGHT_INK_CAP_REACHED")
        self.assertEqual(over_cap["light_ink_used"], 5)
        self.assertEqual(over_cap["light_ink_remaining"], 0)

        # Next day resets light_ink_remaining back to 5 cleanly (zero-write on read).
        next_day_snap = director.read_daily_world_sheet_zero_write(
            root, now_iso="2026-11-27T08:00:00+08:00"
        )
        self.assertEqual(next_day_snap["daily_budget"]["light_ink_used"], 0)
        self.assertEqual(next_day_snap["daily_budget"]["light_ink_remaining"], 5)

    def test_04_1ms_sieve_piggyback_chalk_extraction_and_rain_smudge(self) -> None:
        fallback = "今日海带豆腐汤 · 220"

        # 1. Clean copy within 28 chars & matching locked price passes!
        ok_res = director.sieve_chalk_text(
            "早雾重，热海带豆腐汤 220 刚出锅",
            locked_price_jpy=220,
            weather="clear",
            fallback_cn=fallback,
        )
        self.assertTrue(ok_res["accepted"])
        self.assertFalse(ok_res["fell_back"])
        self.assertEqual(ok_res["text_cn"], "早雾重，热海带豆腐汤 220 刚出锅")
        self.assertFalse(ok_res["rain_smudged"])
        self.assertEqual(ok_res["display_smudged_cn"], ok_res["text_cn"])

        # 2. Emoji stripped; still accepted if clean & <= 28 chars.
        emoji_res = director.sieve_chalk_text(
            "\U0001f372热海带豆腐汤 220\u2600",
            locked_price_jpy=220,
            weather="clear",
            fallback_cn=fallback,
        )
        self.assertTrue(emoji_res["accepted"])
        self.assertEqual(emoji_res["text_cn"], "热海带豆腐汤 220")

        # 3. Over 28 chars -> silent fallback.
        long_res = director.sieve_chalk_text(
            "今早雾特别大所以门前黑板写了特别长特别长的一段废话热海带豆腐汤 220",
            locked_price_jpy=220,
            fallback_cn=fallback,
        )
        self.assertFalse(long_res["accepted"])
        self.assertTrue(long_res["fell_back"])
        self.assertEqual(long_res["text_cn"], fallback)
        self.assertIn("EXCEEDS_MAX_CHALK_CHARS", long_res["reasons"])

        # 4. Machine prefixes rejected.
        for bad_prefix in ("您好，海带汤220", "为您推荐豆腐汤220", "好的，今日豆腐汤220", "当然有热汤220", "以下是今日汤220"):
            m_res = director.sieve_chalk_text(bad_prefix, locked_price_jpy=220, fallback_cn=fallback)
            self.assertFalse(m_res["accepted"], bad_prefix)
            self.assertTrue(m_res["fell_back"])
            self.assertEqual(m_res["text_cn"], fallback)
            self.assertIn("MACHINE_PREFIX_DETECTED", m_res["reasons"])

        # 5. Meat/seafood rejected (encoded with \uXXXX escapes).
        meat_res = director.sieve_chalk_text(
            "买汤送大\u9f99\u867e 220",
            locked_price_jpy=220,
            fallback_cn=fallback,
        )
        self.assertFalse(meat_res["accepted"])
        self.assertEqual(meat_res["text_cn"], fallback)
        self.assertIn("FORBIDDEN_MEAT_OR_SEAFOOD", meat_res["reasons"])

        # 6. Price mismatch rejected.
        price_res = director.sieve_chalk_text(
            "热海带豆腐汤特惠 180",
            locked_price_jpy=220,
            fallback_cn=fallback,
        )
        self.assertFalse(price_res["accepted"])
        self.assertEqual(price_res["text_cn"], fallback)
        self.assertIn("PRICE_MISMATCH", price_res["reasons"])

        # 7. Unauthorized free/giveaway & half-price gating.
        for free_copy in ("今日免费喝汤 220", "买汤白送馒头 220", "熟客免单 220"):
            f_res = director.sieve_chalk_text(free_copy, locked_price_jpy=220, fallback_cn=fallback)
            self.assertFalse(f_res["accepted"], free_copy)
            self.assertIn("UNAUTHORIZED_FREEBIE", f_res["reasons"])

        hp_blocked = director.sieve_chalk_text(
            "雨夜半价余粮袋 180",
            locked_price_jpy=180,
            allow_half_price=False,
            fallback_cn="今日面包袋 · 180",
        )
        self.assertFalse(hp_blocked["accepted"])
        self.assertIn("UNAUTHORIZED_HALF_PRICE", hp_blocked["reasons"])

        hp_allowed = director.sieve_chalk_text(
            "雨夜半价余粮袋 180",
            locked_price_jpy=180,
            allow_half_price=True,
            weather="downpour",
            fallback_cn="今日面包袋 · 180",
        )
        self.assertTrue(hp_allowed["accepted"])
        self.assertTrue(hp_allowed["rain_smudged"])
        self.assertIn("……", hp_allowed["display_smudged_cn"])
        self.assertIn("180", hp_allowed["display_smudged_cn"])
        self.assertEqual(hp_allowed["text_cn"], "雨夜半价余粮袋 180")
        self.assertEqual(hp_allowed["fallback_cn"], "今日面包袋 · 180")

        # 8. Piggyback <chalk> extraction strips tail cleanly without polluting chat reply.
        raw_stream = (
            "刚拐过面包铺闻到一阵麦香，顺手买了块海盐面包。\n"
            "<chalk>雨雾里热海带豆腐汤 220</chalk>"
        )
        ext = director.extract_and_strip_chalk_tag(
            raw_stream,
            locked_price_jpy=220,
            weather="rain",
            fallback_cn=fallback,
        )
        self.assertEqual(ext["clean_reply_text"], "刚拐过面包铺闻到一阵麦香，顺手买了块海盐面包。")
        self.assertNotIn("<chalk>", ext["clean_reply_text"])
        self.assertEqual(ext["chalk_raw"], "雨雾里热海带豆腐汤 220")
        self.assertTrue(ext["sieved"]["accepted"])
        self.assertTrue(ext["sieved"]["rain_smudged"])
        self.assertIn("……", ext["sieved"]["display_smudged_cn"])
        self.assertEqual(ext["llm_calls"], 0)

        # 9. 1ms latency check: 200 sieve calls average well under 1ms each.
        t0 = time.perf_counter()
        for _ in range(200):
            director.sieve_chalk_text("早雾重，热海带豆腐汤 220", locked_price_jpy=220, weather="rain")
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        self.assertLess(elapsed_ms / 200.0, 1.0, f"Sieve too slow: {elapsed_ms / 200.0:.3f}ms/call")

    def test_05_free_lived_echo_fuel_three_channels_privacy_and_forget_isolation(self) -> None:
        root = self.tmp / "echo_fuel_root"
        now_iso = "2026-11-26T16:00:00+08:00"

        # Seed Channel 1: world/v05_home_craft.json & world/v05_town_livelihood.json
        _write_json_lf(
            root / "world" / "v05_home_craft.json",
            {
                "schema_version": "world.v05.home_craft.v1",
                "parallel_postcards": {
                    "sent": [
                        {
                            "postcard_id": "pc_old_18d",
                            "greeting_cn": "灯塔下的秋风吹得石阶很干净",
                            "sent_date": "2026-11-08",  # 18d old -> ELIGIBLE
                        },
                        {
                            "postcard_id": "pc_too_new_10d",
                            "greeting_cn": "十天前刚画完的新明信片",
                            "sent_date": "2026-11-16",  # 10d old (< 14d) -> NOT eligible
                        },
                        {
                            "postcard_id": "pc_private_draft",
                            "greeting_cn": "私密未发草稿绝不能外流",
                            "sent_date": "2026-11-01",
                            "shared": False,
                            "is_draft": True,
                        },
                        {
                            "postcard_id": "pc_held_forget",
                            "greeting_cn": "被遗忘屏障拦截的旧明信片",
                            "sent_date": "2026-11-02",
                        },
                    ],
                    "received": [],
                },
                "private_drafts": [
                    {"postcard_id": "draft_secret_01", "greeting_cn": "抽屉深处的未寄草稿", "sent_date": "2026-10-01"}
                ],
            },
        )
        _write_json_lf(
            root / "world" / "v05_town_livelihood.json",
            {
                "consigned_postcards": [
                    {
                        "postcard_id": "pc_consign_20d",
                        "greeting_cn": "雨后栈桥木板晒出淡咸日光",
                        "consigned_at": "2026-11-06T11:00:00+08:00",
                        "shared": True,
                    }
                ]
            },
        )

        # Seed Channel 2: >= 10d red-cord umbrella in world/v08_matter_space.json + private trap in stance_containment.json
        _write_json_lf(
            root / "world" / "v08_matter_space.json",
            {
                "objects": {
                    "obj_old_umbrella": {
                        "object_id": "obj_old_umbrella",
                        "label_cn": "系小红绳的旧黑伞",
                        "red_cord": True,
                        "tags": ["umbrella", "red_cord"],
                        "tied_at": "2026-11-12T10:00:00+08:00",  # 14d old (>= 10d) -> ELIGIBLE on rain
                    },
                    "obj_new_umbrella": {
                        "object_id": "obj_new_umbrella",
                        "label_cn": "前天系红绳的新伞",
                        "red_cord": True,
                        "tied_at": "2026-11-23T10:00:00+08:00",  # 3d old (< 10d) -> NOT eligible
                    },
                }
            },
        )
        _write_json_lf(
            root / "phone" / "stance_containment.json",
            {
                "private_notes": [{"note": "私密心事伞柄红绳", "date": "2026-10-01"}],
                "shared_props": [
                    {
                        "prop_id": "prop_private_umbrella",
                        "label_cn": "不公开的红绳伞",
                        "red_cord": True,
                        "shared": False,
                        "tied_at": "2026-10-10T10:00:00+08:00",
                    }
                ],
            },
        )

        # Seed Channel 3: Shared veg recipe + >= 3x repeated veg order + meat/private traps
        _write_json_lf(
            root / "phone" / "home_hearth.json",
            {
                "recipes": [
                    {
                        "recipe_id": "rec_veg_ok",
                        "title": "无糖萝卜泥厚蛋烧",
                        "memo": "清淡微甜配烤海苔",
                        "shared": True,
                    },
                    {
                        "recipe_id": "rec_private_secret",
                        "title": "私密夜宵草稿",
                        "memo": "不公开",
                        "shared": False,
                    },
                    {
                        "recipe_id": "rec_meat_bad",
                        "title": "香煎\u57f9\u6839卷",
                        "memo": "荤菜应被过滤",
                        "shared": True,
                    },
                ],
                "private_notes": [{"title": "私密笔记不要上黑板"}],
            },
        )
        _write_json_lf(
            root / "life" / "v09_daily_living_state.json",
            {
                "free_orders": [
                    {"order_id": "o1", "dish_name_cn": "香菇焖豆腐饭"},
                    {"order_id": "o2", "dish_name_cn": "香菇焖豆腐饭"},
                    {"order_id": "o3", "dish_name_cn": "香菇焖豆腐饭"},
                    {"order_id": "o4", "dish_name_cn": "青菜阳春面"},
                    {"order_id": "o5", "dish_name_cn": "青菜阳春面"},  # only 2x (< 3)
                    {"order_id": "o6", "dish_name_cn": "红烧\u6392\u9aa8饭", "repeat_count": 5},
                    {"order_id": "o7", "dish_name_cn": "私密点单", "shared": False, "repeat_count": 4},
                ]
            },
        )

        # Hold pc_held_forget in Unified Forget Barrier
        _write_json_lf(
            root.joinpath(*forget_mod.STATE_REL_PATH),
            {
                "schema_version": forget_mod.SCHEMA_VERSION,
                "revision": 1,
                "holds": {
                    "hold_pc": {
                        "status": forget_mod.CASE_HOLD_PENDING,
                        "read_blocked": True,
                        "scoped_source_ids": ["pc_held_forget"],
                    }
                },
                "sources": {},
                "derivations": {},
                "forget_cases": {},
            },
        )

        # 1. Clear day: postcards & diner echoes surface; red-cord umbrella stays quiet!
        before_scan = _snapshot_tree(root)
        clear_echo = director.collect_lived_echo_fuel_zero_write(
            root, now_iso=now_iso, weather="clear"
        )
        self.assertEqual(_snapshot_tree(root), before_scan)
        self.assertTrue(clear_echo["zero_write"])
        self.assertEqual(clear_echo["llm_calls"], 0)
        self.assertFalse(clear_echo["rainy_day_active"])
        self.assertEqual(clear_echo["umbrella_street_echoes"], [])
        self.assertEqual(clear_echo["eligible_umbrella_props_count"], 1)

        cafe_ids = {row["source_id"] for row in clear_echo["cafe_corkboard_echoes"]}
        self.assertEqual(cafe_ids, {"pc_old_18d", "pc_consign_20d"})

        diner_dishes = {row["dish_name_cn"] for row in clear_echo["diner_chalkboard_echoes"]}
        self.assertEqual(diner_dishes, {"无糖萝卜泥厚蛋烧", "香菇焖豆腐饭"})

        dumped_clear = json.dumps(clear_echo, ensure_ascii=False)
        for leaked in ("私密", "未寄草稿", "pc_held_forget", "青菜阳春面"):
            self.assertNotIn(leaked, dumped_clear)
        for mw in FORBIDDEN_MEAT_SEAFOOD_WORDS:
            self.assertNotIn(mw, dumped_clear)

        # 2. Rainy day: red-cord umbrella >= 10d now surfaces cleanly!
        rain_echo = director.collect_lived_echo_fuel_zero_write(
            root, now_iso=now_iso, weather="rain"
        )
        self.assertEqual(_snapshot_tree(root), before_scan)
        self.assertTrue(rain_echo["rainy_day_active"])
        umb_ids = [row["source_id"] for row in rain_echo["umbrella_street_echoes"]]
        self.assertEqual(umb_ids, ["obj_old_umbrella"])

        # 3. Corrupt Forget Barrier -> fail_closed, zero echoes!
        root.joinpath(*forget_mod.STATE_REL_PATH).write_text("{corrupt", encoding="utf-8")
        fc_echo = director.collect_lived_echo_fuel_zero_write(
            root, now_iso=now_iso, weather="rain"
        )
        self.assertTrue(fc_echo["barrier_fail_closed"])
        self.assertEqual(fc_echo["all_echoes"], [])

    def test_06_birth_amber_rain_stain_and_generator_director_wiring(self) -> None:
        # 1. _COMMON_ITEM_KEYS includes all 4 new Wave 43 fields.
        for key in ("amber_inscription", "inscription_legibility", "material_units", "patina_source_item_id"):
            self.assertIn(key, catalog._COMMON_ITEM_KEYS)

        root = self.tmp / "amber_and_gen_root"
        root.mkdir(parents=True, exist_ok=True)

        # 2. Validation rejects >80 chars or meat-tainted amber_inscription.
        ok_long, _, err_long = catalog.validate_candidate_item(
            {
                "template_id": "reading_booklet",
                "store_id": "old_bookshop",
                "name_cn": "海岸植物图鉴",
                "amber_inscription": "旧" * 85,
            }
        )
        self.assertFalse(ok_long)
        self.assertEqual(err_long, "INVALID_AMBER_INSCRIPTION")

        ok_meat, _, err_meat = catalog.validate_candidate_item(
            {
                "template_id": "reading_booklet",
                "store_id": "old_bookshop",
                "name_cn": "海岸植物图鉴",
                "amber_inscription": "夹着晒干的小\u9c7c干签条",
            }
        )
        self.assertFalse(ok_meat)
        self.assertEqual(err_meat, "INVALID_AMBER_INSCRIPTION")

        # 3. Register heirloom items (one caller-supplied amber, one auto-inscribed deterministic zero-LLM).
        origin_text = "1998年夏在栈桥等船时买的，第42页夹着干透的海石竹"
        reg = catalog.register_catalog_batch(
            root,
            items=[
                {
                    "template_id": "reading_booklet",
                    "store_id": "old_bookshop",
                    "name_cn": "旧海岸植物图鉴",
                    "stock_initial": 1,
                    "material_units": 6,
                    "patina_source_item_id": "patina_book_1998",
                    "amber_inscription": "\U0001f33f" + origin_text,
                },
                {
                    "template_id": "desk_vessel",
                    "store_id": "old_bookshop",
                    "name_cn": "素釉粗陶茶罐",
                    "stock_initial": 1,
                    "material_units": 2,
                },
            ],
            trigger_reason="HEIRLOOM_BIRTH",
            operation_key="seed-amber-01",
            now_iso="2026-11-26T09:00:00+08:00",
        )
        self.assertTrue(reg["ok"], reg)
        self.assertEqual(reg["llm_calls"], 0)
        book = next(r for r in reg["registered_items"] if r["name_cn"] == "旧海岸植物图鉴")
        jar = next(r for r in reg["registered_items"] if r["name_cn"] == "素釉粗陶茶罐")

        self.assertEqual(book["amber_inscription"], origin_text)  # emoji stripped cleanly
        self.assertEqual(book["amber_origin_inscription"], origin_text)
        self.assertEqual(book["inscription_legibility"], "clear")
        self.assertEqual(book["material_units"], 6)
        self.assertEqual(book["patina_source_item_id"], "patina_book_1998")

        self.assertTrue(jar["amber_inscription"])
        self.assertLessEqual(len(jar["amber_inscription"]), catalog.MAX_AMBER_CHARS)
        self.assertEqual(jar["inscription_legibility"], "clear")

        # Written ONCE on creation: re-registering same book with different text preserves original amber!
        rereg = catalog.register_catalog_batch(
            root,
            items=[
                {
                    "template_id": "reading_booklet",
                    "store_id": "old_bookshop",
                    "name_cn": "旧海岸植物图鉴",
                    "stock_initial": 1,
                    "amber_inscription": "试图改写的后来文字",
                }
            ],
            operation_key="seed-amber-02",
            now_iso="2026-11-26T09:05:00+08:00",
        )
        self.assertTrue(rereg["ok"])
        self.assertEqual(rereg["registered_items"][0]["amber_inscription"], origin_text)

        # 4. Closed window OR clear weather -> apply_open_window_rain_to_amber is noop & 100% zero-write!
        snap_before_noop = _snapshot_tree(root)
        noop_closed = catalog.apply_open_window_rain_to_amber(
            root, open_window=False, weather="rain", operation_key="rain-noop-1"
        )
        noop_clear = catalog.apply_open_window_rain_to_amber(
            root, open_window=True, weather="clear", operation_key="rain-noop-2"
        )
        self.assertEqual(noop_closed["status"], "noop")
        self.assertEqual(noop_clear["status"], "noop")
        self.assertEqual(_snapshot_tree(root), snap_before_noop)

        # 5. Open window + rain -> trailing clause becomes "水渍洇开看不清", origin & registered_at preserved!
        stained = catalog.apply_open_window_rain_to_amber(
            root,
            open_window=True,
            weather="rain",
            operation_key="rain-stain-01",
            now_iso="2026-11-26T15:00:00+08:00",
        )
        self.assertTrue(stained["ok"])
        self.assertEqual(stained["status"], "applied")
        self.assertEqual(stained["llm_calls"], 0)
        self.assertEqual(stained["stained_count"], 2)

        after_cat = catalog.read_dynamic_catalog_zero_write(root)
        book_after = after_cat["items_by_id"][book["catalog_item_id"]]
        self.assertEqual(book_after["inscription_legibility"], "rain_stained")
        self.assertTrue(book_after["amber_inscription"].endswith("水渍洇开看不清"))
        self.assertIn("1998年夏在栈桥等船时买的", book_after["amber_inscription"])
        self.assertEqual(book_after["amber_origin_inscription"], origin_text)
        self.assertEqual(book_after["registered_at"], book["registered_at"])
        self.assertEqual(book_after["patina_source_item_id"], "patina_book_1998")

        # Idempotent replay on operation_key
        stained_replay = catalog.apply_open_window_rain_to_amber(
            root,
            open_window=True,
            weather="rain",
            operation_key="rain-stain-01",
            now_iso="2026-11-26T15:05:00+08:00",
        )
        self.assertTrue(stained_replay["idempotent_replay"])
        self.assertEqual(stained_replay["status"], "already_applied")

        # 6. world_content_generator respects WorldDirector smoke_knob, weather veto, quiet day & <chalk>!
        gen_root = self.tmp / "gen_director_wired"
        gen_root.mkdir(parents=True, exist_ok=True)
        director.plan_daily_world_sheet_zero_llm(
            gen_root,
            now_iso="2026-11-26T08:00:00+08:00",
            weather="rain",
            recent_quiet_dates=["2026-11-20", "2026-11-22", "2026-11-24"],
        )
        # Under default offline_zero, llm_proposal_fn is NOT invoked -> routes offline cleanly!
        cb_calls = 0

        def _mock_proposal_with_chalk(_ctx: dict[str, Any]) -> str:
            nonlocal cb_calls
            cb_calls += 1
            payload = {
                "items": [
                    {
                        "template_id": "reading_booklet",
                        "name_cn": "雨季潮汐手记",
                        "price_tier": "budget",
                        "stock_initial": 1,
                        "amber_inscription": "旧铺窗台留下的手抄小册，末页夹着银杏叶",
                    }
                ],
                "events": [
                    {
                        "template_id": "porch_market",
                        "venue_id": "old_bookshop",
                        "featured_item_ids": ["shop_item:old_bookshop:reading:00000001"],
                        "start_at": "2026-11-26T11:00:00+08:00",
                        "end_at": "2026-11-26T15:00:00+08:00",
                    },
                    {
                        "template_id": "book_swap",
                        "venue_id": "old_bookshop",
                        "swap_titles": ["雨季潮汐手记"],
                        "start_at": "2026-11-26T11:00:00+08:00",
                        "end_at": "2026-11-26T15:00:00+08:00",
                    },
                ],
            }
            return json.dumps(payload, ensure_ascii=False) + "\n<chalk>雨天翻书配热麦茶</chalk>"

        res_offline = generator.generate_world_content_batch(
            gen_root,
            store_id="cafe",
            llm_proposal_fn=_mock_proposal_with_chalk,
            now_iso="2026-11-26T09:00:00+08:00",
        )
        self.assertTrue(res_offline["ok"], res_offline)
        self.assertEqual(res_offline["llm_calls"], 0)
        self.assertEqual(cb_calls, 0)
        self.assertTrue(res_offline["director_meta"]["routed_offline"])
        self.assertEqual(res_offline["director_meta"]["route_reason"], "SMOKE_KNOB_OFFLINE_ZERO")

        # Switch knob to light_ink -> callback runs once, strips <chalk>, vetoes open-air porch_market!
        director.set_smoke_knob(gen_root, smoke_knob="light_ink", now_iso="2026-11-26T09:05:00+08:00")
        res_ink = generator.generate_world_content_batch(
            gen_root,
            store_id="old_bookshop",
            world_context={"store_id": "old_bookshop", "weather": "rain", "season": "autumn"},
            llm_proposal_fn=_mock_proposal_with_chalk,
            now_iso="2026-11-26T09:10:00+08:00",
        )
        self.assertTrue(res_ink["ok"], res_ink)
        self.assertEqual(res_ink["llm_calls"], 1)
        self.assertEqual(cb_calls, 1)
        self.assertIn("extracted_chalk", res_ink)
        self.assertTrue(res_ink["extracted_chalk"]["accepted"])
        self.assertTrue(res_ink["extracted_chalk"]["rain_smudged"])
        # Weather veto dropped porch_market while keeping indoor book_swap!
        ev_templates = [e["template_id"] for e in res_ink["registered_events"]]
        self.assertNotIn("porch_market", ev_templates)
        self.assertIn("book_swap", ev_templates)
        self.assertEqual(res_ink["director_meta"]["light_ink_remaining"], 4)

        # Exhaust remaining 4 light-ink slots -> next generation seamlessly falls back to offline!
        for _ in range(4):
            director.consume_light_ink_slot(
                gen_root, slot_kind="auto", now_iso="2026-11-26T09:15:00+08:00"
            )
        res_capped = generator.generate_world_content_batch(
            gen_root,
            store_id="bakery_corner",
            llm_proposal_fn=_mock_proposal_with_chalk,
            now_iso="2026-11-26T09:20:00+08:00",
        )
        self.assertTrue(res_capped["ok"], res_capped)
        self.assertEqual(res_capped["llm_calls"], 0)
        self.assertEqual(cb_calls, 1)
        self.assertTrue(res_capped["director_meta"]["routed_offline"])
        self.assertEqual(res_capped["director_meta"]["route_reason"], "DAILY_LIGHT_INK_CAP_REACHED")

    def test_07_file_hygiene_no_bom_pure_lf_no_emoji_no_meat_no_pronouns(self) -> None:
        owned_files = (
            REPO_ROOT / "components" / "world" / "scripts" / "v05_world_director.py",
            REPO_ROOT / "components" / "world" / "scripts" / "world_content_catalog.py",
            REPO_ROOT / "components" / "world" / "scripts" / "world_content_generator.py",
            Path(__file__).resolve(),
        )
        for fpath in owned_files:
            raw = fpath.read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), f"BOM found in {fpath}")
            self.assertNotIn(b"\r", raw, f"CR byte found in {fpath}")
            text = raw.decode("utf-8")
            so_chars = [ch for ch in text if unicodedata.category(ch) == "So"]
            self.assertEqual(so_chars, [], f"unicode.So chars in {fpath}: {so_chars!r}")
            for mw in FORBIDDEN_MEAT_SEAFOOD_WORDS:
                self.assertNotIn(mw, text, f"Forbidden meat/seafood token {mw!r} in {fpath}")
            for pr in FORBIDDEN_PRONOUN_OR_NAME_TOKENS:
                self.assertNotIn(pr, text, f"Forbidden pronoun/name token {pr!r} in {fpath}")


if __name__ == "__main__":
    unittest.main()
