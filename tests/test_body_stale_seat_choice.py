#!/usr/bin/env python3
"""普通座位线索的旧选择：离开座位后再执行，必须在姿态/恢复变更之前被拒绝。

复现的缺口
----------
同一具身体在公园选中 ``v03_body_care:seat_rest_here``（长椅 ``bench_park`` / 地点
``park``）之后正常走到没有座位的 ``street_corner`` 再提交旧选择；在此之前：

* 重新收集候选已经没有这条线索（UI 失效正常），
* 但旧的 ``bodyact:pose...`` / ``bodyact:rest...`` 仍被 World owner 接受——
  ``POSE seated`` 无条件可用，``REST start`` 只要求躺着/坐着，
* 于是一个只在公园成立的选择，在街角也能把身体真的改成坐姿或重新打开恢复。

本文件验收的修法
----------------
选座时把座位身份（``seat_object_id`` + ``seat_place_id``）编进同一个 ``bodyact:``
target（``life_body_action_targets``）。World 的 POSE/REST 执行窄段在这个绑定存在时，
按当前 World 权威（当前位置 + 实例绑定的世界包家具表）重新核对人和椅；位置失效就在
任何 ledger prepared、姿态写入或恢复变更之前拒绝。

通用目标（没有座位绑定）保持原行为：本文件也证明街角的人可以走未绑定的原生
``REST start``，说明这不是"全域禁止在地上休息"。

Run（WSL/POSIX）::

    python3 -B -m unittest tests.test_body_stale_seat_choice -v
"""

from __future__ import annotations

import os
import sys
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
):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

_IMPORT_ERROR: Any = None
try:
    import life_body_action_targets as body_actions  # noqa: E402
    import body_runtime as br  # noqa: E402
    from tests.test_body_walk_rest_resume_one_afternoon import (  # noqa: E402
        SEAT_REST_REF,
        T0,
        _AfternoonFixture,
    )
except Exception as error:  # noqa: BLE001 - 原生 Windows 没有 fcntl/AF_UNIX
    _IMPORT_ERROR = error

_POSIX = os.name != "nt" and _IMPORT_ERROR is None
_POSIX_REASON = (
    "真实 World/Body owner 需要 POSIX（fcntl/AF_UNIX）：%s"
    % (_IMPORT_ERROR or "nt")
)


class StaleSeatChoiceTest(unittest.TestCase):
    """一个临时原生实例：走到公园，选中真实长椅，再走开执行旧选择。"""

    @classmethod
    def setUpClass(cls) -> None:
        if not _POSIX:
            raise unittest.SkipTest(_POSIX_REASON)

    def setUp(self) -> None:
        self.f = _AfternoonFixture(case=self)
        self.addCleanup(self.f.close)
        # 与既有下午链相同的真实步行：经过 reading_point、street_corner 再回公园，
        # 让疲劳越过 Body 自己的 RECOVERY_OPEN_FATIGUE，座位线索才真的出现。
        self.f.clock.now += timedelta(minutes=5)
        self.f.travel("reading_point")
        self.f.clock.now += timedelta(minutes=2)
        self.f.travel("park")
        self.f.clock.now += timedelta(minutes=1)
        self.f.travel("street_corner")
        self.f.clock.now += timedelta(minutes=1)
        self.f.travel("park")
        self.assertEqual(self.f.place(), "park")
        self.assertGreater(self.f.fatigue(), br.RECOVERY_OPEN_FATIGUE)

    # -- helpers -----------------------------------------------------------
    def _seat_desc(self) -> tuple[dict, dict]:
        collected = self.f.collect(now=self.f.clock.now)
        desc = self.f.descriptors(collected).get(SEAT_REST_REF)
        self.assertIsNotNone(desc, sorted(self.f.descriptors(collected)))
        return collected, dict(desc)

    @staticmethod
    def _parsed(desc: dict) -> dict:
        parsed = body_actions.parse_body_action_target(desc.get("world_target_ref"))
        if parsed is None:
            raise AssertionError("not a body action target: %r" % (desc,))
        return parsed

    def _walk_away(self) -> None:
        self.f.clock.now += timedelta(minutes=1)
        self.f.travel("street_corner")
        self.assertEqual(self.f.place(), "street_corner")

    # -- the valid branch still executes ----------------------------------
    def test_01_park_seat_binding_is_live_and_executes(self) -> None:
        _collected, sit_desc = self._seat_desc()
        self.assertEqual(sit_desc["ordinary_body_action"], "sit")
        self.assertEqual(sit_desc["seat_object_id"], "bench_park")
        self.assertEqual(sit_desc["seat_place_id"], "park")

        sit = self._parsed(sit_desc)
        self.assertEqual(sit["params"].get("seat_object_id"), "bench_park")
        self.assertEqual(sit["params"].get("seat_place_id"), "park")
        sit_out = self.f.act(sit["verb"], **sit["params"])
        self.assertEqual(sit_out.get("status"), "applied", sit_out)
        self.assertEqual(self.f.pose(), "seated")

        _collected, rest_desc = self._seat_desc()
        self.assertEqual(rest_desc["ordinary_body_action"], "rest")
        rest = self._parsed(rest_desc)
        rest_out = self.f.act(rest["verb"], **rest["params"])
        self.assertEqual(rest_out.get("status"), "applied", rest_out)
        self.assertEqual(self.f.recovery()["state"], "active")

    # -- the stale sit choice is refused before any pose change -----------
    def test_02_stale_sit_at_seatless_corner_is_refused(self) -> None:
        _collected, sit_desc = self._seat_desc()
        sit = self._parsed(sit_desc)
        fatigue_at_park = self.f.fatigue()

        self._walk_away()
        # 真实步行本身确实增加疲劳，证明 fixture 的移动不是空转。
        self.assertGreater(self.f.fatigue(), fatigue_at_park)
        self.assertEqual(self.f.pose(), "standing")
        self.assertEqual(self.f.recovery()["state"], "inactive")
        # UI 侧已经不再给这条线索；执行侧也必须拒绝旧选择。
        fresh = self.f.descriptors(self.f.collect(now=self.f.clock.now))
        self.assertNotIn(SEAT_REST_REF, fresh)

        # 基准取在真实走到无座位街角、确认仍站立且恢复未打开之后，
        # 紧贴旧 sit 之前；这样断言的是拒绝动作本身不再改动疲劳。
        fatigue_before = self.f.fatigue()
        out = self.f.act(sit["verb"], **sit["params"])
        self.assertEqual(out.get("status"), "rejected", out)
        self.assertIn(
            "SEAT_NOT_HERE",
            " ".join(str(out.get(key) or "")
                     for key in ("reason_code", "legacy_reason_code")),
            out,
        )
        self.assertEqual(self.f.pose(), "standing")
        self.assertEqual(self.f.recovery()["state"], "inactive")
        self.assertAlmostEqual(self.f.fatigue(), fatigue_before, places=12)

    # -- the stale rest start must not reopen recovery --------------------
    def test_03_stale_rest_start_at_seatless_corner_does_not_reopen_recovery(self) -> None:
        _collected, sit_desc = self._seat_desc()
        sit = self._parsed(sit_desc)
        self.assertEqual(
            self.f.act(sit["verb"], **sit["params"]).get("status"), "applied"
        )
        _collected, rest_desc = self._seat_desc()
        rest = self._parsed(rest_desc)
        self.assertEqual(rest["params"].get("seat_place_id"), "park")
        self.assertEqual(
            self.f.act(rest["verb"], **rest["params"]).get("status"), "applied"
        )
        self.assertEqual(self.f.recovery()["state"], "active")

        self._walk_away()
        # owner 自己在移动时结束了会话；姿态仍是坐姿，说明拒绝不是因为姿势不对。
        state_away = self.f.recovery()["state"]
        self.assertNotEqual(state_away, "active", self.f.recovery())
        self.assertEqual(self.f.pose(), "seated")
        fatigue_before = self.f.fatigue()

        out = self.f.act(rest["verb"], **rest["params"])
        self.assertEqual(out.get("status"), "rejected", out)
        self.assertIn(
            "SEAT_NOT_HERE",
            " ".join(str(out.get(key) or "")
                     for key in ("reason_code", "legacy_reason_code")),
            out,
        )
        self.assertNotEqual(self.f.recovery()["state"], "active")
        self.assertAlmostEqual(self.f.fatigue(), fatigue_before, places=12)

    # -- generic (unbound) body actions keep their old behaviour ----------
    def test_04_generic_rest_without_seat_binding_is_not_globally_banned(self) -> None:
        _collected, sit_desc = self._seat_desc()
        sit = self._parsed(sit_desc)
        self.assertEqual(
            self.f.act(sit["verb"], **sit["params"]).get("status"), "applied"
        )
        self._walk_away()
        self.assertEqual(self.f.pose(), "seated")
        self.assertEqual(self.f.recovery()["state"], "inactive")

        generic = self.f.act("REST", state="start", mode="rest")
        self.assertEqual(generic.get("status"), "applied", generic)
        self.assertEqual(self.f.recovery()["state"], "active")
        self.assertEqual(
            self.f.act("REST", state="stop", mode="rest").get("status"), "applied"
        )


if __name__ == "__main__":
    unittest.main()
