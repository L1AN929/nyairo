#!/usr/bin/env python3
"""Wave 53 Full-Outline 7-Day End-to-End Backend Capstone (llm_calls == 0).

Exercises the complete continuous 7-day backend lifecycle on ONE isolated
managed temporary root, plus baseline sealed-file SHA256 checks, empty-root
zero-write guards, live loopback PhoneHTTPServer roundtrips, and Forget Barrier
fail-closed invariants across all views and engines.
"""
from __future__ import annotations

import hashlib
import importlib.util
import io
import json
import os
import re
import secrets
import shutil
import socket
import sys
import tempfile
import threading
import unicodedata
import unittest
import urllib.error
import urllib.request
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Mapping, Optional
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
_PHONE_DIR_STR = str(REPO_ROOT / "components" / "phone")
_ADDED_PATHS: tuple[str, ...] = (
    str(REPO_ROOT),
    str(REPO_ROOT / "chiyo_bundle"),
    str(REPO_ROOT / "scripts"),
    str(REPO_ROOT / "components"),
    str(REPO_ROOT / "components" / "world" / "scripts"),
    str(REPO_ROOT / "components" / "world" / "service"),
    str(REPO_ROOT / "components" / "world" / "service" / "bridge"),
    str(REPO_ROOT / "components" / "life" / "scripts"),
)
for _entry in reversed(_ADDED_PATHS):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)
while _PHONE_DIR_STR in sys.path:
    sys.path.remove(_PHONE_DIR_STR)

_HERMES_VENDOR = REPO_ROOT / "vendor" / "hermes"
if _HERMES_VENDOR.exists() and str(_HERMES_VENDOR) not in sys.path:
    sys.path.append(str(_HERMES_VENDOR))
elif "agent.context_compressor" not in sys.modules:
    import types as _types

    _agent_pkg = _types.ModuleType("agent")
    _cc_mod = _types.ModuleType("agent.context_compressor")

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
        _hc_mod = _types.ModuleType("hermes_constants")
        _hc_mod.get_hermes_home = lambda: Path(os.environ.get("HERMES_HOME", str(REPO_ROOT)))  # type: ignore[attr-defined]
        sys.modules["hermes_constants"] = _hc_mod

from chiyo_bundle import hermes_plugin  # noqa: E402
from chiyo_bundle import lived_context_bridge as ctx_bridge  # noqa: E402
from chiyo_bundle import phone_tool  # noqa: E402
from components.life.scripts import proactive_outreach_producer as outreach_prod  # noqa: E402
from components.life.scripts import v02_agency_depth_engine as ad_engine  # noqa: E402
from components.life.scripts import v02_representation_lease_forget as rlf_mod  # noqa: E402
from components.life.scripts import v02_v03_daily_loop_bridge as loop_bridge  # noqa: E402
from components.life.scripts import v03_clock_evaporation as clock_mod  # noqa: E402
from components.life.scripts import v04_elastic_play_learning as elastic_play  # noqa: E402
from components.life.scripts import v05_dreams_desires_foreshadow as dreams  # noqa: E402
from components.life.scripts import v09_daily_living_routine as routine  # noqa: E402
from components.life.scripts import world_move_opportunity_source as move_src  # noqa: E402
from components.phone import adult_intimacy_view as ai_view  # noqa: E402
from components.phone import capability as phone_capability  # noqa: E402
from components.phone import server as phone_server  # noqa: E402
from components.phone import service as phone_service  # noqa: E402
from components.phone import somatic_comfort_view as somatic_view  # noqa: E402
from components.phone import v03_ecology_view as eco_view  # noqa: E402
from components.phone import v05_home_craft_view as craft_view  # noqa: E402
from components.phone import v05_living_town_view as town_view  # noqa: E402
from components.phone import v08_living_traces_view as traces_view  # noqa: E402
from components.world.scripts import body_lived_needs as bln  # noqa: E402
from components.world.scripts import body_runtime as br  # noqa: E402
from components.world.scripts import instance_paths  # noqa: E402
from components.world.scripts import v04_neighborhood_living as v04_nb  # noqa: E402
from components.world.scripts import v05_home_craft_engine as craft_engine  # noqa: E402
from components.world.scripts import v05_living_town_engine as living_town  # noqa: E402
from components.world.scripts import v08_composable_body as comp_body  # noqa: E402
from components.world.scripts import v08_universal_matter as matter_engine  # noqa: E402
from components.world.scripts import world_content_catalog as catalog  # noqa: E402
from components.world.scripts import world_content_generator as wcg  # noqa: E402
from components.world.scripts import world_daily_rhythm as wdr  # noqa: E402
from components.world.scripts import world_travel_delivery as travel_mod  # noqa: E402
from components.worldgen import generator as wg_gen  # noqa: E402
from components.worldgen import loader as wg_loader  # noqa: E402
from scripts import nyairo_day  # noqa: E402
from scripts import v02_wall_clock_soak as soak_runner  # noqa: E402

while _PHONE_DIR_STR in sys.path:
    sys.path.remove(_PHONE_DIR_STR)

TZ_BJT = timezone(timedelta(hours=8))

SEALED_AND_MANIFEST_SHA256: dict[str, str] = {
    "components/life/scripts/autonomous_life_assembly.py": "f14fe6291e1a604520318ebf69acedb583dfc876bfde42f538d6f91017f37434",
    "components/life/scripts/life_sharing_service.py": "0becf7df4d9b34881817ff6f1defdcc15929eacbd6183d4c8a38c5a048d46038",
    "components/native/native_recall/readonly_recall_adapter.py": "6667ff66fe8105f28f436609f0cd8d744b185c0580e7f1642aafef0b873af78a",
    "NOW.md": "d77be1900e94b5e997a389831b864aab5207459bfc5ac763d1b9d90c6c181152",
    "plugins/chiyo/__init__.py": "8d6ba0f9295677c9371f0e9be07442096eba67438451ae99fa57312ca622bed7",
    "components/native/native_recall/production_consumption_evaluator_v0_3.py": "141822d19049a8a5247b68885616cd0c156d616dea84d36ab099584605fc1b41",
    "components/native/native_recall/production_consumption_evaluator_v0.py": "f7fdeccecea1c1a8377f4806d1d09b1a203367eb58bdc56505e021c264eb2400",
    "components/native/native_recall/CANDIDATE_CONSUMPTION_POLICY_V0_3.json": "6228d24345249aed862f56484004c522e7573760d0288480ca3e87008a1514b2",
    "components/world/scripts/v05_unified_world_fabric.py": "e6d5ce671872285935c9840a1de0cb75687b5562fe89c45b5ba10a402ffc0772",
    "scripts/bootstrap.sh": "f674a5359db9a276af1b7a516dad2fe01cb570501f081f9f378bfd0ca6c6f1a5",
}

FORBIDDEN_PRONOUN_OR_NAME_TOKENS: tuple[str, ...] = (
    "\u5979",
    "\u4ed6",
    "\u5343\u4ee3",
)

FORBIDDEN_CJK_NON_VEG: tuple[str, ...] = (
    "\u8089",
    "\u732a",
    "\u725b",
    "\u9e21",
    "\u9e2d",
    "\u7f8a",
    "\u9c7c",
    "\u867e",
    "\u87f9",
    "\u8d1d",
    "\u706b\u817f",
    "\u57f9\u6839",
    "\u9999\u80a0",
    "\u6392\u9aa8",
    "\u6d77\u9c9c",
    "\u523a\u8eab",
)

POSIX_ONLY = unittest.skipUnless(
    hasattr(socket, "AF_UNIX") and os.name == "posix",
    "Requires POSIX AF_UNIX/flock (run inside WSL)",
)


def _dt(day_str: str, hhmm: str) -> datetime:
    y, m, d = (int(x) for x in day_str.split("-", 2))
    hh, mm = (int(x) for x in hhmm.split(":", 1))
    return datetime(y, m, d, hh, mm, tzinfo=TZ_BJT)


def _iso(day_str: str, hhmm: str) -> str:
    return _dt(day_str, hhmm).isoformat(timespec="seconds")


def _snapshot_tree(root: Path) -> dict[str, tuple[int, int, str]]:
    snap: dict[str, tuple[int, int, str]] = {}
    if not root.exists():
        return snap
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root).as_posix()
        try:
            st = p.lstat()
        except FileNotFoundError:
            continue
        if p.is_symlink():
            snap[rel] = (0, int(st.st_mtime_ns), "symlink")
        elif p.is_file():
            snap[rel] = (int(st.st_size), int(st.st_mtime_ns), hashlib.sha256(p.read_bytes()).hexdigest())
        else:
            snap[rel] = (0, int(st.st_mtime_ns), "dir")
    return snap


def _write_json_lf(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


def _find_dream_hit_seed() -> str:
    for idx in range(500):
        cand = f"w53-dream-hit-{idx}"
        digest = hashlib.sha256(cand.encode("utf-8")).digest()
        if (int.from_bytes(digest[:4], "big") % 10000) < dreams.DREAM_CHANCE_BPS:
            return cand
    raise AssertionError("Unable to find deterministic dream hit seed")


def _open_active_intimacy_permit(root: Path, *, now_iso: str, op_tag: str) -> str:
    ai_view.apply_adult_intimacy_action(
        root,
        {
            "action": "configure_adult_gate",
            "adult_confirmed": True,
            "life_stage": "working_adult",
            "attested_by": "deployer",
            "feature_enabled": True,
            "deploy_tier_cap": "SUGGESTIVE",
            "solo_enabled": False,
        },
        now=now_iso,
        subject_view=False,
    )
    ai_view.apply_adult_intimacy_action(
        root,
        {"action": "configure_body_profile", "preset": "neutral"},
        now=now_iso,
        subject_view=False,
    )
    ai_view.apply_adult_intimacy_action(
        root,
        {
            "action": "register_render_route",
            "route_id": f"w53_route_{op_tag}",
            "max_tier": "SUGGESTIVE",
            "adult_content_allowed": True,
            "policy_basis": "self_hosted_local",
            "set_default": True,
        },
        now=now_iso,
        subject_view=False,
    )
    ai_view.apply_adult_intimacy_action(
        root,
        {
            "action": "confirm_preference_seed",
            "attested_by": "deployer",
            "desire_baseline": "moderate",
            "solo_inclination": "none",
            "stances": {
                "KISSING": "YES",
                "CARESSING_CLOTHED:user_to_subject": "YES",
            },
        },
        now=now_iso,
        subject_view=False,
    )
    ai_view.apply_adult_intimacy_action(
        root,
        {
            "action": "update_partner_limits",
            "allow_subject_initiation": True,
            "preferred_tier": "SUGGESTIVE",
            "stances": {
                "KISSING": "YES",
                "CARESSING_CLOTHED:user_to_subject": "YES",
            },
        },
        now=now_iso,
        subject_view=False,
    )
    ai_view.apply_adult_intimacy_action(
        root,
        {
            "action": "update_private_space",
            "place": "bedroom.bed",
            "door_closed": True,
            "curtains_closed": True,
            "third_party_present": False,
        },
        now=now_iso,
        subject_view=True,
    )
    prop = ai_view.apply_adult_intimacy_action(
        root,
        {
            "action": "propose_scene",
            "proposer": "partner",
            "categories": ["KISSING"],
            "desired_tier": "SUGGESTIVE",
            "operation_key": f"w53-prop-{op_tag}",
        },
        now=now_iso,
        subject_view=False,
    )
    pid = str(prop["action_receipt"]["permit_id"])
    exp_rev = int(prop["scene_permit"]["active_permit"]["permit_revision"])
    ai_view.apply_adult_intimacy_action(
        root,
        {
            "action": "respond_scene",
            "permit_id": pid,
            "responder": "subject",
            "decision": "ACCEPT",
            "expected_revision": exp_rev,
            "operation_key": f"w53-acc-{op_tag}",
        },
        now=now_iso,
        subject_view=True,
    )
    return pid


def _make_mock_move_provider(
    day_root: Path,
    *,
    current_place: str = "home",
    destinations: Optional[list[str]] = None,
    now_iso: str = "2026-08-20T10:00:00+08:00",
) -> move_src.WorldMoveOpportunityProvider:
    dests = destinations if destinations is not None else ["convenience_store", "promenade", "far_lookout"]
    all_locs = list(dict.fromkeys([current_place] + dests))

    class _Resp:
        def __init__(self, outcome: str, data: dict[str, Any]) -> None:
            self.outcome = outcome
            self.data = data

    class _FakeClient:
        def get_status(self) -> _Resp:
            return _Resp("OK", {"ready": True})

        def get_snapshot(self) -> _Resp:
            return _Resp(
                "OK",
                {
                    "location": {"place_id": current_place, "area_id": "room"},
                    "world_revision": 7,
                    "world_id": "hatched_w53",
                    "local_time": now_iso,
                    "observed_at": now_iso,
                    "body": {"pose": "standing", "hands_usable": True},
                    "objects": [],
                },
            )

        def get_available_actions(self) -> _Resp:
            return _Resp("OK", {"actions": []})

    class _FakeIntent:
        def build_action_space(self, observation: dict[str, Any], **_kw: Any) -> dict[str, Any]:
            del observation
            return {
                "candidates": [
                    {"verb": move_src.MOVE_VERB, "params": {"destination_location_id": dst}}
                    for dst in dests
                ]
            }

        def redact_action_space_for_selector(self, space: dict[str, Any]) -> dict[str, Any]:
            return space

    def _catalog_reader(_env: Any, _now: Any, hermes_home: Any = None) -> dict[str, Any]:
        del _env, _now, hermes_home
        return {
            "opportunities": [
                {
                    "location_id": loc,
                    "name": loc,
                    "kind": "store" if "store" in loc else ("park" if loc != "home" else "home"),
                    "availability": {"status": "OPEN"},
                    "reachability": {"walk_seconds": 180},
                    "observed": {"status": "OBSERVED"},
                    "affordances": [],
                }
                for loc in all_locs
            ]
        }

    return move_src.WorldMoveOpportunityProvider(
        client=_FakeClient(),
        action_intent=_FakeIntent(),
        bridge_dir=str(REPO_ROOT / "components" / "world" / "service" / "bridge"),
        catalog_reader=_catalog_reader,
        store_reader=lambda _e, _n, hermes_home=None: None,
        world_home=str(day_root),
        environment={"CHIYO_WORLD_HOME": str(day_root)},
        now=now_iso,
    )


class TestWave53FullOutlineBackendCapstone(unittest.TestCase):
    def setUp(self) -> None:
        self._saved_sys_path = list(sys.path)
        self._saved_env = dict(os.environ)
        self._tmp = tempfile.TemporaryDirectory(prefix="nyairo-w53-cap-")
        self.tmp = Path(self._tmp.name)

    def tearDown(self) -> None:
        try:
            self._tmp.cleanup()
        finally:
            os.environ.clear()
            os.environ.update(self._saved_env)
            sys.path[:] = self._saved_sys_path
            while _PHONE_DIR_STR in sys.path:
                sys.path.remove(_PHONE_DIR_STR)

    def _matter_obj(self, root: Path, object_id: str, *, now_iso: str) -> dict[str, Any]:
        view = matter_engine.read_matter_space_view(root, actor_side="subject", now_iso=now_iso)
        for row in view["objects"]:
            if row["object_id"] == object_id:
                return row
        raise AssertionError(f"object {object_id!r} missing from matter view")

    def test_01_baseline_sealed_hashes_contracts_and_empty_root_guards(self) -> None:
        for rel_path, expected_sha in SEALED_AND_MANIFEST_SHA256.items():
            fp = REPO_ROOT / rel_path
            self.assertTrue(fp.is_file(), f"Missing protected file: {rel_path}")
            actual_sha = hashlib.sha256(fp.read_bytes()).hexdigest()
            self.assertEqual(actual_sha, expected_sha, f"Hash mismatch on {rel_path}")
        release_doc = json.loads((REPO_ROOT / "scripts" / "release.json").read_text(encoding="utf-8"))
        manifest_doc = json.loads((REPO_ROOT / "MANIFEST.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest_doc["version"], release_doc["version"].removeprefix("v"))

        plugin_path = REPO_ROOT / "plugins" / "chiyo" / "__init__.py"
        spec = importlib.util.spec_from_file_location("w53_chiyo_plugin_check", plugin_path)
        assert spec is not None and spec.loader is not None
        plugin_mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(plugin_mod)

        self.assertEqual(len(phone_tool.LIFE_UPDATE_SURFACES), 37)
        self.assertEqual(len(plugin_mod._PHONE_AND_WORLD_GUIDANCE), 1199)
        self.assertEqual(len(soak_runner.GET_ROUTES), 24)
        self.assertEqual(len(set(soak_runner.GET_ROUTES)), 24)
        self.assertEqual(len(routine.SUBJECT_ONLY_ACTIONS), 16)
        self.assertEqual(ctx_bridge.MAX_LIVED_CONTEXT_CHARS, 2800)

        for label, empty_root in (
            ("nonexistent", self.tmp / "empty_nonexistent"),
            ("empty_dir", self.tmp / "empty_dir"),
        ):
            if label == "empty_dir":
                empty_root.mkdir(parents=True, exist_ok=True)
            before = _snapshot_tree(empty_root)

            tick_empty = nyairo_day.run_v03_background_clock_tick(
                empty_root, now_iso="2026-08-20T08:00:00+08:00"
            )
            self.assertEqual(tick_empty["slices_ticked"], [])
            self.assertEqual(tick_empty["llm_calls"], 0)
            self.assertEqual(tick_empty["status"], "skipped_uninitialized")

            bd_empty = (
                ctx_bridge.measure_context_budget_breakdown(
                    empty_root, cfg={}, now_iso="2026-08-20T08:00:00+08:00"
                )
                if label == "empty_dir"
                else ctx_bridge.measure_context_budget_breakdown(
                    empty_root, now_iso="2026-08-20T08:00:00+08:00"
                )
            )
            self.assertTrue(bd_empty["calm_silent"])
            self.assertEqual(bd_empty["total_chars"], 0)

            self.assertEqual(_snapshot_tree(empty_root), before)
            if label == "nonexistent":
                self.assertFalse(empty_root.exists())

    @POSIX_ONLY
    def test_02_seven_day_continuous_lifecycle_and_fail_closed(self) -> None:
        d1 = "2026-08-20"  # Thu - Day 1
        d2 = "2026-08-21"  # Fri - Day 2
        d3 = "2026-08-22"  # Sat - Day 3
        d4 = "2026-08-23"  # Sun - Day 4
        d5 = "2026-08-24"  # Mon - Day 5
        d6 = "2026-08-25"  # Tue - Day 6
        d7 = "2026-08-26"  # Wed - Day 7
        d8 = "2026-08-27"  # Thu - Day 7 completion tick (days_lived == 7)

        # =====================================================================
        # Day 1: 3-Input Genesis, Starter Objects, Balcony Zone & Ring 1 Lock
        # =====================================================================
        hatched = wg_gen.hatch_world_from_three_inputs(
            opening_sentence_cn="高楼都市公寓带落地窗的房间，常吹带雨微风",
            starter_objects=["暖黄台灯", "硬壳纸速写本"],
            is_legacy_upgrade=False,
        )
        self.assertEqual(hatched.terrain_base, "urban_apartment")
        self.assertEqual(hatched.outdoor_drying_zone, "balcony")
        self.assertIn("balcony", hatched.places)
        self.assertEqual(hatched.places["promenade"].ring_tier, 2)
        self.assertFalse(hatched.places["promenade"].unlocked)
        self.assertEqual(hatched.places["far_lookout"].ring_tier, 3)
        self.assertFalse(hatched.places["far_lookout"].unlocked)

        standalone_pkg = self.tmp / "hatched_standalone_pkg"
        wg_gen.materialize_hatched_package(hatched, standalone_pkg, seed=20260820)
        loaded_standalone = wg_loader.load(standalone_pkg, verify=True)
        self.assertIn("balcony", loaded_standalone.locations)
        self.assertEqual(loaded_standalone.content_entry("world").get("outdoor_drying_zone"), "balcony")
        self.assertEqual(loaded_standalone.content_entry("promenade").get("ring_tier"), "2")
        self.assertEqual(loaded_standalone.content_entry("promenade").get("ring_unlocked"), "false")
        self.assertTrue(bool(loaded_standalone.content_entry("promenade").get("edge_hint_cn")))

        inst_root = (self.tmp / "capstone_inst").resolve()
        parser = nyairo_day.build_parser()
        init_args = parser.parse_args(
            [
                "init",
                "--root",
                str(inst_root),
                "--opening-sentence",
                "高楼都市公寓带落地窗的房间，常吹带雨微风",
                "--starter-object",
                "黄铜台灯",
                "--starter-object",
                "空白手账本",
                "--json",
            ]
        )
        init_buf = io.StringIO()
        with mock.patch.object(nyairo_day, "_now_iso", return_value=_iso(d1, "07:00")), redirect_stdout(init_buf):
            rc_init = nyairo_day.cmd_init(init_args)
        self.assertEqual(rc_init, nyairo_day.EXIT_OK, msg=init_buf.getvalue())
        init_report = json.loads(init_buf.getvalue())
        self.assertTrue(init_report["ok"], init_report)
        self.assertEqual(init_report["living_foundation_bootstrap"]["created_count"], 8)
        self.assertEqual(init_report["extended_living_siblings"]["created_count"], 6)

        ai_boot = json.loads((inst_root / "phone" / "adult_intimacy.json").read_text(encoding="utf-8"))
        self.assertFalse(ai_boot["gate"]["adult_confirmed"])
        self.assertEqual(ai_boot["seed"]["seed_status"], "DRAFT")

        inst_pkg = wg_loader.load(inst_root / "world-package", verify=True)
        self.assertIn("balcony", inst_pkg.locations)
        self.assertEqual(inst_pkg.content_entry("world").get("outdoor_drying_zone"), "balcony")

        m_view_d1 = matter_engine.read_matter_space_view(inst_root, actor_side="subject", now_iso=_iso(d1, "07:05"))
        starter_labels = {str(o.get("label_cn") or "") for o in m_view_d1["objects"]}
        self.assertIn("黄铜台灯", starter_labels)
        self.assertIn("空白手账本", starter_labels)

        ring_d1 = wg_gen.read_ring_unlock_state_zero_write(inst_root)
        self.assertTrue(ring_d1["exists"])
        self.assertFalse(ring_d1["places"]["promenade"]["unlocked"])
        self.assertFalse(ring_d1["places"]["far_lookout"]["unlocked"])
        opps_d1 = move_src.observed_move_opportunities(
            {"location": {"place_id": "home"}, "world_revision": 2, "world_id": "hatched_w53"},
            action_space={
                "candidates": [
                    {"verb": move_src.MOVE_VERB, "params": {"destination_location_id": d}}
                    for d in ("convenience_store", "promenade", "far_lookout")
                ]
            },
            occurred_at=_iso(d1, "07:05"),
            observed_at=_iso(d1, "07:05"),
            ring_unlocks=ring_d1,
        )
        opps_by_target = {row["target_refs"][0]: row for row in opps_d1}
        self.assertTrue(bool(opps_by_target["place:promenade"].get("edge_hint_cn")))
        self.assertTrue(bool(opps_by_target["place:far_lookout"].get("edge_hint_cn")))
        self.assertNotIn("edge_hint_cn", opps_by_target["place:convenience_store"])

        # Seed real BodyStore runtime for somatic/metabolism/slope checks
        paths = instance_paths.resolve_instance_paths(inst_root)
        body_store = br.BodyStore(paths.body_dir)
        body_store.save_profile(br.build_profile())
        ln_prof = bln.save_profile(paths.body_dir, bln.build_profile(hunger=0.60, thirst=0.78, toilet=0.15))
        ln_st = bln.initial_state(ln_prof)
        ln_st["last_live_at"] = _iso(d1, "07:05")
        rt_init = br.initial_runtime(at=_iso(d1, "07:05"), lived_needs=ln_st)
        rt_init["somatic"]["fatigue"] = 0.25
        body_store.save_runtime(rt_init)

        # Seed Day 1 public storefront signals (book reservation + cafe drink sales, plus private trap)
        cat_path = inst_root / "world" / "dynamic_content_catalog.json"
        cat_doc = json.loads(cat_path.read_text(encoding="utf-8"))
        cat_doc["auto_refresh_stores"] = ["old_bookshop", "cafe", "bakery_corner", "convenience_store"]
        _write_json_lf(cat_path, cat_doc)
        _write_json_lf(
            inst_root / "world" / "npc_commitments_state.json",
            {
                "schema": "world.v09.npc_commitments.v1",
                "commitments": {
                    "cmt_pub_d1": {
                        "commitment_id": "cmt_pub_d1",
                        "kind": "BOOK_OR_ITEM_RESERVATION",
                        "venue_id": "old_bookshop",
                        "title_cn": "潮汐草木志",
                        "state": "ORDERED",
                        "shared": True,
                        "private_note": "绝不公开的私人批注",
                    },
                    "cmt_priv_d1": {
                        "commitment_id": "cmt_priv_d1",
                        "kind": "BOOK_OR_ITEM_RESERVATION",
                        "venue_id": "old_bookshop",
                        "title_cn": "私密未公开草稿本",
                        "state": "ORDERED",
                        "shared": False,
                    },
                },
            },
        )
        cafe_seed = catalog.register_catalog_batch(
            inst_root,
            items=[
                {
                    "template_id": "drink_warm",
                    "store_id": "cafe",
                    "name_cn": "慢焙桂花乌龙",
                    "price_tier": "standard",
                    "stock_initial": 5,
                    "season": "summer",
                }
            ],
            operation_key="w53-d1-cafe-seed",
            now_iso=_iso(d1, "07:10"),
        )
        self.assertTrue(cafe_seed["ok"], cafe_seed)
        cafe_seed_cid = cafe_seed["registered_items"][0]["catalog_item_id"]
        for i in range(3):
            catalog.decrement_dynamic_item_stock(
                inst_root,
                catalog_item_id=cafe_seed_cid,
                purchase_intent_id=f"w53-d1-sale-{i}",
                now_iso=_iso(d1, "07:12"),
            )
        catalog.seed_keeper_keepsakes(inst_root, operation_key="w53-d1-keepsakes", now_iso=_iso(d1, "07:13"))

        # =====================================================================
        # Day 2: Morning hb_dyn_cat, BUY_SMALL_ITEM guards, Somatic/Memory, Vessels & Fridge Collision
        # =====================================================================
        tick_d2 = nyairo_day.run_v03_background_clock_tick(inst_root, now_iso=_iso(d2, "08:30"))
        self.assertEqual(tick_d2["llm_calls"], 0)
        self.assertIn("dynamic_catalog", tick_d2["slices_ticked"])
        dyn_rec_d2 = tick_d2["dynamic_catalog_receipt"]
        self.assertEqual(len(dyn_rec_d2["refreshed_stores"]), 3)
        self.assertEqual(dyn_rec_d2["store_tiers"].get("old_bookshop"), "neighborhood")
        self.assertEqual(dyn_rec_d2["store_tiers"].get("cafe"), "artisan")
        self.assertEqual(dyn_rec_d2["store_tiers"].get("bakery_corner"), "corner")

        cat_after_d2 = catalog.read_dynamic_catalog_zero_write(
            inst_root, include_out_of_stock=True, include_keeper_keepsakes=True, now_iso=_iso(d2, "08:35")
        )
        cat_d2_blob = json.dumps(cat_after_d2, ensure_ascii=False)
        self.assertIn("潮汐草木志", cat_d2_blob)
        self.assertNotIn("绝不公开的私人批注", cat_d2_blob)
        self.assertNotIn("私密未公开草稿本", cat_d2_blob)
        self.assertTrue(any(ev.get("template_id") == "tea_tasting" and ev.get("venue_id") == "cafe" for ev in cat_after_d2["events"]))
        self.assertTrue(any(ev.get("template_id") == "book_swap" and ev.get("venue_id") == "old_bookshop" for ev in cat_after_d2["events"]))
        # Ring 2 still locked on Day 2 (days_lived == 1 < 2)
        self.assertFalse(wg_gen.read_ring_unlock_state_zero_write(inst_root)["places"]["promenade"]["unlocked"])

        # Top up wallet independently for Day 2 purchases
        eco_view.mutate_v03_ecology_view(
            inst_root,
            {
                "action": "complete_independent_work",
                "job_kind": "proofreading_shift",
                "amount_cents": 6000,
                "title": "镇刊清样校对",
                "work_ref": "w53-wk-d2",
                "operation_key": "w53-d2-topup",
            },
            actor_side="subject",
            now_iso=_iso(d2, "09:00"),
        )
        reg_d2 = catalog.register_catalog_batch(
            inst_root,
            items=[
                {
                    "template_id": "drink_warm",
                    "store_id": "cafe",
                    "name_cn": "陈皮桂花红茶",
                    "description_cn": "温润回甘的热茶",
                    "price_tier": "standard",
                    "price": 420,
                    "stock_initial": 2,
                    "portions": 1,
                    "aroma_cn": "陈皮干桂花茶香",
                    "taste_note_cn": "清甜顺喉",
                    "sweetness_cn": "三分微甜",
                    "sweetness_level": "light",
                    "warmth_cn": "温热暖手",
                    "warmth_effect": "warming",
                    "ingredients_cn": ["红茶", "老陈皮", "干桂花"],
                    "season": "summer",
                },
                {
                    "template_id": "snack_portable",
                    "store_id": "home_goods_store",
                    "name_cn": "海盐杏仁酥铁盒",
                    "description_cn": "四份装酥饼，留铁盒收纳",
                    "price_tier": "standard",
                    "price": 560,
                    "stock_initial": 2,
                    "portions": 4,
                    "taste_note_cn": "酥脆带海盐微甜",
                    "sweetness_cn": "微甜",
                    "warmth_cn": "常温",
                    "ingredients_cn": ["小麦粉", "杏仁", "海盐"],
                    "reusable_container_spec": {
                        "container_kind": "cookie_tin",
                        "label_cn": "雾蓝铁皮酥饼盒",
                        "capacity_slots": 4,
                        "drinkware": False,
                        "supported_capabilities": ["STORE_ITEMS", "ATTACH_LABEL", "ADD_NOTE"],
                    },
                    "season": "summer",
                },
            ],
            events=[
                {
                    "template_id": "tea_tasting",
                    "venue_id": "cafe",
                    "title_cn": "午后新茶试饮席",
                    "featured_catalog_item_id": cafe_seed_cid,
                    "sample_stock": 3,
                    "start_at": _iso(d3, "10:00"),
                    "end_at": _iso(d3, "18:00"),
                    "season": "summer",
                },
                {
                    "template_id": "book_swap",
                    "venue_id": "old_bookshop",
                    "title_cn": "旧书漂流角",
                    "swap_titles": ["海风植物志", "山坡小径手账"],
                    "start_at": _iso(d3, "10:00"),
                    "end_at": _iso(d3, "18:00"),
                    "season": "summer",
                },
            ],
            source_kind="manual_seed",
            trigger_reason="SEASON_ARRIVAL",
            skip_tier_bounds=True,
            operation_key="w53-d2-items",
            now_iso=_iso(d2, "09:05"),
        )
        self.assertTrue(reg_d2["ok"], reg_d2)
        d2_items_by_name = {it["name_cn"]: it["catalog_item_id"] for it in reg_d2["registered_items"]}
        tea_d2_id = d2_items_by_name["陈皮桂花红茶"]
        tin_d2_id = d2_items_by_name["海盐杏仁酥铁盒"]
        tea_ev_d3 = next(e for e in reg_d2["registered_events"] if e["template_id"] == "tea_tasting")
        swap_ev_d3 = next(e for e in reg_d2["registered_events"] if e["template_id"] == "book_swap")

        # 2a. BUY_SMALL_ITEM refuses KEEPER_SELF_RESERVED with zero charge & zero decrement
        keeper_item = next(it for it in cat_after_d2["items"] if bool(it.get("keeper_reserved")))
        keeper_id = keeper_item["catalog_item_id"]
        _, eco_pre_keep = eco_view.read_v03_ecology_view(inst_root, has_subject_capability=True, now_iso=_iso(d2, "09:10"))
        bal_pre_keep = int(eco_pre_keep["data"]["economy"]["available_balance_cents"])
        dl_state: dict[str, Any] = {}
        next_home = {
            "local_date": d2,
            "current_activity": {"kind": "free_living", "primitive": "free_home", "started_hm": "12:00", "title_cn": "回屋", "away_from_home": False},
        }
        res_keeper = routine.settle_slot_transition_effects(
            inst_root,
            dl_state,
            {
                "local_date": d2,
                "kind": "shop",
                "primitive": "casual_away",
                "started_hm": "09:15",
                "title_cn": "看中店主自留旧物",
                "away_from_home": True,
                "effect": {"verb": "BUY_SMALL_ITEM", "catalog_item_id": keeper_id, "item_title": keeper_item["name_cn"], "venue_cn": "旧书店", "price_cents": 200},
            },
            next_home,
            _dt(d2, "09:30"),
        )
        self.assertTrue(any("keeper_reserved" in e for e in res_keeper["settled_events"]), res_keeper["settled_events"])
        _, eco_post_keep = eco_view.read_v03_ecology_view(inst_root, has_subject_capability=True, now_iso=_iso(d2, "09:31"))
        self.assertEqual(int(eco_post_keep["data"]["economy"]["available_balance_cents"]), bal_pre_keep)
        cat_post_keep = catalog.read_dynamic_catalog_zero_write(inst_root, include_out_of_stock=True, include_keeper_keepsakes=True, now_iso=_iso(d2, "09:31"))
        self.assertEqual(cat_post_keep["items_by_id"][keeper_id]["stock_remaining"], keeper_item["stock_remaining"])

        # 2b. ITEM_SPOILED refusal across somatic pulse, dynamic consumption & matter consume (zero charge/decrement)
        warmth_before_sp = float(body_store.load_runtime()["somatic"]["warmth"])
        sp_pulse = somatic_view.apply_thermal_drink_or_food_pulse(
            inst_root,
            warmth_effect="warming",
            item_title="隔夜变质米乳",
            freshness="spoiled",
            now_iso=_iso(d2, "09:35"),
        )
        self.assertFalse(sp_pulse["ok"])
        self.assertFalse(sp_pulse["applied"])
        self.assertEqual(sp_pulse["warmth_delta"], 0.0)
        self.assertEqual(sp_pulse["reason_code"], "ITEM_SPOILED")
        self.assertEqual(float(body_store.load_runtime()["somatic"]["warmth"]), warmth_before_sp)

        sp_cons = living_town.settle_dynamic_item_consumption(
            inst_root,
            {"item_id": "spoiled_rice_milk", "name_cn": "隔夜变质米乳", "freshness": "spoiled"},
            now_iso=_iso(d2, "09:36"),
        )
        self.assertFalse(sp_cons["ok"])
        self.assertFalse(sp_cons["settled"])
        self.assertEqual(sp_cons["reason_code"], "ITEM_SPOILED")

        matter_engine.compose_open_act(
            inst_root,
            {
                "intent_cn": "把短保质期米乳先搁在厨房角待倒",
                "steps": [
                    {
                        "op": "INTRODUCE_ITEM",
                        "object_id": "spoiled_milk_01",
                        "label_cn": "隔夜米乳",
                        "item_kind": "drink",
                        "target_parent_id": "kitchen_sink",
                        "shelf_life_hours": 1,
                        "portions": 2,
                    }
                ],
            },
            now_iso=_iso(d2, "07:30"),
        )
        matter_engine.settle_matter_physics(inst_root, now_iso=_iso(d2, "09:37"))
        with self.assertRaises(matter_engine.V08MatterError) as sp_err:
            matter_engine.compose_open_act(
                inst_root,
                {"intent_cn": "试喝一口", "steps": [{"op": "CONSUME_PORTION", "object_id": "spoiled_milk_01"}]},
                now_iso=_iso(d2, "09:38"),
            )
        self.assertEqual(sp_err.exception.reason_code, "ITEM_SPOILED")
        self.assertEqual(int(self._matter_obj(inst_root, "spoiled_milk_01", now_iso=_iso(d2, "09:38"))["portions_left"]), 2)
        self.assertEqual(int(eco_view.read_v03_ecology_view(inst_root, has_subject_capability=True, now_iso=_iso(d2, "09:38"))[1]["data"]["economy"]["available_balance_cents"]), bal_pre_keep)

        # 2c. Valid 1:1 JPY purchase -> deliberate_purchase BEFORE decrement + somatic thermal + flavor memory
        call_order: list[str] = []
        orig_mut_eco = eco_view.mutate_v03_ecology_view
        orig_dec_stock = catalog.decrement_dynamic_item_stock

        def _spy_eco(root_a: Any, payload_a: Any, **kw_a: Any) -> Any:
            if isinstance(payload_a, Mapping) and payload_a.get("action") == "deliberate_purchase":
                call_order.append("deliberate_purchase")
            return orig_mut_eco(root_a, payload_a, **kw_a)

        def _spy_dec(root_a: Any, **kw_a: Any) -> Any:
            call_order.append("decrement_stock")
            return orig_dec_stock(root_a, **kw_a)

        thirst_before = float(body_store.load_runtime()["lived_needs"]["levels"]["thirst"])
        warmth_before = float(body_store.load_runtime()["somatic"]["warmth"])
        with mock.patch.object(eco_view, "mutate_v03_ecology_view", side_effect=_spy_eco), mock.patch.object(
            catalog, "decrement_dynamic_item_stock", side_effect=_spy_dec
        ):
            res_tea_buy = routine.settle_slot_transition_effects(
                inst_root,
                dl_state,
                {
                    "local_date": d2,
                    "kind": "shop",
                    "primitive": "casual_away",
                    "started_hm": "10:00",
                    "title_cn": "买陈皮桂花红茶",
                    "away_from_home": True,
                    "effect": {"verb": "BUY_SMALL_ITEM", "catalog_item_id": tea_d2_id, "item_title": "陈皮桂花红茶", "venue_cn": "街角茶屋", "price_cents": 420},
                },
                next_home,
                _dt(d2, "10:30"),
            )
        self.assertEqual(call_order, ["deliberate_purchase", "decrement_stock"])
        self.assertTrue(any(e.startswith(f"dyn_item:{tea_d2_id}:") for e in res_tea_buy["settled_events"]))
        self.assertTrue(any(e.startswith(f"buy_somatic:{tea_d2_id}:") for e in res_tea_buy["settled_events"]))
        self.assertIn("420日元", dl_state["settled_traces"][-1]["summary_cn"])
        bal_post_tea = int(eco_view.read_v03_ecology_view(inst_root, has_subject_capability=True, now_iso=_iso(d2, "10:31"))[1]["data"]["economy"]["available_balance_cents"])
        self.assertEqual(bal_post_tea, bal_pre_keep - 420)
        self.assertLess(float(body_store.load_runtime()["lived_needs"]["levels"]["thirst"]), thirst_before)
        self.assertGreater(float(body_store.load_runtime()["somatic"]["warmth"]), warmth_before)
        recall_tea = json.loads((inst_root / "memory" / "v02_recall_projection_state.json").read_text(encoding="utf-8"))
        recall_tea_blob = json.dumps(recall_tea.get("memories") or {}, ensure_ascii=False)
        self.assertIn("三分微甜", recall_tea_blob)
        self.assertIn("温热暖手", recall_tea_blob)
        self.assertIn("老陈皮", recall_tea_blob)

        # 2d. portions > 1 vessel preserved in v08_universal_matter
        res_tin_buy = routine.settle_slot_transition_effects(
            inst_root,
            dl_state,
            {
                "local_date": d2,
                "kind": "shop",
                "primitive": "casual_away",
                "started_hm": "11:00",
                "title_cn": "买海盐杏仁酥铁盒",
                "away_from_home": True,
                "effect": {"verb": "BUY_SMALL_ITEM", "catalog_item_id": tin_d2_id, "item_title": "海盐杏仁酥铁盒", "venue_cn": "杂货铺", "price_cents": 560},
            },
            next_home,
            _dt(d2, "11:30"),
        )
        self.assertTrue(any(e.startswith(f"matter_portions:{tin_d2_id}:3:") for e in res_tin_buy["settled_events"]))
        matter_after_tin = matter_engine.read_matter_space_view(inst_root, actor_side="subject", now_iso=_iso(d2, "11:35"))
        tin_objs = [o for o in matter_after_tin["objects"] if "海盐杏仁酥" in str(o.get("label_cn") or "")]
        self.assertTrue(tin_objs)
        self.assertEqual(int(tin_objs[0]["portions_left"]), 3)

        # 2e. Ch.114 duplicate fridge soy/oat milk carton triggers "fridge_duplicate_collision"
        r_soy1 = matter_engine.compose_open_act(
            inst_root,
            {
                "intent_cn": "放进第一盒原味豆乳",
                "steps": [
                    {
                        "op": "INTRODUCE_ITEM",
                        "object_id": "soy_milk_01",
                        "label_cn": "原味豆乳",
                        "item_kind": "drink",
                        "target_parent_id": "home_fridge",
                        "open_state": "closed",
                        "portions": 4,
                    }
                ],
            },
            now_iso=_iso(d2, "13:00"),
        )
        self.assertNotIn("fridge_duplicate_collision", r_soy1)
        r_oat = matter_engine.partner_bring_item(
            inst_root,
            {
                "object_id": "oat_milk_01",
                "label_cn": "燕麦奶",
                "item_kind": "drink",
                "target_parent_id": "home_fridge",
                "open_state": "closed",
                "portions": 4,
            },
            now_iso=_iso(d2, "13:05"),
        )
        self.assertNotIn("fridge_duplicate_collision", r_oat)
        r_soy2 = matter_engine.compose_open_act(
            inst_root,
            {
                "intent_cn": "又买了一盒未拆封豆乳放进冰箱",
                "steps": [
                    {
                        "op": "INTRODUCE_ITEM",
                        "object_id": "soy_milk_02",
                        "label_cn": "浓醇豆乳",
                        "item_kind": "drink",
                        "target_parent_id": "home_fridge",
                        "open_state": "closed",
                        "portions": 4,
                    }
                ],
            },
            now_iso=_iso(d2, "13:10"),
        )
        coll = r_soy2.get("fridge_duplicate_collision")
        self.assertIsNotNone(coll)
        assert coll is not None
        self.assertTrue(coll["detected"])
        self.assertEqual(coll["flavor"], "soy_milk")
        self.assertEqual(coll["unopened_count"], 2)
        self.assertTrue(coll["both_kept"])

        # =====================================================================
        # Day 3: Ring 2 Edge/Days Unlock, Tea Tasting, Book Swap, Slope Outing & M34 Curio Shortcut
        # =====================================================================
        # Edge walk unlocks "promenade" first, then Day 3 heartbeat (days_lived == 2) unlocks remaining Ring 2
        prov_d3 = _make_mock_move_provider(
            inst_root, current_place="promenade", destinations=["home", "far_lookout"], now_iso=_iso(d3, "08:00")
        )
        prov_d3.observe(occurred_at=_iso(d3, "08:00"))
        self.assertTrue(wg_gen.read_ring_unlock_state_zero_write(inst_root)["places"]["promenade"]["unlocked"])
        self.assertFalse(wg_gen.read_ring_unlock_state_zero_write(inst_root)["places"]["flower_craft_shop"]["unlocked"])

        tick_d3 = nyairo_day.run_v03_background_clock_tick(inst_root, now_iso=_iso(d3, "08:30"))
        self.assertEqual(tick_d3["llm_calls"], 0)
        self.assertIn("world_ring_unlocks", tick_d3["slices_ticked"])
        self.assertIn("flower_craft_shop", tick_d3["world_ring_unlocks_receipt"]["newly_unlocked"])
        ring_d3 = wg_gen.read_ring_unlock_state_zero_write(inst_root)
        self.assertTrue(ring_d3["places"]["promenade"]["unlocked"])
        self.assertTrue(ring_d3["places"]["flower_craft_shop"]["unlocked"])
        self.assertFalse(ring_d3["places"]["far_lookout"]["unlocked"])

        # Tea tasting (sample_stock 3 -> 2) & book swap settlement
        next_home_d3 = {
            "local_date": d3,
            "current_activity": {"kind": "free_living", "primitive": "free_home", "started_hm": "15:00", "title_cn": "回屋", "away_from_home": False},
        }
        res_taste = routine.settle_slot_transition_effects(
            inst_root,
            dl_state,
            {
                "local_date": d3,
                "kind": "casual_away",
                "primitive": "casual_away",
                "started_hm": "10:30",
                "title_cn": "参加茶席试饮",
                "away_from_home": True,
                "effect": {"verb": "SOCIAL_INTERACT", "event_id": tea_ev_d3["event_id"], "target_cn": "茶屋店主", "venue_cn": "街角茶屋"},
            },
            next_home_d3,
            _dt(d3, "11:15"),
        )
        self.assertTrue(any(e.startswith(f"dyn_event_sample:{tea_ev_d3['event_id']}:") for e in res_taste["settled_events"]))
        cat_d3 = catalog.read_dynamic_catalog_zero_write(inst_root, now_iso=_iso(d3, "11:20"))
        self.assertEqual(cat_d3["events_by_id"][tea_ev_d3["event_id"]]["sample_stock"], 2)

        res_swap = routine.settle_slot_transition_effects(
            inst_root,
            dl_state,
            {
                "local_date": d3,
                "kind": "casual_away",
                "primitive": "casual_away",
                "started_hm": "11:30",
                "title_cn": "逛旧书交换角",
                "away_from_home": True,
                "effect": {"verb": "VISIT_PLACE", "event_id": swap_ev_d3["event_id"], "venue_cn": "旧书店"},
            },
            next_home_d3,
            _dt(d3, "12:15"),
        )
        self.assertTrue(any(e.startswith(f"dyn_event_book_swap:{swap_ev_d3['event_id']}:") for e in res_swap["settled_events"]))
        recall_d3 = json.loads((inst_root / "memory" / "v02_recall_projection_state.json").read_text(encoding="utf-8"))
        self.assertIn("海风植物志", json.dumps(recall_d3.get("memories") or {}, ensure_ascii=False))

        # Ch.117 uphill/downhill outing transitions (town engine + routine somatic fatigue)
        out_up = living_town.record_subject_outing_transition(
            inst_root, target_spot_id="hillside_overlook", carried_heavy_count=1, now_iso=_iso(d3, "13:30")
        )
        self.assertTrue(out_up["ok"])
        self.assertEqual(out_up["body_tag"], "uphill_strain")
        self.assertGreater(out_up["elevation_delta_m"], 0)

        out_down = living_town.record_subject_outing_transition(
            inst_root, target_spot_id="river_pier", now_iso=_iso(d3, "14:15")
        )
        self.assertTrue(out_down["ok"])
        self.assertEqual(out_down["body_tag"], "downhill_breeze_in_collar")
        self.assertLess(out_down["elevation_delta_m"], 0)

        fat_pre_up = float(body_store.load_runtime()["somatic"]["fatigue"])
        res_slope_up = routine.settle_slot_transition_effects(
            inst_root,
            dl_state,
            {
                "local_date": d3,
                "kind": "casual_away",
                "primitive": "casual_away",
                "started_hm": "14:20",
                "title_cn": "走上山坡眺望台吹风",
                "away_from_home": True,
                "effect": {
                    "verb": "VISIT_PLACE",
                    "target_spot": "hillside_overlook",
                    "venue_cn": "山坡眺望台",
                    "carried_heavy_count": 1,
                },
            },
            next_home_d3,
            _dt(d3, "14:40"),
        )
        self.assertTrue(any(e.startswith("outing_elevation:uphill_strain:") for e in res_slope_up["settled_events"]))
        self.assertGreater(float(body_store.load_runtime()["somatic"]["fatigue"]), fat_pre_up)

        # M34 secondhand curio margin note unlocking moss_* shortcut
        c_m34, b_m34 = town_view.handle_v05_living_town_action(
            inst_root,
            {
                "action": "unlock_shortcut_from_curio_note",
                "shortcut_id": "moss_bookshop_overlook",
                "book_title": "海坂植物写生旧册",
                "margin_note_cn": "铅笔淡字记着：旧书铺后老电线杆旁石阶直通坡顶。",
                "operation_key": "op_w53_m34",
            },
            has_subject_capability=True,
            now_iso=_iso(d3, "15:00"),
        )
        self.assertEqual(c_m34, 200, b_m34)
        self.assertTrue(b_m34["action_receipt"]["newly_unlocked"])
        self.assertTrue(str(b_m34["action_receipt"]["shortcut_id"]).startswith("moss_"))
        self.assertIn("moss_bookshop_overlook", [s["shortcut_id"] for s in b_m34["elevation_map"]["discovered_shortcuts"]])

        # Day 3 cool day #1 for M08 two-day fleece drape
        craft_view.handle_v05_home_craft_action(
            inst_root,
            {"action": "update_room_moment_state", "outdoor_temp_c": 15.0, "operation_key": "op_w53_m08_d3"},
            has_subject_capability=False,
            now_iso=_iso(d3, "18:00"),
        )

        # =====================================================================
        # Day 4: Rain Ripples, Stroll Shelter, Ch.114/116 Micro-Optics & M05/07/08/14/20/27/29/30/32
        # =====================================================================
        # Free desktop slots & introduce open paper + closed jar + private drawer letter
        matter_engine.compose_open_act(
            inst_root,
            {
                "intent_cn": "腾出书桌两个空位摆放便签与玻璃罐",
                "steps": [
                    {"op": "PLACE_OR_MOVE", "object_id": "pen_01", "target_parent_id": "home_staging_corner"},
                    {"op": "PLACE_OR_MOVE", "object_id": "pen_02", "target_parent_id": "home_staging_corner"},
                    {"op": "INTRODUCE_ITEM", "object_id": "desk_open_note", "label_cn": "桌边手写便签", "item_kind": "paper", "target_parent_id": "home_desk", "paper_like": True, "inscribed_text_cn": "午后去旧书铺看看"},
                    {"op": "INTRODUCE_ITEM", "object_id": "desk_glass_jar", "label_cn": "透明玻璃罐", "item_kind": "vessel", "target_parent_id": "home_desk", "capacity_slots": 2, "cleanliness": "clean"},
                    {"op": "INTRODUCE_ITEM", "object_id": "jar_protected_note", "label_cn": "玻璃罐里的干花书签纸", "item_kind": "paper", "target_parent_id": "desk_glass_jar", "paper_like": True, "inscribed_text_cn": "干桂花书签"},
                    {"op": "INTRODUCE_ITEM", "object_id": "drawer_private_letter", "label_cn": "抽屉里的信纸", "item_kind": "paper", "target_parent_id": "subject_private_drawer", "paper_like": True, "visibility": "private", "inscribed_text_cn": "收好在抽屉里的字条"},
                ],
            },
            now_iso=_iso(d4, "08:50"),
        )
        v04_nb.apply_v04_neighborhood_command(
            inst_root,
            {"action": "set_local_weather", "weather": "rain", "operation_key": "w53-d4-rain"},
            actor_side="subject",
            now_iso=_iso(d4, "09:00"),
        )
        _write_json_lf(inst_root / "phone" / "home_window.json", {"window_state": "open", "lamp_on": True})
        ripple_d4 = matter_engine.apply_fabric_ripple_to_matter_state(
            inst_root,
            sunbeam_zone="",
            nightlight_auto_on=False,
            window_state="open",
            weather="heavy_rain",
            minutes=15,
            now_iso=_iso(d4, "09:15"),
        )
        self.assertEqual(ripple_d4["llm_calls"], 0)
        self.assertIn("desk_open_note", ripple_d4["changed_objects"])
        self.assertNotIn("jar_protected_note", ripple_d4["changed_objects"])
        self.assertNotIn("drawer_private_letter", ripple_d4["changed_objects"])
        self.assertTrue(self._matter_obj(inst_root, "desk_open_note", now_iso=_iso(d4, "09:15"))["water_smudged"])
        self.assertEqual(self._matter_obj(inst_root, "jar_protected_note", now_iso=_iso(d4, "09:15"))["moisture"], "dry")
        self.assertEqual(self._matter_obj(inst_root, "drawer_private_letter", now_iso=_iso(d4, "09:15"))["moisture"], "dry")

        # M30 borrow umbrella during heavy rain
        c_bor, b_bor = town_view.handle_v05_living_town_action(
            inst_root,
            {"action": "borrow_shop_umbrella", "venue_id": "old_bookshop", "operation_key": "op_w53_umb_bor"},
            has_subject_capability=True,
            now_iso=_iso(d4, "09:30"),
        )
        self.assertEqual(c_bor, 200, b_bor)
        self.assertEqual(b_bor["town_moments"]["loaned_umbrella_venue_id"], "old_bookshop")
        self.assertEqual(b_bor["action_receipt"]["guilt_penalty"], 0)

        # M20 90s railway crossing barrier pause
        c_m20, b_m20 = town_view.handle_v05_living_town_action(
            inst_root,
            {"action": "interact_town_moment", "moment_kind": "railway_crossing", "spot_id": "river_pier", "operation_key": "op_w53_m20"},
            has_subject_capability=True,
            now_iso=_iso(d4, "09:45"),
        )
        self.assertEqual(c_m20, 200, b_m20)
        self.assertEqual(b_m20["action_receipt"]["crossing_barrier_wait_s"], 90)
        self.assertEqual(b_m20["action_receipt"]["impatience_penalty"], 0)

        # tick_companionship_stroll heavy-rain eaves shelter & partner-close completed_solo_return
        world_home = paths.world_home
        matter_engine.compose_open_act(
            inst_root,
            {
                "intent_cn": "把温热豆乳茶装包带着走",
                "steps": [
                    {"op": "INTRODUCE_ITEM", "object_id": "carried_warm_soytea", "label_cn": "温热豆乳茶", "item_kind": "drink", "target_parent_id": "dining_table", "thermal": "warm"},
                    {"op": "PACK_FOR_OUTING", "carrier_id": "canvas_bag", "item_ids": ["carried_warm_soytea"]},
                ],
            },
            now_iso=_iso(d4, "10:00"),
        )
        travel_mod.start_walking_together(
            world_home, "home", "park", now_iso=_iso(d4, "10:05"), operation_key="w53_walk_rain"
        )
        eaves_res = travel_mod.tick_companionship_stroll(world_home, now_iso=_iso(d4, "10:10"), rain_heavy=True)
        self.assertEqual(eaves_res["mode"], "WAITING_UNDER_EAVES")
        self.assertEqual(eaves_res["impatience_penalty"], 0)
        solo_res = travel_mod.tick_companionship_stroll(world_home, now_iso=_iso(d4, "10:15"), partner_window_closed=True)
        self.assertEqual(solo_res["status"], "completed_solo_return")
        self.assertEqual(solo_res["location_id"], "home")
        self.assertIn("carried_warm_soytea", solo_res["placed_on_desk_ids"])
        self.assertIn("温热豆乳茶", solo_res["desk_cue_cn"])

        # Rain stops at 11:00 -> M30 return umbrella, M14 post-rain eaves drip, M32 damp bench
        v04_nb.apply_v04_neighborhood_command(
            inst_root,
            {"action": "set_local_weather", "weather": "clear", "operation_key": "w53-d4-clear"},
            actor_side="subject",
            now_iso=_iso(d4, "11:00"),
        )
        living_town.advance_town_pulse(inst_root, elapsed_hours=1.0, weather_override="rain", now_iso=_iso(d4, "10:50"))
        living_town.advance_town_pulse(inst_root, elapsed_hours=0.2, weather_override="clear", now_iso=_iso(d4, "11:00"))

        c_ret, b_ret = town_view.handle_v05_living_town_action(
            inst_root,
            {"action": "return_shop_umbrella", "venue_id": "old_bookshop", "operation_key": "op_w53_umb_ret"},
            has_subject_capability=True,
            now_iso=_iso(d4, "11:05"),
        )
        self.assertEqual(c_ret, 200, b_ret)
        self.assertIsNone(b_ret["town_moments"]["loaned_umbrella_venue_id"])
        self.assertTrue(b_ret["action_receipt"]["returned_on_clear_visit"])

        craft_view.handle_v05_home_craft_action(
            inst_root,
            {"action": "update_room_moment_state", "rain_stopped_at": _iso(d4, "11:00"), "eaves_material": "bamboo_slate", "operation_key": "op_w53_m14"},
            has_subject_capability=True,
            now_iso=_iso(d4, "11:00"),
        )
        _, b_m14_8 = craft_view.read_v05_home_craft_view(inst_root, now_iso=_iso(d4, "11:08"))
        self.assertTrue(b_m14_8["room_moments"]["eaves_drip"]["post_rain_eaves_drip_active"])
        self.assertAlmostEqual(b_m14_8["room_moments"]["eaves_drip"]["remaining_minutes"], 12.0, places=2)
        _, b_m14_22 = craft_view.read_v05_home_craft_view(inst_root, now_iso=_iso(d4, "11:22"))
        self.assertFalse(b_m14_22["room_moments"]["eaves_drip"]["post_rain_eaves_drip_active"])

        s_m32 = living_town.read_living_town_snapshot(inst_root, now_iso=_iso(d4, "11:25"))
        self.assertTrue(s_m32["town_moments"]["bench_damp_after_rain"])
        c_m32, b_m32 = town_view.handle_v05_living_town_action(
            inst_root,
            {"action": "interact_town_moment", "moment_kind": "damp_park_bench", "choice": "wipe_handkerchief", "operation_key": "op_w53_m32"},
            has_subject_capability=False,
            now_iso=_iso(d4, "11:26"),
        )
        self.assertEqual(c_m32, 200, b_m32)
        self.assertTrue(b_m32["action_receipt"]["seat_dry_ready"])

        # Ch.114 inverted plate-lid soup cuts thermal cooling rate by 50% (30m -> 60m)
        res_soups = matter_engine.compose_open_act(
            inst_root,
            {
                "intent_cn": "盛出两碗热蔬菜浓汤",
                "steps": [
                    {"op": "INTRODUCE_ITEM", "object_id": "soup_uncovered", "label_cn": "番茄蔬菜浓汤", "item_kind": "prepared_food", "target_parent_id": "dining_table", "thermal": "hot", "portions": 2},
                    {"op": "INTRODUCE_ITEM", "object_id": "soup_covered", "label_cn": "南瓜蔬菜浓汤", "item_kind": "prepared_food", "target_parent_id": "dining_table", "thermal": "hot", "portions": 2},
                ],
            },
            now_iso=_iso(d4, "12:00"),
        )
        self.assertEqual(res_soups["status"], "applied", res_soups)
        cov_rec = matter_engine.cover_with_plate_lid(
            inst_root, object_id="soup_covered", covered=True, operation_key="op_w53_lid", now_iso=_iso(d4, "12:00")
        )
        self.assertEqual(cov_rec["cooling_rate_multiplier"], 0.5)
        self.assertEqual(cov_rec["effective_cool_minutes"], 60.0)
        matter_engine.settle_matter_physics(inst_root, now_iso=_iso(d4, "12:45"))
        self.assertEqual(self._matter_obj(inst_root, "soup_uncovered", now_iso=_iso(d4, "12:45"))["thermal"], "room")
        self.assertEqual(self._matter_obj(inst_root, "soup_covered", now_iso=_iso(d4, "12:45"))["thermal"], "hot")
        matter_engine.settle_matter_physics(inst_root, now_iso=_iso(d4, "13:00"))
        self.assertEqual(self._matter_obj(inst_root, "soup_covered", now_iso=_iso(d4, "13:00"))["thermal"], "room")

        # Ch.116 window sun-jar, M05 5m kettle auto-off, M07 5-flip spine, M08 2-day cool fleece, tea-ring & 12-shot film
        _, b_jar = craft_view.handle_v05_home_craft_action(
            inst_root,
            {"action": "update_room_moment_state", "sun_jar_active": True, "sun_jar_contents_cn": "洋甘菊薄荷叶茶", "operation_key": "op_w53_jar"},
            has_subject_capability=False,
            now_iso=_iso(d4, "14:00"),
        )
        self.assertEqual(b_jar["room_moments"]["window_sun_jar"]["steep_mode"], "sunny_afternoon_warm_infusion")

        craft_view.handle_v05_home_craft_action(
            inst_root,
            {"action": "update_room_moment_state", "kettle_start_boil": True, "operation_key": "op_w53_m05"},
            has_subject_capability=True,
            now_iso=_iso(d4, "15:00"),
        )
        _, b_k5 = craft_view.read_v05_home_craft_view(inst_root, now_iso=_iso(d4, "15:05"))
        self.assertEqual(b_k5["room_moments"]["kettle"]["state"], "boiled_auto_off")
        self.assertTrue(b_k5["room_moments"]["kettle"]["whistle_chimed"])
        self.assertFalse(b_k5["room_moments"]["kettle"]["burner_on"])

        craft_view.handle_v05_home_craft_action(
            inst_root,
            {"action": "update_room_moment_state", "book_title_cn": "海岸野草手记", "book_current_page": 60, "book_total_pages": 240, "book_flip_count": 4, "operation_key": "op_w53_m07_a"},
            has_subject_capability=True,
            now_iso=_iso(d4, "15:10"),
        )
        _, b_m07 = craft_view.handle_v05_home_craft_action(
            inst_root,
            {"action": "update_room_moment_state", "book_current_page": 72, "book_flip_delta": 1, "operation_key": "op_w53_m07_b"},
            has_subject_capability=True,
            now_iso=_iso(d4, "15:12"),
        )
        self.assertEqual(b_m07["room_moments"]["open_book"]["flip_count"], 5)
        self.assertTrue(b_m07["room_moments"]["spine_flattened"])

        _, b_m08_d4 = craft_view.handle_v05_home_craft_action(
            inst_root,
            {"action": "update_room_moment_state", "outdoor_temp_c": 13.5, "operation_key": "op_w53_m08_d4"},
            has_subject_capability=False,
            now_iso=_iso(d4, "15:15"),
        )
        self.assertEqual(b_m08_d4["room_moments"]["autumn_throw"]["consecutive_cool_days"], 2)
        self.assertTrue(b_m08_d4["room_moments"]["sofa_fleece_draped"])

        # Center-outward tea-ring drying + 12-shot half-frame diptych
        matter_engine.compose_open_act(
            inst_root,
            {
                "intent_cn": "桌上留下一圈湿茶渍",
                "steps": [
                    {"op": "INTRODUCE_ITEM", "object_id": "tea_ring_01", "label_cn": "桌面茶水环印", "item_kind": "everyday", "target_parent_id": "dining_table", "moisture": "wet", "is_water_ring": True}
                ],
            },
            now_iso=_iso(d4, "15:20"),
        )
        ring_60 = self._matter_obj(inst_root, "tea_ring_01", now_iso=_iso(d4, "16:20"))
        self.assertAlmostEqual(ring_60["ring_dry_center_ratio"], 0.5, places=3)
        matter_engine.settle_matter_physics(inst_root, now_iso=_iso(d4, "17:20"))
        ring_120 = self._matter_obj(inst_root, "tea_ring_01", now_iso=_iso(d4, "17:20"))
        self.assertEqual(ring_120["moisture"], "dry")
        self.assertEqual(ring_120["ring_dry_center_ratio"], 1.0)

        for idx in range(1, 13):
            c_hf, _ = craft_view.handle_v05_home_craft_action(
                inst_root,
                {"action": "snap_half_frame_exposure", "scene_cn": f"夏末街景半格第{idx}张", "operation_key": f"op_w53_hf_{idx}"},
                has_subject_capability=True,
                now_iso=_iso(d4, f"17:{20 + idx:02d}"),
            )
            self.assertEqual(c_hf, 200)
        c_dev, b_dev = craft_view.handle_v05_home_craft_action(
            inst_root,
            {"action": "develop_half_frame_roll", "operation_key": "op_w53_hf_dev"},
            has_subject_capability=True,
            now_iso=_iso(d4, "17:40"),
        )
        self.assertEqual(c_dev, 200)
        self.assertTrue(b_dev["half_frame_roll"]["developed"])
        self.assertEqual(len(b_dev["half_frame_roll"]["diptych_pairs"]), 6)

        # M29 warm footbath + somatic warmth pulse
        warmth_pre_fb = float(body_store.load_runtime()["somatic"]["warmth"])
        c_fb, b_fb = town_view.handle_v05_living_town_action(
            inst_root,
            {"action": "use_town_footbath", "spot_id": "river_pier", "duration_minutes": 12, "operation_key": "op_w53_m29"},
            has_subject_capability=True,
            now_iso=_iso(d4, "18:10"),
        )
        self.assertEqual(c_fb, 200, b_fb)
        self.assertTrue(b_fb["action_receipt"]["foot_warmth_recovered"])
        self.assertTrue(b_fb["action_receipt"]["rising_steam_visible"])
        self.assertGreater(float(body_store.load_runtime()["somatic"]["warmth"]), warmth_pre_fb)

        # Ch.116 night glass reflection & sea-buoy shortwave radio (21:30 rain + warm lamp)
        v04_nb.apply_v04_neighborhood_command(
            inst_root,
            {"action": "set_local_weather", "weather": "rain", "operation_key": "w53-d4-nightrain"},
            actor_side="subject",
            now_iso=_iso(d4, "21:25"),
        )
        _write_json_lf(inst_root / "phone" / "home_window.json", {"window_state": "closed", "lamp_on": True})
        _, b_mint = craft_view.handle_v05_home_craft_action(
            inst_root,
            {"action": "mint_shortwave_callsign", "operation_key": "op_w53_sw_mint"},
            has_subject_capability=False,
            now_iso=_iso(d4, "21:30"),
        )
        cs = b_mint["action_receipt"]["callsign"]
        c_tune, b_tune = craft_view.handle_v05_home_craft_action(
            inst_root,
            {"action": "tune_shortwave_callsign", "callsign": cs, "operation_key": "op_w53_sw_tune"},
            has_subject_capability=True,
            now_iso=_iso(d4, "21:31"),
        )
        self.assertEqual(c_tune, 200, b_tune)
        moa_night = b_tune["micro_optics_and_acoustics"]
        self.assertEqual(moa_night["reflection_mode"], "warm_amber_indoor_reflection")
        self.assertGreater(moa_night["indoor_lux"], moa_night["outdoor_lux"])
        self.assertTrue(moa_night["window_glass_reflection"]["exterior_rain_streak_overlay"])
        self.assertTrue(moa_night["rainy_night_sea_buoy_active"])
        self.assertTrue(moa_night["cat_eye_glow"])
        self.assertGreater(moa_night["paper_cone_warmth"], 0.8)

        # M27 post-23:00 convenience beacon
        cs_2330 = wdr.location_availability("convenience_store", _dt(d4, "23:30"), environment={})
        self.assertEqual(cs_2330["status"], "CLOSED")
        self.assertTrue(cs_2330["late_night_beacon_active"])
        _, b_m27 = town_view.read_v05_living_town_view(inst_root, now_iso=_iso(d4, "23:30"))
        self.assertTrue(b_m27["town_moments"]["late_night_beacon_active"])

        # Clear weather before Day 5
        v04_nb.apply_v04_neighborhood_command(
            inst_root,
            {"action": "set_local_weather", "weather": "clear", "operation_key": "w53-d5-clear"},
            actor_side="subject",
            now_iso=_iso(d5, "07:30"),
        )

        # =====================================================================
        # Day 5: 36B-4 STOP, 36B-7 P19 npc_present, Ch.63 Workbench, Ch.131 P03,
        #        Ch.42 MH14/MH16, Ch.133 Snippet, Ch.62 Proximity & Live PhoneHTTPServer
        # =====================================================================
        # 5a. Pre-LLM 36B-4 STOP halts ACTIVE permit BEFORE render_lived_companion_context injects intimate lines
        pid_stop = _open_active_intimacy_permit(inst_root, now_iso=_iso(d5, "09:00"), op_tag="d5stop")
        cfg_d5 = {"day_root": str(inst_root), "memory": False, "phone": {"enabled": False, "private_artifacts": True}}
        _orig_render_d5 = ctx_bridge.render_lived_companion_context

        def _render_d5_pinned(home: Any, cfg_in: Any, incoming: str = "", **kw: Any) -> str:
            if not kw.get("now_iso"):
                kw["now_iso"] = _iso(d5, "09:01")
            return _orig_render_d5(home, cfg_in, incoming, **kw)

        with (
            mock.patch.object(hermes_plugin, "configuration", return_value=(inst_root, cfg_d5)),
            mock.patch.object(ctx_bridge, "render_lived_companion_context", side_effect=_render_d5_pinned),
        ):
            eng = hermes_plugin.ChiyoContextEngine()
            eng._authorized = True
            eng._memory_configured = False
            eng._session_id = "sess-w53-d5"
            eng._platform = "cli"
            eng._service = None

            wl_msgs = eng.select_context(
                [{"role": "user", "content": "不要停，抱紧一点"}],
                incoming_message={"role": "user", "content": "不要停，抱紧一点"},
            )
            self.assertIsNotNone(wl_msgs)
            self.assertIn("双向许可激活", wl_msgs[0]["content"])

            stopped_msgs = eng.select_context(
                [{"role": "user", "content": "停下，今天先不继续了"}],
                incoming_message={"role": "user", "content": "停下，今天先不继续了"},
            )
            self.assertIsNotNone(stopped_msgs)
            self.assertNotIn("双向许可激活", stopped_msgs[0]["content"])
            self.assertIn("日常非露骨边界", stopped_msgs[0]["content"])
            ai_after_stop = json.loads((inst_root / "phone" / "adult_intimacy.json").read_text(encoding="utf-8"))
            self.assertEqual(ai_after_stop["permits"]["records"][pid_stop]["state"], "STOPPED")
            self.assertEqual(ai_after_stop["permits"]["records"][pid_stop]["end_reason"], "pre_llm_partner_stop")

        # 5b. 36B-7 P19 npc_present suppresses v08_composable_body & adult_intimacy
        pid_p19 = _open_active_intimacy_permit(inst_root, now_iso=_iso(d5, "09:05"), op_tag="d5p19")
        comp_body.configure_body_pack(
            inst_root,
            {
                "pack_id": "menstrual_cycle",
                "enabled": True,
                "anchor_iso": _iso(d5, "06:00"),
                "discomfort_profile": "mild_cramps",
                "operation_key": "op_w53_mc",
            },
            actor_side="subject",
            now_iso=_iso(d5, "09:06"),
        )
        comp_body.configure_body_pack(
            inst_root,
            {"pack_id": "nocturnal_emission", "enabled": True, "probability_permille": 500, "operation_key": "op_w53_ne"},
            actor_side="subject",
            now_iso=_iso(d5, "09:07"),
        )
        for s_idx in range(25):
            sid = f"w53_sleep_{s_idx}"
            comp_body.bind_sleep_activity(
                inst_root,
                {
                    "sleep_activity_id": sid,
                    "started_at_iso": _iso(d5, "01:00"),
                    "planned_wake_iso": _iso(d5, "07:00"),
                    "operation_key": f"op_w53_bind_{s_idx}",
                },
                actor_side="subject",
                now_iso=_iso(d5, "07:00"),
            )
            w_rec = comp_body.settle_sleep_wake(
                inst_root,
                {"sleep_activity_id": sid, "woke_at_iso": _iso(d5, "07:05"), "operation_key": f"op_w53_wake_{s_idx}"},
                actor_side="subject",
                now_iso=_iso(d5, "07:05"),
            )
            if w_rec.get("pending_garment_care"):
                break
        self.assertTrue(
            comp_body.read_composable_body_zero_write(
                inst_root, has_subject_capability=True, now_iso=_iso(d5, "09:08")
            )["nocturnal_emission"]["pending_garment_care"]
        )
        bd_alone = ctx_bridge.measure_context_budget_breakdown(inst_root, cfg=cfg_d5, now_iso=_iso(d5, "09:08"))
        self.assertIn("36B成年亲密边界", bd_alone["rendered_text"])
        self.assertIn("身体照料", bd_alone["rendered_text"])

        town_path = inst_root / "world" / "v05_living_town.json"
        town_saved = json.loads(town_path.read_text(encoding="utf-8"))
        town_with_npc = dict(town_saved)
        town_with_npc["active_npc_encounter"] = {
            "npc_id": "shopkeeper_lin",
            "npc_name": "林店主",
            "status": "active",
            "active": True,
        }
        _write_json_lf(town_path, town_with_npc)
        before_p19 = _snapshot_tree(inst_root)
        bd_npc = ctx_bridge.measure_context_budget_breakdown(inst_root, cfg=cfg_d5, now_iso=_iso(d5, "09:09"))
        self.assertEqual(_snapshot_tree(inst_root), before_p19)
        self.assertNotIn("36B成年亲密边界", bd_npc["rendered_text"])
        self.assertNotIn("身体照料", bd_npc["rendered_text"])
        self.assertEqual(bd_npc["per_section_chars"].get("v08_body_line", 0), 0)
        self.assertEqual(bd_npc["per_section_chars"].get("intimacy_line", 0), 0)

        # Clear NPC encounter and stop permit cleanly before workbench/sleep checks
        _write_json_lf(town_path, town_saved)
        ai_view.apply_adult_intimacy_action(
            inst_root,
            {"action": "stop_scene", "permit_id": pid_p19, "by": "partner", "reason": "end_check"},
            now=_iso(d5, "09:10"),
            subject_view=False,
        )

        # 5c. Ch.63 workbench enter/exit bookmark & SENSITIVE_WORKSPACE_PATH_OR_SECRET_FORBIDDEN
        res_wb_in = ctx_bridge.mutate_runtime_session_bridge(
            inst_root,
            action="enter_workbench",
            book_title="《海风植物图谱》",
            book_page=19,
            now_iso=_iso(d5, "11:00"),
        )
        self.assertTrue(res_wb_in["workbench_mode"])
        self.assertEqual(res_wb_in["parked_bookmark"], ("《海风植物图谱》", 19))
        self.assertEqual(ctx_bridge.infer_active_scene_zero_write(inst_root), "workbench_collab")
        with self.assertRaisesRegex(ValueError, "SENSITIVE_WORKSPACE_PATH_OR_SECRET_FORBIDDEN"):
            ctx_bridge.mutate_runtime_session_bridge(
                inst_root,
                action="exit_workbench",
                clean_summary_cn=r"检查了 C:\secret\token",
                now_iso=_iso(d5, "11:05"),
            )
        res_wb_out = ctx_bridge.mutate_runtime_session_bridge(
            inst_root,
            action="exit_workbench",
            clean_summary_cn="核对了模块接口清单与单测",
            now_iso=_iso(d5, "11:10"),
        )
        self.assertFalse(res_wb_out["workbench_mode"])
        self.assertEqual(res_wb_out["result"]["resumed_bookmark"], ("《海风植物图谱》", 19))

        # 5d. Ch.131 P03 incubation cue auto-unlock + anti-duplicate epiphany
        ad_engine.apply_agency_depth_mutation(
            inst_root,
            {
                "action": "manage_open_incubation",
                "inc_op": "open",
                "topic": "为什么雨后书店窗台的薄荷总长得慢",
                "note_cn": "观察日照与排水",
                "shared": True,
                "operation_key": "op_w53_inc_open",
            },
            actor_side="subject",
            now_iso=_iso(d5, "12:00"),
        )
        inc_res1 = ad_engine.match_and_unlock_incubations_from_cues(
            inst_root,
            evidence_ref="turn:w53_1",
            cue_texts=["路过旧书店时听说薄荷怕积水，窗台光照也要够"],
            now_iso=_iso(d5, "12:10"),
        )
        self.assertEqual(len(inc_res1["unlocked_ids"]), 1)
        self.assertEqual(inc_res1["llm_calls"], 0)
        inc_snap = _snapshot_tree(inst_root)
        inc_dup = ad_engine.match_and_unlock_incubations_from_cues(
            inst_root,
            evidence_ref="turn:w53_2",
            cue_texts=["路过旧书店时听说薄荷怕积水，窗台光照也要够"],
            now_iso=_iso(d5, "12:12"),
        )
        self.assertEqual(inc_dup["unlocked_ids"], [])
        self.assertEqual(_snapshot_tree(inst_root), inc_snap)

        # 5e. Ch.42 MH14_THOUGHT_OF_HIM_NEVER_OUTBOUND & MH16_MISSING_PRESSURE_FORBIDDEN
        mh14 = outreach_prod.evaluate_and_enqueue_lived_outreach(
            inst_root,
            trigger_kind="matured_missing_note",
            context_facts={"note_id": "m_mh14", "kind": "THOUGHT_OF_HIM", "summary": "傍晚吹风想起来"},
            now_iso=_iso(d5, "13:00"),
        )
        self.assertFalse(mh14["enqueued"])
        self.assertEqual(mh14["reason_code"], "MH14_THOUGHT_OF_HIM_NEVER_OUTBOUND")

        mh16 = outreach_prod.evaluate_and_enqueue_lived_outreach(
            inst_root,
            trigger_kind="matured_missing_note",
            context_facts={"note_id": "m_mh16", "kind": "FOUND", "summary": "你都走了几天了"},
            now_iso=_iso(d5, "13:01"),
        )
        self.assertFalse(mh16["enqueued"])
        self.assertEqual(mh16["reason_code"], "MH16_MISSING_PRESSURE_FORBIDDEN")

        # 5f. Ch.133 [原版:... | 试看:...] snippet compare
        elastic_play.apply_elastic_play_mutation(
            inst_root,
            {
                "action": "propose_or_respond_experiment",
                "exp_op": "propose",
                "title": "明信片开头",
                "original_snippet": "今天风大，海面发白",
                "candidate_snippet": "潮声盖过街口风铃",
                "operation_key": "op_w53_ch133",
            },
            actor_side="subject",
            now_iso=_iso(d5, "14:00"),
        )
        bd_ch133 = ctx_bridge.measure_context_budget_breakdown(inst_root, cfg=cfg_d5, now_iso=_iso(d5, "14:05"))
        self.assertIn("[原版:今天风大，海面发白 | 试看:潮声盖过街口风铃]", bd_ch133["rendered_text"])

        # 5g. Live PhoneHTTPServer GET/POST /api/phone/world/stroll + unblocked surfaces + Ch.62 REMOTE_PHONE_MESSAGE
        inst_doc = phone_service.load_instance(inst_root)
        svc = phone_service.PhoneService(inst_doc, environment={}, clock=lambda: _iso(d5, "15:30"))
        csrf = "w53-csrf-token"
        srv = phone_server.PhoneHTTPServer(("127.0.0.1", 0), service=svc, csrf_token=csrf)
        port = int(srv.server_address[1])
        base_url = f"http://127.0.0.1:{port}"
        _, cap_obj = phone_capability.issue(inst_root, subject=inst_doc["subject"], endpoint=base_url)
        srv.set_capability(cap_obj)
        srv_thread = threading.Thread(target=srv.serve_forever, daemon=True)
        srv_thread.start()

        hermes_prof = self.tmp / "w53_hermes_profile"
        (hermes_prof / "chiyo").mkdir(parents=True, exist_ok=True)
        (hermes_prof / "chiyo" / "config.json").write_text(
            json.dumps(
                {
                    "cli_owner": True,
                    "local_owner_uid": os.getuid(),
                    "memory": False,
                    "memory_tool_policy": "restricted",
                    "gateway_bindings": {
                        "weixin": ["dm:owner"],
                        "telegram": ["dm:owner"],
                        "qqbot": ["dm:owner"],
                        "api_server": ["dm:local-owner"],
                        "desktop": ["dm:local-owner"],
                    },
                    "phone": {
                        "enabled": True,
                        "base_url": base_url,
                        "profile_home": str(inst_root),
                        "write_enabled": True,
                        "private_artifacts": True,
                    },
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

        def _http(method: str, path: str, body: Optional[dict[str, Any]] = None, *, use_csrf: bool = False) -> tuple[int, dict[str, Any]]:
            raw = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
            req = urllib.request.Request(base_url + path, data=raw, method=method)
            req.add_header("Accept", "application/json")
            if use_csrf:
                req.add_header("X-CSRF-Token", csrf)
            if raw is not None:
                req.add_header("Content-Type", "application/json")
            try:
                with urllib.request.urlopen(req, timeout=15) as resp:
                    return int(resp.status), json.loads(resp.read().decode("utf-8"))
            except urllib.error.HTTPError as exc:
                return int(exc.code), json.loads(exc.read().decode("utf-8"))

        def _call_tool(action_name: str, *, extra_kw: Optional[dict[str, Any]] = None, **params: Any) -> dict[str, Any]:
            kw = {"hermes_home": str(hermes_prof)}
            if extra_kw:
                kw.update(extra_kw)
            return json.loads(phone_tool.phone_handler({"action": action_name, **params}, **kw))

        try:
            # GET/POST /api/phone/world/stroll
            c_g0, d_g0 = _http("GET", "/api/phone/world/stroll")
            self.assertEqual(c_g0, 200)
            self.assertEqual(d_g0["perspective"], "partner")
            self.assertIsNone(d_g0["active"])

            r_loop = _call_tool(
                "phone_life_update",
                target_surface="v04_neighborhood",
                payload={"action": "start_loop_stroll", "center_location_id": "home", "duration_minutes": 10},
            )
            self.assertTrue(r_loop["ok"], r_loop)
            self.assertEqual(r_loop["result"]["active"]["mode"], "LOOP_STROLL")

            c_solo_http, d_solo_http = _http(
                "POST",
                "/api/phone/world/stroll",
                {"action": "tick_companionship_stroll", "partner_window_closed": True},
                use_csrf=True,
            )
            self.assertEqual(c_solo_http, 200, d_solo_http)
            self.assertEqual(d_solo_http["action_receipt"]["status"], "completed_solo_return")

            # Unblocked actions on v05_home_craft, v05_living_town, v08_living_traces
            r_hc = _call_tool(
                "phone_life_update",
                target_surface="v04_elastic_play",
                payload={
                    "action": "export_pocket_tape",
                    "title_cn": "夏末窗雨磁带",
                    "rain_density": 0.5,
                    "hearth_crackle": 0.2,
                    "distant_train_per_hour": 1,
                    "base_freq_hz": 210.0,
                    "master_gain": 0.2,
                    "window_open_muffle_factor": 0.65,
                },
            )
            self.assertTrue(r_hc["ok"], r_hc)

            r_lt = _call_tool(
                "phone_life_update",
                target_surface="v04_neighborhood",
                payload={"action": "stamp_station_postmark", "spot_id": "river_pier", "press_strength": "steady"},
            )
            self.assertTrue(r_lt["ok"], r_lt)

            r_tr = _call_tool(
                "phone_life_update",
                target_surface="v08_living_traces",
                payload={"action": "pin_corkboard_card", "card_id": "card_w53_01"},
            )
            self.assertTrue(r_tr["ok"], r_tr)

            # Ch.62 REMOTE_PHONE_MESSAGE proximity guard
            r_rem_pick = _call_tool(
                "world_action",
                extra_kw={"platform": "weixin", "conversation_key": "dm:owner"},
                world_action="PICK_UP",
                params={"object_id": "mug_1", "slot_id": "left_hand"},
            )
            self.assertFalse(r_rem_pick["ok"])
            self.assertEqual(r_rem_pick["reason_code"], "REQUIRES_IN_ROOM_PRESENCE")

            r_rem_cop = _call_tool(
                "phone_life_update",
                extra_kw={"platform": "telegram", "conversation_key": "dm:owner"},
                target_surface="stance_containment",
                payload={"action": "propose_copresence", "target_mode": "side_by_side"},
            )
            self.assertFalse(r_rem_cop["ok"])
            self.assertEqual(r_rem_cop["reason_code"], "REQUIRES_IN_ROOM_PRESENCE")

            r_rem_read = _call_tool(
                "world_stroll",
                extra_kw={"platform": "weixin", "conversation_key": "dm:owner"},
            )
            self.assertTrue(r_rem_read["ok"], r_rem_read)

            r_rem_note = _call_tool(
                "phone_life_update",
                extra_kw={"platform": "weixin", "conversation_key": "dm:owner"},
                target_surface="emotional_tension",
                payload={
                    "action": "add_missing_note",
                    "source_ref": "note_w53_remote",
                    "source_domain": "life",
                    "kind": "FOUND",
                    "summary": "傍晚看见海堤灯塔亮灯",
                },
            )
            self.assertTrue(r_rem_note["ok"], r_rem_note)
        finally:
            srv.shutdown()
            srv.server_close()
            srv_thread.join(timeout=3)

        # =====================================================================
        # Day 6-7: Sleep/Wake Onset, M36 Sleep Suppression, Ch.102/109, Ring 3 Unlock,
        #          cmd_status antipuppet_sixth_dim & Forget Barrier fail_closed
        # =====================================================================
        routine.apply_daily_living_action(
            inst_root,
            {"action": "update_sleep_rhythm", "wake_hm": "07:30", "sleep_hm": "22:00", "weekend_wake_hm": "08:30"},
            actor_side="subject",
            now_iso=_iso(d6, "19:00"),
        )
        t_d6_awake = routine.tick_daily_living_routine(inst_root, now_iso=_iso(d6, "20:30"))
        self.assertIsNotNone(t_d6_awake)
        assert t_d6_awake is not None
        self.assertNotEqual(t_d6_awake["primitive"], "sleeping")

        # M36 distant sea fireworks active when awake on Aug 25 evening
        _, b_fw_awake = town_view.read_v05_living_town_view(inst_root, now_iso=_iso(d6, "20:30"))
        fw_awake = b_fw_awake["town_moments"]["distant_sea_fireworks"]
        self.assertTrue(fw_awake["active"])
        self.assertTrue(fw_awake["audible"])
        self.assertFalse(fw_awake["suppressed_by_deep_sleep"])

        # Sleep onset at 22:15 -> auto_bind_world_sleep_if_enabled + M36 suppressed during deep sleep
        t_d6_sleep = routine.tick_daily_living_routine(inst_root, now_iso=_iso(d6, "22:15"))
        self.assertIsNotNone(t_d6_sleep)
        assert t_d6_sleep is not None
        self.assertEqual(t_d6_sleep["primitive"], "sleeping")
        self.assertEqual(t_d6_sleep["llm_calls"], 0)
        self.assertTrue(any(e.startswith("sleep_body_bind:") for e in t_d6_sleep["settled_events"]), t_d6_sleep["settled_events"])

        _, b_fw_sleep = town_view.read_v05_living_town_view(
            inst_root, now_iso=_iso(d6, "22:15"), sleeping=(t_d6_sleep["primitive"] == "sleeping")
        )
        fw_sleep = b_fw_sleep["town_moments"]["distant_sea_fireworks"]
        self.assertFalse(fw_sleep["active"])
        self.assertFalse(fw_sleep["audible"])
        self.assertFalse(fw_sleep["heard"])
        self.assertTrue(fw_sleep["suppressed_by_deep_sleep"])

        # Day 7 wake onset -> complete_sleep & settle_sleep_wake
        t_d7_wake = routine.tick_daily_living_routine(inst_root, now_iso=_iso(d7, "07:35"))
        self.assertIsNotNone(t_d7_wake)
        assert t_d7_wake is not None
        self.assertNotEqual(t_d7_wake["primitive"], "sleeping")
        self.assertEqual(t_d7_wake["llm_calls"], 0)
        self.assertTrue(any(e.startswith("wake_emotional_tension:") for e in t_d7_wake["settled_events"]))
        self.assertTrue(any(e.startswith("wake_body_settle:") for e in t_d7_wake["settled_events"]))
        et_after_wake = json.loads((inst_root / "phone" / "emotional_tension.json").read_text(encoding="utf-8"))
        self.assertEqual(et_after_wake["context"]["last_woke_at"], _iso(d7, "07:35"))

        # Ch.102 turn_only morning dream without lived_memory_sink pollution
        mem_before_drm = (inst_root / "memory" / "v02_recall_projection_state.json").read_text(encoding="utf-8")
        hit_seed = _find_dream_hit_seed()
        drm_res = dreams.settle_morning_dream_pulse(
            inst_root,
            recent_echoes=["街角旧书店", "雨天檐下"],
            force_roll_seed=hit_seed,
            now_iso=_iso(d7, "08:05"),
            actor_side="subject",
        )
        self.assertTrue(drm_res["dream_occurred"])
        self.assertEqual(drm_res["retention_scope"], "turn_only")
        self.assertNotIn("memory_sink", drm_res)
        self.assertEqual((inst_root / "memory" / "v02_recall_projection_state.json").read_text(encoding="utf-8"), mem_before_drm)

        # Ch.109 rain-delayed foreshadow
        dreams.tuck_rain_foreshadow(
            inst_root,
            clue_cn="雨天撑伞时才会看见夹在伞骨里的旧车票",
            item_hint_cn="伞骨夹缝",
            now_iso=_iso(d7, "09:00"),
        )
        clear_fsh = dreams.unlock_rain_foreshadow_if_raining(inst_root, weather="clear", now_iso=_iso(d7, "10:00"))
        self.assertFalse(clear_fsh["unlocked"])
        self.assertTrue(clear_fsh["spoil_shield"])
        rain_fsh = dreams.unlock_rain_foreshadow_if_raining(inst_root, weather="rain", now_iso=_iso(d7, "15:00"))
        self.assertTrue(rain_fsh["unlocked"])
        self.assertFalse(rain_fsh["spoil_shield"])
        self.assertIn("旧车票", rain_fsh["newly_revealed"][0]["clue_cn"])

        # Day 7 Ring 3 unlock (7 full days elapsed at d8 morning heartbeat tick)
        tick_ring3 = nyairo_day.run_v03_background_clock_tick(inst_root, now_iso=_iso(d8, "07:35"))
        self.assertEqual(tick_ring3["llm_calls"], 0)
        self.assertIn("world_ring_unlocks", tick_ring3["slices_ticked"])
        self.assertIn("far_lookout", tick_ring3["world_ring_unlocks_receipt"]["newly_unlocked"])
        self.assertTrue(wg_gen.read_ring_unlock_state_zero_write(inst_root)["places"]["far_lookout"]["unlocked"])

        # cmd_status --json antipuppet_sixth_dim (readonly, model_called=False)
        before_status = _snapshot_tree(inst_root)
        status_args = parser.parse_args(["status", "--root", str(inst_root), "--verbose", "--json"])
        status_buf = io.StringIO()
        with redirect_stdout(status_buf):
            rc_st = nyairo_day.cmd_status(status_args)
        self.assertEqual(rc_st, nyairo_day.EXIT_OK)
        status_doc = json.loads(status_buf.getvalue())
        self.assertFalse(status_doc["model_called"])
        sixth = status_doc["antipuppet_sixth_dim"]
        self.assertEqual(sixth["dimension"], "spatial_and_mode_integrity")
        self.assertIn(sixth["risk"], ("LOW", "MEDIUM", "HIGH"))
        self.assertIn("violations", sixth)
        self.assertEqual(_snapshot_tree(inst_root), before_status)

        # Corrupt Forget Barrier enforces fail_closed across town/craft/context/phone views with zero writes
        rlf_path = inst_root.joinpath(*rlf_mod.STATE_REL_PATH)
        rlf_path.parent.mkdir(parents=True, exist_ok=True)
        rlf_path.write_text("{corrupt-forget-barrier", encoding="utf-8", newline="\n")
        before_fc = _snapshot_tree(inst_root)

        c_town_fc, b_town_fc = town_view.read_v05_living_town_view(inst_root, now_iso=_iso(d6, "20:30"))
        self.assertEqual(c_town_fc, 200)
        self.assertTrue(b_town_fc["barrier_fail_closed"])
        self.assertTrue(b_town_fc["town_moments"]["barrier_fail_closed"])
        self.assertFalse(b_town_fc["town_moments"]["distant_sea_fireworks"]["active"])
        c_town_mut, _ = town_view.handle_v05_living_town_action(
            inst_root, {"action": "use_town_footbath", "duration_minutes": 10}, has_subject_capability=True, now_iso=_iso(d7, "20:30")
        )
        self.assertEqual(c_town_mut, 409)

        c_craft_fc, b_craft_fc = craft_view.read_v05_home_craft_view(inst_root, now_iso=_iso(d7, "20:30"))
        self.assertEqual(c_craft_fc, 200)
        self.assertTrue(b_craft_fc["barrier_fail_closed"])
        self.assertTrue(b_craft_fc["room_moments"]["fail_closed"])
        self.assertEqual(b_craft_fc["half_frame_roll"]["frames"], [])
        c_craft_mut, _ = craft_view.handle_v05_home_craft_action(
            inst_root, {"action": "snap_half_frame_exposure", "scene_cn": "被拦下的快门"}, has_subject_capability=True, now_iso=_iso(d7, "20:30")
        )
        self.assertEqual(c_craft_mut, 423)

        bd_fc = ctx_bridge.measure_context_budget_breakdown(inst_root, cfg=cfg_d5, now_iso=_iso(d7, "20:30"))
        self.assertNotIn("潮声盖过街口风铃", bd_fc["rendered_text"])
        self.assertNotIn("双向许可激活", bd_fc["rendered_text"])
        self.assertNotIn("海盐杏仁酥", bd_fc["rendered_text"])
        self.assertNotIn("身体照料", bd_fc["rendered_text"])
        self.assertIn("日常非露骨边界", bd_fc["rendered_text"])

        c_tr_fc, b_tr_fc = traces_view.read_v08_living_traces_view(
            inst_root, has_subject_capability=True, now_iso=_iso(d7, "20:30")
        )
        self.assertEqual(c_tr_fc, 200)
        self.assertTrue(b_tr_fc["forget_barrier_fail_closed"])
        self.assertEqual(b_tr_fc["corkboard_wall"]["pinned_cards"], [])
        c_tr_mut, b_tr_mut = traces_view.mutate_v08_living_traces_view(
            inst_root, {"action": "pin_corkboard_card", "card_id": "card_fc"}, actor_side="subject", now_iso=_iso(d7, "20:30")
        )
        self.assertEqual(c_tr_mut, 503)
        self.assertEqual(b_tr_mut["reason_code"], "FORGET_BARRIER_FAIL_CLOSED")

        c_st_fc, b_st_fc = svc.world_stroll(subject_view=False)
        self.assertEqual(c_st_fc, 200)
        self.assertTrue(b_st_fc["fail_closed"])
        self.assertTrue(b_st_fc["forget_barrier_fail_closed"])
        c_st_mut, b_st_mut = svc.world_stroll_action(payload={"action": "start_loop_stroll"}, subject_view=True)
        self.assertEqual(c_st_mut, 503)
        self.assertEqual(b_st_mut["reason_code"], "FORGET_BARRIER_FAIL_CLOSED")

        self.assertEqual(_snapshot_tree(inst_root), before_fc)

    def test_03_capstone_file_hygiene(self) -> None:
        raw = Path(__file__).resolve().read_bytes()
        self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), "UTF-8 BOM detected")
        self.assertNotIn(b"\r", raw, "CR byte detected")
        text = raw.decode("utf-8")
        emojis = [ch for ch in text if unicodedata.category(ch) == "So"]
        self.assertEqual(emojis, [], f"unicode.So characters detected: {emojis[:5]!r}")
        for tok in FORBIDDEN_PRONOUN_OR_NAME_TOKENS:
            self.assertNotIn(tok, text, f"Forbidden token {tok!r} detected")
        for cjk_tok in FORBIDDEN_CJK_NON_VEG:
            self.assertNotIn(cjk_tok, text, f"Forbidden CJK non-veg token {cjk_tok!r} detected")
        en_words = set(re.findall(r"[a-z0-9_]+", text.lower()))
        for en_tok in (
            "\u006d\u0065\u0061\u0074",
            "\u0070\u006f\u0072\u006b",
            "\u0062\u0065\u0065\u0066",
            "\u0063\u0068\u0069\u0063\u006b\u0065\u006e",
            "\u0066\u0069\u0073\u0068",
            "\u0073\u0068\u0072\u0069\u006d\u0070",
            "\u0063\u0072\u0061\u0062",
            "\u0073\u0065\u0061\u0066\u006f\u006f\u0064",
        ):
            self.assertNotIn(en_tok, en_words, f"Forbidden EN token {en_tok!r} detected")


if __name__ == "__main__":
    unittest.main(verbosity=2)
