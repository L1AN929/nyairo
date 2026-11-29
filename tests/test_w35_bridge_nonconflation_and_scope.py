#!/usr/bin/env python3
"""Wave 35 tests for Ch.132 three-nonconflation guardrails, cup-stationery micro-cue,
and Ch.133 scoped-preference anti-pollution in ``lived_context_bridge`` and
``v09_chat_turn_extractor``.

Covers:
1. ``_infer_active_preference_scope`` pure deterministic classification:
   - casual chat / personal story / novel / essay / diary -> ``"casual_or_private"`` -> 0
     ``scoped_preferences`` injected into lived context;
   - ``active_channel == "work"`` or explicit work-note / draft-revision / briefing keywords
     -> ``"work_note"`` -> injects ``局部偏好(仅限工作说明,闲聊与个人创作不套用):...`` via
     ``v04_elastic_play_learning.read_scoped_preferences_for_scene_zero_write``;
   - external rumor verification keywords -> ``"world_claim_reported"`` -> injects only
     matching ``world_claim_reported`` rules.
2. Ch.132 three-nonconflation guardrails in ``lived_context_bridge``:
   - somatic chill / fatigue / sleepiness WITHOUT active ``rupture``/``friction`` ->
     ``不混账边界:眼下仅身体微乏或发凉，对伴侣态度温和如常，绝不迁怒冷脸`` (``<= 38`` chars);
   - active care offering (``drink`` / ``blanket``) WITH active ``rupture``/``friction`` ->
     ``不混账边界:虽接过手边温水照应，但先前未说开的分歧仍未翻篇，不自动消气`` (``<= 42`` chars);
   - calm default room -> 0 non-conflation noise.
3. Ch.132 extractor isolation in ``v09_chat_turn_extractor.run_state_actions``:
   - partner verbal water / tea / food / blanket offerings (even mixed with ``消消气`` /
     ``和好`` / ``翻篇吧`` / ``抱歉``) NEVER trigger ``attempt_apology_or_gift_repair``
     (``APOLOGY_REPAIR``) or ``request_drop``, and NEVER clear ``rupture`` or ``friction``.
4. Ch.132 desk mug stationery micro-cue in ``lived_context_bridge``:
   - ``ceramic_mug`` / ``drinkware`` holding ``writing_tool`` / ``stationery`` emits
     ``桌边粗陶杯里正插着笔(找笔在此,倒水需先腾出或换杯)`` (``<= 32`` chars), zero-write and
     boosted on pen-finding / water-pouring turns; wooden ``pen_cup`` or empty mug emits 0.
5. Wave 33 & Wave 34B preservation, Unified Forget Barrier ``fail_closed`` protection,
   zero disk writes on read, ``MAX_LIVED_CONTEXT_CHARS == 2800``, pure LF, UTF-8 without
   BOM, zero ``unicode.So``, zero forbidden pronouns across all 3 Wave 35 owned files,
   and SHA-256 verification of frozen anchor files.
"""
from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unicodedata
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
for _entry in (
    str(REPO_ROOT),
    str(REPO_ROOT / "chiyo_bundle"),
    str(REPO_ROOT / "components"),
    str(REPO_ROOT / "components" / "native" / "src"),
    str(REPO_ROOT / "components" / "life" / "scripts"),
    str(REPO_ROOT / "components" / "world" / "scripts"),
    str(REPO_ROOT / "components" / "phone"),
    str(REPO_ROOT / "vendor" / "hermes"),
):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

import chiyo_bundle.lived_context_bridge as lcb  # noqa: E402
from components.life.scripts import v02_agency_depth_engine as ade  # noqa: E402
from components.life.scripts import v02_recall_projection as v02_rp  # noqa: E402
from components.life.scripts import v04_elastic_play_learning as epl  # noqa: E402
from components.life.scripts import v09_chat_turn_extractor as extractor  # noqa: E402
from components.phone import emotional_tension_view as et  # noqa: E402
from components.world.scripts import personal_objects_taxonomy as pot  # noqa: E402

NOW_ISO = "2026-11-25T16:00:00+08:00"
NOW_DT = datetime.fromisoformat(NOW_ISO)

FROZEN_ANCHOR_SHA256 = {
    "components/life/scripts/autonomous_life_assembly.py":
        "f14fe6291e1a604520318ebf69acedb583dfc876bfde42f538d6f91017f37434",
    "components/life/scripts/life_sharing_service.py":
        "0becf7df4d9b34881817ff6f1defdcc15929eacbd6183d4c8a38c5a048d46038",
}


def _snapshot_tree(root: Path) -> dict[str, tuple[int, str]]:
    if not root.exists():
        return {}
    snap: dict[str, tuple[int, str]] = {}
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root).as_posix()
        if p.is_file() and not p.is_symlink():
            snap[rel] = (int(p.stat().st_size), hashlib.sha256(p.read_bytes()).hexdigest())
        else:
            snap[rel] = (0, "dir")
    return snap


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


class TestW35ScopedPreferencesAntiPollution(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="w35-scope-")
        self.day_root = Path(self._tmp.name) / "day"
        (self.day_root / "phone").mkdir(parents=True, exist_ok=True)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _seed_elastic_preferences(self) -> None:
        _write_json(
            self.day_root / "phone" / "v04_elastic_play.json",
            {
                "schema": "nyairo.v04.elastic_play_state.v1",
                "revision": 3,
                "updated_at": NOW_ISO,
                "scoped_preferences": [
                    {
                        "pref_id": "pref-work_note",
                        "scope": "work_note",
                        "locked_scope": "work_note",
                        "instruction": "先说结论再列三点提要",
                        "preference": "先说结论再列三点提要",
                        "taught_by": "partner",
                        "status": "active",
                        "applies_to_private_writing": False,
                        "applies_to_casual_chat": False,
                        "updated_at": NOW_ISO,
                    },
                    {
                        "pref_id": "pref-world_claim_reported",
                        "scope": "world_claim_reported",
                        "locked_scope": "world_claim_reported",
                        "instruction": "区分亲见与听说来源",
                        "preference": "区分亲见与听说来源",
                        "taught_by": "partner",
                        "status": "active",
                        "applies_to_private_writing": False,
                        "applies_to_casual_chat": False,
                        "updated_at": NOW_ISO,
                    },
                ],
            },
        )

    def test_01_infer_active_preference_scope_pure_deterministic_matrix(self) -> None:
        for casual_input in (
            "",
            "今晚晚风很舒服，随便聊聊",
            "帮我续写这段个人故事，讲雨夜旧灯塔",
            "我想写一篇秋夜小说随笔",
            "写篇私密日记记录今天的心情",
            "写个人故事的时候不用列提纲也别先说结论",
        ):
            self.assertEqual(
                lcb._infer_active_preference_scope(casual_input),
                "casual_or_private",
                casual_input,
            )

        for work_input in (
            "帮我整理纪要",
            "把这份工作笔记顺一下",
            "看看这段方案说明怎么写更清楚",
            "帮我改稿压缩两段",
            "这段先说结论",
            "下午要做项目汇报",
            "先帮我列个提纲",
        ):
            self.assertEqual(
                lcb._infer_active_preference_scope(work_input),
                "work_note",
                work_input,
            )

        self.assertEqual(
            lcb._infer_active_preference_scope("看看这段文字", active_channel="work"),
            "work_note",
        )
        self.assertEqual(
            lcb._infer_active_preference_scope("帮我核实传闻看看这条外部传闻真假"),
            "world_claim_reported",
        )

    def test_02_casual_and_personal_story_inject_zero_scoped_preferences_while_work_injects(self) -> None:
        self._seed_elastic_preferences()
        snap_before = _snapshot_tree(self.day_root)

        # 1) Casual chat / personal story / novel essay -> ZERO scoped_preferences injection!
        for turn_txt in (
            "今天路过面包店闻到烤麦香了",
            "帮我写一段个人故事，海边黄昏的旧长椅",
            "写一段雨天小说随笔",
        ):
            ctx_casual = lcb.build_lived_context(
                self.day_root,
                incoming_text=turn_txt,
                now_iso=NOW_ISO,
            )
            self.assertEqual(_snapshot_tree(self.day_root), snap_before)
            self.assertNotIn("局部偏好", ctx_casual, turn_txt)
            self.assertNotIn("先说结论再列三点提要", ctx_casual, turn_txt)
            self.assertNotIn("区分亲见与听说来源", ctx_casual, turn_txt)

        # 2) Explicit work_note turn -> injects work_note preference ONLY, with anti-bleed label!
        ctx_work = lcb.build_lived_context(
            self.day_root,
            incoming_text="帮我整理纪要和工作笔记，先说结论",
            now_iso=NOW_ISO,
        )
        self.assertEqual(_snapshot_tree(self.day_root), snap_before)
        self.assertIn("局部偏好(仅限工作说明,闲聊与个人创作不套用):先说结论再列三点提要", ctx_work)
        self.assertNotIn("区分亲见与听说来源", ctx_work)
        self.assertLessEqual(len(ctx_work), lcb.MAX_LIVED_CONTEXT_CHARS)

        # 3) Explicit active_channel="work" -> injects work_note preference even on neutral text
        ctx_ch_work = lcb.build_lived_turn_context(
            self.day_root,
            incoming_text="帮我看看这几行",
            active_channel="work",
            now_iso=NOW_ISO,
        )
        self.assertEqual(_snapshot_tree(self.day_root), snap_before)
        self.assertIn("局部偏好(仅限工作说明,闲聊与个人创作不套用):先说结论再列三点提要", ctx_ch_work)

        # 4) Explicit rumor-verification turn -> injects world_claim_reported ONLY
        ctx_claim = lcb.build_lived_context(
            self.day_root,
            incoming_text="帮我核实传闻，看看这条消息来源",
            now_iso=NOW_ISO,
        )
        self.assertEqual(_snapshot_tree(self.day_root), snap_before)
        self.assertIn("局部偏好(仅限外部传闻核实,闲聊与个人创作不套用):区分亲见与听说来源", ctx_claim)
        self.assertNotIn("先说结论再列三点提要", ctx_claim)

        # 5) Verify delegation to v04_elastic_play_learning.read_scoped_preferences_for_scene_zero_write
        spy_fn = mock.MagicMock(
            return_value=[
                {
                    "pref_id": "pref-spy",
                    "scope": "work_note",
                    "instruction": "按三段式写纪要",
                    "status": "active",
                }
            ]
        )
        with mock.patch.object(
            epl, "read_scoped_preferences_for_scene_zero_write", spy_fn, create=True
        ):
            ctx_spy = lcb.build_lived_context(
                self.day_root,
                incoming_text="帮我改稿列个提纲",
                now_iso=NOW_ISO,
            )
        spy_fn.assert_called_once()
        self.assertEqual(spy_fn.call_args.kwargs.get("active_scene_scope"), "work_note")
        self.assertIn("局部偏好(仅限工作说明,闲聊与个人创作不套用):按三段式写纪要", ctx_spy)

        # 6) Fail-closed Forget Barrier suppresses scoped preferences with 0 disk writes
        _write_json(self.day_root / "governance" / "dummy.json", {"ok": True})
        (self.day_root / "governance" / "v02_representation_lease_forget_state.json").write_text(
            "{corrupt_json", encoding="utf-8"
        )
        snap_fc = _snapshot_tree(self.day_root)
        ctx_fc = lcb.build_lived_context(
            self.day_root,
            incoming_text="帮我整理纪要先说结论",
            now_iso=NOW_ISO,
        )
        self.assertEqual(_snapshot_tree(self.day_root), snap_fc)
        self.assertNotIn("局部偏好", ctx_fc)
        self.assertNotIn("先说结论再列三点提要", ctx_fc)


class TestW35NonConflationBridgeAndExtractor(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="w35-nonconf-")
        self.day_root = Path(self._tmp.name) / "day"
        (self.day_root / "phone").mkdir(parents=True, exist_ok=True)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_01_guardrail_lengths_and_somatic_vs_rupture_bridge_boundaries(self) -> None:
        self.assertLessEqual(len(lcb._NONCONFLATION_SOMATIC_NO_RUPTURE_GUARD), 38)
        self.assertLessEqual(len(lcb._NONCONFLATION_CARE_WITH_RUPTURE_GUARD), 42)
        self.assertEqual(
            lcb._NONCONFLATION_SOMATIC_NO_RUPTURE_GUARD,
            "不混账边界:眼下仅身体微乏或发凉，对伴侣态度温和如常，绝不迁怒冷脸",
        )
        self.assertEqual(
            lcb._NONCONFLATION_CARE_WITH_RUPTURE_GUARD,
            "不混账边界:虽接过手边温水照应，但先前未说开的分歧仍未翻篇，不自动消气",
        )

        # 1) Calm default state -> 0 nonconflation guardrail noise
        snap_calm = _snapshot_tree(self.day_root)
        ctx_calm = lcb.build_lived_context(self.day_root, incoming_text="在干嘛呢", now_iso=NOW_ISO)
        self.assertEqual(_snapshot_tree(self.day_root), snap_calm)
        self.assertNotIn("不混账边界", ctx_calm)

        # 2) Somatic chill / fatigue with NO active rupture or friction -> Guardrail 1!
        _write_json(
            self.day_root / "phone" / "somatic_comfort.json",
            {
                "schema_version": "somatic_comfort.v1",
                "revision": 1,
                "thermal_state": "微凉手脚偏冷",
                "fatigue": 0.72,
                "care": {"drink": None, "cushion": None},
            },
        )
        snap_chilly = _snapshot_tree(self.day_root)
        ctx_chilly = lcb.build_lived_context(
            self.day_root, incoming_text="今天怎么样", now_iso=NOW_ISO
        )
        self.assertEqual(_snapshot_tree(self.day_root), snap_chilly)
        self.assertIn(lcb._NONCONFLATION_SOMATIC_NO_RUPTURE_GUARD, ctx_chilly)
        self.assertNotIn(lcb._NONCONFLATION_CARE_WITH_RUPTURE_GUARD, ctx_chilly)

        # 3) Active drink/blanket care + active rupture -> Guardrail 2 (NOT Guardrail 1)!
        et.apply_emotional_tension_action(
            self.day_root,
            {
                "action": "open_rupture",
                "scope": "US",
                "description": "答应好的时间又临时失约",
                "incident_kind": "COMMITMENT_BROKEN",
                "incident_ref": "inc-w35-1",
            },
            now=NOW_DT,
            subject_view=True,
        )
        _write_json(
            self.day_root / "phone" / "somatic_comfort.json",
            {
                "schema_version": "somatic_comfort.v1",
                "revision": 2,
                "care": {
                    "drink": {
                        "slot": "drink",
                        "offer_id": "off-drink-1",
                        "kind": "warm_water",
                        "actor_side": "partner",
                        "position": "desk",
                        "bound_place_id": "home",
                        "bound_area_id": "study",
                        "offered_at": NOW_ISO,
                        "state": "taken",
                    },
                    "blanket": {
                        "slot": "blanket",
                        "kind": "羊毛毯",
                        "actor_side": "partner",
                        "state": "draped",
                    },
                },
            },
        )
        snap_care_rup = _snapshot_tree(self.day_root)
        ctx_care_rup = lcb.build_lived_context(
            self.day_root, incoming_text="喝口温水暖一暖", now_iso=NOW_ISO
        )
        self.assertEqual(_snapshot_tree(self.day_root), snap_care_rup)
        self.assertIn(lcb._NONCONFLATION_CARE_WITH_RUPTURE_GUARD, ctx_care_rup)
        self.assertNotIn(lcb._NONCONFLATION_SOMATIC_NO_RUPTURE_GUARD, ctx_care_rup)

        # 4) Active blanket care + live friction (no rupture) -> also triggers Guardrail 2!
        fric_root = Path(self._tmp.name) / "fric_day"
        (fric_root / "phone").mkdir(parents=True, exist_ok=True)
        _write_json(
            fric_root / "phone" / "somatic_comfort.json",
            {
                "care": {
                    "blanket": {"slot": "blanket", "kind": "薄毛毯", "state": "in_use"},
                }
            },
        )
        _write_json(
            fric_root / "phone" / "emotional_tension.json",
            {
                "quarrel_domain": {
                    "ruptures": {},
                    "frictions": {
                        "TONE": {
                            "friction_id": "fric-tone",
                            "scope": "说话语气太冲",
                            "since": NOW_ISO,
                            "fades_at": (NOW_DT + timedelta(hours=3)).isoformat(),
                            "ended_reason": None,
                        }
                    },
                }
            },
        )
        snap_fric = _snapshot_tree(fric_root)
        ctx_fric = lcb.build_lived_context(fric_root, incoming_text="盖好毯子", now_iso=NOW_ISO)
        self.assertEqual(_snapshot_tree(fric_root), snap_fric)
        self.assertIn(lcb._NONCONFLATION_CARE_WITH_RUPTURE_GUARD, ctx_fric)

    def test_02_extractor_oral_drink_or_food_never_triggers_apology_repair_or_clears_rupture_friction(self) -> None:
        # Open a real relational rupture AND a real friction + disagreement on disk
        et.apply_emotional_tension_action(
            self.day_root,
            {
                "action": "open_rupture",
                "scope": "US",
                "description": "重要约定没提前商量就改掉",
                "incident_kind": "COMMITMENT_BROKEN",
                "incident_ref": "inc-w35-ext",
            },
            now=NOW_DT,
            subject_view=True,
        )
        et.apply_emotional_tension_action(
            self.day_root,
            {
                "action": "note_friction",
                "scope": "HOUSEHOLD",
                "incident_kind": "SMALL_CLASH",
                "incident_ref": "inc-fric-w35",
            },
            now=NOW_DT,
            subject_view=True,
        )
        et.apply_emotional_tension_action(
            self.day_root,
            {
                "action": "open_disagreement",
                "disagreement_id": "dis-w35-1",
                "scope": "PLANS",
                "hold": "HELD_FIRMLY",
            },
            now=NOW_DT,
            subject_view=True,
        )
        et_path = self.day_root / "phone" / "emotional_tension.json"
        before_bytes = et_path.read_bytes()
        proj_before = et.read_emotional_tension(self.day_root, now=NOW_DT, subject_view=True)
        self.assertEqual(len(proj_before["quarrel"]["open_relational_rupture_ids"]), 1)
        self.assertGreaterEqual(len(proj_before["quarrel"]["frictions"]), 1)

        care_utterances = (
            "给你倒了杯温水放在桌边，趁热喝",
            "给你泡了杯热茶，喝口水消消气吧",
            "给你带了小点心和热牛奶，吃点东西和好吧",
            "盛了碗热汤递给你，喝完算翻篇吧",
            "抱歉打扰一下，给你端水过来了，先喝点水",
            "给你披条毯子，吃口热的垫垫肚子",
            "给你泡了壶姜茶，先喝口热茶求同存异吧",
        )
        for idx, line in enumerate(care_utterances):
            acts = extractor.run_state_actions(
                self.day_root,
                line,
                turn_key=f"care-turn-{idx}",
                now_iso=NOW_ISO,
            )
            quarrel_acts = [
                a for a in acts
                if a.get("action") in ("attempt_apology_or_gift_repair", "request_drop", "settle_disagreement")
            ]
            self.assertEqual(quarrel_acts, [], f"Care offering triggered repair/drop for {line!r}: {acts}")

            post = extractor.run_post_turn_extraction(
                self.day_root,
                line,
                "谢谢，水先放着吧。",
                turn_id=f"t-care-{idx}",
                message_id=f"m-care-{idx}",
                now_iso=NOW_ISO,
            )
            post_quarrel_acts = [
                a for a in (post.get("actions") or [])
                if a.get("action") in ("attempt_apology_or_gift_repair", "request_drop", "settle_disagreement")
            ]
            self.assertEqual(post_quarrel_acts, [], f"Post-turn extraction triggered repair for {line!r}")

        # Verify emotional_tension.json bytes, open ruptures, and live frictions are 100% untouched!
        self.assertEqual(et_path.read_bytes(), before_bytes)
        proj_after = et.read_emotional_tension(self.day_root, now=NOW_DT, subject_view=True)
        self.assertEqual(
            proj_after["quarrel"]["open_relational_rupture_ids"],
            proj_before["quarrel"]["open_relational_rupture_ids"],
        )
        self.assertEqual(len(proj_after["quarrel"]["frictions"]), len(proj_before["quarrel"]["frictions"]))

        # Pure explicit non-care apology still records Ch.40 attempt_apology_or_gift_repair normally
        pure_apology_acts = extractor.run_state_actions(
            self.day_root,
            "对不起，那件事确实是我没提前商量好",
            turn_key="pure-apology-1",
            now_iso=NOW_ISO,
        )
        self.assertEqual(
            [a["action"] for a in pure_apology_acts],
            ["attempt_apology_or_gift_repair"],
        )


class TestW35CupStationeryMicroCueAndPreservation(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="w35-cup-")
        self.day_root = Path(self._tmp.name) / "day"
        (self.day_root / "phone").mkdir(parents=True, exist_ok=True)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_01_desk_ceramic_mug_stationery_cue_and_pen_cup_non_trigger(self) -> None:
        expected_cue = "桌边粗陶杯里正插着笔(找笔在此,倒水需先腾出或换杯)"
        self.assertLessEqual(len(expected_cue), 32)
        self.assertEqual(lcb._CUP_STATIONERY_MICRO_CUE, expected_cue)

        # 1) Pen inside wooden pen_cup (drinkware=False) -> NO mug-occupied cue!
        _write_json(
            self.day_root / "phone" / "stance_containment.json",
            {
                "containment_domain": {
                    "containers": [
                        {"container_id": "pen_cup", "label": "木质笔筒", "drinkware": False},
                        {"container_id": "ceramic_mug", "label": "粗陶马克杯", "drinkware": True},
                    ],
                    "items": [
                        {
                            "item_id": "fountain_pen",
                            "label": "墨水钢笔",
                            "item_class": "writing_tool",
                            "placement_kind": "container",
                            "parent_container_id": "pen_cup",
                        }
                    ],
                }
            },
        )
        snap_pen_cup = _snapshot_tree(self.day_root)
        ctx_pen_cup = lcb.build_lived_context(
            self.day_root, incoming_text="我的钢笔在哪", now_iso=NOW_ISO
        )
        self.assertEqual(_snapshot_tree(self.day_root), snap_pen_cup)
        self.assertNotIn(expected_cue, ctx_pen_cup)

        # 2) Pen inside ceramic_mug (drinkware=True) -> emits exact compact cue, zero-write!
        _write_json(
            self.day_root / "phone" / "stance_containment.json",
            {
                "containment_domain": {
                    "containers": [
                        {"container_id": "pen_cup", "label": "木质笔筒", "drinkware": False},
                        {"container_id": "ceramic_mug", "label": "粗陶马克杯", "drinkware": True},
                    ],
                    "items": [
                        {
                            "item_id": "fountain_pen",
                            "label": "墨水钢笔",
                            "item_class": "writing_tool",
                            "placement_kind": "container",
                            "parent_container_id": "ceramic_mug",
                        }
                    ],
                }
            },
        )
        snap_mug = _snapshot_tree(self.day_root)
        for query in ("看见我的钢笔了吗？", "想拿杯子倒水喝"):
            ctx_mug = lcb.build_lived_context(self.day_root, incoming_text=query, now_iso=NOW_ISO)
            self.assertEqual(_snapshot_tree(self.day_root), snap_mug)
            self.assertIn(expected_cue, ctx_mug, query)
            self.assertLessEqual(len(ctx_mug), lcb.MAX_LIVED_CONTEXT_CHARS)

        # 3) Also works via personal_objects_taxonomy repurposed ceramic_mug!
        tax_root = Path(self._tmp.name) / "tax_day"
        (tax_root / "phone").mkdir(parents=True, exist_ok=True)
        pot.register_or_repurpose_object(tax_root, object_id="ceramic_mug", now_iso=NOW_ISO)
        pot.store_item_in_object(
            tax_root, object_id="ceramic_mug", item_label_cn="木杆铅笔", now_iso=NOW_ISO
        )
        snap_tax = _snapshot_tree(tax_root)
        ctx_tax = lcb.build_lived_context(tax_root, incoming_text="铅笔放哪了", now_iso=NOW_ISO)
        self.assertEqual(_snapshot_tree(tax_root), snap_tax)
        self.assertIn(expected_cue, ctx_tax)

    def test_02_wave33_and_wave34b_features_preserved_intact(self) -> None:
        # Wave 34A bounded inquiry + Wave 34B >14d date scrubbing + selective archive unlock
        ade.open_bounded_inquiry(
            self.day_root,
            question="为什么旧书铺木阶雨天不打滑",
            topic_tag="bookshop_step",
            shared=True,
            operation_key="w35_inq_check",
            now_iso="2026-11-24T10:00:00Z",
        )
        v02_rp.record_episodic_trace(
            self.day_root,
            memory_id="mem_w35_oct",
            topic="海堤看日落写生",
            exact_detail='2026-10-14 10月14日 17:30 在海堤看日落写生说「橘色云层很厚」',
            gist_summary='2026-10-14 10月14日 在海堤看日落写生',
            occurred_at="2026-10-14T17:30:00+08:00",
            emotional_salience=0.62,
            shared=True,
            now_iso=NOW_ISO,
        )
        # Wave 33 shopkeeper unverified rumor
        _write_json(
            self.day_root / "world" / "v04_neighborhood_state.json",
            {
                "public_life": {
                    "bookstore": {
                        "shopkeeper_life": {
                            "heard_rumors": [
                                {
                                    "claim_cn": "河边木桥周末修栏杆",
                                    "source_name": "书铺店主",
                                    "verified_firsthand": False,
                                }
                            ]
                        }
                    }
                }
            },
        )
        snap = _snapshot_tree(self.day_root)
        ctx_spont = lcb.build_lived_context(
            self.day_root, incoming_text="最近镇上有什么听说和琢磨的事", now_iso=NOW_ISO
        )
        self.assertEqual(_snapshot_tree(self.day_root), snap)
        self.assertIn("正在琢磨:「为什么旧书铺木阶雨天不打滑」(已攒0条线索)", ctx_spont)
        self.assertIn("听说:书铺店主「河边木桥周末修栏杆」(待实地核实)", ctx_spont)
        self.assertIn("2026年10月中旬前后", ctx_spont)
        self.assertNotIn("2026-10-14", ctx_spont)
        self.assertNotIn("10月14日", ctx_spont)

        ctx_arch = lcb.build_lived_turn_context(
            self.day_root,
            incoming_text="翻手账看看海堤看日落是哪天",
            now_iso=NOW_ISO,
            consulted_archive_topics=("海堤看日落",),
            archive_source_cn="旧手账",
        )
        self.assertEqual(_snapshot_tree(self.day_root), snap)
        self.assertIn("刚翻过旧手账", ctx_arch)
        self.assertIn("2026-10-14", ctx_arch)

    def test_03_red_lines_zero_pronouns_pure_lf_budget_and_frozen_files(self) -> None:
        self.assertEqual(lcb.MAX_LIVED_CONTEXT_CHARS, 2800)

        owned_files = (
            REPO_ROOT / "chiyo_bundle" / "lived_context_bridge.py",
            REPO_ROOT / "components" / "life" / "scripts" / "v09_chat_turn_extractor.py",
            Path(__file__).resolve(),
        )
        forbidden_tokens = (chr(0x5979), chr(0x4ED6), chr(0x5343) + chr(0x4EE3))

        for fpath in owned_files:
            raw = fpath.read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), f"UTF-8 BOM found in {fpath}")
            self.assertNotIn(b"\r\n", raw, f"CRLF found in {fpath}")
            self.assertNotIn(b"\r", raw, f"CR found in {fpath}")
            text = raw.decode("utf-8")
            self.assertEqual(
                [ch for ch in text if unicodedata.category(ch) == "So"],
                [],
                f"unicode.So emoji/symbol found in {fpath}",
            )
            for bad_tok in forbidden_tokens:
                self.assertEqual(
                    text.count(bad_tok),
                    0,
                    f"Forbidden token U+{ord(bad_tok[0]):04X} found in {fpath}",
                )

        for rel_path, expected_sha in FROZEN_ANCHOR_SHA256.items():
            target = REPO_ROOT / rel_path
            if target.is_file():
                actual_sha = hashlib.sha256(target.read_bytes()).hexdigest()
                self.assertEqual(actual_sha, expected_sha, f"Frozen anchor modified: {rel_path}")


if __name__ == "__main__":
    unittest.main()
