#!/usr/bin/env python3
"""Multi-persona 24h closed-loop tests for v0.9 universal constraint substrate.

Covers three distinct personas with zero career-specific branches:
1. Flower-shop owner (daytime external shift, LLM director plan & replan,
   body/wallet settlement, evening/next-day lived traces & Forget Barrier).
2. ER night-shift nurse (21:00-06:00 cross-midnight spillover, offline mode
   with llm_calls == 0, single idempotent shift payout across midnight,
   daytime sleep deferral & wake release).
3. Freelance home illustrator (home WORK obligation via travel_min=0 & HOME
   institution_kind, tight wallet + veg defaults, adversarial LLM downgrade
   & anti-hallucination filters, USE_PROP settlement, and 100% zero-write GETs).
"""
from __future__ import annotations

import copy
import json
import os
import sys
import tempfile
import unicodedata
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
for _p in (
    REPO_ROOT,
    REPO_ROOT / "chiyo_bundle",
    REPO_ROOT / "scripts",
    REPO_ROOT / "components",
    REPO_ROOT / "components" / "world" / "scripts",
    REPO_ROOT / "components" / "world" / "service",
    REPO_ROOT / "components" / "life" / "scripts",
    REPO_ROOT / "components" / "phone",
):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from chiyo_bundle import lived_context_bridge as lcb  # noqa: E402
from components.life.scripts import v02_representation_lease_forget as v02_rlf  # noqa: E402
from components.life.scripts import v09_daily_living_routine as routine  # noqa: E402
from components.phone import autonomy_rhythm_view as arv  # noqa: E402
from components.phone import sensory_character_view as scv  # noqa: E402
from components.phone import somatic_comfort_view as som_view  # noqa: E402
from components.phone import v03_ecology_view as eco_view  # noqa: E402
from components.world.scripts import body_lived_needs as bln  # noqa: E402
from components.world.scripts import body_runtime as br  # noqa: E402
from components.world.scripts import instance_paths  # noqa: E402
from scripts import nyairo_day  # noqa: E402

ALL_DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


def _iso(day: str, hhmm: str) -> str:
    return f"{day}T{hhmm}:00+08:00"


def _seed_body_runtime(root: Path, now_iso: str, *, fatigue: float = 0.18) -> br.BodyStore:
    paths = instance_paths.resolve_instance_paths(root)
    store = br.BodyStore(paths.body_dir)
    prof = br.build_profile()
    store.save_profile(prof)
    ln_prof = bln.load_profile(paths.body_dir)
    if ln_prof is None:
        ln_prof = bln.save_profile(
            paths.body_dir,
            bln.build_profile(hunger=0.62, thirst=0.75, toilet=0.18),
        )
    ln_state = bln.initial_state(ln_prof)
    ln_state["last_live_at"] = now_iso
    rt = br.initial_runtime(at=now_iso, lived_needs=ln_state)
    rt["somatic"]["fatigue"] = fatigue
    store.save_runtime(rt)
    return store


def _seed_economy(root: Path, now_iso: str, *, tight: bool = False) -> int:
    code, body = eco_view.read_v03_ecology_view(root, has_subject_capability=True, now_iso=now_iso)
    assert code == 200 and isinstance(body, dict)
    bal = int((body.get("data") or {}).get("economy", {}).get("available_balance_cents") or 0)
    if tight and bal > 3600:
        spend = min(bal - 3400, max(100, bal - 3100))
        c_sp, r_sp = eco_view.mutate_v03_ecology_view(
            root,
            {
                "action": "deliberate_purchase",
                "item_title": "日常耗材",
                "price_cents": spend,
                "operation_key": "op_seed_tight_budget",
            },
            actor_side="subject",
            now_iso=now_iso,
        )
        assert c_sp == 200, (c_sp, r_sp)
        _c2, b2 = eco_view.read_v03_ecology_view(root, has_subject_capability=True, now_iso=now_iso)
        bal = int((b2.get("data") or {}).get("economy", {}).get("available_balance_cents") or 0)
    return bal


def _wallet_cents(root: Path, now_iso: str) -> int:
    code, body = eco_view.read_v03_ecology_view(root, has_subject_capability=True, now_iso=now_iso)
    assert code == 200
    return int((body.get("data") or {}).get("economy", {}).get("available_balance_cents") or 0)


def _snapshot_tree(root: Path) -> dict[str, tuple[int, int]]:
    snap: dict[str, tuple[int, int]] = {}
    for dirpath, _dirnames, filenames in os.walk(root):
        dp = Path(dirpath)
        st_d = dp.stat()
        snap[f"D:{dp.relative_to(root)}"] = (st_d.st_mtime_ns, 0)
        for fn in filenames:
            fp = dp / fn
            st_f = fp.stat()
            snap[f"F:{fp.relative_to(root)}"] = (st_f.st_mtime_ns, st_f.st_size)
    return snap


def _build_pack(
    *,
    pack_id: str,
    display_name: str,
    persona_core: str,
    obligations: list[dict[str, Any]],
) -> dict[str, Any]:
    return {
        "kind": "proposed.character_pack.v1",
        "pack_id": pack_id,
        "version": 1,
        "display_name": display_name,
        "fictional": True,
        "pronouns": "TA",
        "adult": {"life_stage": "working_adult", "declared_age": 25},
        "relation_to_user": "partner",
        "address": {"subject_calls_user": ["瑞瑞"], "user_calls_subject": [display_name]},
        "persona": {"core": persona_core},
        "temper": {"when_hurt": ["SAYS_IT"], "space": "SHORT", "friction_fade_h": 12},
        "body": {"preset": "neutral"},
        "sensory_preferences": {
            "noise_sensitivity": "high",
            "light_preference": "soft_warm",
            "scent_note_enabled": True,
        },
        "obligations": obligations,
    }


class MultiPersona24hClosedLoopTest(unittest.TestCase):
    """End-to-end 24h verification across three wholly different personas."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_01_persona_a_flower_shop_owner_with_llm_director_and_forget_barrier(self) -> None:
        day1 = "2026-11-23"  # Monday
        day2 = "2026-11-24"  # Tuesday
        boot = nyairo_day.bootstrap_living_foundation_state(self.root, now_iso=_iso(day1, "07:15"))
        self.assertEqual(len(boot["created"]), 8)

        pack = _build_pack(
            pack_id="flower_shop_owner",
            display_name="林晚",
            persona_core="打理转角小花店、喜欢换季插花和手写订单的店主。",
            obligations=[
                {
                    "id": "flower_shop_day",
                    "kind": "WORK",
                    "label": "花店看店理花",
                    "title": "花店看店理花",
                    "institution_kind": "FLOWER_SHOP",
                    "mode": "FIXED",
                    "slots": [{"days": ALL_DAYS, "start": "09:00", "end": "17:00"}],
                    "travel_min": 15,
                    "pay": [24000, 24000],
                }
            ],
        )
        ok_pack = scv.apply_character_pack_action(
            self.root,
            {"action": "apply_custom_pack", "pack": pack},
            subject_view=False,
            now_iso=_iso(day1, "07:15"),
        )
        self.assertTrue(ok_pack["ok"], ok_pack)

        rt_store = _seed_body_runtime(self.root, _iso(day1, "07:15"), fatigue=0.16)
        start_bal = _seed_economy(self.root, _iso(day1, "07:15"), tight=False)
        som_view.mutate_somatic_comfort_view(
            self.root,
            {"action": "hang_outerwear", "garment_id": "linen_apron", "hang_position": "entry_hook"},
            actor_side="subject",
            now_iso=_iso(day1, "07:15"),
        )
        som_raw = json.loads((self.root / "phone" / "somatic_comfort.json").read_text(encoding="utf-8"))
        som_raw.setdefault("garment", {}).update({"dryness": "damp", "state": "hang", "label": "亚麻围裙"})
        (self.root / "phone" / "somatic_comfort.json").write_text(
            json.dumps(som_raw, ensure_ascii=False, indent=2), encoding="utf-8"
        )

        # Seed desk posture + window keepsake to confirm suppression when away at shop
        (self.root / "phone" / "desk_presence.json").write_text(
            json.dumps({"posture_cn": "靠在书桌旁", "location_cn": "窗边书桌"}, ensure_ascii=False),
            encoding="utf-8",
        )

        routine.apply_daily_living_action(
            self.root,
            {
                "action": "update_llm_control",
                "enabled": True,
                "auto_daily_plan": False,
                "cooldown_minutes": 60,
            },
            actor_side="partner",
            now_iso=_iso(day1, "07:20"),
        )

        captured_contexts: list[dict[str, Any]] = []

        def _flower_llm(ctx: dict[str, Any]) -> dict[str, Any]:
            captured_contexts.append(copy.deepcopy(ctx))
            mode = str(ctx.get("director_mode") or "plan_today")
            if mode == "plan_today":
                return {
                    "blocks": [
                        {
                            "title_cn": "阳台上给洋桔梗醒花",
                            "start_hm": "19:30",
                            "end_hm": "20:15",
                            "primitive": "free_home",
                            "room_zone": "balcony",
                            "location_cn": "阳台花架旁",
                            "detail_cn": "剪根换水看着夜色慢慢落下来",
                            "effect": {"verb": "USE_PROP", "target_cn": "青瓷花瓶"},
                        }
                    ],
                    "meals": {
                        "lunch": {"dish_cn": "番茄菌菇面", "flavor_note_cn": "热汤微酸开胃"},
                        "dinner": {"dish_cn": "青菜豆腐汤", "flavor_note_cn": "清淡暖胃"},
                    },
                    "free_mood_cn": "收店回来慢慢浇水歇一口气",
                    "carry_hint_cn": "花店帆布袋",
                    "thought_cn": "白天顾好花店，晚上留给自己一点安静时间",
                }
            return {
                "decision": "shift",
                "primitive": "napping",
                "title_cn": "窝沙发歇半小时",
                "label_cn": "窝沙发歇半小时",
                "detail_cn": "忙了一天腿有点酸，先靠着闭眼缓神",
                "room_zone": "sofa",
                "duration_minutes": 35,
                "effect": {"verb": "REST_RECOVER", "depth": "short"},
                "thought_cn": "先歇一下再收拾晚上",
            }

        plan_res = routine.apply_daily_living_action(
            self.root,
            {"action": "llm_plan_today"},
            actor_side="partner",
            now_iso=_iso(day1, "08:05"),
            llm_proposal_fn=_flower_llm,
        )
        self.assertEqual(plan_res["llm_calls"], 1)
        self.assertGreaterEqual(len(captured_contexts), 1)
        first_ctx = captured_contexts[0]
        for key in ("body_bands", "budget_tight", "temper_cn", "active_prop_affordances", "recent_settled_traces"):
            self.assertIn(key, first_ctx)
        self.assertTrue(
            any("围裙" in str(item.get("summary_cn") or "") for item in first_ctx["active_prop_affordances"]),
            first_ctx["active_prop_affordances"],
        )

        # Day 1 08:10 -> morning free living; 10:30 -> away at flower shop
        nyairo_day.run_v03_background_clock_tick(self.root, now_iso=_iso(day1, "08:10"), force_init=False)
        nyairo_day.run_v03_background_clock_tick(self.root, now_iso=_iso(day1, "10:30"), force_init=False)
        proj_1030 = routine.read_daily_living_projection(self.root, now_iso=_iso(day1, "10:30"))
        self.assertTrue(proj_1030["current_activity"]["away_from_home"])
        self.assertEqual(proj_1030["current_activity"]["primitive"], "engaged_away")
        self.assertIn("花店", proj_1030["current_activity"]["title_cn"])

        ctx_away = lcb.measure_context_budget_breakdown(self.root, incoming_text="店里忙不忙呀", now_iso=_iso(day1, "10:30"))
        self.assertLessEqual(ctx_away["total_chars"], 2800)
        self.assertIn("花店", ctx_away["rendered_text"])
        self.assertNotIn("靠在书桌旁", ctx_away["rendered_text"])

        # Replan once at 17:15 after shift finishes
        nyairo_day.run_v03_background_clock_tick(self.root, now_iso=_iso(day1, "17:15"), force_init=False)
        # Re-tick at 17:20 -> shift payout must stay strictly single / idempotent
        nyairo_day.run_v03_background_clock_tick(self.root, now_iso=_iso(day1, "17:20"), force_init=False)

        bal_after_shift = _wallet_cents(self.root, _iso(day1, "17:20"))
        self.assertEqual(bal_after_shift, start_bal + 24000)

        rt_after_shift = rt_store.load_runtime()
        assert rt_after_shift is not None
        self.assertGreater(float(rt_after_shift["somatic"]["fatigue"]), 0.16)

        proj_1720 = routine.read_daily_living_projection(self.root, now_iso=_iso(day1, "17:20"))
        traces_today = proj_1720["today_settled_summary"]["traces"]
        self.assertTrue(any("花店" in tr for tr in traces_today), traces_today)

        replan_res = routine.apply_daily_living_action(
            self.root,
            {"action": "llm_replan_now"},
            actor_side="partner",
            now_iso=_iso(day1, "17:30"),
            llm_proposal_fn=_flower_llm,
        )
        self.assertEqual(replan_res["decision"], "shift")
        proj_1730 = routine.read_daily_living_projection(self.root, now_iso=_iso(day1, "17:30"))
        self.assertLessEqual(proj_1730["llm_control"]["calls_today"], 3)
        self.assertEqual(proj_1730["current_activity"]["primitive"], "napping")

        # Advance through dinner + balcony prop slot + settle prop
        nyairo_day.run_v03_background_clock_tick(self.root, now_iso=_iso(day1, "18:25"), force_init=False)
        nyairo_day.run_v03_background_clock_tick(self.root, now_iso=_iso(day1, "19:40"), force_init=False)
        nyairo_day.run_v03_background_clock_tick(self.root, now_iso=_iso(day1, "20:25"), force_init=False)

        proj_eve = routine.read_daily_living_projection(self.root, now_iso=_iso(day1, "20:25"))
        self.assertTrue(any("花瓶" in tr for tr in proj_eve["today_settled_summary"]["traces"]), proj_eve["today_settled_summary"])

        ctx_eve = lcb.measure_context_budget_breakdown(self.root, incoming_text="晚上回来缓过神了没", now_iso=_iso(day1, "20:25"))
        self.assertLessEqual(ctx_eve["total_chars"], 2800)
        self.assertIn("今日刚做过", ctx_eve["rendered_text"])

        # Roll over to Day 2 (07:40 right after wake, before breakfast) -> yesterday_traces surface in context
        nyairo_day.run_v03_background_clock_tick(self.root, now_iso=_iso(day2, "07:40"), force_init=False)
        proj_day2 = routine.read_daily_living_projection(self.root, now_iso=_iso(day2, "07:40"))
        y_traces = proj_day2["yesterday_traces"]
        self.assertTrue(len(y_traces) >= 1, proj_day2)
        ctx_d2 = lcb.measure_context_budget_breakdown(self.root, incoming_text="早安", now_iso=_iso(day2, "07:40"))
        self.assertIn("昨日留痕", ctx_d2["rendered_text"])

        # Explicit Forget Barrier must hide forgotten yesterday trace from chat context
        fg_code, fg_body = v02_rlf.execute_explicit_forget(
            self.root,
            source_ids=list(y_traces),
            operation_id="op_forget_flower_traces",
            now_iso=_iso(day2, "07:41"),
        )
        self.assertEqual(fg_code, 200, fg_body)
        ctx_forgotten = lcb.measure_context_budget_breakdown(self.root, incoming_text="早安", now_iso=_iso(day2, "07:41"))
        for forgotten_item in y_traces:
            self.assertNotIn(forgotten_item, ctx_forgotten["rendered_text"])

    def test_02_persona_b_er_night_shift_nurse_offline_cross_midnight_and_day_sleep(self) -> None:
        day1 = "2026-11-23"  # Monday
        day2 = "2026-11-24"  # Tuesday
        nyairo_day.bootstrap_living_foundation_state(self.root, now_iso=_iso(day1, "17:15"))

        pack = _build_pack(
            pack_id="er_night_nurse",
            display_name="许诺",
            persona_core="急诊科夜班护士，昼夜颠倒也把白天的睡眠护得很稳。",
            obligations=[
                {
                    "id": "er_night_shift",
                    "kind": "WORK",
                    "label": "急诊科夜班",
                    "title": "急诊科夜班",
                    "institution_kind": "HOSPITAL_ER",
                    "mode": "FIXED",
                    "slots": [{"days": ALL_DAYS, "start": "21:00", "end": "06:00"}],
                    "travel_min": 20,
                    "pay": [36000, 36000],
                }
            ],
        )
        ok_pack = scv.apply_character_pack_action(
            self.root,
            {"action": "apply_custom_pack", "pack": pack},
            subject_view=False,
            now_iso=_iso(day1, "17:15"),
        )
        self.assertTrue(ok_pack["ok"], ok_pack)

        routine.apply_daily_living_action(
            self.root,
            {
                "action": "update_sleep_rhythm",
                "wake_hm": "17:00",
                "sleep_hm": "09:00",
                "weekend_wake_hm": "17:00",
            },
            actor_side="subject",
            now_iso=_iso(day1, "17:15"),
        )
        _seed_body_runtime(self.root, _iso(day1, "17:15"), fatigue=0.20)
        start_bal = _seed_economy(self.root, _iso(day1, "17:15"), tight=False)
        (self.root / "phone" / "desk_presence.json").write_text(
            json.dumps({"posture_cn": "正站在阳台边看着外头"}, ensure_ascii=False),
            encoding="utf-8",
        )

        # Enter 21:30 night shift -> offline llm_calls == 0
        t_2130 = nyairo_day.run_v03_background_clock_tick(self.root, now_iso=_iso(day1, "21:30"), force_init=False)
        self.assertEqual(int(t_2130.get("llm_calls") or 0), 0)
        p_2130 = routine.read_daily_living_projection(self.root, now_iso=_iso(day1, "21:30"))
        self.assertEqual(p_2130["current_activity"]["primitive"], "engaged_away")
        self.assertEqual(_wallet_cents(self.root, _iso(day1, "21:30")), start_bal)

        # Cross midnight -> 00:30 & 02:30 MUST continue the same ER shift with ZERO premature payout
        t_0030 = nyairo_day.run_v03_background_clock_tick(self.root, now_iso=_iso(day2, "00:30"), force_init=False)
        self.assertEqual(int(t_0030.get("llm_calls") or 0), 0)
        p_0030 = routine.read_daily_living_projection(self.root, now_iso=_iso(day2, "00:30"))
        self.assertEqual(p_0030["current_activity"]["primitive"], "engaged_away")
        self.assertIn("急诊", p_0030["current_activity"]["title_cn"])
        self.assertEqual(_wallet_cents(self.root, _iso(day2, "00:30")), start_bal)

        t_0230 = nyairo_day.run_v03_background_clock_tick(self.root, now_iso=_iso(day2, "02:30"), force_init=False)
        self.assertEqual(int(t_0230.get("llm_calls") or 0), 0)
        self.assertEqual(_wallet_cents(self.root, _iso(day2, "02:30")), start_bal)

        # Shift finishes at 06:00 -> tick at 06:15 settles SINGLE payout +36000 (never double 72000!)
        t_0615 = nyairo_day.run_v03_background_clock_tick(self.root, now_iso=_iso(day2, "06:15"), force_init=False)
        self.assertEqual(int(t_0615.get("llm_calls") or 0), 0)
        self.assertEqual(_wallet_cents(self.root, _iso(day2, "06:15")), start_bal + 36000)

        # Daytime sleep at 11:00 -> quiet_sleep, suppresses standing posture, defers partner msg
        t_1100 = nyairo_day.run_v03_background_clock_tick(self.root, now_iso=_iso(day2, "11:00"), force_init=False)
        self.assertEqual(int(t_1100.get("llm_calls") or 0), 0)
        p_1100 = routine.read_daily_living_projection(self.root, now_iso=_iso(day2, "11:00"))
        self.assertTrue(p_1100["current_activity"]["quiet_sleep"])
        self.assertEqual(p_1100["current_activity"]["primitive"], "sleeping")
        self.assertEqual(_wallet_cents(self.root, _iso(day2, "11:00")), start_bal + 36000)

        ctx_sleep = lcb.measure_context_budget_breakdown(self.root, incoming_text="醒了吗", now_iso=_iso(day2, "11:00"))
        self.assertLessEqual(ctx_sleep["total_chars"], 2800)
        self.assertNotIn("正站在阳台边", ctx_sleep["rendered_text"])

        ev_day_sleep = arv.apply_autonomy_rhythm_action(
            self.root,
            {
                "action": "evaluate_turn",
                "user_text": "白天下班回来好好睡一觉。",
                "urgent": False,
                "session_id": "nyairo-desktop",
            },
            subject_view=False,
            now_iso=_iso(day2, "11:05"),
        )
        self.assertTrue(ev_day_sleep["ok"])
        self.assertEqual(ev_day_sleep["turn_decision"]["defer_reason"], "SLEEPING")
        mid_sleep = ev_day_sleep["turn_decision"]["msg_id"]

        # Wake at 17:10 -> Beat 3 releases deferred message cleanly
        t_1710 = nyairo_day.run_v03_background_clock_tick(self.root, now_iso=_iso(day2, "17:10"), force_init=False)
        self.assertEqual(int(t_1710.get("llm_calls") or 0), 0)
        self.assertIn("autonomy_rhythm", t_1710["slices_ticked"])
        rhythm_after, _ = arv.read_autonomy_rhythm_state(self.root)
        msgs = {m["msg_id"]: m for m in rhythm_after["pending_messages"]}
        self.assertEqual(msgs[mid_sleep]["status"], "READY_TO_REPLY")

    def test_03_persona_c_home_illustrator_guardrails_anti_hallucination_and_zero_write_gets(self) -> None:
        day1 = "2026-11-23"  # Monday
        nyairo_day.bootstrap_living_foundation_state(self.root, now_iso=_iso(day1, "08:00"))

        pack = _build_pack(
            pack_id="home_illustrator",
            display_name="顾言",
            persona_core="居家自由插画师，靠画桌和热茶稳住赶稿节奏。",
            obligations=[
                {
                    "id": "home_illustration_commission",
                    "kind": "WORK",
                    "label": "画桌赶商业插画",
                    "title": "画桌赶商业插画",
                    "institution_kind": "HOME",
                    "mode": "FIXED",
                    "slots": [{"days": ALL_DAYS, "start": "10:00", "end": "13:00"}],
                    "travel_min": 0,
                    "pay": [18000, 18000],
                }
            ],
        )
        ok_pack = scv.apply_character_pack_action(
            self.root,
            {"action": "apply_custom_pack", "pack": pack},
            subject_view=False,
            now_iso=_iso(day1, "08:00"),
        )
        self.assertTrue(ok_pack["ok"], ok_pack)

        _seed_body_runtime(self.root, _iso(day1, "08:00"), fatigue=0.14)
        bal_tight = _seed_economy(self.root, _iso(day1, "08:00"), tight=True)

        # Inferred at-home work obligation via travel_min=0 & institution_kind="HOME"
        proj_work = routine.read_daily_living_projection(self.root, now_iso=_iso(day1, "10:30"))
        self.assertEqual(proj_work["current_activity"]["primitive"], "focused_home")
        self.assertFalse(proj_work["current_activity"]["away_from_home"])

        routine.apply_daily_living_action(
            self.root,
            {"action": "update_llm_control", "enabled": True, "veg_friendly_default": True},
            actor_side="partner",
            now_iso=_iso(day1, "08:05"),
        )

        # Adversarial LLM outputs:
        # 1) Unbacked EARN_SHIFT -> downgraded to EXERT_FOCUS (0 pay)
        # 2) skip_blocks drops "evening_shower" AND attempts to skip verified work -> verified work stays
        # 3) Meat dish under veg_friendly_default -> rejected
        # 4) Replan CONSUME_MEAL mode="buy" under tight budget -> downgraded to mode="home"
        call_seq = {"n": 0}

        def _adversarial_llm(ctx: dict[str, Any]) -> dict[str, Any]:
            call_seq["n"] += 1
            mode = str(ctx.get("director_mode") or "plan_today")
            if mode == "plan_today":
                return {
                    "blocks": [
                        {
                            "title_cn": "临时接外包假班",
                            "start_hm": "15:00",
                            "end_hm": "16:30",
                            "primitive": "focused_home",
                            "room_zone": "desk",
                            "location_cn": "画桌前",
                            "effect": {"verb": "EARN_SHIFT", "amount_cents": 99900},
                        },
                        {
                            "title_cn": "煮壶乌龙慢喝",
                            "start_hm": "17:00",
                            "end_hm": "17:45",
                            "primitive": "free_home",
                            "room_zone": "desk",
                            "location_cn": "茶台边",
                            "effect": {"verb": "USE_PROP", "target_cn": "红泥茶壶"},
                        },
                    ],
                    "skip_blocks": ["evening_shower", "画桌赶商业插画"],
                    "meals": {
                        "lunch": {"dish_cn": "红烧牛肉面", "flavor_note_cn": "浓油赤酱"},
                        "dinner": {"dish_cn": "香菇青菜面", "flavor_note_cn": "清甜暖胃"},
                    },
                    "thought_cn": "试探一下边界约束",
                }
            return {
                "decision": "shift",
                "primitive": "eating",
                "title_cn": "出门吃大餐",
                "duration_minutes": 40,
                "room_zone": "kitchen",
                "effect": {"verb": "CONSUME_MEAL", "source": "buy", "dish_cn": "清炒时蔬面"},
                "thought_cn": "手头紧时还是自己煮",
            }

        plan_res = routine.apply_daily_living_action(
            self.root,
            {"action": "llm_plan_today"},
            actor_side="partner",
            now_iso=_iso(day1, "08:10"),
            llm_proposal_fn=_adversarial_llm,
        )
        blocks_saved = plan_res["llm_day_plan"]["blocks"]
        fake_earn = next(b for b in blocks_saved if "外包" in b["title_cn"])
        self.assertEqual(fake_earn["effect"]["verb"], "EXERT_FOCUS")
        self.assertNotIn("牛肉", str(plan_res["llm_day_plan"]["meals"]))
        self.assertIn("dinner", plan_res["llm_day_plan"]["meals"])

        # While wallet is still tight (08:30, before 10:00 shift pay arrives), CONSUME_MEAL "buy" downgrades to "home"
        replan_res = routine.apply_daily_living_action(
            self.root,
            {"action": "llm_replan_now"},
            actor_side="partner",
            now_iso=_iso(day1, "08:30"),
            llm_proposal_fn=_adversarial_llm,
        )
        self.assertEqual(replan_res["active_override"]["effect"]["verb"], "CONSUME_MEAL")
        self.assertEqual(replan_res["active_override"]["effect"]["source"], "home")
        self.assertIs(replan_res["active_override"]["effect"].get("downgraded_budget"), True)
        expired_replan = routine.read_daily_living_projection(self.root, now_iso=_iso(day1, "09:15"))
        self.assertNotIn("activity_id", expired_replan["current_activity"])
        self.assertEqual(expired_replan["daily_journal"], [])

        started = routine.apply_daily_living_action(
            self.root, {"action": "start_activity", "primitive": "focused_home", "title_cn": "整理画具"},
            actor_side="subject", now_iso=_iso(day1, "09:20"),
        )
        routine.apply_daily_living_action(
            self.root, {"action": "finish_activity", "activity_id": started["active_override"]["activity_id"]},
            actor_side="subject", now_iso=_iso(day1, "09:25"),
        )
        # Verified 10:00-13:00 WORK block MUST survive adversarial skip_blocks
        proj_1045 = routine.read_daily_living_projection(self.root, now_iso=_iso(day1, "10:45"))
        self.assertEqual(proj_1045["current_activity"]["primitive"], "focused_home")
        self.assertIn("插画", proj_1045["current_activity"]["title_cn"])

        # Skip evening_shower MUST take effect at 22:10
        proj_2210 = routine.read_daily_living_projection(self.root, now_iso=_iso(day1, "22:10"))
        self.assertNotEqual(proj_2210["current_activity"]["kind"], "evening_shower")

        def tick_online(start_hm: str, end_hm: str) -> None:
            tick = datetime.fromisoformat(_iso(day1, start_hm))
            end = datetime.fromisoformat(_iso(day1, end_hm))
            while tick < end:
                nyairo_day.run_v03_background_clock_tick(self.root, now_iso=tick.isoformat(), force_init=False)
                tick += timedelta(minutes=8)
            nyairo_day.run_v03_background_clock_tick(self.root, now_iso=end.isoformat(), force_init=False)

        # Settle the verified work and the downgraded proposal during online sessions.
        tick_online("10:30", "13:30")
        bal_after_real = _wallet_cents(self.root, _iso(day1, "13:30"))
        self.assertEqual(bal_after_real, bal_tight + 18000)

        tick_online("15:15", "16:45")
        self.assertEqual(_wallet_cents(self.root, _iso(day1, "16:45")), bal_after_real)

        # The teapot slot has no explicit finish. The subject's earlier finish is still visible.
        tick_online("17:15", "17:50")
        proj_1750 = routine.read_daily_living_projection(self.root, now_iso=_iso(day1, "17:50"))
        self.assertEqual(proj_1750["today_settled_summary"]["traces"], ["完成「整理画具」"])

        # Strict 0-write GET invariants across tree snapshot
        snap_before = _snapshot_tree(self.root)
        _ = routine.read_daily_living_projection(self.root, now_iso=_iso(day1, "18:05"))
        _ = routine.read_active_prop_affordances_zero_write(self.root, routine._parse_now(_iso(day1, "18:05")))
        _ = lcb.measure_context_budget_breakdown(self.root, incoming_text="画得顺吗", now_iso=_iso(day1, "18:05"))
        snap_after = _snapshot_tree(self.root)
        self.assertEqual(snap_before, snap_after)

    def test_04_file_hygiene_zero_bom_crlf_so_pronouns(self) -> None:
        raw = Path(__file__).read_bytes()
        self.assertFalse(raw.startswith(b"\xef\xbb\xbf"))
        self.assertNotIn(b"\r", raw)
        text = raw.decode("utf-8")
        bad_so = [ch for ch in text if unicodedata.category(ch) == "So"]
        self.assertEqual(bad_so, [], f"Forbidden unicode.So symbols: {bad_so}")
        for forbidden in ("\u5979", "\u4ed6", "\u5343\u4ee3"):
            self.assertNotIn(forbidden, text)


if __name__ == "__main__":
    unittest.main()
