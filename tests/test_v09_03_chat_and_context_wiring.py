#!/usr/bin/env python3
"""v0.9 0.2 / 0.3 wiring tests: runtime model-swap auto-detect, context situation
boosts, active state surfacing, and the conservative Ch.36B / Ch.40-44 chat extractor.

Zero paid LLM calls: every path is deterministic and either pure input handling or
an idempotent local state transition.
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for _entry in (
    str(ROOT),
    str(ROOT / "tests"),
    str(ROOT / "components" / "native" / "src"),
    str(ROOT / "vendor" / "hermes"),
):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

import chiyo_bundle.hermes_plugin as hermes_plugin  # noqa: E402
import chiyo_bundle.lived_context_bridge as lcb  # noqa: E402
from components.life.scripts import v02_personality_drift_and_model_recheck as mrecheck  # noqa: E402
from components.life.scripts import v09_chat_turn_extractor as extractor  # noqa: E402
from components.phone import adult_intimacy_view as aiv  # noqa: E402
from components.phone import emotional_tension_view as et  # noqa: E402


class RuntimeModelSwapTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_uninitialized_state_is_a_safe_noop(self):
        result = mrecheck.detect_and_record_runtime_model_swap(self.root, "model-a")
        self.assertEqual(result["status"], "noop")
        self.assertEqual(result["reason_code"], "STATE_NOT_INITIALIZED")
        self.assertEqual(result["llm_calls"], 0)

    def test_empty_inputs_are_noops(self):
        self.assertEqual(
            mrecheck.detect_and_record_runtime_model_swap(None, "model-a")["reason_code"],
            "NO_DAY_ROOT",
        )
        (self.root / "state").mkdir()
        self.assertEqual(
            mrecheck.detect_and_record_runtime_model_swap(self.root, "  ")["reason_code"],
            "NO_MODEL_ID",
        )

    def test_initialize_then_idempotent_then_swap(self):
        (self.root / "state").mkdir()
        first = mrecheck.detect_and_record_runtime_model_swap(self.root, "model-a")
        self.assertEqual(first["status"], "initialized")
        self.assertFalse(first["pending_recheck"])

        same = mrecheck.detect_and_record_runtime_model_swap(self.root, "model-a")
        self.assertEqual(same["status"], "unchanged")
        self.assertFalse(same["pending_recheck"])

        swapped = mrecheck.detect_and_record_runtime_model_swap(self.root, "model-b")
        self.assertEqual(swapped["status"], "swapped")
        self.assertEqual(swapped["previous_model_id"], "model-a")
        self.assertTrue(swapped["pending_recheck"])

        _exists, state = mrecheck._load_state_readonly(self.root)
        self.assertEqual(state["active_model"]["model_id"], "model-b")
        self.assertTrue(state["active_model"]["pending_recheck"])
        self.assertEqual([h["model_id"] for h in state["model_history"]], ["model-a"])

        repeat = mrecheck.detect_and_record_runtime_model_swap(self.root, "model-b")
        self.assertEqual(repeat["status"], "unchanged")
        _exists, state2 = mrecheck._load_state_readonly(self.root)
        self.assertEqual(len(state2["model_history"]), 1)

    def test_hermes_plugin_hook_records_swap_without_breaking_turn(self):
        (self.root / "state").mkdir()
        mrecheck.detect_and_record_runtime_model_swap(self.root, "model-a")

        orig_configuration = hermes_plugin.configuration
        orig_resolve = hermes_plugin._resolve_barrier_day_root_readonly
        orig_status = hermes_plugin.write_status_evidence
        hermes_plugin.configuration = lambda: (self.root, {})
        hermes_plugin._resolve_barrier_day_root_readonly = lambda home, cfg: self.root
        hermes_plugin.write_status_evidence = lambda: None
        try:
            engine = hermes_plugin.ChiyoContextEngine()
            engine.model = "model-b"
            engine.on_turn_complete([])
        finally:
            hermes_plugin.configuration = orig_configuration
            hermes_plugin._resolve_barrier_day_root_readonly = orig_resolve
            hermes_plugin.write_status_evidence = orig_status

        _exists, state = mrecheck._load_state_readonly(self.root)
        self.assertEqual(state["active_model"]["model_id"], "model-b")
        self.assertTrue(state["active_model"]["pending_recheck"])


class ContextSituationBoostTests(unittest.TestCase):
    def test_cap_is_2800(self):
        self.assertEqual(lcb.MAX_LIVED_CONTEXT_CHARS, 2800)

    def test_v03_line_boosts_on_economy_kitchen_and_co_presence(self):
        for text in ("这个月预算有点紧", "晚上一起做饭", "坐在书桌旁边陪你"):
            self.assertEqual(lcb._situation_boost("v03_line", "- 身体", text), 2, text)
        for text in ("今天有点冷", "身上很累"):
            self.assertEqual(lcb._situation_boost("v03_line", "- 身体", text), 2, text)
        self.assertEqual(lcb._situation_boost("v03_line", "- 身体", "窗外天气不错"), 0)

    def test_autonomy_and_interactive_lines_boost_on_ch39_44_cues(self):
        for name in ("autonomy_line", "interactive_line"):
            for text in ("我们吵架了有点别扭", "想跟你道歉", "先停一下", "最近怎么样"):
                self.assertEqual(lcb._situation_boost(name, "", text), 2, (name, text))
            self.assertEqual(lcb._situation_boost(name, "", "窗外天气不错"), 0)

    def test_host_gap_and_desk_copresence_are_surfaced(self):
        host_gap_line = lcb._format_v03_illness_economy_hands(
            v03_clock={"clocks": {"world_clock": {"host_gaps": [{"kind": "HOST_GAP", "honest_blank": True}]}}},
            v03_ecology=None,
            v03_social=None,
            stance_doc=None,
            intimacy_doc=None,
            tension_doc=None,
        )
        self.assertIsInstance(host_gap_line, str)
        self.assertIn("HOST_GAP", host_gap_line)

        desk_line = lcb._format_v03_illness_economy_hands(
            v03_clock=None,
            v03_ecology=None,
            v03_social=None,
            stance_doc={"shared_desk_table": {"copresence": {"active": True, "mode": "break_chat"}}},
            intimacy_doc=None,
            tension_doc=None,
        )
        self.assertIsInstance(desk_line, str)
        self.assertIn("共处", desk_line)

    def test_calm_gate_empty_root_is_blank(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(lcb.render_lived_companion_context(Path(tmp), {}), "")

    def test_lived_context_bridge_has_zero_pronouns(self):
        text = Path(lcb.__file__).read_text(encoding="utf-8")
        for forbidden in ("她", "他", "千代"):
            self.assertEqual(text.count(forbidden), 0, forbidden)


def _open_active_scene(root: Path, *, now) -> str:
    from test_adult_intimacy_view import _open_ready_env

    _open_ready_env(root, now=now)
    proposed = aiv.apply_adult_intimacy_action(
        root,
        {
            "action": "propose_scene",
            "operation_key": "test_p",
            "proposer": "partner",
            "categories": ["KISSING"],
        },
        now=now,
    )
    permit_id = proposed["action_receipt"]["permit_id"]
    aiv.apply_adult_intimacy_action(
        root,
        {
            "action": "respond_scene",
            "permit_id": permit_id,
            "responder": "subject",
            "decision": "ACCEPT",
        },
        now=now,
    )
    return permit_id


class ChatExtractorStateActionTests(unittest.TestCase):
    def setUp(self):
        from test_adult_intimacy_view import T0

        self.T0 = T0
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def _run(self, text, turn_key, now=None):
        return extractor.run_state_actions(
            self.root, text, turn_key=turn_key, now_iso=(now or self.T0).isoformat()
        )

    # -- Ch.36B emergency stop -------------------------------------------------------------
    def test_ch36b_stop_when_active_scene_exists(self):
        permit_id = _open_active_scene(self.root, now=self.T0)
        before = aiv.read_adult_intimacy(self.root, now=self.T0)
        active = before["scene_permit"]["active_permit"]
        self.assertEqual(active["effective_state"], "ACTIVE")

        results = self._run("我们先停一下，不要继续", "stop-turn-1")
        stop = [r for r in results if r["action"] == "stop_scene"]
        self.assertEqual(len(stop), 1)
        self.assertEqual(stop[0]["status"], "applied")
        self.assertEqual(stop[0]["permit_id"], permit_id)

        after = aiv.read_adult_intimacy(self.root, now=self.T0 + timedelta(minutes=1))
        permit = after["scene_permit"]["active_permit"]
        self.assertTrue(permit is None or permit.get("effective_state") != "ACTIVE")

    def test_ch36b_noop_when_no_active_scene(self):
        results = self._run("先停一下", "stop-turn-2")
        self.assertEqual([r for r in results if r["action"] == "stop_scene"], [])

    # -- Ch.40 repair ----------------------------------------------------------------------
    def test_ch40_apology_needs_open_rupture(self):
        et.apply_emotional_tension_action(
            self.root,
            {
                "action": "open_rupture",
                "scope": "US",
                "description": "说好的事又没做到",
                "incident_kind": "COMMITMENT_BROKEN",
                "incident_ref": "inc-40",
            },
            now=self.T0,
            subject_view=True,
        )
        results = self._run("对不起，是我不好", "r40")
        repair = [r for r in results if r["action"] == "attempt_apology_or_gift_repair"]
        self.assertEqual(len(repair), 1)
        self.assertEqual(repair[0]["status"], "applied")
        self.assertEqual(repair[0]["reason_code"], "APOLOGY_OR_GIFT_NOT_REPAIR")

    def test_ch40_no_fabrication_on_empty_root(self):
        results = self._run("对不起", "r40-empty")
        self.assertEqual([r for r in results if r["domain"] == "emotional_tension"], [])

    # -- Ch.41 hanging topic ---------------------------------------------------------------
    def test_ch41_deferred_topic_is_held_once(self):
        from components.phone import autonomy_rhythm_view as arv

        arv.apply_autonomy_rhythm_action(
            self.root,
            {"action": "update_preferences", "pace_mode": "natural_async"},
            subject_view=False,
            now_iso=self.T0.isoformat(),
        )
        first = self._run("先记着这个话题，回头再接着聊", "r41")
        held = [r for r in first if r["action"] == "hold_subject_topic"]
        self.assertEqual(len(held), 1)
        self.assertEqual(held[0]["status"], "applied")

        second = self._run("先记着这个话题，回头再接着聊", "r41-again")
        held2 = [r for r in second if r["action"] == "hold_subject_topic"]
        self.assertEqual(len(held2), 1)
        self.assertEqual(held2[0]["status"], "unchanged")

    # -- Ch.42 arrival / check-in ----------------------------------------------------------
    def test_ch42_arrival_only_when_missing_notes_pending(self):
        et.apply_emotional_tension_action(
            self.root,
            {
                "action": "add_missing_note",
                "note_id": "n-42",
                "source_ref": "leaf-42",
                "kind": "FOUND",
                "summary": "捡到一片银杏叶",
            },
            now=self.T0,
            subject_view=True,
        )
        results = self._run("我回来啦，最近怎么样", "r42")
        actions = {r["action"] for r in results if r["domain"] == "emotional_tension"}
        self.assertIn("partner_arrive", actions)
        self.assertIn("partner_ask_whats_new", actions)

    # -- Ch.43 low mood comfort ------------------------------------------------------------
    def test_ch43_comfort_only_inside_low_mood_window(self):
        seed = None
        window = None
        for idx in range(100):
            candidate = "seed-v0903-%d" % idx
            found = et.derive_weekly_low_mood_window(candidate, self.T0)
            if found is not None:
                seed = candidate
                window = found
                break
        self.assertIsNotNone(seed)
        et.apply_emotional_tension_action(
            self.root,
            {"action": "configure_instance_seed", "instance_seed": seed},
            now=self.T0,
            subject_view=True,
        )
        result = self._run("陪你坐会儿，慢慢来", "r43", now=window["_start_dt"] + timedelta(minutes=20))
        comfort = [r for r in result if r["action"] == "comfort_low_mood"]
        self.assertEqual(len(comfort), 1)
        self.assertEqual(comfort[0]["status"], "applied")

    # -- Ch.44 favor response --------------------------------------------------------------
    def test_ch44_explicit_favor_response(self):
        favor = et.apply_emotional_tension_action(
            self.root,
            {
                "action": "ask_partner_favor",
                "favor_kind": "look_once",
                "target_object_ref": "draft-page-09",
                "summary": "帮我瞄一眼这页排版",
            },
            now=self.T0,
            subject_view=True,
        )
        favor_id = favor["favor_id"]
        results = self._run("好啊，我这就去", "r44")
        respond = [r for r in results if r["action"] == "respond_favor"]
        self.assertEqual(len(respond), 1)
        self.assertEqual(respond[0]["status"], "applied")
        self.assertEqual(respond[0]["favor_id"], favor_id)
        self.assertEqual(respond[0]["decision"], "ACCEPT")

    # -- Idempotency & barrier -------------------------------------------------------------
    def test_run_post_turn_extraction_is_idempotent_per_turn(self):
        et.apply_emotional_tension_action(
            self.root,
            {
                "action": "open_rupture",
                "scope": "US",
                "description": "冷战了半天",
                "incident_kind": "COMMITMENT_BROKEN",
                "incident_ref": "inc-idem",
            },
            now=self.T0,
            subject_view=True,
        )
        kwargs = dict(turn_id="turn-x", message_id="msg-x", now_iso=self.T0.isoformat())
        first = extractor.run_post_turn_extraction(self.root, "对不起，我们和好吧", "嗯。", **kwargs)
        self.assertIn(first["status"], {"applied", "noop"})
        self.assertEqual(first["action_count"], 1)

        second = extractor.run_post_turn_extraction(self.root, "对不起，我们和好吧", "嗯。", **kwargs)
        self.assertEqual(second["status"], "duplicate")
        self.assertEqual(second["action_count"] if "action_count" in second else 0, 0)

    def test_barrier_term_blocks_state_actions(self):
        et.apply_emotional_tension_action(
            self.root,
            {
                "action": "open_rupture",
                "scope": "US",
                "description": "关于道歉这件事",
                "incident_kind": "COMMITMENT_BROKEN",
                "incident_ref": "inc-barrier",
            },
            now=self.T0,
            subject_view=True,
        )
        governance = self.root / "governance"
        governance.mkdir(parents=True, exist_ok=True)
        (governance / "v02_representation_lease_forget_state.json").write_text(
            json.dumps(
                {
                    "schema": "nyairo.v02.representation_lease_forget.v1",
                    "revision": 1,
                    "holds": {
                        "hold:1": {
                            "status": "HOLD_PENDING_SCOPE_CLARIFICATION",
                            "read_blocked": True,
                            "scoped_source_ids": ["topic:和好"],
                        }
                    },
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        results = extractor.run_state_actions(
            self.root,
            "对不起，我们和好吧",
            turn_key="barrier-turn",
            barrier=extractor.load_barrier_readonly(self.root),
            now_iso=self.T0.isoformat(),
        )
        self.assertEqual(results, [])


if __name__ == "__main__":
    unittest.main()
