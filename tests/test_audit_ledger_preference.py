import json
import sys
import tempfile
import unittest
from pathlib import Path

from components.life.scripts import v02_agency_depth_engine as agency
from components.life.scripts import v02_personality_drift_and_model_recheck as drift

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "components/world/scripts"))
import v03_economy_illness_bridge as ecology
import world_property_economy as world


NOW = "2026-11-15T12:00:00Z"


class LedgerRollover(unittest.TestCase):
    def test_legacy_window_multiple_rollovers_and_world_balance(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            world.initialize_genesis(hermes_home=root, environment={world.FEATURE_ENV: "1"}, created_at=NOW)
            # An old owner file has exactly its surviving details, without carry totals.
            legacy = ecology.default_ecology_state()
            del legacy["economy"]["ledger_carry_cents"]
            sample = [
                ("INDEPENDENT_WORK_CREDIT", 90),
                ("INDEPENDENT_PURCHASE_DEBIT", 15),
                ("PARTNER_STIPEND_ESCROW_RELEASE", 20),
                ("PARTNER_STIPEND_PURCHASE_DEBIT", 6),
                ("TOWN_LIVELIHOOD_CREDIT", 3),
            ] + [("INDEPENDENT_WORK_CREDIT", 1)] * 251
            legacy["economy"]["ledger_entries"] = [
                {"transaction_id": f"old-{idx}", "entry_kind": kind, "amount_cents": amount,
                 "direction": "DEBIT" if kind.endswith("DEBIT") else "CREDIT", "occurred_at": NOW}
                for idx, (kind, amount) in enumerate(sample)
            ]
            path = ecology.ecology_state_path(root)
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_text(json.dumps(legacy), encoding="utf-8")

            def read():
                return ecology.project_v03_ecology(root, has_subject_capability=True, now_iso=NOW)["data"]["economy"]

            def credit(idx):
                return ecology.credit_town_livelihood_cents(
                    root, source_kind="booklet_royalty", ref_id=f"book-{idx}", amount_cents=2,
                    title_cn="royalty", operation_key=f"royalty-{idx:04}", now_iso=NOW,
                )

            self.assertEqual(read()["wallet_cents"], world.MOVE_IN_GRANT + 344 - 15 + 14)
            self.assertNotIn("ledger_carry_cents", json.loads(path.read_text())["economy"])
            for n in range(1, 259):
                receipt = credit(n)
                self.assertEqual(receipt["credited_cents"], 2)
                if n in (1, 258):
                    expected_income = 344 + 2 * n
                    snapshot = read()
                    self.assertEqual(snapshot["town_livelihood_earned_cents"], 3 + 2 * n)
                    self.assertEqual(snapshot["self_earned_cents"], expected_income)
                    self.assertEqual(snapshot["self_spent_cents"], 15)
                    self.assertEqual(snapshot["gift_balance_cents"], 14)
                    self.assertEqual(snapshot["partner_stipend_accepted_cents"], 20)
                    self.assertEqual(snapshot["partner_stipend_spent_cents"], 6)
                    self.assertEqual(snapshot["wallet_cents"], world.MOVE_IN_GRANT + expected_income - 15 + 14)
                    mirror = world.read_v03_bridge_sync_snapshot(hermes_home=root)
                    self.assertEqual(mirror["balance_jpy"], snapshot["subject_personal_cents"])
                    self.assertEqual(mirror["gift_balance_jpy"], 14)
                    fresh = json.loads(path.read_text())
                    self.assertEqual(len(fresh["economy"]["ledger_entries"]), 256)
                    self.assertEqual(credit(n)["credited_cents"], 0)
                    self.assertEqual(read()["wallet_cents"], snapshot["wallet_cents"])
                    self.assertEqual(json.loads(path.read_text()), fresh)

            purchase = {"action": "deliberate_purchase", "item_title": "pen", "price_cents": 2,
                        "operation_key": "buy-pen"}
            applied = ecology.apply_v03_ecology_command(root, purchase, actor_side="subject", now_iso=NOW)
            replay = ecology.apply_v03_ecology_command(root, purchase, actor_side="subject", now_iso=NOW)
            self.assertEqual(replay["revision"], applied["revision"])
            self.assertEqual(read()["self_spent_cents"], 17)
            self.assertEqual(read()["wallet_cents"], world.MOVE_IN_GRANT + 860 - 17 + 14)

    def test_work_and_stipend_mutations_also_roll_the_window(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            state = ecology.default_ecology_state()
            state["economy"]["ledger_entries"] = [
                {"entry_kind": "INDEPENDENT_WORK_CREDIT", "amount_cents": 1} for _ in range(256)
            ]
            path = ecology.ecology_state_path(root)
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps(state))

            def apply(action, actor="subject", **fields):
                return ecology.apply_v03_ecology_command(
                    root, {"action": action, **fields}, actor_side=actor, now_iso=NOW,
                )

            apply("complete_independent_work", job_kind="proofreading_shift", work_ref="shift", amount_cents=3)
            offer = apply("offer_stipend", actor="partner", amount_cents=12)
            apply("decide_stipend", decision="accept", escrow_id=offer["receipt"]["escrow_id"])
            result = apply("spend_from_stipend", item_title="pen", amount_cents=2)
            self.assertEqual(result["data"]["economy"]["self_earned_cents"], 259)
            self.assertEqual(result["data"]["economy"]["gift_balance_cents"], 10)
            written = json.loads(path.read_text())["economy"]
            self.assertEqual(len(written["ledger_entries"]), 256)
            self.assertEqual(written["ledger_carry_cents"], {"INDEPENDENT_WORK_CREDIT": 3})

    def test_oversized_legacy_window_is_normalized_in_memory_and_committed_once(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            state = ecology.default_ecology_state()
            del state["economy"]["ledger_carry_cents"]
            state["economy"]["ledger_entries"] = [
                {"entry_kind": "INDEPENDENT_WORK_CREDIT", "amount_cents": 2} for _ in range(258)
            ]
            path = ecology.ecology_state_path(root)
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_text(json.dumps(state))
            original = path.read_bytes()
            for _ in range(2):
                snapshot, reason = ecology.read_stored_ecology_zero_write(root)
                self.assertIsNone(reason)
                self.assertEqual(len(snapshot["economy"]["ledger_entries"]), 256)
                self.assertEqual(snapshot["economy"]["ledger_carry_cents"], {"INDEPENDENT_WORK_CREDIT": 4})
            self.assertEqual(path.read_bytes(), original)
            result = ecology.credit_town_livelihood_cents(
                root, source_kind="booklet_royalty", ref_id="after-upgrade", amount_cents=1,
                title_cn="royalty", now_iso=NOW,
            )
            self.assertEqual(result["self_earned_cents"], 517)
            for _ in range(2):
                fresh, reason = ecology.read_stored_ecology_zero_write(root)
                self.assertIsNone(reason)
                self.assertEqual(fresh["economy"]["ledger_carry_cents"], {"INDEPENDENT_WORK_CREDIT": 6})


class PreferenceEvidence(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def choice(self, when, chosen="tea", options=("tea", "water"), cost=None, mode="spontaneous", key=None):
        view, _ = agency.apply_agency_depth_mutation(self.root, {
            "action": "record_choice_episode", "domain": "drink", "chosen": chosen,
            "options": list(options), "forgone_cost": cost, "choice_mode": mode, "operation_key": key,
            "social_context": "alone" if int(when[8:10]) % 2 else "with_partner",
        }, actor_side="subject", now_iso=when)
        episode = next(e for e in view["choice_episodes"] if e["recorded_at"] == when and e["chosen"] == chosen)
        view, _ = agency.apply_agency_depth_mutation(self.root, {
            "action": "record_choice_outcome", "episode_id": episode["episode_id"],
            "expected_outcome_revision": 0, "assessment": "positive", "summary_cn": "体验后满意",
            "feedback_stage": "before_feedback", "operation_key": "outcome-" + episode["episode_id"],
        }, actor_side="subject", now_iso=when)
        return next(p for p in view["preferences"] if p["title"] == chosen)

    def alternative(self):
        self.choice("2026-11-10T08:00:00Z", "water", ("water", "juice"))

    def test_context_cost_counterexample_and_retry(self):
        self.alternative()
        self.choice("2026-11-11T08:00:00Z", cost="gave up cold water")
        when = "2026-11-12T08:00:00Z"
        opts = ("tea", "juice")
        for _ in range(2):
            pref = self.choice(when, options=opts, key="second")
            self.assertEqual((pref["status"], pref["horizon"], pref["spontaneous_multi_count"]),
                             ("TENTATIVE", "recent", 2))
        self.assertEqual(self.choice("2026-11-13T08:00:00Z")["status"], "SUPPORTED")
        self.choice("2026-11-13T10:00:00Z", "water", mode="requested")
        view = agency.project_v02_agency_depth(self.root, has_subject_capability=True, now_iso=NOW)
        self.assertEqual(next(p["status"] for p in view["preferences"] if p["title"] == "tea"), "SUPPORTED")
        self.choice("2026-11-13T11:00:00Z", "water")
        self.assertEqual(self.choice("2026-11-14T08:00:00Z")["status"], "TENTATIVE")

    def test_missing_cost_or_context_or_exercised_alternative(self):
        base = self.root
        for missing in ("cost", "context", "alternative", "time"):
            with self.subTest(missing=missing):
                self.root = base / missing
                if missing != "alternative":
                    self.alternative()
                for i in range(3):
                    options = ("tea", "water") if missing == "context" or i < 2 else ("tea", "juice")
                    when = f"2026-11-{11 if missing == 'time' else 11 + i:02}T{8+i:02}:00:00Z"
                    pref = self.choice(when, options=options, cost=None if missing == "cost" else "gave up water")
                self.assertEqual(pref["status"], "TENTATIVE")

    def test_explicit_absence_of_cost_is_not_cost_evidence(self):
        base = self.root
        for index, cost in enumerate(("无", "没有任何代价。", "no cost", "N/A")):
            with self.subTest(cost=cost):
                self.root = base / str(index)
                self.alternative()
                self.choice("2026-11-11T08:00:00Z", cost=cost)
                self.choice("2026-11-12T08:00:00Z", options=("tea", "juice"))
                self.assertEqual(self.choice("2026-11-13T08:00:00Z")["status"], "TENTATIVE")

    def test_late_exercised_alternative_resolves_an_earlier_preference(self):
        self.choice("2026-11-11T08:00:00Z", cost="gave up the cold water")
        self.choice("2026-11-12T08:00:00Z", options=("tea", "juice"))
        self.assertEqual(self.choice("2026-11-13T08:00:00Z")["status"], "TENTATIVE")
        self.choice("2026-11-14T08:00:00Z", "water", options=("water", "juice"))
        summary = agency.summarize_agency_depth_state_for_context(self.root, include_private=True, now_iso=NOW)
        self.assertEqual([p["title"] for p in summary["supported_preferences"]], ["tea"])

    def test_old_two_choice_supported_label_is_reconciled_on_zero_write_read(self):
        self.choice("2026-11-11T08:00:00Z")
        self.choice("2026-11-12T08:00:00Z")
        path = self.root / "state/v02_agency_depth_state.json"
        state = json.loads(path.read_text())
        state["preferences"][0].update(status="SUPPORTED", horizon="long_term")
        path.write_text(json.dumps(state))
        before = path.read_bytes()
        summary = agency.summarize_agency_depth_state_for_context(self.root, include_private=True, now_iso=NOW)
        self.assertEqual(summary["supported_preferences"], [])
        self.assertEqual(path.read_bytes(), before)
        pack = drift.create_model_preference_recheck_pack(
            self.root, {"from_model_id": "old", "to_model_id": "new"},
        )["recheck_pack"]
        def agency_anchors(pack):
            return [item["baseline_anchor_cn"] for item in pack["items"] if item["source_kind"] == "agency_preference"]
        self.assertEqual(agency_anchors(pack), ["近期选择倾向（TENTATIVE）：drink"])
        saved = json.loads((self.root / "state/v02_personality_drift_recheck.json").read_text())
        self.assertEqual(agency_anchors(saved["recheck_packs"][-1]), agency_anchors(pack))
        self.assertEqual(path.read_bytes(), before)
