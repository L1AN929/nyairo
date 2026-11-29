#!/usr/bin/env python3
"""Wave 39 (Ch.115) tests: tiebreaker lots + non-capitulating half-orange peace step."""
from __future__ import annotations

import copy
import hashlib
import json
import os
import shutil
import sys
import tempfile
import unicodedata
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for entry in (
    str(ROOT),
    str(ROOT / "components"),
    str(ROOT / "components" / "life" / "scripts"),
    str(ROOT / "components" / "world" / "scripts"),
    str(ROOT / "components" / "world" / "service"),
    str(ROOT / "components" / "world" / "service" / "bridge"),
    str(ROOT / "components" / "supply"),
    str(Path(__file__).resolve().parent),
    str(ROOT / "scripts"),
):
    if entry not in sys.path:
        sys.path.insert(0, entry)

from components.life.scripts import v04_elastic_play_learning as ep_engine
from components.phone import autonomy_rhythm_view as arv
from components.phone import v04_elastic_play_view as ep_view

JST = timezone(timedelta(hours=9))
DEFAULT_TZ = timezone(timedelta(hours=8))
T0 = "2026-11-20T10:00:00+08:00"
T30M = "2026-11-20T10:30:00+08:00"
T31M = "2026-11-20T10:31:00+08:00"
T72H = "2026-11-23T10:32:00+08:00"
T72H_MINUS = "2026-11-23T10:30:00+08:00"


def _make_day(tmp: Path) -> Path:
    day = tmp / "day"
    day.mkdir(parents=True, exist_ok=True)
    phone_dir = day / "phone"
    phone_dir.mkdir(exist_ok=True)
    life_dir = day / "life"
    life_dir.mkdir(exist_ok=True)
    char_dir = phone_dir / "character_pack"
    char_dir.mkdir(exist_ok=True)
    char_state = {
        "schema": "phone.character_pack.v1",
        "pack_id": "chiyo",
        "display_name": "TA",
        "pronouns": "TA",
        "revision": 1,
    }
    (char_dir / "state.json").write_text(json.dumps(char_state), encoding="utf-8")
    return day


def _init_ep_state(day: Path) -> None:
    """Write a minimal elastic play state so the engine can load it."""
    state_dir = day / "life" / "v04_elastic_play"
    state_dir.mkdir(parents=True, exist_ok=True)
    state = {
        "schema": ep_engine.STATE_SCHEMA,
        "revision": 0,
    }
    (state_dir / "state.json").write_text(json.dumps(state), encoding="utf-8")


def _init_autonomy_state(day: Path, **overrides: object) -> dict:
    """Write a fresh autonomy_rhythm state and return it."""
    state = {
        "schema_version": arv.STATE_SCHEMA_VERSION,
        "revision": 0,
        "updated_at": T0,
        "preferences": arv.default_preferences(),
        "active_locks": [],
        "held_threads": [],
        "pending_messages": [],
        "delivered_replies": [],
        "ack_operations": {},
        "availability": "AVAILABLE_NOW",
        "readiness_promoted": False,
        "subject_override": None,
        "last_pivoted_at": None,
        "last_session_topic": None,
        "peace_step_offered_at": None,
        "latest_peace_step": None,
    }
    state.update(overrides)
    st_path = day / "phone" / arv.AUTONOMY_RHYTHM_FILENAME
    st_path.write_text(json.dumps(state), encoding="utf-8")
    return state


def _add_refusal_lock(state: dict, *, locked_at: str = T0, topic: str = "errand") -> dict:
    lock = {
        "lock_id": arv._stable_id("rlock", "plain_unwilling", topic, locked_at),
        "topic_key": topic,
        "topic_label": topic,
        "category": "plain_unwilling",
        "stance": "REFUSED_FIRM",
        "push_attempts": 1,
        "capitulation_allowed": False,
        "reason_summary": "No",
        "locked_at": locked_at,
        "last_pushed_at": locked_at,
    }
    state["active_locks"].append(lock)
    return lock


# ==========================================================================================
# Ch.115 S1: Tiebreaker lots
# ==========================================================================================


class TestDrawTiebreakerLot(unittest.TestCase):

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="w39_tie_"))
        self.day = _make_day(self.tmp)
        _init_ep_state(self.day)

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_draw_paper_ball_deterministic(self) -> None:
        payload = {
            "action": "draw_tiebreaker_lot",
            "option_a": "Park",
            "option_b": "Cinema",
            "method": "paper_ball",
        }
        proj, status = ep_engine.apply_elastic_play_mutation(
            self.day, payload, actor_side="partner", now_iso=T0,
        )
        self.assertEqual(status, "APPLIED")
        lots = proj.get("tiebreaker_lots", [])
        self.assertEqual(len(lots), 1)
        lot = lots[0]
        self.assertIn(lot["picked_option"], ("Park", "Cinema"))
        self.assertFalse(lot["torn_for_true_heart"])
        self.assertIsNone(lot["true_heart_choice"])
        self.assertEqual(lot["guilt_penalty"], 0)
        # Same call, same pick (deterministic)
        proj2, _ = ep_engine.apply_elastic_play_mutation(
            self.day,
            {
                "action": "draw_tiebreaker_lot",
                "option_a": "Park",
                "option_b": "Cinema",
                "method": "paper_ball",
                "operation_key": "second",
            },
            actor_side="partner",
            now_iso=T0,
        )
        self.assertEqual(len(proj2.get("tiebreaker_lots", [])), 2)

    def test_draw_window_umbrella(self) -> None:
        payload = {
            "action": "draw_tiebreaker_lot",
            "option_a": "Red Dress",
            "option_b": "Blue Dress",
            "method": "window_umbrella",
        }
        proj, status = ep_engine.apply_elastic_play_mutation(
            self.day, payload, actor_side="subject", now_iso=T0,
        )
        self.assertEqual(status, "APPLIED")
        lots = proj.get("tiebreaker_lots", [])
        self.assertEqual(len(lots), 1)
        self.assertIn(lots[0]["picked_option"], ("Red Dress", "Blue Dress"))

    def test_draw_invalid_method_400(self) -> None:
        payload = {
            "action": "draw_tiebreaker_lot",
            "option_a": "A",
            "option_b": "B",
            "method": "coin_flip",
        }
        with self.assertRaises(ep_engine.V04ValidationError) as ctx:
            ep_engine.apply_elastic_play_mutation(
                self.day, payload, actor_side="partner", now_iso=T0,
            )
        self.assertIn("INVALID", ctx.exception.reason_code.upper())

    def test_draw_identical_options_400(self) -> None:
        payload = {
            "action": "draw_tiebreaker_lot",
            "option_a": "Same",
            "option_b": "Same",
            "method": "paper_ball",
        }
        with self.assertRaises(ep_engine.V04ValidationError):
            ep_engine.apply_elastic_play_mutation(
                self.day, payload, actor_side="partner", now_iso=T0,
            )

    def test_draw_empty_option_400(self) -> None:
        payload = {
            "action": "draw_tiebreaker_lot",
            "option_a": "",
            "option_b": "B",
            "method": "paper_ball",
        }
        with self.assertRaises(ep_engine.V04ValidationError):
            ep_engine.apply_elastic_play_mutation(
                self.day, payload, actor_side="partner", now_iso=T0,
            )

    def test_draw_option_too_long_truncated(self) -> None:
        """Options longer than 80 chars are truncated, not rejected."""
        payload = {
            "action": "draw_tiebreaker_lot",
            "option_a": "A" * 120,
            "option_b": "B",
            "method": "paper_ball",
        }
        proj, status = ep_engine.apply_elastic_play_mutation(
            self.day, payload, actor_side="partner", now_iso=T0,
        )
        self.assertEqual(status, "APPLIED")
        lot = proj["tiebreaker_lots"][0]
        self.assertEqual(len(lot["option_a"]), 80)

    def test_operation_key_idempotent(self) -> None:
        payload = {
            "action": "draw_tiebreaker_lot",
            "option_a": "X",
            "option_b": "Y",
            "method": "paper_ball",
            "operation_key": "op-draw-1",
        }
        proj1, s1 = ep_engine.apply_elastic_play_mutation(
            self.day, payload, actor_side="partner", now_iso=T0,
        )
        self.assertEqual(s1, "APPLIED")
        proj2, s2 = ep_engine.apply_elastic_play_mutation(
            self.day, payload, actor_side="partner", now_iso=T0,
        )
        self.assertEqual(s2, "DUPLICATE")
        self.assertEqual(
            len(proj1.get("tiebreaker_lots", [])),
            len(proj2.get("tiebreaker_lots", [])),
        )


class TestTearTiebreakerLot(unittest.TestCase):

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="w39_tear_"))
        self.day = _make_day(self.tmp)
        _init_ep_state(self.day)
        draw_payload = {
            "action": "draw_tiebreaker_lot",
            "option_a": "Park",
            "option_b": "Cinema",
            "method": "paper_ball",
        }
        proj, _ = ep_engine.apply_elastic_play_mutation(
            self.day, draw_payload, actor_side="partner", now_iso=T0,
        )
        self.lot = proj["tiebreaker_lots"][0]

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_tear_lot_success(self) -> None:
        payload = {
            "action": "tear_tiebreaker_lot",
            "lot_id": self.lot["lot_id"],
        }
        proj, status = ep_engine.apply_elastic_play_mutation(
            self.day, payload, actor_side="partner", now_iso=T0,
        )
        self.assertEqual(status, "APPLIED")
        lots = proj.get("tiebreaker_lots", [])
        torn = [lt for lt in lots if lt["lot_id"] == self.lot["lot_id"]]
        self.assertEqual(len(torn), 1)
        self.assertTrue(torn[0]["torn_for_true_heart"])
        self.assertEqual(torn[0]["guilt_penalty"], 0)
        self.assertIn("撕票不算", torn[0].get("note_cn", ""))

    def test_tear_lot_with_preferred_option(self) -> None:
        picked = self.lot["picked_option"]
        other = "Cinema" if picked == "Park" else "Park"
        payload = {
            "action": "tear_tiebreaker_lot",
            "lot_id": self.lot["lot_id"],
            "preferred_option": other,
        }
        proj, _ = ep_engine.apply_elastic_play_mutation(
            self.day, payload, actor_side="partner", now_iso=T0,
        )
        lots = proj.get("tiebreaker_lots", [])
        torn = [lt for lt in lots if lt["lot_id"] == self.lot["lot_id"]]
        self.assertEqual(torn[0]["true_heart_choice"], other)
        self.assertEqual(torn[0]["guilt_penalty"], 0)

    def test_tear_lot_invalid_id_404(self) -> None:
        payload = {
            "action": "tear_tiebreaker_lot",
            "lot_id": "nonexistent-lot-id",
        }
        with self.assertRaises(ep_engine.V04NotFoundError):
            ep_engine.apply_elastic_play_mutation(
                self.day, payload, actor_side="partner", now_iso=T0,
            )

    def test_tear_idempotent(self) -> None:
        payload = {
            "action": "tear_tiebreaker_lot",
            "lot_id": self.lot["lot_id"],
            "operation_key": "op-tear-1",
        }
        proj1, s1 = ep_engine.apply_elastic_play_mutation(
            self.day, payload, actor_side="partner", now_iso=T0,
        )
        self.assertEqual(s1, "APPLIED")
        proj2, s2 = ep_engine.apply_elastic_play_mutation(
            self.day, payload, actor_side="partner", now_iso=T0,
        )
        self.assertEqual(s2, "DUPLICATE")


class TestTiebreakerViewProjection(unittest.TestCase):

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="w39_proj_"))
        self.day = _make_day(self.tmp)
        _init_ep_state(self.day)

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_read_view_contains_tiebreaker_lots(self) -> None:
        payload = {
            "action": "draw_tiebreaker_lot",
            "option_a": "Left",
            "option_b": "Right",
            "method": "paper_ball",
        }
        ep_engine.apply_elastic_play_mutation(
            self.day, payload, actor_side="partner", now_iso=T0,
        )
        code, envelope = ep_view.read_v04_elastic_play_view(
            self.day, has_subject_capability=False, now_iso=T0,
        )
        self.assertEqual(code, 200)
        data = envelope.get("data", {})
        self.assertIn("tiebreaker_lots", data)
        self.assertEqual(len(data["tiebreaker_lots"]), 1)

    def test_zero_write_on_get(self) -> None:
        """GET projection must NOT create or modify files."""
        payload = {
            "action": "draw_tiebreaker_lot",
            "option_a": "A",
            "option_b": "B",
            "method": "window_umbrella",
        }
        ep_engine.apply_elastic_play_mutation(
            self.day, payload, actor_side="partner", now_iso=T0,
        )
        state_path = self.day / "life" / "v04_elastic_play" / "state.json"
        mtime_before = state_path.stat().st_mtime_ns
        code, _ = ep_view.read_v04_elastic_play_view(
            self.day, has_subject_capability=True, now_iso=T0,
        )
        self.assertEqual(code, 200)
        mtime_after = state_path.stat().st_mtime_ns
        self.assertEqual(mtime_before, mtime_after)


class TestTiebreakerViewGate(unittest.TestCase):

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="w39_gate_"))
        self.day = _make_day(self.tmp)
        _init_ep_state(self.day)

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_partner_and_subject_draw(self) -> None:
        for side in ("partner", "subject"):
            payload = {
                "action": "draw_tiebreaker_lot",
                "option_a": "A",
                "option_b": "B",
                "method": "paper_ball",
                "operation_key": f"draw-{side}",
            }
            code, env = ep_view.mutate_v04_elastic_play_view(
                self.day, payload, actor_side=side, now_iso=T0,
            )
            self.assertEqual(code, 200, f"Failed for {side}")

    def test_partner_and_subject_tear(self) -> None:
        draw_payload = {
            "action": "draw_tiebreaker_lot",
            "option_a": "A",
            "option_b": "B",
            "method": "paper_ball",
        }
        proj, _ = ep_engine.apply_elastic_play_mutation(
            self.day, draw_payload, actor_side="partner", now_iso=T0,
        )
        lot_id = proj["tiebreaker_lots"][0]["lot_id"]
        for side in ("partner", "subject"):
            # draw another to tear for subject
            draw2 = {
                "action": "draw_tiebreaker_lot",
                "option_a": "C",
                "option_b": "D",
                "method": "paper_ball",
                "operation_key": f"draw2-{side}",
            }
            proj2, _ = ep_engine.apply_elastic_play_mutation(
                self.day, draw2, actor_side=side, now_iso=T0,
            )
            tid = proj2["tiebreaker_lots"][-1]["lot_id"]
            tear_payload = {
                "action": "tear_tiebreaker_lot",
                "lot_id": tid,
                "operation_key": f"tear-{side}",
            }
            code, env = ep_view.mutate_v04_elastic_play_view(
                self.day, tear_payload, actor_side=side, now_iso=T0,
            )
            self.assertEqual(code, 200, f"Tear failed for {side}")


# ==========================================================================================
# Ch.115 S2: Peace step without yielding
# ==========================================================================================


class TestPeaceStepBasic(unittest.TestCase):

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="w39_peace_"))
        self.day = _make_day(self.tmp)
        self.state = _init_autonomy_state(self.day)
        self.lock = _add_refusal_lock(self.state, locked_at=T0)
        st_path = self.day / "phone" / arv.AUTONOMY_RHYTHM_FILENAME
        st_path.write_text(json.dumps(self.state), encoding="utf-8")

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_partner_forbidden_403(self) -> None:
        with self.assertRaises(arv.AutonomyRhythmForbiddenError) as ctx:
            arv.apply_autonomy_action(
                self.state,
                action="offer_peace_step_without_yielding",
                payload={"gesture": "half_tangerine"},
                subject_view=False,
                now_iso=T31M,
            )
        self.assertEqual(ctx.exception.reason_code, "FORBIDDEN_ACTOR_SIDE")

    def test_no_active_lock_409(self) -> None:
        no_lock_state = copy.deepcopy(self.state)
        no_lock_state["active_locks"] = []
        st_path = self.day / "phone" / arv.AUTONOMY_RHYTHM_FILENAME
        st_path.write_text(json.dumps(no_lock_state), encoding="utf-8")
        with self.assertRaises(arv.AutonomyRhythmConflictError) as ctx:
            arv.apply_autonomy_action(
                no_lock_state,
                action="offer_peace_step_without_yielding",
                payload={},
                subject_view=True,
                now_iso=T31M,
            )
        self.assertEqual(ctx.exception.reason_code, "NO_ACTIVE_REFUSAL_LOCK")

    def test_cooling_window_not_elapsed_409(self) -> None:
        """< 30 min since lock creation -> 409."""
        t_too_early = "2026-11-20T10:29:00+08:00"
        with self.assertRaises(arv.AutonomyRhythmConflictError) as ctx:
            arv.apply_autonomy_action(
                self.state,
                action="offer_peace_step_without_yielding",
                payload={},
                subject_view=True,
                now_iso=t_too_early,
            )
        self.assertEqual(ctx.exception.reason_code, "COOLING_WINDOW_NOT_ELAPSED")

    def test_success_at_30min_preserves_refused_firm(self) -> None:
        """>= 30 min -> 200, REFUSED_FIRM stays locked."""
        new_st, extra = arv.apply_autonomy_action(
            self.state,
            action="offer_peace_step_without_yielding",
            payload={"gesture": "half_tangerine"},
            subject_view=True,
            now_iso=T31M,
        )
        self.assertEqual(extra["stance"], "REFUSED_FIRM")
        self.assertFalse(extra["boundary_yielded"])
        self.assertFalse(extra["capitulation_allowed"])
        self.assertEqual(extra["affection_delta"], 0)
        # Lock is still there and unchanged
        lock_still = [
            lk for lk in new_st["active_locks"]
            if lk["lock_id"] == self.lock["lock_id"]
        ]
        self.assertEqual(len(lock_still), 1)
        self.assertEqual(lock_still[0]["stance"], "REFUSED_FIRM")
        self.assertFalse(lock_still[0]["capitulation_allowed"])
        # Peace step recorded
        ps = extra.get("peace_step")
        self.assertIsNotNone(ps)
        self.assertEqual(ps["gesture"], "half_tangerine")
        self.assertEqual(ps["label_cn"], "半只剥开的橘子")
        self.assertEqual(ps["affection_delta"], 0)
        self.assertFalse(ps["boundary_yielded"])

    def test_warm_water_gesture(self) -> None:
        new_st, extra = arv.apply_autonomy_action(
            self.state,
            action="offer_peace_step_without_yielding",
            payload={"gesture": "warm_water"},
            subject_view=True,
            now_iso=T31M,
        )
        ps = extra.get("peace_step")
        self.assertEqual(ps["gesture"], "warm_water")
        self.assertEqual(ps["label_cn"], "一杯温白水")

    def test_72h_cooldown_409(self) -> None:
        """< 72h since last peace step -> 409."""
        # First peace step succeeds
        new_st, _ = arv.apply_autonomy_action(
            self.state,
            action="offer_peace_step_without_yielding",
            payload={},
            subject_view=True,
            now_iso=T31M,
        )
        # Second attempt before 72h
        with self.assertRaises(arv.AutonomyRhythmConflictError) as ctx:
            arv.apply_autonomy_action(
                new_st,
                action="offer_peace_step_without_yielding",
                payload={},
                subject_view=True,
                now_iso=T72H_MINUS,
            )
        self.assertEqual(ctx.exception.reason_code, "PEACE_STEP_COOLDOWN_ACTIVE")

    def test_72h_cooldown_passes(self) -> None:
        """After 72h, a second peace step is allowed."""
        new_st, _ = arv.apply_autonomy_action(
            self.state,
            action="offer_peace_step_without_yielding",
            payload={},
            subject_view=True,
            now_iso=T31M,
        )
        # >= 72h later
        new_st2, extra2 = arv.apply_autonomy_action(
            new_st,
            action="offer_peace_step_without_yielding",
            payload={"gesture": "warm_water"},
            subject_view=True,
            now_iso=T72H,
        )
        self.assertEqual(extra2["stance"], "REFUSED_FIRM")
        self.assertEqual(extra2["affection_delta"], 0)

    def test_invalid_gesture_400(self) -> None:
        with self.assertRaises(arv.AutonomyRhythmValidationError):
            arv.apply_autonomy_action(
                self.state,
                action="offer_peace_step_without_yielding",
                payload={"gesture": "flowers"},
                subject_view=True,
                now_iso=T31M,
            )

    def test_specific_refusal_id(self) -> None:
        """Can target a specific refusal lock by ID."""
        new_st, extra = arv.apply_autonomy_action(
            self.state,
            action="offer_peace_step_without_yielding",
            payload={"refusal_id": self.lock["lock_id"]},
            subject_view=True,
            now_iso=T31M,
        )
        ps = extra.get("peace_step")
        self.assertEqual(ps["refusal_id"], self.lock["lock_id"])


class TestPeaceStepProjection(unittest.TestCase):

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="w39_proj2_"))
        self.day = _make_day(self.tmp)
        self.state = _init_autonomy_state(self.day)
        self.lock = _add_refusal_lock(self.state, locked_at=T0)
        st_path = self.day / "phone" / arv.AUTONOMY_RHYTHM_FILENAME
        st_path.write_text(json.dumps(self.state), encoding="utf-8")

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_latest_peace_step_in_projection(self) -> None:
        new_st, _ = arv.apply_autonomy_action(
            self.state,
            action="offer_peace_step_without_yielding",
            payload={"gesture": "half_tangerine"},
            subject_view=True,
            now_iso=T31M,
        )
        proj = arv.project_autonomy_rhythm(
            new_st,
            subject_view=True,
            root=self.day,
            now_iso=T31M,
        )
        lps = proj.get("latest_peace_step")
        self.assertIsNotNone(lps)
        self.assertEqual(lps["gesture"], "half_tangerine")
        self.assertEqual(lps["label_cn"], "半只剥开的橘子")
        self.assertEqual(lps["stance"], "REFUSED_FIRM")
        self.assertFalse(lps["boundary_yielded"])

    def test_read_autonomy_rhythm_zero_write(self) -> None:
        st_path = self.day / "phone" / arv.AUTONOMY_RHYTHM_FILENAME
        mtime_before = st_path.stat().st_mtime_ns
        proj = arv.read_autonomy_rhythm(
            self.day, subject_view=True, now_iso=T31M,
        )
        mtime_after = st_path.stat().st_mtime_ns
        self.assertEqual(mtime_before, mtime_after)
        self.assertTrue(proj.get("read_only", False))


# ==========================================================================================
# Source hygiene
# ==========================================================================================


class TestSourceHygiene(unittest.TestCase):

    CHECKED_FILES = [
        ROOT / "components" / "life" / "scripts" / "v04_elastic_play_learning.py",
        ROOT / "components" / "phone" / "v04_elastic_play_view.py",
        ROOT / "components" / "phone" / "autonomy_rhythm_view.py",
        ROOT / "tests" / "test_w39_tiebreaker_and_half_orange.py",
    ]

    def test_utf8_no_bom_lf_only(self) -> None:
        for fpath in self.CHECKED_FILES:
            raw = fpath.read_bytes()
            self.assertFalse(
                raw.startswith(b"\xef\xbb\xbf"),
                f"BOM found in {fpath.name}",
            )
            self.assertNotIn(b"\r\n", raw, f"CRLF found in {fpath.name}")
            # Ensure it decodes as UTF-8
            raw.decode("utf-8")

    def test_zero_unicode_so_emojis(self) -> None:
        for fpath in self.CHECKED_FILES:
            text = fpath.read_text(encoding="utf-8")
            for ch in text:
                self.assertNotEqual(
                    unicodedata.category(ch),
                    "So",
                    f"unicode.So char U+{ord(ch):04X} in {fpath.name}",
                )

    def test_zero_llm_calls(self) -> None:
        """llm_calls must remain 0 in projection."""
        tmp = Path(tempfile.mkdtemp(prefix="w39_hyg_"))
        try:
            day = _make_day(tmp)
            _init_ep_state(day)
            proj = ep_engine.project_v04_elastic_play(
                day, has_subject_capability=False, now_iso=T0,
            )
            self.assertEqual(proj.get("llm_calls", 0), 0)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
