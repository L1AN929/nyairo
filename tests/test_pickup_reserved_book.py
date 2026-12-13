#!/usr/bin/env python3
"""Ch.42 §三: reserve a book at the counter, leave empty-handed, pick it up later.

One isolated instance walks the real autonomous daily chain: a controlled
selection over the production candidate lists, every stage settled through
``collect -> event -> settle`` on the real owners.  Nothing is force-fed: the
journey is a real ``start_journey`` / ``advance_or_turnback_journey`` walk, the
book picked up is the one the book row itself says was reserved, and the final
hand-over runs the existing ``BORROW_NEIGHBORHOOD_ITEM`` path.

The contract under test (general rule, never a particular book title):

* the reservation lives on the book row (``status=reserved``, ``reserved_by``,
  ``reservation_expires_at``); reserving never transfers custody or ownership and
  never marks the book paid.  She leaves the store empty-handed.
* while the agreed time is still ahead, the daily loop offers one optional
  "walk back and pick it up" chance; choosing nothing is a valid outcome.
* only at the open counter does the copy change hands -- mid-walk, at home, or
  before opening there is no hand-over (named refusal, zero writes).  Once it is
  really borrowed there is exactly one physical object in her custody, owned by
  the bookstore, mirroring the same v0.4 book row.
* an expired agreement is not auto-renewed and cannot be enforced through the old
  record: the book is back on the shelf, the expiry is recorded, nothing is taken
  from any relationship.  Replaying the same borrow decision never borrows twice.

Run (WSL)::

    /root/nya-venv/bin/python -B -m unittest tests.test_pickup_reserved_book -v
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for _entry in (
    str(ROOT),
    str(ROOT / "components"),
    str(ROOT / "components" / "life" / "scripts"),
    str(ROOT / "components" / "world" / "scripts"),
    str(ROOT / "tests"),
):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

import v02_v03_daily_loop_bridge as bridge  # noqa: E402
from components.phone.v04_neighborhood_view import (  # noqa: E402
    mutate_v04_neighborhood_view,
)
from components.world.scripts import v08_universal_matter as matter  # noqa: E402
from components.world.scripts import v04_neighborhood_living as v04  # noqa: E402

T0 = "2026-11-20T10:30:00+08:00"
T_AT_STORE = "2026-11-20T10:43:00+08:00"
T_RESERVE = "2026-11-20T10:44:00+08:00"
T_LEAVE = "2026-11-20T10:48:00+08:00"
T_HOME = "2026-11-20T11:02:00+08:00"
T_BEFORE_DUE = "2026-11-20T11:20:00+08:00"
T_MIDWALK = "2026-11-20T11:22:00+08:00"
T_BACK_AT_STORE = "2026-11-20T11:44:00+08:00"

# A later closing-time scenario: reserve at 18:33, hold 3h -> expires 21:33.
T_EVENING_WALK = "2026-11-20T18:20:00+08:00"
T_EVENING_STORE = "2026-11-20T18:33:00+08:00"
T_CLOSED = "2026-11-20T20:00:00+08:00"
T_PAST_CLOSE = "2026-11-20T21:40:00+08:00"


class PickupReservedBookTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="pickup-reserved-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "phone").mkdir()
        (self.root / "world").mkdir()

    # -- production entry points -------------------------------------------
    def init_neighborhood(self, now_iso: str = T0) -> None:
        code, body = mutate_v04_neighborhood_view(
            self.root,
            {"action": "set_local_weather", "weather": "clear", "airflow": "medium"},
            actor_side="partner",
            now_iso=now_iso,
        )
        self.assertEqual(code, 200, body)

    def walk(self, target: str, depart_iso: str, arrive_iso: str) -> None:
        """A real walk through the product command and the real arrival boundary."""

        code, body = mutate_v04_neighborhood_view(
            self.root,
            {"action": "start_journey", "target_place": target},
            actor_side="subject",
            now_iso=depart_iso,
        )
        self.assertEqual(code, 200, body)
        code, body = mutate_v04_neighborhood_view(
            self.root,
            {"action": "advance_or_turnback_journey", "operation": "advance"},
            actor_side="subject",
            now_iso=arrive_iso,
        )
        self.assertEqual(code, 200, body)
        self.assertEqual(self.journey(arrive_iso)["current_place_id"], target)

    def collect(self, now_iso: str) -> dict:
        return bridge.collect_v02_v03_loop_candidates(self.root, now_iso=now_iso)

    def find_ref(self, collected: dict, prefix: str) -> str | None:
        for desc in collected.get("descriptors", {}).values():
            ref = str(desc.get("source_ref") or "")
            if ref.startswith(prefix):
                return ref
        return None

    def take(self, collected: dict, prefix: str, *, decision_id: str, now_iso: str) -> dict:
        ref = self.find_ref(collected, prefix)
        self.assertIsNotNone(ref, f"no candidate for {prefix!r}")
        event = bridge.v02_v03_round_event_for_selected_candidate(
            collected, ref, now_iso=now_iso, decision_id=decision_id
        )
        self.assertIsNotNone(event, f"no event for {ref!r}")
        return bridge.settle_v02_v03_round_consequences(self.root, event, now_iso=now_iso)

    # -- owner reads (always re-read from disk, never from a result dict) ----
    def projection(self, now_iso: str) -> dict:
        return v04.project_v04_neighborhood(
            self.root, has_subject_capability=True, now_iso=now_iso
        )["data"]

    def books(self, now_iso: str) -> dict:
        return self.projection(now_iso)["public_life"]["bookstore"]["books_by_id"]

    def journey(self, now_iso: str) -> dict:
        return self.projection(now_iso)["journey"]

    def matter_objects(self, now_iso: str) -> dict:
        space = matter.read_matter_space_view(self.root, now_iso=now_iso)
        return {row["object_id"]: row for row in space["objects"]}

    def first_available_book(self, now_iso: str) -> tuple[str, str]:
        books = self.books(now_iso)
        for bid in sorted(books):
            if books[bid]["status"] == "available":
                return bid, str(books[bid]["title"])
        self.fail("the starter bookstore has no available book")

    def reserve_at_counter(self, book_id: str, *, now_iso: str, hold_hours: int) -> dict:
        code, body = mutate_v04_neighborhood_view(
            self.root,
            {
                "action": "bookstore_service",
                "service": "reserve_book",
                "book_id": book_id,
                "hold_hours": hold_hours,
            },
            actor_side="subject",
            now_iso=now_iso,
        )
        self.assertEqual(code, 200, body)
        return body

    # -- 1. the physical, optional pick-up ---------------------------------
    def test_reserved_book_is_picked_up_in_person_and_only_once(self) -> None:
        self.init_neighborhood()
        book_id, title = self.first_available_book(T0)

        # Reserve it at the counter, then walk home empty-handed.
        self.walk("bookstore", T0, T_AT_STORE)
        reserved = self.reserve_at_counter(book_id, now_iso=T_RESERVE, hold_hours=3)
        row = reserved["bookstore"]["books_by_id"][book_id]
        self.assertEqual(row["status"], "reserved")
        self.assertEqual(row["holder"], "bookstore")          # custody did not move
        self.assertEqual(row["item_owner"], "bookstore")
        self.assertEqual(row["reserved_by"], "subject")
        self.assertFalse(row["ownership_transferred"])        # a hold is not a sale
        self.assertFalse(row["paid"])
        self.assertEqual(list(reserved["journey"]["carried_item_ids"]), [])

        self.walk("home", T_LEAVE, T_HOME)
        self.assertEqual(list(self.journey(T_HOME)["carried_item_ids"]), [])
        self.assertEqual(self.books(T_HOME)[book_id]["status"], "reserved")
        self.assertEqual(self.books(T_HOME)[book_id]["holder"], "bookstore")

        # Away from the counter, the old agreement cannot be turned into a
        # remote borrow: the owner refuses by name and writes nothing.
        code, refused = mutate_v04_neighborhood_view(
            self.root,
            {"action": "bookstore_service", "service": "borrow_book", "book_id": book_id},
            actor_side="subject",
            now_iso=T_BEFORE_DUE,
        )
        self.assertEqual(code, 409, refused)
        self.assertEqual(refused["reason_code"], "NOT_AT_COUNTER")
        self.assertEqual(self.books(T_BEFORE_DUE)[book_id]["status"], "reserved")

        # Before the deadline the daily loop offers an optional walk back.  The
        # chance is derived from the book row's own title, not a scripted plot.
        before_due = self.collect(T_BEFORE_DUE)
        go_ref = self.find_ref(before_due, "v04_journey_go:bookstore")
        self.assertEqual(go_ref, "v04_journey_go:bookstore")
        go_desc = next(d for d in before_due["descriptors"].values() if d["source_ref"] == go_ref)
        self.assertTrue(go_desc["requires_outing"])
        self.assertIn(title, go_desc["title_hint"])
        self.assertIsNone(
            self.find_ref(before_due, f"v08_matter:borrow_loan:{book_id}"),
            "the hand-over is only offered at the counter, never from home",
        )

        walked = self.take(
            before_due, "v04_journey_go:bookstore",
            decision_id="pickup:go", now_iso=T_BEFORE_DUE,
        )
        self.assertTrue(walked["settled"], walked)
        self.assertEqual(walked["llm_calls"], 0)
        self.assertEqual(self.journey(T_BEFORE_DUE)["state"], "in_transit")
        self.assertIsNone(self.journey(T_BEFORE_DUE)["current_place_id"])

        # Mid-walk both doors stay shut: the v0.4 owner names NOT_AT_COUNTER and
        # the existing matter hand-over names NOT_AT_LENDER.
        code, mid = mutate_v04_neighborhood_view(
            self.root,
            {"action": "bookstore_service", "service": "borrow_book", "book_id": book_id},
            actor_side="subject",
            now_iso=T_MIDWALK,
        )
        self.assertEqual(code, 409, mid)
        self.assertEqual(mid["reason_code"], "NOT_AT_COUNTER")
        with self.assertRaises(matter.V08MatterError) as ctx:
            matter.compose_open_act(
                self.root,
                {"intent_cn": "路上就把预留的书取来", "steps": [{
                    "op": "BORROW_NEIGHBORHOOD_ITEM",
                    "source_ring": "bookstore",
                    "neighborhood_item_id": book_id,
                }]},
                actor_side="subject",
                now_iso=T_MIDWALK,
            )
        self.assertEqual(ctx.exception.reason_code, "NOT_AT_LENDER")
        self.assertEqual(self.books(T_MIDWALK)[book_id]["status"], "reserved")

        arrived = self.take(
            self.collect(T_BACK_AT_STORE), "v04_journey_step:",
            decision_id="pickup:arrive", now_iso=T_BACK_AT_STORE,
        )
        self.assertTrue(arrived["settled"], arrived)
        self.assertEqual(self.journey(T_BACK_AT_STORE)["current_place_id"], "bookstore")

        # At the open counter the reserved copy is the offered pick-up.
        at_store = self.collect(T_BACK_AT_STORE)
        pickup_ref = self.find_ref(at_store, f"v08_matter:borrow_loan:{book_id}")
        self.assertIsNotNone(pickup_ref)
        pickup_desc = next(
            d for d in at_store["descriptors"].values() if d["source_ref"] == pickup_ref
        )
        self.assertEqual(pickup_desc["action_family"], "compose_open_act")
        self.assertTrue(pickup_desc.get("optional"))
        self.assertTrue(pickup_desc.get("deferral_allowed"))
        step = pickup_desc["open_act_payload"]["steps"][0]
        self.assertEqual(step["op"], "BORROW_NEIGHBORHOOD_ITEM")
        self.assertEqual(step["source_ring"], "bookstore")
        self.assertEqual(step["neighborhood_item_id"], book_id)  # from the real row

        borrowed = self.take(
            at_store, f"v08_matter:borrow_loan:{book_id}",
            decision_id="pickup:borrow", now_iso=T_BACK_AT_STORE,
        )
        self.assertTrue(borrowed["settled"], borrowed)
        self.assertEqual(borrowed["status"], "APPLIED")
        step_result = borrowed["details"]["v08_matter_act"]["step_results"][0]
        self.assertEqual(step_result["handover_place_id"], "bookstore")
        self.assertEqual(step_result["subject_place_id"], "bookstore")

        # Re-read the owners: one physical copy, custody really moved, the store
        # still owns it, and the reservation row is closed out.
        after = self.books(T_BACK_AT_STORE)[book_id]
        self.assertEqual(after["status"], "borrowed")
        self.assertEqual(after["holder"], "subject")
        self.assertEqual(after["item_owner"], "bookstore")
        self.assertFalse(after["ownership_transferred"])
        self.assertFalse(after["paid"])
        self.assertIsNone(after["reserved_by"])
        self.assertIsNone(after["reservation_expires_at"])
        self.assertIsNotNone(after["due_at"])

        mirrors = [
            row for row in self.matter_objects(T_BACK_AT_STORE).values()
            if (row.get("loan_meta") or {}).get("source_ring") == "bookstore"
            and (row.get("loan_meta") or {}).get("neighborhood_item_id") == book_id
            and (row.get("loan_meta") or {}).get("loan_status") == "borrowed"
        ]
        self.assertEqual(len(mirrors), 1, mirrors)
        mirror = mirrors[0]
        self.assertEqual(mirror["object_id"], f"nb_bookstore_{book_id}")
        self.assertTrue(mirror["carried_on_journey"])
        self.assertEqual(mirror["effective_place_id"], "bookstore")
        self.assertTrue(mirror["loan_meta"]["ownership_preserved"])

        # The reservation-driven offer is gone, and so is the pre-pickup chance.
        self.assertIsNone(
            self.find_ref(self.collect(T_BACK_AT_STORE), f"v08_matter:borrow_loan:{book_id}")
        )

        # Replaying the same decision is a cached replay, not a second loan.
        replay = self.take(
            at_store, f"v08_matter:borrow_loan:{book_id}",
            decision_id="pickup:borrow", now_iso=T_BACK_AT_STORE,
        )
        self.assertTrue(replay.get("already_applied"), replay)
        self.assertEqual(self.books(T_BACK_AT_STORE)[book_id]["status"], "borrowed")
        mirrors_again = [
            row for row in self.matter_objects(T_BACK_AT_STORE).values()
            if (row.get("loan_meta") or {}).get("neighborhood_item_id") == book_id
            and (row.get("loan_meta") or {}).get("loan_status") == "borrowed"
        ]
        self.assertEqual(len(mirrors_again), 1)

    # -- 2. not picking it up: expiry releases, never renews or penalises ---
    def test_expired_hold_is_released_without_renewal_or_penalty(self) -> None:
        self.init_neighborhood()
        book_id, _title = self.first_available_book(T0)
        self.walk("bookstore", T0, T_AT_STORE)
        self.reserve_at_counter(book_id, now_iso=T_RESERVE, hold_hours=1)  # expires 11:41
        self.walk("home", T_LEAVE, T_HOME)

        expiry = self.books(T_RESERVE)[book_id]["reservation_expires_at"]
        self.assertIsNotNone(expiry)
        shopkeeper_before = list(
            self.projection(T_HOME)["public_life"]["bookstore"].get("shopkeeper_life", {})
            .get("remembered_interactions", [])
        )

        # Before the deadline the chance exists and is optional; she may simply
        # choose nothing.  Collection is zero-write: the saved row does not move.
        state_path = self.root / "world" / "v04_neighborhood_state.json"
        before_bytes = state_path.read_bytes()
        offered = self.collect(T_BEFORE_DUE)
        go_ref = self.find_ref(offered, "v04_journey_go:bookstore")
        self.assertIsNotNone(go_ref)
        go_desc = next(d for d in offered["descriptors"].values() if d["source_ref"] == go_ref)
        self.assertTrue(go_desc.get("optional", True))
        self.assertEqual(state_path.read_bytes(), before_bytes, "collect must not write")
        self.assertEqual(self.books(T_BEFORE_DUE)[book_id]["status"], "reserved")

        # After the agreed time: no pick-up chance, no auto-extension.  The row
        # is back on the shelf, the old expiry is kept only as a fact.
        self.assertIsNone(self.find_ref(self.collect("2026-11-20T11:50:00+08:00"),
                                        "v04_journey_go:bookstore"))
        late = self.books("2026-11-20T11:50:00+08:00")[book_id]
        self.assertEqual(late["status"], "available")
        self.assertEqual(late["holder"], "bookstore")
        self.assertIsNone(late["reserved_by"])
        self.assertIsNone(late["reservation_expires_at"])
        self.assertEqual(late["last_expired_reservation_at"], expiry)
        self.assertFalse(late["ownership_transferred"])
        self.assertFalse(late["paid"])

        # Missing the window is not a relationship event: the shopkeeper's
        # remembered interactions are unchanged and no penalty score appears.
        shopkeeper_after = list(
            self.projection("2026-11-20T11:50:00+08:00")["public_life"]["bookstore"]
            .get("shopkeeper_life", {}).get("remembered_interactions", [])
        )
        self.assertEqual(shopkeeper_after, shopkeeper_before)
        self.assertNotIn("affection_penalty", late)
        self.assertNotIn("relationship_score", late)

    # -- 3. before opening the counter cannot hand it over ------------------
    def test_closed_store_cannot_hand_over_the_reserved_book(self) -> None:
        self.init_neighborhood(T_EVENING_WALK)
        book_id, _title = self.first_available_book(T_EVENING_WALK)
        self.walk("bookstore", T_EVENING_WALK, T_EVENING_STORE)
        self.reserve_at_counter(book_id, now_iso=T_EVENING_STORE, hold_hours=3)  # 21:30
        self.walk("home", "2026-11-20T18:35:00+08:00", "2026-11-20T18:50:00+08:00")

        # At 20:00 the agreed time is still ahead, but the shop is shut: no
        # pick-up chance is offered and the owner refuses by name.
        closed = self.collect(T_CLOSED)
        self.assertIsNone(self.find_ref(closed, "v04_journey_go:bookstore"))
        self.assertIsNone(self.find_ref(closed, f"v08_matter:borrow_loan:{book_id}"))
        code, refused = mutate_v04_neighborhood_view(
            self.root,
            {"action": "bookstore_service", "service": "borrow_book", "book_id": book_id},
            actor_side="subject",
            now_iso=T_CLOSED,
        )
        self.assertEqual(code, 409, refused)
        self.assertEqual(refused["reason_code"], "BOOKSTORE_CLOSED")
        self.assertEqual(self.books(T_CLOSED)[book_id]["status"], "reserved")

        # Past the deadline it is released like any other hold -- no renewal.
        late = self.books(T_PAST_CLOSE)[book_id]
        self.assertEqual(late["status"], "available")
        self.assertEqual(late["last_expired_reservation_at"],
                         self.books(T_EVENING_STORE)[book_id]["reservation_expires_at"])


if __name__ == "__main__":
    unittest.main()
