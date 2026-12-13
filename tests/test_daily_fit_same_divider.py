#!/usr/bin/env python3
"""Ch.40 §三/四/八: a declared oversized pair waits honestly overnight.

The engine owns the fit verdict for a pair that both declare a finite size
category.  The caller cannot talk an oversized divider into a host by passing
``part_fits=True``; only a real adaptation (a patch unit actually taken off an
edge) or a move to another host whose declaration accepts the category makes it
fit.  The half-finished part and the host keep their identities across the day.

Everything runs through the ordinary open-act entry and the zero-write daily
opportunity scan -- no receipt, product or candidate is written directly.
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for _entry in (
    str(ROOT),
    str(ROOT / "components"),
    str(ROOT / "components" / "life" / "scripts"),
    str(ROOT / "components" / "world" / "scripts"),
    str(ROOT / "tests"),
):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

from components.world.scripts import v08_universal_matter as engine  # noqa: E402

T0 = "2026-11-16T09:00:00+08:00"
NEXT_DAY = "2026-11-17T09:00:00+08:00"


def _at(minutes: int, base: str = T0) -> str:
    return (datetime.fromisoformat(base) + timedelta(minutes=minutes)).isoformat(timespec="seconds")


class DailyFitSameDividerTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="v08-daily-fit-")
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    # -- helpers ---------------------------------------------------------

    def _view(self, *, actor_side: str = "subject", now: str = T0) -> dict:
        return engine.read_matter_space_view(self.root, actor_side=actor_side, now_iso=now)

    def _obj(self, object_id: str, *, now: str = T0) -> dict:
        for row in self._view(now=now)["objects"]:
            if row["object_id"] == object_id:
                return row
        raise AssertionError(f"object not in view: {object_id}")

    def _state_objects(self) -> dict:
        return engine._read_state_zero_write(self.root)["matter_objects"]

    def _act(self, payload: dict, *, now: str = T0) -> dict:
        receipt = engine.compose_open_act(self.root, payload, now_iso=now)
        self.assertEqual(receipt["llm_calls"], 0)
        return receipt

    def _scan(self, *, now: str = T0) -> list[dict]:
        return engine.scan_matter_opportunities_zero_write(self.root, now_iso=now)

    def _clear_desk(self, *, now: str = T0) -> None:
        """Move the authored desk clutter aside so ordinary objects have room."""

        self._act({
            "intent_cn": "把桌面收拾开，腾出做东西的地方",
            "steps": [
                {"op": "PLACE_OR_MOVE", "object_id": "pen_01", "target_parent_id": "dining_table"},
                {"op": "PLACE_OR_MOVE", "object_id": "pen_02", "target_parent_id": "dining_table"},
                {"op": "PLACE_OR_MOVE", "object_id": "sketch_sheet_01",
                 "target_parent_id": "dining_table"},
                {"op": "PLACE_OR_MOVE", "object_id": "ceramic_cup_01",
                 "target_parent_id": "kitchen_counter"},
            ],
        }, now=now)

    def _introduce(self, object_id: str, label: str, kind: str, target: str, **extra) -> dict:
        step = {
            "op": "INTRODUCE_ITEM",
            "object_id": object_id,
            "label_cn": label,
            "item_kind": kind,
            "target_parent_id": target,
        }
        step.update(extra)
        return self._act({"intent_cn": f"放入{label}", "steps": [step]})

    def _cut_divider(self, stock_id: str, part_id: str, *, size_class: str = "medium") -> dict:
        return self._act({
            "intent_cn": "裁一块隔板出来",
            "steps": [{
                "op": "SPLIT_MATERIAL",
                "object_id": stock_id,
                "take_units": 1,
                "output_object_id": part_id,
                "output_label_cn": "裁好的隔板",
                "assembly_role": "insert_part",
                "fit_size_class": size_class,
            }],
        })

    def _craft_candidate(self, *candidates: dict) -> dict:
        for candidate in candidates:
            if candidate.get("availability_basis") == "MATTER_PART_OVERSIZED_UNFITTED":
                return candidate
        raise AssertionError("no oversized craft continuation was offered")

    # -- 1: an unchanged retry stays oversized; a real trim fits -------------

    def test_unchanged_retry_stays_oversized_then_real_trim_fits(self) -> None:
        self._clear_desk()
        self._introduce(
            "box_narrow", "窄口旧木盒", "everyday", "home_desk",
            assembly_role="host_frame", accepts_insert_size_classes=["small"],
        )
        self._introduce(
            "stock_blue", "整张厚卡纸", "paper", "home_desk",
            paper_like=True, material_units=3,
        )
        split = self._cut_divider("stock_blue", "divider_half")
        self.assertEqual(split["step_results"][0]["conserved_total_units"], 3)
        self._act({
            "intent_cn": "把剩下的卡纸挪到备餐台",
            "steps": [{"op": "PLACE_OR_MOVE", "object_id": "stock_blue",
                       "target_parent_id": "kitchen_counter"}],
        })
        self._introduce(
            "patch_blue", "蓝卡纸边角", "paper", "home_desk",
            paper_like=True, material_units=2,
        )
        self.assertEqual(self._obj("divider_half")["fit_size_class"], "medium")
        self.assertEqual(self._obj("divider_half")["material_units"], 1)

        # The caller insists it fits; the declared pair overrules the caller.
        tried = self._act({
            "intent_cn": "试着把隔板装进窄口旧木盒",
            "steps": [{
                "op": "ASSEMBLE_OR_DETACH_PART", "mode": "assemble",
                "host_object_id": "box_narrow", "part_object_id": "divider_half",
                "part_fits": True,
            }],
        })
        step = tried["step_results"][0]
        self.assertFalse(step["fitted"])
        self.assertEqual(step["fit_status"], "oversized_unfitted")
        self.assertEqual(step["fit_source"], "declared")
        self.assertTrue(step["requested_part_fits"])
        self.assertEqual(step["fit_attempted_host_id"], "box_narrow")
        divider = self._obj("divider_half")
        self.assertEqual(divider["fit_status"], "oversized_unfitted")
        self.assertIsNone(divider["assembled_into_id"])
        self.assertEqual(divider["parent_id"], "home_desk")
        self.assertEqual(self._obj("box_narrow")["assembled_parts_ids"], [])

        # She may simply leave it: a day later it is the same original piece.
        tomorrow = self._obj("divider_half", now=NEXT_DAY)
        self.assertEqual(tomorrow["object_id"], "divider_half")
        self.assertEqual(tomorrow["material_units"], 1)
        self.assertEqual(tomorrow["fit_size_class"], "medium")
        self.assertEqual(tomorrow["fit_status"], "oversized_unfitted")
        self.assertIsNone(tomorrow["assembled_into_id"])
        self.assertEqual(self._obj("box_narrow", now=NEXT_DAY)["assembled_parts_ids"], [])

        # The daily entry still offers the same half-finished piece.
        candidate = self._craft_candidate(*self._scan(now=NEXT_DAY))
        self.assertEqual(candidate["target_ref"], "v08_matter:craft_refit:divider_half")
        payload = candidate["open_act_payload"]
        self.assertEqual([s["op"] for s in payload["steps"]],
                         ["PATCH_OR_REPAIR", "ASSEMBLE_OR_DETACH_PART"])
        self.assertEqual(payload["steps"][0]["patch_material_id"], "patch_blue")
        self.assertEqual(payload["steps"][1]["host_object_id"], "box_narrow")

        # A bare re-try with the boolean flipped again still cannot fit.
        retry = self._act({
            "intent_cn": "再试一次不修边直接装",
            "steps": [{
                "op": "ASSEMBLE_OR_DETACH_PART", "mode": "assemble",
                "host_object_id": "box_narrow", "part_object_id": "divider_half",
                "part_fits": True,
            }],
        }, now=NEXT_DAY)
        self.assertFalse(retry["step_results"][0]["fitted"])
        self.assertEqual(self._obj("divider_half", now=NEXT_DAY)["fit_status"],
                         "oversized_unfitted")

        # Following the daily hint: real edge trim + refit, all in one act.
        object_ids_before = set(self._state_objects())
        continued = self._act({
            **payload,
            "operation_key": "fit-same-divider-trim",
        }, now=NEXT_DAY)
        self.assertEqual(continued["status"], "applied")
        trim_step, fit_step = continued["step_results"]
        self.assertTrue(trim_step["fit_trimmed"])
        self.assertEqual(trim_step["fit_size_class_before"], "medium")
        self.assertEqual(trim_step["fit_size_class_after"], "small")
        self.assertEqual(trim_step["patch_units_before"], 2)
        self.assertEqual(trim_step["patch_units_after"], 1)
        self.assertTrue(fit_step["fitted"])
        self.assertEqual(fit_step["fit_source"], "declared")

        divider = self._obj("divider_half", now=NEXT_DAY)
        self.assertEqual(divider["fit_size_class"], "small")
        self.assertEqual(divider["fit_status"], "fitted")
        self.assertEqual(divider["assembled_into_id"], "box_narrow")
        self.assertEqual(divider["object_id"], "divider_half")
        self.assertEqual(self._obj("box_narrow", now=NEXT_DAY)["assembled_parts_ids"],
                         ["divider_half"])
        self.assertEqual(self._obj("patch_blue", now=NEXT_DAY)["material_units"], 1)
        self.assertEqual(set(self._state_objects()), object_ids_before,
                         "trimming never conjures a second copy of the same piece")

        # Replaying the same operation does not consume another unit or refit anew.
        replay = self._act({
            **payload,
            "operation_key": "fit-same-divider-trim",
        }, now=_at(30, NEXT_DAY))
        self.assertTrue(replay["already_applied"])
        self.assertEqual(self._obj("patch_blue", now=_at(30, NEXT_DAY))["material_units"], 1)
        self.assertEqual(set(self._state_objects()), object_ids_before)

        # Existing split conservation still holds on the one real instance.
        stock = self._obj("stock_blue", now=NEXT_DAY)
        self.assertEqual(stock["material_units"] + divider["material_units"], 3)

    # -- 2: a declared-compatible other host is a real change -----------------

    def test_switch_to_declared_compatible_host_fits(self) -> None:
        self._clear_desk()
        self._introduce(
            "box_narrow", "窄口旧木盒", "everyday", "home_desk",
            assembly_role="host_frame", accepts_insert_size_classes=["small"],
        )
        self._introduce(
            "box_wide", "宽口旧木盒", "everyday", "home_desk",
            assembly_role="host_frame", accepts_insert_size_classes=["medium", "large"],
        )
        self._introduce(
            "stock_red", "整张红卡纸", "paper", "home_desk",
            paper_like=True, material_units=2,
        )
        self._cut_divider("stock_red", "divider_day2")
        # No patch paper stays on the desk: a trim is not the offered path.
        self._act({
            "intent_cn": "把剩下的红卡纸挪到备餐台",
            "steps": [{"op": "PLACE_OR_MOVE", "object_id": "stock_red",
                       "target_parent_id": "kitchen_counter"}],
        })

        tried = self._act({
            "intent_cn": "试着装进窄口旧木盒",
            "steps": [{
                "op": "ASSEMBLE_OR_DETACH_PART", "mode": "assemble",
                "host_object_id": "box_narrow", "part_object_id": "divider_day2",
                "part_fits": True,
            }],
        })
        self.assertFalse(tried["step_results"][0]["fitted"])
        self.assertEqual(self._obj("divider_day2")["fit_status"], "oversized_unfitted")

        # Nothing happens just by rereading the world the next day.
        object_ids_before = set(self._state_objects())
        self.assertEqual(self._obj("divider_day2", now=NEXT_DAY)["fit_status"],
                         "oversized_unfitted")
        self.assertEqual(self._obj("box_wide", now=NEXT_DAY)["assembled_parts_ids"], [])

        candidate = self._craft_candidate(*self._scan(now=NEXT_DAY))
        self.assertEqual(candidate["target_ref"], "v08_matter:craft_refit:divider_day2")
        payload = candidate["open_act_payload"]
        self.assertEqual([s["op"] for s in payload["steps"]], ["ASSEMBLE_OR_DETACH_PART"])
        self.assertEqual(payload["steps"][0]["host_object_id"], "box_wide")

        moved = self._act({
            **payload,
            "operation_key": "fit-same-divider-rehost",
        }, now=NEXT_DAY)
        self.assertEqual(moved["status"], "applied")
        step = moved["step_results"][0]
        self.assertTrue(step["fitted"])
        self.assertEqual(step["fit_source"], "declared")
        divider = self._obj("divider_day2", now=NEXT_DAY)
        self.assertEqual(divider["object_id"], "divider_day2")
        self.assertEqual(divider["material_units"], 1)
        self.assertEqual(divider["fit_status"], "fitted")
        self.assertEqual(divider["assembled_into_id"], "box_wide")
        self.assertEqual(self._obj("box_wide", now=NEXT_DAY)["assembled_parts_ids"],
                         ["divider_day2"])
        # The original host is untouched and no copy of either object appeared.
        self.assertEqual(self._obj("box_narrow", now=NEXT_DAY)["assembled_parts_ids"], [])
        self.assertEqual(set(self._state_objects()), object_ids_before)
        self.assertEqual(self._obj("stock_red", now=NEXT_DAY)["material_units"], 1)
        self.assertEqual(self._obj("stock_red", now=NEXT_DAY)["material_units"]
                         + divider["material_units"], 2)

        replay = self._act({
            **payload,
            "operation_key": "fit-same-divider-rehost",
        }, now=_at(30, NEXT_DAY))
        self.assertTrue(replay["already_applied"])
        self.assertEqual(set(self._state_objects()), object_ids_before)


if __name__ == "__main__":
    unittest.main(verbosity=2)
