#!/usr/bin/env python3
"""0.3 Ch.33/37 + 0.4 天气身体切片：淋着雨出门、回家、普通选择挂起同一件潮外衣，
进程重启后继续按衣物 owner 的 elapsed 规则变干，同一只纸盒的手作仍能接下去。

这条验收只新增「同一份真实实例盘跨三个独立进程」这一段体验，不重复已经绿过的
饮水、坐休、窗边眩光行为：

* 位置只有一个权威：原生 World 的 ``world_journey``（``accept_journey`` /
  ``advance_journey``），每一段 MOVE 都经 ``WorldBodyService.act`` 提交，到达由
  owner 自己的 travel 记录兑现；不拿 v0.4 同名地物冒充位置。
* 湿衣只来自真实旅行：每段抵达时 ``AutonomousLifeCycle.settle_world_journey``
  按 owner 已确认段的露天秒数调用 ``record_outdoor_weather_exposure``；测试一次都
  不直接调用那个入口，也不把 ``wet`` 写进文件。
* 挂衣只走普通候选：``collect_v02_v03_loop_candidates`` 在家/门廊范围给出
  ``v03_body_care:hang_outerwear``，经 ``v02_v03_round_event_for_selected_candidate``
  选中、``settle_v02_v03_round_consequences`` 结算；测试不预置挂衣结果。
* 干燥只按挂衣自己的 ``drying.started_at`` 跨 ``somatic_comfort_view.DRYING_SECONDS``
  推导；重启只重新打开同一份存档，不重写任何最终值。

进程分工（同一份父 ``TemporaryDirectory`` 存档，``home`` 路径完全相同）：

* 父测试：只建临时目录并起 A/B/C 三个子进程；三个 PID 必须不同，最后一个进程
  结束后目录必须被删掉。
* A：初始化盘、下午毛毛雨、穿干外套、对真实纸盒裁一块，再走同一原生旅程去公园、
  回家。结束时断言同一 ``coat_id`` 已被真实旅程记成 damp、来源是
  ``verified_outdoor_rain_exposure``、人在 home、手作停在 ``divider_cut``，然后
  正常 ``shutdown``。
* B：同一 home/config 冷启动，验证衣物仍 damp；在家普通候选里出现挂衣，提交并
  复查同一 ``garment_id`` 已挂起、身体不再穿湿衣、body/作品未丢。挂衣自己的
  ``started_at`` 就是冷却起点。
* C：再换一个进程，延后正好 ``DRYING_SECONDS`` 打开同一实例，验证同一外衣由
  owner 派生为 dry、挂起/可达位置保持、身体不穿湿外衣、作品 ID/切口时刻未变，
  且同一只纸盒的下一道工序仍能从日常候选继续。

Run（WSL/POSIX）::

    python3 -B -m unittest tests.test_body_rain_return_hang_and_dry_restart -v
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
from components.phone import somatic_comfort_view as somatic  # noqa: E402

_POSIX = afternoon._POSIX
_POSIX_REASON = "真实 World/Body owner 需要 POSIX：%s" % (
    afternoon._IMPORT_ERROR or "nt"
)

_REPORT_PREFIX = "REPORT "
_STAGES = ("a", "b", "c")

HANG_REF = "v03_body_care:hang_outerwear"
HANG_POSITION_CN = "玄关挂钩"
VERIFIED_SOURCE = "verified_outdoor_rain_exposure"


# ---------------------------------------------------------------------------
# shared helpers
# ---------------------------------------------------------------------------
def _open(root: Path, now: Any, case: unittest.TestCase) -> Any:
    """Open the same real save without initializing anything."""

    return afternoon._AfternoonFixture(
        case=case, root=root, now=now, initialize=False
    )


def _walk_out(f: Any, case: unittest.TestCase) -> None:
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


def _walk_home(f: Any, case: unittest.TestCase) -> dict[str, Any]:
    f.clock.now += timedelta(minutes=1)
    settled = f.travel("home")
    case.assertEqual(f.place(), "home")
    return settled


def _dressed(f: Any, now: Any, case: unittest.TestCase) -> dict[str, Any]:
    """The v0.4 body/weather projection, read from the same save (zero-write)."""

    code, body = afternoon.read_v04_neighborhood_view(
        f.home, has_subject_capability=True, now_iso=afternoon._iso(now)
    )
    case.assertEqual(code, 200, body)
    return dict(body["data"]["weather_and_ground"]["body_dressed"])


def _box_facts(box: dict[str, Any]) -> dict[str, Any]:
    dividers = list(box.get("dividers") or [])
    first = dict(dividers[0]) if dividers else {}
    return {
        "box_id": box.get("box_id"),
        "step": box.get("step"),
        "dividers_cut": box.get("dividers_cut"),
        "divider_id": first.get("divider_id"),
        "cut_at": first.get("cut_at"),
    }


def _assert_box_matches(case: unittest.TestCase, box: dict[str, Any],
                        previous: dict[str, Any]) -> None:
    facts = _box_facts(box)
    case.assertEqual(facts["box_id"], previous["box_id"])
    case.assertEqual(facts["step"], previous["box_step"])
    case.assertEqual(facts["dividers_cut"], previous["dividers_cut"])
    case.assertEqual(facts["divider_id"], previous["divider_id"])
    case.assertEqual(facts["cut_at"], previous["cut_at"])


# ---------------------------------------------------------------------------
# stage A: initialize, get rained on for real, come home, stop at the craft
# ---------------------------------------------------------------------------
def _stage_a(root: Path, _previous: dict, case: unittest.TestCase) -> dict[str, Any]:
    f = afternoon._AfternoonFixture(
        case=case, root=root, now=afternoon.T0, initialize=True
    )
    try:
        now = afternoon.T0
        f.set_drizzle(now=now)
        f.wear_dry_coat(now=now)
        dry = f.garment()
        case.assertEqual(dry["garment_id"], afternoon.GARMENT_ID)
        case.assertEqual(dry["state"], "wear")
        case.assertEqual(dry["dryness"], "dry")

        # One real cut on the real paper box, so the work has a persisted breakpoint.
        f.clock.now = now + timedelta(minutes=1)
        box_before = f.cut_one_divider(now=f.clock.now)
        facts = _box_facts(box_before)
        case.assertEqual(facts["box_id"], afternoon.BOX_ID)
        case.assertEqual(facts["step"], "divider_cut")
        case.assertEqual(facts["dividers_cut"], 1)
        case.assertTrue(facts["divider_id"])
        case.assertTrue(facts["cut_at"])

        # Real native journey out and back.  The test never calls the exposure
        # entry itself: the arrival settlement does, from the owner's own segments.
        _walk_out(f, case)
        at_park = f.garment()
        case.assertEqual(at_park["garment_id"], afternoon.GARMENT_ID)
        case.assertEqual(at_park["state"], "wear")
        case.assertEqual(at_park["dryness"], "damp")
        case.assertEqual(at_park["dampness_source"], VERIFIED_SOURCE)

        settled = _walk_home(f, case)
        exposure = dict(settled.get("outdoor_weather_exposure") or {})
        case.assertTrue(exposure.get("exposed"), settled)
        case.assertEqual(exposure.get("weather"), "drizzle", exposure)
        case.assertEqual(exposure.get("dryness"), "damp", exposure)
        case.assertEqual(exposure.get("dampness_source"), VERIFIED_SOURCE, exposure)
        case.assertGreaterEqual(
            float(exposure.get("duration_seconds") or 0.0), 180.0, exposure
        )

        garment = f.garment()
        case.assertEqual(garment["garment_id"], afternoon.GARMENT_ID)
        case.assertEqual(garment["state"], "wear")
        case.assertEqual(garment["dryness"], "damp")
        case.assertEqual(garment["dampness_source"], VERIFIED_SOURCE)
        case.assertEqual(f.place(), "home")

        box = f.box()
        case.assertEqual(_box_facts(box), facts)

        return {
            "stage": "a",
            "pid": os.getpid(),
            "home": str(Path(f.home).resolve()),
            "world_id": f.world_id,
            "clock": afternoon._iso(f.clock.now),
            "place": f.place(),
            "garment": garment,
            "fatigue": f.fatigue(),
            "box_id": facts["box_id"],
            "box_step": facts["step"],
            "dividers_cut": facts["dividers_cut"],
            "divider_id": facts["divider_id"],
            "cut_at": facts["cut_at"],
            "llm_calls": 0,
        }
    finally:
        f.close()


# ---------------------------------------------------------------------------
# stage B: fresh process, same damp coat, hang it through the ordinary choice
# ---------------------------------------------------------------------------
def _stage_b(root: Path, previous: dict, case: unittest.TestCase) -> dict[str, Any]:
    now = afternoon._parse_ts(previous["clock"]) + timedelta(minutes=2)
    f = _open(root, now, case)
    try:
        case.assertEqual(str(Path(f.home).resolve()), previous["home"])
        case.assertEqual(f.world_id, previous["world_id"])
        case.assertEqual(f.place(), "home")

        # The breakpoint survived the process boundary: same coat, still damp.
        garment = f.garment()
        case.assertEqual(garment["garment_id"], previous["garment"]["garment_id"])
        case.assertEqual(garment["state"], "wear")
        case.assertEqual(garment["dryness"], "damp")
        case.assertEqual(garment["dampness_source"], VERIFIED_SOURCE)
        # The body owner settles elapsed time on reopen, so fatigue is continuous
        # (not byte-identical); the body itself is still there.
        case.assertAlmostEqual(f.fatigue(), previous["fatigue"], delta=0.02)
        case.assertGreater(f.fatigue(), 0.0)
        _assert_box_matches(case, f.box(), previous)

        # The ordinary home choice really emits the hang clue, naming this coat.
        collected = f.collect(now=now)
        descs = f.descriptors(collected)
        case.assertIn(HANG_REF, descs)
        desc = dict(descs[HANG_REF])
        case.assertEqual(desc["garment_id"], afternoon.GARMENT_ID)
        case.assertEqual(desc["garment_dryness"], "damp")
        case.assertEqual(desc["hang_position"], HANG_POSITION_CN)
        case.assertFalse(desc["requires_outing"])

        event = afternoon.bridge.v02_v03_round_event_for_selected_candidate(
            collected, HANG_REF, now_iso=afternoon._iso(now),
            decision_id="rain-return-b-hang",
        )
        case.assertIsNotNone(event)
        case.assertEqual(event["action_kind"], "HANG_OUTERWEAR", event)
        case.assertEqual(event["garment_id"], afternoon.GARMENT_ID, event)
        case.assertEqual(event["hang_position"], HANG_POSITION_CN, event)

        settled = afternoon.bridge.settle_v02_v03_round_consequences(
            f.home, event, now_iso=afternoon._iso(now)
        )
        case.assertEqual(settled.get("status"), "APPLIED", settled)
        case.assertIn("hang_outerwear", settled.get("details") or {}, settled)
        case.assertEqual(settled.get("llm_calls"), 0, settled)

        after = f.garment()
        case.assertEqual(after["garment_id"], afternoon.GARMENT_ID)
        case.assertEqual(after["state"], "hang")
        case.assertEqual(after["dryness"], "damp")
        case.assertEqual(after["dampness_source"], VERIFIED_SOURCE)
        case.assertEqual(after["hang_position"], HANG_POSITION_CN)
        started_at = str((after.get("drying") or {}).get("started_at") or "")
        case.assertEqual(
            afternoon._parse_ts(started_at), afternoon._parse_ts(afternoon._iso(now))
        )
        case.assertEqual(
            (after.get("drying") or {}).get("total_seconds"),
            somatic.DRYING_SECONDS,
        )

        # The body no longer carries wet outerwear; the hanging coat is reachable.
        dressed = _dressed(f, now, case)
        out = dict(dressed["outerwear"])
        case.assertFalse(out["on_body"])
        case.assertEqual(out["state"], "hang")
        case.assertTrue(out["hanging"])
        case.assertTrue(out["hanging_reachable_here"])
        case.assertEqual(out["garment_id"], afternoon.GARMENT_ID)
        case.assertEqual(out["hang_position"], HANG_POSITION_CN)
        case.assertFalse(dressed["body"]["wearing_wet_outerwear"])

        # Nothing about the work or the body was lost by hanging the coat.
        _assert_box_matches(case, f.box(), previous)

        return {
            "stage": "b",
            "pid": os.getpid(),
            "home": str(Path(f.home).resolve()),
            "world_id": f.world_id,
            "clock": afternoon._iso(f.clock.now),
            "place": f.place(),
            "garment": after,
            "hang_started_at": started_at,
            "derived_dryness": out["dryness"],
            "fatigue": f.fatigue(),
            "box_id": previous["box_id"],
            "box_step": previous["box_step"],
            "dividers_cut": previous["dividers_cut"],
            "divider_id": previous["divider_id"],
            "cut_at": previous["cut_at"],
            "llm_calls": settled.get("llm_calls"),
        }
    finally:
        f.close()


# ---------------------------------------------------------------------------
# stage C: another fresh process, past DRYING_SECONDS, resume the same box
# ---------------------------------------------------------------------------
def _stage_c(root: Path, previous: dict, case: unittest.TestCase) -> dict[str, Any]:
    anchor = afternoon._parse_ts(previous["hang_started_at"])
    now = anchor + timedelta(seconds=somatic.DRYING_SECONDS)
    f = _open(root, now, case)
    try:
        case.assertEqual(str(Path(f.home).resolve()), previous["home"])
        case.assertEqual(f.world_id, previous["world_id"])
        case.assertEqual(f.place(), "home")
        case.assertGreaterEqual(
            (now - anchor).total_seconds(), float(somatic.DRYING_SECONDS)
        )

        # Same coat identity, still hung: the owner's elapsed rule derives it dry
        # without any editor write or a second rain exposure.
        raw = f.garment()
        case.assertEqual(raw["garment_id"], previous["garment"]["garment_id"])
        case.assertEqual(raw["state"], "hang")
        case.assertEqual(raw["hang_position"], HANG_POSITION_CN)
        case.assertEqual(raw["dampness_source"], VERIFIED_SOURCE)

        dressed = _dressed(f, now, case)
        out = dict(dressed["outerwear"])
        case.assertEqual(out["garment_id"], previous["garment"]["garment_id"])
        case.assertEqual(out["state"], "hang")
        case.assertEqual(out["dryness"], "dry")
        case.assertEqual((out.get("drying") or {}).get("remaining_seconds"), 0)
        case.assertFalse(out["on_body"])
        case.assertTrue(out["hanging"])
        case.assertTrue(out["hanging_reachable_here"])
        case.assertEqual(out["hang_position"], HANG_POSITION_CN)
        case.assertFalse(dressed["body"]["wearing_wet_outerwear"])

        # The same box, the same cut identity and time; the next step is still an
        # ordinary daily choice, and it really advances only that one step.
        box_before = f.box()
        _assert_box_matches(case, box_before, previous)
        collected = f.collect(now=now)
        descs = f.descriptors(collected)
        case.assertNotIn(HANG_REF, descs)
        case.assertIn(afternoon.CRAFT_REF, descs)

        resumed = f.choose(
            collected, afternoon.CRAFT_REF, now=now,
            decision_id="rain-return-c-resume-craft",
        )
        case.assertEqual(resumed.get("status"), "APPLIED", resumed)
        case.assertEqual(resumed.get("llm_calls"), 0, resumed)

        box_after = f.box()
        case.assertEqual(box_after["box_id"], previous["box_id"])
        case.assertEqual(box_after["step"], "trial_fitted")
        case.assertEqual(box_after["dividers_cut"], previous["dividers_cut"])
        case.assertEqual(
            box_after["dividers"][0]["divider_id"], previous["divider_id"]
        )
        case.assertEqual(box_after["dividers"][0]["cut_at"], previous["cut_at"])

        # Reading and resuming never re-consumed the garment.
        after = f.garment()
        case.assertEqual(after["garment_id"], previous["garment"]["garment_id"])
        case.assertEqual(after["state"], "hang")

        return {
            "stage": "c",
            "pid": os.getpid(),
            "home": str(Path(f.home).resolve()),
            "world_id": f.world_id,
            "clock": afternoon._iso(f.clock.now),
            "place": f.place(),
            "garment": after,
            "derived_dryness": out["dryness"],
            "drying_remaining_seconds": (out.get("drying") or {}).get(
                "remaining_seconds"
            ),
            "elapsed_since_hang_seconds": (now - anchor).total_seconds(),
            "box_id": previous["box_id"],
            "box_step_before": previous["box_step"],
            "box_step": box_after["step"],
            "dividers_cut": box_after["dividers_cut"],
            "divider_id": previous["divider_id"],
            "cut_at": previous["cut_at"],
            "llm_calls": resumed.get("llm_calls"),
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


class BodyRainReturnHangAndDryRestartTest(unittest.TestCase):
    def setUp(self) -> None:
        if not _POSIX:
            raise unittest.SkipTest(_POSIX_REASON)

    def test_rain_return_hang_and_dry_across_three_processes(self) -> None:
        script = str(Path(__file__).resolve())
        with tempfile.TemporaryDirectory(prefix="rain-return-hang-") as tmp:
            root = Path(tmp)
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
                    "stage %s: pid=%s home=%s place=%s garment=%s/%s "
                    "box=%s/%s"
                    % (
                        stage,
                        previous["pid"],
                        previous["home"],
                        previous["place"],
                        previous["garment"]["state"],
                        previous.get("derived_dryness"),
                        previous["box_id"],
                        previous["box_step"],
                    ),
                    flush=True,
                )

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

            # A: real drizzle walk left the same coat damp at home, craft cut once.
            self.assertEqual(reports[0]["place"], "home")
            self.assertEqual(reports[0]["garment"]["state"], "wear")
            self.assertEqual(reports[0]["garment"]["dryness"], "damp")
            self.assertEqual(
                reports[0]["garment"]["dampness_source"], VERIFIED_SOURCE
            )
            self.assertEqual(reports[0]["box_step"], "divider_cut")

            # B: hung through the ordinary home choice; the same garment, now hung.
            self.assertEqual(reports[1]["place"], "home")
            self.assertEqual(reports[1]["garment"]["garment_id"],
                             reports[0]["garment"]["garment_id"])
            self.assertEqual(reports[1]["garment"]["state"], "hang")
            self.assertEqual(reports[1]["box_step"], "divider_cut")
            self.assertGreater(
                afternoon._parse_ts(reports[1]["clock"]),
                afternoon._parse_ts(reports[0]["clock"]),
            )

            # C: a third process, exactly DRYING_SECONDS after the hang anchor,
            # derives dry; the same box then advances exactly one step.
            self.assertEqual(reports[2]["place"], "home")
            self.assertEqual(reports[2]["garment"]["garment_id"],
                             reports[0]["garment"]["garment_id"])
            self.assertEqual(reports[2]["garment"]["state"], "hang")
            self.assertEqual(reports[2]["derived_dryness"], "dry")
            self.assertGreaterEqual(
                reports[2]["elapsed_since_hang_seconds"],
                float(somatic.DRYING_SECONDS),
            )
            self.assertEqual(reports[2]["box_step"], "trial_fitted")
            self.assertEqual(reports[2]["divider_id"], reports[0]["divider_id"])
            self.assertEqual(reports[2]["cut_at"], reports[0]["cut_at"])

        # The temporary instance is gone once the last process has exited.
        self.assertFalse(Path(tmp).exists(), tmp)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] in _STAGE_FUNCS:
        sys.exit(_run_stage_cli(sys.argv[1:]))
    unittest.main(verbosity=2)
