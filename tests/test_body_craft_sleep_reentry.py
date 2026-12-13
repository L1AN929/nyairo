#!/usr/bin/env python3
"""0.4 第 45 篇（作品侧）：同一只真实纸盒从睡前跨过一夜睡眠，次晨仍在普通日常里，
可以被接着做，也可以先做别的；选继续时只走下一道工序。

这一篇不是 ``test_body_wake_and_reenter`` 的重复。那条用例证明的是手机 workbench tray
上的一件未完成草稿能在睡眠前后保留；本用例用的是世界里的真实作品
``card_organizer_box``——由 v0.4 owner（``mutate_v04_neighborhood_view`` 背后的
``craft_paper_or_box``）真的裁下一块隔板，落在
``<root>/world/v04_neighborhood_state.json`` 的 ``craft_bench`` 上。两条链原本各自
独立通过，但没有一条用例证明**同一个真实半成品**能从睡前跨过 World/Body 的真实睡眠
回执，在次晨普通候选里重新出现。

真实入口
--------
* 作品：v0.4 ``craft_paper_or_box``（``box_step`` / ``divider_cut`` → ``trial_fitted``），
  进度、``box_id``、``divider_id``、``cut_at`` 都从盘上的同一份状态读回。
* 睡眠：``v09_daily_living_routine.tick_daily_living_routine`` 按真实心跳节奏（5 分钟
  一步）走过 21:00 → 23:15 与 23:20 → 07:30，睡点绑定 World/Body 的
  ``nocturnal_emission`` 睡眠账本，醒点结算它。
* 晨间读：``v09_daily_living_view.read_v09_daily_living_view`` 读身体与当前活动；
  ``v04_neighborhood_view.read_v04_neighborhood_view`` 只读同一只盒子；普通候选由
  ``collect_v02_v03_loop_candidates`` 给出。
* 选继续：``v02_v03_round_event_for_selected_candidate`` +
  ``settle_v02_v03_round_consequences``，最终仍落到 v0.4 owner 的同一份状态上。

边界
----
这是**受控选择器**的选择（测试代码按名字选中那一条候选），不是自然模型主动选择；
全程 ``llm_calls == 0``、零产品模型、零网络。睡眠本身不推进手作；没有选中继续也不
记成继续。夜里停机 / 真实休息的诚实留白已由 ``test_body_wake_and_reenter`` 覆盖，
本用例只聚焦「同一件作品跨睡眠后仍是一份可继续的真实事实」。

Run（WSL/POSIX）::

    python3 -B -m unittest tests.test_body_craft_sleep_reentry -v
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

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

_IMPORT_ERROR: Optional[str] = None
try:
    from components.life.scripts import v02_v03_daily_loop_bridge as bridge  # noqa: E402
    from components.life.scripts import v09_daily_living_routine as routine  # noqa: E402
    from components.phone import v04_neighborhood_view as v04_view  # noqa: E402
    from components.phone import v09_daily_living_view as dl_view  # noqa: E402
    from components.world.scripts import body_lived_needs as bln  # noqa: E402
    from components.world.scripts import body_runtime as br  # noqa: E402
    from components.world.scripts import instance_paths  # noqa: E402
    from components.world.scripts import v08_composable_body as comp_body  # noqa: E402
except Exception as error:  # noqa: BLE001 - 原生 Windows 没有 fcntl/AF_UNIX
    _IMPORT_ERROR = "%s: %s" % (type(error).__name__, error)

_POSIX = os.name != "nt" and _IMPORT_ERROR is None
_POSIX_REASON = "真实 World/Body owner 需要 POSIX（fcntl）：%s" % (
    _IMPORT_ERROR or "nt"
)

TZ = timezone(timedelta(hours=8))
DAY = "2026-11-26"          # Thursday
NEXT_DAY = "2026-11-27"     # Friday
SLEEP_SID = f"v09_sleep_{DAY}_2315"
SLEEP_HM = "23:15"
WAKE_HM = "07:30"

BOX_ID = "card_organizer_box"
CRAFT_REF = f"v04_home_craft:{BOX_ID}"
NEXT_STEP = "trial_fitted"


def _dt(day: str, hhmm: str) -> datetime:
    y, m, d = (int(x) for x in day.split("-"))
    hh, mm = (int(x) for x in hhmm.split(":"))
    return datetime(y, m, d, hh, mm, tzinfo=TZ)


def _iso(day: str, hhmm: str) -> str:
    return _dt(day, hhmm).isoformat(timespec="seconds")


def _v04_path(root: Path) -> Path:
    return v04_view.v04_neighborhood_state_path(root)


def _v04_state(root: Path) -> dict:
    return json.loads(_v04_path(root).read_text(encoding="utf-8"))


def _box(root: Path) -> dict:
    return dict(_v04_state(root)["craft_bench"]["card_organizer_box"])


def _craft_receipts(root: Path) -> list[dict]:
    receipts = _v04_state(root).get("operation_receipts") or {}
    return [
        dict(row)
        for row in receipts.values()
        if isinstance(row, dict) and row.get("action") == "craft_paper_or_box"
    ]


def _trial_fitted_receipts(root: Path) -> list[dict]:
    return [
        row
        for row in _craft_receipts(root)
        if str((row.get("result") or {}).get("step") or "") == NEXT_STEP
    ]


def _read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _seed_body(root: Path, *, now_iso: str, fatigue: float = 0.35) -> Path:
    paths = instance_paths.resolve_instance_paths(root)
    store = br.BodyStore(paths.body_dir)
    store.save_profile(br.build_profile())
    ln_prof = bln.save_profile(
        paths.body_dir, bln.build_profile(hunger=0.65, thirst=0.72, toilet=0.10)
    )
    ln_st = bln.initial_state(ln_prof)
    ln_st["last_live_at"] = now_iso
    rt = br.initial_runtime(at=now_iso, lived_needs=ln_st)
    rt["somatic"]["fatigue"] = fatigue
    store.save_runtime(rt)
    return store.runtime_path


def _cut_one_divider(root: Path, *, now_iso: str) -> dict:
    """Real v0.4 owner: cut the first divider. Returns the persisted box."""

    code, body = v04_view.mutate_v04_neighborhood_view(
        root,
        {
            "action": "craft_paper_or_box",
            "operation": "box_step",
            "target_step": "divider_cut",
            "units": 1,
        },
        actor_side="subject",
        now_iso=now_iso,
    )
    if code != 200 or not body.get("ok"):
        raise AssertionError(f"real craft owner refused divider_cut: {body}")
    return _box(root)


def _poll(root: Path, start: datetime, end: datetime, *, step_min: int = 5) -> list[dict]:
    """Advance the real heartbeat in small steps, like the production poller."""

    results: list[dict] = []
    t = start
    while t <= end:
        res = routine.tick_daily_living_routine(
            root, now_iso=t.isoformat(timespec="seconds")
        )
        if res is not None:
            results.append({"at": t.isoformat(timespec="seconds"), **res})
        t += timedelta(minutes=step_min)
    return results


def _find_result(results: list[dict], at_iso: str) -> dict:
    for row in results:
        if row.get("at") == at_iso:
            return row
    raise AssertionError(
        f"no heartbeat result at {at_iso}; got {[r.get('at') for r in results]}"
    )


def _sleep_ledger(root: Path) -> dict:
    path = comp_body.state_path(root)
    if not path.exists():
        return {}
    doc = _read_json(path)
    pack = (doc.get("packs") or {}).get("nocturnal_emission") or {}
    return dict(pack.get("sleep_activities") or {})


def _fatigue(rt_path: Path) -> float:
    return float(_read_json(rt_path)["somatic"]["fatigue"])


def _descriptors(collected: dict) -> dict[str, dict]:
    return {
        str(desc.get("source_ref") or ""): dict(desc)
        for desc in (collected.get("descriptors") or {}).values()
        if isinstance(desc, dict)
    }


class BodyCraftSleepReentryTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if not _POSIX:
            raise unittest.SkipTest(_POSIX_REASON)

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="nyairo-craft-sleep-")
        self.root = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    # -- one real evening, one real night ---------------------------------
    def _prepare(self) -> tuple[Path, dict]:
        rt_path = _seed_body(self.root, now_iso=_iso(DAY, "20:00"))
        (self.root / "world").mkdir(parents=True, exist_ok=True)

        box = _cut_one_divider(self.root, now_iso=_iso(DAY, "20:01"))
        self.assertEqual(box["box_id"], BOX_ID)
        self.assertEqual(box["step"], "divider_cut")
        self.assertEqual(box["dividers_cut"], 1)

        routine.apply_daily_living_action(
            self.root,
            {
                "action": "update_sleep_rhythm",
                "wake_hm": WAKE_HM,
                "sleep_hm": SLEEP_HM,
                "weekend_wake_hm": "08:30",
            },
            actor_side="subject",
            now_iso=_iso(DAY, "20:05"),
        )
        # The World/Body sleep ledger is opt-in; turn on the real nocturnal pack.
        comp_body.configure_body_pack(
            self.root,
            {
                "action": "configure_body_pack",
                "pack_id": "nocturnal_emission",
                "enabled": True,
            },
            actor_side="subject",
            now_iso=_iso(DAY, "20:06"),
        )
        return rt_path, box

    def _go_to_sleep(self) -> dict:
        results = _poll(self.root, _dt(DAY, "21:00"), _dt(DAY, SLEEP_HM))
        return _find_result(results, _iso(DAY, SLEEP_HM))

    def _wake_up(self) -> dict:
        results = _poll(self.root, _dt(DAY, "23:20"), _dt(NEXT_DAY, WAKE_HM))
        return _find_result(results, _iso(NEXT_DAY, WAKE_HM))

    # -- 1: the same real half-made box crosses the night ------------------
    def test_01_half_made_box_crosses_real_sleep_and_resumes_only_next_step(self) -> None:
        rt_path, box_before = self._prepare()
        craft_path = _v04_path(self.root)
        craft_bytes_before_sleep = craft_path.read_bytes()
        cut_at = box_before["dividers"][0]["cut_at"]
        divider_id = box_before["dividers"][0]["divider_id"]

        # Real sleep begins. 它只写睡眠账本与身体，不碰同一只纸盒。
        sleep_res = self._go_to_sleep()
        self.assertEqual(sleep_res["primitive"], "sleeping")
        self.assertEqual(sleep_res["llm_calls"], 0)
        self.assertIn(f"sleep_body_bind:{SLEEP_SID}", sleep_res["settled_events"])
        self.assertEqual(
            craft_path.read_bytes(),
            craft_bytes_before_sleep,
            "falling asleep must not advance the real craft",
        )

        ledger_before = _sleep_ledger(self.root)[SLEEP_SID]
        self.assertFalse(ledger_before["settled"])
        self.assertEqual(ledger_before["started_at_iso"], _iso(DAY, SLEEP_HM))
        self.assertEqual(ledger_before["planned_wake_iso"], _iso(NEXT_DAY, WAKE_HM))
        fatigue_before = _fatigue(rt_path)

        # Real morning wake settles the same nocturnal activity.
        wake_res = self._wake_up()
        self.assertNotEqual(wake_res["primitive"], "sleeping")
        self.assertEqual(wake_res["llm_calls"], 0)
        self.assertIn(f"wake_body_settle:{SLEEP_SID}", wake_res["settled_events"])
        ledger_after = _sleep_ledger(self.root)[SLEEP_SID]
        self.assertTrue(ledger_after["settled"])
        self.assertEqual(ledger_after["started_at_iso"], _iso(DAY, SLEEP_HM))
        self.assertEqual(ledger_after["woke_at_iso"], _iso(NEXT_DAY, WAKE_HM))
        self.assertLess(_fatigue(rt_path), fatigue_before, "a real night must lower fatigue")

        # 睡眠没有替她继续：醒来时盒子还在同一道工序、同一块隔板。
        self.assertEqual(
            craft_path.read_bytes(),
            craft_bytes_before_sleep,
            "waking up must not silently continue the craft",
        )
        morning_box = _box(self.root)
        self.assertEqual(morning_box["box_id"], BOX_ID)
        self.assertEqual(morning_box["step"], "divider_cut")
        self.assertEqual(morning_box["dividers_cut"], 1)
        self.assertEqual(morning_box["dividers"][0]["divider_id"], divider_id)
        self.assertEqual(morning_box["dividers"][0]["cut_at"], cut_at)

        # 次晨先读身体与当前事实（真实只读入口，不写盘）。
        wake_iso = _iso(NEXT_DAY, "07:31")
        code, env = dl_view.read_v09_daily_living_view(
            self.root, has_subject_capability=True, now_iso=wake_iso
        )
        self.assertEqual(code, 200, env)
        self.assertEqual(env["llm_calls"], 0)
        self.assertIn("vitals", env["data"])
        self.assertIn("sleepiness_band", env["data"]["vitals"])

        # 同一只盒子经 v0.4 自己的只读投影也还在原处。
        v04_code, v04_env = v04_view.read_v04_neighborhood_view(
            self.root, has_subject_capability=True, now_iso=wake_iso
        )
        self.assertEqual(v04_code, 200, v04_env)
        view_box = v04_env["data"]["craft_bench"]["card_organizer_box"]
        self.assertEqual(view_box["box_id"], BOX_ID)
        self.assertEqual(view_box["step"], "divider_cut")
        self.assertEqual(view_box["dividers"][0]["divider_id"], divider_id)

        # 普通候选：接着做同一只盒子，和先做别的事同时存在。
        collected = bridge.collect_v02_v03_loop_candidates(
            self.root, now_iso=wake_iso
        )
        self.assertEqual(collected["llm_calls"], 0)
        descs = _descriptors(collected)
        self.assertIn(CRAFT_REF, descs, "the same real box must reappear as an ordinary option")
        craft_desc = descs[CRAFT_REF]
        self.assertEqual(craft_desc["action_family"], "advance_home_craft")
        self.assertEqual(craft_desc["v04_action"], "craft_paper_or_box")
        self.assertEqual(craft_desc["v04_payload"]["target_step"], NEXT_STEP)
        families = {str(d.get("action_family")) for d in descs.values()}
        self.assertTrue(
            {"drink_warm_water", "meaningless_idle", "elastic_day_direction"} & families,
            f"doing something else first must also be offered, got {sorted(families)}",
        )
        self.assertEqual(
            craft_path.read_bytes(),
            craft_bytes_before_sleep,
            "collecting ordinary options must not execute the craft",
        )
        self.assertEqual(_trial_fitted_receipts(self.root), [])

        # 受控选择器明确选「继续」——不是自然模型主动选择，也不是睡眠替她做的。
        event = bridge.v02_v03_round_event_for_selected_candidate(
            collected, CRAFT_REF, now_iso=wake_iso, decision_id="craft-sleep-resume"
        )
        self.assertIsNotNone(event, CRAFT_REF)
        settled = bridge.settle_v02_v03_round_consequences(
            self.root, event, now_iso=wake_iso
        )
        self.assertEqual(settled.get("status"), "APPLIED", settled)
        self.assertEqual(settled.get("llm_calls"), 0)
        self.assertIn("v04_neighborhood", settled.get("slices_updated") or [])

        # 真实 owner 只完成下一道工序：同一只盒子、同一块隔板、同一刀口时刻。
        after = _box(self.root)
        self.assertEqual(after["box_id"], BOX_ID)
        self.assertEqual(after["step"], NEXT_STEP)
        self.assertNotEqual(after["step"], "finished")
        self.assertEqual(after["dividers_cut"], 1)
        self.assertEqual(after["dividers"][0]["divider_id"], divider_id)
        self.assertEqual(after["dividers"][0]["cut_at"], cut_at)
        self.assertEqual(len(_trial_fitted_receipts(self.root)), 1)

    # -- 2: not choosing it is not recorded as continuing it ---------------
    def test_02_not_choosing_continuation_does_not_advance_the_box(self) -> None:
        _rt_path, box_before = self._prepare()
        craft_path = _v04_path(self.root)
        craft_bytes = craft_path.read_bytes()
        cut_at = box_before["dividers"][0]["cut_at"]
        divider_id = box_before["dividers"][0]["divider_id"]

        self._go_to_sleep()
        self._wake_up()
        self.assertEqual(craft_path.read_bytes(), craft_bytes)

        wake_iso = _iso(NEXT_DAY, "07:31")
        collected = bridge.collect_v02_v03_loop_candidates(self.root, now_iso=wake_iso)
        self.assertIn(CRAFT_REF, _descriptors(collected))

        # 她这一早上没选它：候选可见，但没有任何「继续」被记成已发生。
        self.assertEqual(_trial_fitted_receipts(self.root), [])
        still = _box(self.root)
        self.assertEqual(still["step"], "divider_cut")
        self.assertEqual(still["dividers_cut"], 1)
        self.assertEqual(still["dividers"][0]["divider_id"], divider_id)
        self.assertEqual(still["dividers"][0]["cut_at"], cut_at)

        # 过一会儿仍是普通可选；延后不是拒绝，也没有人替她做掉。
        later_iso = _iso(NEXT_DAY, "07:45")
        later = bridge.collect_v02_v03_loop_candidates(self.root, now_iso=later_iso)
        self.assertIn(CRAFT_REF, _descriptors(later))
        self.assertEqual(_trial_fitted_receipts(self.root), [])
        self.assertEqual(craft_path.read_bytes(), craft_bytes)
        self.assertEqual(_box(self.root)["step"], "divider_cut")

    # -- 3: re-reading the same morning is zero-write and stable ----------
    def test_03_rereading_the_same_morning_is_idempotent(self) -> None:
        _rt_path, _box_before = self._prepare()
        craft_path = _v04_path(self.root)
        self._go_to_sleep()
        self._wake_up()

        craft_bytes = craft_path.read_bytes()
        revision_before = int(_v04_state(self.root)["revision"])
        state_path = routine.daily_living_state_path(self.root)
        daily_revision_before = int(_read_json(state_path)["revision"])
        wake_iso = _iso(NEXT_DAY, "07:31")

        candidate_refs: list[tuple[str, ...]] = []
        for _ in range(3):
            code, _env = dl_view.read_v09_daily_living_view(
                self.root, has_subject_capability=True, now_iso=wake_iso
            )
            self.assertEqual(code, 200)
            v04_code, _v04_env = v04_view.read_v04_neighborhood_view(
                self.root, has_subject_capability=True, now_iso=wake_iso
            )
            self.assertEqual(v04_code, 200)
            collected = bridge.collect_v02_v03_loop_candidates(
                self.root, now_iso=wake_iso
            )
            self.assertEqual(collected["llm_calls"], 0)
            candidate_refs.append(
                tuple(
                    sorted(
                        str(c.get("candidate_id") or "")
                        for c in (collected.get("candidates") or [])
                    )
                )
            )

        self.assertEqual(craft_path.read_bytes(), craft_bytes, "re-reading must not touch the box")
        self.assertEqual(int(_v04_state(self.root)["revision"]), revision_before)
        self.assertEqual(int(_read_json(state_path)["revision"]), daily_revision_before)
        self.assertEqual(len(set(candidate_refs)), 1, "the same morning must yield the same options")
        self.assertEqual(_trial_fitted_receipts(self.root), [])
        self.assertIsNone(
            routine.tick_daily_living_routine(self.root, now_iso=_iso(NEXT_DAY, "07:32"))
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
