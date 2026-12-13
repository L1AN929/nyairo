#!/usr/bin/env python3
"""旅程露天暴露的边界：晚确认/停机、途中才下的雨、到了才换的外套都不倒算全程。

这一篇接的是什么
----------------
下午旅程已经能把"每段已确认的行走"的真实秒数交给衣物 owner（见
``test_body_walk_rest_resume_one_afternoon``）。但那段秒数此前直接取
``confirmed_at - started_at`` 的墙钟：宿主停机后晚点确认，停机的那几个小时也会
被当成她在雨里走；结算时又拿"此刻的天气、此刻穿着的外套"去乘整段时长，于是
途中才落的雨、到了门口才换上的干外套也会被倒算成全程淋雨。

这一篇用同一条真实路线（``home -> street_front -> reading_point``，90s + 150s）
做正反对照，只走正式接口：

* 按时确认 + 全程有雨：240 秒毛毛雨/雨 → 确实穿着的外套 ``damp``；
* 停机三小时才确认：仍只按 owner 声明的 240 秒记，不因墙钟变成 ``wet``；
* 最后一段走到一半才转雨：只有重叠的 60 秒算暴露，低于 180 秒门槛 → 衣物不动；
* 到达门口才换上的另一件干外套：它在本次行走里没有被雨打到的证据 → 保持 ``dry``。

用到的事实全部来自 owner：每段 ``started_at`` / ``expected_arrival_at``（旅行回执
自己声明的步行时长）、``environment.surface_soak.soaked_at``（这场雨何时开始）、
``somatic_comfort.json`` 的 ``garment.state`` 与 ``updated_at``（当前外套何时起被
穿上——owner 没有更早的穿着起点时，更早那段不算湿事实）。测试不直接调用
``record_outdoor_weather_exposure``，也不改任何产品代码里的天气/衣物字段。

Run（WSL/POSIX）::

    python3 -B -m unittest tests.test_body_journey_exposure_gap -v
"""

from __future__ import annotations

import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Optional

ROOT = Path(__file__).resolve().parents[1]
for _entry in (
    str(ROOT),
    str(ROOT / "components"),
    str(ROOT / "components" / "life" / "scripts"),
    str(ROOT / "components" / "world" / "scripts"),
    str(ROOT / "components" / "world" / "service"),
    str(ROOT / "components" / "phone"),
):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

_IMPORT_ERROR: Optional[str] = None
try:
    from chiyo_bundle import world_journey as journey  # noqa: E402
    from components.phone import somatic_comfort_view as somatic  # noqa: E402
    from tests.test_body_walk_rest_resume_one_afternoon import (  # noqa: E402
        GARMENT_ID,
        GARMENT_LABEL,
        T0,
        _AfternoonFixture,
        _POSIX,
        _POSIX_REASON,
        _iso,
        _parse_ts,
    )
except Exception as error:  # noqa: BLE001 - 原生 Windows 没有 fcntl/AF_UNIX
    _IMPORT_ERROR = "%s: %s" % (type(error).__name__, error)

_POSIX = _POSIX and _IMPORT_ERROR is None
_POSIX_REASON = _POSIX_REASON if _IMPORT_ERROR is None else (
    "真实 World/Body owner 需要 POSIX：%s" % _IMPORT_ERROR
)

TARGET = "reading_point"
#: 这条路线自己的两段步行秒数（world 包声明）；测试不在这里替世界算时间。
EXPECTED_OUTDOOR_SECONDS = 240.0
TAIL_RAIN_SECONDS = 60.0


def _set_weather(f: _AfternoonFixture, weather: str, *, now: datetime) -> None:
    f.v04_mutate(
        {
            "action": "set_local_weather",
            "weather": weather,
            "airflow": "medium",
            "season": "winter",
        },
        now=now,
        actor="partner",
    )


def _wear(f: _AfternoonFixture, *, garment_id: str, label: str, now: datetime) -> None:
    """Owner 的正式穿外套入口；测试只换装，不碰衣物状态字段。"""

    code, body = somatic.mutate_somatic_comfort_view(
        f.home,
        {
            "action": "wear_outerwear",
            "garment_id": garment_id,
            "label": label,
            "dryness": "dry",
        },
        actor_side="her",
        now_iso=_iso(now),
    )
    f.case.assertEqual(code, 200, body)


def _accept(f: _AfternoonFixture, target: str) -> dict[str, Any]:
    accepted = journey.accept_journey(
        target=target,
        hermes_home=f.home,
        environment=f.environment,
        now=f.clock.now,
        submit_port=f.port,
    )
    f.case.assertIn(
        accepted.get("status"), {"started", "in_transit", "pending"}, accepted
    )
    f.case.assertTrue(accepted.get("expected_arrival_at"), accepted)
    return accepted


class JourneyExposureGapTest(unittest.TestCase):
    """同一条真实路线的四种确认/天气/穿着事实。"""

    @classmethod
    def setUpClass(cls) -> None:
        if not _POSIX:
            raise unittest.SkipTest(_POSIX_REASON)

    def setUp(self) -> None:
        self.f = _AfternoonFixture(case=self)
        self.addCleanup(self.f.close)

    # -- one real two-leg walk, driven only through owner entries ----------
    def _walk_two_legs(self) -> tuple[dict[str, Any], dict[str, Any], datetime]:
        """Accept one real journey and settle the first leg on time.

        Returns ``(first_settlement, second_leg_due, departure)``; the caller owns the
        second settlement so it can vary confirmation time, weather and clothing.
        """

        self.f.clock.now = T0 + timedelta(minutes=5)
        departure = self.f.clock.now
        accepted = _accept(self.f, TARGET)
        first_due = _parse_ts(accepted["expected_arrival_at"])
        first = self.f.life.settle(first_due, settle_only=False)
        self.assertIn(
            first.get("journey_status"), {"started", "in_transit", "completed"}, first
        )
        if first.get("journey_status") == "completed":
            return first, first_due, departure
        second_due = _parse_ts(first["expected_arrival_at"])
        return first, second_due, departure

    def _assert_damp_in_rain(self, settled: dict[str, Any]) -> None:
        exposure = settled.get("outdoor_weather_exposure") or {}
        self.assertTrue(exposure.get("exposed"), exposure)
        duration = float(exposure.get("duration_seconds") or 0)
        self.assertGreaterEqual(duration, 180.0, exposure)
        self.assertLess(duration, 600.0, exposure)
        garment = self.f.garment()
        self.assertEqual(garment["state"], "wear")
        self.assertEqual(garment["dryness"], "damp")
        self.assertEqual(
            garment["dampness_source"], somatic.VERIFIED_OUTDOOR_EXPOSURE_SOURCE
        )

    # -- 1. positive control: on time, the whole walk is in rain -----------
    def test_01_on_time_rain_walk_wets_the_coat_that_was_worn(self) -> None:
        _set_weather(self.f, "rain", now=T0)
        _wear(self.f, garment_id=GARMENT_ID, label=GARMENT_LABEL, now=T0)

        _first, second_due, _departure = self._walk_two_legs()
        settled = self.f.life.settle(second_due, settle_only=False)
        self.assertEqual(settled.get("journey_status"), "completed", settled)
        self.assertTrue(settled.get("arrived"), settled)

        exposure = settled.get("outdoor_weather_exposure") or {}
        self.assertEqual(exposure.get("weather"), "rain", exposure)
        # walk ends indoors (reading_point is a library); the outdoor legs are
        # attributed to the last outdoor place on the route.
        self.assertEqual(exposure.get("place_id"), "street_front", exposure)
        self.assertAlmostEqual(
            float(exposure.get("duration_seconds") or 0),
            EXPECTED_OUTDOOR_SECONDS,
            delta=1.0,
        )
        self._assert_damp_in_rain(settled)

    # -- 2. host down for hours must not become walking hours --------------
    def test_02_offline_confirmation_does_not_invent_walk_time(self) -> None:
        _set_weather(self.f, "rain", now=T0)
        _wear(self.f, garment_id=GARMENT_ID, label=GARMENT_LABEL, now=T0)

        _first, second_due, _departure = self._walk_two_legs()
        # The host was down; the owner first realizes the arrival three hours later.
        settled = self.f.life.settle(second_due + timedelta(hours=3), settle_only=False)
        self.assertEqual(settled.get("journey_status"), "completed", settled)

        exposure = settled.get("outdoor_weather_exposure") or {}
        self.assertTrue(exposure.get("exposed"), exposure)
        duration = float(exposure.get("duration_seconds") or 0)
        # 240 s of confirmed walking, not the 3 h wall-clock the host was down.
        self.assertAlmostEqual(duration, EXPECTED_OUTDOOR_SECONDS, delta=1.0)
        # Rain for 240 s is damp; only a fabricated multi-hour walk would be wet.
        self.assertEqual(exposure.get("dryness"), "damp", exposure)
        self.assertEqual(self.f.garment()["dryness"], "damp")

    # -- 3. rain that began at the tail is not back-dated over the walk -----
    def test_03_rain_starting_at_the_tail_is_not_backdated(self) -> None:
        _set_weather(self.f, "clear", now=T0)
        _wear(self.f, garment_id=GARMENT_ID, label=GARMENT_LABEL, now=T0)

        _first, second_due, _departure = self._walk_two_legs()
        # Drizzle begins 60 s before the declared arrival of the second leg.
        _set_weather(self.f, "drizzle", now=second_due - timedelta(seconds=60))
        settled = self.f.life.settle(second_due, settle_only=False)
        self.assertEqual(settled.get("journey_status"), "completed", settled)

        exposure = settled.get("outdoor_weather_exposure") or {}
        self.assertFalse(exposure.get("exposed", False), exposure)
        self.assertEqual(exposure.get("reason_code"), "EXPOSURE_TOO_BRIEF", exposure)
        self.assertAlmostEqual(
            float(exposure.get("duration_seconds") or 0), TAIL_RAIN_SECONDS, delta=1.0
        )
        self.assertEqual(self.f.garment()["dryness"], "dry")
        self.assertEqual(
            self.f.garment()["dampness_source"], somatic.SELF_DECLARED_SOURCE
        )

    # -- 4. a dry coat put on at the door is not wetted for the walk -------
    def test_04_coat_put_on_at_the_door_is_not_wetted_for_the_whole_walk(self) -> None:
        _set_weather(self.f, "drizzle", now=T0)
        _wear(self.f, garment_id=GARMENT_ID, label=GARMENT_LABEL, now=T0)

        _first, second_due, _departure = self._walk_two_legs()
        # At the door, before Life settles the completed leg, she changes into a
        # different dry coat.  The walk happened before this coat was worn, so the
        # owner's own worn-since fact leaves no rain evidence for it.
        door = second_due + timedelta(seconds=1)
        self.f.clock.now = door
        _wear(self.f, garment_id="rain_coat", label="雨衣", now=door)

        settled = self.f.life.settle(door + timedelta(seconds=1), settle_only=False)
        self.assertEqual(settled.get("journey_status"), "completed", settled)

        exposure = settled.get("outdoor_weather_exposure")
        self.assertFalse((exposure or {}).get("exposed", False), exposure)
        garment = self.f.garment()
        self.assertEqual(garment["garment_id"], "rain_coat")
        self.assertEqual(garment["dryness"], "dry")
        self.assertEqual(garment["dampness_source"], somatic.SELF_DECLARED_SOURCE)


if __name__ == "__main__":
    unittest.main()
