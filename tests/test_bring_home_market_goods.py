#!/usr/bin/env python3
"""集市买到的实物：在街角节令集市亲手接过、带回家、放到桌上。

v0.2 的 ``market_wish`` 已按当天真实标价扣款，但过去只留下 ``receipt_only`` 回执。
本套件走一条真实用户路径：声明式 SKU 模板只覆盖能诚实交接的纸品（书签/明信片），
货物必须在世界真实可到达的街角节令集市、在它自己推导的 active 窗口里交到手上或
她真的带出门的容器里；人不在场、集市没开、没有空容器时只保留“已付款、待领取”，
绝不把东西放到远方的家桌上。同一决策重放、交付失败后再领都不重扣、不复制。

未映射的旧 SKU 仍走仅回执交付，作为旧路径对照保留。

Run:
    python -B -m unittest tests.test_bring_home_market_goods -v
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
TEA = "warm_yuzu_tea_stand"
TEA_PRICE = 280
HANDOFF = "street_corner"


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


class BringHomeMarketGoodsTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="bring-home-market-")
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

    # -- wish / buy through the real daily-loop entries ------------------
    def note_wish(
        self,
        stall_code: str = BOOKMARK,
        *,
        budget_cap_jpy: int = 600,
        memo: str = "集市上看到的小物",
        now_iso: str = "2026-11-24T09:00:00+08:00",
    ) -> str:
        state, _reason = outing_view.read_routes_market_state(self.root)
        state, wish, _changed = outing_view.apply_note_market_wish(
            state,
            stall_code=stall_code,
            memo=memo,
            budget_cap_jpy=budget_cap_jpy,
            budget_supplied=True,
            shared=False,
            now_iso=now_iso,
        )
        outing_view.write_routes_market_state(self.root, state)
        return str(wish["wish_id"])

    def buy(self, wish_id: str, *, decision_id: str) -> dict:
        collected = bridge.collect_v02_v03_loop_candidates(self.root, now_iso=self.now)
        src = f"market_wish:{wish_id}"
        event = bridge.v02_v03_round_event_for_selected_candidate(
            collected, src, decision_id=decision_id
        )
        self.assertIsInstance(event, dict)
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

    # ------------------------------------------------------------------
    # 1. 真实路径：走到街角集市买下、接过唯一纸品、带回家放到桌上
    # ------------------------------------------------------------------
    def test_01_buy_at_stall_hands_over_one_real_object_and_places_it_home(self) -> None:
        self.start_day()
        self.materialise_space(with_bag=True)
        wish_id = self.note_wish(memo="想买一张海边的明信片")
        balance_before = self.economy()["available_balance_cents"]

        self.walk(HANDOFF, carry=["canvas_bag"])
        self.assertEqual(self.journey()["current_place_id"], HANDOFF)

        event = self.buy(wish_id, decision_id="market-real-1")
        bought = self.settle(event)
        self.assertEqual(bought["status"], "APPLIED", bought)
        mw = bought["details"]["market_wish"]
        self.assertTrue(mw["sku_handoff_mapped"])
        self.assertEqual(mw["materialization"], "physical_object", bought)
        self.assertEqual(mw["debit_jpy"], BOOKMARK_PRICE)
        self.assertEqual(mw["wallet_currency"], "JPY")
        self.assertEqual(mw["handoff_place_id"], HANDOFF)
        self.assertEqual(mw["handoff_status"], "handed_over")
        object_id = mw["materialized_object_id"]
        self.assertTrue(object_id)
        self.assertEqual(mw["handoff_carrier_id"], "canvas_bag")

        # Exactly one real object, made from the catalogue SKU, not from her memo.
        market_objs = self.market_objects()
        self.assertEqual(list(market_objs), [object_id])
        obj = market_objs[object_id]
        self.assertEqual(obj["label_cn"], BOOKMARK_LABEL)
        self.assertNotIn("明信片", obj["label_cn"])
        self.assertEqual(obj["parent_id"], "canvas_bag")
        self.assertTrue(obj["carried_on_journey"])
        self.assertEqual(obj["item_kind"], "paper")

        # One wallet, one debit at the live quote.
        self.assertEqual(len(self.debits()), 1)
        self.assertEqual(self.debits()[0]["amount_cents"], BOOKMARK_PRICE)
        self.assertEqual(
            self.economy()["available_balance_cents"], balance_before - BOOKMARK_PRICE
        )
        claim = market_handoff.find_market_claim(self.root, claim_id=mw["handoff_claim_id"])
        self.assertEqual(claim["status"], market_handoff.STATUS_HANDED_OVER)
        self.assertEqual(claim["transaction_id"], self.debits_receipt_tx())

        # Same Decision replay: cached no-op, no second charge, no second object.
        replay = self.settle(event)
        self.assertTrue(replay.get("already_applied"), replay)
        self.assertEqual(len(self.debits()), 1)
        self.assertEqual(len(self.market_objects()), 1)
        self.assertEqual(
            self.economy()["available_balance_cents"], balance_before - BOOKMARK_PRICE
        )

        # Carry it home and actually put it on the desk.
        self.walk("home", carry=["canvas_bag"])
        self.assertEqual(self.journey()["current_place_id"], "home")
        self.place_on_desk(object_id)
        final = self.objects()[object_id]
        self.assertEqual(final["parent_id"], "home_desk")
        self.assertFalse(final["carried_on_journey"])
        self.assertFalse(final["held_by"])
        self.assertEqual(final["label_cn"], BOOKMARK_LABEL)
        self.assertEqual(len(self.market_objects()), 1)

        # Claiming again after the fact is a no-op, never a duplicate.
        again = market_handoff.handoff_market_purchase(
            self.root, claim_id=mw["handoff_claim_id"], now_iso=self.now
        )
        self.assertEqual(again["status"], "ALREADY_HANDED_OVER", again)
        self.assertTrue(again["no_new_object"])
        self.assertEqual(len(self.market_objects()), 1)
        self.assertEqual(len(self.debits()), 1)

    def debits_receipt_tx(self) -> str:
        state, _reason = eco_engine.read_stored_ecology_zero_write(self.root)
        row = next(
            r for r in state["economy"]["ledger_entries"]
            if r["entry_kind"] == "INDEPENDENT_PURCHASE_DEBIT"
        )
        return str(row["transaction_id"])

    # ------------------------------------------------------------------
    # 2. 人不在场：付款留下可领状态，绝不在远处的家桌上生成
    # ------------------------------------------------------------------
    def test_02_paid_away_waits_for_pickup_and_never_spawns_at_home(self) -> None:
        self.start_day()
        self.materialise_space(with_bag=True)
        wish_id = self.note_wish()
        balance_before = self.economy()["available_balance_cents"]

        # She is at home, not at the market.
        self.assertEqual(self.journey()["current_place_id"], "home")
        event = self.buy(wish_id, decision_id="market-away-1")
        bought = self.settle(event)
        self.assertEqual(bought["status"], "APPLIED", bought)
        mw = bought["details"]["market_wish"]
        self.assertEqual(mw["materialization"], "awaiting_pickup", bought)
        self.assertIsNone(mw["materialized_object_id"])
        self.assertEqual(mw["handoff_reason_code"], market_handoff.REASON_NOT_AT_STALL)
        self.assertEqual(len(self.debits()), 1)
        self.assertEqual(self.economy()["available_balance_cents"],
                         balance_before - BOOKMARK_PRICE)
        # Paid is not "in hand": nothing exists anywhere, and the desk is untouched.
        self.assertEqual(self.market_objects(), {})
        self.assertFalse(any(
            row.get("parent_id") == "home_desk" and row.get("label_cn") == BOOKMARK_LABEL
            for row in self.objects().values()
        ))
        claim_id = mw["handoff_claim_id"]
        self.assertEqual(
            market_handoff.find_market_claim(self.root, claim_id=claim_id)["status"],
            market_handoff.STATUS_AWAITING,
        )
        # Walking to the market in person is still impossible to fake from home.
        blocked = market_handoff.handoff_market_purchase(
            self.root, claim_id=claim_id, now_iso=self.now
        )
        self.assertFalse(blocked["ok"])
        self.assertEqual(blocked["reason_code"], market_handoff.REASON_NOT_AT_STALL)
        self.assertEqual(self.market_objects(), {})

        # Real walk, real hand-over -- still one debit, exactly one object.
        self.walk(HANDOFF, carry=["canvas_bag"])
        handed = market_handoff.handoff_market_purchase(
            self.root, claim_id=claim_id, now_iso=self.now
        )
        self.assertTrue(handed["ok"], handed)
        self.assertEqual(handed["status"], "HANDED_OVER")
        self.assertEqual(len(self.debits()), 1)
        self.assertEqual(len(self.market_objects()), 1)
        self.assertEqual(self.market_objects()[handed["object_id"]]["parent_id"], "canvas_bag")

        # Re-claiming the same paid goods never copies the object.
        again = market_handoff.handoff_market_purchase(
            self.root, claim_id=claim_id, now_iso=self.now
        )
        self.assertEqual(again["status"], "ALREADY_HANDED_OVER")
        self.assertEqual(len(self.market_objects()), 1)
        self.assertEqual(len(self.debits()), 1)

    # ------------------------------------------------------------------
    # 3. 手里/包里没地方：不生成，保留可领；补给容器后再领仍只有一件
    # ------------------------------------------------------------------
    def test_03_no_free_container_keeps_claim_then_reclaim_is_single(self) -> None:
        self.start_day()
        self.materialise_space(with_bag=False)
        wish_id = self.note_wish()
        balance_before = self.economy()["available_balance_cents"]

        # Walk out empty-handed; the market is open but there is nowhere to put it.
        self.walk(HANDOFF, carry=[])
        event = self.buy(wish_id, decision_id="market-nobag-1")
        bought = self.settle(event)
        self.assertEqual(bought["status"], "APPLIED", bought)
        mw = bought["details"]["market_wish"]
        self.assertEqual(mw["materialization"], "awaiting_pickup", bought)
        self.assertEqual(mw["handoff_reason_code"], market_handoff.REASON_NO_CARRIER)
        self.assertIsNone(mw["materialized_object_id"])
        self.assertEqual(self.market_objects(), {})
        self.assertEqual(len(self.debits()), 1)
        self.assertEqual(self.economy()["available_balance_cents"],
                         balance_before - BOOKMARK_PRICE)
        claim_id = mw["handoff_claim_id"]

        # Still no bag: a second attempt refuses again without charging or making anything.
        refused = market_handoff.handoff_market_purchase(
            self.root, claim_id=claim_id, now_iso=self.now
        )
        self.assertFalse(refused["ok"])
        self.assertEqual(refused["reason_code"], market_handoff.REASON_NO_CARRIER)
        self.assertEqual(self.market_objects(), {})
        self.assertEqual(len(self.debits()), 1)

        # Go home, pack a real bag, walk back, and claim the already-paid goods.
        self.walk("home", carry=[])
        self.materialise_space(with_bag=True)
        self.walk(HANDOFF, carry=["canvas_bag"])
        handed = market_handoff.handoff_market_purchase(
            self.root, claim_id=claim_id, now_iso=self.now
        )
        self.assertTrue(handed["ok"], handed)
        self.assertEqual(handed["status"], "HANDED_OVER")
        self.assertEqual(len(self.market_objects()), 1)
        self.assertEqual(len(self.debits()), 1)
        self.assertEqual(self.economy()["available_balance_cents"],
                         balance_before - BOOKMARK_PRICE)

    # ------------------------------------------------------------------
    # 3b. 容器满了：同样不生成、保留可领，不扣第二笔
    # ------------------------------------------------------------------
    def test_07_full_container_refuses_with_no_room_and_no_object(self) -> None:
        self.start_day()
        self.materialise_space(with_bag=False)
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
        wish_id = self.note_wish()
        balance_before = self.economy()["available_balance_cents"]

        self.walk(HANDOFF, carry=["tiny_pouch"])
        event = self.buy(wish_id, decision_id="market-fullbag-1")
        bought = self.settle(event)
        mw = bought["details"]["market_wish"]
        self.assertEqual(mw["materialization"], "awaiting_pickup", bought)
        self.assertEqual(mw["handoff_reason_code"], market_handoff.REASON_NO_ROOM)
        self.assertIsNone(mw["materialized_object_id"])
        self.assertEqual(self.market_objects(), {})
        self.assertEqual(len(self.debits()), 1)
        self.assertEqual(self.economy()["available_balance_cents"],
                         balance_before - BOOKMARK_PRICE)

        again = market_handoff.handoff_market_purchase(
            self.root, claim_id=mw["handoff_claim_id"], now_iso=self.now
        )
        self.assertFalse(again["ok"])
        self.assertEqual(again["reason_code"], market_handoff.REASON_NO_ROOM)
        self.assertEqual(self.market_objects(), {})
        self.assertEqual(len(self.debits()), 1)

    # ------------------------------------------------------------------
    # 4. 集市没开：可付款但保留可领，绝不在摊位/家里伪造实物
    # ------------------------------------------------------------------
    def test_04_closed_market_window_keeps_claim_without_an_object(self) -> None:
        self.start_day()
        self.materialise_space(with_bag=True)
        wish_id = self.note_wish()
        balance_before = self.economy()["available_balance_cents"]

        # Arrive at the street corner after 18:00: only residual traces remain.
        self._clock = datetime(2026, 11, 24, 18, 20, tzinfo=TZ8)
        self.walk(HANDOFF, carry=["canvas_bag"])
        festival = v04.project_v04_neighborhood(
            self.root, has_subject_capability=True, now_iso=self.now
        )["data"]["public_life"]["seasonal_festival"]
        self.assertNotEqual(festival["phase"], "active")

        event = self.buy(wish_id, decision_id="market-closed-1")
        bought = self.settle(event)
        mw = bought["details"]["market_wish"]
        self.assertEqual(mw["materialization"], "awaiting_pickup", bought)
        self.assertEqual(mw["handoff_reason_code"], market_handoff.REASON_MARKET_CLOSED)
        self.assertIsNone(mw["materialized_object_id"])
        self.assertEqual(self.market_objects(), {})
        self.assertEqual(len(self.debits()), 1)
        self.assertEqual(self.economy()["available_balance_cents"],
                         balance_before - BOOKMARK_PRICE)

        claim_id = mw["handoff_claim_id"]
        again = market_handoff.handoff_market_purchase(
            self.root, claim_id=claim_id, now_iso=self.now
        )
        self.assertFalse(again["ok"])
        self.assertEqual(again["reason_code"], market_handoff.REASON_MARKET_CLOSED)
        self.assertEqual(self.market_objects(), {})
        self.assertEqual(len(self.debits()), 1)

    # ------------------------------------------------------------------
    # 5. 未声明实物映射的旧 SKU：仍是仅回执，不凭空造货
    # ------------------------------------------------------------------
    def test_05_unmapped_sku_stays_receipt_only(self) -> None:
        # 2026-11-12 opens warm_yuzu_tea_stand at the real street-corner festival.
        self._clock = datetime(2026, 11, 12, 11, 30, tzinfo=TZ8)
        self.start_day()
        self.materialise_space(with_bag=True)
        wish_id = self.note_wish(
            TEA, budget_cap_jpy=600, memo="想喝一杯热的",
            now_iso="2026-11-12T09:00:00+08:00",
        )
        balance_before = self.economy()["available_balance_cents"]
        self.walk(HANDOFF, carry=["canvas_bag"])

        event = self.buy(wish_id, decision_id="market-tea-1")
        bought = self.settle(event)
        self.assertEqual(bought["status"], "APPLIED", bought)
        mw = bought["details"]["market_wish"]
        self.assertFalse(mw["sku_handoff_mapped"])
        self.assertEqual(mw["delivery_channel"], "v03_ecology.wallet_receipt_only")
        self.assertEqual(mw["materialization"], "receipt_only")
        self.assertIsNone(mw["materialized_object_id"])
        self.assertNotIn("handoff_claim_id", mw)
        self.assertEqual(self.market_objects(), {})
        self.assertEqual(market_handoff.market_handoff_status(self.root), [])
        self.assertEqual(len(self.debits()), 1)
        self.assertEqual(self.debits()[0]["amount_cents"], TEA_PRICE)
        self.assertEqual(self.economy()["available_balance_cents"],
                         balance_before - TEA_PRICE)

    # ------------------------------------------------------------------
    # 6. 模板是声明式的：换掉目录商品名，物件名随之换；未映射仍为 None
    # ------------------------------------------------------------------
    def test_06_template_is_declarative_and_rename_follows_catalogue(self) -> None:
        tpl = outing_view.market_sku_object_template(BOOKMARK)
        self.assertEqual(tpl["label_cn"], BOOKMARK_LABEL)
        self.assertEqual(tpl["item_kind"], "paper")
        renamed = outing_view.market_sku_object_template(
            BOOKMARK, goods_title="压花书签（新名字）"
        )
        self.assertEqual(renamed["label_cn"], "压花书签（新名字）")
        self.assertEqual(renamed["item_kind"], "paper")
        self.assertIsNone(outing_view.market_sku_object_template(TEA))


if __name__ == "__main__":
    unittest.main()
