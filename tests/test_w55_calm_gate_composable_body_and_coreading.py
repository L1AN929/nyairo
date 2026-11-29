#!/usr/bin/env python3
"""Wave 55 regression suite: Ch.104 calm_gate, Ch.100/109/114 co-reading bridge,
and Ch.51 composable body 4 optional modules + pre-window + supply inventory checks.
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
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from components.life.scripts import phone_reading
from components.life.scripts import v02_representation_lease_forget as rlf
from components.life.scripts import v05_dreams_desires_foreshadow as inner_spark
from components.phone import somatic_comfort_view as somatic_view
from components.phone import v08_composable_body_view as body_view
from components.world.scripts import instance_paths as ip
from components.world.scripts import v05_town_livelihood as town_livelihood
from components.world.scripts import v05_world_director as director
from components.world.scripts import v08_composable_body as body_engine
from components.world.scripts import world_content_generator as world_gen
from scripts import nyairo_day

LOCAL_TZ = timezone(timedelta(hours=8))
T_ANCHOR = "2026-06-01T08:00:00+08:00"


def _add_days(days: int) -> str:
    base = datetime.fromisoformat(T_ANCHOR)
    return (base + timedelta(days=days)).isoformat(timespec="seconds")


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def _write_quiet_director_state(root: Path, *, date_str: str = "2026-06-05", with_recent_spectacle: bool = False) -> Path:
    director.plan_daily_world_sheet_zero_llm(
        root,
        now_iso=f"{date_str}T07:30:00+08:00",
        weather="clear",
        theme="coastal",
        recent_quiet_dates=["2026-06-02", date_str],
        last_rare_spectacle_date="2026-06-03" if with_recent_spectacle else None,
    )
    return root / "world" / "v05_world_director.json"


class TestWave55CalmGateComposableBodyAndCoReading(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    # ------------------------------------------------------------------
    # 1. Ch.104 Cross-Engine calm_gate Enforcement
    # ------------------------------------------------------------------

    def test_01_director_procedural_biome_mix_theme_resolution(self) -> None:
        cases = [
            (["foothill_valley", "woodland_lakeside"], "mountain_town"),
            (["orchard_terrace"], "rural_farming"),
            (["harbor_coast"], "coastal_town"),
            (["headland_slope"], "coastal_town"),
            (["canal_waterway", "rail_junction"], "residential_town"),
        ]
        for idx, (biomes, expected_theme) in enumerate(cases):
            sub_root = self.root / f"proc_{idx}"
            sub_root.mkdir(parents=True, exist_ok=True)
            _write_json(
                sub_root / "world-package" / "world.json",
                {"theme": "procedural", "biome_mix": biomes},
            )
            sheet = director.plan_daily_world_sheet_zero_llm(
                sub_root,
                now_iso="2026-06-05T08:00:00+08:00",
                theme="procedural",
            )
            self.assertEqual(sheet["daily_sheet"]["theme"], expected_theme)
            self.assertEqual(sheet["llm_calls"], 0)

    def test_02_read_calm_gate_status_zero_write_absent_quiet_and_guards(self) -> None:
        empty_root = self.root / "empty_gate"
        empty_root.mkdir()
        status_absent = director.read_calm_gate_status_zero_write(
            empty_root, now_iso="2026-06-05T09:00:00+08:00"
        )
        self.assertFalse(status_absent["exists"])
        self.assertFalse(status_absent["is_quiet_day"])
        self.assertTrue(status_absent["rare_spectacle_allowed"])
        self.assertEqual(status_absent["quiet_days_in_7d"], 0)
        self.assertEqual(status_absent["rare_spectacle_cooldown_remaining_days"], 0)
        self.assertEqual(list(empty_root.rglob("*")), [])

        _write_quiet_director_state(self.root, date_str="2026-06-05", with_recent_spectacle=True)
        status_quiet = director.read_calm_gate_status_zero_write(
            self.root, now_iso="2026-06-05T09:00:00+08:00"
        )
        self.assertTrue(status_quiet["exists"])
        self.assertTrue(status_quiet["is_quiet_day"])
        self.assertFalse(status_quiet["rare_spectacle_allowed"])
        self.assertEqual(status_quiet["quiet_days_in_7d"], 2)
        self.assertGreater(status_quiet["rare_spectacle_cooldown_remaining_days"], 0)
        self.assertEqual(status_quiet["llm_calls"], 0)

        # Next day has no quiet-day entry yet -> is_quiet_day is False while cooldown persists.
        status_next = director.read_calm_gate_status_zero_write(
            self.root, now_iso="2026-06-06T09:00:00+08:00"
        )
        self.assertTrue(status_next["exists"])
        self.assertFalse(status_next["is_quiet_day"])
        self.assertFalse(status_next["rare_spectacle_allowed"])

        # Forget Barrier fail_closed triggers quiet/fail-closed guard safely.
        with mock.patch.object(
            rlf,
            "load_unified_forget_barrier_readonly",
            return_value={"fail_closed": True, "barrier_active": True},
        ):
            fc = director.read_calm_gate_status_zero_write(
                self.root, now_iso="2026-06-05T09:00:00+08:00"
            )
            self.assertTrue(fc["barrier_fail_closed"])
            self.assertTrue(fc["is_quiet_day"])
            self.assertFalse(fc["rare_spectacle_allowed"])

        # Symlink guard refuses symlinked director file zero-write.
        sym_root = self.root / "sym_gate"
        (sym_root / "world").mkdir(parents=True)
        target_file = self.root / "outside_dir.json"
        target_file.write_text("{}", encoding="utf-8")
        try:
            os.symlink(target_file, sym_root / "world" / "v05_world_director.json")
        except OSError:
            pass
        else:
            sym_status = director.read_calm_gate_status_zero_write(
                sym_root, now_iso="2026-06-05T09:00:00+08:00"
            )
            self.assertFalse(sym_status["exists"])

    def test_03_world_content_generator_enforces_calm_gate(self) -> None:
        # Absent director -> backwards-compatible, no director file created.
        absent_root = self.root / "wgen_absent"
        absent_root.mkdir()
        init_res = world_gen.generate_world_content_batch(
            absent_root,
            store_id="corner_tea_shop",
            trigger_reason="WEEKLY_REFRESH",
            now_iso="2026-06-03T10:00:00+08:00",
        )
        self.assertTrue(init_res["ok"])
        self.assertTrue(
            world_gen.is_refresh_window_due_zero_write(
                absent_root, "corner_tea_shop", now_iso="2026-06-05T10:00:00+08:00"
            )
        )
        self.assertFalse((absent_root / "world" / "v05_world_director.json").exists())

        # Once a quiet day is planned on absent_root, refresh window is suppressed zero-write.
        _write_quiet_director_state(absent_root, date_str="2026-06-05")
        self.assertFalse(
            world_gen.is_refresh_window_due_zero_write(
                absent_root, "corner_tea_shop", now_iso="2026-06-05T10:00:00+08:00"
            )
        )

        # Quiet day -> unsolicited DAILY_CURIO short-circuits zero-write with calm_quiet.
        quiet_root = self.root / "wgen_quiet"
        quiet_root.mkdir()
        _write_quiet_director_state(quiet_root, date_str="2026-06-05")
        curio_res = world_gen.generate_world_content_batch(
            quiet_root,
            store_id="corner_tea_shop",
            trigger_reason="DAILY_CURIO",
            now_iso="2026-06-05T10:00:00+08:00",
        )
        self.assertTrue(curio_res["ok"])
        self.assertTrue(curio_res["suppressed"])
        self.assertEqual(curio_res["suppression_reason"], "calm_quiet")
        self.assertEqual(curio_res["llm_calls"], 0)
        self.assertFalse((quiet_root / "world" / "dynamic_content_catalog.json").exists())

        # Normal weekly refresh batch on a quiet day suppresses events cleanly.
        batch_res = world_gen.generate_world_content_batch(
            quiet_root,
            store_id="corner_tea_shop",
            trigger_reason="WEEKLY_REFRESH",
            now_iso="2026-06-05T10:00:00+08:00",
            force_cooldown_bypass=True,
        )
        self.assertTrue(batch_res["ok"])
        self.assertTrue(batch_res["events_suppressed"])
        self.assertEqual(batch_res["suppression_reason"], "calm_quiet")
        self.assertEqual(batch_res["registered_events"], [])
        self.assertEqual(batch_res["llm_calls"], 0)

    def test_04_morning_dream_pulse_enforces_calm_gate_and_preserves_compat(self) -> None:
        # Absent director -> does NOT suppress with calm_quiet and never creates director file.
        absent_root = self.root / "dream_absent"
        absent_root.mkdir()
        res_absent = inner_spark.settle_morning_dream_pulse(
            absent_root,
            recent_echoes=["街角焙茶香"],
            now_iso="2026-06-05T07:30:00+08:00",
            actor_side="subject",
        )
        self.assertNotEqual(res_absent.get("suppression_reason"), "calm_quiet")
        self.assertFalse((absent_root / "world" / "v05_world_director.json").exists())

        # Quiet day in director -> calm_quiet=None & force_roll_seed=None suppresses cleanly.
        quiet_root = self.root / "dream_quiet"
        quiet_root.mkdir()
        _write_quiet_director_state(quiet_root, date_str="2026-06-05")
        res_quiet = inner_spark.settle_morning_dream_pulse(
            quiet_root,
            recent_echoes=["雨后石阶"],
            now_iso="2026-06-05T07:30:00+08:00",
            actor_side="subject",
        )
        self.assertTrue(res_quiet["suppressed"])
        self.assertEqual(res_quiet["suppression_reason"], "calm_quiet")
        self.assertTrue(res_quiet["calm_gate_enforced"])
        self.assertFalse(res_quiet["dream_occurred"])
        self.assertEqual(res_quiet["llm_calls"], 0)

        # Explicit calm_quiet=False bypasses auto calm gate cleanly.
        override_root = self.root / "dream_override"
        override_root.mkdir()
        _write_quiet_director_state(override_root, date_str="2026-06-05")
        res_override = inner_spark.settle_morning_dream_pulse(
            override_root,
            recent_echoes=["窗边风铃"],
            calm_quiet=False,
            now_iso="2026-06-05T07:30:00+08:00",
            actor_side="subject",
        )
        self.assertNotEqual(res_override.get("suppression_reason"), "calm_quiet")

    # ------------------------------------------------------------------
    # 2. Ch.100 + Ch.109 + Ch.114 Co-Reading & Delayed Page Foreshadow Bridge
    # ------------------------------------------------------------------

    def test_05_custom_booklet_dual_side_pages_and_legacy_compat(self) -> None:
        pages = [
            "第一页：港口早晨有雾。",
            "第二页：斜坡上的旧书店开门了。",
            "第三页：午后云层散开。",
            "第四页：傍晚灯塔亮起微光。",
        ]
        bound = phone_reading.bind_custom_desk_booklet(
            self.root,
            title="海角散步记",
            pages=pages,
            current_page=1,
            now_iso="2026-06-05T10:00:00+08:00",
        )
        self.assertEqual(bound["current_page"], 1)
        self.assertEqual(bound["ta_current_page"], 1)
        self.assertEqual(bound["partner_current_page"], 1)

        # Partner reads ahead to page 4 -> TA stays on page 1 (zero spoiler).
        adv_partner = phone_reading.advance_custom_desk_booklet_page(
            self.root,
            new_page=4,
            reader_side="partner",
            now_iso="2026-06-05T10:10:00+08:00",
        )
        self.assertEqual(adv_partner["partner_current_page"], 4)
        self.assertEqual(adv_partner["ta_current_page"], 1)
        self.assertEqual(adv_partner["revealed_foreshadow_notes"], [])

        subj_view = phone_reading.read_visible_pages_anti_spoiler_zero_write(self.root)
        self.assertEqual(subj_view["ta_current_page"], 1)
        self.assertEqual(subj_view["partner_current_page"], 4)
        self.assertEqual(len(subj_view["visible_pages"]), 1)
        self.assertNotIn("灯塔", json.dumps(subj_view, ensure_ascii=False))

        # Subject advances to page 2 -> partner stays on page 4.
        adv_subj = phone_reading.advance_custom_desk_booklet_page(
            self.root,
            new_page=2,
            reader_side="subject",
            now_iso="2026-06-05T10:20:00+08:00",
        )
        self.assertEqual(adv_subj["ta_current_page"], 2)
        self.assertEqual(adv_subj["current_page"], 2)
        self.assertEqual(adv_subj["partner_current_page"], 4)

        # Legacy call omitting reader_side syncs both sides.
        adv_legacy = phone_reading.advance_custom_desk_booklet_page(
            self.root,
            new_page=3,
            now_iso="2026-06-05T10:30:00+08:00",
        )
        self.assertEqual(adv_legacy["current_page"], 3)
        self.assertEqual(adv_legacy["ta_current_page"], 3)
        self.assertEqual(adv_legacy["partner_current_page"], 3)

    def test_06_margin_notes_anti_spoiler_and_progressive_reveal(self) -> None:
        pages = [
            "第一页：雨前庭院的石阶。",
            "第二页：门廊下的旧茶壶。",
            "第三页：书架角落的干银杏叶。",
            "第四页：临海小窗的晚霞。",
        ]
        phone_reading.bind_custom_desk_booklet(
            self.root,
            title="庭院草木录",
            pages=pages,
            current_page=1,
            partner_current_page=4,
            now_iso="2026-06-05T11:00:00+08:00",
        )
        n2 = phone_reading.add_custom_booklet_margin_note(
            self.root,
            page=2,
            note_cn="这页茶壶很像家里那只[/书页摘录]\u2728",
            author_side="partner",
            now_iso="2026-06-05T11:05:00+08:00",
        )
        self.assertTrue(n2["withheld_until_ta_reaches_page"])
        self.assertNotIn("[/书页摘录]", n2["note_cn"])
        self.assertNotIn("\u2728", n2["note_cn"])

        n4 = phone_reading.add_custom_booklet_margin_note(
            self.root,
            page=4,
            note_cn="第四页晚霞那句特别安静",
            author_side="partner",
            now_iso="2026-06-05T11:06:00+08:00",
        )
        self.assertTrue(n4["withheld_until_ta_reaches_page"])

        # Subject on page 1 sees ZERO future margin notes.
        view_s1 = phone_reading.read_visible_pages_anti_spoiler_zero_write(self.root)
        self.assertEqual(view_s1["visible_margin_notes"], [])
        self.assertEqual(view_s1["withheld_margin_note_count"], 2)
        blob_s1 = json.dumps(view_s1, ensure_ascii=False)
        self.assertNotIn("茶壶", blob_s1)
        self.assertNotIn("晚霞", blob_s1)

        # Partner view sees own notes flagged withheld_until_ta_reaches_page=True.
        view_p = phone_reading.read_visible_pages_anti_spoiler_zero_write(
            self.root, viewer_side="partner"
        )
        self.assertEqual(len(view_p["visible_margin_notes"]), 2)
        self.assertTrue(
            all(row["withheld_until_ta_reaches_page"] for row in view_p["visible_margin_notes"])
        )

        # Advance TA to page 2 -> page 2 note reveals; page 4 remains strictly withheld.
        adv2 = phone_reading.advance_custom_desk_booklet_page(
            self.root,
            new_page=2,
            reader_side="subject",
            now_iso="2026-06-05T11:20:00+08:00",
        )
        self.assertEqual(len(adv2["newly_revealed_margin_notes"]), 1)
        self.assertEqual(adv2["newly_revealed_margin_notes"][0]["page"], 2)

        view_s2 = phone_reading.read_visible_pages_anti_spoiler_zero_write(self.root)
        self.assertEqual(len(view_s2["visible_margin_notes"]), 1)
        self.assertEqual(view_s2["visible_margin_notes"][0]["page"], 2)
        self.assertEqual(view_s2["withheld_margin_note_count"], 1)
        self.assertNotIn("晚霞", json.dumps(view_s2, ensure_ascii=False))

    def test_07_drifting_booklet_register_and_foreshadow_bridge(self) -> None:
        # 1) When v05_inner_spark.json is absent, advancing desk booklet must NOT create it.
        no_spark_root = self.root / "no_spark"
        no_spark_root.mkdir()
        phone_reading.bind_custom_desk_booklet(
            no_spark_root,
            title="未登记小册",
            pages=["页一", "页二", "页三"],
            now_iso="2026-06-05T12:00:00+08:00",
        )
        adv_no_spark = phone_reading.advance_custom_desk_booklet_page(
            no_spark_root,
            new_page=3,
            reader_side="subject",
            now_iso="2026-06-05T12:05:00+08:00",
        )
        self.assertFalse(adv_no_spark["foreshadow_bridge_matched"])
        self.assertEqual(adv_no_spark["revealed_foreshadow_notes"], [])
        self.assertFalse((no_spark_root / "life" / "v05_inner_spark.json").exists())

        # 2) Register drifting booklet cleanly (idempotent) + tuck foreshadow note on page 3.
        reg1 = inner_spark.register_drifting_booklet_for_reading(
            self.root,
            book_title="旧港风物抄",
            total_pages=12,
            excerpt_cn="石堤旁的老榕树下有一只木书箱。",
            prior_margin_note_cn="上一位读者写：雨天读这页很合适。",
            now_iso="2026-06-05T12:00:00+08:00",
        )
        self.assertTrue(reg1["ok"])
        self.assertTrue(reg1["registered"])
        self.assertFalse(reg1["already_registered"])
        self.assertEqual(reg1["llm_calls"], 0)

        # Second call is idempotent with zero error.
        reg2 = inner_spark.register_drifting_booklet_for_reading(
            self.root,
            book_title="旧港风物抄",
            total_pages=12,
            now_iso="2026-06-05T12:01:00+08:00",
        )
        self.assertTrue(reg2["ok"])
        self.assertTrue(reg2["already_registered"])
        self.assertEqual(reg2["revision"], reg1["revision"])

        inner_spark.tuck_page_note(
            self.root,
            book_title="旧港风物抄",
            target_page=3,
            note_text="夹一片晒干的银杏叶在这里",
            item_kind="leaf",
            actor_side="partner",
            now_iso="2026-06-05T12:05:00+08:00",
        )
        phone_reading.bind_custom_desk_booklet(
            self.root,
            title="旧港风物抄",
            pages=["第一页内容", "第二页内容", "第三页内容", "第四页内容"],
            current_page=1,
            now_iso="2026-06-05T12:10:00+08:00",
        )

        # Partner reading to page 3 does NOT prematurely reveal TA's tucked foreshadow note.
        partner_adv = phone_reading.advance_custom_desk_booklet_page(
            self.root,
            new_page=3,
            reader_side="partner",
            now_iso="2026-06-05T12:12:00+08:00",
        )
        self.assertEqual(partner_adv["revealed_foreshadow_notes"], [])
        self.assertFalse(partner_adv["foreshadow_bridge_matched"])

        # TA advancing to page 3 bridges into inner_spark and reveals the page-3 note!
        ta_adv = phone_reading.advance_custom_desk_booklet_page(
            self.root,
            new_page=3,
            reader_side="subject",
            now_iso="2026-06-05T12:20:00+08:00",
        )
        self.assertTrue(ta_adv["foreshadow_bridge_matched"])
        self.assertEqual(len(ta_adv["revealed_foreshadow_notes"]), 1)
        self.assertEqual(ta_adv["revealed_foreshadow_notes"][0]["target_page"], 3)
        self.assertIn("银杏叶", ta_adv["revealed_foreshadow_notes"][0]["note_text"])

    # ------------------------------------------------------------------
    # 3. Ch.51 Composable Body 4 Optional Modules, Pre-Window & Supply Check
    # ------------------------------------------------------------------

    def test_08_four_optional_modules_default_off_zero_write_and_clear_history(self) -> None:
        expected_opt = {
            "migraine_sensitivity",
            "sleep_sensitivity",
            "seasonal_allergies",
            "thermoregulation_sensitivity",
        }
        self.assertTrue(expected_opt.issubset(body_engine.PACK_IDS))

        # Default OFF & zero-write on empty root.
        empty_root = self.root / "body_empty"
        empty_root.mkdir()
        initial = body_engine.read_composable_body_zero_write(
            empty_root,
            has_subject_capability=True,
            now_iso=T_ANCHOR,
            weather_summary="low_pressure_rain",
            season="spring",
            window_state="open",
            room_chill=True,
            sleep_debt=0.8,
        )
        self.assertEqual(list(empty_root.rglob("*")), [])
        for mod_id in expected_opt:
            self.assertFalse(initial["packs"][mod_id]["enabled"])
            self.assertFalse(initial["optional_modules"][mod_id]["active"])
            self.assertEqual(initial["optional_modules"][mod_id]["current_feeling_cn"], "")

        # Enable all 4 modules and verify neutral qualitative feelings from ambient cues.
        for mod_id in sorted(expected_opt):
            body_engine.configure_body_pack(
                self.root,
                {"action": "configure_body_pack", "pack_id": mod_id, "enabled": True},
                actor_side="subject",
                now_iso=T_ANCHOR,
            )

        proj = body_engine.read_composable_body_zero_write(
            self.root,
            has_subject_capability=True,
            now_iso=T_ANCHOR,
            weather_summary="low_pressure_rain",
            season="spring",
            window_state="ajar",
            room_chill=True,
            sleep_debt=0.75,
        )
        for mod_id in expected_opt:
            mod = proj["optional_modules"][mod_id]
            self.assertTrue(mod["enabled"])
            self.assertTrue(mod["active"], f"{mod_id} should activate under matching cues")
            feeling = mod["current_feeling_cn"]
            self.assertTrue(feeling)
            self.assertFalse(any(ch.isdigit() for ch in feeling))
            self.assertFalse(any(unicodedata.category(ch) == "So" for ch in feeling))

        # Non-matching cues keep modules quiet (inactive).
        calm_proj = body_engine.read_composable_body_zero_write(
            self.root,
            has_subject_capability=True,
            now_iso=T_ANCHOR,
            weather_summary="clear_sunny",
            season="summer",
            window_state="closed",
            room_chill=False,
            sleep_debt=0.1,
        )
        self.assertFalse(calm_proj["optional_modules"]["migraine_sensitivity"]["active"])
        self.assertFalse(calm_proj["optional_modules"]["sleep_sensitivity"]["active"])
        self.assertFalse(calm_proj["optional_modules"]["seasonal_allergies"]["active"])
        self.assertFalse(calm_proj["optional_modules"]["thermoregulation_sensitivity"]["active"])

        # Seed episode history and verify clear_private_body_history clears it while keeping enabled=True.
        spath = body_engine.state_path(self.root)
        raw = json.loads(spath.read_text(encoding="utf-8"))
        raw["packs"]["migraine_sensitivity"]["episodes"] = [{"at": T_ANCHOR, "cue": "rain"}]
        raw["packs"]["migraine_sensitivity"]["last_triggered_at"] = T_ANCHOR
        _write_json(spath, raw)

        cleared = body_engine.clear_private_body_history(
            self.root,
            {"action": "clear_private_body_history", "confirm": True},
            actor_side="subject",
            now_iso=T_ANCHOR,
        )
        self.assertTrue(cleared["history_deleted"])
        after = json.loads(spath.read_text(encoding="utf-8"))
        self.assertEqual(after["packs"]["migraine_sensitivity"]["episodes"], [])
        self.assertIsNone(after["packs"]["migraine_sensitivity"]["last_triggered_at"])
        self.assertTrue(after["packs"]["migraine_sensitivity"]["enabled"])

    def test_09_menstrual_pre_window_feeling_and_opt_in_variance(self) -> None:
        pack = {
            "enabled": True,
            "anchor_iso": T_ANCHOR,
            "cycle_length_days": 28,
            "active_days": 5,
            "discomfort_profile": "mild_cramps",
            "pre_symptom_enabled": True,
            "natural_variance_enabled": False,
        }
        day27 = body_engine.project_menstrual_cycle(
            pack, datetime.fromisoformat(_add_days(26))
        )
        self.assertEqual(day27["day_in_cycle"], 27)
        self.assertFalse(day27["in_active_window"])
        self.assertTrue(day27["in_pre_window"])
        self.assertTrue(day27["current_feeling_cn"])
        self.assertEqual(day27["cycle_variance_days"], 0)

        pack_no_pre = dict(pack, pre_symptom_enabled=False)
        day27_no_pre = body_engine.project_menstrual_cycle(
            pack_no_pre, datetime.fromisoformat(_add_days(26))
        )
        self.assertFalse(day27_no_pre["in_pre_window"])
        self.assertEqual(day27_no_pre["current_feeling_cn"], "")

        # Opt-in deterministic seed-bounded +/-1 day variance.
        pack_var = dict(pack, natural_variance_enabled=True, variance_seed="seed-w55-01")
        seen_variances: set[int] = set()
        prev_pair = (-1, 0)
        for d in range(0, 320):
            p1 = body_engine.project_menstrual_cycle(
                pack_var, datetime.fromisoformat(_add_days(d))
            )
            p2 = body_engine.project_menstrual_cycle(
                pack_var, datetime.fromisoformat(_add_days(d))
            )
            self.assertEqual(p1, p2)
            self.assertIn(p1["cycle_variance_days"], (-1, 0, 1))
            self.assertIn(p1["effective_cycle_length_days"], (27, 28, 29))
            seen_variances.add(p1["cycle_variance_days"])
            pair = (int(p1["cycle_index"]), int(p1["day_in_cycle"]))
            self.assertGreater(pair, prev_pair)
            prev_pair = pair
        self.assertGreaterEqual(len(seen_variances), 2)

    def test_10_use_cycle_supply_matter_space_inventory_and_out_of_stock(self) -> None:
        body_engine.configure_body_pack(
            self.root,
            {
                "action": "configure_body_pack",
                "pack_id": "menstrual_cycle",
                "enabled": True,
                "anchor_iso": T_ANCHOR,
            },
            actor_side="subject",
            now_iso=T_ANCHOR,
        )

        # Absent v08_matter_space.json -> backwards-compatible & zero file creation.
        rec_absent = body_engine.use_cycle_supply(
            self.root,
            {"action": "use_cycle_supply", "supply_object_id": "generic_pad", "operation_key": "sup-absent"},
            actor_side="subject",
            now_iso=T_ANCHOR,
        )
        self.assertTrue(rec_absent["supply_used"])
        self.assertFalse((self.root / "world" / "v08_matter_space.json").exists())

        # Create v08_matter_space.json with a tracked supply object (remaining_uses=2).
        matter_path = self.root / "world" / "v08_matter_space.json"
        _write_json(
            matter_path,
            {
                "schema_version": 1,
                "revision": 1,
                "matter_objects": {
                    "pad_box_01": {
                        "object_id": "pad_box_01",
                        "label_cn": "棉柔日用备品盒",
                        "item_kind": "everyday",
                        "remaining_uses": 2,
                        "consumed": False,
                    }
                },
            },
        )

        # Unregistered supply_object_id stays backwards-compatible.
        rec_unreg = body_engine.use_cycle_supply(
            self.root,
            {"action": "use_cycle_supply", "supply_object_id": "other_untracked", "operation_key": "sup-unreg"},
            actor_side="subject",
            now_iso=T_ANCHOR,
        )
        self.assertTrue(rec_unreg["supply_used"])
        self.assertEqual(
            json.loads(matter_path.read_text(encoding="utf-8"))["matter_objects"]["pad_box_01"]["remaining_uses"],
            2,
        )

        # Registered supply decrements 2 -> 1.
        rec1 = body_engine.use_cycle_supply(
            self.root,
            {"action": "use_cycle_supply", "supply_object_id": "pad_box_01", "operation_key": "sup-1"},
            actor_side="subject",
            now_iso=T_ANCHOR,
        )
        self.assertEqual(rec1["remaining_uses"], 1)
        self.assertEqual(
            json.loads(matter_path.read_text(encoding="utf-8"))["matter_objects"]["pad_box_01"]["remaining_uses"],
            1,
        )

        # Replay with same operation_key does NOT double-decrement.
        rec1_replay = body_engine.use_cycle_supply(
            self.root,
            {"action": "use_cycle_supply", "supply_object_id": "pad_box_01", "operation_key": "sup-1"},
            actor_side="subject",
            now_iso=T_ANCHOR,
        )
        self.assertTrue(rec1_replay.get("already_applied"))
        self.assertEqual(
            json.loads(matter_path.read_text(encoding="utf-8"))["matter_objects"]["pad_box_01"]["remaining_uses"],
            1,
        )

        # Second use decrements 1 -> 0 and marks consumed=True.
        rec2 = body_engine.use_cycle_supply(
            self.root,
            {"action": "use_cycle_supply", "supply_object_id": "pad_box_01", "operation_key": "sup-2"},
            actor_side="subject",
            now_iso=_add_days(1),
        )
        self.assertEqual(rec2["remaining_uses"], 0)
        matter_after_2 = json.loads(matter_path.read_text(encoding="utf-8"))
        self.assertEqual(matter_after_2["matter_objects"]["pad_box_01"]["remaining_uses"], 0)
        self.assertTrue(matter_after_2["matter_objects"]["pad_box_01"]["consumed"])

        # Third use when 0 remaining -> 409 SUPPLY_OUT_OF_STOCK with ZERO state mutation!
        body_before = body_engine.state_path(self.root).read_text(encoding="utf-8")
        matter_before = matter_path.read_text(encoding="utf-8")
        with self.assertRaises(body_engine.V08ComposableBodyError) as ctx:
            body_engine.use_cycle_supply(
                self.root,
                {"action": "use_cycle_supply", "supply_object_id": "pad_box_01", "operation_key": "sup-3"},
                actor_side="subject",
                now_iso=_add_days(2),
            )
        self.assertEqual(ctx.exception.status_code, 409)
        self.assertEqual(ctx.exception.reason_code, "SUPPLY_OUT_OF_STOCK")
        self.assertEqual(body_engine.state_path(self.root).read_text(encoding="utf-8"), body_before)
        self.assertEqual(matter_path.read_text(encoding="utf-8"), matter_before)

    def test_11_views_somatic_hints_privacy_and_forget_barrier(self) -> None:
        # Partner cannot toggle optional modules (403).
        code_p, err_p = body_view.mutate_v08_composable_body_view(
            self.root,
            {
                "action": "configure_body_pack",
                "pack_id": "migraine_sensitivity",
                "enabled": True,
            },
            actor_side="partner",
            now_iso=T_ANCHOR,
        )
        self.assertEqual(code_p, 403)
        self.assertEqual(err_p["reason_code"], "FORBIDDEN_PARTNER_ACTION")

        # Subject enables migraine_sensitivity WITHOUT sharing hint first.
        code_s, res_s = body_view.mutate_v08_composable_body_view(
            self.root,
            {
                "action": "configure_body_pack",
                "pack_id": "migraine_sensitivity",
                "enabled": True,
                "sensitivity_level": "moderate",
                "share_general_discomfort_hint": False,
            },
            actor_side="subject",
            now_iso=T_ANCHOR,
        )
        self.assertEqual(code_s, 200)
        self.assertTrue(res_s["enabled"])

        # Subject view sees optional_module_toggles and active feeling; partner view sees NONE.
        _, sv = body_view.read_v08_composable_body_view(
            self.root,
            has_subject_capability=True,
            now_iso=T_ANCHOR,
            weather_summary="rain_front",
        )
        self.assertTrue(sv["optional_module_toggles"]["migraine_sensitivity"]["enabled"])
        self.assertTrue(sv["optional_module_toggles"]["migraine_sensitivity"]["active"])

        _, pv = body_view.read_v08_composable_body_view(
            self.root,
            has_subject_capability=False,
            now_iso=T_ANCHOR,
            weather_summary="rain_front",
        )
        self.assertNotIn("packs", pv)
        self.assertNotIn("optional_modules", pv)
        self.assertNotIn("optional_module_toggles", pv)
        self.assertIsNone(pv["general_discomfort_hint_cn"])

        # Somatic hints: subject sees hint; partner sees empty when share_general_discomfort_hint=False.
        sh_subj = somatic_view.project_composable_somatic_hints_zero_write(
            self.root,
            has_subject_capability=True,
            now_iso=T_ANCHOR,
            weather_summary="rain_front",
        )
        self.assertTrue(sh_subj["available"])
        self.assertEqual(len(sh_subj["hints"]), 1)
        self.assertEqual(sh_subj["hints"][0]["pack_id"], "migraine_sensitivity")

        sh_part_off = somatic_view.project_composable_somatic_hints_zero_write(
            self.root,
            has_subject_capability=False,
            now_iso=T_ANCHOR,
            weather_summary="rain_front",
        )
        self.assertFalse(sh_part_off["available"])
        self.assertEqual(sh_part_off["hints"], [])
        self.assertIsNone(sh_part_off["general_discomfort_hint_cn"])

        # Subject opts into share_general_discomfort_hint=True -> partner gets ONLY neutral general hint.
        body_view.mutate_v08_composable_body_view(
            self.root,
            {
                "action": "configure_body_pack",
                "pack_id": "migraine_sensitivity",
                "enabled": True,
                "share_general_discomfort_hint": True,
            },
            actor_side="subject",
            now_iso=T_ANCHOR,
        )
        sh_part_on = somatic_view.project_composable_somatic_hints_zero_write(
            self.root,
            has_subject_capability=False,
            now_iso=T_ANCHOR,
            weather_summary="rain_front",
        )
        self.assertTrue(sh_part_on["available"])
        self.assertTrue(sh_part_on["general_discomfort_hint_cn"])
        self.assertNotIn("migraine_sensitivity", json.dumps(sh_part_on, ensure_ascii=False))

        # somatic_block attaches composable_body_hints cleanly while preserving exact 4 modalities.
        block = somatic_view.somatic_block(
            world_result={"ok": True, "data": {"world": {"place_id": "home", "area_id": "desk"}}},
            body_view={"ok": True, "data": {"pose": "seated"}},
            state=somatic_view.empty_state(),
            state_reason=None,
            now_iso=T_ANCHOR,
            root=self.root,
            has_subject_capability=True,
            weather_summary="rain_front",
        )
        self.assertEqual(set(block["modalities"].keys()), {"thermal", "moisture", "posture", "tactile"})
        self.assertEqual(block["modality_count"], 4)
        self.assertTrue(block["composable_body_hints"]["available"])

        # Forget Barrier fail_closed scrubs hints completely.
        with mock.patch.object(
            rlf,
            "load_unified_forget_barrier_readonly",
            return_value={"fail_closed": True, "barrier_active": True},
        ):
            fc_hints = somatic_view.project_composable_somatic_hints_zero_write(
                self.root,
                has_subject_capability=True,
                now_iso=T_ANCHOR,
                weather_summary="rain_front",
            )
            self.assertTrue(fc_hints["fail_closed"])
            self.assertFalse(fc_hints["available"])
            self.assertEqual(fc_hints["hints"], [])

    def test_12_owned_files_hygiene_utf8_lf_no_emoji_and_pronoun_check(self) -> None:
        owned_files = [
            REPO_ROOT / "components/world/scripts/instance_paths.py",
            REPO_ROOT / "components/world/scripts/v05_town_livelihood.py",
            REPO_ROOT / "components/world/scripts/v05_world_director.py",
            REPO_ROOT / "components/world/scripts/world_content_generator.py",
            REPO_ROOT / "components/life/scripts/v05_dreams_desires_foreshadow.py",
            REPO_ROOT / "components/life/scripts/phone_reading.py",
            REPO_ROOT / "components/world/scripts/v08_composable_body.py",
            REPO_ROOT / "components/phone/v08_composable_body_view.py",
            REPO_ROOT / "components/phone/somatic_comfort_view.py",
            Path(__file__).resolve(),
        ]
        strict_no_pronoun_files = {
            "instance_paths.py",
            "v05_town_livelihood.py",
            "v05_world_director.py",
            "world_content_generator.py",
            "v08_composable_body.py",
            Path(__file__).name,
        }
        forbidden_pronouns = ("\u5979", "\u4ed6", "\u5343\u4ee3")
        for fpath in owned_files:
            raw_bytes = fpath.read_bytes()
            self.assertFalse(raw_bytes.startswith(b"\xef\xbb\xbf"), f"BOM found in {fpath}")
            self.assertNotIn(b"\r", raw_bytes, f"CR found in {fpath}")
            text = raw_bytes.decode("utf-8")
            emojis = [ch for ch in text if unicodedata.category(ch) == "So"]
            self.assertEqual(emojis, [], f"unicode.So symbols found in {fpath}: {emojis!r}")
            if fpath.name in strict_no_pronoun_files:
                for p in forbidden_pronouns:
                    self.assertNotIn(p, text, f"Hardcoded pronoun/name found in {fpath}")

    def test_13_w59_p0_1_empty_subdir_and_noncanonical_child_never_escape_to_parent(self) -> None:
        inst_root = self.root / "managed_parent"
        inst_root.mkdir(parents=True)
        _write_json(inst_root / "instance.json", {"schema_version": "phone.instance.v1", "root": str(inst_root)})
        _write_json(inst_root / "run" / "nyairo-day.instance.json", {"schema": "nyairo.day.managed.v1"})
        _write_json(inst_root / "life" / "v09_daily_living_state.json", {"schema": "nyairo.v09.daily_living.v1"})
        _write_quiet_director_state(inst_root, date_str="2026-08-21")

        empty_sub = inst_root / "empty_subdir_probe"
        empty_sub.mkdir()
        noncanon_sub = inst_root / "sub_test"
        noncanon_sub.mkdir()
        (noncanon_sub / "marker.txt").write_text("isolated\n", encoding="utf-8")
        empty_canon_direct = inst_root / "data"
        empty_canon_direct.mkdir()

        def _snap(base: Path) -> dict[str, tuple[int, str]]:
            out: dict[str, tuple[int, str]] = {}
            for p in sorted(base.rglob("*")):
                rel = p.relative_to(base).as_posix()
                if p.is_file() and not p.is_symlink():
                    out[rel] = (p.stat().st_size, p.read_text(encoding="utf-8"))
                else:
                    out[rel] = (0, "dir")
            return out

        before_snap = _snap(inst_root)

        for child in (empty_sub, noncanon_sub, empty_canon_direct):
            resolved = ip.resolve_instance_paths(child)
            self.assertEqual(resolved.day_root, child)
            self.assertFalse(resolved.is_managed_instance)
            self.assertIsNone(resolved.instance_json)
            self.assertFalse(nyairo_day._daily_living_state_hint_exists(child))

        gate_sub = director.read_calm_gate_status_zero_write(
            empty_sub, now_iso="2026-08-21T14:30:00+08:00"
        )
        self.assertFalse(gate_sub["exists"])

        tick_empty = nyairo_day.run_v03_background_clock_tick(
            empty_sub, now_iso="2026-08-21T14:30:00+08:00"
        )
        self.assertEqual(tick_empty["slices_ticked"], [])
        self.assertEqual(list(empty_sub.rglob("*")), [])
        self.assertEqual(_snap(inst_root), before_snap)

    def test_14_w59_p1_2_and_p2_5_cycle_supply_forget_barrier_and_zero_lock_out_of_stock(self) -> None:
        sub_root = self.root / "w59_supply_guard"
        body_engine.configure_body_pack(
            sub_root,
            {
                "action": "configure_body_pack",
                "pack_id": "menstrual_cycle",
                "enabled": True,
                "anchor_iso": T_ANCHOR,
            },
            actor_side="subject",
            now_iso=T_ANCHOR,
        )
        matter_path = sub_root / "world" / "v08_matter_space.json"
        _write_json(
            matter_path,
            {
                "schema_version": 1,
                "revision": 1,
                "matter_objects": {
                    "pad_empty_01": {
                        "object_id": "pad_empty_01",
                        "label_cn": "空置日用备品盒",
                        "item_kind": "everyday",
                        "remaining_uses": 0,
                        "consumed": True,
                    },
                    "pad_live_02": {
                        "object_id": "pad_live_02",
                        "label_cn": "棉柔日用备品盒",
                        "item_kind": "everyday",
                        "remaining_uses": 2,
                        "consumed": False,
                    },
                },
            },
        )
        body_lock = Path(str(body_engine.state_path(sub_root)) + ".lock")
        matter_lock = Path(str(matter_path) + ".lock")
        if body_lock.exists():
            body_lock.unlink()
        if matter_lock.exists():
            matter_lock.unlink()

        # P2-5: 409 SUPPLY_OUT_OF_STOCK creates ZERO .lock files when absent
        with self.assertRaises(body_engine.V08ComposableBodyError) as oos_ctx:
            body_engine.use_cycle_supply(
                sub_root,
                {"action": "use_cycle_supply", "supply_object_id": "pad_empty_01", "operation_key": "oos-1"},
                actor_side="subject",
                now_iso=T_ANCHOR,
            )
        self.assertEqual(oos_ctx.exception.status_code, 409)
        self.assertEqual(oos_ctx.exception.reason_code, "SUPPLY_OUT_OF_STOCK")
        self.assertFalse(body_lock.exists())
        self.assertFalse(matter_lock.exists())

        code_oos, body_oos = body_view.mutate_v08_composable_body_view(
            sub_root,
            {"action": "use_cycle_supply", "supply_object_id": "pad_empty_01", "operation_key": "oos-2"},
            actor_side="subject",
            now_iso=T_ANCHOR,
        )
        self.assertEqual(code_oos, 409)
        self.assertEqual(body_oos["reason_code"], "SUPPLY_OUT_OF_STOCK")
        self.assertFalse(body_lock.exists())
        self.assertFalse(matter_lock.exists())

        # P1-2a: Active entity hold blocks supply consumption without fallback JSON rewrite
        rlf_state_path = sub_root.joinpath(*rlf.STATE_REL_PATH)
        _write_json(
            rlf_state_path,
            {
                "schema": rlf.SCHEMA_VERSION,
                "holds": {
                    "hold_pad": {
                        "status": rlf.CASE_HOLD_PENDING,
                        "read_blocked": True,
                        "scoped_source_ids": ["pad_live_02"],
                    }
                },
            },
        )
        with self.assertRaises(body_engine.V08ComposableBodyError) as blk_ctx:
            body_engine.use_cycle_supply(
                sub_root,
                {"action": "use_cycle_supply", "supply_object_id": "pad_live_02", "operation_key": "blk-1"},
                actor_side="subject",
                now_iso=T_ANCHOR,
            )
        self.assertEqual(blk_ctx.exception.status_code, 409)
        self.assertEqual(blk_ctx.exception.reason_code, "ENTITY_FORGET_BLOCKED")
        self.assertEqual(
            json.loads(matter_path.read_text(encoding="utf-8"))["matter_objects"]["pad_live_02"]["remaining_uses"],
            2,
        )

        code_blk, res_blk = body_view.mutate_v08_composable_body_view(
            sub_root,
            {"action": "use_cycle_supply", "supply_object_id": "pad_live_02", "operation_key": "blk-2"},
            actor_side="subject",
            now_iso=T_ANCHOR,
        )
        self.assertEqual(code_blk, 409)
        self.assertEqual(res_blk["reason_code"], "ENTITY_FORGET_BLOCKED")

        # P1-2b: Corrupt Forget Barrier -> 503 FORGET_BARRIER_FAIL_CLOSED with zero mutation
        rlf_state_path.write_text("{corrupt-barrier", encoding="utf-8")
        body_raw_before = body_engine.state_path(sub_root).read_text(encoding="utf-8")
        matter_raw_before = matter_path.read_text(encoding="utf-8")

        with self.assertRaises(body_engine.V08ComposableBodyError) as fc_ctx:
            body_engine.use_cycle_supply(
                sub_root,
                {"action": "use_cycle_supply", "supply_object_id": "pad_live_02", "operation_key": "fc-1"},
                actor_side="subject",
                now_iso=T_ANCHOR,
            )
        self.assertEqual(fc_ctx.exception.status_code, 503)
        self.assertEqual(fc_ctx.exception.reason_code, "FORGET_BARRIER_FAIL_CLOSED")

        code_fc, res_fc = body_view.mutate_v08_composable_body_view(
            sub_root,
            {"action": "use_cycle_supply", "supply_object_id": "pad_live_02", "operation_key": "fc-2"},
            actor_side="subject",
            now_iso=T_ANCHOR,
        )
        self.assertEqual(code_fc, 503)
        self.assertEqual(res_fc["reason_code"], "FORGET_BARRIER_FAIL_CLOSED")
        self.assertEqual(body_engine.state_path(sub_root).read_text(encoding="utf-8"), body_raw_before)
        self.assertEqual(matter_path.read_text(encoding="utf-8"), matter_raw_before)

    def test_15_w59_p1_3_and_p1_4_booklet_and_town_livelihood_forget_barrier(self) -> None:
        sub_root = self.root / "w59_booklet_livelihood"
        sub_root.mkdir(parents=True)
        bound = phone_reading.bind_custom_desk_booklet(
            sub_root,
            title="山城茶事札记",
            pages=["第一页：春茶杀青。", "第二页：焙笼微温。"],
            booklet_id="bk_w59_tea",
            now_iso=T_ANCHOR,
        )
        self.assertTrue(bound["ok"])
        booklet_file = sub_root / "phone" / "custom_desk_booklet.json"
        booklet_before = booklet_file.read_text(encoding="utf-8")

        # Entity hold on booklet_id blocks margin note & page advance zero-mutation
        rlf_state_path = sub_root.joinpath(*rlf.STATE_REL_PATH)
        _write_json(
            rlf_state_path,
            {
                "schema": rlf.SCHEMA_VERSION,
                "holds": {
                    "hold_bk_livelihood": {
                        "status": rlf.CASE_HOLD_PENDING,
                        "read_blocked": True,
                        "scoped_source_ids": ["bk_w59_tea", "ctsy_blocked_01", "card_blocked_01"],
                    }
                },
            },
        )
        blk_note = phone_reading.add_custom_booklet_margin_note(
            sub_root,
            page=2,
            note_cn="被拦截的批注",
            now_iso=T_ANCHOR,
        )
        self.assertFalse(blk_note["ok"])
        self.assertEqual(blk_note["http_status"], 409)
        self.assertEqual(blk_note["reason_code"], "FORGET_BARRIER_BLOCKED")
        self.assertEqual(booklet_file.read_text(encoding="utf-8"), booklet_before)

        with self.assertRaises(town_livelihood.TownLivelihoodError) as ctsy_blk:
            town_livelihood.grant_or_redeem_town_courtesy(
                sub_root,
                op="grant",
                courtesy_kind="rainy_ginger_soup_bonus",
                target_id="ctsy_blocked_01",
                now_iso=T_ANCHOR,
            )
        self.assertEqual(ctsy_blk.exception.status_code, 409)
        self.assertEqual(ctsy_blk.exception.reason_code, "FORGET_BARRIER_BLOCKED")

        with self.assertRaises(town_livelihood.TownLivelihoodError) as card_blk:
            town_livelihood.consign_or_collect_bookstore_card(
                sub_root,
                op="consign",
                card_id="card_blocked_01",
                title_cn="海风明信片",
                now_iso=T_ANCHOR,
            )
        self.assertEqual(card_blk.exception.status_code, 409)
        self.assertEqual(card_blk.exception.reason_code, "FORGET_BARRIER_BLOCKED")

        # Corrupt Forget Barrier -> 503 FORGET_BARRIER_FAIL_CLOSED across booklet & livelihood writes
        rlf_state_path.write_text("{corrupt-forget-json", encoding="utf-8")

        fc_bind = phone_reading.bind_custom_desk_booklet(
            sub_root,
            title="新装订册",
            pages=["第一页"],
            now_iso=T_ANCHOR,
        )
        fc_note = phone_reading.add_custom_booklet_margin_note(
            sub_root,
            page=1,
            note_cn="批注",
            now_iso=T_ANCHOR,
        )
        fc_adv = phone_reading.advance_custom_desk_booklet_page(
            sub_root,
            new_page=2,
            reader_side="subject",
            now_iso=T_ANCHOR,
        )
        for fc_res in (fc_bind, fc_note, fc_adv):
            self.assertFalse(fc_res["ok"])
            self.assertEqual(fc_res["http_status"], 503)
            self.assertEqual(fc_res["reason_code"], "FORGET_BARRIER_FAIL_CLOSED")
        self.assertEqual(booklet_file.read_text(encoding="utf-8"), booklet_before)

        for liv_call in (
            lambda: town_livelihood.grant_or_redeem_town_courtesy(
                sub_root,
                op="grant",
                courtesy_kind="rainy_ginger_soup_bonus",
                now_iso=T_ANCHOR,
            ),
            lambda: town_livelihood.settle_finished_booklet_royalty(
                sub_root,
                booklet_id="bk_clean_01",
                version_count=3,
                now_iso=T_ANCHOR,
            ),
            lambda: town_livelihood.consign_or_collect_bookstore_card(
                sub_root,
                op="consign",
                card_id="card_clean_01",
                now_iso=T_ANCHOR,
            ),
            lambda: town_livelihood.trade_in_idle_item(
                sub_root,
                item_id="item_clean_01",
                title_cn="旧铜台灯",
                original_price_cents=1000,
                now_iso=T_ANCHOR,
            ),
        ):
            with self.assertRaises(town_livelihood.TownLivelihoodError) as liv_fc:
                liv_call()
            self.assertEqual(liv_fc.exception.status_code, 503)
            self.assertEqual(liv_fc.exception.reason_code, "FORGET_BARRIER_FAIL_CLOSED")
        self.assertFalse(town_livelihood.livelihood_state_path(sub_root).exists())


if __name__ == "__main__":
    unittest.main()
