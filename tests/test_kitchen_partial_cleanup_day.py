#!/usr/bin/env python3
"""Ch.13 §三 晚餐 -> 当晚只收拾一部分 -> 第二天接着收拾（同一实例的跨天生活段）。

被测链路只在**一个权威**里走完：v03 厨房 owner（``cooked_dishes`` + ``sink``）。
测试从不往状态里塞脏碗，每一步都是真实产品动作：

1. 【主体选择】真实下厨 + 真实煮茶 -> 世界结算出两件有自己 ``dish_id`` 的餐具；
2. 【主体选择】真的把两份各吃掉（最后一份时世界把它们端进水槽，``dish_sent_to_sink``）；
3. 【主体选择】只洗其中一件（``wash_dishes`` 带 ``dish_ids``）-> 世界只清那一件；
4. 【主体选择】当晚不再动手（拒绝/暂缓）-> 世界绝不替她洗，隔夜状态原样留着；
5. 【主体选择】第二天重放昨天那次洗碗 -> 世界回 ``409 DISHES_NOT_IN_SINK``，同批剩余不动；
6. 【主体选择】第二天接着洗剩下那件 -> 水槽清空，两件都留下 ``dish_washed``。

同时申明：洗餐具不写摄入（``recorded_as_intake=False`` / ``energy_mJ=0``）、不动饥饿口渴、
不凭空生成没用过的脏碗。水槽满 3 件的原容量规则照旧生效，洗掉一件就只解开一件的量。

刻意没有跨过去的边界：v08_universal_matter 的物件/台面清洗（``CLEAN_SURFACE_OR_VESSEL``
对着 ``kitchen_sink`` matter object）是另一套物件权威，v03 水槽里的 ``dish_id`` 我没有映射
到它上面；手机共享架适配、v04 街区、局部座面与世界天气、既有借还回归均未触碰。
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from components.phone import somatic_comfort_view, v03_embodied_social_view  # noqa: E402


def _seed_lived_needs(day_root: Path, *, hunger: float = 0.78, thirst: float = 0.66) -> Path:
    """Real body needs file so "washing dishes is not eating" can be checked by number."""

    bln = somatic_comfort_view._load_bln_module()
    ln_path = somatic_comfort_view._lived_needs_file_path(day_root)
    ln_path.parent.mkdir(parents=True, exist_ok=True)
    init_state = bln.initial_state(bln.build_profile(hunger=hunger, thirst=thirst, toilet=0.18))
    ln_path.write_text(json.dumps(init_state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return ln_path


class TestKitchenPartialCleanupAcrossDay(unittest.TestCase):
    """A real dinner she only half tidies, continued the next morning."""

    def setUp(self) -> None:
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:  # pragma: no cover - stdout may be a pipe without reconfigure
            pass

    # -- helpers ---------------------------------------------------------
    def _act(self, root: Path, payload: dict, *, at: str, actor: str = "subject"):
        return v03_embodied_social_view.mutate_v03_embodied_social_view(
            root, payload, actor_side=actor, now_iso=at
        )

    def _read(self, root: Path, *, at: str):
        code, body = v03_embodied_social_view.read_v03_embodied_social_view(
            root, has_subject_capability=True, now_iso=at
        )
        self.assertEqual(code, 200)
        return body["data"]["kitchen"]

    def _sink(self, kitchen: dict) -> dict:
        return kitchen["zones"]["sink"]

    def _echo(self, tag: str, payload: dict) -> None:
        print(f"[{tag}] " + json.dumps(payload, ensure_ascii=False, sort_keys=True))

    def _hunger(self, ln_path: Path) -> float:
        return json.loads(ln_path.read_text(encoding="utf-8"))["levels"]["hunger"]

    # -- the segment -----------------------------------------------------
    def test_dinner_partial_cleanup_then_next_day_continuation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ln_path = _seed_lived_needs(root)

            # === 第一天 19:05 备料：真实补货（不是预置脏碗） ===
            code, _ = self._act(
                root,
                {
                    "action": "restock_pantry",
                    "items": [
                        {"ingredient_id": "dried_noodles", "units_added": 6},
                        {"ingredient_id": "seasonal_produce", "units_added": 6},
                        {"ingredient_id": "tea_leaves", "units_added": 6},
                    ],
                },
                at="2026-05-12T19:05:00+08:00",
            )
            self.assertEqual(code, 200)

            # === 【主体选择】做饭 + 煮茶：两件要收拾的东西，各有身份 ===
            code, body = self._act(
                root,
                {
                    "action": "cook_or_brew",
                    "title": "番茄乌冬",
                    "serving_kind": "meal",
                    "ingredients_used": [
                        {"ingredient_id": "dried_noodles", "units_used": 1},
                        {"ingredient_id": "seasonal_produce", "units_used": 1},
                    ],
                    "portions": 1,
                },
                at="2026-05-12T19:12:00+08:00",
            )
            self.assertEqual(code, 200)
            bowl_id = body["result"]["dish"]["dish_id"]

            code, body = self._act(
                root,
                {
                    "action": "cook_or_brew",
                    "title": "麦茶",
                    "serving_kind": "drink",
                    "ingredients_used": [{"ingredient_id": "tea_leaves", "units_used": 1}],
                    "portions": 1,
                },
                at="2026-05-12T19:18:00+08:00",
            )
            self.assertEqual(code, 200)
            mug_id = body["result"]["dish"]["dish_id"]
            self.assertNotEqual(bowl_id, mug_id)

            # 刚做完还没吃：两件都还在备餐台，水槽是空的（不凭空生成脏碗）
            kitchen = self._read(root, at="2026-05-12T19:25:00+08:00")
            self.assertEqual(self._sink(kitchen)["dirty_dishes"], 0)
            self.assertEqual(self._sink(kitchen)["dirty_items"], [])
            self._echo(
                "世界结算|下厨后",
                {
                    "bowl_id": bowl_id,
                    "mug_id": mug_id,
                    "sink_dirty": self._sink(kitchen)["dirty_dishes"],
                    "pending_note": kitchen["pending_cleanup"]["note_cn"],
                },
            )

            # === 【主体选择】真吃掉两份；世界在最后一份时把它们端进水槽 ===
            for dish_id, at in (
                (bowl_id, "2026-05-12T19:32:00+08:00"),
                (mug_id, "2026-05-12T19:48:00+08:00"),
            ):
                code, body = self._act(
                    root, {"action": "consume_dish", "dish_id": dish_id}, at=at
                )
                self.assertEqual(code, 200)
                receipt = body["result"]["consumption_receipt"]
                self.assertTrue(receipt["recorded_as_intake"])
                self.assertEqual(receipt["portions_remaining_after"], 0)

            kitchen = self._read(root, at="2026-05-12T20:00:00+08:00")
            sink = self._sink(kitchen)
            self.assertEqual(sink["dirty_dishes"], 2)
            self.assertEqual(sink["dirty_items"], [bowl_id, mug_id])
            self.assertFalse(sink["blocks_new_plating"])
            eaten_hunger = self._hunger(ln_path)
            self.assertLess(eaten_hunger, 0.78)
            dishes = {d["dish_id"]: d for d in kitchen["cooked_dishes"]}
            for did in (bowl_id, mug_id):
                self.assertTrue(dishes[did]["dish_sent_to_sink"])
                self.assertEqual(dishes[did]["status"], "empty")
                self.assertFalse(bool(dishes[did].get("dish_washed")))
            self.assertEqual(len(kitchen["consumption_receipts"]), 2)
            self.assertEqual(len(kitchen["wash_receipts"]), 0)
            self._echo(
                "世界结算|晚饭后",
                {
                    "sink_dirty": sink["dirty_dishes"],
                    "sink_ids": sink["dirty_items"],
                    "pending_note": kitchen["pending_cleanup"]["note_cn"],
                    "consumption_receipts": len(kitchen["consumption_receipts"]),
                    "wash_receipts": len(kitchen["wash_receipts"]),
                },
            )

            # === 【主体选择】只洗一只碗；世界只结算那一只 ===
            pantry_before = {
                k: v["units"] for k, v in kitchen["pantry_by_id"].items()
            }
            code, body = self._act(
                root,
                {"action": "wash_dishes", "dish_ids": [bowl_id]},
                at="2026-05-12T20:05:00+08:00",
            )
            self.assertEqual(code, 200)
            result = body["result"]
            self.assertEqual(result["washed_count"], 1)
            self.assertEqual(result["washed_dish_ids"], [bowl_id])
            self.assertEqual(result["dirty_dishes_after"], 1)
            self.assertEqual(result["remaining_dish_ids"], [mug_id])
            self.assertEqual(result["skipped_dish_ids"], [])
            wash_receipt = result["wash_receipt"]
            # 收进水槽 != 洗完：回执只认水槽里那件，且绝不冒充进食
            self.assertIn(bowl_id, wash_receipt["washed_dish_ids"])
            self.assertFalse(wash_receipt["recorded_as_intake"])
            self.assertEqual(wash_receipt["energy_mJ"], 0)
            self.assertFalse(wash_receipt["creates_food"])

            kitchen = self._read(root, at="2026-05-12T20:06:00+08:00")
            sink = self._sink(kitchen)
            self.assertEqual(sink["dirty_dishes"], 1)
            self.assertEqual(sink["dirty_items"], [mug_id])
            self.assertEqual(kitchen["pending_cleanup"]["dirty_dish_ids"], [mug_id])
            pending = kitchen["pending_cleanup"]
            self.assertIn("麦茶", pending["note_cn"])
            self.assertNotIn("番茄乌冬", pending["note_cn"])
            self.assertEqual(pending["already_washed_dish_ids"], [bowl_id])
            self.assertTrue(pending["deferral_allowed"])
            self.assertFalse(pending["auto_failure_score"])
            self.assertFalse(pending["hunger_penalty"])
            dishes = {d["dish_id"]: d for d in kitchen["cooked_dishes"]}
            self.assertTrue(dishes[bowl_id]["dish_washed"])
            self.assertFalse(bool(dishes[mug_id].get("dish_washed")))
            # 洗碗不生成进食、不动库存、不多出餐具
            self.assertEqual(len(kitchen["consumption_receipts"]), 2)
            self.assertEqual(len(kitchen["discard_receipts"]), 0)
            self.assertEqual(len(kitchen["cooked_dishes"]), 2)
            self.assertEqual(
                {k: v["units"] for k, v in kitchen["pantry_by_id"].items()}, pantry_before
            )
            self.assertEqual(self._hunger(ln_path), eaten_hunger)
            self._echo(
                "世界结算|只洗一只后",
                {
                    "washed": result["washed_dish_ids"],
                    "sink_dirty": sink["dirty_dishes"],
                    "sink_ids": sink["dirty_items"],
                    "pending_note": pending["note_cn"],
                    "hunger": self._hunger(ln_path),
                },
            )

            # === 【主体选择】当晚不再动手：世界不替她洗，隔夜原样 ===
            kitchen_late = self._read(root, at="2026-05-12T23:40:00+08:00")
            self.assertEqual(self._sink(kitchen_late)["dirty_dishes"], 1)
            self.assertEqual(self._sink(kitchen_late)["dirty_items"], [mug_id])
            self.assertEqual(len(kitchen_late["wash_receipts"]), 1)

            # === 跨天：直接读盘重建（新的一天，进程/日期边界） ===
            kitchen_next = self._read(root, at="2026-05-13T07:20:00+08:00")
            sink_next = self._sink(kitchen_next)
            self.assertEqual(sink_next["dirty_dishes"], 1)
            self.assertEqual(sink_next["dirty_items"], [mug_id])
            self.assertIn("麦茶", kitchen_next["pending_cleanup"]["note_cn"])
            self.assertNotIn("番茄乌冬", kitchen_next["pending_cleanup"]["note_cn"])
            dishes = {d["dish_id"]: d for d in kitchen_next["cooked_dishes"]}
            self.assertTrue(dishes[bowl_id]["dish_washed"])
            self.assertFalse(bool(dishes[mug_id].get("dish_washed")))
            self._echo(
                "世界结算|第二天早上读盘",
                {
                    "sink_dirty": sink_next["dirty_dishes"],
                    "sink_ids": sink_next["dirty_items"],
                    "pending_note": kitchen_next["pending_cleanup"]["note_cn"],
                    "washed_ids": kitchen_next["pending_cleanup"]["already_washed_dish_ids"],
                },
            )

            # === 【主体选择】重放昨晚那次洗碗：不许清掉同批剩余 ===
            code, error = self._act(
                root,
                {"action": "wash_dishes", "dish_ids": [bowl_id]},
                at="2026-05-13T07:24:00+08:00",
            )
            self.assertEqual(code, 409)
            self.assertEqual(error["reason_code"], "DISHES_NOT_IN_SINK")
            kitchen = self._read(root, at="2026-05-13T07:25:00+08:00")
            self.assertEqual(self._sink(kitchen)["dirty_dishes"], 1)
            self.assertEqual(self._sink(kitchen)["dirty_items"], [mug_id])
            self.assertEqual(len(kitchen["wash_receipts"]), 1)
            self._echo("世界结算|重放被拒", {"error": error["reason_code"], "sink_ids": [mug_id]})

            # === 【主体选择】第二天做饭：一只碗不构成惩罚，也不锁住厨房 ===
            code, body = self._act(
                root,
                {
                    "action": "cook_or_brew",
                    "title": "清汤热面",
                    "serving_kind": "meal",
                    "ingredients_used": [
                        {"ingredient_id": "dried_noodles", "units_used": 1},
                        {"ingredient_id": "seasonal_produce", "units_used": 1},
                    ],
                    "portions": 1,
                },
                at="2026-05-13T07:30:00+08:00",
            )
            self.assertEqual(code, 200)
            noodle_id = body["result"]["dish"]["dish_id"]

            # === 【主体选择】接着把昨天剩下的那件洗完 ===
            code, body = self._act(
                root,
                {"action": "wash_dishes", "dish_ids": [mug_id]},
                at="2026-05-13T07:36:00+08:00",
            )
            self.assertEqual(code, 200)
            self.assertEqual(body["result"]["washed_dish_ids"], [mug_id])
            self.assertEqual(body["result"]["dirty_dishes_after"], 0)
            kitchen = self._read(root, at="2026-05-13T07:37:00+08:00")
            self.assertEqual(self._sink(kitchen)["dirty_dishes"], 0)
            self.assertEqual(kitchen["pending_cleanup"]["note_cn"], "水槽是空的，没有留着没洗的餐具")
            dishes = {d["dish_id"]: d for d in kitchen["cooked_dishes"]}
            self.assertTrue(dishes[bowl_id]["dish_washed"])
            self.assertTrue(dishes[mug_id]["dish_washed"])
            self.assertFalse(bool(dishes[noodle_id].get("dish_washed")))
            self._echo(
                "世界结算|延续洗完",
                {
                    "sink_dirty": 0,
                    "pending_note": kitchen["pending_cleanup"]["note_cn"],
                    "warm_dish_still_plated": noodle_id,
                },
            )

            # === 原水槽容量规则照旧：一批 3 件 → 挡；只洗 1 件 → 只解开 1 件 ===
            batch_ids: list[str] = []
            for idx, cook_at, eat_at in (
                (0, "2026-05-13T07:40:00+08:00", "2026-05-13T07:40:30+08:00"),
                (1, "2026-05-13T07:44:00+08:00", "2026-05-13T07:44:30+08:00"),
            ):
                code, body = self._act(
                    root,
                    {
                        "action": "cook_or_brew",
                        "title": f"煎蛋小碟{idx}",
                        "serving_kind": "meal",
                        "ingredients_used": [{"ingredient_id": "seasonal_produce", "units_used": 1}],
                        "portions": 1,
                    },
                    at=cook_at,
                )
                self.assertEqual(code, 200)
                did = body["result"]["dish"]["dish_id"]
                code, body = self._act(
                    root, {"action": "consume_dish", "dish_id": did}, at=eat_at
                )
                self.assertEqual(code, 200)
                batch_ids.append(did)
            # 加上早上那碗面共 3 件
            code, body = self._act(
                root,
                {"action": "consume_dish", "dish_id": noodle_id},
                at="2026-05-13T07:48:00+08:00",
            )
            self.assertEqual(code, 200)
            batch_ids.append(noodle_id)
            kitchen = self._read(root, at="2026-05-13T07:49:00+08:00")
            self.assertEqual(self._sink(kitchen)["dirty_dishes"], 3)
            self.assertTrue(kitchen["pending_cleanup"]["blocks_new_plating"])

            code, error = self._act(
                root,
                {
                    "action": "cook_or_brew",
                    "title": "第四盘",
                    "serving_kind": "meal",
                    "ingredients_used": [{"ingredient_id": "seasonal_produce", "units_used": 1}],
                    "portions": 1,
                },
                at="2026-05-13T07:50:00+08:00",
            )
            self.assertEqual(code, 409)
            self.assertEqual(error["reason_code"], "SINK_DIRTY_DISHES_FULL")

            # 一批里只洗一件（按数量），剩下的还在水槽里，容量也只回到 2
            code, body = self._act(
                root, {"action": "wash_dishes", "count": 1}, at="2026-05-13T07:52:00+08:00"
            )
            self.assertEqual(code, 200)
            self.assertEqual(body["result"]["washed_count"], 1)
            self.assertEqual(body["result"]["dirty_dishes_after"], 2)
            self.assertEqual(body["result"]["remaining_dish_ids"], batch_ids[1:])
            kitchen = self._read(root, at="2026-05-13T07:53:00+08:00")
            self.assertEqual(self._sink(kitchen)["dirty_items"], batch_ids[1:])
            self.assertFalse(kitchen["pending_cleanup"]["blocks_new_plating"])
            self.assertIn(batch_ids[0], kitchen["pending_cleanup"]["already_washed_dish_ids"])
            self._echo(
                "世界结算|一批只洗一件",
                {
                    "washed": body["result"]["washed_dish_ids"],
                    "remaining": body["result"]["remaining_dish_ids"],
                    "blocks_new_plating": kitchen["pending_cleanup"]["blocks_new_plating"],
                },
            )

            # 最后把剩下的收干净（无参数＝原来的整槽洗完，向后兼容）
            code, body = self._act(
                root, {"action": "wash_dishes"}, at="2026-05-13T07:55:00+08:00"
            )
            self.assertEqual(code, 200)
            self.assertEqual(body["result"]["dirty_dishes_after"], 0)
            kitchen = self._read(root, at="2026-05-13T07:56:00+08:00")
            self.assertEqual(self._sink(kitchen)["dirty_dishes"], 0)
            self.assertEqual(self._sink(kitchen)["dirty_items"], [])
            # 洗了这么久，一次摄入都没有多出来
            self.assertEqual(len(kitchen["consumption_receipts"]), 5)
            self.assertEqual(len(kitchen["wash_receipts"]), 4)
            self._echo(
                "世界结算|收尾",
                {
                    "consumption_receipts": len(kitchen["consumption_receipts"]),
                    "wash_receipts": len(kitchen["wash_receipts"]),
                    "sink_dirty": 0,
                },
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
