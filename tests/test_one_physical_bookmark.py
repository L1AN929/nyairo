#!/usr/bin/env python3
"""0.2 Ch.70/146/377/615 + 0.3 Ch.25: one real bookmark, one real book.

The physical marker is not a second library or a shadow page index.  It is the
very object she picked up (a market leaf bookmark or any other thin paper
thing), tucked between the pages of a book she has really borrowed and opened.
The page mark is the object's own ``tucked_in`` posture plus an ``anchor_page``;
the reading breakpoint stays in the book's own ``use_state``.

What this suite proves on one temporary instance:

* a market leaf bookmark is really bought at the open street-corner stall and
  carried home; two real bookstore books are borrowed on the same trip;
* after reading the book, tucking the bookmark with no page argument records
  exactly the page she has reached -- no page is invented;
* the next day, re-opening that book with a plain ``USE_OBJECT`` returns to the
  marked page and the same excerpt (``sample_excerpt``, not the full book);
* taking the marker out only moves the physical object: the reading breakpoint
  and the last-read text stay;
* the same marker can be moved to a second book (never in two at once), and a
  returned book or a marker shut inside a closed carrier cannot be used;
* a differently named ticket works as the marker just the same, and a marker
  ahead of the breakpoint never turns unread pages for her.

Run (WSL)::

    /root/nya-venv/bin/python -B -m unittest tests.test_one_physical_bookmark -v
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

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
from components.phone import outing_places_view as outing_view  # noqa: E402
from components.phone.v04_neighborhood_view import mutate_v04_neighborhood_view  # noqa: E402
from components.world.scripts import v04_neighborhood_living as v04  # noqa: E402
from components.world.scripts import v08_universal_matter as matter  # noqa: E402

TZ8 = timezone(timedelta(hours=8))
ECO_SCHEMA = "v03.ecology.bridge.v1"
BOOKMARK = "pressed_leaf_bookmark"
BOOKMARK_LABEL = "压花叶脉书签"
BOOK_A = "book_botanical_plates"
BOOK_B = "book_paper_joinery"
CAPABILITY_ID = v04.BOOK_READING_CAPABILITY_ID


def _eco_doc() -> dict:
    return {
        "schema": ECO_SCHEMA,
        "schema_version": 1,
        "revision": 0,
        "illness": {
            "phase": "healthy",
            "severity": 0.0,
            "strain_load": 0.0,
            "rest_active": False,
        },
    }


class OnePhysicalBookmarkTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="one-physical-bookmark-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "phone").mkdir()
        (self.root / "world").mkdir()
        (self.root / "phone" / "v03_ecology.json").write_text(
            json.dumps(_eco_doc(), ensure_ascii=False), encoding="utf8"
        )
        self._clock = datetime(2026, 11, 24, 11, 30, tzinfo=TZ8)

    # -- clock / real outings --------------------------------------------
    def minutes(self, count: int = 10) -> str:
        self._clock = self._clock + timedelta(minutes=count)
        return self._clock.isoformat(timespec="seconds")

    @property
    def now(self) -> str:
        return self._clock.isoformat(timespec="seconds")

    def start_day(self) -> None:
        code, body = mutate_v04_neighborhood_view(
            self.root,
            {"action": "set_local_weather", "weather": "clear"},
            actor_side="partner",
            now_iso=self.minutes(0),
        )
        self.assertEqual(code, 200, body)

    def materialise_space(self) -> None:
        receipt = matter.compose_open_act(
            self.root,
            {
                "intent_cn": "收拾桌面，出门前把包背上",
                "steps": [
                    {"op": "PLACE_OR_MOVE", "object_id": "pen_01", "target_parent_id": "home_staging_corner"},
                    {"op": "PLACE_OR_MOVE", "object_id": "pen_02", "target_parent_id": "home_staging_corner"},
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

    def walk(self, target: str, *, carry: list[str] | None = None) -> None:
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

    def act(self, steps: list[dict], *, intent: str, now_iso: str | None = None) -> dict:
        receipt = matter.compose_open_act(
            self.root,
            {"intent_cn": intent, "steps": steps},
            actor_side="subject",
            now_iso=now_iso or self.minutes(),
        )
        self.assertEqual(receipt["status"], "applied", receipt)
        return receipt

    # -- owner reads -----------------------------------------------------
    def journey(self) -> dict:
        return v04.project_v04_neighborhood(
            self.root, has_subject_capability=True, now_iso=self.now
        )["data"]["journey"]

    def objects(self, now_iso: str | None = None) -> dict[str, dict]:
        space = matter.read_matter_space_view(self.root, now_iso=now_iso or self.now)
        return {row["object_id"]: row for row in space["objects"]}

    def raw(self, object_id: str) -> dict:
        return dict(matter._read_state_zero_write(self.root)["matter_objects"][object_id])

    def raw_book_page(self, object_id: str) -> dict:
        cap = self.raw(object_id)["use_state"]["by_capability"][CAPABILITY_ID]
        return dict(cap)

    def tucked_children(self, book_id: str) -> list[dict]:
        objects = matter._read_state_zero_write(self.root)["matter_objects"]
        out = []
        for oid, row in objects.items():
            if str(row.get("parent_id") or "") != book_id:
                continue
            if str(row.get("placement_relation") or "") != "tucked_in":
                continue
            out.append({"object_id": oid, **dict(row)})
        return out

    # -- market purchase + borrow, all through real entrances -------------
    def note_wish(self) -> str:
        state, _reason = outing_view.read_routes_market_state(self.root)
        state, wish, _changed = outing_view.apply_note_market_wish(
            state,
            stall_code=BOOKMARK,
            memo="挂在摊位上的叶脉书签，想夹进正在读的那一页",
            budget_cap_jpy=600,
            budget_supplied=True,
            shared=False,
            now_iso="2026-11-24T09:00:00+08:00",
        )
        outing_view.write_routes_market_state(self.root, state)
        return str(wish["wish_id"])

    def buy_bookmark(self, wish_id: str) -> str:
        collected = bridge.collect_v02_v03_loop_candidates(self.root, now_iso=self.now)
        source = f"market_wish:{wish_id}"
        event = bridge.v02_v03_round_event_for_selected_candidate(
            collected, source, decision_id="one-bookmark-market"
        )
        self.assertIsInstance(event, dict)
        settled = bridge.settle_v02_v03_round_consequences(
            self.root, event, now_iso=self.now
        )
        self.assertEqual(settled["status"], "APPLIED", settled)
        market = settled["details"]["market_wish"]
        self.assertEqual(market["materialization"], "physical_object", market)
        self.assertEqual(market["handoff_status"], "handed_over")
        self.assertEqual(market["handoff_carrier_id"], "canvas_bag")
        return str(market["materialized_object_id"])

    def borrow_two_books(self) -> tuple[str, str]:
        receipt = self.act(
            [
                {
                    "op": "BORROW_NEIGHBORHOOD_ITEM",
                    "source_ring": "bookstore",
                    "neighborhood_item_id": BOOK_A,
                    "loan_days": 7,
                },
                {
                    "op": "BORROW_NEIGHBORHOOD_ITEM",
                    "source_ring": "bookstore",
                    "neighborhood_item_id": BOOK_B,
                    "loan_days": 7,
                },
            ],
            intent="在旧书店借两册手工志",
        )
        ids = [step["object_id"] for step in receipt["step_results"]]
        self.assertEqual(ids, [f"nb_bookstore_{BOOK_A}", f"nb_bookstore_{BOOK_B}"])
        return ids[0], ids[1]

    def real_excerpt(self, book_id: str) -> str:
        row = json.loads(
            (self.root / "world" / "v04_neighborhood_state.json").read_text(encoding="utf-8")
        )["public_life"]["bookstore"]["books"][book_id]
        return row["sample_excerpt"].strip()

    # ------------------------------------------------------------------
    # 1. the real market bookmark marks the real borrowed book
    # ------------------------------------------------------------------
    def test_01_market_bookmark_marks_borrowed_book_and_is_found_next_day(self) -> None:
        self.start_day()
        self.materialise_space()
        wish_id = self.note_wish()

        # Buy the leaf bookmark in person, then borrow two books at the counter.
        self.walk("street_corner", carry=["canvas_bag"])
        bookmark_id = self.buy_bookmark(wish_id)
        self.assertEqual(self.objects()[bookmark_id]["label_cn"], BOOKMARK_LABEL)
        self.assertEqual(self.objects()[bookmark_id]["parent_id"], "canvas_bag")

        self.walk("bookstore", carry=["canvas_bag"])
        book_a, book_b = self.borrow_two_books()

        # Carry the bag home and lay the real things on the desk.
        self.walk("home", carry=["canvas_bag"])
        self.act(
            [
                {"op": "PLACE_OR_MOVE", "object_id": book_a, "target_parent_id": "home_desk", "placement_relation": "on"},
                {"op": "PLACE_OR_MOVE", "object_id": book_b, "target_parent_id": "home_desk", "placement_relation": "on"},
                {"op": "PLACE_OR_MOVE", "object_id": bookmark_id, "target_parent_id": "home_desk", "placement_relation": "on"},
            ],
            intent="把借来的书和集市书签摊在桌上",
        )

        # She reads the one real excerpt page first.
        first = self.act(
            [{"op": "USE_OBJECT", "object_id": book_a, "capability_id": CAPABILITY_ID}],
            intent="翻开借来的书读一小段",
        )
        first_step = first["step_results"][0]
        excerpt_a = self.real_excerpt(BOOK_A)
        self.assertEqual(first_step["page_content_cn"], excerpt_a)
        self.assertEqual(first_step["current_page"], 1)
        self.assertEqual(first_step["total_pages"], 1)
        self.assertEqual(first_step["reading_scope"], "sample_excerpt")
        self.assertFalse(first_step["full_text_available"])

        # Tuck the market bookmark without naming a page: it lands exactly on
        # the page she has really reached.
        tucked = self.act(
            [{
                "op": "PLACE_OR_MOVE",
                "object_id": bookmark_id,
                "target_parent_id": book_a,
                "placement_relation": "tucked_in",
            }],
            intent="把书签夹进刚读到的那一页",
        )
        tuck_step = tucked["step_results"][0]
        self.assertEqual(tuck_step["placement_relation"], "tucked_in")
        self.assertEqual(tuck_step["anchor_page"], 1)
        self.assertEqual(self.raw(bookmark_id)["parent_id"], book_a)

        # Leave the house and come back; the marker is still in the same book.
        self.walk("street_corner")
        self.walk("home")
        held = self.objects()
        self.assertEqual(held[bookmark_id]["parent_id"], book_a)
        self.assertEqual(held[bookmark_id]["anchor_page"], 1)
        self.assertEqual(held[bookmark_id]["placement_relation"], "tucked_in")

        # Next day: a plain re-open returns to that marked page, not past it.
        self._clock = datetime(2026, 11, 25, 9, 10, tzinfo=TZ8)
        reopened = self.act(
            [{"op": "USE_OBJECT", "object_id": book_a, "capability_id": CAPABILITY_ID}],
            intent="第二天再翻开这本书",
        )
        reopened_step = reopened["step_results"][0]
        self.assertEqual(reopened_step["object_id"], book_a)
        self.assertEqual(reopened_step["page_content_cn"], excerpt_a)
        self.assertEqual(reopened_step["current_page"], 1)
        self.assertEqual(reopened_step["bookmark_page"], 1)
        self.assertEqual(reopened_step["bookmark_object_id"], bookmark_id)
        self.assertEqual(reopened_step["reading_scope"], "sample_excerpt")
        self.assertFalse(reopened_step["full_text_available"])
        self.assertFalse(reopened_step["book_complete_claimed"])

        # Taking it out moves only the physical object: the reading breakpoint
        # and the text she already read stay on the book.
        self.act(
            [{
                "op": "PLACE_OR_MOVE",
                "object_id": bookmark_id,
                "target_parent_id": "home_desk",
                "placement_relation": "on",
            }],
            intent="把书签从书里取出来放回桌上",
        )
        out = self.raw(bookmark_id)
        self.assertEqual(out["parent_id"], "home_desk")
        self.assertEqual(out["placement_relation"], "on")
        self.assertIsNone(out["anchor_page"])
        kept = self.raw_book_page(book_a)
        self.assertEqual(kept["current_page"], 1)
        self.assertEqual(kept["last_read_page_content_cn"], excerpt_a)
        self.assertEqual(self.tucked_children(book_a), [])

        # Change book: the same single marker goes into book B, never two.
        second = self.act(
            [{"op": "USE_OBJECT", "object_id": book_b, "capability_id": CAPABILITY_ID}],
            intent="翻另一本借来的书",
        )
        self.assertEqual(second["step_results"][0]["page_content_cn"], self.real_excerpt(BOOK_B))
        moved = self.act(
            [{
                "op": "PLACE_OR_MOVE",
                "object_id": bookmark_id,
                "target_parent_id": book_b,
                "placement_relation": "tucked_in",
            }],
            intent="把这枚书签换夹到另一本",
        )
        self.assertEqual(moved["step_results"][0]["anchor_page"], 1)
        self.assertEqual(self.raw(bookmark_id)["object_id"], bookmark_id)
        self.assertEqual(self.raw(bookmark_id)["parent_id"], book_b)
        self.assertEqual(self.tucked_children(book_a), [])
        self.assertEqual([c["object_id"] for c in self.tucked_children(book_b)], [bookmark_id])

        # A returned book cannot receive the marker by its old ledger id.
        self.walk("bookstore", carry=[book_a])
        self.act(
            [{"op": "RETURN_BORROWED_ITEM", "object_id": book_a}],
            intent="把先读完的那本还回旧书店",
        )
        self.walk("home")
        with self.assertRaises(matter.V08MatterError) as returned_ctx:
            self.act(
                [{
                    "op": "PLACE_OR_MOVE",
                    "object_id": bookmark_id,
                    "target_parent_id": book_a,
                    "placement_relation": "tucked_in",
                }],
                intent="想把书签夹回已经还掉的书",
            )
        self.assertEqual(returned_ctx.exception.reason_code, "OBJECT_NOT_FOUND")

        # A marker shut inside a closed carrier cannot be reached either.
        self.act(
            [{"op": "PLACE_OR_MOVE", "object_id": bookmark_id, "target_parent_id": "canvas_bag", "placement_relation": "inside"}],
            intent="先把书签收进包里",
        )
        self.act(
            [{"op": "PLACE_OR_MOVE", "object_id": "canvas_bag", "target_parent_id": "entry_door", "open_state": "closed"}],
            intent="把包合上",
        )
        with self.assertRaises(matter.V08MatterError) as closed_ctx:
            self.act(
                [{
                    "op": "PLACE_OR_MOVE",
                    "object_id": bookmark_id,
                    "target_parent_id": book_b,
                    "placement_relation": "tucked_in",
                }],
                intent="隔着合上的包去夹书签",
            )
        self.assertEqual(closed_ctx.exception.reason_code, "OBJECT_NOT_AT_EXPECTED_SPOT")

    # ------------------------------------------------------------------
    # 2. a differently named marker; no unread page is turned for her
    # ------------------------------------------------------------------
    def test_02_any_thin_object_marks_a_page_and_never_turns_unread_pages(self) -> None:
        pages = ["第一页的字", "第二页的字", "第三页的字", "第四页的字"]
        self.act(
            [
                {
                    "op": "INTRODUCE_ITEM",
                    "object_id": "note_pad_01",
                    "label_cn": "四页便笺本",
                    "item_kind": "paper",
                    "paper_like": True,
                    "target_parent_id": "home_staging_corner",
                    "use_profile": {
                        "capabilities": [{
                            "capability_id": "read_note_pad",
                            "kind": "readable",
                            "label_cn": "翻便笺",
                            "pages": pages,
                            "default_step_pages": 1,
                        }]
                    },
                },
                {
                    "op": "INTRODUCE_ITEM",
                    "object_id": "old_ticket_01",
                    "label_cn": "旧车票",
                    "item_kind": "paper",
                    "paper_like": True,
                    "target_parent_id": "home_staging_corner",
                },
            ],
            intent="把便笺本和一张旧车票放在桌上",
        )

        first = self.act(
            [{"op": "USE_OBJECT", "object_id": "note_pad_01", "capability_id": "read_note_pad"}],
            intent="读便笺第一页",
        )
        self.assertEqual(first["step_results"][0]["current_page"], 1)

        # The ticket is not named "bookmark" and did not come from the market;
        # the tucked posture itself is what makes it a page marker.
        tucked = self.act(
            [{
                "op": "PLACE_OR_MOVE",
                "object_id": "old_ticket_01",
                "target_parent_id": "note_pad_01",
                "placement_relation": "tucked_in",
            }],
            intent="把旧车票夹在第一页",
        )
        self.assertEqual(tucked["step_results"][0]["anchor_page"], 1)

        # Re-opening with no page argument returns to the marked breakpoint.
        back = self.act(
            [{"op": "USE_OBJECT", "object_id": "note_pad_01", "capability_id": "read_note_pad"}],
            intent="合上再翻回刚才那一页",
        )
        back_step = back["step_results"][0]
        self.assertEqual(back_step["current_page"], 1)
        self.assertEqual(back_step["page_content_cn"], pages[0])
        self.assertEqual(back_step["bookmark_page"], 1)

        # Read one page forward; the marker stays behind as a separate fact.
        forward = self.act(
            [{"op": "USE_OBJECT", "object_id": "note_pad_01", "capability_id": "read_note_pad", "step_pages": 1}],
            intent="再读一页",
        )
        forward_step = forward["step_results"][0]
        self.assertEqual(forward_step["current_page"], 2)
        self.assertEqual(forward_step["bookmark_page"], 1)

        # Taking the marker out does not erase the breakpoint.
        self.act(
            [{"op": "PLACE_OR_MOVE", "object_id": "old_ticket_01", "target_parent_id": "home_staging_corner", "placement_relation": "on"}],
            intent="把车票拿出来",
        )
        kept = self.raw("note_pad_01")["use_state"]["by_capability"]["read_note_pad"]
        self.assertEqual(kept["current_page"], 2)
        self.assertEqual(kept["last_read_page_content_cn"], pages[1])

        # Put the marker ahead of where she has actually read.  Reopening at
        # the real breakpoint must not follow the marker to an unread page.
        self.act(
            [{
                "op": "PLACE_OR_MOVE",
                "object_id": "old_ticket_01",
                "target_parent_id": "note_pad_01",
                "placement_relation": "tucked_in",
                "anchor_page": 3,
            }],
            intent="把车票夹在还没读到的第三页",
        )
        at_break = self.act(
            [{"op": "USE_OBJECT", "object_id": "note_pad_01", "capability_id": "read_note_pad", "page": 1}],
            intent="回到第一页",
        )
        at_break_step = at_break["step_results"][0]
        self.assertEqual(at_break_step["current_page"], 1)
        self.assertEqual(at_break_step["bookmark_page"], 3)

        plain = self.act(
            [{"op": "USE_OBJECT", "object_id": "note_pad_01", "capability_id": "read_note_pad"}],
            intent="随便翻开一页",
        )
        plain_step = plain["step_results"][0]
        # It advances one honest page from the breakpoint; it does not jump to
        # the marker on page 3 that she has not read.
        self.assertEqual(plain_step["current_page"], 2)
        self.assertEqual(plain_step["page_content_cn"], pages[1])
        self.assertEqual(plain_step["bookmark_page"], 3)


if __name__ == "__main__":
    unittest.main()
