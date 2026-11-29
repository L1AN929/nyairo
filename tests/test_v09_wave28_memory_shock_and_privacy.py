#!/usr/bin/env python3
"""Wave 28 tests: multi-day living memory sink, Layer 3 props & USE_PROP settlement,
sparse shock LLM replan, GAP-03 outbound privacy gate, and Ch.40 extractor phrases.

100% deterministic, zero network, zero live LLM calls, pure-LF UTF-8 without BOM.
"""
from __future__ import annotations

import hashlib
import json
import sys
import tempfile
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

from components.life.scripts import v09_chat_turn_extractor as extractor  # noqa: E402
from components.life.scripts import v09_daily_living_routine as routine  # noqa: E402
from components.phone import somatic_comfort_view as som_view  # noqa: E402
from components.phone import v03_ecology_view as eco_view  # noqa: E402
from components.phone import v03_embodied_social_view as social_view  # noqa: E402
from components.world.scripts import body_lived_needs as bln  # noqa: E402
from components.world.scripts import body_runtime as br  # noqa: E402
from components.world.scripts import instance_paths  # noqa: E402
from components.world.scripts import v03_economy_illness_bridge as eco_bridge  # noqa: E402
from scripts import nyairo_day  # noqa: E402

DAY_MON = "2026-11-23"


def _iso(hhmm: str, day: str = DAY_MON) -> str:
    return f"{day}T{hhmm}:00+08:00"


def _snap(root: Path) -> dict[str, tuple[int, str]]:
    out: dict[str, tuple[int, str]] = {}
    if not root.exists():
        return out
    for p in sorted(root.rglob("*")):
        rel = str(p.relative_to(root)).replace("\\", "/")
        if p.is_file() and not p.is_symlink():
            out[rel] = (int(p.stat().st_size), hashlib.sha256(p.read_bytes()).hexdigest())
        else:
            out[rel] = (0, "dir")
    return out


def _seed_body(root: Path, now_iso: str) -> None:
    paths = instance_paths.resolve_instance_paths(root)
    store = br.BodyStore(paths.body_dir)
    store.save_profile(br.build_profile())
    ln_prof = bln.save_profile(
        paths.body_dir,
        bln.build_profile(hunger=0.72, thirst=0.74, toilet=0.15),
    )
    ln_state = bln.initial_state(ln_prof)
    ln_state["last_live_at"] = now_iso
    rt = br.initial_runtime(at=now_iso, lived_needs=ln_state)
    rt["somatic"]["fatigue"] = 0.22
    store.save_runtime(rt)


def _find_recall_projection_files(root: Path) -> list[Path]:
    return sorted(root.rglob("*recall*projection*.json"))


class Wave28MemoryPropsShockPrivacyTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="v09-w28-")
        self.root = Path(self._tmp.name)
        (self.root / "world").mkdir(parents=True, exist_ok=True)
        (self.root / "phone").mkdir(parents=True, exist_ok=True)
        (self.root / "memory").mkdir(parents=True, exist_ok=True)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_01_multi_day_living_memory_sink_idempotent_and_forget_barrier(self) -> None:
        t0 = _iso("09:00")
        _seed_body(self.root, t0)
        routine.apply_daily_living_action(
            self.root,
            {
                "action": "update_schedule",
                "weekday": 1,
                "blocks": [
                    {
                        "title_cn": "书店整理",
                        "start_hm": "09:30",
                        "end_hm": "11:00",
                        "primitive": "engaged_away",
                        "location_cn": "旧书店",
                    },
                    {
                        "title_cn": "午后抄笔记",
                        "start_hm": "12:00",
                        "end_hm": "13:00",
                        "primitive": "focused_home",
                        "location_cn": "书桌",
                    },
                ],
            },
            now_iso=t0,
        )

        # Enter first slot then settle across transition into 11:05 free_home
        r1 = routine.tick_daily_living_routine(self.root, _iso("10:15"))
        self.assertEqual(r1["primitive"], "engaged_away")
        r2 = routine.tick_daily_living_routine(self.root, _iso("11:05"))
        self.assertEqual(r2["primitive"], "free_home")
        mem_events = [e for e in (r2.get("settled_events") or []) if str(e).startswith("memory:")]
        self.assertGreaterEqual(len(mem_events), 1, r2)

        proj_files = _find_recall_projection_files(self.root)
        self.assertGreaterEqual(len(proj_files), 1)
        proj_txt_1 = proj_files[0].read_text(encoding="utf-8")
        self.assertIn("日常起居", proj_txt_1)
        self.assertIn("v09_dl:", proj_txt_1)
        self.assertIn("书店整理", proj_txt_1)

        # Re-ticking in the same free window stays idempotent on canonical memory
        r2_dup = routine.tick_daily_living_routine(self.root, _iso("11:10"))
        if r2_dup is not None:
            self.assertEqual(
                [e for e in (r2_dup.get("settled_events") or []) if str(e).startswith("memory:")],
                [],
            )
        self.assertEqual(proj_files[0].read_text(encoding="utf-8"), proj_txt_1)

        # Activate Forget Barrier fail-closed state (corrupted highwater ledger)
        ctrl = self.root / "control_authority"
        ctrl.mkdir(parents=True, exist_ok=True)
        (ctrl / "v02_control_highwater_ledger.json").write_text("{bad-json", encoding="utf-8")

        routine.tick_daily_living_routine(self.root, _iso("12:15"))
        r4 = routine.tick_daily_living_routine(self.root, _iso("13:05"))
        self.assertTrue(r4["updated"])
        self.assertEqual(
            [e for e in (r4.get("settled_events") or []) if str(e).startswith("memory:")],
            [],
        )
        self.assertNotIn("午后抄笔记", proj_files[0].read_text(encoding="utf-8"))

    def test_02_richer_props_zero_write_and_real_use_prop_settlement(self) -> None:
        t0 = _iso("13:30")
        _seed_body(self.root, t0)

        (self.root / "world" / "v04_neighborhood_state.json").write_text(
            json.dumps({"potted_plant": {"hydration": 22.0}}, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        (self.root / "world" / "v05_home_craft.json").write_text(
            json.dumps(
                {"active_work": {"status": "in_progress", "title_cn": "毛毡小杯垫"}},
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )

        # Seed cooked dish in kitchen & wet outerwear in somatic comfort
        c_res, _ = social_view.mutate_v03_embodied_social_view(
            self.root,
            {
                "action": "restock_pantry",
                "items": [
                    {
                        "ingredient_id": "short_grain_rice",
                        "label": "大米",
                        "category": "staple",
                        "unit_name": "份",
                        "units_added": 4,
                    },
                    {
                        "ingredient_id": "nori_sheet",
                        "label": "烤海苔",
                        "category": "seasoning",
                        "unit_name": "张",
                        "units_added": 4,
                    },
                ],
            },
            actor_side="subject",
            now_iso=t0,
        )
        self.assertEqual(c_res, 200)
        c_cook, r_cook = social_view.mutate_v03_embodied_social_view(
            self.root,
            {
                "action": "cook_or_brew",
                "title": "海苔盐饭团",
                "serving_kind": "meal",
                "ingredients_used": [
                    {"ingredient_id": "short_grain_rice", "units_used": 1},
                    {"ingredient_id": "nori_sheet", "units_used": 1},
                ],
                "portions": 2,
            },
            actor_side="subject",
            now_iso=_iso("13:35"),
        )
        self.assertEqual(c_cook, 200, r_cook)
        dish_id = r_cook["result"]["dish"]["dish_id"]

        c_wear, r_wear = som_view.mutate_somatic_comfort_view(
            self.root,
            {
                "action": "wear_outerwear",
                "garment_id": "coat_rain",
                "label": "风衣外套",
                "dryness": "wet",
            },
            actor_side="subject",
            now_iso=_iso("13:36"),
        )
        self.assertEqual(c_wear, 200, r_wear)
        som_path = self.root / "phone" / "somatic_comfort.json"

        before_props = _snap(self.root)
        props = routine.read_active_prop_affordances_zero_write(self.root, routine._parse_now(_iso("13:37")), limit=8)
        self.assertEqual(_snap(self.root), before_props)
        refs = {item["prop_ref"] for item in props}
        self.assertIn("neighborhood:plant", refs)
        self.assertIn("craft:work", refs)
        self.assertIn("kitchen:dish", refs)
        self.assertIn("somatic:garment", refs)

        # Plan two USE_PROP blocks (kitchen:dish then somatic:garment) via LLM control hook
        routine.apply_daily_living_action(
            self.root,
            {"action": "update_llm_control", "enabled": True, "auto_daily_plan": False},
            actor_side="partner",
            now_iso=_iso("13:40"),
        )

        def _prop_llm(_ctx: dict[str, Any]) -> dict[str, Any]:
            return {
                "blocks": [
                    {
                        "title_cn": "热一热海苔饭团吃点东西",
                        "start_hm": "14:00",
                        "end_hm": "14:25",
                        "primitive": "free_home",
                        "room_zone": "kitchen",
                        "location_cn": "厨房餐桌",
                        "detail_cn": "先吃口热饭垫垫肚子",
                        "effect": {"verb": "USE_PROP", "prop_ref": "kitchen:dish", "target_cn": "海苔盐饭团"},
                    },
                    {
                        "title_cn": "顺手把潮外套挂玄关晾着",
                        "start_hm": "14:35",
                        "end_hm": "15:00",
                        "primitive": "free_home",
                        "room_zone": "entry",
                        "location_cn": "玄关衣帽架",
                        "detail_cn": "免得湿衣服一直捂着",
                        "effect": {"verb": "USE_PROP", "prop_ref": "somatic:garment", "target_cn": "风衣外套"},
                    },
                ]
            }

        plan_res = routine.apply_daily_living_action(
            self.root,
            {"action": "llm_plan_today"},
            actor_side="partner",
            now_iso=_iso("13:45"),
            llm_proposal_fn=_prop_llm,
        )
        self.assertEqual(plan_res["llm_calls"], 1)

        # Settle dish prop across 14:10 -> 14:27, then garment prop across 14:40 -> 15:05
        routine.tick_daily_living_routine(self.root, _iso("14:10"))
        res_dish = routine.tick_daily_living_routine(self.root, _iso("14:27"))
        self.assertTrue(
            any(str(e).startswith("prop_kitchen:") for e in (res_dish.get("settled_events") or [])),
            res_dish,
        )
        _, soc_after = social_view.read_v03_embodied_social_view(
            self.root, has_subject_capability=True, now_iso=_iso("14:28")
        )
        dishes_after = ((soc_after.get("data") or {}).get("kitchen") or {}).get("cooked_dishes") or []
        matching_dish = next(d for d in dishes_after if d.get("dish_id") == dish_id)
        self.assertEqual(int(matching_dish["portions_remaining"]), 1)

        rt_after_dish = br.BodyStore(instance_paths.resolve_instance_paths(self.root).body_dir).load_runtime()
        self.assertLess(float(rt_after_dish["lived_needs"]["levels"]["hunger"]), 0.72)

        routine.tick_daily_living_routine(self.root, _iso("14:40"))
        res_garm = routine.tick_daily_living_routine(self.root, _iso("15:05"))
        self.assertTrue(
            any(str(e).startswith("prop_garment:") for e in (res_garm.get("settled_events") or [])),
            res_garm,
        )
        som_after = json.loads(som_path.read_text(encoding="utf-8"))
        self.assertEqual(str((som_after.get("garment") or {}).get("state") or "").lower(), "hang")

    def test_03_sparse_shock_replan_and_work_shift_protection(self) -> None:
        t0 = _iso("08:00")
        _seed_body(self.root, t0)
        # Seed workday + afternoon casual outing
        routine.apply_daily_living_action(
            self.root,
            {
                "action": "update_schedule",
                "weekday": 1,
                "blocks": [
                    {
                        "title_cn": "工作室值班",
                        "start_hm": "09:00",
                        "end_hm": "12:00",
                        "primitive": "engaged_away",
                        "location_cn": "工作室",
                    },
                    {
                        "title_cn": "公园慢走散步",
                        "start_hm": "15:00",
                        "end_hm": "16:30",
                        "primitive": "casual_away",
                        "kind": "errand_outing",
                        "location_cn": "北山公园",
                    },
                ],
            },
            now_iso=t0,
        )

        # Disabled LLM -> zero-write None
        before_dis = _snap(self.root)
        self.assertIsNone(
            routine.maybe_replan_on_shock_with_llm(
                self.root,
                _iso("15:10"),
                shock_kind="weather_rain",
                shock_detail_cn="突发阵雨",
                llm_proposal_fn=lambda _ctx: {"primitive": "free_home", "title_cn": "不应调用"},
            )
        )
        self.assertEqual(_snap(self.root), before_dis)

        # Enable auto daily plan + cooldown 0 so shock can fire cleanly
        routine.apply_daily_living_action(
            self.root,
            {"action": "update_llm_control", "enabled": True, "auto_daily_plan": True, "cooldown_minutes": 0},
            actor_side="partner",
            now_iso=_iso("08:05"),
        )

        # Rain during verified engaged_away shift -> must NOT cancel work shift
        calls: list[dict[str, Any]] = []

        def _rain_stub(ctx: dict[str, Any]) -> dict[str, Any]:
            calls.append(ctx)
            return {
                "decision": "shift",
                "primitive": "free_home",
                "title_cn": "雨天在家煮热红茶歇息",
                "label_cn": "雨天在家煮热红茶歇息",
                "detail_cn": "外头下起雨，改成在家窗边喝热茶",
                "room_zone": "living",
                "duration_minutes": 45,
                "effect": {"verb": "REST_RECOVER", "depth": "short"},
            }

        work_shock = routine.maybe_replan_on_shock_with_llm(
            self.root,
            _iso("10:00"),
            shock_kind="weather_rain",
            shock_detail_cn="突发阵雨",
            llm_proposal_fn=_rain_stub,
        )
        self.assertIsNone(work_shock)
        self.assertEqual(len(calls), 0)

        # Rain during casual_away outing -> replans indoors once
        outing_shock = routine.maybe_replan_on_shock_with_llm(
            self.root,
            _iso("15:10"),
            shock_kind="weather_rain",
            shock_detail_cn="突发阵雨",
            llm_proposal_fn=_rain_stub,
        )
        self.assertIsNotNone(outing_shock)
        self.assertEqual(len(calls), 1)
        proj_after = routine.read_daily_living_projection(self.root, now_iso=_iso("15:12"))
        self.assertLessEqual(int(proj_after["llm_control"]["calls_today"]), 3)
        self.assertEqual(proj_after["current_activity"]["primitive"], "free_home")

        # Also verify nyairo_day._maybe_tick_v09_daily_living forwards rain weather changes to shock replan
        with mock.patch.object(
            routine,
            "maybe_replan_on_shock_with_llm",
            return_value={"action": "llm_replan_now", "llm_calls": 1},
        ) as m_shock:
            rep = nyairo_day._maybe_tick_v09_daily_living(
                self.root,
                _iso("15:15"),
                weather_changed=True,
                new_weather="中雨转阵雨",
            )
        self.assertIsNotNone(rep)
        m_shock.assert_called_once()
        self.assertEqual(m_shock.call_args.kwargs.get("shock_kind"), "weather_rain")

    def test_04_gap03_outbound_privacy_gate_and_audit_redaction(self) -> None:
        now_t = _iso("10:00")
        ok_pc1, r_pc1 = eco_bridge.privacy_allows("PC1_PARTNER_SHARED", "cross_channel_ping", text="路过花店买了两支洋桔梗")
        self.assertTrue(ok_pc1, r_pc1)

        ok_pc3, r_pc3 = eco_bridge.privacy_allows("PC3_INTIMATE", "desktop_note", text="轻轻抱了一会儿")
        self.assertFalse(ok_pc3)
        self.assertEqual(r_pc3, "INTIMATE_OR_SECRET_OUTBOUND_FORBIDDEN")

        ok_pc2_cross, r_pc2_cross = eco_bridge.privacy_allows("PC2_PRIVATE_LIFE", "cross_channel_ping", text="日记本写了两行心情")
        self.assertFalse(ok_pc2_cross)
        self.assertEqual(r_pc2_cross, "PC2_EXTERNAL_CHANNEL_FORBIDDEN")

        ok_pc2_desk, _ = eco_bridge.privacy_allows("PC2_PRIVATE_LIFE", "desktop_note", text="今晚换了本新笔记本")
        self.assertTrue(ok_pc2_desk)

        # Initialize v03_ecology and enforce gate through real mutate API & bridge
        eco_view.read_v03_ecology_view(self.root, has_subject_capability=True, now_iso=now_t)

        c_pc3, e_pc3 = eco_view.mutate_v03_ecology_view(
            self.root,
            {
                "action": "attempt_proactive_outbound",
                "channel": "desktop_note",
                "text": "温声报个平安",
                "privacy_class": "PC3_INTIMATE",
            },
            actor_side="subject",
            now_iso=_iso("10:05"),
        )
        self.assertEqual(c_pc3, 409, e_pc3)

        c_pc2, e_pc2 = eco_view.mutate_v03_ecology_view(
            self.root,
            {
                "action": "attempt_proactive_outbound",
                "channel": "cross_channel_ping",
                "text": "小本子上记了点事",
                "privacy_class": "PC2_PRIVATE_LIFE",
            },
            actor_side="subject",
            now_iso=_iso("10:06"),
        )
        self.assertEqual(c_pc2, 409, e_pc2)

        # Even if labeled PC1, leaked secret/intimate text cues must fail closed
        c_leak, e_leak = eco_view.mutate_v03_ecology_view(
            self.root,
            {
                "action": "attempt_proactive_outbound",
                "channel": "desktop_note",
                "text": "刚才的api_key和隐私露骨记录",
                "privacy_class": "PC1_PARTNER_SHARED",
            },
            actor_side="subject",
            now_iso=_iso("10:07"),
        )
        self.assertEqual(c_leak, 409, e_leak)

        # Clean PC1 message persists provenance_refs & audit_text_redacted metadata
        c_ok, r_ok = eco_view.mutate_v03_ecology_view(
            self.root,
            {
                "action": "attempt_proactive_outbound",
                "channel": "desktop_note",
                "text": "书桌上泡好了温麦茶。",
                "privacy_class": "PC1_PARTNER_SHARED",
                "provenance_refs": ["v09:slot:2026-11-23:1000"],
            },
            actor_side="subject",
            now_iso=_iso("10:10"),
        )
        self.assertEqual(c_ok, 200, r_ok)
        eco_doc = json.loads((self.root / "phone" / "v03_ecology.json").read_text(encoding="utf-8"))
        out_recs = eco_doc["reality_bridge"]["outbound_records"]
        last_rec = out_recs[-1]
        self.assertEqual(last_rec["privacy_class"], "PC1_PARTNER_SHARED")
        self.assertEqual(last_rec["provenance_refs"], ["v09:slot:2026-11-23:1000"])
        self.assertTrue(last_rec["audit_text_redacted"])
        self.assertTrue(str(last_rec.get("text_sha256") or "").strip())

    def test_05_ch40_extractor_drop_rupture_and_agree_to_disagree(self) -> None:
        self.assertIn("算了不提这事了", extractor.DROP_RUPTURE_PHRASES)
        self.assertIn("求同存异", extractor.DISAGREEMENT_AGREE_TO_DISAGREE_PHRASES)

        seen: list[dict[str, Any]] = []
        proj = {
            "quarrel": {
                "open_relational_rupture_ids": ["rup_w28_1"],
                "disagreements": [{"disagreement_id": "dis_w28_1", "status": "OPEN"}],
            }
        }

        class _StubET:
            @staticmethod
            def read_emotional_tension(_root: Path, **_kw: Any) -> dict[str, Any]:
                return proj

            @staticmethod
            def apply_emotional_tension_action(_root: Path, payload: dict[str, Any], **_kw: Any) -> dict[str, Any]:
                seen.append(dict(payload))
                return {"ok": True}

        (self.root / "phone" / "emotional_tension.json").write_text(
            '{"quarrel": {"open_relational_rupture_ids": ["rup_w28_1"]}}\n',
            encoding="utf-8",
        )
        with mock.patch.dict(sys.modules, {"components.phone.emotional_tension_view": _StubET}):
            res_drop = extractor.run_post_turn_extraction(
                self.root,
                "别再提这事了，先翻篇吧",
                "好，先放一放。",
                turn_id="w28_t1",
                message_id="w28_m1",
                now_iso=_iso("18:00"),
            )
            res_dis = extractor.run_post_turn_extraction(
                self.root,
                "我们先求同存异，各自保留看法吧",
                "嗯，先这样。",
                turn_id="w28_t2",
                message_id="w28_m2",
                now_iso=_iso("18:05"),
            )
            emitted_empty = extractor._extract_tension_actions(
                self.root,
                "晚上吃番茄炖牛腩吧",
                turn_key="w28_t3",
                now_iso=_iso("18:10"),
                proj={"quarrel": {"open_relational_rupture_ids": [], "disagreements": []}},
            )

        self.assertGreaterEqual(res_drop["action_count"], 1, res_drop)
        self.assertEqual(seen[0]["action"], "request_drop")
        self.assertEqual(seen[0]["rupture_id"], "rup_w28_1")

        self.assertGreaterEqual(res_dis["action_count"], 1, res_dis)
        self.assertEqual(seen[1]["action"], "settle_disagreement")
        self.assertEqual(seen[1]["disagreement_id"], "dis_w28_1")
        self.assertEqual(seen[1]["outcome"], "AGREE_TO_DISAGREE")

        self.assertEqual(emitted_empty, [])
        self.assertEqual(len(seen), 2)


if __name__ == "__main__":
    unittest.main()
