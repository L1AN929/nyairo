#!/usr/bin/env python3
"""Ch.13 §三 餐后残渣与跨天因果：水槽里剩下的那只碗，是一个真实的日常选择。

整条链路只有一个权威：v03 厨房 owner（``cooked_dishes`` + ``sink`` + ``wash_receipts``）。
测试从不往状态里塞脏碗，也不手写"待收拾"提示：

1. 真实做饭 + 真实吃掉 -> 世界在最后一份时把空餐具端进水槽（各有自己的 ``dish_id``）；
2. 真实日常候选收集（``collect_v02_v03_loop_candidates``）把水槽里**每件**没洗的餐具
   发成一个可选、可暂缓的机会：``v03_kitchen_cleanup:<dish_id>``；
3. 受控选择一件 -> 公开 round event（``WASH_PENDING_DISHES``，只带这一件的 ``dish_id``）
   -> 公开结算（``settle_v02_v03_round_consequences``）-> 同一个 owner 的 ``wash_dishes``
   只洗掉这一件；
4. 不选 / 出门了 / 已经洗过 -> 世界什么都不写，同批剩下的原样留着；
5. 跨天重建后同一只杯子还在、身份不变；期间混进新碗也不会被顺手洗掉；
6. 按数量（``count``）重试带同一个 ``operation_key`` 时拿回自己的回执，不会把
   ``count:1`` 重新解释成"下一只"；而两次内容相同、各自独立的自愿清洗仍是两次。

口径（如实注明）：没有真实模型参与，选择是脚本写死 ``decision_id`` 的受控选择，
执行与结算全走公开桥与 owner 动作，``llm_calls == 0``；时间只来自测试显式传入的
``now_iso``，不编造任何时长。没有跨进 v08_universal_matter 的物件清洗身份边界，
``v03 dish_id`` 没有被映射成 v08 物件 id。
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for _entry in (
    str(ROOT),
    str(ROOT / "components"),
    str(ROOT / "components" / "life" / "scripts"),
    str(ROOT / "components" / "world" / "scripts"),
    str(ROOT / "components" / "phone"),
):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

import v02_v03_daily_loop_bridge as bridge  # noqa: E402
from components.phone import v03_embodied_social_view  # noqa: E402
from components.world.scripts import v04_neighborhood_living as v04_engine  # noqa: E402

CLEANUP_PREFIX = "v03_kitchen_cleanup:"


class _DailyKitchenBase(unittest.TestCase):
    """同一个临时实例；所有写入都走公开产品动作。"""

    def setUp(self) -> None:
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:  # pragma: no cover - stdout may be a pipe without reconfigure
            pass
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    # -- public owner actions -------------------------------------------------
    def act(self, payload: dict, *, at: str):
        return v03_embodied_social_view.mutate_v03_embodied_social_view(
            self.root, payload, actor_side="subject", now_iso=at
        )

    def kitchen(self, *, at: str) -> dict:
        code, body = v03_embodied_social_view.read_v03_embodied_social_view(
            self.root, has_subject_capability=True, now_iso=at
        )
        self.assertEqual(code, 200)
        return body["data"]["kitchen"]

    def sink_ids(self, *, at: str) -> list[str]:
        return list(self.kitchen(at=at)["zones"]["sink"]["dirty_items"])

    def restock(self, *, at: str) -> None:
        code, body = self.act(
            {
                "action": "restock_pantry",
                "items": [
                    {"ingredient_id": "seasonal_produce", "units_added": 12},
                    {"ingredient_id": "tea_leaves", "units_added": 6},
                ],
            },
            at=at,
        )
        self.assertEqual(code, 200, body)

    def cook_and_eat(self, *, title: str, cook_at: str, eat_at: str, serving_kind: str = "meal") -> str:
        """真实下厨 + 真吃掉最后一份；世界把空餐具端进水槽，回它的 ``dish_id``。"""

        ingredient = "tea_leaves" if serving_kind == "drink" else "seasonal_produce"
        code, body = self.act(
            {
                "action": "cook_or_brew",
                "title": title,
                "serving_kind": serving_kind,
                "ingredients_used": [{"ingredient_id": ingredient, "units_used": 1}],
                "portions": 1,
            },
            at=cook_at,
        )
        self.assertEqual(code, 200, body)
        dish_id = body["result"]["dish"]["dish_id"]
        code, body = self.act({"action": "consume_dish", "dish_id": dish_id}, at=eat_at)
        self.assertEqual(code, 200, body)
        self.assertTrue(body["result"]["consumption_receipt"]["recorded_as_intake"])
        self.assertEqual(body["result"]["consumption_receipt"]["portions_remaining_after"], 0)
        return dish_id

    # -- daily loop ----------------------------------------------------------
    def collect(self, *, at: str) -> dict:
        return bridge.collect_v02_v03_loop_candidates(self.root, now_iso=at)

    def cleanup_candidates(self, collected: dict) -> dict[str, dict]:
        """``dish_id -> descriptor``，只取厨房收拾这一类机会。"""

        out: dict[str, dict] = {}
        for desc in (collected.get("descriptors") or {}).values():
            if not isinstance(desc, dict):
                continue
            if not str(desc.get("source_ref") or "").startswith(CLEANUP_PREFIX):
                continue
            out[str(desc.get("dish_id") or "")] = desc
        return out

    def event_for(self, collected: dict, source_ref: str, *, decision_id: str) -> dict:
        event = bridge.v02_v03_round_event_for_selected_candidate(
            collected, source_ref, decision_id=decision_id
        )
        self.assertIsInstance(event, dict, f"no executable event for {source_ref!r}")
        return event

    def settle(self, event: dict, *, at: str) -> dict:
        return bridge.settle_v02_v03_round_consequences(self.root, event, now_iso=at)

    # -- journey (真实行程状态，决定她是不是在家) -----------------------------
    def set_journey(self, *, state: str, place: str) -> None:
        doc = v04_engine.default_state()
        doc["journey"]["state"] = state
        doc["journey"]["current_place_id"] = place
        v04_engine.save_state_atomic(self.root, doc)


class TestDailyKitchenCleanupChoice(_DailyKitchenBase):
    def test_01_leftover_is_a_daily_choice_and_only_the_chosen_one_gets_washed(self) -> None:
        self.restock(at="2026-05-12T19:05:00+08:00")
        bowl = self.cook_and_eat(
            title="番茄乌冬", cook_at="2026-05-12T19:12:00+08:00", eat_at="2026-05-12T19:32:00+08:00"
        )
        mug = self.cook_and_eat(
            title="麦茶",
            cook_at="2026-05-12T19:18:00+08:00",
            eat_at="2026-05-12T19:48:00+08:00",
            serving_kind="drink",
        )
        self.assertNotEqual(bowl, mug)
        self.assertEqual(self.sink_ids(at="2026-05-12T20:00:00+08:00"), [bowl, mug])

        # === 真实日常候选：水槽里两件各是一个可选、可暂缓的机会 ===
        collected = self.collect(at="2026-05-12T20:00:00+08:00")
        cands = self.cleanup_candidates(collected)
        self.assertEqual(set(cands), {bowl, mug}, "每件没洗的餐具各有一个机会，身份不混")
        for dish_id, desc in cands.items():
            self.assertEqual(desc["dish_id"], dish_id)
            self.assertTrue(desc["optional"])
            self.assertTrue(desc["zero_debt"])
            self.assertTrue(desc["deferral_allowed"])
            self.assertFalse(desc["requires_outing"])
            self.assertFalse(desc["counts_as_intake"])
            self.assertEqual(desc["action_family"], "wash_pending_dish")
        bowl_desc = cands[bowl]
        self.assertIn("番茄乌冬", bowl_desc["title_hint"])
        self.assertIn("麦茶", cands[mug]["title_hint"])

        # === 受控选择：只选那一只面碗 ===
        event = self.event_for(collected, bowl_desc["source_ref"], decision_id="tidy-dinner-1")
        self.assertEqual(event["action_kind"], "WASH_PENDING_DISHES")
        self.assertEqual(event["dish_ids"], [bowl], "选择绑定当轮那一件的 identity")
        self.assertNotIn("count", event, "日常路径从不按数量洗，避免重放被解释成下一只")

        settled = self.settle(event, at="2026-05-12T20:05:00+08:00")
        self.assertEqual(settled["status"], "APPLIED", settled)
        self.assertIn("v03_embodied_social.kitchen.sink", settled["slices_updated"])
        cleanup = settled["details"]["v03_kitchen_cleanup"]
        self.assertEqual(cleanup["washed_dish_ids"], [bowl])
        self.assertEqual(cleanup["remaining_dish_ids"], [mug])
        self.assertEqual(cleanup["dirty_dishes_after"], 1)
        # 洗碗不是吃饭：没有摄入、没有热量、不生成食物
        self.assertFalse(cleanup["recorded_as_intake"])
        self.assertEqual(cleanup["energy_mJ"], 0)
        self.assertFalse(cleanup["creates_food"])
        self.assertEqual(settled["llm_calls"], 0)

        # === 做后：世界真洗了那一件，另一件原样留着 ===
        kitchen = self.kitchen(at="2026-05-12T20:06:00+08:00")
        self.assertEqual(kitchen["zones"]["sink"]["dirty_items"], [mug])
        self.assertEqual(kitchen["zones"]["sink"]["dirty_dishes"], 1)
        self.assertEqual(len(kitchen["wash_receipts"]), 1)
        self.assertEqual(len(kitchen["consumption_receipts"]), 2, "洗不产生进食回执")
        dishes = {d["dish_id"]: d for d in kitchen["cooked_dishes"]}
        self.assertTrue(dishes[bowl]["dish_washed"])
        self.assertFalse(bool(dishes[mug].get("dish_washed")))
        pending = kitchen["pending_cleanup"]
        self.assertEqual(pending["dirty_dish_ids"], [mug])
        self.assertIn("麦茶", pending["note_cn"])
        self.assertFalse(pending["blocks_new_plating"])

        # === 同一个 Decision 重放：拿回自己的回执，不再洗第二次 ===
        replay = self.settle(event, at="2026-05-12T20:07:00+08:00")
        self.assertTrue(replay.get("already_applied"), replay)
        kitchen = self.kitchen(at="2026-05-12T20:08:00+08:00")
        self.assertEqual(len(kitchen["wash_receipts"]), 1)
        self.assertEqual(kitchen["zones"]["sink"]["dirty_items"], [mug])

        # === 当晚不再动手：世界不替她洗；候选里只剩那一只杯子 ===
        late = self.collect(at="2026-05-12T23:40:00+08:00")
        late_cands = self.cleanup_candidates(late)
        self.assertEqual(set(late_cands), {mug}, "洗掉的那件不再被提议")
        self.assertEqual(self.sink_ids(at="2026-05-12T23:41:00+08:00"), [mug])
        self.assertEqual(len(self.kitchen(at="2026-05-12T23:41:00+08:00")["wash_receipts"]), 1)

    def test_02_no_choice_out_of_home_and_already_washed_never_wash(self) -> None:
        self.restock(at="2026-05-12T19:05:00+08:00")
        bowl = self.cook_and_eat(
            title="清汤热面", cook_at="2026-05-12T19:12:00+08:00", eat_at="2026-05-12T19:32:00+08:00"
        )
        mug = self.cook_and_eat(
            title="麦茶",
            cook_at="2026-05-12T19:18:00+08:00",
            eat_at="2026-05-12T19:48:00+08:00",
            serving_kind="drink",
        )
        collected = self.collect(at="2026-05-12T20:00:00+08:00")
        cands = self.cleanup_candidates(collected)
        self.assertEqual(set(cands), {bowl, mug})

        # 不选：只收集不结算，水槽原样
        self.assertEqual(self.sink_ids(at="2026-05-12T20:30:00+08:00"), [bowl, mug])
        self.assertEqual(len(self.kitchen(at="2026-05-12T20:30:00+08:00")["wash_receipts"]), 0)

        # 选好了却出门了：不远程洗家里的碗，且什么都不写
        mug_event = self.event_for(collected, cands[mug]["source_ref"], decision_id="tidy-mug-1")
        self.set_journey(state="in_transit", place="")
        away_collected = self.collect(at="2026-05-12T20:40:00+08:00")
        self.assertEqual(self.cleanup_candidates(away_collected), {}, "离家时根本不提议家里的碗")
        home_skip = self.settle(mug_event, at="2026-05-12T20:41:00+08:00")
        self.assertEqual(home_skip["status"], "SOFT_LANDED", home_skip)
        self.assertEqual(home_skip["reason_code"], "HOUSEHOLD_CLEANUP_NOT_AT_HOME")
        self.assertFalse(home_skip["settled"])
        self.assertEqual(self.sink_ids(at="2026-05-12T20:42:00+08:00"), [bowl, mug])
        self.assertEqual(len(self.kitchen(at="2026-05-12T20:42:00+08:00")["wash_receipts"]), 0)

        # 回家以后同一个 Decision 照常结算，只洗杯子
        self.set_journey(state="at_place", place="home")
        back_collected = self.collect(at="2026-05-12T21:10:00+08:00")
        self.assertEqual(set(self.cleanup_candidates(back_collected)), {bowl, mug})
        applied = self.settle(mug_event, at="2026-05-12T21:12:00+08:00")
        self.assertEqual(applied["status"], "APPLIED", applied)
        self.assertEqual(applied["details"]["v03_kitchen_cleanup"]["washed_dish_ids"], [mug])
        self.assertEqual(self.sink_ids(at="2026-05-12T21:13:00+08:00"), [bowl])

        # 已经洗过的东西：同一个 Decision 重放拿回自己的回执
        replay = self.settle(mug_event, at="2026-05-12T21:14:00+08:00")
        self.assertTrue(replay.get("already_applied"), replay)
        # 换一个 Decision 指着同一只已洗过的杯子：owner 拒掉，同批剩余（面碗）不动
        stale_event = dict(mug_event)
        stale_event["operation_key"] = bridge._v02v03_operation_key(
            f"{mug_event['source_ref']}:{mug}", "tidy-mug-2"
        )
        stale = self.settle(stale_event, at="2026-05-12T21:15:00+08:00")
        self.assertFalse(stale.get("settled"), stale)
        self.assertEqual(stale["status"], "SKIPPED_NOT_WAITING_IN_SINK", stale)
        self.assertEqual(stale["reason_code"], "DISHES_NOT_IN_SINK")
        self.assertEqual(self.sink_ids(at="2026-05-12T21:16:00+08:00"), [bowl])
        self.assertEqual(len(self.kitchen(at="2026-05-12T21:16:00+08:00")["wash_receipts"]), 1)

    def test_03_next_day_identity_survives_rebuild_and_new_dishes_are_not_swept(self) -> None:
        self.restock(at="2026-05-12T19:05:00+08:00")
        bowl = self.cook_and_eat(
            title="番茄乌冬", cook_at="2026-05-12T19:12:00+08:00", eat_at="2026-05-12T19:32:00+08:00"
        )
        mug = self.cook_and_eat(
            title="麦茶",
            cook_at="2026-05-12T19:18:00+08:00",
            eat_at="2026-05-12T19:48:00+08:00",
            serving_kind="drink",
        )
        evening = self.collect(at="2026-05-12T20:00:00+08:00")
        evening_cands = self.cleanup_candidates(evening)
        bowl_event = self.event_for(
            evening, evening_cands[bowl]["source_ref"], decision_id="tidy-dinner-1"
        )
        applied = self.settle(bowl_event, at="2026-05-12T20:05:00+08:00")
        self.assertEqual(applied["status"], "APPLIED", applied)
        self.assertEqual(self.sink_ids(at="2026-05-12T20:06:00+08:00"), [mug])

        # === 跨天：新的一天重新读盘收集，还是同一只杯子 ===
        morning = self.collect(at="2026-05-13T07:20:00+08:00")
        morning_cands = self.cleanup_candidates(morning)
        self.assertEqual(set(morning_cands), {mug}, "第二天仍指名昨天那只杯子")
        self.assertEqual(morning_cands[mug]["dish_id"], mug)
        self.assertIn("麦茶", morning_cands[mug]["title_hint"])
        self.assertEqual(self.sink_ids(at="2026-05-13T07:21:00+08:00"), [mug])

        # === 期间混进新碗：水槽里有杯子 + 新的碗 ===
        extra = self.cook_and_eat(
            title="早上煎蛋", cook_at="2026-05-13T07:30:00+08:00", eat_at="2026-05-13T07:44:00+08:00"
        )
        self.assertEqual(self.sink_ids(at="2026-05-13T07:45:00+08:00"), [mug, extra])
        mixed = self.collect(at="2026-05-13T07:46:00+08:00")
        mixed_cands = self.cleanup_candidates(mixed)
        self.assertEqual(set(mixed_cands), {mug, extra}, "混进来的新碗是新机会，不并进旧的那件")

        # 重放昨晚那个 Decision：拿回自己的回执，谁都不多洗一只
        replay = self.settle(bowl_event, at="2026-05-13T07:47:00+08:00")
        self.assertTrue(replay.get("already_applied"), replay)
        self.assertEqual(self.sink_ids(at="2026-05-13T07:48:00+08:00"), [mug, extra])
        self.assertEqual(len(self.kitchen(at="2026-05-13T07:48:00+08:00")["wash_receipts"]), 1)

        # === 选那只昨天的杯子：只洗杯子，新碗原样 ===
        mug_event = self.event_for(mixed, mixed_cands[mug]["source_ref"], decision_id="tidy-morning-1")
        poured = self.settle(mug_event, at="2026-05-13T07:50:00+08:00")
        self.assertEqual(poured["status"], "APPLIED", poured)
        self.assertEqual(poured["details"]["v03_kitchen_cleanup"]["washed_dish_ids"], [mug])
        self.assertEqual(poured["details"]["v03_kitchen_cleanup"]["remaining_dish_ids"], [extra])
        self.assertEqual(self.sink_ids(at="2026-05-13T07:51:00+08:00"), [extra])
        kitchen = self.kitchen(at="2026-05-13T07:51:00+08:00")
        dishes = {d["dish_id"]: d for d in kitchen["cooked_dishes"]}
        self.assertTrue(dishes[bowl]["dish_washed"])
        self.assertTrue(dishes[mug]["dish_washed"])
        self.assertFalse(bool(dishes[extra].get("dish_washed")))
        self.assertEqual(len(kitchen["consumption_receipts"]), 3, "洗了两次也没有多出进食")
        self.assertEqual(len(kitchen["wash_receipts"]), 2)

        # 剩下的新碗仍是下一个可选机会（要做就做，不做也行）
        last = self.collect(at="2026-05-13T07:52:00+08:00")
        self.assertEqual(set(self.cleanup_candidates(last)), {extra})

    def test_04_same_object_id_from_another_owner_is_not_double_proposed(self) -> None:
        self.restock(at="2026-05-12T19:05:00+08:00")
        mug = self.cook_and_eat(
            title="麦茶",
            cook_at="2026-05-12T19:18:00+08:00",
            eat_at="2026-05-12T19:48:00+08:00",
            serving_kind="drink",
        )
        self.assertEqual(self.sink_ids(at="2026-05-12T20:00:00+08:00"), [mug])

        # 同一轮里 v08 matter 已经点名了同一件物件：厨房不重复提议、不搬用它的 id
        existing = [(
            None,
            {
                "source_ref": "v08_matter_use:nb_mug_1",
                "action_family": "clean_surface_or_vessel",
                "object_id": mug,
            },
        )]
        blocked = bridge._collect_v03_kitchen_cleanup_candidates_zero_write(
            self.root,
            effective_now_iso="2026-05-12T20:00:00+08:00",
            existing_raw_items=existing,
        )
        self.assertEqual(blocked, [], "别人点名的同一件东西不再提议")

        # 没有别人点名时照常提议，并且只认 v03 自己的 dish_id
        fresh = bridge._collect_v03_kitchen_cleanup_candidates_zero_write(
            self.root,
            effective_now_iso="2026-05-12T20:00:00+08:00",
            existing_raw_items=[],
        )
        self.assertEqual(len(fresh), 1)
        _rec, desc = fresh[0]
        self.assertEqual(desc["dish_id"], mug)
        self.assertTrue(str(desc["source_ref"]).startswith(CLEANUP_PREFIX))
        self.assertNotIn("nb_mug_1", json.dumps(desc, ensure_ascii=False))

        # 空厨房 / 未初始化：不建文件、不发机会
        with tempfile.TemporaryDirectory() as other:
            other_root = Path(other)
            self.assertIsNone(
                bridge._read_kitchen_pending_cleanup_zero_write(
                    other_root, effective_now_iso="2026-05-12T20:00:00+08:00"
                )
            )
            self.assertEqual(
                bridge._collect_v03_kitchen_cleanup_candidates_zero_write(
                    other_root,
                    effective_now_iso="2026-05-12T20:00:00+08:00",
                    existing_raw_items=[],
                ),
                [],
            )
            self.assertEqual(list(other_root.iterdir()), [], "只读不初始化空厨房")

    def test_05_count_retry_with_identity_never_means_the_next_dish(self) -> None:
        self.restock(at="2026-05-12T19:05:00+08:00")
        first = self.cook_and_eat(
            title="第一碟", cook_at="2026-05-12T19:10:00+08:00", eat_at="2026-05-12T19:15:00+08:00"
        )
        second = self.cook_and_eat(
            title="第二碟", cook_at="2026-05-12T19:20:00+08:00", eat_at="2026-05-12T19:25:00+08:00"
        )
        self.assertEqual(self.sink_ids(at="2026-05-12T19:30:00+08:00"), [first, second])
        revision_before = json.loads(
            (self.root / "phone" / "v03_embodied_social.json").read_text(encoding="utf-8")
        )["revision"]

        # 一次按数量的清洗，带自己的 operation_key
        code, body = self.act(
            {"action": "wash_dishes", "count": 1, "operation_key": "k-count-1"},
            at="2026-05-12T19:31:00+08:00",
        )
        self.assertEqual(code, 200, body)
        self.assertEqual(body["result"]["washed_dish_ids"], [first])
        self.assertEqual(body["result"]["remaining_dish_ids"], [second])

        # 同一个 operation_key 重放（结果未知时的那次重试）：拿回自己的回执，
        # count:1 绝不被重新解释成"下一只"
        code, body = self.act(
            {"action": "wash_dishes", "count": 1, "operation_key": "k-count-1"},
            at="2026-05-12T19:32:00+08:00",
        )
        self.assertEqual(code, 200, body)
        self.assertTrue(body.get("already_applied"), body)
        self.assertEqual(body["result"]["washed_dish_ids"], [first])
        self.assertEqual(body["result"]["remaining_dish_ids"], [second])
        self.assertEqual(self.sink_ids(at="2026-05-12T19:33:00+08:00"), [second])
        self.assertEqual(len(self.kitchen(at="2026-05-12T19:33:00+08:00")["wash_receipts"]), 1)

        # 既有版本机制也能挡住"带着旧 revision 的重试"
        code, body = self.act(
            {
                "action": "wash_dishes",
                "count": 1,
                "operation_key": "k-count-retry",
                "expected_revision": revision_before,
            },
            at="2026-05-12T19:34:00+08:00",
        )
        self.assertEqual(code, 409, body)
        self.assertEqual(body["reason_code"], "REVISION_CONFLICT")
        self.assertEqual(self.sink_ids(at="2026-05-12T19:35:00+08:00"), [second])

        # 而两次内容相同、各自独立的自愿清洗仍然是两次真实的动作
        code, body = self.act(
            {"action": "wash_dishes", "count": 1, "operation_key": "k-count-2"},
            at="2026-05-12T19:36:00+08:00",
        )
        self.assertEqual(code, 200, body)
        self.assertFalse(body.get("already_applied"), "相同命令内容不被猜成重放")
        self.assertEqual(body["result"]["washed_dish_ids"], [second])
        self.assertEqual(self.sink_ids(at="2026-05-12T19:37:00+08:00"), [])
        self.assertEqual(len(self.kitchen(at="2026-05-12T19:37:00+08:00")["wash_receipts"]), 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
