#!/usr/bin/env python3
"""Wave 60-B acceptance tests: Desire Witnesses & Arc Hooks across World Director,
Living Town, and Home Craft.

Covers:
1. WorldDirector (`v05_world_director.py`):
   - Zero-write default reads & idle/empty ticks;
   - Strict Calm Gate (quiet day, silent, resting, idle, and disk ta_state resting emit zero beats);
   - Strict Weather Veto (outdoor secret-grove / plaza culmination / outdoor keeper beats suppressed
     under rain/storm/fog while indoor bakery/bookshop beats still surface cleanly);
   - Plain-dict / optional `desire_snapshot` beats across Act 1..5 without circular imports;
   - Forget Barrier fail-closed + per-entity filtering + POSIX symlink guard.
2. Living Town (`v05_living_town_engine.py` & `v05_living_town_view.py`):
   - Keeper obsession desire challenges (`cash_bid` declined, `bookbox_clue` via `drifting_bookbox`,
     wrong swap declined, matching `swap_offer` unlocks persistently, `operation_key` idempotency);
   - 100% plant-based street food/drink temptation witnesses + strict meat/seafood & pronoun rejection;
   - Act 4 secret-grove witnesses linked with `blank_grove` evolution + private_nook redaction;
   - Act 5 plaza milestone witnesses + commemorative bulletin notice;
   - Zero-write GET, symlink guard, Forget Barrier fail-closed & per-entity filtering.
3. Home Craft (`v05_home_craft_engine.py` & `v05_home_craft_view.py`):
   - CRITICAL INVARIANT: Partner-only `signal_crumpled_draft` untouched in
     `SUBJECT_FORBIDDEN_PARTNER_ONLY_ACTIONS`; TA's Act 3 `log_subject_crumpled_sheet` strictly
     subject-only (`403 FORBIDDEN_ACTOR_SIDE` for partner) and isolated from `crumpled_draft_signal`;
   - Act 4 `unlock_subject_creative_corner` (subject-only; `private_nook` vs `invited_peek` vs
     `shared_open`, partner read redaction + Forget Barrier enforcement);
   - Act 4 `settle_shared_sanctuary_layout` preserving starter zones & workbench/shelf objects;
   - Act 5 `mint_act5_commemorative_heirloom` persisting durable heirloom on craft display without
     disturbing starter/workbench/shelf compatibility.
4. Strict file hygiene across all 6 owned files (UTF-8 no BOM, pure LF, zero unicode.So,
   zero meat/seafood words, zero forbidden pronouns).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import sys
import tempfile
import unicodedata
import unittest
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
for _p in (
    REPO_ROOT,
    REPO_ROOT / "components" / "world" / "scripts",
    REPO_ROOT / "components" / "life" / "scripts",
    REPO_ROOT / "components" / "phone",
):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from components.life.scripts import v02_representation_lease_forget as forget_mod  # noqa: E402
from components.phone import v05_home_craft_view as craft_view  # noqa: E402
from components.phone import v05_living_town_view as town_view  # noqa: E402
from components.world.scripts import v05_home_craft_engine as craft_engine  # noqa: E402
from components.world.scripts import v05_living_town_engine as town_engine  # noqa: E402
from components.world.scripts import v05_world_director as director  # noqa: E402


FORBIDDEN_MEAT_SEAFOOD_WORDS: tuple[str, ...] = (
    "\u732a\u8089",
    "\u725b\u8089",
    "\u9e21\u8089",
    "\u9c7c",
    "\u867e",
    "\u8783",
    "\u87f9",
    "\u57f9\u6839",
    "\u706b\u817f",
    "\u6392\u9aa8",
    "\u70e4\u9e2d",
    "\u7f8a\u8089",
    "\u70b8\u9e21",
    "\u725b\u8169",
    "\u6d77\u9c9c",
    "\u9e2d\u8089",
    "\u8089\u4e38",
    "\u8089\u4e1d",
    "\u8089\u677e",
    "\u9999\u80a0",
    "\u814a\u8089",
    "\u7f8a\u6392",
    "\u725b\u6392",
    "\u9e21\u7fc5",
    "\u9e21\u817f",
    "\u8d1d\u7c7b",
)

FORBIDDEN_PRONOUN_TOKENS: tuple[str, ...] = (
    "\u5979",
    "\u4ed6",
    "\u5343\u4ee3",
    "\u5176\u4ed6",
    "\u4ed6\u4eec",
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
            snap[rel] = (0, int(st.st_mtime_ns), "dir")
    return snap


def _write_json_lf(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    path.write_bytes(raw)


class TestW60WorldDirectorDesireBeats(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="nyairo-w60-wd-")
        self.tmp = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_01_zero_write_idle_ticks_and_strict_calm_gate(self) -> None:
        missing = self.tmp / "nonexistent_root"
        tick_missing = director.tick_world_director_desire_witness(
            missing,
            now_iso="2026-11-27T10:00:00+08:00",
            persist_if_active=True,
        )
        self.assertFalse(missing.exists())
        self.assertTrue(tick_missing["zero_write"])
        self.assertFalse(tick_missing["wrote_disk"])
        self.assertEqual(tick_missing["beats"], [])
        self.assertEqual(tick_missing["llm_calls"], 0)

        empty_root = self.tmp / "empty_root"
        empty_root.mkdir(parents=True, exist_ok=True)
        before = _snapshot_tree(empty_root)
        idle_tick = director.tick_world_director_desire_witness(
            empty_root,
            desire_snapshot={"active": False, "status": "idle"},
            now_iso="2026-11-27T10:00:00+08:00",
            persist_if_active=True,
        )
        self.assertEqual(_snapshot_tree(empty_root), before)
        self.assertEqual(idle_tick["beats"], [])
        self.assertTrue(idle_tick["zero_write"])

        # Calm Gate: silent / resting / idle / quiet_day ALL emit zero beats!
        active_snap = {
            "active": True,
            "active_act": "act_4_secret_exploration_and_territory",
            "desire_id": "desire_act4_grove",
            "secret_grove_active": True,
        }
        for kwargs in (
            {"silent": True},
            {"resting": True},
            {"idle": True},
            {"is_quiet_day": True},
        ):
            res = director.evaluate_desire_reactive_beats_zero_write(
                empty_root,
                desire_snapshot=active_snap,
                now_iso="2026-11-27T11:00:00+08:00",
                weather="clear",
                **kwargs,
            )
            self.assertEqual(res["beats"], [], kwargs)
            self.assertTrue(res["calm_gate_blocked"], kwargs)
            self.assertTrue(res["zero_write"], kwargs)
        self.assertEqual(_snapshot_tree(empty_root), before)

        # Disk ta_state resting also blocks beats cleanly (zero-write)
        rest_root = self.tmp / "rest_root"
        _write_json_lf(
            rest_root / "world" / "v05_living_town.json",
            {"schema_version": town_engine.STATE_SCHEMA, "ta_state": {"resting": True}},
        )
        before_rest = _snapshot_tree(rest_root)
        res_rest = director.evaluate_desire_reactive_beats_zero_write(
            rest_root,
            desire_snapshot=active_snap,
            now_iso="2026-11-27T11:05:00+08:00",
            weather="clear",
        )
        self.assertEqual(_snapshot_tree(rest_root), before_rest)
        self.assertTrue(res_rest["calm_gate_blocked"])
        self.assertEqual(res_rest["beats"], [])

    def test_02_weather_veto_and_five_act_desire_beats(self) -> None:
        root = self.tmp / "beats_root"
        root.mkdir(parents=True, exist_ok=True)
        before = _snapshot_tree(root)

        # Act 1 temptation sighting (indoor bakery counter) surfaces even on rainy day, 100% plant-based
        act1_rain = director.evaluate_desire_reactive_beats_zero_write(
            root,
            desire_snapshot={
                "active": True,
                "active_act": "act_1_spark_and_temptation",
                "desire_id": "desire_act1_cup",
                "temptation_active": True,
            },
            now_iso="2026-11-27T18:00:00+08:00",
            weather="rain",
            is_quiet_day=False,
        )
        self.assertEqual(len(act1_rain["beats"]), 1)
        self.assertEqual(act1_rain["beats"][0]["beat_kind"], "temptation_sighting")
        self.assertTrue(act1_rain["beats"][0]["plant_based"])
        self.assertEqual(_snapshot_tree(root), before)

        # Act 2 indoor keeper obsession cue (uncle_zhou) surfaces cleanly; outdoor keeper cue (feeder_su) vetoed in rain
        act2_indoor = director.evaluate_desire_reactive_beats_zero_write(
            root,
            desire_snapshot={
                "active": True,
                "active_act": "act_2_keeper_obsession_and_rivalry",
                "keeper_regular_id": "uncle_zhou",
            },
            now_iso="2026-11-27T14:00:00+08:00",
            weather="rain",
            is_quiet_day=False,
        )
        self.assertEqual(len(act2_indoor["beats"]), 1)
        self.assertEqual(act2_indoor["beats"][0]["beat_kind"], "keeper_obsession_cue")
        self.assertEqual(act2_indoor["beats"][0]["keeper_regular_id"], "uncle_zhou")

        # Act 4 secret_grove_glint & Act 5 outdoor plaza culmination:
        # Clear weather -> emitted; Rain / Storm / Fog -> strictly vetoed by Weather Veto!
        for act_snap, expected_kind in (
            (
                {
                    "active": True,
                    "active_act": "act_4_secret_exploration_and_territory",
                    "desire_id": "desire_act4_grove",
                },
                "secret_grove_glint",
            ),
            (
                {
                    "active": True,
                    "active_act": "act_5_culmination_and_new_season",
                    "desire_id": "desire_act5_plaza",
                    "season_index": 2,
                },
                "act5_culmination_atmosphere",
            ),
        ):
            clear_res = director.evaluate_desire_reactive_beats_zero_write(
                root,
                desire_snapshot=act_snap,
                now_iso="2026-11-27T15:00:00+08:00",
                weather="clear",
                is_quiet_day=False,
            )
            self.assertEqual([b["beat_kind"] for b in clear_res["beats"]], [expected_kind])
            self.assertEqual(clear_res["vetoed_beats"], [])

            for bad_w in ("rain", "storm", "fog"):
                bad_res = director.evaluate_desire_reactive_beats_zero_write(
                    root,
                    desire_snapshot=act_snap,
                    now_iso="2026-11-27T15:00:00+08:00",
                    weather=bad_w,
                    is_quiet_day=False,
                )
                self.assertEqual(bad_res["beats"], [], (expected_kind, bad_w))
                self.assertEqual(len(bad_res["vetoed_beats"]), 1, (expected_kind, bad_w))
                self.assertEqual(bad_res["vetoed_beats"][0]["beat_kind"], expected_kind)
                self.assertEqual(bad_res["vetoed_beats"][0]["veto_reason"], "WEATHER_VETO")

        self.assertEqual(_snapshot_tree(root), before)

        # Persist only when persist_if_active=True and active beats exist
        persisted = director.tick_world_director_desire_witness(
            root,
            desire_snapshot={
                "active": True,
                "active_act": "act_5_culmination_and_new_season",
                "desire_id": "desire_act5_plaza",
            },
            now_iso="2026-11-27T16:00:00+08:00",
            weather="clear",
            is_quiet_day=False,
            persist_if_active=True,
        )
        self.assertTrue(persisted["wrote_disk"])
        self.assertFalse(persisted["zero_write"])
        state_file = director.director_state_path(root)
        self.assertTrue(state_file.is_file())
        if os.name == "posix":
            self.assertEqual(stat.S_IMODE(state_file.stat().st_mode), 0o600)

    def test_03_forget_barrier_and_symlink_fail_closed(self) -> None:
        root = self.tmp / "wd_barrier_root"
        root.mkdir(parents=True, exist_ok=True)
        rlf_path = root.joinpath(*forget_mod.STATE_REL_PATH)
        _write_json_lf(
            rlf_path,
            {
                "schema_version": forget_mod.SCHEMA_VERSION,
                "revision": 1,
                "holds": {
                    "hold_desire": {
                        "status": forget_mod.CASE_HOLD_PENDING,
                        "read_blocked": True,
                        "scoped_source_ids": ["desire_held_act4"],
                    }
                },
                "sources": {},
                "derivations": {},
                "forget_cases": {},
            },
        )
        held_res = director.evaluate_desire_reactive_beats_zero_write(
            root,
            desire_snapshot={
                "active": True,
                "active_act": "act_4_secret_exploration_and_territory",
                "desire_id": "desire_held_act4",
            },
            now_iso="2026-11-27T15:00:00+08:00",
            weather="clear",
            is_quiet_day=False,
        )
        self.assertEqual(held_res["beats"], [])

        # Corrupt RLF -> fail_closed
        rlf_path.write_text("{corrupt_rlf", encoding="utf-8")
        fc_res = director.evaluate_desire_reactive_beats_zero_write(
            root,
            desire_snapshot={"active": True, "active_act": "act_1_spark_and_temptation"},
            now_iso="2026-11-27T15:00:00+08:00",
            weather="clear",
            is_quiet_day=False,
        )
        self.assertTrue(fc_res["barrier_fail_closed"])
        self.assertEqual(fc_res["beats"], [])

        # Disk life/v06_desire_mainline.json (current_season schema) picked up zero-write without circular import
        disk_root = self.tmp / "wd_disk_v06_root"
        _write_json_lf(
            disk_root / "life" / "v06_desire_mainline.json",
            {
                "schema_version": "nyairo.v06.desire_mainline.v1",
                "active": True,
                "status": "active",
                "season_index": 2,
                "current_season": {
                    "season_id": "season_2_book",
                    "season_index": 2,
                    "status": "active",
                    "current_act": "act_2_keeper_obsession_and_rivalry",
                    "keeper_link": {"keeper_id": "uncle_zhou"},
                },
            },
        )
        before_disk = _snapshot_tree(disk_root)
        disk_res = director.evaluate_desire_reactive_beats_zero_write(
            disk_root,
            now_iso="2026-11-27T15:10:00+08:00",
            weather="clear",
            is_quiet_day=False,
        )
        self.assertEqual(_snapshot_tree(disk_root), before_disk)
        self.assertEqual(len(disk_res["beats"]), 1)
        self.assertEqual(disk_res["beats"][0]["beat_kind"], "keeper_obsession_cue")
        self.assertEqual(disk_res["beats"][0]["keeper_regular_id"], "uncle_zhou")

    def test_04_wave63_privacy_culminated_act_bleed_secret_spot_and_dietary(self) -> None:
        root = self.tmp / "wd_w63_root"
        root.mkdir(parents=True, exist_ok=True)
        t_iso = "2026-11-27T15:20:00+08:00"

        # 1) Post-culmination (status=="culminated" or season_completed==True) emits ZERO beats
        for culm_doc in (
            {
                "active": True,
                "status": "culminated",
                "current_season": {
                    "season_id": "s1_done",
                    "status": "active",
                    "season_completed": False,
                    "current_act": "act_5_culmination_and_new_season",
                },
            },
            {
                "active": True,
                "status": "active",
                "current_season": {
                    "season_id": "s1_done_b",
                    "status": "active",
                    "season_completed": True,
                    "current_act": "act_5_culmination_and_new_season",
                },
            },
            {"active": True, "status": "culminated", "culmination_ready": True},
        ):
            res_c = director.evaluate_desire_reactive_beats_zero_write(
                root, desire_snapshot=culm_doc, now_iso=t_iso, weather="clear", is_quiet_day=False
            )
            self.assertFalse(res_c["desire_active"], culm_doc)
            self.assertEqual(res_c["beats"], [], culm_doc)

        # 2) Strict privacy: shared=False on nested current_season OR flat dict NEVER exposes beats
        priv_disk = self.tmp / "wd_priv_disk"
        _write_json_lf(
            priv_disk / "life" / "v06_desire_mainline.json",
            {
                "schema_version": "nyairo.v06.desire_mainline.v1",
                "active": True,
                "status": "active",
                "current_season": {
                    "season_id": "priv_season_secret_01",
                    "shared": False,
                    "status": "active",
                    "current_act": "act_2_keeper_obsession_and_rivalry",
                    "keeper_link": {"keeper_id": "uncle_zhou"},
                },
            },
        )
        res_priv = director.evaluate_desire_reactive_beats_zero_write(
            priv_disk, now_iso=t_iso, weather="clear", is_quiet_day=False
        )
        self.assertFalse(res_priv["desire_active"])
        self.assertEqual(res_priv["beats"], [])
        _, p_lt = town_view.read_v05_living_town_view(
            priv_disk, has_subject_capability=False, now_iso=t_iso
        )
        self.assertEqual(p_lt["world_director"]["desire_beats"], [])
        self.assertEqual(p_lt["world_director"]["daily_sheet"]["desire_beats"], [])

        # 3) Act-stage bleed fixed: keeper_obsession_cue ONLY in Act 2 or Act 3 (or explicit keeper without act)
        for act_key in (
            "act_1_spark_and_temptation",
            "act_4_secret_exploration_and_territory",
            "act_5_culmination_and_new_season",
        ):
            res_act = director.evaluate_desire_reactive_beats_zero_write(
                root,
                desire_snapshot={
                    "active": True,
                    "current_season": {
                        "season_id": f"s_{act_key}",
                        "shared": True,
                        "status": "active",
                        "current_act": act_key,
                        "keeper_link": {"keeper_id": "uncle_zhou"},
                        "territory": {"territory_mode": "shared_open", "secret_spot_id": "overlook_terrace"},
                    },
                },
                now_iso=t_iso,
                weather="clear",
                is_quiet_day=False,
            )
            kinds = [b["beat_kind"] for b in res_act["beats"]]
            self.assertNotIn("keeper_obsession_cue", kinds, act_key)

        # Explicit keeper_regular_id without active_act still emits keeper_obsession_cue
        res_no_act_k = director.evaluate_desire_reactive_beats_zero_write(
            root,
            desire_snapshot={"active": True, "keeper_regular_id": "uncle_zhou"},
            now_iso=t_iso,
            weather="clear",
            is_quiet_day=False,
        )
        self.assertEqual([b["beat_kind"] for b in res_no_act_k["beats"]], ["keeper_obsession_cue"])

        # 4) private_nook & not corner_shared masks secret_spot_id & suppresses secret_grove_glint;
        #    invited_peek / shared_open uses territory.secret_spot_id instead of hardcoded "blank_grove"
        res_nook = director.evaluate_desire_reactive_beats_zero_write(
            root,
            desire_snapshot={
                "active": True,
                "current_season": {
                    "season_id": "s_nook",
                    "shared": True,
                    "status": "active",
                    "current_act": "act_4_secret_exploration_and_territory",
                    "territory": {
                        "territory_mode": "private_nook",
                        "corner_shared": False,
                        "secret_spot_id": "secret_cedar_hollow_888",
                    },
                },
            },
            now_iso=t_iso,
            weather="clear",
            is_quiet_day=False,
        )
        self.assertEqual(res_nook["beats"], [])
        self.assertNotIn("secret_cedar_hollow_888", json.dumps(res_nook, ensure_ascii=False))

        res_peek = director.evaluate_desire_reactive_beats_zero_write(
            root,
            desire_snapshot={
                "active": True,
                "current_season": {
                    "season_id": "s_peek",
                    "shared": True,
                    "status": "active",
                    "current_act": "act_4_secret_exploration_and_territory",
                    "territory": {
                        "territory_mode": "invited_peek",
                        "corner_shared": False,
                        "secret_spot_id": "overlook_terrace",
                    },
                },
            },
            now_iso=t_iso,
            weather="clear",
            is_quiet_day=False,
        )
        self.assertEqual(len(res_peek["beats"]), 1)
        self.assertEqual(res_peek["beats"][0]["beat_kind"], "secret_grove_glint")
        self.assertEqual(res_peek["beats"][0]["spot_id"], "overlook_terrace")

        # 5) EN + CN meat/seafood filter in sieve_chalk_text allows cinnamon & plant foods
        s_cinnamon = director.sieve_chalk_text("\u8089\u6842\u71d5\u9ea6\u70ed\u8c46\u4e73 \u00b7 220", locked_price_jpy=220)
        self.assertTrue(s_cinnamon["accepted"])
        for bad_chalk in (
            "Grilled \u0062\u0065\u0065\u0066 \u0073\u0074\u0065\u0061\u006b \u00b7 220",
            "\u751f\u86b5\u6247\u8d1d\u9e45\u809d \u00b7 220",
        ):
            s_bad = director.sieve_chalk_text(bad_chalk, locked_price_jpy=220)
            self.assertFalse(s_bad["accepted"], bad_chalk)
            self.assertIn("FORBIDDEN_MEAT_OR_SEAFOOD", s_bad["reasons"])

        # 6) Symlinked .lock file rejected with UNSAFE_SYMLINK and zero outside write
        outside = self.tmp / "wd_outside"
        outside.mkdir(parents=True, exist_ok=True)
        ext_file = outside / "ext_lock.txt"
        ext_file.write_text("UNTOUCHED\n", encoding="utf-8")
        sym_wd_root = self.tmp / "wd_sym_lock_root"
        (sym_wd_root / "world").mkdir(parents=True, exist_ok=True)
        try:
            os.symlink(str(ext_file), str(sym_wd_root / "world" / "v05_world_director.json.lock"))
            can_sym = True
        except (OSError, NotImplementedError):
            can_sym = False
        if can_sym:
            with self.assertRaises(director.WorldDirectorError) as ctx_wd_sym:
                director.set_smoke_knob(sym_wd_root, smoke_knob="light_ink", now_iso=t_iso)
            self.assertEqual(ctx_wd_sym.exception.reason_code, "UNSAFE_SYMLINK")
            self.assertEqual(ext_file.read_text(encoding="utf-8"), "UNTOUCHED\n")


class TestW60LivingTownDesireWitnesses(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="nyairo-w60-town-")
        self.tmp = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_01_zero_write_get_keeper_challenges_temptations_grove_and_plaza(self) -> None:
        root = self.tmp / "town_root"
        root.mkdir(parents=True, exist_ok=True)
        before = _snapshot_tree(root)

        c0, b0 = town_view.read_v05_living_town_view(
            root, has_subject_capability=False, now_iso="2026-11-27T12:00:00+08:00"
        )
        self.assertEqual(c0, 200)
        self.assertEqual(_snapshot_tree(root), before)
        self.assertIn("desire_witnesses", b0)
        self.assertEqual(len(b0["desire_witnesses"]["street_temptation_catalog"]), 5)
        self.assertEqual(len(b0["desire_witnesses"]["keeper_obsession_links"]), 5)

        # Act 2 keeper challenge: cash_bid refused -> bookbox_clue reveals swap -> swap_offer unlocks!
        c_cash, b_cash = town_view.handle_v05_living_town_action(
            root,
            {
                "action": "attempt_keeper_desire_challenge",
                "regular_id": "uncle_zhou",
                "desire_id": "desire_act2_book",
                "challenge_mode": "cash_bid",
                "operation_key": "op_k_cash",
            },
            has_subject_capability=False,
            now_iso="2026-11-27T12:10:00+08:00",
        )
        self.assertEqual(c_cash, 200)
        self.assertFalse(b_cash["action_receipt"]["unlocked"])
        self.assertEqual(b_cash["action_receipt"]["reason_code"], town_engine.KEEPER_SELF_RESERVED_CODE)

        c_clue, b_clue = town_view.handle_v05_living_town_action(
            root,
            {
                "action": "attempt_keeper_desire_challenge",
                "regular_id": "uncle_zhou",
                "desire_id": "desire_act2_book",
                "challenge_mode": "bookbox_clue",
                "book_id": "book_starter_tide_notes",
                "operation_key": "op_k_clue",
            },
            has_subject_capability=False,
            now_iso="2026-11-27T12:15:00+08:00",
        )
        self.assertEqual(c_clue, 200)
        self.assertTrue(b_clue["action_receipt"]["clue_revealed"])
        self.assertIn("woodcut_exlibris", b_clue["action_receipt"]["swap_item_refs"])

        c_swap, b_swap = town_view.handle_v05_living_town_action(
            root,
            {
                "action": "attempt_keeper_desire_challenge",
                "regular_id": "uncle_zhou",
                "desire_id": "desire_act2_book",
                "challenge_mode": "swap_offer",
                "swap_item_ref": "woodcut_exlibris",
                "operation_key": "op_k_swap",
            },
            has_subject_capability=False,
            now_iso="2026-11-27T12:20:00+08:00",
        )
        self.assertEqual(c_swap, 200)
        self.assertTrue(b_swap["action_receipt"]["unlocked"])
        self.assertIn("uncle_zhou", b_swap["desire_witnesses"]["unlocked_keeper_ids"])

        # Idempotent replay does not duplicate challenge entry
        count_before_replay = len(b_swap["desire_witnesses"]["keeper_challenges"])
        c_rep, b_rep = town_view.handle_v05_living_town_action(
            root,
            {
                "action": "attempt_keeper_desire_challenge",
                "regular_id": "uncle_zhou",
                "desire_id": "desire_act2_book",
                "challenge_mode": "swap_offer",
                "swap_item_ref": "woodcut_exlibris",
                "operation_key": "op_k_swap",
            },
            has_subject_capability=False,
            now_iso="2026-11-27T12:21:00+08:00",
        )
        self.assertEqual(c_rep, 200)
        self.assertTrue(b_rep["action_receipt"]["idempotent_replay"])
        self.assertEqual(len(b_rep["desire_witnesses"]["keeper_challenges"]), count_before_replay)

        # Street temptation witness: plant-based succeeds; meat/seafood rejected with 400!
        c_tmp, b_tmp = town_view.handle_v05_living_town_action(
            root,
            {
                "action": "record_street_temptation_witness",
                "temptation_id": "roasted_chestnut_soy_latte",
                "outcome": "slipped_up",
                "desire_id": "desire_act1_cup",
                "operation_key": "op_tmp_1",
            },
            has_subject_capability=True,
            now_iso="2026-11-27T18:30:00+08:00",
        )
        self.assertEqual(c_tmp, 200)
        self.assertTrue(b_tmp["action_receipt"]["plant_based"])
        self.assertEqual(b_tmp["desire_witnesses"]["temptation_count"], 1)

        snap_before_bad = _snapshot_tree(root)
        c_meat, b_meat = town_view.handle_v05_living_town_action(
            root,
            {
                "action": "record_street_temptation_witness",
                "item_name_cn": "\u70e4\u9c7c\u4e32",
                "outcome": "spotted",
            },
            has_subject_capability=False,
            now_iso="2026-11-27T18:35:00+08:00",
        )
        self.assertEqual(c_meat, 400)
        self.assertEqual(b_meat["reason_code"], "NON_VEGETARIAN_CONTENT")
        self.assertEqual(_snapshot_tree(root), snap_before_bad)

        # Act 4 secret-grove witness: private_nook note hidden from partner, visible to subject!
        c_g, b_g = town_view.handle_v05_living_town_action(
            root,
            {
                "action": "record_secret_grove_desire_witness",
                "desire_id": "desire_act4_grove",
                "glint_kind": "hidden_stone_cache",
                "territory_mode": "private_nook",
                "carried_kind": "book",
                "note_cn": "老树石缝里藏着TA未公开的草图本",
                "operation_key": "op_grove_priv",
            },
            has_subject_capability=True,
            now_iso="2026-11-27T19:00:00+08:00",
        )
        self.assertEqual(c_g, 200)
        self.assertEqual(len(b_g["desire_witnesses"]["secret_grove_witnesses"]), 1)
        self.assertIn("草图本", b_g["desire_witnesses"]["secret_grove_witnesses"][0]["note_cn"])

        _, partner_town = town_view.read_v05_living_town_view(
            root, has_subject_capability=False, now_iso="2026-11-27T19:05:00+08:00"
        )
        p_grove = partner_town["desire_witnesses"]["secret_grove_witnesses"][0]
        self.assertEqual(p_grove["note_cn"], "")
        self.assertTrue(p_grove["private_redacted"])

        # Act 5 plaza milestone witness + commemorative bulletin
        c_p, b_p = town_view.handle_v05_living_town_action(
            root,
            {
                "action": "record_act5_plaza_milestone_witness",
                "milestone_title_cn": "老树空坪秋夜素茶小聚",
                "desire_id": "desire_act5_plaza",
                "spot_id": "blank_grove",
                "showcase_kind": "tea_tasting_table",
                "eleventh_hour_twist_cn": "傍晚突降一阵小风差点吹灭纸灯",
                "resolution_note_cn": "改用玻璃灯罩稳住暖光，街坊捧着热焙茶聊到夜深。",
                "season_index": 1,
                "witness_regular_ids": ["auntie_lin", "uncle_zhou", "feeder_su"],
                "operation_key": "op_plaza_1",
            },
            has_subject_capability=False,
            now_iso="2026-11-27T20:00:00+08:00",
        )
        self.assertEqual(c_p, 200)
        self.assertEqual(b_p["desire_witnesses"]["plaza_milestone_count"], 1)
        self.assertTrue(b_p["desire_witnesses"]["latest_plaza_milestone"]["permanent_town_mark"])
        notice_titles = [n["title_cn"] for n in b_p["bulletin_followups"]]
        self.assertTrue(any("老树空坪秋夜素茶小聚" in t for t in notice_titles))

        # Forget Barrier fail-closed empties all desire_witnesses & world_director desire_beats cleanly
        rlf_path = root.joinpath(*forget_mod.STATE_REL_PATH)
        rlf_path.parent.mkdir(parents=True, exist_ok=True)
        rlf_path.write_text("{corrupt_rlf", encoding="utf-8")
        c_fc, b_fc = town_view.read_v05_living_town_view(
            root, has_subject_capability=True, now_iso="2026-11-27T20:05:00+08:00"
        )
        self.assertEqual(c_fc, 200)
        self.assertTrue(b_fc["desire_witnesses"]["barrier_fail_closed"])
        self.assertEqual(b_fc["desire_witnesses"]["keeper_challenges"], [])
        self.assertEqual(b_fc["desire_witnesses"]["street_temptations"], [])
        self.assertEqual(b_fc["desire_witnesses"]["secret_grove_witnesses"], [])
        self.assertEqual(b_fc["desire_witnesses"]["plaza_milestones"], [])
        self.assertEqual(b_fc["ground_strata"]["grove_visits"], [])
        self.assertEqual(b_fc["world_director"]["desire_beats"], [])
        self.assertEqual(b_fc["world_director"]["daily_sheet"]["desire_beats"], [])

    def test_02_wave63_grove_provenance_partner_beat_strip_overflow_and_weather_calm_gates(self) -> None:
        root = self.tmp / "town_w63_root"
        root.mkdir(parents=True, exist_ok=True)
        t_iso = "2026-11-27T14:00:00+08:00"

        # 1) Text overflow rejected with 400 INVALID_FIELDS (not silently truncated); cinnamon allowed; EN meat rejected
        c_over, b_over = town_view.handle_v05_living_town_action(
            root,
            {
                "action": "record_street_temptation_witness",
                "item_name_cn": "\u8336" * 200,
                "outcome": "spotted",
            },
            has_subject_capability=True,
            now_iso=t_iso,
        )
        self.assertEqual(c_over, 400)
        self.assertEqual(b_over["reason_code"], "INVALID_FIELDS")

        c_note_over, b_note_over = town_view.handle_v05_living_town_action(
            root,
            {
                "action": "record_street_temptation_witness",
                "item_name_cn": "\u8089\u6842\u71d5\u9ea6\u5377",
                "note_cn": "\u597d" * 500,
                "outcome": "spotted",
            },
            has_subject_capability=True,
            now_iso=t_iso,
        )
        self.assertEqual(c_note_over, 400)
        self.assertEqual(b_note_over["reason_code"], "INVALID_FIELDS")

        c_en_meat, b_en_meat = town_view.handle_v05_living_town_action(
            root,
            {
                "action": "record_street_temptation_witness",
                "item_name_cn": "Smoked \u006f\u0079\u0073\u0074\u0065\u0072 and \u0068\u0061\u006d roll",
                "outcome": "spotted",
            },
            has_subject_capability=True,
            now_iso=t_iso,
        )
        self.assertEqual(c_en_meat, 400)
        self.assertEqual(b_en_meat["reason_code"], "NON_VEGETARIAN_CONTENT")

        c_cin, _ = town_view.handle_v05_living_town_action(
            root,
            {
                "action": "record_street_temptation_witness",
                "item_name_cn": "\u8089\u6842\u82f9\u679c\u71d5\u9ea6\u5377",
                "outcome": "resisted",
            },
            has_subject_capability=True,
            now_iso=t_iso,
        )
        self.assertEqual(c_cin, 200)

        # 2) Weather Veto & Calm Gate on record_secret_grove_desire_witness & record_act5_plaza_milestone_witness
        for veto_w in ("typhoon", "thunder_blackout", "coastal_mist"):
            cg_v, bg_v = town_view.handle_v05_living_town_action(
                root,
                {
                    "action": "record_secret_grove_desire_witness",
                    "glint_kind": "grove_lantern",
                    "territory_mode": "shared_open",
                    "weather_override": veto_w,
                },
                has_subject_capability=True,
                now_iso=t_iso,
            )
            self.assertEqual(cg_v, 409, veto_w)
            self.assertEqual(bg_v["reason_code"], "WEATHER_VETO", veto_w)

            cp_v, bp_v = town_view.handle_v05_living_town_action(
                root,
                {
                    "action": "record_act5_plaza_milestone_witness",
                    "milestone_title_cn": "\u7a7a\u576a\u7d20\u8336\u5c0f\u805a",
                    "weather_override": veto_w,
                },
                has_subject_capability=False,
                now_iso=t_iso,
            )
            self.assertEqual(cp_v, 409, veto_w)
            self.assertEqual(bp_v["reason_code"], "WEATHER_VETO", veto_w)

        # Calm Gate quiet day blocks both outdoor witness actions cleanly with CALM_GATE
        quiet_root = self.tmp / "town_quiet_root"
        _write_json_lf(
            quiet_root / "world" / "v05_world_director.json",
            {
                "schema_version": director.STATE_SCHEMA,
                "calm_gate": {"is_quiet_day": True, "quiet_days_in_7d": 3},
                "daily_sheet": {"local_date": "2026-11-27", "weather": "clear", "is_quiet_day": True},
            },
        )
        cg_q, bg_q = town_view.handle_v05_living_town_action(
            quiet_root,
            {"action": "record_secret_grove_desire_witness", "glint_kind": "grove_lantern"},
            has_subject_capability=True,
            now_iso=t_iso,
        )
        self.assertEqual(cg_q, 409)
        self.assertEqual(bg_q["reason_code"], "CALM_GATE")
        cp_q, bp_q = town_view.handle_v05_living_town_action(
            quiet_root,
            {"action": "record_act5_plaza_milestone_witness", "milestone_title_cn": "\u9759\u65e5\u7a7a\u576a\u8336\u5e2d"},
            has_subject_capability=False,
            now_iso=t_iso,
        )
        self.assertEqual(cp_q, 409)
        self.assertEqual(bp_q["reason_code"], "CALM_GATE")

        # 3) #584 Bug 3: grove_visits carries desire_id, witness_id, source_refs & hides under Forget Barrier
        cg_ok, bg_ok = town_view.handle_v05_living_town_action(
            root,
            {
                "action": "record_secret_grove_desire_witness",
                "desire_id": "des_grove_prov_77",
                "glint_kind": "grove_lantern",
                "territory_mode": "shared_open",
                "note_cn": "GROVE_VISIT_PROVENANCE_CANARY_77",
                "weather_override": "clear",
            },
            has_subject_capability=True,
            now_iso=t_iso,
        )
        self.assertEqual(cg_ok, 200)
        wid = bg_ok["action_receipt"]["witness_id"]
        gv_last = bg_ok["ground_strata"]["grove_visits"][-1]
        self.assertEqual(gv_last["desire_id"], "des_grove_prov_77")
        self.assertEqual(gv_last["witness_id"], wid)
        self.assertIn("des_grove_prov_77", gv_last["source_refs"])
        self.assertIn(wid, gv_last["source_refs"])

        st_fg, _ = forget_mod.execute_explicit_forget(
            root,
            source_ids=["des_grove_prov_77", wid],
            operation_id="op-w63-fg-grove",
            now_iso="2026-11-27T14:10:00+08:00",
        )
        self.assertEqual(st_fg, 200)
        _, lt_after_fg = town_view.read_v05_living_town_view(
            root, has_subject_capability=True, now_iso="2026-11-27T14:15:00+08:00"
        )
        self.assertNotIn("GROVE_VISIT_PROVENANCE_CANARY_77", json.dumps(lt_after_fg, ensure_ascii=False))

        # 4) Partner read strips stale persisted world_director beats if mainline is shared=False
        stale_wd_root = self.tmp / "town_stale_priv_beats"
        _write_json_lf(
            stale_wd_root / "life" / "v06_desire_mainline.json",
            {
                "schema_version": "nyairo.v06.desire_mainline.v1",
                "active": True,
                "status": "active",
                "current_season": {
                    "season_id": "priv_unshared_99",
                    "shared": False,
                    "status": "active",
                    "current_act": "act_2_keeper_obsession_and_rivalry",
                },
            },
        )
        _write_json_lf(
            stale_wd_root / "world" / "v05_world_director.json",
            {
                "schema_version": director.STATE_SCHEMA,
                "daily_sheet": {
                    "local_date": "2026-11-27",
                    "weather": "clear",
                    "desire_beats": [
                        {
                            "beat_id": "stale_priv_beat_1",
                            "beat_kind": "keeper_obsession_cue",
                            "desire_id": "priv_unshared_99",
                            "shared": False,
                            "cue_cn": "STALE_PRIVATE_BEAT_CANARY_99",
                        }
                    ],
                },
            },
        )
        _, partner_lt_priv = town_view.read_v05_living_town_view(
            stale_wd_root, has_subject_capability=False, now_iso=t_iso
        )
        self.assertNotIn("STALE_PRIVATE_BEAT_CANARY_99", json.dumps(partner_lt_priv, ensure_ascii=False))


class TestW60HomeCraftDesireWitnesses(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="nyairo-w60-craft-")
        self.tmp = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_01_crumpled_signal_invariant_and_act3_subject_crumpled_sheet(self) -> None:
        # CRITICAL INVARIANT: signal_crumpled_draft stays partner-only & untouched
        self.assertIn("signal_crumpled_draft", craft_view.PARTNER_ALLOWED_ACTIONS)
        self.assertIn("signal_crumpled_draft", craft_view.SUBJECT_FORBIDDEN_PARTNER_ONLY_ACTIONS)
        self.assertNotIn("signal_crumpled_draft", craft_view.SUBJECT_ALLOWED_ACTIONS)
        self.assertIn("log_subject_crumpled_sheet", craft_view.SUBJECT_ONLY_ACTIONS)
        self.assertIn("log_subject_crumpled_sheet", craft_view.SUBJECT_ALLOWED_ACTIONS)
        self.assertNotIn("log_subject_crumpled_sheet", craft_view.PARTNER_ALLOWED_ACTIONS)

        root = self.tmp / "craft_act3_root"
        root.mkdir(parents=True, exist_ok=True)
        before = _snapshot_tree(root)

        # Partner calling log_subject_crumpled_sheet -> 403 FORBIDDEN_ACTOR_SIDE, zero write!
        c_deny, b_deny = craft_view.handle_v05_home_craft_action(
            root,
            {"action": "log_subject_crumpled_sheet", "disposal_kind": "wastebasket"},
            has_subject_capability=False,
            now_iso="2026-11-27T21:00:00+08:00",
        )
        self.assertEqual(c_deny, 403)
        self.assertEqual(b_deny["reason_code"], "FORBIDDEN_ACTOR_SIDE")
        self.assertEqual(_snapshot_tree(root), before)

        with self.assertRaises(craft_engine.V05HomeCraftError) as ctx_e:
            craft_engine.log_subject_crumpled_sheet(root, author_side="partner")
        self.assertEqual(ctx_e.exception.status_code, 403)
        self.assertEqual(ctx_e.exception.reason_code, "FORBIDDEN_ACTOR_SIDE")

        # Subject logs Act 3 crumpled sheet with private note; partner signal stays None!
        c_s, b_s = craft_view.handle_v05_home_craft_action(
            root,
            {
                "action": "log_subject_crumpled_sheet",
                "disposal_kind": "winter_hearth",
                "project_label_cn": "海岸风物志第三章",
                "private_note_cn": "连续改了三版还是卡壳，不想让对方看出慌张。",
                "desire_id": "desire_act3_booklet",
                "shared": False,
                "operation_key": "op_sub_sheet_1",
            },
            has_subject_capability=True,
            now_iso="2026-11-27T21:10:00+08:00",
        )
        self.assertEqual(c_s, 200)
        self.assertIsNone(b_s["crumpled_draft_signal"])
        self.assertEqual(b_s["subject_crumpled_sheets"]["count_today"], 1)
        self.assertIn("不想让对方看出慌张", b_s["subject_crumpled_sheets"]["entries"][0]["private_note_cn"])

        # Partner read sees visible physical cue & count, NEVER unshared private_note_cn!
        _, p_view = craft_view.read_v05_home_craft_view(
            root, has_subject_capability=False, now_iso="2026-11-27T21:15:00+08:00"
        )
        self.assertIsNone(p_view["crumpled_draft_signal"])
        self.assertEqual(p_view["subject_crumpled_sheets"]["count_today"], 1)
        self.assertTrue(p_view["subject_crumpled_sheets"]["visible_cue_cn"])
        self.assertEqual(p_view["subject_crumpled_sheets"]["entries"][0]["private_note_cn"], "")
        self.assertTrue(p_view["subject_crumpled_sheets"]["entries"][0]["private_redacted"])

        # Partner's own signal_crumpled_draft still works independently without disturbing subject sheets!
        c_ps, b_ps = craft_view.handle_v05_home_craft_action(
            root,
            {"action": "signal_crumpled_draft", "disposal_kind": "wastebasket", "operation_key": "op_p_cds"},
            has_subject_capability=False,
            now_iso="2026-11-27T21:20:00+08:00",
        )
        self.assertEqual(c_ps, 200)
        self.assertEqual(b_ps["crumpled_draft_signal"]["crumpled_count_today"], 1)
        self.assertEqual(b_ps["subject_crumpled_sheets"]["count_today"], 1)

    def test_02_act4_creative_corner_privacy_sanctuary_layout_and_act5_heirloom(self) -> None:
        root = self.tmp / "craft_act45_root"
        root.mkdir(parents=True, exist_ok=True)

        # Partner cannot unlock TA's creative corner (403 FORBIDDEN_ACTOR_SIDE)
        c_deny, b_deny = craft_view.handle_v05_home_craft_action(
            root,
            {"action": "unlock_subject_creative_corner", "corner_title_cn": "越权角"},
            has_subject_capability=False,
            now_iso="2026-11-27T22:00:00+08:00",
        )
        self.assertEqual(c_deny, 403)
        self.assertEqual(b_deny["reason_code"], "FORBIDDEN_ACTOR_SIDE")

        # 1) Subject unlocks private_nook -> partner sees exterior only; BOTH private & peek hint redacted!
        c_priv, b_priv = craft_view.handle_v05_home_craft_action(
            root,
            {
                "action": "unlock_subject_creative_corner",
                "corner_title_cn": "窗台素描小角",
                "micro_zone": "window_sill",
                "visibility_mode": "private_nook",
                "public_exterior_cn": "窗台边支起了折叠画板与温热麦茶杯。",
                "invited_peek_hint_cn": "画夹边缘露出一角灯塔草图。",
                "private_interior_note_cn": "里面藏着准备送给对方的秘密纪念插画草稿。",
                "desire_id": "desire_act4_corner",
                "operation_key": "op_corner_priv",
            },
            has_subject_capability=True,
            now_iso="2026-11-27T22:05:00+08:00",
        )
        self.assertEqual(c_priv, 200)
        self.assertIn("秘密纪念插画草稿", b_priv["subject_creative_corner"]["private_interior_note_cn"])

        _, p_priv = craft_view.read_v05_home_craft_view(
            root, has_subject_capability=False, now_iso="2026-11-27T22:06:00+08:00"
        )
        pc = p_priv["subject_creative_corner"]
        self.assertTrue(pc["unlocked"])
        self.assertTrue(pc["internals_redacted"])
        self.assertFalse(pc["peek_allowed"])
        self.assertEqual(pc["private_interior_note_cn"], "")
        self.assertEqual(pc["invited_peek_hint_cn"], "")
        self.assertIn("折叠画板", pc["public_exterior_cn"])

        # 2) Subject switches corner to invited_peek -> partner sees peek hint, private interior STILL redacted!
        c_peek, _ = craft_view.handle_v05_home_craft_action(
            root,
            {
                "action": "unlock_subject_creative_corner",
                "corner_title_cn": "窗台素描小角",
                "micro_zone": "window_sill",
                "visibility_mode": "invited_peek",
                "public_exterior_cn": "窗台边支起了折叠画板与温热麦茶杯。",
                "invited_peek_hint_cn": "画夹边缘露出一角灯塔草图。",
                "private_interior_note_cn": "里面藏着准备送给对方的秘密纪念插画草稿。",
                "desire_id": "desire_act4_corner",
                "operation_key": "op_corner_peek",
            },
            has_subject_capability=True,
            now_iso="2026-11-27T22:10:00+08:00",
        )
        self.assertEqual(c_peek, 200)
        _, p_peek = craft_view.read_v05_home_craft_view(
            root, has_subject_capability=False, now_iso="2026-11-27T22:11:00+08:00"
        )
        self.assertTrue(p_peek["subject_creative_corner"]["peek_allowed"])
        self.assertTrue(p_peek["subject_creative_corner"]["internals_redacted"])
        self.assertIn("灯塔草图", p_peek["subject_creative_corner"]["invited_peek_hint_cn"])
        self.assertEqual(p_peek["subject_creative_corner"]["private_interior_note_cn"], "")

        # 3) Act 4 settle_shared_sanctuary_layout (preserves starter zones & workbench/shelf!)
        c_lay, b_lay = craft_view.handle_v05_home_craft_action(
            root,
            {
                "action": "settle_shared_sanctuary_layout",
                "layout_name_cn": "双人暖灯与窗台共生格局",
                "shared_zones": ["desk", "hearth_table", "window_sill"],
                "ritual_note_cn": "晚间收工一起在餐桌暖灯旁温一壶焙茶。",
                "compromise_mode": "respect_corner_boundary",
                "desire_id": "desire_act4_corner",
                "operation_key": "op_layout_1",
            },
            has_subject_capability=False,
            now_iso="2026-11-27T22:15:00+08:00",
        )
        self.assertEqual(c_lay, 200)
        self.assertTrue(b_lay["shared_sanctuary_layout"]["settled"])
        self.assertTrue(b_lay["shared_sanctuary_layout"]["preserves_existing_zones"])
        self.assertEqual(len(b_lay["home_arrangement"]["zones"]), len(craft_engine.VALID_MICRO_ZONES))

        # 4) Act 5 mint_act5_commemorative_heirloom -> durable heirloom + preserves all 6 starter objects!
        c_hl, b_hl = craft_view.handle_v05_home_craft_action(
            root,
            {
                "action": "mint_act5_commemorative_heirloom",
                "title_cn": "第一季共居素陶风物灯罩",
                "inscription_cn": "秋夜空坪小聚留念，常亮玄关木架。",
                "display_zone": "entryway_shelf",
                "season_index": 1,
                "arc_summary_cn": "从初搬新居到空坪素茶小聚的完整五幕见证。",
                "desire_id": "desire_act5_plaza",
                "operation_key": "op_hl_1",
            },
            has_subject_capability=False,
            now_iso="2026-11-27T22:20:00+08:00",
        )
        self.assertEqual(c_hl, 200)
        self.assertEqual(len(b_hl["act5_commemorative_heirlooms"]), 1)
        hl = b_hl["act5_commemorative_heirlooms"][0]
        self.assertTrue(hl["durable"])
        self.assertFalse(hl["expires_at_midnight"])
        self.assertEqual(hl["missed_penalty"], 0)
        self.assertEqual(hl["display_zone"], "entryway_shelf")

        patina_ids = {row["object_id"] for row in b_hl["object_patina"]}
        for starter_id in craft_engine.STARTER_OBJECT_IDS:
            self.assertIn(starter_id, patina_ids)
        self.assertIn(hl["linked_object_id"], patina_ids)

        # Idempotent replay (exact matching payload) + conflict detection (409 OPERATION_KEY_CONFLICT)
        c_hl_rep, b_hl_rep = craft_view.handle_v05_home_craft_action(
            root,
            {
                "action": "mint_act5_commemorative_heirloom",
                "title_cn": "第一季共居素陶风物灯罩",
                "inscription_cn": "秋夜空坪小聚留念，常亮玄关木架。",
                "display_zone": "entryway_shelf",
                "season_index": 1,
                "arc_summary_cn": "从初搬新居到空坪素茶小聚的完整五幕见证。",
                "desire_id": "desire_act5_plaza",
                "operation_key": "op_hl_1",
            },
            has_subject_capability=False,
            now_iso="2026-11-27T22:21:00+08:00",
        )
        self.assertEqual(c_hl_rep, 200)
        self.assertTrue(b_hl_rep["action_receipt"]["idempotent_replay"])
        self.assertEqual(len(b_hl_rep["act5_commemorative_heirlooms"]), 1)

        c_hl_conf, b_hl_conf = craft_view.handle_v05_home_craft_action(
            root,
            {
                "action": "mint_act5_commemorative_heirloom",
                "title_cn": "篡改标题的冲突传承物",
                "display_zone": "desk",
                "season_index": 1,
                "operation_key": "op_hl_1",
            },
            has_subject_capability=False,
            now_iso="2026-11-27T22:22:00+08:00",
        )
        self.assertEqual(c_hl_conf, 409)
        self.assertEqual(b_hl_conf["reason_code"], "OPERATION_KEY_CONFLICT")

        # 5) Forget Barrier per-entity hold & fail-closed redaction (including promoted object_patina!)
        rlf_path = root.joinpath(*forget_mod.STATE_REL_PATH)
        _write_json_lf(
            rlf_path,
            {
                "schema_version": forget_mod.SCHEMA_VERSION,
                "revision": 1,
                "holds": {
                    "hold_corner": {
                        "status": forget_mod.CASE_HOLD_PENDING,
                        "read_blocked": True,
                        "scoped_source_ids": [hl["heirloom_id"], "desire_act4_corner"],
                    }
                },
                "sources": {},
                "derivations": {},
                "forget_cases": {},
            },
        )
        _, b_held = craft_view.read_v05_home_craft_view(
            root, has_subject_capability=True, now_iso="2026-11-27T22:25:00+08:00"
        )
        self.assertFalse(b_held["subject_creative_corner"]["unlocked"])
        self.assertFalse(b_held["shared_sanctuary_layout"]["settled"])
        self.assertEqual(b_held["act5_commemorative_heirlooms"], [])
        self.assertNotIn("第一季共居素陶风物灯罩", json.dumps(b_held["object_patina"], ensure_ascii=False))
        held_patina_ids = {row["object_id"] for row in b_held["object_patina"]}
        for starter_id in craft_engine.STARTER_OBJECT_IDS:
            self.assertIn(starter_id, held_patina_ids)

        rlf_path.write_text("{corrupt_rlf", encoding="utf-8")
        _, b_fc = craft_view.read_v05_home_craft_view(
            root, has_subject_capability=True, now_iso="2026-11-27T22:30:00+08:00"
        )
        self.assertTrue(b_fc["barrier_fail_closed"])
        self.assertTrue(b_fc["desire_craft_witnesses"]["barrier_fail_closed"])
        self.assertEqual(b_fc["act5_commemorative_heirlooms"], [])
        self.assertEqual(b_fc["object_patina"], [])

    def test_02b_wave63_lock_symlink_patina_provenance_veg_filter_and_op_conflict(self) -> None:
        t_iso = "2026-11-27T22:35:00+08:00"

        # 1) #580 P1-5: Symlinked .lock file rejected BEFORE acquiring lock (zero outside file writes!)
        outside = self.tmp / "craft_outside"
        outside.mkdir(parents=True, exist_ok=True)
        pwn_target = outside / "pwned_lock.txt"
        sym_root = self.tmp / "craft_lock_sym_root"
        (sym_root / "world").mkdir(parents=True, exist_ok=True)
        try:
            os.symlink(str(pwn_target), str(sym_root / "world" / "v05_home_craft.json.lock"))
            can_sym = True
        except (OSError, NotImplementedError):
            can_sym = False
        if can_sym:
            c_sym, b_sym = craft_view.handle_v05_home_craft_action(
                sym_root,
                {"action": "log_subject_crumpled_sheet", "disposal_kind": "wastebasket"},
                has_subject_capability=True,
                now_iso=t_iso,
            )
            self.assertEqual(c_sym, 400)
            self.assertEqual(b_sym["reason_code"], "UNSAFE_SYMLINK")
            self.assertFalse(pwn_target.exists())

        # Also rejected barrier-closed call on empty root creates ZERO .lock files!
        fc_empty = self.tmp / "craft_fc_no_lock"
        rlf_fc = fc_empty.joinpath(*forget_mod.STATE_REL_PATH)
        rlf_fc.parent.mkdir(parents=True, exist_ok=True)
        rlf_fc.write_text("{corrupt_rlf", encoding="utf-8")
        c_fc_w, _ = craft_view.handle_v05_home_craft_action(
            fc_empty,
            {"action": "log_subject_crumpled_sheet", "disposal_kind": "wastebasket"},
            has_subject_capability=True,
            now_iso=t_iso,
        )
        self.assertEqual(c_fc_w, 409)
        self.assertFalse((fc_empty / "world" / "v05_home_craft.json.lock").exists())

        # 2) #580 P1-9: Expanded CN + EN meat/seafood terms rejected, while cinnamon & plant words succeed!
        veg_root = self.tmp / "craft_veg_root"
        veg_root.mkdir(parents=True, exist_ok=True)
        for bad_label, bad_note in (
            ("\u70e4\u9e2d\u70b8\u9e21\u9999\u80a0\u725b\u6392\u8349\u7a3f", "clean note"),
            ("\u751f\u86b5\u7261\u86ce\u6247\u8d1d\u9e45\u809d\u814a\u80a0\u732a\u6392", "clean note"),
            ("clean label", "grilled \u0070\u006f\u0072\u006b \u0073\u0074\u0065\u0061\u006b and \u0073\u0061\u006c\u006d\u006f\u006e"),
            ("clean label", "\u006c\u006f\u0062\u0073\u0074\u0065\u0072 \u0073\u0063\u0061\u006c\u006c\u006f\u0070 \u0073\u0071\u0075\u0069\u0064 \u0068\u0061\u006d"),
        ):
            cb, bb = craft_view.handle_v05_home_craft_action(
                veg_root,
                {
                    "action": "log_subject_crumpled_sheet",
                    "disposal_kind": "wastebasket",
                    "project_label_cn": bad_label,
                    "private_note_cn": bad_note,
                },
                has_subject_capability=True,
                now_iso=t_iso,
            )
            self.assertEqual(cb, 400, (bad_label, bad_note))
            self.assertEqual(bb["reason_code"], "INVALID_FIELDS")

        c_plant, b_plant = craft_view.handle_v05_home_craft_action(
            veg_root,
            {
                "action": "log_subject_crumpled_sheet",
                "disposal_kind": "wastebasket",
                "project_label_cn": "\u8089\u6842\u82f9\u679c\u8336\u4e0e\u591a\u8089\u76c6\u683d\u624b\u8bb0",
                "private_note_cn": "chamomile oat cookie and roasted mushroom sketch",
                "desire_id": "des_sheet_w63",
                "operation_key": "op_sheet_w63",
            },
            has_subject_capability=True,
            now_iso=t_iso,
        )
        self.assertEqual(c_plant, 200, b_plant)

        # Conflicting reuse of op_sheet_w63 -> 409 OPERATION_KEY_CONFLICT
        c_s_conf, b_s_conf = craft_view.handle_v05_home_craft_action(
            veg_root,
            {
                "action": "log_subject_crumpled_sheet",
                "disposal_kind": "winter_hearth",
                "project_label_cn": "\u53e6\u4e00\u4efd\u4e0d\u540c\u8349\u7a3f",
                "operation_key": "op_sheet_w63",
            },
            has_subject_capability=True,
            now_iso=t_iso,
        )
        self.assertEqual(c_s_conf, 409)
        self.assertEqual(b_s_conf["reason_code"], "OPERATION_KEY_CONFLICT")

        # Author-side scoping on settle_shared_sanctuary_layout operation_key
        c_lay_p, _ = craft_view.handle_v05_home_craft_action(
            veg_root,
            {"action": "settle_shared_sanctuary_layout", "layout_name_cn": "\u4f34\u4fa3\u5171\u5c45\u89d2", "operation_key": "shared_k1"},
            has_subject_capability=False,
            now_iso=t_iso,
        )
        c_lay_s, b_lay_s = craft_view.handle_v05_home_craft_action(
            veg_root,
            {"action": "settle_shared_sanctuary_layout", "layout_name_cn": "TA\u5171\u5c45\u89d2", "operation_key": "shared_k1"},
            has_subject_capability=True,
            now_iso=t_iso,
        )
        self.assertEqual(c_lay_p, 200)
        self.assertEqual(c_lay_s, 200)
        self.assertFalse(b_lay_s["action_receipt"]["idempotent_replay"])

        # 3) #584 Bug 4: promoted object_patina carries heirloom_id, desire_id, season_id, source_refs
        #    and is strictly hidden by explicit_forget on season_id / desire_id / heirloom_id!
        prov_root = self.tmp / "craft_patina_prov_root"
        _write_json_lf(
            prov_root / "life" / "v06_desire_mainline.json",
            {
                "schema_version": "nyairo.v06.desire_mainline.v1",
                "active": False,
                "status": "culminated",
                "current_season": {
                    "season_id": "ambs_s1_prov_55",
                    "season_index": 1,
                    "open_drawer": {"long_aspiration": {"id": "mld_long_prov_55", "desire_id": "mld_long_prov_55"}},
                },
            },
        )
        c_hp, b_hp = craft_view.handle_v05_home_craft_action(
            prov_root,
            {
                "action": "mint_act5_commemorative_heirloom",
                "title_cn": "PATINA_PROVENANCE_CANARY_55",
                "display_zone": "entryway_shelf",
                "season_index": 1,
                "desire_id": "mld_long_prov_55",
            },
            has_subject_capability=False,
            now_iso=t_iso,
        )
        self.assertEqual(c_hp, 200)
        hl_doc = b_hp["act5_commemorative_heirlooms"][0]
        promoted_row = next(r for r in b_hp["object_patina"] if r["object_id"] == hl_doc["linked_object_id"])
        self.assertEqual(promoted_row["heirloom_id"], hl_doc["heirloom_id"])
        self.assertEqual(promoted_row["desire_id"], "mld_long_prov_55")
        self.assertEqual(promoted_row["season_id"], "ambs_s1_prov_55")
        self.assertIn(hl_doc["heirloom_id"], promoted_row["source_refs"])
        self.assertIn("mld_long_prov_55", promoted_row["source_refs"])
        self.assertIn("ambs_s1_prov_55", promoted_row["source_refs"])

        st_fg_h, _ = forget_mod.execute_explicit_forget(
            prov_root,
            source_ids=["mld_long_prov_55", hl_doc["heirloom_id"]],
            operation_id="op-w63-fg-patina",
            now_iso="2026-11-27T22:40:00+08:00",
        )
        self.assertEqual(st_fg_h, 200)
        _, hc_fg_out = craft_view.read_v05_home_craft_view(
            prov_root, has_subject_capability=True, now_iso="2026-11-27T22:41:00+08:00"
        )
        self.assertNotIn("PATINA_PROVENANCE_CANARY_55", json.dumps(hc_fg_out, ensure_ascii=False))

    def test_03_strict_hygiene_all_six_owned_files(self) -> None:
        owned_files = (
            REPO_ROOT / "components" / "world" / "scripts" / "v05_world_director.py",
            REPO_ROOT / "components" / "world" / "scripts" / "v05_living_town_engine.py",
            REPO_ROOT / "components" / "phone" / "v05_living_town_view.py",
            REPO_ROOT / "components" / "world" / "scripts" / "v05_home_craft_engine.py",
            REPO_ROOT / "components" / "phone" / "v05_home_craft_view.py",
            Path(__file__).resolve(),
        )
        for fpath in owned_files:
            raw = fpath.read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), f"BOM found in {fpath}")
            self.assertNotIn(b"\r", raw, f"CR found in {fpath}")
            text = raw.decode("utf-8")
            so_chars = [ch for ch in text if unicodedata.category(ch) == "So"]
            self.assertEqual(so_chars, [], f"unicode.So chars in {fpath}: {so_chars[:5]!r}")
            for mw in FORBIDDEN_MEAT_SEAFOOD_WORDS:
                self.assertNotIn(mw, text, f"Forbidden non-veg token {mw!r} in {fpath}")
            en_words = set(re.findall(r"[a-z]+", text.lower()))
            for ew in (
                "\u0070\u006f\u0072\u006b",
                "\u0062\u0065\u0065\u0066",
                "\u0073\u0074\u0065\u0061\u006b",
                "\u0062\u0061\u0063\u006f\u006e",
                "\u0063\u0068\u0069\u0063\u006b\u0065\u006e",
                "\u0073\u0061\u0075\u0073\u0061\u0067\u0065",
                "\u0073\u0061\u006c\u006d\u006f\u006e",
                "\u0073\u0068\u0072\u0069\u006d\u0070",
                "\u0063\u0072\u0061\u0062",
                "\u006c\u006f\u0062\u0073\u0074\u0065\u0072",
                "\u006f\u0079\u0073\u0074\u0065\u0072",
                "\u0073\u0063\u0061\u006c\u006c\u006f\u0070",
            ):
                self.assertNotIn(ew, en_words, f"Forbidden English non-veg word {ew!r} in {fpath}")
            for pron in FORBIDDEN_PRONOUN_TOKENS:
                self.assertNotIn(pron, text, f"Forbidden pronoun {pron!r} in {fpath}")


if __name__ == "__main__":
    unittest.main()
