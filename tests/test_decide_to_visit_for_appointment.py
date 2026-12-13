#!/usr/bin/env python3
"""Ch.42/49: an appointment becomes a real choice to go, not an automatic arrival.

The previous ticket gave the v0.9 commitments engine an in-person authority: a
``SCHEDULED_APPOINTMENT`` is only fulfilled when the same instance's movement
authority really put her at the explicitly bound venue and she chose to speak.
This suite connects that fact to the ordinary daily choice entry:

* while the appointment is still open and she is away from its explicitly bound
  v0.5 spot, the *production* candidate collection offers one optional "walk
  over" clue, and the normal deterministic selector can pick it;
* settling that clue through ``collect -> event -> settle`` moves her with the
  same ``record_subject_outing_transition`` authority every other outing uses --
  the test never forges a location or calls the move helper itself;
* once she is really there inside the window, the list offers only an optional
  "meet"; it settles nothing by itself, and choosing something else first leaves
  the appointment untouched;
* choosing nothing is a valid day: she stays home, the window passes, and the
  appointment becomes ``MISSED_BY_SUBJECT`` with no travel and no penalty;
* a weather reschedule binds the choice to the new venue only; a cancelled
  proposal yields no candidate at all, and a stale pre-cancellation choice is
  refused by the handler re-reading the persisted row;
* a venue without an explicit ``instance_paths.CANONICAL_LOCATION_BRIDGE`` row
  produces no fake trip -- the engine reports the gap and no walk is invented.

Run (WSL)::

    /root/nya-venv/bin/python -B -m unittest tests.test_decide_to_visit_for_appointment -v
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
for _entry in (
    str(REPO_ROOT),
    str(REPO_ROOT / "components"),
    str(REPO_ROOT / "components" / "world" / "scripts"),
    str(REPO_ROOT / "components" / "life" / "scripts"),
    str(REPO_ROOT / "tests"),
):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

import v02_v03_daily_loop_bridge as bridge  # noqa: E402
from components.world.scripts import v05_living_town_engine as town  # noqa: E402
from components.world.scripts import world_commitments_engine as engine  # noqa: E402

TZ8 = timezone(timedelta(hours=8))
T0 = "2026-11-22T09:00:00+08:00"


def _at(hours: float) -> str:
    dt = datetime.fromisoformat(T0) + timedelta(hours=hours)
    return dt.isoformat(timespec="seconds")


class DecideToVisitForAppointmentTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="decide-visit-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "phone").mkdir()
        (self.root / "world").mkdir()

    # -- production entry points ------------------------------------------
    def make_appointment(
        self,
        venue: str,
        start_hours: float,
        end_hours: float,
        *,
        title: str,
        **extra: Any,
    ) -> str:
        result = engine.create_commitment(
            self.root,
            {
                "kind": "SCHEDULED_APPOINTMENT",
                "venue_id": venue,
                "title_cn": title,
                "window_start_at": _at(start_hours),
                "window_end_at": _at(end_hours),
                **extra,
            },
            actor_side="partner",
            operation_key=f"appt:{venue}:{start_hours}",
            now_iso=T0,
        )
        return str(result["commitment_id"])

    def collect(self, now_iso: str) -> dict[str, Any]:
        return bridge.collect_v02_v03_loop_candidates(self.root, now_iso=now_iso)

    def appointment_descriptors(self, collected: dict[str, Any]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for desc in (collected.get("descriptors") or {}).values():
            if not isinstance(desc, dict):
                continue
            if str(desc.get("source_ref") or "").startswith("v09_appointment:"):
                out.append(desc)
        return out

    def find_ref(self, collected: dict[str, Any], prefix: str) -> str | None:
        for desc in self.appointment_descriptors(collected):
            ref = str(desc.get("source_ref") or "")
            if ref.startswith(prefix):
                return ref
        return None

    def choose_and_settle(
        self,
        collected: dict[str, Any],
        selected_ref: Any,
        *,
        decision_id: str,
        now_iso: str,
    ) -> dict[str, Any]:
        event = bridge.v02_v03_round_event_for_selected_candidate(
            collected, selected_ref, now_iso=now_iso, decision_id=decision_id
        )
        self.assertIsNotNone(event, f"no executable event for {selected_ref!r}")
        return bridge.settle_v02_v03_round_consequences(
            self.root, event, now_iso=now_iso
        )

    # -- owner reads (always re-read from disk / the map authority) --------
    def commitment(self, cid: str, now_iso: str) -> dict[str, Any]:
        view = engine.read_world_commitments_zero_write(
            self.root, actor_side="subject", now_iso=now_iso
        )
        return next(row for row in view["commitments"] if row["commitment_id"] == cid)

    def trips(self, now_iso: str) -> dict[str, Any]:
        return engine.read_appointment_trips_zero_write(self.root, now_iso=now_iso)

    def current_place(self, now_iso: str) -> str:
        snap = town.read_living_town_snapshot(self.root, now_iso=now_iso)
        return str(snap["ta_presence"]["world_place_id"])

    # -- 1. at home the ordinary choice offers the walk, then the meeting --
    def test_01_home_choice_walks_over_then_meets_in_window(self) -> None:
        cid = self.make_appointment("bookstore", 1, 2, title="旧书铺新册试读碰面")

        collected = self.collect(_at(0.5))
        visit_ref = self.find_ref(collected, "v09_appointment:visit:")
        self.assertIsNotNone(visit_ref, "an open appointment away from its venue must be offered")
        self.assertIsNone(
            self.find_ref(collected, "v09_appointment:meet:"),
            "being away from the venue must not offer a meeting",
        )
        desc = next(
            d for d in self.appointment_descriptors(collected) if d["source_ref"] == visit_ref
        )
        self.assertEqual(desc["action_family"], "visit_for_appointment")
        self.assertEqual(desc["target_spot_id"], "old_bookshop")
        self.assertEqual(desc["venue_id"], "bookstore")
        self.assertEqual(collected.get("llm_calls"), 0)

        # The normal deterministic selector can choose this ordinary opportunity.
        decision = bridge.select_deterministic_loop_action(collected)
        self.assertEqual(decision["decision_kind"], "SELECT_CANDIDATE")
        self.assertEqual(decision["action_family"], "visit_for_appointment")
        self.assertEqual(decision["source_ref"], visit_ref)

        # Settling the clue really walks her there (no direct move helper in the test).
        moved = self.choose_and_settle(
            collected, decision["source_ref"], decision_id="dec_visit_1", now_iso=_at(0.55)
        )
        self.assertTrue(moved.get("ok"), moved)
        self.assertEqual(moved.get("llm_calls"), 0)
        self.assertEqual(self.current_place(_at(0.55)), "old_bookshop")
        self.assertEqual(self.commitment(cid, _at(0.55))["state"], "SCHEDULED")

        # The window opens: only now does the optional "meet" appear; still no auto-settle.
        engine.advance_due_commitments(self.root, now_iso=_at(1.05))
        self.assertEqual(self.commitment(cid, _at(1.05))["state"], "ACTIVE_WINDOW")
        in_window = self.collect(_at(1.05))
        self.assertIsNone(self.find_ref(in_window, "v09_appointment:visit:"))
        meet_ref = self.find_ref(in_window, "v09_appointment:meet:")
        self.assertIsNotNone(meet_ref, "standing at the bound venue in-window offers a meeting")
        meet_desc = next(
            d for d in self.appointment_descriptors(in_window) if d["source_ref"] == meet_ref
        )
        self.assertEqual(meet_desc["action_family"], "fulfill_scheduled_appointment")

        met = self.choose_and_settle(
            in_window, meet_ref, decision_id="dec_meet_1", now_iso=_at(1.1)
        )
        self.assertTrue(met.get("ok"), met)
        self.assertEqual(self.commitment(cid, _at(1.1))["state"], "FULFILLED")

    # -- 2. not going is a valid day ---------------------------------------
    def test_02_not_choosing_never_travels_or_penalises(self) -> None:
        cid = self.make_appointment("bookstore", 3, 4, title="上午旧书铺碰面")

        collected = self.collect(_at(2.5))
        self.assertIsNotNone(self.find_ref(collected, "v09_appointment:visit:"))

        # She chooses nothing at all; the clock passes the window.
        engine.advance_due_commitments(self.root, now_iso=_at(4.1))
        missed = self.commitment(cid, _at(4.1))
        self.assertEqual(missed["state"], "MISSED_BY_SUBJECT")
        self.assertEqual(self.current_place(_at(4.1)), "home")
        self.assertEqual(self.appointment_descriptors(self.collect(_at(4.1))), [])
        self.assertFalse(
            any(
                token in key.lower()
                for key in missed
                for token in ("favor", "affinity", "relationship")
            )
        )

    # -- 3. arriving first, doing something else, then the window closes ---
    def test_03_arriving_early_does_not_settle_and_other_choice_wins(self) -> None:
        cid = self.make_appointment("bookstore", 5, 6, title="午后旧书铺碰面")

        collected = self.collect(_at(4.5))
        visit_ref = self.find_ref(collected, "v09_appointment:visit:")
        self.assertIsNotNone(visit_ref)
        moved = self.choose_and_settle(
            collected, visit_ref, decision_id="dec_visit_early", now_iso=_at(4.55)
        )
        self.assertTrue(moved.get("ok"), moved)
        self.assertEqual(self.current_place(_at(4.55)), "old_bookshop")

        # Early arrival is not a meeting: no meet clue before the window opens.
        self.assertIsNone(self.find_ref(self.collect(_at(4.6)), "v09_appointment:meet:"))

        # The window opens and she chooses an ordinary idle instead of speaking.
        engine.advance_due_commitments(self.root, now_iso=_at(5.1))
        in_window = self.collect(_at(5.1))
        self.assertIsNotNone(self.find_ref(in_window, "v09_appointment:meet:"))
        idle_ref = next(
            (
                str(desc.get("source_ref") or "")
                for desc in (in_window.get("descriptors") or {}).values()
                if isinstance(desc, dict)
                and str(desc.get("action_family") or "") == "meaningless_idle"
            ),
            None,
        )
        self.assertIsNotNone(idle_ref)
        idled = self.choose_and_settle(
            in_window, idle_ref, decision_id="dec_idle_at_venue", now_iso=_at(5.15)
        )
        self.assertTrue(idled.get("ok"), idled)
        self.assertEqual(self.commitment(cid, _at(5.15))["state"], "ACTIVE_WINDOW")

        # Standing there was never a meeting; the window passes and it is missed.
        engine.advance_due_commitments(self.root, now_iso=_at(6.1))
        self.assertEqual(self.commitment(cid, _at(6.1))["state"], "MISSED_BY_SUBJECT")

    # -- 4. weather reschedule moves the choice, not just the record -------
    def test_04_rescheduled_choice_uses_the_new_venue_only(self) -> None:
        cid = self.make_appointment(
            "bookstore",
            8,
            9,
            title="雨天改到茶点的碰面",
            weather_sensitive=True,
            indoor_fallback_venue_id="cafe",
            current_weather="clear",
        )
        changed = engine.notify_world_condition_changed(
            self.root, condition_kind="weather", new_value="rain", now_iso=_at(7.5)
        )
        self.assertTrue(changed["ok"])
        moved_row = self.commitment(cid, _at(7.5))
        self.assertEqual(moved_row["state"], "RESCHEDULED_INDOOR")
        self.assertEqual(moved_row["venue_id"], "cafe")

        collected = self.collect(_at(7.6))
        descs = self.appointment_descriptors(collected)
        self.assertEqual(len(descs), 1, descs)
        desc = descs[0]
        self.assertEqual(desc["action_family"], "visit_for_appointment")
        self.assertEqual(desc["venue_id"], "cafe")
        self.assertEqual(desc["target_spot_id"], "bakery_corner")
        self.assertNotEqual(desc["target_spot_id"], "old_bookshop")

        walked = self.choose_and_settle(
            collected,
            desc["source_ref"],
            decision_id="dec_visit_rescheduled",
            now_iso=_at(7.7),
        )
        self.assertTrue(walked.get("ok"), walked)
        self.assertEqual(self.current_place(_at(7.7)), "bakery_corner")

        engine.advance_due_commitments(self.root, now_iso=_at(8.1))
        in_window = self.collect(_at(8.1))
        meet_ref = self.find_ref(in_window, "v09_appointment:meet:")
        self.assertIsNotNone(meet_ref)
        met = self.choose_and_settle(
            in_window, meet_ref, decision_id="dec_meet_rescheduled", now_iso=_at(8.15)
        )
        self.assertTrue(met.get("ok"), met)
        self.assertEqual(self.commitment(cid, _at(8.15))["state"], "FULFILLED")

    # -- 5. a cancelled proposal cannot re-activate from an old snapshot ---
    def test_05_cancelled_proposal_offers_nothing_and_stale_choice_refuses(self) -> None:
        cid = self.make_appointment(
            "bookstore",
            10,
            11,
            title="雨天取消的碰面",
            weather_sensitive=True,
            current_weather="clear",
        )
        stale = self.collect(_at(9.5))
        stale_ref = self.find_ref(stale, "v09_appointment:visit:")
        self.assertIsNotNone(stale_ref)

        cancelled = engine.notify_world_condition_changed(
            self.root, condition_kind="weather", new_value="rain", now_iso=_at(9.6)
        )
        self.assertTrue(cancelled["ok"])
        self.assertEqual(self.commitment(cid, _at(9.6))["state"], "CANCELLED_WITH_NOTICE")

        # A fresh collection offers no appointment clue at all.
        self.assertEqual(self.appointment_descriptors(self.collect(_at(9.7))), [])

        # Even an old snapshot's selected clue is refused at execution time: the
        # handler re-reads the persisted row, so cancellation cannot be bypassed.
        refused = self.choose_and_settle(
            stale, stale_ref, decision_id="dec_stale_cancelled", now_iso=_at(9.8)
        )
        self.assertFalse(refused.get("ok"), refused)
        self.assertIn(
            refused.get("reason_code"),
            ("APPOINTMENT_TRIP_NOT_FOUND", "APPOINTMENT_TRIP_NOT_DEPARTABLE"),
        )
        self.assertEqual(self.current_place(_at(9.8)), "home")
        self.assertEqual(self.commitment(cid, _at(9.8))["state"], "CANCELLED_WITH_NOTICE")

    # -- 6. no explicit binding -> report the gap, invent no trip ----------
    def test_06_unbound_venue_offers_no_fake_walk(self) -> None:
        self.make_appointment("porch_market", 12, 13, title="露台集上的碰面")

        collected = self.collect(_at(11.5))
        self.assertEqual(self.appointment_descriptors(collected), [])

        trips = self.trips(_at(11.5))
        self.assertEqual(len(trips["trips"]), 1)
        trip = trips["trips"][0]
        self.assertIsNone(trip["bound_venue"])
        self.assertEqual(trip["unbound_reason"], "NO_EXPLICIT_WORLD_BINDING")
        self.assertFalse(trip["can_depart_trip"])
        self.assertEqual(self.current_place(_at(11.5)), "home")


if __name__ == "__main__":
    unittest.main()
