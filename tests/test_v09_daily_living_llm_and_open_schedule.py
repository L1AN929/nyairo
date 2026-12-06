#!/usr/bin/env python3
"""Tests for v0.9 open-ended schedules, cross-midnight circadian ring & optional LLM director.

Invariants enforced:
- Default unseeded neutral_resident starts clean & blank (no student template/cards).
- Open primitives + custom schedules work for office workers, freelancers, and
  cross-midnight night-shift workers with daytime sleep.
- Multi-source zero-write composition reads sensory_character_view, acute illness,
  home_hearth_view recipes, and conversation dislikes without side effects.
- Optional LLM director (llm_control.enabled=False by default) enforces anti-spoil
  firewall, LifeRequestBudget reservation, meat/dislike filtering, cooldowns/caps,
  and secret redaction.
- Pure LF, UTF-8 without BOM, zero emojis, zero hardcoded gender pronouns or names.
"""
from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unicodedata
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
for _p in (
    REPO_ROOT,
    REPO_ROOT / "chiyo_bundle",
    REPO_ROOT / "scripts",
    REPO_ROOT / "components",
    REPO_ROOT / "components" / "world" / "scripts",
    REPO_ROOT / "components" / "life" / "scripts",
    REPO_ROOT / "components" / "phone",
):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from components.life.scripts import life_request_budget as lrb  # noqa: E402
from components.life.scripts import v09_daily_living_llm_planner as planner  # noqa: E402
from components.life.scripts import v09_daily_living_routine as routine  # noqa: E402
from components.phone import home_hearth_view as hhv  # noqa: E402
from components.phone import sensory_character_view as scv  # noqa: E402
from components.phone import v09_daily_living_view as dl_view  # noqa: E402
from components.world.scripts import instance_paths  # noqa: E402

TZ_BJT = timezone(timedelta(hours=8))


def _iso(hhmm: str, day: str = "2026-11-23") -> str:
    return f"{day}T{hhmm}:00+08:00"


def _snap(root: Path) -> dict[str, tuple[int, str]]:
    if not root.exists():
        return {}
    out: dict[str, tuple[int, str]] = {}
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root).as_posix()
        if p.is_file() and not p.is_symlink():
            out[rel] = (int(p.stat().st_size), hashlib.sha256(p.read_bytes()).hexdigest())
        else:
            out[rel] = (0, "dir")
    return out


class OpenScheduleAndCircadianTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="v09-open-sched-")
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_01_neutral_blank_day_is_clean_and_zero_write(self) -> None:
        before = _snap(self.root)
        proj = routine.read_daily_living_projection(self.root, now_iso=_iso("10:30"))
        self.assertEqual(_snap(self.root), before)
        self.assertFalse(proj["state_exists"])
        self.assertEqual(proj["current_activity"]["primitive"], "free_home")
        self.assertEqual(proj["current_activity"]["kind"], "free_living")
        self.assertFalse(proj["current_activity"]["away_from_home"])
        self.assertEqual(proj["weekly_schedule"]["1"], [])
        self.assertEqual(proj["weekly_timetable"]["1"], [])
        carry = proj["weather_outfit"]["carry_items_cn"]
        self.assertIn("钥匙", carry)
        self.assertIn("保温杯", carry)
        self.assertNotIn("校园卡", carry)
        self.assertNotIn("随身速写本", carry)
        self.assertFalse(proj["llm_control"]["enabled"])

    def test_02_office_worker_and_home_freelancer(self) -> None:
        routine.apply_daily_living_action(
            self.root,
            {
                "action": "update_schedule",
                "weekday": 1,
                "blocks": [
                    {
                        "title_cn": "产品评审与办公",
                        "start_hm": "09:30",
                        "end_hm": "18:00",
                        "primitive": "engaged_away",
                        "location_cn": "公司工位",
                    }
                ],
            },
            now_iso=_iso("08:00"),
        )
        routine.apply_daily_living_action(
            self.root,
            {
                "action": "update_schedule",
                "weekday": 2,
                "blocks": [
                    {
                        "title_cn": "自由接稿剪辑",
                        "start_hm": "14:00",
                        "end_hm": "16:30",
                        "primitive": "focused_home",
                        "location_cn": "书桌",
                        "room_zone": "desk",
                    }
                ],
            },
            now_iso=_iso("08:05"),
        )

        office = routine.read_daily_living_projection(self.root, now_iso=_iso("14:20", "2026-11-23"))
        act_office = office["current_activity"]
        self.assertEqual(act_office["primitive"], "engaged_away")
        self.assertEqual(act_office["location_cn"], "公司工位")
        self.assertTrue(act_office["away_from_home"])
        self.assertFalse(act_office["at_campus"])

        freelance = routine.read_daily_living_projection(self.root, now_iso=_iso("15:10", "2026-11-24"))
        act_free = freelance["current_activity"]
        self.assertEqual(act_free["primitive"], "focused_home")
        self.assertEqual(act_free["room_zone"], "desk")
        self.assertFalse(act_free["away_from_home"])

    def test_03_cross_midnight_night_shift_and_daytime_sleep(self) -> None:
        routine.apply_daily_living_action(
            self.root,
            {
                "action": "update_sleep_rhythm",
                "wake_hm": "17:00",
                "sleep_hm": "09:00",
                "weekend_wake_hm": "17:00",
            },
            now_iso=_iso("18:00", "2026-11-23"),
        )
        routine.apply_daily_living_action(
            self.root,
            {
                "action": "update_schedule",
                "weekday": 1,
                "blocks": [
                    {
                        "title_cn": "夜班值守",
                        "start_hm": "21:00",
                        "end_hm": "06:00",
                        "primitive": "engaged_away",
                        "location_cn": "港湾便利店",
                    }
                ],
            },
            now_iso=_iso("18:05", "2026-11-23"),
        )

        mon_night = routine.read_daily_living_projection(self.root, now_iso=_iso("23:30", "2026-11-23"))
        self.assertEqual(mon_night["current_activity"]["primitive"], "engaged_away")
        self.assertEqual(mon_night["current_activity"]["title_cn"], "夜班值守")
        self.assertFalse(mon_night["current_activity"]["quiet_sleep"])

        tue_spillover = routine.read_daily_living_projection(self.root, now_iso=_iso("02:00", "2026-11-24"))
        self.assertEqual(tue_spillover["current_activity"]["primitive"], "engaged_away")
        self.assertEqual(tue_spillover["current_activity"]["title_cn"], "夜班值守")
        self.assertTrue(tue_spillover["current_activity"]["away_from_home"])
        self.assertFalse(tue_spillover["current_activity"]["quiet_sleep"])
        self.assertEqual(tue_spillover["vitals"]["sleepiness_band"], "awake")

        tue_day_sleep = routine.read_daily_living_projection(self.root, now_iso=_iso("11:00", "2026-11-24"))
        self.assertEqual(tue_day_sleep["current_activity"]["primitive"], "sleeping")
        self.assertTrue(tue_day_sleep["current_activity"]["quiet_sleep"])
        self.assertEqual(tue_day_sleep["current_activity"]["title_cn"], "白天补觉")

        tue_wake_wash = routine.read_daily_living_projection(self.root, now_iso=_iso("17:10", "2026-11-24"))
        self.assertEqual(tue_wake_wash["current_activity"]["primitive"], "washing")
        self.assertEqual(tue_wake_wash["current_activity"]["title_cn"], "醒后洗漱")


class MultiSourceZeroWriteCompositionTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="v09-multisource-")
        self.root = Path(self._tmp.name)
        (self.root / "world").mkdir(parents=True, exist_ok=True)
        (self.root / "memory").mkdir(parents=True, exist_ok=True)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_01_sensory_pack_illness_hearth_recipes_and_dislikes_zero_write(self) -> None:
        base_state = scv.default_character_pack_state()
        pack = dict(base_state["pack_doc"])
        pack["pack_id"] = "designer_pack"
        pack["display_name"] = "林栖"
        pack["obligations"] = [
            {
                "id": "ob_studio",
                "kind": "WORK",
                "label": "工作室画图",
                "mode": "FIXED",
                "slots": [{"days": ["mon"], "start": "09:30", "end": "12:00"}],
            }
        ]
        scv.write_character_pack_state(
            self.root,
            {
                "schema_version": scv.STATE_SCHEMA_VERSION,
                "revision": 1,
                "updated_at": _iso("08:00"),
                "source": "test_pack",
                "preset_id": None,
                "pack_doc": pack,
                "everyday_accessories": [
                    {"kind": "watch", "label": "皮带腕表", "mode": "wear"},
                    {"kind": "scarf", "label": "旧羊绒围巾", "mode": "stowed"},
                ],
                "optional_processes": [],
                "attestation": None,
            },
        )

        rec_state = hhv.empty_recipes_state()
        rec_state, _changed, _card, _err = hhv.upsert_recipe(
            rec_state,
            recipe_id="rec_pumpkin",
            title="山药南瓜暖锅",
            memo="少油温热",
            author_side="partner",
            now_iso=_iso("08:00"),
        )
        self.assertTrue(_changed)
        self.assertIsNone(_err)
        rec_state, _changed2, _card2, _err2 = hhv.upsert_recipe(
            rec_state,
            recipe_id="rec_cilantro",
            title="香菜拌豆腐丝",
            memo="清爽",
            author_side="partner",
            now_iso=_iso("08:01"),
        )
        self.assertTrue(_changed2)
        self.assertIsNone(_err2)
        hhv.write_recipes_state(self.root, rec_state)

        (self.root / "memory" / "v09_chat_turn_extractor_state.json").write_text(
            json.dumps(
                {
                    "schema": "memory.v09.chat_turn_extractor.v1",
                    "revision": 1,
                    "processed": {},
                    "records": {
                        "rec_dis_1": {
                            "record_id": "rec_dis_1",
                            "kind": "dislike",
                            "exact_detail": "香菜",
                            "turn_id": "t1",
                            "message_id": "m1",
                        }
                    },
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

        before = _snap(self.root)
        proj = routine.read_daily_living_projection(self.root, now_iso=_iso("10:30"))
        self.assertEqual(_snap(self.root), before)
        self.assertEqual(proj["current_activity"]["title_cn"], "工作室画图")
        self.assertTrue(proj["current_activity"]["away_from_home"])
        self.assertEqual(proj["current_activity"]["source"], "pack_obligation")

        carry = proj["weather_outfit"]["carry_items_cn"]
        self.assertIn("皮带腕表", carry)
        self.assertNotIn("旧羊绒围巾", carry)

        dishes = [m["dish_cn"] for m in proj["today_meals"]]
        self.assertIn("山药南瓜暖锅", dishes)
        self.assertTrue(all("香菜" not in d for d in dishes), dishes)

        # Acute illness exempts away pack/custom shifts without modifying routine state
        (self.root / "world" / "v03_ecology_state.json").write_text(
            json.dumps({"illness": {"phase": "acute"}}, ensure_ascii=False),
            encoding="utf-8",
        )
        before_sick = _snap(self.root)
        sick_proj = routine.read_daily_living_projection(self.root, now_iso=_iso("10:30"))
        self.assertEqual(_snap(self.root), before_sick)
        self.assertTrue(sick_proj["sick_leave_rest"])
        self.assertFalse(sick_proj["current_activity"]["away_from_home"])
        self.assertEqual(sick_proj["current_activity"]["primitive"], "free_home")

    def test_02_date_overrides_and_subject_open_actions(self) -> None:
        routine.apply_daily_living_action(
            self.root,
            {
                "action": "update_schedule",
                "weekday": 1,
                "blocks": [
                    {
                        "title_cn": "外勤采访",
                        "start_hm": "10:00",
                        "end_hm": "12:00",
                        "primitive": "engaged_away",
                        "location_cn": "老街咖啡馆",
                    }
                ],
            },
            now_iso=_iso("08:00"),
        )
        # Replace just today's date with a focused_home block
        routine.apply_daily_living_action(
            self.root,
            {
                "action": "upsert_date_override",
                "local_date": "2026-11-23",
                "mode": "replace",
                "blocks": [
                    {
                        "title_cn": "在家整理录音稿",
                        "start_hm": "09:30",
                        "end_hm": "11:30",
                        "primitive": "focused_home",
                        "location_cn": "书桌",
                        "room_zone": "desk",
                    }
                ],
            },
            now_iso=_iso("08:30"),
        )
        replaced = routine.read_daily_living_projection(self.root, now_iso=_iso("10:30"))
        self.assertEqual(replaced["current_activity"]["title_cn"], "在家整理录音稿")
        self.assertFalse(replaced["current_activity"]["away_from_home"])

        # Clear override restores Monday's recurring schedule
        routine.apply_daily_living_action(
            self.root,
            {"action": "upsert_date_override", "local_date": "2026-11-23", "mode": "clear"},
            now_iso=_iso("10:31"),
        )
        restored = routine.read_daily_living_projection(self.root, now_iso=_iso("10:35"))
        self.assertEqual(restored["current_activity"]["title_cn"], "外勤采访")

        # Day-off mode clears today without mutating next Monday
        routine.apply_daily_living_action(
            self.root,
            {"action": "upsert_date_override", "local_date": "2026-11-23", "mode": "day_off"},
            now_iso=_iso("10:36"),
        )
        day_off = routine.read_daily_living_projection(self.root, now_iso=_iso("10:40"))
        self.assertEqual(day_off["current_activity"]["primitive"], "free_home")
        next_mon = routine.read_daily_living_projection(self.root, now_iso=_iso("10:40", "2026-11-30"))
        self.assertEqual(next_mon["current_activity"]["title_cn"], "外勤采访")

        # Subject start_activity / finish_activity / skip_block
        routine.apply_daily_living_action(
            self.root,
            {
                "action": "start_activity",
                "primitive": "casual_away",
                "title_cn": "去河堤散步",
                "location_cn": "河堤绿道",
                "duration_minutes": 45,
            },
            actor_side="subject",
            now_iso=_iso("10:45"),
        )
        walk = routine.read_daily_living_projection(self.root, now_iso=_iso("10:50"))
        self.assertEqual(walk["current_activity"]["title_cn"], "去河堤散步")
        self.assertTrue(walk["current_activity"]["away_from_home"])

        routine.apply_daily_living_action(
            self.root, {"action": "finish_activity", "activity_id": walk["current_activity"]["activity_id"]},
            actor_side="subject", now_iso=_iso("11:00"),
        )
        routine.apply_daily_living_action(
            self.root, {"action": "skip_block"}, actor_side="subject", now_iso=_iso("10:10", "2026-11-30")
        )
        skipped_mon = routine.read_daily_living_projection(self.root, now_iso=_iso("10:15", "2026-11-30"))
        self.assertEqual(skipped_mon["current_activity"]["primitive"], "free_home")


class DailyLivingLLMDirectorTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="v09-llm-dl-")
        self.root = Path(self._tmp.name)
        (self.root / "memory").mkdir(parents=True, exist_ok=True)
        (self.root / "life").mkdir(parents=True, exist_ok=True)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_01_anti_spoil_firewall_rejects_private_and_unwhitelisted_before_budget(self) -> None:
        base_ctx = {
            "local_date": "2026-11-23",
            "local_hhmm": "09:00",
            "weekday": 1,
            "free_gaps": [{"start_hm": "09:00", "end_hm": "11:50"}],
        }
        called = {"n": 0}

        def _should_not_run(_ctx: dict[str, Any]) -> dict[str, Any]:
            called["n"] += 1
            return {}

        for bad_key in ("private_desires", "chat_transcript", "diary", "v09_true_stance", "api_key"):
            bad_top = dict(base_ctx, **{bad_key: "secret"})
            with self.assertRaises(planner.DailyLivingAntiSpoilError):
                planner.plan_today_with_llm(self.root, bad_top, now_iso=_iso("09:00"), llm_proposal_fn=_should_not_run)

            bad_nested = dict(base_ctx, current_activity={"primitive": "free_home", bad_key: "nested_secret"})
            with self.assertRaises(planner.DailyLivingAntiSpoilError):
                planner.replan_moment_with_llm(self.root, bad_nested, now_iso=_iso("09:00"), llm_proposal_fn=_should_not_run)

        with self.assertRaises(planner.DailyLivingAntiSpoilError):
            planner.anti_spoil_check_daily_context(dict(base_ctx, mystery_extra_key="nope"))

        self.assertEqual(called["n"], 0)
        budget_root = instance_paths.resolve_instance_paths(self.root).life_state_root
        snap = lrb.LifeRequestBudget(budget_root).view(now=datetime(2026, 11, 23, 9, 0, tzinfo=TZ_BJT))
        self.assertEqual(int(snap["utc_day_tokens"] or 0), 0)

    def test_02_plan_today_gap_veg_dislike_filters_and_budget_usage(self) -> None:
        (self.root / "memory" / "v09_chat_turn_extractor_state.json").write_text(
            json.dumps(
                {
                    "schema": "memory.v09.chat_turn_extractor.v1",
                    "revision": 1,
                    "processed": {},
                    "records": {
                        "dis_1": {
                            "record_id": "dis_1",
                            "kind": "dislike",
                            "exact_detail": "苦瓜",
                            "turn_id": "t1",
                            "message_id": "m1",
                        }
                    },
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        # Fixed work block 10:00-11:30 occupies that window; 14:00-17:30 stays a free gap.
        routine.apply_daily_living_action(
            self.root,
            {
                "action": "update_schedule",
                "weekday": 1,
                "blocks": [
                    {
                        "title_cn": "线上对会",
                        "start_hm": "10:00",
                        "end_hm": "11:30",
                        "primitive": "focused_home",
                        "location_cn": "书桌",
                        "room_zone": "desk",
                    }
                ],
            },
            now_iso=_iso("08:30"),
        )

        seen_payloads: list[dict[str, Any]] = []

        def _fake_plan(payload: dict[str, Any]) -> dict[str, Any]:
            seen_payloads.append(payload)
            return {
                "blocks": [
                    # Out of free_gaps (overlaps fixed 10:00-11:30) -> must be dropped
                    {
                        "primitive": "casual_away",
                        "title_cn": "溜去喝咖啡",
                        "start_hm": "10:15",
                        "end_hm": "11:00",
                        "location_cn": "街角店",
                    },
                    # Valid inside afternoon free_gap -> must be kept
                    {
                        "primitive": "casual_away",
                        "title_cn": "去旧书店逛逛",
                        "detail_cn": "顺道翻两本旧画册",
                        "start_hm": "14:30",
                        "end_hm": "16:00",
                        "location_cn": "旧书店",
                    },
                    # Overlaps the accepted 14:30-16:00 block -> must be dropped
                    {
                        "primitive": "focused_home",
                        "title_cn": "整理笔记",
                        "start_hm": "15:15",
                        "end_hm": "16:30",
                        "location_cn": "书桌",
                        "room_zone": "desk",
                    },
                ],
                "meals": {
                    "breakfast": {"dish_cn": "红烧牛肉面", "flavor_note_cn": "重口"},
                    "lunch": {"dish_cn": "清炒苦瓜鸡蛋", "flavor_note_cn": "微苦"},
                    "dinner": {"dish_cn": "栗子山药素锅", "flavor_note_cn": "绵甜暖胃"},
                },
                "free_mood_cn": "午后阳光正好，适合出门喘口气",
                "carry_hint_cn": "布袋子",
                "thought_cn": "忙完上午的对会，下午去旧书店走一圈",
                "usage": {"prompt_tokens": 110, "completion_tokens": 90, "total_tokens": 200},
                "model": "mock-director-v1",
            }

        code, body = dl_view.mutate_v09_daily_living_view(
            self.root,
            {"action": "llm_plan_today"},
            actor_side="partner",
            now_iso=_iso("09:00"),
            llm_proposal_fn=_fake_plan,
        )
        self.assertEqual(code, 200)
        self.assertEqual(body["llm_calls"], 1)
        self.assertEqual(len(seen_payloads), 1)
        for priv_key in ("private_desires", "chat_transcript", "diary", "api_key"):
            self.assertNotIn(priv_key, seen_payloads[0])

        plan = body["receipt"]["llm_day_plan"]
        titles = [b["title_cn"] for b in plan["blocks"]]
        self.assertEqual(titles, ["去旧书店逛逛"])
        self.assertNotIn("breakfast", plan["meals"])
        self.assertNotIn("lunch", plan["meals"])
        self.assertEqual(plan["meals"]["dinner"]["dish_cn"], "栗子山药素锅")

        # Verify dinner menu uses LLM veg pick and 15:00 projects LLM block
        proj_15 = routine.read_daily_living_projection(self.root, now_iso=_iso("15:00"))
        self.assertEqual(proj_15["current_activity"]["title_cn"], "去旧书店逛逛")
        self.assertEqual(proj_15["current_activity"]["source"], "llm_plan")
        self.assertIn("布袋子", proj_15["weather_outfit"]["carry_items_cn"])
        dinner_row = [m for m in proj_15["today_meals"] if m["slot"] == "dinner"][0]
        self.assertEqual(dinner_row["dish_cn"], "栗子山药素锅")

        # Check LifeRequestBudget ledger recorded reservation & usage
        budget_root = instance_paths.resolve_instance_paths(self.root).life_state_root
        snap = lrb.LifeRequestBudget(budget_root).view(now=datetime(2026, 11, 23, 9, 0, tzinfo=TZ_BJT))
        self.assertGreater(int(snap["utc_day_tokens"] or 0), 0)
        self.assertEqual(int(snap["utc_day_calls"] or 0), 1)

    def test_03_budget_exceeded_fails_closed_before_call_and_replan_keep_or_shift(self) -> None:
        called = {"n": 0}

        def _never_called(_ctx: dict[str, Any]) -> dict[str, Any]:
            called["n"] += 1
            return {"decision": "keep"}

        code_b, body_b = dl_view.mutate_v09_daily_living_view(
            self.root,
            {"action": "llm_plan_today"},
            actor_side="partner",
            now_iso=_iso("09:00"),
            llm_proposal_fn=_never_called,
            env={"NYA02_DAILY_TOKEN_BUDGET": "100"},
        )
        self.assertEqual(code_b, 429)
        self.assertEqual(called["n"], 0)
        self.assertEqual(body_b["reason_code"], lrb.REASON_DAILY_TOKEN_BUDGET)

        # Immediately try replan_now keep (previous 0-call failure did NOT impose cooldown)
        code_k, body_k = dl_view.mutate_v09_daily_living_view(
            self.root,
            {"action": "llm_replan_now"},
            actor_side="partner",
            now_iso=_iso("09:01"),
            llm_proposal_fn=lambda _ctx: {
                "decision": "keep",
                "thought_cn": "还是先顺着原本步调慢慢过",
                "usage": {"prompt_tokens": 50, "completion_tokens": 30, "total_tokens": 80},
            },
        )
        self.assertEqual(code_k, 200)
        self.assertEqual(body_k["llm_calls"], 1)
        self.assertEqual(body_k["receipt"]["decision"], "keep")
        self.assertIsNone(body_k["receipt"]["active_override"])
        self.assertEqual(body_k["data"]["llm_control"]["last_decision_cn"], "还是先顺着原本步调慢慢过")

        # After cooldown passes (20s > 15s), replan_now shift creates bounded llm_plan override
        code_s, body_s = dl_view.mutate_v09_daily_living_view(
            self.root,
            {"action": "llm_replan_now"},
            actor_side="partner",
            now_iso="2026-11-23T09:01:20+08:00",
            llm_proposal_fn=lambda _ctx: {
                "decision": "shift",
                "primitive": "meal_prep",
                "title_cn": "煮一壶姜枣茶",
                "detail_cn": "天凉了进厨房热一壶热饮",
                "location_cn": "厨房",
                "room_zone": "kitchen",
                "duration_minutes": 35,
                "thought_cn": "有点凉，热壶水暖一暖",
                "usage": {"prompt_tokens": 60, "completion_tokens": 40, "total_tokens": 100},
            },
        )
        self.assertEqual(code_s, 200)
        self.assertEqual(body_s["llm_calls"], 1)
        self.assertEqual(body_s["receipt"]["decision"], "shift")
        self.assertEqual(body_s["data"]["current_activity"]["title_cn"], "煮一壶姜枣茶")
        self.assertEqual(body_s["data"]["current_activity"]["source"], "llm_plan")

    def test_04_unconfigured_cooldown_daily_cap_and_secret_redaction(self) -> None:
        # Unconfigured returns 503 LLM_UNCONFIGURED with llm_calls == 0 and no cooldown
        with mock.patch.object(planner._adapter, "resolve_external_llm_config_zero_write", return_value={"configured": False}):
            c1, b1 = dl_view.mutate_v09_daily_living_view(
                self.root, {"action": "llm_plan_today"}, actor_side="partner", now_iso="2026-11-23T09:00:00+08:00"
            )
            self.assertEqual(c1, 503)
            self.assertEqual(b1["reason_code"], "LLM_UNCONFIGURED")

        # Transport error redacts secret API key
        class _BoomTransport:
            def __init__(self, **_kw: Any) -> None:
                pass

            def complete(self, **_kw: Any) -> Any:
                raise RuntimeError("upstream rejected sk-secret-xyz-99999 token")

        with mock.patch.object(
            planner._adapter,
            "resolve_external_llm_config_zero_write",
            return_value={
                "configured": True,
                "api_key": "sk-secret-xyz-99999",
                "base_url": "http://127.0.0.1:1/v1",
                "model_name": "test-m",
                "provider": "custom",
            },
        ), mock.patch.object(planner._pmt, "OpenAICompatibleTransport", _BoomTransport):
            c_err, b_err = dl_view.mutate_v09_daily_living_view(
                self.root, {"action": "llm_plan_today"}, actor_side="partner", now_iso="2026-11-23T09:00:02+08:00"
            )
            self.assertEqual(c_err, 502)
            self.assertNotIn("sk-secret-xyz-99999", json.dumps(b_err, ensure_ascii=False))
            self.assertNotIn("sk-secret-xyz-99999", (self.root / "life" / "v09_daily_living_state.json").read_text(encoding="utf-8"))

        # Cooldown check 3s after live attempt -> 429 LLM_COOLDOWN_ACTIVE
        c_cd, b_cd = dl_view.mutate_v09_daily_living_view(
            self.root,
            {"action": "llm_plan_today"},
            actor_side="partner",
            now_iso="2026-11-23T09:00:05+08:00",
            llm_proposal_fn=lambda _ctx: {"thought_cn": "x"},
        )
        self.assertEqual(c_cd, 429)
        self.assertEqual(b_cd["reason_code"], "LLM_COOLDOWN_ACTIVE")

        # Exhaust remaining 2 calls today (1 already counted by failed transport call -> total 3)
        for hh in ("09:01:00", "09:02:00"):
            c_ok, _ = dl_view.mutate_v09_daily_living_view(
                self.root,
                {"action": "llm_replan_now"},
                actor_side="partner",
                now_iso=f"2026-11-23T{hh}+08:00",
                llm_proposal_fn=lambda _ctx: {"decision": "keep", "thought_cn": "继续"},
            )
            self.assertEqual(c_ok, 200)

        c_cap, b_cap = dl_view.mutate_v09_daily_living_view(
            self.root,
            {"action": "llm_replan_now"},
            actor_side="partner",
            now_iso="2026-11-23T09:03:00+08:00",
            llm_proposal_fn=lambda _ctx: {"decision": "keep"},
        )
        self.assertEqual(c_cap, 429)
        self.assertEqual(b_cap["reason_code"], "LLM_DAILY_CAP_REACHED")

    def test_05_auto_plan_disabled_zero_write_and_enabled_once_per_day_while_get_stays_zero(self) -> None:
        routine.apply_daily_living_action(
            self.root, {"action": "bring_meal_treat", "treat_cn": "热豆浆"}, now_iso=_iso("07:50")
        )
        calls = {"n": 0}

        def _auto_fn(_ctx: dict[str, Any]) -> dict[str, Any]:
            calls["n"] += 1
            return {
                "blocks": [
                    {
                        "primitive": "focused_home",
                        "title_cn": "听音乐写手账",
                        "start_hm": "09:30",
                        "end_hm": "11:00",
                        "location_cn": "书桌",
                        "room_zone": "desk",
                    }
                ],
                "meals": {},
                "thought_cn": "今天慢慢整理手账",
            }

        before_disabled = _snap(self.root)
        self.assertIsNone(
            routine.maybe_auto_plan_today_with_llm(self.root, _iso("08:30"), llm_proposal_fn=_auto_fn)
        )
        self.assertEqual(_snap(self.root), before_disabled)
        self.assertEqual(calls["n"], 0)

        routine.apply_daily_living_action(
            self.root,
            {"action": "update_llm_control", "enabled": True, "auto_daily_plan": True},
            now_iso=_iso("08:35"),
        )
        # GET view stays 100% zero-write and llm_calls == 0 even when llm_control.enabled=True
        before_get = _snap(self.root)
        g_code, g_body = dl_view.read_v09_daily_living_view(self.root, now_iso=_iso("08:36"))
        self.assertEqual(g_code, 200)
        self.assertTrue(g_body["zero_write"])
        self.assertEqual(g_body["llm_calls"], 0)
        self.assertTrue(g_body["data"]["llm_control"]["enabled"])
        self.assertEqual(_snap(self.root), before_get)
        self.assertEqual(calls["n"], 0)

        auto_res = routine.maybe_auto_plan_today_with_llm(self.root, _iso("08:40"), llm_proposal_fn=_auto_fn)
        self.assertIsNotNone(auto_res)
        self.assertEqual(calls["n"], 1)

        # Repeated tick on the same day is zero-write None
        after_auto = _snap(self.root)
        self.assertIsNone(
            routine.maybe_auto_plan_today_with_llm(self.root, _iso("11:45"), llm_proposal_fn=_auto_fn)
        )
        self.assertEqual(_snap(self.root), after_auto)
        self.assertEqual(calls["n"], 1)


class OpenScheduleHygieneTests(unittest.TestCase):
    def test_pure_lf_utf8_zero_emoji_and_pronouns(self) -> None:
        targets = (
            REPO_ROOT / "components" / "life" / "scripts" / "v09_daily_living_llm_planner.py",
            REPO_ROOT / "tests" / "test_v09_daily_living_llm_and_open_schedule.py",
        )
        for path in targets:
            raw = path.read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), str(path))
            self.assertNotIn(b"\r\n", raw, str(path))
            text = raw.decode("utf-8")
            self.assertEqual([c for c in text if unicodedata.category(c) == "So"], [], str(path))
            for bad in (chr(0x5979), chr(0x4ED6), chr(0x5343) + chr(0x4EE3)):
                self.assertNotIn(bad, text, str(path))


if __name__ == "__main__":
    unittest.main()
