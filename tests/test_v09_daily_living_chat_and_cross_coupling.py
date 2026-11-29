#!/usr/bin/env python3
"""Tests for v0.9 Wave 2 daily-living chat tool, enriched context, extractor & cross-coupling.

Zero LLM calls (``llm_calls == 0``), strictly isolated temp roots, pure LF,
UTF-8 no BOM, zero ``unicode.So`` symbols and zero forbidden pronouns.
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
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
for _entry in (
    str(REPO_ROOT),
    str(REPO_ROOT / "chiyo_bundle"),
    str(REPO_ROOT / "components"),
    str(REPO_ROOT / "components" / "life" / "scripts"),
    str(REPO_ROOT / "components" / "world" / "scripts"),
    str(REPO_ROOT / "components" / "phone"),
):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

from chiyo_bundle import lived_context_bridge as lcb  # noqa: E402
from chiyo_bundle import phone_tool  # noqa: E402
from components.life.scripts import v09_chat_turn_extractor as extractor  # noqa: E402
from components.life.scripts import v09_daily_living_routine as routine  # noqa: E402
from components.life.scripts import proactive_outreach_producer as outreach  # noqa: E402
from components.phone import adult_intimacy_view as aiv  # noqa: E402
from components.phone import autonomy_rhythm_view as arv  # noqa: E402

TZ_BJT = timezone(timedelta(hours=8))


def _iso(hhmm: str, day: str = "2026-11-23") -> str:
    return f"{day}T{hhmm}:00+08:00"


def _sample_world(
    *,
    place_id: str = "home",
    place_label: str = "家",
    area_id: str = "bedroom",
    home: bool = True,
) -> dict[str, Any]:
    return {
        "ok": True,
        "status": "applied",
        "data": {
            "location": {
                "status": "available",
                "place_id": place_id,
                "label": place_label,
                "area_id": area_id,
                "home": home,
            },
            "world": {
                "local_time": "2026-11-23T14:00:00+08:00",
                "local_date": "2026-11-23",
                "revision": 2,
            },
            "travel": {"status": "idle"},
        },
    }


def _sample_body() -> dict[str, Any]:
    return {
        "ok": True,
        "status": "available",
        "data": {
            "pose": "seated",
            "recovery": {"state": "idle", "mode": None},
            "signals": [],
            "needs": {"hunger": "none", "thirst": "none", "toilet": "none"},
        },
    }


def _sample_desk() -> dict[str, Any]:
    return {
        "ok": True,
        "status": "ok",
        "data": {
            "door_sign": "AT_HOME_OPEN",
            "interruptibility": {"value": "OPEN"},
            "desk": {
                "reading": {"available": False},
                "current_work": {"available": False},
                "bound_work": {"available": False},
            },
        },
    }


def _open_ready_intimacy_env(root: Path, now_dt: datetime) -> None:
    aiv.apply_adult_intimacy_action(
        root,
        {
            "action": "configure_adult_gate",
            "adult_confirmed": True,
            "life_stage": "working_adult",
            "attested_by": "deployer",
            "feature_enabled": True,
            "deploy_tier_cap": "EXPLICIT",
            "solo_enabled": False,
        },
        now=now_dt,
    )
    aiv.apply_adult_intimacy_action(
        root,
        {"action": "configure_body_profile", "preset": "neutral"},
        now=now_dt,
    )
    aiv.apply_adult_intimacy_action(
        root,
        {
            "action": "confirm_preference_seed",
            "attested_by": "deployer",
            "desire_baseline": "moderate",
            "solo_inclination": "none",
            "stances": {
                "KISSING": "YES",
                "CARESSING_CLOTHED:user_to_subject": "YES",
            },
        },
        now=now_dt,
    )
    aiv.apply_adult_intimacy_action(
        root,
        {
            "action": "register_render_route",
            "route_id": "adult_verified_route",
            "max_tier": "EXPLICIT",
            "adult_content_allowed": True,
            "policy_basis": "deployer_verified_adult_route",
            "set_default": True,
        },
        now=now_dt,
    )
    aiv.apply_adult_intimacy_action(
        root,
        {
            "action": "update_partner_limits",
            "allow_subject_initiation": True,
            "preferred_tier": "EXPLICIT",
            "stances": {"KISSING": "YES"},
        },
        now=now_dt,
    )


class PhoneToolDailyLivingActTests(unittest.TestCase):
    EXPECTED_SUBJECT_16 = frozenset({
        "start_activity",
        "finish_activity",
        "skip_block",
        "start_meal",
        "finish_meal",
        "start_sleep",
        "wake_up",
        "attend_class",
        "start_study",
        "finish_study",
        "take_nap",
        "go_to_library",
        "attend_club",
        "go_errand_outing",
        "prepare_meal",
        "take_shower",
    })
    EXPECTED_PARTNER_14 = frozenset({
        "bring_meal_treat",
        "leave_sleep_note",
        "leave_return_note",
        "leave_after_class_note",
        "leave_outing_note",
        "quiet_company",
        "quiet_study_company",
        "update_schedule",
        "update_timetable",
        "upsert_date_override",
        "update_sleep_rhythm",
        "update_llm_control",
        "llm_plan_today",
        "llm_replan_now",
    })

    def test_01_surface_ceiling_and_action_sets(self) -> None:
        self.assertEqual(len(phone_tool.LIFE_UPDATE_SURFACES), 37)
        self.assertEqual(phone_tool.V09_DAILY_LIVING_SUBJECT_ACTIONS, self.EXPECTED_SUBJECT_16)
        self.assertEqual(phone_tool.V09_DAILY_LIVING_PARTNER_ACTIONS, self.EXPECTED_PARTNER_14)
        self.assertIn("v09_daily_living_act", phone_tool.ACTIONS)
        self.assertIn("daily_living", phone_tool.READ_ACTIONS)
        self.assertEqual(
            phone_tool._FIELD_BY_ACTION.get("v09_daily_living_act"),
            frozenset({"action", "payload", "operation_key"}),
        )

    def test_02_prepare_and_preflight_blocks_partner_and_smuggled_keys(self) -> None:
        for act in sorted(self.EXPECTED_SUBJECT_16):
            route, body, op_key = phone_tool._prepare_v09_action(
                "v09_daily_living_act",
                {"payload": {"action": act}},
                f"k_{act}",
            )
            self.assertEqual(route, "/api/phone/v09/daily-living")
            self.assertEqual(body["action"], act)
            self.assertTrue(op_key)

        for p_act in sorted(self.EXPECTED_PARTNER_14):
            with self.assertRaises(phone_tool.PhoneToolRefused) as ctx:
                phone_tool._prepare_v09_action(
                    "v09_daily_living_act",
                    {"payload": {"action": p_act, "note_cn": "x"}},
                    "k_bad",
                )
            self.assertEqual(ctx.exception.reason_code, "PARTNER_IMPERSONATION_REFUSED")

        with self.assertRaises(phone_tool.PhoneToolRefused) as sm_ctx:
            phone_tool._prepare_v09_action(
                "v09_daily_living_act",
                {"payload": {"action": "start_meal", "actor_side": "partner"}},
                "k_smuggle",
            )
        self.assertEqual(sm_ctx.exception.reason_code, "CLIENT_IDENTITY_REFUSED")

        with self.assertRaises(phone_tool.PhoneToolRefused) as unk_ctx:
            phone_tool._prepare_v09_action(
                "v09_daily_living_act",
                {"payload": {"action": "invented_subaction"}},
                "k_unk",
            )
        self.assertEqual(unk_ctx.exception.reason_code, "UNKNOWN_ACTION")

    def test_03_phone_handler_blocks_before_http_when_configured(self) -> None:
        with tempfile.TemporaryDirectory(prefix="v09-pt-dl-") as tmp:
            profile_home = Path(tmp) / "hermes_profile"
            (profile_home / "chiyo").mkdir(parents=True, exist_ok=True)
            uid = os.getuid() if hasattr(os, "getuid") else None
            cfg = {
                "cli_owner": True,
                "local_owner_uid": uid,
                "phone": {
                    "enabled": True,
                    "base_url": "http://127.0.0.1:1",
                    "write_enabled": True,
                    "private_artifacts": True,
                },
            }
            (profile_home / "chiyo" / "config.json").write_text(
                json.dumps(cfg), encoding="utf-8"
            )
            raw = phone_tool.phone_handler(
                {
                    "action": "v09_daily_living_act",
                    "payload": {"action": "bring_meal_treat", "treat_cn": "热奶茶"},
                },
                environment={"HERMES_HOME": str(profile_home)},
            )
            doc = json.loads(raw)
            self.assertFalse(doc["ok"])
            self.assertEqual(doc["reason_code"], "PARTNER_IMPERSONATION_REFUSED")


class EnrichedContextAndExtractorTests(unittest.TestCase):
    def test_01_format_all_13_kinds_and_preserve_monday_string(self) -> None:
        monday_doc = {
            "state_exists": True,
            "current_activity": {
                "kind": "in_class",
                "location_cn": "教学楼教室",
                "label_cn": "上课中",
                "course_title": "现代视觉与设计史",
                "started_hm": "10:00",
                "ends_hm": "11:35",
            },
            "vitals": {"fullness_cn": "半饱", "sleepiness_cn": "清醒"},
        }
        self.assertEqual(
            lcb._format_v09_daily_living_line(monday_doc),
            "- 此刻作息：正在教学楼教室上《现代视觉与设计史》（10:00-11:35）；半饱、精力清醒",
        )

        sleep_doc = {
            "state_exists": True,
            "current_activity": {
                "kind": "sleeping",
                "location_cn": "卧室",
                "label_cn": "睡觉中",
                "started_hm": "23:10",
                "ends_hm": "07:15",
            },
            "vitals": {"fullness_cn": "很饱", "sleepiness_cn": "熟睡"},
        }
        sleep_line = lcb._format_v09_daily_living_line(sleep_doc)
        self.assertNotIn("精力熟睡", sleep_line)
        self.assertIn("很饱、熟睡", sleep_line)

        rich_cases = [
            ("cooking_prep", "厨房", "准备晚饭", "暖胃豆腐羹", "正在厨房准备晚饭（暖胃豆腐羹）"),
            ("evening_shower", "洗手间", "晚间洗澡", "", "正在洗手间洗热水澡"),
            ("library_study", "图书馆三楼", "图书馆自习", "", "在图书馆三楼自习"),
            ("club_activity", "画室社团工坊", "社团活动", "", "在画室社团工坊参加社团活动"),
            ("errand_outing", "街角便利店与书街", "出门采购", "", "在街角便利店与书街跑腿采购"),
        ]
        for kind, loc, label, dish, expected_frag in rich_cases:
            line = lcb._format_v09_daily_living_line({
                "state_exists": True,
                "current_activity": {
                    "kind": kind,
                    "location_cn": loc,
                    "label_cn": label,
                    "dish_cn": dish,
                    "started_hm": "16:15",
                    "ends_hm": "17:45",
                },
                "vitals": {"fullness_cn": "适中", "sleepiness_cn": "清醒"},
                "partner_notes": [{"kind": "treat", "text_cn": "热奶茶"}],
                "weather_outfit": {"umbrella_needed": True},
            })
            self.assertIn(expected_frag, line)
            self.assertLessEqual(len(line), 250)

    def test_02_cue_words_boost_and_extractor_daily_living_cues(self) -> None:
        sample_line = "- 此刻作息：在图书馆三楼自习（16:15-17:45）；适中、精力清醒"
        umbrella_line = "- 此刻作息：在图书馆三楼自习（16:15-17:45）；适中、精力清醒；出门提醒带伞"
        self.assertEqual(lcb._situation_boost("v09_daily_living_line", sample_line, "在图书馆吗"), 2)
        self.assertEqual(lcb._situation_boost("v09_daily_living_line", sample_line, "记得带伞哦"), 0)
        self.assertEqual(lcb._situation_boost("v09_daily_living_line", umbrella_line, "记得带伞哦"), 2)
        self.assertEqual(lcb._situation_boost("v09_daily_living_line", sample_line, "随便聊聊"), 0)
        self.assertEqual(lcb.MAX_LIVED_CONTEXT_CHARS, 2800)

        with tempfile.TemporaryDirectory(prefix="v09-ext-dl-") as tmp:
            root = Path(tmp)
            records = extractor.extract_signals(
                "我每天早上都喜欢去图书馆自习。我打算晚上十点睡前先去洗个澡。",
                "好的。",
                turn_id="turn-dl-1",
                message_id="msg-dl-1",
                now_iso=_iso("16:30"),
            )
            details = " ".join(str(r.get("exact_detail") or "") for r in records)
            self.assertTrue("图书馆" in details or "洗澡" in details, records)

            ignored = extractor.extract_signals(
                "你平时去图书馆吗？我不是要去社团。",
                "好。",
                turn_id="turn-dl-2",
                message_id="msg-dl-2",
                now_iso=_iso("16:31"),
            )
            self.assertEqual(ignored, [])

            res1 = extractor.run_post_turn_extraction(
                root, "我习惯晚饭后去自习。", "好。", turn_id="t-dl", message_id="m-dl", now_iso=_iso("19:00")
            )
            res2 = extractor.run_post_turn_extraction(
                root, "我习惯晚饭后去自习。", "好。", turn_id="t-dl", message_id="m-dl", now_iso=_iso("19:00")
            )
            self.assertEqual(res2["status"], "duplicate")
            self.assertIn(res1["status"], ("applied", "noop"))


class CrossSurfaceDailyLivingCouplingTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="v09-dl-couple-")
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_01_autonomy_rhythm_zero_write_when_absent_and_defers_when_present(self) -> None:
        state = arv.default_autonomy_rhythm_state()
        baseline = arv.project_autonomy_rhythm(
            state,
            world_result=_sample_world(),
            body_view=_sample_body(),
            desk_result=_sample_desk(),
            root=self.root,
            now_iso=_iso("06:30"),
        )
        self.assertFalse((self.root / "life" / "v09_daily_living_state.json").exists())
        self.assertEqual(baseline["reply_rhythm"]["availability"], "AVAILABLE_NOW")

        # Create real daily-living state with explicit Mon & Wed away blocks via partner actions
        routine.apply_daily_living_action(
            self.root,
            {
                "action": "update_schedule",
                "weekday": 1,
                "blocks": [
                    {
                        "title_cn": "现代视觉与设计史",
                        "start_hm": "10:00",
                        "end_hm": "11:35",
                        "primitive": "engaged_away",
                        "kind": "in_class",
                        "location_cn": "教学楼教室",
                    }
                ],
            },
            now_iso=_iso("06:30"),
        )
        routine.apply_daily_living_action(
            self.root,
            {
                "action": "update_schedule",
                "weekday": 3,
                "blocks": [
                    {
                        "title_cn": "图书馆自习",
                        "start_hm": "16:00",
                        "end_hm": "17:30",
                        "primitive": "engaged_away",
                        "kind": "library_study",
                        "location_cn": "图书馆三楼",
                    }
                ],
            },
            now_iso=_iso("06:30"),
        )
        routine.apply_daily_living_action(
            self.root,
            {"action": "bring_meal_treat", "treat_cn": "热豆浆"},
            now_iso=_iso("06:30"),
        )
        proj_sleep = arv.project_autonomy_rhythm(
            state,
            world_result=_sample_world(),
            body_view=_sample_body(),
            desk_result=_sample_desk(),
            root=self.root,
            now_iso=_iso("06:30"),
        )
        self.assertEqual(proj_sleep["reply_rhythm"]["availability"], "DEFERRED_SLEEPING")
        self.assertEqual(proj_sleep["reply_rhythm"]["defer_reason"], "SLEEPING")

        proj_class = arv.project_autonomy_rhythm(
            state,
            world_result=_sample_world(),
            body_view=_sample_body(),
            desk_result=_sample_desk(),
            root=self.root,
            now_iso=_iso("10:15"),
        )
        self.assertEqual(proj_class["reply_rhythm"]["availability"], "DEFERRED_OUTSIDE")

        proj_lib = arv.project_autonomy_rhythm(
            state,
            world_result=_sample_world(),
            body_view=_sample_body(),
            desk_result=_sample_desk(),
            root=self.root,
            now_iso=_iso("16:30", "2026-11-25"),
        )
        self.assertEqual(proj_lib["reply_rhythm"]["availability"], "DEFERRED_OUTSIDE")

        proj_shower = arv.project_autonomy_rhythm(
            state,
            world_result=_sample_world(),
            body_view=_sample_body(),
            desk_result=_sample_desk(),
            root=self.root,
            now_iso=_iso("22:10"),
        )
        self.assertEqual(proj_shower["reply_rhythm"]["availability"], "DEFERRED_PHONE_ASIDE")

        # Manual override wins, and urgent_knock wakes a deferred message immediately
        st_eval, ex_eval = arv.apply_autonomy_action(
            state,
            action="evaluate_turn",
            payload={"user_text": "在教室吗？"},
            subject_view=False,
            world_result=_sample_world(),
            body_view=_sample_body(),
            desk_result=_sample_desk(),
            root=self.root,
            now_iso=_iso("10:15"),
        )
        self.assertEqual(ex_eval["turn_decision"]["delivery_mode"], "DEFERRED_HOURS")
        msg_id = ex_eval["turn_decision"]["msg_id"]
        _st_kn, kn = arv.apply_autonomy_action(
            st_eval,
            action="urgent_knock",
            payload={"msg_id": msg_id, "reason": "急事"},
            subject_view=False,
            world_result=_sample_world(),
            body_view=_sample_body(),
            desk_result=_sample_desk(),
            root=self.root,
            now_iso=_iso("10:16"),
        )
        self.assertEqual(kn["knocked_message"]["status"], "READY_TO_REPLY")

    def test_02_adult_intimacy_blocks_sleeping_and_away_with_zero_write_when_absent(self) -> None:
        t_class = datetime(2026, 11, 23, 10, 15, tzinfo=TZ_BJT)
        t_sleep = datetime(2026, 11, 23, 23, 30, tzinfo=TZ_BJT)
        t_free = datetime(2026, 11, 23, 11, 45, tzinfo=TZ_BJT)

        # Absent daily-living file: empty/false overlay and normal propose works
        empty_read = aiv.read_adult_intimacy(self.root, now=t_class, subject_view=False)
        self.assertFalse((self.root / "life" / "v09_daily_living_state.json").exists())
        self.assertFalse(empty_read["body_and_desire"].get("daily_living_away", False))

        _open_ready_intimacy_env(self.root, t_free)
        ok_prop = aiv.apply_adult_intimacy_action(
            self.root,
            {"action": "propose_scene", "operation_key": "p_home", "proposer": "partner", "categories": ["KISSING"]},
            now=t_free,
        )
        self.assertTrue(bool(ok_prop["action_receipt"].get("permit_id")))

        # Seed daily-living state: Mon 10:15 away & Wed 16:30 away -> SUBJECT_AWAY_FROM_HOME
        routine.apply_daily_living_action(
            self.root,
            {
                "action": "update_schedule",
                "weekday": 1,
                "blocks": [
                    {
                        "title_cn": "现代视觉与设计史",
                        "start_hm": "10:00",
                        "end_hm": "11:35",
                        "primitive": "engaged_away",
                        "kind": "in_class",
                        "location_cn": "教学楼教室",
                    }
                ],
            },
            now_iso=_iso("08:05"),
        )
        routine.apply_daily_living_action(
            self.root,
            {
                "action": "update_schedule",
                "weekday": 3,
                "blocks": [
                    {
                        "title_cn": "图书馆自习",
                        "start_hm": "16:00",
                        "end_hm": "17:30",
                        "primitive": "engaged_away",
                        "kind": "library_study",
                        "location_cn": "图书馆三楼",
                    }
                ],
            },
            now_iso=_iso("08:05"),
        )
        routine.apply_daily_living_action(
            self.root,
            {"action": "bring_meal_treat", "treat_cn": "热豆浆"},
            now_iso=_iso("08:05"),
        )
        away_read = aiv.read_adult_intimacy(self.root, now=t_class, subject_view=True)
        self.assertTrue(away_read["body_and_desire"]["daily_living_away"])
        with self.assertRaises(aiv.AdultIntimacyConflictError) as away_ctx:
            aiv.apply_adult_intimacy_action(
                self.root,
                {"action": "propose_scene", "operation_key": "p_away", "proposer": "partner", "categories": ["KISSING"]},
                now=t_class,
            )
        self.assertEqual(away_ctx.exception.reason_code, "SUBJECT_AWAY_FROM_HOME")

        # Wed 16:30 library_study -> SUBJECT_AWAY_FROM_HOME
        t_lib = datetime(2026, 11, 25, 16, 30, tzinfo=TZ_BJT)
        with self.assertRaises(aiv.AdultIntimacyConflictError) as lib_ctx:
            aiv.apply_adult_intimacy_action(
                self.root,
                {"action": "propose_scene", "operation_key": "p_lib", "proposer": "partner", "categories": ["KISSING"]},
                now=t_lib,
            )
        self.assertEqual(lib_ctx.exception.reason_code, "SUBJECT_AWAY_FROM_HOME")

        # 23:30 sleeping -> sleeping impairment & SUBJECT_UNAVAILABLE block
        sleep_read = aiv.read_adult_intimacy(self.root, now=t_sleep, subject_view=False)
        self.assertEqual(sleep_read["body_and_desire"]["impairment"], "sleeping")
        with self.assertRaises(aiv.AdultIntimacyConflictError) as slp_ctx:
            aiv.apply_adult_intimacy_action(
                self.root,
                {"action": "propose_scene", "operation_key": "p_slp", "proposer": "partner", "categories": ["KISSING"]},
                now=t_sleep,
            )
        self.assertIn(slp_ctx.exception.reason_code, {"INCAPACITY", "SUBJECT_UNAVAILABLE"})


class Wave4HardeningTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="v09-w4-cc-")
        self.root = Path(self._tmp.name)
        (self.root / "phone").mkdir(parents=True, exist_ok=True)
        (self.root / "world").mkdir(parents=True, exist_ok=True)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_01_outing_note_keeps_umbrella_hint_and_situation_boost(self) -> None:
        (self.root / "world" / "weather_state.json").write_text(
            json.dumps(
                {
                    "weather_cn": "小雨湿润",
                    "temperature_band_cn": "9-13 度 偏凉",
                    "umbrella_needed": True,
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        routine.apply_daily_living_action(
            self.root,
            {
                "action": "update_schedule",
                "weekday": 3,
                "blocks": [
                    {
                        "title_cn": "图书馆自习",
                        "start_hm": "16:00",
                        "end_hm": "17:30",
                        "primitive": "engaged_away",
                        "kind": "library_study",
                        "location_cn": "图书馆三楼",
                    }
                ],
            },
            actor_side="partner",
            now_iso=_iso("16:25", day="2026-11-25"),
        )
        routine.apply_daily_living_action(
            self.root,
            {"action": "leave_outing_note", "note_cn": "外面下雨别忘拿伞", "remind_umbrella": True},
            actor_side="partner",
            now_iso=_iso("16:30", day="2026-11-25"),
        )
        ctx = lcb.render_lived_companion_context(
            self.root, {}, incoming_text="记得带伞呀，在图书馆吗", now_iso=_iso("16:30", day="2026-11-25")
        )
        self.assertIn("图书馆三楼", ctx)
        self.assertIn("带伞", ctx)
        self.assertEqual(lcb._situation_boost("v09_daily_living_line", ctx, "今天记得带伞"), 2)

    def test_02_autonomy_rhythm_releases_outside_with_daily_living_only_and_urgent_knock(self) -> None:
        routine.apply_daily_living_action(
            self.root,
            {
                "action": "update_schedule",
                "weekday": 1,
                "blocks": [
                    {
                        "title_cn": "现代视觉与设计史",
                        "start_hm": "10:00",
                        "end_hm": "11:35",
                        "primitive": "engaged_away",
                        "kind": "in_class",
                        "location_cn": "教学楼教室",
                    }
                ],
            },
            actor_side="partner",
            now_iso=_iso("08:05"),
        )
        routine.apply_daily_living_action(
            self.root,
            {"action": "bring_meal_treat", "treat_cn": "热豆浆"},
            actor_side="partner",
            now_iso=_iso("08:05"),
        )
        st0, _ = arv.read_autonomy_rhythm_state(self.root)
        st1, ev = arv.apply_autonomy_action(
            st0,
            action="evaluate_turn",
            payload={"user_text": "在上课吗？"},
            subject_view=False,
            world_result=_sample_world(),
            body_view=_sample_body(),
            desk_result=_sample_desk(),
            root=self.root,
            now_iso=_iso("10:15"),
        )
        self.assertEqual(ev["turn_decision"]["delivery_mode"], "DEFERRED_HOURS")
        st2, kn = arv.apply_autonomy_action(
            st1,
            action="urgent_knock",
            payload={"msg_id": ev["turn_decision"]["msg_id"], "reason": "急事"},
            subject_view=False,
            world_result=_sample_world(),
            body_view=_sample_body(),
            desk_result=_sample_desk(),
            root=self.root,
            now_iso=_iso("10:16"),
        )
        self.assertEqual(kn["knocked_message"]["status"], "READY_TO_REPLY")
        proj_knocked = arv.project_autonomy_rhythm(
            st2,
            world_result=_sample_world(),
            body_view=_sample_body(),
            desk_result=_sample_desk(),
            root=self.root,
            now_iso=_iso("10:17"),
        )
        self.assertEqual(proj_knocked["reply_rhythm"]["availability"], "READY_TO_REPLY")

        # Return to at-home free window (11:45) with ONLY daily_living live snapshot (no world/body/desk):
        arv.write_autonomy_rhythm_state(self.root, st1)
        proj_home = arv.project_autonomy_rhythm(
            st1,
            world_result=None,
            body_view=None,
            desk_result=None,
            root=self.root,
            now_iso=_iso("11:45"),
        )
        self.assertEqual(proj_home["reply_rhythm"]["availability"], "AVAILABLE_NOW")
        ready = arv.read_ready_deferred_replies_zero_write(self.root, now_iso=_iso("11:45"))
        self.assertEqual(len(ready), 1)

    def test_03_adult_intimacy_blocks_away_solo_window_and_candidates(self) -> None:
        t_free = datetime(2026, 11, 23, 11, 45, tzinfo=TZ_BJT)
        t_class = datetime(2026, 11, 23, 10, 15, tzinfo=TZ_BJT)
        _open_ready_intimacy_env(self.root, t_free)
        aiv.apply_adult_intimacy_action(
            self.root,
            {"action": "configure_adult_gate", "adult_confirmed": True, "life_stage": "working_adult", "attested_by": "deployer", "feature_enabled": True, "deploy_tier_cap": "EXPLICIT", "solo_enabled": True},
            now=t_free,
        )
        aiv.apply_adult_intimacy_action(
            self.root,
            {"action": "confirm_preference_seed", "attested_by": "deployer", "desire_baseline": "moderate", "solo_inclination": "moderate", "stances": {"KISSING": "YES"}},
            now=t_free,
        )
        routine.apply_daily_living_action(
            self.root,
            {
                "action": "update_schedule",
                "weekday": 1,
                "blocks": [
                    {
                        "title_cn": "现代视觉与设计史",
                        "start_hm": "10:00",
                        "end_hm": "11:35",
                        "primitive": "engaged_away",
                        "kind": "in_class",
                        "location_cn": "教学楼教室",
                    }
                ],
            },
            actor_side="partner",
            now_iso=_iso("08:05"),
        )
        routine.apply_daily_living_action(
            self.root,
            {"action": "bring_meal_treat", "treat_cn": "热豆浆"},
            actor_side="partner",
            now_iso=_iso("08:05"),
        )
        away_view = aiv.read_adult_intimacy(self.root, now=t_class, subject_view=True)
        self.assertNotIn("PROPOSE_SEXUAL_ACTIVITY", away_view["body_and_desire"].get("subject_candidates") or ())
        solo_away = aiv.apply_adult_intimacy_action(
            self.root,
            {"action": "evaluate_solo_window", "slot_id": "slot_away_1", "co_presence": "NONE", "alone": True, "busy": False},
            now=t_class,
        )
        self.assertFalse(solo_away["action_receipt"]["triggered"])
        self.assertEqual(solo_away["action_receipt"]["reason_code"], "SUBJECT_AWAY_FROM_HOME")


class Wave6OutreachDailyLivingSuppressionTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="v09-w6-outreach-")
        self.root = Path(self._tmp.name)
        (self.root / "phone").mkdir(parents=True, exist_ok=True)
        (self.root / "world").mkdir(parents=True, exist_ok=True)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _snapshot(self) -> dict[str, tuple[int, bytes]]:
        return {
            path.relative_to(self.root).as_posix(): (path.stat().st_size, path.read_bytes())
            for path in sorted(self.root.rglob("*"))
            if path.is_file() and not path.is_symlink()
        }

    def test_01_absent_daily_living_is_zero_write_no_suppression(self) -> None:
        before = self._snapshot()
        self.assertFalse((self.root / "life" / "v09_daily_living_state.json").exists())
        self.assertIsNone(
            outreach._check_daily_living_suppression_zero_write(self.root, now_iso=_iso("10:15"))
        )
        self.assertEqual(self._snapshot(), before)

    def test_02_sleeping_and_in_class_suppress_awake_allows(self) -> None:
        routine.apply_daily_living_action(
            self.root,
            {
                "action": "update_schedule",
                "weekday": 1,
                "blocks": [
                    {
                        "title_cn": "现代视觉与设计史",
                        "start_hm": "10:00",
                        "end_hm": "11:35",
                        "primitive": "engaged_away",
                        "kind": "in_class",
                        "location_cn": "教学楼教室",
                    }
                ],
            },
            actor_side="partner",
            now_iso=_iso("08:05"),
        )
        routine.apply_daily_living_action(
            self.root,
            {"action": "bring_meal_treat", "treat_cn": "热豆浆"},
            actor_side="partner",
            now_iso=_iso("08:05"),
        )
        before = self._snapshot()

        self.assertEqual(
            outreach._check_daily_living_suppression_zero_write(self.root, now_iso=_iso("23:30")),
            "SUPPRESSED_BY_DAILY_LIVING_SLEEP",
        )
        self.assertEqual(
            outreach._check_daily_living_suppression_zero_write(self.root, now_iso=_iso("10:15")),
            "SUPPRESSED_BY_DAILY_LIVING_BUSY",
        )
        self.assertIsNone(
            outreach._check_daily_living_suppression_zero_write(self.root, now_iso=_iso("11:45"))
        )
        self.assertIsNone(
            outreach._check_daily_living_suppression_zero_write(self.root, now_iso=_iso("12:20"))
        )
        self.assertEqual(self._snapshot(), before)

        sleeping = outreach.evaluate_and_enqueue_lived_outreach(
            self.root,
            trigger_kind="sudden_weather_care",
            context_facts={
                "weather": "rain",
                "weather_slot_key": "2026-11-23T23",
                "sudden_shift": True,
            },
            now_iso=_iso("23:30"),
        )
        self.assertEqual(sleeping["status"], "suppressed")
        self.assertEqual(sleeping["reason_code"], "SUPPRESSED_BY_DAILY_LIVING_SLEEP")
        self.assertTrue(sleeping["zero_write"])
        self.assertEqual(sleeping["llm_calls"], 0)
        self.assertEqual(self._snapshot(), before)

    def test_03_wave10_heartbeat_releases_sleep_and_evening_shower_phone_aside(self) -> None:
        routine.apply_daily_living_action(
            self.root,
            {"action": "bring_meal_treat", "treat_cn": "热豆浆"},
            actor_side="partner",
            now_iso="2026-11-23T08:05:00+08:00",
        )
        st0, _ = arv.read_autonomy_rhythm_state(self.root)
        st1, ev = arv.apply_autonomy_action(
            st0,
            action="evaluate_turn",
            payload={"user_text": "洗完澡回我一下"},
            subject_view=False,
            root=self.root,
            now_iso="2026-11-23T22:15:00+08:00",
        )
        self.assertEqual(ev["turn_decision"]["reason_code"], "PHONE_SET_ASIDE")
        arv.write_autonomy_rhythm_state(self.root, st1)

        tick_res = arv.tick_autonomy_rhythm_readiness(
            self.root,
            now_iso="2026-11-23T22:31:00+08:00",
        )
        self.assertIsNotNone(tick_res)
        after_shower, _ = arv.read_autonomy_rhythm_state(self.root)
        self.assertEqual(after_shower["pending_messages"][0]["status"], "READY_TO_REPLY")


class HygieneTests(unittest.TestCase):
    def test_pure_lf_utf8_zero_emoji_and_pronouns(self) -> None:
        targets = (
            REPO_ROOT / "chiyo_bundle" / "lived_context_bridge.py",
            REPO_ROOT / "tests" / "test_v09_daily_living_chat_and_cross_coupling.py",
        )
        for path in targets:
            raw = path.read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), str(path))
            self.assertNotIn(b"\r\n", raw, str(path))
            text = raw.decode("utf-8")
            self.assertEqual([c for c in text if unicodedata.category(c) == "So"], [], str(path))
            for bad in ("\u5979", "\u4ed6", "\u5343\u4ee3"):
                self.assertNotIn(bad, text, f"{path}: found forbidden token")


if __name__ == "__main__":
    unittest.main()
