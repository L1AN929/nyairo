#!/usr/bin/env python3
"""Ch.41 §五: 家/院这一处真正够得到的照料 —— 在场、有水源、真浇到。

Covers the plant-care seam's honesty rules end to end, through the real entry
points (real weather/journey/plant commands, the daily-loop candidate collector,
and the same ``settle_v02_v03_round_consequences`` the resident uses):

* 在外不透视：人在路上或街区时，院/门廊那盆干着也不会跳出「及时求救」候选；
  她本人的投影看不到家里那盆的实际状态（世界真相仍在，伴侣视角仍可读）。
* 不远程执行：人不在住处范围时浇水/搬盆被具名拒绝，状态一点都不落账。
* 回来可见、选后可做：回到住处范围后候选出现，选了就真浇到，回执写明用了哪项
  供水；服务型供水不伪造扣库存。
* 没水就允许暂缓：世界把默认供水声明成有限且已用尽时，既不出候选也不假装浇成功。
* 有限水量只按实际供应扣减；同一 operation_key 重放不再浇一次、不再扣一次。
* 公共照料是另一条来源：她授权后不在场也照旧进行，但绝不记成她亲自照顾；
  少浇水不引入死亡或惩罚分。

测试不写死任何具体植物名或水壶名：一律从投影里读当前的 plant_id / name / 位置。

Run (native Python on Windows)::

    python -B -m unittest tests.test_daily_plant_care_source -v
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
_WORLD_SCRIPTS = ROOT / "components" / "world" / "scripts"
for _p in (str(ROOT), str(ROOT / "components"), str(_WORLD_SCRIPTS)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from chiyo_bundle import lived_context_bridge as bridge  # noqa: E402,F401

# Bind the shared transaction guard before the daily-loop bridge is imported
# (same rationale as the Ch.41 sister test on native Windows).
from components.life.scripts import state_tx_guard as _state_tx_guard  # noqa: E402,F401

from components.life.scripts import v02_v03_daily_loop_bridge as loop_bridge  # noqa: E402
from components.phone.v04_neighborhood_view import (  # noqa: E402
    mutate_v04_neighborhood_view,
    read_v04_neighborhood_view,
)
from components.world.scripts import v04_neighborhood_living as engine  # noqa: E402

PLANT_PREFIX = "v04_porch_plant:"
T0 = "2026-09-01T10:00:00+08:00"
T_WILTED = "2026-09-16T10:00:00+08:00"


class _Base(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="v08-ch41-plant-care-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "phone").mkdir()

    # ---------------------------------------------------------------- helpers
    def _mutate(self, payload: dict[str, Any], *, now_iso: str, actor: str = "subject"):
        return mutate_v04_neighborhood_view(
            self.root, payload, actor_side=actor, now_iso=now_iso
        )

    def _init_clear_autumn(self, *, now_iso: str = T0) -> None:
        code, body = self._mutate(
            {"action": "set_local_weather", "weather": "clear", "season": "autumn"},
            now_iso=now_iso,
            actor="partner",
        )
        self.assertEqual(code, 200, body)

    def _plant(self, *, subject_view: bool = False, now_iso: str) -> dict[str, Any]:
        _, view = read_v04_neighborhood_view(
            self.root, has_subject_capability=subject_view, now_iso=now_iso
        )
        return dict(view["potted_plant"])

    def _leave_home(self, *, now_iso: str, target: str = "street_corner") -> None:
        code, body = self._mutate(
            {"action": "start_journey", "target_place": target}, now_iso=now_iso
        )
        self.assertEqual(code, 200, body)

    def _plant_descs(self, *, now_iso: str) -> list[dict[str, Any]]:
        collected = loop_bridge.collect_v02_v03_loop_candidates(self.root, now_iso=now_iso)
        return [
            dict(desc)
            for desc in (collected.get("descriptors") or {}).values()
            if str(desc.get("source_ref") or "").startswith(PLANT_PREFIX)
        ]

    def _event_for(self, desc: dict[str, Any], *, tag: str) -> dict[str, Any]:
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

    def _wilt_in_yard(self) -> None:
        """Real world process: move the pot to the yard, let it dry out unharmed."""
        code, body = self._mutate(
            {
                "action": "water_or_move_plant",
                "operation": "move",
                "target_place": "yard",
            },
            now_iso=T0,
        )
        self.assertEqual(code, 200, body)
        engine.advance_v04_neighborhood_processes(self.root, now_iso=T_WILTED)

    def _declare_finite_supply(self, *, remaining: float) -> None:
        """Declare the world's default tap as finite with a bounded remainder."""
        state, _ = engine.load_state_readonly(self.root)
        state["water_supplies"] = {
            engine.DEFAULT_WATER_SOURCE_ID: {
                "supply_kind": "finite",
                "remaining_units": float(remaining),
                "max_per_action": 100.0,
            }
        }
        engine.save_state_atomic(self.root, state)


class AwayAndReturnTest(_Base):
    """在外不透视、不远程执行；回来才看得见、才浇得到。"""

    def test_01_away_no_rescue_cue_and_no_remote_water(self) -> None:
        self._init_clear_autumn()
        self._wilt_in_yard()
        hydration_truth = float(self._plant(now_iso=T_WILTED)["hydration"])
        self.assertEqual(self._plant(now_iso=T_WILTED)["stage"], "wilting_recoverable")

        # She really walks out of the household scope.
        self._leave_home(now_iso=T_WILTED)
        arrived_at = "2026-09-16T11:00:00+08:00"

        # No wilted pot calls for help from across the street.
        self.assertEqual(self._plant_descs(now_iso=arrived_at), [])

        # Her own projection does not peer into the yard from there...
        seen = self._plant(subject_view=True, now_iso=arrived_at)
        self.assertFalse(seen["care_reachable_now"])
        self.assertFalse(seen["observable_from_here"])
        self.assertIsNone(seen["stage"])
        self.assertIsNone(seen["hydration"])
        # ...while the world truth (and the partner's view) is unchanged.
        self.assertEqual(
            float(self._plant(now_iso=arrived_at)["hydration"]), hydration_truth
        )

        # A remote watering is refused by name and lands nothing.
        code, body = self._mutate(
            {"action": "water_or_move_plant", "operation": "water", "water_amount": 80},
            now_iso=arrived_at,
        )
        self.assertEqual(code, 409, body)
        self.assertIn(
            body.get("reason_code"),
            ("WATER_SOURCE_UNREACHABLE", "NO_WATER_SOURCE"),
            body,
        )
        truth = self._plant(now_iso=arrived_at)
        self.assertEqual(float(truth["hydration"]), hydration_truth)
        self.assertEqual(truth.get("last_water_receipt"), {})

        # A remote "move the pot" is physical work at the pot: also refused.
        code, body = self._mutate(
            {"action": "water_or_move_plant", "operation": "move", "target_place": "porch"},
            now_iso=arrived_at,
        )
        self.assertEqual(code, 409, body)
        self.assertEqual(body.get("reason_code"), "NOT_AT_PLANT", body)
        self.assertEqual(self._plant(now_iso=arrived_at)["place_id"], "yard")

    def test_02_back_home_sees_it_and_watering_really_restores(self) -> None:
        self._init_clear_autumn()
        self._wilt_in_yard()
        self._leave_home(now_iso=T_WILTED)
        away_at = "2026-09-16T11:00:00+08:00"
        self.assertEqual(self._plant_descs(now_iso=away_at), [])

        # Walk back into the household scope.
        code, body = self._mutate(
            {"action": "start_journey", "target_place": "home"},
            now_iso=away_at,
        )
        self.assertEqual(code, 200, body)
        back_at = "2026-09-16T12:00:00+08:00"
        # Persist the settled arrival so the zero-write collector reads the truth.
        engine.advance_v04_neighborhood_processes(self.root, now_iso=back_at)

        seen = self._plant(subject_view=True, now_iso=back_at)
        self.assertTrue(seen["care_reachable_now"])
        self.assertTrue(seen["observable_from_here"])
        self.assertEqual(seen["stage"], "wilting_recoverable")
        self.assertTrue(seen["water_supply"]["available"])
        source_id = seen["water_supply"]["source_id"]
        self.assertEqual(source_id, engine.DEFAULT_WATER_SOURCE_ID)

        descs = self._plant_descs(now_iso=back_at)
        self.assertEqual(len(descs), 1)
        desc = descs[0]
        self.assertEqual(desc["v04_action"], "water_or_move_plant")
        self.assertEqual(desc["v04_payload"]["operation"], "water")
        self.assertEqual(desc["v04_payload"]["water_source_id"], source_id)
        # The cue names the pot's own place and name, never a hard-coded species.
        self.assertIn(seen["name"], desc["title"])
        self.assertIn(seen["place_label_cn"], desc["title"])
        self.assertFalse(desc["requires_outing"])

        hydration_before = float(self._plant(now_iso=back_at)["hydration"])
        settled = loop_bridge.settle_v02_v03_round_consequences(
            self.root, self._event_for(desc, tag="water"), now_iso=back_at
        )
        self.assertEqual(settled["status"], "APPLIED", settled)

        after = self._plant(now_iso=back_at)
        self.assertGreater(float(after["hydration"]), hydration_before)
        self.assertNotEqual(after["stage"], "wilting_recoverable")
        receipt = after["last_water_receipt"]
        self.assertEqual(receipt["water_source_id"], source_id)
        self.assertEqual(receipt["supply_kind"], "service")
        self.assertFalse(receipt["inventory_deducted"])
        self.assertEqual(receipt["care_attribution"], "subject_personal")
        self.assertIn(receipt["water_source_label_cn"], receipt["note_cn"])

        # Situation changed (watered): no clock-in candidate left behind.
        self.assertEqual(self._plant_descs(now_iso=back_at), [])


class SelectedThenLeftTest(_Base):
    """选完之后人已经走了：这一下不落账，绝不编成浇过了。"""

    def test_01_candidate_selected_then_walked_out_lands_nothing(self) -> None:
        self._init_clear_autumn()
        self._wilt_in_yard()
        descs = self._plant_descs(now_iso=T_WILTED)
        self.assertEqual(len(descs), 1)
        event = loop_bridge.v02_v03_round_event_for_selected_candidate(
            loop_bridge.collect_v02_v03_loop_candidates(self.root, now_iso=T_WILTED),
            descs[0]["source_ref"],
        )
        self.assertIsNotNone(event)

        # She leaves before the step settles.
        self._leave_home(now_iso=T_WILTED)
        settle_at = "2026-09-16T11:00:00+08:00"
        hydration_before = float(self._plant(now_iso=settle_at)["hydration"])

        settled = loop_bridge.settle_v02_v03_round_consequences(
            self.root, event, now_iso=settle_at
        )
        self.assertEqual(settled["status"], "REFUSED", settled)
        self.assertFalse(settled.get("settled"))
        self.assertEqual(int(settled.get("optimistic_writes", 0)), 0)

        truth = self._plant(now_iso=settle_at)
        self.assertEqual(float(truth["hydration"]), hydration_before)
        self.assertEqual(truth.get("last_water_receipt"), {})


class WaterSupplyHonestyTest(_Base):
    """默认是供水服务（不扣库存）；声明成有限水量时只按实际供应扣减且重放幂等。"""

    def test_00_legacy_save_without_new_keys_still_reads_and_waters(self) -> None:
        """老存档没有 v1 新增的记账键：不迁移、不报错，读得出来也浇得进去。"""
        self._init_clear_autumn()
        self._wilt_in_yard()
        state, _ = engine.load_state_readonly(self.root)
        for key in (
            "last_watered_by",
            "last_water_source_id",
            "water_count",
            "last_water_receipt",
            "last_public_care_at",
            "care_attribution",
        ):
            state["potted_plant"].pop(key, None)
        state.pop("water_supplies", None)
        engine.save_state_atomic(self.root, state)

        legacy = self._plant(now_iso=T_WILTED)
        self.assertEqual(int(legacy["water_count"]), 0)
        self.assertEqual(legacy["care_attribution"], "")
        self.assertTrue(legacy["water_supply"]["available"])

        code, body = self._mutate(
            {"action": "water_or_move_plant", "operation": "water", "water_amount": 45},
            now_iso=T_WILTED,
        )
        self.assertEqual(code, 200, body)
        self.assertGreater(float(self._plant(now_iso=T_WILTED)["hydration"]), 0.0)

    def test_01_service_receipt_never_fakes_stock(self) -> None:
        self._init_clear_autumn()
        self._wilt_in_yard()
        code, body = self._mutate(
            {"action": "water_or_move_plant", "operation": "water", "water_amount": 80},
            now_iso=T_WILTED,
        )
        self.assertEqual(code, 200, body)
        receipt = body["result"]["water_receipt"]
        self.assertEqual(receipt["supply_kind"], "service")
        self.assertFalse(receipt["inventory_deducted"])
        self.assertNotIn("water_supplies", engine.load_state_readonly(self.root)[0])

    def test_02_no_water_means_no_cue_and_a_named_refusal(self) -> None:
        self._init_clear_autumn()
        self._wilt_in_yard()
        self._declare_finite_supply(remaining=0)

        self.assertEqual(self._plant_descs(now_iso=T_WILTED), [])
        seen = self._plant(subject_view=True, now_iso=T_WILTED)
        self.assertFalse(seen["water_supply"]["available"])
        self.assertEqual(seen["water_supply"]["reason_code"], "NO_WATER_SOURCE")

        code, body = self._mutate(
            {"action": "water_or_move_plant", "operation": "water", "water_amount": 45},
            now_iso=T_WILTED,
        )
        self.assertEqual(code, 409, body)
        self.assertEqual(body.get("reason_code"), "NO_WATER_SOURCE", body)
        self.assertEqual(self._plant(now_iso=T_WILTED).get("last_water_receipt"), {})

    def test_03_finite_supply_deducts_only_what_it_delivered_and_replays_quietly(self) -> None:
        self._init_clear_autumn()
        self._wilt_in_yard()
        self._declare_finite_supply(remaining=20.0)
        hydration_before = float(self._plant(now_iso=T_WILTED)["hydration"])

        payload = {
            "action": "water_or_move_plant",
            "operation": "water",
            "water_amount": 100,
            "operation_key": "test-finite-water-1",
        }
        code, body = self._mutate(payload, now_iso=T_WILTED)
        self.assertEqual(code, 200, body)
        receipt = body["result"]["water_receipt"]
        self.assertEqual(receipt["supply_kind"], "finite")
        self.assertTrue(receipt["inventory_deducted"])
        self.assertAlmostEqual(float(receipt["delivered_amount"]), 20.0, places=4)

        after = self._plant(now_iso=T_WILTED)
        expected = min(100.0, round(hydration_before + 20.0, 4))
        self.assertAlmostEqual(float(after["hydration"]), expected, places=4)
        state, _ = engine.load_state_readonly(self.root)
        self.assertAlmostEqual(
            float(state["water_supplies"][engine.DEFAULT_WATER_SOURCE_ID]["remaining_units"]),
            0.0,
            places=4,
        )

        # Same operation replayed: no second watering, no second deduction.
        code, body2 = self._mutate(payload, now_iso=T_WILTED)
        self.assertEqual(code, 200, body2)
        self.assertTrue(body2.get("already_applied"), body2)
        replay = self._plant(now_iso=T_WILTED)
        self.assertAlmostEqual(float(replay["hydration"]), float(after["hydration"]), places=4)
        state2, _ = engine.load_state_readonly(self.root)
        self.assertAlmostEqual(
            float(state2["water_supplies"][engine.DEFAULT_WATER_SOURCE_ID]["remaining_units"]),
            0.0,
            places=4,
        )

        # Now empty: another watering is a named refusal, not a made-up success.
        code, body3 = self._mutate(
            {
                "action": "water_or_move_plant",
                "operation": "water",
                "water_amount": 10,
                "operation_key": "test-finite-water-2",
            },
            now_iso=T_WILTED,
        )
        self.assertEqual(code, 409, body3)
        self.assertEqual(body3.get("reason_code"), "NO_WATER_SOURCE", body3)


class PublicCareIsADifferentSourceTest(_Base):
    """公共照料照规矩继续，但不算她亲自照顾；少浇水不引入死亡或惩罚。"""

    def test_01_public_care_runs_while_away_without_her_attribution(self) -> None:
        self._init_clear_autumn()
        self._leave_home(now_iso=T0)  # she is away for days
        engine.advance_v04_neighborhood_processes(self.root, now_iso=T_WILTED)

        # Authorize the standing arrangement (not a physical act at the pot).
        code, body = self._mutate(
            {
                "action": "water_or_move_plant",
                "operation": "toggle_public_care",
                "public_care_enabled": True,
            },
            now_iso=T_WILTED,
        )
        self.assertEqual(code, 200, body)
        self.assertNotEqual(body["result"]["care_attribution"], "subject_personal")

        later = "2026-09-21T10:00:00+08:00"
        engine.advance_v04_neighborhood_processes(self.root, now_iso=later)
        truth = self._plant(now_iso=later)

        self.assertTrue(truth["never_dies_offline"])
        self.assertGreaterEqual(float(truth["hydration"]), 55.0)
        self.assertIn(truth["stage"], ("seedling", "leafy", "thriving", "paused"))
        # Neighbours did it: her own hand never watered the pot.
        self.assertIsNone(truth["last_watered_at"])
        self.assertEqual(int(truth["water_count"]), 0)
        self.assertEqual(truth["care_attribution"], "neighborhood_public_care")
        self.assertTrue(truth["public_care_note_cn"])
        self.assertIsNotNone(truth["last_public_care_at"])
        # No death, no penalty score for watering less.
        self.assertNotIn("penalty", truth)
        self.assertNotIn("death", truth)

    def test_02_skipping_watering_pauses_growth_without_loss(self) -> None:
        self._init_clear_autumn()
        self._wilt_in_yard()
        truth = self._plant(now_iso=T_WILTED)
        self.assertEqual(truth["stage"], "wilting_recoverable")
        self.assertTrue(truth["never_dies_offline"])
        # Recoverable, not dead: the very same pot still waters back to life.
        self.assertIn(truth["stage"], engine.PLANT_STAGES)


if __name__ == "__main__":
    unittest.main()
