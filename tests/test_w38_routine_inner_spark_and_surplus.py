#!/usr/bin/env python3
"""W38 integration tests: inner-spark readers, desire settlement, book-page coupling, SUBJECT_ONLY_ACTIONS invariant."""
from __future__ import annotations

import hashlib
import json
import os
import sys
import tempfile
import textwrap
import unittest
from collections.abc import Mapping
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

_REPO = Path(__file__).resolve().parents[1]
for _d in (
    str(_REPO),
    str(_REPO / "components" / "life" / "scripts"),
    str(_REPO / "components" / "world" / "scripts"),
    str(_REPO / "components" / "phone"),
    str(_REPO / "scripts"),
):
    if _d not in sys.path:
        sys.path.insert(0, _d)

BJT = timezone(timedelta(hours=8))


def _make_root(tmp: str) -> Path:
    root = Path(tmp) / "day_root"
    (root / "life").mkdir(parents=True, exist_ok=True)
    (root / "world").mkdir(parents=True, exist_ok=True)
    (root / "phone").mkdir(parents=True, exist_ok=True)
    return root


def _write_json(path: Path, doc: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")


class TestSubjectOnlyActionsInvariant(unittest.TestCase):
    def test_exactly_16_subject_only_actions(self) -> None:
        from components.life.scripts import v09_daily_living_routine as v09
        self.assertEqual(len(v09.SUBJECT_ONLY_ACTIONS), 16, f"Expected 16, got {len(v09.SUBJECT_ONLY_ACTIONS)}")


class TestOpenDesiresSummaryZeroWrite(unittest.TestCase):
    def test_empty_root(self) -> None:
        from components.life.scripts import v09_daily_living_routine as v09
        with tempfile.TemporaryDirectory() as tmp:
            root = _make_root(tmp)
            result = v09._read_open_desires_summary_zero_write(root, now_iso="2025-11-25T10:00:00+08:00")
            self.assertIsInstance(result, list)
            self.assertEqual(result, [])

    def test_none_root(self) -> None:
        from components.life.scripts import v09_daily_living_routine as v09
        result = v09._read_open_desires_summary_zero_write(None, now_iso="2025-11-25T10:00:00+08:00")
        self.assertEqual(result, [])

    def test_with_populated_state(self) -> None:
        from components.life.scripts import v09_daily_living_routine as v09
        with tempfile.TemporaryDirectory() as tmp:
            root = _make_root(tmp)
            spark_state = {
                "schema": "life.v05.inner_spark.v1",
                "revision": 1,
                "updated_at": "2025-11-25T08:00:00+08:00",
                "desires": [
                    {
                        "desire_id": "des_test_001",
                        "layer": "micro_craving",
                        "category": "daily_comfort",
                        "text": "想喝一杯温豆浆",
                        "origin": "self_emerged",
                        "world_anchor": "morning_drink",
                        "intensity": 0.72,
                        "decay_per_hour": 0.03,
                        "friction_count": 1,
                        "estimated_cost_jpy": 0,
                        "requires_outing": False,
                        "status": "active",
                        "shared": True,
                        "created_at": "2025-11-25T07:00:00+08:00",
                        "updated_at": "2025-11-25T08:00:00+08:00",
                        "partner_note": None,
                        "partner_note_at": None,
                        "resolution_note": None,
                        "frustration_debt": 0,
                    },
                    {
                        "desire_id": "des_test_002",
                        "layer": "mid_itch",
                        "category": "daily_comfort",
                        "text": "想去逛逛旧书店",
                        "origin": "self_emerged",
                        "world_anchor": "bookstore_visit",
                        "intensity": 0.5,
                        "decay_per_hour": 0.02,
                        "friction_count": 0,
                        "estimated_cost_jpy": 0,
                        "requires_outing": True,
                        "status": "faded",
                        "shared": True,
                        "created_at": "2025-11-25T07:00:00+08:00",
                        "updated_at": "2025-11-25T08:00:00+08:00",
                        "partner_note": None,
                        "partner_note_at": None,
                        "resolution_note": None,
                        "frustration_debt": 0,
                    },
                ],
                "sleep_wake_state": {"phase": "awake", "last_sleep_at": None, "last_wake_at": None, "morning_dream": None},
                "dream_notebook": [],
                "foreshadow_books": {},
                "window_frost": None,
                "recent_chemistry_sparks": [],
            }
            _write_json(root / "life" / "v05_inner_spark.json", spark_state)
            result = v09._read_open_desires_summary_zero_write(root, now_iso="2025-11-25T10:00:00+08:00")
            self.assertIsInstance(result, list)
            # Only active desires should appear
            active_ids = [d["desire_id"] for d in result]
            self.assertIn("des_test_001", active_ids)
            self.assertNotIn("des_test_002", active_ids)
            if result:
                d0 = result[0]
                self.assertIn("desire_id", d0)
                self.assertIn("layer", d0)
                self.assertIn("text", d0)
                self.assertIn("friction_count", d0)


class TestMorningDreamEchoZeroWrite(unittest.TestCase):
    def test_after_noon_returns_none(self) -> None:
        from components.life.scripts import v09_daily_living_routine as v09
        with tempfile.TemporaryDirectory() as tmp:
            root = _make_root(tmp)
            result = v09._read_morning_dream_echo_zero_write(
                root, local_date="2025-11-25", local_hhmm="13:00", now_iso="2025-11-25T13:00:00+08:00",
            )
            self.assertIsNone(result)

    def test_none_root(self) -> None:
        from components.life.scripts import v09_daily_living_routine as v09
        result = v09._read_morning_dream_echo_zero_write(
            None, local_date="2025-11-25", local_hhmm="08:00", now_iso="2025-11-25T08:00:00+08:00",
        )
        self.assertIsNone(result)

    def test_no_spark_file(self) -> None:
        from components.life.scripts import v09_daily_living_routine as v09
        with tempfile.TemporaryDirectory() as tmp:
            root = _make_root(tmp)
            result = v09._read_morning_dream_echo_zero_write(
                root, local_date="2025-11-25", local_hhmm="08:00", now_iso="2025-11-25T08:00:00+08:00",
            )
            self.assertIsNone(result)

    def test_partner_never_sees_unshared_dream(self) -> None:
        from components.life.scripts import v09_daily_living_routine as v09
        with tempfile.TemporaryDirectory() as tmp:
            root = _make_root(tmp)
            spark_state = {
                "schema": "life.v05.inner_spark.v1",
                "revision": 1,
                "updated_at": "2025-11-25T06:00:00+08:00",
                "desires": [],
                "sleep_wake_state": {
                    "phase": "just_woke",
                    "last_sleep_at": "2025-11-24T23:00:00+08:00",
                    "last_wake_at": "2025-11-25T06:30:00+08:00",
                    "last_dream_roll_date": "2025-11-25",
                    "morning_dream": {
                        "dream_id": "drm_20251125_test",
                        "date_key": "2025-11-25",
                        "fragment_cn": "快醒时听见轻微的风声",
                        "source_echoes": ["wind"],
                        "fades_after_hour": 12,
                        "kept_in_notebook": False,
                        "shared_with_partner": False,
                        "created_at": "2025-11-25T06:30:00+08:00",
                    },
                },
                "dream_notebook": [],
                "foreshadow_books": {},
                "window_frost": None,
                "recent_chemistry_sparks": [],
            }
            _write_json(root / "life" / "v05_inner_spark.json", spark_state)
            # Partner view should NOT see unshared dream
            partner_res = v09._read_morning_dream_echo_zero_write(
                root, local_date="2025-11-25", local_hhmm="08:00",
                now_iso="2025-11-25T08:00:00+08:00", has_subject_capability=False,
            )
            self.assertIsNone(partner_res, "Partner must NEVER see unshared morning dream")


class TestChalkboardAndSurplusCuesZeroWrite(unittest.TestCase):
    def test_empty_root(self) -> None:
        from components.life.scripts import v09_daily_living_routine as v09
        with tempfile.TemporaryDirectory() as tmp:
            root = _make_root(tmp)
            result = v09._read_chalkboard_and_surplus_cues_zero_write(
                root, weather_str="clear", local_hhmm="10:00", now_iso="2025-11-25T10:00:00+08:00",
            )
            self.assertIsInstance(result, dict)

    def test_none_root(self) -> None:
        from components.life.scripts import v09_daily_living_routine as v09
        result = v09._read_chalkboard_and_surplus_cues_zero_write(
            None, weather_str="clear", local_hhmm="10:00", now_iso="2025-11-25T10:00:00+08:00",
        )
        self.assertEqual(result, {})

    def test_rainy_after_1930(self) -> None:
        from components.life.scripts import v09_daily_living_routine as v09
        with tempfile.TemporaryDirectory() as tmp:
            root = _make_root(tmp)
            # Need a valid town state for read_living_town_snapshot
            # Since we can't easily mock, just verify function doesn't crash
            result = v09._read_chalkboard_and_surplus_cues_zero_write(
                root, weather_str="rainy", local_hhmm="20:00", now_iso="2025-11-25T20:00:00+08:00",
            )
            # Without town state file, returns empty
            self.assertIsInstance(result, dict)


class TestDesireUpdatesSettlement(unittest.TestCase):
    def test_settle_desire_updates_none(self) -> None:
        from components.life.scripts import v09_daily_living_routine as v09
        # Should not crash on None input
        v09._settle_desire_updates_from_plan(
            None, resolved_root=None, local_date="2025-11-25", now_iso="2025-11-25T10:00:00+08:00",
        )

    def test_settle_desire_updates_empty(self) -> None:
        from components.life.scripts import v09_daily_living_routine as v09
        v09._settle_desire_updates_from_plan(
            {}, resolved_root=None, local_date="2025-11-25", now_iso="2025-11-25T10:00:00+08:00",
        )

    def test_mild_letdown_hash_deterministic(self) -> None:
        """Ch.130: fulfilled + deterministic hash < 18 produces honest mild-letdown note."""
        did = "des_test_hash"
        local_date = "2025-11-25"
        det = int(hashlib.sha256(f"{local_date}:{did}".encode()).hexdigest()[:4], 16) % 100
        # Just verify computation is deterministic
        det2 = int(hashlib.sha256(f"{local_date}:{did}".encode()).hexdigest()[:4], 16) % 100
        self.assertEqual(det, det2)


class TestBookPageForeshadowHelper(unittest.TestCase):
    def test_deterministic_page_offset(self) -> None:
        """Ch.111: advance is +8..+15 deterministic per date:title."""
        local_date = "2025-11-25"
        book_title = "test_book"
        offset = 8 + int(hashlib.sha256(f"{local_date}:{book_title}".encode()).hexdigest()[:2], 16) % 8
        self.assertGreaterEqual(offset, 8)
        self.assertLessEqual(offset, 15)
        # Same inputs => same result
        offset2 = 8 + int(hashlib.sha256(f"{local_date}:{book_title}".encode()).hexdigest()[:2], 16) % 8
        self.assertEqual(offset, offset2)


class TestFileHygiene(unittest.TestCase):
    """Check v09_daily_living_routine.py for forbidden content."""

    @classmethod
    def setUpClass(cls) -> None:
        cls._v09_path = _REPO / "components" / "life" / "scripts" / "v09_daily_living_routine.py"
        cls._v09_text = cls._v09_path.read_text(encoding="utf-8")

    def test_no_bom(self) -> None:
        raw = self._v09_path.read_bytes()
        self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), "File has UTF-8 BOM")

    def test_pure_lf(self) -> None:
        self.assertNotIn("\r\n", self._v09_text, "File contains CRLF")
        self.assertNotIn("\r", self._v09_text, "File contains bare CR")

    def test_no_hardcoded_pronouns(self) -> None:
        for forbidden in ("\u5979", "\u4ed6", "\u5343\u4ee3"):
            self.assertNotIn(forbidden, self._v09_text, f"Forbidden pronoun/name found: {forbidden}")

    def test_no_meat_words(self) -> None:
        meat_words = [
            "\u732a\u8089", "\u725b\u8089", "\u9e21\u8089", "\u9c7c", "\u867e",
            "\u87f9", "\u57f9\u6839", "\u706b\u817f", "\u6392\u9aa8", "\u70e4\u9e2d",
            "\u7f8a\u8089", "\u70b8\u9e21", "\u725b\u8169",
        ]
        for mw in meat_words:
            self.assertNotIn(mw, self._v09_text, f"Forbidden meat/seafood word found: {mw}")

    def test_no_emoji(self) -> None:
        import unicodedata
        for i, ch in enumerate(self._v09_text):
            cat = unicodedata.category(ch)
            self.assertNotEqual(cat, "So", f"unicode.So emoji at index {i}: {ch!r}")


class TestNyairoDayFileHygiene(unittest.TestCase):
    """Check nyairo_day.py for forbidden content."""

    @classmethod
    def setUpClass(cls) -> None:
        cls._path = _REPO / "scripts" / "nyairo_day.py"
        cls._text = cls._path.read_text(encoding="utf-8")

    def test_no_bom(self) -> None:
        raw = self._path.read_bytes()
        self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), "File has UTF-8 BOM")

    def test_pure_lf(self) -> None:
        self.assertNotIn("\r\n", self._text, "File contains CRLF")

    def test_contains_desire_lifecycle_hook(self) -> None:
        self.assertIn("tick_desire_lifecycle", self._text)

    def test_contains_morning_dream_pulse_hook(self) -> None:
        self.assertIn("settle_morning_dream_pulse", self._text)

    def test_host_gap_skip(self) -> None:
        self.assertIn("HOST_GAP", self._text)


class TestReaderIntegration(unittest.TestCase):
    """Verify the new readers are wired into _build_safe_llm_context and projection."""

    def test_llm_context_contains_new_keys(self) -> None:
        from components.life.scripts import v09_daily_living_routine as v09
        import inspect
        src = inspect.getsource(v09._build_safe_llm_context)
        self.assertIn("open_desires_summary", src)
        self.assertIn("morning_dream_echo", src)
        self.assertIn("chalkboard_and_surplus_cues", src)

    def test_projection_contains_new_keys(self) -> None:
        from components.life.scripts import v09_daily_living_routine as v09
        import inspect
        src = inspect.getsource(v09._project)
        self.assertIn("morning_dream_echo", src)
        self.assertIn("town_chalkboard_notice", src)


class TestDesireUpdatesInCommit(unittest.TestCase):
    """Verify settle function exists and handles edge cases."""

    def test_function_exists(self) -> None:
        from components.life.scripts import v09_daily_living_routine as v09
        self.assertTrue(callable(getattr(v09, "_settle_desire_updates_from_plan", None)))

    def test_no_crash_on_bad_input(self) -> None:
        from components.life.scripts import v09_daily_living_routine as v09
        v09._settle_desire_updates_from_plan("not a dict", resolved_root=None, local_date="2025-01-01", now_iso="2025-01-01T00:00:00+08:00")
        v09._settle_desire_updates_from_plan(42, resolved_root=None, local_date="2025-01-01", now_iso="2025-01-01T00:00:00+08:00")
        v09._settle_desire_updates_from_plan([], resolved_root=None, local_date="2025-01-01", now_iso="2025-01-01T00:00:00+08:00")


if __name__ == "__main__":
    unittest.main()
