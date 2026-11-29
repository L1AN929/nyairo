#!/usr/bin/env python3
"""W35 Ch.133: compact cue <100B isolation, work-back-face zero-red-dot questions,
no-deadline notebook, and scoped-preference scope locking.

Constraints:
- Pure LF line endings, no BOM, 0 emoji, 0 hard-coded pronouns, llm_calls == 0.
- All tests use only tempfile directories; no real filesystem side-effects.
"""

from __future__ import annotations

import copy
import hashlib
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
for _p in (
    str(ROOT),
    str(ROOT / "components" / "life" / "scripts"),
    str(ROOT / "chiyo_bundle"),
):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from components.life.scripts import v08_emergent_echoes as v08_engine  # noqa: E402
from components.life.scripts import v04_elastic_play_learning as v04_engine  # noqa: E402
from chiyo_bundle import companion_extras as ce  # noqa: E402

T0 = "2026-11-20T09:00:00+08:00"
T1 = "2026-11-21T10:00:00+08:00"


def _snap(root: Path) -> dict[str, tuple[int, int, str]]:
    if not root.exists():
        return {}
    out: dict[str, tuple[int, int, str]] = {}
    for p in sorted(root.rglob("*")):
        rel = str(p.relative_to(root)).replace("\\", "/")
        st = p.lstat()
        if p.is_file() and not p.is_symlink():
            out[rel] = (int(st.st_size), int(st.st_mtime_ns), hashlib.sha256(p.read_bytes()).hexdigest())
        else:
            out[rel] = (0, int(st.st_mtime_ns), "dir")
    return out


# ---------------------------------------------------------------------------
# 1. Compact cue <100B + neighborhood isolation (v08 + companion_extras)
# ---------------------------------------------------------------------------

class TestCompactCueAndIsolation(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="w35-cue-"))
        self.root = self.tmp / "day"

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_propose_idiom_has_compact_cue_and_isolation(self) -> None:
        """propose_shared_idiom writes compact_cue < 100B with isolation flags."""
        result, status = v08_engine.apply_emergent_echoes_mutation(
            self.root,
            {
                "action": "propose_shared_idiom",
                "phrase": "下雨了",
                "meaning_cn": "我想你了",
                "origin_summary_cn": "那天在阳台看雨的时候聊起来的",
            },
            actor_side="subject",
            now_iso=T0,
        )
        self.assertEqual(status, "APPLIED")
        idioms = result.get("shared_idioms", [])
        self.assertTrue(len(idioms) >= 1)
        row = idioms[0]
        self.assertIn("compact_cue", row)
        cue = row["compact_cue"]
        self.assertIsInstance(cue, str)
        self.assertTrue(len(cue.encode("utf-8")) < 100,
                        f"compact_cue must be < 100 UTF-8 bytes, got {len(cue.encode('utf-8'))}")
        self.assertEqual(row.get("compact_bytes"), len(cue.encode("utf-8")))
        self.assertTrue(row.get("obligation_free"))
        self.assertTrue(row.get("neighborhood_isolated"))
        self.assertFalse(row.get("public_npc_visible"))

    def test_phrase_utf8_byte_limit(self) -> None:
        """phrase > 48 UTF-8 bytes is rejected."""
        # 17 CJK chars = 51 bytes
        long_phrase = "这" * 17
        self.assertTrue(len(long_phrase.encode("utf-8")) > 48)
        with self.assertRaises(v08_engine.V08ValidationError):
            v08_engine.apply_emergent_echoes_mutation(
                self.root,
                {
                    "action": "propose_shared_idiom",
                    "phrase": long_phrase,
                    "meaning_cn": "太长了",
                    "origin_summary_cn": "测试用例",
                },
                actor_side="subject",
                now_iso=T0,
            )

    def test_compact_cue_truncation_for_long_meaning(self) -> None:
        """compact_cue is always < 100 bytes even with a long meaning_cn."""
        result, status = v08_engine.apply_emergent_echoes_mutation(
            self.root,
            {
                "action": "propose_shared_idiom",
                "phrase": "海浪声",
                "meaning_cn": "这是一段非常长的含义说明文字用来测试截断保护是否正常工作超过一百个字节以后应该被截断",
                "origin_summary_cn": "测试截断",
            },
            actor_side="subject",
            now_iso=T0,
        )
        self.assertEqual(status, "APPLIED")
        row = result["shared_idioms"][0]
        cue = row["compact_cue"]
        self.assertTrue(len(cue.encode("utf-8")) < 100)

    def test_20_to_40_char_meaning_cn_still_accepted(self) -> None:
        """Existing tests with 20-40 char meaning_cn should still work."""
        meaning = "这段话大概二十多个字符够用了吧可以更多一点"
        self.assertTrue(20 <= len(meaning) <= 40)
        result, status = v08_engine.apply_emergent_echoes_mutation(
            self.root,
            {
                "action": "propose_shared_idiom",
                "phrase": "星星",
                "meaning_cn": meaning,
                "origin_summary_cn": "晚上散步的时候提起的",
            },
            actor_side="subject",
            now_iso=T0,
        )
        self.assertEqual(status, "APPLIED")


class TestCompanionExtrasCompactCue(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="w35-ce-"))
        self.profile = self.tmp / "profile"

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_upsert_phrase_includes_compact_cue(self) -> None:
        """upsert_shared_phrase persists compact_cue and neighborhood_isolated."""
        result = ce.upsert_shared_phrase(
            self.profile,
            phrase="海风",
            meaning="想出去走走",
        )
        self.assertIn("compact_cue", result)
        cue = result["compact_cue"]
        self.assertTrue(len(cue.encode("utf-8")) < 100)
        self.assertTrue(result.get("neighborhood_isolated"))

    def test_render_matched_includes_cue_and_isolation(self) -> None:
        """render_matched_phrases_block includes compact_cue + neighborhood_isolated tags."""
        matches = [
            {
                "phrase": "海风",
                "meaning": "想出去走走",
                "compact_cue": "海风: 想出去走走",
                "neighborhood_isolated": True,
            },
        ]
        block = ce.render_matched_phrases_block(matches)
        self.assertIn("[compact:", block)
        self.assertIn("[neighborhood_isolated]", block)

    def test_render_empty_cue(self) -> None:
        """render_matched_phrases_block works fine without compact_cue."""
        matches = [{"phrase": "海风", "meaning": "想出去走走"}]
        block = ce.render_matched_phrases_block(matches)
        self.assertNotIn("[compact:", block)
        self.assertIn("海风", block)


# ---------------------------------------------------------------------------
# 2. Work back-face future questions + zero red-dot (v08)
# ---------------------------------------------------------------------------

class TestWorkBackFaceQuestions(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="w35-wbq-"))
        self.root = self.tmp / "day"

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_plant_question_with_anchor_version(self) -> None:
        """plant_future_question supports anchor_version_id and work_back_face attachment."""
        result, status = v08_engine.apply_emergent_echoes_mutation(
            self.root,
            {
                "action": "plant_future_question",
                "question_cn": "这个角色的动机写得够清楚吗",
                "anchor_kind": "work",
                "anchor_ref": "work:novel_ch3",
                "anchor_version_id": "v2.1",
                "keywords": ["角色", "动机"],
                "visibility": "shared",
            },
            actor_side="subject",
            now_iso=T0,
        )
        self.assertEqual(status, "APPLIED")
        questions = result.get("future_self_questions", [])
        self.assertTrue(len(questions) >= 1)
        q = questions[0]
        self.assertEqual(q.get("attached_side"), "work_back_face")
        self.assertFalse(q.get("has_red_dot"))
        self.assertFalse(q.get("nag_daily"))
        self.assertEqual(q.get("anchor_version_id"), "v2.1")

    def test_non_work_anchor_gets_anchor_back(self) -> None:
        """Non-work anchors get attached_side='anchor_back'."""
        result, _ = v08_engine.apply_emergent_echoes_mutation(
            self.root,
            {
                "action": "plant_future_question",
                "question_cn": "这个地方以后还会想再去吗",
                "anchor_kind": "place",
                "anchor_ref": "place:lighthouse",
                "keywords": ["灯塔"],
            },
            actor_side="subject",
            now_iso=T0,
        )
        q = result["future_self_questions"][0]
        self.assertEqual(q.get("attached_side"), "anchor_back")
        self.assertFalse(q.get("has_red_dot"))

    def test_match_work_back_questions_zero_write(self) -> None:
        """match_work_back_questions_zero_write returns matching shared questions only."""
        # Plant a shared work question.
        v08_engine.apply_emergent_echoes_mutation(
            self.root,
            {
                "action": "plant_future_question",
                "question_cn": "这段节奏写得对不对",
                "anchor_kind": "work",
                "anchor_ref": "work:essay_draft",
                "anchor_version_id": "v1",
                "keywords": ["节奏"],
                "visibility": "shared",
            },
            actor_side="subject",
            now_iso=T0,
        )
        # Plant a private work question (same work).
        v08_engine.apply_emergent_echoes_mutation(
            self.root,
            {
                "action": "plant_future_question",
                "question_cn": "我为什么老写不好结尾",
                "anchor_kind": "work",
                "anchor_ref": "work:essay_draft",
                "keywords": ["结尾"],
                "visibility": "private",
            },
            actor_side="subject",
            now_iso=T1,
        )
        # Zero-write match without include_private: only shared shows.
        matched = v08_engine.match_work_back_questions_zero_write(
            self.root,
            work_ref="work:essay_draft",
            include_private=False,
        )
        self.assertEqual(len(matched), 1)
        self.assertIn("节奏", matched[0].get("question_cn", ""))
        self.assertFalse(matched[0].get("has_red_dot"))

        # With include_private=True: both show.
        matched_all = v08_engine.match_work_back_questions_zero_write(
            self.root,
            work_ref="work:essay_draft",
            include_private=True,
        )
        self.assertEqual(len(matched_all), 2)

    def test_match_zero_write_is_truly_zero_write(self) -> None:
        """match_work_back_questions_zero_write never writes to disk."""
        # Plant one question first.
        v08_engine.apply_emergent_echoes_mutation(
            self.root,
            {
                "action": "plant_future_question",
                "question_cn": "零写盘测试",
                "anchor_kind": "work",
                "anchor_ref": "work:zw_test",
                "keywords": ["测试"],
                "visibility": "shared",
            },
            actor_side="subject",
            now_iso=T0,
        )
        before = _snap(self.root)
        v08_engine.match_work_back_questions_zero_write(
            self.root, work_ref="work:zw_test"
        )
        after = _snap(self.root)
        self.assertEqual(before, after, "match_work_back_questions must be 100% zero-write")

    def test_match_absent_root_returns_empty(self) -> None:
        """Missing root returns [] (Forget Barrier fail_closed)."""
        result = v08_engine.match_work_back_questions_zero_write(
            self.tmp / "nonexistent", work_ref="work:x"
        )
        self.assertEqual(result, [])


# ---------------------------------------------------------------------------
# 3. No-deadline notebook + scoped preference locking (v04)
# ---------------------------------------------------------------------------

class TestNoDeadlineNotebook(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="w35-nb-"))
        self.day_root = self.tmp / "day"

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_append_notebook_no_deadline_fields(self) -> None:
        """append_shared_notebook entries have no-deadline projection."""
        result, status = v04_engine.apply_elastic_play_mutation(
            self.day_root,
            {
                "action": "append_shared_notebook",
                "text": "今天在海边看到一只海鸥停在栏杆上",
            },
            actor_side="subject",
            now_iso=T0,
        )
        self.assertEqual(status, "APPLIED")
        sn = result.get("shared_notebook", {})
        entries = sn.get("entries", [])
        self.assertTrue(len(entries) >= 1)
        entry = entries[-1]
        self.assertFalse(entry.get("has_deadline"))
        self.assertFalse(entry.get("waiting_days_tracked"))
        self.assertEqual(entry.get("nag_prompt"), "")
        # Must NOT have deadline keys.
        self.assertNotIn("due_date", entry)
        self.assertNotIn("waiting_days", entry)
        self.assertNotIn("overdue_days", entry)

    def test_append_notebook_with_sketch_ref(self) -> None:
        """append_shared_notebook supports sketch_ref and sketch_caption_cn."""
        result, status = v04_engine.apply_elastic_play_mutation(
            self.day_root,
            {
                "action": "append_shared_notebook",
                "text": "画了一只猫",
                "sketch_ref": "sketch:cat_001",
                "sketch_caption_cn": "阳台上的猫",
            },
            actor_side="subject",
            now_iso=T0,
        )
        self.assertEqual(status, "APPLIED")
        entry = result["shared_notebook"]["entries"][-1]
        self.assertEqual(entry.get("sketch_ref"), "sketch:cat_001")
        self.assertEqual(entry.get("sketch_caption_cn"), "阳台上的猫")

    def test_append_notebook_rejects_due_date_in_payload(self) -> None:
        """due_date in payload is stripped, not persisted."""
        result, status = v04_engine.apply_elastic_play_mutation(
            self.day_root,
            {
                "action": "append_shared_notebook",
                "text": "明天要交的稿子",
                "due_date": "2026-12-01",
            },
            actor_side="subject",
            now_iso=T0,
        )
        self.assertEqual(status, "APPLIED")
        entry = result["shared_notebook"]["entries"][-1]
        self.assertNotIn("due_date", entry)
        self.assertFalse(entry.get("has_deadline"))

    def test_concurrent_branch_preserved(self) -> None:
        """Concurrent conflict preserves branches."""
        v04_engine.apply_elastic_play_mutation(
            self.day_root,
            {"action": "append_shared_notebook", "text": "first entry"},
            actor_side="subject",
            now_iso=T0,
        )
        result, _ = v04_engine.apply_elastic_play_mutation(
            self.day_root,
            {
                "action": "append_shared_notebook",
                "text": "branched entry",
                "expected_head_revision": 0,
            },
            actor_side="partner",
            now_iso=T1,
        )
        sn = result["shared_notebook"]
        self.assertTrue(sn.get("has_concurrent_branch"))
        self.assertTrue(len(sn.get("branches", [])) >= 1)

    def test_sketch_ref_too_long_rejected(self) -> None:
        """sketch_ref > 96 chars is rejected."""
        with self.assertRaises(v04_engine.V04ValidationError):
            v04_engine.apply_elastic_play_mutation(
                self.day_root,
                {
                    "action": "append_shared_notebook",
                    "text": "test",
                    "sketch_ref": "x" * 97,
                },
                actor_side="subject",
                now_iso=T0,
            )


class TestScopedPreferenceLocking(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="w35-sp-"))
        self.day_root = self.tmp / "day"

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_work_note_scope_accepted(self) -> None:
        """work_note scope is now allowed."""
        result, status = v04_engine.apply_elastic_play_mutation(
            self.day_root,
            {
                "action": "teach_scoped_preference",
                "scope": "work_note",
                "instruction": "工作笔记里不要用感叹号",
            },
            actor_side="subject",
            now_iso=T0,
        )
        self.assertEqual(status, "APPLIED")
        prefs = result.get("scoped_preferences", [])
        self.assertTrue(len(prefs) >= 1)
        pref = prefs[0]
        self.assertEqual(pref.get("locked_scope"), "work_note")
        self.assertFalse(pref.get("applies_to_private_writing"))
        self.assertFalse(pref.get("applies_to_casual_chat"))

    def test_private_story_scope_rejected_409(self) -> None:
        """Injecting rules into private_story returns 409."""
        with self.assertRaises(v04_engine.V04ConflictError) as ctx:
            v04_engine.apply_elastic_play_mutation(
                self.day_root,
                {
                    "action": "teach_scoped_preference",
                    "scope": "private_story",
                    "instruction": "不许用第一人称",
                },
                actor_side="subject",
                now_iso=T0,
            )
        self.assertEqual(ctx.exception.reason_code, "PRIVATE_STORY_SCOPE_PROTECTED")
        self.assertIn("个人故事", ctx.exception.message)

    def test_casual_chat_scope_rejected_409(self) -> None:
        """Injecting rules into casual_chat returns 409."""
        with self.assertRaises(v04_engine.V04ConflictError) as ctx:
            v04_engine.apply_elastic_play_mutation(
                self.day_root,
                {
                    "action": "teach_scoped_preference",
                    "scope": "casual_chat",
                    "instruction": "说话要正式",
                },
                actor_side="subject",
                now_iso=T0,
            )
        self.assertEqual(ctx.exception.reason_code, "PRIVATE_STORY_SCOPE_PROTECTED")

    def test_diary_scope_rejected_409(self) -> None:
        """Injecting rules into diary returns 409."""
        with self.assertRaises(v04_engine.V04ConflictError):
            v04_engine.apply_elastic_play_mutation(
                self.day_root,
                {
                    "action": "teach_scoped_preference",
                    "scope": "diary",
                    "instruction": "日记必须写三段",
                },
                actor_side="subject",
                now_iso=T0,
            )


class TestReadScopedPreferencesZeroWrite(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="w35-rsp-"))
        self.day_root = self.tmp / "day"
        # Pre-seed a work_note preference.
        v04_engine.apply_elastic_play_mutation(
            self.day_root,
            {
                "action": "teach_scoped_preference",
                "scope": "work_note",
                "instruction": "引用要注明出处",
            },
            actor_side="subject",
            now_iso=T0,
        )

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_work_note_returns_prefs(self) -> None:
        """Active scene work_note returns matching preferences."""
        prefs = v04_engine.read_scoped_preferences_for_scene_zero_write(
            self.day_root, active_scene_scope="work_note"
        )
        self.assertEqual(len(prefs), 1)
        self.assertEqual(prefs[0].get("scope"), "work_note")
        self.assertFalse(prefs[0].get("applies_to_private_writing"))
        self.assertFalse(prefs[0].get("applies_to_casual_chat"))

    def test_empty_scope_returns_empty(self) -> None:
        """Empty scope always returns []."""
        self.assertEqual(
            v04_engine.read_scoped_preferences_for_scene_zero_write(
                self.day_root, active_scene_scope=""
            ),
            [],
        )

    def test_casual_chat_returns_empty(self) -> None:
        """casual_chat scope always returns []."""
        self.assertEqual(
            v04_engine.read_scoped_preferences_for_scene_zero_write(
                self.day_root, active_scene_scope="casual_chat"
            ),
            [],
        )

    def test_private_story_returns_empty(self) -> None:
        """private_story scope always returns []."""
        self.assertEqual(
            v04_engine.read_scoped_preferences_for_scene_zero_write(
                self.day_root, active_scene_scope="private_story"
            ),
            [],
        )

    def test_casual_or_private_returns_empty(self) -> None:
        """casual_or_private scope always returns []."""
        self.assertEqual(
            v04_engine.read_scoped_preferences_for_scene_zero_write(
                self.day_root, active_scene_scope="casual_or_private"
            ),
            [],
        )

    def test_zero_write_verified(self) -> None:
        """read_scoped_preferences_for_scene_zero_write never writes to disk."""
        before = _snap(self.day_root)
        v04_engine.read_scoped_preferences_for_scene_zero_write(
            self.day_root, active_scene_scope="work_note"
        )
        after = _snap(self.day_root)
        self.assertEqual(before, after, "Must be 100% zero-write")

    def test_nonexistent_root_returns_empty(self) -> None:
        """Missing root returns [] (Forget Barrier)."""
        self.assertEqual(
            v04_engine.read_scoped_preferences_for_scene_zero_write(
                self.tmp / "nope", active_scene_scope="work_note"
            ),
            [],
        )


# ---------------------------------------------------------------------------
# Meta-checks: no emoji, no BOM, no hard-coded pronouns, llm_calls == 0
# ---------------------------------------------------------------------------

class TestModuleMetaConstraints(unittest.TestCase):
    def test_no_emoji_in_new_code(self) -> None:
        """The test file itself contains no emoji characters."""
        src = Path(__file__).read_text(encoding="utf-8")
        for ch in src:
            cp = ord(ch)
            # Common emoji ranges.
            self.assertFalse(
                0x1F600 <= cp <= 0x1F64F
                or 0x1F300 <= cp <= 0x1F5FF
                or 0x1F680 <= cp <= 0x1F6FF
                or 0x1F900 <= cp <= 0x1F9FF
                or 0x2600 <= cp <= 0x26FF
                or 0x2700 <= cp <= 0x27BF,
                f"Found emoji U+{cp:04X} in test file",
            )

    def test_zero_llm_calls_in_projections(self) -> None:
        """All projections carry llm_calls == 0."""
        tmp = Path(tempfile.mkdtemp(prefix="w35-llm-"))
        try:
            root = tmp / "day"
            proj = v08_engine.read_emergent_echoes_zero_write(root, now_iso=T0)
            self.assertEqual(proj.get("llm_calls"), 0)
            proj2 = v04_engine.project_v04_elastic_play(root, now_iso=T0)
            self.assertEqual(proj2.get("llm_calls"), 0)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
