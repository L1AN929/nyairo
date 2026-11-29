#!/usr/bin/env python3
"""Wave 38 acceptance tests: Shopkeeper self-reserve keepsakes & chalkboard/surplus projections (Ch.121 & Ch.130 §四).

Verifies (100% offline, llm_calls == 0):
1. Deterministic non-meat ``keeper_obsession`` profiles on all 5 town regulars and
   ``CatalogKeeperReserveSpec`` + 2 canonical keepsakes in ``world_content_catalog``.
2. Ordinary cash purchase (``unlock_via="cash"``) on ``keeper_reserved=True`` items
   returns/raises structured ``409 KEEPER_SELF_RESERVED`` containing ``店主自留 · 暂不出售``
   with zero stock mutation and zero disk writes on unseeded roots.
3. ``unlock_via="item_swap"`` with matching ``swap_item_ref`` succeeds with
   ``price_paid_cents == 0`` and ``unlocked_by == "item_swap"``; non-matching refs fail ``409``.
4. ``unlock_via="close_regular_courtesy"`` succeeds ONLY when ``day_root`` proves real
   ``familiarity_tier == "close_regular"`` (and Forget Barrier is clean); fails ``409`` otherwise.
5. ``read_living_town_snapshot`` exposes ``keeper_obsessions``, ``chalkboard_crossed_out``, and
   ``rainy_half_price_bag_available`` with 100% zero-write (even on non-existent ``day_root``),
   symlink guard on ``world/v05_living_town.json`` & ``world/``, and Unified Forget Barrier
   ``fail_closed`` + per-entity filtering.
6. Pure UTF-8 without BOM, pure LF (``\\n``), zero ``unicode.So`` emojis, and zero meat/seafood words.
"""
from __future__ import annotations

import json
import os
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

import v02_representation_lease_forget as forget_mod  # noqa: E402
import v05_living_town_engine as town_engine  # noqa: E402
import world_content_catalog as catalog  # noqa: E402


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


class TestWave38KeeperSelfReserveAndChalk(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="nyairo-w38-keeper-")
        self.tmp = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_01_keeper_obsession_profiles_and_keepsake_catalog_schema(self) -> None:
        # 1. Default CatalogKeeperReserveSpec fields.
        default_spec = catalog.CatalogKeeperReserveSpec()
        self.assertFalse(default_spec.keeper_reserved)
        self.assertEqual(default_spec.keeper_regular_id, "")
        self.assertEqual(default_spec.keeper_swap_want_cn, "")
        self.assertEqual(default_spec.keeper_swap_item_refs, ())

        # 2. Ordinary catalog item gets safe default keeper metadata.
        ok_ord, norm_ord, err_ord = catalog.validate_candidate_item(
            {
                "template_id": "drink_warm",
                "store_id": "bakery_corner",
                "name_cn": "热焙大麦茶",
                "price_tier": "budget",
            }
        )
        self.assertTrue(ok_ord, err_ord)
        assert norm_ord is not None
        self.assertFalse(norm_ord["keeper_reserved"])
        self.assertEqual(norm_ord["keeper_regular_id"], "")
        self.assertEqual(norm_ord["keeper_swap_want_cn"], "")
        self.assertEqual(norm_ord["keeper_swap_item_refs"], ())

        # 3. Invalid keeper_reserved type or meat/seafood in swap_want_cn is rejected.
        ok_bad_bool, _, err_bad_bool = catalog.validate_candidate_item(
            {
                "template_id": "reading_booklet",
                "store_id": "old_bookshop",
                "name_cn": "旧册子",
                "keeper_reserved": "yes",
            }
        )
        self.assertFalse(ok_bad_bool)
        self.assertEqual(err_bad_bool, "INVALID_KEEPER_RESERVE_SPEC")

        ok_bad_meat, _, err_bad_meat = catalog.validate_candidate_item(
            {
                "template_id": "desk_vessel",
                "store_id": "bakery_corner",
                "name_cn": "粗陶罐",
                "keeper_reserved": True,
                "keeper_swap_want_cn": "一碟小\u9c7c干",
            }
        )
        self.assertFalse(ok_bad_meat)
        self.assertEqual(err_bad_meat, "INVALID_KEEPER_RESERVE_SPEC")

        # 4. Builtin keepsakes match living-town keeper_obsession profiles.
        keepsakes = catalog.get_keeper_keepsake_items()
        self.assertEqual(len(keepsakes), 2)
        titles = {row["store_id"]: row["name_cn"] for row in keepsakes}
        self.assertEqual(titles["old_bookshop"], "店主自留 · 绝版旧诗集")
        self.assertEqual(titles["bakery_corner"], "店主自留 · 老面麦芽罐")

        for ks in keepsakes:
            self.assertTrue(ks["keeper_reserved"])
            self.assertEqual(ks["keeper_display_tag_cn"], "店主自留 · 暂不出售")
            rid = ks["keeper_regular_id"]
            self.assertIn(rid, town_engine.KEEPER_OBSESSION_BY_REGULAR_ID)
            obs = town_engine.KEEPER_OBSESSION_BY_REGULAR_ID[rid]
            self.assertEqual(ks["catalog_item_id"], obs["reserved_item_id"])
            self.assertEqual(ks["name_cn"], obs["reserved_item_title_cn"])
            self.assertTrue(len(ks["keeper_swap_item_refs"]) >= 2)

        # 5. All 5 regulars carry deterministic non-meat keeper_obsession profiles.
        self.assertEqual(len(town_engine.REGULAR_BLUEPRINTS), 5)
        for bp in town_engine.REGULAR_BLUEPRINTS:
            obs_bp = bp.get("keeper_obsession")
            self.assertIsInstance(obs_bp, dict)
            self.assertEqual(obs_bp["keeper_regular_id"], bp["regular_id"])
            self.assertTrue(obs_bp["obsession_label_cn"])
            self.assertTrue(obs_bp["reserved_item_id"].startswith("shop_item:"))
            self.assertIn("店主自留", obs_bp["reserved_item_title_cn"])
            self.assertTrue(obs_bp["swap_want_cn"])
            self.assertGreaterEqual(len(obs_bp["swap_item_refs"]), 2)
            blob = json.dumps(obs_bp, ensure_ascii=False)
            for mw in FORBIDDEN_MEAT_SEAFOOD_WORDS:
                self.assertNotIn(mw, blob)

    def test_02_cash_purchase_refused_409_keeper_self_reserved_zero_write(self) -> None:
        empty_root = self.tmp / "unseeded_cash_refusal"
        before_unseeded = _snapshot_tree(empty_root)

        poem_item = next(
            x for x in catalog.KEEPER_KEEPSAKE_ITEMS if x["store_id"] == "old_bookshop"
        )
        poem_id = poem_item["catalog_item_id"]

        # Zero-write validation refuses cash purchase with 409 KEEPER_SELF_RESERVED.
        val_res = catalog.validate_catalog_purchase(
            poem_id,
            day_root=empty_root,
            unlock_via="cash",
        )
        self.assertFalse(val_res["ok"])
        self.assertEqual(val_res["status_code"], 409)
        self.assertEqual(val_res["reason_code"], "KEEPER_SELF_RESERVED")
        self.assertIn("店主自留 · 暂不出售", val_res["display_cn"])
        self.assertIsNone(val_res["unlocked_by"])
        self.assertFalse(empty_root.exists())
        self.assertEqual(_snapshot_tree(empty_root), before_unseeded)

        # raise_on_error=True raises WorldCatalogError with status_code=409 & reason_code=KEEPER_SELF_RESERVED.
        with self.assertRaises(catalog.WorldCatalogError) as ctx_err:
            catalog.validate_catalog_purchase(
                poem_item,
                day_root=empty_root,
                unlock_via="cash",
                raise_on_error=True,
            )
        self.assertEqual(ctx_err.exception.status_code, 409)
        self.assertEqual(ctx_err.exception.reason_code, "KEEPER_SELF_RESERVED")
        self.assertIn("店主自留 · 暂不出售", ctx_err.exception.display_cn)

        # Seeded catalog: cash checkout & decrement_dynamic_item_stock both refuse 409 without decrementing stock.
        seeded_root = self.tmp / "seeded_cash_refusal"
        seeded_root.mkdir(parents=True, exist_ok=True)
        seed_res = catalog.seed_keeper_keepsakes(
            seeded_root,
            operation_key="seed-w38-keepsakes",
            now_iso="2026-11-25T10:00:00+08:00",
        )
        self.assertTrue(seed_res["ok"], seed_res)
        snap_before = _snapshot_tree(seeded_root)

        chk_cash = catalog.checkout_catalog_item(
            seeded_root,
            catalog_item_id=poem_id,
            purchase_intent_id="try-cash-poem-1",
            unlock_via="cash",
            now_iso="2026-11-25T10:05:00+08:00",
        )
        self.assertFalse(chk_cash["ok"])
        self.assertEqual(chk_cash["status_code"], 409)
        self.assertEqual(chk_cash["reason_code"], "KEEPER_SELF_RESERVED")
        self.assertIn("店主自留 · 暂不出售", chk_cash["display_cn"])
        self.assertEqual(chk_cash["stock_remaining"], 1)
        self.assertEqual(_snapshot_tree(seeded_root), snap_before)

        dec_cash = catalog.decrement_dynamic_item_stock(
            seeded_root,
            catalog_item_id=poem_id,
            purchase_intent_id="try-cash-poem-2",
            now_iso="2026-11-25T10:06:00+08:00",
        )
        self.assertFalse(dec_cash["ok"])
        self.assertEqual(dec_cash["status_code"], 409)
        self.assertEqual(dec_cash["reason_code"], "KEEPER_SELF_RESERVED")
        self.assertIn("店主自留 · 暂不出售", dec_cash["display_cn"])
        cat_snap = catalog.read_dynamic_catalog_zero_write(seeded_root)
        self.assertEqual(cat_snap["items_by_id"][poem_id]["stock_remaining"], 1)

    def test_03_item_swap_unlocks_with_zero_price_paid_cents_and_decrements_stock(self) -> None:
        swap_root = self.tmp / "swap_unlock_root"
        swap_root.mkdir(parents=True, exist_ok=True)
        catalog.seed_keeper_keepsakes(
            swap_root,
            operation_key="seed-swap-keepsakes",
            now_iso="2026-11-25T11:00:00+08:00",
        )
        poem_id = next(
            x["catalog_item_id"]
            for x in catalog.KEEPER_KEEPSAKE_ITEMS
            if x["store_id"] == "old_bookshop"
        )
        jar_id = next(
            x["catalog_item_id"]
            for x in catalog.KEEPER_KEEPSAKE_ITEMS
            if x["store_id"] == "bakery_corner"
        )

        # Non-matching swap_item_ref fails with 409 KEEPER_SELF_RESERVED.
        wrong_swap = catalog.checkout_catalog_item(
            swap_root,
            catalog_item_id=poem_id,
            purchase_intent_id="swap-wrong-ref",
            unlock_via="item_swap",
            swap_item_ref="unrelated_plastic_clip",
            now_iso="2026-11-25T11:05:00+08:00",
        )
        self.assertFalse(wrong_swap["ok"])
        self.assertEqual(wrong_swap["status_code"], 409)
        self.assertEqual(wrong_swap["reason_code"], "KEEPER_SELF_RESERVED")
        self.assertIn("店主自留 · 暂不出售", wrong_swap["display_cn"])

        # Valid matching swap_item_ref succeeds with price_paid_cents == 0 and unlocked_by == "item_swap".
        val_swap = catalog.validate_catalog_purchase(
            poem_id,
            day_root=swap_root,
            unlock_via="item_swap",
            swap_item_ref="woodcut_exlibris",
        )
        self.assertTrue(val_swap["ok"], val_swap)
        self.assertEqual(val_swap["status_code"], 200)
        self.assertEqual(val_swap["price_paid_cents"], 0)
        self.assertEqual(val_swap["unlocked_by"], "item_swap")

        ok_swap = catalog.checkout_catalog_item(
            swap_root,
            catalog_item_id=poem_id,
            purchase_intent_id="swap-poem-ok-1",
            unlock_via="item_swap",
            swap_item_ref="woodcut_exlibris",
            now_iso="2026-11-25T11:10:00+08:00",
        )
        self.assertTrue(ok_swap["ok"], ok_swap)
        self.assertEqual(ok_swap["status"], "applied")
        self.assertEqual(ok_swap["status_code"], 200)
        self.assertEqual(ok_swap["price_paid_cents"], 0)
        self.assertEqual(ok_swap["unlocked_by"], "item_swap")
        self.assertEqual(ok_swap["matched_swap_item_ref"], "woodcut_exlibris")
        self.assertEqual(ok_swap["stock_remaining"], 0)

        # Idempotent replay preserves unlocked_by and price_paid_cents == 0.
        replay_swap = catalog.checkout_catalog_item(
            swap_root,
            catalog_item_id=poem_id,
            purchase_intent_id="swap-poem-ok-1",
            unlock_via="item_swap",
            swap_item_ref="woodcut_exlibris",
            now_iso="2026-11-25T11:10:00+08:00",
        )
        self.assertTrue(replay_swap["ok"])
        self.assertEqual(replay_swap["status"], "already_applied")
        self.assertEqual(replay_swap["price_paid_cents"], 0)
        self.assertEqual(replay_swap["unlocked_by"], "item_swap")

        # Second distinct swap after stock hit 0 returns 409 ITEM_OUT_OF_STOCK.
        sold_out = catalog.checkout_catalog_item(
            swap_root,
            catalog_item_id=poem_id,
            purchase_intent_id="swap-poem-second",
            unlock_via="item_swap",
            swap_item_ref="rare_poetry_chapbook",
            now_iso="2026-11-25T11:15:00+08:00",
        )
        self.assertFalse(sold_out["ok"])
        self.assertEqual(sold_out["status_code"], 409)
        self.assertEqual(sold_out["reason_code"], "ITEM_OUT_OF_STOCK")

        # Bakery keepsake swaps cleanly via dried_wood_rose.
        ok_jar = catalog.checkout_catalog_item(
            swap_root,
            catalog_item_id=jar_id,
            purchase_intent_id="swap-jar-ok-1",
            unlock_via="item_swap",
            swap_item_ref="dried_wood_rose",
            now_iso="2026-11-25T11:20:00+08:00",
        )
        self.assertTrue(ok_jar["ok"], ok_jar)
        self.assertEqual(ok_jar["price_paid_cents"], 0)
        self.assertEqual(ok_jar["unlocked_by"], "item_swap")
        self.assertEqual(ok_jar["stock_remaining"], 0)

    def test_04_close_regular_courtesy_requires_real_close_regular_and_respects_forget_barrier(self) -> None:
        courtesy_root = self.tmp / "courtesy_root"
        poem_id = next(
            x["catalog_item_id"]
            for x in catalog.KEEPER_KEEPSAKE_ITEMS
            if x["store_id"] == "old_bookshop"
        )

        # 1. Missing/empty day_root cannot claim close_regular_courtesy (zero-write!).
        gate_empty = town_engine.check_keeper_courtesy_or_swap_zero_write(
            courtesy_root,
            "uncle_zhou",
            unlock_via="close_regular_courtesy",
        )
        self.assertFalse(gate_empty["allowed"])
        self.assertEqual(gate_empty["status_code"], 409)
        self.assertEqual(gate_empty["reason_code"], "KEEPER_SELF_RESERVED")
        self.assertFalse(courtesy_root.exists())

        # 2. Only 2 favors -> familiarity_tier == "regular" (not yet "close_regular") -> still 409!
        courtesy_root.mkdir(parents=True, exist_ok=True)
        catalog.seed_keeper_keepsakes(courtesy_root, now_iso="2026-11-25T12:00:00+08:00")
        for i in range(2):
            fav = town_engine.log_neighbor_favor(
                courtesy_root,
                regular_id="uncle_zhou",
                favor_kind="share_spare_book",
                note_cn=f"顺路带去旧诗刊第{i + 1}册",
                now_iso=f"2026-11-25T12:0{i + 1}:00+08:00",
            )
            self.assertEqual(fav["familiarity_tier"], "regular")

        not_close_yet = catalog.checkout_catalog_item(
            courtesy_root,
            catalog_item_id=poem_id,
            purchase_intent_id="try-courtesy-too-early",
            unlock_via="close_regular_courtesy",
            now_iso="2026-11-25T12:10:00+08:00",
        )
        self.assertFalse(not_close_yet["ok"])
        self.assertEqual(not_close_yet["status_code"], 409)
        self.assertEqual(not_close_yet["reason_code"], "KEEPER_SELF_RESERVED")

        # 3. 3rd favor reaches familiarity_tier == "close_regular" -> zero-write check & checkout succeed!
        fav3 = town_engine.log_neighbor_favor(
            courtesy_root,
            regular_id="uncle_zhou",
            favor_kind="watch_stall",
            note_cn="午后替旧书铺看了一会儿木柜台",
            now_iso="2026-11-25T12:15:00+08:00",
        )
        self.assertEqual(fav3["familiarity_tier"], "close_regular")

        before_check = _snapshot_tree(courtesy_root)
        gate_ok = town_engine.check_keeper_courtesy_or_swap_zero_write(
            courtesy_root,
            "uncle_zhou",
            unlock_via="close_regular_courtesy",
        )
        self.assertTrue(gate_ok["allowed"], gate_ok)
        self.assertEqual(gate_ok["unlocked_by"], "close_regular_courtesy")
        self.assertEqual(gate_ok["familiarity_tier"], "close_regular")
        self.assertEqual(_snapshot_tree(courtesy_root), before_check)

        # 4. If Forget Barrier is fail_closed (corrupt governance JSON), close_regular_courtesy MUST fail closed!
        rlf_path = courtesy_root.joinpath(*forget_mod.STATE_REL_PATH)
        rlf_path.parent.mkdir(parents=True, exist_ok=True)
        rlf_path.write_text("{corrupt_rlf", encoding="utf-8")

        gate_fc = town_engine.check_keeper_courtesy_or_swap_zero_write(
            courtesy_root,
            "uncle_zhou",
            unlock_via="close_regular_courtesy",
        )
        self.assertFalse(gate_fc["allowed"])
        self.assertTrue(gate_fc["barrier_fail_closed"])
        self.assertEqual(gate_fc["reason_code"], "KEEPER_SELF_RESERVED")

        chk_fc = catalog.checkout_catalog_item(
            courtesy_root,
            catalog_item_id=poem_id,
            purchase_intent_id="try-courtesy-under-fail-closed",
            unlock_via="close_regular_courtesy",
            now_iso="2026-11-25T12:20:00+08:00",
        )
        self.assertFalse(chk_fc["ok"])
        self.assertEqual(chk_fc["status_code"], 409)
        self.assertEqual(chk_fc["reason_code"], "KEEPER_SELF_RESERVED")

        # 5. Restore clean RLF state -> close_regular_courtesy checkout now succeeds cleanly!
        rlf_path.unlink()
        chk_ok = catalog.checkout_catalog_item(
            courtesy_root,
            catalog_item_id=poem_id,
            purchase_intent_id="courtesy-poem-ok-1",
            unlock_via="close_regular_courtesy",
            now_iso="2026-11-25T12:25:00+08:00",
        )
        self.assertTrue(chk_ok["ok"], chk_ok)
        self.assertEqual(chk_ok["status"], "applied")
        self.assertEqual(chk_ok["status_code"], 200)
        self.assertEqual(chk_ok["unlocked_by"], "close_regular_courtesy")
        self.assertEqual(chk_ok["price_paid_cents"], 0)
        self.assertEqual(chk_ok["stock_remaining"], 0)

    def test_05_snapshot_chalkboard_rainy_bag_zero_write_forget_barrier_and_symlink_guard(self) -> None:
        # 1. Non-existent day_root: 100% zero-write (directory not even created).
        missing_root = self.tmp / "non_existent_day_root"
        snap_missing = town_engine.read_living_town_snapshot(
            missing_root, now_iso="2026-11-25T10:30:00+08:00"
        )
        self.assertFalse(missing_root.exists())
        self.assertTrue(snap_missing["zero_write"])
        self.assertEqual(snap_missing["llm_calls"], 0)
        self.assertFalse(snap_missing["barrier_fail_closed"])
        self.assertEqual(len(snap_missing["keeper_obsessions"]), 5)
        self.assertEqual(snap_missing["chalkboard_crossed_out"], "")
        self.assertFalse(snap_missing["rainy_half_price_bag_available"])

        # 2. Rainy day progression: 15:00 (chalkboard crossed out, bag false) -> 19:45 (bag true) -> claimed (bag false).
        rain_root = self.tmp / "rainy_town_root"
        _write_json_lf(
            rain_root / "world" / "world_state.json",
            {
                "schema_version": "world.foundation.v0",
                "weather": "rain",
                "season": "autumn",
                "theme": "coastal",
            },
        )
        before_rain_read = _snapshot_tree(rain_root)
        snap_afternoon = town_engine.read_living_town_snapshot(
            rain_root, now_iso="2026-11-25T15:00:00+08:00"
        )
        self.assertEqual(_snapshot_tree(rain_root), before_rain_read)
        self.assertTrue(bool(snap_afternoon["chalkboard_crossed_out"]))
        self.assertEqual(
            snap_afternoon["chalkboard_crossed_out"],
            snap_afternoon["chalkboard_and_favors"]["chalkboard_crossed_out"],
        )
        self.assertFalse(snap_afternoon["rainy_half_price_bag_available"])

        snap_evening = town_engine.read_living_town_snapshot(
            rain_root, now_iso="2026-11-25T19:45:00+08:00"
        )
        self.assertEqual(_snapshot_tree(rain_root), before_rain_read)
        self.assertTrue(snap_evening["rainy_half_price_bag_available"])
        self.assertTrue(snap_evening["chalkboard_and_favors"]["rainy_half_price_bag_available"])

        # Runtime meat/seafood scan across all Wave 38 keeper/chalkboard/surplus projections!
        for snap_doc in (snap_missing, snap_afternoon, snap_evening):
            w38_slice = {
                "keeper_obsessions": snap_doc["keeper_obsessions"],
                "chalkboard_crossed_out": snap_doc["chalkboard_crossed_out"],
                "diner_special": snap_doc["chalkboard_and_favors"]["diner_special"],
                "surplus_bag_note_cn": snap_doc["chalkboard_and_favors"]["surplus_bag_note_cn"],
                "regular_obsessions": [r.get("keeper_obsession") for r in snap_doc["regulars"]],
                "keepsakes": catalog.get_keeper_keepsake_items(),
            }
            dumped = json.dumps(w38_slice, ensure_ascii=False)
            for mw in FORBIDDEN_MEAT_SEAFOOD_WORDS:
                self.assertNotIn(mw, dumped)

        # Claim surplus bag -> rainy_half_price_bag_available flips to False on same date.
        claim = town_engine.claim_surplus_bag(
            rain_root, actor_side="partner", now_iso="2026-11-25T19:50:00+08:00"
        )
        self.assertTrue(claim["ok"])
        snap_after_claim = town_engine.read_living_town_snapshot(
            rain_root, now_iso="2026-11-25T20:10:00+08:00"
        )
        self.assertFalse(snap_after_claim["rainy_half_price_bag_available"])

        # 3. Unified Forget Barrier per-entity filtering on next rainy evening (unclaimed).
        lin_item_id = town_engine.KEEPER_OBSESSION_BY_REGULAR_ID["auntie_lin"]["reserved_item_id"]
        _write_json_lf(
            rain_root.joinpath(*forget_mod.STATE_REL_PATH),
            {
                "schema_version": forget_mod.SCHEMA_VERSION,
                "revision": 1,
                "holds": {
                    "hold_w38_entities": {
                        "status": forget_mod.CASE_HOLD_PENDING,
                        "read_blocked": True,
                        "scoped_source_ids": [
                            "uncle_zhou",
                            lin_item_id,
                            snap_evening["chalkboard_crossed_out"],
                        ],
                    }
                },
                "sources": {},
                "derivations": {},
                "forget_cases": {},
            },
        )
        before_fg_read = _snapshot_tree(rain_root)
        snap_fg = town_engine.read_living_town_snapshot(
            rain_root, now_iso="2026-11-26T20:00:00+08:00"
        )
        self.assertEqual(_snapshot_tree(rain_root), before_fg_read)
        self.assertFalse(snap_fg["barrier_fail_closed"])
        reg_ids = [r["regular_id"] for r in snap_fg["regulars"]]
        obs_reg_ids = [o["keeper_regular_id"] for o in snap_fg["keeper_obsessions"]]
        self.assertNotIn("uncle_zhou", reg_ids)
        self.assertNotIn("uncle_zhou", obs_reg_ids)
        self.assertNotIn("auntie_lin", obs_reg_ids)
        self.assertIn("student_chen", obs_reg_ids)
        self.assertEqual(snap_fg["chalkboard_crossed_out"], "")
        self.assertNotIn("uncle_zhou", json.dumps(snap_fg, ensure_ascii=False))

        # Dynamic catalog with include_keeper_keepsakes=True also filters uncle_zhou & lin_item_id!
        cat_fg = catalog.read_dynamic_catalog_zero_write(
            rain_root, include_keeper_keepsakes=True
        )
        self.assertEqual(cat_fg["items"], [])
        self.assertGreaterEqual(cat_fg["barrier_filtered_count"], 2)

        # 4. Unified Forget Barrier fail_closed (corrupt RLF state) -> 0 regulars, 0 obsessions, 0 leaks, 0 writes!
        rain_root.joinpath(*forget_mod.STATE_REL_PATH).write_text("{broken_json", encoding="utf-8")
        before_fc = _snapshot_tree(rain_root)
        snap_fc = town_engine.read_living_town_snapshot(
            rain_root, now_iso="2026-11-26T20:05:00+08:00"
        )
        self.assertEqual(_snapshot_tree(rain_root), before_fc)
        self.assertTrue(snap_fc["barrier_fail_closed"])
        self.assertEqual(snap_fc["regulars"], [])
        self.assertEqual(snap_fc["keeper_obsessions"], [])
        self.assertEqual(snap_fc["chalkboard_crossed_out"], "")
        self.assertFalse(snap_fc["rainy_half_price_bag_available"])

        # 5. Symlink guard on world/v05_living_town.json and world/ directory.
        if os.name == "posix":
            outside_file = self.tmp / "outside_living_town.json"
            _write_json_lf(
                outside_file,
                {
                    "schema_version": town_engine.STATE_SCHEMA,
                    "regulars": {"uncle_zhou": {"familiarity_tier": "close_regular", "favor_count": 5}},
                },
            )
            sym_file_root = self.tmp / "sym_file_root"
            (sym_file_root / "world").mkdir(parents=True, exist_ok=True)
            (sym_file_root / "world" / "v05_living_town.json").symlink_to(outside_file)

            snap_sym_file = town_engine.read_living_town_snapshot(
                sym_file_root, now_iso="2026-11-26T20:10:00+08:00"
            )
            self.assertTrue(snap_sym_file["barrier_fail_closed"])
            self.assertEqual(snap_sym_file["reason_code"], "UNSAFE_SYMLINK")
            self.assertEqual(snap_sym_file["keeper_obsessions"], [])

            gate_sym = town_engine.check_keeper_courtesy_or_swap_zero_write(
                sym_file_root,
                "uncle_zhou",
                unlock_via="close_regular_courtesy",
            )
            self.assertFalse(gate_sym["allowed"])
            self.assertTrue(gate_sym["barrier_fail_closed"])

            sym_dir_root = self.tmp / "sym_dir_root"
            sym_dir_root.mkdir(parents=True, exist_ok=True)
            outside_dir = self.tmp / "outside_world_dir"
            outside_dir.mkdir(parents=True, exist_ok=True)
            (sym_dir_root / "world").symlink_to(outside_dir)
            snap_sym_dir = town_engine.read_living_town_snapshot(
                sym_dir_root, now_iso="2026-11-26T20:10:00+08:00"
            )
            self.assertTrue(snap_sym_dir["barrier_fail_closed"])
            self.assertEqual(snap_sym_dir["reason_code"], "UNSAFE_SYMLINK")

    def test_06_file_hygiene_no_bom_pure_lf_no_emoji_no_meat_words(self) -> None:
        owned_files = (
            REPO_ROOT / "components" / "world" / "scripts" / "world_content_catalog.py",
            REPO_ROOT / "components" / "world" / "scripts" / "v05_living_town_engine.py",
            REPO_ROOT / "tests" / "test_w38_keeper_self_reserve_and_chalk.py",
        )
        for fpath in owned_files:
            raw = fpath.read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), f"BOM found in {fpath}")
            self.assertNotIn(b"\r", raw, f"CR byte found in {fpath}")
            text = raw.decode("utf-8")
            so_chars = [ch for ch in text if unicodedata.category(ch) == "So"]
            self.assertEqual(so_chars, [], f"unicode.So chars in {fpath}: {so_chars!r}")
            for mw in FORBIDDEN_MEAT_SEAFOOD_WORDS:
                self.assertNotIn(mw, text, f"Forbidden meat/seafood token {mw!r} in {fpath}")


if __name__ == "__main__":
    unittest.main()
