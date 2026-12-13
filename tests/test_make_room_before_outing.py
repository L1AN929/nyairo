#!/usr/bin/env python3
"""Make room before an outing (v0.4 Ch.38 opening / Ch.39 §六).

One ordinary bag keeps yesterday's paper box.  Across a day boundary the bag is
still full when she wants to take today's paper book.  This suite drives the
real entry points only -- ``PACK_FOR_OUTING``, ``PLACE_OR_MOVE``, the read-only
placement preview and the v0.4 ``start_journey`` -- and checks that the tradeoff
is honest in both directions:

* if she keeps the bag as it is, the new book is reported unpacked, the box is
  never overwritten and she leaves with yesterday's box;
* if she first puts the box down on a support that really has a free slot, only
  then does the book go in; she leaves with the book and the box stays home;
* a support that is already full is never overstuffed (CAPACITY_FULL, nothing
  displaced), and replaying the same retained act neither frees more nor packs
  more.

Capacity and non-overwrite are read back from the real object rows and the
existing space projection; no extra projection field is invented for them.

Run (WSL)::

    /root/nya-venv/bin/python -B -m unittest tests.test_make_room_before_outing -v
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
from components.world.scripts import v08_universal_matter as engine  # noqa: E402

T_DAY1 = "2026-11-16T09:00:00+08:00"
T_DAY2 = "2026-11-17T08:30:00+08:00"

POUCH = "day_pouch"
BOX = "yesterday_paper_box"
NOTE = "folded_note"
BOOK = "todays_paper_book"
UMBRELLA = "entry_umbrella"


def _zone(zone_id: str, label_cn: str, *, capacity: int) -> dict:
    return engine._zone_row(
        zone_id, label_cn, ambient_zone="room", water_source=False, capacity_slots=capacity,
    )


def _write_state(root: Path, objects: dict) -> None:
    zone_rows = engine._default_zones()
    zone_rows["entry_door"] = _zone("entry_door", "门口", capacity=2)
    zone_rows["home_desk"] = _zone("home_desk", "书桌台面", capacity=4)
    doc = {
        "schema_version": engine.SCHEMA_VERSION,
        "revision": 1,
        "subject_view_revision": 1,
        "next_op_seq": 0,
        "committed_op_ring": [],
        "evicted_up_to_revision": 0,
        "created_at": T_DAY1,
        "updated_at": T_DAY1,
        "zones": zone_rows,
        "matter_objects": objects,
        "arrangements": {},
        "recent_acts": [],
        "operations": {},
        "discards": [],
    }
    path = engine.state_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")


class MakeRoomBeforeOutingTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="v08-make-room-")
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        (self.root / "phone").mkdir()
        (self.root / "world").mkdir()
        self._init_home()
        self._seed()

    # -- fixtures --------------------------------------------------------
    def _init_home(self) -> None:
        code, body = mutate_v04_neighborhood_view(
            self.root,
            {"action": "set_local_weather", "weather": "clear", "airflow": "medium"},
            actor_side="partner",
            now_iso=T_DAY1,
        )
        self.assertEqual(code, 200, body)

    def _pouch(self) -> dict:
        return engine._carrier_object_row(
            POUCH,
            {
                "name_cn": "小布袋",
                "kind": "pouch",
                "item_kind": "everyday",
                "container_capacity": 1,
                "portability": "portable",
                "surface_support": False,
            },
            parent_id="entry_door",
        )

    def _paper(self, object_id: str, label_cn: str, parent_id: str = "home_desk") -> dict:
        row = engine._object_row(
            object_id, label_cn, item_kind="paper", parent_id=parent_id, paper_like=True,
        )
        row["updated_at"] = T_DAY1
        return row

    def _seed(self) -> None:
        umbrella = engine._object_row(
            UMBRELLA, "门口的折叠伞", item_kind="everyday", parent_id="entry_door",
        )
        umbrella["updated_at"] = T_DAY1
        _write_state(self.root, {
            POUCH: self._pouch(),
            UMBRELLA: umbrella,
            BOX: self._paper(BOX, "昨天的纸盒"),
            NOTE: self._paper(NOTE, "折好的便条"),
            BOOK: self._paper(BOOK, "今天的纸本"),
        })

    # -- helpers ---------------------------------------------------------
    def _act(self, intent: str, steps: list[dict], now_iso: str, *, operation_key=None) -> dict:
        payload = {"intent_cn": intent, "steps": steps}
        if operation_key is not None:
            payload["operation_key"] = operation_key
        return engine.compose_open_act(self.root, payload, actor_side="subject", now_iso=now_iso)

    def _pack(self, item_ids: list[str], now_iso: str, *, operation_key=None) -> dict:
        return self._act(
            "出门前把东西收进小布袋",
            [{"op": "PACK_FOR_OUTING", "carrier_id": POUCH, "item_ids": list(item_ids)}],
            now_iso,
            operation_key=operation_key,
        )

    def _space(self, now_iso: str = T_DAY1) -> dict:
        return engine.read_matter_space_view(self.root, actor_side="subject", now_iso=now_iso)

    def _row(self, space: dict, object_id: str) -> dict:
        return next(row for row in space["objects"] if row["object_id"] == object_id)

    def _raw(self, object_id: str) -> dict:
        return dict(engine._read_state_zero_write(self.root)["matter_objects"][object_id])

    def _children(self, space: dict, object_id: str) -> list[str]:
        return list(self._row(space, object_id).get("children_ids") or [])

    def _stored_receipt(self, operation_key: str) -> dict:
        ops = engine._read_state_zero_write(self.root).get("operations") or {}
        return dict(ops[operation_key]["receipt"])

    def _start_journey(self, now_iso: str, carry: list[str]) -> None:
        code, body = mutate_v04_neighborhood_view(
            self.root,
            {"action": "start_journey", "target_place": "street_corner", "carry_item_ids": list(carry)},
            actor_side="subject",
            now_iso=now_iso,
        )
        self.assertEqual(code, 200, body)
        self.assertEqual(body["journey"]["state"], "in_transit")

    def _journey(self) -> dict:
        return v04.project_v04_neighborhood(
            self.root, has_subject_capability=True, now_iso=T_DAY2,
        )["data"]["journey"]

    # -- day 1: a real, partly finished pack ------------------------------
    def _day1_partly_packed(self) -> dict:
        receipt = self._pack([BOX, NOTE], T_DAY1, operation_key="day1-pack")
        self.assertEqual(receipt["status"], "applied")
        pack = receipt["step_results"][0]
        self.assertEqual(pack["status"], "partially_packed")
        self.assertEqual(pack["packed_item_ids"], [BOX])
        self.assertEqual([row["object_id"] for row in pack["unpacked_items"]], [NOTE])
        self.assertEqual(pack["unpacked_items"][0]["reason_code"], "CAPACITY_FULL")
        self.assertEqual(self._raw(BOX)["parent_id"], POUCH)
        self.assertEqual(self._raw(NOTE)["parent_id"], "home_desk")
        return receipt

    # -- 1. keep yesterday's box, report the new one honestly ------------
    def test_01_full_bag_keeps_yesterday_box_and_reports_book_unpacked(self) -> None:
        self._day1_partly_packed()

        # The earlier incomplete pack is already on disk as a real receipt; it is
        # the honest basis for today's choice, no parallel ledger is created.
        stored = self._stored_receipt("day1-pack")
        self.assertEqual(stored["step_results"][0]["packed_item_ids"], [BOX])

        receipt = self._pack([BOOK], T_DAY2, operation_key="day2-attempt")
        self.assertEqual(receipt["status"], "applied")
        pack = receipt["step_results"][0]
        self.assertEqual(pack["status"], "nothing_packed")
        self.assertEqual(pack["packed_item_ids"], [])
        self.assertEqual([row["object_id"] for row in pack["unpacked_items"]], [BOOK])
        self.assertEqual(pack["unpacked_items"][0]["reason_code"], "CAPACITY_FULL")
        self.assertIn("装满了", pack["unpacked_items"][0]["reason_cn"])

        # Nothing was discarded, hidden or silently left at home by fiction: the
        # box is still inside the bag, the book and note are still on the desk.
        self.assertEqual(self._raw(BOX)["parent_id"], POUCH)
        self.assertEqual(self._raw(BOOK)["parent_id"], "home_desk")
        self.assertEqual(self._raw(NOTE)["parent_id"], "home_desk")
        self.assertEqual(engine._read_state_zero_write(self.root).get("discards"), [])

        # Replaying the failed attempt changes nothing.
        revision = engine._read_state_zero_write(self.root)["revision"]
        replay = self._pack([BOOK], T_DAY2, operation_key="day2-attempt")
        self.assertTrue(replay["already_applied"])
        self.assertEqual(engine._read_state_zero_write(self.root)["revision"], revision)

        # She goes out anyway, carrying yesterday's box.
        self._start_journey(T_DAY2, [POUCH])
        self.assertEqual(self._journey()["state"], "in_transit")
        space = self._space(T_DAY2)
        pouch = self._row(space, POUCH)
        self.assertTrue(pouch["carried_on_journey"])
        self.assertEqual(sorted(self._children(space, POUCH)), [BOX])
        self.assertEqual(self._row(space, BOX)["effective_place_id"], "in_transit")
        self.assertEqual(self._row(space, BOOK)["effective_place_id"], "home")
        self.assertEqual(self._row(space, NOTE)["effective_place_id"], "home")

    # -- 2. free a real slot on a reachable support, then take the book --
    def test_02_putting_box_on_a_free_support_makes_room_for_the_book(self) -> None:
        self._day1_partly_packed()

        # Today's first attempt is refused honestly because the bag is full.
        attempt = self._pack([BOOK], T_DAY2, operation_key="day2-attempt")
        self.assertEqual(attempt["step_results"][0]["status"], "nothing_packed")

        # Look before acting: the doorway is already full, the desk really has a
        # free slot.  This is the same preview the phone shows, no test-only knob.
        full = engine.preview_placement_zero_write(
            self.root, {"object_id": BOX, "target_parent_id": "entry_door"}, now_iso=T_DAY2,
        )
        self.assertFalse(full["can_place"])
        self.assertIn("满了", full["blocking_reason_cn"])
        free = engine.preview_placement_zero_write(
            self.root, {"object_id": BOX, "target_parent_id": "home_desk"}, now_iso=T_DAY2,
        )
        self.assertTrue(free["can_place"])
        self.assertGreaterEqual(free["capacity_slots"] - free["slots_after"], 0)

        # Putting the old thing down and packing the new one is one real act.
        moved = self._act(
            "把昨天的纸盒放回书桌，腾出包里的位置，再把今天的纸本装进去",
            [
                {"op": "PLACE_OR_MOVE", "object_id": BOX, "target_parent_id": "home_desk"},
                {"op": "PACK_FOR_OUTING", "carrier_id": POUCH, "item_ids": [BOOK]},
            ],
            T_DAY2,
            operation_key="make-room-and-pack",
        )
        self.assertEqual(moved["status"], "applied")
        self.assertEqual(moved["steps_applied"], 2)
        self.assertEqual(moved["step_results"][1]["status"], "packed")
        self.assertEqual(moved["step_results"][1]["packed_item_ids"], [BOOK])
        self.assertEqual(self._raw(BOX)["parent_id"], "home_desk")
        self.assertEqual(self._raw(BOOK)["parent_id"], POUCH)
        self.assertEqual(self._raw(NOTE)["parent_id"], "home_desk")

        # Replaying the retained act neither frees more nor packs more.
        revision = engine._read_state_zero_write(self.root)["revision"]
        objects_before = dict(engine._read_state_zero_write(self.root)["matter_objects"])
        replay = self._act(
            "把昨天的纸盒放回书桌，腾出包里的位置，再把今天的纸本装进去",
            [
                {"op": "PLACE_OR_MOVE", "object_id": BOX, "target_parent_id": "home_desk"},
                {"op": "PACK_FOR_OUTING", "carrier_id": POUCH, "item_ids": [BOOK]},
            ],
            T_DAY2,
            operation_key="make-room-and-pack",
        )
        self.assertTrue(replay["already_applied"])
        self.assertEqual(engine._read_state_zero_write(self.root)["revision"], revision)
        self.assertEqual(engine._read_state_zero_write(self.root)["matter_objects"], objects_before)

        # She really leaves: the book is carried, the box stays home.
        self._start_journey(T_DAY2, [POUCH])
        self.assertEqual(self._journey()["state"], "in_transit")
        space = self._space(T_DAY2)
        self.assertEqual(sorted(self._children(space, POUCH)), [BOOK])
        self.assertEqual(self._row(space, BOOK)["effective_place_id"], "in_transit")
        self.assertEqual(self._row(space, BOX)["effective_place_id"], "home")
        self.assertEqual(self._row(space, BOX)["parent_id"], "home_desk")
        self.assertEqual(self._row(space, NOTE)["effective_place_id"], "home")

    # -- 3. a full support cannot be squeezed ----------------------------
    def test_03_full_support_refuses_and_displaces_nothing(self) -> None:
        self._day1_partly_packed()
        before = engine._read_state_zero_write(self.root)["matter_objects"]
        with self.assertRaises(engine.V08MatterError) as caught:
            self._act(
                "把纸盒塞到已经放满东西的门口",
                [{"op": "PLACE_OR_MOVE", "object_id": BOX, "target_parent_id": "entry_door"}],
                T_DAY2,
            )
        self.assertEqual(caught.exception.reason_code, "CAPACITY_FULL")
        after = engine._read_state_zero_write(self.root)["matter_objects"]
        # The doorway keeps exactly its two things; the box stays in the bag.
        self.assertEqual(self._raw(BOX)["parent_id"], POUCH)
        self.assertEqual(
            sorted(
                oid for oid, row in after.items()
                if str(row.get("parent_id") or "") == "entry_door"
            ),
            [POUCH, UMBRELLA],
        )
        for oid in (POUCH, UMBRELLA, BOX, NOTE, BOOK):
            self.assertEqual(after[oid]["parent_id"], before[oid]["parent_id"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
