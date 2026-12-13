#!/usr/bin/env python3
"""Wave 61 verification suite: Desire Mainline & World/Town/Craft witnesses wired into
phone_tool, lived_context_bridge, v09_chat_turn_extractor, v09_daily_living_routine,
v09_daily_living_llm_planner, and nyairo_day.

Covers:
1. All 7 frozen & hygiene invariants:
   - len(phone_tool.LIFE_UPDATE_SURFACES) == 37
   - len(plugins.chiyo._PHONE_AND_WORLD_GUIDANCE) == 1199
   - len(v02_wall_clock_soak.GET_ROUTES) == 24
   - len(v09_daily_living_routine.SUBJECT_ONLY_ACTIONS) == 16
   - lived_context_bridge.MAX_LIVED_CONTEXT_CHARS == 2800 & SMALL_MODEL_CONTEXT_CHARS == 1400
   - nyairo_day.bootstrap_living_foundation_state default created_count == 8
   - UTF-8 no BOM, pure LF, 0 unicode.So emojis, 0 meat/seafood terms, 0 forbidden pronouns.
2. 100% zero-write & Calm Gate silence across empty root, empty child subdir inside a
   bootstrapped parent, and settled idle populated root.
3. Dynamic sub-action dispatch & anti-impersonation RBAC in chiyo_bundle/phone_tool.py
   for all 12 Wave 60 actions across /api/phone/v05/inner-spark, /api/phone/v05/home-craft,
   and /api/phone/v05/living-town.
4. Zero-write compact projection in chiyo_bundle/lived_context_bridge.py respecting
   partner privacy (private_nook / unshared crumpled notes / private monologues),
   Unified Forget Barrier, <= 2800 full budget, and <= 1400 small-model budget.
5. Conservative partner desire-arc intervention cues in v09_chat_turn_extractor.py
   (encourage, sponsor_supply, co_work, respect_space) with zero smalltalk false positives
   and strict plant-based dietary enforcement.
6. 5-Act coupling in v09_daily_living_routine.py & v09_daily_living_llm_planner.py
   preserving SUBJECT_ONLY_ACTIONS == 16, sleep gating, Calm Gate, Weather Veto, and Anti-Spoil.
7. Opt-in active desire_mainline passive tick + desire_snapshot handoff to WorldDirector
   in scripts/nyairo_day.py.
"""

from __future__ import annotations

import hashlib
import importlib.util
import inspect
import json
import os
import shutil
import sys
import tempfile
import unicodedata
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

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
    )
):
    _ps = str(_p)
    if _ps in sys.path:
        sys.path.remove(_ps)
    sys.path.insert(0, _ps)

from chiyo_bundle import lived_context_bridge as lcb  # noqa: E402
from chiyo_bundle import phone_tool  # noqa: E402
from components.life.scripts import v02_representation_lease_forget as rlf  # noqa: E402
from components.life.scripts import v05_dreams_desires_foreshadow as v05_spark  # noqa: E402
from components.life.scripts import v06_desire_mainline_engine as v06_ml  # noqa: E402
from components.life.scripts import v09_chat_turn_extractor as extractor  # noqa: E402
from components.life.scripts import v09_daily_living_llm_planner as llm_planner  # noqa: E402
from components.life.scripts import v09_daily_living_routine as routine  # noqa: E402
from components.phone import v05_dreams_desires_view as spark_view  # noqa: E402
from components.phone import v05_home_craft_view as craft_view  # noqa: E402
from components.phone import v05_living_town_view as town_view  # noqa: E402
from components.world.scripts import v05_world_director as world_director  # noqa: E402
from scripts import nyairo_day  # noqa: E402
from scripts import v02_wall_clock_soak as soak_runner  # noqa: E402

BJT = timezone(timedelta(hours=8))
T_MORNING = "2026-11-27T09:30:00+08:00"
T_AFTERNOON = "2026-11-27T14:30:00+08:00"
T_EVENING = "2026-11-27T19:30:00+08:00"
T_SLEEP = "2026-11-27T02:30:00+08:00"


def _cp(*codes: int) -> str:
    return "".join(chr(c) for c in codes)


FORBIDDEN_PRONOUN_TOKENS: tuple[str, ...] = (
    _cp(0x5979),
    _cp(0x4ED6),
    _cp(0x5343, 0x4EE3),
    _cp(0x5176, 0x4ED6),
    _cp(0x4ED6, 0x4EEC),
)

FORBIDDEN_MEAT_SEAFOOD_WORDS: tuple[str, ...] = (
    _cp(0x732A, 0x8089),
    _cp(0x725B, 0x8089),
    _cp(0x9E21, 0x8089),
    _cp(0x9C7C, 0x8089),
    _cp(0x70E4, 0x9C7C),
    _cp(0x867E, 0x4EC1),
    _cp(0x8783, 0x87F9),
    _cp(0x57F9, 0x6839),
    _cp(0x706B, 0x817F),
    _cp(0x6392, 0x9AA8),
    _cp(0x70E4, 0x9E2D),
    _cp(0x7F8A, 0x8089),
    _cp(0x70B8, 0x9E21),
    _cp(0x725B, 0x8169),
    _cp(0x6D77, 0x9C9C),
    _cp(0x9E2D, 0x8089),
    _cp(0x8089, 0x4E38),
    _cp(0x8089, 0x4E1D),
    _cp(0x8089, 0x677E),
    _cp(0x9999, 0x80A0),
    _cp(0x814A, 0x8089),
    _cp(0x7F8A, 0x6392),
    _cp(0x725B, 0x6392),
    _cp(0x9E21, 0x7FC5),
    _cp(0x9E21, 0x817F),
)

OWNED_W61_FILES: tuple[str, ...] = (
    "chiyo_bundle/phone_tool.py",
    "chiyo_bundle/lived_context_bridge.py",
    "components/life/scripts/v09_chat_turn_extractor.py",
    "components/life/scripts/v09_daily_living_routine.py",
    "components/life/scripts/v09_daily_living_llm_planner.py",
    "scripts/nyairo_day.py",
    "tests/test_w61_desire_mainline_brain_routine_and_bridge.py",
)

STRICT_ZERO_PRONOUN_FILES: tuple[str, ...] = (
    "chiyo_bundle/lived_context_bridge.py",
    "components/life/scripts/v09_chat_turn_extractor.py",
    "components/life/scripts/v09_daily_living_routine.py",
    "components/life/scripts/v09_daily_living_llm_planner.py",
    "tests/test_w61_desire_mainline_brain_routine_and_bridge.py",
)


def _snapshot_tree(root: Path) -> dict[str, tuple[int, int, str]]:
    snap: dict[str, tuple[int, int, str]] = {}
    if not root.exists():
        return snap
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root).as_posix()
        st = p.lstat()
        if p.is_file() and not p.is_symlink():
            snap[rel] = (
                int(st.st_size),
                int(st.st_mtime_ns),
                hashlib.sha256(p.read_bytes()).hexdigest(),
            )
        else:
            snap[rel] = (0, int(st.st_mtime_ns), "dir_or_link")
    return snap


def _write_json_lf(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    path.write_bytes(raw)


def _load_sealed_chiyo_plugin() -> Any:
    plugin_path = REPO_ROOT / "plugins" / "chiyo" / "__init__.py"
    spec = importlib.util.spec_from_file_location("w61_sealed_chiyo_plugin", plugin_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class _W61TempTestCase(unittest.TestCase):
    def _tmp_dir(self, prefix: str = "w61-") -> Path:
        tmp = Path(tempfile.mkdtemp(prefix=prefix))
        self.addCleanup(lambda: shutil.rmtree(tmp, ignore_errors=True))
        return tmp


class TestW61InvariantsAndFileHygiene(_W61TempTestCase):
    def test_01_seven_critical_invariants_and_strict_hygiene(self) -> None:
        # Invariant 1: 37 surfaces
        self.assertEqual(len(phone_tool.LIFE_UPDATE_SURFACES), 37)

        # Invariant 2: sealed guidance length == 1199
        plugin_mod = _load_sealed_chiyo_plugin()
        self.assertEqual(len(plugin_mod._PHONE_AND_WORLD_GUIDANCE), 1199)

        # Invariant 3: soak GET_ROUTES == 24
        self.assertEqual(len(soak_runner.GET_ROUTES), 24)
        self.assertEqual(len(set(soak_runner.GET_ROUTES)), 24)

        # Invariant 4: SUBJECT_ONLY_ACTIONS == 16
        self.assertEqual(len(routine.SUBJECT_ONLY_ACTIONS), 16)

        # Invariant 5: lived_context_bridge character budgets
        self.assertEqual(lcb.MAX_LIVED_CONTEXT_CHARS, 2800)
        self.assertEqual(lcb.SMALL_MODEL_CONTEXT_CHARS, 1400)

        # Invariant 6: bootstrap_living_foundation_state default created_count == 8
        boot_root = self._tmp_dir("w61-boot-")
        boot_res = nyairo_day.bootstrap_living_foundation_state(boot_root, now_iso=T_MORNING)
        self.assertTrue(boot_res["ok"])
        self.assertEqual(boot_res["created_count"], 8)
        self.assertFalse((boot_root / "life" / "v06_desire_mainline.json").exists())
        self.assertFalse((boot_root / "world" / "v05_world_director.json").exists())

        # Strict UTF-8 no BOM, pure LF, 0 unicode.So emojis, 0 meat/seafood across all 7 owned files
        for rel in OWNED_W61_FILES:
            path = REPO_ROOT / rel
            self.assertTrue(path.is_file(), f"missing owned file: {rel}")
            raw = path.read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), f"BOM in {rel}")
            self.assertNotIn(b"\r\n", raw, f"CRLF in {rel}")
            text = raw.decode("utf-8")
            emojis = [ch for ch in text if unicodedata.category(ch) == "So"]
            self.assertEqual(emojis, [], f"unicode.So in {rel}: {emojis[:5]}")
            for bad_meat in FORBIDDEN_MEAT_SEAFOOD_WORDS:
                self.assertNotIn(bad_meat, text, f"meat/seafood term {bad_meat!r} in {rel}")

        # Strict 0 forbidden pronouns across full source of bridge/extractor/routine/planner/test
        for rel in STRICT_ZERO_PRONOUN_FILES:
            text = (REPO_ROOT / rel).read_text(encoding="utf-8")
            for bad_pronoun in FORBIDDEN_PRONOUN_TOKENS:
                self.assertNotIn(bad_pronoun, text, f"forbidden pronoun {bad_pronoun!r} in {rel}")

        # Newly wired Wave 61 helpers inside phone_tool.py & nyairo_day.py also have 0 forbidden pronouns
        for fn in (
            nyairo_day._build_active_desire_snapshot_zero_write,
            nyairo_day._maybe_tick_v06_desire_mainline,
            nyairo_day._maybe_tick_v05_world_director,
            phone_tool._prepare_life_update,
        ):
            src = inspect.getsource(fn)
            for bad_pronoun in FORBIDDEN_PRONOUN_TOKENS:
                self.assertNotIn(bad_pronoun, src, f"forbidden pronoun in {fn.__name__}")


class TestW61ZeroWriteAndCalmGateGuarantees(_W61TempTestCase):
    def test_01_empty_root_child_subdir_and_idle_populated_zero_write(self) -> None:
        # (a) Completely empty root
        empty_root = self._tmp_dir("w61-empty-")
        snap_empty = _snapshot_tree(empty_root)

        tick_empty = nyairo_day.run_v03_background_clock_tick(empty_root, now_iso=T_MORNING)
        self.assertEqual(tick_empty["slices_ticked"], [])
        self.assertEqual(tick_empty["llm_calls"], 0)
        self.assertEqual(_snapshot_tree(empty_root), snap_empty)

        bd_empty = lcb.measure_context_budget_breakdown(empty_root, {"day_root": str(empty_root)}, "")
        self.assertTrue(bd_empty["calm_silent"])
        self.assertEqual(bd_empty["total_chars"], 0)
        self.assertEqual(lcb.project_desire_mainline_context_zero_write(empty_root, now_iso=T_MORNING), "")
        self.assertEqual(_snapshot_tree(empty_root), snap_empty)

        ext_empty = extractor.run_post_turn_extraction(
            empty_root,
            "你的草木手绘志加油，慢慢打磨！",
            "嗯，我会慢慢画的。",
            turn_id="t-empty-1",
            now_iso=T_MORNING,
        )
        self.assertEqual(ext_empty["status"], "noop")
        self.assertEqual(ext_empty["llm_calls"], 0)
        self.assertEqual(_snapshot_tree(empty_root), snap_empty)

        # (b) Empty child subdir inside a bootstrapped parent (both reserved & arbitrary names)
        parent_root = self._tmp_dir("w61-parent-")
        boot_parent = nyairo_day.bootstrap_living_foundation_state(parent_root, now_iso=T_MORNING)
        self.assertEqual(boot_parent["created_count"], 8)
        for child_name in ("child_idle", "one-day", "world", "life"):
            child_dir = parent_root / child_name
            child_dir.mkdir(parents=True, exist_ok=True)
            if any(child_dir.iterdir()):
                continue
            snap_parent_before = _snapshot_tree(parent_root)

            tick_child = nyairo_day.run_v03_background_clock_tick(child_dir, now_iso=T_MORNING)
            self.assertEqual(tick_child["slices_ticked"], [], child_name)
            self.assertEqual(tick_child["llm_calls"], 0, child_name)

            bd_child = lcb.measure_context_budget_breakdown(child_dir, {"day_root": str(child_dir)}, "")
            self.assertTrue(bd_child["calm_silent"], child_name)
            self.assertEqual(bd_child["total_chars"], 0, child_name)
            self.assertEqual(_snapshot_tree(parent_root), snap_parent_before, child_name)

        # (c) Idle populated root (dormant desire_mainline + settled world_director + idle elastic_play: 100% zero-write)
        idle_pop = self._tmp_dir("w61-idle-pop-")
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
                "daily_sheet": {"local_date": "2026-11-27", "weather": "clear", "planned_errands": []},
            },
        )
        _write_json_lf(
            idle_pop / "phone" / "v04_elastic_play.json",
            {"day_direction": {"direction_stage": "idle"}, "personal_projects": []},
        )
        snap_idle_pop = _snapshot_tree(idle_pop)
        tick_idle_pop = nyairo_day.run_v03_background_clock_tick(idle_pop, now_iso=T_MORNING)
        self.assertEqual(tick_idle_pop["slices_ticked"], [])
        self.assertEqual(tick_idle_pop["llm_calls"], 0)
        bd_idle_pop = lcb.measure_context_budget_breakdown(idle_pop, {"day_root": str(idle_pop)}, "")
        self.assertTrue(bd_idle_pop["within_budget"])
        self.assertEqual(bd_idle_pop["per_section_chars"].get("v05_town_spark_line", 0), 0)
        self.assertEqual(lcb.project_desire_mainline_context_zero_write(idle_pop, now_iso=T_MORNING), "")
        self.assertEqual(_snapshot_tree(idle_pop), snap_idle_pop)

        # (d) Bootstrapped root without active desire_mainline never ticks v06_desire_mainline or creates its file
        boot_idle = self._tmp_dir("w61-boot-idle-")
        self.assertEqual(nyairo_day.bootstrap_living_foundation_state(boot_idle, now_iso=T_MORNING)["created_count"], 8)
        first_settle = nyairo_day.run_v03_background_clock_tick(boot_idle, now_iso=T_MORNING)
        self.assertEqual(first_settle["llm_calls"], 0)
        self.assertNotIn("v06_desire_mainline", first_settle["slices_ticked"])
        self.assertFalse((boot_idle / "life" / "v06_desire_mainline.json").exists())
        wd_path = boot_idle / "world" / "v05_world_director.json"
        wd_bytes_before = wd_path.read_bytes()
        second_tick = nyairo_day.run_v03_background_clock_tick(boot_idle, now_iso=T_MORNING)
        self.assertNotIn("v06_desire_mainline", second_tick["slices_ticked"])
        self.assertNotIn("v05_world_director", second_tick["slices_ticked"])
        self.assertEqual(wd_path.read_bytes(), wd_bytes_before)
        self.assertFalse((boot_idle / "life" / "v06_desire_mainline.json").exists())


class TestW61PhoneToolDynamicDispatchAndRBAC(_W61TempTestCase):
    def test_01_all_twelve_wave60_subactions_hints_dispatch_and_rbac(self) -> None:
        ep_hints = phone_tool._SURFACE_SUPPORTED_HINTS["v04_elastic_play"]
        nb_hints = phone_tool._SURFACE_SUPPORTED_HINTS["v04_neighborhood"]

        spark_actions = (
            "ignite_desire_mainline",
            "advance_desire_arc_step",
            "arbitrate_temptation_collision",
        )
        craft_actions = (
            "log_subject_crumpled_sheet",
            "unlock_subject_creative_corner",
            "settle_shared_sanctuary_layout",
            "mint_act5_commemorative_heirloom",
        )
        town_actions = (
            "attempt_keeper_desire_challenge",
            "record_street_temptation_witness",
            "record_secret_grove_desire_witness",
            "record_act5_plaza_milestone_witness",
        )

        for act in (*spark_actions, *craft_actions):
            self.assertIn(act, ep_hints["subject_actions"])
            self.assertIn(act, ep_hints["core_fields"])
        self.assertNotIn("intervene_desire_arc", ep_hints["subject_actions"])
        self.assertIn("intervene_desire_arc", phone_tool._PARTNER_ONLY_SUBACTIONS["v04_elastic_play"])
        for act in town_actions:
            self.assertIn(act, nb_hints["subject_actions"])
            self.assertIn(act, nb_hints["core_fields"])

        # Dynamic route preparation + case-insensitive normalization
        for idx, act in enumerate(spark_actions):
            surf, path, body, cap_req = phone_tool._prepare_life_update(
                {"target_surface": "v04_elastic_play", "payload": {"action": act.upper()}},
                f"op-w61-sp-{idx}",
            )
            self.assertEqual(surf, "v04_elastic_play")
            self.assertEqual(path, "/api/phone/v05/inner-spark")
            self.assertEqual(body["action"], act)
            self.assertEqual(body["operation_key"], f"op-w61-sp-{idx}")
            self.assertTrue(cap_req)

        for idx, act in enumerate(craft_actions):
            surf, path, body, cap_req = phone_tool._prepare_life_update(
                {"target_surface": "v04_elastic_play", "payload": {"action": act}},
                f"op-w61-hc-{idx}",
            )
            self.assertEqual(surf, "v04_elastic_play")
            self.assertEqual(path, "/api/phone/v05/home-craft")
            self.assertEqual(body["action"], act)
            self.assertEqual(body["operation_key"], f"op-w61-hc-{idx}")
            self.assertTrue(cap_req)

        for idx, act in enumerate(town_actions):
            surf, path, body, cap_req = phone_tool._prepare_life_update(
                {"target_surface": "v04_neighborhood", "payload": {"action": act}},
                f"op-w61-lt-{idx}",
            )
            self.assertEqual(surf, "v04_neighborhood")
            self.assertEqual(path, "/api/phone/v05/living-town")
            self.assertEqual(body["action"], act)
            self.assertEqual(body["operation_key"], f"op-w61-lt-{idx}")
            self.assertTrue(cap_req)

        # Partner-only actions remain strictly refused BEFORE HTTP
        for surf, forbidden_sub in (
            ("v04_elastic_play", "respond_to_desire"),
            ("v04_elastic_play", "signal_crumpled_draft"),
            ("v04_elastic_play", "intervene_desire_arc"),
            ("v04_elastic_play", "pack_moving_carton"),
            ("v04_neighborhood", "move_partner_to_spot"),
            ("v04_neighborhood", "set_smoke_knob"),
        ):
            with self.assertRaises(phone_tool.PhoneToolRefused) as ctx_p:
                phone_tool._prepare_life_update(
                    {"target_surface": surf, "payload": {"action": forbidden_sub}},
                    "op-forbid",
                )
            self.assertEqual(ctx_p.exception.reason_code, "PARTNER_IMPERSONATION_REFUSED")

        # Smuggled partner actor_side / author_side rejected BEFORE HTTP
        for smug_key, smug_val in (("actor_side", "partner"), ("author_side", "user")):
            with self.assertRaises(phone_tool.PhoneToolRefused) as ctx_smug_p:
                phone_tool._prepare_life_update(
                    {
                        "target_surface": "v04_elastic_play",
                        "payload": {"action": "ignite_desire_mainline", smug_key: smug_val},
                    },
                    "op-smug-p",
                )
            self.assertEqual(ctx_smug_p.exception.reason_code, "PARTNER_IMPERSONATION_REFUSED")

        # End-to-end compatibility: prepared payloads execute cleanly in Wave 60 views
        root = self._tmp_dir("w61-pt-e2e-")
        _, _, b_ignite, _ = phone_tool._prepare_life_update(
            {
                "target_surface": "v04_elastic_play",
                "payload": {"action": "ignite_desire_mainline", "theme_id": "botanical_sketchbook"},
            },
            "op-e2e-ignite",
        )
        c1, r1 = spark_view.handle_v05_inner_spark_action(root, b_ignite, has_subject_capability=True, now_iso=T_MORNING)
        self.assertEqual(c1, 200)
        self.assertTrue(r1["desire_mainline"]["active"])

        _, _, b_sheet, _ = phone_tool._prepare_life_update(
            {
                "target_surface": "v04_elastic_play",
                "payload": {
                    "action": "log_subject_crumpled_sheet",
                    "disposal_kind": "wastebasket",
                    "project_label_cn": "草木手绘志初稿",
                },
            },
            "op-e2e-sheet",
        )
        c2, r2 = craft_view.handle_v05_home_craft_action(root, b_sheet, has_subject_capability=True, now_iso=T_MORNING)
        self.assertEqual(c2, 200)
        self.assertEqual(r2["subject_crumpled_sheets"]["count_today"], 1)

        _, _, b_town, _ = phone_tool._prepare_life_update(
            {
                "target_surface": "v04_neighborhood",
                "payload": {
                    "action": "record_street_temptation_witness",
                    "temptation_id": "roasted_chestnut_soy_latte",
                    "outcome": "resisted",
                },
            },
            "op-e2e-town",
        )
        c3, r3 = town_view.handle_v05_living_town_action(root, b_town, has_subject_capability=True, now_iso=T_MORNING)
        self.assertEqual(c3, 200)
        self.assertEqual(r3["desire_witnesses"]["temptation_count"], 1)

        # Partner succeeds on intervene_desire_arc while subject is refused on phone_tool
        c_intv_p, r_intv_p = spark_view.handle_v05_inner_spark_action(
            root,
            {"action": "intervene_desire_arc", "mode": "sponsor_supply", "sponsor_amount_jpy": 500},
            has_subject_capability=False,
            now_iso=T_MORNING,
        )
        self.assertEqual(c_intv_p, 200)
        self.assertEqual(r_intv_p["action_receipt"]["sponsor_credit_jpy"], 500)
        with self.assertRaises(phone_tool.PhoneToolRefused) as ctx_subj_intv:
            phone_tool._prepare_life_update(
                {
                    "target_surface": "v04_elastic_play",
                    "payload": {"action": "intervene_desire_arc", "mode": "sponsor_supply", "sponsor_amount_jpy": 500},
                },
                "op-forbid-subj-intv",
            )
        self.assertEqual(ctx_subj_intv.exception.reason_code, "PARTNER_IMPERSONATION_REFUSED")


class TestW61LivedContextBridgeProjectionPrivacyAndBudgets(_W61TempTestCase):
    def _seed_rich_desire_and_witnesses(self, root: Path) -> None:
        spark_view.handle_v05_inner_spark_action(
            root,
            {
                "action": "ignite_desire_mainline",
                "theme_id": "botanical_sketchbook",
                "private_monologue_cn": "私密独白9911",
                "monologue_shared": False,
                "saved_reserve_jpy": 2100,
                "target_reserve_jpy": 3800,
            },
            has_subject_capability=True,
            now_iso=T_MORNING,
        )
        spark_view.handle_v05_inner_spark_action(
            root,
            {"action": "arbitrate_temptation_collision", "resolution_mode": "restraint"},
            has_subject_capability=True,
            now_iso="2026-11-27T10:00:00+08:00",
        )
        # Advance to Act 2 -> Act 3 -> Act 4
        spark_view.handle_v05_inner_spark_action(
            root,
            {"action": "advance_desire_arc_step", "step_note_cn": "去旧书铺请教锁线"},
            has_subject_capability=True,
            now_iso="2026-11-27T11:00:00+08:00",
        )
        spark_view.handle_v05_inner_spark_action(
            root,
            {"action": "advance_desire_arc_step", "rivalry_stance": "craft_challenge"},
            has_subject_capability=True,
            now_iso="2026-11-27T12:00:00+08:00",
        )
        spark_view.handle_v05_inner_spark_action(
            root,
            {"action": "advance_desire_arc_step", "step_note_cn": "书脊留边太窄进入瓶颈"},
            has_subject_capability=True,
            now_iso="2026-11-27T13:00:00+08:00",
        )
        craft_view.handle_v05_home_craft_action(
            root,
            {
                "action": "log_subject_crumpled_sheet",
                "disposal_kind": "wastebasket",
                "project_label_cn": "草木手绘志折页",
                "private_note_cn": "废稿私注9912",
                "shared": False,
            },
            has_subject_capability=True,
            now_iso="2026-11-27T13:30:00+08:00",
        )
        spark_view.handle_v05_inner_spark_action(
            root,
            {
                "action": "advance_desire_arc_step",
                "recovery_action": "breakthrough",
                "territory_mode": "private_nook",
                "private_corner_secret_cn": "角落暗格9913",
                "invited_peek_note_cn": "半掩花叶9914",
            },
            has_subject_capability=True,
            now_iso="2026-11-27T15:00:00+08:00",
        )
        # Act 4 private_nook creative corner & secret grove witness
        craft_view.handle_v05_home_craft_action(
            root,
            {
                "action": "unlock_subject_creative_corner",
                "corner_title_cn": "窗台压花小角",
                "micro_zone": "window_sill",
                "visibility_mode": "private_nook",
                "public_exterior_cn": "窗台放着木压板与麦茶杯",
                "invited_peek_hint_cn": "半掩画夹9915",
                "private_interior_note_cn": "抽屉底稿9916",
            },
            has_subject_capability=True,
            now_iso="2026-11-27T16:10:00+08:00",
        )
        town_view.handle_v05_living_town_action(
            root,
            {
                "action": "record_secret_grove_desire_witness",
                "glint_kind": "hidden_stone_cache",
                "territory_mode": "private_nook",
                "carried_kind": "book",
                "note_cn": "林地石缝9917",
            },
            has_subject_capability=True,
            now_iso="2026-11-27T16:20:00+08:00",
        )
        craft_view.handle_v05_home_craft_action(
            root,
            {
                "action": "settle_shared_sanctuary_layout",
                "layout_name_cn": "窗台暖灯共生角",
                "shared_zones": ["desk", "window_sill"],
                "ritual_note_cn": "傍晚各自安静看书泡焙茶",
            },
            has_subject_capability=False,
            now_iso="2026-11-27T17:00:00+08:00",
        )
        craft_view.handle_v05_home_craft_action(
            root,
            {
                "action": "mint_act5_commemorative_heirloom",
                "title_cn": "手绘草木压花书立",
                "inscription_cn": "秋日收官留物",
                "display_zone": "entryway_shelf",
                "season_index": 1,
            },
            has_subject_capability=False,
            now_iso="2026-11-27T18:00:00+08:00",
        )
        town_view.handle_v05_living_town_action(
            root,
            {
                "action": "record_act5_plaza_milestone_witness",
                "milestone_title_cn": "空坪秋夜压花茶席",
                "spot_id": "blank_grove",
                "showcase_kind": "tea_tasting_table",
                "season_index": 1,
            },
            has_subject_capability=False,
            now_iso="2026-11-27T18:30:00+08:00",
        )

    def test_01_zero_write_projection_partner_redaction_budgets_and_forget_barrier(self) -> None:
        root = self._tmp_dir("w61-bridge-")
        self._seed_rich_desire_and_witnesses(root)
        snap_before = _snapshot_tree(root)

        subj_line = lcb.project_desire_mainline_context_zero_write(
            root, include_private=True, now_iso=T_EVENING
        )
        partner_line = lcb.project_desire_mainline_context_zero_write(
            root, include_private=False, now_iso=T_EVENING
        )
        self.assertEqual(_snapshot_tree(root), snap_before)
        self.assertIn("心愿主线(", subj_line)
        self.assertIn("手绘草木压花书立", subj_line)
        self.assertIn("空坪秋夜压花茶席", subj_line)

        # Partner redaction: zero private_nook / unshared crumpled / private monologue leaks!
        for secret_canary in (
            "私密独白9911",
            "废稿私注9912",
            "角落暗格9913",
            "半掩花叶9914",
            "半掩画夹9915",
            "抽屉底稿9916",
            "林地石缝9917",
        ):
            self.assertNotIn(secret_canary, partner_line)

        # Full lived context + small-model tier budgets & zero-write
        cfg_subj = {
            "day_root": str(root),
            "phone": {"profile_home": str(root), "private_artifacts": True},
        }
        cfg_partner = {
            "day_root": str(root),
            "viewer_side": "partner",
            "phone": {"profile_home": str(root), "private_artifacts": False},
        }
        cfg_small = {
            "day_root": str(root),
            "model": "qwen2.5:7b",
            "phone": {"profile_home": str(root), "private_artifacts": True},
        }

        ctx_subj = lcb.build_lived_context(root, cfg_subj, "最近手绘志进展怎么样", now_iso=T_EVENING)
        ctx_partner = lcb.build_lived_context(root, cfg_partner, "最近手绘志进展怎么样", now_iso=T_EVENING)
        bd_small = lcb.measure_context_budget_breakdown(
            root, cfg_small, "最近手绘志进展怎么样", now_iso=T_EVENING
        )
        self.assertEqual(_snapshot_tree(root), snap_before)

        self.assertGreater(len(ctx_subj), 0)
        self.assertLessEqual(len(ctx_subj), lcb.MAX_LIVED_CONTEXT_CHARS)
        self.assertLessEqual(len(ctx_partner), lcb.MAX_LIVED_CONTEXT_CHARS)
        self.assertTrue(bd_small["small_model_carrier"])
        self.assertEqual(bd_small["effective_max_chars"], lcb.SMALL_MODEL_CONTEXT_CHARS)
        self.assertLessEqual(bd_small["total_chars"], lcb.SMALL_MODEL_CONTEXT_CHARS)
        self.assertTrue(bd_small["within_budget"])

        for secret_canary in (
            "私密独白9911",
            "废稿私注9912",
            "角落暗格9913",
            "半掩花叶9914",
            "半掩画夹9915",
            "抽屉底稿9916",
            "林地石缝9917",
        ):
            self.assertNotIn(secret_canary, ctx_partner)

        # Invited peek mode on creative corner exposes peek hint to partner while keeping private interior hidden
        craft_view.handle_v05_home_craft_action(
            root,
            {
                "action": "unlock_subject_creative_corner",
                "corner_title_cn": "窗台压花小角",
                "micro_zone": "window_sill",
                "visibility_mode": "invited_peek",
                "public_exterior_cn": "窗台放着木压板与麦茶杯",
                "invited_peek_hint_cn": "半掩画夹9915",
                "private_interior_note_cn": "抽屉底稿9916",
            },
            has_subject_capability=True,
            now_iso="2026-11-27T19:41:00+08:00",
        )
        partner_peek_line = lcb.project_desire_mainline_context_zero_write(
            root, include_private=False, now_iso="2026-11-27T19:45:00+08:00"
        )
        self.assertIn("半掩画夹9915", partner_peek_line)
        self.assertNotIn("角落暗格9913", partner_peek_line)
        self.assertNotIn("抽屉底稿9916", partner_peek_line)

        # Subject crumpled sheets project accurately in subject view while redacting unshared note from partner
        self.assertIn("手作废稿(1团):废稿私注9912", subj_line)
        self.assertNotIn("废稿私注9912", partner_line)
        self.assertIn("手作废稿1团(未展字迹)", partner_line)

        # Forgotten keeper is suppressed across lived_context_bridge
        fg_root = self._tmp_dir("w61-bridge-fg-keeper-")
        v06_ml.ignite_desire_mainline(fg_root, theme_id="botanical_sketchbook", keeper_id="uncle_zhou", now_iso=T_MORNING)
        v06_ml.arbitrate_temptation_collision(fg_root, resolution_mode="restraint", now_iso="2026-11-27T10:00:00+08:00")
        v06_ml.advance_desire_arc_step(fg_root, step_note_cn="去旧书铺看看", now_iso="2026-11-27T11:00:00+08:00")
        rlf.execute_explicit_forget(fg_root, source_ids=["uncle_zhou"], operation_id="op-w61-fg-k", now_iso="2026-11-27T12:00:00+08:00")
        fg_line = lcb.project_desire_mainline_context_zero_write(fg_root, include_private=True, now_iso="2026-11-27T12:05:00+08:00")
        self.assertNotIn("uncle_zhou", fg_line)
        self.assertNotIn("旧书铺周叔", fg_line)

        # Post-culmination surfaces carried_echoes instead of active Act 5 stage
        culm_root = self._tmp_dir("w61-bridge-culm-")
        v06_ml.ignite_desire_mainline(culm_root, theme_id="botanical_sketchbook", now_iso=T_MORNING)
        v06_ml.arbitrate_temptation_collision(culm_root, resolution_mode="restraint", now_iso="2026-11-27T10:00:00+08:00")
        for step_idx, pl in enumerate(
            (
                {"step_note_cn": "进入第二幕"},
                {"rivalry_stance": "craft_challenge"},
                {"step_note_cn": "进入第三幕"},
                {"recovery_action": "breakthrough", "crumpled_sheets_added": 1},
                {"territory_mode": "invited_peek"},
                {"territory_mode": "shared_open"},
                {"twist_resolution": "稳住书脊"},
                {"heirloom_title_cn": "草木手绘志纪念册"},
            )
        ):
            v06_ml.advance_desire_arc_step(culm_root, now_iso=f"2026-11-27T1{step_idx}:10:00+08:00", **pl)
        culm_st, _, _ = v06_ml.read_desire_mainline_state_zero_write(culm_root)
        self.assertTrue(culm_st["current_season"]["season_completed"])
        culm_line = lcb.project_desire_mainline_context_zero_write(culm_root, include_private=True, now_iso="2026-11-27T20:00:00+08:00")
        self.assertIn("跨季回响:", culm_line)
        self.assertNotIn("心愿主线(", culm_line)

        # Forget Barrier fail-closed -> empty projection, zero writes
        rlf_path = root.joinpath(*rlf.STATE_REL_PATH)
        rlf_path.parent.mkdir(parents=True, exist_ok=True)
        rlf_path.write_text("{corrupt_forget_ledger", encoding="utf-8")
        snap_fc = _snapshot_tree(root)
        self.assertEqual(lcb.project_desire_mainline_context_zero_write(root, include_private=True), "")
        self.assertEqual(_snapshot_tree(root), snap_fc)


class TestW61ChatTurnExtractorDesireInterventions(_W61TempTestCase):
    def test_01_safe_interventions_smalltalk_immunity_and_plant_based_guard(self) -> None:
        root = self._tmp_dir("w61-ext-")
        v06_ml.ignite_desire_mainline(
            root,
            theme_id="botanical_sketchbook",
            saved_reserve_jpy=1800,
            target_reserve_jpy=3600,
            now_iso=T_MORNING,
        )

        # 1) Smalltalk, questions, hypotheticals, negations, and coercive commands do NOT trigger desire intervention
        ml_path = root / "life" / "v06_desire_mainline.json"
        ml_before = ml_path.read_bytes()
        for idx, benign_turn in enumerate(
            (
                "今天天气真凉爽，院子里的风很舒服。",
                "给你倒杯温水放桌边。",
                "你的草木手绘志画完了吗？",
                "如果我赞助你心愿罐五百日元呢",
                "草木手绘志不用给你打气了吧",
                "草木手绘志必须马上交稿不准休息",
            )
        ):
            res_b = extractor.run_post_turn_extraction(
                root,
                benign_turn,
                "嗯，知道了。",
                turn_id=f"t-benign-{idx}",
                now_iso=T_MORNING,
            )
            self.assertEqual(res_b["llm_calls"], 0)
            desire_acts = [a for a in (res_b.get("actions") or []) if a.get("domain") == "desire_mainline"]
            self.assertEqual(desire_acts, [], benign_turn)
        self.assertEqual(ml_path.read_bytes(), ml_before)

        # 2) Meat/seafood sponsor cue is blocked with PLANT_BASED_DIETARY_REQUIRED and zero mainline mutation
        meat_turn = "给你买了" + _cp(0x70B8, 0x9E21) + "当补给，别动心愿罐。"
        res_meat = extractor.run_post_turn_extraction(
            root,
            meat_turn,
            "这个我吃不了素食以外的。",
            turn_id="t-meat-1",
            now_iso="2026-11-27T10:05:00+08:00",
        )
        meat_acts = [a for a in (res_meat.get("actions") or []) if a.get("domain") == "desire_mainline"]
        self.assertEqual(len(meat_acts), 1)
        self.assertEqual(meat_acts[0]["status"], "skipped")
        self.assertEqual(meat_acts[0]["reason_code"], "PLANT_BASED_DIETARY_REQUIRED")
        self.assertEqual(ml_path.read_bytes(), ml_before)

        # 3) Plant-based sponsor_supply intervention + JPY amount + pronoun sanitization + replay idempotency
        sponsor_turn = "给你带了燕麦拿铁当补给，赞助你600日元，不用动心愿罐，别学" + _cp(0x5176, 0x4ED6) + "人熬夜。"
        res_sp = extractor.run_post_turn_extraction(
            root,
            sponsor_turn,
            "太好了，刚好省下零钱罐的预算。",
            turn_id="t-sp-1",
            now_iso="2026-11-27T10:15:00+08:00",
        )
        self.assertEqual(res_sp["status"], "applied")
        sp_acts = [a for a in res_sp["actions"] if a.get("domain") == "desire_mainline"]
        self.assertEqual(len(sp_acts), 1)
        self.assertEqual(sp_acts[0]["status"], "applied")
        self.assertEqual(sp_acts[0]["mode"], "sponsor_supply")
        self.assertEqual(sp_acts[0]["sponsor_credit_jpy"], 600)

        # Replay same turn_id -> duplicate, zero extra credit
        res_dup = extractor.run_post_turn_extraction(
            root,
            sponsor_turn,
            "太好了，刚好省下零钱罐的预算。",
            turn_id="t-sp-1",
            now_iso="2026-11-27T10:16:00+08:00",
        )
        self.assertEqual(res_dup["status"], "duplicate")

        # 4) encourage, co_work, and respect_space all extract cleanly
        for idx, (turn_txt, exp_mode) in enumerate(
            (
                ("你的草木手绘志慢慢打磨，支持你，不用急着一次成功。", "encourage"),
                ("草木标本折页我坐桌边陪你一起整理。", "co_work"),
                ("碰到废稿也没关系，不翻看你的独处角，按你自己的节奏来。", "respect_space"),
            )
        ):
            r_mode = extractor.run_post_turn_extraction(
                root,
                turn_txt,
                "好，记在心里了。",
                turn_id=f"t-mode-{idx}",
                now_iso=f"2026-11-27T11:0{idx}:00+08:00",
            )
            self.assertEqual(r_mode["status"], "applied", exp_mode)
            m_acts = [a for a in r_mode["actions"] if a.get("domain") == "desire_mainline"]
            self.assertEqual(len(m_acts), 1, exp_mode)
            self.assertEqual(m_acts[0]["mode"], exp_mode)

        # Verify persisted v06_desire_mainline.json has all 4 interventions and 0 forbidden pronouns
        ml_raw_txt = ml_path.read_text(encoding="utf-8")
        for bad_pronoun in FORBIDDEN_PRONOUN_TOKENS:
            self.assertNotIn(bad_pronoun, ml_raw_txt)
        st_after, _, _ = v06_ml.read_desire_mainline_state_zero_write(root)
        self.assertEqual(st_after["current_season"]["partner_interventions"] and [row["mode"] for row in st_after["current_season"]["partner_interventions"]], ["sponsor_supply", "encourage", "co_work", "respect_space"])

        # 5) EN + missing CN meat/seafood blocked while cinnamon/chamomile/feel plant terms pass safely
        en_bad = (
            "给你带了 "
            + _cp(0x67, 0x72, 0x69, 0x6C, 0x6C, 0x65, 0x64, 0x20, 0x62, 0x65, 0x65, 0x66, 0x20, 0x73, 0x74, 0x65, 0x61, 0x6B)
            + " 和 "
            + _cp(0x73, 0x61, 0x6C, 0x6D, 0x6F, 0x6E)
            + " 当心愿罐补给"
        )
        res_en_bad = extractor.detect_desire_arc_intervention(en_bad, st_after["current_season"])
        self.assertIsNotNone(res_en_bad)
        self.assertTrue(res_en_bad["blocked"])
        self.assertEqual(res_en_bad["reason_code"], "PLANT_BASED_DIETARY_REQUIRED")

        cn_bad = "给你带了" + _cp(0x751F, 0x869D) + "和" + _cp(0x6247, 0x8D1D) + "当补给，别动心愿罐。"
        res_cn_bad = extractor.detect_desire_arc_intervention(cn_bad, st_after["current_season"])
        self.assertIsNotNone(res_cn_bad)
        self.assertTrue(res_cn_bad["blocked"])
        self.assertEqual(res_cn_bad["reason_code"], "PLANT_BASED_DIETARY_REQUIRED")

        plant_safe = "给你带了" + _cp(0x8089, 0x6842) + "苹果茶和 chamomile oat tea 当心愿罐补给，让你 feel warmer。"
        res_plant_safe = extractor.detect_desire_arc_intervention(plant_safe, st_after["current_season"])
        self.assertIsNotNone(res_plant_safe)
        self.assertFalse(res_plant_safe["blocked"])
        self.assertEqual(res_plant_safe["mode"], "sponsor_supply")

        # 6) Culminated Season 1 becomes inactive for chat turn extractor
        v06_ml.arbitrate_temptation_collision(root, resolution_mode="restraint", now_iso="2026-11-27T11:30:00+08:00")
        for step_idx, pl in enumerate(
            (
                {"step_note_cn": "进入第二幕"},
                {"rivalry_stance": "craft_challenge"},
                {"step_note_cn": "进入第三幕"},
                {"recovery_action": "breakthrough", "crumpled_sheets_added": 1},
                {"territory_mode": "invited_peek"},
                {"territory_mode": "shared_open"},
                {"twist_resolution": "稳住书脊"},
                {"heirloom_title_cn": "草木手绘志纪念册"},
            )
        ):
            v06_ml.advance_desire_arc_step(root, now_iso=f"2026-11-27T1{step_idx + 2}:00:00+08:00", **pl)
        culm_ext_st, _, _ = v06_ml.read_desire_mainline_state_zero_write(root)
        self.assertTrue(culm_ext_st["current_season"]["season_completed"])
        self.assertIsNone(extractor._w61_read_active_shared_mainline_zero_write(root))


class TestW61DailyRoutineAndLlmPlannerFiveActs(_W61TempTestCase):
    def test_01_five_act_routine_affordances_sleep_calm_weather_and_llm_planner(self) -> None:
        root = self._tmp_dir("w61-routine-")
        now_dt = datetime.fromisoformat(T_AFTERNOON)

        # Act 1 ignite -> prop affordance & projection cues appear (zero-write)
        v06_ml.ignite_desire_mainline(
            root,
            theme_id="botanical_sketchbook",
            saved_reserve_jpy=1500,
            target_reserve_jpy=3500,
            now_iso=T_MORNING,
        )
        snap_act1 = _snapshot_tree(root)
        props_act1 = routine.read_active_prop_affordances_zero_write(root, now_dt)
        self.assertEqual(_snapshot_tree(root), snap_act1)
        ml_props_1 = [p for p in props_act1 if str(p.get("prop_ref") or "").startswith("desire_mainline:")]
        self.assertEqual(len(ml_props_1), 1)
        self.assertEqual(ml_props_1[0]["prop_ref"], "desire_mainline:act_1_spark_and_temptation")

        # Sleep gating intact at 02:30
        proj_sleep = routine.read_daily_living_projection(root, now_iso=T_SLEEP)
        self.assertEqual(proj_sleep["current_activity"]["primitive"], "sleeping")

        # Calm Gate quiet day suppresses desire_mainline prop affordance
        _write_json_lf(
            root / "world" / "v05_world_director.json",
            {
                "schema_version": "v05_world_director.v1",
                "daily_sheet": {
                    "local_date": "2026-11-27",
                    "weather": "clear",
                    "is_quiet_day": True,
                },
            },
        )
        props_quiet = routine.read_active_prop_affordances_zero_write(root, now_dt)
        self.assertEqual([p for p in props_quiet if str(p.get("prop_ref") or "").startswith("desire_mainline:")], [])

        # Clear quiet day -> advance to Act 2 -> Act 3 bottleneck (>=2 crumpled sheets -> REST_RECOVER warm tea)
        _write_json_lf(
            root / "world" / "v05_world_director.json",
            {
                "schema_version": "v05_world_director.v1",
                "daily_sheet": {
                    "local_date": "2026-11-27",
                    "weather": "clear",
                    "is_quiet_day": False,
                },
            },
        )
        v06_ml.arbitrate_temptation_collision(root, resolution_mode="restraint", now_iso="2026-11-27T10:00:00+08:00")
        v06_ml.advance_desire_arc_step(root, step_note_cn="请教周叔锁线", now_iso="2026-11-27T11:00:00+08:00")
        props_act2 = routine.read_active_prop_affordances_zero_write(root, now_dt)
        self.assertTrue(any(p.get("prop_ref") == "desire_mainline:act_2_keeper_obsession_and_rivalry" for p in props_act2))

        v06_ml.advance_desire_arc_step(root, rivalry_stance="craft_challenge", now_iso="2026-11-27T12:00:00+08:00")
        v06_ml.advance_desire_arc_step(root, step_note_cn="进入第三幕瓶颈", now_iso="2026-11-27T13:00:00+08:00")
        v06_ml.advance_desire_arc_step(root, crumpled_sheets_added=3, now_iso="2026-11-27T13:30:00+08:00")

        props_act3 = routine.read_active_prop_affordances_zero_write(root, now_dt)
        act3_prop = next(p for p in props_act3 if p.get("prop_ref") == "desire_mainline:act_3_bottleneck_and_crumpled_drafts")
        tpl_act3 = routine._prop_to_fallback_template(act3_prop, sick_leave=False)
        self.assertIsNotNone(tpl_act3)
        self.assertEqual(tpl_act3["effect"]["verb"], "REST_RECOVER")
        self.assertFalse(tpl_act3["away_from_home"])

        # Advance to Act 4: clear weather -> away outing to secret grove; rainy weather veto -> indoor creative corner!
        v06_ml.advance_desire_arc_step(root, recovery_action="breakthrough", now_iso="2026-11-27T14:00:00+08:00")
        props_act4_clear = routine.read_active_prop_affordances_zero_write(root, now_dt)
        act4_clear_prop = next(
            p for p in props_act4_clear if p.get("prop_ref") == "desire_mainline:act_4_secret_exploration_and_territory"
        )
        tpl_act4_clear = routine._prop_to_fallback_template(act4_clear_prop, sick_leave=False)
        self.assertTrue(tpl_act4_clear["away_from_home"])
        self.assertEqual(tpl_act4_clear["effect"]["verb"], "VISIT_PLACE")

        _write_json_lf(
            root / "world" / "v05_world_director.json",
            {
                "schema_version": "v05_world_director.v1",
                "daily_sheet": {
                    "local_date": "2026-11-27",
                    "weather": "rain",
                    "is_quiet_day": False,
                },
            },
        )
        props_act4_rain = routine.read_active_prop_affordances_zero_write(root, now_dt)
        act4_rain_prop = next(
            p for p in props_act4_rain if p.get("prop_ref") == "desire_mainline:act_4_secret_exploration_and_territory"
        )
        tpl_act4_rain = routine._prop_to_fallback_template(act4_rain_prop, sick_leave=False)
        self.assertFalse(tpl_act4_rain["away_from_home"])
        self.assertEqual(tpl_act4_rain["room_zone"], "desk")

        # Act 5 template check (unresolved twist -> indoor focus; resolved on clear weather -> culmination outing)
        tpl_act5_twist = routine._prop_to_fallback_template(
            {
                "prop_ref": "desire_mainline:act_5_culmination_and_new_season",
                "meta": {
                    "current_act": "act_5_culmination_and_new_season",
                    "title_cn": "草木手绘志",
                    "twist_active": True,
                    "twist_resolved": False,
                    "rain_veto_now": False,
                },
            },
            sick_leave=False,
        )
        self.assertFalse(tpl_act5_twist["away_from_home"])
        tpl_act5_culm = routine._prop_to_fallback_template(
            {
                "prop_ref": "desire_mainline:act_5_culmination_and_new_season",
                "meta": {
                    "current_act": "act_5_culmination_and_new_season",
                    "title_cn": "草木手绘志",
                    "twist_active": True,
                    "twist_resolved": True,
                    "secret_spot_id": "blank_grove",
                    "rain_veto_now": False,
                },
            },
            sick_leave=False,
        )
        self.assertTrue(tpl_act5_culm["away_from_home"])

        # Partner read_daily_living_projection & private_nook redaction (shared=False & secret_spot_id)
        priv_root = self._tmp_dir("w61-routine-priv-")
        v06_ml.ignite_desire_mainline(
            priv_root,
            theme_id="botanical_sketchbook",
            custom_long_aspiration="绝密私藏古籍线装复刻手记",
            secret_spot_id="secret_cedar_hollow_888",
            shared=False,
            now_iso=T_MORNING,
        )
        partner_dl = routine.read_daily_living_projection(priv_root, now_iso=T_AFTERNOON)
        partner_dl_blob = json.dumps(partner_dl, ensure_ascii=False)
        self.assertNotIn("绝密私藏古籍线装复刻手记", partner_dl_blob)
        self.assertNotIn("secret_cedar_hollow_888", partner_dl_blob)
        self.assertEqual(partner_dl["desire_mainline_cues"], {})

        nook_root = self._tmp_dir("w61-routine-nook-")
        v06_ml.ignite_desire_mainline(
            nook_root,
            theme_id="botanical_sketchbook",
            secret_spot_id="secret_cedar_hollow_888",
            shared=True,
            now_iso=T_MORNING,
        )
        nook_partner_dl = routine.read_daily_living_projection(nook_root, now_iso=T_AFTERNOON)
        self.assertNotIn("secret_cedar_hollow_888", json.dumps(nook_partner_dl, ensure_ascii=False))

        # LLM planner context & Anti-Spoil Firewall
        state_doc = routine._default_state(now_dt)
        safe_ctx = routine._build_safe_llm_context(state_doc, now_dt, root)
        self.assertIn("desire_mainline_summary", safe_ctx)
        checked_ctx = llm_planner.anti_spoil_check_daily_context(safe_ctx)
        self.assertTrue(checked_ctx["desire_mainline_summary"]["active"])

        sys_p, usr_p = llm_planner._build_plan_prompts(checked_ctx)
        _, usr_rp = llm_planner._build_replan_prompts(checked_ctx)
        self.assertIn("五幕长线心愿阶段", usr_p)
        self.assertIn("五幕长线心愿阶段", usr_rp)
        for blob in (sys_p, usr_p, usr_rp):
            for bad_pronoun in FORBIDDEN_PRONOUN_TOKENS:
                self.assertNotIn(bad_pronoun, blob)
            for bad_meat in FORBIDDEN_MEAT_SEAFOOD_WORDS:
                self.assertNotIn(bad_meat, blob)

        # Injecting forbidden spoil key inside desire_mainline_summary is rejected by Anti-Spoil Firewall
        poisoned = dict(safe_ctx)
        poisoned["desire_mainline_summary"] = {
            **dict(safe_ctx["desire_mainline_summary"]),
            "private_desires": "LEAK",
        }
        with self.assertRaises(llm_planner.DailyLivingAntiSpoilError):
            llm_planner.anti_spoil_check_daily_context(poisoned)


class TestW61NyairoDayOptInTickAndWorldDirectorHandoff(_W61TempTestCase):
    def test_01_opt_in_desire_tick_inner_spark_sync_and_world_director_witness_handoff(self) -> None:
        root = self._tmp_dir("w61-nyday-")
        self.assertEqual(nyairo_day.bootstrap_living_foundation_state(root, now_iso=T_MORNING)["created_count"], 8)

        # Ignite with sync_inner_spark=False so inner-spark initially lacks mainline slow-decay anchors
        v06_ml.ignite_desire_mainline(
            root,
            theme_id="sourdough_herb_baking",
            saved_reserve_jpy=1600,
            target_reserve_jpy=3200,
            sync_inner_spark=False,
            now_iso=T_MORNING,
        )
        spark_before = v05_spark.project_v05_inner_spark_state(root, has_subject_capability=True, now_iso=T_MORNING)
        self.assertEqual(spark_before["desires"]["layers"]["long_aspiration"], [])

        # Clock tick syncs missing inner-spark anchors AND hands desire_snapshot to v05_world_director!
        rep1 = nyairo_day.run_v03_background_clock_tick(root, now_iso=T_MORNING)
        self.assertTrue(rep1["ok"])
        self.assertEqual(rep1["llm_calls"], 0)
        self.assertIn("v06_desire_mainline", rep1["slices_ticked"])
        self.assertIn("v05_world_director", rep1["slices_ticked"])

        spark_after = v05_spark.project_v05_inner_spark_state(root, has_subject_capability=True, now_iso=T_MORNING)
        self.assertEqual(len(spark_after["desires"]["layers"]["long_aspiration"]), 1)
        self.assertEqual(spark_after["desires"]["layers"]["long_aspiration"][0]["decay_per_hour"], 0.0005)
        self.assertEqual(spark_after["desires"]["layers"]["mid_itch"][0]["decay_per_hour"], 0.005)

        wd_doc_1 = json.loads((root / "world" / "v05_world_director.json").read_text(encoding="utf-8"))
        self.assertEqual(wd_doc_1["desire_witness_meta"]["active_act"], "act_1_spark_and_temptation")
        beat_kinds_1 = [b["beat_kind"] for b in wd_doc_1.get("desire_witness_beats") or []]
        self.assertIn("temptation_sighting", beat_kinds_1)

        # Immediate repeat tick at same timestamp is 100% zero-write on mainline, inner-spark & world director
        ml_bytes_1 = (root / "life" / "v06_desire_mainline.json").read_bytes()
        sp_bytes_1 = (root / "life" / "v05_inner_spark.json").read_bytes()
        wd_bytes_1 = (root / "world" / "v05_world_director.json").read_bytes()
        rep_idle = nyairo_day.run_v03_background_clock_tick(root, now_iso=T_MORNING)
        self.assertNotIn("v06_desire_mainline", rep_idle["slices_ticked"])
        self.assertNotIn("v05_world_director", rep_idle["slices_ticked"])
        self.assertEqual(rep_idle["llm_calls"], 0)
        self.assertEqual((root / "life" / "v06_desire_mainline.json").read_bytes(), ml_bytes_1)
        self.assertEqual((root / "life" / "v05_inner_spark.json").read_bytes(), sp_bytes_1)
        self.assertEqual((root / "world" / "v05_world_director.json").read_bytes(), wd_bytes_1)

        # Advance mainline to Act 4 -> next clock tick refreshes WorldDirector witness beats for Act 4!
        v06_ml.arbitrate_temptation_collision(root, resolution_mode="restraint", now_iso="2026-11-27T10:00:00+08:00")
        v06_ml.advance_desire_arc_step(root, step_note_cn="进入第二幕", now_iso="2026-11-27T10:30:00+08:00")
        v06_ml.advance_desire_arc_step(root, rivalry_stance="craft_challenge", now_iso="2026-11-27T11:00:00+08:00")
        v06_ml.advance_desire_arc_step(root, step_note_cn="进入第三幕", now_iso="2026-11-27T11:30:00+08:00")
        v06_ml.advance_desire_arc_step(root, recovery_action="breakthrough", crumpled_sheets_added=1, now_iso="2026-11-27T12:00:00+08:00")

        # Ensure weather is clear on world director sheet; private_nook suppresses secret_grove_glint until invited_peek
        wd_clear = json.loads((root / "world" / "v05_world_director.json").read_text(encoding="utf-8"))
        if isinstance(wd_clear.get("daily_sheet"), dict):
            wd_clear["daily_sheet"]["weather"] = "clear"
            wd_clear["daily_sheet"]["is_quiet_day"] = False
        _write_json_lf(root / "world" / "v05_world_director.json", wd_clear)

        snap_priv_nook = nyairo_day._build_active_desire_snapshot_zero_write(root, T_AFTERNOON)
        self.assertIsNotNone(snap_priv_nook)
        self.assertFalse(snap_priv_nook["secret_grove_active"])
        self.assertEqual(snap_priv_nook["plaza_spot_id"], "blank_grove")

        v06_ml.advance_desire_arc_step(root, territory_mode="invited_peek", now_iso="2026-11-27T12:30:00+08:00")
        rep_act4 = nyairo_day.run_v03_background_clock_tick(root, now_iso=T_AFTERNOON)
        self.assertEqual(rep_act4["llm_calls"], 0)
        self.assertIn("v05_world_director", rep_act4["slices_ticked"])
        wd_doc_4 = json.loads((root / "world" / "v05_world_director.json").read_text(encoding="utf-8"))
        self.assertEqual(wd_doc_4["desire_witness_meta"]["active_act"], "act_4_secret_exploration_and_territory")
        beat_kinds_4 = [b["beat_kind"] for b in wd_doc_4.get("desire_witness_beats") or []]
        self.assertIn("secret_grove_glint", beat_kinds_4)

        # Anti-resurrection: resolving a mainline desire prevents 60s tick from re-inserting it
        sp_before_res = v05_spark.project_v05_inner_spark_state(root, has_subject_capability=True, now_iso=T_AFTERNOON)
        mid_id = sp_before_res["desires"]["layers"]["mid_itch"][0]["desire_id"]
        v05_spark.resolve_subject_desire(root, desire_id=mid_id, status="fulfilled", now_iso="2026-11-27T14:40:00+08:00")
        sp_after_res_bytes = (root / "life" / "v05_inner_spark.json").read_bytes()
        nyairo_day.run_v03_background_clock_tick(root, now_iso="2026-11-27T14:41:00+08:00")
        self.assertEqual((root / "life" / "v05_inner_spark.json").read_bytes(), sp_after_res_bytes)

        # Post-culmination snapshot returns None
        for step_idx, pl in enumerate(
            (
                {"territory_mode": "shared_open"},
                {"twist_resolution": "稳住书脊"},
                {"heirloom_title_cn": "山林欧包手作纪念册"},
            )
        ):
            v06_ml.advance_desire_arc_step(root, now_iso=f"2026-11-27T1{step_idx + 5}:00:00+08:00", **pl)
        self.assertIsNone(nyairo_day._build_active_desire_snapshot_zero_write(root, T_EVENING))


if __name__ == "__main__":
    unittest.main()
