#!/usr/bin/env python3
"""v0.4 Ch.39/40 -- ordinary daily stow and retrieve, owned by universal matter.

The physical primitive already existed (``PLACE_OR_MOVE`` with a real
``parent_id`` and ``capacity_slots``).  This module proves the *ordinary daily
choice* exposes it generically and that the physical result survives a fresh
runtime read:

* a real reachable object goes into a reachable configured container with a free
  interior slot, chosen from the ordinary candidate collection -- no item or
  container name is consulted;
* the same generic ``PLACE_OR_MOVE`` later takes that exact object back out;
* occupancy is derived live from the owner's children/parent rows (there is no
  second counter), a full container is never offered, and a capacity change
  between observation and execution is refused by the owner with zero writes;
* a fresh read of the state file (and a carried container projection) keeps the
  real relationship and its effective location.

Run: ``python -B -m unittest tests.test_v08_daily_generic_container_storage -v``.
"""

from __future__ import annotations

import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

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
from components.world.scripts import v08_universal_matter as engine  # noqa: E402

T0 = "2026-12-11T09:00:00+08:00"
#: Next day -- read the same persisted rows back after a real settle.
T1 = "2026-12-12T09:00:00+08:00"


class GenericContainerStorageDailyTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="v08-generic-container-")
        self.root = Path(self._tmp.name)
        (self.root / "phone").mkdir(parents=True, exist_ok=True)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    # -- seeding and owner/Life driving ----------------------------------

    def _seed(
        self,
        *,
        container_id: str,
        container_label: str,
        container_kind: str,
        capacity: int,
        object_id: str,
        object_label: str,
        object_kind: str,
    ) -> None:
        """A temporary instance with exactly two owner rows (no defaults)."""

        state = engine._default_state()
        state["matter_objects"] = {
            container_id: engine._object_row(
                container_id,
                container_label,
                item_kind=container_kind,
                parent_id="home_desk",
                capacity_slots=capacity,
            ),
            object_id: engine._object_row(
                object_id,
                object_label,
                item_kind=object_kind,
                parent_id="home_desk",
            ),
        }
        engine._atomic_write_state(self.root, state)

    def _collect(self, *, now: str = T0) -> dict[str, Any]:
        return bridge.collect_v02_v03_loop_candidates(self.root, now_iso=now)

    @staticmethod
    def _refs(collected: Any) -> list[str]:
        return [
            str(desc.get("source_ref") or "")
            for desc in (collected.get("descriptors") or {}).values()
            if isinstance(desc, dict)
        ]

    def _find_ref(self, collected: Any, prefix: str, *needles: str) -> str:
        for ref in self._refs(collected):
            if ref.startswith(prefix) and all(needle in ref for needle in needles):
                return ref
        self.fail("missing candidate %s%s in %s" % (prefix, needles, self._refs(collected)))

    def _event(self, collected: Any, source_ref: str, decision_id: str) -> dict[str, Any]:
        event = bridge.v02_v03_round_event_for_selected_candidate(
            collected, source_ref, decision_id=decision_id
        )
        self.assertIsInstance(event, dict, source_ref)
        return event

    def _settle(self, event: dict[str, Any], *, now: str = T0) -> dict[str, Any]:
        return bridge.settle_v02_v03_round_consequences(self.root, event, now_iso=now)

    def _view(self, *, now: str = T0) -> dict[str, Any]:
        # Every call re-reads the persisted owner state from disk: this is the
        # same zero-write projection a fresh runtime process would get.
        return engine.read_matter_space_view(self.root, actor_side="subject", now_iso=now)

    def _obj(self, object_id: str, *, now: str = T0) -> dict[str, Any]:
        for row in self._view(now=now)["objects"]:
            if row["object_id"] == object_id:
                return row
        self.fail("object not in view: %s" % object_id)

    def _raw_state(self) -> dict[str, Any]:
        return engine._read_state_zero_write(self.root)

    # -- one generic stow/retrieve round ----------------------------------

    def _run_stow_retrieve(
        self,
        *,
        container_id: str,
        container_label: str,
        container_kind: str,
        capacity: int,
        object_id: str,
        object_label: str,
        object_kind: str,
    ) -> dict[str, Any]:
        self._seed(
            container_id=container_id,
            container_label=container_label,
            container_kind=container_kind,
            capacity=capacity,
            object_id=object_id,
            object_label=object_label,
            object_kind=object_kind,
        )

        # 1. The ordinary daily menu offers putting the real object into the real
        #    container with room, using the generic PLACE_OR_MOVE step.
        collected = self._collect()
        stow_ref = self._find_ref(collected, "v08_matter:put_in:", container_id, object_id)
        stow_event = self._event(collected, stow_ref, "container-stow-1")
        self.assertEqual(stow_event["action_kind"], "OPEN_MATTER_ACT")
        self.assertEqual(
            stow_event["open_act_payload"]["steps"][0],
            {"op": "PLACE_OR_MOVE", "object_id": object_id, "target_parent_id": container_id},
        )
        stowed = self._settle(stow_event)
        self.assertEqual(stowed["status"], "APPLIED", stowed)

        inside_object = self._obj(object_id)
        inside_container = self._obj(container_id)
        self.assertEqual(inside_object["parent_id"], container_id)
        self.assertEqual(inside_object["placement_relation"], "inside")
        self.assertEqual(inside_object["effective_zone_id"], "home_desk")
        self.assertEqual(inside_container["occupancy"], 1)
        self.assertEqual(inside_container["children_ids"], [object_id])
        # Persisted, not an in-memory effect.
        raw_parent = self._raw_state()["matter_objects"][object_id]["parent_id"]
        self.assertEqual(raw_parent, container_id)

        # 2. Replaying the same committed choice neither duplicates nor loses it.
        replay = self._settle(copy.deepcopy(stow_event))
        self.assertTrue(replay.get("already_applied"), replay)
        self.assertEqual(self._obj(object_id)["parent_id"], container_id)
        self.assertEqual(self._obj(container_id)["occupancy"], 1)

        # 3. The next ordinary round offers taking that same object back out.
        collected_next = self._collect(now=T1)
        take_ref = self._find_ref(
            collected_next, "v08_matter:take_out:", container_id, object_id
        )
        take_event = self._event(collected_next, take_ref, "container-take-1")
        self.assertEqual(
            take_event["open_act_payload"]["steps"][0]["op"], "PLACE_OR_MOVE"
        )
        taken = self._settle(take_event, now=T1)
        self.assertEqual(taken["status"], "APPLIED", taken)
        self.assertEqual(self._obj(object_id, now=T1)["parent_id"], "home_desk")
        self.assertEqual(self._obj(container_id, now=T1)["occupancy"], 0)
        self.assertEqual(self._obj(container_id, now=T1)["children_ids"], [])

        return {
            "stow_payload": copy.deepcopy(stow_event["open_act_payload"]),
            "take_payload": copy.deepcopy(take_event["open_act_payload"]),
            "inside_occupancy": inside_container["occupancy"],
        }

    # -- 1 ---------------------------------------------------------------
    def test_01_stow_then_retrieve_one_ordinary_round(self) -> None:
        result = self._run_stow_retrieve(
            container_id="woven_basket_01",
            container_label="藤编收纳篮",
            container_kind="everyday",
            capacity=2,
            object_id="spare_spool_01",
            object_label="备用线轴",
            object_kind="tool",
        )
        self.assertEqual(result["inside_occupancy"], 1)
        self.assertEqual(result["stow_payload"]["steps"][0]["op"], "PLACE_OR_MOVE")
        self.assertEqual(result["take_payload"]["steps"][0]["op"], "PLACE_OR_MOVE")

    # -- 2 ---------------------------------------------------------------
    def test_02_second_named_fixture_uses_the_same_generic_operation(self) -> None:
        # Different ids, labels and item kinds: no name/id/kind branch is involved.
        result = self._run_stow_retrieve(
            container_id="ceramic_tin_02",
            container_label="旧茶叶罐",
            container_kind="vessel",
            capacity=3,
            object_id="folded_slip_02",
            object_label="折起的小纸条",
            object_kind="paper",
        )
        self.assertEqual(result["inside_occupancy"], 1)
        self.assertEqual(result["stow_payload"]["steps"][0]["op"], "PLACE_OR_MOVE")
        self.assertEqual(result["take_payload"]["steps"][0]["op"], "PLACE_OR_MOVE")

    # -- 3 ---------------------------------------------------------------
    def test_03_full_container_is_not_offered_and_stale_choice_is_refused(self) -> None:
        # A container already at capacity is never offered as a stow target.
        state = engine._default_state()
        closed_box = engine._object_row(
            "closed_box_03", "合上的小盒", item_kind="everyday",
            parent_id="home_desk", capacity_slots=2,
        )
        closed_box["open_state"] = "closed"
        state["matter_objects"] = {
            "full_box_03": engine._object_row(
                "full_box_03", "装满的小铁盒", item_kind="everyday",
                parent_id="home_desk", capacity_slots=1,
            ),
            "pebble_03": engine._object_row(
                "pebble_03", "鹅卵石", item_kind="everyday", parent_id="full_box_03",
            ),
            "closed_box_03": closed_box,
            "spare_ring_03": engine._object_row(
                "spare_ring_03", "备用小环", item_kind="tool", parent_id="home_desk",
            ),
        }
        engine._atomic_write_state(self.root, state)
        collected = self._collect()
        self.assertEqual(
            [ref for ref in self._refs(collected)
             if ref.startswith("v08_matter:put_in:")
             and ("full_box_03" in ref or "closed_box_03" in ref)],
            [],
        )

        # Observe a legal choice on a container with one free slot, then really
        # fill that slot before the choice is executed.
        self._seed(
            container_id="tight_box_03",
            container_label="绷紧的小盒",
            container_kind="everyday",
            capacity=1,
            object_id="spare_ring_03",
            object_label="备用小环",
            object_kind="tool",
        )
        collected = self._collect()
        stow_ref = self._find_ref(
            collected, "v08_matter:put_in:", "tight_box_03", "spare_ring_03"
        )
        stale_event = self._event(collected, stow_ref, "container-stale-1")

        raw = self._raw_state()
        raw["matter_objects"]["occupant_03"] = engine._object_row(
            "occupant_03", "先占的小物", item_kind="everyday", parent_id="tight_box_03",
        )
        engine._atomic_write_state(self.root, raw)

        before = copy.deepcopy(self._raw_state()["matter_objects"])
        refused = self._settle(stale_event)
        self.assertEqual(refused["status"], "REFUSED", refused)
        self.assertEqual(refused.get("reason_code"), "CAPACITY_FULL", refused)
        after = self._raw_state()["matter_objects"]

        # Nothing moved on the refused path: the object stays put and the
        # occupant/occupancy are untouched.
        self.assertEqual(after["spare_ring_03"]["parent_id"], "home_desk")
        self.assertEqual(after["occupant_03"]["parent_id"], "tight_box_03")
        self.assertEqual(
            sorted(oid for oid, row in after.items()
                   if str(row.get("parent_id") or "") == "tight_box_03"),
            ["occupant_03"],
        )
        self.assertEqual(
            {oid: row["parent_id"] for oid, row in before.items()},
            {oid: row["parent_id"] for oid, row in after.items()},
        )

    # -- 4 ---------------------------------------------------------------
    def test_04_carried_container_contents_follow_effective_location(self) -> None:
        state = engine._default_state()
        state["matter_objects"] = {
            "carried_basket_04": engine._object_row(
                "carried_basket_04", "随身藤篮", item_kind="everyday",
                parent_id="home_desk", capacity_slots=2,
            ),
            "carried_spool_04": engine._object_row(
                "carried_spool_04", "随身线轴", item_kind="tool",
                parent_id="carried_basket_04",
            ),
        }
        engine._atomic_write_state(self.root, state)
        world_dir = self.root / "world"
        world_dir.mkdir(parents=True, exist_ok=True)
        (world_dir / "v04_neighborhood_state.json").write_text(
            json.dumps(
                {
                    "journey": {
                        "state": "in_transit",
                        "current_place_id": "",
                        "carried_item_ids": ["carried_basket_04"],
                    }
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

        spool = self._obj("carried_spool_04")
        # The child row still names its real parent; only the projection derives
        # the carrier chain and effective place.
        self.assertEqual(spool["parent_id"], "carried_basket_04")
        self.assertTrue(spool["carried_on_journey"])
        self.assertEqual(spool["effective_place_id"], "in_transit")
        self.assertIn("carried_basket_04", spool["carrier_chain"])


if __name__ == "__main__":
    unittest.main()
