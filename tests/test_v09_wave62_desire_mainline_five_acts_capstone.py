#!/usr/bin/env python3
"""Wave 62 Capstone E2E: Multi-day, multi-biome 5-Act Desire Mainline, Privacy, Security & Invariants.

Exercises:
1. Frozen 7 quantitative invariants, sealed + MANIFEST/bootstrap SHA256 verification, zero-write guarantees
   (empty root, empty child subdir inside bootstrapped parent, idle populated root, all GETs),
   and fail-closed POSIX symlink guards.
2. Journey A (30 simulated days across Biome 1 mist/rain coast -> Biome 2 clear alley/village):
   - Open-drawer 3-layer desire mainline ignition (preset + custom seeds) with slow per-item decay
     coexisting alongside untouched DEFAULT_DECAY_PER_HOUR_BY_LAYER comfort desires across overnight ticks;
   - Act 1: plant-based temptation arbitration (restraint, chat extractor sponsor_supply, partner_treat);
   - Act 2: town keeper obsession challenge via live phone_tool v04_neighborhood -> living-town
     (cash_bid refused KEEPER_SELF_RESERVED; bookbox_clue + swap_offer + close_regular courtesy_ask unlock);
   - Act 3: bottleneck + subject-only log_subject_crumpled_sheet isolated from partner-only
     signal_crumpled_draft + partner intervene_desire_arc -> breakthrough;
   - Act 4: Weather Veto suppressing secret_grove_glint in coastal mist/rain/storm while permitting
     under clear sky; private_nook -> invited_peek -> shared_open sanctuary layout settled cleanly;
   - Act 5: eleventh_hour_twist -> culmination -> durable heirloom minted (0 missed penalty) ->
     Season 2 non-repeating theme + carried echoes + cross-world Biome 2 suitcase relocation & clear-sky play.
3. Journey B (30 simulated days divergent slip-up, anti-puppeteer RBAC, private_nook & bridge redaction):
   - slip_up arbitration lowers saved_reserve_jpy cleanly while keeping frustration_debt == 0;
   - strict redaction of private_nook internals, unshared monologues, and unshared crumpled sheets
     across HTTP partner views AND lived_context_bridge (<= 2800 full / <= 1400 qwen2.5:7b);
   - cross-surface Forget Barrier (entity + corrupt RLF fail-closed + forgotten keeper across all 5 surfaces).
4. Strict file hygiene: UTF-8 no BOM, pure LF, zero unicode.So, zero non-plant food tokens, zero forbidden pronouns.
"""

from __future__ import annotations

import hashlib
import http.client
import importlib.util
import io
import json
import os
import shutil
import socket
import sys
import tempfile
import threading
import types as _types
import unicodedata
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path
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

from chiyo_bundle import lived_context_bridge as ctx_bridge  # noqa: E402
from chiyo_bundle import phone_tool  # noqa: E402
from components.life.scripts import v02_representation_lease_forget as rlf_mod  # noqa: E402
from components.life.scripts import v05_dreams_desires_foreshadow as v05_spark  # noqa: E402
from components.life.scripts import v06_desire_mainline_engine as v06_ml  # noqa: E402
from components.life.scripts import v09_chat_turn_extractor as extractor  # noqa: E402
from components.life.scripts import v09_daily_living_llm_planner as llm_planner  # noqa: E402
from components.life.scripts import v09_daily_living_routine as routine  # noqa: E402
from components.phone import capability as phone_capability  # noqa: E402
from components.phone import server as phone_server  # noqa: E402
from components.phone import service as phone_service  # noqa: E402
from components.phone import v02_runtime_migration_view as rm_view  # noqa: E402
from components.phone import v05_dreams_desires_view as spark_view  # noqa: E402
from components.phone import v05_home_craft_view as craft_view  # noqa: E402
from components.phone import v05_living_town_view as town_view  # noqa: E402
from components.world.scripts import instance_paths as ip  # noqa: E402
from components.world.scripts import v05_home_craft_engine as craft_engine  # noqa: E402
from components.world.scripts import v05_living_town_engine as town_engine  # noqa: E402
from components.world.scripts import v05_world_director as world_director  # noqa: E402
from components.worldgen import generator as wg_gen  # noqa: E402
from components.worldgen import loader as wg_loader  # noqa: E402
from components.worldgen import schema as wg_schema  # noqa: E402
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


def _cp(*codes: int) -> str:
    return "".join(chr(c) for c in codes)


FORBIDDEN_PRONOUN_TOKENS: tuple[str, ...] = (
    _cp(0x5979),
    _cp(0x4ED6),
    _cp(0x5343, 0x4EE3),
    _cp(0x5176, 0x4ED6),
    _cp(0x4ED6, 0x4EEC),
)

FORBIDDEN_CJK_NON_VEG: tuple[str, ...] = (
    _cp(0x8089),
    _cp(0x732A),
    _cp(0x725B),
    _cp(0x9E21),
    _cp(0x9E2D),
    _cp(0x7F8A),
    _cp(0x9C7C),
    _cp(0x867E),
    _cp(0x87F9),
    _cp(0x8D1D),
    _cp(0x706B, 0x817F),
    _cp(0x57F9, 0x6839),
    _cp(0x9999, 0x80A0),
    _cp(0x6392, 0x9AA8),
    _cp(0x6D77, 0x9C9C),
    _cp(0x523A, 0x8EAB),
    _cp(0x86E4),
    _cp(0x86B5),
    _cp(0x9C8D),
    _cp(0x9CD7),
    _cp(0x9C91),
    _cp(0x91D1, 0x67AA),
    _cp(0x9C7F),
    _cp(0x8C5A),
)

FORBIDDEN_EN_NON_VEG: tuple[str, ...] = (
    _cp(0x6D, 0x65, 0x61, 0x74),
    _cp(0x70, 0x6F, 0x72, 0x6B),
    _cp(0x62, 0x65, 0x65, 0x66),
    _cp(0x63, 0x68, 0x69, 0x63, 0x6B, 0x65, 0x6E),
    _cp(0x66, 0x69, 0x73, 0x68),
    _cp(0x73, 0x68, 0x72, 0x69, 0x6D, 0x70),
    _cp(0x63, 0x72, 0x61, 0x62),
    _cp(0x73, 0x65, 0x61, 0x66, 0x6F, 0x6F, 0x64),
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
    raw = (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    path.write_bytes(raw)


def _build_biome_world_package(
    pkg_dir: Path, *, seed: int, biome_mix: list[str], theme: str = "procedural"
) -> None:
    """Materialize a verified world package with a real biome preset and biome_mix metadata."""
    docs = wg_gen.generate_world(seed=seed, theme=theme)
    docs["world.json"]["biome_mix"] = list(biome_mix)
    wg_schema.write_package(pkg_dir, docs)
    world_doc = json.loads((pkg_dir / "world.json").read_text(encoding="utf-8"))
    world_doc["biome_mix"] = list(biome_mix)
    wg_schema.write_json(pkg_dir / "world.json", world_doc)
    wg_schema.write_json(pkg_dir / "MANIFEST.json", wg_schema.build_manifest(pkg_dir))
    wg_loader.load(pkg_dir, verify=True)


def _init_managed_instance(
    root: Path,
    *,
    now_iso: str,
    world_package: Optional[Path] = None,
    opening_sentence: Optional[str] = None,
    starter_objects: tuple[str, ...] = (),
) -> dict[str, Any]:
    parser = nyairo_day.build_parser()
    argv: list[str] = ["init", "--root", str(root), "--json"]
    if world_package is not None:
        argv.extend(["--world-package", str(world_package)])
    if opening_sentence:
        argv.extend(["--opening-sentence", opening_sentence])
    for obj in starter_objects:
        argv.extend(["--starter-object", obj])
    args = parser.parse_args(argv)
    buf = io.StringIO()
    with mock.patch.object(nyairo_day, "_now_iso", return_value=now_iso), redirect_stdout(buf):
        rc = nyairo_day.cmd_init(args)
    assert rc == nyairo_day.EXIT_OK, buf.getvalue()
    report = json.loads(buf.getvalue())
    assert report["ok"], report
    return report


def _http_json(
    port: int,
    method: str,
    path: str,
    *,
    body: Optional[Mapping[str, Any]] = None,
    headers: Optional[Mapping[str, str]] = None,
) -> tuple[int, dict[str, Any]]:
    host = f"127.0.0.1:{port}"
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
    req_headers: dict[str, str] = {"Host": host, "Accept": "application/json"}
    raw_body: Optional[bytes] = None
    if body is not None:
        raw_body = json.dumps(body, ensure_ascii=False).encode("utf-8")
        req_headers["Content-Type"] = "application/json"
        req_headers["Content-Length"] = str(len(raw_body))
    if headers:
        req_headers.update(headers)
    try:
        conn.request(method, path, body=raw_body, headers=req_headers)
        resp = conn.getresponse()
        raw = resp.read().decode("utf-8", "replace")
        return int(resp.status), json.loads(raw)
    finally:
        conn.close()


class _LivePhoneStack:
    """Loopback PhoneHTTPServer + Hermes phone_tool wiring bound to a movable clock."""

    def __init__(self, root: Path, hermes_dir: Path, start_iso: str) -> None:
        self.root = root
        self.hermes_dir = hermes_dir
        self.now_box = [start_iso]
        self.csrf_token = "w62-capstone-csrf-token"
        inst_doc = phone_service.load_instance(root)
        self.svc = phone_service.PhoneService(
            inst_doc, environment={}, clock=lambda: self.now_box[0]
        )
        self.srv = phone_server.PhoneHTTPServer(
            ("127.0.0.1", 0), service=self.svc, csrf_token=self.csrf_token
        )
        self.port = int(self.srv.server_address[1])
        self.base_url = f"http://127.0.0.1:{self.port}"
        _, cap_obj = phone_capability.issue(
            root, subject=inst_doc["subject"], endpoint=self.base_url
        )
        self.cap_token = str(cap_obj.token)
        self.srv.set_capability(cap_obj)
        _write_json_lf(
            hermes_dir / "chiyo" / "config.json",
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
                    "base_url": self.base_url,
                    "profile_home": str(root),
                    "write_enabled": True,
                    "private_artifacts": True,
                },
            },
        )
        self._thread = threading.Thread(target=self.srv.serve_forever, daemon=True)
        self._thread.start()

    def close(self) -> None:
        self.srv.shutdown()
        self.srv.server_close()

    def set_time(self, now_iso: str) -> None:
        self.now_box[0] = now_iso

    def phone_life_update(
        self, target_surface: str, payload: Mapping[str, Any], *, operation_key: str
    ) -> dict[str, Any]:
        raw = phone_tool.phone_handler(
            {
                "action": "phone_life_update",
                "target_surface": target_surface,
                "payload": dict(payload),
                "operation_key": operation_key,
            },
            hermes_home=str(self.hermes_dir),
        )
        return json.loads(raw)

    def http_get(self, path: str, *, as_subject: bool = False) -> tuple[int, dict[str, Any]]:
        hdrs: dict[str, str] = {}
        if as_subject:
            hdrs["Authorization"] = f"Bearer {self.cap_token}"
            hdrs["X-Phone-Capability"] = self.cap_token
        return _http_json(self.port, "GET", path, headers=hdrs)

    def http_post(
        self, path: str, body: Mapping[str, Any], *, as_subject: bool = False
    ) -> tuple[int, dict[str, Any]]:
        hdrs: dict[str, str] = {"X-CSRF-Token": self.csrf_token}
        if as_subject:
            hdrs["Authorization"] = f"Bearer {self.cap_token}"
            hdrs["X-Phone-Capability"] = self.cap_token
        return _http_json(self.port, "POST", path, body=body, headers=hdrs)


class TestWave62DesireMainlineFiveActsCapstone(unittest.TestCase):
    def setUp(self) -> None:
        self._saved_sys_path = list(sys.path)
        self._saved_env = dict(os.environ)
        self._tmp = tempfile.TemporaryDirectory(prefix="nyairo-w62-cap-")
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

    def test_01_seven_invariants_sealed_hashes_zero_write_and_symlink_guards(self) -> None:
        # 1) All sealed files + MANIFEST.json + scripts/bootstrap.sh hashes remain untouched
        for rel_path, expected_sha in SEALED_AND_MANIFEST_SHA256.items():
            fp = REPO_ROOT / rel_path
            self.assertTrue(fp.is_file(), f"Missing protected file: {rel_path}")
            self.assertEqual(hashlib.sha256(fp.read_bytes()).hexdigest(), expected_sha, rel_path)
        release_doc = json.loads((REPO_ROOT / "scripts" / "release.json").read_text(encoding="utf-8"))
        manifest_doc = json.loads((REPO_ROOT / "MANIFEST.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest_doc["version"], release_doc["version"].removeprefix("v"))

        # 2) Frozen DEFAULT_DECAY_PER_HOUR_BY_LAYER & 7 quantitative invariants
        self.assertEqual(
            v05_spark.DEFAULT_DECAY_PER_HOUR_BY_LAYER,
            {"micro_craving": 0.18, "mid_itch": 0.06, "long_aspiration": 0.015},
        )
        self.assertEqual(
            v05_spark.ACTIVE_CAP_BY_LAYER,
            {"micro_craving": 2, "mid_itch": 2, "long_aspiration": 1},
        )
        self.assertEqual(len(phone_tool.LIFE_UPDATE_SURFACES), 37)

        plugin_path = REPO_ROOT / "plugins" / "chiyo" / "__init__.py"
        spec = importlib.util.spec_from_file_location("w62_sealed_chiyo_plugin", plugin_path)
        assert spec is not None and spec.loader is not None
        plugin_mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(plugin_mod)
        self.assertEqual(len(plugin_mod._PHONE_AND_WORLD_GUIDANCE), 1199)

        self.assertEqual(len(soak_runner.GET_ROUTES), 24)
        self.assertEqual(len(set(soak_runner.GET_ROUTES)), 24)
        self.assertEqual(len(routine.SUBJECT_ONLY_ACTIONS), 16)
        self.assertEqual(ctx_bridge.MAX_LIVED_CONTEXT_CHARS, 2800)
        self.assertEqual(ctx_bridge.SMALL_MODEL_CONTEXT_CHARS, 1400)

        t0 = _iso("2026-10-01", "08:00")
        boot_root = self.tmp / "boot_inv"
        boot_res = nyairo_day.bootstrap_living_foundation_state(boot_root, now_iso=t0)
        self.assertTrue(boot_res["ok"])
        self.assertEqual(boot_res["created_count"], 8)
        self.assertFalse((boot_root / "life" / "v06_desire_mainline.json").exists())
        self.assertFalse((boot_root / "world" / "v05_world_director.json").exists())

        # 3) Zero-write idle invariant across empty root, empty child subdir, and settled idle root
        parent_boot = self.tmp / "boot_parent"
        nyairo_day.bootstrap_living_foundation_state(parent_boot, now_iso=t0)
        child_idle = parent_boot / "child_idle_ws"
        child_idle.mkdir(parents=True, exist_ok=True)
        empty_missing = self.tmp / "nonexistent_ws"
        for label, target in (("nonexistent", empty_missing), ("child_idle", child_idle)):
            snap_before = _snapshot_tree(parent_boot if label == "child_idle" else target)
            tick_res = nyairo_day.run_v03_background_clock_tick(target, now_iso=t0)
            self.assertEqual(tick_res["slices_ticked"], [], label)
            self.assertEqual(tick_res["llm_calls"], 0, label)
            bd_res = ctx_bridge.measure_context_budget_breakdown(target, {"day_root": str(target)}, "", now_iso=t0)
            self.assertTrue(bd_res["calm_silent"], label)
            self.assertEqual(bd_res["total_chars"], 0, label)
            self.assertEqual(ctx_bridge.project_desire_mainline_context_zero_write(target, now_iso=t0), "")
            self.assertEqual(spark_view.read_v05_inner_spark_view(target, has_subject_capability=True, now_iso=t0)[0], 200)
            self.assertEqual(town_view.read_v05_living_town_view(target, has_subject_capability=False, now_iso=t0)[0], 200)
            self.assertEqual(craft_view.read_v05_home_craft_view(target, has_subject_capability=False, now_iso=t0)[0], 200)
            self.assertEqual(_snapshot_tree(parent_boot if label == "child_idle" else target), snap_before, label)
        self.assertFalse(empty_missing.exists())

        idle_pop = self.tmp / "idle_pop_ws"
        _write_json_lf(
            idle_pop / "life" / "v06_desire_mainline.json",
            {
                "schema_version": v06_ml.STATE_SCHEMA,
                "active": False,
                "season_index": 0,
                "current_season": None,
                "completed_seasons": [],
            },
        )
        _write_json_lf(
            idle_pop / "world" / "v05_world_director.json",
            {
                "schema_version": world_director.STATE_SCHEMA,
                "calm_gate": {"is_quiet_day": False},
                "daily_sheet": {"local_date": "2026-10-01", "weather": "clear", "planned_errands": []},
            },
        )
        _write_json_lf(
            idle_pop / "phone" / "v04_elastic_play.json",
            {"day_direction": {"direction_stage": "idle"}, "personal_projects": []},
        )
        snap_idle = _snapshot_tree(idle_pop)
        self.assertEqual(nyairo_day.run_v03_background_clock_tick(idle_pop, now_iso=t0)["slices_ticked"], [])
        self.assertEqual(ctx_bridge.project_desire_mainline_context_zero_write(idle_pop, now_iso=t0), "")
        self.assertEqual(_snapshot_tree(idle_pop), snap_idle)

        # 4) POSIX symlink escape attempts rejected fail-closed with zero outside writes
        outside = self.tmp / "outside_escape_target"
        outside.mkdir(parents=True, exist_ok=True)
        outside_file = outside / "outside_secret.json"
        _write_json_lf(outside_file, {"canary": "OUTSIDE_UNTOUCHED"})
        outside_before = outside_file.read_bytes()

        sym_root = self.tmp / "sym_escape_ws"
        (sym_root / "life").mkdir(parents=True, exist_ok=True)
        (sym_root / "world").mkdir(parents=True, exist_ok=True)
        try:
            os.symlink(str(outside_file), str(sym_root / "life" / "v06_desire_mainline.json"))
            os.symlink(str(outside_file), str(sym_root / "world" / "v05_living_town.json"))
            os.symlink(str(outside_file), str(sym_root / "world" / "v05_home_craft.json"))
            os.symlink(str(outside_file), str(sym_root / "world" / "v05_world_director.json"))
            symlink_ok = True
        except (OSError, NotImplementedError):
            symlink_ok = False

        if symlink_ok:
            _, exists_sym, err_sym = v06_ml.read_desire_mainline_state_zero_write(sym_root)
            self.assertFalse(exists_sym)
            self.assertEqual(err_sym, "DESIRE_MAINLINE_STATE_SYMLINK")

            c_ml_w, b_ml_w = spark_view.handle_v05_inner_spark_action(
                sym_root, {"action": "ignite_desire_mainline"}, has_subject_capability=True, now_iso=t0
            )
            self.assertEqual(c_ml_w, 400)
            self.assertEqual(b_ml_w["reason_code"], "UNSAFE_STATE_PATH")

            c_lt_r, b_lt_r = town_view.read_v05_living_town_view(sym_root, has_subject_capability=False, now_iso=t0)
            self.assertIn(c_lt_r, (200, 400))
            if c_lt_r == 400:
                self.assertIn("SYMLINK", str(b_lt_r.get("reason_code") or "").upper())
            c_lt_w, b_lt_w = town_view.handle_v05_living_town_action(
                sym_root,
                {"action": "record_street_temptation_witness", "temptation_id": "roasted_chestnut_soy_latte"},
                has_subject_capability=True,
                now_iso=t0,
            )
            self.assertGreaterEqual(c_lt_w, 400)
            self.assertEqual(outside_file.read_bytes(), outside_before)

            c_hc_w, _ = craft_view.handle_v05_home_craft_action(
                sym_root,
                {"action": "log_subject_crumpled_sheet", "disposal_kind": "wastebasket"},
                has_subject_capability=True,
                now_iso=t0,
            )
            self.assertGreaterEqual(c_hc_w, 400)
            self.assertEqual(outside_file.read_bytes(), outside_before)

            wd_sym = world_director.tick_world_director_desire_witness(
                sym_root,
                desire_snapshot={"active": True, "active_act": "act_1_spark_and_temptation"},
                now_iso=t0,
                persist_if_active=True,
            )
            self.assertEqual(outside_file.read_bytes(), outside_before)
            self.assertTrue(wd_sym.get("zero_write", True) or not wd_sym.get("wrote_disk"))

            # Symlinked directory escape (<sym_dir_root>/life -> outside)
            sym_dir_root = self.tmp / "sym_dir_root"
            sym_dir_root.mkdir(parents=True, exist_ok=True)
            os.symlink(str(outside), str(sym_dir_root / "life"))
            c_sd, b_sd = spark_view.handle_v05_inner_spark_action(
                sym_dir_root, {"action": "ignite_desire_mainline"}, has_subject_capability=True, now_iso=t0
            )
            self.assertEqual(c_sd, 400)
            self.assertEqual(b_sd["reason_code"], "UNSAFE_STATE_PATH")
            self.assertEqual(ctx_bridge.project_desire_mainline_context_zero_write(sym_root, now_iso=t0), "")
            self.assertEqual(outside_file.read_bytes(), outside_before)

    @POSIX_ONLY
    def test_02_journey_a_30day_multibiome_five_acts_sanctuary_and_season2(self) -> None:
        days = [f"2026-10-{d:02d}" for d in range(1, 31)]

        # =====================================================================
        # BIOME 1 (Days 01-23): Mist/Rain Coastal World (headland_slope + canal_waterway)
        # =====================================================================
        coast_proc_pkg = self.tmp / "biome1_coast_proc_pkg"
        _build_biome_world_package(
            coast_proc_pkg, seed=7, biome_mix=["headland_slope", "canal_waterway"], theme="procedural"
        )
        self.assertEqual(ip.resolve_effective_world_theme(coast_proc_pkg), "coastal_town")

        coast_pkg = self.tmp / "biome1_coast_pkg"
        _build_biome_world_package(
            coast_pkg, seed=7, biome_mix=["headland_slope", "canal_waterway"], theme="coastal_town"
        )
        self.assertEqual(ip.resolve_effective_world_theme(coast_pkg), "coastal_town")

        coast_root = (self.tmp / "journey_a_coast_ws").resolve()
        _init_managed_instance(
            coast_root,
            now_iso=_iso(days[0], "08:00"),
            world_package=coast_pkg,
            opening_sentence="海岬坡道尽头常起薄雾的木檐住处，窗边摆着压花板",
            starter_objects=("黄铜台灯", "手工锁线空白本"),
        )
        self.assertEqual(ip.resolve_effective_world_theme(coast_root), "coastal_town")
        world_ctx = town_engine._extract_world_context_zero_write(coast_root, _dt(days[0], "08:05"))
        self.assertIn("coastal", world_ctx["theme"])

        # Bring up live loopback PhoneHTTPServer + real phone_tool Hermes wiring
        hermes_a = self.tmp / "hermes_journey_a"
        stack = _LivePhoneStack(coast_root, hermes_a, _iso(days[0], "09:00"))
        self.addCleanup(stack.close)

        # Verify all 3 v05 HTTP GET doors are 100% zero-write before ignition
        snap_pre_get = _snapshot_tree(coast_root)
        for endpoint in (
            "/api/phone/v05/inner-spark",
            "/api/phone/v05/living-town",
            "/api/phone/v05/home-craft",
        ):
            for as_subj in (False, True):
                code, _ = stack.http_get(endpoint, as_subject=as_subj)
                self.assertEqual(code, 200, f"GET {endpoint} subj={as_subj}")
        self.assertEqual(_snapshot_tree(coast_root), snap_pre_get)

        # Day 01 (09:30): Ignite open-drawer 3-layer desire mainline via phone_tool -> /api/phone/v05/inner-spark
        stack.set_time(_iso(days[0], "09:30"))
        r_ignite = stack.phone_life_update(
            "v04_elastic_play",
            {
                "action": "ignite_desire_mainline",
                "theme_id": "botanical_sketchbook",
                "custom_long_aspiration": "整理一册海岸与山谷植物锁线手绘志",
                "custom_mid_itch": "收集压花棉纸并拜访旧书铺周叔讨教锁线",
                "custom_micro_craving": "路过面包铺想要热焙茶配海盐迷迭香佛卡夏",
                "saved_reserve_jpy": 2100,
                "target_reserve_jpy": 3800,
                "private_monologue_cn": "JA_PRIV_MONO_01_想悄悄把第一册装订得平整",
                "monologue_shared": False,
            },
            operation_key="ja-d01-ignite",
        )
        self.assertTrue(r_ignite["ok"], r_ignite)
        rcpt_ig = r_ignite["result"]["action_receipt"]
        self.assertEqual(rcpt_ig["season_index"], 1)
        self.assertEqual(rcpt_ig["seed_mode"], "custom")
        self.assertEqual(rcpt_ig["open_drawer"]["mid_itch"]["decay_per_hour"], 0.005)
        self.assertEqual(rcpt_ig["open_drawer"]["long_aspiration"]["decay_per_hour"], 0.0005)
        self.assertEqual(
            v05_spark.DEFAULT_DECAY_PER_HOUR_BY_LAYER,
            {"micro_craving": 0.18, "mid_itch": 0.06, "long_aspiration": 0.015},
        )

        # Days 02-03: Overnight slow-decay survival via nyairo_day ticks alongside comfort desires
        t_d02_am = _iso(days[1], "08:30")
        t_d03_am = _iso(days[2], "08:30")
        stack.set_time(t_d02_am)
        tick_d02 = nyairo_day.run_v03_background_clock_tick(coast_root, now_iso=t_d02_am)
        self.assertTrue(tick_d02["ok"])
        self.assertEqual(tick_d02["llm_calls"], 0)
        self.assertIn("everyday_desires", tick_d02["slices_ticked"])
        self.assertIn("v05_world_director", tick_d02["slices_ticked"])

        stack.set_time(t_d03_am)
        tick_d03 = nyairo_day.run_v03_background_clock_tick(coast_root, now_iso=t_d03_am)
        self.assertEqual(tick_d03["llm_calls"], 0)
        spark_d03 = v05_spark.project_v05_inner_spark_state(coast_root, has_subject_capability=True, now_iso=t_d03_am)
        ml_long_d03 = [x for x in spark_d03["desires"]["layers"]["long_aspiration"] if x.get("decay_per_hour") == 0.0005]
        ml_mid_d03 = [x for x in spark_d03["desires"]["layers"]["mid_itch"] if x.get("decay_per_hour") == 0.005]
        self.assertEqual(len(ml_long_d03), 1)
        self.assertEqual(len(ml_mid_d03), 1)
        self.assertLessEqual(len(spark_d03["desires"]["layers"]["mid_itch"]), v05_spark.ACTIVE_CAP_BY_LAYER["mid_itch"])

        # =====================================================================
        # Act 1 (Days 04-06): Plant-Based Temptation Arbitration & Partner Sponsor
        # =====================================================================
        stack.set_time(_iso(days[3], "14:00"))
        # Non-plant cue in chat extractor & living-town rejected before state mutation
        non_veg_chat = "给你带了" + _cp(0x70B8, 0x9E21) + "和汤面当补给，赞助600日元，别动心愿罐。"
        res_bad_chat = extractor.run_post_turn_extraction(
            coast_root, non_veg_chat, "这些非素食不方便。", turn_id="ja-t-nonveg", now_iso=_iso(days[3], "14:00")
        )
        bad_acts = [a for a in (res_bad_chat.get("actions") or []) if a.get("domain") == "desire_mainline"]
        self.assertEqual(len(bad_acts), 1)
        self.assertEqual(bad_acts[0]["reason_code"], "PLANT_BASED_DIETARY_REQUIRED")

        c_nonveg_lt, b_nonveg_lt = stack.http_post(
            "/api/phone/v05/living-town",
            {"action": "record_street_temptation_witness", "item_name_cn": _cp(0x70E4, 0x9C7C), "outcome": "spotted"},
            as_subject=True,
        )
        self.assertEqual(c_nonveg_lt, 400)
        self.assertEqual(b_nonveg_lt["reason_code"], "NON_VEGETARIAN_CONTENT")

        # Valid restraint via phone_tool -> inner-spark + street witness via phone_tool -> living-town
        r_rest = stack.phone_life_update(
            "v04_elastic_play",
            {
                "action": "arbitrate_temptation_collision",
                "resolution_mode": "restraint",
                "craving_text": "拐角面包铺刚出炉的海盐迷迭香佛卡夏",
                "temptation_cost_jpy": 580,
            },
            operation_key="ja-d04-restraint",
        )
        self.assertTrue(r_rest["ok"], r_rest)
        self.assertEqual(r_rest["result"]["action_receipt"]["outcome"], "restraint")
        self.assertEqual(r_rest["result"]["action_receipt"]["saved_reserve_jpy"], 2100)
        self.assertEqual(r_rest["result"]["action_receipt"]["frustration_debt"], 0)

        stack.set_time(_iso(days[4], "15:20"))
        r_tw = stack.phone_life_update(
            "v04_neighborhood",
            {
                "action": "record_street_temptation_witness",
                "temptation_id": "roasted_chestnut_soy_latte",
                "outcome": "resisted",
            },
            operation_key="ja-d05-tempt-witness",
        )
        self.assertTrue(r_tw["ok"], r_tw)
        self.assertTrue(r_tw["result"]["action_receipt"]["plant_based"])

        # Partner chat extractor sponsors plant-based supply (+600 JPY) & subject records partner_treat
        stack.set_time(_iso(days[5], "11:15"))
        res_sponsor = extractor.run_post_turn_extraction(
            coast_root,
            "给你带了海盐燕麦奶盖茶当补给，赞助你600日元，不用动心愿罐。",
            "太好了，刚好留住原本那笔纸张预算。",
            turn_id="ja-t-sponsor",
            now_iso=_iso(days[5], "11:15"),
        )
        self.assertEqual(res_sponsor["status"], "applied")
        sp_acts = [a for a in res_sponsor["actions"] if a.get("domain") == "desire_mainline"]
        self.assertEqual(sp_acts[0]["mode"], "sponsor_supply")
        self.assertEqual(sp_acts[0]["sponsor_credit_jpy"], 600)

        r_treat = stack.phone_life_update(
            "v04_elastic_play",
            {
                "action": "arbitrate_temptation_collision",
                "resolution_mode": "partner_treat",
                "partner_sponsored": True,
                "craving_text": "海盐燕麦奶盖茶与全麦杏仁吐司",
                "temptation_cost_jpy": 520,
            },
            operation_key="ja-d06-partner-treat",
        )
        self.assertTrue(r_treat["ok"], r_treat)
        self.assertEqual(r_treat["result"]["action_receipt"]["outcome"], "partner_treat")
        self.assertEqual(r_treat["result"]["action_receipt"]["saved_reserve_jpy"], 2100)
        self.assertEqual(r_treat["result"]["action_receipt"]["reserve_delta_jpy"], 0)
        self.assertEqual(r_treat["result"]["action_receipt"]["frustration_debt"], 0)

        # =====================================================================
        # Act 2 (Days 07-10): Town Keeper Obsession Challenge via living-town
        # =====================================================================
        stack.set_time(_iso(days[6], "10:30"))
        r_act2 = stack.phone_life_update(
            "v04_elastic_play",
            {"action": "advance_desire_arc_step", "step_note_cn": "带着压花样品去旧书铺向周叔讨教锁线"},
            operation_key="ja-d07-enter-act2",
        )
        self.assertTrue(r_act2["ok"], r_act2)
        self.assertEqual(r_act2["result"]["action_receipt"]["current_act"], "act_2_keeper_obsession_and_rivalry")

        # Verify WorldDirector Calm Gate suppression on quiet day vs indoor keeper cue in rain
        wd_quiet = world_director.evaluate_desire_reactive_beats_zero_write(
            coast_root, now_iso=_iso(days[6], "11:00"), weather="rain", is_quiet_day=True
        )
        self.assertTrue(wd_quiet["calm_gate_blocked"])
        self.assertEqual(wd_quiet["beats"], [])

        wd_act2_rain = world_director.evaluate_desire_reactive_beats_zero_write(
            coast_root, now_iso=_iso(days[6], "11:05"), weather="rain", is_quiet_day=False
        )
        self.assertEqual(wd_act2_rain["beats"][0]["beat_kind"], "keeper_obsession_cue")
        self.assertEqual(wd_act2_rain["beats"][0]["keeper_regular_id"], "uncle_zhou")

        # Keeper challenge 1 (uncle_zhou): cash_bid refused -> bookbox_clue -> swap_offer unlocks!
        r_k_cash = stack.phone_life_update(
            "v04_neighborhood",
            {
                "action": "attempt_keeper_desire_challenge",
                "regular_id": "uncle_zhou",
                "challenge_mode": "cash_bid",
            },
            operation_key="ja-d07-k-cash",
        )
        self.assertFalse(r_k_cash["result"]["action_receipt"]["unlocked"])
        self.assertEqual(r_k_cash["result"]["action_receipt"]["reason_code"], town_engine.KEEPER_SELF_RESERVED_CODE)

        r_k_clue = stack.phone_life_update(
            "v04_neighborhood",
            {
                "action": "attempt_keeper_desire_challenge",
                "regular_id": "uncle_zhou",
                "challenge_mode": "bookbox_clue",
                "book_id": "book_starter_tide_notes",
            },
            operation_key="ja-d07-k-clue",
        )
        self.assertTrue(r_k_clue["result"]["action_receipt"]["clue_revealed"])
        self.assertIn("woodcut_exlibris", r_k_clue["result"]["action_receipt"]["swap_item_refs"])

        stack.set_time(_iso(days[7], "14:00"))
        r_k_swap = stack.phone_life_update(
            "v04_neighborhood",
            {
                "action": "attempt_keeper_desire_challenge",
                "regular_id": "uncle_zhou",
                "challenge_mode": "swap_offer",
                "swap_item_ref": "woodcut_exlibris",
            },
            operation_key="ja-d08-k-swap",
        )
        self.assertTrue(r_k_swap["result"]["action_receipt"]["unlocked"])
        self.assertIn("uncle_zhou", r_k_swap["result"]["desire_witnesses"]["unlocked_keeper_ids"])

        # Keeper challenge 2 (auntie_lin): courtesy_ask denied while unfamiliar -> 3 errands reach close_regular -> unlocks!
        r_lin_denied = stack.phone_life_update(
            "v04_neighborhood",
            {
                "action": "attempt_keeper_desire_challenge",
                "regular_id": "auntie_lin",
                "challenge_mode": "courtesy_ask",
            },
            operation_key="ja-d08-lin-early-ask",
        )
        self.assertFalse(r_lin_denied["result"]["action_receipt"]["unlocked"])
        self.assertEqual(r_lin_denied["result"]["action_receipt"]["reason_code"], town_engine.KEEPER_SELF_RESERVED_CODE)

        for err_idx in range(1, 4):
            d_str = days[7 + (err_idx // 2)]
            stack.set_time(_iso(d_str, f"{10 + err_idx}:00"))
            eid = f"err_lin_coast_{err_idx}"
            stack.phone_life_update(
                "v04_neighborhood",
                {"action": "claim_or_relay_town_errand", "op": "claim", "errand_id": eid, "note_cn": "替林姨顺路取麦芽"},
                operation_key=f"ja-err-c-{err_idx}",
            )
            stack.phone_life_update(
                "v04_neighborhood",
                {"action": "claim_or_relay_town_errand", "op": "complete", "errand_id": eid, "note_cn": "帮林姨送回酵种麦粉"},
                operation_key=f"ja-err-d-{err_idx}",
            )

        stack.set_time(_iso(days[9], "16:30"))
        r_lin_ok = stack.phone_life_update(
            "v04_neighborhood",
            {
                "action": "attempt_keeper_desire_challenge",
                "regular_id": "auntie_lin",
                "challenge_mode": "courtesy_ask",
            },
            operation_key="ja-d10-lin-courtesy-ok",
        )
        self.assertTrue(r_lin_ok["result"]["action_receipt"]["unlocked"])
        self.assertEqual(r_lin_ok["result"]["action_receipt"]["reason_code"], "OK")
        self.assertIn("auntie_lin", r_lin_ok["result"]["desire_witnesses"]["unlocked_keeper_ids"])

        # =====================================================================
        # Act 3 (Days 11-14): Bottleneck, Crumpled Sheets vs Signal Isolation & Breakthrough
        # =====================================================================
        stack.set_time(_iso(days[10], "11:00"))
        stack.phone_life_update(
            "v04_elastic_play",
            {"action": "advance_desire_arc_step", "rivalry_stance": "craft_challenge"},
            operation_key="ja-d11-act2-step2",
        )
        r_act3 = stack.phone_life_update(
            "v04_elastic_play",
            {
                "action": "advance_desire_arc_step",
                "step_note_cn": "棉纸水彩晕边反复失败，书脊也留窄了",
                "crumpled_sheets_added": 2,
            },
            operation_key="ja-d11-enter-act3",
        )
        self.assertEqual(r_act3["result"]["action_receipt"]["current_act"], "act_3_bottleneck_and_crumpled_drafts")

        # Subject logs Act 3 crumpled sheet via phone_tool (routes v04_elastic_play -> /api/phone/v05/home-craft)
        stack.set_time(_iso(days[11], "15:00"))
        r_sheet = stack.phone_life_update(
            "v04_elastic_play",
            {
                "action": "log_subject_crumpled_sheet",
                "disposal_kind": "winter_hearth",
                "project_label_cn": "四季草木手绘志叶脉插页",
                "private_note_cn": "JA_PRIV_SHEET_02_连续废掉两版不敢轻易给对方看",
                "shared": False,
            },
            operation_key="ja-d12-subject-sheet",
        )
        self.assertTrue(r_sheet["ok"], r_sheet)
        self.assertEqual(r_sheet["result"]["subject_crumpled_sheets"]["count_today"], 1)
        self.assertIsNone(r_sheet["result"]["crumpled_draft_signal"])

        # Verify partner-only signal_crumpled_draft remains strictly isolated from subject
        forbid_cds = json.loads(
            phone_tool.phone_handler(
                {
                    "action": "phone_life_update",
                    "target_surface": "v04_elastic_play",
                    "payload": {"action": "signal_crumpled_draft", "disposal_kind": "wastebasket"},
                    "operation_key": "ja-d12-forbid-cds",
                },
                hermes_home=str(hermes_a),
            )
        )
        self.assertFalse(forbid_cds["ok"], forbid_cds)
        self.assertEqual(forbid_cds["reason_code"], "PARTNER_IMPERSONATION_REFUSED")

        c_http_subj_cds, b_http_subj_cds = stack.http_post(
            "/api/phone/v05/home-craft",
            {"action": "signal_crumpled_draft", "disposal_kind": "wastebasket", "operation_key": "ja-http-subj-cds"},
            as_subject=True,
        )
        self.assertEqual(c_http_subj_cds, 403)
        self.assertEqual(b_http_subj_cds["reason_code"], "FORBIDDEN_ACTOR_SIDE")

        # Partner posts own signal_crumpled_draft independently; count stays separate!
        c_p_cds, b_p_cds = stack.http_post(
            "/api/phone/v05/home-craft",
            {"action": "signal_crumpled_draft", "disposal_kind": "wastebasket", "operation_key": "ja-http-part-cds"},
            as_subject=False,
        )
        self.assertEqual(c_p_cds, 200)
        self.assertEqual(b_p_cds["crumpled_draft_signal"]["crumpled_count_today"], 1)
        self.assertEqual(b_p_cds["subject_crumpled_sheets"]["count_today"], 1)

        # Routine falls back to indoor warm-tea REST_RECOVER during Act 3 bottleneck
        wd_clear_d12 = json.loads((coast_root / "world" / "v05_world_director.json").read_text(encoding="utf-8"))
        if isinstance(wd_clear_d12.get("daily_sheet"), dict):
            wd_clear_d12["daily_sheet"]["local_date"] = days[11]
            wd_clear_d12["daily_sheet"]["is_quiet_day"] = False
            wd_clear_d12["daily_sheet"]["weather"] = "clear"
        _write_json_lf(coast_root / "world" / "v05_world_director.json", wd_clear_d12)
        props_act3 = routine.read_active_prop_affordances_zero_write(coast_root, _dt(days[11], "15:10"))
        act3_prop = next(p for p in props_act3 if p.get("prop_ref") == "desire_mainline:act_3_bottleneck_and_crumpled_drafts")
        tpl_act3 = routine._prop_to_fallback_template(act3_prop, sick_leave=False)
        self.assertEqual(tpl_act3["effect"]["verb"], "REST_RECOVER")
        self.assertFalse(tpl_act3["away_from_home"])

        # Partner intervenes via HTTP inner-spark AND chat_turn_extractor -> Subject breakthrough!
        stack.set_time(_iso(days[12], "19:00"))
        c_intv, b_intv = stack.http_post(
            "/api/phone/v05/inner-spark",
            {
                "action": "intervene_desire_arc",
                "mode": "respect_space",
                "note_cn": "给你温一壶黑豆玄米茶放在门外矮凳上，慢慢改不打扰",
                "operation_key": "ja-d13-intv-respect",
            },
            as_subject=False,
        )
        self.assertEqual(c_intv, 200)
        self.assertEqual(b_intv["action_receipt"]["act_unchanged"], "act_3_bottleneck_and_crumpled_drafts")

        res_cowork = extractor.run_post_turn_extraction(
            coast_root,
            "草木标本折页我坐桌边陪你一起整理。",
            "嗯，有人在旁边翻纸声让人安心许多。",
            turn_id="ja-t-cowork",
            now_iso=_iso(days[13], "10:00"),
        )
        self.assertEqual(res_cowork["status"], "applied")

        stack.set_time(_iso(days[13], "16:00"))
        r_brk = stack.phone_life_update(
            "v04_elastic_play",
            {
                "action": "advance_desire_arc_step",
                "recovery_action": "breakthrough",
                "territory_mode": "private_nook",
                "private_corner_secret_cn": "JA_PRIV_NOOK_03_石阶铁盒底色试片",
                "invited_peek_note_cn": "JA_PEEK_NOTE_04_桌角掀开半页蕨叶水彩",
                "shared_territory_note_cn": "JA_SHARED_DESK_05_窗边留作压花共读角",
            },
            operation_key="ja-d14-breakthrough",
        )
        self.assertEqual(r_brk["result"]["action_receipt"]["current_act"], "act_4_secret_exploration_and_territory")

        # =====================================================================
        # Act 4 (Days 15-19): Private Nook Suppression -> Invited Peek -> Weather Veto -> Clear Sky Sanctuary
        # =====================================================================
        stack.set_time(_iso(days[14], "13:30"))
        wd_priv_clear = world_director.evaluate_desire_reactive_beats_zero_write(
            coast_root, now_iso=_iso(days[14], "13:30"), weather="clear", is_quiet_day=False
        )
        self.assertNotIn("secret_grove_glint", [b.get("beat_kind") for b in wd_priv_clear["beats"]])

        # Unlock creative corner under private_nook first, then invited_peek
        stack.set_time(_iso(days[15], "15:00"))
        stack.phone_life_update(
            "v04_elastic_play",
            {
                "action": "unlock_subject_creative_corner",
                "corner_title_cn": "海岬窗台压花小角",
                "micro_zone": "window_sill",
                "visibility_mode": "private_nook",
                "public_exterior_cn": "窗台摆着木压板、麻绳和麦茶杯",
                "invited_peek_hint_cn": "JA_PEEK_CORNER_06_露出半截风干海滨堇菜",
                "private_interior_note_cn": "JA_PRIV_CORNER_07_夹层藏着海风素描草图",
            },
            operation_key="ja-d16-corner-priv",
        )
        _, p_hc_priv = stack.http_get("/api/phone/v05/home-craft", as_subject=False)
        self.assertEqual(p_hc_priv["subject_creative_corner"]["invited_peek_hint_cn"], "")
        self.assertEqual(p_hc_priv["subject_creative_corner"]["private_interior_note_cn"], "")

        stack.set_time(_iso(days[16], "15:00"))
        stack.phone_life_update(
            "v04_elastic_play",
            {
                "action": "unlock_subject_creative_corner",
                "corner_title_cn": "海岬窗台压花小角",
                "micro_zone": "window_sill",
                "visibility_mode": "invited_peek",
                "public_exterior_cn": "窗台摆着木压板、麻绳和麦茶杯",
                "invited_peek_hint_cn": "JA_PEEK_CORNER_06_露出半截风干海滨堇菜",
                "private_interior_note_cn": "JA_PRIV_CORNER_07_夹层藏着海风素描草图",
            },
            operation_key="ja-d17-corner-peek",
        )
        _, p_hc_peek = stack.http_get("/api/phone/v05/home-craft", as_subject=False)
        self.assertTrue(p_hc_peek["subject_creative_corner"]["peek_allowed"])
        self.assertIn("JA_PEEK_CORNER_06", p_hc_peek["subject_creative_corner"]["invited_peek_hint_cn"])
        self.assertEqual(p_hc_peek["subject_creative_corner"]["private_interior_note_cn"], "")

        stack.set_time(_iso(days[16], "16:00"))
        r_terr_peek = stack.phone_life_update(
            "v04_elastic_play",
            {"action": "advance_desire_arc_step", "territory_mode": "invited_peek"},
            operation_key="ja-d19-terr-peek",
        )
        self.assertEqual(r_terr_peek["result"]["action_receipt"]["current_act"], "act_4_secret_exploration_and_territory")

        stack.set_time(_iso(days[17], "09:30"))
        for bad_weather in ("coastal_mist", "rain", "storm"):
            wd_veto = world_director.evaluate_desire_reactive_beats_zero_write(
                coast_root, now_iso=_iso(days[17], "09:30"), weather=bad_weather, is_quiet_day=False
            )
            self.assertNotIn("secret_grove_glint", [b.get("beat_kind") for b in wd_veto["beats"]], bad_weather)
            self.assertTrue(
                any(
                    vb.get("beat_kind") == "secret_grove_glint" and vb.get("veto_reason") == "WEATHER_VETO"
                    for vb in wd_veto["vetoed_beats"]
                ),
                bad_weather,
            )

        # Also check on-disk rainy sheet forces routine Act 4 indoor fallback
        wd_rain_doc = json.loads((coast_root / "world" / "v05_world_director.json").read_text(encoding="utf-8"))
        wd_rain_doc["daily_sheet"]["local_date"] = days[17]
        wd_rain_doc["daily_sheet"]["weather"] = "storm"
        wd_rain_doc["daily_sheet"]["is_quiet_day"] = False
        _write_json_lf(coast_root / "world" / "v05_world_director.json", wd_rain_doc)
        props_act4_storm = routine.read_active_prop_affordances_zero_write(coast_root, _dt(days[17], "09:45"))
        p4_storm = next(p for p in props_act4_storm if p.get("prop_ref") == "desire_mainline:act_4_secret_exploration_and_territory")
        self.assertFalse(routine._prop_to_fallback_template(p4_storm, sick_leave=False)["away_from_home"])

        # Day 18-19: Coast storm clears -> clear sky permits secret_grove_glint + outdoor outing + witness!
        stack.set_time(_iso(days[17], "10:30"))
        wd_clear_d18 = json.loads((coast_root / "world" / "v05_world_director.json").read_text(encoding="utf-8"))
        wd_clear_d18["daily_sheet"]["local_date"] = days[17]
        wd_clear_d18["daily_sheet"]["weather"] = "clear"
        wd_clear_d18["daily_sheet"]["is_quiet_day"] = False
        _write_json_lf(coast_root / "world" / "v05_world_director.json", wd_clear_d18)
        wd_clear_res = world_director.tick_world_director_desire_witness(
            coast_root, now_iso=_iso(days[17], "10:30"), weather="clear", is_quiet_day=False, persist_if_active=True
        )
        self.assertIn("secret_grove_glint", [b["beat_kind"] for b in wd_clear_res["beats"]])
        props_act4_clear = routine.read_active_prop_affordances_zero_write(coast_root, _dt(days[17], "10:35"))
        p4_clear = next(p for p in props_act4_clear if p.get("prop_ref") == "desire_mainline:act_4_secret_exploration_and_territory")
        self.assertTrue(routine._prop_to_fallback_template(p4_clear, sick_leave=False)["away_from_home"])

        stack.set_time(_iso(days[18], "11:00"))
        r_grove = stack.phone_life_update(
            "v04_neighborhood",
            {
                "action": "record_secret_grove_desire_witness",
                "glint_kind": "moss_shortcut_trace",
                "territory_mode": "invited_peek",
                "carried_kind": "book",
                "note_cn": "雨后放晴去空坪石阶试纸，阳光正好晒透亚麻线。",
            },
            operation_key="ja-d18-grove-witness",
        )
        self.assertEqual(len(r_grove["result"]["desire_witnesses"]["secret_grove_witnesses"]), 1)

        stack.set_time(_iso(days[18], "17:00"))

        c_sanct, b_sanct = stack.http_post(
            "/api/phone/v05/home-craft",
            {
                "action": "settle_shared_sanctuary_layout",
                "layout_name_cn": "窗台压花与暖灯共生角",
                "shared_zones": ["desk", "hearth_table", "window_sill"],
                "ritual_note_cn": "放晴傍晚一起整理压花卡纸，互不惊扰各自留白",
                "compromise_mode": "respect_corner_boundary",
                "operation_key": "ja-d19-sanctuary",
            },
            as_subject=False,
        )
        self.assertEqual(c_sanct, 200)
        self.assertTrue(b_sanct["shared_sanctuary_layout"]["settled"])

        # =====================================================================
        # Act 5 (Days 20-23): Twist -> Culmination -> Heirloom -> Season 2
        # =====================================================================
        stack.set_time(_iso(days[19], "14:00"))
        r_act5_enter = stack.phone_life_update(
            "v04_elastic_play",
            {"action": "advance_desire_arc_step", "territory_mode": "shared_open"},
            operation_key="ja-d20-enter-act5",
        )
        self.assertEqual(r_act5_enter["result"]["action_receipt"]["current_act"], "act_5_culmination_and_new_season")
        self.assertFalse(r_act5_enter["result"]["action_receipt"]["eleventh_hour_twist_resolved"])

        r_twist = stack.phone_life_update(
            "v04_elastic_play",
            {
                "action": "advance_desire_arc_step",
                "twist_resolution": "用重木夹连吸潮棉纸压平海风潮气封皮，书脊彻底稳住",
            },
            operation_key="ja-d20-resolve-twist",
        )
        self.assertTrue(r_twist["result"]["action_receipt"]["eleventh_hour_twist_resolved"])

        stack.set_time(_iso(days[20], "18:00"))
        r_culm = stack.phone_life_update(
            "v04_elastic_play",
            {
                "action": "advance_desire_arc_step",
                "heirloom_title_cn": "海岸线装草木手绘志纪念册",
            },
            operation_key="ja-d21-culmination",
        )
        self.assertTrue(r_culm["result"]["action_receipt"]["season_completed"])

        r_plaza = stack.phone_life_update(
            "v04_neighborhood",
            {
                "action": "record_act5_plaza_milestone_witness",
                "milestone_title_cn": "海岸空坪秋夜素茶翻书会",
                "spot_id": "blank_grove",
                "showcase_kind": "tea_tasting_table",
                "season_index": 1,
                "witness_regular_ids": ["uncle_zhou", "auntie_lin"],
            },
            operation_key="ja-d21-plaza-witness",
        )
        self.assertEqual(r_plaza["result"]["desire_witnesses"]["plaza_milestone_count"], 1)

        r_hl = stack.phone_life_update(
            "v04_elastic_play",
            {
                "action": "mint_act5_commemorative_heirloom",
                "title_cn": "海岸线装草木手绘志纪念册",
                "inscription_cn": "第一季收官留存玄关木架",
                "display_zone": "entryway_shelf",
                "season_index": 1,
                "arc_summary_cn": "海岬雾雨与放晴空坪之后的第一本手作草木志",
            },
            operation_key="ja-d21-mint-heirloom",
        )
        self.assertEqual(len(r_hl["result"]["act5_commemorative_heirlooms"]), 1)
        hl_s1 = r_hl["result"]["act5_commemorative_heirlooms"][0]
        self.assertTrue(hl_s1["durable"])
        self.assertFalse(hl_s1["expires_at_midnight"])
        self.assertEqual(hl_s1["missed_penalty"], 0)

        # Day 22 overnight tick: heirloom remains persistent on craft shelf with 0 penalty
        t_d22 = _iso(days[21], "09:15")
        stack.set_time(t_d22)
        nyairo_day.run_v03_background_clock_tick(coast_root, now_iso=t_d22)
        _, hc_after_overnight = stack.http_get("/api/phone/v05/home-craft", as_subject=False)
        self.assertEqual(len(hc_after_overnight["act5_commemorative_heirlooms"]), 1)
        self.assertEqual(hc_after_overnight["act5_commemorative_heirlooms"][0]["missed_penalty"], 0)
        self.assertEqual(hc_after_overnight["act5_commemorative_heirlooms"][0]["display_zone"], "entryway_shelf")

        # Day 23: Ignite Season 2 repeatable Ambition Season requesting same theme -> non-repeating rotation!
        t_d23 = _iso(days[22], "10:00")
        stack.set_time(t_d23)
        s2_coast = v06_ml.start_next_ambition_season(
            coast_root, theme_id="botanical_sketchbook", now_iso=t_d23
        )
        self.assertEqual(s2_coast["season_index"], 2)
        self.assertTrue(s2_coast["theme_rotated_non_repeating"])
        s2_theme = s2_coast["preset_base_theme_id"]
        self.assertNotEqual(s2_theme, "botanical_sketchbook")
        self.assertGreaterEqual(s2_coast["carried_echoes_count"], 2)

        # =====================================================================
        # BIOME 2 (Days 24-30): Cross-World Relocation to Clear Alley/Village
        # (rail_junction + orchard_terrace -> residential_town) + Season 2 Clear Play
        # =====================================================================
        village_pkg = self.tmp / "biome2_village_pkg"
        _build_biome_world_package(
            village_pkg, seed=19, biome_mix=["rail_junction", "orchard_terrace"], theme="residential_town"
        )
        self.assertEqual(ip.resolve_effective_world_theme(village_pkg), "residential_town")

        village_root = (self.tmp / "journey_a_village_ws").resolve()
        _init_managed_instance(
            village_root,
            now_iso=_iso(days[23], "09:00"),
            world_package=village_pkg,
            opening_sentence="巷尾老铁道与果园梯田旁的红砖新居，晴空清朗",
            starter_objects=("胡桃木书夹", "瓷釉素茶罐"),
        )
        self.assertEqual(ip.resolve_effective_world_theme(village_root), "residential_town")
        self.assertNotIn("coastal", town_engine._extract_world_context_zero_write(village_root, _dt(days[23], "09:05"))["theme"])

        c_exp, b_exp = rm_view.mutate_v02_runtime_migration_view(
            coast_root,
            {"action": "export_suitcase", "profile_mode": "full_practice"},
            actor_side="subject",
            now_iso=_iso(days[23], "10:00"),
        )
        self.assertEqual(c_exp, 200, b_exp)
        c_imp, b_imp = rm_view.mutate_v02_runtime_migration_view(
            village_root,
            {"action": "import_suitcase", "bundle": b_exp["data"]["suitcase_bundle"], "cross_world_move": True},
            actor_side="partner",
            now_iso=_iso(days[23], "11:00"),
        )
        self.assertEqual(c_imp, 200, b_imp)
        self.assertEqual(b_imp["data"]["import_receipt"]["relocation_mode"], "CROSS_WORLD_RELOCATION")

        # Season 1 keepsakes carried in moving carton are unpacked cleanly onto village shelf
        hc_v = json.loads((village_root / "world" / "v05_home_craft.json").read_text(encoding="utf-8"))
        carton_v = hc_v["moving_carton"]["cartons"][-1]
        self.assertTrue(len(carton_v["items"]) >= 1)
        craft_view.handle_v05_home_craft_action(
            village_root,
            {
                "action": "unpack_carton_item",
                "carton_id": carton_v["carton_id"],
                "item_id": carton_v["items"][0]["item_id"],
                "target_zone": "entryway_shelf",
            },
            has_subject_capability=True,
            now_iso=_iso(days[23], "12:00"),
        )

        # Days 24-30 on Biome 2 live HTTP + phone_tool with rotated Season 2 theme & clear sky
        hermes_v = self.tmp / "hermes_journey_a_v"
        stack_v = _LivePhoneStack(village_root, hermes_v, _iso(days[24], "09:00"))
        self.addCleanup(stack_v.close)

        r_s2_v = stack_v.phone_life_update(
            "v04_elastic_play",
            {
                "action": "ignite_desire_mainline",
                "theme_id": s2_theme,
                "saved_reserve_jpy": 2800,
                "target_reserve_jpy": 4000,
            },
            operation_key="ja-d25-v-ignite",
        )
        self.assertTrue(r_s2_v["ok"], r_s2_v)
        self.assertEqual(r_s2_v["result"]["action_receipt"]["preset_base_theme_id"], s2_theme)

        # Advance Season 2 cleanly to Act 4 in clear residential village & run through Day 30
        stack_v.set_time(_iso(days[25], "10:00"))
        stack_v.phone_life_update(
            "v04_elastic_play",
            {"action": "arbitrate_temptation_collision", "resolution_mode": "restraint"},
            operation_key="ja-d26-v-res",
        )
        for day_idx, payload_step in (
            (25, {"action": "advance_desire_arc_step", "step_note_cn": "新镇踏查"}),
            (26, {"action": "advance_desire_arc_step", "rivalry_stance": "craft_challenge"}),
            (26, {"action": "advance_desire_arc_step", "step_note_cn": "整理试样瓶颈"}),
            (27, {"action": "advance_desire_arc_step", "recovery_action": "breakthrough", "territory_mode": "invited_peek"}),
        ):
            stack_v.set_time(_iso(days[day_idx], "15:00"))
            stack_v.phone_life_update(
                "v04_elastic_play",
                payload_step,
                operation_key=f"ja-d{day_idx}-v-{len(payload_step)}-{payload_step.get('recovery_action', payload_step.get('rivalry_stance', 'n'))}",
            )

        # Clear sky in Biome 2 permits Act 4 secret_grove_glint & Day 30 final tick + context bridge check
        wd_v_clear = world_director.tick_world_director_desire_witness(
            village_root, now_iso=_iso(days[28], "14:00"), weather="clear", is_quiet_day=False, persist_if_active=True
        )
        self.assertIn("secret_grove_glint", [b["beat_kind"] for b in wd_v_clear["beats"]])

        t_d30 = _iso(days[29], "18:00")
        stack_v.set_time(t_d30)
        tick_d30 = nyairo_day.run_v03_background_clock_tick(village_root, now_iso=t_d30)
        self.assertTrue(tick_d30["ok"])
        self.assertEqual(tick_d30["llm_calls"], 0)

        ctx_d30 = ctx_bridge.build_lived_context(
            village_root,
            {"day_root": str(village_root), "phone": {"profile_home": str(village_root), "private_artifacts": True}},
            "这一个月从海岬搬来红砖小巷，心愿主线走到哪了",
            now_iso=t_d30,
        )
        self.assertIn("心愿主线(", ctx_d30)
        self.assertLessEqual(len(ctx_d30), ctx_bridge.MAX_LIVED_CONTEXT_CHARS)

    @POSIX_ONLY
    def test_03_journey_b_30day_slip_up_private_nook_redaction_and_budgets(self) -> None:
        days = [f"2026-10-{d:02d}" for d in range(1, 31)]
        mtn_pkg = self.tmp / "biome_mtn_pkg"
        _build_biome_world_package(
            mtn_pkg, seed=13, biome_mix=["foothill_valley", "woodland_lakeside"], theme="mountain_town"
        )
        self.assertEqual(ip.resolve_effective_world_theme(mtn_pkg), "mountain_town")

        jb_root = (self.tmp / "journey_b_ws").resolve()
        _init_managed_instance(
            jb_root,
            now_iso=_iso(days[0], "08:30"),
            world_package=mtn_pkg,
            opening_sentence="山麓松林湖岸边的木窗住处，适合静心试验酵母",
            starter_objects=("粗陶醒面钵", "亚麻笔记本"),
        )
        hermes_b = self.tmp / "hermes_journey_b"
        stack = _LivePhoneStack(jb_root, hermes_b, _iso(days[0], "09:00"))
        self.addCleanup(stack.close)

        # Anti-puppeteer: partner HTTP POST on subject-only actions returns 403 FORBIDDEN_ACTOR_SIDE with 0 writes
        snap_forbid = _snapshot_tree(jb_root)
        for endpoint, act_body in (
            ("/api/phone/v05/inner-spark", {"action": "ignite_desire_mainline"}),
            ("/api/phone/v05/inner-spark", {"action": "arbitrate_temptation_collision", "resolution_mode": "slip_up"}),
            ("/api/phone/v05/inner-spark", {"action": "advance_desire_arc_step"}),
            ("/api/phone/v05/home-craft", {"action": "log_subject_crumpled_sheet", "disposal_kind": "wastebasket"}),
            ("/api/phone/v05/home-craft", {"action": "unlock_subject_creative_corner", "corner_title_cn": "越权角"}),
        ):
            c_den, b_den = stack.http_post(endpoint, act_body, as_subject=False)
            self.assertEqual(c_den, 403, f"Expected 403 on {endpoint}:{act_body}")
            self.assertEqual(b_den["reason_code"], "FORBIDDEN_ACTOR_SIDE")
        self.assertEqual(_snapshot_tree(jb_root), snap_forbid)

        # Day 01: Ignite mainline with unshared private monologue canary
        priv_canaries = (
            "JB_PRIV_MAINLINE_MONO_8801",
            "JB_PRIV_SLIP_MONO_8802",
            "JB_PRIV_SHEET_NOTE_8803",
            "JB_PRIV_TERR_BOX_8804",
            "JB_PRIV_TERR_PEEK_8805",
            "JB_PRIV_CORNER_INT_8806",
            "JB_PRIV_CORNER_PEEK_8807",
            "JB_PRIV_GROVE_NOTE_8808",
        )
        stack.set_time(_iso(days[0], "09:30"))
        r_ig = stack.phone_life_update(
            "v04_elastic_play",
            {
                "action": "ignite_desire_mainline",
                "theme_id": "sourdough_herb_baking",
                "saved_reserve_jpy": 2500,
                "target_reserve_jpy": 3800,
                "private_monologue_cn": priv_canaries[0],
                "monologue_shared": False,
            },
            operation_key="jb-d01-ignite",
        )
        self.assertTrue(r_ig["ok"], r_ig)

        # Day 04: Divergent Slip-Up path lowers reserve & adjusts mood/grit with 0 frustration_debt!
        stack.set_time(_iso(days[3], "16:20"))
        r_slip = stack.phone_life_update(
            "v04_elastic_play",
            {
                "action": "arbitrate_temptation_collision",
                "resolution_mode": "slip_up",
                "craving_text": "烤栗子豆乳塔与桂花热茶",
                "temptation_cost_jpy": 620,
                "craving_intensity": 0.9,
                "private_monologue_cn": priv_canaries[1],
                "monologue_shared": False,
            },
            operation_key="jb-d04-slip-up",
        )
        self.assertTrue(r_slip["ok"], r_slip)
        slip_rcpt = r_slip["result"]["action_receipt"]
        self.assertEqual(slip_rcpt["outcome"], "slip_up")
        self.assertEqual(slip_rcpt["saved_reserve_jpy"], 1880)
        self.assertEqual(slip_rcpt["reserve_delta_jpy"], -620)
        self.assertEqual(slip_rcpt["frustration_debt"], 0)
        self.assertIsInstance(slip_rcpt["mood_tension"], (int, float))
        self.assertIsInstance(slip_rcpt["grit_level"], (int, float))

        # Days 07-18: Advance through Act 2 -> Act 3 (private sheet) -> Act 4 (strict private_nook!)
        for d_idx, act_payload in (
            (6, {"action": "advance_desire_arc_step", "step_note_cn": "请教面包铺林姨揉面火候"}),
            (8, {"action": "advance_desire_arc_step", "rivalry_stance": "craft_challenge"}),
            (10, {"action": "advance_desire_arc_step", "step_note_cn": "气温骤降酵种迟缓进入瓶颈"}),
        ):
            stack.set_time(_iso(days[d_idx], "14:00"))
            stack.phone_life_update(
                "v04_elastic_play", act_payload, operation_key=f"jb-step-d{d_idx}"
            )

        stack.set_time(_iso(days[11], "20:00"))
        stack.phone_life_update(
            "v04_elastic_play",
            {
                "action": "log_subject_crumpled_sheet",
                "disposal_kind": "wastebasket",
                "project_label_cn": "乡村欧包配方试算纸",
                "private_note_cn": priv_canaries[2],
                "shared": False,
            },
            operation_key="jb-d12-sheet-priv",
        )

        stack.set_time(_iso(days[14], "15:00"))
        stack.phone_life_update(
            "v04_elastic_play",
            {
                "action": "advance_desire_arc_step",
                "recovery_action": "breakthrough",
                "territory_mode": "private_nook",
                "private_corner_secret_cn": priv_canaries[3],
                "invited_peek_note_cn": priv_canaries[4],
                "monologue_shared": False,
            },
            operation_key="jb-d15-act4-priv",
        )

        stack.set_time(_iso(days[16], "16:30"))
        stack.phone_life_update(
            "v04_elastic_play",
            {
                "action": "unlock_subject_creative_corner",
                "corner_title_cn": "暖柜旁起种暗格",
                "micro_zone": "window_sill",
                "visibility_mode": "private_nook",
                "public_exterior_cn": "窗台棉布底下盖着发酵罐",
                "private_interior_note_cn": priv_canaries[5],
                "invited_peek_hint_cn": priv_canaries[6],
            },
            operation_key="jb-d17-corner-priv",
        )

        stack.set_time(_iso(days[18], "17:00"))
        stack.phone_life_update(
            "v04_neighborhood",
            {
                "action": "record_secret_grove_desire_witness",
                "glint_kind": "hidden_stone_cache",
                "territory_mode": "private_nook",
                "carried_kind": "book",
                "note_cn": priv_canaries[7],
            },
            operation_key="jb-d19-grove-priv",
        )

        # Days 20-30 clock ticks verify stability over full 30 days
        for d_idx in (22, 26, 29):
            t_tick = _iso(days[d_idx], "18:30")
            stack.set_time(t_tick)
            rep_t = nyairo_day.run_v03_background_clock_tick(jb_root, now_iso=t_tick)
            self.assertTrue(rep_t["ok"])
            self.assertEqual(rep_t["llm_calls"], 0)

        t_end = _iso(days[29], "19:30")
        stack.set_time(t_end)
        snap_ro = _snapshot_tree(jb_root)

        # Partner HTTP GET views + lived_context_bridge MUST redact ALL 8 private canaries (0 writes!)
        partner_blobs: list[str] = []
        subject_blobs: list[str] = []
        for ep in ("/api/phone/v05/inner-spark", "/api/phone/v05/home-craft", "/api/phone/v05/living-town"):
            cp_code, cp_body = stack.http_get(ep, as_subject=False)
            cs_code, cs_body = stack.http_get(ep, as_subject=True)
            self.assertEqual(cp_code, 200, ep)
            self.assertEqual(cs_code, 200, ep)
            partner_blobs.append(json.dumps(cp_body, ensure_ascii=False))
            subject_blobs.append(json.dumps(cs_body, ensure_ascii=False))

        bridge_partner_line = ctx_bridge.project_desire_mainline_context_zero_write(
            jb_root, include_private=False, now_iso=t_end
        )
        cfg_partner = {
            "day_root": str(jb_root),
            "viewer_side": "partner",
            "phone": {"profile_home": str(jb_root), "private_artifacts": False},
        }
        cfg_subj = {
            "day_root": str(jb_root),
            "phone": {"profile_home": str(jb_root), "private_artifacts": True},
        }
        cfg_small = {
            "day_root": str(jb_root),
            "model": "qwen2.5:7b",
            "phone": {"profile_home": str(jb_root), "private_artifacts": True},
        }
        ctx_partner = ctx_bridge.build_lived_context(jb_root, cfg_partner, "最近发酵怎么样", now_iso=t_end)
        ctx_subj = ctx_bridge.build_lived_context(jb_root, cfg_subj, "最近发酵怎么样", now_iso=t_end)
        bd_small = ctx_bridge.measure_context_budget_breakdown(jb_root, cfg_small, "最近发酵怎么样", now_iso=t_end)
        self.assertEqual(_snapshot_tree(jb_root), snap_ro)

        combined_subject = "\n".join(subject_blobs)
        for canary in priv_canaries:
            self.assertIn(canary, combined_subject, f"Subject lost {canary}")
            self.assertNotIn(canary, "\n".join(partner_blobs), f"HTTP partner leaked {canary}")
            self.assertNotIn(canary, bridge_partner_line, f"Bridge line leaked {canary}")
            self.assertNotIn(canary, ctx_partner, f"Partner lived_context leaked {canary}")

        self.assertLessEqual(len(ctx_subj), ctx_bridge.MAX_LIVED_CONTEXT_CHARS)
        self.assertLessEqual(len(ctx_partner), ctx_bridge.MAX_LIVED_CONTEXT_CHARS)
        self.assertTrue(bd_small["small_model_carrier"])
        self.assertEqual(bd_small["effective_max_chars"], ctx_bridge.SMALL_MODEL_CONTEXT_CHARS)
        self.assertLessEqual(bd_small["total_chars"], ctx_bridge.SMALL_MODEL_CONTEXT_CHARS)
        self.assertTrue(bd_small["within_budget"])

        # Anti-spoil check on routine -> llm_planner prompts under private_nook
        st_rt = routine._default_state(_dt(days[29], "19:30"))
        safe_ctx = routine._build_safe_llm_context(st_rt, _dt(days[29], "19:30"), jb_root)
        checked = llm_planner.anti_spoil_check_daily_context(safe_ctx)
        _, usr_p = llm_planner._build_plan_prompts(checked)
        for canary in priv_canaries:
            self.assertNotIn(canary, usr_p)

    def test_04a_forget_barrier_entities_and_fail_closed_cross_surface(self) -> None:
        root = Path(self.tmp) / "forget_entity_ws"
        root.mkdir(parents=True, exist_ok=True)
        t0 = _iso("2026-10-15", "12:00")

        ig = v06_ml.ignite_desire_mainline(
            root, theme_id="botanical_sketchbook", now_iso=t0
        )
        long_id = ig["open_drawer"]["long_aspiration"]["id"]
        v06_ml.arbitrate_temptation_collision(root, resolution_mode="restraint", now_iso=_iso("2026-10-15", "12:30"))
        v06_ml.advance_desire_arc_step(root, now_iso=_iso("2026-10-15", "13:00"))
        v06_ml.advance_desire_arc_step(root, rivalry_stance="craft_challenge", now_iso=_iso("2026-10-15", "13:30"))
        v06_ml.advance_desire_arc_step(root, now_iso=_iso("2026-10-15", "14:00"))
        b4 = v06_ml.advance_desire_arc_step(
            root,
            recovery_action="breakthrough",
            territory_mode="shared_open",
            shared_territory_note_cn="FORGET_TERR_CANARY_901",
            now_iso=_iso("2026-10-15", "14:30"),
        )
        self.assertEqual(b4["current_act"], "act_4_secret_exploration_and_territory")
        st_ml, _, _ = v06_ml.read_desire_mainline_state_zero_write(root)
        terr_id = st_ml["current_season"]["territory"]["territory_id"]

        _, town_res = town_view.handle_v05_living_town_action(
            root,
            {
                "action": "record_secret_grove_desire_witness",
                "desire_id": long_id,
                "glint_kind": "grove_lantern",
                "territory_mode": "shared_open",
                "note_cn": "FORGET_GROVE_CANARY_902",
            },
            has_subject_capability=True,
            now_iso=_iso("2026-10-15", "15:00"),
        )
        self.assertEqual(len(town_res["desire_witnesses"]["secret_grove_witnesses"]), 1)

        _, hl_res = craft_view.handle_v05_home_craft_action(
            root,
            {
                "action": "mint_act5_commemorative_heirloom",
                "title_cn": "FORGET_HEIRLOOM_CANARY_903",
                "display_zone": "entryway_shelf",
                "season_index": 1,
                "desire_id": long_id,
            },
            has_subject_capability=False,
            now_iso=_iso("2026-10-15", "16:00"),
        )
        hl_id = hl_res["act5_commemorative_heirlooms"][0]["heirloom_id"]

        # Forget entity IDs explicitly -> hidden across all 5 surfaces with 0 writes
        st_fg, _ = rlf_mod.execute_explicit_forget(
            root,
            source_ids=[long_id, terr_id, hl_id],
            operation_id="op-fg-entities",
            now_iso=_iso("2026-10-15", "17:00"),
        )
        self.assertEqual(st_fg, 200)
        snap_fg = _snapshot_tree(root)

        wd_fg = world_director.evaluate_desire_reactive_beats_zero_write(
            root,
            desire_snapshot={"active": True, "active_act": "act_4_secret_exploration_and_territory", "desire_id": long_id},
            now_iso=_iso("2026-10-15", "17:05"),
            weather="clear",
            is_quiet_day=False,
        )
        self.assertEqual(wd_fg["beats"], [])
        _, lt_fg = town_view.read_v05_living_town_view(root, has_subject_capability=True, now_iso=_iso("2026-10-15", "17:05"))
        _, hc_fg = craft_view.read_v05_home_craft_view(root, has_subject_capability=True, now_iso=_iso("2026-10-15", "17:05"))
        _, is_fg = spark_view.read_v05_inner_spark_view(root, has_subject_capability=True, now_iso=_iso("2026-10-15", "17:05"))
        br_fg = ctx_bridge.project_desire_mainline_context_zero_write(root, include_private=True, now_iso=_iso("2026-10-15", "17:05"))
        self.assertEqual(_snapshot_tree(root), snap_fg)

        self.assertNotIn("FORGET_GROVE_CANARY_902", json.dumps(lt_fg["desire_witnesses"], ensure_ascii=False))
        self.assertEqual(hc_fg["act5_commemorative_heirlooms"], [])
        self.assertNotIn("FORGET_HEIRLOOM_CANARY_903", json.dumps(hc_fg["act5_commemorative_heirlooms"], ensure_ascii=False))
        self.assertNotIn("FORGET_TERR_CANARY_901", json.dumps(is_fg, ensure_ascii=False))
        self.assertNotIn("FORGET_HEIRLOOM_CANARY_903", br_fg)
        self.assertNotIn("FORGET_TERR_CANARY_901", br_fg)

        # Corrupt RLF fails closed on all 5 surfaces with zero writes
        rlf_path = root.joinpath(*rlf_mod.STATE_REL_PATH)
        rlf_path.write_text("{corrupt_rlf_ledger", encoding="utf-8")
        snap_corr = _snapshot_tree(root)
        wd_fc = world_director.evaluate_desire_reactive_beats_zero_write(
            root, now_iso=_iso("2026-10-15", "17:10"), weather="clear", is_quiet_day=False
        )
        self.assertTrue(wd_fc["barrier_fail_closed"])
        self.assertEqual(wd_fc["beats"], [])
        _, lt_fc = town_view.read_v05_living_town_view(root, has_subject_capability=True, now_iso=_iso("2026-10-15", "17:10"))
        _, hc_fc = craft_view.read_v05_home_craft_view(root, has_subject_capability=True, now_iso=_iso("2026-10-15", "17:10"))
        _, is_fc = spark_view.read_v05_inner_spark_view(root, has_subject_capability=True, now_iso=_iso("2026-10-15", "17:10"))
        self.assertTrue(lt_fc["desire_witnesses"]["barrier_fail_closed"])
        self.assertTrue(hc_fc["barrier_fail_closed"])
        self.assertFalse(is_fc["desire_mainline"]["active"])
        self.assertIsNone(is_fc["desire_mainline"]["current_season"])
        self.assertEqual(is_fc["desires"]["items"], [])
        self.assertEqual(ctx_bridge.project_desire_mainline_context_zero_write(root, include_private=True), "")
        self.assertEqual(_snapshot_tree(root), snap_corr)

    def test_04b_forget_barrier_forgotten_keeper_cross_surface(self) -> None:
        """Forgetting keeper regular_id ('uncle_zhou') must hide that keeper across all 5 surfaces."""
        root = Path(self.tmp) / "forget_keeper_ws"
        root.mkdir(parents=True, exist_ok=True)
        t0 = _iso("2026-10-16", "10:00")

        v06_ml.ignite_desire_mainline(root, theme_id="botanical_sketchbook", keeper_id="uncle_zhou", now_iso=t0)
        v06_ml.arbitrate_temptation_collision(root, resolution_mode="restraint", now_iso=_iso("2026-10-16", "10:10"))
        v06_ml.advance_desire_arc_step(root, step_note_cn="去旧书铺请教周叔", now_iso=_iso("2026-10-16", "10:20"))
        town_view.handle_v05_living_town_action(
            root,
            {
                "action": "attempt_keeper_desire_challenge",
                "regular_id": "uncle_zhou",
                "challenge_mode": "swap_offer",
                "swap_item_ref": "woodcut_exlibris",
                "operation_key": "fg-k-swap",
            },
            has_subject_capability=False,
            now_iso=_iso("2026-10-16", "10:30"),
        )
        craft_view.handle_v05_home_craft_action(
            root,
            {"action": "log_subject_crumpled_sheet", "disposal_kind": "wastebasket", "project_label_cn": "草木手绘志"},
            has_subject_capability=True,
            now_iso=_iso("2026-10-16", "10:40"),
        )

        st_fg, _ = rlf_mod.execute_explicit_forget(
            root, source_ids=["uncle_zhou"], operation_id="op-fg-keeper-zhou", now_iso=_iso("2026-10-16", "11:00")
        )
        self.assertEqual(st_fg, 200)
        snap_fg = _snapshot_tree(root)

        # 1) world_director
        wd_res = world_director.evaluate_desire_reactive_beats_zero_write(
            root, now_iso=_iso("2026-10-16", "11:05"), weather="clear", is_quiet_day=False
        )
        self.assertEqual(wd_res["beats"], [])

        # 2) living_town_view
        _, lt_res = town_view.read_v05_living_town_view(root, has_subject_capability=True, now_iso=_iso("2026-10-16", "11:05"))
        lt_blob = json.dumps(lt_res, ensure_ascii=False)
        self.assertNotIn("uncle_zhou", lt_blob)
        self.assertNotIn("旧书铺周叔", lt_blob)

        # 3) home_craft_view
        _, hc_res = craft_view.read_v05_home_craft_view(root, has_subject_capability=True, now_iso=_iso("2026-10-16", "11:05"))
        hc_blob = json.dumps(hc_res, ensure_ascii=False)
        self.assertNotIn("uncle_zhou", hc_blob)
        self.assertNotIn("旧书铺周叔", hc_blob)

        # 4) inner_spark_view (strict check: forgotten keeper must not leak inside keeper_link)
        _, is_res = spark_view.read_v05_inner_spark_view(root, has_subject_capability=True, now_iso=_iso("2026-10-16", "11:05"))
        self.assertEqual(_snapshot_tree(root), snap_fg)
        is_blob = json.dumps(is_res, ensure_ascii=False)
        self.assertNotIn("uncle_zhou", is_blob)
        self.assertNotIn("旧书铺周叔", is_blob)

    def test_04c_forget_barrier_forgotten_keeper_lived_context_bridge(self) -> None:
        """Forgetting keeper regular_id ('uncle_zhou') must hide that keeper in lived_context_bridge."""
        root = Path(self.tmp) / "forget_keeper_bridge_ws"
        root.mkdir(parents=True, exist_ok=True)
        t0 = _iso("2026-10-16", "10:00")

        v06_ml.ignite_desire_mainline(root, theme_id="botanical_sketchbook", keeper_id="uncle_zhou", now_iso=t0)
        v06_ml.arbitrate_temptation_collision(root, resolution_mode="restraint", now_iso=_iso("2026-10-16", "10:10"))
        v06_ml.advance_desire_arc_step(root, step_note_cn="去旧书铺看看", now_iso=_iso("2026-10-16", "10:20"))
        st_fg, _ = rlf_mod.execute_explicit_forget(
            root, source_ids=["uncle_zhou"], operation_id="op-fg-keeper-bridge", now_iso=_iso("2026-10-16", "11:00")
        )
        self.assertEqual(st_fg, 200)
        snap_fg = _snapshot_tree(root)

        br_line = ctx_bridge.project_desire_mainline_context_zero_write(root, include_private=True, now_iso=_iso("2026-10-16", "11:05"))
        ctx_full = ctx_bridge.build_lived_context(
            root,
            {"day_root": str(root), "phone": {"profile_home": str(root), "private_artifacts": True}},
            "接下来去哪",
            now_iso=_iso("2026-10-16", "11:05"),
        )
        self.assertEqual(_snapshot_tree(root), snap_fg)
        self.assertNotIn("uncle_zhou", br_line)
        self.assertNotIn("旧书铺周叔", br_line)
        self.assertNotIn("旧书铺周叔", ctx_full)

    def test_04d_forget_barrier_secret_grove_visit_provenance_leak(self) -> None:
        """Forgetting desire_id must also redact derived ground_strata.grove_visits notes in living-town."""
        root = Path(self.tmp) / "forget_grove_visit_ws"
        root.mkdir(parents=True, exist_ok=True)
        t0 = _iso("2026-10-16", "12:00")
        ig = v06_ml.ignite_desire_mainline(root, theme_id="botanical_sketchbook", now_iso=t0)
        long_id = ig["open_drawer"]["long_aspiration"]["id"]
        _, town_res = town_view.handle_v05_living_town_action(
            root,
            {
                "action": "record_secret_grove_desire_witness",
                "desire_id": long_id,
                "glint_kind": "grove_lantern",
                "territory_mode": "shared_open",
                "note_cn": "FORGET_GROVE_VISIT_CANARY_904",
            },
            has_subject_capability=True,
            now_iso=_iso("2026-10-16", "12:15"),
        )
        witness_id = town_res["action_receipt"]["witness_id"]
        st_fg, _ = rlf_mod.execute_explicit_forget(
            root,
            source_ids=[long_id, witness_id],
            operation_id="op-fg-grove-visit",
            now_iso=_iso("2026-10-16", "12:30"),
        )
        self.assertEqual(st_fg, 200)
        snap_fg = _snapshot_tree(root)
        _, lt_fg = town_view.read_v05_living_town_view(
            root, has_subject_capability=True, now_iso=_iso("2026-10-16", "12:35")
        )
        self.assertEqual(_snapshot_tree(root), snap_fg)
        self.assertNotIn("FORGET_GROVE_VISIT_CANARY_904", json.dumps(lt_fg, ensure_ascii=False))

    def test_04e_forget_barrier_heirloom_patina_provenance_leak(self) -> None:
        """Forgetting heirloom_id / desire_id must also redact promoted object_patina entry in home-craft."""
        root = Path(self.tmp) / "forget_heirloom_patina_ws"
        root.mkdir(parents=True, exist_ok=True)
        t0 = _iso("2026-10-16", "13:00")
        ig = v06_ml.ignite_desire_mainline(root, theme_id="botanical_sketchbook", now_iso=t0)
        long_id = ig["open_drawer"]["long_aspiration"]["id"]
        _, hl_res = craft_view.handle_v05_home_craft_action(
            root,
            {
                "action": "mint_act5_commemorative_heirloom",
                "title_cn": "FORGET_HEIRLOOM_PATINA_905",
                "display_zone": "entryway_shelf",
                "season_index": 1,
                "desire_id": long_id,
            },
            has_subject_capability=False,
            now_iso=_iso("2026-10-16", "13:15"),
        )
        hl_id = hl_res["act5_commemorative_heirlooms"][0]["heirloom_id"]
        st_fg, _ = rlf_mod.execute_explicit_forget(
            root,
            source_ids=[long_id, hl_id],
            operation_id="op-fg-heirloom-patina",
            now_iso=_iso("2026-10-16", "13:30"),
        )
        self.assertEqual(st_fg, 200)
        snap_fg = _snapshot_tree(root)
        _, hc_fg = craft_view.read_v05_home_craft_view(
            root, has_subject_capability=True, now_iso=_iso("2026-10-16", "13:35")
        )
        self.assertEqual(_snapshot_tree(root), snap_fg)
        self.assertNotIn("FORGET_HEIRLOOM_PATINA_905", json.dumps(hc_fg, ensure_ascii=False))

    def test_05_test_file_hygiene(self) -> None:
        self_path = Path(__file__).resolve()
        raw = self_path.read_bytes()
        self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), "BOM found")
        self.assertNotIn(b"\r", raw, "CR/CRLF found")
        text = raw.decode("utf-8")
        so_chars = [ch for ch in text if unicodedata.category(ch) == "So"]
        self.assertEqual(so_chars, [], f"unicode.So chars found: {so_chars[:5]!r}")
        for tok in FORBIDDEN_PRONOUN_TOKENS:
            self.assertNotIn(tok, text, f"Forbidden pronoun token {tok!r} found")
        for tok in FORBIDDEN_CJK_NON_VEG:
            self.assertNotIn(tok, text, f"Forbidden CJK non-plant token {tok!r} found")
        lowered = text.lower()
        for tok in FORBIDDEN_EN_NON_VEG:
            self.assertNotIn(tok, lowered, f"Forbidden EN non-plant token {tok!r} found")


if __name__ == "__main__":
    unittest.main()
