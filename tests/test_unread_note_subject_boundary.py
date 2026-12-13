#!/usr/bin/env python3
"""An unread written slip is paper, not knowledge -- on every subject channel.

The partner really leaves a genuinely written slip on the dining table while the
same instance is really out at the street corner.  The slip physically exists and
the author/admin copies still carry its words, but the character's own ordinary
surfaces -- her matter view, the phone's living-traces projection, the ordinary
daily candidates and the rendered chat background -- must not read the note for
her.  Only a real ``READ_INSCRIBED_NOTE`` at the table hands her the words.

After she has read it, those words are hers to remember.  If the author later
rewrites the slip, the new words are *not* retroactively known: her own surfaces
drop the text, the honest read state returns to ``unread`` and the calm look cue
comes back.  The read fact (she did read an older sentence) stays.

Existing legal content is untouched: the paper itself stays visible, a declared
readable book's pages remain readable, the partner/author projection, the local
editor/admin read and the phone's partner view still show the written words.

Run (WSL): ``python -B -m unittest tests.test_unread_note_subject_boundary -v``.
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
    if str(_entry) not in sys.path:
        sys.path.insert(0, str(_entry))

# Bind the shared transaction guard before the phone bridge installs its shim.
from components.life.scripts import state_tx_guard as _state_tx_guard  # noqa: E402,F401

import v02_v03_daily_loop_bridge as bridge  # noqa: E402
from chiyo_bundle import lived_context_bridge as lcb  # noqa: E402
from components.phone.v04_neighborhood_view import mutate_v04_neighborhood_view  # noqa: E402
from components.phone.v08_living_traces_view import read_v08_living_traces_view  # noqa: E402
from components.world.scripts import v08_universal_matter as matter  # noqa: E402

# v0.4 travel takes a real POSIX file lock; native Windows degrades to a shim.
_POSIX_ONLY = unittest.skipIf(
    os.name == "nt", "real v0.4 travel needs POSIX file locks (run under WSL)"
)

T0 = "2026-11-16T09:00:00+08:00"
T_ARRIVE_OUT = "2026-11-16T09:06:00+08:00"
T_NOTE = "2026-11-16T09:07:00+08:00"
T_AWAY = "2026-11-16T09:08:00+08:00"
T_RETURN = "2026-11-16T09:30:00+08:00"
T_ARRIVE_HOME = "2026-11-16T09:36:00+08:00"
T_HOME = "2026-11-16T09:37:00+08:00"

NOTE_ID = "partner_note_01"
NOTE_LABEL = "伴侣留下的便条"
WORDS = "饭在锅里"


class UnreadNoteSubjectBoundaryTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="v08-unread-note-boundary-")
        self.root = Path(self._tmp.name)
        (self.root / "phone").mkdir()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    # -- real travel (product commands, not a hand-written journey) --------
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

    def leave_and_come_back(self) -> None:
        self.travel("street_corner", now=T0)
        self.arrive(now=T_ARRIVE_OUT)
        self.assertEqual(
            matter._subject_presence_zero_write(self.root)["place_id"], "street_corner"
        )
        self.bring_note(now=T_NOTE)
        self.travel("home", now=T_RETURN)
        self.arrive(now=T_ARRIVE_HOME)
        self.assertEqual(matter._subject_presence_zero_write(self.root)["place_id"], "home")

    # -- ordinary matter acts ---------------------------------------------
    def act(self, payload: dict, *, now: str = T_HOME) -> dict:
        return matter.compose_open_act(self.root, payload, now_iso=now)

    def bring_note(self, *, text: str = WORDS, now: str = T_NOTE, object_id: str = NOTE_ID) -> dict:
        out = matter.partner_bring_item(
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
        self.assertEqual(out["status"], "applied", out)
        return out

    def collect(self, *, now: str = T_HOME) -> dict:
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

    # -- real read-only surfaces ------------------------------------------
    def space(self, *, actor: str = "subject", now: str = T_HOME) -> dict:
        return matter.read_matter_space_view(self.root, actor_side=actor, now_iso=now)

    def row(self, *, actor: str = "subject", now: str = T_HOME, object_id: str = NOTE_ID) -> dict:
        for obj in self.space(actor=actor, now=now)["objects"]:
            if obj["object_id"] == object_id:
                return obj
        raise AssertionError(f"object not in {actor} view: {object_id}")

    def phone(self, *, subject_capability: bool, now: str = T_HOME) -> dict:
        code, body = read_v08_living_traces_view(
            self.root, has_subject_capability=subject_capability, now_iso=now
        )
        self.assertEqual(code, 200, json.dumps(body, ensure_ascii=False)[:400])
        return body

    def chat_background(self, *, now: str = T_HOME) -> str:
        cfg = {
            "day_root": str(self.root),
            "memory": True,
            "memory_tool_policy": "restricted",
            "phone": {"enabled": False, "private_artifacts": True},
        }
        return lcb.render_lived_companion_context(self.root, cfg, "在吗", now_iso=now)

    def state(self) -> dict:
        return matter._read_state_zero_write(self.root)

    def raw_row(self, object_id: str = NOTE_ID) -> dict:
        return self.state()["matter_objects"][object_id]

    @staticmethod
    def blob(value: Any) -> str:
        return value if isinstance(value, str) else json.dumps(
            value, ensure_ascii=False, default=str
        )

    # -- the boundary ------------------------------------------------------
    @_POSIX_ONLY
    def test_real_outing_keeps_words_off_every_subject_surface(self) -> None:
        self.travel("street_corner", now=T0)
        self.arrive(now=T_ARRIVE_OUT)
        self.bring_note(now=T_NOTE)

        # The author's own copy still carries the words.
        self.assertEqual(self.raw_row()["inscribed_text_cn"], WORDS)
        # Her ordinary matter view keeps the paper (it exists, it has writing)
        # but not the words, and says honestly that it is unread.
        row = self.row(now=T_AWAY)
        self.assertEqual(row["label_cn"], NOTE_LABEL)
        self.assertIsNone(row["inscribed_text_cn"])
        self.assertEqual(row["note_read_state"], "unread")
        self.assertNotIn(WORDS, self.blob(row))

        # Author/partner projections and the local editor/admin read still show
        # his own written words.
        self.assertEqual(self.row(actor="partner", now=T_AWAY)["inscribed_text_cn"], WORDS)
        provenance = matter.read_object_provenance_zero_write(
            self.root, NOTE_ID, actor_side="partner"
        )
        self.assertEqual(provenance["inscribed_text_cn"], WORDS)
        builder = matter.read_builder_object_zero_write(self.root, NOTE_ID, now_iso=T_AWAY)
        self.assertEqual(builder["actual"]["inscribed_text_cn"], WORDS)
        self.assertIsNone(builder["character"]["inscribed_text_cn"])

        # The phone's character projection and the rendered chat background do
        # not read it for her; the partner's phone view does.
        self.assertNotIn(WORDS, self.blob(self.phone(subject_capability=True, now=T_AWAY)))
        self.assertIn(WORDS, self.blob(self.phone(subject_capability=False, now=T_AWAY)))
        self.assertNotIn(WORDS, self.chat_background(now=T_AWAY))

        # No ordinary candidate leaks it, and none offers a look from the street.
        away_candidates = self.collect(now=T_AWAY)
        self.assertNotIn(WORDS, self.blob(away_candidates))
        self.assertEqual(self.read_note_refs(away_candidates), [])

    @_POSIX_ONLY
    def test_real_return_offers_a_look_and_only_reading_gives_the_words(self) -> None:
        self.leave_and_come_back()

        # Home, at the table: the paper is there, the words still are not.
        self.assertEqual(self.row()["label_cn"], NOTE_LABEL)
        self.assertIsNone(self.row()["inscribed_text_cn"])
        collected = self.collect()
        refs = self.read_note_refs(collected)
        self.assertEqual(len(refs), 1, refs)
        cue = next(d for d in self.descriptors(collected) if d.get("source_ref") == refs[0])
        self.assertNotIn(WORDS, self.blob(cue))
        self.assertNotIn(WORDS, self.blob(self.phone(subject_capability=True)))
        self.assertNotIn(WORDS, self.chat_background())

        # Letting the cue pass is not reading: the words stay off her surfaces.
        self.assertIsNone(self.row()["inscribed_text_cn"])
        self.assertEqual(self.row()["note_read_state"], "unread")

        # A real look at the table finally hands her the sentence.
        read = self.act({
            "intent_cn": "拿起那张写着字的纸，看看上面写了什么",
            "steps": [{"op": "READ_INSCRIBED_NOTE", "object_id": NOTE_ID}],
        })
        self.assertEqual(read["status"], "applied", read)
        step = read["step_results"][0]
        self.assertTrue(step["read_complete"])
        self.assertEqual(step["text_cn"], WORDS)
        self.assertEqual(self.row()["note_read_state"], "read")
        self.assertEqual(self.row()["inscribed_text_cn"], WORDS)
        self.assertEqual(self.read_note_refs(self.collect(now="2026-11-16T09:39:00+08:00")), [])

    @_POSIX_ONLY
    def test_shut_lid_keeps_the_words_off_her_view_and_the_cue(self) -> None:
        self.leave_and_come_back()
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
        }, now=T_HOME)
        self.act({
            "intent_cn": "把便条放进小盒再盖上",
            "steps": [
                {"op": "PLACE_INSIDE", "object_id": NOTE_ID, "target_parent_id": "note_box_01"},
                {"op": "PLACE_OR_MOVE", "object_id": "note_box_01",
                 "target_parent_id": "dining_table", "open_state": "closed"},
            ],
        }, now="2026-11-16T09:38:00+08:00")

        self.assertIsNone(self.row(now="2026-11-16T09:39:00+08:00")["inscribed_text_cn"])
        self.assertNotIn(WORDS, self.blob(self.phone(subject_capability=True, now="2026-11-16T09:39:00+08:00")))
        self.assertEqual(self.read_note_refs(self.collect(now="2026-11-16T09:39:00+08:00")), [])

    @_POSIX_ONLY
    def test_declared_readable_pages_stay_available_while_note_words_do_not(self) -> None:
        self.leave_and_come_back()
        self.act({
            "intent_cn": "把随身小册放在餐桌",
            "steps": [{
                "op": "INTRODUCE_ITEM",
                "object_id": "travel_reader_01",
                "label_cn": "随身小册",
                "item_kind": "everyday",
                "target_parent_id": "dining_table",
                "use_profile": {
                    "capabilities": [{
                        "capability_id": "book_pages",
                        "kind": "readable",
                        "allowed_actors": ["subject"],
                        "pages": ["小册第一页：海边的路线", "小册第二页：回程的石阶"],
                    }]
                },
            }],
        }, now="2026-11-16T09:38:00+08:00")

        view_blob = self.blob(self.phone(subject_capability=True, now="2026-11-16T09:39:00+08:00"))
        # A declared readable capability is existing legal content and stays
        # usable; the note's unread words do not become the reason to hide it.
        reader = self.row(object_id="travel_reader_01", now="2026-11-16T09:39:00+08:00")
        capabilities = (reader.get("use_profile") or {}).get("capabilities") or []
        self.assertTrue(any(
            cap.get("kind") == "readable" and cap.get("has_content")
            and "subject" in (cap.get("allowed_actors") or [])
            for cap in capabilities
        ), capabilities)
        # The physical paper stays visible; only its unread words are withheld.
        self.assertIn(NOTE_LABEL, view_blob)
        self.assertNotIn(WORDS, view_blob)

    @_POSIX_ONLY
    def test_rewritten_words_are_not_known_until_she_looks_again(self) -> None:
        self.leave_and_come_back()
        first = self.act({
            "intent_cn": "拿起那张写着字的纸，看看上面写了什么",
            "steps": [{"op": "READ_INSCRIBED_NOTE", "object_id": NOTE_ID}],
        }, now="2026-11-16T09:38:00+08:00")
        self.assertEqual(first["step_results"][0]["text_cn"], WORDS)
        self.assertEqual(self.row(now="2026-11-16T09:38:00+08:00")["note_read_state"], "read")
        read_at = self.raw_row().get("subject_note_read_at")
        self.assertTrue(read_at)

        # The author/admin rewrites the same slip between her looks.  This is an
        # author-side edit, not a character action or a hand-written location.
        new_words = "菜在冰箱里"
        path = matter.state_path(self.root)
        doc = json.loads(path.read_text(encoding="utf-8"))
        doc["matter_objects"][NOTE_ID]["inscribed_text_cn"] = new_words
        path.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")

        # She remembers that she read an older sentence (the read fact stays),
        # but the newer words are not silently attributed to her.
        later = "2026-11-16T09:40:00+08:00"
        self.assertEqual(self.raw_row()["inscribed_text_cn"], new_words)
        self.assertEqual(self.raw_row().get("subject_note_read_at"), read_at)
        row = self.row(now=later)
        self.assertEqual(row["note_read_state"], "unread")
        self.assertIsNone(row["inscribed_text_cn"])
        self.assertNotIn(new_words, self.blob(row))
        self.assertNotIn(new_words, self.blob(self.phone(subject_capability=True, now=later)))
        self.assertNotIn(new_words, self.chat_background(now=later))
        self.assertEqual(len(self.read_note_refs(self.collect(now=later))), 1)

        # A fresh real look at the rewritten slip is what makes the new words hers.
        second = self.act({
            "intent_cn": "再看一眼那张纸，看看现在上面写了什么",
            "steps": [{"op": "READ_INSCRIBED_NOTE", "object_id": NOTE_ID}],
        }, now="2026-11-16T09:41:00+08:00")
        self.assertEqual(second["step_results"][0]["text_cn"], new_words)
        self.assertEqual(self.row(now="2026-11-16T09:41:00+08:00")["inscribed_text_cn"], new_words)


if __name__ == "__main__":
    unittest.main()
