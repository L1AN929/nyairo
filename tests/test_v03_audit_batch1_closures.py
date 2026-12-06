#!/usr/bin/env python3
"""Audit Batch 1 closure tests for v0.3 backend wiring, schedule unification,
kitchen-to-somatic loop, opt-in reality gateway tick, 36B-5 fallback, and ADR-039 GAP-05 / ERR-08.

100% deterministic, zero network, zero LLM calls, pure-LF UTF-8 without BOM.
"""
from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
for _p in (
    REPO_ROOT,
    REPO_ROOT / "chiyo_bundle",
    REPO_ROOT / "scripts",
    REPO_ROOT / "components" / "life" / "scripts",
    REPO_ROOT / "components" / "world" / "scripts",
    REPO_ROOT / "components" / "phone",
):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from chiyo_bundle import lived_context_bridge as lcb  # noqa: E402
from components.life.scripts import v02_v03_daily_loop_bridge as loop_bridge  # noqa: E402
from components.life.scripts import v09_daily_living_routine as routine  # noqa: E402
from components.phone import v03_ecology_view as eco_view  # noqa: E402
from components.phone import v03_embodied_social_view as social_view  # noqa: E402
from components.world.scripts import body_health  # noqa: E402
from components.world.scripts import body_runtime as br  # noqa: E402
from components.world.scripts import v03_economy_illness_bridge as eco_bridge  # noqa: E402
from components.world.scripts import v03_reality_gateway as rgw  # noqa: E402
from scripts import nyairo_day  # noqa: E402


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _snapshot_tree(root: Path) -> dict[str, tuple[int, str]]:
    snap: dict[str, tuple[int, str]] = {}
    if not root.exists():
        return snap
    for p in sorted(root.rglob("*")):
        rel = str(p.relative_to(root)).replace("\\", "/")
        if p.is_file() and not p.is_symlink():
            snap[rel] = (int(p.stat().st_size), hashlib.sha256(p.read_bytes()).hexdigest())
        else:
            snap[rel] = (0, "dir")
    return snap


def _make_runtime_doc(*, now_iso: str, hunger: float = 0.80, thirst: float = 0.78) -> dict[str, Any]:
    doc = br.initial_runtime(at=now_iso)
    doc["schema_version"] = br.SCHEMA_RUNTIME_V2
    doc["lived_needs"] = {
        "schema_version": "body.lived.needs.v1",
        "levels": {"hunger": hunger, "thirst": thirst, "toilet": 0.0},
        "rates": {"hunger": 0.08, "thirst": 0.12, "toilet": 0.07},
        "profile_ref": "test_profile_ref",
        "live_seconds": 0.0,
        "last_live_at": now_iso,
        "offline_skipped_seconds": 0.0,
    }
    return doc


def _seed_loop_root(root: Path, *, now_iso: str) -> Path:
    _write_json(root / "instance.json", {"schema": "nyairo.instance.v1", "id": "batch1-test"})
    (root / "phone").mkdir(parents=True, exist_ok=True)
    _write_json(root / "one-day" / "world-home" / "data" / "body" / "profile.json", br.build_profile())
    _write_json(
        root / "one-day" / "world-home" / "data" / "body" / "runtime.json",
        _make_runtime_doc(now_iso=now_iso, hunger=0.82, thirst=0.80),
    )
    return root


class TestLivedContext36BRouteTierFallback(unittest.TestCase):
    def _raw_intimacy_doc(self, *, status: str = "ACTIVE", policy_basis: str = "explicit_consent") -> dict[str, Any]:
        return {
            "gate": {
                "adult_confirmed": True,
                "feature_enabled": True,
                "deploy_tier_cap": "EXPLICIT",
                "user_scope_closed": False,
            },
            "permits": {
                "active_permit_id": "perm_1",
                "records": {
                    "perm_1": {
                        "state": "ACTIVE",
                        "tier_cap": "EXPLICIT",
                        "agreed_categories": ["kissing", "cuddling"],
                    }
                },
            },
            "partner_limits": {"preferred_tier": "EXPLICIT"},
            "router": {
                "default_route_id": "primary_safe_route",
                "routes": {
                    "primary_safe_route": {
                        "derived_max_tier": "SUGGESTIVE",
                        "status": status,
                        "policy_basis": policy_basis,
                    }
                },
            },
            "space": {"place": "卧室", "door_closed": True, "curtains_closed": True, "third_party_present": False},
        }

    def test_raw_disk_uses_derived_max_tier_and_clamps_suspended_or_no_basis(self) -> None:
        from datetime import datetime, timezone
        from components.phone import adult_intimacy_view as intimacy
        from tests.test_audit_route_probe import record_test_receipt

        raw = self._raw_intimacy_doc()
        legacy = raw["router"]["routes"]["primary_safe_route"]
        legacy.update(probe_at="2026-11-24T12:00:00Z", probe_results={"FADE_OUT": {"label": "ALLOWED"}})
        self.assertIn("生效呈现尺度=FADE_OUT", lcb._format_adult_intimacy_boundary(raw))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            now = datetime(2026, 11, 24, 12, tzinfo=timezone.utc)
            reference = record_test_receipt(root, "example", "primary_safe_route", "local", "model",
                                            now.isoformat(), {"FADE_OUT": {"label": "ALLOWED"}, "SUGGESTIVE": {"label": "ALLOWED"}})
            intimacy.apply_adult_intimacy_action(root, {
                "action": "register_render_route", "route_id": "primary_safe_route", "provider": "local", "model": "model",
                "adult_content_allowed": True, "policy_basis": "deployer_attested", "max_tier": "EXPLICIT", "probe_results": reference,
            }, now=now)
            raw["router"] = json.loads(intimacy.adult_intimacy_state_path(root).read_text())["router"]
            self.assertIn("生效呈现尺度=SUGGESTIVE", lcb._format_adult_intimacy_boundary(raw, now_dt=now))

        suspended_doc = self._raw_intimacy_doc(status="SUSPENDED")
        suspended_doc["router"]["routes"]["primary_safe_route"]["derived_max_tier"] = "EXPLICIT"
        self.assertIn("生效呈现尺度=FADE_OUT", lcb._format_adult_intimacy_boundary(suspended_doc))

        no_basis_doc = self._raw_intimacy_doc(policy_basis="none")
        no_basis_doc["router"]["routes"]["primary_safe_route"]["derived_max_tier"] = "EXPLICIT"
        self.assertIn("生效呈现尺度=FADE_OUT", lcb._format_adult_intimacy_boundary(no_basis_doc))


class TestV09EmotionalTensionScheduleUnification(unittest.TestCase):
    def test_zero_write_absent_and_unifies_obligations_offers_deadlines_busy(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "day"
            now_iso = "2026-11-23T12:15:00+08:00"
            now_dt = routine._parse_now(now_iso)

            self.assertEqual(routine._read_emotional_tension_obligations_zero_write(root, now_dt), [])
            self.assertFalse(root.exists())

            et_doc = {
                "schedule_domain": {
                    "obligations": [
                        {
                            "obligation_id": "ob_studio",
                            "weekdays": ["MON"],
                            "start_hhmm": "10:00",
                            "end_hhmm": "11:30",
                            "title_cn": "陶瓷工作室轮值",
                            "away_from_home": True,
                        },
                        {
                            "obligation_id": "ob_skip",
                            "weekdays": ["MON"],
                            "start_hhmm": "13:00",
                            "end_hhmm": "13:45",
                            "title_cn": "被跳过的例会",
                            "away_from_home": True,
                        },
                    ],
                    "occurrence_decisions": {
                        "ob_skip@2026-11-23T13:00": "skipped",
                    },
                    "schedule_offers": [
                        {
                            "offer_id": "off_book",
                            "date": "2026-11-23",
                            "start_hhmm": "14:00",
                            "end_hhmm": "15:00",
                            "title_cn": "书店新刊分享",
                            "away_from_home": True,
                        },
                        {
                            "offer_id": "off_pending",
                            "date": "2026-11-23",
                            "start_hhmm": "15:10",
                            "end_hhmm": "15:50",
                            "title_cn": "未接邀请",
                            "decision": "pending",
                        },
                    ],
                    "offer_decisions": {
                        "off_book": "accepted",
                    },
                    "deadlines": [
                        {
                            "deadline_id": "dl_draft",
                            "title_cn": "草稿终校",
                            "due_at": "2026-11-23T19:00:00+08:00",
                            "minutes": 60,
                            "status": "open",
                        }
                    ],
                },
                "busy_periods": [
                    {
                        "date": "2026-11-23",
                        "start_hhmm": "20:00",
                        "end_hhmm": "20:45",
                        "title_cn": "街区夜巡值班",
                    }
                ],
            }
            _write_json(root / "phone" / "emotional_tension.json", et_doc)
            before = _snapshot_tree(root)

            proj = routine.read_daily_living_projection(root, now_iso=now_iso)
            timeline_titles = [str(seg.get("title_cn") or "") for seg in proj.get("timeline_slots", [])]
            self.assertIn("陶瓷工作室轮值", timeline_titles)
            self.assertIn("书店新刊分享", timeline_titles)
            self.assertIn("草稿终校", timeline_titles)
            self.assertIn("街区夜巡值班", timeline_titles)
            self.assertNotIn("被跳过的例会", timeline_titles)
            self.assertNotIn("未接邀请", timeline_titles)

            state = routine._default_state(now_dt)
            ctx = routine._build_safe_llm_context(state, now_dt, root)
            ctx_titles = [str(b.get("title_cn") or "") for b in ctx.get("fixed_blocks", [])]
            for expected_title in ("陶瓷工作室轮值", "书店新刊分享", "草稿终校", "街区夜巡值班"):
                self.assertIn(expected_title, ctx_titles)
            self.assertNotIn("被跳过的例会", ctx_titles)
            self.assertNotIn("未接邀请", ctx_titles)
            self.assertEqual(before, _snapshot_tree(root))


class TestNyairoDayRealityGatewayHeartbeat(unittest.TestCase):
    def test_opt_in_zero_write_absent_and_respects_cooldown(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "day"
            fetch_calls: list[str] = []

            def fake_fetch(url: str) -> bytes:
                fetch_calls.append(url)
                if "geocoding-api.open-meteo.com" in url:
                    return json.dumps(
                        {"results": [{"name": "青岛", "latitude": 36.067, "longitude": 120.382}]}
                    ).encode("utf-8")
                if "open-meteo.com" in url:
                    return json.dumps(
                        {
                            "current": {
                                "temperature_2m": 13.0,
                                "weather_code": 61,
                                "precipitation": 0.8,
                                "wind_speed_10m": 12.0,
                            },
                            "daily": {
                                "temperature_2m_max": [16.0],
                                "temperature_2m_min": [9.0],
                                "precipitation_probability_max": [70],
                            },
                        }
                    ).encode("utf-8")
                return b'<rss version="2.0"><channel><item><title>Harbor Morning Note</title></item></channel></rss>'

            # Absent config -> None & zero writes / calls
            res_absent = nyairo_day._maybe_tick_v03_reality_gateway(
                root,
                "2026-11-24T10:00:00+08:00",
                fetcher_fn=fake_fetch,
            )
            self.assertIsNone(res_absent)
            self.assertEqual(fetch_calls, [])
            self.assertFalse(root.exists())

            # Disabled config -> None & zero writes / calls
            rgw.configure_reality_gateway(
                root,
                {"enabled": False, "weather_city": "青岛", "rss_cooldown_minutes": 30},
                now_iso="2026-11-24T09:50:00+08:00",
            )
            before_dis = _snapshot_tree(root)
            res_dis = nyairo_day._maybe_tick_v03_reality_gateway(
                root,
                "2026-11-24T10:00:00+08:00",
                fetcher_fn=fake_fetch,
            )
            self.assertIsNone(res_dis)
            self.assertEqual(fetch_calls, [])
            self.assertEqual(before_dis, _snapshot_tree(root))

            # Enable and add RSS feed at 10:00
            rgw.configure_reality_gateway(
                root,
                {"enabled": True, "weather_city": "青岛", "rss_cooldown_minutes": 30},
                now_iso="2026-11-24T09:55:00+08:00",
            )
            gw_rss = rgw.sync_rss_feed(
                root,
                {"feed_url": "https://example.org/rss.xml", "label_cn": "海风"},
                now_iso="2026-11-24T10:00:00+08:00",
                fetcher_fn=fake_fetch,
            )
            feed_id = gw_rss["rss_feeds"][0]["feed_id"]
            fetch_calls.clear()

            # Tick at 10:05 -> weather due, RSS inside cooldown
            res_1 = nyairo_day._maybe_tick_v03_reality_gateway(
                root,
                "2026-11-24T10:05:00+08:00",
                fetcher_fn=fake_fetch,
            )
            self.assertIsNotNone(res_1)
            self.assertEqual(res_1["synced_slices"], ["weather"])
            self.assertEqual(res_1["llm_calls"], 0)
            self.assertGreaterEqual(len(fetch_calls), 1)
            fetch_calls.clear()

            # Tick at 10:15 -> both inside 30m cooldown -> None & 0 network calls
            res_2 = nyairo_day._maybe_tick_v03_reality_gateway(
                root,
                "2026-11-24T10:15:00+08:00",
                fetcher_fn=fake_fetch,
            )
            self.assertIsNone(res_2)
            self.assertEqual(fetch_calls, [])

            # Tick at 10:40 -> both due -> weather + RSS both sync cleanly
            res_3 = nyairo_day._maybe_tick_v03_reality_gateway(
                root,
                "2026-11-24T10:40:00+08:00",
                fetcher_fn=fake_fetch,
            )
            self.assertIsNotNone(res_3)
            self.assertEqual(res_3["status"], "synced")
            self.assertIn("weather", res_3["synced_slices"])
            self.assertIn(feed_id, res_3["synced_slices"])


class TestDailyLoopKitchenConsumptionAndSomaticRelief(unittest.TestCase):
    def test_kitchen_pantry_cook_existing_dish_and_absent_fallback(self) -> None:
        now_iso = "2026-11-24T12:00:00+08:00"
        with tempfile.TemporaryDirectory() as tmp:
            # 1) Kitchen present with pantry stock -> cooks/consumes AND relieves somatic thirst & hunger
            root_k = _seed_loop_root(Path(tmp) / "with_kitchen", now_iso=now_iso)
            for iid, units in (("tea_leaves", 2), ("dried_noodles", 2)):
                c_res, _ = social_view.mutate_v03_embodied_social_view(
                    root_k,
                    {"action": "restock_pantry", "ingredient_id": iid, "units_added": units},
                    actor_side="subject",
                    now_iso=now_iso,
                )
                self.assertEqual(c_res, 200)

            res_drink = loop_bridge.settle_v02_v03_round_consequences(
                root_k,
                {
                    "action_kind": "WARM_HYDRATION",
                    "actor_side": "subject",
                    "effect_state": "APPLIED",
                    "receipt_ref": "rcpt_drink_pantry_1",
                    "operation_key": "op_drink_pantry_1",
                    "thirst_relief": 0.45,
                },
                now_iso=now_iso,
            )
            self.assertTrue(res_drink["settled"], res_drink)
            self.assertIn("v03_embodied_social", res_drink["slices_updated"])
            self.assertIn("body.somatic", res_drink["slices_updated"])
            self.assertEqual(res_drink["details"]["kitchen_consumption"]["source"], "cooked_from_pantry")
            self.assertTrue(res_drink["details"]["lived_needs_relief"]["applied"])

            rt_after_drink = json.loads(
                (root_k / "one-day" / "world-home" / "data" / "body" / "runtime.json").read_text(
                    encoding="utf-8"
                )
            )
            self.assertLess(rt_after_drink["lived_needs"]["levels"]["thirst"], 0.80)

            res_eat = loop_bridge.settle_v02_v03_round_consequences(
                root_k,
                {
                    "action_kind": "ACUTE_BODY_CARE_EAT",
                    "actor_side": "subject",
                    "effect_state": "APPLIED",
                    "receipt_ref": "rcpt_eat_pantry_1",
                    "operation_key": "op_eat_pantry_1",
                    "hunger_relief": 0.45,
                },
                now_iso=now_iso,
            )
            self.assertTrue(res_eat["settled"], res_eat)
            self.assertIn("v03_embodied_social", res_eat["slices_updated"])
            self.assertIn("body.somatic", res_eat["slices_updated"])
            self.assertEqual(res_eat["details"]["kitchen_consumption"]["source"], "cooked_from_pantry")
            self.assertTrue(res_eat["details"]["lived_needs_relief"]["applied"])

            rt_after_eat = json.loads(
                (root_k / "one-day" / "world-home" / "data" / "body" / "runtime.json").read_text(
                    encoding="utf-8"
                )
            )
            self.assertLess(rt_after_eat["lived_needs"]["levels"]["hunger"], 0.82)

            # 2) Pre-cooked edible dish exists -> consumes existing dish directly
            c_cook, _ = social_view.mutate_v03_embodied_social_view(
                root_k,
                {
                    "action": "cook_or_brew",
                    "title": "手擀汤面",
                    "serving_kind": "meal",
                    "ingredients_used": [{"ingredient_id": "dried_noodles", "units_used": 1}],
                    "portions": 2,
                    "operation_key": "op_precook_noodles",
                },
                actor_side="subject",
                now_iso="2026-11-24T12:05:00+08:00",
            )
            self.assertEqual(c_cook, 200)
            res_eat2 = loop_bridge.settle_v02_v03_round_consequences(
                root_k,
                {
                    "action_kind": "ACUTE_BODY_CARE_EAT",
                    "actor_side": "subject",
                    "effect_state": "APPLIED",
                    "receipt_ref": "rcpt_eat_existing_1",
                    "operation_key": "op_eat_existing_1",
                    "hunger_relief": 0.30,
                },
                now_iso="2026-11-24T12:10:00+08:00",
            )
            self.assertTrue(res_eat2["settled"], res_eat2)
            self.assertEqual(res_eat2["details"]["kitchen_consumption"]["source"], "existing_dish")

            # 3) Kitchen state absent -> falls back to direct somatic relief without creating kitchen file
            root_fb = _seed_loop_root(Path(tmp) / "no_kitchen", now_iso=now_iso)
            res_fb = loop_bridge.settle_v02_v03_round_consequences(
                root_fb,
                {
                    "action_kind": "ACUTE_BODY_CARE_EAT",
                    "actor_side": "subject",
                    "effect_state": "APPLIED",
                    "receipt_ref": "rcpt_eat_fb_1",
                    "operation_key": "op_eat_fb_1",
                    "hunger_relief": 0.45,
                },
                now_iso=now_iso,
            )
            self.assertTrue(res_fb["settled"], res_fb)
            self.assertNotIn("v03_embodied_social", res_fb["slices_updated"])
            self.assertIn("body.somatic", res_fb["slices_updated"])
            self.assertFalse(social_view.v03_embodied_social_state_path(root_fb).exists())


class TestGap05StipendLimitsAndErr08ClearanceUnits(unittest.TestCase):
    def test_rolling_30d_cap_and_nonwithdrawn_daily_count(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "day"
            # Accept 6 x 5000 = 30000 across separate days inside 30d window
            for day_idx in range(1, 7):
                day_iso = f"2026-11-{day_idx:02d}T10:00:00+08:00"
                c_off, r_off = eco_view.mutate_v03_ecology_view(
                    root,
                    {"action": "offer_stipend", "amount_cents": 5_000, "operation_key": f"cap_{day_idx}"},
                    actor_side="partner",
                    now_iso=day_iso,
                )
                self.assertEqual(c_off, 200)
                c_acc, _ = eco_view.mutate_v03_ecology_view(
                    root,
                    {"action": "decide_stipend", "escrow_id": r_off["receipt"]["escrow_id"], "decision": "accept"},
                    actor_side="subject",
                    now_iso=f"2026-11-{day_idx:02d}T10:15:00+08:00",
                )
                self.assertEqual(c_acc, 200)

            c_over, r_over = eco_view.mutate_v03_ecology_view(
                root,
                {"action": "offer_stipend", "amount_cents": 100},
                actor_side="partner",
                now_iso="2026-11-10T10:00:00+08:00",
            )
            self.assertEqual(c_over, 409)
            self.assertEqual(r_over["cap_kind"], "rolling_30d")

            # After 30 days pass since early November offers, rolling window clears
            c_after, _ = eco_view.mutate_v03_ecology_view(
                root,
                {"action": "offer_stipend", "amount_cents": 2_000},
                actor_side="partner",
                now_iso="2026-12-03T10:00:00+08:00",
            )
            self.assertEqual(c_after, 200)

        with tempfile.TemporaryDirectory() as tmp2:
            root2 = Path(tmp2) / "day_daily"
            # One offer offered then withdrawn must NOT count toward the 3-offer daily ceiling
            c_w0, r_w0 = eco_view.mutate_v03_ecology_view(
                root2,
                {"action": "offer_stipend", "amount_cents": 1_000, "operation_key": "w0"},
                actor_side="partner",
                now_iso="2026-11-24T09:00:00+08:00",
            )
            self.assertEqual(c_w0, 200)
            c_wd, _ = eco_view.mutate_v03_ecology_view(
                root2,
                {"action": "withdraw_stipend", "escrow_id": r_w0["receipt"]["escrow_id"]},
                actor_side="partner",
                now_iso="2026-11-24T09:05:00+08:00",
            )
            self.assertEqual(c_wd, 200)

            for i in range(1, 4):
                c_ok, _ = eco_view.mutate_v03_ecology_view(
                    root2,
                    {"action": "offer_stipend", "amount_cents": 1_000, "operation_key": f"d{i}"},
                    actor_side="partner",
                    now_iso=f"2026-11-24T1{i}:00:00+08:00",
                )
                self.assertEqual(c_ok, 200)

            c_4th, r_4th = eco_view.mutate_v03_ecology_view(
                root2,
                {"action": "offer_stipend", "amount_cents": 500, "operation_key": "d4"},
                actor_side="partner",
                now_iso="2026-11-24T14:00:00+08:00",
            )
            self.assertEqual(c_4th, 409)
            self.assertEqual(r_4th["cap_kind"], "daily")

    def test_24h_cooldown_any_amount_and_7d_consecutive_decline_ban(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "day"
            # Decline #1 on Nov 01
            _, r1 = eco_view.mutate_v03_ecology_view(
                root,
                {"action": "offer_stipend", "amount_cents": 2_000, "operation_key": "dec1"},
                actor_side="partner",
                now_iso="2026-11-01T10:00:00+08:00",
            )
            eco_view.mutate_v03_ecology_view(
                root,
                {"action": "decide_stipend", "escrow_id": r1["receipt"]["escrow_id"], "decision": "decline"},
                actor_side="subject",
                now_iso="2026-11-01T10:30:00+08:00",
            )

            # Re-offering SAME or DIFFERENT amount within 24h must return 409 decline_cooldown_24h
            for amt in (2_000, 1_200):
                c_cd, r_cd = eco_view.mutate_v03_ecology_view(
                    root,
                    {"action": "offer_stipend", "amount_cents": amt},
                    actor_side="partner",
                    now_iso="2026-11-01T12:30:00+08:00",
                )
                self.assertEqual(c_cd, 409)
                self.assertEqual(r_cd["cap_kind"], "decline_cooldown_24h")

            # After 24h passes -> allowed again
            # Decline #2 on Nov 03
            c2, r2 = eco_view.mutate_v03_ecology_view(
                root,
                {"action": "offer_stipend", "amount_cents": 1_500, "operation_key": "dec2"},
                actor_side="partner",
                now_iso="2026-11-03T10:00:00+08:00",
            )
            self.assertEqual(c2, 200)
            eco_view.mutate_v03_ecology_view(
                root,
                {"action": "decide_stipend", "escrow_id": r2["receipt"]["escrow_id"], "decision": "decline"},
                actor_side="subject",
                now_iso="2026-11-03T10:30:00+08:00",
            )

            # Accept resets consecutive decline streak
            c_acc_offer, r_acc_offer = eco_view.mutate_v03_ecology_view(
                root,
                {"action": "offer_stipend", "amount_cents": 1_000, "operation_key": "acc_reset"},
                actor_side="partner",
                now_iso="2026-11-05T10:00:00+08:00",
            )
            self.assertEqual(c_acc_offer, 200)
            eco_view.mutate_v03_ecology_view(
                root,
                {"action": "decide_stipend", "escrow_id": r_acc_offer["receipt"]["escrow_id"], "decision": "accept"},
                actor_side="subject",
                now_iso="2026-11-05T10:30:00+08:00",
            )

            # 3 fresh consecutive declines within 7 days (Nov 06, Nov 08, Nov 10)
            for idx, day_num in enumerate((6, 8, 10), start=1):
                c_i, r_i = eco_view.mutate_v03_ecology_view(
                    root,
                    {"action": "offer_stipend", "amount_cents": 1_000, "operation_key": f"streak_{idx}"},
                    actor_side="partner",
                    now_iso=f"2026-11-{day_num:02d}T12:00:00+08:00",
                )
                self.assertEqual(c_i, 200)
                eco_view.mutate_v03_ecology_view(
                    root,
                    {"action": "decide_stipend", "escrow_id": r_i["receipt"]["escrow_id"], "decision": "decline"},
                    actor_side="subject",
                    now_iso=f"2026-11-{day_num:02d}T12:30:00+08:00",
                )

            # At Nov 12 (>24h past Nov 10 decline, <7d ban) -> 409 decline_ban_7d
            c_ban, r_ban = eco_view.mutate_v03_ecology_view(
                root,
                {"action": "offer_stipend", "amount_cents": 800},
                actor_side="partner",
                now_iso="2026-11-12T12:00:00+08:00",
            )
            self.assertEqual(c_ban, 409)
            self.assertEqual(r_ban["cap_kind"], "decline_ban_7d")

            # After 7-day ban expires (Nov 18 >= 7 days after Nov 10 12:30) -> allowed
            c_unban, _ = eco_view.mutate_v03_ecology_view(
                root,
                {"action": "offer_stipend", "amount_cents": 800, "operation_key": "after_ban"},
                actor_side="partner",
                now_iso="2026-11-18T13:00:00+08:00",
            )
            self.assertEqual(c_unban, 200)

    def test_err08_body_health_clearance_rates_and_bridge_constants(self) -> None:
        self.assertEqual(body_health.CLEARANCE_RATES, {"rest": 0.55, "sleep_like": 0.85, "none": 0.35})
        self.assertEqual(eco_bridge.ROLLING_30D_STIPEND_CAP_CENTS, 30_000)
        self.assertEqual(eco_bridge.DAILY_STIPEND_MAX_OFFERS, 3)
        self.assertEqual(eco_bridge.DECLINE_BAN_THRESHOLD, 3)
        self.assertEqual(eco_bridge.DECLINE_BAN_WINDOW_DAYS, 7)
        self.assertEqual(eco_bridge.DECLINE_COOLDOWN_HOURS, 24)


if __name__ == "__main__":
    unittest.main()
