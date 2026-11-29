#!/usr/bin/env python3
"""Wave 39 acceptance tests: Forget Barrier hardening, Pocket Tape Recipes (Ch.113 §一),
Windowsill Herb Cuttings (Ch.113 §二), Path-Free Cowork Wrap Sheet (Ch.115 §五),
and Non-Expiring Special-Day Keepsakes (Ch.92).

Verifies (100% offline, llm_calls == 0):
1. Forget Barrier hardening on `read_home_craft_snapshot` & `_load_state_zero_write`:
   - 100% zero-write on missing, empty, populated, symlinked, and corrupt-barrier roots;
   - Parent + leaf symlink guard returns `barrier_blocked=True` (`UNSAFE_SYMLINK`) without reading symlink target;
   - Corrupt RLF authority triggers `fail_closed` (`barrier_blocked=True`, empty collections);
   - Active Forget holds / tombstones filter `object_patina`, `parallel_postcards`, `pocket_tapes`,
     `herb_pots`, `cowork_wrap_sheets`, and `special_day_keepsakes` via `is_entity_forget_blocked`.
2. Ch.113 §一 Pocket Tape Recipes (`.nyairo-tape.json`):
   - `export_pocket_tape` & `import_pocket_tape` enforce `schema == "nyairo.pocket_tape.v1"`,
     JSON byte size `<= 4096`, `base_freq_hz` `60.0..4000.0`, `master_gain` `0.0..0.35`,
     `rain_density`/`hearth_crackle` `0.0..1.0`, `distant_train_per_hour` `0..6`,
     `window_open_muffle_factor` `0.35..1.0`;
   - Reject (`400 UNSAFE_TAPE_RECIPE`) `<script`, `http://`, `https://`, `eval(`, host paths
     (`C:\\`, `/root/`, `/home/`, `/Users/`), oversized JSON, wrong schema, or unknown executable keys.
3. Ch.113 §二 Windowsill Herb Cuttings (`.nyairo-seed.json`):
   - `plant_or_import_seed_card` supports all 4 herb kinds (`mint`, `basil`, `rosemary`, `lemon_balm`)
     and `.nyairo-seed.json` import;
   - `export_cutting_seed_card` requires `grown_days >= 10` (from `planted_at` vs `now_iso` or `grown_days`),
     raising `409 HERB_TOO_YOUNG_FOR_CUTTING` when `< 10`, and increments `lineage_generation + 1`
     with host paths & OS usernames scrubbed;
   - `harvest_herb_leaf` returns strictly vegetarian herb leaves (`薄荷叶`/`罗勒叶`/`迷迭香枝`/`香蜂草叶`).
4. Ch.115 §五 Path-Free Cowork Wrap Sheet:
   - `record_cowork_wrap_sheet` requires `duration_minutes >= 25` or `dialogue_rounds >= 6`
     (else `409 COWORK_SESSION_TOO_BRIEF`);
   - Rejects (`400 PATH_LEAK_FORBIDDEN`) Windows/POSIX paths and code file extensions
     (`C:\\`, `/mnt/`, `/root/`, `/home/`, `/Users/`, `.py`, `.go`, `.js`, `\\`);
   - Retains at most `16` sheets.
5. Ch.92 Non-Expiring Special-Day Keepsakes:
   - `prepare_special_day_keepsake` supports `solar_term`, `move_in_milestone`, `declared_birthday`;
   - Raises `409 BIRTHDAY_NOT_DECLARED` if `occasion_kind == "declared_birthday"` and
     `declared_birthday_mmdd` is missing/blank;
   - Keepsakes sit on `"desk"` with `expires_at_midnight = False`, `missed_penalty = 0`, and stay
     visible in `read_home_craft_snapshot` days and months later.
6. HTTP view & route hygiene:
   - All 7 new actions registered in `PARTNER_ALLOWED_ACTIONS`, `SUBJECT_ALLOWED_ACTIONS`,
     `ACTION_ALLOWED_FIELDS`, and `handle_v05_home_craft_action`;
   - Frozen route counts (`LIFE_UPDATE_SURFACES == 37`, `GET_ROUTES == 24`);
   - Pure UTF-8 no BOM, pure LF (`\\n`), zero `unicode.So` emojis, zero meat/seafood words, neutral TA.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import tempfile
import threading
import unicodedata
import unittest
import urllib.request
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
for _p in (
    REPO_ROOT,
    REPO_ROOT / "chiyo_bundle",
    REPO_ROOT / "scripts",
    REPO_ROOT / "components" / "world" / "scripts",
    REPO_ROOT / "components" / "life" / "scripts",
    REPO_ROOT / "components" / "phone",
):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from chiyo_bundle import phone_tool  # noqa: E402
from components.life.scripts import v02_representation_lease_forget as forget_mod  # noqa: E402
from components.phone import server as phone_server  # noqa: E402
from components.phone import service as phone_service  # noqa: E402
from components.phone import v05_home_craft_view as craft_view  # noqa: E402
from components.world.scripts import v05_home_craft_engine as craft_engine  # noqa: E402
from scripts import v02_wall_clock_soak as soak_runner  # noqa: E402


FORBIDDEN_MEAT_SEAFOOD_WORDS: tuple[str, ...] = (
    "\u732a\u8089",
    "\u725b\u8089",
    "\u9e21\u8089",
    "\u9c7c",
    "\u867e",
    "\u8783",
    "\u57f9\u6839",
    "\u706b\u817f",
    "\u6392\u9aa8",
    "\u70e4\u9e2d",
    "\u7f8a\u8089",
    "\u70b8\u9e21",
    "\u725b\u8169",
)


def _snapshot_tree(root: Path) -> dict[str, tuple[int, int, str]]:
    snap: dict[str, tuple[int, int, str]] = {}
    if not root.exists() and not root.is_symlink():
        return snap
    if root.is_symlink():
        st = root.lstat()
        snap["<root_symlink>"] = (0, int(st.st_mtime_ns), "symlink")
        return snap
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root).as_posix()
        st = p.lstat()
        if p.is_symlink():
            snap[rel] = (0, int(st.st_mtime_ns), "symlink")
        elif p.is_file():
            snap[rel] = (
                int(st.st_size),
                int(st.st_mtime_ns),
                hashlib.sha256(p.read_bytes()).hexdigest(),
            )
        else:
            snap[rel] = (0, int(st.st_mtime_ns), "dir")
    return snap


def _write_json_lf(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    path.write_bytes(raw)


class TestWave39PocketToysCoworkAndSpecialDays(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="nyairo-w39-craft-")
        self.tmp = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_01_forget_barrier_fail_closed_entity_filtering_and_symlink_zero_write(self) -> None:
        # 1. Missing and empty day_root stay 100% zero-write and unblocked.
        missing_root = self.tmp / "nonexistent_day_root"
        snap_missing = craft_engine.read_home_craft_snapshot(
            missing_root, now_iso="2026-11-25T14:00:00+08:00"
        )
        self.assertFalse(missing_root.exists())
        self.assertFalse(snap_missing["barrier_blocked"])
        self.assertTrue(snap_missing["zero_write"])
        self.assertEqual(snap_missing["llm_calls"], 0)
        self.assertEqual(snap_missing["pocket_tapes"], [])
        self.assertEqual(snap_missing["herb_pots"], [])
        self.assertEqual(snap_missing["cowork_wrap_sheets"], [])
        self.assertEqual(snap_missing["special_day_keepsakes"], [])

        empty_root = self.tmp / "empty_day_root"
        empty_root.mkdir(parents=True, exist_ok=True)
        before_empty = _snapshot_tree(empty_root)
        code_v, body_v = craft_view.read_v05_home_craft_view(
            empty_root, now_iso="2026-11-25T14:00:00+08:00"
        )
        self.assertEqual(code_v, 200)
        self.assertFalse(body_v["barrier_blocked"])
        self.assertEqual(_snapshot_tree(empty_root), before_empty)

        # 2. Seed all Wave 39 + starter craft collections, then filter specific entities via Forget hold.
        populated = self.tmp / "populated_root"
        t_rec = craft_engine.export_pocket_tape(
            populated,
            title_cn="深夜壁炉雨声带",
            rain_density=0.7,
            hearth_crackle=0.4,
            distant_train_per_hour=2,
            base_freq_hz=180.0,
            master_gain=0.22,
            window_open_muffle_factor=0.6,
            now_iso="2026-11-25T20:00:00+08:00",
        )
        t_keep = craft_engine.export_pocket_tape(
            populated,
            title_cn="清晨窗风声带",
            rain_density=0.2,
            hearth_crackle=0.1,
            distant_train_per_hour=1,
            base_freq_hz=260.0,
            master_gain=0.15,
            window_open_muffle_factor=0.8,
            now_iso="2026-11-25T20:05:00+08:00",
        )
        p_rec = craft_engine.plant_or_import_seed_card(
            populated,
            herb_kind="mint",
            nickname_cn="小薄荷一盆",
            grown_days=12,
            now_iso="2026-11-25T20:10:00+08:00",
        )
        p_keep = craft_engine.plant_or_import_seed_card(
            populated,
            herb_kind="rosemary",
            nickname_cn="迷迭香小盆",
            grown_days=5,
            now_iso="2026-11-25T20:12:00+08:00",
        )
        w_rec = craft_engine.record_cowork_wrap_sheet(
            populated,
            duration_minutes=45,
            dialogue_rounds=8,
            focus_topic_cn="整理冬日读书摘录",
            warm_beverage_cn="热桂花乌龙",
            next_bookmark_cn="下次接着翻第四章",
            now_iso="2026-11-25T21:00:00+08:00",
        )
        k_rec = craft_engine.prepare_special_day_keepsake(
            populated,
            occasion_kind="solar_term",
            title_cn="小雪窗边松果压花卡",
            local_date="2026-11-22",
            now_iso="2026-11-22T18:00:00+08:00",
        )
        pc_rec = craft_engine.mint_parallel_postcard(
            populated,
            greeting_cn="山坡下起薄雾了",
            town_name_cn="海坡小镇",
            now_iso="2026-11-25T21:10:00+08:00",
        )

        _write_json_lf(
            populated.joinpath(*forget_mod.STATE_REL_PATH),
            {
                "schema": forget_mod.SCHEMA_VERSION,
                "revision": 1,
                "holds": {
                    "hold_w39_craft": {
                        "status": forget_mod.CASE_HOLD_PENDING,
                        "read_blocked": True,
                        "scoped_source_ids": [
                            "ceramic_mug",
                            t_rec["tape_id"],
                            p_rec["pot_id"],
                            w_rec["wrap_sheet_id"],
                            k_rec["keepsake_id"],
                            pc_rec["postcard_id"],
                        ],
                    }
                },
                "sources": {},
                "derivations": {},
                "forget_cases": {},
            },
        )

        before_filtered = _snapshot_tree(populated)
        snap_fg = craft_engine.read_home_craft_snapshot(
            populated, now_iso="2026-11-26T09:00:00+08:00"
        )
        self.assertEqual(_snapshot_tree(populated), before_filtered)
        self.assertFalse(snap_fg["barrier_blocked"])
        self.assertNotIn("ceramic_mug", [o["object_id"] for o in snap_fg["object_patina"]])
        self.assertIn("warm_desk_lamp", [o["object_id"] for o in snap_fg["object_patina"]])
        self.assertEqual([t["tape_id"] for t in snap_fg["pocket_tapes"]], [t_keep["tape_id"]])
        self.assertEqual([p["pot_id"] for p in snap_fg["herb_pots"]], [p_keep["pot_id"]])
        self.assertEqual(snap_fg["cowork_wrap_sheets"], [])
        self.assertEqual(snap_fg["special_day_keepsakes"], [])
        self.assertEqual(snap_fg["parallel_postcards"]["sent"], [])

        # 3. Corrupt Forget Barrier state -> fail_closed == True, barrier_blocked == True, empty collections, 0 writes.
        populated.joinpath(*forget_mod.STATE_REL_PATH).write_text("{corrupt_rlf_json", encoding="utf-8")
        before_fc = _snapshot_tree(populated)
        snap_fc = craft_engine.read_home_craft_snapshot(
            populated, now_iso="2026-11-26T09:05:00+08:00"
        )
        self.assertEqual(_snapshot_tree(populated), before_fc)
        self.assertTrue(snap_fc["barrier_blocked"])
        self.assertTrue(snap_fc["barrier_fail_closed"])
        self.assertEqual(snap_fc["object_patina"], [])
        self.assertEqual(snap_fc["pocket_tapes"], [])
        self.assertEqual(snap_fc["herb_pots"], [])
        self.assertEqual(snap_fc["cowork_wrap_sheets"], [])
        self.assertEqual(snap_fc["special_day_keepsakes"], [])
        self.assertEqual(snap_fc["parallel_postcards"]["sent"], [])
        self.assertEqual(snap_fc["parallel_postcards"]["received"], [])

        code_fc_view, body_fc_view = craft_view.read_v05_home_craft_view(
            populated, now_iso="2026-11-26T09:05:00+08:00"
        )
        self.assertEqual(code_fc_view, 200)
        self.assertTrue(body_fc_view["barrier_blocked"])
        self.assertEqual(body_fc_view["pocket_tapes"], [])
        self.assertEqual(_snapshot_tree(populated), before_fc)

        # 4. Symlink guard on leaf file, parent `world/` dir, and `day_root` (zero-write on read, 400 on write).
        if os.name == "posix":
            outside_state = self.tmp / "outside_craft_state.json"
            _write_json_lf(
                outside_state,
                {
                    "schema_version": craft_engine.STATE_SCHEMA,
                    "revision": 9,
                    "pocket_tapes": [{"tape_id": "tape_secret", "title_cn": "外部偷读"}],
                },
            )
            sym_leaf_root = self.tmp / "sym_leaf_root"
            (sym_leaf_root / "world").mkdir(parents=True, exist_ok=True)
            (sym_leaf_root / "world" / "v05_home_craft.json").symlink_to(outside_state)
            before_sym = _snapshot_tree(sym_leaf_root)

            loaded_state, exists_flag = craft_engine._load_state_zero_write(sym_leaf_root)
            self.assertFalse(exists_flag)
            self.assertEqual(loaded_state["object_patina"], [])
            self.assertEqual(loaded_state["pocket_tapes"], [])

            snap_sym = craft_engine.read_home_craft_snapshot(sym_leaf_root)
            self.assertTrue(snap_sym["barrier_blocked"])
            self.assertEqual(snap_sym["reason_code"], "UNSAFE_SYMLINK")
            self.assertEqual(snap_sym["pocket_tapes"], [])
            self.assertEqual(_snapshot_tree(sym_leaf_root), before_sym)

            c_sym_w, b_sym_w = craft_view.handle_v05_home_craft_action(
                sym_leaf_root,
                {"action": "export_pocket_tape", "title_cn": "测试拒绝软链"},
            )
            self.assertEqual(c_sym_w, 400)
            self.assertEqual(b_sym_w["reason_code"], "UNSAFE_SYMLINK")

            outside_dir = self.tmp / "outside_world_dir"
            outside_dir.mkdir(parents=True, exist_ok=True)
            sym_parent_root = self.tmp / "sym_parent_root"
            sym_parent_root.mkdir(parents=True, exist_ok=True)
            (sym_parent_root / "world").symlink_to(outside_dir)
            snap_sym_parent = craft_engine.read_home_craft_snapshot(sym_parent_root)
            self.assertTrue(snap_sym_parent["barrier_blocked"])
            self.assertEqual(snap_sym_parent["reason_code"], "UNSAFE_SYMLINK")

    def test_02_pocket_tape_export_import_clamping_and_unsafe_rejection(self) -> None:
        root_a = self.tmp / "tape_town_a"
        root_b = self.tmp / "tape_town_b"

        # Extreme out-of-range parameters get safely clamped into acoustic bounds.
        code_exp, body_exp = craft_view.handle_v05_home_craft_action(
            root_a,
            {
                "action": "export_pocket_tape",
                "title_cn": "冬夜雨檐与远途慢车",
                "rain_density": 4.2,
                "hearth_crackle": -0.8,
                "distant_train_per_hour": 99,
                "base_freq_hz": 18000.0,
                "master_gain": 0.95,
                "window_open_muffle_factor": 0.05,
                "operation_key": "op_tape_exp_1",
            },
            has_subject_capability=False,
            now_iso="2026-11-25T22:00:00+08:00",
        )
        self.assertEqual(code_exp, 200)
        rec = body_exp["action_receipt"]
        recipe = rec["tape_recipe"]
        self.assertEqual(recipe["schema"], "nyairo.pocket_tape.v1")
        self.assertLessEqual(rec["byte_length"], 4096)
        self.assertEqual(recipe["rain_density"], 1.0)
        self.assertEqual(recipe["hearth_crackle"], 0.0)
        self.assertEqual(recipe["distant_train_per_hour"], 6)
        self.assertEqual(recipe["base_freq_hz"], 4000.0)
        self.assertEqual(recipe["master_gain"], 0.35)
        self.assertEqual(recipe["window_open_muffle_factor"], 0.35)
        self.assertTrue(rec["filename"].endswith(".nyairo-tape.json"))

        # Lower-bound clamping check (base_freq_hz < 60 -> 60.0, master_gain < 0 -> 0.0, train < 0 -> 0).
        low_exp = craft_engine.export_pocket_tape(
            root_a,
            title_cn="极低频安静测试",
            rain_density=-1.0,
            hearth_crackle=0.5,
            distant_train_per_hour=-4,
            base_freq_hz=12.0,
            master_gain=-0.2,
            window_open_muffle_factor=2.5,
            now_iso="2026-11-25T22:01:00+08:00",
        )
        self.assertEqual(low_exp["tape_recipe"]["base_freq_hz"], 60.0)
        self.assertEqual(low_exp["tape_recipe"]["master_gain"], 0.0)
        self.assertEqual(low_exp["tape_recipe"]["distant_train_per_hour"], 0)
        self.assertEqual(low_exp["tape_recipe"]["window_open_muffle_factor"], 1.0)

        # Idempotent replay on operation_key does not duplicate tapes.
        code_replay, body_replay = craft_view.handle_v05_home_craft_action(
            root_a,
            {
                "action": "export_pocket_tape",
                "title_cn": "冬夜雨檐与远途慢车",
                "operation_key": "op_tape_exp_1",
            },
        )
        self.assertEqual(code_replay, 200)
        self.assertTrue(body_replay["action_receipt"]["idempotent_replay"])
        self.assertEqual(len(body_replay["pocket_tapes"]), 2)

        # Import exported `.nyairo-tape.json` string AND dict into root_b (both partner and subject).
        code_imp1, body_imp1 = craft_view.handle_v05_home_craft_action(
            root_b,
            {
                "action": "import_pocket_tape",
                "tape_json": rec["tape_json"],
                "operation_key": "op_tape_imp_str",
            },
            has_subject_capability=False,
            now_iso="2026-11-26T08:00:00+08:00",
        )
        self.assertEqual(code_imp1, 200)
        self.assertEqual(body_imp1["action_receipt"]["tape_recipe"]["title_cn"], "冬夜雨檐与远途慢车")
        self.assertEqual(body_imp1["action_receipt"]["tape_recipe"]["master_gain"], 0.35)

        code_imp2, body_imp2 = craft_view.handle_v05_home_craft_action(
            root_b,
            {
                "action": "import_pocket_tape",
                "tape_json": {
                    "schema": "nyairo.pocket_tape.v1",
                    "title_cn": "炉火微噼啪",
                    "rain_density": 0.3,
                    "hearth_crackle": 0.8,
                    "distant_train_per_hour": 1,
                    "base_freq_hz": 20.0,
                    "master_gain": 0.9,
                    "window_open_muffle_factor": 0.1,
                },
            },
            has_subject_capability=True,
            now_iso="2026-11-26T08:10:00+08:00",
        )
        self.assertEqual(code_imp2, 200)
        imp2_rec = body_imp2["action_receipt"]["tape_recipe"]
        self.assertEqual(imp2_rec["base_freq_hz"], 60.0)
        self.assertEqual(imp2_rec["master_gain"], 0.35)
        self.assertEqual(imp2_rec["window_open_muffle_factor"], 0.35)
        self.assertEqual(len(body_imp2["pocket_tapes"]), 2)

        # Reject ALL unsafe recipes with 400 UNSAFE_TAPE_RECIPE!
        unsafe_payloads = [
            json.dumps({"schema": "nyairo.pocket_tape.v1", "title_cn": "<script>alert(1)</script>"}),
            json.dumps({"schema": "nyairo.pocket_tape.v1", "title_cn": "http://evil.example/a.wav"}),
            json.dumps({"schema": "nyairo.pocket_tape.v1", "title_cn": "https://evil.example/b.ogg"}),
            json.dumps({"schema": "nyairo.pocket_tape.v1", "title_cn": "eval(window.x)"}),
            json.dumps({"schema": "nyairo.pocket_tape.v1", "title_cn": "C:\\Users\\admin\\a.json"}),
            json.dumps({"schema": "nyairo.pocket_tape.v1", "title_cn": "/root/secret/tape"}),
            json.dumps({"schema": "nyairo.pocket_tape.v1", "title_cn": "/home/alice/tape"}),
            json.dumps({"schema": "nyairo.pocket_tape.v1", "title_cn": "/Users/bob/tape"}),
            {"schema": "nyairo.pocket_tape.v1", "title_cn": "正常标题", "on_load_exec": "run()"},
            {"schema": "nyairo.pocket_tape.v1", "title_cn": "正常标题", "audio_url": "file:///etc/passwd"},
            {"schema": "wrong.schema.v9", "title_cn": "错误协议"},
            "{" + (" " * 4200) + "}",
        ]
        for bad in unsafe_payloads:
            c_bad, b_bad = craft_view.handle_v05_home_craft_action(
                root_b,
                {"action": "import_pocket_tape", "tape_json": bad},
                has_subject_capability=False,
            )
            self.assertEqual(c_bad, 400, f"Expected 400 for {bad!r}, got {c_bad}: {b_bad}")
            self.assertEqual(b_bad["reason_code"], "UNSAFE_TAPE_RECIPE", f"Wrong reason for {bad!r}")

    def test_03_herb_cuttings_10d_gate_lineage_path_scrub_and_vegetarian_leaves(self) -> None:
        root_home = self.tmp / "herb_home"
        root_friend = self.tmp / "herb_friend"

        expected_leaves = {
            "mint": "薄荷叶",
            "basil": "罗勒叶",
            "rosemary": "迷迭香枝",
            "lemon_balm": "香蜂草叶",
        }
        planted_ids: dict[str, str] = {}
        for idx, (hk, exp_leaf) in enumerate(expected_leaves.items()):
            c_p, b_p = craft_view.handle_v05_home_craft_action(
                root_home,
                {
                    "action": "plant_or_import_seed_card",
                    "herb_kind": hk,
                    "nickname_cn": f"窗台第{idx + 1}盆",
                },
                has_subject_capability=(idx % 2 == 1),
                now_iso="2026-11-01T09:00:00+08:00",
            )
            self.assertEqual(c_p, 200)
            pot = b_p["action_receipt"]["pot"]
            self.assertEqual(pot["lineage_generation"], 1)
            self.assertEqual(pot["grown_days"], 0)
            self.assertFalse(pot["cutting_ready"])
            planted_ids[hk] = pot["pot_id"]

            # Harvest vegetarian herb leaf
            c_h, b_h = craft_view.handle_v05_home_craft_action(
                root_home,
                {
                    "action": "harvest_herb_leaf",
                    "pot_id": pot["pot_id"],
                    "use_for": "冲泡热草本茶",
                },
                has_subject_capability=False,
                now_iso="2026-11-02T10:00:00+08:00",
            )
            self.assertEqual(c_h, 200)
            self.assertEqual(b_h["action_receipt"]["leaf_item_cn"], exp_leaf)
            self.assertTrue(b_h["action_receipt"]["vegetarian"])
            for mw in FORBIDDEN_MEAT_SEAFOOD_WORDS:
                self.assertNotIn(mw, json.dumps(b_h["action_receipt"], ensure_ascii=False))

        mint_pid = planted_ids["mint"]

        # Day 5 (< 10 grown_days): export_cutting_seed_card MUST fail with 409 HERB_TOO_YOUNG_FOR_CUTTING!
        c_young, b_young = craft_view.handle_v05_home_craft_action(
            root_home,
            {"action": "export_cutting_seed_card", "pot_id": mint_pid},
            has_subject_capability=False,
            now_iso="2026-11-06T09:00:00+08:00",
        )
        self.assertEqual(c_young, 409)
        self.assertEqual(b_young["reason_code"], "HERB_TOO_YOUNG_FOR_CUTTING")

        # Day 9 (< 10 grown_days): still 409!
        c_day9, b_day9 = craft_view.handle_v05_home_craft_action(
            root_home,
            {"action": "export_cutting_seed_card", "pot_id": mint_pid},
            has_subject_capability=False,
            now_iso="2026-11-10T23:59:00+08:00",
        )
        self.assertEqual(c_day9, 409)
        self.assertEqual(b_day9["reason_code"], "HERB_TOO_YOUNG_FOR_CUTTING")

        # Inject a dirty nickname on disk containing host path + OS username to verify export scrubs it 100%!
        state_file = root_home / "world" / "v05_home_craft.json"
        raw_doc = json.loads(state_file.read_text(encoding="utf-8"))
        cur_user = str(os.environ.get("USER") or os.environ.get("USERNAME") or "hostuser")
        for row in raw_doc["herb_pots"]:
            if row["pot_id"] == mint_pid:
                row["nickname_cn"] = f"C:\\Users\\{cur_user}\\绿薄荷"
        _write_json_lf(state_file, raw_doc)

        # Day 10 (>= 10 grown_days): export_cutting_seed_card succeeds, increments lineage_generation to 2, scrubs paths!
        c_cut, b_cut = craft_view.handle_v05_home_craft_action(
            root_home,
            {"action": "export_cutting_seed_card", "pot_id": mint_pid},
            has_subject_capability=False,
            now_iso="2026-11-11T09:00:00+08:00",
        )
        self.assertEqual(c_cut, 200)
        seed_card = b_cut["action_receipt"]["seed_card"]
        seed_json_str = b_cut["action_receipt"]["seed_json"]
        self.assertEqual(seed_card["schema"], "nyairo.herb_seed.v1")
        self.assertEqual(seed_card["herb_kind"], "mint")
        self.assertEqual(seed_card["lineage_generation"], 2)
        self.assertTrue(b_cut["action_receipt"]["filename"].endswith(".nyairo-seed.json"))
        self.assertNotIn("C:\\", seed_json_str)
        self.assertNotIn("/Users/", seed_json_str)
        self.assertNotIn("/home/", seed_json_str)
        self.assertNotIn("/root", seed_json_str)
        self.assertNotIn(str(root_home), seed_json_str)
        if len(cur_user) >= 2:
            self.assertNotIn(cur_user.lower(), seed_json_str.lower())

        # Import the generation-2 `.nyairo-seed.json` into friend's windowsill (with grown_days=10) and re-export gen 3!
        c_imp, b_imp = craft_view.handle_v05_home_craft_action(
            root_friend,
            {
                "action": "plant_or_import_seed_card",
                "seed_json": seed_card,
                "grown_days": 10,
            },
            has_subject_capability=False,
            now_iso="2026-11-12T10:00:00+08:00",
        )
        self.assertEqual(c_imp, 200)
        friend_pot = b_imp["action_receipt"]["pot"]
        self.assertEqual(friend_pot["lineage_generation"], 2)
        self.assertTrue(friend_pot["cutting_ready"])

        c_cut3, b_cut3 = craft_view.handle_v05_home_craft_action(
            root_friend,
            {"action": "export_cutting_seed_card", "pot_id": friend_pot["pot_id"]},
            has_subject_capability=True,
            now_iso="2026-11-12T11:00:00+08:00",
        )
        self.assertEqual(c_cut3, 200)
        self.assertEqual(b_cut3["action_receipt"]["seed_card"]["lineage_generation"], 3)

    def test_04_cowork_wrap_sheet_threshold_path_leak_guard_and_cap_16(self) -> None:
        root = self.tmp / "cowork_root"

        # Too brief (< 25 min AND < 6 rounds) -> 409 COWORK_SESSION_TOO_BRIEF
        c_brief, b_brief = craft_view.handle_v05_home_craft_action(
            root,
            {
                "action": "record_cowork_wrap_sheet",
                "duration_minutes": 24,
                "dialogue_rounds": 5,
                "focus_topic_cn": "核对秋日书单目录",
                "warm_beverage_cn": "热大麦茶",
                "next_bookmark_cn": "从第三页小标题继续",
            },
            has_subject_capability=False,
        )
        self.assertEqual(c_brief, 409)
        self.assertEqual(b_brief["reason_code"], "COWORK_SESSION_TOO_BRIEF")

        # Reject Windows/POSIX paths and code filenames (.py/.go/.js/\\) with 400 PATH_LEAK_FORBIDDEN!
        leaking_pairs = [
            ("整理 C:\\Users\\admin\\notes", "下次看第二章"),
            ("整理读书卡片", "接着看 /mnt/d/nyairo/doc"),
            ("查看 /root/config 配置说明", "下次继续"),
            ("梳理 /home/dev/project 结构", "停在引言页"),
            ("核对 /Users/mac/Desktop 笔记", "停在目录页"),
            ("修改 v05_home_craft_engine.py 里的逻辑", "下次继续"),
            ("阅读桌面端 v05_living_world.go 网关", "明日再看"),
            ("调整 room-stage.js 交互细节", "留在尾声段"),
            ("备份 folder\\subfolder 草稿", "下次核对"),
        ]
        for bad_topic, bad_bookmark in leaking_pairs:
            c_leak, b_leak = craft_view.handle_v05_home_craft_action(
                root,
                {
                    "action": "record_cowork_wrap_sheet",
                    "duration_minutes": 40,
                    "dialogue_rounds": 8,
                    "focus_topic_cn": bad_topic,
                    "warm_beverage_cn": "温桂花茶",
                    "next_bookmark_cn": bad_bookmark,
                },
                has_subject_capability=False,
            )
            self.assertEqual(c_leak, 400, f"Expected 400 for {(bad_topic, bad_bookmark)!r}")
            self.assertEqual(b_leak["reason_code"], "PATH_LEAK_FORBIDDEN")

        # Valid via duration_minutes >= 25 (even when dialogue_rounds < 6)
        c_ok1, b_ok1 = craft_view.handle_v05_home_craft_action(
            root,
            {
                "action": "record_cowork_wrap_sheet",
                "duration_minutes": 25,
                "dialogue_rounds": 2,
                "focus_topic_cn": "整理植物图鉴手账索引",
                "warm_beverage_cn": "热陈皮白茶",
                "next_bookmark_cn": "下次从蕨类插画那页接着贴标签",
            },
            has_subject_capability=False,
            now_iso="2026-11-25T16:00:00+08:00",
        )
        self.assertEqual(c_ok1, 200)
        self.assertTrue(b_ok1["action_receipt"]["wrap_sheet"]["path_free_verified"])

        # Valid via dialogue_rounds >= 6 (even when duration_minutes < 25) + cap at max 16 sheets
        for idx in range(18):
            c_ok, b_ok = craft_view.handle_v05_home_craft_action(
                root,
                {
                    "action": "record_cowork_wrap_sheet",
                    "duration_minutes": 15,
                    "dialogue_rounds": 6,
                    "focus_topic_cn": f"共读散文集第{idx + 1}小节",
                    "warm_beverage_cn": "温热荞麦茶",
                    "next_bookmark_cn": f"书签夹在第{idx + 10}页段落旁",
                },
                has_subject_capability=(idx % 2 == 1),
                now_iso="2026-11-25T17:00:00+08:00",
            )
            self.assertEqual(c_ok, 200)

        self.assertEqual(len(b_ok["cowork_wrap_sheets"]), 16)
        self.assertEqual(b_ok["cowork_wrap_sheets"][-1]["focus_topic_cn"], "共读散文集第18小节")
        self.assertTrue(b_ok["cowork_wrap_sheet_active"])
        self.assertEqual(b_ok["cowork_wrap_sheet_topic_cn"], "共读散文集第18小节")

    def test_05_special_day_keepsake_undeclared_birthday_409_and_non_expiring_desk_persistence(self) -> None:
        root = self.tmp / "keepsake_root"

        # Undeclared birthday (missing or blank declared_birthday_mmdd) MUST raise 409 BIRTHDAY_NOT_DECLARED!
        for blank_val in (None, "", "   "):
            payload: dict[str, Any] = {
                "action": "prepare_special_day_keepsake",
                "occasion_kind": "declared_birthday",
                "title_cn": "手折干花生日贺卡",
            }
            if blank_val is not None:
                payload["declared_birthday_mmdd"] = blank_val
            c_no_bday, b_no_bday = craft_view.handle_v05_home_craft_action(
                root,
                payload,
                has_subject_capability=False,
                now_iso="2026-11-25T12:00:00+08:00",
            )
            self.assertEqual(c_no_bday, 409)
            self.assertEqual(b_no_bday["reason_code"], "BIRTHDAY_NOT_DECLARED")

        # Prepare all 3 valid keepsake kinds (declared_birthday WITH explicit MM-DD, solar_term, move_in_milestone)
        c_bday, b_bday = craft_view.handle_v05_home_craft_action(
            root,
            {
                "action": "prepare_special_day_keepsake",
                "occasion_kind": "declared_birthday",
                "title_cn": "压着迷迭香叶的手写生日小卡",
                "declared_birthday_mmdd": "11-25",
                "local_date": "2026-11-25",
                "operation_key": "op_ks_bday_1",
            },
            has_subject_capability=True,
            now_iso="2026-11-25T08:30:00+08:00",
        )
        self.assertEqual(c_bday, 200)
        ks1 = b_bday["action_receipt"]["keepsake"]
        self.assertEqual(ks1["micro_zone"], "desk")
        self.assertFalse(ks1["expires_at_midnight"])
        self.assertEqual(ks1["missed_penalty"], 0)
        self.assertEqual(ks1["declared_birthday_mmdd"], "11-25")

        c_ms, _ = craft_view.handle_v05_home_craft_action(
            root,
            {
                "action": "prepare_special_day_keepsake",
                "occasion_kind": "move_in_milestone",
                "title_cn": "搬进海坡小屋满百日木牌",
                "local_date": "2026-11-25",
            },
            has_subject_capability=False,
            now_iso="2026-11-25T09:00:00+08:00",
        )
        self.assertEqual(c_ms, 200)

        # Read snapshot 20 days later and 90 days later: keepsakes STILL sit quietly on desk with zero penalty!
        before_read = _snapshot_tree(root)
        for future_iso in ("2026-12-15T10:00:00+08:00", "2027-02-20T22:30:00+08:00"):
            snap_later = craft_engine.read_home_craft_snapshot(root, now_iso=future_iso)
            self.assertEqual(len(snap_later["special_day_keepsakes"]), 2)
            self.assertEqual(snap_later["special_day_keepsake_title"], "搬进海坡小屋满百日木牌")
            for ks in snap_later["special_day_keepsakes"]:
                self.assertEqual(ks["micro_zone"], "desk")
                self.assertFalse(ks["expires_at_midnight"])
                self.assertEqual(ks["missed_penalty"], 0)
        self.assertEqual(_snapshot_tree(root), before_read)

    def test_06_live_http_roundtrip_invariants_and_file_hygiene(self) -> None:
        # 1. Frozen global route invariants.
        self.assertEqual(len(phone_tool.LIFE_UPDATE_SURFACES), 37)
        self.assertEqual(len(soak_runner.GET_ROUTES), 24)
        for act in (
            "export_pocket_tape",
            "import_pocket_tape",
            "plant_or_import_seed_card",
            "export_cutting_seed_card",
            "harvest_herb_leaf",
            "record_cowork_wrap_sheet",
            "prepare_special_day_keepsake",
        ):
            self.assertIn(act, craft_view.PARTNER_ALLOWED_ACTIONS)
            self.assertIn(act, craft_view.SUBJECT_ALLOWED_ACTIONS)
            self.assertIn(act, craft_view.ACTION_ALLOWED_FIELDS)

        # 2. Real PhoneHTTPServer roundtrip over `/api/phone/v05/home-craft`.
        http_root = self.tmp / "http_w39_root"
        inst = {
            "root": str(http_root),
            "subject": "chiyo.global",
            "world_home": str(http_root / "world"),
            "supply_socket": str(http_root / "run" / "supply.sock"),
            "private_items_artifact_id": "art_private_items",
            "artifact_grant_id": "grant_private_items",
            "workspace_id": "ws_default",
        }
        svc = phone_service.PhoneService(inst)
        csrf = "test-w39-craft-csrf"
        srv = phone_server.PhoneHTTPServer(("127.0.0.1", 0), service=svc, csrf_token=csrf)
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            url = f"http://127.0.0.1:{port}/api/phone/v05/home-craft"
            post_req = urllib.request.Request(
                url,
                data=json.dumps({
                    "action": "plant_or_import_seed_card",
                    "herb_kind": "lemon_balm",
                    "nickname_cn": "窗边香蜂草",
                    "grown_days": 11,
                }).encode("utf-8"),
                headers={"Content-Type": "application/json", "X-CSRF-Token": csrf},
                method="POST",
            )
            with urllib.request.urlopen(post_req, timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                doc = json.loads(resp.read().decode("utf-8"))
                self.assertTrue(doc["ok"])
                self.assertEqual(len(doc["herb_pots"]), 1)
                self.assertEqual(doc["herb_pots"][0]["leaf_item_cn"], "香蜂草叶")
        finally:
            srv.shutdown()
            srv.server_close()

        # 3. File hygiene check on all 3 owned Wave 39 files.
        owned_files = (
            REPO_ROOT / "components" / "world" / "scripts" / "v05_home_craft_engine.py",
            REPO_ROOT / "components" / "phone" / "v05_home_craft_view.py",
            REPO_ROOT / "tests" / "test_w39_pocket_toys_cowork_and_special_days.py",
        )
        for path in owned_files:
            raw = path.read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), f"BOM found in {path}")
            self.assertNotIn(b"\r", raw, f"CR byte found in {path}")
            text = raw.decode("utf-8")
            emojis = [ch for ch in text if unicodedata.category(ch) == "So"]
            self.assertEqual(emojis, [], f"unicode.So emoji found in {path}: {emojis[:5]}")
            self.assertNotIn("\u5979", text, f"Non-neutral pronoun found in {path}")
            self.assertNotIn("\u5343\u4ee3", text, f"Hardcoded name found in {path}")
            for mw in FORBIDDEN_MEAT_SEAFOOD_WORDS:
                self.assertNotIn(mw, text, f"Forbidden meat/seafood token {mw!r} in {path}")


if __name__ == "__main__":
    unittest.main()
