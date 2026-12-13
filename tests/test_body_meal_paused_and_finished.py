#!/usr/bin/env python3
"""0.3 Ch.13/33 — 一份饭可以分两次吃完，吃完的份数才解饿。

同一顿饭（同一 ``object_id`` 的真实食物）可以有不止一份：她先吃一份，把剩下的
放下、去忙别的；回来时普通日常候选仍然指向这同一份饭，她再吃剩下的那一份才算
吃完。整个过程只有真实的 ``CONSUME_PORTION`` / ``USE_OBJECT(consume)`` 回执会
改变 Body 的 ``hunger``；剩量（``portions_left``）、当前饥饿和同一动作的身份
（``operation_key`` / ``body_receipt_id``）始终对得上：

* 只是把饭端上桌、换位置、看一眼（照相/看菜单/收到邀约）都不算摄入，份数与
  Body 一分为不动；
* 吃一份只按这一份的声明效果扣一次饥饿，剩几份就还剩几份；
* 同一个决定/回执重放不会再次扣份数或再次解饿；
* 任何声明了分份且可食用的食物都走同一条路，不按名字特判。

本域只检查 v0.8 已有真实成品（``v08_universal_matter`` 的分份/摄入/回执）
与 ``body_lived_needs`` 的既有路径，不新增第二套饥饿或份数机制。

Run (WSL): ``python -B -m unittest tests.test_body_meal_paused_and_finished -v``.
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
for _entry in (
    str(ROOT),
    str(ROOT / "components"),
    str(ROOT / "components" / "life" / "scripts"),
    str(ROOT / "components" / "world" / "scripts"),
    str(ROOT / "components" / "phone"),
    str(ROOT / "tests"),
):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

import v02_v03_daily_loop_bridge as bridge  # noqa: E402
from components.world.scripts import body_lived_needs as bln  # noqa: E402
from components.world.scripts import v08_universal_matter as engine  # noqa: E402

T0 = "2026-12-10T12:00:00+08:00"
T_BUSY = "2026-12-10T12:20:00+08:00"
T_BACK = "2026-12-10T12:40:00+08:00"

MEAL_ID = "meal_noodles_01"
MEAL_LABEL = "番茄乌冬"
MEAL_CAP = "eat_noodles"
MEAL_REF = f"v08_matter:use:{MEAL_ID}:{MEAL_CAP}"
MAIN_RELIEF = 0.30

OTHER_ID = "meal_rice_01"
OTHER_LABEL = "剩下的米饭"
OTHER_CAP = "eat_rice"
OTHER_REF = f"v08_matter:use:{OTHER_ID}:{OTHER_CAP}"
OTHER_RELIEF = 0.15


def _body_runtime(*, hunger: float, at: str) -> dict[str, Any]:
    prof = bln.build_profile(
        hunger=hunger, thirst=0.20, toilet=0.10, body_id="body_meal_paused"
    )
    return {
        "profile": prof,
        "runtime": {
            "schema_version": "body.runtime.v2",
            "kind": "body_runtime_state",
            "runtime_version": "embodiment.runtime.v1",
            "body_id": "body_meal_paused",
            "version": 1,
            "valid_from": at,
            "last_advanced_at": at,
            "somatic": {
                "fatigue": 0.15,
                "activation": 0.50,
                "comfort": 0.70,
                "sensory_load": 0.10,
                "tension": 0.15,
                "warmth": 0.50,
            },
            "recovery": {
                "state": "inactive",
                "started_at": None,
                "last_advanced_at": None,
                "mode": None,
                "progress": 0.0,
                "trend": "stalled",
            },
            "signal_latch": {},
            "lived_needs": bln.initial_state(prof),
        },
    }


class _MealBase(unittest.TestCase):
    hunger: float = 0.90

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="body-meal-paused-")
        self.root = Path(self._tmp.name)
        self.day_root = self.root / "day"
        self.world_home = self.root / "world_home"
        self.body_dir = self.world_home / "data" / "body"
        self.day_root.mkdir(parents=True, exist_ok=True)
        self.world_home.mkdir(parents=True, exist_ok=True)
        self.body_dir.mkdir(parents=True, exist_ok=True)
        (self.day_root / "instance.json").write_text(
            json.dumps(
                {
                    "root": str(self.day_root),
                    "world_home": str(self.world_home),
                    "subject": "body_meal_paused_subject",
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        seeded = _body_runtime(hunger=self.hunger, at=T0)
        bln.save_profile(self.body_dir, seeded["profile"])
        (self.body_dir / "runtime.json").write_text(
            json.dumps(seeded["runtime"], ensure_ascii=False),
            encoding="utf-8",
        )

    def tearDown(self) -> None:
        self._tmp.cleanup()

    # -- real Body owner state ------------------------------------------------
    def levels(self) -> dict[str, float]:
        runtime = json.loads((self.body_dir / "runtime.json").read_text(encoding="utf-8"))
        return dict(runtime["lived_needs"]["levels"])

    def hunger_level(self) -> float:
        return float(self.levels()["hunger"])

    def relief_transitions(self) -> list[dict[str, Any]]:
        path = self.body_dir / "transitions.jsonl"
        if not path.is_file():
            return []
        rows: list[dict[str, Any]] = []
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict) and str(row.get("cause_class") or "") == "LIVED_NEED_RELIEF":
                rows.append(row)
        return rows

    # -- real matter introduction / daily scan --------------------------------
    def act(self, payload: dict, *, now: str = T0) -> dict:
        return engine.compose_open_act(self.day_root, payload, now_iso=now)

    def introduce_food(
        self,
        *,
        object_id: str,
        label: str,
        target: str = "dining_table",
        portions: int = 2,
        relief: float = MAIN_RELIEF,
        capability_id: str = MEAL_CAP,
        use_profile: bool = True,
        item_kind: str = "prepared_food",
        cook_state: str = "cooked",
    ) -> dict:
        step = {
            "op": "INTRODUCE_ITEM",
            "object_id": object_id,
            "label_cn": label,
            "item_kind": item_kind,
            "target_parent_id": target,
            "cook_state": cook_state,
            "portions": portions,
        }
        if use_profile:
            step["use_profile"] = {
                "capabilities": [
                    {
                        "capability_id": capability_id,
                        "kind": "consume",
                        "need_effects": {"hunger": relief},
                    }
                ]
            }
        return self.act({"intent_cn": f"把{label}放到手边", "steps": [step]})

    def collect(self, *, now: str = T0) -> dict:
        return bridge.collect_v02_v03_loop_candidates(self.day_root, now_iso=now)

    @staticmethod
    def descriptors(collected: dict) -> list[dict]:
        return [
            dict(desc)
            for desc in (collected.get("descriptors") or {}).values()
            if isinstance(desc, dict)
        ]

    def refs(self, collected: dict) -> list[str]:
        return [str(desc.get("source_ref") or "") for desc in self.descriptors(collected)]

    def descriptor(self, collected: dict, ref: str) -> dict:
        for desc in self.descriptors(collected):
            if str(desc.get("source_ref") or "") == ref:
                return desc
        raise AssertionError(f"missing candidate {ref!r} in {self.refs(collected)}")

    def event(self, collected: dict, *, decision_id: str, ref: str) -> dict:
        event = bridge.v02_v03_round_event_for_selected_candidate(
            collected, ref, decision_id=decision_id
        )
        self.assertIsInstance(event, dict, ref)
        return event

    def settle(self, event: dict, *, now: str = T0) -> dict:
        return bridge.settle_v02_v03_round_consequences(self.day_root, event, now_iso=now)

    def state(self) -> dict:
        return engine._read_state_zero_write(self.day_root)

    def food(self, object_id: str) -> dict:
        return dict(self.state()["matter_objects"][object_id])

    def pending(self) -> list:
        return list(self.state().get("pending_body_reliefs") or [])

    def assert_no_intake(self, *, portions: int) -> None:
        self.assertEqual(self.food(MEAL_ID)["portions_left"], portions)
        self.assertFalse(self.food(MEAL_ID).get("consumed"))
        self.assertAlmostEqual(self.hunger_level(), self.hunger, places=4)
        self.assertEqual(self.pending(), [])
        self.assertEqual(self.relief_transitions(), [])


class MealPausedAndFinishedTest(_MealBase):
    def test_01_an_offered_meal_is_not_eaten_for_her(self) -> None:
        self.introduce_food(object_id=MEAL_ID, label=MEAL_LABEL, portions=2)

        collected = self.collect()
        self.assertIn(MEAL_REF, self.refs(collected))
        desc = self.descriptor(collected, MEAL_REF)
        self.assertEqual(desc.get("availability_basis"), "MATTER_USE_PROFILE_CONSUME")
        self.assertEqual(
            desc["open_act_payload"]["steps"],
            [{"op": "USE_OBJECT", "object_id": MEAL_ID,
              "capability_id": MEAL_CAP, "portions": 1}],
        )

        # Merely being offered the meal is not eating: she may leave it.
        self.assert_no_intake(portions=2)
        # A second scan is still only an offer.
        again = self.collect(now=T_BUSY)
        self.assertIn(MEAL_REF, self.refs(again))
        self.assert_no_intake(portions=2)

    def test_02_eat_one_put_it_down_and_finish_only_the_rest(self) -> None:
        self.introduce_food(object_id=MEAL_ID, label=MEAL_LABEL, portions=2)

        first_event = self.event(
            self.collect(), decision_id="meal-eat-first-portion", ref=MEAL_REF
        )
        first = self.settle(first_event)
        self.assertEqual(first["status"], "APPLIED", first)
        self.assertEqual(first["details"]["v08_matter_body_sync"]["status"], "synced", first)
        step = first["details"]["v08_matter_act"]["step_results"][0]
        self.assertEqual(step["op"], "CONSUME_PORTION")
        self.assertEqual(step["portions_consumed"], 1)
        self.assertEqual(step["portions_left"], 1)
        self.assertTrue(step["counted_as_intake"])
        self.assertEqual(step["need_effects"], {"hunger": MAIN_RELIEF})
        first_receipt = step["body_receipt_id"]

        # One portion eaten: one portion gone, exactly one portion's relief.
        self.assertEqual(self.food(MEAL_ID)["portions_left"], 1)
        self.assertFalse(self.food(MEAL_ID).get("consumed"))
        self.assertAlmostEqual(self.hunger_level(), self.hunger - MAIN_RELIEF, places=4)
        transitions = self.relief_transitions()
        self.assertEqual(len(transitions), 1)
        self.assertEqual(transitions[0]["input_summary"]["receipt_id"], first_receipt)
        self.assertEqual(
            transitions[0]["input_summary"]["relief"][0]["amount"], MAIN_RELIEF
        )

        # Replaying the same decision must not eat a second portion.
        replay = self.settle(first_event)
        self.assertTrue(replay.get("already_applied"), replay)
        self.assertEqual(self.food(MEAL_ID)["portions_left"], 1)
        self.assertAlmostEqual(self.hunger_level(), self.hunger - MAIN_RELIEF, places=4)
        self.assertEqual(len(self.relief_transitions()), 1)

        # Put the rest down and go be busy: moving/serving it is not intake.
        self.act(
            {
                "intent_cn": "把剩下的半份先放到灶台边",
                "steps": [{"op": "PLACE_OR_MOVE", "object_id": MEAL_ID,
                           "target_parent_id": "kitchen_counter"}],
            },
            now=T_BUSY,
        )
        self.assertEqual(self.food(MEAL_ID)["portions_left"], 1)
        self.assertAlmostEqual(self.hunger_level(), self.hunger - MAIN_RELIEF, places=4)
        self.assertEqual(len(self.relief_transitions()), 1)
        self.assertEqual(self.pending(), [])

        # Back later: the same meal still has exactly its remaining portion on
        # offer; the current hunger is still the one-portion result.
        back = self.collect(now=T_BACK)
        self.assertIn(MEAL_REF, self.refs(back))
        self.assertEqual(self.food(MEAL_ID)["portions_left"], 1)

        second_event = self.event(
            back, decision_id="meal-finish-the-rest", ref=MEAL_REF
        )
        second = self.settle(second_event, now=T_BACK)
        self.assertEqual(second["status"], "APPLIED", second)
        second_step = second["details"]["v08_matter_act"]["step_results"][0]
        self.assertEqual(second_step["portions_consumed"], 1)
        self.assertEqual(second_step["portions_left"], 0)
        self.assertTrue(second_step["consumed_fully"])
        self.assertNotEqual(second_step["body_receipt_id"], first_receipt)

        # Finished: nothing left, and the meal really took two portions' relief.
        self.assertTrue(self.food(MEAL_ID)["consumed"])
        self.assertEqual(self.food(MEAL_ID)["portions_left"], 0)
        self.assertAlmostEqual(
            self.hunger_level(), self.hunger - 2 * MAIN_RELIEF, places=4
        )
        self.assertEqual(len(self.relief_transitions()), 2)
        receipts = [
            row["input_summary"]["receipt_id"] for row in self.relief_transitions()
        ]
        self.assertEqual(len(set(receipts)), 2)
        self.assertEqual(set(receipts), {first_receipt, second_step["body_receipt_id"]})

        # The emptied meal is no longer an ordinary choice.
        self.assertNotIn(MEAL_REF, self.refs(self.collect(now=T_BACK)))


class MealNotIntakeTest(_MealBase):
    def test_03_serving_looking_menu_and_invitation_are_not_intake(self) -> None:
        self.introduce_food(
            object_id=MEAL_ID, label=MEAL_LABEL, target="kitchen_counter", portions=2
        )

        # 端上桌：真的把它放到餐桌，只是位置变了，不算吃。
        served = self.act(
            {
                "intent_cn": "把饭端上桌",
                "steps": [{"op": "PLACE_OR_MOVE", "object_id": MEAL_ID,
                           "target_parent_id": "dining_table"}],
            }
        )
        self.assertEqual(served["status"], "applied", served)
        self.assertEqual(self.food(MEAL_ID)["parent_id"], "dining_table")
        self.assert_no_intake(portions=2)

        # 照相/看见：看着这份饭，不改变份数或饥饿。
        observed = self.act(
            {
                "intent_cn": "给这顿饭拍张照",
                "steps": [{"op": "OBSERVE_OBJECT", "object_id": MEAL_ID}],
            }
        )
        self.assertEqual(observed["status"], "applied", observed)
        self.assertFalse(observed["step_results"][0].get("counted_as_intake", False))
        self.assert_no_intake(portions=2)

        # 看菜单：读一张真实的菜单，不是摄入。
        self.act(
            {
                "intent_cn": "把菜单放上桌",
                "steps": [{
                    "op": "INTRODUCE_ITEM",
                    "object_id": "menu_01",
                    "label_cn": "今日菜单",
                    "item_kind": "paper",
                    "target_parent_id": "dining_table",
                    "use_profile": {
                        "capabilities": [{
                            "capability_id": "read_menu",
                            "kind": "readable",
                            "pages": ["今日菜单：番茄乌冬、热茶、烤饭团"],
                        }]
                    },
                }],
            }
        )
        menu = self.act(
            {
                "intent_cn": "看一眼菜单",
                "steps": [{
                    "op": "USE_OBJECT", "object_id": "menu_01",
                    "capability_id": "read_menu",
                }],
            }
        )
        self.assertEqual(menu["status"], "applied", menu)
        self.assertIn("番茄乌冬", menu["step_results"][0]["page_content_cn"])
        self.assert_no_intake(portions=2)

        # 收到邀约：读一张真的邀请纸条，也不是摄入。
        self.act(
            {
                "intent_cn": "把邀请纸条放上桌",
                "steps": [{
                    "op": "INTRODUCE_ITEM",
                    "object_id": "invite_01",
                    "label_cn": "晚饭邀约",
                    "item_kind": "paper",
                    "target_parent_id": "dining_table",
                    "inscribed_text_cn": "今晚来家里一起吃吧。",
                }],
            }
        )
        invite = self.act(
            {
                "intent_cn": "读这张邀约",
                "steps": [{"op": "READ_INSCRIBED_NOTE", "object_id": "invite_01"}],
            }
        )
        self.assertEqual(invite["status"], "applied", invite)
        self.assertIn("今晚", invite["step_results"][0]["visible_text_cn"])
        self.assert_no_intake(portions=2)

        # 只有真的吃一份才改变份数与饥饿，证明上面的门不是全局失效。
        eaten = self.act(
            {
                "intent_cn": "真的吃一份",
                "steps": [{"op": "CONSUME_PORTION", "object_id": MEAL_ID, "portions": 1}],
            }
        )
        self.assertEqual(eaten["status"], "applied", eaten)
        self.assertEqual(self.food(MEAL_ID)["portions_left"], 1)
        self.assertAlmostEqual(self.hunger_level(), self.hunger - MAIN_RELIEF, places=4)
        self.assertEqual(len(self.relief_transitions()), 1)


class AlternativeMealTest(_MealBase):
    hunger = 0.95

    def test_04_any_declared_food_keeps_its_own_portions_and_effect(self) -> None:
        # A different declared food, no name special-casing: the engine reads
        # that row's own portions and its own need_effects, and eating it leaves
        # the other meal untouched.
        self.introduce_food(
            object_id=OTHER_ID, label=OTHER_LABEL, target="home_staging_corner",
            portions=2, relief=OTHER_RELIEF, capability_id=OTHER_CAP,
        )
        # The default home desk is full, so the ordinary scan always keeps one
        # tidy slot; the rice itself is still offered as its own choice.
        self.assertIn(OTHER_REF, self.refs(self.collect()))

        # Eat one portion of the rice: only its own row and only its effect.
        rice = self.settle(
            self.event(self.collect(), decision_id="rice-one-portion", ref=OTHER_REF)
        )
        self.assertEqual(rice["status"], "APPLIED", rice)
        self.assertEqual(self.food(OTHER_ID)["portions_left"], 1)
        self.assertAlmostEqual(self.hunger_level(), self.hunger - OTHER_RELIEF, places=4)

        # A second, differently declared food is introduced and eaten next:
        # only the noodle row changes, the half-eaten rice stays as it was.
        self.introduce_food(
            object_id=MEAL_ID, label=MEAL_LABEL, target="dining_table", portions=2,
            relief=MAIN_RELIEF,
        )
        self.assertIn(MEAL_REF, self.refs(self.collect(now=T_BUSY)))
        noodles = self.settle(
            self.event(
                self.collect(now=T_BUSY), decision_id="noodles-one-portion", ref=MEAL_REF
            ),
            now=T_BUSY,
        )
        self.assertEqual(noodles["status"], "APPLIED", noodles)
        self.assertEqual(self.food(MEAL_ID)["portions_left"], 1)
        self.assertEqual(self.food(OTHER_ID)["portions_left"], 1)
        self.assertAlmostEqual(
            self.hunger_level(), self.hunger - OTHER_RELIEF - MAIN_RELIEF, places=4
        )
        self.assertEqual(len(self.relief_transitions()), 2)


class RealCookedMealTest(_MealBase):
    def test_05_the_real_cooked_dish_is_finished_over_two_sittings(self) -> None:
        # The v08 real product: a raw ingredient cooked into a declared dish.
        self.act(
            {
                "intent_cn": "把番茄放进冰箱",
                "steps": [{
                    "op": "INTRODUCE_ITEM",
                    "object_id": "tomato_meal_01",
                    "label_cn": "番茄",
                    "item_kind": "ingredient",
                    "target_parent_id": "home_fridge",
                    "cook_state": "raw",
                    "portions": 1,
                    "shelf_life_hours": 48,
                }],
            }
        )
        cooked = self.settle(
            self.event(
                self.collect(), decision_id="meal-cook-real-dish", ref="v08_matter:cook"
            )
        )
        self.assertEqual(cooked["status"], "APPLIED", cooked)
        dishes = [
            obj for obj in self.state()["matter_objects"].values()
            if str(obj.get("item_kind")) == "prepared_food"
        ]
        self.assertEqual(len(dishes), 1)
        dish = dishes[0]
        dish_id = str(dish["object_id"])
        self.assertEqual(dish["portions_left"], 2)
        self.assertAlmostEqual(self.hunger_level(), self.hunger, places=4)

        eat_ref = f"v08_matter:eat:{dish_id}"
        first = self.settle(
            self.event(self.collect(), decision_id="meal-eat-cooked-1", ref=eat_ref)
        )
        self.assertEqual(first["status"], "APPLIED", first)
        first_step = first["details"]["v08_matter_act"]["step_results"][0]
        self.assertEqual(first_step["op"], "CONSUME_PORTION")
        self.assertTrue(first_step["counted_as_intake"])
        self.assertEqual(first_step["portions_left"], 1)
        self.assertAlmostEqual(
            self.hunger_level(), self.hunger - first_step["need_effects"]["hunger"], places=4
        )

        # Leave it and come back: the same cooked dish is still on offer.
        self.assertIn(eat_ref, self.refs(self.collect(now=T_BUSY)))
        second = self.settle(
            self.event(
                self.collect(now=T_BACK), decision_id="meal-eat-cooked-rest", ref=eat_ref
            ),
            now=T_BACK,
        )
        self.assertEqual(second["status"], "APPLIED", second)
        second_step = second["details"]["v08_matter_act"]["step_results"][0]
        self.assertEqual(second_step["portions_left"], 0)
        self.assertTrue(second_step["consumed_fully"])
        dish_after = self.state()["matter_objects"][dish_id]
        self.assertTrue(dish_after["consumed"])
        self.assertEqual(dish_after["portions_left"], 0)
        self.assertAlmostEqual(
            self.hunger_level(),
            self.hunger - first_step["need_effects"]["hunger"] - second_step["need_effects"]["hunger"],
            places=4,
        )
        self.assertEqual(len(self.relief_transitions()), 2)
        self.assertNotIn(eat_ref, self.refs(self.collect(now=T_BACK)))


if __name__ == "__main__":
    unittest.main()
