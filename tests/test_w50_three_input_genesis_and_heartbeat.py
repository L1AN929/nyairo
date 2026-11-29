#!/usr/bin/env python3
"""Wave 50 verification: 3-input genesis, 3-ring map unlocks, calm gate, and heartbeat."""

from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import timedelta, timezone
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
for _p in (
    str(REPO_ROOT),
    str(REPO_ROOT / "components" / "life" / "scripts"),
    str(REPO_ROOT / "components" / "world" / "scripts"),
    str(REPO_ROOT / "scripts"),
):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from components.life.scripts import world_move_opportunity_source as move_src  # noqa: E402
from components.phone import adult_intimacy_view as aiv  # noqa: E402
from components.phone import emotional_tension_view as etv  # noqa: E402
from components.world.scripts import v04_neighborhood_living as nb  # noqa: E402
from components.world.scripts import v05_world_director as director  # noqa: E402
from components.world.scripts import v08_universal_matter as matter  # noqa: E402
from components.world.scripts import world_phone_shopping as shopping  # noqa: E402
from components.world.scripts import world_travel_delivery as travel  # noqa: E402
from components.worldgen import generator, loader  # noqa: E402
import nyairo_day  # noqa: E402


BIZ_TZ = timezone(timedelta(hours=8))
_PHONE_DIR_STR = str(REPO_ROOT / "components" / "phone")
_BRIDGE_DIR_STR = str(REPO_ROOT / "components" / "world" / "service" / "bridge")
while _PHONE_DIR_STR in sys.path:
    sys.path.remove(_PHONE_DIR_STR)


def _snapshot_tree(root: Path) -> dict[str, tuple[int, int]]:
    if not root.exists():
        return {}
    snap: dict[str, tuple[int, int]] = {}
    for p in sorted(root.rglob("*")):
        rel = str(p.relative_to(root)).replace("\\", "/")
        st = p.lstat()
        snap[rel] = (int(st.st_mtime_ns), int(st.st_size))
    return snap


def _make_move_action_space(destinations: list[str]) -> dict[str, object]:
    return {
        "candidates": [
            {
                "verb": move_src.MOVE_VERB,
                "params": {"destination_location_id": dst},
            }
            for dst in destinations
        ]
    }


def _make_mock_world_provider(
    day_root: Path,
    *,
    current_place: str = "home",
    destinations: list[str] | None = None,
) -> move_src.WorldMoveOpportunityProvider:
    dests = destinations if destinations is not None else [
        "convenience_store",
        "promenade",
        "far_lookout",
    ]
    all_locs = list(dict.fromkeys([current_place] + dests))

    class _Resp:
        def __init__(self, outcome: str, data: dict[str, object]) -> None:
            self.outcome = outcome
            self.data = data

    class _FakeClient:
        def get_status(self) -> _Resp:
            return _Resp("OK", {"ready": True})

        def get_snapshot(self) -> _Resp:
            return _Resp(
                "OK",
                {
                    "location": {"place_id": current_place, "area_id": "room"},
                    "world_revision": 7,
                    "world_id": "hatched_test_1",
                    "local_time": "2026-11-27T10:30:00+08:00",
                    "observed_at": "2026-11-27T10:30:00+08:00",
                    "body": {"pose": "standing", "hands_usable": True},
                    "objects": [],
                },
            )

        def get_available_actions(self) -> _Resp:
            return _Resp("OK", {"actions": []})

    class _FakeIntent:
        def build_action_space(self, observation: dict[str, object], **_kw: object) -> dict[str, object]:
            del observation
            return _make_move_action_space(dests)

        def redact_action_space_for_selector(self, space: dict[str, object]) -> dict[str, object]:
            return space

    def _catalog_reader(_env: object, _now: object, hermes_home: object = None) -> dict[str, object]:
        del _env, _now, hermes_home
        return {
            "opportunities": [
                {
                    "location_id": loc,
                    "name": loc,
                    "kind": "store" if "store" in loc else ("park" if loc != "home" else "home"),
                    "availability": {"status": "OPEN"},
                    "reachability": {"walk_seconds": 180},
                    "observed": {"status": "OBSERVED"},
                    "affordances": [],
                }
                for loc in all_locs
            ]
        }

    def _store_reader(_env: object, _now: object, hermes_home: object = None) -> None:
        del _env, _now, hermes_home
        return None

    return move_src.WorldMoveOpportunityProvider(
        client=_FakeClient(),
        action_intent=_FakeIntent(),
        bridge_dir=_BRIDGE_DIR_STR,
        catalog_reader=_catalog_reader,
        store_reader=_store_reader,
        world_home=str(day_root),
        environment={"CHIYO_WORLD_HOME": str(day_root)},
        now="2026-11-27T10:30:00+08:00",
    )


class Wave50GenesisAndHeartbeatTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="nyairo_w50_")
        self.base = Path(self._tmp.name)

    def tearDown(self) -> None:
        # Keep sys.path clean so sibling tests importing components/world-editor/server.py
        # never resolve components/phone/server.py in multi-suite runs.
        while _PHONE_DIR_STR in sys.path:
            sys.path.remove(_PHONE_DIR_STR)
        self._tmp.cleanup()

    def test_01_hatch_materialize_urban_balcony_and_loader(self) -> None:
        gen = generator.hatch_world_from_three_inputs(
            opening_sentence_cn="高楼都市公寓带落地窗的房间，常吹带雨微风",
            starter_objects=["暖黄台灯", "硬壳纸速写本"],
            is_legacy_upgrade=False,
        )
        self.assertEqual(gen.terrain_base, "urban_apartment")
        self.assertEqual(gen.outdoor_drying_zone, "balcony")
        self.assertIn("balcony", gen.places)
        self.assertEqual(gen.places["promenade"].ring_tier, 2)
        self.assertFalse(gen.places["promenade"].unlocked)
        self.assertEqual(gen.places["far_lookout"].ring_tier, 3)
        self.assertFalse(gen.places["far_lookout"].unlocked)

        pkg_dir = self.base / "hatched_pkg"
        written = generator.materialize_hatched_package(gen, pkg_dir, seed=20261127)
        self.assertEqual(
            set(written.keys()),
            {
                "world.json",
                "topology.json",
                "rules.json",
                "npcs.json",
                "ambient.json",
                "objects.json",
                "content.json",
            },
        )
        for path in written.values():
            self.assertTrue(path.is_file())

        pkg = loader.load(pkg_dir, verify=True)
        self.assertEqual(pkg.theme, "urban_apartment")
        self.assertIn("balcony", pkg.locations)
        home_loc = pkg.location("home")
        self.assertIn("balcony", [r["room_id"] for r in home_loc.get("rooms", [])])
        balcony_rules = pkg.location_rule("balcony")
        self.assertIn("sun_dry_laundry", [a[0] for a in balcony_rules["affordances"]])
        prom_content = pkg.content_entry("promenade")
        self.assertEqual(prom_content.get("ring_tier"), "2")
        self.assertEqual(prom_content.get("ring_unlocked"), "false")
        self.assertTrue(bool(prom_content.get("edge_hint_cn")))
        world_content = pkg.content_entry("world")
        self.assertEqual(world_content.get("outdoor_drying_zone"), "balcony")

    def test_02_ring_unlock_persistence_zero_write_and_move_edge_hints(self) -> None:
        root = self.base / "ring_root"
        root.mkdir(parents=True)

        # Zero-write on absent world_ring_unlocks.json
        snap0 = generator.read_ring_unlock_state_zero_write(root)
        self.assertFalse(snap0["exists"])
        self.assertEqual(_snapshot_tree(root), {})
        self.assertFalse(generator.unlock_ring_edge(root, "promenade")["changed"])
        self.assertFalse(generator.tick_ring_unlocks_by_days(root, 10)["changed"])
        self.assertEqual(_snapshot_tree(root), {})

        gen = generator.hatch_world_from_three_inputs(
            opening_sentence_cn="海风微凉的小巷公寓旁",
            starter_objects=["白瓷杯", "便签本"],
        )
        t0 = "2026-11-20T09:00:00+08:00"
        res_write = generator.write_ring_unlock_state_from_generated(root, gen, now_iso=t0)
        self.assertTrue(res_write["ok"])
        before_d1 = _snapshot_tree(root)

        # Day 1 -> zero changes, zero writes
        t1_res = generator.tick_ring_unlocks_by_days(root, 1, now_iso="2026-11-21T09:00:00+08:00")
        self.assertFalse(t1_res["changed"])
        self.assertTrue(t1_res["zero_write"])
        self.assertEqual(_snapshot_tree(root), before_d1)

        # Move opportunity enrichment & provider annotation while Ring 2/3 are locked
        raw_opps = move_src.observed_move_opportunities(
            {"location": {"place_id": "home"}, "world_revision": 2, "world_id": "w1"},
            action_space=_make_move_action_space(["convenience_store", "promenade", "far_lookout"]),
            occurred_at=t0,
            observed_at=t0,
            ring_unlocks=generator.read_ring_unlock_state_zero_write(root),
        )
        by_target = {row["target_refs"][0]: row for row in raw_opps}
        self.assertIn("edge_hint_cn", by_target["place:promenade"])
        self.assertIn("还没去逛过", by_target["place:promenade"]["edge_hint_cn"])
        self.assertIn("edge_hint_cn", by_target["place:far_lookout"])
        self.assertNotIn("edge_hint_cn", by_target["place:convenience_store"])

        enriched = move_src.enrich_move_opportunities_with_life_reasons(
            [{"opportunity_id": "m1", "target_refs": ["place:promenade"]}, {"opportunity_id": "m2", "target_refs": ["place:convenience_store"]}],
            day_root=root,
            now_iso=t0,
        )
        self.assertIn("edge_hint_cn", enriched[0])
        self.assertNotIn("edge_hint_cn", enriched[1])

        provider_home = _make_mock_world_provider(root, current_place="home")
        observed_home = provider_home.observe(occurred_at=t0)
        self.assertTrue(any(o.get("edge_hint_cn") for o in observed_home))
        self.assertTrue(any(v.get("edge_hint_cn") for v in (provider_home.last_opportunity_view or [])))
        ctx_home = provider_home.daily_life_context()
        self.assertTrue(any(o.get("edge_hint_cn") for o in ctx_home.get("opportunities") or []))

        # Walking to locked Ring 2 edge unlocks it persistently via observe()
        provider_edge = _make_mock_world_provider(root, current_place="promenade", destinations=["home", "far_lookout"])
        provider_edge.observe(occurred_at="2026-11-20T11:00:00+08:00")
        after_edge = generator.read_ring_unlock_state_zero_write(root)
        self.assertIn("promenade", after_edge["unlocked_places"])
        self.assertTrue(after_edge["places"]["promenade"]["unlocked"])
        self.assertFalse(after_edge["places"]["far_lookout"]["unlocked"])

        # Day 2 unlocks remaining Ring 2 (`flower_craft_shop`); Day 7 unlocks Ring 3 (`far_lookout`)
        d2 = generator.tick_ring_unlocks_by_days(root, 2, now_iso="2026-11-22T09:00:00+08:00")
        self.assertEqual(d2["newly_unlocked"], ["flower_craft_shop"])
        d7 = generator.tick_ring_unlocks_by_days(root, 7, now_iso="2026-11-27T09:00:00+08:00")
        self.assertEqual(d7["newly_unlocked"], ["far_lookout"])

        # Corrupt Forget Barrier state -> fail_closed zero-write
        (root / "governance").mkdir(parents=True, exist_ok=True)
        (root / "governance" / "v02_representation_lease_forget_state.json").write_text(
            "{bad json", encoding="utf-8"
        )
        blocked = generator.read_ring_unlock_state_zero_write(root)
        self.assertTrue(blocked["barrier_fail_closed"])

    def test_03_calm_gate_zero_write_and_dream_pulse(self) -> None:
        root = self.base / "calm_root"
        root.mkdir(parents=True)
        self.assertFalse(director.is_calm_gate_quiet_or_cooldown_zero_write(root, now_iso="2026-11-27T08:00:00+08:00"))
        self.assertEqual(_snapshot_tree(root), {})

        director_path = root / "world" / "v05_world_director.json"
        director_path.parent.mkdir(parents=True, exist_ok=True)
        director_path.write_text(
            json.dumps(
                {
                    "schema_version": director.STATE_SCHEMA,
                    "revision": 1,
                    "last_rare_spectacle_date": "2026-11-26",
                    "recent_quiet_dates": ["2026-11-28"],
                    "day_history": {},
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        before = _snapshot_tree(root)
        # Cooldown active on 2026-11-27 (1 day after 2026-11-26)
        self.assertTrue(director.is_calm_gate_quiet_or_cooldown_zero_write(root, now_iso="2026-11-27T08:00:00+08:00"))
        # Quiet date explicitly registered
        self.assertTrue(director.is_calm_gate_quiet_or_cooldown_zero_write(root, now_iso="2026-11-28T08:00:00+08:00"))
        # Past 12-day cooldown (14 days later) and non-quiet date
        self.assertFalse(director.is_calm_gate_quiet_or_cooldown_zero_write(root, now_iso="2026-12-10T08:00:00+08:00"))
        self.assertEqual(_snapshot_tree(root), before)

        # Bootstrapped root passing calm_quiet into settle_morning_dream_pulse on heartbeat
        nyairo_day.bootstrap_living_foundation_state(root, now_iso="2026-11-27T06:00:00+08:00")
        spark_path = root / "life" / "v05_inner_spark.json"
        spark_doc = json.loads(spark_path.read_text(encoding="utf-8"))
        spark_doc["sleep_wake_state"] = {"phase": "just_woke", "updated_at": "2026-11-27T07:55:00+08:00"}
        spark_path.write_text(json.dumps(spark_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        with mock.patch("components.life.scripts.v05_dreams_desires_foreshadow.settle_morning_dream_pulse") as mocked_dream:
            mocked_dream.return_value = {"dream_occurred": False}
            nyairo_day.run_v03_background_clock_tick(root, now_iso="2026-11-27T08:00:00+08:00")
            self.assertTrue(mocked_dream.called)
            self.assertIs(mocked_dream.call_args.kwargs.get("calm_quiet"), True)

        # Forget Barrier fail_closed forces calm_quiet=True
        (root / "governance").mkdir(parents=True, exist_ok=True)
        (root / "governance" / "v02_representation_lease_forget_state.json").write_text(
            "{corrupt", encoding="utf-8"
        )
        self.assertTrue(director.is_calm_gate_quiet_or_cooldown_zero_write(root, now_iso="2026-12-10T08:00:00+08:00"))

    def test_04_foundation_8_preserved_plus_cli_init_3input_and_legacy_upgrade(self) -> None:
        # Strict 8-file foundation count check
        f_root = self.base / "foundation_only"
        f_root.mkdir(parents=True)
        f_rep = nyairo_day.bootstrap_living_foundation_state(f_root, now_iso="2026-11-27T08:00:00+08:00")
        self.assertEqual(f_rep["created_count"], 8)

        # CLI init with --opening-sentence and repeatable/comma --starter-object
        cli_root = (self.base / "cli_hatched_inst").resolve()
        parser = nyairo_day.build_parser()
        args = parser.parse_args(
            [
                "init",
                "--root",
                str(cli_root),
                "--opening-sentence",
                "高楼都市公寓十层靠窗的小房子，常有小雨",
                "--starter-object",
                "黄铜台灯",
                "--starter-object",
                "空白手账本",
                "--json",
            ]
        )
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = nyairo_day.cmd_init(args)
        self.assertEqual(rc, nyairo_day.EXIT_OK, msg=buf.getvalue())
        report = json.loads(buf.getvalue())
        self.assertTrue(report["ok"])
        # Foundation bootstrap MUST stay exactly 8 files!
        self.assertEqual(report["living_foundation_bootstrap"]["created_count"], 8)
        # Extended living siblings opt-in seeded cleanly on CLI init (6 files)
        self.assertEqual(report["extended_living_siblings"]["created_count"], 6)
        self.assertTrue((cli_root / "phone" / "character_pack_state.json").is_file())
        self.assertTrue((cli_root / "phone" / "emotional_tension.json").is_file())
        ai_doc = json.loads((cli_root / "phone" / "adult_intimacy.json").read_text(encoding="utf-8"))
        self.assertFalse(ai_doc["gate"]["adult_confirmed"])
        self.assertEqual(ai_doc["seed"]["seed_status"], "DRAFT")
        self.assertTrue((cli_root / "life" / "v09_true_stance_state.json").is_file())
        self.assertTrue((cli_root / "life" / "life_dwell.json").is_file())
        cat_doc = json.loads((cli_root / "world" / "dynamic_content_catalog.json").read_text(encoding="utf-8"))
        self.assertTrue(cat_doc.get("auto_refresh_enabled"))

        # Check Ring 1 state + urban balcony package + seeded starter objects in v08_matter_space
        ring_snap = generator.read_ring_unlock_state_zero_write(cli_root)
        self.assertTrue(ring_snap["exists"])
        self.assertFalse(ring_snap["is_legacy_upgrade"])
        self.assertEqual(ring_snap["outdoor_drying_zone"], "balcony")
        self.assertFalse(ring_snap["places"]["promenade"]["unlocked"])
        pkg = loader.load(cli_root / "world-package", verify=True)
        self.assertEqual(pkg.theme, "urban_apartment")
        self.assertIn("balcony", pkg.locations)

        m_view = matter.read_matter_space_view(cli_root, actor_side="subject")
        labels = {str(o.get("label_cn") or "") for o in m_view["objects"]}
        self.assertIn("黄铜台灯", labels)
        self.assertIn("空白手账本", labels)

        # Legacy upgrade via _ensure_instance on an existing managed instance (no world_ring_unlocks.json yet)
        (cli_root / "world" / "world_ring_unlocks.json").unlink()
        legacy_rep = nyairo_day._ensure_instance(
            cli_root,
            opening_sentence="老街区旧宅重开",
            starter_objects=["陶瓷马克杯,麻布速写本"],
        )
        self.assertEqual(legacy_rep["status"], "ALREADY_PREPARED")
        self.assertEqual(legacy_rep["living_foundation_bootstrap"]["created_count"], 0)
        legacy_ring = generator.read_ring_unlock_state_zero_write(cli_root)
        self.assertTrue(legacy_ring["is_legacy_upgrade"])
        self.assertTrue(legacy_ring["places"]["promenade"]["unlocked"])
        self.assertTrue(legacy_ring["places"]["far_lookout"]["unlocked"])

    def test_05_empty_root_zero_write_and_full_heartbeat_orchestration(self) -> None:
        # 1. Empty root MUST perform 0 writes & return slices_ticked == []
        empty_root = self.base / "empty_uninit"
        empty_root.mkdir(parents=True)
        empty_res = nyairo_day.run_v03_background_clock_tick(
            empty_root, now_iso="2026-11-27T08:00:00+08:00"
        )
        self.assertEqual(empty_res["status"], "skipped_uninitialized")
        self.assertEqual(empty_res["slices_ticked"], [])
        self.assertEqual(empty_res["llm_calls"], 0)
        self.assertEqual(_snapshot_tree(empty_root), {})

        # 2. Bootstrapped instance + extended siblings
        root = self.base / "hb_root"
        root.mkdir(parents=True)
        t_day1 = "2026-11-20T07:30:00+08:00"
        nyairo_day.bootstrap_living_foundation_state(root, now_iso=t_day1)
        nyairo_day.bootstrap_extended_living_siblings(root, now_iso=t_day1, enable_dynamic_catalog=True)

        # Seed ring unlocks, 4 auto-refresh stores, parcel, consignment, emotional tension events
        gen = generator.hatch_world_from_three_inputs(
            opening_sentence_cn="海风微凉小街住处",
            starter_objects=["素描本", "玻璃杯"],
        )
        generator.write_ring_unlock_state_from_generated(root, gen, now_iso=t_day1)

        cat_path = root / "world" / "dynamic_content_catalog.json"
        cat_doc = json.loads(cat_path.read_text(encoding="utf-8"))
        cat_doc["auto_refresh_stores"] = [
            "convenience_store",
            "bakery_corner",
            "old_bookshop",
            "tea_stall",
        ]
        cat_path.write_text(json.dumps(cat_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        shopping.place_next_day_parcel_order(
            root, order_id="w50_box1", item_name_cn="棉布封面空白手账", current_day=1, arrive_hour=15, operation_key="op_p1"
        )
        nb.consign_work_at_venue(
            root, consignment_id="w50_cg1", venue="cafe_postcard", work_title_cn="雨后海堤石板路", work_ref="art:p1", unit_price_jpy=380, posted_day=1, operation_key="op_cg1", now_iso=t_day1
        )

        # Seed expired friction & elapsed NO_RECURRENCE rupture on emotional_tension.json
        et_path = etv.emotional_tension_state_path(root)
        et_doc = json.loads(et_path.read_text(encoding="utf-8"))
        et_doc["instance_seed"] = "seed_w50_4"
        et_doc["quarrel_domain"]["frictions"]["SCHEDULE"] = {
            "friction_id": "fric-sched",
            "scope": "SCHEDULE",
            "incident_refs": ["inc1"],
            "since": "2026-11-18T10:00:00+08:00",
            "fades_at": "2026-11-21T10:00:00+08:00",
            "ended_reason": None,
        }
        et_doc["quarrel_domain"]["ruptures"]["rup_1"] = {
            "rupture_id": "rup_1",
            "scope": "TIDYING",
            "status": "OPEN",
            "last_incident_at": "2026-11-17T08:00:00+08:00",
            "repair_conditions": [{"kind": "NO_RECURRENCE", "window_days": 3}],
            "behavior_evidences": [],
        }
        et_path.write_text(json.dumps(et_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        # Day 1 tick at 07:35 -> refreshes up to 3 stores, Ch.39 offer evaluated, adult_intimacy gate closed stays 0-write!
        ai_path = root / "phone" / "adult_intimacy.json"
        ai_before_closed = ai_path.stat().st_mtime_ns
        tick1 = nyairo_day.run_v03_background_clock_tick(root, now_iso="2026-11-20T07:35:00+08:00")
        self.assertEqual(tick1["llm_calls"], 0)
        self.assertIn("dynamic_catalog", tick1["slices_ticked"])
        dyn_rec = tick1["dynamic_catalog_receipt"]
        self.assertEqual(len(dyn_rec["refreshed_stores"]), 3)
        self.assertIn("bakery_corner", dyn_rec["store_tiers"])
        self.assertEqual(ai_path.stat().st_mtime_ns, ai_before_closed)

        # Day 5 afternoon (16:05) -> Ring 2 unlocks, entryway parcel arrives, consignment sells, friction & rupture settle!
        travel.start_loop_stroll(root, center_location_id="home", duration_minutes=10, now_iso="2026-11-24T15:30:00+08:00", operation_key="st1")
        tick5 = nyairo_day.run_v03_background_clock_tick(root, now_iso="2026-11-24T16:05:00+08:00")
        self.assertIn("world_ring_unlocks", tick5["slices_ticked"])
        self.assertIn("promenade", tick5["world_ring_unlocks_receipt"]["newly_unlocked"])
        self.assertIn("entryway_parcels", tick5["slices_ticked"])
        self.assertEqual(tick5["entryway_parcels_receipt"]["arrived"], ["w50_box1"])
        self.assertIn("consignment_sales", tick5["slices_ticked"])
        self.assertGreater(tick5["consignment_sales_receipt"]["earned_wallet"], 0)
        self.assertIn("companionship_stroll", tick5["slices_ticked"])
        self.assertIn("emotional_tension", tick5["slices_ticked"])
        self.assertIn("friction_dissolved", tick5["emotional_tension_receipt"]["writes"])
        self.assertIn("rupture_resolved", tick5["emotional_tension_receipt"]["writes"])

        et_after = json.loads(et_path.read_text(encoding="utf-8"))
        self.assertEqual(et_after["quarrel_domain"]["frictions"]["SCHEDULE"]["ended_reason"], "NATURAL_DISSOLUTION")
        self.assertEqual(et_after["quarrel_domain"]["ruptures"]["rup_1"]["status"], "RESOLVED")
        self.assertTrue(len(et_after["schedule_domain"].get("surfaced_offer_ids") or []) > 0)

        # Test adult intimacy: configure gate open -> idle 600s -> PAUSED, 4h -> EXPIRED, and solo slot eval
        ai_doc = json.loads(ai_path.read_text(encoding="utf-8"))
        ai_doc["gate"]["adult_confirmed"] = True
        ai_doc["gate"]["attested_by"] = "deployer"
        ai_doc["gate"]["life_stage"] = "working_adult"
        ai_doc["gate"]["declared_age"] = 22
        ai_doc["gate"]["fictional_subject"] = True
        ai_doc["gate"]["feature_enabled"] = True
        ai_doc["gate"]["solo_enabled"] = True
        ai_doc["seed"]["seed_status"] = "CONFIRMED"
        ai_doc["seed"]["solo_inclination"] = "moderate"
        char_ctx = aiv._load_character_context(root, subject_view=True)
        ai_doc["seed"]["confirmed_for"] = [char_ctx["pack_id"], char_ctx["version"]]
        ai_doc["permits"]["active_permit_id"] = "perm_w50"
        ai_doc["permits"]["records"]["perm_w50"] = {
            "permit_id": "perm_w50",
            "state": "ACTIVE",
            "phase": "ACTIVE",
            "categories": ["CUDDLE"],
            "idle_timeout_sec": 600,
            "paused_ttl_sec": 14400,
            "last_activity_at": "2026-11-24T16:10:00+08:00",
            "active_since": "2026-11-24T16:05:00+08:00",
            "updated_at": "2026-11-24T16:10:00+08:00",
            "permit_revision": 1,
            "revision": 1,
        }
        ai_path.write_text(json.dumps(ai_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        tick_idle = nyairo_day.run_v03_background_clock_tick(root, now_iso="2026-11-24T16:25:00+08:00")
        self.assertIn("adult_intimacy", tick_idle["slices_ticked"])
        self.assertIn("idle_timeout_paused", tick_idle["adult_intimacy_receipt"]["actions_taken"])
        ai_paused = json.loads(ai_path.read_text(encoding="utf-8"))
        self.assertEqual(ai_paused["permits"]["records"]["perm_w50"]["state"], "PAUSED")

        # Past 4h TTL -> EXPIRED and solo window evaluated
        tick_exp = nyairo_day.run_v03_background_clock_tick(root, now_iso="2026-11-24T20:35:00+08:00")
        self.assertIn("adult_intimacy", tick_exp["slices_ticked"])
        self.assertIn("paused_ttl_expired", tick_exp["adult_intimacy_receipt"]["actions_taken"])
        self.assertIn("solo_window_evaluated", tick_exp["adult_intimacy_receipt"]["actions_taken"])
        ai_expired = json.loads(ai_path.read_text(encoding="utf-8"))
        self.assertEqual(ai_expired["permits"]["records"]["perm_w50"]["state"], "EXPIRED")
        self.assertIsNone(ai_expired["permits"]["active_permit_id"])

    def test_06_cmd_status_antipuppet_sixth_dim_readonly_and_hygiene(self) -> None:
        inst_root = (self.base / "status_inst").resolve()
        args_init = nyairo_day.build_parser().parse_args(
            [
                "init",
                "--root",
                str(inst_root),
                "--opening-sentence",
                "安静海湾小街旁的公寓房间",
                "--starter-object",
                "暖黄台灯,速写本",
                "--json",
            ]
        )
        with redirect_stdout(io.StringIO()):
            self.assertEqual(nyairo_day.cmd_init(args_init), nyairo_day.EXIT_OK)

        before = _snapshot_tree(inst_root)
        args_status = nyairo_day.build_parser().parse_args(
            ["status", "--root", str(inst_root), "--verbose", "--json"]
        )
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = nyairo_day.cmd_status(args_status)
        self.assertEqual(rc, nyairo_day.EXIT_OK)
        status_payload = json.loads(buf.getvalue())
        sixth = status_payload.get("antipuppet_sixth_dim")
        self.assertIsInstance(sixth, dict)
        self.assertEqual(sixth.get("dimension"), "spatial_and_mode_integrity")
        self.assertIn(sixth.get("risk"), ("LOW", "MEDIUM", "HIGH"))
        self.assertIn("violations", sixth)
        self.assertFalse(status_payload["model_called"])
        self.assertEqual(_snapshot_tree(inst_root), before)

        # Verify pure UTF-8 LF without BOM/CR across owned files touched in Wave 50
        owned = [
            REPO_ROOT / "components" / "worldgen" / "generator.py",
            REPO_ROOT / "components" / "life" / "scripts" / "world_move_opportunity_source.py",
            REPO_ROOT / "components" / "world" / "scripts" / "v05_world_director.py",
            REPO_ROOT / "scripts" / "nyairo_day.py",
            REPO_ROOT / "tests" / "test_w50_three_input_genesis_and_heartbeat.py",
        ]
        for p in owned:
            raw = p.read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), f"BOM found in {p}")
            self.assertNotIn(b"\r", raw, f"CR found in {p}")
            raw.decode("utf-8")


if __name__ == "__main__":
    unittest.main()
