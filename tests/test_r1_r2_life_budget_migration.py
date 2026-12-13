#!/usr/bin/env python3
"""Regressions for R1-02, R1-03, R1-05, R1-06, R2-05, R2-06, and R2-note."""
from __future__ import annotations

import copy
import hashlib
import json
import shutil
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[1]
for _p in (
    REPO_ROOT,
    REPO_ROOT / "chiyo_bundle",
    REPO_ROOT / "scripts",
    REPO_ROOT / "components",
    REPO_ROOT / "components" / "world" / "scripts",
    REPO_ROOT / "components" / "life" / "scripts",
    REPO_ROOT / "components" / "phone",
):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from components.life.scripts import life_request_budget as lrb  # noqa: E402
from components.life.scripts import lived_memory_sink as mem_sink  # noqa: E402
from components.life.scripts import v02_representation_lease_forget as rlf  # noqa: E402
from components.life.scripts import v02_runtime_governance_migration as rm_engine  # noqa: E402
from components.life.scripts import v06_desire_mainline_engine as v06_ml  # noqa: E402
from components.life.scripts import v09_daily_living_llm_planner as planner  # noqa: E402
from components.life.scripts import v09_daily_living_routine as routine  # noqa: E402
from components.phone import v02_runtime_migration_view as rm_view  # noqa: E402
from scripts import nyairo_day  # noqa: E402


def _iso(hhmm: str, day: str = "2026-11-23") -> str:
    return f"{day}T{hhmm}:00+08:00"


def _snapshot_tree(root: Path) -> dict[str, tuple[int, str]]:
    snap: dict[str, tuple[int, str]] = {}
    if not root.exists():
        return snap
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root).as_posix()
        if p.is_file() and not p.is_symlink():
            snap[rel] = (p.stat().st_size, hashlib.sha256(p.read_bytes()).hexdigest())
        else:
            snap[rel] = (0, "dir")
    return snap


class TestR102PendingMemoryOutbox(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="r102-mem-outbox-"))
        self.addCleanup(lambda: shutil.rmtree(self.tmp, ignore_errors=True))

    def test_memory_write_failure_persists_outbox_and_retries_on_same_slot(self) -> None:
        routine.apply_daily_living_action(
            self.tmp,
            {
                "action": "update_schedule",
                "weekday": 1,
                "blocks": [
                    {
                        "title_cn": "书店帮工",
                        "start_hm": "09:00",
                        "end_hm": "11:00",
                        "primitive": "engaged_away",
                        "location_cn": "旧书铺",
                    }
                ],
            },
            now_iso=_iso("09:05"),
        )
        for hhmm in ("09:05", "09:15", "09:25", "09:35", "09:45", "09:55", "10:05", "10:15", "10:25", "10:35", "10:45", "10:55"):
            routine.tick_daily_living_routine(self.tmp, _iso(hhmm))

        with patch.object(
            mem_sink,
            "record_lived_episode_to_canonical_memory",
            side_effect=RuntimeError("db busy"),
        ):
            t2 = routine.tick_daily_living_routine(self.tmp, _iso("11:05"))

        self.assertIsNotNone(t2)
        self.assertFalse(t2["memory_delivery_ok"])
        self.assertEqual(t2["pending_memory_count"], 1)
        self.assertEqual(len(t2.get("memory_delivery_failures") or []), 1)
        self.assertFalse(any(ev.startswith("memory:") for ev in t2["settled_events"]))

        state_after_fail = json.loads(routine.daily_living_state_path(self.tmp).read_text(encoding="utf-8"))
        self.assertEqual(len(state_after_fail["pending_memory_events"]), 1)
        ep_key = state_after_fail["pending_memory_events"][0]["episode_key"]
        self.assertIn("书店帮工", state_after_fail["pending_memory_events"][0]["exact_detail"])

        # Same slot 1 minute later: zero-write check MUST return True because outbox is non-empty.
        self.assertTrue(routine.check_daily_living_tick_needed_zero_write(self.tmp, _iso("11:06")))
        t3 = routine.tick_daily_living_routine(self.tmp, _iso("11:06"))
        self.assertIsNotNone(t3)
        self.assertTrue(t3["memory_delivery_ok"])
        self.assertEqual(t3["pending_memory_count"], 0)
        self.assertTrue(any(ev.startswith("memory:") for ev in t3["settled_events"]))

        state_after_retry = json.loads(routine.daily_living_state_path(self.tmp).read_text(encoding="utf-8"))
        self.assertEqual(state_after_retry["pending_memory_events"], [])

        recall_doc = json.loads((self.tmp / "memory" / "v02_recall_projection_state.json").read_text(encoding="utf-8"))
        mem_id = mem_sink.compute_episode_memory_id(ep_key)
        self.assertIn(mem_id, recall_doc.get("memories") or {})

        # Once outbox is empty and slot hasn't changed, O(1) zero-write resumes.
        snap = _snapshot_tree(self.tmp)
        self.assertFalse(routine.check_daily_living_tick_needed_zero_write(self.tmp, _iso("11:07")))
        self.assertIsNone(routine.tick_daily_living_routine(self.tmp, _iso("11:07")))
        self.assertEqual(_snapshot_tree(self.tmp), snap)

    def test_unbounded_outbox_over_64_events_dedup_unacked_and_forget_barrier(self) -> None:
        routine.apply_daily_living_action(
            self.tmp,
            {"action": "update_sleep_rhythm", "wake_hm": "07:30", "sleep_hm": "23:15"},
            now_iso=_iso("10:00"),
        )
        routine.tick_daily_living_routine(self.tmp, _iso("10:00"))

        # Accumulate 70 (> 64) unconfirmed events in state without losing any.
        state_path = routine.daily_living_state_path(self.tmp)
        st = json.loads(state_path.read_text(encoding="utf-8"))
        events_70 = [
            {
                "episode_key": f"v09_dl:done:2026-11-23:errand_outing:ep_{idx:03d}",
                "domain": "v09_daily_living",
                "topic": f"散步记录_{idx:03d}",
                "exact_detail": f"外头逛了趟散步记录_{idx:03d}",
                "gist_summary": f"外头逛了趟散步记录_{idx:03d}",
                "occurred_at": _iso("10:00"),
                "emotional_salience": 0.44,
                "source_refs": {"slot_key": f"done:ep_{idx:03d}"},
            }
            for idx in range(70)
        ]
        st["pending_memory_events"] = events_70
        state_path.write_text(json.dumps(st, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        # Simulate one more failed transition adding a 71st event while sink fails -> all 71 preserved!
        routine.apply_daily_living_action(
            self.tmp,
            {
                "action": "update_schedule",
                "weekday": 1,
                "blocks": [
                    {
                        "title_cn": "旧巷散步",
                        "start_hm": "10:00",
                        "end_hm": "10:08",
                        "primitive": "casual_away",
                        "location_cn": "旧巷",
                    }
                ],
            },
            now_iso=_iso("10:01"),
        )
        with patch.object(mem_sink, "record_lived_episode_to_canonical_memory", side_effect=RuntimeError("offline")):
            routine.tick_daily_living_routine(self.tmp, _iso("10:02"))
            res_fail = routine.tick_daily_living_routine(self.tmp, _iso("10:09"))
        self.assertIsNotNone(res_fail)
        self.assertEqual(res_fail["pending_memory_count"], 71)

        # Simulate crash-before-ack: ep_000 already written to canonical memory while still in outbox.
        mem_sink.record_lived_episode_to_canonical_memory(self.tmp, events_70[0], now_iso=_iso("10:09"))
        # Forget barrier blocks ep_001 permanently: it must be removed from outbox without entering memory.
        ep1_mid = mem_sink.compute_episode_memory_id(events_70[1]["episode_key"])
        fg_code, _ = rlf.execute_explicit_forget(
            self.tmp,
            source_ids=[ep1_mid],
            operation_id="op_fg_r102_ep1",
            now_iso=_iso("10:09"),
        )
        self.assertEqual(fg_code, 200)

        res_flush = routine.tick_daily_living_routine(self.tmp, _iso("10:10"))
        self.assertIsNotNone(res_flush)
        self.assertTrue(res_flush["memory_delivery_ok"])
        self.assertEqual(res_flush["pending_memory_count"], 0)

        st_done = json.loads(state_path.read_text(encoding="utf-8"))
        self.assertEqual(st_done["pending_memory_events"], [])

        rp_doc = json.loads((self.tmp / "memory" / "v02_recall_projection_state.json").read_text(encoding="utf-8"))
        memories = rp_doc.get("memories") or {}
        # 70 (ep_000..ep_069 minus forgotten ep_001) + ep_71 ("旧巷散步") = 70 unique memories!
        self.assertNotIn(ep1_mid, memories)
        self.assertEqual(len(memories), 70)
        self.assertIn(mem_sink.compute_episode_memory_id(events_70[0]["episode_key"]), memories)
        self.assertIn(mem_sink.compute_episode_memory_id(events_70[69]["episode_key"]), memories)


class TestR205CrossMidnightDateOverrides(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="r205-midnight-ov-"))
        self.addCleanup(lambda: shutil.rmtree(self.tmp, ignore_errors=True))
        routine.apply_daily_living_action(
            self.tmp,
            {
                "action": "update_sleep_rhythm",
                "wake_hm": "17:00",
                "sleep_hm": "09:00",
                "weekend_wake_hm": "17:00",
            },
            now_iso=_iso("18:00"),
        )
        routine.apply_daily_living_action(
            self.tmp,
            {
                "action": "update_schedule",
                "weekday": 1,
                "blocks": [
                    {
                        "title_cn": "常规夜班",
                        "start_hm": "21:00",
                        "end_hm": "06:00",
                        "primitive": "engaged_away",
                        "location_cn": "港湾驿站",
                    }
                ],
            },
            now_iso=_iso("18:05"),
        )

    def test_prev_day_off_suppresses_spillover_and_replace_uses_override_blocks(self) -> None:
        routine.apply_daily_living_action(
            self.tmp,
            {"action": "upsert_date_override", "local_date": "2026-11-23", "mode": "day_off", "blocks": []},
            now_iso=_iso("18:10"),
        )
        proj_off = routine.read_daily_living_projection(self.tmp, now_iso=_iso("02:00", "2026-11-24"))
        self.assertNotEqual(proj_off["current_activity"]["title_cn"], "常规夜班")
        self.assertNotEqual(proj_off["current_activity"]["primitive"], "engaged_away")

        routine.apply_daily_living_action(
            self.tmp,
            {
                "action": "upsert_date_override",
                "local_date": "2026-11-23",
                "mode": "replace",
                "blocks": [
                    {
                        "title_cn": "临时夜巡",
                        "start_hm": "22:00",
                        "end_hm": "04:00",
                        "primitive": "engaged_away",
                        "location_cn": "灯塔路",
                    }
                ],
            },
            now_iso=_iso("18:15"),
        )
        proj_rep = routine.read_daily_living_projection(self.tmp, now_iso=_iso("02:00", "2026-11-24"))
        self.assertEqual(proj_rep["current_activity"]["title_cn"], "临时夜巡")
        self.assertEqual(proj_rep["current_activity"]["primitive"], "engaged_away")

        # Today's day_off also blocks yesterday's spillover cleanly.
        routine.apply_daily_living_action(
            self.tmp,
            {"action": "upsert_date_override", "local_date": "2026-11-24", "mode": "day_off", "blocks": []},
            now_iso=_iso("00:05", "2026-11-24"),
        )
        proj_today_off = routine.read_daily_living_projection(self.tmp, now_iso=_iso("02:00", "2026-11-24"))
        self.assertNotEqual(proj_today_off["current_activity"]["title_cn"], "临时夜巡")


class TestR206CrossMidnightInterruptedMarker(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="r206-midnight-int-"))
        self.addCleanup(lambda: shutil.rmtree(self.tmp, ignore_errors=True))

    def _setup_midnight_shift(self, root: Path) -> None:
        routine.apply_daily_living_action(
            root,
            {
                "action": "update_sleep_rhythm",
                "wake_hm": "08:00",
                "sleep_hm": "00:10",
                "weekend_wake_hm": "08:00",
            },
            now_iso=_iso("20:00"),
        )
        routine.apply_daily_living_action(
            root,
            {
                "action": "update_schedule",
                "weekday": 1,
                "blocks": [
                    {
                        "title_cn": "整夜巡店",
                        "start_hm": "23:30",
                        "end_hm": "00:10",
                        "primitive": "engaged_away",
                        "location_cn": "巷口杂货铺",
                    }
                ],
            },
            now_iso=_iso("20:05"),
        )

    def test_interrupted_flag_survives_midnight_and_blocks_false_completion(self) -> None:
        self._setup_midnight_shift(self.tmp)
        routine.tick_daily_living_routine(self.tmp, _iso("23:35"))
        routine.tick_daily_living_routine(self.tmp, _iso("23:55"), host_gap_detected=True)

        st_pre = json.loads(routine.daily_living_state_path(self.tmp).read_text(encoding="utf-8"))
        self.assertTrue(st_pre["last_tick_marker"].get("interrupted"))

        # Rollover at 00:00 must keep interrupted=True on the continuation marker.
        routine.tick_daily_living_routine(self.tmp, _iso("00:00", "2026-11-24"))
        st_mid = json.loads(routine.daily_living_state_path(self.tmp).read_text(encoding="utf-8"))
        self.assertEqual(st_mid["last_tick_marker"]["started_hm"], "00:00")
        self.assertTrue(st_mid["last_tick_marker"].get("interrupted"))

        # At 00:10 when slot finishes, it must NOT settle as a normally completed episode.
        end_res = routine.tick_daily_living_routine(self.tmp, _iso("00:10", "2026-11-24"))
        self.assertIsNotNone(end_res)
        self.assertFalse(any(ev.startswith("trace:") or ev.startswith("memory:") for ev in end_res["settled_events"]))
        st_end = json.loads(routine.daily_living_state_path(self.tmp).read_text(encoding="utf-8"))
        self.assertEqual(st_end["pending_memory_events"], [])
        self.assertEqual(st_end["settled_traces"], [])
        self.assertFalse((self.tmp / "memory" / "v02_recall_projection_state.json").exists())

    def test_uninterrupted_cross_midnight_activity_still_settles_normally(self) -> None:
        normal_root = self.tmp / "normal"
        self._setup_midnight_shift(normal_root)
        routine.tick_daily_living_routine(normal_root, _iso("23:35"))
        routine.tick_daily_living_routine(normal_root, _iso("23:45"))
        routine.tick_daily_living_routine(normal_root, _iso("23:55"))
        routine.tick_daily_living_routine(normal_root, _iso("00:00", "2026-11-24"))
        st_mid = json.loads(routine.daily_living_state_path(normal_root).read_text(encoding="utf-8"))
        self.assertFalse(bool(st_mid["last_tick_marker"].get("interrupted")))

        end_res = routine.tick_daily_living_routine(normal_root, _iso("00:10", "2026-11-24"))
        self.assertIsNotNone(end_res)
        self.assertTrue(any(ev.startswith("memory:") for ev in end_res["settled_events"]))


class TestR103AtomicSuitcaseImportValidationAndRollback(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="r103-suitcase-"))
        self.addCleanup(lambda: shutil.rmtree(self.tmp, ignore_errors=True))
        self.src = self.tmp / "src"
        self.dst = self.tmp / "dst"
        (self.src / "phone").mkdir(parents=True, exist_ok=True)
        (self.src / "phone" / "window_keepsakes.json").write_text(
            json.dumps({"schema": "phone.home.keepsakes.v1", "pins": [{"share_id": "src_pin"}]}, ensure_ascii=False),
            encoding="utf-8",
        )
        (self.src / "world").mkdir(parents=True, exist_ok=True)
        (self.src / "world" / "v08_microzone_ecology.json").write_text(
            json.dumps({"schema": "world.v08.microzone_ecology.v1", "zones": {"desk": {"mood": "warm"}}}, ensure_ascii=False),
            encoding="utf-8",
        )
        (self.src / "world-package").mkdir(parents=True, exist_ok=True)
        (self.src / "world-package" / "manifest.json").write_text(
            json.dumps({"world_id": "town_keep", "name": "新搬来的小镇"}, ensure_ascii=False),
            encoding="utf-8",
        )

        (self.dst / "phone").mkdir(parents=True, exist_ok=True)
        (self.dst / "phone" / "window_keepsakes.json").write_text(
            json.dumps({"schema": "phone.home.keepsakes.v1", "pins": [{"share_id": "dst_original"}]}, ensure_ascii=False),
            encoding="utf-8",
        )
        (self.dst / "world").mkdir(parents=True, exist_ok=True)
        (self.dst / "world" / "v08_microzone_ecology.json").write_text(
            json.dumps({"schema": "world.v08.microzone_ecology.v1", "zones": {"desk": {"mood": "original"}}}, ensure_ascii=False),
            encoding="utf-8",
        )
        (self.dst / "world-package").mkdir(parents=True, exist_ok=True)
        (self.dst / "world-package" / "manifest.json").write_text(
            json.dumps({"world_id": "town_keep", "name": "旧镇原貌"}, ensure_ascii=False),
            encoding="utf-8",
        )
        (self.dst / "life").mkdir(parents=True, exist_ok=True)
        (self.dst / "life" / "move_history.json").write_text(
            json.dumps({"schema": "nyairo.life.move_history.v1", "visited_places": ["home"]}, ensure_ascii=False),
            encoding="utf-8",
        )
        (self.dst / "memory").mkdir(parents=True, exist_ok=True)
        (self.dst / "memory" / "v02_recall_projection_state.json").write_text(
            json.dumps({"schema": "nyairo.v02.recall_projection.v1", "memories": {"m_orig": {"topic": "old"}}}, ensure_ascii=False),
            encoding="utf-8",
        )
        # Initialize outer migration state before rollback tests.
        rm_view.mutate_v02_runtime_migration_view(
            self.dst,
            {"action": "record_carrier_check", "model_id": "m-orig", "carrier_name": "cli"},
            actor_side="partner",
            now_iso="2026-11-23T09:50:00+08:00",
        )

    def _export_bundle(self) -> dict[str, Any]:
        c_exp, b_exp = rm_view.mutate_v02_runtime_migration_view(
            self.src,
            {"action": "export_suitcase", "profile_mode": "full_practice"},
            actor_side="subject",
            now_iso="2026-11-23T10:00:00+08:00",
        )
        self.assertEqual(c_exp, 200, b_exp)
        return copy.deepcopy(b_exp["data"]["suitcase_bundle"])

    def test_invalid_legacy_delivery_records_fails_before_any_overwrite(self) -> None:
        bundle = self._export_bundle()
        bundle["legacy_delivery_records"] = "not-a-json-array"
        bundle["bundle_sha256"] = rm_engine.compute_suitcase_bundle_sha256(bundle)

        before = _snapshot_tree(self.dst)
        code, body = rm_view.mutate_v02_runtime_migration_view(
            self.dst,
            {"action": "import_suitcase", "bundle": bundle},
            actor_side="partner",
            now_iso="2026-11-23T10:05:00+08:00",
        )
        self.assertEqual(code, 400, body)
        self.assertEqual(body["reason_code"], "INVALID_FIELDS")
        self.assertEqual(_snapshot_tree(self.dst), before)

    def test_partial_overwrite_after_real_writes_and_outer_state_failure_both_rollback_cleanly(self) -> None:
        bundle = self._export_bundle()
        # Add a brand-new slice file that did NOT exist in dst so we also verify unlink cleanup.
        bundle["slices"]["longterm_gifts_lantern.json"] = {
            "schema": "phone.longterm.gifts_lantern.v1",
            "shared_gifts": [{"gift_id": "g1", "title": "新礼物"}],
        }
        bundle["bundle_sha256"] = rm_engine.compute_suitcase_bundle_sha256(bundle)

        before = _snapshot_tree(self.dst)
        real_write_any = rm_engine._atomic_write_json_any
        written_targets: list[str] = []

        def _fail_on_world_package(target_path: Path, payload_obj: Any) -> None:
            if target_path.parent.name == "world-package":
                raise OSError("simulated failure after phone and world writes")
            written_targets.append(target_path.name)
            real_write_any(target_path, payload_obj)

        with patch.object(rm_engine, "_atomic_write_json_any", side_effect=_fail_on_world_package):
            with self.assertRaises(OSError):
                rm_view.mutate_v02_runtime_migration_view(
                    self.dst,
                    {"action": "import_suitcase", "bundle": bundle},
                    actor_side="partner",
                    now_iso="2026-11-23T10:10:00+08:00",
                )

        # At least phone + world slices actually wrote to disk before failure, and everything rolled back!
        self.assertIn("window_keepsakes.json", written_targets)
        self.assertIn("longterm_gifts_lantern.json", written_targets)
        self.assertIn("v08_microzone_ecology.json", written_targets)
        self.assertFalse((self.dst / "phone" / "longterm_gifts_lantern.json").exists())
        self.assertEqual(_snapshot_tree(self.dst), before)

        # Outer _save_state_atomic failure after ALL slices succeeded must also roll back all imported files!
        with patch.object(rm_engine, "_save_state_atomic", side_effect=OSError("outer state save failed")):
            with self.assertRaises(OSError):
                rm_view.mutate_v02_runtime_migration_view(
                    self.dst,
                    {"action": "import_suitcase", "bundle": bundle},
                    actor_side="partner",
                    now_iso="2026-11-23T10:12:00+08:00",
                )
        self.assertEqual(_snapshot_tree(self.dst), before)

        # Normal import without fault still succeeds cleanly.
        c_ok, b_ok = rm_view.mutate_v02_runtime_migration_view(
            self.dst,
            {"action": "import_suitcase", "bundle": bundle},
            actor_side="partner",
            now_iso="2026-11-23T10:15:00+08:00",
        )
        self.assertEqual(c_ok, 200, b_ok)
        self.assertTrue((self.dst / "phone" / "longterm_gifts_lantern.json").is_file())


class TestR105PlannerTokenBudgetClampingAndFailureTelemetry(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="r105-planner-"))
        self.addCleanup(lambda: shutil.rmtree(self.tmp, ignore_errors=True))
        (self.tmp / "state").mkdir(parents=True, exist_ok=True)
        (self.tmp / "state" / "v09_cost_honesty_ledger.json").write_text("{}", encoding="utf-8")

    def test_reserved_covers_input_plus_max_output_503_keeps_reserve_and_concurrency_safe(self) -> None:
        captured_max_tokens: list[int] = []

        class _OkTransport:
            def __init__(self, **_kw: Any) -> None:
                self._max_transient_retries = 1
                self._sleep_fn = lambda _s: None

            def complete(self, **kwargs: Any) -> Any:
                captured_max_tokens.append(int(kwargs["max_output_tokens"]))
                return SimpleNamespace(
                    text='{"blocks": [], "mood_cn": "平静"}',
                    model="deepseek-chat",
                    usage={"prompt_tokens": 120, "completion_tokens": 30, "total_tokens": 150},
                )

        fake_cfg = {
            "configured": True,
            "base_url": "https://api.example.com/v1",
            "api_key": "sk-test-r105",
            "model_name": "deepseek-chat",
            "provider": "deepseek",
        }
        now_dt = planner._parse_iso("2026-12-06T10:00:00+08:00")
        env_1000 = {"NYA02_DAILY_TOKEN_BUDGET": "1000", "NYAIRO_DAILY_LIVING_JSON_MODE": "false"}

        with patch.object(planner._adapter, "resolve_external_llm_config_zero_write", return_value=fake_cfg), \
             patch.object(planner._pmt, "OpenAICompatibleTransport", _OkTransport):
            out = planner._invoke_with_budget(
                self.tmp,
                clean_ctx={"local_date": "2026-12-06"},
                kind_label="plan_today",
                est_tokens=500,
                system_prompt="sys",
                user_prompt="usr",
                now_dt=now_dt,
                env=env_1000,
            )
        self.assertTrue(out["ok"], out)
        self.assertEqual(len(captured_max_tokens), 1)
        est_in = planner._estimate_prompt_tokens("sys", "usr")
        self.assertLessEqual(est_in + captured_max_tokens[0], out["reserved_tokens"])
        self.assertLess(captured_max_tokens[0], planner.DEFAULT_MAX_TOKENS)

        # Huge prompt whose input tokens exceed remaining daily budget must fail pre-flight with 0 HTTP calls.
        huge_prompt = "中文日程上下文" * 1500
        captured_max_tokens.clear()
        with patch.object(planner._adapter, "resolve_external_llm_config_zero_write", return_value=fake_cfg), \
             patch.object(planner._pmt, "OpenAICompatibleTransport", _OkTransport):
            refused = planner._invoke_with_budget(
                self.tmp,
                clean_ctx={"local_date": "2026-12-06"},
                kind_label="plan_today",
                est_tokens=500,
                system_prompt="sys",
                user_prompt=huge_prompt,
                now_dt=now_dt,
                env=env_1000,
            )
        self.assertFalse(refused["ok"])
        self.assertEqual(refused["llm_calls"], 0)
        self.assertEqual(refused["reason_code"], lrb.REASON_DAILY_TOKEN_BUDGET)
        self.assertEqual(captured_max_tokens, [])

        # 503 failure keeps full reservation (no refund); attempt 2 clamps strictly to remaining unreserved tokens.
        class _Err503(Exception):
            status = 503
            failure_class = "HTTP_503"

        retry_root = self.tmp / "retry_cap_case"
        (retry_root / "state").mkdir(parents=True, exist_ok=True)
        (retry_root / "state" / "v09_cost_honesty_ledger.json").write_text("{}", encoding="utf-8")
        retry_max_tokens: list[int] = []

        class _RetryFailTransport:
            def __init__(self, **_kw: Any) -> None:
                self._max_transient_retries = 1
                self._sleep_fn = lambda _s: None

            def complete(self, **kwargs: Any) -> Any:
                retry_max_tokens.append(int(kwargs["max_output_tokens"]))
                raise _Err503("service unavailable")

        with patch.object(planner._adapter, "resolve_external_llm_config_zero_write", return_value=fake_cfg), \
             patch.object(planner._pmt, "OpenAICompatibleTransport", _RetryFailTransport):
            capped = planner._invoke_with_budget(
                retry_root,
                clean_ctx={"local_date": "2026-12-06"},
                kind_label="replan_moment",
                est_tokens=650,
                system_prompt="sys",
                user_prompt="usr",
                now_dt=now_dt,
                env=env_1000,
            )
            blocked_next = planner._invoke_with_budget(
                retry_root,
                clean_ctx={"local_date": "2026-12-06"},
                kind_label="replan_moment",
                est_tokens=650,
                system_prompt="sys",
                user_prompt="usr",
                now_dt=now_dt,
                env=env_1000,
            )
        self.assertFalse(capped["ok"])
        self.assertEqual(capped["llm_calls"], 2)
        # Attempt 1 reserved 650+est_in, leaving (1000 - 650 - est_in); attempt 2 reserved the rest!
        expected_rem = 1000 - (650 + est_in)
        self.assertEqual(retry_max_tokens[0], 650)
        self.assertEqual(retry_max_tokens[1], expected_rem - est_in)
        self.assertEqual(est_in + retry_max_tokens[0] + est_in + retry_max_tokens[1], 1000)
        self.assertFalse(blocked_next["ok"])
        self.assertEqual(blocked_next["llm_calls"], 0)
        self.assertEqual(blocked_next["reason_code"], lrb.REASON_DAILY_TOKEN_BUDGET)
        retry_ledger = json.loads((retry_root / "state" / "v09_cost_honesty_ledger.json").read_text(encoding="utf-8"))
        self.assertEqual(retry_ledger["cost_basis"], "unknown_usage")
        self.assertEqual(retry_ledger["daily_buckets"]["2026-12-06"]["llm_calls"], 2)
        self.assertEqual(retry_ledger["daily_buckets"]["2026-12-06"]["by_source"]["replan_moment_failed"], 2)

        # Concurrency race test: two threads racing against a 1000-token budget with est_tokens=600.
        race_root = self.tmp / "race_case"
        (race_root / "state").mkdir(parents=True, exist_ok=True)
        (race_root / "state" / "v09_cost_honesty_ledger.json").write_text("{}", encoding="utf-8")
        race_results: list[dict[str, Any]] = []
        sent_caps: list[int] = []
        race_lock = threading.Lock()
        view_barrier = threading.Barrier(2)
        reserve_barrier = threading.Barrier(2)
        real_open_budget = planner._adapter.open_content_request_budget

        class _SynchronizedBudgetProxy:
            def __init__(self, inner: Any) -> None:
                self._inner = inner

            def view(self, *args: Any, **kwargs: Any) -> Any:
                view_barrier.wait(timeout=5)
                return self._inner.view(*args, **kwargs)

            def reserve(self, *args: Any, **kwargs: Any) -> Any:
                reserve_barrier.wait(timeout=5)
                return self._inner.reserve(*args, **kwargs)

            def __getattr__(self, name: str) -> Any:
                return getattr(self._inner, name)

        class _RaceTransport:
            def __init__(self, **_kw: Any) -> None:
                self._max_transient_retries = 0
                self._sleep_fn = lambda _s: None

            def complete(self, **kwargs: Any) -> Any:
                with race_lock:
                    sent_caps.append(est_in + int(kwargs["max_output_tokens"]))
                return SimpleNamespace(
                    text='{"blocks": [], "mood_cn": "平静"}',
                    model="deepseek-chat",
                    usage={"prompt_tokens": 50, "completion_tokens": 20, "total_tokens": 70},
                )

        def _worker() -> None:
            r = planner._invoke_with_budget(
                race_root,
                clean_ctx={"local_date": "2026-12-06"},
                kind_label="plan_today",
                est_tokens=600,
                system_prompt="sys",
                user_prompt="usr",
                now_dt=now_dt,
                env=env_1000,
            )
            with race_lock:
                race_results.append(r)

        with patch.object(planner._adapter, "resolve_external_llm_config_zero_write", return_value=fake_cfg), \
             patch.object(planner._adapter, "open_content_request_budget", side_effect=lambda *a, **kw: _SynchronizedBudgetProxy(real_open_budget(*a, **kw))), \
             patch.object(planner._pmt, "OpenAICompatibleTransport", _RaceTransport):
            threads = [threading.Thread(target=_worker) for _ in range(2)]
            for t in threads:
                t.start()
            for t in threads:
                t.join(timeout=10)
        self.assertEqual(len(race_results), 2)
        ok_results = [r for r in race_results if r.get("ok")]
        rej_results = [r for r in race_results if not r.get("ok")]
        self.assertGreaterEqual(len(ok_results), 1)
        self.assertEqual(len(sent_caps), len(ok_results))
        self.assertLessEqual(sum(sent_caps), 1000)
        for r in rej_results:
            self.assertEqual(r.get("llm_calls"), 0)
            self.assertEqual(r.get("reason_code"), lrb.REASON_DAILY_TOKEN_BUDGET)
        snap_race = planner._adapter.open_content_request_budget(planner._resolve_budget_root(race_root), env=env_1000).view(now=now_dt)
        self.assertLessEqual(int(snap_race["utc_day_tokens"] or 0), 1000)


class TestR106DesireMainlineNoFabricatedFacts(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="r106-desire-"))
        self.addCleanup(lambda: shutil.rmtree(self.tmp, ignore_errors=True))

    def test_step_note_and_keeper_id_alone_do_not_fabricate_facts_while_town_witness_does(self) -> None:
        v06_ml.ignite_desire_mainline(
            self.tmp,
            theme_id="botanical_sketchbook",
            now_iso="2026-11-23T09:00:00+08:00",
        )
        # Act 1 advance with step_note_cn ONLY (no arbitrate_temptation_collision) -> story_template, counts stay 0!
        v06_ml.advance_desire_arc_step(self.tmp, step_note_cn="路过甜品店", now_iso="2026-11-23T10:00:00+08:00")
        a1_done = v06_ml.advance_desire_arc_step(self.tmp, step_note_cn="我克制住了", now_iso="2026-11-23T11:00:00+08:00")
        self.assertEqual(a1_done["current_act"], "act_2_keeper_obsession_and_rivalry")
        self.assertFalse(a1_done["grounded"])
        self.assertEqual(a1_done["progression_mode"], "story_template")

        proj_a2 = v06_ml.project_desire_mainline_zero_write(self.tmp, has_subject_capability=True)
        ledger_a2 = proj_a2["current_season"]["temptation_ledger"]
        self.assertEqual(ledger_a2["temptation_collisions_count"], 0)
        self.assertEqual(ledger_a2["restraint_count"], 0)
        self.assertIsNone(ledger_a2["first_collision_outcome"])
        self.assertIsNone(ledger_a2["last_outcome"])

        # Act 2 with step_note_cn + keeper_id + rivalry_stance ONLY (no town witness or verified_event_ref):
        # keeper_exchange_count MUST stay 0 and grounded MUST be False!
        a2_s1 = v06_ml.advance_desire_arc_step(
            self.tmp,
            keeper_id="uncle_zhou",
            rivalry_stance="craft_challenge",
            step_note_cn="去旧书铺找周叔切磋",
            now_iso="2026-11-23T12:00:00+08:00",
        )
        self.assertEqual(a2_s1["keeper_exchange_count"], 0)
        self.assertFalse(a2_s1["grounded"])
        self.assertEqual(a2_s1["progression_mode"], "story_template")

        # Now provide real town witness in world/v05_living_town.json -> exchange_count increments & grounded=True!
        (self.tmp / "world").mkdir(parents=True, exist_ok=True)
        (self.tmp / "world" / "v05_living_town.json").write_text(
            json.dumps(
                {
                    "regulars": {
                        "uncle_zhou": {"name_cn": "周叔", "familiarity_tier": "close_regular", "favor_count": 2}
                    }
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        a2_done = v06_ml.advance_desire_arc_step(
            self.tmp,
            keeper_id="uncle_zhou",
            now_iso="2026-11-23T13:00:00+08:00",
        )
        self.assertEqual(a2_done["current_act"], "act_3_bottleneck_and_crumpled_drafts")
        self.assertEqual(a2_done["keeper_exchange_count"], 1)
        self.assertTrue(a2_done["grounded"])

        # Advance Act 3 -> Act 4 -> Act 5, then advance Act 5 with step_note_cn ONLY (no twist_resolution):
        # MUST NOT mark eleventh_hour_twist_resolved=True!
        v06_ml.advance_desire_arc_step(self.tmp, now_iso="2026-11-23T14:00:00+08:00")
        v06_ml.advance_desire_arc_step(self.tmp, now_iso="2026-11-23T15:00:00+08:00")
        v06_ml.advance_desire_arc_step(self.tmp, now_iso="2026-11-23T16:00:00+08:00")
        a5_enter = v06_ml.advance_desire_arc_step(self.tmp, now_iso="2026-11-23T17:00:00+08:00")
        self.assertEqual(a5_enter["current_act"], "act_5_culmination_and_new_season")

        a5_note_only = v06_ml.advance_desire_arc_step(
            self.tmp,
            step_note_cn="顺手写了一句已经解决",
            now_iso="2026-11-23T18:00:00+08:00",
        )
        self.assertFalse(a5_note_only["eleventh_hour_twist_resolved"])
        self.assertFalse(a5_note_only["grounded"])
        self.assertEqual(a5_note_only["progression_mode"], "story_template")

    def test_season6_continues_non_adjacent_after_all_5_themes_used_with_honest_reuse_flags(self) -> None:
        all_five = list(v06_ml.PRESET_THEME_ORDER)
        selected, rotated = v06_ml.select_non_repeating_theme(all_five)
        self.assertIn(selected, all_five)
        self.assertNotEqual(selected, all_five[-1])
        self.assertFalse(rotated)

        # Drive 5 seasons to culmination and verify Season 6 does NOT stall with 409, while marking reuse honestly.
        root6 = self.tmp / "six_seasons"
        v06_ml.ignite_desire_mainline(root6, theme_id=all_five[0], now_iso="2026-11-10T09:00:00+08:00")
        for s_idx in range(1, 6):
            day = f"2026-11-{10 + s_idx:02d}"
            if s_idx > 1:
                nxt = v06_ml.start_next_ambition_season(root6, now_iso=f"{day}T09:00:00+08:00")
                self.assertFalse(nxt["theme_pool_exhausted"])
                self.assertFalse(nxt["theme_reused"])
            v06_ml.arbitrate_temptation_collision(root6, resolution_mode="restraint", now_iso=f"{day}T10:00:00+08:00")
            for step_i, hh in enumerate(("11", "12", "13", "14", "15", "16", "17", "18", "19")):
                kwargs: dict[str, Any] = {"now_iso": f"{day}T{hh}:00:00+08:00"}
                if step_i == 7:
                    kwargs["twist_resolution"] = "压平书脊"
                v06_ml.advance_desire_arc_step(root6, **kwargs)

        s6 = v06_ml.start_next_ambition_season(root6, now_iso="2026-11-16T09:00:00+08:00")
        self.assertEqual(s6["season_index"], 6)
        self.assertTrue(s6["theme_pool_exhausted"])
        self.assertTrue(s6["theme_reused"])
        self.assertFalse(s6["theme_rotated_non_repeating"])


class TestR2NoteNyairoDayHostGapReportCompat(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="r2note-host-gap-"))
        self.addCleanup(lambda: shutil.rmtree(self.tmp, ignore_errors=True))
        routine.apply_daily_living_action(self.tmp, {"action": "update_sleep_rhythm", "wake_hm": "07:30", "sleep_hm": "23:15"}, now_iso=_iso("10:00"))
        routine.tick_daily_living_routine(self.tmp, _iso("10:00"))

    def test_maybe_tick_v09_daily_living_recognizes_canonical_host_gap_report(self) -> None:
        canonical_report = {
            "ok": True,
            "status": "recorded",
            "kind": "HOST_GAP",
            "host_gap": {"kind": "HOST_GAP", "honest_blank": True},
            "offline_seconds": 3600,
        }
        seen_flags: list[bool] = []
        orig_tick = routine.tick_daily_living_routine

        def _spy_tick(day_root: Path | str, now_iso: str | None, **kwargs: Any) -> Any:
            seen_flags.append(bool(kwargs.get("host_gap_detected")))
            return orig_tick(day_root, now_iso, **kwargs)

        with patch.object(routine, "check_daily_living_tick_needed_zero_write", return_value=True), \
             patch.object(routine, "tick_daily_living_routine", side_effect=_spy_tick):
            nyairo_day._maybe_tick_v09_daily_living(
                self.tmp,
                _iso("10:01"),
                host_gap_report=canonical_report,
            )
            nyairo_day._maybe_tick_v09_daily_living(
                self.tmp,
                _iso("10:02"),
                host_gap_report={"kind": "NONE", "status": "ok"},
            )
        self.assertEqual(seen_flags, [True, False])


if __name__ == "__main__":
    unittest.main()
