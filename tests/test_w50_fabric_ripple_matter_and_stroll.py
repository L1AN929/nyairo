#!/usr/bin/env python3
"""Wave 50 verification: Unified Fabric Matter Ripples, Corkboard/Curio/Parcel View Actions,
and Companionship Stroll Lifecycle (llm_calls == 0, zero-write on uninitialized roots,
Forget Barrier fail-closed).
"""

from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unicodedata
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
for _entry in (
    str(REPO_ROOT),
    str(REPO_ROOT / "components"),
    str(REPO_ROOT / "components" / "life" / "scripts"),
    str(REPO_ROOT / "components" / "world" / "scripts"),
    str(REPO_ROOT / "tests"),
):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

from components.life.scripts import (  # noqa: E402
    v02_representation_lease_forget as rlf,
    v03_clock_evaporation as clock_mod,
)
from components.phone import v08_living_traces_view as view_mod  # noqa: E402
from components.world.scripts import (  # noqa: E402
    v08_universal_matter as matter_mod,
    world_travel_delivery as travel_mod,
)

T0 = "2026-11-18T09:00:00+08:00"


def _at(minutes: int, base: str = T0) -> str:
    return (datetime.fromisoformat(base) + timedelta(minutes=minutes)).isoformat(timespec="seconds")


def _snapshot_tree(root: Path) -> dict[str, tuple[int, int, str]]:
    snap: dict[str, tuple[int, int, str]] = {}
    if not root.exists():
        return snap
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root).as_posix()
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


def _write_json(path: Path, doc: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


class TestWave50FabricRippleMatterAndStroll(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="w50-fabric-matter-")
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _introduce(
        self,
        object_id: str,
        label_cn: str,
        item_kind: str,
        target_parent_id: str,
        *,
        now: str = T0,
        **extra: Any,
    ) -> dict[str, Any]:
        step: dict[str, Any] = {
            "op": "INTRODUCE_ITEM",
            "object_id": object_id,
            "label_cn": label_cn,
            "item_kind": item_kind,
            "target_parent_id": target_parent_id,
        }
        step.update(extra)
        res = matter_mod.compose_open_act(
            self.root,
            {"intent_cn": f"放入{label_cn}", "steps": [step]},
            now_iso=now,
        )
        self.assertEqual(res["llm_calls"], 0)
        return res

    def _obj(self, object_id: str, *, actor_side: str = "subject", now: str = T0) -> dict[str, Any]:
        view = matter_mod.read_matter_space_view(self.root, actor_side=actor_side, now_iso=now)
        self.assertEqual(view["llm_calls"], 0)
        for row in view["objects"]:
            if row["object_id"] == object_id:
                return row
        raise AssertionError(f"object {object_id!r} missing from matter view")

    def test_01_uninitialized_roots_remain_strictly_zero_write(self) -> None:
        absent_root = self.root / "uninitialized"
        before = _snapshot_tree(self.root)

        r_ripple = matter_mod.apply_fabric_ripple_to_matter_state(
            absent_root,
            sunbeam_zone="zone_window",
            nightlight_auto_on=False,
            window_state="open",
            weather="heavy_rain",
            minutes=15,
            now_iso=T0,
        )
        self.assertEqual(r_ripple["status"], "skipped_absent")
        self.assertEqual(r_ripple["changed_objects"], [])
        self.assertEqual(r_ripple["llm_calls"], 0)

        r_hook = clock_mod.advance_v05_fabric_ripple_hook(day_root=absent_root, now_iso=T0)
        self.assertEqual(r_hook["changed_objects"], [])
        self.assertEqual(r_hook["llm_calls"], 0)

        code_get, body_get = view_mod.read_v08_living_traces_view(
            absent_root, has_subject_capability=True, now_iso=T0
        )
        self.assertEqual(code_get, 200)
        self.assertEqual(body_get["corkboard_wall"]["pinned_cards"], [])
        self.assertEqual(body_get["llm_calls"], 0)

        r_stroll = travel_mod.tick_companionship_stroll(
            absent_root, now_iso=T0, rain_heavy=True, partner_window_closed=True
        )
        self.assertEqual(r_stroll["status"], "skipped_absent")
        self.assertFalse(r_stroll["changed"])
        self.assertEqual(r_stroll["llm_calls"], 0)

        self.assertFalse(absent_root.exists())
        self.assertEqual(_snapshot_tree(self.root), before)

    def test_02_open_or_cracked_window_rain_smudges_desk_paper_while_drawers_and_jars_stay_dry(self) -> None:
        # Free two slots on home_desk (default starts with 4 items) so test items fit cleanly.
        matter_mod.compose_open_act(
            self.root,
            {
                "intent_cn": "腾出书桌两个位置",
                "steps": [
                    {"op": "PLACE_OR_MOVE", "object_id": "pen_01", "target_parent_id": "home_staging_corner"},
                    {"op": "PLACE_OR_MOVE", "object_id": "pen_02", "target_parent_id": "home_staging_corner"},
                ],
            },
            now_iso=T0,
        )
        # 1) Unprotected inscribed loose note on home_desk
        self._introduce(
            "desk_open_note",
            "桌边手写便签",
            "paper",
            "home_desk",
            paper_like=True,
            inscribed_text_cn="下午去巷口买豆浆",
        )
        # 2) Closed glass jar on home_desk holding a dry paper slip
        self._introduce(
            "desk_glass_jar",
            "透明玻璃罐",
            "vessel",
            "home_desk",
            capacity_slots=2,
            cleanliness="clean",
        )
        self._introduce(
            "jar_protected_note",
            "玻璃罐里的干花书签纸",
            "paper",
            "desk_glass_jar",
            paper_like=True,
            inscribed_text_cn="秋日干桂花留存",
        )
        # 3) Paper letter inside subject_private_drawer
        self._introduce(
            "drawer_private_letter",
            "抽屉里的信纸",
            "paper",
            "subject_private_drawer",
            paper_like=True,
            visibility="private",
            inscribed_text_cn="收进抽屉的安静字条",
        )
        # 4) Closed wooden drawer box on dining_table / window_side holding paper
        state = matter_mod._read_state_zero_write(self.root)
        state["zones"]["window_side"] = matter_mod._zone_row(
            "window_side", "窗边", ambient_zone="room", water_source=False, capacity_slots=6
        )
        matter_mod._atomic_write_state(self.root, state)
        self._introduce(
            "closed_box_01",
            "合盖木抽屉盒",
            "vessel",
            "window_side",
            capacity_slots=2,
            open_state="open",
        )
        self._introduce(
            "box_inner_card",
            "木盒里的明信片",
            "paper",
            "closed_box_01",
            paper_like=True,
            inscribed_text_cn="木盒护住的字迹",
        )
        state = matter_mod._read_state_zero_write(self.root)
        state["matter_objects"]["closed_box_01"]["open_state"] = "closed"
        matter_mod._atomic_write_state(self.root, state)

        # 5) Closed notebook on window_side stays protected too
        self._introduce(
            "closed_journal_01",
            "合上的手账本",
            "paper",
            "window_side",
            paper_like=True,
            open_state="closed",
            inscribed_text_cn="合着封皮的记录",
        )

        # Closed window + storm -> nothing smudges
        closed_res = matter_mod.apply_fabric_ripple_to_matter_state(
            self.root,
            sunbeam_zone="",
            nightlight_auto_on=False,
            window_state="closed",
            weather="storm",
            minutes=15,
            now_iso=_at(5),
        )
        self.assertEqual(closed_res["changed_objects"], [])
        self.assertEqual(self._obj("desk_open_note", now=_at(5))["note_legibility"], "clear")

        # Cracked window + heavy_rain -> smudges unprotected desktop open paper ONLY
        rain_res = matter_mod.apply_fabric_ripple_to_matter_state(
            self.root,
            sunbeam_zone="",
            nightlight_auto_on=False,
            window_state="cracked",
            weather="heavy_rain",
            minutes=15,
            now_iso=_at(20),
        )
        self.assertEqual(rain_res["llm_calls"], 0)
        self.assertIn("desk_open_note", rain_res["changed_objects"])
        self.assertIn("sketch_sheet_01", rain_res["changed_objects"])
        self.assertNotIn("jar_protected_note", rain_res["changed_objects"])
        self.assertNotIn("drawer_private_letter", rain_res["changed_objects"])
        self.assertNotIn("box_inner_card", rain_res["changed_objects"])
        self.assertNotIn("closed_journal_01", rain_res["changed_objects"])

        desk_note = self._obj("desk_open_note", now=_at(20))
        self.assertTrue(desk_note["water_smudged"])
        self.assertEqual(desk_note["moisture"], "wet")
        self.assertEqual(desk_note["note_legibility"], "smudged")

        self.assertEqual(self._obj("jar_protected_note", now=_at(20))["moisture"], "dry")
        self.assertEqual(self._obj("jar_protected_note", now=_at(20))["note_legibility"], "clear")
        self.assertEqual(self._obj("drawer_private_letter", now=_at(20))["moisture"], "dry")
        self.assertEqual(self._obj("drawer_private_letter", now=_at(20))["note_legibility"], "clear")
        self.assertEqual(self._obj("box_inner_card", now=_at(20))["moisture"], "dry")
        self.assertEqual(self._obj("box_inner_card", now=_at(20))["note_legibility"], "clear")
        self.assertEqual(self._obj("closed_journal_01", now=_at(20))["moisture"], "dry")
        self.assertEqual(self._obj("closed_journal_01", now=_at(20))["note_legibility"], "clear")

    def test_03_outdoor_journey_drink_cooling_and_clock_advance_projection_wiring(self) -> None:
        # Indoor hot drink on dining_table vs outdoor hot drink packed in canvas_bag on active journey
        self._introduce("indoor_tea", "餐桌热焙茶", "drink", "dining_table", thermal="hot", portions=1)
        self._introduce("outdoor_tea", "随身纸杯热麦茶", "drink", "home_staging_corner", thermal="hot", portions=1)
        matter_mod.compose_open_act(
            self.root,
            {
                "intent_cn": "把随身热麦茶装进帆布挎包出门",
                "steps": [
                    {
                        "op": "PACK_FOR_OUTING",
                        "carrier_id": "canvas_bag",
                        "item_ids": ["outdoor_tea"],
                    }
                ],
            },
            now_iso=T0,
        )

        # Seed active outdoor journey + thunder_blackout night + wide window
        _write_json(
            self.root / "world" / "v04_neighborhood_state.json",
            {
                "environment": {"weather": "thunder_blackout", "season": "autumn"},
                "journey": {
                    "state": "in_transit",
                    "current_place_id": "street_corner",
                    "carried_item_ids": ["canvas_bag"],
                },
            },
        )
        _write_json(self.root / "phone" / "home_window.json", {"window_state": "wide"})

        # Baseline clock commit at 20:00, then advance 15m to 20:15 via advance_projection
        t_night_0 = "2026-11-18T20:00:00+08:00"
        t_night_15 = "2026-11-18T20:15:00+08:00"
        c0, _ = clock_mod.mutate_v03_clock_view(
            self.root,
            {"action": "advance_projection", "sync_v02": False},
            actor_side="subject",
            now_iso=t_night_0,
        )
        self.assertEqual(c0, 200)

        # Reset thermal anchors to t_night_0 so exact 15m gap is measured cleanly
        st = matter_mod._read_state_zero_write(self.root)
        for tid in ("indoor_tea", "outdoor_tea"):
            st["matter_objects"][tid]["thermal"] = "hot"
            st["matter_objects"][tid]["last_thermal_at"] = t_night_0
        st["matter_objects"]["sketch_sheet_01"]["moisture"] = "dry"
        st["matter_objects"]["sketch_sheet_01"].pop("water_smudged", None)
        matter_mod._atomic_write_state(self.root, st)

        c1, env1 = clock_mod.mutate_v03_clock_view(
            self.root,
            {"action": "advance_projection", "sync_v02": False},
            actor_side="subject",
            now_iso=t_night_15,
        )
        self.assertEqual(c1, 200)
        gap_rec = env1["data"]["clocks"]["world_clock"]["gap_receipts"][-1]
        ripple = gap_rec["fabric_ripple"]
        self.assertIsInstance(ripple, dict)
        self.assertEqual(ripple["llm_calls"], 0)
        self.assertTrue(ripple["nightlight_auto_on"])
        self.assertIsNone(ripple["sunbeam_zone"])
        self.assertIn("outdoor_tea", ripple["changed_objects"])
        self.assertIn("sketch_sheet_01", ripple["changed_objects"])
        self.assertNotIn("indoor_tea", ripple["changed_objects"])

        # Outdoor carried drink cooled in 15m; indoor drink still hot (< 30m)
        self.assertEqual(self._obj("outdoor_tea", now=t_night_15)["thermal"], "room")
        self.assertEqual(self._obj("indoor_tea", now=t_night_15)["thermal"], "hot")

        # Morning clear sunbeam snapshot updates cleanly
        _write_json(
            self.root / "world" / "v04_neighborhood_state.json",
            {"environment": {"weather": "clear", "season": "autumn"}},
        )
        hook_morning = clock_mod.advance_v05_fabric_ripple_hook(
            day_root=self.root,
            minutes=15,
            now_iso="2026-11-19T09:30:00+08:00",
        )
        self.assertEqual(hook_morning["sunbeam_zone"], "zone_window")
        self.assertFalse(hook_morning["nightlight_auto_on"])
        proj_view = matter_mod.read_matter_space_view(
            self.root, actor_side="subject", now_iso="2026-11-19T09:30:00+08:00"
        )
        self.assertEqual(
            proj_view["fabric_snapshot"],
            {
                "sunbeam_zone": "zone_window",
                "nightlight_auto_on": False,
                "updated_at": "2026-11-19T09:30:00+08:00",
            },
        )

    def test_04_living_traces_view_corkboard_lamp_curio_parcel_and_forget_barrier(self) -> None:
        # 1) Partner door is strictly refused on subject-only actions (403 FORBIDDEN_PARTNER_ACTION)
        for sub_only_payload in (
            {"action": "pin_corkboard_card", "card_id": "card_a"},
            {"action": "unpin_corkboard_card", "card_id": "card_a"},
            {"action": "collect_secondhand_or_reef_curio", "source_kind": "bookstore", "day_index": 2},
            {"action": "unpack_parcel_at_entrance", "parcel_id": "pkg_1"},
        ):
            code_p, body_p = view_mod.mutate_v08_living_traces_view(
                self.root, sub_only_payload, actor_side="partner", now_iso=T0
            )
            self.assertEqual(code_p, 403, body_p)
            self.assertEqual(body_p["reason_code"], "FORBIDDEN_PARTNER_ACTION")

        # Client identity key injection refused with 409
        code_id, body_id = view_mod.mutate_v08_living_traces_view(
            self.root,
            {"action": "pin_corkboard_card", "card_id": "card_a", "uid": "spoof"},
            actor_side="subject",
            now_iso=T0,
        )
        self.assertEqual(code_id, 409)
        self.assertEqual(body_id["reason_code"], "CLIENT_IDENTITY_REFUSED")

        # 2) Partner door CAN call negotiate_shared_lamp_move (gentle compromise vs applied)
        c_lamp1, b_lamp1 = view_mod.mutate_v08_living_traces_view(
            self.root,
            {
                "action": "negotiate_shared_lamp_move",
                "requested_zone": "bedside",
                "subject_using_lamp_at": "desk",
            },
            actor_side="partner",
            now_iso=T0,
        )
        self.assertEqual(c_lamp1, 200, b_lamp1)
        self.assertEqual(b_lamp1["outcome"], "COUNTER_COMPROMISE")
        self.assertEqual(b_lamp1["suggested_zone"], "between_desk_and_bedside")
        self.assertEqual(b_lamp1["perspective"], "partner")

        c_lamp2, b_lamp2 = view_mod.mutate_v08_living_traces_view(
            self.root,
            {"action": "negotiate_shared_lamp_move", "requested_zone": "bedside"},
            actor_side="partner",
            now_iso=T0,
        )
        self.assertEqual(c_lamp2, 200, b_lamp2)
        self.assertEqual(b_lamp2["outcome"], "APPLIED")

        # 3) Subject pins 7 cards -> capped at 6, card_0 returned to album; then unpins card_2
        for idx in range(7):
            cp, bp = view_mod.mutate_v08_living_traces_view(
                self.root,
                {"action": "pin_corkboard_card", "card_id": f"card_{idx}", "operation_key": f"pin_{idx}"},
                actor_side="subject",
                now_iso=T0,
            )
            self.assertEqual(cp, 200, bp)
        self.assertEqual(len(bp["pinned"]), 6)
        self.assertEqual(bp["returned_to_album"], ["card_0"])

        cu, bu = view_mod.mutate_v08_living_traces_view(
            self.root,
            {"action": "unpin_corkboard_card", "card_id": "card_2", "operation_key": "unpin_2"},
            actor_side="subject",
            now_iso=T0,
        )
        self.assertEqual(cu, 200, bu)
        self.assertNotIn("card_2", bu["pinned"])
        self.assertIn("card_2", bu["returned_to_album"])

        # 4) Collect curio (low-tide closed -> 409, open -> 200) & unpack entrance parcel
        c_tide_closed, b_tide_closed = view_mod.mutate_v08_living_traces_view(
            self.root,
            {
                "action": "collect_secondhand_or_reef_curio",
                "world_seed": "harbor_seed",
                "day_index": 1,
                "source_kind": "reef",
                "world_theme": "coastal_town",
                "hour": 10,
                "operation_key": "curio_closed",
            },
            actor_side="subject",
            now_iso=T0,
        )
        self.assertEqual(c_tide_closed, 409)
        self.assertEqual(b_tide_closed["reason_code"], "LOW_TIDE_WINDOW_CLOSED")

        c_reef, b_reef = view_mod.mutate_v08_living_traces_view(
            self.root,
            {
                "action": "collect_secondhand_or_reef_curio",
                "world_seed": "harbor_seed",
                "day_index": 1,
                "source_kind": "reef",
                "world_theme": "coastal_town",
                "hour": 17,
                "operation_key": "curio_open",
            },
            actor_side="subject",
            now_iso=T0,
        )
        self.assertEqual(c_reef, 200, b_reef)
        self.assertIn("海玻璃", b_reef["label_cn"])

        c_pkg_transit, b_pkg_transit = view_mod.mutate_v08_living_traces_view(
            self.root,
            {
                "action": "unpack_parcel_at_entrance",
                "parcel_id": "pkg_early",
                "delivered_to_entrance": False,
            },
            actor_side="subject",
            now_iso=T0,
        )
        self.assertEqual(c_pkg_transit, 409)
        self.assertEqual(b_pkg_transit["reason_code"], "PARCEL_STILL_IN_TRANSIT")

        c_pkg, b_pkg = view_mod.mutate_v08_living_traces_view(
            self.root,
            {
                "action": "unpack_parcel_at_entrance",
                "parcel_id": "pkg_watercolor",
                "item_label_cn": "固彩写生盒",
                "cat_present": True,
                "operation_key": "unpack_wc",
            },
            actor_side="subject",
            now_iso=T0,
        )
        self.assertEqual(c_pkg, 200, b_pkg)
        self.assertTrue(b_pkg["empty_box_occupied_by_cat"])

        # 5) Zero-write GET includes corkboard_wall and enforces Forget Barrier without disk writes
        snap_before_get = _snapshot_tree(self.root)
        cg, bg = view_mod.read_v08_living_traces_view(
            self.root, has_subject_capability=True, now_iso=T0
        )
        self.assertEqual(cg, 200)
        self.assertEqual(bg["corkboard_wall"]["pinned_cards"], ["card_1", "card_3", "card_4", "card_5", "card_6"])
        self.assertEqual(_snapshot_tree(self.root), snap_before_get)

        # Scoped Forget Barrier hold hides card_4 from corkboard GET and blocks mutating card_4
        _write_json(
            self.root / "governance" / "v02_representation_lease_forget_state.json",
            {
                "schema": rlf.SCHEMA_VERSION,
                "revision": 1,
                "holds": {
                    "hold_card_4": {
                        "status": rlf.CASE_HOLD_PENDING,
                        "read_blocked": True,
                        "scoped_source_ids": ["card_4"],
                    }
                },
                "sources": {},
                "derivations": {},
                "forget_cases": {},
            },
        )
        cg_held, bg_held = view_mod.read_v08_living_traces_view(
            self.root, has_subject_capability=True, now_iso=T0
        )
        self.assertEqual(cg_held, 200)
        self.assertNotIn("card_4", bg_held["corkboard_wall"]["pinned_cards"])
        self.assertIn("card_1", bg_held["corkboard_wall"]["pinned_cards"])

        c_blk, b_blk = view_mod.mutate_v08_living_traces_view(
            self.root,
            {"action": "unpin_corkboard_card", "card_id": "card_4"},
            actor_side="subject",
            now_iso=T0,
        )
        self.assertEqual(c_blk, 409)
        self.assertEqual(b_blk["reason_code"], "FORGET_BARRIER_BLOCKED")

        # Corrupt Forget Barrier state fails closed on both GET and POST
        (self.root / "governance" / "v02_representation_lease_forget_state.json").write_text(
            "{corrupt-json", encoding="utf-8"
        )
        cg_fc, bg_fc = view_mod.read_v08_living_traces_view(
            self.root, has_subject_capability=True, now_iso=T0
        )
        self.assertEqual(cg_fc, 200)
        self.assertTrue(bg_fc["forget_barrier_fail_closed"])
        self.assertEqual(bg_fc["corkboard_wall"]["pinned_cards"], [])
        self.assertTrue(bg_fc["corkboard_wall"]["fail_closed"])

        cm_fc, bm_fc = view_mod.mutate_v08_living_traces_view(
            self.root,
            {"action": "pin_corkboard_card", "card_id": "card_9"},
            actor_side="subject",
            now_iso=T0,
        )
        self.assertEqual(cm_fc, 503)
        self.assertEqual(bm_fc["reason_code"], "FORGET_BARRIER_FAIL_CLOSED")

    def test_05_companionship_stroll_loop_completion_heavy_rain_shelter_and_solo_return(self) -> None:
        # A) 10-minute LOOP_STROLL: in-progress at +5m (zero-write), calmly completes to "home" at +11m
        travel_mod.start_loop_stroll(
            self.root,
            center_location_id="nearby_street",
            duration_minutes=10,
            now_iso=T0,
            operation_key="loop_01",
        )
        before_mid = _snapshot_tree(self.root)
        mid_res = travel_mod.tick_companionship_stroll(self.root, now_iso=_at(5))
        self.assertEqual(mid_res["status"], "in_progress")
        self.assertFalse(mid_res["changed"])
        self.assertEqual(_snapshot_tree(self.root), before_mid)

        done_res = travel_mod.tick_companionship_stroll(self.root, now_iso=_at(11))
        self.assertEqual(done_res["status"], "completed_loop_stroll")
        self.assertTrue(done_res["changed"])
        self.assertEqual(done_res["location_id"], "home")
        self.assertEqual(done_res["returned_to"], "home")
        self.assertEqual(done_res["impatience_penalty"], 0)
        self.assertIsNone(travel_mod.read_companionship_stroll_zero_write(self.root)["active"])

        # B) WALKING_TOGETHER + heavy rain -> WAITING_UNDER_EAVES with impatience_penalty == 0
        travel_mod.start_walking_together(
            self.root,
            "home",
            "park",
            now_iso=_at(20),
            operation_key="walk_rain_01",
        )
        rain_res = travel_mod.tick_companionship_stroll(
            self.root, now_iso=_at(23), rain_heavy=True
        )
        self.assertEqual(rain_res["status"], "sheltered_under_eaves")
        self.assertEqual(rain_res["mode"], "WAITING_UNDER_EAVES")
        self.assertEqual(rain_res["impatience_penalty"], 0)
        self.assertEqual(
            travel_mod.read_companionship_stroll_zero_write(self.root)["active"]["mode"],
            "WAITING_UNDER_EAVES",
        )

        # C) Partner window closed mid-stroll -> completed_solo_return + places carried warm drink on desk
        matter_mod.compose_open_act(
            self.root,
            {
                "intent_cn": "腾出书桌空位并打包热豆乳茶出门",
                "steps": [
                    {"op": "PLACE_OR_MOVE", "object_id": "pen_01", "target_parent_id": "home_staging_corner"},
                    {
                        "op": "INTRODUCE_ITEM",
                        "object_id": "carried_warm_soytea",
                        "label_cn": "温热豆乳茶",
                        "item_kind": "drink",
                        "target_parent_id": "home_staging_corner",
                        "thermal": "warm",
                    },
                    {
                        "op": "PACK_FOR_OUTING",
                        "carrier_id": "canvas_bag",
                        "item_ids": ["carried_warm_soytea"],
                    },
                ],
            },
            now_iso=_at(24),
        )
        self.assertEqual(self._obj("carried_warm_soytea", now=_at(24))["parent_id"], "canvas_bag")

        solo_res = travel_mod.tick_companionship_stroll(
            self.root,
            now_iso=_at(26),
            partner_window_closed=True,
        )
        self.assertEqual(solo_res["status"], "completed_solo_return")
        self.assertTrue(solo_res["changed"])
        self.assertEqual(solo_res["location_id"], "home")
        self.assertEqual(solo_res["impatience_penalty"], 0)
        self.assertIn("carried_warm_soytea", solo_res["placed_on_desk_ids"])
        self.assertIn("温热豆乳茶", solo_res["desk_cue_cn"])
        self.assertEqual(solo_res["llm_calls"], 0)
        self.assertEqual(self._obj("carried_warm_soytea", now=_at(26))["parent_id"], "home_desk")

    def test_06_owned_files_hygiene_lf_no_bom_no_emoji_and_sealed_fabric_untouched(self) -> None:
        owned_rels = (
            "components/life/scripts/v03_clock_evaporation.py",
            "components/world/scripts/v08_universal_matter.py",
            "components/world/scripts/world_travel_delivery.py",
            "components/phone/v08_living_traces_view.py",
            "tests/test_w50_fabric_ripple_matter_and_stroll.py",
        )
        meat_terms = (
            "\u8089", "\u732a", "\u725b", "\u9e21", "\u9e2d", "\u7f8a", "\u9c7c",
            "\u867e", "\u87f9", "\u8d1d", "\u706b\u817f", "\u57f9\u6839",
            "\u9999\u80a0", "\u6392\u9aa8", "\u6d77\u9c9c",
        )
        pronouns = ("\u5979", "\u4ed6", "\u5343\u4ee3")

        for rel in owned_rels:
            path = REPO_ROOT / rel
            raw = path.read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), f"BOM found in {rel}")
            self.assertNotIn(b"\r", raw, f"CRLF found in {rel}")
            text = raw.decode("utf-8")
            emojis = [
                ch for ch in text
                if unicodedata.category(ch) == "So" or ord(ch) >= 0x1F000
            ]
            self.assertEqual(emojis, [], f"Emoji/So chars found in {rel}: {emojis[:5]}")
            for m_tok in meat_terms:
                if rel == "components/life/scripts/v03_clock_evaporation.py":
                    continue
                self.assertNotIn(m_tok, text, f"Non-vegetarian term {m_tok!r} in {rel}")

        for strict_rel in (
            "components/phone/v08_living_traces_view.py",
            "tests/test_w50_fabric_ripple_matter_and_stroll.py",
        ):
            txt = (REPO_ROOT / strict_rel).read_text(encoding="utf-8")
            for p_tok in pronouns:
                self.assertNotIn(p_tok, txt, f"Forbidden pronoun {p_tok!r} in {strict_rel}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
