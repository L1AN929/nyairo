#!/usr/bin/env python3
"""0.3 Ch.33/37 — 一个下午：从街区真的走回来，坐下歇一会或先不歇、喝水或先不喝，
之后接回同一件放下的手作。

这一篇不新造座位、水量、疲劳条或第二个世界。位置只有一个权威：原生 World 的
``world_journey``（``accept_journey`` / ``advance_journey``），每一段 MOVE 都经
``WorldBodyService.act`` 提交，到达由 owner 自己的 travel 记录兑现，身体负荷由
owner 自己的 tick 按路线秒数记账。天气只来自 v04 街区自己的状态
（``set_local_weather``），不拿测试替世界说"正在下雨"。座位来自实例绑定的同一个
世界包：公园的 ``bench_park`` 由 ``local_surface_observation`` 读出；家里的
``chair_home`` 也是包里的真实家具。位置、时间、物件 ID、身体感受都从盘上读回。

这一篇接的是什么
----------------
上一单的挂衣验证由测试直接向 ``record_outdoor_weather_exposure`` 提供
``yard / rain / 720`` 秒。本单要证明的不是那个入口本身，而是**真实出门与推进
旅程会不会自己给出可靠事实**：旅程每段的起止时刻由 owner 的 travel 回执给出，
不再按"每段 300 秒"拍一个值；走回室内也确实在外面走过，露天那几段按最后一个
露天地点记在衣物 owner 上。测试一次都不直接调用那个入口。

普通候选与直接调用分开
----------------------
* 普通日常候选：家里那杯水（``v08_matter:use:<id>:<cap>``）、同一件手作
  （``v04_home_craft:card_organizer_box``），以及到了公园、坐在包自己声明的真实长椅
  旁时由 ``v03_body_care:seat_rest_here`` 给出的坐下/歇一会/起身。后者只借 Body 自己
  的 ``RECOVERY_OPEN_FATIGUE`` 与 World 包自己的 ``SIT`` 家具，动作仍走
  ``bodyact:pose:...`` / ``bodyact:rest:...`` 的正式入口；测试用同一个
  ``WorldBodyService.act`` 执行选中的那条，再按 owner 的 tick 推进时间。
* 由 owner API 直接受控调用：``MOVE``（经旅程提交口）以及歇完后的 ``POSE standing``。
  急性卧床候选（``v03_body_care:rest_sleep_like``）只在 ``ACUTE_FATIGUE_THRESHOLD``
  之上出现，本文件证明它在 0.30–0.72 这个普通疲劳档里**不在**候选里，而普通的
  ``seat_rest_here`` 在；全程 ``llm_calls == 0``，没有产品模型参与。

两个分支
--------
* 跳过：在公园不坐不歇、回家也不喝；普通坐下候选仍在可选里，只是没被选，水与手作
  都还在原处，晚些时候照样可选。
* 使用：在公园长椅上真的坐下、打开恢复会话，恢复只按会话打开后经过的有效时长；
  回家真的喝掉一份，再回到同一只纸盒的下一道工序。

Run（WSL/POSIX）::

    python3 -B -m unittest tests.test_body_walk_rest_resume_one_afternoon -v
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
from types import SimpleNamespace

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

_IMPORT_ERROR: Optional[str] = None
try:
    from components.worldgen.instance import init_instance
    import action_intent as ai  # noqa: E402
    import body_lived_needs as bln  # noqa: E402
    import body_runtime as br  # noqa: E402
    import life_body_action_targets as body_actions  # noqa: E402
    import local_surface_observation as lso  # noqa: E402
    import v02_v03_daily_loop_bridge as bridge  # noqa: E402
    import v08_universal_matter as matter  # noqa: E402
    import world_action_resolver as war  # noqa: E402
    import world_body_config as wcfg  # noqa: E402
    import world_body_service as wbsvc  # noqa: E402
    import world_body_substrate as wbs  # noqa: E402
    import world_runtime_data as wrd  # noqa: E402
    import world_travel_delivery as wtd  # noqa: E402
    from chiyo_bundle import world_journey as journey  # noqa: E402
    from components.phone.v04_neighborhood_view import (  # noqa: E402
        mutate_v04_neighborhood_view,
        read_v04_neighborhood_view,
    )
except Exception as error:  # noqa: BLE001 - 原生 Windows 没有 fcntl/AF_UNIX
    _IMPORT_ERROR = "%s: %s" % (type(error).__name__, error)

_POSIX = os.name != "nt" and _IMPORT_ERROR is None
_POSIX_REASON = (
    "真实 World/Body owner 需要 POSIX（fcntl/AF_UNIX）：%s" % (_IMPORT_ERROR or "nt")
)

WORLD_PACKAGE = ROOT / "examples" / "worlds" / "daily_neighborhood_v1"

#: 下午 18:00 JST；公园 06–22 点开放，长椅仍在开放时段。
T0 = datetime(2026, 11, 20, 9, 0, tzinfo=timezone.utc)

#: 走之前：一个普通下午、已经有点累但仍在恢复开门线之下的身体。
PRE_WALK_FATIGUE = 0.26
#: 一个口渴但还没到急性照料线的下午。
THIRST = 0.66

GARMENT_ID = "daily_coat"
GARMENT_LABEL = "藏青风衣"
DRINK_ID = "water_bottle_01"
DRINK_LABEL = "柠檬水"
DRINK_CAP = "sip_water"
DRINK_REF = f"v08_matter:use:{DRINK_ID}:{DRINK_CAP}"
THIRST_RELIEF = 0.30
CRAFT_REF = "v04_home_craft:card_organizer_box"
BOX_ID = "card_organizer_box"
#: The one ordinary seat clue the bridge now emits at a real seat while the Body is
#: tired or resting.  Its direction changes with the body, its identity does not.
SEAT_REST_REF = "v03_body_care:seat_rest_here"


def _iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).isoformat(timespec="seconds").replace(
        "+00:00", "Z"
    )


def _parse_ts(value: str) -> datetime:
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


class _Clock:
    def __init__(self, now: datetime) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now


class _WorldObservation:
    """观察缝：只读同一份 world_state.json；位置权威仍是真实 owner。"""

    def __init__(self, env: dict) -> None:
        self.env = dict(env)
        self.last_observation = None
        self.last_catalog = None

    def __call__(self) -> None:
        import world_foundation as wf
        import world_living_skeleton as wls

        home = Path(self.env["CHIYO_WORLD_HOME"])
        state = wf.WorldStateStore(
            home / "data" / "world" / "world_state.json"
        ).load() or {}
        state = dict(state)
        state.setdefault("world_revision", state.get("revision"))
        self.last_observation = state
        self.last_catalog = {
            item["location_id"]: item for item in wls.location_catalog(self.env)
        }


class _LifeJourneyHarness:
    """把真实的 ``AutonomousLifeCycle.settle_world_journey`` 绑到最小宿主上。

    只提供这个方法实际读取的字段；结算本身（``advance_journey``、World 观察、
    completed 判定、淋雨暴露钩子）用的仍是正式 Life 方法本体。``submit_port``
    由本夹具注入，直接调用同一个 ``WorldBodyService.act``（owner 的唯一写入路径）；
    测试之外的生产调用者仍走正式授权链，这里不新增旁路开关。
    """

    def __init__(self, home: Path, env: dict, port: Any, scratch: Path, now: datetime):
        self.world_home = str(home)
        self.env = dict(env)
        self._v02_v03_day_root = Path(home)
        self.runtime = SimpleNamespace(
            world_action_adapter=SimpleNamespace(
                resolver=SimpleNamespace(submit_port=port)
            )
        )
        self.world_opportunity_provider = _WorldObservation(env)
        self.pause_state_root = Path(scratch) / "life-pause"
        self.last_world_error = None
        self.last_journey_settlement = None
        self.last_world_observation = None
        self.last_world_catalog = None
        self.last_error = None
        self._now = now

    def pause_gate(self) -> dict:
        import life_pause

        return life_pause.gate(self.pause_state_root)

    def _now_iso(self) -> str:
        return _iso(self._now)

    def _observe_position(self) -> tuple[Any, Any]:
        import autonomous_life_cycle as alc

        return alc.AutonomousLifeCycle._observe_position(self)

    def _foreground_activity_ref(self) -> None:
        return None

    def _resolve_cycle_day_root_zero_write(self) -> Path:
        import autonomous_life_cycle as alc

        return alc.AutonomousLifeCycle._resolve_cycle_day_root_zero_write(self)

    def _has_umbrella_in_world_state_zero_write(self, **kwargs: Any) -> bool:
        import autonomous_life_cycle as alc

        return alc.AutonomousLifeCycle._has_umbrella_in_world_state_zero_write(
            self, **kwargs
        )

    def _maybe_record_outdoor_weather_exposure(self, **kwargs: Any):
        import autonomous_life_cycle as alc

        return alc.AutonomousLifeCycle._maybe_record_outdoor_weather_exposure(
            self, **kwargs
        )

    def settle(self, when: datetime, *, settle_only: bool = False) -> dict:
        import autonomous_life_cycle as alc

        return alc.AutonomousLifeCycle.settle_world_journey(
            self, observed_at=_iso(when), settle_only=settle_only
        )


class _JourneySubmitPort:
    """测试专用提交口：把一段 MOVE 直接交给同一个 WorldBodyService.act。

    生产里这一段走 intent gate -> 一次性授权 -> gateway -> Resolver；本文件只替换
    传输，不替换 owner。位置、travel 记录与身体负荷仍由 owner 自己写。
    """

    def __init__(self, fixture: "_AfternoonFixture") -> None:
        self.fixture = fixture

    def submit_move(
        self,
        *,
        destination: str,
        origin: str,
        execution_id: str,
        hermes_home: Any,
        environment: dict,
        now: Any = None,
    ) -> dict:
        out = self.fixture.act(
            "MOVE",
            execution_id=execution_id,
            destination_location_id=destination,
        )
        if out.get("status") == "applied":
            return {"kind": "MOVE_TO", "status": "applied", "formal": True}
        return {
            "kind": "MOVE_TO",
            "status": "rejected",
            "formal": True,
            "reason_code": out.get("reason_code") or "SEGMENT_REJECTED",
        }


def prepare_instance(tmp: Path, *, fatigue: float = PRE_WALK_FATIGUE) -> Path:
    """在 ``tmp/home`` 上建一份真实原生实例存档，只做一次。

    独立的冷启动验收由父测试先调用这里建盘，随后每个子进程只打开同一份存档；
    重新打开时不得再走这里，否则就是让 fixture 替世界重写状态。
    """

    tmp = Path(tmp)
    home = tmp / "home"
    init_instance(WORLD_PACKAGE, home)
    (home / "phone").mkdir(parents=True, exist_ok=True)
    wid = json.loads(
        (home / "data" / "world" / "world_state.json").read_text("utf-8")
    )["world_id"]
    (home / "run").mkdir(parents=True, exist_ok=True)
    wbs.SubstrateStore(wbs.substrate_path(home)).save(
        wbs.initial_substrate(world_id=wid)
    )
    body_dir = home / "data" / "body"
    profile = bln.build_profile(
        hunger=0.30,
        thirst=THIRST,
        toilet=0.10,
        rise_per_hour={"hunger": 0.0, "thirst": 0.0, "toilet": 0.0},
        body_id="chiyo_body",
    )
    bln.save_profile(body_dir, profile)
    runtime = br.initial_runtime(at=T0, lived_needs=bln.initial_state(profile))
    runtime["somatic"]["fatigue"] = float(fatigue)
    br.BodyStore(body_dir).save_runtime(runtime)
    return home


class _AfternoonFixture:
    """一个临时原生实例、一具真身体、一个真 ``WorldBodyService``、同一套旅程引擎。

    ``root`` 给定时打开既有存档（``root/home``），``initialize=False`` 时一格盘都
    不重写；独立的跨进程验收就是这样让 A/B/C 共用同一份实例的。
    """

    def __init__(
        self,
        *,
        case: unittest.TestCase,
        fatigue: float = PRE_WALK_FATIGUE,
        root: Optional[Path] = None,
        now: Optional[datetime] = None,
        initialize: bool = True,
    ):
        self.case = case
        if root is None:
            self.tmp = Path(tempfile.mkdtemp(prefix="afternoon-walk-rest-"))
            self._owns_tmp = True
        else:
            self.tmp = Path(root)
            self._owns_tmp = False
        self.home = self.tmp / "home"
        if initialize:
            prepare_instance(self.tmp, fatigue=fatigue)
        wid = json.loads(
            (self.home / "data" / "world" / "world_state.json").read_text("utf-8")
        )["world_id"]
        self.world_id = wid
        (self.home / "run").mkdir(parents=True, exist_ok=True)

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
            "WORLD_ACTION_LIFECYCLE_PATH": str(
                self.home / "run" / "action_lifecycle.jsonl"
            ),
            "NYAIRO_WORLD_BRIDGE_DIR": str(
                ROOT / "components" / "world" / "service" / "bridge"
            ),
            "WORLD_BODY_INTEGRATION_MODE": "canonical",
        }
        self.environment[ai.GATE_ENV] = ai.GATE_CANONICAL
        os.environ.update(self.environment)
        wrd.reset_cache()

        self.clock = _Clock(now if now is not None else T0)
        self.body_store = br.BodyStore(self.home / "data" / "body")

        config = wcfg.load_config(
            dict(self.environment),
            runtime_root=ROOT / "components" / "world",
            world_home=self.home,
            runtime_mode="canonical",
            authority="production",
            world_id=wid,
        )
        self.service = wbsvc.WorldBodyService(
            config,
            clock=self.clock,
            instance_id="afternoon-walk-%d" % os.getpid(),
            tick_seconds=3600.0,
        )
        self.service.startup()
        self.port = _JourneySubmitPort(self)
        self.life = _LifeJourneyHarness(
            self.home, self.environment, self.port, self.tmp, self.clock.now
        )
        self._seq = 0
        self.last_settle: dict[str, Any] = {}

    # -- lifecycle ---------------------------------------------------------
    def close(self) -> None:
        try:
            self.service.shutdown()
        finally:
            os.environ.clear()
            os.environ.update(self._saved_env)
            wrd.reset_cache()
            if self._owns_tmp:
                shutil.rmtree(str(self.tmp), ignore_errors=True)

    # -- owner entries -----------------------------------------------------
    def act(self, action: str, *, execution_id: Optional[str] = None,
            **params: Any) -> dict:
        if execution_id is None:
            self._seq += 1
            execution_id = "afternoon:%s:%02d" % (action.lower(), self._seq)
        return self.service.act(
            {
                "action": action,
                "execution_id": execution_id,
                "actor_id": "chiyo",
                "body_id": "chiyo_body",
                "authority": war.AUTHORITY_VERIFIED_MAIN_SELF,
                "confirm_apply": True,
                "observed_dependencies": self.service.resolver._dependencies(),
                "params": dict(params),
            }
        )

    def travel(self, target: str) -> dict:
        """One real journey to ``target``; every hop settles through the owner."""

        accepted = journey.accept_journey(
            target=target,
            hermes_home=self.home,
            environment=self.environment,
            now=self.clock.now,
            submit_port=self.port,
        )
        self.case.assertIn(
            accepted.get("status"), {"started", "in_transit", "pending"}, accepted
        )
        proj = accepted
        for _ in range(16):
            if proj.get("status") == "completed":
                return self.last_settle
            due_raw = proj.get("expected_arrival_at")
            self.case.assertTrue(due_raw, proj)
            due = _parse_ts(due_raw)
            self.clock.now = due
            settled = self.life.settle(due, settle_only=False)
            tick = self.service.tick() or {}
            self._record_billed(tick)
            if settled.get("journey_status") == "completed":
                self.last_settle = dict(settled)
                self.case.assertEqual(
                    self.place(), target, settled
                )
                return self.last_settle
            self.case.assertIn(
                settled.get("journey_status"), {"started", "in_transit"}, settled
            )
            proj = {
                "status": settled.get("journey_status"),
                "expected_arrival_at": settled.get("expected_arrival_at"),
            }
        self.case.fail("journey did not complete: %r" % (accepted,))

    def _record_billed(self, tick: dict) -> None:
        settlement = None
        arrival = tick.get("arrival") or {}
        if isinstance(arrival, dict):
            settlement = arrival.get("settlement")
        if not isinstance(settlement, dict):
            for item in ((tick.get("pending_settlement") or {}).get("settled") or []):
                if isinstance(item, dict) and item.get("movement_seconds") is not None:
                    settlement = item
                    break
        if isinstance(settlement, dict) and settlement.get("movement_seconds") is not None:
            self.case.assertIn(
                settlement.get("movement_source"),
                (bcon_measured(), bcon_recovered()),
                settlement,
            )

    def sit(self) -> dict:
        orientation = (self.service.resolver._substrate() or {}).get("orientation")
        self.case.assertIn(
            orientation, ("north", "south", "east", "west", "up", "down")
        )
        out = self.act("POSE", pose="seated", orientation=orientation)
        self.case.assertEqual(out.get("status"), "applied", out)
        return out

    def stand(self) -> dict:
        orientation = (self.service.resolver._substrate() or {}).get("orientation")
        out = self.act("POSE", pose="standing", orientation=orientation)
        self.case.assertEqual(out.get("status"), "applied", out)
        return out

    def rest_start(self) -> dict:
        return self.act("REST", state="start", mode="rest")

    def rest_stop(self) -> dict:
        return self.act("REST", state="stop", mode="rest")

    def tick_after(self, seconds: int) -> Optional[dict]:
        if seconds:
            self.clock.now = self.clock.now + timedelta(seconds=seconds)
        return self.service.tick()

    # -- v04 real entries --------------------------------------------------
    def v04_mutate(self, payload: dict, *, now: datetime,
                   actor: str = "subject") -> dict:
        code, body = mutate_v04_neighborhood_view(
            self.home, payload, actor_side=actor, now_iso=_iso(now)
        )
        self.case.assertEqual(code, 200, body)
        return body

    def set_drizzle(self, *, now: datetime) -> None:
        self.v04_mutate(
            {
                "action": "set_local_weather",
                "weather": "drizzle",
                "airflow": "medium",
                "season": "winter",
            },
            now=now,
            actor="partner",
        )

    def wear_dry_coat(self, *, now: datetime) -> None:
        from components.phone import somatic_comfort_view as somatic

        code, body = somatic.mutate_somatic_comfort_view(
            self.home,
            {
                "action": "wear_outerwear",
                "garment_id": GARMENT_ID,
                "label": GARMENT_LABEL,
                "dryness": "dry",
            },
            actor_side="her",
            now_iso=_iso(now),
        )
        self.case.assertEqual(code, 200, body)

    def cut_one_divider(self, *, now: datetime) -> dict:
        self.v04_mutate(
            {
                "action": "craft_paper_or_box",
                "operation": "box_step",
                "target_step": "divider_cut",
                "units": 1,
            },
            now=now,
        )
        return self.v04_state()["craft_bench"]["card_organizer_box"]

    def introduce_drink(self, *, now: datetime, portions: int = 2) -> None:
        receipt = matter.compose_open_act(
            self.home,
            {
                "intent_cn": "把柠檬水放到手边",
                "steps": [
                    {
                        "op": "INTRODUCE_ITEM",
                        "object_id": DRINK_ID,
                        "label_cn": DRINK_LABEL,
                        "item_kind": "drink",
                        "target_parent_id": "home_staging_corner",
                        "portions": portions,
                        "use_profile": {
                            "capabilities": [
                                {
                                    "capability_id": DRINK_CAP,
                                    "kind": "consume",
                                    "need_effects": {"thirst": THIRST_RELIEF},
                                }
                            ]
                        },
                    }
                ],
            },
            now_iso=_iso(now),
        )
        self.case.assertEqual(receipt["status"], "applied", receipt)

    # -- reads -------------------------------------------------------------
    def place(self) -> str:
        return str(
            ((self.service.resolver._world_state() or {}).get("location") or {}).get(
                "place_id"
            )
            or ""
        )

    def fatigue(self) -> float:
        return float(self.service.body_state["somatic"]["fatigue"])

    def recovery(self) -> dict[str, Any]:
        return dict(self.service.body_state.get("recovery") or {})

    def pose(self) -> str:
        return str((self.service.resolver._substrate() or {}).get("pose") or "")

    def rest_entry(self) -> dict[str, Any]:
        doc = self.service.gateway_surface.get_available_actions()
        return next(item for item in doc["actions"] if item.get("verb") == "REST")

    def runtime_state(self) -> dict[str, Any]:
        return json.loads(
            (self.home / "data" / "body" / "runtime.json").read_text("utf-8")
        )

    def thirst(self) -> float:
        return float(self.runtime_state()["lived_needs"]["levels"]["thirst"])

    def v04_state(self) -> dict[str, Any]:
        return json.loads(
            (self.home / "world" / "v04_neighborhood_state.json").read_text("utf-8")
        )

    def box(self) -> dict[str, Any]:
        return dict(self.v04_state()["craft_bench"]["card_organizer_box"])

    def drink(self) -> dict[str, Any]:
        state = matter._read_state_zero_write(self.home)
        return dict(state["matter_objects"][DRINK_ID])

    def garment(self) -> dict[str, Any]:
        path = self.home / "phone" / "somatic_comfort.json"
        doc = json.loads(path.read_text("utf-8"))
        return dict(doc.get("garment") or {})

    def park_seats(self) -> dict[str, dict[str, Any]]:
        projected = lso.seat_surfaces_for_place(
            WORLD_PACKAGE, "park", now_iso=_iso(self.clock.now)
        )
        return {
            str(item["object_id"]): item for item in (projected.get("seats") or [])
        }

    def home_chair(self) -> dict[str, Any]:
        scene = json.loads((WORLD_PACKAGE / "scene.json").read_text("utf-8"))
        objects = json.loads((WORLD_PACKAGE / "objects.json").read_text("utf-8"))
        nav = (scene.get("navigation") or {}).get("home") or {}
        furniture = (nav.get("furniture_map") or {}).get("living") or []
        rows = {
            str(row.get("object_id")): dict(row)
            for row in (objects.get("objects") or [])
            if isinstance(row, dict)
        }
        self.case.assertIn("chair_home", furniture)
        return rows["chair_home"]

    # -- daily candidates --------------------------------------------------
    def collect(self, *, now: datetime) -> dict[str, Any]:
        return bridge.collect_v02_v03_loop_candidates(
            self.home, now_iso=_iso(now)
        )

    @staticmethod
    def descriptors(collected: dict) -> dict[str, dict[str, Any]]:
        return {
            str(desc.get("source_ref") or ""): dict(desc)
            for desc in (collected.get("descriptors") or {}).values()
            if isinstance(desc, dict)
        }

    def choose(self, collected: dict, ref: str, *, now: datetime,
               decision_id: str) -> dict[str, Any]:
        event = bridge.v02_v03_round_event_for_selected_candidate(
            collected, ref, now_iso=_iso(now), decision_id=decision_id
        )
        self.case.assertIsNotNone(event, ref)
        return bridge.settle_v02_v03_round_consequences(
            self.home, event, now_iso=_iso(now)
        )

    def choose_seat_body_action(self, ref: str, *, now: datetime,
                                decision_id: str) -> tuple[dict, dict]:
        """Choose one ordinary seat clue, run its real ``bodyact:`` target, then settle.

        The order mirrors the Life cycle: the World step is submitted first, the owner's
        receipt is real, and the bridge settlement follows.  ``target_ref`` is decoded by
        the same ``life_body_action_targets`` parser the cycle uses, so the test never
        re-spells a pose or a rest parameter.
        """

        collected = self.collect(now=now)
        desc = self.descriptors(collected).get(ref)
        self.case.assertIsNotNone(desc, ref)
        parsed = body_actions.parse_body_action_target(desc.get("target_ref"))
        self.case.assertIsNotNone(parsed, desc)
        out = self.act(parsed["verb"], **parsed["params"])
        self.case.assertEqual(out.get("status"), "applied", out)
        settled = self.choose(
            collected, ref, now=now, decision_id=decision_id
        )
        self.case.assertEqual(settled.get("status"), "APPLIED", settled)
        return dict(desc), settled


def bcon_measured() -> str:
    import body_consequence as bcon

    return bcon.MEASUREMENT_MEASURED_TRAVEL


def bcon_recovered() -> str:
    import body_consequence as bcon

    return bcon.MEASUREMENT_MEASURED_TRAVEL_RECOVERED


class _AfternoonBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if not _POSIX:
            raise unittest.SkipTest(_POSIX_REASON)

    def setUp(self) -> None:
        self.f = _AfternoonFixture(case=self)
        self.addCleanup(self.f.close)
        now = T0
        self.f.set_drizzle(now=now)
        self.f.wear_dry_coat(now=now)
        self.f.introduce_drink(now=now, portions=2)
        self.f.clock.now = now + timedelta(minutes=1)
        self.box_before = self.f.cut_one_divider(now=self.f.clock.now)
        self.assertEqual(self.box_before["box_id"], BOX_ID)
        self.assertEqual(self.box_before["step"], "divider_cut")
        self.assertEqual(self.box_before["dividers_cut"], 1)
        self.cut_at = self.box_before["dividers"][0]["cut_at"]

    # -- one real afternoon, driven only through owner entries -------------
    def walk_out_to_park(self) -> None:
        self.f.clock.now += timedelta(minutes=5)
        self.f.travel("reading_point")
        self.assertEqual(self.f.place(), "reading_point")

        self.f.clock.now += timedelta(minutes=2)
        self.f.travel("park")
        self.assertEqual(self.f.place(), "park")

        # 沿环园步道再走一小圈，让这一下午真的有步行负荷，而不是一步到座。
        self.f.clock.now += timedelta(minutes=1)
        self.f.travel("street_corner")
        self.f.clock.now += timedelta(minutes=1)
        self.f.travel("park")

    def walk_home(self) -> dict[str, Any]:
        self.f.clock.now += timedelta(minutes=1)
        settled = self.f.travel("home")
        self.assertEqual(self.f.place(), "home")
        return settled


class AfternoonWalkRestResumeTest(_AfternoonBase):
    def test_01_the_walk_itself_records_real_drizzle_exposure_on_the_coat(self) -> None:
        # 走之前：天气是毛毛雨，但身上这件外套还是干的——天气档位不是淋湿证据。
        self.assertEqual(self.f.garment()["dryness"], "dry")

        self.walk_out_to_park()
        at_park = self.f.garment()
        self.assertEqual(at_park["garment_id"], GARMENT_ID)
        self.assertEqual(at_park["state"], "wear")
        self.assertEqual(at_park["dryness"], "damp")
        self.assertEqual(at_park["dampness_source"], "verified_outdoor_rain_exposure")

        # 回家这一段由旅程自己结算，测试没有直接调用暴露入口。
        settled = self.walk_home()
        exposure = settled.get("outdoor_weather_exposure") or {}
        self.assertTrue(exposure.get("exposed"), exposure)
        self.assertEqual(exposure.get("dryness"), "damp", exposure)
        self.assertEqual(exposure.get("weather"), "drizzle", exposure)
        self.assertGreaterEqual(
            float(exposure.get("duration_seconds") or 0), 180.0, exposure
        )
        self.assertEqual(exposure.get("place_id"), "street_front", exposure)
        self.assertEqual(exposure.get("dampness_source"), at_park["dampness_source"])

        after = self.f.garment()
        self.assertEqual(after["state"], "wear")
        self.assertEqual(after["dryness"], "damp")
        self.assertEqual(after["garment_id"], GARMENT_ID)

    def test_02_skip_rest_and_drink_and_leave_the_work_where_it_was(self) -> None:
        self.walk_out_to_park()
        tired = self.f.fatigue()
        self.assertGreater(tired, br.RECOVERY_OPEN_FATIGUE)

        # 公园里真的有一张包自己声明的长椅；普通候选现在真能看见它并给出一条
        # "坐下歇一会儿"——疲劳档仍在急性线之下，所以急性卧床候选不在。
        seats = self.f.park_seats()
        self.assertIn("bench_park", seats)
        self.assertEqual(seats["bench_park"]["sitting_affordance"], "SIT")
        self.assertEqual(seats["bench_park"]["location_id"], "park")
        self.assertNotEqual(
            self.f.rest_entry().get("start_blocked_reason"), None
        )  # still standing
        collected_at_park = self.f.collect(now=self.f.clock.now)
        descs_at_park = self.f.descriptors(collected_at_park)
        refs_at_park = set(descs_at_park)
        self.assertNotIn("v03_body_care:rest_sleep_like", refs_at_park)
        self.assertIn(SEAT_REST_REF, refs_at_park)
        self.assertEqual(
            descs_at_park[SEAT_REST_REF]["ordinary_body_action"], "sit"
        )
        self.assertEqual(
            descs_at_park[SEAT_REST_REF]["seat_object_id"], "bench_park"
        )
        self.assertEqual(
            descs_at_park[SEAT_REST_REF]["seat_place_id"], "park"
        )

        # 跳过休息：不选那条候选、不坐下、不打开恢复会话，继续走回家。
        self.assertEqual(self.f.pose(), "standing")
        self.assertEqual(self.f.recovery()["state"], "inactive")
        self.walk_home()
        self.assertEqual(self.f.pose(), "standing")
        self.assertGreaterEqual(self.f.fatigue(), tired)
        self.assertEqual(self.f.recovery()["state"], "inactive")

        # 回家也不喝：水仍是两份，手作仍停在同一道工序。
        collected = self.f.collect(now=self.f.clock.now)
        descs = self.f.descriptors(collected)
        self.assertIn(DRINK_REF, descs)
        self.assertIn(CRAFT_REF, descs)
        self.assertEqual(self.f.drink()["portions_left"], 2)
        self.assertAlmostEqual(self.f.thirst(), THIRST, places=4)
        self.assertEqual(self.f.box()["box_id"], BOX_ID)
        self.assertEqual(self.f.box()["step"], "divider_cut")
        self.assertEqual(self.f.box()["dividers_cut"], 1)
        self.assertEqual(self.f.box()["dividers"][0]["cut_at"], self.cut_at)

        # 延后不是拒绝：半小时后同两件仍然可选，什么都没被替她做掉。
        later = self.f.clock.now + timedelta(minutes=30)
        later_refs = set(self.f.descriptors(self.f.collect(now=later)))
        self.assertIn(DRINK_REF, later_refs)
        self.assertIn(CRAFT_REF, later_refs)
        self.assertEqual(self.f.drink()["portions_left"], 2)
        self.assertAlmostEqual(self.f.thirst(), THIRST, places=4)
        self.assertEqual(self.f.box()["step"], "divider_cut")

    def test_03_sit_rest_drink_and_resume_the_same_craft_box(self) -> None:
        self.walk_out_to_park()
        tired = self.f.fatigue()
        self.assertGreater(tired, br.RECOVERY_OPEN_FATIGUE)

        # 普通候选真的看见脚下的长椅：选"坐下"走 World 的 POSE，再选"歇一会儿"
        # 走同一个 World 的 REST start。坐下不瞬间回满，打开会话也不改变这一瞬的疲劳。
        sit_desc, _ = self.f.choose_seat_body_action(
            SEAT_REST_REF, now=self.f.clock.now,
            decision_id="afternoon-seat-sit",
        )
        self.assertEqual(sit_desc["ordinary_body_action"], "sit")
        self.assertEqual(sit_desc["seat_object_id"], "bench_park")
        self.assertEqual(sit_desc["seat_place_id"], "park")
        self.assertEqual(self.f.pose(), "seated")
        after_sit = self.f.fatigue()
        self.assertTrue(self.f.rest_entry()["start_available"], self.f.rest_entry())

        rest_desc, _ = self.f.choose_seat_body_action(
            SEAT_REST_REF, now=self.f.clock.now,
            decision_id="afternoon-seat-rest",
        )
        self.assertEqual(rest_desc["ordinary_body_action"], "rest")
        self.assertEqual(self.f.recovery()["state"], "active")
        self.assertAlmostEqual(self.f.fatigue(), after_sit, places=12)

        # 只有会话打开后经过的有效时间才形成恢复。
        self.f.tick_after(10 * 60)
        after_first = self.f.fatigue()
        self.assertLess(after_first, after_sit)
        self.f.tick_after(10 * 60)
        after_second = self.f.fatigue()
        self.assertLess(after_second, after_first)

        # 歇够了也从普通候选里起身；REST stop 仍是同一个 owner 入口。
        stop_desc, _ = self.f.choose_seat_body_action(
            SEAT_REST_REF, now=self.f.clock.now,
            decision_id="afternoon-seat-stop",
        )
        self.assertEqual(stop_desc["ordinary_body_action"], "stop")
        self.assertNotEqual(self.f.recovery()["state"], "active")
        self.f.stand()
        self.walk_home()

        # 家里的椅子是同一个世界包里的真实家具；水与手作都是普通候选。
        chair = self.f.home_chair()
        self.assertEqual(chair["location_id"], "home")
        collected = self.f.collect(now=self.f.clock.now)
        descs = self.f.descriptors(collected)
        self.assertIn(DRINK_REF, descs)
        self.assertIn(CRAFT_REF, descs)

        # 真的用掉一份水：份数、口渴与身体回执一起变。
        before_thirst = self.f.thirst()
        drank = self.f.choose(
            collected, DRINK_REF, now=self.f.clock.now,
            decision_id="afternoon-drink-one",
        )
        self.assertEqual(drank["status"], "APPLIED", drank)
        self.assertEqual(self.f.drink()["portions_left"], 1)
        self.assertAlmostEqual(
            self.f.thirst(), before_thirst - THIRST_RELIEF, places=4
        )
        # 让 Body owner 从盘上读回这次回执。
        self.f.tick_after(0)
        self.assertAlmostEqual(self.f.thirst(), before_thirst - THIRST_RELIEF, places=4)

        # 回到同一只纸盒的下一道工序：box_id 不变，已裁的隔板连切口时刻都还在。
        resumed_at = self.f.clock.now + timedelta(minutes=2)
        before_box = self.f.box()
        resumed = self.f.choose(
            self.f.collect(now=resumed_at), CRAFT_REF, now=resumed_at,
            decision_id="afternoon-resume-craft",
        )
        self.assertEqual(resumed["status"], "APPLIED", resumed)
        after_box = self.f.box()
        self.assertEqual(after_box["box_id"], BOX_ID)
        self.assertEqual(before_box["step"], "divider_cut")
        self.assertEqual(after_box["step"], "trial_fitted")
        self.assertEqual(after_box["dividers_cut"], 1)
        self.assertEqual(after_box["dividers"][0]["cut_at"], self.cut_at)
        self.assertEqual(
            after_box["dividers"][0]["divider_id"],
            before_box["dividers"][0]["divider_id"],
        )

        # 同一个身体、同一段时间：地点、时间、衣物与口渴都从盘上回答。
        self.assertEqual(self.f.place(), "home")
        self.assertLess(self.f.fatigue(), tired)
        self.assertNotEqual(self.f.recovery()["state"], "active")
        self.assertAlmostEqual(self.f.thirst(), THIRST - THIRST_RELIEF, places=4)
        self.assertEqual(self.f.garment()["dryness"], "damp")


if __name__ == "__main__":
    unittest.main(verbosity=2)
