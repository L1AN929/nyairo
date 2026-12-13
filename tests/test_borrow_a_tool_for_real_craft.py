#!/usr/bin/env python3
"""Ch.40 §三四八: one borrowed ruler really helps the same half-finished piece.

The ruler is not a second craft system.  It is an ordinary shared-shelf tool
whose borrowing row declares one honest capability: it can check the world
pack's declared size category.  With that tool actually at hand beside the
half-finished piece and its intended host, she may choose to check the pair;
the verdict comes only from the two objects' own declarations.  The check
never trims, consumes the tool or fits anything.

The whole chain runs on one real instance through the ordinary open-act entry
and the zero-write daily opportunity scan:

    borrow at the corner -> carry home -> check -> leave it resting ->
    return the ruler -> another same-capable tool substitutes -> trim and fit

A returned tool cannot be used again; a tool left elsewhere is not at hand.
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
from components.phone.v04_neighborhood_view import (  # noqa: E402
    mutate_v04_neighborhood_view,
)

T0 = "2026-11-16T09:00:00+08:00"
NEXT_DAY = "2026-11-17T09:00:00+08:00"


def _at(minutes: int, base: str = T0) -> str:
    return (datetime.fromisoformat(base) + timedelta(minutes=minutes)).isoformat(timespec="seconds")


class BorrowAToolForRealCraftTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="v08-borrow-tool-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "phone").mkdir()
        (self.root / "world").mkdir()

    # -- ordinary entry / reads -------------------------------------------

    def _act(self, payload: dict, *, now: str = T0) -> dict:
        receipt = engine.compose_open_act(self.root, payload, now_iso=now)
        self.assertEqual(receipt["llm_calls"], 0)
        return receipt

    def _scan(self, *, now: str = T0) -> list[dict]:
        return engine.scan_matter_opportunities_zero_write(self.root, now_iso=now)

    def _objects(self, *, now: str = T0) -> list[dict]:
        return engine.read_matter_space_view(self.root, now_iso=now)["objects"]

    def _obj(self, object_id: str, *, now: str = T0) -> dict:
        for row in self._objects(now=now):
            if row["object_id"] == object_id:
                return row
        raise AssertionError(f"object not in view: {object_id}")

    def _raw(self, object_id: str) -> dict:
        return dict(engine._read_state_zero_write(self.root)["matter_objects"][object_id])

    def _candidate(self, availability_basis: str, *, now: str = T0) -> dict:
        for candidate in self._scan(now=now):
            if candidate.get("availability_basis") == availability_basis:
                return candidate
        raise AssertionError(f"no candidate with basis {availability_basis}")

    def _has_basis(self, availability_basis: str, *, now: str = T0) -> bool:
        return any(c.get("availability_basis") == availability_basis for c in self._scan(now=now))

    def _state_object_ids(self) -> set[str]:
        return set(engine._read_state_zero_write(self.root)["matter_objects"])

    # -- real outing ------------------------------------------------------

    def _prep_bag(self, now: str) -> None:
        receipt = self._act({
            "intent_cn": "出门前把画笔收进帆布挎包，背上包",
            "steps": [{
                "op": "PACK_FOR_OUTING",
                "carrier_id": "canvas_bag",
                "item_ids": ["pen_01"],
            }],
        }, now=now)
        self.assertEqual(receipt["step_results"][0]["status"], "packed", receipt)

    def _clear_desk(self, now: str) -> None:
        receipt = self._act({
            "intent_cn": "把桌面收拾开，腾出做东西的地方",
            "steps": [
                {"op": "PLACE_OR_MOVE", "object_id": "pen_02",
                 "target_parent_id": "dining_table"},
                {"op": "PLACE_OR_MOVE", "object_id": "sketch_sheet_01",
                 "target_parent_id": "dining_table"},
                {"op": "PLACE_OR_MOVE", "object_id": "ceramic_cup_01",
                 "target_parent_id": "kitchen_counter"},
            ],
        }, now=now)
        self.assertEqual(receipt["status"], "applied", receipt)

    def _walk_to(
        self,
        target_place: str,
        depart: str,
        arrive: str,
        *,
        carry: list[str] | None = None,
    ) -> None:
        payload: dict = {"action": "start_journey", "target_place": target_place}
        if carry:
            payload["carry_item_ids"] = list(carry)
        code, body = mutate_v04_neighborhood_view(
            self.root, payload, actor_side="subject", now_iso=depart
        )
        self.assertEqual(code, 200, body)
        self.assertEqual(body["status"], "applied")
        code, body = mutate_v04_neighborhood_view(
            self.root,
            {"action": "advance_or_turnback_journey", "operation": "advance"},
            actor_side="subject",
            now_iso=arrive,
        )
        self.assertEqual(code, 200, body)

    # -- authored material ------------------------------------------------

    def _introduce(
        self, object_id: str, label: str, kind: str, target: str, *, now: str = T0, **extra
    ) -> dict:
        step = {
            "op": "INTRODUCE_ITEM",
            "object_id": object_id,
            "label_cn": label,
            "item_kind": kind,
            "target_parent_id": target,
        }
        step.update(extra)
        return self._act({"intent_cn": f"放入{label}", "steps": [step]}, now=now)

    # ------------------------------------------------------------------
    # 1. the real chain on one instance
    # ------------------------------------------------------------------

    def test_borrow_check_return_and_substitute_for_real_craft(self) -> None:
        self._prep_bag(T0)
        self._clear_desk(_at(2))

        # Walk to the real shared shelf and borrow the ruler into her own bag.
        self._walk_to("street_corner", _at(4), _at(10), carry=["canvas_bag"])
        borrow = self._act({
            "intent_cn": "从街角共享架借一把裁纸尺",
            "steps": [{
                "op": "BORROW_NEIGHBORHOOD_ITEM",
                "source_ring": "shared_shelf",
                "neighborhood_item_id": "paper_ruler",
                "loan_hours": 48,
            }],
        }, now=_at(11))
        ruler_id = borrow["step_results"][0]["object_id"]
        self.assertEqual(ruler_id, "nb_shared_shelf_paper_ruler")
        self.assertEqual(borrow["step_results"][0]["label_cn"], "钢边裁纸尺")
        # The capability is part of the borrowed row, not inferred from its name.
        self.assertEqual(self._raw(ruler_id)["measure_kinds"], ["fit_size_class"])

        # Carry it home and lay it on the desk.
        self._walk_to("home", _at(12), _at(22), carry=[ruler_id])
        placed = self._act({
            "intent_cn": "把借来的尺放到桌上",
            "steps": [{"op": "PLACE_OR_MOVE", "object_id": ruler_id,
                       "target_parent_id": "home_desk"}],
        }, now=_at(23))
        self.assertEqual(placed["status"], "applied")

        # The same half-finished piece from the divider story: a medium part and
        # a small-only host.  No second craft system is introduced.
        self._introduce(
            "box_narrow", "窄口旧木盒", "everyday", "home_desk", now=_at(24),
            assembly_role="host_frame", accepts_insert_size_classes=["small"],
        )
        self._introduce(
            "stock_blue", "整张厚卡纸", "paper", "home_desk", now=_at(24),
            paper_like=True, material_units=3,
        )
        split = self._act({
            "intent_cn": "裁一块隔板出来",
            "steps": [{
                "op": "SPLIT_MATERIAL",
                "object_id": "stock_blue",
                "take_units": 1,
                "output_object_id": "divider_half",
                "output_label_cn": "裁好的隔板",
                "assembly_role": "insert_part",
                "fit_size_class": "medium",
            }],
        }, now=_at(24))
        self.assertEqual(split["step_results"][0]["conserved_total_units"], 3)
        self._act({
            "intent_cn": "把剩下的卡纸挪到备餐台",
            "steps": [{"op": "PLACE_OR_MOVE", "object_id": "stock_blue",
                       "target_parent_id": "kitchen_counter"}],
        }, now=_at(25))

        # A real trial shows it is too big; the world, not the caller, says so.
        tried = self._act({
            "intent_cn": "试着把隔板装进窄口旧木盒",
            "steps": [{
                "op": "ASSEMBLE_OR_DETACH_PART", "mode": "assemble",
                "host_object_id": "box_narrow", "part_object_id": "divider_half",
                "part_fits": True,
            }],
        }, now=_at(26))
        self.assertFalse(tried["step_results"][0]["fitted"])
        self.assertEqual(tried["step_results"][0]["fit_status"], "oversized_unfitted")
        divider_before = self._obj("divider_half", now=_at(26))
        self.assertEqual(divider_before["fit_status"], "oversized_unfitted")
        self.assertIsNone(divider_before["assembled_into_id"])

        # The daily entry offers the honest check while the ruler is at hand.
        candidate = self._candidate("MATTER_PART_SIZE_CHECKABLE", now=_at(26))
        self.assertEqual(candidate["target_ref"], "v08_matter:craft_measure:divider_half")
        steps = candidate["open_act_payload"]["steps"]
        self.assertEqual([s["op"] for s in steps], ["CHECK_PART_FIT"])
        self.assertEqual(steps[0]["helper_object_id"], ruler_id)
        self.assertFalse(self._has_basis("MATTER_PART_OVERSIZED_UNFITTED", now=_at(26)),
                         "without any patch material there is no real trim to offer")

        # Choosing the check returns a sourced verdict and changes no matter.
        object_ids_before = self._state_object_ids()
        checked = self._act(candidate["open_act_payload"], now=_at(27))
        step = checked["step_results"][0]
        self.assertTrue(step["measured"])
        self.assertEqual(step["fit_source"], "declared")
        self.assertFalse(step["declared_fit"])
        self.assertEqual(step["part_size_class"], "medium")
        self.assertEqual(step["host_accepts_insert_size_classes"], ["small"])
        self.assertEqual(step["helper_object_id"], ruler_id)
        self.assertEqual(step["helper_label_cn"], "钢边裁纸尺")
        divider_after = self._obj("divider_half", now=_at(27))
        self.assertEqual(divider_after["fit_status"], "oversized_unfitted")
        self.assertIsNone(divider_after["assembled_into_id"])
        self.assertEqual(divider_after["material_units"], 1)
        self.assertEqual(self._obj(ruler_id, now=_at(27))["parent_id"], "home_desk")
        self.assertEqual(self._state_object_ids(), object_ids_before,
                         "a check never conjures a copy or a product")

        # She may simply set it down: the next day it is the very same piece.
        tomorrow = self._obj("divider_half", now=NEXT_DAY)
        self.assertEqual(tomorrow["object_id"], "divider_half")
        self.assertEqual(tomorrow["fit_size_class"], "medium")
        self.assertEqual(tomorrow["material_units"], 1)
        self.assertEqual(tomorrow["fit_status"], "oversized_unfitted")
        self.assertIsNone(tomorrow["assembled_into_id"])
        self.assertEqual(self._obj("box_narrow", now=NEXT_DAY)["assembled_parts_ids"], [])

        # A tool left elsewhere is not a tool at hand.
        self._act({
            "intent_cn": "先把尺挪到餐桌那边",
            "steps": [{"op": "PLACE_OR_MOVE", "object_id": ruler_id,
                       "target_parent_id": "dining_table"}],
        }, now=_at(28))
        with self.assertRaises(engine.V08MatterError) as ctx:
            self._act({
                "intent_cn": "隔着餐桌量桌上的隔板",
                "steps": [{
                    "op": "CHECK_PART_FIT",
                    "part_object_id": "divider_half",
                    "host_object_id": "box_narrow",
                    "helper_object_id": ruler_id,
                }],
            }, now=_at(29))
        self.assertEqual(ctx.exception.reason_code, "TOOL_NOT_AT_HAND")
        self.assertEqual(ctx.exception.status_code, 409)
        self._act({
            "intent_cn": "把尺拿回桌上",
            "steps": [{"op": "PLACE_OR_MOVE", "object_id": ruler_id,
                       "target_parent_id": "home_desk"}],
        }, now=_at(30))

        # Really hand it back at the corner: one loan ledger, no copy.
        self._walk_to("street_corner", _at(31), _at(41), carry=[ruler_id])
        returned = self._act({
            "intent_cn": "把借来的尺还回共享架",
            "steps": [{"op": "RETURN_BORROWED_ITEM", "object_id": ruler_id}],
        }, now=_at(42))
        back = returned["step_results"][0]
        self.assertEqual(back["loan_status"], "returned_received")
        self.assertTrue(back["returned_out"])
        self.assertEqual(back["handover_place_id"], "street_corner")
        self.assertFalse(self._raw(ruler_id)["returned_out"] is False)
        self.assertNotIn(ruler_id, {row["object_id"] for row in self._objects(now=_at(42))})
        shelf = engine._neighborhood().project_v04_neighborhood(
            self.root, has_subject_capability=True, now_iso=_at(42)
        )["data"]["public_life"]["shared_shelf"]
        self.assertEqual(shelf["items_by_id"]["paper_ruler"]["status"], "on_shelf")
        # The mirror row is one fact, not a second physical copy.
        mirrors = [
            oid for oid, obj in engine._read_state_zero_write(self.root)["matter_objects"].items()
            if obj.get("loan_meta", {}).get("neighborhood_item_id") == "paper_ruler"
        ]
        self.assertEqual(mirrors, [ruler_id])

        # Back home, the returned ruler is no longer physically here: the same id
        # is refused even though she is standing beside the half-finished piece.
        self._walk_to("home", _at(44), _at(54))
        with self.assertRaises(engine.V08MatterError) as ctx:
            self._act({
                "intent_cn": "拿已还回去的尺再量一次",
                "steps": [{
                    "op": "CHECK_PART_FIT",
                    "part_object_id": "divider_half",
                    "host_object_id": "box_narrow",
                    "helper_object_id": ruler_id,
                }],
            }, now=_at(55))
        self.assertEqual(ctx.exception.reason_code, "OBJECT_NOT_FOUND")

        # No measuring tool at hand: the ordinary refit path is untouched, so a
        # life without a ruler does not stop -- it just cannot claim a check.
        self.assertFalse(self._has_basis("MATTER_PART_SIZE_CHECKABLE", now=_at(55)))

        # Another tool with the same declared capability substitutes.
        self._introduce(
            "folding_rule", "黄铜折尺", "tool", "home_desk", now=_at(55),
            measure_kinds=["fit_size_class"],
        )
        substitutes = self._candidate("MATTER_PART_SIZE_CHECKABLE", now=_at(55))
        step = substitutes["open_act_payload"]["steps"][0]
        self.assertNotEqual(step["helper_object_id"], ruler_id)
        self.assertEqual(step["helper_object_id"], "folding_rule")
        checked_again = self._act(substitutes["open_act_payload"], now=_at(56))
        again = checked_again["step_results"][0]
        self.assertTrue(again["measured"])
        self.assertFalse(again["declared_fit"])
        self.assertEqual(again["helper_label_cn"], "黄铜折尺")

        # Put the substitute aside; now the real trim is the only honest change.
        self._act({
            "intent_cn": "把折尺先放到餐桌那边",
            "steps": [{"op": "PLACE_OR_MOVE", "object_id": "folding_rule",
                       "target_parent_id": "dining_table"}],
        }, now=_at(57))
        self._introduce(
            "patch_blue", "蓝卡纸边角", "paper", "home_desk", now=_at(57),
            paper_like=True, material_units=2,
        )
        refit = self._candidate("MATTER_PART_OVERSIZED_UNFITTED", now=_at(58))
        self.assertEqual(refit["target_ref"], "v08_matter:craft_refit:divider_half")
        self.assertEqual([s["op"] for s in refit["open_act_payload"]["steps"]],
                         ["PATCH_OR_REPAIR", "ASSEMBLE_OR_DETACH_PART"])

        object_ids_before = self._state_object_ids()
        payload = {**refit["open_act_payload"], "operation_key": "borrow-tool-trim"}
        continued = self._act(payload, now=_at(59))
        trim_step, fit_step = continued["step_results"]
        self.assertTrue(trim_step["fit_trimmed"])
        self.assertEqual(trim_step["fit_size_class_before"], "medium")
        self.assertEqual(trim_step["fit_size_class_after"], "small")
        self.assertTrue(fit_step["fitted"])
        divider = self._obj("divider_half", now=_at(59))
        self.assertEqual(divider["object_id"], "divider_half")
        self.assertEqual(divider["fit_size_class"], "small")
        self.assertEqual(divider["fit_status"], "fitted")
        self.assertEqual(divider["assembled_into_id"], "box_narrow")
        self.assertEqual(self._obj("box_narrow", now=_at(59))["assembled_parts_ids"],
                         ["divider_half"])
        self.assertEqual(self._obj("patch_blue", now=_at(59))["material_units"], 1)
        self.assertEqual(self._state_object_ids(), object_ids_before)
        stock = self._obj("stock_blue", now=_at(59))
        self.assertEqual(stock["material_units"] + divider["material_units"], 3)

        replay = self._act(payload, now=_at(60))
        self.assertTrue(replay["already_applied"])
        self.assertEqual(self._obj("patch_blue", now=_at(60))["material_units"], 1)
        self.assertEqual(self._state_object_ids(), object_ids_before)

    # ------------------------------------------------------------------
    # 2. an undeclared pair is never measured by guesswork
    # ------------------------------------------------------------------

    def test_check_does_not_invent_a_size_for_undeclared_pair(self) -> None:
        # Keep everything off the authored desk; this test only exercises the
        # check's declaration boundary, not the daily scan.
        self._introduce(
            "rule_plain", "无刻度木条", "tool", "home_staging_corner",
            measure_kinds=["fit_size_class"],
        )
        self._introduce(
            "box_plain", "没写尺寸的旧盒", "everyday", "home_staging_corner",
            assembly_role="host_frame",
        )
        self._introduce(
            "part_plain", "没写尺寸的木片", "everyday", "home_staging_corner",
            assembly_role="insert_part",
        )
        object_ids_before = self._state_object_ids()
        checked = self._act({
            "intent_cn": "用木条对着没写尺寸的盒和木片比一比",
            "steps": [{
                "op": "CHECK_PART_FIT",
                "part_object_id": "part_plain",
                "host_object_id": "box_plain",
                "helper_object_id": "rule_plain",
            }],
        })
        step = checked["step_results"][0]
        self.assertFalse(step["measured"])
        self.assertEqual(step["fit_source"], "undeclared")
        self.assertIsNone(step["declared_fit"])
        self.assertEqual(self._state_object_ids(), object_ids_before)
        self.assertEqual(self._obj("part_plain")["fit_status"], "none")

        # A borrowed-looking tool without the declared capability is not a ruler.
        self._introduce(
            "clip_plain", "木夹子", "tool", "home_staging_corner",
        )
        with self.assertRaises(engine.V08MatterError) as ctx:
            self._act({
                "intent_cn": "拿木夹子当量具用",
                "steps": [{
                    "op": "CHECK_PART_FIT",
                    "part_object_id": "part_plain",
                    "host_object_id": "box_plain",
                    "helper_object_id": "clip_plain",
                }],
            })
        self.assertEqual(ctx.exception.reason_code, "TOOL_NOT_AT_HAND")


if __name__ == "__main__":
    unittest.main(verbosity=2)
