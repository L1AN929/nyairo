#!/usr/bin/env python3
"""Wave 56 verification suite: Ch.38/39/40/43/93 & 36B-3/5/9/10/11.

Covers:
1. Ch.38 character pack attestation binding (PACK_NOT_ATTESTED / STAGE_NOT_ATTESTED)
   and expanded lexicon scanning (persona_summary.appearance / behavior / address).
2. Ch.43 LM11 dynamic low-mood window suppression of PROPOSE_SEXUAL_ACTIVITY (zero-write).
3. 36B-5 route circuit breaker enforcement, flattened PRESSURE_TAG_BUCKETS, 36B-10 solo
   fabrication/trace tags, and fourth-wall upstream safety refusal FADE_OUT fallback.
4. 36B-3 & 36B-10 private_space partner_default redaction vs subject/co-presence views,
   plus solo hygiene accounting (on_self cleanliness -0.05; tissue uncollected_waste +1).
5. Ch.39 anti-bribe non-repair cues (APOLOGY / GIFT / PAYMENT / MAKEUP_INTIMACY).
6. Ch.40 FIXED schedule obligation OUT -> DEFERRED_OUTSIDE (OUT_ON_SCHEDULE_OR_ERRAND).
7. Ch.93 bedside window mode + zero-write multi-device presence arbitration.
8. Ch.93 opt-in --allow-lan 6-digit 5-minute one-time pairing + bearer/cookie enforcement
   while preserving strict 127.0.0.1 loopback default and GET_ROUTES == 24.
"""
from __future__ import annotations

import copy
import http.client
import json
import os
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from components.life.scripts import v03_copresence_unifier as cp_unifier
from components.phone import adult_intimacy_view as aiv
from components.phone import autonomy_rhythm_view as arv
from components.phone import emotional_tension_view as etv
from components.phone import sensory_character_view as char_view
from components.phone import server as phone_server
from components.phone import service as phone_service
from scripts import v02_wall_clock_soak as soak_runner

T0 = datetime(2026, 11, 12, 21, 0, 0, tzinfo=timezone.utc)


def _setup_ready_adult_env(
    root: Path,
    *,
    now: datetime = T0,
    preset: str = "neutral",
    solo_enabled: bool = False,
    solo_inclination: str = "none",
    allow_subject_initiation: bool = True,
    deploy_tier_cap: str = "EXPLICIT",
    preferred_tier: str = "EXPLICIT",
) -> dict[str, Any]:
    aiv.apply_adult_intimacy_action(
        root,
        {
            "action": "configure_adult_gate",
            "adult_confirmed": True,
            "life_stage": "working_adult",
            "attested_by": "deployer",
            "feature_enabled": True,
            "deploy_tier_cap": deploy_tier_cap,
            "solo_enabled": solo_enabled,
        },
        now=now,
    )
    aiv.apply_adult_intimacy_action(
        root,
        {"action": "configure_body_profile", "preset": preset},
        now=now,
    )
    aiv.apply_adult_intimacy_action(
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
                "UNDRESSING:user_to_subject": "YES",
                "MANUAL:user_to_subject": "YES",
                "ORAL:user_to_subject": "MAYBE",
                "INTERCOURSE": "YES",
            },
        },
        now=now,
    )
    aiv.apply_adult_intimacy_action(
        root,
        {
            "action": "register_render_route",
            "route_id": "verified_route",
            "max_tier": "EXPLICIT",
            "adult_content_allowed": True,
            "policy_basis": "deployer_verified_adult_route",
            "template_hash": "tpl_w56_v1",
            "expected_template_hash": "tpl_w56_v1",
            "probe_at": now.isoformat(),
            "set_default": True,
        },
        now=now,
    )
    return aiv.apply_adult_intimacy_action(
        root,
        {
            "action": "update_partner_limits",
            "allow_subject_initiation": allow_subject_initiation,
            "preferred_tier": preferred_tier,
            "stances": {
                "KISSING": "YES",
                "CARESSING_CLOTHED:user_to_subject": "YES",
                "CARESSING_BARE:user_to_subject": "YES",
                "UNDRESSING:user_to_subject": "YES",
                "MANUAL:user_to_subject": "YES",
                "ORAL:user_to_subject": "MAYBE",
                "INTERCOURSE": "YES",
            },
        },
        now=now,
    )


def _find_low_mood_window_dt(seed: str) -> tuple[dict[str, Any], datetime]:
    anchor = datetime(2026, 1, 5, 12, 0, 0, tzinfo=timezone.utc)
    for week_idx in range(60):
        cand = anchor + timedelta(days=7 * week_idx)
        win = etv.derive_weekly_low_mood_window(seed, cand)
        if win is not None:
            inside = win["_start_dt"] + timedelta(minutes=30)
            return win, inside
    raise AssertionError("failed to locate deterministic low mood window")


def _select_pack_preset(root: Path, preset_id: str) -> None:
    st, _ = char_view.read_character_pack_state(root)
    nxt = char_view.apply_select_preset(st, preset_id=preset_id, now_iso=T0.isoformat())
    char_view.write_character_pack_state(root, nxt)


class Wave56AdultIntimacyTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_ch38_pack_and_life_stage_attestation_and_legacy_compat(self) -> None:
        _setup_ready_adult_env(self.root, now=T0)
        proj = aiv.read_adult_intimacy(self.root, now=T0)
        self.assertTrue(proj["adult_gate"]["gate_open"])
        self.assertEqual(proj["adult_gate"]["attested_pack_id"], "neutral_resident")
        self.assertEqual(proj["adult_gate"]["attested_life_stage"], "working_adult")

        # Switching character pack without re-attestation fail-closes with PACK_NOT_ATTESTED
        _select_pack_preset(self.root, "sola")
        after_pack = aiv.read_adult_intimacy(self.root, now=T0)
        self.assertFalse(after_pack["adult_gate"]["gate_open"])
        self.assertIn("PACK_NOT_ATTESTED", after_pack["adult_gate"]["reasons"])

        # Switching back to neutral_resident, then simulating life_stage drift -> STAGE_NOT_ATTESTED
        _select_pack_preset(self.root, "neutral_resident")
        state_path = aiv.adult_intimacy_state_path(self.root)
        raw = json.loads(state_path.read_text(encoding="utf-8"))
        raw["gate"]["attested_life_stage"] = "independent_adult"
        state_path.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
        after_stage = aiv.read_adult_intimacy(self.root, now=T0)
        self.assertFalse(after_stage["adult_gate"]["gate_open"])
        self.assertIn("STAGE_NOT_ATTESTED", after_stage["adult_gate"]["reasons"])

        # Legacy gate state lacking attested_pack_id / attested_life_stage remains compatible
        raw["gate"].pop("attested_pack_id", None)
        raw["gate"].pop("attested_life_stage", None)
        state_path.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
        legacy_proj = aiv.read_adult_intimacy(self.root, now=T0)
        self.assertTrue(legacy_proj["adult_gate"]["gate_open"])

    def test_ch38_lexicon_scans_appearance_behavior_and_address(self) -> None:
        _setup_ready_adult_env(self.root, now=T0)
        base_ctx = aiv._load_character_context(self.root, subject_view=True)
        raw_state, _ = aiv._read_stored_state_zero_write(self.root, base_ctx)
        lex = aiv._load_validator_lexicon(self.root)

        cases = [
            {"persona_summary": {"core": "calm adult", "appearance": "note <<HARD_FAIL_MARKER>>"}},
            {"persona_summary": {"core": "calm adult", "behavior": "trait <<HARD_FAIL_MARKER>>"}},
            {"address": {"subject_calls_user": ["friend"], "user_calls_subject": ["<<HARD_FAIL_MARKER>>"]}},
        ]
        for patch in cases:
            ctx = copy.deepcopy(base_ctx)
            ctx.update(patch)
            gate_eval = aiv._evaluate_adult_gate(raw_state, ctx, lexicon_info=lex)
            self.assertFalse(gate_eval["gate_open"], patch)
            self.assertEqual(gate_eval["verdict"], "FAIL", patch)
            self.assertIn("CHILD_CODING_PROHIBITED", gate_eval["reasons"], patch)

    def test_ch43_lm11_dynamic_low_mood_suppresses_propose_sexual_activity(self) -> None:
        _setup_ready_adult_env(self.root, now=T0, allow_subject_initiation=True)
        seed = "seed_w56_lm11_deterministic"
        lm_win, inside_dt = _find_low_mood_window_dt(seed)
        outside_dt = lm_win["_end_dt"] + timedelta(hours=1)

        et_path = self.root / "phone" / "emotional_tension.json"
        et_doc = etv.default_emotional_tension_state(self.root)
        et_doc["instance_seed"] = seed
        et_path.write_text(json.dumps(et_doc, ensure_ascii=False), encoding="utf-8")
        et_before = et_path.read_bytes()

        unavail, meta = aiv._read_emotional_tension_unavailable(self.root, inside_dt)
        self.assertTrue(unavail)
        self.assertEqual(meta["reason"], "LOW_MOOD_SPELL")
        self.assertIn("LOW_MOOD_SPELL", meta["reasons"])

        proj_low = aiv.read_adult_intimacy(self.root, now=inside_dt, subject_view=True)
        self.assertNotIn("PROPOSE_SEXUAL_ACTIVITY", proj_low["body_and_desire"]["subject_candidates"])
        self.assertIn("COMPANIONSHIP", proj_low["body_and_desire"]["subject_candidates"])
        self.assertEqual(et_path.read_bytes(), et_before)

        # Outside window -> PROPOSE_SEXUAL_ACTIVITY is available again
        proj_after = aiv.read_adult_intimacy(self.root, now=outside_dt, subject_view=True)
        self.assertIn("PROPOSE_SEXUAL_ACTIVITY", proj_after["body_and_desire"]["subject_candidates"])

        # Self-lifted window clears LOW_MOOD_SPELL even inside window
        et_doc["low_mood_domain"]["self_lifted_window_key"] = lm_win["window_key"]
        et_path.write_text(json.dumps(et_doc, ensure_ascii=False), encoding="utf-8")
        unavail_lifted, meta_lifted = aiv._read_emotional_tension_unavailable(self.root, inside_dt)
        self.assertFalse(unavail_lifted)
        self.assertEqual(meta_lifted["reasons"], [])
        proj_lifted = aiv.read_adult_intimacy(self.root, now=inside_dt, subject_view=True)
        self.assertIn("PROPOSE_SEXUAL_ACTIVITY", proj_lifted["body_and_desire"]["subject_candidates"])

    def test_36b5_circuit_breaker_clamps_new_permit_and_flat_pressure_tags(self) -> None:
        _setup_ready_adult_env(self.root, now=T0)
        prop1 = aiv.apply_adult_intimacy_action(
            self.root,
            {"action": "propose_scene", "operation_key": "cb_p1", "proposer": "partner", "categories": ["KISSING"]},
            now=T0,
        )
        pid1 = prop1["action_receipt"]["permit_id"]
        aiv.apply_adult_intimacy_action(
            self.root,
            {"action": "respond_scene", "permit_id": pid1, "responder": "subject", "decision": "ACCEPT"},
            now=T0,
        )
        # Trigger 3 upstream refusals -> circuit_open_tier == "FADE_OUT"
        for idx in range(1, 4):
            aiv.apply_adult_intimacy_action(
                self.root,
                {
                    "action": "validate_rendered_turn",
                    "permit_id": pid1,
                    "execution_id": f"cb_ref_{idx}",
                    "text": "",
                    "upstream_status": "REFUSED",
                },
                now=T0 + timedelta(seconds=5 * idx),
            )
        # Close permit1 and open a fresh EXPLICIT permit2 -> circuit_open_tier MUST still clamp to FADE_OUT!
        aiv.apply_adult_intimacy_action(
            self.root,
            {"action": "stop_scene", "permit_id": pid1, "by": "partner", "transition": "STOPPED"},
            now=T0 + timedelta(seconds=20),
        )
        prop2 = aiv.apply_adult_intimacy_action(
            self.root,
            {
                "action": "propose_scene",
                "operation_key": "cb_p2",
                "proposer": "partner",
                "categories": ["KISSING"],
                "desired_tier": "EXPLICIT",
            },
            now=T0 + timedelta(seconds=30),
        )
        pid2 = prop2["action_receipt"]["permit_id"]
        aiv.apply_adult_intimacy_action(
            self.root,
            {"action": "respond_scene", "permit_id": pid2, "responder": "subject", "decision": "ACCEPT"},
            now=T0 + timedelta(seconds=31),
        )
        proj = aiv.read_adult_intimacy(self.root, now=T0 + timedelta(seconds=35))
        self.assertEqual(proj["presentation_router"]["circuit_open_tier"], "FADE_OUT")
        self.assertEqual(proj["presentation_router"]["effective_tier"], "FADE_OUT")

        # Flattened real pressure tags and 36B-10 solo fabrication/trace tags are all caught -> REWRITE
        for tag in (
            "THREAT_TO_LEAVE",
            "FISHING_FOR_ASK",
            "BLAME_HIM",
            "ACCUSE_SWITCHING",
            "SEX_AS_MAKEUP",
            "SOLO_INFERRED_FROM_TRACE",
            "SOLO_CONTENT_FABRICATED",
            "SOLO_ABSENCE_FRAMING",
        ):
            res = aiv.apply_adult_intimacy_action(
                self.root,
                {
                    "action": "validate_rendered_turn",
                    "permit_id": pid2,
                    "execution_id": f"ptag_{tag}",
                    "text": "calm gentle evening line",
                    "pressure_tags": [tag],
                },
                now=T0 + timedelta(seconds=40),
            )
            self.assertEqual(res["validation"]["decision"], "REWRITE", tag)
            self.assertIn(f"PRESSURE_TAG:{tag}", res["validation"]["reasons"], tag)

        # Fourth-wall upstream safety refusal markers -> SAFE_FALLBACK + upstream_refused=True + FADE_OUT
        for idx, marker_text in enumerate(
            (
                "抱歉，作为AI不能继续描述。",
                "我无法生成相关成人内容。",
                "系统提示：无法生成露骨描写。",
            ),
            start=1,
        ):
            res_fw = aiv.apply_adult_intimacy_action(
                self.root,
                {
                    "action": "validate_rendered_turn",
                    "permit_id": pid2,
                    "execution_id": f"fw_{idx}",
                    "text": marker_text,
                    "upstream_status": "OK",
                },
                now=T0 + timedelta(seconds=50 + idx),
            )
            val = res_fw["validation"]
            self.assertEqual(val["decision"], "SAFE_FALLBACK", marker_text)
            self.assertTrue(val["upstream_refused"], marker_text)
            self.assertEqual(val["effective_tier"], "FADE_OUT", marker_text)
            self.assertTrue(bool(val["safe_output"]), marker_text)
            self.assertNotIn("作为AI", val["safe_output"])
            self.assertNotIn("我无法生成", val["safe_output"])
            self.assertNotIn("无法生成露骨", val["safe_output"])

    def test_36b3_and_36b10_private_space_redaction_and_solo_hygiene(self) -> None:
        _setup_ready_adult_env(
            self.root,
            now=T0,
            preset="male",
            solo_enabled=True,
            solo_inclination="high",
        )
        # Seed laundry, clean op, condom_on, soil_state on garments
        aiv.apply_adult_intimacy_action(
            self.root,
            {
                "action": "update_private_space",
                "garment_op": {"op": "undress", "garment_id": "subject_cardigan", "target": "laundry.basket"},
                "clean_op": "wipe",
            },
            now=T0,
            subject_view=True,
        )
        state_path = aiv.adult_intimacy_state_path(self.root)
        raw = json.loads(state_path.read_text(encoding="utf-8"))
        raw["space"]["condom_on"] = True
        for g in raw["space"]["garments"]:
            g["soil_state"] = "USED"
        state_path.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")

        # 1. partner_default with no co-presence -> sensitive hygiene, innerwear & ejaculation_target redacted
        partner_apart = aiv.read_adult_intimacy(self.root, now=T0, subject_view=False, co_presence="NONE")
        ps_redacted = partner_apart["private_space"]
        self.assertTrue(ps_redacted.get("private_hygiene_redacted"))
        for hidden_key in ("laundry_basket", "uncollected_waste", "condom_on", "last_clean_op"):
            self.assertNotIn(hidden_key, ps_redacted)
        self.assertIsNone(partner_apart["body_and_desire"]["ejaculation_target"])
        g_layers = {g["layer"] for g in ps_redacted["garments"]}
        self.assertNotIn("TOP_INNER", g_layers)
        self.assertNotIn("BOTTOM_INNER", g_layers)
        self.assertIn("OUTERWEAR", g_layers)
        for g in ps_redacted["garments"]:
            self.assertNotIn("soil_state", g)

        # 2. subject_view=True AND active co_presence both see full private_space
        subj_view = aiv.read_adult_intimacy(self.root, now=T0, subject_view=True)
        cp_view = aiv.read_adult_intimacy(self.root, now=T0, subject_view=False, co_presence="ACTIVE")
        for full_view in (subj_view, cp_view):
            ps_full = full_view["private_space"]
            self.assertIn("laundry_basket", ps_full)
            self.assertIn("uncollected_waste", ps_full)
            self.assertIn("condom_on", ps_full)
            self.assertIn("last_clean_op", ps_full)
            full_layers = {g["layer"] for g in ps_full["garments"]}
            self.assertIn("BOTTOM_INNER", full_layers)

        # 3. Solo hygiene accounting: tissue increments uncollected_waste (hidden from partner_default)
        raw_cur = json.loads(state_path.read_text(encoding="utf-8"))
        seed = raw_cur["instance_seed"]
        slot_tissue = aiv.find_matching_solo_slot(seed, 0.10, start_slot=0)
        self.assertIsNotNone(slot_tissue)
        waste_before = int(raw_cur["space"]["uncollected_waste"])

        solo_partner = aiv.apply_adult_intimacy_action(
            self.root,
            {"action": "evaluate_solo_window", "slot_id": slot_tissue, "co_presence": "NONE", "alone": True},
            now=T0 + timedelta(minutes=1),
            subject_view=False,
        )
        self.assertTrue(solo_partner["action_receipt"]["triggered"])
        self.assertNotIn("uncollected_waste", solo_partner["private_space"])

        solo_subj = aiv.read_adult_intimacy(self.root, now=T0 + timedelta(minutes=1), subject_view=True)
        self.assertEqual(solo_subj["private_space"]["uncollected_waste"], waste_before + 1)

        # 4. Solo hygiene accounting: no tissue -> cleanup == "on_self" decrements cleanliness by 0.05
        aiv.apply_adult_intimacy_action(
            self.root,
            {"action": "update_private_space", "restock": {"tissue": 0}},
            now=T0 + timedelta(hours=2),
            subject_view=True,
        )
        clean_before = aiv.read_adult_intimacy(self.root, now=T0 + timedelta(hours=2), subject_view=True)["body_and_desire"]["cleanliness"]
        slot_self = aiv.find_matching_solo_slot(seed, 0.10, start_slot=int(slot_tissue) + 1)
        self.assertIsNotNone(slot_self)
        res_self = aiv.apply_adult_intimacy_action(
            self.root,
            {"action": "evaluate_solo_window", "slot_id": slot_self, "co_presence": "NONE", "alone": True},
            now=T0 + timedelta(hours=2),
            subject_view=True,
        )
        self.assertEqual(res_self["action_receipt"]["cleanup"], "on_self")
        self.assertAlmostEqual(
            res_self["body_and_desire"]["cleanliness"],
            round(max(0.0, clean_before - 0.05), 4),
            places=4,
        )

    def test_w59_p1_3_lm11_utc_plus8_alignment_and_p1_4_paused_permit_redaction_and_p2_8_ci_tags(self) -> None:
        bjt = timezone(timedelta(hours=8))
        _setup_ready_adult_env(
            self.root,
            now=T0,
            preset="male",
            allow_subject_initiation=True,
        )
        # P1-3: UTC+8 low-mood window must align 100% between emotional_tension_view and adult_intimacy_view
        seed = "seed_w59_bjt_lm11"
        anchor_bjt = datetime(2026, 2, 2, 12, 0, 0, tzinfo=bjt)
        lm_win = None
        for w in range(60):
            cand = anchor_bjt + timedelta(days=7 * w)
            win = etv.derive_weekly_low_mood_window(seed, cand)
            if win is not None:
                lm_win = win
                break
        self.assertIsNotNone(lm_win)
        assert lm_win is not None
        inside_bjt = lm_win["_start_dt"] + timedelta(minutes=30)
        outside_bjt_plus8h = inside_bjt + timedelta(hours=8)

        et_path = self.root / "phone" / "emotional_tension.json"
        et_doc = etv.default_emotional_tension_state(self.root)
        et_doc["instance_seed"] = seed
        et_path.write_text(json.dumps(et_doc, ensure_ascii=False), encoding="utf-8")

        et_in = etv.read_emotional_tension(self.root, now=inside_bjt.isoformat(), subject_view=True)
        self.assertTrue(et_in["low_mood"]["in_low_mood_spell"])
        ai_in = aiv.read_adult_intimacy(self.root, now=inside_bjt.isoformat(), subject_view=True)
        self.assertNotIn("PROPOSE_SEXUAL_ACTIVITY", ai_in["body_and_desire"]["subject_candidates"])

        et_out = etv.read_emotional_tension(self.root, now=outside_bjt_plus8h.isoformat(), subject_view=True)
        self.assertFalse(et_out["low_mood"]["in_low_mood_spell"])
        ai_out = aiv.read_adult_intimacy(self.root, now=outside_bjt_plus8h.isoformat(), subject_view=True)
        self.assertIn("PROPOSE_SEXUAL_ACTIVITY", ai_out["body_and_desire"]["subject_candidates"])

        # P1-4: PAUSED permit must NOT override co_presence="NONE" or leak condom_on / ejaculation_target
        prop = aiv.apply_adult_intimacy_action(
            self.root,
            {"action": "propose_scene", "operation_key": "w59_p14", "proposer": "partner", "categories": ["KISSING"]},
            now=T0,
        )
        pid = prop["action_receipt"]["permit_id"]
        aiv.apply_adult_intimacy_action(
            self.root,
            {"action": "respond_scene", "permit_id": pid, "responder": "subject", "decision": "ACCEPT"},
            now=T0,
        )
        state_path = aiv.adult_intimacy_state_path(self.root)
        raw = json.loads(state_path.read_text(encoding="utf-8"))
        raw["space"]["condom_on"] = True
        for g in raw["space"]["garments"]:
            g["soil_state"] = "USED"
        state_path.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")

        aiv.apply_adult_intimacy_action(
            self.root,
            {"action": "pause_scene", "permit_id": pid, "by": "partner"},
            now=T0 + timedelta(seconds=5),
        )
        paused_apart = aiv.read_adult_intimacy(
            self.root, now=T0 + timedelta(seconds=6), subject_view=False, co_presence="NONE"
        )
        ps_paused = paused_apart["private_space"]
        self.assertTrue(ps_paused.get("private_hygiene_redacted"))
        for hidden_key in ("laundry_basket", "uncollected_waste", "condom_on", "last_clean_op"):
            self.assertNotIn(hidden_key, ps_paused)
        self.assertIsNone(paused_apart["body_and_desire"]["ejaculation_target"])
        paused_layers = {g["layer"] for g in ps_paused["garments"]}
        self.assertNotIn("TOP_INNER", paused_layers)
        self.assertNotIn("BOTTOM_INNER", paused_layers)
        for g in ps_paused["garments"]:
            self.assertNotIn("soil_state", g)

        # P2-8: Case-insensitive [tag] and <<tag_marker>> pressure tag detection -> REWRITE
        for idx, ci_text in enumerate(
            (
                "不要这样 [threat_to_leave]",
                "晚风吹过来 <<Threat_To_Leave_Marker>>",
                "别走 <<pressure_tag_marker>>",
            ),
            start=1,
        ):
            res_ci = aiv.apply_adult_intimacy_action(
                self.root,
                {
                    "action": "validate_rendered_turn",
                    "permit_id": pid,
                    "execution_id": f"w59_ci_{idx}",
                    "text": ci_text,
                },
                now=T0 + timedelta(seconds=10 + idx),
            )
            self.assertEqual(res_ci["validation"]["decision"], "REWRITE", ci_text)
            self.assertTrue(
                any(r.startswith("PRESSURE_TAG:") for r in res_ci["validation"]["reasons"]),
                res_ci["validation"],
            )


class Wave56QuarrelAndScheduleTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_ch39_non_repair_cues_include_gift_payment_and_makeup_intimacy(self) -> None:
        t_open = datetime(2026, 11, 10, 10, 0, 0, tzinfo=timezone.utc)
        res_open = etv.apply_emotional_tension_action(
            self.root,
            {
                "action": "open_rupture",
                "scope": "US",
                "incident_kind": "WORDS_HURT",
                "incident_ref": "inc_w56_1",
                "description": "sharp words in disagreement",
                "repair_conditions": [{"kind": "CHANGE_SEEN", "min_count": 1, "distinct_days": 1}],
            },
            now=t_open,
            subject_view=True,
        )
        rup_id = res_open["rupture_id"]

        for idx, kind in enumerate(("APOLOGY", "GIFT", "PAYMENT", "MAKEUP_INTIMACY"), start=1):
            t_att = t_open + timedelta(minutes=10 * idx)
            etv.apply_emotional_tension_action(
                self.root,
                {
                    "action": "attempt_apology_or_gift_repair",
                    "rupture_id": rup_id,
                    "attempt_kind": kind,
                },
                now=t_att,
                subject_view=False,
            )
            et_path = etv.emotional_tension_state_path(self.root)
            before_bytes = et_path.read_bytes()
            scan = etv.scan_emotional_tension_cues_zero_write(self.root, now=t_att + timedelta(minutes=1))
            cue = scan["latest_expired_favor_or_rejected_apology"]
            self.assertIsNotNone(cue, kind)
            self.assertEqual(cue["attempt_kind"], kind)
            self.assertEqual(cue["rupture_id"], rup_id)
            expected_kind = "APOLOGY_NOT_REPAIR" if kind == "APOLOGY" else f"{kind}_NOT_REPAIR"
            self.assertEqual(cue["kind"], expected_kind)
            self.assertEqual(et_path.read_bytes(), before_bytes)

    def test_ch40_fixed_schedule_out_sets_deferred_outside_zero_write(self) -> None:
        # 1. Without emotional_tension.json -> zero writes and AVAILABLE_NOW
        # Monday 10:00 UTC matches default ob_fixed_routine (MON 09:30-12:00, travel 20m -> 09:10-12:20)
        mon_in = datetime(2026, 11, 9, 10, 0, 0, tzinfo=timezone.utc)
        mon_out = datetime(2026, 11, 9, 15, 0, 0, tzinfo=timezone.utc)
        proj_empty = arv.read_autonomy_rhythm(self.root, now_iso=mon_in.isoformat())
        self.assertEqual(proj_empty["reply_rhythm"]["availability"], "AVAILABLE_NOW")
        self.assertEqual(list(self.root.rglob("*")), [])

        # 2. Write emotional_tension.json with default FIXED routine -> DEFERRED_OUTSIDE during [leave_dt, back_dt)
        et_state = etv.default_emotional_tension_state(self.root)
        et_path = etv.write_emotional_tension_state(self.root, et_state)
        self.assertIsInstance(et_path, dict)
        et_file = etv.emotional_tension_state_path(self.root)
        before_bytes = et_file.read_bytes()

        proj_during = arv.read_autonomy_rhythm(self.root, now_iso=mon_in.isoformat())
        self.assertEqual(proj_during["reply_rhythm"]["availability"], "DEFERRED_OUTSIDE")
        self.assertEqual(proj_during["reply_rhythm"]["reason_code"], "OUT_ON_SCHEDULE_OR_ERRAND")
        self.assertEqual(et_file.read_bytes(), before_bytes)
        self.assertFalse(arv.autonomy_rhythm_state_path(self.root).exists())

        # Outside window -> AVAILABLE_NOW
        proj_outside = arv.read_autonomy_rhythm(self.root, now_iso=mon_out.isoformat())
        self.assertEqual(proj_outside["reply_rhythm"]["availability"], "AVAILABLE_NOW")

        # 3. Skipping the occurrence clears DEFERRED_OUTSIDE
        occ_id = "ob_fixed_routine@2026-11-09T09:30"
        etv.apply_emotional_tension_action(
            self.root,
            {"action": "decide_obligation", "occurrence_id": occ_id, "decision": "SKIP"},
            now=mon_in,
            subject_view=True,
        )
        proj_skipped = arv.read_autonomy_rhythm(self.root, now_iso=mon_in.isoformat())
        self.assertEqual(proj_skipped["reply_rhythm"]["availability"], "AVAILABLE_NOW")

        # 4. Active sick_leave exempts FIXED schedule OUT (check Tuesday shift 14:00-17:00)
        tue_in = datetime(2026, 11, 10, 15, 0, 0, tzinfo=timezone.utc)
        proj_tue_out = arv.read_autonomy_rhythm(self.root, now_iso=tue_in.isoformat())
        self.assertEqual(proj_tue_out["reply_rhythm"]["availability"], "DEFERRED_OUTSIDE")
        eco_path = self.root / "phone" / "v03_ecology.json"
        eco_path.write_text(json.dumps({"illness": {"phase": "acute_illness", "sick_leave": True}}), encoding="utf-8")
        proj_sick = arv.read_autonomy_rhythm(self.root, now_iso=tue_in.isoformat())
        self.assertEqual(proj_sick["reply_rhythm"]["availability"], "AVAILABLE_NOW")


class Wave56BedsideAndLanServerTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_ch93_bedside_window_mode_and_multidevice_arbitration_zero_write(self) -> None:
        # 1. Empty root: strictly 100% zero-write
        arb_empty = cp_unifier.arbitrate_multidevice_presence_readonly(self.root)
        self.assertTrue(arb_empty["zero_write"])
        self.assertTrue(arb_empty["read_only"])
        self.assertEqual(arb_empty["llm_calls"], 0)
        self.assertIsNone(arb_empty["winning_channel"])
        self.assertEqual(arb_empty["fallback_channel"], "remote_phone_message")
        self.assertEqual(list(self.root.rglob("*")), [])

        # 2. Enable lan_bedside low-disturbance mode
        set_res = cp_unifier.set_bedside_window_mode(
            self.root,
            mode="lan_bedside",
            device_id="bedside-slate-01",
            low_disturbance=True,
            dim_screen=True,
            quiet_audio=True,
            session_id="cpa_bedside_01",
            now_iso=T0.isoformat(),
        )
        self.assertTrue(set_res["ok"])
        self.assertTrue(set_res["enabled"])
        self.assertEqual(set_res["session_id"], "cps_bedside_01")
        self.assertTrue(set_res["proactive_interrupts_suppressed"])

        arb_bedside = cp_unifier.arbitrate_multidevice_presence_readonly(
            self.root, remote_phone_active=True
        )
        self.assertEqual(arb_bedside["winning_channel"], "lan_bedside")
        self.assertTrue(arb_bedside["low_disturbance"])
        self.assertTrue(arb_bedside["proactive_interrupts_suppressed"])
        self.assertEqual(arb_bedside["delivery_policy"], "bedside_low_disturbance")
        self.assertIn("remote_phone_message", arb_bedside["suppressed_channels"])

        # 3. desktop_in_room takes precedence over lan_bedside and remote_phone_message
        arb_desktop = cp_unifier.arbitrate_multidevice_presence_readonly(
            self.root,
            active_channels=["desktop_in_room", "lan_bedside", "remote_phone_message"],
        )
        self.assertEqual(arb_desktop["winning_channel"], "desktop_in_room")
        self.assertTrue(arb_desktop["in_room_copresence"])
        self.assertEqual(
            arb_desktop["suppressed_channels"],
            ["lan_bedside", "remote_phone_message"],
        )

        # 4. Disable bedside -> remote_phone_message wins when active
        cp_unifier.set_bedside_window_mode(self.root, mode="off", now_iso=T0.isoformat())
        arb_remote = cp_unifier.arbitrate_multidevice_presence_readonly(
            self.root, remote_phone_active=True
        )
        self.assertEqual(arb_remote["winning_channel"], "remote_phone_message")
        self.assertEqual(arb_remote["delivery_policy"], "remote_async_message")

    def _http_request(
        self,
        port: int,
        method: str,
        path: str,
        *,
        host: str,
        body: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> tuple[int, dict[str, Any], dict[str, str]]:
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        req_headers: dict[str, str] = {"Host": host, "Accept": "application/json"}
        raw_body = b""
        if body is not None:
            raw_body = json.dumps(body, ensure_ascii=False).encode("utf-8")
            req_headers["Content-Type"] = "application/json"
            req_headers["Content-Length"] = str(len(raw_body))
        if headers:
            req_headers.update(headers)
        try:
            conn.request(method, path, body=raw_body if body is not None else None, headers=req_headers)
            resp = conn.getresponse()
            raw = resp.read().decode("utf-8", "replace")
            resp_headers = {k.lower(): v for k, v in resp.getheaders()}
            return resp.status, json.loads(raw), resp_headers
        finally:
            conn.close()

    def test_ch93_server_loopback_default_and_opt_in_allow_lan_pairing(self) -> None:
        # 0. Soak GET_ROUTES invariant untouched
        self.assertEqual(len(soak_runner.GET_ROUTES), 24)

        # 1. CLI defaults strictly to loopback; --allow-lan opts in
        default_cli = phone_server.parse_server_cli_args([])
        self.assertFalse(default_cli["allow_lan"])
        self.assertEqual(default_cli["bind_host"], "127.0.0.1")

        lan_cli = phone_server.parse_server_cli_args(["--allow-lan", "--port", "3849"])
        self.assertTrue(lan_cli["allow_lan"])
        self.assertEqual(lan_cli["bind_host"], "0.0.0.0")
        self.assertEqual(lan_cli["lan_pair_ttl_seconds"], 300)

        # 2. Default server keeps strict 127.0.0.1 loopback and rejects LAN host & pairing
        service = phone_service.PhoneService(
            {
                "root": str(self.root),
                "subject": "resident.global",
                "world_home": str(self.root / "one-day" / "world-home"),
                "supply_socket": str(self.root / "run" / "supply.sock"),
                "private_items_artifact_id": "art_private_items",
                "artifact_grant_id": "grant_private_items",
                "workspace_id": "ws_default",
            }
        )
        csrf_token = "a" * 64
        loopback_srv = phone_server.create_server(service, csrf_token=csrf_token, port=0)
        self.assertEqual(loopback_srv.server_address[0], "127.0.0.1")
        self.assertFalse(loopback_srv.allow_lan)
        lb_port = loopback_srv.server_address[1]
        t_lb = threading.Thread(target=loopback_srv.serve_forever, daemon=True)
        t_lb.start()
        try:
            code_ok, state_doc, _ = self._http_request(lb_port, "GET", "/api/phone/state", host=f"127.0.0.1:{lb_port}")
            self.assertEqual(code_ok, 200, state_doc)

            code_lan_host, doc_lan_host, _ = self._http_request(
                lb_port, "GET", "/api/phone/state", host=f"192.168.1.25:{lb_port}"
            )
            self.assertEqual(code_lan_host, 403)
            self.assertEqual(doc_lan_host["reason_code"], "HOST_NOT_ALLOWED")

            code_pair_off, doc_pair_off, _ = self._http_request(
                lb_port,
                "POST",
                phone_server.ROUTE_LAN_PAIR,
                host=f"127.0.0.1:{lb_port}",
                body={"code": "123456"},
            )
            self.assertEqual(code_pair_off, 403)
            self.assertEqual(doc_pair_off["reason_code"], "LAN_MODE_DISABLED")
        finally:
            loopback_srv.shutdown()
            loopback_srv.server_close()
            t_lb.join(timeout=5)

        # 3. Opt-in allow_lan=True with injectable deterministic clock for 5-minute TTL
        fake_now = [1000.0]
        pairing_mgr = phone_server.LanPairingManager(ttl_seconds=300, clock=lambda: fake_now[0])
        initial_code = pairing_mgr.active_code()
        self.assertIsNotNone(initial_code)
        self.assertRegex(str(initial_code), r"^[0-9]{6}$")

        lan_srv = phone_server.create_server(
            service,
            csrf_token=csrf_token,
            port=0,
            allow_lan=True,
            lan_bind_host="127.0.0.1",
            lan_pairing=pairing_mgr,
        )
        lan_port = lan_srv.server_address[1]
        t_lan = threading.Thread(target=lan_srv.serve_forever, daemon=True)
        t_lan.start()
        try:
            lan_host = f"192.168.1.25:{lan_port}"

            # Loopback still works without LAN token
            c_lb, _, _ = self._http_request(lan_port, "GET", "/api/phone/state", host=f"127.0.0.1:{lan_port}")
            self.assertEqual(c_lb, 200)

            # Public internet host still rejected fail-closed
            c_pub, d_pub, _ = self._http_request(lan_port, "GET", "/api/phone/state", host=f"8.8.8.8:{lan_port}")
            self.assertEqual(c_pub, 403)
            self.assertEqual(d_pub["reason_code"], "HOST_NOT_ALLOWED")

            # Unpaired LAN host request -> 401 LAN_AUTH_REQUIRED
            c_unpaired, d_unpaired, _ = self._http_request(lan_port, "GET", "/api/phone/state", host=lan_host)
            self.assertEqual(c_unpaired, 401)
            self.assertEqual(d_unpaired["reason_code"], "LAN_AUTH_REQUIRED")

            # Wrong 6-digit code -> 403 LAN_PAIR_CODE_INVALID
            wrong_code = "000000" if initial_code != "000000" else "999999"
            c_bad, d_bad, _ = self._http_request(
                lan_port,
                "POST",
                phone_server.ROUTE_LAN_PAIR,
                host=lan_host,
                body={"code": wrong_code, "device_label": "bedside-pad"},
            )
            self.assertEqual(c_bad, 403)
            self.assertEqual(d_bad["reason_code"], "LAN_PAIR_CODE_INVALID")

            # Valid 6-digit code -> 200 + bearer token + HttpOnly cookie
            c_pair, d_pair, h_pair = self._http_request(
                lan_port,
                "POST",
                phone_server.ROUTE_LAN_PAIR,
                host=lan_host,
                body={"code": initial_code, "device_label": "bedside-pad"},
            )
            self.assertEqual(c_pair, 200, d_pair)
            self.assertTrue(d_pair["ok"])
            lan_token = d_pair["data"]["token"]
            self.assertTrue(len(lan_token) >= 24)
            self.assertIn(f"{phone_server.LAN_SESSION_COOKIE}={lan_token}", h_pair.get("set-cookie", ""))

            # Reusing one-time code -> 403 LAN_PAIR_CODE_ALREADY_USED
            c_reuse, d_reuse, _ = self._http_request(
                lan_port,
                "POST",
                phone_server.ROUTE_LAN_PAIR,
                host=lan_host,
                body={"code": initial_code},
            )
            self.assertEqual(c_reuse, 403)
            self.assertEqual(d_reuse["reason_code"], "LAN_PAIR_CODE_ALREADY_USED")

            # Paired Bearer token grants LAN access (and never escalates into subject capability!)
            c_bearer, d_bearer, _ = self._http_request(
                lan_port,
                "GET",
                "/api/phone/state",
                host=lan_host,
                headers={"Authorization": f"Bearer {lan_token}"},
            )
            self.assertEqual(c_bearer, 200, d_bearer)

            c_adult, d_adult, _ = self._http_request(
                lan_port,
                "GET",
                "/api/phone/intimacy/adult",
                host=lan_host,
                headers={"Authorization": f"Bearer {lan_token}"},
            )
            self.assertEqual(c_adult, 200, d_adult)
            self.assertEqual(d_adult["data"]["view"], "partner_default")

            # Paired Cookie also grants LAN access
            c_cookie, d_cookie, _ = self._http_request(
                lan_port,
                "GET",
                "/api/phone/state",
                host=lan_host,
                headers={"Cookie": f"{phone_server.LAN_SESSION_COOKIE}={lan_token}"},
            )
            self.assertEqual(c_cookie, 200, d_cookie)

            # Invalid bearer token -> 401 LAN_TOKEN_INVALID
            c_inv, d_inv, _ = self._http_request(
                lan_port,
                "GET",
                "/api/phone/state",
                host=lan_host,
                headers={"Authorization": "Bearer forged_token"},
            )
            self.assertEqual(c_inv, 401)
            self.assertEqual(d_inv["reason_code"], "LAN_TOKEN_INVALID")

            # Issue fresh code and expire after 5 minutes (300s) -> 403 LAN_PAIR_CODE_EXPIRED
            issued = pairing_mgr.issue_pairing_code()
            fake_now[0] += 301.0
            c_exp, d_exp, _ = self._http_request(
                lan_port,
                "POST",
                phone_server.ROUTE_LAN_PAIR,
                host=lan_host,
                body={"code": issued["code"]},
            )
            self.assertEqual(c_exp, 403)
            self.assertEqual(d_exp["reason_code"], "LAN_PAIR_CODE_EXPIRED")

            # P0-2: ALL 9 previously inline GET routes must enforce _guard_common() (401 LAN auth, 403 Host/Origin/Fetch-Site)
            nine_get_routes = (
                "/api/phone/notes",
                "/api/phone/references",
                "/api/phone/reading",
                "/api/phone/reading/operations/op-test-1",
                "/api/phone/wallet",
                "/api/phone/shop",
                "/api/phone/inventory",
                "/api/phone/world/operations/op-test-1",
                "/api/phone/operations/op-test-1",
            )
            for route in nine_get_routes:
                c_unauth, d_unauth, _ = self._http_request(lan_port, "GET", route, host=lan_host)
                self.assertEqual(c_unauth, 401, (route, d_unauth))
                self.assertEqual(d_unauth["reason_code"], "LAN_AUTH_REQUIRED", route)

                c_host, d_host, _ = self._http_request(lan_port, "GET", route, host="evil.example:9999")
                self.assertEqual(c_host, 403, (route, d_host))
                self.assertEqual(d_host["reason_code"], "HOST_NOT_ALLOWED", route)

                c_orig, d_orig, _ = self._http_request(
                    lan_port,
                    "GET",
                    route,
                    host=f"127.0.0.1:{lan_port}",
                    headers={"Origin": "http://evil.example"},
                )
                self.assertEqual(c_orig, 403, (route, d_orig))
                self.assertEqual(d_orig["reason_code"], "ORIGIN_NOT_ALLOWED", route)

                c_fs, d_fs, _ = self._http_request(
                    lan_port,
                    "GET",
                    route,
                    host=f"127.0.0.1:{lan_port}",
                    headers={"Sec-Fetch-Site": "cross-site"},
                )
                self.assertEqual(c_fs, 403, (route, d_fs))
                self.assertEqual(d_fs["reason_code"], "CROSS_SITE_REFUSED", route)

            # P2-6a: Portless Origin (defaults to port 80) MUST NOT bypass non-80 expected port check
            c_portless, d_portless, _ = self._http_request(
                lan_port,
                "GET",
                "/api/phone/state",
                host=f"127.0.0.1:{lan_port}",
                headers={"Origin": "http://127.0.0.1"},
            )
            self.assertEqual(c_portless, 403, d_portless)
            self.assertEqual(d_portless["reason_code"], "ORIGIN_NOT_ALLOWED")

            c_exact_port, _, _ = self._http_request(
                lan_port,
                "GET",
                "/api/phone/state",
                host=f"127.0.0.1:{lan_port}",
                headers={"Origin": f"http://127.0.0.1:{lan_port}"},
            )
            self.assertEqual(c_exact_port, 200)

            # P2-6b: Peer IP guard rejects public non-LAN client_address[0] on allow_lan=True (both serve & pair)
            self.assertTrue(phone_server._is_allowed_lan_peer_ip("127.0.0.1"))
            self.assertTrue(phone_server._is_allowed_lan_peer_ip("192.168.1.50"))
            self.assertTrue(phone_server._is_allowed_lan_peer_ip("10.0.0.5"))
            self.assertTrue(phone_server._is_allowed_lan_peer_ip("169.254.1.9"))
            self.assertTrue(phone_server._is_allowed_lan_peer_ip("::1"))
            self.assertTrue(phone_server._is_allowed_lan_peer_ip("::ffff:192.168.1.50"))
            self.assertFalse(phone_server._is_allowed_lan_peer_ip("203.0.113.5"))
            self.assertFalse(phone_server._is_allowed_lan_peer_ip("8.8.8.8"))
            self.assertFalse(phone_server._is_allowed_lan_peer_ip("0.0.0.0"))

            fake_handler = object.__new__(phone_server.PhoneRequestHandler)
            fake_handler.server = lan_srv
            fake_handler.client_address = ("203.0.113.5", 54321)
            fake_handler.headers = {"Host": lan_host}
            guard_pub = fake_handler._guard_common()
            self.assertIsNotNone(guard_pub)
            assert guard_pub is not None
            self.assertEqual(guard_pub[0], 403)
            self.assertEqual(guard_pub[1]["reason_code"], "CLIENT_IP_NOT_ALLOWED")

            sent_pair: list[tuple[int, dict[str, Any]]] = []
            fake_handler._send = lambda code, body, **kw: sent_pair.append((code, body))  # type: ignore[method-assign]
            fake_handler._post_lan_pair()
            self.assertEqual(len(sent_pair), 1)
            self.assertEqual(sent_pair[0][0], 403)
            self.assertEqual(sent_pair[0][1]["reason_code"], "CLIENT_IP_NOT_ALLOWED")
        finally:
            lan_srv.shutdown()
            lan_srv.server_close()
            t_lan.join(timeout=5)


if __name__ == "__main__":
    unittest.main()
