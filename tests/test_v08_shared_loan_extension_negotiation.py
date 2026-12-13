#!/usr/bin/env python3
"""Controlled shared-loan choices on temporary roots, never natural model decisions."""
from __future__ import annotations

import copy
import json
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
for entry in (ROOT, ROOT / "components/life/scripts", ROOT / "components/world/scripts"):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

import v02_v03_daily_loop_bridge as bridge
from components.phone.v04_neighborhood_view import mutate_v04_neighborhood_view, read_v04_neighborhood_view
from components.world.scripts import v04_neighborhood_living as owner
from components.world.scripts import v08_universal_matter as matter

START = "2026-12-12T10:00:00+08:00"
ASK = "2026-12-12T12:00:00+08:00"
ANSWER = "2026-12-12T13:00:00+08:00"
CONFIGS = (("folding_gauge", "折叠量规", "measuring_tool", ["length"], 6),
           ("clip_bundle", "一束彩色夹子", "fastener", [], 8))

# A new interpreter reconstructs the owner/phone/matter/ordinary daily bridge
# from the same disk root.  It neither starts a service nor contacts a model.
RESTART = """
import json, sys
from pathlib import Path
from unittest.mock import patch
repo, root, item, request_id, response = sys.argv[1:]
sys.path[:0] = [repo, str(Path(repo) / 'components/life/scripts'), str(Path(repo) / 'components/world/scripts')]
with patch('socket.socket', side_effect=AssertionError('network forbidden')):
    import v02_v03_daily_loop_bridge as bridge
    from components.phone.v04_neighborhood_view import read_v04_neighborhood_view, mutate_v04_neighborhood_view
    from components.world.scripts import v08_universal_matter as matter
    code, before = read_v04_neighborhood_view(root, now_iso='2026-12-12T13:00:00+08:00')
    collected = bridge.collect_v02_v03_loop_candidates(root, now_iso='2026-12-12T13:00:00+08:00')
    pending_candidates = [d for d in collected['descriptors'].values() if d.get('action_family') == 'request_neighborhood_loan_extension' and d.get('v04_payload', {}).get('item_id') == item]
    code, result = mutate_v04_neighborhood_view(root, {'action': 'shared_shelf_loan', 'operation': 'respond_extension', 'item_id': item, 'request_id': request_id, 'response': response, 'operation_key': 'restart-answer-' + item}, actor_side='partner', now_iso='2026-12-12T13:00:00+08:00')
    mirror = matter.read_loan_mirror_zero_write(root, item_id=item)
    print(json.dumps({'before': before['shared_shelf']['items_by_id'][item], 'candidates': pending_candidates, 'code': code, 'result': result, 'mirror': mirror}))
"""


class SharedLoanExtensionNegotiationTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix="shared-extension-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "world").mkdir()
        (self.root / "phone").mkdir()
        self.addCleanup(patch.stopall)
        patch("socket.socket", side_effect=AssertionError("network forbidden")).start()
        state = owner.default_state()
        template = next(iter(state["public_life"]["shared_shelf"]["items"].values()))
        state["public_life"]["shared_shelf"]["items"] = {
            item_id: {**copy.deepcopy(template), "item_id": item_id, "name": label,
                      "category": category, "measure_kinds": kinds}
            for item_id, label, category, kinds, _hours in CONFIGS
        }
        owner.save_state_atomic(self.root, state)
        matter.compose_open_act(self.root, {"intent_cn": "挪开桌上的画笔", "steps": [
            {"op": "PLACE_OR_MOVE", "object_id": "pen_01", "target_parent_id": "home_staging_corner"}
        ]}, now_iso=START)
        self.walk("street_corner", "2026-12-12T10:01:00+08:00", "2026-12-12T10:20:00+08:00")

    def command(self, item: str, operation: str, *, actor: str = "subject", now: str = ASK, **fields):
        return mutate_v04_neighborhood_view(self.root, {
            "action": "shared_shelf_loan", "item_id": item, "operation": operation, **fields
        }, actor_side=actor, now_iso=now)

    def walk(self, place: str, depart: str, arrive: str, carry: list[str] | None = None) -> None:
        payload = {"action": "start_journey", "target_place": place}
        if carry:
            payload["carry_item_ids"] = carry
        code, body = mutate_v04_neighborhood_view(self.root, payload, actor_side="subject", now_iso=depart)
        self.assertEqual(code, 200, body)
        code, body = mutate_v04_neighborhood_view(self.root, {
            "action": "advance_or_turnback_journey", "operation": "advance"
        }, actor_side="subject", now_iso=arrive)
        self.assertEqual(code, 200, body)
        self.assertEqual(body["journey"]["current_place_id"], place)

    def borrow(self, config=CONFIGS[0]) -> str:
        item, _label, _category, _kinds, hours = config
        code, body = self.command(item, "borrow", now="2026-12-12T10:21:00+08:00",
                                  loan_hours=hours, operation_key="borrow-" + item)
        self.assertEqual(code, 200, body)
        return item

    def row(self, item: str, *, subject: bool = False, now: str = ASK) -> dict:
        code, doc = read_v04_neighborhood_view(self.root, has_subject_capability=subject, now_iso=now)
        self.assertEqual(code, 200, doc)
        return doc["shared_shelf"]["items_by_id"][item]

    def files(self) -> dict:
        return {str(p.relative_to(self.root)): (p.read_bytes(), p.stat().st_mtime_ns)
                for p in self.root.rglob("*") if p.is_file()}

    def affection_files(self) -> dict:
        # Includes absence: a request must not create an affect/relationship
        # record either.  Existing records from walks/ticks are kept byte-exact.
        return {name: value for name, value in self.files().items()
                if "affect" in name or "relationship" in name}

    def matter_file(self) -> tuple:
        path = matter.state_path(self.root)
        return path.read_bytes(), path.stat().st_mtime_ns

    def custody(self, item: str) -> dict:
        obj = matter.read_loan_mirror_zero_write(self.root, item_id=item)
        self.assertIsNotNone(obj)
        return {key: copy.deepcopy(value) for key, value in obj.items() if key != "loan_meta"}

    def candidate(self, item: str) -> tuple[dict, dict]:
        before = self.files()
        collected = bridge.collect_v02_v03_loop_candidates(self.root, now_iso=ASK)
        self.assertEqual(self.files(), before, "ordinary collection is zero-write")
        choices = [d for d in collected["descriptors"].values()
                   if d.get("action_family") == "request_neighborhood_loan_extension"
                   and d.get("v04_payload", {}).get("item_id") == item]
        self.assertEqual(len(choices), 1, collected["descriptors"])
        self.assertIn("request_neighborhood_loan_extension", bridge.V04_ACTION_FAMILIES_SELECTABLE)
        choice = choices[0]
        self.assertFalse(choice["requires_outing"])
        self.assertEqual(choice["v04_payload"]["operation"], "request_extension")
        # The ordinary selectable output, not just an unused descriptor.
        refs = {str(c.get("source_ref") or "") for c in collected["candidates"]}
        self.assertIn(choice["source_ref"], refs)
        return collected, choice

    def choose(self, item: str) -> tuple[dict, dict]:
        collected, choice = self.candidate(item)
        before = self.files()
        event = bridge.v02_v03_round_event_for_selected_candidate(
            collected, choice["source_ref"], now_iso=ASK, decision_id="controlled-request-" + item)
        self.assertIsNotNone(event)
        self.assertEqual(self.files(), before, "describing a choice does not submit it")
        settled = bridge.settle_v02_v03_round_consequences(self.root, event, now_iso=ASK)
        self.assertTrue(settled.get("settled"), settled)
        self.assertEqual(settled["llm_calls"], 0)
        return self.row(item), event

    def assert_read_only(self, item: str, state: str) -> None:
        before = self.files()
        for subject in (False, True):
            row = self.row(item, subject=subject)
            self.assertEqual(row["extension_status"], state)
            self.assertEqual(row["can_respond_extension"], state == "pending" and not subject)
        matter.read_matter_space_view(self.root, now_iso=ASK)
        self.assertEqual(self.files(), before)

    def test_two_configurations_candidate_request_restart_accept_and_decline(self) -> None:
        for config, response in zip(CONFIGS, ("accept", "decline")):
            with self.subTest(item=config[0], response=response):
                item = self.borrow(config)
                original = self.row(item)
                custody = self.custody(item)
                physical = self.matter_file()
                self.candidate(item)
                self.assert_read_only(item, "not_requested")
                for now in ("2026-12-12T11:00:00+08:00", ASK):
                    tick = bridge.run_v02_v03_daily_tick(self.root, now_iso=now)
                    self.assertEqual(tick["llm_calls"], 0)
                    self.assertIsNone(self.row(item)["extension_request"])
                    self.assertEqual(self.row(item)["due_at"], original["due_at"])
                    self.assertEqual(self.custody(item), custody)
                affection = self.affection_files()
                pending, event = self.choose(item)
                self.assertEqual(self.affection_files(), affection)
                self.assertEqual(pending["extension_status"], "pending")
                self.assertEqual(pending["due_at"], original["due_at"])
                self.assertEqual(pending["extension_count"], original["extension_count"])
                self.assertEqual(pending["holder"], original["holder"])
                self.assertEqual(pending["loan_id"], original["loan_id"])
                self.assertEqual(self.custody(item), custody)
                self.assertEqual(self.matter_file(), physical)
                self.assertFalse(pending["affection_score_coupled"])
                self.assert_read_only(item, "pending")
                # Replaying the selected ordinary event does not ask again.
                before = self.files()
                duplicate = bridge.settle_v02_v03_round_consequences(self.root, event, now_iso=ASK)
                self.assertTrue(duplicate["already_applied"])
                self.assertEqual(self.files(), before)
                tick = bridge.run_v02_v03_daily_tick(self.root, now_iso=ANSWER)
                self.assertEqual(tick["llm_calls"], 0)
                self.assertEqual(self.row(item)["extension_status"], "pending")
                pending = self.row(item)
                affection = self.affection_files()
                child = subprocess.run([sys.executable, "-B", "-c", RESTART, str(ROOT),
                                        str(self.root), item, pending["extension_request"]["request_id"], response],
                                       capture_output=True, text=True, timeout=60)
                self.assertEqual(child.returncode, 0, child.stderr)
                rebuilt = json.loads(child.stdout)
                self.assertEqual(rebuilt["before"]["extension_request"], pending["extension_request"])
                self.assertEqual(rebuilt["candidates"], [])
                self.assertEqual(rebuilt["code"], 200, rebuilt)
                after = self.row(item)
                self.assertEqual(self.affection_files(), affection)
                self.assertEqual(after["loan_id"], original["loan_id"])
                self.assertEqual(after["extension_status"], "accepted" if response == "accept" else "declined")
                expected_due = (datetime.fromisoformat(original["due_at"]) + timedelta(hours=24)).isoformat()
                self.assertEqual(after["due_at"], expected_due if response == "accept" else original["due_at"])
                self.assertEqual(after["extension_count"], original["extension_count"] + (response == "accept"))
                self.assertEqual(rebuilt["mirror"]["loan_meta"]["due_at"], after["due_at"])
                self.assertEqual(self.custody(item), custody)
                self.assertEqual(self.matter_file(), physical, "no second deadline write")
                self.assert_read_only(item, after["extension_status"])
                fields = {"request_id": pending["extension_request"]["request_id"], "response": response}
                before = self.files()
                code, body = self.command(item, "respond_extension", actor="partner", now=ANSWER,
                                          operation_key="restart-answer-" + item, **fields)
                self.assertEqual(code, 200, body)
                self.assertEqual(body["status"], "already_applied")
                self.assertEqual(self.files(), before)
                code, body = self.command(item, "respond_extension", actor="partner", now=ANSWER,
                                          operation_key="different-answer", **fields)
                self.assertEqual(code, 409, body)
                self.assertEqual(body["reason_code"], "EXTENSION_REQUEST_RESOLVED")
                self.assertEqual(self.files(), before)
                # Only one immutable answered entry, and no affection penalty.
                self.assertEqual(len(after["extension_history"]), 1)
                self.assertEqual(after["extension_history"][0]["affection_penalty"], 0)

    def test_invalid_actor_state_payload_and_pending_duplicates_are_zero_write(self) -> None:
        item = self.borrow()
        code, body = self.command(item, "request_extension", operation_key="ask", extra_hours=5)
        self.assertEqual(code, 200, body)
        rid = body["result"]["request_id"]
        refusals = [
            ("request_extension", "partner", {}, 403),
            ("respond_extension", "subject", {"request_id": rid, "response": "accept"}, 403),
            ("respond_extension", "nobody", {"request_id": rid, "response": "accept"}, 403),
            ("respond_extension", "partner", {"request_id": rid, "response": "maybe"}, 400),
            ("respond_extension", "partner", {"response": "accept"}, 400),
            ("respond_extension", "partner", {"request_id": "stale-request", "response": "accept"}, 409),
            ("request_extension", "subject", {"extra_hours": 5}, 409),
            ("respond_extension", "partner", {"request_id": rid, "response": "accept", "affection_score": 5}, 400),
            ("respond_extension", "partner", {"request_id": rid, "response": []}, 400),
        ]
        for op, actor, fields, expected in refusals:
            with self.subTest(op=op, actor=actor, fields=fields):
                before = self.files()
                code, body = self.command(item, op, actor=actor, **fields)
                self.assertEqual(code, expected, body)
                self.assertEqual(self.files(), before)
        before = self.files()
        code, body = self.command(item, "request_extension", operation_key="ask", extra_hours=5)
        self.assertEqual(code, 200, body)
        self.assertEqual(body["status"], "already_applied")
        self.assertEqual(self.files(), before)
        # Direct world entry enforces the same actor gate before receipt replay.
        with self.assertRaises(owner.V04NeighborhoodError):
            owner.apply_v04_neighborhood_command(self.root, {"action": "shared_shelf_loan", "item_id": item,
                "operation": "respond_extension", "request_id": rid, "response": "accept"},
                actor_side="subject", now_iso=ASK)
        self.assertEqual(self.files(), before)
        code, body = self.command(CONFIGS[1][0], "request_extension")
        self.assertNotEqual(code, 200, body)
        self.assertEqual(self.files(), before)

    def test_return_reborrow_and_newer_request_reject_stale_response(self) -> None:
        item = self.borrow()
        pending, _event = self.choose(item)
        old_request = pending["extension_request"]["request_id"]
        code, body = self.command(item, "return", now=ASK)
        self.assertEqual(code, 200, body)
        before = self.files()
        code, body = self.command(item, "respond_extension", actor="partner", request_id=old_request, response="accept")
        self.assertNotEqual(code, 200, body)
        self.assertEqual(self.files(), before)
        code, body = self.command(item, "borrow", now=ASK, loan_hours=6)
        self.assertEqual(code, 200, body)
        self.assertNotEqual(self.row(item)["loan_id"], pending["loan_id"])
        code, body = self.command(item, "request_extension", loan_id=pending["loan_id"])
        self.assertEqual(code, 409, body)
        fresh, _ = self.choose(item)
        self.assertNotEqual(fresh["extension_request"]["request_id"], old_request)
        before = self.files()
        code, body = self.command(item, "respond_extension", actor="partner", request_id=old_request, response="accept")
        self.assertEqual(code, 409, body)
        self.assertEqual(body["reason_code"], "EXTENSION_REQUEST_STALE")
        self.assertEqual(self.files(), before)
        request_id = fresh["extension_request"]["request_id"]
        code, body = self.command(item, "respond_extension", actor="partner", request_id=request_id, response="decline")
        self.assertEqual(code, 200, body)
        code, body = self.command(item, "request_extension", extra_hours=3)
        self.assertEqual(code, 200, body)
        before = self.files()
        code, body = self.command(item, "respond_extension", actor="partner", request_id=request_id, response="accept")
        self.assertEqual(code, 409, body)
        self.assertEqual(self.files(), before)

    def test_legacy_record_reads_without_migration_and_request_uses_existing_owner(self) -> None:
        item = self.borrow()
        state, _ = owner.load_state_readonly(self.root)
        state["public_life"]["shared_shelf"]["items"][item].pop("loan_id", None)
        owner.save_state_atomic(self.root, state)
        self.assert_read_only(item, "not_requested")
        pending, _ = self.choose(item)
        self.assertEqual(pending["extension_status"], "pending")
        self.assertIsNone(pending["extension_request"]["loan_id"])
        code, body = self.command(item, "respond_extension", actor="partner", response="accept",
                                  request_id=pending["extension_request"]["request_id"])
        self.assertEqual(code, 200, body)
        self.assertEqual(body["result"]["extension_count"], 1)

    def test_matter_request_entry_stays_pending_and_preserves_physical_file(self) -> None:
        item = self.borrow()
        physical = self.matter_file()
        due = self.row(item)["due_at"]
        obj = matter.read_loan_mirror_zero_write(self.root, item_id=item)
        result = matter.request_loan_extension(self.root, {"object_id": obj["object_id"], "extra_hours": 7}, now_iso=ASK)
        self.assertEqual(result["extension_status"], "pending")
        self.assertEqual(result["due_at"], due)
        self.assertEqual(result["extension_count"], 0)
        self.assertEqual(self.matter_file(), physical)
        self.assert_read_only(item, "pending")
        before = self.files()
        replay = matter.request_loan_extension(self.root, {"object_id": obj["object_id"], "extra_hours": 7}, now_iso=ASK)
        self.assertEqual(replay["status"], "already_applied")
        self.assertEqual(self.files(), before)


if __name__ == "__main__":
    unittest.main()
