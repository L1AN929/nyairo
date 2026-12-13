#!/usr/bin/env python3
"""已付款的集市货物：站在真开着的摊位、随身容器有空位时，多出一个普通可选动作。

本套件验证的是「领取」这条日常路径，不是重买：
* 只有付款后仍 ``awaiting_pickup`` 的 claim 才会出现候选；
* 候选只在真实开放、她本人站在 ``street_corner``、且随身容器确有空位时出现，
  普通只读候选收集不派发任何物件；
* 选中候选才走既有结算，由 ``market_handoff.handoff_market_purchase`` 交付；
  不再扣款、不重写心愿；
* 执行那一刻重新核对在场与收摊：走开或收摊就软着陆，claim 仍可领；
* 同一决策重放、领取后再回来或重启，全空间都只有同一件实物、一笔扣款。

Run:
    python -B -m unittest tests.test_collect_paid_market_item -v
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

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
from components.phone import market_handoff  # noqa: E402
from components.phone.v04_neighborhood_view import mutate_v04_neighborhood_view  # noqa: E402
from components.world.scripts import v03_economy_illness_bridge as eco_engine  # noqa: E402
from components.world.scripts import v04_neighborhood_living as v04  # noqa: E402
from components.world.scripts import v08_universal_matter as matter  # noqa: E402

TZ8 = timezone(timedelta(hours=8))
ECO_SCHEMA = "v03.ecology.bridge.v1"
BOOKMARK = "pressed_leaf_bookmark"
BOOKMARK_PRICE = 220
BOOKMARK_LABEL = "压花叶脉书签"
HANDOFF = "street_corner"
PICKUP_PREFIX = "market_pickup:"


def _eco_doc() -> dict:
    return {
        "schema": ECO_SCHEMA,
        "schema_version": 1,
        "revision": 0,
        "illness": {
            "phase": "healthy",
            "severity": 0.0,
            "strain_load": 0.0,
            "rest_active": False,
        },
    }


class CollectPaidMarketItemTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="collect-paid-market-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "phone").mkdir()
        (self.root / "world").mkdir()
        (self.root / "phone" / "v03_ecology.json").write_text(
            json.dumps(_eco_doc(), ensure_ascii=False), encoding="utf8"
        )
        self._clock = datetime(2026, 11, 24, 11, 30, tzinfo=TZ8)

    # -- clock / walks ---------------------------------------------------
    def minutes(self, count: int = 10) -> str:
        self._clock = self._clock + timedelta(minutes=count)
        return self._clock.isoformat(timespec="seconds")

    @property
    def now(self) -> str:
        return self._clock.isoformat(timespec="seconds")

    def start_day(self) -> None:
        code, body = mutate_v04_neighborhood_view(
            self.root,
            {"action": "set_local_weather", "weather": "clear"},
            actor_side="partner",
            now_iso=self.minutes(0),
        )
        self.assertEqual(code, 200, body)

    def materialise_space(self, *, with_bag: bool = True) -> None:
        steps = [
            {"op": "PLACE_OR_MOVE", "object_id": "pen_01", "target_parent_id": "home_staging_corner"},
            {"op": "PLACE_OR_MOVE", "object_id": "pen_02", "target_parent_id": "home_staging_corner"},
        ]
        if with_bag:
            steps.append({
                "op": "PACK_FOR_OUTING",
                "carrier_id": "canvas_bag",
                "item_ids": ["sketch_sheet_01"],
            })
        receipt = matter.compose_open_act(
            self.root,
            {"intent_cn": "收拾桌面，出门前把包背上", "steps": steps},
            actor_side="subject",
            now_iso=self.minutes(0),
        )
        self.assertEqual(receipt["status"], "applied", receipt)

    def make_full_pouch(self) -> None:
        """一只容量 1、已装一支短铅笔的小布袋（出门时确实没有空位）。"""

        receipt = matter.compose_open_act(
            self.root,
            {
                "intent_cn": "带上装了一件东西的小布袋出门",
                "steps": [
                    {
                        "op": "INTRODUCE_ITEM",
                        "object_id": "tiny_pouch",
                        "label_cn": "小布袋",
                        "item_kind": "everyday",
                        "capacity_slots": 1,
                        "target_parent_id": "home_staging_corner",
                    },
                    {
                        "op": "INTRODUCE_ITEM",
                        "object_id": "pouch_pencil",
                        "label_cn": "短铅笔",
                        "item_kind": "tool",
                        "target_parent_id": "tiny_pouch",
                    },
                ],
            },
            actor_side="subject",
            now_iso=self.minutes(0),
        )
        self.assertEqual(receipt["status"], "applied", receipt)

    def walk(self, target: str, *, carry: list[str] | None = None) -> None:
        payload: dict = {"action": "start_journey", "target_place": target}
        if carry is not None:
            payload["carry_item_ids"] = list(carry)
        code, body = mutate_v04_neighborhood_view(
            self.root, payload, actor_side="subject", now_iso=self.minutes()
        )
        self.assertEqual(code, 200, body)
        code, body = mutate_v04_neighborhood_view(
            self.root,
            {"action": "advance_or_turnback_journey", "operation": "advance"},
            actor_side="subject",
            now_iso=self.minutes(20),
        )
        self.assertEqual(code, 200, body)

    # -- owner reads -----------------------------------------------------
    def journey(self) -> dict:
        return v04.project_v04_neighborhood(
            self.root, has_subject_capability=True, now_iso=self.now
        )["data"]["journey"]

    def objects(self) -> dict[str, dict]:
        space = matter.read_matter_space_view(self.root, now_iso=self.now)
        return {row["object_id"]: row for row in space["objects"]}

    def market_objects(self) -> dict[str, dict]:
        return {
            oid: row for oid, row in self.objects().items()
            if str(oid).startswith("mktobj_")
        }

    def economy(self, now_iso: str | None = None) -> dict:
        proj = eco_engine.project_v03_ecology(
            self.root, has_subject_capability=True, now_iso=now_iso or self.now
        )
        return dict(proj["data"]["economy"])

    def debits(self) -> list[dict]:
        state, reason = eco_engine.read_stored_ecology_zero_write(self.root)
        self.assertIsNone(reason)
        return [
            row for row in state["economy"]["ledger_entries"]
            if row["entry_kind"] == "INDEPENDENT_PURCHASE_DEBIT"
        ]

    # -- wish / buy / collect through the real daily-loop entries ---------
    def note_wish(self) -> str:
        state, _reason = bridge.outing_places_view.read_routes_market_state(self.root)
        state, wish, _changed = bridge.outing_places_view.apply_note_market_wish(
            state,
            stall_code=BOOKMARK,
            memo="集市上看到的小物",
            budget_cap_jpy=600,
            budget_supplied=True,
            shared=False,
            now_iso="2026-11-24T09:00:00+08:00",
        )
        bridge.outing_places_view.write_routes_market_state(self.root, state)
        return str(wish["wish_id"])

    def buy(self, wish_id: str, *, decision_id: str) -> dict:
        collected = bridge.collect_v02_v03_loop_candidates(self.root, now_iso=self.now)
        event = bridge.v02_v03_round_event_for_selected_candidate(
            collected, f"market_wish:{wish_id}", decision_id=decision_id
        )
        self.assertIsInstance(event, dict)
        return event

    def collect_pickup_candidates(self) -> tuple[dict, list[dict]]:
        collected = bridge.collect_v02_v03_loop_candidates(self.root, now_iso=self.now)
        descriptors = collected.get("descriptors") or {}
        picks = [
            dict(desc)
            for desc in descriptors.values()
            if isinstance(desc, dict)
            and str(desc.get("source_ref") or "").startswith(PICKUP_PREFIX)
        ]
        return collected, picks

    def pickup_event(self, collected: dict, pickup_ref: str, *, decision_id: str) -> dict:
        event = bridge.v02_v03_round_event_for_selected_candidate(
            collected, pickup_ref, decision_id=decision_id
        )
        self.assertIsInstance(event, dict)
        self.assertEqual(event["action_kind"], "COLLECT_PAID_MARKET_ITEM")
        # 领取不是购买：事件里没有价格，结算不会再扣一次。
        self.assertNotIn("price_cents", event)
        return event

    def settle(self, event: dict) -> dict:
        return bridge.settle_v02_v03_round_consequences(
            self.root, event, now_iso=self.now
        )

    def place_on_desk(self, object_id: str) -> dict:
        receipt = matter.compose_open_act(
            self.root,
            {
                "intent_cn": "把集市带回来的小物摆在书桌上",
                "steps": [{
                    "op": "PLACE_OR_MOVE",
                    "object_id": object_id,
                    "target_parent_id": "home_desk",
                    "placement_relation": "on",
                }],
            },
            actor_side="subject",
            now_iso=self.minutes(),
        )
        self.assertEqual(receipt["status"], "applied", receipt)
        return receipt

    def buy_at_home_into_awaiting(self) -> tuple[dict, str, int]:
        """在家付款：留下一笔真实扣款和一条待领 claim，不动任何物件。"""

        wish_id = self.note_wish()
        balance_before = self.economy()["available_balance_cents"]
        purchase_event = self.buy(wish_id, decision_id="market-away-1")
        bought = self.settle(purchase_event)
        self.assertEqual(bought["status"], "APPLIED", bought)
        market_wish = bought["details"]["market_wish"]
        self.assertEqual(market_wish["materialization"], "awaiting_pickup", bought)
        self.assertIsNone(market_wish["materialized_object_id"])
        claim_id = market_wish["handoff_claim_id"]
        self.assertEqual(len(self.debits()), 1)
        self.assertEqual(self.market_objects(), {})
        return purchase_event, claim_id, balance_before

    # ------------------------------------------------------------------
    # 1. 包满付款 -> 腾出位置 -> 日常候选里出现领取 -> 选中才交付 -> 携回
    # ------------------------------------------------------------------
    def test_01_full_bag_waits_then_free_slot_offers_pickup_and_delivers_once(self) -> None:
        self.start_day()
        self.materialise_space(with_bag=False)
        self.make_full_pouch()
        wish_id = self.note_wish()
        balance_before = self.economy()["available_balance_cents"]

        # 站在开着的摊位，但小布袋确实满了：付款只留下待领，不造物件。
        self.walk(HANDOFF, carry=["tiny_pouch"])
        purchase_event = self.buy(wish_id, decision_id="market-full-1")
        bought = self.settle(purchase_event)
        market_wish = bought["details"]["market_wish"]
        self.assertEqual(market_wish["materialization"], "awaiting_pickup", bought)
        self.assertEqual(
            market_wish["handoff_reason_code"], market_handoff.REASON_NO_ROOM
        )
        claim_id = market_wish["handoff_claim_id"]
        self.assertEqual(self.market_objects(), {})
        self.assertEqual(len(self.debits()), 1)

        # 腾位置前不承诺：候选收集里没有领取项，也没派发货物。
        _collected, picks = self.collect_pickup_candidates()
        self.assertEqual(picks, [])
        self.assertEqual(self.market_objects(), {})

        # 回家换一只有空位的包，再走回真实的街角集市。
        self.walk("home", carry=["tiny_pouch"])
        self.materialise_space(with_bag=True)
        self.walk(HANDOFF, carry=["canvas_bag"])
        self.assertEqual(self.journey()["current_place_id"], HANDOFF)

        collected, picks = self.collect_pickup_candidates()
        self.assertEqual(len(picks), 1, picks)
        pickup_ref = picks[0]["source_ref"]
        self.assertEqual(pickup_ref, f"{PICKUP_PREFIX}{claim_id}")
        # 普通只读的候选收集本身不交付。
        self.assertEqual(self.market_objects(), {})

        # 受控选择：明确选中这条「领取已付的那件」。
        event = self.pickup_event(collected, pickup_ref, decision_id="market-pickup-1")
        picked = self.settle(event)
        self.assertEqual(picked["status"], "APPLIED", picked)
        handoff = picked["details"]["market_pickup"]
        self.assertEqual(handoff["status"], "HANDED_OVER", handoff)
        object_id = handoff["object_id"]
        self.assertTrue(object_id)

        market_objs = self.market_objects()
        self.assertEqual(list(market_objs), [object_id])
        self.assertEqual(market_objs[object_id]["label_cn"], BOOKMARK_LABEL)
        self.assertEqual(market_objs[object_id]["parent_id"], "canvas_bag")
        # 一笔扣款、金额不变：领取从不重扣。
        self.assertEqual(len(self.debits()), 1)
        self.assertEqual(
            self.economy()["available_balance_cents"], balance_before - BOOKMARK_PRICE
        )
        claim = market_handoff.find_market_claim(self.root, claim_id=claim_id)
        self.assertEqual(claim["status"], market_handoff.STATUS_HANDED_OVER)

        # 同一领取决策重放、以及普通旧购买决策重放：都只有一件、一笔。
        replay = self.settle(event)
        self.assertTrue(replay.get("already_applied"), replay)
        old_buy_replay = self.settle(purchase_event)
        self.assertTrue(old_buy_replay.get("already_applied"), old_buy_replay)
        self.assertEqual(len(self.market_objects()), 1)
        self.assertEqual(len(self.debits()), 1)

        # 携回家，放到书桌上。
        self.walk("home", carry=["canvas_bag"])
        self.place_on_desk(object_id)
        final = self.objects()[object_id]
        self.assertEqual(final["parent_id"], "home_desk")
        self.assertEqual(final["label_cn"], BOOKMARK_LABEL)

        # 领取后再回到摊位、重新收集（等价于重启后重读）：没有第二条领取项，
        # 空间里也只有同一件。
        self.walk(HANDOFF, carry=["canvas_bag"])
        _collected_again, picks_again = self.collect_pickup_candidates()
        self.assertEqual(picks_again, [])
        self.assertEqual(len(self.market_objects()), 1)
        self.assertEqual(len(self.debits()), 1)

    # ------------------------------------------------------------------
    # 2. 人不在场付款：没有领取项；走到真开着的摊位才出现，选中才交付
    # ------------------------------------------------------------------
    def test_02_absent_payment_offers_nothing_until_she_stands_at_the_stall(self) -> None:
        self.start_day()
        self.materialise_space(with_bag=True)
        _purchase_event, claim_id, balance_before = self.buy_at_home_into_awaiting()

        self.assertEqual(self.journey()["current_place_id"], "home")
        _collected_home, picks_home = self.collect_pickup_candidates()
        self.assertEqual(picks_home, [])
        self.assertEqual(self.market_objects(), {})

        self.walk(HANDOFF, carry=["canvas_bag"])
        collected, picks = self.collect_pickup_candidates()
        self.assertEqual(len(picks), 1, picks)
        self.assertEqual(picks[0]["source_ref"], f"{PICKUP_PREFIX}{claim_id}")
        self.assertEqual(self.market_objects(), {})

        event = self.pickup_event(
            collected, picks[0]["source_ref"], decision_id="market-pickup-away-1"
        )
        picked = self.settle(event)
        self.assertEqual(picked["status"], "APPLIED", picked)
        handoff = picked["details"]["market_pickup"]
        self.assertEqual(handoff["status"], "HANDED_OVER", handoff)
        self.assertEqual(len(self.market_objects()), 1)
        self.assertEqual(len(self.debits()), 1)
        self.assertEqual(
            self.economy()["available_balance_cents"], balance_before - BOOKMARK_PRICE
        )

    # ------------------------------------------------------------------
    # 3. 候选出现后收摊：执行前再核对，软着陆、不造物件，改天再来仍可领
    # ------------------------------------------------------------------
    def test_03_closed_before_execution_soft_lands_and_a_later_day_still_delivers(self) -> None:
        self.start_day()
        self.materialise_space(with_bag=True)
        _purchase_event, claim_id, balance_before = self.buy_at_home_into_awaiting()

        self.walk(HANDOFF, carry=["canvas_bag"])
        collected, picks = self.collect_pickup_candidates()
        self.assertEqual(len(picks), 1, picks)
        event = self.pickup_event(
            collected, picks[0]["source_ref"], decision_id="market-pickup-closed-1"
        )

        # 选好了才走到 18:20：集市已经收摊，执行时重新核对后什么都不生成。
        self._clock = datetime(2026, 11, 24, 18, 20, tzinfo=TZ8)
        refused = self.settle(event)
        self.assertFalse(refused.get("settled"), refused)
        self.assertEqual(refused["reason_code"], market_handoff.REASON_MARKET_CLOSED)
        self.assertEqual(self.market_objects(), {})
        self.assertEqual(len(self.debits()), 1)
        claim = market_handoff.find_market_claim(self.root, claim_id=claim_id)
        self.assertEqual(claim["status"], market_handoff.STATUS_AWAITING)

        # 改天集市再开（12 月 12 日），同一个 claim 仍可领，且仍只有一笔扣款。
        self._clock = datetime(2026, 12, 12, 11, 30, tzinfo=TZ8)
        collected_later, picks_later = self.collect_pickup_candidates()
        self.assertEqual(len(picks_later), 1, picks_later)
        later_event = self.pickup_event(
            collected_later, picks_later[0]["source_ref"], decision_id="market-pickup-later-1"
        )
        picked = self.settle(later_event)
        self.assertEqual(picked["status"], "APPLIED", picked)
        self.assertEqual(picked["details"]["market_pickup"]["status"], "HANDED_OVER")
        self.assertEqual(len(self.market_objects()), 1)
        self.assertEqual(len(self.debits()), 1)
        self.assertEqual(
            self.economy()["available_balance_cents"], balance_before - BOOKMARK_PRICE
        )

    # ------------------------------------------------------------------
    # 4. 候选出现后中途离开：执行前再核对，不交付；走回来再选才交付
    # ------------------------------------------------------------------
    def test_04_leaving_before_execution_does_not_deliver_until_she_returns(self) -> None:
        self.start_day()
        self.materialise_space(with_bag=True)
        _purchase_event, claim_id, _balance_before = self.buy_at_home_into_awaiting()

        self.walk(HANDOFF, carry=["canvas_bag"])
        collected, picks = self.collect_pickup_candidates()
        self.assertEqual(len(picks), 1, picks)
        event = self.pickup_event(
            collected, picks[0]["source_ref"], decision_id="market-pickup-left-1"
        )

        # 还没领就走了：结算时已不在摊位，软着陆、无物件、claim 仍待领。
        self.walk("home", carry=["canvas_bag"])
        refused = self.settle(event)
        self.assertFalse(refused.get("settled"), refused)
        self.assertEqual(refused["reason_code"], market_handoff.REASON_NOT_AT_STALL)
        self.assertEqual(self.market_objects(), {})
        self.assertEqual(len(self.debits()), 1)
        claim = market_handoff.find_market_claim(self.root, claim_id=claim_id)
        self.assertEqual(claim["status"], market_handoff.STATUS_AWAITING)
        self.assertEqual(int(claim.get("price_jpy") or 0), BOOKMARK_PRICE)

        # 走回真实的街角集市，重新收集并选中，才交付唯一一件。
        self.walk(HANDOFF, carry=["canvas_bag"])
        collected_again, picks_again = self.collect_pickup_candidates()
        self.assertEqual(len(picks_again), 1, picks_again)
        again_event = self.pickup_event(
            collected_again, picks_again[0]["source_ref"], decision_id="market-pickup-back-1"
        )
        picked = self.settle(again_event)
        self.assertEqual(picked["status"], "APPLIED", picked)
        self.assertEqual(picked["details"]["market_pickup"]["status"], "HANDED_OVER")
        self.assertEqual(len(self.market_objects()), 1)
        self.assertEqual(len(self.debits()), 1)


if __name__ == "__main__":
    unittest.main()
