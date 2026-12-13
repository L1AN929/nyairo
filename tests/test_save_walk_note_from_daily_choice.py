#!/usr/bin/env python3
"""An ordinary daily choice keeps this trip's own booklet sentence on the route (0.2 / Ch.27).

The route owner already refuses a note unless she is standing at the stop this journey
really reached, and the place-booklet adapter already reuses a firsthand entry read-only.
What was missing was an ordinary daily option at that stop.  This test proves the wire-up
through the real collectors and the formal round-event settlement -- never by calling the
domain write function directly:

* while she is at a reached stop of the current journey, and *this trip's* booklet has her
  own text, one ordinary option names the route and the action only (no private words);
* collecting is a pure read, and no option appears without a same-trip firsthand entry;
* choosing it saves the note through the owner: ``kind == "text"``, source
  ``place_booklet``, the current ``journey_seq`` / stop index, the then-arrival time;
* an entry from an earlier day is not carried into this trip; a cached option built while
  the entry existed is refused at settlement with zero writes;
* after a re-walk, the previous trip's entry is not reused; a new same-trip entry leaves a
  second note and the first is untouched;
* the private text never reaches the candidate, the event, the settlement details or the
  partner projection, and saving does not duplicate the route's stage / turn-back option.

Run:  /root/nya-venv/bin/python -B -m unittest tests.test_save_walk_note_from_daily_choice -v
"""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for _entry in (
    str(ROOT),
    str(ROOT / "components"),
    str(ROOT / "components" / "life" / "scripts"),
    str(ROOT / "components" / "world" / "scripts"),
    str(ROOT / "components" / "world" / "service"),
    str(ROOT / "components" / "world" / "service" / "bridge"),
    str(ROOT / "components" / "phone"),
    str(ROOT / "components" / "native" / "integration"),
    str(ROOT / "tests"),
):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

import v02_v03_daily_loop_bridge as bridge  # noqa: E402
from components.phone import outing_places_view as outing_view  # noqa: E402
from components.world.scripts import v04_neighborhood_living as v04  # noqa: E402
from tests.test_follow_saved_walk_in_stages import (  # noqa: E402
    ROUTE_STOPS,
    T0,
    _SavedWalkBase,
    _snapshot_tree,
)

T1 = "2026-11-15T09:15:00+08:00"
T2 = "2026-11-15T09:30:00+08:00"
T3 = "2026-11-15T09:45:00+08:00"
T_DAY2 = "2026-11-16T09:00:00+08:00"
T_DAY2_LATER = "2026-11-16T09:10:00+08:00"
T_BEFORE = "2026-11-14T08:00:00+08:00"

BOOKLET_TEXT = "窗边的木桌有点旧，午后光落在桌角，安静得能听见笔尖。"
BOOKLET_TEXT_DAY2 = "又坐回窗边，今天桌上多了一小瓶野花，风一吹就轻轻碰到杯沿。"
OLD_TRIP_TEXT = "上一次来的时候记下的安静，不该被这一趟借用。"


class _DailyNoteBase(_SavedWalkBase):
    def walk_to(self, route_id: str, source_ref: str, decision_id: str, now_iso: str) -> dict:
        event = self.event_for(
            self.collect(now_iso=now_iso), source_ref, decision_id=decision_id
        )
        result = self.settle(event, now_iso=now_iso)
        self.assertEqual(result["status"], "APPLIED", result)
        return result

    def seed_booklet(self, impression: str, recorded_at: str) -> None:
        state = v04.default_state()
        state["places"]["street_corner"]["knowledge_status"] = "visited"
        state["public_life"]["place_booklet"]["entries"]["street_corner"] = {
            "place_id": "street_corner",
            "place_name": state["places"]["street_corner"]["name"],
            "quietness_band": "quiet",
            "impression": impression,
            "next_step_hint": None,
            "recorded_at": recorded_at,
        }
        v04.save_state_atomic(self.root, state)

    def note_ref(self, route_id: str, journey_seq: int = 0, stop_index: int = 0) -> str:
        return f"route:{route_id}:observation:{journey_seq}:{stop_index}"

    def observations(self, route_id: str) -> list[dict]:
        return list(self.route_state(route_id).get("observations") or [])

    def routes_block(self, *, subject_view: bool) -> dict:
        state, reason = outing_view.read_routes_market_state(self.root)
        self.assertIsNone(reason)
        places = outing_view.classify_world_places([
            {"place_id": place_id, "name": f"地点{index}", "kind": "shop"}
            for index, place_id in enumerate(ROUTE_STOPS)
        ])
        return outing_view.routes_market_block(
            state=state,
            state_reason=None,
            world_places=places,
            world_available=True,
            world_reason=None,
            album_readability={},
            wallet={
                "wallet_status": "unavailable",
                "reason_code": outing_view.GENESIS_NOT_INITIALIZED,
            },
            local_date="2026-11-15",
            subject_view=subject_view,
        )


class KeepThisTripsSentenceTest(_DailyNoteBase):
    def test_01_ordinary_choice_saves_this_trips_booklet_text_at_the_reached_stop(self) -> None:
        route = self.save_route()
        route_id = route["route_id"]
        self.walk_to(route_id, f"route:{route_id}", "walk-1", T0)

        # Without a firsthand entry from this trip there is simply no option.
        collected = self.collect(now_iso=T1)
        refs = {str(desc.get("source_ref") or "") for desc in collected["descriptors"].values()}
        self.assertNotIn(self.note_ref(route_id), refs)

        self.seed_booklet(BOOKLET_TEXT, T1)

        # Collecting is still a pure read even when the option exists.
        before = _snapshot_tree(self.root)
        collected = self.collect(now_iso=T1)
        after = _snapshot_tree(self.root)
        self.assertEqual(before, after)

        desc = self.descriptors_by_ref(collected)[self.note_ref(route_id)]
        self.assertEqual(desc["action_family"], "keep_walk_note")
        self.assertEqual(desc["saved_walk_route_id"], route_id)
        self.assertEqual(desc["journey_seq"], 0)
        self.assertEqual(desc["stop_index"], 0)
        self.assertEqual(desc["place_id"], ROUTE_STOPS[0])
        # The option names the action, never her private sentence.
        self.assertNotIn(BOOKLET_TEXT, json.dumps(desc, ensure_ascii=False))
        self.assertNotIn(
            BOOKLET_TEXT, json.dumps(collected["descriptors"], ensure_ascii=False)
        )

        event = self.event_for(collected, self.note_ref(route_id), decision_id="note-1")
        self.assertEqual(event["action_kind"], "KEEP_WALK_NOTE")
        self.assertEqual(event["route_id"], route_id)
        self.assertEqual(event["journey_seq"], 0)
        self.assertEqual(event["stop_index"], 0)
        self.assertEqual(event["place_id"], ROUTE_STOPS[0])
        self.assertNotIn(BOOKLET_TEXT, json.dumps(event, ensure_ascii=False))

        result = self.settle(event, now_iso=T1)
        self.assertEqual(result["status"], "APPLIED", result)
        self.assertIn("outing_routes_market", result["slices_updated"])
        saved = result["details"]["walk_observation"]
        self.assertEqual(saved["source"], "place_booklet")
        self.assertEqual(saved["kind"], "text")
        self.assertEqual((saved["journey_seq"], saved["stop_index"]), (0, 0))
        self.assertNotIn(BOOKLET_TEXT, json.dumps(result, ensure_ascii=False))

        notes = self.observations(route_id)
        self.assertEqual(len(notes), 1)
        self.assertEqual(notes[0]["text"], BOOKLET_TEXT)
        self.assertEqual(notes[0]["kind"], "text")
        self.assertEqual(notes[0]["source"], "place_booklet")
        self.assertEqual(notes[0]["reached_at"], self.route_state(route_id)["walk_state"]["last_reached_at"])
        self.assertEqual(notes[0]["recorded_at"], T1)
        self.assertNotIn("weather", notes[0])

        # The private text is visible to her own projection only.
        subject = self.routes_block(subject_view=True)["routes"][0]
        self.assertEqual(subject["observations"][0]["text"], BOOKLET_TEXT)
        partner = self.routes_block(subject_view=False)
        self.assertNotIn("observations", partner["routes"][0])
        self.assertNotIn(BOOKLET_TEXT, json.dumps(partner, ensure_ascii=False))

        # The normal next-stage option is still offered exactly once, and the note option
        # is gone (one note per trip+stop).
        later = self.descriptors_by_ref(self.collect(now_iso=T2))
        self.assertNotIn(self.note_ref(route_id), later)
        self.assertIn(f"route:{route_id}:stage:1", later)
        self.assertIn(f"route:{route_id}:turn_back", later)
        self.assertEqual(sum(1 for ref in later if ref == f"route:{route_id}:stage:1"), 1)

        # Replaying the same Decision is a ledger hit, not a second note.
        replay = self.settle(event, now_iso=T2)
        self.assertTrue(replay.get("already_applied"), replay)
        self.assertEqual(len(self.observations(route_id)), 1)


class NoSameTripEntryTest(_DailyNoteBase):
    def test_02_an_earlier_entry_is_not_reused_and_a_stale_option_writes_nothing(self) -> None:
        route = self.save_route()
        route_id = route["route_id"]
        self.walk_to(route_id, f"route:{route_id}", "walk-1", T0)

        # Build a real option while this trip's entry exists, then let that entry become
        # an earlier day's entry before the choice settles (a cached/stale option).
        self.seed_booklet(OLD_TRIP_TEXT, T1)
        collected = self.collect(now_iso=T1)
        event = self.event_for(collected, self.note_ref(route_id), decision_id="stale-note")

        self.seed_booklet(OLD_TRIP_TEXT, T_BEFORE)
        no_option = self.descriptors_by_ref(self.collect(now_iso=T1))
        self.assertNotIn(self.note_ref(route_id), no_option)

        refused = self.settle(event, now_iso=T1)
        self.assertEqual(refused["status"], "REFUSED", refused)
        self.assertEqual(refused["reason_code"], "WALK_OBSERVATION_TEXT_REQUIRED")
        self.assertEqual(refused["optimistic_writes"], 0)
        self.assertEqual(self.observations(route_id), [])

    def test_03_no_option_before_she_actually_arrives(self) -> None:
        route = self.save_route()
        route_id = route["route_id"]
        # A booklet entry exists, but she has not set out on this journey yet.
        self.seed_booklet(BOOKLET_TEXT, T1)
        descs = self.descriptors_by_ref(self.collect(now_iso=T1))
        self.assertNotIn(self.note_ref(route_id), descs)
        self.assertIn(f"route:{route_id}", descs)
        self.assertEqual(self.observations(route_id), [])


class RewalkDoesNotReuseYesterdayTest(_DailyNoteBase):
    def test_04_a_rewalk_needs_its_own_same_trip_entry(self) -> None:
        route = self.save_route()
        route_id = route["route_id"]

        # First trip: keep the first trip's sentence at the first stop.
        self.walk_to(route_id, f"route:{route_id}", "d1-first", T0)
        self.seed_booklet(BOOKLET_TEXT, T1)
        self.settle(
            self.event_for(
                self.collect(now_iso=T1), self.note_ref(route_id), decision_id="d1-note"
            ),
            now_iso=T1,
        )
        # Walk the remaining stops so the trip is finished and re-walkable.
        self.walk_to(route_id, f"route:{route_id}:stage:1", "d1-stage-1", T1)
        self.walk_to(route_id, f"route:{route_id}:stage:2", "d1-stage-2", T2)
        self.assertEqual(self.route_state(route_id)["walk_state"]["status"], "completed")
        self.assertEqual(len(self.observations(route_id)), 1)

        # Explicit re-walk on the next day starts journey 1 at the same first stop.
        self.walk_to(route_id, f"route:{route_id}:rewalk", "d2-rewalk", T_DAY2)
        walk = self.route_state(route_id)["walk_state"]
        self.assertEqual(walk["journey_seq"], 1)
        self.assertEqual(walk["status"], outing_view.WALK_STAGE_AT_STOP)

        # Yesterday's entry is before this journey's start, so it offers no option.
        descs = self.descriptors_by_ref(self.collect(now_iso=T_DAY2))
        self.assertNotIn(self.note_ref(route_id, 1, 0), descs)

        # A new firsthand entry recorded during this trip does offer its own option.
        self.seed_booklet(BOOKLET_TEXT_DAY2, T_DAY2_LATER)
        collected = self.collect(now_iso=T_DAY2_LATER)
        desc = self.descriptors_by_ref(collected)[self.note_ref(route_id, 1, 0)]
        self.assertEqual(desc["journey_seq"], 1)
        self.assertEqual(desc["stop_index"], 0)
        event = self.event_for(
            collected, self.note_ref(route_id, 1, 0), decision_id="d2-note"
        )
        result = self.settle(event, now_iso=T_DAY2_LATER)
        self.assertEqual(result["status"], "APPLIED", result)

        notes = self.observations(route_id)
        self.assertEqual([row["text"] for row in notes], [BOOKLET_TEXT, BOOKLET_TEXT_DAY2])
        self.assertEqual([row["journey_seq"] for row in notes], [0, 1])
        self.assertEqual([row["stop_index"] for row in notes], [0, 0])
        self.assertEqual(notes[0]["text"], BOOKLET_TEXT)  # first trip untouched
        self.assertEqual(
            [row["journey_seq"] for row in self.routes_block(subject_view=True)["routes"][0]["observations"]],
            [0, 1],
        )
        self.assertNotIn(
            BOOKLET_TEXT_DAY2,
            json.dumps(self.routes_block(subject_view=False), ensure_ascii=False),
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
