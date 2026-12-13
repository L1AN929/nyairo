#!/usr/bin/env python3
"""Wave 60-A verification suite: 5-Act Desire Mainline + Temptation Arbitrator + Post-Act-5 Ambition Seasons.

Verifies:
1. Frozen v05_dreams_desires_foreshadow invariants (DEFAULT_DECAY_PER_HOUR_BY_LAYER, ACTIVE_CAP_BY_LAYER)
   and comfort desire coexistence alongside explicit slow-decay mainline desire slots (0.005 / 0.0005).
2. 100% zero-write & opt-in guarantees on empty, unbootstrapped, and idle roots across all GET/read/tick paths.
3. Symlink & realpath containment guards + FORBIDDEN_IDENTITY_KEYS recursive sanitization + operation_key idempotency.
4. Open-drawer 3-layer desire model supporting both preset thematic seeds and arbitrary custom seeds
   with length, plant-based food/drink, and neutral pronoun hygiene enforcement.
5. Temptation/Budget Arbitrator (slip_up, restraint, partner_treat) updating saved reserve, grit, mood tension, and trace.
6. Full 5-Act Mainline Spine (Acts 1 -> 5), partner non-coercive interventions, anti-puppeteer 403 RBAC,
   Act 4 territory negotiation (private_nook / invited_peek / shared_open), partner privacy mask, and Unified Forget Barrier.
7. Repeatable Post-Act-5 Ambition Seasons (incrementing season_index, non-repeating theme selection, carried echoes).
8. Strict file hygiene across all 4 Wave 60-A files (UTF-8 no BOM, pure LF, zero unicode.So, zero meat/seafood, zero forbidden pronouns).
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
import tempfile
import unicodedata
import unittest
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
for _entry in (
    str(REPO_ROOT),
    str(REPO_ROOT / "components"),
    str(REPO_ROOT / "components" / "life" / "scripts"),
    str(REPO_ROOT / "components" / "world" / "scripts"),
    str(REPO_ROOT / "components" / "phone"),
    str(REPO_ROOT / "scripts"),
):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

import body_lived_needs as bln  # noqa: E402
import body_runtime as br  # noqa: E402
from components.life.scripts import v02_representation_lease_forget as rlf  # noqa: E402
from components.life.scripts import v05_dreams_desires_foreshadow as v05_spark  # noqa: E402
from components.life.scripts import v06_desire_mainline_engine as v06_ml  # noqa: E402
from components.phone import v05_dreams_desires_view as spark_view  # noqa: E402
from components.world.scripts import v04_neighborhood_living as v04_nb  # noqa: E402


def _cp(*codes: int) -> str:
    return "".join(chr(c) for c in codes)


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    path.write_bytes(raw)


def _snapshot_tree(root: Path) -> dict[str, tuple[int, int, str]]:
    snap: dict[str, tuple[int, int, str]] = {}
    if not root.exists():
        return snap
    for p in sorted(root.rglob("*")):
        rel = str(p.relative_to(root)).replace("\\", "/")
        st = p.lstat()
        if p.is_file() and not p.is_symlink():
            snap[rel] = (int(st.st_size), int(st.st_mtime_ns), hashlib.sha256(p.read_bytes()).hexdigest())
        else:
            snap[rel] = (0, int(st.st_mtime_ns), "dir_or_link")
    return snap


class TestW60DesireMainlineFiveActsAndArbitrator(unittest.TestCase):
    def _tmp_dir(self, prefix: str) -> Path:
        tmp = Path(tempfile.mkdtemp(prefix=prefix))
        self.addCleanup(lambda: shutil.rmtree(tmp, ignore_errors=True))
        return tmp

    def test_01_frozen_v05_constants_and_zero_write_opt_in_guarantees(self) -> None:
        self.assertEqual(
            v05_spark.DEFAULT_DECAY_PER_HOUR_BY_LAYER,
            {"micro_craving": 0.18, "mid_itch": 0.06, "long_aspiration": 0.015},
        )
        self.assertEqual(
            v05_spark.ACTIVE_CAP_BY_LAYER,
            {"micro_craving": 2, "mid_itch": 2, "long_aspiration": 1},
        )
        self.assertIn("intervene_desire_arc", spark_view.PARTNER_ALLOWED_ACTIONS)
        for subj_act in (
            "ignite_desire_mainline",
            "advance_desire_arc_step",
            "arbitrate_temptation_collision",
        ):
            self.assertIn(subj_act, spark_view.SUBJECT_ONLY_ACTIONS)
            self.assertNotIn(subj_act, spark_view.PARTNER_ALLOWED_ACTIONS)
            self.assertIn(subj_act, spark_view.ACTION_ALLOWED_FIELDS)
        self.assertIn("intervene_desire_arc", spark_view.ACTION_ALLOWED_FIELDS)
        self.assertIn("desire_mainline", spark_view._MIRRORED_DATA_KEYS)

        # Completely empty unbootstrapped root: zero writes across every read & passive tick
        bare = self._tmp_dir("w60-bare-")
        before_bare = _snapshot_tree(bare)
        t0 = "2026-11-27T10:00:00+08:00"

        st_doc, exists, err = v06_ml.read_desire_mainline_state_zero_write(bare)
        self.assertFalse(exists)
        self.assertIsNone(err)
        self.assertFalse(st_doc["active"])

        proj = v06_ml.project_desire_mainline_zero_write(bare, has_subject_capability=False, now_iso=t0)
        self.assertFalse(proj["active"])
        self.assertFalse(proj["state_exists"])

        c_p, body_p = spark_view.read_v05_inner_spark_view(bare, has_subject_capability=False, now_iso=t0)
        c_s, body_s = spark_view.read_v05_inner_spark_view(bare, has_subject_capability=True, now_iso=t0)
        self.assertEqual(c_p, 200)
        self.assertEqual(c_s, 200)
        self.assertFalse(body_p["desire_mainline"]["active"])
        self.assertFalse(body_s["desire_mainline"]["active"])

        tick_ml = v06_ml.tick_desire_mainline_passive(bare, now_iso=t0)
        tick_sp = v05_spark.tick_desire_lifecycle(bare, now_iso=t0)
        em_sp = v05_spark.emerge_autonomous_desires(bare, now_iso=t0)
        self.assertFalse(tick_ml["changed"])
        self.assertFalse(tick_sp["changed"])
        self.assertFalse(em_sp["changed"])
        self.assertEqual(_snapshot_tree(bare), before_bare)

    def test_02_symlink_realpath_containment_and_forbidden_identity_sanitization(self) -> None:
        root = self._tmp_dir("w60-sec-")
        outside = self._tmp_dir("w60-outside-")
        outside_file = outside / "outside_secret.json"
        outside_file.write_text('{"canary": "OUTSIDE_UNTOUCHED"}\n', encoding="utf-8")
        outside_before = outside_file.read_bytes()

        life_dir = root / "life"
        life_dir.mkdir(parents=True, exist_ok=True)
        link_file = life_dir / "v06_desire_mainline.json"
        symlink_supported = True
        try:
            os.symlink(str(outside_file), str(link_file))
        except (OSError, NotImplementedError):
            symlink_supported = False

        if symlink_supported:
            # Read refuses symlink fail-closed with 0 writes
            _, exists_sym, err_sym = v06_ml.read_desire_mainline_state_zero_write(root)
            self.assertFalse(exists_sym)
            self.assertEqual(err_sym, "DESIRE_MAINLINE_STATE_SYMLINK")

            # Write refuses symlink before creating lock or modifying outside file
            with self.assertRaises(v06_ml.V06DesireMainlineError) as ctx:
                v06_ml.ignite_desire_mainline(root, now_iso="2026-11-27T10:00:00+08:00")
            self.assertEqual(ctx.exception.status_code, 400)
            self.assertEqual(ctx.exception.reason_code, "UNSAFE_STATE_PATH")
            self.assertEqual(outside_file.read_bytes(), outside_before)
            self.assertFalse((life_dir / "v06_desire_mainline.json.lock").exists())

            # Symlinked parent directory (<root>/life -> outside_dir) also rejected
            root2 = self._tmp_dir("w60-symdir-")
            os.symlink(str(outside), str(root2 / "life"))
            _, exists_dir, err_dir = v06_ml.read_desire_mainline_state_zero_write(root2)
            self.assertFalse(exists_dir)
            self.assertEqual(err_dir, "DESIRE_MAINLINE_STATE_SYMLINK")
            c_sym, body_sym = spark_view.handle_v05_inner_spark_action(
                root2,
                {"action": "ignite_desire_mainline"},
                has_subject_capability=True,
                now_iso="2026-11-27T10:00:00+08:00",
            )
            self.assertEqual(c_sym, 400)
            self.assertEqual(body_sym["reason_code"], "UNSAFE_STATE_PATH")

        # FORBIDDEN_IDENTITY_KEYS rejected in view and engine payloads, and stripped from loaded state
        clean_root = self._tmp_dir("w60-forbid-")
        for bad_key in ("actor_side", "has_subject_capability", "affection_score", "mood_delta"):
            c_bad, b_bad = spark_view.handle_v05_inner_spark_action(
                clean_root,
                {"action": "ignite_desire_mainline", bad_key: 99},
                has_subject_capability=True,
                now_iso="2026-11-27T10:00:00+08:00",
            )
            self.assertEqual(c_bad, 400)
            self.assertEqual(b_bad["reason_code"], "INVALID_FIELDS")

        with self.assertRaises(v06_ml.V06DesireMainlineError) as ctx_nested:
            v06_ml.ignite_desire_mainline(
                clean_root,
                drawer_seeds={"long_aspiration": {"text": "整理一册香草茶笔记", "affection_delta": 10}},
                now_iso="2026-11-27T10:00:00+08:00",
            )
        self.assertEqual(ctx_nested.exception.status_code, 400)

        sanitized = v06_ml.sanitize_forbidden_identity_keys(
            {"ok": True, "affection_score": 50, "nested": {"mood_delta": 3, "keep": "yes"}}
        )
        self.assertNotIn("affection_score", sanitized)
        self.assertNotIn("mood_delta", sanitized["nested"])
        self.assertEqual(sanitized["nested"]["keep"], "yes")

    def test_03_open_drawer_custom_seeds_hygiene_and_slow_decay_comfort_coexistence(self) -> None:
        root = self._tmp_dir("w60-drawer-")
        t0 = "2026-11-27T09:00:00+08:00"

        # Reject non-plant-based food/drink in custom desire seed (built via codepoints)
        meat_seed = "想学做烤" + _cp(0x725B, 0x6392)
        fish_seed = "想煮一锅" + _cp(0x9C7C) + "汤"
        for bad_food in (meat_seed, fish_seed):
            with self.assertRaises(v06_ml.V06DesireMainlineError) as ctx_food:
                v06_ml.ignite_desire_mainline(root, custom_long_aspiration=bad_food, now_iso=t0)
            self.assertEqual(ctx_food.exception.reason_code, "PLANT_BASED_DIETARY_REQUIRED")

        # Reject forbidden pronouns/persona tokens in custom desire seed
        pronoun_seed = "想给" + _cp(0x5979) + "折一只纸船"
        persona_seed = _cp(0x5343, 0x4EE3) + "想画一幅窗景"
        for bad_p in (pronoun_seed, persona_seed):
            with self.assertRaises(v06_ml.V06DesireMainlineError) as ctx_p:
                v06_ml.ignite_desire_mainline(root, custom_long_aspiration=bad_p, now_iso=t0)
            self.assertEqual(ctx_p.exception.reason_code, "FORBIDDEN_PRONOUN_OR_NAME")

        # Reject overlong custom desire seed
        with self.assertRaises(v06_ml.V06DesireMainlineError) as ctx_len:
            v06_ml.ignite_desire_mainline(root, custom_long_aspiration="茶" * 130, now_iso=t0)
        self.assertEqual(ctx_len.exception.reason_code, "TEXT_TOO_LONG")

        # Valid custom 3-layer seeds (also strips accidental So emoji cleanly!)
        custom_with_so = "在阳台搭一排香草木架种迷迭香与百里香" + chr(0x2728)
        ig = v06_ml.ignite_desire_mainline(
            root,
            custom_long_aspiration=custom_with_so,
            custom_mid_itch="去杂货铺挑三只透气的红陶花盆与松树皮垫层",
            custom_micro_craving="顺路买一杯热豆乳抹茶配烤核桃司康",
            saved_reserve_jpy=3000,
            target_reserve_jpy=4500,
            operation_key="op_ig_custom_1",
            now_iso=t0,
        )
        self.assertTrue(ig["ok"])
        self.assertEqual(ig["seed_mode"], "custom")
        self.assertNotIn(chr(0x2728), ig["open_drawer"]["long_aspiration"]["text"])
        self.assertEqual(ig["open_drawer"]["mid_itch"]["decay_per_hour"], 0.005)
        self.assertEqual(ig["open_drawer"]["long_aspiration"]["decay_per_hour"], 0.0005)

        # Idempotent replay returns exact receipt without bumping revision
        ig_replay = v06_ml.ignite_desire_mainline(
            root,
            custom_long_aspiration=custom_with_so,
            custom_mid_itch="去杂货铺挑三只透气的红陶花盆与松树皮垫层",
            custom_micro_craving="顺路买一杯热豆乳抹茶配烤核桃司康",
            saved_reserve_jpy=3000,
            target_reserve_jpy=4500,
            operation_key="op_ig_custom_1",
            now_iso=t0,
        )
        self.assertTrue(ig_replay.get("idempotent_replay"))
        self.assertEqual(ig_replay["revision"], ig["revision"])

        # Verify v05_inner_spark received explicit slow decay_per_hour without altering global defaults
        spark_proj = v05_spark.project_v05_inner_spark_state(root, has_subject_capability=True, now_iso=t0)
        long_items = spark_proj["desires"]["layers"]["long_aspiration"]
        mid_items = spark_proj["desires"]["layers"]["mid_itch"]
        self.assertEqual(len(long_items), 1)
        self.assertEqual(long_items[0]["decay_per_hour"], 0.0005)
        self.assertEqual(len(mid_items), 1)
        self.assertEqual(mid_items[0]["decay_per_hour"], 0.005)

        # After +24 hours, slow-decay mainline desires remain active (unlike casual 0.06/h mid_itch!)
        tick_24h = v05_spark.tick_desire_lifecycle(root, now_iso="2026-11-28T09:00:00+08:00")
        self.assertEqual(tick_24h["active_counts"]["long_aspiration"], 1)
        self.assertEqual(tick_24h["active_counts"]["mid_itch"], 1)

        # Seed live body hunger + prolonged indoor stay + unfinished v04 project + social silence:
        # comfort desires (appetite_craving, craft_ambition, restlessness_outing, social_longing) STILL emerge!
        world_home = root / "one-day" / "world-home"
        body_dir = world_home / "data" / "body"
        body_dir.mkdir(parents=True, exist_ok=True)
        _write_json(root / "phone" / "instance.json", {"world_home": str(world_home), "subject": "resident"})
        prof = bln.build_profile(hunger=0.80, thirst=0.20, toilet=0.0)
        ln_state = bln.initial_state(prof)
        ln_state["last_live_at"] = "2026-11-28T14:00:00+08:00"
        rt = br.initial_runtime(at="2026-11-28T14:00:00+08:00", lived_needs=ln_state)
        br.BodyStore(body_dir).save_runtime(rt)

        nb = v04_nb.default_state()
        nb["environment"]["weather"] = "clear"
        nb["journey"]["current_place_id"] = "home"
        nb["journey"]["state"] = "at_place"
        nb["journey"]["arrived_at"] = "2026-11-28T08:00:00+08:00"
        _write_json(root / "world" / "v04_neighborhood_state.json", nb)
        _write_json(
            root / "phone" / "v04_elastic_play.json",
            {
                "personal_projects": [
                    {
                        "project_id": "proj_sketch_01",
                        "status": "active",
                        "purpose_cn": "檐角水滴速写",
                        "entries": [{"p": 1}, {"p": 2}],
                    }
                ]
            },
        )
        _write_json(
            root / "phone" / "autonomy_rhythm.json",
            {"last_partner_message_at": "2026-11-27T10:00:00+08:00"},
        )

        em = v05_spark.emerge_autonomous_desires(root, now_iso="2026-11-28T14:00:00+08:00")
        self.assertTrue(em["changed"])
        emerged_cats = {d["category"] for d in em["emerged"]}
        self.assertIn("appetite_craving", emerged_cats)
        self.assertTrue(
            emerged_cats & {"craft_ambition", "restlessness_outing", "social_longing"}
        )
        self.assertLessEqual(em["active_counts"]["micro_craving"], 2)
        self.assertLessEqual(em["active_counts"]["mid_itch"], 2)
        self.assertEqual(em["active_counts"]["long_aspiration"], 1)

    def test_04_temptation_budget_arbitrator_slip_up_restraint_and_partner_treat(self) -> None:
        root = self._tmp_dir("w60-arb-")
        t0 = "2026-11-27T11:00:00+08:00"

        v06_ml.ignite_desire_mainline(
            root,
            theme_id="sourdough_herb_baking",
            saved_reserve_jpy=2000,
            target_reserve_jpy=3500,
            now_iso=t0,
        )

        # 1) Restraint: reserve stays 2000, grit rises, protected_reserve_total_jpy increases
        r_res = v06_ml.arbitrate_temptation_collision(
            root,
            craving_text="街角现烤栗子豆乳塔",
            temptation_cost_jpy=680,
            craving_intensity=0.70,
            resolution_mode="restraint",
            now_iso="2026-11-27T11:10:00+08:00",
        )
        self.assertEqual(r_res["outcome"], "restraint")
        self.assertEqual(r_res["saved_reserve_jpy"], 2000)
        self.assertEqual(r_res["reserve_delta_jpy"], 0)
        self.assertGreater(r_res["grit_level"], 0.62)
        self.assertEqual(r_res["frustration_debt"], 0)

        # 2) Slip-up: impulse caves in -> reserve drops by 650 -> 1350, grit dips slightly, tension rises slightly
        r_slip = v06_ml.arbitrate_temptation_collision(
            root,
            craving_text="刚出炉的焦糖核桃枫糖卷",
            temptation_cost_jpy=650,
            craving_intensity=0.92,
            resolution_mode="slip_up",
            now_iso="2026-11-27T15:00:00+08:00",
        )
        self.assertEqual(r_slip["outcome"], "slip_up")
        self.assertEqual(r_slip["saved_reserve_jpy"], 1350)
        self.assertEqual(r_slip["reserve_delta_jpy"], -650)
        self.assertLess(r_slip["grit_level"], r_res["grit_level"])
        self.assertGreater(r_slip["mood_tension"], r_res["mood_tension"])
        self.assertEqual(r_slip["frustration_debt"], 0)

        # 3) Partner sponsors supply via view -> auto-resolves next collision as partner_treat with 0 reserve loss!
        c_sp, b_sp = spark_view.handle_v05_inner_spark_action(
            root,
            {
                "action": "intervene_desire_arc",
                "mode": "sponsor_supply",
                "supply_item_cn": "热桂花乌龙与烤红薯",
                "sponsor_amount_jpy": 700,
                "note_cn": "路过顺手捎了一份下午茶",
            },
            has_subject_capability=False,
            now_iso="2026-11-27T16:00:00+08:00",
        )
        self.assertEqual(c_sp, 200)
        self.assertEqual(b_sp["action_receipt"]["sponsor_credit_jpy"], 700)

        c_tr, b_tr = spark_view.handle_v05_inner_spark_action(
            root,
            {
                "action": "arbitrate_temptation_collision",
                "craving_text": "热桂花乌龙配烤红薯",
                "temptation_cost_jpy": 600,
            },
            has_subject_capability=True,
            now_iso="2026-11-27T16:15:00+08:00",
        )
        self.assertEqual(c_tr, 200)
        rcpt_tr = b_tr["action_receipt"]
        self.assertEqual(rcpt_tr["outcome"], "partner_treat")
        self.assertEqual(rcpt_tr["saved_reserve_jpy"], 1350)
        self.assertEqual(rcpt_tr["reserve_delta_jpy"], 0)
        self.assertLess(rcpt_tr["mood_tension"], r_slip["mood_tension"])

        ledger = b_tr["desire_mainline"]["temptation_ledger"]
        self.assertEqual(ledger["restraint_count"], 1)
        self.assertEqual(ledger["slip_up_count"], 1)
        self.assertEqual(ledger["partner_treat_count"], 1)
        self.assertEqual(len(ledger["history"]), 3)

    def test_05_five_act_spine_rbac_privacy_and_forget_barrier(self) -> None:
        root = self._tmp_dir("w60-five-acts-")
        t0 = "2026-11-27T09:00:00+08:00"

        # Anti-puppeteer RBAC: partner cannot ignite, advance, or arbitrate TA's desire mainline (403)
        for forbidden_act in (
            {"action": "ignite_desire_mainline"},
            {"action": "advance_desire_arc_step"},
            {"action": "arbitrate_temptation_collision"},
        ):
            code_deny, body_deny = spark_view.handle_v05_inner_spark_action(
                root,
                forbidden_act,
                has_subject_capability=False,
                now_iso=t0,
            )
            self.assertEqual(code_deny, 403)
            self.assertEqual(body_deny["reason_code"], "FORBIDDEN_ACTOR_SIDE")

        # Act 1: Ignite mainline with private inner monologue
        c1, b1 = spark_view.handle_v05_inner_spark_action(
            root,
            {
                "action": "ignite_desire_mainline",
                "theme_id": "botanical_sketchbook",
                "private_monologue_cn": "SECRET_MONOLOGUE_ACT1_8821",
                "monologue_shared": False,
            },
            has_subject_capability=True,
            now_iso=t0,
        )
        self.assertEqual(c1, 200)
        self.assertEqual(b1["desire_mainline"]["current_season"]["current_act"], "act_1_spark_and_temptation")

        # Partner read MUST NOT leak private_inner_monologue_cn (and is 100% zero-write)
        snap_act1 = _snapshot_tree(root)
        _, p_act1 = spark_view.read_v05_inner_spark_view(root, has_subject_capability=False, now_iso=t0)
        self.assertEqual(_snapshot_tree(root), snap_act1)
        self.assertNotIn("SECRET_MONOLOGUE_ACT1_8821", json.dumps(p_act1, ensure_ascii=False))

        # Resolve first temptation collision in Act 1, then advance -> Act 2 (keeper obsession & rivalry)
        spark_view.handle_v05_inner_spark_action(
            root,
            {"action": "arbitrate_temptation_collision", "resolution_mode": "restraint"},
            has_subject_capability=True,
            now_iso="2026-11-27T10:00:00+08:00",
        )
        _, b_act2 = spark_view.handle_v05_inner_spark_action(
            root,
            {"action": "advance_desire_arc_step", "step_note_cn": "带着草稿本去旧书铺请教锁线"},
            has_subject_capability=True,
            now_iso="2026-11-27T11:00:00+08:00",
        )
        self.assertEqual(b_act2["action_receipt"]["current_act"], "act_2_keeper_obsession_and_rivalry")

        # Act 2 multi-step keeper progress (2 steps -> Act 3 bottleneck)
        _, b_act2_s1 = spark_view.handle_v05_inner_spark_action(
            root,
            {
                "action": "advance_desire_arc_step",
                "rivalry_stance": "craft_challenge",
                "step_note_cn": "和旧书铺周叔比试棉纸折页对齐精度",
            },
            has_subject_capability=True,
            now_iso="2026-11-27T13:00:00+08:00",
        )
        self.assertEqual(b_act2_s1["action_receipt"]["current_act"], "act_2_keeper_obsession_and_rivalry")
        self.assertEqual(b_act2_s1["action_receipt"]["keeper_progress_steps"], 1)

        _, b_act3_enter = spark_view.handle_v05_inner_spark_action(
            root,
            {"action": "advance_desire_arc_step", "step_note_cn": "周叔点破了书脊留边太窄的问题"},
            has_subject_capability=True,
            now_iso="2026-11-27T15:00:00+08:00",
        )
        self.assertEqual(b_act3_enter["action_receipt"]["current_act"], "act_3_bottleneck_and_crumpled_drafts")
        self.assertEqual(b_act3_enter["action_receipt"]["crumpled_draft_count"], 0)
        self.assertFalse(b_act3_enter["action_receipt"]["grounded"])
        self.assertEqual(b_act3_enter["action_receipt"]["progression_mode"], "story_template")

        # Act 3: crumpled drafts accumulate -> partner gently respects space -> breakthrough -> Act 4!
        _, b_act3_stuck = spark_view.handle_v05_inner_spark_action(
            root,
            {"action": "advance_desire_arc_step", "crumpled_sheets_added": 3},
            has_subject_capability=True,
            now_iso="2026-11-27T17:00:00+08:00",
        )
        self.assertEqual(b_act3_stuck["action_receipt"]["current_act"], "act_3_bottleneck_and_crumpled_drafts")
        self.assertEqual(b_act3_stuck["action_receipt"]["recovery_stage"], "breathing_space")
        self.assertEqual(b_act3_stuck["action_receipt"]["crumpled_draft_count"], 3)
        self.assertTrue(b_act3_stuck["action_receipt"]["grounded"])

        c_intv, b_intv = spark_view.handle_v05_inner_spark_action(
            root,
            {"action": "intervene_desire_arc", "mode": "respect_space", "note_cn": "泡好热茶放在门边，不打扰专心改稿"},
            has_subject_capability=False,
            now_iso="2026-11-27T17:30:00+08:00",
        )
        self.assertEqual(c_intv, 200)
        self.assertEqual(b_intv["action_receipt"]["act_unchanged"], "act_3_bottleneck_and_crumpled_drafts")

        _, b_act4_enter = spark_view.handle_v05_inner_spark_action(
            root,
            {"action": "advance_desire_arc_step", "recovery_action": "breakthrough"},
            has_subject_capability=True,
            now_iso="2026-11-27T19:00:00+08:00",
        )
        self.assertEqual(b_act4_enter["action_receipt"]["current_act"], "act_4_secret_exploration_and_territory")
        self.assertEqual(b_act4_enter["action_receipt"]["recovery_stage"], "breakthrough")
        self.assertTrue(b_act4_enter["action_receipt"]["grounded"])
        self.assertEqual(b_act4_enter["action_receipt"]["territory_mode"], "private_nook")

        # Act 4 Territory Negotiation & Privacy:
        # 1) private_nook -> partner sees NEITHER private_corner_secret_cn NOR invited_peek_note_cn
        _, b_priv_upd = spark_view.handle_v05_inner_spark_action(
            root,
            {
                "action": "advance_desire_arc_step",
                "territory_mode": "invited_peek",
                "private_corner_secret_cn": "CANARY_SECRET_NOOK_BOX_7744",
                "invited_peek_note_cn": "CANARY_INVITED_PEEK_LEAF_7745",
                "shared_territory_note_cn": "CANARY_SHARED_OPEN_DESK_7746",
                "private_monologue_cn": "CANARY_ACT4_INNER_THOUGHT_7747",
                "monologue_shared": False,
            },
            has_subject_capability=True,
            now_iso="2026-11-27T20:00:00+08:00",
        )
        self.assertEqual(b_priv_upd["action_receipt"]["current_act"], "act_4_secret_exploration_and_territory")

        # Under invited_peek: partner sees invited_peek_note_cn, NEVER private_corner_secret_cn or inner monologue!
        _, p_peek = spark_view.read_v05_inner_spark_view(
            root, has_subject_capability=False, now_iso="2026-11-27T20:05:00+08:00"
        )
        p_peek_blob = json.dumps(p_peek, ensure_ascii=False)
        self.assertIn("CANARY_INVITED_PEEK_LEAF_7745", p_peek_blob)
        self.assertNotIn("CANARY_SECRET_NOOK_BOX_7744", p_peek_blob)
        self.assertNotIn("CANARY_ACT4_INNER_THOUGHT_7747", p_peek_blob)

        # Subject view sees all own fields
        _, s_peek = spark_view.read_v05_inner_spark_view(
            root, has_subject_capability=True, now_iso="2026-11-27T20:05:00+08:00"
        )
        s_peek_blob = json.dumps(s_peek, ensure_ascii=False)
        self.assertIn("CANARY_SECRET_NOOK_BOX_7744", s_peek_blob)
        self.assertIn("CANARY_ACT4_INNER_THOUGHT_7747", s_peek_blob)

        # Advance Act 4 -> Act 5 with shared_open territory (still keeping inner monologue private!)
        _, b_act5_enter = spark_view.handle_v05_inner_spark_action(
            root,
            {"action": "advance_desire_arc_step", "territory_mode": "shared_open"},
            has_subject_capability=True,
            now_iso="2026-11-27T21:00:00+08:00",
        )
        self.assertEqual(b_act5_enter["action_receipt"]["current_act"], "act_5_culmination_and_new_season")
        self.assertFalse(b_act5_enter["action_receipt"]["eleventh_hour_twist_resolved"])

        _, p_open = spark_view.read_v05_inner_spark_view(
            root, has_subject_capability=False, now_iso="2026-11-27T21:05:00+08:00"
        )
        p_open_blob = json.dumps(p_open, ensure_ascii=False)
        self.assertIn("CANARY_SHARED_OPEN_DESK_7746", p_open_blob)
        self.assertNotIn("CANARY_ACT4_INNER_THOUGHT_7747", p_open_blob)

        # Unified Forget Barrier redacts forgotten territory_id across BOTH partner & subject views (0 writes!)
        terr_id = s_peek["desire_mainline"]["territory"]["territory_id"]
        st_fg, _ = rlf.execute_explicit_forget(
            root, source_ids=[terr_id], operation_id="op_fg_w60_terr", now_iso="2026-11-27T21:10:00+08:00"
        )
        self.assertEqual(st_fg, 200)
        snap_fg = _snapshot_tree(root)
        _, p_after_fg = spark_view.read_v05_inner_spark_view(
            root, has_subject_capability=False, now_iso="2026-11-27T21:11:00+08:00"
        )
        _, s_after_fg = spark_view.read_v05_inner_spark_view(
            root, has_subject_capability=True, now_iso="2026-11-27T21:11:00+08:00"
        )
        self.assertEqual(_snapshot_tree(root), snap_fg)
        for fg_blob in (json.dumps(p_after_fg, ensure_ascii=False), json.dumps(s_after_fg, ensure_ascii=False)):
            self.assertNotIn("CANARY_SECRET_NOOK_BOX_7744", fg_blob)
            self.assertNotIn("CANARY_INVITED_PEEK_LEAF_7745", fg_blob)
            self.assertNotIn("CANARY_SHARED_OPEN_DESK_7746", fg_blob)

        # Act 5 Beat 1: Resolve eleventh_hour_twist
        _, b_twist = spark_view.handle_v05_inner_spark_action(
            root,
            {
                "action": "advance_desire_arc_step",
                "twist_resolution": "用重书夹住吸潮衬纸压了一整晚，封皮彻底平整",
            },
            has_subject_capability=True,
            now_iso="2026-11-28T08:00:00+08:00",
        )
        self.assertTrue(b_twist["action_receipt"]["eleventh_hour_twist_resolved"])
        self.assertFalse(b_twist["action_receipt"]["season_completed"])

        # Act 5 Beat 2: Culmination milestone -> heirloom seed!
        _, b_culm = spark_view.handle_v05_inner_spark_action(
            root,
            {
                "action": "advance_desire_arc_step",
                "heirloom_title_cn": "第一季手作草木标本册纪念本",
            },
            has_subject_capability=True,
            now_iso="2026-11-28T10:00:00+08:00",
        )
        rcpt_culm = b_culm["action_receipt"]
        self.assertTrue(rcpt_culm["season_completed"])
        self.assertEqual(rcpt_culm["culmination_milestone"]["milestone_kind"], "act_5_culmination")
        self.assertEqual(rcpt_culm["heirloom_seed"]["title_cn"], "第一季手作草木标本册纪念本")

    def test_06_repeatable_post_act5_ambition_seasons_non_repeating_and_carried_echoes(self) -> None:
        root = self._tmp_dir("w60-seasons-")
        seen_themes: list[str] = []

        for expected_idx in (1, 2, 3, 4):
            day_prefix = f"2026-11-{20 + expected_idx:02d}"
            if expected_idx == 1:
                ig = v06_ml.ignite_desire_mainline(
                    root,
                    theme_id="botanical_sketchbook",
                    now_iso=f"{day_prefix}T09:00:00+08:00",
                )
            elif expected_idx == 2:
                # Pass already-used theme_id="botanical_sketchbook" -> engine rotates to non-repeating theme!
                ig = v06_ml.start_next_ambition_season(
                    root,
                    theme_id="botanical_sketchbook",
                    now_iso=f"{day_prefix}T09:00:00+08:00",
                )
                self.assertTrue(ig["theme_rotated_non_repeating"])
            else:
                ig = v06_ml.start_next_ambition_season(
                    root,
                    now_iso=f"{day_prefix}T09:00:00+08:00",
                )

            self.assertEqual(ig["season_index"], expected_idx)
            self.assertNotIn(ig["preset_base_theme_id"], seen_themes)
            seen_themes.append(ig["preset_base_theme_id"])
            if expected_idx > 1:
                self.assertGreaterEqual(ig["carried_echoes_count"], 2 * (expected_idx - 1))

            # Drive Season expected_idx cleanly through all 5 acts to culmination
            v06_ml.arbitrate_temptation_collision(
                root, resolution_mode="restraint", now_iso=f"{day_prefix}T10:00:00+08:00"
            )
            v06_ml.advance_desire_arc_step(root, now_iso=f"{day_prefix}T11:00:00+08:00")  # -> Act 2
            v06_ml.advance_desire_arc_step(root, now_iso=f"{day_prefix}T12:00:00+08:00")  # Act 2 step 1
            v06_ml.advance_desire_arc_step(root, now_iso=f"{day_prefix}T13:00:00+08:00")  # -> Act 3
            v06_ml.advance_desire_arc_step(root, now_iso=f"{day_prefix}T14:00:00+08:00")  # Act 3 breathing_space
            v06_ml.advance_desire_arc_step(root, now_iso=f"{day_prefix}T15:00:00+08:00")  # -> Act 4
            v06_ml.advance_desire_arc_step(root, now_iso=f"{day_prefix}T16:00:00+08:00")  # Act 4 step 1
            v06_ml.advance_desire_arc_step(root, now_iso=f"{day_prefix}T17:00:00+08:00")  # -> Act 5
            v06_ml.advance_desire_arc_step(root, now_iso=f"{day_prefix}T18:00:00+08:00")  # Act 5 twist resolved
            culm = v06_ml.advance_desire_arc_step(root, now_iso=f"{day_prefix}T19:00:00+08:00")  # Act 5 culmination
            self.assertTrue(culm["season_completed"])
            self.assertIsNotNone(culm["heirloom_seed"])

        self.assertEqual(len(set(seen_themes)), 4)
        proj_final = v06_ml.project_desire_mainline_zero_write(root, has_subject_capability=True)
        self.assertEqual(proj_final["season_index"], 4)
        self.assertEqual(len(proj_final["completed_seasons"]), 4)
        self.assertEqual(len(proj_final["heirloom_seeds"]), 4)
        self.assertGreaterEqual(len(proj_final["carried_echoes"]), 8)

    def test_07_strict_hygiene_bom_lf_so_plant_based_and_neutral_pronouns(self) -> None:
        owned_files = (
            REPO_ROOT / "components" / "life" / "scripts" / "v06_desire_mainline_engine.py",
            REPO_ROOT / "components" / "life" / "scripts" / "v05_dreams_desires_foreshadow.py",
            REPO_ROOT / "components" / "phone" / "v05_dreams_desires_view.py",
            REPO_ROOT / "tests" / "test_w60_desire_mainline_five_acts_and_arbitrator.py",
        )
        forbidden_pronouns = (
            _cp(0x5979),
            _cp(0x4ED6),
            _cp(0x5343, 0x4EE3),
            _cp(0x5176, 0x4ED6),
            _cp(0x4ED6, 0x4EEC),
        )
        forbidden_meat_seafood = (
            _cp(0x8089),
            _cp(0x9C7C),
            _cp(0x867E),
            _cp(0x87F9),
            _cp(0x9E21),
            _cp(0x9E2D),
            _cp(0x725B, 0x6392),
            _cp(0x57F9, 0x6839),
            _cp(0x706B, 0x817F),
            _cp(0x9999, 0x80A0),
            _cp(0x6D77, 0x9C9C),
            _cp(0x86E4),
            _cp(0x86B5),
            _cp(0x9C8D),
            _cp(0x9CD7),
            _cp(0x9C91),
            _cp(0x91D1, 0x67AA),
            _cp(0x9C7F),
            _cp(0x8C5A),
            _cp(0x7F8A),
            _cp(0x6392, 0x9AA8),
        )

        for fpath in owned_files:
            raw = fpath.read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), f"BOM found in {fpath.name}")
            self.assertNotIn(b"\r", raw, f"CR/CRLF found in {fpath.name}")
            text = raw.decode("utf-8")
            so_chars = [ch for ch in text if unicodedata.category(ch) == "So"]
            self.assertEqual(so_chars, [], f"unicode.So chars in {fpath.name}: {so_chars[:5]}")
            for tok in forbidden_pronouns:
                self.assertNotIn(tok, text, f"Forbidden pronoun/name token {tok!r} found in {fpath.name}")
            for tok in forbidden_meat_seafood:
                self.assertNotIn(tok, text, f"Non-plant food token {tok!r} found in {fpath.name}")

    def test_08_wave63_forget_barrier_write_gates_read_redaction_and_receipt_masking(self) -> None:
        # Verify v02 scalar barrier keys include keeper/witness/heirloom IDs
        for key in ("keeper_id", "keeper_regular_id", "keeper_witness_id", "witness_id", "heirloom_id"):
            self.assertIn(key, rlf._ENTITY_BARRIER_SCALAR_KEYS)

        # 1) Corrupt RLF fail_closed=True -> ALL 6 write functions return 409 CORRUPT_GOVERNANCE_AUTHORITY_BLOCKED
        # BEFORE acquiring lock or creating life/ or .lock files!
        root_fc = self._tmp_dir("w63-fc-")
        rlf_path = root_fc.joinpath(*rlf.STATE_REL_PATH)
        rlf_path.parent.mkdir(parents=True, exist_ok=True)
        rlf_path.write_text("{corrupt_governance_ledger", encoding="utf-8")
        snap_fc = _snapshot_tree(root_fc)
        t0 = "2026-11-28T10:00:00+08:00"

        for fn, kwargs in (
            (v06_ml.ignite_desire_mainline, {"theme_id": "botanical_sketchbook", "now_iso": t0}),
            (v06_ml.start_next_ambition_season, {"now_iso": t0}),
            (v06_ml.arbitrate_temptation_collision, {"resolution_mode": "restraint", "now_iso": t0}),
            (v06_ml.advance_desire_arc_step, {"now_iso": t0}),
            (v06_ml.intervene_desire_arc, {"mode": "encourage", "now_iso": t0, "actor_side": "partner"}),
            (v06_ml.upsert_open_drawer_desire, {"layer": "mid_itch", "text": "整理书签", "now_iso": t0}),
        ):
            with self.assertRaises(v06_ml.V06DesireMainlineError) as ctx:
                fn(root_fc, **kwargs)
            self.assertEqual(ctx.exception.status_code, 409, fn.__name__)
            self.assertEqual(ctx.exception.reason_code, "CORRUPT_GOVERNANCE_AUTHORITY_BLOCKED", fn.__name__)
        self.assertEqual(_snapshot_tree(root_fc), snap_fc)
        self.assertFalse((root_fc / "life").exists())

        # 2) Active Forget Barrier tombstones: forgotten season_id / keeper_id / desire_id blocked on writes (409)
        # AND comprehensively filtered on reads (keeper_link, open_drawer, traces, monologues, desires, theme_history)
        root_fg = self._tmp_dir("w63-fg-")
        ig = v06_ml.ignite_desire_mainline(
            root_fg,
            theme_id="botanical_sketchbook",
            keeper_id="uncle_zhou",
            now_iso=t0,
        )
        season_id = ig["season_id"]
        v06_ml.arbitrate_temptation_collision(root_fg, resolution_mode="restraint", now_iso="2026-11-28T10:05:00+08:00")
        v06_ml.advance_desire_arc_step(
            root_fg,
            step_note_cn="带着压花样品去拜访旧书铺周叔切磋锁线",
            now_iso="2026-11-28T10:10:00+08:00",
        )

        # Forget uncle_zhou -> inner_spark_view (subject & partner) must leak NEITHER uncle_zhou NOR 旧书铺周叔!
        st_k, _ = rlf.execute_explicit_forget(
            root_fg, source_ids=["uncle_zhou"], operation_id="op_w63_fg_zhou", now_iso="2026-11-28T10:15:00+08:00"
        )
        self.assertEqual(st_k, 200)
        snap_after_k = _snapshot_tree(root_fg)
        for cap in (False, True):
            c_v, b_v = spark_view.read_v05_inner_spark_view(
                root_fg, has_subject_capability=cap, now_iso="2026-11-28T10:16:00+08:00"
            )
            self.assertEqual(c_v, 200)
            blob = json.dumps(b_v, ensure_ascii=False)
            self.assertNotIn("uncle_zhou", blob)
            self.assertNotIn("旧书铺周叔", blob)
        self.assertEqual(_snapshot_tree(root_fg), snap_after_k)

        # Explicit write targeting forgotten keeper_id rejected with 409 FORGET_BARRIER_BLOCKED
        with self.assertRaises(v06_ml.V06DesireMainlineError) as ctx_k_write:
            v06_ml.advance_desire_arc_step(root_fg, keeper_id="uncle_zhou", now_iso="2026-11-28T10:17:00+08:00")
        self.assertEqual(ctx_k_write.exception.status_code, 409)
        self.assertEqual(ctx_k_write.exception.reason_code, "FORGET_BARRIER_BLOCKED")

        # Forget season_id -> partner intervene & subject writes return 409 FORGET_BARRIER_BLOCKED
        st_s, _ = rlf.execute_explicit_forget(
            root_fg, source_ids=[season_id], operation_id="op_w63_fg_season", now_iso="2026-11-28T10:20:00+08:00"
        )
        self.assertEqual(st_s, 200)
        c_intv, b_intv = spark_view.handle_v05_inner_spark_action(
            root_fg,
            {"action": "intervene_desire_arc", "mode": "encourage", "note_cn": "慢慢来"},
            has_subject_capability=False,
            now_iso="2026-11-28T10:21:00+08:00",
        )
        self.assertEqual(c_intv, 409)
        self.assertEqual(b_intv["reason_code"], "FORGET_BARRIER_BLOCKED")
        with self.assertRaises(v06_ml.V06DesireMainlineError) as ctx_up:
            v06_ml.upsert_open_drawer_desire(root_fg, layer="mid_itch", text="试纸", now_iso="2026-11-28T10:21:00+08:00")
        self.assertEqual(ctx_up.exception.reason_code, "FORGET_BARRIER_BLOCKED")

        # Forget theme_id -> theme_history & current_season redacted
        root_th = self._tmp_dir("w63-fg-theme-")
        v06_ml.ignite_desire_mainline(root_th, theme_id="botanical_sketchbook", now_iso=t0)
        rlf.execute_explicit_forget(
            root_th, source_ids=["botanical_sketchbook"], operation_id="op_w63_fg_th", now_iso="2026-11-28T10:05:00+08:00"
        )
        proj_th = v06_ml.project_desire_mainline_zero_write(root_th, has_subject_capability=True, now_iso="2026-11-28T10:06:00+08:00")
        self.assertNotIn("botanical_sketchbook", json.dumps(proj_th, ensure_ascii=False))
        self.assertFalse(proj_th["active"])

        # action_receipt sanitization masks private_monologue_cn & unshared internals for partner responses
        masked_rcpt = spark_view._sanitize_action_receipt(
            {
                "ok": True,
                "action": "intervene_desire_arc",
                "private_monologue_cn": "PRIVATE_MONO_SECRET_999",
                "monologue_shared": False,
                "territory_mode": "private_nook",
                "secret_spot_id": "hidden_cedar_888",
            },
            {"fail_closed": False, "barrier_active": False},
            has_subject_capability=False,
            projected={"desire_mainline": {"active": True, "current_season": {"season_id": "s1"}}},
        )
        self.assertIsNone(masked_rcpt["private_monologue_cn"])
        self.assertIsNone(masked_rcpt["secret_spot_id"])

    def test_09_wave63_post_culmination_ghost_state_idempotency_and_upsert_op_key(self) -> None:
        root = self._tmp_dir("w63-culm-")
        v06_ml.ignite_desire_mainline(root, theme_id="botanical_sketchbook", now_iso="2026-11-20T09:00:00+08:00")

        # upsert_open_drawer_desire operation_key idempotency + conflict detection
        u1 = v06_ml.upsert_open_drawer_desire(
            root,
            layer="micro_craving",
            text="想喝一杯温热桂花焙茶配海盐苏打饼",
            operation_key="op_upsert_1",
            now_iso="2026-11-20T09:10:00+08:00",
        )
        u1_replay = v06_ml.upsert_open_drawer_desire(
            root,
            layer="micro_craving",
            text="想喝一杯温热桂花焙茶配海盐苏打饼",
            operation_key="op_upsert_1",
            now_iso="2026-11-20T09:11:00+08:00",
        )
        self.assertTrue(u1_replay.get("idempotent_replay"))
        self.assertEqual(u1_replay["revision"], u1["revision"])
        with self.assertRaises(v06_ml.V06DesireMainlineError) as ctx_uconf:
            v06_ml.upsert_open_drawer_desire(
                root,
                layer="micro_craving",
                text="想吃一碟烤栗子配玄米茶",
                operation_key="op_upsert_1",
                now_iso="2026-11-20T09:12:00+08:00",
            )
        self.assertEqual(ctx_uconf.exception.status_code, 409)
        self.assertEqual(ctx_uconf.exception.reason_code, "OPERATION_KEY_CONFLICT")

        # Drive Season 1 to Act 5 culmination with start_next_season=False & operation_key="op_culm_s1"
        v06_ml.arbitrate_temptation_collision(root, resolution_mode="restraint", now_iso="2026-11-20T10:00:00+08:00")
        for idx in range(8):
            v06_ml.advance_desire_arc_step(root, now_iso=f"2026-11-20T{11 + idx:02d}:00:00+08:00")

        culm = v06_ml.advance_desire_arc_step(
            root,
            heirloom_title_cn="第一季手作草木纪念册",
            share_heirloom=True,
            start_next_season=False,
            operation_key="op_culm_s1",
            now_iso="2026-11-20T20:00:00+08:00",
        )
        self.assertTrue(culm["season_completed"])

        # Ghost state fixed: state["active"] is False, status=="culminated", echoes/heirlooms preserved!
        raw_st, exists, _ = v06_ml.read_desire_mainline_state_zero_write(root)
        self.assertTrue(exists)
        self.assertFalse(raw_st["active"])
        self.assertEqual(raw_st["status"], "culminated")
        proj_culm = v06_ml.project_desire_mainline_zero_write(root, has_subject_capability=False)
        self.assertFalse(proj_culm["active"])
        self.assertEqual(proj_culm["status"], "culminated")
        self.assertEqual(len(proj_culm["heirloom_seeds"]), 1)
        self.assertEqual(len(proj_culm["completed_seasons"]), 1)
        self.assertGreaterEqual(len(proj_culm["carried_echoes"]), 2)

        # Retrying Act-5 culmination with the SAME operation_key replays cleanly (not 409 conflict!)
        culm_replay = v06_ml.advance_desire_arc_step(
            root,
            heirloom_title_cn="第一季手作草木纪念册",
            share_heirloom=True,
            start_next_season=False,
            operation_key="op_culm_s1",
            now_iso="2026-11-20T20:01:00+08:00",
        )
        self.assertTrue(culm_replay.get("idempotent_replay"))
        self.assertTrue(culm_replay["season_completed"])
        self.assertEqual(culm_replay["season_index"], 1)

        # Non-retry advance_desire_arc_step(start_next_season=False) raises 409 SEASON_ALREADY_CULMINATED
        with self.assertRaises(v06_ml.V06DesireMainlineError) as ctx_culm:
            v06_ml.advance_desire_arc_step(root, start_next_season=False, now_iso="2026-11-20T20:02:00+08:00")
        self.assertEqual(ctx_culm.exception.status_code, 409)
        self.assertEqual(ctx_culm.exception.reason_code, "SEASON_ALREADY_CULMINATED")

        # Starting Season 2 via start_next_season=True works and culminates cleanly into Season 3 on culmination!
        s2_start = v06_ml.advance_desire_arc_step(
            root, start_next_season=True, operation_key="op_start_s2", now_iso="2026-11-21T09:00:00+08:00"
        )
        self.assertEqual(s2_start["season_index"], 2)
        s2_start_replay = v06_ml.advance_desire_arc_step(
            root, start_next_season=True, operation_key="op_start_s2", now_iso="2026-11-21T09:01:00+08:00"
        )
        self.assertTrue(s2_start_replay.get("idempotent_replay"))
        self.assertEqual(s2_start_replay["season_index"], 2)

        v06_ml.arbitrate_temptation_collision(root, resolution_mode="restraint", now_iso="2026-11-21T10:00:00+08:00")
        for idx in range(8):
            v06_ml.advance_desire_arc_step(root, now_iso=f"2026-11-21T{11 + idx:02d}:00:00+08:00")
        culm_roll = v06_ml.advance_desire_arc_step(
            root,
            start_next_season=True,
            operation_key="op_culm_roll_s3",
            now_iso="2026-11-21T20:00:00+08:00",
        )
        self.assertTrue(culm_roll["season_completed"])
        self.assertIn("next_season_started", culm_roll)
        self.assertEqual(culm_roll["next_season_started"]["season_index"], 3)
        culm_roll_replay = v06_ml.advance_desire_arc_step(
            root,
            start_next_season=True,
            operation_key="op_culm_roll_s3",
            now_iso="2026-11-21T20:01:00+08:00",
        )
        self.assertTrue(culm_roll_replay.get("idempotent_replay"))
        self.assertEqual(culm_roll_replay["next_season_started"]["season_index"], 3)

    def test_10_wave63_unique_per_act_desire_ids_mid_season_cleanup_and_active_lookup(self) -> None:
        root = self._tmp_dir("w63-desire-ids-")
        v06_ml.ignite_desire_mainline(root, theme_id="botanical_sketchbook", now_iso="2026-11-22T09:00:00+08:00")
        v06_ml.arbitrate_temptation_collision(root, resolution_mode="restraint", now_iso="2026-11-22T09:30:00+08:00")

        # Advance through Act 2 -> Act 3 -> Act 4 and confirm ZERO duplicate desire_ids in v05_inner_spark.json
        for h in range(10, 16):
            v06_ml.advance_desire_arc_step(root, now_iso=f"2026-11-22T{h:02d}:00:00+08:00")
        spark_doc = json.loads((root / "life" / "v05_inner_spark.json").read_text(encoding="utf-8"))
        all_ids = [d["desire_id"] for d in spark_doc["desires"]]
        self.assertEqual(len(all_ids), len(set(all_ids)), f"Duplicate desire_id rows found: {all_ids}")

        # Respond to active Act 4 mid_itch cleanly
        active_mid = next(d for d in spark_doc["desires"] if d["status"] == "active" and d["layer"] == "mid_itch")
        resp = v05_spark.respond_to_desire(
            root,
            desire_id=active_mid["desire_id"],
            partner_note="窗边桌角已经帮你空出来啦",
            now_iso="2026-11-22T16:30:00+08:00",
            actor_side="partner",
        )
        self.assertEqual(resp["status_unchanged"], "active")
        self.assertEqual(resp["desire"]["status"], "active")

        # Mid-season start_new_season=True MUST retire prior Season 1 anchors (mid_itch & long_aspiration)!
        v06_ml.ignite_desire_mainline(
            root,
            theme_id="sourdough_herb_baking",
            start_new_season=True,
            now_iso="2026-11-23T09:00:00+08:00",
        )
        spark_after_s2 = json.loads((root / "life" / "v05_inner_spark.json").read_text(encoding="utf-8"))
        active_s1 = [
            d for d in spark_after_s2["desires"]
            if d.get("status") == "active" and str(d.get("world_anchor") or "").startswith("mainline:s1:")
        ]
        self.assertEqual(active_s1, [], f"Stale s1 mainline desires remained active: {active_s1}")

    def test_11_wave63_symlinks_probes_reject_before_lock_rbac_privacy_and_sanitization(self) -> None:
        t0 = "2026-11-28T11:00:00+08:00"

        # 1) Reject-before-lock: rejected calls on empty root NEVER create life/ or .lock files!
        empty_root = self._tmp_dir("w63-empty-nolock-")
        before_empty = _snapshot_tree(empty_root)
        for fn, kw in (
            (v06_ml.intervene_desire_arc, {"mode": "encourage", "now_iso": t0, "actor_side": "partner"}),
            (v06_ml.advance_desire_arc_step, {"now_iso": t0}),
            (v06_ml.arbitrate_temptation_collision, {"resolution_mode": "restraint", "now_iso": t0}),
            (v06_ml.upsert_open_drawer_desire, {"layer": "mid_itch", "text": "整理书桌", "now_iso": t0}),
        ):
            with self.assertRaises(v06_ml.V06DesireMainlineError) as ctx_e:
                fn(empty_root, **kw)
            self.assertEqual(ctx_e.exception.status_code, 409)
        self.assertEqual(_snapshot_tree(empty_root), before_empty)
        self.assertFalse((empty_root / "life").exists())

        # 2) Symlink escape tests on v05_dreams_desires_foreshadow (life/ & .lock) and v06 read probes (world/ & phone/)
        outside = self._tmp_dir("w63-outside-")
        _write_json(
            outside / "v05_living_town.json",
            {"regulars": {"uncle_zhou": {"name_cn": "ESCAPED_KEEPER", "familiarity_tier": "close_regular", "keeper_obsession_unlocked": True}}},
        )
        _write_json(
            outside / "autonomy_rhythm.json",
            {"active_locks": [{"stance": "REFUSED_FIRM", "expires_at": "2099-01-01T00:00:00+08:00"}]},
        )
        sym_root = self._tmp_dir("w63-sym-")
        symlink_ok = True
        try:
            os.symlink(str(outside), str(sym_root / "life"))
            os.symlink(str(outside), str(sym_root / "world"))
            os.symlink(str(outside), str(sym_root / "phone"))
        except (OSError, NotImplementedError):
            symlink_ok = False
        if symlink_ok:
            with self.assertRaises(v05_spark.V05InnerSparkError) as ctx_sp_sym:
                v05_spark.record_subject_desire(sym_root, layer="micro_craving", text="想泡一壶热茶", now_iso=t0)
            self.assertEqual(ctx_sp_sym.exception.reason_code, "UNSAFE_STATE_PATH")
            self.assertFalse((outside / "v05_inner_spark.json").exists())

            # v06 probes refuse symlinked world/ & phone/
            k_probe = v06_ml._read_town_keeper_familiarity_zero_write(sym_root, "uncle_zhou")
            self.assertNotEqual(k_probe["keeper_name_cn"], "ESCAPED_KEEPER")
            self.assertFalse(k_probe["keeper_obsession_unlocked"])
            self.assertFalse(v06_ml._read_refusal_lock_active_zero_write(sym_root, v06_ml._resolve_now_dt(t0)[0]))

            # Symlinked .lock file refused on v05_dreams_desires_foreshadow
            lock_root = self._tmp_dir("w63-locksym-")
            (lock_root / "life").mkdir(parents=True, exist_ok=True)
            pwn_target = outside / "pwned_lock.txt"
            os.symlink(str(pwn_target), str(lock_root / "life" / "v05_inner_spark.json.lock"))
            with self.assertRaises(v05_spark.V05InnerSparkError) as ctx_lck:
                v05_spark.record_subject_desire(lock_root, layer="micro_craving", text="想泡一壶热茶", now_iso=t0)
            self.assertEqual(ctx_lck.exception.reason_code, "UNSAFE_STATE_PATH")
            self.assertFalse(pwn_target.exists())

        # 3) Legitimate v05_living_town keeper_obsession_unlocked honored by v06 probe & Act 2
        town_root = self._tmp_dir("w63-keeper-unlock-")
        _write_json(
            town_root / "world" / "v05_living_town.json",
            {"regulars": {"uncle_zhou": {"name_cn": "旧书铺周叔", "familiarity_tier": "close_regular", "keeper_obsession_unlocked": True}}},
        )
        k_real = v06_ml._read_town_keeper_familiarity_zero_write(town_root, "uncle_zhou")
        self.assertTrue(k_real["keeper_obsession_unlocked"])

        # 4) RBAC P1-11 & persistence consistency P2-16 on intervene_desire_arc
        v06_ml.ignite_desire_mainline(town_root, theme_id="botanical_sketchbook", now_iso=t0)
        with self.assertRaises(v06_ml.V06DesireMainlineError) as ctx_self:
            v06_ml.intervene_desire_arc(town_root, mode="sponsor_supply", sponsor_amount_jpy=600, now_iso=t0, actor_side="subject")
        self.assertEqual(ctx_self.exception.status_code, 403)
        self.assertEqual(ctx_self.exception.reason_code, "FORBIDDEN_ACTOR_SIDE")

        c_subj_intv, b_subj_intv = spark_view.handle_v05_inner_spark_action(
            town_root,
            {"action": "intervene_desire_arc", "mode": "sponsor_supply", "sponsor_amount_jpy": 600},
            has_subject_capability=True,
            now_iso=t0,
        )
        self.assertEqual(c_subj_intv, 403)
        self.assertEqual(b_subj_intv["reason_code"], "FORBIDDEN_ACTOR_SIDE")

        intv_ok = v06_ml.intervene_desire_arc(
            town_root, mode="encourage", note_cn="慢慢按自己节奏来", now_iso=t0, actor_side="partner"
        )
        persisted_ml = json.loads((town_root / "life" / "v06_desire_mainline.json").read_text(encoding="utf-8"))
        self.assertEqual(
            persisted_ml["current_season"]["partner_interventions"][-1],
            intv_ok["intervention"],
        )
        self.assertEqual(intv_ok["intervention"]["source_side"], "partner")

        # 5) P1-7 privacy redaction: secret_spot_id redacted under private_nook & unshared heirloom stays shared=False
        priv_root = self._tmp_dir("w63-priv-nook-")
        v06_ml.ignite_desire_mainline(
            priv_root,
            theme_id="botanical_sketchbook",
            secret_spot_id="secret_cedar_hollow_888",
            now_iso="2026-11-24T09:00:00+08:00",
        )
        partner_proj = v06_ml.project_desire_mainline_zero_write(priv_root, has_subject_capability=False)
        self.assertIsNone(partner_proj["territory"]["secret_spot_id"])
        self.assertNotIn("secret_cedar_hollow_888", json.dumps(partner_proj, ensure_ascii=False))

        v06_ml.arbitrate_temptation_collision(priv_root, resolution_mode="restraint", now_iso="2026-11-24T10:00:00+08:00")
        for idx in range(8):
            v06_ml.advance_desire_arc_step(priv_root, now_iso=f"2026-11-24T{11 + idx:02d}:00:00+08:00")
        culm_priv = v06_ml.advance_desire_arc_step(priv_root, now_iso="2026-11-24T20:00:00+08:00")
        self.assertFalse(culm_priv["heirloom_seed"]["shared"])
        partner_after_culm = v06_ml.project_desire_mainline_zero_write(priv_root, has_subject_capability=False)
        self.assertIsNone(partner_after_culm["current_season"]["heirloom_seed"])
        self.assertEqual(partner_after_culm["heirloom_seeds"], [])

        # 6) P1-9 EN + CN dietary filter + P2-13 record_subject_desire hygiene + P1-10 pre-commit validation
        en_bad_1 = "Homemade grilled " + bytes.fromhex("6265656620737465616b").decode("ascii")
        en_bad_2 = "Fresh " + bytes.fromhex("73616c6d6f6e20736561666f6f64").decode("ascii")
        cn_bad_1 = "烤" + _cp(0x751F, 0x869D) + "配香煎" + _cp(0x6247, 0x8D1D)
        cn_bad_2 = "慢炖" + _cp(0x725B, 0x8169) + "与" + _cp(0x9E45, 0x809D)
        for bad_item in (en_bad_1, en_bad_2, cn_bad_1, cn_bad_2):
            with self.assertRaises(v06_ml.V06DesireMainlineError) as ctx_v06:
                v06_ml.ignite_desire_mainline(empty_root, custom_long_aspiration=bad_item, now_iso=t0)
            self.assertEqual(ctx_v06.exception.reason_code, "PLANT_BASED_DIETARY_REQUIRED")
            with self.assertRaises(v05_spark.V05InnerSparkError) as ctx_v05:
                v05_spark.record_subject_desire(empty_root, layer="micro_craving", text=bad_item, now_iso=t0)
            self.assertEqual(ctx_v05.exception.reason_code, "PLANT_BASED_DIETARY_REQUIRED")

        # record_subject_desire also rejects unicode.So and forbidden pronouns
        with self.assertRaises(v05_spark.V05InnerSparkError):
            v05_spark.record_subject_desire(empty_root, layer="micro_craving", text="想喝热茶" + chr(0x1F525), now_iso=t0)
        with self.assertRaises(v05_spark.V05InnerSparkError) as ctx_pr:
            v05_spark.record_subject_desire(empty_root, layer="micro_craving", text=_cp(0x5979) + "想喝热茶", now_iso=t0)
        self.assertEqual(ctx_pr.exception.reason_code, "FORBIDDEN_PRONOUN_OR_NAME")

        # Safe plant compounds pass cleanly (cinnamon, kraft paper, oat/mushroom/eggplant)
        safe_cinnamon = "想烤一盘" + _cp(0x8089, 0x6842) + "燕麦卷配oat mushroom eggplant"
        safe_kraft = "折一只" + _cp(0x725B, 0x76AE, 0x7EB8) + "书签"
        self.assertEqual(v06_ml.sanitize_custom_desire_text(safe_cinnamon), safe_cinnamon)
        self.assertEqual(v06_ml.sanitize_custom_desire_text(safe_kraft), safe_kraft)

        # P1-10 pre-commit validation: bad desire_id / bad operation_key fail BEFORE mutating disk revision!
        pre_rev = json.loads((town_root / "life" / "v06_desire_mainline.json").read_text(encoding="utf-8"))["revision"]
        with self.assertRaises(v06_ml.V06DesireMainlineError) as ctx_opk:
            v06_ml.arbitrate_temptation_collision(
                town_root,
                resolution_mode="restraint",
                operation_key="k" * 500,
                now_iso="2026-11-28T11:10:00+08:00",
            )
        self.assertEqual(ctx_opk.exception.status_code, 400)
        with self.assertRaises(v06_ml.V06DesireMainlineError) as ctx_did:
            v06_ml.arbitrate_temptation_collision(
                town_root,
                desire_id=(_cp(0x5979, 0x732A, 0x8089) + chr(0x1F525)) * 10,
                resolution_mode="restraint",
                now_iso="2026-11-28T11:10:00+08:00",
            )
        self.assertEqual(ctx_did.exception.status_code, 400)
        post_rev = json.loads((town_root / "life" / "v06_desire_mainline.json").read_text(encoding="utf-8"))["revision"]
        self.assertEqual(post_rev, pre_rev)


if __name__ == "__main__":
    unittest.main()
