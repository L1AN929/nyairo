#!/usr/bin/env python3
"""0.2 residual contracts and 0.3 heartbeat/errata parity tests.

Covers:
* ``autonomous_life_cycle.budget_column()`` slot/daily snapshot and the opt-in
  ``enforce_slot_envelope`` policy switch (default False stays byte-for-byte compatible);
* ``enforce_active_representation_lease`` blocking revoked/expired leases, the unified
  forget barrier and grant-bound CombinedVeto while keeping a missing lease permissive;
* ``run_v02_v03_daily_tick`` P12 period summary / narrative snapshot + budget rollover
  with strict zero writes when the autobiography state or episodes are absent;
* the three O(1) 60s heartbeat hooks in ``scripts/nyairo_day.py``: zero writes when idle
  and a single idempotent advance when a >15m HOST_GAP, due dish/NPC window or emotional
  tension transition is genuinely due;
* ERR-05 integer consumables + derived consumed ratio, ERR-06 no affinity/trust writes,
  ERR-09 explicit private drawer refusal, ERR-10 HOST_DOWN -> HOST_GAP normalization.
"""
from __future__ import annotations

import importlib
import json
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
for _entry in (
    str(ROOT),
    str(ROOT / "components"),
    str(ROOT / "components" / "life" / "scripts"),
    str(ROOT / "components" / "world" / "scripts"),
    str(ROOT / "components" / "native" / "src"),
    str(ROOT / "components" / "native"),
    str(ROOT / "scripts"),
):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

import autonomous_life_cycle as alc  # noqa: E402
import life_request_budget as lrb  # noqa: E402
import v02_autobiography_skill_provenance as asp  # noqa: E402
import v02_representation_lease_forget as rlf  # noqa: E402
import v02_v03_daily_loop_bridge as loop_bridge  # noqa: E402
from components.phone import emotional_tension_view as et_view  # noqa: E402
from components.world.scripts import v03_embodied_npc_ecology as ecology  # noqa: E402

T0 = "2026-11-23T10:00:00+08:00"


def _cleanup(path: Path) -> None:
    shutil.rmtree(path, ignore_errors=True)


def _snapshot_tree(root: Path) -> dict[str, bytes]:
    out: dict[str, bytes] = {}
    if not root.exists():
        return out
    for path in sorted(root.rglob("*")):
        if path.is_file():
            out[str(path.relative_to(root))] = path.read_bytes()
    return out


def _cycle(tmp: Path, **kwargs):
    runtime = SimpleNamespace(state_root=tmp)
    return alc.AutonomousLifeCycle(runtime, enabled=True, **kwargs)


class SlotEnvelopeWiringTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="v09-slots-"))
        self.addCleanup(lambda: _cleanup(self.tmp))

    def test_budget_column_snapshot_is_read_only_and_default_opt_out(self) -> None:
        cycle = _cycle(self.tmp, requests=lrb.LifeRequestBudget(self.tmp))
        self.assertFalse(cycle.enforce_slot_envelope)
        column = cycle.budget_column()
        self.assertIsNotNone(column)
        snapshot = column["slot_and_daily"]
        self.assertIn(snapshot["state"], (lrb.STATE_ABSENT, lrb.STATE_OK))
        self.assertEqual(snapshot["slot_quotas"], dict(lrb.SLOT_QUOTAS))
        self.assertFalse(column["enforce_slot_envelope"])
        self.assertEqual(_snapshot_tree(self.tmp), {})

    def test_policy_flag_and_file_enable_envelope(self) -> None:
        budget = lrb.LifeRequestBudget(self.tmp)
        explicit = _cycle(
            self.tmp,
            requests=budget,
            budget_policy={
                "enforce_slot_envelope": True,
                "slot_envelope_category": "REFLECTION",
            },
        )
        self.assertTrue(explicit.enforce_slot_envelope)
        self.assertEqual(explicit.slot_envelope_category, "REFLECTION")
        (self.tmp / "budget_policy.json").write_text(
            json.dumps({"enforce_slot_envelope": True}), encoding="utf-8"
        )
        from_file = _cycle(self.tmp, requests=budget)
        self.assertTrue(from_file.enforce_slot_envelope)

    def test_hour_to_slot_mapping_and_read_only_gate(self) -> None:
        self.assertEqual(alc.AutonomousLifeCycle._slot_kind_for_local_hour(9),
                         lrb.SLOT_DAYTIME_ACTIVE)
        self.assertEqual(alc.AutonomousLifeCycle._slot_kind_for_local_hour(19),
                         lrb.SLOT_EVENING_WIND_DOWN)
        self.assertEqual(alc.AutonomousLifeCycle._slot_kind_for_local_hour(23),
                         lrb.SLOT_NIGHT_REST)
        budget = lrb.LifeRequestBudget(self.tmp)
        cycle = _cycle(self.tmp, requests=budget)
        gate = cycle._slot_envelope_gate("2026-11-23T09:00:00+08:00")
        self.assertTrue(gate["checked"])
        self.assertTrue(gate["allowed"])
        self.assertEqual(_snapshot_tree(self.tmp), {})

    def test_consumption_is_recorded_once_per_operation_key(self) -> None:
        budget = lrb.LifeRequestBudget(self.tmp)
        cycle = _cycle(self.tmp, requests=budget)
        first = cycle._record_slot_envelope_consumption(
            "2026-11-23T09:00:00+08:00", operation_key="round:1"
        )
        self.assertTrue(first["allowed"])
        replay = cycle._record_slot_envelope_consumption(
            "2026-11-23T09:00:00+08:00", operation_key="round:1"
        )
        self.assertTrue(replay.get("already_applied"))
        snapshot = budget.slot_and_daily_snapshot(
            now_dt=datetime.fromisoformat("2026-11-23T09:00:00+08:00")
        )
        self.assertEqual(snapshot["day_total"], 1)


class RepresentationLeaseEnforcementTest(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="v09-lease-"))
        self.addCleanup(lambda: _cleanup(self.root))

    def _write_state(self, state: dict) -> None:
        path = self.root / "governance" / "v02_representation_lease_forget_state.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(state), encoding="utf-8")

    def test_missing_lease_is_permissive_and_zero_write(self) -> None:
        gate = rlf.enforce_active_representation_lease(self.root, scope="private_diary", now_iso=T0)
        self.assertTrue(gate["allowed"])
        self.assertEqual(gate["reason"], "NO_RESTRICTIVE_LEASE")
        self.assertEqual(_snapshot_tree(self.root), {})

    def test_revoked_and_expired_leases_block(self) -> None:
        rlf.upsert_or_revoke_representation_lease(
            self.root, action="issue", scope="private_diary", ttl_minutes=60, now_iso=T0
        )
        active = rlf.enforce_active_representation_lease(self.root, scope="private_diary", now_iso=T0)
        self.assertTrue(active["allowed"])
        self.assertEqual(active["reason"], "LEASE_ACTIVE")
        rlf.upsert_or_revoke_representation_lease(
            self.root, action="revoke", scope="private_diary", now_iso=T0
        )
        revoked = rlf.enforce_active_representation_lease(self.root, scope="private_diary", now_iso=T0)
        self.assertFalse(revoked["allowed"])
        self.assertEqual(revoked["reason"], "REPRESENTATION_LEASE_REVOKED")

        rlf.upsert_or_revoke_representation_lease(
            self.root, action="issue", scope="personal_artifact", ttl_minutes=1, now_iso=T0
        )
        expired = rlf.enforce_active_representation_lease(
            self.root, scope="personal_artifact", now_iso="2026-11-23T10:05:00+08:00"
        )
        self.assertFalse(expired["allowed"])
        self.assertEqual(expired["reason"], "REPRESENTATION_LEASE_EXPIRED")

    def test_unified_forget_barrier_blocks_named_scope(self) -> None:
        self._write_state({
            "schema": rlf.SCHEMA_VERSION,
            "revision": 0,
            "last_control_deletion_seq": 0,
            "last_control_revocation_seq": 0,
            "leases": {},
            "sources": {"private_diary": {"status": rlf.LIFECYCLE_TOMBSTONED}},
        })
        gate = rlf.enforce_active_representation_lease(self.root, scope="private_diary", now_iso=T0)
        self.assertFalse(gate["allowed"])
        self.assertEqual(gate["reason"], "FORGET_BARRIER_BLOCKED")

    def test_grant_bound_combined_veto_blocks_revoked_grant(self) -> None:
        live = {
            "schema": "nyairo.v02.live_rep_leases.v1",
            "leases": [{
                "lease_id": "rl-skill",
                "scope": "skill_book",
                "issued_at": T0,
                "expires_at": "2026-11-23T12:00:00+08:00",
                "revoked": False,
                "grant_id": "g-1",
            }],
        }
        path = self.root / "v02" / "representation_leases.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(live), encoding="utf-8")
        self._write_state({
            "schema": rlf.SCHEMA_VERSION,
            "revision": 1,
            "last_control_deletion_seq": 0,
            "last_control_revocation_seq": 0,
            "leases": {"g-1": {
                "grant_id": "g-1",
                "expires_at": "2026-11-23T12:00:00+08:00",
                "revocation": {"revoked": True},
                "use_count": 0,
                "max_uses": 1,
            }},
        })
        gate = rlf.enforce_active_representation_lease(self.root, scope="skill_book", now_iso=T0)
        self.assertFalse(gate["allowed"])
        self.assertEqual(gate["reason"], rlf.CODE_LEASE_REVOKED_BEFORE_DISPATCH)


class DailyTickP12AndRolloverTest(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="v09-p12-"))
        self.addCleanup(lambda: _cleanup(self.root))

    def _seed_state(self) -> Path:
        state = asp.build_default_state()
        state["autobiography"]["episodes"].append({
            "episode_id": "ep_0001",
            "period_id": "2026-11-23",
            "domain": "daily_life",
            "title": "傍晚散步",
            "summary": "沿着海堤走了十分钟",
            "outcome": "succeeded",
            "arc_id": "arc_ep_0001",
            "arc_status": "succeeded",
            "occurred_at": "2026-11-23T12:00:00+08:00",
            "visibility": "shared",
            "shared": True,
            "source_ref": "autobiography:episode:ep_0001",
            "importance_signal": 0.5,
            "capability_evidence_refs": [],
            "recorded_at": "2026-11-23T12:00:00+08:00",
        })
        state["budget"]["current_utc_day"] = "2026-11-22"
        state["budget"]["current_local_day"] = "2026-11-22"
        state["budget"]["last_wall_clock_iso"] = "2026-11-22T09:00:00+08:00"
        path = self.root / "state" / "v02_autobiography_skill_provenance.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(state), encoding="utf-8")
        return path

    def test_empty_root_tick_is_zero_write(self) -> None:
        loop_bridge.run_v02_v03_daily_tick(self.root, now_iso="2026-11-24T09:00:00+08:00")
        self.assertEqual(_snapshot_tree(self.root), {})

    def test_p12_snapshot_and_rollover_are_idempotent(self) -> None:
        path = self._seed_state()
        first = loop_bridge.run_v02_v03_daily_tick(
            self.root, now_iso="2026-11-24T09:00:00+08:00"
        )
        report = first["p12_and_budget_rollover"]
        self.assertEqual(report["period_summary_compiled"]["period_id"], "2026-11-23")
        self.assertIsNotNone(report["narrative_snapshot_appended"])
        self.assertIsNotNone(report["budget_rollover"])
        after_first = json.loads(path.read_text(encoding="utf-8"))
        snapshot_count = len(after_first["autobiography"]["versioned_narrative_snapshots"])
        self.assertEqual(snapshot_count, 1)

        second = loop_bridge.run_v02_v03_daily_tick(
            self.root, now_iso="2026-11-24T09:00:00+08:00"
        )
        second_report = second["p12_and_budget_rollover"]
        self.assertIsNone(second_report["period_summary_compiled"])
        self.assertIsNone(second_report["narrative_snapshot_appended"])
        after_second = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(
            len(after_second["autobiography"]["versioned_narrative_snapshots"]),
            snapshot_count,
        )


class HeartbeatHooksTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="v09-hb-"))
        self.addCleanup(lambda: _cleanup(self.tmp))
        self.mod = importlib.import_module("nyairo_day")

    def _write_dwell(self, updated_at: str) -> Path:
        import life_dwell

        path = life_dwell.life_dwell_state_path(self.tmp)
        path.parent.mkdir(parents=True, exist_ok=True)
        state = life_dwell.default_life_dwell_state()
        state["updated_at"] = updated_at
        path.write_text(json.dumps(state), encoding="utf-8")
        return path

    def _write_social(self, *, cooked_at: str, window_end: str) -> Path:
        state = ecology.default_state()
        state["kitchen"]["cooked_dishes"].append({
            "dish_id": "dish_1",
            "title": "番茄汤",
            "serving_kind": "meal",
            "container_id": "ceramic_bowl",
            "portions_created": 3,
            "portions_remaining": 2,
            "ingredients_used": [],
            "cooked_at": cooked_at,
            "last_heated_at": cooked_at,
            "reheated_count": 0,
            "refrigerated": False,
            "was_refrigerated": False,
            "refrigerated_at": None,
            "dish_sent_to_sink": False,
            "status": "ready",
        })
        state["npc_ecology"]["commitments"].append({
            "commitment_id": "npccommit-1",
            "npc_id": "bookseller",
            "npc_name": "旧书店老板",
            "location_id": "old_bookstore",
            "place_label": "旧书店",
            "window_start_iso": "2026-11-23T09:00:00+08:00",
            "window_end_iso": window_end,
            "purpose": "还书",
            "status": "scheduled",
            "outcome_note": None,
            "affection_penalty": 0,
            "created_at": T0,
            "resolved_at": None,
        })
        path = ecology.state_file_path(self.tmp)
        path.parent.mkdir(parents=True, exist_ok=True)
        ecology.save_state_atomic(self.tmp, state)
        return path

    def _write_tension(self, *, with_note: bool) -> Path:
        state = et_view.default_emotional_tension_state(self.tmp)
        state["instance_seed"] = "seed-parity"
        now_dt = datetime.fromisoformat(T0)
        window = et_view.derive_weekly_low_mood_window(state["instance_seed"], now_dt)
        if isinstance(window, dict):
            key = str(window.get("window_key") or "")
            state["low_mood_domain"]["last_seen_window_key"] = key
            state["low_mood_domain"]["last_settled_window_key"] = key
        if with_note:
            state["missing_domain"]["kept_notes"] = [{
                "note_id": "note_1",
                "source_ref": "life:missing:1",
                "source_domain": "daily_life",
                "kind": "FOUND",
                "summary": "想起他上次留下的那把伞",
                "created_at": "2026-11-23T00:00:00+08:00",
            }]
        et_view.write_emotional_tension_state(self.tmp, state)
        return et_view.emotional_tension_state_path(self.tmp)

    def test_empty_root_hooks_are_zero_write(self) -> None:
        self.assertIsNone(self.mod._maybe_tick_host_gap_sensing(self.tmp, T0))
        self.assertIsNone(self.mod._maybe_tick_v03_embodied_kitchen_and_npc(self.tmp, T0))
        self.assertIsNone(self.mod._maybe_tick_emotional_tension(self.tmp, T0))
        self.assertEqual(_snapshot_tree(self.tmp), {})

    def test_populated_idle_root_is_zero_write(self) -> None:
        self._write_dwell(T0)
        self._write_social(cooked_at=T0, window_end="2026-11-23T12:00:00+08:00")
        self._write_tension(with_note=False)
        before = _snapshot_tree(self.tmp)
        later = "2026-11-23T10:01:00+08:00"
        self.assertIsNone(self.mod._maybe_tick_host_gap_sensing(self.tmp, later))
        self.assertIsNone(self.mod._maybe_tick_v03_embodied_kitchen_and_npc(self.tmp, later))
        self.assertIsNone(self.mod._maybe_tick_emotional_tension(self.tmp, later))
        self.assertEqual(_snapshot_tree(self.tmp), before)

    def test_host_gap_over_fifteen_minutes_records_honest_receipt(self) -> None:
        self._write_dwell(T0)
        later = "2026-11-23T10:20:00+08:00"
        report = self.mod._maybe_tick_host_gap_sensing(self.tmp, later)
        self.assertIsNotNone(report)
        self.assertEqual(report["kind"], "HOST_GAP")
        self.assertEqual(report["cognitive_backfill_count"], 0)
        self.assertEqual(report["fabricated_memories"], 0)
        state = json.loads(
            (self.tmp / "life" / "life_dwell.json").read_text(encoding="utf-8")
        )
        self.assertEqual(len(state["host_gaps"]), 1)
        self.assertEqual(state["host_gaps"][0]["kind"], "HOST_GAP")

    def test_due_dish_and_npc_window_advance_once(self) -> None:
        self._write_social(
            cooked_at="2026-11-21T10:00:00+08:00",
            window_end="2026-11-23T09:00:00+08:00",
        )
        report = self.mod._maybe_tick_v03_embodied_kitchen_and_npc(self.tmp, T0)
        self.assertIsNotNone(report)
        self.assertEqual(report["spoiled_dish_ids"], ["dish_1"])
        self.assertEqual(report["missed_commitment_ids"], ["npccommit-1"])
        self.assertFalse(report["relationship_score_mutated"])
        state = ecology.load_state_readonly(self.tmp)
        dish = state["kitchen"]["cooked_dishes"][0]
        self.assertEqual(dish["portions_remaining"], 2)
        self.assertIn("spoiled_at", dish)
        commitment = state["npc_ecology"]["commitments"][0]
        self.assertEqual(commitment["status"], "missed_honestly")
        self.assertEqual(commitment["affection_penalty"], 0)
        self.assertIsNone(
            self.mod._maybe_tick_v03_embodied_kitchen_and_npc(self.tmp, T0)
        )

    def test_matured_missing_note_is_marked_once(self) -> None:
        self._write_tension(with_note=True)
        report = self.mod._maybe_tick_emotional_tension(self.tmp, T0)
        self.assertIsNotNone(report)
        self.assertTrue(report["matured_missing_note"])
        state, err = et_view.read_emotional_tension_state(self.tmp)
        self.assertIsNone(err)
        self.assertIn("note_1", state["missing_domain"]["outreach_matured_note_ids"])
        self.assertIsNone(self.mod._maybe_tick_emotional_tension(self.tmp, T0))


class ErrataParityTest(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="v09-errata-"))
        self.addCleanup(lambda: _cleanup(self.root))

    def test_err05_integer_consumables_and_derived_ratio(self) -> None:
        state = ecology.default_state()
        state["kitchen"]["cooked_dishes"].append({
            "dish_id": "dish_1",
            "title": "饭团",
            "serving_kind": "meal",
            "container_id": None,
            "portions_created": 3,
            "portions_remaining": 2,
            "ingredients_used": [],
            "cooked_at": T0,
            "last_heated_at": T0,
            "reheated_count": 0,
            "refrigerated": False,
            "was_refrigerated": False,
            "refrigerated_at": None,
            "dish_sent_to_sink": False,
            "status": "ready",
        })
        projected = ecology.project_embodied_social_state(
            self.root, state=state, has_subject_capability=True, now_iso=T0
        )
        dish = projected["kitchen"]["cooked_dishes"][0]
        self.assertEqual(dish["consumed_portions"], 1)
        self.assertAlmostEqual(dish["consumed_ratio"], 0.3333, places=4)
        self.assertTrue(dish["consumed_ratio_derived_read_only"])
        self.assertNotIn("consumed_ratio", state["kitchen"]["cooked_dishes"][0])
        self.assertIsInstance(dish["portions_remaining"], int)

    def test_err06_numeric_affinity_is_refused_and_advance_writes_none(self) -> None:
        state = ecology.default_state()
        with self.assertRaises(ecology.EmbodiedEcologyError) as ctx:
            ecology.apply_record_relationship_anchor(
                state,
                anchor_category="trust_by_domain",
                domain="daily_care",
                trust_stance=7,
                now_iso=T0,
            )
        self.assertEqual(ctx.exception.reason_code, "INVALID_FIELDS")
        state["npc_ecology"]["commitments"].append({
            "commitment_id": "npccommit-1",
            "status": "scheduled",
            "window_start_iso": "2026-11-23T09:00:00+08:00",
            "window_end_iso": "2026-11-23T09:30:00+08:00",
            "affection_penalty": 0,
        })
        result = ecology.advance_elapsed_kitchen_and_npc(state, now_iso=T0)
        self.assertFalse(result["relationship_score_mutated"])
        self.assertEqual(
            state["relationship_anchors"]["partner"]["trust_by_domain"],
            ecology._default_relationship_anchors()["partner"]["trust_by_domain"],
        )

    def test_err09_partner_private_drawer_is_explicitly_refused(self) -> None:
        project = ecology.project_embodied_social_state(
            self.root, state=ecology.default_state(),
            has_subject_capability=False, now_iso=T0,
        )
        drawer = project["kitchen"]["zones"]["chiyo_snack_drawer"]
        self.assertEqual(drawer["status"], "PRIVATE")
        self.assertEqual(drawer["reason_code"], "PRIVATE_REFUSED")
        self.assertFalse(drawer["visible_to_partner"])
        self.assertTrue(drawer["private_refused"])
        self.assertEqual(drawer["summary_cn"], "私有、不可查看")
        subject = ecology.project_embodied_social_state(
            self.root, state=ecology.default_state(),
            has_subject_capability=True, now_iso=T0,
        )
        subject_drawer = subject["kitchen"]["zones"]["chiyo_snack_drawer"]
        self.assertEqual(subject_drawer["status"], "AVAILABLE")
        self.assertTrue(subject_drawer["visible_to_partner"])
        self.assertFalse(subject_drawer["private_refused"])

    def test_err10_host_down_alias_normalized_to_host_gap(self) -> None:
        normalized = loop_bridge._normalize_host_gap_report_zero_write({
            "kind": "HOST_DOWN",
            "original_kind": "HOST_DOWN",
            "from_iso": "2026-11-23T09:00:00+08:00",
            "to_iso": T0,
            "offline_seconds": 3600,
        })
        self.assertEqual(normalized["kind"], "HOST_GAP")
        self.assertEqual(normalized["original_kind"], "HOST_DOWN")
        self.assertEqual(normalized["cognitive_backfill_count"], 0)
        self.assertEqual(normalized["fabricated_memories"], 0)


if __name__ == "__main__":
    unittest.main()
