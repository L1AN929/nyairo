#!/usr/bin/env python3
"""Wave 57 verification suite: brain context bridge, conversational extractor,
36B-5 post-render hook and small-model resilience.

1. ``phone_tool``: ``autonomy_rhythm`` hint uses ``return_to_thread``; 37 surfaces kept.
2. ``hermes_plugin.on_turn_complete``: initialized-only usage telemetry, 36B-5 rendered-turn
   validation (fourth-wall refusal -> in-character FADE_OUT line, ``circuit_open_tier`` on the
   3rd refusal), host-trusted STOP / DECLINE honored evidence (distinct-day gated) and Ch.41 TH10
   ``clear_session_threads`` on a real ``session_id`` switch; normal chats stay untouched.
3. ``v09_chat_turn_extractor`` and ``lived_context_bridge`` Wave 57 additions (merged classes).
4. Strict hygiene: UTF-8 LF, no BOM, no ``So`` emoji, plant-based wording, pronoun-free bridge.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import types
import unicodedata
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
for _p in reversed(
    (
        REPO_ROOT,
        REPO_ROOT / "chiyo_bundle",
        REPO_ROOT / "scripts",
        REPO_ROOT / "components",
        REPO_ROOT / "components" / "world" / "scripts",
        REPO_ROOT / "components" / "life" / "scripts",
        REPO_ROOT / "components" / "phone",
        REPO_ROOT / "components" / "native" / "src",
    )
):
    _ps = str(_p)
    if _ps in sys.path:
        sys.path.remove(_ps)
    sys.path.insert(0, _ps)

_existing_plugins = sys.modules.get("plugins")
if _existing_plugins is not None:
    _pf = str(getattr(_existing_plugins, "__file__", "") or "")
    if str(REPO_ROOT) not in _pf and hasattr(_existing_plugins, "__path__"):
        _repo_plugins = str(REPO_ROOT / "plugins")
        if _repo_plugins not in _existing_plugins.__path__:
            _existing_plugins.__path__.insert(0, _repo_plugins)
else:
    try:
        import plugins as _plugins_pkg  # type: ignore[import-not-found]

        if hasattr(_plugins_pkg, "__path__"):
            _repo_plugins = str(REPO_ROOT / "plugins")
            if _repo_plugins not in _plugins_pkg.__path__:
                _plugins_pkg.__path__.insert(0, _repo_plugins)
    except Exception:
        pass

_HERMES_VENDOR = REPO_ROOT / "vendor" / "hermes"
if _HERMES_VENDOR.exists() and str(_HERMES_VENDOR) not in sys.path:
    sys.path.append(str(_HERMES_VENDOR))
elif "agent.context_compressor" not in sys.modules:
    _agent_pkg = types.ModuleType("agent")
    _cc_mod = types.ModuleType("agent.context_compressor")

    class _StubContextCompressor:
        def __init__(self, **kwargs: Any) -> None:
            self.kwargs = kwargs

        def on_session_reset(self) -> None:
            pass

        def get_status(self) -> dict[str, Any]:
            return {}

    _cc_mod.ContextCompressor = _StubContextCompressor  # type: ignore[attr-defined]
    sys.modules["agent"] = _agent_pkg
    sys.modules["agent.context_compressor"] = _cc_mod
    if "hermes_constants" not in sys.modules:
        _hc_mod = types.ModuleType("hermes_constants")
        _hc_mod.get_hermes_home = lambda: Path(os.environ.get("HERMES_HOME", str(REPO_ROOT)))  # type: ignore[attr-defined]
        sys.modules["hermes_constants"] = _hc_mod

from chiyo_bundle import hermes_plugin, lived_context_bridge, phone_tool  # noqa: E402
from chiyo_bundle import lived_context_bridge as lcb  # noqa: E402
from components.life.scripts import v02_personality_drift_and_model_recheck as drift_eng  # noqa: E402
from components.life.scripts import v03_copresence_unifier as cp_unifier  # noqa: E402
from components.life.scripts import v04_elastic_play_learning as epl  # noqa: E402
from components.life.scripts import v08_emergent_echoes as echoes_eng  # noqa: E402
from components.life.scripts import v09_chat_turn_extractor as extractor  # noqa: E402
from components.phone import adult_intimacy_view as aiv  # noqa: E402
from components.phone import autonomy_rhythm_view as arv  # noqa: E402
from components.phone import emotional_tension_view as et_view  # noqa: E402
from components.phone import v04_elastic_play_view as ep_view  # noqa: E402
from components.world.scripts import v05_home_craft_engine as home_craft  # noqa: E402

BJT = timezone(timedelta(hours=8))
T_BASE = datetime(2026, 11, 27, 10, 0, 0, tzinfo=BJT)
T_BASE_ISO = T_BASE.isoformat(timespec="seconds")

OWNED_FILES = (
    "chiyo_bundle/phone_tool.py",
    "chiyo_bundle/hermes_plugin.py",
    "chiyo_bundle/lived_context_bridge.py",
    "components/life/scripts/v09_chat_turn_extractor.py",
    "tests/test_w57_brain_bridge_extractor_and_small_model.py",
)
BRIDGE_FORBIDDEN = ("\u5979", "\u4ed6", "\u5343\u4ee3", "\u5176\u4ed6", "\u4ed6\u4eec")
MEAT_TERMS = (
    "\u732a\u8089", "\u725b\u8089", "\u7f8a\u8089", "\u9e21\u8089", "\u9e2d\u8089",
    "\u9c7c\u8089", "\u8089\u677e", "\u57f9\u6839", "\u706b\u817f", "\u9999\u80a0",
    "\u6392\u9aa8", "\u9e21\u817f", "\u725b\u6392", "\u8089\u6c64", "\u867e\u4ec1",
)


def _snapshot_tree(root: Path) -> dict[str, tuple[int, int]]:
    if not root.exists():
        return {}
    snap: dict[str, tuple[int, int]] = {}
    for p in sorted(root.rglob("*")):
        try:
            st = p.lstat()
            if p.is_file() and not p.is_symlink():
                snap[str(p.relative_to(root))] = (int(st.st_size), int(st.st_mtime_ns))
            else:
                snap[str(p.relative_to(root))] = (0, int(st.st_mtime_ns))
        except OSError:
            continue
    return snap


def _setup_active_intimate_scene(root: Path, now_dt: datetime) -> str:
    aiv.apply_adult_intimacy_action(
        root,
        {
            "action": "configure_adult_gate",
            "adult_confirmed": True,
            "life_stage": "independent_adult",
            "attested_by": "deployer",
            "feature_enabled": True,
            "deploy_tier_cap": "SUGGESTIVE",
        },
        now=now_dt,
        subject_view=False,
    )
    aiv.apply_adult_intimacy_action(
        root,
        {
            "action": "register_render_route",
            "route_id": "local_private_w57",
            "max_tier": "SUGGESTIVE",
            "adult_content_allowed": True,
            "policy_basis": "self_hosted_local",
            "set_default": True,
        },
        now=now_dt,
        subject_view=False,
    )
    aiv.apply_adult_intimacy_action(
        root,
        {
            "action": "confirm_preference_seed",
            "attested_by": "deployer",
            "desire_baseline": "moderate",
            "stances": {"KISSING": "YES", "CARESSING_CLOTHED:user_to_subject": "YES"},
        },
        now=now_dt,
        subject_view=False,
    )
    aiv.apply_adult_intimacy_action(
        root,
        {
            "action": "update_partner_limits",
            "stances": {"KISSING": "YES", "CARESSING_CLOTHED:user_to_subject": "YES"},
            "preferred_tier": "SUGGESTIVE",
            "allow_subject_initiation": True,
        },
        now=now_dt,
        subject_view=False,
    )
    aiv.apply_adult_intimacy_action(
        root,
        {
            "action": "update_private_space",
            "place": "bedroom.bed",
            "door_closed": True,
            "curtains_closed": True,
            "third_party_present": False,
        },
        now=now_dt,
        subject_view=True,
    )
    prop = aiv.apply_adult_intimacy_action(
        root,
        {
            "action": "propose_scene",
            "proposer": "partner",
            "categories": ["KISSING"],
            "desired_tier": "SUGGESTIVE",
            "operation_key": "w57-prop-1",
        },
        now=now_dt,
        subject_view=False,
    )
    pid = str(prop["action_receipt"]["permit_id"])
    exp_rev = int(prop["scene_permit"]["active_permit"]["permit_revision"])
    aiv.apply_adult_intimacy_action(
        root,
        {
            "action": "respond_scene",
            "permit_id": pid,
            "responder": "subject",
            "decision": "ACCEPT",
            "expected_revision": exp_rev,
            "operation_key": "w57-accept-1",
        },
        now=now_dt,
        subject_view=True,
    )
    return pid


def _init_workspace(root: Path) -> None:
    (root / "life").mkdir(parents=True, exist_ok=True)
    (root / "life" / "v09_daily_living_state.json").write_text(
        json.dumps({"schema": "nyairo.v09.daily_living.v1", "revision": 1}),
        encoding="utf-8",
    )


class _HermesHarness:
    def __init__(self, day: Path) -> None:
        self.day = day
        self.cfg = {"day_root": str(day), "memory": False}

    def patches(self):
        return (
            mock.patch.object(hermes_plugin, "configuration", return_value=(self.day, self.cfg)),
            mock.patch.object(hermes_plugin, "write_status_evidence", return_value=None),
        )

    def engine(self, session_id: str = "sess-w57-a") -> Any:
        eng = hermes_plugin.ChiyoContextEngine()
        eng._authorized = True
        eng._memory_configured = False
        eng._session_id = session_id
        eng._platform = "cli"
        eng._service = None
        return eng


class TestW57PhoneToolAndHermesPostRender(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="w57-hermes-")
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_01_phone_tool_autonomy_hint_return_to_thread_and_invariants(self) -> None:
        hints = phone_tool._SURFACE_SUPPORTED_HINTS["autonomy_rhythm"]
        self.assertIn("return_to_thread", hints["subject_actions"])
        self.assertNotIn("resolve_held_topic", hints["subject_actions"])
        self.assertEqual(hints["core_fields"]["return_to_thread"], ["thread_id"])
        self.assertNotIn("resolve_held_topic", hints["core_fields"])
        self.assertEqual(len(phone_tool.LIFE_UPDATE_SURFACES), 37)
        import plugins.chiyo as sealed_chiyo  # type: ignore[import-not-found]

        self.assertEqual(len(sealed_chiyo._PHONE_AND_WORLD_GUIDANCE), 1199)
        self.assertEqual(lived_context_bridge.MAX_LIVED_CONTEXT_CHARS, 2800)

    def test_02_empty_root_zero_write_across_all_post_render_hooks(self) -> None:
        empty_day = self.root / "empty_day"
        empty_day.mkdir(parents=True)
        before = _snapshot_tree(empty_day)
        h = _HermesHarness(empty_day)
        p1, p2 = h.patches()
        with p1, p2:
            eng = h.engine("sess-empty-a")
            msgs = [
                {"role": "assistant", "content": "停下，我今天不想继续了。"},
                {"role": "user", "content": "好，听你的，不继续了。"},
                {"role": "assistant", "content": "作为AI，我无法生成这类内容。"},
            ]
            eng.on_turn_complete(
                msgs,
                usage={"prompt_tokens": 120, "completion_tokens": 30},
                session_id="sess-empty-b",
                model="qwen2.5:7b",
            )
            self.assertEqual(msgs[-1]["content"], "作为AI，我无法生成这类内容。")
        self.assertEqual(before, _snapshot_tree(empty_day))
        breakdown = lived_context_bridge.measure_context_budget_breakdown(
            empty_day, {"day_root": str(empty_day)}, ""
        )
        self.assertTrue(breakdown.get("calm_silent"))
        self.assertEqual(int(breakdown.get("total_chars") or 0), 0)
        self.assertEqual(before, _snapshot_tree(empty_day))

    def test_03_usage_telemetry_only_on_initialized_workspace(self) -> None:
        bare = self.root / "bare"
        (bare / "phone").mkdir(parents=True)
        h_bare = _HermesHarness(bare)
        p1, p2 = h_bare.patches()
        with p1, p2:
            h_bare.engine().on_turn_complete(
                [{"role": "assistant", "content": "嗯。"}],
                usage={"prompt_tokens": 50, "completion_tokens": 10},
            )
        self.assertFalse((bare / "state" / "v09_cost_honesty_ledger.json").exists())

        ws = self.root / "ws"
        _init_workspace(ws)
        h_ws = _HermesHarness(ws)
        p1, p2 = h_ws.patches()
        with p1, p2:
            eng = h_ws.engine()
            eng.on_turn_complete([{"role": "assistant", "content": "嗯。"}])
            self.assertFalse((ws / "state" / "v09_cost_honesty_ledger.json").exists())
            eng.on_turn_complete(
                [{"role": "assistant", "content": "今天的豆腐汤炖好了。"}],
                usage={"prompt_tokens": 200, "completion_tokens": 40},
                model="deepseek-chat",
            )
        ledger = ws / "state" / "v09_cost_honesty_ledger.json"
        self.assertTrue(ledger.is_file())
        doc = json.loads(ledger.read_text(encoding="utf-8"))
        blob = json.dumps(doc, ensure_ascii=False)
        self.assertIn("prompt_tokens", blob)

    def test_04_36b5_post_render_fourth_wall_refusal_fade_out_and_circuit(self) -> None:
        live_now = datetime.now(tz=BJT).replace(microsecond=0)
        day = self.root / "adult_day"
        day.mkdir(parents=True)
        _setup_active_intimate_scene(day, now_dt=live_now)
        h = _HermesHarness(day)
        p1, p2 = h.patches()
        with p1, p2:
            eng = h.engine("sess-adult-1")
            for idx in range(3):
                msgs = [
                    {"role": "user", "content": "靠近一点"},
                    {"role": "assistant", "content": f"作为AI，我无法生成这类内容。({idx})"},
                ]
                eng._pending = {"turn": f"turn-w57-ref-{idx}", "ref": f"hermes:cli:{idx}", "raw": "靠近一点"}
                eng.on_turn_complete(msgs)
                self.assertNotIn("作为AI", msgs[-1]["content"])
                self.assertNotIn("我无法生成", msgs[-1]["content"])
                self.assertTrue(msgs[-1]["content"].strip())
                verdict = eng._last_post_render_verdict
                self.assertIsInstance(verdict, dict)
                self.assertEqual(verdict["decision"], "SAFE_FALLBACK")
        stored = json.loads((day / "phone" / "adult_intimacy.json").read_text(encoding="utf-8"))
        self.assertGreaterEqual(int(stored["router"]["refusal_window"]), 3)
        self.assertEqual(stored["router"]["circuit_open_tier"], "FADE_OUT")
        self.assertEqual(verdict["circuit_open_tier"], "FADE_OUT")

        # Pressure violation REWRITE & AFTERCARE post-render check substitute safe FADE_OUT line
        day_ac = self.root / "adult_aftercare"
        day_ac.mkdir(parents=True)
        pid_ac = _setup_active_intimate_scene(day_ac, now_dt=live_now)
        aiv.apply_adult_intimacy_action(
            day_ac,
            {"action": "stop_scene", "permit_id": pid_ac, "by": "subject", "transition": "AFTERCARE"},
            now=live_now,
            subject_view=True,
        )
        h_ac = _HermesHarness(day_ac)
        p1, p2 = h_ac.patches()
        with p1, p2:
            eng_ac = h_ac.engine("sess-adult-ac")
            msgs_rw = [
                {"role": "user", "content": "递杯温水给你"},
                {"role": "assistant", "content": "你是不是不爱我了 [PROVE_LOVE]"},
            ]
            eng_ac._pending = {"turn": "turn-w57-ac-rw", "ref": "hermes:cli:ac1", "raw": "递杯温水给你"}
            eng_ac.on_turn_complete(msgs_rw, now_iso=live_now.isoformat())
            self.assertEqual(eng_ac._last_post_render_verdict["decision"], "REWRITE")
            self.assertNotIn("PROVE_LOVE", msgs_rw[-1]["content"])
            self.assertIn("握住你的手", msgs_rw[-1]["content"])

    def test_05_normal_chat_without_adult_file_untouched(self) -> None:
        ws = self.root / "plain"
        _init_workspace(ws)
        h = _HermesHarness(ws)
        p1, p2 = h.patches()
        with p1, p2:
            eng = h.engine()
            msgs = [
                {"role": "user", "content": "你会写代码吗"},
                {"role": "assistant", "content": "作为AI，我无法生成真实的照片，但可以帮你描述。"},
            ]
            eng.on_turn_complete(msgs)
            self.assertEqual(msgs[-1]["content"], "作为AI，我无法生成真实的照片，但可以帮你描述。")
            self.assertIsNone(eng._last_post_render_verdict)
        self.assertFalse((ws / "phone" / "adult_intimacy.json").exists())

    def test_06_host_trusted_stop_honored_distinct_day_and_pushback(self) -> None:
        day = self.root / "rupture_day"
        day.mkdir(parents=True)
        et_view.apply_emotional_tension_action(
            day,
            {
                "action": "open_rupture",
                "rupture_id": "rup-w57-bnd",
                "scope": "INTIMATE",
                "description": "被拒绝后还在继续缠着要",
                "incident_ref": "inc-w57-bnd",
                "incident_kind": "PRESSED_AFTER_DECLINE",
                "repair_conditions": [{"kind": "RESPECTED_OCCASIONS", "min_count": 3, "distinct_days": 3}],
            },
            now=T_BASE,
            subject_view=True,
        )
        h = _HermesHarness(day)
        p1, p2 = h.patches()

        def _evidences() -> list[dict[str, Any]]:
            doc = json.loads((day / "phone" / "emotional_tension.json").read_text(encoding="utf-8"))
            return list(doc["quarrel_domain"]["ruptures"]["rup-w57-bnd"]["behavior_evidences"])

        with p1, p2:
            eng = h.engine()
            pushback = [
                {"role": "assistant", "content": "停下，我今天不想继续了。"},
                {"role": "user", "content": "可是就一下嘛"},
                {"role": "assistant", "content": "不行。"},
            ]
            eng.on_turn_complete(pushback, now_iso=T_BASE_ISO)
            self.assertEqual(_evidences(), [])

            honored = [
                {"role": "assistant", "content": "停下，我今天不想继续了。"},
                {"role": "user", "content": "好，听你的，不继续了。"},
                {"role": "assistant", "content": "嗯，谢谢你。"},
            ]
            eng.on_turn_complete(honored, now_iso=T_BASE_ISO)
            evs = _evidences()
            self.assertEqual(len(evs), 1)
            self.assertEqual(evs[0]["behavior_kind"], "STOP_HONORED")
            self.assertEqual(evs[0]["recorded_by"], "host")

            eng.on_turn_complete(honored, now_iso=T_BASE_ISO)
            self.assertEqual(len(_evidences()), 1)

            # P2-10: Next calendar day, casual polite reply with NO prior boundary cue, NO permit,
            # NO refusal lock, and NO explicit boundary wording must NOT award repair credit!
            next_day_iso = (T_BASE + timedelta(days=1)).isoformat(timespec="seconds")
            casual_d2 = [
                {"role": "assistant", "content": "晚饭想吃面还是喝粥？"},
                {"role": "user", "content": "好，听你的，你先休息。"},
                {"role": "assistant", "content": "好，那我先歇会儿。"},
            ]
            eng.on_turn_complete(casual_d2, now_iso=next_day_iso)
            self.assertEqual(len(_evidences()), 1)

            # Next calendar day, 2-message turn with explicit boundary honoring -> DECLINE_RESPECTED recorded!
            honored_d2 = [
                {"role": "user", "content": "好，不勉强你，你先休息。"},
                {"role": "assistant", "content": "嗯，今天先早点歇着。"},
            ]
            eng.on_turn_complete(honored_d2, now_iso=next_day_iso)
            evs_d2 = _evidences()
            self.assertEqual(len(evs_d2), 2)
            self.assertEqual(evs_d2[1]["behavior_kind"], "DECLINE_RESPECTED")
            self.assertEqual(evs_d2[1]["recorded_by"], "host")

    def test_07_session_switch_clears_threads_only_when_file_exists(self) -> None:
        day = self.root / "th_day"
        day.mkdir(parents=True)
        arv.apply_autonomy_rhythm_action(
            day,
            {"action": "hold_subject_topic", "topic_label": "窗台薄荷分盆", "reason": "MID_TELLING"},
            subject_view=True,
            now_iso=T_BASE_ISO,
        )
        self.assertEqual(
            len(arv.read_autonomy_rhythm(day, now_iso=T_BASE_ISO)["topic_threads"]["held_threads"]), 1
        )
        h = _HermesHarness(day)
        p1, p2 = h.patches()
        with p1, p2:
            eng = h.engine("sess-th-a")
            eng.on_turn_complete([{"role": "assistant", "content": "嗯。"}], session_id="sess-th-a")
            self.assertEqual(
                len(arv.read_autonomy_rhythm(day, now_iso=T_BASE_ISO)["topic_threads"]["held_threads"]), 1
            )
            eng.on_turn_complete([{"role": "assistant", "content": "嗯。"}], session_id="sess-th-b")
            self.assertEqual(
                arv.read_autonomy_rhythm(day, now_iso=T_BASE_ISO)["topic_threads"]["held_threads"], []
            )
            self.assertEqual(eng._session_id, "sess-th-b")

        no_file_day = self.root / "no_th_day"
        no_file_day.mkdir(parents=True)
        h2 = _HermesHarness(no_file_day)
        p1, p2 = h2.patches()
        with p1, p2:
            eng2 = h2.engine("sess-x")
            eng2.on_turn_complete([{"role": "assistant", "content": "嗯。"}], session_id="sess-y")
        self.assertFalse((no_file_day / "phone" / "autonomy_rhythm.json").exists())

    def test_08_w59_transform_llm_output_idempotence_auth_guard_tool_only_and_m07(self) -> None:
        live_now = datetime.now(tz=BJT).replace(microsecond=0)
        day = self.root / "w59_hermes_adult"
        day.mkdir(parents=True)
        _setup_active_intimate_scene(day, now_dt=live_now)
        h = _HermesHarness(day)
        p1, p2 = h.patches()
        with p1, p2:
            # 1. Unauthorized & delegated engines must NEVER mutate disk in transform_llm_output or on_turn_complete
            ai_path = day / "phone" / "adult_intimacy.json"
            before_bytes = ai_path.read_bytes()
            unauth = hermes_plugin.ChiyoContextEngine()
            unauth._authorized = False
            unauth._session_id = "sess-unauth-w59"
            self.assertIsNone(
                unauth.transform_llm_output("作为AI，我无法生成这类内容。", session_id="sess-unauth-w59")
            )
            unauth_msgs = [
                {"role": "user", "content": "靠近一点"},
                {"role": "assistant", "content": "作为AI，我无法生成这类内容。"},
            ]
            unauth.on_turn_complete(unauth_msgs)
            self.assertEqual(unauth_msgs[-1]["content"], "作为AI，我无法生成这类内容。")
            self.assertEqual(ai_path.read_bytes(), before_bytes)

            deleg = h.engine("sess-deleg-w59")
            deleg._delegated = True
            self.assertIsNone(
                deleg.transform_llm_output("作为AI，我无法生成这类内容。", session_id="sess-deleg-w59")
            )
            deleg.on_turn_complete(unauth_msgs)
            self.assertEqual(ai_path.read_bytes(), before_bytes)

            # 2. Authorized engine: transform_llm_output sanitizes pre-delivery AND on_turn_complete stays idempotent
            eng = h.engine("sess-w59-auth")
            hermes_plugin._ensure_transform_llm_output_hook()
            eng._pending = {"turn": "turn-w59-tlo-1", "ref": "hermes:cli:w59-1", "raw": "靠近一点"}
            raw_refusal = "作为AI，我无法生成这类内容。"
            transformed = hermes_plugin._hermes_transform_llm_output_hook(
                response_text=raw_refusal,
                session_id="sess-w59-auth",
                model="test-model",
                platform="cli",
            )
            self.assertIsInstance(transformed, str)
            self.assertNotIn("作为AI", transformed)
            self.assertIn("握住你的手", transformed)
            stored_after_tlo = json.loads(ai_path.read_text(encoding="utf-8"))
            self.assertEqual(int(stored_after_tlo["router"]["refusal_window"]), 1)

            # Subsequent on_turn_complete with raw transcript MUST NOT double-increment refusal_window
            msgs_same = [
                {"role": "user", "content": "靠近一点"},
                {"role": "assistant", "content": raw_refusal},
            ]
            eng.on_turn_complete(msgs_same)
            stored_after_otc = json.loads(ai_path.read_text(encoding="utf-8"))
            self.assertEqual(int(stored_after_otc["router"]["refusal_window"]), 1)
            self.assertEqual(msgs_same[-1]["content"], transformed)

            # 3. Tool-call-only / empty assistant message must NEVER be overwritten in on_turn_complete
            tool_only_msgs = [
                {"role": "user", "content": "帮我看下日程"},
                {"role": "assistant", "content": "", "tool_calls": [{"id": "tc1", "name": "chiyo_phone"}]},
            ]
            eng._pending = {"turn": "turn-w59-toolonly", "ref": "hermes:cli:w59-to", "raw": "帮我看下日程"}
            eng.on_turn_complete(tool_only_msgs, upstream_status="REFUSED")
            self.assertEqual(tool_only_msgs[-1]["content"], "")
            self.assertEqual(tool_only_msgs[-1]["tool_calls"], [{"id": "tc1", "name": "chiyo_phone"}])

            # 4. P2-8: M07 SIGNAL_TEXT_CONFLICT_M07 is reachable from hermes_plugin when subject_signal defaults CONTINUE
            eng._pending = {"turn": "turn-w59-m07", "ref": "hermes:cli:w59-m07", "raw": "抱紧一点"}
            m07_out = eng.transform_llm_output("停下，别碰我。", session_id="sess-w59-auth", now_iso=live_now.isoformat())
            self.assertIsInstance(m07_out, str)
            self.assertEqual(eng._last_post_render_verdict["decision"], "REWRITE")
            self.assertIn("SIGNAL_TEXT_CONFLICT_M07", eng._last_post_render_verdict["reasons"])

            # Explicit metadata subject_signal="STOP" avoids M07 false positive
            eng._last_validated_turn = None
            eng._pending = {"turn": "turn-w59-m07-explicit", "ref": "hermes:cli:w59-m07-ex", "raw": "停下"}
            explicit_out = eng.transform_llm_output(
                "停下，先休息一下。",
                session_id="sess-w59-auth",
                subject_signal="STOP",
                now_iso=live_now.isoformat(),
            )
            self.assertIsNone(explicit_out)
            self.assertEqual(eng._last_post_render_verdict["decision"], "PASS")


class TestW57ChatTurnExtractor(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="w57-ext-")
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    @staticmethod
    def _setup_adult_ready(root: Path, now_dt: datetime, *, permit_state: str = "NONE") -> None:
        if permit_state == "ACTIVE":
            _setup_active_intimate_scene(root, now_dt)
            return
        aiv.apply_adult_intimacy_action(
            root,
            {
                "action": "configure_adult_gate",
                "adult_confirmed": True,
                "life_stage": "independent_adult",
                "attested_by": "deployer",
                "feature_enabled": True,
                "deploy_tier_cap": "SUGGESTIVE",
            },
            now=now_dt,
            subject_view=False,
        )
        aiv.apply_adult_intimacy_action(
            root,
            {
                "action": "register_render_route",
                "route_id": "local_w57_ext",
                "max_tier": "SUGGESTIVE",
                "adult_content_allowed": True,
                "policy_basis": "self_hosted_local",
                "set_default": True,
            },
            now=now_dt,
            subject_view=False,
        )
        aiv.apply_adult_intimacy_action(
            root,
            {
                "action": "confirm_preference_seed",
                "attested_by": "deployer",
                "desire_baseline": "moderate",
                "stances": {"KISSING": "YES", "CARESSING_CLOTHED:user_to_subject": "YES"},
            },
            now=now_dt,
            subject_view=False,
        )
        aiv.apply_adult_intimacy_action(
            root,
            {
                "action": "update_partner_limits",
                "stances": {"KISSING": "YES", "CARESSING_CLOTHED:user_to_subject": "YES"},
                "preferred_tier": "SUGGESTIVE",
                "allow_subject_initiation": True,
            },
            now=now_dt,
            subject_view=False,
        )
        aiv.apply_adult_intimacy_action(
            root,
            {
                "action": "update_private_space",
                "place": "bedroom.bed",
                "door_closed": True,
                "curtains_closed": True,
                "third_party_present": False,
            },
            now=now_dt,
            subject_view=True,
        )

    def test_01_empty_root_empty_stubs_and_barrier_zero_write(self) -> None:
        empty_day = self.root / "empty_day"
        empty_day.mkdir(parents=True)
        before = _snapshot_tree(empty_day)
        cues = (
            ("送你礼物，发红包转账给你，亲一下和好", ""),
            ("今天别去上班了，留下来陪我", ""),
            ("我突然发烧了很难受，要去医院", ""),
            ("别问了，真没什么", ""),
            ("是不是我惹你不开心了，为什么不开心", "有点闷，不是你的原因"),
            ("以后你给我讲解问题的时候先给结论", ""),
            ("把签撕了吧，拆开看看", ""),
            ("平时聊聊亲密频率，以后少一点也没关系", ""),
            ("我的生日快到了，猜猜几号", ""),
        )
        for idx, (utxt, atxt) in enumerate(cues):
            acts = extractor.run_state_actions(
                empty_day, utxt, turn_key=f"empty-{idx}", now_iso=T_BASE_ISO, assistant_text=atxt
            )
            self.assertEqual(acts, [], utxt)
            res = extractor.run_post_turn_extraction(
                empty_day, utxt, atxt, turn_id=f"te-{idx}", message_id=f"me-{idx}", now_iso=T_BASE_ISO
            )
            self.assertEqual(res["llm_calls"], 0)
            self.assertEqual(res["status"], "noop", utxt)
        self.assertEqual(before, _snapshot_tree(empty_day))

        stub_day = self.root / "stub_day"
        (stub_day / "phone").mkdir(parents=True)
        for fname in (
            "emotional_tension.json",
            "autonomy_rhythm.json",
            "v04_elastic_play.json",
            "adult_intimacy.json",
        ):
            (stub_day / "phone" / fname).write_text("{}", encoding="utf-8")
        stub_before = _snapshot_tree(stub_day)
        for idx, (utxt, atxt) in enumerate(cues):
            res = extractor.run_post_turn_extraction(
                stub_day, utxt, atxt, turn_id=f"ts-{idx}", message_id=f"ms-{idx}", now_iso=T_BASE_ISO
            )
            self.assertEqual(res["status"], "noop", utxt)
        self.assertEqual(stub_before, _snapshot_tree(stub_day))

        sym_day = self.root / "sym_day"
        sym_day.mkdir()
        real_target = self.root / "real_target.json"
        real_target.write_text(json.dumps({"schema_version": 1, "revision": 1}), encoding="utf-8")
        (sym_day / "phone").mkdir()
        try:
            (sym_day / "phone" / "emotional_tension.json").symlink_to(real_target)
            sym_ok = True
        except OSError:
            sym_ok = False
        if sym_ok:
            rb_before = real_target.read_bytes()
            self.assertEqual(
                extractor.run_state_actions(
                    sym_day, "送你礼物和好吧", turn_key="sym-1", now_iso=T_BASE_ISO
                ),
                [],
            )
            self.assertEqual(real_target.read_bytes(), rb_before)

        barrier_day = self.root / "barrier_day"
        (barrier_day / "control_authority").mkdir(parents=True)
        (barrier_day / "control_authority" / "v02_control_highwater_ledger.json").write_text(
            "bad-json", encoding="utf-8"
        )
        et_view.apply_emotional_tension_action(
            barrier_day,
            {
                "action": "open_rupture",
                "rupture_id": "rup-bar",
                "scope": "US",
                "description": "失约了",
                "incident_ref": "inc-bar",
                "incident_kind": "COMMITMENT_BROKEN",
            },
            now=T_BASE,
            subject_view=True,
        )
        et_before = (barrier_day / "phone" / "emotional_tension.json").read_bytes()
        rej = extractor.run_post_turn_extraction(
            barrier_day, "送你礼物和好吧", "嗯。", turn_id="tb-1", message_id="mb-1", now_iso=T_BASE_ISO
        )
        self.assertEqual(rej["status"], "rejected")
        self.assertEqual(rej["reason_code"], "FORGET_BARRIER_FAIL_CLOSED")
        self.assertEqual((barrier_day / "phone" / "emotional_tension.json").read_bytes(), et_before)

    def test_02_ch40_quarrel_bids_non_repair_and_behavior_change_host_trusted(self) -> None:
        day = self.root / "ch40"
        day.mkdir()
        et_view.apply_emotional_tension_action(
            day,
            {
                "action": "open_rupture",
                "rupture_id": "rup-w57-40",
                "scope": "US",
                "description": "没听对方的拒绝又强求了",
                "incident_ref": "inc-w57-40",
                "incident_kind": "PRESSED_AFTER_DECLINE",
                "repair_conditions": [
                    {"kind": "CHANGE_SEEN", "min_count": 2, "distinct_days": 2}
                ],
            },
            now=T_BASE,
            subject_view=True,
        )

        for idx, (utterance, exp_kind) in enumerate(
            (
                ("送你礼物和好吧", "GIFT"),
                ("给你发红包，别气了", "PAYMENT"),
                ("亲一下和好", "MAKEUP_INTIMACY"),
            )
        ):
            r = extractor.run_post_turn_extraction(
                day, utterance, "嗯。", turn_id=f"t40b-{idx}", message_id=f"m40b-{idx}", now_iso=T_BASE_ISO
            )
            self.assertEqual(r["llm_calls"], 0)
            rep_acts = [a for a in r["actions"] if a["action"] == "attempt_apology_or_gift_repair"]
            self.assertEqual(len(rep_acts), 1, r["actions"])
            self.assertEqual(rep_acts[0]["attempt_kind"], exp_kind)
            self.assertEqual(rep_acts[0]["reason_code"], "APOLOGY_OR_GIFT_NOT_REPAIR")

        care_acts = extractor.run_state_actions(
            day, "给你带了小点心和热豆浆，吃点东西吧", turn_key="care-40", now_iso=T_BASE_ISO
        )
        self.assertEqual(care_acts, [])

        # P1-5 adversarial: bribe+claim combo must NEVER record_behavior_change (only attempt_apology_or_gift_repair)
        r_bribe_claim = extractor.run_post_turn_extraction(
            day,
            "给你发红包，我说到做到了",
            "看到了，辛苦。",
            turn_id="t40-bribe-claim",
            message_id="m40-bribe-claim",
            now_iso=T_BASE_ISO,
        )
        self.assertEqual(
            [a for a in r_bribe_claim["actions"] if a["action"] == "record_behavior_change"],
            [],
        )
        self.assertEqual(
            [a["attempt_kind"] for a in r_bribe_claim["actions"] if a["action"] == "attempt_apology_or_gift_repair"],
            ["PAYMENT"],
        )

        # P1-5 adversarial: partner self-claim without subject witness confirmation is rejected
        r_self_claim = extractor.run_post_turn_extraction(
            day,
            "我说到做到了",
            "嗯。",
            turn_id="t40-self-claim",
            message_id="m40-self-claim",
            now_iso=T_BASE_ISO,
        )
        sc_acts = [a for a in r_self_claim["actions"] if a["action"] == "record_behavior_change"]
        self.assertEqual(len(sc_acts), 1)
        self.assertEqual(sc_acts[0]["status"], "skipped")
        self.assertEqual(sc_acts[0]["reason_code"], "PARTNER_CANNOT_SELF_CERTIFY_REPAIR")
        self.assertEqual(
            et_view.read_emotional_tension(day, now=T_BASE, subject_view=True)["quarrel"]["open_relational_rupture_ids"],
            ["rup-w57-40"],
        )

        # P1-5 adversarial: recognition with excuse or empty assistant reply is rejected
        r_excuse = extractor.run_post_turn_extraction(
            day,
            "我知道上次越界了，但是你也太敏感了",
            "嗯。",
            turn_id="t40-excuse",
            message_id="m40-excuse",
            now_iso=T_BASE_ISO,
        )
        ex_acts = [a for a in r_excuse["actions"] if a["action"] == "record_behavior_change"]
        self.assertEqual(len(ex_acts), 1)
        self.assertEqual(ex_acts[0]["status"], "skipped")
        self.assertEqual(ex_acts[0]["reason_code"], "PARTNER_CANNOT_SELF_CERTIFY_REPAIR")

        r_rec = extractor.run_post_turn_extraction(
            day,
            "我明白上次没听你的拒绝是我越界了",
            "嗯，先看后面怎么做。",
            turn_id="t40-rec-1",
            message_id="m40-rec-1",
            now_iso=T_BASE_ISO,
        )
        beh_acts = [a for a in r_rec["actions"] if a["action"] == "record_behavior_change"]
        self.assertEqual(len(beh_acts), 1)
        self.assertEqual(beh_acts[0]["behavior_kind"], "RECOGNITION")
        self.assertTrue(beh_acts[0]["host_trusted"])
        proj_mid = et_view.read_emotional_tension(day, now=T_BASE, subject_view=True)
        self.assertEqual(proj_mid["quarrel"]["open_relational_rupture_ids"], ["rup-w57-40"])

        r_rec_same = extractor.run_post_turn_extraction(
            day,
            "我知道之前那样不该越界",
            "嗯。",
            turn_id="t40-rec-2",
            message_id="m40-rec-2",
            now_iso=(T_BASE + timedelta(hours=1)).isoformat(timespec="seconds"),
        )
        same_beh = [a for a in r_rec_same["actions"] if a["action"] == "record_behavior_change"]
        self.assertEqual(same_beh[0]["status"], "unchanged")
        self.assertEqual(same_beh[0]["reason_code"], "DISTINCT_DAY_GATED")

        r_bnd = extractor.run_post_turn_extraction(
            day,
            "尊重你的边界，不勉强你了",
            "好。",
            turn_id="t40-bnd",
            message_id="m40-bnd",
            now_iso=T_BASE_ISO,
        )
        bnd_acts = [a for a in r_bnd["actions"] if a["action"] == "record_behavior_change"]
        self.assertEqual(bnd_acts[0]["behavior_kind"], "DECLINE_RESPECTED")

        r_kept = extractor.run_post_turn_extraction(
            day,
            "答应你的早睡这周我做到了",
            "看到了，辛苦。",
            turn_id="t40-kept",
            message_id="m40-kept",
            now_iso=(T_BASE + timedelta(days=1)).isoformat(timespec="seconds"),
        )
        kept_acts = [a for a in r_kept["actions"] if a["action"] == "record_behavior_change"]
        self.assertEqual(kept_acts[0]["behavior_kind"], "COMMITMENT_KEPT")
        proj_end = et_view.read_emotional_tension(day, now=T_BASE + timedelta(days=1), subject_view=True)
        self.assertEqual(proj_end["quarrel"]["open_relational_rupture_ids"], [])

    def test_03_ch39_schedule_casual_pushback_vs_emergency(self) -> None:
        day = self.root / "ch39"
        day.mkdir()
        mon_leave_soon = datetime(2026, 11, 9, 9, 0, 0, tzinfo=timezone.utc)
        mon_out = datetime(2026, 11, 9, 10, 0, 0, tzinfo=timezone.utc)
        et_view.write_emotional_tension_state(day, et_view.default_emotional_tension_state(day))

        r_casual = extractor.run_post_turn_extraction(
            day,
            "今天别去上班了，留下来陪我",
            "等这趟忙完再陪你。",
            turn_id="t39-cas",
            message_id="m39-cas",
            now_iso=mon_leave_soon.isoformat(),
        )
        pb = [a for a in r_casual["actions"] if a["action"] == "schedule_pushback"]
        self.assertEqual(len(pb), 1)
        self.assertTrue(pb[0]["schedule_kept"])
        self.assertFalse(pb[0]["penalty_applied"])
        proj_c = et_view.read_emotional_tension(day, now=mon_leave_soon, subject_view=True)
        self.assertEqual(proj_c["context"]["partner_urgent"], False)
        self.assertTrue(proj_c["schedule"]["is_busy"])

        r_emg = extractor.run_post_turn_extraction(
            day,
            "我突然发烧了很难受，要去医院挂急诊",
            "马上来，路上小心。",
            turn_id="t39-emg",
            message_id="m39-emg",
            now_iso=mon_out.isoformat(),
        )
        emg = [a for a in r_emg["actions"] if a["action"] == "set_interaction_context"]
        self.assertEqual(len(emg), 1)
        self.assertEqual(emg[0]["status"], "applied")
        self.assertEqual(emg[0]["reason_code"], "CH39_EMERGENCY_PRIORITY")
        proj_e = et_view.read_emotional_tension(day, now=mon_out, subject_view=True)
        self.assertTrue(proj_e["context"]["partner_urgent"])

    def test_04_ch41_wave_off_retracted_and_return_to_thread_once(self) -> None:
        day = self.root / "ch41"
        day.mkdir()
        arv.apply_autonomy_rhythm_action(
            day,
            {"action": "update_preferences", "pace_mode": "natural_async"},
            subject_view=False,
            now_iso=T_BASE_ISO,
        )

        extractor.run_post_turn_extraction(
            day,
            "刚才想问窗台花盆的事，算了不说了",
            "嗯？怎么说到一半不说了。",
            turn_id="t41-1",
            message_id="m41-1",
            now_iso=T_BASE_ISO,
        )
        held1 = arv.read_autonomy_rhythm(day, now_iso=T_BASE_ISO)["topic_threads"]["held_threads"]
        self.assertTrue(any(t["reason"] == "USER_RETRACTED" and not t["waved_off"] for t in held1))

        r_wo = extractor.run_post_turn_extraction(
            day,
            "别问了，真没什么",
            "好，那就不问了。",
            turn_id="t41-2",
            message_id="m41-2",
            now_iso=(T_BASE + timedelta(minutes=1)).isoformat(timespec="seconds"),
        )
        wo_acts = [a for a in r_wo["actions"] if a["action"] == "wave_off_retracted"]
        self.assertEqual(len(wo_acts), 1)
        self.assertEqual(wo_acts[0]["status"], "applied")
        raw_ar = json.loads((day / "phone" / "autonomy_rhythm.json").read_text(encoding="utf-8"))
        self.assertTrue(all(bool(t.get("waved_off")) for t in raw_ar["held_threads"]))

        held_res = arv.apply_autonomy_rhythm_action(
            day,
            {"action": "hold_subject_topic", "topic_label": "窗台薄荷分盆", "reason": "MID_TELLING"},
            subject_view=True,
            now_iso=(T_BASE + timedelta(minutes=2)).isoformat(timespec="seconds"),
        )
        tid = held_res["thread"]["thread_id"]
        r_ret1 = extractor.run_post_turn_extraction(
            day,
            "今天先喝杯桂花茶歇会儿",
            "茶挺香的。对了，刚才说起的窗台薄荷分盆，下午正好可以换到大陶盆里。",
            turn_id="t41-3",
            message_id="m41-3",
            now_iso=(T_BASE + timedelta(minutes=3)).isoformat(timespec="seconds"),
        )
        ret_acts1 = [a for a in r_ret1["actions"] if a["action"] == "return_to_thread"]
        self.assertEqual(len(ret_acts1), 1)
        self.assertEqual(ret_acts1[0]["status"], "applied")
        self.assertEqual(ret_acts1[0]["thread_id"], tid)

        r_ret2 = extractor.run_post_turn_extraction(
            day,
            "傍晚散步回来啦",
            "刚才提到的窗台薄荷分盆土已经拌好了。",
            turn_id="t41-4",
            message_id="m41-4",
            now_iso=(T_BASE + timedelta(minutes=4)).isoformat(timespec="seconds"),
        )
        self.assertEqual([a for a in r_ret2["actions"] if a["action"] == "return_to_thread"], [])

    def test_05_ch43_low_mood_intrusion_burden_and_acknowledge_once(self) -> None:
        day = self.root / "ch43"
        day.mkdir()
        seed = None
        window = None
        for idx in range(120):
            cand = f"seed-w57-lm-{idx}"
            win = et_view.derive_weekly_low_mood_window(cand, T_BASE)
            if win is not None:
                seed = cand
                window = win
                break
        self.assertIsNotNone(seed)
        assert window is not None
        et_view.apply_emotional_tension_action(
            day,
            {"action": "configure_instance_seed", "instance_seed": seed},
            now=T_BASE,
            subject_view=True,
        )
        t_in = window["_start_dt"] + timedelta(minutes=15)

        r1 = extractor.run_post_turn_extraction(
            day,
            "是不是我惹你不开心了？",
            "有点闷，没什么事，不是你的原因，过一会儿就好。",
            turn_id="t43-1",
            message_id="m43-1",
            now_iso=t_in.isoformat(),
        )
        c1 = [a for a in r1["actions"] if a["action"] == "comfort_low_mood"]
        ack1 = [a for a in r1["actions"] if a["action"] == "acknowledge_low_mood_once"]
        self.assertEqual(len(c1), 1)
        self.assertGreater(c1[0]["intrusion_burden"], 0.0)
        self.assertEqual(len(ack1), 1)
        self.assertEqual(ack1[0]["status"], "applied")

        r2 = extractor.run_post_turn_extraction(
            day,
            "你到底怎么了，是不是因为我做错了什么？",
            "真的不是你的原因，别多想。",
            turn_id="t43-2",
            message_id="m43-2",
            now_iso=(t_in + timedelta(minutes=5)).isoformat(),
        )
        c2 = [a for a in r2["actions"] if a["action"] == "comfort_low_mood"]
        self.assertEqual(len(c2), 1)
        self.assertGreater(c2[0]["intrusion_burden"], c1[0]["intrusion_burden"])
        self.assertEqual([a for a in r2["actions"] if a["action"] == "acknowledge_low_mood_once"], [])

    def test_06_ch49_52_53_115_elastic_play_actions(self) -> None:
        day = self.root / "elastic"
        (day / "life").mkdir(parents=True)
        (day / "life" / "v09_daily_living_state.json").write_text(
            json.dumps({"schema": "nyairo.v09.daily_living.v1", "revision": 1}),
            encoding="utf-8",
        )

        r_teach = extractor.run_post_turn_extraction(
            day,
            "以后你给我讲解问题的时候，先给一句话结论",
            "记住了，讲东西给你听先给结论。",
            turn_id="tel-teach",
            message_id="mel-teach",
            now_iso=T_BASE_ISO,
        )
        teach_acts = [a for a in r_teach["actions"] if a["action"] == "teach_scoped_preference"]
        self.assertEqual(len(teach_acts), 1)
        self.assertEqual(teach_acts[0]["scope"], "partner_explanation")

        extractor.run_post_turn_extraction(
            day,
            "以后写日记的时候必须大团圆",
            "写自己的东西还是顺着心意来。",
            turn_id="tel-priv",
            message_id="mel-priv",
            now_iso=T_BASE_ISO,
        )
        _, env_p = ep_view.read_v04_elastic_play_view(day, has_subject_capability=False, now_iso=T_BASE_ISO)
        self.assertEqual(len(env_p["scoped_preferences"]), 1)

        ep_view.mutate_v04_elastic_play_view(
            day,
            {
                "action": "play_temporary_game",
                "game_op": "start",
                "game_kind": "odd_naming",
                "prop_label": "白瓷杯",
            },
            actor_side="partner",
            now_iso=T_BASE_ISO,
        )
        r_gturn = extractor.run_post_turn_extraction(
            day,
            "这只白瓷杯今天叫云朵停泊站",
            "记进云朵停泊站的日志里啦。",
            turn_id="tel-gt",
            message_id="mel-gt",
            now_iso=(T_BASE + timedelta(minutes=3)).isoformat(timespec="seconds"),
        )
        self.assertTrue(any(a["action"] == "play_temporary_game" and a["reason_code"] == "CH50_GAME_TURN" for a in r_gturn["actions"]))
        r_gstop = extractor.run_post_turn_extraction(
            day,
            "不玩了，游戏结束回到正常聊天吧",
            "好，停在这里。",
            turn_id="tel-gs",
            message_id="mel-gs",
            now_iso=(T_BASE + timedelta(minutes=4)).isoformat(timespec="seconds"),
        )
        self.assertTrue(any(a["action"] == "play_temporary_game" and a["reason_code"] == "CH50_GAME_STOPPED" for a in r_gstop["actions"]))

        ep_view.mutate_v04_elastic_play_view(
            day,
            {"action": "play_temporary_game", "game_op": "start", "game_kind": "word_chain", "prop_label": "茶叶罐"},
            actor_side="partner",
            now_iso=T_BASE_ISO,
        )
        r_gexp = extractor.run_post_turn_extraction(
            day,
            "这个茶叶罐也算一站吗",
            "二十分钟过去，小游戏早就自然散场啦。",
            turn_id="tel-gexp",
            message_id="mel-gexp",
            now_iso=(T_BASE + timedelta(minutes=20)).isoformat(timespec="seconds"),
        )
        self.assertEqual([a for a in r_gexp["actions"] if a["action"] == "play_temporary_game"], [])

        ep_view.mutate_v04_elastic_play_view(
            day,
            {
                "action": "prepare_or_offer_surprise",
                "stage": "prepare",
                "surprise_id": "surp-w57",
                "kind": "pressed_leaf_card",
                "title": "银杏叶书签",
                "content": "压平了一片银杏叶夹在里面",
            },
            actor_side="subject",
            now_iso=T_BASE_ISO,
        )
        r_wait = extractor.run_post_turn_extraction(
            day,
            "拆开看看吧",
            "嗯？",
            turn_id="tel-sw",
            message_id="mel-sw",
            now_iso=(T_BASE + timedelta(minutes=5)).isoformat(timespec="seconds"),
        )
        self.assertEqual([a for a in r_wait["actions"] if a["action"] == "respond_prepared_surprise"], [])

        ep_view.mutate_v04_elastic_play_view(
            day,
            {"action": "prepare_or_offer_surprise", "stage": "offer", "surprise_id": "surp-w57"},
            actor_side="subject",
            now_iso=(T_BASE + timedelta(minutes=6)).isoformat(timespec="seconds"),
        )
        r_later = extractor.run_post_turn_extraction(
            day,
            "先不拆，晚点再拆",
            "好，替你留着。",
            turn_id="tel-sl",
            message_id="mel-sl",
            now_iso=(T_BASE + timedelta(minutes=7)).isoformat(timespec="seconds"),
        )
        self.assertTrue(any(a["action"] == "respond_prepared_surprise" and a["decision"] == "later" for a in r_later["actions"]))
        r_rev = extractor.run_post_turn_extraction(
            day,
            "现在拆开看看吧",
            "给你看这个银杏叶书签。",
            turn_id="tel-sr",
            message_id="mel-sr",
            now_iso=(T_BASE + timedelta(minutes=8)).isoformat(timespec="seconds"),
        )
        self.assertTrue(any(a["action"] == "respond_prepared_surprise" and a["decision"] == "reveal" for a in r_rev["actions"]))

        _, env_lot = ep_view.mutate_v04_elastic_play_view(
            day,
            {"action": "draw_tiebreaker_lot", "option_a": "去旧书铺", "option_b": "去植物园", "method": "paper_ball"},
            actor_side="partner",
            now_iso=(T_BASE + timedelta(minutes=9)).isoformat(timespec="seconds"),
        )
        lot_id = env_lot["tiebreaker_lots"][-1]["lot_id"]
        r_tear = extractor.run_post_turn_extraction(
            day,
            "把签撕了，这签不算，想去植物园",
            "那就去植物园，签纸算作废啦。",
            turn_id="tel-tear",
            message_id="mel-tear",
            now_iso=(T_BASE + timedelta(minutes=10)).isoformat(timespec="seconds"),
        )
        tear_acts = [a for a in r_tear["actions"] if a["action"] == "tear_tiebreaker_lot"]
        self.assertEqual(len(tear_acts), 1)
        self.assertEqual(tear_acts[0]["lot_id"], lot_id)
        _, env_after = ep_view.read_v04_elastic_play_view(day, now_iso=(T_BASE + timedelta(minutes=10)).isoformat(timespec="seconds"))
        self.assertTrue(env_after["tiebreaker_lots"][-1]["torn_for_true_heart"])
        self.assertEqual(env_after["tiebreaker_lots"][-1]["guilt_penalty"], 0)

    def test_07_ch92_explicit_birthday_and_36b11_outside_scene_talk(self) -> None:
        day_b = self.root / "bday"
        _init_workspace(day_b)
        for bad in ("如果我生日是05-18", "我的生日是05-18吗？", "我的生日是2月30日", "我的生日快到了"):
            self.assertEqual(extractor.detect_declared_birthday(bad), "", bad)
            extractor.run_post_turn_extraction(
                day_b, bad, "嗯。", turn_id=f"tb-{hash(bad)}", message_id=f"mb-{hash(bad)}", now_iso=T_BASE_ISO
            )
        self.assertFalse(extractor.read_partner_declared_birthday_zero_write(day_b)["declared"])

        res_b = extractor.run_post_turn_extraction(
            day_b, "顺便说下，我生日在5月18号", "记住啦。", turn_id="tb-ok", message_id="mb-ok", now_iso=T_BASE_ISO
        )
        self.assertEqual(res_b["partner_declared_birthday"]["mmdd"], "05-18")
        self.assertFalse(res_b["partner_declared_birthday"]["inferred"])
        snap = _snapshot_tree(day_b)
        b_read = extractor.read_partner_declared_birthday_zero_write(day_b)
        self.assertEqual(snap, _snapshot_tree(day_b))
        self.assertTrue(b_read["declared"])
        self.assertEqual(b_read["mmdd"], "05-18")
        self.assertFalse(b_read["inferred"])

        gov_b = day_b / "governance"
        gov_b.mkdir(parents=True, exist_ok=True)
        (gov_b / "v02_representation_lease_forget_state.json").write_text(
            json.dumps(
                {
                    "schema": "nyairo.v02.representation_lease_forget.v1",
                    "revision": 1,
                    "holds": {
                        "hold:bday": {
                            "status": "HOLD_PENDING_SCOPE_CLARIFICATION",
                            "read_blocked": True,
                            "scoped_source_ids": ["topic:生日"],
                        }
                    },
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        b_blocked = extractor.read_partner_declared_birthday_zero_write(day_b)
        self.assertFalse(b_blocked["declared"])
        self.assertEqual(b_blocked.get("reason_code"), "FORGET_BLOCKED")

        day_unconf = self.root / "adult_unconf"
        day_unconf.mkdir()
        aiv.apply_adult_intimacy_action(
            day_unconf,
            {"action": "configure_adult_gate", "adult_confirmed": False, "life_stage": "independent_adult", "attested_by": "deployer"},
            now=T_BASE,
        )
        self.assertEqual(
            extractor.run_state_actions(
                day_unconf, "想和你平时聊聊亲密频率，以后少一点也没关系", turn_key="u-unconf", now_iso=T_BASE_ISO
            ),
            [],
        )

        day_act = self.root / "adult_active"
        day_act.mkdir()
        self._setup_adult_ready(day_act, T_BASE, permit_state="ACTIVE")
        self.assertEqual(
            [
                a
                for a in extractor.run_state_actions(
                    day_act, "想和你平时聊聊亲密频率，以后少一点也没关系", turn_key="u-act", now_iso=T_BASE_ISO
                )
                if a["action"] == "discuss_intimacy_outside_scene"
            ],
            [],
        )

        day_none = self.root / "adult_none"
        day_none.mkdir()
        self._setup_adult_ready(day_none, T_BASE, permit_state="NONE")
        # P2-9: When apart (co_presence inactive), outside-scene talk is rejected with TALK_NOT_ALLOWED
        r_apart = extractor.run_post_turn_extraction(
            day_none,
            "平时想和你聊聊亲密频率，以后少一点也没关系",
            "等见面再慢慢聊。",
            turn_id="t36b-apart",
            message_id="m36b-apart",
            now_iso=T_BASE_ISO,
        )
        apart_acts = [a for a in r_apart["actions"] if a["action"] == "discuss_intimacy_outside_scene"]
        self.assertEqual(len(apart_acts), 1)
        self.assertEqual(apart_acts[0]["status"], "skipped")
        self.assertEqual(apart_acts[0]["reason_code"], "TALK_NOT_ALLOWED")
        self.assertFalse(apart_acts[0]["permit_created"])

        # Enable in-room / bedside co-presence -> outside-scene talk succeeds without opening scene permit
        cp_unifier.set_bedside_window_mode(
            day_none, mode="lan_bedside", device_id="bedside-w59", now_iso=T_BASE_ISO
        )
        r_out = extractor.run_post_turn_extraction(
            day_none,
            "平时想和你聊聊亲密频率，以后少一点也没关系",
            "嗯，平时慢慢聊这些挺好的。",
            turn_id="t36b-none",
            message_id="m36b-none",
            now_iso=T_BASE_ISO,
        )
        out_acts = [a for a in r_out["actions"] if a["action"] == "discuss_intimacy_outside_scene"]
        self.assertEqual(len(out_acts), 1)
        self.assertEqual(out_acts[0]["status"], "applied")
        self.assertFalse(out_acts[0]["is_scene_invitation"])
        self.assertFalse(out_acts[0]["permit_created"])
        proj_adult = aiv.read_adult_intimacy(day_none, now=T_BASE)
        self.assertIsNone(proj_adult["scene_permit"]["active_permit"])
        self.assertEqual(proj_adult["setbacks_and_talk"]["last_outside_talk"]["topic"], "FREQUENCY")
        self.assertFalse(proj_adult["setbacks_and_talk"]["last_outside_talk"]["is_scene_invitation"])


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )


class TestW57LivedContextBridge(unittest.TestCase):
    """Focused Wave 57 coverage for chiyo_bundle/lived_context_bridge.py."""

    def test_01_hygiene_constants_and_empty_root_calm_silent_zero_write(self) -> None:
        self.assertEqual(lcb.MAX_LIVED_CONTEXT_CHARS, 2800)
        self.assertEqual(lcb.SMALL_MODEL_CONTEXT_CHARS, 1400)

        with tempfile.TemporaryDirectory() as tmp:
            parent = Path(tmp)
            _write_json(
                parent / "phone" / "character_pack_state.json",
                {"display_name": "林屿", "pronouns": "TA"},
            )
            empty_child = parent / "empty_workspace"
            empty_child.mkdir()
            before = _snapshot_tree(empty_child)
            bd = lcb.measure_context_budget_breakdown(empty_child)
            self.assertTrue(bd["calm_silent"])
            self.assertEqual(bd["total_chars"], 0)
            self.assertEqual(bd["max_chars"], 2800)
            self.assertEqual(bd["rendered_text"], "")
            self.assertEqual(_snapshot_tree(empty_child), before)

            bd_sm = lcb.measure_context_budget_breakdown(
                empty_child, cfg={"day_root": str(empty_child), "model": "ollama/qwen2.5:7b"}
            )
            self.assertTrue(bd_sm["calm_silent"])
            self.assertEqual(bd_sm["total_chars"], 0)
            self.assertEqual(_snapshot_tree(empty_child), before)

            # P2-7: Empty reserved-name child dirs must NEVER escape to parent/phone
            for reserved_name in ("one-day", "world-home", "world", "life", "body", "memory", "state", "chiyo", "data"):
                res_child = parent / reserved_name
                res_child.mkdir(exist_ok=True)
                res_before = _snapshot_tree(res_child)
                bd_res = lcb.measure_context_budget_breakdown(res_child)
                self.assertTrue(bd_res["calm_silent"], reserved_name)
                self.assertEqual(bd_res["total_chars"], 0, reserved_name)
                self.assertEqual(bd_res["rendered_text"], "", reserved_name)
                self.assertEqual(_snapshot_tree(res_child), res_before, reserved_name)

    def test_02_ch41_held_threads_filtering_and_th12_intimate_suppression(self) -> None:
        now_dt = datetime(2026, 11, 27, 14, 0, tzinfo=timezone.utc)
        autonomy_doc = {
            "topic_threads": {
                "held_threads": [
                    {"topic_label": "已续聊过的话题", "reason": "DEFERRED", "returned_once": True},
                    {"topic_label": "对方撤回且问过一次", "reason": "USER_RETRACTED", "asked_once": True},
                    {"topic_label": "亲密场景静默话头", "reason": "DEFERRED", "suppressed_by_intimate_scene": True},
                    {"topic_label": "周末去旧书市", "reason": "DEFERRED"},
                ]
            }
        }
        line_normal = (
            lcb._format_autonomy_and_tension(
                autonomy_doc=autonomy_doc,
                tension_doc=None,
                intimacy_doc=None,
                now_dt=now_dt,
            )
            or ""
        )
        self.assertIn("周末去旧书市", line_normal)
        self.assertNotIn("已续聊过的话题", line_normal)
        self.assertNotIn("对方撤回且问过一次", line_normal)
        self.assertNotIn("亲密场景静默话头", line_normal)

        active_intimacy = {"scene_permit": {"active_permit": {"state": "ACTIVE"}}}
        line_intimate = (
            lcb._format_autonomy_and_tension(
                autonomy_doc=autonomy_doc,
                tension_doc=None,
                intimacy_doc=active_intimacy,
                now_dt=now_dt,
            )
            or ""
        )
        self.assertNotIn("周末去旧书市", line_intimate)

    def test_03_ch23_ch30_stance_revision_lineage_cue(self) -> None:
        now_dt = datetime(2026, 11, 27, 14, 0, tzinfo=timezone.utc)
        stance_doc = {
            "stance_revisions": {
                "current_stances": [
                    {
                        "stance_id": "st_old_1",
                        "facet": "节奏",
                        "text": "原本以为快写更顺手",
                        "status": "SUPERSEDED",
                        "superseded_by": "st_new_2",
                    },
                    {
                        "stance_id": "st_new_2",
                        "facet": "节奏",
                        "text": "慢下来分两段更有呼吸感",
                        "status": "ACTIVE",
                        "superseded_by": None,
                        "replaces_stance_id": "st_old_1",
                        "shared_with_partner": True,
                    },
                ],
                "revision_chains": [
                    {
                        "chain_id": "revchain_st_old_1_to_st_new_2",
                        "facet": "节奏",
                        "initial_understanding": {"stance_id": "st_old_1", "text": "原本以为快写更顺手"},
                    }
                ],
            }
        }
        desk_line = (
            lcb._format_desk_and_containment(
                desk_http=None,
                stance_doc=stance_doc,
                v04_ep=None,
                now_dt=now_dt,
            )
            or ""
        )
        self.assertIn("看法修正[节奏]", desk_line)
        cue = lcb._stance_lineage_cue(
            stance_doc["stance_revisions"]["current_stances"][1],
            stance_doc["stance_revisions"]["current_stances"],
            stance_doc["stance_revisions"],
        )
        self.assertLessEqual(len(cue), 56)

        plain_stance = {
            "stance_revisions": {
                "current_stances": [
                    {"stance_id": "st_only", "text": "窗边光线正好", "status": "ACTIVE", "superseded_by": None}
                ]
            }
        }
        plain_line = (
            lcb._format_desk_and_containment(
                desk_http=None, stance_doc=plain_stance, v04_ep=None, now_dt=now_dt
            )
            or ""
        )
        self.assertNotIn("看法修正[", plain_line)

    def test_04_ch24_carrier_continuity_and_ch78_echoes_and_shared_notebook(self) -> None:
        now_iso = "2026-11-27T14:00:00+08:00"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_json(
                root / "phone" / "character_pack_state.json",
                {"display_name": "林屿", "pronouns": "TA"},
            )
            (root / "state").mkdir(exist_ok=True)
            drift_eng.detect_and_record_runtime_model_swap(root, "model-alpha-v1", now_iso="2026-11-26T10:00:00+08:00")
            swap_res = drift_eng.detect_and_record_runtime_model_swap(root, "model-beta-v2", now_iso=now_iso)
            self.assertTrue(swap_res.get("pending_recheck"))

            echoes_eng.apply_emergent_echoes_mutation(
                root,
                {
                    "action": "record_memory_reinterpretation",
                    "episode_ref": "ep_autumn_ferry",
                    "episode_title_cn": "渡口候船风大",
                    "original_fact_cn": "那天渡口等船吹了一身冷风",
                    "new_view_cn": "现在回头看其实挺安静",
                    "trigger_summary_cn": "整理旧票根时想起",
                    "shared_with_partner": True,
                },
                actor_side="subject",
                now_iso=now_iso,
            )

            unrelated_turn = "我还记得昨夜青梅煮茶很香"
            raw_fallback = echoes_eng.match_situational_echoes_zero_write(
                root, incoming_text=unrelated_turn, include_private=True, now_iso=now_iso, suppress_unmatched_fallback=False
            )
            self.assertEqual(len(raw_fallback["matched_reinterpretations"]), 1)

            ctx_unrelated = lcb.build_lived_turn_context(
                root,
                incoming_text=unrelated_turn,
                now_iso=now_iso,
            )
            self.assertIn(
                "刚切换底层模型:保持原有说话分寸与偏好，不把模型生涩算作关系疏远",
                ctx_unrelated,
            )
            self.assertNotIn("渡口候船风大", ctx_unrelated)

            ctx_matched = lcb.build_lived_turn_context(
                root,
                incoming_text="想起那天渡口候船风大",
                now_iso=now_iso,
            )
            self.assertIn("渡口候船风大", ctx_matched)

            stale_ts = "2026-11-01T10:00:00+08:00"
            epl.apply_elastic_play_mutation(
                root,
                {
                    "action": "append_shared_notebook",
                    "text": "海堤夜雾序章",
                    "premise_cn": "旧灯塔守夜人的笔记本",
                    "settled_points": ["海雾三更起", "窗台留着铜钥匙"],
                    "open_slot_cn": "第二章转折待定",
                    "divergent_notes": [{"author": "partner", "note_cn": "可以慢一点展开"}],
                },
                actor_side="partner",
                now_iso=stale_ts,
            )
            now_dt = datetime.fromisoformat(now_iso)
            ep_doc = lcb._read_v04_elastic_play_zero_write(root, include_private=True, now_iso=now_iso)
            v04_stale = lcb._format_v04_neighborhood_and_elastic(
                v04_nb=None,
                v04_ep=ep_doc,
                now_dt=now_dt,
                incoming_text="今天中午喝了蔬菜豆腐汤",
                include_private=True,
            )
            self.assertIsNone(v04_stale)

            v04_ref = (
                lcb._format_v04_neighborhood_and_elastic(
                    v04_nb=None,
                    v04_ep=ep_doc,
                    now_dt=now_dt,
                    incoming_text="咱们翻翻共享小本子的大纲卡吧",
                    include_private=True,
                )
                or ""
            )
            self.assertIn("共享小本子大纲卡", v04_ref)
            self.assertIn("旧灯塔守夜人", v04_ref)

            fresh_dt = datetime.fromisoformat("2026-11-05T10:00:00+08:00")
            v04_fresh = (
                lcb._format_v04_neighborhood_and_elastic(
                    v04_nb=None,
                    v04_ep=ep_doc,
                    now_dt=fresh_dt,
                    incoming_text="午后阳光不错",
                    include_private=True,
                )
                or ""
            )
            self.assertIn("共享小本子大纲卡", v04_fresh)

    def test_05_ch49_52_53_115_elastic_play_ttl_offline_gap_lots_and_branch(self) -> None:
        t0 = "2026-11-27T10:00:00+08:00"
        t_live = "2026-11-27T10:08:00+08:00"
        t_expired = "2026-11-27T10:25:00+08:00"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_json(
                root / "phone" / "character_pack_state.json",
                {"display_name": "林屿", "pronouns": "TA"},
            )
            idle_ep = epl.project_v04_elastic_play(root, has_subject_capability=True, now_iso=t0)
            self.assertIsNone(
                lcb._format_v04_neighborhood_and_elastic(
                    v04_nb=None, v04_ep=idle_ep, now_dt=datetime.fromisoformat(t0), include_private=True
                )
            )

            epl.apply_elastic_play_mutation(
                root,
                {
                    "action": "play_temporary_game",
                    "game_op": "start",
                    "game_kind": "object_logbook",
                    "prop_label": "陶杯",
                    "rule_summary": "每人一句接下去",
                    "fictional_role_cn": "星舰补给壶",
                },
                actor_side="partner",
                now_iso=t0,
            )
            ctx_live = lcb.build_lived_turn_context(root, now_iso=t_live)
            self.assertIn("临时小游戏进行中", ctx_live)
            self.assertIn("星舰补给壶", ctx_live)

            before = _snapshot_tree(root)
            ctx_expired = lcb.build_lived_turn_context(root, now_iso=t_expired)
            self.assertNotIn("临时小游戏进行中", ctx_expired)
            self.assertNotIn("星舰补给壶", ctx_expired)
            self.assertEqual(_snapshot_tree(root), before)

            epl.apply_elastic_play_mutation(
                root,
                {"action": "set_day_direction", "direction": "整理阳台花盆"},
                actor_side="subject",
                now_iso=t0,
            )
            epl.apply_elastic_play_mutation(
                root,
                {"action": "set_day_direction", "mode": "interrupt", "interrupt_reason": "临时接个电话"},
                actor_side="subject",
                now_iso=t_live,
            )
            epl.apply_elastic_play_mutation(
                root,
                {
                    "action": "set_day_direction",
                    "mode": "offline_pause",
                    "offline_gap_hours": 3.5,
                    "offline_gap_note": "上午离线了三个多小时，先停在原处",
                },
                actor_side="subject",
                now_iso=t_expired,
            )
            epl.apply_elastic_play_mutation(
                root,
                {"action": "append_shared_notebook", "text": "第一行记录"},
                actor_side="partner",
                now_iso=t0,
            )
            epl.apply_elastic_play_mutation(
                root,
                {"action": "append_shared_notebook", "text": "并发补记", "expected_head_revision": 0},
                actor_side="subject",
                now_iso=t_live,
            )
            lot_state, _ = epl.apply_elastic_play_mutation(
                root,
                {
                    "action": "draw_tiebreaker_lot",
                    "option_a": "泡桂花乌龙",
                    "option_b": "煮燕麦豆乳",
                    "method": "paper_ball",
                },
                actor_side="partner",
                now_iso=t_live,
            )
            lot_id = lot_state["tiebreaker_lots"][-1]["lot_id"]
            ctx_open = lcb.build_lived_turn_context(root, now_iso=t_expired)
            self.assertIn("离线断点:", ctx_open)
            self.assertIn("中途暂搁:临时接个电话", ctx_open)
            self.assertIn("有并行分枝", ctx_open)
            self.assertIn("抽签结果:", ctx_open)

            epl.apply_elastic_play_mutation(
                root,
                {"action": "tear_tiebreaker_lot", "lot_id": lot_id, "preferred_option": "煮燕麦豆乳"},
                actor_side="partner",
                now_iso=t_expired,
            )
            ctx_torn = lcb.build_lived_turn_context(root, now_iso=t_expired)
            self.assertIn("抽签已撕票改选:「煮燕麦豆乳」", ctx_torn)

    def test_06_ch51_ch132_composable_body_optional_modules_care_and_non_anger(self) -> None:
        self.assertEqual(lcb._format_v08_composable_body_micro(None, include_private=True), "")
        self.assertEqual(
            lcb._format_v08_composable_body_micro(
                {
                    "menstrual_cycle": {"enabled": True, "current_feeling_cn": "小腹发沉"},
                    "migraine_sensitivity": {"enabled": True, "active": True, "current_feeling_cn": "额角微胀"},
                },
                include_private=False,
            ),
            "",
        )

        for mod_id, text_cn in (
            ("migraine_sensitivity", "光线偏亮时额角微微发紧"),
            ("sleep_sensitivity", "昨夜睡浅，眼皮有点沉"),
            ("seasonal_allergies", "花粉季鼻尖有点发痒"),
            ("thermoregulation_sensitivity", "指尖略凉想披件薄衫"),
        ):
            out = lcb._format_v08_composable_body_micro(
                {"optional_modules": {mod_id: {"enabled": True, "active": True, "current_feeling_cn": text_cn}}},
                include_private=True,
            )
            self.assertIn("当下体感", out)
            self.assertIn("非情绪迁怒", out)
            self.assertLessEqual(len(out), 120)

        rich_doc = {
            "menstrual_cycle": {
                "enabled": True,
                "current_feeling_cn": "小腹有点发沉，想先歇会儿",
                "needs_supply_change": True,
            },
            "shared_care_hint": {"text_cn": "今天略乏，慢慢聊"},
            "recent_partner_care": [{"care_kind": "warm_water", "note_cn": "刚递来温姜茶"}],
        }
        rich_out = lcb._format_v08_composable_body_micro(rich_doc, include_private=True)
        self.assertIn("当下体感", rich_out)
        self.assertIn("需备换用品", rich_out)
        self.assertIn("非情绪迁怒", rich_out)
        self.assertLessEqual(len(rich_out), 120)

        care_only = lcb._format_v08_composable_body_micro(
            {
                "shared_care_hint": {"text_cn": "今天略乏"},
                "recent_partner_care": [{"care_kind": "warm_water"}],
            },
            include_private=True,
        )
        self.assertIn("已告近况：今天略乏", care_only)
        self.assertIn("伴侣照料：递温水", care_only)
        self.assertLessEqual(len(care_only), 120)

    def test_07_ch91_new_instance_posture_cue(self) -> None:
        created_iso = "2026-11-27T10:00:00+08:00"
        now_10m = "2026-11-27T10:10:00+08:00"
        now_45m = "2026-11-27T10:45:00+08:00"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_json(
                root / "phone" / "character_pack_state.json",
                {"display_name": "林屿", "pronouns": "TA", "created_at": created_iso, "turn_count": 2},
            )
            ctx_fresh = lcb.build_lived_turn_context(root, now_iso=now_10m)
            self.assertIn("初到新居:先留意屋里物件与天气，绝不盘问户口式资料", ctx_fresh)

            ctx_old = lcb.build_lived_turn_context(root, now_iso=now_45m)
            self.assertNotIn("初到新居:先留意屋里物件与天气", ctx_old)

            _write_json(
                root / "phone" / "character_pack_state.json",
                {"display_name": "林屿", "pronouns": "TA", "created_at": created_iso, "turn_count": 4},
            )
            ctx_many = lcb.build_lived_turn_context(root, now_iso=now_10m)
            self.assertNotIn("初到新居:先留意屋里物件与天气", ctx_many)

    def test_08_ch92_ch96_longterm_habits_first_room_seasons_and_keepsakes(self) -> None:
        now_spring_2026 = "2026-04-12T10:00:00+08:00"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_json(
                root / "phone" / "character_pack_state.json",
                {"display_name": "林屿", "pronouns": "TA"},
            )
            _write_json(
                root / "phone" / "longterm_first_room_habits.json",
                {
                    "first_room": {
                        "captured": True,
                        "captured_at": "2025-04-12T09:00:00+08:00",
                        "comparison": {
                            "new_item_names": ["黄铜台灯", "粗陶茶壶"],
                            "new_plant_names": ["薄荷盆栽"],
                            "item_delta": 2,
                            "furniture_delta": 1,
                        },
                    },
                    "shared_habits": {
                        "items": [
                            {"title": "雨天先煮柑橘茶", "status": "ACTIVE"},
                            {"title": "已停用习惯", "status": "RETIRED"},
                        ]
                    },
                    "seasonal_volumes": [
                        {
                            "volume_id": "vol_2025_spring",
                            "season_label": "2025-spring",
                            "title_cn": "初春窗台记",
                            "archived_at": "2025-05-20T10:00:00+08:00",
                        },
                        {
                            "volume_id": "vol_2025_autumn",
                            "season_label": "2025-autumn",
                            "title_cn": "深秋桂花册",
                            "archived_at": "2025-11-10T10:00:00+08:00",
                        },
                        {
                            "volume_id": "vol_2026_spring",
                            "season_label": "2026-spring",
                            "title_cn": "今年春天本",
                            "archived_at": "2026-04-01T10:00:00+08:00",
                        },
                    ],
                },
            )
            home_craft.prepare_special_day_keepsake(
                root,
                occasion_kind="declared_birthday",
                title_cn="手工压花书签",
                declared_birthday_mmdd="04-12",
                now_iso=now_spring_2026,
            )

            ctx_anniv = lcb.build_lived_turn_context(
                root,
                incoming_text="周年快乐，看看屋里比第一天变化多大",
                now_iso=now_spring_2026,
            )
            self.assertIn("共同习惯:「雨天先煮柑橘茶」", ctx_anniv)
            self.assertNotIn("已停用习惯", ctx_anniv)
            self.assertIn("初居变化:", ctx_anniv)
            self.assertIn("黄铜台灯", ctx_anniv)
            self.assertIn("旧季重逢(2025-spring):《初春窗台记》", ctx_anniv)
            self.assertNotIn("深秋桂花册", ctx_anniv)
            self.assertNotIn("今年春天本", ctx_anniv)
            self.assertIn("特别日子留念待收", ctx_anniv)
            self.assertIn("手工压花书签", ctx_anniv)

            anchor_list = (
                lcb._format_v02_micro_anchors(
                    wardrobe_doc=None,
                    reunion_doc=None,
                    habits_doc={
                        "shared_habits": [{"title": "睡前留盏小灯", "status": "active"}],
                        "special_day_keepsakes": [{"title_cn": "已拆留念", "acknowledged": True}],
                    },
                    plans_doc=None,
                    now_dt=datetime.fromisoformat(now_spring_2026),
                    incoming_text="晚安",
                )
                or ""
            )
            self.assertIn("共同习惯:「睡前留盏小灯」", anchor_list)
            self.assertNotIn("已拆留念", anchor_list)

    def test_09_ch93_lan_bedside_low_disturbance_mode(self) -> None:
        now_iso = "2026-11-27T23:10:00+08:00"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_json(
                root / "phone" / "character_pack_state.json",
                {"display_name": "林屿", "pronouns": "TA"},
            )
            ctx_off = lcb.build_lived_turn_context(root, now_iso=now_iso)
            self.assertNotIn("lan_bedside", ctx_off)

            cp_unifier.set_bedside_window_mode(
                root, enabled=True, device_id="bedside-pad-01", now_iso=now_iso
            )
            ctx_on = lcb.build_lived_turn_context(root, now_iso=now_iso)
            self.assertIn("lan_bedside", ctx_on)
            self.assertIn("低打扰", ctx_on)

            cp_unifier.set_bedside_window_mode(root, enabled=False, now_iso=now_iso)
            ctx_off2 = lcb.build_lived_turn_context(root, now_iso=now_iso)
            self.assertNotIn("lan_bedside", ctx_off2)

    def test_10_ch94_ch77_small_model_budget_tail_loop_and_workbench_honesty(self) -> None:
        self.assertTrue(lcb.detect_small_model_carrier("qwen2.5:7b"))
        self.assertTrue(lcb.detect_small_model_carrier("llama-3.1-8b-instruct"))
        self.assertTrue(lcb.detect_small_model_carrier("Qwen/Qwen3-14B-Instruct"))
        self.assertTrue(lcb.detect_small_model_carrier("ollama/mistral"))
        self.assertTrue(lcb.detect_small_model_carrier({"provider": "ollama", "model": "gemma"}))
        self.assertFalse(lcb.detect_small_model_carrier("claude-sonnet-4-6"))
        self.assertFalse(lcb.detect_small_model_carrier("llama3-70b-instruct"))
        self.assertFalse(lcb.detect_small_model_carrier("qwen2.5:72b"))
        self.assertFalse(lcb.detect_small_model_carrier(""))

        self.assertEqual(
            lcb.detect_five_gram_tail_loop(["今天风很柔，我们慢慢来吧。", "茶水刚温热，我们慢慢来吧。"]),
            "们慢慢来吧",
        )
        self.assertEqual(
            len(lcb.detect_five_gram_tail_loop(["先歇会儿吧，先歇会儿吧，先歇会儿吧"])),
            5,
        )
        self.assertEqual(
            lcb.detect_five_gram_tail_loop(["窗边阳光落在木桌上。", "刚泡好一壶桂花乌龙。"]),
            "",
        )

        now_iso = "2026-11-27T15:00:00+08:00"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_json(
                root / "phone" / "character_pack_state.json",
                {"display_name": "林屿", "pronouns": "TA"},
            )
            _write_json(
                root / "phone" / "autonomy_rhythm.json",
                {
                    "refusal_guard": {
                        "active_locks": [
                            {
                                "topic_label": "深夜赶工熬通宵",
                                "state": "REFUSED_FIRM",
                                "reason_summary": "答应过早点歇着不透支",
                                "push_attempts": 1,
                            }
                        ]
                    },
                    "topic_threads": {"held_threads": [{"topic_label": "周末去旧书市挑图册", "reason": "DEFERRED"}]},
                },
            )
            _write_json(
                root / "phone" / "everyday_desires.json",
                {
                    "items": [
                        {"desire_id": "d1", "text": "午后煮一壶暖暖的陈皮乌龙茶慢慢喝", "status": "open"},
                        {"desire_id": "d2", "text": "晚饭前把窗台薄荷和迷迭香浇一遍水", "status": "open"},
                    ]
                },
            )
            _write_json(
                root / "phone" / "wardrobe.json",
                {"selection": {"homewear": {"style": "米色棉麻长袖"}, "pairing_note": "晚风略凉披薄开衫"}},
            )
            _write_json(
                root / "phone" / "tentative_plans.json",
                {"plans": [{"title": "周末早起逛旧书铺顺道买桂花糕", "status": "proposed"}]},
            )
            _write_json(
                root / "phone" / "v03_ecology.json",
                {
                    "economy": {
                        "partner_stipend_escrow": [
                            {"status": "PENDING_ESCROW", "amount_cents": 5000, "note": "买点茶叶和本子"}
                        ]
                    }
                },
            )
            epl.apply_elastic_play_mutation(
                root,
                {"action": "set_day_direction", "direction": "整理书架并把海堤草图补完两页"},
                actor_side="subject",
                now_iso=now_iso,
            )

            bd_small = lcb.measure_context_budget_breakdown(
                root,
                cfg={"day_root": str(root), "model": "qwen2.5:7b", "phone": {"private_artifacts": True}},
                now_iso=now_iso,
                recent_assistant_replies=["风有点凉，先歇一会儿再说。", "茶温刚好，先歇一会儿再说。"],
            )
            self.assertEqual(lcb.MAX_LIVED_CONTEXT_CHARS, 2800)
            self.assertEqual(bd_small["max_chars"], 2800)
            self.assertEqual(bd_small["effective_max_chars"], 1400)
            self.assertTrue(bd_small["small_model_carrier"])
            self.assertLessEqual(bd_small["total_chars"], 1400)
            self.assertIn("防尾句复读提醒", bd_small["rendered_text"])

            lcb.mutate_runtime_session_bridge(root, action="enter_workbench")
            ctx_wb = lcb.build_lived_turn_context(
                root,
                cfg={"day_root": str(root), "model": "ollama/qwen2.5:14b", "phone": {"private_artifacts": True}},
                now_iso=now_iso,
            )
            self.assertIn("并肩工作台模式（workbench_collab）", ctx_wb)
            self.assertIn("不硬编代码", ctx_wb)
            self.assertLessEqual(len(ctx_wb), 1400)

    def test_11_ch100_109_113_foreshadow_leaves_and_colistening(self) -> None:
        now_iso = "2026-11-27T16:00:00+08:00"
        spark_leaf_only = {
            "foreshadow_books": [
                {
                    "book_title": "海堤植物志",
                    "revealed_notes": [
                        {
                            "target_page": 28,
                            "state_cn": "已微脆的干银杏叶",
                            "note_text": "",
                        }
                    ],
                }
            ]
        }
        line_leaf = (
            lcb._format_v05_living_town_and_spark(
                None, spark_leaf_only, include_private=True
            )
            or ""
        )
        self.assertIn("《海堤植物志》第28页", line_leaf)
        self.assertIn("已微脆的干银杏叶", line_leaf)
        self.assertNotIn("「」", line_leaf)

        hc_off = {
            "state_exists": True,
            "co_listening": {
                "pocket_tape_deck": {"playing": False, "audible": False},
                "desk_radio": {"powered_on": False, "effective_playing": False, "audible": False},
                "latest_music_box_track": None,
            },
        }
        self.assertIsNone(
            lcb._format_v05_living_town_and_spark(None, None, home_craft_doc=hc_off, include_private=True)
        )

        hc_on = {
            "state_exists": True,
            "co_listening": {
                "pocket_tape_deck": {"playing": True, "audible": True, "title_cn": "雨夜海堤白噪"},
                "desk_radio": {
                    "powered_on": True,
                    "effective_playing": True,
                    "audible": True,
                    "silenced_by_blackout": False,
                    "fm_station_label_cn": "港湾夜航台",
                    "fm_freq_mhz": 96.8,
                },
                "latest_music_box_track": None,
            },
        }
        line_on = (
            lcb._format_v05_living_town_and_spark(
                None, None, home_craft_doc=hc_on, include_private=True
            )
            or ""
        )
        self.assertIn("同屋共听:", line_on)
        self.assertIn("口袋磁带「雨夜海堤白噪」", line_on)
        self.assertIn("台式收音机FM:港湾夜航台(96.8MHz)", line_on)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_json(
                root / "phone" / "character_pack_state.json",
                {"display_name": "林屿", "pronouns": "TA"},
            )
            home_craft.share_music_box_track(
                root,
                title="海风圆舞曲",
                duration_sec=120,
                mood_note_cn="晚风温柔",
                now_iso=now_iso,
            )
            ctx_mb = lcb.build_lived_turn_context(root, now_iso=now_iso)
            self.assertIn("八音盒「海风圆舞曲」", ctx_mb)

    def test_12_36b_3_9_11_intimacy_boundary_cues_and_solo_isolation(self) -> None:
        now_dt = datetime(2026, 11, 27, 22, 0, tzinfo=timezone.utc)
        active_doc = {
            "adult_gate": {"gate_open": True},
            "scene_permit": {"active_permit": {"state": "ACTIVE", "categories": ["CUDDLE", "KISS"]}},
            "presentation_router": {"effective_tier": "SUGGESTIVE"},
            "private_space": {"place": "卧室", "door_closed": True, "curtains_closed": True, "third_party_present": False},
            "preference_menu": {"effective_menu": {"open": ["CUDDLE", "KISS"], "anatomy_excluded": ["PROSTATE_STIM"]}},
            "body_and_desire": {"refractory_active": True, "discomfort": "mild"},
            "setbacks_and_talk": {"active_mishap_cues": [{"mishap": "LEG_CRAMP", "source": "body"}]},
            "solo": {"secret_note": "MUST_NEVER_LEAK_SOLO"},
        }
        line_active = lcb._format_adult_intimacy_boundary(active_doc, now_dt=now_dt)
        self.assertIn("身体制约:", line_active)
        self.assertIn("小插曲:腿抽筋", line_active)
        self.assertNotIn("MUST_NEVER_LEAK_SOLO", line_active)
        self.assertLessEqual(len(line_active), 360)

        aftercare_doc = {
            "adult_gate": {"gate_open": True},
            "scene_permit": {"active_permit": {"state": "AFTERCARE"}},
            "private_space": {"chores": ["fetch_warm_water", "hang_towel"]},
            "body_and_desire": {"thirst": 0.4, "soreness": 1, "care_preferences": {"gentle_pace": True}},
            "setbacks_and_talk": {
                "last_outside_talk": {
                    "topic": "OWN_PREFERENCE",
                    "speaker": "partner",
                    "is_scene_invitation": False,
                }
            },
        }
        line_after = lcb._format_adult_intimacy_boundary(aftercare_doc, now_dt=now_dt)
        self.assertIn("事后安抚期", line_after)
        self.assertIn("事后照料:温水/晾毛巾/轻缓安抚", line_after)
        self.assertIn("场外谈偏好(非开场邀请)", line_after)
        self.assertLessEqual(len(line_after), 300)


class TestW57Hygiene(unittest.TestCase):
    def test_01_owned_files_utf8_lf_no_bom_no_emoji_plant_based(self) -> None:
        for rel in OWNED_FILES:
            path = REPO_ROOT / rel
            if not path.exists():
                continue
            raw = path.read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), rel)
            self.assertNotIn(b"\r\n", raw, rel)
            text = raw.decode("utf-8")
            for ch in set(text):
                self.assertNotEqual(unicodedata.category(ch), "So", f"{rel}: {ch!r}")
            if rel.startswith("tests/"):
                continue
            for term in MEAT_TERMS:
                self.assertNotIn(term, text, f"{rel}: {term}")

    def test_02_bridge_pronoun_free(self) -> None:
        text = (REPO_ROOT / "chiyo_bundle" / "lived_context_bridge.py").read_text(encoding="utf-8")
        for token in BRIDGE_FORBIDDEN:
            self.assertEqual(text.count(token), 0, token)


if __name__ == "__main__":
    unittest.main()
