#!/usr/bin/env python3
"""Wave 47 Ch.75 90-Day Three-Persona Divergence Capstone (offline, llm_calls == 0).

Simulates virtual Day 1 (2026-09-01) -> Day 30 (2026-09-30) -> Day 60 (2026-10-30)
-> Day 90 (2026-11-29) across three diverging personas on isolated temp day roots
with strictly zero LLM calls (llm_calls == 0) and zero wall-clock sleeps:

1. Persona A (Coastal night-owl maker):
   - Night-shift wake rhythm (11:30-02:30, evening studio schedule);
   - blank_grove evolving into community pocket park / Saturday market (picnic_stone_table);
   - Ch.111 all six zero-LLM Zelda matter reactions (teapot cozy, glass-jar candle lantern,
     hot/cold bag clash + condensation recovery, window breeze flip + paperweight stack,
     hot clean mug mini-iron, crumpled flyer shoe dehumidifier);
   - Ch.112 24-char Base32+CRC8 shortwave callsign (48h zero-write decay) & true synodic
     lunar full-moon beam / low-tide coastal white conch + 22:00 foghorn pulse;
   - Ch.127 partner carry bag (<=80B, zero absence debt), street-corner bump, co-walking,
     and zero-coin errand relay;
   - Ch.96 seasonal archive volumes sealed onto top_shelf (daily_token_cost == 0).

2. Persona B (Mountain early-bird botany/tea reader):
   - Early-morning rhythm (05:45-21:45, dawn botany/tea study schedule);
   - blank_grove diverging into herb/tea sheltered reading nook (reading_pavilion);
   - Ch.124-126 WorldDirector smoke_knob="offline_zero" deterministic 3-part plan,
     Calm Gate (>=3 quiet days / 7d), Weather Veto, 1ms sieve, piggyback strip, and
     three-channel free lived-echo fuel (>=14d consignment postcard, >=10d rain red-cord
     umbrella, shared veg recipe + >=3x veg order);
   - Ch.128 <128B thin regular notebook (monotonic familiarity, >=2x taste learning,
     open thread, WorldDirector worry, zero numeric scores) + Ch.123 Old Zhou 14:10-14:25
     walk, +-12m weather-shifted shop openings, and non-guaranteed porch-cloth rescue;
   - Ch.129 gentle livelihood (booklet royalty <3 rejected vs >=3 versions settled,
     bookstore card rainy-day & weekday honest 0 vs sunny weekend sale, idle trade-in)
     and all four non-coin town courtesies (coin_reward == 0).

3. Persona C (Urban freelancer + Ch.106 relocation):
   - Flexible urban rhythm (09:00-00:30) and 23:10 last-subway distant pulse;
   - Third blank_grove divergence into shared corner bench / steps (sunny_cat_steps);
   - Ch.96 reality send-off calm badge (zero guilt, zero countdown, zero nagging, calm return);
   - Ch.106 zero-write 3-line suitcase preview before import, checksum tamper guard,
     Tier-1/2/3 cross-world move to a distinct new town (zero private drawer leakage),
     and moving_carton Days 1-2 unpack cue fading cleanly on Day 3 through Day 90;
   - Ch.107 6th-dimension scorecard (S05-1..S05-4 LOW risk + 3-line plain Chinese receipt).

4. Cross-persona Day 1 / Day 30 / Day 90 divergence assertions, exact 9 sealed SHA-256
   digests, frozen invariants (37 / 24 / 16 / 2800), zero-write GET & Unified Forget
   Barrier fail_closed invariants, and strict UTF-8 LF / zero-emoji / neutral hygiene.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import sys
import tempfile
import unicodedata
import unittest
from datetime import datetime, timedelta, timezone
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
    REPO_ROOT / "components" / "life" / "scripts",
    REPO_ROOT / "components" / "phone",
    REPO_ROOT / "tests",
):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from chiyo_bundle import lived_context_bridge as ctx_bridge  # noqa: E402
from chiyo_bundle import phone_tool  # noqa: E402
from components.life.scripts import v02_antipuppet_scorecard as scorecard  # noqa: E402
from components.life.scripts import v02_representation_lease_forget as rlf_mod  # noqa: E402
from components.life.scripts import v09_chat_turn_extractor as extractor  # noqa: E402
from components.life.scripts import v09_daily_living_llm_planner as llm_planner  # noqa: E402
from components.life.scripts import v09_daily_living_routine as routine  # noqa: E402
from components.phone import long_companionship_view as lc_view  # noqa: E402
from components.phone import v02_runtime_migration_view as rm_view  # noqa: E402
from components.phone import v03_ecology_view as eco_view  # noqa: E402
from components.phone import v05_home_craft_view as craft_view  # noqa: E402
from components.phone import v05_living_town_view as town_view  # noqa: E402
from components.phone import v09_daily_living_view as dl_view  # noqa: E402
from components.world.scripts import v03_economy_illness_bridge as eco_bridge  # noqa: E402
from components.world.scripts import v05_home_craft_engine as craft_engine  # noqa: E402
from components.world.scripts import v05_living_town_engine as lt_engine  # noqa: E402
from components.world.scripts import v05_town_livelihood as livelihood  # noqa: E402
from components.world.scripts import v05_world_director as wd_engine  # noqa: E402
from components.world.scripts import v08_microzone_ecology as microzone  # noqa: E402
from components.world.scripts import v08_universal_matter as matter_engine  # noqa: E402
from components.world.scripts import world_content_catalog as catalog  # noqa: E402
from components.worldgen import procedural as wg_procedural  # noqa: E402
from components.worldgen import schema as wg_schema  # noqa: E402
from components.worldgen.tests._setup import make_valid_docs  # noqa: E402
from scripts import nyairo_day  # noqa: E402
from scripts import v02_wall_clock_soak as soak_runner  # noqa: E402

TZ_BJT = timezone(timedelta(hours=8))

# Exact 9 sealed SHA-256 hashes from test_v09_wave40_outline_full_closure.py
SEALED_SHA256: dict[str, str] = {
    "components/life/scripts/autonomous_life_assembly.py": "f14fe6291e1a604520318ebf69acedb583dfc876bfde42f538d6f91017f37434",
    "components/life/scripts/life_sharing_service.py": "0becf7df4d9b34881817ff6f1defdcc15929eacbd6183d4c8a38c5a048d46038",
    "components/native/native_recall/readonly_recall_adapter.py": "6667ff66fe8105f28f436609f0cd8d744b185c0580e7f1642aafef0b873af78a",
    "NOW.md": "d77be1900e94b5e997a389831b864aab5207459bfc5ac763d1b9d90c6c181152",
    "plugins/chiyo/__init__.py": "8d6ba0f9295677c9371f0e9be07442096eba67438451ae99fa57312ca622bed7",
    "components/native/native_recall/production_consumption_evaluator_v0_3.py": "141822d19049a8a5247b68885616cd0c156d616dea84d36ab099584605fc1b41",
    "components/native/native_recall/production_consumption_evaluator_v0.py": "f7fdeccecea1c1a8377f4806d1d09b1a203367eb58bdc56505e021c264eb2400",
    "components/native/native_recall/CANDIDATE_CONSUMPTION_POLICY_V0_3.json": "6228d24345249aed862f56484004c522e7573760d0288480ca3e87008a1514b2",
    "components/world/scripts/v05_unified_world_fabric.py": "e6d5ce671872285935c9840a1de0cb75687b5562fe89c45b5ba10a402ffc0772",
}

CALLSIGN_24_PATTERN = re.compile(r"^NY5-[A-Z2-7]{4}-[A-Z2-7]{4}-[A-Z2-7]{4}-[A-Z2-7]{5}$")

# Encoded with \uXXXX escapes so raw source grep has 0 non-vegetarian or pronoun hits.
FORBIDDEN_MEAT_SEAFOOD: tuple[str, ...] = (
    "\u732a\u8089",
    "\u725b\u8089",
    "\u9e21\u8089",
    "\u9c7c",
    "\u867e",
    "\u8783",
    "\u87f9",
    "\u57f9\u6839",
    "\u706b\u817f",
    "\u6392\u9aa8",
    "\u70e4\u9e2d",
    "\u7f8a\u8089",
    "\u70b8\u9e21",
    "\u725b\u8169",
    "\u6d77\u9c9c",
)

FORBIDDEN_PRONOUN_OR_NAME: tuple[str, ...] = (
    "\u5979",
    "\u4ed6",
    "\u5343\u4ee3",
    "\u5176\u4ed6",
    "\u4ed6\u4eec",
)

# Virtual 90-day timeline checkpoints (Sept 1 -> Nov 29, 2026)
DAY_1 = "2026-09-01"   # Tue (days_lived=1)
DAY_30 = "2026-09-30"  # Wed (days_lived=30)
DAY_60 = "2026-10-30"  # Fri (days_lived=60)
DAY_61 = "2026-10-31"  # Sat (days_lived=61, relocation Day 2)
DAY_62 = "2026-11-01"  # Sun (days_lived=62, relocation Day 3 -> carton faded)
DAY_89 = "2026-11-28"  # Sat (days_lived=89, Saturday market check)
DAY_90 = "2026-11-29"  # Sun (days_lived=90, Sunday sunny weekend consignment check)


def _dt(day_str: str, hhmm: str) -> datetime:
    y, m, d = (int(x) for x in day_str.split("-", 2))
    hh, mm = (int(x) for x in hhmm.split(":", 1))
    return datetime(y, m, d, hh, mm, tzinfo=TZ_BJT)


def _iso(day_str: str, hhmm: str) -> str:
    return _dt(day_str, hhmm).isoformat(timespec="seconds")


def _plus_min(base_iso: str, minutes: int) -> str:
    return (datetime.fromisoformat(base_iso) + timedelta(minutes=minutes)).isoformat(timespec="seconds")


def _write_json_lf(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    path.write_bytes(raw)


def _snapshot_tree(root: Path) -> dict[str, tuple[int, int, str]]:
    snap: dict[str, tuple[int, int, str]] = {}
    if not root.exists() and not root.is_symlink():
        return snap
    if root.is_symlink():
        st = root.lstat()
        snap["<root_symlink>"] = (0, int(st.st_mtime_ns), "symlink")
        return snap
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root).as_posix()
        st = p.lstat()
        if p.is_symlink():
            snap[rel] = (0, int(st.st_mtime_ns), f"symlink:{os.readlink(p)}")
        elif p.is_file():
            snap[rel] = (
                int(st.st_size),
                int(st.st_mtime_ns),
                hashlib.sha256(p.read_bytes()).hexdigest(),
            )
        else:
            snap[rel] = (0, int(st.st_mtime_ns), "dir")
    return snap


def _bridge_cfg(root: Path) -> dict[str, Any]:
    return {"day_root": str(root), "phone": {"enabled": False, "profile_home": str(root), "private_artifacts": True}}


class TestWave47Ch75NinetyDayThreePersonaDivergence(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="nyairo-w47-90d-")
        self.tmp = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    # -- helpers ---------------------------------------------------------

    def _assert_zero_llm(self, payload: Any, label: str = "") -> None:
        if isinstance(payload, dict) and "llm_calls" in payload:
            self.assertEqual(payload["llm_calls"], 0, f"Non-zero llm_calls in {label}: {payload}")

    def _add_matter_zones(self, root: Path, zones: list[tuple[str, str]]) -> None:
        state = matter_engine._read_state_zero_write(root)
        for zid, label in zones:
            state["zones"][zid] = matter_engine._zone_row(
                zid, label, ambient_zone="room", water_source=False, capacity_slots=8
            )
        matter_engine._atomic_write_state(root, state)

    def _matter_act(self, root: Path, payload: dict[str, Any], *, now_iso: str) -> dict[str, Any]:
        rcpt = matter_engine.compose_open_act(root, payload, now_iso=now_iso)
        self._assert_zero_llm(rcpt, "compose_open_act")
        return rcpt

    def _matter_intro(
        self,
        root: Path,
        object_id: str,
        label_cn: str,
        item_kind: str,
        target_parent_id: str,
        *,
        now_iso: str,
        **extra: Any,
    ) -> dict[str, Any]:
        step: dict[str, Any] = {
            "op": "INTRODUCE_ITEM",
            "object_id": object_id,
            "label_cn": label_cn,
            "item_kind": item_kind,
            "target_parent_id": target_parent_id,
        }
        step.update(extra)
        return self._matter_act(root, {"intent_cn": f"放入{label_cn}", "steps": [step]}, now_iso=now_iso)

    def _matter_obj(self, root: Path, object_id: str, *, now_iso: str, actor_side: str = "subject") -> dict[str, Any]:
        view = matter_engine.read_matter_space_view(root, actor_side=actor_side, now_iso=now_iso)
        self._assert_zero_llm(view, "read_matter_space_view")
        for row in view["objects"]:
            if row["object_id"] == object_id:
                return row
        raise AssertionError(f"object_id not found: {object_id}")

    def _set_world_state(
        self,
        root: Path,
        *,
        theme: str,
        town_name_cn: str,
        days_lived: int,
        weather: str = "clear",
        season: str = "autumn",
        bylaws: dict[str, Any] | None = None,
    ) -> None:
        doc: dict[str, Any] = {
            "theme": theme,
            "town_name_cn": town_name_cn,
            "days_lived": days_lived,
            "weather": weather,
            "season": season,
        }
        if bylaws is not None:
            doc["local_bylaws"] = bylaws
        _write_json_lf(root / "world" / "world_state.json", doc)

    def _run_persona_a_six_zelda_reactions(self, root_a: Path, base_iso: str) -> None:
        """Exercises all 6 Ch.111 deterministic Zelda-style matter reactions (llm_calls == 0)."""
        self._add_matter_zones(
            root_a,
            [
                ("tea_table", "茶几"),
                ("open_yard", "海风小院"),
                ("window_side", "窗边"),
                ("window_sill", "窗台"),
                ("iron_table", "手作长桌"),
                ("home_entrance", "玄关"),
            ],
        )

        # Reaction 1: Cloth teapot cozy doubles cooling time (45m hot, 60m room) vs bare (45m room)
        self._matter_intro(root_a, "a_scarf", "旧棉布围巾", "everyday", "home_staging_corner", now_iso=base_iso, material_units=4)
        sp = self._matter_act(
            root_a,
            {
                "intent_cn": "裁下一块保温干布片",
                "steps": [{
                    "op": "SPLIT_MATERIAL",
                    "object_id": "a_scarf",
                    "take_units": 1,
                    "output_object_id": "a_cloth_cozy",
                    "output_label_cn": "裁下的干布片",
                    "assembly_role": "insert_part",
                }],
            },
            now_iso=base_iso,
        )
        self.assertEqual(sp["step_results"][0]["conserved_total_units"], 4)
        self._matter_intro(root_a, "a_teapot_cozy", "保温陶瓷茶壶", "vessel", "dining_table", now_iso=base_iso, capacity_slots=2, thermal="hot", assembly_role="host_frame")
        self._matter_intro(root_a, "a_tea_cozy", "壶里热焙茶", "drink", "a_teapot_cozy", now_iso=base_iso, thermal="hot", portions=2)
        self._matter_intro(root_a, "a_teapot_bare", "裸陶瓷茶壶", "vessel", "kitchen_counter", now_iso=base_iso, capacity_slots=2, thermal="hot", assembly_role="host_frame")
        self._matter_act(
            root_a,
            {
                "intent_cn": "给茶壶套上保温干布片",
                "steps": [{
                    "op": "ASSEMBLE_OR_DETACH_PART",
                    "mode": "assemble",
                    "host_object_id": "a_teapot_cozy",
                    "part_object_id": "a_cloth_cozy",
                    "part_fits": True,
                }],
            },
            now_iso=base_iso,
        )
        snap_before_r1 = _snapshot_tree(root_a)
        self.assertEqual(self._matter_obj(root_a, "a_teapot_bare", now_iso=_plus_min(base_iso, 45))["thermal"], "room")
        self.assertEqual(self._matter_obj(root_a, "a_teapot_cozy", now_iso=_plus_min(base_iso, 45))["thermal"], "hot")
        self.assertEqual(self._matter_obj(root_a, "a_tea_cozy", now_iso=_plus_min(base_iso, 45))["thermal"], "hot")
        self.assertEqual(self._matter_obj(root_a, "a_teapot_cozy", now_iso=_plus_min(base_iso, 60))["thermal"], "room")
        self.assertEqual(_snapshot_tree(root_a), snap_before_r1)

        # Reaction 2: Clean glass-jar windproof candle lantern in rain + strong breeze
        _write_json_lf(
            root_a / "world" / "v04_neighborhood_state.json",
            {"environment": {"weather": "rain", "airflow": "strong", "season": "autumn", "season_explicit": True}},
        )
        microzone.adjust_microzone_comfort(root_a, {"window_state": "open"}, actor_side="subject", now_iso=base_iso)
        self._matter_intro(root_a, "a_glass_jar", "洗净透明果酱罐", "vessel", "open_yard", now_iso=base_iso, capacity_slots=2, cleanliness="clean")
        self._matter_intro(root_a, "a_jar_candle", "罐中短蜡烛", "everyday", "a_glass_jar", now_iso=base_iso, thermal="hot")
        self._matter_intro(root_a, "a_bare_candle", "院中裸蜡烛", "everyday", "open_yard", now_iso=base_iso, thermal="hot")
        self.assertEqual(self._matter_obj(root_a, "a_jar_candle", now_iso=_plus_min(base_iso, 40))["thermal"], "hot")
        self.assertEqual(self._matter_obj(root_a, "a_jar_candle", now_iso=_plus_min(base_iso, 40))["moisture"], "dry")
        self.assertEqual(self._matter_obj(root_a, "a_bare_candle", now_iso=_plus_min(base_iso, 40))["thermal"], "room")
        self.assertEqual(self._matter_obj(root_a, "a_bare_candle", now_iso=_plus_min(base_iso, 40))["moisture"], "wet")

        # Reaction 3: Hot/cold same-container clash (>=15m) smudging bare receipt, envelope shields ticket, air-dry recovers
        self._matter_intro(root_a, "a_canvas_bag", "帆布挎包", "everyday", "home_staging_corner", now_iso=base_iso, capacity_slots=6)
        self._matter_intro(root_a, "a_hot_yam", "刚出炉烤红薯", "prepared_food", "a_canvas_bag", now_iso=base_iso, thermal="hot", portions=1)
        self._matter_intro(root_a, "a_cold_soda", "冰镇青柠汽水", "drink", "a_canvas_bag", now_iso=base_iso, thermal="cold", portions=1)
        self._matter_intro(root_a, "a_bare_receipt", "杂货小票", "paper", "a_canvas_bag", now_iso=base_iso, paper_like=True, inscribed_text_cn="烤红薯与青柠汽水")
        self._matter_intro(root_a, "a_sleeve", "厚纸信封", "everyday", "home_staging_corner", now_iso=base_iso, capacity_slots=1)
        self._matter_intro(root_a, "a_ticket", "信封渡船票", "paper", "a_sleeve", now_iso=base_iso, paper_like=True, inscribed_text_cn="海港渡轮往返票")
        self._matter_act(
            root_a,
            {
                "intent_cn": "把装票信封收进帆布包",
                "steps": [{"op": "PACK_FOR_OUTING", "carrier_id": "a_canvas_bag", "item_ids": ["a_sleeve"], "auto_create_carrier": False}],
            },
            now_iso=base_iso,
        )
        self.assertEqual(self._matter_obj(root_a, "a_bare_receipt", now_iso=_plus_min(base_iso, 15))["note_legibility"], "smudged")
        self.assertEqual(self._matter_obj(root_a, "a_ticket", now_iso=_plus_min(base_iso, 15))["note_legibility"], "clear")

        # Reaction 4: Window breeze page flip (>=5m, +3..+8 pages, understood=False) vs sea-glass paperweight stack
        self._matter_intro(root_a, "a_book_free", "窗边摊开的诗集", "paper", "window_side", now_iso=base_iso, paper_like=True, open_state="open", capacity_slots=1)
        self._matter_act(
            root_a,
            {"intent_cn": "记下当前页码", "steps": [{"op": "NOTE_ASSOCIATION", "target_id": "a_book_free", "text": "海堤诗行", "bookmark_page": 28}]},
            now_iso=base_iso,
        )
        self._matter_intro(root_a, "a_book_weighted", "海玻璃压着的图录", "paper", "window_sill", now_iso=base_iso, paper_like=True, open_state="open")
        self._matter_intro(root_a, "a_sea_glass", "浅青磨砂海玻璃", "keepsake", "window_sill", now_iso=base_iso)
        self._matter_act(
            root_a,
            {
                "intent_cn": "用海玻璃压住摊开图录",
                "steps": [
                    {"op": "NOTE_ASSOCIATION", "target_id": "a_book_weighted", "text": "压好防风", "bookmark_page": 40},
                    {"op": "ARRANGE_OBJECTS", "zone_or_carrier_id": "window_sill", "member_ids": ["a_book_weighted", "a_sea_glass"], "pattern": "stack"},
                ],
            },
            now_iso=base_iso,
        )
        flip_mark = self._matter_obj(root_a, "a_book_free", now_iso=_plus_min(base_iso, 5))["reading_mark"]
        self.assertGreaterEqual(flip_mark["page"] - 28, 3)
        self.assertLessEqual(flip_mark["page"] - 28, 8)
        self.assertIs(flip_mark["understood"], False)
        self.assertEqual(self._matter_obj(root_a, "a_book_weighted", now_iso=_plus_min(base_iso, 10))["reading_mark"]["bookmark_page"], 40)

        # Reaction 5: Hot clean mug mini-iron (>=10m -> neat), soiled mug -> soiled, damp paper -> heat_smudged
        self._matter_intro(root_a, "a_mug_clean", "干净滚烫陶杯", "vessel", "iron_table", now_iso=base_iso, thermal="hot", cleanliness="clean", capacity_slots=1)
        self._matter_intro(root_a, "a_card_fold", "折痕明信片", "paper", "iron_table", now_iso=base_iso, paper_like=True, posture_tag="folded", moisture="dry", inscribed_text_cn="夜班海港灯塔")
        self._matter_intro(root_a, "a_mug_soiled", "杯底微脏热杯", "vessel", "tea_table", now_iso=base_iso, thermal="hot", cleanliness="soiled", capacity_slots=1)
        self._matter_intro(root_a, "a_card_stain", "白卡底纸", "paper", "tea_table", now_iso=base_iso, paper_like=True, posture_tag="folded", moisture="dry")
        self._matter_intro(root_a, "a_mug_wet", "干净热杯二号", "vessel", "iron_table", now_iso=base_iso, thermal="hot", cleanliness="clean", capacity_slots=1)
        self._matter_intro(root_a, "a_card_damp", "未干透钢笔纸", "paper", "iron_table", now_iso=base_iso, paper_like=True, posture_tag="folded", moisture="damp", inscribed_text_cn="未干墨迹")
        self._matter_act(
            root_a,
            {
                "intent_cn": "热杯压平明信片",
                "steps": [
                    {"op": "ARRANGE_OBJECTS", "zone_or_carrier_id": "iron_table", "member_ids": ["a_card_fold", "a_mug_clean"], "pattern": "stack"},
                    {"op": "ARRANGE_OBJECTS", "zone_or_carrier_id": "tea_table", "member_ids": ["a_card_stain", "a_mug_soiled"], "pattern": "stack"},
                    {"op": "ARRANGE_OBJECTS", "zone_or_carrier_id": "iron_table", "member_ids": ["a_card_damp", "a_mug_wet"], "pattern": "stack"},
                ],
            },
            now_iso=base_iso,
        )
        # Reaction 6: Crumpled flyer shoe dehumidifier (>=90m moisture conservation)
        self._matter_intro(root_a, "a_wet_shoe", "淋湿的帆布鞋", "everyday", "home_entrance", now_iso=base_iso, capacity_slots=2, moisture="wet")
        self._matter_intro(root_a, "a_flyer_ball", "揉成团的旧传单", "paper", "a_wet_shoe", now_iso=base_iso, paper_like=True, posture_tag="folded", moisture="dry")
        self._matter_intro(root_a, "a_wet_shoe_ctrl", "空置湿帆布鞋", "everyday", "home_entrance", now_iso=base_iso, capacity_slots=2, moisture="wet")

        # Settle at +15m (checks reactions 2, 3, 4, 5)
        matter_engine.settle_matter_physics(root_a, now_iso=_plus_min(base_iso, 15))
        self.assertEqual(self._matter_obj(root_a, "a_card_fold", now_iso=_plus_min(base_iso, 15))["posture_tag"], "neat")
        self.assertEqual(self._matter_obj(root_a, "a_card_stain", now_iso=_plus_min(base_iso, 15))["cleanliness"], "soiled")
        self.assertTrue(self._matter_obj(root_a, "a_card_damp", now_iso=_plus_min(base_iso, 15)).get("heat_smudged"))
        self.assertEqual(self._matter_obj(root_a, "a_card_damp", now_iso=_plus_min(base_iso, 15))["note_legibility"], "smudged")
        self.assertEqual(self._matter_obj(root_a, "a_bare_receipt", now_iso=_plus_min(base_iso, 15))["note_legibility"], "smudged")

        # Settle at +95m (Reaction 6 conservation: wet_shoe dry, flyer_ball wet, empty control still wet)
        self.assertEqual(self._matter_obj(root_a, "a_wet_shoe", now_iso=_plus_min(base_iso, 95))["moisture"], "dry")
        self.assertEqual(self._matter_obj(root_a, "a_flyer_ball", now_iso=_plus_min(base_iso, 95))["moisture"], "wet")
        self.assertEqual(self._matter_obj(root_a, "a_wet_shoe_ctrl", now_iso=_plus_min(base_iso, 95))["moisture"], "wet")
        matter_engine.settle_matter_physics(root_a, now_iso=_plus_min(base_iso, 95))

        # Air-dry recovery at +145m (bare receipt clears; heat-smudged stays smudged)
        matter_engine.settle_matter_physics(root_a, now_iso=_plus_min(base_iso, 145))
        self.assertEqual(self._matter_obj(root_a, "a_bare_receipt", now_iso=_plus_min(base_iso, 145))["note_legibility"], "clear")
        self.assertEqual(self._matter_obj(root_a, "a_card_damp", now_iso=_plus_min(base_iso, 145))["note_legibility"], "smudged")

        # Restore clear neighborhood env for later coastal clear-night lunar checks
        _write_json_lf(
            root_a / "world" / "v04_neighborhood_state.json",
            {"environment": {"weather": "clear", "airflow": "gentle", "season": "autumn", "season_explicit": True}},
        )

    # -- tests -----------------------------------------------------------

    def test_01_sealed_files_and_frozen_global_invariants(self) -> None:
        for rel_path, expected_sha in SEALED_SHA256.items():
            fp = REPO_ROOT / rel_path
            self.assertTrue(fp.is_file(), f"Missing sealed file: {rel_path}")
            actual = hashlib.sha256(fp.read_bytes()).hexdigest()
            self.assertEqual(actual, expected_sha, f"Sealed SHA-256 drift on {rel_path}")

        self.assertEqual(len(phone_tool.LIFE_UPDATE_SURFACES), 37)
        self.assertEqual(len(soak_runner.GET_ROUTES), 24)
        self.assertEqual(len(routine.SUBJECT_ONLY_ACTIONS), 16)
        self.assertEqual(ctx_bridge.MAX_LIVED_CONTEXT_CHARS, 2800)

    def test_02_ninety_day_three_persona_divergence_zero_llm(self) -> None:
        root_a = self.tmp / "persona_a_coastal_night_owl"
        root_b = self.tmp / "persona_b_mountain_early_bird"
        root_c_old = self.tmp / "persona_c_urban_old"
        root_c_new = self.tmp / "persona_c_relocated_new"
        preview_only_dst = self.tmp / "persona_c_preview_only"
        for r in (root_a, root_b, root_c_old, root_c_new):
            r.mkdir(parents=True, exist_ok=True)

        # Synthesize distinct procedural bylaws for coastal vs mountain
        bylaws_a = wg_procedural.synthesize_local_bylaws("coastal_night_owl_90d")
        bylaws_a["supply_lifeline"] = "island_ferry_0900"
        bylaws_b = wg_procedural.synthesize_local_bylaws("mountain_botany_90d")
        bylaws_b["town_biorhythm"] = "early_mist_market_0530"

        # ================================================================
        # PHASE 1: DAY 1 (2026-09-01) — Distinct rhythms, unsettled groves
        # ================================================================
        self._set_world_state(root_a, theme="coastal_town", town_name_cn="雾岬灯塔港", days_lived=1, weather="clear", season="autumn", bylaws=bylaws_a)
        self._set_world_state(root_b, theme="mountain_town", town_name_cn="青岭茶坡镇", days_lived=1, weather="clear", season="autumn", bylaws=bylaws_b)
        self._set_world_state(root_c_old, theme="urban", town_name_cn="河岸旧巷城", days_lived=1, weather="clear", season="autumn")

        for r in (root_a, root_b, root_c_old):
            boot = nyairo_day.bootstrap_living_foundation_state(r, now_iso=_iso(DAY_1, "08:00"))
            self.assertTrue(boot["ok"])
            self._assert_zero_llm(boot, f"bootstrap:{r.name}")

        # Persona A: night-owl rhythm (wake 11:30, sleep 02:30, night studio shift 21:00-23:45)
        routine.apply_daily_living_action(
            root_a,
            {"action": "update_sleep_rhythm", "wake_hm": "11:30", "sleep_hm": "02:30", "weekend_wake_hm": "13:00"},
            actor_side="subject",
            now_iso=_iso(DAY_1, "11:35"),
        )
        routine.apply_daily_living_action(
            root_a,
            {
                "action": "update_schedule",
                "weekday": 2,  # Tue (2026-09-01) & Wed/Sun coverage below
                "blocks": [{
                    "title_cn": "海玻璃灯具夜班手作",
                    "location_cn": "海堤工坊",
                    "kind": "shift",
                    "primitive": "focused_home",
                    "away_from_home": False,
                    "start_hm": "21:00",
                    "end_hm": "23:45",
                }],
            },
            actor_side="subject",
            now_iso=_iso(DAY_1, "11:40"),
        )

        # Persona B: early-bird rhythm (wake 05:45, sleep 21:45, morning botany/tea block 07:00-09:30)
        routine.apply_daily_living_action(
            root_b,
            {"action": "update_sleep_rhythm", "wake_hm": "05:45", "sleep_hm": "21:45", "weekend_wake_hm": "06:30"},
            actor_side="subject",
            now_iso=_iso(DAY_1, "06:00"),
        )
        routine.apply_daily_living_action(
            root_b,
            {
                "action": "update_schedule",
                "weekday": 2,
                "blocks": [{
                    "title_cn": "山坡草本标本与晨茶整理",
                    "location_cn": "木廊书桌",
                    "kind": "study",
                    "primitive": "focused_home",
                    "away_from_home": False,
                    "start_hm": "07:00",
                    "end_hm": "09:30",
                }],
            },
            actor_side="subject",
            now_iso=_iso(DAY_1, "06:05"),
        )

        # Persona C: urban freelancer rhythm (wake 09:00, sleep 00:30, afternoon freelance block 14:00-17:30)
        routine.apply_daily_living_action(
            root_c_old,
            {"action": "update_sleep_rhythm", "wake_hm": "09:00", "sleep_hm": "00:30", "weekend_wake_hm": "10:00"},
            actor_side="subject",
            now_iso=_iso(DAY_1, "09:10"),
        )
        routine.apply_daily_living_action(
            root_c_old,
            {
                "action": "update_schedule",
                "weekday": 2,
                "blocks": [{
                    "title_cn": "自由编排与插画外稿",
                    "location_cn": "窗边工作角",
                    "kind": "shift",
                    "primitive": "focused_home",
                    "away_from_home": False,
                    "start_hm": "14:00",
                    "end_hm": "17:30",
                }],
            },
            actor_side="subject",
            now_iso=_iso(DAY_1, "09:15"),
        )

        # Day 1 blank_grove initial visits (1 visit each -> all unsettled at days_lived == 1)
        lt_engine.visit_third_space(root_a, spot_id="blank_grove", carried_kind="food", now_iso=_iso(DAY_1, "17:00"))
        lt_engine.visit_third_space(root_b, spot_id="blank_grove", carried_kind="hot_tea", now_iso=_iso(DAY_1, "09:45"))
        lt_engine.visit_third_space(root_c_old, spot_id="blank_grove", carried_kind="empty", now_iso=_iso(DAY_1, "18:00"))

        # Day 1 clock ticks (llm_calls == 0)
        for r in (root_a, root_b, root_c_old):
            tk1 = nyairo_day.run_v03_background_clock_tick(r, now_iso=_iso(DAY_1, "12:00"))
            self.assertTrue(tk1["ok"])
            self._assert_zero_llm(tk1, f"day1_tick:{r.name}")

        # Day 1 assertions: all 3 blank_groves still unsettled; rhythms already diverge at 08:00 vs 22:00
        d1_a_08 = routine.read_daily_living_projection(root_a, now_iso=_iso(DAY_1, "08:00"))
        d1_b_08 = routine.read_daily_living_projection(root_b, now_iso=_iso(DAY_1, "08:00"))
        d1_c_08 = routine.read_daily_living_projection(root_c_old, now_iso=_iso(DAY_1, "08:00"))
        d1_a_22 = routine.read_daily_living_projection(root_a, now_iso=_iso(DAY_1, "22:00"))
        d1_b_22 = routine.read_daily_living_projection(root_b, now_iso=_iso(DAY_1, "22:00"))
        self.assertTrue(d1_a_08["current_activity"]["quiet_sleep"])
        self.assertFalse(d1_b_08["current_activity"]["quiet_sleep"])
        self.assertEqual(d1_b_08["current_activity"]["title_cn"], "山坡草本标本与晨茶整理")
        self.assertTrue(d1_c_08["current_activity"]["quiet_sleep"])
        self.assertFalse(d1_a_22["current_activity"]["quiet_sleep"])
        self.assertEqual(d1_a_22["current_activity"]["title_cn"], "海玻璃灯具夜班手作")
        self.assertTrue(d1_b_22["current_activity"]["quiet_sleep"])

        day1_groves = {
            "A": lt_engine.read_living_town_snapshot(root_a, now_iso=_iso(DAY_1, "18:30"))["ground_strata"]["grove_outcome_id"],
            "B": lt_engine.read_living_town_snapshot(root_b, now_iso=_iso(DAY_1, "18:30"))["ground_strata"]["grove_outcome_id"],
            "C": lt_engine.read_living_town_snapshot(root_c_old, now_iso=_iso(DAY_1, "18:30"))["ground_strata"]["grove_outcome_id"],
        }
        self.assertEqual(day1_groves, {"A": "unsettled", "B": "unsettled", "C": "unsettled"})

        # ================================================================
        # PHASE 2: DAY 1 -> DAY 30 (2026-09-30) — First major divergence
        # ================================================================
        # Advance days_lived -> 30 and record >= 5 distinct blank_grove visits per persona
        self._set_world_state(root_a, theme="coastal_town", town_name_cn="雾岬灯塔港", days_lived=30, weather="clear", season="autumn", bylaws=bylaws_a)
        self._set_world_state(root_b, theme="mountain_town", town_name_cn="青岭茶坡镇", days_lived=30, weather="clear", season="autumn", bylaws=bylaws_b)
        self._set_world_state(root_c_old, theme="urban", town_name_cn="河岸旧巷城", days_lived=30, weather="clear", season="autumn")

        for idx, kind in enumerate(("food", "ingredient", "food", "ingredient")):
            lt_engine.visit_third_space(root_a, spot_id="blank_grove", carried_kind=kind, now_iso=f"2026-09-{10 + idx:02d}T16:30:00+08:00")
        for idx, kind in enumerate(("tea", "warm_tea", "book", "stationery")):
            lt_engine.visit_third_space(root_b, spot_id="blank_grove", carried_kind=kind, now_iso=f"2026-09-{10 + idx:02d}T07:30:00+08:00")
        for idx in range(4):
            lt_engine.visit_third_space(root_c_old, spot_id="blank_grove", carried_kind="empty", now_iso=f"2026-09-{10 + idx:02d}T18:10:00+08:00")

        # Verify 3-way blank_grove divergence on Day 30
        gs_a_d30 = lt_engine.read_living_town_snapshot(root_a, now_iso="2026-09-26T10:00:00+08:00")["ground_strata"]  # Sat morning
        gs_b_d30 = lt_engine.read_living_town_snapshot(root_b, now_iso=_iso(DAY_30, "10:00"))["ground_strata"]
        gs_c_d30 = lt_engine.read_living_town_snapshot(root_c_old, now_iso=_iso(DAY_30, "14:00"))["ground_strata"]
        self.assertEqual(gs_a_d30["grove_outcome_id"], "picnic_stone_table")
        self.assertTrue(gs_a_d30["saturday_market_active"])
        self.assertEqual(gs_b_d30["grove_outcome_id"], "reading_pavilion")
        self.assertTrue(gs_b_d30["rain_sheltered_reading"])
        self.assertEqual(gs_c_d30["grove_outcome_id"], "sunny_cat_steps")
        self.assertTrue(gs_c_d30["sunlit_cat_steps_active"])
        self.assertEqual(
            {gs_a_d30["grove_outcome_id"], gs_b_d30["grove_outcome_id"], gs_c_d30["grove_outcome_id"]},
            {"picnic_stone_table", "reading_pavilion", "sunny_cat_steps"},
        )

        # --- Persona A (Day 30): Ch.111 six Zelda reactions, Ch.112 24-char callsign + decay,
        #     Ch.127 partner carry bag + co-walking, Ch.96 autumn archive volume ---
        self._run_persona_a_six_zelda_reactions(root_a, _iso(DAY_30, "13:00"))

        c_mint, b_mint = craft_view.handle_v05_home_craft_action(
            root_a,
            {"action": "mint_shortwave_callsign", "operation_key": "op_a_sw_mint_d30"},
            has_subject_capability=False,
            now_iso=_iso(DAY_30, "21:30"),
        )
        self.assertEqual(c_mint, 200)
        callsign_a = b_mint["action_receipt"]["callsign"]
        self.assertEqual(len(callsign_a), 24)
        self.assertRegex(callsign_a, CALLSIGN_24_PATTERN)
        self.assertEqual(b_mint["action_receipt"]["free_text_bits"], 0)
        # Tampered 1-char CRC rejection
        alpha = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"
        tampered_cs = callsign_a[:4] + alpha[(alpha.index(callsign_a[4]) + 1) % len(alpha)] + callsign_a[5:]
        c_bad_cs, b_bad_cs = craft_view.handle_v05_home_craft_action(
            root_a, {"action": "tune_shortwave_callsign", "callsign": tampered_cs}, has_subject_capability=True, now_iso=_iso(DAY_30, "21:31")
        )
        self.assertEqual(c_bad_cs, 400)
        self.assertEqual(b_bad_cs["reason_code"], "INVALID_CALLSIGN_CRC")

        c_tune, b_tune = craft_view.handle_v05_home_craft_action(
            root_a,
            {"action": "tune_shortwave_callsign", "callsign": callsign_a, "operation_key": "op_a_sw_tune_d30"},
            has_subject_capability=True,
            now_iso="2026-09-30T22:00:00+08:00",
        )
        self.assertEqual(c_tune, 200)
        self.assertEqual(b_tune["shortwave_station"]["signal_strength"], 1.0)
        # Zero-write 24h & 48h decay check
        snap_a_before_sw = _snapshot_tree(root_a)
        sw_24h = craft_engine.read_home_craft_snapshot(root_a, now_iso="2026-10-01T22:00:00+08:00")["shortwave_station"]
        sw_48h = craft_engine.read_home_craft_snapshot(root_a, now_iso="2026-10-02T22:00:00+08:00")["shortwave_station"]
        self.assertAlmostEqual(sw_24h["signal_strength"], 0.5, places=3)
        self.assertEqual(sw_48h["signal_strength"], 0.0)
        self.assertTrue(sw_48h["decayed_to_white_noise"])
        self.assertEqual(_snapshot_tree(root_a), snap_a_before_sw)

        # Persona A Ch.127: partner carry bag (<=80B, zero absence debt), bump, co-walking, errand relay
        lt_engine.set_subject_town_state(root_a, ta_location_id="slope_corner", now_iso=_iso(DAY_30, "18:00"))
        pick_a1 = lt_engine.pick_up_on_way_home(
            root_a, spot_id="bakery_corner", item_label_cn="海盐烤红薯", quantity=2, operation_key="op_a_pick1", now_iso=_iso(DAY_30, "18:05")
        )
        self.assertTrue(pick_a1["ok"])
        self.assertTrue(pick_a1["street_corner_bump"]["bumped"])
        self.assertLessEqual(pick_a1["partner_presence"]["compact_partner_bytes"], 80)
        self.assertTrue(pick_a1["partner_presence"]["zero_absence_debt"])
        deliv_a1 = lt_engine.deliver_carried_item(
            root_a, target_zone="table", item_label_cn="海盐烤红薯", operation_key="op_a_deliv1", now_iso=_iso(DAY_30, "18:15")
        )
        self.assertFalse(deliv_a1["forced_popup"])
        self.assertIn("海盐烤红薯", deliv_a1["aroma_warmth_note_cn"])
        # Non-veg item rejected cleanly
        with self.assertRaises(lt_engine.V05LivingTownError) as err_nonveg_a:
            lt_engine.pick_up_on_way_home(
                root_a, spot_id="bakery_corner", item_label_cn=f"烤{FORBIDDEN_MEAT_SEAFOOD[3]}串", quantity=1, now_iso=_iso(DAY_30, "18:16")
            )
        self.assertEqual(err_nonveg_a.exception.reason_code, "NON_VEGETARIAN_ITEM")

        lt_engine.pick_up_on_way_home(
            root_a, spot_id="bakery_corner", item_label_cn="热燕麦奶", quantity=1, operation_key="op_a_pick2", now_iso=_iso(DAY_30, "18:20")
        )
        walk_a = lt_engine.invite_walk_together(root_a, target_spot_id="river_pier", now_iso=_iso(DAY_30, "18:25"))
        self.assertTrue(walk_a["dual_walk"])
        self.assertEqual(walk_a["guest_mode"], "dual_walk")
        self.assertEqual(walk_a["partner_presence"]["presence_state"], "co_walking")
        lt_engine.claim_or_relay_town_errand(root_a, op="claim", errand_id="err_a_pier_lantern", note_cn="捎一袋海盐苏打饼", actor_side="partner", now_iso=_iso(DAY_30, "18:26"))
        lt_engine.claim_or_relay_town_errand(root_a, op="relay_to_subject", errand_id="err_a_pier_lantern", note_cn="路过渡口一起交过去", actor_side="partner", now_iso=_iso(DAY_30, "18:27"))
        done_err_a = lt_engine.claim_or_relay_town_errand(root_a, op="complete", errand_id="err_a_pier_lantern", actor_side="subject", now_iso=_iso(DAY_30, "18:30"))
        self.assertEqual(done_err_a["completed_by"], "together")
        self.assertEqual(done_err_a["coin_reward"], 0)

        # Persona A Ch.96: seal autumn seasonal archive volume on Day 30
        rh_a0, _ = lc_view.read_room_habits_state(root_a)
        rh_a1, vol_a1, ch_a1 = lc_view.apply_archive_seasonal_volume(
            rh_a0,
            season_label="2026-autumn",
            title_cn="2026 秋 · 海堤夜灯与海玻璃",
            item_refs=["sketch:seaglass_01", "note:pier_foghorn_02"],
            author_side="subject",
            now_iso=_iso(DAY_30, "22:30"),
        )
        self.assertTrue(ch_a1)
        self.assertEqual(vol_a1["shelf_slot"], "top_shelf")
        self.assertTrue(vol_a1["sealed"])
        self.assertEqual(vol_a1["daily_token_cost"], 0)
        lc_view.write_room_habits_state(root_a, rh_a1)

        # --- Persona B (Day 1 -> Day 30): WorldDirector offline_zero 14d rolling calm gate + weather veto,
        #     Ch.128 <128B notebook + Ch.123 walk/weather shifts, Ch.129 booklet royalty + courtesies ---
        quiet_flags_b: list[bool] = []
        fallbacks_b: list[str] = []
        base_b_dt = _dt("2026-09-17", "07:30")
        for offset in range(14):  # 2026-09-17 .. 2026-09-30 (Day 30)
            iso_b = (base_b_dt + timedelta(days=offset)).isoformat(timespec="seconds")
            w_b = "rain" if offset % 3 == 0 else "clear"
            plan_b = wd_engine.plan_daily_world_sheet_zero_llm(root_b, now_iso=iso_b, weather=w_b)
            self._assert_zero_llm(plan_b, f"wd_b_day{offset}")
            self.assertEqual(plan_b["smoke_knob"], "offline_zero")
            self.assertLessEqual(plan_b["daily_budget"]["daily_events_planned"], wd_engine.MAX_DAILY_EVENTS)
            is_q = bool(plan_b["calm_gate"]["is_quiet_day"])
            quiet_flags_b.append(is_q)
            if is_q:
                self.assertEqual(plan_b["daily_sheet"]["planned_errands"], [])
            if w_b == "rain":
                self.assertTrue(plan_b["weather_veto"]["active"])
                for er in plan_b["daily_sheet"]["planned_errands"]:
                    self.assertTrue(er["indoor"])
            fb_cn = plan_b["daily_sheet"]["local_3part_fallback_cn"]
            self.assertTrue(fb_cn)
            fallbacks_b.append(fb_cn)

        for start in range(0, 14 - 6):
            self.assertGreaterEqual(sum(1 for q in quiet_flags_b[start : start + 7] if q), wd_engine.MIN_QUIET_DAYS_PER_7D)
        self.assertEqual(len(set(fallbacks_b)), len(fallbacks_b))

        # Verify 1ms sieve + offline_zero piggyback <chalk> stripping
        sv_ok = wd_engine.sieve_chalk_text("早雾重，热海带豆腐汤 220", locked_price_jpy=220, weather="rain", fallback_cn="今日海带豆腐汤 · 220")
        self.assertTrue(sv_ok["accepted"])
        self.assertTrue(sv_ok["rain_smudged"])
        sv_meat = wd_engine.sieve_chalk_text(f"今日{FORBIDDEN_MEAT_SEAFOOD[0]}盖饭 220", locked_price_jpy=220, fallback_cn="今日海带豆腐汤 · 220")
        self.assertFalse(sv_meat["accepted"])
        self.assertIn("FORBIDDEN_MEAT_OR_SEAFOOD", sv_meat["reasons"])
        pb_off = llm_planner.parse_and_sieve_piggyback_chalk(
            {"thought_cn": "山坡慢饮热茶 <chalk>今日海带豆腐汤 · 220</chalk>"},
            smoke_knob="offline_zero",
            fallback_cn="晨采鲜笋烤饭团 · 260",
            weather="clear",
        )
        self.assertEqual(pb_off["source"], "deterministic_offline_zero")
        self.assertNotIn("<chalk>", pb_off["cleaned_output"]["thought_cn"])

        # Persona B Ch.128 <128B thin regular notebook + monotonic familiarity + open thread + veg taste
        lt_engine.set_regular_open_thread(root_b, regular_id="auntie_lin", open_thread="borrowed_umbrella_unreturned", operation_key="op_b_th1", now_iso=_iso(DAY_30, "08:00"))
        raw_lt_b = json.loads((root_b / "world" / "v05_living_town.json").read_text(encoding="utf-8"))
        raw_lt_b["regulars"]["uncle_zhou"]["familiarity_tier"] = "stranger"
        _write_json_lf(root_b / "world" / "v05_living_town.json", raw_lt_b)

        obs_b1 = lt_engine.observe_regular_taste_note(root_b, regular_id="auntie_lin", taste_note_cn="不加糖热焙茶", now_iso=_iso(DAY_30, "08:05"))
        self.assertFalse(obs_b1["learned"])
        obs_b2 = lt_engine.observe_regular_taste_note(root_b, regular_id="auntie_lin", taste_note_cn="不加糖热焙茶", now_iso=_iso(DAY_30, "08:06"))
        self.assertTrue(obs_b2["learned"])
        self.assertEqual(obs_b2["known_taste_notes"], ["不加糖热焙茶"])
        for k in range(3):
            lt_engine.observe_regular_taste_note(root_b, regular_id="uncle_zhou", taste_note_cn="偏爱植物图谱", now_iso=f"{DAY_30}T08:1{k}:00+08:00")
        snap_b_nod = lt_engine.read_living_town_snapshot(root_b, now_iso=_iso(DAY_30, "08:20"))
        self.assertEqual(next(r for r in snap_b_nod["regulars"] if r["regular_id"] == "uncle_zhou")["familiarity_tier"], "nodding")
        fav_b1 = lt_engine.log_neighbor_favor(root_b, regular_id="uncle_zhou", favor_kind="share_spare_book", now_iso=_iso(DAY_30, "08:25"))
        self.assertEqual(fav_b1["familiarity_tier"], "regular")
        self.assertEqual(fav_b1["coin_reward"], 0)
        lt_engine.log_neighbor_favor(root_b, regular_id="uncle_zhou", favor_kind="watch_stall", now_iso=_iso(DAY_30, "08:30"))
        fav_b3 = lt_engine.log_neighbor_favor(root_b, regular_id="uncle_zhou", favor_kind="bring_ginger_tea", now_iso=_iso(DAY_30, "08:35"))
        self.assertEqual(fav_b3["familiarity_tier"], "close_regular")
        ret_umb_b = lt_engine.log_neighbor_favor(root_b, regular_id="auntie_lin", favor_kind="return_umbrella", note_cn="擦干归还折伞", now_iso=_iso(DAY_30, "08:40"))
        self.assertTrue(ret_umb_b["open_thread_cleared"])
        self.assertEqual(ret_umb_b["coin_reward"], 0)

        snap_b_nb = lt_engine.read_living_town_snapshot(root_b, now_iso=_iso(DAY_30, "09:00"))
        for reg in snap_b_nb["regulars"]:
            nb = reg["thin_notebook"]
            self.assertLessEqual(nb["compact_notebook_bytes"], 128)
            for banned_score in ("affection", "affection_score", "trust_score", "intimacy_score", "favorability_score"):
                self.assertNotIn(banned_score, nb)

        # Persona B Ch.123: Old Zhou 14:10-14:25 walk, +-12m weather-shifted openings, non-guaranteed porch rescue
        z_out = lt_engine.read_living_town_snapshot(root_b, now_iso=_iso(DAY_30, "14:11"))["regular_movements"]["by_regular"]["uncle_zhou"]
        z_apoth = lt_engine.read_living_town_snapshot(root_b, now_iso=_iso(DAY_30, "14:16"))["regular_movements"]["by_regular"]["uncle_zhou"]
        self.assertEqual(z_out["phase"], "en_route_out")
        self.assertTrue(z_out["encounterable_on_slope"])
        self.assertEqual(z_apoth["phase"], "at_apothecary")
        self.assertTrue(z_apoth["counter_empty"])
        lt_engine.advance_town_pulse(root_b, elapsed_hours=0.5, now_iso=_iso(DAY_30, "14:26"))
        z_ret = lt_engine.read_living_town_snapshot(root_b, now_iso=_iso(DAY_30, "14:26"))["regular_movements"]["by_regular"]["uncle_zhou"]
        self.assertEqual(z_ret["phase"], "returned_to_shop")
        self.assertTrue(z_ret["lozenge_tin_on_counter"])

        shifts_b = {
            lt_engine._compute_weather_shifted_opening("old_bookshop", f"2026-09-{d:02d}", "clear", 600)["weather_shift_minutes"]
            for d in range(1, 12)
        }
        self.assertGreaterEqual(len(shifts_b), 3)
        self.assertNotIn(0, shifts_b)
        rain_shift_b = lt_engine._compute_weather_shifted_opening("old_bookshop", DAY_30, "heavy_rain", 600)
        self.assertGreater(rain_shift_b["weather_shift_minutes"], 0)
        self.assertLessEqual(rain_shift_b["weather_shift_minutes"], 12)

        ev_porch_no = lt_engine.evaluate_porch_cloth_rescue_zero_write(root_b, neighbor_is_home=False, weather="heavy_rain", days_since_last_rescue=20, now_iso=_iso(DAY_30, "18:00"))
        ev_porch_ok = lt_engine.evaluate_porch_cloth_rescue_zero_write(root_b, neighbor_is_home=True, weather="heavy_rain", days_since_last_rescue=14, now_iso=_iso(DAY_30, "18:00"))
        self.assertFalse(ev_porch_no["rescued"])
        self.assertTrue(ev_porch_ok["rescued"])

        # Persona B Ch.129: Booklet royalty (<3 rejected -> >=3 settled) + 4 non-coin courtesies (coin_reward == 0)
        c_roy_low, r_roy_low = eco_view.mutate_v03_ecology_view(
            root_b,
            {"action": "settle_booklet_royalty", "booklet_id": "bk_b_draft", "version_count": 2, "booklet_title_cn": "草本手记初稿"},
            actor_side="subject",
            now_iso=_iso(DAY_30, "11:00"),
        )
        self.assertEqual(c_roy_low, 409)
        self.assertEqual(r_roy_low["reason_code"], "BOOKLET_VERSIONS_INSUFFICIENT")

        c_roy_ok, r_roy_ok = eco_view.mutate_v03_ecology_view(
            root_b,
            {"action": "settle_booklet_royalty", "booklet_id": "bk_b_autumn_herb", "version_count": 4, "booklet_title_cn": "山坡秋草与焙茶志", "operation_key": "op_b_roy_1"},
            actor_side="subject",
            now_iso=_iso(DAY_30, "11:10"),
        )
        self.assertEqual(c_roy_ok, 200)
        roy_amt_b = r_roy_ok["receipt"]["amount_cents"]
        self.assertGreaterEqual(roy_amt_b, livelihood.ROYALTY_RANGE_CENTS[0])
        self.assertLessEqual(roy_amt_b, livelihood.ROYALTY_RANGE_CENTS[1])
        self.assertFalse(r_roy_ok["receipt"]["deadline_pressure"])
        self.assertEqual(r_roy_ok["receipt"]["missed_day_penalty"], 0)
        wallet_after_roy_b = r_roy_ok["data"]["economy"]["available_balance_cents"]
        self.assertEqual(wallet_after_roy_b, eco_bridge.DEFAULT_INITIAL_WALLET_CENTS + roy_amt_b)

        # Grant & redeem all 4 non-coin town courtesies -> coin_reward == 0 strictly, wallet unchanged!
        c_ct1, r_ct1 = eco_view.mutate_v03_ecology_view(
            root_b,
            {"action": "grant_or_redeem_town_courtesy", "op": "grant", "courtesy_kind": "under_counter_48h_book", "target_id": "ct_b_book"},
            actor_side="partner",
            now_iso=_iso(DAY_30, "12:00"),
        )
        self.assertEqual(c_ct1, 200)
        self.assertEqual(r_ct1["receipt"]["coin_reward"], 0)
        c_ct1_r, r_ct1_r = eco_view.mutate_v03_ecology_view(
            root_b,
            {"action": "grant_or_redeem_town_courtesy", "op": "redeem", "target_id": "ct_b_book"},
            actor_side="subject",
            now_iso="2026-10-01T09:00:00+08:00",
        )
        self.assertEqual(c_ct1_r, 200)
        self.assertEqual(r_ct1_r["receipt"]["coin_reward"], 0)

        for c_kind, c_tid in (
            ("rainy_ginger_soup_bonus", "ct_b_soup"),
            ("drip_coffee_sample_pack", "ct_b_drip"),
            ("free_lamp_umbrella_repair", "ct_b_repair"),
        ):
            cg, rg = eco_view.mutate_v03_ecology_view(
                root_b,
                {"action": "grant_or_redeem_town_courtesy", "op": "grant", "courtesy_kind": c_kind, "target_id": c_tid},
                actor_side="partner",
                now_iso=_iso(DAY_30, "12:10"),
            )
            self.assertEqual(cg, 200)
            self.assertEqual(rg["receipt"]["coin_reward"], 0)
            cr, rr = eco_view.mutate_v03_ecology_view(
                root_b,
                {"action": "grant_or_redeem_town_courtesy", "op": "redeem", "target_id": c_tid},
                actor_side="subject",
                now_iso="2026-10-01T13:00:00+08:00",
            )
            self.assertEqual(cr, 200)
            self.assertEqual(rr["receipt"]["coin_reward"], 0)
        _, eco_after_ct_b = eco_view.read_v03_ecology_view(root_b, has_subject_capability=True, now_iso="2026-10-01T14:00:00+08:00")
        self.assertEqual(eco_after_ct_b["data"]["economy"]["available_balance_cents"], wallet_after_roy_b)

        # --- Persona C (Day 30): Ch.96 reality send-off calm badge (zero guilt/countdown) + calm return ---
        so_c = extractor.run_post_turn_extraction(
            root_c_old,
            "这周要出差飞一趟外地赶稿，先去忙了。",
            turn_id="turn_c_d30",
            message_id="msg_c_d30",
            now_iso=_iso(DAY_30, "10:00"),
        )
        self._assert_zero_llm(so_c, "persona_c_sendoff")
        self.assertTrue(so_c["partner_reality_sendoff"]["active"])
        self.assertEqual(so_c["partner_reality_sendoff"]["cue_label_cn"], "安心去忙你的事")
        self.assertEqual(so_c["partner_reality_sendoff"]["guilt_score"], 0)
        self.assertTrue(so_c["partner_reality_sendoff"]["zero_guilt"])
        self.assertFalse(so_c["partner_reality_sendoff"]["countdown_active"])
        self.assertFalse(so_c["partner_reality_sendoff"]["nagging_enabled"])
        self.assertEqual(so_c["partner_reality_sendoff"]["absence_penalty"], 0)

        snap_c_before_get = _snapshot_tree(root_c_old)
        code_dl_c, env_dl_c = dl_view.read_v09_daily_living_view(root_c_old, now_iso=_iso(DAY_30, "15:00"))
        self.assertEqual(code_dl_c, 200)
        self._assert_zero_llm(env_dl_c, "persona_c_dl_view")
        self.assertEqual(_snapshot_tree(root_c_old), snap_c_before_get)
        self.assertEqual(env_dl_c["data"]["partner_reality_busy_cue"], "安心去忙你的事")

        ctx_c_sendoff = ctx_bridge.build_lived_turn_context(
            root_c_old, cfg=_bridge_cfg(root_c_old), incoming_text="我先出门去机场啦", now_iso=_iso(DAY_30, "15:05")
        )
        self.assertEqual(_snapshot_tree(root_c_old), snap_c_before_get)
        self.assertLessEqual(len(ctx_c_sendoff), ctx_bridge.MAX_LIVED_CONTEXT_CHARS)
        self.assertIn("安心去忙你的事", ctx_c_sendoff)

        # Calm return on Oct 3 clears send-off with zero guilt
        ret_c = extractor.run_post_turn_extraction(
            root_c_old,
            "终于忙完了，回来歇口气。",
            turn_id="turn_c_ret",
            message_id="msg_c_ret",
            now_iso="2026-10-03T19:00:00+08:00",
        )
        self._assert_zero_llm(ret_c, "persona_c_return")
        _, env_dl_c_ret = dl_view.read_v09_daily_living_view(root_c_old, now_iso="2026-10-03T19:05:00+08:00")
        self.assertFalse(env_dl_c_ret["data"]["partner_reality_sendoff"]["active"])
        self.assertEqual(env_dl_c_ret["data"]["partner_reality_busy_cue"], "")

        # ================================================================
        # PHASE 3: DAY 60 (2026-10-30) — Persona B consignment & Persona C Ch.106 relocation
        # ================================================================
        # Persona B consigns bookstore postcard on Day 60 (Friday) -> tests rainy Sat & clear Wed vs sunny Sun Day 90!
        c_con_b, r_con_b = eco_view.mutate_v03_ecology_view(
            root_b,
            {
                "action": "consign_or_collect_bookstore_card",
                "op": "consign",
                "card_id": "pc_b_mountain_fern",
                "title_cn": "青岭蕨草与秋茶手绘卡",
                "operation_key": "op_b_consign_d60",
            },
            actor_side="subject",
            now_iso=_iso(DAY_60, "15:00"),
        )
        self.assertEqual(c_con_b, 200)
        self.assertEqual(r_con_b["receipt"]["visibility"], "shared")
        self.assertEqual(r_con_b["receipt"]["amount_cents"], 0)

        # Persona B: collect on rainy Saturday (2026-11-14) -> honest 0 sales!
        c_rain_b, r_rain_b = eco_view.mutate_v03_ecology_view(
            root_b,
            {
                "action": "consign_or_collect_bookstore_card",
                "op": "collect",
                "card_id": "pc_b_mountain_fern",
                "weather": "rain",
                "operation_key": "op_b_col_rain",
            },
            actor_side="subject",
            now_iso="2026-11-14T15:30:00+08:00",
        )
        self.assertEqual(c_rain_b, 200)
        self.assertEqual(r_rain_b["receipt"]["sold_count"], 0)
        self.assertEqual(r_rain_b["receipt"]["amount_cents"], 0)

        # Persona B: collect on clear weekday (2026-11-18 Wed) -> honest 0 sales!
        c_wed_b, r_wed_b = eco_view.mutate_v03_ecology_view(
            root_b,
            {
                "action": "consign_or_collect_bookstore_card",
                "op": "collect",
                "card_id": "pc_b_mountain_fern",
                "weather": "clear",
                "operation_key": "op_b_col_wed",
            },
            actor_side="subject",
            now_iso="2026-11-18T15:30:00+08:00",
        )
        self.assertEqual(c_wed_b, 200)
        self.assertEqual(r_wed_b["receipt"]["sold_count"], 0)
        self.assertEqual(r_wed_b["receipt"]["amount_cents"], 0)

        # Seed Persona B's remaining Ch.125 free lived-echo fuel sources (red-cord umbrella >=10d, veg recipe, >=3x veg order, + private/meat traps)
        _write_json_lf(
            root_b / "world" / "v08_matter_space.json",
            {
                "objects": {
                    "obj_b_old_umbrella": {
                        "object_id": "obj_b_old_umbrella",
                        "label_cn": "系小红绳的青竹伞",
                        "red_cord": True,
                        "tags": ["umbrella", "red_cord"],
                        "tied_at": "2026-11-10T09:00:00+08:00",  # 19d old on Day 90 (>= 10d)
                    }
                }
            },
        )
        _write_json_lf(
            root_b / "phone" / "home_hearth.json",
            {
                "recipes": [
                    {"recipe_id": "rec_b_tofu", "title": "山泉嫩豆腐焙茶粥", "memo": "清香微温", "shared": True},
                    {"recipe_id": "rec_b_secret", "title": "私密草稿食谱", "memo": "不公开", "shared": False},
                    {"recipe_id": "rec_b_meat", "title": f"煎{FORBIDDEN_MEAT_SEAFOOD[7]}卷", "memo": "应被过滤", "shared": True},
                ]
            },
        )
        dl_b_path = root_b / "life" / "v09_daily_living_state.json"
        dl_b_doc = json.loads(dl_b_path.read_text(encoding="utf-8")) if dl_b_path.is_file() else {}
        dl_b_doc["free_orders"] = [
            {"order_id": "ob1", "dish_name_cn": "香菇焖笋豆腐饭"},
            {"order_id": "ob2", "dish_name_cn": "香菇焖笋豆腐饭"},
            {"order_id": "ob3", "dish_name_cn": "香菇焖笋豆腐饭"},
            {"order_id": "ob4", "dish_name_cn": f"红烧{FORBIDDEN_MEAT_SEAFOOD[9]}饭", "repeat_count": 4},
        ]
        _write_json_lf(dl_b_path, dl_b_doc)

        # --- Persona C (Day 60): Seed full old urban world & new target town, preview zero-write, then cross-world move ---
        _write_json_lf(
            root_c_old / "phone" / "character_pack_state.json",
            {"pack_id": "pack:urban-freelancer", "display_name": "河岸自由编排者", "api_key": "sk-SECRET-URBAN-STRIP-777"},
        )
        _write_json_lf(
            root_c_old / "phone" / "v02_recall_projection.json",
            {
                "schema": "nyairo.v02.recall_projection.v1",
                "memories": {
                    "mem_c_bench": {"summary": "秋末在河岸拐角长椅歇脚画草图"},
                    "mem_c_tea": {"summary": "傍晚冲了一杯玄米茶"},
                    "mem_c_dead": {"summary": "已删除绝不复活的旧记录"},
                },
                "tombstones": [{"memory_id": "mem_c_dead", "reason": "user_deleted", "tombstoned_at": _iso(DAY_60, "09:00")}],
            },
        )
        _write_json_lf(
            root_c_old / "phone" / "autonomy_rhythm.json",
            {
                "schema_version": 1,
                "active_locks": [{"lock_id": "lock_c_firm", "topic": "client_rush_night", "stance": "REFUSED_FIRM", "active": True}],
                "dietary_boundaries": {"avoid": ["cilantro"], "strict": True},
            },
        )
        _write_json_lf(
            root_c_old / "phone" / "longterm_gifts_lantern.json",
            {
                "schema": "phone.longterm.gifts_lantern.v1",
                "shared_gifts": [{"gift_id": "gift_c_knife", "title": "黄铜裁纸刀", "stage": "gifted", "finished_note": "刻着细密斜纹"}],
                "later_reflections": [],
            },
        )
        _write_json_lf(
            root_c_old / "phone" / "v03_encounters.json",
            {
                "schema_version": "life.v03.encounters.v1",
                "revision": 2,
                "encounters": [{"encounter_id": "work_c_zine", "title": "城巷手绘排版志", "seen_pages": [1, 2, 4]}],
                "shared_materials": [],
                "npc_errands_and_hearsay": [],
            },
        )
        self._matter_act(
            root_c_old,
            {
                "intent_cn": "整理搬家前的共享桌面物件与私密抽屉",
                "steps": [
                    {
                        "op": "INTRODUCE_ITEM",
                        "object_id": "c_work_lamp",
                        "label_cn": "折臂工作台灯",
                        "item_kind": "everyday",
                        "target_parent_id": "home_staging_corner",
                    },
                    {
                        "op": "INTRODUCE_ITEM",
                        "object_id": "c_private_draft",
                        "label_cn": "未公开私密草稿卡",
                        "item_kind": "paper",
                        "target_parent_id": "subject_private_drawer",
                        "paper_like": True,
                    },
                ],
            },
            now_iso=_iso(DAY_60, "09:15"),
        )
        _write_json_lf(
            root_c_old / "world" / "v04_neighborhood_state.json",
            {"schema": "world.v04.neighborhood_living.v1", "weather": {"kind": "clear", "season": "autumn"}, "old_bench_plank": {"years": 9}},
        )
        old_docs_c = make_valid_docs(seed=303030, theme="coastal_town")
        old_docs_c["world.json"]["world_id"] = "urban_river_lane_v1"
        old_docs_c["world.json"]["name"] = "旧城河岸巷"
        wg_schema.write_package(root_c_old / "world-package", old_docs_c)
        _write_json_lf(
            root_c_old / "world-package" / "manifest.json",
            {"package_schema": "nyairo.world-package.v1", "world_id": "urban_river_lane_v1", "name": "旧城河岸巷"},
        )

        # Prepare distinct new town destination for Persona C
        new_docs_c = make_valid_docs(seed=404040, theme="mountain_town")
        new_docs_c["world.json"]["world_id"] = "hillside_workshop_town_v2"
        new_docs_c["world.json"]["name"] = "山丘工坊镇"
        wg_schema.write_package(root_c_new / "world-package", new_docs_c)
        _write_json_lf(
            root_c_new / "world-package" / "manifest.json",
            {"package_schema": "nyairo.world-package.v1", "world_id": "hillside_workshop_town_v2", "name": "山丘工坊镇"},
        )
        _write_json_lf(
            root_c_new / "world" / "v04_neighborhood_state.json",
            {"schema": "world.v04.neighborhood_living.v1", "weather": {"kind": "clear", "season": "autumn"}, "cedar_courtyard": True},
        )

        # Export suitcase from old urban root
        c_exp, env_exp = rm_view.mutate_v02_runtime_migration_view(
            root_c_old, {"action": "export_suitcase", "profile_mode": "full_practice"}, actor_side="subject", now_iso=_iso(DAY_60, "10:00")
        )
        self.assertEqual(c_exp, 200, env_exp)
        suitcase_bundle = env_exp["data"]["suitcase_bundle"]

        # Ch.106 zero-write 3-line suitcase preview BEFORE import
        snap_before_preview = _snapshot_tree(root_c_new)
        c_prev, env_prev = rm_view.mutate_v02_runtime_migration_view(
            preview_only_dst, {"action": "preview_suitcase_manifest", "bundle": suitcase_bundle}, actor_side="partner", now_iso=_iso(DAY_60, "10:15")
        )
        self.assertEqual(c_prev, 200, env_prev)
        self.assertFalse(preview_only_dst.exists(), "Suitcase preview must be 100% zero-write")
        self.assertEqual(_snapshot_tree(root_c_new), snap_before_preview)
        prev_data = env_prev["data"]["suitcase_preview"]
        self._assert_zero_llm(prev_data, "suitcase_preview")
        self.assertEqual(len(prev_data["plain_preview_lines_cn"]), 3)
        self.assertFalse(prev_data["has_host_path_leak"])
        self.assertFalse(prev_data["has_secret_key_leak"])
        self.assertNotIn("sk-SECRET-URBAN-STRIP-777", prev_data["plain_preview_cn"])
        self.assertNotIn("未公开私密草稿卡", prev_data["plain_preview_cn"])
        self.assertIn("旧城河岸巷", prev_data["plain_preview_cn"])

        # Tampered checksum rejected on preview
        tampered_bundle = copy.deepcopy(suitcase_bundle)
        tampered_bundle["slices"]["longterm_gifts_lantern.json"]["shared_gifts"][0]["title"] = "篡改物件"
        c_tamp, env_tamp = rm_view.mutate_v02_runtime_migration_view(
            preview_only_dst, {"action": "preview_suitcase_manifest", "bundle": tampered_bundle}, actor_side="partner", now_iso=_iso(DAY_60, "10:16")
        )
        self.assertEqual(c_tamp, 400)
        self.assertEqual(env_tamp["reason_code"], "SUITCASE_CHECKSUM_MISMATCH")

        # Execute Tier-2/3 Cross-World Move on Day 60 (2026-10-30 10:30)
        c_move, env_move = rm_view.mutate_v02_runtime_migration_view(
            root_c_new,
            {"action": "import_suitcase", "bundle": suitcase_bundle, "cross_world_move": True},
            actor_side="partner",
            now_iso=_iso(DAY_60, "10:30"),
        )
        self.assertEqual(c_move, 200, env_move)
        self.assertEqual(env_move["data"]["import_receipt"]["relocation_mode"], "CROSS_WORLD_RELOCATION")

        # Verify Tier 1 preserved (tombstone stays dead, REFUSED_FIRM & dietary & manuscript intact)
        rp_new = json.loads((root_c_new / "phone" / "v02_recall_projection.json").read_text(encoding="utf-8"))
        self.assertIn("mem_c_bench", rp_new["memories"])
        self.assertNotIn("mem_c_dead", rp_new["memories"])
        ar_new = json.loads((root_c_new / "phone" / "autonomy_rhythm.json").read_text(encoding="utf-8"))
        self.assertTrue(any(lk.get("lock_id") == "lock_c_firm" and lk.get("stance") == "REFUSED_FIRM" for lk in ar_new["active_locks"]))
        self.assertEqual(json.loads((root_c_new / "phone" / "dietary_rules.json").read_text(encoding="utf-8"))["avoid"], ["cilantro"])
        self.assertEqual(json.loads((root_c_new / "phone" / "v03_encounters.json").read_text(encoding="utf-8"))["encounters"][0]["encounter_id"], "work_c_zine")

        # Verify Tier 2 moving_carton packed in entryway, zero private drawer leakage
        hc_new_raw = (root_c_new / "world" / "v05_home_craft.json").read_text(encoding="utf-8")
        self.assertNotIn("c_private_draft", hc_new_raw)
        self.assertNotIn("未公开私密草稿卡", hc_new_raw)
        self.assertNotIn("subject_private_drawer", hc_new_raw)
        hc_new_doc = json.loads(hc_new_raw)
        carton_c = hc_new_doc["moving_carton"]["cartons"][-1]
        self.assertEqual(carton_c["status"], "UNPACKING")
        self.assertEqual(carton_c["micro_zone"], "entryway")
        carton_labels = [it["label_cn"] for it in carton_c["items"]]
        self.assertIn("折臂工作台灯", carton_labels)
        self.assertIn("黄铜裁纸刀", carton_labels)

        # Verify Tier 3 new town map untouched & old town archived in move_history
        self.assertEqual(json.loads((root_c_new / "world-package" / "manifest.json").read_text(encoding="utf-8"))["world_id"], "hillside_workshop_town_v2")
        self.assertTrue(json.loads((root_c_new / "world" / "v04_neighborhood_state.json").read_text(encoding="utf-8")).get("cedar_courtyard"))
        mh_new = json.loads((root_c_new / "life" / "move_history.json").read_text(encoding="utf-8"))
        self.assertEqual(mh_new["former_town_snapshots"][-1]["world_id"], "urban_river_lane_v1")

        # Verify moving_carton Days 1-2 unpack window -> fading on Day 3+ (100% zero-write!)
        snap_c_new_mc = _snapshot_tree(root_c_new)
        mc_day1 = routine.read_daily_living_projection(root_c_new, now_iso=_iso(DAY_60, "14:00"))["moving_carton_unpack_cue"]
        mc_day2 = routine.read_daily_living_projection(root_c_new, now_iso=_iso(DAY_61, "11:00"))["moving_carton_unpack_cue"]
        mc_day3 = routine.read_daily_living_projection(root_c_new, now_iso=_iso(DAY_62, "11:00"))["moving_carton_unpack_cue"]
        self.assertEqual(_snapshot_tree(root_c_new), snap_c_new_mc)
        self.assertTrue(mc_day1["active"])
        self.assertEqual(mc_day1["relocation_day"], 1)
        self.assertTrue(mc_day1["in_days_1_2_window"])
        self.assertIn("搬来第1天", mc_day1["cue_cn"])
        self.assertTrue(mc_day2["active"])
        self.assertEqual(mc_day2["relocation_day"], 2)
        self.assertTrue(mc_day2["in_days_1_2_window"])
        self.assertFalse(mc_day3["active"])
        self.assertEqual(mc_day3["relocation_day"], 3)
        self.assertFalse(mc_day3["in_days_1_2_window"])
        self.assertEqual(mc_day3["cue_cn"], "")

        # ================================================================
        # PHASE 4: DAY 90 (2026-11-29) — Finale, 3-way divergence & Ch.107 scorecard
        # ================================================================
        self._set_world_state(root_a, theme="coastal_town", town_name_cn="雾岬灯塔港", days_lived=90, weather="clear", season="winter", bylaws=bylaws_a)
        self._set_world_state(root_b, theme="mountain_town", town_name_cn="青岭茶坡镇", days_lived=90, weather="clear", season="winter", bylaws=bylaws_b)
        self._set_world_state(root_c_new, theme="urban", town_name_cn="山丘工坊镇", days_lived=90, weather="clear", season="winter")

        # Persona C continues urban rhythm & blank_grove (sunny_cat_steps) in relocated home
        routine.apply_daily_living_action(
            root_c_new,
            {"action": "update_sleep_rhythm", "wake_hm": "09:00", "sleep_hm": "00:30", "weekend_wake_hm": "10:00"},
            actor_side="subject",
            now_iso=_iso(DAY_62, "09:15"),
        )
        for idx in range(5):
            lt_engine.visit_third_space(root_c_new, spot_id="blank_grove", carried_kind="empty", now_iso=f"2026-11-{10 + idx:02d}T16:00:00+08:00")

        # Persona A Day 90: seal winter archive volume + full-moon lunar white conch + coastal 22:00 foghorn
        rh_a_cur, _ = lc_view.read_room_habits_state(root_a)
        rh_a2, vol_a2, ch_a2 = lc_view.apply_archive_seasonal_volume(
            rh_a_cur,
            season_label="2026-winter",
            title_cn="2026 冬 · 初雪廊灯与白海螺",
            item_refs=["note:fullmoon_conch_90d"],
            author_side="partner",
            now_iso=_iso(DAY_90, "20:00"),
        )
        self.assertTrue(ch_a2)
        self.assertEqual(vol_a2["shelf_slot"], "top_shelf")
        self.assertEqual(vol_a2["daily_token_cost"], 0)
        lc_view.write_room_habits_state(root_a, rh_a2)
        proj_arch_a = lc_view.first_room_habits_block(
            state=rh_a2,
            state_reason=None,
            live_room={"location": "home", "furniture_count": 4, "item_count": 6, "item_names": ["陶瓷茶壶", "玻璃罐"], "plant_names": []},
            home_plants_by_id={},
            album_readability={},
            project_targets={},
            subject_view=True,
        )
        self.assertEqual(len(proj_arch_a["seasonal_volumes"]), 2)

        # Compute true synodic full moon inside late Nov 2026 for Persona A (coastal low tide) vs Persona B (mountain)
        approx_nov_full = datetime(2026, 11, 24, 22, 0, tzinfo=TZ_BJT).timestamp()
        synodic_cycles = round((approx_nov_full - craft_engine.REF_NEW_MOON_UTC) / (craft_engine.SYNODIC_PERIOD_DAYS * 86400.0) - 0.5)
        full_moon_ts = craft_engine.REF_NEW_MOON_UTC + (synodic_cycles + 0.5) * craft_engine.SYNODIC_PERIOD_DAYS * 86400.0
        full_moon_night = datetime.fromtimestamp(full_moon_ts, tz=TZ_BJT).replace(hour=22, minute=0, second=0, microsecond=0)

        lunar_a = craft_engine.compute_true_lunar_phase_zero_write(
            full_moon_night, weather="clear", lamp_on=False, theme="coastal_town", natural_tide="low"
        )
        lunar_a_lamp = craft_engine.compute_true_lunar_phase_zero_write(
            full_moon_night, weather="clear", lamp_on=True, theme="coastal_town", natural_tide="low"
        )
        lunar_b_mtn = craft_engine.compute_true_lunar_phase_zero_write(
            full_moon_night, weather="clear", lamp_on=False, theme="mountain_town", natural_tide="low"
        )
        self.assertTrue(lunar_a["is_full_moon"])
        self.assertTrue(lunar_a["floor_moonbeam_visible"])
        self.assertTrue(lunar_a["low_tide_white_conch_available"])
        self.assertEqual(lunar_a["white_conch_item_cn"], "白海螺")
        self.assertFalse(lunar_a["collectathon_mode"])
        self.assertFalse(lunar_a_lamp["floor_moonbeam_visible"])
        self.assertFalse(lunar_b_mtn["low_tide_white_conch_available"])

        # Persona B Day 90 (Sunday, sunny): bookstore card consignment sells honestly (120..180 cents) + lived-echo fuel!
        c_sun_b, r_sun_b = eco_view.mutate_v03_ecology_view(
            root_b,
            {
                "action": "consign_or_collect_bookstore_card",
                "op": "collect",
                "card_id": "pc_b_mountain_fern",
                "weather": "clear",
                "operation_key": "op_b_col_sun_d90",
            },
            actor_side="subject",
            now_iso=_iso(DAY_90, "15:30"),
        )
        self.assertEqual(c_sun_b, 200)
        self.assertEqual(r_sun_b["receipt"]["sold_count"], 1)
        card_amt_b = r_sun_b["receipt"]["amount_cents"]
        self.assertGreaterEqual(card_amt_b, livelihood.CONSIGNMENT_RANGE_CENTS[0])
        self.assertLessEqual(card_amt_b, livelihood.CONSIGNMENT_RANGE_CENTS[1])
        wallet_d90_b = r_sun_b["data"]["economy"]["available_balance_cents"]
        self.assertEqual(wallet_d90_b, eco_bridge.DEFAULT_INITIAL_WALLET_CENTS + roy_amt_b + card_amt_b)

        # Persona B idle trade-in (40..60% + 3d patina reshelf in catalog)
        c_ti_b, r_ti_b = eco_view.mutate_v03_ecology_view(
            root_b,
            {"action": "trade_in_idle_item", "item_id": "b_spare_scoop", "title_cn": "素釉旧茶则", "original_price_cents": 1000, "operation_key": "op_b_ti_d90"},
            actor_side="subject",
            now_iso=_iso(DAY_90, "16:00"),
        )
        self.assertEqual(c_ti_b, 200)
        self.assertGreaterEqual(r_ti_b["receipt"]["amount_cents"], 400)
        self.assertLessEqual(r_ti_b["receipt"]["amount_cents"], 600)
        self.assertEqual(catalog.read_dynamic_catalog_zero_write(root_b)["items"][0]["patina_source_item_id"], "b_spare_scoop")

        # Persona B Day 90 lived-echo fuel (clear vs rainy, 100% zero-write, llm_calls == 0)
        snap_b_before_echo = _snapshot_tree(root_b)
        echo_b_clear = wd_engine.collect_lived_echo_fuel_zero_write(root_b, now_iso=_iso(DAY_90, "16:30"), weather="clear")
        echo_b_rain = wd_engine.collect_lived_echo_fuel_zero_write(root_b, now_iso=_iso(DAY_90, "16:30"), weather="rain")
        self.assertEqual(_snapshot_tree(root_b), snap_b_before_echo)
        self._assert_zero_llm(echo_b_clear, "echo_b_clear")
        self._assert_zero_llm(echo_b_rain, "echo_b_rain")
        self.assertIn("pc_b_mountain_fern", {r["source_id"] for r in echo_b_clear["cafe_corkboard_echoes"]})
        self.assertEqual({r["dish_name_cn"] for r in echo_b_clear["diner_chalkboard_echoes"]}, {"山泉嫩豆腐焙茶粥", "香菇焖笋豆腐饭"})
        self.assertEqual(echo_b_clear["umbrella_street_echoes"], [])
        self.assertEqual([r["source_id"] for r in echo_b_rain["umbrella_street_echoes"]], ["obj_b_old_umbrella"])
        dumped_echo_b = json.dumps(echo_b_rain, ensure_ascii=False)
        self.assertNotIn("私密草稿食谱", dumped_echo_b)
        for bad_meat in FORBIDDEN_MEAT_SEAFOOD:
            self.assertNotIn(bad_meat, dumped_echo_b)

        # Persona C Day 90: moving_carton remains faded; Ch.107 6th-dim scorecard S05-1..S05-4 LOW + 3-line receipt!
        mc_day90 = routine.read_daily_living_projection(root_c_new, now_iso=_iso(DAY_90, "11:00"))["moving_carton_unpack_cue"]
        self.assertFalse(mc_day90["active"])
        self.assertFalse(mc_day90["in_days_1_2_window"])
        self.assertEqual(mc_day90["cue_cn"], "")

        # Populate clean Ch.107 audit records on root_c_new (keeping real relocated home_craft & move_history)
        hc_c_final = json.loads((root_c_new / "world" / "v05_home_craft.json").read_text(encoding="utf-8"))
        hc_c_final["object_patina"] = [
            {"object_id": "c_work_lamp", "label_cn": "折臂工作台灯", "micro_zone": "desk"},
            {"object_id": "gift_c_knife", "label_cn": "黄铜裁纸刀", "required_place": "bookstore"},
        ]
        _write_json_lf(root_c_new / "world" / "v05_home_craft.json", hc_c_final)
        mh_c_final = json.loads((root_c_new / "life" / "move_history.json").read_text(encoding="utf-8"))
        mh_c_final["visited_places"] = ["home", "bookstore", "cedar_lane"]
        _write_json_lf(root_c_new / "life" / "move_history.json", mh_c_final)
        wd_engine.plan_daily_world_sheet_zero_llm(
            root_c_new,
            now_iso=_iso(DAY_90, "08:30"),
            weather="clear",
            recent_quiet_dates=["2026-11-23", "2026-11-25", "2026-11-27", "2026-11-28"],
            last_rare_spectacle_date="2026-11-10",
        )
        _write_json_lf(
            root_c_new / "world" / "calm_gate_ledger.json",
            {"rolling_7d_quiet_days": 4, "days_observed": 7, "min_rare_event_gap_days": 19},
        )
        _write_json_lf(root_c_new / "world" / "town_public_board.json", {"entries": [{"title_cn": "冬日旧书市集", "note_cn": "午后晴朗开摊"}]})
        _write_json_lf(root_c_new / "phone" / "shared_postcards.json", {"postcards": [{"greeting_cn": "搬来新镇满月，一切安稳"}]})
        _write_json_lf(root_c_new / "world" / "town_familiarity.json", {"shopkeepers": {"baker": {"visits": 4, "favorite_order": "海盐卷"}}})
        _write_json_lf(root_c_new / "state" / "co_work_bookmark.json", {"parked_bookmark": {"book": "排版手札", "page": 18}, "lock_cleared_by_mode_switch": False})

        snap_c_before_sc = _snapshot_tree(root_c_new)
        code_sc, env_sc = rm_view.read_v02_runtime_migration_view(root_c_new, has_subject_capability=False, now_iso=_iso(DAY_90, "18:00"))
        self.assertEqual(code_sc, 200)
        self.assertEqual(_snapshot_tree(root_c_new), snap_c_before_sc)
        sc_card = env_sc["data"]["antipuppet_scorecard"]
        self._assert_zero_llm(sc_card, "persona_c_scorecard")
        self.assertEqual(sc_card["sixth_dim"]["risk"], scorecard.RISK_LOW)
        self.assertEqual(sc_card["sixth_dim"]["violations"], [])
        receipt_c = sc_card["plain_chinese_receipt"]
        self.assertEqual(receipt_c, sc_card["sixth_dim_receipt_cn"])
        receipt_lines = receipt_c.splitlines()
        self.assertEqual(len(receipt_lines), 3, receipt_c)
        self.assertIn("S05-1/S05-2", receipt_lines[0])
        self.assertIn("S05-3", receipt_lines[1])
        self.assertIn("S05-4/R2", receipt_lines[2])
        self.assertIn("件物品都有真实来处", receipt_c)
        self.assertIn("清静日子", receipt_c)
        self.assertIn("全部完好", receipt_c)

        # Day 90 background clock ticks across all 3 personas -> strictly llm_calls == 0
        for label, r_tick in (("A", root_a), ("B", root_b), ("C", root_c_new)):
            tk90 = nyairo_day.run_v03_background_clock_tick(r_tick, now_iso=_iso(DAY_90, "18:30"))
            self._assert_zero_llm(tk90, f"day90_tick:{label}")

        # ================================================================
        # FINAL CROSS-PERSONA DAY 90 DIVERGENCE MATRIX
        # ================================================================
        # 1. Three distinct blank_grove outcomes (plus winter bare north-wall ivy at Day 90!)
        town_a_d90 = lt_engine.read_living_town_snapshot(root_a, now_iso=_iso(DAY_89, "10:00"))  # Sat morning market
        town_b_d90 = lt_engine.read_living_town_snapshot(root_b, now_iso=_iso(DAY_90, "10:00"))
        town_c_d90 = lt_engine.read_living_town_snapshot(root_c_new, now_iso=_iso(DAY_90, "14:00"))
        self._assert_zero_llm(town_a_d90, "town_a_d90")
        self._assert_zero_llm(town_b_d90, "town_b_d90")
        self._assert_zero_llm(town_c_d90, "town_c_d90")

        day90_groves = {
            "A": town_a_d90["ground_strata"]["grove_outcome_id"],
            "B": town_b_d90["ground_strata"]["grove_outcome_id"],
            "C": town_c_d90["ground_strata"]["grove_outcome_id"],
        }
        self.assertEqual(day90_groves, {"A": "picnic_stone_table", "B": "reading_pavilion", "C": "sunny_cat_steps"})
        self.assertTrue(town_a_d90["ground_strata"]["saturday_market_active"])
        self.assertTrue(town_b_d90["ground_strata"]["rain_sheltered_reading"])
        self.assertTrue(town_c_d90["ground_strata"]["sunlit_cat_steps_active"])
        # Seasonal ivy transition from Day 1 autumn -> Day 90 winter (post-Lidong bare + enamel plaque visible)
        self.assertEqual(town_b_d90["ground_strata"]["north_wall_ivy_stage"], "winter_bare")
        self.assertTrue(town_b_d90["ground_strata"]["enamel_town_plaque_visible"])

        # 2. Three distinct wake/sleep rhythms persisted at Day 90
        rhythm_a = routine.read_daily_living_projection(root_a, now_iso=_iso(DAY_90, "12:00"))["sleep_rhythm"]
        rhythm_b = routine.read_daily_living_projection(root_b, now_iso=_iso(DAY_90, "12:00"))["sleep_rhythm"]
        rhythm_c = routine.read_daily_living_projection(root_c_new, now_iso=_iso(DAY_90, "12:00"))["sleep_rhythm"]
        self.assertEqual(len({rhythm_a["wake_hm"], rhythm_b["wake_hm"], rhythm_c["wake_hm"]}), 3)
        self.assertEqual(len({rhythm_a["sleep_hm"], rhythm_b["sleep_hm"], rhythm_c["sleep_hm"]}), 3)

        # 3. Three distinct theme distant pulses (3s once_per_day)
        pulse_a = craft_engine.compute_theme_distant_pulse_zero_write(_iso(DAY_90, "22:00"), theme="coastal_town")
        pulse_b = craft_engine.compute_theme_distant_pulse_zero_write(_iso(DAY_90, "18:00"), theme="mountain_town")
        pulse_c = craft_engine.compute_theme_distant_pulse_zero_write(_iso(DAY_90, "23:10"), theme="urban")
        self.assertTrue(pulse_a["active"] and pulse_b["active"] and pulse_c["active"])
        self.assertEqual(
            {pulse_a["pulse_id"], pulse_b["pulse_id"], pulse_c["pulse_id"]},
            {"outer_sea_foghorn_x2", "valley_evening_bell_x3", "last_subway_micro_tremor_1s"},
        )

        # 4. Divergent economic, archival, and relocation footprints + zero-write lived_context_bridge <= 2800
        _, eco_a = eco_view.read_v03_ecology_view(root_a, has_subject_capability=True, now_iso=_iso(DAY_90, "19:00"))
        _, eco_b = eco_view.read_v03_ecology_view(root_b, has_subject_capability=True, now_iso=_iso(DAY_90, "19:00"))
        self.assertGreater(eco_b["data"]["economy"]["available_balance_cents"], eco_a["data"]["economy"]["available_balance_cents"])
        self.assertGreaterEqual(len(eco_b["data"]["town_livelihood"]["royalty_payouts"]), 1)
        self.assertEqual(eco_a["data"]["town_livelihood"]["royalty_payouts"], [])
        self.assertTrue((root_c_new / "life" / "move_history.json").is_file())
        self.assertFalse((root_a / "life" / "move_history.json").exists())
        self.assertFalse((root_b / "life" / "move_history.json").exists())

        contexts_d90: list[str] = []
        for r_ctx, prompt_txt in (
            (root_a, "今晚海边风大，刚逛完街带了热红薯回来"),
            (root_b, "早起整理茶笔记，今天雨天街角小黑板写了什么"),
            (root_c_new, "搬来新镇满月啦，整理下书桌"),
        ):
            before_ctx = _snapshot_tree(r_ctx)
            ctx_out = ctx_bridge.build_lived_turn_context(
                r_ctx, cfg=_bridge_cfg(r_ctx), incoming_text=prompt_txt, now_iso=_iso(DAY_90, "19:15")
            )
            self.assertEqual(_snapshot_tree(r_ctx), before_ctx, f"Bridge wrote disk on {r_ctx.name}")
            self.assertLessEqual(len(ctx_out), ctx_bridge.MAX_LIVED_CONTEXT_CHARS)
            contexts_d90.append(ctx_out)
        self.assertEqual(len(set(contexts_d90)), 3, "Day 90 lived contexts must diverge across all 3 personas")

    def test_03_zero_write_forget_barrier_fail_closed_and_s05_negative_controls(self) -> None:
        # 1. Missing root remains 100% zero-write across Wave 43-46 readers
        missing = self.tmp / "never_created_root"
        wd_m = wd_engine.read_daily_world_sheet_zero_write(missing, now_iso=_iso(DAY_90, "10:00"))
        liv_m = livelihood.read_town_livelihood_zero_write(missing, now_iso=_iso(DAY_90, "10:00"))
        c_lt_m, lt_m = town_view.read_v05_living_town_view(missing, now_iso=_iso(DAY_90, "10:00"))
        c_hc_m, hc_m = craft_view.read_v05_home_craft_view(missing, now_iso=_iso(DAY_90, "10:00"))
        c_dl_m, dl_m = dl_view.read_v09_daily_living_view(missing, now_iso=_iso(DAY_90, "10:00"))
        self.assertFalse(missing.exists())
        self.assertEqual((c_lt_m, c_hc_m, c_dl_m), (200, 200, 200))
        for doc in (wd_m, liv_m, lt_m, hc_m, dl_m):
            self._assert_zero_llm(doc, "missing_root_get")

        # 2. Seed populated root and corrupt Unified Forget Barrier -> fail_closed == True everywhere
        fb_root = self.tmp / "forget_barrier_root"
        fb_root.mkdir(parents=True, exist_ok=True)
        wd_engine.plan_daily_world_sheet_zero_llm(
            fb_root, now_iso=_iso(DAY_90, "08:00"), weather="clear", recent_quiet_dates=["2026-11-23", "2026-11-25", "2026-11-27"]
        )
        livelihood.settle_finished_booklet_royalty(fb_root, booklet_id="bk_fb", version_count=3, booklet_title_cn="待封存册", now_iso=_iso(DAY_90, "08:10"))
        craft_engine.record_pitfall_map_note(fb_root, place_id="river_pier", note_cn="石阶风大", actor_side="partner", now_iso=_iso(DAY_90, "08:15"))
        craft_engine.pack_moving_carton(fb_root, origin_town_cn="旧镇", items=[{"label_cn": "陶杯"}], author_side="partner", now_iso=_iso(DAY_90, "08:20"))
        extractor.run_post_turn_extraction(fb_root, "这几天加班先去忙了。", turn_id="t_fb", message_id="m_fb", now_iso=_iso(DAY_90, "08:25"))
        rh_fb0, _ = lc_view.read_room_habits_state(fb_root)
        rh_fb1, _, _ = lc_view.apply_archive_seasonal_volume(rh_fb0, season_label="2026-winter", title_cn="冬册", item_refs=["r1"], author_side="partner", now_iso=_iso(DAY_90, "08:30"))
        lc_view.write_room_habits_state(fb_root, rh_fb1)

        # Corrupt both RLF state and control ledge
        rlf_state_path = fb_root.joinpath(*rlf_mod.STATE_REL_PATH)
        rlf_state_path.parent.mkdir(parents=True, exist_ok=True)
        rlf_state_path.write_text("{corrupt_rlf_state", encoding="utf-8")
        ctrl_path = fb_root.joinpath(*rlf_mod.CONTROL_LEDGER_REL_PATH)
        ctrl_path.parent.mkdir(parents=True, exist_ok=True)
        ctrl_path.write_text("{corrupt_control", encoding="utf-8")

        before_fc = _snapshot_tree(fb_root)
        wd_fc = wd_engine.read_daily_world_sheet_zero_write(fb_root, now_iso=_iso(DAY_90, "10:00"))
        echo_fc = wd_engine.collect_lived_echo_fuel_zero_write(fb_root, now_iso=_iso(DAY_90, "10:00"), weather="rain")
        liv_fc = livelihood.read_town_livelihood_zero_write(fb_root, now_iso=_iso(DAY_90, "10:00"))
        _, lt_fc = town_view.read_v05_living_town_view(fb_root, now_iso=_iso(DAY_90, "10:00"))
        _, hc_fc = craft_view.read_v05_home_craft_view(fb_root, now_iso=_iso(DAY_90, "10:00"))
        _, rm_fc = rm_view.read_v02_runtime_migration_view(fb_root, now_iso=_iso(DAY_90, "10:00"))
        with mock.patch.object(
            rlf_mod,
            "load_unified_forget_barrier_readonly",
            return_value={"fail_closed": True, "barrier_active": True, "integrity_code": "BARRIER_CORRUPT"},
        ):
            dl_fc = routine.read_daily_living_projection(fb_root, now_iso=_iso(DAY_90, "10:00"))

        self.assertEqual(_snapshot_tree(fb_root), before_fc)
        self.assertTrue(wd_fc["barrier_fail_closed"])
        self.assertEqual(wd_fc["daily_sheet"]["chalkboard_lines"], [])
        self.assertTrue(echo_fc["barrier_fail_closed"])
        self.assertEqual(echo_fc["all_echoes"], [])
        self.assertTrue(liv_fc["barrier_fail_closed"])
        self.assertEqual(liv_fc["royalty_payouts"], [])
        self.assertTrue(lt_fc["barrier_fail_closed"])
        self.assertEqual(lt_fc["regulars"], [])
        self.assertTrue(hc_fc["barrier_blocked"])
        self.assertEqual(hc_fc["pitfall_map_notes"], [])
        self.assertTrue(dl_fc["world_director_cues"]["barrier_fail_closed"])
        self.assertTrue(dl_fc["town_livelihood_summary"]["barrier_fail_closed"])
        self.assertTrue(dl_fc["moving_carton_unpack_cue"]["barrier_fail_closed"])
        self.assertTrue(dl_fc["partner_reality_sendoff"]["barrier_fail_closed"])
        self.assertEqual(dl_fc["partner_reality_busy_cue"], "")
        self.assertTrue(rm_fc["data"]["antipuppet_scorecard"]["sixth_dim"].get("forget_barrier_fail_closed"))
        self.assertEqual(len(rm_fc["data"]["antipuppet_scorecard"]["plain_chinese_receipt"].splitlines()), 3)

        rh_block_fc = lc_view.first_room_habits_block(
            state=rh_fb1,
            state_reason=None,
            live_room={"location": "home", "furniture_count": 2, "item_count": 1, "item_names": [], "plant_names": []},
            home_plants_by_id={},
            album_readability={},
            project_targets={},
            subject_view=True,
            forget_barrier={"fail_closed": True, "blocked_ids": set(), "tombstone_digests": set()},
        )
        self.assertEqual(rh_block_fc["seasonal_volumes"], [])

        # 3. Direct Ch.107 negative controls: S05-1, S05-2, S05-3, S05-4 each trip RISK_HIGH + 3-line receipt
        neg_cases = [
            ("S05-1", dict(acquired_spot_items=[{"name": "海螺", "required_place": "unvisited_cove"}], visited_places=["home"], public_postcards_and_board=[], rolling_7d_quiet_days=4, min_rare_event_gap_days=15, familiarity_ledger={})),
            ("S05-2", dict(acquired_spot_items=[], visited_places=["home"], public_postcards_and_board=["本地目录 D:\\secret\\leak"], rolling_7d_quiet_days=4, min_rare_event_gap_days=15, familiarity_ledger={})),
            ("S05-3", dict(acquired_spot_items=[], visited_places=["home"], public_postcards_and_board=[], rolling_7d_quiet_days=1, min_rare_event_gap_days=5, familiarity_ledger={})),
            ("S05-4", dict(acquired_spot_items=[], visited_places=["home"], public_postcards_and_board=[], rolling_7d_quiet_days=4, min_rare_event_gap_days=15, familiarity_ledger={"baker": {"closeness_level": 9}})),
        ]
        for expected_tag, kwargs in neg_cases:
            res_neg = scorecard.evaluate_v05_antipuppet_sixth_dim(**kwargs)
            self._assert_zero_llm(res_neg, f"neg_{expected_tag}")
            self.assertEqual(res_neg["risk"], scorecard.RISK_HIGH, expected_tag)
            self.assertTrue(any(expected_tag in v for v in res_neg["violations"]), (expected_tag, res_neg["violations"]))
            rcpt_neg = scorecard.format_plain_chinese_scorecard_receipt(res_neg, item_count=2, quiet_days=kwargs["rolling_7d_quiet_days"])
            self.assertEqual(len(rcpt_neg.splitlines()), 3, rcpt_neg)

    def test_04_capstone_file_hygiene(self) -> None:
        raw = Path(__file__).read_bytes()
        self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), "UTF-8 BOM forbidden")
        self.assertNotIn(b"\r", raw, "CR/CRLF forbidden; pure LF required")
        text = raw.decode("utf-8")
        so_chars = [ch for ch in text if unicodedata.category(ch) == "So"]
        self.assertEqual(so_chars, [], f"unicode.So symbols forbidden: {so_chars[:5]!r}")
        for tok in FORBIDDEN_PRONOUN_OR_NAME:
            self.assertNotIn(tok, text, f"Forbidden pronoun/name token found: {tok!r}")
        for tok in FORBIDDEN_MEAT_SEAFOOD:
            self.assertNotIn(tok, text, f"Raw meat/seafood token found: {tok!r}")


if __name__ == "__main__":
    unittest.main()
