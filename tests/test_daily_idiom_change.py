#!/usr/bin/env python3
"""v0.4 Ch.50 §二：两人的共同说法可以慢慢改用法，但改意必须双方同意才算数。

覆盖（全部走真实动作门与真实聊天上下文，零产品模型调用）：

* 第一次双方确认的含义在实际聊天里被解释；
* 一方提议改意、另一方确认之前，旧约定仍是唯一有效含义，聊天上下文只解释旧意，
  投影把待确认的新意显式标成 ``pending_meaning_in_effect == False``；
* 另一方不接受或提议者撤回后，原意保持，旧意仍可回看，未同意的修改只留在
  ``kept_revisions`` 历史里，不成为事实；
* 对方同意后，下一次以及以后每一次该词实际出现，聊天上下文只解释新意；
  第一次同意的旧意仍可通过 ``superseded_meanings`` 读到；
* 不自行猜同意：自己确认自己的提议、没有待确认改意时确认、对未确认的说法改意，
  一律结构化拒绝；
* 另一个档案里同名说法保持它自己的含义，不受本档案改意影响；
* 读投影与聊天上下文 100% 零写，不触发任何真实活动、日程或邀请决定。

Run (WSL): ``/root/nya-venv/bin/python -B -m unittest tests.test_daily_idiom_change -v``.
"""

from __future__ import annotations

import hashlib
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any, Optional

ROOT = Path(__file__).resolve().parents[1]
for _entry in (
    str(ROOT),
    str(ROOT / "components"),
    str(ROOT / "components" / "life" / "scripts"),
    str(ROOT / "components" / "phone"),
    str(ROOT / "tests"),
):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

from components.phone import v08_emergent_echoes_view as view  # noqa: E402
from chiyo_bundle import lived_context_bridge as context_bridge  # noqa: E402

T0 = "2026-11-16T09:00:00+08:00"
T1 = "2026-11-16T09:01:00+08:00"
T2 = "2026-11-17T09:00:00+08:00"
T3 = "2026-11-17T09:05:00+08:00"
T4 = "2026-11-18T09:00:00+08:00"
T5 = "2026-11-18T09:05:00+08:00"

PHRASE = "窗边时间"
FIRST_MEANING = "傍晚在窗边安静共读"
SECOND_MEANING = "各看各的书，先不聊天"
ORIGIN = "看海回来那天"
OTHER_PHRASE = "码头见"


def _snapshot(root: Path) -> dict[str, tuple[int, str]]:
    snap: dict[str, tuple[int, str]] = {}
    if not root.exists():
        return snap
    for path in sorted(root.rglob("*")):
        rel = str(path.relative_to(root)).replace("\\", "/")
        if path.is_file() and not path.is_symlink():
            snap[rel] = (int(path.stat().st_size), hashlib.sha256(path.read_bytes()).hexdigest())
        else:
            snap[rel] = (-1, "dir")
    return snap


class DailyIdiomChangeTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="v08-idiom-change-")
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    # -- real doors -------------------------------------------------------
    def mutate(
        self,
        payload: dict[str, Any],
        *,
        actor: str,
        now: str,
        root: Optional[Path] = None,
    ) -> tuple[int, dict[str, Any]]:
        return view.mutate_v08_emergent_echoes_view(
            root or self.root, payload, actor_side=actor, now_iso=now
        )

    def applied(
        self,
        payload: dict[str, Any],
        *,
        actor: str,
        now: str,
        root: Optional[Path] = None,
    ) -> dict[str, Any]:
        code, doc = self.mutate(payload, actor=actor, now=now, root=root)
        self.assertEqual(code, 200, doc)
        self.assertTrue(doc.get("ok"), doc)
        return doc

    def read(self, *, root: Optional[Path] = None) -> tuple[int, dict[str, Any]]:
        return view.read_v08_emergent_echoes_view(root or self.root)

    def _ctx_cfg(self, root: Path) -> dict[str, Any]:
        return {
            "day_root": str(root),
            "memory": True,
            "memory_tool_policy": "restricted",
            "phone": {
                "enabled": False,
                "profile_home": str(root),
                "private_artifacts": True,
            },
        }

    def chat_context(self, incoming: str, *, root: Optional[Path] = None) -> str:
        """The real per-turn lived context the character actually receives."""

        base = root or self.root
        return context_bridge.build_lived_turn_context(base, self._ctx_cfg(base), incoming)

    @staticmethod
    def idiom_line(ctx: str) -> str:
        for line in ctx.splitlines():
            if "默契说法" in line:
                return line
        return ""

    # -- seeding through the two sides' own actions -----------------------
    def seed_confirmed_idiom(
        self,
        *,
        root: Optional[Path] = None,
        phrase: str = PHRASE,
        meaning: str = FIRST_MEANING,
        origin: str = ORIGIN,
    ) -> str:
        base = root or self.root
        doc = self.applied(
            {
                "action": "propose_shared_idiom",
                "phrase": phrase,
                "meaning_cn": meaning,
                "origin_summary_cn": origin,
            },
            actor="partner",
            now=T0,
            root=base,
        )
        idiom_id = str(doc["data"]["shared_idioms"][-1]["idiom_id"])
        confirmed = self.applied(
            {"action": "confirm_shared_idiom", "idiom_id": idiom_id},
            actor="subject",
            now=T1,
            root=base,
        )
        self.assertEqual(confirmed["data"]["shared_idioms"][-1]["status"], "confirmed")
        return idiom_id

    def idiom_row(self, *, root: Optional[Path] = None, phrase: str = PHRASE) -> dict[str, Any]:
        code, doc = self.read(root=root)
        self.assertEqual(code, 200, doc)
        rows = [row for row in doc["data"]["shared_idioms"] if row["phrase"] == phrase]
        self.assertEqual(len(rows), 1, rows)
        return rows[0]

    # -- 1. first agreed meaning + pending change is not a fact -----------
    def test_01_first_agreed_meaning_then_pending_change_stays_old(self) -> None:
        idiom_id = self.seed_confirmed_idiom()

        # The phrase actually appears in the partner's own words.
        before = self.chat_context("今晚要不要窗边时间")
        line = self.idiom_line(before)
        self.assertIn(PHRASE, line)
        self.assertIn(FIRST_MEANING, line)
        self.assertNotIn(SECOND_MEANING, line)
        # Obligation-free, not an instruction to perform anything.
        self.assertIn("不必勉强照演", line)

        # One side suggests a new meaning; the other has not confirmed yet.
        proposed = self.applied(
            {
                "action": "propose_idiom_revision",
                "idiom_id": idiom_id,
                "meaning_cn": SECOND_MEANING,
                "note_cn": "今天想安静点",
            },
            actor="subject",
            now=T2,
        )
        row = proposed["data"]["shared_idioms"][0]
        self.assertEqual(row["meaning_in_effect"], True)
        self.assertEqual(row["effective_meaning_cn"], FIRST_MEANING)
        self.assertEqual(row["pending_meaning_cn"], SECOND_MEANING)
        # The pending meaning is explicitly *not* in effect -- never two facts at once.
        self.assertIs(row["pending_meaning_in_effect"], False)
        self.assertIn("仍按原意", row["pending_meaning_note_cn"])

        pending_ctx = self.chat_context("明天还用窗边时间吗", root=None)
        pending_line = self.idiom_line(pending_ctx)
        self.assertIn(FIRST_MEANING, pending_line)
        self.assertNotIn(SECOND_MEANING, pending_line)

        # The view's own summary keeps the same rule.
        summary = view.summarize_emergent_echoes_for_context(
            self.root, incoming_text="明天还用窗边时间吗", include_private=True
        )
        self.assertIn(FIRST_MEANING, summary)
        self.assertIn("改意尚未确认", summary)

    # -- 2. decline or withdraw keeps the original meaning ----------------
    def test_02_decline_or_withdraw_keeps_original_meaning(self) -> None:
        idiom_id = self.seed_confirmed_idiom()

        # The proposer suggests, then the *other* side does not take it.
        self.applied(
            {
                "action": "propose_idiom_revision",
                "idiom_id": idiom_id,
                "meaning_cn": SECOND_MEANING,
            },
            actor="subject",
            now=T2,
        )
        declined = self.applied(
            {"action": "keep_idiom_meaning", "idiom_id": idiom_id, "note_cn": "今天还是想一起坐"},
            actor="partner",
            now=T3,
        )
        row = declined["data"]["shared_idioms"][0]
        self.assertEqual(row["meaning_cn"], FIRST_MEANING)
        self.assertIsNone(row["pending_meaning_cn"])
        self.assertIsNone(row["pending_revision"])
        self.assertEqual(row["kept_revisions"][-1]["decision"], "declined_by_other_side")
        self.assertEqual(row["kept_revisions"][-1]["meaning_cn"], SECOND_MEANING)
        still_old = self.idiom_line(self.chat_context("窗边时间还作数吗"))
        self.assertIn(FIRST_MEANING, still_old)
        self.assertNotIn(SECOND_MEANING, still_old)

        # The proposer may also withdraw their own unconfirmed change.
        self.applied(
            {
                "action": "propose_idiom_revision",
                "idiom_id": idiom_id,
                "meaning_cn": "改成各看各的",
            },
            actor="partner",
            now=T4,
        )
        withdrawn = self.applied(
            {"action": "keep_idiom_meaning", "idiom_id": idiom_id},
            actor="partner",
            now=T5,
        )
        row = withdrawn["data"]["shared_idioms"][0]
        self.assertEqual(row["meaning_cn"], FIRST_MEANING)
        self.assertEqual(row["kept_revisions"][-1]["decision"], "withdrawn_by_proposer")
        self.assertFalse(
            [item for item in (row.get("meaning_revisions") or []) if item["meaning_cn"] == "改成各看各的"]
        )
        self.assertIn(FIRST_MEANING, self.idiom_line(self.chat_context("窗边时间")))
        self.assertNotIn("改成各看各的", self.idiom_line(self.chat_context("窗边时间")))

    # -- 3. after mutual agreement only the new meaning is explained ------
    def test_03_confirmed_change_wins_across_turns_and_old_is_readable(self) -> None:
        idiom_id = self.seed_confirmed_idiom()
        self.applied(
            {
                "action": "propose_idiom_revision",
                "idiom_id": idiom_id,
                "meaning_cn": SECOND_MEANING,
                "origin_summary_cn": "这两天各自赶稿后自然叫起来的",
            },
            actor="partner",
            now=T2,
        )
        confirmed = self.applied(
            {"action": "confirm_idiom_revision", "idiom_id": idiom_id},
            actor="subject",
            now=T3,
        )
        row = confirmed["data"]["shared_idioms"][0]
        self.assertEqual(row["meaning_cn"], SECOND_MEANING)
        self.assertTrue(row["meaning_in_effect"])
        self.assertIsNone(row["pending_meaning_cn"])
        # The first agreed meaning is still readable as superseded history.
        self.assertIn(FIRST_MEANING, [item["meaning_cn"] for item in row["superseded_meanings"]])
        self.assertEqual(row["meaning_revisions"][-1]["confirmed_by"], "subject")
        self.assertIn(SECOND_MEANING, row["compact_cue"])

        # Successive turns: only the current agreement is ever explained.
        for _ in range(2):
            ctx = self.chat_context("晚点要不要窗边时间")
            line = self.idiom_line(ctx)
            self.assertIn(PHRASE, line)
            self.assertIn(SECOND_MEANING, line)
            self.assertNotIn(FIRST_MEANING, line)

        # The usage can keep drifting: a second agreed change replaces the first,
        # while both earlier meanings stay readable as superseded history.
        self.applied(
            {
                "action": "propose_idiom_revision",
                "idiom_id": idiom_id,
                "meaning_cn": "各自做自己的事，偶尔抬头",
            },
            actor="subject",
            now="2026-11-19T09:00:00+08:00",
        )
        third = self.applied(
            {"action": "confirm_idiom_revision", "idiom_id": idiom_id},
            actor="partner",
            now="2026-11-19T09:05:00+08:00",
        )["data"]["shared_idioms"][0]
        self.assertEqual(third["meaning_cn"], "各自做自己的事，偶尔抬头")
        self.assertEqual(
            [item["meaning_cn"] for item in third["superseded_meanings"]],
            [FIRST_MEANING, SECOND_MEANING],
        )
        final_line = self.idiom_line(self.chat_context("今晚窗边时间？"))
        self.assertIn("各自做自己的事，偶尔抬头", final_line)
        self.assertNotIn(SECOND_MEANING, final_line)

    # -- 4. no guessed consent, no unilateral confirmation ----------------
    def test_04_no_guessed_or_unilateral_confirmation(self) -> None:
        # Revising a phrase that was never mutually confirmed is refused.
        doc = self.applied(
            {
                "action": "propose_shared_idiom",
                "phrase": "留半页",
                "meaning_cn": "写东西先留最后半页",
                "origin_summary_cn": "一起改稿时",
            },
            actor="partner",
            now=T0,
        )
        unconfirmed_id = str(doc["data"]["shared_idioms"][-1]["idiom_id"])
        code, refused = self.mutate(
            {"action": "propose_idiom_revision", "idiom_id": unconfirmed_id, "meaning_cn": "随便改"},
            actor="subject",
            now=T1,
        )
        self.assertEqual(refused["reason_code"], "IDIOM_NOT_CONFIRMED", refused)
        self.assertNotEqual(code, 200)

        idiom_id = self.seed_confirmed_idiom()
        # Confirm with nothing pending.
        code, refused = self.mutate(
            {"action": "confirm_idiom_revision", "idiom_id": idiom_id},
            actor="partner",
            now=T2,
        )
        self.assertEqual(refused["reason_code"], "NO_PENDING_IDIOM_REVISION", refused)
        # A change identical to the current meaning is not a change.
        code, refused = self.mutate(
            {"action": "propose_idiom_revision", "idiom_id": idiom_id, "meaning_cn": FIRST_MEANING},
            actor="subject",
            now=T2,
        )
        self.assertEqual(refused["reason_code"], "IDIOM_MEANING_UNCHANGED", refused)

        self.applied(
            {"action": "propose_idiom_revision", "idiom_id": idiom_id, "meaning_cn": SECOND_MEANING},
            actor="subject",
            now=T2,
        )
        before = _snapshot(self.root)
        # The proposer cannot confirm their own change.
        code, refused = self.mutate(
            {"action": "confirm_idiom_revision", "idiom_id": idiom_id},
            actor="subject",
            now=T3,
        )
        self.assertEqual(refused["reason_code"], "SELF_CONFIRM_FORBIDDEN", refused)
        # Nor may a second competing pending change from the other side pile up.
        code, refused = self.mutate(
            {"action": "propose_idiom_revision", "idiom_id": idiom_id, "meaning_cn": "第三个版本"},
            actor="partner",
            now=T3,
        )
        self.assertEqual(refused["reason_code"], "PENDING_IDIOM_REVISION_EXISTS", refused)
        # A refused write leaves the file untouched.
        self.assertEqual(_snapshot(self.root), before)
        self.assertEqual(self.idiom_row()["meaning_cn"], FIRST_MEANING)

    # -- 5. another profile with the same words is not affected ----------
    def test_05_other_profile_keeps_its_own_meaning(self) -> None:
        other = Path(tempfile.mkdtemp(prefix="v08-idiom-other-"))
        try:
            idiom_id = self.seed_confirmed_idiom()
            self.seed_confirmed_idiom(root=other, meaning=FIRST_MEANING)
            other_doc = self.applied(
                {
                    "action": "propose_shared_idiom",
                    "phrase": OTHER_PHRASE,
                    "meaning_cn": "码头那家店碰头",
                    "origin_summary_cn": "上周去码头",
                },
                actor="partner",
                now=T1,
                root=other,
            )
            other_second_id = str(other_doc["data"]["shared_idioms"][-1]["idiom_id"])
            self.applied(
                {"action": "confirm_shared_idiom", "idiom_id": other_second_id},
                actor="subject",
                now=T1,
                root=other,
            )

            # This profile alone changes the meaning.
            self.applied(
                {
                    "action": "propose_idiom_revision",
                    "idiom_id": idiom_id,
                    "meaning_cn": SECOND_MEANING,
                },
                actor="subject",
                now=T2,
            )
            self.applied(
                {"action": "confirm_idiom_revision", "idiom_id": idiom_id},
                actor="partner",
                now=T3,
            )

            mine = self.idiom_line(self.chat_context("今晚要不要窗边时间"))
            theirs = self.idiom_line(self.chat_context("今晚要不要窗边时间", root=other))
            self.assertIn(SECOND_MEANING, mine)
            self.assertNotIn(FIRST_MEANING, mine)
            self.assertIn(FIRST_MEANING, theirs)
            # The other profile's own phrase never leaks into this profile's turn.
            self.assertNotIn(OTHER_PHRASE, mine)
            self.assertIn(OTHER_PHRASE, self.chat_context("去码头见吗", root=other))
        finally:
            import shutil

            shutil.rmtree(other, ignore_errors=True)

    # -- 6. reading explains, never executes today's invitation ----------
    def test_06_reading_is_zero_write_and_transforms_no_invitation(self) -> None:
        idiom_id = self.seed_confirmed_idiom()
        self.applied(
            {
                "action": "propose_idiom_revision",
                "idiom_id": idiom_id,
                "meaning_cn": SECOND_MEANING,
            },
            actor="partner",
            now=T2,
        )
        before = _snapshot(self.root)
        for _ in range(3):
            ctx = self.chat_context("今晚就窗边时间吧，你来定")
            self.assertIn("默契说法", ctx)
        self.assertEqual(_snapshot(self.root), before, "reading must stay 100% zero-write")

        # Only the echoes state file (plus its transient lock) exists: no activity,
        # plan or schedule was made by explaining the phrase.
        files = sorted(
            str(path.relative_to(self.root)).replace("\\", "/")
            for path in self.root.rglob("*")
            if path.is_file()
        )
        self.assertTrue(
            all(name.startswith("phone/v08_emergent_echoes.json") for name in files), files
        )
        code, doc = self.read()
        self.assertEqual(doc["data"]["day_directions"], [])
        self.assertEqual(doc["llm_calls"], 0)

        # The matching row carries only the obligation-free cue: it never decides
        # today's invitation, and it keeps the two-sided participation scope.
        matched = view.summarize_emergent_echoes_for_context(
            self.root, incoming_text="今晚就窗边时间吧，你来定", include_private=True
        )
        self.assertIn("不必勉强照演", matched)
        self.assertNotIn("已安排", matched)
        self.assertNotIn("日程", matched)
        row = self.idiom_row()
        self.assertIs(row["public_npc_visible"], False)
        self.assertIs(row["neighborhood_isolated"], True)
        self.assertNotIn("accepted_invitation", row)


if __name__ == "__main__":
    unittest.main()
