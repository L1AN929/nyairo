#!/usr/bin/env python3
"""v0.9 Visible Daily Living Routine Engine, HTTP View, Heartbeat & Brain Context Tests.

Covers Blueprint §6.1-6.4 with ``llm_calls == 0``:
1. Deterministic 24h phases (sleep, wash, meals, class, nap, study, free living)
   across weekday and weekend, with editable timetable & sleep rhythm.
2. Partner-allowed actions vs subject-only actions (403 for partner), strict
   ``HH:MM`` / ``start < end`` validation and the 6-course daily ceiling.
3. O(1) zero-write heartbeat: absent state stays 0-write, an idle tick returns
   ``None``, and a phase transition writes exactly once.
4. Real loopback ``PhoneHTTPServer`` GET & POST ``/api/phone/v09/daily-living``
   (CSRF 403, capability 403, subject-only 403).
5. ``chiyo_bundle/lived_context_bridge.py`` Calm Gate ``""`` on empty root,
   active ``v09_daily_living_line`` plus ``+2`` situational boost, and the
   strict full-file zero-pronoun / zero-name invariant.
6. ``phone_tool`` read-surface wiring, ``LIFE_UPDATE_SURFACES == 37``,
   ``soak_runner.GET_ROUTES == 24`` and pure-LF / UTF-8-no-BOM hygiene.
"""
from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import threading
import unicodedata
import unittest
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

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

from chiyo_bundle import lived_context_bridge as lcb  # noqa: E402
from chiyo_bundle import phone_tool  # noqa: E402
from components.life.scripts import v09_daily_living_routine as routine  # noqa: E402
from components.phone import capability as phone_capability  # noqa: E402
from components.phone import server as phone_server  # noqa: E402
from components.phone import service as phone_service  # noqa: E402
from components.phone import v09_daily_living_view as dl_view  # noqa: E402
from scripts import nyairo_day  # noqa: E402
from scripts import v02_wall_clock_soak as soak_runner  # noqa: E402

TZ_BJT_ISO = "+08:00"


def _iso(hhmm: str, day: str = "2026-11-23") -> str:
    return f"{day}T{hhmm}:00{TZ_BJT_ISO}"


def _snapshot_tree(root: Path) -> dict[str, tuple[int, int, str]]:
    snap: dict[str, tuple[int, int, str]] = {}
    if not root.exists():
        return snap
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root).as_posix()
        st = p.lstat()
        if p.is_file() and not p.is_symlink():
            snap[rel] = (int(st.st_size), int(st.st_mtime_ns), hashlib.sha256(p.read_bytes()).hexdigest())
        else:
            snap[rel] = (0, int(st.st_mtime_ns), "dir")
    return snap


def _sidecars(root: Path) -> list[str]:
    if not root.exists():
        return []
    return sorted(
        p.relative_to(root).as_posix()
        for p in root.rglob("*")
        if p.name.endswith(("-wal", "-shm", ".lock", ".tmp"))
    )


def _make_instance(root: Path) -> dict[str, Any]:
    return {
        "root": str(root),
        "subject": "chiyo.global",
        "world_home": str(root / "one-day" / "world-home"),
        "supply_socket": str(root / "run" / "supply.sock"),
        "private_items_artifact_id": "art_private_items",
        "artifact_grant_id": "grant_private_items",
        "workspace_id": "ws_default",
    }


def _http_json(
    url: str,
    *,
    method: str = "GET",
    body: Optional[dict[str, Any]] = None,
    headers: Optional[dict[str, str]] = None,
) -> tuple[int, dict[str, Any]]:
    req_headers = dict(headers or {})
    data_bytes: Optional[bytes] = None
    if body is not None:
        data_bytes = json.dumps(body, ensure_ascii=False).encode("utf-8")
        req_headers.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=data_bytes, headers=req_headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return int(resp.status), json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        raw = err.read().decode("utf-8", errors="replace")
        try:
            parsed = json.loads(raw)
        except Exception:
            parsed = {"raw": raw}
        return int(err.code), parsed


def _seed_sample_student_schedule(root: Path, now_iso: str = "2026-11-23T07:00:00+08:00") -> None:
    """Explicitly opt into a multi-day sample schedule for legacy scenario coverage."""

    week_plan = {
        1: [
            {
                "title_cn": "现代视觉与设计史",
                "start_hm": "10:00",
                "end_hm": "11:35",
                "primitive": "engaged_away",
                "kind": "in_class",
                "location_cn": "教学楼教室",
            },
            {
                "title_cn": "午休",
                "start_hm": "13:15",
                "end_hm": "13:55",
                "primitive": "napping",
                "kind": "afternoon_nap",
                "location_cn": "卧室",
                "room_zone": "bed",
            },
            {
                "title_cn": "色彩构成实验",
                "start_hm": "14:00",
                "end_hm": "15:35",
                "primitive": "engaged_away",
                "kind": "in_class",
                "location_cn": "教学楼教室",
            },
            {
                "title_cn": "自习",
                "start_hm": "16:15",
                "end_hm": "17:45",
                "primitive": "focused_home",
                "kind": "studying",
                "location_cn": "书桌",
                "room_zone": "desk",
            },
            {
                "title_cn": "晚间自习",
                "start_hm": "19:30",
                "end_hm": "21:00",
                "primitive": "focused_home",
                "kind": "studying",
                "location_cn": "书桌",
                "room_zone": "desk",
            },
        ],
        3: [
            {
                "title_cn": "图书馆自习",
                "start_hm": "16:00",
                "end_hm": "17:30",
                "primitive": "engaged_away",
                "kind": "library_study",
                "location_cn": "图书馆三楼",
            },
        ],
        4: [
            {
                "title_cn": "出门采购",
                "start_hm": "16:15",
                "end_hm": "17:15",
                "primitive": "casual_away",
                "kind": "errand_outing",
                "location_cn": "街角便利店与书街",
            },
        ],
        5: [
            {
                "title_cn": "社团活动",
                "start_hm": "15:00",
                "end_hm": "16:35",
                "primitive": "engaged_away",
                "kind": "club_activity",
                "location_cn": "画室社团工坊",
            },
        ],
        6: [
            {
                "title_cn": "出门采购",
                "start_hm": "10:30",
                "end_hm": "11:30",
                "primitive": "casual_away",
                "kind": "errand_outing",
                "location_cn": "街角便利店与书街",
            },
            {
                "title_cn": "社团活动",
                "start_hm": "14:00",
                "end_hm": "15:35",
                "primitive": "engaged_away",
                "kind": "club_activity",
                "location_cn": "画室社团工坊",
            },
        ],
        7: [
            {
                "title_cn": "图书馆自习",
                "start_hm": "10:00",
                "end_hm": "11:30",
                "primitive": "engaged_away",
                "kind": "library_study",
                "location_cn": "图书馆三楼",
            },
        ],
    }
    for wd, blocks in week_plan.items():
        routine.apply_daily_living_action(
            root,
            {"action": "update_schedule", "weekday": wd, "blocks": blocks},
            actor_side="partner",
            now_iso=now_iso,
        )


class DailyLivingPhaseTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="v09-dl-phase-")
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _kind(self, hhmm: str, day: str = "2026-11-23") -> str:
        projection = routine.read_daily_living_projection(self.root, now_iso=_iso(hhmm, day))
        return projection["current_activity"]["kind"]

    def test_01_empty_root_is_complete_and_zero_write(self) -> None:
        before = _snapshot_tree(self.root)
        projection = routine.read_daily_living_projection(self.root, now_iso=_iso("10:30"))
        self.assertFalse(projection["state_exists"])
        self.assertEqual(projection["local_date"], "2026-11-23")
        self.assertEqual(projection["local_hhmm"], "10:30")
        self.assertEqual(projection["weekday"], 1)
        self.assertEqual(projection["weekday_cn"], "周一")
        self.assertEqual(projection["sleep_rhythm"], routine.DEFAULT_SLEEP_RHYTHM)
        self.assertEqual(projection["weekly_timetable"]["1"], [])
        self.assertEqual(projection["current_activity"]["kind"], "free_living")
        self.assertEqual(projection["current_activity"]["primitive"], "free_home")
        self.assertIn("1", projection["weekly_timetable"])
        self.assertTrue(projection["timeline_slots"])
        for key in ("fullness_band", "fullness_cn", "sleepiness_band", "sleepiness_cn", "meals_count"):
            self.assertIn(key, projection["vitals"])
        self.assertEqual(_snapshot_tree(self.root), before)
        self.assertEqual(_sidecars(self.root), [])

    def test_02_all_phases_across_the_day(self) -> None:
        _seed_sample_student_schedule(self.root, _iso("07:00"))
        self.assertEqual(self._kind("02:00"), "sleeping")
        self.assertEqual(self._kind("07:40"), "morning_wash")
        self.assertEqual(self._kind("08:05"), "eating")
        self.assertEqual(self._kind("10:30"), "in_class")
        self.assertEqual(self._kind("12:20"), "eating")
        self.assertEqual(self._kind("13:30"), "afternoon_nap")
        self.assertEqual(self._kind("16:30"), "studying")
        self.assertEqual(self._kind("18:30"), "eating")
        self.assertEqual(self._kind("20:00"), "studying")
        self.assertEqual(self._kind("22:40"), "evening_wash")
        self.assertEqual(self._kind("23:40"), "sleeping")
        self.assertEqual(self._kind("09:00"), "free_living")

    def test_03_in_class_uses_timetable_and_campus_location(self) -> None:
        _seed_sample_student_schedule(self.root, _iso("07:00"))
        projection = routine.read_daily_living_projection(self.root, now_iso=_iso("10:30"))
        activity = projection["current_activity"]
        self.assertEqual(activity["course_title"], "现代视觉与设计史")
        self.assertTrue(activity["at_campus"])
        self.assertEqual(activity["location_id"], "campus_classroom")
        self.assertEqual(activity["location_cn"], "教学楼教室")
        self.assertEqual(activity["started_hm"], "10:00")
        self.assertEqual(activity["ends_hm"], "11:35")
        self.assertGreater(activity["remaining_minutes"], 0)
        self.assertTrue(0 <= activity["progress_pct"] <= 100)

    def test_04_weekend_is_class_free_with_late_wake(self) -> None:
        _seed_sample_student_schedule(self.root, _iso("07:00"))
        before_sleep = routine.read_daily_living_projection(self.root, now_iso=_iso("08:00", "2026-11-28"))
        self.assertEqual(before_sleep["weekday"], 6)
        self.assertEqual(before_sleep["current_activity"]["kind"], "sleeping")
        saturday = routine.read_daily_living_projection(self.root, now_iso=_iso("10:00", "2026-11-28"))
        self.assertEqual(saturday["current_activity"]["kind"], "free_living")
        self.assertFalse(saturday["current_activity"]["at_campus"])
        sunday = routine.read_daily_living_projection(self.root, now_iso=_iso("10:00", "2026-11-29"))
        self.assertEqual(sunday["current_activity"]["kind"], "library_study")
        self.assertTrue(sunday["current_activity"]["at_campus"])
        self.assertTrue(sunday["current_activity"]["away_from_home"])

    def test_05_timeline_statuses_are_ordered_and_bounded(self) -> None:
        _seed_sample_student_schedule(self.root, _iso("07:00"))
        projection = routine.read_daily_living_projection(self.root, now_iso=_iso("16:30"))
        slots = projection["timeline_slots"]
        self.assertTrue(all(slot["status"] in ("done", "active", "upcoming") for slot in slots))
        self.assertEqual(sum(1 for slot in slots if slot["status"] == "active"), 1)
        starts = [slot["start_hm"] for slot in slots]
        self.assertEqual(starts, sorted(starts))

    def test_06_all_thirteen_activity_kinds_across_the_week(self) -> None:
        _seed_sample_student_schedule(self.root, _iso("07:00"))
        # Fixed daily blocks (Monday 2026-11-23).
        prep = routine.read_daily_living_projection(self.root, now_iso=_iso("17:55"))
        self.assertEqual(prep["current_activity"]["kind"], "cooking_prep")
        self.assertFalse(prep["current_activity"]["away_from_home"])
        self.assertEqual(prep["current_activity"]["location_cn"], "厨房")
        shower = routine.read_daily_living_projection(self.root, now_iso=_iso("22:10"))
        self.assertEqual(shower["current_activity"]["kind"], "evening_shower")
        self.assertEqual(shower["current_activity"]["location_cn"], "洗手间")

        # Wednesday library study.
        wed = routine.read_daily_living_projection(self.root, now_iso=_iso("16:30", "2026-11-25"))
        self.assertEqual(wed["current_activity"]["kind"], "library_study")
        self.assertTrue(wed["current_activity"]["away_from_home"])
        self.assertEqual(wed["current_activity"]["location_id"], "campus_library")
        self.assertEqual(wed["current_activity"]["location_cn"], "图书馆三楼")

        # Thursday errand outing.
        thu = routine.read_daily_living_projection(self.root, now_iso=_iso("16:45", "2026-11-26"))
        self.assertEqual(thu["current_activity"]["kind"], "errand_outing")
        self.assertFalse(thu["current_activity"]["at_campus"])
        self.assertTrue(thu["current_activity"]["away_from_home"])
        self.assertEqual(thu["current_activity"]["location_cn"], "街角便利店与书街")

        # Friday club activity.
        fri = routine.read_daily_living_projection(self.root, now_iso=_iso("15:20", "2026-11-27"))
        self.assertEqual(fri["current_activity"]["kind"], "club_activity")
        self.assertTrue(fri["current_activity"]["away_from_home"])
        self.assertEqual(fri["current_activity"]["location_cn"], "画室社团工坊")

        # Saturday errand then club, Sunday library.
        sat_errand = routine.read_daily_living_projection(self.root, now_iso=_iso("11:00", "2026-11-28"))
        self.assertEqual(sat_errand["current_activity"]["kind"], "errand_outing")
        sat_club = routine.read_daily_living_projection(self.root, now_iso=_iso("14:30", "2026-11-28"))
        self.assertEqual(sat_club["current_activity"]["kind"], "club_activity")
        sun_lib = routine.read_daily_living_projection(self.root, now_iso=_iso("10:30", "2026-11-29"))
        self.assertEqual(sun_lib["current_activity"]["kind"], "library_study")

        kinds = {
            slot["kind"]
            for day, hhmm in (
                ("2026-11-23", "17:55"),
                ("2026-11-23", "22:10"),
                ("2026-11-25", "16:30"),
                ("2026-11-26", "16:45"),
                ("2026-11-27", "15:20"),
                ("2026-11-28", "11:00"),
                ("2026-11-29", "10:30"),
            )
            for slot in routine.read_daily_living_projection(
                self.root, now_iso=_iso(hhmm, day)
            )["timeline_slots"]
        }
        self.assertTrue(
            {
                "sleeping",
                "morning_wash",
                "eating",
                "in_class",
                "afternoon_nap",
                "studying",
                "evening_wash",
                "cooking_prep",
                "evening_shower",
                "library_study",
                "club_activity",
                "errand_outing",
            }
            <= kinds
        )
        free = routine.read_daily_living_projection(self.root, now_iso=_iso("09:00"))
        self.assertEqual(free["current_activity"]["kind"], "free_living")
        self.assertFalse(free["current_activity"]["away_from_home"])


class DailyLivingActionTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="v09-dl-action-")
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _apply(self, payload: dict[str, Any], *, side: str = "partner", hhmm: str = "12:20") -> dict[str, Any]:
        return routine.apply_daily_living_action(
            self.root, payload, actor_side=side, now_iso=_iso(hhmm)
        )

    def test_01_partner_treat_and_notes(self) -> None:
        receipt = self._apply({"action": "bring_meal_treat", "item_name_cn": "热豆浆", "note_cn": "趁热喝"}, hhmm="18:30")
        self.assertEqual(receipt["action"], "bring_meal_treat")
        self.assertEqual(receipt["treat"]["item_name_cn"], "热豆浆")
        self._apply({"action": "leave_sleep_note", "note_cn": "早点睡", "tuck_blanket": True}, hhmm="22:40")
        self._apply({"action": "leave_after_class_note", "note_cn": "下课来找我"}, hhmm="11:40")
        self._apply({"action": "quiet_study_company"}, hhmm="19:35")
        projection = routine.read_daily_living_projection(self.root, now_iso=_iso("22:40"))
        kinds = [note["kind"] for note in projection["partner_notes"]]
        self.assertIn("treat", kinds)
        self.assertIn("sleep_note", kinds)
        self.assertIn("after_class_note", kinds)
        self.assertIn("study_company", kinds)
        self.assertEqual(projection["vitals"]["treats_today"], 1)

    def test_02_sleep_note_never_interrupts_sleep(self) -> None:
        self._apply({"action": "leave_sleep_note", "note_cn": "盖好被子"}, hhmm="23:40")
        projection = routine.read_daily_living_projection(self.root, now_iso=_iso("23:45"))
        self.assertEqual(projection["current_activity"]["kind"], "sleeping")
        self.assertTrue(projection["current_activity"]["quiet_sleep"])

    def test_03_subject_only_actions_refuse_partner(self) -> None:
        for action in sorted(routine.SUBJECT_ONLY_ACTIONS):
            with self.assertRaises(routine.DailyLivingError) as ctx:
                self._apply({"action": action})
            self.assertEqual(ctx.exception.status_code, 403, action)
            self.assertEqual(ctx.exception.reason_code, "FORBIDDEN_ACTOR_SIDE", action)

    def test_04_subject_actions_drive_override(self) -> None:
        self._apply(
            {
                "action": "update_schedule",
                "weekday": 1,
                "blocks": [
                    {
                        "title_cn": "自习",
                        "start_hm": "16:15",
                        "end_hm": "17:45",
                        "primitive": "focused_home",
                        "kind": "studying",
                        "location_cn": "书桌",
                        "room_zone": "desk",
                    },
                    {
                        "title_cn": "晚间自习",
                        "start_hm": "19:30",
                        "end_hm": "21:00",
                        "primitive": "focused_home",
                        "kind": "studying",
                        "location_cn": "书桌",
                        "room_zone": "desk",
                    },
                ],
            },
            hhmm="16:00",
        )
        self._apply({"action": "start_study"}, side="subject", hhmm="16:30")
        projection = routine.read_daily_living_projection(self.root, now_iso=_iso("16:35"))
        self.assertEqual(projection["current_activity"]["kind"], "studying")
        self.assertEqual(projection["current_activity"]["started_hm"], "16:30")
        self._apply({"action": "finish_study"}, side="subject", hhmm="17:10")
        after = routine.read_daily_living_projection(self.root, now_iso=_iso("17:10"))
        self.assertEqual(after["current_activity"]["kind"], "studying")  # scheduled window remains
        self.assertGreaterEqual(after["vitals"]["study_done_today"], 1)

        self._apply({"action": "start_meal"}, side="subject", hhmm="12:20")
        eating = routine.read_daily_living_projection(self.root, now_iso=_iso("12:25"))
        self.assertEqual(eating["vitals"]["fullness_band"], "eating")
        self._apply({"action": "finish_meal"}, side="subject", hhmm="12:40")

        self._apply({"action": "take_nap"}, side="subject", hhmm="13:20")
        nap = routine.read_daily_living_projection(self.root, now_iso=_iso("13:25"))
        self.assertEqual(nap["current_activity"]["kind"], "afternoon_nap")

        self._apply({"action": "start_sleep"}, side="subject", hhmm="20:30")
        sleep = routine.read_daily_living_projection(self.root, now_iso=_iso("20:35"))
        self.assertEqual(sleep["current_activity"]["kind"], "sleeping")
        self._apply({"action": "wake_up"}, side="subject", hhmm="20:50")
        woke = routine.read_daily_living_projection(self.root, now_iso=_iso("20:55"))
        self.assertEqual(woke["current_activity"]["kind"], "studying")

    def test_05_attend_class_matches_timetable(self) -> None:
        self._apply(
            {
                "action": "update_timetable",
                "weekday": 1,
                "courses": [
                    {
                        "title": "现代视觉与设计史",
                        "start_hm": "10:00",
                        "end_hm": "11:35",
                        "location_cn": "教学楼教室",
                    }
                ],
            },
            hhmm="09:40",
        )
        self._apply({"action": "attend_class", "course_title": "现代视觉与设计史"}, side="subject", hhmm="09:50")
        projection = routine.read_daily_living_projection(self.root, now_iso=_iso("09:55"))
        activity = projection["current_activity"]
        self.assertEqual(activity["kind"], "in_class")
        self.assertEqual(activity["course_title"], "现代视觉与设计史")
        self.assertTrue(activity["at_campus"])
        with self.assertRaises(routine.DailyLivingError) as ctx:
            self._apply({"action": "attend_class", "course_title": "不存在的课"}, side="subject", hhmm="09:50")
        self.assertEqual(ctx.exception.status_code, 404)

    def test_06_strict_time_validation(self) -> None:
        with self.assertRaises(routine.DailyLivingError) as ctx:
            self._apply(
                {
                    "action": "update_timetable",
                    "weekday": 2,
                    "op": "add",
                    "course": {"title": "夜课", "start_hm": "25:00", "end_hm": "26:00"},
                }
            )
        self.assertEqual(ctx.exception.reason_code, "INVALID_TIME_FORMAT")

        with self.assertRaises(routine.DailyLivingError) as ctx:
            self._apply(
                {
                    "action": "update_timetable",
                    "weekday": 2,
                    "op": "add",
                    "course": {"title": "倒序课", "start_hm": "11:00", "end_hm": "10:00"},
                }
            )
        self.assertEqual(ctx.exception.reason_code, "INVALID_TIME_RANGE")

        with self.assertRaises(routine.DailyLivingError) as ctx:
            self._apply({"action": "update_sleep_rhythm", "wake_hm": "7:30"})
        self.assertEqual(ctx.exception.reason_code, "INVALID_TIME_FORMAT")

        with self.assertRaises(routine.DailyLivingError) as ctx:
            self._apply({"action": "update_timetable", "weekday": 9, "op": "add", "course": {}})
        self.assertEqual(ctx.exception.reason_code, "INVALID_FIELDS")

    def test_07_timetable_add_remove_replace_and_limit(self) -> None:
        add = self._apply(
            {
                "action": "update_timetable",
                "weekday": 3,
                "op": "add",
                "course": {"title": "夜读工坊", "start_hm": "19:00", "end_hm": "20:20", "location_cn": "图书馆"},
            }
        )
        self.assertEqual(add["courses"][-1]["title"], "夜读工坊")

        replaced = self._apply(
            {
                "action": "update_timetable",
                "weekday": 3,
                "op": "replace",
                "course": {"title": "夜读工坊", "start_hm": "19:30", "end_hm": "20:40", "location_cn": "图书馆"},
            }
        )
        target = [c for c in replaced["courses"] if c["title"] == "夜读工坊"][0]
        self.assertEqual(target["start_hm"], "19:30")

        removed = self._apply(
            {
                "action": "update_timetable",
                "weekday": 3,
                "op": "remove",
                "course": {"title": "夜读工坊"},
            }
        )
        self.assertNotIn("夜读工坊", [c["title"] for c in removed["courses"]])

        with self.assertRaises(routine.DailyLivingError) as ctx:
            self._apply(
                {"action": "update_timetable", "weekday": 3, "op": "remove", "course": {"title": "夜读工坊"}}
            )
        self.assertEqual(ctx.exception.status_code, 404)

        for index in range(6):
            self._apply(
                {
                    "action": "update_timetable",
                    "weekday": 6,
                    "op": "add",
                    "course": {
                        "title": f"周末课{index}",
                        "start_hm": f"{8 + index:02d}:00",
                        "end_hm": f"{8 + index:02d}:50",
                    },
                }
            )
        self.assertEqual(len(routine.read_daily_living_projection(self.root)["weekly_timetable"]["6"]), 6)
        with self.assertRaises(routine.DailyLivingError) as ctx:
            self._apply(
                {
                    "action": "update_timetable",
                    "weekday": 6,
                    "op": "add",
                    "course": {"title": "周末课6", "start_hm": "16:10", "end_hm": "17:00"},
                }
            )
        self.assertEqual(ctx.exception.reason_code, "TIMETABLE_LIMIT")

    def test_08_update_sleep_rhythm(self) -> None:
        receipt = self._apply(
            {"action": "update_sleep_rhythm", "wake_hm": "07:00", "sleep_hm": "23:00", "weekend_wake_hm": "08:00"}
        )
        self.assertEqual(receipt["sleep_rhythm"]["wake_hm"], "07:00")
        projection = routine.read_daily_living_projection(self.root, now_iso=_iso("07:10"))
        self.assertEqual(projection["current_activity"]["kind"], "morning_wash")

    def test_09_smuggled_actor_and_unknown_action(self) -> None:
        with self.assertRaises(routine.DailyLivingError) as ctx:
            self._apply({"action": "bring_meal_treat", "item_name_cn": "面包", "actor_side": "subject"})
        self.assertEqual(ctx.exception.reason_code, "SMUGGLED_ACTOR_FIELD")
        with self.assertRaises(routine.DailyLivingError) as ctx:
            self._apply({"action": "fly_to_moon"})
        self.assertEqual(ctx.exception.reason_code, "UNKNOWN_ACTION")

    def test_10_projection_reflects_timetable_edit(self) -> None:
        self._apply(
            {
                "action": "update_timetable",
                "weekday": 1,
                "op": "add",
                "course": {"title": "临时加课", "start_hm": "09:00", "end_hm": "09:50"},
            }
        )
        projection = routine.read_daily_living_projection(self.root, now_iso=_iso("09:20"))
        self.assertEqual(projection["current_activity"]["kind"], "in_class")
        self.assertEqual(projection["current_activity"]["course_title"], "临时加课")

    def test_11_new_subject_actions_are_guarded_and_away_accurate(self) -> None:
        cases = (
            ("go_to_library", "library_study", True, "图书馆三楼", "campus_library"),
            ("attend_club", "club_activity", True, "画室社团工坊", "campus_club"),
            ("go_errand_outing", "errand_outing", True, "街角便利店与书街", "town_errand"),
            ("prepare_meal", "cooking_prep", False, "厨房", "home_kitchen"),
            ("take_shower", "evening_shower", False, "洗手间", "home_bathroom"),
        )
        for action, kind, away, location_cn, location_id in cases:
            with self.assertRaises(routine.DailyLivingError) as ctx:
                self._apply({"action": action}, side="partner", hhmm="09:00")
            self.assertEqual(ctx.exception.status_code, 403, action)
            self.assertEqual(ctx.exception.reason_code, "FORBIDDEN_ACTOR_SIDE", action)

            with tempfile.TemporaryDirectory(prefix=f"v09-dl-{action}-") as tmp:
                root = Path(tmp)
                receipt = routine.apply_daily_living_action(
                    root,
                    {"action": action},
                    actor_side="subject",
                    now_iso=_iso("09:00"),
                )
                self.assertEqual(receipt["action"], action)
                projection = routine.read_daily_living_projection(root, now_iso=_iso("09:05"))
                activity = projection["current_activity"]
                self.assertEqual(activity["kind"], kind, action)
                self.assertEqual(activity["location_cn"], location_cn, action)
                self.assertEqual(activity["location_id"], location_id, action)
                self.assertEqual(activity["away_from_home"], away, action)

    def test_12_leave_outing_note_persists_and_validates(self) -> None:
        receipt = self._apply(
            {
                "action": "leave_outing_note",
                "note_cn": "外面风大，带把伞",
                "remind_umbrella": True,
            },
            hhmm="11:00",
        )
        self.assertEqual(receipt["action"], "leave_outing_note")
        self.assertTrue(receipt["remind_umbrella"])
        projection = routine.read_daily_living_projection(self.root, now_iso=_iso("11:05"))
        outing_notes = [n for n in projection["partner_notes"] if n["kind"] == "outing_note"]
        self.assertTrue(outing_notes)
        self.assertIn("外面风大", outing_notes[-1]["text_cn"])
        journal_kinds = [entry["kind"] for entry in projection["daily_journal"]]
        self.assertIn("outing_note", journal_kinds)

        with self.assertRaises(routine.DailyLivingError) as ctx:
            self._apply({"action": "leave_outing_note", "note_cn": ""}, hhmm="11:05")
        self.assertEqual(ctx.exception.status_code, 400)


class DailyLivingHeartbeatTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="v09-dl-hb-")
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_01_absent_state_is_zero_write_and_skips(self) -> None:
        before = _snapshot_tree(self.root)
        self.assertFalse(routine.check_daily_living_tick_needed_zero_write(self.root, _iso("10:30")))
        self.assertIsNone(routine.tick_daily_living_routine(self.root, _iso("10:30")))
        self.assertIsNone(nyairo_day._maybe_tick_v09_daily_living(self.root, _iso("10:30")))
        self.assertEqual(_snapshot_tree(self.root), before)
        self.assertEqual(_sidecars(self.root), [])

    def test_02_tick_writes_once_per_slot_then_idles(self) -> None:
        routine.apply_daily_living_action(
            self.root,
            {
                "action": "update_timetable",
                "weekday": 1,
                "courses": [{"title": "现代视觉与设计史", "start_hm": "10:00", "end_hm": "11:35", "location_cn": "教学楼教室"}],
            },
            now_iso=_iso("10:25"),
        )
        routine.apply_daily_living_action(
            self.root, {"action": "bring_meal_treat", "item_name_cn": "热汤"}, now_iso=_iso("10:30")
        )
        self.assertTrue(routine.check_daily_living_tick_needed_zero_write(self.root, _iso("10:30")))
        first = nyairo_day._maybe_tick_v09_daily_living(self.root, _iso("10:30"))
        self.assertIsNotNone(first)
        self.assertEqual(first["kind"], "in_class")
        self.assertTrue(first["disk_written"])

        snapshot = _snapshot_tree(self.root)
        self.assertIsNone(routine.tick_daily_living_routine(self.root, _iso("10:31")))
        self.assertIsNone(nyairo_day._maybe_tick_v09_daily_living(self.root, _iso("10:31")))
        self.assertEqual(_snapshot_tree(self.root), snapshot)

        transition = nyairo_day._maybe_tick_v09_daily_living(self.root, _iso("12:20"))
        self.assertIsNotNone(transition)
        self.assertEqual(transition["kind"], "eating")
        state = json.loads(routine.daily_living_state_path(self.root).read_text(encoding="utf-8"))
        self.assertEqual(state["last_tick_marker"]["kind"], "eating")

    def test_03_day_rollover_resets_counters(self) -> None:
        routine.apply_daily_living_action(
            self.root, {"action": "bring_meal_treat", "item_name_cn": "面包"}, now_iso=_iso("18:30")
        )
        nyairo_day._maybe_tick_v09_daily_living(self.root, _iso("18:30"))
        state = json.loads(routine.daily_living_state_path(self.root).read_text(encoding="utf-8"))
        self.assertEqual(state["day_counters"]["local_date"], "2026-11-23")
        self.assertGreaterEqual(int(state["day_counters"]["treats_today"]), 1)
        nyairo_day._maybe_tick_v09_daily_living(self.root, _iso("02:00", "2026-11-24"))
        state = json.loads(routine.daily_living_state_path(self.root).read_text(encoding="utf-8"))
        self.assertEqual(state["day_counters"]["local_date"], "2026-11-24")
        self.assertEqual(int(state["day_counters"]["treats_today"]), 0)


class DailyLivingHTTPTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="v09-dl-http-")
        self.root = Path(self._tmp.name)
        self.csrf = "csrf-v09-daily-living"
        self.clock_iso = _iso("10:30")
        token_str = "cap_v09_dl_test_token_0123456789abcdef0123456789"
        cap = phone_capability.Capability(
            token=token_str,
            subject="chiyo.global",
            endpoint="http://127.0.0.1:0",
            issued_at=self.clock_iso,
        )
        svc = phone_service.PhoneService(
            _make_instance(self.root),
            clock=lambda: self.clock_iso,
            world_clock=lambda: datetime.fromisoformat(self.clock_iso),
        )
        self.srv = phone_server.create_server(svc, csrf_token=self.csrf, port=0, capability=cap)
        self.thread = threading.Thread(target=self.srv.serve_forever, daemon=True)
        self.thread.start()
        host, port = self.srv.server_address
        self.base_url = f"http://{host}:{port}"
        self.cap_token = cap.token

    def tearDown(self) -> None:
        self.srv.shutdown()
        self.srv.server_close()
        self.thread.join(timeout=3)
        self._tmp.cleanup()

    def _partner_headers(self) -> dict[str, str]:
        return {"X-CSRF-Token": self.csrf}

    def _subject_headers(self) -> dict[str, str]:
        return {"X-CSRF-Token": self.csrf, "X-Phone-Capability": self.cap_token}

    def test_01_zero_write_get_empty_root(self) -> None:
        url = self.base_url + dl_view.ROUTE_V09_DAILY_LIVING
        before = _snapshot_tree(self.root)
        code, body = _http_json(url)
        self.assertEqual(code, 200)
        self.assertTrue(body["ok"])
        self.assertEqual(body["schema"], "phone.v09.daily_living.v1")
        self.assertEqual(body["view"], "partner")
        self.assertTrue(body["zero_write"])
        self.assertEqual(body["llm_calls"], 0)
        self.assertFalse(body["data"]["state_exists"])
        self.assertEqual(body["data"]["current_activity"]["kind"], "free_living")
        self.assertEqual(body["data"]["current_activity"]["primitive"], "free_home")
        self.assertEqual(_snapshot_tree(self.root), before)
        self.assertEqual(_sidecars(self.root), [])

        code_s, body_s = _http_json(url, headers={"X-Phone-Capability": self.cap_token})
        self.assertEqual(code_s, 200)
        self.assertEqual(body_s["view"], "subject")
        self.assertEqual(_snapshot_tree(self.root), before)

        code_q, body_q = _http_json(url + "?x=1")
        self.assertEqual(code_q, 400)
        self.assertEqual(body_q.get("reason_code"), "UNKNOWN_QUERY")

    def test_02_csrf_and_capability_guards(self) -> None:
        url = self.base_url + dl_view.ROUTE_V09_DAILY_LIVING
        code, _ = _http_json(
            url, method="POST", body={"action": "bring_meal_treat", "item_name_cn": "热豆浆"}
        )
        self.assertEqual(code, 403)
        code, _ = _http_json(
            url,
            method="POST",
            headers={"X-CSRF-Token": self.csrf, "X-Phone-Capability": "bad-token-9999"},
            body={"action": "bring_meal_treat", "item_name_cn": "热豆浆"},
        )
        self.assertEqual(code, 403)

    def test_03_partner_post_then_subject_only_403(self) -> None:
        url = self.base_url + dl_view.ROUTE_V09_DAILY_LIVING
        code, body = _http_json(
            url,
            method="POST",
            headers=self._partner_headers(),
            body={"action": "bring_meal_treat", "item_name_cn": "热豆浆", "note_cn": "趁热喝"},
        )
        self.assertEqual(code, 200)
        self.assertTrue(body["ok"])
        self.assertEqual(body["action"], "bring_meal_treat")
        self.assertEqual(body["data"]["vitals"]["treats_today"], 1)

        code, body = _http_json(
            url,
            method="POST",
            headers=self._partner_headers(),
            body={"action": "start_study"},
        )
        self.assertEqual(code, 403)
        self.assertEqual(body.get("reason_code"), "FORBIDDEN_ACTOR_SIDE")

        code, body = _http_json(
            url,
            method="POST",
            headers=self._subject_headers(),
            body={"action": "start_study"},
        )
        self.assertEqual(code, 200)
        self.assertEqual(body["data"]["current_activity"]["kind"], "studying")
        self.assertEqual(body["view"], "subject")

        code, body = _http_json(
            url,
            method="POST",
            headers=self._partner_headers(),
            body={"action": "update_timetable", "weekday": 2, "op": "add", "course": {"title": "x", "start_hm": "12:00", "end_hm": "11:00"}},
        )
        self.assertEqual(code, 400)
        self.assertEqual(body.get("reason_code"), "INVALID_TIME_RANGE")

    def test_04_smuggled_actor_and_empty_body(self) -> None:
        url = self.base_url + dl_view.ROUTE_V09_DAILY_LIVING
        code, body = _http_json(
            url,
            method="POST",
            headers=self._partner_headers(),
            body={"action": "bring_meal_treat", "item_name_cn": "面包", "actor_side": "subject"},
        )
        self.assertEqual(code, 400)
        self.assertEqual(body.get("reason_code"), "SMUGGLED_ACTOR_FIELD")
        code, _ = _http_json(url, method="POST", headers=self._partner_headers(), body={})
        self.assertEqual(code, 400)

    def test_05_desktop_go_alias_payloads(self) -> None:
        url = self.base_url + dl_view.ROUTE_V09_DAILY_LIVING
        code, body = _http_json(
            url,
            method="POST",
            headers=self._partner_headers(),
            body={"action": "bring_meal_treat", "treat_cn": "烤红薯", "note_cn": "暖手的"},
        )
        self.assertEqual(code, 200)
        self.assertEqual(body["data"]["vitals"]["treats_today"], 1)
        self.assertTrue(
            any("烤红薯" in str(n.get("text_cn") or "") for n in body["data"].get("partner_notes", []))
        )

        code, body = _http_json(
            url,
            method="POST",
            headers=self._partner_headers(),
            body={
                "action": "update_sleep_rhythm",
                "wake_hhmm": "07:15",
                "sleep_hhmm": "23:20",
                "weekend_wake_hhmm": "08:30",
            },
        )
        self.assertEqual(code, 200)
        rhythm = body["data"]["sleep_rhythm"]
        self.assertEqual(rhythm["wake_hm"], "07:15")
        self.assertEqual(rhythm["sleep_hm"], "23:20")
        self.assertEqual(rhythm["weekend_wake_hm"], "08:30")

        code, body = _http_json(
            url,
            method="POST",
            headers=self._partner_headers(),
            body={
                "action": "update_timetable",
                "weekday": "周三",
                "courses": [
                    {
                        "title_cn": "结构构成",
                        "start_hhmm": "09:00",
                        "end_hhmm": "10:35",
                        "place_cn": "美院302",
                    }
                ],
            },
        )
        self.assertEqual(code, 200)
        wed = body["data"]["weekly_timetable"]["3"]
        self.assertEqual(len(wed), 1)
        self.assertEqual(wed[0]["title"], "结构构成")
        self.assertEqual(wed[0]["start_hm"], "09:00")
        self.assertEqual(wed[0]["end_hm"], "10:35")
        self.assertEqual(wed[0]["location_cn"], "美院302")

    def test_06_deeply_nested_payload_is_rejected(self) -> None:
        url = self.base_url + dl_view.ROUTE_V09_DAILY_LIVING
        payload: dict[str, Any] = {"action": "bring_meal_treat", "item_name_cn": "热豆浆"}
        node = payload
        for _ in range(12):
            child: dict[str, Any] = {}
            node["nested"] = child
            node = child
        code, body = _http_json(
            url, method="POST", headers=self._partner_headers(), body=payload
        )
        self.assertEqual(code, 400)
        self.assertEqual(body.get("reason_code"), "JSON_TOO_DEEP")

    def test_07_concurrent_treats_and_outing_notes_keep_counters_exact(self) -> None:
        url = self.base_url + dl_view.ROUTE_V09_DAILY_LIVING
        errors: list[str] = []

        def _worker(index: int) -> None:
            code, body = _http_json(
                url,
                method="POST",
                headers=self._partner_headers(),
                body={"action": "bring_meal_treat", "item_name_cn": f"点心{index}"},
            )
            if code != 200:
                errors.append(f"treat {index}: {code} {body.get('reason_code')}")
            code, body = _http_json(
                url,
                method="POST",
                headers=self._partner_headers(),
                body={"action": "leave_outing_note", "note_cn": f"出门留言{index}"},
            )
            if code != 200:
                errors.append(f"note {index}: {code} {body.get('reason_code')}")

        threads = [threading.Thread(target=_worker, args=(i,)) for i in range(10)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=10)
        self.assertEqual(errors, [])

        state = json.loads(routine.daily_living_state_path(self.root).read_text(encoding="utf-8"))
        self.assertEqual(len(state["treats"]), 10)
        outing_notes = [n for n in state["partner_notes"] if n.get("kind") == "outing_note"]
        self.assertEqual(len(outing_notes), 10)
        projection = routine.read_daily_living_projection(self.root, now_iso=self.clock_iso)
        self.assertEqual(projection["vitals"]["treats_today"], 10)


class DailyLivingEnrichmentTest(unittest.TestCase):
    MEAT_MARKERS = ("肉", "猪", "牛", "羊", "鱼", "虾", "蟹", "鸭", "鹅", "火腿", "培根", "排骨")

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="v09-dl-enrich-")
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_01_today_meals_vegetarian_and_zero_write(self) -> None:
        before = _snapshot_tree(self.root)
        projection = routine.read_daily_living_projection(self.root, now_iso=_iso("12:20"))
        self.assertEqual(_snapshot_tree(self.root), before)
        self.assertEqual(_sidecars(self.root), [])

        meals = projection["today_meals"]
        slots = {meal["slot"] for meal in meals}
        self.assertTrue({"breakfast", "lunch", "dinner"} <= slots)
        for meal in meals:
            for key in ("slot", "label_cn", "dish_cn", "flavor_note_cn", "status", "time_hm"):
                self.assertIn(key, meal)
            for marker in self.MEAT_MARKERS:
                self.assertNotIn(marker, meal["dish_cn"], meal)
        lunch = [meal for meal in meals if meal["slot"] == "lunch"][0]
        self.assertEqual(lunch["status"], "active")

    def test_02_today_meals_use_world_storefront_accent(self) -> None:
        world_dir = self.root / "world"
        world_dir.mkdir()
        (world_dir / "storefront_catalog.json").write_text(
            json.dumps(
                {
                    "storefronts": [
                        {
                            "name_cn": "街角面包房",
                            "items": [{"item_name_cn": "桂花米糕", "aroma_cn": "桂花清甜、米香柔软"}],
                        }
                    ]
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        before = _snapshot_tree(self.root)
        projection = routine.read_daily_living_projection(self.root, now_iso=_iso("12:20"))
        self.assertEqual(_snapshot_tree(self.root), before)
        accents = [
            meal
            for meal in projection["today_meals"]
            if meal["dish_cn"] == "桂花米糕" and meal["flavor_note_cn"] == "桂花清甜、米香柔软"
        ]
        self.assertEqual(len(accents), 1)
        self.assertEqual(accents[0]["label_cn"], "街角小食")

    def test_03_weather_outfit_default_seasonal_is_zero_write(self) -> None:
        before = _snapshot_tree(self.root)
        projection = routine.read_daily_living_projection(self.root, now_iso=_iso("12:20"))
        self.assertEqual(_snapshot_tree(self.root), before)
        weather = projection["weather_outfit"]
        self.assertEqual(weather["source"], "default_seasonal")
        self.assertEqual(weather["weather_cn"], "微凉晴朗")
        self.assertIn("8-15", weather["temperature_band_cn"])
        self.assertEqual(weather["outfit_cn"], "米色针织开衫配长裤")
        self.assertIn("钥匙", weather["carry_items_cn"])
        self.assertIn("保温杯", weather["carry_items_cn"])
        self.assertNotIn("校园卡", weather["carry_items_cn"])
        self.assertNotIn("随身速写本", weather["carry_items_cn"])
        self.assertFalse(weather["umbrella_needed"])
        self.assertNotIn("折叠晴雨伞", weather["carry_items_cn"])

    def test_04_weather_outfit_uses_instance_file(self) -> None:
        world_dir = self.root / "world"
        world_dir.mkdir()
        (world_dir / "weather_state.json").write_text(
            json.dumps(
                {
                    "weather_cn": "小雨转阴",
                    "temperature_band_cn": "10-14 度 微凉",
                    "outfit_cn": "防水外套配长裤",
                    "carry_items_cn": ["校园卡", "保温杯"],
                    "umbrella_needed": True,
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        before = _snapshot_tree(self.root)
        projection = routine.read_daily_living_projection(self.root, now_iso=_iso("12:20"))
        self.assertEqual(_snapshot_tree(self.root), before)
        weather = projection["weather_outfit"]
        self.assertEqual(weather["source"], "instance_weather")
        self.assertEqual(weather["weather_cn"], "小雨转阴")
        self.assertEqual(weather["outfit_cn"], "防水外套配长裤")
        self.assertTrue(weather["umbrella_needed"])
        self.assertIn("折叠晴雨伞", weather["carry_items_cn"])

    def test_05_daily_journal_is_ordered_and_zero_write(self) -> None:
        self.assertEqual(routine.read_daily_living_projection(self.root, now_iso=_iso("18:30"))["daily_journal"], [])
        routine.apply_daily_living_action(
            self.root, {"action": "bring_meal_treat", "item_name_cn": "热豆浆"}, now_iso=_iso("09:30"),
        )
        routine.apply_daily_living_action(
            self.root, {"action": "start_activity", "primitive": "focused_home", "title_cn": "整理纸张"},
            actor_side="subject", now_iso=_iso("11:00"),
        )
        current = routine.read_daily_living_projection(self.root, now_iso=_iso("11:19"))["current_activity"]
        routine.apply_daily_living_action(
            self.root, {"action": "finish_activity", "activity_id": current["activity_id"]},
            actor_side="subject", now_iso=_iso("11:20"),
        )
        before = _snapshot_tree(self.root)
        projection = routine.read_daily_living_projection(self.root, now_iso=_iso("18:30"))
        self.assertEqual(_snapshot_tree(self.root), before)
        journal = projection["daily_journal"]
        self.assertTrue(journal)
        self.assertLessEqual(len(journal), 20)
        times = [entry["time_hm"] for entry in journal]
        self.assertEqual(times, sorted(times))
        titles = [entry["title_cn"] for entry in journal]
        self.assertEqual(titles, ["收到点心", "完成「整理纸张」"])
        for entry in journal:
            for key in ("time_hm", "kind", "title_cn", "detail_cn"):
                self.assertIn(key, entry)

    def test_06_daily_journal_merges_recorded_partner_events(self) -> None:
        routine.apply_daily_living_action(
            self.root,
            {"action": "bring_meal_treat", "item_name_cn": "热豆浆", "note_cn": "趁热喝"},
            now_iso=_iso("11:00"),
        )
        routine.apply_daily_living_action(
            self.root,
            {"action": "leave_outing_note", "note_cn": "路上慢一点"},
            now_iso=_iso("11:20"),
        )
        projection = routine.read_daily_living_projection(self.root, now_iso=_iso("18:30"))
        kinds = [entry["kind"] for entry in projection["daily_journal"]]
        self.assertIn("treat", kinds)
        self.assertIn("outing_note", kinds)
        treat_entry = [e for e in projection["daily_journal"] if e["kind"] == "treat"][0]
        self.assertIn("热豆浆", treat_entry["detail_cn"])
        note_entry = [e for e in projection["daily_journal"] if e["kind"] == "outing_note"][0]
        self.assertIn("路上慢一点", note_entry["detail_cn"])

    def test_07_midnight_rollover_populates_yesterday_summary(self) -> None:
        fresh = routine.read_daily_living_projection(self.root, now_iso=_iso("08:00", "2026-11-24"))
        self.assertEqual(fresh["yesterday_journal_summary"], "")

        routine.apply_daily_living_action(
            self.root,
            {"action": "bring_meal_treat", "item_name_cn": "热汤"},
            now_iso=_iso("18:30", "2026-11-23"),
        )
        routine.apply_daily_living_action(
            self.root,
            {"action": "leave_outing_note", "note_cn": "明天见"},
            now_iso=_iso("08:00", "2026-11-24"),
        )
        projection = routine.read_daily_living_projection(self.root, now_iso=_iso("08:05", "2026-11-24"))
        self.assertEqual(projection["local_date"], "2026-11-24")
        summary = projection["yesterday_journal_summary"]
        self.assertTrue(summary)
        self.assertIn("2026-11-23", summary)
        state = json.loads(routine.daily_living_state_path(self.root).read_text(encoding="utf-8"))
        self.assertIn("2026-11-23", state["journal_history"])
        self.assertTrue(state["journal_history"]["2026-11-23"])


class DailyLivingBridgeTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="v09-dl-bridge-")
        self.home = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_01_calm_gate_on_empty_root(self) -> None:
        before = _snapshot_tree(self.home)
        self.assertEqual(lcb.render_lived_companion_context(self.home, {}), "")
        self.assertEqual(_snapshot_tree(self.home), before)

    def test_02_active_line_and_boost(self) -> None:
        (self.home / "phone").mkdir()
        routine.apply_daily_living_action(
            self.home,
            {
                "action": "update_timetable",
                "weekday": 1,
                "courses": [{"title": "现代视觉与设计史", "start_hm": "10:00", "end_hm": "11:35", "location_cn": "教学楼教室"}],
            },
            now_iso=_iso("10:15"),
        )
        routine.apply_daily_living_action(
            self.home, {"action": "bring_meal_treat", "item_name_cn": "热豆浆"}, now_iso=_iso("10:20")
        )
        rendered = lcb.render_lived_companion_context(
            self.home, {}, incoming_text="今天上课累吗？", now_iso=_iso("10:20")
        )
        self.assertIn("此刻作息", rendered)
        self.assertIn("《现代视觉与设计史》", rendered)
        self.assertLessEqual(len(rendered), lcb.MAX_LIVED_CONTEXT_CHARS)
        line = "- 此刻作息：正在教学楼教室上《现代视觉与设计史》（10:00-11:35）；半饱、精力清醒"
        self.assertEqual(lcb._situation_boost("v09_daily_living_line", line, "今天上课累吗"), 2)
        self.assertEqual(lcb._situation_boost("v09_daily_living_line", line, "今天天气不错"), 0)

    def test_03_zero_pronoun_and_name_invariant(self) -> None:
        text = (REPO_ROOT / "chiyo_bundle" / "lived_context_bridge.py").read_text(encoding="utf-8")
        self.assertNotIn("\u5979", text)
        self.assertNotIn("\u4ed6", text)
        self.assertNotIn("\u5343\u4ee3", text)
        self.assertEqual(lcb.MAX_LIVED_CONTEXT_CHARS, 2800)


class DailyLivingWiringTest(unittest.TestCase):
    def test_01_phone_tool_read_surface(self) -> None:
        self.assertEqual(phone_tool.READ_ACTIONS["daily_living"], "/api/phone/v09/daily-living")
        self.assertIn("daily_living", phone_tool._SUBJECT_VIEW_READ_ACTIONS)
        self.assertEqual(len(phone_tool.LIFE_UPDATE_SURFACES), 37)
        self.assertNotIn("daily_living", phone_tool.LIFE_UPDATE_SURFACES)
        schema_desc = phone_tool.PHONE_TOOL_SCHEMA["description"]
        self.assertIn("daily_living", schema_desc)
        enum_desc = phone_tool.PHONE_TOOL_SCHEMA["parameters"]["properties"]["action"]["description"]
        self.assertIn("daily_living", enum_desc)

    def test_02_soak_route_ceiling_unchanged(self) -> None:
        self.assertEqual(len(soak_runner.GET_ROUTES), 24)
        self.assertNotIn("/api/phone/v09/daily-living", soak_runner.GET_ROUTES)
        self.assertEqual(phone_server.PhoneHTTPServer.request_queue_size, 128)

    def test_03_zero_write_view_module_contract(self) -> None:
        with tempfile.TemporaryDirectory(prefix="v09-dl-view-") as tmp:
            root = Path(tmp)
            code, body = dl_view.read_v09_daily_living_view(root, now_iso=_iso("10:30"))
            self.assertEqual(code, 200)
            self.assertEqual(body["schema"], "phone.v09.daily_living.v1")
            self.assertTrue(body["zero_write"])
            code, body = dl_view.mutate_v09_daily_living_view(
                root, {"action": "start_meal"}, actor_side="partner", now_iso=_iso("12:20")
            )
            self.assertEqual(code, 403)
            self.assertEqual(body["reason_code"], "FORBIDDEN_ACTOR_SIDE")


class DailyLivingWave4HardeningTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="v09-w4-dl-")
        self.root = Path(self._tmp.name)
        (self.root / "phone").mkdir(parents=True, exist_ok=True)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_01_post_midnight_sleep_rhythm_not_trapped_24h(self) -> None:
        routine.apply_daily_living_action(
            self.root,
            {"action": "update_sleep_rhythm", "wake_hm": "07:30", "sleep_hm": "00:30"},
            actor_side="partner",
            now_iso=_iso("14:00"),
        )
        asleep = routine.read_daily_living_projection(self.root, now_iso=_iso("02:00", day="2026-11-24"))
        self.assertEqual(asleep["current_activity"]["kind"], "sleeping")
        self.assertEqual(asleep["current_activity"]["ends_hm"], "07:30")

        afternoon = routine.read_daily_living_projection(self.root, now_iso=_iso("14:00", day="2026-11-24"))
        self.assertNotEqual(afternoon["current_activity"]["kind"], "sleeping")

        shower = routine.read_daily_living_projection(self.root, now_iso=_iso("22:15", day="2026-11-24"))
        self.assertEqual(shower["current_activity"]["kind"], "evening_shower")
        wash = routine.read_daily_living_projection(self.root, now_iso=_iso("22:45", day="2026-11-24"))
        self.assertEqual(wash["current_activity"]["kind"], "evening_wash")
        kinds = [slot["kind"] for slot in shower["timeline_slots"]]
        for expected in ("evening_shower", "evening_wash", "sleeping"):
            self.assertIn(expected, kinds)

    def test_02_yesterday_notes_excluded_and_flags_preserved(self) -> None:
        routine.apply_daily_living_action(
            self.root,
            {"action": "bring_meal_treat", "treat_cn": "热豆浆"},
            actor_side="partner",
            now_iso=_iso("18:30", day="2026-11-23"),
        )
        routine.apply_daily_living_action(
            self.root,
            {"action": "leave_outing_note", "note_cn": "下雨记得带伞", "remind_umbrella": True},
            actor_side="partner",
            now_iso=_iso("19:00", day="2026-11-23"),
        )
        same_day = routine.read_daily_living_projection(self.root, now_iso=_iso("19:30", day="2026-11-23"))
        outing_notes = [n for n in same_day["partner_notes"] if n.get("kind") == "outing_note"]
        self.assertEqual(len(outing_notes), 1)
        self.assertTrue(outing_notes[0].get("remind_umbrella"))

        next_day = routine.read_daily_living_projection(self.root, now_iso=_iso("09:00", day="2026-11-24"))
        self.assertEqual(next_day["partner_notes"], [])

    def test_03_duration_bool_weekday_opkey_and_uppercase_phone_tool(self) -> None:
        comp = routine.apply_daily_living_action(
            self.root,
            {"action": "quiet_study_company", "note_cn": "安静陪你", "duration_minutes": 45},
            actor_side="partner",
            now_iso=_iso("16:40"),
        )
        self.assertEqual(comp.get("duration_minutes"), 45)
        with self.assertRaises(routine.DailyLivingError) as dur_err:
            routine.apply_daily_living_action(
                self.root,
                {"action": "quiet_study_company", "duration_minutes": True},
                actor_side="partner",
                now_iso=_iso("16:45"),
            )
        self.assertEqual(dur_err.exception.reason_code, "INVALID_FIELDS")

        with self.assertRaises(routine.DailyLivingError) as wk_err:
            routine.apply_daily_living_action(
                self.root,
                {"action": "update_timetable", "weekday": True, "courses": []},
                actor_side="partner",
                now_iso=_iso("16:50"),
            )
        self.assertEqual(wk_err.exception.reason_code, "INVALID_FIELDS")

        before_meals = routine.read_daily_living_projection(self.root, now_iso=_iso("12:14"))["vitals"]["meals_today"]
        first = routine.apply_daily_living_action(
            self.root,
            {"action": "start_meal", "dish_cn": "番茄鸡蛋面", "operation_key": "op_w4_meal_1"},
            actor_side="subject",
            now_iso=_iso("12:15"),
        )
        self.assertEqual(first["action"], "start_meal")
        meals_after_first = routine.read_daily_living_projection(self.root, now_iso=_iso("12:15"))["vitals"]["meals_today"]
        self.assertGreaterEqual(meals_after_first, before_meals)
        replay = routine.apply_daily_living_action(
            self.root,
            {"action": "start_meal", "dish_cn": "番茄鸡蛋面", "operation_key": "op_w4_meal_1"},
            actor_side="subject",
            now_iso=_iso("12:16"),
        )
        self.assertTrue(replay.get("idempotent_replay"))
        meals_after_replay = routine.read_daily_living_projection(self.root, now_iso=_iso("12:16"))["vitals"]["meals_today"]
        self.assertEqual(meals_after_replay, meals_after_first)

        _endpoint, prepared_body, _key = phone_tool._prepare_v09_action(
            "v09_daily_living_act",
            {"payload": {"action": "START_MEAL", "dish_cn": "小米粥"}},
            "op_w4_case",
        )
        self.assertEqual(prepared_body["action"], "start_meal")


class DailyLivingWave6PreviewAndHabitsTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="v09-w6-dl-")
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _project(self, hhmm: str, day: str = "2026-11-23") -> dict[str, Any]:
        return routine.read_daily_living_projection(self.root, now_iso=_iso(hhmm, day))

    def test_01_next_activity_daytime_preview(self) -> None:
        routine.apply_daily_living_action(
            self.root,
            {
                "action": "update_timetable",
                "weekday": 1,
                "courses": [{"title": "现代视觉与设计史", "start_hm": "10:00", "end_hm": "11:35", "location_cn": "教学楼教室"}],
            },
            now_iso=_iso("08:50"),
        )
        preview = self._project("09:00")["next_activity"]
        self.assertEqual(preview["kind"], "in_class")
        self.assertEqual(preview["start_hm"], "10:00")
        self.assertEqual(preview["minutes_until"], 60)
        self.assertFalse(preview["is_tomorrow"])
        self.assertTrue(preview["course_title"])

        after_class = self._project("10:30")["next_activity"]
        self.assertEqual(after_class["kind"], "eating")
        self.assertEqual(after_class["start_hm"], "12:00")
        self.assertEqual(after_class["minutes_until"], 90)
        self.assertFalse(after_class["is_tomorrow"])
        self.assertIsNone(after_class["course_title"])

    def test_02_next_activity_sleeping_transitions(self) -> None:
        # Monday 23:30 is already asleep -> next is Tuesday morning wash.
        tomorrow = self._project("23:30")["next_activity"]
        self.assertEqual(tomorrow["kind"], "morning_wash")
        self.assertEqual(tomorrow["start_hm"], "07:30")
        self.assertEqual(tomorrow["minutes_until"], (24 * 60 - 23 * 60 - 30) + 7 * 60 + 30)
        self.assertTrue(tomorrow["is_tomorrow"])
        self.assertGreaterEqual(tomorrow["minutes_until"], 1)

        # Early Tuesday 02:00 still belongs to the same calendar morning.
        same_day = self._project("02:00", day="2026-11-24")["next_activity"]
        self.assertEqual(same_day["kind"], "morning_wash")
        self.assertEqual(same_day["start_hm"], "07:30")
        self.assertEqual(same_day["minutes_until"], 5 * 60 + 30)
        self.assertFalse(same_day["is_tomorrow"])

        # Friday 23:30 falls back to Saturday's weekend wake time.
        weekend = self._project("23:30", day="2026-11-27")["next_activity"]
        self.assertEqual(weekend["start_hm"], "08:30")
        self.assertTrue(weekend["is_tomorrow"])

    def test_03_rhythm_habits_absent_is_empty_zero_write(self) -> None:
        before = _snapshot_tree(self.root)
        projection = self._project("10:30")
        self.assertFalse(projection["state_exists"])
        self.assertEqual(
            projection["rhythm_habits"],
            {
                "recorded_days": 0,
                "study_streak_days": 0,
                "active_streak_days": 0,
                "late_sleeper": False,
                "favorite_treat_cn": "",
                "meals_regular_cn": "",
            },
        )
        self.assertEqual(_snapshot_tree(self.root), before)
        self.assertEqual(_sidecars(self.root), [])

    def test_04_rhythm_habits_from_in_memory_history(self) -> None:
        state = {
            "schema": routine.SCHEMA,
            "sleep_rhythm": {
                "wake_hm": "07:30",
                "sleep_hm": "00:20",
                "weekend_wake_hm": "08:30",
            },
            "journal_history": {
                "2026-11-23": [
                    {"kind": "studying", "receipt_ref": "activity_finish:study_23"},
                    {"kind": "eating", "receipt_ref": "activity_finish:meal_23_1"},
                    {"kind": "eating", "receipt_ref": "activity_finish:meal_23_2"},
                    {"kind": "eating", "receipt_ref": "activity_finish:meal_23_3"},
                ],
                "2026-11-22": [
                    {"kind": "library_study", "receipt_ref": "activity_finish:study_22"},
                    {"kind": "eating", "receipt_ref": "activity_finish:meal_22_1"},
                    {"kind": "eating", "receipt_ref": "activity_finish:meal_22_2"},
                    {"kind": "eating", "receipt_ref": "activity_finish:meal_22_3"},
                ],
                "2026-11-21": [
                    {"kind": "studying", "receipt_ref": "activity_finish:study_21"},
                    {"kind": "eating", "receipt_ref": "activity_finish:meal_21_1"},
                    {"kind": "eating", "receipt_ref": "activity_finish:meal_21_2"},
                    {"kind": "eating", "receipt_ref": "activity_finish:meal_21_3"},
                ],
            },
            "treats": [
                {"item_name_cn": "热豆浆", "recorded_at": "2026-11-21T10:00:00+08:00"},
                {"item_name_cn": "红豆包", "recorded_at": "2026-11-22T10:00:00+08:00"},
                {"item_name_cn": "热豆浆", "recorded_at": "2026-11-23T10:00:00+08:00"},
            ],
        }
        (self.root / "life").mkdir(parents=True, exist_ok=True)
        (self.root / "life" / "v09_daily_living_state.json").write_text(
            json.dumps(state, ensure_ascii=False), encoding="utf-8"
        )
        habits = self._project("23:30")["rhythm_habits"]
        self.assertEqual(habits["recorded_days"], 3)
        self.assertGreaterEqual(habits["study_streak_days"], 2)
        self.assertTrue(habits["late_sleeper"])
        self.assertEqual(habits["favorite_treat_cn"], "热豆浆")
        self.assertEqual(habits["meals_regular_cn"], "三餐规律")

    def test_05_format_line_appends_imminent_transition(self) -> None:
        doc = {
            "state_exists": True,
            "current_activity": {
                "kind": "free_living",
                "label_cn": "自由活动",
                "location_cn": "房间",
                "started_hm": "09:00",
                "ends_hm": "09:30",
            },
            "vitals": {
                "fullness_band": "comfortable",
                "fullness_cn": "饱腹适中",
                "sleepiness_band": "awake",
                "sleepiness_cn": "清醒",
            },
            "partner_notes": [],
            "weather_outfit": {},
            "next_activity": {
                "kind": "eating",
                "label_cn": "午饭",
                "start_hm": "12:00",
                "minutes_until": 25,
                "course_title": None,
                "is_tomorrow": False,
            },
        }
        line = lcb._format_v09_daily_living_line(doc)
        self.assertIn("；快到午饭（12:00）", line)
        self.assertLessEqual(len(line), 250)

        far = dict(doc)
        far["next_activity"] = dict(doc["next_activity"], minutes_until=45)
        self.assertNotIn("；快到", lcb._format_v09_daily_living_line(far))

        unknown = dict(doc)
        unknown["next_activity"] = dict(doc["next_activity"], kind="studying")
        self.assertNotIn("；快到", lcb._format_v09_daily_living_line(unknown))

    def test_06_wave9_treat_does_not_inflate_meals_today_and_boosts_fullness(self) -> None:
        routine.apply_daily_living_action(
            self.root, {"action": "start_meal", "meal_slot": "breakfast"}, actor_side="subject", now_iso=_iso("07:55"),
        )
        routine.apply_daily_living_action(
            self.root, {"action": "finish_meal"}, actor_side="subject", now_iso=_iso("08:15"),
        )
        before = self._project("10:15")["vitals"]
        self.assertEqual(before["meals_today"], 1)
        self.assertEqual(before["treats_today"], 0)
        self.assertEqual(before["fullness_band"], "light")

        routine.apply_daily_living_action(
            self.root,
            {"action": "bring_meal_treat", "treat_cn": "热奶茶"},
            actor_side="partner",
            now_iso=_iso("10:15"),
        )
        routine.apply_daily_living_action(
            self.root,
            {"action": "bring_meal_treat", "treat_cn": "红豆包"},
            actor_side="partner",
            now_iso=_iso("10:16"),
        )

        after = self._project("10:16")["vitals"]
        self.assertEqual(after["treats_today"], 2)
        self.assertEqual(after["meals_today"], 1)
        self.assertEqual(after["fullness_band"], "comfortable")


class DailyLivingWave10AuditFixesTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="v09-w10-dl-")
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_01_operation_key_fifo_conflict_length_and_view_replay(self) -> None:
        routine.apply_daily_living_action(
            self.root,
            {"action": "bring_meal_treat", "treat_cn": "热豆浆", "operation_key": "zzz_oldest_key"},
            actor_side="partner",
            now_iso=_iso("10:00"),
        )
        routine.apply_daily_living_action(
            self.root,
            {"action": "bring_meal_treat", "treat_cn": "烤红薯", "operation_key": "000_newest_key"},
            actor_side="partner",
            now_iso=_iso("10:01"),
        )
        for idx in range(routine.MAX_OP_RECEIPTS):
            routine.apply_daily_living_action(
                self.root,
                {"action": "bring_meal_treat", "treat_cn": f"点心{idx}", "operation_key": f"mmm_{idx:03d}"},
                actor_side="partner",
                now_iso=_iso("10:02"),
            )
        state = json.loads(routine.daily_living_state_path(self.root).read_text(encoding="utf-8"))
        receipts = state["recent_op_receipts"]
        self.assertNotIn("zzz_oldest_key", receipts)
        # Note 000_newest_key was #2, followed by 64 mmm_* entries -> #2 + 64 = 66, cap 64 evicts #1 and #2.
        # Verify by inserting 000_fresh right before only 5 more ops so it stays alive despite sorting first alphabetically:
        routine.apply_daily_living_action(
            self.root,
            {"action": "bring_meal_treat", "treat_cn": "红豆包", "operation_key": "000_stay_alive"},
            actor_side="partner",
            now_iso=_iso("10:03"),
        )
        for idx in range(5):
            routine.apply_daily_living_action(
                self.root,
                {"action": "bring_meal_treat", "treat_cn": f"续{idx}", "operation_key": f"nnn_{idx:03d}"},
                actor_side="partner",
                now_iso=_iso("10:04"),
            )
        state2 = json.loads(routine.daily_living_state_path(self.root).read_text(encoding="utf-8"))
        self.assertIn("000_stay_alive", state2["recent_op_receipts"])

        with self.assertRaises(routine.DailyLivingError) as mismatch:
            routine.apply_daily_living_action(
                self.root,
                {"action": "bring_meal_treat", "treat_cn": "不同的点心", "operation_key": "000_stay_alive"},
                actor_side="partner",
                now_iso=_iso("10:05"),
            )
        self.assertEqual(mismatch.exception.status_code, 409)
        self.assertEqual(mismatch.exception.reason_code, "OPERATION_KEY_CONFLICT")

        routine.apply_daily_living_action(
            self.root,
            {"action": "start_sleep", "operation_key": "shared_key_cross_actor"},
            actor_side="subject",
            now_iso=_iso("23:20"),
        )
        with self.assertRaises(routine.DailyLivingError) as cross_actor:
            routine.apply_daily_living_action(
                self.root,
                {"action": "bring_meal_treat", "treat_cn": "热奶茶", "operation_key": "shared_key_cross_actor"},
                actor_side="partner",
                now_iso=_iso("23:21"),
            )
        self.assertEqual(cross_actor.exception.status_code, 409)
        self.assertEqual(cross_actor.exception.reason_code, "OPERATION_KEY_CONFLICT")

        with self.assertRaises(routine.DailyLivingError) as too_long:
            routine.apply_daily_living_action(
                self.root,
                {"action": "bring_meal_treat", "treat_cn": "热奶茶", "operation_key": "k" * 121},
                actor_side="partner",
                now_iso=_iso("10:06"),
            )
        self.assertEqual(too_long.exception.status_code, 400)

        code1, first = dl_view.mutate_v09_daily_living_view(
            self.root,
            {"action": "bring_meal_treat", "treat_cn": "桂花红豆汤", "operation_key": "view_op_1"},
            actor_side="partner",
            now_iso=_iso("10:07"),
        )
        self.assertEqual(code1, 200)
        self.assertEqual(first["status"], "applied")
        self.assertFalse(first["zero_write"])

        code2, second = dl_view.mutate_v09_daily_living_view(
            self.root,
            {"action": "bring_meal_treat", "treat_cn": "桂花红豆汤", "operation_key": "view_op_1"},
            actor_side="partner",
            now_iso=_iso("10:08"),
        )
        self.assertEqual(code2, 200)
        self.assertEqual(second["status"], "already_applied")
        self.assertTrue(second["zero_write"])

    def test_02_weekend_sleep_range_and_corrupt_state_and_symlink_guards(self) -> None:
        with self.assertRaises(routine.DailyLivingError) as wknd:
            routine.apply_daily_living_action(
                self.root,
                {"action": "update_sleep_rhythm", "sleep_hhmm": "08:30", "weekend_wake_hhmm": "08:30"},
                actor_side="partner",
                now_iso=_iso("16:00"),
            )
        self.assertEqual(wknd.exception.reason_code, "INVALID_TIME_RANGE")

        routine.apply_daily_living_action(
            self.root,
            {"action": "bring_meal_treat", "treat_cn": "热奶茶"},
            actor_side="partner",
            now_iso=_iso("16:00"),
        )
        state_path = routine.daily_living_state_path(self.root)
        corrupt_payload = "{corrupt json keep me"
        state_path.write_text(corrupt_payload, encoding="utf-8")
        with self.assertRaises(routine.DailyLivingError) as corrupt_err:
            routine.apply_daily_living_action(
                self.root,
                {"action": "bring_meal_treat", "treat_cn": "红豆包"},
                actor_side="partner",
                now_iso=_iso("16:01"),
            )
        self.assertEqual(corrupt_err.exception.status_code, 503)
        self.assertEqual(corrupt_err.exception.reason_code, "STATE_UNREADABLE")
        self.assertEqual(state_path.read_text(encoding="utf-8"), corrupt_payload)

    def test_03_free_living_zero_write_and_weekend_overnight_and_post_midnight_next(self) -> None:
        routine.apply_daily_living_action(
            self.root,
            {
                "action": "update_timetable",
                "weekday": 1,
                "courses": [
                    {"title": "现代视觉与设计史", "start_hm": "10:00", "end_hm": "11:35", "location_cn": "教学楼教室"},
                    {"title": "色彩构成实验", "start_hm": "14:00", "end_hm": "15:35", "location_cn": "教学楼教室"},
                ],
            },
            actor_side="partner",
            now_iso="2026-11-23T07:55:00+08:00",
        )
        routine.apply_daily_living_action(
            self.root,
            {"action": "bring_meal_treat", "treat_cn": "热奶茶"},
            actor_side="partner",
            now_iso="2026-11-23T08:00:00+08:00",
        )
        t1 = routine.tick_daily_living_routine(self.root, "2026-11-23T08:30:00+08:00")
        self.assertIsNotNone(t1)
        t2 = routine.tick_daily_living_routine(self.root, "2026-11-23T08:31:00+08:00")
        self.assertIsNone(t2)
        p_free = routine.read_daily_living_projection(self.root, now_iso="2026-11-23T08:45:00+08:00")
        self.assertEqual(p_free["current_activity"]["kind"], "free_living")
        self.assertEqual(p_free["current_activity"]["started_hm"], "08:20")
        self.assertEqual(p_free["current_activity"]["ends_hm"], "10:00")

        # Friday 23:30 ends at Saturday weekend wake (08:30); Sunday 23:30 ends at Monday wake (07:30).
        fri = routine.read_daily_living_projection(self.root, now_iso="2026-11-27T23:30:00+08:00")
        self.assertEqual(fri["current_activity"]["kind"], "sleeping")
        self.assertEqual(fri["current_activity"]["ends_hm"], "08:30")
        sun = routine.read_daily_living_projection(self.root, now_iso="2026-11-29T23:30:00+08:00")
        self.assertEqual(sun["current_activity"]["kind"], "sleeping")
        self.assertEqual(sun["current_activity"]["ends_hm"], "07:30")

        # Post-midnight bedtime 00:30 -> at 23:55 next_activity points to sleeping at 00:30.
        routine.apply_daily_living_action(
            self.root,
            {"action": "update_sleep_rhythm", "wake_hhmm": "07:30", "sleep_hhmm": "00:30", "weekend_wake_hhmm": "08:30"},
            actor_side="partner",
            now_iso="2026-11-23T20:00:00+08:00",
        )
        late = routine.read_daily_living_projection(self.root, now_iso="2026-11-23T23:55:00+08:00")
        self.assertEqual(late["next_activity"]["kind"], "sleeping")
        self.assertEqual(late["next_activity"]["start_hm"], "00:30")
        self.assertEqual(late["next_activity"]["minutes_until"], 35)

    def test_04_unified_study_action_rollover_no_double_count_and_clean_zh(self) -> None:
        routine.apply_daily_living_action(
            self.root,
            {
                "action": "update_schedule",
                "weekday": 1,
                "blocks": [
                    {"title_cn": "现代视觉与设计史", "start_hm": "10:00", "end_hm": "11:35", "primitive": "engaged_away", "kind": "in_class", "location_cn": "教学楼教室"},
                    {"title_cn": "色彩构成实验", "start_hm": "14:00", "end_hm": "15:35", "primitive": "engaged_away", "kind": "in_class", "location_cn": "教学楼教室"},
                ],
            },
            actor_side="partner",
            now_iso="2026-11-23T07:50:00+08:00",
        )
        routine.apply_daily_living_action(
            self.root,
            {
                "action": "update_schedule",
                "weekday": 7,
                "blocks": [
                    {"title_cn": "图书馆自习", "start_hm": "10:00", "end_hm": "11:30", "primitive": "engaged_away", "kind": "library_study", "location_cn": "图书馆三楼"},
                ],
            },
            actor_side="partner",
            now_iso="2026-11-23T07:51:00+08:00",
        )
        # Saturday 15:35: no study block scheduled -> should not miscount.
        sat = routine.read_daily_living_projection(self.root, now_iso="2026-11-28T17:00:00+08:00")
        self.assertEqual(sat["vitals"]["study_done_today"], 0)
        # Sunday after the study block: passing the planned end records no study completion.
        sun = routine.read_daily_living_projection(self.root, now_iso="2026-11-29T12:00:00+08:00")
        self.assertEqual(sun["vitals"]["study_done_today"], 0)
        self.assertEqual(sun["vitals"]["classes_done_today"], 0)

        # Action-only Day 1 (no late tick) -> Day 2 rollover summarizes Day 1 accurately.
        routine.apply_daily_living_action(
            self.root,
            {"action": "leave_sleep_note", "note_cn": "晚安早点睡", "tuck_blanket": True},
            actor_side="partner",
            now_iso="2026-11-23T21:30:00+08:00",
        )
        routine.apply_daily_living_action(
            self.root,
            {"action": "bring_meal_treat", "treat_cn": "热豆浆"},
            actor_side="partner",
            now_iso="2026-11-24T08:00:00+08:00",
        )
        day2 = routine.read_daily_living_projection(self.root, now_iso="2026-11-24T08:05:00+08:00")
        self.assertIn("2026-11-23", day2["yesterday_journal_summary"])
        self.assertNotIn("用完3餐", day2["yesterday_journal_summary"])
        self.assertNotIn("完成2项安排", day2["yesterday_journal_summary"])

        # start_meal right after breakfast tick deduplicates breakfast instead of double-counting 2 meals at 08:05.
        meal_res = routine.apply_daily_living_action(
            self.root,
            {"action": "start_meal"},
            actor_side="subject",
            now_iso="2026-11-24T08:05:00+08:00",
        )
        self.assertNotIn("吃吃饭", meal_res["active_override"]["detail_cn"])
        after_meal = routine.read_daily_living_projection(self.root, now_iso="2026-11-24T08:05:00+08:00")
        self.assertEqual(after_meal["vitals"]["meals_today"], 1)
        line = lcb._format_v09_daily_living_line(after_meal)
        self.assertNotIn("吃吃饭", line)

        # Bogus op with courses: [] must fail 400 without wiping Monday.
        before_mon = len(after_meal["weekly_timetable"]["1"])
        with self.assertRaises(routine.DailyLivingError) as bogus:
            routine.apply_daily_living_action(
                self.root,
                {"action": "update_timetable", "weekday": 1, "op": "bogus_op", "courses": []},
                actor_side="partner",
                now_iso="2026-11-24T08:10:00+08:00",
            )
        self.assertEqual(bogus.exception.reason_code, "INVALID_FIELDS")
        self.assertEqual(
            len(routine.read_daily_living_projection(self.root, now_iso="2026-11-24T08:10:00+08:00")["weekly_timetable"]["1"]),
            before_mon,
        )


class HygieneTest(unittest.TestCase):
    OWNED = (
        "components/life/scripts/v09_daily_living_routine.py",
        "components/life/scripts/v09_daily_living_llm_planner.py",
        "components/phone/v09_daily_living_view.py",
        "components/phone/server.py",
        "scripts/nyairo_day.py",
        "chiyo_bundle/lived_context_bridge.py",
        "chiyo_bundle/phone_tool.py",
        "tests/test_v09_daily_living_routine.py",
    )

    def test_pure_lf_utf8_no_bom_zero_emoji(self) -> None:
        for rel in self.OWNED:
            path = REPO_ROOT / rel
            raw = path.read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), rel)
            self.assertNotIn(b"\r\n", raw, rel)
            text = raw.decode("utf-8")
            for ch in text:
                self.assertFalse(unicodedata.category(ch) == "So", f"{rel}: symbol {ch!r}")
                self.assertNotIn(ch, "\U0001F300\U0001F600\U0001F680\U0001F900", rel)

    def test_zero_pronoun_and_name_in_owned_files(self) -> None:
        pronoun_she = chr(0x5979)
        pronoun_he = chr(0x4ED6)
        name = chr(0x5343) + chr(0x4EE3)
        for rel in (
            "components/life/scripts/v09_daily_living_routine.py",
            "components/life/scripts/v09_daily_living_llm_planner.py",
            "components/phone/v09_daily_living_view.py",
            "tests/test_v09_daily_living_routine.py",
        ):
            text = (REPO_ROOT / rel).read_text(encoding="utf-8")
            self.assertNotIn(pronoun_she, text, rel)
            self.assertNotIn(pronoun_he, text, rel)
            self.assertNotIn(name, text, rel)

    def test_view_payload_depth_ceiling(self) -> None:
        self.assertEqual(dl_view.MAX_PAYLOAD_DEPTH, 10)
        self.assertIn("leave_outing_note", routine.PARTNER_ALLOWED_ACTIONS)
        self.assertEqual(len(routine.SUBJECT_ONLY_ACTIONS), 16)
        for action in (
            "start_activity",
            "finish_activity",
            "skip_block",
            "go_to_library",
            "attend_club",
            "go_errand_outing",
            "prepare_meal",
            "take_shower",
        ):
            self.assertIn(action, routine.SUBJECT_ONLY_ACTIONS)


if __name__ == "__main__":
    unittest.main()
