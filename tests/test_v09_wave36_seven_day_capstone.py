#!/usr/bin/env python3
"""Wave 36 Ch.65 7-Day End-to-End Capstone Verification (llm_calls == 0).

Simulates a continuous 7-day week (Monday 2026-11-23 through Sunday 2026-11-29)
on an isolated instance root exercising every outline pillar from Waves 29-35:
- Weekday work vs lazy weekend rhythm + rain weather + early_closing blocks;
- Power-off HOST_GAP honest blank catch-up (0 fabricated memories);
- Remote travel out vs home studio/workbench curio prop transitions;
- Dynamic catalog finite stock decrement, taste memory, cookie tin repurpose;
- 4-slot home_staging_corner & desk_staging_tray with enters_todo == False;
- Cross-store cup-stationery blocker (409 CUP_OCCUPIED_BY_STATIONERY) vs spare cup;
- Bounded inquiry (blocked time-only epiphany vs real empirical clue advance);
- Short-term satiation rotation preserving SUPPORTED preferences;
- Cross-midnight second-order gentle self-rule (0 affection/moral penalty);
- >14d spontaneous fuzzy recall vs selective archive-checked exact unlock;
- <100B isolated shared idioms, timeless relay notebook (branches + sketch),
  work_back_face shared future notes (no red dot), scoped preference lock
  (409 PRIVATE_STORY_SCOPE_PROTECTED, 0 casual/story bleed), non-conflation
  guardrails, and Day 7 accumulated room/world evolution.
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
    REPO_ROOT / "components" / "world" / "service",
    REPO_ROOT / "components" / "life" / "scripts",
    REPO_ROOT / "components" / "phone",
):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import hermes_plugin  # noqa: E402
import lived_context_bridge as ctx_bridge  # noqa: E402
from components.life.scripts import life_dwell  # noqa: E402
from components.life.scripts import lived_memory_sink as mem_sink  # noqa: E402
from components.life.scripts import v02_agency_depth_engine as ad_engine  # noqa: E402
from components.life.scripts import v02_recall_projection as recall_proj  # noqa: E402
from components.life.scripts import v02_v03_daily_loop_bridge as loop_bridge  # noqa: E402
from components.life.scripts import v04_elastic_play_learning as elastic_play  # noqa: E402
from components.life.scripts import v08_emergent_echoes as echoes  # noqa: E402
from components.life.scripts import v09_daily_living_llm_planner as planner  # noqa: E402
from chiyo_bundle import phone_tool  # noqa: E402
from components.life.scripts import v09_daily_living_routine as routine  # noqa: E402
from components.phone import somatic_comfort_view as somatic_view  # noqa: E402
from components.phone import stance_containment_view as stance_view  # noqa: E402
from components.phone import v03_ecology_view as eco_view  # noqa: E402
from components.phone import v09_living_agency_view as la_view  # noqa: E402
from components.world.scripts import instance_paths  # noqa: E402
from components.world.scripts import personal_objects_taxonomy as pot  # noqa: E402
from components.world.scripts import v04_neighborhood_living as v04_nb  # noqa: E402
from components.world.scripts import v05_living_town_engine as living_town  # noqa: E402
from components.world.scripts import v08_universal_matter as matter_engine  # noqa: E402
from components.world.scripts import world_content_catalog as catalog  # noqa: E402
from components.world.scripts import world_room_environment as room_env  # noqa: E402
from scripts import nyairo_day  # noqa: E402
from scripts import v02_wall_clock_soak  # noqa: E402

TZ_BJT = timezone(timedelta(hours=8))

SEALED_SHA256: dict[str, str] = {
    "components/life/scripts/autonomous_life_assembly.py": "f14fe6291e1a604520318ebf69acedb583dfc876bfde42f538d6f91017f37434",
    "components/life/scripts/life_sharing_service.py": "0becf7df4d9b34881817ff6f1defdcc15929eacbd6183d4c8a38c5a048d46038",
    "components/native/native_recall/readonly_recall_adapter.py": "6667ff66fe8105f28f436609f0cd8d744b185c0580e7f1642aafef0b873af78a",
    "NOW.md": "d77be1900e94b5e997a389831b864aab5207459bfc5ac763d1b9d90c6c181152",
    "plugins/chiyo/__init__.py": "8d6ba0f9295677c9371f0e9be07442096eba67438451ae99fa57312ca622bed7",
    "components/native/native_recall/production_consumption_evaluator_v0_3.py": "141822d19049a8a5247b68885616cd0c156d616dea84d36ab099584605fc1b41",
    "components/native/native_recall/production_consumption_evaluator_v0.py": "f7fdeccecea1c1a8377f4806d1d09b1a203367eb58bdc56505e021c264eb2400",
    "components/native/native_recall/CANDIDATE_CONSUMPTION_POLICY_V0_3.json": "6228d24345249aed862f56484004c522e7573760d0288480ca3e87008a1514b2",
    "components/world/scripts/v05_unified_world_fabric.py": "e6d5ce671872285935c9840a1de0cb75687b5562fe89c45b5ba10a402ffc0772",
}


def _dt(day_str: str, hhmm: str) -> datetime:
    y, m, d = (int(x) for x in day_str.split("-", 2))
    hh, mm = (int(x) for x in hhmm.split(":", 1))
    return datetime(y, m, d, hh, mm, tzinfo=TZ_BJT)


def _iso(day_str: str, hhmm: str) -> str:
    return _dt(day_str, hhmm).isoformat(timespec="seconds")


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


class Wave36SevenDayCapstoneTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="nyairo-w36-7day-")
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_01_continuous_seven_day_outline_proof(self) -> None:
        d1 = "2026-11-23"  # Mon
        d2 = "2026-11-24"  # Tue
        d3 = "2026-11-25"  # Wed
        d4 = "2026-11-26"  # Thu
        d5 = "2026-11-27"  # Fri
        d6 = "2026-11-28"  # Sat
        d7 = "2026-11-29"  # Sun

        # --- Day 1 (Mon): Weekday rhythm, dynamic catalog + tin, 4-slot tray + cup stationery ---
        routine.apply_daily_living_action(
            self.root,
            {
                "action": "update_sleep_rhythm",
                "wake_hm": "07:30",
                "sleep_hm": "23:30",
                "weekend_wake_hm": "09:30",
            },
            actor_side="subject",
            now_iso=_iso(d1, "07:00"),
        )
        routine.apply_daily_living_action(
            self.root,
            {
                "action": "update_schedule",
                "weekday": 1,
                "blocks": [
                    {
                        "title_cn": "植物标本馆整理兼职",
                        "location_cn": "街区标本馆",
                        "kind": "shift",
                        "primitive": "engaged_away",
                        "away_from_home": True,
                        "start_hm": "09:30",
                        "end_hm": "12:00",
                    }
                ],
            },
            actor_side="subject",
            now_iso=_iso(d1, "07:05"),
        )
        mon_work = routine.read_daily_living_projection(self.root, now_iso=_iso(d1, "10:15"))
        self.assertEqual(mon_work["current_activity"]["title_cn"], "植物标本馆整理兼职")

        # Seed dynamic catalog item (biscuit tin) & warm drink + earn income
        eco_view.mutate_v03_ecology_view(
            self.root,
            {
                "action": "complete_independent_work",
                "job_kind": "proofreading_shift",
                "amount_cents": 6000,
                "title": "秋日书稿校对",
                "work_ref": "work:7d:01",
                "operation_key": "op:7d:earn:d1",
            },
            actor_side="subject",
            now_iso=_iso(d1, "12:15"),
        )
        batch_d1 = catalog.register_catalog_batch(
            self.root,
            items=[
                {
                    "template_id": "snack_portable",
                    "store_id": "home_goods_store",
                    "name_cn": "海盐桂花酥铁盒",
                    "description_cn": "烤桂花酥，吃完空铁盒刚好收进书桌",
                    "price_tier": "standard",
                    "price": 480,
                    "stock_initial": 2,
                    "portions": 1,
                    "taste_note_cn": "微咸酥香带干桂花甜韵",
                    "reusable_container_spec": {
                        "container_kind": "cookie_tin",
                        "label_cn": "青瓷绿铁皮酥饼盒",
                        "capacity_slots": 4,
                        "drinkware": False,
                        "supported_capabilities": ["STORE_ITEMS", "ATTACH_LABEL", "ADD_NOTE"],
                    },
                    "season": "autumn",
                },
                {
                    "template_id": "decor_fixture",
                    "store_id": "home_goods_store",
                    "name_cn": "亚麻暖光小台灯",
                    "description_cn": "放在书桌一角的素面台灯",
                    "price_tier": "standard",
                    "price": 1500,
                    "stock_initial": 1,
                    "surfaces": [],
                    "light_band": "moderate",
                    "material_cn": "亚麻布与榉木座",
                    "season": "autumn",
                },
            ],
            source_kind="manual_seed",
            trigger_reason="SEASON_ARRIVAL",
            operation_key="op:7d:batch:d1",
            now_iso=_iso(d1, "13:00"),
        )
        tin_id = next(x["catalog_item_id"] for x in batch_d1["registered_items"] if x["name_cn"] == "海盐桂花酥铁盒")

        # 4-slot desk staging corner & tray (no clutter todo!) + pen inside ceramic_mug
        for i in range(4):
            matter_engine.compose_open_act(
                self.root,
                {
                    "intent_cn": f"随手把小物{i}放暂放角",
                    "steps": [
                        {
                            "op": "INTRODUCE_ITEM",
                            "object_id": f"tray_item_{i}",
                            "label_cn": f"随手小物{i}",
                            "item_kind": "tool",
                            "target_parent_id": "home_staging_corner",
                        }
                    ],
                },
                now_iso=_iso(d1, f"14:0{i}"),
            )
        sc_proj_d1 = stance_view.read_stance_containment(self.root, now=_iso(d1, "14:10"), subject_view=True)
        tray = next(c for c in sc_proj_d1["object_containment"]["containers"] if c["container_id"] == "desk_staging_tray")
        self.assertEqual(tray["capacity"], 4)
        self.assertIs(tray["enters_todo"], False)

        stance_view.apply_stance_containment_action(
            self.root,
            {"action": "pick_and_put_in_container", "item_id": "fountain_pen", "container_id": "ceramic_mug", "hand_slot": "right_hand"},
            now=_iso(d1, "14:20"),
            subject_view=True,
        )
        c_mug, body_mug = somatic_view.mutate_somatic_comfort_view(
            self.root,
            {"action": "offer", "slot": "drink", "kind": "warm_water", "position": "desk_side", "container_id": "ceramic_mug"},
            actor_side="partner",
            now_iso=_iso(d1, "14:30"),
        )
        self.assertEqual(c_mug, 409)
        self.assertEqual(body_mug["reason_code"], "CUP_OCCUPIED_BY_STATIONERY")
        self.assertIs(body_mug["changes_relationship"], False)
        c_spare, _ = somatic_view.mutate_somatic_comfort_view(
            self.root,
            {"action": "offer", "slot": "drink", "kind": "warm_water", "position": "desk_side", "container_id": "ceramic_mug", "use_spare_cup": True},
            actor_side="partner",
            now_iso=_iso(d1, "14:31"),
        )
        self.assertEqual(c_spare, 200)

        # Purchase biscuit tin via slot transition -> stock 2->1, flavor memory + repurposed tin
        dl_state: dict[str, Any] = {}
        routine.settle_slot_transition_effects(
            self.root,
            dl_state,
            {
                "local_date": d1,
                "kind": "shop",
                "primitive": "casual_away",
                "started_hm": "15:00",
                "title_cn": "去买海盐桂花酥",
                "away_from_home": True,
                "effect": {"verb": "BUY_SMALL_ITEM", "catalog_item_id": tin_id, "item_title": "海盐桂花酥铁盒", "venue_cn": "杂货店", "price_cents": 480},
            },
            {"local_date": d1, "current_activity": {"kind": "free_living", "primitive": "free_home", "started_hm": "16:00", "title_cn": "回屋", "away_from_home": False}},
            _dt(d1, "16:05"),
        )
        self.assertEqual(
            next(x for x in catalog.read_dynamic_catalog_zero_write(self.root, now_iso=_iso(d1, "16:10"))["items"] if x["catalog_item_id"] == tin_id)["stock_remaining"],
            1,
        )

        # --- Day 2 (Tue): Rain weather + third space + favor + hearsay + empirical inquiry ---
        v04_nb.apply_v04_neighborhood_command(
            self.root,
            {"action": "set_local_weather", "weather": "rain", "operation_key": "op:7d:rain:d2"},
            actor_side="subject",
            now_iso=_iso(d2, "09:00"),
        )
        living_town.visit_third_space(
            self.root, spot_id="coin_laundromat", visitor_side="subject", garment_name_cn="亚麻衬衫", note_cn="听雨烘衬衫", now_iso=_iso(d2, "10:00")
        )
        living_town.log_neighbor_favor(
            self.root, regular_id="auntie_lin", favor_kind="return_umbrella", note_cn="归还备用折伞", actor_side="subject", now_iso=_iso(d2, "10:30")
        )
        proj_inq, _ = ad_engine.open_bounded_inquiry(
            self.root, question="下雨时巷口哪盏路灯总比平常早亮十分钟", topic_tag="rain_lamp", next_evidence_needed="傍晚去巷口亲眼看一次", step_budget=3, operation_key="op:7d:inq:open", now_iso=_iso(d2, "11:00")
        )
        inq_id = proj_inq["inquiries"][0]["inquiry_id"]
        fake_res = loop_bridge._settle_v02_advance_bounded_inquiry(
            self.root, self.root / "life",
            {"inquiry_id": inq_id, "time_only": True, "note": "干等了六小时", "operation_key": "op:7d:inq:fake"},
            now_iso=_iso(d2, "17:00"), slices_updated=[], details={},
        )
        self.assertEqual((fake_res or {}).get("reason_code"), "FAKE_EPIPHANY_BLOCKED_NO_NEW_EVIDENCE")
        routine.settle_slot_transition_effects(
            self.root,
            dl_state,
            {
                "local_date": d2, "kind": "rain_walk", "primitive": "casual_away", "started_hm": "17:15", "title_cn": "雨里去巷口看路灯", "away_from_home": True,
                "effect": {"verb": "VISIT_PLACE", "venue_cn": "旧巷口", "inquiry_id": inq_id, "clue_note_cn": "光敏探头被湿树叶遮了一半所以提前触发"},
            },
            {"local_date": d2, "current_activity": {"kind": "free_living", "primitive": "free_home", "started_hm": "18:00", "title_cn": "回屋擦头发", "away_from_home": False}},
            _dt(d2, "18:05"),
        )
        self.assertEqual(ad_engine.project_v02_agency_depth(self.root, has_subject_capability=True, now_iso=_iso(d2, "18:10"))["inquiries"][0]["status"], "INVESTIGATING")

        # --- Day 3 (Wed): Workbench tray + SUPPORTED/satiation + second-order rule + non-conflation ---
        wb_file = self.root / "phone" / "workbench_tray.json"
        wb_file.parent.mkdir(parents=True, exist_ok=True)
        wb_file.write_text(json.dumps({"tray": {"work": {"artifact_id": "art_7d_sketch", "title_cn": "雨夜栈桥水彩稿", "status": "draft"}}}, ensure_ascii=False) + "\n", encoding="utf-8")
        props_d3 = routine.read_active_prop_affordances_zero_write(self.root, _dt(d3, "10:00"), state=dl_state)
        self.assertIn("workbench:work", {p["prop_ref"] for p in props_d3})

        for idx in (1, 2):
            ad_engine.apply_agency_depth_mutation(
                self.root,
                {"action": "record_choice_episode", "domain": "tea_drink", "chosen": "陈皮白茶", "choice_mode": "spontaneous", "options": ["陈皮白茶", "乌龙茶"], "operation_key": f"op:7d:pref:{idx}"},
                actor_side="subject", now_iso=_iso(d3, f"10:1{idx}"),
            )
        for si in range(4):
            ad_engine.apply_agency_depth_mutation(
                self.root,
                {"action": "record_exposure_satiation", "domain": "tea_drink", "title": "陈皮白茶", "operation_key": f"op:7d:sat:{si}"},
                actor_side="subject", now_iso=_iso(d3, f"11:0{si}"),
            )
        self.assertIn("tea_drink", routine._read_satiation_domains_zero_write(self.root, _iso(d3, "11:20")))

        proj_rl, _ = ad_engine.apply_agency_depth_mutation(
            self.root,
            {"action": "manage_second_order_rule", "rule_op": "endorse", "title": "深夜少刷手机早点歇着", "trigger_window": "23:30-01:30", "reason_cn": "眼睛累", "operation_key": "op:7d:srule"},
            actor_side="subject", now_iso=_iso(d3, "19:00"),
        )
        srule_id = proj_rl["second_order_rules"][0]["rule_id"]
        so_res = loop_bridge.settle_v02_v03_round_consequences(
            self.root,
            {"actor_side": "subject", "effect_state": "APPLIED", "action_kind": "REST", "title_cn": "晚睡了半小时", "receipt_ref": "rcpt:7d:so", "operation_key": "op:7d:so", "second_order_rule_id": srule_id, "rule_broken": True},
            now_iso=_iso(d3, "23:45"),
        )
        self.assertEqual(so_res["details"]["second_order_rule_feedback"]["affection_penalty"], 0)
        self.assertFalse((self.root / "phone" / "emotional_tension.json").exists())

        # --- Day 4-5 (Thu-Fri): Power-off gap honest blank + remote journey vs home + gig + arc creation -> world ---
        gap = life_dwell.evaluate_host_gap(_iso(d4, "02:00"), _iso(d4, "09:00"))
        self.assertIsNotNone(gap)
        self.assertTrue(gap["honest_blank"])
        self.assertEqual(gap["fabricated_memories"], 0)
        day_tick = nyairo_day.run_v03_background_clock_tick(self.root, now_iso=_iso(d4, "09:00"), force_init=False)
        self.assertEqual(day_tick.get("llm_calls", 0), 0)

        # Remote journey start vs returning home
        v04_nb.apply_v04_neighborhood_command(
            self.root,
            {"action": "start_journey", "target_place": "bookstore", "operation_key": "op:7d:trip:d4"},
            actor_side="subject", now_iso=_iso(d4, "14:00"),
        )
        # Complete gig + mainline creation -> drifting_bookbox & shared work-back future note
        routine.settle_slot_transition_effects(
            self.root,
            dl_state,
            {
                "local_date": d5, "kind": "gig_work", "primitive": "focused_home", "started_hm": "15:00", "title_cn": "手绘明信片小单", "away_from_home": False,
                "effect": {"verb": "EARN_SHIFT", "gig_id": "gig_7d_01", "job_kind": "proofreading_shift", "pay_cents": 1600},
            },
            {"local_date": d5, "current_activity": {"kind": "free_living", "primitive": "free_home", "started_hm": "17:00", "title_cn": "歇会儿", "away_from_home": False}},
            _dt(d5, "17:05"),
        )
        world_cr = loop_bridge.register_creation_into_world(
            self.root,
            creation_kind="postcard",
            title_cn="雨夜站台七日水彩卡",
            description_cn="攒了一周素描画出的成稿",
            source_workbench_id="art_7d_sketch",
            operation_key="op:7d:pub:d5",
            now_iso=_iso(d5, "18:00"),
        )
        self.assertTrue(world_cr["ok"] and world_cr["registered"], world_cr)
        art_id = "art_7d_sketch"
        echoes.apply_emergent_echoes_mutation(
            self.root,
            {"action": "plant_future_question", "question_cn": "下次要不要换成暖灰纸重画", "anchor_kind": "work", "anchor_ref": art_id, "anchor_version_id": "v1", "keywords": ["暖灰纸"], "visibility": "shared"},
            actor_side="subject", now_iso=_iso(d5, "18:15"),
        )
        echoes.apply_emergent_echoes_mutation(
            self.root,
            {"action": "plant_future_question", "question_cn": "藏在心里的小怯意", "anchor_kind": "work", "anchor_ref": art_id, "anchor_version_id": "v1", "keywords": ["怯意"], "visibility": "private"},
            actor_side="subject", now_iso=_iso(d5, "18:16"),
        )
        back_shared = echoes.match_work_back_questions_zero_write(self.root, work_ref=art_id, version_id="v1", include_private=False, now_iso=_iso(d5, "18:20"))
        self.assertEqual(len(back_shared), 1)
        self.assertFalse(back_shared[0]["has_red_dot"])
        self.assertNotIn("怯意", back_shared[0]["question_cn"])

        # --- Day 6 (Sat): Weekend schedule + >14d fuzzy vs archive unlock + slow companionship ---
        sat_morning = routine.read_daily_living_projection(self.root, now_iso=_iso(d6, "08:30"))
        self.assertTrue(sat_morning["current_activity"]["quiet_sleep"], sat_morning["current_activity"])

        mem_sink.emit_lived_episode_safe(
            self.root,
            {
                "episode_key": "ep:7d:old_harbor",
                "domain": "v05_town",
                "topic": "海岬老灯塔看日落",
                "exact_detail": "2026-10-12 17:40 在海岬老灯塔看日落",
                "gist_summary": "秋天曾去海岬灯塔看日落",
                "occurred_at": "2026-10-12T17:40:00+08:00",
            },
            now_iso=_iso(d6, "10:00"),
        )
        hermes_plugin.memory_tool_gate("chiyo_phone", {"action": "today"}, session_id="s7d_today", platform="cli")
        self.assertFalse(hermes_plugin._is_phone_archive_consult_action({"action": "today"}))
        self.assertIsNone(hermes_plugin._SESSION_ARCHIVE_CONSULTED.get("s7d_today"))
        obj_raw = [{"memory_id": "m_old", "topic": "海岬老灯塔", "text": "2026-10-12 17:40 在海岬老灯塔看日落", "occurred_at": "2026-10-12T17:40:00+08:00"}]
        after_today = hermes_plugin._apply_ch131_clarity_safe(
            obj_raw,
            consulted_archive=False,
            now_iso=_iso(d6, "10:05"),
        )
        self.assertNotIn("2026-10-12", str(after_today[0].get("text") or ""))

        unlocked = hermes_plugin._apply_ch131_clarity_safe(
            obj_raw,
            consulted_archive=True,
            consulted_terms=["灯塔"],
            source_cn="旧手账",
            explicit_filter=True,
            now_iso=_iso(d6, "10:06"),
        )
        self.assertIn("[刚翻过旧手账]", str(unlocked[0].get("text") or ""))
        self.assertIn("2026-10-12", str(unlocked[0].get("text") or ""))

        # Codeword <100B, timeless notebook, work_note lock vs casual isolation
        idiom_proj, _ = echoes.apply_emergent_echoes_mutation(
            self.root,
            {"action": "propose_shared_idiom", "phrase": "蓝灯亮了", "meaning_cn": "记得屋里还有人留着一盏热茶", "origin_summary_cn": "下雨夜回家聊起来的"},
            actor_side="subject", now_iso=_iso(d6, "11:00"),
        )
        self.assertLess(idiom_proj["shared_idioms"][0]["compact_bytes"], 100)
        self.assertTrue(idiom_proj["shared_idioms"][0]["neighborhood_isolated"])

        nb_res, _ = elastic_play.apply_elastic_play_mutation(
            self.root,
            {"action": "append_shared_notebook", "text": "周末想重画灯塔门阶", "sketch_ref": "sketch:d6_01", "sketch_caption_cn": "门阶石阶", "due_date": "2026-12-01"},
            actor_side="subject", now_iso=_iso(d6, "12:00"),
        )
        self.assertNotIn("due_date", nb_res["shared_notebook"]["entries"][-1])

        elastic_play.apply_elastic_play_mutation(
            self.root,
            {"action": "teach_scoped_preference", "scope": "work_note", "instruction": "整理纪要先写三条要点"},
            actor_side="subject", now_iso=_iso(d6, "13:00"),
        )
        with self.assertRaises(elastic_play.V04ConflictError) as priv_err:
            elastic_play.apply_elastic_play_mutation(
                self.root,
                {"action": "teach_scoped_preference", "scope": "private_story", "instruction": "小说结尾必须大团圆"},
                actor_side="subject", now_iso=_iso(d6, "13:01"),
            )
        self.assertEqual(priv_err.exception.reason_code, "PRIVATE_STORY_SCOPE_PROTECTED")
        self.assertEqual(elastic_play.read_scoped_preferences_for_scene_zero_write(self.root, active_scene_scope="casual_chat"), [])

        # Bridge check on casual story chat vs work_note + mug cue (100% zero-write!)
        snap_before_bridge = _snap(self.root)
        casual_ctx = ctx_bridge.build_lived_turn_context(
            self.root, incoming_text="晚上我想接着写我自己的短篇故事，今天好困", now_iso=_iso(d6, "20:00")
        )
        work_ctx = ctx_bridge.build_lived_turn_context(
            self.root, incoming_text="帮我整理工作笔记提纲，另外钢笔放在哪儿了", now_iso=_iso(d6, "20:01")
        )
        self.assertEqual(_snap(self.root), snap_before_bridge)
        self.assertNotIn("整理纪要先写三条要点", casual_ctx)
        self.assertIn("整理纪要先写三条要点", work_ctx)
        self.assertIn("粗陶杯", work_ctx)
        self.assertLessEqual(len(work_ctx), ctx_bridge.MAX_LIVED_CONTEXT_CHARS)

        # --- Day 7 (Sun): Early closing + Day 7 accumulated room/taxonomy/town + invariants ---
        catalog.register_catalog_batch(
            self.root,
            events=[
                {"template_id": "early_closing", "venue_id": "bookshop", "title_cn": "旧书店周日下午提前盘点打烊", "closed_from_hhmm": "15:00", "date_iso": d7, "reason_notice_cn": "盘点休整", "season": "autumn"}
            ],
            source_kind="manual_seed", trigger_reason="SCHEDULED_RESTOCK", operation_key="op:7d:close:d7", now_iso=_iso(d7, "10:00"),
        )
        tax_d7 = pot.read_personal_objects_taxonomy_zero_write(self.root, now_iso=_iso(d7, "19:00"))
        town_d7 = living_town.read_living_town_snapshot(self.root, now_iso=_iso(d7, "19:00"))
        light_d7 = room_env.light_for_home(self.root, now=_iso(d7, "19:00"))
        self.assertIn("青瓷绿铁皮酥饼盒", json.dumps(tax_d7, ensure_ascii=False))
        self.assertIn("雨夜站台七日水彩卡", json.dumps(town_d7.get("drifting_bookbox"), ensure_ascii=False))
        self.assertIn("llm_calls", town_d7)
        self.assertEqual(town_d7["llm_calls"], 0)
        self.assertIsInstance(light_d7, dict)

        # Final contract & sealed file SHA-256 checks
        self.assertEqual(len(phone_tool.LIFE_UPDATE_SURFACES), 37)
        self.assertEqual(len(v02_wall_clock_soak.GET_ROUTES), 24)
        self.assertEqual(len(routine.SUBJECT_ONLY_ACTIONS), 16)
        self.assertEqual(ctx_bridge.MAX_LIVED_CONTEXT_CHARS, 2800)
        for rel_path, expected_sha in SEALED_SHA256.items():
            actual_sha = hashlib.sha256((REPO_ROOT / rel_path).read_bytes()).hexdigest()
            self.assertEqual(actual_sha, expected_sha, f"Sealed file modified: {rel_path}")

    def test_02_auditor_final_forget_barrier_and_symlink_hardening(self) -> None:
        d = "2026-11-28"
        elastic_play.apply_elastic_play_mutation(
            self.root,
            {"action": "teach_scoped_preference", "scope": "work_note", "instruction": "整理纪要先写要点"},
            actor_side="subject", now_iso=_iso(d, "10:00"),
        )
        echoes.apply_emergent_echoes_mutation(
            self.root,
            {"action": "plant_future_question", "question_cn": "记得换纸重画吗", "anchor_kind": "work", "anchor_ref": "work_fb_1", "anchor_version_id": "v1", "keywords": ["重画"], "visibility": "shared"},
            actor_side="subject", now_iso=_iso(d, "10:01"),
        )
        living_town.visit_third_space(self.root, spot_id="coin_laundromat", visitor_side="subject", garment_name_cn="风衣", note_cn="烘干", now_iso=_iso(d, "10:02"))
        living_town.log_neighbor_favor(self.root, regular_id="auntie_lin", favor_kind="return_umbrella", note_cn="还伞", actor_side="subject", now_iso=_iso(d, "10:03"))

        self.assertTrue(len(elastic_play.read_scoped_preferences_for_scene_zero_write(self.root, active_scene_scope="work_note")) >= 1)
        self.assertTrue(len(echoes.match_work_back_questions_zero_write(self.root, work_ref="work_fb_1", version_id="v1", include_private=False, now_iso=_iso(d, "10:05"))) >= 1)
        self.assertTrue(len(routine._read_town_atmosphere_cues_zero_write(self.root, _iso(d, "10:06"))) >= 1)
        self.assertTrue(len(routine._read_third_space_cues_zero_write(self.root, _iso(d, "10:06"))) >= 1)
        self.assertTrue(len(routine._read_acquaintance_cues_zero_write(self.root, _iso(d, "10:06"))) >= 1)

        # Corrupt governance barrier state -> fail_closed == True across every zero-write reader
        gov_path = self.root / "governance" / "v02_representation_lease_forget_state.json"
        gov_path.parent.mkdir(parents=True, exist_ok=True)
        gov_path.write_text("{corrupt-json", encoding="utf-8")

        self.assertEqual(elastic_play.read_scoped_preferences_for_scene_zero_write(self.root, active_scene_scope="work_note"), [])
        self.assertEqual(echoes.match_work_back_questions_zero_write(self.root, work_ref="work_fb_1", version_id="v1", include_private=False, now_iso=_iso(d, "10:10")), [])
        self.assertEqual(routine._read_town_atmosphere_cues_zero_write(self.root, _iso(d, "10:10")), [])
        self.assertEqual(routine._read_neighborhood_social_cues_zero_write(self.root), [])
        self.assertEqual(routine._read_third_space_cues_zero_write(self.root, _iso(d, "10:10")), [])
        self.assertEqual(routine._read_acquaintance_cues_zero_write(self.root, _iso(d, "10:10")), [])

    def test_03_this_capstone_file_hygiene(self) -> None:
        raw = Path(__file__).read_bytes()
        self.assertFalse(raw.startswith(b"\xef\xbb\xbf"))
        self.assertNotIn(b"\r", raw)
        text = raw.decode("utf-8")
        for ch in text:
            self.assertNotEqual(unicodedata.category(ch), "So")


if __name__ == "__main__":
    unittest.main()
