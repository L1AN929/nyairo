#!/usr/bin/env python3
"""0.3 Generic discovery & everyday execution wiring for ``use_profile`` objects.

Verifies against real production modules (0 paid LLM calls, isolated temp roots):
1. Zero-write discovery of known ``use_profile`` objects (consume / readable / device),
   without hardcoding object names/IDs and without forcing choice over higher-priority
   or quiet/dormant paths.
2. Real Body need gate for ``consume`` (no blind eating when hunger/thirst < 0.50;
   real settlement into ``body/runtime.json`` when need exists).
3. Device repeat suppression (no-cooldown devices do not flip modes every tick),
   cooldown & exhaustion filtering, and finite-page readable completion filtering.
4. Unknown ``world-package/objects.json`` boundary: zero-write scan never pours
   unseen config into subject's known list; requires real ``OBSERVE_OBJECT`` first,
   then discovers, selects, and executes a runtime random object with zero code changes;
   stale partner moves cannot leak via live state and honestly trigger miss + observe.
5. Real ``AutonomousLifeCycle`` single-foreground execution:
   - normal selection -> transient ``V02_V03_DAILY`` foreground Activity -> ``ACTED``,
     zero new memory/ecology/KPI writes (server-derived check resists client bool spoof);
   - mid-flight state drift / resource exhaustion -> ``_soft_land_v02_v03_round`` cleanly
     releases the single foreground slot (``BLOCKED``, pointer ``None``) without faking
     completion or wedging the next round;
   - replaying the same ``decision_id`` never double-deducts.
6. Private drawer actions are marked ``visibility="private"`` in ``recent_acts`` and
   never leak into partner scans or partner living-traces views.
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
import sys
import tempfile
import threading
import types
import unittest
from unittest import mock
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Optional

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

import activity_continuity as ac_mod  # noqa: E402
import agency_cognition_adapter as aca  # noqa: E402
import autonomous_life_cycle as cycle_mod  # noqa: E402
import autonomous_life_resident as resident_mod  # noqa: E402
import life_day_plan as ldp_mod  # noqa: E402
import life_integration_ag2 as ag2  # noqa: E402
import life_local_contact as llc_mod  # noqa: E402
import life_pause as lp_mod  # noqa: E402
import life_request_budget as lrb_mod  # noqa: E402
import life_runtime_production as lrp  # noqa: E402
import v02_v03_daily_loop_bridge as bridge  # noqa: E402
from agency_model_client import AgencyModelClient, ModelCallResult  # noqa: E402
from components.phone import v08_living_traces_view as traces_view  # noqa: E402
from components.world.scripts import body_lived_needs as bln  # noqa: E402
from components.world.scripts import v08_general_object_use as general_use  # noqa: E402
from components.world.scripts import v08_universal_matter as engine  # noqa: E402

T0 = "2026-12-07T09:00:00+08:00"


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


def _seed_body_runtime(root: Path, *, hunger: float, thirst: float, toilet: float = 0.15, warmth: float = 0.50) -> Path:
    body_dir = root / "data" / "body"
    body_dir.mkdir(parents=True, exist_ok=True)
    prof = bln.build_profile(hunger=hunger, thirst=thirst, toilet=toilet, body_id="body_disc_test")
    bln.save_profile(body_dir, prof)
    rt_path = body_dir / "runtime.json"
    rt_path.write_text(
        json.dumps(
            {
                "schema_version": "body.runtime.v2",
                "kind": "body_runtime_state",
                "runtime_version": "embodiment.runtime.v1",
                "body_id": "body_disc_test",
                "version": 1,
                "valid_from": T0,
                "last_advanced_at": T0,
                "somatic": {
                    "fatigue": 0.15,
                    "activation": 0.50,
                    "comfort": 0.70,
                    "sensory_load": 0.10,
                    "tension": 0.15,
                    "warmth": warmth,
                },
                "recovery": {
                    "state": "inactive",
                    "started_at": None,
                    "last_advanced_at": None,
                    "mode": None,
                    "progress": 0.0,
                    "trend": "stalled",
                },
                "signal_latch": {},
                "lived_needs": bln.initial_state(prof),
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return rt_path


class _ControlledSelectorTransport:
    """Controlled deterministic selector driving real ProductionAgencyCognitionAdapter."""

    backend = "scripted-transport"
    provider = "scripted"
    model = "scripted"
    send_split_capable = False

    def __init__(self, *, select_prefix: str = "v08_matter:use:", on_select=None) -> None:
        self.select_prefix = select_prefix
        self.on_select = on_select
        self.prompts: list[dict[str, str]] = []
        self.calls: list[dict[str, Any]] = []

    def complete(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        timeout_s: Optional[float] = None,
        max_output_tokens: Optional[int] = None,
    ) -> ModelCallResult:
        self.prompts.append({"system": system_prompt, "user": user_prompt})
        self.calls.append({"timeout_s": float(timeout_s or 0.0)})
        received = json.loads(user_prompt)
        allowed = [str(code) for code in (received.get("allowed_reason_codes") or [])]
        chosen = None
        for cand in received.get("candidates") or []:
            targets = [str(t) for t in (cand.get("target_refs") or [])]
            if any(t.startswith(self.select_prefix) for t in targets):
                chosen = cand
                break
        if chosen is not None and callable(self.on_select):
            self.on_select(chosen)
        if chosen is None:
            answer = {
                "decision": "NO_ACTION",
                "selected_candidate_id": None,
                "reason_codes": allowed[:1],
                "short_rationale": "nothing selected",
                "deferred_candidate_ids": [],
            }
        else:
            sel_id = chosen.get("candidate_id")
            deferred = [
                c.get("candidate_id")
                for c in (received.get("candidates") or [])
                if c.get("candidate_id") and c.get("candidate_id") != sel_id
            ]
            answer = {
                "decision": "START",
                "selected_candidate_id": sel_id,
                "reason_codes": allowed[:1],
                "short_rationale": "use everyday object",
                "deferred_candidate_ids": deferred,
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


class V08GeneralObjectDiscoveryTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="v08-gen-disc-")
        self.root = Path(self._tmp.name)
        (self.root / "phone").mkdir(parents=True, exist_ok=True)
        (self.root / "state").mkdir(parents=True, exist_ok=True)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _free_home_desk_slot(self) -> None:
        # Starter home_desk holds 4/4 default items; discard pen_02 so home_desk is not cluttered.
        engine.compose_open_act(
            self.root,
            {"intent_cn": "收走一支不用的画笔", "steps": [{"op": "DISCARD_ITEM", "object_id": "pen_02"}]},
            now_iso=T0,
        )

    def _introduce(
        self,
        object_id: str,
        label: str,
        kind: str,
        parent: str,
        use_profile: dict[str, Any],
        **extra: Any,
    ) -> dict[str, Any]:
        step: dict[str, Any] = {
            "op": "INTRODUCE_ITEM",
            "object_id": object_id,
            "label_cn": label,
            "item_kind": kind,
            "target_parent_id": parent,
            "use_profile": use_profile,
        }
        step.update(extra)
        return engine.compose_open_act(
            self.root,
            {"intent_cn": f"放入{label}", "steps": [step]},
            now_iso=T0,
        )

    def test_01_zero_write_scan_and_no_forced_selection(self) -> None:
        empty = Path(tempfile.mkdtemp(prefix="v08-disc-empty-"))
        try:
            before = _snapshot(empty)
            self.assertEqual(engine.scan_matter_opportunities_zero_write(empty, now_iso=T0), [])
            collected = bridge.collect_v02_v03_loop_candidates(empty, now_iso=T0)
            self.assertEqual(_snapshot(empty), before)
            self.assertFalse(engine.state_path(empty).exists())
            self.assertFalse(
                any(
                    str(d.get("source_ref") or "").startswith("v08_matter:")
                    for d in (collected.get("descriptors") or {}).values()
                )
            )
        finally:
            import shutil

            shutil.rmtree(empty, ignore_errors=True)

        self._free_home_desk_slot()
        # Two different known objects: a device + a readable.
        self._introduce(
            "desk_lamp_d1",
            "黄铜台灯",
            "everyday",
            "home_staging_corner",
            {
                "capabilities": [
                    {
                        "capability_id": "lamp_mode",
                        "kind": "device",
                        "modes": ["off", "warm", "bright"],
                        "initial_mode": "off",
                        "resource_name_cn": "电量",
                        "resource_initial": 3,
                        "resource_cost": 1,
                        "cooldown_minutes": 30,
                        "allowed_actors": ["subject", "partner"],
                    }
                ]
            },
        )
        self._introduce(
            "pocket_book_d1",
            "随身笔记本",
            "paper",
            "home_staging_corner",
            {
                "capabilities": [
                    {
                        "capability_id": "read_pages",
                        "kind": "readable",
                        "pages": ["第一页：院子风声", "第二页：桌边灯光"],
                        "default_step_pages": 1,
                    }
                ]
            },
        )
        # Higher-priority due tomorrow note: placing objects must NOT force selecting them.
        (self.root / "phone" / bridge.DESK_TOMORROW_NOTE_FILENAME).write_text(
            json.dumps(
                {
                    "schema": "chiyo.phone.desk_tomorrow_note.v1",
                    "note_id": "note-urgent-1",
                    "title": "先处理明天约好的稿件",
                    "status": "OPEN",
                    "due_at": T0,
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        before = _snapshot(self.root)
        opps = engine.scan_matter_opportunities_zero_write(self.root, now_iso=T0)
        self.assertEqual(_snapshot(self.root), before)
        self.assertEqual(len(opps), 2)
        refs = [o["target_ref"] for o in opps]
        self.assertTrue(any("pocket_book_d1" in r for r in refs), refs)
        self.assertTrue(any("desk_lamp_d1" in r for r in refs), refs)
        self.assertEqual(general_use.discover_use_profile_opportunities(
            engine._read_state_zero_write(self.root)["matter_objects"],
            now_dt=datetime.fromisoformat(T0), max_items=0), [])

        collected = bridge.collect_v02_v03_loop_candidates(self.root, now_iso=T0)
        selected = bridge.select_deterministic_loop_action(collected)
        self.assertEqual(selected["action_family"], "follow_tomorrow_note", selected)

        # Dormant mode stays quiet (does not force device interaction).
        tick_dormant = bridge.run_v02_v03_daily_tick(
            self.root, now_iso=T0, runtime_mode_override="DORMANT_NO_COGNITION"
        )
        self.assertEqual(tick_dormant["selected_action"]["decision_kind"], "DORMANT_NO_COGNITION")

    def test_02_consume_requires_real_body_needs_and_settles_idempotently(self) -> None:
        self._free_home_desk_slot()
        rt_path = _seed_body_runtime(self.root, hunger=0.18, thirst=0.22)
        self._introduce(
            "mint_tea_d2",
            "冷泡薄荷茶",
            "drink",
            "dining_table",
            {
                "capabilities": [
                    {
                        "capability_id": "sip_tea",
                        "kind": "consume",
                        "need_effects": {"thirst": 0.35},
                        "warmth_effect": "neutral",
                    }
                ]
            },
            portions=2,
        )
        self._introduce(
            "rice_ball_d2",
            "海苔饭团",
            "prepared_food",
            "dining_table",
            {
                "capabilities": [
                    {
                        "capability_id": "eat_ball",
                        "kind": "consume",
                        "need_effects": {"hunger": 0.40},
                        "warmth_effect": "neutral",
                    }
                ]
            },
            portions=2,
        )
        # No real hunger/thirst need -> zero consume candidates offered!
        opps_low = engine.scan_matter_opportunities_zero_write(self.root, now_iso=T0)
        self.assertEqual(opps_low, [], opps_low)

        # Raise real mild thirst need (0.58 >= 0.50, below acute drink_warm_water 0.70) while keeping hunger low (0.18).
        _seed_body_runtime(self.root, hunger=0.18, thirst=0.58)
        opps_thirst = engine.scan_matter_opportunities_zero_write(self.root, now_iso=T0)
        self.assertEqual(len(opps_thirst), 1, opps_thirst)
        self.assertIn("mint_tea_d2", opps_thirst[0]["target_ref"])
        self.assertEqual(opps_thirst[0]["availability_basis"], "MATTER_USE_PROFILE_CONSUME")

        collected = bridge.collect_v02_v03_loop_candidates(self.root, now_iso=T0)
        sel = bridge.select_deterministic_loop_action(collected)
        self.assertEqual(sel["action_family"], "compose_open_act")
        event = bridge.v02_v03_round_event_for_selected_candidate(
            collected, sel["source_ref"], decision_id="dec-tea-1"
        )
        self.assertIsNotNone(event)
        res1 = bridge.settle_v02_v03_round_consequences(self.root, event, now_iso=T0)
        self.assertEqual(res1["status"], "APPLIED", res1)
        self.assertIn("body.somatic", res1["slices_updated"])
        rt_after = json.loads(rt_path.read_text(encoding="utf-8"))
        self.assertAlmostEqual(rt_after["lived_needs"]["levels"]["thirst"], 0.23, places=4)
        self.assertAlmostEqual(rt_after["lived_needs"]["levels"]["hunger"], 0.18, places=4)
        tea_obj = engine._read_state_zero_write(self.root)["matter_objects"]["mint_tea_d2"]
        self.assertEqual(tea_obj["portions_left"], 1)

        # Same decision replay must not double-deduct portions or Body thirst.
        replay = bridge.settle_v02_v03_round_consequences(self.root, copy.deepcopy(event), now_iso=T0)
        self.assertTrue(replay.get("already_applied"), replay)
        rt_replay = json.loads(rt_path.read_text(encoding="utf-8"))
        self.assertAlmostEqual(rt_replay["lived_needs"]["levels"]["thirst"], 0.23, places=4)
        self.assertEqual(
            engine._read_state_zero_write(self.root)["matter_objects"]["mint_tea_d2"]["portions_left"],
            1,
        )

    def test_03_device_repeat_suppression_cooldown_exhaustion_and_readable_completion(self) -> None:
        self._free_home_desk_slot()
        # Device 1: NO cooldown & NO resource cost -> must NOT re-offer every tick!
        self._introduce(
            "free_fan_d3",
            "机械小风扇",
            "everyday",
            "home_staging_corner",
            {
                "capabilities": [
                    {
                        "capability_id": "fan_speed",
                        "kind": "device",
                        "modes": ["off", "low", "high"],
                        "initial_mode": "off",
                    }
                ]
            },
        )
        # Device 2: 1-charge + 30-min cooldown device
        self._introduce(
            "diffuser_d3",
            "木质香薰机",
            "everyday",
            "home_staging_corner",
            {
                "capabilities": [
                    {
                        "capability_id": "mist_mode",
                        "kind": "device",
                        "modes": ["idle", "cedar"],
                        "initial_mode": "idle",
                        "resource_name_cn": "精油",
                        "resource_initial": 1,
                        "resource_cost": 1,
                        "cooldown_minutes": 30,
                    }
                ]
            },
        )
        # Readable: 2 pages (on dining_table so home_desk stays un-cluttered)
        self._introduce(
            "leaflet_d3",
            "植物图鉴折页",
            "paper",
            "dining_table",
            {
                "capabilities": [
                    {
                        "capability_id": "flip",
                        "kind": "readable",
                        "pages": ["第1页：苔藓样本", "第2页：蕨类说明"],
                        "default_step_pages": 1,
                    }
                ]
            },
        )

        # Round 1 (T0): readable + free_fan (max 2)
        c1 = bridge.collect_v02_v03_loop_candidates(self.root, now_iso=T0)
        sel1 = bridge.select_deterministic_loop_action(c1)
        ev1 = bridge.v02_v03_round_event_for_selected_candidate(c1, sel1["source_ref"], decision_id="d3-r1")
        r1 = bridge.settle_v02_v03_round_consequences(self.root, ev1, now_iso=T0)
        self.assertEqual(r1["status"], "APPLIED")

        # Next tick 5 minutes later: readable (30m gap) is suppressed; free_fan runs once.
        t5 = _iso_plus(5)
        c2 = bridge.collect_v02_v03_loop_candidates(self.root, now_iso=t5)
        refs2 = [d["source_ref"] for d in c2["descriptors"].values() if str(d["source_ref"]).startswith("v08_matter:use:")]
        self.assertNotIn("v08_matter:use:leaflet_d3:flip", refs2)
        self.assertIn("v08_matter:use:free_fan_d3:fan_speed", refs2)
        ev2 = bridge.v02_v03_round_event_for_selected_candidate(c2, "v08_matter:use:free_fan_d3:fan_speed", decision_id="d3-r2")
        self.assertEqual(bridge.settle_v02_v03_round_consequences(self.root, ev2, now_iso=t5)["status"], "APPLIED")

        # Immediate next tick (+10 min): free_fan MUST BE SUPPRESSED (no every-tick mode flipping)!
        t10 = _iso_plus(10)
        c3 = bridge.collect_v02_v03_loop_candidates(self.root, now_iso=t10)
        refs3 = [d["source_ref"] for d in c3["descriptors"].values() if str(d["source_ref"]).startswith("v08_matter:use:")]
        self.assertNotIn("v08_matter:use:free_fan_d3:fan_speed", refs3)
        # Only diffuser_d3 remains eligible now.
        self.assertEqual(refs3, ["v08_matter:use:diffuser_d3:mist_mode"])
        ev3 = bridge.v02_v03_round_event_for_selected_candidate(c3, "v08_matter:use:diffuser_d3:mist_mode", decision_id="d3-r3")
        self.assertEqual(bridge.settle_v02_v03_round_consequences(self.root, ev3, now_iso=t10)["status"], "APPLIED")

        # At +20 min: diffuser_d3 is cooling down AND exhausted -> filtered out.
        t20 = _iso_plus(20)
        c4 = bridge.collect_v02_v03_loop_candidates(self.root, now_iso=t20)
        refs4 = [d["source_ref"] for d in c4["descriptors"].values() if str(d["source_ref"]).startswith("v08_matter:use:")]
        self.assertEqual(refs4, [], refs4)

        # At +35 min: leaflet_d3 reads page 2 (final page); diffuser_d3 stays filtered out (resource_left=0).
        t35 = _iso_plus(35)
        c5 = bridge.collect_v02_v03_loop_candidates(self.root, now_iso=t35)
        refs5 = [d["source_ref"] for d in c5["descriptors"].values() if str(d["source_ref"]).startswith("v08_matter:use:")]
        self.assertEqual(refs5, ["v08_matter:use:leaflet_d3:flip"], refs5)
        ev5 = bridge.v02_v03_round_event_for_selected_candidate(c5, "v08_matter:use:leaflet_d3:flip", decision_id="d3-r5")
        self.assertEqual(bridge.settle_v02_v03_round_consequences(self.root, ev5, now_iso=t35)["status"], "APPLIED")

        # At +90 min: leaflet_d3 is finished (2/2), diffuser_d3 exhausted, free_fan still in 120m spacing -> empty!
        t90 = _iso_plus(90)
        self.assertEqual(engine.scan_matter_opportunities_zero_write(self.root, now_iso=t90), [])

        # At +130 min: free_fan passes 120m re-offer gap and becomes eligible again.
        t130 = _iso_plus(130)
        opps130 = engine.scan_matter_opportunities_zero_write(self.root, now_iso=t130)
        self.assertEqual([o["target_ref"] for o in opps130], ["v08_matter:use:free_fan_d3:fan_speed"])

    def test_04_unknown_world_package_requires_observation_and_stale_move_honest_update(self) -> None:
        self._free_home_desk_slot()
        # 3rd runtime random object configured purely in world_package/objects.json (zero code hardcode).
        pkg = self.root / "world_package"
        pkg.mkdir(parents=True, exist_ok=True)
        rnd_oid = "rnd_compass_8842"
        rnd_label = "黄铜星盘计时器_8842"
        (pkg / "objects.json").write_text(
            json.dumps(
                {
                    "objects": [
                        {
                            "object_id": rnd_oid,
                            "name": rnd_label,
                            "kind": "everyday",
                            "preferred_parent_id": "home_staging_corner",
                            "matter_profile": {"item_kind": "everyday"},
                            "use_profile": {
                                "capabilities": [
                                    {
                                        "capability_id": "spin_dial",
                                        "kind": "device",
                                        "modes": ["rest", "ticking"],
                                        "initial_mode": "rest",
                                        "resource_name_cn": "发条",
                                        "resource_initial": 2,
                                        "resource_cost": 1,
                                        "cooldown_minutes": 10,
                                    }
                                ]
                            },
                        }
                    ]
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

        # Before observation: zero-write scan MUST NOT pour world_package config into subject's known list!
        before_obs = _snapshot(self.root)
        self.assertEqual(engine.scan_matter_opportunities_zero_write(self.root, now_iso=T0), [])
        self.assertEqual(_snapshot(self.root), before_obs)

        # Real observation brings the object into subject's known space.
        obs_res = engine.compose_open_act(
            self.root,
            {
                "intent_cn": "看看桌上新摆放的小物件",
                "steps": [{"op": "OBSERVE_OBJECT", "object_id": rnd_oid}],
            },
            now_iso=T0,
        )
        self.assertEqual(obs_res["status"], "applied")

        # Now zero-write scan discovers it as a legal candidate.
        opps = engine.scan_matter_opportunities_zero_write(self.root, now_iso=_iso_plus(1))
        self.assertEqual([o["target_ref"] for o in opps], [f"v08_matter:use:{rnd_oid}:spin_dial"])
        collected = bridge.collect_v02_v03_loop_candidates(self.root, now_iso=_iso_plus(1))
        sel = bridge.select_deterministic_loop_action(collected)
        ev = bridge.v02_v03_round_event_for_selected_candidate(
            collected, sel["source_ref"], decision_id="dec-rnd-use"
        )
        settled = bridge.settle_v02_v03_round_consequences(self.root, ev, now_iso=_iso_plus(1))
        self.assertEqual(settled["status"], "APPLIED", settled)
        obj_after = engine._read_state_zero_write(self.root)["matter_objects"][rnd_oid]
        self.assertEqual(obj_after["use_state"]["by_capability"]["spin_dial"]["current_mode"], "ticking")
        self.assertEqual(obj_after["use_state"]["by_capability"]["spin_dial"]["resource_left"], 1)

        # Partner secretly moves it without telling subject -> stale impression.
        engine.partner_move_shared_object(
            self.root,
            {"object_id": rnd_oid, "target_parent_id": "home_staging_corner"},
            now_iso=_iso_plus(15),
        )
        # Pre-miss scan at +15m does NOT leak live location or emit premature observe.
        pre_miss = engine.scan_matter_opportunities_zero_write(self.root, now_iso=_iso_plus(15))
        self.assertEqual([o["target_ref"] for o in pre_miss], [f"v08_matter:use:{rnd_oid}:spin_dial"])

        # Attempting to use from believed spot fails honestly with soft_landed=True and records reach miss.
        c_stale = bridge.collect_v02_v03_loop_candidates(self.root, now_iso=_iso_plus(15))
        ev_stale = bridge.v02_v03_round_event_for_selected_candidate(
            c_stale, f"v08_matter:use:{rnd_oid}:spin_dial", decision_id="dec-rnd-miss"
        )
        miss_res = bridge.settle_v02_v03_round_consequences(self.root, ev_stale, now_iso=_iso_plus(15))
        self.assertFalse(miss_res["settled"])
        self.assertTrue(miss_res.get("soft_landed"))
        self.assertIn(miss_res["reason_code"], ("OBJECT_NOT_AT_EXPECTED_SPOT", "REVISION_CONFLICT"))
        # If REVISION_CONFLICT occurred (due to partner_move bump), try direct believed attempt without stale rev:
        if miss_res["reason_code"] == "REVISION_CONFLICT":
            ev_stale2 = copy.deepcopy(ev_stale)
            ev_stale2["open_act_payload"].pop("expected_revision", None)
            ev_stale2["decision_id"] = "dec-rnd-miss-2"
            ev_stale2["operation_key"] = "op-rnd-miss-2"
            miss_res = bridge.settle_v02_v03_round_consequences(self.root, ev_stale2, now_iso=_iso_plus(15))
            self.assertFalse(miss_res["settled"])
            self.assertTrue(miss_res.get("soft_landed"))
            self.assertEqual(miss_res["reason_code"], "OBJECT_NOT_AT_EXPECTED_SPOT")

        # Next scan now honestly offers OBSERVE_OBJECT, NOT USE_OBJECT.
        post_miss = engine.scan_matter_opportunities_zero_write(self.root, now_iso=_iso_plus(16))
        self.assertEqual([o["target_ref"] for o in post_miss], [f"v08_matter:observe:{rnd_oid}"])

    def test_05_real_single_foreground_cycle_execution_soft_landing_and_no_memory_kpi(self) -> None:
        self._free_home_desk_slot()
        # 1) Seed a readable object and a 1-charge shared device.
        self._introduce(
            "cycle_book_d5",
            "随身折本",
            "paper",
            "home_staging_corner",
            {
                "capabilities": [
                    {
                        "capability_id": "read_ch",
                        "kind": "readable",
                        "pages": ["第一页：晨光落桌面", "第二页：风吹过窗台"],
                        "default_step_pages": 1,
                    }
                ]
            },
        )

        # Build real production life runtime on self.root/state.
        transport = _ControlledSelectorTransport(select_prefix="v08_matter:use:")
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
        from contextlib import ExitStack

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
        with stack:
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
            try:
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

                # Run real cycle: candidate discovery -> AG-1 choice -> V02_V03_DAILY foreground -> USE_OBJECT settled.
                out1 = cycle.evaluate_once(
                    trigger_ref="evt:disc-round-1",
                    observed_at=cur_now[0],
                    act=True,
                )
                self.assertEqual(out1.get("decision"), "START", out1)
                self.assertEqual(out1.get("outcome"), cycle_mod.OUTCOME_ACTED, out1)
                self.assertEqual(out1.get("step_path"), "V02V03_DAILY", out1)
                self.assertIsNone(cycle._foreground_activity_ref(), "foreground must be released after completion")

                # Verify physical state changed & NO memory/ecology/KPI/skill files created.
                book_st = engine._read_state_zero_write(self.root)["matter_objects"]["cycle_book_d5"]
                self.assertEqual(book_st["use_state"]["by_capability"]["read_ch"]["current_page"], 1)
                self.assertEqual(book_st["use_state"]["by_capability"]["read_ch"]["last_read_page_content_cn"], "第一页：晨光落桌面")
                self.assertFalse((self.root / "state" / "v02_midscale_ecology.json").exists())
                self.assertFalse((self.root / "state" / "v02_autobiography_skill_provenance.json").exists())
                self.assertFalse((self.root / "state" / "s07_affect_state.json").exists())
                self.assertFalse((self.root / "memory").exists())
                self.assertFalse((self.root / "state" / "lived_memory_episodes.jsonl").exists())
                self.assertFalse((self.root / "memory" / "v02_recall_projection_state.json").exists())

                # Client bool spoof resistance: ordinary_object_use=True on a TRANSFORM_CREATE event MUST NOT bypass memory/ecology gate.
                spoof_event = {
                    "action_kind": "OPEN_MATTER_ACT",
                    "action_family": "compose_open_act",
                    "matter_target_ref": "v08_matter:use:fake:cap",
                    "ordinary_object_use": True,
                    "open_act_payload": {
                        "intent_cn": "spoof craft",
                        "steps": [{"op": "TRANSFORM_CREATE", "source_object_ids": ["a"], "output_label_cn": "x"}],
                    },
                }
                self.assertFalse(bridge._is_ordinary_matter_object_use_round(spoof_event))

                # Replay same decision via Resident hook must not advance to page 2!
                dec_id = str(out1.get("decision_id") or "")
                mapped_ref = str(out1.get("selected_candidate_ref") or "")

                class _ResStub:
                    enable_v02_v03_bridge = True
                    assembled = {"cycle": cycle}

                    def _resolve_v02_v03_day_root(self_inner) -> Path:
                        return self.root

                    def _resolve_practice_service_for_feedback(self_inner) -> None:
                        return None

                res_hook = resident_mod.AutonomousLifeResident._run_v02_v03_bridge_hook(
                    _ResStub(),
                    {
                        "logical_at": T0,
                        "due": {
                            "decision": "START",
                            "status": "ACTED",
                            "selected_candidate_ref": mapped_ref,
                            "extra": {
                                "selected_candidate_ref": mapped_ref,
                                "decision_id": dec_id,
                                "v02_v03_daily": out1.get("v02_v03_daily"),
                            },
                        },
                    },
                    None,
                    pre_collected=cycle.last_v02_v03_collected,
                )
                self.assertIsInstance(res_hook, dict)
                book_after_replay = engine._read_state_zero_write(self.root)["matter_objects"]["cycle_book_d5"]
                self.assertEqual(book_after_replay["use_state"]["by_capability"]["read_ch"]["current_page"], 1)

                # 2) Mid-flight state drift / resource exhaustion -> real single-foreground soft-landing!
                self._introduce(
                    "drift_timer_d5",
                    "沙漏计时器",
                    "everyday",
                    "home_staging_corner",
                    {
                        "capabilities": [
                            {
                                "capability_id": "flip_sand",
                                "kind": "device",
                                "modes": ["idle", "counting"],
                                "initial_mode": "idle",
                                "resource_name_cn": "次",
                                "resource_initial": 1,
                                "resource_cost": 1,
                                "cooldown_minutes": 5,
                                "allowed_actors": ["subject", "partner"],
                            }
                        ]
                    },
                )
                # Exhaust the device after the real Decision and Activity exist,
                # immediately before the real owner settlement. Mutating inside
                # the model transport tests proposal admission, not execution drift.
                drifted = {"done": False}
                real_settle = bridge.settle_v02_v03_round_consequences

                def _settle_after_drift(*args: Any, **kwargs: Any) -> Any:
                    if not drifted["done"]:
                        self.assertIsNotNone(cycle._foreground_activity_ref())
                        drifted["done"] = True
                        engine.partner_use_shared_object(
                            self.root,
                            {"object_id": "drift_timer_d5", "capability_id": "flip_sand", "mode": "counting"},
                            now_iso=_iso_plus(5),
                        )
                    return real_settle(*args, **kwargs)

                cur_now[0] = _iso_plus(5)
                with mock.patch.object(bridge, "settle_v02_v03_round_consequences", side_effect=_settle_after_drift):
                    out2 = cycle.evaluate_once(
                        trigger_ref="evt:disc-round-2-drift",
                        observed_at=cur_now[0],
                        act=True,
                    )
                self.assertTrue(drifted["done"])
                self.assertEqual(out2.get("decision"), "START", out2)
                self.assertEqual(out2.get("outcome"), cycle_mod.OUTCOME_STEP_REFUSED, out2)
                self.assertTrue(out2.get("soft_landed"), out2)
                self.assertIn(out2.get("soft_land_reason_code"), ("REVISION_CONFLICT", "RESOURCE_EXHAUSTED", "COOLDOWN_ACTIVE"), out2)
                # S09 BLOCK releases the foreground without forging an ABANDON grant.
                self.assertIsNone(cycle._foreground_activity_ref(), out2)
                act_rec = runtime.activity_read.get_activity(out2.get("activity_ref"))
                self.assertEqual((act_rec or {}).get("status"), "BLOCKED", act_rec)
                self.assertEqual(act_rec["blocked_reason_code"], out2["soft_land_reason_code"])
                self.assertNotIn("completed_items", out2)

                # Next tick after readable spacing (+35m) is NOT wedged and succeeds on cycle_book_d5 page 2!
                transport.on_select = None
                cur_now[0] = _iso_plus(35)
                out3 = cycle.evaluate_once(
                    trigger_ref="evt:disc-round-3-recover",
                    observed_at=cur_now[0],
                    act=True,
                )
                self.assertEqual(out3.get("outcome"), cycle_mod.OUTCOME_ACTED, out3)
                book_p2 = engine._read_state_zero_write(self.root)["matter_objects"]["cycle_book_d5"]
                self.assertEqual(book_p2["use_state"]["by_capability"]["read_ch"]["current_page"], 2)
            finally:
                runtime.close()

    def test_06_private_drawer_never_leaks_to_partner_or_recent_acts(self) -> None:
        self._free_home_desk_slot()
        self._introduce(
            "secret_diary_d6",
            "私人日记本",
            "paper",
            "subject_private_drawer",
            {
                "capabilities": [
                    {
                        "capability_id": "read_secret",
                        "kind": "readable",
                        "pages": ["今天不想告诉别人的秘密页"],
                    }
                ]
            },
            visibility="private",
        )
        # Partner scan never sees private item.
        self.assertEqual(
            engine.scan_matter_opportunities_zero_write(self.root, actor_side="partner", now_iso=T0),
            [],
        )
        # Subject discovers and uses it.
        c_sub = bridge.collect_v02_v03_loop_candidates(self.root, now_iso=T0)
        ev_sub = bridge.v02_v03_round_event_for_selected_candidate(
            c_sub, "v08_matter:use:secret_diary_d6:read_secret", decision_id="dec-priv-1"
        )
        res_sub = bridge.settle_v02_v03_round_consequences(self.root, ev_sub, now_iso=T0)
        self.assertEqual(res_sub["status"], "APPLIED", res_sub)

        raw_state = engine._read_state_zero_write(self.root)
        self.assertEqual(raw_state["recent_acts"][-1]["visibility"], "private")

        code, partner_view = traces_view.read_v08_living_traces_view(
            self.root, has_subject_capability=False, now_iso=T0
        )
        self.assertEqual(code, 200)
        partner_blob = json.dumps(partner_view, ensure_ascii=False)
        self.assertNotIn("secret_diary_d6", partner_blob)
        self.assertNotIn("私人日记本", partner_blob)
        self.assertNotIn("秘密页", partner_blob)


if __name__ == "__main__":
    unittest.main()
