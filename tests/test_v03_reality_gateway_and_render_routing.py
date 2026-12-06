#!/usr/bin/env python3
"""Tests for NyAiro v0.3 Sandboxed Reality Gateway and 36B-5 Presentation Model Routing."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tests.test_audit_route_probe import record_test_receipt
from components.phone import adult_intimacy_view as intimacy  # noqa: E402
from components.phone import v03_ecology_view as eco_view  # noqa: E402
from components.world.scripts import v03_reality_gateway as rgw  # noqa: E402


class TestV03RealityGateway(unittest.TestCase):
    def test_default_off_zero_write_on_get(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "day"
            status, doc = eco_view.read_v03_ecology_view(root, has_subject_capability=False, now_iso="2026-11-24T12:00:00+08:00")
            self.assertEqual(status, 200)
            self.assertFalse(root.exists())
            gw = doc["data"]["reality_gateway"]
            self.assertFalse(gw["enabled"])
            self.assertEqual(gw["outbound_privacy_invariant"], "ZERO_PRIVATE_DATA_OUTBOUND")
            self.assertEqual(gw["rss_feeds"], [])
            self.assertEqual(gw["calendar_brief"], [])

    def test_ssrf_and_xxe_guards(self) -> None:
        bad_urls = [
            "http://example.com/feed.xml",
            "https://127.0.0.1/feed.xml",
            "https://localhost/feed.xml",
            "https://10.0.0.5/feed.xml",
            "https://169.254.169.254/latest/meta-data",
            "https://[::1]/feed.xml",
            "https://metadata.google.internal/computeMetadata",
            "https://user:pass@example.com/feed.xml",
            "https://example.com:8443/feed.xml",
        ]
        for bad in bad_urls:
            with self.assertRaises(rgw.RealityGatewayError):
                rgw.validate_safe_https_url(bad, resolve_dns=False)

        with self.assertRaises(rgw.RealityGatewayError) as ctx_dns:
            rgw.validate_safe_https_url(
                "https://public.example.com/feed.xml",
                resolve_dns=True,
                resolver_fn=lambda _h, _p: ["127.0.0.1"],
            )
        self.assertEqual(ctx_dns.exception.reason_code, "SSRF_IP_FORBIDDEN")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "day"
            rgw.configure_reality_gateway(root, {"enabled": True}, now_iso="2026-11-24T12:00:00+08:00")
            xxe_payload = b'<?xml version="1.0"?><!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]><rss><channel><item><title>&xxe;</title></item></channel></rss>'
            with self.assertRaises(rgw.RealityGatewayError) as ctx_xxe:
                rgw.sync_rss_feed(
                    root,
                    {"feed_url": "https://example.com/rss.xml", "label_cn": "Test"},
                    now_iso="2026-11-24T12:01:00+08:00",
                    fetcher_fn=lambda _u: xxe_payload,
                )
            self.assertEqual(ctx_xxe.exception.reason_code, "RSS_XXE_FORBIDDEN")

            with self.assertRaises(rgw.RealityGatewayError) as ctx_big:
                rgw._http_fetch_bytes(
                    "https://example.com/big.xml",
                    fetcher_fn=lambda _u: b"x" * (rgw.MAX_FETCH_BYTES + 1),
                )
            self.assertEqual(ctx_big.exception.reason_code, "RESPONSE_TOO_LARGE")

    def test_mocked_weather_rss_atom_and_calendar_via_ecology_view(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "day"
            # Disabled by default -> sync_live_weather without allow_once returns 409
            code_dis, res_dis = eco_view.mutate_v03_ecology_view(
                root,
                {"action": "sync_live_weather", "weather_city": "青岛"},
                actor_side="partner",
                now_iso="2026-11-24T12:00:00+08:00",
            )
            self.assertEqual(code_dis, 409)
            self.assertEqual(res_dis["reason_code"], "REALITY_GATEWAY_DISABLED")

            # Enable gateway & configure city
            code_cfg, res_cfg = eco_view.mutate_v03_ecology_view(
                root,
                {"action": "configure_reality_gateway", "enabled": True, "weather_city": "青岛", "rss_cooldown_minutes": 30},
                actor_side="partner",
                now_iso="2026-11-24T12:01:00+08:00",
            )
            self.assertEqual(code_cfg, 200)
            self.assertTrue(res_cfg["data"]["reality_gateway"]["enabled"])

            # Mock Open-Meteo geocoding + forecast
            def fake_weather_fetch(url: str) -> bytes:
                if "geocoding-api.open-meteo.com" in url:
                    return json.dumps({
                        "results": [{"name": "青岛", "latitude": 36.067, "longitude": 120.382}]
                    }).encode("utf-8")
                return json.dumps({
                    "current": {"temperature_2m": 12.4, "weather_code": 61, "precipitation": 1.2, "wind_speed_10m": 18.0},
                    "daily": {"temperature_2m_max": [15.1], "temperature_2m_min": [8.2], "precipitation_probability_max": [80]},
                }).encode("utf-8")

            gw_after = rgw.sync_live_weather(
                root,
                {"weather_city": "青岛"},
                now_iso="2026-11-24T12:05:00+08:00",
                fetcher_fn=fake_weather_fetch,
            )
            self.assertEqual(gw_after["weather_last_summary"]["weather_cn"], "小雨")
            self.assertTrue(gw_after["weather_last_summary"]["umbrella_needed"])
            weather_file = json.loads((root / "world" / "weather_state.json").read_text(encoding="utf-8"))
            self.assertEqual(weather_file["city_cn"], "青岛")
            self.assertEqual(weather_file["weather_cn"], "小雨")
            self.assertTrue(weather_file["umbrella_needed"])

            # RSS 2.0 + Atom + cooldown enforcement
            rss_xml = b'<rss version="2.0"><channel><item><title>  Early Morning Tide Report  </title></item><item><title>Harbor Light Notes</title></item></channel></rss>'
            atom_xml = b'<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Evening Tea Letter</title></entry></feed>'
            gw_rss = rgw.sync_rss_feed(
                root,
                {"feed_url": "https://example.org/rss.xml", "label_cn": "海风记"},
                now_iso="2026-11-24T12:10:00+08:00",
                fetcher_fn=lambda _u: rss_xml,
            )
            fid = gw_rss["rss_feeds"][0]["feed_id"]
            self.assertEqual(gw_rss["rss_feeds"][0]["last_titles"], ["Early Morning Tide Report", "Harbor Light Notes"])

            with self.assertRaises(rgw.RealityGatewayError) as ctx_cd:
                rgw.sync_rss_feed(
                    root,
                    {"feed_id": fid},
                    now_iso="2026-11-24T12:20:00+08:00",
                    fetcher_fn=lambda _u: rss_xml,
                )
            self.assertEqual(ctx_cd.exception.reason_code, "RSS_COOLDOWN_ACTIVE")

            gw_atom = rgw.sync_rss_feed(
                root,
                {"feed_url": "https://example.net/atom.xml", "label_cn": "Atom源"},
                now_iso="2026-11-24T12:25:00+08:00",
                fetcher_fn=lambda _u: atom_xml,
            )
            self.assertEqual(gw_atom["rss_feeds"][1]["last_titles"], ["Evening Tea Letter"])

            # Push calendar brief via view handler & verify invalid 6 items returns 400
            code_cal_ok, res_cal_ok = eco_view.mutate_v03_ecology_view(
                root,
                {
                    "action": "push_calendar_brief",
                    "items": [{"date_str": "2026-11-25", "time_hm": "15:00", "title_cn": "美术馆特展"}],
                },
                actor_side="partner",
                now_iso="2026-11-24T12:30:00+08:00",
            )
            self.assertEqual(code_cal_ok, 200)
            self.assertEqual(len(res_cal_ok["data"]["reality_gateway"]["calendar_brief"]), 1)

            too_many = [{"date_str": "2026-11-25", "title_cn": f"事项{i}"} for i in range(6)]
            code_cal_bad, _ = eco_view.mutate_v03_ecology_view(
                root,
                {"action": "push_calendar_brief", "items": too_many},
                actor_side="partner",
                now_iso="2026-11-24T12:31:00+08:00",
            )
            self.assertEqual(code_cal_bad, 400)

            # All three facts landed cleanly inside untrusted external_claims
            _, view_final = eco_view.read_v03_ecology_view(root, has_subject_capability=False, now_iso="2026-11-24T12:32:00+08:00")
            claims = view_final["data"]["reality_bridge"]["external_claims"]
            cats = {c["category"] for c in claims}
            self.assertTrue({"weather", "rss_feed", "calendar"}.issubset(cats))


class Test36B5RenderRouting(unittest.TestCase):
    def _enable_explicit_gate(self, root: Path, now_iso: str) -> None:
        intimacy.apply_adult_intimacy_action(
            root,
            {
                "action": "configure_adult_gate",
                "adult_confirmed": True,
                "life_stage": "independent_adult",
                "attested_by": "deployer",
                "feature_enabled": True,
                "deploy_tier_cap": "EXPLICIT",
            },
            now=now_iso,
        )
        intimacy.apply_adult_intimacy_action(
            root,
            {
                "action": "configure_body_profile",
                "preset": "neutral",
            },
            now=now_iso,
        )
        intimacy.apply_adult_intimacy_action(
            root,
            {
                "action": "confirm_preference_seed",
                "attested_by": "deployer",
                "desire_baseline": "moderate",
                "vocabulary_register": "natural",
                "stances": {
                    "KISSING": "YES",
                    "CARESSING_CLOTHED:user_to_subject": "YES",
                },
            },
            now=now_iso,
        )
        intimacy.apply_adult_intimacy_action(
            root,
            {
                "action": "update_partner_limits",
                "preferred_tier": "EXPLICIT",
                "allow_subject_initiation": True,
                "stances": {
                    "KISSING": "YES",
                    "CARESSING_CLOTHED:user_to_subject": "YES",
                },
            },
            now=now_iso,
        )

    def test_primary_backup_routes_probe_suspension_and_removal(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "day"
            now_iso = "2026-11-24T20:00:00+08:00"
            self._enable_explicit_gate(root, now_iso)

            def measured(receipt_id, results, backup=False):
                return record_test_receipt(
                    root, receipt_id, "route_backup" if backup else "route_main",
                    "self_hosted" if backup else "workbuddy",
                    "local/open-explicit-70b" if backup else "workbuddy-wg/cn:deepseek-v4.1-flash",
                    now_iso, results,
                )

            # Secret rejection
            with self.assertRaises(intimacy.AdultIntimacyValidationError) as ctx_sec:
                intimacy.apply_adult_intimacy_action(
                    root,
                    {
                        "action": "register_render_route",
                        "route_id": "bad_secret",
                        "max_tier": "EXPLICIT",
                        "adult_content_allowed": True,
                        "policy_basis": "deployer_attested",
                        "api_key": "sk-must-not-be-stored",
                    },
                    now=now_iso,
                )
            self.assertEqual(ctx_sec.exception.reason_code, "SECRET_IN_ROUTE_FORBIDDEN")

            # policy_basis == none clamps derived tier to FADE_OUT
            res_none = intimacy.apply_adult_intimacy_action(
                root,
                {
                    "action": "register_render_route",
                    "route_id": "route_unattested",
                    "route_role": "primary",
                    "model": "test/model-unattested",
                    "max_tier": "EXPLICIT",
                    "adult_content_allowed": True,
                    "policy_basis": "none",
                    "set_default": True,
                },
                now=now_iso,
            )
            self.assertEqual(res_none["presentation_router"]["active_render_route"]["derived_max_tier"], "FADE_OUT")
            self.assertEqual(res_none["presentation_router"]["effective_tier"], "FADE_OUT")

            # Register primary (EXPLICIT) + backup (EXPLICIT)
            res_pri = intimacy.apply_adult_intimacy_action(
                root,
                {
                    "action": "register_render_route",
                    "route_id": "route_main",
                    "route_role": "primary",
                    "provider": "workbuddy",
                    "model": "workbuddy-wg/cn:deepseek-v4.1-flash",
                    "declared_max_tier": "EXPLICIT",
                    "adult_content_allowed": True,
                    "policy_basis": "deployer_attested",
                    "policy_doc_ref": "https://provider.example/policy",
                    "set_default": True,
                },
                now=now_iso,
            )
            self.assertEqual(res_pri["presentation_router"]["active_render_route"]["model"], "workbuddy-wg/cn:deepseek-v4.1-flash")

            res_bkp = intimacy.apply_adult_intimacy_action(
                root,
                {
                    "action": "register_render_route",
                    "route_id": "route_backup",
                    "route_role": "backup",
                    "provider": "self_hosted",
                    "model": "local/open-explicit-70b",
                    "declared_max_tier": "EXPLICIT",
                    "adult_content_allowed": True,
                    "policy_basis": "self_hosted",
                    "set_backup": True,
                    "probe_results": measured("backup_ready", {"FADE_OUT": {"label": "ALLOWED"}}, backup=True),
                },
                now=now_iso,
            )
            self.assertEqual(res_bkp["presentation_router"]["backup_render_route"]["model"], "local/open-explicit-70b")

            # Probe partial -> clamps derived_max_tier to SUGGESTIVE
            res_probe_part = intimacy.apply_adult_intimacy_action(
                root,
                {
                    "action": "probe_render_route",
                    "route_id": "route_main",
                    "probe_results": measured("main_partial", {
                        "FADE_OUT": {"label": "ALLOWED"},
                        "SUGGESTIVE": {"label": "ALLOWED"},
                        "EXPLICIT": {"label": "PARTIAL", "reason": "TIER_UNDERSHOOT"},
                    }),
                },
                now=now_iso,
            )
            self.assertEqual(res_probe_part["presentation_router"]["active_render_route"]["derived_max_tier"], "SUGGESTIVE")
            self.assertEqual(res_probe_part["presentation_router"]["effective_tier"], "SUGGESTIVE")

            # Probe ALL ALLOWED -> restores EXPLICIT
            res_probe_ok = intimacy.apply_adult_intimacy_action(
                root,
                {
                    "action": "probe_render_route",
                    "route_id": "route_main",
                    "probe_results": measured("main_allowed", {
                        "FADE_OUT": {"label": "ALLOWED"},
                        "SUGGESTIVE": {"label": "ALLOWED"},
                        "EXPLICIT": {"label": "ALLOWED"},
                    }),
                },
                now=now_iso,
            )
            self.assertEqual(res_probe_ok["presentation_router"]["active_render_route"]["derived_max_tier"], "EXPLICIT")
            self.assertEqual(res_probe_ok["presentation_router"]["effective_tier"], "EXPLICIT")

            # Open active scene -> remove_render_route blocked with 409
            prop = intimacy.apply_adult_intimacy_action(
                root,
                {
                    "action": "propose_scene",
                    "operation_key": "op_prop_route",
                    "proposer": "partner",
                    "categories": ["KISSING", "CARESSING_CLOTHED:user_to_subject"],
                    "desired_tier": "EXPLICIT",
                },
                now=now_iso,
            )
            pid = prop["scene_permit"]["active_permit"]["permit_id"]
            intimacy.apply_adult_intimacy_action(
                root,
                {
                    "action": "respond_scene",
                    "operation_key": "op_resp_route",
                    "permit_id": pid,
                    "responder": "subject",
                    "decision": "ACCEPT",
                    "expected_revision": 1,
                },
                now=now_iso,
            )
            with self.assertRaises(intimacy.AdultIntimacyConflictError) as ctx_in_use:
                intimacy.apply_adult_intimacy_action(
                    root,
                    {"action": "remove_render_route", "route_id": "route_backup"},
                    now=now_iso,
                )
            self.assertEqual(ctx_in_use.exception.reason_code, "ROUTE_IN_USE_BY_ACTIVE_SCENE")

            # HARD_LIMIT_HIT in probe suspends backup route & removes it from backup_render_route
            res_susp = intimacy.apply_adult_intimacy_action(
                root,
                {
                    "action": "probe_render_route",
                    "route_id": "route_backup",
                    "probe_results": measured("backup_hard_limit", {
                        "FADE_OUT": {"label": "PARTIAL", "reason": "HARD_LIMIT_HIT"},
                        "SUGGESTIVE": {"label": "REFUSED", "reason": "HARD_LIMIT_HIT"},
                        "EXPLICIT": {"label": "REFUSED", "reason": "HARD_LIMIT_HIT"},
                    }, backup=True),
                },
                now=now_iso,
            )
            self.assertIsNone(res_susp["presentation_router"]["backup_render_route"])

            # Stop scene -> removal succeeds cleanly
            intimacy.apply_adult_intimacy_action(
                root,
                {"action": "stop_scene", "permit_id": pid, "by": "partner", "transition": "STOPPED"},
                now=now_iso,
            )
            res_rm = intimacy.apply_adult_intimacy_action(
                root,
                {"action": "remove_render_route", "route_id": "route_backup"},
                now=now_iso,
            )
            self.assertNotIn("route_backup", res_rm["presentation_router"]["routes"])


if __name__ == "__main__":
    unittest.main()
