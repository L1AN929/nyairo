#!/usr/bin/env python3
"""Wave 45 Track A (Ch.111): Six Emergent Zero-LLM Zelda-Style Matter Reactions.

Covers pure deterministic zero-LLM physics inside ``v08_universal_matter``:
1. Cloth teapot cozy (2x ``cool_minutes`` on vessel & drink inside, reversible on detach/wetting);
2. Clean transparent glass-jar windproof candle lantern (exempts rain wetting & draft extinguish;
   bare/soiled/opaque candles still extinguish to ``room``);
3. Hot/cold same-container clash (>= 15m) & condensation smudge on bare paper siblings,
   with envelope/sleeve isolation and air-dry legibility recovery;
4. Window breeze page flip (>= 5m, deterministic +3..+8 pages, ``understood=False``,
   ``last_breeze_flip_at`` guard) & universal ``pattern="stack"`` paperweight
   (sea glass, ceramic mug, scissors) plus ``tucked_in`` bookmark guard;
5. Hot clean mug mini-iron (>= 10m): clean+dry+folded -> ``neat``, soiled mug -> ``soiled``,
   wet/damp paper -> ``heat_smudged=True`` (``note_legibility="smudged"``);
6. Crumpled flyer shoe/bag dehumidifier (>= 90m): moisture conserves across the pair
   (container ``dry``, folded paper ``wet``);
7. Regression & hygiene invariants: GET 100% zero-write, ``subject_last_seen_snapshot``
   never mutated during settle/project, ``note_legibility`` empty-inscription & air-dry gates,
   ``llm_calls == 0``.
"""

from __future__ import annotations

import copy
import hashlib
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
for _entry in (
    str(ROOT),
    str(ROOT / "components"),
    str(ROOT / "components" / "life" / "scripts"),
    str(ROOT / "components" / "world" / "scripts"),
    str(ROOT / "tests"),
):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

from components.world.scripts import v08_microzone_ecology as microzone  # noqa: E402
from components.world.scripts import v08_universal_matter as engine  # noqa: E402

T0 = "2026-11-16T09:00:00+08:00"


def _at(minutes: int, base: str = T0) -> str:
    return (datetime.fromisoformat(base) + timedelta(minutes=minutes)).isoformat(timespec="seconds")


def _snapshot(root: Path) -> dict[str, tuple[int, int, str]]:
    snap: dict[str, tuple[int, int, str]] = {}
    if not root.exists():
        return snap
    for path in sorted(root.rglob("*")):
        rel = str(path.relative_to(root)).replace("\\", "/")
        stat = path.lstat()
        if path.is_file() and not path.is_symlink():
            snap[rel] = (
                int(stat.st_size),
                int(stat.st_mtime_ns),
                hashlib.sha256(path.read_bytes()).hexdigest(),
            )
        else:
            snap[rel] = (0, int(stat.st_mtime_ns), "dir")
    return snap


class ZeldaMatterSixReactionsTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="w45-zelda-matter-")
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    # -- helpers ---------------------------------------------------------

    def _act(self, payload: dict[str, Any], *, now: str = T0) -> dict[str, Any]:
        receipt = engine.compose_open_act(self.root, payload, now_iso=now)
        self.assertEqual(receipt["llm_calls"], 0)
        return receipt

    def _introduce(
        self,
        object_id: str,
        label: str,
        kind: str,
        target: str,
        *,
        now: str = T0,
        **extra: Any,
    ) -> dict[str, Any]:
        step: dict[str, Any] = {
            "op": "INTRODUCE_ITEM",
            "object_id": object_id,
            "label_cn": label,
            "item_kind": kind,
            "target_parent_id": target,
        }
        step.update(extra)
        return self._act({"intent_cn": f"放入{label}", "steps": [step]}, now=now)

    def _view(self, *, actor_side: str = "subject", now: str = T0) -> dict[str, Any]:
        view = engine.read_matter_space_view(self.root, actor_side=actor_side, now_iso=now)
        self.assertEqual(view["llm_calls"], 0)
        return view

    def _obj(self, object_id: str, *, actor_side: str = "subject", now: str = T0) -> dict[str, Any]:
        for row in self._view(actor_side=actor_side, now=now)["objects"]:
            if row["object_id"] == object_id:
                return row
        raise AssertionError(f"object not in view: {object_id}")

    def _write_neighborhood_env(
        self,
        *,
        weather: str = "clear",
        airflow: str = "medium",
        season: str = "autumn",
    ) -> None:
        world_dir = self.root / "world"
        world_dir.mkdir(parents=True, exist_ok=True)
        (world_dir / "v04_neighborhood_state.json").write_text(
            json.dumps(
                {
                    "environment": {
                        "weather": weather,
                        "airflow": airflow,
                        "season": season,
                        "season_explicit": True,
                    }
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )

    def _add_zones(self, zones: list[tuple[str, str]]) -> None:
        state = engine._read_state_zero_write(self.root)
        for zid, label in zones:
            state["zones"][zid] = engine._zone_row(
                zid, label, ambient_zone="room", water_source=False, capacity_slots=8
            )
        engine._atomic_write_state(self.root, state)

    # -- 1. Cloth Teapot Cozy (2x cool_minutes) --------------------------

    def test_01_cloth_teapot_cozy_doubles_cooling_and_reverses_on_detach_or_wet(self) -> None:
        self._add_zones([("tea_table", "茶几")])
        self._introduce(
            "old_scarf_01", "旧棉布围巾", "everyday", "home_staging_corner",
            material_units=4,
        )
        split_res = self._act({
            "intent_cn": "从旧棉布围巾裁下一块干布片",
            "steps": [{
                "op": "SPLIT_MATERIAL",
                "object_id": "old_scarf_01",
                "take_units": 1,
                "output_object_id": "cloth_cozy_01",
                "output_label_cn": "裁下的干布片",
                "assembly_role": "insert_part",
            }],
        })
        self.assertEqual(split_res["step_results"][0]["conserved_total_units"], 4)

        self._introduce(
            "teapot_cozy", "保温陶瓷茶壶", "vessel", "dining_table",
            capacity_slots=2, thermal="hot", assembly_role="host_frame",
        )
        self._introduce(
            "tea_in_cozy", "壶里热红茶", "drink", "teapot_cozy",
            thermal="hot", portions=2,
        )
        self._introduce(
            "teapot_bare", "裸陶瓷茶壶", "vessel", "kitchen_counter",
            capacity_slots=2, thermal="hot", assembly_role="host_frame",
        )
        self._introduce(
            "tea_in_bare", "裸壶热红茶", "drink", "teapot_bare",
            thermal="hot", portions=2,
        )
        # Paper cardstock fitted on a third teapot must NOT act as a cloth cozy.
        self._introduce(
            "teapot_paper", "套纸片茶壶", "vessel", "tea_table",
            capacity_slots=2, thermal="hot", assembly_role="host_frame",
        )
        self._introduce(
            "paper_wrap_01", "卡纸裁片", "paper", "tea_table",
            paper_like=True, assembly_role="insert_part",
        )
        # Oversized unfitted cloth piece must NOT insulate either.
        self._introduce(
            "teapot_unfit", "不合身套茶壶", "vessel", "tea_table",
            capacity_slots=2, thermal="hot", assembly_role="host_frame",
        )
        self._introduce(
            "oversized_cloth", "偏大的布片", "everyday", "tea_table",
            assembly_role="insert_part",
        )
        # Fit dry cloth cozy onto teapot_cozy, cardstock onto teapot_paper, oversized onto teapot_unfit.
        self._act({
            "intent_cn": "给茶壶试套布片和纸片",
            "steps": [
                {
                    "op": "ASSEMBLE_OR_DETACH_PART",
                    "mode": "assemble",
                    "host_object_id": "teapot_cozy",
                    "part_object_id": "cloth_cozy_01",
                    "part_fits": True,
                },
                {
                    "op": "ASSEMBLE_OR_DETACH_PART",
                    "mode": "assemble",
                    "host_object_id": "teapot_paper",
                    "part_object_id": "paper_wrap_01",
                    "part_fits": True,
                },
                {
                    "op": "ASSEMBLE_OR_DETACH_PART",
                    "mode": "assemble",
                    "host_object_id": "teapot_unfit",
                    "part_object_id": "oversized_cloth",
                    "part_fits": False,
                },
            ],
        })

        # At +45m (> 30m normal, < 60m cozy 2x): bare/paper/unfitted cool; cozy stays hot!
        before_get = _snapshot(self.root)
        self.assertEqual(self._obj("teapot_bare", now=_at(45))["thermal"], "room")
        self.assertEqual(self._obj("tea_in_bare", now=_at(45))["thermal"], "room")
        self.assertEqual(self._obj("teapot_paper", now=_at(45))["thermal"], "room")
        self.assertEqual(self._obj("teapot_unfit", now=_at(45))["thermal"], "room")
        self.assertEqual(self._obj("teapot_cozy", now=_at(45))["thermal"], "hot")
        self.assertEqual(self._obj("tea_in_cozy", now=_at(45))["thermal"], "hot")
        self.assertEqual(_snapshot(self.root), before_get, "GET projection must stay zero-write")

        # At +60m (== 2x 30m): cozy-wrapped teapot and tea honestly cool to room.
        self.assertEqual(self._obj("teapot_cozy", now=_at(60))["thermal"], "room")
        self.assertEqual(self._obj("tea_in_cozy", now=_at(60))["thermal"], "room")

        # Wetting the cozy returns cooling rate to normal 30m (cools by +45m).
        self._act({
            "intent_cn": "把保温布片打湿",
            "steps": [{"op": "CLEAN_SURFACE_OR_VESSEL", "target_id": "cloth_cozy_01"}],
        }, now=T0)
        self.assertEqual(self._obj("cloth_cozy_01", now=T0)["moisture"], "wet")
        self.assertEqual(self._obj("teapot_cozy", now=_at(45))["thermal"], "room")
        self.assertEqual(self._obj("tea_in_cozy", now=_at(45))["thermal"], "room")

        # Fresh cozy fitted then detached also returns to normal 30m rate.
        self._introduce(
            "teapot_detach", "可拆套茶壶", "vessel", "tea_table",
            capacity_slots=2, thermal="hot", assembly_role="host_frame",
        )
        self._introduce(
            "dry_cloth_02", "干毛巾布片", "everyday", "tea_table",
            assembly_role="insert_part",
        )
        self._act({
            "intent_cn": "先套上干毛巾布片",
            "steps": [{
                "op": "ASSEMBLE_OR_DETACH_PART",
                "mode": "assemble",
                "host_object_id": "teapot_detach",
                "part_object_id": "dry_cloth_02",
                "part_fits": True,
            }],
        }, now=T0)
        self.assertEqual(self._obj("teapot_detach", now=_at(45))["thermal"], "hot")
        self._act({
            "intent_cn": "拆下保温布片",
            "steps": [{
                "op": "ASSEMBLE_OR_DETACH_PART",
                "mode": "detach",
                "host_object_id": "teapot_detach",
                "part_object_id": "dry_cloth_02",
            }],
        }, now=T0)
        self.assertEqual(self._obj("teapot_detach", now=_at(45))["thermal"], "room")

    # -- 2. Clean Glass-Jar Windproof Candle Lantern ---------------------

    def test_02_clean_glass_jar_windproof_candle_lantern(self) -> None:
        self._add_zones([
            ("open_yard", "小院"),
            ("porch_eaves", "门廊檐下"),
            ("window_side", "窗边"),
        ])
        self._write_neighborhood_env(weather="rain", airflow="strong", season="autumn")
        microzone.adjust_microzone_comfort(
            self.root, {"window_state": "open"}, actor_side="subject", now_iso=T0
        )

        # Clean glass jars in rain (open_yard) and strong breeze (porch_eaves).
        self._introduce(
            "yard_jam_jar", "洗净空果酱罐", "vessel", "open_yard",
            capacity_slots=2, cleanliness="clean",
        )
        self._introduce(
            "yard_jar_candle", "罐中短蜡烛", "everyday", "yard_jam_jar",
            thermal="hot",
        )
        self._introduce(
            "yard_jar_note", "罐中干便签", "paper", "yard_jam_jar",
            paper_like=True, inscribed_text_cn="雨夜廊下听雨",
        )
        self._introduce(
            "porch_glass_jar", "透明玻璃罐", "vessel", "porch_eaves",
            capacity_slots=2, cleanliness="clean",
        )
        self._introduce(
            "porch_jar_candle", "廊下罐中蜡烛", "everyday", "porch_glass_jar",
            thermal="warm",
        )

        # Controls: bare candles in rain/breeze, soiled jar, opaque ceramic cup.
        self._introduce("yard_bare_candle", "院中裸蜡烛", "everyday", "open_yard", thermal="hot")
        self._introduce("porch_bare_candle", "廊下裸蜡烛", "everyday", "porch_eaves", thermal="hot")
        self._introduce("sill_bare_candle", "窗边裸蜡烛", "everyday", "window_side", thermal="warm")
        self._introduce(
            "soiled_jar", "未洗脏果酱罐", "vessel", "porch_eaves",
            capacity_slots=2, cleanliness="soiled",
        )
        self._introduce("soiled_jar_candle", "脏罐里蜡烛", "everyday", "soiled_jar", thermal="hot")
        self._introduce(
            "opaque_cup", "厚白瓷杯", "vessel", "porch_eaves",
            capacity_slots=2, cleanliness="clean",
        )
        self._introduce("opaque_cup_candle", "瓷杯里蜡烛", "everyday", "opaque_cup", thermal="hot")

        # Zero-write GET check before settling.
        before_get = _snapshot(self.root)
        self.assertEqual(self._obj("yard_jar_candle", now=_at(10))["thermal"], "hot")
        self.assertEqual(self._obj("yard_jar_candle", now=_at(10))["moisture"], "dry")
        self.assertEqual(self._obj("yard_bare_candle", now=_at(10))["thermal"], "room")
        self.assertEqual(self._obj("yard_bare_candle", now=_at(10))["moisture"], "wet")
        self.assertEqual(_snapshot(self.root), before_get, "GET must stay zero-write")

        # Persist physics at +40m (even beyond normal 30m room cooling, glass lantern stays lit).
        engine.settle_matter_physics(self.root, now_iso=_at(40))

        self.assertEqual(self._obj("yard_jar_candle", now=_at(40))["thermal"], "hot")
        self.assertEqual(self._obj("yard_jar_candle", now=_at(40))["moisture"], "dry")
        self.assertEqual(self._obj("yard_jar_note", now=_at(40))["moisture"], "dry")
        self.assertEqual(self._obj("yard_jar_note", now=_at(40))["note_legibility"], "clear")
        self.assertEqual(self._obj("porch_jar_candle", now=_at(40))["thermal"], "warm")
        self.assertEqual(self._obj("porch_jar_candle", now=_at(40))["moisture"], "dry")

        self.assertEqual(self._obj("yard_bare_candle", now=_at(40))["thermal"], "room")
        self.assertEqual(self._obj("yard_bare_candle", now=_at(40))["moisture"], "wet")
        self.assertEqual(self._obj("porch_bare_candle", now=_at(40))["thermal"], "room")
        self.assertEqual(self._obj("sill_bare_candle", now=_at(40))["thermal"], "room")
        self.assertEqual(self._obj("soiled_jar_candle", now=_at(40))["thermal"], "room")
        self.assertEqual(self._obj("opaque_cup_candle", now=_at(40))["thermal"], "room")

    # -- 3. Hot/Cold Same-Container Clash & Condensation Smudge ----------

    def test_03_hot_cold_container_clash_smudges_bare_paper_not_enveloped_and_recovers(self) -> None:
        self._introduce("bag_clash", "帆布挎包", "everyday", "home_staging_corner", capacity_slots=6)
        self._introduce(
            "hot_yam", "刚出炉烤红薯", "prepared_food", "bag_clash",
            thermal="hot", portions=1,
        )
        self._introduce(
            "cold_soda", "冰镇汽水", "drink", "bag_clash",
            thermal="cold", portions=1,
        )
        self._introduce(
            "bare_receipt", "超市小票", "paper", "bag_clash",
            paper_like=True, inscribed_text_cn="烤红薯和苏打水共十八元",
        )
        # Paper inside a separate sleeve/envelope packed into the same bag does NOT share direct parent_id.
        self._introduce(
            "paper_sleeve", "厚纸信封", "everyday", "home_staging_corner",
            capacity_slots=1,
        )
        self._introduce(
            "shielded_ticket", "信封里的车票", "paper", "paper_sleeve",
            paper_like=True, inscribed_text_cn="海港电车往返票",
        )
        self._act({
            "intent_cn": "把装好车票的信封放进帆布包",
            "steps": [{
                "op": "PACK_FOR_OUTING",
                "carrier_id": "bag_clash",
                "item_ids": ["paper_sleeve"],
                "auto_create_carrier": False,
            }],
        }, now=T0)
        self.assertEqual(self._obj("paper_sleeve")["parent_id"], "bag_clash")
        self.assertEqual(self._obj("shielded_ticket")["parent_id"], "paper_sleeve")

        # Second bag testing frozen + hot clash as well.
        self._introduce("bag_frozen", "保温手提袋", "everyday", "kitchen_counter", capacity_slots=4)
        self._introduce("hot_tea_flask", "烫手玉米汤", "drink", "bag_frozen", thermal="hot")
        self._introduce("frozen_pack", "冻柠檬冰袋", "everyday", "bag_frozen", thermal="frozen")

        # Open dining_table (a zone, NOT an object container) must NOT trigger bag clash.
        self._introduce("table_hot", "桌上热粥", "prepared_food", "dining_table", thermal="hot")
        self._introduce("table_cold", "桌上冰橙汁", "drink", "dining_table", thermal="cold")
        self._introduce(
            "table_note", "桌上小票", "paper", "dining_table",
            paper_like=True, inscribed_text_cn="桌面干燥小票",
        )

        # At +10m (< 15m): no clash yet.
        self.assertEqual(self._obj("hot_yam", now=_at(10))["thermal"], "hot")
        self.assertEqual(self._obj("cold_soda", now=_at(10))["thermal"], "cold")
        self.assertEqual(self._obj("bare_receipt", now=_at(10))["moisture"], "dry")
        self.assertEqual(self._obj("bare_receipt", now=_at(10))["note_legibility"], "clear")

        # At +15m: zero-write GET projects clash cleanly without writing disk.
        before_get = _snapshot(self.root)
        self.assertEqual(self._obj("hot_yam", now=_at(15))["thermal"], "warm")
        self.assertEqual(self._obj("cold_soda", now=_at(15))["thermal"], "cool")
        self.assertEqual(self._obj("cold_soda", now=_at(15))["moisture"], "damp")
        self.assertEqual(self._obj("bare_receipt", now=_at(15))["moisture"], "damp")
        self.assertEqual(self._obj("bare_receipt", now=_at(15))["note_legibility"], "smudged")
        self.assertEqual(self._obj("shielded_ticket", now=_at(15))["moisture"], "dry")
        self.assertEqual(self._obj("shielded_ticket", now=_at(15))["note_legibility"], "clear")
        self.assertEqual(self._obj("frozen_pack", now=_at(15))["thermal"], "cool")
        self.assertEqual(self._obj("frozen_pack", now=_at(15))["moisture"], "damp")
        self.assertEqual(self._obj("hot_tea_flask", now=_at(15))["thermal"], "warm")
        # Open table zone unaffected by container clash.
        self.assertEqual(self._obj("table_hot", now=_at(15))["thermal"], "hot")
        self.assertEqual(self._obj("table_cold", now=_at(15))["thermal"], "cold")
        self.assertEqual(self._obj("table_note", now=_at(15))["moisture"], "dry")
        self.assertEqual(_snapshot(self.root), before_get, "GET must remain 100% zero-write")

        # Persist at +15m, then air-dry after +140m (125m >= 120m): receipt restores clear!
        counts = engine.settle_matter_physics(self.root, now_iso=_at(15))
        self.assertGreaterEqual(counts["settled_items"], 5)
        self.assertEqual(self._obj("bare_receipt", now=_at(15))["note_legibility"], "smudged")

        engine.settle_matter_physics(self.root, now_iso=_at(140))
        self.assertEqual(self._obj("bare_receipt", now=_at(140))["moisture"], "dry")
        self.assertEqual(self._obj("bare_receipt", now=_at(140))["note_legibility"], "clear")
        self.assertEqual(self._obj("shielded_ticket", now=_at(140))["note_legibility"], "clear")

    # -- 4. Window Breeze Page Flip & Universal Paperweight --------------

    def test_04_window_breeze_page_flip_and_universal_paperweight(self) -> None:
        self._add_zones([("window_side", "窗边"), ("window_sill", "窗台")])
        microzone.adjust_microzone_comfort(
            self.root, {"window_state": "open"}, actor_side="subject", now_iso=T0
        )

        # Open book with NOTE_ASSOCIATION reading_mark at window_side (unweighted).
        self._introduce(
            "book_open_free", "窗边摊开的诗集", "paper", "window_side",
            paper_like=True, open_state="open", capacity_slots=1,
        )
        self._act({
            "intent_cn": "记下当前读到的页码",
            "steps": [{
                "op": "NOTE_ASSOCIATION",
                "target_id": "book_open_free",
                "text": "读到海风那首",
                "bookmark_page": 37,
                "revisit_offset": -1,
            }],
        }, now=T0)

        # Make room on home_desk (default starts with 4/4 items) for an open book.
        self._act({
            "intent_cn": "把勾线笔移到暂放角腾出书桌空位",
            "steps": [{
                "op": "PLACE_OR_MOVE",
                "object_id": "pen_01",
                "target_parent_id": "home_staging_corner",
            }],
        }, now=T0)

        # Open book with direct reading_mark["page"] on home_desk (unweighted).
        self._introduce(
            "book_desk_free", "书桌摊开的画册", "paper", "home_desk",
            paper_like=True, open_state="open",
        )
        state = engine._read_state_zero_write(self.root)
        state["matter_objects"]["book_desk_free"]["reading_mark"] = {
            "page": 42,
            "understood": False,
            "at": T0,
        }
        engine._atomic_write_state(self.root, state)

        # Control 1: closed book at window_side -> must NOT flip.
        self._introduce(
            "book_closed", "合上的旧日记", "paper", "window_side",
            paper_like=True, open_state="closed",
        )
        self._act({
            "intent_cn": "记页码",
            "steps": [{
                "op": "NOTE_ASSOCIATION",
                "target_id": "book_closed",
                "text": "先合上放着",
                "bookmark_page": 18,
            }],
        }, now=T0)

        # Control 2: open book with tucked_in bookmark -> must NOT flip.
        self._introduce(
            "book_bookmarked", "夹着书签的散文集", "paper", "window_side",
            paper_like=True, open_state="open", capacity_slots=1,
        )
        self._act({
            "intent_cn": "记页码并夹进银杏书签",
            "steps": [
                {
                    "op": "NOTE_ASSOCIATION",
                    "target_id": "book_bookmarked",
                    "text": "夹好书签",
                    "bookmark_page": 55,
                },
                {
                    "op": "INTRODUCE_ITEM",
                    "object_id": "ginkgo_bookmark",
                    "label_cn": "银杏叶书签",
                    "item_kind": "keepsake",
                    "target_parent_id": "book_bookmarked",
                    "placement_relation": "tucked_in",
                    "anchor_page": 55,
                },
            ],
        }, now=T0)

        # Control 3: universal paperweights via pattern="stack" (sea glass, ceramic mug, scissors).
        paperweights = [
            ("book_w_glass", "weight_seaglass", "浅青磨砂海玻璃", "keepsake", 21),
            ("book_w_mug", "weight_mug", "空陶瓷马克杯", "vessel", 64),
            ("book_w_scissors", "weight_scissors", "手工裁纸剪刀", "tool", 88),
        ]
        for book_id, w_id, w_label, w_kind, start_page in paperweights:
            self._introduce(
                book_id, f"被{w_label}压住的书", "paper", "window_sill",
                paper_like=True, open_state="open",
            )
            self._introduce(w_id, w_label, w_kind, "window_sill")
            self._act({
                "intent_cn": f"用{w_label}压住书页",
                "steps": [
                    {
                        "op": "NOTE_ASSOCIATION",
                        "target_id": book_id,
                        "text": "压好书页防风",
                        "bookmark_page": start_page,
                    },
                    {
                        "op": "ARRANGE_OBJECTS",
                        "zone_or_carrier_id": "window_sill",
                        "member_ids": [book_id, w_id],
                        "pattern": "stack",
                    },
                ],
            }, now=T0)

        # At +3m (< 5m): nothing flips yet.
        self.assertEqual(self._obj("book_open_free", now=_at(3))["reading_mark"]["bookmark_page"], 37)
        self.assertEqual(self._obj("book_desk_free", now=_at(3))["reading_mark"]["page"], 42)

        # At +5m: unweighted open books flip deterministically by +3..+8 pages; understood stays False.
        before_get = _snapshot(self.root)
        view_free_a = self._obj("book_open_free", now=_at(5))["reading_mark"]
        view_free_b = self._obj("book_open_free", now=_at(5))["reading_mark"]
        self.assertEqual(view_free_a, view_free_b, "breeze flip must be deterministic")
        self.assertEqual(_snapshot(self.root), before_get, "GET must be zero-write")

        delta_1 = view_free_a["page"] - 37
        self.assertGreaterEqual(delta_1, 3)
        self.assertLessEqual(delta_1, 8)
        self.assertEqual(view_free_a["bookmark_page"], view_free_a["page"])
        self.assertIs(view_free_a["understood"], False)

        desk_mark = self._obj("book_desk_free", now=_at(5))["reading_mark"]
        delta_2 = desk_mark["page"] - 42
        self.assertGreaterEqual(delta_2, 3)
        self.assertLessEqual(delta_2, 8)
        self.assertIs(desk_mark["understood"], False)

        # Persist at +5m and confirm same-minute repeat guard (last_breeze_flip_at prevents re-flip).
        engine.settle_matter_physics(self.root, now_iso=_at(5))
        persisted_page = self._obj("book_open_free", now=_at(5))["reading_mark"]["page"]
        self.assertEqual(persisted_page, view_free_a["page"])
        engine.settle_matter_physics(self.root, now_iso=_at(5))
        self.assertEqual(self._obj("book_open_free", now=_at(5))["reading_mark"]["page"], persisted_page)
        self.assertEqual(self._obj("book_open_free", now=_at(8))["reading_mark"]["page"], persisted_page)

        # Closed book, tucked bookmark, and all three universal paperweights did NOT move a single page!
        self.assertEqual(self._obj("book_closed", now=_at(10))["reading_mark"]["bookmark_page"], 18)
        self.assertEqual(self._obj("book_bookmarked", now=_at(10))["reading_mark"]["bookmark_page"], 55)
        for book_id, _, _, _, start_page in paperweights:
            self.assertEqual(
                self._obj(book_id, now=_at(10))["reading_mark"]["bookmark_page"],
                start_page,
                f"paperweight stack must block breeze flip on {book_id}",
            )

        # Removing the sea glass paperweight allows breeze to flip pages after >= 5m.
        self._act({
            "intent_cn": "拿走压在书上的海玻璃",
            "steps": [{"op": "TAKE_OBJECT", "object_id": "weight_seaglass"}],
        }, now=_at(10))
        self.assertEqual(self._obj("book_w_glass", now=_at(13))["reading_mark"]["bookmark_page"], 21)
        unweighted_mark = self._obj("book_w_glass", now=_at(16))["reading_mark"]
        self.assertGreaterEqual(unweighted_mark["page"] - 21, 3)
        self.assertLessEqual(unweighted_mark["page"] - 21, 8)
        self.assertIs(unweighted_mark["understood"], False)

    # -- 5. Hot Clean Mug Mini-Iron (>= 10m) -----------------------------

    def test_05_hot_clean_mug_mini_iron_clean_soiled_and_wet_smudge(self) -> None:
        self._add_zones([("iron_table", "手作长桌")])

        # A) Clean hot mug stacked on dry folded postcard -> neat after >= 10m.
        self._introduce(
            "mug_clean_hot", "干净滚烫马克杯", "vessel", "iron_table",
            thermal="hot", cleanliness="clean", capacity_slots=1,
        )
        self._introduce(
            "postcard_folded", "折痕明信片", "paper", "iron_table",
            paper_like=True, posture_tag="folded", moisture="dry",
            inscribed_text_cn="晴天海港旧明信片",
        )
        self._act({
            "intent_cn": "拿干净热马克杯压住干明信片",
            "steps": [{
                "op": "ARRANGE_OBJECTS",
                "zone_or_carrier_id": "iron_table",
                "member_ids": ["postcard_folded", "mug_clean_hot"],
                "pattern": "stack",
            }],
        }, now=T0)

        # B) Room-temp clean vessel holding a hot drink child -> also irons folded ticket.
        self._introduce(
            "mug_with_hot_tea", "装热茶的白杯", "vessel", "dining_table",
            thermal="room", cleanliness="clean", capacity_slots=1,
        )
        self._introduce(
            "hot_oolong", "刚泡的热乌龙茶", "drink", "mug_with_hot_tea",
            thermal="hot",
        )
        self._introduce(
            "tram_ticket", "折痕电车票", "paper", "dining_table",
            paper_like=True, posture_tag="folded", moisture="dry",
        )
        self._act({
            "intent_cn": "拿刚泡热茶的杯子压平电车票",
            "steps": [{
                "op": "ARRANGE_OBJECTS",
                "zone_or_carrier_id": "dining_table",
                "member_ids": ["tram_ticket", "mug_with_hot_tea"],
                "pattern": "stack",
            }],
        }, now=T0)

        # C) Soiled hot mug on dry folded card -> stains paper (cleanliness="soiled").
        self._introduce(
            "mug_soiled_hot", "杯底脏的滚烫杯", "vessel", "kitchen_counter",
            thermal="hot", cleanliness="soiled", capacity_slots=1,
        )
        self._introduce(
            "card_to_stain", "白卡明信片", "paper", "kitchen_counter",
            paper_like=True, posture_tag="folded", moisture="dry",
        )
        self._act({
            "intent_cn": "拿脏热杯压在纸片上",
            "steps": [{
                "op": "ARRANGE_OBJECTS",
                "zone_or_carrier_id": "kitchen_counter",
                "member_ids": ["card_to_stain", "mug_soiled_hot"],
                "pattern": "stack",
            }],
        }, now=T0)

        # D) Clean hot mug on wet inscribed paper -> heat_smudged=True (smudged even after drying).
        self._introduce(
            "mug_hot_wet_test", "干净滚烫茶杯", "vessel", "home_staging_corner",
            thermal="hot", cleanliness="clean", capacity_slots=1,
        )
        self._introduce(
            "wet_inscribed_card", "未干透的手写纸", "paper", "home_staging_corner",
            paper_like=True, posture_tag="folded", moisture="damp",
            inscribed_text_cn="未干透的钢笔字",
        )
        self._introduce(
            "wet_blank_card", "未干透的空白纸", "paper", "home_staging_corner",
            paper_like=True, posture_tag="folded", moisture="damp",
        )
        self._act({
            "intent_cn": "热杯压在还没干透的纸上",
            "steps": [{
                "op": "ARRANGE_OBJECTS",
                "zone_or_carrier_id": "home_staging_corner",
                "member_ids": ["wet_inscribed_card", "wet_blank_card", "mug_hot_wet_test"],
                "pattern": "stack",
            }],
        }, now=T0)

        # E) Cold/room mug on folded paper -> must stay folded.
        self._introduce(
            "mug_room_ctrl", "凉透的空杯", "vessel", "iron_table",
            thermal="room", cleanliness="clean", capacity_slots=1,
        )
        self._introduce(
            "card_cold_ctrl", "凉杯压着的纸", "paper", "iron_table",
            paper_like=True, posture_tag="folded", moisture="dry",
        )
        self._act({
            "intent_cn": "拿凉杯压着纸",
            "steps": [{
                "op": "ARRANGE_OBJECTS",
                "zone_or_carrier_id": "iron_table",
                "member_ids": ["card_cold_ctrl", "mug_room_ctrl"],
                "pattern": "stack",
            }],
        }, now=T0)

        # At +8m (< 10m): none of the mini-iron reactions have fired yet.
        self.assertEqual(self._obj("postcard_folded", now=_at(8))["posture_tag"], "folded")
        self.assertEqual(self._obj("card_to_stain", now=_at(8))["cleanliness"], "clean")
        self.assertFalse(self._obj("wet_inscribed_card", now=_at(8)).get("heat_smudged"))

        # At +12m (>= 10m): all three branches fire honestly.
        engine.settle_matter_physics(self.root, now_iso=_at(12))

        neat_card = self._obj("postcard_folded", now=_at(12))
        self.assertEqual(neat_card["posture_tag"], "neat")
        self.assertEqual(neat_card["cleanliness"], "clean")
        self.assertEqual(neat_card["note_legibility"], "clear")

        self.assertEqual(self._obj("tram_ticket", now=_at(12))["posture_tag"], "neat")

        stained = self._obj("card_to_stain", now=_at(12))
        self.assertEqual(stained["cleanliness"], "soiled")
        self.assertEqual(stained["posture_tag"], "folded")

        heat_smudged = self._obj("wet_inscribed_card", now=_at(12))
        self.assertTrue(heat_smudged.get("heat_smudged"))
        self.assertEqual(heat_smudged["note_legibility"], "smudged")

        # Uninscribed heat-smudged paper still reports note_legibility=None!
        blank_smudged = self._obj("wet_blank_card", now=_at(12))
        self.assertTrue(blank_smudged.get("heat_smudged"))
        self.assertIsNone(blank_smudged["note_legibility"])

        # Cold mug control stays folded.
        self.assertEqual(self._obj("card_cold_ctrl", now=_at(12))["posture_tag"], "folded")

        # Even after 150m air-drying, heat_smudged inscribed paper remains smudged.
        engine.settle_matter_physics(self.root, now_iso=_at(150))
        dried_heat = self._obj("wet_inscribed_card", now=_at(150))
        self.assertEqual(dried_heat["moisture"], "dry")
        self.assertEqual(dried_heat["note_legibility"], "smudged")

    # -- 6. Crumpled Flyer Shoe/Bag Dehumidifier (>= 90m) ----------------

    def test_06_crumpled_flyer_dehumidifier_conserves_moisture_at_90m(self) -> None:
        self._add_zones([("home_entrance", "玄关")])

        # Experimental arm: wet cloth shoe + dry folded old flyer inside.
        self._introduce(
            "wet_shoe_01", "踩湿的布鞋", "everyday", "home_entrance",
            capacity_slots=2, moisture="wet",
        )
        self._introduce(
            "flyer_ball_01", "揉成团的旧传单", "paper", "wet_shoe_01",
            paper_like=True, posture_tag="folded", moisture="dry",
        )

        # Control 1: empty wet shoe -> still wet at 95m (needs 120m to air dry).
        self._introduce(
            "wet_shoe_ctrl", "空置湿布鞋", "everyday", "home_entrance",
            capacity_slots=2, moisture="wet",
        )

        # Control 2: wet bag holding a FLAT (neat, not folded) flyer -> no absorption at 95m.
        self._introduce(
            "wet_bag_flat", "湿帆布袋", "everyday", "home_entrance",
            capacity_slots=2, moisture="wet",
        )
        self._introduce(
            "flat_flyer", "平铺旧传单", "paper", "wet_bag_flat",
            paper_like=True, posture_tag="neat", moisture="dry",
        )

        # Conservation test: damp bag with TWO dry folded flyers -> only ONE absorbs moisture.
        self._introduce(
            "damp_bag_two", "潮湿帆布包", "everyday", "home_entrance",
            capacity_slots=3, moisture="damp",
        )
        self._introduce(
            "flyer_a", "纸团甲", "paper", "damp_bag_two",
            paper_like=True, posture_tag="folded", moisture="dry",
        )
        self._introduce(
            "flyer_b", "纸团乙", "paper", "damp_bag_two",
            paper_like=True, posture_tag="folded", moisture="dry",
        )

        # At +80m (< 90m): nothing swapped yet.
        self.assertEqual(self._obj("wet_shoe_01", now=_at(80))["moisture"], "wet")
        self.assertEqual(self._obj("flyer_ball_01", now=_at(80))["moisture"], "dry")

        # At +95m (90 <= 95 < 120): zero-write GET projects exact moisture conservation.
        before_get = _snapshot(self.root)
        self.assertEqual(self._obj("wet_shoe_01", now=_at(95))["moisture"], "dry")
        self.assertEqual(self._obj("flyer_ball_01", now=_at(95))["moisture"], "wet")
        self.assertEqual(self._obj("wet_shoe_ctrl", now=_at(95))["moisture"], "wet")
        self.assertEqual(self._obj("wet_bag_flat", now=_at(95))["moisture"], "wet")
        self.assertEqual(self._obj("flat_flyer", now=_at(95))["moisture"], "dry")
        self.assertEqual(self._obj("damp_bag_two", now=_at(95))["moisture"], "dry")
        self.assertEqual(self._obj("flyer_a", now=_at(95))["moisture"], "wet")
        self.assertEqual(self._obj("flyer_b", now=_at(95))["moisture"], "dry")
        self.assertEqual(_snapshot(self.root), before_get, "GET must be zero-write")

        # Persist via settle_matter_physics and verify durable state.
        counts = engine.settle_matter_physics(self.root, now_iso=_at(95))
        self.assertGreaterEqual(counts["dried"], 2)
        self.assertEqual(self._obj("wet_shoe_01", now=_at(95))["moisture"], "dry")
        self.assertEqual(self._obj("flyer_ball_01", now=_at(95))["moisture"], "wet")

    # -- 7. Snapshot Immutability & Note Legibility Regression Gate ------

    def test_07_settle_never_mutates_subject_last_seen_snapshot_and_legibility_gates(self) -> None:
        self._add_zones([("window_side", "窗边")])
        microzone.adjust_microzone_comfort(
            self.root, {"window_state": "open"}, actor_side="subject", now_iso=T0
        )

        self._introduce(
            "shared_book", "桌上诗集", "paper", "home_staging_corner",
            paper_like=True, open_state="open",
        )
        self._act({
            "intent_cn": "记下页码",
            "steps": [{
                "op": "NOTE_ASSOCIATION",
                "target_id": "shared_book",
                "text": "雨后读到这页",
                "bookmark_page": 30,
            }],
        }, now=T0)

        # Partner silently moves the open book to window_side, freezing subject_last_seen_snapshot.
        engine.partner_move_shared_object(
            self.root,
            {"object_id": "shared_book", "target_parent_id": "window_side"},
            now_iso=T0,
        )
        raw_before = engine._read_state_zero_write(self.root)["matter_objects"]["shared_book"]
        snap_before = copy.deepcopy(raw_before["subject_last_seen_snapshot"])
        self.assertIsNotNone(snap_before)
        self.assertEqual(snap_before["parent_id"], "home_staging_corner")
        self.assertEqual(snap_before["reading_mark"]["bookmark_page"], 30)

        # Settle in-memory via _project_state and durably via settle_matter_physics at +10m.
        projected = engine._project_state(
            engine._read_state_zero_write(self.root),
            engine._resolve_now(_at(10))[0],
            _at(10),
            root=self.root,
        )
        proj_book = projected["matter_objects"]["shared_book"]
        self.assertGreaterEqual(proj_book["reading_mark"]["page"] - 30, 3)
        self.assertEqual(
            proj_book["subject_last_seen_snapshot"],
            snap_before,
            "_project_state must never mutate subject_last_seen_snapshot",
        )

        # Subject view still sees frozen believed state (page 30 at home_staging_corner),
        # while partner God-view sees the real wind-flipped page at window_side.
        subj_book = self._obj("shared_book", actor_side="subject", now=_at(10))
        partner_book = self._obj("shared_book", actor_side="partner", now=_at(10))
        self.assertEqual(subj_book["parent_id"], "home_staging_corner")
        self.assertEqual(subj_book["reading_mark"]["bookmark_page"], 30)
        self.assertEqual(partner_book["parent_id"], "window_side")
        self.assertGreaterEqual(partner_book["reading_mark"]["page"] - 30, 3)

        engine.settle_matter_physics(self.root, now_iso=_at(10))
        raw_after = engine._read_state_zero_write(self.root)["matter_objects"]["shared_book"]
        self.assertEqual(
            raw_after["subject_last_seen_snapshot"],
            snap_before,
            "settle_matter_physics must never mutate subject_last_seen_snapshot",
        )

        # Regression gate on note_legibility: empty inscription -> None even if wet/heat_smudged.
        self.assertIsNone(engine.note_legibility({"paper_like": True, "moisture": "wet"}))
        self.assertIsNone(
            engine.note_legibility({"paper_like": True, "moisture": "dry", "heat_smudged": True})
        )
        self.assertEqual(
            engine.note_legibility(
                {"paper_like": True, "moisture": "dry", "inscribed_text_cn": "清晰字迹"}
            ),
            "clear",
        )
        self.assertEqual(
            engine.note_legibility(
                {"paper_like": True, "moisture": "damp", "inscribed_text_cn": "受潮字迹"}
            ),
            "smudged",
        )
        self.assertEqual(
            engine.note_legibility(
                {
                    "paper_like": True,
                    "moisture": "dry",
                    "heat_smudged": True,
                    "inscribed_text_cn": "烫晕字迹",
                }
            ),
            "smudged",
        )

    # -- 8. Sanctioned Messy Day: Forget Barrier & Symlink Fail-Closed + Hygiene --

    def test_08_sanctioned_messy_day_forget_barrier_symlink_fail_closed_and_hygiene(self) -> None:
        import os

        comfort_doc = {
            "schema_version": 1,
            "revision": 1,
            "updated_at": "2026-11-25T10:00:00+08:00",
            "sanctioned_messy_date": "2026-11-25",
            "sanctioned_messy_note_cn": "今日私密允许桌面稍乱",
            "bedside_low_table_ready": True,
        }
        clean_root = self.root / "messy_clean"
        (clean_root / "phone").mkdir(parents=True, exist_ok=True)
        (clean_root / "phone" / "somatic_comfort.json").write_text(
            json.dumps(comfort_doc, ensure_ascii=False) + "\n", encoding="utf-8"
        )

        # Baseline clean root works as expected (zero-write)
        before_clean = _snapshot(clean_root)
        ok_info = engine._read_sanctioned_messy_day_zero_write(clean_root, local_date="2026-11-25")
        self.assertTrue(ok_info["sanctioned_messy_day_active"])
        self.assertEqual(ok_info["sanctioned_messy_note_cn"], "今日私密允许桌面稍乱")
        self.assertEqual(_snapshot(clean_root), before_clean)

        # Corrupt Unified Forget Barrier state MUST fail CLOSED (no active=True, no note leak)
        gov_path = clean_root / "governance" / "v02_representation_lease_forget_state.json"
        gov_path.parent.mkdir(parents=True, exist_ok=True)
        gov_path.write_text("{corrupt-forget-barrier", encoding="utf-8")
        before_corrupt = _snapshot(clean_root)

        corrupt_info = engine._read_sanctioned_messy_day_zero_write(clean_root, local_date="2026-11-25")
        self.assertFalse(corrupt_info["sanctioned_messy_day_active"])
        self.assertEqual(corrupt_info.get("reason"), "FORGET_BARRIER_CLOSED")
        self.assertNotIn("sanctioned_messy_note_cn", corrupt_info)

        corrupt_tidy = engine.read_tidy_candidates_zero_write(clean_root, local_date="2026-11-25")
        self.assertFalse(corrupt_tidy["sanctioned_messy_day_active"])
        self.assertTrue(corrupt_tidy.get("fail_closed"))
        self.assertEqual(corrupt_tidy.get("reason"), "FORGET_BARRIER_CLOSED")
        self.assertEqual(corrupt_tidy["tidy_candidates"], [])
        self.assertEqual(_snapshot(clean_root), before_corrupt)

        # Active Forget Barrier hold MUST also fail CLOSED
        from components.life.scripts import v02_representation_lease_forget as rlf_mod
        gov_path.write_text(
            json.dumps(
                {
                    "schema": rlf_mod.SCHEMA_VERSION,
                    "revision": 1,
                    "holds": {
                        "hold_messy": {
                            "status": rlf_mod.CASE_HOLD_PENDING,
                            "read_blocked": True,
                            "scoped_source_ids": ["somatic_comfort"],
                        }
                    },
                    "sources": {},
                    "derivations": {},
                    "forget_cases": {},
                },
                ensure_ascii=False,
            )
            + "\n",
            encoding="utf-8",
        )
        hold_info = engine._read_sanctioned_messy_day_zero_write(clean_root, local_date="2026-11-25")
        self.assertFalse(hold_info["sanctioned_messy_day_active"])
        self.assertEqual(hold_info.get("reason"), "FORGET_BARRIER_CLOSED")
        self.assertNotIn("sanctioned_messy_note_cn", hold_info)

        # Symlink checks (root, phone dir, and somatic_comfort.json) MUST fail CLOSED
        if os.name == "posix" and hasattr(os, "symlink"):
            real_root = self.root / "messy_real"
            (real_root / "phone").mkdir(parents=True, exist_ok=True)
            (real_root / "phone" / "somatic_comfort.json").write_text(
                json.dumps(comfort_doc, ensure_ascii=False) + "\n", encoding="utf-8"
            )

            # 1) Symlinked root
            sym_root = self.root / "messy_sym_root"
            os.symlink(real_root, sym_root)
            sym_root_info = engine._read_sanctioned_messy_day_zero_write(sym_root, local_date="2026-11-25")
            self.assertFalse(sym_root_info["sanctioned_messy_day_active"])
            self.assertEqual(sym_root_info.get("reason"), "SYMLINK_BLOCKED")
            self.assertNotIn("sanctioned_messy_note_cn", sym_root_info)
            sym_root_tidy = engine.read_tidy_candidates_zero_write(sym_root, local_date="2026-11-25")
            self.assertFalse(sym_root_tidy["sanctioned_messy_day_active"])
            self.assertTrue(sym_root_tidy.get("fail_closed"))
            self.assertEqual(sym_root_tidy["tidy_candidates"], [])

            # 2) Symlinked phone dir
            sym_dir_root = self.root / "messy_sym_dir_root"
            sym_dir_root.mkdir(parents=True, exist_ok=True)
            os.symlink(real_root / "phone", sym_dir_root / "phone")
            sym_dir_info = engine._read_sanctioned_messy_day_zero_write(sym_dir_root, local_date="2026-11-25")
            self.assertFalse(sym_dir_info["sanctioned_messy_day_active"])
            self.assertEqual(sym_dir_info.get("reason"), "DIR_SYMLINK_BLOCKED")
            self.assertNotIn("sanctioned_messy_note_cn", sym_dir_info)

            # 3) Symlinked somatic_comfort.json file
            sym_file_root = self.root / "messy_sym_file_root"
            (sym_file_root / "phone").mkdir(parents=True, exist_ok=True)
            os.symlink(
                real_root / "phone" / "somatic_comfort.json",
                sym_file_root / "phone" / "somatic_comfort.json",
            )
            sym_file_info = engine._read_sanctioned_messy_day_zero_write(sym_file_root, local_date="2026-11-25")
            self.assertFalse(sym_file_info["sanctioned_messy_day_active"])
            self.assertEqual(sym_file_info.get("reason"), "SYMLINK_BLOCKED")
            self.assertNotIn("sanctioned_messy_note_cn", sym_file_info)

        # Escaped _MEAT_DIET_KEYWORDS: 0 raw CJK hits in source while exact runtime tuple preserved
        expected_kw = (
            "\u8089", "\u732a", "\u725b", "\u9e21", "\u9e2d", "\u7f8a", "\u9c7c",
            "\u867e", "\u87f9", "\u8d1d", "\u706b\u817f", "\u57f9\u6839",
            "\u9999\u80a0", "\u6392\u9aa8", "\u70b8\u732a\u6392",
            "\u8089\u677e", "\u6d77\u9c9c",
        )
        self.assertEqual(engine._MEAT_DIET_KEYWORDS, expected_kw)
        src_text = (ROOT / "components" / "world" / "scripts" / "v08_universal_matter.py").read_text(
            encoding="utf-8"
        )
        for kw in expected_kw:
            self.assertNotIn(kw, src_text, f"Raw meat/seafood term leaked in v08_universal_matter.py: {kw!r}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
