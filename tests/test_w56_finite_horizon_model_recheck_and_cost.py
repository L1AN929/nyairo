#!/usr/bin/env python3
"""Wave 56: Finite-Horizon Revision, Model-Swap Recheck, Anti-Mold Echoes, Outreach & RMB Cost Ledger.

Covers:
1. Ch.23 & Ch.30 finite-horizon growth-stance revision (`FORMED`/`REVISED` only re-evaluates on
   unevaluated partner persuasion or strictly newer higher-tier evidence; resists bare ungrounded
   assertions without flip-flopping; shifts `FORMED -> REVISED` on grounded evidence) and
   `PrivateDailyItems` `ITEM_SOURCE_ACQUISITION` obtained-pages + facet-scoped
   `life_attention_stance_containment.revise_stance` leaving sibling facets intact.
2. Ch.24 & Ch.78 runtime model-swap voice recheck (`active_model` + `model_history` in zero-write
   view, bounded `OPEN` recheck pack `<=3` items on swap when anchors exist, `pending_recheck=False`
   cleared when no `OPEN` pack remains, quiet solo reflection settles `<=1` item per turn with
   `llm_calls == 0`).
3. Ch.78 anti-mold echoes (`suppress_unmatched_fallback=True` + `recently_surfaced_ids` cooldown,
   preserving `False` default) and Ch.27/Ch.43 outreach discipline (`shared is True` required on
   solo crafts/box/spectacle; `derive_weekly_low_mood_window` pauses upbeat outreach unless
   `self_lifted_window_key` matches).
4. Ch.94 persisted RMB/token cost honesty ledger (`state/v09_cost_honesty_ledger.json`, strict
   zero-write on empty roots, `power_saving_quiet` `<=2` daily planner cap, zero-write exposure in
   `v02_honest_ux_view.py` keeping `GET_ROUTES == 24` and Forget Barrier `fail_closed`).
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

REPO_ROOT = Path(__file__).resolve().parents[1]
for _entry in (
    str(REPO_ROOT),
    str(REPO_ROOT / "components"),
    str(REPO_ROOT / "components" / "life" / "scripts"),
    str(REPO_ROOT / "components" / "world" / "scripts"),
    str(REPO_ROOT / "components" / "phone"),
    str(REPO_ROOT / "tests"),
):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

from components.life.scripts import agency_cognition_budget as acb  # noqa: E402
from components.life.scripts import attention_view_projector as avp  # noqa: E402
from components.life.scripts import life_attention_stance_containment as lasc  # noqa: E402
from components.life.scripts import proactive_outreach_producer as outreach_prod  # noqa: E402
from components.life.scripts import v02_personality_drift_and_model_recheck as mrecheck  # noqa: E402
from components.life.scripts import v02_representation_lease_forget as rlf  # noqa: E402
from components.life.scripts import v02_runtime_governance_migration as rgm  # noqa: E402
from components.life.scripts import v02_v03_daily_loop_bridge as loop_bridge  # noqa: E402
from components.life.scripts import v08_emergent_echoes as echoes_engine  # noqa: E402
from components.life.scripts import v09_daily_living_llm_planner as dl_planner  # noqa: E402
from components.life.scripts import v09_true_stance_engine as tse  # noqa: E402
from components.phone import emotional_tension_view as et_view  # noqa: E402
from components.phone import v02_honest_ux_view as hux_view  # noqa: E402
from components.world.scripts import v03_economy_illness_bridge as v03_eco  # noqa: E402
from components.world.scripts import v05_home_craft_engine as hc_engine  # noqa: E402
from components.world.scripts import v05_living_town_engine as v05_town  # noqa: E402

TZ8 = timezone(timedelta(hours=8))


def _snapshot_tree(root: Path) -> dict[str, tuple[int, str]]:
    snap: dict[str, tuple[int, str]] = {}
    if not root.exists():
        return snap
    for p in sorted(root.rglob("*")):
        rel = str(p.relative_to(root)).replace("\\", "/")
        if p.is_file() and not p.is_symlink():
            data = p.read_bytes()
            snap[rel] = (len(data), hashlib.sha256(data).hexdigest())
        else:
            snap[rel] = (0, "dir")
    return snap


def _init_calm_outreach_root(root: Path, *, now_iso: str) -> None:
    (root / "phone").mkdir(parents=True, exist_ok=True)
    (root / "world").mkdir(parents=True, exist_ok=True)
    (root / "life").mkdir(parents=True, exist_ok=True)
    v03_eco.apply_v03_ecology_command(
        root,
        {"action": "configure_outbound_quota", "daily_proactive_quota": 2},
        actor_side="partner",
        now_iso=now_iso,
    )


class Wave56FiniteHorizonModelRecheckAndCostTests(unittest.TestCase):
    # ------------------------------------------------------------------
    # 1. Ch.23 Finite-Horizon Opinion Revision & Ch.30 Partial Revision
    # ------------------------------------------------------------------

    def test_01_ch23_finite_horizon_stance_resists_bare_assertion_and_revises_on_evidence(self) -> None:
        with tempfile.TemporaryDirectory(prefix="w56-ch23-") as td:
            root = Path(td)
            for d in ("life", "phone", "world", "state", "memory"):
                (root / d).mkdir(parents=True, exist_ok=True)

            t0 = "2026-11-20T10:00:00+08:00"
            reg = tse.apply_true_stance_command(
                root,
                {
                    "action": "register_unformed_topic",
                    "stance_id": "st_tea_roast",
                    "topic_cn": "乌龙茶焙火轻重",
                    "topic_key": "oolong_roast",
                    "shared_with_partner": True,
                    "operation_key": "op_reg_st_1",
                },
                actor_side="subject",
                now_iso=t0,
            )
            self.assertTrue(reg["ok"])

            formed = tse.apply_true_stance_command(
                root,
                {
                    "action": "advance_stance_from_experience",
                    "stance_id": "st_tea_roast",
                    "target_status": "FORMED",
                    "provenance_tier": "firsthand_lived",
                    "receipt_ref": "rcpt_tea_brew_01",
                    "stance_summary_cn": "轻焙火清香更耐喝，重焙火容易掩住叶底本味",
                    "shared_with_partner": True,
                    "operation_key": "op_form_st_1",
                },
                actor_side="subject",
                now_iso="2026-11-20T10:30:00+08:00",
            )
            self.assertEqual(formed["growth_stance"]["status"], "FORMED")

            # Without unevaluated persuasion or newer counter-evidence, FORMED stance emits 0 candidates.
            cands_idle = loop_bridge.collect_v02_v03_loop_candidates(
                root, now_iso="2026-11-20T11:00:00+08:00"
            )
            stance_cands_idle = [
                d
                for d in cands_idle["descriptors"].values()
                if d.get("action_family") == "reflect_unformed_stance"
            ]
            self.assertEqual(stance_cands_idle, [])

            # Partner logs a bare ungrounded assertion -> emits 1 bounded evaluation candidate.
            tse.apply_true_stance_command(
                root,
                {
                    "action": "partner_persuade_stance",
                    "stance_id": "st_tea_roast",
                    "argument_cn": "我个人觉得重焙火喝起来更暖胃顺口一点",
                    "operation_key": "op_pers_bare_1",
                },
                actor_side="partner",
                now_iso="2026-11-20T11:15:00+08:00",
            )
            cands_bare = loop_bridge.collect_v02_v03_loop_candidates(
                root, now_iso="2026-11-20T11:20:00+08:00"
            )
            bare_desc = next(
                (
                    d
                    for d in cands_bare["descriptors"].values()
                    if d.get("action_family") == "reflect_unformed_stance"
                ),
                None,
            )
            self.assertIsNotNone(bare_desc)
            assert bare_desc is not None
            ev_bare = loop_bridge.v02_v03_round_event_for_selected_candidate(
                cands_bare,
                bare_desc["source_ref"],
                now_iso="2026-11-20T11:25:00+08:00",
            )
            assert ev_bare is not None
            ev_bare.update({"effect_state": "APPLIED", "receipt_ref": "rcpt_eval_bare_1"})
            settle_bare = loop_bridge.settle_v02_v03_round_consequences(
                root, ev_bare, now_iso="2026-11-20T11:25:00+08:00"
            )
            self.assertTrue(settle_bare["ok"], settle_bare)

            view_after_bare = tse.read_true_stance_zero_write(
                root, actor_side="subject", now_iso="2026-11-20T11:26:00+08:00"
            )
            st_after_bare = view_after_bare["growth_stances"][0]
            self.assertEqual(st_after_bare["status"], "FORMED")
            self.assertTrue(all(p["evaluated"] for p in st_after_bare["partner_persuasions"]))

            # Finite horizon: once evaluated, no repeat candidate is emitted!
            cands_after_bare = loop_bridge.collect_v02_v03_loop_candidates(
                root, now_iso="2026-11-20T11:30:00+08:00"
            )
            self.assertEqual(
                [
                    d
                    for d in cands_after_bare["descriptors"].values()
                    if d.get("action_family") == "reflect_unformed_stance"
                ],
                [],
            )

            # Newer higher-tier read_knowledge counter-evidence + grounded persuasion -> FORMED -> REVISED.
            (root / "phone" / "v03_encounters.json").write_text(
                json.dumps(
                    {
                        "encounters": [
                            {
                                "material_id": "mat_roast_notes_v2",
                                "title_cn": "乌龙茶焙火轻重与陈放回甘札记",
                                "summary": "陈年岩茶经中足火慢炖退火后能兼顾清甜与温润",
                                "stage": "NUANCED_RECOGNITION",
                                "updated_at": "2026-11-20T12:00:00+08:00",
                            }
                        ]
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            tse.apply_true_stance_command(
                root,
                {
                    "action": "partner_persuade_stance",
                    "stance_id": "st_tea_roast",
                    "argument_cn": "退火后的中足火乌龙其实不会抢味，可以对照茶书试试",
                    "evidence_ref": "mat_roast_notes_v2",
                    "operation_key": "op_pers_grounded_2",
                },
                actor_side="partner",
                now_iso="2026-11-20T12:05:00+08:00",
            )
            cands_grounded = loop_bridge.collect_v02_v03_loop_candidates(
                root, now_iso="2026-11-20T12:10:00+08:00"
            )
            gr_desc = next(
                (
                    d
                    for d in cands_grounded["descriptors"].values()
                    if d.get("action_family") == "reflect_unformed_stance"
                ),
                None,
            )
            self.assertIsNotNone(gr_desc)
            assert gr_desc is not None
            ev_gr = loop_bridge.v02_v03_round_event_for_selected_candidate(
                cands_grounded,
                gr_desc["source_ref"],
                now_iso="2026-11-20T12:15:00+08:00",
            )
            assert ev_gr is not None
            ev_gr.update(
                {
                    "effect_state": "APPLIED",
                    "receipt_ref": "rcpt_rev_st_2",
                    "stance_summary_cn": "日常口粮偏爱轻焙火，但退过火的中足火在阴雨天确实温润耐泡",
                }
            )
            settle_gr = loop_bridge.settle_v02_v03_round_consequences(
                root, ev_gr, now_iso="2026-11-20T12:15:00+08:00"
            )
            self.assertTrue(settle_gr["ok"], settle_gr)

            view_revised = tse.read_true_stance_zero_write(
                root, actor_side="subject", now_iso="2026-11-20T12:20:00+08:00"
            )
            st_rev = view_revised["growth_stances"][0]
            self.assertEqual(st_rev["status"], "REVISED")
            self.assertGreaterEqual(len(st_rev.get("prior_stances") or []), 1)
            self.assertTrue(all(p["evaluated"] for p in st_rev["partner_persuasions"]))

            # Finite horizon holds after REVISED too: no endless re-evaluation candidate!
            cands_post_rev = loop_bridge.collect_v02_v03_loop_candidates(
                root, now_iso="2026-11-20T12:30:00+08:00"
            )
            self.assertEqual(
                [
                    d
                    for d in cands_post_rev["descriptors"].values()
                    if d.get("action_family") == "reflect_unformed_stance"
                ],
                [],
            )

    def test_02_ch30_private_daily_items_pages_and_facet_scoped_revise_stance(self) -> None:
        with tempfile.TemporaryDirectory(prefix="w56-ch30-empty-") as empty_td:
            empty_root = Path(empty_td)
            before = _snapshot_tree(empty_root)
            idx_empty = avp.discover_obtained_pages_index(empty_root)
            self.assertEqual(idx_empty, {})
            self.assertEqual(_snapshot_tree(empty_root), before)

        with tempfile.TemporaryDirectory(prefix="w56-ch30-") as td:
            root = Path(td)
            for d in ("life", "phone", "supply"):
                (root / d).mkdir(parents=True, exist_ok=True)

            # Seed supply reading material at page 1 initially
            (root / "supply" / "reading_materials.json").write_text(
                json.dumps(
                    {
                        "materials": [
                            {
                                "material_id": "book_moss_01",
                                "title": "苔藓庭院手记",
                                "source_revision": "rev_1",
                                "obtained_pages": [1, 2],
                                "total_pages": 20,
                            }
                        ]
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            t0 = "2026-11-20T09:00:00+08:00"
            p_app = lasc.apply_attention_stance_containment_action(
                root,
                {
                    "action": "propose_stance",
                    "scope_ref": "book_moss_01",
                    "source_revision": "rev_1",
                    "page_or_anchor": "cover",
                    "facet": "appearance",
                    "text": "亚麻布脊配淡绿压凹字很耐看",
                    "shared_with_partner": True,
                    "operation_key": "op_prop_app",
                },
                now=t0,
                subject_view=True,
            )
            p_cnt = lasc.apply_attention_stance_containment_action(
                root,
                {
                    "action": "propose_stance",
                    "scope_ref": "book_moss_01",
                    "source_revision": "rev_1",
                    "page_or_anchor": "p.1",
                    "facet": "content",
                    "text": "开头几页像普通浇水备忘，略显平淡",
                    "shared_with_partner": True,
                    "operation_key": "op_prop_cnt",
                },
                now=t0,
                subject_view=True,
            )
            app_stance_id = p_app["stance"]["stance_id"]
            cnt_stance_id = p_cnt["stance"]["stance_id"]

            # Obtain pages 3..8 via PrivateDailyItems ITEM_SOURCE_ACQUISITION
            (root / "life" / "private_daily_items.json").write_text(
                json.dumps(
                    {
                        "doc_type": "nyairo.private_daily_items.v1",
                        "items": [
                            {
                                "item_id": "src_acq_moss_p8",
                                "item_type": "source_acquisition",
                                "available": True,
                                "scope_ref": "book_moss_01",
                                "obtained_pages": [3, 4, 5, 6, 7, 8],
                                "total_pages": 20,
                            }
                        ],
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            idx = avp.discover_obtained_pages_index(root)
            self.assertIn("book_moss_01", idx)
            self.assertEqual(idx["book_moss_01"]["obtained_pages"], [1, 2, 3, 4, 5, 6, 7, 8])
            ok_p8, reason_p8, _ = avp.verify_page_obtained(
                root, scope_ref="book_moss_01", page_or_anchor="p.8"
            )
            self.assertTrue(ok_p8, reason_p8)

            # Settle reading revisit -> revises ONLY content facet, leaving appearance untouched!
            settle_rev = loop_bridge.settle_v02_v03_round_consequences(
                root,
                {
                    "operation_key": "op_read_revisit_moss_p8",
                    "effect_state": "APPLIED",
                    "receipt_ref": "rcpt_read_moss_p8",
                    "action_kind": "REVISIT_READING_MATERIAL",
                    "scope_ref": "book_moss_01",
                    "revised_stance_text": "读到第8页阴湿石缝配土才发现作者实测很扎实，开头保留但后段值得细读",
                },
                now_iso="2026-11-20T10:30:00+08:00",
            )
            self.assertTrue(settle_rev["ok"], settle_rev)
            self.assertIn("life.attention_stance_containment", settle_rev["slices_updated"])

            state_after, _, _ = lasc.read_attention_stance_containment_state(root)
            proj = lasc.project_attention_stance_containment(
                root, state_after, now_iso="2026-11-20T10:31:00+08:00", subject_view=True
            )
            by_facet = {row["facet"]: row for row in proj["stance_revisions"]["current_stances"]}
            self.assertEqual(set(by_facet.keys()), {"appearance", "content"})
            # Sibling appearance facet is 100% intact (same stance_id, lineage_depth == 0)!
            self.assertEqual(by_facet["appearance"]["stance_id"], app_stance_id)
            self.assertEqual(by_facet["appearance"]["lineage_depth"], 0)
            # Content facet advanced cleanly with lineage!
            self.assertNotEqual(by_facet["content"]["stance_id"], cnt_stance_id)
            self.assertEqual(by_facet["content"]["replaces_stance_id"], cnt_stance_id)
            self.assertEqual(by_facet["content"]["page_or_anchor"], "p.8")

    # ------------------------------------------------------------------
    # 2. Ch.24 & Ch.78 Runtime Model-Swap Voice Recheck
    # ------------------------------------------------------------------

    def test_03_ch24_ch78_model_swap_opens_bounded_pack_and_solo_reflection_clears_pending(self) -> None:
        with tempfile.TemporaryDirectory(prefix="w56-mswap-") as td:
            root = Path(td)
            (root / "state").mkdir(parents=True, exist_ok=True)
            (root / "life").mkdir(parents=True, exist_ok=True)

            # Seed 4 shifts so we also verify sampling cap <= 3 items on auto swap pack
            for idx in range(4):
                mrecheck.record_taste_or_standard_shift(
                    root,
                    {
                        "axis": "standard",
                        "domain": f"tea_habit_{idx}",
                        "previous_stance_cn": f"旧习惯{idx}",
                        "new_stance_cn": f"新习惯{idx}（偏清淡短句）",
                        "evidence_ref": f"ep_shift_{idx}",
                        "shared": True,
                    },
                    actor_side="subject",
                    now_iso=f"2026-11-20T08:0{idx}:00+08:00",
                )

            init_res = mrecheck.detect_and_record_runtime_model_swap(
                root, "carrier-alpha-v1", now_iso="2026-11-20T09:00:00+08:00"
            )
            self.assertEqual(init_res["status"], "initialized")
            self.assertFalse(init_res["pending_recheck"])

            swap_res = mrecheck.detect_and_record_runtime_model_swap(
                root, "carrier-beta-v2", now_iso="2026-11-20T10:00:00+08:00"
            )
            self.assertEqual(swap_res["status"], "swapped")
            self.assertTrue(swap_res["pending_recheck"])

            # Zero-write view check
            snap_before_view = _snapshot_tree(root)
            view0 = mrecheck.read_personality_drift_and_recheck_view(
                root, has_subject_capability=True, now_iso="2026-11-20T10:01:00+08:00"
            )
            self.assertEqual(_snapshot_tree(root), snap_before_view)
            self.assertTrue(view0["zero_write"])
            self.assertEqual(view0["active_model"]["model_id"], "carrier-beta-v2")
            self.assertEqual(view0["active_model"]["previous_model_id"], "carrier-alpha-v1")
            self.assertTrue(view0["active_model"]["pending_recheck"])
            self.assertEqual(len(view0["model_history"]), 1)
            self.assertEqual(view0["model_history"][0]["model_id"], "carrier-alpha-v1")
            self.assertEqual(view0["open_recheck_count"], 1)
            pack0 = view0["recheck_packs"][0]
            self.assertEqual(pack0["status"], "OPEN")
            self.assertGreaterEqual(len(pack0["items"]), 1)
            self.assertLessEqual(len(pack0["items"]), 3)
            self.assertEqual(len(pack0["items"]), 3)

            # Quiet solo ticks settle at most 1 item per tick (llm_calls == 0)
            tick1 = loop_bridge.run_v02_v03_daily_tick(root, now_iso="2026-11-20T11:00:00+08:00")
            self.assertEqual(tick1["llm_calls"], 0)
            self.assertTrue(tick1["model_recheck_reflection"]["settled"])
            view1 = mrecheck.read_personality_drift_and_recheck_view(
                root, has_subject_capability=True, now_iso="2026-11-20T11:01:00+08:00"
            )
            self.assertEqual(view1["recheck_packs"][0]["aligned_count"], 1)
            self.assertEqual(view1["recheck_packs"][0]["status"], "OPEN")
            self.assertTrue(view1["active_model"]["pending_recheck"])

            # Settle 2nd item via quiet solo round consequence
            settle2 = loop_bridge.settle_v02_v03_round_consequences(
                root,
                {
                    "operation_key": "op_solo_refl_2",
                    "effect_state": "APPLIED",
                    "receipt_ref": "rcpt_solo_refl_2",
                    "action_kind": "QUIET_REFLECTION",
                    "shared": False,
                },
                now_iso="2026-11-20T12:00:00+08:00",
            )
            self.assertTrue(settle2["ok"], settle2)
            self.assertIn("v02_personality_drift_recheck", settle2["slices_updated"])

            # Settle 3rd (final) item -> pack COMPLETED and active_model.pending_recheck == False!
            tick3 = loop_bridge.run_v02_v03_daily_tick(root, now_iso="2026-11-20T13:00:00+08:00")
            self.assertEqual(tick3["model_recheck_reflection"]["pack_status"], "COMPLETED")
            view3 = mrecheck.read_personality_drift_and_recheck_view(
                root, has_subject_capability=True, now_iso="2026-11-20T13:01:00+08:00"
            )
            self.assertEqual(view3["open_recheck_count"], 0)
            self.assertEqual(view3["completed_recheck_count"], 1)
            self.assertFalse(view3["active_model"]["pending_recheck"])
            self.assertIsNone(view3["active_model"]["pending_recheck_at"])

    # ------------------------------------------------------------------
    # 3. Ch.78 Anti-Mold Echoes & Ch.27/43 Outreach Discipline
    # ------------------------------------------------------------------

    def test_04_ch78_anti_mold_echoes_suppress_fallback_and_cooldown(self) -> None:
        with tempfile.TemporaryDirectory(prefix="w56-echoes-") as td:
            root = Path(td)
            (root / "phone").mkdir(parents=True, exist_ok=True)
            projected, _ = echoes_engine.apply_emergent_echoes_mutation(
                root,
                {
                    "action": "record_memory_reinterpretation",
                    "episode_ref": "ep_pottery_glaze",
                    "episode_title_cn": "草木灰釉试片",
                    "original_fact_cn": "第一次开窑觉得釉色发灰",
                    "prior_view_cn": "以为烧坏了搁在架上",
                    "new_view_cn": "阴天插芦苇反而很衬草木灰釉色",
                    "trigger_summary_cn": "阴天换花器时重新端详",
                    "shared_with_partner": True,
                },
                actor_side="subject",
                now_iso="2026-11-20T09:00:00+08:00",
            )
            reinterp_id = projected["memory_reinterpretations"][0]["reinterpretation_id"]

            # Legacy default (suppress_unmatched_fallback=False) keeps fallback for unit callers
            legacy = echoes_engine.match_situational_echoes_zero_write(
                root,
                incoming_text="今天有点安静",
                include_private=True,
            )
            self.assertEqual(len(legacy["matched_reinterpretations"]), 1)

            # Wave 56 anti-mold mode: unmatched text surfaces ZERO moldy reinterpretations!
            suppressed = echoes_engine.match_situational_echoes_zero_write(
                root,
                incoming_text="今天有点安静",
                include_private=True,
                suppress_unmatched_fallback=True,
            )
            self.assertEqual(suppressed["matched_reinterpretations"], [])

            # Real hook match surfaces cleanly
            hook_hit = echoes_engine.match_situational_echoes_zero_write(
                root,
                incoming_text="刚才看了一眼架上的草木灰釉试片",
                include_private=True,
                suppress_unmatched_fallback=True,
            )
            self.assertEqual(len(hook_hit["matched_reinterpretations"]), 1)

            # Consecutive-turn cooldown suppresses recently surfaced IDs
            cooled = echoes_engine.match_situational_echoes_zero_write(
                root,
                incoming_text="刚才看了一眼架上的草木灰釉试片",
                include_private=True,
                suppress_unmatched_fallback=True,
                recently_surfaced_ids=[reinterp_id],
            )
            self.assertEqual(cooled["matched_reinterpretations"], [])

    def test_05_ch27_non_performative_outreach_and_ch43_low_mood_pause(self) -> None:
        # Part A: Solo unshared crafts/box/spectacle stay quiet; explicitly shared ones enqueue
        with tempfile.TemporaryDirectory(prefix="w56-outreach-priv-") as td:
            root = Path(td)
            t0 = "2026-11-20T17:30:00+08:00"
            _init_calm_outreach_root(root, now_iso="2026-11-20T16:00:00+08:00")

            # Write solo unshared home_craft (completed object + herb cutting without shared=True)
            (root / "world" / "v05_home_craft.json").write_text(
                json.dumps(
                    {
                        "schema": "nyairo.world.v05_home_craft.v1",
                        "revision": 2,
                        "object_patina": [
                            {
                                "object_id": "obj_solo_bookmark",
                                "name_cn": "独处压花书签",
                                "completed": True,
                                "status": "finished",
                                "updated_at": "2026-11-20T17:00:00+08:00",
                            }
                        ],
                        "herb_pots": [
                            {
                                "pot_id": "pot_solo_mint",
                                "nickname_cn": "窗台薄荷",
                                "last_cutting_at": "2026-11-20T17:05:00+08:00",
                            }
                        ],
                        "cowork_wrap_sheets": [],
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            # Write unshared card_organizer_box
            (root / "world" / "v04_neighborhood_state.json").write_text(
                json.dumps(
                    {
                        "revision": 2,
                        "craft_bench": {
                            "card_organizer_box": {
                                "step": "finished",
                                "updated_at": "2026-11-20T17:10:00+08:00",
                            }
                        },
                        "environment": {"weather": "clear"},
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            # Solo town pulse without shared=True
            v05_town.advance_town_pulse(root, elapsed_hours=1.0, now_iso="2026-11-20T17:15:00+08:00")
            town_doc = json.loads((root / "world" / "v05_living_town.json").read_text(encoding="utf-8"))
            town_doc["edge_walk_counts"] = {"home->park": 1}
            (root / "world" / "v05_living_town.json").write_text(
                json.dumps(town_doc, ensure_ascii=False), encoding="utf-8"
            )

            hb_solo = outreach_prod.evaluate_heartbeat_outreach_triggers(root, now_iso=t0)
            self.assertEqual(hb_solo["status"], "calm_noop", hb_solo)
            self.assertEqual(hb_solo["enqueued_count"], 0)

            # Mark card_organizer_box explicitly shared=True -> heartbeat enqueues cleanly!
            v04_doc = json.loads((root / "world" / "v04_neighborhood_state.json").read_text(encoding="utf-8"))
            v04_doc["craft_bench"]["card_organizer_box"]["shared"] = True
            (root / "world" / "v04_neighborhood_state.json").write_text(
                json.dumps(v04_doc, ensure_ascii=False), encoding="utf-8"
            )
            hb_shared = outreach_prod.evaluate_heartbeat_outreach_triggers(root, now_iso=t0)
            self.assertEqual(hb_shared["status"], "enqueued", hb_shared)

        # Part B: Ch.43 dynamic weekly low-mood window pauses outreach until self_lifted_window_key matches
        with tempfile.TemporaryDirectory(prefix="w56-low-mood-") as td2:
            root2 = Path(td2)
            base_dt = datetime(2026, 11, 16, 12, 0, tzinfo=TZ8)
            chosen_seed = ""
            chosen_win: dict[str, Any] = {}
            for i in range(200):
                probe_seed = f"w56-seed-{i}"
                win = et_view.derive_weekly_low_mood_window(probe_seed, base_dt)
                if win is not None and 10 <= win["_start_dt"].hour <= 16:
                    chosen_seed = probe_seed
                    chosen_win = win
                    break
            self.assertTrue(chosen_seed, "Expected deterministic low-mood window seed")

            spell_dt: datetime = chosen_win["_start_dt"] + timedelta(minutes=30)
            spell_iso = spell_dt.isoformat(timespec="seconds")
            _init_calm_outreach_root(
                root2,
                now_iso=(spell_dt - timedelta(hours=2)).isoformat(timespec="seconds"),
            )
            # Initialize schema-valid emotional_tension.json with chosen_seed
            et_doc, _ = et_view.read_emotional_tension_state(root2)
            et_doc = dict(et_doc)
            et_doc["instance_seed"] = chosen_seed
            et_path = root2 / "phone" / "emotional_tension.json"
            et_path.write_text(json.dumps(et_doc, ensure_ascii=False), encoding="utf-8")

            paused = outreach_prod.evaluate_and_enqueue_lived_outreach(
                root2,
                trigger_kind="vivid_morning_dream",
                context_facts={
                    "dream_id": "drm_low_mood_1",
                    "fragment_cn": "梦见檐角风铃在薄雾里轻轻晃了一下",
                    "vivid": True,
                },
                now_iso=spell_iso,
            )
            self.assertFalse(paused["enqueued"], paused)
            self.assertTrue(paused["suppressed"], paused)
            self.assertEqual(paused["reason_code"], "SUPPRESSED_BY_LOW_MOOD_SPELL")

            # Once self_lifted_window_key matches window_key, outreach resumes cleanly!
            et_doc["low_mood_domain"]["self_lifted_window_key"] = chosen_win["window_key"]
            et_path.write_text(json.dumps(et_doc, ensure_ascii=False), encoding="utf-8")
            resumed = outreach_prod.evaluate_and_enqueue_lived_outreach(
                root2,
                trigger_kind="vivid_morning_dream",
                context_facts={
                    "dream_id": "drm_low_mood_1",
                    "fragment_cn": "梦见檐角风铃在薄雾里轻轻晃了一下",
                    "vivid": True,
                },
                now_iso=spell_iso,
            )
            self.assertTrue(resumed["enqueued"], resumed)

    # ------------------------------------------------------------------
    # 4. Ch.94 RMB/Token Cost Honesty Ledger & power_saving_quiet Cap
    # ------------------------------------------------------------------

    def test_06_ch94_cost_ledger_zero_write_empty_root_rmb_math_planner_cap_and_ux_view(self) -> None:
        # 1) Empty/unbootstrapped root -> 100% zero-write on BOTH read and record_turn_cost_telemetry!
        with tempfile.TemporaryDirectory(prefix="w56-cost-empty-") as empty_td:
            empty_root = Path(empty_td)
            snap0 = _snapshot_tree(empty_root)
            read_empty = acb.read_cost_honesty_ledger_zero_write(
                empty_root, now_iso="2026-11-20T10:00:00+08:00"
            )
            self.assertTrue(read_empty["zero_write"])
            self.assertFalse(read_empty["state_exists"])
            rec_empty = acb.record_turn_cost_telemetry(
                empty_root,
                usage={"prompt_tokens": 1000, "cached_tokens": 400, "completion_tokens": 200},
                model_id="deepseek-chat",
                source="chat",
                now_iso="2026-11-20T10:01:00+08:00",
            )
            self.assertFalse(rec_empty["recorded"])
            self.assertTrue(rec_empty["zero_write"])
            self.assertEqual(_snapshot_tree(empty_root), snap0)

        # 2) Initialized root -> tracks tokens, cache_hit_ratio, today_rmb, rolling_30d_rmb, local_zero_cost_calls
        with tempfile.TemporaryDirectory(prefix="w56-cost-live-") as td:
            root = Path(td)
            for d in ("life", "phone", "world", "state"):
                (root / d).mkdir(parents=True, exist_ok=True)

            # Prior-day turn within 30d window
            acb.record_turn_cost_telemetry(
                root,
                usage={"prompt_tokens": 10000, "cached_tokens": 5000, "completion_tokens": 2000},
                model_id="deepseek-chat",
                source="chat",
                now_iso="2026-11-18T20:00:00+08:00",
            )
            # Today's cloud turn + local zero-cost turn
            acb.record_turn_cost_telemetry(
                root,
                usage={"prompt_tokens": 8000, "cached_tokens": 6000, "completion_tokens": 1000},
                model_id="deepseek-chat",
                source="chat",
                now_iso="2026-11-20T09:30:00+08:00",
            )
            acb.record_turn_cost_telemetry(
                root,
                usage={"prompt_tokens": 0, "cached_tokens": 0, "completion_tokens": 0},
                model_id="local-ollama-qwen",
                source="local_zero_cost",
                now_iso="2026-11-20T09:35:00+08:00",
            )

            ledger_view = acb.read_cost_honesty_ledger_zero_write(
                root, now_iso="2026-11-20T10:00:00+08:00"
            )
            self.assertTrue(ledger_view["state_exists"])
            self.assertEqual(ledger_view["prompt_tokens"], 8000)
            self.assertEqual(ledger_view["cached_tokens"], 6000)
            self.assertEqual(ledger_view["completion_tokens"], 1000)
            self.assertAlmostEqual(ledger_view["cache_hit_ratio"], 0.75, places=3)
            self.assertGreater(ledger_view["today_rmb"], 0.0)
            self.assertGreater(ledger_view["rolling_30d_rmb"], ledger_view["today_rmb"])
            self.assertGreaterEqual(ledger_view["local_zero_cost_calls"], 1)

            # Expose inside v02_honest_ux_view with 100% zero-write GET
            snap_pre_ux = _snapshot_tree(root)
            code_ux, ux_body = hux_view.read_v02_honest_ux_view(
                root, has_subject_capability=False, now_iso="2026-11-20T10:05:00+08:00"
            )
            self.assertEqual(code_ux, 200)
            self.assertEqual(_snapshot_tree(root), snap_pre_ux)
            ux_cost = ux_body["data"]["cost_honesty_ledger"]
            self.assertEqual(ux_cost["prompt_tokens"], 8000)
            self.assertAlmostEqual(ux_cost["cache_hit_ratio"], 0.75, places=3)
            self.assertNotIn("last_model_id", ux_cost)

            # Enable power_saving_quiet -> planner allows <= 2 autonomous background calls/day, blocks 3rd!
            acb.set_power_saving_quiet_mode(root, enabled=True, now_iso="2026-11-20T10:10:00+08:00")
            provider_calls = 0

            def _fake_proposal(payload: dict[str, Any]) -> dict[str, Any]:
                nonlocal provider_calls
                provider_calls += 1
                return {
                    "decision": "KEEP_CURRENT",
                    "thought_cn": "趁上午安静泡杯茶继续整理手记",
                    "model": "deepseek-chat",
                    "usage": {"prompt_tokens": 600, "cached_tokens": 300, "completion_tokens": 80, "total_tokens": 680},
                }

            base_ctx = {
                "local_date": "2026-11-20",
                "weather_cn": "晴",
            }
            zero_cd_env = {"NYAIRO_LLM_COOLDOWN_MINUTES": "0"}
            r1 = dl_planner.replan_moment_with_llm(
                root,
                base_ctx,
                now_iso="2026-11-20T10:15:00+08:00",
                llm_proposal_fn=_fake_proposal,
                env=zero_cd_env,
            )
            r2 = dl_planner.replan_moment_with_llm(
                root,
                base_ctx,
                now_iso="2026-11-20T12:15:00+08:00",
                llm_proposal_fn=_fake_proposal,
                env=zero_cd_env,
            )
            r3 = dl_planner.replan_moment_with_llm(
                root,
                base_ctx,
                now_iso="2026-11-20T15:15:00+08:00",
                llm_proposal_fn=_fake_proposal,
                env=zero_cd_env,
            )
            self.assertTrue(r1["used_llm"], r1)
            self.assertTrue(r2["used_llm"], r2)
            self.assertFalse(r3["used_llm"], r3)
            self.assertEqual(r3["reason_code"], "POWER_SAVING_QUIET_CAP_REACHED")
            self.assertEqual(provider_calls, 2)

    # ------------------------------------------------------------------
    # 5. Route Invariant (`GET_ROUTES == 24`) & 9-File Hygiene Gate
    # ------------------------------------------------------------------

    def test_07_get_routes_invariant_and_owned_files_utf8_lf_no_emoji_hygiene(self) -> None:
        from scripts import v02_wall_clock_soak as soak

        self.assertEqual(len(soak.GET_ROUTES), 24)

        owned_files = (
            REPO_ROOT / "components" / "life" / "scripts" / "v02_v03_daily_loop_bridge.py",
            REPO_ROOT / "components" / "life" / "scripts" / "attention_view_projector.py",
            REPO_ROOT / "components" / "life" / "scripts" / "v02_personality_drift_and_model_recheck.py",
            REPO_ROOT / "components" / "life" / "scripts" / "v02_runtime_governance_migration.py",
            REPO_ROOT / "components" / "life" / "scripts" / "v08_emergent_echoes.py",
            REPO_ROOT / "components" / "life" / "scripts" / "proactive_outreach_producer.py",
            REPO_ROOT / "components" / "life" / "scripts" / "agency_cognition_budget.py",
            REPO_ROOT / "components" / "life" / "scripts" / "v09_daily_living_llm_planner.py",
            REPO_ROOT / "components" / "phone" / "v02_honest_ux_view.py",
            REPO_ROOT / "scripts" / "nyairo_day.py",
            REPO_ROOT / "tests" / "test_w56_finite_horizon_model_recheck_and_cost.py",
        )
        for fpath in owned_files:
            raw = fpath.read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), f"BOM found in {fpath.name}")
            self.assertNotIn(b"\r\n", raw, f"CRLF found in {fpath.name}")
            text = raw.decode("utf-8")
            bad_so = [ch for ch in text if unicodedata.category(ch) == "So"]
            self.assertEqual(bad_so, [], f"Emoji/So char {bad_so[:3]} found in {fpath.name}")

    def test_08_w59_p0_1_and_p2_6_cost_empty_subdir_isolation_and_honest_ux_power_saving(self) -> None:
        with tempfile.TemporaryDirectory(prefix="w59-cost-ux-") as td:
            inst_root = Path(td) / "inst"
            for d in ("life", "phone", "world", "state", "run"):
                (inst_root / d).mkdir(parents=True, exist_ok=True)
            (inst_root / "instance.json").write_text(
                json.dumps({"schema_version": "phone.instance.v1", "root": str(inst_root)}) + "\n",
                encoding="utf-8",
            )
            (inst_root / "run" / "nyairo-day.instance.json").write_text(
                json.dumps({"schema": "nyairo.day.managed.v1"}) + "\n",
                encoding="utf-8",
            )

            # P0-1: Empty subdir inside managed parent never binds to parent cost ledger
            empty_sub = inst_root / "empty_subdir_probe"
            empty_sub.mkdir()
            snap_parent = _snapshot_tree(inst_root)
            ro_sub = acb.read_cost_honesty_ledger_zero_write(
                empty_sub, now_iso="2026-11-21T09:00:00+08:00"
            )
            self.assertFalse(ro_sub["state_exists"])
            rec_sub = acb.record_turn_cost_telemetry(
                empty_sub,
                usage={"prompt_tokens": 900, "completion_tokens": 120},
                model_id="deepseek-chat",
                source="chat",
                now_iso="2026-11-21T09:01:00+08:00",
            )
            self.assertFalse(rec_sub["recorded"])
            self.assertEqual(rec_sub["reason_code"], "UNINITIALIZED_ROOT")
            self.assertEqual(_snapshot_tree(inst_root), snap_parent)

            # P2-6: strict boolean validation on set_power_saving_quiet (zero-write on bad input)
            for bad_payload in (
                {"action": "set_power_saving_quiet"},
                {"action": "set_power_saving_quiet", "enabled": 1},
                {"action": "set_power_saving_quiet", "enabled": "true"},
            ):
                code_bad, body_bad = hux_view.mutate_v02_honest_ux_view(
                    inst_root, bad_payload, actor_side="partner", now_iso="2026-11-21T09:05:00+08:00"
                )
                self.assertEqual(code_bad, 400)
                self.assertFalse(body_bad["ok"])
            self.assertEqual(_snapshot_tree(inst_root), snap_parent)

            # Valid partner toggle -> 200 APPLIED, persists cap == 2, strips last_model_id
            code_on, body_on = hux_view.mutate_v02_honest_ux_view(
                inst_root,
                {
                    "action": "set_power_saving_quiet",
                    "enabled": True,
                    "operation_key": "op_psq_on_1",
                },
                actor_side="partner",
                now_iso="2026-11-21T09:10:00+08:00",
            )
            self.assertEqual(code_on, 200, body_on)
            self.assertTrue(body_on["ok"])
            self.assertTrue(body_on["data"]["power_saving_quiet"])
            self.assertEqual(body_on["data"]["autonomous_bg_llm_daily_cap"], 2)
            self.assertNotIn("last_model_id", body_on["data"]["cost_honesty_ledger"])

            # Idempotent replay
            code_dup, body_dup = hux_view.mutate_v02_honest_ux_view(
                inst_root,
                {
                    "action": "set_power_saving_quiet",
                    "enabled": True,
                    "operation_key": "op_psq_on_1",
                },
                actor_side="partner",
                now_iso="2026-11-21T09:11:00+08:00",
            )
            self.assertEqual(code_dup, 200)
            self.assertEqual(body_dup["command_status"], "DUPLICATE")

            # Corrupt Forget Barrier -> 503 FORGET_BARRIER_FAIL_CLOSED with zero mutation
            rlf_file = inst_root.joinpath(*rlf.STATE_REL_PATH)
            rlf_file.parent.mkdir(parents=True, exist_ok=True)
            rlf_file.write_text("{corrupt-barrier", encoding="utf-8")
            snap_fc = _snapshot_tree(inst_root)
            code_fc, body_fc = hux_view.mutate_v02_honest_ux_view(
                inst_root,
                {"action": "set_power_saving_quiet", "enabled": False, "operation_key": "op_psq_fc"},
                actor_side="partner",
                now_iso="2026-11-21T09:15:00+08:00",
            )
            self.assertEqual(code_fc, 503)
            self.assertEqual(body_fc["reason_code"], "FORGET_BARRIER_FAIL_CLOSED")
            self.assertEqual(_snapshot_tree(inst_root), snap_fc)

    def test_09_w59_p2_7_carrier_check_model_switch_syncs_active_model_and_pending_recheck(self) -> None:
        with tempfile.TemporaryDirectory(prefix="w59-carrier-sync-") as td:
            root = Path(td)
            for d in ("phone", "state", "life"):
                (root / d).mkdir(parents=True, exist_ok=True)

            baseline_model = str(rgm.DEFAULT_CARRIER_FINGERPRINT["model_id"])
            # 1) Baseline carrier check (no switch) + 2) Carrier switch via record_carrier_check
            rgm.apply_runtime_migration_mutation(
                root,
                {
                    "action": "record_carrier_check",
                    "model_id": baseline_model,
                    "provider_id": "provider_a",
                    "operation_key": "op_cc_1",
                },
                actor_side="subject",
                now_iso="2026-11-21T10:00:00+08:00",
            )
            rgm.apply_runtime_migration_mutation(
                root,
                {
                    "action": "record_carrier_check",
                    "model_id": "carrier-next-v2",
                    "provider_id": "provider_b",
                    "operation_key": "op_cc_2",
                },
                actor_side="subject",
                now_iso="2026-11-21T10:30:00+08:00",
            )

            view = mrecheck.read_personality_drift_and_recheck_view(
                root, has_subject_capability=True, now_iso="2026-11-21T10:31:00+08:00"
            )
            self.assertEqual(view["active_model"]["model_id"], "carrier-next-v2")
            self.assertEqual(view["active_model"]["previous_model_id"], baseline_model)
            self.assertTrue(view["active_model"]["pending_recheck"])
            self.assertEqual(len(view["model_history"]), 1)
            self.assertEqual(view["model_history"][0]["model_id"], baseline_model)
            self.assertEqual(view["open_recheck_count"], 1)

            pack = view["recheck_packs"][-1]
            self.assertEqual(pack["status"], "OPEN")
            for idx, item in enumerate(pack["items"]):
                mrecheck.record_model_recheck_response(
                    root,
                    {
                        "recheck_id": pack["recheck_id"],
                        "item_id": item["item_id"],
                        "post_switch_answer_cn": "保持清淡克制的日常语气",
                        "alignment": "ALIGNED",
                        "finalize": (idx == len(pack["items"]) - 1),
                    },
                    actor_side="subject",
                    now_iso=f"2026-11-21T10:4{idx}:00+08:00",
                )

            view_done = mrecheck.read_personality_drift_and_recheck_view(
                root, has_subject_capability=True, now_iso="2026-11-21T10:50:00+08:00"
            )
            self.assertEqual(view_done["open_recheck_count"], 0)
            self.assertFalse(view_done["active_model"]["pending_recheck"])


if __name__ == "__main__":
    unittest.main()
