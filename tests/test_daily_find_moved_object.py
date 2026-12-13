#!/usr/bin/env python3
"""通用日常：同一件东西被挪到她当下看不见的地方，怎么再被找回来。

Covers, against the real ``v08_universal_matter`` physics and the real
``v02_v03_daily_loop_bridge`` collect/settle path (0 product-model calls):

* the old open-place behaviour stays: a shared thing put down on a plain counter
  is seen again by one real look, and her last impression is refreshed;
* a thing shut inside a legal public container is *not* known by id: a real
  reach and a real look both come up empty, and neither the container, the real
  parent nor the other place reach the candidate, the receipt or her belief;
* only a real action (she opens the lid for real, or she is really where the
  thing is) turns "找不到" into "原来在这里", and only then does the same single
  object actually come into her hand;
* not finding it is an allowed ending: the search rests instead of being
  re-offered every round;
* every scan stays 100% zero-write.

The lid here is the owner's own ``open_state`` field, closed through the same
plain-state fixture route other suites use for side facts she did not witness.
It is a shut box, not a lock: this owner has no lock concept and none is added.

Run (WSL): ``python -m unittest tests.test_daily_find_moved_object -v``.
"""

from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
for _entry in (
    str(ROOT),
    str(ROOT / "components"),
    str(ROOT / "components" / "life" / "scripts"),
    str(ROOT / "components" / "world" / "scripts"),
    str(ROOT / "components" / "world" / "service"),
    str(ROOT / "components" / "phone"),
    str(ROOT / "tests"),
):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

import v02_v03_daily_loop_bridge as bridge  # noqa: E402
from components.world.scripts import v08_universal_matter as engine  # noqa: E402

T0 = "2026-11-20T09:00:00+08:00"
T_PLUS_5M = "2026-11-20T09:05:00+08:00"
T_PLUS_10M = "2026-11-20T09:10:00+08:00"
T_AFTER_REST = "2026-11-20T11:30:00+08:00"

#: A plain everyday object that already lives on the desk in a fresh instance.
PEN_ID = "pen_01"
#: A different id / different kind of thing, seeded for the shut-box case.
TIE_ID = "hair_tie_01"
TIE_LABEL = "发圈"
BOX_ID = "shared_pencil_box"
BOX_LABEL = "共用笔盒"


def _snapshot(root: Path) -> dict[str, tuple[int, int, str]]:
    snap: dict[str, tuple[int, int, str]] = {}
    if not root.exists():
        return snap
    for path in sorted(root.rglob("*")):
        rel = str(path.relative_to(root)).replace("\\", "/")
        stat = path.lstat()
        if path.is_file() and not path.is_symlink():
            snap[rel] = (
                int(stat.st_size),
                int(stat.st_mtime_ns),
                hashlib.sha256(path.read_bytes()).hexdigest(),
            )
        else:
            snap[rel] = (0, int(stat.st_mtime_ns), "dir")
    return snap


class _FindMovedBase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="v08-find-moved-")
        self.root = Path(self._tmp.name)
        (self.root / "phone").mkdir()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    # -- seeding ---------------------------------------------------------
    def act(self, payload: dict, *, now: str = T0) -> dict:
        return engine.compose_open_act(self.root, payload, now_iso=now)

    def introduce(self, object_id: str, label: str, kind: str, target: str, **extra: Any) -> dict:
        step = {
            "op": "INTRODUCE_ITEM",
            "object_id": object_id,
            "label_cn": label,
            "item_kind": kind,
            "target_parent_id": target,
        }
        step.update(extra)
        return self.act({"intent_cn": f"放入{label}", "steps": [step]})

    def partner_move(self, object_id: str, target: str, *, now: str = T0) -> dict:
        return engine.partner_move_shared_object(
            self.root, {"object_id": object_id, "target_parent_id": target}, now_iso=now
        )

    def shut_lid(self, object_id: str, *, now: str = T0) -> None:
        """The user really did shut that box; she was not watching it happen."""

        state = engine._read_state_zero_write(self.root)
        state["matter_objects"][object_id]["open_state"] = "closed"
        engine._bump(state, now)
        engine._atomic_write_state(self.root, state)

    # -- collection / event / settlement ---------------------------------
    def collect(self, *, now: str = T0) -> dict:
        return bridge.collect_v02_v03_loop_candidates(self.root, now_iso=now)

    @staticmethod
    def descriptors(collected: dict) -> list[dict]:
        return [
            dict(desc)
            for desc in (collected.get("descriptors") or {}).values()
            if isinstance(desc, dict)
        ]

    def matter_refs(self, collected: dict) -> list[str]:
        return [
            str(desc.get("source_ref") or "")
            for desc in self.descriptors(collected)
            if str(desc.get("source_ref") or "").startswith("v08_matter:")
        ]

    def look_refs(self, collected: dict) -> list[str]:
        return [ref for ref in self.matter_refs(collected) if ref.startswith("v08_matter:observe:")]

    def event(self, collected: dict, source_ref: str, *, decision_id: str) -> dict:
        event = bridge.v02_v03_round_event_for_selected_candidate(
            collected, source_ref, decision_id=decision_id
        )
        self.assertIsInstance(event, dict, source_ref)
        return event

    def settle(self, event: dict, *, now: str = T0) -> dict:
        return bridge.settle_v02_v03_round_consequences(self.root, event, now_iso=now)

    def state(self) -> dict:
        return engine._read_state_zero_write(self.root)

    def row(self, object_id: str) -> dict:
        return self.state()["matter_objects"][object_id]

    def assert_no_hint(self, blob: Any, *needles: str) -> None:
        text = blob if isinstance(blob, str) else json.dumps(blob, ensure_ascii=False, default=str)
        for needle in (BOX_ID, BOX_LABEL, *needles):
            if not needle:
                continue
            self.assertNotIn(needle, text, f"leaked {needle!r} into: {text[:400]}")

    def set_journey(self, *, state: str, place: str) -> None:
        import v04_neighborhood_living as v04_engine

        doc = v04_engine.default_state()
        doc["journey"]["state"] = state
        doc["journey"]["current_place_id"] = place
        v04_engine.save_state_atomic(self.root, doc)


class FindMovedObjectTest(_FindMovedBase):
    def test_01_open_public_counter_move_is_still_seen_by_one_real_look(self) -> None:
        """The already-green open-place path must stay exactly as it was."""

        self.partner_move(PEN_ID, "home_staging_corner")

        before_miss = self.collect()
        self.assertEqual(self.look_refs(before_miss), [], "no look cue before a real miss")

        with self.assertRaises(engine.V08MatterError) as ctx:
            self.act({
                "intent_cn": "顺手拿桌上的铅笔",
                "steps": [{"op": "PLACE_OR_MOVE", "object_id": PEN_ID, "target_parent_id": "home_desk"}],
            })
        self.assertEqual(ctx.exception.reason_code, "OBJECT_NOT_AT_EXPECTED_SPOT")

        collected = self.collect()
        refs = self.look_refs(collected)
        self.assertTrue(refs, self.matter_refs(collected))
        event = self.event(collected, refs[0], decision_id="find-open-1")
        self.assertEqual(event["open_act_payload"]["steps"][0]["op"], "OBSERVE_OBJECT")

        settled = self.settle(event)
        self.assertEqual(settled["status"], "APPLIED", settled)
        pen = self.row(PEN_ID)
        self.assertEqual(pen["subject_last_seen_parent"], "home_staging_corner")
        self.assertFalse(pen["not_at_believed_spot"])

        # And she can really pick it up where she now sees it.
        taken = self.act({
            "intent_cn": "把铅笔拿起来",
            "steps": [{"op": "TAKE_OBJECT", "object_id": PEN_ID}],
        })
        self.assertEqual(taken["status"], "applied", taken)
        self.assertEqual(self.row(PEN_ID)["held_by"], "subject")

    def test_02_thing_shut_in_a_public_box_is_only_found_after_she_opens_it(self) -> None:
        self.introduce(BOX_ID, BOX_LABEL, "vessel", "home_staging_corner", capacity_slots=4)
        self.introduce(TIE_ID, TIE_LABEL, "everyday", "home_staging_corner")
        self.partner_move(TIE_ID, BOX_ID)
        self.shut_lid(BOX_ID)

        # 1. The backend knows the tie is in the box.  She does not, and no
        #    candidate may say so before her own hand or eye really failed.
        before = self.collect()
        self.assertEqual(self.look_refs(before), [])
        for desc in self.descriptors(before):
            if desc.get("source_ref") == "v08_freeform:open_act":
                # Free-form inventory lists visible room objects (the box itself), never the obscured tie inside it.
                self.assertNotIn(TIE_ID, json.dumps(desc, ensure_ascii=False, default=str))
                self.assertNotIn(TIE_LABEL, json.dumps(desc, ensure_ascii=False, default=str))
                continue
            self.assert_no_hint(desc)

        # 2. A real reach at the remembered spot comes up empty -- that miss is
        #    the only reason a search cue may exist at all.
        with self.assertRaises(engine.V08MatterError) as ctx:
            self.act({
                "intent_cn": "顺手拿暂放角上的发圈",
                "steps": [{"op": "PLACE_OR_MOVE", "object_id": TIE_ID,
                           "target_parent_id": "home_staging_corner"}],
            })
        self.assertEqual(ctx.exception.reason_code, "OBJECT_NOT_AT_EXPECTED_SPOT")
        self.assert_no_hint(ctx.exception.message, TIE_ID)

        # 3. Scanning for the cue is zero-write and still names no place.
        snap_before = _snapshot(self.root)
        collected = self.collect()
        self.assertEqual(_snapshot(self.root), snap_before, "a scan must never write")
        refs = self.look_refs(collected)
        self.assertTrue(refs, self.matter_refs(collected))
        for desc in self.descriptors(collected):
            if desc.get("source_ref") == "v08_freeform:open_act":
                self.assertNotIn(TIE_ID, json.dumps(desc, ensure_ascii=False, default=str))
                self.assertNotIn(TIE_LABEL, json.dumps(desc, ensure_ascii=False, default=str))
                continue
            self.assert_no_hint(desc)

        # 4. She really looks -- and the shut lid is a physical stop, not a
        #    lookup.  The refusal names neither the box nor the place, and
        #    nothing of her belief is refreshed into knowledge she has not got.
        settled = self.settle(
            self.event(collected, refs[0], decision_id="find-shut-1")
        )
        self.assertEqual(settled["status"], "REFUSED", settled)
        self.assertEqual(settled["reason_code"], "OBJECT_NOT_AT_EXPECTED_SPOT", settled)
        self.assertEqual(settled["optimistic_writes"], 0)
        self.assert_no_hint(settled, TIE_ID)
        tie = self.row(TIE_ID)
        self.assertEqual(tie["subject_last_seen_parent"], "")
        self.assertTrue(tie["not_at_believed_spot"])
        self.assertEqual(tie["parent_id"], BOX_ID, "a failed look may not move the real thing")
        self.assertFalse(tie.get("discarded") or tie.get("consumed"))
        self.assertEqual(self.row(BOX_ID)["open_state"], "closed")
        self.assertIn(TIE_ID, self.state()["matter_objects"], "the same object, still here")
        self.assertIsNone(tie.get("subject_peer_moved_note"))

        # 5. Not finding it is an allowed ending: the cue rests instead of
        #    nagging her every round.
        self.assertEqual(self.look_refs(self.collect(now=T_PLUS_5M)), [])

        # 6. She lifts the lid herself, for real, at the very place it is.
        self.act({
            "intent_cn": "把笔盒打开",
            "steps": [{"op": "PLACE_OR_MOVE", "object_id": BOX_ID,
                       "target_parent_id": "home_staging_corner", "open_state": "open"}],
        }, now=T_PLUS_10M)
        self.assertEqual(self.row(BOX_ID)["open_state"], "open")
        self.assertEqual(self.row(TIE_ID)["subject_last_seen_parent"], "",
                         "opening the box is not the same as seeing what is inside")

        # 7. Only now does looking work, and what she sees replaces what she
        #    believed -- read back fresh from disk, as a later process would.
        collected = self.collect(now=T_AFTER_REST)
        refs = self.look_refs(collected)
        self.assertTrue(refs, self.matter_refs(collected))
        settled = self.settle(
            self.event(collected, refs[0], decision_id="find-shut-2"), now=T_AFTER_REST
        )
        self.assertEqual(settled["status"], "APPLIED", settled)
        tie = self.row(TIE_ID)
        self.assertEqual(tie["subject_last_seen_parent"], BOX_ID)
        self.assertFalse(tie["not_at_believed_spot"])
        self.assertNotIn("subject_search_miss_at", tie)

        # 8. And the same single object really comes into her hand.
        taken = self.act({
            "intent_cn": "伸手把发圈拿出来",
            "steps": [{"op": "TAKE_OBJECT", "object_id": TIE_ID}],
        }, now=T_AFTER_REST)
        self.assertEqual(taken["status"], "applied", taken)
        self.assertEqual(self.row(TIE_ID)["held_by"], "subject")
        self.assertIn(TIE_ID, self.state()["matter_objects"])

    def test_03_a_thing_at_home_is_not_seen_from_the_bookshop(self) -> None:
        self.partner_move(PEN_ID, "home_staging_corner")

        with self.assertRaises(engine.V08MatterError):
            self.act({
                "intent_cn": "顺手拿桌上的铅笔",
                "steps": [{"op": "PLACE_OR_MOVE", "object_id": PEN_ID, "target_parent_id": "home_desk"}],
            })

        # She is out at the bookshop; home is not in front of her any more.
        self.set_journey(state="arrived", place="bookstore")
        collected = self.collect(now=T_PLUS_5M)
        refs = self.look_refs(collected)
        self.assertTrue(refs, self.matter_refs(collected))
        for desc in self.descriptors(collected):
            self.assert_no_hint(desc, "home_staging_corner", "顺手暂放角")

        settled = self.settle(
            self.event(collected, refs[0], decision_id="find-away-1"), now=T_PLUS_5M
        )
        self.assertEqual(settled["status"], "REFUSED", settled)
        self.assertEqual(settled["reason_code"], "OBJECT_NOT_AT_EXPECTED_SPOT", settled)
        self.assertEqual(settled["optimistic_writes"], 0)
        self.assert_no_hint(settled, "home_staging_corner", "顺手暂放角", PEN_ID)
        pen = self.row(PEN_ID)
        self.assertEqual(pen["subject_last_seen_parent"], "")
        self.assertEqual(pen["parent_id"], "home_staging_corner")

        # Back home, a later real look lands where she can really see it.
        self.set_journey(state="arrived", place="home")
        collected = self.collect(now=T_AFTER_REST)
        refs = self.look_refs(collected)
        self.assertTrue(refs, self.matter_refs(collected))
        settled = self.settle(
            self.event(collected, refs[0], decision_id="find-away-2"), now=T_AFTER_REST
        )
        self.assertEqual(settled["status"], "APPLIED", settled)
        self.assertEqual(self.row(PEN_ID)["subject_last_seen_parent"], "home_staging_corner")


if __name__ == "__main__":
    unittest.main()
