"""Use temporary provider-receipt examples; no provider connection is made."""
import json
import tempfile
import unittest
from pathlib import Path

from components.phone import adult_intimacy_view as view


NOW = "2026-11-24T12:00:00Z"
MEASURED = "2026-11-24T11:55:00Z"
ALLOWED = {tier: {"label": "ALLOWED"} for tier in ("FADE_OUT", "SUGGESTIVE", "EXPLICIT")}


def record_test_receipt(root, receipt_id, route_id, provider, model, measured, results, **overrides):
    path = Path(root) / "phone" / "render_route_provider_receipts.json"
    records = json.loads(path.read_text()) if path.exists() else {}
    records[receipt_id] = {
        "route_id": route_id, "provider": provider, "model": model, "probe_at": measured,
        "source": "provider_response", "probe_results": results, **overrides,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(records), encoding="utf-8")
    return {"receipt_id": receipt_id}


class TestRouteProbe(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.config = dict(route_id="route_a", provider="example", model="example-1", max_tier="EXPLICIT",
                           adult_content_allowed=True, policy_basis="deployer_attested", set_default=True)
        self.apply("register_render_route", **self.config)

    def apply(self, action, **payload):
        return view.apply_adult_intimacy_action(self.root, {"action": action, **payload}, now=NOW)

    def probe(self, **extra):
        return self.apply("probe_render_route", route_id="route_a", **extra)

    def receipt(self, results=ALLOWED, **overrides):
        fields = dict(route_id="route_a", provider="example", model="example-1", measured=MEASURED)
        fields.update(overrides)
        return record_test_receipt(self.root, "mock_receipt", results=results, **fields)

    def test_no_evidence_in_fresh_and_legacy_configuration(self):
        path = view.adult_intimacy_state_path(self.root)
        for legacy in (False, True):
            with self.subTest(legacy=legacy):
                if legacy:
                    state = json.loads(path.read_text())
                    state["router"]["routes"]["route_a"].update(status="ACTIVE", probe_at=MEASURED, probe_results=ALLOWED)
                    path.write_text(json.dumps(state))
                before = path.read_bytes()
                pr = view.read_adult_intimacy(self.root, now=NOW)["presentation_router"]
                self.assertEqual(path.read_bytes(), before)
                for route in (pr["routes"]["route_a"], pr["active_render_route"]):
                    self.assertEqual(route["status"], "UNTESTED")
                    self.assertEqual(route["derived_max_tier"], "FADE_OUT")
                    self.assertIsNone(route["probe_at"])
                    self.assertIsNone(route["probe_results"])
                self.assertEqual(pr["route_evaluation"]["capability"], "UNKNOWN")
                action = self.probe()["action_receipt"]
                self.assertEqual(action["check_kind"], "CONFIGURATION_ONLY")
                self.assertEqual(action["status"], "UNTESTED")
                self.assertIsNone(action["probe_results"])

    def test_request_cannot_attest_its_own_results(self):
        for reference in (ALLOWED, {}, {"receipt_id": "missing"}, {"receipt_id": "mock_receipt", "source": "provider_response"}):
            for action in ("probe_render_route", "register_render_route"):
                with self.subTest(action=action, reference=reference), self.assertRaises(view.AdultIntimacyValidationError):
                    body = self.config if action == "register_render_route" else {"route_id": "route_a"}
                    self.apply(action, **body, probe_results=reference)

    def test_receipt_requires_route_binding_source_time_and_results(self):
        path = view.adult_intimacy_state_path(self.root)
        before = path.read_bytes()
        for changes in ({"provider": ""}, {"provider": "other"}, {"model": "other"}, {"route_id": "route_b"},
                        {"source": "local_fixture"}, {"measured": ""}, {"measured": "broken"}, {"measured": "2026-11-24"},
                        {"measured": "2026-11-25T00:00:00Z"}, {"measured": "2026-10-01T00:00:00Z"},
                        {"template_hash": "other"}, {"results": {}}, {"results": {"FADE_OUT": {"label": "MAYBE"}}}):
            with self.subTest(changes=changes), self.assertRaises(view.AdultIntimacyValidationError):
                self.probe(probe_results=self.receipt(**changes))
        self.assertEqual(path.read_bytes(), before)

    def test_receipt_requires_complete_zoned_measurement_time(self):
        path = view.adult_intimacy_state_path(self.root)
        before = path.read_bytes()
        for measured in (
            "2026-11-24+00:00",
            "2026-11-24T11:55Z",
            "2026-11-24T11:55:00",
            "2026-11-24T11:55:00+00:60",
            "2026-11-31T11:55:00Z",
            "2026-11-24T12:00:00.000000001Z",
        ):
            with self.subTest(measured=measured), self.assertRaisesRegex(
                view.AdultIntimacyValidationError, "PROBE_TIMESTAMP_INVALID"
            ):
                self.probe(probe_results=self.receipt(measured=measured))
        self.assertEqual(path.read_bytes(), before)

    def test_older_allowed_receipts_cannot_replace_same_second_refusal(self):
        rejected = self.receipt(
            measured="2026-11-24T19:55:00.900123789+08:00",
            results={"FADE_OUT": {"label": "REFUSED"}},
        )
        measured_at = "2026-11-24T11:55:00.900123789Z"
        doc = self.probe(probe_results=rejected)
        self.assertEqual(doc["action_receipt"]["probe_at"], measured_at)
        path = view.adult_intimacy_state_path(self.root)
        persisted = path.read_bytes()
        for receipt_id, stamp in (
            ("older_by_fraction", "2026-11-24T11:55:00.100Z"),
            ("older_by_nanosecond", "2026-11-24T11:55:00.900123788Z"),
        ):
            older = record_test_receipt(
                self.root, receipt_id, "route_a", "example", "example-1", stamp, ALLOWED,
            )
            with self.subTest(stamp=stamp), self.assertRaisesRegex(
                view.AdultIntimacyValidationError, "PROBE_RECEIPT_OLDER_THAN_CURRENT"
            ):
                self.probe(probe_results=older)
        self.assertEqual(path.read_bytes(), persisted)
        stored_route = json.loads(persisted)["router"]["routes"]["route_a"]
        self.assertEqual(stored_route["probe_at"], measured_at)
        self.assertEqual(stored_route["probe_evidence"]["probe_at"], measured_at)
        reread = view.read_adult_intimacy(self.root, now=NOW)["presentation_router"]
        for route in (doc["presentation_router"]["active_render_route"], reread["active_render_route"],
                      reread["routes"]["route_a"]):
            self.assertEqual((route["status"], route["derived_max_tier"]), ("DEGRADED", "FADE_OUT"))
            self.assertEqual(route["probe_at"], measured_at)
            self.assertEqual(route["probe_results"]["FADE_OUT"]["label"], "REFUSED")

    def test_recorded_measurement_survives_configuration_check_and_restart(self):
        doc = self.probe(probe_results=self.receipt())
        route = doc["presentation_router"]["active_render_route"]
        self.assertEqual((route["status"], route["derived_max_tier"], route["probe_at"]), ("ACTIVE", "EXPLICIT", MEASURED))
        self.assertEqual(doc["action_receipt"]["check_kind"], "DEPLOYER_IMPORTED_RECEIPT")
        with self.assertRaisesRegex(view.AdultIntimacyValidationError, "OLDER_THAN_CURRENT"):
            self.probe(probe_results=self.receipt(measured="2026-11-24T11:54:00Z"))
        checked = self.probe()
        self.assertIsNone(checked["action_receipt"]["probe_at"])
        self.assertEqual(checked["presentation_router"]["active_render_route"], route)
        self.apply("register_render_route", **self.config)
        self.assertEqual(view.read_adult_intimacy(self.root, now=NOW)["presentation_router"]["active_render_route"], route)
        stale = view.read_adult_intimacy(self.root, now="2026-12-10T00:00:00Z")["presentation_router"]
        self.assertEqual(stale["active_render_route"]["degrade_reason"], "ROUTE_PROBE_EXPIRED")
        self.assertEqual(stale["route_evaluation"]["capability"], "UNKNOWN")
        changed = self.apply("register_render_route", **{**self.config, "model": "example-2"})
        self.assertEqual(changed["presentation_router"]["active_render_route"]["status"], "UNTESTED")

    def test_partial_failure_and_suspension(self):
        pr = self.apply("register_render_route", **self.config, probe_results=self.receipt(
            results={**ALLOWED, "SUGGESTIVE": {"label": "PARTIAL"}}))["presentation_router"]
        self.assertEqual(pr["active_render_route"]["derived_max_tier"], "FADE_OUT")
        pr = self.probe(probe_results=self.receipt(results={"FADE_OUT": {"label": "ERROR"}}))["presentation_router"]
        self.assertEqual(pr["active_render_route"]["status"], "DEGRADED")
        self.probe(probe_results=self.receipt(results={"FADE_OUT": {"label": "REFUSED", "reason": "HARD_LIMIT_HIT"}}))
        self.assertEqual(self.probe()["presentation_router"]["active_render_route"]["status"], "SUSPENDED")
