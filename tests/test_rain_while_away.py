#!/usr/bin/env python3
"""Ch.41/43: 上午亲手把湿布挂出去，出门后下雨——世界自己打湿，人在外面收不回来。

全部走真实入口：v0.4 布巾命令、v0.4 旅程（``start_journey`` /
``advance_or_turnback_journey``）、日常桥的候选采集与结算、以及
``v04_neighborhood_view`` 的本人/伴侣投影。

覆盖的体验：
* 本人把室内湿布巾挂到露天晾晒绳，随后真实出门到街角旧书店；
* 人在书店时下雨：天气进程照常把露天布打湿（不依赖本人看手机），
  但本人不能远程把它收进门廊——旧抢收动作被具名拒绝，布巾留在原处；
* 出门期间本人投影看不到家里布巾的精确湿度；伴侣/家人这一侧仍能代为搭手；
* 真实回家后看得见还潮，可以挪到门廊，也可以先不管；只有真干了才出收回候选；
* 收回后重放同一条动作不会再收一次。

Run::

    /root/nya-venv/bin/python -B -m unittest tests.test_rain_while_away -v
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
for _entry in (
    str(ROOT),
    str(ROOT / "components" / "life" / "scripts"),
    str(ROOT / "components" / "world" / "scripts"),
    str(ROOT / "components" / "phone"),
):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

import v02_v03_daily_loop_bridge as bridge  # noqa: E402
from components.phone.v04_neighborhood_view import (  # noqa: E402
    mutate_v04_neighborhood_view,
    read_v04_neighborhood_view,
)
from components.world.scripts import v04_neighborhood_living as engine  # noqa: E402

CLOTH_ID = "wet_cloth_main"
CLOTH_PREFIX = "v04_courtyard_"
T0 = "2026-10-15T10:00:00+08:00"          # 旧书店已开门
T_RAIN = "2026-10-15T10:20:00+08:00"      # 人已在书店，天开始下雨
T_WET = "2026-10-15T11:20:00+08:00"       # 淋了一小时雨
T_LEAVE_BACK = "2026-10-15T11:30:00+08:00"
T_HOME = "2026-10-15T11:45:00+08:00"      # 真实走回家
T_LATER = "2026-10-15T20:00:00+08:00"     # 放晴后很久


class _Base(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="rain-while-away-")
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        (self.root / "phone").mkdir()

    # ---------------------------------------------------------------- helpers
    def _mutate(
        self, payload: dict[str, Any], *, now_iso: str, actor: str = "subject"
    ) -> tuple[int, dict[str, Any]]:
        return mutate_v04_neighborhood_view(
            self.root, payload, actor_side=actor, now_iso=now_iso
        )

    def _view(self, *, subject: bool, now_iso: str) -> dict[str, Any]:
        code, body = read_v04_neighborhood_view(
            self.root, has_subject_capability=subject, now_iso=now_iso
        )
        self.assertEqual(code, 200, body)
        return body

    def _state(self) -> dict[str, Any]:
        state, exists = engine.load_state_readonly(self.root)
        self.assertTrue(exists)
        return state

    def _cloth(self) -> dict[str, Any]:
        return dict(self._state()["drying_items"][CLOTH_ID])

    def _collect(self, now_iso: str) -> dict[str, Any]:
        return bridge.collect_v02_v03_loop_candidates(self.root, now_iso=now_iso)

    def _cloth_descs(self, now_iso: str) -> list[dict[str, Any]]:
        collected = self._collect(now_iso)
        return [
            dict(desc)
            for desc in (collected.get("descriptors") or {}).values()
            if str(desc.get("source_ref") or "").startswith(CLOTH_PREFIX)
        ]

    @staticmethod
    def _descriptor(collected: dict[str, Any], source_ref: str) -> dict[str, Any]:
        for desc in (collected.get("descriptors") or {}).values():
            if desc.get("source_ref") == source_ref:
                return dict(desc)
        raise AssertionError(f"missing candidate {source_ref!r}")

    @staticmethod
    def _event_for(desc: dict[str, Any], *, tag: str) -> dict[str, Any]:
        return {
            "actor_side": "life_resident",
            "effect_state": "APPLIED",
            "action_kind": desc.get("v04_action_kind"),
            "v04_action": desc["v04_action"],
            "v04_payload": dict(desc.get("v04_payload") or {}),
            "source_ref": desc["source_ref"],
            "receipt_ref": f"test:{tag}",
            "operation_key": f"test_{tag}",
        }

    def _settle(self, event: dict[str, Any], *, now_iso: str) -> dict[str, Any]:
        return bridge.settle_v02_v03_round_consequences(
            self.root, event, now_iso=now_iso
        )

    # -- real world / journey steps -----------------------------------------------
    def _init_clear(self) -> None:
        code, body = self._mutate(
            {"action": "set_local_weather", "weather": "clear", "airflow": "medium"},
            now_iso=T0,
            actor="partner",
        )
        self.assertEqual(code, 200, body)

    def _hang_wet_cloth(self, *, now_iso: str = T0) -> None:
        hang = self._descriptor(
            self._collect(now_iso), f"v04_courtyard_hang:{CLOTH_ID}"
        )
        settled = self._settle(self._event_for(hang, tag="hang"), now_iso=now_iso)
        self.assertEqual(settled["status"], "APPLIED", settled)
        self.assertEqual(self._cloth()["support_id"], "yard_line")

    def _walk_to(self, target: str, *, departed_at: str) -> None:
        """Start a real v0.4 journey, then settle its arrival by advancing the clock."""
        code, body = self._mutate(
            {"action": "start_journey", "target_place": target}, now_iso=departed_at
        )
        self.assertEqual(code, 200, body)
        self.assertEqual(body["journey"]["state"], "in_transit", body)

    def _arrive(self, *, now_iso: str) -> None:
        # Advancing the journey is a real command; it uses the same journey anchor.
        code, body = self._mutate(
            {"action": "advance_or_turnback_journey", "operation": "advance"},
            now_iso=now_iso,
        )
        self.assertEqual(code, 200, body)
        self.assertEqual(body["journey"]["state"], "arrived", body)

    def _set_weather(self, weather: str, *, now_iso: str) -> None:
        code, body = self._mutate(
            {"action": "set_local_weather", "weather": weather},
            now_iso=now_iso,
            actor="partner",
        )
        self.assertEqual(code, 200, body)

    def _advance(self, now_iso: str) -> dict[str, Any]:
        return engine.advance_v04_neighborhood_processes(self.root, now_iso=now_iso)


class RainWhileAwayTest(_Base):
    def test_01_rain_wets_cloth_while_away_and_remote_rescue_is_refused(self) -> None:
        self._init_clear()
        self._hang_wet_cloth()
        self._walk_to("bookstore", departed_at=T0)
        self._arrive(now_iso="2026-10-15T10:15:00+08:00")
        self.assertEqual(
            self._view(subject=True, now_iso="2026-10-15T10:15:00+08:00")["journey"][
                "current_place_id"
            ],
            "bookstore",
        )

        # 天在下雨，人还在书店。天气进程自己把露天布打湿——不需要本人看手机。
        self._set_weather("rain", now_iso=T_RAIN)
        self._advance(T_WET)
        cloth = self._cloth()
        self.assertEqual(cloth["support_id"], "yard_line")  # 没人把它挪进门廊
        self.assertGreater(cloth["moisture"], engine.DAMP_UPPER_THRESHOLD)
        self.assertFalse(cloth["sleeping_dry"])

        # 人在外，不出布巾候选；本人投影看不到精确湿度，伴侣视角仍是世界真相。
        self.assertEqual(self._cloth_descs(T_WET), [])
        seen = self._view(subject=True, now_iso=T_WET)["drying_items"][CLOTH_ID]
        self.assertFalse(seen["observable_from_here"])
        self.assertIsNone(seen["moisture"])
        self.assertIsNone(seen["moisture_band"])
        truth = self._view(subject=False, now_iso=T_WET)["drying_items"][CLOTH_ID]
        self.assertTrue(truth["observable_from_here"])
        self.assertAlmostEqual(truth["moisture"], cloth["moisture"], places=3)

        # 一个离家前选中的旧抢收动作，到家门口之外提交：被具名拒绝，布巾一动没动。
        receipts_before = len(self._state()["operation_receipts"])
        old_rescue = {
            "actor_side": "life_resident",
            "effect_state": "APPLIED",
            "action_kind": "RESCUE_DRYING_CLOTH",
            "v04_action": "hang_or_collect_cloth",
            "v04_payload": {
                "operation": "move",
                "item_id": CLOTH_ID,
                "target_support": "porch_hook",
            },
            "source_ref": f"v04_courtyard_cloth:{CLOTH_ID}",
            "receipt_ref": "test:old-rescue",
            "operation_key": "test_old_rescue",
        }
        refused = self._settle(old_rescue, now_iso=T_WET)
        self.assertEqual(refused["status"], "REFUSED", refused)
        self.assertEqual(refused["reason_code"], "NOT_AT_CLOTH", refused)
        self.assertEqual(self._cloth()["support_id"], "yard_line")
        self.assertEqual(self._cloth()["moisture"], cloth["moisture"])
        self.assertEqual(len(self._state()["operation_receipts"]), receipts_before)

        # 直接下命令也一样：本人不能远程伸手。
        code, body = self._mutate(
            {
                "action": "hang_or_collect_cloth",
                "operation": "collect",
                "item_id": CLOTH_ID,
                "target_support": "home_rack",
            },
            now_iso=T_WET,
        )
        self.assertEqual(code, 409, body)
        self.assertEqual(body["reason_code"], "NOT_AT_CLOTH", body)
        self.assertEqual(self._cloth()["support_id"], "yard_line")

    def test_02_family_side_can_still_lend_a_hand_while_subject_is_away(self) -> None:
        self._init_clear()
        self._hang_wet_cloth()
        self._walk_to("bookstore", departed_at=T0)
        self._arrive(now_iso="2026-10-15T10:15:00+08:00")
        self._set_weather("rain", now_iso=T_RAIN)
        self._advance(T_WET)

        # 伴侣/家人这一侧不是本人亲手动作，仍能代为把布巾挪进门廊。
        code, body = self._mutate(
            {
                "action": "hang_or_collect_cloth",
                "operation": "move",
                "item_id": CLOTH_ID,
                "target_support": "porch_hook",
            },
            now_iso=T_WET,
            actor="partner",
        )
        self.assertEqual(code, 200, body)
        self.assertEqual(self._cloth()["support_id"], "porch_hook")

        # 本人仍然够不到，不能反手把它挪回露天。
        code, body = self._mutate(
            {
                "action": "hang_or_collect_cloth",
                "operation": "move",
                "item_id": CLOTH_ID,
                "target_support": "yard_line",
            },
            now_iso=T_WET,
        )
        self.assertEqual(code, 409, body)
        self.assertEqual(body["reason_code"], "NOT_AT_CLOTH", body)
        self.assertEqual(self._cloth()["support_id"], "porch_hook")

    def test_03_back_home_sees_damp_and_can_move_it_then_collect_when_dry(self) -> None:
        self._init_clear()
        self._hang_wet_cloth()
        self._walk_to("bookstore", departed_at=T0)
        self._arrive(now_iso="2026-10-15T10:15:00+08:00")
        self._set_weather("rain", now_iso=T_RAIN)
        self._advance(T_WET)
        wet_truth = float(self._cloth()["moisture"])

        # 真实走回家：书店 -> 街角 -> 院 -> 门廊 -> 家。
        self._walk_to("home", departed_at=T_LEAVE_BACK)
        self._arrive(now_iso=T_HOME)
        self.assertEqual(
            self._view(subject=True, now_iso=T_HOME)["journey"]["current_place_id"],
            "home",
        )

        # 回来就看得见还潮（世界真相没有因为出门被冻结）。
        seen = self._view(subject=True, now_iso=T_HOME)["drying_items"][CLOTH_ID]
        self.assertTrue(seen["observable_from_here"])
        self.assertEqual(seen["support_id"], "yard_line")
        self.assertEqual(seen["moisture_band"], engine.moisture_to_band(wet_truth))
        self.assertIn(seen["moisture_band"], ("wet", "damp"))

        # 还在下雨，家门口的抢收候选恢复；选择挪进门廊。
        rescue = self._descriptor(
            self._collect(T_HOME), f"v04_courtyard_cloth:{CLOTH_ID}"
        )
        self.assertFalse(rescue["requires_outing"])
        moved = self._settle(self._event_for(rescue, tag="rescue"), now_iso=T_HOME)
        self.assertEqual(moved["status"], "APPLIED", moved)
        self.assertEqual(self._cloth()["support_id"], "porch_hook")

        # 放晴后还没干透时，不出"收回"候选；真干了才出。
        self._set_weather("clear", now_iso=T_HOME)
        self._advance("2026-10-15T14:00:00+08:00")
        not_dry = self._cloth()
        self.assertGreater(not_dry["moisture"], engine.DRY_SLEEP_THRESHOLD)
        self.assertFalse(
            [
                d
                for d in self._cloth_descs("2026-10-15T14:00:00+08:00")
                if d.get("v04_action_kind") == "COLLECT_DRIED_CLOTH"
            ]
        )

        self._advance(T_LATER)
        self.assertLessEqual(self._cloth()["moisture"], engine.DRY_SLEEP_THRESHOLD)
        collect_desc = self._descriptor(
            self._collect(T_LATER), f"v04_courtyard_collect:{CLOTH_ID}"
        )
        event = self._event_for(collect_desc, tag="collect")
        first = self._settle(event, now_iso=T_LATER)
        self.assertEqual(first["status"], "APPLIED", first)
        self.assertEqual(self._cloth()["support_id"], "home_rack")

        again = self._settle(event, now_iso=T_LATER)
        self.assertTrue(again["already_applied"], again)
        state = self._state()
        self.assertEqual(len(state["drying_items"]), 1)
        self.assertEqual(state["drying_items"][CLOTH_ID]["support_id"], "home_rack")

    def test_04_back_home_can_also_leave_it_then_collect_only_once_dry(self) -> None:
        self._init_clear()
        self._hang_wet_cloth()
        self._walk_to("bookstore", departed_at=T0)
        self._arrive(now_iso="2026-10-15T10:15:00+08:00")
        self._set_weather("rain", now_iso=T_RAIN)
        self._advance(T_WET)
        self._walk_to("home", departed_at=T_LEAVE_BACK)
        self._arrive(now_iso=T_HOME)

        # 回家后选择"先不管"：放晴，让露天绳上的布自己慢慢干。
        self._set_weather("clear", now_iso=T_HOME)
        self._advance("2026-10-15T12:45:00+08:00")
        cloth_1h = self._cloth()
        self.assertEqual(cloth_1h["support_id"], "yard_line")
        self.assertGreater(cloth_1h["moisture"], engine.DRY_SLEEP_THRESHOLD)
        # 还湿着就不出收回候选。
        self.assertFalse(
            [
                d
                for d in self._cloth_descs("2026-10-15T12:45:00+08:00")
                if d.get("v04_action_kind") == "COLLECT_DRIED_CLOTH"
            ]
        )

        self._advance(T_LATER)
        self.assertLessEqual(self._cloth()["moisture"], engine.DRY_SLEEP_THRESHOLD)
        collect_desc = self._descriptor(
            self._collect(T_LATER), f"v04_courtyard_collect:{CLOTH_ID}"
        )
        event = self._event_for(collect_desc, tag="collect-ignore")
        first = self._settle(event, now_iso=T_LATER)
        self.assertEqual(first["status"], "APPLIED", first)
        self.assertEqual(self._cloth()["support_id"], "home_rack")
        again = self._settle(event, now_iso=T_LATER)
        self.assertTrue(again["already_applied"], again)
        self.assertEqual(len(self._state()["drying_items"]), 1)


if __name__ == "__main__":
    unittest.main()
