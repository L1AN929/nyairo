#!/usr/bin/env python3
"""Market wish buys at the stall's real declarative quote, not at her budget cap.

The v0.2 festival market stores a wish as ``(stall_code, budget_cap_jpy)``.  The
cap is only her upper bound.  A daily buy may spend *today's* quoted price for
that stall, and only when the stall is actually one of the three open slots and
the price is within the cap.  A closed stall, a missing quote, or a price above
the cap keeps the wish with zero debit.

Run:
    python3 -B -m unittest tests.test_market_wish_actual_quote -v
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
    str(ROOT / "components" / "world" / "service"),
    str(ROOT / "components" / "phone"),
):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

import v02_v03_daily_loop_bridge as bridge  # noqa: E402
from components.phone import market_handoff  # noqa: E402
from components.phone import outing_places_view as outing_view  # noqa: E402
from components.world.scripts import v03_economy_illness_bridge as eco_engine  # noqa: E402

T0 = "2026-11-15T09:00:00+08:00"
T_NEXT_DAY = "2026-11-16T09:00:00+08:00"
ECO_SCHEMA = "v03.ecology.bridge.v1"

# 2026-11-15 opens: pressed_leaf_bookmark ¥220, sea_glass_windchime ¥540,
# hand_dyed_coaster ¥450.  sketch_postcard_rack is closed that day.
OPEN_STALL = "pressed_leaf_bookmark"
OPEN_STALL_QUOTE = 220
CLOSED_STALL = "sketch_postcard_rack"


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


def _economy(root: Path, now_iso: str = T0) -> dict:
    proj = eco_engine.project_v03_ecology(
        root, has_subject_capability=True, now_iso=now_iso
    )
    return dict(proj["data"]["economy"])


def _debits(root: Path) -> list[dict]:
    state, reason = eco_engine.read_stored_ecology_zero_write(root)
    assert reason is None, reason
    return [
        row
        for row in state["economy"]["ledger_entries"]
        if row["entry_kind"] == "INDEPENDENT_PURCHASE_DEBIT"
    ]


class MarketWishActualQuoteTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="market-wish-quote-")
        self.root = Path(self._tmp.name)
        (self.root / "phone").mkdir()
        (self.root / "phone" / "v03_ecology.json").write_text(
            json.dumps(_eco_doc(), ensure_ascii=False), encoding="utf8"
        )

    def tearDown(self) -> None:
        self._tmp.cleanup()

    # -- formal owner entry used by the phone POST -------------------------------
    def note_wish(
        self,
        *,
        stall_code: str = OPEN_STALL,
        budget_cap_jpy: int = 600,
        memo: str = "集市上看到的小物",
        now_iso: str = "2026-11-14T15:00:00+08:00",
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

    def read_wish(self, wish_id: str) -> dict | None:
        state, reason = outing_view.read_routes_market_state(self.root)
        self.assertIsNone(reason)
        return next(
            (w for w in state["market_wishes"] if w["wish_id"] == wish_id), None
        )

    @staticmethod
    def source_refs(collected: dict) -> set[str]:
        return {
            str(desc.get("source_ref") or "")
            for desc in collected.get("descriptors", {}).values()
        }

    @staticmethod
    def descriptor(collected: dict, source_ref: str) -> dict:
        for desc in collected.get("descriptors", {}).values():
            if desc.get("source_ref") == source_ref:
                return desc
        raise AssertionError(f"missing candidate {source_ref!r}")

    @staticmethod
    def held_rows(collected: dict, wish_id: str) -> list[dict]:
        return [
            row
            for row in collected["gating"].get("market_wish_holds") or []
            if row.get("wish_id") == wish_id
        ]

    def forged_event(
        self,
        wish_id: str,
        *,
        price_cents: int,
        stall_code: str = OPEN_STALL,
        decision_id: str = "quote-1",
        operation_key: str = "market_quote_test",
    ) -> dict:
        return {
            "actor_side": "life_resident",
            "effect_state": "APPLIED",
            "source_ref": f"market_wish:{wish_id}",
            "receipt_ref": f"v02v03:test:{wish_id}",
            "decision_id": decision_id,
            "action_kind": "COMMIT_AFFORDABLE_PURCHASE",
            "item_title": "伪造的标题不该被采信",
            "price_cents": price_cents,
            "verdict": "afford_independently",
            "commit_spend": True,
            "wish_id": wish_id,
            "stall_code": stall_code,
            "operation_key": operation_key,
        }

    # ---------------------------------------------------------------------------
    def test_01_open_stall_below_cap_charges_actual_quote_and_replays_free(self) -> None:
        wish_id = self.note_wish(budget_cap_jpy=600)
        balance_after_wish = _economy(self.root)["available_balance_cents"]

        # Reading the wish block and collecting are free (zero-write).
        state, reason = outing_view.read_routes_market_state(self.root)
        self.assertIsNone(reason)
        outing_view.routes_market_block(
            state=state,
            state_reason=None,
            world_places=outing_view.classify_world_places(()),
            world_available=True,
            world_reason=None,
            album_readability={},
            wallet={"wallet_status": "available", "balance_jpy": balance_after_wish,
                    "reason_code": None},
            local_date="2026-11-15",
            subject_view=True,
        )
        collected = bridge.collect_v02_v03_loop_candidates(self.root, now_iso=T0)

        src = f"market_wish:{wish_id}"
        self.assertIn(src, self.source_refs(collected))
        desc = self.descriptor(collected, src)
        self.assertEqual(desc["price_cents"], OPEN_STALL_QUOTE)
        self.assertEqual(desc["budget_cap_jpy"], 600)
        self.assertEqual(desc["item_title"], "压花叶脉书签")
        self.assertEqual(desc["quote_price_jpy"], OPEN_STALL_QUOTE)
        self.assertEqual(desc["quote_source"],
                         outing_view.MARKET_WISH_QUOTE_SOURCE)
        self.assertEqual(
            _economy(self.root)["available_balance_cents"], balance_after_wish
        )

        event = bridge.v02_v03_round_event_for_selected_candidate(
            collected, src, decision_id="quote-buy-1"
        )
        self.assertIsInstance(event, dict)
        bought = bridge.settle_v02_v03_round_consequences(
            self.root, event, now_iso=T0
        )
        self.assertEqual(bought["status"], "APPLIED", bought)
        self.assertEqual(
            _economy(self.root)["available_balance_cents"],
            balance_after_wish - OPEN_STALL_QUOTE,
        )
        debits = _debits(self.root)
        self.assertEqual(len(debits), 1)
        self.assertEqual(debits[0]["amount_cents"], OPEN_STALL_QUOTE)
        self.assertEqual(debits[0]["item_title"], "压花叶脉书签")

        mw = bought["details"]["market_wish"]
        self.assertEqual(mw["quote_price_jpy"], OPEN_STALL_QUOTE)
        self.assertEqual(mw["budget_cap_jpy"], 600)
        self.assertEqual(mw["debit_jpy"], OPEN_STALL_QUOTE)
        self.assertEqual(mw["wallet_currency"], "JPY")
        # A mapped paper SKU is a paid, claimable real object -- not a receipt-only
        # ghost.  This fixture has no v0.8 matter space and she is not at the
        # street-corner market, so nothing may be materialised yet.
        self.assertTrue(mw["sku_handoff_mapped"])
        self.assertEqual(mw["materialization"], "awaiting_pickup")
        self.assertIsNone(mw["materialized_object_id"])
        self.assertEqual(mw["handoff_status"], "awaiting_pickup")
        self.assertTrue(mw["handoff_claim_id"])
        claim = market_handoff.find_market_claim(
            self.root, claim_id=mw["handoff_claim_id"]
        )
        self.assertIsNotNone(claim)
        self.assertEqual(claim["status"], market_handoff.STATUS_AWAITING)
        self.assertEqual(len(market_handoff.market_handoff_status(self.root)), 1)

        # Same Decision replay: cached no-op, no second debit.
        replay = bridge.settle_v02_v03_round_consequences(
            self.root, event, now_iso=T0
        )
        self.assertTrue(replay.get("already_applied"), replay)
        self.assertEqual(len(_debits(self.root)), 1)
        self.assertEqual(
            _economy(self.root)["available_balance_cents"],
            balance_after_wish - OPEN_STALL_QUOTE,
        )
        # The replay neither re-charged nor registered a second pickup claim.
        self.assertEqual(len(market_handoff.market_handoff_status(self.root)), 1)
        # The wish itself was never mutated by browsing or buying.
        self.assertIsNotNone(self.read_wish(wish_id))

    def test_02_raising_cap_does_not_move_the_quote(self) -> None:
        wish_id = self.note_wish(budget_cap_jpy=600)
        first = bridge.collect_v02_v03_loop_candidates(self.root, now_iso=T0)
        first_desc = self.descriptor(first, f"market_wish:{wish_id}")
        self.assertEqual(first_desc["price_cents"], OPEN_STALL_QUOTE)

        # Same stall, same day, higher willingness to pay.
        state, _reason = outing_view.read_routes_market_state(self.root)
        state, _wish, _changed = outing_view.apply_note_market_wish(
            state,
            stall_code=OPEN_STALL,
            memo="集市上看到的小物",
            budget_cap_jpy=900,
            budget_supplied=True,
            now_iso="2026-11-15T08:00:00+08:00",
        )
        outing_view.write_routes_market_state(self.root, state)

        second = bridge.collect_v02_v03_loop_candidates(self.root, now_iso=T0)
        second_desc = self.descriptor(second, f"market_wish:{wish_id}")
        self.assertEqual(second_desc["price_cents"], OPEN_STALL_QUOTE)
        self.assertEqual(second_desc["budget_cap_jpy"], 900)

        # Let it settle: still charges the quote, never the raised cap.
        bought = bridge.settle_v02_v03_round_consequences(
            self.root,
            bridge.v02_v03_round_event_for_selected_candidate(
                second, f"market_wish:{wish_id}", decision_id="quote-buy-2"
            ),
            now_iso=T0,
        )
        self.assertEqual(bought["status"], "APPLIED", bought)
        self.assertEqual(len(_debits(self.root)), 1)
        self.assertEqual(_debits(self.root)[0]["amount_cents"], OPEN_STALL_QUOTE)

    def test_03_price_above_cap_keeps_wish_with_zero_debit(self) -> None:
        wish_id = self.note_wish(budget_cap_jpy=100)  # quote is 220
        balance_before = _economy(self.root)["available_balance_cents"]
        collected = bridge.collect_v02_v03_loop_candidates(self.root, now_iso=T0)

        self.assertNotIn(f"market_wish:{wish_id}", self.source_refs(collected))
        holds = self.held_rows(collected, wish_id)
        self.assertEqual(len(holds), 1, collected["gating"])
        self.assertEqual(holds[0]["reason_code"], "MARKET_WISH_ABOVE_BUDGET_CAP")
        self.assertEqual(holds[0]["quoted_price_jpy"], OPEN_STALL_QUOTE)
        self.assertEqual(holds[0]["debit_jpy"], 0)
        self.assertIsNotNone(self.read_wish(wish_id))
        self.assertEqual(_economy(self.root)["available_balance_cents"], balance_before)

        # Even a stale/forged commit cannot spend: execution re-checks the cap.
        held = bridge.settle_v02_v03_round_consequences(
            self.root,
            self.forged_event(wish_id, price_cents=100, decision_id="quote-over-cap"),
            now_iso=T0,
        )
        self.assertEqual(held["status"], "MARKET_WISH_KEPT", held)
        self.assertEqual(held["reason_code"], "MARKET_WISH_ABOVE_BUDGET_CAP")
        self.assertEqual(held["optimistic_writes"], 0)
        self.assertEqual(_debits(self.root), [])
        self.assertEqual(_economy(self.root)["available_balance_cents"], balance_before)
        self.assertIsNotNone(self.read_wish(wish_id))

    def test_04_closed_stall_keeps_wish_with_zero_debit(self) -> None:
        wish_id = self.note_wish(
            stall_code=CLOSED_STALL, budget_cap_jpy=600
        )
        balance_before = _economy(self.root)["available_balance_cents"]
        collected = bridge.collect_v02_v03_loop_candidates(self.root, now_iso=T0)

        self.assertNotIn(f"market_wish:{wish_id}", self.source_refs(collected))
        holds = self.held_rows(collected, wish_id)
        self.assertEqual(len(holds), 1, collected["gating"])
        self.assertEqual(holds[0]["reason_code"],
                         outing_view.MARKET_WISH_NOT_OPEN_TODAY)
        self.assertIsNone(holds[0]["quoted_price_jpy"])
        self.assertIsNotNone(self.read_wish(wish_id))
        self.assertEqual(_economy(self.root)["available_balance_cents"], balance_before)

        held = bridge.settle_v02_v03_round_consequences(
            self.root,
            self.forged_event(
                wish_id, price_cents=600, stall_code=CLOSED_STALL,
                decision_id="quote-closed",
            ),
            now_iso=T0,
        )
        self.assertEqual(held["status"], "MARKET_WISH_KEPT", held)
        self.assertEqual(
            held["reason_code"], outing_view.MARKET_WISH_NOT_OPEN_TODAY
        )
        self.assertEqual(_debits(self.root), [])
        self.assertEqual(_economy(self.root)["available_balance_cents"], balance_before)

    def test_05_execution_rechecks_date_and_ignores_event_price(self) -> None:
        wish_id = self.note_wish(budget_cap_jpy=600)
        collected = bridge.collect_v02_v03_loop_candidates(self.root, now_iso=T0)
        src = f"market_wish:{wish_id}"
        self.assertIn(src, self.source_refs(collected))

        # 1) A tampered event price must not become the charged price; the live
        #    quote (220) is charged, not the 1 sent in the event.
        tampered = bridge.settle_v02_v03_round_consequences(
            self.root,
            self.forged_event(
                wish_id, price_cents=1, decision_id="quote-tampered",
                operation_key="market_quote_tampered",
            ),
            now_iso=T0,
        )
        self.assertEqual(tampered["status"], "APPLIED", tampered)
        self.assertEqual(tampered["details"]["market_wish"]["quote_price_jpy"],
                         OPEN_STALL_QUOTE)
        self.assertEqual(_debits(self.root)[-1]["amount_cents"], OPEN_STALL_QUOTE)

        # 2) Same decision collected on a day the stall is closed: execution
        #    re-checks today, keeps the wish, debits nothing more.
        debits_before = len(_debits(self.root))
        balance_before = _economy(self.root, now_iso=T_NEXT_DAY)[
            "available_balance_cents"
        ]
        held = bridge.settle_v02_v03_round_consequences(
            self.root,
            self.forged_event(
                wish_id, price_cents=OPEN_STALL_QUOTE,
                decision_id="quote-next-day", operation_key="market_quote_next_day",
            ),
            now_iso=T_NEXT_DAY,
        )
        self.assertEqual(held["status"], "MARKET_WISH_KEPT", held)
        self.assertEqual(held["reason_code"],
                         outing_view.MARKET_WISH_NOT_OPEN_TODAY)
        self.assertEqual(len(_debits(self.root)), debits_before)
        self.assertEqual(
            _economy(self.root, now_iso=T_NEXT_DAY)["available_balance_cents"],
            balance_before,
        )
        self.assertIsNotNone(self.read_wish(wish_id))

    def test_06_quote_helper_is_the_only_price_authority(self) -> None:
        quote = outing_view.market_stall_quote(OPEN_STALL, "2026-11-15")
        self.assertIsNotNone(quote)
        self.assertEqual(quote["price_jpy"], OPEN_STALL_QUOTE)
        self.assertEqual(quote["goods_title"], "压花叶脉书签")
        self.assertEqual(quote["quote_source"], outing_view.MARKET_WISH_QUOTE_SOURCE)
        self.assertIsNone(outing_view.market_stall_quote(CLOSED_STALL, "2026-11-15"))
        self.assertIsNone(outing_view.market_stall_quote("not_a_stall", "2026-11-15"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
