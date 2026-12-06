"""v1.1.0 trustworthiness & injected-memory snapshot unit tests (F07, F08, F11, F17, Batch 3)."""

from __future__ import annotations

import asyncio
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

_REPO_ROOT = Path(__file__).resolve().parents[1]
_HERMES_DIR = str(_REPO_ROOT / "vendor" / "hermes")
if _HERMES_DIR not in sys.path:
    sys.path.insert(0, _HERMES_DIR)


class TestV11MemoryCorrectionPriorityAndSnapshot(unittest.TestCase):
    def test_corrections_survive_when_recalled_body_exceeds_budget(self) -> None:
        from chiyo_bundle import hermes_plugin as hp

        long_recall = SimpleNamespace(
            text="这是一段很长的背景记录。" * 180,  # > 1900 chars
            memory_id="mem_long_1",
            source_event_id="ev_long_1",
        )
        short_recall = SimpleNamespace(
            text="上周五去海边买了热红茶。",
            memory_id="mem_short_2",
            source_event_id="ev_short_2",
        )
        corrections = [
            "我其实对海鲜过敏，不吃虾蟹。",
            "我住在城西而不是城东。",
        ]
        text, snap = hp._assemble_recalled_and_corrections(
            [long_recall, short_recall],
            corrections,
            max_chars=1600,
        )
        self.assertLessEqual(len(text), 1600)
        self.assertIn("【用户纠正】我其实对海鲜过敏，不吃虾蟹。", text)
        self.assertIn("【用户纠正】我住在城西而不是城东。", text)
        self.assertIn("上周五去海边买了热红茶。", text)
        self.assertEqual([item["kind"] for item in snap], ["correction", "correction", "memory"])
        self.assertEqual(snap[2]["memory_id"], "mem_short_2")
        self.assertEqual(snap[2]["source_event_id"], "ev_short_2")

    def test_turn_injected_memories_persists_only_on_initialized_root(self) -> None:
        from chiyo_bundle import hermes_plugin as hp

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            hp._record_turn_injected_memories_safe(
                root,
                turn_id="turn_1",
                session_id="sess_a",
                assistant_preview="你好",
                injected_memories=[{"memory_id": "m1", "kind": "memory", "preview": "abc"}],
            )
            self.assertFalse((root / "state" / "turn_injected_memories.json").exists())

            (root / "state").mkdir(parents=True, exist_ok=True)
            (root / "state" / "v09_cost_honesty_ledger.json").write_text("{}", encoding="utf-8")
            hp._record_turn_injected_memories_safe(
                root,
                turn_id="turn_1",
                session_id="sess_a",
                assistant_preview="你好",
                injected_memories=[{"memory_id": "m1", "kind": "memory", "preview": "abc"}],
            )
            saved = json.loads((root / "state" / "turn_injected_memories.json").read_text(encoding="utf-8"))
            self.assertEqual(len(saved["turns"]), 1)
            self.assertEqual(saved["turns"][0]["turn_id"], "turn_1")
            self.assertEqual(saved["turns"][0]["injected_memories"][0]["memory_id"], "m1")


class TestV11UsageAndAttemptBudget(unittest.TestCase):
    def test_canonical_cache_read_tokens_and_unknown_usage_honesty(self) -> None:
        from components.life.scripts import agency_cognition_budget as acb

        res = acb._extract_token_and_rmb_telemetry(
            {"prompt_tokens": 1_000_000, "completion_tokens": 1000, "cache_read_tokens": 800_000},
            model_id="deepseek-chat",
            source="chat",
        )
        self.assertEqual(res["cached_tokens"], 800_000)
        self.assertTrue(res["usage_known"])
        self.assertTrue(res["cost_known"])
        self.assertEqual(res["cost_basis"], "token_rate_estimate")

        res_ds = acb._extract_token_and_rmb_telemetry(
            {"prompt_tokens": 500_000, "completion_tokens": 200, "prompt_cache_hit_tokens": 400_000},
            model_id="deepseek-chat",
            source="chat",
        )
        self.assertEqual(res_ds["cached_tokens"], 400_000)

        res_unknown = acb._extract_token_and_rmb_telemetry(
            {"prompt_tokens": 0, "completion_tokens": 0, "usage_known": False},
            model_id="deepseek-chat",
            source="chat",
        )
        self.assertFalse(res_unknown["usage_known"])
        self.assertFalse(res_unknown["cost_known"])
        self.assertEqual(res_unknown["cost_basis"], "unknown_usage")
        self.assertFalse(res_unknown["is_local_zero_cost"])

    def test_post_api_request_hook_accumulates_multi_step_without_double_count(self) -> None:
        from chiyo_bundle import hermes_plugin as hp

        calls = []
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            with patch.object(hp, "_post_render_day_root_safe", return_value=root), \
                 patch.object(hp, "_record_turn_usage_telemetry_safe", side_effect=lambda *a, **k: (calls.append(a[1]), {"ok": True})[1]):
                hp.record_api_request_usage_hook(
                    turn_id="turn_multi_1",
                    session_id="s1",
                    model="deepseek-chat",
                    usage={"prompt_tokens": 1000, "cache_read_tokens": 800, "completion_tokens": 50},
                )
                hp.record_api_request_usage_hook(
                    turn_id="turn_multi_1",
                    session_id="s1",
                    model="deepseek-chat",
                    usage={"prompt_tokens": 1200, "cache_read_tokens": 900, "completion_tokens": 80},
                )
                self.assertEqual(len(calls), 2)
                self.assertTrue(hp._consume_api_hook_turn("turn_multi_1"))
                self.assertFalse(hp._consume_api_hook_turn("turn_multi_1"))

    def test_planner_reserves_per_http_attempt(self) -> None:
        from components.life.scripts import v09_daily_living_llm_planner as pl

        class FakeBudget:
            def __init__(self) -> None:
                self.reserves = 0

            def reserve(self, kind: str, est_tokens: int, now=None):
                self.reserves += 1
                return {"id": self.reserves}

        class TimeoutErr(Exception):
            failure_class = "TRANSPORT_TIMEOUT"
            status = 504

        class FakeTransport:
            def __init__(self, outcomes) -> None:
                self._outcomes = list(outcomes)
                self._max_transient_retries = 2
                self._sleep_fn = lambda _s: None

            def complete(self, **kwargs):
                nxt = self._outcomes.pop(0)
                if isinstance(nxt, Exception):
                    raise nxt
                return nxt

        fb = FakeBudget()
        ft = FakeTransport([
            TimeoutErr("timeout 1"),
            SimpleNamespace(
                text='{"blocks": [], "mood_cn": "平静"}',
                model="deepseek-chat",
                usage={"prompt_tokens": 300, "completion_tokens": 40, "cache_read_tokens": 200},
            ),
        ])
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            fake_cfg = {
                "configured": True,
                "base_url": "https://api.example.com/v1",
                "api_key": "sk-test",
                "model_name": "deepseek-chat",
                "provider": "deepseek",
            }
            with patch.object(pl._adapter, "resolve_external_llm_config_zero_write", return_value=fake_cfg), \
                 patch.object(pl._adapter, "open_content_request_budget", return_value=fb), \
                 patch.object(pl._adapter, "record_actual_usage_in_request_budget", return_value=None), \
                 patch.object(pl, "_maybe_record_planner_cost_telemetry", return_value=None), \
                 patch.object(pl._pmt, "OpenAICompatibleTransport", return_value=ft):
                out = pl._invoke_with_budget(
                    root,
                    clean_ctx={"local_date": "2026-12-06"},
                    system_prompt="sys",
                    user_prompt="usr",
                    est_tokens=500,
                    kind_label="plan_today",
                    now_dt=pl._parse_iso("2026-12-06T10:00:00+08:00"),
                    llm_proposal_fn=None,
                    env={"NYAIRO_DAILY_LIVING_JSON_MODE": "false"},
                )
        self.assertTrue(out["ok"], out)
        self.assertEqual(fb.reserves, 2)
        self.assertEqual(out["llm_calls"], 2)


class TestV11WeixinPartialMediaReceipt(unittest.TestCase):
    def test_partial_media_failure_and_pure_image_message_id(self) -> None:
        from gateway.platforms.base import Platform, SendResult
        from gateway.platforms.weixin import WeixinAdapter

        adapter = WeixinAdapter.__new__(WeixinAdapter)
        adapter.platform = Platform.WEIXIN
        adapter._send_session = object()
        adapter._token = "tok"
        adapter._account_id = "acc"
        adapter._token_store = SimpleNamespace(get=lambda *a: "ctx")
        adapter._send_chunk_delay_seconds = 0
        adapter.extract_media = lambda c: ([("/tmp/a.png", False)], c.replace("MEDIA:/tmp/a.png", "").strip())
        adapter.extract_images = lambda c: ([], c)
        adapter.extract_local_files = lambda c: ([], c)
        adapter.filter_media_delivery_paths = lambda xs: xs
        adapter.filter_local_delivery_paths = lambda xs: xs
        adapter.format_message = lambda c: c
        adapter._split_text = lambda c: [c] if c else []

        async def _fake_text(**kwargs):
            return None

        adapter._send_text_chunk = _fake_text

        async def _img_ok(**kwargs):
            return SendResult(success=True, message_id="wx-img-123")

        adapter.send_image_file = _img_ok
        adapter.send_document = _img_ok
        r1 = asyncio.run(adapter.send("u1", "MEDIA:/tmp/a.png"))
        self.assertTrue(r1.success)
        self.assertEqual(r1.message_id, "wx-img-123")

        async def _img_fail(**kwargs):
            return SendResult(success=False, error="upload rejected")

        adapter.send_image_file = _img_fail
        adapter.send_document = _img_fail
        r2 = asyncio.run(adapter.send("u1", "文字发到了\nMEDIA:/tmp/a.png"))
        self.assertFalse(r2.success)
        self.assertIsNotNone(r2.message_id)
        self.assertTrue(r2.raw_response["partial_success"])
        self.assertTrue(r2.raw_response["text_delivered"])
        self.assertEqual(len(r2.raw_response["failed_media"]), 1)


if __name__ == "__main__":
    unittest.main()
