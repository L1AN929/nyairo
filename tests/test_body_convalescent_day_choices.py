#!/usr/bin/env python3
"""0.3 第 05 章：身体恢复期的普通一天，走真实病程与真实日常候选入口。

这一篇不新造菜单，也不在候选桥里加场景特判。它只把仓库里已有的链路从一个真实
病程走一遍：

* 真实病程写入：``components.phone.v03_ecology_view.mutate_v03_ecology_view``
  （淋雨 -> 熬夜 -> ``advance_illness_recovery`` 受控时间推进），恢复期不是手改
  ``phase``，而是既有 ``healthy -> prodrome -> acute_illness -> convalescence ->
  recovered`` 多日曲线自然走到。
* 真实日常候选：``v02_v03_daily_loop_bridge.collect_v02_v03_loop_candidates``，
  也就是自主生活真正消费的那条普通候选链。
* 真实生活切片：一条她自己保存的散步路线（高负荷外出）与一条书店橱窗待读
  （室内低负荷阅读），都是既有 owner 的正式状态文件。

验证的边界：
* 恢复期仍有室内低负荷选择（坐着读一段、休息/喝温水），不是只剩报错；
* 恢复期推迟高负荷外出，且**不删除**她的愿望/路线记录——被挡下的只是这一轮候选，
  原始路线与 ``walk_state`` 原样保留；
* 恢复期后段（severity 已低于旧 0.22 阈值、但仍处 convalescence）也不能提前放出
  高强度散步，真正 ``recovered`` 后才重新可选；
* 没走过的路不会被写成“已去过”（``walk_state`` 仍是 ``not_started``）。

Run:
    python -B -m unittest tests.test_body_convalescent_day_choices -v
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

T_RAIN = "2026-11-12T18:00:00+08:00"
T_LATE = "2026-11-12T21:00:00+08:00"
T_CONV = "2026-11-13T18:00:00+08:00"          # 进入 convalescence
T_CONV_LOW = "2026-11-14T08:00:00+08:00"      # +14h，仍恢复期，severity 已 < 0.22
T_RECOVERED = "2026-11-14T20:00:00+08:00"     # +26h，自然转入 recovered

ROUTE_ID = "route_riverside"
ROUTE_REF = f"route:{ROUTE_ID}"
BOOK_CODE = "rainy_window_poems"


class BodyConvalescentDayChoicesTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="conv-day-")
        self.addCleanup(tmp.cleanup)
        self.day_root = Path(tmp.name)
        (self.day_root / "phone").mkdir(parents=True, exist_ok=True)
        self._seed_saved_walk_route()
        self._seed_window_bookmark()
        self.route_path = outing_places_view.routes_market_state_path(self.day_root)
        self.book_path = outing_places_view.bench_bookstore_state_path(self.day_root)
        self.route_bytes = self.route_path.read_bytes()
        self.book_bytes = self.book_path.read_bytes()

    # -- real owner fixtures (no fabricated completion) -------------------
    def _seed_saved_walk_route(self) -> None:
        state = outing_places_view.empty_routes_market_state()
        state["revision"] = 1
        state["routes"].append(
            {
                "route_id": ROUTE_ID,
                "title": "沿河岸走到小桥再回来",
                "place_ids": ["street_corner", "riverside_bench"],
                "shared": False,
                "created_at": "2026-11-10T10:00:00+08:00",
                "updated_at": "2026-11-10T10:00:00+08:00",
            }
        )
        outing_places_view.write_routes_market_state(self.day_root, state)

    def _seed_window_bookmark(self) -> None:
        state = outing_places_view.empty_bench_bookstore_state()
        state["revision"] = 1
        state["window_bookmarks"].append(
            {
                "bookmark_id": "wbk_convalescent",
                "slot_index": 0,
                "book_code": BOOK_CODE,
                "title": "雨天窗边诗集",
                "note": "病好一点的时候坐着读一小段",
                "shared": False,
                "saved_at": "2026-11-10T10:00:00+08:00",
                "updated_at": "2026-11-10T10:00:00+08:00",
            }
        )
        outing_places_view.write_bench_bookstore_state(self.day_root, state)

    # -- drive the real multi-day curve -----------------------------------
    def _mutate(self, body: dict, now_iso: str) -> dict:
        code, env = mutate_v03_ecology_view(
            self.day_root, body, actor_side="subject", now_iso=now_iso
        )
        self.assertEqual(code, 200, env)
        return env

    def _drive_to_convalescence(self) -> dict:
        self._mutate(
            {
                "action": "record_strain_or_rest",
                "event_kind": "caught_in_rain",
                "unchanged_damp_clothes": True,
                "operation_key": "conv_rain",
            },
            T_RAIN,
        )
        self._mutate(
            {
                "action": "record_strain_or_rest",
                "event_kind": "late_night_stay_up",
                "operation_key": "conv_late_night",
            },
            T_LATE,
        )
        env = self._mutate(
            {
                "action": "advance_illness_recovery",
                "target_now_iso": T_CONV,
                "rest_mode": "rest",
                "operation_key": "conv_rest_to_convalescence",
            },
            T_CONV,
        )
        self.assertEqual(env["data"]["illness"]["phase"], "convalescence", env)
        return env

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

    # -- 1. convalescence: low-load choices stay, high-load outing deferred
    def test_01_convalescence_keeps_low_load_choices_and_defers_the_walk(self) -> None:
        self._drive_to_convalescence()

        code, view = read_v03_ecology_view(
            self.day_root, has_subject_capability=True, now_iso=T_CONV
        )
        self.assertEqual(code, 200, view)
        self.assertTrue(view.get("ok"), view)
        illness = view["data"]["illness"]
        self.assertEqual(illness["phase"], "convalescence", illness)
        self.assertTrue(illness["blocks_strenuous_outing"], illness)
        self.assertFalse(illness["blocks_adult_intimacy"], illness)
        self.assertTrue(illness["instant_cure_forbidden"], illness)

        collected = self._collect(T_CONV)
        refs = self._refs(collected)
        # 只休息 / 喝温水：既有病程照护候选仍然可选。
        self.assertIn("v03_care:bed_rest_block", refs, refs)
        self.assertIn("v03_care:warm_hydration", refs, refs)
        # 坐着读一小段：真实橱窗待读是一条室内低负荷候选。
        self.assertIn(f"book:{BOOK_CODE}", refs, refs)
        self.assertEqual(
            self._descriptor_by_ref(collected, f"book:{BOOK_CODE}").get("requires_outing"),
            False,
        )
        # 高负荷散步被推迟：不当场报错，只是这一轮不作为候选。
        self.assertNotIn(ROUTE_REF, refs, refs)
        filtered = collected["gating"].get("filtered_candidates") or []
        route_rows = [
            row for row in filtered
            if isinstance(row, dict) and str(row.get("source_ref") or "") == ROUTE_REF
        ]
        self.assertTrue(route_rows, filtered)
        self.assertTrue(
            all(
                row.get("reason_code") == "ILLNESS_BLOCKS_STRENUOUS_OUTING"
                for row in route_rows
            ),
            route_rows,
        )

    # -- 2. late convalescence cannot sneak the high-load walk back in
    def test_02_late_convalescence_still_defers_high_load_outing(self) -> None:
        self._drive_to_convalescence()
        env = self._advance(T_CONV_LOW, "conv_rest_to_late_convalescence")
        illness = env["data"]["illness"]
        self.assertEqual(illness["phase"], "convalescence", illness)
        # 旧实现按 severity >= 0.22 放行；这里刻意落在阈值以下，证明“仍在恢复期”
        # 本身就不该提前放出高负荷外出。
        self.assertLess(float(illness["severity"]), 0.22, illness)
        self.assertTrue(illness["blocks_strenuous_outing"], illness)

        collected = self._collect(T_CONV_LOW)
        refs = self._refs(collected)
        self.assertNotIn(ROUTE_REF, refs, refs)
        filtered_refs = {
            str(row.get("source_ref") or "")
            for row in collected["gating"].get("filtered_candidates") or []
            if isinstance(row, dict)
        }
        self.assertIn(ROUTE_REF, filtered_refs)
        # 室内低负荷活动不受影响。
        self.assertIn("v03_care:bed_rest_block", refs, refs)

    # -- 3. only after recovery does the same outing return, still unwalked
    def test_03_same_outing_returns_after_recovery_and_is_not_faked_visited(self) -> None:
        self._drive_to_convalescence()
        env = self._advance(T_RECOVERED, "conv_rest_to_recovered")
        illness = env["data"]["illness"]
        self.assertEqual(illness["phase"], "recovered", illness)
        self.assertFalse(illness["blocks_strenuous_outing"], illness)

        collected = self._collect(T_RECOVERED)
        refs = self._refs(collected)
        self.assertIn(ROUTE_REF, refs, refs)
        self.assertEqual(
            self._descriptor_by_ref(collected, ROUTE_REF).get("action_family"),
            "strenuous_outing_walk",
        )
        filtered_refs = {
            str(row.get("source_ref") or "")
            for row in collected["gating"].get("filtered_candidates") or []
            if isinstance(row, dict)
        }
        self.assertNotIn(ROUTE_REF, filtered_refs)

        # 愿望/路线没有被病程删掉，也没被写成“已经走过”。
        self.assertEqual(self.route_path.read_bytes(), self.route_bytes)
        state, reason = outing_places_view.read_routes_market_state(self.day_root)
        self.assertIsNone(reason)
        route = next(row for row in state["routes"] if row["route_id"] == ROUTE_ID)
        self.assertEqual(route["walk_state"]["status"], "not_started", route)
        self.assertEqual(route["walk_state"]["reached_stop_index"], -1, route)
        self.assertEqual(route["walk_state"]["reached_place_ids"], [], route)

        # 待读记录同样原样保留（没删愿望，也没伪造读完）。
        self.assertEqual(self.book_path.read_bytes(), self.book_bytes)


if __name__ == "__main__":
    unittest.main()
