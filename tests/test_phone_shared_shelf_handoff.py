#!/usr/bin/env python3
"""v0.4 Ch.42: the phone's shared-shelf borrow/return is one real hand-over.

``mutate_v04_neighborhood_view``'s ``shared_shelf_loan`` used to rewrite the
shelf ledger from wherever the caller stood -- a "borrow" from the armchair, a
"return" from the desk, and no custody record to contradict either.  On an
instance that owns the v0.8 matter space the command now runs through the very
same authority the daily chain and ``compose_open_act`` use, so this suite walks
exactly what a person can see:

* from home nothing is borrowed and nothing is returned (named 409, zero writes);
* standing at the street corner she borrows with an empty hand or into a
  container she really carried out -- naming the bag left at home is a refusal,
  never a teleport of the bag;
* the loan is one identity from both sides: the v0.4 lender row and the single
  ``nb_shared_shelf_*`` home object agree on who holds it and when it is due,
  and the life side's own scan offers the same loan back;
* the borrowed thing is really used at home (an existing ``PLACE_OR_MOVE`` +
  ``SPLIT_MATERIAL`` pair, named by the ruler that was borrowed), and the return
  then needs the shelf and the thing on her;
* the reverse direction holds too: borrowed through the matter act, handed back
  through the phone, both books move together;
* a legacy loan that predates the custody mirror is not swallowed and not stuck:
  it closes for real at the shelf, idempotently, and the next borrow is normal.

Both entries run on one data root: the phone read/write surface
(``mutate_v04_neighborhood_view`` / ``read_v04_neighborhood_view``) and the
existing physical production entry (``v08_universal_matter.compose_open_act`` /
``read_matter_space_view``).  ``llm_calls`` stay 0 throughout.

Run (WSL)::

    PYTHONDONTWRITEBYTECODE=1 /root/nya-venv/bin/python -B -m unittest \\
        tests.test_phone_shared_shelf_handoff -v
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from datetime import datetime, timedelta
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

from components.phone.v04_neighborhood_view import (  # noqa: E402
    mutate_v04_neighborhood_view,
    read_v04_neighborhood_view,
)
from components.world.scripts import v04_neighborhood_living as v04  # noqa: E402
from components.world.scripts import v08_universal_matter as matter  # noqa: E402

ITEM = "paper_ruler"
MIRROR = "nb_shared_shelf_paper_ruler"
SHELF = "street_corner"
START = "2026-11-16T09:00:00+08:00"


class PhoneSharedShelfHandoffTest(unittest.TestCase):
    """One isolated character, one data root, both production entries."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="phone-shelf-handoff-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "phone").mkdir()
        (self.root / "world").mkdir()
        self._clock = datetime.fromisoformat(START)

    # -- clocks & walks ---------------------------------------------------

    def minutes(self, count: int = 10) -> str:
        self._clock = self._clock + timedelta(minutes=count)
        return self._clock.isoformat(timespec="seconds")

    def walk(self, target: str, *, carry: list[str] | None = None) -> None:
        """A real walk through the product command, then the real arrival."""

        payload: dict = {"action": "start_journey", "target_place": target}
        if carry is not None:
            payload["carry_item_ids"] = list(carry)
        code, body = mutate_v04_neighborhood_view(
            self.root, payload, actor_side="subject", now_iso=self.minutes()
        )
        self.assertEqual(code, 200, body)
        code, body = mutate_v04_neighborhood_view(
            self.root,
            {"action": "advance_or_turnback_journey", "operation": "advance"},
            actor_side="subject",
            now_iso=self.minutes(20),
        )
        self.assertEqual(code, 200, body)
        self.assertEqual(self.journey()["current_place_id"], target)

    # -- owner reads (each read is a fresh projection) --------------------

    def shelf_row(self) -> dict:
        return v04.project_v04_neighborhood(
            self.root, has_subject_capability=True, now_iso=self._clock.isoformat(timespec="seconds")
        )["data"]["public_life"]["shared_shelf"]["items_by_id"][ITEM]

    def journey(self) -> dict:
        return v04.project_v04_neighborhood(
            self.root, has_subject_capability=True, now_iso=self._clock.isoformat(timespec="seconds")
        )["data"]["journey"]

    def revision(self) -> int:
        return v04.project_v04_neighborhood(
            self.root, has_subject_capability=True, now_iso=self._clock.isoformat(timespec="seconds")
        )["revision"]

    def objects(self) -> dict[str, dict]:
        space = matter.read_matter_space_view(
            self.root, now_iso=self._clock.isoformat(timespec="seconds")
        )
        return {row["object_id"]: row for row in space["objects"]}

    def loan_objects(self) -> dict[str, dict]:
        return {oid: obj for oid, obj in self.objects().items() if oid.startswith("nb_shared_shelf_")}

    def ledger_snapshot(self) -> dict[str, tuple[int, bytes]]:
        out: dict[str, tuple[int, bytes]] = {}
        for rel in (("world", "v04_neighborhood_state.json"), ("world", "v08_matter_space.json")):
            path = self.root.joinpath(*rel)
            if path.is_file():
                out["/".join(rel)] = (path.stat().st_mtime_ns, path.read_bytes())
        return out

    # -- raw setup through the two real entries ---------------------------

    def start_day(self) -> None:
        code, body = mutate_v04_neighborhood_view(
            self.root,
            {"action": "set_local_weather", "weather": "clear"},
            actor_side="partner",
            now_iso=self.minutes(0),
        )
        self.assertEqual(code, 200, body)

    def materialise_space(self) -> None:
        """One real act materialises the v0.8 custody ledger for this root."""

        receipt = matter.compose_open_act(
            self.root,
            {
                "intent_cn": "挪开画笔，桌上放一叠裁纸草稿，出门前把包背上",
                "steps": [
                    {"op": "PLACE_OR_MOVE", "object_id": "pen_01", "target_parent_id": "home_staging_corner"},
                    {"op": "PLACE_OR_MOVE", "object_id": "pen_02", "target_parent_id": "home_staging_corner"},
                    {
                        "op": "INTRODUCE_ITEM",
                        "object_id": "paper_stock_01",
                        "label_cn": "一叠裁纸草稿",
                        "item_kind": "paper",
                        "paper_like": True,
                        "material_units": 2,
                        "target_parent_id": "home_desk",
                    },
                    {
                        "op": "PACK_FOR_OUTING",
                        "carrier_id": "canvas_bag",
                        "item_ids": ["sketch_sheet_01"],
                    },
                ],
            },
            actor_side="subject",
            now_iso=self.minutes(0),
        )
        self.assertEqual(receipt["status"], "applied", receipt)

    def borrow(self, **extra) -> tuple[int, dict]:
        payload: dict = {"action": "shared_shelf_loan", "item_id": ITEM, "operation": "borrow"}
        payload.update(extra)
        return mutate_v04_neighborhood_view(
            self.root, payload, actor_side="subject", now_iso=self.minutes()
        )

    def give_back(self, **extra) -> tuple[int, dict]:
        payload: dict = {"action": "shared_shelf_loan", "item_id": ITEM, "operation": "return"}
        payload.update(extra)
        return mutate_v04_neighborhood_view(
            self.root, payload, actor_side="subject", now_iso=self.minutes()
        )

    # -- 1. nowhere but the shelf -----------------------------------------

    def test_01_phone_borrow_from_home_is_a_named_refusal_with_zero_writes(self) -> None:
        self.start_day()
        self.materialise_space()
        before = self.ledger_snapshot()
        revision = self.revision()

        code, body = self.borrow(operation_key="home-borrow")
        self.assertEqual(code, 409, body)
        self.assertEqual(body["reason_code"], "NOT_AT_LENDER")
        self.assertEqual(body["subject_place_id"], "home")
        self.assertEqual(body["required_place_ids"], [SHELF])

        # Nothing moved: same shelf row, same revision, same bytes, no mirror.
        self.assertEqual(self.revision(), revision)
        self.assertEqual(self.ledger_snapshot(), before)
        self.assertEqual(self.shelf_row()["status"], "on_shelf")
        self.assertEqual(self.shelf_row()["holder"], "shared_shelf")
        self.assertEqual(self.loan_objects(), {})

    # -- 2. the hand-over itself ------------------------------------------

    def test_02_at_the_shelf_it_lands_in_a_carrier_she_really_carried_out(self) -> None:
        self.start_day()
        self.materialise_space()
        self.walk(SHELF)  # without the bag she packed at home

        before = self.ledger_snapshot()
        code, body = self.borrow(carrier_item_id="canvas_bag", operation_key="bag-left-home")
        self.assertEqual(code, 409, body)
        self.assertEqual(body["reason_code"], "CARRIER_NOT_WITH_SUBJECT")
        self.assertEqual(self.ledger_snapshot(), before)
        self.assertEqual(self.loan_objects(), {})

        # Fetch the real bag and walk out with it: the hand-over is now honest.
        self.walk("home")
        self.walk(SHELF, carry=["canvas_bag"])
        code, body = self.borrow(carrier_item_id="canvas_bag", loan_hours=2, operation_key="bag-borrow")
        self.assertEqual(code, 200, body)
        self.assertEqual(body["status"], "applied")
        self.assertEqual(body["command_status"], "APPLIED")
        self.assertEqual(body["result"]["operation"], "borrow")
        self.assertEqual(body["result"]["item_id"], ITEM)
        self.assertEqual(body["result"]["holder"], "subject")
        self.assertFalse(body["result"]["affection_score_coupled"])

        # Exactly one identity, carried in her own bag, and the two books agree.
        loans = self.loan_objects()
        self.assertEqual(sorted(loans), [MIRROR])
        shelf_row = self.shelf_row()
        mirror = loans[MIRROR]
        self.assertEqual(mirror["parent_id"], "canvas_bag")
        self.assertTrue(mirror["carried_on_journey"])
        self.assertEqual(mirror["effective_place_id"], SHELF)
        self.assertEqual(mirror["loan_meta"]["neighborhood_item_id"], ITEM)
        self.assertEqual(mirror["loan_meta"]["loan_status"], "borrowed")
        self.assertEqual(mirror["loan_meta"]["due_at"], shelf_row["due_at"])
        self.assertEqual(shelf_row["status"], "borrowed")
        self.assertEqual(shelf_row["holder"], "subject")
        self.assertEqual(mirror["label_cn"], shelf_row["name"])

        # The phone read entry tells the same story.
        code, read_body = read_v04_neighborhood_view(
            self.root, has_subject_capability=True, now_iso=self._clock.isoformat(timespec="seconds")
        )
        self.assertEqual(code, 200, read_body)
        self.assertEqual(read_body["shared_shelf"]["items_by_id"][ITEM]["status"], "borrowed")
        self.assertEqual(read_body["shared_shelf"]["items_by_id"][ITEM]["holder"], "subject")

        # And the life side really sees this loan: its own due cue names the object.
        cues = matter.scan_matter_opportunities_zero_write(
            self.root, now_iso=self._clock.isoformat(timespec="seconds")
        )
        self.assertEqual(
            [c["target_ref"] for c in cues if c["target_ref"] == f"v08_matter:return_loan:{MIRROR}"],
            [f"v08_matter:return_loan:{MIRROR}"],
        )

        # A second borrow cannot make a second thing of it.
        code, body = self.borrow(operation_key="second-borrow")
        self.assertEqual(code, 409, body)
        self.assertIn(body["reason_code"], ("ITEM_ALREADY_BORROWED", "INVALID_TARGET"))
        self.assertEqual(sorted(self.loan_objects()), [MIRROR])

    # -- 3. use it at home, then hand it back -----------------------------

    def test_03_use_at_home_then_return_needs_the_shelf_and_the_thing_on_her(self) -> None:
        self.start_day()
        self.materialise_space()
        self.walk(SHELF, carry=["canvas_bag"])
        code, body = self.borrow(carrier_item_id="canvas_bag", loan_hours=2, operation_key="borrow-day")
        self.assertEqual(code, 200, body)

        # Mid-walk nothing goes back on the shelf.
        code, body = mutate_v04_neighborhood_view(
            self.root,
            {"action": "start_journey", "target_place": "home", "carry_item_ids": [ITEM]},
            actor_side="subject",
            now_iso=self.minutes(),
        )
        self.assertEqual(code, 200, body)
        self.assertEqual(self.journey()["state"], "in_transit")
        before = self.ledger_snapshot()
        code, body = self.give_back()
        self.assertEqual(code, 409, body)
        self.assertEqual(body["reason_code"], "NOT_AT_LENDER")
        self.assertTrue(body["in_transit"])
        self.assertEqual(self.ledger_snapshot(), before)
        self.assertEqual(self.shelf_row()["status"], "borrowed")

        code, body = mutate_v04_neighborhood_view(
            self.root,
            {"action": "advance_or_turnback_journey", "operation": "advance"},
            actor_side="subject",
            now_iso=self.minutes(20),
        )
        self.assertEqual(code, 200, body)
        self.assertEqual(self.journey()["current_place_id"], "home")

        # Really use it: the borrowed ruler leaves the bag for the desk and cuts.
        used = matter.compose_open_act(
            self.root,
            {
                "intent_cn": "把借来的尺子放到桌上，裁下一小块纸",
                "steps": [
                    {"op": "PLACE_OR_MOVE", "object_id": MIRROR, "target_parent_id": "home_desk"},
                    {
                        "op": "SPLIT_MATERIAL",
                        "object_id": "paper_stock_01",
                        "take_units": 1,
                        "output_label_cn": "裁下的一小块纸料",
                        "helper_object_id": MIRROR,
                    },
                ],
            },
            actor_side="subject",
            now_iso=self.minutes(),
        )
        self.assertEqual(used["status"], "applied", used)
        cut = used["step_results"][1]
        self.assertEqual(cut["helper_object_id"], MIRROR)
        self.assertEqual(cut["cut_with_label_cn"], self.shelf_row()["name"])
        self.assertEqual(self.loan_objects()[MIRROR]["material_units"], 1)  # the tool is untouched

        # At home with the thing on the desk, a return is still a lie.
        before = self.ledger_snapshot()
        code, body = self.give_back()
        self.assertEqual(code, 409, body)
        self.assertEqual(body["reason_code"], "NOT_AT_LENDER")
        self.assertEqual(self.ledger_snapshot(), before)

        # Carry it back to the shelf: the same object changes hands, once.
        self.walk(SHELF, carry=[ITEM, "canvas_bag"])
        code, body = self.give_back(operation_key="return-day")
        self.assertEqual(code, 200, body)
        self.assertEqual(body["status"], "applied")
        self.assertEqual(body["result"]["operation"], "return")
        self.assertEqual(body["result"]["status"], "on_shelf")
        self.assertEqual(self.shelf_row()["status"], "on_shelf")
        self.assertEqual(self.shelf_row()["holder"], "shared_shelf")
        self.assertEqual(self.loan_objects(), {})  # nothing left in home custody
        mirror = matter.read_loan_mirror_zero_write(self.root, item_id=ITEM, live_only=False)
        self.assertIsNotNone(mirror)
        self.assertEqual(mirror["object_id"], MIRROR)
        self.assertTrue(mirror["returned_out"])
        self.assertEqual(mirror["loan_meta"]["loan_status"], "returned_received")

        # Retrying the identical command is a duplicate, not a second return.
        code, body = self.give_back(operation_key="return-day")
        self.assertEqual(code, 200, body)
        self.assertEqual(body["command_status"], "DUPLICATE")
        self.assertTrue(body["already_applied"])
        self.assertEqual(self.shelf_row()["status"], "on_shelf")
        self.assertEqual(self.loan_objects(), {})

    # -- 4. the reverse direction -----------------------------------------

    def test_04_loan_taken_by_the_matter_act_can_be_returned_by_the_phone(self) -> None:
        self.start_day()
        self.materialise_space()
        self.walk(SHELF, carry=["canvas_bag"])
        borrowed = matter.compose_open_act(
            self.root,
            {
                "intent_cn": "在街角共享架把尺子借到手上",
                "steps": [{
                    "op": "BORROW_NEIGHBORHOOD_ITEM",
                    "source_ring": "shared_shelf",
                    "neighborhood_item_id": ITEM,
                    "loan_hours": 2,
                }],
            },
            actor_side="subject",
            now_iso=self.minutes(),
        )
        self.assertEqual(borrowed["status"], "applied", borrowed)
        self.assertEqual(borrowed["step_results"][0]["object_id"], MIRROR)

        self.walk("home", carry=[MIRROR, "canvas_bag"])
        before = self.ledger_snapshot()
        code, body = self.give_back()
        self.assertEqual(code, 409, body)
        self.assertEqual(body["reason_code"], "NOT_AT_LENDER")
        self.assertEqual(self.ledger_snapshot(), before)

        self.walk(SHELF, carry=[MIRROR])
        code, body = self.give_back(operation_key="phone-return-of-act-loan")
        self.assertEqual(code, 200, body)
        self.assertEqual(body["status"], "applied")
        self.assertEqual(self.shelf_row()["status"], "on_shelf")
        self.assertEqual(self.loan_objects(), {})
        self.assertTrue(
            matter.read_loan_mirror_zero_write(self.root, item_id=ITEM, live_only=False)["returned_out"]
        )

    # -- 5. an old save is neither swallowed nor stuck --------------------

    def test_05_legacy_loan_without_mirror_closes_for_real_and_stays_usable(self) -> None:
        # The old save: a loan taken through the phone back when this instance had
        # no matter ledger at all, so no custody mirror was ever written.
        self.start_day()
        code, body = self.borrow(operation_key="legacy-borrow")
        self.assertEqual(code, 200, body)
        self.assertFalse((self.root / "world" / "v08_matter_space.json").is_file())
        self.assertEqual(self.shelf_row()["status"], "borrowed")

        # Life wakes up later and materialises its space; still no mirror.
        self.materialise_space()
        self.assertIsNone(matter.read_loan_mirror_zero_write(self.root, item_id=ITEM, live_only=False))

        before = self.ledger_snapshot()
        code, body = self.give_back(operation_key="legacy-return")
        self.assertEqual(code, 409, body)
        self.assertEqual(body["reason_code"], "NOT_AT_LENDER")
        self.assertEqual(self.ledger_snapshot(), before)
        self.assertEqual(self.shelf_row()["status"], "borrowed")

        self.walk(SHELF)
        code, body = self.give_back(operation_key="legacy-return")
        self.assertEqual(code, 200, body)
        self.assertEqual(body["result"]["operation"], "return")
        self.assertEqual(self.shelf_row()["status"], "on_shelf")
        # A legacy close invents no custody record and swallows nothing.
        self.assertIsNone(matter.read_loan_mirror_zero_write(self.root, item_id=ITEM, live_only=False))

        code, body = self.give_back(operation_key="legacy-return")
        self.assertEqual(code, 200, body)
        self.assertEqual(body["command_status"], "DUPLICATE")

        # Not stuck: the next loan is a normal one, with its mirror.
        code, body = self.borrow(operation_key="post-legacy-borrow")
        self.assertEqual(code, 200, body)
        self.assertEqual(sorted(self.loan_objects()), [MIRROR])
        self.assertEqual(self.shelf_row()["status"], "borrowed")

    # -- 6. refused commands change nothing; a date move stays remote ------

    def test_06_revisions_are_honoured_and_an_extension_is_still_remote(self) -> None:
        self.start_day()
        self.materialise_space()
        self.walk(SHELF, carry=["canvas_bag"])

        before = self.ledger_snapshot()
        revision = self.revision()
        code, body = self.borrow(expected_revision=max(revision - 3, 0), operation_key="stale-borrow")
        self.assertEqual(code, 409, body)
        self.assertEqual(body["reason_code"], "REVISION_CONFLICT")
        self.assertEqual(self.revision(), revision)
        self.assertEqual(self.ledger_snapshot(), before)
        self.assertEqual(self.loan_objects(), {})

        # An unknown item is the ledger's own named refusal, still zero-write.
        before = self.ledger_snapshot()
        code, body = mutate_v04_neighborhood_view(
            self.root,
            {"action": "shared_shelf_loan", "item_id": "no_such_tool", "operation": "borrow"},
            actor_side="subject",
            now_iso=self.minutes(),
        )
        self.assertEqual(code, 404, body)
        self.assertEqual(body["reason_code"], "SHARED_ITEM_NOT_FOUND")
        self.assertEqual(self.ledger_snapshot(), before)

        code, body = self.borrow(expected_revision=self.revision(), operation_key="fresh-borrow")
        self.assertEqual(code, 200, body)
        self.assertEqual(body["status"], "applied")

        # Borrowing the same thing again under a new key is a refusal, not a copy.
        before = self.ledger_snapshot()
        code, body = self.borrow(operation_key="again")
        self.assertEqual(code, 409, body)
        self.assertIn(body["reason_code"], ("ITEM_ALREADY_BORROWED", "INVALID_TARGET"))
        self.assertEqual(self.ledger_snapshot(), before)
        self.assertEqual(sorted(self.loan_objects()), [MIRROR])

        # Asking for more time is a non-physical negotiation: it stays remote,
        # keeps the deadline and custody untouched until an explicit lender answer.
        self.walk("home")
        code, body = mutate_v04_neighborhood_view(
            self.root,
            {
                "action": "shared_shelf_loan",
                "item_id": ITEM,
                "operation": "request_extension",
                "extra_hours": 24,
                "reason": "还想再裁一会儿",
            },
            actor_side="subject",
            now_iso=self.minutes(),
        )
        self.assertEqual(code, 200, body)
        self.assertEqual(body["result"]["operation"], "request_extension")
        self.assertEqual(body["result"]["extension_count"], 0)
        self.assertEqual(body["result"]["extension_status"], "pending")
        self.assertEqual(body["result"]["affection_penalty"], 0)
        self.assertFalse(body["result"]["affection_score_coupled"])
        row = self.shelf_row()
        self.assertEqual(row["status"], "borrowed")
        self.assertEqual(row["holder"], "subject")
        self.assertEqual(row["extension_count"], 0)
        self.assertEqual(row["extension_request"]["state"], "pending")

    # -- 7. empty-handed is a real state too -------------------------------

    def test_07_with_no_bag_made_the_phone_borrow_is_carried_in_hand(self) -> None:
        self.start_day()
        # A space with no outing carrier ever made: nothing to pack the loan into.
        receipt = matter.compose_open_act(
            self.root,
            {
                "intent_cn": "把画笔挪到暂放角",
                "steps": [
                    {"op": "PLACE_OR_MOVE", "object_id": "pen_01", "target_parent_id": "home_staging_corner"},
                    {"op": "PLACE_OR_MOVE", "object_id": "pen_02", "target_parent_id": "home_staging_corner"},
                ],
            },
            actor_side="subject",
            now_iso=self.minutes(0),
        )
        self.assertEqual(receipt["status"], "applied", receipt)
        self.walk(SHELF)

        code, body = self.borrow(loan_hours=2, operation_key="hand-borrow")
        self.assertEqual(code, 200, body)
        self.assertEqual(body["result"]["holder"], "subject")
        loans = self.loan_objects()
        self.assertEqual(sorted(loans), [MIRROR])
        mirror = loans[MIRROR]
        self.assertEqual(mirror["parent_id"], SHELF)  # handed over at the spot, in hand
        self.assertTrue(mirror["carried_on_journey"])
        self.assertEqual(mirror["loan_meta"]["loan_status"], "borrowed")
        self.assertIn(ITEM, self.journey()["carried_item_ids"])
        self.assertEqual(self.shelf_row()["status"], "borrowed")


if __name__ == "__main__":
    unittest.main()
