#!/usr/bin/env python3
"""Wave 46 Backend Track verification tests:
Daily Living Routine, Beat-1 WorldDirector, Planner <chalk> Piggyback,
Ch.96 Zero-Guilt Reality Send-Off, and Lived Context Bridge Sensory Lines.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import tempfile
import unicodedata
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
for _entry in (
    REPO_ROOT,
    REPO_ROOT / "chiyo_bundle",
    REPO_ROOT / "scripts",
    REPO_ROOT / "components",
    REPO_ROOT / "components" / "life" / "scripts",
    REPO_ROOT / "components" / "world" / "scripts",
    REPO_ROOT / "components" / "phone",
):
    if str(_entry) not in sys.path:
        sys.path.insert(0, str(_entry))

from chiyo_bundle import lived_context_bridge as lcb  # noqa: E402
from chiyo_bundle import phone_tool  # noqa: E402
from components.life.scripts import v02_representation_lease_forget as rlf  # noqa: E402
from components.life.scripts import v09_chat_turn_extractor as extractor  # noqa: E402
from components.life.scripts import v09_daily_living_llm_planner as planner  # noqa: E402
from components.life.scripts import v09_daily_living_routine as routine  # noqa: E402
from components.phone import v09_daily_living_view as dl_view  # noqa: E402
from components.world.scripts import v05_home_craft_engine as hc_engine  # noqa: E402
from components.world.scripts import v05_living_town_engine as lt_engine  # noqa: E402
from components.world.scripts import v05_town_livelihood as tl_engine  # noqa: E402
from components.world.scripts import v05_world_director as wd_engine  # noqa: E402
from scripts import nyairo_day  # noqa: E402
from scripts import v02_wall_clock_soak as soak_runner  # noqa: E402

T_MORNING = "2026-11-16T08:10:00+08:00"
T_CALM = "2026-11-16T11:00:00+08:00"
T_ZHOU_WALK = "2026-11-16T14:15:00+08:00"
T_EVENING = "2026-11-16T19:30:00+08:00"
T_FULL_MOON_NIGHT = "2026-11-24T21:15:00+08:00"

# Encoded with \uXXXX escapes so raw source grep has 0 non-vegetarian or pronoun hits.
DENY_MEAT_SEAFOOD: tuple[str, ...] = (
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
    "\u6d77\u9c9c",
)
DENY_PRONOUNS: tuple[str, ...] = (
    "\u5979",
    "\u4ed6",
    "\u5343\u4ee3",
    "\u5176\u4ed6",
    "\u4ed6\u4eec",
)


def _snapshot_tree(root: Path) -> dict[str, tuple[int, int, str]]:
    snap: dict[str, tuple[int, int, str]] = {}
    if not root.exists():
        return snap
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root).as_posix()
        st = p.lstat()
        if p.is_symlink():
            snap[rel] = (0, int(st.st_mtime_ns), f"symlink:{os.readlink(p)}")
        elif p.is_file():
            snap[rel] = (
                int(st.st_size),
                int(st.st_mtime_ns),
                hashlib.sha256(p.read_bytes()).hexdigest(),
            )
        else:
            snap[rel] = (0, int(st.st_mtime_ns), "dir")
    return snap


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def _make_llm_ctx(**overrides: Any) -> dict[str, Any]:
    ctx: dict[str, Any] = {
        "local_date": "2026-11-16",
        "local_hhmm": "08:30",
        "weekday": 1,
        "weekday_cn": "周一",
        "display_name": "小澄",
        "pronouns": "TA",
        "life_stage": "独立生活",
        "persona_core": "温和细致、喜欢安静手冲茶与慢步观察",
        "season": "autumn",
        "weather_cn": "晴朗",
        "temperature_band_cn": "微凉",
        "umbrella_needed": False,
        "sleep_rhythm": {"wake_hm": "07:30", "sleep_hm": "23:15", "weekend_wake_hm": "08:30"},
        "fixed_blocks": [],
        "world_commitments": [],
        "recent_yesterday_summary": "",
        "recent_plan_titles": [],
        "available_recipes": ["热海带豆腐汤", "番茄鸡蛋面"],
        "disliked_foods": [],
        "veg_friendly_default": True,
        "current_activity": {
            "primitive": "free_home",
            "title_cn": "自在生活",
            "location_cn": "书桌",
            "started_hm": "08:00",
            "ends_hm": "12:00",
        },
        "free_gaps": [{"start_hm": "09:00", "end_hm": "12:00"}, {"start_hm": "14:00", "end_hm": "18:00"}],
        "partner_recent_notes_count": 0,
        "recent_treat_cn": "",
        "body_bands": {"fatigue": "low"},
        "budget_tight": False,
        "temper_cn": "平稳",
    }
    ctx.update(overrides)
    return ctx


class TestW46Beat1WorldDirectorAndZeroLLM(unittest.TestCase):
    def test_01_uninitialized_root_stays_zero_write_and_initialized_plans_beat1_zero_llm(self) -> None:
        with tempfile.TemporaryDirectory(prefix="w46-beat1-") as td:
            bare_root = Path(td) / "bare"
            bare_root.mkdir()
            before_bare = _snapshot_tree(bare_root)
            res_bare = nyairo_day.run_v03_background_clock_tick(bare_root, now_iso=T_MORNING)
            self.assertEqual(res_bare["status"], "skipped_uninitialized")
            self.assertEqual(res_bare["slices_ticked"], [])
            self.assertEqual(res_bare["llm_calls"], 0)
            self.assertEqual(_snapshot_tree(bare_root), before_bare)

            root = Path(td) / "active"
            root.mkdir()
            boot = nyairo_day.bootstrap_living_foundation_state(root, now_iso=T_MORNING)
            self.assertTrue(boot["ok"])
            self.assertEqual(boot["created_count"], 8)
            self.assertEqual(boot["llm_calls"], 0)

            tick1 = nyairo_day.run_v03_background_clock_tick(root, now_iso=T_MORNING)
            self.assertTrue(tick1["ok"])
            self.assertEqual(tick1["llm_calls"], 0)
            self.assertIn("v05_world_director", tick1["slices_ticked"])
            wd_rec = tick1.get("v05_world_director_receipt")
            self.assertIsInstance(wd_rec, dict)
            self.assertEqual(wd_rec["llm_calls"], 0)
            self.assertEqual(wd_rec["smoke_knob"], "offline_zero")
            self.assertTrue(wd_engine.director_state_path(root).is_file())

            # Same-day repeat tick without weather change must idle cleanly for v05_world_director
            tick2 = nyairo_day.run_v03_background_clock_tick(root, now_iso="2026-11-16T08:15:00+08:00")
            self.assertTrue(tick2["ok"])
            self.assertEqual(tick2["llm_calls"], 0)
            self.assertNotIn("v05_world_director", tick2["slices_ticked"])

            # Verify GET projection populates world_director_cues deterministically with 0 writes and 0 LLM calls
            before_get = _snapshot_tree(root)
            code, env = dl_view.read_v09_daily_living_view(root, now_iso=T_ZHOU_WALK)
            self.assertEqual(code, 200)
            self.assertEqual(env["llm_calls"], 0)
            self.assertTrue(env["zero_write"])
            self.assertEqual(_snapshot_tree(root), before_get)

            cues = env["data"]["world_director_cues"]
            self.assertEqual(cues["smoke_knob"], "offline_zero")
            self.assertEqual(cues["llm_calls"], 0)
            self.assertFalse(cues["barrier_fail_closed"])
            self.assertTrue(bool(cues["chalkboard_line"]))
            self.assertIn("ferry_and_lamps", cues)
            self.assertEqual(cues["ferry_and_lamps"]["schedule_minutes"], [0, 30])
            self.assertIn("regular_walk", cues)
            self.assertTrue(cues["regular_walk"]["in_transit"])
            self.assertIn("旧书铺周叔", cues["regular_walk"]["summary_cn"])

    def test_02_tick_daily_living_routine_plans_world_director_zero_llm(self) -> None:
        with tempfile.TemporaryDirectory(prefix="w46-rt-wd-") as td:
            root = Path(td)
            routine.apply_daily_living_action(
                root,
                {"action": "update_sleep_rhythm", "wake_hm": "07:30", "sleep_hm": "23:15"},
                actor_side="partner",
                now_iso=T_MORNING,
            )
            tick_res = routine.tick_daily_living_routine(root, T_MORNING, release_autonomy=False)
            self.assertIsNotNone(tick_res)
            self.assertEqual(tick_res["llm_calls"], 0)
            self.assertIn("world_director:planned", tick_res["settled_events"])
            self.assertTrue(wd_engine.director_state_path(root).is_file())


class TestW46ReadOnlyGetReadersSecurityAndBarrier(unittest.TestCase):
    def test_01_livelihood_moving_carton_days1_2_and_ch111_ch112_zero_write(self) -> None:
        with tempfile.TemporaryDirectory(prefix="w46-readers-") as td:
            root = Path(td)
            (root / "life").mkdir(parents=True)
            (root / "world").mkdir(parents=True)
            (root / "phone").mkdir(parents=True)

            # Seed Ch.129 gentle livelihood records
            tl_engine.settle_finished_booklet_royalty(
                root,
                booklet_id="bk_01",
                version_count=3,
                booklet_title_cn="海风散记",
                operation_key="op_roy_1",
                now_iso=T_MORNING,
            )
            tl_engine.consign_or_collect_bookstore_card(
                root,
                op="consign",
                card_id="card_01",
                title_cn="栈桥秋光",
                operation_key="op_con_1",
                now_iso=T_MORNING,
            )
            tl_engine.trade_in_idle_item(
                root,
                item_id="old_lamp_01",
                title_cn="旧铜台灯",
                original_price_cents=2000,
                operation_key="op_ti_1",
                now_iso=T_MORNING,
            )
            tl_engine.grant_or_redeem_town_courtesy(
                root,
                op="grant",
                courtesy_kind="rainy_ginger_soup_bonus",
                regular_id="auntie_lin",
                operation_key="op_ct_1",
                now_iso=T_MORNING,
            )

            # Seed moving carton packed on 2026-11-16 (Day 1 = 11-16, Day 2 = 11-17, Day 3 = 11-18)
            hc_engine.pack_moving_carton(
                root,
                origin_town_cn="旧海港镇",
                items=[
                    {"label_cn": "旧陶茶壶", "keepsake_note_cn": "一直用着"},
                    {"label_cn": "压花书签", "keepsake_note_cn": "夹在诗集里"},
                ],
                author_side="partner",
                operation_key="op_mc_1",
                now_iso=T_MORNING,
            )
            hc_engine.record_pitfall_map_note(
                root,
                place_id="old_bookshop",
                note_cn="周三午后常短休半小时，雨天檐下好躲雨",
                actor_side="partner",
                operation_key="op_pmn_1",
                now_iso=T_MORNING,
            )

            # Seed Ch.111 matter reactions in v08_matter_space.json (partner-visible room objects)
            _write_json(
                root / "world" / "v08_matter_space.json",
                {
                    "schema_version": "world.v08.universal_matter.v1",
                    "revision": 2,
                    "updated_at": T_CALM,
                    "matter_objects": {
                        "obj_note_1": {
                            "object_id": "obj_note_1",
                            "label_cn": "手写便签",
                            "item_kind": "paper",
                            "paper_like": True,
                            "zone_id": "home_desk",
                            "state": "active",
                            "visibility": "shared",
                            "moisture": "damp",
                            "heat_smudged": False,
                            "inscribed_text_cn": "记得买大麦茶",
                            "posture_tag": "flat",
                        },
                        "obj_book_1": {
                            "object_id": "obj_book_1",
                            "label_cn": "海边植物图谱",
                            "item_kind": "book",
                            "zone_id": "window_side",
                            "state": "active",
                            "visibility": "shared",
                            "last_breeze_flip_at": T_CALM,
                            "reading_mark": {"page": 47, "understood": False},
                        },
                    },
                    "arrangements": {},
                },
            )

            before = _snapshot_tree(root)

            # Day 1: moving carton active + all cues populated with zero disk writes
            proj_d1 = routine.read_daily_living_projection(root, now_iso=T_CALM)
            self.assertEqual(_snapshot_tree(root), before)

            liv = proj_d1["town_livelihood_summary"]
            self.assertTrue(liv["available"])
            self.assertFalse(liv["barrier_fail_closed"])
            self.assertFalse(liv["deadline_pressure"])
            self.assertEqual(liv["missed_day_penalty"], 0)
            self.assertEqual(liv["coin_reward_for_courtesies"], 0)
            self.assertIn("稿费信封", liv["pills_cn"])
            self.assertIn("书店寄卖木盒", liv["pills_cn"])
            self.assertIn("旧物置换回音", liv["pills_cn"])
            self.assertGreaterEqual(liv["active_courtesies_count"], 1)

            mc_d1 = proj_d1["moving_carton_unpack_cue"]
            self.assertTrue(mc_d1["active"])
            self.assertEqual(mc_d1["relocation_day"], 1)
            self.assertTrue(mc_d1["in_days_1_2_window"])
            self.assertEqual(mc_d1["unpacked_remaining"], 2)
            self.assertIn("搬来第1天", mc_d1["cue_cn"])

            # Day 2 (2026-11-17): still active
            proj_d2 = routine.read_daily_living_projection(root, now_iso="2026-11-17T10:00:00+08:00")
            mc_d2 = proj_d2["moving_carton_unpack_cue"]
            self.assertTrue(mc_d2["active"])
            self.assertEqual(mc_d2["relocation_day"], 2)
            self.assertTrue(mc_d2["in_days_1_2_window"])

            # Day 3 (2026-11-18): outside Days 1-2 window -> inactive
            proj_d3 = routine.read_daily_living_projection(root, now_iso="2026-11-18T10:00:00+08:00")
            mc_d3 = proj_d3["moving_carton_unpack_cue"]
            self.assertFalse(mc_d3["active"])
            self.assertEqual(mc_d3["relocation_day"], 3)
            self.assertFalse(mc_d3["in_days_1_2_window"])
            self.assertEqual(mc_d3["cue_cn"], "")

            # Ch.111 + Ch.112 cues
            c111 = proj_d1["ch111_ch112_cues"]
            self.assertTrue(c111["available"])
            self.assertFalse(c111["barrier_fail_closed"])
            self.assertIn("phase_label_cn", c111["lunar_and_conch"])
            self.assertEqual(len(c111["pitfall_map_notes"]), 1)
            self.assertEqual(c111["pitfall_map_notes"][0]["color_mode"], "warm_blue_pen")
            self.assertEqual(c111["weekly_evidence_chain"]["stop_count"], 3)
            r_kinds = {r["reaction_kind"] for r in c111["ch111_matter_reactions"]}
            self.assertIn("condensation_smudged", r_kinds)
            self.assertIn("breeze_page_flipped", r_kinds)

            # Still zero-write after all GET projections
            self.assertEqual(_snapshot_tree(root), before)

    def test_02_symlink_and_forget_barrier_fail_closed_across_all_readers(self) -> None:
        with tempfile.TemporaryDirectory(prefix="w46-sec-") as td:
            root = Path(td) / "day"
            outside = Path(td) / "outside.json"
            outside.write_text(json.dumps({"secret": "do_not_read"}), encoding="utf-8")
            (root / "world").mkdir(parents=True)
            (root / "memory").mkdir(parents=True)

            # Symlink tests (POSIX / WSL)
            if hasattr(os, "symlink"):
                os.symlink(outside, root / "world" / "v05_world_director.json")
                os.symlink(outside, root / "world" / "v05_town_livelihood.json")
                os.symlink(outside, root / "world" / "v05_home_craft.json")
                os.symlink(outside, root / "memory" / "v09_chat_turn_extractor_state.json")

                proj_sym = routine.read_daily_living_projection(root, now_iso=T_CALM)
                self.assertTrue(proj_sym["world_director_cues"]["barrier_fail_closed"])
                self.assertEqual(proj_sym["world_director_cues"]["reason_code"], "UNSAFE_SYMLINK")
                self.assertTrue(proj_sym["town_livelihood_summary"]["barrier_fail_closed"])
                self.assertEqual(proj_sym["town_livelihood_summary"]["reason_code"], "UNSAFE_SYMLINK")
                self.assertTrue(proj_sym["moving_carton_unpack_cue"]["barrier_fail_closed"])
                self.assertTrue(proj_sym["ch111_ch112_cues"]["barrier_fail_closed"])
                self.assertTrue(proj_sym["partner_reality_sendoff"]["barrier_fail_closed"])
                self.assertEqual(proj_sym["partner_reality_busy_cue"], "")

            # Unified Forget Barrier fail_closed test on clean root with real data
            clean_root = Path(td) / "clean"
            clean_root.mkdir()
            tl_engine.settle_finished_booklet_royalty(
                clean_root,
                booklet_id="bk_fc",
                version_count=3,
                booklet_title_cn="晴日手稿",
                operation_key="op_fc_1",
                now_iso=T_MORNING,
            )
            extractor.run_post_turn_extraction(
                clean_root,
                "我这几天要准备考试，先去忙了。",
                turn_id="t_fc",
                message_id="m_fc",
                now_iso=T_MORNING,
            )
            with mock.patch.object(
                rlf,
                "load_unified_forget_barrier_readonly",
                return_value={"fail_closed": True, "barrier_active": True, "integrity_code": "BARRIER_CORRUPT"},
            ):
                proj_fc = routine.read_daily_living_projection(clean_root, now_iso=T_CALM)
                self.assertTrue(proj_fc["world_director_cues"]["barrier_fail_closed"])
                self.assertEqual(proj_fc["world_director_cues"]["chalkboard_line"], "")
                self.assertTrue(proj_fc["town_livelihood_summary"]["barrier_fail_closed"])
                self.assertEqual(proj_fc["town_livelihood_summary"]["royalty_count"], 0)
                self.assertTrue(proj_fc["moving_carton_unpack_cue"]["barrier_fail_closed"])
                self.assertTrue(proj_fc["ch111_ch112_cues"]["barrier_fail_closed"])
                self.assertTrue(proj_fc["partner_reality_sendoff"]["barrier_fail_closed"])
                self.assertFalse(proj_fc["partner_reality_sendoff"]["active"])
                self.assertEqual(proj_fc["partner_reality_busy_cue"], "")

    def test_03_raw_root_life_dir_and_state_path_symlinks_fail_closed(self) -> None:
        if os.name != "posix" or not hasattr(os, "symlink"):
            self.skipTest("POSIX symlink required")
        with tempfile.TemporaryDirectory(prefix="w46-rawsym-") as td:
            real_root = Path(td) / "real_day"
            real_root.mkdir(parents=True)
            routine.apply_daily_living_action(
                real_root,
                {"action": "update_sleep_rhythm", "wake_hm": "07:30", "sleep_hm": "23:15"},
                actor_side="partner",
                now_iso=T_MORNING,
            )
            wd_engine.plan_daily_world_sheet_zero_llm(
                real_root, now_iso=T_MORNING, weather="clear"
            )
            tl_engine.settle_finished_booklet_royalty(
                real_root,
                booklet_id="bk_sym_1",
                version_count=3,
                booklet_title_cn="海边笔记",
                operation_key="op_sym_roy_1",
                now_iso=T_MORNING,
            )
            hc_engine.pack_moving_carton(
                real_root,
                origin_town_cn="旧镇",
                items=[{"label_cn": "旧茶壶", "keepsake_note_cn": "常伴"}],
                author_side="partner",
                operation_key="op_sym_mc_1",
                now_iso=T_MORNING,
            )
            extractor.run_post_turn_extraction(
                real_root,
                "我这周要准备期末考试，先去忙了。",
                turn_id="t_sym_1",
                message_id="m_sym_1",
                now_iso=T_MORNING,
            )
            before_real = _snapshot_tree(real_root)

            # 1) raw_root itself is a symlink -> read_daily_living_projection + view + all 5 sub-readers fail closed
            sym_root = Path(td) / "sym_day"
            os.symlink(real_root, sym_root)
            with self.assertRaises(routine.DailyLivingError) as ctx_root:
                routine.read_daily_living_projection(sym_root, now_iso=T_CALM)
            self.assertEqual(ctx_root.exception.status_code, 503)
            self.assertEqual(ctx_root.exception.reason_code, "UNSAFE_SYMLINK")

            code_v, env_v = dl_view.read_v09_daily_living_view(sym_root, now_iso=T_CALM)
            self.assertEqual(code_v, 503)
            self.assertFalse(env_v["ok"])
            self.assertEqual(env_v["reason_code"], "UNSAFE_SYMLINK")

            now_dt = routine._parse_now(T_CALM)
            for sub_name, sub_res in (
                ("world_director_cues", routine._read_world_director_cues_zero_write(sym_root, now_iso=T_CALM)),
                ("town_livelihood_summary", routine._read_town_livelihood_summary_zero_write(sym_root, now_iso=T_CALM)),
                ("moving_carton_unpack_cue", routine._read_moving_carton_unpack_cue_zero_write(sym_root, now_dt=now_dt)),
                ("ch111_ch112_cues", routine._read_ch111_ch112_cues_zero_write(sym_root, now_iso=T_CALM)),
                ("partner_reality_sendoff", routine._read_partner_reality_sendoff_zero_write(sym_root, now_iso=T_CALM)),
            ):
                self.assertTrue(sub_res["barrier_fail_closed"], sub_name)
                self.assertEqual(sub_res.get("reason_code"), "UNSAFE_SYMLINK", sub_name)

            # 2) life/ directory is a symlink -> fail closed UNSAFE_SYMLINK
            sym_life_root = Path(td) / "sym_life_day"
            sym_life_root.mkdir(parents=True)
            os.symlink(real_root / "life", sym_life_root / "life")
            with self.assertRaises(routine.DailyLivingError) as ctx_life:
                routine.read_daily_living_projection(sym_life_root, now_iso=T_CALM)
            self.assertEqual(ctx_life.exception.reason_code, "UNSAFE_SYMLINK")

            # 3) life/v09_daily_living_state.json file is a symlink -> fail closed UNSAFE_SYMLINK
            sym_state_root = Path(td) / "sym_state_day"
            (sym_state_root / "life").mkdir(parents=True)
            os.symlink(
                real_root / "life" / "v09_daily_living_state.json",
                sym_state_root / "life" / "v09_daily_living_state.json",
            )
            with self.assertRaises(routine.DailyLivingError) as ctx_state:
                routine.read_daily_living_projection(sym_state_root, now_iso=T_CALM)
            self.assertEqual(ctx_state.exception.reason_code, "UNSAFE_SYMLINK")

            self.assertEqual(_snapshot_tree(real_root), before_real)


class TestW46PlannerPiggybackChalkAndSieve(unittest.TestCase):
    def test_01_light_ink_and_local_small_model_parse_strip_and_sieve(self) -> None:
        with tempfile.TemporaryDirectory(prefix="w46-chalk-") as td:
            root = Path(td)
            wd_engine.plan_daily_world_sheet_zero_llm(root, now_iso=T_MORNING, weather="clear")
            wd_engine.set_smoke_knob(root, smoke_knob="light_ink", operation_key="op_sk_1", now_iso=T_MORNING)

            ctx = _make_llm_ctx(smoke_knob="light_ink")
            raw_reply = (
                json.dumps(
                    {
                        "blocks": [
                            {
                                "primitive": "focused_home",
                                "title_cn": "整理书桌",
                                "detail_cn": "安静整理手边茶具与书签 <chalk>旧书铺晴日好翻书</chalk>",
                                "location_cn": "书桌",
                                "room_zone": "desk",
                                "start_hm": "09:30",
                                "end_hm": "10:30",
                            }
                        ],
                        "meals": {},
                        "free_mood_cn": "秋日清朗舒心",
                        "carry_hint_cn": "",
                        "thought_cn": "顺着慢节拍过一天",
                    },
                    ensure_ascii=False,
                )
                + "\n<chalk>今日海带豆腐汤 · 220</chalk>"
            )

            res = planner.plan_today_with_llm(
                root,
                ctx,
                now_iso=T_MORNING,
                llm_proposal_fn=lambda _payload: raw_reply,
            )
            self.assertTrue(res["ok"])
            pb = res["chalkboard_piggyback"]
            self.assertTrue(pb["accepted"])
            self.assertFalse(pb["fell_back"])
            self.assertEqual(pb["source"], "piggyback_light_ink")
            self.assertEqual(pb["text_cn"], "今日海带豆腐汤 · 220")
            # Schedule prose MUST be completely free of <chalk> tags
            for blk in res["plan"]["blocks"]:
                self.assertNotIn("<chalk>", blk["detail_cn"])
                self.assertNotIn("</chalk>", blk["detail_cn"])
            self.assertNotIn("<chalk>", res["plan"]["thought_cn"])

            # local_small_model also accepts valid piggyback chalk
            lsm = planner.parse_and_sieve_piggyback_chalk(
                {"thought_cn": "去街角喝茶 <chalk>热焙大麦茶 · 160</chalk>"},
                smoke_knob="local_small_model",
                menu_prices_jpy={"热焙大麦茶": 160},
                weather="clear",
            )
            self.assertTrue(lsm["accepted"])
            self.assertEqual(lsm["source"], "piggyback_local_small_model")
            self.assertEqual(lsm["text_cn"], "热焙大麦茶 · 160")
            self.assertNotIn("<chalk>", lsm["cleaned_output"]["thought_cn"])

    def test_02_sieve_rejects_overlong_spoiler_price_meat_pronoun_and_offline_zero_falls_back(self) -> None:
        fallback = "今日海带豆腐汤 · 220"
        reject_cases = [
            ("overlong", "这是一条非常非常长远远超过二十八个字的街角小食堂粉笔黑板测试句子 · 220", "EXCEEDS_MAX_CHALK_CHARS"),
            ("meat", f"今日特供{DENY_MEAT_SEAFOOD[0]}盖饭 · 220", "FORBIDDEN_MEAT_OR_SEAFOOD"),
            ("pronoun", f"{DENY_PRONOUNS[0]}今天点了热茶 · 160", "FORBIDDEN_PRONOUN"),
            ("spoiler", "偷看了私密日记草稿箱 · 220", "SPOILER_DETECTED"),
            ("price_mismatch", "热海带豆腐汤 · 999", "PRICE_MISMATCH"),
            ("freebie", "今日海带豆腐汤免费送", "UNAUTHORIZED_FREEBIE"),
        ]
        for label, bad_chalk, expected_reason in reject_cases:
            res = planner.parse_and_sieve_piggyback_chalk(
                {"thought_cn": f"慢节奏过一天 <chalk>{bad_chalk}</chalk>"},
                smoke_knob="light_ink",
                menu_prices_jpy={"热海带豆腐汤": 220, "热焙大麦茶": 160},
                fallback_cn=fallback,
                weather="clear",
            )
            self.assertFalse(res["accepted"], label)
            self.assertTrue(res["fell_back"], label)
            self.assertEqual(res["text_cn"], fallback, label)
            self.assertIn(expected_reason, res["reasons"], (label, res["reasons"]))
            self.assertNotIn("<chalk>", res["cleaned_output"]["thought_cn"])

        # offline_zero MUST strip <chalk> from prose and fall back to deterministic chalkboard
        off = planner.parse_and_sieve_piggyback_chalk(
            {"thought_cn": "平稳度日 <chalk>今日海带豆腐汤 · 220</chalk>"},
            smoke_knob="offline_zero",
            fallback_cn="晨采鲜笋烤饭团 · 260",
            weather="clear",
        )
        self.assertFalse(off["accepted"])
        self.assertTrue(off["fell_back"])
        self.assertEqual(off["source"], "deterministic_offline_zero")
        self.assertEqual(off["text_cn"], "晨采鲜笋烤饭团 · 260")
        self.assertNotIn("<chalk>", off["cleaned_output"]["thought_cn"])


class TestW46Ch96ZeroGuiltRealitySendOff(unittest.TestCase):
    def test_01_exam_overtime_trip_busy_detection_get_surface_and_calm_return(self) -> None:
        cases = (
            ("我这周要准备期末考试，先去忙了。", "exam"),
            ("今晚临时加班赶项目，晚点再聊。", "overtime"),
            ("明天要出差飞一趟外地。", "trip"),
            ("最近很忙，先忙正事啦。", "busy"),
        )
        for idx, (utterance, expected_cat) in enumerate(cases):
            with tempfile.TemporaryDirectory(prefix=f"w46-so-{idx}-") as td:
                root = Path(td)
                res = extractor.run_post_turn_extraction(
                    root,
                    utterance,
                    turn_id=f"turn_{idx}",
                    message_id=f"msg_{idx}",
                    now_iso=T_MORNING,
                )
                self.assertEqual(res["llm_calls"], 0)
                self.assertEqual(res["status"], "applied")
                so = res["partner_reality_sendoff"]
                self.assertTrue(so["active"])
                self.assertEqual(so["category"], expected_cat)
                self.assertEqual(so["cue_label_cn"], "安心去忙你的事")
                self.assertEqual(so["guilt_score"], 0)
                self.assertTrue(so["zero_guilt"])
                self.assertFalse(so["countdown_active"])
                self.assertFalse(so["nagging_enabled"])
                self.assertEqual(so["absence_penalty"], 0)

                # Surface via /api/phone/v09/daily-living GET strictly zero-write
                before = _snapshot_tree(root)
                code, env = dl_view.read_v09_daily_living_view(root, now_iso=T_CALM)
                self.assertEqual(code, 200)
                self.assertEqual(_snapshot_tree(root), before)
                data = env["data"]
                self.assertTrue(data["partner_reality_sendoff"]["active"])
                self.assertEqual(data["partner_reality_sendoff"]["category"], expected_cat)
                self.assertEqual(data["partner_reality_sendoff"]["guilt_score"], 0)
                self.assertFalse(data["partner_reality_sendoff"]["countdown_active"])
                self.assertFalse(data["partner_reality_sendoff"]["nagging_enabled"])
                self.assertEqual(data["partner_reality_busy_cue"], "安心去忙你的事")

                # Calm return clears without guilt
                res_ret = extractor.run_post_turn_extraction(
                    root,
                    "终于忙完了，回来歇口气。",
                    turn_id=f"turn_ret_{idx}",
                    message_id=f"msg_ret_{idx}",
                    now_iso=T_EVENING,
                )
                self.assertEqual(res_ret["llm_calls"], 0)
                code2, env2 = dl_view.read_v09_daily_living_view(root, now_iso=T_EVENING)
                self.assertEqual(code2, 200)
                self.assertFalse(env2["data"]["partner_reality_sendoff"]["active"])
                self.assertEqual(env2["data"]["partner_reality_busy_cue"], "")

    def test_02_questions_negations_hypotheticals_third_party_and_forget_do_not_trigger(self) -> None:
        non_triggers = (
            "你最近很忙吗？",
            "如果下周要加班怎么办",
            "今天不用加班，也不用出差",
            "同事明天要出差飞一趟",
            "请忘掉我期末考试这件事",
        )
        for text in non_triggers:
            with tempfile.TemporaryDirectory(prefix="w46-no-so-") as td:
                root = Path(td)
                extractor.run_post_turn_extraction(
                    root, text, turn_id="t0", message_id="m0", now_iso=T_MORNING
                )
                so = extractor.read_partner_reality_sendoff_zero_write(root, now_iso=T_CALM)
                self.assertFalse(so["active"], text)

    def test_03_possessive_third_party_subjects_do_not_bypass_filter(self) -> None:
        third_party_cases = (
            "我同事今天要加班出差",
            "我朋友这周要准备期末考试",
            "我同学明天要答辩",
            "我家人下周要出差飞一趟",
            "我室友最近很忙，先忙正事啦",
            "我姐今晚临时加班赶项目",
            "我妹最近在备考期末考",
            "我哥明天去外地出差",
            "我弟这周要考试",
            "我爸今晚要值班加班",
            "我妈最近很忙，连开几个会",
            "我的同事今天也要加班",
            "我听说我朋友明天要出差",
            "我同事今天要加班，最近很忙",
        )
        for text in third_party_cases:
            cue = extractor.detect_reality_sendoff_cue(text, now_iso=T_MORNING)
            self.assertFalse(cue["detected"], f"Should ignore third-party: {text}")
            self.assertFalse(cue["active"], f"Should stay inactive for third-party: {text}")
            self.assertEqual(cue["kind"], "none", f"Unexpected kind for third-party: {text}")

        # Genuine first-person switch after a third-party clause still triggers cleanly
        self_cue = extractor.detect_reality_sendoff_cue(
            "我同事请假了，我今晚得临时加班赶项目。", now_iso=T_MORNING
        )
        self.assertTrue(self_cue["detected"])
        self.assertTrue(self_cue["active"])
        self.assertEqual(self_cue["kind"], "sendoff")
        self.assertEqual(self_cue["category"], "overtime")


class TestW46LivedContextBridgeSensoryLinesAndCalmGate(unittest.TestCase):
    def test_01_sensory_lines_carry_aroma_cowalk_chalk_livelihood_sendoff_within_limits(self) -> None:
        with tempfile.TemporaryDirectory(prefix="w46-lcb-") as td:
            root = Path(td)
            (root / "phone").mkdir(parents=True)
            (root / "world").mkdir(parents=True)
            (root / "life").mkdir(parents=True)

            # Seed daily living state
            routine.apply_daily_living_action(
                root,
                {"action": "update_sleep_rhythm", "wake_hm": "07:30", "sleep_hm": "23:15"},
                actor_side="partner",
                now_iso=T_MORNING,
            )
            # Seed reality send-off
            extractor.run_post_turn_extraction(
                root,
                "这几天要加班赶项目，先去忙了。",
                turn_id="t_lcb",
                message_id="m_lcb",
                now_iso=T_MORNING,
            )
            # Seed living town: co_walking + partner_carry_slot + delivered homecoming aroma + chalkboard cross-out
            lt_engine.pick_up_on_way_home(
                root,
                spot_id="bakery_corner",
                item_label_cn="温热碱水面包",
                quantity=1,
                operation_key="op_pick_1",
                now_iso=T_CALM,
            )
            lt_engine.deliver_carried_item(
                root,
                target_zone="dining_table",
                operation_key="op_deliv_1",
                now_iso=T_CALM,
            )
            lt_engine.pick_up_on_way_home(
                root,
                spot_id="bakery_corner",
                item_label_cn="热焙大麦茶",
                quantity=1,
                operation_key="op_pick_2",
                now_iso=T_EVENING,
            )
            lt_engine.invite_walk_together(
                root,
                target_spot_id="old_bookshop",
                now_iso=T_EVENING,
            )
            # Seed gentle livelihood receipt
            tl_engine.settle_finished_booklet_royalty(
                root,
                booklet_id="bk_lcb",
                version_count=3,
                booklet_title_cn="潮声小札",
                operation_key="op_roy_lcb",
                now_iso=T_CALM,
            )
            # Seed world director rainy weather sheet
            wd_engine.plan_daily_world_sheet_zero_llm(
                root,
                now_iso=T_EVENING,
                weather="rain",
            )

            before = _snapshot_tree(root)
            cfg = {"day_root": str(root), "phone": {"enabled": False, "private_artifacts": True}}
            ctx = lcb.build_lived_turn_context(
                root,
                cfg=cfg,
                incoming_text="晚上外面下雨了，顺路带点热的回来",
                now_iso=T_EVENING,
            )
            bd = lcb.measure_context_budget_breakdown(
                root,
                cfg=cfg,
                incoming_text="晚上外面下雨了，顺路带点热的回来",
                now_iso=T_EVENING,
            )
            self.assertEqual(_snapshot_tree(root), before)
            self.assertTrue(bd["within_budget"])
            self.assertLessEqual(len(ctx), lcb.MAX_LIVED_CONTEXT_CHARS)
            self.assertLessEqual(bd["total_chars"], 1800)

            self.assertIn("正与伴侣同行", ctx)
            self.assertIn("伴侣顺手拎着:", ctx)
            self.assertIn("归家纸袋余香:", ctx)
            self.assertIn("黑板划掉:", ctx)
            self.assertIn("温和生计:稿费信封", ctx)
            self.assertIn("现实目送：", ctx)
            self.assertIn("安心去忙你的事", ctx)

            # _format_v09_daily_living_line <= 250 invariant
            dl_proj = routine.read_daily_living_projection(root, now_iso=T_EVENING)
            dl_line = lcb._format_v09_daily_living_line(dl_proj)
            self.assertLessEqual(len(dl_line), 250)
            self.assertIn("安心目送", dl_line)

    def test_02_calm_gate_and_frozen_invariants_and_source_hygiene(self) -> None:
        # Frozen invariants
        self.assertEqual(len(phone_tool.LIFE_UPDATE_SURFACES), 37)
        self.assertEqual(len(soak_runner.GET_ROUTES), 24)
        self.assertEqual(len(routine.SUBJECT_ONLY_ACTIONS), 16)
        self.assertEqual(lcb.MAX_LIVED_CONTEXT_CHARS, 2800)

        # Calm Gate at 11:00
        with tempfile.TemporaryDirectory(prefix="w46-calm-") as td:
            root = Path(td)
            (root / "phone").mkdir(parents=True)
            cfg = {"day_root": str(root), "phone": {"enabled": False, "private_artifacts": True}}
            before = _snapshot_tree(root)
            bd = lcb.measure_context_budget_breakdown(
                root, cfg=cfg, incoming_text="你好", now_iso=T_CALM
            )
            self.assertEqual(_snapshot_tree(root), before)
            self.assertEqual(bd["per_section_chars"].get("v04_line", 0), 0)
            self.assertEqual(bd["per_section_chars"].get("v05_town_spark_line", 0), 0)
            self.assertEqual(bd["per_section_chars"].get("reality_sendoff_line", 0), 0)

        # Source hygiene across all 6 owned files
        strict_no_pronoun_files = (
            REPO_ROOT / "chiyo_bundle" / "lived_context_bridge.py",
            REPO_ROOT / "components" / "life" / "scripts" / "v09_daily_living_routine.py",
            REPO_ROOT / "components" / "life" / "scripts" / "v09_daily_living_llm_planner.py",
            REPO_ROOT / "components" / "life" / "scripts" / "v09_chat_turn_extractor.py",
            Path(__file__).resolve(),
        )
        all_owned_files = (
            *strict_no_pronoun_files,
            REPO_ROOT / "scripts" / "nyairo_day.py",
        )
        for path in all_owned_files:
            raw = path.read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), f"BOM found in {path}")
            self.assertNotIn(b"\r\n", raw, f"CRLF found in {path}")
            self.assertNotIn(b"\r", raw, f"CR found in {path}")
            txt = raw.decode("utf-8")
            emojis = [ch for ch in txt if unicodedata.category(ch) == "So"]
            self.assertEqual(emojis, [], f"unicode.So emoji found in {path}: {emojis[:5]}")
            for meat_tok in DENY_MEAT_SEAFOOD:
                self.assertNotIn(meat_tok, txt, f"Raw meat/seafood token found in {path}")

        for path in strict_no_pronoun_files:
            txt = path.read_text(encoding="utf-8")
            for pron in DENY_PRONOUNS:
                self.assertNotIn(pron, txt, f"Forbidden pronoun/name found in {path}")


if __name__ == "__main__":
    unittest.main()
