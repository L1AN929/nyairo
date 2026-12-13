#!/usr/bin/env python3
"""0.3 Ch.33/34/37 — 同一个下午，窗边刺眼或雨点溅进来时，从真实微区条件出发，
经**普通日常候选**挪到里面，再接着做同一只真实纸盒。

这一篇补的是既有三段证明之间缺的那条线
--------------------------------------
* ``test_v08_microzone_ecology`` 直接调用 ``adjust_microzone_comfort``；
* ``test_v08_microzone_salience_gate`` 的候选扫描 mock 了 view，桥映射用虚构
  ``work:essay_3``；
* ``test_body_posture_while_working`` 用了真实手作和真实 owner，但没有窗边微区。

这里只用同一个临时原生实例、同一具身体、同一只 ``card_organizer_box``：先真的裁下
第一块隔板（``divider_cut``，不是最终态），再用真实 owner 入口申报“本人在窗边、
窗关着 / 下着雨窗开着”，让 ``v08_microzone_ecology`` 从真实街区天气和真实 somatic
状态读出 ``window_side=glare``（或 ``rain_splash``）、``desk_inner=comfortable``。
然后走普通候选的正式链路：``collect_v02_v03_loop_candidates`` ->
``v02_v03_round_event_for_selected_candidate`` -> ``settle_v02_v03_round_consequences``
-> 真实 ``_settle_v08_microzone_adjust`` -> ``adjust_microzone_comfort``。

语义说明（不在测试里编事实）
----------------------------
* 微区 ``active_spot_id`` 的权威是 ``world/v08_microzone_state.json``；一旦它存在，
  ``home/bedroom -> window_side`` 这种粗粒度地点映射只是“没有微区状态时的兜底”，
  不会覆盖已经写在微区状态里的 ``desk_inner``。
* somatic ``local_position`` 是手机侧**独立**的本人申报；微区调整不会改写它。测试
  如实保留 ``window_side`` 申报，不冒充“挪座位顺便改了局部位置”。窗关着时热感觉
  按 ``WINDOW_CLOSED_NO_THERMAL_SOURCE`` 如实为 ``none``；雨天开着窗、她仍在窗边时
  是手机 owner 自己 ``local:window:open + local:position:window_side`` 的权威投影。
  一旦微区把 ``active_spot_id`` 挪到 ``desk_inner``，同一份旧申报不再投影“当前位置
  在窗边所以 cool”，而是 ``NO_WINDOW_PROXIMITY_EVIDENCE``；真实 owner 挪回
  ``window_side`` 后开窗冷感恢复。两个 owner 的落盘状态全程不被读面改写。
* 作品进度只由 v0.4 手作 owner 决定；挪座位前后 ``box_id / step / divider_id /
  cut_at`` 保持一致，之后普通继续工作候选仍在，真实的下一道工序也还能做。

Run（WSL/POSIX）::

    python3 -B -m unittest tests.test_body_window_work_continuity -v
"""

from __future__ import annotations

import json
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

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
    from tests.test_body_walk_rest_resume_one_afternoon import (  # noqa: E402
        BOX_ID,
        _AfternoonFixture,
        _POSIX,
        _POSIX_REASON,
        _iso,
    )
    from components.phone import somatic_comfort_view as somatic  # noqa: E402
    from components.phone import v08_living_traces_view as living_traces  # noqa: E402
    from components.world.scripts import instance_paths  # noqa: E402
    from components.world.scripts import v08_microzone_ecology as microzone  # noqa: E402
    import v02_v03_daily_loop_bridge as bridge  # noqa: E402
except Exception as error:  # noqa: BLE001 - 原生 World/Body owner 需要 POSIX
    _IMPORT_ERROR = "%s: %s" % (type(error).__name__, error)

_POSIX = _POSIX and _IMPORT_ERROR is None
_POSIX_REASON = _POSIX_REASON if _IMPORT_ERROR is None else (
    "真实 World/Body owner 需要 POSIX：%s" % _IMPORT_ERROR
)

LOCAL_TZ = timezone(timedelta(hours=8))
#: 设计允许的普通下午：14:00 +08，晴天时窗边是自然眩光。
AFTERNOON = datetime(2026, 11, 21, 6, 0, tzinfo=timezone.utc)
CRAFT_REF = "v04_home_craft:card_organizer_box"
MZ_SHIFT_REF = "v08_microzone:shift_from_glare_or_rain"
PRESERVE_NOTE = "已裁 1 块隔板，停在 divider_cut"
GLARE_REASON = "窗边光线刺眼"
RAIN_REASON = "开着窗雨点容易潲进来"


def _local(moment: datetime) -> str:
    return moment.astimezone(LOCAL_TZ).isoformat(timespec="seconds")


class WindowWorkContinuityTest(unittest.TestCase):
    """同实例：真实窗边条件 -> 普通候选 -> 真实结算 -> 再读位置/身体/作品。"""

    @classmethod
    def setUpClass(cls) -> None:
        if not _POSIX:
            raise unittest.SkipTest(_POSIX_REASON)

    def setUp(self) -> None:
        self.f = _AfternoonFixture(case=self)
        self.addCleanup(self.f.close)
        self.now = AFTERNOON
        self.f.clock.now = self.now
        location = json.loads(
            (self.f.home / "data" / "world" / "world_state.json").read_text("utf-8")
        ).get("location") or {}
        self.place = str(location.get("place_id") or "home")
        self.area = str(location.get("area_id") or "")
        self.assertTrue(self.area, "the instance must publish its own area")
        self.set_weather("clear")

    # -- real owner entries ------------------------------------------------
    def set_weather(self, weather: str) -> None:
        self.f.v04_mutate(
            {
                "action": "set_local_weather",
                "weather": weather,
                "airflow": "medium",
                "season": "autumn",
            },
            now=self.now,
            actor="partner",
        )

    def declare_here(self, zone: str) -> None:
        code, body = somatic.mutate_somatic_comfort_view(
            self.f.home,
            {"action": "set_local_position", "zone": zone},
            actor_side="her",
            place_id=self.place,
            area_id=self.area,
            now_iso=_iso(self.now),
        )
        self.assertEqual(code, 200, body)

    def set_window(self, state: str) -> None:
        code, body = somatic.mutate_somatic_comfort_view(
            self.f.home,
            {"action": "set_window", "state": state},
            actor_side="her",
            place_id=self.place,
            area_id=self.area,
            now_iso=_iso(self.now),
        )
        self.assertEqual(code, 200, body)

    def move_here(self, spot_id: str) -> dict[str, Any]:
        """真实微区 owner：把她挪到某个 spot（不是测试直接改 JSON）。"""

        receipt = microzone.adjust_microzone_comfort(
            self.f.home,
            {"target_spot_id": spot_id},
            actor_side="subject",
            now_iso=_local(self.now),
        )
        self.assertEqual(receipt.get("status"), "applied", receipt)
        return dict(receipt.get("microzone_ecology") or {})

    def seed_preserved_work(self) -> dict[str, Any]:
        """申报“手头这件活”的断点；这是真实微区 owner 的普通写入，不是测试编 JSON。"""

        receipt = microzone.adjust_microzone_comfort(
            self.f.home,
            {
                "preserve_work_ref": CRAFT_REF,
                "preserve_breakpoint_cn": PRESERVE_NOTE,
            },
            actor_side="subject",
            now_iso=_local(self.now),
        )
        self.assertEqual(receipt.get("status"), "applied", receipt)
        return dict(receipt.get("microzone_ecology") or {})

    def start_work(self) -> dict[str, Any]:
        now = self.now + timedelta(minutes=1)
        self.now = now
        self.f.clock.now = now
        box = self.f.cut_one_divider(now=now)
        self.assertEqual(box["box_id"], BOX_ID)
        self.assertEqual(box["step"], "divider_cut")
        self.assertEqual(box["dividers_cut"], 1)
        self.assertNotIn(box["step"], ("finished", "set_aside"))
        return box

    # -- reads -------------------------------------------------------------
    def microzone_view(self) -> dict[str, Any]:
        return microzone.read_microzone_ecology_view(
            self.f.home, actor_side="subject", now_iso=_local(self.now)
        )

    def spots(self, view: dict[str, Any]) -> dict[str, dict[str, Any]]:
        return {str(row["spot_id"]): dict(row) for row in view.get("spots") or []}

    def collect(self) -> dict[str, Any]:
        return bridge.collect_v02_v03_loop_candidates(
            self.f.home, now_iso=_local(self.now)
        )

    @staticmethod
    def descriptors(collected: dict[str, Any]) -> dict[str, dict[str, Any]]:
        return {
            str(desc.get("source_ref") or ""): dict(desc)
            for desc in (collected.get("descriptors") or {}).values()
            if isinstance(desc, dict)
        }

    def box(self) -> dict[str, Any]:
        return dict(self.f.v04_state()["craft_bench"][BOX_ID])

    def somatic_state(self) -> tuple[dict[str, Any], Optional[str]]:
        return somatic.read_state(self.f.home)

    def thermal_block(self) -> dict[str, Any]:
        state, reason = self.somatic_state()
        world_result = {
            "ok": True,
            "data": {
                "location": {
                    "status": "available",
                    "place_id": self.place,
                    "area_id": self.area,
                    "home": True,
                },
                "world": {"local_time": _local(self.now)},
                "local_environment": {
                    "light": {"status": "known", "power": 0.5, "band": "day"}
                },
                "travel": {"status": "idle"},
            },
        }
        block = somatic.somatic_block(
            world_result=world_result,
            body_view={"status": "available", "data": {"pose": "seated"}},
            state=state,
            state_reason=reason,
            now_iso=_local(self.now),
        )
        return dict(block["modalities"]["thermal"])

    def mz_state_bytes(self) -> bytes:
        return microzone.state_path(self.f.home).read_bytes()

    # -- ordinary round entry ---------------------------------------------
    def shift_through_the_ordinary_round(
        self, collected: dict[str, Any], *, decision_id: str
    ) -> dict[str, Any]:
        event = bridge.v02_v03_round_event_for_selected_candidate(
            collected,
            MZ_SHIFT_REF,
            now_iso=_local(self.now),
            decision_id=decision_id,
        )
        self.assertIsNotNone(event, "the ordinary clue must round-trip to an event")
        self.assertEqual(event.get("action_kind"), "ADJUST_MICROZONE", event)
        self.assertEqual(event.get("target_spot_id"), "desk_inner", event)
        settled = bridge.settle_v02_v03_round_consequences(
            self.f.home, event, now_iso=_local(self.now)
        )
        self.assertEqual(settled.get("status"), "APPLIED", settled)
        self.assertIn("world.v08_microzone_state", settled.get("slices_updated") or [])
        self.assertEqual(
            (settled.get("details") or {}).get("v08_microzone_adjust", {}).get("status"),
            "applied",
            settled,
        )
        return settled

    # -- 1 ---------------------------------------------------------------
    def test_01_afternoon_glare_shift_keeps_the_same_real_box(self) -> None:
        self.declare_here("window_side")
        self.set_window("closed")
        before = self.start_work()
        cut_at = before["dividers"][0]["cut_at"]
        divider_id = before["dividers"][0]["divider_id"]

        seeded = self.seed_preserved_work()
        self.assertEqual(seeded.get("active_spot_id"), "window_side", seeded)
        self.assertEqual(seeded.get("preserved_work_ref"), CRAFT_REF, seeded)

        # 真实微区读面：窗边是设计允许的下午自然眩光，内侧书桌舒服。
        view = self.microzone_view()
        spots = self.spots(view)
        self.assertEqual(view.get("active_spot_id"), "window_side", view)
        self.assertEqual(spots["window_side"]["light_quality"], "glare", spots)
        self.assertEqual(spots["desk_inner"]["light_quality"], "comfortable", spots)
        self.assertIn(GLARE_REASON, view.get("salient_reasons") or [])
        self.assertEqual(view.get("llm_calls"), 0)

        # 普通候选真的出现；暂缓这一轮不选，它必须零副作用。
        state_before = self.mz_state_bytes()
        collected = self.collect()
        desc = self.descriptors(collected).get(MZ_SHIFT_REF)
        self.assertIsNotNone(desc, "the ordinary scan must offer the window-side shift")
        self.assertEqual(desc["action_family"], "adjust_microzone_comfort", desc)
        self.assertEqual(desc["target_spot_id"], "desk_inner", desc)
        self.assertEqual(desc["shift_reason"], "glare", desc)
        self.assertEqual(desc["preserve_work_ref"], CRAFT_REF, desc)
        self.assertEqual(desc["preserve_breakpoint_cn"], PRESERVE_NOTE, desc)
        self.assertEqual(desc["availability_basis"], "V08_MICROZONE_SALIENT_CONDITION")

        self.assertEqual(self.mz_state_bytes(), state_before, "a deferred clue must not write")
        self.assertEqual(self.microzone_view().get("active_spot_id"), "window_side")
        deferred_box = self.box()
        self.assertEqual(deferred_box["step"], "divider_cut")
        self.assertEqual(deferred_box["dividers_cut"], 1)
        self.assertEqual(deferred_box["dividers"][0]["cut_at"], cut_at)
        self.assertEqual(deferred_box["dividers"][0]["divider_id"], divider_id)
        somatic_before, reason = self.somatic_state()
        self.assertIsNone(reason, reason)
        self.assertEqual(somatic_before["local_position"]["zone"], "window_side")
        self.assertEqual(somatic_before["window"]["state"], "closed")

        # 下一轮选同一条普通线索，按正式 round-settle 入口挪到 desk_inner。
        settled = self.shift_through_the_ordinary_round(
            self.collect(), decision_id="window-work-glare"
        )
        self.assertEqual(settled.get("llm_calls"), 0, settled)

        moved = self.microzone_view()
        self.assertEqual(moved.get("active_spot_id"), "desk_inner", moved)
        self.assertEqual(moved.get("light_quality"), "comfortable", moved)
        self.assertEqual(moved.get("draft_state"), "calm", moved)
        self.assertTrue(moved.get("continuity_preserved"), moved)
        self.assertEqual(moved.get("preserved_work_ref"), CRAFT_REF, moved)
        self.assertEqual(moved.get("preserved_breakpoint_cn"), PRESERVE_NOTE, moved)

        # 粗粒度地点映射仍会把 bedroom 读成 window_side，但它只是没有微区状态时的
        # 兜底；一旦微区状态存在，权威读面就是 desk_inner，不会被它覆盖。
        world_map = instance_paths.read_canonical_world_location_zero_write(self.f.home)
        self.assertEqual(world_map.get("v08_spot_id"), "window_side", world_map)
        self.assertEqual(moved.get("active_spot_id"), "desk_inner")
        # 手机侧的同一实例读面也必须跟着微区权威，而不是继续读成窗边。
        status, envelope = living_traces.read_v08_living_traces_view(
            self.f.home, has_subject_capability=True, now_iso=_local(self.now)
        )
        self.assertEqual(status, 200, envelope)
        phone_mz = (envelope.get("data") or {}).get("microzone_ecology") or {}
        self.assertEqual(phone_mz.get("active_spot_id"), "desk_inner", phone_mz)

        # somatic local_position 是手机侧独立申报；微区调整没有改写它。窗外关着，
        # 热感觉按真实来源如实为 none，不是微区凭空的冷感。
        somatic_after, reason = self.somatic_state()
        self.assertIsNone(reason, reason)
        self.assertEqual(somatic_after["local_position"]["zone"], "window_side")
        self.assertEqual(somatic_after["window"]["state"], "closed")
        thermal = self.thermal_block()
        self.assertEqual(thermal["status"], "none", thermal)
        self.assertEqual(
            thermal["reason_code"], "WINDOW_CLOSED_NO_THERMAL_SOURCE", thermal
        )
        self.assertEqual(thermal["region"]["local_zone"], "window_side")
        self.assertEqual(
            thermal["region"]["local_zone_source"], somatic.SIMULATION_SOURCE
        )

        # 作品身份、阶段、隔板与切口时刻在最需要证明的这一刻完全一致。
        after_box = self.box()
        self.assertEqual(after_box["box_id"], BOX_ID)
        self.assertEqual(after_box["step"], "divider_cut")
        self.assertEqual(after_box["dividers_cut"], 1)
        self.assertEqual(after_box["dividers"][0]["cut_at"], cut_at)
        self.assertEqual(after_box["dividers"][0]["divider_id"], divider_id)

        # 普通继续工作候选仍在；真实的下一道工序也还能做，仍然不是最终态。
        self.assertIn(CRAFT_REF, self.descriptors(self.collect()))
        later = self.now + timedelta(minutes=2)
        self.f.clock.now = later
        self.f.v04_mutate(
            {
                "action": "craft_paper_or_box",
                "operation": "box_step",
                "target_step": "trial_fitted",
                "units": 1,
            },
            now=later,
        )
        resumed = self.box()
        self.assertEqual(resumed["box_id"], BOX_ID)
        self.assertEqual(resumed["step"], "trial_fitted")
        self.assertNotIn(resumed["step"], ("finished", "set_aside"))
        self.assertEqual(resumed["dividers_cut"], 1)
        self.assertEqual(resumed["dividers"][0]["cut_at"], cut_at)
        self.assertEqual(resumed["dividers"][0]["divider_id"], divider_id)

    # -- 2 ---------------------------------------------------------------
    def test_02_rain_splash_uses_the_same_path_and_the_local_position_stays_independent(
        self,
    ) -> None:
        self.declare_here("window_side")
        self.set_window("open")
        self.set_weather("rain")
        before = self.start_work()
        cut_at = before["dividers"][0]["cut_at"]
        divider_id = before["dividers"][0]["divider_id"]
        seeded = self.seed_preserved_work()
        self.assertEqual(seeded.get("active_spot_id"), "window_side", seeded)

        # 移动前，同一位置开着窗：冷感按原规则正常成立。
        before_thermal = self.thermal_block()
        self.assertEqual(before_thermal["status"], "available", before_thermal)
        self.assertEqual(before_thermal["quality"], "cool", before_thermal)

        view = self.microzone_view()
        spots = self.spots(view)
        self.assertEqual(view.get("active_spot_id"), "window_side", view)
        self.assertEqual(spots["window_side"]["draft_state"], "rain_splash", spots)
        self.assertIn(RAIN_REASON, view.get("salient_reasons") or [])

        desc = self.descriptors(self.collect()).get(MZ_SHIFT_REF)
        self.assertIsNotNone(desc, "rain splashing in must also offer the shift")
        self.assertEqual(desc["shift_reason"], "rain_splash", desc)
        self.assertEqual(desc["target_spot_id"], "desk_inner", desc)

        self.shift_through_the_ordinary_round(
            self.collect(), decision_id="window-work-rain"
        )

        moved = self.microzone_view()
        self.assertEqual(moved.get("active_spot_id"), "desk_inner", moved)
        self.assertEqual(moved.get("draft_state"), "calm", moved)
        self.assertEqual(moved.get("light_quality"), "comfortable", moved)
        # 雨是街区级的真实天气；即使人已挪到里面，窗外还在下雨这件事仍然如实保留。
        self.assertIn(RAIN_REASON, moved.get("salient_reasons") or [])

        # 手机侧仍独立申报“本人在窗边、窗开着”；微区权威已经把她挪到 desk_inner。
        # 申报原样保留，但当前身体冷暖投影不得继续套用“在窗边所以 cool”。
        somatic_after, reason = self.somatic_state()
        self.assertIsNone(reason, reason)
        self.assertEqual(somatic_after["local_position"]["zone"], "window_side")
        self.assertEqual(somatic_after["window"]["state"], "open")
        phone_bytes = somatic.state_path(self.f.home).read_bytes()
        mz_bytes = self.mz_state_bytes()
        thermal = self.thermal_block()
        self.assertEqual(thermal["status"], "unknown", thermal)
        self.assertEqual(
            thermal["reason_code"], "NO_WINDOW_PROXIMITY_EVIDENCE", thermal
        )
        self.assertNotEqual(thermal["quality"], "cool", thermal)
        # 这次读没有改写任何一个 owner 的落盘状态。
        self.assertEqual(somatic.state_path(self.f.home).read_bytes(), phone_bytes)
        self.assertEqual(self.mz_state_bytes(), mz_bytes)

        # 真实的关窗 owner 动作会让该信号随来源更新；它不是卡死的幻影。
        later = self.now + timedelta(minutes=1)
        self.now = later
        self.f.clock.now = later
        self.set_window("closed")
        cleared = self.thermal_block()
        self.assertEqual(cleared["status"], "none", cleared)
        self.assertEqual(
            cleared["reason_code"], "WINDOW_CLOSED_NO_THERMAL_SOURCE", cleared
        )
        after_view = self.microzone_view()
        self.assertEqual(after_view.get("active_spot_id"), "desk_inner", after_view)
        self.assertNotIn(RAIN_REASON, after_view.get("salient_reasons") or [])

        # 真实微区 owner 把她挪回窗边，再真实开窗：原规则的 cool 恢复。
        self.move_here("window_side")
        restored_view = self.microzone_view()
        self.assertEqual(restored_view.get("active_spot_id"), "window_side", restored_view)
        self.set_window("open")
        restored = self.thermal_block()
        self.assertEqual(restored["status"], "available", restored)
        self.assertEqual(restored["quality"], "cool", restored)
        self.assertIn("local:window:open", restored["source_refs"])
        self.assertIn("local:position:window_side", restored["source_refs"])

        # 全程没有替她写作品：同一只盒子的切口与隔板都还在。
        after_box = self.box()
        self.assertEqual(after_box["box_id"], BOX_ID)
        self.assertEqual(after_box["step"], "divider_cut")
        self.assertEqual(after_box["dividers_cut"], 1)
        self.assertEqual(after_box["dividers"][0]["cut_at"], cut_at)
        self.assertEqual(after_box["dividers"][0]["divider_id"], divider_id)
        self.assertIn(CRAFT_REF, self.descriptors(self.collect()))


if __name__ == "__main__":
    unittest.main(verbosity=2)
