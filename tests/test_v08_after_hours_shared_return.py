#!/usr/bin/env python3
"""Closed-hours return handoff through the existing neighborhood and matter owners.

The scenarios use isolated temporary roots, ordinary daily candidates, real book
mirrors, and no model calls.  They cover two differently declared handoff points
and two different borrowed books.
"""

from __future__ import annotations

import importlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parents[1]
for _entry in (
    str(ROOT),
    str(ROOT / "components"),
    str(ROOT / "components" / "life" / "scripts"),
    str(ROOT / "components" / "world" / "scripts"),
):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

import v02_v03_daily_loop_bridge as bridge  # noqa: E402
from components.phone.v04_neighborhood_view import (  # noqa: E402
    mutate_v04_neighborhood_view,
    read_v04_neighborhood_view,
)
from components.world.scripts import v04_neighborhood_living as v04  # noqa: E402
from components.world.scripts import v08_universal_matter as matter  # noqa: E402

T_BORROW = "2026-12-10T11:00:00+08:00"
T_BORROW_ARRIVE = "2026-12-10T11:30:00+08:00"
T_HAND_BACK = "2026-12-10T11:35:00+08:00"
T_HOME_START = "2026-12-10T11:40:00+08:00"
T_HOME_ARRIVE = "2026-12-10T12:10:00+08:00"
T_CLOSED = "2026-12-10T20:05:00+08:00"
T_BOX_ARRIVE = "2026-12-10T20:35:00+08:00"
T_NEXT_OPEN = "2026-12-11T10:05:00+08:00"


class AfterHoursSharedReturnTest(unittest.TestCase):
    def _box(self, box_id: str, label: str, capacity: int) -> dict[str, Any]:
        return {
            "object_id": box_id,
            "kind": "return_box",
            "location_id": "reading_point",
            "name": label,
            "portable": False,
            "capacity_slots": capacity,
            "return_handoff": {
                "recipient_id": "nukui_shinichi",
                "recipient_name_cn": "温井慎一",
                "source_ring": "bookstore",
                "accepts_rings": ["bookstore"],
                "v04_place_aliases": ["bookstore", "reading_point"],
                "after_hours_only": True,
                "accessible_when_closed": True,
            },
        }

    def _new_root(
        self,
        book_id: str,
        box: Mapping[str, Any],
    ) -> tuple[tempfile.TemporaryDirectory[str], Path, str]:
        temp = tempfile.TemporaryDirectory(prefix="v08-after-hours-return-")
        root = Path(temp.name)
        (root / "phone").mkdir()
        (root / "world").mkdir()
        self._write_objects(root, [dict(box)])
        matter._atomic_write_state(root, matter._default_state())
        code, body = mutate_v04_neighborhood_view(
            root,
            {"action": "set_local_weather", "weather": "clear", "airflow": "medium"},
            actor_side="partner",
            now_iso=T_BORROW,
        )
        self.assertEqual(code, 200, body)
        # Keep this isolated scenario about the bookstore handoff. The default
        # shared shelf also offers unrelated loans which can add a street-corner
        # outing candidate and obscure the bookstore candidate under test.
        state, _exists = v04.load_state_readonly(root)
        state["public_life"]["shared_shelf"]["items"] = {}
        state["revision"] = int(state.get("revision") or 0) + 1
        v04.save_state_atomic(root, state)
        self._walk(root, "bookstore", T_BORROW, T_BORROW_ARRIVE)
        borrowed = matter.compose_open_act(
            root,
            {
                "intent_cn": "在书店柜台借一本书",
                "steps": [{
                    "op": "BORROW_NEIGHBORHOOD_ITEM",
                    "source_ring": "bookstore",
                    "neighborhood_item_id": book_id,
                }],
            },
            actor_side="subject",
            now_iso=T_HAND_BACK,
        )
        self.assertEqual(borrowed["status"], "applied", borrowed)
        object_id = borrowed["step_results"][0]["object_id"]
        self.assertEqual(object_id, f"nb_bookstore_{book_id}")
        self._walk(root, "home", T_HOME_START, T_HOME_ARRIVE)
        return temp, root, object_id

    @staticmethod
    def _write_objects(root: Path, objects: list[dict[str, Any]]) -> None:
        (root / "world" / "objects.json").write_text(
            json.dumps(
                {"schema_version": "worldgen.objects.v1", "objects": objects},
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )

    def _walk(self, root: Path, target: str, depart: str, arrive: str) -> None:
        code, body = mutate_v04_neighborhood_view(
            root,
            {"action": "start_journey", "target_place": target},
            actor_side="subject",
            now_iso=depart,
        )
        self.assertEqual(code, 200, body)
        self._advance_to(root, target, arrive)

    def _advance_to(self, root: Path, target: str, arrive: str) -> None:
        code, body = mutate_v04_neighborhood_view(
            root,
            {"action": "advance_or_turnback_journey", "operation": "advance"},
            actor_side="subject",
            now_iso=arrive,
        )
        self.assertEqual(code, 200, body)
        projection = v04.project_v04_neighborhood(
            root, has_subject_capability=True, now_iso=arrive
        )
        self.assertEqual(projection["data"]["journey"]["current_place_id"], target)

    def _candidate(
        self,
        collected: Mapping[str, Any],
        prefix: str,
        *,
        target_place: str = "",
    ) -> Mapping[str, Any]:
        for descriptor in (collected.get("descriptors") or {}).values():
            if str(descriptor.get("source_ref") or "").startswith(prefix):
                if target_place and str(
                    (descriptor.get("v04_payload") or {}).get("target_place") or ""
                ) != target_place:
                    continue
                return descriptor
        self.fail(f"no daily candidate begins with {prefix!r}")

    def _put_reachable_nonloan(self, root: Path) -> None:
        state = matter._read_state_zero_write(root)
        state["matter_objects"]["non_loan_at_box"] = {
            "object_id": "non_loan_at_box",
            "label_cn": "手里的普通物件",
            "held_by": "subject",
            "parent_id": None,
            "subject_last_seen_parent": None,
            "impression_stale": False,
            "state_clock_iso": T_BOX_ARRIVE,
        }
        matter._bump(state, T_BOX_ARRIVE)
        matter._atomic_write_state(root, state)

    def _settle_candidate(self, root: Path, collected: Mapping[str, Any], descriptor: Mapping[str, Any], now: str) -> dict[str, Any]:
        event = bridge.v02_v03_round_event_for_selected_candidate(
            collected,
            str(descriptor["source_ref"]),
            now_iso=now,
            decision_id=f"test:{descriptor['source_ref']}:{now}",
        )
        self.assertIsNotNone(event)
        result = bridge.settle_v02_v03_round_consequences(root, event, now_iso=now)
        self.assertTrue(result.get("settled"), result)
        self.assertEqual(result.get("llm_calls"), 0)
        return result

    def _daily_closed_return(self, root: Path, object_id: str, box: Mapping[str, Any]) -> dict[str, Any]:
        collected = bridge.collect_v02_v03_loop_candidates(root, now_iso=T_CLOSED)
        go = self._candidate(collected, "v04_journey_go:", target_place="bookstore")
        self.assertEqual(go["v04_payload"]["target_place"], "bookstore")
        self.assertIn(object_id, go["v04_payload"]["carry_item_ids"])
        self.assertIn("闭店后的归还交接点", go["title"])
        self._settle_candidate(root, collected, go, T_CLOSED)

        self._advance_to(root, "bookstore", T_BOX_ARRIVE)
        collected = bridge.collect_v02_v03_loop_candidates(root, now_iso=T_BOX_ARRIVE)
        drop = self._candidate(collected, "v08_matter:return_loan:")
        payload = drop["open_act_payload"]
        step = payload["steps"][0]
        self.assertEqual(step["op"], "RETURN_BORROWED_ITEM")
        self.assertEqual(step["object_id"], object_id)
        self.assertEqual(step["return_box_id"], box["object_id"])
        result = self._settle_candidate(root, collected, drop, T_BOX_ARRIVE)
        return result

    def test_two_book_definitions_use_the_configured_box_and_resume_once(self) -> None:
        scenarios = (
            (
                "book_paper_joinery",
                self._box("quiet_return_crate", "木格交接篮", 2),
            ),
            (
                "book_botanical_plates",
                self._box("after_close_cabinet", "薄铁还书柜", 1),
            ),
        )
        book_definitions: set[tuple[Any, ...]] = set()
        for book_id, box in scenarios:
            with self.subTest(book_id=book_id, box_id=box["object_id"]):
                temp, root, object_id = self._new_root(book_id, box)
                self.addCleanup(temp.cleanup)
                book_row = v04.load_state_readonly(root)[0]["public_life"]["bookstore"]["books"][book_id]
                book_definitions.add((
                    book_id,
                    book_row.get("title"),
                    book_row.get("author_name"),
                    book_row.get("cover_summary"),
                    tuple(book_row.get("toc") or ()),
                ))

                returned = self._daily_closed_return(root, object_id, box)
                step_result = returned["details"]["v08_matter_act"]["step_results"][0]
                self.assertEqual(step_result["loan_status"], "return_box_pending")
                self.assertFalse(step_result["shopkeeper_received"])
                self.assertEqual(step_result["parent_id"], box["object_id"])

                matter_state = matter._read_state_zero_write(root)
                mirror = matter_state["matter_objects"][object_id]
                self.assertEqual(mirror["parent_id"], box["object_id"])
                self.assertFalse(mirror["returned_out"])
                self.assertEqual(mirror["loan_meta"]["loan_status"], "return_box_pending")
                lender = v04.load_state_readonly(root)[0]["public_life"]["bookstore"]["books"][book_id]
                self.assertEqual(lender["status"], "return_box_pending")
                self.assertFalse(lender["shopkeeper_received"])

                # A process restart is represented by reloading both stateless
                # runtime modules against the persisted owner files.
                importlib.reload(matter)
                importlib.reload(v04)
                matter_path = root / "world" / "v08_matter_space.json"
                v04_path = root / "world" / "v04_neighborhood_state.json"
                before_reads = (matter_path.read_bytes(), v04_path.read_bytes())
                matter_revision = matter._read_state_zero_write(root)["revision"]
                v04_revision = v04.load_state_readonly(root)[0]["revision"]
                code, phone = read_v04_neighborhood_view(
                    root, has_subject_capability=True, now_iso=T_BOX_ARRIVE
                )
                self.assertEqual(code, 200, phone)
                projected_boxes = phone["data"]["return_boxes"]
                projected = next(row for row in projected_boxes if row["box_id"] == box["object_id"])
                self.assertEqual(projected["pending_items"][0]["object_id"], object_id)
                self.assertEqual(projected["pending_items"][0]["receipt_state"], "in_box_pending")
                self.assertEqual(projected["received_items"], [])
                self.assertFalse(projected["resident_awareness_inferred"])
                self.assertEqual((matter_path.read_bytes(), v04_path.read_bytes()), before_reads)
                self.assertEqual(matter._read_state_zero_write(root)["revision"], matter_revision)
                self.assertEqual(v04.load_state_readonly(root)[0]["revision"], v04_revision)

                tick = v04.advance_v04_neighborhood_processes(root, now_iso=T_NEXT_OPEN)
                self.assertEqual(tick["return_box_received_count"], 1, tick)
                self.assertEqual(len(tick["return_box_received"]), 1)
                after_intake = matter._read_state_zero_write(root)["matter_objects"][object_id]
                self.assertTrue(after_intake["returned_out"])
                self.assertIsNone(after_intake["parent_id"])
                self.assertEqual(after_intake["loan_meta"]["loan_status"], "returned_received")
                self.assertEqual(after_intake["loan_meta"]["received_from_return_box_id"], box["object_id"])
                received_lender = v04.load_state_readonly(root)[0]["public_life"]["bookstore"]["books"][book_id]
                self.assertEqual(received_lender["status"], "available")
                self.assertTrue(received_lender["shopkeeper_received"])
                self.assertEqual(received_lender["received_from_return_box_id"], box["object_id"])
                self.assertEqual(
                    sum(
                        1
                        for row in matter._read_state_zero_write(root)["matter_objects"].values()
                        if isinstance(row.get("loan_meta"), Mapping)
                        and row["loan_meta"].get("source_ring") == "bookstore"
                        and row["loan_meta"].get("neighborhood_item_id") == book_id
                    ),
                    1,
                )

                code, received_phone = read_v04_neighborhood_view(
                    root, has_subject_capability=True, now_iso=T_NEXT_OPEN
                )
                self.assertEqual(code, 200, received_phone)
                received_box = next(
                    row
                    for row in received_phone["data"]["return_boxes"]
                    if row["box_id"] == box["object_id"]
                )
                self.assertEqual(received_box["pending_items"], [])
                self.assertEqual(received_box["received_items"][0]["object_id"], object_id)
                self.assertEqual(received_box["received_items"][0]["receipt_state"], "resident_received")

                repeated = v04.advance_v04_neighborhood_processes(root, now_iso=T_NEXT_OPEN)
                self.assertEqual(repeated["return_box_received_count"], 0, repeated)
                self.assertEqual(len(matter._read_state_zero_write(root)["matter_objects"]), len(matter._default_state()["matter_objects"]) + 1)
        self.assertEqual(len(book_definitions), 2)
        self.assertEqual(len({row[1] for row in book_definitions}), 2)

    def test_invalid_and_stale_drops_leave_both_owners_unchanged(self) -> None:
        box = self._box("sealed_return_basket", "闭店交接篮", 1)
        temp, root, object_id = self._new_root("book_paper_joinery", box)
        self.addCleanup(temp.cleanup)
        self._walk(root, "bookstore", T_CLOSED, T_BOX_ARRIVE)
        self._put_reachable_nonloan(root)
        collected = bridge.collect_v02_v03_loop_candidates(root, now_iso=T_BOX_ARRIVE)
        drop = self._candidate(collected, "v08_matter:return_loan:")
        base_step = dict(drop["open_act_payload"]["steps"][0])

        def assert_refused_unchanged(step: Mapping[str, Any], now: str, reason: str) -> None:
            matter_path = root / "world" / "v08_matter_space.json"
            v04_path = root / "world" / "v04_neighborhood_state.json"
            before = (matter_path.read_bytes(), v04_path.read_bytes())
            before_object = matter._read_state_zero_write(root)["matter_objects"][object_id]
            before_loan = v04.load_state_readonly(root)[0]["public_life"]["bookstore"]["books"]["book_paper_joinery"]
            with self.assertRaises(matter.V08MatterError) as context:
                matter.compose_open_act(
                    root,
                    {"intent_cn": "把借来的书放进归还交接点", "steps": [dict(step)]},
                    actor_side="subject",
                    now_iso=now,
                )
            self.assertEqual(context.exception.reason_code, reason)
            self.assertEqual((matter_path.read_bytes(), v04_path.read_bytes()), before)
            after_object = matter._read_state_zero_write(root)["matter_objects"][object_id]
            after_loan = v04.load_state_readonly(root)[0]["public_life"]["bookstore"]["books"]["book_paper_joinery"]
            self.assertEqual(after_object["parent_id"], before_object["parent_id"])
            self.assertEqual(after_object["loan_meta"]["loan_status"], before_object["loan_meta"]["loan_status"])
            self.assertEqual(after_loan["status"], before_loan["status"])

        no_loan = dict(base_step, object_id="non_loan_at_box")
        assert_refused_unchanged(no_loan, T_BOX_ARRIVE, "NOT_A_LOAN_ITEM")

        wrong_recipient = dict(box)
        wrong_recipient["return_handoff"] = dict(box["return_handoff"])
        wrong_recipient["return_handoff"].update({
            "source_ring": "cafe",
            "accepts_rings": ["cafe"],
            "recipient_id": "cafe_resident",
        })
        self._write_objects(root, [wrong_recipient])
        assert_refused_unchanged(base_step, T_BOX_ARRIVE, "WRONG_RETURN_RECIPIENT")
        self._write_objects(root, [dict(box)])

        state = matter._read_state_zero_write(root)
        normalized = v04.read_return_handoff_boxes_zero_write(root)[0]
        matter._materialize_return_box_zone(state, normalized)
        state["matter_objects"]["existing_box_contents"] = {
            "object_id": "existing_box_contents",
            "label_cn": "已在箱中的物件",
            "parent_id": box["object_id"],
        }
        matter._bump(state, T_BOX_ARRIVE)
        matter._atomic_write_state(root, state)
        full_box_step = dict(base_step)
        full_box_step.pop("expected_v08_revision", None)
        assert_refused_unchanged(full_box_step, T_BOX_ARRIVE, "CAPACITY_FULL")

        # Rebuild a valid empty-box scenario for the remaining independent gates.
        replacement, root, object_id = self._new_root("book_paper_joinery", box)
        self.addCleanup(replacement.cleanup)
        self._walk(root, "bookstore", T_CLOSED, T_BOX_ARRIVE)
        collected = bridge.collect_v02_v03_loop_candidates(root, now_iso=T_BOX_ARRIVE)
        drop = self._candidate(collected, "v08_matter:return_loan:")
        base_step = dict(drop["open_act_payload"]["steps"][0])
        state = matter._read_state_zero_write(root)
        matter._bump(state, T_BOX_ARRIVE)
        matter._atomic_write_state(root, state)
        assert_refused_unchanged(base_step, T_BOX_ARRIVE, "STALE_RETURN_OBSERVATION")

        self._walk(root, "home", "2026-12-10T20:40:00+08:00", "2026-12-10T21:10:00+08:00")
        unreachable_step = dict(base_step)
        unreachable_step.pop("expected_v08_revision", None)
        unreachable_step.pop("v04_expected_revision", None)
        assert_refused_unchanged(
            unreachable_step, "2026-12-10T21:10:00+08:00", "UNREACHABLE_RETURN_BOX"
        )


if __name__ == "__main__":
    unittest.main()
