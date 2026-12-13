#!/usr/bin/env python3
"""Walking the same saved route again on a later day (0.2 / Ch.39).

The staged walk stops at ``completed`` (walked to the end) or ``ended`` (turned back
at a stop).  That is a finished *trip*, not a dead route: the saved route is still hers,
and on another day she may explicitly choose to walk it again.

What this proves, against the real owners:

* after a finished/turned-back trip the route still offers an ordinary option, but only
  a read-only "re-walk from the first stop" one -- collecting it writes nothing and a
  clock rollover never sends her out;
* selecting that option starts a *new* journey on the same ``route_id`` (no copy, no
  edit), walks only the first stop through the town's own movement authority, and keeps
  the previous trip's real outcome archived as its own fact;
* the previous trip's unwalked stops are still not visited, and the new trip's later
  stops wait for her per-stop choice exactly like a first walk;
* replaying the old trip's Decision (or the same re-walk Decision) is a ledger hit and
  never opens a second trip; a cached "next stop" option from the previous trip carries
  an expired journey identity and cannot advance the new trip.

Run:  /root/nya-venv/bin/python -B -m unittest tests.test_rewalk_saved_route -v
"""

from __future__ import annotations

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

from components.phone import outing_places_view as outing_view  # noqa: E402
from tests.test_follow_saved_walk_in_stages import (  # noqa: E402
    ROUTE_STOPS,
    T0,
    _SavedWalkBase,
    _snapshot_tree,
)

#: The day after the first trip.  The route is only walked again when she selects the
#: re-walk option on this day; merely collecting on a new day does nothing.
T_DAY2 = "2026-11-16T09:00:00+08:00"


class _RewalkBase(_SavedWalkBase):
    def walk_whole_route(self, route_id: str, *, prefix: str = "d1") -> list[dict]:
        """Walk every stop on the first day; return the events that were settled."""

        events: list[dict] = []
        event = self.event_for(
            self.collect(), f"route:{route_id}", decision_id=f"{prefix}-first"
        )
        first = self.settle(event, now_iso=T0)
        self.assertEqual(first["status"], "APPLIED", first)
        events.append(event)
        for index in (1, 2):
            event = self.event_for(
                self.collect(),
                f"route:{route_id}:stage:{index}",
                decision_id=f"{prefix}-stage-{index}",
            )
            result = self.settle(event, now_iso=T0)
            self.assertEqual(result["status"], "APPLIED", result)
            events.append(event)
        return events

    def turn_back_at_first_stop(self, route_id: str) -> dict:
        first = self.event_for(
            self.collect(), f"route:{route_id}", decision_id="d1-first"
        )
        self.assertEqual(self.settle(first, now_iso=T0)["status"], "APPLIED")
        back = self.event_for(
            self.collect(), f"route:{route_id}:turn_back", decision_id="d1-back"
        )
        self.assertEqual(self.settle(back, now_iso=T0)["status"], "APPLIED")
        return back


class RewalkAfterCompletedTest(_RewalkBase):
    def test_01_completed_route_on_a_later_day_offers_only_explicit_rewalk(self) -> None:
        route = self.save_route()
        route_id = route["route_id"]
        self.walk_whole_route(route_id)

        finished = self.route_state(route_id)["walk_state"]
        self.assertEqual(finished["status"], "completed")
        self.assertEqual(finished["reached_place_ids"], ROUTE_STOPS)
        self.assertEqual([row["place_id"] for row in self.bench_visits()], ROUTE_STOPS)

        # Yesterday's trip is still the fact on disk; merely collecting on the next day
        # is a pure read that offers a re-walk and changes nothing.
        before = _snapshot_tree(self.root)
        collected = self.collect(now_iso=T_DAY2)
        after = _snapshot_tree(self.root)
        self.assertEqual(before, after)

        descs = self.descriptors_by_ref(collected)
        rewalk = descs[f"route:{route_id}:rewalk"]
        self.assertEqual(rewalk["action_family"], "strenuous_outing_walk")
        self.assertTrue(rewalk["strenuous_outing"])
        self.assertEqual(rewalk["saved_walk_route_id"], route_id)
        self.assertEqual(rewalk["stage_index"], 0)
        self.assertEqual(rewalk["stage_intent"], "rewalk")
        self.assertEqual(rewalk["place_id"], ROUTE_STOPS[0])
        self.assertEqual(rewalk["journey_seq"], 0)
        # The finished trip's own stage/turn-back options are not re-offered.
        for old in (
            f"route:{route_id}",
            f"route:{route_id}:stage:1",
            f"route:{route_id}:stage:2",
            f"route:{route_id}:turn_back",
        ):
            self.assertNotIn(old, descs)

        self.assertEqual(self.route_state(route_id)["walk_state"], finished)
        self.assertEqual([row["place_id"] for row in self.bench_visits()], ROUTE_STOPS)


class RewalkStartsNewJourneyTest(_RewalkBase):
    def test_02_explicit_rewalk_starts_at_first_stop_and_archives_last_trip(self) -> None:
        route = self.save_route()
        route_id = route["route_id"]
        self.walk_whole_route(route_id)
        old_trip = dict(self.route_state(route_id)["walk_state"])

        collected = self.collect(now_iso=T_DAY2)
        event = self.event_for(collected, f"route:{route_id}:rewalk", decision_id="d2-rewalk")
        self.assertEqual(event["stage_intent"], "rewalk")
        self.assertEqual(event["stage_index"], 0)
        self.assertEqual(event["journey_seq"], 0)

        result = self.settle(event, now_iso=T_DAY2)
        self.assertEqual(result["status"], "APPLIED", result)
        self.assertIn("outing_routes_market", result["slices_updated"])
        self.assertIn("outing_bench_bookstore", result["slices_updated"])
        self.assertIn("v05_living_town", result["slices_updated"])

        walk = result["details"]["strenuous_outing_walk"]
        self.assertTrue(walk["new_journey"])
        self.assertEqual(walk["stage_intent"], "rewalk")
        self.assertEqual(walk["stage_index"], 0)
        self.assertEqual(walk["reached_place_id"], ROUTE_STOPS[0])
        self.assertEqual(walk["remaining_stops"], 2)
        self.assertTrue(walk["can_continue"])
        self.assertEqual(len(walk["transitions"]), 1)
        self.assertEqual(walk["transitions"][0]["to_spot"], "bakery_corner")
        # The one leg starts from wherever she really is after yesterday's trip; it
        # never claims to pass through / arrive at the route's later stops.
        self.assertEqual(walk["previous_journey"]["status"], "completed")
        self.assertEqual(walk["previous_journey"]["reached_place_ids"], ROUTE_STOPS)

        state = self.route_state(route_id)["walk_state"]
        self.assertEqual(state["status"], "at_stop")
        self.assertEqual(state["reached_stop_index"], 0)
        self.assertEqual(state["reached_place_ids"], [ROUTE_STOPS[0]])
        self.assertEqual(state["journey_seq"], 1)
        # The finished trip stays a distinct fact, with its own timestamps.
        self.assertEqual(state["last_journey"]["status"], "completed")
        self.assertEqual(state["last_journey"]["reached_stop_index"], 2)
        self.assertEqual(state["last_journey"]["reached_place_ids"], ROUTE_STOPS)
        self.assertEqual(state["last_journey"]["started_at"], old_trip["started_at"])
        self.assertNotEqual(state["started_at"], old_trip["started_at"])

        # The same saved route was re-used, not copied and not edited.
        routes_state, reason = outing_view.read_routes_market_state(self.root)
        self.assertIsNone(reason)
        self.assertEqual([row["route_id"] for row in routes_state["routes"]], [route_id])
        self.assertEqual(routes_state["routes"][0]["place_ids"], ROUTE_STOPS)

        # Only the first stop of the new trip was added to the visit log.
        self.assertEqual(
            [row["place_id"] for row in self.bench_visits()],
            ROUTE_STOPS + [ROUTE_STOPS[0]],
        )

        # Per-stop choice resumes on the new trip's identity, not the old one.
        descs = self.descriptors_by_ref(self.collect(now_iso=T_DAY2))
        self.assertNotIn(f"route:{route_id}:rewalk", descs)
        self.assertIn(f"route:{route_id}:stage:1", descs)
        self.assertIn(f"route:{route_id}:turn_back", descs)
        self.assertEqual(descs[f"route:{route_id}:stage:1"]["journey_seq"], 1)


class RewalkAfterTurnBackTest(_RewalkBase):
    def test_03_turned_back_trip_rewalks_first_stop_without_claiming_unwalked_stops(self) -> None:
        route = self.save_route()
        route_id = route["route_id"]
        back = self.turn_back_at_first_stop(route_id)

        ended = self.route_state(route_id)["walk_state"]
        self.assertEqual(ended["status"], "ended")
        self.assertEqual(ended["ended_reason"], "turned_back")
        self.assertEqual(ended["reached_place_ids"], [ROUTE_STOPS[0]])

        # Next day, reading the route decides nothing and records no new visit.
        self.collect(now_iso=T_DAY2)
        self.assertEqual(self.route_state(route_id)["walk_state"]["status"], "ended")
        self.assertEqual([row["place_id"] for row in self.bench_visits()], [ROUTE_STOPS[0]])

        collected = self.collect(now_iso=T_DAY2)
        self.assertIn(f"route:{route_id}:rewalk", self.descriptors_by_ref(collected))
        result = self.settle(
            self.event_for(collected, f"route:{route_id}:rewalk", decision_id="d2-rewalk"),
            now_iso=T_DAY2,
        )
        self.assertEqual(result["status"], "APPLIED", result)
        walk = result["details"]["strenuous_outing_walk"]
        self.assertTrue(walk["new_journey"])
        self.assertEqual(walk["previous_journey"]["status"], "ended")
        self.assertEqual(walk["previous_journey"]["ended_reason"], "turned_back")
        self.assertEqual(walk["previous_journey"]["reached_place_ids"], [ROUTE_STOPS[0]])
        self.assertEqual(walk["transitions"][0]["to_spot"], "bakery_corner")

        state = self.route_state(route_id)["walk_state"]
        self.assertEqual(state["status"], "at_stop")
        self.assertEqual(state["reached_place_ids"], [ROUTE_STOPS[0]])
        self.assertEqual(state["journey_seq"], 1)
        self.assertEqual(state["last_journey"]["status"], "ended")
        self.assertEqual(state["last_journey"]["ended_reason"], "turned_back")

        # The two stops the first trip never reached are still not visits.
        visits = [row["place_id"] for row in self.bench_visits()]
        self.assertEqual(visits, [ROUTE_STOPS[0], ROUTE_STOPS[0]])
        self.assertNotIn("bookstore", visits)
        self.assertNotIn("riverside", visits)

        # The old turn-back Decision is a ledger hit after the re-walk, not a new trip.
        replay = self.settle(back, now_iso=T_DAY2)
        self.assertTrue(replay.get("already_applied"), replay)
        self.assertEqual(self.route_state(route_id)["walk_state"]["journey_seq"], 1)


class RewalkReplayTest(_RewalkBase):
    def test_04_replaying_old_or_same_rewalk_decision_never_opens_a_second_trip(self) -> None:
        route = self.save_route()
        route_id = route["route_id"]
        old_events = self.walk_whole_route(route_id)

        rewalk_event = self.event_for(
            self.collect(now_iso=T_DAY2),
            f"route:{route_id}:rewalk",
            decision_id="d2-rewalk",
        )
        first = self.settle(rewalk_event, now_iso=T_DAY2)
        self.assertEqual(first["status"], "APPLIED", first)
        after_first = dict(self.route_state(route_id)["walk_state"])
        visits_after_first = [row["place_id"] for row in self.bench_visits()]

        # Same re-walk Decision: ledger hit, no second journey.
        again = self.settle(rewalk_event, now_iso=T_DAY2)
        self.assertTrue(again.get("already_applied"), again)
        # The old trip's last Decision: ledger hit, no second journey either.
        old_replay = self.settle(old_events[-1], now_iso=T_DAY2)
        self.assertTrue(old_replay.get("already_applied"), old_replay)

        now_state = self.route_state(route_id)["walk_state"]
        self.assertEqual(now_state["journey_seq"], after_first["journey_seq"])
        self.assertEqual(now_state["reached_stop_index"], after_first["reached_stop_index"])
        self.assertEqual(now_state["reached_place_ids"], after_first["reached_place_ids"])
        self.assertEqual(now_state["last_journey"], after_first["last_journey"])
        self.assertEqual(
            [row["place_id"] for row in self.bench_visits()], visits_after_first
        )


class StaleStageTest(_RewalkBase):
    def test_05_stale_next_stop_from_previous_trip_cannot_advance_new_one(self) -> None:
        route = self.save_route()
        route_id = route["route_id"]
        self.walk_whole_route(route_id)
        self.settle(
            self.event_for(
                self.collect(now_iso=T_DAY2),
                f"route:{route_id}:rewalk",
                decision_id="d2-rewalk",
            ),
            now_iso=T_DAY2,
        )
        before = dict(self.route_state(route_id)["walk_state"])
        visits_before = [row["place_id"] for row in self.bench_visits()]
        self.assertEqual(before["journey_seq"], 1)
        self.assertEqual(before["reached_stop_index"], 0)

        # A cached option from the previous trip names the old next stop and still
        # carries journey_seq 0.  With a new Decision it bypasses the ledger, so the
        # journey identity itself must refuse it.
        stale_desc = {
            "candidate_id": "stale-stage-2",
            "action_family": "strenuous_outing_walk",
            "source_ref": f"route:{route_id}:stage:2",
            "saved_walk_route_id": route_id,
            "stops": list(ROUTE_STOPS),
            "place_id": ROUTE_STOPS[2],
            "title_hint": "上一趟的下一站",
            "stage_index": 2,
            "stage_intent": "continue",
            "journey_seq": 0,
        }
        stale_event = self.event_for(
            {"descriptors": {"stale-stage-2": stale_desc}},
            f"route:{route_id}:stage:2",
            decision_id="stale-decision",
        )
        refused = self.settle(stale_event, now_iso=T_DAY2)
        self.assertEqual(refused["status"], "REFUSED", refused)
        self.assertEqual(refused["reason_code"], "SAVED_WALK_STAGE_STALE_JOURNEY")
        self.assertEqual(refused["optimistic_writes"], 0)
        self.assertEqual(self.route_state(route_id)["walk_state"], before)
        self.assertEqual([row["place_id"] for row in self.bench_visits()], visits_before)

        # Even an event without the journey identity cannot skip ahead: the new trip's
        # expected stage is 1, so the old "next stop" (index 2) is out of order.
        unsigned = dict(stale_desc)
        unsigned.pop("journey_seq")
        out_event = self.event_for(
            {"descriptors": {"unsigned": unsigned}},
            f"route:{route_id}:stage:2",
            decision_id="unsigned-decision",
        )
        out = self.settle(out_event, now_iso=T_DAY2)
        self.assertEqual(out["status"], "REFUSED", out)
        self.assertEqual(out["reason_code"], "SAVED_WALK_STAGE_OUT_OF_ORDER")
        self.assertEqual(self.route_state(route_id)["walk_state"], before)
        self.assertEqual([row["place_id"] for row in self.bench_visits()], visits_before)


if __name__ == "__main__":
    unittest.main(verbosity=2)
