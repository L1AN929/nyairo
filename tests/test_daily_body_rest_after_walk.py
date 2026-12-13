#!/usr/bin/env python3
"""0.3 Ch.33/37 — 走过一段路以后，在真的座位边坐下歇一会儿：恢复只按本人实际休息的有效时长走。

这一篇不新造疲劳条，也不给"坐下"另开一条恢复通道。它只走仓库里已经存在的
World/Body 正式入口，把同一具身体的一段日常走一遍：

* 真实 World 行程：``WorldBodyService`` + ``world_action_resolver`` 的 ``MOVE``
  单跳出发；到达由 owner 自己的 tick 兑现，并按它自己的路线秒数记账
  （``measured_travel`` / ``measured_travel_recovered``），不是测试写死的负荷；
* 真实姿态：``POSE seated`` 只改姿态，不瞬间回满；``get_available_actions`` 在
  站着时说 ``REST_REQUIRES_RESTING_POSE``，坐下后才可能给出 ``REST start``；
* 真实恢复：``REST start`` 只是打开一个恢复会话，命令成功本身不改变疲劳；
  只有会话打开后经过的有效时长（owner tick 的 ``catch_up``）才形成恢复；
* 真实座位候选：同一世界包 ``daily_neighborhood_v1`` 里公园声明的 ``SIT`` 与
  ``bench_park``，由既有只读模块 ``local_surface_observation`` 读出——判断"这儿
  有没有一张椅子"用的仍是世界包自己的事实，不是测试里的地名常量；
* 继续或离开：恢复后 ``REST stop``，再真的 ``MOVE`` 去下一个地点；也可以不歇，
  继续走——继续走会真的加负荷，正在开的恢复会话会被真实负荷打断。

边界（也是本文件刻意不做的事）：
* 不预制最终状态：初始身体只给一个"走之前已经有点累、但还没到 owner 的恢复开门线"
  的普通下午值；过线的那一段负荷全部来自真实引擎的行走结算，恢复量全部来自真实
  ``catch_up``。测试不写 ``recovery``，也不写预期的最终疲劳。
* 只有"选择"是受控的：每一步都走 owner 的正式 ``act`` / ``tick`` 路径，没有直接改
  runtime、substrate 或世界位置；没有产品模型调用。
* 修的是"已经成立的机制"的证明：``test_body_posture_elapsed`` 已证明姿态按 elapsed
  连续积分；本文件证明同一条 elapsed 机制在"走一段路→坐下→歇一会→继续"里也成立，
  且坐下本身不恢复、重读与重复回合不重复恢复。

Run（WSL/POSIX）::

    python -B -m unittest tests.test_daily_body_rest_after_walk -v
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

ROOT = Path(__file__).resolve().parents[1]
for _entry in (
    str(ROOT),
    str(ROOT / "components"),
    str(ROOT / "components" / "world" / "scripts"),
    str(ROOT / "components" / "world" / "service"),
    str(ROOT / "components" / "world" / "service" / "bridge"),
):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

_IMPORT_ERROR: Optional[str] = None
try:
    from components.worldgen.instance import init_instance  # noqa: E402
    import action_intent as ai  # noqa: E402
    import body_consequence as bcon  # noqa: E402
    import body_runtime as br  # noqa: E402
    import local_surface_observation as lso  # noqa: E402
    import world_action_resolver as war  # noqa: E402
    import world_body_config as wcfg  # noqa: E402
    import world_body_service as wbsvc  # noqa: E402
    import world_body_substrate as wbs  # noqa: E402
    import world_runtime_data as wrd  # noqa: E402
    import world_travel_delivery as wtd  # noqa: E402
except Exception as error:  # noqa: BLE001 - 原生 Windows 没有 fcntl/AF_UNIX，不是产品行为
    _IMPORT_ERROR = "%s: %s" % (type(error).__name__, error)

_POSIX = os.name != "nt" and _IMPORT_ERROR is None
_POSIX_REASON = ("真实 World/Body owner 需要 POSIX（fcntl/AF_UNIX/os.geteuid）：%s"
                 % (_IMPORT_ERROR or "nt"))

#: 同一份世界包；body service 的 ``CHIYO_WORLD_PACKAGE`` 也指向它。
WORLD_PACKAGE = ROOT / "examples" / "worlds" / "daily_neighborhood_v1"

#: 唯一注入时刻（公园 06–22 点开放，18:00 JST 仍可坐）。
T0 = datetime(2026, 11, 20, 9, 0, tzinfo=timezone.utc)

#: 一段真实的街区步行：先去阅读角，再进公园，沿环园步道折返两趟才在长椅边停下。
WALK_ROUTE = (
    "street_front", "reading_point", "street_front", "street_corner",
    "park", "street_corner", "park", "street_corner", "park",
)

#: 走之前：一个普通下午的身体，已经有点累，但仍在 owner 的恢复开门线之下。
#: 这不是最终状态，也不是"她需要休息"的断言；本文件的第一个用例会先证明它自己
#: 不足以打开恢复，过线的是随后真实走出来的负荷。
PRE_WALK_FATIGUE = 0.26
#: 明显没到恢复线的身体：用来证明"坐下"不会凭空变成恢复。
BELOW_THRESHOLD_FATIGUE = 0.18


class _Clock:
    """本文件唯一的时间来源：只有测试显式推进它。"""

    def __init__(self, now: datetime) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now


class _RestAfterWalkFixture:
    """一个临时实例、一具真身体、一个真 ``WorldBodyService``（同一注入时钟）。

    只替换"谁来读盘/谁选动作"：世界包用 ``init_instance`` 真建，身体用
    ``body_runtime.initial_runtime`` 真写，之后每个动作都走 owner 自己的
    ``act`` 与 ``tick``。没有任何一步直接改 runtime、基底或世界位置。
    """

    def __init__(self, *, fatigue: float, case: unittest.TestCase) -> None:
        self.case = case
        self.tmp = Path(tempfile.mkdtemp(prefix="daily-rest-walk-"))
        self.home = self.tmp / "home"
        init_instance(WORLD_PACKAGE, self.home)
        wid = json.loads(
            (self.home / "data" / "world" / "world_state.json").read_text("utf-8")
        )["world_id"]
        self.world_id = wid
        (self.home / "run").mkdir(parents=True, exist_ok=True)
        wbs.SubstrateStore(wbs.substrate_path(self.home)).save(
            wbs.initial_substrate(world_id=wid))

        self._saved_env = dict(os.environ)
        self.environment = {
            "CHIYO_WORLD_PACKAGE": str(WORLD_PACKAGE),
            "CHIYO_WORLD_HOME": str(self.home),
            "CHIYO_WORLD_ID": wid,
            "CHIYO_WORLD_LIVING_SKELETON_ENABLED": "1",
            "CHIYO_WORLD_TRAVEL_TIME_ENABLED": "1",
            "CHIYO_WORLD_DAILY_RHYTHM_ENABLED": "0",
            "CHIYO_WORLD_AMBIENT_EVENTS_ENABLED": "0",
            "CHIYO_WORLD_SOCIAL_PRESENCE_ENABLED": "0",
            "CHIYO_WORLD_BODY_SUBSTRATE_ENABLED": "1",
            "WORLD_ACTION_AUTH_REGISTRY_DIR": str(self.home / "run"),
            "WORLD_ACTION_LIFECYCLE_PATH": str(self.home / "run" / "action_lifecycle.jsonl"),
            "NYAIRO_WORLD_BRIDGE_DIR": str(
                ROOT / "components" / "world" / "service" / "bridge"),
            "WORLD_BODY_INTEGRATION_MODE": "canonical",
        }
        self.environment[ai.GATE_ENV] = ai.GATE_CANONICAL
        os.environ.update(self.environment)
        wrd.reset_cache()

        self.clock = _Clock(T0)
        self.body_store = br.BodyStore(self.home / "data" / "body")
        runtime = br.initial_runtime(at=T0)
        runtime["somatic"]["fatigue"] = float(fatigue)
        self.body_store.save_runtime(runtime)

        config = wcfg.load_config(
            dict(self.environment), runtime_root=ROOT / "components" / "world",
            world_home=self.home, runtime_mode="canonical",
            authority="production", world_id=wid)
        self.service = wbsvc.WorldBodyService(
            config, clock=self.clock,
            instance_id="daily-rest-walk-%d" % os.getpid(), tick_seconds=3600.0)
        self.service.startup()
        self._seq = 0

    # -- lifecycle ---------------------------------------------------------
    def close(self) -> None:
        try:
            self.service.shutdown()
        finally:
            os.environ.clear()
            os.environ.update(self._saved_env)
            wrd.reset_cache()
            shutil.rmtree(str(self.tmp), ignore_errors=True)

    # -- owner entries -----------------------------------------------------
    def act(self, action: str, **params: Any) -> dict[str, Any]:
        """One command through the service's only mutation path."""

        self._seq += 1
        return self.service.act({
            "action": action,
            "execution_id": "daily-rest-walk:%s:%02d" % (action.lower(), self._seq),
            "actor_id": "chiyo",
            "body_id": "chiyo_body",
            "authority": war.AUTHORITY_VERIFIED_MAIN_SELF,
            "confirm_apply": True,
            "observed_dependencies": self.service.resolver._dependencies(),
            "params": dict(params),
        })

    def walk(self, destination: str) -> int:
        """One real single-hop departure, settled by the owner's own arrival tick.

        Returns the route duration the owner announced for this hop.  The
        settlement's ``movement_seconds`` must equal it: the load is the World's
        measured route, never a value this test supplies.
        """

        origin = self.place()
        expected = wtd.route_duration_seconds(origin, destination, self.environment)
        self.case.assertGreater(int(expected or 0), 0, (origin, destination))
        out = self.act("MOVE", destination_location_id=destination)
        self.case.assertEqual(out.get("status"), "applied", out)
        self.case.assertEqual(out.get("legacy_reason_code"), "move_departed", out)

        state = wtd.load_state(self.home, self.environment)
        active = next(item for item in state["travels"]
                      if item.get("status") == wtd.TRAVEL_STATUS_IN_PROGRESS)
        self.case.assertEqual(active.get("destination_location_id"), destination, active)
        due = datetime.fromisoformat(
            str(active["expected_arrival_at"]).replace("Z", "+00:00"))
        self.clock.now = due
        tick = self.service.tick() or {}
        self.case.assertEqual(self.place(), destination, tick)

        settlement = self._settled_movement(tick)
        self.case.assertIsNotNone(settlement, tick)
        self.case.assertEqual(settlement["movement_seconds"], float(expected), settlement)
        self.case.assertIn(settlement["movement_source"],
                           (bcon.MEASUREMENT_MEASURED_TRAVEL,
                            bcon.MEASUREMENT_MEASURED_TRAVEL_RECOVERED), settlement)
        return int(expected)

    def walk_route(self, route=WALK_ROUTE) -> list[int]:
        return [self.walk(destination) for destination in route]

    def sit(self) -> dict[str, Any]:
        """Change posture through the ordinary POSE entry; never a recovery step."""

        orientation = (self.service.resolver._substrate() or {}).get("orientation")
        self.case.assertIn(orientation, ("north", "south", "east", "west", "up", "down"))
        out = self.act("POSE", pose="seated", orientation=orientation)
        self.case.assertEqual(out.get("status"), "applied", out)
        return out

    def stand(self) -> dict[str, Any]:
        orientation = (self.service.resolver._substrate() or {}).get("orientation")
        self.case.assertIn(orientation, ("north", "south", "east", "west", "up", "down"))
        out = self.act("POSE", pose="standing", orientation=orientation)
        self.case.assertEqual(out.get("status"), "applied", out)
        return out

    def rest_start(self) -> dict[str, Any]:
        return self.act("REST", state="start", mode="rest")

    def rest_stop(self) -> dict[str, Any]:
        return self.act("REST", state="stop", mode="rest")

    def tick_after(self, seconds: int) -> Optional[dict[str, Any]]:
        if seconds:
            self.clock.now = self.clock.now + timedelta(seconds=seconds)
        return self.service.tick()

    # -- reads -------------------------------------------------------------
    def fatigue(self) -> float:
        return float(self.service.body_state["somatic"]["fatigue"])

    def recovery(self) -> dict[str, Any]:
        return dict(self.service.body_state.get("recovery") or {})

    def pose(self) -> str:
        return str((self.service.resolver._substrate() or {}).get("pose") or "")

    def place(self) -> str:
        return str(((self.service.resolver._world_state() or {}).get("location") or {})
                   .get("place_id") or "")

    def rest_entry(self) -> dict[str, Any]:
        doc = self.service.gateway_surface.get_available_actions()
        return next(item for item in doc["actions"] if item.get("verb") == "REST")

    def runtime_bytes(self) -> bytes:
        path = self.body_store.runtime_path
        return path.read_bytes() if path.is_file() else b""

    def transition_bytes(self) -> bytes:
        path = self.home / "data" / "body" / "transitions.jsonl"
        return path.read_bytes() if path.is_file() else b""

    def seat_rows(self) -> dict[str, dict[str, Any]]:
        projected = lso.seat_surfaces_for_place(
            WORLD_PACKAGE, "park", now_iso=self.clock.now.isoformat())
        return {str(item["object_id"]): item for item in (projected.get("seats") or [])}

    @staticmethod
    def _settled_movement(tick: dict[str, Any]) -> Optional[dict[str, Any]]:
        arrival = tick.get("arrival") or {}
        settlement = arrival.get("settlement") if isinstance(arrival, dict) else None
        if isinstance(settlement, dict) and settlement.get("movement_seconds") is not None:
            return settlement
        for item in ((tick.get("pending_settlement") or {}).get("settled") or []):
            if isinstance(item, dict) and item.get("movement_seconds") is not None:
                return item
        return None


class _DailyRestAfterWalkBase(unittest.TestCase):
    pre_walk_fatigue = PRE_WALK_FATIGUE

    @classmethod
    def setUpClass(cls) -> None:
        if not _POSIX:
            raise unittest.SkipTest(_POSIX_REASON)

    def setUp(self) -> None:
        self.fixture = _RestAfterWalkFixture(
            fatigue=self.pre_walk_fatigue, case=self)
        self.addCleanup(self.fixture.close)

    # The fixture's asserts are test asserts; expose it as ``self`` for readability.
    def __getattr__(self, name: str) -> Any:
        if name == "fixture":
            raise AttributeError(name)
        return getattr(self.fixture, name)


class DailyBodyRestAfterWalkTest(_DailyRestAfterWalkBase):
    """走一段路 → 在最靠近的座位上坐下 → 歇一会 → 继续或离开。"""

    def test_a_real_walk_is_billed_from_the_owners_route_and_makes_rest_available(self) -> None:
        # 1) 走之前的身体低于 owner 自己的恢复开门线：只是坐下不会变成"需要休息"，
        #    Body preflight 会诚实拒绝，也没有任何恢复会话被打开。
        self.assertLess(PRE_WALK_FATIGUE, br.RECOVERY_OPEN_FATIGUE)
        self.assertEqual(self.place(), "home")
        self.sit()
        self.assertEqual(self.pose(), "seated")
        self.assertFalse(self.rest_entry()["start_available"])
        self.assertEqual(self.rest_entry()["start_blocked_reason"], "RECOVERY_NOT_NEEDED")
        refused = self.rest_start()
        self.assertEqual(refused.get("status"), "rejected", refused)
        self.assertEqual(refused.get("reason_code"), "RECOVERY_NOT_NEEDED", refused)
        self.assertEqual(refused.get("source"), "body_preflight", refused)
        self.assertEqual(self.recovery()["state"], "inactive")
        fatigue_before_walk = self.fatigue()
        self.assertLess(fatigue_before_walk, br.RECOVERY_OPEN_FATIGUE)
        self.stand()

        # 2) 真的走：每一跳的负荷都由 owner 自己的到达 tick 按它自己的路线秒数结算。
        durations = self.walk_route()
        self.assertEqual(len(durations), len(WALK_ROUTE), durations)
        self.assertTrue(all(seconds > 0 for seconds in durations), durations)
        self.assertEqual(self.place(), "park")
        self.assertGreater(self.fatigue(), br.RECOVERY_OPEN_FATIGUE)
        self.assertEqual(self.recovery()["state"], "inactive")

        # 3) 她真的站在公园里：同一世界包声明了 SIT，且步道边真有一张长椅。
        seats = self.seat_rows()
        self.assertIn("bench_park", seats, seats)
        bench = seats["bench_park"]
        self.assertEqual(bench["location_id"], "park", bench)
        self.assertEqual(bench["sitting_affordance"], "SIT", bench)
        self.assertEqual(bench["exposure"], "open_air", bench)

        # 4) 站着还不能休息（owner 的姿态前置），坐下后普通入口才给出 REST start。
        self.assertEqual(self.rest_entry()["start_available"], False)
        self.assertEqual(self.rest_entry()["start_blocked_reason"],
                         "REST_REQUIRES_RESTING_POSE")
        self.sit()
        self.assertEqual(self.pose(), "seated")
        self.assertTrue(self.rest_entry()["start_available"])

    def test_sitting_alone_does_not_refill_and_recovery_follows_elapsed_rest_time(self) -> None:
        self.walk_route()
        after_walk = self.fatigue()
        self.assertGreater(after_walk, br.RECOVERY_OPEN_FATIGUE)
        self.assertEqual(self.recovery()["state"], "inactive")

        # 坐下只是姿态：不会回满，也不会凭空恢复；只可能沿既有轻姿态记一点负荷。
        self.sit()
        self.assertEqual(self.pose(), "seated")
        self.assertGreaterEqual(self.fatigue(), after_walk)
        self.assertLess(self.fatigue() - after_walk, 0.001)
        self.assertEqual(self.recovery()["state"], "inactive")
        after_sit = self.fatigue()

        # 打开恢复会话：命令成功本身不改变疲劳，会话状态才是这一刻的事实。
        started = self.rest_start()
        self.assertEqual(started.get("status"), "applied", started)
        self.assertEqual(self.recovery()["state"], "active")
        self.assertAlmostEqual(self.fatigue(), after_sit, places=12)

        # 同一时刻重读 / 重复 tick：不写盘、不再恢复一次。
        before_bytes = (self.runtime_bytes(), self.transition_bytes())
        before_fatigue = self.fatigue()
        self.service.tick()
        self.service.body_summary()
        self.service.gateway_surface.get_available_actions()
        self.seat_rows()
        self.assertEqual((self.runtime_bytes(), self.transition_bytes()), before_bytes)
        self.assertAlmostEqual(self.fatigue(), before_fatigue, places=12)

        # 真正过去的时间才形成恢复；恢复有界，不会一次回满。
        self.tick_after(10 * 60)
        first = self.fatigue()
        self.assertLess(first, after_sit)
        self.assertGreater(first, br.FATIGUE_BASELINE)
        self.tick_after(10 * 60)
        second = self.fatigue()
        self.assertLess(second, first)
        self.assertGreater(second, br.FATIGUE_BASELINE)

        # 同一会话的重复回合：不会开第二个会话，也不会再扣一次恢复。
        version = self.service.body_state["version"]
        duplicate = self.rest_start()
        self.assertEqual(duplicate.get("reason_code"), "RECOVERY_ALREADY_ACTIVE", duplicate)
        self.assertEqual(self.service.body_state["version"], version)
        self.assertAlmostEqual(self.fatigue(), second, places=12)
        self.assertEqual(self.recovery()["state"], "active")

    def test_sitting_without_a_session_never_recovers_by_itself(self) -> None:
        self.walk_route()
        self.sit()
        sitting = self.fatigue()
        self.assertGreater(sitting, br.RECOVERY_OPEN_FATIGUE)
        self.assertEqual(self.recovery()["state"], "inactive")

        # 没有打开恢复会话的十分钟：owner 的 tick 不替她恢复，游标也不推进。
        self.assertIsNone(self.tick_after(10 * 60))
        self.assertAlmostEqual(self.fatigue(), sitting, places=12)
        self.assertEqual(self.recovery()["state"], "inactive")

    def test_after_rest_she_can_stop_and_continue_or_leave(self) -> None:
        self.walk_route()
        self.sit()
        self.rest_start()
        self.tick_after(10 * 60)
        self.tick_after(10 * 60)
        rested = self.fatigue()
        self.assertLess(rested, br.RECOVERY_OPEN_FATIGUE)

        stopped = self.rest_stop()
        self.assertEqual(stopped.get("status"), "applied", stopped)
        self.assertNotEqual(self.recovery()["state"], "active")
        self.assertAlmostEqual(self.fatigue(), rested, places=12)

        # 歇完可以继续往前走，也可以离开；两段都仍是 owner 的真实单跳行程。
        self.walk("street_corner")
        self.assertEqual(self.place(), "street_corner")
        self.walk("street_front")
        self.assertEqual(self.place(), "street_front")
        self.assertNotEqual(self.recovery()["state"], "active")

    def test_continuing_to_walk_instead_of_resting_adds_load_instead_of_recovery(self) -> None:
        self.walk_route()
        after_walk = self.fatigue()
        self.assertEqual(self.recovery()["state"], "inactive")

        # 同一个身体，选择不歇、继续走：负荷继续增加，恢复会话仍然没有开。
        self.walk("street_corner")
        self.assertGreater(self.fatigue(), after_walk)
        self.assertEqual(self.recovery()["state"], "inactive")
        self.assertEqual(self.place(), "street_corner")

    def test_an_open_rest_is_interrupted_by_actually_walking_again(self) -> None:
        self.walk_route()
        self.sit()
        self.rest_start()
        self.tick_after(10 * 60)
        resting = self.fatigue()
        self.assertLess(resting, br.RECOVERY_OPEN_FATIGUE + 0.05)
        self.assertEqual(self.recovery()["state"], "active")

        # 会话开着时真的又走了一段：到达负荷打断恢复，疲劳回升——恢复不是免费的。
        self.walk("street_corner")
        self.assertEqual(self.recovery()["state"], "interrupted")
        self.assertGreater(self.fatigue(), resting)


class BelowThresholdSeatTest(_DailyRestAfterWalkBase):
    """身体没到恢复线时，座位只是座位：坐下不恢复，也不会被伪造成一次休息。"""

    pre_walk_fatigue = BELOW_THRESHOLD_FATIGUE

    def test_a_seat_below_the_threshold_does_not_fake_rest_or_recovery(self) -> None:
        self.walk("street_front")
        self.assertEqual(self.place(), "street_front")
        self.assertLess(self.fatigue(), br.RECOVERY_OPEN_FATIGUE)
        self.sit()
        self.assertLess(self.fatigue(), br.RECOVERY_OPEN_FATIGUE)
        self.assertEqual(self.rest_entry()["start_available"], False)
        self.assertEqual(self.rest_entry()["start_blocked_reason"], "RECOVERY_NOT_NEEDED")

        before = self.fatigue()
        refused = self.rest_start()
        self.assertEqual(refused.get("status"), "rejected", refused)
        self.assertEqual(refused.get("reason_code"), "RECOVERY_NOT_NEEDED", refused)
        self.assertEqual(refused.get("source"), "body_preflight", refused)
        self.assertEqual(self.recovery()["state"], "inactive")
        self.assertAlmostEqual(self.fatigue(), before, places=12)


if __name__ == "__main__":
    unittest.main(verbosity=2)
