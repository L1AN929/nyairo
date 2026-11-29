#!/usr/bin/env python3
"""Wave 49 acceptance tests: Dynamic Catalog Sensory Fields, Sample Stock Idempotency,
Public Storefront Signals, Store Tiers, and LLM Adapter JSON-Object Fallback.

Covers (100% offline, local loopback mock HTTP server only):
1. Bounded vegetarian-safe sensory & ingredient fields (`aroma_cn` on drinks/meals/snacks,
   `sweetness_cn`, `sweetness_level`, `warmth_cn`, `warmth_effect`, `ingredients_cn`) in
   `validate_candidate_item`, `register_catalog_batch`, and zero-write `read_dynamic_catalog_zero_write`.
2. Atomic & idempotent `decrement_event_sample_stock` for `tea_tasting` events (including
   post-zero replay, out-of-stock refusal, 8-thread concurrency, and Forget Barrier).
3. `STORE_DEFAULT_TIERS`, zero-write `topology.json` `store_tier` override, whitelist inclusion,
   and `register_catalog_batch` tier-bounds enforcement vs. `patina_trade_in` / `skip_tier_bounds=True`.
4. Public signal feedback affinity in `_deterministic_propose_batch` & `generate_world_content_batch`
   (`book_swap` on public book orders, `drink_warm`/`tea_tasting` on warm drink sales, zero
   duplicate existing names, zero private leaks).
5. `world_content_llm_adapter`: bounded `public_placed_orders_only` (`<= 6`) and
   `store_sales_counts` (`<= 10`), dynamic tier-synced prompt price/stock hints, and
   `CHIYO_LLM_JSON_OBJECT_MODE` (`auto | true | false`) with at-most-1 HTTP 400 fallback
   retry and zero budget double-charging.
6. Strict UTF-8 LF, zero BOM, zero CR, zero `unicode.So`, zero pronouns, zero meat/seafood hygiene.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import unicodedata
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Optional
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
for _p in (
    REPO_ROOT,
    REPO_ROOT / "components",
    REPO_ROOT / "components" / "world" / "scripts",
    REPO_ROOT / "components" / "life" / "scripts",
):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from components.life.scripts import life_request_budget as lrb  # noqa: E402
from components.life.scripts import v02_representation_lease_forget as forget_mod  # noqa: E402
from components.world.scripts import world_content_catalog as catalog  # noqa: E402
from components.world.scripts import world_content_generator as generator  # noqa: E402
from components.world.scripts import world_content_llm_adapter as adapter  # noqa: E402


T0_ISO = "2026-11-26T10:00:00+08:00"
TEST_API_KEY = "sk-w49-test-secret-key-112233445566"

FORBIDDEN_MEAT_SEAFOOD_WORDS: tuple[str, ...] = (
    "\u732a\u8089",
    "\u725b\u8089",
    "\u9e21\u8089",
    "\u9c7c",
    "\u867e",
    "\u8783",
    "\u87f9",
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
    path.write_bytes((json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))


def _snapshot_tree(root: Path) -> dict[str, tuple[int, int]]:
    out: dict[str, tuple[int, int]] = {}
    if not root.exists():
        return out
    for p in sorted(root.rglob("*")):
        try:
            st = p.lstat()
            out[p.relative_to(root).as_posix()] = (int(st.st_size), int(st.st_mtime_ns))
        except OSError:
            pass
    return out


class _LoopbackJsonModeServer:
    """Thread-safe local fake OpenAI server to test `response_format` and HTTP 400 fallback."""

    def __init__(self) -> None:
        self.requests: list[dict[str, Any]] = []
        self.mode: str = "accept_all"
        self._lock = threading.Lock()
        parent = self

        class _Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return

            def do_POST(self) -> None:  # noqa: N802
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length).decode("utf-8", errors="replace")
                try:
                    req_body = json.loads(raw)
                except ValueError:
                    req_body = {"raw": raw}
                with parent._lock:
                    parent.requests.append(dict(req_body))
                    mode = parent.mode

                has_rf = "response_format" in req_body
                if mode == "reject_rf_400_then_ok" and has_rf:
                    status = 400
                    body = json.dumps(
                        {"error": {"message": "response_format json_object is not supported by this model"}}
                    ).encode("utf-8")
                elif mode == "always_reject_rf_400":
                    status = 400
                    body = json.dumps(
                        {"error": {"message": "unsupported parameter: response_format json_object"}}
                    ).encode("utf-8")
                elif mode == "unrelated_400":
                    status = 400
                    body = json.dumps(
                        {"error": {"message": "invalid model identifier"}}
                    ).encode("utf-8")
                else:
                    status = 200
                    content = {
                        "items": [
                            {
                                "template_id": "drink_warm",
                                "name_cn": "烤杏仁燕麦热饮",
                                "description_cn": "微火烤香杏仁碎配温热燕麦奶",
                                "price_tier": "standard",
                                "price": 460,
                                "stock_initial": 4,
                                "portions": 1,
                                "aroma_cn": "焦糖杏仁与燕麦谷香",
                                "taste_note_cn": "醇厚微甜顺口",
                                "sweetness_cn": "微甜不腻",
                                "sweetness_level": "light",
                                "warmth_cn": "捧手温热",
                                "warmth_effect": "warming",
                                "ingredients_cn": ["烤杏仁", "燕麦奶", "少许桂花"],
                            }
                        ],
                        "events": [],
                    }
                    body = json.dumps(
                        {
                            "id": "cmpl_w49_ok",
                            "model": "fake/w49-model",
                            "choices": [
                                {
                                    "index": 0,
                                    "finish_reason": "stop",
                                    "message": {
                                        "role": "assistant",
                                        "content": json.dumps(content, ensure_ascii=False),
                                    },
                                }
                            ],
                            "usage": {
                                "prompt_tokens": 310,
                                "completion_tokens": 190,
                                "total_tokens": 500,
                            },
                        },
                        ensure_ascii=False,
                    ).encode("utf-8")

                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self.port = int(self._server.server_port)
        self.base_url = f"http://127.0.0.1:{self.port}/v1"
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()

    def clear(self) -> None:
        with self._lock:
            self.requests.clear()

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(timeout=3)


class TestWave49DynamicCatalogSignalsAndTiers(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="nyairo-w49-catalog-")
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_01_consumable_sensory_ingredient_fields_and_veg_safety(self) -> None:
        # Verify optional_fields extended on drink_warm, meal_light, and snack_portable.
        for tpl_id in ("drink_warm", "meal_light", "snack_portable"):
            opt = set(catalog.ITEM_CAPABILITY_TEMPLATES[tpl_id]["optional_fields"])
            for field in (
                "aroma_cn",
                "sweetness_cn",
                "sweetness_level",
                "warmth_cn",
                "warmth_effect",
                "ingredients_cn",
            ):
                self.assertIn(field, opt, (tpl_id, field))

        batch = catalog.register_catalog_batch(
            self.root,
            items=[
                {
                    "template_id": "drink_warm",
                    "store_id": "cafe",
                    "name_cn": "陈皮桂花乌龙热杯",
                    "aroma_cn": "干桂花与老陈皮暖香",
                    "taste_note_cn": "微苦回甘顺滑",
                    "sweetness_cn": "几乎无糖微甘",
                    "sweetness_level": "unsweetened",
                    "warmth_cn": "温热暖手",
                    "warmth_effect": "warming",
                    "ingredients_cn": ["重焙乌龙", "老陈皮", "干桂花", "老陈皮"],
                },
                {
                    "template_id": "meal_light",
                    "store_id": "bakery_corner",
                    "name_cn": "烤菌菇味噌热三明治",
                    "aroma_cn": "炙烤吐司与菌菇鲜香",
                    "taste_note_cn": "外脆内软咸香适中",
                    "sweetness_cn": "咸香无甜",
                    "sweetness_level": "unsweetened",
                    "warmth_cn": "刚出炉微烫",
                    "warmth_effect": "warming",
                    "ingredients_cn": ["全麦吐司", "香菇", "杏鲍菇", "白味噌"],
                },
                {
                    "template_id": "snack_portable",
                    "store_id": "home_goods_store",
                    "name_cn": "柠檬薄荷小脆饼铁盒",
                    "aroma_cn": "清新柑橘皮与薄荷香",
                    "taste_note_cn": "轻脆微酸带淡甜",
                    "sweetness_cn": "微甜清爽",
                    "sweetness_level": "light",
                    "warmth_cn": "清爽常温",
                    "warmth_effect": "cooling",
                    "ingredients_cn": ["低筋面粉", "风干柠檬皮", "鲜薄荷叶"],
                },
            ],
            operation_key="w49-sensory-01",
            now_iso=T0_ISO,
        )
        self.assertTrue(batch["ok"], batch)
        self.assertEqual(len(batch["registered_items"]), 3)

        before_read = _snapshot_tree(self.root)
        snap = catalog.read_dynamic_catalog_zero_write(self.root)
        self.assertEqual(_snapshot_tree(self.root), before_read)
        by_name = {row["name_cn"]: row for row in snap["items"]}

        tea = by_name["陈皮桂花乌龙热杯"]
        self.assertEqual(tea["sweetness_cn"], "几乎无糖微甘")
        self.assertEqual(tea["sweetness_level"], "unsweetened")
        self.assertEqual(tea["warmth_cn"], "温热暖手")
        self.assertEqual(tea["warmth_effect"], "warming")
        self.assertEqual(tea["ingredients_cn"], ["重焙乌龙", "老陈皮", "干桂花"])
        self.assertEqual(tea["matter_profile"]["ingredients_cn"], ["重焙乌龙", "老陈皮", "干桂花"])

        meal = by_name["烤菌菇味噌热三明治"]
        self.assertEqual(meal["aroma_cn"], "炙烤吐司与菌菇鲜香")
        self.assertEqual(meal["matter_profile"]["aroma_cn"], "炙烤吐司与菌菇鲜香")
        self.assertEqual(meal["warmth_effect"], "warming")

        snack = by_name["柠檬薄荷小脆饼铁盒"]
        self.assertEqual(snack["aroma_cn"], "清新柑橘皮与薄荷香")
        self.assertEqual(snack["sweetness_level"], "light")
        self.assertEqual(snack["warmth_effect"], "cooling")

        # Reject invalid bounds, invalid enums, and non-vegetarian ingredients.
        invalid_cases = [
            ({"sweetness_cn": "甜" * 25}, "INVALID_TEMPLATE_ATTRIBUTES"),
            ({"warmth_cn": "暖" * 25}, "INVALID_TEMPLATE_ATTRIBUTES"),
            ({"sweetness_level": "ultra_sweet"}, "INVALID_TEMPLATE_ATTRIBUTES"),
            ({"warmth_effect": "boiling"}, "INVALID_TEMPLATE_ATTRIBUTES"),
            ({"ingredients_cn": [f"食材{i}" for i in range(9)]}, "INVALID_TEMPLATE_ATTRIBUTES"),
            ({"ingredients_cn": ["超长纯素食材名称超过十六个字限制的测试项"]}, "INVALID_TEMPLATE_ATTRIBUTES"),
            ({"ingredients_cn": ["全麦粉", "\u732a\u8089"]}, "NON_VEGETARIAN_ITEM"),
            ({"aroma_cn": "烤\u9c7c干气味"}, "NON_VEGETARIAN_ITEM"),
        ]
        for extra_fields, expected_err in invalid_cases:
            cand = {
                "template_id": "meal_light",
                "store_id": "bakery_corner",
                "name_cn": "测试素食轻食",
                **extra_fields,
            }
            ok, norm, err = catalog.validate_candidate_item(cand)
            self.assertFalse(ok, extra_fields)
            self.assertIsNone(norm)
            self.assertEqual(err, expected_err, extra_fields)

    def test_02_decrement_event_sample_stock_idempotency_concurrency_and_barrier(self) -> None:
        reg = catalog.register_catalog_batch(
            self.root,
            items=[
                {
                    "template_id": "drink_warm",
                    "store_id": "cafe",
                    "name_cn": "试饮桂花焙茶",
                    "aroma_cn": "桂花炭香",
                    "sweetness_level": "light",
                    "warmth_effect": "warming",
                    "ingredients_cn": ["桂花", "焙茶"],
                }
            ],
            operation_key="w49-tea-seed",
            now_iso=T0_ISO,
        )
        tea_cid = reg["registered_items"][0]["catalog_item_id"]

        ev_reg = catalog.register_catalog_batch(
            self.root,
            events=[
                {
                    "template_id": "tea_tasting",
                    "event_id": "evt:cafe:tea_tasting:w49demo",
                    "venue_id": "cafe",
                    "title_cn": "秋日小杯试茶",
                    "featured_catalog_item_id": tea_cid,
                    "sample_stock": 2,
                    "start_at": "2026-11-26T14:00:00+08:00",
                    "end_at": "2026-11-26T17:00:00+08:00",
                },
                {
                    "template_id": "book_swap",
                    "event_id": "evt:old_bookshop:book_swap:w49demo",
                    "venue_id": "old_bookshop",
                    "title_cn": "旧书交换角",
                    "swap_titles": ["潮汐札记"],
                    "start_at": "2026-11-26T14:00:00+08:00",
                    "end_at": "2026-11-26T17:00:00+08:00",
                },
            ],
            operation_key="w49-evt-seed",
            now_iso=T0_ISO,
        )
        self.assertTrue(ev_reg["ok"], ev_reg)

        # Claim 1: stock 2 -> 1
        c1 = catalog.decrement_event_sample_stock(
            self.root,
            event_id="evt:cafe:tea_tasting:w49demo",
            participant_intent_id="intent-guest-01",
            now_iso=T0_ISO,
        )
        self.assertTrue(c1["ok"], c1)
        self.assertEqual(c1["remaining_stock"], 1)
        self.assertFalse(c1["already_claimed"])
        self.assertEqual(c1["featured_catalog_item_id"], tea_cid)

        # Idempotent replay of claim 1: stock stays 1, already_claimed=True
        c1_rep = catalog.decrement_event_sample_stock(
            self.root,
            event_id="evt:cafe:tea_tasting:w49demo",
            participant_intent_id="intent-guest-01",
            now_iso=T0_ISO,
        )
        self.assertTrue(c1_rep["ok"], c1_rep)
        self.assertEqual(c1_rep["remaining_stock"], 1)
        self.assertTrue(c1_rep["already_claimed"])
        self.assertEqual(c1_rep["featured_catalog_item_id"], tea_cid)

        # Claim 2: stock 1 -> 0
        c2 = catalog.decrement_event_sample_stock(
            self.root,
            event_id="evt:cafe:tea_tasting:w49demo",
            participant_intent_id="intent-guest-02",
            now_iso=T0_ISO,
        )
        self.assertTrue(c2["ok"], c2)
        self.assertEqual(c2["remaining_stock"], 0)
        self.assertFalse(c2["already_claimed"])

        # Replay of claim 2 even when stock == 0 still returns ok=True, already_claimed=True!
        c2_rep = catalog.decrement_event_sample_stock(
            self.root,
            event_id="evt:cafe:tea_tasting:w49demo",
            participant_intent_id="intent-guest-02",
            now_iso=T0_ISO,
        )
        self.assertTrue(c2_rep["ok"], c2_rep)
        self.assertEqual(c2_rep["remaining_stock"], 0)
        self.assertTrue(c2_rep["already_claimed"])

        # Claim 3 (new intent) refused when stock == 0
        c3 = catalog.decrement_event_sample_stock(
            self.root,
            event_id="evt:cafe:tea_tasting:w49demo",
            participant_intent_id="intent-guest-03",
            now_iso=T0_ISO,
        )
        self.assertFalse(c3["ok"], c3)
        self.assertEqual(c3["remaining_stock"], 0)
        self.assertFalse(c3["already_claimed"])
        self.assertEqual(c3["reason_code"], "EVENT_SAMPLE_OUT_OF_STOCK")
        self.assertEqual(c3["featured_catalog_item_id"], tea_cid)

        # Non-tea_tasting event rejected cleanly
        non_tea = catalog.decrement_event_sample_stock(
            self.root,
            event_id="evt:old_bookshop:book_swap:w49demo",
            participant_intent_id="intent-book-01",
            now_iso=T0_ISO,
        )
        self.assertFalse(non_tea["ok"])
        self.assertEqual(non_tea["reason_code"], "EVENT_NOT_TEA_TASTING")

        # Verify read_dynamic_catalog_zero_write exposes events_by_id
        snap = catalog.read_dynamic_catalog_zero_write(self.root)
        ev_doc = snap["events_by_id"]["evt:cafe:tea_tasting:w49demo"]
        self.assertEqual(ev_doc["sample_stock"], 0)
        self.assertEqual(ev_doc["claimed_participant_intent_ids"], ["intent-guest-01", "intent-guest-02"])

        # 8-thread concurrent claim on stock=3 -> strictly 3 applied, 5 out-of-stock
        conc_root = self.root / "conc_tasting"
        conc_root.mkdir()
        catalog.register_catalog_batch(
            conc_root,
            events=[
                {
                    "template_id": "tea_tasting",
                    "event_id": "evt:cafe:tea_tasting:conc",
                    "venue_id": "cafe",
                    "featured_catalog_item_id": tea_cid,
                    "sample_stock": 3,
                    "start_at": "2026-11-26T14:00:00+08:00",
                    "end_at": "2026-11-26T17:00:00+08:00",
                }
            ],
            operation_key="w49-conc-evt",
            now_iso=T0_ISO,
        )
        sync = threading.Barrier(8)

        def _claim(idx: int) -> dict[str, Any]:
            sync.wait(timeout=10)
            return catalog.decrement_event_sample_stock(
                conc_root,
                event_id="evt:cafe:tea_tasting:conc",
                participant_intent_id=f"conc-guest-{idx:02d}",
                now_iso=T0_ISO,
            )

        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(_claim, range(8)))
        ok_res = [r for r in results if r["ok"] and not r["already_claimed"]]
        oos_res = [r for r in results if not r["ok"] and r.get("reason_code") == "EVENT_SAMPLE_OUT_OF_STOCK"]
        self.assertEqual(len(ok_res), 3, results)
        self.assertEqual(len(oos_res), 5, results)

        # Forget Barrier fail-closed blocks sample decrement with zero writes
        rlf_path = conc_root.joinpath(*forget_mod.STATE_REL_PATH)
        rlf_path.parent.mkdir(parents=True, exist_ok=True)
        rlf_path.write_text("{corrupt", encoding="utf-8")
        before_fc = _snapshot_tree(conc_root)
        fc_res = catalog.decrement_event_sample_stock(
            conc_root,
            event_id="evt:cafe:tea_tasting:conc",
            participant_intent_id="intent-after-corrupt",
            now_iso=T0_ISO,
        )
        self.assertFalse(fc_res["ok"])
        self.assertEqual(fc_res["reason_code"], "FORGET_BARRIER_BLOCKED")
        self.assertTrue(fc_res.get("barrier_fail_closed"))
        self.assertEqual(_snapshot_tree(conc_root), before_fc)

    def test_03_store_tiers_topology_override_and_catalog_bounds_enforcement(self) -> None:
        self.assertIn("store_tier", generator.PUBLIC_WORLD_CONTEXT_WHITELIST)
        for sid, expected_tier in (
            ("bakery_corner", "corner"),
            ("convenience_store", "corner"),
            ("home_goods_store", "neighborhood"),
            ("cafe", "artisan"),
            ("saeki_cafe", "artisan"),
            ("old_bookshop", "neighborhood"),
            ("craft_corner", "boutique"),
        ):
            self.assertEqual(generator.STORE_DEFAULT_TIERS.get(sid), expected_tier)
            self.assertEqual(generator.resolve_store_tier_zero_write(self.root, sid), expected_tier)

        # topology.json store_tier overrides STORE_DEFAULT_TIERS zero-write
        topo_root = self.root / "topo_inst"
        _write_json_lf(
            topo_root / "world-package" / "topology.json",
            {
                "locations": [
                    {"location_id": "bakery_corner", "name": "街角手作面包屋", "store_tier": "boutique"},
                ]
            },
        )
        before_topo = _snapshot_tree(topo_root)
        self.assertEqual(generator.resolve_store_tier_zero_write(topo_root, "bakery_corner"), "boutique")
        pub_ctx = generator._build_public_world_context_zero_write(
            topo_root,
            store_id="bakery_corner",
            now_dt=datetime(2026, 11, 26, 10, 0, tzinfo=timezone(timedelta(hours=8))),
        )
        self.assertEqual(pub_ctx["store_tier"], "boutique")
        self.assertEqual(pub_ctx["store_name"], "街角手作面包屋")
        self.assertEqual(_snapshot_tree(topo_root), before_topo)

        # register_catalog_batch enforces tier bounds by default: corner < boutique on same over-priced item
        bounds_root = self.root / "bounds_inst"
        bounds_root.mkdir()
        reg_corner = catalog.register_catalog_batch(
            bounds_root,
            items=[
                {
                    "template_id": "drink_warm",
                    "store_id": "bakery_corner",
                    "name_cn": "热红茶",
                    "price_tier": "standard",
                    "price": 9999,
                    "stock_initial": 50,
                }
            ],
            operation_key="w49-tier-corner",
            now_iso=T0_ISO,
        )
        reg_boutique = catalog.register_catalog_batch(
            bounds_root,
            items=[
                {
                    "template_id": "drink_warm",
                    "store_id": "craft_corner",
                    "name_cn": "热红茶",
                    "price_tier": "standard",
                    "price": 9999,
                    "stock_initial": 50,
                }
            ],
            operation_key="w49-tier-boutique",
            now_iso=T0_ISO,
        )
        corner_item = reg_corner["registered_items"][0]
        boutique_item = reg_boutique["registered_items"][0]
        self.assertLess(corner_item["price"], boutique_item["price"])
        self.assertLessEqual(corner_item["price"], 394)
        self.assertLessEqual(boutique_item["price"], 648)
        self.assertLessEqual(corner_item["stock_initial"], 6)
        self.assertLessEqual(boutique_item["stock_initial"], 4)
        self.assertEqual(corner_item["stock_remaining"], corner_item["stock_initial"])

        # patina_trade_in and explicit skip_tier_bounds=True preserve exact caller price & stock_initial=1
        reg_patina = catalog.register_catalog_batch(
            bounds_root,
            items=[
                {
                    "template_id": "desk_vessel",
                    "store_id": "old_bookshop",
                    "name_cn": "旧藏回流 · 粗陶杯",
                    "price": 1500,
                    "stock_initial": 1,
                    "patina_source_item_id": "owned_cup_01",
                }
            ],
            source_kind="patina_trade_in",
            trigger_reason="PATINA_RESHELF",
            operation_key="w49-patina-exempt",
            now_iso=T0_ISO,
        )
        patina_item = reg_patina["registered_items"][0]
        self.assertEqual(patina_item["price"], 1500)
        self.assertEqual(patina_item["stock_initial"], 1)

        reg_skip = catalog.register_catalog_batch(
            bounds_root,
            items=[
                {
                    "template_id": "drink_warm",
                    "store_id": "bakery_corner",
                    "name_cn": "限定礼盒茶",
                    "price": 1200,
                    "stock_initial": 1,
                }
            ],
            skip_tier_bounds=True,
            operation_key="w49-skip-bounds",
            now_iso=T0_ISO,
        )
        skip_item = reg_skip["registered_items"][0]
        self.assertEqual(skip_item["price"], 1200)
        self.assertEqual(skip_item["stock_initial"], 1)

    def test_04_public_signal_feedback_affinity_no_duplicates_and_no_private_leaks(self) -> None:
        # 1. Bookshop with public book order (+ private traps that must NEVER leak!)
        book_root = self.root / "book_signals"
        _write_json_lf(
            book_root / "world" / "npc_commitments_state.json",
            {
                "schema": "world.v09.npc_commitments.v1",
                "commitments": {
                    "cmt_pub_book_1": {
                        "commitment_id": "cmt_pub_book_1",
                        "kind": "BOOK_OR_ITEM_RESERVATION",
                        "venue_id": "old_bookshop",
                        "title_cn": "海角植物图鉴",
                        "state": "ORDERED",
                        "shared": True,
                        "private_note": "绝对不能外泄的私人读后感",
                    },
                    "cmt_priv_book_2": {
                        "commitment_id": "cmt_priv_book_2",
                        "kind": "BOOK_OR_ITEM_RESERVATION",
                        "venue_id": "old_bookshop",
                        "title_cn": "私密未公开草稿本",
                        "state": "ORDERED",
                        "shared": False,
                    },
                },
            },
        )
        book_res = generator.generate_world_content_batch(
            book_root,
            store_id="old_bookshop",
            trigger_reason="PUBLIC_SIGNAL_BOOK",
            operation_key="w49-gen-book-1",
            now_iso=T0_ISO,
        )
        self.assertTrue(book_res["ok"], book_res)
        self.assertEqual(book_res["llm_calls"], 0)
        self.assertEqual(book_res["registered_items"][0]["template_id"], "reading_booklet")
        self.assertTrue(
            any(ev["template_id"] == "book_swap" for ev in book_res["registered_events"]),
            book_res["registered_events"],
        )
        book_swap_ev = next(ev for ev in book_res["registered_events"] if ev["template_id"] == "book_swap")
        self.assertIn("海角植物图鉴", book_swap_ev["swap_titles"])
        dumped_book = json.dumps(book_res, ensure_ascii=False)
        self.assertNotIn("绝对不能外泄的私人读后感", dumped_book)
        self.assertNotIn("私密未公开草稿本", dumped_book)

        # 2. Cafe with strong warm-drink sales (total_sold) -> biases drink_warm + tea_tasting + zero duplicates!
        cafe_root = self.root / "cafe_signals"
        seed_drink = catalog.register_catalog_batch(
            cafe_root,
            items=[
                {
                    "template_id": "drink_warm",
                    "store_id": "cafe",
                    "name_cn": "慢焙桂花乌龙",
                    "price_tier": "standard",
                    "stock_initial": 5,
                    "season": "autumn",
                }
            ],
            operation_key="w49-seed-cafe-drink",
            now_iso="2026-11-24T10:00:00+08:00",
        )
        sold_cid = seed_drink["registered_items"][0]["catalog_item_id"]
        for i in range(3):
            dec = catalog.decrement_dynamic_item_stock(
                cafe_root,
                catalog_item_id=sold_cid,
                purchase_intent_id=f"sale-{i}",
                now_iso="2026-11-24T11:00:00+08:00",
            )
            self.assertTrue(dec["ok"], dec)

        cafe_res = generator.generate_world_content_batch(
            cafe_root,
            store_id="cafe",
            trigger_reason="SALES_FEEDBACK_RESTOCK",
            world_context={"season": "autumn", "weather": "clear"},
            operation_key="w49-gen-cafe-1",
            now_iso=T0_ISO,
        )
        self.assertTrue(cafe_res["ok"], cafe_res)
        self.assertEqual(cafe_res["llm_calls"], 0)
        self.assertEqual(cafe_res["clean_context"]["store_tier"], "artisan")
        self.assertEqual(cafe_res["clean_context"]["store_sales_counts"].get(sold_cid), 3)
        self.assertEqual(cafe_res["registered_items"][0]["template_id"], "drink_warm")
        # Zero duplicate existing names!
        new_names = [it["name_cn"] for it in cafe_res["registered_items"]]
        self.assertNotIn("慢焙桂花乌龙", new_names)
        self.assertEqual(len(new_names), len(set(new_names)))
        # Emits tea_tasting featuring the newly generated warm drink!
        tasting_evs = [ev for ev in cafe_res["registered_events"] if ev["template_id"] == "tea_tasting"]
        self.assertEqual(len(tasting_evs), 1, cafe_res["registered_events"])
        new_drink = cafe_res["registered_items"][0]
        self.assertEqual(tasting_evs[0]["featured_catalog_item_id"], new_drink["catalog_item_id"])
        # Artisan tier bounds applied cleanly on deterministic batch + sensory metadata populated!
        self.assertTrue(new_drink.get("sweetness_level") in catalog.ALLOWED_SWEETNESS_LEVELS)
        self.assertTrue(new_drink.get("warmth_effect") in catalog.ALLOWED_WARMTH_EFFECTS)
        self.assertTrue(len(new_drink.get("ingredients_cn") or []) >= 1)
        p_lo, p_hi = generator._price_bounds_jpy("drink", new_drink["price_tier"], "artisan")
        s_lo, s_hi = generator._stock_bounds("drink", "artisan")
        self.assertGreaterEqual(new_drink["price"], p_lo)
        self.assertLessEqual(new_drink["price"], p_hi)
        self.assertGreaterEqual(new_drink["stock_initial"], s_lo)
        self.assertLessEqual(new_drink["stock_initial"], s_hi)

    def test_05_llm_adapter_prompts_tier_sync_and_json_object_400_single_retry(self) -> None:
        # 1. Prompt injects bounded public orders (<=6) and sales counts (<=10) & syncs tier ranges.
        many_orders = [
            {
                "order_id": f"ord_{i:02d}",
                "store_id": "bakery_corner",
                "item_title_cn": f"公开预订面包{i}",
                "status": "ORDERED",
                "private_note": "绝不进提示词",
            }
            for i in range(10)
        ] + [
            {
                "order_id": "ord_private",
                "store_id": "bakery_corner",
                "item_title_cn": "私密隐藏订单",
                "shared": False,
            }
        ]
        many_sales = {f"shop_item:bakery_corner:food:{i:08x}": i + 1 for i in range(15)}
        sys_corner, usr_corner = adapter.build_world_content_prompts(
            {
                "world_id": "shiomi_city",
                "theme": "coastal",
                "season": "autumn",
                "weather": "clear",
                "store_id": "bakery_corner",
                "store_name": "街角面包房",
                "store_tier": "corner",
                "allowed_templates": ["drink_warm", "snack_portable"],
                "public_placed_orders_only": many_orders,
                "store_sales_counts": many_sales,
            }
        )
        sys_boutique, usr_boutique = adapter.build_world_content_prompts(
            {
                "world_id": "shiomi_city",
                "theme": "coastal",
                "season": "autumn",
                "weather": "clear",
                "store_id": "craft_corner",
                "store_name": "手作器物角",
                "store_tier": "boutique",
                "allowed_templates": ["drink_warm", "desk_vessel"],
                "public_placed_orders_only": [],
                "store_sales_counts": {},
            }
        )
        self.assertIn("store_tier=corner", sys_corner)
        self.assertIn("store_tier=boutique", sys_boutique)
        self.assertNotEqual(sys_corner, sys_boutique)
        self.assertNotIn("绝不进提示词", usr_corner)
        self.assertNotIn("私密隐藏订单", usr_corner)

        payload_json_str = usr_corner.split("\n", 1)[1]
        payload_obj = json.loads(payload_json_str)
        self.assertEqual(payload_obj["public_stats_scope"], "public_storefront_only")
        self.assertEqual(payload_obj["store_tier"], "corner")
        self.assertEqual(len(payload_obj["public_placed_orders_only"]), 6)
        self.assertEqual(len(payload_obj["store_sales_counts"]), 10)
        # Highest sales counts (15 down to 6) are retained!
        self.assertEqual(min(payload_obj["store_sales_counts"].values()), 6)
        self.assertEqual(max(payload_obj["store_sales_counts"].values()), 15)

        boutique_payload = json.loads(usr_boutique.split("\n", 1)[1])
        self.assertLess(
            payload_obj["tier_price_stock_ranges"]["drink_warm"]["price_jpy"][1],
            boutique_payload["tier_price_stock_ranges"]["drink_warm"]["price_jpy"][1],
        )

        # 2. CHIYO_LLM_JSON_OBJECT_MODE modes + HTTP 400 single fallback retry without double-charging budget!
        server = _LoopbackJsonModeServer()
        try:
            base_env = {
                "NYA02_MODEL_BASE_URL": server.base_url,
                "NYA02_MODEL_NAME": "fake/w49-model",
                "NYA02_MODEL_API_KEY": TEST_API_KEY,
                "NYA02_MODEL_PROVIDER": "custom-fake",
            }
            # Mode 'false': omits response_format
            with mock.patch.dict(os.environ, {**base_env, "CHIYO_LLM_JSON_OBJECT_MODE": "false"}, clear=True):
                fn_false = adapter.build_live_world_content_llm_proposal_fn()
                out_false = fn_false({"store_id": "cafe", "season": "autumn"})
                self.assertEqual(len(out_false["items"]), 1)
                self.assertEqual(len(server.requests), 1)
                self.assertNotIn("response_format", server.requests[0])
                self.assertFalse(fn_false.last_metadata["request_json_object_initial"])
                self.assertFalse(fn_false.last_metadata["json_object_fallback_retried"])

            # Mode 'auto' (default): sends response_format={'type': 'json_object'}
            server.clear()
            with mock.patch.dict(os.environ, base_env, clear=True):
                fn_auto = adapter.build_live_world_content_llm_proposal_fn()
                out_auto = fn_auto({"store_id": "cafe", "season": "autumn"})
                self.assertEqual(len(out_auto["items"]), 1)
                self.assertEqual(len(server.requests), 1)
                self.assertEqual(server.requests[0].get("response_format"), {"type": "json_object"})
                self.assertTrue(fn_auto.last_metadata["request_json_object_initial"])
                self.assertFalse(fn_auto.last_metadata["json_object_fallback_retried"])

            # Mode 'auto' + HTTP 400 response_format unsupported -> 1 retry without response_format, 1 budget reserve!
            server.clear()
            server.mode = "reject_rf_400_then_ok"
            budget_root = self.root / "budget_400_retry"
            budget = lrb.LifeRequestBudget(budget_root, utc_day_max=20, daily_token_budget=50_000)
            gen_root = self.root / "gen_400_retry"
            gen_root.mkdir()
            with mock.patch.dict(os.environ, base_env, clear=True):
                fn_retry = adapter.build_live_world_content_llm_proposal_fn()
                res = generator.generate_world_content_batch(
                    gen_root,
                    store_id="cafe",
                    trigger_reason="W49_400_RETRY",
                    llm_proposal_fn=fn_retry,
                    budget=budget,
                    est_tokens=1200,
                    operation_key="w49-retry-ok-01",
                    now_iso=T0_ISO,
                )
            self.assertTrue(res["ok"], res)
            self.assertEqual(len(server.requests), 2)
            self.assertEqual(server.requests[0].get("response_format"), {"type": "json_object"})
            self.assertNotIn("response_format", server.requests[1])
            self.assertTrue(fn_retry.last_metadata["json_object_fallback_retried"])
            self.assertFalse(fn_retry.last_metadata["request_json_object_final"])
            # Budget reserved strictly ONCE (zero double-charge!)
            b_view = budget.view(now=datetime.fromisoformat(T0_ISO))
            self.assertEqual(b_view["utc_day_calls"], 1)
            self.assertEqual(b_view["utc_day_tokens"], 1200)
            # Sensory fields from LLM persisted through catalog cleanly!
            stored = res["registered_items"][0]
            self.assertEqual(stored["sweetness_cn"], "微甜不腻")
            self.assertEqual(stored["sweetness_level"], "light")
            self.assertEqual(stored["warmth_effect"], "warming")
            self.assertEqual(stored["ingredients_cn"], ["烤杏仁", "燕麦奶", "少许桂花"])

            # Always HTTP 400 response_format unsupported -> AT MOST 1 retry (total 2 requests), then error!
            server.clear()
            server.mode = "always_reject_rf_400"
            with mock.patch.dict(os.environ, {**base_env, "CHIYO_LLM_JSON_OBJECT_MODE": "true"}, clear=True):
                fn_fail = adapter.build_live_world_content_llm_proposal_fn()
                with self.assertRaises(adapter.WorldContentLLMGenerationError) as ctx_err:
                    fn_fail({"store_id": "cafe", "season": "autumn"})
            self.assertEqual(len(server.requests), 2)
            self.assertTrue(ctx_err.exception.meta.get("json_object_fallback_retried"))

            # Unrelated HTTP 400 -> 0 retries (total 1 request)
            server.clear()
            server.mode = "unrelated_400"
            with mock.patch.dict(os.environ, base_env, clear=True):
                fn_unrel = adapter.build_live_world_content_llm_proposal_fn()
                with self.assertRaises(adapter.WorldContentLLMGenerationError):
                    fn_unrel({"store_id": "cafe", "season": "autumn"})
            self.assertEqual(len(server.requests), 1)
        finally:
            server.close()

    def test_06_owned_files_source_hygiene(self) -> None:
        owned_files = (
            REPO_ROOT / "components" / "world" / "scripts" / "world_content_catalog.py",
            REPO_ROOT / "components" / "world" / "scripts" / "world_content_generator.py",
            REPO_ROOT / "components" / "world" / "scripts" / "world_content_llm_adapter.py",
            Path(__file__).resolve(),
        )
        for path in owned_files:
            raw = path.read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), f"BOM found in {path}")
            self.assertNotIn(b"\r", raw, f"CR byte found in {path}")
            text = raw.decode("utf-8")
            emojis = [ch for ch in text if unicodedata.category(ch) == "So"]
            self.assertEqual(emojis, [], f"unicode.So characters in {path}: {emojis[:5]!r}")
            for pron in FORBIDDEN_PRONOUN_OR_NAME_TOKENS:
                self.assertEqual(text.count(pron), 0, f"Forbidden pronoun/name {pron!r} in {path}")
            for meat in FORBIDDEN_MEAT_SEAFOOD_WORDS:
                self.assertNotIn(meat, text, f"Forbidden non-vegetarian token {meat!r} in {path}")


if __name__ == "__main__":
    unittest.main()
