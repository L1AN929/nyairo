#!/usr/bin/env python3
"""0.2 重启 + 0.3 第 33/37 篇：同一个下午，换进程再打开还是同一个人、同一份事实。

这条验收只证明一件此前没被跨进程证明的事：一个下午走到公园长椅、坐下开恢复、
把一杯水量好、把同一只纸盒裁到一半之后，**进程关掉再开**（不是 fixture 重新
初始化），盘上留下的仍然是同一个世界、同一个地点、同一件湿外套、同一段恢复、
同一份水和同一只纸盒的同一道切口；随后还能用普通候选把这小段日常接下去，再关掉、
再用第三个进程打开，确认没有重复扣水、也没有重复恢复。

进程分工（同一份 ``TemporaryDirectory`` 存档，``home`` 路径完全相同）：

* 父测试：只建盘（``prepare_instance``）并起三个子进程；``home`` 由父进程的
  ``TemporaryDirectory`` 持有，最后一个进程结束后必须被删掉。
* A：普通 owner/日常入口推进到清晰断点——毛毛雨、干外套、柠檬水、裁第一刀、
  真的走到公园、坐下、开恢复、按会话经过时间恢复一段——然后正常 ``shutdown``。
* B：同一 ``home/config`` 冷启动 ``WorldBodyService``，只读验证 A 留下的事实，
  再用普通候选停恢复、起身、走回家、喝掉一份水、接回同一只纸盒的下一道工序，
  正常关闭。B 不调用 ``init_instance``，不写任何预设最终值。
* C：再次冷启动同一存档，确认 B 之后的身体、物件与手作原样，水和恢复都没有被
  重复执行。

位置仍只有原生 ``world_journey`` 一个权威（复用主测试的既定旅程），不拿 v04
同名地物冒充；全程零真实产品模型。

Run（WSL/POSIX）::

    python3 -B -m unittest tests.test_body_one_afternoon_after_reopen -v
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import traceback
import unittest
from datetime import timedelta
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
for _entry in (
    str(ROOT),
    str(ROOT / "components"),
    str(ROOT / "components" / "life" / "scripts"),
    str(ROOT / "components" / "world" / "scripts"),
    str(ROOT / "components" / "world" / "service"),
    str(ROOT / "components" / "world" / "service" / "bridge"),
    str(ROOT / "components" / "phone"),
    str(ROOT / "tests"),
):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

import test_body_walk_rest_resume_one_afternoon as afternoon  # noqa: E402

_POSIX = afternoon._POSIX
_POSIX_REASON = "真实 World/Body owner 需要 POSIX：%s" % (
    afternoon._IMPORT_ERROR or "nt"
)

_REPORT_PREFIX = "REPORT "
_STAGES = ("a", "b", "c")


def _walk_out(f: afternoon._AfternoonFixture, case: unittest.TestCase) -> None:
    """Reuse the main test's native journey hops (one location authority)."""

    case.assertEqual(f.place(), "home")
    f.clock.now += timedelta(minutes=5)
    f.travel("reading_point")
    case.assertEqual(f.place(), "reading_point")
    f.clock.now += timedelta(minutes=2)
    f.travel("park")
    case.assertEqual(f.place(), "park")
    f.clock.now += timedelta(minutes=1)
    f.travel("street_corner")
    f.clock.now += timedelta(minutes=1)
    f.travel("park")
    case.assertEqual(f.place(), "park")


def _walk_home(f: afternoon._AfternoonFixture, case: unittest.TestCase) -> dict:
    f.clock.now += timedelta(minutes=1)
    settled = f.travel("home")
    case.assertEqual(f.place(), "home")
    return settled


def _open(root: Path, now, case: unittest.TestCase) -> afternoon._AfternoonFixture:
    """Open the same save without initializing anything."""

    return afternoon._AfternoonFixture(
        case=case, root=root, now=now, initialize=False
    )


def _stage_a(root: Path, _previous: dict, case: unittest.TestCase) -> dict:
    f = _open(root, afternoon.T0, case)
    try:
        now = afternoon.T0
        f.set_drizzle(now=now)
        f.wear_dry_coat(now=now)
        f.introduce_drink(now=now, portions=2)
        f.clock.now = now + timedelta(minutes=1)
        box_before = f.cut_one_divider(now=f.clock.now)
        case.assertEqual(box_before["box_id"], afternoon.BOX_ID)
        case.assertEqual(box_before["step"], "divider_cut")
        case.assertEqual(box_before["dividers_cut"], 1)
        divider_id = box_before["dividers"][0]["divider_id"]
        cut_at = box_before["dividers"][0]["cut_at"]

        _walk_out(f, case)
        walked = f.garment()
        case.assertEqual(walked["garment_id"], afternoon.GARMENT_ID)
        case.assertEqual(walked["state"], "wear")
        case.assertEqual(walked["dryness"], "damp")
        case.assertEqual(
            walked["dampness_source"], "verified_outdoor_rain_exposure"
        )
        tired = f.fatigue()
        case.assertGreater(tired, afternoon.br.RECOVERY_OPEN_FATIGUE)

        sit_desc, _ = f.choose_seat_body_action(
            afternoon.SEAT_REST_REF, now=f.clock.now,
            decision_id="reopen-a-sit",
        )
        case.assertEqual(sit_desc["ordinary_body_action"], "sit")
        rest_desc, _ = f.choose_seat_body_action(
            afternoon.SEAT_REST_REF, now=f.clock.now,
            decision_id="reopen-a-rest",
        )
        case.assertEqual(rest_desc["ordinary_body_action"], "rest")
        case.assertEqual(f.recovery()["state"], "active")
        f.tick_after(10 * 60)
        f.tick_after(10 * 60)
        case.assertLess(f.fatigue(), tired)

        drink = f.drink()
        box = f.box()
        case.assertEqual(drink["object_id"], afternoon.DRINK_ID)
        case.assertEqual(drink["portions_left"], 2)
        case.assertEqual(box["step"], "divider_cut")
        return {
            "stage": "a",
            "pid": os.getpid(),
            "home": str(Path(f.home).resolve()),
            "clock": afternoon._iso(f.clock.now),
            "world_id": f.world_id,
            "place": f.place(),
            "pose": f.pose(),
            "garment": f.garment(),
            "fatigue": f.fatigue(),
            "recovery": f.recovery(),
            "thirst": f.thirst(),
            "drink_id": drink["object_id"],
            "drink_portions": drink["portions_left"],
            "box_id": box["box_id"],
            "box_step": box["step"],
            "dividers_cut": box["dividers_cut"],
            "divider_id": divider_id,
            "cut_at": cut_at,
        }
    finally:
        f.close()


def _stage_b(root: Path, previous: dict, case: unittest.TestCase) -> dict:
    now = afternoon._parse_ts(previous["clock"])
    f = _open(root, now, case)
    try:
        # -- the breakpoint survived the process boundary ------------------
        case.assertEqual(f.world_id, previous["world_id"])
        case.assertEqual(f.place(), "park")
        garment = f.garment()
        case.assertEqual(garment["garment_id"], previous["garment"]["garment_id"])
        case.assertEqual(garment["state"], previous["garment"]["state"])
        case.assertEqual(garment["dryness"], "damp")
        case.assertEqual(garment["dryness"], previous["garment"]["dryness"])
        case.assertEqual(garment["dampness_source"], "verified_outdoor_rain_exposure")
        case.assertEqual(f.recovery()["state"], "active")
        case.assertAlmostEqual(f.fatigue(), previous["fatigue"], places=6)

        drink = f.drink()
        case.assertEqual(drink["object_id"], previous["drink_id"])
        case.assertEqual(drink["portions_left"], 2)
        case.assertEqual(drink["portions_left"], previous["drink_portions"])

        box = f.box()
        case.assertEqual(box["box_id"], previous["box_id"])
        case.assertEqual(box["step"], "divider_cut")
        case.assertEqual(box["dividers_cut"], previous["dividers_cut"])
        case.assertEqual(box["dividers"][0]["divider_id"], previous["divider_id"])
        case.assertEqual(box["dividers"][0]["cut_at"], previous["cut_at"])

        # -- resume a short ordinary stretch -------------------------------
        stop_desc, _ = f.choose_seat_body_action(
            afternoon.SEAT_REST_REF, now=f.clock.now,
            decision_id="reopen-b-stop",
        )
        case.assertEqual(stop_desc["ordinary_body_action"], "stop")
        case.assertNotEqual(f.recovery()["state"], "active")
        f.stand()
        _walk_home(f, case)

        collected = f.collect(now=f.clock.now)
        descs = f.descriptors(collected)
        case.assertIn(afternoon.DRINK_REF, descs)
        case.assertIn(afternoon.CRAFT_REF, descs)

        before_thirst = f.thirst()
        drank = f.choose(
            collected, afternoon.DRINK_REF, now=f.clock.now,
            decision_id="reopen-b-drink",
        )
        case.assertEqual(drank["status"], "APPLIED", drank)
        case.assertEqual(f.drink()["portions_left"], 1)
        case.assertAlmostEqual(
            f.thirst(), before_thirst - afternoon.THIRST_RELIEF, places=4
        )
        f.tick_after(0)
        case.assertAlmostEqual(
            f.thirst(), before_thirst - afternoon.THIRST_RELIEF, places=4
        )

        before_box = f.box()
        resumed = f.choose(
            f.collect(now=f.clock.now), afternoon.CRAFT_REF, now=f.clock.now,
            decision_id="reopen-b-craft",
        )
        case.assertEqual(resumed["status"], "APPLIED", resumed)
        after_box = f.box()
        case.assertEqual(after_box["box_id"], previous["box_id"])
        case.assertEqual(before_box["step"], "divider_cut")
        case.assertEqual(after_box["step"], "trial_fitted")
        case.assertEqual(after_box["dividers_cut"], 1)
        case.assertEqual(after_box["dividers"][0]["divider_id"], previous["divider_id"])
        case.assertEqual(after_box["dividers"][0]["cut_at"], previous["cut_at"])

        drink = f.drink()
        box = f.box()
        return {
            "stage": "b",
            "pid": os.getpid(),
            "home": str(Path(f.home).resolve()),
            "clock": afternoon._iso(f.clock.now),
            "world_id": f.world_id,
            "place": f.place(),
            "garment": f.garment(),
            "fatigue": f.fatigue(),
            "recovery": f.recovery(),
            "thirst": f.thirst(),
            "drink_id": drink["object_id"],
            "drink_portions": drink["portions_left"],
            "box_id": box["box_id"],
            "box_step": box["step"],
            "dividers_cut": box["dividers_cut"],
            "divider_id": box["dividers"][0]["divider_id"],
            "cut_at": box["dividers"][0]["cut_at"],
        }
    finally:
        f.close()


def _stage_c(root: Path, previous: dict, case: unittest.TestCase) -> dict:
    now = afternoon._parse_ts(previous["clock"])
    f = _open(root, now, case)
    try:
        # -- nothing was replayed or re-applied on reopen ------------------
        case.assertEqual(f.world_id, previous["world_id"])
        case.assertEqual(f.place(), previous["place"])
        case.assertEqual(previous["place"], "home")

        case.assertNotEqual(f.recovery()["state"], "active")
        case.assertEqual(f.recovery()["state"], previous["recovery"]["state"])
        case.assertAlmostEqual(f.fatigue(), previous["fatigue"], places=6)

        garment = f.garment()
        case.assertEqual(garment["garment_id"], previous["garment"]["garment_id"])
        case.assertEqual(garment["dryness"], "damp")
        case.assertEqual(garment["dryness"], previous["garment"]["dryness"])
        case.assertEqual(garment["dampness_source"], "verified_outdoor_rain_exposure")

        # one portion was really drunk in B; reopen must not deduct again.
        drink = f.drink()
        case.assertEqual(drink["object_id"], previous["drink_id"])
        case.assertEqual(drink["portions_left"], 1)
        case.assertEqual(drink["portions_left"], previous["drink_portions"])
        case.assertAlmostEqual(f.thirst(), previous["thirst"], places=4)

        box = f.box()
        case.assertEqual(box["box_id"], previous["box_id"])
        case.assertEqual(box["step"], "trial_fitted")
        case.assertEqual(box["dividers_cut"], 1)
        case.assertEqual(box["dividers"][0]["divider_id"], previous["divider_id"])
        case.assertEqual(box["dividers"][0]["cut_at"], previous["cut_at"])

        return {
            "stage": "c",
            "pid": os.getpid(),
            "home": str(Path(f.home).resolve()),
            "clock": afternoon._iso(f.clock.now),
            "world_id": f.world_id,
            "place": f.place(),
            "garment": f.garment(),
            "fatigue": f.fatigue(),
            "recovery": f.recovery(),
            "thirst": f.thirst(),
            "drink_id": drink["object_id"],
            "drink_portions": drink["portions_left"],
            "box_id": box["box_id"],
            "box_step": box["step"],
            "dividers_cut": box["dividers_cut"],
            "divider_id": box["dividers"][0]["divider_id"],
            "cut_at": box["dividers"][0]["cut_at"],
        }
    finally:
        f.close()


_STAGE_FUNCS = {"a": _stage_a, "b": _stage_b, "c": _stage_c}


def _run_stage_cli(argv: list[str]) -> int:
    stage = argv[0]
    root = Path(argv[1])
    previous = json.loads(argv[2]) if len(argv) > 2 else {}
    case = unittest.TestCase()
    try:
        report = _STAGE_FUNCS[stage](root, previous, case)
    except Exception:  # noqa: BLE001 - child reports and exits non-zero
        traceback.print_exc()
        return 1
    print(_REPORT_PREFIX + json.dumps(report, ensure_ascii=True), flush=True)
    return 0


class BodyOneAfternoonAfterReopenTest(unittest.TestCase):
    def setUp(self) -> None:
        if not _POSIX:
            raise unittest.SkipTest(_POSIX_REASON)

    def test_one_afternoon_survives_two_fresh_processes(self) -> None:
        script = str(Path(__file__).resolve())
        with tempfile.TemporaryDirectory(prefix="one-afternoon-reopen-") as tmp:
            root = Path(tmp)
            afternoon.prepare_instance(root)
            expected_home = str((root / "home").resolve())

            reports: list[dict[str, Any]] = []
            previous: dict = {}
            for stage in _STAGES:
                proc = subprocess.run(
                    [sys.executable, "-B", script, stage, str(root),
                     json.dumps(previous)],
                    cwd=str(ROOT),
                    text=True,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    timeout=900,
                )
                self.assertEqual(
                    proc.returncode, 0,
                    "stage %s failed\nSTDOUT:\n%s\nSTDERR:\n%s"
                    % (stage, proc.stdout, proc.stderr),
                )
                lines = [
                    line for line in proc.stdout.splitlines()
                    if line.startswith(_REPORT_PREFIX)
                ]
                self.assertTrue(lines, "stage %s produced no report:\n%s"
                                % (stage, proc.stdout))
                previous = json.loads(lines[-1][len(_REPORT_PREFIX):])
                reports.append(previous)
                self.assertEqual(previous["stage"], stage)
                self.assertEqual(previous["home"], expected_home)
                print(
                    "stage %s: pid=%s home=%s place=%s recovery=%s "
                    "drink=%s box=%s"
                    % (
                        stage,
                        previous["pid"],
                        previous["home"],
                        previous["place"],
                        previous["recovery"]["state"],
                        previous["drink_portions"],
                        previous["box_step"],
                    ),
                    flush=True,
                )

            # Three separate interpreters opened the one real save.
            pids = [int(report["pid"]) for report in reports]
            self.assertEqual(len(pids), 3)
            self.assertEqual(len(set(pids)), 3, pids)
            self.assertNotIn(os.getpid(), pids)
            self.assertEqual(
                {report["world_id"] for report in reports},
                {reports[0]["world_id"]},
            )
            self.assertEqual(
                {report["home"] for report in reports}, {expected_home}
            )

            # A left an open recovery at the park; B really resumed it, walked
            # home, drank exactly one portion and advanced the same box; C saw
            # all of it once.
            self.assertEqual(reports[0]["place"], "park")
            self.assertEqual(reports[0]["recovery"]["state"], "active")
            self.assertEqual(reports[1]["place"], "home")
            self.assertEqual(reports[1]["drink_portions"], 1)
            self.assertEqual(reports[1]["box_step"], "trial_fitted")
            self.assertEqual(reports[2]["drink_portions"], 1)
            self.assertEqual(reports[2]["box_step"], "trial_fitted")
            self.assertEqual(reports[2]["divider_id"], reports[0]["divider_id"])
            self.assertEqual(reports[2]["cut_at"], reports[0]["cut_at"])

        # The temporary instance is gone once the last process has exited.
        self.assertFalse(Path(tmp).exists(), tmp)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] in _STAGE_FUNCS:
        sys.exit(_run_stage_cli(sys.argv[1:]))
    unittest.main(verbosity=2)
