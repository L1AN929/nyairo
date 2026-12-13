#!/usr/bin/env python3
"""一个普通下午：出门、在摊位领回已付的纸品、回家、把纸放下，翌日还在。

这不是新功能，也不是新世界。整条链只组合仓库里已经落地的通用能力：

* ``v04_neighborhood_living`` / ``v04_neighborhood_view`` 的真实散步入口
  （她亲自走到街角 ``street_corner``，不是脚本把「已到家」写进状态）；
* ``v02_v03_daily_loop_bridge`` 的普通候选收集与受控选择。付款发生在出门前，
  留下 ``awaiting_pickup``；到了真开着的摊位，领取才作为一条普通候选出现，
  选中才交付（不调用 ``market_handoff.handoff_market_purchase`` 绕过动作）；
* 伙伴用 ``partner_bring_item`` 在她出门时把一张有字的纸留在餐桌；
* 回家后同一套普通候选给出「可以拿起来看看」，选中才读（不调用
  ``READ_INSCRIBED_NOTE`` 绕过动作），不选就留着下次还能看；
* 隔一晚再用官方只读投影重读同一份存档：货还在她放的地方，钱只扣过一次，
  纸条仍由她自己决定看不看。

测试脚本只控制三样东西：测试时钟、天气、以及她选择普通候选的次序。伙伴留字和
她自己的收拾/散步/放置都走既有公开入口，不预写「已到家 / 已领取 / 已读」。

集市与纸条两个权威都读同一条 v0.4 neighborhood journey（``street_corner`` 是
邻居地图里那个坡道街角，不是别的图上的同名地点），所以需要出门的动作和需要
在家的动作不会被同名地点混在一起。

Run:
    python -B -m unittest tests.test_an_ordinary_afternoon_back_home -v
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
NOTE_REF_PREFIX = "v08_matter:read_note:"
NOTE_ID = "partner_note_01"
NOTE_LABEL = "伴侣留下的便条"
NOTE_TEXT = "饭在锅里"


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


class AnOrdinaryAfternoonBackHomeTest(unittest.TestCase):
    """同一人物、同一份临时存档，从出门前一直走到翌日。"""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="ordinary-afternoon-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "phone").mkdir()
        (self.root / "world").mkdir()
        (self.root / "phone" / "v03_ecology.json").write_text(
            json.dumps(_eco_doc(), ensure_ascii=False), encoding="utf8"
        )
        self._clock = datetime(2026, 11, 24, 11, 30, tzinfo=TZ8)

    # -- clock / weather -------------------------------------------------
    def minutes(self, count: int = 10) -> str:
        self._clock = self._clock + timedelta(minutes=count)
        return self._clock.isoformat(timespec="seconds")

    def set_clock(self, iso: str) -> None:
        self._clock = datetime.fromisoformat(iso)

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

    # -- her own ordinary actions ---------------------------------------
    def pack_bag(self) -> None:
        receipt = matter.compose_open_act(
            self.root,
            {
                "intent_cn": "出门前把参考画纸收进帆布挎包",
                "steps": [{
                    "op": "PACK_FOR_OUTING",
                    "carrier_id": "canvas_bag",
                    "item_ids": ["sketch_sheet_01"],
                }],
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

    def place_paper_on_desk(self, object_id: str) -> None:
        receipt = matter.compose_open_act(
            self.root,
            {
                "intent_cn": "先把带回来的纸品暂放在书桌上",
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

    # -- partner, while she is out --------------------------------------
    def leave_note(self, text: str = NOTE_TEXT) -> dict:
        receipt = matter.partner_bring_item(
            self.root,
            {
                "label_cn": NOTE_LABEL,
                "item_kind": "paper",
                "target_parent_id": "dining_table",
                "paper_like": True,
                "inscribed_text_cn": text,
                "object_id": NOTE_ID,
            },
            now_iso=self.minutes(),
        )
        self.assertEqual(receipt["status"], "applied", receipt)
        return receipt

    # -- the declared market wish / paid-but-unclaimed entry -------------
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

    def pay_at_home_and_wait(self) -> tuple[str, int]:
        """出门前已付款：只留一笔真实扣款和一条待领 claim，不造物件。"""

        wish_id = self.note_wish()
        balance_before = self.economy()["available_balance_cents"]
        collected = self.collect()
        event = bridge.v02_v03_round_event_for_selected_candidate(
            collected, f"market_wish:{wish_id}", decision_id="ordinary-buy-1"
        )
        self.assertIsInstance(event, dict)
        bought = self.settle(event)
        self.assertEqual(bought["status"], "APPLIED", bought)
        market_wish = bought["details"]["market_wish"]
        self.assertEqual(market_wish["materialization"], "awaiting_pickup", bought)
        self.assertIsNone(market_wish["materialized_object_id"])
        self.assertEqual(len(self.debits()), 1)
        self.assertEqual(self.market_objects(), {})
        self.assertEqual(
            self.economy()["available_balance_cents"], balance_before - BOOKMARK_PRICE
        )
        return str(market_wish["handoff_claim_id"]), balance_before

    # -- candidate collection / controlled selection ---------------------
    def collect(self) -> dict:
        return bridge.collect_v02_v03_loop_candidates(self.root, now_iso=self.now)

    @staticmethod
    def descriptors(collected: dict) -> list[dict]:
        return [
            dict(desc)
            for desc in (collected.get("descriptors") or {}).values()
            if isinstance(desc, dict)
        ]

    def refs(self, collected: dict, prefix: str) -> list[str]:
        return [
            str(desc.get("source_ref") or "")
            for desc in self.descriptors(collected)
            if str(desc.get("source_ref") or "").startswith(prefix)
        ]

    def settle(self, event: dict) -> dict:
        return bridge.settle_v02_v03_round_consequences(self.root, event, now_iso=self.now)

    def choose(self, collected: dict, source_ref: str, *, decision_id: str) -> dict:
        event = bridge.v02_v03_round_event_for_selected_candidate(
            collected, source_ref, decision_id=decision_id
        )
        self.assertIsInstance(event, dict, source_ref)
        return self.settle(event)

    # -- owner reads (all zero-write, same save on disk) -----------------
    def journey(self) -> dict:
        return v04.project_v04_neighborhood(
            self.root, has_subject_capability=True, now_iso=self.now
        )["data"]["journey"]

    def objects(self) -> dict[str, dict]:
        space = matter.read_matter_space_view(
            self.root, actor_side="subject", now_iso=self.now
        )
        return {row["object_id"]: row for row in space["objects"]}

    def market_objects(self) -> dict[str, dict]:
        return {
            oid: row for oid, row in self.objects().items()
            if str(oid).startswith("mktobj_")
        }

    def note(self) -> dict:
        """她自己的物件视图：未读时只该知道纸还在、上面有字。"""
        return self.objects()[NOTE_ID]

    def author_note(self) -> dict:
        """作者/伙伴原入口：自己写下的字仍应原样可见。"""
        space = matter.read_matter_space_view(
            self.root, actor_side="partner", now_iso=self.now
        )
        return {row["object_id"]: row for row in space["objects"]}[NOTE_ID]

    def stall_stock(self) -> dict:
        return market_handoff.market_stall_stock(
            self.root,
            stall_code=BOOKMARK,
            local_date="2026-11-24",
            declared_units=bridge.outing_places_view.market_stall_declared_stock(BOOKMARK),
        )

    def economy(self) -> dict:
        return dict(
            eco_engine.project_v03_ecology(
                self.root, has_subject_capability=True, now_iso=self.now
            )["data"]["economy"]
        )

    def debits(self) -> list[dict]:
        state, reason = eco_engine.read_stored_ecology_zero_write(self.root)
        self.assertIsNone(reason)
        return [
            row for row in state["economy"]["ledger_entries"]
            if row["entry_kind"] == "INDEPENDENT_PURCHASE_DEBIT"
        ]

    def food_rows(self) -> list[dict]:
        return [
            row for row in self.objects().values()
            if str(row.get("item_kind")) in ("prepared_food", "drink")
        ]

    # ==================================================================
    # 主场景：出门前 → 摊位 → 家桌 → 翌日
    # ==================================================================
    def test_ordinary_afternoon_goes_out_collects_paid_paper_comes_home_and_stays_overnight(self) -> None:
        self.start_day()

        # 出门前：她在家里。包背上，出门前就把那件小物付掉，留成待领。
        self.assertEqual(self.journey()["current_place_id"], "home")
        self.pack_bag()
        claim_id, balance_before = self.pay_at_home_and_wait()
        claim = market_handoff.find_market_claim(self.root, claim_id=claim_id)
        self.assertEqual(claim["status"], market_handoff.STATUS_AWAITING)

        # 同一张商品卡：目录声明最后一件，真实付款成功即占下，待领也算已售。
        # 这里只读库存与候选，不写任何库存字段，也不额外扣款。
        stock = self.stall_stock()
        self.assertEqual(stock["declared_units"], 1, stock)
        self.assertEqual(stock["sold_units"], 1, stock)
        self.assertTrue(stock["sold_out"], stock)
        self.assertEqual(stock["remaining_units"], 0, stock)
        after_pay = self.collect()
        self.assertEqual(self.refs(after_pay, "market_wish:"), [])
        holds = [
            row for row in after_pay["gating"].get("market_wish_holds") or []
            if row.get("stall_code") == BOOKMARK
        ]
        self.assertEqual(len(holds), 1, holds)
        self.assertEqual(holds[0]["reason_code"], "MARKET_STALL_SOLD_OUT")
        self.assertEqual(holds[0]["remaining_units"], 0)
        self.assertEqual(holds[0]["debit_jpy"], 0)
        self.assertEqual(len(self.debits()), 1)

        # 这一路：真的走到街角集市。付款已完成，但货物还没到手上。
        self.walk(HANDOFF, carry=["canvas_bag"])
        self.assertEqual(self.journey()["current_place_id"], HANDOFF)
        self.assertEqual(self.market_objects(), {})

        # 伙伴在她外出时，把一张有字的纸留在家里餐桌。
        self.leave_note(NOTE_TEXT)
        away_note = self.note()
        self.assertEqual(away_note["note_read_state"], "unread")
        self.assertIsNone(away_note["inscribed_text_cn"])
        self.assertNotIn(
            NOTE_TEXT,
            json.dumps(away_note, ensure_ascii=False, default=str),
        )
        self.assertIsNone(away_note.get("subject_note_read_at"))
        self.assertIsNone(away_note.get("subject_note_looked_at"))
        # 作者原入口仍有原文：被遮蔽的是她的未知，不是伙伴写下的字。
        self.assertEqual(self.author_note()["inscribed_text_cn"], NOTE_TEXT)

        # 站在摊位前：普通候选里只有「把已付的那件领回来」。
        collected = self.collect()
        picks = self.refs(collected, PICKUP_PREFIX)
        self.assertEqual(len(picks), 1, picks)
        self.assertEqual(picks[0], f"{PICKUP_PREFIX}{claim_id}")
        # 候选收集本身不派发货物；人在外也看不见家里那张纸。
        self.assertEqual(self.market_objects(), {})
        self.assertEqual(self.refs(collected, NOTE_REF_PREFIX), [])
        pickup_ref = picks[0]
        pickup_event = bridge.v02_v03_round_event_for_selected_candidate(
            collected, pickup_ref, decision_id="ordinary-pickup-1"
        )
        self.assertEqual(pickup_event["action_kind"], "COLLECT_PAID_MARKET_ITEM")
        self.assertNotIn("price_cents", pickup_event)

        # 受控选择：她选择领取。选中才交付，领取不再扣钱。
        picked = self.settle(pickup_event)
        self.assertEqual(picked["status"], "APPLIED", picked)
        handoff = picked["details"]["market_pickup"]
        self.assertEqual(handoff["status"], "HANDED_OVER", handoff)
        object_id = handoff["object_id"]
        self.assertTrue(object_id)
        self.assertEqual(self.market_objects()[object_id]["parent_id"], "canvas_bag")
        self.assertTrue(self.market_objects()[object_id]["carried_on_journey"])
        self.assertEqual(len(self.debits()), 1)
        self.assertEqual(
            self.economy()["available_balance_cents"], balance_before - BOOKMARK_PRICE
        )

        # 带着真货走回家。
        self.walk("home", carry=["canvas_bag"])
        self.assertEqual(self.journey()["current_place_id"], "home")

        # 刚回家：先是纸品暂放书桌，也先看到餐桌那张纸的可选一眼。
        self.place_paper_on_desk(object_id)
        self.assertEqual(self.objects()[object_id]["parent_id"], "home_desk")
        self.assertFalse(self.objects()[object_id]["carried_on_journey"])

        collected_home = self.collect()
        note_refs = self.refs(collected_home, NOTE_REF_PREFIX)
        self.assertEqual(len(note_refs), 1, note_refs)
        # 候选只提供「可以看看」，不替她读正文。
        self.assertNotIn(
            NOTE_TEXT,
            json.dumps(self.descriptors(collected_home), ensure_ascii=False, default=str),
        )
        # 放下纸品不会把纸条的再看机会弄丢。
        self.assertEqual(self.refs(self.collect(), NOTE_REF_PREFIX), [note_refs[0]])
        self.assertEqual(self.note()["note_read_state"], "unread")
        self.assertIsNone(self.note()["inscribed_text_cn"])

        # 她选择先不看：不选中，纸还是未读，过一会儿再看仍在。
        self.minutes(30)
        declined = self.collect()
        self.assertEqual(self.refs(declined, NOTE_REF_PREFIX), [note_refs[0]])
        self.assertEqual(self.note()["note_read_state"], "unread")
        self.assertIsNone(self.note()["inscribed_text_cn"])
        self.assertIsNone(self.note().get("subject_note_read_at"))
        self.assertEqual(self.food_rows(), [])

        # ---------------- 隔一晚，重读同一份存档 ----------------
        balance_before_night = self.economy()["available_balance_cents"]
        self.set_clock("2026-11-25T08:30:00+08:00")

        # 同件货仍在她放的地方：同一个 object_id，书桌上，没有又被带走。
        overnight_objects = self.objects()
        same = overnight_objects[object_id]
        self.assertEqual(same["parent_id"], "home_desk")
        self.assertEqual(same["label_cn"], BOOKMARK_LABEL)
        self.assertFalse(same["carried_on_journey"])
        self.assertFalse(same["held_by"])
        self.assertEqual(len(self.market_objects()), 1)
        self.assertEqual(self.journey()["current_place_id"], "home")

        # 钱只扣过一次，过夜也不变。
        self.assertEqual(len(self.debits()), 1)
        self.assertEqual(self.debits()[0]["amount_cents"], BOOKMARK_PRICE)
        self.assertEqual(
            self.economy()["available_balance_cents"], balance_before_night
        )
        self.assertEqual(balance_before_night, balance_before - BOOKMARK_PRICE)

        # 她昨晚没看，纸条仍原样在餐桌上，仍可看；未读时她只知道纸上有字，
        # 正文不进入她自己的视图；作者原入口仍有自己写下的那句。
        self.assertEqual(self.note()["note_read_state"], "unread")
        self.assertIsNone(self.note()["inscribed_text_cn"])
        self.assertNotIn(
            NOTE_TEXT,
            json.dumps(self.note(), ensure_ascii=False, default=str),
        )
        self.assertEqual(self.author_note()["inscribed_text_cn"], NOTE_TEXT)
        self.assertIsNone(self.note().get("proposed_use"))
        self.assertEqual(self.food_rows(), [])

        # 翌日早上再看：仍是那条普通候选，选中才读到伙伴写的原话。
        morning = self.collect()
        morning_refs = self.refs(morning, NOTE_REF_PREFIX)
        self.assertEqual(len(morning_refs), 1, morning_refs)
        self.assertNotIn(
            NOTE_TEXT,
            json.dumps(self.descriptors(morning), ensure_ascii=False, default=str),
        )
        object_ids_before = set(self.objects())
        read = self.choose(morning, morning_refs[0], decision_id="ordinary-note-read-1")
        self.assertEqual(read["status"], "APPLIED", read)
        step = read["details"]["v08_matter_act"]["step_results"][0]
        self.assertEqual(step["op"], "READ_INSCRIBED_NOTE")
        self.assertEqual(step["text_cn"], NOTE_TEXT)
        self.assertTrue(step["first_read"])
        self.assertTrue(step["read_complete"])
        self.assertEqual(step["note_read_state"], "read")

        # 纸上的字没有生成一顿饭，也没有替她接任务；纸本身和货都没动。
        self.assertEqual(self.food_rows(), [])
        self.assertEqual(set(self.objects()), object_ids_before)
        self.assertEqual(self.note()["note_read_state"], "read")
        self.assertEqual(self.note()["inscribed_text_cn"], NOTE_TEXT)
        self.assertIsNone(self.note().get("proposed_use"))
        self.assertEqual(self.objects()[object_id]["parent_id"], "home_desk")
        self.assertEqual(len(self.debits()), 1)
        # 看过一次就不再反复提醒。
        self.assertEqual(self.refs(self.collect(), NOTE_REF_PREFIX), [])

        print(
            "ordinary-afternoon: 出门前(home, 已付待领)"
            f" → 摊位({HANDOFF}, 普通候选领出 {object_id})"
            f" → 家桌(home_desk, 纸品暂放, 纸条可选未读)"
            f" → 翌日(home_desk 原样, 扣款 1 笔, 纸条读后仍不生成饭)"
        )

    # ==================================================================
    # 短对照：出门、领取、但不回家。纸条仍是未读，货仍在她随身的包里。
    # ==================================================================
    def test_control_not_coming_home_keeps_note_unread_and_goods_carried(self) -> None:
        self.start_day()
        self.pack_bag()
        _claim_id, balance_before = self.pay_at_home_and_wait()

        self.walk(HANDOFF, carry=["canvas_bag"])
        self.leave_note(NOTE_TEXT)

        collected = self.collect()
        pickup_refs = self.refs(collected, PICKUP_PREFIX)
        self.assertEqual(len(pickup_refs), 1, pickup_refs)
        picked = self.choose(collected, pickup_refs[0], decision_id="control-pickup-1")
        self.assertEqual(picked["status"], "APPLIED", picked)
        object_id = picked["details"]["market_pickup"]["object_id"]

        # 她没回家，转去河边；一晚过去仍在外面。
        self.walk("riverside", carry=["canvas_bag"])
        self.set_clock("2026-11-25T08:30:00+08:00")
        self.assertEqual(self.journey()["current_place_id"], "riverside")

        # 不在家就看不到餐桌那张纸，也不会被读；货仍在随身的包里。
        outside = self.collect()
        self.assertEqual(self.refs(outside, NOTE_REF_PREFIX), [])
        self.assertEqual(self.note()["note_read_state"], "unread")
        self.assertIsNone(self.note()["inscribed_text_cn"])
        self.assertIsNone(self.note().get("subject_note_read_at"))
        self.assertEqual(self.author_note()["inscribed_text_cn"], NOTE_TEXT)
        carried = self.objects()[object_id]
        self.assertEqual(carried["parent_id"], "canvas_bag")
        self.assertTrue(carried["carried_on_journey"])
        self.assertEqual(len(self.debits()), 1)
        self.assertEqual(
            self.economy()["available_balance_cents"], balance_before - BOOKMARK_PRICE
        )
        self.assertEqual(self.food_rows(), [])


if __name__ == "__main__":
    unittest.main()
