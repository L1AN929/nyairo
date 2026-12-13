#!/usr/bin/env python3
"""Ch.37 雨后回家：淋湿的那件外套换下来挂在家中可达处，身体不再穿着湿衣。

全部走真实入口：v0.4 的 ``set_local_weather`` / ``start_journey`` /
``advance_or_turnback_journey``、衣物 owner 的唯一真实淋雨入口
``record_outdoor_weather_exposure``、日常桥的 ``collect_v02_v03_loop_candidates``
与 ``settle_v02_v03_round_consequences``，以及 v0.4 的 ``body_dressed`` 投影。

覆盖的体验：
* 光是天气写着下雨（兜底/当前档位）不算沾湿；只有真的在露天雨里走过、
  由衣物 owner 记下的暴露才把身上这件外套变湿；
* 淋湿走回家后，「把湿外套挂起」是普通生活选择之一；人在街区里时不出这条
  家中候选，选中的旧选择在外提交也会被具名拒绝、一个字都不写；
* 脱下挂起后，身体不再处于穿湿衣状态，而挂着的仍是同一件外套，按衣物
  owner 的 elapsed 规则先湿、再潮、六小时后干；位置与干湿不因重启丢失，
  读投影本身零写入；
* 也可以先进屋继续手里的事、不挂；没有自动挂起，也没有编辑器“设干”；
* 只动衣物与环境专域：结算不碰进食/运动账本。

Run::

    /root/nya-venv/bin/python -B -m unittest tests.test_body_hang_wet_coat_after_return -v
"""

from __future__ import annotations

import hashlib
import sys
import tempfile
import unittest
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
from components.phone import somatic_comfort_view as somatic  # noqa: E402
from components.phone.v04_neighborhood_view import (  # noqa: E402
    mutate_v04_neighborhood_view,
    read_v04_neighborhood_view,
)

GARMENT_ID = "daily_coat"
GARMENT_LABEL = "藏青风衣"
HANG_REF = "v03_body_care:hang_outerwear"
HANG_POSITION_CN = "玄关挂钩"

T_SETUP = "2026-01-15T09:50:00+08:00"
T_RAIN = "2026-01-15T10:00:00+08:00"
T_WEAR = "2026-01-15T10:02:00+08:00"
T_LEAVE_YARD = "2026-01-15T10:05:00+08:00"
T_YARD = "2026-01-15T10:12:00+08:00"
T_EXPOSED = "2026-01-15T10:24:00+08:00"
T_LEAVE_BOOKSTORE = "2026-01-15T10:30:00+08:00"
T_BOOKSTORE = "2026-01-15T10:50:00+08:00"
T_LEAVE_HOME = "2026-01-15T11:00:00+08:00"
T_HOME = "2026-01-15T11:30:00+08:00"
T_STILL_WET = "2026-01-15T13:30:00+08:00"
T_STILL_DAMP = "2026-01-15T17:20:00+08:00"
T_DRY = "2026-01-15T17:40:00+08:00"


def _snapshot_tree(root: Path) -> dict[str, str]:
    snapshot: dict[str, str] = {}
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root).as_posix()
        if path.is_symlink():
            snapshot[rel] = "<symlink>"
        elif path.is_file():
            snapshot[rel] = hashlib.sha256(path.read_bytes()).hexdigest()
        elif path.is_dir():
            snapshot[rel + "/"] = "<dir>"
    return snapshot


class BodyHangWetCoatAfterReturnTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="hang-wet-coat-")
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        (self.root / "phone").mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------ helpers
    def _mutate(
        self, payload: dict[str, Any], *, now_iso: str, actor: str = "subject"
    ) -> tuple[int, dict[str, Any]]:
        return mutate_v04_neighborhood_view(
            self.root, payload, actor_side=actor, now_iso=now_iso
        )

    def _data(self, *, now_iso: str, subject: bool = True) -> dict[str, Any]:
        code, body = read_v04_neighborhood_view(
            self.root, has_subject_capability=subject, now_iso=now_iso
        )
        self.assertEqual(code, 200, body)
        return body["data"]

    def _dressed(self, *, now_iso: str) -> dict[str, Any]:
        return self._data(now_iso=now_iso)["weather_and_ground"]["body_dressed"]

    def _set_rain(self) -> None:
        code, body = self._mutate(
            {
                "action": "set_local_weather",
                "weather": "rain",
                "airflow": "medium",
                "season": "winter",
            },
            now_iso=T_SETUP,
            actor="partner",
        )
        self.assertEqual(code, 200, body)

    def _wear_dry_coat(self) -> None:
        code, body = somatic.mutate_somatic_comfort_view(
            self.root,
            {
                "action": "wear_outerwear",
                "garment_id": GARMENT_ID,
                "label": GARMENT_LABEL,
                "dryness": "dry",
            },
            actor_side="her",
            now_iso=T_WEAR,
        )
        self.assertEqual(code, 200, body)

    def _walk_to(self, target: str, *, departed_at: str, arrived_at: str) -> None:
        code, body = self._mutate(
            {"action": "start_journey", "target_place": target}, now_iso=departed_at
        )
        self.assertEqual(code, 200, body)
        self.assertEqual(body["journey"]["state"], "in_transit", body)
        code, body = self._mutate(
            {"action": "advance_or_turnback_journey", "operation": "advance"},
            now_iso=arrived_at,
        )
        self.assertEqual(code, 200, body)
        self.assertEqual(body["journey"]["state"], "arrived", body)
        self.assertEqual(body["journey"]["current_place_id"], target, body)

    def _real_rain_exposure(self) -> dict[str, Any]:
        exposure = somatic.record_outdoor_weather_exposure(
            self.root,
            place_id="yard",
            weather="rain",
            duration_seconds=720.0,
            operation_key="hang-coat-real-rain-1",
            now_iso=T_EXPOSED,
        )
        self.assertTrue(exposure["exposed"], exposure)
        self.assertEqual(exposure["dryness"], "wet", exposure)
        self.assertEqual(
            exposure["dampness_source"], somatic.VERIFIED_OUTDOOR_EXPOSURE_SOURCE
        )
        return exposure

    def _collect(self, *, now_iso: str) -> dict[str, Any]:
        return bridge.collect_v02_v03_loop_candidates(self.root, now_iso=now_iso)

    def _hang_candidates(self, *, now_iso: str) -> dict[str, dict[str, Any]]:
        collected = self._collect(now_iso=now_iso)
        return {
            str(desc.get("source_ref")): dict(desc)
            for desc in (collected.get("descriptors") or {}).values()
            if str(desc.get("source_ref") or "") == HANG_REF
        }

    def _hang_event(self, *, now_iso: str, decision_id: str) -> dict[str, Any]:
        collected = self._collect(now_iso=now_iso)
        event = bridge.v02_v03_round_event_for_selected_candidate(
            collected, HANG_REF, now_iso=now_iso, decision_id=decision_id
        )
        self.assertIsNotNone(event)
        return event

    def _settle(self, event: dict[str, Any], *, now_iso: str) -> dict[str, Any]:
        return bridge.settle_v02_v03_round_consequences(
            self.root, event, now_iso=now_iso
        )

    def _wet_at_home(self) -> None:
        """真实走一遍：下雨 → 穿干外套去小院 → 露天淋湿 → 回家。"""

        self._set_rain()
        self._wear_dry_coat()
        self._walk_to("yard", departed_at=T_LEAVE_YARD, arrived_at=T_YARD)
        self._real_rain_exposure()
        self._walk_to("home", departed_at=T_LEAVE_HOME, arrived_at=T_HOME)

    # ------------------------------------------------------------------ cases
    def test_01_weather_alone_does_not_wet_but_verified_rain_exposure_does(self) -> None:
        self._set_rain()
        self._wear_dry_coat()
        self._walk_to("yard", departed_at=T_LEAVE_YARD, arrived_at=T_YARD)

        # 天气档位写着下雨，但人身上这件还是干的——这场雨还没真的落在她身上。
        dry = self._dressed(now_iso=T_YARD)
        self.assertTrue(dry["location"]["open_air"])
        self.assertTrue(dry["weather"]["rainy"])
        self.assertTrue(dry["outerwear"]["on_body"])
        self.assertEqual(dry["outerwear"]["dryness"], "dry")
        self.assertEqual(dry["body"]["moisture_band"], "dry")
        self.assertFalse(dry["body"]["wearing_wet_outerwear"])
        self.assertFalse(dry["choice"]["can_hang_wet_coat_here"])
        self.assertEqual(self._hang_candidates(now_iso=T_YARD), {})

        # 真的在露天雨里走过 12 分钟：唯一的真实暴露入口把同一件外套记成湿。
        self._real_rain_exposure()
        wet = self._dressed(now_iso=T_EXPOSED)
        self.assertTrue(wet["outerwear"]["on_body"])
        self.assertEqual(wet["outerwear"]["garment_id"], GARMENT_ID)
        self.assertEqual(wet["outerwear"]["dryness"], "wet")
        self.assertEqual(wet["outerwear"]["dampness_source"],
                         somatic.VERIFIED_OUTDOOR_EXPOSURE_SOURCE)
        self.assertEqual(wet["body"]["moisture_band"], "wet")
        self.assertTrue(wet["body"]["wearing_wet_outerwear"])
        self.assertTrue(wet["choice"]["can_hang_wet_coat_here"])

        candidates = self._hang_candidates(now_iso=T_EXPOSED)
        self.assertIn(HANG_REF, candidates)
        desc = candidates[HANG_REF]
        self.assertEqual(desc["garment_id"], GARMENT_ID)
        self.assertEqual(desc["garment_dryness"], "wet")
        self.assertEqual(desc["hang_position"], HANG_POSITION_CN)
        self.assertFalse(desc["requires_outing"])
        self.assertIn(GARMENT_LABEL, desc["title_hint"])

    def test_02_home_choice_hangs_same_coat_and_keeps_its_dampness(self) -> None:
        self._set_rain()
        self._wear_dry_coat()
        self._walk_to("yard", departed_at=T_LEAVE_YARD, arrived_at=T_YARD)
        self._real_rain_exposure()
        selected_at_home_scope = self._hang_event(
            now_iso=T_EXPOSED, decision_id="hang-later"
        )

        # 人在街区里：不出家中的挂衣候选；离家前选中的旧选择在外提交被拒，零写入。
        self._walk_to(
            "bookstore", departed_at=T_LEAVE_BOOKSTORE, arrived_at=T_BOOKSTORE
        )
        self.assertEqual(self._hang_candidates(now_iso=T_BOOKSTORE), {})
        refused = self._settle(selected_at_home_scope, now_iso=T_BOOKSTORE)
        self.assertEqual(refused["status"], "REFUSED", refused)
        self.assertEqual(refused["reason_code"], "NOT_AT_HOME_FOR_OUTERWEAR", refused)
        self.assertEqual(refused["optimistic_writes"], 0, refused)
        state, _reason = somatic.read_state(self.root)
        self.assertEqual(state["garment"]["state"], "wear")
        self.assertEqual(state["garment"]["dryness"], "wet")

        # 真实走回家：同一件湿外套，普通生活选择里多了一条“换下来挂起”。
        self._walk_to("home", departed_at=T_LEAVE_HOME, arrived_at=T_HOME)
        candidates = self._hang_candidates(now_iso=T_HOME)
        self.assertIn(HANG_REF, candidates)
        at_home = self._dressed(now_iso=T_HOME)
        self.assertTrue(at_home["body"]["wearing_wet_outerwear"])
        self.assertTrue(at_home["choice"]["can_hang_wet_coat_here"])

        event = self._hang_event(now_iso=T_HOME, decision_id="hang-at-home")
        self.assertEqual(event["action_kind"], "HANG_OUTERWEAR", event)
        self.assertEqual(event["garment_id"], GARMENT_ID, event)
        self.assertEqual(event["hang_position"], HANG_POSITION_CN, event)
        settled = self._settle(event, now_iso=T_HOME)
        self.assertEqual(settled["status"], "APPLIED", settled)
        self.assertIn("hang_outerwear", settled["details"])

        # 换下之后：身体不再穿湿衣；挂着的仍是同一件，位置在家、还湿着，计时已开始。
        after = self._dressed(now_iso=T_HOME)
        self.assertFalse(after["outerwear"]["on_body"])
        self.assertEqual(after["outerwear"]["status"], "not_worn")
        self.assertEqual(after["outerwear"]["state"], "hang")
        self.assertTrue(after["outerwear"]["hanging"])
        self.assertTrue(after["outerwear"]["hanging_reachable_here"])
        self.assertEqual(after["outerwear"]["garment_id"], GARMENT_ID)
        self.assertEqual(after["outerwear"]["label"], GARMENT_LABEL)
        self.assertEqual(after["outerwear"]["hang_position"], HANG_POSITION_CN)
        self.assertEqual(after["outerwear"]["dryness"], "wet")
        self.assertEqual(after["outerwear"]["drying"]["total_seconds"],
                         somatic.DRYING_SECONDS)
        self.assertEqual(self._dressed(now_iso=T_HOME)["body"]["moisture_band"],
                         "unknown")
        self.assertFalse(after["body"]["wearing_wet_outerwear"])
        self.assertFalse(after["health"]["illness_claimed"])
        self.assertTrue(after["health"]["wet_does_not_mean_sick"])

        # 重启 = 重新从盘上读同一份衣物状态：位置、衣物身份和干燥锚点都在原处。
        disk_state, disk_reason = somatic.read_state(self.root)
        self.assertIsNone(disk_reason)
        garment = disk_state["garment"]
        self.assertEqual(garment["garment_id"], GARMENT_ID)
        self.assertEqual(garment["label"], GARMENT_LABEL)
        self.assertEqual(garment["state"], "hang")
        self.assertEqual(garment["hang_position"], HANG_POSITION_CN)
        self.assertEqual(garment["dampness_source"],
                         somatic.VERIFIED_OUTDOOR_EXPOSURE_SOURCE)
        self.assertEqual(garment["drying"]["started_at"], T_HOME)
        self.assertEqual(garment["drying"]["total_seconds"], somatic.DRYING_SECONDS)

        restarted = self._dressed(now_iso=T_HOME)
        self.assertEqual(restarted["outerwear"]["hang_position"], HANG_POSITION_CN)
        self.assertTrue(restarted["outerwear"]["hanging"])

        # 挂着的衣服仍会潮一段：两小时后还湿，快到六小时时转潮，六小时后干。
        still_wet = self._dressed(now_iso=T_STILL_WET)["outerwear"]
        self.assertEqual(still_wet["dryness"], "wet")
        self.assertGreater(still_wet["drying"]["remaining_seconds"], 0)
        still_damp = self._dressed(now_iso=T_STILL_DAMP)["outerwear"]
        self.assertEqual(still_damp["dryness"], "damp")
        self.assertGreater(still_damp["drying"]["remaining_seconds"], 0)
        dried = self._dressed(now_iso=T_DRY)["outerwear"]
        self.assertEqual(dried["dryness"], "dry")
        self.assertEqual(dried["drying"]["remaining_seconds"], 0)
        self.assertEqual(dried["hang_position"], HANG_POSITION_CN)

        # 已经挂起，不再出“换下来挂起”的重复候选。
        self.assertEqual(self._hang_candidates(now_iso=T_DRY), {})

        # 读投影只读：同一时刻多次读取一个字节都不改。
        before_reads = _snapshot_tree(self.root)
        self._dressed(now_iso=T_STILL_DAMP)
        self._dressed(now_iso=T_STILL_DAMP)
        after_reads = _snapshot_tree(self.root)
        self.assertEqual(before_reads, after_reads)

    def test_03_can_go_inside_and_keep_doing_what_she_was_doing(self) -> None:
        self._setup_wet_at_home_for_choice_test()

        before = _snapshot_tree(self.root)
        # 进屋先不挂：外套仍在身上、仍湿，身体仍处于穿湿衣状态。
        for now_iso in (T_HOME, T_STILL_WET, T_STILL_DAMP):
            dressed = self._dressed(now_iso=now_iso)
            self.assertTrue(dressed["outerwear"]["on_body"])
            self.assertEqual(dressed["outerwear"]["dryness"], "wet")
            self.assertTrue(dressed["body"]["wearing_wet_outerwear"])
            self.assertIn(HANG_REF, self._hang_candidates(now_iso=now_iso))
        after = _snapshot_tree(self.root)
        self.assertEqual(before, after, "不挂起时读与候选都不应写盘")

        # 不挂不是拒绝生活选择：晚些时候仍然可以用同一条候选挂起。
        event = self._hang_event(now_iso=T_DRY, decision_id="hang-after-working")
        settled = self._settle(event, now_iso=T_DRY)
        self.assertEqual(settled["status"], "APPLIED", settled)
        after_hang = self._dressed(now_iso=T_DRY)
        self.assertFalse(after_hang["outerwear"]["on_body"])
        self.assertEqual(after_hang["outerwear"]["state"], "hang")
        self.assertEqual(after_hang["outerwear"]["dryness"], "wet")

    def test_04_only_the_clothes_and_environment_are_touched(self) -> None:
        self._setup_wet_at_home_for_choice_test()

        before = _snapshot_tree(self.root)
        event = self._hang_event(now_iso=T_HOME, decision_id="hang-scope")
        settled = self._settle(event, now_iso=T_HOME)
        after = _snapshot_tree(self.root)
        self.assertEqual(settled["status"], "APPLIED", settled)

        changed = {
            rel for rel in set(before) | set(after) if before.get(rel) != after.get(rel)
        }
        changed_files = {rel for rel in changed if not rel.endswith("/")}
        self.assertIn("phone/somatic_comfort.json", changed_files)
        # 衣物与环境专域：没有写进食/运动/身体需求账本。
        touched_body_or_food = {
            rel for rel in changed_files
            if rel.startswith("body/")
            or rel.startswith("data/body/")
            or "lived_needs" in rel
            or "kitchen" in rel
        }
        self.assertEqual(touched_body_or_food, set(), changed_files)
        self.assertNotIn("lived_needs_relief", settled["details"])
        self.assertNotIn("kitchen_consumption", settled["details"])
        self.assertEqual(settled["llm_calls"], 0, settled)

        # 挂着的衣服仍只是衣物事实：名字不是防水/保暖能力，湿也不等于生病。
        dressed = self._dressed(now_iso=T_HOME)
        self.assertFalse(dressed["outerwear"]["label_read_as_capability"])
        self.assertFalse(dressed["health"]["illness_claimed"])
        self.assertTrue(dressed["health"]["wet_does_not_mean_sick"])

    def _setup_wet_at_home_for_choice_test(self) -> None:
        self._set_rain()
        self._wear_dry_coat()
        self._walk_to("yard", departed_at=T_LEAVE_YARD, arrived_at=T_YARD)
        self._real_rain_exposure()
        self._walk_to("home", departed_at=T_LEAVE_HOME, arrived_at=T_HOME)


if __name__ == "__main__":
    unittest.main()
