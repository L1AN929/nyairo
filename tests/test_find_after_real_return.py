#!/usr/bin/env python3
"""One continuous day: she remembers it at A, really walks to the bookshop,
the partner moves it to B while she is out, and only a real return + a real
look at home gets the same thing back.

Unlike ``test_daily_find_moved_object.test_03`` this does **not** write the
journey landing point by hand.  Every leg is the product's own travel path
(``start_journey`` / ``advance_or_turnback_journey`` through the phone entry),
and every reach/look is an ordinary open act.  What is asserted:

* a real look at home fixes A as her last genuine sighting;
* mid-walk and at the bookshop the same object is out of reach for TAKE and
  USE, and looking is refused with *no* search-miss recorded -- she was never
  at A, so she cannot claim "I looked there";
* while she is away the find cue stays silent and neither B's id nor B's name
  reaches a candidate, a receipt or her belief;
* back home, a real reach at A comes up empty: it clears the believed spot but
  keeps her frozen memory of the thing itself;
* only after she is really home does a real look update her to B, and only then
  does the same single object come into her hand again;
* a thing she genuinely carried out still works away from home (no regression
  on held inventory).

Run (WSL): ``python -B -m unittest tests.test_find_after_real_return -v``.
"""

from __future__ import annotations

import json
import os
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
    str(ROOT / "components" / "phone"),
    str(ROOT / "tests"),
):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

import v02_v03_daily_loop_bridge as bridge  # noqa: E402
from components.phone.v04_neighborhood_view import mutate_v04_neighborhood_view  # noqa: E402
from components.world.scripts import v08_universal_matter as engine  # noqa: E402

# v0.4 travel takes a real POSIX file lock; native Windows degrades to a shim.
_POSIX_ONLY = unittest.skipIf(
    os.name == "nt", "real v0.4 travel needs POSIX file locks (run under WSL)"
)

T0 = "2026-11-20T09:00:00+08:00"
T_MID_WALK = "2026-11-20T09:07:00+08:00"
T_ARRIVE_STORE = "2026-11-20T09:14:00+08:00"
T_AT_STORE = "2026-11-20T09:20:00+08:00"
T_DEPART_HOME = "2026-11-20T09:30:00+08:00"
T_ARRIVE_HOME = "2026-11-20T09:50:00+08:00"
T_REACH_A = "2026-11-20T09:55:00+08:00"
T_LOOK = "2026-11-20T10:00:00+08:00"
T_TAKE = "2026-11-20T10:01:00+08:00"

#: The spot she really looked at before leaving.
A = "home_desk"
#: Where the partner puts it while she is out; she never watched this happen.
B = "home_staging_corner"

PEN_ID = "pen_01"
PEN_LABEL = "常用勾线笔"

#: A second, genuinely usable thing that stays at home: remote USE must stop.
BOOK_ID = "travel_reader_01"
BOOK_LABEL = "随身小册"
BOOK_PAGES = ["小册第一页：海边的路线", "小册第二页：回程的石阶"]


class _RealReturnBase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="v08-find-return-")
        self.root = Path(self._tmp.name)
        (self.root / "phone").mkdir()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    # -- ordinary matter acts --------------------------------------------
    def act(self, payload: dict, *, now: str = T0) -> dict:
        return engine.compose_open_act(self.root, payload, now_iso=now)

    def refuse(self, payload: dict, *, now: str) -> engine.V08MatterError:
        with self.assertRaises(engine.V08MatterError) as ctx:
            self.act(payload, now=now)
        return ctx.exception

    def observe(self, object_id: str, *, now: str = T0) -> dict:
        return self.act(
            {"intent_cn": "看看它在哪里", "steps": [{"op": "OBSERVE_OBJECT", "object_id": object_id}]},
            now=now,
        )

    def take(self, object_id: str, *, now: str = T0) -> dict:
        return self.act(
            {"intent_cn": "伸手把它拿起来", "steps": [{"op": "TAKE_OBJECT", "object_id": object_id}]},
            now=now,
        )

    def use(self, object_id: str, *, now: str = T0) -> dict:
        return self.act(
            {"intent_cn": "用它一下", "steps": [{"op": "USE_OBJECT", "object_id": object_id}]},
            now=now,
        )

    def introduce_reader(self) -> None:
        out = self.act({
            "intent_cn": "把随身小册放在餐桌",
            "steps": [{
                "op": "INTRODUCE_ITEM",
                "object_id": BOOK_ID,
                "label_cn": BOOK_LABEL,
                "item_kind": "everyday",
                "target_parent_id": "dining_table",
                "use_profile": {
                    "capabilities": [{
                        "capability_id": "book_pages",
                        "kind": "readable",
                        "allowed_actors": ["subject"],
                        "pages": list(BOOK_PAGES),
                    }]
                },
            }],
        })
        self.assertEqual(out["status"], "applied", out)

    # -- the real partner side -------------------------------------------
    def partner_move(self, object_id: str, target: str, *, now: str) -> dict:
        out = engine.partner_move_shared_object(
            self.root, {"object_id": object_id, "target_parent_id": target}, now_iso=now
        )
        self.assertEqual(out["status"], "applied", out)
        return out

    # -- the real travel path (product commands, not a hand-written journey) --
    def travel(self, target: str, *, now: str, carry: list[str] | None = None) -> dict:
        payload: dict[str, Any] = {"action": "start_journey", "target_place": target}
        if carry is not None:
            payload["carry_item_ids"] = list(carry)
        code, body = mutate_v04_neighborhood_view(
            self.root, payload, actor_side="subject", now_iso=now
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

    def presence(self) -> dict:
        return engine._subject_presence_zero_write(self.root)

    # -- daily find cue ---------------------------------------------------
    def collect(self, *, now: str) -> dict:
        return bridge.collect_v02_v03_loop_candidates(self.root, now_iso=now)

    @staticmethod
    def descriptors(collected: dict) -> list[dict]:
        return [
            dict(desc)
            for desc in (collected.get("descriptors") or {}).values()
            if isinstance(desc, dict)
        ]

    def look_refs(self, collected: dict) -> list[str]:
        return [
            str(desc.get("source_ref") or "")
            for desc in self.descriptors(collected)
            if str(desc.get("source_ref") or "").startswith("v08_matter:observe:")
        ]

    def settle_look(self, collected: dict, *, decision_id: str, now: str) -> dict:
        refs = self.look_refs(collected)
        self.assertTrue(refs, self.descriptors(collected))
        event = bridge.v02_v03_round_event_for_selected_candidate(
            collected, refs[0], decision_id=decision_id
        )
        self.assertIsInstance(event, dict, refs[0])
        return bridge.settle_v02_v03_round_consequences(self.root, event, now_iso=now)

    # -- state reading ----------------------------------------------------
    def row(self, object_id: str) -> dict:
        return engine._read_state_zero_write(self.root)["matter_objects"][object_id]

    def assert_no_hint(self, blob: Any, *needles: str) -> None:
        text = blob if isinstance(blob, str) else json.dumps(blob, ensure_ascii=False, default=str)
        for needle in (B, "顺手暂放角", *needles):
            if not needle:
                continue
            self.assertNotIn(needle, text, f"leaked {needle!r} into: {text[:400]}")


class RealReturnFindTest(_RealReturnBase):
    @_POSIX_ONLY
    def test_01_real_outing_then_real_return_finds_the_same_thing_at_b(self) -> None:
        # 1. A real look at home is her genuine memory of A.
        self.introduce_reader()
        seen = self.observe(PEN_ID)
        self.assertEqual(seen["steps_applied"], 1, seen)
        pen = self.row(PEN_ID)
        self.assertEqual(pen["parent_id"], A)
        self.assertEqual(pen["subject_last_seen_parent"], A)
        snapshot_at_a = pen.get("subject_last_seen_snapshot")
        self.assertIsInstance(snapshot_at_a, dict, "her real sighting is frozen")
        self.assertTrue(snapshot_at_a)

        # The reader really works at home before she leaves.
        read = self.use(BOOK_ID)
        self.assertEqual(read["steps_applied"], 1, read)
        self.assertEqual(
            self.row(BOOK_ID)["use_state"]["by_capability"]["book_pages"]["current_page"], 1
        )

        # 2. She really leaves for the bookshop through the product's travel path.
        started = self.travel("bookstore", now=T0)
        self.assertEqual(started["journey"]["state"], "in_transit", started)
        self.assertIsNone(started["journey"]["current_place_id"])
        mid = self.presence()
        self.assertTrue(mid["known"] and mid["in_transit"], mid)

        # 3. While she is on the road the partner moves it to B.  She did not see it.
        self.partner_move(PEN_ID, B, now=T_MID_WALK)
        pen = self.row(PEN_ID)
        self.assertEqual(pen["parent_id"], B)
        self.assertEqual(pen["subject_last_seen_parent"], A, "her belief is unchanged")
        self.assertTrue(pen["impression_stale"])
        self.assertFalse(pen["not_at_believed_spot"])
        self.assertIsNone(pen.get("subject_search_miss_at"))

        # 4. Mid-walk she cannot reach or use home things, and she has not
        #    searched A.  Refusals change no knowledge at all.
        err = self.refuse(
            {"intent_cn": "拿桌上的笔", "steps": [{"op": "TAKE_OBJECT", "object_id": PEN_ID}]},
            now=T_MID_WALK,
        )
        self.assertEqual(err.reason_code, "OBJECT_NOT_AT_EXPECTED_SPOT")
        self.assert_no_hint(err.message)
        err = self.refuse(
            {"intent_cn": "翻一页小册", "steps": [{"op": "USE_OBJECT", "object_id": BOOK_ID}]},
            now=T_MID_WALK,
        )
        self.assertEqual(err.reason_code, "OBJECT_NOT_AT_EXPECTED_SPOT")
        self.assert_no_hint(err.message)

        # 5. She arrives for real; the store is a real place, not a hidden home.
        arrived = self.arrive(now=T_ARRIVE_STORE)
        self.assertEqual(arrived["journey"]["state"], "arrived", arrived)
        self.assertEqual(arrived["journey"]["current_place_id"], "bookstore", arrived)
        here = self.presence()
        self.assertEqual(here["place_id"], "bookstore", here)

        # 6. At the store: TAKE / USE / OBSERVE are all refused, and none of
        #    them records "I searched A".  The reader's page does not advance.
        err = self.refuse(
            {"intent_cn": "拿桌上的笔", "steps": [{"op": "TAKE_OBJECT", "object_id": PEN_ID}]},
            now=T_AT_STORE,
        )
        self.assertEqual(err.reason_code, "OBJECT_NOT_AT_EXPECTED_SPOT")
        self.assert_no_hint(err.message)
        err = self.refuse(
            {"intent_cn": "翻一页小册", "steps": [{"op": "USE_OBJECT", "object_id": BOOK_ID}]},
            now=T_AT_STORE,
        )
        self.assertEqual(err.reason_code, "OBJECT_NOT_AT_EXPECTED_SPOT")
        err = self.refuse(
            {"intent_cn": "四下看看笔在哪",
             "steps": [{"op": "OBSERVE_OBJECT", "object_id": PEN_ID}]},
            now=T_AT_STORE,
        )
        self.assertEqual(err.reason_code, "OBJECT_NOT_AT_EXPECTED_SPOT")
        self.assert_no_hint(err.message)

        pen = self.row(PEN_ID)
        self.assertEqual(pen["parent_id"], B, "a failed remote look moves nothing")
        self.assertEqual(pen["subject_last_seen_parent"], A, "A remains her last real sighting")
        self.assertFalse(pen["not_at_believed_spot"])
        self.assertIsNone(pen.get("subject_search_miss_at"), "she did not search A from afar")
        self.assertIsNone(pen.get("last_miss_parent"))
        self.assertTrue(pen.get("subject_last_seen_snapshot"))
        self.assertEqual(
            self.row(BOOK_ID)["use_state"]["by_capability"]["book_pages"]["current_page"], 1,
            "remote use never advances a page",
        )

        # 7. No find cue and no hint of B while she is still out.
        away = self.collect(now=T_AT_STORE)
        self.assertEqual(self.look_refs(away), [], "no search cue before a real home miss")
        for desc in self.descriptors(away):
            self.assert_no_hint(desc)

        # 8. She really walks home.
        self.travel("home", now=T_DEPART_HOME)
        home = self.arrive(now=T_ARRIVE_HOME)
        self.assertEqual(home["journey"]["state"], "arrived", home)
        self.assertEqual(home["journey"]["current_place_id"], "home", home)

        # 9. At home she really reaches for A and comes up empty.  Only now does
        #    she stop asserting A -- her frozen memory of the thing stays.
        err = self.refuse(
            {"intent_cn": "拿桌上的笔", "steps": [{"op": "TAKE_OBJECT", "object_id": PEN_ID}]},
            now=T_REACH_A,
        )
        self.assertEqual(err.reason_code, "OBJECT_NOT_AT_EXPECTED_SPOT")
        self.assert_no_hint(err.message)
        pen = self.row(PEN_ID)
        self.assertEqual(pen["parent_id"], B)
        self.assertTrue(pen["not_at_believed_spot"])
        self.assertEqual(pen["last_miss_parent"], A)
        self.assertEqual(pen["subject_last_seen_parent"], "", "A is no longer asserted")
        kept = pen.get("subject_last_seen_snapshot")
        self.assertIsInstance(kept, dict, "her past impression is kept, not erased")
        self.assertEqual(kept.get("parent_id"), A, "the impression is still the one from A")

        # 10. Only now may the find cue exist, and it still names no place.
        home_collected = self.collect(now=T_REACH_A)
        self.assertTrue(self.look_refs(home_collected), self.descriptors(home_collected))
        for desc in self.descriptors(home_collected):
            if desc.get("source_ref") == "v08_freeform:open_act":
                # Generic room inventory lists visible areas (like home_staging_corner), never the missing pen itself.
                self.assertNotIn(PEN_ID, json.dumps(desc, ensure_ascii=False, default=str))
                self.assertNotIn(PEN_LABEL, json.dumps(desc, ensure_ascii=False, default=str))
                continue
            self.assert_no_hint(desc)

        # 11. She really looks while home: now B is observed and belief updates.
        settled = self.settle_look(home_collected, decision_id="real-return-1", now=T_LOOK)
        self.assertEqual(settled["status"], "APPLIED", settled)
        pen = self.row(PEN_ID)
        self.assertEqual(pen["subject_last_seen_parent"], B)
        self.assertFalse(pen["not_at_believed_spot"])
        self.assertIsNone(pen.get("subject_search_miss_at"))
        self.assertEqual(pen["parent_id"], B)

        # 12. And the same single object really comes into her hand.
        taken = self.take(PEN_ID, now=T_TAKE)
        self.assertEqual(taken["status"], "applied", taken)
        pen = self.row(PEN_ID)
        self.assertEqual(pen["held_by"], "subject")
        self.assertIn(PEN_ID, engine._read_state_zero_write(self.root)["matter_objects"])
        self.assertEqual(
            sum(1 for oid in engine._read_state_zero_write(self.root)["matter_objects"] if oid == PEN_ID),
            1,
        )

        # 13. The reader she left at home works again once she is really home.
        read_home = self.use(BOOK_ID, now=T_TAKE)
        self.assertEqual(read_home["steps_applied"], 1, read_home)
        self.assertEqual(
            self.row(BOOK_ID)["use_state"]["by_capability"]["book_pages"]["current_page"], 2
        )

    @_POSIX_ONLY
    def test_02_a_thing_she_really_carried_still_works_away_from_home(self) -> None:
        self.introduce_reader()
        self.assertEqual(self.take(BOOK_ID, now=T0)["status"], "applied")

        self.travel("bookstore", now=T0, carry=[BOOK_ID])
        self.arrive(now=T_ARRIVE_STORE)
        self.assertEqual(self.presence()["place_id"], "bookstore")

        # In her hand / packed on the journey, so it is reachable anywhere.
        out = self.use(BOOK_ID, now=T_AT_STORE)
        self.assertEqual(out["steps_applied"], 1, out)
        self.assertEqual(
            self.row(BOOK_ID)["use_state"]["by_capability"]["book_pages"]["current_page"], 1
        )

        # The thing left at home is still honestly out of reach.
        err = self.refuse(
            {"intent_cn": "拿桌上的笔", "steps": [{"op": "TAKE_OBJECT", "object_id": PEN_ID}]},
            now=T_AT_STORE,
        )
        self.assertEqual(err.reason_code, "OBJECT_NOT_AT_EXPECTED_SPOT")


if __name__ == "__main__":
    unittest.main()
