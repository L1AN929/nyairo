#!/usr/bin/env python3
"""Unit tests for first-class phone surfaces, the v0.9 post-turn extractor,
the ``on_turn_complete`` wiring, and ``/v1/runs`` image attachments.

Zero paid LLM calls: extraction is deterministic, the plugin wiring uses fakes,
and image validation is pure input handling.
"""

from __future__ import annotations

import base64
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
for entry in (
    str(ROOT),
    str(ROOT / "vendor" / "hermes"),
    str(ROOT / "components" / "native" / "src"),
):
    if entry not in sys.path:
        sys.path.insert(0, entry)

import chiyo_bundle.phone_tool as phone_tool  # noqa: E402
import chiyo_bundle.hermes_plugin as hermes_plugin  # noqa: E402
from components.life.scripts import v09_chat_turn_extractor as extractor  # noqa: E402

try:
    from gateway.platforms import api_server_runs as runs_module  # noqa: E402
except Exception:  # pragma: no cover - aiohttp missing
    runs_module = None


_PROMOTED_SURFACES = {
    "v02_honest_ux": "/api/phone/v02/honest-ux",
    "v02_ecology_growth": "/api/phone/v02/ecology-growth",
    "v02_world_lineage": "/api/phone/v02/world-lineage",
}


class PhoneFirstClassSurfaceTests(unittest.TestCase):
    def test_promoted_surfaces_are_discoverable_read_actions(self):
        action_enum = phone_tool.PHONE_TOOL_SCHEMA["parameters"]["properties"]["action"]["enum"]
        for name, path in _PROMOTED_SURFACES.items():
            self.assertEqual(phone_tool.READ_ACTIONS[name], path)
            self.assertIn(name, phone_tool.ACTIONS)
            self.assertIn(name, action_enum)
            self.assertIn(name, phone_tool._SUBJECT_VIEW_READ_ACTIONS)
            self.assertIn(name, phone_tool.PRIVATE_ARTIFACT_ACTIONS)
            self.assertIn(name, phone_tool._SURFACE_SUPPORTED_HINTS)

    def test_promoted_surfaces_keep_the_frozen_write_surface_count(self):
        # The repository freezes phone_life_update's target surface at 37.  Promotion
        # adds first-class read surfaces only; existing writes stay backwards compatible.
        self.assertEqual(len(phone_tool.LIFE_UPDATE_SURFACES), 37)
        self.assertEqual(len(phone_tool.PHONE_TOOL_SCHEMA["parameters"]["properties"]
                             ["target_surface"]["enum"]), 37)

    def test_read_dispatch_recognizes_promoted_surfaces(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name in _PROMOTED_SURFACES:
                raw = phone_tool.phone_handler(
                    {"action": name}, environment={"HERMES_HOME": tmp})
                payload = json.loads(raw)
                self.assertEqual(payload["reason_code"], "PHONE_DISABLED")
                self.assertNotEqual(payload["reason_code"], "UNKNOWN_ACTION")
            unknown = json.loads(phone_tool.phone_handler(
                {"action": "not_a_real_surface"}, environment={"HERMES_HOME": tmp}))
            self.assertEqual(unknown["reason_code"], "UNKNOWN_ACTION")

    def test_partner_only_actions_are_pinned(self):
        self.assertIn("suggest_ecology_spark",
                      phone_tool._PARTNER_ONLY_SUBACTIONS["v02_ecology_growth"])
        self.assertIn("acknowledge_absence_observation",
                      phone_tool._PARTNER_ONLY_SUBACTIONS["v02_ecology_growth"])
        for action in ("register_external_fact_source", "record_layered_news_item",
                       "sync_carrier_profile_and_adapt_habits", "propose_meaning_note"):
            self.assertIn(action, phone_tool._PARTNER_ONLY_SUBACTIONS["v02_world_lineage"])
        self.assertIn("propose_rescaled_copractice",
                      phone_tool._PARTNER_ONLY_SUBACTIONS["v02_honest_ux"])

    def test_phone_guidance_stays_within_budget(self):
        import importlib.util

        spec = importlib.util.spec_from_file_location(
            "chiyo_plugin_under_test", ROOT / "plugins" / "chiyo" / "__init__.py")
        chiyo_plugin = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(chiyo_plugin)
        guidance = chiyo_plugin._PHONE_AND_WORLD_GUIDANCE
        self.assertLessEqual(len(guidance), 1800)
        self.assertIn("chiyo_phone", guidance)

    def test_promoted_surfaces_appear_in_schema_discovery_text(self):
        schema = phone_tool.PHONE_TOOL_SCHEMA
        for name in _PROMOTED_SURFACES:
            self.assertIn(name, schema["description"])
            self.assertIn(name, schema["parameters"]["properties"]["action"]["description"])


class ChatTurnExtractorTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.day_root = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_conservative_extraction(self):
        records = extractor.extract_signals(
            "我喜欢喝咖啡。我不喜欢香菜。我答应明天把书还回去。我住在杭州。我今天有点累。"
            "如果我喜欢下雨天就好了。我可能会喜欢滑雪。",
            "好的。",
            turn_id="t1",
            message_id="m1",
            now_iso="2026-11-23T00:00:00+00:00",
        )
        kinds = {r["kind"] for r in records}
        details = {r["exact_detail"] for r in records}
        self.assertIn("preference", kinds)
        self.assertIn("dislike", kinds)
        self.assertIn("commitment", kinds)
        self.assertIn("personal_fact", kinds)
        self.assertIn("tone_cue", kinds)
        self.assertIn("香菜", details)
        self.assertNotIn("滑雪", " ".join(details))
        self.assertNotIn("下雨天", " ".join(details))
        for record in records:
            self.assertTrue(record["record_id"].startswith("v09chat:"))
            self.assertEqual(record["source_refs"][0]["kind"], "chat_turn")

    def test_idempotent_same_turn(self):
        kwargs = dict(turn_id="t1", message_id="m1", now_iso="2026-11-23T00:00:00+00:00")
        first = extractor.run_post_turn_extraction(
            self.day_root, "我喜欢喝咖啡。", "好。", **kwargs)
        self.assertEqual(first["status"], "applied")
        self.assertGreater(first["record_count"], 0)
        state_after_first = extractor.load_state_readonly(self.day_root)
        count_first = len(state_after_first["records"])

        second = extractor.run_post_turn_extraction(
            self.day_root, "我喜欢喝咖啡。", "好。", **kwargs)
        self.assertEqual(second["status"], "duplicate")
        self.assertEqual(second["record_count"], 0)
        state_after_second = extractor.load_state_readonly(self.day_root)
        self.assertEqual(len(state_after_second["records"]), count_first)
        self.assertEqual(len(state_after_second["processed"]), 1)

    def test_same_turn_forget_intent_blocks_topic(self):
        result = extractor.run_post_turn_extraction(
            self.day_root,
            "我喜欢咖啡。请忘掉咖啡这件事。",
            "好。",
            turn_id="t2",
            message_id="m2",
            now_iso="2026-11-23T00:00:00+00:00",
        )
        self.assertIn(result["status"], {"noop", "applied"})
        self.assertTrue(result.get("forget_intent"))
        state = extractor.load_state_readonly(self.day_root)
        self.assertFalse(
            any("咖啡" in str(r.get("exact_detail") or "") for r in state["records"].values())
        )

    def test_forget_phrase_prefixes_normalize_to_term(self):
        intent = extractor.detect_forget_intent("请忘掉所有关于咖啡的记忆。")
        self.assertTrue(intent["present"])
        self.assertIn("咖啡", intent["terms"])

    def test_persisted_barrier_blocks_and_purges_topic(self):
        first = extractor.run_post_turn_extraction(
            self.day_root, "我喜欢咖啡。", "好。",
            turn_id="t3", message_id="m3", now_iso="2026-11-23T00:00:00+00:00")
        self.assertEqual(first["status"], "applied")
        self.assertTrue(any("咖啡" in str(r.get("topic") or "")
                            for r in extractor.load_state_readonly(self.day_root)["records"].values()))

        governance = self.day_root / "governance"
        governance.mkdir(parents=True, exist_ok=True)
        (governance / "v02_representation_lease_forget_state.json").write_text(
            json.dumps({
                "schema": "nyairo.v02.representation_lease_forget.v1",
                "revision": 1,
                "holds": {
                    "hold:1": {
                        "status": "HOLD_PENDING_SCOPE_CLARIFICATION",
                        "read_blocked": True,
                        "scoped_source_ids": ["topic:咖啡"],
                    }
                },
            }, ensure_ascii=False),
            encoding="utf-8",
        )

        second = extractor.run_post_turn_extraction(
            self.day_root, "我喜欢咖啡。", "好。",
            turn_id="t4", message_id="m4", now_iso="2026-11-23T00:01:00+00:00")
        self.assertEqual(second["record_count"], 0)
        state = extractor.load_state_readonly(self.day_root)
        self.assertFalse(
            any("咖啡" in str(r.get("exact_detail") or "") for r in state["records"].values())
        )

    def test_fail_closed_barrier_is_a_noop(self):
        control = self.day_root / "control_authority"
        control.mkdir(parents=True, exist_ok=True)
        (control / "v02_control_highwater_ledger.json").write_text("not-json", encoding="utf-8")
        result = extractor.run_post_turn_extraction(
            self.day_root, "我喜欢咖啡。", "好。",
            turn_id="t5", message_id="m5", now_iso="2026-11-23T00:00:00+00:00")
        self.assertEqual(result["status"], "rejected")
        self.assertEqual(result["reason_code"], "FORGET_BARRIER_FAIL_CLOSED")
        self.assertEqual(extractor.load_state_readonly(self.day_root)["records"], {})

    def test_missing_day_root_is_a_noop(self):
        result = extractor.run_post_turn_extraction(None, "我喜欢咖啡。", "好。", turn_id="t6")
        self.assertEqual(result["status"], "noop")
        self.assertEqual(result["reason_code"], "NO_DAY_ROOT")

    def test_wave10_questions_and_tone_negation_blocked(self):
        for query in ("我喜欢什么茶？", "我明天要去图书馆？", "我平时早睡？", "我是学生？", "我开心不起来。"):
            self.assertEqual(extractor.extract_signals(query), [], f"Unexpected extraction for {query!r}")

    def test_wave10_favor_negation_and_tension_unique_op_keys(self):
        from unittest import mock

        seen_ops = []

        class _FakeET:
            @staticmethod
            def apply_emotional_tension_action(_root, payload, **_kwargs):
                seen_ops.append((payload.get("action"), payload.get("decision"), payload.get("operation_key")))
                return {"ok": True}

        proj = {
            "quarrel": {"open_relational_rupture_ids": ["rup_1"]},
            "low_mood": {"in_low_mood_spell": True},
            "asking_partner": {"open_favor": {"favor_id": "fav_1"}},
        }
        with mock.patch.dict(sys.modules, {"components.phone.emotional_tension_view": _FakeET}):
            res = extractor._extract_tension_actions(
                self.day_root,
                "对不起，别难过，这个忙实在不可以答应",
                turn_key="t_w10",
                now_iso="2026-11-23T12:00:00+08:00",
                proj=proj,
            )
        self.assertGreaterEqual(len(res), 2)
        decisions = {act: dec for act, dec, _k in seen_ops}
        self.assertEqual(decisions.get("respond_favor"), "DECLINE")
        op_keys = [k for _a, _d, k in seen_ops]
        self.assertEqual(len(op_keys), len(set(op_keys)))

    def test_wave10_barrier_exception_fails_closed(self):
        from unittest import mock
        from components.life.scripts import v02_representation_lease_forget as _rlf

        with mock.patch.object(_rlf, "load_unified_forget_barrier_readonly", side_effect=RuntimeError("boom")):
            barrier = extractor.load_barrier_readonly(self.day_root)
        self.assertTrue(barrier.get("fail_closed"))


class _FakeBridge:
    def __init__(self, *, raises: bool = False):
        self.raises = raises
        self.calls = []

    def write_assistant_event(self, **kwargs):
        self.calls.append(dict(kwargs))
        if self.raises:
            raise RuntimeError("bridge down")
        return {"status": "inserted"}


class OnTurnCompleteWiringTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.day_root = Path(self._tmp.name)
        self._orig_configuration = hermes_plugin.configuration
        self._orig_resolve = hermes_plugin._resolve_barrier_day_root_readonly
        self._orig_status = hermes_plugin.write_status_evidence
        hermes_plugin.configuration = lambda: (self.day_root, {})
        hermes_plugin._resolve_barrier_day_root_readonly = lambda home, cfg: self.day_root
        hermes_plugin.write_status_evidence = lambda: None

    def tearDown(self):
        hermes_plugin.configuration = self._orig_configuration
        hermes_plugin._resolve_barrier_day_root_readonly = self._orig_resolve
        hermes_plugin.write_status_evidence = self._orig_status
        self._tmp.cleanup()

    def _engine(self, bridge):
        engine = hermes_plugin.ChiyoContextEngine()
        engine._service = SimpleNamespace(
            memory=True,
            binding={"conversation_id": "conv-1"},
            native=SimpleNamespace(m37_bridge=bridge),
            form_evidence=lambda: None,
        )
        engine._pending = {
            "turn": "turn-1",
            "ref": "telegram:owner:12345",
            "raw": "我喜欢喝咖啡。",
        }
        return engine

    def test_persists_assistant_evidence_and_extracts(self):
        bridge = _FakeBridge()
        engine = self._engine(bridge)
        engine.on_turn_complete([
            {"role": "user", "content": "我喜欢喝咖啡。"},
            {"role": "assistant", "content": "好，我记住了。"},
        ])
        self.assertEqual(len(bridge.calls), 1)
        self.assertEqual(bridge.calls[0]["content"], "好，我记住了。")
        self.assertEqual(bridge.calls[0]["turn_id"], "turn-1")
        self.assertIsNone(engine._pending)
        state = extractor.load_state_readonly(self.day_root)
        self.assertEqual(len(state["processed"]), 1)
        self.assertGreater(len(state["records"]), 0)

    def test_bridge_failure_never_breaks_the_hook(self):
        engine = self._engine(_FakeBridge(raises=True))
        engine.on_turn_complete([
            {"role": "assistant", "content": "好。"},
        ])
        self.assertIsNone(engine._pending)

    def test_extractor_failure_never_breaks_the_hook(self):
        def _boom(home, cfg):
            raise RuntimeError("no layout")

        hermes_plugin._resolve_barrier_day_root_readonly = _boom
        engine = self._engine(_FakeBridge())
        engine.on_turn_complete([
            {"role": "assistant", "content": "好。"},
        ])
        self.assertIsNone(engine._pending)

    def test_interrupted_turn_does_not_extract(self):
        engine = self._engine(_FakeBridge())
        engine.on_turn_complete([{"role": "assistant", "content": "半句"}], interrupted=True)
        self.assertIsNone(engine._pending)
        self.assertEqual(extractor.load_state_readonly(self.day_root)["processed"], {})


@unittest.skipIf(runs_module is None, "aiohttp / api_server_runs unavailable")
class RunImagesTests(unittest.TestCase):
    @staticmethod
    def _openai_error(message, **kwargs):
        return {"error": {"message": message, **kwargs}}

    def _error_body(self, response):
        self.assertEqual(response.status, 400)
        return json.loads(response.body.decode("utf-8"))

    @staticmethod
    def _image_bytes(size=16):
        return base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"0" * max(0, size - 8)).decode("ascii")

    def test_text_only_body_is_untouched(self):
        body = {"input": "hello"}
        out, error = runs_module._normalize_run_images(body, _openai_error=self._openai_error)
        self.assertIsNone(error)
        self.assertIs(out, body)

    def test_empty_images_list_is_untouched(self):
        body = {"input": "hello", "images": []}
        out, error = runs_module._normalize_run_images(body, _openai_error=self._openai_error)
        self.assertIsNone(error)
        self.assertIs(out, body)

    def test_too_many_images_rejected(self):
        body = {"input": "hello", "images": [{"data": self._image_bytes(), "mime_type": "image/png"}] * 4}
        _out, error = runs_module._normalize_run_images(body, _openai_error=self._openai_error)
        payload = self._error_body(error)
        self.assertEqual(payload["error"]["code"], "too_many_images")

    def test_bad_mime_rejected(self):
        body = {"input": "hello", "images": [{"data": self._image_bytes(), "mime_type": "image/tiff"}]}
        _out, error = runs_module._normalize_run_images(body, _openai_error=self._openai_error)
        payload = self._error_body(error)
        self.assertEqual(payload["error"]["code"], "unsupported_image_type")

    def test_oversized_image_rejected(self):
        oversized = "A" * (runs_module._RUN_IMAGE_MAX_B64 + 4)
        body = {"input": "hello", "images": [{"data": oversized, "mime_type": "image/png"}]}
        _out, error = runs_module._normalize_run_images(body, _openai_error=self._openai_error)
        payload = self._error_body(error)
        self.assertEqual(payload["error"]["code"], "image_too_large")

    def test_valid_image_is_folded_into_user_message(self):
        b64 = self._image_bytes(64)
        body = {"input": "看看这张图", "images": [
            {"base64": b64, "mime_type": "image/png", "name": "photo.png"},
        ]}
        out, error = runs_module._normalize_run_images(body, _openai_error=self._openai_error)
        self.assertIsNone(error)
        self.assertNotIn("images", out)
        content = out["input"][-1]["content"]
        texts = [part["text"] for part in content if part.get("type") == "text"]
        self.assertEqual(texts[0], "看看这张图")
        self.assertIn("[用户附带了 1 张图片: photo.png]", texts[1])
        images = [part for part in content if part.get("type") == "image_url"]
        self.assertEqual(len(images), 1)
        self.assertTrue(images[0]["image_url"]["url"].startswith("data:image/png;base64,"))

    def test_valid_image_preserves_prior_input_messages(self):
        b64 = self._image_bytes(32)
        body = {"input": [
            {"role": "user", "content": "第一句"},
            {"role": "user", "content": "看这张"},
        ], "images": [{"data_url": "data:image/jpeg;base64," + b64}]}
        out, error = runs_module._normalize_run_images(body, _openai_error=self._openai_error)
        self.assertIsNone(error)
        self.assertEqual(len(out["input"]), 2)
        self.assertEqual(out["input"][0]["content"], "第一句")
        last_content = out["input"][-1]["content"]
        self.assertEqual(last_content[0]["text"], "看这张")
        self.assertTrue(any(part.get("type") == "image_url" for part in last_content))

    def test_wire_type_with_data_url_uses_declared_mime(self):
        b64 = self._image_bytes(24)
        body = {"input": "看图", "images": [
            {"type": "image_url", "data_url": "data:image/png;base64," + b64},
        ]}
        out, error = runs_module._normalize_run_images(body, _openai_error=self._openai_error)
        self.assertIsNone(error)
        image = [part for part in out["input"][-1]["content"] if part.get("type") == "image_url"][0]
        self.assertTrue(image["image_url"]["url"].startswith("data:image/png;base64,"))

    def test_invalid_base64_rejected(self):
        body = {"input": "hi", "images": [{"data": "!!!!", "mime_type": "image/png"}]}
        _out, error = runs_module._normalize_run_images(body, _openai_error=self._openai_error)
        payload = self._error_body(error)
        self.assertEqual(payload["error"]["code"], "invalid_image")


if __name__ == "__main__":
    unittest.main()
