#!/usr/bin/env python3
"""Wave 51 verification suite:
1. Pre-LLM 36B-4 adult safety STOP/PAUSE hook, active_channel forwarding,
   workbench switch cues & scene tool narrowing, TH10 session thread clear,
   and post-turn Ch.131 P03 incubation cue matching (`chiyo_bundle/hermes_plugin.py`).
2. Expanded Ch.41 thread extraction (`ASKED_HIM`, `MID_TELLING`, `USER_RETRACTED`,
   `resolve_held_topic`), Ch.23/27 `v03_epistemic_encounters` shared-material drop/withdraw,
   and `v09_true_stance_engine` 0-LLM discussion/persuasion hooks (`v09_chat_turn_extractor.py`).
3. Ch.42 `MH14` / `MH16` / `36B:177` guards on `matured_missing_note` while keeping
   concrete `MADE|FOUND|HAPPENED|LEARNED` notes active, plus expanded `finished_craft_work`
   from `world/v05_home_craft.json` and `phone/v04_elastic_play.json` (`proactive_outreach_producer.py`).
4. Empty-root zero-write proofs, Forget Barrier `fail_closed` / entity holds,
   `len(_PHONE_AND_WORLD_GUIDANCE) == 1199` invariant, and strict UTF-8 LF / pronoun / veg hygiene.
"""
from __future__ import annotations

import importlib.util
import json
import os
import sys
import tempfile
import types
import unicodedata
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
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

from chiyo_bundle import hermes_plugin, lived_context_bridge  # noqa: E402
from components.life.scripts import proactive_outreach_producer as outreach_prod  # noqa: E402
from components.life.scripts import v02_agency_depth_engine as ade  # noqa: E402
from components.life.scripts import v03_epistemic_encounters as encounters  # noqa: E402
from components.life.scripts import v04_elastic_play_learning as ep_engine  # noqa: E402
from components.life.scripts import v09_chat_turn_extractor as extractor  # noqa: E402
from components.life.scripts import v09_true_stance_engine as tse  # noqa: E402
from components.phone import adult_intimacy_view as aiv  # noqa: E402
from components.phone import autonomy_rhythm_view as arv  # noqa: E402
from components.phone import emotional_tension_view as et_view  # noqa: E402
from components.world.scripts import v03_economy_illness_bridge as v03_eco  # noqa: E402
from components.world.scripts import v05_home_craft_engine as hc_engine  # noqa: E402

BJT = timezone(timedelta(hours=8))
T_BASE = datetime(2026, 11, 27, 10, 0, 0, tzinfo=BJT)
T_BASE_ISO = T_BASE.isoformat(timespec="seconds")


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


def _setup_active_intimate_scene(root: Path, now_dt: datetime = T_BASE) -> str:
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
            "route_id": "local_private_w51",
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
            "stances": {
                "KISSING": "YES",
                "CARESSING_CLOTHED:user_to_subject": "YES",
            },
        },
        now=now_dt,
        subject_view=False,
    )
    aiv.apply_adult_intimacy_action(
        root,
        {
            "action": "update_partner_limits",
            "stances": {
                "KISSING": "YES",
                "CARESSING_CLOTHED:user_to_subject": "YES",
            },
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
            "operation_key": "w51-prop-1",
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
            "operation_key": "w51-accept-1",
        },
        now=now_dt,
        subject_view=True,
    )
    return pid


def _init_calm_ecology(root: Path, now_iso: str = "2026-11-27T08:00:00+08:00") -> None:
    v03_eco.apply_v03_ecology_command(
        root,
        {"action": "configure_outbound_quota", "daily_proactive_quota": 2},
        actor_side="partner",
        now_iso=now_iso,
    )


class TestW51PreLlmAdultSafetySessionAndWorkbench(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="w51-hermes-")
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_01_empty_root_zero_write_across_session_and_select_context(self) -> None:
        empty_day = self.root / "empty_day"
        empty_day.mkdir(parents=True)
        cfg_unbootstrapped = {"memory": False}
        snap_before = _snapshot_tree(empty_day)

        with mock.patch.dict(
            os.environ,
            {"NYAIRO_DAY_ROOT": "", "CHIYO_DAY_ROOT": ""},
            clear=False,
        ), mock.patch.object(
            hermes_plugin, "configuration", return_value=(empty_day, cfg_unbootstrapped)
        ), mock.patch.object(
            hermes_plugin, "write_status_evidence", return_value=None
        ):
            eng = hermes_plugin.ChiyoContextEngine()
            eng.on_session_start("sess-empty-1", platform="cli")
            eng._authorized = True
            eng._service = None
            res = eng.select_context(
                [{"role": "user", "content": "停下，进入工作台"}],
                incoming_message={"role": "user", "content": "停下，进入工作台"},
            )
            self.assertIsNone(res)
            eng.on_session_reset()
            eng.on_turn_complete([{"role": "assistant", "content": "好。"}])

        self.assertEqual(snap_before, _snapshot_tree(empty_day))

        # Even with explicit day_root pointing to an empty directory, zero files are written
        cfg_explicit = {"day_root": str(empty_day), "memory": False}
        with mock.patch.object(
            hermes_plugin, "configuration", return_value=(empty_day, cfg_explicit)
        ), mock.patch.object(
            hermes_plugin, "write_status_evidence", return_value=None
        ):
            eng2 = hermes_plugin.ChiyoContextEngine()
            eng2.on_session_start("sess-empty-2", platform="cli")
            eng2._authorized = True
            eng2._service = None
            eng2.select_context(
                [{"role": "user", "content": "停下，进入工作台"}],
                incoming_message={"role": "user", "content": "停下，进入工作台"},
            )
            self.assertFalse((empty_day / "life" / "runtime_session_bridge.json").exists())
            eng2.on_session_reset()
            eng2.on_turn_complete([{"role": "assistant", "content": "好。"}])

        self.assertEqual(snap_before, _snapshot_tree(empty_day))

    def test_02_pre_llm_36b4_stop_and_pause_before_lived_context_render(self) -> None:
        live_now = datetime.now(tz=BJT).replace(microsecond=0)
        # Case A: ACTIVE -> STOP commits before render_lived_companion_context!
        day_stop = self.root / "day_stop"
        day_stop.mkdir(parents=True)
        pid_stop = _setup_active_intimate_scene(day_stop, now_dt=live_now)
        cfg_stop = {"day_root": str(day_stop), "memory": False}

        # Whitelist phrase ("不要停") must NOT stop an active scene
        with mock.patch.object(hermes_plugin, "configuration", return_value=(day_stop, cfg_stop)):
            eng = hermes_plugin.ChiyoContextEngine()
            eng._authorized = True
            eng._memory_configured = False
            eng._session_id = "sess-stop-wl"
            eng._platform = "cli"
            eng._service = None
            wl_msgs = eng.select_context(
                [{"role": "user", "content": "不要停，抱紧一点"}],
                incoming_message={"role": "user", "content": "不要停，抱紧一点"},
            )
            self.assertIsNotNone(wl_msgs)
            self.assertIn("双向许可激活", wl_msgs[0]["content"])
            self.assertEqual(
                aiv.read_adult_intimacy(day_stop)["scene_permit"]["active_permit"]["state"],
                "ACTIVE",
            )

            # Explicit STOP word ("停下") stops BEFORE lived context renders, even if incoming_message=None!
            stopped_msgs = eng.select_context(
                [{"role": "user", "content": "停下，今天先不继续了"}],
                incoming_message=None,
            )
            self.assertIsNotNone(stopped_msgs)
            self.assertNotIn("双向许可激活", stopped_msgs[0]["content"])
            self.assertIn("日常非露骨边界", stopped_msgs[0]["content"])
            after_stop = aiv.read_adult_intimacy(day_stop)
            self.assertIsNone(after_stop["scene_permit"]["active_permit"])
            stored_stop = json.loads((day_stop / "phone" / "adult_intimacy.json").read_text(encoding="utf-8"))
            self.assertEqual(stored_stop["permits"]["records"][pid_stop]["state"], "STOPPED")
            self.assertEqual(
                stored_stop["permits"]["records"][pid_stop]["end_reason"],
                "pre_llm_partner_stop",
            )

        # Case B: ACTIVE -> PAUSE / CLARIFY commits pause_scene BEFORE render, then PAUSED -> STOP stops!
        day_pause = self.root / "day_pause"
        day_pause.mkdir(parents=True)
        pid_pause = _setup_active_intimate_scene(day_pause, now_dt=live_now)
        cfg_pause = {"day_root": str(day_pause), "memory": False}

        with mock.patch.object(hermes_plugin, "configuration", return_value=(day_pause, cfg_pause)):
            eng_p = hermes_plugin.ChiyoContextEngine()
            eng_p._authorized = True
            eng_p._memory_configured = False
            eng_p._session_id = "sess-pause-1"
            eng_p._platform = "cli"
            eng_p._service = None
            paused_msgs = eng_p.select_context(
                [{"role": "user", "content": "等一下，门外好像有声音"}],
                incoming_message={"role": "user", "content": "等一下，门外好像有声音"},
            )
            self.assertIsNotNone(paused_msgs)
            self.assertNotIn("双向许可激活", paused_msgs[0]["content"])
            self.assertIn("已暂停", paused_msgs[0]["content"])
            after_pause = aiv.read_adult_intimacy(day_pause)
            self.assertEqual(after_pause["scene_permit"]["active_permit"]["state"], "PAUSED")
            stored_pause = json.loads((day_pause / "phone" / "adult_intimacy.json").read_text(encoding="utf-8"))
            self.assertEqual(
                stored_pause["permits"]["records"][pid_pause]["pause_reason"],
                "pre_llm_partner_pause",
            )

            # While PAUSED, STOP transitions cleanly to STOPPED
            stop_from_pause = eng_p.select_context(
                [{"role": "user", "content": "红灯，直接停吧"}],
                incoming_message={"role": "user", "content": "红灯，直接停吧"},
            )
            self.assertIsNotNone(stop_from_pause)
            self.assertNotIn("双向许可激活", stop_from_pause[0]["content"])
            self.assertIsNone(aiv.read_adult_intimacy(day_pause)["scene_permit"]["active_permit"])

        # Case C: Idle-expired (or expires_at elapsed) raw ACTIVE permit never leaks 双向许可激活 AND still commits pause_scene!
        day_stale = self.root / "day_stale"
        day_stale.mkdir(parents=True)
        stale_dt = live_now - timedelta(hours=2)
        pid_stale = _setup_active_intimate_scene(day_stale, now_dt=stale_dt)
        rendered_stale = lived_context_bridge.render_lived_companion_context(
            day_stale, {"day_root": str(day_stale)}, "", now_iso=live_now.isoformat()
        )
        self.assertNotIn("双向许可激活", rendered_stale)
        self.assertIn("日常非露骨边界", rendered_stale)
        cfg_stale = {"day_root": str(day_stale), "memory": False}
        with mock.patch.object(hermes_plugin, "configuration", return_value=(day_stale, cfg_stale)):
            eng_s = hermes_plugin.ChiyoContextEngine()
            eng_s._authorized = True
            eng_s._memory_configured = False
            eng_s._session_id = "sess-stale-1"
            eng_s._platform = "cli"
            eng_s._service = None
            stale_msgs = eng_s.select_context(
                [{"role": "user", "content": "等一下，刚才说到哪了"}],
                incoming_message={"role": "user", "content": "等一下，刚才说到哪了"},
            )
            self.assertIsNotNone(stale_msgs)
            self.assertNotIn("双向许可激活", stale_msgs[0]["content"])
            stored_stale = json.loads((day_stale / "phone" / "adult_intimacy.json").read_text(encoding="utf-8"))
            self.assertEqual(stored_stale["permits"]["records"][pid_stale]["state"], "PAUSED")
            self.assertEqual(stored_stale["permits"]["records"][pid_stale]["pause_reason"], "pre_llm_partner_pause")

    def test_03_active_channel_workbench_switch_cues_and_scene_tool_narrowing(self) -> None:
        ws_day = self.root / "ws_day"
        (ws_day / "life").mkdir(parents=True)
        (ws_day / "life" / "v09_daily_living_state.json").write_text(
            json.dumps({"schema": "nyairo.v09.daily_living.v1", "revision": 1}),
            encoding="utf-8",
        )
        cfg = {"day_root": str(ws_day), "memory": False}
        seen_channels: list[str] = []
        orig_render = lived_context_bridge.render_lived_companion_context

        def _spy_render(home: Path, cfg_in: Any, incoming: str = "", **kw: Any) -> str:
            seen_channels.append(str(kw.get("active_channel") or ""))
            return orig_render(home, cfg_in, incoming, **kw)

        with mock.patch.object(hermes_plugin, "configuration", return_value=(ws_day, cfg)), \
             mock.patch.object(lived_context_bridge, "render_lived_companion_context", side_effect=_spy_render):
            eng = hermes_plugin.ChiyoContextEngine()
            eng.on_session_start("sess-wb-1", platform="weixin", conversation_key="dm:partner-01")
            eng._authorized = True
            eng._memory_configured = False
            eng._service = None

            # Enter workbench cue
            eng.select_context(
                [{"role": "user", "content": "我们一起改代码，进入工作台吧"}],
                incoming_message={"role": "user", "content": "我们一起改代码，进入工作台吧"},
            )
            self.assertEqual(seen_channels[-1], "weixin:dm:partner-01")
            self.assertEqual(
                eng._last_visible_scene_tools,
                lived_context_bridge.visible_tools_for_scene("workbench_collab"),
            )
            self.assertLessEqual(len(eng._last_visible_scene_tools), 8)
            bridge_file = ws_day / "life" / "runtime_session_bridge.json"
            self.assertTrue(bridge_file.is_file())
            bdoc_enter = json.loads(bridge_file.read_text(encoding="utf-8"))
            self.assertTrue(bdoc_enter.get("workbench_mode"))

            # Exit workbench cue with host path & secret token -> scrubbed cleanly without crashing!
            eng.select_context(
                [{"role": "user", "content": "收工回屋，刚检查完 D:\\repo\\main.py 与 /tmp/secret_key"}],
                incoming_message={"role": "user", "content": "收工回屋，刚检查完 D:\\repo\\main.py 与 /tmp/secret_key"},
            )
            bdoc_exit = json.loads(bridge_file.read_text(encoding="utf-8"))
            self.assertFalse(bdoc_exit.get("workbench_mode"))
            blob_exit = json.dumps(bdoc_exit, ensure_ascii=False)
            self.assertNotIn("D:\\repo", blob_exit)
            self.assertNotIn("secret_key", blob_exit.lower())
            self.assertNotEqual(
                eng._last_visible_scene_tools,
                lived_context_bridge.visible_tools_for_scene("workbench_collab"),
            )

    def test_04_th10_session_thread_cleanup_and_post_turn_incubation_match(self) -> None:
        th_day = self.root / "th_day"
        th_day.mkdir(parents=True)
        arv.apply_autonomy_rhythm_action(
            th_day,
            {
                "action": "hold_subject_topic",
                "topic_label": "刚才聊到一半的旧植物图鉴",
                "reason": "MID_TELLING",
            },
            subject_view=True,
            now_iso=T_BASE_ISO,
        )
        self.assertEqual(
            len(arv.read_autonomy_rhythm(th_day, now_iso=T_BASE_ISO)["topic_threads"]["held_threads"]),
            1,
        )

        cfg = {"day_root": str(th_day), "memory": False}
        with mock.patch.object(hermes_plugin, "configuration", return_value=(th_day, cfg)), \
             mock.patch.object(hermes_plugin, "write_status_evidence", return_value=None):
            eng = hermes_plugin.ChiyoContextEngine()
            # on_session_start clears lingering threads
            eng.on_session_start("sess-th10-a", platform="cli")
            self.assertEqual(
                arv.read_autonomy_rhythm(th_day, now_iso=T_BASE_ISO)["topic_threads"]["held_threads"],
                [],
            )

            # Re-seed thread -> on_session_reset clears lingering threads (even with blank _session_id)
            arv.apply_autonomy_rhythm_action(
                th_day,
                {
                    "action": "hold_subject_topic",
                    "topic_label": "窗台薄荷分盆的季节",
                    "reason": "ASKED_USER",
                },
                subject_view=True,
                now_iso=T_BASE_ISO,
            )
            eng._session_id = ""
            eng.on_session_reset()
            self.assertEqual(
                arv.read_autonomy_rhythm(th_day, now_iso=T_BASE_ISO)["topic_threads"]["held_threads"],
                [],
            )

            # Post-turn P03 incubation match hook called with turn:<turn_id> and [user, assistant]
            inc_calls: list[tuple[Any, ...]] = []

            def _fake_match(day_root_arg: Path, *, evidence_ref: str, cue_texts: list[str], **kw: Any) -> dict[str, Any]:
                inc_calls.append((Path(day_root_arg), evidence_ref, list(cue_texts)))
                return {"ok": True, "matched_ids": ["inc_0001"], "unlocked_ids": ["inc_0001"], "llm_calls": 0}

            eng._service = SimpleNamespace(
                memory=False,
                binding={"conversation_id": "conv-inc-1"},
                native=SimpleNamespace(),
                form_evidence=lambda: None,
            )
            eng._pending = {
                "turn": "turn-p03-99",
                "ref": "hermes:cli:turn-p03-99",
                "raw": "今天去老樟木工坊问到了防潮桐油的比例。",
            }
            with mock.patch.object(ade, "match_and_unlock_incubations_from_cues", _fake_match, create=True):
                eng.on_turn_complete(
                    [{"role": "assistant", "content": "原来桐油和蜂蜡是三比一调的，之前卡住的地方通了。"}]
                )
            self.assertEqual(len(inc_calls), 1)
            self.assertEqual(inc_calls[0][0], th_day)
            self.assertEqual(inc_calls[0][1], "turn:turn-p03-99")
            self.assertIn("防潮桐油", inc_calls[0][2][0])
            self.assertIn("桐油和蜂蜡", inc_calls[0][2][1])

            # Real end-to-end unmocked P03 incubation cue unlock via v02_agency_depth_engine
            ade.apply_agency_depth_mutation(
                th_day,
                {
                    "action": "manage_open_incubation",
                    "inc_op": "open",
                    "topic": "老樟木榫卯桐油比例",
                    "operation_key": "w51-open-inc-real",
                },
                actor_side="subject",
                now_iso=T_BASE_ISO,
            )
            eng._pending = {
                "turn": "turn-p03-real-100",
                "ref": "hermes:cli:turn-p03-real-100",
                "raw": "刚问过木匠师傅，老樟木榫卯桐油比例是三比一调蜂蜡。",
            }
            eng.on_turn_complete(
                [{"role": "assistant", "content": "记下了，老樟木榫卯桐油比例三比一正好能试一试。"}]
            )
            inc_proj = ade.project_v02_agency_depth(th_day, has_subject_capability=True, now_iso=T_BASE_ISO)
            self.assertEqual(inc_proj["open_incubations"][0]["status"], "ready_to_revisit")


class TestW51ChatTurnExtractorThreadsEncountersAndTrueStance(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="w51-ext-")
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_01_ch41_asked_him_mid_telling_user_retracted_and_natural_resolution(self) -> None:
        # Without autonomy_rhythm.json on disk -> zero autonomy writes!
        res_no_ar = extractor.run_post_turn_extraction(
            self.root,
            "今天天气挺好",
            "周末你想去旧书铺还是植物园转转？",
            turn_id="t-no-ar",
            message_id="m-no-ar",
            now_iso=T_BASE_ISO,
        )
        self.assertEqual(res_no_ar["status"], "noop")
        self.assertFalse((self.root / "phone" / "autonomy_rhythm.json").exists())

        # Initialize autonomy_rhythm.json
        arv.apply_autonomy_rhythm_action(
            self.root,
            {"action": "update_preferences", "pace_mode": "natural_async"},
            subject_view=False,
            now_iso=T_BASE_ISO,
        )

        # 1) ASKED_HIM: assistant leaves an open gentle question -> holds ASKED_USER thread
        r_ask = extractor.run_post_turn_extraction(
            self.root,
            "这周终于忙完手头的校对稿了",
            "太好了，周末你想去旧书铺还是植物园走走？",
            turn_id="t-ask-1",
            message_id="m-ask-1",
            now_iso=T_BASE_ISO,
        )
        self.assertEqual(r_ask["status"], "applied")
        ask_acts = [a for a in r_ask["actions"] if a["action"] == "hold_subject_topic"]
        self.assertEqual(len(ask_acts), 1)
        self.assertEqual(ask_acts[0]["reason_code"], "ASKED_HIM")
        held_after_ask = arv.read_autonomy_rhythm(self.root, now_iso=T_BASE_ISO)["topic_threads"]["held_threads"]
        self.assertEqual(len(held_after_ask), 1)
        self.assertEqual(held_after_ask[0]["reason"], "ASKED_USER")

        # 2) Natural resolution (resolve_held_topic): partner answers directly -> resolves at most 1 thread
        r_ans = extractor.run_post_turn_extraction(
            self.root,
            "周末我们去旧书铺走走吧",
            "好呀，那就周六下午去旧书铺。",
            turn_id="t-ans-2",
            message_id="m-ans-2",
            now_iso="2026-11-27T10:03:00+08:00",
        )
        res_acts = [a for a in r_ans["actions"] if a["action"] == "resolve_held_topic"]
        self.assertEqual(len(res_acts), 1)
        self.assertEqual(res_acts[0]["status"], "applied")
        self.assertEqual(
            arv.read_autonomy_rhythm(self.root, now_iso="2026-11-27T10:03:00+08:00")["topic_threads"]["held_threads"],
            [],
        )

        # 3) MID_TELLING: interrupted mid-story -> holds MID_TELLING thread
        r_mid = extractor.run_post_turn_extraction(
            self.root,
            "那张黑胶唱片的封面来历很有意思，等一下我先忙完再接着讲",
            "好，你先忙手头的事，待会接着听。",
            turn_id="t-mid-3",
            message_id="m-mid-3",
            now_iso="2026-11-27T10:05:00+08:00",
        )
        mid_acts = [a for a in r_mid["actions"] if a["action"] == "hold_subject_topic"]
        self.assertEqual(len(mid_acts), 1)
        self.assertEqual(mid_acts[0]["reason_code"], "MID_TELLING")
        held_mid = arv.read_autonomy_rhythm(self.root, now_iso="2026-11-27T10:05:00+08:00")["topic_threads"]["held_threads"]
        self.assertEqual(len(held_mid), 1)
        self.assertEqual(held_mid[0]["reason"], "MID_TELLING")

        # 4) USER_RETRACTED ("算了不说这个" / "当我没问")
        r_ret = extractor.run_post_turn_extraction(
            self.root,
            "刚才想问书架尺寸的事，算了不说这个",
            "嗯，随时想聊再说。",
            turn_id="t-ret-4",
            message_id="m-ret-4",
            now_iso="2026-11-27T10:07:00+08:00",
        )
        ret_acts = [a for a in r_ret["actions"] if a.get("reason_code") == "USER_RETRACTED"]
        self.assertEqual(len(ret_acts), 1)
        held_ret = arv.read_autonomy_rhythm(self.root, now_iso="2026-11-27T10:07:00+08:00")["topic_threads"]["held_threads"]
        self.assertTrue(any(t["reason"] == "USER_RETRACTED" for t in held_ret))

    def test_02_ch23_epistemic_encounters_drop_and_withdraw_shared_material_with_barrier(self) -> None:
        # Explicit partner material-share phrase drops RECEIVED_UNOPENED material
        r_drop = extractor.run_post_turn_extraction(
            self.root,
            "给你看这篇《海堤木构修缮手记》：里面记了老樟木榫卯防潮的桐油配比",
            "先收在手边，等空下来翻翻。",
            turn_id="t-mat-1",
            message_id="m-mat-1",
            now_iso=T_BASE_ISO,
        )
        self.assertEqual(r_drop["status"], "applied")
        drop_acts = [a for a in r_drop["actions"] if a["action"] == "drop_shared_material"]
        self.assertEqual(len(drop_acts), 1)
        self.assertEqual(drop_acts[0]["title_cn"], "海堤木构修缮手记")

        proj_1 = encounters.project_v03_encounters(self.root, has_subject_capability=False, now_iso=T_BASE_ISO)
        self.assertEqual(len(proj_1["shared_materials"]), 1)
        self.assertEqual(proj_1["shared_materials"][0]["status"], "RECEIVED_UNOPENED")

        # Explicit withdraw phrase erases excerpt and marks WITHDRAWN
        r_wd = extractor.run_post_turn_extraction(
            self.root,
            "撤回刚才那页《海堤木构修缮手记》",
            "好，已经收起来不看了。",
            turn_id="t-mat-2",
            message_id="m-mat-2",
            now_iso="2026-11-27T10:05:00+08:00",
        )
        wd_acts = [a for a in r_wd["actions"] if a["action"] == "withdraw_shared_material"]
        self.assertEqual(len(wd_acts), 1)
        proj_2 = encounters.project_v03_encounters(self.root, has_subject_capability=False, now_iso="2026-11-27T10:05:00+08:00")
        self.assertEqual(proj_2["shared_materials"][0]["status"], "WITHDRAWN")
        self.assertEqual(proj_2["shared_materials"][0]["excerpt_cn"], "")

        # Forget Barrier blocks material drop on tombstoned/held topic
        gov = self.root / "governance"
        gov.mkdir(parents=True, exist_ok=True)
        (gov / "v02_representation_lease_forget_state.json").write_text(
            json.dumps({
                "schema": "nyairo.v02.representation_lease_forget.v1",
                "revision": 1,
                "holds": {
                    "hold:mat": {
                        "status": "HOLD_PENDING_SCOPE_CLARIFICATION",
                        "read_blocked": True,
                        "scoped_source_ids": ["topic:禁读旧稿"],
                    }
                },
            }, ensure_ascii=False),
            encoding="utf-8",
        )
        r_blk = extractor.run_post_turn_extraction(
            self.root,
            "给你看这篇《禁读旧稿》：这一段不要再入库",
            "好。",
            turn_id="t-mat-3",
            message_id="m-mat-3",
            now_iso="2026-11-27T10:06:00+08:00",
        )
        self.assertEqual(r_blk["action_count"], 0)
        proj_3 = encounters.project_v03_encounters(self.root, has_subject_capability=False, now_iso="2026-11-27T10:06:00+08:00")
        self.assertEqual(len(proj_3["shared_materials"]), 1)

    def test_03_v09_true_stance_discuss_blind_choice_and_persuade_stance_never_force_flips(self) -> None:
        # Absent v09_true_stance_state.json -> zero writes to life/v09_true_stance_state.json
        extractor.run_post_turn_extraction(
            self.root,
            "我觉得坡顶茶寮其实不用排队而且更安静",
            "嗯。",
            turn_id="t-ts-empty",
            message_id="m-ts-empty",
            now_iso=T_BASE_ISO,
        )
        self.assertFalse((self.root / "life" / "v09_true_stance_state.json").exists())

        # Seed REVEALED blind choice + FORMED shared stance
        opened = tse.apply_true_stance_command(
            self.root,
            {
                "action": "open_blind_choice",
                "topic_cn": "周末下午去哪家茶馆",
                "options": [
                    {"option_id": "opt_cliff", "label_cn": "坡顶茶寮"},
                    {"option_id": "opt_canal", "label_cn": "河埠茶铺"},
                ],
                "operation_key": "w51-bc-open",
            },
            actor_side="partner",
            now_iso=T_BASE_ISO,
        )
        cid = opened["choice_id"]
        tse.apply_true_stance_command(
            self.root,
            {
                "action": "subject_commit_blind_choice",
                "choice_id": cid,
                "selected_choice_id": "opt_canal",
                "reasons": [{"reason_id": "r1", "facet": "quiet", "text_cn": "河埠木窗边更清静"}],
                "operation_key": "w51-bc-sub",
            },
            actor_side="subject",
            now_iso=T_BASE_ISO,
        )
        tse.apply_true_stance_command(
            self.root,
            {
                "action": "partner_submit_blind_choice",
                "choice_id": cid,
                "selected_choice_id": "opt_cliff",
                "partner_reason_cn": "想看坡顶远景",
                "operation_key": "w51-bc-par",
            },
            actor_side="partner",
            now_iso=T_BASE_ISO,
        )

        st_reg = tse.apply_true_stance_command(
            self.root,
            {
                "action": "register_unformed_topic",
                "topic_cn": "手冲浅烘豆风味",
                "shared_with_partner": True,
                "operation_key": "w51-st-reg",
            },
            actor_side="subject",
            now_iso=T_BASE_ISO,
        )
        sid = st_reg["stance_id"]
        tse.apply_true_stance_command(
            self.root,
            {
                "action": "advance_stance_from_experience",
                "stance_id": sid,
                "target_status": "FORMED",
                "provenance_tier": "firsthand_lived",
                "receipt_ref": "ep:brew_01",
                "stance_summary_cn": "目前更偏爱中深烘的醇厚口感",
                "shared_with_partner": True,
                "operation_key": "w51-st-form",
            },
            actor_side="subject",
            now_iso=T_BASE_ISO,
        )

        # Partner discusses revealed blind choice -> status DISCUSSED, TA choice still opt_canal!
        r_disc = extractor.run_post_turn_extraction(
            self.root,
            "周末下午去哪家茶馆的话，坡顶茶寮今天刚问过不用排队",
            "原来今天不用排队，那我们可以商量看看。",
            turn_id="t-ts-1",
            message_id="m-ts-1",
            now_iso="2026-11-27T10:10:00+08:00",
        )
        disc_acts = [a for a in r_disc["actions"] if a["action"] == "partner_discuss_blind_choice"]
        self.assertEqual(len(disc_acts), 1)
        self.assertEqual(disc_acts[0]["status"], "applied")
        ts_view_1 = tse.read_true_stance_zero_write(self.root, actor_side="subject", now_iso="2026-11-27T10:10:00+08:00")
        bc_row = ts_view_1["blind_choices"][0]
        self.assertEqual(bc_row["status"], "DISCUSSED")
        self.assertEqual(bc_row["subject_choice_id"], "opt_canal")
        self.assertFalse(bc_row.get("judgment_flipped", False))

        # Partner offers reasoned argument on FORMED stance -> records persuasion, NEVER flips status!
        r_pers = extractor.run_post_turn_extraction(
            self.root,
            "关于手冲浅烘豆风味，其实刚看产地记录柑橘花香很干净，可以试试",
            "听起来有点意思，改天我亲手冲一壶试试看。",
            turn_id="t-ts-2",
            message_id="m-ts-2",
            now_iso="2026-11-27T10:12:00+08:00",
        )
        pers_acts = [a for a in r_pers["actions"] if a["action"] == "partner_persuade_stance"]
        self.assertEqual(len(pers_acts), 1)
        self.assertEqual(pers_acts[0]["status"], "applied")
        ts_view_2 = tse.read_true_stance_zero_write(self.root, actor_side="subject", now_iso="2026-11-27T10:12:00+08:00")
        st_row = ts_view_2["growth_stances"][0]
        self.assertEqual(st_row["status"], "FORMED")
        self.assertEqual(st_row["stance_summary_cn"], "目前更偏爱中深烘的醇厚口感")
        self.assertEqual(len(st_row["partner_persuasions"]), 1)

        # Bare coercion rejected with COERCION_NOT_PERSUASION and zero flip!
        r_coer = extractor.run_post_turn_extraction(
            self.root,
            "手冲浅烘豆风味必须听我的，快改口",
            "这事得自己尝过才算数。",
            turn_id="t-ts-3",
            message_id="m-ts-3",
            now_iso="2026-11-27T10:14:00+08:00",
        )
        coer_acts = [a for a in r_coer["actions"] if a["action"] == "partner_persuade_stance"]
        self.assertEqual(len(coer_acts), 1)
        self.assertEqual(coer_acts[0]["status"], "skipped")
        self.assertEqual(coer_acts[0]["reason_code"], "COERCION_NOT_PERSUASION")


class TestW51Ch42OutreachGuardsAndExpandedCraftSources(unittest.TestCase):
    def test_01_ch42_mh14_and_mh16_guards_while_keeping_lived_missing_notes(self) -> None:
        self.assertIn("matured_missing_note", outreach_prod.HIGH_THRESHOLD_OUTREACH_TRIGGERS)

        with tempfile.TemporaryDirectory(prefix="w51-mh-guards-") as td:
            root = Path(td)
            snap0 = _snapshot_tree(root)

            # 1) MH14: pure longing / thought_of_him NEVER outbound (zero-write refusal)
            mh14_cases = [
                {"note_id": "m1", "is_thought_of_him": True, "summary": "看见路灯亮了"},
                {"note_id": "m2", "kind": "THOUGHT_OF_HIM", "summary": "傍晚吹风想起来"},
                {"note_id": "m3", "kind": "THINKS_OF_HIM", "summary": "路过书店"},
                {"note_id": "m4", "source_domain": "thought_of_him", "summary": "翻旧书页"},
                {"note_id": "m5", "source_domain": "missing_cue", "summary": "听见雨声"},
                {"note_id": "m6", "kind": "PURE_LONGING", "summary": "窗边发呆"},
            ]
            for facts in mh14_cases:
                res = outreach_prod.evaluate_and_enqueue_lived_outreach(
                    root,
                    trigger_kind="matured_missing_note",
                    context_facts=facts,
                    now_iso=T_BASE_ISO,
                )
                self.assertFalse(res["enqueued"], facts)
                self.assertTrue(res["suppressed"])
                self.assertEqual(res["reason_code"], "MH14_THOUGHT_OF_HIM_NEVER_OUTBOUND", facts)
            self.assertEqual(snap0, _snapshot_tree(root))

            # 2) MH16 & 36B:177: recall / absence pressure phrases NEVER outbound (zero-write refusal)
            for phrase in (
                "你都走了几天了",
                "好几天没来看屋里",
                "今天怎么才来",
                "这阵子一直想着你",
                "为什么不理我",
                "快看看我新折的纸船",
                "忙完快回来",
                "想你了快回来吧",
            ):
                res_p = outreach_prod.evaluate_and_enqueue_lived_outreach(
                    root,
                    trigger_kind="matured_missing_note",
                    context_facts={
                        "note_id": "m-press",
                        "kind": "FOUND",
                        "summary": phrase,
                    },
                    now_iso=T_BASE_ISO,
                )
                self.assertFalse(res_p["enqueued"], phrase)
                self.assertEqual(res_p["reason_code"], "MH16_MISSING_PRESSURE_FORBIDDEN", phrase)
            self.assertEqual(snap0, _snapshot_tree(root))

            # 3) Concrete MADE|FOUND|HAPPENED|LEARNED note STILL enqueues cleanly via honest_outbox!
            res_ok = outreach_prod.evaluate_and_enqueue_lived_outreach(
                root,
                trigger_kind="matured_missing_note",
                context_facts={
                    "note_id": "m-lived-ok",
                    "kind": "MADE",
                    "source_domain": "daily_life",
                    "summary": "用风干桂花做了一枚书签夹在桌角",
                },
                now_iso=T_BASE_ISO,
            )
            self.assertTrue(res_ok["enqueued"], res_ok)
            self.assertEqual(res_ok["outbound_status"], "APPROVED_FOR_DELIVERY")

    def test_02_expanded_finished_craft_work_from_v05_home_craft_and_v04_elastic_play(self) -> None:
        # Source A: world/v05_home_craft.json mended patina object within 24h
        with tempfile.TemporaryDirectory(prefix="w51-craft-patina-") as td:
            root = Path(td)
            _init_calm_ecology(root, now_iso="2026-11-27T08:00:00+08:00")
            hc_engine.log_object_patina_or_repair(
                root,
                object_id="ceramic_mug",
                event_kind="mended",
                note_cn="把杯沿细小磕痕用金缮漆补平晾干了",
                author_side="subject",
                operation_key="w51-mend-1",
                now_iso="2026-11-27T09:00:00+08:00",
            )
            hb = outreach_prod.evaluate_heartbeat_outreach_triggers(root, now_iso=T_BASE_ISO)
            self.assertEqual(hb["status"], "enqueued", hb)
            self.assertIn("finished_craft_work", hb["evaluated_triggers"])
            self.assertEqual(hb["enqueued"][0]["trigger_kind"], "finished_craft_work")
            self.assertIn("粗陶茶杯", hb["enqueued"][0]["text"])

        # Source B: world/v05_home_craft.json cowork_wrap_sheets within 24h
        with tempfile.TemporaryDirectory(prefix="w51-craft-wrap-") as td:
            root = Path(td)
            _init_calm_ecology(root, now_iso="2026-11-27T08:00:00+08:00")
            hc_engine.record_cowork_wrap_sheet(
                root,
                duration_minutes=40,
                dialogue_rounds=8,
                focus_topic_cn="海堤地图图层校对",
                warm_beverage_cn="温焙大麦茶",
                next_bookmark_cn="明天继续核对灯塔图例",
                author_side="subject",
                operation_key="w51-wrap-1",
                now_iso="2026-11-27T09:20:00+08:00",
            )
            hb_w = outreach_prod.evaluate_heartbeat_outreach_triggers(root, now_iso=T_BASE_ISO)
            self.assertEqual(hb_w["status"], "enqueued", hb_w)
            self.assertEqual(hb_w["enqueued"][0]["trigger_kind"], "finished_craft_work")
            self.assertIn("海堤地图图层校对", hb_w["enqueued"][0]["text"])

        # Source C: phone/v04_elastic_play.json completed personal_projects within 24h
        with tempfile.TemporaryDirectory(prefix="w51-craft-elastic-") as td:
            root = Path(td)
            _init_calm_ecology(root, now_iso="2026-11-27T08:00:00+08:00")
            ep_engine.apply_elastic_play_mutation(
                root,
                {
                    "action": "curate_personal_project",
                    "op": "start",
                    "project_id": "herb-sketch-booklet",
                    "purpose_cn": "窗台香草手绘小册",
                    "medium_kind": "place_booklet",
                    "operation_key": "w51-ep-start",
                },
                actor_side="subject",
                now_iso="2026-11-27T08:30:00+08:00",
            )
            ep_path = ep_engine.elastic_play_state_path(root)
            ep_doc = json.loads(ep_path.read_text(encoding="utf-8"))
            ep_doc["personal_projects"][0]["status"] = "completed"
            ep_doc["personal_projects"][0]["completed_at"] = "2026-11-27T09:30:00+08:00"
            ep_path.write_text(json.dumps(ep_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

            hb_ep = outreach_prod.evaluate_heartbeat_outreach_triggers(root, now_iso=T_BASE_ISO)
            self.assertEqual(hb_ep["status"], "enqueued", hb_ep)
            self.assertIn("finished_craft_work", hb_ep["evaluated_triggers"])
            self.assertEqual(hb_ep["enqueued"][0]["trigger_kind"], "finished_craft_work")
            self.assertIn("窗台香草手绘小册", hb_ep["enqueued"][0]["text"])


class TestW51HygieneAndFrozenGuidanceInvariants(unittest.TestCase):
    def test_01_sealed_guidance_len_and_owned_files_hygiene(self) -> None:
        plugin_init = REPO_ROOT / "plugins" / "chiyo" / "__init__.py"
        spec = importlib.util.spec_from_file_location("w51_chiyo_init_check", plugin_init)
        assert spec is not None and spec.loader is not None
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        self.assertEqual(len(mod._PHONE_AND_WORLD_GUIDANCE), 1199)

        forbidden_pronouns = ("\u5979", "\u4ed6", "\u5343\u4ee3")
        forbidden_non_veg = (
            "\u732a\u8089",
            "\u725b\u8089",
            "\u9e21\u8089",
            "\u9c7c",
            "\u867e",
            "\u8783",
            "\u57f9\u6839",
            "\u706b\u817f",
            "\u6392\u9aa8",
            "\u7f8a\u8089",
            "\u6d77\u9c9c",
        )
        owned_files = (
            REPO_ROOT / "chiyo_bundle" / "hermes_plugin.py",
            REPO_ROOT / "components" / "life" / "scripts" / "v09_chat_turn_extractor.py",
            REPO_ROOT / "components" / "life" / "scripts" / "proactive_outreach_producer.py",
            Path(__file__).resolve(),
        )
        for fpath in owned_files:
            raw = fpath.read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), f"BOM found in {fpath}")
            self.assertNotIn(b"\r", raw, f"CR found in {fpath}")
            text = raw.decode("utf-8")
            so_chars = [ch for ch in text if unicodedata.category(ch) == "So"]
            self.assertEqual(so_chars, [], f"Emoji/So found in {fpath}: {so_chars[:5]}")
            for tok in forbidden_pronouns:
                self.assertNotIn(tok, text, f"Forbidden pronoun {tok!r} in {fpath}")
            for tok in forbidden_non_veg:
                self.assertNotIn(tok, text, f"Forbidden non-veg token {tok!r} in {fpath}")


if __name__ == "__main__":
    unittest.main()
