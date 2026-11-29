#!/usr/bin/env python3
"""Wave 55: multi-world theme/place bridge, public town memory, walk counter-spot,
regular thin-notebooks, non-coin town courtesies & non-omniscient NPC knowledge.

Covers Ch.69 (procedural biome theme + custom venue mapping + localized topology
names + canonical location-ID whitelist), Ch.101/103 (drifting booklet swap,
bulletin Day+3/Day+7, seasonal street props with 2-hop gating, walk counter-spot),
Ch.128/129 (npcs.json regular overlay, purchase taste observation, errand ->
town_courtesy -> matter / under-counter / repair side-effects, ``coin_reward == 0``)
and Ch.26 (NPC non-omniscience + ``declined_draining``), plus zero-write & hygiene.
"""

from __future__ import annotations

import hashlib
import inspect
import json
import os
import re
import sys
import tempfile
import unicodedata
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
_WORLD_SCRIPTS = REPO_ROOT / "components" / "world" / "scripts"
_LIFE_SCRIPTS = REPO_ROOT / "components" / "life" / "scripts"
for _p in (str(REPO_ROOT), str(_WORLD_SCRIPTS), str(_LIFE_SCRIPTS)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from components.world.scripts import instance_paths as ip  # noqa: E402
from components.world.scripts import v03_embodied_npc_ecology as ecology  # noqa: E402
from components.world.scripts import v05_living_town_engine as lt  # noqa: E402
from components.world.scripts import v05_town_livelihood as livelihood  # noqa: E402
from components.world.scripts import v08_universal_matter as matter  # noqa: E402
from components.world.scripts import world_open_storefront as sf  # noqa: E402

TZ8 = timezone(timedelta(hours=8))
T0 = datetime(2026, 11, 20, 10, 0, tzinfo=TZ8)
MARKET_SLUG = "\u0066\u0069\u0073\u0068_market"
RAW_NONVEG_CN = "\u9c7c"
RAW_NONVEG_EN = "\u0066\u0069\u0073\u0068"
PRONOUN_TOKENS = ("\u5979", "\u4ed6", "\u5343\u4ee3")

OWNED_FILES = (
    "components/world/scripts/instance_paths.py",
    "components/world/scripts/v05_living_town_engine.py",
    "components/world/scripts/world_open_storefront.py",
    "components/world/scripts/v05_town_livelihood.py",
    "components/world/scripts/v03_embodied_npc_ecology.py",
    "tests/test_w55_multiworld_town_courtesy_and_public_mem.py",
)


def _iso(dt: datetime) -> str:
    return dt.isoformat(timespec="seconds")


def _tree(root: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    for dirpath, dirnames, filenames in os.walk(root):
        for d in dirnames:
            out[os.path.relpath(os.path.join(dirpath, d), root) + "/"] = "dir"
        for f in filenames:
            full = os.path.join(dirpath, f)
            with open(full, "rb") as fh:
                out[os.path.relpath(full, root)] = hashlib.sha256(fh.read()).hexdigest()
    return out


def _write_json(path: Path, doc: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")


def _seed_package(root: Path, *, world: dict, locations: list[dict], npcs: list[dict] | None = None) -> Path:
    pkg = root / "world-package"
    _write_json(pkg / "world.json", world)
    _write_json(pkg / "topology.json", {"locations": locations})
    if npcs is not None:
        _write_json(pkg / "npcs.json", {"npcs": npcs})
    return pkg


class W55MultiworldTownCourtesyPublicMemoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="w55-town-")
        self.tmp = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _root(self, name: str) -> Path:
        root = self.tmp / name
        root.mkdir()
        return root

    # ------------------------------------------------------------------
    # Ch.69 multi-world theme & place bridge
    # ------------------------------------------------------------------

    def test_01_procedural_biome_theme_resolution_and_short_forms(self) -> None:
        cases = {
            "foothill_valley": "mountain_town",
            "woodland_lakeside": "mountain_town",
            "harbor_coast": "coastal_town",
            "headland_slope": "coastal_town",
            "orchard_terrace": "rural_farming",
            "canal_town": "residential_town",
            "rail_junction": "residential_town",
            "highrise_ward": "urban_apartment",
            "unknown_biome": "residential_town",
        }
        for biome, expected in cases.items():
            root = self._root(f"biome_{biome}")
            _seed_package(root, world={"theme": "procedural", "biome_mix": [biome, "canal_waterway"]}, locations=[])
            before = _tree(root)
            self.assertEqual(ip.resolve_effective_world_theme(root), expected, biome)
            self.assertEqual(_tree(root), before)
        for short, long_form in (("coastal", "coastal_town"), ("mountain", "mountain_town"), ("rural", "rural_farming"), ("urban", "urban_apartment"), ("residential", "residential_town")):
            self.assertEqual(ip.effective_theme_from_world_doc({"theme": short}), long_form)
        empty = self._root("no_pkg")
        self.assertEqual(ip.resolve_effective_world_theme(empty), "")
        self.assertEqual(list(empty.iterdir()), [])

    def test_02_procedural_inland_world_keeps_localized_topology_names(self) -> None:
        root = self._root("inland")
        _seed_package(
            root,
            world={"theme": "procedural", "biome_mix": ["foothill_valley", "orchard_terrace"], "name": "翠岚谷"},
            locations=[
                {"location_id": "home", "kind": "home", "name": "溪谷木檐住处"},
                {"location_id": "tea_house", "kind": "cafe", "name": "溪声茶寮"},
                {"location_id": "atelier", "kind": "store", "name": "松影手作工坊"},
                {"location_id": "lakeside_pier", "kind": "public", "name": "镜湖木栈码头"},
                {"location_id": "shrine", "kind": "shrine", "name": "山腰小神社"},
            ],
        )
        ctx = lt._extract_world_context_zero_write(root, T0)
        self.assertEqual(ctx["theme"], "mountain")
        self.assertEqual(ctx["topology_by_id"]["tea_house"]["v05_spot_id"], "bakery_corner")
        self.assertEqual(ctx["topology_by_id"]["atelier"]["v05_spot_id"], "old_bookshop")
        self.assertEqual(ctx["topology_by_id"]["lakeside_pier"]["v05_spot_id"], "river_pier")
        self.assertEqual(ctx["topology_by_id"]["shrine"]["v05_spot_id"], "blank_grove")
        topo = ctx["topology_by_spot"]
        self.assertEqual(lt._spot_name_cn("mountain", "bakery_corner", topo), "溪声茶寮")
        self.assertEqual(lt._spot_name_cn("mountain", "river_pier", topo), "镜湖木栈码头")
        self.assertEqual(lt._spot_name_cn("mountain", "bakery_corner"), lt.THEME_SPOT_NAMES["mountain"]["bakery_corner"])
        before = _tree(root)
        snap = lt.read_living_town_snapshot(root, now_iso=_iso(T0))
        self.assertEqual(_tree(root), before)
        self.assertEqual(snap["world_context"]["theme"], "mountain")
        self.assertEqual(snap["ta_presence"]["location_name_cn"], "溪谷木檐住处")
        self.assertEqual(snap["llm_calls"], 0)
        sources = sf.resolve_world_sources(root, environment={})
        self.assertIsNotNone(sources)
        self.assertEqual(sources["effective_theme"], "mountain_town")
        self.assertEqual(sf.resolve_effective_theme_for_sources(sources, short=True), "mountain")
        self.assertEqual(sf.venue_spot_id_for("atelier", sources), "old_bookshop")
        self.assertEqual(_tree(root), before)

    def test_03_custom_venues_never_default_to_home(self) -> None:
        venues = (
            "tea_house", "roastery", "atelier", "bathhouse", "farmers_market", "barn_store",
            "home_goods_store", "apothecary", "flower_shop", "craft_shop", "library", "shrine",
            "lakeside_pier", "spring_pavilion",
        )
        for venue in venues:
            mapped = ip.map_world_place_to_slices(venue)
            self.assertNotEqual(mapped["v05_spot_id"], "home", venue)
            self.assertIn(mapped["v05_spot_id"], lt.VALID_SPOT_IDS, venue)
        self.assertEqual(ip.map_world_place_to_slices("bathhouse")["v05_spot_id"], "coin_laundromat")
        self.assertTrue(ip.map_world_place_to_slices("spring_pavilion")["is_outdoor"])
        self.assertEqual(ip.map_world_place_to_slices("venue_q7", topology_kind="cafe")["v05_spot_id"], "bakery_corner")
        park = ip.map_world_place_to_slices("venue_q8", topology_kind="park")
        self.assertEqual(park["v05_spot_id"], "hillside_overlook")
        self.assertTrue(park["is_outdoor"])
        self.assertEqual(ip.map_world_place_to_slices("venue_q9")["v05_spot_id"], "home")
        root = self._root("kind_root")
        _seed_package(root, world={"theme": "coastal"}, locations=[{"location_id": "venue_q9", "kind": "library", "name": "潮声图书室"}])
        before = _tree(root)
        via_root = ip.map_world_place_to_slices("venue_q9", root=root)
        self.assertEqual(via_root["v05_spot_id"], "old_bookshop")
        self.assertEqual(via_root["topology_kind"], "library")
        self.assertEqual(_tree(root), before)
        legacy = ip.map_world_place_to_slices("home", "bedroom")
        self.assertEqual((legacy["v05_spot_id"], legacy["v08_spot_id"]), ("home", "window_side"))

    def test_04_market_slug_whitelist_keeps_nonveg_food_blocked(self) -> None:
        for checker in (lt._contains_meat_or_seafood, sf._contains_non_veg_text):
            self.assertFalse(checker(MARKET_SLUG))
            self.assertFalse(checker(f"shop_item:{MARKET_SLUG}:food:ab12cd34"))
            self.assertFalse(checker(f"shop_slot:{MARKET_SLUG}:drink:budget"))
            self.assertFalse(checker(f"在{MARKET_SLUG}买的热豆乳"))
            self.assertTrue(checker(f"烤{RAW_NONVEG_CN}串"))
            self.assertTrue(checker(f"{RAW_NONVEG_EN} soup"))
            self.assertTrue(checker(f"{MARKET_SLUG} {RAW_NONVEG_EN} cake"))
        ok, cleaned = sf.validate_item_meta(
            {
                "name": "热豆乳",
                "category": "drink",
                "price_tier": "budget",
                "store_id": MARKET_SLUG,
                "catalog_item_id": f"shop_slot:{MARKET_SLUG}:drink:budget",
                "taste_note_cn": f"{MARKET_SLUG}门口的温热豆香",
            }
        )
        self.assertTrue(ok)
        self.assertEqual(cleaned["store_id"], MARKET_SLUG)
        bad_ok, _ = sf.validate_item_meta(
            {"name": "热汤", "category": "food", "price_tier": "budget", "taste_note_cn": f"鲜{RAW_NONVEG_CN}汤底"}
        )
        self.assertFalse(bad_ok)
        root = self._root("slug_town")
        pick = lt.pick_up_on_way_home(root, spot_id=MARKET_SLUG, item_label_cn="热豆浆", quantity=1, now_iso=_iso(T0))
        self.assertTrue(pick["ok"])
        claim = lt.claim_or_relay_town_errand(
            root, op="claim", errand_id=f"err_{MARKET_SLUG}_crate", note_cn="帮忙搬一箱青菜", now_iso=_iso(T0)
        )
        self.assertEqual(claim["status"], "claimed")
        self.assertEqual(claim["coin_reward"], 0)
        with self.assertRaises(lt.V05LivingTownError) as err:
            lt.pick_up_on_way_home(root, spot_id=MARKET_SLUG, item_label_cn=f"烤{RAW_NONVEG_CN}", quantity=1, now_iso=_iso(T0))
        self.assertEqual(err.exception.reason_code, "NON_VEGETARIAN_ITEM")

    # ------------------------------------------------------------------
    # Ch.101 public town memory
    # ------------------------------------------------------------------

    def test_05_bookbox_swap_bulletin_progress_and_seasonal_props(self) -> None:
        root = self._root("public_mem")
        left = lt.leave_drifting_book(
            root, book_title="雨天读的旧诗集", slip_note_cn="第七页夹了一片银杏叶", now_iso=_iso(T0)
        )
        book_id = left["book"]["book_id"]
        lt.post_bulletin_followup(root, title_cn="寻找蓝色帆布伞", followup_cn="伞柄缠着白色布条", now_iso=_iso(T0))

        p1 = lt.advance_town_pulse(root, now_iso=_iso(T0 + timedelta(days=1)))
        self.assertNotIn(book_id, [s["book_id"] for s in p1["bookbox_swaps"]])
        snap1 = lt.read_living_town_snapshot(root, now_iso=_iso(T0 + timedelta(days=1)))
        mine = next(b for b in snap1["drifting_bookbox"] if b["book_id"] == book_id)
        self.assertEqual(mine["book_title"], "雨天读的旧诗集")

        p2 = lt.advance_town_pulse(root, now_iso=_iso(T0 + timedelta(days=2, minutes=1)))
        swap = next(s for s in p2["bookbox_swaps"] if s["book_id"] == book_id)
        idx = lt._deterministic_seed(f"coastal_default|{book_id}|0") % len(lt.TOWN_BOOKLET_POOL)
        if lt.TOWN_BOOKLET_POOL[idx]["book_title"] == "雨天读的旧诗集":
            idx = (idx + 1) % len(lt.TOWN_BOOKLET_POOL)
        self.assertEqual(swap["book_title"], lt.TOWN_BOOKLET_POOL[idx]["book_title"])
        self.assertEqual(swap["excerpt_cn"], lt.TOWN_BOOKLET_POOL[idx]["excerpt_cn"])
        self.assertEqual(swap["swapped_from_title"], "雨天读的旧诗集")
        self.assertEqual(swap["prior_margin_note_cn"], "第七页夹了一片银杏叶")
        self.assertEqual(p2["llm_calls"], 0)

        notice_of = lambda snap: next(n for n in snap["bulletin_followups"] if n["title_cn"] == "寻找蓝色帆布伞")  # noqa: E731
        snap2 = lt.read_living_town_snapshot(root, now_iso=_iso(T0 + timedelta(days=2, minutes=2)))
        self.assertFalse(notice_of(snap2).get("day3_progress_note_cn"))
        lt.advance_town_pulse(root, now_iso=_iso(T0 + timedelta(days=3, minutes=1)))
        snap3 = lt.read_living_town_snapshot(root, now_iso=_iso(T0 + timedelta(days=3, minutes=2)))
        n3 = notice_of(snap3)
        self.assertEqual(n3["progress_stage"], "day3_progress")
        self.assertIn("寻找蓝色帆布伞", n3["day3_progress_note_cn"])
        self.assertFalse(n3.get("archived"))
        lt.advance_town_pulse(root, now_iso=_iso(T0 + timedelta(days=7, minutes=1)))
        t7 = T0 + timedelta(days=7, minutes=2)
        before = _tree(root)
        snap7 = lt.read_living_town_snapshot(root, now_iso=_iso(t7))
        self.assertEqual(_tree(root), before)
        n7 = notice_of(snap7)
        self.assertTrue(n7["archived"])
        self.assertEqual(n7["progress_stage"], "archived")

        pm = snap7["public_memory"]
        self.assertTrue(pm["zero_write"])
        self.assertEqual(pm["observer_spot_id"], "home")
        booklet = next(b for b in pm["drifting_booklets"] if b["book_id"] == book_id)
        self.assertEqual(booklet["hops"], 2)
        self.assertTrue(booklet["detail_visible"])
        self.assertEqual(booklet["swap_count"], 2)
        self.assertEqual(booklet["swapped_from_title"], swap["book_title"])
        self.assertTrue(booklet["excerpt_cn"])
        thread = next(t for t in pm["bulletin_threads"] if t["title_cn"] == "寻找蓝色帆布伞")
        self.assertTrue(thread["archived"])
        expected_props = [
            lt.SEASONAL_STREET_PROPS[k]["name_cn"]
            for k in lt._seasonal_prop_keys(snap7["world_context"]["season"], t7.month)
        ]
        self.assertEqual([p["name_cn"] for p in pm["seasonal_street_props"]], expected_props)

        for season, month, name in (("summer", 6, "初夏玻璃风铃"), ("autumn", 10, "秋风布帘"), ("winter", 12, "岁末松枝窗贴")):
            proj = lt._project_public_memory_zero_write(
                {"drifting_bookbox": [], "bulletin_followups": []},
                {"theme": "coastal", "season": season, "month": month},
                observer_spot_id="home",
            )
            self.assertIn(name, [p["name_cn"] for p in proj["seasonal_street_props"]])

        far = lt._project_public_memory_zero_write(
            {
                "drifting_bookbox": [
                    {"book_id": "bk_far", "book_title": "远处的册子", "spot_id": "coin_laundromat", "status": "IN_BOX", "excerpt_cn": "细节"}
                ],
                "bulletin_followups": [],
            },
            {"theme": "coastal", "season": "winter", "month": 12},
            observer_spot_id="hillside_overlook",
        )
        far_book = far["drifting_booklets"][0]
        self.assertGreater(far_book["hops"], 2)
        self.assertFalse(far_book["detail_visible"])
        self.assertNotIn("excerpt_cn", far_book)
        far_prop = next(p for p in far["seasonal_street_props"] if p["name_cn"] == "岁末松枝窗贴")
        self.assertFalse(far_prop["detail_visible"])
        self.assertNotIn("detail_cn", far_prop)
        closed = lt._project_public_memory_zero_write(
            {"drifting_bookbox": [{"book_id": "x", "book_title": "y"}], "bulletin_followups": [{"notice_id": "n"}]},
            {"theme": "coastal", "season": "autumn", "month": 10},
            barrier={"fail_closed": True},
        )
        self.assertEqual(closed["drifting_booklets"], [])
        self.assertEqual(closed["bulletin_threads"], [])

    # ------------------------------------------------------------------
    # Ch.103 walk counter-spot
    # ------------------------------------------------------------------

    def test_06_invite_walk_counter_spot_on_fatigue_or_rain(self) -> None:
        root = self._root("walk_fatigue")
        res = lt.invite_walk_together(root, target_spot_id="hillside_overlook", ta_fatigue=0.7, now_iso=_iso(T0))
        self.assertFalse(res["accepted"])
        self.assertTrue(res["counter_compromise_proposed"])
        self.assertEqual(res["counter_spot_id"], "old_bookshop")
        self.assertEqual(res["counter_spot_name_cn"], lt.THEME_SPOT_NAMES["coastal"]["old_bookshop"])
        self.assertTrue(res["zero_write"])
        self.assertEqual(list(root.iterdir()), [])
        low = lt.invite_walk_together(root, target_spot_id="river_pier", ta_stamina=0.2, now_iso=_iso(T0))
        self.assertEqual((low["counter_reason"], low["counter_spot_id"]), ("low_stamina", "bakery_corner"))
        self.assertEqual(list(root.iterdir()), [])

        rainy = self._root("walk_rain")
        _write_json(rainy / "world" / "world_state.json", {"weather": "heavy_rain"})
        r_pier = lt.invite_walk_together(rainy, target_spot_id="river_pier", now_iso=_iso(T0))
        self.assertTrue(r_pier["counter_compromise_proposed"])
        self.assertEqual(r_pier["counter_reason"], "weather")
        r_shop = lt.invite_walk_together(rainy, target_spot_id="old_bookshop", now_iso=_iso(T0))
        self.assertTrue(r_shop["accepted"])
        self.assertNotIn("counter_compromise_proposed", r_shop)

        tired = self._root("walk_body")
        _write_json(tired / "world" / "world_state.json", {"weather": "clear", "body": {"fatigue": 0.8}})
        r_tired = lt.invite_walk_together(tired, target_spot_id="hillside_overlook", now_iso=_iso(T0))
        self.assertEqual(r_tired["counter_reason"], "fatigue")

        resting = self._root("walk_rest")
        lt.set_subject_town_state(resting, resting=True, now_iso=_iso(T0))
        r_rest = lt.invite_walk_together(resting, target_spot_id="hillside_overlook", ta_fatigue=0.9, now_iso=_iso(T0))
        self.assertEqual(r_rest["decline_reason"], "resting")
        self.assertEqual(r_rest["outcome"], "TA_PREFERS_SOLO_OR_REST")
        self.assertNotIn("counter_compromise_proposed", r_rest)

        fresh = self._root("walk_fresh")
        ok = lt.invite_walk_together(fresh, target_spot_id="hillside_overlook", now_iso=_iso(T0))
        self.assertTrue(ok["accepted"])

    # ------------------------------------------------------------------
    # Ch.26 non-omniscient NPC knowledge & declined_draining
    # ------------------------------------------------------------------

    def test_07_npc_non_omniscience_and_declined_draining(self) -> None:
        state = ecology.default_state()
        theme_info = {"theme": "coastal_town"}
        wed = "2026-11-11T14:00:00+08:00"
        heard = ecology.apply_record_npc_knowledge(
            state, theme_info=theme_info, npc_id="npc_coastal_bookstore", source_type="town_public_notice",
            epistemic_basis="firsthand_seen", hearsay_from="港町杂货邮亭", summary="听说南侧步道在补刷护栏", now_iso=wed,
        )["fact"]
        self.assertEqual(heard["epistemic_basis"], "secondhand_heard")
        self.assertTrue(heard["epistemic_downgraded"])
        rumor = ecology.apply_record_npc_knowledge(
            state, theme_info=theme_info, npc_id="npc_coastal_bookstore", source_type="town_public_notice",
            epistemic_basis="firsthand_seen", hearsay_sources=["茶铺", "邮亭"], summary="听说周末有旧书市", now_iso=wed,
        )["fact"]
        self.assertEqual(rumor["epistemic_basis"], "multi_source_rumor")
        with self.assertRaises(ecology.EmbodiedEcologyError) as other_venue:
            ecology.apply_record_npc_knowledge(
                state, theme_info=theme_info, npc_id="npc_coastal_bookstore", source_type="firsthand_encounter",
                epistemic_basis="firsthand_seen", event_venue_id="cafe", summary="看见茶铺在换招牌", now_iso=wed,
            )
        self.assertEqual(other_venue.exception.reason_code, "NPC_EPISTEMIC_OMNISCIENCE_FORBIDDEN")
        self.assertEqual(other_venue.exception.http_status, 409)
        with self.assertRaises(ecology.EmbodiedEcologyError) as closed_venue:
            ecology.apply_record_npc_knowledge(
                state, theme_info=theme_info, npc_id="npc_coastal_bookstore", source_type="town_public_notice",
                epistemic_basis="firsthand_seen", event_venue_id="bookstore", observed_at="2026-11-10T14:00:00+08:00",
                summary="周二店里有人来过", now_iso=wed,
            )
        self.assertEqual(closed_venue.exception.reason_code, "NPC_EPISTEMIC_OMNISCIENCE_FORBIDDEN")
        legit = ecology.apply_record_npc_knowledge(
            state, theme_info=theme_info, npc_id="npc_coastal_bookstore", source_type="firsthand_encounter",
            epistemic_basis="firsthand_seen", event_venue_id="bookstore", observed_at=wed,
            summary="亲眼看见店里在整理海图旧书", now_iso=wed,
        )["fact"]
        self.assertEqual(legit["epistemic_basis"], "firsthand_seen")
        self.assertEqual(legit["event_venue_id"], "bookstore")

        self.assertIn("declined_draining", ecology.NPC_COMMITMENT_OUTCOMES)
        prop = ecology.apply_propose_npc_commitment(
            state, theme_info=theme_info, npc_id="npc_coastal_bookstore",
            window_start_iso="2026-11-12T15:00:00+08:00", window_end_iso="2026-11-12T16:00:00+08:00",
            purpose="一起挑一本秋天的诗集", now_iso=wed,
        )["commitment"]
        done = ecology.apply_resolve_npc_commitment(
            state, commitment_id=prop["commitment_id"], outcome="declined_draining", fatigue=0.8, now_iso=wed
        )["commitment"]
        self.assertEqual(done["status"], "declined_draining")
        self.assertTrue(done["declined_politely"])
        self.assertEqual(done["affection_penalty"], 0)
        self.assertEqual(done["outcome_note"], ecology.DECLINED_DRAINING_DEFAULT_NOTE_CN)
        self.assertAlmostEqual(done["drained_fatigue"], 0.8)

    # ------------------------------------------------------------------
    # Ch.128/129 regulars, courtesies & side-effects
    # ------------------------------------------------------------------

    def test_08_errand_familiarity_grants_town_courtesy_with_side_effects(self) -> None:
        root = self._root("courtesy")
        matter.partner_bring_item(
            root, {"label_cn": "白瓷小碟", "item_kind": "vessel", "target_parent_id": "dining_table"}, now_iso=_iso(T0)
        )
        self.assertTrue(matter.state_path(root).is_file())

        r1 = lt.claim_or_relay_town_errand(root, op="complete", errand_id="errand_bookshop_lozenge", now_iso=_iso(T0))
        self.assertEqual(r1["coin_reward"], 0)
        tc1 = r1["town_courtesy"]
        self.assertTrue(tc1["granted"])
        self.assertEqual(tc1["courtesy_kind"], "under_counter_48h_book")
        self.assertEqual(tc1["familiarity_tier"], "regular")
        self.assertEqual(tc1["coin_reward"], 0)
        self.assertEqual(r1["favor_record"]["town_courtesy"]["target_id"], tc1["target_id"])
        snap = livelihood.read_town_livelihood_zero_write(root, now_iso=_iso(T0))
        slot = next(s for s in snap["under_counter_slots"] if s["courtesy_id"] == tc1["courtesy_id"])
        self.assertEqual(slot["status"], "held")
        self.assertTrue(slot["held_under_newspaper"])
        red = livelihood.grant_or_redeem_town_courtesy(
            root, op="redeem", target_id=tc1["target_id"], now_iso=_iso(T0 + timedelta(hours=3))
        )
        self.assertEqual(red["coin_reward"], 0)
        self.assertEqual(red["side_effect"]["slot"]["status"], "picked_up")

        r2 = lt.claim_or_relay_town_errand(root, op="complete", errand_id="errand_bookshop_twine", now_iso=_iso(T0 + timedelta(hours=4)))
        self.assertIsNone(r2["town_courtesy"])
        r3 = lt.claim_or_relay_town_errand(root, op="complete", errand_id="errand_bookshop_crate", now_iso=_iso(T0 + timedelta(hours=5)))
        self.assertTrue(r3["town_courtesy"]["granted"])
        self.assertEqual(r3["town_courtesy"]["familiarity_tier"], "close_regular")

        r_lin = lt.claim_or_relay_town_errand(root, op="complete", errand_id="err_bakery_flour", now_iso=_iso(T0 + timedelta(hours=6)))
        tc_lin = r_lin["town_courtesy"]
        self.assertEqual(tc_lin["regular_id"], "auntie_lin")
        self.assertEqual(tc_lin["courtesy_kind"], "drip_coffee_sample_pack")
        self.assertTrue(tc_lin["side_effect"]["registered"])
        obj = matter._read_state_zero_write(root)["matter_objects"][tc_lin["side_effect"]["object_id"]]
        self.assertEqual(obj["portions_total"], 3)
        self.assertEqual(obj["parent_id"], "home_staging_corner")

        r_chen = lt.claim_or_relay_town_errand(root, op="complete", errand_id="err_laund_towel", now_iso=_iso(T0 + timedelta(hours=7)))
        tc_chen = r_chen["town_courtesy"]
        self.assertEqual(tc_chen["courtesy_kind"], "free_lamp_umbrella_repair")
        self.assertEqual(tc_chen["side_effect"]["receipt"]["status"], "in_repair")
        self.assertTrue(tc_chen["side_effect"]["receipt"]["brass_corner_reinforced"])
        self.assertEqual(tc_chen["side_effect"]["receipt"]["fee_cents"], 0)
        back = livelihood.grant_or_redeem_town_courtesy(
            root, op="redeem", target_id=tc_chen["target_id"], now_iso=_iso(T0 + timedelta(days=1, hours=8))
        )
        self.assertEqual(back["side_effect"]["receipt"]["status"], "returned")
        snap2 = livelihood.read_town_livelihood_zero_write(root, now_iso=_iso(T0 + timedelta(days=2)))
        self.assertTrue(all(int(c.get("coin_reward") or 0) == 0 for c in snap2["town_courtesies"]))
        self.assertEqual(snap2["coin_reward_for_courtesies"], 0)

        bare = self._root("courtesy_bare")
        g = livelihood.grant_or_redeem_town_courtesy(bare, op="grant", courtesy_kind="drip_coffee_sample_pack", now_iso=_iso(T0))
        self.assertFalse(g["side_effect"]["registered"])
        self.assertEqual(g["side_effect"]["reason_code"], "MATTER_SPACE_ABSENT")
        self.assertFalse(matter.state_path(bare).exists())
        self.assertEqual(g["coin_reward"], 0)

    def test_09_npcs_json_overlay_and_purchase_taste_observation(self) -> None:
        root = self._root("overlay")
        _seed_package(
            root,
            world={"theme": "coastal"},
            locations=[
                {"location_id": "bakery", "kind": "store", "name": "晨光面包坊"},
                {"location_id": "school", "kind": "school", "name": "坡上学校"},
            ],
            npcs=[
                {"npc_id": "c_npc_bakery_01", "display_name": "汐见遥", "public_role": "石窑面包师傅", "home_base_area": "bakery", "age_classification": "adult"},
                {"npc_id": "c_npc_school_01", "display_name": "小林葵", "public_role": "美术社学生", "home_base_area": "school", "age_classification": "minor"},
            ],
        )
        empty_before = _tree(root)
        self.assertEqual(lt.regular_id_for_venue_zero_write(root, "bakery"), "auntie_lin")
        entry = sf._slot_shelf_entry(location_id="bakery", loc_name="晨光面包坊", category="food", price_tier="budget")
        no_town = sf.observe_regular_taste_on_purchase(root, entry | {"name": "核桃全麦面包"}, now_iso=_iso(T0))
        self.assertFalse(no_town["observed"])
        self.assertEqual(no_town["reason_code"], "TOWN_STATE_ABSENT")
        snap0 = lt.read_living_town_snapshot(root, now_iso=_iso(T0))
        self.assertEqual(_tree(root), empty_before)
        lin = next(r for r in snap0["regulars"] if r["regular_id"] == "auntie_lin")
        self.assertEqual(lin["name_cn"], "汐见遥")
        self.assertTrue(lin["world_overlay"])
        self.assertEqual(lin["venue_id"], "bakery")
        self.assertEqual(lin["venue_name_cn"], "晨光面包坊")
        zhou = next(r for r in snap0["regulars"] if r["regular_id"] == "uncle_zhou")
        self.assertEqual(zhou["name_cn"], lt.REGULAR_BY_ID["uncle_zhou"]["name_cn"])

        lt.set_subject_town_state(root, ta_location_id="home", now_iso=_iso(T0))
        plain, err = sf.customize_open_catalog_entry(entry, custom_item_name="核桃全麦面包")
        self.assertIsNone(err)
        self.assertNotIn("regular_taste_observation", plain)
        bought, err2 = sf.customize_open_catalog_entry(
            entry, custom_item_name="核桃全麦面包", day_root=root, now_iso=_iso(T0 + timedelta(minutes=5))
        )
        self.assertIsNone(err2)
        obs = bought["regular_taste_observation"]
        self.assertTrue(obs["observed"])
        self.assertEqual(obs["regular_id"], "auntie_lin")
        self.assertLessEqual(obs["taste_note_bytes"], 128)
        self.assertLessEqual(obs["thin_notebook_bytes"], 128)
        again, _ = sf.customize_open_catalog_entry(
            entry, custom_item_name="核桃全麦面包", day_root=root, now_iso=_iso(T0 + timedelta(minutes=9))
        )
        self.assertTrue(again["regular_taste_observation"]["learned"])
        snap1 = lt.read_living_town_snapshot(root, now_iso=_iso(T0 + timedelta(minutes=10)))
        lin1 = next(r for r in snap1["regulars"] if r["regular_id"] == "auntie_lin")
        self.assertIn(obs["taste_note_cn"], lin1["known_taste_notes"])
        self.assertEqual(lin1["thin_notebook"]["name_cn"], "汐见遥")
        self.assertLessEqual(lin1["thin_notebook"]["compact_notebook_bytes"], 128)
        nonveg = sf.observe_regular_taste_on_purchase(root, entry | {"name": f"烤{RAW_NONVEG_CN}饭"}, now_iso=_iso(T0))
        self.assertEqual(nonveg["reason_code"], "ITEM_NAME_NOT_ELIGIBLE")
        reading = sf.observe_regular_taste_on_purchase(root, entry | {"category": "reading"}, now_iso=_iso(T0))
        self.assertEqual(reading["reason_code"], "CATEGORY_NOT_TASTE_RELEVANT")

    # ------------------------------------------------------------------
    # Zero-write, symlink guards & hygiene
    # ------------------------------------------------------------------

    def test_10_zero_write_on_empty_roots_and_symlink_guards(self) -> None:
        root = self._root("empty")
        snap = lt.read_living_town_snapshot(root, now_iso=_iso(T0))
        self.assertEqual(snap["llm_calls"], 0)
        self.assertIn("public_memory", snap)
        self.assertIsNone(lt.regular_id_for_venue_zero_write(root, "unknown_place_zz"))
        ip.map_world_place_to_slices("tea_house", root=root)
        livelihood.read_town_livelihood_zero_write(root, now_iso=_iso(T0))
        self.assertEqual(list(root.iterdir()), [])

        real_pkg = self.tmp / "real_pkg"
        _write_json(real_pkg / "world.json", {"theme": "procedural", "biome_mix": ["foothill_valley"]})
        _write_json(real_pkg / "topology.json", {"locations": []})
        linked = self._root("linked")
        try:
            os.symlink(real_pkg, linked / "world-package")
        except (OSError, NotImplementedError):
            self.skipTest("symlinks unavailable")
        self.assertEqual(ip.resolve_effective_world_theme(linked), "")
        world_target = self.tmp / "world_target"
        world_target.mkdir()
        sym_root = self._root("sym_world")
        os.symlink(world_target, sym_root / "world")
        with self.assertRaises(livelihood.TownLivelihoodError) as sym_err:
            livelihood.grant_or_redeem_town_courtesy(sym_root, op="grant", courtesy_kind="under_counter_48h_book", now_iso=_iso(T0))
        self.assertEqual(sym_err.exception.reason_code, "UNSAFE_SYMLINK")
        self.assertEqual(list(world_target.iterdir()), [])

    def test_11_owned_files_utf8_lf_no_bom_no_emoji_and_new_code_hygiene(self) -> None:
        for rel in OWNED_FILES:
            raw = (REPO_ROOT / rel).read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), rel)
            self.assertNotIn(b"\r", raw, rel)
            text = raw.decode("utf-8")
            self.assertFalse(any(unicodedata.category(ch) == "So" for ch in text), rel)
        own_text = (REPO_ROOT / OWNED_FILES[-1]).read_text(encoding="utf-8")
        new_symbols = (
            ip.resolve_effective_world_theme, ip.effective_theme_from_world_doc, ip.map_world_place_to_slices,
            ip._slices_for_topology_kind, ip.read_topology_kind_zero_write, ip._locate_world_package_dir,
            lt.strip_canonical_location_ids, lt._spot_name_cn, lt._build_regular_overlays_zero_write,
            lt._effective_regular_bp, lt.regular_id_for_venue_zero_write, lt._swap_aged_bookbox_in_place,
            lt._advance_bulletin_followups_in_place, lt._project_public_memory_zero_write,
            lt._walk_counter_spot_proposal, lt._grant_errand_town_courtesy,
            sf.strip_canonical_location_ids, sf.observe_regular_taste_on_purchase,
            sf.resolve_effective_theme_for_sources, sf.venue_spot_id_for,
            livelihood._register_drip_pack_in_matter, livelihood._apply_courtesy_grant_side_effect,
            livelihood._apply_courtesy_redeem_side_effect,
        )
        sources = [inspect.getsource(fn) for fn in new_symbols] + [own_text]
        data_blobs = [
            json.dumps(lt.TOWN_BOOKLET_POOL, ensure_ascii=False),
            json.dumps(lt.SEASONAL_STREET_PROPS, ensure_ascii=False),
            json.dumps(lt.REGULAR_TOWN_COURTESY_PLAN, ensure_ascii=False),
            json.dumps(lt.BULLETIN_PROGRESS_NOTES_CN, ensure_ascii=False),
            ecology.DECLINED_DRAINING_DEFAULT_NOTE_CN,
        ]
        en_words = set(lt._FORBIDDEN_ENGLISH_MEAT_WORDS)
        for blob in sources + data_blobs:
            for tok in PRONOUN_TOKENS:
                self.assertNotIn(tok, blob)
            for tok in lt._FORBIDDEN_MEAT_SEAFOOD_TOKENS:
                self.assertNotIn(tok, blob)
        for blob in data_blobs:
            self.assertFalse(en_words & set(re.findall(r"[a-z]+", blob.lower())))
            self.assertFalse(lt._contains_meat_or_seafood(blob))


if __name__ == "__main__":
    unittest.main()
