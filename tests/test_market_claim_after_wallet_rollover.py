#!/usr/bin/env python3
"""已付款的集市货物：钱包流水滚出 256 条短账本后仍能凭原凭据领取。

``2026-12-10-market-paid-claim-recovery`` 用扣款前预留覆盖了「确认写失败」，
但把付款事实寄存在钱包 ``ledger_entries`` 里；该账本只留最近 256 条。只要之后
发生足够多的普通交易，那条真实扣款就会被挤出窗口，预留就再也证明不了已付款。

本套件验证的是补上的那一段：

* 扣款与一笔「未完结交接凭据」在**同一个钱包提交**里原子落盘；凭据只认钱包
  操作键，只在该市场预留先于扣款存在时写，普通购买不产生；
* 经过 260 笔普通交易把那条扣款挤出 ``ledger_entries`` 后，凭据仍在，库存仍
  算已售，普通候选仍出现唯一的领取项；领取后钱与货都只有一份，凭据释放；
* 只有预留、钱包从未扣款的同构对照，滚多少笔交易都不可领取、不可免费取；
* 不按商品名/余额猜付款，也不声称能恢复历史上根本没有凭据的旧单。

Run:
    python -B -m unittest tests.test_market_claim_after_wallet_rollover -v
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
ROLLOVER_TRANSACTIONS = 260  # MAX_LEDGER_ENTRIES is 256; evict the debit for good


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


class MarketClaimAfterWalletRolloverTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="market-claim-rollover-")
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

    def materialise_space(self) -> None:
        receipt = matter.compose_open_act(
            self.root,
            {
                "intent_cn": "收拾桌面，出门前把包背上",
                "steps": [
                    {"op": "PLACE_OR_MOVE", "object_id": "pen_01", "target_parent_id": "home_staging_corner"},
                    {"op": "PLACE_OR_MOVE", "object_id": "pen_02", "target_parent_id": "home_staging_corner"},
                    {
                        "op": "PACK_FOR_OUTING",
                        "carrier_id": "canvas_bag",
                        "item_ids": ["sketch_sheet_01"],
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
    def objects(self) -> dict[str, dict]:
        space = matter.read_matter_space_view(self.root, now_iso=self.now)
        return {row["object_id"]: row for row in space["objects"]}

    def market_objects(self) -> dict[str, dict]:
        return {
            oid: row for oid, row in self.objects().items()
            if str(oid).startswith("mktobj_")
        }

    def economy(self) -> dict:
        proj = eco_engine.project_v03_ecology(
            self.root, has_subject_capability=True, now_iso=self.now
        )
        return dict(proj["data"]["economy"])

    def stored_economy(self) -> dict:
        state, reason = eco_engine.read_stored_ecology_zero_write(self.root)
        self.assertIsNone(reason)
        return dict(state["economy"])

    def stocked_debits(self) -> list[dict]:
        return [
            row for row in (self.stored_economy().get("ledger_entries") or [])
            if row.get("entry_kind") == "INDEPENDENT_PURCHASE_DEBIT"
        ]

    def stock(self, local_date: str = LOCAL_DATE) -> dict:
        return market_handoff.market_stall_stock(
            self.root,
            stall_code=BOOKMARK,
            local_date=local_date,
            declared_units=outing_view.market_stall_declared_stock(BOOKMARK),
        )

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

    def buy_event(self, wish_id: str, *, decision_id: str) -> dict:
        collected = self.collect()
        event = bridge.v02_v03_round_event_for_selected_candidate(
            collected, f"market_wish:{wish_id}", decision_id=decision_id
        )
        self.assertIsInstance(event, dict)
        return event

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

    def settle(self, event: dict) -> dict:
        return bridge.settle_v02_v03_round_consequences(
            self.root, event, now_iso=self.now
        )

    def pickup_event(self, collected: dict, pickup_ref: str, *, decision_id: str) -> dict:
        event = bridge.v02_v03_round_event_for_selected_candidate(
            collected, pickup_ref, decision_id=decision_id
        )
        self.assertIsInstance(event, dict)
        self.assertEqual(event["action_kind"], "COLLECT_PAID_MARKET_ITEM")
        return event

    def buy_with_confirm_failure(self, wish_id: str) -> dict:
        """Real debit lands; the post-debit claim confirmation write fails once."""

        event = self.buy_event(wish_id, decision_id="rollover-buy-1")
        with mock.patch.object(
            market_handoff,
            "register_market_purchase_claim",
            side_effect=OSError("simulated claim confirmation write failure"),
        ):
            result = self.settle(event)
        self.assertEqual(result["status"], "APPLIED", result)
        return result

    def rollover_wallet(self) -> None:
        """Push the real debit out of the rolling 256-entry ledger window."""

        for index in range(ROLLOVER_TRANSACTIONS):
            body = eco_engine.complete_independent_work(
                self.root,
                job_kind="proofreading_shift",
                work_ref=f"rollover-{index}",
                amount_cents=1,
                operation_key=f"rollover_{index}",
                now_iso=self.now,
            )
            self.assertEqual(body.get("ok"), True, body)

    # ------------------------------------------------------------------
    # 1. 扣款已滚出短账本，凭据仍在：库存不重卖、候选可领、钱货各一份、领取后释放
    # ------------------------------------------------------------------
    def test_01_paid_claim_survives_ledger_rollover_and_hands_over_once(self) -> None:
        self.start_day()
        self.materialise_space()
        wish_id = self.note_wish()
        self.walk(HANDOFF, carry=["canvas_bag"])

        bought = self.buy_with_confirm_failure(wish_id)
        market_wish = bought["details"]["market_wish"]
        self.assertEqual(market_wish["handoff_status"], "pending_confirmation", bought)
        claim_id = market_wish["handoff_claim_id"]
        self.assertTrue(claim_id)

        # 扣款与未完结凭据在同一份钱包状态里；凭据只认钱包操作键。
        economy = self.stored_economy()
        debits = [
            row for row in economy["ledger_entries"]
            if row.get("entry_kind") == "INDEPENDENT_PURCHASE_DEBIT"
        ]
        self.assertEqual(len(debits), 1)
        wallet_key = debits[0]["operation_key"]
        credits = economy.get("market_handoff_credits") or {}
        self.assertIn(wallet_key, credits)
        self.assertEqual(credits[wallet_key]["amount_cents"], BOOKMARK_PRICE)
        self.assertEqual(credits[wallet_key]["transaction_id"], debits[0]["transaction_id"])
        self.assertEqual(credits[wallet_key]["claim_id"], claim_id)

        # 260 笔普通交易把这条扣款挤出短账本；钱仍记在 carry 总额里，明细已不在。
        self.rollover_wallet()
        rolled = self.stored_economy()
        self.assertEqual(self.stocked_debits(), [])
        self.assertNotIn(
            wallet_key,
            [row.get("operation_key") for row in rolled["ledger_entries"]],
        )
        self.assertEqual(
            int((rolled.get("ledger_carry_cents") or {}).get("INDEPENDENT_PURCHASE_DEBIT", 0)),
            BOOKMARK_PRICE,
        )
        # 凭据没有被 256 条窗口或普通交易冲掉。
        self.assertIn(wallet_key, rolled.get("market_handoff_credits") or {})

        # 最后一件仍算已售，不能被第二笔交易重卖。
        self.assertTrue(self.stock()["sold_out"])
        second = self.settle(
            {
                "actor_side": "life_resident",
                "effect_state": "APPLIED",
                "source_ref": f"market_wish:{wish_id}",
                "receipt_ref": "v02v03:test:rollover:second",
                "decision_id": "rollover-second-1",
                "action_kind": "COMMIT_AFFORDABLE_PURCHASE",
                "item_title": "伪造标题不该被采信",
                "price_cents": BOOKMARK_PRICE,
                "verdict": "afford_independently",
                "commit_spend": True,
                "wish_id": wish_id,
                "stall_code": BOOKMARK,
                "operation_key": "rollover_second_op",
            }
        )
        self.assertEqual(second["status"], "MARKET_WISH_KEPT", second)
        self.assertEqual(second["reason_code"], outing_view.MARKET_STALL_SOLD_OUT)
        self.assertEqual(self.stocked_debits(), [])
        self.assertEqual(self.market_objects(), {})

        # 重启后仍按盘上凭据认领：普通候选出现唯一一条，收集本身不派发。
        collected, picks = self.collect_pickups()
        self.assertEqual(len(picks), 1, picks)
        self.assertEqual(picks[0]["source_ref"], f"{PICKUP_PREFIX}{claim_id}")

        picked = self.settle(
            self.pickup_event(collected, picks[0]["source_ref"], decision_id="rollover-pickup-1")
        )
        self.assertEqual(picked["status"], "APPLIED", picked)
        handoff = picked["details"]["market_pickup"]
        self.assertEqual(handoff["status"], "HANDED_OVER", handoff)
        objects = self.market_objects()
        self.assertEqual(list(objects), [handoff["object_id"]])
        self.assertEqual(objects[handoff["object_id"]]["label_cn"], BOOKMARK_LABEL)
        self.assertEqual(objects[handoff["object_id"]]["parent_id"], "canvas_bag")

        # 只有那一笔钱：明细窗口里没有第二次购买，carry 总额仍是 220。
        final = self.stored_economy()
        self.assertEqual(self.stocked_debits(), [])
        self.assertEqual(
            int((final.get("ledger_carry_cents") or {}).get("INDEPENDENT_PURCHASE_DEBIT", 0)),
            BOOKMARK_PRICE,
        )
        # 交接确认后凭据释放，同一 claim 再领不会复制。
        self.assertNotIn(wallet_key, final.get("market_handoff_credits") or {})
        self.assertEqual(
            market_handoff.find_market_claim(self.root, claim_id=claim_id)["status"],
            market_handoff.STATUS_HANDED_OVER,
        )
        again = market_handoff.handoff_market_purchase(
            self.root, claim_id=claim_id, now_iso=self.now
        )
        self.assertEqual(again["status"], "ALREADY_HANDED_OVER", again)
        self.assertEqual(len(self.market_objects()), 1)

    # ------------------------------------------------------------------
    # 2. 同构对照：只有预留、钱包从未扣款，滚多少交易都不可免费领取
    # ------------------------------------------------------------------
    def test_02_unpaid_reservation_stays_free_claimable_after_rollover(self) -> None:
        self.start_day()
        self.materialise_space()
        self.walk(HANDOFF, carry=["canvas_bag"])
        wish_id = self.note_wish()

        reserved = market_handoff.reserve_market_purchase_claim(
            self.root,
            stall_code=BOOKMARK,
            stall_title="纸品小摊",
            wish_id=wish_id,
            goods_title=BOOKMARK_LABEL,
            price_jpy=BOOKMARK_PRICE,
            purchase_operation_key="rollover-unpaid-op",
            wallet_operation_key="rollover-unpaid-op_buy",
            local_date=LOCAL_DATE,
            now_iso=self.now,
            item_kind="keepsake",
            paper_like=True,
            material_units=1,
        )
        claim_id = reserved["claim_id"]

        self.rollover_wallet()

        # 没有扣款就永远没有凭据；库存仍是 1，也没有领取项。
        economy = self.stored_economy()
        self.assertEqual(economy.get("market_handoff_credits") or {}, {})
        self.assertEqual(self.stock()["remaining_units"], 1)
        _collected, picks = self.collect_pickups()
        self.assertEqual(picks, [])
        self.assertEqual(self.market_objects(), {})

        refused = market_handoff.handoff_market_purchase(
            self.root, claim_id=claim_id, now_iso=self.now
        )
        self.assertFalse(refused.get("ok"), refused)
        self.assertEqual(refused["reason_code"], market_handoff.REASON_PAYMENT_UNCONFIRMED)
        self.assertIsNone(refused.get("object_id"))
        self.assertEqual(self.market_objects(), {})
        self.assertEqual(self.stocked_debits(), [])


if __name__ == "__main__":
    unittest.main()
