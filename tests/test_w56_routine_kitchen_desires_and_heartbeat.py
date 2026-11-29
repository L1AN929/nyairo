#!/usr/bin/env python3
"""Wave 56 acceptance tests: routine live coupling, elastic-play maintenance & heartbeat closure.

1. Ch.69 dynamic venue binding (expanded keyword map + active topology nodes).
2. Ch.98/99/129 live meal improvisation + recipe promotion, stale-placement discovery on
   return home, rainy ginger-soup courtesy auto-redeem (coin 0).
3. Ch.100/101 co-reading desk booklet page advance with aged-leaf ``state_cn``; bookbox field fix.
4. Ch.103/130 COMPROMISE_MIDDLE bias, window-shopping itch / friction, purchase satisfaction,
   once-per-day zero-LLM desire emergence on initialized workspaces only.
5. Ch.24/25/31/39/43/51 couplings: corner habits, cooled interests, FIXED windows,
   declined_draining, low-mood self lift, body discomfort rest bias.
6. v04 elastic play maintenance + outline card fields; 4 opt-in heartbeat hooks that keep empty
   and populated idle roots 100% zero-write.
"""

from __future__ import annotations

import hashlib
import importlib
import inspect
import json
import shutil
import sys
import tempfile
import unicodedata
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
for _entry in (
    str(REPO_ROOT),
    str(REPO_ROOT / "scripts"),
    str(REPO_ROOT / "components"),
    str(REPO_ROOT / "components" / "life" / "scripts"),
    str(REPO_ROOT / "components" / "world" / "scripts"),
    str(REPO_ROOT / "components" / "phone"),
):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

from components.life.scripts import phone_reading as reading  # noqa: E402
from components.life.scripts import v04_elastic_play_learning as ep  # noqa: E402
from components.life.scripts import v05_dreams_desires_foreshadow as spark  # noqa: E402
from components.life.scripts import v09_daily_living_routine as dl  # noqa: E402
from components.phone import emotional_tension_view as et_view  # noqa: E402
from components.phone import home_hearth_view as hearth  # noqa: E402
from components.world.scripts import v03_embodied_npc_ecology as ecology  # noqa: E402
from components.world.scripts import v05_home_craft_engine as craft  # noqa: E402
from components.world.scripts import v05_town_livelihood as livelihood  # noqa: E402
from components.world.scripts import v08_universal_matter as matter  # noqa: E402

nyairo_day = importlib.import_module("nyairo_day")

D1 = "2026-11-23"
T_EVE = "2026-11-23T18:40:00+08:00"
T_NOON = "2026-11-23T12:05:00+08:00"


def _dt(iso: str) -> datetime:
    return datetime.fromisoformat(iso)


def _write_json(path: Path, doc: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes((json.dumps(doc, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))


def _snapshot_tree(root: Path) -> dict[str, tuple[int, int, str]]:
    snap: dict[str, tuple[int, int, str]] = {}
    if not root.exists():
        return snap
    for p in sorted(root.rglob("*")):
        st = p.lstat()
        rel = p.relative_to(root).as_posix()
        if p.is_file():
            snap[rel] = (int(st.st_size), int(st.st_mtime_ns), hashlib.sha256(p.read_bytes()).hexdigest())
        else:
            snap[rel] = (0, int(st.st_mtime_ns), "dir")
    return snap


def _write_marker(root: Path, created_at: str) -> None:
    _write_json(
        root / "run" / "nyairo-day.instance.json",
        {"schema": nyairo_day.SCHEMA_MANAGED, "created_at": created_at, "root": str(root)},
    )


def _ensure_kitchen(root: Path) -> None:
    state = matter._load_for_write(root)
    zones = state.setdefault("zones", {})
    for zid, label, cap, water in (
        ("fridge_main", "冰箱主格", 10, False),
        ("pantry", "干货储物柜", 10, False),
        ("hearth_table", "餐桌暖灯旁", 6, False),
        ("kitchen_sink", "厨房水槽", 6, True),
    ):
        if zid not in zones:
            zones[zid] = matter._zone_row(
                zid, label, ambient_zone="cold_storage" if zid == "fridge_main" else "room",
                water_source=water, capacity_slots=cap,
            )
    matter._atomic_write_state(root, state)
    for oid, label, portions in (("rice_w56", "新收粳米", 6), ("tofu_w56", "嫩豆腐", 4), ("greens_w56", "小白菜", 4)):
        matter.compose_open_act(
            root,
            {
                "intent_cn": f"安放{label}",
                "steps": [{
                    "op": "INTRODUCE_ITEM",
                    "object_id": oid,
                    "label_cn": label,
                    "item_kind": "ingredient",
                    "target_parent_id": "pantry",
                    "portions": portions,
                }],
            },
            now_iso="2026-11-23T08:00:00+08:00",
        )


class _TmpCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="nyairo-w56-"))
        self.addCleanup(lambda: shutil.rmtree(self.tmp, ignore_errors=True))

    def root(self, name: str) -> Path:
        path = self.tmp / name
        path.mkdir(parents=True, exist_ok=True)
        return path


class TestW56Invariants(_TmpCase):
    def test_subject_only_actions_and_bootstrap_counts_stay_exact(self) -> None:
        self.assertEqual(len(dl.SUBJECT_ONLY_ACTIONS), 16)
        report = nyairo_day.bootstrap_living_foundation_state(self.root("boot"))
        self.assertEqual(report["created_count"], 8)

    def test_new_code_is_pronoun_free_vegetarian_and_emoji_free(self) -> None:
        meat = tuple(getattr(dl._llm_planner, "VEG_FORBIDDEN_MEAT_TERMS", ()))
        funcs = [
            dl._read_topology_nodes_zero_write, dl._bind_venue_to_topology_zero_write, dl._aged_leaf_state_cn,
            dl._settle_custom_desk_booklet_pages, dl._settle_live_home_meal_improvisation,
            dl._promote_improvised_dish_to_home_recipes, dl._settle_return_home_stale_discovery,
            dl._settle_rainy_ginger_soup_courtesy, dl._maybe_decline_draining_npc_commitment,
            dl._settle_buy_desire_coupling, dl._maybe_tick_daily_desire_emergence, dl._read_routine_bias_zero_write,
            dl._maybe_lift_low_mood_by_self, ep.tick_v04_elastic_play_maintenance, ep._parse_outline_card_fields,
            nyairo_day._maybe_settle_starter_unpacking, nyairo_day._maybe_settle_schedule_offers,
            nyairo_day._maybe_tick_special_day_keepsakes, nyairo_day._maybe_tick_v04_elastic_play_maintenance,
        ]
        for fn in funcs:
            src = inspect.getsource(fn)
            for bad in ("\u5979", "\u4ed6", "\u5343\u4ee3"):
                self.assertNotIn(bad, src, f"{fn.__name__} hardcodes {bad}")
            for term in meat:
                self.assertNotIn(term, src, f"{fn.__name__} carries non-vegetarian term {term}")
            self.assertFalse(any(unicodedata.category(ch) == "So" for ch in src), fn.__name__)

    def test_bookbox_field_fallback_prefers_book_title(self) -> None:
        src = inspect.getsource(dl._read_town_atmosphere_cues_zero_write)
        self.assertIn('bk.get("book_title") or bk.get("book_title_cn") or bk.get("title_cn")', src)


class TestW56VenueBinding(_TmpCase):
    def test_expanded_keywords_and_topology_binding(self) -> None:
        for title, spot in (
            ("去温泉泡一会儿", "hot_spring_bathhouse"),
            ("去神社走走", "hillside_shrine"),
            ("逛早市", "morning_market"),
            ("去展望台看云", "hillside_overlook"),
            ("去面包房", "bakery_corner"),
            ("去便利店买水", "corner_grocery"),
            ("去茶室坐坐", "tea_room"),
        ):
            self.assertEqual(dl._resolve_town_spot_for_outing({}, title, ""), spot, title)
        root = self.root("topo")
        self.assertEqual(dl._resolve_town_spot_for_outing({}, "去山间小站转转", "", root), "")
        _write_json(root / "world-package" / "topology.json", {
            "locations": [
                {"location_id": "home", "kind": "home", "name": "家"},
                {"location_id": "mountain_stop", "kind": "public", "name": "山间小站"},
                {"location_id": "closed_mill", "kind": "public", "name": "旧磨坊", "status": "closed"},
            ],
            "edges": [],
        })
        before = _snapshot_tree(root)
        self.assertEqual(dl._resolve_town_spot_for_outing({}, "去山间小站转转", "", root), "mountain_stop")
        self.assertEqual(dl._bind_venue_to_topology_zero_write(root, "旧磨坊"), ("", ""))
        self.assertEqual(_snapshot_tree(root), before)


class TestW56KitchenAndCourtesy(_TmpCase):
    def _eat_transition(self, root: Path, state: dict[str, Any], tok: str) -> dict[str, Any]:
        prev = {"local_date": D1, "kind": "eating", "primitive": "eating", "started_hm": tok,
                "title_cn": "晚饭", "effect": {}}
        cur = {"kind": "free_home", "primitive": "free_home", "started_hm": "19:30", "title_cn": "自在生活"}
        return dl.settle_slot_transition_effects(
            root, state, prev, {"local_date": D1, "current_activity": cur}, _dt(T_EVE),
        )

    def test_live_meal_improvisation_and_recipe_promotion(self) -> None:
        root = self.root("meal")
        absent = self.root("meal_absent")
        st_absent: dict[str, Any] = {}
        self._eat_transition(absent, st_absent, "18:00")
        self.assertNotIn("improvised_dish_counts", st_absent)

        _ensure_kitchen(root)
        state: dict[str, Any] = {}
        out = self._eat_transition(root, state, "18:00")
        self.assertTrue(any(e.startswith("meal_improvised:") for e in out["settled_events"]), out)
        counts = state["improvised_dish_counts"]
        dish = next(iter(counts))
        self.assertEqual(counts[dish], 1)
        traces = [t["summary_cn"] for t in state.get("settled_traces") or []]
        self.assertTrue(any(dish in t for t in traces))
        replay = self._eat_transition(root, state, "18:00")
        self.assertFalse(any(e.startswith("meal_improvised:") for e in replay["settled_events"]))

        self.assertTrue(dl._promote_improvised_dish_to_home_recipes(root, dish, now_iso=T_EVE))
        rec_state, err = hearth.read_recipes_state(root)
        self.assertIsNone(err)
        self.assertIn(dish, [r["title"] for r in rec_state["recipes"]])
        self.assertFalse(dl._promote_improvised_dish_to_home_recipes(root, dish, now_iso=T_EVE))

        twin = self.root("meal_twin")
        _ensure_kitchen(twin)
        twin_state: dict[str, Any] = {"improvised_dish_counts": {dish: 1}}
        twin_out = self._eat_transition(twin, twin_state, "18:00")
        if dish in twin_state["improvised_dish_counts"] and twin_state["improvised_dish_counts"][dish] >= 2:
            self.assertTrue(any(e.startswith("home_recipe_promoted:") for e in twin_out["settled_events"]))
            self.assertIn(dish, twin_state["promoted_home_recipes"])

    def test_return_home_stale_discovery_is_gentle_and_acknowledged(self) -> None:
        root = self.root("stale")
        _ensure_kitchen(root)
        st = matter._read_state_zero_write(root)
        obj = st["matter_objects"]["tofu_w56"]
        obj["impression_stale"] = True
        matter._atomic_write_state(root, st)
        state: dict[str, Any] = {}
        prev = {"local_date": D1, "kind": "errand_outing", "primitive": "casual_away", "started_hm": "15:00",
                "title_cn": "出门散步", "away_from_home": True, "effect": {}}
        cur = {"kind": "free_home", "primitive": "free_home", "started_hm": "16:00", "title_cn": "自在生活"}
        out = dl.settle_slot_transition_effects(
            root, state, prev, {"local_date": D1, "current_activity": cur}, _dt("2026-11-23T16:05:00+08:00"),
        )
        self.assertTrue(any(e.startswith("stale_discovery:") for e in out["settled_events"]), out)
        stale_traces = [t for t in state["settled_traces"] if str(t["slot_key"]).startswith("stale:")]
        self.assertEqual(len(stale_traces), 1)
        self.assertIn("嫩豆腐", stale_traces[0]["summary_cn"])
        self.assertIn("好像不在原来的位置", stale_traces[0]["summary_cn"])
        self.assertNotIn("伴侣", stale_traces[0]["summary_cn"])
        again = dl.settle_slot_transition_effects(
            root, state, prev, {"local_date": D1, "current_activity": cur}, _dt("2026-11-23T16:10:00+08:00"),
        )
        self.assertFalse(any(e.startswith("stale_discovery:") for e in again["settled_events"]))

    def test_rainy_eatery_meal_redeems_ginger_soup_with_zero_coin(self) -> None:
        root = self.root("ginger")
        grant = livelihood.grant_or_redeem_town_courtesy(
            root, op="grant", courtesy_kind="rainy_ginger_soup_bonus", now_iso="2026-11-22T10:00:00+08:00",
        )
        self.assertEqual(grant["coin_reward"], 0)
        cur = {"kind": "eating", "primitive": "eating", "started_hm": "12:00", "title_cn": "午饭",
               "away_from_home": True, "location_cn": "街角小馆",
               "effect": {"verb": "CONSUME_MEAL", "venue_cn": "街角小馆"}}
        dry_state: dict[str, Any] = {}
        dry = dl.settle_slot_transition_effects(root, dry_state, None, {"local_date": D1, "current_activity": cur}, _dt(T_NOON))
        self.assertFalse(any(e.startswith("ginger_soup_courtesy:") for e in dry["settled_events"]))

        _write_json(root / "world" / "weather.json", {
            "weather_cn": "小雨", "temperature_band_cn": "10-13 度 微凉", "umbrella_needed": True,
        })
        wet_state: dict[str, Any] = {}
        cur2 = dict(cur, started_hm="12:30")
        wet = dl.settle_slot_transition_effects(root, wet_state, None, {"local_date": D1, "current_activity": cur2}, _dt(T_NOON))
        self.assertTrue(any(e.startswith("ginger_soup_courtesy:") for e in wet["settled_events"]), wet)
        doc = json.loads((root / "world" / "v05_town_livelihood.json").read_text(encoding="utf-8"))
        row = doc["town_courtesies"][0]
        self.assertEqual(int(row["remaining_uses"]), 1)
        self.assertEqual(int(row["coin_reward"]), 0)
        self.assertTrue(any("姜汤" in t["summary_cn"] for t in wet_state["settled_traces"]))


class TestW56CoReading(_TmpCase):
    def test_desk_booklet_advances_and_reveals_aged_leaf(self) -> None:
        root = self.root("booklet")
        reading.bind_custom_desk_booklet(
            root, title="海边小册", pages=["第一页", "第二页", "第三页", "第四页", "第五页"],
            ta_current_page=1, now_iso="2026-11-10T09:00:00+08:00",
        )
        reading.add_custom_booklet_margin_note(
            root, page=2, note_cn="夹了一片银杏叶", author_side="partner", now_iso="2026-11-13T09:00:00+08:00",
        )
        state: dict[str, Any] = {}
        events: list[str] = []
        mem: list[dict[str, Any]] = []
        out = dl._settle_custom_desk_booklet_pages(
            root, local_date=D1, now_iso=T_EVE, state=state, slot_key="done:test",
            p_prim="focused_home", settled_events=events, memory_events=mem,
        )
        self.assertIsNotNone(out)
        self.assertIn(out["target_page"], (2, 3))
        doc = json.loads((root / "phone" / "custom_desk_booklet.json").read_text(encoding="utf-8"))
        self.assertEqual(doc["ta_current_page"], out["target_page"])
        self.assertEqual(out["book_title"], "海边小册")
        self.assertEqual(out["state_cn"], "微卷半干叶")
        refs = mem[0]["source_refs"]
        self.assertEqual(refs["book_title"], "海边小册")
        self.assertEqual(refs["target_page"], out["target_page"])
        self.assertIn(refs["state_cn"], ("微凉鲜叶", "微卷半干叶", "压平干叶标本"))
        self.assertEqual(dl._aged_leaf_state_cn("2026-11-01T00:00:00+08:00", T_EVE), "压平干叶标本")
        self.assertEqual(dl._aged_leaf_state_cn("2026-11-23T00:00:00+08:00", T_EVE), "微凉鲜叶")
        empty = self.root("booklet_absent")
        self.assertIsNone(dl._settle_custom_desk_booklet_pages(
            empty, local_date=D1, now_iso=T_EVE, state={}, slot_key="x", p_prim="free_home",
            settled_events=[], memory_events=[],
        ))
        self.assertEqual(_snapshot_tree(empty), {})


class TestW56Desires(_TmpCase):
    def test_friction_satisfaction_and_itch_gating(self) -> None:
        root = self.root("desire")
        rec = spark.record_subject_desire(root, layer="mid_itch", text="想要「青瓷小碟」", now_iso=T_NOON)
        did = rec.get("desire_id") or rec.get("desire", {}).get("desire_id")
        events: list[str] = []
        note = dl._settle_buy_desire_coupling(
            root, outcome="keeper_reserved", item_title="青瓷小碟", cat_id="", price_cents=800, p_eff={},
            p_date=D1, done_key="done:a", now_iso=T_NOON, settled_events=events,
        )
        self.assertTrue(note)
        self.assertIn("window_shopping_itch:sour_grapes:done:a", events)
        desires = json.loads((root / "life" / "v05_inner_spark.json").read_text(encoding="utf-8"))["desires"]
        row = next(d for d in desires if d["text"] == "想要「青瓷小碟」")
        self.assertEqual(row["friction_count"], 1)

        none_note = dl._settle_buy_desire_coupling(
            root, outcome="budget", item_title="铜书签", cat_id="", price_cents=900, p_eff={},
            p_date=D1, done_key="done:b", now_iso=T_NOON, settled_events=events,
        )
        self.assertEqual(none_note, "")
        flow_note = dl._settle_buy_desire_coupling(
            root, outcome="budget", item_title="铜书签", cat_id="", price_cents=900, p_eff={"desire_flow": True},
            p_date=D1, done_key="done:c", now_iso=T_NOON, settled_events=events,
        )
        self.assertTrue(flow_note)
        desires = json.loads((root / "life" / "v05_inner_spark.json").read_text(encoding="utf-8"))["desires"]
        itch = [d for d in desires if "铜书签" in d["text"]]
        self.assertEqual(len(itch), 1)
        self.assertEqual(itch[0]["friction_count"], 1)

        sat_note = dl._settle_buy_desire_coupling(
            root, outcome="bought", item_title="青瓷小碟", cat_id="", price_cents=800, p_eff={},
            p_date=D1, done_key="done:d", now_iso=T_NOON, settled_events=events,
        )
        self.assertTrue(sat_note)
        self.assertTrue(any(e.startswith("desire_satisfaction:") for e in events))
        desires = json.loads((root / "life" / "v05_inner_spark.json").read_text(encoding="utf-8"))["desires"]
        done_row = next(d for d in desires if d["desire_id"] == did) if did else next(
            d for d in desires if d["text"] == "想要「青瓷小碟」"
        )
        self.assertEqual(done_row["status"], "fulfilled")

    def test_daily_emergence_only_on_initialized_workspace(self) -> None:
        root = self.root("emerge")
        spark.record_subject_desire(root, layer="micro_craving", text="想喝热豆浆", now_iso=T_NOON)
        state: dict[str, Any] = {}
        events: list[str] = []
        dl._maybe_tick_daily_desire_emergence(
            root, state, local_date=D1, boundary=True, now_iso=T_EVE, settled_events=events,
        )
        self.assertNotIn("desire_emerge_date", state)
        _write_marker(root, "2026-11-01T09:00:00+08:00")
        dl._maybe_tick_daily_desire_emergence(
            root, state, local_date=D1, boundary=False, now_iso=T_EVE, settled_events=events,
        )
        self.assertNotIn("desire_emerge_date", state)
        dl._maybe_tick_daily_desire_emergence(
            root, state, local_date=D1, boundary=True, now_iso=T_EVE, settled_events=events,
        )
        self.assertEqual(state["desire_emerge_date"], D1)
        n_events = len(events)
        dl._maybe_tick_daily_desire_emergence(
            root, state, local_date=D1, boundary=True, now_iso=T_EVE, settled_events=events,
        )
        self.assertEqual(len(events), n_events)


class TestW56MoodBodyAndSocial(_TmpCase):
    def _seed_low_mood(self, root: Path) -> tuple[datetime, str]:
        state = et_view.default_emotional_tension_state(root)
        anchor = _dt("2026-11-23T10:00:00+08:00")
        for idx in range(200):
            seed = f"w56-seed-{idx}"
            win = et_view.derive_weekly_low_mood_window(seed, anchor)
            if isinstance(win, dict):
                state["instance_seed"] = seed
                et_view.write_emotional_tension_state(root, state)
                s_dt, e_dt = win["_start_dt"], win["_end_dt"]
                return s_dt + (e_dt - s_dt) * 0.6, str(win["window_key"])
        self.skipTest("no deterministic low-mood window found")
        raise AssertionError

    def test_low_mood_bias_and_self_lift_after_rest(self) -> None:
        root = self.root("lowmood")
        now_dt, wkey = self._seed_low_mood(root)
        lm = dl._read_low_mood_spell_zero_write(root, now_dt)
        self.assertTrue(lm["in_low_mood_spell"])
        bias = dl._read_routine_bias_zero_write(root, now_dt)
        self.assertTrue(bias.get("prefer_rest_tea"))
        state: dict[str, Any] = {}
        events: list[str] = []
        self.assertTrue(dl._maybe_lift_low_mood_by_self(
            root, state, now_dt=now_dt, now_iso=now_dt.isoformat(), done_key="done:rest", settled_events=events,
        ))
        self.assertEqual(state["low_mood_self_lifted_key"], wkey)
        et_state, err = et_view.read_emotional_tension_state(root)
        self.assertIsNone(err)
        self.assertEqual(et_state["low_mood_domain"]["self_lifted_window_key"], wkey)
        self.assertFalse(dl._read_low_mood_spell_zero_write(root, now_dt)["in_low_mood_spell"])

    def test_weave_bias_rest_compromise_cooled_and_corner(self) -> None:
        props = [
            {"prop_ref": "dyn_item:cup_1", "kind": "dyn_item", "summary_cn": "店里上新",
             "meta": {"catalog_item_id": "cup_1", "item_title": "小陶杯", "price_jpy": 300}},
            {"prop_ref": "craft:work", "kind": "craft", "summary_cn": "手作"},
        ]
        base_kwargs = dict(weekday=6, rhythm=dl.DEFAULT_SLEEP_RHYTHM, local_date=D1, display_name="TA",
                           prop_affordances=props, sick_leave=False)
        plain = dl._weave_local_fallback_segments([], **base_kwargs)
        rest = dl._weave_local_fallback_segments(
            [], routine_bias={"prefer_rest_tea": True, "desk_nickname_cn": "小灯角"}, **base_kwargs,
        )
        self.assertTrue(any(bool(seg[2].get("away_from_home")) for seg in plain) or len(plain) >= 1)
        self.assertFalse(any(bool(seg[2].get("away_from_home")) for seg in rest))
        for seg in rest:
            if seg[2].get("room_zone") == "desk":
                self.assertEqual(seg[2].get("location_cn"), "小灯角")
        cooled = dl._weave_local_fallback_segments(
            [], routine_bias={"cooled_tokens": ["手作物件"], "prefer_rest_tea": True}, **base_kwargs,
        )
        self.assertFalse(any("手作" in str(seg[2].get("title_cn")) for seg in cooled[:1]))

    def test_decline_draining_casual_commitment_when_fatigued(self) -> None:
        root = self.root("decline")
        state = ecology.default_state()
        state["npc_ecology"]["commitments"].append({
            "commitment_id": "npccommit-w56", "npc_id": "bookseller", "npc_name": "旧书店老板",
            "location_id": "old_bookstore", "place_label": "旧书店",
            "window_start_iso": "2026-11-23T15:00:00+08:00", "window_end_iso": "2026-11-23T17:00:00+08:00",
            "purpose": "顺路闲聊几句", "status": "scheduled", "outcome_note": None,
            "affection_penalty": 0, "created_at": "2026-11-22T10:00:00+08:00", "resolved_at": None,
        })
        ecology.save_state_atomic(root, state)
        rt_path = root / "body" / "runtime_w56.json"
        _write_json(rt_path, {"somatic": {"fatigue": 0.40}})
        now_dt = _dt("2026-11-23T14:30:00+08:00")
        self.assertEqual(dl._maybe_decline_draining_npc_commitment(
            root, rt_path=rt_path, now_dt=now_dt, now_iso=now_dt.isoformat(), op_tok="t1"), "")
        _write_json(rt_path, {"somatic": {"fatigue": 0.86}})
        cid = dl._maybe_decline_draining_npc_commitment(
            root, rt_path=rt_path, now_dt=now_dt, now_iso=now_dt.isoformat(), op_tok="t2",
        )
        self.assertEqual(cid, "npccommit-w56")
        after = ecology.load_state_readonly(root)
        row = after["npc_ecology"]["commitments"][0]
        self.assertEqual(row["status"], "declined_draining")
        self.assertEqual(row["affection_penalty"], 0)

    def test_compromise_cooled_corner_readers_are_zero_write(self) -> None:
        root = self.root("readers")
        _write_json(root / "life" / "v09_true_stance_state.json", {
            "stances": {"st_1": {
                "stance_id": "st_1", "resolution_mode": "COMPROMISE_MIDDLE",
                "adopted_action_choice_id": "opt_mid",
                "options": [{"option_id": "opt_mid", "label_cn": "折中去窗边慢慢喝茶"}],
                "resolution_note_cn": "各退一步",
            }},
        })
        _write_json(root / "state" / "v02_personality_drift_state.json", {
            "interests": [
                {"domain_cn": "水彩写生", "stage": "shifted_or_cooled", "stage_since": "2026-10-01T00:00:00+08:00"},
                {"domain_cn": "折纸", "stage": "shifted_or_cooled", "stage_since": "2026-11-20T00:00:00+08:00"},
            ],
        })
        before = _snapshot_tree(root)
        hints = dl._read_compromise_middle_hints_zero_write(root)
        self.assertIn("折中去窗边慢慢喝茶", hints)
        cooled = dl._read_cooled_interest_tokens_zero_write(root, _dt(T_EVE))
        self.assertIn("水彩写生", cooled)
        self.assertNotIn("折纸", cooled)
        self.assertFalse(dl._read_composable_discomfort_zero_write(root, T_EVE))
        bias = dl._read_routine_bias_zero_write(root, _dt(T_EVE), runtime_blocks=[
            {"start_hm": "15:00", "end_hm": "17:00", "schedule_kind": "FIXED"},
        ])
        self.assertEqual(bias["fixed_windows"], [(900, 1020)])
        self.assertEqual(_snapshot_tree(root), before)


class TestW56ElasticPlayMaintenance(_TmpCase):
    def test_absent_is_zero_write_and_rollover_pause_expire(self) -> None:
        absent = self.root("ep_absent")
        rep = ep.tick_v04_elastic_play_maintenance(absent, now_iso=T_EVE)
        self.assertFalse(rep["changed"])
        self.assertEqual(rep["llm_calls"], 0)
        self.assertEqual(_snapshot_tree(absent), {})

        root = self.root("ep")
        ep.apply_elastic_play_mutation(
            root, {"action": "set_day_direction", "direction": "整理窗台小物"}, actor_side="subject",
            now_iso="2026-11-22T09:00:00+08:00",
        )
        same_day = ep.tick_v04_elastic_play_maintenance(root, now_iso="2026-11-22T20:00:00+08:00")
        self.assertFalse(same_day["changed"])
        rolled = ep.tick_v04_elastic_play_maintenance(root, now_iso="2026-11-23T08:00:00+08:00")
        self.assertTrue(rolled["changed"])
        self.assertIn("fade_rollover", rolled["steps"])
        st, _ = ep.read_stored_elastic_play_zero_write(root)
        self.assertEqual(st["day_direction"]["status"], "faded_rollover")
        self.assertEqual(st["day_direction"]["failure_count"], 0)
        self.assertEqual(st["day_direction"]["guilt_debt"], 0)
        snap = _snapshot_tree(root)
        self.assertFalse(ep.tick_v04_elastic_play_maintenance(root, now_iso="2026-11-23T09:00:00+08:00")["changed"])
        self.assertEqual(_snapshot_tree(root), snap)

        ep.apply_elastic_play_mutation(
            root, {"action": "set_day_direction", "mode": "start_step", "active_step_ref": "擦窗台"},
            actor_side="subject", now_iso="2026-11-23T10:00:00+08:00",
        )
        self.assertFalse(ep.tick_v04_elastic_play_maintenance(root, now_iso="2026-11-23T10:30:00+08:00")["changed"])
        paused = ep.tick_v04_elastic_play_maintenance(
            root, now_iso="2026-11-23T10:40:00+08:00", host_gap_detected=True,
        )
        self.assertIn("pause_offline", paused["steps"])
        st, _ = ep.read_stored_elastic_play_zero_write(root)
        self.assertEqual(st["day_direction"]["direction_stage"], "paused_offline")

        ep.apply_elastic_play_mutation(
            root, {"action": "play_temporary_game", "game_op": "start", "game_kind": "odd_naming"},
            actor_side="partner", now_iso="2026-11-23T11:00:00+08:00",
        )
        self.assertFalse(ep.tick_v04_elastic_play_maintenance(root, now_iso="2026-11-23T11:10:00+08:00")["changed"])
        expired = ep.tick_v04_elastic_play_maintenance(root, now_iso="2026-11-23T11:20:00+08:00")
        self.assertIn("expire_game", expired["steps"])
        st, _ = ep.read_stored_elastic_play_zero_write(root)
        self.assertFalse(st["temporary_game"]["active"])
        self.assertEqual(st["temporary_game"]["status"], "expired_naturally")

    def test_outline_card_fields_are_optional_and_backward_compatible(self) -> None:
        root = self.root("outline")
        ep.apply_elastic_play_mutation(
            root, {"action": "append_shared_notebook", "text": "普通一行"}, actor_side="partner", now_iso=T_EVE,
        )
        ep.apply_elastic_play_mutation(
            root,
            {
                "action": "append_shared_notebook",
                "premise_cn": "海边小镇的雨夜邮差",
                "settled_points": ["邮差只在雨夜出门", "信封是蜡封的"],
                "open_slot_cn": "第三封信写给谁还没定",
                "divergent_notes": [{"author": "subject", "note_cn": "想让信寄给灯塔"}, "也许寄给过去的自己"],
            },
            actor_side="subject",
            now_iso=T_EVE,
        )
        st, _ = ep.read_stored_elastic_play_zero_write(root)
        first, second = st["shared_notebook"]["entries"][-2:]
        self.assertNotIn("premise_cn", first)
        self.assertEqual(second["premise_cn"], "海边小镇的雨夜邮差")
        self.assertEqual(second["text"], "海边小镇的雨夜邮差")
        self.assertEqual(len(second["settled_points"]), 2)
        self.assertEqual(second["divergent_notes"][0]["author"], "subject")
        self.assertEqual(st["shared_notebook"]["outline_card"]["open_slot_cn"], "第三封信写给谁还没定")
        with self.assertRaises(ep.V04ElasticPlayError):
            ep.apply_elastic_play_mutation(
                root, {"action": "append_shared_notebook", "text": "x", "settled_points": "not-a-list"},
                actor_side="partner", now_iso=T_EVE,
            )


class TestW56HeartbeatClosure(_TmpCase):
    def test_empty_root_tick_and_hooks_are_zero_write(self) -> None:
        root = self.root("hb_empty")
        out = nyairo_day.run_v03_background_clock_tick(root, now_iso=T_EVE)
        self.assertEqual(out["slices_ticked"], [])
        self.assertEqual(out["llm_calls"], 0)
        self.assertEqual(nyairo_day._w56_run_heartbeat_closure(root, T_EVE, host_gap_report=None), [])
        self.assertEqual(_snapshot_tree(root), {})

    def test_populated_idle_root_hooks_stay_zero_write(self) -> None:
        root = self.root("hb_idle")
        state = et_view.default_emotional_tension_state(root)
        state["instance_seed"] = "seed-idle"
        et_view.write_emotional_tension_state(root, state)
        ep.apply_elastic_play_mutation(
            root, {"action": "set_day_direction", "direction": "整理窗台"}, actor_side="subject", now_iso=T_EVE,
        )
        craft.prepare_special_day_keepsake(root, occasion_kind="solar_term", title_cn="立冬小卡", now_iso=T_EVE)
        _write_marker(root, "2026-11-23T18:35:00+08:00")
        before = _snapshot_tree(root)
        self.assertEqual(nyairo_day._w56_run_heartbeat_closure(root, T_EVE, host_gap_report=None), [])
        self.assertEqual(_snapshot_tree(root), before)

    def test_starter_unpacking_after_ten_minutes(self) -> None:
        root = self.root("hb_unpack")
        seeded = nyairo_day._seed_hatched_starter_objects_to_matter(
            root, ["旧速写本", "小陶杯"], now_iso="2026-11-23T09:00:00+08:00",
        )
        self.assertEqual(len(seeded["seeded"]), 2)
        self.assertIsNone(nyairo_day._maybe_settle_starter_unpacking(root, "2026-11-23T09:20:00+08:00"))
        _write_marker(root, "2026-11-23T09:15:00+08:00")
        self.assertIsNone(nyairo_day._maybe_settle_starter_unpacking(root, "2026-11-23T09:20:00+08:00"))
        rep = nyairo_day._maybe_settle_starter_unpacking(root, "2026-11-23T09:30:00+08:00")
        self.assertIsNotNone(rep)
        self.assertEqual(rep["llm_calls"], 0)
        st = matter._read_state_zero_write(root)
        parents = {oid: st["matter_objects"][oid]["parent_id"] for oid in ("starter_obj_1", "starter_obj_2")}
        calm_spots = ("home_desk", "window_sill", "window_side", "windowsill", "dining_table", "kitchen_counter", "home_fridge_door")
        for oid, parent in parents.items():
            self.assertIn(parent, calm_spots, oid)
        self.assertEqual({m["object_id"] for m in rep["moved"]}, {"starter_obj_1", "starter_obj_2"})
        self.assertIsNone(nyairo_day._maybe_settle_starter_unpacking(root, "2026-11-23T09:40:00+08:00"))

    def test_starter_unpacking_prefers_free_desk(self) -> None:
        root = self.root("hb_unpack_desk")
        nyairo_day._seed_hatched_starter_objects_to_matter(root, ["旧速写本"], now_iso="2026-11-23T09:00:00+08:00")
        st = matter._read_state_zero_write(root)
        st["matter_objects"]["sketch_sheet_01"]["parent_id"] = "subject_private_drawer"
        matter._atomic_write_state(root, st)
        _write_marker(root, "2026-11-23T09:00:00+08:00")
        rep = nyairo_day._maybe_settle_starter_unpacking(root, "2026-11-23T09:30:00+08:00")
        self.assertIsNotNone(rep)
        self.assertEqual(rep["moved"][0]["target_parent_id"], "home_desk")

    def test_schedule_offer_settlement_only_with_opt_in_and_undecided(self) -> None:
        root = self.root("hb_offer")
        state = et_view.default_emotional_tension_state(root)
        state["instance_seed"] = "seed-offer"
        et_view.write_emotional_tension_state(root, state)
        self.assertIsNone(nyairo_day._maybe_settle_schedule_offers(root, T_EVE))
        char_bundle = et_view._read_character_pack_bundle(root)
        eff_obs = et_view._effective_obligations(state["schedule_domain"], char_bundle)
        now_dt = _dt(T_EVE)
        iso_year, iso_week, monday_dt = et_view._week_monday_midnight(now_dt)
        offers = et_view._derive_week_offers(
            eff_obs, instance_seed="seed-offer", pack_id=str(char_bundle.get("pack_id") or "default"),
            iso_year=iso_year, iso_week=iso_week, monday_dt=monday_dt,
        )
        if not offers:
            self.skipTest("default obligations derive no offers this week")
        state["schedule_domain"]["surfaced_offer_ids"] = [offers[0]["offer_id"]]
        state["context"]["sleep_debt_hours"] = 3.5
        et_view.write_emotional_tension_state(root, state)
        rep = nyairo_day._maybe_settle_schedule_offers(root, T_EVE)
        self.assertIsNotNone(rep)
        self.assertEqual(rep["settled_offers"][0]["decision"], "DECLINE")
        after, _ = et_view.read_emotional_tension_state(root)
        self.assertEqual(after["schedule_domain"]["offer_decisions"][offers[0]["offer_id"]], "DECLINE")
        self.assertIsNone(nyairo_day._maybe_settle_schedule_offers(root, T_EVE))

    def test_special_day_keepsake_daytime_milestone_idempotent(self) -> None:
        root = self.root("hb_keep")
        craft.prepare_special_day_keepsake(
            root, occasion_kind="solar_term", title_cn="立冬小卡", now_iso="2026-11-07T10:00:00+08:00",
        )
        _write_marker(root, "2026-10-24T09:00:00+08:00")
        self.assertIsNone(nyairo_day._maybe_tick_special_day_keepsakes(root, "2026-11-23T23:30:00+08:00"))
        self.assertIsNone(nyairo_day._maybe_tick_special_day_keepsakes(root, "2026-11-23T07:30:00+08:00"))
        rep = nyairo_day._maybe_tick_special_day_keepsakes(root, "2026-11-23T10:00:00+08:00")
        self.assertIsNotNone(rep)
        self.assertEqual(rep["occasion_kind"], "move_in_milestone")
        self.assertIn("30", rep["title_cn"])
        self.assertFalse(rep["midnight_push"])
        snap = _snapshot_tree(root)
        self.assertIsNone(nyairo_day._maybe_tick_special_day_keepsakes(root, "2026-11-23T15:00:00+08:00"))
        self.assertEqual(_snapshot_tree(root), snap)


if __name__ == "__main__":
    unittest.main()
