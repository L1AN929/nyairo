#!/usr/bin/env python3
"""A shared-time proposal is a question until the character explicitly answers.

The previous tickets made ``SCHEDULED_APPOINTMENT`` an optional real trip and a
real in-person meeting.  This suite closes the missing step before that:

* the existing phone entry ``propose_shared_appointment`` now persists a durable
  ``APPOINTMENT_PROPOSAL`` in ``PROPOSED`` -- it is not counted as an
  appointment, offers no trip/meeting candidate, and time passing plus a
  restart/re-read/tick never answers it;
* the ordinary daily candidate collection offers two explicit choices
  (``accept`` / ``decline``) and settling one goes through the same selected
  candidate -> round event -> consequence path as every other life clue;
* ``accept`` promotes the proposal's original time, place and identity into one
  formal ``SCHEDULED_APPOINTMENT`` inside the same commitments owner, after
  which the existing walk-over / meet chain runs unchanged;
* ``decline`` records the refusal and creates no appointment, no trip candidate
  and no relationship/affection change;
* repeating the answer or re-reading the proposal is idempotent.

Run::

    /root/nya-venv/bin/python -B -m unittest tests.test_appointment_proposal_response -v
"""

from __future__ import annotations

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
from components.phone import v09_world_commitments_view as phone_view  # noqa: E402
from components.world.scripts import v05_living_town_engine as town  # noqa: E402
from components.world.scripts import world_commitments_engine as engine  # noqa: E402

TZ8 = timezone(timedelta(hours=8))
T0 = "2026-12-11T09:00:00+08:00"


def _at(hours: float) -> str:
    return (datetime.fromisoformat(T0) + timedelta(hours=hours)).isoformat(timespec="seconds")


class AppointmentProposalResponseTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="appointment-proposal-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "phone").mkdir()
        (self.root / "world").mkdir()

    # -- production entries ------------------------------------------------
    def propose(self, *, venue: str, start_hours: float, end_hours: float, title: str) -> str:
        code, body = phone_view.mutate_v09_world_commitments_view(
            self.root,
            {
                "action": "propose_shared_appointment",
                "venue_id": venue,
                "title_cn": title,
                "window_start_at": _at(start_hours),
                "window_end_at": _at(end_hours),
                "operation_key": f"prop:{venue}:{start_hours}",
            },
            actor_side="partner",
            now_iso=T0,
        )
        self.assertEqual(code, 200, body)
        self.assertTrue(body.get("ok"), body)
        return str(body["receipt"]["commitment_id"])

    def collect(self, now_iso: str) -> dict[str, Any]:
        return bridge.collect_v02_v03_loop_candidates(self.root, now_iso=now_iso)

    def descriptors(self, collected: dict[str, Any], *, prefix: str = "") -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for desc in (collected.get("descriptors") or {}).values():
            if not isinstance(desc, dict):
                continue
            ref = str(desc.get("source_ref") or "")
            if prefix and not ref.startswith(prefix):
                continue
            out.append(desc)
        return out

    def proposal_ref(self, collected: dict[str, Any], cid: str, response: str) -> str | None:
        wanted = f"v09_appointment_proposal:{response}:{cid}"
        for desc in self.descriptors(collected):
            if str(desc.get("source_ref") or "") == wanted:
                return wanted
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
        return bridge.settle_v02_v03_round_consequences(self.root, event, now_iso=now_iso)

    # -- owner reads -------------------------------------------------------
    def commitment(self, cid: str, now_iso: str) -> dict[str, Any]:
        view = engine.read_world_commitments_zero_write(
            self.root, actor_side="subject", now_iso=now_iso
        )
        return next(row for row in view["commitments"] if row["commitment_id"] == cid)

    def commitments_of_kind(self, kind: str, now_iso: str) -> list[dict[str, Any]]:
        view = engine.read_world_commitments_zero_write(
            self.root, actor_side="subject", now_iso=now_iso
        )
        return [row for row in view["commitments"] if row.get("kind") == kind]

    def current_place(self, now_iso: str) -> str:
        snap = town.read_living_town_snapshot(self.root, now_iso=now_iso)
        return str(snap["ta_presence"]["world_place_id"])

    # -- 1. phone proposal is pending, not an appointment ------------------
    def test_01_phone_proposal_is_pending_and_offers_no_trip(self) -> None:
        cid = self.propose(venue="bookstore", start_hours=2, end_hours=3, title="旧书铺新册试读碰面")

        row = self.commitment(cid, _at(0.1))
        self.assertEqual(row["kind"], "APPOINTMENT_PROPOSAL")
        self.assertEqual(row["state"], "PROPOSED")
        self.assertIsNone(row["next_due_at"])
        self.assertEqual(row["window_start_at"], _at(2))
        self.assertEqual(row["venue_id"], "bookstore")
        self.assertTrue(row.get("npc_id"))
        self.assertEqual(self.commitments_of_kind("SCHEDULED_APPOINTMENT", _at(0.1)), [])

        trips = engine.read_appointment_trips_zero_write(self.root, now_iso=_at(0.1))
        self.assertEqual(trips["trips"], [])
        self.assertEqual(self.descriptors(self.collect(_at(0.1)), prefix="v09_appointment:"), [])

        # Reading again, a fresh collection, and a due-time advance all leave it pending.
        engine.advance_due_commitments(self.root, now_iso=_at(4.5))
        self.assertEqual(self.commitment(cid, _at(4.5))["state"], "PROPOSED")
        self.assertEqual(self.commitments_of_kind("SCHEDULED_APPOINTMENT", _at(4.5)), [])
        engine.advance_due_commitments(self.root, now_iso=_at(4.6))
        self.assertEqual(self.commitment(cid, _at(4.6))["state"], "PROPOSED")

    # -- 2. accept once, then the existing trip/meet chain ------------------
    def test_02_explicit_accept_creates_one_formal_appointment_then_meets(self) -> None:
        cid = self.propose(venue="bookstore", start_hours=1, end_hours=2, title="旧书铺新册试读碰面")

        before = self.collect(_at(0.5))
        accept_ref = self.proposal_ref(before, cid, "accept")
        decline_ref = self.proposal_ref(before, cid, "decline")
        self.assertIsNotNone(accept_ref, "a pending proposal must offer an explicit accept choice")
        self.assertIsNotNone(decline_ref, "a pending proposal must offer an explicit decline choice")

        # Merely collecting does not answer it.
        self.assertEqual(self.commitment(cid, _at(0.5))["state"], "PROPOSED")

        accepted = self.choose_and_settle(
            before, accept_ref, decision_id="dec_accept_proposal_1", now_iso=_at(0.55)
        )
        self.assertTrue(accepted.get("ok"), accepted)
        self.assertEqual(accepted.get("llm_calls"), 0)

        prop = self.commitment(cid, _at(0.55))
        self.assertEqual(prop["state"], "ACCEPTED")
        self.assertEqual(prop["proposal_response"], "accept")
        self.assertTrue(prop.get("appointment_commitment_id"))
        appointments = self.commitments_of_kind("SCHEDULED_APPOINTMENT", _at(0.55))
        self.assertEqual(len(appointments), 1)
        appointment = appointments[0]
        self.assertEqual(appointment["commitment_id"], prop["appointment_commitment_id"])
        self.assertEqual(appointment["state"], "SCHEDULED")
        self.assertEqual(appointment["window_start_at"], _at(1))
        self.assertEqual(appointment["window_end_at"], _at(2))
        self.assertEqual(appointment["venue_id"], "bookstore")
        self.assertEqual(appointment["npc_id"], prop["npc_id"])
        self.assertEqual(appointment["title_cn"], prop["title_cn"])

        # Re-answering the same proposal never creates a second appointment.
        again = engine.respond_to_appointment_proposal(
            self.root,
            commitment_id=cid,
            response="accept",
            operation_key="op_manual_accept_again",
            now_iso=_at(0.6),
        )
        self.assertTrue(again.get("already_applied"), again)
        self.assertEqual(len(self.commitments_of_kind("SCHEDULED_APPOINTMENT", _at(0.6))), 1)
        with self.assertRaises(engine.WorldCommitmentsError) as ctx:
            engine.respond_to_appointment_proposal(
                self.root,
                commitment_id=cid,
                response="decline",
                operation_key="op_manual_decline_after_accept",
                now_iso=_at(0.61),
            )
        self.assertEqual(ctx.exception.reason_code, "PROPOSAL_ALREADY_ANSWERED")

        # The accepted appointment continues through the existing optional walk/meet chain.
        collected = self.collect(_at(0.7))
        visit_ref = next(
            (
                str(desc.get("source_ref") or "")
                for desc in self.descriptors(collected, prefix="v09_appointment:visit:")
            ),
            None,
        )
        self.assertIsNotNone(visit_ref)
        moved = self.choose_and_settle(
            collected, visit_ref, decision_id="dec_visit_accepted", now_iso=_at(0.75)
        )
        self.assertTrue(moved.get("ok"), moved)
        self.assertEqual(self.current_place(_at(0.75)), "old_bookshop")

        engine.advance_due_commitments(self.root, now_iso=_at(1.05))
        self.assertEqual(self.commitment(prop["appointment_commitment_id"], _at(1.05))["state"], "ACTIVE_WINDOW")
        in_window = self.collect(_at(1.05))
        meet_ref = next(
            (
                str(desc.get("source_ref") or "")
                for desc in self.descriptors(in_window, prefix="v09_appointment:meet:")
            ),
            None,
        )
        self.assertIsNotNone(meet_ref)
        met = self.choose_and_settle(
            in_window, meet_ref, decision_id="dec_meet_accepted", now_iso=_at(1.1)
        )
        self.assertTrue(met.get("ok"), met)
        self.assertEqual(self.commitment(prop["appointment_commitment_id"], _at(1.1))["state"], "FULFILLED")

    # -- 3. decline creates nothing and penalises nothing -------------------
    def test_03_explicit_decline_creates_no_appointment_or_penalty(self) -> None:
        cid = self.propose(venue="cafe", start_hours=5, end_hours=6, title="午后焙茶小聚")

        collected = self.collect(_at(4.5))
        decline_ref = self.proposal_ref(collected, cid, "decline")
        self.assertIsNotNone(decline_ref)
        declined = self.choose_and_settle(
            collected, decline_ref, decision_id="dec_decline_proposal_1", now_iso=_at(4.55)
        )
        self.assertTrue(declined.get("ok"), declined)

        row = self.commitment(cid, _at(4.55))
        self.assertEqual(row["state"], "DECLINED")
        self.assertEqual(row["proposal_response"], "decline")
        self.assertIsNone(row.get("appointment_commitment_id"))
        self.assertEqual(self.commitments_of_kind("SCHEDULED_APPOINTMENT", _at(4.55)), [])
        self.assertEqual(
            engine.read_appointment_trips_zero_write(self.root, now_iso=_at(4.55))["trips"], []
        )
        self.assertEqual(
            self.descriptors(self.collect(_at(4.55)), prefix="v09_appointment:"), []
        )
        self.assertFalse(
            any(
                token in key.lower()
                for key in row
                for token in ("favor", "affinity", "relationship", "affection")
            )
        )

        # The same proposal cannot later be accepted behind the refusal.
        with self.assertRaises(engine.WorldCommitmentsError) as ctx:
            engine.respond_to_appointment_proposal(
                self.root,
                commitment_id=cid,
                response="accept",
                operation_key="op_manual_accept_after_decline",
                now_iso=_at(4.6),
            )
        self.assertEqual(ctx.exception.reason_code, "PROPOSAL_ALREADY_ANSWERED")

    # -- 4. chat text / arbitrary answers are not structural decisions -----
    def test_04_arbitrary_response_is_refused_by_owner(self) -> None:
        cid = self.propose(venue="bookstore", start_hours=7, end_hours=8, title="傍晚碰面")
        for response in ("sure", "好的", "maybe", ""):
            with self.assertRaises(engine.WorldCommitmentsError) as ctx:
                engine.respond_to_appointment_proposal(
                    self.root,
                    commitment_id=cid,
                    response=response,
                    now_iso=_at(6.5),
                )
            self.assertEqual(ctx.exception.reason_code, "INVALID_FIELDS")
        self.assertEqual(self.commitment(cid, _at(6.5))["state"], "PROPOSED")
        self.assertEqual(self.commitments_of_kind("SCHEDULED_APPOINTMENT", _at(6.5)), [])


if __name__ == "__main__":
    unittest.main()
