#!/usr/bin/env python3
"""One generic media session carried by ONE Life Activity across a pause and a rebuild.

The object is never named in code: the same path is exercised twice with only a
``use_profile`` change -- a phone-like device shipped in the example world package,
then a computer-like device with a different id, name, modes and resource policy.

The full chain asserted for both configurations:

1. the configured device appears as an ordinary daily candidate;
2. the real cycle selects it and starts one ``V02_V03`` Activity;
3. one real ``USE_OBJECT`` owner receipt advances session step 1 and deducts
   exactly the configured step cost;
4. a fresh scripted Decision parks that Activity with the same-round
   ``park_current=true`` time; LR-2 really marks it PAUSED and LR-4 owns the matching
   pending time condition;
5. before the due instant, upkeep and a fresh decision leave it PAUSED with no eligibility
   and no ``RESUME`` candidate; at/after due, LR-4's owner scan emits OPEN eligibility
   without resuming it;
6. after a runtime/cycle rebuild, a new Decision selects that exact ``RESUME_ELIGIBLE``
   candidate, consumes its eligibility and restores the SAME ``activity_ref``; the existing
   cycle then resolves the resumed Activity's owner-recorded origin and settles one real
   ``USE_OBJECT`` step. Ordinary ``CONTINUE_CURRENT`` steps finish only on owner receipts.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
import tempfile
import threading
import types
import unittest
from contextlib import ExitStack
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Optional
from unittest import mock

if os.name == "nt" and "fcntl" not in sys.modules:
    _win_flock_locks: dict[int, threading.RLock] = {}
    _win_flock_guard = threading.Lock()
    _win_fcntl = types.ModuleType("fcntl")
    _win_fcntl.LOCK_SH = 1  # type: ignore[attr-defined]
    _win_fcntl.LOCK_EX = 2  # type: ignore[attr-defined]
    _win_fcntl.LOCK_NB = 4  # type: ignore[attr-defined]
    _win_fcntl.LOCK_UN = 8  # type: ignore[attr-defined]

    def _win_flock(fd: int, op: int) -> None:
        with _win_flock_guard:
            lock = _win_flock_locks.setdefault(int(fd), threading.RLock())
        if op & 8:
            try:
                lock.release()
            except RuntimeError:
                pass
        elif op & 4:
            if not lock.acquire(blocking=False):
                raise BlockingIOError("resource temporarily unavailable")
        else:
            lock.acquire()

    _win_fcntl.flock = _win_flock  # type: ignore[attr-defined]
    sys.modules["fcntl"] = _win_fcntl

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

import agency_cognition_adapter as aca  # noqa: E402
import autonomous_life_cycle as cycle_mod  # noqa: E402
import life_integration_ag2 as ag2  # noqa: E402
import life_runtime_production as lrp  # noqa: E402
from agency_model_client import AgencyModelClient, ModelCallResult  # noqa: E402
from components.world.scripts import v08_universal_matter as engine  # noqa: E402

T0 = "2026-12-07T09:00:00+08:00"
MEDIA_REF_PREFIX = "v08_matter:use:"
EXAMPLE_PACKAGE = ROOT / "examples" / "worlds" / "daily_neighborhood_v1"
_EDITABLE_MODULES = (
    ROOT / "components" / "world" / "scripts" / "v08_general_object_use.py",
    ROOT / "components" / "life" / "scripts" / "autonomous_life_cycle.py",
)


def _iso_plus(minutes: int) -> str:
    return (datetime.fromisoformat(T0) + timedelta(minutes=minutes)).isoformat(timespec="seconds")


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


class _MediaSelectorTransport:
    """A deterministic Decision sequence over candidates actually offered this round."""

    backend = "scripted-transport"
    provider = "scripted"
    model = "scripted"
    send_split_capable = False

    def __init__(self, policies: tuple[str, ...] = ("START", "PAUSE", "NO_ACTION")) -> None:
        self.calls = 0
        self.policies = tuple(policies)
        self.seen_kinds: list[str] = []
        self.offers: list[dict[str, Any]] = []

    def complete(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        timeout_s: Optional[float] = None,
        max_output_tokens: Optional[int] = None,
    ) -> ModelCallResult:
        self.calls += 1
        received = json.loads(user_prompt)
        allowed = [str(code) for code in (received.get("allowed_reason_codes") or [])]
        candidates = [c for c in (received.get("candidates") or []) if isinstance(c, dict)]
        policy = self.policies[min(self.calls - 1, len(self.policies) - 1)]
        situation = received.get("situation_context") or {}
        pause = situation.get("pause_condition") or {}
        offer = {
            "policy": policy,
            "pause_condition": dict(pause),
            "candidates": [
                {
                    "candidate_id": c.get("candidate_id"),
                    "candidate_kind": c.get("candidate_kind"),
                    "source_kind": c.get("source_kind"),
                    "source_ref": c.get("source_ref"),
                    "legal_decisions": [str(x) for x in (c.get("legal_decisions") or [])],
                    "target_refs": [str(x) for x in (c.get("target_refs") or [])],
                }
                for c in candidates
            ],
        }
        self.offers.append(offer)
        decision = policy
        chosen: Optional[dict[str, Any]] = None
        if policy == "START":
            for cand in candidates:
                targets = [str(t) for t in (cand.get("target_refs") or [])]
                legal = [str(x) for x in (cand.get("legal_decisions") or [])]
                if "START" in legal and any(t.startswith(MEDIA_REF_PREFIX) for t in targets):
                    chosen = cand
                    break
        elif policy == "PAUSE":
            chosen = next((cand for cand in candidates
                           if "PAUSE" in [str(x) for x in (cand.get("legal_decisions") or [])]
                           and str(cand.get("candidate_kind") or "") == "CONTINUE_CURRENT"
                           and str(cand.get("source_kind") or "") == "CURRENT_ACTIVITY"), None)
            if not pause.get("available") or not pause.get("condition_ref"):
                chosen = None
        elif policy == "RESUME":
            chosen = next((cand for cand in candidates
                           if str(cand.get("source_kind") or "") == "RESUME_ELIGIBLE"
                           and "RESUME" in [str(x) for x in (cand.get("legal_decisions") or [])]),
                          None)
        elif policy == "CONTINUE":
            chosen = next((cand for cand in candidates
                           if str(cand.get("candidate_kind") or "") == "CONTINUE_CURRENT"
                           and "CONTINUE" in [str(x) for x in (cand.get("legal_decisions") or [])]),
                          None)
        if policy in {"START", "PAUSE", "RESUME", "CONTINUE"} and chosen is None:
            raise AssertionError("scripted %s had no matching legal candidate: %r" % (policy, offer))
        sel_id = chosen.get("candidate_id") if chosen else None
        if sel_id:
            self.seen_kinds.append(policy)
        deferred = [
            c.get("candidate_id")
            for c in candidates
            if c.get("candidate_id") and c.get("candidate_id") != sel_id
        ]
        answer = {
            "decision": decision,
            "selected_candidate_id": sel_id,
            "reason_codes": allowed[:1],
            "short_rationale": "one bounded media step",
            "deferred_candidate_ids": deferred,
        }
        if policy == "PAUSE":
            answer["reevaluation_hint_ref"] = str(pause["condition_ref"])
            answer["later_item"] = {
                "title": "稍后接着看这一段",
                "in_minutes": 5,
                "park_current": True,
            }
        return ModelCallResult(
            purpose="agency_cognition",
            provider=self.provider,
            model=self.model,
            text=json.dumps(answer, ensure_ascii=False),
            latency_ms=1,
            status=200,
            usage_source="none",
        )


class _EmptyArtifactPort:
    def available(self, *args: Any, **kwargs: Any) -> bool:
        return True

    def list_continuable_artifacts(self, *args: Any, **kwargs: Any) -> list[Any]:
        return []

    def list_artifacts(self, *args: Any, **kwargs: Any) -> list[Any]:
        return []

    def list_resumable(self, *args: Any, **kwargs: Any) -> list[Any]:
        return []

    def get_artifact(self, *args: Any, **kwargs: Any) -> None:
        return None


class V08MediaSessionActivityTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="v08-media-session-")
        self.root = Path(self._tmp.name)
        (self.root / "phone").mkdir(parents=True, exist_ok=True)
        (self.root / "state").mkdir(parents=True, exist_ok=True)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    # -- fixture -------------------------------------------------------------------

    def _install_example_package(self) -> dict[str, Any]:
        """Copy the shipped example package and return its phone-like object."""

        target = self.root / "world-package"
        shutil.copytree(EXAMPLE_PACKAGE, target, dirs_exist_ok=True)
        doc = json.loads((target / "objects.json").read_text(encoding="utf-8"))
        for obj in doc.get("objects") or []:
            caps = ((obj.get("use_profile") or {}).get("capabilities") or [])
            if any(isinstance(c, dict) and c.get("media_session") for c in caps):
                return obj
        raise AssertionError("example package carries no media-session object")

    def _install_config(self, spec: dict[str, Any]) -> dict[str, Any]:
        pkg = self.root / "world-package"
        pkg.mkdir(parents=True, exist_ok=True)
        (pkg / "objects.json").write_text(
            json.dumps({"objects": [dict(spec)]}, ensure_ascii=False), encoding="utf-8")
        return dict(spec)

    def _observe(self, object_id: str, *, now: str) -> None:
        res = engine.compose_open_act(
            self.root,
            {
                "intent_cn": "看看桌上的那台设备",
                "steps": [{"op": "OBSERVE_OBJECT", "object_id": object_id}],
            },
            now_iso=now,
        )
        self.assertEqual(res.get("status"), "applied", res)

    def _build(self, transport: _MediaSelectorTransport):
        adapter = aca.ProductionAgencyCognitionAdapter(
            client=AgencyModelClient(
                config={"provider": "scripted", "model": "scripted"},
                transport=transport,
                purpose="agency_cognition",
            ),
            timeout_s=5.0,
            max_output_tokens=512,
        )
        state_dir = (self.root / "state").resolve()
        stack = ExitStack()
        if os.name == "nt":
            stack.enter_context(mock.patch.object(lrp, "resolve_state_root", return_value=state_dir))
            _orig_open, _orig_fsync, _orig_close = os.open, os.fsync, os.close
            _dir_fds: set[int] = set()
            _next_dir_fd = [-1000]

            def _win_dir_open(path: Any, flags: int, *args: Any, **kwargs: Any) -> int:
                if flags == os.O_RDONLY and os.path.isdir(path):
                    _next_dir_fd[0] -= 1
                    fd = _next_dir_fd[0]
                    _dir_fds.add(fd)
                    return fd
                return _orig_open(path, flags, *args, **kwargs)

            def _win_dir_fsync(fd: int) -> None:
                if fd in _dir_fds:
                    return
                _orig_fsync(fd)

            def _win_dir_close(fd: int) -> None:
                if fd in _dir_fds:
                    _dir_fds.discard(fd)
                    return
                _orig_close(fd)

            stack.enter_context(mock.patch("os.open", side_effect=_win_dir_open))
            stack.enter_context(mock.patch("os.fsync", side_effect=_win_dir_fsync))
            stack.enter_context(mock.patch("os.close", side_effect=_win_dir_close))
        else:
            os.chmod(state_dir, 0o700)
        stack.__enter__()
        runtime = lrp.build_production_life_runtime(
            state_dir,
            kill_switches=ag2.LifeRuntimeKillSwitches(
                life_runtime_enabled=True,
                agency_enabled=True,
                action_execution_enabled=True,
                proactive_enabled=False,
            ),
            cognition_adapter=adapter,
            install_root=self.root,
        )
        cycle = cycle_mod.AutonomousLifeCycle(
            runtime,
            artifact_port=_EmptyArtifactPort(),
            subject_id="chiyo.global",
            writer=None,
            enabled=True,
            env={},
            world_home=str(self.root / "world"),
            max_rounds_per_day=10,
        )
        cur_now = [T0]
        cycle._business_clock = lambda: datetime.fromisoformat(cur_now[0])
        cycle._v02_v03_day_root = self.root
        return runtime, cycle, cur_now, stack

    def _owner_cap_state(self, object_id: str, capability_id: str) -> dict[str, Any]:
        raw = engine._read_state_zero_write(self.root)["matter_objects"]
        return dict(raw[object_id]["use_state"]["by_capability"][capability_id])

    # -- the one shared chain --------------------------------------------------------

    def _run_chain(self, spec: dict[str, Any]) -> dict[str, Any]:
        caps = ((spec.get("use_profile") or {}).get("capabilities") or [])
        cap = next(c for c in caps if isinstance(c, dict) and c.get("media_session"))
        session = cap["media_session"]
        object_id = str(spec["object_id"])
        cap_id = str(cap["capability_id"])
        target = int(session["target_steps"])
        step_cost = int(session.get("step_cost") or 0)
        resource_init = int(cap.get("resource_initial") or 0)
        self.assertGreaterEqual(target, 2)

        self._observe(object_id, now=T0)

        # 1) The configured device is an ordinary candidate, discovered zero-write.
        before = _snapshot(self.root)
        opps = engine.scan_matter_opportunities_zero_write(self.root, now_iso=T0)
        self.assertEqual(_snapshot(self.root), before)
        refs = [o["target_ref"] for o in opps]
        media_ref = "%s%s:%s" % (MEDIA_REF_PREFIX, object_id, cap_id)
        self.assertIn(media_ref, refs, opps)
        media_opp = next(o for o in opps if o["target_ref"] == media_ref)
        self.assertEqual(media_opp["availability_basis"], "MATTER_USE_PROFILE_MEDIA_SESSION")

        transport = _MediaSelectorTransport()
        runtime, cycle, cur_now, stack = self._build(transport)
        try:
            # 2) Start: one Activity, one real USE_OBJECT receipt.
            out1 = cycle.evaluate_once(
                trigger_ref="evt:media-round-1", observed_at=cur_now[0], act=True)
            self.assertEqual(out1.get("decision"), "START", out1)
            self.assertEqual(out1.get("outcome"), cycle_mod.OUTCOME_ACTED, out1)
            activity_ref = str(out1.get("activity_ref") or "")
            self.assertTrue(activity_ref, out1)
            act1 = runtime.activity_read.get_activity(activity_ref)
            self.assertEqual(act1.get("activity_kind"), cycle_mod.V02_V03_ACTIVITY_KIND)
            self.assertEqual(act1.get("status"), "ACTIVE", act1)
            self.assertEqual(cycle._foreground_activity_ref(), activity_ref)
            st1 = self._owner_cap_state(object_id, cap_id)
            self.assertEqual(int(st1["session_step"]), 1)
            self.assertEqual(int(st1["session_target_steps"]), target)
            self.assertFalse(bool(st1["session_complete"]))
            self.assertEqual(int(st1["resource_left"]), resource_init - step_cost)
            self.assertNotIn("completed_items", out1)
            self.assertIn(":step:1", str(act1.get("checkpoint_ref") or ""))

            # 3) A same-round PAUSE names the park basis offered by this real Decision.
            pause_at = _iso_plus(1)
            cur_now[0] = pause_at
            pause_out = cycle.evaluate_once(
                trigger_ref="evt:media-pause", observed_at=pause_at, act=True)
            self.assertEqual(pause_out.get("decision"), "PAUSE", pause_out)
            self.assertEqual(pause_out.get("outcome"), "PAUSED", pause_out)
            self.assertEqual(str(pause_out.get("activity_ref") or ""), activity_ref)
            self.assertEqual(transport.offers[1]["policy"], "PAUSE")
            pause_offer = transport.offers[1]["pause_condition"]
            self.assertTrue(pause_offer.get("available"), pause_offer)
            self.assertEqual(pause_offer.get("source"), "PARK_UNTIL_CHOSEN_TIME")
            self.assertEqual(pause_offer.get("activity_ref"), activity_ref)
            self.assertTrue(pause_offer.get("condition_ref"), pause_offer)
            paused = runtime.activity_read.get_activity(activity_ref)
            self.assertEqual(paused.get("status"), "PAUSED", paused)
            self.assertTrue(bool(paused.get("foreground_released")), paused)
            self.assertFalse(cycle._foreground_activity_ref())
            st_paused = self._owner_cap_state(object_id, cap_id)
            self.assertEqual(int(st_paused["session_step"]), 1)
            self.assertEqual(int(st_paused["resource_left"]), resource_init - step_cost)
            self.assertFalse(bool(st_paused["session_complete"]))

            condition_state = runtime.waiting_coordinator.condition_store.load_state() or {}
            conditions = list((condition_state.get("conditions") or {}).values())
            self.assertEqual(len(conditions), 1, condition_state)
            condition = dict(conditions[0])
            self.assertEqual(condition.get("status"), "PENDING", condition)
            self.assertEqual(condition.get("condition_kind"), "TIME_AT_OR_AFTER", condition)
            self.assertEqual(condition.get("activity_revision_at_bind"), paused.get("revision"),
                             condition)
            due_at = _iso_plus(6)
            self.assertEqual((condition.get("parameters") or {}).get("target_time"), due_at,
                             condition)
            eligibility_state = runtime.waiting_coordinator.eligibility_store.load_state() or {}
            self.assertEqual(list((eligibility_state.get("eligibilities") or {}).values()), [])
            lifecycle = ["ACTIVE", "PAUSED"]

            # 4) A fresh Decision before due cannot resume: the owner condition stays PENDING,
            # no OPEN eligibility exists, and AG-0 offers no RESUME_ELIGIBLE candidate.
            cur_now[0] = _iso_plus(5)
            before_due = cycle.evaluate_once(
                trigger_ref="evt:media-before-due", observed_at=cur_now[0], act=True)
            self.assertEqual(before_due.get("decision"), "NO_ACTION", before_due)
            self.assertEqual(transport.offers[2]["policy"], "NO_ACTION")
            self.assertFalse(any(
                row.get("source_kind") == "RESUME_ELIGIBLE"
                for row in transport.offers[2]["candidates"]))
            upkeep_before_due = cycle.maintain_waiting(observed_at=cur_now[0])
            self.assertEqual(upkeep_before_due.get("emitted_eligibilities"), [], upkeep_before_due)
            pending_condition = dict(
                (runtime.waiting_coordinator.condition_store.load_state().get("conditions") or {})[
                    condition["condition_id"]])
            self.assertEqual(pending_condition.get("status"), "PENDING", pending_condition)
            self.assertEqual(list((runtime.waiting_coordinator.eligibility_store.load_state().get(
                "eligibilities") or {}).values()), [])
            st_before_due = self._owner_cap_state(object_id, cap_id)
            self.assertEqual(int(st_before_due["session_step"]), 1)
            self.assertEqual(int(st_before_due["resource_left"]), resource_init - step_cost)
            self.assertEqual(runtime.activity_read.get_activity(activity_ref)["status"], "PAUSED")
            lifecycle.append("PAUSED/CONDITION_PENDING")

            # 5) Only LR-4's real due scan opens eligibility; it still does not resume.
            cur_now[0] = due_at
            upkeep_due = cycle.maintain_waiting(observed_at=due_at)
            due_scan = dict(upkeep_due.get("due_agenda") or {})
            self.assertEqual(int(due_scan.get("emitted_eligibilities") or 0), 1, upkeep_due)
            self.assertFalse(bool(upkeep_due.get("auto_resumed")), upkeep_due)
            satisfied_condition = dict(
                (runtime.waiting_coordinator.condition_store.load_state().get("conditions") or {})[
                    condition["condition_id"]])
            self.assertEqual(satisfied_condition.get("status"), "SATISFIED", satisfied_condition)
            eligibility_state = runtime.waiting_coordinator.eligibility_store.load_state() or {}
            eligibilities = list((eligibility_state.get("eligibilities") or {}).values())
            self.assertEqual(len(eligibilities), 1, eligibility_state)
            eligibility = dict(eligibilities[0])
            self.assertEqual(eligibility.get("status"), "OPEN", eligibility)
            self.assertEqual(eligibility.get("activity_id"), activity_ref, eligibility)
            self.assertEqual(runtime.activity_read.get_activity(activity_ref)["status"], "PAUSED")
            st_eligible = self._owner_cap_state(object_id, cap_id)
            self.assertEqual(int(st_eligible["session_step"]), 1)
            self.assertEqual(int(st_eligible["resource_left"]), resource_init - step_cost)
            lifecycle.append("PAUSED/ELIGIBILITY_OPEN")

            # 6) Rebuild both runtime and cycle, then require a fresh real RESUME Decision.
            runtime.close()
            stack.__exit__(None, None, None)
            resumed_transport = _MediaSelectorTransport(("RESUME", "CONTINUE"))
            runtime, cycle, cur_now, stack = self._build(resumed_transport)
            cur_now[0] = _iso_plus(7)
            resumed_out = cycle.evaluate_once(
                trigger_ref="evt:media-resume", observed_at=cur_now[0], act=True)
            self.assertEqual(resumed_out.get("decision"), "RESUME", resumed_out)
            self.assertEqual(resumed_out.get("outcome"), cycle_mod.OUTCOME_ACTED, resumed_out)
            self.assertEqual(str(resumed_out.get("activity_ref") or ""), activity_ref)
            self.assertEqual(len(resumed_transport.offers), 1)
            offered_resume = [row for row in resumed_transport.offers[0]["candidates"]
                              if row.get("source_kind") == "RESUME_ELIGIBLE"]
            self.assertEqual(len(offered_resume), 1, resumed_transport.offers[0])
            self.assertEqual(offered_resume[0].get("source_ref"),
                             eligibility.get("eligibility_id"), offered_resume[0])
            resumed = runtime.activity_read.get_activity(activity_ref)
            self.assertEqual(resumed.get("status"), "ACTIVE", resumed)
            self.assertEqual(cycle._foreground_activity_ref(), activity_ref)
            consumed_state = runtime.waiting_coordinator.eligibility_store.load_state() or {}
            consumed = dict((consumed_state.get("eligibilities") or {})[
                eligibility["eligibility_id"]])
            self.assertEqual(consumed.get("status"), "CONSUMED", consumed)
            st_resumed = self._owner_cap_state(object_id, cap_id)
            self.assertEqual(int(st_resumed["session_step"]), 2)
            self.assertEqual(int(st_resumed["resource_left"]), resource_init - 2 * step_cost)
            self.assertEqual(str(st_resumed["session_status"]), "in_progress")
            lifecycle.append("ACTIVE")

            # 7) Continue the same Activity and let only USE_OBJECT owner receipts advance it.
            for index in range(3, target + 1):
                cur_now[0] = _iso_plus(8 + index)
                out_n = cycle.evaluate_once(
                    trigger_ref="evt:media-round-%d" % index,
                    observed_at=cur_now[0], act=True)
                self.assertEqual(out_n.get("decision"), "CONTINUE", out_n)
                self.assertEqual(out_n.get("outcome"), cycle_mod.OUTCOME_ACTED, out_n)
                self.assertEqual(str(out_n.get("activity_ref") or ""), activity_ref)
                st_n = self._owner_cap_state(object_id, cap_id)
                self.assertEqual(int(st_n["session_step"]), index)
                self.assertEqual(int(st_n["resource_left"]), resource_init - index * step_cost)
                if index < target:
                    self.assertFalse(bool(st_n["session_complete"]), st_n)
                    self.assertEqual(
                        runtime.activity_read.get_activity(activity_ref)["status"], "ACTIVE")

            final = self._owner_cap_state(object_id, cap_id)
            self.assertEqual(int(final["session_step"]), target)
            self.assertTrue(bool(final["session_complete"]), final)
            self.assertEqual(str(final["session_status"]), "completed")
            self.assertEqual(int(final["resource_left"]), resource_init - target * step_cost)
            final_act = runtime.activity_read.get_activity(activity_ref)
            self.assertEqual(final_act.get("status"), "COMPLETED", final_act)
            self.assertIsNone(cycle._foreground_activity_ref())
            lifecycle.append("COMPLETED")
            self.assertEqual(lifecycle, [
                "ACTIVE", "PAUSED", "PAUSED/CONDITION_PENDING",
                "PAUSED/ELIGIBILITY_OPEN", "ACTIVE", "COMPLETED",
            ])
            return {
                "activity_ref": activity_ref,
                "target": target,
                "final_checkpoint": final_act.get("checkpoint_ref"),
                "steps_seen": transport.seen_kinds + resumed_transport.seen_kinds,
                "lifecycle": lifecycle,
                "resource_left": int(final["resource_left"]),
            }
        finally:
            try:
                runtime.close()
            finally:
                stack.__exit__(None, None, None)

    # -- the two configurations -------------------------------------------------------

    def test_01_phone_like_session_pause_resume_rebuild_continue_complete(self) -> None:
        spec = self._install_example_package()
        result = self._run_chain(spec)
        self.assertGreaterEqual(result["target"], 2)

    def test_02_computer_like_session_uses_the_same_pause_resume_path(self) -> None:
        # Same mechanism, different configuration: id, name, modes and resource policy
        # all differ from the phone-like object; no code knows either object.
        spec = self._install_config({
            "object_id": "livingroom_screen_x1",
            "name": "客厅的旧电脑",
            "kind": "everyday",
            "location_id": "home",
            "note": "开机有点慢，但还能一段一段地看东西。",
            "use_profile": {
                "capabilities": [
                    {
                        "capability_id": "browse_series",
                        "kind": "device",
                        "label_cn": "看一集老剧",
                        "modes": ["sleep", "browsing"],
                        "initial_mode": "sleep",
                        "stop_modes": ["sleep"],
                        "resource_name_cn": "可用时长",
                        "resource_initial": 6,
                        "resource_cost": 0,
                        "media_session": {
                            "target_steps": 3,
                            "step_cost": 2,
                            "step_label_cn": "看半集",
                        },
                    }
                ]
            },
        })
        result = self._run_chain(spec)
        self.assertEqual(result["target"], 3)

    def test_03_no_production_code_names_a_device(self) -> None:
        # The mechanism must stay declarative: no branch on an object name or id.
        forbidden = (
            "phone_home", "livingroom_screen_x1", "客厅的旧电脑",
            "watch_clip", "browse_series",
        )
        for path in _EDITABLE_MODULES:
            text = path.read_text(encoding="utf-8")
            for token in forbidden:
                self.assertNotIn(token, text, "%s must not name %r" % (path.name, token))


if __name__ == "__main__":
    unittest.main()
