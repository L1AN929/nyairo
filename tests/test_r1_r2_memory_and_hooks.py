"""Regression tests for R1-01, R1-09, R2-01, R2-04, R2-07 (memory, hooks, recall, website copy)."""
from __future__ import annotations

import importlib.util
import json
import sqlite3
import sys
import tempfile
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[1]
for _p in (
    str(REPO_ROOT),
    str(REPO_ROOT / "vendor" / "hermes"),
    str(REPO_ROOT / "components" / "native"),
    str(REPO_ROOT / "components" / "native" / "src"),
    str(REPO_ROOT / "components" / "native" / "adapters"),
):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from app import m3  # noqa: E402
from chiyo_bundle import hermes_plugin as hp  # noqa: E402
from memory_control import MemoryControlLedger, MemoryProjection  # noqa: E402


def _init_evidence_db(db_path: Path) -> None:
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            "CREATE TABLE evidence_events("
            "event_id TEXT PRIMARY KEY, occurred_at TEXT, memory_owner TEXT, "
            "source_origin TEXT, delivery_status TEXT, epistemic_role TEXT, "
            "speaker TEXT, content TEXT, conversation_id TEXT, turn_id TEXT, "
            "primary_source_ref_id TEXT, source_refs_json TEXT, created_at TEXT)"
        )


def _insert_event(
    db_path: Path,
    event_id: str,
    content: str,
    stamp: str,
    *,
    speaker: str = "user",
    origin: str = "USER_VISIBLE_INPUT",
    turn_id: str | None = None,
    conv_id: str = "test-conv",
) -> None:
    delivery = "RECEIVED" if speaker == "user" else "DELIVERED"
    role = "OBSERVED_EXTERNAL_EXPRESSION" if speaker == "user" else "SELF_EXPRESSION"
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            "INSERT INTO evidence_events VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                event_id,
                stamp,
                "test-owner",
                origin,
                delivery,
                role,
                speaker,
                content,
                conv_id,
                turn_id or event_id,
                event_id,
                "[]",
                stamp,
            ),
        )


class TestR2MemoryControlsAndContext(unittest.TestCase):
    def test_r2_01_post_deletion_history_preserved_while_deleted_facts_stay_blocked(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            db = base / "evidence.sqlite"
            _init_evidence_db(db)
            _insert_event(db, "old-secret", "我之前住在旧街区9号", "2026-12-01T10:00:00+00:00")
            ledger = MemoryControlLedger(
                base / "controls.sqlite",
                db,
                owner="test-owner",
                conversation="test-conv",
                authority="",
            )
            ledger.initialize()
            ledger.apply(
                operation_id="del-1",
                kind="DELETE",
                target="old-secret",
                actor="test-owner",
            )
            proj = ledger.projection()
            self.assertTrue(proj.healthy)
            self.assertIsNotNone(proj.history_after)

            # Parse cutoff timestamp so we can construct deterministic pre- and post-boundary turns.
            cutoff_ts = hp._parse_history_timestamp(proj.history_after)
            assert cutoff_ts is not None

            msgs = [
                {"role": "system", "content": "普通人设"},
                {"role": "user", "content": "旧街区9号的秘密", "timestamp": cutoff_ts - 10.0},
                {"role": "assistant", "content": "我记住旧街区9号了", "timestamp": cutoff_ts - 5.0},
                {"role": "user", "content": "帮我比较蓝色和白色两个花瓶。", "timestamp": cutoff_ts + 5.0},
                {"role": "assistant", "content": "蓝色更显眼，白色容易搭配。", "timestamp": cutoff_ts + 10.0},
                {"role": "user", "content": "那我选第二个。", "timestamp": cutoff_ts + 15.0},
            ]
            svc = NS(
                memory=True,
                owner="test-owner",
                binding={"conversation_id": "test-conv"},
                life_wrapper=None,
                native=NS(
                    memory_controls=NS(projection=lambda: proj),
                    m37_bridge=NS(write_user_event=lambda **kw: {"status": "inserted", "event_id": "current"}),
                    m37_resolver=lambda **kw: [
                        NS(text="旧街区9号的秘密", source_event_ids=("old-secret",), turn_id="old-secret")
                    ],
                    world_body=None,
                ),
            )
            eng = hp.ChiyoContextEngine()
            eng._authorized = True
            eng._memory_configured = True
            eng._service = svc
            eng._platform = "cli"
            eng._session_id = "test-session"

            with patch.object(hp, "configuration", return_value=(None, {})), \
                 patch.object(hp, "observe_life_input", return_value=None), \
                 patch("chiyo_bundle.presence.presence_context", return_value=""):
                out = eng.select_context(msgs, conversation_messages=msgs, incoming_message=msgs[-1])

            self.assertIsNotNone(out)
            joined = "\n".join(str(m.get("content") or "") for m in out)
            # Pre-boundary turns & deleted recall must NOT reappear.
            self.assertNotIn("旧街区9号", joined)
            # Post-boundary conversation turns MUST be preserved.
            self.assertIn("帮我比较蓝色和白色两个花瓶。", joined)
            self.assertIn("蓝色更显眼，白色容易搭配。", joined)
            self.assertIn("那我选第二个。", joined)

            # Fail-closed check: untimestamped prior turns are still excluded.
            untimestamped = [
                {"role": "system", "content": "普通人设"},
                {"role": "user", "content": "没有时间戳的旧对话"},
                {"role": "user", "content": "当前问题"},
            ]
            eng._pending = None
            with patch.object(hp, "configuration", return_value=(None, {})), \
                 patch.object(hp, "observe_life_input", return_value=None), \
                 patch("chiyo_bundle.presence.presence_context", return_value=""):
                out_untimed = eng.select_context(untimestamped, incoming_message=untimestamped[-1])
            joined_untimed = "\n".join(str(m.get("content") or "") for m in out_untimed)
            self.assertNotIn("没有时间戳的旧对话", joined_untimed)
            self.assertIn("当前问题", joined_untimed)

    def test_r2_01_real_hermes_host_chain_and_session_resume_preserves_post_delete_turns(self) -> None:
        import logging
        import time
        from agent.conversation_loop import _apply_context_engine_selection
        from agent.message_metadata import append_message
        from agent.turn_context import build_api_messages
        from hermes_state import SessionDB

        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            ev_db = base / "evidence.sqlite"
            _init_evidence_db(ev_db)
            _insert_event(ev_db, "ev-pre-1", "我之前住在旧街区9号", "2026-12-01T10:00:00+00:00")
            ledger = MemoryControlLedger(
                base / "controls.sqlite",
                ev_db,
                owner="test-owner",
                conversation="test-conv",
                authority="",
            )
            ledger.initialize()

            # 1) Pre-deletion turn persisted by real Hermes SessionDB + append_message (no manual timestamp)
            state_db_path = base / "state.db"
            db = SessionDB(state_db_path)
            db.create_session("sess-r201", source="api_server", model="test-model")
            turn1_msgs: list[dict] = []
            append_message(turn1_msgs, {"role": "user", "content": "我之前住在旧街区9号"})
            append_message(turn1_msgs, {"role": "assistant", "content": "记住了，你住在旧街区9号"})
            db.append_messages_batch("sess-r201", turn1_msgs)
            db.close()

            # Ensure wall clock advances past turn1 timestamps before deletion boundary.
            time.sleep(0.02)
            ledger.apply(operation_id="del-pre-1", kind="DELETE", target="ev-pre-1", actor="test-owner")
            time.sleep(0.02)

            svc = NS(
                memory=True,
                owner="test-owner",
                binding={"conversation_id": "test-conv"},
                life_wrapper=None,
                native=NS(
                    memory_controls=ledger,
                    m37_bridge=NS(write_user_event=lambda **kw: {"status": "inserted", "event_id": "cur-ev"}),
                    m37_resolver=lambda **kw: [
                        NS(text="我之前住在旧街区9号", source_event_ids=("ev-pre-1",), turn_id="ev-pre-1")
                    ],
                    world_body=None,
                ),
            )

            def _make_agent(engine):
                return NS(
                    session_id="sess-r201",
                    model="test-model",
                    provider="openai",
                    base_url="",
                    api_mode="chat_completions",
                    platform="api_server",
                    _cached_system_prompt="普通人设",
                    ephemeral_system_prompt="",
                    prefill_messages=[],
                    context_compressor=engine,
                    _copy_reasoning_content_for_api=lambda *a: None,
                    _should_sanitize_tool_calls=lambda: False,
                    _sanitize_api_messages=lambda m: m,
                )

            # 2) Post-deletion Turn 2 via real SessionDB.get_messages_as_conversation -> build_api_messages -> _apply_context_engine_selection
            eng = hp.ChiyoContextEngine()
            eng._authorized = True
            eng._memory_configured = True
            eng._service = svc
            eng._platform = "api_server"
            eng._session_id = "sess-r201"
            observed_req_timestamps: list[list[bool]] = []
            orig_select = eng.select_context

            def _spy_select(req_msgs, **kw):
                observed_req_timestamps.append([m.get("timestamp") is not None for m in req_msgs if m.get("role") != "system"])
                return orig_select(req_msgs, **kw)

            eng.select_context = _spy_select
            agent = _make_agent(eng)

            db2 = SessionDB(state_db_path)
            hist2 = db2.get_messages_as_conversation("sess-r201")
            msgs2 = list(hist2)
            append_message(msgs2, {"role": "user", "content": "帮我比较蓝色和白色两个花瓶。"})
            api_msgs2, _ = build_api_messages(
                agent,
                msgs2,
                current_turn_user_idx=len(msgs2) - 1,
                ext_prefetch_cache="",
                plugin_user_context="",
                moa_config=None,
                active_system_prompt="普通人设",
            )
            with patch.object(hp, "configuration", return_value=(None, {})), \
                 patch.object(hp, "observe_life_input", return_value=None), \
                 patch("chiyo_bundle.presence.presence_context", return_value=""):
                out2 = _apply_context_engine_selection(agent, api_msgs2, msgs2, msgs2[-1], logger=logging.getLogger("test"))
            self.assertTrue(all(observed_req_timestamps[-1]))
            joined2 = "\n".join(str(m.get("content") or "") for m in out2)
            self.assertNotIn("旧街区9号", joined2)
            self.assertIn("帮我比较蓝色和白色两个花瓶。", joined2)

            # Persist Turn 2 and simulate full restart / session resume
            turn2_new = [msgs2[-1]]
            append_message(turn2_new, {"role": "assistant", "content": "蓝色更显眼，白色容易搭配。"})
            db2.append_messages_batch("sess-r201", turn2_new)
            db2.close()

            # 3) Turn 3 after SessionDB reopen/resume: Turn 2 preserved, Turn 1 still excluded
            eng2 = hp.ChiyoContextEngine()
            eng2._authorized = True
            eng2._memory_configured = True
            eng2._service = svc
            eng2._platform = "api_server"
            eng2._session_id = "sess-r201"
            agent2 = _make_agent(eng2)

            db3 = SessionDB(state_db_path)
            try:
                hist3 = db3.get_messages_as_conversation("sess-r201")
                msgs3 = list(hist3)
                append_message(msgs3, {"role": "user", "content": "那我选第二个。"})
                api_msgs3, _ = build_api_messages(
                    agent2,
                    msgs3,
                    current_turn_user_idx=len(msgs3) - 1,
                    ext_prefetch_cache="",
                    plugin_user_context="",
                    moa_config=None,
                    active_system_prompt="普通人设",
                )
                with patch.object(hp, "configuration", return_value=(None, {})), \
                     patch.object(hp, "observe_life_input", return_value=None), \
                     patch("chiyo_bundle.presence.presence_context", return_value=""):
                    out3 = _apply_context_engine_selection(agent2, api_msgs3, msgs3, msgs3[-1], logger=logging.getLogger("test"))
            finally:
                db3.close()

            joined3 = "\n".join(str(m.get("content") or "") for m in out3)
            self.assertNotIn("旧街区9号", joined3)
            self.assertIn("帮我比较蓝色和白色两个花瓶。", joined3)
            self.assertIn("蓝色更显眼，白色容易搭配。", joined3)
            self.assertIn("那我选第二个。", joined3)

    def test_r2_04_multiple_corrections_and_chain_and_delete_boundary(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            db = base / "evidence.sqlite"
            _init_evidence_db(db)
            _insert_event(db, "orig-a", "我的昵称是阿蓝", "2026-12-01T10:00:00+00:00")
            _insert_event(db, "corr-1", "/memory correct orig-a 我的昵称是阿青", "2026-12-02T10:00:00+00:00")
            _insert_event(db, "corr-2", "/memory correct orig-a 我的昵称是阿白", "2026-12-03T10:00:00+00:00")
            _insert_event(db, "orig-b", "我喜欢喝乌龙茶", "2026-12-03T11:00:00+00:00")
            _insert_event(db, "corr-b1", "/memory correct orig-b 我喜欢喝茉莉花茶", "2026-12-03T12:00:00+00:00")

            ledger = MemoryControlLedger(
                base / "controls.sqlite",
                db,
                owner="test-owner",
                conversation="test-conv",
                authority="",
            )
            ledger.initialize()
            ledger.apply(operation_id="op-c1", kind="CORRECT", target="orig-a", replacement="corr-1", actor="test-owner")
            ledger.apply(operation_id="op-c2", kind="CORRECT", target="orig-a", replacement="corr-2", actor="test-owner")
            ledger.apply(operation_id="op-b1", kind="CORRECT", target="orig-b", replacement="corr-b1", actor="test-owner")

            proj = ledger.projection()
            self.assertEqual(proj.active_corrections(), ["我的昵称是阿白", "我喜欢喝茉莉花茶"])
            self.assertNotIn("corr-1", proj.corrected_events)
            self.assertIn("corr-1", proj.blocked_events)

            # Recalling orig-a OR superseded corr-1 should only yield the latest correction 阿白.
            allowed, corrs = proj.recalls([
                NS(source_event_ids=("orig-a",), turn_id="t-other"),
                NS(source_event_ids=("corr-1",), turn_id="t-other2"),
            ])
            self.assertEqual(allowed, [])
            self.assertEqual(corrs, ["我的昵称是阿白"])

            # Chain correction: corr-2 -> corr-3
            _insert_event(db, "corr-3", "/memory correct corr-2 我的昵称是阿墨", "2026-12-04T10:00:00+00:00")
            ledger.apply(operation_id="op-c3", kind="CORRECT", target="corr-2", replacement="corr-3", actor="test-owner")
            proj_chain = ledger.projection()
            self.assertEqual(proj_chain.active_corrections(), ["我喜欢喝茉莉花茶", "我的昵称是阿墨"])

            # Deleting orig-a clears all corrections along orig-a's chain, while preserving orig-b's correction!
            ledger.apply(operation_id="op-del-a", kind="DELETE", target="orig-a", actor="test-owner")
            proj_after_del = ledger.projection()
            self.assertEqual(proj_after_del.active_corrections(), ["我喜欢喝茉莉花茶"])
            _, corrs_after_del = proj_after_del.recalls([NS(source_event_ids=("orig-a",), turn_id="t-other")])
            self.assertEqual(corrs_after_del, [])

    def test_r2_07_usage_dedup_single_and_multi_call_with_distinct_memory_turn(self) -> None:
        for call_count in (1, 2):
            with self.subTest(call_count=call_count), tempfile.TemporaryDirectory() as td:
                root = Path(td)
                (root / "state").mkdir()
                (root / "state" / "v09_cost_honesty_ledger.json").write_text("{}", encoding="utf-8")

                host_turn = f"sess-1:task-1:{uuid.uuid4().hex[:8]}"
                memory_turn = uuid.uuid4().hex
                m0_assistant_turns: list[str] = []

                engine = hp.ChiyoContextEngine.__new__(hp.ChiyoContextEngine)
                engine._authorized = True
                engine._delegated = False
                engine._session_id = "sess-1"
                engine._last_validated_turn = None
                engine._turn_injected_memories = []
                engine._pending = {"turn": memory_turn, "ref": "telegram:o:1", "raw": "你好"}
                engine._service = NS(
                    memory=True,
                    binding={"conversation_id": "conv-1"},
                    form_evidence=lambda: None,
                    native=NS(
                        m37_bridge=NS(
                            write_assistant_event=lambda **kw: (
                                m0_assistant_turns.append(kw["turn_id"]),
                                {"status": "inserted"},
                            )[1]
                        )
                    ),
                )
                engine.model = "deepseek-chat"

                usages = [{"prompt_tokens": 100 * (i + 1), "completion_tokens": 10 * (i + 1), "total_tokens": 110 * (i + 1)} for i in range(call_count)]
                with patch.object(hp, "_post_render_day_root_safe", return_value=root), \
                     patch.object(hp, "_post_render_adult_validation", return_value={}), \
                     patch.object(hp, "_record_boundary_honored_safe", return_value=None), \
                     patch.object(hp, "configuration", return_value=(None, {})), \
                     patch.object(hp, "write_status_evidence", return_value=None):
                    for u in usages:
                        hp.record_api_request_usage_hook(
                            session_id="sess-1",
                            turn_id=host_turn,
                            usage=u,
                            model="deepseek-chat",
                        )
                    engine.on_turn_complete(
                        [{"role": "assistant", "content": "回复"}],
                        usage=usages[-1],
                        turn_id=host_turn,
                        model="deepseek-chat",
                    )

                doc = json.loads((root / "state" / "v09_cost_honesty_ledger.json").read_text(encoding="utf-8"))
                calls = sum(b.get("llm_calls", 0) for b in doc.get("daily_buckets", {}).values())
                self.assertEqual(calls, call_count)
                self.assertEqual(doc.get("total_prompt_tokens"), sum(u["prompt_tokens"] for u in usages))
                self.assertEqual(doc.get("total_completion_tokens"), sum(u["completion_tokens"] for u in usages))
                # M0 assistant evidence must still bind to pending memory_turn!
                self.assertEqual(m0_assistant_turns, [memory_turn])


class TestR1RecallAndPrivacyCopy(unittest.TestCase):
    def test_r1_01_episode_beyond_200_cap_still_recalled_by_relevance(self) -> None:
        spec = importlib.util.spec_from_file_location(
            "m3_fixture", REPO_ROOT / "tests" / "test_v09_memory_recall_and_loop_fixes.py"
        )
        assert spec is not None and spec.loader is not None
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)

        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            m0, m1, m2, epoch = mod._create_source_dbs(base, record_count=999)
            with sqlite3.connect(m0) as c0, sqlite3.connect(m1) as c1:
                for i in range(205):
                    stamp = f"2026-12-01T{i // 60:02}:{i % 60:02}:00+00:00"
                    eid = f"e{i:03}"
                    ep = f"ep{i:03}"
                    if i < 200 or (201 <= i < 204):
                        text = "普通天气记录"
                    elif i == 200:
                        text = "我的暗号是鹈鹕842"
                    else:
                        text = "你还记得我之前说过的暗号是什么吗？"
                    c0.execute(
                        "INSERT INTO evidence_events VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (eid, stamp, "chiyo", "USER_VISIBLE_INPUT", "RECEIVED", "OBSERVED_EXTERNAL_EXPRESSION", "user", text, "c", f"t{i}", eid, "[]", stamp),
                    )
                    if i < 204:
                        c1.execute("INSERT INTO episodes VALUES(?,?,?,?,?,?,?,?)", (ep, "chiyo", stamp, stamp, "CLOSED", "test", stamp, stamp))
                        c1.execute("INSERT INTO episode_evidence VALUES(?,?,?,?)", (ep, eid, "PRIMARY", 0))

            reader = m3.SourceReader(m0, m1, m2, epoch)
            events = reader.events()
            trigger = reader.build_trigger(events[-1], events)
            store = m3.M3Store(base / "recall200.sqlite")
            m3.M3Worker(reader, store, max_candidates=200)._evaluate(trigger, events)
            with sqlite3.connect(base / "recall200.sqlite") as cx:
                row = cx.execute("SELECT selected_refs_json, surface_payload_json FROM availability_decisions").fetchone()
            selected = json.loads(row[0])
            payload = json.loads(row[1])
            self.assertEqual(selected, ["episode:ep200"])
            self.assertIn("e200", payload.get("supporting_evidence_refs", []))

    def test_r1_09_natural_personal_questions_are_p1_and_website_privacy_is_honest(self) -> None:
        for q in (
            "我叫什么名字？",
            "我的生日是哪天？",
            "我不能吃什么？",
            "还记得我不能吃什么吗？",
            "我对什么过敏？",
            "What is my name?",
            "When is my birthday?",
        ):
            intent, _ = m3.classify_intent(q)
            self.assertEqual(intent, "P1", q)

        for ordinary in ("哈哈哈哈", "给我推荐一份晚餐", "今天在家穿什么呢？"):
            intent, _ = m3.classify_intent(ordinary)
            self.assertEqual(intent, "P0", ordinary)

        zh_index = (REPO_ROOT / "website" / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("绝不上传云端", zh_index)
        self.assertIn("选用云端大模型时，相关对话上下文直连你指定的服务商", zh_index)


if __name__ == "__main__":
    unittest.main()
