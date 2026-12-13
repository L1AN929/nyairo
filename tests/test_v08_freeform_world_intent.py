#!/usr/bin/env python3
"""v0.8 free-form world intent: one self-proposed action inside the ordinary day.

The tests exercise the real chain, not a mock of it:

* the pure shape/observed-ref rules (``life_freeform_world_intent``);
* the real ``v02_v03_daily_loop_bridge`` collection -> descriptor -> ``OPEN_MATTER_ACT``
  event -> ``settle_v02_v03_round_consequences`` -> real
  ``v08_universal_matter.compose_open_act`` owner write;
* the real ``AutonomousLifeCycle`` + AG-1 + World owner seam with a scripted (zero-LLM)
  cognition that proposes a draft.  Only POSIX runs this half (the owner fixture needs
  ``fcntl`` / AF_UNIX), exactly like the existing cycle tests.

No product model is called anywhere.
"""

from __future__ import annotations

import copy
import json
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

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

import life_freeform_world_intent as ffwi  # noqa: E402
import v02_v03_daily_loop_bridge as bridge  # noqa: E402
from components.world.scripts import v08_universal_matter as matter  # noqa: E402

T0 = "2026-11-15T09:00:00+08:00"


# ---------------------------------------------------------------------------
# Seeding: two arbitrarily named objects and two areas, in two id/label configs.
# ---------------------------------------------------------------------------

CONFIG_A = {
    "object_a": "alpha_keepsake",
    "object_b": "alpha_pen",
    "area_a": "alpha_desk",
    "area_b": "alpha_shelf",
    "label_a": "任意小摆件",
    "label_b": "任意勾线笔",
    "area_label_a": "任意工作台",
    "area_label_b": "任意搁架",
}
CONFIG_B = {
    "object_a": "beta_trinket",
    "object_b": "beta_brush",
    "area_a": "beta_counter",
    "area_b": "beta_tray",
    "label_a": "另一种小物",
    "label_b": "另一种画笔",
    "area_label_a": "另一种台面",
    "area_label_b": "另一种托盘",
}


def _zone(zone_id: str, label: str) -> dict:
    return {
        "zone_id": zone_id,
        "label_cn": label,
        "ambient_zone": "room",
        "water_source": False,
        "capacity_slots": 6,
        "visibility": "shared",
        "surface_cleanliness": "clean",
    }


def _object(object_id: str, label: str, parent_id: str, *, kind: str = "keepsake") -> dict:
    return {
        "object_id": object_id,
        "label_cn": label,
        "item_kind": kind,
        "parent_id": parent_id,
        "capacity_slots": 0,
        "visibility": "shared",
        "subject_last_seen_parent": parent_id,
    }


def _seed_matter(root: Path, cfg: dict, *, objects: bool = True) -> None:
    world = root / "world"
    world.mkdir(parents=True, exist_ok=True)
    doc = {
        "schema_version": matter.SCHEMA_VERSION,
        "revision": 0,
        "zones": {
            cfg["area_a"]: _zone(cfg["area_a"], cfg["area_label_a"]),
            cfg["area_b"]: _zone(cfg["area_b"], cfg["area_label_b"]),
        },
        "matter_objects": (
            {
                cfg["object_a"]: _object(cfg["object_a"], cfg["label_a"], cfg["area_a"]),
                cfg["object_b"]: _object(
                    cfg["object_b"], cfg["label_b"], cfg["area_a"], kind="tool"),
            }
            if objects else {}
        ),
    }
    (world / "v08_matter_space.json").write_text(
        json.dumps(doc, ensure_ascii=False), encoding="utf8")


def _matter_parent(root: Path, object_id: str) -> str:
    view = matter.read_matter_space_view(root)
    for row in view.get("objects") or ():
        if str(row.get("object_id")) == object_id:
            return str(row.get("parent_id") or "")
    raise AssertionError("object not found: %s" % object_id)


# ---------------------------------------------------------------------------
# Pure rules
# ---------------------------------------------------------------------------


class FreeformIntentRulesTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="v08-freeform-rules-")
        self.root = Path(self._tmp.name)
        self.cfg = CONFIG_A
        _seed_matter(self.root, self.cfg)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _observed(self) -> list[dict]:
        view = matter.read_matter_space_view(self.root)
        return ffwi.observed_refs_from_matter_view(view)

    def test_observed_refs_are_the_two_objects_and_two_areas(self) -> None:
        rows = self._observed()
        refs = {row["ref"] for row in rows}
        self.assertIn(self.cfg["object_a"], refs)
        self.assertIn(self.cfg["object_b"], refs)
        self.assertIn(self.cfg["area_a"], refs)
        self.assertIn(self.cfg["area_b"], refs)
        kinds = {row["ref"]: row["kind"] for row in rows}
        self.assertEqual(kinds[self.cfg["object_a"]], "object")
        self.assertEqual(kinds[self.cfg["area_a"]], "area")

    def test_private_matter_is_never_offered(self) -> None:
        view = matter.read_matter_space_view(self.root)
        view = copy.deepcopy(view)
        for zone in view["zones"]:
            if zone["zone_id"] == self.cfg["area_b"]:
                zone["visibility"] = "private"
        refs = {row["ref"] for row in ffwi.observed_refs_from_matter_view(view)}
        self.assertNotIn(self.cfg["area_b"], refs)

    def test_valid_draft_round_trips_to_owner_payload(self) -> None:
        draft = {
            "purpose_cn": "把它挪到旁边那处",
            "steps": [{
                "op": "PLACE_OR_MOVE",
                "object_id": self.cfg["object_a"],
                "target_parent_id": self.cfg["area_b"],
            }],
        }
        normalized = ffwi.validate_intent(draft, [r["ref"] for r in self._observed()])
        payload = ffwi.build_open_act_payload(normalized)
        self.assertEqual(payload["intent_cn"], "把它挪到旁边那处")
        self.assertEqual(payload["steps"][0]["op"], "PLACE_OR_MOVE")

    def test_unobserved_target_is_refused(self) -> None:
        draft = {
            "purpose_cn": "动一个没看见的东西",
            "steps": [{"op": "OBSERVE_OBJECT", "object_id": "ghost_object"}],
        }
        with self.assertRaises(ffwi.FreeformIntentError) as caught:
            ffwi.validate_intent(draft, [r["ref"] for r in self._observed()])
        self.assertEqual(caught.exception.reason_code, "FREEFORM_TARGET_NOT_OBSERVED")

    def test_unsupported_primitive_is_refused(self) -> None:
        draft = {
            "purpose_cn": "用一个没被答应的动作",
            "steps": [{"op": "TELEPORT", "object_id": self.cfg["object_a"]}],
        }
        with self.assertRaises(ffwi.FreeformIntentError) as caught:
            ffwi.validate_intent(draft, [r["ref"] for r in self._observed()])
        self.assertEqual(caught.exception.reason_code, "UNSUPPORTED_PRIMITIVE")

    def test_forged_key_or_extra_field_is_refused(self) -> None:
        for draft in (
            {"purpose_cn": "伪造键", "steps": [], "operation_key": "x"},
            {"purpose_cn": "伪造步内键",
             "steps": [{"op": "OBSERVE_OBJECT", "object_id": self.cfg["object_a"],
                        "receipt_ref": "x"}]},
        ):
            with self.assertRaises(ffwi.FreeformIntentError):
                ffwi.validate_intent(draft, [r["ref"] for r in self._observed()])


# ---------------------------------------------------------------------------
# Real bridge + real World owner
# ---------------------------------------------------------------------------


class _BridgeBase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="v08-freeform-bridge-")
        self.root = Path(self._tmp.name)
        (self.root / "phone").mkdir()
        self.cfg = CONFIG_A
        _seed_matter(self.root, self.cfg)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def collect(self) -> dict:
        return bridge.collect_v02_v03_loop_candidates(self.root, now_iso=T0)

    @staticmethod
    def freeform_descriptor(collected: dict) -> dict | None:
        for desc in (collected.get("descriptors") or {}).values():
            if desc.get("freeform_kind") == "open_act":
                return dict(desc)
        return None

    @staticmethod
    def candidate_for_freeform(collected: dict) -> dict:
        for cand in collected.get("candidates") or ():
            if any(str(ref).startswith("v08_freeform:")
                   for ref in (cand.get("target_refs") or ())):
                return dict(cand)
        raise AssertionError("free-form candidate not offered")

    def draft(self, cfg: dict | None = None) -> dict:
        cfg = cfg or self.cfg
        return {
            "purpose_cn": "把眼前这件小东西挪到另一处",
            "steps": [{
                "op": "PLACE_OR_MOVE",
                "object_id": cfg["object_a"],
                "target_parent_id": cfg["area_b"],
            }],
        }

    def event(self, collected: dict, decision_id: str, draft: dict | None = None) -> dict:
        payload = ffwi.build_open_act_payload(
            ffwi.validate_intent(draft or self.draft(), self._observed_refs(collected)))
        event = bridge.v02_v03_round_event_for_selected_candidate(
            collected,
            ffwi.FREEFORM_CANDIDATE_REF,
            decision_id=decision_id,
            freeform_open_act_payload=payload,
        )
        self.assertIsInstance(event, dict)
        return event

    def _observed_refs(self, collected: dict) -> list[str]:
        desc = self.freeform_descriptor(collected)
        assert desc is not None
        return [str(row.get("ref")) for row in (desc.get("observed_refs") or ())]


class FreeformBridgeOwnerTest(_BridgeBase):
    def test_positive_two_configs_use_the_same_path_and_move_the_real_object(self) -> None:
        for cfg in (CONFIG_A, CONFIG_B):
            with self.subTest(config=cfg["object_a"]):
                self._tmp.cleanup()
                self._tmp = tempfile.TemporaryDirectory(prefix="v08-freeform-bridge-")
                self.root = Path(self._tmp.name)
                (self.root / "phone").mkdir()
                _seed_matter(self.root, cfg)
                self.cfg = cfg
                collected = self.collect()
                desc = self.freeform_descriptor(collected)
                self.assertIsNotNone(desc)
                # The ordinary candidate menu has no dedicated action on the target object.
                for cand in collected.get("candidates") or ():
                    refs = [str(ref) for ref in (cand.get("target_refs") or ())]
                    self.assertNotIn(cfg["object_a"], refs)

                before = _matter_parent(self.root, cfg["object_a"])
                self.assertEqual(before, cfg["area_a"])
                settled = bridge.settle_v02_v03_round_consequences(
                    self.root, self.event(collected, "dec-freeform-1"), now_iso=T0)
                self.assertTrue(settled.get("settled"), settled)
                self.assertEqual(settled.get("status"), "APPLIED", settled)
                self.assertEqual(_matter_parent(self.root, cfg["object_a"]), cfg["area_b"])
                act = (settled.get("details") or {}).get("v08_matter_act") or {}
                self.assertEqual(act.get("status"), "applied", act)
                self.assertGreaterEqual(int(act.get("steps_applied") or 0), 1)

    def test_replay_of_the_same_operation_writes_once(self) -> None:
        collected = self.collect()
        event = self.event(collected, "dec-replay-1")
        first = bridge.settle_v02_v03_round_consequences(self.root, event, now_iso=T0)
        self.assertTrue(first.get("settled"), first)
        revision = matter.read_matter_space_view(self.root).get("revision")
        replay = bridge.settle_v02_v03_round_consequences(self.root, event, now_iso=T0)
        self.assertTrue(replay.get("already_applied"), replay)
        self.assertEqual(matter.read_matter_space_view(self.root).get("revision"), revision)
        self.assertEqual(_matter_parent(self.root, self.cfg["object_a"]), self.cfg["area_b"])

    def test_owner_unknown_defers_and_never_writes_or_rekeys(self) -> None:
        collected = self.collect()
        event = self.event(collected, "dec-unknown-1")
        unknown = dict(event, effect_state="UNKNOWN")
        deferred = bridge.settle_v02_v03_round_consequences(
            self.root, unknown, now_iso=T0)
        self.assertEqual(deferred.get("status"), "DEFERRED_UNKNOWN", deferred)
        self.assertEqual(_matter_parent(self.root, self.cfg["object_a"]), self.cfg["area_a"])
        # The same operation key is then settled exactly once when the owner answer is known.
        applied = bridge.settle_v02_v03_round_consequences(self.root, event, now_iso=T0)
        self.assertTrue(applied.get("settled"), applied)
        self.assertEqual(_matter_parent(self.root, self.cfg["object_a"]), self.cfg["area_b"])
        replay = bridge.settle_v02_v03_round_consequences(self.root, event, now_iso=T0)
        self.assertTrue(replay.get("already_applied"), replay)

    def test_bad_drafts_never_reach_the_owner(self) -> None:
        collected = self.collect()
        before = _matter_parent(self.root, self.cfg["object_a"])
        observed = self._observed_refs(collected)
        for draft in (
            {"purpose_cn": "没看见的东西", "steps": [
                {"op": "OBSERVE_OBJECT", "object_id": "ghost_object"}]},
            {"purpose_cn": "不支持的动作", "steps": [
                {"op": "TELEPORT", "object_id": self.cfg["object_a"]}]},
            {"purpose_cn": "伪造键", "steps": [
                {"op": "OBSERVE_OBJECT", "object_id": self.cfg["object_a"]}],
             "operation_key": "forged"},
        ):
            with self.assertRaises(ffwi.FreeformIntentError):
                ffwi.validate_intent(draft, observed)
        self.assertEqual(_matter_parent(self.root, self.cfg["object_a"]), before)

    def test_no_observed_matter_means_no_channel(self) -> None:
        self._tmp.cleanup()
        self._tmp = tempfile.TemporaryDirectory(prefix="v08-freeform-bridge-")
        self.root = Path(self._tmp.name)
        (self.root / "phone").mkdir()
        _seed_matter(self.root, CONFIG_A, objects=False)
        # The shipped catalogue exposes its seven home anchors whenever the instance
        # is at home, so an empty matter file alone is not "nothing observable".
        # Put the fixture away from home with no authored world package: the owner
        # then has no observable object at all, and the structural zones alone do
        # not satisfy the channel's object+area precondition.
        (self.root / "world" / "world_runtime.json").write_text(
            json.dumps({"current_location_id": "elsewhere_no_package"}),
            encoding="utf8")
        collected = self.collect()
        self.assertIsNone(self.freeform_descriptor(collected))

    def test_event_without_a_draft_is_not_executable(self) -> None:
        collected = self.collect()
        event = bridge.v02_v03_round_event_for_selected_candidate(
            collected, ffwi.FREEFORM_CANDIDATE_REF, decision_id="dec-no-draft")
        self.assertIsNone(event)
        self.assertEqual(_matter_parent(self.root, self.cfg["object_a"]), self.cfg["area_a"])


# ---------------------------------------------------------------------------
# Real cycle + AG-1 + World owner (POSIX only)
# ---------------------------------------------------------------------------

try:  # pragma: no cover - platform gate only
    from test_one_day_life import CycleTest as _CycleTest, StubWriter, posix_only
    import agency_decision_ag1 as ag1
    import autonomous_life_assembly as assembly
    import autonomous_life_cycle as alc
    import autonomous_life_resident as resident
    import autonomous_life_runner as life_runner
    import one_day_life as odl

    _FIXTURE_ERROR = None
except Exception as _exc:  # noqa: BLE001 - native Windows has no fcntl / AF_UNIX
    _FIXTURE_ERROR = "%s: %s" % (type(_exc).__name__, _exc)
    _CycleTest = unittest.TestCase
    posix_only = unittest.skipIf(True, "real owner fixture needs POSIX")

needs_fixture = unittest.skipIf(
    globals().get("_FIXTURE_ERROR") is not None,
    "real owner fixture unavailable: %s" % globals().get("_FIXTURE_ERROR", ""),
)


class _FreeformCognition:
    """Zero-product-model decision: selects the free-form candidate and emits a draft."""

    def __init__(self, *, draft: dict | None, mode: str = "positive") -> None:
        self.draft = copy.deepcopy(draft)
        self.mode = mode
        self.call_count = 0

    def invoke(self, request, *, schema_retry_index: int = 0):
        self.call_count += 1
        candidates = [dict(c) for c in (getattr(request, "candidates", []) or [])]
        allowed = [str(code) for code in (getattr(request, "allowed_reason_codes", []) or [])]
        freeform = None
        for cand in candidates:
            if any(str(ref).startswith("v08_freeform:")
                   for ref in (cand.get("target_refs") or ())):
                freeform = cand
                break
        raw: dict = {
            "decision": ag1.DECISION_NO_ACTION,
            "selected_candidate_id": None,
            "reason_codes": allowed[:1],
            "short_rationale": "stub: 这一轮先不动。",
            "deferred_candidate_ids": [],
        }
        if self.mode == "positive" and freeform is not None:
            raw.update({
                "decision": ag1.DECISION_START,
                "selected_candidate_id": freeform.get("candidate_id"),
                "freeform_world_intent": copy.deepcopy(self.draft),
            })
        elif self.mode == "draft_without_selection":
            # NO_ACTION with a smuggled draft: AG-1 must refuse it.
            raw["freeform_world_intent"] = copy.deepcopy(self.draft)
        return ag1.CognitiveDecisionResponse(
            model_run_ref="model_run:stub:%d" % self.call_count,
            model_id="stub:v08-freeform",
            model_version="v08-freeform-stub-v1",
            raw_output=raw,
            latency_ms=1,
        )


@posix_only
@needs_fixture
class FreeformCycleSeamTest(_CycleTest):
    def _build(self, cognition):
        data = self._prepared_instance()
        env = self.instance_env()
        writer = StubWriter()
        runtime, port = self._runtime(cognition, env, data)
        cycle = alc.AutonomousLifeCycle(
            runtime, artifact_port=port, subject_id=data["subject_id"],
            writer=writer, enabled=True, env=env,
        )
        return data, env, cycle

    def _day_root(self, cycle) -> Path:
        return cycle._resolve_v02_v03_day_root_for_cycle(bridge)

    def _tick(self, env, cycle, now_iso: str) -> dict:
        fixed = datetime.fromisoformat(now_iso)
        runner_obj = life_runner.AutonomousLifeRunner(
            cycle, state_root=odl.life_state_root(self.instance), env=env,
            clock=lambda: fixed, interval_minutes=0,
        )
        ticked = resident.AutonomousLifeResident(
            state_root=odl.life_state_root(self.instance), environment=env, act=True,
            clock=lambda: fixed, sleeper=lambda _seconds: None, monotonic=lambda: 0.0,
        )
        ticked.assembled = {
            "state": assembly.READY, "runner": runner_obj, "cycle": cycle,
        }
        try:
            return ticked.tick()
        finally:
            ticked.stop()

    def _run_positive(self, cfg: dict) -> None:
        now_iso = "2026-11-15T09:00:00+00:00"
        cycle_probe_draft = None
        cognition = _FreeformCognition(draft=cycle_probe_draft, mode="positive")
        _data, env, cycle = self._build(cognition)
        day_root = self._day_root(cycle)
        _seed_matter(day_root, cfg)

        # The draft the stub emits must name the seeded, observed refs.
        cognition.draft = {
            "purpose_cn": "把眼前这件小东西挪到另一处",
            "steps": [{
                "op": "PLACE_OR_MOVE",
                "object_id": cfg["object_a"],
                "target_parent_id": cfg["area_b"],
            }],
        }
        record = self._tick(env, cycle, now_iso)
        due = record.get("due") or {}
        self.assertEqual(due.get("decision"), "START", record)
        self.assertEqual(due.get("status"), "ACTED", record)
        self.assertEqual(cognition.call_count, 1, record)
        self.assertEqual(_matter_parent(day_root, cfg["object_a"]), cfg["area_b"])
        report = due.get("v02_v03_daily") or (due.get("extra") or {}).get(
            "v02_v03_daily") or {}
        self.assertEqual(report.get("action_kind"), "OPEN_MATTER_ACT", report)
        self.assertEqual(report.get("settlement_status"), "APPLIED", report)
        self.assertEqual(report.get("source_ref"), ffwi.FREEFORM_CANDIDATE_REF)

    def test_positive_config_a_moves_the_real_object_once(self) -> None:
        self._run_positive(CONFIG_A)

    def test_positive_config_b_uses_the_same_code_path(self) -> None:
        self._run_positive(CONFIG_B)

    def test_ghost_target_fails_closed_with_one_call(self) -> None:
        now_iso = "2026-11-15T09:00:00+00:00"
        cognition = _FreeformCognition(
            draft={
                "purpose_cn": "动一个没看见的东西",
                "steps": [{"op": "OBSERVE_OBJECT", "object_id": "ghost_object"}],
            })
        _data, env, cycle = self._build(cognition)
        day_root = self._day_root(cycle)
        _seed_matter(day_root, CONFIG_A)
        record = self._tick(env, cycle, now_iso)
        self.assertNotEqual((record.get("due") or {}).get("status"), "ACTED", record)
        self.assertEqual(cognition.call_count, 1, record)
        self.assertEqual(_matter_parent(day_root, CONFIG_A["object_a"]), CONFIG_A["area_a"])

    def test_unsupported_primitive_fails_closed_with_one_call(self) -> None:
        now_iso = "2026-11-15T09:00:00+00:00"
        cognition = _FreeformCognition(
            draft={
                "purpose_cn": "不支持的动作",
                "steps": [{"op": "TELEPORT", "object_id": "alpha_keepsake"}],
            })
        _data, env, cycle = self._build(cognition)
        day_root = self._day_root(cycle)
        _seed_matter(day_root, CONFIG_A)
        record = self._tick(env, cycle, now_iso)
        self.assertNotEqual((record.get("due") or {}).get("status"), "ACTED", record)
        self.assertEqual(cognition.call_count, 1, record)
        self.assertEqual(_matter_parent(day_root, CONFIG_A["object_a"]), CONFIG_A["area_a"])

    def test_draft_without_selecting_the_freeform_candidate_is_refused(self) -> None:
        now_iso = "2026-11-15T09:00:00+00:00"
        cognition = _FreeformCognition(
            draft={
                "purpose_cn": "没选那一条却偷偷带上草案",
                "steps": [{"op": "OBSERVE_OBJECT", "object_id": "alpha_keepsake"}],
            },
            mode="draft_without_selection")
        _data, env, cycle = self._build(cognition)
        day_root = self._day_root(cycle)
        _seed_matter(day_root, CONFIG_A)
        record = self._tick(env, cycle, now_iso)
        self.assertNotEqual((record.get("due") or {}).get("status"), "ACTED", record)
        self.assertEqual(cognition.call_count, 1, record)
        self.assertEqual(_matter_parent(day_root, CONFIG_A["object_a"]), CONFIG_A["area_a"])

    def test_no_action_creates_no_intent_activity(self) -> None:
        now_iso = "2026-11-15T09:00:00+00:00"
        cognition = _FreeformCognition(draft=None, mode="no_action")
        _data, env, cycle = self._build(cognition)
        day_root = self._day_root(cycle)
        _seed_matter(day_root, CONFIG_A)
        record = self._tick(env, cycle, now_iso)
        due = record.get("due") or {}
        self.assertEqual(due.get("decision"), "NO_ACTION", record)
        self.assertIsNone(due.get("activity_ref"), record)
        self.assertEqual(cognition.call_count, 1, record)
        self.assertEqual(_matter_parent(day_root, CONFIG_A["object_a"]), CONFIG_A["area_a"])

    def test_channel_absent_when_owner_has_no_observed_matter(self) -> None:
        now_iso = "2026-11-15T09:00:00+00:00"
        cognition = _FreeformCognition(draft=None, mode="positive")
        _data, env, cycle = self._build(cognition)
        day_root = self._day_root(cycle)
        _seed_matter(day_root, CONFIG_A, objects=False)
        record = self._tick(env, cycle, now_iso)
        # With no free-form candidate the stub selects nothing; no Activity and no write.
        due = record.get("due") or {}
        self.assertNotEqual(due.get("status"), "ACTED", record)
        self.assertEqual(cognition.call_count, 1, record)


if __name__ == "__main__":
    unittest.main()
