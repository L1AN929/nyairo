#!/usr/bin/env python3
"""Wave 34A & 34B tests for selective archive-consultation gating in hermes_plugin
and bounded inquiry / >14d fuzzy recall projection in lived_context_bridge.

Covers:
1. ``chiyo_phone(action="today")`` (and non-archive actions ``day_timeline``, ``claims``,
   ``claim_slot``, ``v02_honest_ux``, ``v08_emergent_echoes``) NEVER unlocks >14d exact dates.
2. ``chiyo_phone(action="diary_read", topic="...")`` unlocks ONLY the matching >14d item
   with ``[刚翻过旧手账]``, leaving sibling >14d items fuzzy (RANGE/GIST) and mapping
   ``*album* -> 旧相册``, ``ledger_history -> 旧账本``, remaining archive actions -> ``旧记录``.
3. Unified Forget Barrier (V-C seal, RLF hold, ``fail_closed``) refuses unlock even when
   explicitly queried; ``mark_turn_consulted_archive(session_id)`` stays backward-compatible.
4. Wave 34A ``_format_v05_living_town_and_spark`` / ``build_lived_context`` surfaces ``<= 2``
   active ``OPEN``/``INVESTIGATING`` bounded inquiries (``<= 48`` chars each) formatted as
   ``正在琢磨:「{question}」(已攒{n}条线索)``, zero-write and forget-barrier gated.
5. Wave 34B ``lived_context_bridge`` recall projection / fallback scrubs exact ``YYYY-MM-DD``
   and ``X月Y日`` from >14d unconsulted memories while showing ``刚翻过旧手账`` only when
   matching archive refs/topics are supplied.
6. Strict hygiene & ceiling invariants: ``MAX_LIVED_CONTEXT_CHARS == 2800``, zero disk writes,
   ``llm_calls == 0``, pure LF, UTF-8 without BOM, zero ``unicode.So``, zero forbidden pronouns.
"""
from __future__ import annotations

import dataclasses
import hashlib
import json
import os
import sys
import tempfile
import types
import unicodedata
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import Mock, patch

REPO_ROOT = Path(__file__).resolve().parents[1]
for _entry in (
    str(REPO_ROOT),
    str(REPO_ROOT / "chiyo_bundle"),
    str(REPO_ROOT / "components"),
    str(REPO_ROOT / "components" / "native" / "src"),
    str(REPO_ROOT / "components" / "life" / "scripts"),
    str(REPO_ROOT / "components" / "world" / "scripts"),
    str(REPO_ROOT / "components" / "phone"),
    str(REPO_ROOT / "vendor" / "hermes"),
):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

import chiyo_bundle.hermes_plugin as hermes_plugin  # noqa: E402
import chiyo_bundle.lived_context_bridge as lcb  # noqa: E402
from components.life.scripts import v02_agency_depth_engine as ade  # noqa: E402
from components.life.scripts import v02_recall_projection as v02_rp  # noqa: E402
from components.life.scripts import v02_representation_lease_forget as rlf  # noqa: E402

NOW_ISO = "2026-11-25T15:00:00+08:00"
NS = types.SimpleNamespace


@dataclasses.dataclass(frozen=True)
class _FakeMemoryObj:
    object_id: str
    text: str
    valid_from: str
    event_id: str
    uncertainty: str = "NONE"
    clarity: str = ""
    attribution_mode: str = ""
    reconstructed_from_archive: bool = False
    is_verbatim_quote: bool = False
    source_event_ids: tuple[str, ...] = ()
    source_refs: tuple[str, ...] = ()


def _make_mem(
    obj_id: str,
    text: str,
    *,
    valid_from: str,
    event_id: str,
    source_refs: tuple[str, ...] = (),
) -> _FakeMemoryObj:
    return _FakeMemoryObj(
        object_id=obj_id,
        text=text,
        valid_from=valid_from,
        event_id=event_id,
        source_event_ids=(event_id,),
        source_refs=source_refs or (event_id,),
    )


def _snapshot_tree(root: Path) -> dict[str, tuple[int, str]]:
    if not root.exists():
        return {}
    snap: dict[str, tuple[int, str]] = {}
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root).as_posix()
        if p.is_file() and not p.is_symlink():
            snap[rel] = (int(p.stat().st_size), hashlib.sha256(p.read_bytes()).hexdigest())
        else:
            snap[rel] = (0, "dir")
    return snap


def _cfg_for(day_root: Path, *, private: bool = True) -> dict[str, Any]:
    return {
        "memory": True,
        "cli_owner": True,
        "local_owner_uid": os.getuid() if hasattr(os, "getuid") else None,
        "day_root": str(day_root),
        "phone": {
            "enabled": False,
            "day_root": str(day_root),
            "profile_home": str(day_root),
            "private_artifacts": private,
        },
    }


class TestW34BHermesArchiveConsultGate(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="w34b-hermes-")
        self.base = Path(self._tmp.name)
        self.day_root = self.base / "day"
        (self.day_root / "phone").mkdir(parents=True, exist_ok=True)
        self.hermes_home = self.base / "hermes_home"
        self.hermes_home.mkdir(parents=True, exist_ok=True)
        hermes_plugin.clear_session_auth_context()

    def tearDown(self) -> None:
        hermes_plugin.clear_session_auth_context()
        self._tmp.cleanup()

    def _build_engine_harness(self, memories: list[Any], *, session_id: str = "sess-w34b"):
        resolver_calls: list[dict[str, Any]] = []

        def fake_resolver(**kwargs: Any):
            resolver_calls.append(dict(kwargs))
            return list(memories)

        bridge_mock = Mock()
        bridge_mock.write_user_event.side_effect = [
            {"status": "inserted", "event_id": f"ev-turn-{idx}"} for idx in range(1, 30)
        ]
        projection = NS(
            controls=0,
            healthy=True,
            recalls=lambda objs: (list(objs), []),
            active_corrections=lambda: [],
        )
        svc = NS(
            memory=True,
            owner="owner-w34b",
            binding={"conversation_id": "conv-w34b"},
            supply_subject="subj-w34b",
            form_evidence=Mock(),
            native=NS(
                world_body=None,
                _life_supply_client=object(),
                m37_bridge=bridge_mock,
                m37_resolver=fake_resolver,
                memory_controls=NS(projection=lambda: projection),
            ),
            life_wrapper=None,
        )
        engine = hermes_plugin.ChiyoContextEngine()
        engine._authorized = True
        engine._service = svc
        engine._platform = "cli"
        engine._session_id = session_id
        return engine, resolver_calls

    def test_01_action_allowlist_source_mapping_and_today_never_unlocks(self) -> None:
        removed_non_archive = (
            "today",
            "day_timeline",
            "claims",
            "claim_slot",
            "v02_honest_ux",
            "v08_emergent_echoes",
        )
        for non_arch in removed_non_archive:
            self.assertNotIn(non_arch, hermes_plugin._ARCHIVE_CONSULT_PHONE_ACTIONS)
            self.assertFalse(hermes_plugin._is_phone_archive_consult_action({"action": non_arch}))

        expected_archive_actions = {
            "notes": "旧手账",
            "diary": "旧手账",
            "diary_read": "旧手账",
            "album": "旧相册",
            "camera_album": "旧相册",
            "gallery_album": "旧相册",
            "album_image": "旧相册",
            "ledger_history": "旧账本",
            "references": "旧记录",
            "reading": "旧记录",
            "reading_material": "旧记录",
            "reading_state": "旧记录",
            "projects": "旧记录",
            "work_context": "旧记录",
            "work_version": "旧记录",
            "desk_notes": "旧记录",
            "home_keepsakes": "旧记录",
            "home_letters": "旧记录",
            "v02_recall_projection": "旧记录",
            "v02_common_ground": "旧记录",
        }
        self.assertEqual(
            set(hermes_plugin._ARCHIVE_CONSULT_PHONE_ACTIONS),
            set(expected_archive_actions.keys()),
        )
        for act, expected_src in expected_archive_actions.items():
            self.assertTrue(hermes_plugin._is_phone_archive_consult_action({"action": act}))
            self.assertEqual(hermes_plugin._archive_source_cn_for_phone_action(act), expected_src)

        mem_beach = _make_mem(
            "cand#evt_beach",
            '2026-10-03T14:32:00+08:00 10月3日 在海岬灯塔散步时说「等初冬再来看海鸥」',
            valid_from="2026-10-03T14:32:00+08:00",
            event_id="evt_beach",
        )
        engine, resolver_calls = self._build_engine_harness([mem_beach], session_id="sess-today")
        cfg = _cfg_for(self.day_root, private=True)

        with (
            patch("chiyo_bundle.hermes_plugin.configuration", return_value=(self.hermes_home, cfg)),
            patch("chiyo_bundle.presence.presence_context", return_value=""),
            patch("chiyo_bundle.lived_context_bridge.render_lived_companion_context", return_value=""),
            patch("chiyo_bundle.lived_context_bridge.consume_ephemeral_turn_hint", return_value=""),
            patch("chiyo_bundle.hermes_plugin.write_status_evidence", return_value=None),
            patch("app.m3.classify_intent", return_value=("P1", "test")),
        ):
            for non_arch in removed_non_archive:
                gate_out = hermes_plugin.memory_tool_gate(
                    "chiyo_phone",
                    {"action": non_arch},
                    session_id="sess-today",
                    platform="cli",
                )
                self.assertIsNone(gate_out)
                self.assertFalse(engine._turn_consulted_archive)

            msgs = [
                {"role": "user", "content": "海岬灯塔散步是10月哪一天？"},
                {
                    "role": "assistant",
                    "tool_calls": [
                        {
                            "function": {
                                "name": "chiyo_phone",
                                "arguments": json.dumps({"action": "today"}),
                            }
                        },
                        {
                            "function": {
                                "name": "chiyo_phone",
                                "arguments": json.dumps({"action": "day_timeline"}),
                            }
                        },
                    ],
                },
                {"role": "tool", "content": "{}"},
            ]
            selected = engine.select_context(msgs, incoming_message=msgs[0])
            injected = selected[0]["content"]
            self.assertFalse(engine._turn_consulted_archive)
            self.assertFalse(resolver_calls[-1]["consulted_archive"])
            self.assertIn("大概记得", injected)
            self.assertNotIn("2026-10-03", injected)
            self.assertNotIn("10月3日", injected)
            self.assertNotIn("14:32", injected)
            self.assertNotIn("等初冬再来看海鸥", injected)
            self.assertNotIn("[刚翻过", injected)

    def test_02_selective_diary_album_ledger_unlock_only_matching_entry_and_legacy_compat(self) -> None:
        mem_beach = _make_mem(
            "cand#evt_beach",
            '2026-10-03T14:32:00+08:00 10月3日 在海岬灯塔散步时说「等初冬再来看海鸥」',
            valid_from="2026-10-03T14:32:00+08:00",
            event_id="evt_beach",
            source_refs=("art_photo_lighthouse",),
        )
        mem_cafe = _make_mem(
            "cand#evt_cafe",
            '2026-10-08T16:20:00+08:00 10月8日 在街角咖啡屋吃蓝莓派时说「酸甜刚好」',
            valid_from="2026-10-08T16:20:00+08:00",
            event_id="evt_cafe",
        )
        mem_ancient = _make_mem(
            "cand#evt_ancient",
            '2025-05-12T11:05:00+08:00 5月12日 在旧书摊躲雨买旧诗集说「封皮很别致」',
            valid_from="2025-05-12T11:05:00+08:00",
            event_id="evt_ancient",
        )
        mem_recent = _make_mem(
            "cand#evt_recent",
            "2026-11-23T19:00:00+08:00 前天晚上在厨房煮南瓜浓汤",
            valid_from="2026-11-23T19:00:00+08:00",
            event_id="evt_recent",
        )
        engine, _calls = self._build_engine_harness(
            [mem_beach, mem_cafe, mem_ancient, mem_recent],
            session_id="sess-selective",
        )
        cfg = _cfg_for(self.day_root, private=True)

        with (
            patch("chiyo_bundle.hermes_plugin.configuration", return_value=(self.hermes_home, cfg)),
            patch("chiyo_bundle.presence.presence_context", return_value=""),
            patch("chiyo_bundle.lived_context_bridge.render_lived_companion_context", return_value=""),
            patch("chiyo_bundle.lived_context_bridge.consume_ephemeral_turn_hint", return_value=""),
            patch("chiyo_bundle.hermes_plugin.write_status_evidence", return_value=None),
            patch("app.m3.classify_intent", return_value=("P1", "test")),
        ):
            # 1) diary_read with topic="海岬灯塔" unlocks ONLY mem_beach with [刚翻过旧手账]
            hermes_plugin.memory_tool_gate(
                "chiyo_phone",
                {"action": "diary_read", "topic": "海岬灯塔"},
                session_id="sess-selective",
                platform="cli",
            )
            msgs_1 = [{"role": "user", "content": "海岬灯塔和街角咖啡屋分别是哪天？"}]
            sel_1 = engine.select_context(msgs_1, incoming_message=msgs_1[-1])
            inj_1 = sel_1[-1]["content"]

            self.assertIn("[刚翻过旧手账] 2026-10-03T14:32:00+08:00", inj_1)
            self.assertIn("等初冬再来看海鸥", inj_1)
            # Sibling >14d mem_cafe and >365d mem_ancient MUST stay fuzzy!
            self.assertNotIn("2026-10-08", inj_1)
            self.assertNotIn("10月8日", inj_1)
            self.assertNotIn("16:20", inj_1)
            self.assertNotIn("酸甜刚好", inj_1)
            self.assertIn("街角咖啡屋", inj_1)
            self.assertNotIn("2025-05-12", inj_1)
            self.assertNotIn("5月12日", inj_1)
            self.assertNotIn("封皮很别致", inj_1)
            self.assertIn("隐约记得", inj_1)
            # Recent <=14d memory stays spontaneous exact without archive badge
            self.assertIn("2026-11-23T19:00:00+08:00 前天晚上在厨房煮南瓜浓汤", inj_1)
            self.assertEqual(inj_1.count("[刚翻过旧手账]"), 1)

            engine.on_turn_complete(sel_1)
            self.assertFalse(engine._turn_consulted_archive)

            # 2) camera_album with artifact_id unlocks ONLY matching photo ref with [刚翻过旧相册]
            msgs_2 = [
                {"role": "user", "content": "翻相册看看灯塔那张照片"},
                {
                    "role": "assistant",
                    "tool_calls": [
                        {
                            "function": {
                                "name": "chiyo_phone",
                                "arguments": json.dumps(
                                    {"action": "camera_album", "artifact_id": "art_photo_lighthouse"}
                                ),
                            }
                        }
                    ],
                },
                {"role": "tool", "content": "{}"},
            ]
            sel_2 = engine.select_context(msgs_2, incoming_message=msgs_2[0])
            inj_2 = sel_2[0]["content"]
            self.assertIn("[刚翻过旧相册] 2026-10-03T14:32:00+08:00", inj_2)
            self.assertNotIn("2026-10-08", inj_2)
            engine.on_turn_complete(sel_2)

            # 3) ledger_history with date="2026-10-08" unlocks ONLY mem_cafe with [刚翻过旧账本]
            hermes_plugin.memory_tool_gate(
                "chiyo_phone",
                {"action": "ledger_history", "date": "2026-10-08"},
                session_id="sess-selective",
                platform="cli",
            )
            msgs_3 = [{"role": "user", "content": "查查10月的账单"}]
            sel_3 = engine.select_context(msgs_3, incoming_message=msgs_3[-1])
            inj_3 = sel_3[-1]["content"]
            self.assertIn("[刚翻过旧账本] 2026-10-08T16:20:00+08:00", inj_3)
            self.assertIn("酸甜刚好", inj_3)
            self.assertNotIn("2026-10-03", inj_3)
            self.assertNotIn("10月3日", inj_3)
            engine.on_turn_complete(sel_3)

            # 4) Backward-compatible mark_turn_consulted_archive(session_id) with user topic narrows cleanly
            hermes_plugin.mark_turn_consulted_archive("sess-selective")
            msgs_4 = [{"role": "user", "content": "还记得街角咖啡屋吃蓝莓派吗？"}]
            sel_4 = engine.select_context(msgs_4, incoming_message=msgs_4[-1])
            inj_4 = sel_4[-1]["content"]
            self.assertIn("[刚翻过旧记录] 2026-10-08T16:20:00+08:00", inj_4)
            self.assertNotIn("2026-10-03", inj_4)

    def test_03_forget_barrier_refuses_unlock_and_fails_closed(self) -> None:
        mem_sealed = _make_mem(
            "cand#evt_sealed_diary",
            '2026-10-02T15:00:00+08:00 10月2日 已撤回的私密约定「绝不可复现」',
            valid_from="2026-10-02T15:00:00+08:00",
            event_id="evt_sealed_diary",
        )
        mem_ok = _make_mem(
            "cand#evt_ok_diary",
            '2026-10-06T10:00:00+08:00 10月6日 在植物园温室画速写「蕨类新叶」',
            valid_from="2026-10-06T10:00:00+08:00",
            event_id="evt_ok_diary",
        )
        v02_rp.record_vc_revocation_seal(self.day_root, "evt_sealed_diary", revoked_at=NOW_ISO)

        barrier = hermes_plugin._load_forget_barrier_readonly_safe(self.day_root)
        # Even when explicitly querying evt_sealed_diary + matching topic, sealed item is refused!
        filtered = hermes_plugin._apply_ch131_clarity_safe(
            [mem_sealed, mem_ok],
            consulted_archive=True,
            barrier=barrier,
            now_iso=NOW_ISO,
            consulted_refs=["evt_sealed_diary", "evt_ok_diary"],
            consulted_terms=["私密约定", "植物园温室"],
            source_cn="旧手账",
            explicit_filter=True,
        )
        self.assertEqual(len(filtered), 1)
        self.assertIn("[刚翻过旧手账]", filtered[0].text)
        self.assertIn("植物园温室", filtered[0].text)
        self.assertNotIn("绝不可复现", filtered[0].text)

        # Fail-closed barrier returns [] unconditionally even with consulted_archive=True
        fc_out = hermes_plugin._apply_ch131_clarity_safe(
            [mem_ok],
            consulted_archive=True,
            barrier={"fail_closed": True, "barrier_active": True},
            now_iso=NOW_ISO,
            consulted_refs=["evt_ok_diary"],
            source_cn="旧手账",
            explicit_filter=True,
        )
        self.assertEqual(fc_out, [])


class TestW34ABoundedInquiriesAndW34BBridgeRecall(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="w34-bridge-")
        self.day_root = Path(self._tmp.name) / "day"
        (self.day_root / "phone").mkdir(parents=True, exist_ok=True)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_01_wave34a_bounded_inquiries_surface_in_town_spark_zero_write_and_barrier_safe(self) -> None:
        # 1) Open 3 bounded inquiries (1 shared INVESTIGATING w/ 2 clues, 1 private OPEN w/ 0 clues,
        #    1 shared OPEN, plus 1 CONCLUDED that must NOT appear)
        _v1, _ = ade.open_bounded_inquiry(
            self.day_root,
            question="为什么渡口木栈桥雨后总有淡淡松脂香",
            topic_tag="pier_scent",
            shared=True,
            operation_key="op_inq_1",
            now_iso="2026-11-24T10:00:00Z",
        )
        inq_1_id = _v1["inquiries"][0]["inquiry_id"]
        ade.record_inquiry_evidence(
            self.day_root,
            inquiry_id=inq_1_id,
            note="看到木匠用松木条修补过栏杆",
            source_ref="obs:pier:1",
            operation_key="op_inq_1_ev1",
            now_iso="2026-11-24T12:00:00Z",
        )
        ade.record_inquiry_evidence(
            self.day_root,
            inquiry_id=inq_1_id,
            note="旧五金铺提过上月进过一批松节油",
            source_ref="obs:pier:2",
            operation_key="op_inq_1_ev2",
            now_iso="2026-11-24T16:00:00Z",
        )

        _v2, _ = ade.open_bounded_inquiry(
            self.day_root,
            question="阁楼旧八音盒发条卡住是不是缺一颗垫圈",
            topic_tag="music_box",
            shared=False,
            operation_key="op_inq_2",
            now_iso="2026-11-25T01:00:00Z",
        )
        inq_2_id = _v2["inquiries"][0]["inquiry_id"]

        _v3, _ = ade.open_bounded_inquiry(
            self.day_root,
            question="书店门口那盆迷迭香冬天要不要挪进室内",
            topic_tag="rosemary",
            shared=True,
            operation_key="op_inq_3",
            now_iso="2026-11-25T02:00:00Z",
        )

        _v4, _ = ade.open_bounded_inquiry(
            self.day_root,
            question="已经查清的旧问题不应出现在琢磨列表",
            topic_tag="done_q",
            shared=True,
            operation_key="op_inq_4",
            now_iso="2026-11-25T03:00:00Z",
        )
        inq_4_id = _v4["inquiries"][0]["inquiry_id"]
        ade.conclude_or_stop_inquiry(
            self.day_root,
            inquiry_id=inq_4_id,
            outcome="CONCLUDED",
            conclusion="已经查清原因",
            operation_key="op_inq_4_done",
            now_iso="2026-11-25T04:00:00Z",
        )

        snap_before = _snapshot_tree(self.day_root)

        # Direct unit check on _collect_active_inquiry_cues_zero_write (<= 2 items, <= 48 chars/item)
        cues_subj = lcb._collect_active_inquiry_cues_zero_write(
            self.day_root, include_private=True, now_iso=NOW_ISO
        )
        self.assertEqual(len(cues_subj), 2)
        for c in cues_subj:
            self.assertLessEqual(len(c), 48, c)
            self.assertTrue(c.startswith("正在琢磨:「"), c)
            self.assertRegex(c, r"\(已攒\d+条线索\)$")

        # Partner view (include_private=False) skips shared=False inq_2 and surfaces the 2 shared active ones!
        cues_partner = lcb._collect_active_inquiry_cues_zero_write(
            self.day_root, include_private=False, now_iso=NOW_ISO
        )
        self.assertEqual(len(cues_partner), 2)
        self.assertTrue(any("渡口木栈桥" in c and "(已攒2条线索)" in c for c in cues_partner), cues_partner)
        self.assertTrue(all("八音盒" not in c for c in cues_partner), cues_partner)
        self.assertTrue(all("已经查清的旧问题" not in c for c in cues_partner), cues_partner)

        # Full build_lived_context render: zero disk writes, <= 2800 chars, surfaces inquiry cues
        ctx_full = lcb.build_lived_context(
            self.day_root,
            incoming_text="最近在琢磨什么小疑问吗？",
            now_iso=NOW_ISO,
        )
        self.assertEqual(_snapshot_tree(self.day_root), snap_before)
        self.assertLessEqual(len(ctx_full), lcb.MAX_LIVED_CONTEXT_CHARS)
        self.assertIn("正在琢磨:「", ctx_full)
        self.assertNotIn("已经查清的旧问题", ctx_full)

        # Seal inq_2_id via V-C watermark -> hidden immediately with zero writes on read
        v02_rp.record_vc_revocation_seal(self.day_root, inq_2_id, revoked_at=NOW_ISO)
        snap_sealed = _snapshot_tree(self.day_root)
        ctx_after_seal = lcb.build_lived_context(
            self.day_root,
            incoming_text="最近在琢磨什么？",
            now_iso=NOW_ISO,
        )
        self.assertEqual(_snapshot_tree(self.day_root), snap_sealed)
        self.assertNotIn("八音盒", ctx_after_seal)
        self.assertIn("正在琢磨:「为什么渡口木栈桥雨后总有淡淡松脂香」(已攒2条线索)", ctx_after_seal)

    def test_02_wave34b_bridge_recall_fallback_scrubs_exact_dates_and_honors_archive_refs(self) -> None:
        # 1) Seed v02_recall_projection_state.json with two >14d memories containing YYYY-MM-DD and X月Y日
        v02_rp.record_episodic_trace(
            self.day_root,
            memory_id="mem_oct_lighthouse",
            topic="海岬看灯塔写生",
            exact_detail='2026-10-12 10月12日 15:20 在海岬看灯塔写生说「海风把画纸吹翻了」',
            gist_summary='2026-10-12 10月12日 在海岬看灯塔写生',
            occurred_at="2026-10-12T15:20:00+08:00",
            emotional_salience=0.60,
            shared=True,
            now_iso=NOW_ISO,
        )
        v02_rp.record_episodic_trace(
            self.day_root,
            memory_id="mem_oct_tea",
            topic="茶铺买焙火乌龙",
            exact_detail='2026-10-18 10月18日 14:10 去茶铺买焙火乌龙说「留半罐冬天喝」',
            gist_summary='2026-10-18 10月18日 去茶铺买焙火乌龙',
            occurred_at="2026-10-18T14:10:00+08:00",
            emotional_salience=0.60,
            shared=True,
            now_iso=NOW_ISO,
        )

        snap_before = _snapshot_tree(self.day_root)

        # Without archive consultation: BOTH >14d items strip YYYY-MM-DD / X月Y日 / HH:MM / quotes!
        ctx_spont = lcb.build_lived_context(
            self.day_root,
            incoming_text="还记得十月去哪逛过吗",
            now_iso=NOW_ISO,
        )
        self.assertEqual(_snapshot_tree(self.day_root), snap_before)
        self.assertLessEqual(len(ctx_spont), lcb.MAX_LIVED_CONTEXT_CHARS)
        self.assertIn("2026年10月中旬前后", ctx_spont)
        self.assertIn("海岬看灯塔", ctx_spont)
        self.assertIn("茶铺买焙火乌龙", ctx_spont)
        for leaked in ("2026-10-12", "10月12日", "15:20", "2026-10-18", "10月18日", "14:10", "海风把画纸吹翻了", "刚翻过"):
            self.assertNotIn(leaked, ctx_spont, f"spontaneous context leaked {leaked!r}: {ctx_spont}")

        # With consulted_archive_topics=["海岬看灯塔"] (diary_read -> 旧手账):
        # ONLY mem_oct_lighthouse gets 刚翻过旧手账 + exact detail, while mem_oct_tea stays scrubbed RANGE!
        ctx_checked = lcb.build_lived_turn_context(
            self.day_root,
            incoming_text="帮我翻手账核对海岬看灯塔是哪天",
            now_iso=NOW_ISO,
            consulted_archive_topics=("海岬看灯塔",),
            archive_source_cn="旧手账",
        )
        self.assertEqual(_snapshot_tree(self.day_root), snap_before)
        self.assertIn("刚翻过旧手账", ctx_checked)
        self.assertIn("2026-10-12", ctx_checked)
        # Unmatched sibling >14d item MUST still scrub exact dates!
        self.assertNotIn("2026-10-18", ctx_checked)
        self.assertNotIn("10月18日", ctx_checked)
        self.assertNotIn("14:10", ctx_checked)

        # 2) Raw / stale phone/v02_recall_projection.json fallback (without memory/v02_recall_projection_state.json)
        raw_only_root = Path(self._tmp.name) / "raw_fallback_day"
        (raw_only_root / "phone").mkdir(parents=True, exist_ok=True)
        (raw_only_root / "phone" / "v02_recall_projection.json").write_text(
            json.dumps(
                {
                    "memories": {
                        "raw_mem_1": {
                            "memory_id": "raw_mem_1",
                            "topic": "河堤看芦苇",
                            "exact_detail": "2026-10-04 10月4日 17:15 去河堤看芦苇「晚霞很亮」",
                            "occurred_at": "2026-10-04T17:15:00+08:00",
                            "emotional_salience": 0.55,
                            "shared": True,
                        }
                    }
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        snap_raw = _snapshot_tree(raw_only_root)
        ctx_raw = lcb.build_lived_context(raw_only_root, incoming_text="以前去河堤吗", now_iso=NOW_ISO)
        self.assertEqual(_snapshot_tree(raw_only_root), snap_raw)
        self.assertIn("2026年10月上旬前后", ctx_raw)
        self.assertIn("河堤看芦苇", ctx_raw)
        self.assertNotIn("2026-10-04", ctx_raw)
        self.assertNotIn("10月4日", ctx_raw)
        self.assertNotIn("17:15", ctx_raw)
        self.assertNotIn("晚霞很亮", ctx_raw)

        # 3) Corrupt RLF forget state -> fail_closed suppresses both inquiries and recall cues with 0 writes
        gov_dir = self.day_root / "governance"
        gov_dir.mkdir(parents=True, exist_ok=True)
        (gov_dir / "v02_representation_lease_forget_state.json").write_text("{corrupt_json", encoding="utf-8")
        snap_fc = _snapshot_tree(self.day_root)
        ctx_fc = lcb.build_lived_turn_context(
            self.day_root,
            incoming_text="海岬看灯塔和渡口松脂香",
            now_iso=NOW_ISO,
            consulted_archive_refs=("mem_oct_lighthouse",),
            consulted_archive_topics=("海岬看灯塔",),
            archive_source_cn="旧手账",
        )
        self.assertEqual(_snapshot_tree(self.day_root), snap_fc)
        self.assertNotIn("海岬看灯塔", ctx_fc)
        self.assertNotIn("刚翻过旧手账", ctx_fc)
        self.assertNotIn("正在琢磨", ctx_fc)
        self.assertLessEqual(len(ctx_fc), lcb.MAX_LIVED_CONTEXT_CHARS)

    def test_03_hygiene_zero_pronouns_pure_lf_and_2800_budget(self) -> None:
        self.assertEqual(lcb.MAX_LIVED_CONTEXT_CHARS, 2800)

        lcb_path = REPO_ROOT / "chiyo_bundle" / "lived_context_bridge.py"
        hp_path = REPO_ROOT / "chiyo_bundle" / "hermes_plugin.py"
        this_test_path = Path(__file__).resolve()

        for target in (lcb_path, hp_path, this_test_path):
            raw = target.read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), f"BOM found in {target}")
            self.assertNotIn(b"\r\n", raw, f"CRLF found in {target}")
            decoded = raw.decode("utf-8")
            self.assertEqual(
                [ch for ch in decoded if unicodedata.category(ch) == "So"],
                [],
                f"unicode.So symbol found in {target}",
            )

        lcb_text = lcb_path.read_text(encoding="utf-8")
        # Strict check: ZERO 她 (0x5979), ZERO 他 (0x4ED6, covers 其他/他们), ZERO 千代 (0x5343+0x4EE3)
        for forbidden_tok in (chr(0x5979), chr(0x4ED6), chr(0x5343) + chr(0x4EE3)):
            self.assertEqual(
                lcb_text.count(forbidden_tok),
                0,
                f"Forbidden token U+{ord(forbidden_tok[0]):04X} found in lived_context_bridge.py",
            )


if __name__ == "__main__":
    unittest.main()
