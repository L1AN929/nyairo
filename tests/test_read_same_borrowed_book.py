#!/usr/bin/env python3
"""Ch.42 §三 / Ch.23: the book she really borrowed is the book she really reads.

One isolated instance walks the real product chain with the shipped bookstore:

* she actually goes out, borrows one real book at the open counter, carries the
  single ``nb_bookstore_<book_id>`` copy home and lays it down;
* the readable capability bound to that copy comes from the book row's own
  authorized source -- its title plus the one real ``sample_excerpt``.  The row
  has no full text and no second page, so neither the binding nor the receipt
  invents one;
* opening it a second time is the same physical copy at the same real page,
  not a fresh notebook standing in for the borrowed one;
* after a real return the copy leaves custody: paging the same id from home is
  refused, while the one excerpt she already read stays as a fact -- with no
  claim of finishing the whole book, liking it or rating it.

Run (WSL)::

    /root/nya-venv/bin/python -B -m unittest tests.test_read_same_borrowed_book -v
"""

from __future__ import annotations

import json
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

from components.phone.v04_neighborhood_view import (  # noqa: E402
    mutate_v04_neighborhood_view,
)
from components.world.scripts import v04_neighborhood_living as v04  # noqa: E402
from components.world.scripts import v08_universal_matter as matter  # noqa: E402

T0 = "2026-11-20T10:30:00+08:00"
T_AT_STORE = "2026-11-20T10:43:00+08:00"
T_BORROW = "2026-11-20T10:44:00+08:00"
T_LEAVE = "2026-11-20T10:48:00+08:00"
T_HOME = "2026-11-20T11:02:00+08:00"
T_PLACED = "2026-11-20T11:03:00+08:00"
T_READ_1 = "2026-11-20T11:05:00+08:00"
T_READ_2 = "2026-11-20T11:06:00+08:00"
T_GO_BACK = "2026-11-20T11:10:00+08:00"
T_BACK_AT_STORE = "2026-11-20T11:24:00+08:00"
T_RETURN = "2026-11-20T11:25:00+08:00"
T_HOME_AGAIN = "2026-11-20T11:44:00+08:00"
T_REMOTE_TRY = "2026-11-20T11:45:00+08:00"


class ReadSameBorrowedBookTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="read-borrowed-book-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "phone").mkdir()
        (self.root / "world").mkdir()

    # -- real product entry points -----------------------------------------
    def init_neighborhood(self, now_iso: str = T0) -> None:
        code, body = mutate_v04_neighborhood_view(
            self.root,
            {"action": "set_local_weather", "weather": "clear", "airflow": "medium"},
            actor_side="partner",
            now_iso=now_iso,
        )
        self.assertEqual(code, 200, body)

    def walk(self, target: str, depart_iso: str, arrive_iso: str, *, carry=None) -> None:
        payload: dict = {"action": "start_journey", "target_place": target}
        if carry:
            payload["carry_item_ids"] = list(carry)
        code, body = mutate_v04_neighborhood_view(
            self.root, payload, actor_side="subject", now_iso=depart_iso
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

    def act(self, steps: list[dict], *, intent: str, now_iso: str) -> dict:
        return matter.compose_open_act(
            self.root, {"intent_cn": intent, "steps": steps}, now_iso=now_iso
        )

    # -- owner reads (always re-read from disk, never from a receipt) ------
    def projection(self, now_iso: str) -> dict:
        return v04.project_v04_neighborhood(
            self.root, has_subject_capability=True, now_iso=now_iso
        )["data"]

    def journey(self, now_iso: str) -> dict:
        return self.projection(now_iso)["journey"]

    def first_available_book(self, now_iso: str) -> str:
        books = self.projection(now_iso)["public_life"]["bookstore"]["books_by_id"]
        for bid in sorted(books):
            if books[bid]["status"] == "available":
                return bid
        self.fail("the starter bookstore has no available book")

    def real_source(self, book_id: str) -> dict:
        """The book row's own persisted source, read straight from the v0.4 file."""

        path = self.root / "world" / "v04_neighborhood_state.json"
        row = json.loads(path.read_text(encoding="utf-8"))[
            "public_life"
        ]["bookstore"]["books"][book_id]
        return row

    def raw_object(self, object_id: str) -> dict:
        return dict(
            matter._read_state_zero_write(self.root)["matter_objects"][object_id]
        )

    def active_objects(self, now_iso: str) -> dict:
        space = matter.read_matter_space_view(self.root, now_iso=now_iso)
        return {row["object_id"]: row for row in space["objects"]}

    def readable_capability(self, raw: dict) -> dict:
        caps = raw.get("use_profile", {}).get("capabilities") or []
        readable = [cap for cap in caps if cap.get("kind") == "readable"]
        self.assertEqual(len(readable), 1, caps)
        return readable[0]

    # -- the chain ---------------------------------------------------------
    def test_same_borrowed_copy_is_read_twice_then_cannot_be_read_after_return(self) -> None:
        self.init_neighborhood()
        book_id = self.first_available_book(T0)

        # She really walks to the open counter and borrows one book.
        self.walk("bookstore", T0, T_AT_STORE)
        borrow = self.act(
            [{
                "op": "BORROW_NEIGHBORHOOD_ITEM",
                "source_ring": "bookstore",
                "neighborhood_item_id": book_id,
                "loan_days": 7,
            }],
            intent="在旧书店借一册手工志",
            now_iso=T_BORROW,
        )
        step = borrow["step_results"][0]
        object_id = step["object_id"]
        self.assertEqual(object_id, f"nb_bookstore_{book_id}")
        self.assertTrue(step["reading_available"], step)

        # The binding is the book row's own source: the title plus exactly its
        # one real excerpt.  Nothing was copied from a second notebook.
        source = self.real_source(book_id)
        excerpt = source["sample_excerpt"].strip()
        raw = self.raw_object(object_id)
        cap = self.readable_capability(raw)
        self.assertEqual(cap["pages"], [excerpt], "only the row's real excerpt")
        self.assertEqual(cap["allowed_actors"], ["subject"])
        self.assertEqual(cap["default_step_pages"], 1)
        self.assertIn(source["title"], cap["label_cn"])
        self.assertEqual(raw["loan_meta"]["neighborhood_item_id"], book_id)
        self.assertTrue(raw["loan_meta"]["ownership_preserved"])
        self.assertIsNone(raw.get("book_rating"))
        self.assertIsNone(raw.get("liked"))

        # Exactly one physical copy already has this text bound to it.
        readers = [
            oid for oid, row in matter._read_state_zero_write(self.root)["matter_objects"].items()
            if row.get("use_profile")
            and any(
                str(c.get("capability_id")) == str(cap["capability_id"])
                and excerpt in (c.get("pages") or [])
                for c in row["use_profile"].get("capabilities") or []
            )
        ]
        self.assertEqual(readers, [object_id])

        # She carries that copy home and lays it down as a real act.
        self.walk("home", T_LEAVE, T_HOME, carry=[object_id])
        placed = self.act(
            [{"op": "PLACE_OR_MOVE", "object_id": object_id, "target_parent_id": "home_staging_corner"}],
            intent="把借来的书放在暂放角",
            now_iso=T_PLACED,
        )
        self.assertEqual(placed["status"], "applied", placed)

        # Before reading, the ordinary daily surface already offers this copy.
        offered = matter.scan_matter_opportunities_zero_write(self.root, now_iso=T_PLACED)
        reading = [
            c for c in offered
            if c.get("target_ref") == f"v08_matter:use:{object_id}:{cap['capability_id']}"
        ]
        self.assertEqual(len(reading), 1, offered)

        # Ordinary life: she opens it and reads the one real excerpt page.
        first = self.act(
            [{"op": "USE_OBJECT", "object_id": object_id, "capability_id": cap["capability_id"]}],
            intent="翻开借来的书看一小段",
            now_iso=T_READ_1,
        )
        first_step = first["step_results"][0]
        self.assertEqual(first_step["page_content_cn"], excerpt)
        self.assertEqual(first_step["current_page"], 1)
        self.assertEqual(first_step["total_pages"], 1)
        self.assertEqual(first_step["reading_scope"], "sample_excerpt")
        self.assertFalse(first_step["full_text_available"])
        self.assertFalse(first_step["book_complete_claimed"])
        for forbidden in ("book_rating", "liked", "book_finished"):
            self.assertNotIn(forbidden, first_step)

        # Second open: the same copy, the same real page -- not a stand-in book.
        second = self.act(
            [{
                "op": "USE_OBJECT",
                "object_id": object_id,
                "capability_id": cap["capability_id"],
                "page": 1,
            }],
            intent="再翻回刚才那一页",
            now_iso=T_READ_2,
        )
        second_step = second["step_results"][0]
        self.assertEqual(second_step["object_id"], object_id)
        self.assertEqual(second_step["page_content_cn"], excerpt)
        self.assertEqual(second_step["previous_page"], 1)
        self.assertEqual(second_step["current_page"], 1)
        persisted = self.raw_object(object_id)["use_state"]["by_capability"][cap["capability_id"]]
        self.assertEqual(persisted["current_page"], 1)
        self.assertEqual(persisted["last_read_page_content_cn"], excerpt)
        self.assertEqual(persisted["use_count"], 2)

        # The excerpt is public source text, never a private note; the partner
        # view carries no page bodies and partner may not page this copy.
        partner_space = matter.read_matter_space_view(
            self.root, actor_side="partner", now_iso=T_READ_2
        )
        partner_row = next(r for r in partner_space["objects"] if r["object_id"] == object_id)
        for proj_cap in partner_row["use_profile"]["capabilities"]:
            self.assertNotIn("pages", proj_cap)
        with self.assertRaises(matter.V08MatterError) as partner_ctx:
            matter.partner_use_shared_object(
                self.root,
                {"object_id": object_id, "capability_id": cap["capability_id"]},
                now_iso=T_READ_2,
            )
        self.assertEqual(partner_ctx.exception.reason_code, "FORBIDDEN_ACTOR_SIDE")

        # Take it back for real: carry it out, hand it over at the shop.
        self.walk("bookstore", T_GO_BACK, T_BACK_AT_STORE, carry=[object_id])
        returned = self.act(
            [{"op": "RETURN_BORROWED_ITEM", "object_id": object_id}],
            intent="把书交还旧书店",
            now_iso=T_RETURN,
        )
        back = returned["step_results"][0]
        self.assertEqual(back["loan_status"], "returned_received", back)
        self.assertTrue(back["returned_out"])
        self.assertNotIn(object_id, self.active_objects(T_RETURN))

        # After a real hand-over it is no longer in hand: even back home the
        # same id cannot be paged.  The one excerpt she did read stays a fact.
        self.walk("home", "2026-11-20T11:27:00+08:00", T_HOME_AGAIN)
        with self.assertRaises(matter.V08MatterError) as remote_ctx:
            self.act(
                [{"op": "USE_OBJECT", "object_id": object_id, "capability_id": cap["capability_id"]}],
                intent="在家再翻那本书",
                now_iso=T_REMOTE_TRY,
            )
        self.assertEqual(remote_ctx.exception.reason_code, "OBJECT_NOT_FOUND")

        raw_after = self.raw_object(object_id)
        self.assertTrue(raw_after["returned_out"])
        self.assertEqual(raw_after["loan_meta"]["loan_status"], "returned_received")
        kept = raw_after["use_state"]["by_capability"][cap["capability_id"]]
        self.assertEqual(kept["current_page"], 1)
        self.assertEqual(kept["last_read_page_content_cn"], excerpt)
        self.assertNotIn("book_finished", raw_after)
        self.assertNotIn("book_rating", raw_after)
        self.assertNotIn("liked", raw_after)


if __name__ == "__main__":
    unittest.main()
