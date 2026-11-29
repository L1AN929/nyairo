from __future__ import annotations

"""Regression tests for the v0.9 memory recall, midscale ecology, context budget
and V-C forget barrier fixes.

Covered surfaces:
* M3 cue terms are derived from the candidate episode, not from the trigger.
* M3 episode selection ranks by relevance instead of always taking the oldest.
* Paraphrase intent cues, CJK bigrams and the local synonym map add recall.
* Mid-scale absence inspection and autobiography spark exploration settle for real.
* The skill auto-feeder never manufactures a success without state evidence.
* The 2800-char lived-context budget keeps the two substantive v02 lines.
* Startup / restore purges facts already in the V-C Forget tombstone ledger.
"""

import json
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
for _p in (
    str(REPO_ROOT),
    str(REPO_ROOT / "components" / "native" / "src"),
    str(REPO_ROOT / "components" / "life" / "scripts"),
):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from app import m3 as m3_mod  # noqa: E402
from app import m3_recall_support as support  # noqa: E402

UTC = "+00:00"


def _stamp(index: int) -> str:
    return f"2026-01-01T00:0{index}:00{UTC}"


def _create_source_dbs(tmp_path: Path, record_count: int) -> tuple[Path, Path, Path, Path]:
    m0 = tmp_path / "evidence.sqlite"
    m1 = tmp_path / "episodes.sqlite"
    m2 = tmp_path / "understandings.sqlite"
    epoch = tmp_path / "context_epoch.json"
    with closing(sqlite3.connect(m0)) as connection, connection:
        connection.executescript(
            """
            CREATE TABLE evidence_events(
                event_id TEXT PRIMARY KEY, occurred_at TEXT NOT NULL,
                memory_owner TEXT NOT NULL, source_origin TEXT NOT NULL,
                delivery_status TEXT NOT NULL, epistemic_role TEXT NOT NULL,
                speaker TEXT NOT NULL, content TEXT NOT NULL,
                conversation_id TEXT NOT NULL, turn_id TEXT NOT NULL,
                primary_source_ref_id TEXT NOT NULL, source_refs_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            """
        )
    with closing(sqlite3.connect(m1)) as connection, connection:
        connection.executescript(
            """
            CREATE TABLE episodes(
                episode_id TEXT PRIMARY KEY, memory_owner TEXT NOT NULL,
                started_at TEXT NOT NULL, ended_at TEXT, status TEXT NOT NULL,
                algorithm_version TEXT NOT NULL, created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE episode_evidence(
                episode_id TEXT NOT NULL, event_id TEXT NOT NULL,
                membership_kind TEXT NOT NULL, sequence_index INTEGER NOT NULL
            );
            """
        )
    with closing(sqlite3.connect(m2)) as connection, connection:
        connection.executescript(
            """
            CREATE TABLE understandings(
                understanding_id TEXT PRIMARY KEY, status TEXT NOT NULL,
                understanding_kind TEXT NOT NULL, statement TEXT NOT NULL,
                epistemic_basis TEXT NOT NULL, requires_review INTEGER NOT NULL,
                review_flags_json TEXT NOT NULL, source_snapshot_digest TEXT NOT NULL,
                generator_version TEXT NOT NULL, created_at TEXT NOT NULL
            );
            CREATE TABLE understanding_episodes(
                understanding_id TEXT NOT NULL, episode_id TEXT NOT NULL
            );
            CREATE TABLE understanding_evidence(
                understanding_id TEXT NOT NULL, event_id TEXT NOT NULL
            );
            """
        )
    conversation_dir = tmp_path / "conversations"
    conversation_dir.mkdir()
    (conversation_dir / "c.json").write_text(
        json.dumps([{"turn_id": f"t{i}"} for i in range(1, record_count + 1)]),
        encoding="utf-8",
    )
    epoch.write_text(
        json.dumps(
            {
                "epoch_id": "epoch-test",
                "boundaries": {
                    "c": {"boundary_id": "boundary-test", "record_count": record_count}
                },
            }
        ),
        encoding="utf-8",
    )
    return m0, m1, m2, epoch


def _add_event(m0: Path, event_id: str, index: int, origin: str, content: str) -> None:
    if origin == "USER_VISIBLE_INPUT":
        delivery, role, speaker = "RECEIVED", "OBSERVED_EXTERNAL_EXPRESSION", "user"
    else:
        delivery, role, speaker = "DELIVERED", "SELF_EXPRESSION", "chiyo"
    with closing(sqlite3.connect(m0)) as connection, connection:
        connection.execute(
            "INSERT INTO evidence_events VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                event_id, _stamp(index), "chiyo", origin, delivery, role, speaker,
                content, "c", f"t{index}", event_id,
                json.dumps([{"kind": "test", "id": event_id}]), _stamp(index),
            ),
        )


def _add_episode(m1: Path, episode_id: str, event_ids: list[str]) -> None:
    with closing(sqlite3.connect(m1)) as connection, connection:
        connection.execute(
            "INSERT INTO episodes VALUES(?,?,?,?,?,?,?,?)",
            (episode_id, "chiyo", _stamp(1), _stamp(3), "CLOSED", "test",
             _stamp(1), _stamp(3)),
        )
        for sequence, event_id in enumerate(event_ids):
            connection.execute(
                "INSERT INTO episode_evidence VALUES(?,?,?,?)",
                (episode_id, event_id, "PRIMARY", sequence),
            )


def _ranking_fixture(tmp_path: Path) -> tuple[m3_mod.SourceReader, list[dict[str, object]]]:
    m0, m1, m2, epoch = _create_source_dbs(tmp_path, record_count=6)
    _add_event(m0, "e1", 1, "USER_VISIBLE_INPUT", "上个月我去了海边捡贝壳")
    _add_event(m0, "e2", 2, "CHIYO_VISIBLE_OUTPUT", "听起来很放松")
    _add_event(m0, "e3", 3, "USER_VISIBLE_INPUT", "昨天我在图书馆准备日语考试")
    _add_event(m0, "e4", 4, "CHIYO_VISIBLE_OUTPUT", "记住了")
    _add_event(m0, "e5", 5, "USER_VISIBLE_INPUT", "之前你还记得我在图书馆准备什么考试吗")
    _add_episode(m1, "ep-old", ["e1", "e2"])
    _add_episode(m1, "ep-new", ["e3", "e4"])
    reader = m3_mod.SourceReader(m0, m1, m2, epoch)
    return reader, reader.events()


class M3RecallTests(unittest.TestCase):
    def test_cue_terms_come_from_candidate_episode_not_trigger(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            tmp_path = Path(directory)
            reader, events = _ranking_fixture(tmp_path)
            trigger = reader.build_trigger(
                next(item for item in events if item["event_id"] == "e5"), events
            )
            candidates, _ = reader.episode_candidates(trigger, events)
            old = next(item for item in candidates if item["episode_id"] == "ep-old")
            new = next(item for item in candidates if item["episode_id"] == "ep-new")
            self.assertIn("海边", old["cue_terms"])
            self.assertIn("贝壳", old["cue_terms"])
            # Trigger-only words must never leak onto a candidate's own cue terms.
            self.assertNotIn("考试", old["cue_terms"])
            self.assertNotIn("图书", old["cue_terms"])
            self.assertIn("图书", new["cue_terms"])
            self.assertIn("考试", new["cue_terms"])
            self.assertIn("日语", new["cue_terms"])
            self.assertNotEqual(old["cue_terms"], new["cue_terms"])

    def test_relevance_ranking_beats_oldest_eligible_episode(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            tmp_path = Path(directory)
            reader, events = _ranking_fixture(tmp_path)
            trigger = reader.build_trigger(
                next(item for item in events if item["event_id"] == "e5"), events
            )
            self.assertEqual(trigger.intent, "P1")
            store = m3_mod.M3Store(tmp_path / "recall.sqlite")
            result = m3_mod.M3Worker(reader, store)._evaluate(trigger, events)
            self.assertEqual(result, "inserted")
            evaluation = store.recent(1)[0]
            detail = store.why(evaluation["evaluation_id"])
            payload = json.loads(detail["availability"]["surface_payload_json"])
            self.assertNotEqual(payload.get("episode_id"), "ep-old")
            self.assertEqual(payload.get("episode_id"), "ep-new")
            rank = payload.get("recall_rank") or {}
            self.assertEqual(rank.get("selected_episode_id"), "ep-new")
            self.assertIn("图书", rank.get("keyword_hits", []))
            # The old episode is still eligible; it simply loses on relevance.
            eligible = {row["candidate_ref"] for row in detail["eligibility"] if row["eligible"]}
            self.assertIn("episode:ep-old", eligible)

    def test_paraphrase_intent_and_local_lexical_recall(self) -> None:
        self.assertEqual(m3_mod.classify_intent("现在想想那件事有什么变化")[0], "P2")
        self.assertEqual(m3_mod.classify_intent("looking back, what changed over time?")[0], "P2")
        self.assertEqual(m3_mod.classify_intent("你还记得上次在书店吗")[0], "P1")
        self.assertEqual(m3_mod.classify_intent("did i mention the library last time")[0], "P1")
        self.assertEqual(m3_mod.classify_intent("哈哈哈哈")[0], "P0")

        self.assertTrue(support.contains_term("我们上次去书店", "图书馆"))
        self.assertTrue(support.contains_term("我最近在练习手作", "craft"))
        self.assertTrue(support.contains_term("昨天在图书馆准备考试", "图书"))

        paraphrase = support.score_episode_relevance(
            "你现在感觉怎么样", "那次我心情有点复杂"
        )
        self.assertGreater(paraphrase["score"], 0.0)
        self.assertTrue(paraphrase["synonym_hits"])

        bigram = support.score_episode_relevance(
            "图书馆考试", "昨天我在图书馆准备日语考试"
        )
        self.assertIn("图书", bigram["bigram_hits"])

        # Recency is bounded: an unrelated newer episode cannot outrank a strong
        # keyword match on its own.
        strong = support.score_episode_relevance(
            "图书馆考试", "昨天在图书馆准备考试", source_max_sequence=1, max_sequence=100
        )
        recency_only = support.score_episode_relevance(
            "图书馆考试", "海边捡贝壳", source_max_sequence=100, max_sequence=100
        )
        self.assertGreater(strong["score"], recency_only["score"])


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


class MidscaleEcologyHandlerTests(unittest.TestCase):
    def test_inspect_room_absence_acknowledges_real_observation(self) -> None:
        from components.life.scripts import v02_midscale_ecology_engine as eco
        from components.life.scripts import v02_v03_daily_loop_bridge as loop

        with tempfile.TemporaryDirectory(prefix="v09-absence-") as directory:
            root = Path(directory)
            _write_json(
                root / "world" / "world_state.json",
                {"room_objects": [{"id": "blue_cup", "name_cn": "蓝瓷杯",
                                   "location": "home_desk", "present": True}]},
            )
            eco.snapshot_room_expectations(root, {"operation_key": "op_snap"}, now_iso=_stamp(1))
            _write_json(
                root / "world" / "world_state.json",
                {"room_objects": [{"id": "blue_cup", "name_cn": "蓝瓷杯",
                                   "location": "porch", "present": True}]},
            )
            observations = eco.detect_absence_and_mismatch_zero_write(
                root, has_subject_capability=True, now_iso=_stamp(1)
            )
            self.assertTrue(observations)
            obs = observations[0]
            source_ref = f"v02_absence:{obs['observation_id']}"
            event = loop._v02v03_event_from_descriptor(
                "cand-absence",
                {
                    "source_ref": source_ref,
                    "action_family": "inspect_room_absence",
                    "observation_id": obs["observation_id"],
                    "item_id": obs.get("item_id"),
                    "absence_kind": obs.get("kind"),
                    "expected_place_cn": obs.get("expected_place_cn"),
                    "observed_place_cn": obs.get("observed_place_cn"),
                },
                decision_id="dec-absence",
            )
            self.assertIsNotNone(event)
            self.assertEqual(event["action_kind"], "INSPECT_ROOM_ABSENCE")
            settled = loop.settle_v02_v03_round_consequences(root, event, now_iso=_stamp(2))
            self.assertTrue(settled["settled"], settled)
            self.assertEqual(settled["details"]["midscale_absence"]["status"], "ACKNOWLEDGED")
            self.assertIn("v02_midscale_ecology.absence", settled["slices_updated"])
            barrier_view = eco.read_midscale_ecology_view(
                root, has_subject_capability=True, now_iso=_stamp(2)
            )
            acknowledged = {
                row.get("observation_id")
                for row in barrier_view.get("absence_observations", [])
                if row.get("acknowledged_by_partner")
            }
            self.assertIn(obs["observation_id"], acknowledged)

    def test_explore_autobiography_spark_records_real_chain_link(self) -> None:
        from components.life.scripts import v02_autobiography_skill_provenance as asp
        from components.life.scripts import v02_midscale_ecology_engine as eco
        from components.life.scripts import v02_v03_daily_loop_bridge as loop

        with tempfile.TemporaryDirectory(prefix="v09-spark-") as directory:
            root = Path(directory)
            asp.record_autobiographical_episode(
                root,
                {
                    "operation_key": "op_ep_paused",
                    "episode_id": "ep_paused_harbor",
                    "period_id": "2026-11",
                    "domain": "painting",
                    "title": "海堤雾色小样",
                    "summary": "画了一半先搁下",
                    "outcome": "paused",
                    "visibility": "shared",
                    "occurred_at": _stamp(1),
                    "source_ref": "work:harbor_sketch",
                },
                now_iso=_stamp(1),
            )
            opportunities = eco.derive_autobiography_opportunities_zero_write(
                root, has_subject_capability=True, now_iso=_stamp(1)
            )
            self.assertTrue(opportunities)
            opp = opportunities[0]
            source_ref = f"v02_auto_spark:{opp['opp_id']}"
            event = loop._v02v03_event_from_descriptor(
                "cand-spark",
                {
                    "source_ref": source_ref,
                    "action_family": "explore_autobiography_spark",
                    "opp_id": opp["opp_id"],
                    "source_episode_id": opp.get("source_episode_id"),
                    "domain": opp.get("domain"),
                    "source_outcome": opp.get("source_outcome"),
                    "title_hint": opp.get("idea_title_cn"),
                    "why_now_cn": opp.get("why_now_cn"),
                    "shared": True,
                },
                decision_id="dec-spark",
            )
            self.assertIsNotNone(event)
            self.assertEqual(event["action_kind"], "EXPLORE_AUTOBIOGRAPHY_SPARK")
            settled = loop.settle_v02_v03_round_consequences(root, event, now_iso=_stamp(2))
            self.assertTrue(settled["settled"], settled)
            spark_detail = settled["details"]["autobiography_spark"]
            self.assertEqual(spark_detail["status"], "EXPLORED")
            self.assertEqual(spark_detail["source_episode_id"], opp["source_episode_id"])
            self.assertIn("v02_midscale_ecology.ecology_chains", settled["slices_updated"])
            view = eco.read_midscale_ecology_view(
                root, has_subject_capability=True, now_iso=_stamp(2)
            )
            refs = [
                link.get("ref_id")
                for chain in view.get("ecology_chains", [])
                for link in chain.get("links", [])
            ]
            self.assertIn(opp["source_episode_id"], refs)
            # Exploring an old episode is not skill practice: no success was fabricated.
            skill_doc = json.loads(
                (root / "state" / "v02_autobiography_skill_provenance.json").read_text(
                    encoding="utf-8"
                )
            )
            self.assertEqual((skill_doc.get("skills") or {}).get("releases"), {})


class SkillOutcomeHonestyTests(unittest.TestCase):
    def _feed(self, root: Path, *, slices: list[str], action_kind: str) -> dict:
        from components.life.scripts import v02_v03_daily_loop_bridge as loop

        details: dict = {}
        loop._best_effort_feed_v02_autonomous_producers(
            root,
            round_event={"action_family": "advance_workbench_draft"},
            details=details,
            slices_updated=slices,
            op_key="op_skill_probe",
            action_kind=action_kind,
            settled_at=_stamp(3),
        )
        return details

    def test_no_state_evidence_never_records_a_skill_success(self) -> None:
        with tempfile.TemporaryDirectory(prefix="v09-skill-skip-") as directory:
            root = Path(directory)
            details = self._feed(root, slices=[], action_kind="ADVANCE_WORKBENCH")
            self.assertEqual(
                details["skill_outcome"]["status"], "SKIPPED_UNSUBSTANTIATED"
            )
            self.assertEqual(
                details["skill_outcome"]["reason_code"], "NO_VERIFIABLE_PRACTICE_EVIDENCE"
            )
            skill_path = root / "state" / "v02_autobiography_skill_provenance.json"
            self.assertFalse(skill_path.exists())

    def test_real_slice_evidence_records_one_grounded_success(self) -> None:
        with tempfile.TemporaryDirectory(prefix="v09-skill-real-") as directory:
            root = Path(directory)
            details = self._feed(root, slices=["workbench_tray"], action_kind="ADVANCE_WORKBENCH")
            self.assertEqual(details["skill_outcome"]["status"], "RECORDED_SUCCESS")
            self.assertIn("workbench_tray", details["skill_outcome"]["evidence_slices"])
            skill_doc = json.loads(
                (root / "state" / "v02_autobiography_skill_provenance.json").read_text(
                    encoding="utf-8"
                )
            )
            releases = skill_doc["skills"]["releases"]
            craft = next(
                record for key, record in releases.items()
                if key.startswith("craft_workbench_flow")
            )
            self.assertEqual(craft["method_efficacy"]["trials"], 1)
            self.assertEqual(craft["method_efficacy"]["successes"], 1)


class LivedContextBudgetTests(unittest.TestCase):
    def test_2800_budget_keeps_v02_deep_and_skill_ecology_lines(self) -> None:
        from chiyo_bundle import lived_context_bridge as lcb

        self.assertEqual(lcb.MAX_LIVED_CONTEXT_CHARS, 2800)

        long_deep = "- 深水区：" + ("甲" * 900)
        long_skill = "- 技法与生态：" + ("乙" * 900)
        filler = "- 普通背景：" + ("丙" * 900)
        patched = {
            "_format_autonomy_and_tension": filler,
            "_format_high_priority_interactive": filler,
            "_format_v02_v03_epistemic_and_clock_micro": filler,
            "_format_compact_current_situation": filler,
            "_format_everyday_desires_micro": filler,
            "_format_v03_illness_economy_hands": filler,
            "_format_v04_neighborhood_and_elastic": filler,
            "_format_v04_project_reentry_micro": filler,
            "_format_v02_deep_surfaces": long_deep,
            "_format_v02_skill_drift_and_ecology": long_skill,
            "_format_v02_world_lineage": filler,
            "_format_v08_living_traces_micro": filler,
            "_format_v03_epistemic_encounters_micro": filler,
            "_format_v08_emergent_echoes_micro": filler,
            "_format_v08_composable_body_micro": filler,
            "_format_v09_living_agency_micro": filler,
            "_format_desk_and_containment": filler,
            "_format_sensory_somatic": filler,
            "_format_v02_micro_anchors": filler,
            "_format_v05_season_solar_cue": "",
            "_format_v05_living_town_and_spark": filler,
        }
        with tempfile.TemporaryDirectory(prefix="v09-budget-") as directory:
            day_root = Path(directory) / "day"
            (day_root / "phone").mkdir(parents=True)
            with mock.patch.multiple(
                lcb, **{name: mock.Mock(return_value=value) for name, value in patched.items()}
            ):
                diag = lcb.measure_context_budget_breakdown(
                    day_root,
                    cfg={"day_root": str(day_root), "phone": {"enabled": False,
                                                              "private_artifacts": True}},
                    incoming_text="你最近在练习什么，心情怎么样？",
                    now_iso=_stamp(3),
                )
        kept = list(diag["kept_section_names"])
        self.assertIn("v02_deep_line", kept)
        self.assertIn("v02_skill_drift_ecology_line", kept)
        self.assertLessEqual(diag["total_chars"], 2800)
        self.assertTrue(diag["within_budget"])
        # Under pressure something later in the ordering must actually be evicted.
        self.assertTrue(diag["evicted_section_names"])


class ForgetBarrierStartupTests(unittest.TestCase):
    def _forget(self, root: Path) -> None:
        from components.life.scripts import v02_representation_lease_forget as rlf

        code, body = rlf.execute_explicit_forget(
            root,
            source_ids=["mem_forgotten_1"],
            operation_id="op_forget_startup",
            actor_side="subject",
            now_iso=_stamp(1),
        )
        self.assertEqual(code, 200, body)

    def test_startup_purge_removes_restored_tombstoned_memory(self) -> None:
        from components.life.scripts import life_runtime_production as lrp

        with tempfile.TemporaryDirectory(prefix="v09-vc-startup-") as directory:
            root = Path(directory)
            self._forget(root)
            _write_json(
                root / "memory" / "v02_recall_projection_state.json",
                {
                    "schema": "test",
                    "memories": {
                        "mem_forgotten_1": {"memory_id": "mem_forgotten_1", "topic": "旧事"},
                        "mem_kept": {"memory_id": "mem_kept", "topic": "留着的"},
                    },
                    "tombstones": {},
                },
            )
            report = lrp.purge_vc_forgotten_state(root, state_root=root, apply=True)
            self.assertEqual(report["status"], "PURGED", report)
            self.assertTrue(report["barrier_active"])
            self.assertEqual(
                [row["id"] for row in report["removed"]], ["mem_forgotten_1"]
            )
            stored = json.loads(
                (root / "memory" / "v02_recall_projection_state.json").read_text(
                    encoding="utf-8"
                )
            )
            self.assertNotIn("mem_forgotten_1", stored["memories"])
            self.assertIn("mem_kept", stored["memories"])
            # The public startup seam exists and is fail-safe on a second pass.
            self.assertTrue(hasattr(lrp.ProductionLifeRuntime, "enforce_vc_forget_barrier_on_startup"))
            second = lrp.purge_vc_forgotten_state(root, state_root=root, apply=True)
            self.assertEqual(second["status"], "CLEAN", second)

    def test_restore_snapshot_is_filtered_before_write(self) -> None:
        from components.life.scripts import life_runtime_production as lrp

        with tempfile.TemporaryDirectory(prefix="v09-vc-restore-") as directory:
            root = Path(directory)
            self._forget(root)
            restored = {
                "memories": {
                    "mem_forgotten_1": {"memory_id": "mem_forgotten_1"},
                    "mem_kept": {"memory_id": "mem_kept"},
                }
            }
            result = lrp.restore_state_snapshot_with_vc_barrier(
                root,
                "memory/v02_recall_projection_state.json",
                restored,
                state_root=root,
                apply=True,
            )
            self.assertTrue(result["written"], result)
            self.assertEqual(result["removed_count"], 1)
            written = json.loads(
                (root / "memory" / "v02_recall_projection_state.json").read_text(
                    encoding="utf-8"
                )
            )
            self.assertNotIn("mem_forgotten_1", written["memories"])
            self.assertIn("mem_kept", written["memories"])

    def test_missing_optional_state_and_helper_do_not_break_startup(self) -> None:
        from components.life.scripts import life_runtime_production as lrp

        with tempfile.TemporaryDirectory(prefix="v09-vc-missing-") as directory:
            root = Path(directory)
            report = lrp.purge_vc_forgotten_state(root, state_root=root, apply=True)
            self.assertIn(
                report["status"],
                {"BARRIER_INACTIVE", "CLEAN", "BARRIER_HELPER_UNAVAILABLE"},
            )
            self.assertFalse(report["removed"])


if __name__ == "__main__":
    unittest.main()
