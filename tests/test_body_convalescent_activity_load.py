#!/usr/bin/env python3
"""0.3 第 05 章：恢复期的一天里，不同成本的外出要能被区分对待。

这一篇不新造菜单，也不写“去公园必重 / 去门口必轻”的地名特例。它让同一个临时角色
在真实病程里，对两条**同一种动作**（``strenuous_outing_walk``）的已保存路线做选择：

* 短程、成本可证（``street_1``，往返 720 秒）的路线在恢复期仍可选，并能在提交时
  真的走完第一站；
* 长路线（``street_1 -> bookstore -> riverside``，往返 2640 秒）在恢复期被推迟，
  恢复后同一条路线重新可选；
* 没有可证成本的路线（停靠点无法经 ``CANONICAL_LOCATION_BRIDGE`` 落到 v04 地点）
  不编造轻/重分级，按生产者权威的 ``strenuous_outing`` 位保守挡下。

判定只比较两条已有事实：路线自身的 v04 步行秒数，以及病程能力里的
``outing_walk_seconds_limit``（``MAX_WALK_SECONDS * capacity_index``）。同一份成本给出
同一结论，与终点叫什么无关。

Run:
    python3 -B -m unittest tests.test_body_convalescent_activity_load -v
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
for _entry in (
    REPO_ROOT,
    REPO_ROOT / "components",
    REPO_ROOT / "components" / "life" / "scripts",
    REPO_ROOT / "components" / "world" / "scripts",
    REPO_ROOT / "components" / "phone",
):
    if str(_entry) not in sys.path:
        sys.path.insert(0, str(_entry))

from components.life.scripts import v02_v03_daily_loop_bridge as bridge  # noqa: E402
from components.phone import outing_places_view  # noqa: E402
from components.phone.v03_ecology_view import (  # noqa: E402
    mutate_v03_ecology_view,
    read_v03_ecology_view,
)

T_SAVE = "2026-11-10T10:00:00+08:00"
T_RAIN = "2026-11-12T18:00:00+08:00"
T_LATE = "2026-11-12T21:00:00+08:00"
T_CONV = "2026-11-13T18:00:00+08:00"          # 进入 convalescence
T_CONV_LOW = "2026-11-14T08:00:00+08:00"      # +14h，仍恢复期
T_RECOVERED = "2026-11-14T20:00:00+08:00"     # +26h，自然转入 recovered

#: 两个停靠点都能经 CANONICAL_LOCATION_BRIDGE 落到 v04 地点（street_corner / bookstore /
#: riverside），所以它们的步行成本可证。light 只到街角；heavy 是一条三站长路线。
LIGHT_STOPS = ["street_1"]
HEAVY_STOPS = ["street_1", "bookstore", "riverside"]
#: riverside_bench 是 v04 的物件而不是地点，桥里没有对应项：成本不可证。
UNPROVABLE_STOPS = ["street_1", "riverside_bench"]

LIGHT_TITLE = "到街角走一小段"
HEAVY_TITLE = "坡道到河岸的三站慢走"
UNPROVABLE_TITLE = "一条桥接不了的旧路线"


class BodyConvalescentActivityLoadTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="conv-load-")
        self.addCleanup(tmp.cleanup)
        self.day_root = Path(tmp.name)
        (self.day_root / "phone").mkdir(parents=True, exist_ok=True)
        self.light_id = self._save_route(LIGHT_TITLE, LIGHT_STOPS)
        self.heavy_id = self._save_route(HEAVY_TITLE, HEAVY_STOPS)
        self.unprovable_id = self._save_route(UNPROVABLE_TITLE, UNPROVABLE_STOPS)

    # -- real owner entry --------------------------------------------------
    def _save_route(self, title: str, stops: list[str]) -> str:
        state, reason = outing_places_view.read_routes_market_state(self.day_root)
        self.assertIsNone(reason)
        state, route, changed = outing_places_view.apply_save_walk_route(
            state,
            title=title,
            place_ids=list(stops),
            valid_place_ids=set(stops),
            shared=False,
            now_iso=T_SAVE,
        )
        self.assertTrue(changed)
        outing_places_view.write_routes_market_state(self.day_root, state)
        return str(route["route_id"])

    # -- drive the real multi-day curve -----------------------------------
    def _mutate(self, body: dict, now_iso: str) -> dict:
        code, env = mutate_v03_ecology_view(
            self.day_root, body, actor_side="subject", now_iso=now_iso
        )
        self.assertEqual(code, 200, env)
        return env

    def _drive_to_convalescence(self) -> None:
        self._mutate(
            {
                "action": "record_strain_or_rest",
                "event_kind": "caught_in_rain",
                "unchanged_damp_clothes": True,
                "operation_key": "load_rain",
            },
            T_RAIN,
        )
        self._mutate(
            {
                "action": "record_strain_or_rest",
                "event_kind": "late_night_stay_up",
                "operation_key": "load_late_night",
            },
            T_LATE,
        )
        env = self._mutate(
            {
                "action": "advance_illness_recovery",
                "target_now_iso": T_CONV,
                "rest_mode": "rest",
                "operation_key": "load_to_convalescence",
            },
            T_CONV,
        )
        self.assertEqual(env["data"]["illness"]["phase"], "convalescence", env)

    def _advance(self, target_iso: str, op_key: str) -> dict:
        return self._mutate(
            {
                "action": "advance_illness_recovery",
                "target_now_iso": target_iso,
                "rest_mode": "rest",
                "operation_key": op_key,
            },
            target_iso,
        )

    # -- real candidate / settle entries ----------------------------------
    def _collect(self, now_iso: str) -> dict:
        collected = bridge.collect_v02_v03_loop_candidates(
            self.day_root, now_iso=now_iso
        )
        self.assertEqual(collected.get("llm_calls"), 0, collected)
        return collected

    @staticmethod
    def _refs(collected: dict) -> set[str]:
        return {
            str(row.get("source_ref") or "")
            for row in collected.get("candidates") or []
            if isinstance(row, dict)
        }

    @staticmethod
    def _descriptor_by_ref(collected: dict, ref: str) -> dict:
        for desc in (collected.get("descriptors") or {}).values():
            if isinstance(desc, dict) and str(desc.get("source_ref") or "") == ref:
                return desc
        return {}

    @staticmethod
    def _filtered_by_ref(collected: dict, ref: str) -> list[dict]:
        return [
            row for row in (collected.get("gating") or {}).get("filtered_candidates") or []
            if isinstance(row, dict) and str(row.get("source_ref") or "") == ref
        ]

    def _event_for(self, collected: dict, ref: str, decision_id: str) -> dict:
        event = bridge.v02_v03_round_event_for_selected_candidate(
            collected, ref, decision_id=decision_id
        )
        self.assertIsInstance(event, dict, ref)
        return event

    def _settle(self, event: dict, now_iso: str) -> dict:
        return bridge.settle_v02_v03_round_consequences(
            self.day_root, event, now_iso=now_iso
        )

    def _route_state(self, route_id: str) -> dict:
        state, reason = outing_places_view.read_routes_market_state(self.day_root)
        self.assertIsNone(reason)
        return next(row for row in state["routes"] if row["route_id"] == route_id)

    # -- 1. convalescence keeps the provably short outing, defers the long one
    def test_01_convalescence_grades_outings_by_provable_walk_cost(self) -> None:
        self._drive_to_convalescence()
        code, view = read_v03_ecology_view(
            self.day_root, has_subject_capability=True, now_iso=T_CONV
        )
        self.assertEqual(code, 200, view)
        cap = view["data"]["illness"]["capability_envelope"]
        self.assertTrue(cap["blocks_strenuous_outing"], cap)
        limit = cap["outing_walk_seconds_limit"]
        self.assertIsInstance(limit, int, cap)

        collected = self._collect(T_CONV)
        gating = collected["gating"]
        self.assertEqual(gating.get("outing_walk_seconds_limit"), limit, gating)
        refs = self._refs(collected)

        # 短程轻活动：真实候选，带可证成本，且成本在恢复期预算之内。
        light_ref = f"route:{self.light_id}"
        heavy_ref = f"route:{self.heavy_id}"
        unprovable_ref = f"route:{self.unprovable_id}"
        self.assertIn(light_ref, refs, refs)
        light = self._descriptor_by_ref(collected, light_ref)
        self.assertEqual(light["action_family"], "strenuous_outing_walk", light)
        light_load = light.get("activity_load") or {}
        self.assertEqual(light_load.get("source"), "v04_routes_catalog", light)
        self.assertEqual(light_load.get("round_trip_seconds"), 720, light)
        self.assertLessEqual(int(light_load["round_trip_seconds"]), limit)

        # 长路线：同一动作、不同成本，被按成本推迟（不是按地名）。
        self.assertNotIn(heavy_ref, refs, refs)
        heavy_rows = self._filtered_by_ref(collected, heavy_ref)
        self.assertTrue(heavy_rows, gating.get("filtered_candidates"))
        heavy_row = heavy_rows[0]
        self.assertEqual(heavy_row["reason_code"], "ILLNESS_BLOCKS_STRENUOUS_OUTING")
        self.assertEqual(heavy_row.get("basis"), "walk_cost", heavy_row)
        self.assertEqual(heavy_row.get("round_trip_seconds"), 2640, heavy_row)
        self.assertGreater(int(heavy_row["round_trip_seconds"]), limit)

        # 成本无法证实时不编造分级，回退到权威 strenuous 位保守挡下。
        self.assertNotIn(unprovable_ref, refs, refs)
        unprovable_rows = self._filtered_by_ref(collected, unprovable_ref)
        self.assertTrue(unprovable_rows, gating.get("filtered_candidates"))
        self.assertEqual(
            unprovable_rows[0].get("basis"), "authoritative_strenuous", unprovable_rows
        )

        # 室内低负荷选择仍在，不是只剩报错。
        self.assertIn("v03_care:bed_rest_block", refs, refs)
        self.assertIn("v03_care:warm_hydration", refs, refs)

    # -- 2. submit re-checks the current body: stale heavy choice is deferred
    def test_02_submit_rechecks_a_stale_choice_and_walks_the_light_one(self) -> None:
        # 健康时先把两个选择都生成出来（事件里带着当时的 strenuous 声明）。
        healthy = self._collect(T_SAVE)
        light_event = self._event_for(
            healthy, f"route:{self.light_id}", decision_id="load-light"
        )
        heavy_event = self._event_for(
            healthy, f"route:{self.heavy_id}", decision_id="load-heavy"
        )
        self.assertTrue(
            light_event.get("strenuous_outing") and heavy_event.get("strenuous_outing"),
            (light_event, heavy_event),
        )

        # 身体变成恢复期后，旧事件必须按当前身体重新检查。
        self._drive_to_convalescence()

        walked = self._settle(light_event, T_CONV)
        self.assertEqual(walked.get("status"), "APPLIED", walked)
        detail = walked["details"]["strenuous_outing_walk"]
        self.assertEqual(detail["reached_place_id"], "street_1", detail)
        self.assertIn("uphill_strain", detail["body_tags"], detail)
        light_state = self._route_state(self.light_id)
        self.assertEqual(light_state["walk_state"]["status"], "completed", light_state)
        self.assertEqual(
            light_state["walk_state"]["reached_place_ids"], ["street_1"], light_state
        )

        refused = self._settle(heavy_event, T_CONV)
        self.assertEqual(refused.get("status"), "REFUSED", refused)
        self.assertEqual(refused.get("reason_code"), "ILLNESS_BLOCKS_STRENUOUS_OUTING", refused)
        self.assertEqual(refused.get("basis"), "walk_cost", refused)
        # 长路线没有被写成走过，也没有推进。
        heavy_state = self._route_state(self.heavy_id)
        self.assertEqual(heavy_state["walk_state"]["status"], "not_started", heavy_state)
        self.assertEqual(heavy_state["walk_state"]["reached_place_ids"], [], heavy_state)

    # -- 3. after recovery the same long route returns and can be walked
    def test_03_long_route_returns_after_recovery(self) -> None:
        self._drive_to_convalescence()
        env = self._advance(T_RECOVERED, "load_to_recovered")
        self.assertEqual(env["data"]["illness"]["phase"], "recovered", env)

        collected = self._collect(T_RECOVERED)
        refs = self._refs(collected)
        light_ref = f"route:{self.light_id}"
        heavy_ref = f"route:{self.heavy_id}"
        self.assertIn(light_ref, refs, refs)
        self.assertIn(heavy_ref, refs, refs)
        # 同一种动作，两种不同成本都如实带着，便于上层区分。
        light = self._descriptor_by_ref(collected, light_ref)
        heavy = self._descriptor_by_ref(collected, heavy_ref)
        self.assertEqual(light["action_family"], "strenuous_outing_walk", light)
        self.assertEqual(heavy["action_family"], "strenuous_outing_walk", heavy)
        self.assertEqual(light["activity_load"]["round_trip_seconds"], 720, light)
        self.assertEqual(heavy["activity_load"]["round_trip_seconds"], 2640, heavy)
        self.assertFalse(
            self._filtered_by_ref(collected, heavy_ref),
            collected["gating"].get("filtered_candidates"),
        )

        walked = self._settle(
            self._event_for(collected, heavy_ref, decision_id="load-recovered-heavy"),
            T_RECOVERED,
        )
        self.assertEqual(walked.get("status"), "APPLIED", walked)
        heavy_state = self._route_state(self.heavy_id)
        self.assertEqual(heavy_state["walk_state"]["status"], "at_stop", heavy_state)
        self.assertEqual(
            heavy_state["walk_state"]["reached_place_ids"], ["street_1"], heavy_state
        )


if __name__ == "__main__":
    unittest.main()
