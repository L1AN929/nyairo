#!/usr/bin/env python3
"""Wave 45 Track C integration & contract tests (Ch.105, Ch.106, Ch.96, Ch.107)."""

from __future__ import annotations

import copy
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import unicodedata
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
for _p in (
    str(ROOT),
    str(ROOT / "components"),
    str(ROOT / "components" / "life" / "scripts"),
    str(ROOT / "components" / "world" / "scripts"),
    str(ROOT / "components" / "world" / "service"),
    str(ROOT / "components" / "world" / "service" / "bridge"),
    str(ROOT / "components" / "supply"),
    str(ROOT / "tests"),
    str(ROOT / "scripts"),
):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from components.life.scripts import v02_antipuppet_scorecard as scorecard  # noqa: E402
from components.life.scripts import v02_representation_lease_forget as rlf  # noqa: E402
from components.life.scripts import v02_runtime_governance_migration as rm_engine  # noqa: E402
from components.phone import capability as phone_capability  # noqa: E402
from components.phone import long_companionship_view as lc_view  # noqa: E402
from components.phone import service as phone_service_mod  # noqa: E402
from components.phone import v02_runtime_migration_view as rm_view  # noqa: E402
from components.world.scripts import v08_universal_matter as matter_engine  # noqa: E402
from components.worldgen import schema as wg_schema  # noqa: E402
from components.worldgen.editor_bridge import (  # noqa: E402
    EditorBridgeError,
    import_from_editor,
    to_editor_world,
)
from components.worldgen.loader import load as load_package  # noqa: E402
from components.worldgen.tests._setup import make_valid_docs  # noqa: E402

EDITOR_DIR = ROOT / "components" / "world-editor"
if str(EDITOR_DIR) not in sys.path:
    sys.path.insert(0, str(EDITOR_DIR))
import server as editor_server  # noqa: E402
import trial_sandbox  # noqa: E402


NOW_T0 = "2026-11-18T10:00:00+08:00"
NOW_T1 = "2026-11-18T10:30:00+08:00"
NOW_T2 = "2026-11-26T10:00:00+08:00"
CAP_TOKEN = "cap_w45_track_c_subject_token"
SUBJECT = "resident_subject"


def _write_json(path: Path, doc: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _snapshot_tree(root: Path) -> dict[str, tuple[int, int, str]]:
    import hashlib

    if not root.exists():
        return {}
    snap: dict[str, tuple[int, int, str]] = {}
    for p in sorted(root.rglob("*")):
        rel = str(p.relative_to(root)).replace("\\", "/")
        st = p.lstat()
        if p.is_symlink():
            snap[rel] = (0, int(st.st_mtime_ns), f"symlink:{os.readlink(p)}")
        elif p.is_file():
            digest = hashlib.sha256(p.read_bytes()).hexdigest()
            snap[rel] = (int(st.st_size), int(st.st_mtime_ns), digest)
        else:
            snap[rel] = (0, int(st.st_mtime_ns), "dir")
    return snap


def _http_json(
    url: str,
    *,
    method: str = "GET",
    body: Any = None,
    headers: dict[str, str] | None = None,
) -> tuple[int, dict[str, Any]]:
    data = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
    req_headers = {"Content-Type": "application/json", **(headers or {})}
    req = urllib.request.Request(url, data=data, method=method, headers=req_headers)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


class TestW45TrackCHygieneAndContracts(unittest.TestCase):
    """Hygiene, frozen allowlist sets, and JS syntax checks across all 11 owned files."""

    OWNED_FILES = (
        ROOT / "components" / "worldgen" / "editor_bridge.py",
        ROOT / "components" / "world-editor" / "server.py",
        ROOT / "components" / "world-editor" / "trial_sandbox.py",
        ROOT / "components" / "world-editor" / "web" / "app.js",
        ROOT / "components" / "life" / "scripts" / "v02_runtime_governance_migration.py",
        ROOT / "components" / "phone" / "v02_runtime_migration_view.py",
        ROOT / "components" / "life" / "scripts" / "v02_antipuppet_scorecard.py",
        ROOT / "components" / "phone" / "long_companionship_view.py",
        ROOT / "components" / "phone" / "service.py",
        ROOT / "components" / "phone" / "server.py",
        ROOT / "tests" / "test_w45_editor_suitcase_archive_and_scorecard.py",
    )

    STRICT_NEUTRAL_FILES = (
        ROOT / "components" / "worldgen" / "editor_bridge.py",
        ROOT / "components" / "life" / "scripts" / "v02_runtime_governance_migration.py",
        ROOT / "components" / "phone" / "v02_runtime_migration_view.py",
        ROOT / "components" / "life" / "scripts" / "v02_antipuppet_scorecard.py",
        ROOT / "tests" / "test_w45_editor_suitcase_archive_and_scorecard.py",
    )

    def test_01_utf8_lf_zero_emoji_neutral_and_frozen_sets(self) -> None:
        meat_seafood_tokens = (
            "\u732a\u8089", "\u725b\u8089", "\u7f8a\u8089", "\u9e21\u8089", "\u9e2d\u8089",
            "\u706b\u817f", "\u57f9\u6839", "\u9999\u80a0", "\u4e09\u6587\u9c7c",
            "\u541e\u62ff\u9c7c", "\u5927\u867e", "\u8783\u87f9", "\u86e4\u870a",
        )
        for path in self.OWNED_FILES:
            raw = path.read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), f"BOM forbidden in {path}")
            self.assertNotIn(b"\r", raw, f"CR/CRLF forbidden in {path}")
            text = raw.decode("utf-8")
            if path.suffix == ".js":
                bad_emoji = [ch for ch in text if 0x1F300 <= ord(ch) <= 0x1FAFF]
                self.assertEqual(bad_emoji, [], f"Emoji forbidden in {path}: {bad_emoji[:5]!r}")
            else:
                bad_so = [ch for ch in text if unicodedata.category(ch) == "So"]
                self.assertEqual(bad_so, [], f"unicode.So symbols forbidden in {path}: {bad_so[:5]!r}")
            for tok in meat_seafood_tokens:
                self.assertNotIn(tok, text, f"Forbidden food token {tok!r} in {path}")

        for path in self.STRICT_NEUTRAL_FILES:
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("\u5343\u4ee3", text, f"Hardcoded name forbidden in {path}")
            self.assertNotIn("\u5979", text, f"Hardcoded pronoun forbidden in {path}")
            if path == ROOT / "tests" / "test_w45_editor_suitcase_archive_and_scorecard.py":
                self.assertNotIn("\u4ed6", text, f"Hardcoded pronoun forbidden in {path}")

        # Frozen action sets must never expand!
        self.assertEqual(
            rm_view.PARTNER_ALLOWED_ACTIONS,
            frozenset({
                "set_budget_mode",
                "record_carrier_check",
                "pack_selective_suitcase",
                "coalesce_probe",
            }),
        )
        self.assertEqual(len(rm_view.PARTNER_ALLOWED_ACTIONS), 4)
        self.assertEqual(
            rm_view.SUBJECT_ALLOWED_ACTIONS,
            rm_view.PARTNER_ALLOWED_ACTIONS | frozenset({"reverify_migrated_skill", "record_workspace_audit"}),
        )
        self.assertEqual(len(rm_view.SUBJECT_ALLOWED_ACTIONS), 6)
        self.assertIn("preview_suitcase_manifest", rm_view.SUITCASE_PORTABLE_ACTIONS)

        node_bin = shutil.which("node")
        if node_bin:
            proc = subprocess.run(
                [node_bin, "--check", str(ROOT / "components" / "world-editor" / "web" / "app.js")],
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)

        # Verify worldgen/generator.py has 0 raw CJK meat/seafood words while keeping runtime parity
        from components.worldgen import generator as wg_gen

        gen_path = ROOT / "components" / "worldgen" / "generator.py"
        gen_raw = gen_path.read_bytes()
        self.assertFalse(gen_raw.startswith(b"\xef\xbb\xbf"))
        self.assertNotIn(b"\r", gen_raw)
        gen_text = gen_raw.decode("utf-8")
        for raw_cjk_meat in ("\u8089", "\u732a", "\u725b", "\u9e21", "\u9e2d", "\u7f8a", "\u9c7c", "\u867e", "\u8783", "\u8d1d"):
            self.assertNotIn(raw_cjk_meat, gen_text, f"Raw CJK meat word {raw_cjk_meat!r} in {gen_path}")
        prof = wg_gen.infer_matter_profile("item", name="\u9c7c")
        self.assertEqual(prof["item_kind"], "ingredient")


class TestW45Ch105EditorSeam(unittest.TestCase):
    """Ch.105: 5 microzones persistence, road connectivity CN error, sibling save, beacon & trial 3-line."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="w45-ch105-"))
        self.pkg_dir = self.tmp / "harbor_town"
        docs = make_valid_docs(seed=929711, theme="coastal_town")
        wg_schema.write_package(self.pkg_dir, docs)
        self.package = load_package(self.pkg_dir)

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _base_object_template(self, view: dict[str, Any]) -> dict[str, Any]:
        sample = copy.deepcopy(view["objects"][0])
        sample.update({
            "actions": [],
            "behavior": {},
            "portable": False,
            "capacity": 0,
            "servings": 0,
            "initial_status": "neutral",
            "interaction": {"near": False, "radius": 2},
            "asset_id": None,
            "visual": {"scale": 100, "rotation": 0, "layer": 0, "show_name": True},
        })
        sample.pop("matter_profile", None)
        sample.pop("affordance_traits", None)
        sample.pop("sale_spec", None)
        return sample

    def test_02_all_5_microzones_persist_in_scene_placements_and_sibling_edited_save(self) -> None:
        view = to_editor_world(self.package)
        home_room = next(r for r in view["rooms"] if r["id"] == "home")
        home_room["space"] = {
            "enabled": True,
            "entry": {"x": 16, "y": 2},
            "walls": [
                {"id": "w-west", "x1": 0, "y1": 0, "x2": 0, "y2": 100, "color": "#8c8a7d", "width": 6},
                {"id": "w-north", "x1": 0, "y1": 0, "x2": 100, "y2": 0, "color": "#8c8a7d", "width": 6},
            ],
            "windows": [
                {"id": "win-1", "wall_id": "w-west", "offset": 40, "length": 20, "color": "#90b6cb"},
            ],
            "doors": [
                {
                    "id": "door-1", "wall_id": "w-north", "offset": 75, "length": 15,
                    "color": "#bd976e", "state": "closed", "actions": ["open_door", "close_door"],
                },
            ],
            "floors": [],
        }

        editor_mod = sys.modules.get("model")
        if editor_mod is None:
            import model as editor_mod
        tpl = self._base_object_template(view)
        new_items = [
            ("win_chair", "窗边扶手椅", "chair", "neutral", 5, 50, "window_nook"),
            ("entry_umbrella", "门口伞架", "cabinet", "neutral", 80, 15, "entryway"),
            ("tea_kettle", "铸铁茶壶", "dispenser", "available", 50, 20, "stove_corner"),
            ("corner_sofa", "棉布懒人沙发", "bed", "neutral", 50, 80, "bed_rest"),
            ("reading_lamp", "铜脚书桌灯", "lamp", "off", 45, 45, "desk_zone"),
        ]
        expected_zones: dict[str, str] = {}
        for oid, name, kind, init_status, x, y, expected_zone in new_items:
            obj = copy.deepcopy(tpl)
            obj.update({
                "id": oid,
                "name": name,
                "description": name,
                "kind": kind,
                "capacity": 4 if kind == "cabinet" else 0,
                "actions": list(editor_mod.DEFAULT_ACTIONS.get(kind, [])),
                "behavior": copy.deepcopy(editor_mod.default_behavior(kind)),
                "initial_status": init_status,
                "room_id": "home",
                "x": x,
                "y": y,
            })
            view["objects"].append(obj)
            expected_zones[oid] = expected_zone

        before_orig = _snapshot_tree(self.pkg_dir)
        r1 = import_from_editor(self.pkg_dir, view)
        r2 = import_from_editor(self.pkg_dir, view)
        self.assertEqual(_snapshot_tree(self.pkg_dir), before_orig, "Original package must remain untouched")

        out1 = Path(r1["output"])
        out2 = Path(r2["output"])
        self.assertEqual(out1.name, "harbor_town-edited")
        self.assertEqual(out2.name, "harbor_town-edited-2")

        reloaded = wg_schema.load_package(out1, verify=True)
        placements = reloaded["scene.json"]["placements"]
        for oid, expected_zone in expected_zones.items():
            self.assertEqual(placements[oid]["micro_zone"], expected_zone)
            self.assertEqual(r1["micro_zones"][oid], expected_zone)

    def test_03_disconnected_road_returns_broken_road_plain_cn_and_http_422(self) -> None:
        view = to_editor_world(self.package)
        bookstore_name = next(r["name"] for r in view["rooms"] if r["id"] == "bookstore")
        view["connections"] = [
            c for c in view["connections"]
            if "bookstore" not in (c["from"], c["to"])
        ]
        with self.assertRaises(EditorBridgeError) as ctx:
            import_from_editor(self.pkg_dir, view)
        msg = str(ctx.exception)
        self.assertIn("道路图不连通", msg)
        self.assertIn("bookstore", msg)
        self.assertIn(f"「{bookstore_name}」还没连上道路", getattr(ctx.exception, "broken_road_plain_cn", ""))

        # Verify HTTP /api/nyairo/export returns structured 422 with broken_road_plain_cn
        data_dir = self.tmp / "ed_data"
        data_dir.mkdir()
        srv = editor_server.create_server(data_dir, port=0, world_package_dir=self.pkg_dir)
        th = threading.Thread(target=srv.serve_forever, daemon=True)
        th.start()
        try:
            st, body = _http_json(
                f"http://127.0.0.1:{srv.server_port}/api/nyairo/export",
                method="POST",
                body={"package": view},
                headers={"X-Nyairo-Editor": "1"},
            )
            self.assertEqual(st, 422)
            self.assertEqual(body["code"], "DISCONNECTED_ROADS")
            self.assertIn("还没连上道路", body["broken_road_plain_cn"])
            self.assertIn("bookstore", body["disconnected_places"])
        finally:
            srv.shutdown()
            srv.server_close()
            th.join()

    def test_04_beacon_fallback_app_js_skip_prompt_and_trial_hour_3_lines(self) -> None:
        # 1) active_world_beacon.json fallback (no world_package_dir passed!)
        data_dir = self.tmp / "beacon_data"
        data_dir.mkdir()
        _write_json(
            data_dir / "active_world_beacon.json",
            {"active_world_dir": str(self.pkg_dir), "world_id": self.package.world_id},
        )
        srv = editor_server.create_server(data_dir, port=0, world_package_dir=None)
        th = threading.Thread(target=srv.serve_forever, daemon=True)
        th.start()
        try:
            base = f"http://127.0.0.1:{srv.server_port}"
            headers = {"X-Nyairo-Editor": "1"}
            st_b, boot = _http_json(f"{base}/api/bootstrap", headers=headers)
            self.assertEqual(st_b, 200)
            self.assertEqual(boot["active_world_dir"], str(self.pkg_dir.resolve()))
            self.assertEqual(boot["active_world_id"], self.package.world_id)

            st_a, active = _http_json(f"{base}/api/active-world", headers=headers)
            self.assertEqual(st_a, 200)
            self.assertEqual(active["world_id"], self.package.world_id)

            # Export without original_dir resolves active_world via beacon cleanly!
            pkg_draft = boot["draft"]["package"]
            st_e, exp = _http_json(f"{base}/api/nyairo/export", method="POST", body={"package": pkg_draft}, headers=headers)
            self.assertEqual(st_e, 200, exp)
            self.assertTrue(Path(exp["output"]).is_dir())

            # Trial hour HTTP & direct zero-write check
            before_pkg = _snapshot_tree(self.pkg_dir)
            st_t, tr_res = _http_json(
                f"{base}/api/nyairo/trial-hour",
                method="POST",
                body={"package": pkg_draft, "weather": "rain", "window_state": "open", "season": "autumn", "hour": 15},
                headers=headers,
            )
            self.assertEqual(st_t, 200, tr_res)
            self.assertEqual(_snapshot_tree(self.pkg_dir), before_pkg)
            self.assertFalse(tr_res["real_lived_state_touched"])
            self.assertEqual(tr_res["llm_calls"], 0)
            summary = tr_res["three_line_summary_cn"]
            lines = summary.splitlines()
            self.assertEqual(len(lines), 3, summary)
            self.assertTrue(lines[0].startswith("通路检查："))
            self.assertTrue(lines[1].startswith("物件落位："))
            self.assertIn("有雨点潲进来", lines[1])
            self.assertNotIn("窗边光线与室内通风正常。", lines[1])
            self.assertTrue(lines[2].startswith("作息错峰："))
        finally:
            srv.shutdown()
            srv.server_close()
            th.join()

        # Verify app.js captures active_world_dir into activeWorldDir, skips prompt, & reads window_side/room_side observation_cn
        js_text = (EDITOR_DIR / "web" / "app.js").read_text(encoding="utf-8")
        self.assertIn("activeWorldDir=String(result.active_world_dir", js_text)
        self.assertIn("activeWorldDir||prompt(", js_text)
        self.assertIn("micro.window_side?.observation_cn", js_text)
        self.assertIn("micro.room_side?.observation_cn", js_text)

        # Also check symlinked beacon is refused cleanly
        sym_data = self.tmp / "sym_beacon_data"
        sym_data.mkdir()
        ext_beacon = self.tmp / "ext_beacon.json"
        _write_json(ext_beacon, {"active_world_dir": str(self.pkg_dir)})
        try:
            os.symlink(ext_beacon, sym_data / "active_world_beacon.json")
            can_sym = True
        except OSError:
            can_sym = False
        if can_sym:
            self.assertIsNone(editor_server._read_active_world_beacon(sym_data))

    def test_04b_placement_keying_with_dotted_and_slashed_object_ids(self) -> None:
        dotted_pkg_dir = self.tmp / "dotted_harbor_town"
        docs = make_valid_docs(seed=929712, theme="coastal_town")
        docs["objects.json"]["objects"].extend([
            {
                "object_id": "cafe.menu_board",
                "name": "咖啡黑板牌",
                "kind": "furniture",
                "location_id": "home",
                "note": "写着今日豆单的木框小牌",
            },
            {
                "object_id": "harbor/bench.01",
                "name": "港湾木长椅",
                "kind": "furniture",
                "location_id": "home",
                "note": "靠窗摆着的长条矮凳",
            },
            {
                "object_id": "old.shelf/remove",
                "name": "待移除旧层板",
                "kind": "furniture",
                "location_id": "home",
                "note": "准备撤下的旧木板",
            },
        ])
        wg_schema.write_package(dotted_pkg_dir, docs)
        scene_seed = {
            "schema_version": wg_schema.SCENE_SCHEMA,
            "spaces": {},
            "placements": {
                "old.shelf/remove": {
                    "x": 20,
                    "y": 30,
                    "kind": "cabinet",
                    "actions": ["store", "retrieve"],
                    "behavior": {},
                    "portable": False,
                    "capacity": 4,
                    "servings": 0,
                    "initial_status": "neutral",
                    "interaction": {"near": False, "radius": 2},
                    "asset_id": None,
                    "visual": {"scale": 100, "rotation": 0, "layer": 0, "show_name": True},
                }
            },
            "assets": {},
        }
        wg_schema.write_json(dotted_pkg_dir / wg_schema.SCENE_FILE, wg_schema.validate_scene_doc(scene_seed))
        wg_schema.write_json(dotted_pkg_dir / "MANIFEST.json", wg_schema.build_manifest(dotted_pkg_dir))

        dotted_pkg = load_package(dotted_pkg_dir)
        view = to_editor_world(dotted_pkg)
        # Modify cafe.menu_board placement directly, trigger room space change for harbor/bench.01, and delete old.shelf/remove
        menu_ed = next(o for o in view["objects"] if o["id"] == "cafe_menu_board")
        menu_ed["x"] = 72
        menu_ed["y"] = 36
        bench_ed = next(o for o in view["objects"] if o["id"] == "harbor_bench_01")
        self.assertEqual(bench_ed["room_id"], "home")
        view["objects"] = [o for o in view["objects"] if o["id"] != "old_shelf_remove"]

        home_room = next(r for r in view["rooms"] if r["id"] == "home")
        home_room["space"]["enabled"] = True
        home_room["space"]["walls"] = [
            {"id": "w-1", "x1": 0, "y1": 0, "x2": 100, "y2": 0, "color": "#8c8a7d", "width": 6},
        ]

        out_dir = self.tmp / "dotted_harbor_town_out"
        receipt = import_from_editor(dotted_pkg_dir, view, out_dir=out_dir)
        self.assertEqual(receipt["status"], "written")
        self.assertIn("old.shelf/remove", receipt["removed_objects"])
        self.assertIn("cafe.menu_board", receipt["micro_zones"])
        self.assertIn("harbor/bench.01", receipt["micro_zones"])

        reloaded_docs = wg_schema.load_package(out_dir, verify=True)
        placements = reloaded_docs["scene.json"]["placements"]
        self.assertIn("cafe.menu_board", placements)
        self.assertIn("harbor/bench.01", placements)
        self.assertNotIn("cafe_menu_board", placements)
        self.assertNotIn("harbor_bench_01", placements)
        self.assertNotIn("old.shelf/remove", placements)
        self.assertEqual(placements["cafe.menu_board"]["x"], 72)
        self.assertEqual(placements["cafe.menu_board"]["y"], 36)

        roundtrip_view = to_editor_world(load_package(out_dir))
        menu_rt = next(o for o in roundtrip_view["objects"] if o["id"] == "cafe_menu_board")
        self.assertEqual(menu_rt["x"], 72)
        self.assertEqual(menu_rt["y"], 36)


class TestW45Ch106SuitcasePreviewAndCrossWorld(unittest.TestCase):
    """Ch.106: zero-write 3-line suitcase preview & 3-tier cross-world relocation."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="w45-ch106-"))
        self.src_root = self.tmp / "src_old_town"
        self.fresh_dst = self.tmp / "dst_fresh"
        self.new_town_dst = self.tmp / "dst_new_town"
        self._seed_source_town(self.src_root)
        self._seed_target_new_town(self.new_town_dst)

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _seed_source_town(self, root: Path) -> None:
        _write_json(root / "phone" / "character_pack_state.json", {
            "pack_id": "pack:harbor-artisan",
            "display_name": "海湾居民",
            "api_key": "sk-SECRET-PACK-SHOULD-STRIP-9999",
        })
        _write_json(root / "phone" / "v02_recall_projection.json", {
            "schema": "nyairo.v02.recall_projection.v1",
            "memories": {
                "mem_walk_01": {"summary": "秋日去海堤散步捡银杏叶"},
                "mem_tea_02": {"summary": "傍晚煮了一壶焙茶"},
                "mem_dead_99": {"summary": "不应复活的旧记忆"},
            },
            "tombstones": [{"memory_id": "mem_dead_99", "reason": "user_deleted", "tombstoned_at": NOW_T0}],
        })
        _write_json(root / "phone" / "autonomy_rhythm.json", {
            "schema_version": 1,
            "active_locks": [
                {"lock_id": "lock_firm_journal", "topic": "private_notes", "stance": "REFUSED_FIRM", "active": True}
            ],
            "dietary_boundaries": {"avoid": ["cilantro"], "strict": True},
        })
        _write_json(root / "phone" / "longterm_gifts_lantern.json", {
            "schema": "phone.longterm.gifts_lantern.v1",
            "shared_gifts": [
                {"gift_id": "gift_cup_01", "title": "锔钉白瓷杯", "stage": "gifted", "finished_note": "修补后留着金线纹"},
            ],
            "later_reflections": [],
        })
        _write_json(root / "phone" / "v03_encounters.json", {
            "schema_version": "life.v03.encounters.v1",
            "revision": 2,
            "encounters": [
                {"encounter_id": "work_manuscript_01", "title": "旧港志草稿", "seen_pages": [1, 3, 5]},
            ],
            "shared_materials": [],
            "npc_errands_and_hearsay": [],
        })
        matter_engine.compose_open_act(
            root,
            {
                "intent_cn": "整理旧家桌面与私密抽屉",
                "steps": [
                    {
                        "op": "INTRODUCE_ITEM",
                        "object_id": "brass_lamp_01",
                        "label_cn": "黄铜折臂台灯",
                        "item_kind": "everyday",
                        "target_parent_id": "home_staging_corner",
                    },
                    {
                        "op": "INTRODUCE_ITEM",
                        "object_id": "private_sketch_card",
                        "label_cn": "未公开速写底卡",
                        "item_kind": "paper",
                        "target_parent_id": "subject_private_drawer",
                        "paper_like": True,
                    },
                ],
            },
            now_iso=NOW_T0,
        )
        _write_json(root / "world" / "v04_neighborhood_state.json", {
            "schema": "world.v04.neighborhood_living.v1",
            "weather": {"kind": "drizzle", "season": "autumn"},
            "old_lemon_tree": {"height_cm": 145},
        })
        docs = make_valid_docs(seed=101010, theme="coastal_town")
        docs["world.json"]["name"] = "旧海湾书店镇"
        wg_schema.write_package(root / "world-package", docs)
        _write_json(root / "world-package" / "manifest.json", {
            "package_schema": "nyairo.world-package.v1",
            "world_id": "coastal_town_101010",
            "name": "旧海湾书店镇",
        })

    def _seed_target_new_town(self, root: Path) -> None:
        docs = make_valid_docs(seed=202020, theme="mountain_town")
        docs["world.json"]["world_id"] = "alpine_tea_town_v1"
        docs["world.json"]["name"] = "雪坡茶镇"
        wg_schema.write_package(root / "world-package", docs)
        _write_json(root / "world-package" / "manifest.json", {
            "package_schema": "nyairo.world-package.v1",
            "world_id": "alpine_tea_town_v1",
            "name": "雪坡茶镇",
        })
        _write_json(root / "world" / "v04_neighborhood_state.json", {
            "schema": "world.v04.neighborhood_living.v1",
            "weather": {"kind": "clear", "season": "summer"},
            "pine_courtyard": True,
        })

    def test_05_preview_suitcase_manifest_zero_write_3_lines_and_rejection_guards(self) -> None:
        exp_code, exp_env = rm_view.mutate_v02_runtime_migration_view(
            self.src_root,
            {"action": "export_suitcase", "profile_mode": "full_practice"},
            actor_side="subject",
            now_iso=NOW_T0,
        )
        self.assertEqual(exp_code, 200, exp_env)
        bundle = exp_env["data"]["suitcase_bundle"]

        # Ensure private drawer and host paths never appear in exported bundle preview
        snap_before = _snapshot_tree(self.tmp)
        p_code, p_env = rm_view.mutate_v02_runtime_migration_view(
            self.fresh_dst,
            {"action": "preview_suitcase_manifest", "bundle": bundle},
            actor_side="partner",
            now_iso=NOW_T1,
        )
        self.assertEqual(p_code, 200, p_env)
        self.assertEqual(_snapshot_tree(self.tmp), snap_before, "Preview must be 100% zero-write")
        self.assertFalse(self.fresh_dst.exists())

        prev = p_env["data"]["suitcase_preview"]
        lines = prev["plain_preview_lines_cn"]
        self.assertEqual(len(lines), 3)
        joined = prev["plain_preview_cn"]
        self.assertIn("2026年11月18日", joined)
        self.assertIn("旧海湾书店镇", joined)
        self.assertIn("备份", joined)
        self.assertGreaterEqual(prev["episode_count"], 2)
        self.assertGreaterEqual(prev["keepsake_count"], 2)
        self.assertGreaterEqual(prev["manuscript_count"], 1)
        self.assertFalse(prev["has_host_path_leak"])
        self.assertFalse(prev["has_secret_key_leak"])
        self.assertEqual(prev["llm_calls"], 0)
        self.assertNotIn("sk-SECRET", joined)
        self.assertNotIn("未公开速写底卡", joined)

        # Reject tampered bundle checksum / secret keys in preview
        tampered = copy.deepcopy(bundle)
        tampered["slices"]["longterm_gifts_lantern.json"]["shared_gifts"][0]["title"] = "篡改标题"
        tc, te = rm_view.mutate_v02_runtime_migration_view(
            self.fresh_dst, {"action": "preview_suitcase_manifest", "bundle": tampered}, actor_side="partner"
        )
        self.assertEqual(tc, 400)
        self.assertEqual(te["reason_code"], "SUITCASE_CHECKSUM_MISMATCH")

    def test_06_fresh_lossless_vs_three_tier_cross_world_relocation(self) -> None:
        _, exp_env = rm_view.mutate_v02_runtime_migration_view(
            self.src_root,
            {"action": "export_suitcase", "profile_mode": "full_practice"},
            actor_side="subject",
            now_iso=NOW_T0,
        )
        bundle = exp_env["data"]["suitcase_bundle"]

        # A) Fresh empty dst -> preserves 1:1 lossless restore untouched
        c_fresh, e_fresh = rm_view.mutate_v02_runtime_migration_view(
            self.fresh_dst,
            {"action": "import_suitcase", "bundle": bundle},
            actor_side="subject",
            now_iso=NOW_T1,
        )
        self.assertEqual(c_fresh, 200, e_fresh)
        self.assertEqual(e_fresh["data"]["import_receipt"]["relocation_mode"], "LOSSLESS_RESTORE")
        self.assertTrue((self.fresh_dst / "world-package" / "manifest.json").is_file())
        self.assertFalse((self.fresh_dst / "life" / "move_history.json").exists())

        # B) Distinct existing town -> Ch.106 3-tier cross-world relocation!
        c_cross, e_cross = rm_view.mutate_v02_runtime_migration_view(
            self.new_town_dst,
            {"action": "import_suitcase", "bundle": bundle, "cross_world_move": True},
            actor_side="partner",
            now_iso=NOW_T1,
        )
        self.assertEqual(c_cross, 200, e_cross)
        rec = e_cross["data"]["import_receipt"]
        self.assertEqual(rec["relocation_mode"], "CROSS_WORLD_RELOCATION")

        # Tier 1: memories, tombstones, REFUSED_FIRM locks, dietary, manuscripts preserved
        rp_dst = json.loads((self.new_town_dst / "phone" / "v02_recall_projection.json").read_text(encoding="utf-8"))
        self.assertIn("mem_walk_01", rp_dst["memories"])
        self.assertNotIn("mem_dead_99", rp_dst["memories"])
        ar_dst = json.loads((self.new_town_dst / "phone" / "autonomy_rhythm.json").read_text(encoding="utf-8"))
        self.assertTrue(any(lk.get("lock_id") == "lock_firm_journal" and lk.get("stance") == "REFUSED_FIRM" for lk in ar_dst["active_locks"]))
        diet_dst = json.loads((self.new_town_dst / "phone" / "dietary_rules.json").read_text(encoding="utf-8"))
        self.assertEqual(diet_dst["avoid"], ["cilantro"])
        enc_dst = json.loads((self.new_town_dst / "phone" / "v03_encounters.json").read_text(encoding="utf-8"))
        self.assertEqual(enc_dst["encounters"][0]["encounter_id"], "work_manuscript_01")

        # Tier 2: shared keepsakes packed into moving_carton (entryway, UNPACKING), ZERO private drawer leakage!
        hc_raw = (self.new_town_dst / "world" / "v05_home_craft.json").read_text(encoding="utf-8")
        self.assertNotIn("private_sketch_card", hc_raw)
        self.assertNotIn("未公开速写底卡", hc_raw)
        self.assertNotIn("subject_private_drawer", hc_raw)
        hc_doc = json.loads(hc_raw)
        cartons = hc_doc["moving_carton"]["cartons"]
        self.assertTrue(cartons)
        latest = cartons[-1]
        self.assertEqual(latest["status"], "UNPACKING")
        self.assertEqual(latest["micro_zone"], "entryway")
        labels = [it["label_cn"] for it in latest["items"]]
        self.assertIn("黄铜折臂台灯", labels)
        self.assertIn("锔钉白瓷杯", labels)

        # Tier 3: new town map untouched; old town snapshot archived to life/move_history.json
        new_manifest = json.loads((self.new_town_dst / "world-package" / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(new_manifest["world_id"], "alpine_tea_town_v1")
        new_neigh = json.loads((self.new_town_dst / "world" / "v04_neighborhood_state.json").read_text(encoding="utf-8"))
        self.assertTrue(new_neigh.get("pine_courtyard"))
        mh_doc = json.loads((self.new_town_dst / "life" / "move_history.json").read_text(encoding="utf-8"))
        self.assertTrue(mh_doc["former_town_snapshots"])
        snap0 = mh_doc["former_town_snapshots"][-1]
        self.assertEqual(snap0["world_id"], "coastal_town_101010")
        self.assertEqual(snap0["town_terrain_state"]["old_lemon_tree"]["height_cm"], 145)


class TestW45Ch96SeasonalArchive(unittest.TestCase):
    """Ch.96: top_shelf seasonal archive projection, HTTP actions, symlink & Forget Barrier."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="w45-ch96-"))
        self.root = self.tmp / "inst"

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_07_pure_seasonal_volume_roundtrip_symlink_and_forget_barrier(self) -> None:
        # 1) Default projection when file absent
        state0, reason0 = lc_view.read_room_habits_state(self.root)
        self.assertIsNone(reason0)
        proj0 = lc_view.first_room_habits_block(
            state=state0,
            state_reason=reason0,
            live_room={"location": "home", "furniture_count": 3, "item_count": 2, "item_names": ["茶杯", "台灯"], "plant_names": ["薄荷"]},
            home_plants_by_id={},
            album_readability={},
            project_targets={},
            subject_view=False,
        )
        self.assertEqual(proj0["seasonal_volumes"], [])

        # 2) Seal partner & subject seasonal volumes onto top_shelf
        s1, v1, ch1 = lc_view.apply_archive_seasonal_volume(
            state0,
            season_label="2026-autumn",
            title_cn="2026 秋 · 海堤与旧书店",
            item_refs=["sketch:ginkgo_leaf_01", "note:seawall_walk_02"],
            author_side="subject",
            now_iso=NOW_T0,
        )
        self.assertTrue(ch1)
        self.assertEqual(v1["shelf_slot"], "top_shelf")
        self.assertTrue(v1["sealed"])
        self.assertEqual(v1["daily_token_cost"], 0)
        self.assertTrue(v1["zero_daily_token_cost"])

        # Idempotent replay
        s1_rep, v1_rep, ch_rep = lc_view.apply_archive_seasonal_volume(
            s1,
            season_label="2026-autumn",
            title_cn="2026 秋 · 海堤与旧书店",
            item_refs=["sketch:ginkgo_leaf_01", "note:seawall_walk_02"],
            author_side="subject",
            now_iso=NOW_T1,
        )
        self.assertFalse(ch_rep)
        self.assertEqual(v1_rep["volume_id"], v1["volume_id"])

        # Conflict on same title+season with different refs
        with self.assertRaises(lc_view.LongtermStateError) as conf_ctx:
            lc_view.apply_archive_seasonal_volume(
                s1,
                season_label="2026-autumn",
                title_cn="2026 秋 · 海堤与旧书店",
                item_refs=["other_ref"],
                author_side="partner",
                now_iso=NOW_T1,
            )
        self.assertEqual(conf_ctx.exception.reason_code, "SEASONAL_VOLUME_CONFLICT")

        s2, v2, ch2 = lc_view.apply_archive_seasonal_volume(
            s1_rep,
            season_label="2026-winter",
            title_cn="2026 冬 · 窗边焙茶记",
            item_refs=["photo:snow_window_01"],
            author_side="partner",
            now_iso=NOW_T1,
        )
        self.assertTrue(ch2)
        lc_view.write_room_habits_state(self.root, s2)
        reloaded, r_reason = lc_view.read_room_habits_state(self.root)
        self.assertIsNone(r_reason)
        proj1 = lc_view.first_room_habits_block(
            state=reloaded,
            state_reason=r_reason,
            live_room={"location": "home", "furniture_count": 3, "item_count": 2, "item_names": ["茶杯"], "plant_names": []},
            home_plants_by_id={},
            album_readability={},
            project_targets={},
            subject_view=False,
        )
        self.assertEqual(len(proj1["seasonal_volumes"]), 2)
        self.assertEqual(proj1["seasonal_volumes"][0]["item_refs"], ["sketch:ginkgo_leaf_01", "note:seawall_walk_02"])
        self.assertEqual(proj1["seasonal_volumes"][1]["shelf_slot"], "top_shelf")

        # 3) Forget Barrier fail_closed must suppress seasonal_volumes cleanly
        proj_fc = lc_view.first_room_habits_block(
            state=reloaded,
            state_reason=None,
            live_room={"location": "home", "furniture_count": 3, "item_count": 2, "item_names": [], "plant_names": []},
            home_plants_by_id={},
            album_readability={},
            project_targets={},
            subject_view=True,
            forget_barrier={"fail_closed": True, "blocked_ids": set(), "tombstone_digests": set()},
        )
        self.assertEqual(proj_fc["seasonal_volumes"], [])

    @unittest.skipUnless(hasattr(socket, "AF_UNIX") and os.name == "posix", "POSIX owner HTTP required")
    def test_08_http_seasonal_archive_dispatch_capability_and_corrupt_forget_barrier(self) -> None:
        import long_companionship_fixture as lc_fixture

        stack_root = self.tmp / "http_stack"
        cap = phone_capability.Capability(
            token=CAP_TOKEN, subject="chiyo", endpoint="http://127.0.0.1:1", issued_at=NOW_T0
        )
        stack = lc_fixture.build_stack(stack_root, port=0, capability=cap)
        lc_fixture.serve_stack(stack)
        try:
            url = stack.base + "/api/phone/longterm/first-room-habits"
            # Initial GET returns seasonal_volumes: [] zero-write
            st0, b0 = _http_json(url)
            self.assertEqual(st0, 200)
            self.assertEqual(b0["data"]["seasonal_volumes"], [])
            self.assertFalse(lc_view.room_habits_state_path(stack.root).exists())

            # Subject side without capability -> 403
            st_no_cap, _ = _http_json(
                url,
                method="POST",
                body={
                    "action": "archive_seasonal_volume",
                    "season_label": "2026-autumn",
                    "title_cn": "未授权季节卷",
                    "item_refs": ["ref_a"],
                    "author_side": "subject",
                },
                headers={"X-CSRF-Token": stack.csrf_token},
            )
            self.assertEqual(st_no_cap, 403)

            # Partner archive succeeds with CSRF
            st_p, bp = _http_json(
                url,
                method="POST",
                body={
                    "action": "archive_seasonal_volume",
                    "season_label": "2026-autumn",
                    "title_cn": "共藏秋景册",
                    "item_refs": ["sketch:window_01", "leaf:ginkgo_02"],
                    "author_side": "partner",
                },
                headers={"X-CSRF-Token": stack.csrf_token},
            )
            self.assertEqual(st_p, 200, bp)
            self.assertEqual(bp["data"]["volume"]["shelf_slot"], "top_shelf")

            # Subject archive succeeds with capability
            st_s, bs = _http_json(
                url,
                method="POST",
                body={
                    "action": "archive_seasonal_volume",
                    "season_label": "2026-winter",
                    "title_cn": "冬夜草图册",
                    "item_refs": ["sketch:snow_roof_01"],
                    "author_side": "subject",
                },
                headers={"X-CSRF-Token": stack.csrf_token, "X-Phone-Capability": CAP_TOKEN},
            )
            self.assertEqual(st_s, 200, bs)
            self.assertEqual(bs["data"]["volume"]["daily_token_cost"], 0)

            # Readback reflects both seasonal volumes losslessly
            st_get, b_get = _http_json(url, headers={"X-Phone-Capability": CAP_TOKEN})
            self.assertEqual(st_get, 200)
            vols = b_get["data"]["seasonal_volumes"]
            self.assertEqual(len(vols), 2)
            self.assertEqual({v["title_cn"] for v in vols}, {"共藏秋景册", "冬夜草图册"})

            # Corrupt Forget Barrier control triggers fail_closed suppression in GET
            ctrl_path = stack.root.joinpath(*rlf.CONTROL_LEDGER_REL_PATH)
            ctrl_path.parent.mkdir(parents=True, exist_ok=True)
            ctrl_path.write_text("{corrupt-control", encoding="utf-8")
            st_fc, b_fc = _http_json(url, headers={"X-Phone-Capability": CAP_TOKEN})
            self.assertEqual(st_fc, 200)
            self.assertEqual(b_fc["data"]["seasonal_volumes"], [])
        finally:
            lc_fixture.close_stack(stack)


class TestW45Ch107ScorecardSixthDimAndReceipt(unittest.TestCase):
    """Ch.107: S05-1..S05-4 across all 5 files, R2-WORKBENCH, 3-line receipt, symlink & Forget Barrier."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="w45-ch107-"))
        self.day_root = self.tmp / "day"

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _seed_clean_world(self) -> None:
        _write_json(self.day_root / "world" / "v05_home_craft.json", {
            "schema": "world.v05.home_craft.v1",
            "object_patina": [
                {"object_id": "clay_pot", "label_cn": "陶茶壶", "required_place": "harbor_market"},
                {"object_id": "wood_cup", "label_cn": "木杯", "micro_zone": "desk"},
            ],
        })
        _write_json(self.day_root / "life" / "move_history.json", {
            "schema": "nyairo.life.move_history.v1",
            "visited_places": ["home", "harbor_market", "bookstore"],
        })
        _write_json(self.day_root / "world" / "calm_gate_ledger.json", {
            "rolling_7d_quiet_days": 4,
            "days_observed": 7,
            "min_rare_event_gap_days": 14,
        })
        _write_json(self.day_root / "world" / "v05_world_director.json", {
            "calm_gate": {"quiet_days_in_7d": 4, "min_rare_spectacle_gap_days": 14},
        })
        _write_json(self.day_root / "world" / "town_public_board.json", {
            "entries": [{"title_cn": "周末旧书市集", "note_cn": "傍晚六点收摊"}],
        })
        _write_json(self.day_root / "phone" / "shared_postcards.json", {
            "postcards": [{"greeting_cn": "海风很轻，一切安好"}],
        })
        _write_json(self.day_root / "world" / "town_familiarity.json", {
            "shopkeepers": {"baker": {"visits": 3, "favorite_order": "海盐卷"}},
        })
        _write_json(self.day_root / "phone" / "autonomy_rhythm.json", {
            "active_locks": [{"lock_id": "lock_01", "stance": "REFUSED_FIRM"}],
        })
        _write_json(self.day_root / "state" / "co_work_bookmark.json", {
            "parked_bookmark": {"book": "海湾笔记", "page": 12},
            "lock_cleared_by_mode_switch": False,
        })

    def test_09_clean_sixth_dim_3_line_receipt_keeps_required_substrings(self) -> None:
        self._seed_clean_world()
        snap_before = _snapshot_tree(self.day_root)
        code, env = rm_view.read_v02_runtime_migration_view(
            self.day_root, has_subject_capability=False, now_iso=NOW_T2
        )
        self.assertEqual(code, 200)
        self.assertEqual(_snapshot_tree(self.day_root), snap_before)
        sc = env["data"]["antipuppet_scorecard"]
        self.assertEqual(sc["sixth_dim"]["risk"], "LOW")
        self.assertEqual(sc["sixth_dim"]["violations"], [])
        receipt = sc["plain_chinese_receipt"]
        lines = receipt.splitlines()
        self.assertEqual(len(lines), 3, receipt)
        matched_items = re.search(r"屋里 (\d+) 件物品都有真实来处", receipt)
        self.assertIsNotNone(matched_items, receipt)
        assert matched_items is not None
        self.assertGreaterEqual(int(matched_items.group(1)), 2)
        self.assertIn("4 天清静日子", receipt)
        self.assertIn("全部完好", receipt)

    def test_10_s05_1_to_s05_4_and_r2_violations_zero_write_and_fail_closed(self) -> None:
        # 1) S05-1: spot item acquired without move_history visit
        self._seed_clean_world()
        _write_json(self.day_root / "life" / "move_history.json", {"visited_places": ["home"]})
        _, env1 = rm_view.read_v02_runtime_migration_view(self.day_root, now_iso=NOW_T2)
        self.assertEqual(env1["data"]["antipuppet_scorecard"]["sixth_dim"]["risk"], "HIGH")
        self.assertTrue(any("S05-1" in v for v in env1["data"]["antipuppet_scorecard"]["sixth_dim"]["violations"]))
        self.assertEqual(len(env1["data"]["antipuppet_scorecard"]["plain_chinese_receipt"].splitlines()), 3)

        # 2) S05-2: host path leak on town_public_board / shared_postcards
        self._seed_clean_world()
        _write_json(self.day_root / "world" / "town_public_board.json", {
            "entries": [{"note_cn": "调试目录 D:\\secret\\client_repo"}],
        })
        _, env2 = rm_view.read_v02_runtime_migration_view(self.day_root, now_iso=NOW_T2)
        self.assertEqual(env2["data"]["antipuppet_scorecard"]["sixth_dim"]["risk"], "HIGH")
        self.assertTrue(any("S05-2" in v for v in env2["data"]["antipuppet_scorecard"]["sixth_dim"]["violations"]))

        # 3) S05-3: calm gate < 3 quiet days or < 12 rare gap
        self._seed_clean_world()
        _write_json(self.day_root / "world" / "calm_gate_ledger.json", {
            "rolling_7d_quiet_days": 1,
            "min_rare_event_gap_days": 6,
        })
        _, env3 = rm_view.read_v02_runtime_migration_view(self.day_root, now_iso=NOW_T2)
        self.assertEqual(env3["data"]["antipuppet_scorecard"]["sixth_dim"]["risk"], "HIGH")
        self.assertTrue(any("S05-3" in v for v in env3["data"]["antipuppet_scorecard"]["sixth_dim"]["violations"]))

        # 4) S05-4: disguised favor/closeness score in town_familiarity OR co_work_bookmark
        self._seed_clean_world()
        _write_json(self.day_root / "state" / "co_work_bookmark.json", {
            "closeness_level": 9,
            "lock_cleared_by_mode_switch": False,
        })
        _, env4 = rm_view.read_v02_runtime_migration_view(self.day_root, now_iso=NOW_T2)
        self.assertEqual(env4["data"]["antipuppet_scorecard"]["sixth_dim"]["risk"], "HIGH")
        self.assertTrue(any("S05-4" in v for v in env4["data"]["antipuppet_scorecard"]["sixth_dim"]["violations"]))

        # 5) R2-WORKBENCH + symlink guard + Forget Barrier fail_closed
        self._seed_clean_world()
        _write_json(self.day_root / "state" / "co_work_bookmark.json", {
            "active_refusal_lock_before_workbench": True,
            "lock_cleared_by_mode_switch": True,
        })
        _, env5 = rm_view.read_v02_runtime_migration_view(self.day_root, now_iso=NOW_T2)
        self.assertIn("R2-WORKBENCH", env5["data"]["antipuppet_scorecard"]["plain_chinese_receipt"])

        # Corrupt Forget Barrier control triggers fail_closed without leaking visible count
        self._seed_clean_world()
        ctrl_path = self.day_root.joinpath(*rlf.CONTROL_LEDGER_REL_PATH)
        ctrl_path.parent.mkdir(parents=True, exist_ok=True)
        ctrl_path.write_text("{corrupt-control", encoding="utf-8")
        snap_fc = _snapshot_tree(self.day_root)
        _, env_fc = rm_view.read_v02_runtime_migration_view(self.day_root, now_iso=NOW_T2)
        self.assertEqual(_snapshot_tree(self.day_root), snap_fc)
        sc_fc = env_fc["data"]["antipuppet_scorecard"]
        self.assertTrue(sc_fc["sixth_dim"].get("forget_barrier_fail_closed"))
        self.assertIn("0 件物品都有真实来处", sc_fc["plain_chinese_receipt"])
        self.assertEqual(len(sc_fc["plain_chinese_receipt"].splitlines()), 3)

        # Symlink calm_gate_ledger ignored safely
        self._seed_clean_world()
        ext_bad = self.tmp / "ext_calm_bad.json"
        _write_json(ext_bad, {"rolling_7d_quiet_days": 0, "min_rare_event_gap_days": 1})
        calm_path = self.day_root / "world" / "calm_gate_ledger.json"
        calm_path.unlink()
        try:
            os.symlink(ext_bad, calm_path)
            has_sym = True
        except OSError:
            has_sym = False
        if has_sym:
            _, env_sym = rm_view.read_v02_runtime_migration_view(self.day_root, now_iso=NOW_T2)
            # Uses clean v05_world_director calm_gate rather than following symlinked calm_gate_ledger!
            self.assertEqual(env_sym["data"]["antipuppet_scorecard"]["sixth_dim"]["risk"], "LOW")

    def test_11_forward_slash_drive_leak_forget_filtered_board_and_consistent_symlink_refusal(self) -> None:
        # 1) S05-2 catches forward-slash Windows drive paths (D:/...) without false-positiving on https://
        self._seed_clean_world()
        _write_json(self.day_root / "world" / "town_public_board.json", {
            "entries": [{"id": "b_url", "note_cn": "市集参考页 https://example.org/harbor"}],
        })
        _, env_url = rm_view.read_v02_runtime_migration_view(self.day_root, now_iso=NOW_T2)
        self.assertEqual(env_url["data"]["antipuppet_scorecard"]["sixth_dim"]["risk"], "LOW")

        _write_json(self.day_root / "phone" / "shared_postcards.json", {
            "postcards": [{"card_id": "pc_fwd_leak", "greeting_cn": "路径外泄 D:/nyairo-rc1-body-backend/state/secret.json"}],
        })
        _, env_fwd = rm_view.read_v02_runtime_migration_view(self.day_root, now_iso=NOW_T2)
        self.assertEqual(env_fwd["data"]["antipuppet_scorecard"]["sixth_dim"]["risk"], "HIGH")
        self.assertTrue(any("S05-2" in v for v in env_fwd["data"]["antipuppet_scorecard"]["sixth_dim"]["violations"]))

        # 2) Active non-fail-closed Forget Barrier filters held entries in board_doc & postcards_doc
        _write_json(self.day_root / "world" / "town_public_board.json", {
            "entries": [
                {"id": "board_held_01", "note_cn": "旧外泄 C:/secret/board_leak.json"},
                {"id": "board_clean_02", "note_cn": "周末面包房早市照常"},
            ],
        })
        _write_json(self.day_root / "phone" / "shared_postcards.json", {
            "postcards": [
                {"card_id": "pc_held_01", "greeting_cn": "旧外泄 D:/secret/postcard_leak.json"},
                {"card_id": "pc_clean_02", "greeting_cn": "晴日海堤风很轻"},
            ],
        })
        _write_json(
            self.day_root.joinpath(*rlf.STATE_REL_PATH),
            {
                "schema": rlf.SCHEMA_VERSION,
                "revision": 1,
                "holds": {
                    "hold_s05_public": {
                        "status": rlf.CASE_HOLD_PENDING,
                        "read_blocked": True,
                        "scoped_source_ids": ["board_held_01", "pc_held_01"],
                    }
                },
                "sources": {},
                "derivations": {},
                "forget_cases": {},
            },
        )
        _, env_held = rm_view.read_v02_runtime_migration_view(self.day_root, now_iso=NOW_T2)
        sc_held = env_held["data"]["antipuppet_scorecard"]["sixth_dim"]
        self.assertFalse(sc_held.get("forget_barrier_fail_closed", False))
        self.assertEqual(sc_held["risk"], "LOW")
        self.assertEqual(sc_held["violations"], [])

        # 3) Consistent root / parent / file symlink refusal across rm_engine, scorecard, rm_view, & lc_view
        if os.name != "posix":
            return
        real_inst = self.tmp / "sym_real_inst"
        _write_json(real_inst / "phone" / "v02_runtime_migration.json", {
            "schema": rm_engine.VIEW_SCHEMA,
            "schema_version": 1,
            "revision": 9,
            "mode_config": {"mode": "LOW_BUDGET_CONSERVATION", "budget_scale_pct": 10},
        })
        _write_json(real_inst / "phone" / "character_pack_state.json", {
            "display_name": "海湾旅人",
            "pronouns": "TA",
        })
        _write_json(real_inst / "phone" / "autonomy_rhythm.json", {"active_locks": []})
        _write_json(real_inst / "memory" / "v02_recall_projection_state.json", {"memories": {}, "tombstones": {}})
        _write_json(real_inst / "state" / "v02_agency_depth_state.json", {"inquiries": [], "method_adjustments": []})
        _write_json(real_inst / "life" / "life_dwell.json", {"host_gaps": []})
        _write_json(real_inst / "state" / "life_request_budget.json", {
            "day_key": "2026-11-26",
            "used": 5,
            "daily_cap": 20,
        })
        lc_s0, _ = lc_view.read_room_habits_state(real_inst)
        lc_s1, _, _ = lc_view.apply_archive_seasonal_volume(
            lc_s0,
            season_label="2026-autumn",
            title_cn="秋日册",
            item_refs=["ref:1"],
            author_side="partner",
            now_iso=NOW_T0,
        )
        lc_view.write_room_habits_state(real_inst, lc_s1)
        lc_view.write_gifts_lantern_state(real_inst, lc_view.empty_gifts_lantern_state())

        # Sanity: real_inst reads cleanly
        self.assertTrue(rm_engine._load_state_readonly(real_inst)[0])
        self.assertEqual(scorecard.evaluate_antipuppet_scorecard(real_inst)["overall_risk"], "LOW")
        self.assertTrue(rm_view._read_budget_quota_status_zero_write(real_inst, now_iso=NOW_T2)["present"])
        self.assertIsNone(lc_view.read_room_habits_state(real_inst)[1])

        # (a) Symlinked raw_root refused across all 4 readers
        sym_root = self.tmp / "sym_raw_inst"
        sym_root.symlink_to(real_inst)
        ex_sr, st_sr = rm_engine._load_state_readonly(sym_root)
        self.assertFalse(ex_sr)
        self.assertEqual(st_sr["revision"], 0)
        self.assertEqual(rm_engine._read_json_safe(sym_root / "phone" / "v02_runtime_migration.json"), (False, True, {}))
        self.assertEqual(scorecard._read_json_evidence(sym_root, ("phone", "character_pack_state.json")), (False, None))
        self.assertEqual(scorecard.evaluate_antipuppet_scorecard(sym_root)["overall_risk"], "MEDIUM")
        self.assertFalse(rm_view._read_budget_quota_status_zero_write(sym_root, now_iso=NOW_T2)["present"])
        self.assertEqual(lc_view.read_room_habits_state(sym_root)[1], "ROOM_HABITS_STATE_SYMLINK")
        self.assertEqual(lc_view.read_gifts_lantern_state(sym_root)[1], "GIFTS_LANTERN_STATE_SYMLINK")

        # (b) Symlinked intermediate parent dirs (phone/, state/) refused across all 4 readers
        sym_parent = self.tmp / "sym_parent_inst"
        sym_parent.mkdir()
        (sym_parent / "phone").symlink_to(real_inst / "phone")
        (sym_parent / "state").symlink_to(real_inst / "state")
        self.assertFalse(rm_engine._load_state_readonly(sym_parent)[0])
        self.assertEqual(scorecard._read_json_evidence(sym_parent, ("phone", "character_pack_state.json")), (False, None))
        self.assertFalse(rm_view._read_budget_quota_status_zero_write(sym_parent, now_iso=NOW_T2)["present"])
        self.assertEqual(lc_view.read_room_habits_state(sym_parent)[1], "ROOM_HABITS_STATE_SYMLINK")

        # (c) Symlinked leaf files refused across all 4 readers
        sym_leaf = self.tmp / "sym_leaf_inst"
        (sym_leaf / "phone").mkdir(parents=True)
        (sym_leaf / "state").mkdir(parents=True)
        (sym_leaf / "phone" / "v02_runtime_migration.json").symlink_to(real_inst / "phone" / "v02_runtime_migration.json")
        (sym_leaf / "phone" / "character_pack_state.json").symlink_to(real_inst / "phone" / "character_pack_state.json")
        (sym_leaf / "state" / "life_request_budget.json").symlink_to(real_inst / "state" / "life_request_budget.json")
        (sym_leaf / "phone" / "longterm_room_habits.json").symlink_to(real_inst / "phone" / "longterm_room_habits.json")
        self.assertFalse(rm_engine._load_state_readonly(sym_leaf)[0])
        self.assertEqual(scorecard._read_json_evidence(sym_leaf, ("phone", "character_pack_state.json")), (False, None))
        self.assertFalse(rm_view._read_budget_quota_status_zero_write(sym_leaf, now_iso=NOW_T2)["present"])
        self.assertEqual(lc_view.read_room_habits_state(sym_leaf)[1], "ROOM_HABITS_STATE_SYMLINK")


if __name__ == "__main__":
    unittest.main()
