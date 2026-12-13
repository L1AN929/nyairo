#!/usr/bin/env python3
"""集市小摊真的会售罄：一张商品卡的最后一件只卖一次。

本套件验证「有限库存」这条界线，而不是重做集市：
* 库存只来自目录里的显式声明，绝不从心愿自由文本推定；
* 展示余额、收集候选、问价、构造选择事件都不消耗库存；
* 只有真实付款成功（v03 钱包记下一笔 purchase_transaction_id）才占下该件，
  已付款但还没领取的 claim 同样算已售，不能再卖第二件；
* 第二笔「新购买」即使钱够也被拦在扣款之前，零扣款；
* 同一个旧 Decision 重放不多扣、不多出一件；
* 包满时付款保留原领取资格，之后腾出位置仍能领到同一件；
* 收摊后不会把已付款的那件或任何剩余存货凭空发到家里；
* 未声明库存的旧摊位保持原兼容语义，不宣称所有摊位都有库存。

Run:
    python -B -m unittest tests.test_last_market_item -v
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
HANDOFF = "street_corner"
PICKUP_PREFIX = "market_pickup:"
LOCAL_DATE = "2026-11-24"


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


class LastMarketItemTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="last-market-item-")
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

    def collect(self) -> dict:
        return bridge.collect_v02_v03_loop_candidates(self.root, now_iso=self.now)

    @staticmethod
    def refs(collected: dict, prefix: str = "market_wish:") -> list[str]:
        return [
            str(desc.get("source_ref") or "")
            for desc in (collected.get("descriptors") or {}).values()
            if isinstance(desc, dict)
            and str(desc.get("source_ref") or "").startswith(prefix)
        ]

    @staticmethod
    def descriptor(collected: dict, source_ref: str) -> dict:
        for desc in (collected.get("descriptors") or {}).values():
            if isinstance(desc, dict) and desc.get("source_ref") == source_ref:
                return dict(desc)
        raise AssertionError(f"missing candidate {source_ref!r}")

    @staticmethod
    def held_rows(collected: dict, wish_id: str) -> list[dict]:
        return [
            row
            for row in collected["gating"].get("market_wish_holds") or []
            if row.get("wish_id") == wish_id
        ]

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
            "receipt_ref": f"v02v03:test:last-item:{decision_id}",
            "decision_id": decision_id,
            "action_kind": "COMMIT_AFFORDABLE_PURCHASE",
            "item_title": "伪造标题不该被采信",
            "price_cents": BOOKMARK_PRICE,
            "verdict": "afford_independently",
            "commit_spend": True,
            "wish_id": wish_id,
            "stall_code": BOOKMARK,
            "operation_key": f"market_last_item_{decision_id}",
        }

    def settle(self, event: dict) -> dict:
        return bridge.settle_v02_v03_round_consequences(
            self.root, event, now_iso=self.now
        )

    def collect_pickups(self) -> tuple[dict, list[dict]]:
        collected = self.collect()
        picks = [
            dict(desc)
            for desc in (collected.get("descriptors") or {}).values()
            if isinstance(desc, dict)
            and str(desc.get("source_ref") or "").startswith(PICKUP_PREFIX)
        ]
        return collected, picks

    # ------------------------------------------------------------------
    # 1. 最后一件：只读浏览不消耗，付款成功才占下，第二笔新购买零扣款
    # ------------------------------------------------------------------
    def test_01_last_item_is_reserved_by_a_real_payment_and_never_sold_twice(self) -> None:
        self.start_day()
        self.materialise_space(with_bag=True)
        # 自由文本里的数量不能变成库存：目录声明 1 件就是 1 件。
        wish_id = self.note_wish(memo="想买十件，都想带回家")
        balance_before = self.economy()["available_balance_cents"]

        self.assertEqual(outing_view.market_stall_declared_stock(BOOKMARK), 1)
        self.assertEqual(self.stock()["remaining_units"], 1)

        # 只读浏览：余额、商品卡、问价、构造选择事件都不扣库存、不扣钱。
        collected = self.collect()
        src = f"market_wish:{wish_id}"
        self.assertEqual(self.refs(collected), [src])
        desc = self.descriptor(collected, src)
        self.assertEqual(desc["declared_stock_units"], 1)
        self.assertEqual(desc["stock_remaining_units"], 1)
        self.assertEqual(desc["price_cents"], BOOKMARK_PRICE)
        self.assertIsNotNone(
            outing_view.market_stall_quote(BOOKMARK, LOCAL_DATE)
        )
        selected_event = self.buy_event(collected, wish_id, decision_id="last-item-1")
        self.assertEqual(self.debits(), [])
        self.assertEqual(self.stock()["remaining_units"], 1)
        self.assertEqual(self.market_objects(), {})

        # 站在真开着的摊位前，用同一张商品卡付掉最后一件。
        self.walk(HANDOFF, carry=["canvas_bag"])
        bought = self.settle(selected_event)
        self.assertEqual(bought["status"], "APPLIED", bought)
        market_wish = bought["details"]["market_wish"]
        self.assertEqual(market_wish["materialization"], "physical_object", market_wish)
        self.assertEqual(market_wish["handoff_status"], "handed_over")
        self.assertEqual(len(self.debits()), 1)
        self.assertEqual(
            self.economy()["available_balance_cents"],
            balance_before - BOOKMARK_PRICE,
        )
        # 真交付给同一个人：目录名的书签进了她背着的包。
        objects = self.market_objects()
        self.assertEqual(len(objects), 1)
        delivered = list(objects.values())[0]
        self.assertEqual(delivered["label_cn"], BOOKMARK_LABEL)
        self.assertEqual(delivered["parent_id"], "canvas_bag")
        self.assertTrue(self.stock()["sold_out"])
        self.assertEqual(self.stock()["remaining_units"], 0)

        # 售罄后商品卡不再出现，只留下具名 hold，零扣款。
        after = self.collect()
        self.assertNotIn(src, self.refs(after))
        holds = self.held_rows(after, wish_id)
        self.assertEqual(len(holds), 1, collected["gating"])
        self.assertEqual(holds[0]["reason_code"], outing_view.MARKET_STALL_SOLD_OUT)
        self.assertEqual(holds[0]["remaining_units"], 0)
        self.assertEqual(holds[0]["declared_stock_units"], 1)
        self.assertEqual(holds[0]["debit_jpy"], 0)

        # 第二笔「新购买」即使钱够，也在扣款前被拦下。
        second = self.settle(self.forged_purchase(wish_id, decision_id="last-item-2"))
        self.assertEqual(second["status"], "MARKET_WISH_KEPT", second)
        self.assertEqual(second["reason_code"], outing_view.MARKET_STALL_SOLD_OUT)
        self.assertEqual(second["optimistic_writes"], 0)
        self.assertEqual(len(self.debits()), 1)
        self.assertEqual(
            self.economy()["available_balance_cents"],
            balance_before - BOOKMARK_PRICE,
        )
        self.assertEqual(len(self.market_objects()), 1)

        # 旧 Decision 重放：缓存命中，不第二次扣款、不第二件。
        replay = self.settle(selected_event)
        self.assertTrue(replay.get("already_applied"), replay)
        self.assertEqual(len(self.debits()), 1)
        self.assertEqual(len(self.market_objects()), 1)

    # ------------------------------------------------------------------
    # 2. 已付款尚待领取也算售出；包满保留资格，腾位置后领到同一件
    # ------------------------------------------------------------------
    def test_02_paid_but_uncollected_reserves_the_unit_and_keeps_the_pickup(self) -> None:
        self.start_day()
        self.materialise_space(with_bag=False)
        self.make_full_pouch()
        wish_id = self.note_wish()

        self.walk(HANDOFF, carry=["tiny_pouch"])
        bought = self.settle(
            self.buy_event(self.collect(), wish_id, decision_id="last-full-1")
        )
        market_wish = bought["details"]["market_wish"]
        self.assertEqual(market_wish["materialization"], "awaiting_pickup", bought)
        self.assertEqual(market_wish["handoff_reason_code"], market_handoff.REASON_NO_ROOM)
        claim_id = market_wish["handoff_claim_id"]
        self.assertEqual(len(self.debits()), 1)
        self.assertEqual(self.market_objects(), {})
        # 钱已付、货未到手，但这件已经被她占下。
        self.assertTrue(self.stock()["sold_out"])

        # 已付款待领取时，第二笔新购买同样不能卖第二件。
        second = self.settle(self.forged_purchase(wish_id, decision_id="last-full-2"))
        self.assertEqual(second["status"], "MARKET_WISH_KEPT", second)
        self.assertEqual(second["reason_code"], outing_view.MARKET_STALL_SOLD_OUT)
        self.assertEqual(len(self.debits()), 1)
        self.assertEqual(self.market_objects(), {})

        # 回家换包再走回来：原 claim 仍在，腾出位置后领到的仍是同一件。
        self.walk("home", carry=["tiny_pouch"])
        self.materialise_space(with_bag=True)
        self.walk(HANDOFF, carry=["canvas_bag"])
        collected, picks = self.collect_pickups()
        self.assertEqual(len(picks), 1, picks)
        self.assertEqual(picks[0]["source_ref"], f"{PICKUP_PREFIX}{claim_id}")
        event = bridge.v02_v03_round_event_for_selected_candidate(
            collected, picks[0]["source_ref"], decision_id="last-pickup-1"
        )
        self.assertIsInstance(event, dict)
        picked = self.settle(event)
        self.assertEqual(picked["status"], "APPLIED", picked)
        handoff = picked["details"]["market_pickup"]
        self.assertEqual(handoff["status"], "HANDED_OVER", handoff)
        self.assertEqual(list(self.market_objects()), [handoff["object_id"]])
        self.assertEqual(len(self.debits()), 1)
        self.assertEqual(
            market_handoff.find_market_claim(self.root, claim_id=claim_id)["status"],
            market_handoff.STATUS_HANDED_OVER,
        )

    # ------------------------------------------------------------------
    # 3. 收摊后：不把已付款的那件或剩余存货凭空发到家里
    # ------------------------------------------------------------------
    def test_03_closing_time_delivers_neither_the_paid_item_nor_spare_stock_home(self) -> None:
        self.start_day()
        self.materialise_space(with_bag=True)
        wish_id = self.note_wish()

        # 出门前在家付款：钱已扣，货待领，家里不出现任何物件。
        bought = self.settle(
            self.buy_event(self.collect(), wish_id, decision_id="last-away-1")
        )
        market_wish = bought["details"]["market_wish"]
        self.assertEqual(market_wish["materialization"], "awaiting_pickup", bought)
        claim_id = market_wish["handoff_claim_id"]
        self.assertEqual(self.journey()["current_place_id"], "home")
        self.assertEqual(self.market_objects(), {})
        self.assertEqual(len(self.debits()), 1)

        # 走到真开着的摊位，先有一个领取选项；选好后等到 18:20 再执行。
        self.walk(HANDOFF, carry=["canvas_bag"])
        collected, picks = self.collect_pickups()
        self.assertEqual(len(picks), 1, picks)
        event = bridge.v02_v03_round_event_for_selected_candidate(
            collected, picks[0]["source_ref"], decision_id="last-closed-pickup-1"
        )
        self.assertIsInstance(event, dict)
        self._clock = datetime(2026, 11, 24, 18, 20, tzinfo=TZ8)
        refused = self.settle(event)
        self.assertFalse(refused.get("settled"), refused)
        self.assertEqual(refused["reason_code"], market_handoff.REASON_MARKET_CLOSED)
        self.assertEqual(self.market_objects(), {})
        self.assertEqual(len(self.debits()), 1)
        self.assertEqual(
            market_handoff.find_market_claim(self.root, claim_id=claim_id)["status"],
            market_handoff.STATUS_AWAITING,
        )

        # 收摊后回家：已付款的那件没有被凭空放到家里，剩余库存也不会变成物件。
        self.walk("home", carry=["canvas_bag"])
        self.assertEqual(self.market_objects(), {})
        self.assertTrue(self.stock()["sold_out"])

    # ------------------------------------------------------------------
    # 4. 未声明库存的旧摊位保持原语义；不宣称所有摊位都有库存
    # ------------------------------------------------------------------
    def test_04_undeclared_legacy_stalls_keep_old_semantics(self) -> None:
        # 两个已映射的实物 SKU 明确声明 1 件；其余摊位没有声明。
        self.assertEqual(outing_view.market_stall_declared_stock(BOOKMARK), 1)
        self.assertEqual(outing_view.market_stall_declared_stock("sketch_postcard_rack"), 1)
        for code in ("warm_yuzu_tea_stand", "sea_glass_windchime", "ceramic_chopstick_rest"):
            self.assertIsNone(outing_view.market_stall_declared_stock(code))

        legacy = market_handoff.market_stall_stock(
            self.root,
            stall_code="warm_yuzu_tea_stand",
            local_date=LOCAL_DATE,
            declared_units=None,
        )
        self.assertIsNone(legacy["declared_units"])
        self.assertIsNone(legacy["remaining_units"])
        self.assertFalse(legacy["sold_out"])

        # 只有声明了库存的摊位在商品卡上带 stock_units；旧摊位形状不变。
        by_code = {
            row["stall_code"]: row
            for row in outing_view.market_stalls_for_date(LOCAL_DATE)
        }
        self.assertEqual(by_code[BOOKMARK].get("stock_units"), 1)
        self.assertNotIn("stock_units", by_code["sea_glass_windchime"])
        self.assertNotIn("stock_units", by_code["hand_dyed_coaster"])

        # 未映射的货仍然没有实物模板，库存声明不会把它变成实物。
        self.assertIsNone(outing_view.market_sku_object_template("warm_yuzu_tea_stand"))


if __name__ == "__main__":
    unittest.main()
