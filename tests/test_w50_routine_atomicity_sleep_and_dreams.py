#!/usr/bin/env python3
"""Wave 50 verification: Daily Living Routine atomicity, sleep/wake hooks, elastic/idle, and dreams."""
from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unicodedata
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
for _p in (
    REPO_ROOT,
    REPO_ROOT / "components" / "life" / "scripts",
    REPO_ROOT / "components" / "world" / "scripts",
    REPO_ROOT / "components" / "phone",
):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from components.life.scripts import lived_memory_sink as mem_sink  # noqa: E402
from components.life.scripts import v02_v03_daily_loop_bridge as loop_bridge  # noqa: E402
from components.life.scripts import v03_clock_evaporation as clock_evap  # noqa: E402
from components.life.scripts import v04_elastic_play_learning as elastic_play  # noqa: E402
from components.life.scripts import v05_dreams_desires_foreshadow as dreams  # noqa: E402
from components.life.scripts import v09_daily_living_routine as routine  # noqa: E402
from components.phone import adult_intimacy_view as ai_view  # noqa: E402
from components.phone import emotional_tension_view as et_view  # noqa: E402
from components.phone import somatic_comfort_view as somatic_view  # noqa: E402
from components.phone import stance_containment_view as stance_view  # noqa: E402
from components.phone import v03_ecology_view as eco_view  # noqa: E402
from components.world.scripts import body_lived_needs as bln  # noqa: E402
from components.world.scripts import body_runtime as br  # noqa: E402
from components.world.scripts import instance_paths  # noqa: E402
from components.world.scripts import personal_objects_taxonomy as pot  # noqa: E402
from components.world.scripts import v04_neighborhood_living as v04_nb  # noqa: E402
from components.world.scripts import v05_living_town_engine as living_town  # noqa: E402
from components.world.scripts import v08_composable_body as comp_body  # noqa: E402
from components.world.scripts import v08_universal_matter as matter_engine  # noqa: E402
from components.world.scripts import world_content_catalog as catalog  # noqa: E402
from components.world.scripts import world_open_storefront as storefront  # noqa: E402

TZ_BJT = timezone(timedelta(hours=8))
DAY_ISO = "2026-11-26"
NEXT_DAY_ISO = "2026-11-27"

FORBIDDEN_PRONOUNS = ("\u5979", "\u4ed6", "\u5343\u4ee3")
FORBIDDEN_MEAT_TERMS = (
    "\u732a\u8089",
    "\u725b\u8089",
    "\u9e21\u8089",
    "\u9c7c",
    "\u867e",
    "\u87f9",
    "\u57f9\u6839",
    "\u706b\u817f",
    "\u6392\u9aa8",
    "\u70e4\u9e2d",
    "\u7f8a\u8089",
    "\u70b8\u9e21",
    "\u725b\u8169",
    "\u80a5\u725b",
    "\u4e94\u82b1\u8089",
    "\u814a\u8089",
    "\u9999\u80a0",
    "\u6d77\u9c9c",
)


def _dt(day_str: str, hhmm: str) -> datetime:
    y, m, d = (int(x) for x in day_str.split("-", 2))
    hh, mm = (int(x) for x in hhmm.split(":", 1))
    return datetime(y, m, d, hh, mm, tzinfo=TZ_BJT)


def _iso(day_str: str, hhmm: str) -> str:
    return _dt(day_str, hhmm).isoformat(timespec="seconds")


def _snap_tree(root: Path) -> dict[str, tuple[int, str]]:
    if not root.exists():
        return {}
    out: dict[str, tuple[int, str]] = {}
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root).as_posix()
        if p.is_file() and not p.is_symlink():
            out[rel] = (int(p.stat().st_size), hashlib.sha256(p.read_bytes()).hexdigest())
        else:
            out[rel] = (0, "dir")
    return out


def _seed_body_runtime(root: Path, *, now_iso: str, hunger: float = 0.65, thirst: float = 0.72, fatigue: float = 0.30) -> Path:
    paths = instance_paths.resolve_instance_paths(root)
    store = br.BodyStore(paths.body_dir)
    store.save_profile(br.build_profile())
    ln_prof = bln.save_profile(paths.body_dir, bln.build_profile(hunger=hunger, thirst=thirst, toilet=0.10))
    ln_st = bln.initial_state(ln_prof)
    ln_st["last_live_at"] = now_iso
    rt = br.initial_runtime(at=now_iso, lived_needs=ln_st)
    rt["somatic"]["fatigue"] = fatigue
    store.save_runtime(rt)
    return store.runtime_path


def _find_dream_hit_seed() -> str:
    for idx in range(500):
        cand = f"w50-dream-hit-seed-{idx}"
        digest = hashlib.sha256(cand.encode("utf-8")).digest()
        if (int.from_bytes(digest[:4], "big") % 10000) < dreams.DREAM_CHANCE_BPS:
            return cand
    raise AssertionError("Unable to find deterministic dream hit seed")


def _open_active_intimacy_permit(root: Path, *, now_iso: str) -> str:
    ai_view.apply_adult_intimacy_action(
        root,
        {
            "action": "configure_adult_gate",
            "adult_confirmed": True,
            "life_stage": "working_adult",
            "attested_by": "deployer",
            "feature_enabled": True,
            "deploy_tier_cap": "EXPLICIT",
            "solo_enabled": False,
        },
        now=now_iso,
    )
    ai_view.apply_adult_intimacy_action(
        root,
        {"action": "configure_body_profile", "preset": "neutral"},
        now=now_iso,
    )
    ai_view.apply_adult_intimacy_action(
        root,
        {
            "action": "confirm_preference_seed",
            "attested_by": "deployer",
            "desire_baseline": "moderate",
            "solo_inclination": "none",
            "stances": {
                "KISSING": "YES",
                "CARESSING_CLOTHED:user_to_subject": "YES",
                "CARESSING_BARE:user_to_subject": "YES",
                "UNDRESSING:user_to_subject": "YES",
                "MANUAL:user_to_subject": "YES",
                "ORAL:user_to_subject": "MAYBE",
                "INTERCOURSE": "YES",
                "ANAL:user_to_subject": "MAYBE",
                "TOYS:user_to_subject": "MAYBE",
            },
        },
        now=now_iso,
    )
    ai_view.apply_adult_intimacy_action(
        root,
        {
            "action": "register_render_route",
            "route_id": "w50_adult_route",
            "max_tier": "EXPLICIT",
            "adult_content_allowed": True,
            "policy_basis": "deployer_verified_adult_route",
            "set_default": True,
        },
        now=now_iso,
    )
    ai_view.apply_adult_intimacy_action(
        root,
        {
            "action": "update_partner_limits",
            "allow_subject_initiation": True,
            "preferred_tier": "EXPLICIT",
            "stances": {
                "KISSING": "YES",
                "CARESSING_CLOTHED:user_to_subject": "YES",
                "CARESSING_BARE:user_to_subject": "YES",
                "UNDRESSING:user_to_subject": "YES",
                "MANUAL:user_to_subject": "YES",
                "ORAL:user_to_subject": "YES",
                "INTERCOURSE": "YES",
            },
        },
        now=now_iso,
    )
    prop = ai_view.apply_adult_intimacy_action(
        root,
        {
            "action": "propose_scene",
            "operation_key": "w50_prop_sleep_test",
            "proposer": "partner",
            "categories": ["KISSING"],
        },
        now=now_iso,
    )
    pid = str(prop["action_receipt"]["permit_id"])
    ai_view.apply_adult_intimacy_action(
        root,
        {
            "action": "respond_scene",
            "permit_id": pid,
            "responder": "subject",
            "decision": "ACCEPT",
        },
        now=now_iso,
    )
    return pid


class Wave50RoutineAtomicitySleepAndDreamsTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="nyairo-w50-")
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_01_buy_small_item_atomicity_keeper_budget_stock_somatic_and_portions(self) -> None:
        rt_path = _seed_body_runtime(self.root, now_iso=_iso(DAY_ISO, "09:00"), hunger=0.70, thirst=0.80)
        catalog.seed_keeper_keepsakes(self.root, operation_key="w50-keepsakes", now_iso=_iso(DAY_ISO, "09:05"))
        ks_snap = catalog.read_dynamic_catalog_zero_write(
            self.root, include_out_of_stock=True, include_keeper_keepsakes=True, now_iso=_iso(DAY_ISO, "09:06")
        )
        keeper_item = next(it for it in ks_snap["items"] if bool(it.get("keeper_reserved")))
        keeper_id = keeper_item["catalog_item_id"]

        reg = catalog.register_catalog_batch(
            self.root,
            items=[
                {
                    "template_id": "drink_warm",
                    "store_id": "tea_house",
                    "name_cn": "炭焙陈皮热乌龙",
                    "description_cn": "温热回甘的秋日茶饮",
                    "price_tier": "standard",
                    "price": 420,
                    "stock_initial": 2,
                    "portions": 1,
                    "aroma_cn": "陈皮焙火茶香",
                    "taste_note_cn": "甘润顺喉",
                    "sweetness_cn": "微甜",
                    "warmth_cn": "热乎",
                    "ingredients_cn": ["乌龙茶", "老陈皮"],
                    "season": "autumn",
                },
                {
                    "template_id": "snack_portable",
                    "store_id": "home_goods_store",
                    "name_cn": "海盐杏仁酥铁盒",
                    "description_cn": "四份装酥饼，吃完空盒可留用",
                    "price_tier": "standard",
                    "price": 560,
                    "stock_initial": 2,
                    "portions": 4,
                    "taste_note_cn": "酥脆带海盐微甜",
                    "sweetness_cn": "微甜",
                    "warmth_cn": "常温",
                    "ingredients_cn": ["小麦粉", "杏仁", "海盐"],
                    "reusable_container_spec": {
                        "container_kind": "cookie_tin",
                        "label_cn": "雾蓝铁皮酥饼盒",
                        "capacity_slots": 4,
                        "drinkware": False,
                        "supported_capabilities": ["STORE_ITEMS", "ATTACH_LABEL", "ADD_NOTE"],
                    },
                    "season": "autumn",
                },
                {
                    "template_id": "desk_vessel",
                    "store_id": "home_goods_store",
                    "name_cn": "粗陶手捏马克杯",
                    "description_cn": "厚实素面书桌水杯",
                    "price_tier": "standard",
                    "price": 980,
                    "stock_initial": 1,
                    "material_cn": "粗陶",
                    "season": "autumn",
                },
            ],
            source_kind="manual_seed",
            trigger_reason="SEASON_ARRIVAL",
            operation_key="w50-buy-batch",
            now_iso=_iso(DAY_ISO, "09:10"),
        )
        self.assertTrue(reg["ok"], reg)
        by_name = {it["name_cn"]: it["catalog_item_id"] for it in reg["registered_items"]}
        tea_id = by_name["炭焙陈皮热乌龙"]
        tin_id = by_name["海盐杏仁酥铁盒"]
        mug_id = by_name["粗陶手捏马克杯"]

        # Seed economy near living floor to verify budget rejection BEFORE stock decrement
        eco_view.mutate_v03_ecology_view(
            self.root,
            {
                "action": "deliberate_purchase",
                "item_title": "日常备菜",
                "price_cents": 2800,
                "verdict": "afford_independently",
                "commit_spend": True,
                "operation_key": "w50-drain-budget",
            },
            actor_side="subject",
            now_iso=_iso(DAY_ISO, "09:15"),
        )
        _, eco_before = eco_view.read_v03_ecology_view(self.root, has_subject_capability=True, now_iso=_iso(DAY_ISO, "09:16"))
        bal_tight = int(eco_before["data"]["economy"]["available_balance_cents"])

        dl_state: dict[str, Any] = {}
        next_home = {
            "local_date": DAY_ISO,
            "current_activity": {"kind": "free_living", "primitive": "free_home", "started_hm": "11:00", "title_cn": "回屋", "away_from_home": False},
        }

        # Case A: KEEPER_SELF_RESERVED -> zero spend, zero decrement, zero consumption
        res_keep = routine.settle_slot_transition_effects(
            self.root,
            dl_state,
            {
                "local_date": DAY_ISO,
                "kind": "shop",
                "primitive": "casual_away",
                "started_hm": "10:00",
                "title_cn": "看中店主自留诗集",
                "away_from_home": True,
                "effect": {"verb": "BUY_SMALL_ITEM", "catalog_item_id": keeper_id, "item_title": keeper_item["name_cn"], "venue_cn": "旧书店", "price_cents": 120},
            },
            next_home,
            _dt(DAY_ISO, "10:30"),
        )
        self.assertTrue(any("keeper_reserved" in e for e in res_keep["settled_events"]), res_keep["settled_events"])
        _, eco_after_keep = eco_view.read_v03_ecology_view(self.root, has_subject_capability=True, now_iso=_iso(DAY_ISO, "10:31"))
        self.assertEqual(int(eco_after_keep["data"]["economy"]["available_balance_cents"]), bal_tight)
        ks_after = catalog.read_dynamic_catalog_zero_write(
            self.root, include_out_of_stock=True, include_keeper_keepsakes=True, now_iso=_iso(DAY_ISO, "10:31")
        )
        self.assertEqual(ks_after["items_by_id"][keeper_id]["stock_remaining"], keeper_item["stock_remaining"])

        # Case B: Budget insufficient (409) -> spend fails FIRST, stock untouched (stays 2)
        res_budget = routine.settle_slot_transition_effects(
            self.root,
            dl_state,
            {
                "local_date": DAY_ISO,
                "kind": "shop",
                "primitive": "casual_away",
                "started_hm": "10:35",
                "title_cn": "想买陈皮乌龙",
                "away_from_home": True,
                "effect": {"verb": "BUY_SMALL_ITEM", "catalog_item_id": tea_id, "item_title": "炭焙陈皮热乌龙", "venue_cn": "街角茶屋", "price_cents": 420},
            },
            next_home,
            _dt(DAY_ISO, "10:55"),
        )
        self.assertTrue(any("buy_skipped:budget" in e for e in res_budget["settled_events"]), res_budget["settled_events"])
        cat_after_budget = catalog.read_dynamic_catalog_zero_write(self.root, now_iso=_iso(DAY_ISO, "10:56"))
        self.assertEqual(cat_after_budget["items_by_id"][tea_id]["stock_remaining"], 2)

        # Top up wallet for real purchases
        eco_view.mutate_v03_ecology_view(
            self.root,
            {
                "action": "complete_independent_work",
                "job_kind": "proofreading_shift",
                "amount_cents": 5000,
                "title": "镇刊清样校对",
                "work_ref": "w50-wk-1",
                "operation_key": "w50-topup",
            },
            actor_side="subject",
            now_iso=_iso(DAY_ISO, "11:05"),
        )

        # Case C: dec_res["ok"] is False -> NO relief or consumption applied
        with mock.patch.object(catalog, "decrement_dynamic_item_stock", return_value={"ok": False, "reason_code": "SIMULATED_FAIL"}), mock.patch.object(
            loop_bridge, "settle_dynamic_item_consumption"
        ) as mock_cons:
            res_dec_fail = routine.settle_slot_transition_effects(
                self.root,
                dl_state,
                {
                    "local_date": DAY_ISO,
                    "kind": "shop",
                    "primitive": "casual_away",
                    "started_hm": "11:10",
                    "title_cn": "结账碰上售罄",
                    "away_from_home": True,
                    "effect": {"verb": "BUY_SMALL_ITEM", "catalog_item_id": tea_id, "item_title": "炭焙陈皮热乌龙", "venue_cn": "街角茶屋", "price_cents": 420},
                },
                next_home,
                _dt(DAY_ISO, "11:25"),
            )
            self.assertFalse(mock_cons.called)
            self.assertTrue(any("stock_dec_failed" in e for e in res_dec_fail["settled_events"]))

        # Case D: Valid single-portion warm drink -> debit + decrement + lived_needs_relief + thermal pulse + sensory memory + "日元"
        thirst_before = float(json.loads(rt_path.read_text(encoding="utf-8"))["lived_needs"]["levels"]["thirst"])
        pulse_calls: list[dict[str, Any]] = []
        orig_thermal = somatic_view.apply_thermal_drink_or_food_pulse

        def _spy_thermal(root_arg: Any, **kwargs: Any) -> dict[str, Any]:
            pulse_calls.append(dict(kwargs))
            return orig_thermal(root_arg, **kwargs)

        with mock.patch.object(somatic_view, "apply_thermal_drink_or_food_pulse", side_effect=_spy_thermal):
            res_tea = routine.settle_slot_transition_effects(
                self.root,
                dl_state,
                {
                    "local_date": DAY_ISO,
                    "kind": "shop",
                    "primitive": "casual_away",
                    "started_hm": "11:30",
                    "title_cn": "买热乌龙",
                    "away_from_home": True,
                    "effect": {"verb": "BUY_SMALL_ITEM", "catalog_item_id": tea_id, "item_title": "炭焙陈皮热乌龙", "venue_cn": "街角茶屋", "price_cents": 420},
                },
                next_home,
                _dt(DAY_ISO, "12:00"),
            )
        self.assertTrue(any(e.startswith(f"dyn_item:{tea_id}:") for e in res_tea["settled_events"]), res_tea["settled_events"])
        self.assertTrue(any(e.startswith(f"buy_somatic:{tea_id}:") for e in res_tea["settled_events"]), res_tea["settled_events"])
        self.assertEqual(len(pulse_calls), 1)
        self.assertEqual(pulse_calls[0]["warmth_effect"], "warming")
        thirst_after = float(json.loads(rt_path.read_text(encoding="utf-8"))["lived_needs"]["levels"]["thirst"])
        self.assertLess(thirst_after, thirst_before)
        trace_tea = dl_state["settled_traces"][-1]["summary_cn"]
        self.assertIn("420日元", trace_tea)
        rp_doc_tea = json.loads((self.root / "memory" / "v02_recall_projection_state.json").read_text(encoding="utf-8"))
        recall_blob = json.dumps(rp_doc_tea.get("memories") or {}, ensure_ascii=False)
        self.assertIn("微甜", recall_blob)
        self.assertIn("热乎", recall_blob)
        self.assertIn("老陈皮", recall_blob)

        # Case E: Multi-portion consumable (portions == 4) -> preserves portions_left == 3 > 0 in v08_universal_matter, NOT zeroed/repurposed
        res_tin = routine.settle_slot_transition_effects(
            self.root,
            dl_state,
            {
                "local_date": DAY_ISO,
                "kind": "shop",
                "primitive": "casual_away",
                "started_hm": "13:00",
                "title_cn": "买杏仁酥铁盒",
                "away_from_home": True,
                "effect": {"verb": "BUY_SMALL_ITEM", "catalog_item_id": tin_id, "item_title": "海盐杏仁酥铁盒", "venue_cn": "杂货店", "price_cents": 560},
            },
            next_home,
            _dt(DAY_ISO, "13:30"),
        )
        self.assertTrue(any(e.startswith(f"matter_portions:{tin_id}:3:") for e in res_tin["settled_events"]), res_tin["settled_events"])
        self.assertFalse(any(e.startswith(f"tin_repurpose:{tin_id}:") for e in res_tin["settled_events"]))
        matter_snap = matter_engine.read_matter_space_view(self.root, actor_side="subject", now_iso=_iso(DAY_ISO, "13:35"))
        tin_objs = [o for o in (matter_snap.get("objects") or []) if "海盐杏仁酥" in str(o.get("label_cn") or "")]
        self.assertTrue(tin_objs, matter_snap.get("objects"))
        self.assertEqual(int(tin_objs[0]["portions_left"]), 3)

        # Case F: Non-consumable desk_vessel -> registered in v08_universal_matter with portions_left > 0, no consumption memory
        with mock.patch.object(loop_bridge, "settle_dynamic_item_consumption") as mock_nc_consume:
            res_mug = routine.settle_slot_transition_effects(
                self.root,
                dl_state,
                {
                    "local_date": DAY_ISO,
                    "kind": "shop",
                    "primitive": "casual_away",
                    "started_hm": "14:00",
                    "title_cn": "买粗陶马克杯",
                    "away_from_home": True,
                    "effect": {"verb": "BUY_SMALL_ITEM", "catalog_item_id": mug_id, "item_title": "粗陶手捏马克杯", "venue_cn": "杂货店", "price_cents": 980},
                },
                next_home,
                _dt(DAY_ISO, "14:30"),
            )
            self.assertFalse(mock_nc_consume.called)
        self.assertTrue(any(e.startswith(f"matter_item:{mug_id}:") for e in res_mug["settled_events"]), res_mug["settled_events"])
        matter_snap2 = matter_engine.read_matter_space_view(self.root, actor_side="subject", now_iso=_iso(DAY_ISO, "14:35"))
        mug_objs = [o for o in (matter_snap2.get("objects") or []) if "粗陶手捏马克杯" in str(o.get("label_cn") or "")]
        self.assertTrue(mug_objs)
        self.assertGreater(int(mug_objs[0]["portions_left"]), 0)
        tax_snap = pot.read_personal_objects_taxonomy_zero_write(self.root, now_iso=_iso(DAY_ISO, "14:35"))
        self.assertIn("粗陶手捏马克杯", json.dumps(tax_snap, ensure_ascii=False))

        # Case G: Out-of-stock pre-check (drain remaining mug stock to 0 first) -> zero spend, zero decrement
        mug_rem = int(catalog.read_dynamic_catalog_zero_write(self.root, include_out_of_stock=True, now_iso=_iso(DAY_ISO, "14:38"))["items_by_id"][mug_id]["stock_remaining"])
        if mug_rem > 0:
            catalog.decrement_dynamic_item_stock(
                self.root,
                catalog_item_id=mug_id,
                purchase_intent_id="w50-drain-mug-oos",
                quantity=mug_rem,
                now_iso=_iso(DAY_ISO, "14:39"),
            )
        self.assertEqual(
            int(catalog.read_dynamic_catalog_zero_write(self.root, include_out_of_stock=True, now_iso=_iso(DAY_ISO, "14:39"))["items_by_id"][mug_id]["stock_remaining"]),
            0,
        )
        _, eco_before_oos = eco_view.read_v03_ecology_view(self.root, has_subject_capability=True, now_iso=_iso(DAY_ISO, "14:40"))
        bal_before_oos = int(eco_before_oos["data"]["economy"]["available_balance_cents"])
        res_oos = routine.settle_slot_transition_effects(
            self.root,
            dl_state,
            {
                "local_date": DAY_ISO,
                "kind": "shop",
                "primitive": "casual_away",
                "started_hm": "14:45",
                "title_cn": "再买粗陶杯",
                "away_from_home": True,
                "effect": {"verb": "BUY_SMALL_ITEM", "catalog_item_id": mug_id, "item_title": "粗陶手捏马克杯", "venue_cn": "杂货店", "price_cents": 980},
            },
            next_home,
            _dt(DAY_ISO, "15:00"),
        )
        self.assertTrue(any("out_of_stock" in e for e in res_oos["settled_events"]), res_oos["settled_events"])
        _, eco_after_oos = eco_view.read_v03_ecology_view(self.root, has_subject_capability=True, now_iso=_iso(DAY_ISO, "15:01"))
        self.assertEqual(int(eco_after_oos["data"]["economy"]["available_balance_cents"]), bal_before_oos)

    def test_02_catalog_cues_affordances_passing_stall_and_offline_weaving(self) -> None:
        catalog.seed_keeper_keepsakes(self.root, operation_key="w50-cues-ks", now_iso=_iso(DAY_ISO, "09:00"))
        reg = catalog.register_catalog_batch(
            self.root,
            items=[
                {
                    "template_id": "drink_warm",
                    "store_id": "tea_house",
                    "name_cn": "桂花荞麦热茶",
                    "description_cn": "秋日限定的谷香热茶",
                    "price_tier": "standard",
                    "price": 360,
                    "stock_initial": 3,
                    "portions": 1,
                    "season": "autumn",
                }
            ],
            events=[
                {
                    "template_id": "tea_tasting",
                    "venue_id": "tea_house",
                    "title_cn": "午后新茶试饮席",
                    "featured_catalog_item_id": "tea_feat_1",
                    "sample_stock": 4,
                    "start_at": _iso(DAY_ISO, "13:00"),
                    "end_at": _iso(DAY_ISO, "17:00"),
                    "season": "autumn",
                },
                {
                    "template_id": "porch_market",
                    "venue_id": "porch_market",
                    "title_cn": "廊檐雨前小集",
                    "featured_item_ids": ["porch_feat_1"],
                    "start_at": _iso(DAY_ISO, "13:00"),
                    "end_at": _iso(DAY_ISO, "17:00"),
                    "season": "autumn",
                },
                {
                    "template_id": "book_swap",
                    "venue_id": "old_bookshop",
                    "title_cn": "书页漂流交换角",
                    "swap_titles": ["潮汐笔记", "素食四季"],
                    "start_at": _iso(DAY_ISO, "13:00"),
                    "end_at": _iso(DAY_ISO, "17:00"),
                    "season": "autumn",
                },
            ],
            source_kind="manual_seed",
            trigger_reason="SCHEDULED_RESTOCK",
            operation_key="w50-cues-batch",
            now_iso=_iso(DAY_ISO, "09:05"),
        )
        self.assertTrue(reg["ok"], reg)
        tea_item_id = reg["registered_items"][0]["catalog_item_id"]

        snap_before = _snap_tree(self.root)
        cues = routine._read_dynamic_catalog_cues_zero_write(self.root, _iso(DAY_ISO, "14:00"))
        self.assertEqual(_snap_tree(self.root), snap_before)
        self.assertTrue(any(it["catalog_item_id"] == tea_item_id and it["price_jpy"] == 360 and it["keeper_reserved"] is False for it in cues["items"]))
        self.assertTrue(any(ev.get("sample_stock") == 4 and ev.get("featured_catalog_item_id") == "tea_feat_1" for ev in cues["events"]))
        self.assertTrue(any(ev.get("swap_titles") == ["潮汐笔记", "素食四季"] for ev in cues["events"]))
        self.assertTrue(any(ev.get("weather_sensitive") is True for ev in cues["events"]))

        # Clear afternoon: dyn_item + dyn_event surfaced (keeper_reserved excluded!)
        props_clear = routine.read_active_prop_affordances_zero_write(self.root, _dt(DAY_ISO, "14:30"), limit=8)
        self.assertEqual(_snap_tree(self.root), snap_before)
        refs_clear = [p["prop_ref"] for p in props_clear]
        self.assertIn(f"dyn_item:{tea_item_id}", refs_clear)
        self.assertTrue(any(r.startswith("dyn_event:") for r in refs_clear))
        self.assertFalse(any("keepsake" in r for r in refs_clear))

        # Rainy afternoon: weather_sensitive porch_market vetoed, indoor tea_tasting kept
        v04_nb.apply_v04_neighborhood_command(
            self.root,
            {"action": "set_local_weather", "weather": "rain", "operation_key": "w50-rain"},
            actor_side="subject",
            now_iso=_iso(DAY_ISO, "14:00"),
        )
        props_rain = routine.read_active_prop_affordances_zero_write(self.root, _dt(DAY_ISO, "14:30"), limit=8)
        porch_ev_id = next(e["event_id"] for e in reg["registered_events"] if e["template_id"] == "porch_market")
        self.assertNotIn(f"dyn_event:{porch_ev_id}", [p["prop_ref"] for p in props_rain])

        # Offline weaving naturally creates BUY_SMALL_ITEM / event slots with 0 LLM calls
        woven = routine._weave_local_fallback_segments(
            [],
            weekday=4,
            rhythm=dict(routine.DEFAULT_SLEEP_RHYTHM),
            local_date=DAY_ISO,
            display_name="TA",
            prop_affordances=props_clear,
            sick_leave=False,
        )
        woven_verbs = {str((b.get("effect") or {}).get("verb") or "") for _, _, b in woven}
        self.assertTrue(woven_verbs & {"BUY_SMALL_ITEM", "SOCIAL_INTERACT", "VISIT_PLACE"}, woven)

        # Passing street stall during autumn 17:20-18:20 when non-quiet
        stall_root = self.root / "stall_case"
        stall_root.mkdir(parents=True, exist_ok=True)
        chosen_day = None
        chosen_win = None
        for offset in range(15):
            cand_day = datetime(2026, 11, 1 + offset, tzinfo=TZ_BJT).date()
            w_cand = storefront.compute_daily_passing_cart_window("shiomi", cand_day.toordinal(), "autumn")
            if w_cand is not None:
                chosen_day = cand_day
                chosen_win = w_cand
                break
        self.assertIsNotNone(chosen_day)
        assert chosen_day is not None and chosen_win is not None
        s_m = int(chosen_win["start_minute_of_day"])
        stall_dt = datetime(chosen_day.year, chosen_day.month, chosen_day.day, s_m // 60, s_m % 60, tzinfo=TZ_BJT)
        props_stall = routine.read_active_prop_affordances_zero_write(stall_root, stall_dt, limit=8)
        self.assertIn("passing_street_stall", [p["prop_ref"] for p in props_stall])
        self.assertEqual(_snap_tree(stall_root), {})

        # Quiet day suppresses passing_street_stall
        wd_file = stall_root / "world" / "v05_world_director.json"
        wd_file.parent.mkdir(parents=True, exist_ok=True)
        wd_file.write_text(
            json.dumps(
                {
                    "calm_gate": {"is_quiet_day": True},
                    "daily_sheet": {"local_date": chosen_day.isoformat(), "weather": "clear"},
                },
                ensure_ascii=False,
            ) + "\n",
            encoding="utf-8",
        )
        props_quiet = routine.read_active_prop_affordances_zero_write(stall_root, stall_dt, limit=8)
        self.assertNotIn("passing_street_stall", [p["prop_ref"] for p in props_quiet])

    def test_03_events_tea_tasting_book_swap_and_elevation_outing_transitions(self) -> None:
        rt_path = _seed_body_runtime(self.root, now_iso=_iso(DAY_ISO, "09:00"), hunger=0.40, thirst=0.60, fatigue=0.25)
        reg = catalog.register_catalog_batch(
            self.root,
            items=[
                {
                    "template_id": "drink_warm",
                    "store_id": "tea_house",
                    "name_cn": "炭焙桂花乌龙试饮",
                    "description_cn": "试饮小杯热乌龙",
                    "price_tier": "standard",
                    "price": 320,
                    "stock_initial": 3,
                    "portions": 1,
                    "aroma_cn": "清甜桂花焙香",
                    "taste_note_cn": "茶汤绵润",
                    "warmth_cn": "温热",
                    "season": "autumn",
                }
            ],
            events=[
                {
                    "template_id": "tea_tasting",
                    "venue_id": "tea_house",
                    "title_cn": "秋日试饮茶席",
                    "featured_catalog_item_id": "placeholder",
                    "sample_stock": 3,
                    "start_at": _iso(DAY_ISO, "10:00"),
                    "end_at": _iso(DAY_ISO, "18:00"),
                    "season": "autumn",
                },
                {
                    "template_id": "book_swap",
                    "venue_id": "old_bookshop",
                    "title_cn": "旧书交换桌",
                    "swap_titles": ["海风植物志", "山坡小径手账"],
                    "start_at": _iso(DAY_ISO, "10:00"),
                    "end_at": _iso(DAY_ISO, "18:00"),
                    "season": "autumn",
                },
            ],
            source_kind="manual_seed",
            trigger_reason="SCHEDULED_RESTOCK",
            operation_key="w50-ev-batch",
            now_iso=_iso(DAY_ISO, "09:05"),
        )
        tea_item_id = reg["registered_items"][0]["catalog_item_id"]
        tea_ev = next(e for e in reg["registered_events"] if e["template_id"] == "tea_tasting")
        swap_ev = next(e for e in reg["registered_events"] if e["template_id"] == "book_swap")

        # Point featured_catalog_item_id to registered tea item
        cat_path = catalog.catalog_state_path(self.root)
        cat_doc = json.loads(cat_path.read_text(encoding="utf-8"))
        cat_doc["events"][tea_ev["event_id"]]["featured_catalog_item_id"] = tea_item_id
        cat_path.write_text(json.dumps(cat_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        dl_state: dict[str, Any] = {}
        next_home = {
            "local_date": DAY_ISO,
            "current_activity": {"kind": "free_living", "primitive": "free_home", "started_hm": "15:00", "title_cn": "回屋", "away_from_home": False},
        }

        # SOCIAL_INTERACT at tea_tasting decrements sample_stock 3 -> 2 and records aroma/warmth memory
        res_soc = routine.settle_slot_transition_effects(
            self.root,
            dl_state,
            {
                "local_date": DAY_ISO,
                "kind": "casual_away",
                "primitive": "casual_away",
                "started_hm": "10:30",
                "title_cn": "参加试饮茶席",
                "away_from_home": True,
                "effect": {"verb": "SOCIAL_INTERACT", "event_id": tea_ev["event_id"], "target_cn": "茶屋店主", "venue_cn": "街角茶屋"},
            },
            next_home,
            _dt(DAY_ISO, "11:15"),
        )
        self.assertTrue(any(e.startswith(f"dyn_event_sample:{tea_ev['event_id']}:") for e in res_soc["settled_events"]), res_soc["settled_events"])
        cat_after = catalog.read_dynamic_catalog_zero_write(self.root, now_iso=_iso(DAY_ISO, "11:20"))
        self.assertEqual(cat_after["events_by_id"][tea_ev["event_id"]]["sample_stock"], 2)

        # VISIT_PLACE at book_swap settles swap_titles
        res_swap = routine.settle_slot_transition_effects(
            self.root,
            dl_state,
            {
                "local_date": DAY_ISO,
                "kind": "casual_away",
                "primitive": "casual_away",
                "started_hm": "11:30",
                "title_cn": "去旧书交换桌",
                "away_from_home": True,
                "effect": {"verb": "VISIT_PLACE", "event_id": swap_ev["event_id"], "venue_cn": "旧书店"},
            },
            next_home,
            _dt(DAY_ISO, "12:15"),
        )
        self.assertTrue(any(e.startswith(f"dyn_event_book_swap:{swap_ev['event_id']}:") for e in res_swap["settled_events"]), res_swap["settled_events"])
        rp_doc_ev = json.loads((self.root / "memory" / "v02_recall_projection_state.json").read_text(encoding="utf-8"))
        r_blob = json.dumps(rp_doc_ev.get("memories") or {}, ensure_ascii=False)
        self.assertIn("清甜桂花焙香", r_blob)
        self.assertIn("海风植物志", r_blob)

        # Uphill VISIT_PLACE: river_pier -> hillside_overlook applies uphill_strain fatigue delta
        fat_before_up = float(json.loads(rt_path.read_text(encoding="utf-8"))["somatic"]["fatigue"])
        res_up = routine.settle_slot_transition_effects(
            self.root,
            dl_state,
            {
                "local_date": DAY_ISO,
                "kind": "casual_away",
                "primitive": "casual_away",
                "started_hm": "13:00",
                "title_cn": "去山坡眺望台",
                "away_from_home": True,
                "effect": {"verb": "VISIT_PLACE", "from_spot": "river_pier", "spot_id": "hillside_overlook", "venue_cn": "山坡眺望台"},
            },
            next_home,
            _dt(DAY_ISO, "13:45"),
        )
        self.assertTrue(any("outing_elevation:uphill_strain:" in e for e in res_up["settled_events"]), res_up["settled_events"])
        fat_after_up = float(json.loads(rt_path.read_text(encoding="utf-8"))["somatic"]["fatigue"])
        self.assertGreater(fat_after_up, fat_before_up + 0.08)

        # Downhill VISIT_PLACE + moss_* shortcut unlock note
        fake_down_res = {
            "ok": True,
            "skipped": False,
            "from_spot": "hillside_overlook",
            "target_spot_id": "river_pier",
            "elevation_delta_m": -42,
            "body_tag": "downhill_breeze_in_collar",
            "newly_unlocked_shortcuts": [
                {"shortcut_id": "moss_stone_steps", "label_cn": "青苔石阶小抄路"}
            ],
        }
        with mock.patch.object(living_town, "record_subject_outing_transition", return_value=fake_down_res):
            res_down = routine.settle_slot_transition_effects(
                self.root,
                dl_state,
                {
                    "local_date": DAY_ISO,
                    "kind": "casual_away",
                    "primitive": "casual_away",
                    "started_hm": "14:00",
                    "title_cn": "顺坡下到渡口",
                    "away_from_home": True,
                    "effect": {"verb": "VISIT_PLACE", "from_spot": "hillside_overlook", "spot_id": "river_pier", "venue_cn": "河边渡口"},
                },
                next_home,
                _dt(DAY_ISO, "14:40"),
            )
        self.assertTrue(any("outing_elevation:downhill_breeze_in_collar:" in e for e in res_down["settled_events"]), res_down["settled_events"])
        self.assertTrue(any("outing_shortcut:moss_stone_steps:" in e for e in res_down["settled_events"]), res_down["settled_events"])
        self.assertIn("青苔石阶小抄路", dl_state["settled_traces"][-1]["summary_cn"])

    def test_04_connected_life_state_helpers_favor_stance_matter_and_elastic_play(self) -> None:
        # 1) Ch.44 emotional_tension asking_domain.open_favor & asking_partner.open_favor
        et_path = self.root / "phone" / "emotional_tension.json"
        et_path.parent.mkdir(parents=True, exist_ok=True)
        et_path.write_text(
            json.dumps(
                {
                    "asking_domain": {
                        "open_favor": {
                            "favor_id": "fav_1",
                            "kind": "help_briefly",
                            "summary_cn": "帮忙收一下阳台的书签",
                            "status": "open",
                        }
                    }
                },
                ensure_ascii=False,
            ) + "\n",
            encoding="utf-8",
        )
        props_fav1 = routine.read_active_prop_affordances_zero_write(self.root, _dt(DAY_ISO, "10:00"), limit=10)
        self.assertIn("tension:favor", [p["prop_ref"] for p in props_fav1])

        et_path.write_text(
            json.dumps(
                {
                    "asking_partner": {
                        "open_favor": {
                            "favor_id": "fav_2",
                            "kind": "look_once",
                            "note": "顺路看一眼门口信箱",
                        }
                    }
                },
                ensure_ascii=False,
            ) + "\n",
            encoding="utf-8",
        )
        props_fav2 = routine.read_active_prop_affordances_zero_write(self.root, _dt(DAY_ISO, "10:05"), limit=10)
        self.assertIn("tension:favor", [p["prop_ref"] for p in props_fav2])

        # 2) stance_containment.json::table_dishes & chiyo_snack_drawer
        sc_path = self.root / "phone" / "stance_containment.json"
        sc_path.write_text(
            json.dumps(
                {
                    "shared_desk_table": {
                        "table_dishes": [
                            {"dish_id": "td_1", "title": "桂花糯米藕", "portions_remaining": 2}
                        ]
                    },
                    "chiyo_snack_drawer": {
                        "items": [
                            {"snack_id": "almonds", "label": "烘焙巴旦木小袋", "units": 2}
                        ]
                    },
                },
                ensure_ascii=False,
            ) + "\n",
            encoding="utf-8",
        )

        # 3) v08_universal_matter workspace scaffolds (move clean default bowl away and place soiled bowl on kitchen_counter)
        matter_engine.compose_open_act(
            self.root,
            {
                "intent_cn": "把用过的汤碗放到备餐台待洗",
                "steps": [
                    {
                        "op": "PLACE_OR_MOVE",
                        "object_id": "soup_bowl_01",
                        "target_parent_id": "kitchen_sink",
                    },
                    {
                        "op": "INTRODUCE_ITEM",
                        "object_id": "w50_soiled_bowl",
                        "label_cn": "用过的汤碗",
                        "item_kind": "vessel",
                        "target_parent_id": "kitchen_counter",
                        "cleanliness": "soiled",
                    },
                ],
            },
            actor_side="subject",
            now_iso=_iso(DAY_ISO, "10:10"),
        )

        # 4) v04_elastic_play day_direction & personal_projects
        elastic_play.apply_elastic_play_mutation(
            self.root,
            {
                "action": "set_day_direction",
                "direction": "午后整理压花标本夹",
                "operation_key": "w50-ep-dir",
            },
            actor_side="subject",
            now_iso=_iso(DAY_ISO, "10:12"),
        )

        snap_before = _snap_tree(self.root)
        props_all = routine.read_active_prop_affordances_zero_write(self.root, _dt(DAY_ISO, "10:15"), limit=12)
        self.assertEqual(_snap_tree(self.root), snap_before)
        refs_all = {p["prop_ref"] for p in props_all}
        self.assertIn("stance:table_dish", refs_all)
        self.assertIn("snack_drawer:snack", refs_all)
        self.assertIn("matter:soiled_cleanup", refs_all)
        self.assertIn("elastic:day_direction", refs_all)

        # Settle USE_PROP matter:soiled_cleanup -> cleans soiled bowl
        dl_state: dict[str, Any] = {}
        res_clean = routine.settle_slot_transition_effects(
            self.root,
            dl_state,
            {
                "local_date": DAY_ISO,
                "kind": "free_home",
                "primitive": "free_home",
                "started_hm": "10:20",
                "title_cn": "冲洗备餐台杯碗",
                "away_from_home": False,
                "effect": {"verb": "USE_PROP", "prop_ref": "matter:soiled_cleanup", "target_cn": "备餐台杯碗"},
            },
            {
                "local_date": DAY_ISO,
                "current_activity": {"kind": "free_living", "primitive": "free_home", "started_hm": "11:00", "title_cn": "歇会儿", "away_from_home": False},
            },
            _dt(DAY_ISO, "11:05"),
        )
        self.assertTrue(any(e.startswith("prop_matter_cleanup:") for e in res_clean["settled_events"]), res_clean["settled_events"])

    def test_05_clock_evaporation_meaningless_idle_and_evaporable_fragments(self) -> None:
        # Initialize v03_clock_state.json explicitly
        c_init, _ = clock_evap.mutate_v03_clock_view(
            self.root,
            {"action": "advance_projection", "operation_key": "w50-clk-init"},
            actor_side="subject",
            now_iso=_iso(DAY_ISO, "09:00"),
        )
        self.assertEqual(c_init, 200)

        dl_state: dict[str, Any] = {}
        # Enter unscheduled quiet free_home slot -> start_meaningless_idle
        res_enter = routine.settle_slot_transition_effects(
            self.root,
            dl_state,
            None,
            {
                "local_date": DAY_ISO,
                "current_activity": {
                    "kind": "free_living",
                    "primitive": "free_home",
                    "source": "default_free",
                    "started_hm": "09:30",
                    "title_cn": "自在生活",
                    "away_from_home": False,
                    "quiet_sleep": False,
                },
            },
            _dt(DAY_ISO, "09:35"),
        )
        self.assertTrue(any(e.startswith("clock_idle_start:") for e in res_enter["settled_events"]), res_enter["settled_events"])
        clk_mid, _ = clock_evap.read_v03_clock_state(self.root)
        self.assertIsNotNone(clk_mid["cognitive_clock"]["active_meaningless_idle"])

        # Exit quiet free slot into lunch eating -> end_meaningless_idle(let_evaporate=True) + record_evaporable
        res_exit = routine.settle_slot_transition_effects(
            self.root,
            dl_state,
            {
                "local_date": DAY_ISO,
                "kind": "free_living",
                "primitive": "free_home",
                "started_hm": "09:30",
                "title_cn": "自在生活",
                "away_from_home": False,
            },
            {
                "local_date": DAY_ISO,
                "current_activity": {
                    "kind": "eating",
                    "primitive": "eating",
                    "source": "bio_meal",
                    "started_hm": "12:00",
                    "title_cn": "午饭",
                    "away_from_home": False,
                    "quiet_sleep": False,
                },
            },
            _dt(DAY_ISO, "12:05"),
        )
        self.assertTrue(any(e.startswith("clock_idle_end:") for e in res_exit["settled_events"]), res_exit["settled_events"])
        self.assertTrue(any(e.startswith("clock_evap:") for e in res_exit["settled_events"]), res_exit["settled_events"])
        clk_after, _ = clock_evap.read_v03_clock_state(self.root)
        self.assertIsNone(clk_after["cognitive_clock"]["active_meaningless_idle"])
        self.assertGreaterEqual(len(clk_after["evaporable_pool"]), 1)

    def test_06_sleep_onset_and_wake_onset_transitions_zero_llm(self) -> None:
        # 1) Initialize daily living state with standard sleep rhythm (wake 07:30, sleep 23:15)
        routine.apply_daily_living_action(
            self.root,
            {
                "action": "update_sleep_rhythm",
                "wake_hm": "07:30",
                "sleep_hm": "23:15",
                "weekend_wake_hm": "08:30",
            },
            actor_side="subject",
            now_iso=_iso(DAY_ISO, "21:00"),
        )
        # Tick during awake evening so last_tick_marker has non-sleeping primitive
        t_awake = routine.tick_daily_living_routine(self.root, now_iso=_iso(DAY_ISO, "21:10"))
        self.assertIsNotNone(t_awake)
        assert t_awake is not None
        self.assertNotEqual(t_awake["primitive"], "sleeping")

        # 2) Enable v08_composable_body nocturnal_emission pack
        comp_body.configure_body_pack(
            self.root,
            {"action": "configure_body_pack", "pack_id": "nocturnal_emission", "enabled": True},
            actor_side="subject",
            now_iso=_iso(DAY_ISO, "21:15"),
        )

        # 3) Open an ACTIVE permit in adult_intimacy.json + seed emotional_tension.json
        active_pid = _open_active_intimacy_permit(self.root, now_iso=_iso(DAY_ISO, "22:30"))
        et_view.apply_emotional_tension_action(
            self.root,
            {"action": "set_interaction_context", "sleep_debt_hours": 3.5},
            now=_iso(DAY_ISO, "22:35"),
            subject_view=True,
        )

        # 4) Sleep-onset transition (23:20 -> "sleeping"): binds composable body sleep & safely ends ACTIVE permit with ENDED_BY_HOST_SAFETY
        t_sleep = routine.tick_daily_living_routine(self.root, now_iso=_iso(DAY_ISO, "23:20"))
        self.assertIsNotNone(t_sleep)
        assert t_sleep is not None
        self.assertEqual(t_sleep["primitive"], "sleeping")
        self.assertEqual(t_sleep["llm_calls"], 0)
        self.assertTrue(any(e.startswith("sleep_body_bind:") for e in t_sleep["settled_events"]), t_sleep["settled_events"])
        self.assertTrue(any(e.startswith("sleep_intimacy_host_safety:") for e in t_sleep["settled_events"]), t_sleep["settled_events"])

        ai_after_sleep = json.loads((self.root / "phone" / "adult_intimacy.json").read_text(encoding="utf-8"))
        self.assertIsNone(ai_after_sleep["permits"]["active_permit_id"])
        ended_rec = ai_after_sleep["permits"]["records"][active_pid]
        self.assertEqual(ended_rec["end_reason"], "ENDED_BY_HOST_SAFETY")
        epoch_before_wake = int(ai_after_sleep["body"]["sleep_epoch"])

        cb_after_sleep = json.loads(comp_body.state_path(self.root).read_text(encoding="utf-8"))
        bound_acts = cb_after_sleep["packs"]["nocturnal_emission"]["sleep_activities"]
        self.assertEqual(len(bound_acts), 1)
        bound_sid = next(iter(bound_acts.keys()))
        self.assertFalse(bool(bound_acts[bound_sid]["settled"]))

        # Seed a sleep-bounded cooldown on adult_intimacy to verify wake clears it without memory pollution
        ai_after_sleep["permits"]["cooldowns"]["KISSING:partner"] = epoch_before_wake
        (self.root / "phone" / "adult_intimacy.json").write_text(
            json.dumps(ai_after_sleep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )

        # 5) Wake-onset transition (next day 07:35 -> non-"sleeping")
        t_wake = routine.tick_daily_living_routine(self.root, now_iso=_iso(NEXT_DAY_ISO, "07:35"))
        self.assertIsNotNone(t_wake)
        assert t_wake is not None
        self.assertNotEqual(t_wake["primitive"], "sleeping")
        self.assertEqual(t_wake["llm_calls"], 0)
        self.assertTrue(any(e.startswith("wake_emotional_tension:") for e in t_wake["settled_events"]), t_wake["settled_events"])
        self.assertTrue(any(e.startswith(f"wake_body_settle:{bound_sid}") for e in t_wake["settled_events"]), t_wake["settled_events"])
        self.assertTrue(any(e.startswith("wake_intimacy_sleep_epoch:") for e in t_wake["settled_events"]), t_wake["settled_events"])

        et_after_wake = json.loads((self.root / "phone" / "emotional_tension.json").read_text(encoding="utf-8"))
        self.assertEqual(et_after_wake["context"]["last_woke_at"], _iso(NEXT_DAY_ISO, "07:35"))
        self.assertEqual(float(et_after_wake["context"]["sleep_debt_hours"]), 0.0)

        cb_after_wake = json.loads(comp_body.state_path(self.root).read_text(encoding="utf-8"))
        self.assertTrue(bool(cb_after_wake["packs"]["nocturnal_emission"]["sleep_activities"][bound_sid]["settled"]))

        ai_after_wake = json.loads((self.root / "phone" / "adult_intimacy.json").read_text(encoding="utf-8"))
        self.assertEqual(int(ai_after_wake["body"]["sleep_epoch"]), epoch_before_wake + 1)
        self.assertEqual(ai_after_wake["permits"]["cooldowns"], {})
        # Zero adult intimacy leakage into canonical lived memory
        mem_dir = self.root / "memory"
        if mem_dir.exists():
            for mf in mem_dir.rglob("*"):
                if mf.is_file():
                    self.assertNotIn("KISSING", mf.read_text(encoding="utf-8", errors="ignore"))

    def test_07_ch102_dream_turn_only_no_memory_leak_and_ch109_rain_foreshadow(self) -> None:
        # 1) Ch.102: settle_morning_dream_pulse MUST NOT pollute lived_memory_sink
        hit_seed = _find_dream_hit_seed()
        drm_res = dreams.settle_morning_dream_pulse(
            self.root,
            recent_echoes=["街角旧书店", "雨天檐下"],
            force_roll_seed=hit_seed,
            now_iso=_iso(DAY_ISO, "08:05"),
            actor_side="subject",
        )
        self.assertIs(drm_res["dream_occurred"], True)
        self.assertEqual(drm_res["retention_scope"], "turn_only")
        self.assertEqual(drm_res["morning_dream"]["retention_scope"], "turn_only")
        self.assertNotIn("memory_sink", drm_res)
        self.assertFalse((self.root / "memory" / "v02_recall_projection_state.json").exists())

        # Explicitly saving to notebook DOES emit to lived_memory_sink
        kept_res = dreams.keep_or_share_dream(
            self.root,
            kept_in_notebook=True,
            now_iso=_iso(DAY_ISO, "08:15"),
            actor_side="subject",
        )
        self.assertEqual(kept_res["retention_scope"], "notebook")
        self.assertTrue(kept_res.get("memory_sink", {}).get("recorded"))

        # 2) Ch.109: Rain-delayed foreshadow stays spoil-shielded & zero-write while clear, unlocks on real rain
        tuck_res = dreams.tuck_rain_foreshadow(
            self.root,
            clue_cn="雨天撑伞时才会看见夹在伞骨里的旧车票",
            item_hint_cn="伞骨夹缝",
            now_iso=_iso(DAY_ISO, "09:00"),
        )
        self.assertTrue(tuck_res["ok"])
        self.assertTrue(tuck_res["spoil_shield"])
        self.assertFalse(tuck_res["revealed"])

        # Partner projection hides clue_cn while unrevealed (spoil shield)
        proj_subj = dreams.project_v05_inner_spark_state(
            self.root, has_subject_capability=True, now_iso=_iso(DAY_ISO, "09:05")
        )
        self.assertNotIn("旧车票", json.dumps(proj_subj, ensure_ascii=False))

        # Clear weather -> zero write, spoil_shield stays True, zero reveal
        snap_before_clear = _snap_tree(self.root)
        clear_res = dreams.unlock_rain_foreshadow_if_raining(
            self.root, weather="clear", now_iso=_iso(DAY_ISO, "10:00")
        )
        self.assertEqual(_snap_tree(self.root), snap_before_clear)
        self.assertFalse(clear_res["unlocked"])
        self.assertTrue(clear_res["spoil_shield"])
        self.assertEqual(clear_res["newly_revealed"], [])
        self.assertTrue(clear_res["zero_write"])

        # Real rainy weather -> unlocks and reveals clue
        rain_res = dreams.unlock_rain_foreshadow_if_raining(
            self.root, weather="rain", now_iso=_iso(DAY_ISO, "15:00")
        )
        self.assertTrue(rain_res["unlocked"])
        self.assertFalse(rain_res["spoil_shield"])
        self.assertEqual(rain_res["revealed_count"], 1)
        self.assertIn("旧车票", rain_res["newly_revealed"][0]["clue_cn"])

        # Re-checking when already unlocked is zero-write idempotent
        snap_after_rain = _snap_tree(self.root)
        rain_again = dreams.unlock_rain_foreshadow_if_raining(
            self.root, weather="heavy_rain", now_iso=_iso(DAY_ISO, "15:30")
        )
        self.assertEqual(_snap_tree(self.root), snap_after_rain)
        self.assertFalse(rain_again["unlocked"])

    def test_08_invariants_subject_only_16_zero_write_empty_root_and_hygiene(self) -> None:
        # 1) SUBJECT_ONLY_ACTIONS count MUST remain exactly 16
        self.assertEqual(len(routine.SUBJECT_ONLY_ACTIONS), 16)

        # 2) Unbootstrapped empty root -> strictly 0 writes
        empty_root = self.root / "empty_unbootstrapped"
        empty_root.mkdir(parents=True, exist_ok=True)
        self.assertFalse(routine.check_daily_living_tick_needed_zero_write(empty_root, _iso(DAY_ISO, "10:00")))
        self.assertIsNone(routine.tick_daily_living_routine(empty_root, _iso(DAY_ISO, "10:00")))
        _ = routine.read_daily_living_projection(empty_root, now_iso=_iso(DAY_ISO, "10:00"))
        _ = routine.read_active_prop_affordances_zero_write(empty_root, _dt(DAY_ISO, "10:00"))
        _ = dreams.project_v05_inner_spark_state(empty_root, has_subject_capability=True, now_iso=_iso(DAY_ISO, "10:00"))
        _ = dreams.unlock_rain_foreshadow_if_raining(empty_root, weather="rain", now_iso=_iso(DAY_ISO, "10:00"))
        self.assertEqual(_snap_tree(empty_root), {})

        # 3) Strict UTF-8 LF, zero BOM, zero CR, zero So emojis on all 3 owned files
        owned_files = (
            REPO_ROOT / "components" / "life" / "scripts" / "v09_daily_living_routine.py",
            REPO_ROOT / "components" / "life" / "scripts" / "v05_dreams_desires_foreshadow.py",
            Path(__file__).resolve(),
        )
        for fp in owned_files:
            raw = fp.read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), f"BOM in {fp}")
            self.assertNotIn(b"\r", raw, f"CR in {fp}")
            text = raw.decode("utf-8")
            self.assertFalse(
                any(unicodedata.category(ch) == "So" for ch in text),
                f"Emoji So character found in {fp}",
            )
        test_text = Path(__file__).read_text(encoding="utf-8")
        for pron in FORBIDDEN_PRONOUNS:
            self.assertNotIn(pron, test_text)
        for meat in FORBIDDEN_MEAT_TERMS:
            self.assertNotIn(meat, test_text)


if __name__ == "__main__":
    unittest.main()
