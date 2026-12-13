#!/usr/bin/env python3
"""0.2 Ch.70/146/377/615 + 0.3 Ch.25: the physical bookmark on the phone desk list.

The bookmark already exists as a real object tucked between a real readable
book's pages (``tests/test_one_physical_bookmark.py``).  This suite proves the
*visible surface* on the existing partner/owner desk projection
(``GET /api/phone/v02/honest-ux`` -> ``chatless_traces.objects``):

* a shared book row names the marker actually tucked into it and the visible
  page mark, and points at the existing ``USE_OBJECT`` read entry;
* only the owner can navigate from that pointer, and opening the projection
  never turns a page or advances her reading;
* a private marker is reported only as "a marker is tucked in" (no identity,
  no page), and a marker shut inside a closed bag is not exposed to the
  partner at all;
* taking the marker out or moving it to another book changes the next
  projection -- there is no cached "yesterday it was in the other book";
* a marker ahead of her breakpoint never makes the read entry turn to the
  unread page; the entry stays on a page she has already obtained.

Everything is built through the real matter entrance (``compose_open_act``)
on one temporary role directory, and the projection is read zero-write.

Run (WSL)::

    /root/nya-venv/bin/python -B -m unittest tests.test_phone_physical_bookmark_surface -v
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

from components.phone import v02_honest_ux_view as honest  # noqa: E402
from components.world.scripts import v08_universal_matter as matter  # noqa: E402

TZ8 = timezone(timedelta(hours=8))
CAPABILITY = "read_note_pad"
PAGES = ["第一页的字", "第二页的字", "第三页的字", "第四页的字"]


def _eco_doc() -> dict:
    return {
        "schema": "v03.ecology.bridge.v1",
        "schema_version": 1,
        "revision": 0,
        "illness": {
            "phase": "healthy",
            "severity": 0.0,
            "strain_load": 0.0,
            "rest_active": False,
        },
    }


class PhonePhysicalBookmarkSurfaceTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="phone-physical-bookmark-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "phone").mkdir()
        (self.root / "world").mkdir()
        (self.root / "phone" / "v03_ecology.json").write_text(
            json.dumps(_eco_doc(), ensure_ascii=False), encoding="utf8"
        )
        self._clock = datetime(2026, 11, 24, 11, 30, tzinfo=TZ8)

    # -- real entrances --------------------------------------------------
    def minutes(self, count: int = 10) -> str:
        self._clock = self._clock + timedelta(minutes=count)
        return self._clock.isoformat(timespec="seconds")

    @property
    def now(self) -> str:
        return self._clock.isoformat(timespec="seconds")

    def act(self, steps: list[dict], *, intent: str) -> dict:
        receipt = matter.compose_open_act(
            self.root,
            {"intent_cn": intent, "steps": steps},
            actor_side="subject",
            now_iso=self.minutes(),
        )
        self.assertEqual(receipt["status"], "applied", receipt)
        return receipt

    def introduce_book(
        self,
        object_id: str,
        *,
        label: str,
        target: str = "home_staging_corner",
        visibility: str = "shared",
    ) -> None:
        self.act(
            [{
                "op": "INTRODUCE_ITEM",
                "object_id": object_id,
                "label_cn": label,
                "item_kind": "paper",
                "paper_like": True,
                "visibility": visibility,
                "target_parent_id": target,
                "use_profile": {
                    "capabilities": [{
                        "capability_id": CAPABILITY,
                        "kind": "readable",
                        "label_cn": "翻便笺",
                        "pages": list(PAGES),
                        "default_step_pages": 1,
                    }]
                },
            }],
            intent=f"把{label}放在桌上",
        )

    def introduce_marker(
        self,
        object_id: str,
        *,
        label: str,
        target: str = "home_staging_corner",
        visibility: str = "shared",
    ) -> None:
        self.act(
            [{
                "op": "INTRODUCE_ITEM",
                "object_id": object_id,
                "label_cn": label,
                "item_kind": "paper",
                "paper_like": True,
                "visibility": visibility,
                "target_parent_id": target,
            }],
            intent=f"把{label}放在桌上",
        )

    def read(self, object_id: str, *, step_pages: int | None = None) -> dict:
        step: dict = {"op": "USE_OBJECT", "object_id": object_id,
                      "capability_id": CAPABILITY}
        if step_pages is not None:
            step["step_pages"] = step_pages
        receipt = self.act([step], intent="翻开这本便笺读一页")
        return receipt["step_results"][0]

    def tuck(self, marker_id: str, book_id: str, *, anchor_page: int | None = None) -> dict:
        step = {
            "op": "PLACE_OR_MOVE",
            "object_id": marker_id,
            "target_parent_id": book_id,
            "placement_relation": "tucked_in",
        }
        if anchor_page is not None:
            step["anchor_page"] = anchor_page
        receipt = self.act([step], intent="把书签夹进书里")
        return receipt["step_results"][0]

    def untuck(self, marker_id: str) -> None:
        self.act(
            [{
                "op": "PLACE_OR_MOVE",
                "object_id": marker_id,
                "target_parent_id": "home_staging_corner",
                "placement_relation": "on",
            }],
            intent="把书签取出来放回桌上",
        )

    # -- the phone projection --------------------------------------------
    def rows(self, *, subject: bool) -> dict[str, dict]:
        code, body = honest.read_v02_honest_ux_view(
            self.root,
            has_subject_capability=subject,
            now_iso=self.now,
        )
        self.assertEqual(code, 200, body)
        objects = body["data"]["chatless_traces"]["objects"]
        return {row["object_id"]: row for row in objects}

    def matter_blob(self) -> str:
        return json.dumps(
            matter._read_state_zero_write(self.root)["matter_objects"],
            ensure_ascii=False,
            sort_keys=True,
        )

    # ------------------------------------------------------------------
    # 1. the shared marker is on the book row; only the owner navigates
    # ------------------------------------------------------------------
    def test_01_shared_book_shows_its_real_marker_and_owner_only_navigation(self) -> None:
        self.introduce_book("book_notes_01", label="四页便笺本")
        self.introduce_marker("old_ticket_01", label="旧车票")
        first = self.read("book_notes_01")
        self.assertEqual(first["current_page"], 1)
        tucked = self.tuck("old_ticket_01", "book_notes_01")
        self.assertEqual(tucked["anchor_page"], 1)

        before = self.matter_blob()
        subject = self.rows(subject=True)["book_notes_01"]["physical_bookmark"]
        partner = self.rows(subject=False)["book_notes_01"]["physical_bookmark"]
        self.assertEqual(before, self.matter_blob(), "view must stay zero-write")

        for surface in (subject, partner):
            self.assertTrue(surface["present"])
            self.assertEqual(surface["bookmark_object_id"], "old_ticket_01")
            self.assertEqual(surface["bookmark_label_cn"], "旧车票")
            self.assertEqual(surface["anchor_page"], 1)
            self.assertTrue(surface["page_visible"])
            self.assertFalse(surface["detail_withheld"])
            entry = surface["read_entry"]
            self.assertEqual(entry["kind"], "existing_use_object")
            self.assertEqual(entry["object_id"], "book_notes_01")
            self.assertEqual(entry["capability_id"], CAPABILITY)
            self.assertEqual(entry["page"], 1)
            self.assertFalse(entry["executes_from_view"])
            self.assertFalse(entry["auto_advance"])
            self.assertTrue(entry["requires_subject_capability"])

        self.assertTrue(subject["read_entry"]["can_navigate"])
        self.assertFalse(partner["read_entry"]["can_navigate"])
        self.assertEqual(partner["read_entry"]["reason_code"], "SUBJECT_ONLY_READ_ENTRY")

        # The partner surface never carries page text, annotations or her
        # reading breakpoint -- only the physical marker it is allowed to see.
        partner_blob = json.dumps(partner, ensure_ascii=False)
        for leaked in ("第一页的字", "last_read_page_content_cn", "annotations"):
            self.assertNotIn(leaked, partner_blob)
        self.assertNotIn("current_page", partner_blob)

        # Opening the projection did not read/advance the book for her.
        page = matter._read_state_zero_write(self.root)["matter_objects"][
            "book_notes_01"
        ]["use_state"]["by_capability"][CAPABILITY]["current_page"]
        self.assertEqual(page, 1)

    # ------------------------------------------------------------------
    # 2. private marker: only "it is tucked in"; closed carrier: no clue
    # ------------------------------------------------------------------
    def test_02_private_marker_withholds_detail_and_closed_carrier_hides_relation(self) -> None:
        self.introduce_book("book_private_marker", label="有私密书签的便笺")
        self.introduce_marker(
            "private_slip_01", label="私密纸条", visibility="private"
        )
        self.read("book_private_marker")
        self.tuck("private_slip_01", "book_private_marker")

        subject = self.rows(subject=True)["book_private_marker"]["physical_bookmark"]
        partner = self.rows(subject=False)["book_private_marker"]["physical_bookmark"]
        self.assertEqual(subject["bookmark_object_id"], "private_slip_01")
        self.assertEqual(subject["anchor_page"], 1)
        self.assertTrue(partner["present"])
        self.assertTrue(partner["detail_withheld"])
        self.assertIsNone(partner["bookmark_object_id"])
        self.assertIsNone(partner["bookmark_label_cn"])
        self.assertIsNone(partner["anchor_page"])
        self.assertFalse(partner["page_visible"])
        self.assertEqual(partner["reason_code"], "BOOKMARK_DETAIL_PRIVATE")
        self.assertFalse(partner["read_entry"]["can_navigate"])
        self.assertIsNone(partner["read_entry"]["page"])

        # A book whose marker is shut inside a closed bag is not a visible
        # partner surface at all, even though the book row itself is ordinary
        # shared matter and remains listed.
        self.introduce_book("book_in_bag", label="包里的便笺")
        self.introduce_marker("bag_marker_01", label="包里的书签")
        self.read("book_in_bag")
        self.tuck("bag_marker_01", "book_in_bag")
        self.act(
            [{
                "op": "PACK_FOR_OUTING",
                "carrier_id": "canvas_bag",
                "item_ids": ["book_in_bag"],
            }],
            intent="把便笺装进帆布包",
        )
        self.act(
            [{
                "op": "PLACE_OR_MOVE",
                "object_id": "canvas_bag",
                "target_parent_id": "entry_door",
                "open_state": "closed",
            }],
            intent="把包合上",
        )
        partner_rows = self.rows(subject=False)
        self.assertIn("book_in_bag", partner_rows)
        self.assertNotIn("physical_bookmark", partner_rows["book_in_bag"])

        subject_surface = self.rows(subject=True)["book_in_bag"]["physical_bookmark"]
        self.assertTrue(subject_surface["present"])
        self.assertEqual(subject_surface["anchor_page"], 1)
        self.assertFalse(subject_surface["read_entry"]["can_navigate"])
        self.assertEqual(
            subject_surface["read_entry"]["reason_code"],
            "BOOK_NOT_REACHABLE_CLOSED_CARRIER",
        )

    # ------------------------------------------------------------------
    # 3. the relation follows the real object and never turns unread pages
    # ------------------------------------------------------------------
    def test_03_relation_follows_the_marker_and_never_turns_an_unread_page(self) -> None:
        self.introduce_book("note_pad_a", label="便笺甲")
        self.introduce_book("note_pad_b", label="便笺乙")
        self.introduce_marker("moving_slip", label="移动书签")
        self.read("note_pad_a")
        self.read("note_pad_b")
        self.tuck("moving_slip", "note_pad_a")

        rows = self.rows(subject=True)
        self.assertIn("physical_bookmark", rows["note_pad_a"])
        self.assertNotIn("physical_bookmark", rows["note_pad_b"])

        # Taking it out updates the very next projection.
        self.untuck("moving_slip")
        rows = self.rows(subject=True)
        self.assertNotIn("physical_bookmark", rows["note_pad_a"])

        # The same single marker can only be in the other book now.
        self.tuck("moving_slip", "note_pad_b")
        rows = self.rows(subject=True)
        self.assertNotIn("physical_bookmark", rows["note_pad_a"])
        self.assertEqual(
            rows["note_pad_b"]["physical_bookmark"]["bookmark_object_id"], "moving_slip"
        )

        # A marker ahead of her breakpoint stays a physical fact; the read
        # entry is pinned to the page she has already reached.
        self.introduce_book("note_pad_ahead", label="便笺丙")
        self.introduce_marker("ahead_slip", label="前面的书签")
        self.read("note_pad_ahead")
        self.read("note_pad_ahead", step_pages=1)
        self.assertEqual(
            matter._read_state_zero_write(self.root)["matter_objects"][
                "note_pad_ahead"
            ]["use_state"]["by_capability"][CAPABILITY]["current_page"],
            2,
        )
        self.tuck("ahead_slip", "note_pad_ahead", anchor_page=3)
        surface = self.rows(subject=True)["note_pad_ahead"]["physical_bookmark"]
        self.assertEqual(surface["anchor_page"], 3)
        self.assertEqual(surface["read_entry"]["page"], 2)
        self.assertTrue(surface["read_entry"]["can_navigate"])
        self.assertTrue(surface["read_entry"]["bookmark_ahead_of_reading"])
        # The projection itself still did not turn the page.
        page = matter._read_state_zero_write(self.root)["matter_objects"][
            "note_pad_ahead"
        ]["use_state"]["by_capability"][CAPABILITY]["current_page"]
        self.assertEqual(page, 2)


if __name__ == "__main__":
    unittest.main()
