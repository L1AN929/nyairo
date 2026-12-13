"""R1-06: advancing a chapter cannot invent or replay lived achievements."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))
from components.life.scripts import v06_desire_mainline_engine as mainline


class TestGroundedMainlineProgress(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="nyairo-desire-grounding-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.step = 0
        mainline.ignite_desire_mainline(
            self.root, theme_id="botanical_sketchbook", sync_inner_spark=False,
            now_iso="2026-12-01T09:00:00+08:00",
        )

    def advance(self, **kwargs):
        self.step += 1
        return mainline.advance_desire_arc_step(
            self.root, now_iso=f"2026-12-01T10:{self.step:02d}:00+08:00",
            sync_inner_spark=False, **kwargs,
        )

    def season(self):
        return mainline.project_desire_mainline_zero_write(
            self.root, has_subject_capability=True,
        )["current_season"]

    def keeper(self, favors, unlocked=False):
        (self.root / "world").mkdir(exist_ok=True)
        (self.root / "world/v05_living_town.json").write_text(json.dumps({
            "regulars": {"uncle_zhou": {
                "name_cn": "周叔", "familiarity_tier": "close_regular", "favor_count": favors,
                "keeper_obsession_unlocked": unlocked,
            }}
        }), encoding="utf-8")

    def enter_second_act(self):
        self.advance()
        self.assertEqual(self.advance()["act_index"], 2)

    def test_blank_chapters_do_not_invent_drafts_breakthrough_or_growth(self):
        original = self.season()
        original_patience = original["bottleneck_state"]["patience_level"]
        original_grit = original["temptation_ledger"]["grit_level"]
        self.enter_second_act()
        self.advance()
        self.advance()
        first = self.advance(step_note_cn="继续下一章")
        breakthrough = self.advance()
        self.assertEqual(breakthrough["act_index"], 4)
        season = self.season()
        self.assertEqual(season["bottleneck_state"]["crumpled_draft_count"], 0)
        self.assertEqual(season["bottleneck_state"]["patience_level"], original_patience)
        self.assertEqual(season["temptation_ledger"]["grit_level"], original_grit)
        self.assertNotEqual(season["bottleneck_state"]["recovery_stage"], "breakthrough")
        self.assertFalse(season["bottleneck_state"].get("breakthrough_note_cn"))
        for result in (first, breakthrough, self.advance(), self.advance()):
            self.assertFalse(result["grounded"])
            self.assertEqual(result["progression_mode"], "story_template")
        self.assertEqual(self.season()["current_act"], "act_5_culmination_and_new_season")

    def test_one_keeper_witness_is_not_a_new_exchange_on_every_advance(self):
        self.enter_second_act()
        self.keeper(2, unlocked=True)
        first = self.advance()
        repeated = self.advance()
        self.assertEqual(first["keeper_exchange_count"], 1)
        self.assertTrue(first["grounded"])
        self.assertEqual(repeated["keeper_exchange_count"], 1)
        self.assertFalse(repeated["grounded"])
        self.assertEqual(repeated["progression_mode"], "story_template")

    def test_new_keeper_evidence_and_explicit_breakthrough_still_work(self):
        self.enter_second_act()
        self.keeper(2)
        self.assertTrue(self.advance()["grounded"])
        self.keeper(3)
        second = self.advance()
        self.assertTrue(second["grounded"])
        self.assertEqual(second["keeper_exchange_count"], 2)
        outcome = self.advance(crumpled_sheets_added=2, recovery_action="breakthrough",
                               step_note_cn="已完成两张草稿并找到解决办法")
        self.assertEqual(outcome["act_index"], 4)
        self.assertTrue(outcome["grounded"])
        self.assertEqual(outcome["recovery_stage"], "breakthrough")
        self.assertEqual(outcome["crumpled_draft_count"], 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
