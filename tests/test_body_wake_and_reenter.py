#!/usr/bin/env python3
"""0.4 第 45 篇（身体侧）：睡前停下的活与真实休息，醒来后接着读、可选继续。

这一篇不写「便笺」，也不新造一套任务或提醒。它只走仓库里已经存在的正式入口，把同一条
生活链从睡前、夜里到翌日醒来走一遍：

* 真实日常心跳：``v09_daily_living_routine.tick_daily_living_routine``。宿主按约 60 秒
  一次轮询；本用例用 5 分钟一步的受控时钟模拟这种连续出席，避免把正常的槽位跨越误当成
  ``HOST_GAP``。
* 真实手机日常入口：``v09_daily_living_view.read_v09_daily_living_view``
  （``GET /api/phone/v09/daily-living`` 背后的同一个只读投影）。
* 真实唤醒重入投影：``v02_v03_daily_loop_bridge.project_wake_and_interruption_reentry_zero_write``，
  以及真正把它拼进聊天上下文的 ``lived_context_bridge._format_v04_project_reentry_micro``。
  先房间与身体，再谈手上的活；从不下令续做。
* 真实普通候选：``collect_v02_v03_loop_candidates``，续写工作台与先做别的事同时存在，
  不做也没人催。

证明的边界：身体这边只认 World/Body owner 的真实睡眠回执（``nocturnal_emission`` 的
``sleep_activities``）与 body runtime 的疲劳恢复；作品进度只认 ``workbench_tray.json``
原样不动。夜里停机时宁可留白，也不补写「醒来了 / 吃了早饭 / 又写了一段」。

Run:
    python -B -m unittest tests.test_body_wake_and_reenter -v
"""

from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
for _p in (
    REPO_ROOT,
    REPO_ROOT / "components",
    REPO_ROOT / "components" / "life" / "scripts",
    REPO_ROOT / "components" / "world" / "scripts",
    REPO_ROOT / "components" / "phone",
):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from chiyo_bundle import lived_context_bridge as lcb  # noqa: E402
from components.life.scripts import v02_v03_daily_loop_bridge as bridge  # noqa: E402
from components.life.scripts import v09_daily_living_routine as routine  # noqa: E402
from components.phone import v09_daily_living_view as dl_view  # noqa: E402
from components.phone import workbench_curio_view as workbench  # noqa: E402
from components.world.scripts import body_lived_needs as bln  # noqa: E402
from components.world.scripts import body_runtime as br  # noqa: E402
from components.world.scripts import instance_paths  # noqa: E402
from components.world.scripts import v08_composable_body as comp_body  # noqa: E402

TZ = timezone(timedelta(hours=8))
DAY = "2026-11-26"          # Thursday
NEXT_DAY = "2026-11-27"     # Friday
SLEEP_SID = f"v09_sleep_{DAY}_2315"
WAKE_HM = "07:30"
SLEEP_HM = "23:15"


def _dt(day: str, hhmm: str) -> datetime:
    y, m, d = (int(x) for x in day.split("-"))
    hh, mm = (int(x) for x in hhmm.split(":"))
    return datetime(y, m, d, hh, mm, tzinfo=TZ)


def _iso(day: str, hhmm: str) -> str:
    return _dt(day, hhmm).isoformat(timespec="seconds")


def _snap_tree(root: Path) -> dict[str, tuple[int, str]]:
    if not root.exists():
        return {}
    out: dict[str, tuple[int, str]] = {}
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root).as_posix()
        if p.is_file() and not p.is_symlink():
            out[rel] = (int(p.stat().st_size), hashlib.sha256(p.read_bytes()).hexdigest())
        else:
            out[rel] = (0, "dir")
    return out


def _read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _seed_body(root: Path, *, now_iso: str, fatigue: float = 0.35) -> Path:
    paths = instance_paths.resolve_instance_paths(root)
    store = br.BodyStore(paths.body_dir)
    store.save_profile(br.build_profile())
    ln_prof = bln.save_profile(paths.body_dir, bln.build_profile(hunger=0.65, thirst=0.72, toilet=0.10))
    ln_st = bln.initial_state(ln_prof)
    ln_st["last_live_at"] = now_iso
    rt = br.initial_runtime(at=now_iso, lived_needs=ln_st)
    rt["somatic"]["fatigue"] = fatigue
    store.save_runtime(rt)
    return store.runtime_path


def _seed_pre_sleep_life(root: Path, *, now_iso: str) -> None:
    """A real unfinished piece on the workbench plus the room/body facts around it."""

    tray, _ = workbench.set_tray(
        workbench.empty_tray_state(),
        {
            "images": [],
            "materials": [],
            "work": {"artifact_id": "art_wake_draft", "baseline_version_id": "ver_wake_1"},
            "note": "睡前写到一半的那页",
        },
        now_iso,
    )
    workbench.write_tray_state(root, tray)

    (root / "world").mkdir(parents=True, exist_ok=True)
    (root / "world" / "v08_universal_matter.json").write_text(
        json.dumps(
            {
                "schema": "world.v08.universal_matter.v1",
                "objects": [
                    {"object_id": "obj_paper", "label_cn": "参考画纸", "parent_id": "desk_home", "item_kind": "paper"},
                    {"object_id": "obj_cup", "label_cn": "白瓷杯", "parent_id": "desk_home", "item_kind": "vessel"},
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (root / "phone").mkdir(parents=True, exist_ok=True)
    (root / "phone" / "somatic_comfort.json").write_text(
        json.dumps(
            {"schema": "phone.somatic_comfort.v1", "local_position": {"zone": "desk_side"}, "window": {"state": "open"}},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (root / "phone" / "v04_elastic_play.json").write_text(
        json.dumps(
            {
                "schema": "v04.elastic_play.v1",
                "day_direction": {"status": "active", "direction": "把画稿收个尾"},
                "personal_projects": [
                    {
                        "project_id": "proj_wake_1",
                        "purpose_cn": "给旧画稿补完最后一角",
                        "next_step_cn": "把右下角线条补完",
                        "status": "active",
                    },
                    {
                        "project_id": "proj_shelved_1",
                        "purpose_cn": "暂时不想画的地图边角",
                        "status": "resting_not_feeling_it",
                    },
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )


def _poll(root: Path, start: datetime, end: datetime, *, step_min: int = 5) -> list[dict]:
    """Advance the real heartbeat in small steps, like the production 60s poller."""

    results: list[dict] = []
    t = start
    while t <= end:
        res = routine.tick_daily_living_routine(root, now_iso=t.isoformat(timespec="seconds"))
        if res is not None:
            results.append({"at": t.isoformat(timespec="seconds"), **res})
        t += timedelta(minutes=step_min)
    return results


def _find_result(results: list[dict], at_iso: str) -> dict:
    for row in results:
        if row.get("at") == at_iso:
            return row
    raise AssertionError(f"no heartbeat result at {at_iso}; got {[r.get('at') for r in results]}")


def _sleep_ledger(root: Path) -> dict:
    path = comp_body.state_path(root)
    if not path.exists():
        return {}
    doc = _read_json(path)
    pack = (doc.get("packs") or {}).get("nocturnal_emission") or {}
    return dict(pack.get("sleep_activities") or {})


def _fatigue(rt_path: Path) -> float:
    return float(_read_json(rt_path)["somatic"]["fatigue"])


def _hunger(rt_path: Path) -> float:
    return float((_read_json(rt_path).get("lived_needs") or {}).get("levels", {}).get("hunger", 0.0))


class BodyWakeAndReenterTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="nyairo-wake-")
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _prepare(self) -> Path:
        rt = _seed_body(self.root, now_iso=_iso(DAY, "20:00"))
        _seed_pre_sleep_life(self.root, now_iso=_iso(DAY, "20:00"))
        routine.apply_daily_living_action(
            self.root,
            {"action": "update_sleep_rhythm", "wake_hm": WAKE_HM, "sleep_hm": SLEEP_HM, "weekend_wake_hm": "08:30"},
            actor_side="subject",
            now_iso=_iso(DAY, "20:05"),
        )
        # The World/Body sleep ledger is opt-in; turn on the real nocturnal pack.
        comp_body.configure_body_pack(
            self.root,
            {"action": "configure_body_pack", "pack_id": "nocturnal_emission", "enabled": True},
            actor_side="subject",
            now_iso=_iso(DAY, "20:06"),
        )
        return rt

    def _go_to_sleep(self) -> dict:
        results = _poll(self.root, _dt(DAY, "21:00"), _dt(DAY, "23:15"))
        return _find_result(results, _iso(DAY, "23:15"))

    def _wake_up(self) -> list[dict]:
        return _poll(self.root, _dt(DAY, "23:20"), _dt(NEXT_DAY, WAKE_HM))

    # ------------------------------------------------------------------ 1
    def test_01_presleep_work_survives_sleep_and_real_rest_is_settled(self) -> None:
        rt_path = self._prepare()
        tray_path = self.root / "phone" / "workbench_tray.json"
        tray_before = tray_path.read_bytes()

        sleep_res = self._go_to_sleep()
        self.assertEqual(sleep_res["primitive"], "sleeping")
        self.assertEqual(sleep_res["llm_calls"], 0)
        self.assertIn(f"sleep_body_bind:{SLEEP_SID}", sleep_res["settled_events"])

        # While she is asleep the unfinished piece is still on the workbench (read, not continued).
        during = routine.read_daily_living_projection(self.root, now_iso=_iso(DAY, "23:20"))
        self.assertEqual(during["current_activity"]["primitive"], "sleeping")
        self.assertIn(
            "workbench:work",
            {p.get("prop_ref") for p in during.get("active_prop_affordances") or []},
            "pre-sleep work must still be visible while asleep",
        )
        self.assertEqual(tray_path.read_bytes(), tray_before, "sleep must not advance the work")

        ledger_before = _sleep_ledger(self.root)[SLEEP_SID]
        self.assertFalse(ledger_before["settled"])
        self.assertEqual(ledger_before["started_at_iso"], _iso(DAY, SLEEP_HM))
        self.assertEqual(ledger_before["planned_wake_iso"], _iso(NEXT_DAY, WAKE_HM))
        fatigue_before = _fatigue(rt_path)

        wake_results = self._wake_up()
        wake_res = _find_result(wake_results, _iso(NEXT_DAY, WAKE_HM))
        self.assertNotEqual(wake_res["primitive"], "sleeping")
        self.assertEqual(wake_res["llm_calls"], 0)
        self.assertIn(f"wake_body_settle:{SLEEP_SID}", wake_res["settled_events"])
        self.assertTrue(any(e.startswith("body:done:") for e in wake_res["settled_events"]), wake_res["settled_events"])

        # The real rest interval is the one that actually happened: 23:15 -> 07:30.
        ledger_after = _sleep_ledger(self.root)[SLEEP_SID]
        self.assertTrue(ledger_after["settled"])
        self.assertEqual(ledger_after["started_at_iso"], _iso(DAY, SLEEP_HM))
        self.assertEqual(ledger_after["woke_at_iso"], _iso(NEXT_DAY, WAKE_HM))
        self.assertLess(_fatigue(rt_path), fatigue_before, "a real night of rest must lower fatigue")
        self.assertEqual(tray_path.read_bytes(), tray_before, "waking must not silently continue the work")

        # Awake read: the real phone daily-living entry reports the present body + facts.
        code, env = dl_view.read_v09_daily_living_view(
            self.root, has_subject_capability=True, now_iso=_iso(NEXT_DAY, "07:31")
        )
        self.assertEqual(code, 200, env)
        data = env["data"]
        self.assertEqual(data["current_activity"]["primitive"], "washing")
        self.assertIn("vitals", data)
        self.assertIn("sleepiness_band", data["vitals"])
        self.assertIn(
            "workbench:work",
            {p.get("prop_ref") for p in data.get("active_prop_affordances") or []},
            "the wake read must still carry the pre-sleep piece",
        )
        self.assertEqual(env["llm_calls"], 0)

    # ------------------------------------------------------------------ 2
    def test_02_wake_reads_room_and_body_first_then_leaves_work_optional(self) -> None:
        self._prepare()
        self._go_to_sleep()
        self._wake_up()

        wake_iso = _iso(NEXT_DAY, "07:31")
        wake = bridge.project_wake_and_interruption_reentry_zero_write(
            self.root, now_iso=wake_iso, sleep_just_ended=True, host_interrupted=False
        )
        labels = " ".join(row["label_cn"] for row in wake["room_and_uncollected_first"])
        self.assertIn("参考画纸", labels)
        self.assertIn("白瓷杯", labels)
        self.assertIn("桌边", wake["body_comfort_note"])

        keys = list(wake.keys())
        self.assertLess(keys.index("room_and_uncollected_first"), keys.index("body_comfort_note"))
        self.assertLess(keys.index("body_comfort_note"), keys.index("resumable_threads"))
        self.assertLess(keys.index("resumable_threads"), keys.index("active_project_hint"))

        kinds = [t["kind"] for t in wake["resumable_threads"]]
        refs = " ".join(str(t.get("ref") or "") for t in wake["resumable_threads"])
        self.assertIn("personal_project", kinds)
        self.assertIn("proj_wake_1", refs)
        self.assertNotIn("proj_shelved_1", refs, "a shelved project must not become a wake-up nag")
        self.assertFalse(wake["forced_resume"])
        self.assertEqual(wake["guilt_debt"], 0)
        self.assertFalse(wake["force_midnight_summary"])
        self.assertEqual(wake["llm_calls"], 0)

        # The real chat context formatter is the consumer of this same re-entry.
        v04_ep = _read_json(self.root / "phone" / "v04_elastic_play.json")
        line = lcb._format_v04_project_reentry_micro(
            v04_ep=v04_ep,
            root=self.root,
            include_private=True,
            now_dt=_dt(NEXT_DAY, "07:31"),
        )
        self.assertIsNotNone(line)
        assert line is not None
        self.assertTrue(line.startswith("- 项目与回到当下："))
        self.assertIn("给旧画稿补完最后一角", line)
        self.assertNotIn("暂时不想画的地图边角", line)

        # Ordinary candidates: continue the work OR do something else; neither is forced.
        tray_before = (self.root / "phone" / "workbench_tray.json").read_bytes()
        collected = bridge.collect_v02_v03_loop_candidates(self.root, now_iso=wake_iso)
        self.assertEqual(collected["llm_calls"], 0)
        families = {str(d.get("action_family")) for d in (collected.get("descriptors") or {}).values()}
        self.assertTrue(
            {"advance_workbench_draft", "personal_project_step"} & families,
            f"continuing the piece should be offered, got {sorted(families)}",
        )
        self.assertTrue(
            {"drink_warm_water", "meaningless_idle", "elastic_day_direction"} & families,
            f"doing something else first should also be possible, got {sorted(families)}",
        )
        self.assertEqual(
            (self.root / "phone" / "workbench_tray.json").read_bytes(),
            tray_before,
            "offering a choice must not execute the work",
        )

    # ------------------------------------------------------------------ 3
    def test_03_night_shutdown_does_not_fabricate_morning(self) -> None:
        rt_path = self._prepare()
        tray_path = self.root / "phone" / "workbench_tray.json"
        tray_before = tray_path.read_bytes()
        sleep_res = self._go_to_sleep()
        self.assertIn(f"sleep_body_bind:{SLEEP_SID}", sleep_res["settled_events"])
        fatigue_before = _fatigue(rt_path)
        hunger_before = _hunger(rt_path)

        # The host was down from 23:15 to 09:00. It restarts with an honest HOST_GAP report.
        gap_res = routine.tick_daily_living_routine(
            self.root, now_iso=_iso(NEXT_DAY, "09:00"), host_gap_detected=True
        )
        self.assertIsNotNone(gap_res)
        assert gap_res is not None
        self.assertEqual(gap_res["llm_calls"], 0)
        events = gap_res["settled_events"]
        for forbidden in ("wake_body_settle:", "body:", "trace:", "memory:", "meal_somatic:", "wake_emotional_tension:"):
            self.assertFalse(
                any(e.startswith(forbidden) for e in events),
                f"night shutdown must not fabricate {forbidden!r}: {events}",
            )

        state = _read_json(routine.daily_living_state_path(self.root))
        self.assertEqual(state.get("settled_traces"), [])
        self.assertEqual(state.get("pending_memory_events"), [])

        # The World/Body sleep ledger stays honestly unsettled: we did not observe a wake.
        ledger = _sleep_ledger(self.root)[SLEEP_SID]
        self.assertFalse(ledger["settled"])
        self.assertIsNone(ledger.get("woke_at_iso"))
        self.assertEqual(_fatigue(rt_path), fatigue_before, "no fabricated rest recovery across an unobserved night")
        self.assertEqual(_hunger(rt_path), hunger_before, "no fabricated breakfast")
        self.assertEqual(tray_path.read_bytes(), tray_before, "no fabricated continuation of the work")

        # The projection reports the schedule, not a claim that she woke/ate/wrote.
        after = routine.read_daily_living_projection(self.root, now_iso=_iso(NEXT_DAY, "09:01"))
        self.assertNotEqual(after["current_activity"]["primitive"], "sleeping")
        self.assertEqual(int(after["vitals"]["meals_today"]), 0)
        self.assertEqual(int(after["vitals"]["blocks_done_today"]), 0)

        # Re-reading the same slot is a no-op; nothing new is written.
        before = _snap_tree(self.root)
        self.assertIsNone(routine.tick_daily_living_routine(self.root, now_iso=_iso(NEXT_DAY, "09:01")))
        self.assertEqual(_snap_tree(self.root), before)

    # ------------------------------------------------------------------ 4
    def test_04_rereading_the_same_wake_is_idempotent(self) -> None:
        self._prepare()
        self._go_to_sleep()
        self._wake_up()

        state_path = routine.daily_living_state_path(self.root)
        revision_before = int(_read_json(state_path)["revision"])
        ledger_before = _sleep_ledger(self.root)
        tray_before = (self.root / "phone" / "workbench_tray.json").read_bytes()
        snap_before = _snap_tree(self.root)

        wake_iso = _iso(NEXT_DAY, "07:31")
        candidate_ids: list[tuple[str, ...]] = []
        for _ in range(3):
            code, _env = dl_view.read_v09_daily_living_view(
                self.root, has_subject_capability=True, now_iso=wake_iso
            )
            self.assertEqual(code, 200)
            wake = bridge.project_wake_and_interruption_reentry_zero_write(
                self.root, now_iso=wake_iso, sleep_just_ended=True, host_interrupted=False
            )
            self.assertEqual(wake["llm_calls"], 0)
            collected = bridge.collect_v02_v03_loop_candidates(self.root, now_iso=wake_iso)
            candidate_ids.append(
                tuple(sorted(str(c.get("candidate_id")) for c in collected.get("candidates") or []))
            )

        self.assertEqual(_snap_tree(self.root), snap_before, "re-reading must be zero-write")
        self.assertEqual(_read_json(state_path)["revision"], revision_before, "re-reading must not rewrite state")
        self.assertEqual(_sleep_ledger(self.root), ledger_before, "re-reading must not re-settle sleep")
        self.assertEqual((self.root / "phone" / "workbench_tray.json").read_bytes(), tray_before)
        self.assertEqual(len(set(candidate_ids)), 1, "the same wake must yield the same candidate set")
        self.assertIsNone(routine.tick_daily_living_routine(self.root, now_iso=_iso(NEXT_DAY, "07:32")))


if __name__ == "__main__":
    unittest.main()
