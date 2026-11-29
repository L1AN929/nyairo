#!/usr/bin/env python3
"""Wave 35 Ch.132: 4-slot zero-todo desk staging tray + cross-store cup-stationery linkage.

Coverage:
1. ``stance_containment_view``:
   - 6th default open container ``desk_staging_tray`` (capacity=4, portable=False, drinkware=False);
   - 100% zero-write GET on empty dir AND legacy 5-container save (non-destructive in-memory backfill);
   - ``enters_todo=False``, ``clutter_penalty=0``, ``calm_staging_note_cn`` on ``desk_staging_tray``;
   - ``drinkware=True`` holding ``writing_tool``/``stationery`` projects ``occupied_for_drink=True``,
     ``drink_blocker_code="CUP_OCCUPIED_BY_STATIONERY"``, ``drink_hint_cn``.
2. ``v08_universal_matter``:
   - ``home_staging_corner`` removed from ``tidy_zones``: filling all 4 slots (even with a used vessel)
     never triggers ``MATTER_USED_OR_CLUTTERED`` todo candidate and never incurs clutter penalty;
   - ``_project_staging_corner`` fixes ``capacity_slots=4``, returns ``enters_todo=False``,
     ``clutter_penalty=0``, ``full_hint_cn`` and preserves ``note_cn``;
   - 5th placement into ``home_staging_corner`` raises 409 ``CAPACITY_FULL`` with calm Chinese message;
   - ``_apply_clean`` preserves ``CONTAINER_NOT_EMPTY`` for internal matter children, and raises
     409 ``CUP_OCCUPIED_BY_STATIONERY`` when an empty-in-matter vessel is occupied by stationery in
     cross-store ``stance_containment`` / ``personal_objects_taxonomy``.
3. ``somatic_comfort_view``:
   - ``is_cup_occupied_by_stationery`` zero-write cross-checks all 3 stores
     (``stance_containment`` + ``personal_objects_taxonomy`` + ``world/v08_matter_space.json``);
   - ``offer(slot="drink")`` with occupied ``bound_item`` or ``container_id`` returns 409
     ``CUP_OCCUPIED_BY_STATIONERY`` with ``remedy_hint_cn`` and ``changes_relationship=False``;
   - ``use_spare_cup=True`` or an empty spare cup ID passes with 200 and ``changes_relationship=False``;
   - Generic ``offer(slot="drink")`` without ``bound_item``/``container_id`` keeps 200 and attaches
     ``desk_cup_occupied=True`` + ``remedy_hint_cn`` + ``changes_relationship=False``;
   - ``emotional_tension.json`` is never created or mutated.
4. Security & Hygiene:
   - Unified Forget Barrier (blocked entity & fail_closed) respected with 0 writes;
   - Symlink state files ignored safely on read;
   - Pure LF, no UTF-8 BOM, 0 ``unicode.So`` emoji, ``llm_calls == 0``.

Run: ``python -B -m unittest tests.test_w35_cup_stationery_staging_tray -v``.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
import tempfile
import unicodedata
import unittest
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
for _entry in (
    str(ROOT),
    str(ROOT / "components"),
    str(ROOT / "components" / "life" / "scripts"),
    str(ROOT / "components" / "world" / "scripts"),
    str(ROOT / "components" / "world" / "service"),
    str(ROOT / "components" / "phone"),
    str(ROOT / "tests"),
):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

from components.world.scripts import v08_universal_matter as engine  # noqa: E402
from components.world.scripts import personal_objects_taxonomy as pot  # noqa: E402
from components.phone import stance_containment_view as sc_view  # noqa: E402
from components.phone import somatic_comfort_view as somatic_view  # noqa: E402

T0 = "2026-11-16T09:00:00+08:00"
T1 = "2026-11-16T09:10:00+08:00"


def _snapshot(root: Path) -> dict[str, tuple[int, int, str]]:
    snap: dict[str, tuple[int, int, str]] = {}
    if not root.exists():
        return snap
    for path in sorted(root.rglob("*")):
        rel = str(path.relative_to(root)).replace("\\", "/")
        stat = path.lstat()
        if path.is_file() and not path.is_symlink():
            snap[rel] = (
                int(stat.st_size),
                int(stat.st_mtime_ns),
                hashlib.sha256(path.read_bytes()).hexdigest(),
            )
        else:
            snap[rel] = (0, int(stat.st_mtime_ns), "dir")
    return snap


def _write_json(path: Path, doc: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(doc, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


class W35CupStationeryStagingTrayTest(unittest.TestCase):
    """End-to-end verification for Wave 35 Ch.132."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="w35-matter-cup-")
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _put_pen_in_mug_stance(self) -> None:
        res = sc_view.apply_stance_containment_action(
            self.root,
            {
                "action": "pick_and_put_in_container",
                "item_id": "fountain_pen",
                "container_id": "ceramic_mug",
                "hand_slot": "right_hand",
            },
            now=T0,
            subject_view=True,
        )
        self.assertTrue(res["ok"])

    # -- 1. Zero-write GET & 6th default container desk_staging_tray -----

    def test_01_default_containers_and_zero_write_get(self) -> None:
        defaults = sc_view._default_containers()
        self.assertEqual(len(defaults), 6)
        tray_def = defaults[5]
        self.assertEqual(tray_def["container_id"], "desk_staging_tray")
        self.assertEqual(tray_def["label"], "桌角四格暂放盘")
        self.assertEqual(tray_def["place_id"], "study_desk")
        self.assertEqual(tray_def["room_id"], "study_room")
        self.assertEqual(tray_def["capacity"], 4)
        self.assertEqual(
            tray_def["accepted_classes"],
            ["writing_tool", "stationery", "eyewear", "keys", "small_item"],
        )
        self.assertEqual(tray_def["open_state"], "open_top")
        self.assertEqual(tray_def["contents_visibility"], "open_top")
        self.assertIs(tray_def["portable"], False)
        self.assertIs(tray_def["drinkware"], False)

        # 100% zero-write GET on empty directory (both subject & partner views)
        before = _snapshot(self.root)
        subj_view = sc_view.read_stance_containment(self.root, now=T0, subject_view=True)
        part_view = sc_view.read_stance_containment(self.root, now=T0, subject_view=False)
        self.assertEqual(_snapshot(self.root), before)
        self.assertFalse((self.root / "phone").exists())
        self.assertFalse((self.root / "life").exists())

        for view_doc in (subj_view, part_view):
            containers = view_doc["object_containment"]["containers"]
            tray = next((c for c in containers if c["container_id"] == "desk_staging_tray"), None)
            self.assertIsNotNone(tray)
            assert tray is not None
            self.assertEqual(tray["capacity"], 4)
            self.assertEqual(tray["occupied_slots"], 0)
            self.assertEqual(tray["remaining_capacity"], 4)
            self.assertIs(tray["portable"], False)
            self.assertIs(tray["drinkware"], False)
            self.assertIs(tray["enters_todo"], False)
            self.assertEqual(tray["clutter_penalty"], 0)
            self.assertEqual(tray["calm_staging_note_cn"], "顺手暂放，不进待办也不算乱")

    def test_02_legacy_save_backfills_desk_staging_tray_zero_write(self) -> None:
        # Simulate a legacy save with only the original 5 containers (no desk_staging_tray)
        legacy_state = sc_view.default_stance_containment_state()
        legacy_state["revision"] = 3
        legacy_state["updated_at"] = T0
        legacy_state["containment_domain"]["containers"] = [
            c for c in legacy_state["containment_domain"]["containers"]
            if c["container_id"] != "desk_staging_tray"
        ]
        self.assertEqual(len(legacy_state["containment_domain"]["containers"]), 5)
        sc_path = sc_view.stance_containment_state_path(self.root)
        _write_json(sc_path, legacy_state)

        before = _snapshot(self.root)
        projected = sc_view.read_stance_containment(self.root, now=T0, subject_view=True)
        # GET must be 100% zero-write: legacy JSON file bytes and mtime untouched!
        self.assertEqual(_snapshot(self.root), before)

        containers = projected["object_containment"]["containers"]
        tray = next((c for c in containers if c["container_id"] == "desk_staging_tray"), None)
        self.assertIsNotNone(tray)
        assert tray is not None
        self.assertEqual(tray["capacity"], 4)
        self.assertIs(tray["enters_todo"], False)
        self.assertEqual(tray["clutter_penalty"], 0)
        self.assertEqual(tray["calm_staging_note_cn"], "顺手暂放，不进待办也不算乱")

        # Confirm on-disk file still only had the 5 containers after GET
        raw_disk = json.loads(sc_path.read_text(encoding="utf-8"))
        self.assertEqual(len(raw_disk["containment_domain"]["containers"]), 5)

        # Filling 4 items into desk_staging_tray on legacy save works cleanly, 5th triggers CONTAINER_FULL
        desk_items = ["fountain_pen", "gel_pen", "sketch_pencil", "brass_bookmark"]
        for iid in desk_items:
            res = sc_view.apply_stance_containment_action(
                self.root,
                {"action": "pick_and_put_in_container", "item_id": iid, "container_id": "desk_staging_tray"},
                now=T0,
                subject_view=True,
            )
            self.assertTrue(res["ok"])
            self.assertTrue(res["placed_in_container"])

        res_5th = sc_view.apply_stance_containment_action(
            self.root,
            {"action": "pick_and_put_in_container", "item_id": "memo_clip", "container_id": "desk_staging_tray"},
            now=T0,
            subject_view=True,
        )
        self.assertFalse(res_5th["ok"])
        self.assertEqual(res_5th["status"], "partial_completed")
        self.assertTrue(res_5th["partial_completed"])
        self.assertFalse(res_5th["rolled_back"])
        self.assertEqual(res_5th["reason_code"], "CONTAINER_FULL")
        tray_full = next(
            c for c in res_5th["object_containment"]["containers"]
            if c["container_id"] == "desk_staging_tray"
        )
        self.assertTrue(tray_full["is_full"])
        self.assertIs(tray_full["enters_todo"], False)
        self.assertEqual(tray_full["clutter_penalty"], 0)

    # -- 2. Staging corner: 4 slots never enter todo, warm refusal -------

    def test_03_staging_corner_full_zero_todo_and_calm_refusal(self) -> None:
        # Move one default desk item into home_staging_corner so home_desk has free slots (3/4),
        # while home_staging_corner gets completely filled (4/4) including a used vessel.
        engine.compose_open_act(
            self.root,
            {
                "intent_cn": "把一支笔先放到暂放角",
                "steps": [{
                    "op": "PLACE_OR_MOVE",
                    "object_id": "pen_01",
                    "target_parent_id": "home_staging_corner",
                }],
            },
            now_iso=T0,
        )
        for idx in range(2):
            engine.compose_open_act(
                self.root,
                {
                    "intent_cn": f"暂放小物{idx}",
                    "steps": [{
                        "op": "INTRODUCE_ITEM",
                        "object_id": f"tray_item_{idx}",
                        "label_cn": f"桌角小物{idx}",
                        "item_kind": "everyday",
                        "target_parent_id": "home_staging_corner",
                    }],
                },
                now_iso=T0,
            )
        engine.compose_open_act(
            self.root,
            {
                "intent_cn": "把一只小杯也暂放桌角",
                "steps": [{
                    "op": "INTRODUCE_ITEM",
                    "object_id": "staging_used_cup",
                    "label_cn": "用过的玻璃杯",
                    "item_kind": "vessel",
                    "target_parent_id": "home_staging_corner",
                    "capacity_slots": 1,
                }],
            },
            now_iso=T0,
        )
        # Mark staging_used_cup as used directly in persisted state to prove tidy_zones ignores home_staging_corner
        mpath = engine.state_path(self.root)
        mstate = json.loads(mpath.read_text(encoding="utf-8"))
        mstate["matter_objects"]["staging_used_cup"]["cleanliness"] = "used"
        _write_json(mpath, mstate)

        before = _snapshot(self.root)
        view = engine.read_matter_space_view(self.root, now_iso=T0)
        candidates = engine.scan_matter_opportunities_zero_write(self.root, now_iso=T0)
        self.assertEqual(_snapshot(self.root), before)

        sc = view["staging_corner"]
        self.assertEqual(sc["capacity_slots"], 4)
        self.assertEqual(sc["occupied_slots"], 4)
        self.assertEqual(sc["free_slots"], 0)
        self.assertTrue(sc["is_full"])
        self.assertIs(sc["enters_todo"], False)
        self.assertEqual(sc["clutter_penalty"], 0)
        self.assertEqual(sc["obligation_debt"], 0)
        self.assertIs(sc["messy_guilt"], False)
        self.assertEqual(sc["note_cn"], "暂放角已经放满，先挪开一件再放新东西")
        self.assertEqual(sc["full_hint_cn"], "桌角暂放盘已放满 4 件小物，先挪开一件就能搁下")

        # Full home_staging_corner must NEVER emit MATTER_USED_OR_CLUTTERED
        bases = [c.get("availability_basis") for c in candidates]
        self.assertNotIn("MATTER_USED_OR_CLUTTERED", bases)

        # 5th placement into home_staging_corner triggers calm refusal (409 CAPACITY_FULL)
        with self.assertRaises(engine.V08MatterError) as ctx:
            engine.compose_open_act(
                self.root,
                {
                    "intent_cn": "再放第五件小物",
                    "steps": [{
                        "op": "INTRODUCE_ITEM",
                        "object_id": "tray_item_5",
                        "label_cn": "第五件小物",
                        "item_kind": "everyday",
                        "target_parent_id": "home_staging_corner",
                    }],
                },
                now_iso=T0,
            )
        self.assertEqual(ctx.exception.reason_code, "CAPACITY_FULL")
        self.assertEqual(ctx.exception.status_code, 409)
        self.assertIn("桌角暂放盘已放满 4 件小物，先挪开一件就能搁下", ctx.exception.message)

    # -- 3. Drinkware projection + cross-store 3-source occupancy --------

    def test_04_drinkware_projection_and_three_source_occupancy_zero_write(self) -> None:
        # Initially unoccupied across all 3 stores (zero-write)
        before_empty = _snapshot(self.root)
        self.assertFalse(somatic_view.is_cup_occupied_by_stationery(self.root, "ceramic_mug"))
        self.assertEqual(_snapshot(self.root), before_empty)

        # Source 1: stance_containment.json
        self._put_pen_in_mug_stance()
        before1 = _snapshot(self.root)
        proj = sc_view.read_stance_containment(self.root, now=T0, subject_view=True)
        self.assertTrue(somatic_view.is_cup_occupied_by_stationery(self.root, "ceramic_mug"))
        self.assertEqual(_snapshot(self.root), before1)

        mug = next(
            c for c in proj["object_containment"]["containers"]
            if c["container_id"] == "ceramic_mug"
        )
        self.assertIs(mug["drinkware"], True)
        self.assertIs(mug["occupied_for_drink"], True)
        self.assertEqual(mug["drink_blocker_code"], "CUP_OCCUPIED_BY_STATIONERY")
        self.assertEqual(mug["drink_hint_cn"], "正插着笔，倒水需先取出或换只空杯")

        # Source 2: personal_objects_taxonomy (isolated root)
        root2 = self.root / "src2_tax"
        root2.mkdir()
        pot.register_or_repurpose_object(root2, object_id="ceramic_mug", operation_key="w35-reg-mug", now_iso=T0)
        pot.store_item_in_object(
            root2,
            object_id="ceramic_mug",
            item_label_cn="水彩笔",
            item_kind="stationery",
            operation_key="w35-store-pen",
            now_iso=T0,
        )
        before2 = _snapshot(root2)
        self.assertTrue(somatic_view.is_cup_occupied_by_stationery(root2, "ceramic_mug"))
        self.assertEqual(_snapshot(root2), before2)

        # Source 3: world/v08_matter_space.json non-drink child (isolated root)
        root3 = self.root / "src3_matter"
        root3.mkdir()
        engine.compose_open_act(
            root3,
            {
                "intent_cn": "在餐桌放一只粗陶马克杯并插进水彩笔",
                "steps": [
                    {
                        "op": "INTRODUCE_ITEM",
                        "object_id": "ceramic_mug",
                        "label_cn": "粗陶马克杯",
                        "item_kind": "vessel",
                        "target_parent_id": "dining_table",
                        "capacity_slots": 2,
                    },
                    {
                        "op": "INTRODUCE_ITEM",
                        "object_id": "brush_01",
                        "label_cn": "勾线画笔",
                        "item_kind": "tool",
                        "target_parent_id": "ceramic_mug",
                    },
                ],
            },
            now_iso=T0,
        )
        before3 = _snapshot(root3)
        self.assertTrue(somatic_view.is_cup_occupied_by_stationery(root3, "ceramic_mug"))
        self.assertEqual(_snapshot(root3), before3)

        # A drink child inside a cup does NOT count as stationery occupancy
        root4 = self.root / "src4_drink_only"
        root4.mkdir()
        engine.compose_open_act(
            root4,
            {
                "intent_cn": "杯里只装温茶",
                "steps": [
                    {
                        "op": "INTRODUCE_ITEM",
                        "object_id": "tea_cup_01",
                        "label_cn": "茶杯",
                        "item_kind": "vessel",
                        "target_parent_id": "dining_table",
                        "capacity_slots": 2,
                    },
                    {
                        "op": "INTRODUCE_ITEM",
                        "object_id": "warm_tea_01",
                        "label_cn": "温茶",
                        "item_kind": "drink",
                        "target_parent_id": "tea_cup_01",
                    },
                ],
            },
            now_iso=T0,
        )
        self.assertFalse(somatic_view.is_cup_occupied_by_stationery(root4, "tea_cup_01"))

    # -- 4. Wash-cup interception (precedence + cross-store) -------------

    def test_05_clean_vessel_blocks_cross_store_stationery_and_preserves_internal_rule(self) -> None:
        # A) Internal matter child still yields CONTAINER_NOT_EMPTY (legacy contract preserved)
        engine.compose_open_act(
            self.root,
            {
                "intent_cn": "画笔放进默认白瓷杯",
                "steps": [{"op": "PLACE_OR_MOVE", "object_id": "pen_01", "target_parent_id": "ceramic_cup_01"}],
            },
            now_iso=T0,
        )
        with self.assertRaises(engine.V08MatterError) as internal_ctx:
            engine.compose_open_act(
                self.root,
                {
                    "intent_cn": "洗白瓷杯",
                    "steps": [{"op": "CLEAN_SURFACE_OR_VESSEL", "target_id": "ceramic_cup_01", "helper_object_id": "kitchen_sink"}],
                },
                now_iso=T0,
            )
        self.assertEqual(internal_ctx.exception.reason_code, "CONTAINER_NOT_EMPTY")

        # B) Cross-store stationery in stance_containment blocks washing ceramic_mug with CUP_OCCUPIED_BY_STATIONERY
        self._put_pen_in_mug_stance()
        engine.compose_open_act(
            self.root,
            {
                "intent_cn": "把粗陶马克杯拿到水槽边",
                "steps": [{
                    "op": "INTRODUCE_ITEM",
                    "object_id": "ceramic_mug",
                    "label_cn": "粗陶马克杯",
                    "item_kind": "vessel",
                    "target_parent_id": "kitchen_sink",
                    "capacity_slots": 2,
                }],
            },
            now_iso=T0,
        )
        with self.assertRaises(engine.V08MatterError) as cross_ctx:
            engine.compose_open_act(
                self.root,
                {
                    "intent_cn": "洗粗陶马克杯",
                    "steps": [{"op": "CLEAN_SURFACE_OR_VESSEL", "target_id": "ceramic_mug"}],
                },
                now_iso=T0,
            )
        self.assertEqual(cross_ctx.exception.reason_code, "CUP_OCCUPIED_BY_STATIONERY")
        self.assertEqual(cross_ctx.exception.status_code, 409)
        self.assertEqual(
            cross_ctx.exception.message,
            "杯子里还插着画笔或小物，得先腾出来才能洗杯子",
        )

        # Taking pen out of ceramic_mug in stance_containment unblocks washing cleanly
        sc_view.apply_stance_containment_action(
            self.root,
            {"action": "take_from_container", "item_id": "fountain_pen", "container_id": "ceramic_mug"},
            now=T1,
            subject_view=True,
        )
        sc_view.apply_stance_containment_action(
            self.root,
            {"action": "place_on_surface", "item_id": "fountain_pen", "place_id": "study_desk"},
            now=T1,
            subject_view=True,
        )
        washed = engine.compose_open_act(
            self.root,
            {
                "intent_cn": "腾空后再洗粗陶马克杯",
                "steps": [{"op": "CLEAN_SURFACE_OR_VESSEL", "target_id": "ceramic_mug"}],
            },
            now_iso=T1,
        )
        self.assertEqual(washed["status"], "applied")

    # -- 5. Drink offer 409 + spare cup bypass + no relationship change --

    def test_06_offer_drink_409_spare_cup_generic_and_zero_tension_touch(self) -> None:
        # Seed emotional_tension.json to verify it is NEVER touched or modified
        tension_path = self.root / "phone" / "emotional_tension.json"
        _write_json(tension_path, {"schema_version": 1, "active_rupture": {"id": "rup-1"}})
        tension_before = hashlib.sha256(tension_path.read_bytes()).hexdigest()

        self._put_pen_in_mug_stance()

        # 1) Explicit bound_item=ceramic_mug -> 409 CUP_OCCUPIED_BY_STATIONERY + changes_relationship=False
        code_bound, body_bound = somatic_view.mutate_somatic_comfort_view(
            self.root,
            {
                "action": "offer",
                "slot": "drink",
                "kind": "warm_water",
                "position": "desk_side",
                "bound_item": {"item_instance_id": "ceramic_mug", "label": "粗陶马克杯"},
            },
            actor_side="partner",
            now_iso=T0,
        )
        self.assertEqual(code_bound, 409)
        self.assertEqual(body_bound["reason_code"], "CUP_OCCUPIED_BY_STATIONERY")
        self.assertEqual(
            body_bound["remedy_hint_cn"],
            "粗陶马克杯里还插着笔，先把笔拿出来，或者换备用空杯倒水吧",
        )
        self.assertIs(body_bound["changes_relationship"], False)

        # 2) Explicit container_id=ceramic_mug -> 409 CUP_OCCUPIED_BY_STATIONERY
        code_cid, body_cid = somatic_view.mutate_somatic_comfort_view(
            self.root,
            {
                "action": "offer",
                "slot": "drink",
                "kind": "hot_tea",
                "position": "desk_side",
                "container_id": "ceramic_mug",
            },
            actor_side="her",
            now_iso=T0,
        )
        self.assertEqual(code_cid, 409)
        self.assertEqual(body_cid["reason_code"], "CUP_OCCUPIED_BY_STATIONERY")
        self.assertIs(body_cid["changes_relationship"], False)

        # 3) Cross-store matter occupancy also blocks offer(bound_item=matter_cup)
        engine.compose_open_act(
            self.root,
            {
                "intent_cn": "把画笔放进备用玻璃杯",
                "steps": [
                    {
                        "op": "INTRODUCE_ITEM",
                        "object_id": "matter_cup_02",
                        "label_cn": "玻璃水杯",
                        "item_kind": "vessel",
                        "target_parent_id": "dining_table",
                        "capacity_slots": 2,
                    },
                    {
                        "op": "INTRODUCE_ITEM",
                        "object_id": "pencil_09",
                        "label_cn": "炭笔",
                        "item_kind": "tool",
                        "target_parent_id": "matter_cup_02",
                    },
                ],
            },
            now_iso=T0,
        )
        code_m, body_m = somatic_view.mutate_somatic_comfort_view(
            self.root,
            {
                "action": "offer",
                "slot": "drink",
                "kind": "warm_water",
                "position": "desk_side",
                "bound_item": {"item_instance_id": "matter_cup_02", "label": "玻璃水杯"},
            },
            actor_side="partner",
            now_iso=T0,
        )
        self.assertEqual(code_m, 409)
        self.assertEqual(body_m["reason_code"], "CUP_OCCUPIED_BY_STATIONERY")
        self.assertIs(body_m["changes_relationship"], False)

        # 4) Generic offer without bound_item/container_id -> 200 with desk_cup_occupied hint & changes_relationship=False
        code_gen, body_gen = somatic_view.mutate_somatic_comfort_view(
            self.root,
            {
                "action": "offer",
                "slot": "drink",
                "kind": "warm_water",
                "position": "desk_side",
            },
            actor_side="partner",
            now_iso=T0,
        )
        self.assertEqual(code_gen, 200)
        self.assertIs(body_gen.get("desk_cup_occupied"), True)
        self.assertEqual(
            body_gen.get("remedy_hint_cn"),
            "桌边粗陶马克杯里正插着笔，已改用备用空杯递上温水",
        )
        self.assertIs(body_gen.get("changes_relationship"), False)

        # 5) use_spare_cup=True bypasses occupied ceramic_mug (and empty spare_cup_id passes)
        code_spare, body_spare = somatic_view.mutate_somatic_comfort_view(
            self.root,
            {
                "action": "offer",
                "slot": "drink",
                "kind": "hot_tea",
                "position": "desk_side",
                "bound_item": {"item_instance_id": "ceramic_mug", "label": "粗陶马克杯"},
                "use_spare_cup": True,
                "spare_cup_id": "spare_glass_cup",
            },
            actor_side="partner",
            now_iso=T1,
        )
        self.assertEqual(code_spare, 200)
        self.assertIs(body_spare.get("changes_relationship"), False)
        self.assertEqual(body_spare["offer"]["bound_item_instance_id"], "spare_glass_cup")

        # 6) use_spare_cup=True with an occupied spare_cup_id is still refused with 409
        code_bad_spare, body_bad_spare = somatic_view.mutate_somatic_comfort_view(
            self.root,
            {
                "action": "offer",
                "slot": "drink",
                "kind": "warm_water",
                "position": "desk_side",
                "bound_item": {"item_instance_id": "ceramic_mug", "label": "粗陶马克杯"},
                "use_spare_cup": True,
                "spare_cup_id": "matter_cup_02",
            },
            actor_side="partner",
            now_iso=T1,
        )
        self.assertEqual(code_bad_spare, 409)
        self.assertEqual(body_bad_spare["reason_code"], "CUP_OCCUPIED_BY_STATIONERY")
        self.assertIs(body_bad_spare["changes_relationship"], False)

        # Verify emotional_tension.json was NEVER touched
        self.assertEqual(
            hashlib.sha256(tension_path.read_bytes()).hexdigest(),
            tension_before,
        )

    # -- 6. Unified Forget Barrier (blocked entity & fail_closed) --------

    def test_07_unified_forget_barrier_blocks_and_fail_closed_zero_write(self) -> None:
        self._put_pen_in_mug_stance()
        self.assertTrue(somatic_view.is_cup_occupied_by_stationery(self.root, "ceramic_mug"))

        # Place fountain_pen under a real Forget hold in governance/v02_representation_lease_forget_state.json
        rlf_path = self.root / "governance" / "v02_representation_lease_forget_state.json"
        _write_json(
            rlf_path,
            {
                "schema_version": 1,
                "holds": {
                    "hold-pen-1": {
                        "hold_id": "hold-pen-1",
                        "status": "HOLD_PENDING_SCOPE_CLARIFICATION",
                        "read_blocked": True,
                        "scoped_source_ids": ["fountain_pen"],
                    }
                },
                "sources": {},
                "derivations": {},
                "artifacts": {},
                "forget_cases": {},
            },
        )
        before_hold = _snapshot(self.root)
        self.assertFalse(somatic_view.is_cup_occupied_by_stationery(self.root, "ceramic_mug"))
        proj_hold = sc_view.read_stance_containment(self.root, now=T0, subject_view=True)
        mug_hold = next(
            c for c in proj_hold["object_containment"]["containers"]
            if c["container_id"] == "ceramic_mug"
        )
        self.assertNotIn("occupied_for_drink", mug_hold)
        self.assertEqual(_snapshot(self.root), before_hold)

        # Corrupt control ledger -> fail_closed=True must remain zero-write and never leak occupancy
        ctrl_path = self.root / "control_authority" / "v02_control_highwater_ledger.json"
        ctrl_path.parent.mkdir(parents=True, exist_ok=True)
        ctrl_path.write_text("{corrupt-json", encoding="utf-8")
        # Clear hold to prove fail_closed alone blocks occupancy leakage
        _write_json(
            rlf_path,
            {"schema_version": 1, "holds": {}, "sources": {}, "derivations": {}, "artifacts": {}, "forget_cases": {}},
        )
        before_fc = _snapshot(self.root)
        self.assertFalse(somatic_view.is_cup_occupied_by_stationery(self.root, "ceramic_mug"))
        proj_fc = sc_view.read_stance_containment(self.root, now=T0, subject_view=True)
        mug_fc = next(
            c for c in proj_fc["object_containment"]["containers"]
            if c["container_id"] == "ceramic_mug"
        )
        self.assertNotIn("occupied_for_drink", mug_fc)
        self.assertEqual(_snapshot(self.root), before_fc)

    # -- 7. Symlink safety & Hygiene (LF, no BOM, 0 emoji, llm_calls==0) -

    def test_08_symlink_ignored_safely_zero_write(self) -> None:
        outside = Path(self._tmp.name) / "outside_matter.json"
        _write_json(
            outside,
            {
                "matter_objects": {
                    "pen_link": {
                        "object_id": "pen_link",
                        "item_kind": "tool",
                        "parent_id": "ceramic_mug",
                    }
                }
            },
        )
        world_dir = self.root / "world"
        world_dir.mkdir(parents=True, exist_ok=True)
        link_path = world_dir / "v08_matter_space.json"
        try:
            os.symlink(outside, link_path)
        except OSError:
            self.skipTest("symlink creation unsupported in this environment")
        self.assertFalse(somatic_view.is_cup_occupied_by_stationery(self.root, "ceramic_mug"))

    def test_09_hygiene_pure_lf_no_bom_zero_emoji_and_zero_llm(self) -> None:
        import ast

        forbidden_mods = {"openai", "anthropic", "litellm", "httpx", "requests"}
        targets = [
            ROOT / "components" / "world" / "scripts" / "v08_universal_matter.py",
            ROOT / "components" / "phone" / "stance_containment_view.py",
            ROOT / "components" / "phone" / "somatic_comfort_view.py",
            ROOT / "tests" / "test_w35_cup_stationery_staging_tray.py",
        ]
        for fpath in targets:
            raw = fpath.read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), f"UTF-8 BOM found in {fpath.name}")
            self.assertNotIn(b"\r", raw, f"CR/CRLF found in {fpath.name}")
            text = raw.decode("utf-8")
            for idx, ch in enumerate(text):
                self.assertNotEqual(
                    unicodedata.category(ch),
                    "So",
                    f"unicode.So symbol U+{ord(ch):04X} at offset {idx} in {fpath.name}",
                )
            tree = ast.parse(text, filename=str(fpath))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        root_mod = alias.name.split(".", 1)[0]
                        self.assertNotIn(root_mod, forbidden_mods, f"forbidden import {alias.name} in {fpath.name}")
                elif isinstance(node, ast.ImportFrom) and node.module:
                    root_mod = node.module.split(".", 1)[0]
                    self.assertNotIn(root_mod, forbidden_mods, f"forbidden import {node.module} in {fpath.name}")


if __name__ == "__main__":
    unittest.main()
