#!/usr/bin/env python3
"""Wave 29 tests: live external LLM status zero-write (no mocks), creative LLM
director context & prompt unlock, Day 1-3 multi-day recall continuity in
RecallProjection & lived_context_bridge (even after Day 2 morning settles),
tombstone / V-C seal / Forget Barrier fail-closed purge, and <= 2800 char cap.

Zero network / zero paid LLM calls (``llm_calls == 0`` on live transport).
Pure LF, UTF-8 without BOM, zero ``unicode.So`` symbols, zero gendered pronouns.
"""
from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unicodedata
import unittest
from unittest import mock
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

from chiyo_bundle import lived_context_bridge as lcb  # noqa: E402
from components.life.scripts import life_request_budget as lrb  # noqa: E402
from components.life.scripts import lived_memory_sink as sink  # noqa: E402
from components.life.scripts import v02_recall_projection as recall_proj  # noqa: E402
from components.life.scripts import v09_daily_living_llm_planner as planner  # noqa: E402
from components.life.scripts import v09_daily_living_routine as routine  # noqa: E402
from components.phone import v09_daily_living_view as dl_view  # noqa: E402
from components.world.scripts import instance_paths  # noqa: E402
from components.world.scripts import world_content_llm_adapter as adapter  # noqa: E402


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


class Test01LiveExternalLLMStatusZeroWriteNoMocks(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="v09-w29-llmstat-")
        self.base = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_01_live_status_unconfigured_rc1_profile_and_env_without_mocks(self) -> None:
        empty_rc1 = self.base / "empty_rc1"
        empty_hermes = self.base / "empty_hermes"
        day_root = self.base / "day_root"
        day_root.mkdir(parents=True, exist_ok=True)

        # 1) Unconfigured paths: zero-write, configured == False
        unconf_env = {
            "NYAIRO_RC1_PROFILE": str(empty_rc1),
            "HERMES_HOME": str(empty_hermes),
        }
        before_unconf = _snap(self.base)
        st_unconf = planner.get_llm_config_status_zero_write(unconf_env)
        st_alias = adapter.get_external_llm_status_zero_write(unconf_env)
        self.assertEqual(_snap(self.base), before_unconf)
        self.assertFalse(st_unconf["configured"])
        self.assertEqual(st_unconf["source"], "none")
        self.assertEqual(st_unconf, st_alias)
        self.assertEqual(set(st_unconf.keys()), set(adapter.SAFE_STATUS_KEYS))

        # 2) Real NYAIRO_RC1_PROFILE config.yaml + .env on disk (zero mocks!)
        rc1_dir = self.base / "real_rc1_profile"
        rc1_dir.mkdir(parents=True, exist_ok=True)
        secret_val = "sk-live-secret-wave29-token-9876543210"
        (rc1_dir / ".env").write_text(
            f"CUSTOM_LLM_SECRET={secret_val}\n",
            encoding="utf-8",
        )
        (rc1_dir / "config.yaml").write_text(
            "model:\n"
            "  provider: custom\n"
            "  default: workbuddy-wg/cn:deepseek-v4.1-flash\n"
            "  base_url: http://127.0.0.1:3425/v1\n"
            "  api_key: ${CUSTOM_LLM_SECRET}\n",
            encoding="utf-8",
        )
        rc1_env = {
            "NYAIRO_RC1_PROFILE": str(rc1_dir),
            "HERMES_HOME": str(empty_hermes),
        }
        before_rc1 = _snap(self.base)
        st_rc1 = planner.get_llm_config_status_zero_write(rc1_env)
        st_rc1_adapter = adapter.get_external_llm_status_zero_write(rc1_env)
        g_code, g_body = dl_view.read_v09_daily_living_view(
            day_root, now_iso="2026-11-23T09:00:00+08:00"
        )
        self.assertEqual(_snap(self.base), before_rc1)
        self.assertEqual(g_code, 200)
        self.assertEqual(g_body["llm_calls"], 0)

        self.assertTrue(st_rc1["configured"])
        self.assertEqual(st_rc1["provider"], "custom")
        self.assertEqual(st_rc1["model_name"], "workbuddy-wg/cn:deepseek-v4.1-flash")
        self.assertEqual(st_rc1["endpoint_host"], "127.0.0.1:3425")
        self.assertTrue(st_rc1["api_key_present"])
        self.assertEqual(st_rc1["source"], "rc1_profile")
        self.assertEqual(st_rc1, st_rc1_adapter)
        self.assertEqual(set(st_rc1.keys()), set(adapter.SAFE_STATUS_KEYS))
        serialized_rc1 = json.dumps(st_rc1, ensure_ascii=False)
        self.assertNotIn(secret_val, serialized_rc1)
        self.assertNotIn("api_key\":", serialized_rc1)

        # 3) Explicit NYA02_MODEL_* environment override (zero-write, zero leaked secrets)
        env_secret = "wb-explicit-secret-key-555666777"
        explicit_env = {
            "NYA02_MODEL_PROVIDER": "openai-compatible",
            "NYA02_MODEL_NAME": "qwen-plus-latest",
            "NYA02_MODEL_BASE_URL": "https://user:pass@llm.example.org:8443/v1",
            "NYA02_MODEL_API_KEY": env_secret,
            "NYAIRO_RC1_PROFILE": str(rc1_dir),
            "HERMES_HOME": str(empty_hermes),
        }
        before_exp = _snap(self.base)
        st_exp = planner.get_llm_config_status_zero_write(explicit_env)
        self.assertEqual(_snap(self.base), before_exp)
        self.assertTrue(st_exp["configured"])
        self.assertEqual(st_exp["source"], "env")
        self.assertEqual(st_exp["model_name"], "qwen-plus-latest")
        self.assertEqual(st_exp["endpoint_host"], "llm.example.org:8443")
        serialized_exp = json.dumps(st_exp, ensure_ascii=False)
        self.assertNotIn(env_secret, serialized_exp)
        self.assertNotIn("user:pass", serialized_exp)

        # 4) Default ambient call (covers real /root/.nyairo-rc1 in WSL when present)
        st_default = planner.get_llm_config_status_zero_write()
        self.assertIn("configured", st_default)
        self.assertNotIn("api_key", st_default)


class Test02CreativeLLMDirectorUnlock(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="v09-w29-dir-")
        self.root = Path(self._tmp.name)
        (self.root / "life").mkdir(parents=True, exist_ok=True)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_01_new_safe_context_keys_prompt_cues_and_strict_anti_spoil(self) -> None:
        for required_key in (
            "recent_multiday_recalls",
            "partner_schedule_notes",
            "persona_conversation_cn",
        ):
            self.assertIn(required_key, planner.SAFE_DAILY_LIVING_LLM_CONTEXT_KEYS)

        for prompt_const in (planner.SYSTEM_PROMPT_CN, planner.REPLAN_SYSTEM_PROMPT_CN):
            self.assertIn("TIRESOME", prompt_const)
            self.assertIn("recent_multiday_recalls", prompt_const)
            self.assertIn("active_prop_affordances", prompt_const)
            self.assertIn("USE_PROP", prompt_const)
            self.assertIn("prop_ref", prompt_const)
            self.assertIn("partner_schedule_notes", prompt_const)
            self.assertIn("persona_conversation_cn", prompt_const)

        rich_ctx: dict[str, Any] = {
            "local_date": "2026-11-25",
            "local_hhmm": "13:10",
            "weekday": 3,
            "weekday_cn": "周三",
            "display_name": "林栖",
            "pronouns": "TA",
            "life_stage": "adult_independent",
            "persona_core": "慢热细致、喜欢打理木作与植物",
            "persona_conversation_cn": "说话平实温和，累的时候喜欢安静泡茶不爱客套",
            "fixed_blocks": [
                {
                    "title_cn": "长途报账核对",
                    "start_hm": "09:30",
                    "end_hm": "12:00",
                    "primitive": "engaged_away",
                    "feeling": "TIRESOME",
                },
                {
                    "title_cn": "木器打磨练习",
                    "start_hm": "16:00",
                    "end_hm": "17:00",
                    "primitive": "focused_home",
                    "feeling": "LIKES",
                },
            ],
            "recent_multiday_recalls": [
                "11-24 在厨房煮南瓜浓汤",
                "11-23 在旧书店整理画册",
            ],
            "partner_schedule_notes": [
                "明天降温记得把阳台薄荷搬进屋",
                "下午累了先歇会儿别硬撑",
            ],
            "active_prop_affordances": [
                {"prop_ref": "neighborhood:plant", "label_cn": "门廊盆栽偏干待浇水"},
                {"prop_ref": "craft:work", "label_cn": "工作台未完杯垫"},
            ],
            "free_gaps": [
                {"start_hm": "13:20", "end_hm": "15:40"},
                {"start_hm": "17:10", "end_hm": "18:30"},
            ],
            "veg_friendly_default": True,
        }

        clean_ctx = planner.anti_spoil_check_daily_context(rich_ctx)
        sys_p, usr_p = planner._build_plan_prompts(clean_ctx)
        self.assertIn("TIRESOME", sys_p)
        self.assertIn("LIKES", sys_p)
        self.assertIn("长途报账核对(TIRESOME)", usr_p)
        self.assertIn("木器打磨练习(LIKES)", usr_p)
        self.assertIn("neighborhood:plant", usr_p)
        self.assertIn("明天降温记得把阳台薄荷搬进屋", usr_p)
        self.assertIn("说话平实温和", usr_p)

        captured: list[dict[str, Any]] = []

        def _director_stub(payload: dict[str, Any]) -> dict[str, Any]:
            captured.append(payload)
            return {
                "blocks": [
                    {
                        "primitive": "free_home",
                        "title_cn": "歇口气顺手给门廊盆栽浇水",
                        "detail_cn": "上午跑报账有点累，先缓神再给盆栽浇透水",
                        "location_cn": "门廊窗边",
                        "room_zone": "window",
                        "start_hm": "13:30",
                        "end_hm": "14:15",
                        "effect": {
                            "verb": "USE_PROP",
                            "prop_ref": "neighborhood:plant",
                            "target_cn": "门廊盆栽",
                        },
                    },
                    {
                        "primitive": "focused_home",
                        "title_cn": "顺着木器兴致收尾杯垫边角",
                        "detail_cn": "趁手感正好把杯垫磨顺",
                        "location_cn": "书桌",
                        "room_zone": "desk",
                        "start_hm": "17:15",
                        "end_hm": "18:00",
                        "effect": {
                            "verb": "USE_PROP",
                            "prop_ref": "craft:work",
                            "target_cn": "木杯垫",
                        },
                    },
                ],
                "meals": {
                    "dinner": {"dish_cn": "板栗白菜豆腐煲", "flavor_note_cn": "温润清甜"}
                },
                "free_mood_cn": "上午忙完账目松口气，下午慢悠悠照看花草",
                "carry_hint_cn": "",
                "thought_cn": "先把门廊发干的盆栽浇了，傍晚顺手磨磨木杯垫",
            }

        res = planner.plan_today_with_llm(
            self.root,
            rich_ctx,
            now_iso="2026-11-25T13:10:00+08:00",
            llm_proposal_fn=_director_stub,
        )
        self.assertTrue(res["ok"])
        self.assertEqual(res["llm_calls"], 1)
        self.assertEqual(len(captured), 1)
        self.assertEqual(len(res["plan"]["blocks"]), 2)
        self.assertEqual(res["plan"]["blocks"][0]["effect"]["verb"], "USE_PROP")
        self.assertEqual(res["plan"]["blocks"][0]["effect"]["prop_ref"], "neighborhood:plant")
        self.assertEqual(res["plan"]["blocks"][1]["effect"]["prop_ref"], "craft:work")

        # Forbidden spoil keys inside recent_multiday_recalls or top-level still fail closed BEFORE budget!
        budget_root = instance_paths.resolve_instance_paths(self.root).life_state_root
        calls_before = int(lrb.LifeRequestBudget(budget_root).view()["utc_day_calls"] or 0)
        for bad_key in ("chat_transcript", "private_desires", "diary", "v09_true_stance", "solo_ledger"):
            poisoned = dict(rich_ctx, **{bad_key: "leaked"})
            with self.assertRaises(planner.DailyLivingAntiSpoilError):
                planner.plan_today_with_llm(
                    self.root,
                    poisoned,
                    now_iso="2026-11-25T13:15:00+08:00",
                    llm_proposal_fn=_director_stub,
                )
        calls_after = int(lrb.LifeRequestBudget(budget_root).view()["utc_day_calls"] or 0)
        self.assertEqual(calls_after, calls_before)


class Test03MultiDayRecallContinuityAndGovernance(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="v09-w29-recall-")
        self.root = Path(self._tmp.name)
        (self.root / "phone").mkdir(parents=True, exist_ok=True)
        (self.root / "world").mkdir(parents=True, exist_ok=True)
        (self.root / "memory").mkdir(parents=True, exist_ok=True)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_01_day1_to_day3_multiday_recall_persists_after_morning_settle_and_purges_on_tombstone(
        self,
    ) -> None:
        # Configure Mon (Day 1 = 2026-11-23), Tue (Day 2 = 2026-11-24), Wed (Day 3 = 2026-11-25)
        routine.apply_daily_living_action(
            self.root,
            {
                "action": "update_schedule",
                "weekday": 1,
                "blocks": [
                    {
                        "title_cn": "旧书铺整理画册",
                        "start_hm": "09:30",
                        "end_hm": "11:00",
                        "primitive": "engaged_away",
                        "location_cn": "街角旧书铺",
                    }
                ],
            },
            now_iso="2026-11-23T08:30:00+08:00",
        )
        routine.apply_daily_living_action(
            self.root,
            {
                "action": "update_schedule",
                "weekday": 2,
                "blocks": [
                    {
                        "title_cn": "晨间抄写植物卡片",
                        "start_hm": "09:00",
                        "end_hm": "10:15",
                        "primitive": "focused_home",
                        "location_cn": "书桌",
                        "room_zone": "desk",
                    },
                    {
                        "title_cn": "傍晚烘焙南瓜司康",
                        "start_hm": "17:00",
                        "end_hm": "18:10",
                        "primitive": "focused_home",
                        "location_cn": "厨房",
                        "room_zone": "kitchen",
                    },
                ],
            },
            now_iso="2026-11-23T08:31:00+08:00",
        )
        routine.apply_daily_living_action(
            self.root,
            {
                "action": "update_schedule",
                "weekday": 3,
                "blocks": [
                    {
                        "title_cn": "窗边修剪迷迭香",
                        "start_hm": "09:00",
                        "end_hm": "10:00",
                        "primitive": "focused_home",
                        "location_cn": "窗台",
                        "room_zone": "window",
                    }
                ],
            },
            now_iso="2026-11-23T08:32:00+08:00",
        )

        # Day 1: settle morning bookshop block + record one unshared private dream episode
        routine.tick_daily_living_routine(self.root, "2026-11-23T10:00:00+08:00")
        d1_settle = routine.tick_daily_living_routine(self.root, "2026-11-23T11:05:00+08:00")
        self.assertTrue(
            any(str(e).startswith("memory:") for e in (d1_settle.get("settled_events") or [])),
            d1_settle,
        )
        priv_res = sink.record_lived_episode_to_canonical_memory(
            self.root,
            sink.LivedEpisodeEvent(
                episode_key="v05_dream_desire:priv_dream_20261123",
                domain="v05_dream_desire",
                topic="未公开的雾港夜梦",
                exact_detail="梦见雾中灯塔微光，尚未对任何人提起。",
                gist_summary="一段未公开的雾港夜梦",
                occurred_at="2026-11-23T07:10:00+08:00",
                emotional_salience=0.55,
                shared=False,
            ),
            now_iso="2026-11-23T07:15:00+08:00",
        )
        self.assertTrue(priv_res["recorded"])

        # Day 2 morning settles at 10:20 -> today_settled_summary.traces is now NON-EMPTY!
        routine.tick_daily_living_routine(self.root, "2026-11-24T09:30:00+08:00")
        d2_morning = routine.tick_daily_living_routine(self.root, "2026-11-24T10:20:00+08:00")
        self.assertTrue(d2_morning["updated"])

        proj_d2 = routine.read_daily_living_projection(
            self.root, now_iso="2026-11-24T10:30:00+08:00"
        )
        self.assertGreaterEqual(len(proj_d2["today_settled_summary"]["traces"]), 1)

        # Zero-write check on read_recent_multiday_living_recalls_zero_write
        snap_d2 = _snap(self.root)
        recalls_d2_partner = sink.read_recent_multiday_living_recalls_zero_write(
            self.root,
            exclude_date="2026-11-24",
            include_private=False,
            max_items=5,
            now_iso="2026-11-24T10:30:00+08:00",
        )
        self.assertEqual(_snap(self.root), snap_d2)
        self.assertEqual(len(recalls_d2_partner), 1)
        r0 = recalls_d2_partner[0]
        for key in ("episode_key", "summary", "occurred_at", "topic"):
            self.assertTrue(str(r0.get(key) or "").strip(), r0)
        self.assertIn("旧书铺整理画册", r0["summary"])
        # Private dream NEVER leaks when include_private=False
        self.assertTrue(all("雾港夜梦" not in str(x) for x in recalls_d2_partner))

        # build_lived_context on Day 2 at 10:30 (AFTER Day 2 morning settled!) still surfaces Day 1 EXACT recall
        ctx_d2 = lcb.build_lived_context(
            self.root,
            incoming_text="今天上午在忙什么，前两天过得怎么样",
            now_iso="2026-11-24T10:30:00+08:00",
        )
        self.assertEqual(_snap(self.root), snap_d2)
        self.assertIn("晨间抄写植物卡片", ctx_d2)
        self.assertIn("近几日亲历记忆：", ctx_d2)
        self.assertIn("旧书铺整理画册", ctx_d2)
        self.assertLessEqual(len(ctx_d2), lcb.MAX_LIVED_CONTEXT_CHARS)

        # Settle Day 2 evening scone baking, then advance to Day 3 and settle Day 3 morning rosemary trim!
        routine.tick_daily_living_routine(self.root, "2026-11-24T17:30:00+08:00")
        routine.tick_daily_living_routine(self.root, "2026-11-24T18:15:00+08:00")
        routine.tick_daily_living_routine(self.root, "2026-11-25T09:20:00+08:00")
        routine.tick_daily_living_routine(self.root, "2026-11-25T10:05:00+08:00")

        snap_d3 = _snap(self.root)
        recalls_d3 = sink.read_recent_multiday_living_recalls_zero_write(
            self.root,
            exclude_date="2026-11-25",
            include_private=False,
            max_items=5,
            now_iso="2026-11-25T10:30:00+08:00",
        )
        self.assertEqual(_snap(self.root), snap_d3)
        joined_d3 = " | ".join(r["summary"] for r in recalls_d3)
        self.assertIn("傍晚烘焙南瓜司康", joined_d3)
        self.assertIn("旧书铺整理画册", joined_d3)
        self.assertNotIn("窗边修剪迷迭香", joined_d3)

        # Feed Day 1-2 recalls into LLM director context on Day 3
        dir_ctx = {
            "local_date": "2026-11-25",
            "local_hhmm": "10:30",
            "weekday": 3,
            "free_gaps": [{"start_hm": "14:00", "end_hm": "16:00"}],
            "recent_multiday_recalls": [r["summary"] for r in recalls_d3[:4]],
        }
        seen_dir_recalls: list[Any] = []

        def _capture_dir(payload: dict[str, Any]) -> dict[str, Any]:
            seen_dir_recalls.extend(payload.get("recent_multiday_recalls") or [])
            return {"blocks": [], "meals": {}, "thought_cn": "前两天去过旧书铺也烤过司康，今天换个清静步调"}

        dir_res = planner.plan_today_with_llm(
            self.root,
            dir_ctx,
            now_iso="2026-11-25T10:30:00+08:00",
            llm_proposal_fn=_capture_dir,
        )
        self.assertTrue(dir_res["ok"])
        self.assertTrue(any("旧书铺整理画册" in str(x) for x in seen_dir_recalls))
        self.assertTrue(any("傍晚烘焙南瓜司康" in str(x) for x in seen_dir_recalls))

        # Verify build_lived_context on Day 3 (after Day 3 morning settled!) has Day 1 + Day 2 recalls AND Day 3 today trace
        ctx_d3 = lcb.build_lived_context(
            self.root,
            incoming_text="这几天都做了些什么呀",
            now_iso="2026-11-25T10:30:00+08:00",
        )
        self.assertIn("窗边修剪迷迭香", ctx_d3)
        self.assertIn("傍晚烘焙南瓜司康", ctx_d3)
        self.assertIn("旧书铺整理画册", ctx_d3)
        self.assertLessEqual(len(ctx_d3), 2800)

        # Tombstone Day 1 bookshop memory -> purged immediately from recall reader & build_lived_context
        d1_ep_obj = next(r for r in recalls_d3 if "旧书铺整理画册" in r["summary"])
        ts_res = recall_proj.tombstone_memory(
            self.root,
            memory_id=d1_ep_obj["memory_id"],
            reason="user_delete_governance",
            now_iso="2026-11-25T10:35:00+08:00",
        )
        self.assertTrue(ts_res["ok"])

        after_ts_recalls = sink.read_recent_multiday_living_recalls_zero_write(
            self.root,
            exclude_date="2026-11-25",
            include_private=True,
            max_items=5,
            now_iso="2026-11-25T10:36:00+08:00",
        )
        self.assertTrue(all("旧书铺整理画册" not in r["summary"] for r in after_ts_recalls))
        ctx_after_ts = lcb.build_lived_context(
            self.root,
            incoming_text="这几天都做了些什么呀",
            now_iso="2026-11-25T10:36:00+08:00",
        )
        self.assertNotIn("旧书铺整理画册", ctx_after_ts)
        self.assertIn("傍晚烘焙南瓜司康", ctx_after_ts)

        # V-C revocation seal on Day 2 scone episode_key -> purged immediately with 0 writes on read
        d2_scone_obj = next(r for r in after_ts_recalls if "傍晚烘焙南瓜司康" in r["summary"])
        recall_proj.record_vc_revocation_seal(
            self.root,
            d2_scone_obj["episode_key"],
            revoked_at="2026-11-25T10:37:00+08:00",
        )
        snap_vc = _snap(self.root)
        after_vc_recalls = sink.read_recent_multiday_living_recalls_zero_write(
            self.root,
            exclude_date="2026-11-25",
            include_private=True,
            max_items=5,
            now_iso="2026-11-25T10:38:00+08:00",
        )
        ctx_after_vc = lcb.build_lived_context(
            self.root,
            incoming_text="这几天都做了些什么呀",
            now_iso="2026-11-25T10:38:00+08:00",
        )
        self.assertEqual(_snap(self.root), snap_vc)
        self.assertTrue(all("傍晚烘焙南瓜司康" not in r["summary"] for r in after_vc_recalls))
        self.assertNotIn("傍晚烘焙南瓜司康", ctx_after_vc)

        # Corrupt control highwater ledger -> Unified Forget Barrier fail-closed purges everything
        ctrl_dir = self.root / "control_authority"
        ctrl_dir.mkdir(parents=True, exist_ok=True)
        (ctrl_dir / "v02_control_highwater_ledger.json").write_text("{corrupt", encoding="utf-8")
        self.assertEqual(
            sink.read_recent_multiday_living_recalls_zero_write(
                self.root,
                exclude_date="",
                include_private=True,
                max_items=5,
                now_iso="2026-11-25T10:40:00+08:00",
            ),
            [],
        )
        ctx_fail_closed = lcb.build_lived_context(
            self.root,
            incoming_text="这几天都做了些什么呀",
            now_iso="2026-11-25T10:40:00+08:00",
        )
        self.assertNotIn("雾港夜梦", ctx_fail_closed)
        self.assertNotIn("近几日亲历记忆", ctx_fail_closed)

    def test_02_crowded_multiday_context_strictly_honors_2800_char_cap_and_zero_write(self) -> None:
        self.assertEqual(lcb.MAX_LIVED_CONTEXT_CHARS, 2800)

        for idx in range(6):
            day_num = 18 + idx
            sink.record_lived_episode_to_canonical_memory(
                self.root,
                sink.LivedEpisodeEvent(
                    episode_key=f"v05_town:crowd_{idx}",
                    domain="v05_town",
                    topic=f"秋日市集散步记录第{idx}回",
                    exact_detail=f"在街角市集挑了牛皮纸书签与干桂花小罐第{idx}回" + "记" * 30,
                    gist_summary=f"在街角市集挑了书签与桂花罐第{idx}回",
                    occurred_at=f"2026-11-{day_num:02d}T15:00:00+08:00",
                    emotional_salience=0.55,
                    shared=True,
                ),
                now_iso=f"2026-11-{day_num:02d}T15:05:00+08:00",
            )

        (self.root / "phone" / "v04_elastic_play.json").write_text(
            json.dumps(
                {
                    "personal_projects": [
                        {
                            "project_id": "p_w29",
                            "status": "active",
                            "purpose_cn": "装订秋叶标本小册" + "页" * 20,
                            "next_step_cn": "贴好银杏标本签",
                        }
                    ],
                    "shared_notebook": {"entries": [{"text": "双人漫步手记" + "字" * 60}]},
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        (self.root / "phone" / "somatic_comfort.json").write_text(
            json.dumps(
                {
                    "window": {"state": "ajar"},
                    "local_position": {"zone": "desk_side"},
                    "care": {"drink": {"state": "in_hand", "bound_item_label": "桂花乌龙茶"}},
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

        snap_before = _snap(self.root)
        diag = lcb.measure_context_budget_breakdown(
            self.root,
            incoming_text="前几天市集逛得怎么样",
            ephemeral_hint="引" * 700,
            now_iso="2026-11-25T11:00:00+08:00",
        )
        ctx = lcb.build_lived_context(
            self.root,
            incoming_text="前几天市集逛得怎么样",
            ephemeral_hint="引" * 700,
            now_iso="2026-11-25T11:00:00+08:00",
        )
        self.assertEqual(_snap(self.root), snap_before)
        self.assertTrue(diag["within_budget"])
        self.assertLessEqual(diag["total_chars"], 2800)
        self.assertLessEqual(len(ctx), 2800)
        self.assertIn("近几日亲历记忆：", ctx)

    def test_02_reasoning_model_output_token_floor_and_transport_kwargs(self) -> None:
        self.assertGreaterEqual(int(planner.DEFAULT_MAX_TOKENS), 8192)
        self.assertGreaterEqual(float(planner.DEFAULT_TIMEOUT_S), 80.0)

        captured_init: dict[str, Any] = {}
        captured_complete: dict[str, Any] = {}

        class _SpyTransport:
            def __init__(self, **kwargs: Any) -> None:
                captured_init.update(kwargs)

            def complete(self, **kwargs: Any) -> Any:
                captured_complete.update(kwargs)
                return planner._pmt.TransportResult(
                    text=json.dumps(
                        {
                            "blocks": [],
                            "meals": {},
                            "free_mood_cn": "安稳",
                            "thought_cn": "顺着过",
                        },
                        ensure_ascii=False,
                    ),
                    latency_ms=12,
                    status=200,
                    usage={"prompt_tokens": 100, "completion_tokens": 120, "total_tokens": 220},
                    model="test-reasoning",
                    finish_reason="stop",
                    content_chars=48,
                )

        with unittest.mock.patch.object(
            planner._adapter,
            "resolve_external_llm_config_zero_write",
            return_value={
                "configured": True,
                "api_key": "sk-dummy-w30-test-key",
                "base_url": "http://127.0.0.1:1/v1",
                "model_name": "test-reasoning",
                "provider": "custom",
            },
        ), unittest.mock.patch.object(planner._pmt, "OpenAICompatibleTransport", _SpyTransport):
            res = planner.plan_today_with_llm(
                self.root,
                {"local_date": "2026-11-25", "weekday": 3},
                now_iso="2026-11-25T07:10:00+08:00",
                llm_proposal_fn=None,
            )

        self.assertTrue(res["ok"])
        self.assertGreaterEqual(int(captured_complete.get("max_output_tokens") or 0), 8192)
        self.assertGreaterEqual(float(captured_complete.get("timeout_s") or 0.0), 80.0)
        self.assertGreaterEqual(float(captured_init.get("timeout_s") or 0.0), 80.0)


class Test04Wave29OwnedFilesHygiene(unittest.TestCase):
    def test_utf8_no_bom_pure_lf_zero_emoji_and_zero_forbidden_pronouns(self) -> None:
        owned = (
            REPO_ROOT / "components" / "life" / "scripts" / "v09_daily_living_llm_planner.py",
            REPO_ROOT / "components" / "world" / "scripts" / "world_content_llm_adapter.py",
            REPO_ROOT / "components" / "life" / "scripts" / "lived_memory_sink.py",
            REPO_ROOT / "chiyo_bundle" / "lived_context_bridge.py",
            REPO_ROOT / "tests" / "test_v09_multiday_recall_and_llm_director.py",
            REPO_ROOT / "tests" / "test_v02_step3_smoke_and_soak_gate.py",
            REPO_ROOT / "tests" / "test_stage4_canonical_memory_sink.py",
        )
        for path in owned:
            raw = path.read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), f"BOM found in {path}")
            self.assertNotIn(b"\r\n", raw, f"CRLF found in {path}")
            text = raw.decode("utf-8")
            self.assertEqual(
                [ch for ch in text if unicodedata.category(ch) == "So"],
                [],
                f"unicode.So symbol found in {path}",
            )
            for forbidden in (chr(0x5979), chr(0x4ED6), chr(0x5343) + chr(0x4EE3)):
                self.assertNotIn(forbidden, text, f"forbidden token {forbidden!r} in {path}")


class Test05Wave30RichOpenLivingAndWorldCues(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="v09-w30-rich-")
        self.root = Path(self._tmp.name)
        (self.root / "phone").mkdir(parents=True, exist_ok=True)
        (self.root / "world").mkdir(parents=True, exist_ok=True)
        (self.root / "memory").mkdir(parents=True, exist_ok=True)
        (self.root / "life").mkdir(parents=True, exist_ok=True)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_01_plan_accepts_up_to_8_blocks_and_rich_world_cues_with_anti_spoil(self) -> None:
        self.assertEqual(int(planner.MAX_LLM_PLAN_BLOCKS_PER_DAY), 8)
        captured: list[dict[str, Any]] = []

        rich_ctx = {
            "local_date": "2026-11-25",
            "local_hhmm": "07:35",
            "weekday": 3,
            "display_name": "林野",
            "free_gaps": [
                {"start_hm": "07:55", "end_hm": "12:00"},
                {"start_hm": "12:45", "end_hm": "18:05"},
                {"start_hm": "18:50", "end_hm": "22:45"},
            ],
            "town_atmosphere_cues": ["今日奇景：末班渡口水光", "漂流书箱《小镇草木》：落雨泡热茶翻十八页"],
            "neighborhood_social_cues": ["街角咖啡馆杯垫留话：今日新烤了黑麦面包"],
            "craft_and_hobby_cues": ["手作《手工压花书签》（还差最后一道干花封蜡）"],
            "economy_snapshot": {
                "available_balance_cents": 6000,
                "living_floor_cents": 1500,
                "budget_tight": False,
                "savings_goals": [{"item_title": "木质手冲咖啡壶", "target_cents": 12000, "saved_cents": 2000}],
            },
            "illness_phase": "healthy",
        }

        def _eight_block_director(ctx: dict[str, Any]) -> dict[str, Any]:
            captured.append(dict(ctx))
            return {
                "blocks": [
                    {
                        "primitive": "free_home",
                        "title_cn": "晨起煮热茶",
                        "location_cn": "厨房",
                        "room_zone": "kitchen",
                        "start_hm": "08:00",
                        "end_hm": "08:30",
                    },
                    {
                        "primitive": "free_home",
                        "title_cn": "窗边翻旧书",
                        "location_cn": "窗边",
                        "room_zone": "window",
                        "start_hm": "08:40",
                        "end_hm": "09:20",
                    },
                    {
                        "primitive": "focused_home",
                        "title_cn": "继续做压花书签",
                        "location_cn": "书桌",
                        "room_zone": "desk",
                        "start_hm": "09:30",
                        "end_hm": "10:30",
                    },
                    {
                        "primitive": "casual_away",
                        "title_cn": "书店买牛皮信笺",
                        "location_cn": "街角旧书店",
                        "start_hm": "13:15",
                        "end_hm": "14:00",
                        "effect": {
                            "verb": "BUY_SMALL_ITEM",
                            "item_title": "牛皮纸信笺",
                            "price_cents": 1200,
                            "venue_cn": "街角旧书店",
                        },
                    },
                    {
                        "primitive": "casual_away",
                        "title_cn": "咖啡馆留杯垫话",
                        "location_cn": "街角咖啡馆",
                        "start_hm": "14:30",
                        "end_hm": "15:10",
                        "effect": {
                            "verb": "SOCIAL_INTERACT",
                            "target_cn": "咖啡馆店主",
                            "venue_cn": "街角咖啡馆",
                            "note_cn": "问候新烤的黑麦面包香味不错",
                        },
                    },
                    {
                        "primitive": "napping",
                        "title_cn": "傍晚小憩一会",
                        "location_cn": "卧室",
                        "room_zone": "bed",
                        "start_hm": "16:30",
                        "end_hm": "17:10",
                    },
                    {
                        "primitive": "free_home",
                        "title_cn": "台灯下写段手记",
                        "location_cn": "书桌",
                        "room_zone": "desk",
                        "start_hm": "19:30",
                        "end_hm": "20:20",
                    },
                    {
                        "primitive": "free_home",
                        "title_cn": "睡前听风泡热饮",
                        "location_cn": "客厅沙发",
                        "room_zone": "sofa",
                        "start_hm": "21:10",
                        "end_hm": "22:00",
                    },
                ],
                "meals": {
                    "breakfast": {"dish_cn": "热茶配饭团", "flavor_note_cn": "清淡顺口"}
                },
                "free_mood_cn": "从早到晚都算充实顺心，晚上还能写段手记再慢慢歇着。",
                "thought_cn": "把压花书签收个尾，顺便留话给街角咖啡馆。",
            }

        res = planner.plan_today_with_llm(
            self.root,
            rich_ctx,
            now_iso="2026-11-25T07:35:00+08:00",
            llm_proposal_fn=_eight_block_director,
        )
        self.assertTrue(res["ok"])
        self.assertEqual(len(captured), 1)
        self.assertEqual(len(res["plan"]["blocks"]), 8)
        self.assertEqual(res["plan"]["blocks"][3]["effect"]["verb"], "BUY_SMALL_ITEM")
        self.assertEqual(res["plan"]["blocks"][4]["effect"]["verb"], "SOCIAL_INTERACT")

        # Anti-spoil guard must fail closed BEFORE budget reservation on nested private keys
        budget_root = instance_paths.resolve_instance_paths(self.root).life_state_root
        calls_before = int(lrb.LifeRequestBudget(budget_root).view()["utc_day_calls"] or 0)
        poisoned = dict(rich_ctx)
        poisoned["economy_snapshot"] = {
            "available_balance_cents": 6000,
            "living_floor_cents": 1500,
            "savings_goals": [{"item_title": "秘密礼物", "private_note": "donotleak"}],
        }
        with self.assertRaises(planner.DailyLivingAntiSpoilError):
            planner.plan_today_with_llm(
                self.root,
                poisoned,
                now_iso="2026-11-25T07:40:00+08:00",
                llm_proposal_fn=_eight_block_director,
            )
        calls_after = int(lrb.LifeRequestBudget(budget_root).view()["utc_day_calls"] or 0)
        self.assertEqual(calls_after, calls_before)

    def test_02_buy_social_self_care_settlement_budget_downgrade_and_journal(self) -> None:
        from components.phone import v03_ecology_view as eco_view
        from components.world.scripts import body_lived_needs as bln
        from components.world.scripts import body_runtime as br
        from components.world.scripts import v04_neighborhood_living as v04_nb
        from scripts import nyairo_day

        # 1) Tight budget / living floor downgrade in planner
        downgraded = planner.plan_today_with_llm(
            self.root,
            {
                "local_date": "2026-11-25",
                "weekday": 3,
                "free_gaps": [{"start_hm": "13:00", "end_hm": "15:00"}],
                "economy_snapshot": {
                    "available_balance_cents": 2000,
                    "living_floor_cents": 1500,
                    "budget_tight": False,
                },
            },
            now_iso="2026-11-25T07:35:00+08:00",
            llm_proposal_fn=lambda _c: {
                "blocks": [
                    {
                        "primitive": "casual_away",
                        "title_cn": "看中陶瓷小碟",
                        "location_cn": "杂货铺",
                        "start_hm": "13:15",
                        "end_hm": "14:00",
                        "effect": {
                            "verb": "BUY_SMALL_ITEM",
                            "item_title": "陶瓷小碟",
                            "price_cents": 1200,
                            "venue_cn": "杂货铺",
                        },
                    }
                ],
                "thought_cn": "看看小物",
            },
        )
        eff0 = downgraded["plan"]["blocks"][0]["effect"]
        self.assertEqual(eff0["verb"], "VISIT_PLACE")
        self.assertTrue(eff0.get("downgraded_budget"))

        # 2) Full real-world settlement for BUY_SMALL_ITEM, SOCIAL_INTERACT, SELF_CARE_RECOVER, and named free_home
        nyairo_day.bootstrap_living_foundation_state(self.root, now_iso="2026-11-25T08:00:00+08:00")
        paths = instance_paths.resolve_instance_paths(self.root)
        store = br.BodyStore(paths.body_dir)
        store.save_profile(br.build_profile())
        ln_prof = bln.save_profile(paths.body_dir, bln.build_profile(hunger=0.35, thirst=0.45, toilet=0.1))
        ln_st = bln.initial_state(ln_prof)
        ln_st["last_live_at"] = "2026-11-25T08:00:00+08:00"
        rt = br.initial_runtime(at="2026-11-25T08:00:00+08:00", lived_needs=ln_st)
        rt["somatic"]["fatigue"] = 0.55
        store.save_runtime(rt)

        v04_nb.save_state_atomic(self.root, v04_nb.default_state())
        _, eco_before = eco_view.read_v03_ecology_view(
            self.root, has_subject_capability=True, now_iso="2026-11-25T08:00:00+08:00"
        )
        bal_before = int(((eco_before.get("data") or {}).get("economy") or {}).get("available_balance_cents") or 0)

        # Trigger mild strain/illness so SELF_CARE_RECOVER can also run advance_illness_recovery
        eco_view.mutate_v03_ecology_view(
            self.root,
            {
                "action": "record_strain_or_rest",
                "event_kind": "rain_chill",
                "intensity": 0.9,
                "duration_hours": 1.0,
                "unchanged_damp_clothes": True,
            },
            actor_side="subject",
            now_iso="2026-11-25T08:05:00+08:00",
        )

        routine.apply_daily_living_action(
            self.root,
            {"action": "llm_plan_today"},
            actor_side="partner",
            now_iso="2026-11-25T08:10:00+08:00",
            llm_proposal_fn=lambda _c: {
                "blocks": [
                    {
                        "primitive": "casual_away",
                        "title_cn": "买一小包薄荷种",
                        "location_cn": "街角花铺",
                        "start_hm": "09:00",
                        "end_hm": "09:40",
                        "effect": {
                            "verb": "BUY_SMALL_ITEM",
                            "item_title": "薄荷种子",
                            "price_cents": 800,
                            "venue_cn": "街角花铺",
                        },
                    },
                    {
                        "primitive": "casual_away",
                        "title_cn": "去咖啡馆打招呼",
                        "location_cn": "街角咖啡馆",
                        "start_hm": "10:15",
                        "end_hm": "10:55",
                        "effect": {
                            "verb": "SOCIAL_INTERACT",
                            "target_cn": "咖啡馆店主",
                            "venue_cn": "街角咖啡馆",
                            "note_cn": "带了两枝迷迭香放窗边",
                        },
                    },
                    {
                        "primitive": "free_home",
                        "title_cn": "冲姜茶静卧休息",
                        "location_cn": "卧室",
                        "room_zone": "bed",
                        "start_hm": "14:00",
                        "end_hm": "14:45",
                        "effect": {
                            "verb": "SELF_CARE_RECOVER",
                            "care_cn": "喝热姜茶盖毯歇息",
                        },
                    },
                    {
                        "primitive": "free_home",
                        "title_cn": "灯下翻植物图鉴",
                        "location_cn": "书桌",
                        "room_zone": "desk",
                        "start_hm": "19:30",
                        "end_hm": "20:20",
                    },
                ],
                "thought_cn": "顺着过一天",
            },
        )

        events_seen: list[str] = []
        for hm in ("09:10", "10:25", "14:15", "19:45", "20:35"):
            res = routine.tick_daily_living_routine(self.root, now_iso=f"2026-11-25T{hm}:00+08:00")
            events_seen.extend(res.get("settled_events") or [])

        self.assertTrue(any(ev.startswith("buy:") for ev in events_seen), events_seen)
        self.assertTrue(any(ev.startswith("social:") for ev in events_seen), events_seen)

        _, eco_after = eco_view.read_v03_ecology_view(
            self.root, has_subject_capability=True, now_iso="2026-11-25T20:35:00+08:00"
        )
        bal_after = int(((eco_after.get("data") or {}).get("economy") or {}).get("available_balance_cents") or 0)
        self.assertEqual(bal_before - bal_after, 800)

        nb_after, _ = v04_nb.load_state_readonly(self.root)
        pub_after = nb_after.get("public_life") or {}
        cafe_after = pub_after.get("cafe_resident") or pub_after.get("cafe_resident_life") or {}
        coasters = cafe_after.get("coaster_notes") or []
        self.assertTrue(any("迷迭香" in str(c.get("note_cn") or "") for c in coasters), coasters)

        proj_end = routine.read_daily_living_projection(self.root, now_iso="2026-11-25T20:35:00+08:00")
        traces = ((proj_end.get("today_settled_summary") or {}).get("traces") or [])
        self.assertTrue(any("薄荷种子" in str(t) for t in traces), traces)
        self.assertTrue(any("姜茶" in str(t) for t in traces), traces)
        self.assertTrue(any("灯下翻植物图鉴" in str(t) for t in traces), traces)
        journal_titles = [str(j.get("title_cn") or "") for j in (proj_end.get("daily_journal") or [])]
        self.assertIn("灯下翻植物图鉴", journal_titles)


class Test06Wave31CrossDayLifeArcSpine(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="v09-w31-arcs-")
        self.root = Path(self._tmp.name)
        (self.root / "phone").mkdir(parents=True, exist_ok=True)
        (self.root / "world").mkdir(parents=True, exist_ok=True)
        (self.root / "memory").mkdir(parents=True, exist_ok=True)
        (self.root / "life").mkdir(parents=True, exist_ok=True)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_01_three_day_arc_spawn_progression_completion_chat_recall_and_anti_spoil(self) -> None:
        # 1. Anti-spoil guard must reject nested private keys inside active_life_arcs BEFORE budget reservation
        budget_root = instance_paths.resolve_instance_paths(self.root).life_state_root
        calls_before = int(lrb.LifeRequestBudget(budget_root).view()["utc_day_calls"] or 0)
        with self.assertRaises(planner.DailyLivingAntiSpoilError):
            planner.plan_today_with_llm(
                self.root,
                {
                    "local_date": "2026-11-25",
                    "weekday": 3,
                    "free_gaps": [{"start_hm": "19:00", "end_hm": "22:00"}],
                    "active_life_arcs": [
                        {
                            "arc_id": "arc_bad",
                            "title_cn": "测试主线",
                            "private_note": "secret-do-not-leak",
                        }
                    ],
                },
                now_iso="2026-11-25T07:35:00+08:00",
                llm_proposal_fn=lambda _c: {"blocks": [], "thought_cn": "x"},
            )
        calls_after = int(lrb.LifeRequestBudget(budget_root).view()["utc_day_calls"] or 0)
        self.assertEqual(calls_after, calls_before)

        # 2. Day 1: LLM spawns 1 main + 1 side arc & resolves new_main / new_side placeholders
        d1_prompts: list[str] = []

        def _day1_llm(ctx: dict[str, Any]) -> dict[str, Any]:
            d1_prompts.append(json.dumps(ctx, ensure_ascii=False))
            return {
                "arc_updates": {
                    "spawn": [
                        {
                            "role": "main",
                            "theme": "craft_goal",
                            "title_cn": "做四季压花书签册",
                            "why_cn": "想把捡来的银杏和枫叶收进一册送给朋友",
                            "milestones": ["挑平干花配卡纸", "给书签逐枚封蜡边", "装订成册放进信封"],
                        },
                        {
                            "role": "side",
                            "theme": "town_discovery",
                            "title_cn": "收集咖啡馆秋末菜单",
                            "why_cn": "想尝遍店里新出的桂花豆和黑麦面包",
                            "milestones": ["记下新豆子烘焙日", "趁热买回黑麦面包试味"],
                        },
                    ]
                },
                "blocks": [
                    {
                        "primitive": "focused_home",
                        "title_cn": "挑选银杏与卡纸",
                        "location_cn": "书桌",
                        "room_zone": "desk",
                        "start_hm": "19:00",
                        "end_hm": "20:00",
                        "effect": {
                            "verb": "ADVANCE_ARC",
                            "arc_id": "new_main",
                            "step_note_cn": "挑出四片脉络完整的银杏叶压进卡纸夹",
                            "complete_step": True,
                        },
                    }
                ],
                "thought_cn": "先把四季压花书签的第一步铺开",
            }

        d1_res = routine.apply_daily_living_action(
            self.root,
            {"action": "llm_plan_today"},
            actor_side="partner",
            now_iso="2026-11-25T07:35:00+08:00",
            llm_proposal_fn=_day1_llm,
        )
        active_after_spawn = (d1_res.get("life_arcs") or {}).get("active") or []
        self.assertEqual(len(active_after_spawn), 2)
        main_arc_id = next(a["arc_id"] for a in active_after_spawn if a["role"] == "main")
        scheduled_eff = (d1_res["llm_day_plan"]["blocks"][0]).get("effect") or {}
        self.assertEqual(scheduled_eff["arc_id"], main_arc_id)

        # Advance across Day 1 slot boundary to settle Step 1
        routine.tick_daily_living_routine(self.root, now_iso="2026-11-25T19:20:00+08:00")
        t1_end = routine.tick_daily_living_routine(self.root, now_iso="2026-11-25T20:10:00+08:00")
        self.assertTrue(
            any(ev.startswith(f"arc_step:{main_arc_id}:") for ev in (t1_end.get("settled_events") or [])),
            t1_end.get("settled_events"),
        )

        # Chat recall line must stay <= 250 chars and carry active main arc progress
        proj_d1_night = routine.read_daily_living_projection(self.root, now_iso="2026-11-25T20:15:00+08:00")
        chat_line = lcb._format_v09_daily_living_line(proj_d1_night)
        self.assertIsNotNone(chat_line)
        self.assertLessEqual(len(chat_line), 250)
        self.assertIn("主线：做四季压花书签册(1/3)", chat_line)

        # 3. Day 2: director sees Step 2/3 & progress_notes, advances Step 2
        d2_seen_arcs: list[Any] = []

        def _day2_llm(ctx: dict[str, Any]) -> dict[str, Any]:
            d2_seen_arcs.extend(ctx.get("active_life_arcs") or [])
            return {
                "blocks": [
                    {
                        "primitive": "focused_home",
                        "title_cn": "给书签封好蜡边",
                        "location_cn": "书桌",
                        "room_zone": "desk",
                        "start_hm": "19:10",
                        "end_hm": "20:00",
                        "effect": {
                            "verb": "ADVANCE_ARC",
                            "arc_id": main_arc_id,
                            "step_note_cn": "四枚书签都封好蜂蜡边并晾透了",
                            "complete_step": True,
                        },
                    }
                ],
                "thought_cn": "今天把书签蜡边收尾",
            }

        routine.apply_daily_living_action(
            self.root,
            {"action": "llm_plan_today"},
            actor_side="partner",
            now_iso="2026-11-26T07:35:00+08:00",
            llm_proposal_fn=_day2_llm,
        )
        seen_main_d2 = next(a for a in d2_seen_arcs if a["arc_id"] == main_arc_id)
        self.assertEqual(int(seen_main_d2["current_step_idx"]), 2)
        self.assertIn("银杏叶", "".join(seen_main_d2.get("progress_notes") or []))

        routine.tick_daily_living_routine(self.root, now_iso="2026-11-26T19:20:00+08:00")
        t2_end = routine.tick_daily_living_routine(self.root, now_iso="2026-11-26T20:10:00+08:00")
        self.assertTrue(
            any(ev.startswith(f"arc_step:{main_arc_id}:") for ev in (t2_end.get("settled_events") or []))
        )

        # 4. Day 3: final step wraps up the main arc -> arc_complete & moves to completed archive!
        routine.apply_daily_living_action(
            self.root,
            {"action": "llm_plan_today"},
            actor_side="partner",
            now_iso="2026-11-27T07:35:00+08:00",
            llm_proposal_fn=lambda _c: {
                "blocks": [
                    {
                        "primitive": "focused_home",
                        "title_cn": "装订书签册入信封",
                        "location_cn": "书桌",
                        "room_zone": "desk",
                        "start_hm": "19:15",
                        "end_hm": "20:05",
                        "effect": {
                            "verb": "ADVANCE_ARC",
                            "arc_id": main_arc_id,
                            "step_note_cn": "四张四季压花书签正式装订进米色信封里",
                            "complete_step": True,
                        },
                    }
                ],
                "thought_cn": "今天终于把这本压花书签册圆满收官",
            },
        )
        routine.tick_daily_living_routine(self.root, now_iso="2026-11-27T19:30:00+08:00")
        t3_end = routine.tick_daily_living_routine(self.root, now_iso="2026-11-27T20:15:00+08:00")
        self.assertTrue(
            any(ev.startswith(f"arc_complete:{main_arc_id}:") for ev in (t3_end.get("settled_events") or [])),
            t3_end.get("settled_events"),
        )

        proj_d3 = routine.read_daily_living_projection(self.root, now_iso="2026-11-27T20:20:00+08:00")
        arcs_d3 = proj_d3.get("life_arcs") or {}
        self.assertEqual([a for a in (arcs_d3.get("active") or []) if a.get("role") == "main"], [])
        done_ids = [c.get("arc_id") for c in (arcs_d3.get("completed") or [])]
        self.assertIn(main_arc_id, done_ids)
        traces_d3 = (proj_d3.get("today_settled_summary") or {}).get("traces") or []
        self.assertTrue(any("主线收官" in t for t in traces_d3), traces_d3)

        # Climax memory persisted with emotional_salience >= 0.65
        recall_state = json.loads(
            (self.root / "memory" / "v02_recall_projection_state.json").read_text(encoding="utf-8")
        )
        mems = (recall_state.get("memories") or {}).values()
        self.assertTrue(
            any("主线收官" in str(m.get("exact_detail") or "") and float(m.get("emotional_salience") or 0.0) >= 0.65 for m in mems),
            list(mems),
        )


def _extract_goal_id(body: Any, item_title: str = "") -> str:
    if not isinstance(body, dict):
        return ""
    data = body.get("data") if isinstance(body.get("data"), dict) else {}
    rcpt = (
        body.get("receipt")
        if isinstance(body.get("receipt"), dict)
        else (
            body.get("last_receipt")
            if isinstance(body.get("last_receipt"), dict)
            else (data.get("receipt") if isinstance(data.get("receipt"), dict) else {})
        )
    )
    gid = str(body.get("goal_id") or rcpt.get("goal_id") or data.get("goal_id") or "")
    if gid:
        return gid
    eco = data.get("economy") if isinstance(data.get("economy"), dict) else {}
    for g in eco.get("savings_goals") or []:
        if isinstance(g, dict) and (not item_title or str(g.get("item_title") or "") == item_title):
            if g.get("goal_id"):
                return str(g["goal_id"])
    return ""


class Test07Wave32GigBoardGoalPurchaseAndAuditFixes(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name) / "day_root"
        (self.root / "life").mkdir(parents=True, exist_ok=True)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_01_cold_start_economy_snapshot_and_gig_board_zero_write(self) -> None:
        from datetime import datetime, timedelta, timezone
        from components.phone import somatic_comfort_view as som_view
        from components.phone import v03_ecology_view as eco_view

        bjt = timezone(timedelta(hours=8))
        now_iso = "2026-11-26T08:00:00+08:00"
        now_dt = datetime.fromisoformat(now_iso).astimezone(bjt)

        # Fresh root with NO phone/v03_ecology.json yet must remain 100% zero-write
        before = _snap(self.root)
        eco_snap = routine._read_economy_snapshot_zero_write(self.root, now_iso=now_iso)
        gig_board = routine.read_daily_gig_board_zero_write(self.root, now_dt=now_dt)
        self.assertEqual(_snap(self.root), before)
        self.assertIn("available_balance_cents", eco_snap)
        self.assertIn("discretionary_cents", eco_snap)
        self.assertGreaterEqual(int(eco_snap["available_balance_cents"]), 0)
        self.assertTrue(gig_board)
        joined_gigs = json.dumps(gig_board, ensure_ascii=False)
        for bad_tok in (
            "\u732a\u8089",
            "\u725b\u8089",
            "\u9e21\u8089",
            "\u9c7c",
            "\u867e",
            "\u87f9",
            "\u5979",
            "\u4ed6",
            "\u5343\u4ee3",
        ):
            self.assertNotIn(bad_tok, joined_gigs)

        # Seed two savings goals: mark one OWNED, leave one active
        c1, b1 = eco_view.mutate_v03_ecology_view(
            self.root,
            {
                "action": "set_savings_goal",
                "item_title": "釉色小碟",
                "target_cents": 1200,
                "allocated_cents": 1200,
                "shared_with_partner": True,
            },
            actor_side="subject",
            now_iso="2026-11-26T08:02:00+08:00",
        )
        self.assertEqual(c1, 200, b1)
        owned_gid = _extract_goal_id(b1, "釉色小碟")
        self.assertTrue(owned_gid, b1)
        c_buy, b_buy = eco_view.mutate_v03_ecology_view(
            self.root,
            {
                "action": "deliberate_purchase",
                "item_title": "釉色小碟",
                "price_cents": 1200,
                "verdict": "afford_independently",
                "commit_spend": True,
                "shared_with_partner": True,
                "goal_id": owned_gid,
                "operation_key": "test07_buy_owned_goal",
            },
            actor_side="subject",
            now_iso="2026-11-26T08:03:00+08:00",
        )
        self.assertEqual(c_buy, 200, b_buy)

        c2, b2 = eco_view.mutate_v03_ecology_view(
            self.root,
            {
                "action": "set_savings_goal",
                "item_title": "木质手冲咖啡壶",
                "target_cents": 9500,
                "allocated_cents": 1000,
                "shared_with_partner": True,
            },
            actor_side="subject",
            now_iso="2026-11-26T08:04:00+08:00",
        )
        self.assertEqual(c2, 200, b2)

        eco_snap2 = routine._read_economy_snapshot_zero_write(self.root, now_iso="2026-11-26T08:05:00+08:00")
        titles = [g.get("item_title") for g in (eco_snap2.get("savings_goals") or [])]
        self.assertNotIn("釉色小碟", titles)
        self.assertIn("木质手冲咖啡壶", titles)
        kettle_goal = next(g for g in eco_snap2["savings_goals"] if g["item_title"] == "木质手冲咖啡壶")
        expected_disc = max(0, int(eco_snap2["available_balance_cents"]) - int(eco_snap2["living_floor_cents"]))
        self.assertEqual(int(eco_snap2["discretionary_cents"]), expected_disc)
        self.assertEqual(int(kettle_goal["shortfall_cents"]), max(0, 9500 - expected_disc))
        self.assertEqual(bool(kettle_goal["ready_to_buy"]), expected_disc >= 9500)

        # Claimed gig today must be excluded from gig board
        first_id = gig_board[0]["gig_id"]
        board_after_claim = routine.read_daily_gig_board_zero_write(
            self.root,
            now_dt=now_dt,
            state={"gigs_claimed_date": "2026-11-26", "gigs_claimed_today": [first_id]},
        )
        self.assertNotIn(first_id, [g["gig_id"] for g in board_after_claim])

        # High fatigue excludes away gigs
        rt_path = self.root / "data" / "body" / "runtime.json"
        rt_path.parent.mkdir(parents=True, exist_ok=True)
        rt_path.write_text(
            json.dumps({"somatic": {"fatigue": 0.92}, "lived_needs": {"levels": {"hunger": 0.2, "thirst": 0.2}}}),
            encoding="utf-8",
        )
        sick_board = routine.read_daily_gig_board_zero_write(self.root, now_dt=now_dt)
        self.assertTrue(all(not g.get("away_from_home") for g in sick_board), sick_board)
        self.assertTrue(sick_board)

        # Restore low fatigue & verify acute_illness also excludes away gigs
        rt_path.write_text(
            json.dumps({"somatic": {"fatigue": 0.10}, "lived_needs": {"levels": {"hunger": 0.2, "thirst": 0.2}}}),
            encoding="utf-8",
        )
        c_ill, b_ill = eco_view.mutate_v03_ecology_view(
            self.root,
            {
                "action": "trigger_illness_onset",
                "illness_kind": "mild_fever",
                "target_now_iso": "2026-11-26T08:06:00+08:00",
                "operation_key": "test07_ill_onset",
            },
            actor_side="subject",
            now_iso="2026-11-26T08:06:00+08:00",
        )
        if c_ill == 200:
            ill_board = routine.read_daily_gig_board_zero_write(self.root, now_dt=now_dt)
            self.assertTrue(all(not g.get("away_from_home") for g in ill_board), ill_board)

    def test_02_earn_shift_gig_enforces_authoritative_pay_and_max_one_per_day(self) -> None:
        from datetime import datetime, timedelta, timezone
        from components.phone import v03_ecology_view as eco_view

        eco_view.read_v03_ecology_view(self.root, has_subject_capability=False, now_iso="2026-11-26T07:30:00+08:00")
        before_snap = routine._read_economy_snapshot_zero_write(self.root, now_iso="2026-11-26T07:31:00+08:00")
        start_bal = int(before_snap["available_balance_cents"])

        now_dt = datetime.fromisoformat("2026-11-26T07:35:00+08:00").astimezone(timezone(timedelta(hours=8)))
        gigs = routine.read_daily_gig_board_zero_write(self.root, now_dt=now_dt)
        self.assertGreaterEqual(len(gigs), 2)
        g1, g2 = gigs[0], gigs[1]

        routine.apply_daily_living_action(
            self.root,
            {"action": "update_llm_control", "enabled": True, "auto_daily_plan": True},
            actor_side="partner",
            now_iso="2026-11-26T07:34:00+08:00",
        )

        # Pick daytime slot within open/close window
        g1_start = "14:15" if g1.get("away_from_home") else "19:00"
        g1_end = "15:30" if g1.get("away_from_home") else "20:05"

        def _two_gigs_llm(_ctx: dict[str, Any]) -> dict[str, Any]:
            return {
                "blocks": [
                    {
                        "primitive": g1["primitive"],
                        "title_cn": g1["title_cn"],
                        "location_cn": g1["venue_cn"],
                        "start_hm": g1_start,
                        "end_hm": g1_end,
                        "effect": {
                            "verb": "EARN_SHIFT",
                            "gig_id": g1["gig_id"],
                            "pay_cents": 99999,
                            "note_cn": g1["title_cn"],
                        },
                    },
                    {
                        "primitive": g2["primitive"],
                        "title_cn": g2["title_cn"],
                        "location_cn": g2["venue_cn"],
                        "start_hm": "20:20",
                        "end_hm": "21:25",
                        "effect": {
                            "verb": "EARN_SHIFT",
                            "gig_id": g2["gig_id"],
                            "pay_cents": 88888,
                            "note_cn": g2["title_cn"],
                        },
                    },
                ],
                "thought_cn": "接个零工贴补预算",
            }

        plan_res = routine.apply_daily_living_action(
            self.root,
            {"action": "llm_plan_today"},
            actor_side="partner",
            now_iso="2026-11-26T07:35:00+08:00",
            llm_proposal_fn=_two_gigs_llm,
        )
        blks = (plan_res.get("llm_day_plan") or {}).get("blocks") or []
        self.assertGreaterEqual(len(blks), 2)
        eff1 = blks[0].get("effect") or {}
        eff2 = blks[1].get("effect") or {}
        self.assertEqual(eff1.get("verb"), "EARN_SHIFT")
        self.assertEqual(eff1.get("gig_id"), g1["gig_id"])
        self.assertEqual(int(eff1.get("pay_cents") or 0), int(g1["pay_cents"]))
        # Second gig downgraded because MAX_GIGS_PER_DAY == 1
        self.assertNotEqual(eff2.get("verb"), "EARN_SHIFT")
        self.assertEqual(eff2.get("downgraded_from"), "EARN_SHIFT_CAP")

        # Tick through start & end of gig 1
        s_h, s_m = map(int, g1_start.split(":"))
        e_h, e_m = map(int, g1_end.split(":"))
        routine.tick_daily_living_routine(self.root, now_iso=f"2026-11-26T{s_h:02d}:{s_m + 5:02d}:00+08:00")
        end_res = routine.tick_daily_living_routine(self.root, now_iso=f"2026-11-26T{e_h:02d}:{e_m + 5:02d}:00+08:00")
        settled_evs = end_res.get("settled_events") or []
        self.assertTrue(any(ev.startswith(f"gig_pay:{g1['gig_id']}:") for ev in settled_evs), settled_evs)

        after_snap = routine._read_economy_snapshot_zero_write(self.root, now_iso="2026-11-26T22:00:00+08:00")
        self.assertEqual(int(after_snap["available_balance_cents"]), start_bal + int(g1["pay_cents"]))

        proj_night = routine.read_daily_living_projection(self.root, now_iso="2026-11-26T22:00:00+08:00")
        self.assertGreaterEqual(int(proj_night.get("gigs_done_today") or 0), 1)
        recall_state = json.loads(
            (self.root / "memory" / "v02_recall_projection_state.json").read_text(encoding="utf-8")
        )
        mems = (recall_state.get("memories") or {}).values()
        self.assertTrue(
            any("零工工钱" in str(m.get("exact_detail") or "") for m in mems),
            list(mems),
        )

    def test_03_buy_small_item_goal_purchase_gate_and_arc_climax(self) -> None:
        from components.phone import v03_ecology_view as eco_view

        c_g, b_g = eco_view.mutate_v03_ecology_view(
            self.root,
            {
                "action": "set_savings_goal",
                "item_title": "木质手冲咖啡壶",
                "target_cents": 9500,
                "allocated_cents": 2000,
                "shared_with_partner": True,
            },
            actor_side="subject",
            now_iso="2026-11-26T07:20:00+08:00",
        )
        self.assertEqual(c_g, 200, b_g)
        goal_id = _extract_goal_id(b_g, "木质手冲咖啡壶")
        self.assertTrue(goal_id, b_g)

        routine.apply_daily_living_action(
            self.root,
            {"action": "update_llm_control", "enabled": True, "auto_daily_plan": True},
            actor_side="partner",
            now_iso="2026-11-26T07:30:00+08:00",
        )

        # Case A: ready_to_buy=False -> sanitizer downgrades BUY_SMALL_ITEM to VISIT_PLACE
        def _buy_too_early_llm(ctx: dict[str, Any]) -> dict[str, Any]:
            goals = ((ctx.get("economy_snapshot") or {}).get("savings_goals") or [])
            self.assertTrue(goals and not goals[0]["ready_to_buy"], goals)
            return {
                "arc_updates": {
                    "spawn": [
                        {
                            "role": "main",
                            "theme": "craft_goal",
                            "title_cn": "攒钱买下木质手冲壶",
                            "why_cn": "每天多做一趟小活攒够心愿",
                            "milestones": ["攒够差额预算", "去器具店抱回手冲壶"],
                            "savings_goal": {"item_title": "木质手冲咖啡壶", "target_cents": 9500},
                        }
                    ]
                },
                "blocks": [
                    {
                        "primitive": "casual_away",
                        "title_cn": "顺道抱回咖啡壶",
                        "location_cn": "市集器具店",
                        "start_hm": "14:20",
                        "end_hm": "15:20",
                        "effect": {
                            "verb": "BUY_SMALL_ITEM",
                            "goal_id": goal_id,
                            "item_title": "木质手冲咖啡壶",
                            "price_cents": 9500,
                            "venue_cn": "市集器具店",
                        },
                    }
                ],
                "thought_cn": "先去看看手冲壶",
            }

        d1_res = routine.apply_daily_living_action(
            self.root,
            {"action": "llm_plan_today"},
            actor_side="partner",
            now_iso="2026-11-26T07:35:00+08:00",
            llm_proposal_fn=_buy_too_early_llm,
        )
        eff_early = ((d1_res.get("llm_day_plan") or {}).get("blocks") or [{}])[0].get("effect") or {}
        self.assertEqual(eff_early.get("verb"), "VISIT_PLACE", eff_early)
        self.assertTrue(eff_early.get("downgraded_budget"))
        spawned_main = next(a for a in (d1_res.get("life_arcs") or {}).get("active") or [] if a["role"] == "main")
        self.assertEqual(spawned_main.get("goal_id"), goal_id)

        # Case B: top up wallet so balance - 3000 >= 9500 (ready_to_buy=True)
        eco_view.mutate_v03_ecology_view(
            self.root,
            {
                "action": "complete_independent_work",
                "job_kind": "manuscript_fee",
                "amount_cents": 8000,
                "title": "长篇约稿",
                "work_ref": "test07_topup",
                "operation_key": "test07_topup_op",
            },
            actor_side="subject",
            now_iso="2026-11-27T07:10:00+08:00",
        )
        eco_ready = routine._read_economy_snapshot_zero_write(self.root, now_iso="2026-11-27T07:30:00+08:00")
        self.assertGreaterEqual(int(eco_ready["discretionary_cents"]), 9500, eco_ready)
        self.assertTrue(eco_ready["savings_goals"][0]["ready_to_buy"])

        d2_res = routine.apply_daily_living_action(
            self.root,
            {"action": "llm_plan_today"},
            actor_side="partner",
            now_iso="2026-11-27T07:35:00+08:00",
            llm_proposal_fn=lambda _c: {
                "blocks": [
                    {
                        "primitive": "casual_away",
                        "title_cn": "抱回木质手冲咖啡壶",
                        "location_cn": "市集器具店",
                        "start_hm": "14:20",
                        "end_hm": "15:20",
                        "effect": {
                            "verb": "BUY_SMALL_ITEM",
                            "goal_id": goal_id,
                            "item_title": "木质手冲咖啡壶",
                            "price_cents": 9500,
                            "venue_cn": "市集器具店",
                        },
                    }
                ],
                "thought_cn": "攒够了今天抱回家",
            },
        )
        eff_ready = ((d2_res.get("llm_day_plan") or {}).get("blocks") or [{}])[0].get("effect") or {}
        self.assertEqual(eff_ready.get("verb"), "BUY_SMALL_ITEM", eff_ready)
        self.assertEqual(int(eff_ready.get("price_cents") or 0), 9500)
        self.assertEqual(eff_ready.get("goal_id"), goal_id)

        routine.tick_daily_living_routine(self.root, now_iso="2026-11-27T14:25:00+08:00")
        t_done = routine.tick_daily_living_routine(self.root, now_iso="2026-11-27T15:25:00+08:00")
        evs = t_done.get("settled_events") or []
        self.assertTrue(any(ev.startswith(f"arc_goal_complete:{spawned_main['arc_id']}:") for ev in evs), evs)
        self.assertTrue(routine._is_goal_owned_zero_write(self.root, goal_id))

        proj_done = routine.read_daily_living_projection(self.root, now_iso="2026-11-27T15:30:00+08:00")
        done_arcs = (proj_done.get("life_arcs") or {}).get("completed") or []
        self.assertIn(spawned_main["arc_id"], [a.get("arc_id") for a in done_arcs])

        recall_state = json.loads(
            (self.root / "memory" / "v02_recall_projection_state.json").read_text(encoding="utf-8")
        )
        mems = (recall_state.get("memories") or {}).values()
        self.assertTrue(
            any("攒够圆梦" in str(m.get("exact_detail") or "") and float(m.get("emotional_salience") or 0.0) >= 0.72 for m in mems),
            list(mems),
        )

    def test_04_audit_fixes_double_meal_guard_social_coaster_and_arc_step_cap(self) -> None:
        from components.phone import v03_ecology_view as eco_view

        # 1. Double meal < 90m of default dinner anchor strips CONSUME_MEAL
        san = planner._sanitize_plan_output(
            {
                "blocks": [
                    {
                        "primitive": "casual_away",
                        "title_cn": "晚饭前逛逛",
                        "location_cn": "街角小馆",
                        "start_hm": "18:10",
                        "end_hm": "18:45",
                        "effect": {"verb": "CONSUME_MEAL", "source": "home", "dish_cn": "清炒时蔬"},
                    }
                ],
                "thought_cn": "傍晚随便吃点",
            },
            {
                "local_date": "2026-11-26",
                "free_gaps": [{"start_hm": "18:00", "end_hm": "22:00"}],
                "default_meal_anchors": ["08:00", "12:15", "18:30"],
            },
        )
        self.assertIsNone(san["blocks"][0].get("effect"), san)

        # 2. SOCIAL_INTERACT at bookstore must NOT write cafe coaster note
        nb_file = self.root / "world" / "v04_neighborhood_state.json"
        nb_file.parent.mkdir(parents=True, exist_ok=True)
        nb_file.write_text(
            json.dumps({"public_life": {"cafe_resident": {"coaster_notes": []}}}, ensure_ascii=False),
            encoding="utf-8",
        )
        routine.apply_daily_living_action(
            self.root,
            {"action": "update_llm_control", "enabled": True, "auto_daily_plan": True},
            actor_side="partner",
            now_iso="2026-11-26T07:30:00+08:00",
        )
        routine.apply_daily_living_action(
            self.root,
            {"action": "llm_plan_today"},
            actor_side="partner",
            now_iso="2026-11-26T07:35:00+08:00",
            llm_proposal_fn=lambda _c: {
                "blocks": [
                    {
                        "primitive": "casual_away",
                        "title_cn": "和店主聊新书",
                        "location_cn": "街角旧书店",
                        "start_hm": "14:20",
                        "end_hm": "15:00",
                        "effect": {
                            "verb": "SOCIAL_INTERACT",
                            "target_cn": "旧书店店主",
                            "venue_cn": "街角旧书店",
                            "note_cn": "问到新到的画册什么时候上架",
                        },
                    }
                ],
                "thought_cn": "去书店打听新书",
            },
        )
        routine.tick_daily_living_routine(self.root, now_iso="2026-11-26T14:25:00+08:00")
        t_soc = routine.tick_daily_living_routine(self.root, now_iso="2026-11-26T15:05:00+08:00")
        self.assertFalse(any(ev.startswith("social:") for ev in (t_soc.get("settled_events") or [])))
        nb_after = json.loads(nb_file.read_text(encoding="utf-8"))
        self.assertEqual(nb_after["public_life"]["cafe_resident"]["coaster_notes"], [])

        # 3. _advance_life_arc_in_state caps at 1 step/day and gates final step until goal OWNED
        _, bg = eco_view.mutate_v03_ecology_view(
            self.root,
            {
                "action": "set_savings_goal",
                "item_title": "藤编收纳篮",
                "target_cents": 4500,
                "allocated_cents": 500,
                "shared_with_partner": True,
            },
            actor_side="subject",
            now_iso="2026-11-26T15:10:00+08:00",
        )
        gid = _extract_goal_id(bg, "藤编收纳篮")
        self.assertTrue(gid, bg)
        test_state: dict[str, Any] = {
            "life_arcs": {
                "active": [
                    {
                        "arc_id": "arc_gate_test",
                        "role": "main",
                        "theme": "home_warmth",
                        "title_cn": "添置藤编收纳篮",
                        "why_cn": "整理客厅杂物",
                        "goal_id": gid,
                        "milestones": [
                            {"step_idx": 1, "title_cn": "攒钱凑够预算", "status": "active"},
                            {"step_idx": 2, "title_cn": "抱回家摆好", "status": "pending"},
                        ],
                        "current_step_idx": 1,
                        "started_date": "2026-11-26",
                        "last_advanced_date": "",
                        "last_step_completed_date": "",
                        "status": "active",
                        "progress_notes": [],
                    }
                ],
                "completed": [],
            }
        }
        r1 = routine._advance_life_arc_in_state(
            test_state,
            arc_id="arc_gate_test",
            arc_title_cn="添置藤编收纳篮",
            step_note_cn="第一步记下预算",
            complete_step=True,
            local_date="2026-11-26",
            now_iso="2026-11-26T16:00:00+08:00",
            resolved_root=self.root,
        )
        self.assertEqual(r1["done_steps"], 1)
        # Same day second call must not complete step 2
        r2 = routine._advance_life_arc_in_state(
            test_state,
            arc_id="arc_gate_test",
            arc_title_cn="添置藤编收纳篮",
            step_note_cn="同一天想跳两步",
            complete_step=True,
            local_date="2026-11-26",
            now_iso="2026-11-26T18:00:00+08:00",
            resolved_root=self.root,
        )
        self.assertEqual(r2["done_steps"], 1)
        self.assertFalse(r2["completed_arc"])

        # Next day: final step gated because goal is NOT OWNED yet
        r3 = routine._advance_life_arc_in_state(
            test_state,
            arc_id="arc_gate_test",
            arc_title_cn="添置藤编收纳篮",
            step_note_cn="还没买到先等着",
            complete_step=True,
            local_date="2026-11-27",
            now_iso="2026-11-27T18:00:00+08:00",
            resolved_root=self.root,
        )
        self.assertEqual(r3["done_steps"], 1)
        self.assertFalse(r3["completed_arc"])

    def test_05_anti_spoil_rejects_private_fields_in_available_gigs_and_economy(self) -> None:
        budget_root = instance_paths.resolve_instance_paths(self.root).life_state_root
        calls_before = int(lrb.LifeRequestBudget(budget_root).view()["utc_day_calls"] or 0)
        with self.assertRaises(planner.DailyLivingAntiSpoilError):
            planner.plan_today_with_llm(
                self.root,
                {
                    "local_date": "2026-11-26",
                    "weekday": 4,
                    "free_gaps": [{"start_hm": "19:00", "end_hm": "22:00"}],
                    "available_gigs": [
                        {
                            "gig_id": "gig_bad",
                            "title_cn": "校对零工",
                            "diary": "secret-leak",
                        }
                    ],
                },
                now_iso="2026-11-26T07:35:00+08:00",
                llm_proposal_fn=lambda _c: {"blocks": [], "thought_cn": "x"},
            )
        with self.assertRaises(planner.DailyLivingAntiSpoilError):
            planner.plan_today_with_llm(
                self.root,
                {
                    "local_date": "2026-11-26",
                    "weekday": 4,
                    "free_gaps": [{"start_hm": "19:00", "end_hm": "22:00"}],
                    "economy_snapshot": {
                        "available_balance_cents": 6000,
                        "solo_ledger": "leak",
                    },
                },
                now_iso="2026-11-26T07:35:00+08:00",
                llm_proposal_fn=lambda _c: {"blocks": [], "thought_cn": "x"},
            )
        calls_after = int(lrb.LifeRequestBudget(budget_root).view()["utc_day_calls"] or 0)
        self.assertEqual(calls_after, calls_before)


if __name__ == "__main__":
    unittest.main()
