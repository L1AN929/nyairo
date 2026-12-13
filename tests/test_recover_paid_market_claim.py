#!/usr/bin/env python3
"""已付款的集市货物：钱和物件分属两个提交边界，中间那次写失败要能恢复。

本套件验证的是「经济与物件若分属不同提交边界，需要预留、确认与恢复步骤，
不能靠台词补发货」这条界线：

* 真实扣款之前，先把「这笔钱买的是哪个摊位、哪件货、哪一天、多少钱」写成一条
  ``pending_payment`` 预留；预留本身不算卖出、不出现领取项、不送货；
* 预留落盘成功、钱包确实扣款、但事后确认写失败时，原单仍是「已付款、待确认」：
  不能再扣第二次，不能把最后一件卖给别人，也不能凭空发一件到家；
* 重启后（每次读取都来自磁盘）原单仍有领取资格，由普通候选在场领取，全空间
  只有一件实物；
* 付款日期错开时，旧日期的已付款不占新一天的目录额度；
* 预留写不进去时宁可不扣款；没有对应钱包流水的预留永远不算已售、不可领取。

Run:
    python -B -m unittest tests.test_recover_paid_market_claim -v
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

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
from components.phone import outing_places_view as outing_view  # noqa: E402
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
LOCAL_DATE = "2026-11-24"
NEXT_MARKET_DATE = "2026-12-12"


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


class RecoverPaidMarketClaimTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="recover-paid-market-")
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

    def stock(self, local_date: str = LOCAL_DATE) -> dict:
        return market_handoff.market_stall_stock(
            self.root,
            stall_code=BOOKMARK,
            local_date=local_date,
            declared_units=outing_view.market_stall_declared_stock(BOOKMARK),
        )

    # -- wish / buy / collect through the real daily-loop entries ---------
    def note_wish(self, *, memo: str = "集市上看到的小物") -> str:
        state, _reason = bridge.outing_places_view.read_routes_market_state(self.root)
        state, wish, _changed = bridge.outing_places_view.apply_note_market_wish(
            state,
            stall_code=BOOKMARK,
            memo=memo,
            budget_cap_jpy=600,
            budget_supplied=True,
            shared=False,
            now_iso="2026-11-24T09:00:00+08:00",
        )
        bridge.outing_places_view.write_routes_market_state(self.root, state)
        return str(wish["wish_id"])

    def buy_event(self, collected: dict, wish_id: str, *, decision_id: str) -> dict:
        event = bridge.v02_v03_round_event_for_selected_candidate(
            collected, f"market_wish:{wish_id}", decision_id=decision_id
        )
        self.assertIsInstance(event, dict)
        return event

    def forged_purchase(self, wish_id: str, *, decision_id: str) -> dict:
        """A second buy decision built outside its own candidate card."""

        return {
            "actor_side": "life_resident",
            "effect_state": "APPLIED",
            "source_ref": f"market_wish:{wish_id}",
            "receipt_ref": f"v02v03:test:recover:{decision_id}",
            "decision_id": decision_id,
            "action_kind": "COMMIT_AFFORDABLE_PURCHASE",
            "item_title": "伪造标题不该被采信",
            "price_cents": BOOKMARK_PRICE,
            "verdict": "afford_independently",
            "commit_spend": True,
            "wish_id": wish_id,
            "stall_code": BOOKMARK,
            "operation_key": f"market_recover_{decision_id}",
        }

    def collect(self) -> dict:
        return bridge.collect_v02_v03_loop_candidates(self.root, now_iso=self.now)

    def collect_pickups(self) -> tuple[dict, list[dict]]:
        collected = self.collect()
        picks = [
            dict(desc)
            for desc in (collected.get("descriptors") or {}).values()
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
        self.assertNotIn("price_cents", event)
        return event

    def settle(self, event: dict) -> dict:
        return bridge.settle_v02_v03_round_consequences(
            self.root, event, now_iso=self.now
        )

    def buy_at_stall_with_confirm_failure(
        self, wish_id: str, *, decision_id: str = "recover-buy-1"
    ) -> tuple[dict, dict]:
        """Debit succeeds, then the post-debit claim confirmation write fails once."""

        event = self.buy_event(self.collect(), wish_id, decision_id=decision_id)
        with mock.patch.object(
            market_handoff,
            "register_market_purchase_claim",
            side_effect=OSError("simulated claim confirmation write failure"),
        ):
            result = self.settle(event)
        return event, result

    # ------------------------------------------------------------------
    # 1. 扣款成功但确认写失败：不二次扣款、不重卖、重启后仍可领、只发一件
    # ------------------------------------------------------------------
    def test_01_confirm_write_failure_keeps_the_paid_claim_recoverable(self) -> None:
        self.start_day()
        self.materialise_space(with_bag=True)
        wish_id = self.note_wish(memo="想买十件，都想带回家")
        balance_before = self.economy()["available_balance_cents"]

        self.walk(HANDOFF, carry=["canvas_bag"])
        _event, bought = self.buy_at_stall_with_confirm_failure(wish_id)
        self.assertEqual(bought["status"], "APPLIED", bought)
        market_wish = bought["details"]["market_wish"]

        # 钱是真的扣了，一件东西都没有到手，账本如实停在“待确认”。
        self.assertEqual(market_wish["materialization"], "awaiting_pickup", bought)
        self.assertEqual(market_wish["handoff_status"], "pending_confirmation")
        self.assertEqual(
            market_wish["handoff_reason_code"], market_handoff.REASON_CLAIM_PENDING
        )
        claim_id = market_wish["handoff_claim_id"]
        self.assertTrue(claim_id)
        self.assertIsNone(market_wish["materialized_object_id"])
        self.assertEqual(len(self.debits()), 1)
        self.assertEqual(
            self.economy()["available_balance_cents"],
            balance_before - BOOKMARK_PRICE,
        )
        self.assertEqual(self.market_objects(), {})

        # 这条预留在盘上，且与钱包那笔真实流水对得上（不是靠标题猜的）。
        doc, reason = market_handoff.read_market_handoff_claims(self.root)
        self.assertIsNone(reason)
        row = doc["claims"][claim_id]
        self.assertEqual(row["status"], market_handoff.STATUS_PENDING_PAYMENT)
        self.assertEqual(row["wallet_operation_key"], self.debits()[0]["operation_key"])
        self.assertEqual(row["paid_local_date"], LOCAL_DATE)

        # 最后一件已经占下：第二笔新购买在扣款前被拦，零扣款、零物件。
        self.assertTrue(self.stock()["sold_out"])
        second = self.settle(self.forged_purchase(wish_id, decision_id="recover-second-1"))
        self.assertEqual(second["status"], "MARKET_WISH_KEPT", second)
        self.assertEqual(second["reason_code"], outing_view.MARKET_STALL_SOLD_OUT)
        self.assertEqual(len(self.debits()), 1)
        self.assertEqual(self.market_objects(), {})

        # “重启后”仍按磁盘事实：站在真开的摊位、包有空位，就有一条领取项；
        # 普通只读收集本身不派发。
        collected, picks = self.collect_pickups()
        self.assertEqual(len(picks), 1, picks)
        self.assertEqual(picks[0]["source_ref"], f"{PICKUP_PREFIX}{claim_id}")
        self.assertEqual(self.market_objects(), {})

        # 选中后才走既有结算：钱包里的那笔付款把预留提升为已付，交付唯一一件。
        picked = self.settle(
            self.pickup_event(collected, picks[0]["source_ref"], decision_id="recover-pickup-1")
        )
        self.assertEqual(picked["status"], "APPLIED", picked)
        handoff = picked["details"]["market_pickup"]
        self.assertEqual(handoff["status"], "HANDED_OVER", handoff)
        objects = self.market_objects()
        self.assertEqual(list(objects), [handoff["object_id"]])
        self.assertEqual(objects[handoff["object_id"]]["label_cn"], BOOKMARK_LABEL)
        self.assertEqual(objects[handoff["object_id"]]["parent_id"], "canvas_bag")
        self.assertEqual(len(self.debits()), 1)
        self.assertEqual(
            self.economy()["available_balance_cents"],
            balance_before - BOOKMARK_PRICE,
        )
        self.assertEqual(
            market_handoff.find_market_claim(self.root, claim_id=claim_id)["status"],
            market_handoff.STATUS_HANDED_OVER,
        )

        # 再领一次不会复制第二件，也不会多扣。
        again = market_handoff.handoff_market_purchase(self.root, claim_id=claim_id, now_iso=self.now)
        self.assertEqual(again["status"], "ALREADY_HANDED_OVER", again)
        self.assertEqual(len(self.market_objects()), 1)
        self.assertEqual(len(self.debits()), 1)

    # ------------------------------------------------------------------
    # 2. 错开日期付款：旧日期的已付款不占新一天的最后一件额度
    # ------------------------------------------------------------------
    def test_02_staggered_date_payment_does_not_eat_the_next_market_day_quota(self) -> None:
        self.start_day()
        self.materialise_space(with_bag=True)
        wish_id = self.note_wish()

        self.walk(HANDOFF, carry=["canvas_bag"])
        _event, bought = self.buy_at_stall_with_confirm_failure(
            wish_id, decision_id="recover-stagger-1"
        )
        claim_id = bought["details"]["market_wish"]["handoff_claim_id"]
        self.assertEqual(len(self.debits()), 1)
        self.assertTrue(self.stock(LOCAL_DATE)["sold_out"])
        self.assertEqual(self.stock(LOCAL_DATE)["remaining_units"], 0)

        # 同一条已付款在 11 月 24 日占掉最后一件；12 月 12 日集市再开，
        # 新一天的目录额度仍从 1 件起算。
        self.assertEqual(self.stock(NEXT_MARKET_DATE)["remaining_units"], 1)
        self.assertFalse(self.stock(NEXT_MARKET_DATE)["sold_out"])

        # 到下一个集市日，原单仍可领；交付只认原付款日期，不占今天的新额度。
        self._clock = datetime(2026, 12, 12, 11, 30, tzinfo=TZ8)
        collected, picks = self.collect_pickups()
        self.assertEqual(len(picks), 1, picks)
        self.assertEqual(picks[0]["source_ref"], f"{PICKUP_PREFIX}{claim_id}")
        picked = self.settle(
            self.pickup_event(collected, picks[0]["source_ref"], decision_id="recover-stagger-pickup")
        )
        self.assertEqual(picked["status"], "APPLIED", picked)
        self.assertEqual(len(self.market_objects()), 1)
        self.assertEqual(len(self.debits()), 1)
        self.assertEqual(self.stock(NEXT_MARKET_DATE)["remaining_units"], 1)
        claim = market_handoff.find_market_claim(self.root, claim_id=claim_id)
        self.assertEqual(claim["status"], market_handoff.STATUS_HANDED_OVER)
        self.assertEqual(claim["paid_local_date"], LOCAL_DATE)

    # ------------------------------------------------------------------
    # 3. 预留本身写不进去：宁可不扣款；之后重试才真实扣一次
    # ------------------------------------------------------------------
    def test_03_reservation_failure_never_debits_and_a_later_attempt_charges_once(self) -> None:
        self.start_day()
        self.materialise_space(with_bag=True)
        wish_id = self.note_wish()
        balance_before = self.economy()["available_balance_cents"]
        event = self.buy_event(self.collect(), wish_id, decision_id="recover-reserve-1")

        with mock.patch.object(
            market_handoff,
            "reserve_market_purchase_claim",
            side_effect=OSError("simulated reservation write failure"),
        ):
            refused = self.settle(event)
        self.assertFalse(refused.get("settled"), refused)
        self.assertEqual(refused["status"], "MARKET_HANDOFF_CLAIM_UNAVAILABLE")
        self.assertEqual(refused["optimistic_writes"], 0)
        self.assertEqual(self.debits(), [])
        self.assertEqual(self.economy()["available_balance_cents"], balance_before)
        self.assertEqual(self.market_objects(), {})
        self.assertEqual(self.stock()["remaining_units"], 1)
        self.assertEqual(market_handoff.market_handoff_status(self.root), [])

        # 缺口修好后再走一次真实入口：只扣一次、交付一件。
        self.walk(HANDOFF, carry=["canvas_bag"])
        retried = self.settle(
            self.buy_event(self.collect(), wish_id, decision_id="recover-reserve-2")
        )
        self.assertEqual(retried["status"], "APPLIED", retried)
        self.assertEqual(retried["details"]["market_wish"]["materialization"], "physical_object")
        self.assertEqual(len(self.debits()), 1)
        self.assertEqual(len(self.market_objects()), 1)
        self.assertEqual(
            self.economy()["available_balance_cents"],
            balance_before - BOOKMARK_PRICE,
        )

    # ------------------------------------------------------------------
    # 4. 没有钱包流水的预留不是已售：不占额度、不出现领取项、绝不送货
    # ------------------------------------------------------------------
    def test_04_unpaid_reservation_is_not_sold_and_cannot_deliver(self) -> None:
        self.start_day()
        self.materialise_space(with_bag=True)
        self.walk(HANDOFF, carry=["canvas_bag"])

        wish_id = self.note_wish()
        reserved = market_handoff.reserve_market_purchase_claim(
            self.root,
            stall_code=BOOKMARK,
            stall_title="纸品小摊",
            wish_id=wish_id,
            goods_title=BOOKMARK_LABEL,
            price_jpy=BOOKMARK_PRICE,
            purchase_operation_key="recover-unpaid-op",
            wallet_operation_key="recover-unpaid-op_buy",
            local_date=LOCAL_DATE,
            now_iso=self.now,
            item_kind="keepsake",
            paper_like=True,
            material_units=1,
        )
        claim_id = reserved["claim_id"]
        self.assertEqual(reserved["status"], market_handoff.STATUS_PENDING_PAYMENT)

        # 钱包里没有这笔扣款：最后一件仍是 1，也没有领取项。
        self.assertEqual(self.debits(), [])
        self.assertEqual(self.stock()["remaining_units"], 1)
        _collected, picks = self.collect_pickups()
        self.assertEqual(picks, [])
        self.assertEqual(self.market_objects(), {})

        # 直接领也不行：没有真实付款就不交付任何东西。
        refused = market_handoff.handoff_market_purchase(
            self.root, claim_id=claim_id, now_iso=self.now
        )
        self.assertFalse(refused.get("ok"), refused)
        self.assertEqual(refused["reason_code"], market_handoff.REASON_PAYMENT_UNCONFIRMED)
        self.assertIsNone(refused.get("object_id"))
        self.assertEqual(self.market_objects(), {})
        self.assertEqual(self.debits(), [])


if __name__ == "__main__":
    unittest.main()
