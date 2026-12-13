#!/usr/bin/env python3
"""Come home to a note: the partner's real slip is read only when she looks.

One isolated instance, one real outing.  While she is away the partner leaves a
genuinely written paper slip on the dining table through the existing
``partner_bring_item`` gate.  Being away does not read it, thank anyone or accept
any task.  Back home, in plain sight, the ordinary daily candidates offer one
calm chance to look; selecting it yields the words actually on the paper.  A
smudged slip yields only what is still visible; a slip taken away or shut away
before she looks never leaks its words.  The words are the partner's -- the
engine never turns them into a meal or a task.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
for _entry in (
    str(ROOT),
    str(ROOT / "components"),
    str(ROOT / "components" / "life" / "scripts"),
    str(ROOT / "components" / "world" / "scripts"),
    str(ROOT / "components" / "phone"),
    str(ROOT / "tests"),
):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

import v02_v03_daily_loop_bridge as bridge  # noqa: E402
import v04_neighborhood_living as v04_engine  # noqa: E402
from components.phone.v04_neighborhood_view import mutate_v04_neighborhood_view  # noqa: E402
from components.world.scripts import v08_universal_matter as matter  # noqa: E402

# v0.4 travel takes a real POSIX file lock; native Windows degrades to a shim.
_POSIX_ONLY = unittest.skipIf(
    os.name == "nt", "real v0.4 travel needs POSIX file locks (run under WSL)"
)

T0 = "2026-11-16T09:00:00+08:00"
NOTE_ID = "partner_note_01"
NOTE_LABEL = "伴侣留下的便条"


def _at(minutes: int, base: str = T0) -> str:
    return (datetime.fromisoformat(base) + timedelta(minutes=minutes)).isoformat(
        timespec="seconds"
    )


class ComeHomeToANoteTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="v08-come-home-note-")
        self.root = Path(self._tmp.name)
        (self.root / "phone").mkdir()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    # -- helpers ---------------------------------------------------------
    def act(self, payload: dict, *, now: str = T0) -> dict:
        return matter.compose_open_act(self.root, payload, now_iso=now)

    def set_journey(self, *, state: str, place: str) -> None:
        doc = v04_engine.default_state()
        doc["journey"]["state"] = state
        doc["journey"]["current_place_id"] = place
        v04_engine.save_state_atomic(self.root, doc)

    # The real travel path -- product commands, not a hand-written journey.
    def travel(self, target: str, *, now: str) -> dict:
        code, body = mutate_v04_neighborhood_view(
            self.root,
            {"action": "start_journey", "target_place": target},
            actor_side="subject",
            now_iso=now,
        )
        self.assertEqual(code, 200, json.dumps(body, ensure_ascii=False)[:400])
        return body

    def arrive(self, *, now: str) -> dict:
        code, body = mutate_v04_neighborhood_view(
            self.root,
            {"action": "advance_or_turnback_journey", "operation": "advance"},
            actor_side="subject",
            now_iso=now,
        )
        self.assertEqual(code, 200, json.dumps(body, ensure_ascii=False)[:400])
        return body

    def bring_note(self, text: str, *, object_id: str = NOTE_ID, now: str = T0) -> dict:
        return matter.partner_bring_item(
            self.root,
            {
                "label_cn": NOTE_LABEL,
                "item_kind": "paper",
                "target_parent_id": "dining_table",
                "paper_like": True,
                "inscribed_text_cn": text,
                "object_id": object_id,
            },
            now_iso=now,
        )

    def collect(self, *, now: str = T0) -> dict:
        return bridge.collect_v02_v03_loop_candidates(self.root, now_iso=now)

    @staticmethod
    def descriptors(collected: dict) -> list[dict]:
        return [
            dict(desc)
            for desc in (collected.get("descriptors") or {}).values()
            if isinstance(desc, dict)
        ]

    def read_note_refs(self, collected: dict) -> list[str]:
        return [
            str(desc.get("source_ref") or "")
            for desc in self.descriptors(collected)
            if str(desc.get("source_ref") or "").startswith("v08_matter:read_note:")
        ]

    def descriptor(self, collected: dict, source_ref: str) -> dict:
        for desc in self.descriptors(collected):
            if desc.get("source_ref") == source_ref:
                return desc
        raise AssertionError(f"missing candidate {source_ref!r}")

    def event(self, collected: dict, source_ref: str, *, decision_id: str) -> dict:
        event = bridge.v02_v03_round_event_for_selected_candidate(
            collected, source_ref, decision_id=decision_id
        )
        self.assertIsInstance(event, dict, source_ref)
        return event

    def settle(self, event: dict, *, now: str = T0) -> dict:
        return bridge.settle_v02_v03_round_consequences(self.root, event, now_iso=now)

    def state(self) -> dict:
        return matter._read_state_zero_write(self.root)

    def row(self, object_id: str = NOTE_ID) -> dict:
        return self.state()["matter_objects"][object_id]

    def object_row(self, object_id: str, *, now: str = T0, actor: str = "subject") -> dict:
        for row in matter.read_matter_space_view(
            self.root, actor_side=actor, now_iso=now
        )["objects"]:
            if row["object_id"] == object_id:
                return row
        raise AssertionError(f"object not in view: {object_id}")

    def food_rows(self) -> list[dict]:
        return [
            obj
            for obj in self.state()["matter_objects"].values()
            if str(obj.get("item_kind")) in ("prepared_food", "drink")
        ]

    # -- the flagship experience ---------------------------------------
    @_POSIX_ONLY
    def test_away_then_home_reads_the_words_only_when_she_looks(self) -> None:
        # She really walks out through the product's own travel path; the slip is
        # left at home while she is genuinely at the street corner.
        self.travel("street_corner", now=T0)
        self.arrive(now=_at(6))
        self.bring_note("饭在锅里", now=_at(7))
        away = _at(8)

        # Away: the paper physically carries the words, but they are not hers to
        # know yet.  Her ordinary view keeps the paper and the honest read fact;
        # the author/partner view still shows the words he wrote.
        away_row = self.object_row(NOTE_ID, now=away)
        self.assertIsNone(away_row["inscribed_text_cn"])
        self.assertEqual(away_row["note_read_state"], "unread")
        self.assertNotIn("饭在锅里", json.dumps(away_row, ensure_ascii=False))
        author_row = self.object_row(NOTE_ID, now=away, actor="partner")
        self.assertEqual(author_row["inscribed_text_cn"], "饭在锅里")
        self.assertIsNone(self.row().get("subject_note_read_at"))
        self.assertIsNone(self.row().get("subject_note_looked_at"))
        self.assertEqual(self.read_note_refs(self.collect(now=away)), [])
        # No thank-you, no accepted task, no meal conjured by the words.
        self.assertEqual(self.food_rows(), [])
        self.assertNotIn("subject", json.dumps(self.state().get("recent_acts") or []))

        # She really comes home; only now, in plain sight, the ordinary
        # candidates offer one calm look.
        self.travel("home", now=_at(30))
        self.arrive(now=_at(36))
        home = _at(37)
        # At the table there is paper, but not read words yet.
        home_row = self.object_row(NOTE_ID, now=home)
        self.assertIsNone(home_row["inscribed_text_cn"])
        self.assertEqual(home_row["note_read_state"], "unread")
        collected = self.collect(now=home)
        refs = self.read_note_refs(collected)
        self.assertEqual(len(refs), 1, refs)
        ref = refs[0]
        desc = self.descriptor(collected, ref)
        self.assertEqual(
            desc["open_act_payload"]["steps"][0]["op"], "READ_INSCRIBED_NOTE"
        )
        # The cue never contains the message: choosing it is the look.
        self.assertNotIn("饭在锅里", json.dumps(desc, ensure_ascii=False))

        # Letting the cue pass without choosing it is not reading.
        self.assertEqual(matter.note_read_state(self.row()), "unread")
        self.assertEqual(len(self.read_note_refs(self.collect(now=_at(38)))), 1)
        self.assertIsNone(self.object_row(NOTE_ID, now=_at(38))["inscribed_text_cn"])

        before_ids = set(self.state()["matter_objects"])
        event = self.event(collected, ref, decision_id="note-read-1")
        settled = self.settle(event, now=_at(39))
        self.assertEqual(settled["status"], "APPLIED", settled)
        read_step = settled["details"]["v08_matter_act"]["step_results"][0]
        self.assertEqual(read_step["op"], "READ_INSCRIBED_NOTE")
        self.assertEqual(read_step["text_cn"], "饭在锅里")
        self.assertTrue(read_step["read_complete"])
        self.assertTrue(read_step["first_read"])
        self.assertEqual(read_step["note_read_state"], "read")

        # The paper itself is unchanged; what changed is that she has read it.
        self.assertEqual(self.row()["inscribed_text_cn"], "饭在锅里")
        read_row = self.object_row(NOTE_ID, now=_at(39))
        self.assertEqual(read_row["note_read_state"], "read")
        self.assertEqual(read_row["inscribed_text_cn"], "饭在锅里")
        # The words stayed words -- no food or task object appeared out of the
        # note, and nothing was accepted on her behalf.
        self.assertEqual(self.food_rows(), [])
        self.assertEqual(set(self.state()["matter_objects"]), before_ids)
        self.assertIsNone(self.row().get("proposed_use"))

        # Having read it once is enough: no repeated check-in candidate.
        self.assertEqual(self.read_note_refs(self.collect(now=_at(40))), [])

    def test_other_words_on_another_slip_read_as_written(self) -> None:
        self.set_journey(state="at_place", place="home")
        other_id = "partner_note_02"
        self.bring_note("钥匙在花盆下面", object_id=other_id)

        collected = self.collect()
        refs = [
            ref
            for ref in self.read_note_refs(collected)
            if ref.endswith(other_id)
        ]
        self.assertEqual(len(refs), 1, refs)
        event = self.event(collected, refs[0], decision_id="note-read-other")
        settled = self.settle(event)
        self.assertEqual(settled["status"], "APPLIED", settled)
        read_step = settled["details"]["v08_matter_act"]["step_results"][0]
        self.assertEqual(read_step["text_cn"], "钥匙在花盆下面")
        self.assertEqual(
            self.state()["matter_objects"][other_id]["inscribed_text_cn"],
            "钥匙在花盆下面",
        )

    def test_damp_note_yields_only_what_is_left_visible(self) -> None:
        self.set_journey(state="at_place", place="home")
        self.bring_note("周三记得去看海")

        # Wet the slip through the existing moisture rule.
        wiped = self.act({
            "intent_cn": "手没擦干就碰了那张便签",
            "steps": [{"op": "CLEAN_SURFACE_OR_VESSEL", "target_id": NOTE_ID}],
        })
        self.assertEqual(wiped["status"], "applied", wiped)
        self.assertEqual(self.object_row(NOTE_ID)["note_legibility"], "smudged")

        first = self.act({
            "intent_cn": "拿起晕开的便签看看",
            "steps": [{"op": "READ_INSCRIBED_NOTE", "object_id": NOTE_ID}],
        })
        self.assertEqual(first["status"], "applied", first)
        step = first["step_results"][0]
        self.assertEqual(step["legibility"], "smudged")
        self.assertFalse(step["read_complete"])
        # The whole message is not claimed while the ink is smeared; only the
        # faint part already visible is returned, and no full read is recorded.
        self.assertIsNone(step["text_cn"])
        self.assertTrue(step["visible_text_cn"])
        self.assertEqual(step["note_read_state"], "looked_unreadable")
        self.assertIsNone(self.row().get("subject_note_read_at"))
        self.assertEqual(self.state()["matter_objects"][NOTE_ID]["inscribed_text_cn"], "周三记得去看海")

        # A look at a smudged slip is not a daily chore: no nagging re-offer.
        self.assertEqual(self.read_note_refs(self.collect(now=_at(1))), [])

        # Once the paper airs dry the same explicit look finally reads it.
        later = _at(121)
        self.assertEqual(self.object_row(NOTE_ID, now=later)["note_legibility"], "clear")
        second = self.act({
            "intent_cn": "纸干了，再看看上面写了什么",
            "steps": [{"op": "READ_INSCRIBED_NOTE", "object_id": NOTE_ID}],
        }, now=later)
        step2 = second["step_results"][0]
        self.assertTrue(step2["read_complete"])
        self.assertEqual(step2["text_cn"], "周三记得去看海")
        self.assertEqual(step2["note_read_state"], "read")

    def test_slip_taken_away_before_looking_never_leaks_the_words(self) -> None:
        self.set_journey(state="at_place", place="home")
        self.bring_note("饭在锅里")
        collected = self.collect()
        refs = self.read_note_refs(collected)
        self.assertEqual(len(refs), 1, refs)
        captured = self.descriptor(collected, refs[0])["open_act_payload"]

        # The partner quietly moves the slip; she has not witnessed it.
        moved = matter.partner_move_shared_object(
            self.root,
            {"object_id": NOTE_ID, "target_parent_id": "home_staging_corner"},
            now_iso=T0,
        )
        self.assertEqual(moved["status"], "applied", moved)

        with self.assertRaises(matter.V08MatterError) as ctx:
            self.act(captured)
        self.assertEqual(ctx.exception.reason_code, "OBJECT_NOT_AT_EXPECTED_SPOT")
        self.assertNotIn("饭在锅里", ctx.exception.message)
        # Not read, not even glanced at: no stale cue turned into knowledge.
        self.assertIsNone(self.row().get("subject_note_read_at"))
        self.assertIsNone(self.row().get("subject_note_looked_at"))
        self.assertEqual(matter.note_read_state(self.row()), "unread")
        self.assertEqual(self.read_note_refs(self.collect(now=_at(1))), [])

    def test_slip_shut_in_a_box_is_not_read_until_she_opens_it(self) -> None:
        self.set_journey(state="at_place", place="home")
        self.bring_note("饭在锅里")
        self.act({
            "intent_cn": "在餐桌放一个带盖的小盒",
            "steps": [{
                "op": "INTRODUCE_ITEM",
                "object_id": "note_box_01",
                "label_cn": "桌上的小盒",
                "item_kind": "vessel",
                "target_parent_id": "dining_table",
                "capacity_slots": 3,
                "open_state": "open",
            }],
        })
        self.act({
            "intent_cn": "把便条放进小盒再盖上",
            "steps": [
                {"op": "PLACE_INSIDE", "object_id": NOTE_ID, "target_parent_id": "note_box_01"},
                {"op": "PLACE_OR_MOVE", "object_id": "note_box_01",
                 "target_parent_id": "dining_table", "open_state": "closed"},
            ],
        })

        # Behind the lid there is no cue, and a direct look cannot read through it.
        self.assertEqual(self.read_note_refs(self.collect(now=_at(1))), [])
        with self.assertRaises(matter.V08MatterError) as ctx:
            self.act({
                "intent_cn": "隔着盒子读便条（不该可能）",
                "steps": [{"op": "READ_INSCRIBED_NOTE", "object_id": NOTE_ID}],
            }, now=_at(1))
        self.assertEqual(ctx.exception.reason_code, "OBJECT_NOT_AT_EXPECTED_SPOT")
        self.assertNotIn("饭在锅里", ctx.exception.message)
        self.assertEqual(matter.note_read_state(self.row()), "unread")

        # She really opens it; then the ordinary cue returns and the look works.
        self.act({
            "intent_cn": "打开小盒",
            "steps": [{"op": "PLACE_OR_MOVE", "object_id": "note_box_01",
                       "target_parent_id": "dining_table", "open_state": "open"}],
        }, now=_at(2))
        refs = self.read_note_refs(self.collect(now=_at(2)))
        self.assertEqual(len(refs), 1, refs)
        read = self.act({
            "intent_cn": "拿出便条看看",
            "steps": [{"op": "READ_INSCRIBED_NOTE", "object_id": NOTE_ID}],
        }, now=_at(3))
        self.assertEqual(read["step_results"][0]["text_cn"], "饭在锅里")


if __name__ == "__main__":
    unittest.main()
