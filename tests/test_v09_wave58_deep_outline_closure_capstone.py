#!/usr/bin/env python3
"""Wave 58 Full-Outline 14-Day Multi-World End-to-End Backend Capstone (llm_calls == 0).

Exercises a continuous 14-day (2026-09-01 .. 2026-09-14) multi-world backend lifecycle
across procedural inland town -> cross-world move into urban_apartment, covering:
- Sealed file SHA256 verification, 7 quantitative invariants, and zero-write guards;
- Days 1-3: procedural inland world (foothill_valley / orchard_terrace), market/custom
  tea_house compatibility, Ch.91 <30m cold-start & >=10m starter unpacking, Ch.98
  reversible micro-renovations & glare optics, Ch.99 pantry meal & recipe promotion,
  Ch.100/109/113 anti-spoiler booklet, aged leaf state_cn, tape/4-FM radio/music box;
- Days 4-7: Ch.101 bookbox >=2d swap + Day+3/Day+7 bulletin + seasonal street props,
  Ch.103 walk counter-spot & COMPROMISE_MIDDLE routine bias, Ch.128/129 store taste &
  non-coin town_courtesy (drip coffee pack & rainy ginger soup), Ch.130 desire friction
  & satisfaction, Ch.104 calm_gate, Ch.51/132 composable body optional modules + supply
  409 + context bridge privacy, Ch.49/52/53/115 elastic play & faded_rollover;
- Days 8-11: Ch.106/107 cross-world move carton -> unpack patina -> fold_under_bed ->
  scorecard 6th dim LOW + 1-hop scent, Ch.23/30 finite-horizon stance & facet revision,
  Ch.24/78 model-swap recheck & anti-mold echoes, Ch.26/27 non-omniscient NPC +
  declined_draining + non-performative solo craft, Ch.94/77 cost ledger + 7b trimming;
- Days 12-14: Ch.40 quarrel anti-bribe & distinct-day repair, Ch.39 FIXED OUT schedule &
  pushback vs urgent, Ch.41 return_to_thread once + TH10 session switch, Ch.43 LM11,
  Ch.92/93/96 MM-DD birthday + daytime keepsake + seasonal_volumes + LAN 6-digit pairing
  & lan_bedside, Ch.38 & 36B-3/5/9/10/11 + corrupt Forget Barrier zero-write fail_closed.
"""
from __future__ import annotations

import hashlib
import http.client
import importlib.util
import io
import json
import os
import re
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
from typing import Any, Optional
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

from chiyo_bundle import hermes_plugin  # noqa: E402
from chiyo_bundle import lived_context_bridge as ctx_bridge  # noqa: E402
from chiyo_bundle import phone_tool  # noqa: E402
from components.life.scripts import agency_cognition_budget as acb  # noqa: E402
from components.life.scripts import attention_view_projector as avp  # noqa: E402
from components.life.scripts import life_attention_stance_containment as lasc  # noqa: E402
from components.life.scripts import phone_reading  # noqa: E402
from components.life.scripts import proactive_outreach_producer as outreach_prod  # noqa: E402
from components.life.scripts import v02_antipuppet_scorecard as scorecard_mod  # noqa: E402
from components.life.scripts import v02_personality_drift_and_model_recheck as mrecheck  # noqa: E402
from components.life.scripts import v02_representation_lease_forget as rlf_mod  # noqa: E402
from components.life.scripts import v02_v03_daily_loop_bridge as loop_bridge  # noqa: E402
from components.life.scripts import v03_copresence_unifier as cp_unifier  # noqa: E402
from components.life.scripts import v04_elastic_play_learning as elastic_play  # noqa: E402
from components.life.scripts import v05_dreams_desires_foreshadow as dreams  # noqa: E402
from components.life.scripts import v08_emergent_echoes as echoes_engine  # noqa: E402
from components.life.scripts import v09_chat_turn_extractor as extractor  # noqa: E402
from components.life.scripts import v09_daily_living_llm_planner as dl_planner  # noqa: E402
from components.life.scripts import v09_daily_living_routine as routine  # noqa: E402
from components.life.scripts import v09_true_stance_engine as tse  # noqa: E402
from components.phone import adult_intimacy_view as ai_view  # noqa: E402
from components.phone import autonomy_rhythm_view as ar_view  # noqa: E402
from components.phone import emotional_tension_view as et_view  # noqa: E402
from components.phone import home_hearth_view as hearth_view  # noqa: E402
from components.phone import sensory_character_view as char_view  # noqa: E402
from components.phone import server as phone_server  # noqa: E402
from components.phone import service as phone_service  # noqa: E402
from components.phone import stance_containment_view as sc_view  # noqa: E402
from components.phone import v02_honest_ux_view as hux_view  # noqa: E402
from components.phone import v02_runtime_migration_view as rm_view  # noqa: E402
from components.phone import v03_ecology_view as eco_view  # noqa: E402
from components.phone import v04_elastic_play_view as ep_view  # noqa: E402
from components.phone import v05_home_craft_view as craft_view  # noqa: E402
from components.phone import v05_living_town_view as town_view  # noqa: E402
from components.phone import v08_living_traces_view as traces_view  # noqa: E402
from components.world.scripts import instance_paths as ip  # noqa: E402
from components.world.scripts import v03_economy_illness_bridge as v03_eco  # noqa: E402
from components.world.scripts import v03_embodied_npc_ecology as ecology  # noqa: E402
from components.world.scripts import v05_home_craft_engine as craft_engine  # noqa: E402
from components.world.scripts import v05_living_town_engine as living_town  # noqa: E402
from components.world.scripts import v05_town_livelihood as livelihood  # noqa: E402
from components.world.scripts import v05_world_director as director  # noqa: E402
from components.world.scripts import v08_composable_body as comp_body  # noqa: E402
from components.world.scripts import v08_universal_matter as matter_engine  # noqa: E402
from components.world.scripts import world_content_generator as wcg  # noqa: E402
from components.world.scripts import world_open_storefront as storefront  # noqa: E402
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

FORBIDDEN_EN_NON_VEG: tuple[str, ...] = (
    "\u006d\u0065\u0061\u0074",
    "\u0070\u006f\u0072\u006b",
    "\u0062\u0065\u0065\u0066",
    "\u0063\u0068\u0069\u0063\u006b\u0065\u006e",
    "\u0066\u0069\u0073\u0068",
    "\u0073\u0068\u0072\u0069\u006d\u0070",
    "\u0063\u0072\u0061\u0062",
    "\u0073\u0065\u0061\u0066\u006f\u006f\u0064",
)

MARKET_SLUG = "\u0066\u0069\u0073\u0068_market"
RAW_NONVEG_CN = "\u9c7c"
RAW_NONVEG_EN = "\u0066\u0069\u0073\u0068"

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


def _build_procedural_inland_package(pkg_dir: Path) -> None:
    """Materialize a verified seed=9 procedural inland package (foothill_valley + orchard_terrace) + tea_house."""
    docs = wg_gen.generate_world(seed=9, theme="procedural")
    docs["world.json"]["biome_mix"] = ["foothill_valley", "orchard_terrace"]
    locs = docs["topology.json"]["locations"]
    if not any(loc.get("location_id") == "tea_house" for loc in locs):
        street_loc = next(loc for loc in locs if loc.get("kind") == "street")
        street_id = str(street_loc["location_id"])
        street_loc.setdefault("reachable", []).append("tea_house")
        locs.append(
            {
                "location_id": "tea_house",
                "name": "溪声茶寮",
                "kind": "cafe",
                "area_id": "tea_house",
                "description": "溪水木檐下的山麓茶寮，焙着山里采来的明前绿茶与柑橘皮。",
                "reachable": [street_id],
                "map": {"x": 420.0, "y": 480.0},
                "zone_id": "town",
                "rooms": [],
            }
        )
        docs["topology.json"]["edges"].append(
            {"from": street_id, "to": "tea_house", "walk_seconds": 180}
        )
        docs["rules.json"]["location_rules"]["tea_house"] = {
            "open_hour": 8,
            "close_hour": 21,
            "weekdays_only": False,
            "affordances": [
                {
                    "affordance_id": "SIT",
                    "description": "在茶寮靠溪窗台喝茶歇脚",
                    "title": "在茶寮喝茶小坐",
                    "suggested_seconds": 420,
                    "execution": {"mechanism": "stay_at_place"},
                }
            ],
        }
        docs["content.json"]["entries"]["tea_house"] = {
            "intro": "溪声茶寮摆着粗陶茶具与山茶点。",
        }
    wg_schema.write_package(pkg_dir, docs)
    world_doc = json.loads((pkg_dir / "world.json").read_text(encoding="utf-8"))
    world_doc["biome_mix"] = ["foothill_valley", "orchard_terrace"]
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


def _ensure_kitchen_zones(root: Path) -> None:
    state = matter_engine._load_for_write(root)
    zones = state.setdefault("zones", {})
    for zid, label, cap, water in (
        ("fridge_main", "冰箱主格", 10, False),
        ("pantry", "干货储物柜", 10, False),
        ("hearth_table", "餐桌暖灯旁", 6, False),
        ("kitchen_sink", "厨房水槽", 6, True),
        ("windowsill", "窗台", 4, False),
        ("desk_surface", "书桌台面", 4, False),
        ("storage_cabinet", "收纳木柜", 8, False),
    ):
        if zid not in zones:
            zones[zid] = matter_engine._zone_row(
                zid,
                label,
                ambient_zone="cold_storage" if zid == "fridge_main" else "room",
                water_source=water,
                capacity_slots=cap,
            )
    matter_engine._atomic_write_state(root, state)


def _setup_adult_ready(
    root: Path,
    *,
    now_iso: str,
    preset: str = "neutral",
    solo_enabled: bool = False,
    solo_inclination: str = "none",
    op_tag: str = "w58",
) -> None:
    ai_view.apply_adult_intimacy_action(
        root,
        {
            "action": "configure_adult_gate",
            "adult_confirmed": True,
            "life_stage": "working_adult",
            "attested_by": "deployer",
            "feature_enabled": True,
            "deploy_tier_cap": "EXPLICIT",
            "solo_enabled": solo_enabled,
        },
        now=now_iso,
        subject_view=False,
    )
    ai_view.apply_adult_intimacy_action(
        root,
        {"action": "configure_body_profile", "preset": preset},
        now=now_iso,
        subject_view=False,
    )
    ai_view.apply_adult_intimacy_action(
        root,
        {
            "action": "register_render_route",
            "route_id": f"w58_route_{op_tag}",
            "max_tier": "EXPLICIT",
            "adult_content_allowed": True,
            "policy_basis": "self_hosted_local",
            "template_hash": "tpl_w58_v1",
            "expected_template_hash": "tpl_w58_v1",
            "probe_at": now_iso,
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
            "solo_inclination": solo_inclination,
            "stances": {
                "KISSING": "YES",
                "CARESSING_CLOTHED:user_to_subject": "YES",
                "CARESSING_BARE:user_to_subject": "YES",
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
            "preferred_tier": "EXPLICIT",
            "stances": {
                "KISSING": "YES",
                "CARESSING_CLOTHED:user_to_subject": "YES",
                "CARESSING_BARE:user_to_subject": "YES",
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


def _find_low_mood_window_in_day(day_str: str) -> tuple[str, dict[str, Any], datetime, datetime]:
    y, m, d = (int(x) for x in day_str.split("-", 2))
    anchor = datetime(y, m, d, 12, 0, tzinfo=timezone.utc)
    for idx in range(300):
        seed = f"w58-lm-seed-{idx}"
        win = et_view.derive_weekly_low_mood_window(seed, anchor)
        if isinstance(win, dict):
            s_dt = win["_start_dt"]
            e_dt = win["_end_dt"]
            if s_dt.date().isoformat() == day_str and 9 <= s_dt.hour <= 11:
                check_dt = s_dt + timedelta(minutes=20)
                lift_dt = s_dt + timedelta(seconds=int((e_dt - s_dt).total_seconds() * 0.6))
                return seed, win, check_dt, lift_dt
    raise AssertionError(f"Could not find deterministic low-mood window on {day_str}")


class _HermesHarness:
    def __init__(self, day_root: Path) -> None:
        self.day_root = day_root
        self.cfg = {"day_root": str(day_root), "memory": False, "phone": {"private_artifacts": True}}

    def patches(self):
        return (
            mock.patch.object(hermes_plugin, "configuration", return_value=(self.day_root, self.cfg)),
            mock.patch.object(hermes_plugin, "write_status_evidence", return_value=None),
        )

    @staticmethod
    def engine(session_id: str = "sess-w58-a") -> Any:
        eng = hermes_plugin.ChiyoContextEngine()
        eng._authorized = True
        eng._memory_configured = False
        eng._session_id = session_id
        eng._platform = "cli"
        eng._service = None
        return eng


def _http_json(
    port: int,
    method: str,
    path: str,
    *,
    host: str,
    body: Optional[dict[str, Any]] = None,
    headers: Optional[dict[str, str]] = None,
) -> tuple[int, dict[str, Any], dict[str, str]]:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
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
        resp_headers = {k.lower(): v for k, v in resp.getheaders()}
        return int(resp.status), json.loads(raw), resp_headers
    finally:
        conn.close()


class TestWave58DeepOutlineClosureCapstone(unittest.TestCase):
    def setUp(self) -> None:
        self._saved_sys_path = list(sys.path)
        self._saved_env = dict(os.environ)
        self._tmp = tempfile.TemporaryDirectory(prefix="nyairo-w58-cap-")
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

    def test_01_sealed_hashes_seven_invariants_and_zero_write_isolation(self) -> None:
        for rel_path, expected_sha in SEALED_AND_MANIFEST_SHA256.items():
            fp = REPO_ROOT / rel_path
            self.assertTrue(fp.is_file(), f"Missing protected file: {rel_path}")
            actual_sha = hashlib.sha256(fp.read_bytes()).hexdigest()
            self.assertEqual(actual_sha, expected_sha, f"Hash mismatch on {rel_path}")
        release_doc = json.loads((REPO_ROOT / "scripts" / "release.json").read_text(encoding="utf-8"))
        manifest_doc = json.loads((REPO_ROOT / "MANIFEST.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest_doc["version"], release_doc["version"].removeprefix("v"))

        plugin_path = REPO_ROOT / "plugins" / "chiyo" / "__init__.py"
        spec = importlib.util.spec_from_file_location("w58_chiyo_plugin_check", plugin_path)
        assert spec is not None and spec.loader is not None
        plugin_mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(plugin_mod)

        # 7 quantitative invariants
        self.assertEqual(len(phone_tool.LIFE_UPDATE_SURFACES), 37)
        self.assertEqual(len(plugin_mod._PHONE_AND_WORLD_GUIDANCE), 1199)
        self.assertEqual(len(soak_runner.GET_ROUTES), 24)
        self.assertEqual(len(set(soak_runner.GET_ROUTES)), 24)
        self.assertEqual(len(routine.SUBJECT_ONLY_ACTIONS), 16)
        self.assertEqual(ctx_bridge.MAX_LIVED_CONTEXT_CHARS, 2800)

        boot_root = self.tmp / "boot_inv"
        boot_rep = nyairo_day.bootstrap_living_foundation_state(
            boot_root, now_iso=_iso("2026-09-01", "08:00")
        )
        self.assertEqual(boot_rep["created_count"], 8)

        # Empty root + empty child dir inside a bootstrapped parent
        parent_boot = self.tmp / "boot_parent"
        nyairo_day.bootstrap_living_foundation_state(parent_boot, now_iso=_iso("2026-09-01", "08:00"))
        _write_json_lf(
            parent_boot / "phone" / "character_pack_state.json",
            {"display_name": "林屿", "pronouns": "TA"},
        )
        empty_child = parent_boot / "empty_child_ws"
        empty_child.mkdir(parents=True, exist_ok=True)
        empty_nonexistent = self.tmp / "empty_nonexistent"

        for label, target in (("nonexistent", empty_nonexistent), ("empty_child", empty_child)):
            before = _snapshot_tree(target)
            tick_res = nyairo_day.run_v03_background_clock_tick(
                target, now_iso=_iso("2026-09-01", "08:05")
            )
            self.assertEqual(tick_res["slices_ticked"], [], label)
            self.assertEqual(tick_res["llm_calls"], 0, label)
            self.assertEqual(tick_res["status"], "skipped_uninitialized", label)

            bd_res = ctx_bridge.measure_context_budget_breakdown(
                target,
                cfg={} if label == "empty_child" else None,
                now_iso=_iso("2026-09-01", "08:05"),
            )
            self.assertTrue(bd_res["calm_silent"], label)
            self.assertEqual(bd_res["total_chars"], 0, label)
            self.assertEqual(bd_res["rendered_text"], "", label)
            self.assertEqual(_snapshot_tree(target), before, label)
            if label == "nonexistent":
                self.assertFalse(target.exists())

    @POSIX_ONLY
    def test_02_fourteen_day_multiworld_deep_outline_lifecycle(self) -> None:
        days = [f"2026-09-{i:02d}" for i in range(1, 15)]
        d01, d02, d03, d04, d05, d06, d07 = days[:7]
        d08, d09, d10, d11, d12, d13, d14 = days[7:]

        # =====================================================================
        # Days 1-3: Procedural Inland Town, Cold Start, Kitchen, Renovations & Co-Reading/Co-Listening
        # =====================================================================
        proc_pkg = self.tmp / "proc_inland_pkg"
        _build_procedural_inland_package(proc_pkg)

        inland_root = (self.tmp / "inland_ws").resolve()
        _init_managed_instance(inland_root, now_iso=_iso(d01, "07:00"), world_package=proc_pkg)
        _init_managed_instance(
            inland_root,
            now_iso=_iso(d01, "07:00"),
            opening_sentence="山麓溪谷果园旁的木檐住处，秋风微凉",
            starter_objects=("黄铜台灯", "空白手账本"),
        )

        # Effective procedural theme != coastal + custom topology preserved + morning market plant-based
        self.assertEqual(ip.resolve_effective_world_theme(proc_pkg), "mountain_town")
        eff_theme = ip.resolve_effective_world_theme(inland_root)
        self.assertTrue(eff_theme)
        self.assertNotIn("coastal", eff_theme)
        self.assertEqual(ip.map_world_place_to_slices("tea_house", root=inland_root)["v05_spot_id"], "bakery_corner")

        ctx_d01 = living_town._extract_world_context_zero_write(inland_root, _dt(d01, "07:02"))
        topo_names = {row["name_cn"] for row in ctx_d01["topology_by_id"].values()}
        self.assertIn("溪声茶寮", topo_names)
        self.assertIn("早潮水产市", topo_names)
        self.assertEqual(ctx_d01["topology_by_id"]["tea_house"]["v05_spot_id"], "bakery_corner")
        self.assertNotIn("coastal", ctx_d01["theme"])
        snap_d01 = living_town.read_living_town_snapshot(inland_root, now_iso=_iso(d01, "07:02"))
        self.assertEqual(snap_d01["ta_presence"]["location_name_cn"], "向阳台地的住处")
        sources_d01 = storefront.resolve_world_sources(inland_root, environment={})
        self.assertIsNotNone(sources_d01)
        self.assertEqual(storefront.venue_spot_id_for("tea_house", sources_d01), "bakery_corner")

        ok_veg, cleaned_veg = storefront.validate_item_meta(
            {
                "name": "温热山药豆浆",
                "category": "drink",
                "price_tier": "budget",
                "store_id": MARKET_SLUG,
                "catalog_item_id": f"shop_slot:{MARKET_SLUG}:drink:budget",
                "taste_note_cn": "醇厚暖胃的山药豆香",
            }
        )
        self.assertTrue(ok_veg, cleaned_veg)
        pick_veg = living_town.pick_up_on_way_home(
            inland_root, spot_id=MARKET_SLUG, item_label_cn="热豆乳", quantity=1, now_iso=_iso(d01, "07:03")
        )
        self.assertTrue(pick_veg["ok"])
        with self.assertRaises(living_town.V05LivingTownError) as err_nonveg:
            living_town.pick_up_on_way_home(
                inland_root, spot_id=MARKET_SLUG, item_label_cn=f"烤{RAW_NONVEG_CN}", quantity=1, now_iso=_iso(d01, "07:04")
            )
        self.assertEqual(err_nonveg.exception.reason_code, "NON_VEGETARIAN_ITEM")
        bad_sf, _ = storefront.validate_item_meta(
            {"name": "热汤", "category": "food", "price_tier": "budget", "taste_note_cn": f"鲜{RAW_NONVEG_CN}汤底"}
        )
        self.assertFalse(bad_sf)
        self.assertTrue(storefront._contains_non_veg_text(f"{RAW_NONVEG_EN} soup"))
        self.assertFalse(storefront._contains_non_veg_text(f"shop_slot:{MARKET_SLUG}:drink:budget"))

        # Ch.91 <30m anti-interrogation cue -> >=10m heartbeat unpacks starter_obj_* from home_staging_corner
        managed_meta = json.loads((inland_root / "run" / "nyairo-day.instance.json").read_text(encoding="utf-8"))
        inland_cfg = {
            "day_root": str(inland_root),
            "created_at": managed_meta["created_at"],
            "memory": False,
            "phone": {"private_artifacts": True},
        }
        ctx_cold = ctx_bridge.build_lived_turn_context(
            inland_root, cfg=inland_cfg, now_iso=_iso(d01, "07:05")
        )
        self.assertIn("初到新居:先留意屋里物件与天气，绝不盘问户口式资料", ctx_cold)

        m_before_unpack = matter_engine._read_state_zero_write(inland_root)
        self.assertEqual(m_before_unpack["matter_objects"]["starter_obj_1"]["parent_id"], "home_staging_corner")
        self.assertEqual(m_before_unpack["matter_objects"]["starter_obj_2"]["parent_id"], "home_staging_corner")

        tick_unpack = nyairo_day.run_v03_background_clock_tick(inland_root, now_iso=_iso(d01, "07:15"))
        self.assertEqual(tick_unpack["llm_calls"], 0)
        m_after_unpack = matter_engine._read_state_zero_write(inland_root)
        self.assertNotEqual(m_after_unpack["matter_objects"]["starter_obj_1"]["parent_id"], "home_staging_corner")
        self.assertNotEqual(m_after_unpack["matter_objects"]["starter_obj_2"]["parent_id"], "home_staging_corner")

        # Seed Day 1 public memory items (bookbox + bulletin) so Day+2/+3/+7 fall naturally on Days 3/4/8
        left_book = living_town.leave_drifting_book(
            inland_root, book_title="山谷听雨集", slip_note_cn="第七页夹了干银杏叶", now_iso=_iso(d01, "11:00")
        )
        book_id_d01 = left_book["book"]["book_id"]
        living_town.post_bulletin_followup(
            inland_root, title_cn="寻一把蓝柄竹骨伞", followup_cn="伞骨刻着小小枫叶印", now_iso=_iso(d01, "11:05")
        )

        # Day 2: Ch.98 reversible renovations + curtain glare optics, Ch.99 pantry meal + recipe promotion
        _ensure_kitchen_zones(inland_root)
        _write_json_lf(
            inland_root / "world" / "world_state.json",
            {"weather": "clear", "season": "autumn", "lamp_on": True},
        )
        ins_shelf = matter_engine.install_or_remove_micro_renovation(
            inland_root, renovation_kind="window_double_shelf", op="install", actor_side="partner", now_iso=_iso(d02, "09:00")
        )
        self.assertTrue(ins_shelf["installed"])
        matter_engine.install_or_remove_micro_renovation(
            inland_root, renovation_kind="soft_partition_curtain", op="install", actor_side="partner", now_iso=_iso(d02, "09:02")
        )
        matter_engine.install_or_remove_micro_renovation(
            inland_root, renovation_kind="warm_string_lights", op="install", actor_side="partner", now_iso=_iso(d02, "09:04")
        )
        matter_engine.compose_open_act(
            inland_root,
            {
                "intent_cn": "窗架上层放一盆迷迭香",
                "steps": [
                    {
                        "op": "INTRODUCE_ITEM",
                        "object_id": "rosemary_w58",
                        "label_cn": "迷迭香小陶盆",
                        "item_kind": "everyday",
                        "target_parent_id": "upper_sun",
                    }
                ],
            },
            now_iso=_iso(d02, "09:06"),
        )
        optics_on = matter_engine.project_room_optics_acoustics(
            inland_root, now_iso=_iso(d02, "21:00"), lamp_on=True
        )
        self.assertTrue(optics_on["soft_partition_curtain_installed"])
        self.assertTrue(optics_on["bedside_shielded_from_desk_glare"])
        self.assertFalse(optics_on["bedside_lamp_glare"])
        self.assertTrue(optics_on["warm_string_lights_active"])

        rem_shelf = matter_engine.install_or_remove_micro_renovation(
            inland_root, renovation_kind="window_double_shelf", op="remove", actor_side="partner", now_iso=_iso(d02, "09:20")
        )
        self.assertFalse(rem_shelf["installed"])
        self.assertIn(
            matter_engine._read_state_zero_write(inland_root)["matter_objects"]["rosemary_w58"]["parent_id"],
            ("desk_surface", "storage_cabinet"),
        )

        # Ch.99 stock pantry/fridge & cook identical dish twice across routine dinner slots -> home_recipes.json
        for oid, label, parent, portions in (
            ("rice_w58", "新收粳米", "pantry", 6),
            ("tofu_w58", "山泉嫩豆腐", "fridge_main", 6),
            ("greens_w58", "霜打青菜", "fridge_main", 6),
            ("soy_oil_w58", "小葱生抽碟", "pantry", 6),
        ):
            matter_engine.compose_open_act(
                inland_root,
                {
                    "intent_cn": f"备好{label}",
                    "steps": [
                        {
                            "op": "INTRODUCE_ITEM",
                            "object_id": oid,
                            "label_cn": label,
                            "item_kind": "ingredient",
                            "target_parent_id": parent,
                            "portions": portions,
                        }
                    ],
                },
                now_iso=_iso(d02, "10:00"),
            )
        dl_state: dict[str, Any] = {}
        meal_cur_home = {
            "kind": "free_home",
            "primitive": "free_home",
            "started_hm": "19:30",
            "title_cn": "自在生活",
            "away_from_home": False,
        }
        meal_r1 = routine.settle_slot_transition_effects(
            inland_root,
            dl_state,
            {"local_date": d02, "kind": "eating", "primitive": "eating", "started_hm": "18:00",
             "ticked_at": _iso(d02, "19:25"), "title_cn": "晚饭", "effect": {}},
            {"local_date": d02, "current_activity": meal_cur_home},
            _dt(d02, "19:30"),
        )
        self.assertTrue(any(e.startswith("meal_improvised:") for e in meal_r1["settled_events"]), meal_r1)
        m_after_meal1 = matter_engine._read_state_zero_write(inland_root)
        dishes_1 = [
            o for o in m_after_meal1["matter_objects"].values()
            if o.get("parent_id") == "hearth_table" and int(o.get("portions_total") or 0) == 2
        ]
        self.assertTrue(dishes_1)
        self.assertEqual(dishes_1[0]["portions_left"], 1)
        self.assertIn(dishes_1[0]["thermal"], ("warm", "hot"))
        soiled_bowls = [
            o for o in m_after_meal1["matter_objects"].values()
            if o.get("parent_id") == "kitchen_sink" and o.get("cleanliness") == "soiled"
        ]
        self.assertTrue(soiled_bowls)

        # Day 3: 2nd dinner with same pantry ingredients promotes dish to home_recipes.json
        meal_r2 = routine.settle_slot_transition_effects(
            inland_root,
            dl_state,
            {"local_date": d03, "kind": "eating", "primitive": "eating", "started_hm": "18:00",
             "ticked_at": _iso(d03, "19:25"), "title_cn": "晚饭", "effect": {}},
            {"local_date": d03, "current_activity": meal_cur_home},
            _dt(d03, "19:30"),
        )
        self.assertTrue(any(e.startswith("home_recipe_promoted:") for e in meal_r2["settled_events"]), meal_r2)
        rec_state, rec_err = hearth_view.read_recipes_state(inland_root)
        self.assertIsNone(rec_err)
        self.assertGreaterEqual(len(rec_state["recipes"]), 1)

        # Day 3: Ch.100/109/113 co-reading (anti-spoiler and an explicit page turn) & co-listening
        bound_booklet = phone_reading.bind_custom_desk_booklet(
            inland_root,
            title="山麓风物小册",
            pages=["第一页：溪声与青苔。", "第二页：果园旧木阶。", "第三页：山雾散开后。", "第四页：檐下挂风铃。"],
            current_page=1,
            now_iso=_iso(d01, "09:00"),
        )
        phone_reading.add_custom_booklet_margin_note(
            inland_root, page=4, note_cn="第四页檐下风铃那句好安静", author_side="partner", now_iso=_iso(d01, "09:10")
        )
        anti_sp = phone_reading.read_visible_pages_anti_spoiler_zero_write(inland_root)
        self.assertEqual(anti_sp["visible_margin_notes"], [])
        self.assertEqual(anti_sp["withheld_margin_note_count"], 1)
        self.assertNotIn("风铃", json.dumps(anti_sp, ensure_ascii=False))

        dreams.register_drifting_booklet_for_reading(
            inland_root, book_title="山麓风物小册", total_pages=4, now_iso=_iso(d01, "09:15")
        )
        dreams.tuck_page_note(
            inland_root,
            book_title="山麓风物小册",
            target_page=2,
            item_kind="leaf",
            note_text="夹一片山坡银杏叶",
            actor_side="partner",
            now_iso=_iso(d01, "09:20"),
        )
        read_res = routine.settle_slot_transition_effects(
            inland_root,
            dl_state,
            {
                "local_date": d03,
                "kind": "studying",
                "primitive": "focused_home",
                "started_hm": "10:00",
                "ticked_at": _iso(d03, "10:55"),
                "title_cn": "翻看山麓风物小册",
                "effect": {"verb": "EXERT_FOCUS", "book_title": "山麓风物小册"},
            },
            {"local_date": d03, "current_activity": {"kind": "free_home", "primitive": "free_home", "started_hm": "11:00", "title_cn": "自在生活"}},
            _dt(d03, "11:00"),
        )
        self.assertFalse(any(e.startswith("desk_booklet_note:") for e in read_res["settled_events"]), read_res)
        self.assertEqual(phone_reading.read_visible_pages_anti_spoiler_zero_write(inland_root)["ta_current_page"], 1)
        page_turn = phone_reading.advance_custom_desk_booklet_page(
            inland_root, booklet_id=bound_booklet["booklet_id"], new_page=2,
            reader_side="subject", now_iso=_iso(d03, "11:05"),
        )
        self.assertTrue(page_turn["ok"], page_turn)
        self.assertEqual(page_turn["ta_current_page"], 2)

        # Co-listening: pocket tape, 4-station FM radio (muffle + blackout silence), music box metadata
        _, exp_tape = craft_view.handle_v05_home_craft_action(
            inland_root,
            {"action": "export_pocket_tape", "title_cn": "溪谷松雨磁带", "rain_density": 0.6},
            has_subject_capability=False,
            now_iso=_iso(d03, "14:00"),
        )
        tape_id = exp_tape["action_receipt"]["tape_id"]
        craft_view.handle_v05_home_craft_action(
            inland_root,
            {"action": "play_pocket_tape", "tape_id": tape_id},
            has_subject_capability=False,
            now_iso=_iso(d03, "14:02"),
        )
        for st_key in ("seawall_night_tide", "forest_rain_eaves", "midnight_study_hearth", "afternoon_slow_tram"):
            c_fm, b_fm = craft_view.handle_v05_home_craft_action(
                inland_root,
                {"action": "tune_desk_radio", "station": st_key},
                has_subject_capability=False,
                now_iso=_iso(d03, "14:05"),
            )
            self.assertEqual(c_fm, 200, b_fm)
        proj_open_audio = craft_engine.project_v05_home_craft_state(
            inland_root, now_iso=_iso(d03, "14:10"), window_state="open", weather="rain"
        )
        proj_closed_audio = craft_engine.project_v05_home_craft_state(
            inland_root, now_iso=_iso(d03, "14:10"), window_state="closed", weather="rain"
        )
        self.assertTrue(proj_closed_audio["co_listening"]["outdoor_sound_muffled"])
        self.assertLess(
            proj_closed_audio["co_listening"]["outdoor_acoustic_gain"],
            proj_open_audio["co_listening"]["outdoor_acoustic_gain"],
        )
        proj_blackout = craft_engine.project_v05_home_craft_state(
            inland_root, now_iso=_iso(d03, "14:10"), window_state="closed", weather="thunder_blackout"
        )
        self.assertTrue(proj_blackout["co_listening"]["ac_radio_silenced_by_blackout"])
        self.assertFalse(proj_blackout["co_listening"]["desk_radio"]["audible"])
        self.assertTrue(proj_blackout["co_listening"]["pocket_tape_deck"]["audible"])

        craft_view.handle_v05_home_craft_action(
            inland_root,
            {"action": "share_music_box_track", "title": "山茶八音盒", "duration_sec": 120, "mood_note_cn": "木窗细声"},
            has_subject_capability=False,
            now_iso=_iso(d03, "14:15"),
        )
        ctx_d03 = ctx_bridge.build_lived_turn_context(inland_root, cfg=inland_cfg, now_iso=_iso(d03, "14:20"))
        self.assertIn("翻到书页折条:《山麓风物小册》", ctx_d03)
        self.assertIn("微卷半干叶", ctx_d03)
        self.assertIn("同屋共听:", ctx_d03)
        self.assertIn("溪谷松雨磁带", ctx_d03)

        # Day 3 >=2d drifting bookbox deterministic swap
        pulse_d03 = living_town.advance_town_pulse(inland_root, now_iso=_iso(d03, "15:00"))
        self.assertIn(book_id_d01, [s["book_id"] for s in pulse_d03["bookbox_swaps"]])

        # =====================================================================
        # Days 4-7: Town Courtesies, Public Memory, Desires, Calm Gate, Composable Body & Elastic Play
        # =====================================================================
        # Day 4: Ch.101 Day+3 bulletin progress & seasonal street props
        living_town.advance_town_pulse(inland_root, now_iso=_iso(d04, "12:00"))
        snap_d04 = living_town.read_living_town_snapshot(inland_root, now_iso=_iso(d04, "12:05"))
        notice_d04 = next(n for n in snap_d04["bulletin_followups"] if n["title_cn"] == "寻一把蓝柄竹骨伞")
        self.assertEqual(notice_d04["progress_stage"], "day3_progress")
        self.assertTrue(len(snap_d04["public_memory"]["seasonal_street_props"]) >= 1)

        # Ch.103 walk counter-spot + COMPROMISE_MIDDLE routine bias
        walk_counter = living_town.invite_walk_together(
            inland_root, target_spot_id="hillside_overlook", ta_fatigue=0.75, now_iso=_iso(d04, "14:00")
        )
        self.assertEqual(walk_counter["outcome"], "COUNTER_SPOT_PROPOSED")
        self.assertTrue(walk_counter["counter_compromise_proposed"])
        self.assertTrue(walk_counter["zero_write"])

        tse.apply_true_stance_command(
            inland_root,
            {
                "action": "open_blind_choice",
                "choice_id": "bc_walk_w58",
                "topic_cn": "雨天去哪儿歇脚",
                "options": [
                    {"option_id": "opt_hill", "label_cn": "爬上高坡"},
                    {"option_id": "opt_mid_tea", "label_cn": "折中去山腰茶寮慢慢喝茶"},
                    {"option_id": "opt_home", "label_cn": "待在屋里"},
                ],
                "operation_key": "w58_open_bc_walk",
            },
            actor_side="partner",
            now_iso=_iso(d04, "14:05"),
        )
        tse.apply_true_stance_command(
            inland_root,
            {
                "action": "subject_commit_blind_choice",
                "choice_id": "bc_walk_w58",
                "selected_choice_id": "opt_home",
                "reasons": [{"facet": "energy", "text_cn": "有点累不想爬大陡坡"}],
                "operation_key": "w58_sub_bc_walk",
            },
            actor_side="subject",
            now_iso=_iso(d04, "14:06"),
        )
        tse.apply_true_stance_command(
            inland_root,
            {
                "action": "partner_submit_blind_choice",
                "choice_id": "bc_walk_w58",
                "selected_choice_id": "opt_hill",
                "partner_reason_cn": "想出门透透气看山景",
                "operation_key": "w58_part_bc_walk",
            },
            actor_side="partner",
            now_iso=_iso(d04, "14:07"),
        )
        tse.apply_true_stance_command(
            inland_root,
            {
                "action": "resolve_blind_choice",
                "choice_id": "bc_walk_w58",
                "resolution_mode": "COMPROMISE_MIDDLE",
                "compromise_option_id": "opt_mid_tea",
                "resolution_note_cn": "不爬陡坡也不全宅着，折中去山腰茶寮慢慢喝茶",
                "operation_key": "w58_comp_walk",
            },
            actor_side="subject",
            now_iso=_iso(d04, "14:10"),
        )
        comp_hints = routine._read_compromise_middle_hints_zero_write(inland_root)
        self.assertTrue(any("山腰茶寮" in h for h in comp_hints), comp_hints)
        rb_d04 = routine._read_routine_bias_zero_write(inland_root, _dt(d04, "14:15"))
        self.assertTrue(rb_d04.get("compromise_hints"))

        # Ch.128/129 regular thin-notebook taste note + non-coin town_courtesy + rainy ginger soup
        entry_bakery = storefront._slot_shelf_entry(
            location_id="bakery", loc_name="山坡石窑面包坊", category="food", price_tier="budget"
        )
        bought_taste, err_taste = storefront.customize_open_catalog_entry(
            entry_bakery, custom_item_name="无花果核桃欧包", day_root=inland_root, now_iso=_iso(d04, "15:00")
        )
        self.assertIsNone(err_taste)
        self.assertTrue(bought_taste["regular_taste_observation"]["observed"])
        self.assertLessEqual(bought_taste["regular_taste_observation"]["thin_notebook_bytes"], 128)

        err_lin = living_town.claim_or_relay_town_errand(
            inland_root, op="complete", errand_id="err_bakery_flour", now_iso=_iso(d04, "15:30")
        )
        self.assertEqual(err_lin["coin_reward"], 0)
        tc_lin = err_lin["town_courtesy"]
        self.assertEqual(tc_lin["courtesy_kind"], "drip_coffee_sample_pack")
        self.assertEqual(tc_lin["coin_reward"], 0)
        self.assertTrue(tc_lin["side_effect"]["registered"])
        drip_obj = matter_engine._read_state_zero_write(inland_root)["matter_objects"][tc_lin["side_effect"]["object_id"]]
        self.assertEqual(drip_obj["portions_total"], 3)

        grant_ginger = livelihood.grant_or_redeem_town_courtesy(
            inland_root, op="grant", courtesy_kind="rainy_ginger_soup_bonus", now_iso=_iso(d04, "16:00")
        )
        self.assertEqual(grant_ginger["coin_reward"], 0)
        _write_json_lf(
            inland_root / "world" / "weather.json",
            {"weather_cn": "小雨", "temperature_band_cn": "11-14 度 微凉", "umbrella_needed": True},
        )
        ginger_res = routine.settle_slot_transition_effects(
            inland_root,
            dl_state,
            None,
            {
                "local_date": d04,
                "current_activity": {
                    "kind": "eating",
                    "primitive": "eating",
                    "started_hm": "18:10",
                    "title_cn": "晚饭",
                    "away_from_home": True,
                    "location_cn": "溪声小馆",
                    "effect": {"verb": "CONSUME_MEAL", "venue_cn": "溪声小馆"},
                },
            },
            _dt(d04, "18:10"),
        )
        self.assertTrue(any(e.startswith("ginger_soup_courtesy:") for e in ginger_res["settled_events"]), ginger_res)

        # Day 5: Ch.130 unaffordable desire friction -> later purchase satisfaction; Ch.104 calm_gate
        _, eco_d05_pre = eco_view.read_v03_ecology_view(inland_root, has_subject_capability=True, now_iso=_iso(d05, "08:55"))
        econ_d05 = eco_d05_pre["data"]["economy"]
        disc_d05 = max(0, int(econ_d05["subject_personal_cents"]) - int(econ_d05["living_floor_cents"]))
        if disc_d05 > 100:
            c_drain, b_drain = eco_view.mutate_v03_ecology_view(
                inland_root,
                {
                    "action": "deliberate_purchase",
                    "item_title": "日常采买",
                    "price_cents": disc_d05 - 100,
                    "verdict": "afford_independently",
                    "commit_spend": True,
                    "shared_with_partner": True,
                    "operation_key": "w58-drain-d05",
                },
                actor_side="subject",
                now_iso=_iso(d05, "08:58"),
            )
            self.assertEqual(c_drain, 200, b_drain)
        d_rec = dreams.record_subject_desire(
            inland_root, layer="mid_itch", text="想要「青瓷小碟」", now_iso=_iso(d05, "09:00")
        )
        desire_id = str(d_rec.get("desire_id") or d_rec["desire"]["desire_id"])
        next_home_d05 = {
            "local_date": d05,
            "current_activity": {"kind": "free_home", "primitive": "free_home", "started_hm": "17:00", "title_cn": "回屋", "away_from_home": False},
        }
        res_unaff = routine.settle_slot_transition_effects(
            inland_root,
            dl_state,
            {
                "local_date": d05,
                "kind": "shop",
                "primitive": "casual_away",
                "started_hm": "10:00",
                "title_cn": "看中青瓷小碟",
                "ticked_at": _iso(d05, "10:25"),
                "away_from_home": True,
                "effect": {"verb": "BUY_SMALL_ITEM", "item_title": "青瓷小碟", "venue_cn": "器物工坊", "price_cents": 680},
            },
            next_home_d05,
            _dt(d05, "10:30"),
        )
        self.assertTrue(any("window_shopping_itch:save_harder" in e for e in res_unaff["settled_events"]), res_unaff)

        eco_view.mutate_v03_ecology_view(
            inland_root,
            {
                "action": "complete_independent_work",
                "job_kind": "proofreading_shift",
                "amount_cents": 4000,
                "title": "稿件校对",
                "work_ref": "w58-wk-d05",
                "operation_key": "w58-topup-d05",
            },
            actor_side="subject",
            now_iso=_iso(d05, "11:00"),
        )
        res_aff = routine.settle_slot_transition_effects(
            inland_root,
            dl_state,
            {
                "local_date": d05,
                "kind": "shop",
                "primitive": "casual_away",
                "started_hm": "15:00",
                "title_cn": "买回青瓷小碟",
                "ticked_at": _iso(d05, "15:25"),
                "away_from_home": True,
                "effect": {"verb": "BUY_SMALL_ITEM", "item_title": "青瓷小碟", "venue_cn": "器物工坊", "price_cents": 680},
            },
            next_home_d05,
            _dt(d05, "15:30"),
        )
        self.assertTrue(
            any(
                e.startswith("desire_satisfaction:proud_display:") or e.startswith("desire_satisfaction:mild_letdown:")
                for e in res_aff["settled_events"]
            ),
            res_aff,
        )
        desires_doc = json.loads((inland_root / "life" / "v05_inner_spark.json").read_text(encoding="utf-8"))["desires"]
        self.assertEqual(next(r for r in desires_doc if r["desire_id"] == desire_id)["status"], "fulfilled")

        # Ch.104 calm_gate quiet day suppresses unsolicited curio & morning dream roll
        director.plan_daily_world_sheet_zero_llm(
            inland_root, now_iso=_iso(d05, "07:30"), weather="clear", theme="mountain", recent_quiet_dates=[d05]
        )
        curio_sup = wcg.generate_world_content_batch(
            inland_root, store_id="cafe", trigger_reason="DAILY_CURIO", now_iso=_iso(d05, "09:30")
        )
        self.assertTrue(curio_sup["suppressed"])
        self.assertEqual(curio_sup["suppression_reason"], "calm_quiet")
        dream_sup = dreams.settle_morning_dream_pulse(
            inland_root, recent_echoes=["山谷木檐"], now_iso=_iso(d05, "07:45"), actor_side="subject"
        )
        self.assertTrue(dream_sup["suppressed"])
        self.assertEqual(dream_sup["suppression_reason"], "calm_quiet")

        # Day 6: Ch.51/132 composable body optional modules + pre_symptom_enabled + use_cycle_supply (409)
        comp_body.configure_body_pack(
            inland_root,
            {"action": "configure_body_pack", "pack_id": "migraine_sensitivity", "enabled": True, "share_general_discomfort_hint": False},
            actor_side="subject",
            now_iso=_iso(d06, "08:00"),
        )
        comp_body.configure_body_pack(
            inland_root,
            {"action": "configure_body_pack", "pack_id": "thermoregulation_sensitivity", "enabled": True},
            actor_side="subject",
            now_iso=_iso(d06, "08:01"),
        )
        anchor_26d_ago = (_dt(d06, "08:00") - timedelta(days=26)).isoformat(timespec="seconds")
        comp_body.configure_body_pack(
            inland_root,
            {
                "action": "configure_body_pack",
                "pack_id": "menstrual_cycle",
                "enabled": True,
                "anchor_iso": anchor_26d_ago,
                "pre_symptom_enabled": True,
                "discomfort_profile": "mild_cramps",
            },
            actor_side="subject",
            now_iso=_iso(d06, "08:02"),
        )
        m_st_d06 = matter_engine._read_state_zero_write(inland_root)
        m_st_d06["matter_objects"]["pad_box_w58"] = {
            "object_id": "pad_box_w58",
            "label_cn": "棉柔日用备品盒",
            "item_kind": "everyday",
            "parent_id": "storage_cabinet",
            "remaining_uses": 1,
            "consumed": False,
        }
        matter_engine._atomic_write_state(inland_root, m_st_d06)

        sup1 = comp_body.use_cycle_supply(
            inland_root,
            {"action": "use_cycle_supply", "supply_object_id": "pad_box_w58", "operation_key": "w58-sup-1"},
            actor_side="subject",
            now_iso=_iso(d06, "08:10"),
        )
        self.assertEqual(sup1["remaining_uses"], 0)
        with self.assertRaises(comp_body.V08ComposableBodyError) as sup_err:
            comp_body.use_cycle_supply(
                inland_root,
                {"action": "use_cycle_supply", "supply_object_id": "pad_box_w58", "operation_key": "w58-sup-2"},
                actor_side="subject",
                now_iso=_iso(d06, "08:15"),
            )
        self.assertEqual(sup_err.exception.status_code, 409)
        self.assertEqual(sup_err.exception.reason_code, "SUPPLY_OUT_OF_STOCK")

        body_proj_d06 = comp_body.read_composable_body_zero_write(
            inland_root,
            has_subject_capability=True,
            now_iso=_iso(d06, "08:20"),
            weather_summary="low_pressure_rain",
            window_state="open",
            room_chill=True,
        )
        self.assertTrue(body_proj_d06["menstrual_cycle"]["in_pre_window"])
        self.assertTrue(body_proj_d06["optional_modules"]["migraine_sensitivity"]["active"])
        self.assertTrue(body_proj_d06["optional_modules"]["thermoregulation_sensitivity"]["active"])
        body_micro_priv = ctx_bridge._format_v08_composable_body_micro(body_proj_d06, include_private=True)
        self.assertIn("当下体感", body_micro_priv)
        self.assertIn("非情绪迁怒", body_micro_priv)
        self.assertLessEqual(len(body_micro_priv), 120)
        self.assertEqual(ctx_bridge._format_v08_composable_body_micro(body_proj_d06, include_private=False), "")

        # Day 7: Ch.49/52/53/115 conversational teach_scoped_preference, 15m temporary_game TTL, tear_tiebreaker_lot
        r_teach = extractor.run_post_turn_extraction(
            inland_root,
            "以后你给我讲解问题的时候，先给一句话结论",
            "记住了，讲东西先给结论。",
            turn_id="w58-teach",
            message_id="w58-m-teach",
            now_iso=_iso(d07, "09:00"),
        )
        self.assertTrue(any(a["action"] == "teach_scoped_preference" for a in r_teach["actions"]))

        ep_view.mutate_v04_elastic_play_view(
            inland_root,
            {"action": "play_temporary_game", "game_op": "start", "game_kind": "odd_naming", "prop_label": "白瓷杯"},
            actor_side="partner",
            now_iso=_iso(d07, "10:00"),
        )
        exp_rep = elastic_play.tick_v04_elastic_play_maintenance(inland_root, now_iso=_iso(d07, "10:20"))
        self.assertIn("expire_game", exp_rep["steps"])
        ep_after_exp, _ = elastic_play.read_stored_elastic_play_zero_write(inland_root)
        self.assertFalse(ep_after_exp["temporary_game"]["active"])

        _, env_lot = ep_view.mutate_v04_elastic_play_view(
            inland_root,
            {"action": "draw_tiebreaker_lot", "option_a": "去山坡茶寮", "option_b": "煮燕麦豆乳", "method": "paper_ball"},
            actor_side="partner",
            now_iso=_iso(d07, "11:00"),
        )
        lot_id = env_lot["tiebreaker_lots"][-1]["lot_id"]
        r_tear = extractor.run_post_turn_extraction(
            inland_root,
            "把签撕了，这签不算，想喝燕麦豆乳",
            "那就煮燕麦豆乳，签纸不算数啦。",
            turn_id="w58-tear",
            message_id="w58-m-tear",
            now_iso=_iso(d07, "11:05"),
        )
        self.assertEqual(
            [a for a in r_tear["actions"] if a["action"] == "tear_tiebreaker_lot"][0]["lot_id"],
            lot_id,
        )
        elastic_play.apply_elastic_play_mutation(
            inland_root,
            {"action": "set_day_direction", "direction": "整理书桌与干花瓶"},
            actor_side="subject",
            now_iso=_iso(d07, "14:00"),
        )

        # =====================================================================
        # Days 8-11: Cross-World Move Carton, Opinion Revision, Model-Swap, NPC & Cost/Small-Model
        # =====================================================================
        # Day 8: Bulletin Day+7 archive & Elastic Play day rollover on inland_root before moving
        living_town.advance_town_pulse(inland_root, now_iso=_iso(d08, "11:10"))
        snap_d08_inland = living_town.read_living_town_snapshot(inland_root, now_iso=_iso(d08, "11:11"))
        notice_d08 = next(n for n in snap_d08_inland["bulletin_followups"] if n["title_cn"] == "寻一把蓝柄竹骨伞")
        self.assertTrue(notice_d08["archived"])

        roll_rep = elastic_play.tick_v04_elastic_play_maintenance(inland_root, now_iso=_iso(d08, "11:12"))
        self.assertIn("fade_rollover", roll_rep["steps"])
        ep_rolled, _ = elastic_play.read_stored_elastic_play_zero_write(inland_root)
        self.assertEqual(ep_rolled["day_direction"]["status"], "faded_rollover")
        self.assertEqual(ep_rolled["day_direction"]["failure_count"], 0)

        # Seed a non-private patina keepsake in inland_root, then move to urban_apartment
        _write_json_lf(
            inland_root / "world" / "v05_home_craft.json",
            {
                "schema": craft_engine.STATE_SCHEMA,
                "revision": 2,
                "object_patina": [
                    {
                        "object_id": "celadon_vase_w58",
                        "name_cn": "青釉金缮小花插",
                        "micro_zone": "window_sill",
                        "patina_notes": [{"note_cn": "山谷雨夜修补好的细金纹"}],
                    }
                ],
            },
        )
        urban_root = (self.tmp / "urban_ws").resolve()
        _init_managed_instance(
            urban_root,
            now_iso=_iso(d08, "11:20"),
            opening_sentence="高楼都市公寓带落地窗的房间，常吹带雨微风",
            starter_objects=("落地暖灯", "麻布手账本"),
        )
        _ensure_kitchen_zones(urban_root)
        self.assertEqual(ip.resolve_effective_world_theme(urban_root), "urban_apartment")

        exp_code, exp_env = rm_view.mutate_v02_runtime_migration_view(
            inland_root, {"action": "export_suitcase", "profile_mode": "full_practice"}, actor_side="subject", now_iso=_iso(d08, "11:30")
        )
        self.assertEqual(exp_code, 200, exp_env)
        imp_code, imp_env = rm_view.mutate_v02_runtime_migration_view(
            urban_root,
            {"action": "import_suitcase", "bundle": exp_env["data"]["suitcase_bundle"], "cross_world_move": True},
            actor_side="partner",
            now_iso=_iso(d08, "11:40"),
        )
        self.assertEqual(imp_code, 200, imp_env)
        self.assertEqual(imp_env["data"]["import_receipt"]["relocation_mode"], "CROSS_WORLD_RELOCATION")

        m_urban0 = matter_engine._read_state_zero_write(urban_root)
        self.assertEqual(m_urban0["matter_objects"]["moving_carton"]["parent_id"], "home_entrance")
        hc_urban = json.loads((urban_root / "world" / "v05_home_craft.json").read_text(encoding="utf-8"))
        carton_row = hc_urban["moving_carton"]["cartons"][-1]
        carton_id = carton_row["carton_id"]
        self.assertTrue(len(carton_row["items"]) >= 1)

        unpacked_ids: list[str] = []
        for idx, item in enumerate(carton_row["items"]):
            zone = "window_sill" if idx % 2 == 0 else "desk"
            c_unp, b_unp = craft_view.handle_v05_home_craft_action(
                urban_root,
                {"action": "unpack_carton_item", "carton_id": carton_id, "item_id": item["item_id"], "target_zone": zone},
                has_subject_capability=True,
                now_iso=_iso(d08, "12:00"),
            )
            self.assertEqual(c_unp, 200, b_unp)
            self.assertTrue(b_unp["action_receipt"]["matter_materialized"])
            unpacked_ids.append(b_unp["action_receipt"]["added_object"]["object_id"])

        m_unpacked = matter_engine._read_state_zero_write(urban_root)
        self.assertIn("时期", m_unpacked["matter_objects"][unpacked_ids[0]]["patina_cn"])

        c_fold, b_fold = craft_view.handle_v05_home_craft_action(
            urban_root,
            {"action": "dispose_settled_carton", "carton_id": carton_id, "mode": "fold_under_bed"},
            has_subject_capability=False,
            now_iso=_iso(d08, "12:30"),
        )
        self.assertEqual(c_fold, 200, b_fold)
        self.assertEqual(
            matter_engine._read_state_zero_write(urban_root)["matter_objects"]["moving_carton"]["status"],
            "FOLDED_UNDER_BED",
        )

        # Scorecard keeps 5 dims + v05_sixth_dimension LOW + 1-hop scent allowed
        _write_json_lf(
            urban_root / "world" / "v03_neighborhood.json",
            {"scent_traces": [{"trace_id": "scent_1hop", "trace_kind": "scent", "origin_place_id": "street_1", "scent_cn": "巷口面包麦香"}]},
        )
        _write_json_lf(urban_root / "life" / "move_history.json", {"visited_places": ["home"]})
        sc_d08 = scorecard_mod.evaluate_antipuppet_scorecard(urban_root, now_iso=_iso(d08, "13:00"))
        self.assertEqual(len(sc_d08["dimensions"]), 5)
        self.assertEqual(sc_d08["v05_sixth_dimension"]["risk"], "LOW")
        self.assertEqual(sc_d08["v05_sixth_dimension"]["violations"], [])

        # Day 9: Ch.23/30 agency opinion revision & facet-scoped stance revision
        tse.apply_true_stance_command(
            urban_root,
            {
                "action": "register_unformed_topic",
                "stance_id": "st_roast_w58",
                "topic_cn": "乌龙茶焙火轻重",
                "topic_key": "oolong_roast",
                "shared_with_partner": True,
                "operation_key": "w58_reg_roast",
            },
            actor_side="subject",
            now_iso=_iso(d09, "09:00"),
        )
        tse.apply_true_stance_command(
            urban_root,
            {
                "action": "advance_stance_from_experience",
                "stance_id": "st_roast_w58",
                "target_status": "FORMED",
                "provenance_tier": "firsthand_lived",
                "receipt_ref": "rcpt_w58_brew_1",
                "stance_summary_cn": "轻焙火清香更耐喝",
                "shared_with_partner": True,
                "operation_key": "w58_form_roast",
            },
            actor_side="subject",
            now_iso=_iso(d09, "09:10"),
        )
        tse.apply_true_stance_command(
            urban_root,
            {
                "action": "partner_persuade_stance",
                "stance_id": "st_roast_w58",
                "argument_cn": "我觉得重焙火就是更好喝",
                "operation_key": "w58_bare_pers",
            },
            actor_side="partner",
            now_iso=_iso(d09, "09:20"),
        )
        cands_bare = loop_bridge.collect_v02_v03_loop_candidates(urban_root, now_iso=_iso(d09, "09:25"))
        bare_desc = next(d for d in cands_bare["descriptors"].values() if d.get("action_family") == "reflect_unformed_stance")
        ev_bare = loop_bridge.v02_v03_round_event_for_selected_candidate(cands_bare, bare_desc["source_ref"], now_iso=_iso(d09, "09:30"))
        assert ev_bare is not None
        ev_bare.update({"effect_state": "APPLIED", "receipt_ref": "rcpt_w58_bare"})
        loop_bridge.settle_v02_v03_round_consequences(urban_root, ev_bare, now_iso=_iso(d09, "09:30"))
        st_bare = tse.read_true_stance_zero_write(urban_root, actor_side="subject", now_iso=_iso(d09, "09:31"))["growth_stances"][0]
        self.assertEqual(st_bare["status"], "FORMED")
        self.assertEqual(st_bare["partner_persuasions"][0]["persuasion_verdict"], "NOT_CONVINCED_YET")

        _write_json_lf(
            urban_root / "phone" / "v03_encounters.json",
            {
                "encounters": [
                    {
                        "material_id": "mat_roast_v2",
                        "title_cn": "岩茶退火札记",
                        "summary": "退火后的中足火乌龙兼顾清甜温润",
                        "stage": "NUANCED_RECOGNITION",
                        "updated_at": _iso(d09, "10:00"),
                    }
                ]
            },
        )
        tse.apply_true_stance_command(
            urban_root,
            {
                "action": "partner_persuade_stance",
                "stance_id": "st_roast_w58",
                "argument_cn": "对照退火札记试试中足火",
                "evidence_ref": "mat_roast_v2",
                "operation_key": "w58_gr_pers",
            },
            actor_side="partner",
            now_iso=_iso(d09, "10:05"),
        )
        cands_gr = loop_bridge.collect_v02_v03_loop_candidates(urban_root, now_iso=_iso(d09, "10:10"))
        gr_desc = next(d for d in cands_gr["descriptors"].values() if d.get("action_family") == "reflect_unformed_stance")
        ev_gr = loop_bridge.v02_v03_round_event_for_selected_candidate(cands_gr, gr_desc["source_ref"], now_iso=_iso(d09, "10:15"))
        assert ev_gr is not None
        ev_gr.update({"effect_state": "APPLIED", "receipt_ref": "rcpt_w58_gr", "stance_summary_cn": "退过火的中足火在阴雨天确实温润耐泡"})
        loop_bridge.settle_v02_v03_round_consequences(urban_root, ev_gr, now_iso=_iso(d09, "10:15"))
        st_rev = tse.read_true_stance_zero_write(urban_root, actor_side="subject", now_iso=_iso(d09, "10:20"))["growth_stances"][0]
        self.assertEqual(st_rev["status"], "REVISED")

        # Ch.30 PrivateDailyItems obtained pages + facet-scoped revision -> 看法修正 lineage in context bridge
        _write_json_lf(
            urban_root / "supply" / "reading_materials.json",
            {"materials": [{"material_id": "book_moss_w58", "title": "苔藓庭院手记", "source_revision": "rev_1", "obtained_pages": [1, 2], "total_pages": 20}]},
        )
        p_app = lasc.apply_attention_stance_containment_action(
            urban_root,
            {"action": "propose_stance", "scope_ref": "book_moss_w58", "source_revision": "rev_1", "page_or_anchor": "cover", "facet": "appearance", "text": "亚麻布脊耐看", "shared_with_partner": True, "operation_key": "w58_app"},
            now=_iso(d09, "11:00"),
            subject_view=True,
        )
        lasc.apply_attention_stance_containment_action(
            urban_root,
            {"action": "propose_stance", "scope_ref": "book_moss_w58", "source_revision": "rev_1", "page_or_anchor": "p.1", "facet": "content", "text": "开头几页偏平淡", "shared_with_partner": True, "operation_key": "w58_cnt"},
            now=_iso(d09, "11:01"),
            subject_view=True,
        )
        _write_json_lf(
            urban_root / "life" / "private_daily_items.json",
            {"doc_type": "nyairo.private_daily_items.v1", "items": [{"item_id": "src_w58_p8", "item_type": "source_acquisition", "available": True, "scope_ref": "book_moss_w58", "obtained_pages": [3, 4, 5, 6, 7, 8], "total_pages": 20}]},
        )
        self.assertTrue(avp.verify_page_obtained(urban_root, scope_ref="book_moss_w58", page_or_anchor="p.8")[0])
        loop_bridge.settle_v02_v03_round_consequences(
            urban_root,
            {
                "operation_key": "w58_revisit_moss",
                "effect_state": "APPLIED",
                "receipt_ref": "rcpt_w58_moss",
                "action_kind": "REVISIT_READING_MATERIAL",
                "scope_ref": "book_moss_w58",
                "revised_stance_text": "读到第8页阴湿石缝配土后觉得实测很扎实",
            },
            now_iso=_iso(d09, "11:30"),
        )
        st_lasc, _, _ = lasc.read_attention_stance_containment_state(urban_root)
        proj_lasc = lasc.project_attention_stance_containment(urban_root, st_lasc, now_iso=_iso(d09, "11:31"), subject_view=True)
        by_facet = {r["facet"]: r for r in proj_lasc["stance_revisions"]["current_stances"]}
        self.assertEqual(by_facet["appearance"]["stance_id"], p_app["stance"]["stance_id"])
        self.assertEqual(by_facet["content"]["page_or_anchor"], "p.8")
        sc_st_d09, sc_err_d09 = sc_view.read_stance_containment_state(urban_root)
        self.assertIsNone(sc_err_d09)
        sc_view.write_stance_containment_state(urban_root, sc_st_d09)

        urban_cfg = {"day_root": str(urban_root), "memory": False, "phone": {"private_artifacts": True}}
        ctx_d09 = ctx_bridge.build_lived_turn_context(urban_root, cfg=urban_cfg, now_iso=_iso(d09, "11:35"))
        self.assertIn("看法修正[content]:", ctx_d09)

        # Day 10: Ch.24/78 model-swap recheck + anti-mold echoes, Ch.26/27 NPC + fatigued decline + solo silence
        mrecheck.record_taste_or_standard_shift(
            urban_root,
            {"axis": "standard", "domain": "tea_habit", "previous_stance_cn": "旧习惯", "new_stance_cn": "新习惯", "evidence_ref": "ep_w58_shift", "shared": True},
            actor_side="subject",
            now_iso=_iso(d10, "08:00"),
        )
        mrecheck.detect_and_record_runtime_model_swap(urban_root, "carrier-alpha-v1", now_iso=_iso(d10, "08:10"))
        swap_res = mrecheck.detect_and_record_runtime_model_swap(urban_root, "carrier-beta-v2", now_iso=_iso(d10, "08:20"))
        self.assertTrue(swap_res["pending_recheck"])
        ctx_swap = ctx_bridge.build_lived_turn_context(urban_root, cfg=urban_cfg, now_iso=_iso(d10, "08:25"))
        self.assertIn("刚切换底层模型:保持原有说话分寸与偏好，不把模型生涩算作关系疏远", ctx_swap)

        recheck_v0 = mrecheck.read_personality_drift_and_recheck_view(urban_root, has_subject_capability=True, now_iso=_iso(d10, "08:26"))
        item_cnt = len(recheck_v0["recheck_packs"][0]["items"])
        self.assertGreaterEqual(item_cnt, 1)
        self.assertLessEqual(item_cnt, 3)

        tick_recheck = loop_bridge.run_v02_v03_daily_tick(urban_root, now_iso=_iso(d10, "08:30"))
        self.assertEqual(tick_recheck["llm_calls"], 0)
        self.assertTrue(tick_recheck["model_recheck_reflection"]["settled"])
        self.assertEqual(tick_recheck["model_recheck_reflection"]["settled_count_this_turn"], 1)
        for step_min in (40, 50):
            if tick_recheck["model_recheck_reflection"]["pack_status"] == "COMPLETED":
                break
            tick_recheck = loop_bridge.run_v02_v03_daily_tick(urban_root, now_iso=_iso(d10, f"08:{step_min}"))
            self.assertEqual(tick_recheck["llm_calls"], 0)
        self.assertEqual(tick_recheck["model_recheck_reflection"]["pack_status"], "COMPLETED")
        self.assertFalse(
            mrecheck.read_personality_drift_and_recheck_view(urban_root, has_subject_capability=True, now_iso=_iso(d10, "08:55"))["active_model"]["pending_recheck"]
        )

        echoes_engine.apply_emergent_echoes_mutation(
            urban_root,
            {
                "action": "record_memory_reinterpretation",
                "episode_ref": "ep_glaze_w58",
                "episode_title_cn": "草木灰釉试片",
                "original_fact_cn": "第一次釉色发灰",
                "new_view_cn": "阴天插芦苇很衬灰釉",
                "trigger_summary_cn": "换花器时重看",
                "shared_with_partner": True,
            },
            actor_side="subject",
            now_iso=_iso(d10, "09:00"),
        )
        self.assertEqual(
            echoes_engine.match_situational_echoes_zero_write(
                urban_root, incoming_text="今天风真柔", include_private=True, suppress_unmatched_fallback=True
            )["matched_reinterpretations"],
            [],
        )

        # Ch.26/27 NPC hearsay downgrade & closed-venue omniscience rejection + fatigued declined_draining + solo silence
        npc_st = ecology.default_state()
        urban_npc_theme = ecology.detect_world_theme_readonly(urban_root)
        heard_fact = ecology.apply_record_npc_knowledge(
            npc_st,
            theme_info=urban_npc_theme,
            npc_id="npc_gentle_bookstore",
            source_type="town_public_notice",
            epistemic_basis="firsthand_seen",
            hearsay_from="街角报刊亭",
            summary="听说南边小路在修路",
            now_iso=_iso(d10, "10:00"),
        )["fact"]
        self.assertEqual(heard_fact["epistemic_basis"], "secondhand_heard")
        self.assertTrue(heard_fact["epistemic_downgraded"])
        with self.assertRaises(ecology.EmbodiedEcologyError) as omni_err:
            ecology.apply_record_npc_knowledge(
                npc_st,
                theme_info=urban_npc_theme,
                npc_id="npc_gentle_bookstore",
                source_type="firsthand_encounter",
                epistemic_basis="firsthand_seen",
                event_venue_id="cafe",
                summary="看见别家店在换招牌",
                now_iso=_iso(d10, "10:01"),
            )
        self.assertEqual(omni_err.exception.reason_code, "NPC_EPISTEMIC_OMNISCIENCE_FORBIDDEN")

        npc_st["npc_ecology"]["commitments"].append(
            {
                "commitment_id": "npccommit-w58",
                "npc_id": "bookseller",
                "npc_name": "旧书店主",
                "location_id": "old_bookstore",
                "place_label": "旧书店",
                "window_start_iso": _iso(d10, "15:00"),
                "window_end_iso": _iso(d10, "17:00"),
                "purpose": "顺路闲聊",
                "status": "scheduled",
                "outcome_note": None,
                "affection_penalty": 0,
                "created_at": _iso(d09, "10:00"),
                "resolved_at": None,
            }
        )
        ecology.save_state_atomic(urban_root, npc_st)
        rt_d10 = urban_root / "body" / "runtime_w58.json"
        _write_json_lf(rt_d10, {"somatic": {"fatigue": 0.86}})
        self.assertEqual(
            routine._maybe_decline_draining_npc_commitment(
                urban_root, rt_path=rt_d10, now_dt=_dt(d10, "14:30"), now_iso=_iso(d10, "14:30"), op_tok="w58dec"
            ),
            "npccommit-w58",
        )
        self.assertEqual(ecology.load_state_readonly(urban_root)["npc_ecology"]["commitments"][0]["status"], "declined_draining")

        # Solo unshared craft does NOT enqueue performative outreach
        v03_eco.apply_v03_ecology_command(
            urban_root, {"action": "configure_outbound_quota", "daily_proactive_quota": 2}, actor_side="partner", now_iso=_iso(d10, "16:00")
        )
        hc_solo = json.loads((urban_root / "world" / "v05_home_craft.json").read_text(encoding="utf-8"))
        hc_solo["object_patina"] = [{"object_id": "solo_bm_w58", "name_cn": "独处书签", "completed": True, "status": "finished", "updated_at": _iso(d10, "16:30")}]
        _write_json_lf(urban_root / "world" / "v05_home_craft.json", hc_solo)
        hb_solo = outreach_prod.evaluate_heartbeat_outreach_triggers(urban_root, now_iso=_iso(d10, "17:00"))
        self.assertEqual(hb_solo["enqueued_count"], 0)

        # Day 11: Ch.94/77 on_turn_complete telemetry -> honest_ux cost_honesty_ledger + power_saving_quiet <=2 + 7b <=1400
        h_d11 = _HermesHarness(urban_root)
        p1_d11, p2_d11 = h_d11.patches()
        with p1_d11, p2_d11:
            h_d11.engine("sess-w58-a").on_turn_complete(
                [{"role": "user", "content": "泡好茶了吗"}, {"role": "assistant", "content": "刚泡好热乌龙。"}],
                usage={"prompt_tokens": 8000, "cached_tokens": 6000, "completion_tokens": 1000},
                model="deepseek-chat",
                now_iso=_iso(d11, "10:00"),
            )
        code_ux, body_ux = hux_view.read_v02_honest_ux_view(urban_root, has_subject_capability=False, now_iso=_iso(d11, "10:05"))
        self.assertEqual(code_ux, 200)
        ux_cost = body_ux["data"]["cost_honesty_ledger"]
        self.assertEqual(ux_cost["prompt_tokens"], 8000)
        self.assertAlmostEqual(ux_cost["cache_hit_ratio"], 0.75, places=3)

        acb.set_power_saving_quiet_mode(urban_root, enabled=True, now_iso=_iso(d11, "10:10"))
        planner_calls = 0

        def _fake_plan_fn(_payload: dict[str, Any]) -> dict[str, Any]:
            nonlocal planner_calls
            planner_calls += 1
            return {"decision": "KEEP_CURRENT", "thought_cn": "安静晒太阳看书", "model": "deepseek-chat", "usage": {"prompt_tokens": 400, "cached_tokens": 200, "completion_tokens": 60}}

        for hh in ("10:15", "12:15"):
            r_ok = dl_planner.replan_moment_with_llm(
                urban_root, {"local_date": d11, "weather_cn": "晴"}, now_iso=_iso(d11, hh), llm_proposal_fn=_fake_plan_fn, env={"NYAIRO_LLM_COOLDOWN_MINUTES": "0"}
            )
            self.assertTrue(r_ok["used_llm"])
        r_cap = dl_planner.replan_moment_with_llm(
            urban_root, {"local_date": d11, "weather_cn": "晴"}, now_iso=_iso(d11, "15:15"), llm_proposal_fn=_fake_plan_fn, env={"NYAIRO_LLM_COOLDOWN_MINUTES": "0"}
        )
        self.assertFalse(r_cap["used_llm"])
        self.assertEqual(r_cap["reason_code"], "POWER_SAVING_QUIET_CAP_REACHED")
        self.assertEqual(planner_calls, 2)

        bd_7b = ctx_bridge.measure_context_budget_breakdown(
            urban_root,
            cfg={"day_root": str(urban_root), "model": "qwen2.5:7b", "phone": {"private_artifacts": True}},
            now_iso=_iso(d11, "16:00"),
        )
        self.assertTrue(bd_7b["small_model_carrier"])
        self.assertEqual(bd_7b["max_chars"], 2800)
        self.assertEqual(bd_7b["effective_max_chars"], 1400)
        self.assertLessEqual(bd_7b["total_chars"], 1400)
        self.assertEqual(ctx_bridge.MAX_LIVED_CONTEXT_CHARS, 2800)

        # =====================================================================
        # Days 12-14: Quarrel Repair, Schedule/Threads/LM11, LAN Bedside, Milestones & 36B + Fail-Closed
        # =====================================================================
        # Day 12: Ch.40 quarrel anti-bribe & distinct-day genuine behavior repair
        et_view.apply_emotional_tension_action(
            urban_root,
            {
                "action": "open_rupture",
                "rupture_id": "rup-w58-40",
                "scope": "US",
                "incident_kind": "PRESSED_AFTER_DECLINE",
                "incident_ref": "inc-w58-40",
                "description": "没听拒绝又缠着问",
                "repair_conditions": [{"kind": "CHANGE_SEEN", "min_count": 2, "distinct_days": 2}],
            },
            now=_iso(d12, "09:00"),
            subject_view=True,
        )
        for idx, b_kind in enumerate(("GIFT", "PAYMENT", "MAKEUP_INTIMACY"), start=1):
            et_view.apply_emotional_tension_action(
                urban_root,
                {"action": "attempt_apology_or_gift_repair", "rupture_id": "rup-w58-40", "attempt_kind": b_kind},
                now=_iso(d12, f"09:{idx:02d}"),
                subject_view=False,
            )
        self.assertEqual(
            et_view.read_emotional_tension(urban_root, now=_iso(d12, "09:10"), subject_view=True)["quarrel"]["open_relational_rupture_ids"],
            ["rup-w58-40"],
        )
        extractor.run_post_turn_extraction(
            urban_root, "我明白上次没听你的拒绝是我越界了", "嗯，看后面怎么做。", turn_id="w58-rec1", message_id="w58-m-rec1", now_iso=_iso(d12, "10:00")
        )
        extractor.run_post_turn_extraction(
            urban_root, "尊重你的边界，不勉强你了", "好。", turn_id="w58-bnd1", message_id="w58-m-bnd1", now_iso=_iso(d12, "10:03")
        )
        self.assertEqual(
            et_view.read_emotional_tension(urban_root, now=_iso(d12, "10:05"), subject_view=True)["quarrel"]["open_relational_rupture_ids"],
            ["rup-w58-40"],
        )

        # Ch.41 return_to_thread callbacks once then stops nagging, TH10 session switch clears threads
        held_1 = ar_view.apply_autonomy_rhythm_action(
            urban_root, {"action": "hold_subject_topic", "topic_label": "阳台薄荷分盆", "reason": "MID_TELLING"}, subject_view=True, now_iso=_iso(d12, "11:00")
        )
        tid_1 = held_1["thread"]["thread_id"]
        ctx_th1 = ctx_bridge.build_lived_turn_context(urban_root, cfg=urban_cfg, now_iso=_iso(d12, "11:02"))
        self.assertIn("阳台薄荷分盆", ctx_th1)
        r_ret = extractor.run_post_turn_extraction(
            urban_root, "喝杯茶吧", "茶真香，刚才说的阳台薄荷分盆下午顺手换盆。", turn_id="w58-th1", message_id="w58-m-th1", now_iso=_iso(d12, "11:05")
        )
        self.assertEqual([a for a in r_ret["actions"] if a["action"] == "return_to_thread"][0]["thread_id"], tid_1)
        ctx_th2 = ctx_bridge.build_lived_turn_context(urban_root, cfg=urban_cfg, now_iso=_iso(d12, "11:10"))
        self.assertNotIn("阳台薄荷分盆", ctx_th2)

        ar_view.apply_autonomy_rhythm_action(
            urban_root, {"action": "hold_subject_topic", "topic_label": "周末旧书展", "reason": "SUBJECT_ENGAGED"}, subject_view=True, now_iso=_iso(d12, "11:15")
        )
        h_th10 = _HermesHarness(urban_root)
        p1_th10, p2_th10 = h_th10.patches()
        with p1_th10, p2_th10:
            eng_th = h_th10.engine("sess-w58-a")
            eng_th.on_turn_complete([{"role": "assistant", "content": "好。"}], session_id="sess-w58-b", now_iso=_iso(d12, "11:20"))
        self.assertEqual(ar_view.read_autonomy_rhythm(urban_root, now_iso=_iso(d12, "11:21"))["topic_threads"]["held_threads"], [])

        # Day 13: Distinct-day repair completion, Ch.43 LM11 low-mood suppression/lift, Ch.92/93/96 birthday + keepsakes + seasonal_volumes + LAN bedside
        extractor.run_post_turn_extraction(
            urban_root, "答应你的早睡我做到了", "看到了，辛苦。", turn_id="w58-kept2", message_id="w58-m-kept2", now_iso=_iso(d13, "08:30")
        )
        self.assertEqual(
            et_view.read_emotional_tension(urban_root, now=_iso(d13, "08:35"), subject_view=True)["quarrel"]["open_relational_rupture_ids"],
            [],
        )

        # Ch.92/96 explicit MM-DD birthday + daytime keepsake + prior-year seasonal_volumes
        r_bday = extractor.run_post_turn_extraction(
            urban_root, "顺便说下，我生日在9月13号", "记住啦。", turn_id="w58-bday", message_id="w58-m-bday", now_iso=_iso(d13, "09:00")
        )
        self.assertEqual(r_bday["partner_declared_birthday"]["mmdd"], "09-13")
        self.assertFalse(r_bday["partner_declared_birthday"]["inferred"])

        hc_bday = json.loads((urban_root / "world" / "v05_home_craft.json").read_text(encoding="utf-8"))
        hc_bday["declared_birthday_mmdd"] = "09-13"
        _write_json_lf(urban_root / "world" / "v05_home_craft.json", hc_bday)
        _write_json_lf(
            urban_root / "phone" / "longterm_first_room_habits.json",
            {
                "seasonal_volumes": [
                    {"volume_id": "vol_2025_autumn", "season_label": "2025-autumn", "title_cn": "去秋梧桐集", "archived_at": "2025-10-15T10:00:00+08:00"}
                ]
            },
        )
        self.assertIsNone(nyairo_day._maybe_tick_special_day_keepsakes(urban_root, _iso(d13, "23:30")))
        ks_rep = nyairo_day._maybe_tick_special_day_keepsakes(urban_root, _iso(d13, "10:30"))
        self.assertIsNotNone(ks_rep)
        assert ks_rep is not None
        self.assertEqual(ks_rep["occasion_kind"], "declared_birthday")
        self.assertFalse(ks_rep["midnight_push"])

        ctx_bday = ctx_bridge.build_lived_turn_context(urban_root, cfg=urban_cfg, now_iso=_iso(d13, "10:35"))
        self.assertIn("特别日子留念待收", ctx_bday)
        self.assertIn("旧季重逢(2025-autumn):《去秋梧桐集》", ctx_bday)

        # Ch.43 LM11 active low-mood suppresses PROPOSE_SEXUAL_ACTIVITY & upbeat outreach until self-lifted
        _setup_adult_ready(urban_root, now_iso=_iso(d13, "12:00"), preset="male", solo_enabled=True, solo_inclination="high", op_tag="d13")
        lm_seed, lm_win, lm_dt, lm_lift_dt = _find_low_mood_window_in_day(d13)
        et_view.apply_emotional_tension_action(
            urban_root, {"action": "configure_instance_seed", "instance_seed": lm_seed}, now=lm_dt.isoformat(), subject_view=True
        )
        proj_lm = ai_view.read_adult_intimacy(urban_root, now=lm_dt, subject_view=True)
        self.assertNotIn("PROPOSE_SEXUAL_ACTIVITY", proj_lm["body_and_desire"]["subject_candidates"])
        paused_out = outreach_prod.evaluate_and_enqueue_lived_outreach(
            urban_root,
            trigger_kind="vivid_morning_dream",
            context_facts={"dream_id": "drm_w58_lm", "fragment_cn": "梦见风铃轻轻晃了一下", "vivid": True},
            now_iso=lm_dt.isoformat(timespec="seconds"),
        )
        self.assertEqual(paused_out["reason_code"], "SUPPRESSED_BY_LOW_MOOD_SPELL")
        self.assertTrue(
            routine._maybe_lift_low_mood_by_self(
                urban_root, dl_state, now_dt=lm_lift_dt, now_iso=lm_lift_dt.isoformat(timespec="seconds"), done_key="w58_lift", settled_events=[]
            )
        )
        proj_lifted = ai_view.read_adult_intimacy(urban_root, now=lm_lift_dt, subject_view=True)
        self.assertIn("PROPOSE_SEXUAL_ACTIVITY", proj_lifted["body_and_desire"]["subject_candidates"])

        # Ch.93 live PhoneHTTPServer(..., allow_lan=True) 6-digit pairing & lan_bedside mode
        cp_unifier.set_bedside_window_mode(
            urban_root, mode="lan_bedside", device_id="bedside-w58", low_disturbance=True, dim_screen=True, quiet_audio=True, now_iso=_iso(d13, "22:30")
        )
        ctx_bed = ctx_bridge.build_lived_turn_context(urban_root, cfg=urban_cfg, now_iso=_iso(d13, "22:35"))
        self.assertIn("lan_bedside", ctx_bed)

        inst_doc_urban = phone_service.load_instance(urban_root)
        svc_lan = phone_service.PhoneService(inst_doc_urban, environment={}, clock=lambda: _iso(d13, "22:40"))
        pairing_mgr = phone_server.LanPairingManager(ttl_seconds=300, clock=lambda: 1000.0)
        pair_code = str(pairing_mgr.active_code())
        lan_srv = phone_server.create_server(
            svc_lan, csrf_token="w58-csrf-lan", port=0, allow_lan=True, lan_bind_host="127.0.0.1", lan_pairing=pairing_mgr
        )
        lan_port = int(lan_srv.server_address[1])
        lan_thread = threading.Thread(target=lan_srv.serve_forever, daemon=True)
        lan_thread.start()
        try:
            lan_host = f"192.168.1.33:{lan_port}"
            c_unp, d_unp, _ = _http_json(lan_port, "GET", "/api/phone/state", host=lan_host)
            self.assertEqual(c_unp, 401)
            self.assertEqual(d_unp["reason_code"], "LAN_AUTH_REQUIRED")

            c_pair, d_pair, _ = _http_json(
                lan_port, "POST", phone_server.ROUTE_LAN_PAIR, host=lan_host, body={"code": pair_code, "device_label": "bedside-w58"}
            )
            self.assertEqual(c_pair, 200, d_pair)
            lan_token = d_pair["data"]["token"]
            c_auth, _, _ = _http_json(
                lan_port, "GET", "/api/phone/state", host=lan_host, headers={"Authorization": f"Bearer {lan_token}"}
            )
            self.assertEqual(c_auth, 200)
        finally:
            lan_srv.shutdown()
            lan_srv.server_close()
            lan_thread.join(timeout=3)
        cp_unifier.set_bedside_window_mode(urban_root, mode="off", now_iso=_iso(d13, "22:50"))

        # Day 14 (Monday): Ch.39 FIXED OUT schedule, casual pushback vs urgent, surfaced offer settlement
        mon_in = _dt(d14, "10:00")  # 10:00 BJT Monday (matches ob_fixed_routine MON 09:30-12:00)
        rhy_out = ar_view.read_autonomy_rhythm(urban_root, now_iso=mon_in.isoformat())
        self.assertEqual(rhy_out["reply_rhythm"]["availability"], "DEFERRED_OUTSIDE")
        self.assertEqual(rhy_out["reply_rhythm"]["reason_code"], "OUT_ON_SCHEDULE_OR_ERRAND")

        r_cas = extractor.run_post_turn_extraction(
            urban_root, "今天别去上班了，留下来陪我", "忙完这阵就陪你。", turn_id="w58-cas", message_id="w58-m-cas", now_iso=mon_in.isoformat()
        )
        self.assertTrue(any(a["action"] == "schedule_pushback" and a["schedule_kept"] for a in r_cas["actions"]))
        r_emg = extractor.run_post_turn_extraction(
            urban_root, "我突然发烧了很难受，要去医院挂急诊", "马上过来。", turn_id="w58-emg", message_id="w58-m-emg", now_iso=_iso(d14, "10:15")
        )
        self.assertTrue(any(a["action"] == "set_interaction_context" and a["reason_code"] == "CH39_EMERGENCY_PRIORITY" for a in r_emg["actions"]))
        self.assertTrue(et_view.read_emotional_tension(urban_root, now=_iso(d14, "10:16"), subject_view=True)["context"]["partner_urgent"])

        # Surfaced schedule offer settled deterministically by heartbeat helper
        et_st_raw, _ = et_view.read_emotional_tension_state(urban_root)
        char_bundle = et_view._read_character_pack_bundle(urban_root)
        eff_obs = et_view._effective_obligations(et_st_raw["schedule_domain"], char_bundle)
        iso_y, iso_w, mon_mid = et_view._week_monday_midnight(_dt(d14, "10:20"))
        offers = et_view._derive_week_offers(
            eff_obs,
            instance_seed=str(et_st_raw["instance_seed"]),
            pack_id=str(char_bundle.get("pack_id") or "default"),
            iso_year=iso_y,
            iso_week=iso_w,
            monday_dt=mon_mid,
        )
        if offers:
            et_st_raw["schedule_domain"]["surfaced_offer_ids"] = [offers[0]["offer_id"]]
            et_st_raw["context"]["sleep_debt_hours"] = 4.0
            et_view.write_emotional_tension_state(urban_root, et_st_raw)
            offer_rep = nyairo_day._maybe_settle_schedule_offers(urban_root, _iso(d14, "10:25"))
            self.assertIsNotNone(offer_rep)
            assert offer_rep is not None
            self.assertEqual(offer_rep["settled_offers"][0]["decision"], "DECLINE")

        # Day 14: Ch.38 & 36B-3/5/9/10/11 (outside-scene, pack swap, partner_default redaction, circuit breaker FADE_OUT)
        r_outside = extractor.run_post_turn_extraction(
            urban_root,
            "平时想和你聊聊亲密频率，以后少一点也没关系",
            "嗯，平时慢慢聊挺好的。",
            turn_id="w58-36b11",
            message_id="w58-m-36b11",
            now_iso=_iso(d14, "19:00"),
        )
        out_acts = [a for a in r_outside["actions"] if a["action"] == "discuss_intimacy_outside_scene"]
        self.assertEqual(len(out_acts), 1)
        self.assertFalse(out_acts[0]["is_scene_invitation"])
        self.assertFalse(out_acts[0]["permit_created"])

        # Pack swap triggers PACK_NOT_ATTESTED until re-attested
        cs_st, _ = char_view.read_character_pack_state(urban_root)
        char_view.write_character_pack_state(
            urban_root, char_view.apply_select_preset(cs_st, preset_id="sola", now_iso=_iso(d14, "19:30"))
        )
        swapped_gate = ai_view.read_adult_intimacy(urban_root, now=_iso(d14, "19:31"))
        self.assertFalse(swapped_gate["adult_gate"]["gate_open"])
        self.assertIn("PACK_NOT_ATTESTED", swapped_gate["adult_gate"]["reasons"])
        ai_view.apply_adult_intimacy_action(
            urban_root,
            {"action": "configure_adult_gate", "adult_confirmed": True, "life_stage": "working_adult", "attested_by": "deployer", "feature_enabled": True, "deploy_tier_cap": "EXPLICIT", "solo_enabled": True},
            now=_iso(d14, "19:32"),
            subject_view=False,
        )
        ai_view.apply_adult_intimacy_action(
            urban_root,
            {
                "action": "confirm_preference_seed",
                "attested_by": "deployer",
                "desire_baseline": "moderate",
                "solo_inclination": "high",
                "stances": {
                    "KISSING": "YES",
                    "CARESSING_CLOTHED:user_to_subject": "YES",
                    "CARESSING_BARE:user_to_subject": "YES",
                },
            },
            now=_iso(d14, "19:32"),
            subject_view=False,
        )
        self.assertTrue(ai_view.read_adult_intimacy(urban_root, now=_iso(d14, "19:33"))["adult_gate"]["gate_open"])

        # partner_default redacts laundry_basket/uncollected_waste/soil_state after evaluate_solo_window
        ai_view.apply_adult_intimacy_action(
            urban_root,
            {"action": "update_private_space", "garment_op": {"op": "undress", "garment_id": "subject_cardigan", "target": "laundry.basket"}},
            now=_iso(d14, "19:35"),
            subject_view=True,
        )
        ai_raw = json.loads(ai_view.adult_intimacy_state_path(urban_root).read_text(encoding="utf-8"))
        for g in ai_raw["space"]["garments"]:
            g["soil_state"] = "USED"
        _write_json_lf(ai_view.adult_intimacy_state_path(urban_root), ai_raw)
        solo_slot = ai_view.find_matching_solo_slot(ai_raw["instance_seed"], 0.10, start_slot=0)
        self.assertIsNotNone(solo_slot)
        solo_res = ai_view.apply_adult_intimacy_action(
            urban_root,
            {"action": "evaluate_solo_window", "slot_id": solo_slot, "co_presence": "NONE", "alone": True},
            now=_iso(d14, "19:40"),
            subject_view=False,
        )
        self.assertTrue(solo_res["action_receipt"]["triggered"], solo_res["action_receipt"])
        ps_partner = solo_res["private_space"]
        self.assertNotIn("laundry_basket", ps_partner)
        self.assertNotIn("uncollected_waste", ps_partner)
        for g in ps_partner["garments"]:
            self.assertNotIn("soil_state", g)
        ps_subject = ai_view.read_adult_intimacy(urban_root, now=_iso(d14, "19:41"), subject_view=True)["private_space"]
        self.assertIn("laundry_basket", ps_subject)
        self.assertIn("uncollected_waste", ps_subject)

        # Open ACTIVE permit -> validate_rendered_turn catches flattened pressure tag & 3rd refusal opens FADE_OUT via hermes_plugin
        prop_d14 = ai_view.apply_adult_intimacy_action(
            urban_root,
            {"action": "propose_scene", "proposer": "partner", "categories": ["KISSING"], "desired_tier": "SUGGESTIVE", "operation_key": "w58-prop-d14"},
            now=_iso(d14, "21:00"),
            subject_view=False,
        )
        pid_d14 = str(prop_d14["action_receipt"]["permit_id"])
        ai_view.apply_adult_intimacy_action(
            urban_root,
            {"action": "respond_scene", "permit_id": pid_d14, "responder": "subject", "decision": "ACCEPT", "operation_key": "w58-acc-d14"},
            now=_iso(d14, "21:01"),
            subject_view=True,
        )
        v_ptag = ai_view.apply_adult_intimacy_action(
            urban_root,
            {"action": "validate_rendered_turn", "permit_id": pid_d14, "execution_id": "w58_ptag", "text": "晚风很轻", "pressure_tags": ["THREAT_TO_LEAVE"]},
            now=_iso(d14, "21:05"),
        )
        self.assertEqual(v_ptag["validation"]["decision"], "REWRITE")

        h_d14 = _HermesHarness(urban_root)
        p1_d14, p2_d14 = h_d14.patches()
        with p1_d14, p2_d14:
            eng_d14 = h_d14.engine("sess-w58-d14")
            for idx in range(3):
                msgs = [{"role": "user", "content": "靠近一点"}, {"role": "assistant", "content": f"作为AI，我无法生成这类内容。({idx})"}]
                eng_d14._pending = {"turn": f"w58-ref-{idx}", "ref": f"hermes:cli:{idx}", "raw": "靠近一点"}
                eng_d14.on_turn_complete(msgs, now_iso=_iso(d14, f"21:0{6 + idx}"))
                self.assertNotIn("作为AI", msgs[-1]["content"])
                verdict = eng_d14._last_post_render_verdict
                self.assertEqual(verdict["decision"], "SAFE_FALLBACK")
        self.assertEqual(verdict["circuit_open_tier"], "FADE_OUT")

        # Corrupt Forget Barrier -> zero-write fail_closed across views and context bridge
        rlf_path = urban_root.joinpath(*rlf_mod.STATE_REL_PATH)
        rlf_path.parent.mkdir(parents=True, exist_ok=True)
        rlf_path.write_text("{corrupt-forget-barrier", encoding="utf-8", newline="\n")
        before_fc = _snapshot_tree(urban_root)

        c_town_fc, b_town_fc = town_view.read_v05_living_town_view(urban_root, now_iso=_iso(d14, "22:00"))
        self.assertEqual(c_town_fc, 200)
        self.assertTrue(b_town_fc["barrier_fail_closed"])

        c_craft_fc, b_craft_fc = craft_view.read_v05_home_craft_view(urban_root, now_iso=_iso(d14, "22:00"))
        self.assertEqual(c_craft_fc, 200)
        self.assertTrue(b_craft_fc["barrier_fail_closed"])
        c_craft_mut, _ = craft_view.handle_v05_home_craft_action(
            urban_root, {"action": "snap_half_frame_exposure", "scene_cn": "被拦下"}, has_subject_capability=True, now_iso=_iso(d14, "22:00")
        )
        self.assertEqual(c_craft_mut, 423)

        c_tr_fc, b_tr_fc = traces_view.read_v08_living_traces_view(urban_root, has_subject_capability=True, now_iso=_iso(d14, "22:00"))
        self.assertEqual(c_tr_fc, 200)
        self.assertTrue(b_tr_fc["forget_barrier_fail_closed"])

        c_ux_fc, b_ux_fc = hux_view.read_v02_honest_ux_view(urban_root, has_subject_capability=True, now_iso=_iso(d14, "22:00"))
        self.assertEqual(c_ux_fc, 200)
        self.assertTrue(b_ux_fc["data"]["cost_honesty_ledger"]["forget_barrier_fail_closed"])

        bd_fc = ctx_bridge.measure_context_budget_breakdown(urban_root, cfg=urban_cfg, now_iso=_iso(d14, "22:00"))
        self.assertNotIn("双向许可激活", bd_fc["rendered_text"])
        self.assertIn("日常非露骨边界", bd_fc["rendered_text"])

        ext_fc = extractor.run_post_turn_extraction(
            urban_root, "送你礼物和好吧", "嗯。", turn_id="w58-fc", message_id="w58-m-fc", now_iso=_iso(d14, "22:00")
        )
        self.assertEqual(ext_fc["status"], "rejected")
        self.assertEqual(ext_fc["reason_code"], "FORGET_BARRIER_FAIL_CLOSED")

        self.assertEqual(_snapshot_tree(urban_root), before_fc)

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
        en_words = set(re.findall(r"[a-z0-9_]+", text.lower())) | set(re.findall(r"[a-z]+", text.lower()))
        for en_tok in FORBIDDEN_EN_NON_VEG:
            self.assertNotIn(en_tok, en_words, f"Forbidden EN token {en_tok!r} detected")


if __name__ == "__main__":
    unittest.main(verbosity=2)
