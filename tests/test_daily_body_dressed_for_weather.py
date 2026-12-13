#!/usr/bin/env python3
"""Ch.33 / Ch.41 §六：去小院时冷或遇雨，按空间天气 + 身上这件外衣给身体处境。

全部走真实入口：v0.4 街区命令（``set_local_weather`` / ``start_journey`` /
``advance_or_turnback_journey``）、v0.4 投影、以及既有的衣物正式入口
（``mutate_somatic_comfort_view`` 的 ``wear_outerwear`` / ``hang_outerwear``）。
没有新建天气或穿衣状态。

覆盖的体验：
* 小院露天、冬天寒雨：挂在屋里的外套不算穿在身上——身体是“冷 + 露天淋雨”，
  而那件挂着的外套仍然是干的；
* 她主动把这件可达的外套穿上后，同一处同一场雨里身体变成“被挡一层 + 外衣层干爽”；
* 雨真的落在身上、外衣湿了也不会被写成生病；外套名字里写“防水”也不改变干湿；
* 回到屋里后，露天冷热不再直接落到身上；她可以选择不脱，也可以脱下挂起；
* 这些读取零写入，伙伴视角拿不到这份身体私读。

Run::

    /root/nya-venv/bin/python -B -m unittest tests.test_daily_body_dressed_for_weather -v
"""

from __future__ import annotations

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

from components.phone import somatic_comfort_view as somatic  # noqa: E402
from components.phone.v04_neighborhood_view import (  # noqa: E402
    mutate_v04_neighborhood_view,
    read_v04_neighborhood_view,
)
from components.world.scripts import v04_neighborhood_living as engine  # noqa: E402

T0 = "2026-01-15T10:00:00+08:00"          # 冬天上午，先在家
T_RAIN = "2026-01-15T10:05:00+08:00"      # 出门前已在下雨
T_AT_YARD = "2026-01-15T10:12:00+08:00"   # 已走到小院
T_WEAR = "2026-01-15T10:14:00+08:00"
T_BACK_HOME = "2026-01-15T10:26:00+08:00"
T_TAKE_OFF = "2026-01-15T10:30:00+08:00"

GARMENT_ID = "daily_coat"


def _snapshot_tree(root: Path) -> dict[str, bytes]:
    snapshot: dict[str, bytes] = {}
    for path in sorted(root.rglob("*")):
        rel = str(path.relative_to(root))
        if path.is_symlink():
            snapshot[rel] = b"<symlink>"
        elif path.is_file():
            snapshot[rel] = path.read_bytes()
        elif path.is_dir():
            snapshot[rel + "/"] = b""
    return snapshot


class DailyBodyDressedForWeatherTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="daily-body-dressed-")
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

    def _subject_view(self, *, now_iso: str) -> dict[str, Any]:
        code, body = read_v04_neighborhood_view(
            self.root, has_subject_capability=True, now_iso=now_iso
        )
        self.assertEqual(code, 200, body)
        return body

    def _partner_view(self, *, now_iso: str) -> dict[str, Any]:
        code, body = read_v04_neighborhood_view(
            self.root, has_subject_capability=False, now_iso=now_iso
        )
        self.assertEqual(code, 200, body)
        return body

    def _dressed(self, *, now_iso: str) -> dict[str, Any]:
        return self._subject_view(now_iso=now_iso)["data"]["weather_and_ground"][
            "body_dressed"
        ]

    def _somatic(self, payload: dict[str, Any], *, now_iso: str) -> dict[str, Any]:
        code, body = somatic.mutate_somatic_comfort_view(
            self.root, payload, actor_side="her", now_iso=now_iso
        )
        self.assertEqual(code, 200, body)
        return body

    def _wear(self, *, label: str, dryness: str, now_iso: str) -> dict[str, Any]:
        return self._somatic(
            {
                "action": "wear_outerwear",
                "garment_id": GARMENT_ID,
                "label": label,
                "dryness": dryness,
            },
            now_iso=now_iso,
        )

    def _hang(self, *, label: str, position: str, now_iso: str,
              dryness: str = "dry") -> dict[str, Any]:
        return self._somatic(
            {
                "action": "hang_outerwear",
                "garment_id": GARMENT_ID,
                "hang_position": position,
                "dryness": dryness,
            },
            now_iso=now_iso,
        )

    def _cold_rain(self, *, now_iso: str = T0) -> None:
        code, body = self._mutate(
            {
                "action": "set_local_weather",
                "weather": "rain",
                "airflow": "medium",
                "season": "winter",
            },
            now_iso=now_iso,
            actor="partner",
        )
        self.assertEqual(code, 200, body)

    def _walk_to(self, target: str, *, departed_at: str) -> None:
        code, body = self._mutate(
            {"action": "start_journey", "target_place": target}, now_iso=departed_at
        )
        self.assertEqual(code, 200, body)
        self.assertEqual(body["journey"]["state"], "in_transit", body)

    def _arrive(self, *, now_iso: str) -> None:
        code, body = self._mutate(
            {"action": "advance_or_turnback_journey", "operation": "advance"},
            now_iso=now_iso,
        )
        self.assertEqual(code, 200, body)
        self.assertEqual(body["journey"]["state"], "arrived", body)

    def _go_to_yard(self) -> None:
        self._walk_to("yard", departed_at=T_RAIN)
        self._arrive(now_iso=T_AT_YARD)
        self.assertEqual(
            self._subject_view(now_iso=T_AT_YARD)["journey"]["current_place_id"], "yard"
        )

    # ------------------------------------------------------------------ cases
    def test_01_hung_coat_is_not_on_body_and_worn_coat_changes_the_same_moment(self) -> None:
        self._cold_rain()
        self._hang(label="藏青风衣", position="室内衣架", now_iso=T0)
        self._go_to_yard()

        # 外套挂在屋里：院子的寒雨直接落在身上，挂着的外套没有因此变湿。
        hung = self._dressed(now_iso=T_AT_YARD)
        self.assertTrue(hung["location"]["open_air"])
        self.assertEqual(hung["location"]["place_id"], "yard")
        self.assertTrue(hung["weather"]["rainy"])
        self.assertTrue(hung["weather"]["applies_to_body"])
        self.assertFalse(hung["outerwear"]["on_body"])
        self.assertEqual(hung["outerwear"]["status"], "not_worn")
        self.assertEqual(hung["body"]["thermal_band"], "chilly")
        self.assertEqual(hung["body"]["moisture_band"], "exposed_to_rain")
        self.assertTrue(hung["carried"]["bag_contents_are_not_worn"])
        self.assertTrue(hung["choice"]["can_put_on"])
        self.assertFalse(hung["choice"]["can_take_off"])
        self.assertFalse(hung["health"]["illness_claimed"])
        self.assertTrue(hung["health"]["wet_does_not_mean_sick"])
        # The hung coat itself was not rewritten into a wet worn garment by reading.
        state, reason = somatic.read_state(self.root)
        self.assertIsNone(reason)
        self.assertEqual(state["garment"]["state"], "hang")
        self.assertEqual(state["garment"]["dryness"], "dry")

        # 她主动把这件可达的外套穿上，同一处同一场雨里身体处境变了。
        self._wear(label="藏青风衣", dryness="dry", now_iso=T_WEAR)
        worn = self._dressed(now_iso=T_WEAR)
        self.assertTrue(worn["outerwear"]["on_body"])
        self.assertEqual(worn["outerwear"]["status"], "worn")
        self.assertEqual(worn["body"]["thermal_band"], "cool")
        self.assertEqual(
            worn["body"]["thermal_basis"], "chilly_mitigated_by_dry_worn_outerwear"
        )
        self.assertEqual(worn["body"]["moisture_band"], "dry")
        self.assertTrue(worn["choice"]["can_take_off"])
        self.assertFalse(worn["choice"]["can_put_on"])
        self.assertFalse(worn["health"]["illness_claimed"])

    def test_02_wet_worn_coat_is_wet_not_illness_and_name_is_not_capability(self) -> None:
        self._cold_rain()
        # 名字写得再“防水”也不当能力；真正落在身上的雨按衣物 owner 记成湿。
        self._wear(label="号称防水的外套", dryness="dry", now_iso=T0)
        exposure = somatic.record_outdoor_weather_exposure(
            self.root,
            place_id="nearby_street",
            weather="rain",
            duration_seconds=720.0,
            has_umbrella=False,
            operation_key="dress-weather-rain-1",
            now_iso=T_RAIN,
        )
        self.assertTrue(exposure["exposed"], exposure)
        self.assertEqual(exposure["dryness"], "wet")
        self.assertEqual(exposure["dampness_source"], somatic.VERIFIED_OUTDOOR_EXPOSURE_SOURCE)

        self._go_to_yard()
        wet = self._dressed(now_iso=T_AT_YARD)
        self.assertTrue(wet["outerwear"]["on_body"])
        self.assertEqual(wet["outerwear"]["dryness"], "wet")
        self.assertEqual(wet["body"]["moisture_band"], "wet")
        self.assertEqual(wet["body"]["thermal_band"], "chilly")
        self.assertFalse(wet["outerwear"]["label_read_as_capability"])
        self.assertFalse(wet["health"]["illness_claimed"])
        self.assertTrue(wet["health"]["wet_does_not_mean_sick"])
        # The label is carried as a name only; it did not dry the body.
        self.assertEqual(wet["outerwear"]["label"], "号称防水的外套")

    def test_03_back_indoors_can_keep_it_on_or_take_it_off(self) -> None:
        self._cold_rain()
        self._wear(label="藏青风衣", dryness="dry", now_iso=T0)
        self._go_to_yard()
        self.assertTrue(self._dressed(now_iso=T_AT_YARD)["location"]["open_air"])

        # 真实走回家（小院 -> 门廊 -> 家）。
        self._walk_to("home", departed_at=T_BACK_HOME)
        self._arrive(now_iso="2026-01-15T10:32:00+08:00")
        self.assertEqual(
            self._subject_view(now_iso="2026-01-15T10:32:00+08:00")["journey"][
                "current_place_id"
            ],
            "home",
        )

        # 进屋后先选择“不脱”：露天冷热不再直接落到身上，外衣仍在身上。
        kept = self._dressed(now_iso="2026-01-15T10:32:00+08:00")
        self.assertFalse(kept["location"]["open_air"])
        self.assertFalse(kept["weather"]["applies_to_body"])
        self.assertEqual(kept["body"]["thermal_band"], "comfortable")
        self.assertEqual(kept["body"]["moisture_band"], "unknown")
        self.assertTrue(kept["outerwear"]["on_body"])
        self.assertTrue(kept["choice"]["can_take_off"])

        # 再选择脱下挂起：仍用同一个衣物正式入口，投影如实说不在身上。
        self._hang(label="藏青风衣", position="玄关挂钩", now_iso=T_TAKE_OFF)
        off = self._dressed(now_iso=T_TAKE_OFF)
        self.assertFalse(off["outerwear"]["on_body"])
        self.assertEqual(off["outerwear"]["status"], "not_worn")
        self.assertEqual(off["body"]["thermal_band"], "comfortable")
        self.assertEqual(off["body"]["moisture_band"], "unknown")
        self.assertFalse(off["choice"]["can_take_off"])

    def test_04_reads_are_zero_write_and_partner_view_is_withheld(self) -> None:
        self._cold_rain()
        self._hang(label="藏青风衣", position="室内衣架", now_iso=T0)
        self._go_to_yard()

        before = _snapshot_tree(self.root)
        first = self._dressed(now_iso=T_AT_YARD)
        second = self._dressed(now_iso=T_AT_YARD)
        partner = self._partner_view(now_iso=T_AT_YARD)["data"]["weather_and_ground"][
            "body_dressed"
        ]
        self.assertEqual(_snapshot_tree(self.root), before)
        self.assertEqual(first, second)
        self.assertEqual(partner["status"], "withheld")
        self.assertEqual(partner["reason_code"], "SUBJECT_ONLY_BODY_READ")
        self.assertTrue(partner["private_to_subject"])
        self.assertNotIn("outerwear", partner)

        # The projection itself never invents a health effect or a wet garment.
        self.assertFalse(first["health"]["illness_claimed"])
        self.assertTrue(first["health"]["wet_does_not_mean_sick"])
        self.assertEqual(first["source"], "v04_environment+phone_somatic_garment")
        self.assertEqual(first["llm_calls"], 0)

    def test_05_choice_actions_are_the_existing_garment_entry_and_replay_is_stable(self) -> None:
        self._cold_rain()
        self._go_to_yard()
        shown = self._dressed(now_iso=T_AT_YARD)
        self.assertEqual(shown["choice"]["put_on_action"], "wear_outerwear")
        self.assertEqual(shown["choice"]["take_off_action"], "hang_outerwear")

        first = self._wear(label="藏青风衣", dryness="dry", now_iso=T_WEAR)
        self.assertTrue(first["changed"], first)
        again = self._wear(label="藏青风衣", dryness="dry", now_iso=T_WEAR)
        self.assertFalse(again["changed"], again)
        state, _reason = somatic.read_state(self.root)
        self.assertEqual(state["garment"]["state"], "wear")


if __name__ == "__main__":
    unittest.main()
