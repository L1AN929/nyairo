#!/usr/bin/env python3
"""Wave 33 + Wave 34A end-to-end integration tests.

Verifies (with zero external LLM calls and 100% zero-write GET projections):
1. Dynamic storefront catalog item purchase (`BUY_SMALL_ITEM(catalog_item_id=...)`)
   decrements stock, records flavor consumption memory into `lived_memory_sink`,
   and repurposes a biscuit tin (`reusable_container_spec`) into
   `personal_objects_taxonomy`.
2. `early_closing` dynamic event surfaces through `_build_safe_llm_context` ->
   `anti_spoil_check_daily_context` -> `_sanitize_plan_output` and downgrades
   blocked visits/purchases to `"店里提前打烊，改去附近散步"`.
3. Third spaces (`visit_third_space`), acquaintance non-monetary courtesies
   (`log_neighbor_favor`), and `听说...说的` hearsay surface zero-write in both
   `_build_safe_llm_context` and `build_lived_turn_context` (`<= 2800` chars,
   Unified Forget Barrier fail-closed).
4. Bounded inquiry (`open_bounded_inquiry`) advances ONLY on empirical
   `clue_note_cn` / `evidence_note_cn`; pure time-passage or empty notes are
   refused (`FAKE_EPIPHANY_BLOCKED_NO_NEW_EVIDENCE` / ignored).
5. Short-term exposure satiation populates `satiation_domains` while preserving
   long-term `status == "SUPPORTED"` preferences untouched.
6. Cross-midnight second-order gentle self-rule (`trigger_window="23:30-01:30"`)
   matches in `_sanitize_plan_output` and records gentle compliance/breach in
   `settle_slot_transition_effects` and `settle_v02_v03_round_consequences` with
   `affection_penalty == 0`, `moral_debt == 0`, `changes_relationship is False`,
   and zero `emotional_tension.json` side effects.
7. Explicit registration enters a creation into the world idempotently. An
   `ADVANCE_ARC` timetable alone leaves the `drifting_bookbox` alone.
"""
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

REPO_ROOT = Path(__file__).resolve().parents[1]
for _p in (
    REPO_ROOT,
    REPO_ROOT / "chiyo_bundle",
    REPO_ROOT / "scripts",
    REPO_ROOT / "components",
    REPO_ROOT / "components" / "world" / "scripts",
    REPO_ROOT / "components" / "life" / "scripts",
    REPO_ROOT / "components" / "phone",
):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import lived_context_bridge as ctx_bridge  # noqa: E402
from components.life.scripts import lived_memory_sink as mem_sink  # noqa: E402
from components.life.scripts import v02_agency_depth_engine as ad_engine  # noqa: E402
from components.life.scripts import v02_representation_lease_forget as rlf  # noqa: E402
from components.life.scripts import v02_v03_daily_loop_bridge as loop_bridge  # noqa: E402
from components.life.scripts import v09_daily_living_llm_planner as planner  # noqa: E402
from components.life.scripts import v09_daily_living_routine as routine  # noqa: E402
from components.phone import v03_ecology_view as eco_view  # noqa: E402
from components.world.scripts import personal_objects_taxonomy as pot  # noqa: E402
from components.world.scripts import v05_living_town_engine as living_town  # noqa: E402
from components.world.scripts import world_content_catalog as catalog  # noqa: E402

TZ_BJT = timezone(timedelta(hours=8))
DAY_1 = "2026-11-25"


def _dt(hhmm: str, day: str = DAY_1) -> datetime:
    hh, mm = (int(x) for x in hhmm.split(":", 1))
    y, m, d = (int(x) for x in day.split("-", 2))
    return datetime(y, m, d, hh, mm, tzinfo=TZ_BJT)


def _iso(hhmm: str, day: str = DAY_1) -> str:
    return _dt(hhmm, day).isoformat(timespec="seconds")


def _snap(root: Path) -> dict[str, tuple[int, str]]:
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


class Wave33And34AIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="nyairo-w33-w34a-int-")
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_01_dynamic_catalog_buy_stock_flavor_memory_and_tin_repurpose(self) -> None:
        batch = catalog.register_catalog_batch(
            self.root,
            items=[
                {
                    "template_id": "snack_portable",
                    "store_id": "home_goods_store",
                    "name_cn": "海盐黄油曲奇铁盒",
                    "description_cn": "松脆微咸，吃完空铁盒可留作书桌收纳",
                    "price_tier": "standard",
                    "price": 560,
                    "stock_initial": 3,
                    "portions": 1,
                    "taste_note_cn": "黄油奶香伴海盐微咸",
                    "reusable_container_spec": {
                        "container_kind": "cookie_tin",
                        "label_cn": "雾蓝铁皮曲奇盒",
                        "capacity_slots": 4,
                        "drinkware": False,
                        "supported_capabilities": ["STORE_ITEMS", "ATTACH_LABEL", "ADD_NOTE"],
                    },
                    "season": "autumn",
                }
            ],
            source_kind="manual_seed",
            trigger_reason="SEASON_ARRIVAL",
            operation_key="w33-int-batch-01",
            now_iso=_iso("10:00"),
        )
        self.assertTrue(batch["ok"], batch)
        tin_doc = batch["registered_items"][0]
        tin_id = tin_doc["catalog_item_id"]

        # Seed independent income so ecology deliberate_purchase succeeds cleanly
        code_earn, _ = eco_view.mutate_v03_ecology_view(
            self.root,
            {
                "action": "complete_independent_work",
                "job_kind": "proofreading_shift",
                "amount_cents": 4000,
                "title": "旧书店校对班",
                "work_ref": "work:w33:01",
                "operation_key": "op:w33:earn:01",
            },
            actor_side="subject",
            now_iso=_iso("11:00"),
        )
        self.assertEqual(code_earn, 200)

        # Zero-write safe LLM context surfaces the dynamic item
        snap_before_ctx = _snap(self.root)
        ctx = routine._build_safe_llm_context({}, _dt("14:00"), self.root)
        self.assertEqual(_snap(self.root), snap_before_ctx)
        clean_ctx = planner.anti_spoil_check_daily_context(ctx)
        cat_items = clean_ctx["dynamic_catalog_snapshot"]["items"]
        self.assertTrue(any(it["catalog_item_id"] == tin_id for it in cat_items), cat_items)

        # Settle completed BUY_SMALL_ITEM(catalog_item_id=tin_id) slot transition
        work_state: dict[str, Any] = {}
        prev_marker = {
            "local_date": DAY_1,
            "kind": "casual_stroll",
            "primitive": "casual_away",
            "started_hm": "14:00",
            "title_cn": "去杂货铺买曲奇铁盒",
            "away_from_home": True,
            "effect": {
                "verb": "BUY_SMALL_ITEM",
                "catalog_item_id": tin_id,
                "item_title": "海盐黄油曲奇铁盒",
                "venue_cn": "街角杂货铺",
                "price_cents": 560,
            },
        }
        next_proj = {
            "local_date": DAY_1,
            "current_activity": {
                "kind": "free_living",
                "primitive": "free_home",
                "started_hm": "15:00",
                "title_cn": "回屋歇息",
                "away_from_home": False,
            },
        }
        settled = routine.settle_slot_transition_effects(
            self.root, work_state, prev_marker, next_proj, _dt("15:05")
        )
        ev_list = settled["settled_events"]
        self.assertTrue(any(e.startswith(f"dyn_item:{tin_id}:") for e in ev_list), ev_list)
        self.assertTrue(any(e.startswith(f"tin_repurpose:{tin_id}:") for e in ev_list), ev_list)

        # Stock decremented 3 -> 2
        after_cat = catalog.read_dynamic_catalog_zero_write(self.root, now_iso=_iso("15:10"))
        matched_after = next(x for x in after_cat["items"] if x["catalog_item_id"] == tin_id)
        self.assertEqual(matched_after["stock_remaining"], 2)

        # Flavor consumption memory persisted
        recalls = mem_sink.read_recent_multiday_living_recalls_zero_write(
            self.root, include_private=True, max_items=8, now_iso=_iso("15:10")
        )
        self.assertTrue(
            any(
                "曲奇" in json.dumps(r, ensure_ascii=False)
                or "黄油" in json.dumps(r, ensure_ascii=False)
                for r in recalls
            ),
            recalls,
        )

        # Reusable cookie tin registered in personal_objects_taxonomy
        tax_snap = pot.read_personal_objects_taxonomy_zero_write(self.root, now_iso=_iso("15:10"))
        tax_blob = json.dumps(tax_snap, ensure_ascii=False)
        self.assertIn("雾蓝铁皮曲奇盒", tax_blob)

    def test_02_early_closing_event_downgrades_blocked_visit_and_purchase(self) -> None:
        batch = catalog.register_catalog_batch(
            self.root,
            items=[
                {
                    "template_id": "drink_warm",
                    "store_id": "tea_house",
                    "name_cn": "炭焙老陈皮白茶",
                    "description_cn": "午后热泡暖胃白茶",
                    "price_tier": "standard",
                    "price": 450,
                    "stock_initial": 2,
                    "portions": 2,
                    "aroma_cn": "陈皮清香",
                    "taste_note_cn": "甘润顺口",
                    "season": "autumn",
                }
            ],
            events=[
                {
                    "template_id": "early_closing",
                    "venue_id": "tea_house",
                    "title_cn": "茶室午后提前打烊检修",
                    "closed_from_hhmm": "16:00",
                    "date_iso": DAY_1,
                    "reason_notice_cn": "茶炉检修今日十六点提前收摊",
                    "season": "autumn",
                },
                {
                    "template_id": "tea_tasting",
                    "venue_id": "tea_house",
                    "title_cn": "茶室新茶试饮席",
                    "featured_catalog_item_id": "tea_sample_01",
                    "sample_stock": 6,
                    "start_at": _iso("13:00"),
                    "end_at": _iso("18:00"),
                    "season": "autumn",
                },
            ],
            source_kind="manual_seed",
            trigger_reason="SCHEDULED_RESTOCK",
            operation_key="w33-int-batch-02",
            now_iso=_iso("12:00"),
        )
        self.assertTrue(batch["ok"], batch)
        tea_id = batch["registered_items"][0]["catalog_item_id"]
        tasting_ev = next(e for e in batch["registered_events"] if e["template_id"] == "tea_tasting")

        raw_ctx = routine._build_safe_llm_context({}, _dt("15:00"), self.root)
        clean_ctx = planner.anti_spoil_check_daily_context(raw_ctx)
        closed = clean_ctx["dynamic_catalog_snapshot"]["closed_venues"]
        self.assertTrue(any(c["place_id"] == "tea_house" and c["early_closing"] for c in closed), closed)

        sanitized = planner._sanitize_plan_output(
            {
                "blocks": [
                    {
                        "primitive": "casual_away",
                        "title_cn": "去茶室买热白茶",
                        "location_cn": "街口茶室",
                        "start_hm": "16:30",
                        "end_hm": "17:20",
                        "effect": {
                            "verb": "BUY_SMALL_ITEM",
                            "catalog_item_id": tea_id,
                            "venue_cn": "街口茶室",
                        },
                    },
                    {
                        "primitive": "casual_away",
                        "title_cn": "傍晚参加试茶席",
                        "location_cn": "街口茶室",
                        "start_hm": "19:00",
                        "end_hm": "19:50",
                        "effect": {
                            "verb": "ATTEND_EVENT",
                            "event_id": tasting_ev["event_id"],
                            "venue_cn": "街口茶室",
                        },
                    },
                ]
            },
            clean_ctx,
        )
        blocks = sanitized["blocks"]
        self.assertEqual(len(blocks), 2, blocks)
        eff_buy = blocks[0]["effect"]
        self.assertEqual(eff_buy["verb"], "VISIT_PLACE")
        self.assertTrue(eff_buy.get("downgraded_early_closing"))
        self.assertIn("提前打烊", eff_buy.get("note_cn", ""))
        self.assertNotIn("catalog_item_id", eff_buy)

        eff_ev = blocks[1]["effect"]
        self.assertEqual(eff_ev["verb"], "VISIT_PLACE")
        self.assertIn("提前打烊", eff_ev.get("note_cn", ""))
        self.assertNotIn("event_id", eff_ev)

    def test_03_third_space_acquaintance_courtesy_and_hearsay_zero_write_and_barrier(self) -> None:
        living_town.visit_third_space(
            self.root,
            spot_id="coin_laundromat",
            visitor_side="subject",
            garment_name_cn="灯芯绒外套",
            note_cn="烘衣服时看了半页旧杂志",
            now_iso=_iso("13:00"),
        )
        living_town.log_neighbor_favor(
            self.root,
            regular_id="auntie_lin",
            favor_kind="return_umbrella",
            note_cn="顺路归还了借用的青竹伞",
            actor_side="subject",
            now_iso=_iso("13:20"),
        )
        # Seed a town hearsay note on the living town bulletin state
        town_file = self.root / "world" / "v05_living_town.json"
        town_doc = json.loads(town_file.read_text(encoding="utf-8"))
        town_doc["hearsay_notes"] = [
            {
                "note_id": "hs_w33_01",
                "hearsay_source_cn": "林阿姨",
                "text_cn": "坡上观景台这周末傍晚能看见双层晚霞",
                "author_side": "town",
                "created_at": _iso("13:30"),
            }
        ]
        town_file.write_text(json.dumps(town_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        before_reads = _snap(self.root)
        llm_ctx = routine._build_safe_llm_context({}, _dt("14:00"), self.root)
        lived_txt = ctx_bridge.build_lived_turn_context(
            self.root, incoming_text="小镇今天有什么新鲜事", now_iso=_iso("14:00")
        )
        self.assertEqual(_snap(self.root), before_reads)
        self.assertTrue(len(llm_ctx["third_space_availability"]) >= 1)
        self.assertTrue(len(llm_ctx["acquaintance_cues"]) >= 1)
        self.assertLessEqual(len(lived_txt), ctx_bridge.MAX_LIVED_CONTEXT_CHARS)
        self.assertIn("听林阿姨说的", lived_txt)
        self.assertIn("未核实", lived_txt)

        # Corrupting Unified Forget Barrier fails closed without crashing or leaking hearsay
        barrier_file = rlf._state_path(self.root)
        barrier_file.parent.mkdir(parents=True, exist_ok=True)
        barrier_file.write_text("{corrupted-json", encoding="utf-8")
        try:
            proj_3sp = living_town.read_third_spaces_and_acquaintances_zero_write(
                self.root, now_iso=_iso("14:05")
            )
            self.assertTrue(proj_3sp["barrier_fail_closed"])
            self.assertEqual(proj_3sp["hearsay_notes"], [])
        finally:
            barrier_file.unlink(missing_ok=True)

    def test_04_bounded_inquiry_requires_empirical_evidence_never_fake_time_epiphany(self) -> None:
        proj_open, _ = ad_engine.open_bounded_inquiry(
            self.root,
            question="为什么雨天傍晚河岸渡船总会晚五分钟",
            topic_tag="ferry_rain_delay",
            next_evidence_needed="雨天去渡口看一次时刻牌与缆绳操作",
            step_budget=3,
            operation_key="op:w34a:inq:open",
            now_iso=_iso("09:00"),
        )
        inq_id = proj_open["inquiries"][0]["inquiry_id"]

        # Safe LLM context exposes open inquiry zero-write
        before_ctx = _snap(self.root)
        llm_ctx = routine._build_safe_llm_context({}, _dt("10:00"), self.root)
        self.assertEqual(_snap(self.root), before_ctx)
        self.assertEqual(llm_ctx["active_inquiries_summary"][0]["inquiry_id"], inq_id)

        # Pure time-only / empty advance is blocked in daily loop bridge
        slices: list[str] = []
        details: dict[str, Any] = {}
        refused = loop_bridge._settle_v02_advance_bounded_inquiry(
            self.root,
            self.root / "life",
            {
                "inquiry_id": inq_id,
                "time_only": True,
                "note": "已经过去了48小时",
                "operation_key": "op:w34a:inq:fake_time",
            },
            now_iso=_iso("12:00"),
            slices_updated=slices,
            details=details,
        )
        self.assertIsNotNone(refused)
        self.assertEqual(refused.get("reason_code"), "FAKE_EPIPHANY_BLOCKED_NO_NEW_EVIDENCE")

        # Slot settlement with inquiry_id but NO clue_note_cn records zero evidence
        work_state: dict[str, Any] = {}
        routine.settle_slot_transition_effects(
            self.root,
            work_state,
            {
                "local_date": DAY_1,
                "kind": "stroll",
                "primitive": "casual_away",
                "started_hm": "13:00",
                "title_cn": "河岸散步",
                "away_from_home": True,
                "effect": {"verb": "VISIT_PLACE", "venue_cn": "河岸渡口", "inquiry_id": inq_id},
            },
            {
                "local_date": DAY_1,
                "current_activity": {
                    "kind": "free_living",
                    "primitive": "free_home",
                    "started_hm": "14:00",
                    "title_cn": "回屋",
                    "away_from_home": False,
                },
            },
            _dt("14:05"),
        )
        mid_proj = ad_engine.project_v02_agency_depth(self.root, has_subject_capability=True, now_iso=_iso("14:06"))
        self.assertEqual(len(mid_proj["inquiries"][0]["evidence_notes"]), 0)
        self.assertEqual(mid_proj["inquiries"][0]["status"], "OPEN")

        # Slot settlement WITH empirical clue_note_cn advances OPEN -> INVESTIGATING
        routine.settle_slot_transition_effects(
            self.root,
            work_state,
            {
                "local_date": DAY_1,
                "kind": "stroll_2",
                "primitive": "casual_away",
                "started_hm": "15:00",
                "title_cn": "雨中看渡船靠岸",
                "away_from_home": True,
                "effect": {
                    "verb": "VISIT_PLACE",
                    "venue_cn": "河岸渡口",
                    "inquiry_id": inq_id,
                    "clue_note_cn": "船夫雨天要先垫防滑草垫再解缆，每次多花约五分钟",
                },
            },
            {
                "local_date": DAY_1,
                "current_activity": {
                    "kind": "free_living",
                    "primitive": "free_home",
                    "started_hm": "16:00",
                    "title_cn": "回屋记笔记",
                    "away_from_home": False,
                },
            },
            _dt("16:05"),
        )
        after_proj = ad_engine.project_v02_agency_depth(self.root, has_subject_capability=True, now_iso=_iso("16:06"))
        inq_after = after_proj["inquiries"][0]
        self.assertEqual(inq_after["status"], "INVESTIGATING")
        self.assertEqual(len(inq_after["evidence_notes"]), 1)
        self.assertIn("防滑草垫", inq_after["evidence_notes"][0]["note"])

    def test_05_short_term_satiation_rotates_without_deleting_supported_preference(self) -> None:
        # Establish a real alternative and cost-bearing choices in different contexts.
        for idx, (day, tea, options) in enumerate((
            ("2026-11-24", "烘焙玄米茶", ["烘焙玄米茶", "薄荷柠檬水"]),
            ("2026-11-24", "陈皮白茶", ["陈皮白茶", "薄荷柠檬水"]),
            (DAY_1, "陈皮白茶", ["陈皮白茶", "烘焙玄米茶"]),
            (DAY_1, "陈皮白茶", ["陈皮白茶", "烘焙玄米茶", "薄荷柠檬水"]),
        )):
            ad_engine.apply_agency_depth_mutation(
                self.root,
                {
                    "action": "record_choice_episode",
                    "domain": "tea_drink",
                    "chosen": tea,
                    "choice_mode": "spontaneous",
                    "options": options,
                    "forgone_cost": f"放下{options[-1]}",
                    "operation_key": f"op:w34a:pref:{idx}",
                },
                actor_side="subject",
                now_iso=_iso(f"09:1{idx}", day),
            )

        # Accumulate short-term exposure satiation
        for step_i in range(4):
            ad_engine.apply_agency_depth_mutation(
                self.root,
                {
                    "action": "record_exposure_satiation",
                    "domain": "tea_drink",
                    "title": "陈皮白茶",
                    "operation_key": f"op:w34a:sat:{step_i}",
                },
                actor_side="subject",
                now_iso=_iso(f"10:{10 + step_i:02d}"),
            )

        llm_ctx = routine._build_safe_llm_context({}, _dt("10:30"), self.root)
        self.assertIn("tea_drink", llm_ctx["satiation_domains"])
        clean_ctx = planner.anti_spoil_check_daily_context(llm_ctx)
        self.assertIn("tea_drink", clean_ctx["satiation_domains"])

        # Long-term status remains SUPPORTED (never downgraded or erased)
        proj_now = ad_engine.project_v02_agency_depth(self.root, has_subject_capability=True, now_iso=_iso("10:30"))
        pref_doc = next(p for p in proj_now["preferences"] if p["domain"] == "tea_drink")
        self.assertEqual(pref_doc["status"], "SUPPORTED")

        # After 48h (> 3 half-lives of 16h), short-term satiation naturally decays below threshold
        llm_ctx_later = routine._build_safe_llm_context({}, _dt("12:00", "2026-11-27"), self.root)
        self.assertNotIn("tea_drink", llm_ctx_later["satiation_domains"])

    def test_06_cross_midnight_second_order_rule_gentle_compliance_and_breach(self) -> None:
        proj_rl, _ = ad_engine.apply_agency_depth_mutation(
            self.root,
            {
                "action": "manage_second_order_rule",
                "rule_op": "endorse",
                "title": "十一点半后收起屏幕早点歇眼睛",
                "trigger_window": "23:30-01:30",
                "reason_cn": "熬夜看字第二天容易头昏",
                "operation_key": "op:w34a:srule:01",
            },
            actor_side="subject",
            now_iso=_iso("20:00"),
        )
        rule_id = proj_rl["second_order_rules"][0]["rule_id"]

        # Planner matches cross-midnight window (23:45-00:25) against endorsed rule
        raw_ctx = routine._build_safe_llm_context(
            {"sleep_rhythm": {"sleep_hm": "01:30", "wake_hm": "08:30"}},
            _dt("21:00"),
            self.root,
        )
        clean_ctx = planner.anti_spoil_check_daily_context(raw_ctx)
        self.assertTrue(any(r["rule_id"] == rule_id for r in clean_ctx["second_order_rules_active"]))

        # Verify both routine's same-evening gap (23:35-23:55) AND cross-midnight wrap gap (23:00-01:00 -> 23:45-00:25)
        wrap_ctx = dict(clean_ctx)
        wrap_ctx["free_gaps"] = [{"start_hm": "23:00", "end_hm": "01:00"}]
        sanitized = planner._sanitize_plan_output(
            {
                "blocks": [
                    {
                        "primitive": "free_home",
                        "title_cn": "半夜翻两页画册才关灯",
                        "room_zone": "bed",
                        "start_hm": "23:45",
                        "end_hm": "00:25",
                        "rule_broken": True,
                        "effect": {"verb": "REST_RECOVER", "depth": "light"},
                    }
                ]
            },
            wrap_ctx,
        )
        self.assertEqual(len(sanitized["blocks"]), 1, sanitized)
        blk = sanitized["blocks"][0]
        self.assertEqual(blk["second_order_rule_id"], rule_id)
        self.assertTrue(blk["rule_broken"])

        # Round consequence breach has 0 affection penalty, 0 moral debt, and creates no emotional_tension.json
        broken_res = loop_bridge.settle_v02_v03_round_consequences(
            self.root,
            {
                "actor_side": "subject",
                "effect_state": "APPLIED",
                "action_kind": "REST",
                "title_cn": "半夜多翻了几页画册",
                "receipt_ref": "rcpt:w34a:so:broken",
                "operation_key": "op:w34a:so:broken",
                "second_order_rule_id": rule_id,
                "rule_broken": True,
            },
            now_iso=_iso("23:55"),
        )
        self.assertTrue(broken_res["settled"], broken_res)
        fb = broken_res["details"]["second_order_rule_feedback"]
        self.assertEqual(fb["effect"], "BROKEN")
        self.assertEqual(fb["affection_penalty"], 0)
        self.assertEqual(fb["moral_debt"], 0)
        self.assertFalse(fb["changes_relationship"])
        self.assertFalse((self.root / "phone" / "emotional_tension.json").exists())

        # Routine slot transition also records compliance cleanly
        work_state: dict[str, Any] = {}
        settled_comp = routine.settle_slot_transition_effects(
            self.root,
            work_state,
            {
                "local_date": DAY_1,
                "kind": "evening_wind_down",
                "primitive": "free_home",
                "started_hm": "23:35",
                "title_cn": "十一点半准时关屏泡脚",
                "away_from_home": False,
                "second_order_rule_id": rule_id,
                "rule_complied": True,
                "effect": {
                    "verb": "REST_RECOVER",
                    "depth": "light",
                    "second_order_rule_id": rule_id,
                    "rule_complied": True,
                },
            },
            {
                "local_date": "2026-11-26",
                "current_activity": {
                    "kind": "sleeping",
                    "primitive": "sleeping",
                    "started_hm": "00:10",
                    "title_cn": "熟睡",
                    "away_from_home": False,
                },
            },
            _dt("00:15", "2026-11-26"),
        )
        self.assertTrue(
            any(e.startswith(f"so_rule:{rule_id}:") for e in settled_comp["settled_events"]),
            settled_comp,
        )

    def test_07_explicit_creation_registration_enters_world_idempotently(self) -> None:
        work_state: dict[str, Any] = {}
        prev_marker = {
            "local_date": DAY_1,
            "kind": "craft_finish",
            "primitive": "focused_home",
            "started_hm": "19:00",
            "ticked_at": _iso("20:28"),
            "title_cn": "画完雨夜港湾水彩明信片",
            "away_from_home": False,
            "effect": {
                "verb": "ADVANCE_ARC",
                "arc_title_cn": "港湾水彩手绘集",
                "step_note_cn": "晾干封好最后一张明信片放进书箱",
                "publish_creation": {
                    "creation_kind": "postcard",
                    "title_cn": "雨夜港湾水彩明信片",
                    "description_cn": "画了栈桥灯影和水纹",
                },
            },
        }
        next_proj = {
            "local_date": DAY_1,
            "current_activity": {
                "kind": "free_living",
                "primitive": "free_home",
                "started_hm": "20:30",
                "title_cn": "收拾桌面",
                "away_from_home": False,
            },
        }
        res_1 = routine.settle_slot_transition_effects(
            self.root, work_state, prev_marker, next_proj, _dt("20:35")
        )
        self.assertFalse(any(e.startswith("creation_world:") for e in res_1["settled_events"]), res_1)
        town_snap = living_town.read_living_town_snapshot(self.root, now_iso=_iso("20:35"))
        self.assertNotIn("雨夜港湾水彩明信片", json.dumps(town_snap.get("drifting_bookbox"), ensure_ascii=False))

        registered = loop_bridge.register_creation_into_world(
            self.root,
            creation_kind="postcard",
            title_cn="雨夜港湾水彩明信片",
            description_cn="画了栈桥灯影和水纹",
            source_ref="subject:finished_postcard",
            operation_key="explicit_postcard",
            now_iso=_iso("20:38"),
        )
        self.assertTrue(registered["ok"], registered)

        town_snap = living_town.read_living_town_snapshot(self.root, now_iso=_iso("20:40"))
        box = town_snap.get("drifting_bookbox")
        books = box.get("books") if isinstance(box, dict) else (box or [])
        matching_books = [b for b in books if "雨夜港湾水彩明信片" in json.dumps(b, ensure_ascii=False)]
        self.assertEqual(len(matching_books), 1, books)

        # Replay of direct register_creation_into_world with same operation_key & payload is 100% zero-write
        snap_before_dup = _snap(self.root)
        dup_res = loop_bridge.register_creation_into_world(
            self.root,
            creation_kind="postcard",
            title_cn="雨夜港湾水彩明信片",
            description_cn="画了栈桥灯影和水纹",
            source_ref="subject:finished_postcard",
            operation_key="explicit_postcard",
            now_iso=_iso("20:45"),
        )
        self.assertTrue(dup_res["ok"] and dup_res["duplicate"] and dup_res["zero_write"], dup_res)
        self.assertEqual(_snap(self.root), snap_before_dup)

        # Same operation_key with conflicting title refuses cleanly without mutating state
        conflict_res = loop_bridge.register_creation_into_world(
            self.root,
            creation_kind="postcard",
            title_cn="擅自篡改另一张明信片",
            source_ref="subject:finished_postcard",
            operation_key="explicit_postcard",
            now_iso=_iso("20:46"),
        )
        self.assertFalse(conflict_res["ok"])
        self.assertEqual(conflict_res["reason_code"], "OPERATION_KEY_CONFLICT")
        self.assertEqual(_snap(self.root), snap_before_dup)

    def test_08_this_test_file_hygiene(self) -> None:
        raw = Path(__file__).read_bytes()
        self.assertFalse(raw.startswith(b"\xef\xbb\xbf"))
        self.assertNotIn(b"\r", raw)
        text = raw.decode("utf-8")
        for ch in text:
            self.assertNotEqual(unicodedata.category(ch), "So")


if __name__ == "__main__":
    unittest.main()
