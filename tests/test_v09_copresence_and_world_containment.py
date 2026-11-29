#!/usr/bin/env python3
"""v0.9 closure tests: unified co-presence across three owners & Ch.31 nested containers.

Covers:

* GAP-02 / GAP-06 / ERR-03 -- one co-presence truth across
  ``stance_containment_view``, ``v03_embodied_social_view`` and ``life_co_presence``;
* Ch.31 "cup as pen holder" -- nested containers bridged to the World object substrate,
  with recursive effective locations, closed-ancestor reachability and zero writes when
  no world directory exists.
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
for _entry in (
    str(REPO_ROOT),
    str(REPO_ROOT / "components" / "world" / "scripts"),
    str(REPO_ROOT / "components" / "life" / "scripts"),
):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

from components.life.scripts import life_co_presence as life_cop  # noqa: E402
from components.life.scripts import v03_copresence_unifier as unifier  # noqa: E402
from components.phone import stance_containment_view as phone_sc  # noqa: E402
from components.phone.v03_embodied_social_view import (  # noqa: E402
    mutate_v03_embodied_social_view,
    read_v03_embodied_social_view,
)
from components.world.scripts import (  # noqa: E402
    v03_containment_world_bridge as world_bridge,
)

T0 = "2026-11-11T14:00:00+08:00"
T1 = "2026-11-11T14:05:00+08:00"
T2 = "2026-11-11T14:10:00+08:00"


def _snapshot(root: Path) -> dict[str, tuple[int, int, str]]:
    snap: dict[str, tuple[int, int, str]] = {}
    if not root.exists():
        return snap
    for path in sorted(root.rglob("*")):
        st = path.lstat()
        rel = str(path.relative_to(root)).replace("\\", "/")
        if path.is_file() and not path.is_symlink():
            snap[rel] = (int(st.st_size), int(st.st_mtime_ns), "file")
        else:
            snap[rel] = (0, int(st.st_mtime_ns), "dir")
    return snap


def _read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


class _Base(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="v09-copresence-")
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    # -- helpers -----------------------------------------------------------------

    def _seed_embodied_absent(self) -> None:
        code, body = mutate_v03_embodied_social_view(
            self.root,
            {"action": "set_partner_presence", "presence_mode": "absent"},
            actor_side="partner",
            now_iso=T0,
        )
        self.assertEqual(code, 200, body)

    def _seed_life_open(self, invitation_id: str = "cpa_legacy01") -> Path:
        state_root = self.root / "one-day" / "life" / "state"
        state_root.mkdir(parents=True, exist_ok=True)
        path = state_root / life_cop.SESSION_FILENAME
        path.write_text(
            json.dumps(
                {
                    "schema_version": life_cop.SESSION_SCHEMA,
                    "state": "OPEN",
                    "invitation_id": invitation_id,
                    "source_ref": "chat:co_presence",
                    "scope": "joint_time",
                    "opened_at": T0,
                    "single_foreground": True,
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        return path

    def _stance(self, payload: dict, *, now: str = T0, subject_view: bool = True) -> dict:
        return phone_sc.apply_stance_containment_action(
            self.root, payload, now=now, subject_view=subject_view
        )


# ===========================================================================
# 1. ERR-03 canonical IDs
# ===========================================================================


class CanonicalIdTests(_Base):
    def test_cpa_and_cp_normalise_to_cps_with_alias_traceability(self) -> None:
        self.assertEqual(unifier.canonical_copresence_id("cpa_deadbeef"), "cps_deadbeef")
        self.assertEqual(unifier.canonical_copresence_id("cp_deadbeef"), "cps_deadbeef")
        self.assertEqual(unifier.canonical_copresence_id("cps_deadbeef"), "cps_deadbeef")
        self.assertEqual(unifier.canonical_copresence_id("cps-deadbeef"), "cps_deadbeef")
        self.assertIsNone(unifier.canonical_copresence_id(None))
        self.assertIsNone(unifier.canonical_copresence_id("   "))
        self.assertEqual(
            unifier.copresence_id_aliases("cp_deadbeef"), ["cps_deadbeef", "cp_deadbeef"]
        )
        # Life owner exposes the same normaliser without importing the phone layer.
        self.assertEqual(life_cop.canonical_copresence_id("cpa_x1"), "cps_x1")


# ===========================================================================
# 2. Read-only unified synthesis
# ===========================================================================


class UnifiedReadTests(_Base):
    def test_empty_root_reads_apart_and_writes_nothing(self) -> None:
        before = _snapshot(self.root)
        summary = unifier.read_unified_copresence_readonly(self.root)
        after = _snapshot(self.root)
        self.assertEqual(before, after)
        self.assertFalse(summary["active"])
        self.assertEqual(summary["presence"], "absent")
        self.assertEqual(summary["source_surfaces"], [])
        self.assertTrue(summary["read_only"])
        self.assertTrue(summary["zero_write"])

    def test_life_slot_projection_is_read_only(self) -> None:
        self._seed_life_open("cp_life01")
        summary = life_cop.read_attached_copresence_projection_readonly(
            self.root / "one-day" / "life" / "state"
        )
        self.assertTrue(summary["active"])
        self.assertEqual(summary["session_id"], "cps_life01")
        self.assertIn("cp_life01", summary["session_id_aliases"])
        self.assertTrue(summary["zero_write"])


# ===========================================================================
# 3. Enter / leave propagation
# ===========================================================================


class CrossSurfaceSyncTests(_Base):
    def test_entering_from_stance_updates_embodied_and_life(self) -> None:
        self._seed_embodied_absent()
        life_path = self._seed_life_open()

        result = self._stance(
            {
                "action": "switch_copresence_mode",
                "mode": "quiet_parallel",
                "declared_minutes": 30,
            },
            now=T1,
        )
        sync_report = result["unified_copresence_sync"]
        self.assertFalse(sync_report["reentrant"])
        self.assertIn("v03_embodied_social", sync_report["synced_surfaces"])
        self.assertIn("life_co_presence", sync_report["synced_surfaces"])

        embodied = _read_json(self.root / "phone" / "v03_embodied_social.json")
        self.assertEqual(embodied["embodied_contact"]["partner_presence"], "beside_at_desk")

        life_doc = _read_json(life_path)
        self.assertEqual(life_doc["state"], "OPEN")
        self.assertTrue(str(life_doc.get("session_id") or "").startswith("cps_"))

        summary = unifier.read_unified_copresence_readonly(self.root, now_iso=T1)
        self.assertTrue(summary["active"])
        self.assertEqual(summary["presence"], "beside_at_desk")
        self.assertIn("stance_containment", summary["source_surfaces"])
        self.assertIn("v03_embodied_social", summary["source_surfaces"])
        self.assertIn("life_co_presence", summary["source_surfaces"])
        self.assertTrue(str(summary["session_id"]).startswith("cps_"))
        self.assertIn("cpa_legacy01", summary["session_id_aliases"])

        # Projection surfaces the same unified block without extra writes.
        projection = phone_sc.read_stance_containment(self.root, now=T1, subject_view=True)
        self.assertTrue(projection["unified_copresence"]["active"])

    def test_leaving_from_embodied_clears_both_and_pauses_permit(self) -> None:
        self._stance(
            {"action": "switch_copresence_mode", "mode": "break_chat", "declared_minutes": 20},
            now=T0,
        )
        code, body = mutate_v03_embodied_social_view(
            self.root,
            {"action": "set_partner_presence", "presence_mode": "beside_on_sofa"},
            actor_side="partner",
            now_iso=T1,
        )
        self.assertEqual(code, 200, body)

        intimacy_path = self.root / "phone" / "adult_intimacy.json"
        intimacy_path.write_text(
            json.dumps(
                {
                    "permits": {
                        "records": {
                            "permit_1": {"state": "ACTIVE", "permit_rev": 1},
                        }
                    }
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

        code, body = mutate_v03_embodied_social_view(
            self.root,
            {"action": "exit_copresence"},
            actor_side="partner",
            now_iso=T2,
        )
        self.assertEqual(code, 200, body)
        self.assertTrue(body["result"]["adult_permit_cascade"]["cascaded"])
        sync_report = body["result"]["unified_copresence_sync"]
        self.assertTrue(sync_report["cascaded_departure"])
        self.assertIn("stance_containment", sync_report["synced_surfaces"])

        stance_state, reason = phone_sc.read_stance_containment_state(self.root)
        self.assertIsNone(reason)
        self.assertEqual(
            stance_state["desk_table_domain"]["copresence"]["mode"], "off"
        )
        self.assertIsNone(
            stance_state["desk_table_domain"]["copresence"]["session_id"]
        )

        embodied = _read_json(self.root / "phone" / "v03_embodied_social.json")
        contact = embodied["embodied_contact"]
        self.assertEqual(contact["partner_presence"], "absent")
        self.assertIsNone(contact["copresence_session"])
        self.assertIsNone(contact["active_contact"])

        permit = _read_json(intimacy_path)["permits"]["records"]["permit_1"]
        self.assertEqual(permit["state"], "PAUSED_PRESENCE_UNKNOWN")
        self.assertIn(
            permit["pause_reason"], {"exit_copresence", "COPRESENCE_UNIFIED_EXIT"}
        )

        summary = unifier.read_unified_copresence_readonly(self.root, now_iso=T2)
        self.assertFalse(summary["active"])
        self.assertEqual(summary["presence"], "absent")

    def test_declined_proposal_does_not_end_existing_presence(self) -> None:
        code, body = mutate_v03_embodied_social_view(
            self.root,
            {"action": "set_partner_presence", "presence_mode": "beside_at_desk"},
            actor_side="partner",
            now_iso=T0,
        )
        self.assertEqual(code, 200, body)

        proposal = self._stance(
            {
                "action": "propose_copresence",
                "target_mode": "break_chat",
                "declared_minutes": 10,
            },
            now=T1,
            subject_view=True,
        )
        self.assertIsNotNone(proposal["shared_desk_table"]["copresence"]["pending_proposal"])
        self.assertFalse(proposal["unified_copresence_sync"]["cascaded_departure"])

        decline = self._stance(
            {"action": "respond_copresence", "decision": "decline"},
            now=T2,
            subject_view=False,
        )
        self.assertEqual(decline["shared_desk_table"]["copresence"]["pending_proposal"], None)
        self.assertFalse(decline["unified_copresence_sync"]["cascaded_departure"])

        embodied = _read_json(self.root / "phone" / "v03_embodied_social.json")
        self.assertEqual(
            embodied["embodied_contact"]["partner_presence"], "beside_at_desk"
        )
        self.assertIsNotNone(embodied["embodied_contact"]["copresence_session"])

    def test_direct_sync_is_not_reentrant_and_only_touches_existing_peers(self) -> None:
        # No peer file exists: nothing may be created.
        report = unifier.sync_copresence_across_surfaces(
            self.root,
            source_surface=unifier.SURFACE_STANCE,
            active=True,
            presence="beside_at_desk",
            mode="quiet_parallel",
            session_id="cpa_new01",
            now_iso=T0,
        )
        self.assertFalse(report["reentrant"])
        self.assertEqual(report["session_id"], "cps_new01")
        self.assertEqual(report["synced_surfaces"], [])
        self.assertEqual(list(self.root.iterdir()), [])


# ===========================================================================
# 4. Nested containers -> World substrate
# ===========================================================================


class NestedContainmentWorldTests(_Base):
    def _build_cup_in_tray(self) -> None:
        (self.root / "world").mkdir(parents=True, exist_ok=True)
        self._stance(
            {
                "action": "register_container",
                "container_id": "pen_holder_cup",
                "label": "当笔筒的杯子",
                "place_id": "study_desk",
                "capacity": 3,
                "accepted_classes": ["writing_tool", "stationery"],
                "open_state": "open_top",
            },
            now=T0,
        )
        self._stance(
            {
                "action": "register_container",
                "container_id": "wood_tray",
                "label": "木托盘",
                "place_id": "study_desk",
                "capacity": 3,
                "accepted_classes": ["writing_tool", "stationery", "small_item"],
                "open_state": "open_top",
            },
            now=T0,
        )
        self._stance(
            {"action": "pick_and_put_in_container", "item_id": "fountain_pen", "container_id": "pen_holder_cup"},
            now="2026-11-11T14:01:00+08:00",
        )
        self._stance(
            {"action": "pick_and_put_in_container", "item_id": "gel_pen", "container_id": "pen_holder_cup"},
            now="2026-11-11T14:02:00+08:00",
        )
        self._stance(
            {"action": "nest_container", "container_id": "pen_holder_cup", "parent_container_id": "wood_tray"},
            now="2026-11-11T14:03:00+08:00",
        )

    def test_parent_move_updates_every_nested_effective_location(self) -> None:
        self._build_cup_in_tray()
        result = self._stance(
            {
                "action": "subject_move_container",
                "container_id": "wood_tray",
                "to_place_id": "bookshelf",
            },
            now="2026-11-11T14:04:00+08:00",
        )
        self.assertTrue(result["world_substrate_sync"]["written"])

        projection_path = self.root / "world" / world_bridge.PROJECTION_FILENAME
        self.assertTrue(projection_path.is_file())
        projection = _read_json(projection_path)

        tray = projection["containers"]["wood_tray"]
        cup = projection["containers"]["pen_holder_cup"]
        self.assertEqual(tray["effective_location"], "bookshelf")
        self.assertEqual(cup["effective_location"], "bookshelf")
        self.assertEqual(cup["ancestor_chain"], ["wood_tray", "pen_holder_cup"])
        self.assertEqual(cup["depth"], 1)

        for item_id in ("fountain_pen", "gel_pen"):
            item = projection["items"][item_id]
            self.assertEqual(item["effective_location"], "bookshelf")
            self.assertEqual(item["parent_container_id"], "pen_holder_cup")
            self.assertTrue(item["reachable"])
        self.assertIn("wood_tray", projection["zones"]["bookshelf"])
        self.assertIn("pen_holder_cup", projection["zones"]["bookshelf"])
        self.assertEqual(projection["nested_container_count"], 1)

    def test_closed_ancestor_blocks_taking_nested_child(self) -> None:
        self._build_cup_in_tray()
        self._stance(
            {
                "action": "subject_move_container",
                "container_id": "wood_tray",
                "to_place_id": "bookshelf",
            },
            now="2026-11-11T14:04:00+08:00",
        )
        self._stance(
            {
                "action": "set_container_open_state",
                "container_id": "wood_tray",
                "open_state": "closed",
            },
            now="2026-11-11T14:05:00+08:00",
        )

        state, reason = phone_sc.read_stance_containment_state(self.root)
        self.assertIsNone(reason)
        verdict = world_bridge.check_nested_item_reachability(state, "fountain_pen")
        self.assertFalse(verdict["reachable"])
        self.assertEqual(verdict["reason_code"], "CONTAINER_CLOSED")
        self.assertEqual(verdict["blocked_by_container_id"], "wood_tray")
        self.assertEqual(verdict["ancestor_chain"], ["wood_tray", "pen_holder_cup"])

        with self.assertRaises(phone_sc.StanceContainmentConflictError) as ctx:
            self._stance(
                {
                    "action": "take_from_container",
                    "item_id": "fountain_pen",
                    "container_id": "pen_holder_cup",
                },
                now="2026-11-11T14:06:00+08:00",
            )
        self.assertEqual(ctx.exception.reason_code, "CONTAINER_CLOSED")

        # Re-opening the ancestor restores reachability.
        self._stance(
            {
                "action": "set_container_open_state",
                "container_id": "wood_tray",
                "open_state": "open_top",
            },
            now="2026-11-11T14:07:00+08:00",
        )
        state, _ = phone_sc.read_stance_containment_state(self.root)
        verdict = world_bridge.check_nested_item_reachability(state, "fountain_pen")
        self.assertTrue(verdict["reachable"])

    def test_no_world_directory_means_zero_writes(self) -> None:
        other = Path(self._tmp.name) / "empty-instance"
        other.mkdir()
        state = phone_sc.default_stance_containment_state()
        report = world_bridge.sync_containment_to_world_substrate(
            other, state, now_iso=T0
        )
        self.assertTrue(report["ok"])
        self.assertFalse(report["written"])
        self.assertEqual(report["reason_code"], "WORLD_SUBSTRATE_ABSENT")
        self.assertTrue(report["zero_write"])
        self.assertEqual(list(other.iterdir()), [])

    def test_corrupted_cycle_is_reported_not_looped(self) -> None:
        cyclic = {
            "containment_domain": {
                "subject_place_id": "study_desk",
                "containers": [
                    {
                        "container_id": "a",
                        "place_id": "study_desk",
                        "parent_container_id": "b",
                        "open_state": "open_top",
                    },
                    {
                        "container_id": "b",
                        "place_id": "study_desk",
                        "parent_container_id": "a",
                        "open_state": "open_top",
                    },
                ],
                "items": [
                    {
                        "item_id": "pen_x",
                        "placement_kind": "container",
                        "parent_container_id": "a",
                        "place_id": "study_desk",
                    }
                ],
            }
        }
        verdict = world_bridge.check_nested_item_reachability(cyclic, "pen_x")
        self.assertFalse(verdict["reachable"])
        self.assertEqual(verdict["reason_code"], "CONTAINER_CYCLE_DETECTED")
        self.assertTrue(verdict["cycle_detected"])

        projection = world_bridge.build_world_containment_projection(cyclic, now_iso=T0)
        self.assertTrue(projection["cycles"])
        self.assertTrue(projection["containers"]["a"]["cycle_detected"])
        self.assertTrue(projection["items"]["pen_x"]["cycle_detected"])


# ===========================================================================
# 5. View projections stay read-only
# ===========================================================================


class ViewProjectionTests(_Base):
    def test_embodied_view_projection_reads_unified_block_without_writes(self) -> None:
        self._seed_embodied_absent()
        code, body = mutate_v03_embodied_social_view(
            self.root,
            {"action": "set_partner_presence", "presence_mode": "beside_at_desk"},
            actor_side="partner",
            now_iso=T0,
        )
        self.assertEqual(code, 200, body)
        self.assertTrue(body["unified_copresence"]["active"])

        before = _snapshot(self.root)
        code, view = read_v03_embodied_social_view(
            self.root, has_subject_capability=True, now_iso=T1
        )
        after = _snapshot(self.root)
        self.assertEqual(code, 200)
        self.assertEqual(before, after)
        self.assertTrue(view["unified_copresence"]["active"])
        self.assertIn(
            "v03_embodied_social", view["unified_copresence"]["source_surfaces"]
        )


if __name__ == "__main__":
    unittest.main()
