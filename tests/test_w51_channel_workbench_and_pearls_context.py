#!/usr/bin/env python3
"""Wave 51 verification: context bridge, 36B-7 P19 privacy, workbench bridge & Ch.131/133 pearls."""

from __future__ import annotations

import json
import sys
import tempfile
import unicodedata
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from chiyo_bundle import lived_context_bridge as lcb
from components.life.scripts import v02_agency_depth_engine as ad_engine
from components.life.scripts import v03_clock_evaporation as v03_clk
from components.life.scripts import v04_elastic_play_learning as v04_epl
from components.world.scripts import v08_universal_matter as v08_matter
from components.world.scripts import world_travel_delivery as wtd


def _snapshot_tree(root: Path) -> list[tuple[str, int, int]]:
    if not root.exists():
        return []
    snap: list[tuple[str, int, int]] = []
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root).as_posix()
        st = p.lstat()
        snap.append((rel, st.st_size if p.is_file() else -1, st.st_mtime_ns))
    return snap


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def _corrupt_forget_barrier(day_root: Path) -> None:
    """Create a corrupt forget ledger so Unified Forget Barrier enters fail_closed."""
    bad = day_root / "governance" / "v02_representation_lease_forget_state.json"
    bad.parent.mkdir(parents=True, exist_ok=True)
    bad.write_text("{corrupt json", encoding="utf-8", newline="\n")


class TestW51IncubationCueUnlock(unittest.TestCase):
    """Ch.131 P03: zero-LLM cue-driven open-incubation matching & dedup."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="w51_inc_")
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_01_absent_state_and_non_matching_cues_are_strictly_zero_write(self) -> None:
        before_absent = _snapshot_tree(self.root)
        res = ad_engine.match_and_unlock_incubations_from_cues(
            self.root,
            evidence_ref="turn:t0",
            cue_texts=["今天聊了聊窗台薄荷"],
            now_iso="2026-11-27T09:00:00+08:00",
        )
        self.assertTrue(res["ok"])
        self.assertEqual(res["matched_ids"], [])
        self.assertEqual(res["unlocked_ids"], [])
        self.assertEqual(res["llm_calls"], 0)
        self.assertEqual(_snapshot_tree(self.root), before_absent)

        # Open an incubation on mint sunlight growth
        ad_engine.apply_agency_depth_mutation(
            self.root,
            {
                "action": "manage_open_incubation",
                "inc_op": "open",
                "topic": "为什么雨后书店窗台的薄荷总长得慢",
                "note_cn": "想观察日照与排水",
                "shared": True,
            },
            actor_side="subject",
            now_iso="2026-11-27T09:00:00+08:00",
        )
        before_miss = _snapshot_tree(self.root)
        miss_res = ad_engine.match_and_unlock_incubations_from_cues(
            self.root,
            evidence_ref="turn:t1",
            cue_texts=["今天下午泡了一壶乌龙茶，觉得挺舒服的"],
            now_iso="2026-11-27T10:00:00+08:00",
        )
        self.assertTrue(miss_res["ok"])
        self.assertEqual(miss_res["matched_ids"], [])
        self.assertEqual(miss_res["unlocked_ids"], [])
        self.assertEqual(miss_res["llm_calls"], 0)
        self.assertEqual(_snapshot_tree(self.root), before_miss)

    def test_02_genuine_cjk_and_ascii_cues_unlock_once_and_dedup_replays(self) -> None:
        ad_engine.apply_agency_depth_mutation(
            self.root,
            {
                "action": "manage_open_incubation",
                "inc_op": "open",
                "topic": "为什么雨后书店窗台的薄荷总长得慢",
                "shared": True,
            },
            actor_side="subject",
            now_iso="2026-11-27T09:00:00+08:00",
        )
        ad_engine.apply_agency_depth_mutation(
            self.root,
            {
                "action": "manage_open_incubation",
                "inc_op": "open",
                "topic": "tuning wooden ukulele strings cleanly",
                "shared": True,
            },
            actor_side="subject",
            now_iso="2026-11-27T09:05:00+08:00",
        )

        # Match CJK cue
        res1 = ad_engine.match_and_unlock_incubations_from_cues(
            self.root,
            evidence_ref="turn:t2",
            cue_texts=["路过旧书店时听说薄荷怕积水，窗台光照也要够"],
            now_iso="2026-11-27T11:00:00+08:00",
        )
        self.assertTrue(res1["ok"])
        self.assertEqual(len(res1["matched_ids"]), 1)
        self.assertEqual(res1["unlocked_ids"], res1["matched_ids"])
        self.assertEqual(res1["llm_calls"], 0)
        cjk_qid = res1["unlocked_ids"][0]

        proj = ad_engine.project_v02_agency_depth(self.root, has_subject_capability=True)
        inc_by_id = {row["question_id"]: row for row in proj["open_incubations"]}
        self.assertEqual(inc_by_id[cjk_qid]["status"], "ready_to_revisit")

        # Exact replay (same ref + same cue) AND same cue with new ref must NEVER re-unlock or write
        after_first = _snapshot_tree(self.root)
        replay_same = ad_engine.match_and_unlock_incubations_from_cues(
            self.root,
            evidence_ref="turn:t2",
            cue_texts=["路过旧书店时听说薄荷怕积水，窗台光照也要够"],
            now_iso="2026-11-27T11:05:00+08:00",
        )
        self.assertEqual(replay_same["matched_ids"], [])
        self.assertEqual(replay_same["unlocked_ids"], [])
        self.assertEqual(_snapshot_tree(self.root), after_first)

        replay_new_ref = ad_engine.match_and_unlock_incubations_from_cues(
            self.root,
            evidence_ref="turn:t3",
            cue_texts=["路过旧书店时听说薄荷怕积水，窗台光照也要够"],
            now_iso="2026-11-27T11:10:00+08:00",
        )
        self.assertEqual(replay_new_ref["matched_ids"], [])
        self.assertEqual(replay_new_ref["unlocked_ids"], [])
        self.assertEqual(_snapshot_tree(self.root), after_first)

        # Match ASCII cue for second incubation
        res_ascii = ad_engine.match_and_unlock_incubations_from_cues(
            self.root,
            evidence_ref="turn:t4",
            cue_texts=["Nylon ukulele strings settle after a few stretches"],
            now_iso="2026-11-27T11:20:00+08:00",
        )
        self.assertTrue(res_ascii["ok"])
        self.assertEqual(len(res_ascii["unlocked_ids"]), 1)
        self.assertNotEqual(res_ascii["unlocked_ids"][0], cjk_qid)

    def test_03_forget_barrier_fail_closed_blocks_and_stays_zero_write(self) -> None:
        ad_engine.apply_agency_depth_mutation(
            self.root,
            {
                "action": "manage_open_incubation",
                "inc_op": "open",
                "topic": "手工陶杯釉色裂纹",
                "shared": True,
            },
            actor_side="subject",
            now_iso="2026-11-27T09:00:00+08:00",
        )
        _corrupt_forget_barrier(self.root)
        before = _snapshot_tree(self.root)
        res = ad_engine.match_and_unlock_incubations_from_cues(
            self.root,
            evidence_ref="turn:t5",
            cue_texts=["今天看到了陶杯开片釉色"],
            now_iso="2026-11-27T12:00:00+08:00",
        )
        self.assertFalse(res["ok"])
        self.assertTrue(res.get("barrier_fail_closed"))
        self.assertEqual(res["matched_ids"], [])
        self.assertEqual(res["unlocked_ids"], [])
        self.assertEqual(res["llm_calls"], 0)
        self.assertEqual(_snapshot_tree(self.root), before)


class TestW51RuntimeSessionBridgeAndScene(unittest.TestCase):
    """Persistent RuntimeSessionBridge, scene inference & cache-friendly prompt blocks."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="w51_bridge_")
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_01_zero_write_read_and_autonomy_refusal_merge(self) -> None:
        before = _snapshot_tree(self.root)
        br = lcb.read_runtime_session_bridge_zero_write(self.root)
        self.assertFalse(br.workbench_mode)
        self.assertIsNone(br.parked_bookmark)
        self.assertEqual(_snapshot_tree(self.root), before)

        _write_json(
            self.root / "phone" / "autonomy_rhythm.json",
            {
                "active_locks": [
                    {
                        "lock_id": "rlock_01",
                        "topic_key": "late_night_crunch",
                        "topic_label": "深夜硬撑加班",
                        "category": "rest_boundary",
                        "stance": "REFUSED_FIRM",
                        "push_attempts": 2,
                        "reason_summary": "夜里需要休息",
                    },
                    {
                        "lock_id": "rlock_02",
                        "topic_key": "already_released",
                        "topic_label": "已解除",
                        "stance": "REFUSED_FIRM",
                        "released": True,
                    },
                ]
            },
        )
        before_merge = _snapshot_tree(self.root)
        br2 = lcb.read_runtime_session_bridge_zero_write(self.root)
        self.assertIn("late_night_crunch", br2.refused_firm_topics)
        self.assertNotIn("already_released", br2.refused_firm_topics)
        self.assertEqual(_snapshot_tree(self.root), before_merge)

    def test_02_mutate_workbench_firewall_timeout_refusal_and_barrier(self) -> None:
        res_ref = lcb.mutate_runtime_session_bridge(
            self.root,
            action="record_firm_refusal",
            topic_id="unwanted_errand",
            now_iso="2026-11-27T10:00:00+08:00",
        )
        self.assertTrue(res_ref["ok"])
        self.assertIn("unwanted_errand", res_ref["refused_firm_topics"])

        res_enter = lcb.mutate_runtime_session_bridge(
            self.root,
            action="enter_workbench",
            book_title="《植物图谱》",
            book_page=19,
            now_iso="2026-11-27T10:05:00+08:00",
        )
        self.assertTrue(res_enter["ok"])
        self.assertTrue(res_enter["workbench_mode"])
        self.assertEqual(res_enter["parked_bookmark"], ("《植物图谱》", 19))
        self.assertIn("unwanted_errand", res_enter["refused_firm_topics"])

        bridge_file = self.root / "life" / "runtime_session_bridge.json"
        raw_bytes = bridge_file.read_bytes()
        self.assertFalse(raw_bytes.startswith(b"\xef\xbb\xbf"))
        self.assertNotIn(b"\r", raw_bytes)

        # Firewall: /, \, or SECRET MUST raise and NEVER persist unsafe text
        before_bad = bridge_file.read_text(encoding="utf-8")
        for bad_summary in ("改了 /etc/hosts", r"修了 C:\secret\file", "包含 secret_token"):
            with self.assertRaisesRegex(ValueError, "SENSITIVE_WORKSPACE_PATH_OR_SECRET_FORBIDDEN"):
                lcb.mutate_runtime_session_bridge(
                    self.root,
                    action="exit_workbench",
                    clean_summary_cn=bad_summary,
                    now_iso="2026-11-27T10:10:00+08:00",
                )
        self.assertEqual(bridge_file.read_text(encoding="utf-8"), before_bad)

        res_exit = lcb.mutate_runtime_session_bridge(
            self.root,
            action="exit_workbench",
            clean_summary_cn="一起理顺了接口说明并跑完单测",
            now_iso="2026-11-27T10:15:00+08:00",
        )
        self.assertTrue(res_exit["ok"])
        self.assertFalse(res_exit["workbench_mode"])
        self.assertEqual(res_exit["result"]["resumed_bookmark"], ("《植物图谱》", 19))

        res_to = lcb.mutate_runtime_session_bridge(
            self.root,
            action="handle_model_timeout",
            now_iso="2026-11-27T10:20:00+08:00",
        )
        self.assertTrue(res_to["ok"])
        self.assertFalse(res_to["foreground_locked"])
        self.assertEqual(res_to["result"]["status"], "IDLE_GLANCE_WINDOW")
        self.assertEqual(res_to["result"]["llm_retries"], 0)

        # Forget Barrier fail-closed blocks writes
        _corrupt_forget_barrier(self.root)
        before_blocked = _snapshot_tree(self.root)
        res_blk = lcb.mutate_runtime_session_bridge(
            self.root,
            action="enter_workbench",
            now_iso="2026-11-27T10:25:00+08:00",
        )
        self.assertFalse(res_blk["ok"])
        self.assertTrue(res_blk.get("barrier_fail_closed"))
        self.assertEqual(_snapshot_tree(self.root), before_blocked)

    def test_03_infer_all_five_scenes_and_assemble_prompt_blocks(self) -> None:
        # 1. Default -> indoor_desk (zero-write)
        before_empty = _snapshot_tree(self.root)
        self.assertEqual(lcb.infer_active_scene_zero_write(self.root), "indoor_desk")
        self.assertEqual(_snapshot_tree(self.root), before_empty)

        # 2. in_room_copresence via life/co_presence.json (suppressed on remote channel!)
        _write_json(
            self.root / "life" / "co_presence.json",
            {"state": "OPEN", "session_id": "cps_demo01", "mode": "attached"},
        )
        self.assertEqual(lcb.infer_active_scene_zero_write(self.root), "in_room_copresence")
        self.assertEqual(
            lcb.infer_active_scene_zero_write(self.root, active_channel="weixin:partner"),
            "indoor_desk",
        )

        # 3. outdoor_street via active stroll
        wtd.start_walking_together(
            self.root, "home", "old_bookshop", now_iso="2026-11-27T11:00:00+08:00"
        )
        self.assertEqual(lcb.infer_active_scene_zero_write(self.root), "outdoor_street")

        # 4. private_intimate when adult gate open + ACTIVE permit + local + no NPC
        _write_json(
            self.root / "phone" / "adult_intimacy.json",
            {
                "gate": {
                    "adult_confirmed": True,
                    "feature_enabled": True,
                    "deploy_tier_cap": "SUGGESTIVE",
                },
                "permit": {"state": "ACTIVE", "effective_tier": "SUGGESTIVE"},
                "space": {"place": "卧室", "door_closed": True, "curtains_closed": True, "third_party_present": False},
            },
        )
        self.assertEqual(lcb.infer_active_scene_zero_write(self.root), "private_intimate")
        # Remote channel never yields private_intimate
        self.assertNotEqual(
            lcb.infer_active_scene_zero_write(self.root, active_channel="telegram:u1"),
            "private_intimate",
        )

        # 5. workbench_collab takes precedence when active
        lcb.mutate_runtime_session_bridge(
            self.root, action="enter_workbench", now_iso="2026-11-27T11:10:00+08:00"
        )
        self.assertEqual(lcb.infer_active_scene_zero_write(self.root), "workbench_collab")

        # Prompt block assembly keeps static prefix first and dynamic situation last
        for scene_key in lcb.SCENE_EXTRA_TOOLS:
            tools = lcb.visible_tools_for_scene(scene_key)
            self.assertLessEqual(len(tools), 8)
            blocks = lcb.assemble_turn_prompt_blocks(
                soul_core="SOUL_CORE",
                base_tools_schema="BASE_SCHEMA",
                scene=scene_key,
                scene_tools_schema="SCENE_SCHEMA",
                dynamic_three_line_situation="DYN_TAIL",
            )
            self.assertEqual(
                [b[0] for b in blocks],
                [
                    "prefix_static_soul",
                    "prefix_static_base_tools",
                    "mid_scene_tools",
                    "tail_dynamic_situation",
                ],
            )
            self.assertEqual(blocks[0][1], "SOUL_CORE")
            self.assertEqual(blocks[3][1], "DYN_TAIL")
            self.assertIn(tools[0], blocks[2][1])


class TestW51ChannelWorkbenchCopresenceAndP19(unittest.TestCase):
    """Channel boundary, workbench focus, offline copresence & 36B-7 P19 suppression."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="w51_ctx_")
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_01_empty_unbootstrapped_root_stays_calm_silent_even_with_remote_channel(self) -> None:
        cold = self.root / "never_created"
        bd = lcb.measure_context_budget_breakdown(
            cold, active_channel="weixin:chat_01", now_iso="2026-11-27T12:00:00+08:00"
        )
        self.assertTrue(bd["calm_silent"])
        self.assertEqual(bd["total_chars"], 0)
        self.assertFalse(cold.exists())

        empty_existing = self.root / "empty_existing"
        empty_existing.mkdir()
        before = _snapshot_tree(empty_existing)
        bd2 = lcb.measure_context_budget_breakdown(
            empty_existing, cfg={}, active_channel="qqbot:chat_02", now_iso="2026-11-27T12:00:00+08:00"
        )
        self.assertTrue(bd2["calm_silent"])
        self.assertEqual(bd2["total_chars"], 0)
        bd2_default = lcb.measure_context_budget_breakdown(
            empty_existing, active_channel="qqbot:chat_02", now_iso="2026-11-27T12:00:00+08:00"
        )
        self.assertTrue(bd2_default["calm_silent"])
        self.assertEqual(bd2_default["total_chars"], 0)
        self.assertEqual(_snapshot_tree(empty_existing), before)

    def test_02_remote_channel_boundary_and_workbench_focus_trim_domestic_trivia(self) -> None:
        _write_json(
            self.root / "phone" / "autonomy_rhythm.json",
            {
                "active_locks": [
                    {
                        "lock_id": "rlock_keep",
                        "topic_key": "no_all_nighter",
                        "topic_label": "通宵赶工",
                        "category": "rest_boundary",
                        "stance": "REFUSED_FIRM",
                        "push_attempts": 1,
                        "reason_summary": "晚上得按时睡",
                    }
                ]
            },
        )
        _write_json(
            self.root / "phone" / "everyday_desires.json",
            {
                "retained_concerns": [
                    {
                        "concern_id": "c1",
                        "summary": "想买一块青苔色杯垫",
                        "status": "active",
                    }
                ]
            },
        )
        _write_json(
            self.root / "phone" / "wardrobe.json",
            {"homewear": {"style": "米白针织衫"}, "updated_at": "2026-11-27T08:00:00+08:00"},
        )
        cfg = {"day_root": str(self.root), "phone": {"enabled": False, "private_artifacts": True}}

        before = _snapshot_tree(self.root)
        bd_remote = lcb.measure_context_budget_breakdown(
            self.root,
            cfg=cfg,
            active_channel="weixin:partner_dm",
            now_iso="2026-11-27T12:00:00+08:00",
        )
        self.assertFalse(bd_remote["calm_silent"])
        self.assertIn("沟通渠道边界（远程消息）", bd_remote["rendered_text"])
        self.assertIn("米白针织衫", bd_remote["rendered_text"])
        self.assertEqual(_snapshot_tree(self.root), before)

        # Enter persistent workbench mode -> bookmark surfaced, firm refusal kept, domestic trivia trimmed
        lcb.mutate_runtime_session_bridge(
            self.root,
            action="enter_workbench",
            book_title="《海风手记》",
            book_page=12,
            now_iso="2026-11-27T12:05:00+08:00",
        )
        before_wb = _snapshot_tree(self.root)
        bd_wb = lcb.measure_context_budget_breakdown(
            self.root, cfg=cfg, now_iso="2026-11-27T12:10:00+08:00"
        )
        self.assertIn("并肩工作台模式（workbench_collab）", bd_wb["rendered_text"])
        self.assertIn("《海风手记》第12页", bd_wb["rendered_text"])
        self.assertIn("通宵赶工", bd_wb["rendered_text"])
        self.assertNotIn("米白针织衫", bd_wb["rendered_text"])
        self.assertEqual(bd_wb["per_section_chars"].get("anchor_line", 0), 0)
        self.assertEqual(bd_wb["per_section_chars"].get("desires_line", 0), 0)
        self.assertEqual(_snapshot_tree(self.root), before_wb)

    def test_03_offline_copresence_merge_and_36b7_p19_strict_suppression(self) -> None:
        # Offline co-presence via life/co_presence.json (no HTTP!)
        _write_json(
            self.root / "life" / "co_presence.json",
            {"state": "OPEN", "session_id": "cps_room_01", "mode": "attached"},
        )
        _write_json(
            self.root / "phone" / "adult_intimacy.json",
            {
                "gate": {
                    "adult_confirmed": True,
                    "feature_enabled": True,
                    "deploy_tier_cap": "SUGGESTIVE",
                },
                "permit": {"state": "ACTIVE", "effective_tier": "SUGGESTIVE"},
                "space": {
                    "place": "卧室",
                    "door_closed": True,
                    "curtains_closed": True,
                    "third_party_present": False,
                },
            },
        )
        _write_json(
            self.root / "body" / "v08_composable_body_pack.json",
            {
                "packs": {
                    "menstrual_cycle": {
                        "enabled": True,
                        "current_feeling_cn": "小腹微沉想多喝热水",
                    },
                    "nocturnal_emission": {
                        "enabled": True,
                        "pending_garment_care": True,
                        "garment_label_cn": "换下的睡裤待洗",
                    },
                }
            },
        )
        cfg = {"day_root": str(self.root), "phone": {"enabled": False, "private_artifacts": True}}

        # Without NPC: offline copresence + intimacy + composable body all visible for subject
        bd_priv = lcb.measure_context_budget_breakdown(
            self.root, cfg=cfg, now_iso="2026-11-27T13:00:00+08:00"
        )
        self.assertIn("伴侣同屋在场", bd_priv["rendered_text"])
        self.assertIn("36B成年亲密边界", bd_priv["rendered_text"])
        self.assertIn("身体照料", bd_priv["rendered_text"])

        # Case A: NPC present via living-town active encounter -> 36B-7 P19 suppresses BOTH!
        _write_json(
            self.root / "world" / "v05_living_town.json",
            {
                "state_exists": True,
                "active_npc_encounter": {
                    "npc_id": "shopkeeper_lin",
                    "npc_name": "林店主",
                    "status": "active",
                    "active": True,
                },
            },
        )
        before_p19 = _snapshot_tree(self.root)
        bd_npc_town = lcb.measure_context_budget_breakdown(
            self.root, cfg=cfg, now_iso="2026-11-27T13:05:00+08:00"
        )
        self.assertNotIn("36B成年亲密边界", bd_npc_town["rendered_text"])
        self.assertNotIn("身体照料", bd_npc_town["rendered_text"])
        self.assertNotIn("小腹微沉", bd_npc_town["rendered_text"])
        self.assertNotIn("换下的睡裤", bd_npc_town["rendered_text"])
        self.assertEqual(bd_npc_town["per_section_chars"].get("v08_body_line", 0), 0)
        self.assertEqual(bd_npc_town["per_section_chars"].get("intimacy_line", 0), 0)
        self.assertEqual(_snapshot_tree(self.root), before_p19)

        # Case B: NPC present via unified copresence snapshot -> 36B-7 P19 suppresses BOTH!
        (self.root / "world" / "v05_living_town.json").unlink()
        with mock.patch.object(
            lcb,
            "_read_unified_copresence_zero_write",
            return_value={"active": True, "presence": "beside_at_desk", "npc_present": True, "npc_name": "邻居访客"},
        ):
            bd_npc_cp = lcb.measure_context_budget_breakdown(
                self.root, cfg=cfg, now_iso="2026-11-27T13:10:00+08:00"
            )
            self.assertNotIn("36B成年亲密边界", bd_npc_cp["rendered_text"])
            self.assertNotIn("身体照料", bd_npc_cp["rendered_text"])


class TestW51OutlinePearlsBudgetAndHygiene(unittest.TestCase):
    """Ch.133/67/132/clock/fabric/stroll/ring outline pearls, budget cap & strict hygiene."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="w51_pearls_")
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_01_ch133_experiments_and_private_two_phrasings_privacy(self) -> None:
        v04_epl.apply_elastic_play_mutation(
            self.root,
            {
                "action": "propose_or_respond_experiment",
                "exp_op": "propose",
                "title": "明信片开头",
                "original_snippet": "今天风大，海面发白",
                "candidate_snippet": "潮声盖过街口风铃",
            },
            actor_side="subject",
            now_iso="2026-11-27T09:00:00+08:00",
        )
        v04_epl.apply_elastic_play_mutation(
            self.root,
            {
                "action": "save_two_phrasings",
                "context_note": "约散步",
                "phrasing_a": "晚点要不要去吹吹风",
                "phrasing_b": "收工后一起绕巷口走一圈",
                "chosen": "undecided",
            },
            actor_side="subject",
            now_iso="2026-11-27T09:05:00+08:00",
        )
        v04_epl.apply_elastic_play_mutation(
            self.root,
            {
                "action": "play_temporary_game",
                "game_op": "start",
                "game_kind": "word_chain",
            },
            actor_side="subject",
            now_iso="2026-11-27T09:10:00+08:00",
        )
        cfg_sub = {"day_root": str(self.root), "phone": {"enabled": False, "private_artifacts": True}}
        before = _snapshot_tree(self.root)
        bd_sub = lcb.measure_context_budget_breakdown(
            self.root, cfg=cfg_sub, now_iso="2026-11-27T09:15:00+08:00"
        )
        self.assertIn("[原版:今天风大，海面发白 | 试看:潮声盖过街口风铃]", bd_sub["rendered_text"])
        self.assertIn("私下两版措辞", bd_sub["rendered_text"])
        self.assertIn("晚点要不要去吹吹风", bd_sub["rendered_text"])
        self.assertIn("word_chain", bd_sub["rendered_text"])
        self.assertEqual(_snapshot_tree(self.root), before)

        # Partner view (include_private=False) MUST NEVER leak private_two_phrasings
        raw_v04 = json.loads((self.root / "phone" / "v04_elastic_play.json").read_text(encoding="utf-8"))
        partner_line = lcb._format_v04_neighborhood_and_elastic(
            v04_nb=None, v04_ep=raw_v04, include_private=False
        )
        self.assertIsNotNone(partner_line)
        self.assertIn("[原版:今天风大，海面发白 | 试看:潮声盖过街口风铃]", partner_line or "")
        self.assertNotIn("私下两版措辞", partner_line or "")
        self.assertNotIn("晚点要不要去吹吹风", partner_line or "")

    def test_02_matter_corkboard_clock_fabric_stroll_and_ring_pearls(self) -> None:
        # 1. Matter space: habitual slot, not_at_believed_spot, water_smudged, fabric_snapshot, corkboard
        v08_matter.pin_corkboard_card(
            self.root, "card_sea_glass_01", now_iso="2026-11-27T09:00:00+08:00"
        )
        ms_path = self.root / "world" / "v08_matter_space.json"
        ms_doc = json.loads(ms_path.read_text(encoding="utf-8"))
        objs = ms_doc.get("matter_objects") or ms_doc.get("objects") or {}
        if isinstance(objs, dict):
            objs["ceramic_mug"] = {
                "object_id": "ceramic_mug",
                "label_cn": "粗陶杯",
                "kind": "vessel",
                "parent_id": "study_desk",
                "zone_id": "study_desk",
                "preferred_home_slot": "study_desk",
                "consecutive_returns": 4,
                "is_habitual_slot": True,
                "visibility": "shared",
            }
            objs["rain_postcard"] = {
                "object_id": "rain_postcard",
                "label_cn": "窗台明信片",
                "kind": "paper",
                "parent_id": "window_sill",
                "zone_id": "window_sill",
                "water_smudged": True,
                "visibility": "shared",
            }
            objs["lost_keychain"] = {
                "object_id": "lost_keychain",
                "label_cn": "黄铜钥匙扣",
                "kind": "keepsake",
                "parent_id": "secret_coat_pocket",
                "zone_id": "secret_coat_pocket",
                "last_miss_parent": "home_desk",
                "preferred_home_slot": "home_desk",
                "not_at_believed_spot": True,
                "visibility": "shared",
            }
            ms_doc["matter_objects"] = objs
        ms_doc["fabric_snapshot"] = {
            "sunbeam_zone": "window_sill",
            "nightlight_auto_on": True,
            "updated_at": "2026-11-27T09:10:00+08:00",
        }
        _write_json(ms_path, ms_doc)

        # 2. v03_clock_state.json: 1 active + 1 expired evaporable thought + 1 glitch
        v03_clk.apply_v03_clock_action(
            self.root,
            {
                "action": "record_evaporable",
                "domain_kind": "fleeting_thought",
                "text": "窗外云影走得好快",
                "ttl_seconds": 1800,
            },
            now_iso="2026-11-27T09:00:00+08:00",
        )
        v03_clk.apply_v03_clock_action(
            self.root,
            {
                "action": "record_evaporable",
                "domain_kind": "fleeting_thought",
                "text": "已经过期的旧念头",
                "ttl_seconds": 60,
            },
            now_iso="2026-11-27T08:00:00+08:00",
        )
        v03_clk.apply_v03_clock_action(
            self.root,
            {
                "action": "trigger_everyday_glitch",
                "glitch_kind": "spilled_water_wipe_desk",
                "surface_id": "study_desk",
                "wiped_clean": True,
            },
            now_iso="2026-11-27T09:05:00+08:00",
        )

        # 3. Active companionship stroll
        wtd.start_walking_together(
            self.root, "home", "seaside_path", now_iso="2026-11-27T09:08:00+08:00"
        )

        # 4. Ring unlock edge_hint_cn
        _write_json(
            self.root / "world" / "world_ring_unlocks.json",
            {
                "schema": "world.ring_unlocks.v1",
                "revision": 1,
                "days_lived": 2,
                "places": {
                    "old_lighthouse": {
                        "place_id": "old_lighthouse",
                        "name_cn": "旧灯塔",
                        "ring_tier": 2,
                        "unlocked": False,
                        "edge_hint_cn": "海岸线尽头隐约露出白色灯塔尖",
                    }
                },
            },
        )

        cfg = {"day_root": str(self.root), "phone": {"enabled": False, "private_artifacts": True}}
        before = _snapshot_tree(self.root)
        bd = lcb.measure_context_budget_breakdown(
            self.root, cfg=cfg, now_iso="2026-11-27T09:15:00+08:00"
        )
        txt = bd["rendered_text"]
        self.assertLessEqual(bd["total_chars"], lcb.MAX_LIVED_CONTEXT_CHARS)
        self.assertEqual(lcb.MAX_LIVED_CONTEXT_CHARS, 2800)
        self.assertIn("记忆落空:黄铜钥匙扣(不在home_desk原位)", txt)
        self.assertNotIn("secret_coat_pocket", txt)
        self.assertIn("顺手老位:粗陶杯", txt)
        self.assertIn("软木板钉卡:card_sea_glass_01", txt)
        self.assertIn("屋光流转:日光落window_sill/夜灯微亮", txt)
        self.assertIn("雨渍微晕:窗台明信片", txt)
        self.assertIn("窗外云影走得好快", txt)
        self.assertNotIn("已经过期的旧念头", txt)
        self.assertIn("洒水擦桌", txt)
        self.assertIn("并肩散步中(往seaside_path)", txt)
        self.assertIn("远圈隐约:海岸线尽头隐约露出白色灯塔尖", txt)
        self.assertEqual(_snapshot_tree(self.root), before)

    def test_03_priority4_pearls_never_evict_high_priority_safety_under_2800_budget(self) -> None:
        self.assertEqual(lcb.MAX_LIVED_CONTEXT_CHARS, 2800)
        self.assertIn("outline_pearls_line", lcb._FLAVOR_SECTION_NAMES)
        ranked = lcb._rank_middle_sections_by_situation(
            [
                ("outline_pearls_line", "- 细微流转与边角线索：软木板钉卡:c1"),
                ("v02_deep_line", "- 深度自主：偏好已稳定"),
                ("autonomy_line", "- 自主边界：拒绝熬夜"),
                ("channel_boundary_line", "- 沟通渠道边界（远程消息）：远程联络"),
            ],
            clean_incoming="你好",
        )
        names = [n for n, _ in ranked]
        self.assertEqual(names[0], "autonomy_line")
        self.assertEqual(names[1], "channel_boundary_line")
        self.assertEqual(names[-1], "outline_pearls_line")

    def test_04_strict_hygiene_across_all_owned_files(self) -> None:
        owned_files = (
            REPO_ROOT / "components" / "life" / "scripts" / "v02_agency_depth_engine.py",
            REPO_ROOT / "chiyo_bundle" / "lived_context_bridge.py",
            Path(__file__).resolve(),
        )
        lcb_forbidden = (
            "\u5979",
            "\u4ed6",
            "\u5343\u4ee3",
            "\u5176\u4ed6",
            "\u4ed6\u4eec",
        )
        all_forbidden = ("\u5979", "\u4ed6", "\u5343\u4ee3")
        non_veg = (
            "\u732a\u8089",
            "\u725b\u8089",
            "\u9e21\u8089",
            "\u7f8a\u8089",
            "\u9c7c\u8089",
            "\u57f9\u6839",
            "\u706b\u817f",
            "\u725b\u6392",
            "\u523a\u8eab",
            "\u6392\u9aa8",
        )

        for fpath in owned_files:
            raw = fpath.read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), f"BOM found in {fpath.name}")
            self.assertNotIn(b"\r", raw, f"CR found in {fpath.name}")
            text = raw.decode("utf-8")
            for ch in text:
                self.assertNotEqual(
                    unicodedata.category(ch),
                    "So",
                    f"Emoji/So char {ch!r} found in {fpath.name}",
                )
            check_tokens = lcb_forbidden if fpath.name == "lived_context_bridge.py" else all_forbidden
            for tok in check_tokens:
                self.assertNotIn(tok, text, f"Forbidden token {tok!r} in {fpath.name}")
            for meat in non_veg:
                self.assertNotIn(meat, text, f"Non-veg term {meat!r} in {fpath.name}")


if __name__ == "__main__":
    unittest.main()
