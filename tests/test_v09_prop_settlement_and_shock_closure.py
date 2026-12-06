#!/usr/bin/env python3
"""Wave 29 tests: Layer-3 prop schema alignment, idempotent USE_PROP settlement,
real illness phase recognition & shock closure, cross-day continuity, and
zero-LLM persona-agnostic local_fallback weaving.

100% deterministic, zero network, zero live LLM calls, pure-LF UTF-8 without BOM.
"""
from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unicodedata
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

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

from components.life.scripts import v09_daily_living_routine as routine  # noqa: E402
from components.phone import sensory_character_view as scv  # noqa: E402
from components.world.scripts import v04_neighborhood_living as v04_nb  # noqa: E402
from components.world.scripts import v05_home_craft_engine as v05_hc  # noqa: E402
from components.world.scripts import world_commitments_engine as wce  # noqa: E402

DAY_1 = "2026-11-23"  # Monday
DAY_2 = "2026-11-24"  # Tuesday
DAY_3 = "2026-11-25"  # Wednesday


def _iso(hhmm: str, day: str = DAY_1) -> str:
    return f"{day}T{hhmm}:00+08:00"


def _snap(root: Path) -> dict[str, tuple[int, str]]:
    out: dict[str, tuple[int, str]] = {}
    if not root.exists():
        return out
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root).as_posix()
        if p.is_file() and not p.is_symlink():
            out[rel] = (int(p.stat().st_size), hashlib.sha256(p.read_bytes()).hexdigest())
        else:
            out[rel] = (0, "dir")
    return out


class PropSchemaAlignmentAndIllnessTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="v09-w29-schema-")
        self.root = Path(self._tmp.name)
        (self.root / "world").mkdir(parents=True, exist_ok=True)
        (self.root / "phone").mkdir(parents=True, exist_ok=True)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_01_real_commitments_state_and_legacy_fallback_zero_write(self) -> None:
        # Seed canonical world/npc_commitments_state.json via real engine
        created = wce.create_commitment(
            self.root,
            {
                "kind": "BOOK_OR_ITEM_RESERVATION",
                "title_cn": "旧版植物插画集",
                "venue_id": "bookstore",
                "arrival_due_at": _iso("10:00"),
                "hold_hours": 48,
            },
            actor_side="subject",
            now_iso=_iso("08:00"),
        )
        cid = created["commitment_id"]

        # While still ORDERED before arrival, world:commitment must NOT fire prematurely
        before_ordered = _snap(self.root)
        props_ordered = routine.read_active_prop_affordances_zero_write(
            self.root, routine._parse_now(_iso("09:00"))
        )
        self.assertEqual(_snap(self.root), before_ordered)
        self.assertNotIn("world:commitment", {p["prop_ref"] for p in props_ordered})

        # Advance past arrival -> ARRIVED_HOLDING -> world:commitment surfaces zero-write
        adv = wce.advance_due_commitments(self.root, now_iso=_iso("10:05"))
        self.assertEqual(adv["advanced_count"], 1)
        before_arr = _snap(self.root)
        props_arr = routine.read_active_prop_affordances_zero_write(
            self.root, routine._parse_now(_iso("10:10"))
        )
        self.assertEqual(_snap(self.root), before_arr)
        cm_props = [p for p in props_arr if p["prop_ref"] == "world:commitment"]
        self.assertEqual(len(cm_props), 1)
        self.assertIn("旧版植物插画集", cm_props[0]["summary_cn"])
        self.assertTrue(bool(cid))

        # Legacy fallback works when canonical npc_commitments_state.json is absent
        with tempfile.TemporaryDirectory(prefix="v09-w29-cm-leg-") as leg_dir:
            leg_root = Path(leg_dir)
            (leg_root / "world").mkdir(parents=True, exist_ok=True)
            (leg_root / "world" / "v09_world_commitments.json").write_text(
                json.dumps(
                    {"commitments": [{"status": "ACTIVE_WINDOW", "title_cn": "茶铺试饮之约"}]},
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            leg_props = routine.read_active_prop_affordances_zero_write(
                leg_root, routine._parse_now(_iso("11:00"))
            )
            self.assertIn("world:commitment", {p["prop_ref"] for p in leg_props})

    def test_02_real_craft_schemas_carton_arrangement_v04_bench_and_legacy(self) -> None:
        # 1) v05 moving_carton with status == UNPACKING
        v05_hc.pack_moving_carton(
            self.root,
            origin_town_cn="海坡小镇",
            items=[{"label_cn": "青釉小花器", "keepsake_note_cn": "窗台旧物"}],
            author_side="subject",
            now_iso=_iso("09:00"),
        )
        before = _snap(self.root)
        props_carton = routine.read_active_prop_affordances_zero_write(
            self.root, routine._parse_now(_iso("09:05"))
        )
        self.assertEqual(_snap(self.root), before)
        self.assertTrue(any(p["prop_ref"] == "craft:work" and "青釉小花器" in p["summary_cn"] for p in props_carton))

        # 2) v05 home_arrangement with status == OPEN (in fresh root)
        with tempfile.TemporaryDirectory(prefix="v09-w29-arr-") as arr_dir:
            arr_root = Path(arr_dir)
            v05_hc.propose_arrangement_change(
                arr_root,
                object_id="warm_desk_lamp",
                target_zone="bedside",
                reason_cn="睡前看书顺手",
                author_side="partner",
                now_iso=_iso("09:10"),
            )
            props_arr = routine.read_active_prop_affordances_zero_write(
                arr_root, routine._parse_now(_iso("09:15"))
            )
            self.assertTrue(any(p["prop_ref"] == "craft:work" and "书桌暖灯" in p["summary_cn"] for p in props_arr))

        # 3) v04 craft_bench untouched default_state stays quiet, active divider_cut surfaces craft:work
        with tempfile.TemporaryDirectory(prefix="v09-w29-v04cb-") as cb_dir:
            cb_root = Path(cb_dir)
            v04_nb.save_state_atomic(cb_root, v04_nb.default_state())
            quiet_props = routine.read_active_prop_affordances_zero_write(
                cb_root, routine._parse_now(_iso("09:20"))
            )
            self.assertNotIn("craft:work", {p["prop_ref"] for p in quiet_props})

            v04_nb.apply_v04_neighborhood_command(
                cb_root,
                {"action": "craft_paper_or_box", "operation": "box_step", "target_step": "divider_cut", "units": 1},
                actor_side="subject",
                now_iso=_iso("09:25"),
            )
            active_cb_props = routine.read_active_prop_affordances_zero_write(
                cb_root, routine._parse_now(_iso("09:30"))
            )
            self.assertIn("craft:work", {p["prop_ref"] for p in active_cb_props})

    def test_03_real_illness_phases_in_props_sick_leave_and_shock_replan(self) -> None:
        routine.apply_daily_living_action(
            self.root,
            {
                "action": "update_schedule",
                "weekday": 1,
                "blocks": [
                    {
                        "title_cn": "街区花房轮班",
                        "start_hm": "09:30",
                        "end_hm": "12:00",
                        "primitive": "engaged_away",
                        "location_cn": "街区花房",
                    }
                ],
            },
            now_iso=_iso("08:00"),
        )
        routine.apply_daily_living_action(
            self.root,
            {"action": "update_llm_control", "enabled": True, "auto_daily_plan": True, "cooldown_minutes": 15},
            now_iso=_iso("08:02"),
        )

        # Phase 1: prodrome -> prop surfaces, shock replan actionable, away work not yet forced into sick leave
        (self.root / "phone" / "v03_ecology.json").write_text(
            json.dumps({"illness": {"phase": "prodrome"}}, ensure_ascii=False),
            encoding="utf-8",
        )
        props_prod = routine.read_active_prop_affordances_zero_write(
            self.root, routine._parse_now(_iso("08:30"))
        )
        self.assertIn("ecology:illness", {p["prop_ref"] for p in props_prod})
        self.assertFalse(routine._read_sick_leave_zero_write(self.root))

        # Phase 2: acute_illness -> prop surfaces, sick_leave_rest=True, shock replan fires!
        (self.root / "phone" / "v03_ecology.json").write_text(
            json.dumps({"illness": {"phase": "acute_illness"}}, ensure_ascii=False),
            encoding="utf-8",
        )
        props_acute = routine.read_active_prop_affordances_zero_write(
            self.root, routine._parse_now(_iso("10:00"))
        )
        self.assertIn("ecology:illness", {p["prop_ref"] for p in props_acute})
        proj_acute = routine.read_daily_living_projection(self.root, now_iso=_iso("10:00"))
        self.assertTrue(proj_acute["sick_leave_rest"])
        self.assertFalse(proj_acute["current_activity"]["away_from_home"])

        shock_calls = {"n": 0}

        def _ill_replan(_ctx: dict[str, Any]) -> dict[str, Any]:
            shock_calls["n"] += 1
            return {
                "decision": "shift",
                "primitive": "free_home",
                "title_cn": "喝温水盖毯子静养",
                "detail_cn": "头沉乏力，留在屋里安静歇息",
                "room_zone": "bed",
                "location_cn": "卧室床边",
                "duration_minutes": 60,
                "effect": {"verb": "REST_RECOVER", "depth": "deep"},
                "thought_cn": "今天不逞强，先好好养病",
            }

        shock_res = routine.maybe_replan_on_shock_with_llm(
            self.root,
            _iso("10:05"),
            shock_kind="acute_illness",
            shock_detail_cn="身体发沉发冷",
            llm_proposal_fn=_ill_replan,
        )
        self.assertIsNotNone(shock_res)
        self.assertEqual(shock_calls["n"], 1)
        self.assertEqual(shock_res["shock_kind"], "acute_illness")

        # Phase 3: convalescence -> prop surfaces & sick_leave_rest=True (+ shock actionable after cooldown)
        (self.root / "phone" / "v03_ecology.json").write_text(
            json.dumps({"illness": {"phase": "convalescence"}}, ensure_ascii=False),
            encoding="utf-8",
        )
        props_conv = routine.read_active_prop_affordances_zero_write(
            self.root, routine._parse_now(_iso("11:25"))
        )
        self.assertTrue(any(p["prop_ref"] == "ecology:illness" and "休养" in p["summary_cn"] for p in props_conv))
        self.assertTrue(routine._read_sick_leave_zero_write(self.root))

        shock_conv = routine.maybe_replan_on_shock_with_llm(
            self.root,
            _iso("11:30"),
            shock_kind="acute_illness",
            llm_proposal_fn=_ill_replan,
        )
        self.assertIsNotNone(shock_conv)
        self.assertEqual(shock_calls["n"], 2)


class Layer3UsePropSettlementClosureTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="v09-w29-settle-")
        self.root = Path(self._tmp.name)
        (self.root / "world").mkdir(parents=True, exist_ok=True)
        (self.root / "phone").mkdir(parents=True, exist_ok=True)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_01_settle_plant_craft_commitment_and_workbench_idempotently(self) -> None:
        # 1) Seed thirsty plant (hydration=20.0 <= 35.0)
        nb_state = v04_nb.default_state()
        nb_state["potted_plant"]["hydration"] = 20.0
        nb_state["potted_plant"]["segment_start_hydration"] = 20.0
        v04_nb.save_state_atomic(self.root, nb_state)

        # 2) Seed moving carton with 1 keepsake in UNPACKING state
        v05_hc.pack_moving_carton(
            self.root,
            origin_town_cn="山腰木檐镇",
            items=[{"label_cn": "旧木镇纸", "keepsake_note_cn": "压画纸用"}],
            author_side="subject",
            now_iso=_iso("08:00"),
        )

        # 3) Seed arrived reservation in world/npc_commitments_state.json
        cm_res = wce.create_commitment(
            self.root,
            {
                "kind": "BOOK_OR_ITEM_RESERVATION",
                "title_cn": "手抄装帧线册",
                "venue_id": "bookstore",
                "arrival_due_at": _iso("09:00"),
            },
            actor_side="subject",
            now_iso=_iso("08:05"),
        )
        cid = cm_res["commitment_id"]
        wce.advance_due_commitments(self.root, now_iso=_iso("09:10"))

        # 4) Seed workbench_tray.json with unfinished work
        (self.root / "phone" / "workbench_tray.json").write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "revision": 1,
                    "updated_at": _iso("08:10"),
                    "tray": {"images": [], "materials": [], "work": {"artifact_id": "art_sketch_01"}, "note": None},
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

        props_before = routine.read_active_prop_affordances_zero_write(
            self.root, routine._parse_now(_iso("09:20")), limit=8
        )
        refs_before = {p["prop_ref"] for p in props_before}
        self.assertEqual(
            {"neighborhood:plant", "craft:work", "world:commitment", "workbench:work"},
            refs_before,
        )

        # Plan 4 sequential USE_PROP blocks (including focused_home & casual_away primitives!)
        def _four_props_plan(_ctx: dict[str, Any]) -> dict[str, Any]:
            return {
                "blocks": [
                    {
                        "title_cn": "给窗台常春藤浇透水",
                        "start_hm": "09:30",
                        "end_hm": "10:00",
                        "primitive": "free_home",
                        "room_zone": "window",
                        "location_cn": "窗台边",
                        "effect": {"verb": "USE_PROP", "prop_ref": "neighborhood:plant", "target_cn": "小叶常春藤"},
                    },
                    {
                        "title_cn": "拆开玄关搬家纸箱",
                        "start_hm": "10:15",
                        "end_hm": "10:50",
                        "primitive": "focused_home",
                        "room_zone": "desk",
                        "location_cn": "书桌边",
                        "effect": {"verb": "USE_PROP", "prop_ref": "craft:work", "target_cn": "旧木镇纸"},
                    },
                    {
                        "title_cn": "去书铺取回预订线册",
                        "start_hm": "14:00",
                        "end_hm": "14:40",
                        "primitive": "casual_away",
                        "location_cn": "街角旧书店",
                        "effect": {"verb": "USE_PROP", "prop_ref": "world:commitment", "target_cn": "手抄装帧线册"},
                    },
                    {
                        "title_cn": "推进工作台草稿一角",
                        "start_hm": "15:00",
                        "end_hm": "15:40",
                        "primitive": "focused_home",
                        "room_zone": "desk",
                        "location_cn": "工作台",
                        "effect": {"verb": "USE_PROP", "prop_ref": "workbench:work", "target_cn": "待续草稿"},
                    },
                ]
            }

        routine.apply_daily_living_action(
            self.root,
            {"action": "llm_plan_today"},
            actor_side="partner",
            now_iso=_iso("09:22"),
            llm_proposal_fn=_four_props_plan,
        )

        # Slot 1: plant -> hydration rises above 35.0 and prop clears
        routine.tick_daily_living_routine(self.root, _iso("09:40"))
        for hhmm in ("09:48", "09:56"):
            routine.tick_daily_living_routine(self.root, _iso(hhmm))
        r_plant = routine.tick_daily_living_routine(self.root, _iso("10:05"))
        self.assertTrue(any(str(e).startswith("prop_plant:") for e in r_plant["settled_events"]), r_plant)
        nb_after, _ = v04_nb.load_state_readonly(self.root)
        self.assertGreater(float(nb_after["potted_plant"]["hydration"]), 35.0)

        # Slot 2: craft carton -> unpacked into object_patina & carton ALL_SETTLED
        routine.tick_daily_living_routine(self.root, _iso("10:25"))
        for hhmm in ("10:33", "10:41", "10:49"):
            routine.tick_daily_living_routine(self.root, _iso(hhmm))
        r_craft = routine.tick_daily_living_routine(self.root, _iso("10:55"))
        self.assertTrue(any(str(e).startswith("prop_craft:") for e in r_craft["settled_events"]), r_craft)
        hc_snap = v05_hc.read_home_craft_snapshot(self.root, now_iso=_iso("10:56"))
        self.assertEqual(hc_snap["moving_carton"]["unpacked_remaining_total"], 0)
        self.assertEqual(hc_snap["moving_carton"]["cartons"][0]["status"], "ALL_SETTLED")

        # Slot 3: commitment -> PICKED_UP and prop clears (plus duplicate tick idempotency)
        routine.tick_daily_living_routine(self.root, _iso("14:10"))
        for hhmm in ("14:18", "14:26", "14:34"):
            routine.tick_daily_living_routine(self.root, _iso(hhmm))
        r_cm = routine.tick_daily_living_routine(self.root, _iso("14:45"))
        self.assertTrue(any(str(e).startswith("prop_commitment:") for e in r_cm["settled_events"]), r_cm)
        self.assertIsNone(routine.tick_daily_living_routine(self.root, _iso("14:48")))
        cm_view = wce.read_world_commitments_zero_write(self.root, actor_side="subject", now_iso=_iso("14:50"))
        settled_cm = next(c for c in cm_view["commitments"] if c["commitment_id"] == cid)
        self.assertEqual(settled_cm["state"], "PICKED_UP")

        # Slot 4: the workbench stays untouched until there is an actual action.
        routine.tick_daily_living_routine(self.root, _iso("15:15"))
        for hhmm in ("15:23", "15:31", "15:39"):
            routine.tick_daily_living_routine(self.root, _iso(hhmm))
        r_wb = routine.tick_daily_living_routine(self.root, _iso("15:45"))
        self.assertFalse(any(str(e).startswith("prop_workbench:") for e in r_wb["settled_events"]), r_wb)

        props_after_all = routine.read_active_prop_affordances_zero_write(
            self.root, routine._parse_now(_iso("16:00")), limit=8
        )
        self.assertEqual([p["prop_ref"] for p in props_after_all], ["workbench:work"])

        dl_doc = json.loads(routine.daily_living_state_path(self.root).read_text(encoding="utf-8"))
        self.assertEqual(dl_doc["workbench_touched_date"], "")
        self.assertNotIn("art_sketch_01", dl_doc["touched_refs"])

        # Next day (Day 2), untouched unfinished workbench item surfaces cleanly again
        props_day2 = routine.read_active_prop_affordances_zero_write(
            self.root, routine._parse_now(_iso("09:00", DAY_2)), limit=8
        )
        self.assertEqual([p["prop_ref"] for p in props_day2], ["workbench:work"])

    def test_02_v04_craft_bench_step_advances_to_finished_via_use_prop(self) -> None:
        v04_nb.apply_v04_neighborhood_command(
            self.root,
            {"action": "craft_paper_or_box", "operation": "box_step", "target_step": "divider_cut", "units": 1},
            actor_side="subject",
            now_iso=_iso("13:00"),
        )
        v04_nb.apply_v04_neighborhood_command(
            self.root,
            {"action": "craft_paper_or_box", "operation": "box_step", "target_step": "trial_fitted"},
            actor_side="subject",
            now_iso=_iso("13:10"),
        )
        self.assertIn(
            "craft:work",
            {p["prop_ref"] for p in routine.read_active_prop_affordances_zero_write(self.root, routine._parse_now(_iso("13:15")))},
        )
        routine.apply_daily_living_action(
            self.root,
            {"action": "llm_plan_today"},
            actor_side="partner",
            now_iso=_iso("13:20"),
            llm_proposal_fn=lambda _ctx: {
                "blocks": [
                    {
                        "title_cn": "把收纳盒折角收尾粘牢",
                        "start_hm": "14:00",
                        "end_hm": "14:35",
                        "primitive": "free_home",
                        "room_zone": "desk",
                        "location_cn": "手作台",
                        "effect": {"verb": "USE_PROP", "prop_ref": "craft:work", "target_cn": "卡片收纳盒"},
                    }
                ]
            },
        )
        routine.tick_daily_living_routine(self.root, _iso("14:10"))
        r_done = routine.tick_daily_living_routine(self.root, _iso("14:40"))
        self.assertTrue(any(str(e).startswith("prop_craft:") for e in r_done["settled_events"]), r_done)
        nb_after, _ = v04_nb.load_state_readonly(self.root)
        self.assertEqual(nb_after["craft_bench"]["card_organizer_box"]["step"], "finished")
        self.assertNotIn(
            "craft:work",
            {p["prop_ref"] for p in routine.read_active_prop_affordances_zero_write(self.root, routine._parse_now(_iso("14:45")))},
        )


class CrossDayContinuityContextAndLocalFallbackTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="v09-w29-ctx-")
        self.root = Path(self._tmp.name)
        (self.root / "world").mkdir(parents=True, exist_ok=True)
        (self.root / "phone").mkdir(parents=True, exist_ok=True)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_01_tomorrow_partner_note_carries_once_and_safe_context_populates_three_keys(self) -> None:
        pack = {
            "kind": "proposed.character_pack.v1",
            "pack_id": "ceramic_maker",
            "version": 1,
            "display_name": "沈清",
            "fictional": True,
            "pronouns": "TA",
            "adult": {"life_stage": "working_adult", "declared_age": 26},
            "relation_to_user": "partner",
            "address": {"subject_calls_user": ["你"], "user_calls_subject": ["沈清"]},
            "persona": {
                "core": "安静做器物修缮的手艺人",
                "behavior": "说话慢条斯理，喜欢听完再接话",
            },
            "conversation": {"when_jumped": ["FINISHES_FIRST"], "thread_hold_min": 50},
            "obligations": [
                {
                    "id": "ob_kiln_duty",
                    "kind": "WORK",
                    "label": "窑房值守对账",
                    "mode": "FIXED",
                    "feeling": "TIRESOME",
                    "slots": [{"days": ["mon", "tue"], "start": "09:30", "end": "11:30"}],
                    "travel_min": 15,
                    "pay": [12000, 12000],
                }
            ],
        }
        scv.apply_character_pack_action(
            self.root,
            {"action": "apply_custom_pack", "pack": pack},
            subject_view=False,
            now_iso=_iso("08:00", DAY_1),
        )

        # Day 1 notes: one with "明天" (must carry to Day 2 once), one without "明天" (stays Day 1 only)
        routine.apply_daily_living_action(
            self.root,
            {"action": "leave_sleep_note", "note_cn": "明天降温记得围围巾再出门"},
            actor_side="partner",
            now_iso=_iso("21:30", DAY_1),
        )
        routine.apply_daily_living_action(
            self.root,
            {"action": "leave_return_note", "note_cn": "今晚桌上有热麦茶"},
            actor_side="partner",
            now_iso=_iso("21:35", DAY_1),
        )
        routine.tick_daily_living_routine(self.root, _iso("10:00", DAY_1))
        routine.tick_daily_living_routine(self.root, _iso("11:40", DAY_1))

        # Roll over to Day 2 via tick -> "明天" note carries over once, non-"明天" note does not
        routine.tick_daily_living_routine(self.root, _iso("08:00", DAY_2))
        proj_d2 = routine.read_daily_living_projection(self.root, now_iso=_iso("08:05", DAY_2))
        d2_texts = [n["text_cn"] for n in proj_d2["partner_notes"]]
        self.assertIn("明天降温记得围围巾再出门", d2_texts)
        self.assertNotIn("今晚桌上有热麦茶", d2_texts)
        carried_entry = next(n for n in proj_d2["partner_notes"] if "明天降温" in n["text_cn"])
        self.assertTrue(carried_entry.get("carried_over"))

        # Verify _build_safe_llm_context has feeling, persona_conversation_cn, partner_schedule_notes, recent_multiday_recalls
        doc_d2 = json.loads(routine.daily_living_state_path(self.root).read_text(encoding="utf-8"))
        state_d2 = routine._normalize_state(doc_d2, routine._parse_now(_iso("08:10", DAY_2)))
        fake_recalls = [
            {"episode_key": "ep_old_1", "summary": "前天傍晚在河岸捡了两枚松果", "occurred_at": "2026-11-21T17:20:00+08:00"}
        ]
        with mock.patch(
            "components.life.scripts.lived_memory_sink.read_recent_multiday_living_recalls_zero_write",
            create=True,
            return_value=fake_recalls,
        ):
            safe_ctx = routine._build_safe_llm_context(
                state_d2, routine._parse_now(_iso("08:10", DAY_2)), self.root
            )

        self.assertEqual(safe_ctx["fixed_blocks"][0]["feeling"], "TIRESOME")
        self.assertTrue(bool(safe_ctx["persona_conversation_cn"]))
        self.assertLessEqual(len(safe_ctx["persona_conversation_cn"]), 80)
        self.assertIn("习惯先把眼前话题聊完", safe_ctx["persona_conversation_cn"])
        self.assertIn("明天降温记得围围巾再出门", safe_ctx["partner_schedule_notes"])
        self.assertLessEqual(len(safe_ctx["partner_schedule_notes"]), 3)
        self.assertTrue(any("松果" in r for r in safe_ctx["recent_multiday_recalls"]), safe_ctx["recent_multiday_recalls"])
        self.assertTrue(any("窑房值守对账" in r for r in safe_ctx["recent_multiday_recalls"]), safe_ctx["recent_multiday_recalls"])
        self.assertLessEqual(len(safe_ctx["recent_multiday_recalls"]), 4)
        self.assertTrue(all(len(r) <= 60 for r in safe_ctx["recent_multiday_recalls"]))

        # Roll over to Day 3 -> carried-over note MUST NOT carry over a second time!
        routine.tick_daily_living_routine(self.root, _iso("08:00", DAY_3))
        proj_d3 = routine.read_daily_living_projection(self.root, now_iso=_iso("08:05", DAY_3))
        self.assertEqual(proj_d3["partner_notes"], [])

    def test_02_local_fallback_weaves_only_when_state_exists_and_never_overrides_fixed_or_llm(self) -> None:
        # 1) Neutral blank day (state_exists=False) MUST stay pure rhythm free_home / free_living (0 local_fallback)
        before_blank = _snap(self.root)
        blank_proj = routine.read_daily_living_projection(self.root, now_iso=_iso("15:00", DAY_1))
        self.assertEqual(_snap(self.root), before_blank)
        self.assertFalse(blank_proj["state_exists"])
        self.assertEqual(blank_proj["current_activity"]["primitive"], "free_home")
        self.assertEqual(blank_proj["current_activity"]["kind"], "free_living")
        self.assertEqual(blank_proj["current_activity"]["source"], "rhythm")
        self.assertFalse(any(s.get("source") == "local_fallback" for s in blank_proj["timeline_slots"]))

        # 2) Persist state + seed thirsty plant -> GET weaves 1-2 deterministic local_fallback slots with 0 writes
        nb_state = v04_nb.default_state()
        nb_state["potted_plant"]["hydration"] = 18.0
        nb_state["potted_plant"]["segment_start_hydration"] = 18.0
        v04_nb.save_state_atomic(self.root, nb_state)
        routine.apply_daily_living_action(
            self.root,
            {"action": "bring_meal_treat", "treat_cn": "热豆浆"},
            actor_side="partner",
            now_iso=_iso("08:00", DAY_1),
        )

        before_get = _snap(self.root)
        proj_fb_1 = routine.read_daily_living_projection(self.root, now_iso=_iso("13:00", DAY_1))
        proj_fb_2 = routine.read_daily_living_projection(self.root, now_iso=_iso("16:30", DAY_1))
        self.assertEqual(_snap(self.root), before_get)

        fb_slots_1 = [s for s in proj_fb_1["timeline_slots"] if s.get("source") == "local_fallback"]
        fb_slots_2 = [s for s in proj_fb_2["timeline_slots"] if s.get("source") == "local_fallback"]
        self.assertGreaterEqual(len(fb_slots_1), 1)
        self.assertLessEqual(len(fb_slots_1), 2)
        self.assertEqual(
            [(s["start_hm"], s["end_hm"], s["title_cn"]) for s in fb_slots_1],
            [(s["start_hm"], s["end_hm"], s["title_cn"]) for s in fb_slots_2],
        )
        self.assertTrue(any("盆栽" in s["title_cn"] for s in fb_slots_1), fb_slots_1)

        # Active during first local_fallback window shows source == "local_fallback"
        fb0_start = fb_slots_1[0]["start_hm"]
        hh, mm = (int(x) for x in fb0_start.split(":"))
        mid_min = hh * 60 + mm + 10
        mid_iso = _iso(f"{mid_min // 60:02d}:{mid_min % 60:02d}", DAY_1)
        proj_active_fb = routine.read_daily_living_projection(self.root, now_iso=mid_iso)
        self.assertEqual(proj_active_fb["current_activity"]["source"], "local_fallback")

        # 3) Once llm_day_plan has blocks for today, llm_plan takes over and local_fallback steps aside
        routine.apply_daily_living_action(
            self.root,
            {"action": "llm_plan_today"},
            actor_side="partner",
            now_iso=_iso("08:30", DAY_1),
            llm_proposal_fn=lambda _ctx: {
                "blocks": [
                    {
                        "primitive": "focused_home",
                        "title_cn": "整理旧画册书签",
                        "start_hm": "15:00",
                        "end_hm": "16:00",
                        "location_cn": "书桌",
                        "room_zone": "desk",
                    }
                ]
            },
        )
        proj_llm = routine.read_daily_living_projection(self.root, now_iso=_iso("15:20", DAY_1))
        self.assertEqual(proj_llm["current_activity"]["source"], "llm_plan")
        self.assertFalse(any(s.get("source") == "local_fallback" for s in proj_llm["timeline_slots"]))


class Wave29RoutineHygieneTests(unittest.TestCase):
    def test_pure_lf_utf8_no_bom_zero_emoji_and_zero_forbidden_pronouns(self) -> None:
        for rel in (
            "components/life/scripts/v09_daily_living_routine.py",
            "tests/test_v09_prop_settlement_and_shock_closure.py",
        ):
            path = REPO_ROOT / rel
            raw = path.read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), rel)
            self.assertNotIn(b"\r", raw, rel)
            text = raw.decode("utf-8")
            self.assertEqual([c for c in text if unicodedata.category(c) == "So"], [], rel)
            for forbidden in (chr(0x5979), chr(0x4ED6), chr(0x5343) + chr(0x4EE3)):
                self.assertNotIn(forbidden, text, rel)


if __name__ == "__main__":
    unittest.main()
