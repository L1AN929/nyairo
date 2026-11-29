#!/usr/bin/env python3
"""Wave 44 Track B acceptance tests: Ch.129 Three Gentle Livelihoods & Four Non-Coin Town Courtesies.

Verifies:
1. ``v05_town_livelihood.read_town_livelihood_zero_write`` & ``read_v03_ecology_view``:
   100% zero-write on missing/empty/populated ``day_root``, symlink guard on
   ``raw_root`` / ``resolved_root`` / ``world/`` / ``v05_town_livelihood.json``, and
   Unified Forget Barrier ``fail_closed`` + per-entity collection filtering across
   ``royalty_payouts``, ``consignments``, ``trade_ins``, and ``town_courtesies``.
2. Three Gentle Livelihoods (zero deadline pressure, zero missed-day penalty, atomic lock + idempotency):
   - ``settle_finished_booklet_royalty``: ``version_count < 3`` -> ``409 BOOKLET_VERSIONS_INSUFFICIENT``;
     ``>= 3`` -> deterministic ``600..1200`` next-day mail envelope + wallet credit.
   - ``consign_or_collect_bookstore_card``: ``op="consign"`` sets ``visibility="shared"`` feeding
     Ch.125 ``>= 14d`` cafe corkboard echo; ``op="collect"`` settles ``120..180`` on sunny/clear
     weekends (``weekday >= 5``) and honestly returns ``sold_count=0, amount_cents=0`` on rainy
     days or weekdays.
   - ``trade_in_idle_item``: rejects ``<= 0`` price; pays deterministic ``40%..60%`` and schedules
     ``reshelf_available_at = now + 3 days`` with patina provenance into ``world_content_catalog``.
3. Four Non-Coin Town Courtesies (``coin_reward == 0`` strictly):
   - ``under_counter_48h_book`` (48h expiry -> ``409 COURTESY_EXPIRED``),
   - ``rainy_ginger_soup_bonus`` (2 uses, ``warmth_bonus=True``, strictly veg),
   - ``drip_coffee_sample_pack`` (3 uses / ``brews_remaining=3``),
   - ``free_lamp_umbrella_repair`` (``fee_cents=0``, ``brass_corner_reinforced=True``, next-day ready).
4. ``v03_ecology_view`` RBAC, strict empty-field checks, wallet non-double-credit, & source hygiene.
"""
from __future__ import annotations

import json
import os
import stat
import sys
import tempfile
import unicodedata
import unittest
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
WORLD_SCRIPTS = REPO_ROOT / "components" / "world" / "scripts"
LIFE_SCRIPTS = REPO_ROOT / "components" / "life" / "scripts"
for _p in (str(REPO_ROOT), str(WORLD_SCRIPTS), str(LIFE_SCRIPTS)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from components.life.scripts import v02_representation_lease_forget as forget_mod
from components.phone.v03_ecology_view import (
    ACTION_ALLOWED_FIELDS,
    PARTNER_ALLOWED_ACTIONS,
    SUBJECT_ALLOWED_ACTIONS,
    mutate_v03_ecology_view,
    read_v03_ecology_view,
)
from components.world.scripts import v03_economy_illness_bridge as bridge
from components.world.scripts import v05_town_livelihood as livelihood
from components.world.scripts import v05_world_director as director
from components.world.scripts import world_content_catalog as catalog


FORBIDDEN_MEAT_SEAFOOD_WORDS: tuple[str, ...] = (
    "\u732a\u8089",
    "\u725b\u8089",
    "\u9e21\u8089",
    "\u9c7c",
    "\u867e",
    "\u8783",
    "\u57f9\u6839",
    "\u706b\u817f",
    "\u6392\u9aa8",
    "\u70e4\u9e2d",
    "\u7f8a\u8089",
    "\u70b8\u9e21",
    "\u725b\u8169",
    "\u6d77\u9c9c",
)

FORBIDDEN_PRONOUN_OR_NAME_TOKENS: tuple[str, ...] = (
    "\u5979",
    "\u4ed6",
    "\u5343\u4ee3",
)


def _write_json_lf(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    path.write_bytes(raw)


def _snapshot_tree(root: Path) -> dict[str, tuple[int, int]]:
    out: dict[str, tuple[int, int]] = {}
    if not root.exists():
        return out
    for p in sorted(root.rglob("*")):
        try:
            st = p.lstat()
            out[str(p.relative_to(root))] = (st.st_size, st.st_mtime_ns)
        except OSError:
            pass
    return out


class TestW44GentleLivelihoodsAndCourtesies(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="nyairo-w44-livelihood-")
        self.tmp = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_01_zero_write_reads_symlink_guard_and_forget_barrier_fail_closed(self) -> None:
        # 1. Missing day_root -> 100% zero-write (never creates directories or files).
        missing_root = self.tmp / "nonexistent_day_root"
        snap_missing = livelihood.read_town_livelihood_zero_write(
            missing_root, now_iso="2026-11-26T10:00:00+08:00"
        )
        self.assertFalse(missing_root.exists())
        self.assertEqual(snap_missing["schema_version"], livelihood.STATE_SCHEMA)
        self.assertTrue(snap_missing["zero_write"])
        self.assertEqual(snap_missing["llm_calls"], 0)
        self.assertFalse(snap_missing["barrier_fail_closed"])
        self.assertEqual(snap_missing["royalty_payouts"], [])
        self.assertEqual(snap_missing["consignments"], [])
        self.assertEqual(snap_missing["trade_ins"], [])
        self.assertEqual(snap_missing["town_courtesies"], [])

        # 2. Empty existing day_root -> GET via read_v03_ecology_view creates 0 files/dirs/locks.
        empty_root = self.tmp / "empty_day_root"
        empty_root.mkdir(parents=True, exist_ok=True)
        before_empty = _snapshot_tree(empty_root)
        code_g, view_g = read_v03_ecology_view(
            empty_root,
            has_subject_capability=False,
            now_iso="2026-11-26T10:05:00+08:00",
        )
        self.assertEqual(code_g, 200)
        self.assertEqual(_snapshot_tree(empty_root), before_empty)
        self.assertIn("town_livelihood", view_g["data"])
        self.assertEqual(view_g["data"]["town_livelihood"]["schema_version"], livelihood.STATE_SCHEMA)

        # 3. Populated root with all 4 collections -> zero-write read & Forget Barrier filtering.
        pop_root = self.tmp / "populated_root"
        pop_root.mkdir(parents=True, exist_ok=True)
        livelihood.settle_finished_booklet_royalty(
            pop_root,
            booklet_id="bk_keep",
            version_count=4,
            booklet_title_cn="海风植物考",
            now_iso="2026-11-20T10:00:00+08:00",
        )
        livelihood.settle_finished_booklet_royalty(
            pop_root,
            booklet_id="bk_held",
            version_count=3,
            booklet_title_cn="待封存旧手记",
            now_iso="2026-11-20T11:00:00+08:00",
        )
        livelihood.consign_or_collect_bookstore_card(
            pop_root,
            op="consign",
            card_id="card_keep",
            title_cn="晴坡老樟树速写卡",
            now_iso="2026-11-20T12:00:00+08:00",
        )
        livelihood.consign_or_collect_bookstore_card(
            pop_root,
            op="consign",
            card_id="card_held",
            title_cn="待遗忘明信片",
            now_iso="2026-11-20T12:05:00+08:00",
        )
        livelihood.trade_in_idle_item(
            pop_root,
            item_id="item_keep",
            title_cn="闲置粗陶笔筒",
            original_price_cents=1000,
            now_iso="2026-11-20T13:00:00+08:00",
        )
        livelihood.trade_in_idle_item(
            pop_root,
            item_id="item_held",
            title_cn="待屏蔽旧木匣",
            original_price_cents=1200,
            now_iso="2026-11-20T13:05:00+08:00",
        )
        c_keep = livelihood.grant_or_redeem_town_courtesy(
            pop_root,
            op="grant",
            courtesy_kind="rainy_ginger_soup_bonus",
            target_id="ctsy_keep_ref",
            now_iso="2026-11-20T14:00:00+08:00",
        )
        livelihood.grant_or_redeem_town_courtesy(
            pop_root,
            op="grant",
            courtesy_kind="drip_coffee_sample_pack",
            target_id="ctsy_held_ref",
            now_iso="2026-11-20T14:05:00+08:00",
        )
        self.assertEqual(c_keep["coin_reward"], 0)

        before_pop = _snapshot_tree(pop_root)
        snap_pop = livelihood.read_town_livelihood_zero_write(
            pop_root, now_iso="2026-11-26T10:00:00+08:00"
        )
        _, view_pop = read_v03_ecology_view(
            pop_root, has_subject_capability=True, now_iso="2026-11-26T10:00:00+08:00"
        )
        self.assertEqual(_snapshot_tree(pop_root), before_pop)
        self.assertEqual(len(snap_pop["royalty_payouts"]), 2)
        self.assertEqual(len(view_pop["data"]["town_livelihood"]["town_courtesies"]), 2)

        # 4. Corrupt Forget Barrier -> fail_closed=True, empty lists, NEVER raw JSON fallback!
        rlf_path = pop_root.joinpath(*forget_mod.STATE_REL_PATH)
        rlf_path.parent.mkdir(parents=True, exist_ok=True)
        rlf_path.write_text("{corrupt_rlf_state", encoding="utf-8")
        before_fc = _snapshot_tree(pop_root)
        snap_fc = livelihood.read_town_livelihood_zero_write(
            pop_root, now_iso="2026-11-26T10:10:00+08:00"
        )
        _, view_fc = read_v03_ecology_view(
            pop_root, has_subject_capability=True, now_iso="2026-11-26T10:10:00+08:00"
        )
        self.assertEqual(_snapshot_tree(pop_root), before_fc)
        self.assertTrue(snap_fc["barrier_fail_closed"])
        for coll_key in ("royalty_payouts", "consignments", "trade_ins", "town_courtesies"):
            self.assertEqual(snap_fc[coll_key], [])
            self.assertEqual(view_fc["data"]["town_livelihood"][coll_key], [])
        self.assertTrue(view_fc["data"]["town_livelihood"]["barrier_fail_closed"])

        # 5. Per-entity Forget Barrier filtering strips ONLY held IDs across all 4 lists.
        _write_json_lf(
            rlf_path,
            {
                "schema": forget_mod.SCHEMA_VERSION,
                "revision": 1,
                "holds": {
                    "hold_w44": {
                        "status": forget_mod.CASE_HOLD_PENDING,
                        "read_blocked": True,
                        "scoped_source_ids": ["bk_held", "card_held", "item_held", "ctsy_held_ref"],
                    }
                },
                "sources": {},
                "derivations": {},
                "forget_cases": {},
            },
        )
        snap_held = livelihood.read_town_livelihood_zero_write(
            pop_root, now_iso="2026-11-26T10:15:00+08:00"
        )
        _, view_held = read_v03_ecology_view(
            pop_root, has_subject_capability=False, now_iso="2026-11-26T10:15:00+08:00"
        )
        self.assertFalse(snap_held["barrier_fail_closed"])
        for container in (snap_held, view_held["data"]["town_livelihood"]):
            self.assertEqual([r["booklet_id"] for r in container["royalty_payouts"]], ["bk_keep"])
            self.assertEqual([r["card_id"] for r in container["consignments"]], ["card_keep"])
            self.assertEqual([r["item_id"] for r in container["trade_ins"]], ["item_keep"])
            self.assertEqual([r["target_id"] for r in container["town_courtesies"]], ["ctsy_keep_ref"])

        # 6. POSIX symlink checks across file, world/, and raw_root.
        if os.name == "posix":
            outside = self.tmp / "outside_livelihood.json"
            _write_json_lf(
                outside,
                {
                    "schema_version": livelihood.STATE_SCHEMA,
                    "royalty_payouts": [{"id": "leak_1", "booklet_id": "leak_bk", "amount_cents": 999}],
                },
            )
            sym_file_root = self.tmp / "sym_file_root"
            (sym_file_root / "world").mkdir(parents=True, exist_ok=True)
            (sym_file_root / "world" / "v05_town_livelihood.json").symlink_to(outside)
            snap_sf = livelihood.read_town_livelihood_zero_write(sym_file_root)
            self.assertTrue(snap_sf["barrier_fail_closed"])
            self.assertEqual(snap_sf["reason_code"], "UNSAFE_SYMLINK")
            self.assertEqual(snap_sf["royalty_payouts"], [])

            with self.assertRaises(livelihood.TownLivelihoodError) as ctx_sym:
                livelihood.settle_finished_booklet_royalty(
                    sym_file_root, booklet_id="bk_sym", version_count=3
                )
            self.assertEqual(ctx_sym.exception.reason_code, "UNSAFE_SYMLINK")

            sym_dir_root = self.tmp / "sym_dir_root"
            sym_dir_root.mkdir(parents=True, exist_ok=True)
            outside_dir = self.tmp / "outside_world_dir"
            outside_dir.mkdir(parents=True, exist_ok=True)
            (sym_dir_root / "world").symlink_to(outside_dir)
            snap_sd = livelihood.read_town_livelihood_zero_write(sym_dir_root)
            self.assertTrue(snap_sd["barrier_fail_closed"])
            self.assertEqual(snap_sd["reason_code"], "UNSAFE_SYMLINK")

            sym_raw = self.tmp / "sym_raw_root"
            sym_raw.symlink_to(pop_root)
            snap_sr = livelihood.read_town_livelihood_zero_write(sym_raw)
            self.assertTrue(snap_sr["barrier_fail_closed"])
            self.assertEqual(snap_sr["reason_code"], "UNSAFE_SYMLINK")

    def test_02_finished_booklet_royalty_version_gate_wallet_credit_and_idempotency(self) -> None:
        root = self.tmp / "royalty_root"
        root.mkdir(parents=True, exist_ok=True)

        # < 3 versions rejected with 409 BOOKLET_VERSIONS_INSUFFICIENT (wallet untouched!).
        for v_cnt in (0, 1, 2):
            code_bad, body_bad = mutate_v03_ecology_view(
                root,
                {
                    "action": "settle_booklet_royalty",
                    "booklet_id": f"draft_bk_{v_cnt}",
                    "version_count": v_cnt,
                    "booklet_title_cn": "未完结草稿",
                },
                actor_side="subject",
                now_iso="2026-11-26T11:00:00+08:00",
            )
            self.assertEqual(code_bad, 409)
            self.assertEqual(body_bad["reason_code"], "BOOKLET_VERSIONS_INSUFFICIENT")

        _, initial_view = read_v03_ecology_view(root, has_subject_capability=True)
        self.assertEqual(
            initial_view["data"]["economy"]["available_balance_cents"],
            bridge.DEFAULT_INITIAL_WALLET_CENTS,
        )

        # >= 3 versions settles 600..1200 cents and credits wallet atomically.
        payload_ok = {
            "action": "settle_booklet_royalty",
            "booklet_id": "coastal_moss_notes_v3",
            "version_count": 3,
            "booklet_title_cn": "海岸苔藓观察小册",
            "operation_key": "op_roy_moss_01",
        }
        c1, r1 = mutate_v03_ecology_view(
            root,
            payload_ok,
            actor_side="subject",
            now_iso="2026-11-26T14:00:00+08:00",
        )
        self.assertEqual(c1, 200)
        self.assertEqual(r1["command_status"], "APPLIED")
        amt = r1["receipt"]["amount_cents"]
        self.assertGreaterEqual(amt, livelihood.ROYALTY_RANGE_CENTS[0])
        self.assertLessEqual(amt, livelihood.ROYALTY_RANGE_CENTS[1])
        self.assertFalse(r1["receipt"]["deadline_pressure"])
        self.assertEqual(r1["receipt"]["missed_day_penalty"], 0)
        self.assertEqual(r1["receipt"]["envelope_arrive_at"], "2026-11-27T14:00:00+08:00")
        self.assertEqual(
            r1["data"]["economy"]["available_balance_cents"],
            bridge.DEFAULT_INITIAL_WALLET_CENTS + amt,
        )
        self.assertEqual(
            r1["data"]["economy"]["wallet_cents"],
            bridge.DEFAULT_INITIAL_WALLET_CENTS + amt,
        )

        # File persistence hygiene: 0600 on POSIX, no BOM, no CR.
        state_file = livelihood.livelihood_state_path(root)
        raw_bytes = state_file.read_bytes()
        self.assertFalse(raw_bytes.startswith(b"\xef\xbb\xbf"))
        self.assertNotIn(b"\r", raw_bytes)
        if os.name == "posix":
            self.assertEqual(stat.S_IMODE(state_file.stat().st_mode), 0o600)

        # Idempotent replay -> DUPLICATE, zero double-credit!
        c_dup, r_dup = mutate_v03_ecology_view(
            root,
            payload_ok,
            actor_side="subject",
            now_iso="2026-11-26T14:05:00+08:00",
        )
        self.assertEqual(c_dup, 200)
        self.assertEqual(r_dup["command_status"], "DUPLICATE")
        self.assertEqual(r_dup["receipt"]["credited_cents"], 0)
        self.assertEqual(
            r_dup["data"]["economy"]["available_balance_cents"],
            bridge.DEFAULT_INITIAL_WALLET_CENTS + amt,
        )

        # Conflicting reuse of same operation_key -> 409 OPERATION_KEY_CONFLICT.
        c_conf, r_conf = mutate_v03_ecology_view(
            root,
            {
                "action": "settle_booklet_royalty",
                "booklet_id": "coastal_moss_notes_v3",
                "version_count": 5,
                "booklet_title_cn": "海岸苔藓观察小册",
                "operation_key": "op_roy_moss_01",
            },
            actor_side="subject",
            now_iso="2026-11-26T14:06:00+08:00",
        )
        self.assertEqual(c_conf, 409)
        self.assertEqual(r_conf["reason_code"], "OPERATION_KEY_CONFLICT")

        # Re-settling the same booklet_id under a brand-new operation_key -> 409 BOOKLET_ROYALTY_ALREADY_SETTLED.
        c_re, r_re = mutate_v03_ecology_view(
            root,
            {
                "action": "settle_booklet_royalty",
                "booklet_id": "coastal_moss_notes_v3",
                "version_count": 4,
                "operation_key": "op_roy_moss_02_new",
            },
            actor_side="subject",
            now_iso="2026-11-27T10:00:00+08:00",
        )
        self.assertEqual(c_re, 409)
        self.assertEqual(r_re["reason_code"], "BOOKLET_ROYALTY_ALREADY_SETTLED")

    def test_03_bookstore_card_consignment_weekend_vs_rain_honesty_and_ch125_echo(self) -> None:
        root = self.tmp / "consign_root"
        root.mkdir(parents=True, exist_ok=True)

        # Consign postcard on 2026-11-05 (Thursday) -> visibility="shared", amount_cents=0.
        c_con, r_con = mutate_v03_ecology_view(
            root,
            {
                "action": "consign_or_collect_bookstore_card",
                "op": "consign",
                "card_id": "pc_lighthouse_steps",
                "title_cn": "灯塔石阶与秋日白苇速写",
                "operation_key": "op_consign_01",
            },
            actor_side="subject",
            now_iso="2026-11-05T15:00:00+08:00",
        )
        self.assertEqual(c_con, 200)
        self.assertEqual(r_con["receipt"]["visibility"], "shared")
        self.assertEqual(r_con["receipt"]["amount_cents"], 0)
        self.assertEqual(
            r_con["data"]["economy"]["available_balance_cents"],
            bridge.DEFAULT_INITIAL_WALLET_CENTS,
        )

        # Collect on sunny weekday (2026-11-11 Wednesday) -> honest 0 coins!
        c_wed, r_wed = mutate_v03_ecology_view(
            root,
            {
                "action": "consign_or_collect_bookstore_card",
                "op": "collect",
                "card_id": "pc_lighthouse_steps",
                "weather": "clear",
                "operation_key": "op_collect_wed",
            },
            actor_side="subject",
            now_iso="2026-11-11T16:00:00+08:00",
        )
        self.assertEqual(c_wed, 200)
        self.assertEqual(r_wed["receipt"]["sold_count"], 0)
        self.assertEqual(r_wed["receipt"]["amount_cents"], 0)
        self.assertEqual(r_wed["receipt"]["unsold_reason_code"], "WEEKDAY_FEW_TOURISTS")
        self.assertEqual(
            r_wed["receipt"]["reason_cn"],
            livelihood.WEEKDAY_CONSIGNMENT_REASON_CN,
        )
        self.assertEqual(
            r_wed["receipt"]["reason_cn"],
            "平日街上游客少，明信片还安静躺在寄卖架上",
        )
        self.assertEqual(
            r_wed["data"]["economy"]["available_balance_cents"],
            bridge.DEFAULT_INITIAL_WALLET_CENTS,
        )

        # Collect on rainy Saturday (2026-11-14 Saturday, weather="rain") -> honest 0 coins!
        c_rain, r_rain = mutate_v03_ecology_view(
            root,
            {
                "action": "consign_or_collect_bookstore_card",
                "op": "collect",
                "card_id": "pc_lighthouse_steps",
                "weather": "rain",
                "operation_key": "op_collect_rain_sat",
            },
            actor_side="subject",
            now_iso="2026-11-14T16:00:00+08:00",
        )
        self.assertEqual(c_rain, 200)
        self.assertEqual(r_rain["receipt"]["sold_count"], 0)
        self.assertEqual(r_rain["receipt"]["amount_cents"], 0)
        self.assertEqual(
            r_rain["receipt"]["reason_cn"],
            "阴雨天街上游客少，明信片还安静躺在寄卖架上",
        )
        self.assertEqual(
            r_rain["data"]["economy"]["available_balance_cents"],
            bridge.DEFAULT_INITIAL_WALLET_CENTS,
        )

        # Ch.125 echo check at +10d (2026-11-15 < 14d): NOT yet on cafe corkboard!
        echo_10d = director.collect_lived_echo_fuel_zero_write(
            root, now_iso="2026-11-15T10:00:00+08:00", weather="clear"
        )
        self.assertEqual(echo_10d["cafe_corkboard_echoes"], [])

        # Collect on sunny Sunday (2026-11-22 Sunday, >= 14d later, weather="clear") -> settles 120..180!
        c_sun, r_sun = mutate_v03_ecology_view(
            root,
            {
                "action": "consign_or_collect_bookstore_card",
                "op": "collect",
                "card_id": "pc_lighthouse_steps",
                "weather": "clear",
                "operation_key": "op_collect_sunny_sun",
            },
            actor_side="subject",
            now_iso="2026-11-22T15:30:00+08:00",
        )
        self.assertEqual(c_sun, 200)
        self.assertEqual(r_sun["receipt"]["sold_count"], 1)
        card_amt = r_sun["receipt"]["amount_cents"]
        self.assertGreaterEqual(card_amt, livelihood.CONSIGNMENT_RANGE_CENTS[0])
        self.assertLessEqual(card_amt, livelihood.CONSIGNMENT_RANGE_CENTS[1])
        self.assertEqual(
            r_sun["data"]["economy"]["available_balance_cents"],
            bridge.DEFAULT_INITIAL_WALLET_CENTS + card_amt,
        )

        # Ch.125 echo check at +17d (2026-11-22 >= 14d): surfaces cleanly in cafe_corkboard_echoes!
        echo_17d = director.collect_lived_echo_fuel_zero_write(
            root, now_iso="2026-11-22T17:00:00+08:00", weather="clear"
        )
        self.assertEqual(echo_17d["llm_calls"], 0)
        echo_ids = [row["source_id"] for row in echo_17d["cafe_corkboard_echoes"]]
        self.assertIn("pc_lighthouse_steps", echo_ids)

        # Collecting an already-sold card under a new key -> 409 CONSIGNMENT_ALREADY_COLLECTED.
        c_again, r_again = mutate_v03_ecology_view(
            root,
            {
                "action": "consign_or_collect_bookstore_card",
                "op": "collect",
                "card_id": "pc_lighthouse_steps",
                "weather": "clear",
                "operation_key": "op_collect_again",
            },
            actor_side="subject",
            now_iso="2026-11-28T15:00:00+08:00",
        )
        self.assertEqual(c_again, 409)
        self.assertEqual(r_again["reason_code"], "CONSIGNMENT_ALREADY_COLLECTED")

    def test_04_idle_item_trade_in_40_to_60_pct_and_3_day_patina_reshelf(self) -> None:
        root = self.tmp / "trade_in_root"
        root.mkdir(parents=True, exist_ok=True)

        # Reject original_price_cents <= 0 with 400 INVALID_ORIGINAL_PRICE.
        for bad_price in (0, -300):
            c_bad, r_bad = mutate_v03_ecology_view(
                root,
                {
                    "action": "trade_in_idle_item",
                    "item_id": "idle_bad_price",
                    "title_cn": "闲置瓷盘",
                    "original_price_cents": bad_price,
                },
                actor_side="subject",
                now_iso="2026-11-20T11:00:00+08:00",
            )
            self.assertEqual(c_bad, 400)
            self.assertEqual(r_bad["reason_code"], "INVALID_ORIGINAL_PRICE")

        # Valid trade-in pays deterministic 40%..60% and schedules +3d patina reshelf.
        c_tr, r_tr = mutate_v03_ecology_view(
            root,
            {
                "action": "trade_in_idle_item",
                "item_id": "idle_tea_caddy_01",
                "title_cn": "重复买重的素釉茶则",
                "original_price_cents": 1600,
                "operation_key": "op_tradein_01",
            },
            actor_side="subject",
            now_iso="2026-11-20T11:00:00+08:00",
        )
        self.assertEqual(c_tr, 200)
        rcpt = r_tr["receipt"]
        self.assertTrue(rcpt["zero_pressure"])
        self.assertFalse(rcpt["deadline_pressure"])
        self.assertGreaterEqual(rcpt["trade_in_ratio"], 0.40)
        self.assertLessEqual(rcpt["trade_in_ratio"], 0.60)
        self.assertGreaterEqual(rcpt["amount_cents"], 640)
        self.assertLessEqual(rcpt["amount_cents"], 960)
        self.assertEqual(rcpt["reshelf_available_at"], "2026-11-23T11:00:00+08:00")
        self.assertEqual(rcpt["patina_source_item_id"], "idle_tea_caddy_01")
        self.assertEqual(
            r_tr["data"]["economy"]["available_balance_cents"],
            bridge.DEFAULT_INITIAL_WALLET_CENTS + rcpt["amount_cents"],
        )

        # Verify reshelf_ready transitions at +3 days (zero-write) and catalog carries patina provenance!
        snap_d2 = livelihood.read_town_livelihood_zero_write(
            root, now_iso="2026-11-22T11:00:00+08:00"
        )
        self.assertFalse(snap_d2["trade_ins"][0]["reshelf_ready"])
        snap_d3 = livelihood.read_town_livelihood_zero_write(
            root, now_iso="2026-11-23T11:00:00+08:00"
        )
        self.assertTrue(snap_d3["trade_ins"][0]["reshelf_ready"])

        cat_snap = catalog.read_dynamic_catalog_zero_write(root)
        self.assertEqual(len(cat_snap["items"]), 1)
        cat_item = cat_snap["items"][0]
        self.assertEqual(cat_item["patina_source_item_id"], "idle_tea_caddy_01")
        self.assertEqual(cat_item["available_from"], "2026-11-23T11:00:00+08:00")

        # Direct call to credit_town_livelihood_cents for the same (source_kind, ref_id) never double-credits!
        dup_credit = bridge.credit_town_livelihood_cents(
            root,
            source_kind="idle_item_trade_in",
            ref_id="idle_tea_caddy_01",
            amount_cents=rcpt["amount_cents"],
            title_cn="重复买重的素釉茶则",
            operation_key="op_tradein_direct_retry",
            now_iso="2026-11-20T11:02:00+08:00",
        )
        self.assertEqual(dup_credit["command_status"], "DUPLICATE")
        self.assertEqual(dup_credit["credited_cents"], 0)
        self.assertEqual(
            dup_credit["wallet_cents"],
            bridge.DEFAULT_INITIAL_WALLET_CENTS + rcpt["amount_cents"],
        )

    def test_05_four_non_coin_town_courtesies_expiry_and_zero_coin_invariant(self) -> None:
        root = self.tmp / "courtesy_root"
        root.mkdir(parents=True, exist_ok=True)

        # 1) under_counter_48h_book: expires after 48h -> 409 COURTESY_EXPIRED; valid within 48h!
        c_b1, r_b1 = mutate_v03_ecology_view(
            root,
            {
                "action": "grant_or_redeem_town_courtesy",
                "op": "grant",
                "courtesy_kind": "under_counter_48h_book",
                "regular_id": "uncle_zhou",
                "item_title_cn": "老周留下的绝版版画小集",
                "target_id": "book_hold_expired",
            },
            actor_side="partner",
            now_iso="2026-11-20T10:00:00+08:00",
        )
        self.assertEqual(c_b1, 200)
        self.assertEqual(r_b1["receipt"]["coin_reward"], 0)
        self.assertTrue(r_b1["receipt"]["held_under_newspaper"])
        self.assertEqual(r_b1["receipt"]["remaining_uses"], 1)
        self.assertEqual(r_b1["receipt"]["expires_at"], "2026-11-22T10:00:00+08:00")

        # Attempt redeem at +49h -> 409 COURTESY_EXPIRED
        c_exp, r_exp = mutate_v03_ecology_view(
            root,
            {
                "action": "grant_or_redeem_town_courtesy",
                "op": "redeem",
                "courtesy_kind": "under_counter_48h_book",
                "target_id": "book_hold_expired",
            },
            actor_side="subject",
            now_iso="2026-11-22T11:00:00+08:00",
        )
        self.assertEqual(c_exp, 409)
        self.assertEqual(r_exp["reason_code"], "COURTESY_EXPIRED")

        # Grant a fresh 48h hold and redeem within 24h -> status="redeemed", coin_reward=0
        mutate_v03_ecology_view(
            root,
            {
                "action": "grant_or_redeem_town_courtesy",
                "op": "grant",
                "courtesy_kind": "under_counter_48h_book",
                "target_id": "book_hold_ok",
            },
            actor_side="partner",
            now_iso="2026-11-23T10:00:00+08:00",
        )
        c_ok_b, r_ok_b = mutate_v03_ecology_view(
            root,
            {
                "action": "grant_or_redeem_town_courtesy",
                "op": "redeem",
                "target_id": "book_hold_ok",
            },
            actor_side="subject",
            now_iso="2026-11-24T09:00:00+08:00",
        )
        self.assertEqual(c_ok_b, 200)
        self.assertEqual(r_ok_b["receipt"]["coin_reward"], 0)
        self.assertEqual(r_ok_b["receipt"]["courtesy_status"], "redeemed")
        self.assertEqual(r_ok_b["receipt"]["remaining_uses"], 0)

        # 2) rainy_ginger_soup_bonus: remaining_uses=2, warmth_bonus=True, strictly veg!
        c_g, r_g = mutate_v03_ecology_view(
            root,
            {
                "action": "grant_or_redeem_town_courtesy",
                "op": "grant",
                "courtesy_kind": "rainy_ginger_soup_bonus",
                "target_id": "ginger_soup_card",
            },
            actor_side="partner",
            now_iso="2026-11-24T12:00:00+08:00",
        )
        self.assertEqual(c_g, 200)
        self.assertEqual(r_g["receipt"]["remaining_uses"], 2)
        self.assertTrue(r_g["receipt"]["warmth_bonus"])
        self.assertEqual(r_g["receipt"]["coin_reward"], 0)

        _, r_g1 = mutate_v03_ecology_view(
            root,
            {"action": "grant_or_redeem_town_courtesy", "op": "redeem", "target_id": "ginger_soup_card"},
            actor_side="partner",
            now_iso="2026-11-24T18:30:00+08:00",
        )
        self.assertEqual(r_g1["receipt"]["remaining_uses"], 1)
        self.assertEqual(r_g1["receipt"]["courtesy_status"], "active")
        self.assertTrue(r_g1["receipt"]["warmth_bonus"])

        _, r_g2 = mutate_v03_ecology_view(
            root,
            {"action": "grant_or_redeem_town_courtesy", "op": "redeem", "target_id": "ginger_soup_card"},
            actor_side="subject",
            now_iso="2026-11-25T18:30:00+08:00",
        )
        self.assertEqual(r_g2["receipt"]["remaining_uses"], 0)
        self.assertEqual(r_g2["receipt"]["courtesy_status"], "redeemed")

        c_g3, r_g3 = mutate_v03_ecology_view(
            root,
            {"action": "grant_or_redeem_town_courtesy", "op": "redeem", "target_id": "ginger_soup_card"},
            actor_side="subject",
            now_iso="2026-11-26T18:30:00+08:00",
        )
        self.assertEqual(c_g3, 409)
        self.assertEqual(r_g3["reason_code"], "COURTESY_ALREADY_REDEEMED")

        # 3) drip_coffee_sample_pack: remaining_uses=3, brews_remaining=3 -> decrements cleanly.
        _, r_cf = mutate_v03_ecology_view(
            root,
            {
                "action": "grant_or_redeem_town_courtesy",
                "op": "grant",
                "courtesy_kind": "drip_coffee_sample_pack",
                "target_id": "kui_drip_pack",
            },
            actor_side="partner",
            now_iso="2026-11-25T16:00:00+08:00",
        )
        self.assertEqual(r_cf["receipt"]["remaining_uses"], 3)
        self.assertEqual(r_cf["receipt"]["brews_remaining"], 3)
        self.assertEqual(r_cf["receipt"]["coin_reward"], 0)

        _, r_cf1 = mutate_v03_ecology_view(
            root,
            {"action": "grant_or_redeem_town_courtesy", "op": "redeem", "target_id": "kui_drip_pack"},
            actor_side="subject",
            now_iso="2026-11-26T08:30:00+08:00",
        )
        self.assertEqual(r_cf1["receipt"]["brews_remaining"], 2)
        self.assertEqual(r_cf1["receipt"]["remaining_uses"], 2)

        # 4) free_lamp_umbrella_repair: fee_cents=0, brass_corner_reinforced=True, ready next day!
        _, r_rp = mutate_v03_ecology_view(
            root,
            {
                "action": "grant_or_redeem_town_courtesy",
                "op": "grant",
                "courtesy_kind": "free_lamp_umbrella_repair",
                "item_title_cn": "接触不良的暖光旧台灯",
                "target_id": "chen_repair_slip",
            },
            actor_side="subject",
            now_iso="2026-11-25T17:00:00+08:00",
        )
        self.assertEqual(r_rp["receipt"]["fee_cents"], 0)
        self.assertTrue(r_rp["receipt"]["brass_corner_reinforced"])
        self.assertEqual(r_rp["receipt"]["ready_at"], "2026-11-26T17:00:00+08:00")
        self.assertEqual(r_rp["receipt"]["coin_reward"], 0)

        _, r_rp_done = mutate_v03_ecology_view(
            root,
            {"action": "grant_or_redeem_town_courtesy", "op": "redeem", "target_id": "chen_repair_slip"},
            actor_side="partner",
            now_iso="2026-11-26T17:30:00+08:00",
        )
        self.assertEqual(r_rp_done["receipt"]["fee_cents"], 0)
        self.assertTrue(r_rp_done["receipt"]["brass_corner_reinforced"])
        self.assertEqual(r_rp_done["receipt"]["coin_reward"], 0)

        # Across ALL grants and redemptions, wallet balance NEVER received a single RPG coin!
        self.assertEqual(
            r_rp_done["data"]["economy"]["available_balance_cents"],
            bridge.DEFAULT_INITIAL_WALLET_CENTS,
        )
        self.assertEqual(r_rp_done["data"]["economy"]["ledger_entries"], [])

    def test_06_ecology_view_rbac_strict_empty_fields_and_source_hygiene(self) -> None:
        root = self.tmp / "rbac_hygiene_root"
        root.mkdir(parents=True, exist_ok=True)

        # Allowlist registration checks
        for s_act in ("settle_booklet_royalty", "consign_or_collect_bookstore_card", "trade_in_idle_item"):
            self.assertIn(s_act, SUBJECT_ALLOWED_ACTIONS)
            self.assertNotIn(s_act, PARTNER_ALLOWED_ACTIONS)
            self.assertIn(s_act, ACTION_ALLOWED_FIELDS)
        self.assertIn("grant_or_redeem_town_courtesy", SUBJECT_ALLOWED_ACTIONS)
        self.assertIn("grant_or_redeem_town_courtesy", PARTNER_ALLOWED_ACTIONS)

        # Partner calling subject-only livelihood actions -> 403 FORBIDDEN_ACTOR_SIDE
        for forbidden_payload in (
            {"action": "settle_booklet_royalty", "booklet_id": "bk1", "version_count": 3},
            {"action": "consign_or_collect_bookstore_card", "op": "consign", "card_id": "c1"},
            {"action": "trade_in_idle_item", "item_id": "i1", "title_cn": "旧茶杯", "original_price_cents": 500},
        ):
            code_403, body_403 = mutate_v03_ecology_view(
                root,
                forbidden_payload,
                actor_side="partner",
                now_iso="2026-11-26T12:00:00+08:00",
            )
            self.assertEqual(code_403, 403)
            self.assertEqual(body_403["reason_code"], "FORBIDDEN_ACTOR_SIDE")

        # Strict empty-field & unknown-field & mood_delta rejection -> 400 INVALID_FIELDS
        for invalid_payload in (
            {"action": "settle_booklet_royalty", "booklet_id": "bk1", "version_count": 3, "booklet_title_cn": ""},
            {"action": "settle_booklet_royalty", "booklet_id": "bk1", "version_count": 3, "booklet_title_cn": "   "},
            {"action": "consign_or_collect_bookstore_card", "op": "consign", "card_id": "c1", "weather": None},
            {"action": "trade_in_idle_item", "item_id": "i1", "title_cn": "旧茶杯", "original_price_cents": 500, "extra": 1},
            {"action": "grant_or_redeem_town_courtesy", "op": "grant", "courtesy_kind": "rainy_ginger_soup_bonus", "mood_delta": 5},
        ):
            code_400, body_400 = mutate_v03_ecology_view(
                root,
                invalid_payload,
                actor_side="subject",
                now_iso="2026-11-26T12:05:00+08:00",
            )
            self.assertEqual(code_400, 400)
            self.assertEqual(body_400["reason_code"], "INVALID_FIELDS")

        # Meat/seafood token in title rejected with 400 FORBIDDEN_MEAT_OR_SEAFOOD
        c_meat, b_meat = mutate_v03_ecology_view(
            root,
            {
                "action": "trade_in_idle_item",
                "item_id": "bad_food_plate",
                "title_cn": "烤\u9c7c瓷盘",
                "original_price_cents": 800,
            },
            actor_side="subject",
            now_iso="2026-11-26T12:10:00+08:00",
        )
        self.assertEqual(c_meat, 400)
        self.assertEqual(b_meat["reason_code"], "FORBIDDEN_MEAT_OR_SEAFOOD")

        # Byte & Unicode hygiene scan on owned files
        strict_full_files = (
            REPO_ROOT / "components" / "world" / "scripts" / "v05_town_livelihood.py",
            REPO_ROOT / "components" / "phone" / "v03_ecology_view.py",
            Path(__file__).resolve(),
        )
        for fpath in strict_full_files:
            raw = fpath.read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), f"BOM found in {fpath}")
            self.assertNotIn(b"\r", raw, f"CR found in {fpath}")
            text = raw.decode("utf-8")
            for ch in text:
                self.assertNotEqual(unicodedata.category(ch), "So", f"Emoji So found in {fpath}: {ch!r}")
            for mw in FORBIDDEN_MEAT_SEAFOOD_WORDS:
                self.assertNotIn(mw, text, f"Meat/seafood word {mw!r} found in {fpath}")
            for pron in FORBIDDEN_PRONOUN_OR_NAME_TOKENS:
                self.assertNotIn(pron, text, f"Forbidden token {pron!r} found in {fpath}")

        bridge_file = REPO_ROOT / "components" / "world" / "scripts" / "v03_economy_illness_bridge.py"
        bridge_bytes = bridge_file.read_bytes()
        self.assertFalse(bridge_bytes.startswith(b"\xef\xbb\xbf"))
        self.assertNotIn(b"\r", bridge_bytes)
        bridge_text = bridge_bytes.decode("utf-8")
        for ch in bridge_text:
            self.assertNotEqual(unicodedata.category(ch), "So", f"Emoji So found in {bridge_file}: {ch!r}")

    def test_07_ecology_stored_reader_symlink_refusal_root_parent_and_file(self) -> None:
        if os.name != "posix":
            return
        real_root = self.tmp / "eco_real_root"
        _write_json_lf(
            bridge.ecology_state_path(real_root),
            {
                "schema": bridge.SCHEMA_VERSION,
                "schema_version": bridge.STATE_SCHEMA_INT,
                "revision": 7,
                "economy": {"living_floor_cents": 4500, "ledger_entries": []},
            },
        )
        clean_state, clean_err = bridge.read_stored_ecology_zero_write(real_root)
        self.assertIsNone(clean_err)
        self.assertEqual(clean_state["revision"], 7)

        # 1) Symlinked raw_root refused zero-write
        sym_root = self.tmp / "eco_sym_root"
        sym_root.symlink_to(real_root)
        st_r, err_r = bridge.read_stored_ecology_zero_write(sym_root)
        self.assertEqual(err_r, "V03_ECOLOGY_STATE_SYMLINK")
        self.assertEqual(st_r["revision"], 0)

        # 2) Symlinked intermediate parent dir (phone/) refused zero-write
        sym_parent_root = self.tmp / "eco_sym_parent_root"
        sym_parent_root.mkdir(parents=True, exist_ok=True)
        (sym_parent_root / "phone").symlink_to(real_root / "phone")
        st_p, err_p = bridge.read_stored_ecology_zero_write(sym_parent_root)
        self.assertEqual(err_p, "V03_ECOLOGY_STATE_SYMLINK")
        self.assertEqual(st_p["revision"], 0)

        # 3) Symlinked state file (phone/v03_ecology.json) & dangling symlink refused zero-write
        sym_file_root = self.tmp / "eco_sym_file_root"
        (sym_file_root / "phone").mkdir(parents=True, exist_ok=True)
        bridge.ecology_state_path(sym_file_root).symlink_to(bridge.ecology_state_path(real_root))
        st_f, err_f = bridge.read_stored_ecology_zero_write(sym_file_root)
        self.assertEqual(err_f, "V03_ECOLOGY_STATE_SYMLINK")
        self.assertEqual(st_f["revision"], 0)

        dangling_root = self.tmp / "eco_dangling_file_root"
        (dangling_root / "phone").mkdir(parents=True, exist_ok=True)
        bridge.ecology_state_path(dangling_root).symlink_to(self.tmp / "missing_target.json")
        st_d, err_d = bridge.read_stored_ecology_zero_write(dangling_root)
        self.assertEqual(err_d, "V03_ECOLOGY_STATE_SYMLINK")
        self.assertEqual(st_d["revision"], 0)


if __name__ == "__main__":
    unittest.main()
