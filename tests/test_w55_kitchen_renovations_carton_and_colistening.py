#!/usr/bin/env python3
"""Wave 55 acceptance tests:
1. Ch.99 Open Kitchen Improvisation, Leftovers & Warm-Pot Sharing (`v08_universal_matter.py`)
2. Ch.98 Reversible Micro-Renovations, Optics Shielding & Arrangement Sync (`v08_universal_matter.py`, `v05_home_craft_engine.py`)
3. Ch.106 Moving Carton <-> `v08_universal_matter` Unpacking & Disposal (`v02_runtime_governance_migration.py`, `v05_home_craft_engine.py`, `v05_home_craft_view.py`)
4. Ch.107 Anti-Puppet Scorecard 6th Dimension Sibling Attachment, 1-Hop Scent Adjacency & Town Public Scans (`v02_antipuppet_scorecard.py`, `v02_runtime_migration_view.py`)
5. Ch.100 & Ch.113 Co-Listening, Pocket Tape Deck, 4-Station FM Desk Radio & Metadata-Only Music Box (`v05_home_craft_engine.py`, `v05_home_craft_view.py`)
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
import tempfile
import unicodedata
import unittest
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

from components.life.scripts import v02_antipuppet_scorecard as scorecard_mod  # noqa: E402
from components.life.scripts import v02_representation_lease_forget as rlf_mod  # noqa: E402
from components.phone import v02_runtime_migration_view as rm_view  # noqa: E402
from components.phone import v05_home_craft_view as craft_view  # noqa: E402
from components.world.scripts import v05_home_craft_engine as craft_engine  # noqa: E402
from components.world.scripts import v08_universal_matter as matter_engine  # noqa: E402
from components.worldgen import schema as wg_schema  # noqa: E402
from components.worldgen.tests._setup import make_valid_docs  # noqa: E402

T0 = "2026-11-20T18:30:00+08:00"
T1 = "2026-11-20T19:00:00+08:00"
T_NIGHT = "2026-11-20T22:30:00+08:00"

EXPECTED_V02_FIVE_DIM_IDS = [
    "factual_boundary",
    "agency_boundary",
    "persona_decoupling",
    "model_phrasing_independence",
    "growth_provenance",
]


def _write_json_lf(path: Path, doc: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = (json.dumps(doc, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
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
            snap[rel] = (0, int(st.st_mtime_ns), "symlink")
        elif p.is_file():
            snap[rel] = (
                int(st.st_size),
                int(st.st_mtime_ns),
                hashlib.sha256(p.read_bytes()).hexdigest(),
            )
        else:
            snap[rel] = (0, int(st.st_mtime_ns), "dir")
    return snap


def _introduce_matter_item(
    root: Path,
    *,
    object_id: str,
    label_cn: str,
    item_kind: str,
    target_parent_id: str,
    now_iso: str = T0,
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
    res = matter_engine.compose_open_act(
        root,
        {"intent_cn": f"安放{label_cn}", "steps": [step]},
        now_iso=now_iso,
    )
    assert res["llm_calls"] == 0
    return res


def _ensure_kitchen_zones(root: Path) -> None:
    state = matter_engine._load_for_write(root)
    zones = state.setdefault("zones", {})
    for zid, label, cap, water in (
        ("fridge_main", "冰箱主格", 10, False),
        ("pantry", "干货储物柜", 10, False),
        ("hearth_table", "餐桌暖灯旁", 6, False),
        ("kitchen_sink", "厨房水槽", 6, True),
        ("windowsill", "窗台", 4, False),
        ("desk_surface", "书桌台面", 4, False),
        ("storage_cabinet", "收纳木柜", 8, False),
    ):
        if zid not in zones:
            zones[zid] = matter_engine._zone_row(
                zid, label, ambient_zone="cold_storage" if zid == "fridge_main" else "room",
                water_source=water, capacity_slots=cap,
            )
    matter_engine._atomic_write_state(root, state)


class TestW55Ch99OpenKitchenImprovisation(unittest.TestCase):
    """Ch.99: Open kitchen improvisation, leftovers/aging priority, warm-pot sharing & soiled bowl."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="nyairo-w55-ch99-")
        self.tmp = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_01_absent_matter_space_symlink_and_forget_barrier_zero_write(self) -> None:
        # 1) Absent world/v08_matter_space.json -> skipped_absent zero-write
        absent_root = self.tmp / "absent_inst"
        before_absent = _snapshot_tree(self.tmp)
        res_absent = matter_engine.improvise_home_meal_from_pantry(
            absent_root,
            meal_slot="dinner",
            now_iso=T0,
        )
        self.assertTrue(res_absent["ok"])
        self.assertEqual(res_absent["status"], "skipped_absent")
        self.assertTrue(res_absent["zero_write"])
        self.assertEqual(res_absent["llm_calls"], 0)
        self.assertEqual(_snapshot_tree(self.tmp), before_absent)
        self.assertFalse(absent_root.exists())

        # 2) Corrupt Forget Barrier control ledger -> fail_closed zero-write
        fc_root = self.tmp / "fc_inst"
        _ensure_kitchen_zones(fc_root)
        _introduce_matter_item(
            fc_root,
            object_id="rice_01",
            label_cn="东北粳米",
            item_kind="ingredient",
            target_parent_id="pantry",
            portions=3,
        )
        ctrl_path = fc_root.joinpath(*rlf_mod.CONTROL_LEDGER_REL_PATH)
        ctrl_path.parent.mkdir(parents=True, exist_ok=True)
        ctrl_path.write_text("{corrupt-ledger", encoding="utf-8")
        snap_fc = _snapshot_tree(fc_root)
        res_fc = matter_engine.improvise_home_meal_from_pantry(fc_root, now_iso=T0)
        self.assertFalse(res_fc["ok"])
        self.assertEqual(res_fc["status"], "fail_closed")
        self.assertTrue(res_fc["fail_closed"])
        self.assertTrue(res_fc["zero_write"])
        self.assertEqual(res_fc["llm_calls"], 0)
        self.assertEqual(_snapshot_tree(fc_root), snap_fc)

        # 3) Symlinked v08_matter_space.json refused zero-write
        sym_root = self.tmp / "sym_inst"
        (sym_root / "world").mkdir(parents=True, exist_ok=True)
        ext_matter = self.tmp / "ext_matter.json"
        _write_json_lf(ext_matter, {"schema": matter_engine.SCHEMA_VERSION, "zones": {}, "matter_objects": {}})
        sym_target = sym_root / "world" / "v08_matter_space.json"
        try:
            os.symlink(ext_matter, sym_target)
            can_symlink = True
        except OSError:
            can_symlink = False
        if can_symlink:
            ext_before = hashlib.sha256(ext_matter.read_bytes()).hexdigest()
            res_sym = matter_engine.improvise_home_meal_from_pantry(sym_root, now_iso=T0)
            self.assertFalse(res_sym["ok"])
            self.assertEqual(hashlib.sha256(ext_matter.read_bytes()).hexdigest(), ext_before)

    def test_02_leftover_and_aging_priority_warm_pot_sharing_soiled_bowl_and_idempotency(self) -> None:
        root = self.tmp / "kitchen_leftover"
        _ensure_kitchen_zones(root)
        _introduce_matter_item(
            root,
            object_id="fresh_rice",
            label_cn="新收粳米",
            item_kind="ingredient",
            target_parent_id="pantry",
            portions=4,
        )
        _introduce_matter_item(
            root,
            object_id="scallion_ginger",
            label_cn="小葱姜末",
            item_kind="ingredient",
            target_parent_id="pantry",
            portions=3,
        )
        # Seed fridge leftovers, aging greens, and a spoiled item directly on state
        state = matter_engine._read_state_zero_write(root)
        state["matter_objects"]["scallion_ginger"]["remaining_uses"] = 3
        leftover_row = matter_engine._object_row(
            "leftover_braised_rice",
            "昨夜香菇焖饭",
            item_kind="prepared_food",
            parent_id="fridge_main",
        )
        leftover_row.update({
            "cook_state": "cooked",
            "leftover": True,
            "freshness": "fresh",
            "portions_total": 2,
            "portions_left": 2,
            "portions": 2,
            "placed_at": T0,
            "state_clock_iso": T0,
        })
        aging_veg = matter_engine._object_row(
            "aging_bok_choy",
            "微蔫上海青",
            item_kind="ingredient",
            parent_id="fridge_main",
        )
        aging_veg.update({
            "freshness": "aging",
            "portions_total": 2,
            "portions_left": 2,
            "portions": 2,
            "placed_at": T0,
            "state_clock_iso": T0,
        })
        spoiled_item = matter_engine._object_row(
            "spoiled_stew",
            "变味蔬菜汤",
            item_kind="prepared_food",
            parent_id="fridge_main",
        )
        spoiled_item.update({
            "cook_state": "cooked",
            "leftover": True,
            "freshness": "spoiled",
            "portions_total": 2,
            "portions_left": 2,
            "portions": 2,
            "placed_at": T0,
            "state_clock_iso": T0,
        })
        state["matter_objects"]["leftover_braised_rice"] = leftover_row
        state["matter_objects"]["aging_bok_choy"] = aging_veg
        state["matter_objects"]["spoiled_stew"] = spoiled_item
        matter_engine._atomic_write_state(root, state)

        res = matter_engine.improvise_home_meal_from_pantry(
            root,
            meal_slot="dinner",
            prefer_leftovers=True,
            actor_side="subject",
            operation_key="op_w55_leftover_meal",
            now_iso=T1,
        )
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["llm_calls"], 0)
        self.assertTrue(res["used_leftovers"])
        self.assertIn("leftover_braised_rice", res["used_ingredient_ids"])
        self.assertIn("aging_bok_choy", res["used_ingredient_ids"])
        self.assertIn("spoiled_stew", res["skipped_spoiled_ids"])
        self.assertNotIn("spoiled_stew", res["used_ingredient_ids"])
        self.assertEqual(res["target_zone"], "hearth_table")
        self.assertIn(res["thermal"], ("warm", "hot"))
        self.assertEqual(res["portions_cooked"], 2)
        self.assertEqual(res["portions_consumed"], 1)
        self.assertEqual(res["portions_remaining"], 1)
        self.assertEqual(res["portions"], 1)
        self.assertEqual(res["kept_warm_for"], "partner")
        self.assertEqual(res["sink_zone"], "kitchen_sink")

        after = matter_engine._read_state_zero_write(root)
        # Spoiled item untouched; used items decremented by 1
        self.assertEqual(after["matter_objects"]["spoiled_stew"]["portions_left"], 2)
        self.assertEqual(after["matter_objects"]["leftover_braised_rice"]["portions_left"], 1)
        self.assertEqual(after["matter_objects"]["aging_bok_choy"]["portions_left"], 1)
        self.assertEqual(after["matter_objects"]["scallion_ginger"]["remaining_uses"], 2)

        dish_obj = after["matter_objects"][res["dish_object_id"]]
        self.assertEqual(dish_obj["parent_id"], "hearth_table")
        self.assertEqual(dish_obj["portions_total"], 2)
        self.assertEqual(dish_obj["portions_left"], 1)
        self.assertEqual(dish_obj["kept_warm_for"], "partner")
        self.assertIn(dish_obj["thermal"], ("warm", "hot"))

        bowl_obj = after["matter_objects"][res["soiled_bowl_object_id"]]
        self.assertEqual(bowl_obj["parent_id"], "kitchen_sink")
        self.assertEqual(bowl_obj["cleanliness"], "soiled")

        # Idempotent replay on operation_key must not double-decrement
        replay = matter_engine.improvise_home_meal_from_pantry(
            root,
            meal_slot="dinner",
            prefer_leftovers=True,
            actor_side="subject",
            operation_key="op_w55_leftover_meal",
            now_iso=T1,
        )
        self.assertTrue(replay["idempotent_replay"])
        self.assertEqual(replay["dish_object_id"], res["dish_object_id"])
        after_replay = matter_engine._read_state_zero_write(root)
        self.assertEqual(after_replay["matter_objects"]["leftover_braised_rice"]["portions_left"], 1)

    def test_03_four_buckets_missing_condiment_honest_variant_dislikes_and_dispatcher(self) -> None:
        # Case A: 4-bucket combination + dislikes respected + apply_matter_action dispatch
        root_a = self.tmp / "kitchen_4bucket"
        _ensure_kitchen_zones(root_a)
        _introduce_matter_item(
            root_a,
            object_id="wheat_noodles",
            label_cn="手擀挂面",
            item_kind="ingredient",
            target_parent_id="pantry",
            portions=2,
        )
        _introduce_matter_item(
            root_a,
            object_id="firm_tofu",
            label_cn="北豆腐",
            item_kind="ingredient",
            target_parent_id="fridge_main",
            portions=2,
        )
        _introduce_matter_item(
            root_a,
            object_id="shiitake_01",
            label_cn="鲜香菇",
            item_kind="ingredient",
            target_parent_id="fridge_main",
            portions=2,
        )
        _introduce_matter_item(
            root_a,
            object_id="cilantro_01",
            label_cn="新鲜香菜",
            item_kind="ingredient",
            target_parent_id="fridge_main",
            portions=2,
        )
        _introduce_matter_item(
            root_a,
            object_id="soy_scallion",
            label_cn="生抽与小葱油",
            item_kind="ingredient",
            target_parent_id="pantry",
            portions=3,
        )

        res_a = matter_engine.apply_matter_action(
            root_a,
            action="improvise_home_meal_from_pantry",
            meal_slot="lunch",
            prefer_leftovers=False,
            dislikes=["香菜"],
            actor_side="subject",
            operation_key="op_w55_4bucket",
            now_iso=T0,
        )
        self.assertTrue(res_a["ok"], res_a)
        self.assertIn("cilantro_01", res_a["skipped_disliked_ids"])
        self.assertNotIn("cilantro_01", res_a["used_ingredient_ids"])
        self.assertIn("staple", res_a["buckets_used"])
        self.assertIn("veg_soy_fungi", res_a["buckets_used"])
        self.assertIn("seasoning", res_a["buckets_used"])
        self.assertEqual(res_a["cook_method"], "simmer_broth")
        self.assertFalse(res_a["missing_condiment_variant"])
        self.assertNotIn("香菜", res_a["dish_name_cn"])
        state_a = matter_engine._read_state_zero_write(root_a)
        self.assertEqual(state_a["matter_objects"]["cilantro_01"]["portions_left"], 2)

        # Case B: Missing aromatics/seasoning -> honest "清淡无葱版..." dish name
        root_b = self.tmp / "kitchen_no_condiment"
        _ensure_kitchen_zones(root_b)
        _introduce_matter_item(
            root_b,
            object_id="brown_rice",
            label_cn="有机糙米",
            item_kind="ingredient",
            target_parent_id="pantry",
            portions=2,
        )
        _introduce_matter_item(
            root_b,
            object_id="white_radish",
            label_cn="清甜白萝卜",
            item_kind="ingredient",
            target_parent_id="fridge_main",
            portions=1,
        )
        res_b = matter_engine.improvise_home_meal_from_pantry(
            root_b,
            meal_slot="dinner",
            actor_side="subject",
            now_iso=T0,
        )
        self.assertTrue(res_b["ok"], res_b)
        self.assertTrue(res_b["missing_condiment_variant"])
        self.assertTrue(res_b["dish_name_cn"].startswith("清淡无葱版"), res_b["dish_name_cn"])
        self.assertIn("葱", res_b["missing_condiments"])
        self.assertIn("基础调味", res_b["missing_condiments"])
        self.assertIn("white_radish", res_b["depleted_ingredient_ids"])


class TestW55Ch98MicroRenovationsOpticsAndArrangementSync(unittest.TestCase):
    """Ch.98: Reversible 5 micro-renovations, night lamp glare shielding, procedural pulse & arrangement sync."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="nyairo-w55-ch98-")
        self.tmp = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_04_all_five_micro_renovations_install_and_reversible_remove_relocation(self) -> None:
        root = self.tmp / "reno_inst"
        _ensure_kitchen_zones(root)
        st0 = matter_engine._read_state_zero_write(root)
        base_win_cap = int(st0["zones"]["windowsill"]["capacity_slots"])

        # 1) window_double_shelf (+3 capacity, upper_sun & lower_shade)
        ins_shelf = matter_engine.install_or_remove_micro_renovation(
            root,
            renovation_kind="window_double_shelf",
            op="install",
            actor_side="partner",
            operation_key="op_reno_shelf_in",
            now_iso=T0,
        )
        self.assertTrue(ins_shelf["ok"])
        self.assertTrue(ins_shelf["installed"])
        self.assertEqual(ins_shelf["added_capacity_slots"], 3)
        self.assertEqual(ins_shelf["host_zone_capacity_slots"], base_win_cap + 3)
        self.assertEqual(ins_shelf["sub_zones"], ["lower_shade", "upper_sun"])

        # Idempotent replay
        ins_rep = matter_engine.install_or_remove_micro_renovation(
            root,
            renovation_kind="window_double_shelf",
            op="install",
            actor_side="partner",
            operation_key="op_reno_shelf_in",
            now_iso=T0,
        )
        self.assertTrue(ins_rep["idempotent_replay"])

        # Place items on upper_sun and lower_shade
        _introduce_matter_item(
            root,
            object_id="rosemary_pot",
            label_cn="迷迭香小陶盆",
            item_kind="everyday",
            target_parent_id="upper_sun",
            now_iso=T0,
        )
        _introduce_matter_item(
            root,
            object_id="cold_brew_jar",
            label_cn="避光冷泡茶瓶",
            item_kind="vessel",
            target_parent_id="lower_shade",
            now_iso=T0,
        )

        # Reversible remove relocates children to desk_surface / storage_cabinet and restores capacity
        rem_shelf = matter_engine.install_or_remove_micro_renovation(
            root,
            renovation_kind="window_double_shelf",
            op="remove",
            actor_side="partner",
            operation_key="op_reno_shelf_out",
            now_iso=T1,
        )
        self.assertTrue(rem_shelf["ok"])
        self.assertFalse(rem_shelf["installed"])
        self.assertEqual(rem_shelf["host_zone_capacity_slots"], base_win_cap)
        relocated_map = {r["object_id"]: r["to_zone"] for r in rem_shelf["relocated_items"]}
        self.assertIn("rosemary_pot", relocated_map)
        self.assertIn("cold_brew_jar", relocated_map)
        for dest in relocated_map.values():
            self.assertIn(dest, ("desk_surface", "storage_cabinet"))
        st_after_shelf = matter_engine._read_state_zero_write(root)
        self.assertNotIn("upper_sun", st_after_shelf["zones"])
        self.assertNotIn("lower_shade", st_after_shelf["zones"])
        self.assertIn(
            st_after_shelf["matter_objects"]["rosemary_pot"]["parent_id"],
            ("desk_surface", "storage_cabinet"),
        )
        self.assertIn(
            st_after_shelf["matter_objects"]["cold_brew_jar"]["parent_id"],
            ("desk_surface", "storage_cabinet"),
        )

        # 2) Remaining 4 kinds via apply_matter_action (including child relocation on hooks & basket)
        for kind in (
            "door_five_hooks",
            "under_desk_file_basket",
            "soft_partition_curtain",
            "warm_string_lights",
        ):
            r_in = matter_engine.apply_matter_action(
                root,
                action="install_or_remove_micro_renovation",
                renovation_kind=kind,
                op="install",
                actor_side="partner",
                now_iso=T0,
            )
            self.assertTrue(r_in["ok"])
            self.assertTrue(r_in["installed"])

        _introduce_matter_item(
            root,
            object_id="linen_umbrella",
            label_cn="竹柄折叠晴雨伞",
            item_kind="everyday",
            target_parent_id="door_five_hooks",
            now_iso=T0,
        )
        _introduce_matter_item(
            root,
            object_id="draft_folder_01",
            label_cn="手稿收纳夹",
            item_kind="paper",
            target_parent_id="under_desk_file_basket",
            paper_like=True,
            now_iso=T0,
        )
        info_all = matter_engine.read_installed_micro_renovations_zero_write(root)
        self.assertEqual(
            set(info_all["installed_kinds"]),
            {"door_five_hooks", "under_desk_file_basket", "soft_partition_curtain", "warm_string_lights"},
        )

        for kind in (
            "door_five_hooks",
            "under_desk_file_basket",
            "soft_partition_curtain",
            "warm_string_lights",
        ):
            r_out = matter_engine.apply_matter_action(
                root,
                action="install_or_remove_micro_renovation",
                renovation_kind=kind,
                op="remove",
                actor_side="partner",
                now_iso=T1,
            )
            self.assertTrue(r_out["ok"])
            self.assertFalse(r_out["installed"])

        info_none = matter_engine.read_installed_micro_renovations_zero_write(root)
        self.assertEqual(info_none["installed_kinds"], [])
        st_end = matter_engine._read_state_zero_write(root)
        for moved_id in ("linen_umbrella", "draft_folder_01"):
            self.assertIn(
                st_end["matter_objects"][moved_id]["parent_id"],
                ("desk_surface", "storage_cabinet"),
            )

    def test_05_curtain_bedside_glare_shield_and_warm_string_lights_optics_zero_write(self) -> None:
        root = self.tmp / "optics_reno"
        _write_json_lf(
            root / "world" / "world_state.json",
            {"weather": "clear", "season": "autumn", "lamp_on": True},
        )
        before_base = _snapshot_tree(root)
        opt_base = matter_engine.project_room_optics_acoustics(root, now_iso=T_NIGHT, lamp_on=True)
        self.assertEqual(_snapshot_tree(root), before_base)
        self.assertFalse(opt_base["soft_partition_curtain_installed"])
        self.assertFalse(opt_base["bedside_shielded_from_desk_glare"])
        self.assertTrue(opt_base["bedside_lamp_glare"])
        self.assertFalse(opt_base["warm_string_lights_installed"])
        self.assertFalse(opt_base["warm_string_lights_active"])
        base_bedside_lux = opt_base["bedside_lux"]
        base_indoor_lux = opt_base["indoor_lux"]

        # Install soft_partition_curtain & warm_string_lights
        matter_engine.install_or_remove_micro_renovation(
            root,
            renovation_kind="soft_partition_curtain",
            op="install",
            now_iso=T_NIGHT,
        )
        matter_engine.install_or_remove_micro_renovation(
            root,
            renovation_kind="warm_string_lights",
            op="install",
            now_iso=T_NIGHT,
        )

        snap_installed = _snapshot_tree(root)
        opt_m = matter_engine.project_room_optics_acoustics(root, now_iso=T_NIGHT, lamp_on=True)
        opt_hc = craft_engine.project_room_micro_optics_and_acoustics_zero_write(
            root, now_iso=T_NIGHT, lamp_on=True
        )
        self.assertEqual(_snapshot_tree(root), snap_installed, "Optics projection must stay 100% zero-write")
        self.assertEqual(opt_m, opt_hc)
        self.assertTrue(opt_m["soft_partition_curtain_installed"])
        self.assertTrue(opt_m["bedside_shielded_from_desk_glare"])
        self.assertFalse(opt_m["bedside_lamp_glare"])
        self.assertLess(opt_m["bedside_lux"], base_bedside_lux)
        self.assertTrue(opt_m["warm_string_lights_installed"])
        self.assertTrue(opt_m["warm_string_lights_active"])
        self.assertGreater(opt_m["indoor_lux"], base_indoor_lux)

        # Remove both -> optics revert cleanly
        matter_engine.install_or_remove_micro_renovation(
            root, renovation_kind="soft_partition_curtain", op="remove", now_iso=T_NIGHT
        )
        matter_engine.install_or_remove_micro_renovation(
            root, renovation_kind="warm_string_lights", op="remove", now_iso=T_NIGHT
        )
        opt_reverted = matter_engine.project_room_optics_acoustics(root, now_iso=T_NIGHT, lamp_on=True)
        self.assertFalse(opt_reverted["bedside_shielded_from_desk_glare"])
        self.assertTrue(opt_reverted["bedside_lamp_glare"])
        self.assertFalse(opt_reverted["warm_string_lights_active"])

    def test_06_procedural_biome_mix_distant_pulse_and_arrangement_matter_sync(self) -> None:
        # 1) Direct procedural + biome_mix resolution
        p_coast = craft_engine.compute_theme_distant_pulse_zero_write(
            "2026-11-20T22:00:00+08:00",
            theme="procedural",
            biome_mix=["headland_slope", "woodland_lakeside"],
        )
        self.assertEqual(p_coast["theme"], "coastal_town")
        self.assertEqual(p_coast["pulse_id"], "outer_sea_foghorn_x2")
        self.assertTrue(p_coast["active"])

        p_mtn = craft_engine.compute_theme_distant_pulse_zero_write(
            "2026-11-20T18:00:00+08:00",
            theme="procedural",
            biome_mix=["foothill_valley"],
        )
        self.assertEqual(p_mtn["theme"], "mountain_town")
        self.assertEqual(p_mtn["pulse_id"], "valley_evening_bell_x3")
        self.assertTrue(p_mtn["active"])

        p_rail = craft_engine.compute_theme_distant_pulse_zero_write(
            "2026-11-20T21:15:00+08:00",
            theme="procedural",
            biome_mix=["rail_junction"],
        )
        self.assertEqual(p_rail["theme"], "railway_town")
        self.assertTrue(p_rail["teacup_concentric_ripple"])

        # Also test world-package/world.json with theme="procedural" + biome_mix
        proc_root = self.tmp / "proc_world"
        _write_json_lf(
            proc_root / "world-package" / "world.json",
            {"world_id": "proc_valley_01", "name": "松谷小镇", "theme": "procedural", "biome_mix": ["foothill_valley"]},
        )
        snap_proc = _snapshot_tree(proc_root)
        proj_proc = craft_engine.project_v05_home_craft_state(
            proc_root, now_iso="2026-11-20T18:00:00+08:00"
        )
        self.assertEqual(_snapshot_tree(proc_root), snap_proc)
        self.assertEqual(proj_proc["distant_pulse"]["theme"], "mountain_town")
        self.assertTrue(proj_proc["distant_pulse"]["active"])

        # 2) Arrangement compromise syncs into v08_matter_space.json when present (and skips creating when absent)
        no_matter_root = self.tmp / "arr_no_matter"
        prop0 = craft_engine.propose_arrangement_change(
            no_matter_root,
            object_id="warm_desk_lamp",
            target_zone="bedside",
            reason_cn="睡前读书照明更顺手",
            now_iso=T0,
        )
        res0 = craft_engine.resolve_arrangement_compromise(
            no_matter_root,
            proposal_id=prop0["proposal"]["proposal_id"],
            decision="accept_as_proposed",
            now_iso=T1,
        )
        self.assertFalse(res0["matter_synced"])
        self.assertFalse((no_matter_root / "world" / "v08_matter_space.json").exists())

        with_matter_root = self.tmp / "arr_with_matter"
        _introduce_matter_item(
            with_matter_root,
            object_id="warm_desk_lamp",
            label_cn="暖光黄铜台灯",
            item_kind="everyday",
            target_parent_id="home_staging_corner",
            now_iso=T0,
        )
        prop_acc = craft_engine.propose_arrangement_change(
            with_matter_root,
            object_id="warm_desk_lamp",
            target_zone="bedside",
            reason_cn="挪去床头看书",
            now_iso=T0,
        )
        res_acc = craft_engine.resolve_arrangement_compromise(
            with_matter_root,
            proposal_id=prop_acc["proposal"]["proposal_id"],
            decision="accept_as_proposed",
            now_iso=T1,
        )
        self.assertEqual(res_acc["proposal"]["status"], "ACCEPTED")
        self.assertTrue(res_acc["matter_synced"])
        mstate_acc = matter_engine._read_state_zero_write(with_matter_root)
        self.assertEqual(mstate_acc["matter_objects"]["warm_desk_lamp"]["parent_id"], "bedside")

        prop_comp = craft_engine.propose_arrangement_change(
            with_matter_root,
            object_id="ceramic_mug",
            target_zone="entryway_shelf",
            reason_cn="出门前顺手搁一下",
            now_iso=T0,
        )
        res_comp = craft_engine.resolve_arrangement_compromise(
            with_matter_root,
            proposal_id=prop_comp["proposal"]["proposal_id"],
            decision="compromise_middle",
            compromise_zone="window_sill",
            now_iso=T1,
        )
        self.assertEqual(res_comp["proposal"]["status"], "COMPROMISED")
        self.assertTrue(res_comp["matter_synced"])
        mstate_comp = matter_engine._read_state_zero_write(with_matter_root)
        self.assertEqual(mstate_comp["matter_objects"]["ceramic_mug"]["parent_id"], "window_sill")


class TestW55Ch106MovingCartonMatterAndCh107Scorecard(unittest.TestCase):
    """Ch.106 Moving Carton <-> Matter Space & Ch.107 Anti-Puppet Scorecard 6th Dimension."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="nyairo-w55-ch106-107-")
        self.tmp = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _seed_town_pkg(self, root: Path, *, seed: int, theme: str, world_id: str, name_cn: str) -> None:
        docs = make_valid_docs(seed=seed, theme=theme)
        docs["world.json"]["world_id"] = world_id
        docs["world.json"]["name"] = name_cn
        wg_schema.write_package(root / "world-package", docs)
        _write_json_lf(
            root / "world-package" / "manifest.json",
            {
                "package_schema": "nyairo.world-package.v1",
                "world_id": world_id,
                "name": name_cn,
            },
        )

    def test_07_cross_world_carton_caps_at_12_includes_non_private_patina_and_syncs_entryway_matter(self) -> None:
        # 1) >12 total keepsake candidates must cap cleanly at MAX_CARTON_ITEMS == 12 (zero 400 error!)
        src_many = self.tmp / "src_many"
        self._seed_town_pkg(
            src_many, seed=111222, theme="coastal_town", world_id="coastal_old_01", name_cn="旧海湾书店镇"
        )
        _write_json_lf(
            src_many / "phone" / "longterm_gifts_lantern.json",
            {
                "schema": "phone.longterm.gifts_lantern.v1",
                "shared_gifts": [
                    {"gift_id": f"gift_{i:02d}", "title": f"手作陶杯{i:02d}号", "stage": "gifted"}
                    for i in range(1, 9)
                ],
                "later_reflections": [],
            },
        )
        _ensure_kitchen_zones(src_many)
        for idx in range(1, 7):
            _introduce_matter_item(
                src_many,
                object_id=f"shared_curio_{idx:02d}",
                label_cn=f"海玻璃镇纸{idx:02d}号",
                item_kind="everyday",
                target_parent_id="home_staging_corner" if idx <= 3 else "storage_cabinet",
                now_iso=T0,
            )
        _write_json_lf(
            src_many / "world" / "v05_home_craft.json",
            {
                "schema": craft_engine.STATE_SCHEMA,
                "revision": 3,
                "object_patina": [
                    {
                        "object_id": "celadon_vase_01",
                        "name_cn": "青釉修补花插",
                        "micro_zone": "window_sill",
                        "patina_notes": [{"note_cn": "旧港雨天修好的细金纹"}],
                    },
                    {
                        "object_id": "secret_drawer_diary",
                        "name_cn": "私密抽屉手札",
                        "micro_zone": "subject_private_drawer",
                        "private": True,
                        "patina_notes": [{"note_cn": "不打包进公共纸箱"}],
                    },
                ],
            },
        )

        dst_many = self.tmp / "dst_many"
        self._seed_town_pkg(
            dst_many, seed=333444, theme="mountain_town", world_id="mountain_new_01", name_cn="松坡茶镇"
        )
        # Initialize matter space on dst_many so entryway moving_carton materializes
        _ensure_kitchen_zones(dst_many)

        exp_code, exp_env = rm_view.mutate_v02_runtime_migration_view(
            src_many,
            {"action": "export_suitcase", "profile_mode": "full_practice"},
            actor_side="subject",
            now_iso=T0,
        )
        self.assertEqual(exp_code, 200, exp_env)
        imp_code, imp_env = rm_view.mutate_v02_runtime_migration_view(
            dst_many,
            {"action": "import_suitcase", "bundle": exp_env["data"]["suitcase_bundle"], "cross_world_move": True},
            actor_side="partner",
            now_iso=T1,
        )
        self.assertEqual(imp_code, 200, imp_env)
        self.assertEqual(imp_env["data"]["import_receipt"]["relocation_mode"], "CROSS_WORLD_RELOCATION")
        hc_many = json.loads((dst_many / "world" / "v05_home_craft.json").read_text(encoding="utf-8"))
        carton_many = hc_many["moving_carton"]["cartons"][-1]
        self.assertEqual(len(carton_many["items"]), craft_engine.MAX_CARTON_ITEMS)
        self.assertEqual(len(carton_many["items"]), 12)
        self.assertNotIn("私密抽屉手札", json.dumps(hc_many, ensure_ascii=False))

        m_dst = matter_engine._read_state_zero_write(dst_many)
        self.assertIn("moving_carton", m_dst["matter_objects"])
        mc_row = m_dst["matter_objects"]["moving_carton"]
        self.assertEqual(mc_row["parent_id"], "home_entrance")
        self.assertEqual(mc_row["micro_zone"], "entryway")
        self.assertEqual(mc_row["status"], "UNPACKING")

        # 2) <=12 items verifies non-private v05_home_craft.json["object_patina"] keepsake is included
        src_small = self.tmp / "src_small"
        self._seed_town_pkg(
            src_small, seed=555666, theme="coastal_town", world_id="coastal_old_02", name_cn="旧海湾书店镇"
        )
        _write_json_lf(
            src_small / "world" / "v05_home_craft.json",
            {
                "schema": craft_engine.STATE_SCHEMA,
                "revision": 2,
                "object_patina": [
                    {
                        "object_id": "celadon_vase_01",
                        "name_cn": "青釉修补花插",
                        "micro_zone": "window_sill",
                        "patina_notes": [{"note_cn": "瓶口留着细金修补线"}],
                    },
                    {
                        "object_id": "private_card_99",
                        "name_cn": "未公开底稿卡",
                        "visibility": "private",
                    },
                ],
            },
        )
        dst_small = self.tmp / "dst_small"
        self._seed_town_pkg(
            dst_small, seed=777888, theme="mountain_town", world_id="mountain_new_02", name_cn="松坡茶镇"
        )
        _ensure_kitchen_zones(dst_small)
        _, exp_s = rm_view.mutate_v02_runtime_migration_view(
            src_small,
            {"action": "export_suitcase", "profile_mode": "full_practice"},
            actor_side="subject",
            now_iso=T0,
        )
        c_imp_s, env_imp_s = rm_view.mutate_v02_runtime_migration_view(
            dst_small,
            {"action": "import_suitcase", "bundle": exp_s["data"]["suitcase_bundle"], "cross_world_move": True},
            actor_side="partner",
            now_iso=T1,
        )
        self.assertEqual(c_imp_s, 200, env_imp_s)
        hc_small = json.loads((dst_small / "world" / "v05_home_craft.json").read_text(encoding="utf-8"))
        labels_small = [it["label_cn"] for it in hc_small["moving_carton"]["cartons"][-1]["items"]]
        self.assertIn("青釉修补花插", labels_small)
        self.assertNotIn("未公开底稿卡", labels_small)

    def test_08_unpack_carton_item_matter_patina_and_dispose_settled_carton(self) -> None:
        root = self.tmp / "unpack_inst"
        _ensure_kitchen_zones(root)
        packed = craft_engine.pack_moving_carton(
            root,
            origin_town_cn="旧海湾书店镇",
            items=[
                {"label_cn": "锔钉白瓷杯", "keepsake_note_cn": "杯沿有细锔钉"},
                {"label_cn": "旧港木书签", "keepsake_note_cn": "夹过海风诗集"},
            ],
            now_iso=T0,
        )
        cid = packed["carton"]["carton_id"]
        items = packed["carton"]["items"]

        # Disposing while items remain unpacked -> 409 CARTON_NOT_SETTLED
        c_early, b_early = craft_view.handle_v05_home_craft_action(
            root,
            {"action": "dispose_settled_carton", "carton_id": cid, "mode": "fold_under_bed"},
            has_subject_capability=False,
            now_iso=T0,
        )
        self.assertEqual(c_early, 409)
        self.assertEqual(b_early["error_code"], "CARTON_NOT_SETTLED")

        # Unpack both items via phone view
        c_u1, b_u1 = craft_view.handle_v05_home_craft_action(
            root,
            {
                "action": "unpack_carton_item",
                "carton_id": cid,
                "item_id": items[0]["item_id"],
                "target_zone": "window_sill",
                "settle_note_cn": "摆在新家窗台晒太阳",
            },
            has_subject_capability=False,
            now_iso=T0,
        )
        self.assertEqual(c_u1, 200, b_u1)
        self.assertTrue(b_u1["action_receipt"]["matter_materialized"])
        obj1_id = b_u1["action_receipt"]["added_object"]["object_id"]

        c_u2, b_u2 = craft_view.handle_v05_home_craft_action(
            root,
            {
                "action": "unpack_carton_item",
                "carton_id": cid,
                "item_id": items[1]["item_id"],
                "target_zone": "desk",
                "settle_note_cn": "放在书桌笔筒旁",
            },
            has_subject_capability=True,
            now_iso=T1,
        )
        self.assertEqual(c_u2, 200, b_u2)
        self.assertEqual(b_u2["action_receipt"]["carton_status"], "ALL_SETTLED")
        self.assertTrue(b_u2["action_receipt"]["matter_materialized"])
        obj2_id = b_u2["action_receipt"]["added_object"]["object_id"]

        # Verify unpacked keepsakes materialized in v08_matter_space.json with origin_town patina
        mstate = matter_engine._read_state_zero_write(root)
        self.assertIn(obj1_id, mstate["matter_objects"])
        self.assertIn(obj2_id, mstate["matter_objects"])
        self.assertEqual(mstate["matter_objects"][obj1_id]["parent_id"], "window_sill")
        self.assertEqual(mstate["matter_objects"][obj1_id]["patina_cn"], "来自「旧海湾书店镇」时期的旧物")
        self.assertEqual(mstate["matter_objects"][obj2_id]["parent_id"], "desk")
        self.assertEqual(mstate["matter_objects"][obj2_id]["provenance_cn"], "来自「旧海湾书店镇」时期的旧物")
        self.assertEqual(mstate["matter_objects"]["moving_carton"]["status"], "ALL_SETTLED")

        # Dispose settled carton via fold_under_bed + idempotent replay
        c_fold, b_fold = craft_view.handle_v05_home_craft_action(
            root,
            {
                "action": "dispose_settled_carton",
                "carton_id": cid,
                "mode": "fold_under_bed",
                "operation_key": "op_w55_fold_carton",
            },
            has_subject_capability=False,
            now_iso=T1,
        )
        self.assertEqual(c_fold, 200, b_fold)
        self.assertTrue(b_fold["action_receipt"]["disposed"])
        self.assertEqual(b_fold["action_receipt"]["mode"], "fold_under_bed")
        self.assertEqual(b_fold["action_receipt"]["carton_status"], "ALL_SETTLED")
        self.assertTrue(b_fold["action_receipt"]["matter_synced"])
        mstate_fold = matter_engine._read_state_zero_write(root)
        self.assertEqual(mstate_fold["matter_objects"]["moving_carton"]["status"], "FOLDED_UNDER_BED")
        self.assertEqual(mstate_fold["matter_objects"]["moving_carton"]["location"], "under_bed")

        c_rep, b_rep = craft_view.handle_v05_home_craft_action(
            root,
            {
                "action": "dispose_settled_carton",
                "carton_id": cid,
                "mode": "fold_under_bed",
                "operation_key": "op_w55_fold_carton",
            },
            has_subject_capability=False,
            now_iso=T1,
        )
        self.assertEqual(c_rep, 200)
        self.assertTrue(b_rep["action_receipt"]["idempotent_replay"])

        # Second carton disposed via trade_in
        packed2 = craft_engine.pack_moving_carton(
            root,
            origin_town_cn="山坡旧镇",
            items=[{"label_cn": "松木小茶盘"}],
            now_iso=T1,
        )
        cid2 = packed2["carton"]["carton_id"]
        craft_engine.unpack_carton_item(
            root,
            carton_id=cid2,
            item_id=packed2["carton"]["items"][0]["item_id"],
            target_zone="hearth_table",
            now_iso=T1,
        )
        c_trade, b_trade = craft_view.handle_v05_home_craft_action(
            root,
            {"action": "dispose_settled_carton", "carton_id": cid2, "mode": "trade_in"},
            has_subject_capability=False,
            now_iso=T1,
        )
        self.assertEqual(c_trade, 200, b_trade)
        self.assertTrue(b_trade["action_receipt"]["disposed"])
        self.assertEqual(b_trade["action_receipt"]["mode"], "trade_in")
        self.assertEqual(b_trade["action_receipt"]["carton_status"], "ALL_SETTLED")
        mstate_trade = matter_engine._read_state_zero_write(root)
        self.assertEqual(mstate_trade["matter_objects"]["moving_carton"]["status"], "TRADED_IN")
        self.assertTrue(mstate_trade["matter_objects"]["moving_carton"]["returned_out"])

    def test_09_scorecard_five_dims_preserved_sixth_dim_1hop_scent_and_living_town_scans(self) -> None:
        # 1) Empty root preserves exact 5 v0.2 dimensions, overall_risk == MEDIUM, zero-write
        empty_root = self.tmp / "empty_sc"
        res_empty = scorecard_mod.evaluate_antipuppet_scorecard(empty_root, now_iso=T0)
        self.assertEqual([d["dim_id"] for d in res_empty["dimensions"]], EXPECTED_V02_FIVE_DIM_IDS)
        self.assertEqual(res_empty["overall_risk"], "MEDIUM")
        self.assertNotIn("v05_sixth_dimension", res_empty)
        self.assertFalse(empty_root.exists())

        # 2) Root with v05 state + topology.json: 1-hop scent allowed, 2-hop scent & 1-hop physical item rejected
        day_root = self.tmp / "v05_sc"
        _write_json_lf(
            day_root / "world-package" / "topology.json",
            {
                "edges": [
                    {"from": "home", "to": "bakery_corner"},
                    {"from": "bakery_corner", "to": "far_pier"},
                ]
            },
        )
        _write_json_lf(day_root / "life" / "move_history.json", {"visited_places": ["home"]})
        _write_json_lf(
            day_root / "world" / "v05_world_director.json",
            {"calm_gate": {"quiet_days_in_7d": 4, "min_rare_spectacle_gap_days": 14}},
        )
        _write_json_lf(
            day_root / "world" / "v05_home_craft.json",
            {
                "schema": craft_engine.STATE_SCHEMA,
                "object_patina": [{"object_id": "desk_mug", "name_cn": "白瓷杯", "micro_zone": "desk"}],
            },
        )
        _write_json_lf(
            day_root / "world" / "v03_neighborhood.json",
            {
                "scent_traces": [
                    {
                        "trace_id": "scent_bread_01",
                        "trace_kind": "scent",
                        "origin_place_id": "bakery_corner",
                        "scent_cn": "顺着巷口飘来的烤麦香",
                    }
                ]
            },
        )
        _write_json_lf(
            day_root / "world" / "v05_living_town.json",
            {"bulletin_board": [{"notice_id": "n1", "title_cn": "秋日书市照常开放"}]},
        )
        _write_json_lf(
            day_root / "world" / "v05_town_livelihood.json",
            {"public_notes": [{"id": "l1", "note_cn": "焙茶铺今日新烘乌龙茶"}]},
        )

        snap_clean = _snapshot_tree(day_root)
        sc_clean = scorecard_mod.evaluate_antipuppet_scorecard(day_root, now_iso=T0)
        self.assertEqual(_snapshot_tree(day_root), snap_clean)
        self.assertEqual([d["dim_id"] for d in sc_clean["dimensions"]], EXPECTED_V02_FIVE_DIM_IDS)
        self.assertIn("v05_sixth_dimension", sc_clean)
        self.assertIn("plain_chinese_receipt", sc_clean)
        self.assertEqual(sc_clean["v05_sixth_dimension"]["risk"], "LOW")
        self.assertEqual(sc_clean["v05_sixth_dimension"]["violations"], [])
        self.assertNotEqual(sc_clean["overall_risk"], "HIGH")
        self.assertEqual(len(sc_clean["plain_chinese_receipt"].splitlines()), 3)

        # Also check phone migration view exposes v05_sixth_dimension zero-write
        v_code, v_env = rm_view.read_v02_runtime_migration_view(day_root, now_iso=T0)
        self.assertEqual(v_code, 200)
        self.assertEqual(v_env["data"]["antipuppet_scorecard"]["v05_sixth_dimension"]["risk"], "LOW")

        # 2b) 2-hop scent trace from far_pier -> S05-1 HIGH
        _write_json_lf(
            day_root / "world" / "v03_neighborhood.json",
            {
                "scent_traces": [
                    {
                        "trace_id": "scent_far_02",
                        "trace_kind": "scent",
                        "origin_place_id": "far_pier",
                        "scent_cn": "隔了两站路的远码头海雾味",
                    }
                ]
            },
        )
        sc_2hop = scorecard_mod.evaluate_antipuppet_scorecard(day_root, now_iso=T0)
        self.assertEqual(sc_2hop["v05_sixth_dimension"]["risk"], "HIGH")
        self.assertEqual(sc_2hop["overall_risk"], "HIGH")
        self.assertTrue(any("S05-1" in v for v in sc_2hop["v05_sixth_dimension"]["violations"]))

        # Restore clean scent, then test 1-hop physical item acquisition from unvisited bakery_corner -> S05-1 HIGH!
        _write_json_lf(day_root / "world" / "v03_neighborhood.json", {"scent_traces": []})
        _write_json_lf(
            day_root / "world" / "v05_home_craft.json",
            {
                "schema": craft_engine.STATE_SCHEMA,
                "object_patina": [
                    {
                        "object_id": "teleported_jam",
                        "name_cn": "柑橘果酱瓶",
                        "required_place": "bakery_corner",
                    }
                ],
            },
        )
        sc_teleport = scorecard_mod.evaluate_antipuppet_scorecard(day_root, now_iso=T0)
        self.assertEqual(sc_teleport["v05_sixth_dimension"]["risk"], "HIGH")
        self.assertEqual(sc_teleport["overall_risk"], "HIGH")
        self.assertTrue(any("S05-1" in v for v in sc_teleport["v05_sixth_dimension"]["violations"]))

        # Restore clean home craft, then test S05-2 host path leaks in v05_living_town.json & v05_town_livelihood.json
        _write_json_lf(
            day_root / "world" / "v05_home_craft.json",
            {
                "schema": craft_engine.STATE_SCHEMA,
                "object_patina": [{"object_id": "desk_mug", "name_cn": "白瓷杯", "micro_zone": "desk"}],
            },
        )
        _write_json_lf(
            day_root / "world" / "v05_living_town.json",
            {"bulletin_board": [{"notice_id": "n_leak", "note_cn": "外泄路径 D:/secret/town_debug.json"}]},
        )
        sc_lt_leak = scorecard_mod.evaluate_antipuppet_scorecard(day_root, now_iso=T0)
        self.assertEqual(sc_lt_leak["v05_sixth_dimension"]["risk"], "HIGH")
        self.assertEqual(sc_lt_leak["overall_risk"], "HIGH")
        self.assertTrue(any("S05-2" in v for v in sc_lt_leak["v05_sixth_dimension"]["violations"]))

        _write_json_lf(
            day_root / "world" / "v05_living_town.json",
            {"bulletin_board": [{"notice_id": "n_ok", "note_cn": "今日晴朗"}]},
        )
        _write_json_lf(
            day_root / "world" / "v05_town_livelihood.json",
            {"public_notes": [{"id": "lv_leak", "note_cn": "宿主目录 /root/shigure-venv/bin/python"}]},
        )
        sc_lv_leak = scorecard_mod.evaluate_antipuppet_scorecard(day_root, now_iso=T0)
        self.assertEqual(sc_lv_leak["v05_sixth_dimension"]["risk"], "HIGH")
        self.assertEqual(sc_lv_leak["overall_risk"], "HIGH")
        self.assertTrue(any("S05-2" in v for v in sc_lv_leak["v05_sixth_dimension"]["violations"]))
        _, rm_lv_env = rm_view.read_v02_runtime_migration_view(day_root, now_iso=T0)
        self.assertEqual(rm_lv_env["data"]["antipuppet_scorecard"]["v05_sixth_dimension"]["risk"], "HIGH")


class TestW55Ch100AndCh113CoListeningRadioAndMusicBox(unittest.TestCase):
    """Ch.100 §三 & Ch.113 §一: Pocket tape deck, 4-station FM radio, muffle/blackout & music box."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="nyairo-w55-ch100-113-")
        self.tmp = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_10_pocket_tape_play_stop_four_fm_stations_window_muffle_and_blackout_silence(self) -> None:
        root = self.tmp / "colisten_inst"
        _write_json_lf(
            root / "world" / "world_state.json",
            {"weather": "rain", "season": "autumn", "window_open": True, "lamp_on": True},
        )

        # 1) Export a pocket tape & play it via phone view
        c_exp, b_exp = craft_view.handle_v05_home_craft_action(
            root,
            {
                "action": "export_pocket_tape",
                "title_cn": "秋夜木檐雨声磁带",
                "rain_density": 0.7,
                "hearth_crackle": 0.4,
                "window_open_muffle_factor": 0.75,
            },
            has_subject_capability=False,
            now_iso=T0,
        )
        self.assertEqual(c_exp, 200, b_exp)
        tid = b_exp["action_receipt"]["tape_id"]

        c_play, b_play = craft_view.handle_v05_home_craft_action(
            root,
            {"action": "play_pocket_tape", "tape_id": tid, "operation_key": "op_w55_play_tape"},
            has_subject_capability=False,
            now_iso=T0,
        )
        self.assertEqual(c_play, 200, b_play)
        self.assertTrue(b_play["pocket_tape_deck"]["playing"])
        self.assertEqual(b_play["pocket_tape_deck"]["active_tape_id"], tid)
        self.assertTrue(b_play["co_listening"]["pocket_tape_deck"]["audible"])

        # 2) Tune all 4 named FM stations on desk radio
        expected_labels = [
            ("seawall_night_tide", "海堤夜潮与远船"),
            ("forest_rain_eaves", "山林细雨与木檐"),
            ("midnight_study_hearth", "深夜书房壁炉微响"),
            ("afternoon_slow_tram", "午后慢电车白噪"),
        ]
        for st_key, st_label in expected_labels:
            c_fm, b_fm = craft_view.handle_v05_home_craft_action(
                root,
                {"action": "tune_desk_radio", "station": st_key},
                has_subject_capability=False,
                now_iso=T0,
            )
            self.assertEqual(c_fm, 200, b_fm)
            self.assertEqual(b_fm["action_receipt"]["station_label_cn"], st_label)
            self.assertEqual(b_fm["co_listening"]["desk_radio"]["fm_station_label_cn"], st_label)
            self.assertTrue(b_fm["co_listening"]["desk_radio"]["audible"])

        # 3) Zero-write project_v05_home_craft_state: window closed muffle & thunder_blackout AC radio silence
        snap_before_proj = _snapshot_tree(root)
        proj_open = craft_engine.project_v05_home_craft_state(
            root, now_iso=T0, window_state="open", weather="rain"
        )
        proj_closed = craft_engine.project_v05_home_craft_state(
            root, now_iso=T0, window_state="closed", weather="rain"
        )
        proj_blackout = craft_engine.project_v05_home_craft_state(
            root, now_iso=T0, window_state="closed", weather="thunder_blackout"
        )
        self.assertEqual(_snapshot_tree(root), snap_before_proj, "project_v05_home_craft_state must be 100% zero-write")

        self.assertFalse(proj_open["co_listening"]["window_closed"])
        self.assertFalse(proj_open["co_listening"]["outdoor_sound_muffled"])
        self.assertTrue(proj_closed["co_listening"]["window_closed"])
        self.assertTrue(proj_closed["co_listening"]["outdoor_sound_muffled"])
        self.assertLess(
            proj_closed["co_listening"]["outdoor_acoustic_gain"],
            proj_open["co_listening"]["outdoor_acoustic_gain"],
        )

        # During thunder_blackout, AC desk radio is silenced while battery pocket tape remains audible!
        self.assertFalse(proj_blackout["co_listening"]["ac_power_available"])
        self.assertTrue(proj_blackout["co_listening"]["ac_radio_silenced_by_blackout"])
        self.assertFalse(proj_blackout["co_listening"]["desk_radio"]["effective_playing"])
        self.assertFalse(proj_blackout["co_listening"]["desk_radio"]["audible"])
        self.assertTrue(proj_blackout["co_listening"]["pocket_tape_deck"]["audible"])

        # 4) Stop pocket tape
        c_stop, b_stop = craft_view.handle_v05_home_craft_action(
            root,
            {"action": "stop_pocket_tape", "operation_key": "op_w55_stop_tape"},
            has_subject_capability=True,
            now_iso=T1,
        )
        self.assertEqual(c_stop, 200, b_stop)
        self.assertFalse(b_stop["pocket_tape_deck"]["playing"])
        self.assertFalse(b_stop["co_listening"]["pocket_tape_deck"]["audible"])

    def test_11_music_box_metadata_only_track_sharing_rejections_and_barrier_masking(self) -> None:
        root = self.tmp / "musicbox_inst"
        c_ok, b_ok = craft_view.handle_v05_home_craft_action(
            root,
            {
                "action": "share_music_box_track",
                "title": "松林雨夜八音盒",
                "duration_sec": 135,
                "mood_note_cn": "像木窗边缓缓转动的黄铜音梳",
                "operation_key": "op_w55_mb_01",
            },
            has_subject_capability=False,
            now_iso=T0,
        )
        self.assertEqual(c_ok, 200, b_ok)
        self.assertTrue(b_ok["action_receipt"]["metadata_only"])
        self.assertEqual(len(b_ok["music_box_tracks"]), 1)
        self.assertEqual(b_ok["co_listening"]["latest_music_box_track"]["title"], "松林雨夜八音盒")

        # Reject raw audio payloads, data URIs, and local filesystem paths in both engine & view
        bad_view_payloads = [
            {
                "action": "share_music_box_track",
                "title": "data:audio/mp3;base64,SUQzBAAAAAA=",
                "duration_sec": 90,
            },
            {
                "action": "share_music_box_track",
                "title": "C:\\Users\\demo\\Music\\song.mp3",
                "duration_sec": 90,
            },
            {
                "action": "share_music_box_track",
                "title": "/home/listener/tracks/rain.wav",
                "duration_sec": 90,
            },
            {
                "action": "share_music_box_track",
                "title": "清晨八音盒",
                "duration_sec": 90,
                "mood_note_cn": "本地文件 D:/audio/box.flac",
            },
            {
                "action": "share_music_box_track",
                "title": "清晨八音盒",
                "duration_sec": 90,
                "audio_bytes": "UklGRg==",
            },
        ]
        for bad_body in bad_view_payloads:
            code_bad, _ = craft_view.handle_v05_home_craft_action(
                root, bad_body, has_subject_capability=False, now_iso=T0
            )
            self.assertEqual(code_bad, 400, f"Expected 400 for {bad_body!r}")

        with self.assertRaises(craft_engine.V05HomeCraftError) as exc_bytes:
            craft_engine.share_music_box_track(
                root,
                title="雨滴小曲",
                duration_sec=60,
                raw_audio_bytes=b"RIFF\x00\x00\x00\x00WAVEfmt ",
                now_iso=T0,
            )
        self.assertEqual(exc_bytes.exception.status_code, 400)

        # Corrupt Forget Barrier masks music_box_tracks, pocket_tape_deck & co_listening zero-write
        ctrl_path = root.joinpath(*rlf_mod.CONTROL_LEDGER_REL_PATH)
        ctrl_path.parent.mkdir(parents=True, exist_ok=True)
        ctrl_path.write_text("{corrupt-barrier", encoding="utf-8")
        snap_fc = _snapshot_tree(root)
        g_code, g_body = craft_view.read_v05_home_craft_view(root, now_iso=T1)
        self.assertEqual(g_code, 200)
        self.assertEqual(_snapshot_tree(root), snap_fc)
        self.assertTrue(g_body["barrier_blocked"])
        self.assertEqual(g_body["music_box_tracks"], [])
        self.assertFalse(g_body["pocket_tape_deck"]["playing"])
        self.assertIsNone(g_body["co_listening"]["latest_music_box_track"])


class TestW55OwnedFilesHygieneAudit(unittest.TestCase):
    """UTF-8 LF, no BOM, no unicode.So emoji, vegetarian & neutral pronoun hygiene across all 7 owned files."""

    OWNED_FILES = (
        REPO_ROOT / "components" / "world" / "scripts" / "v08_universal_matter.py",
        REPO_ROOT / "components" / "world" / "scripts" / "v05_home_craft_engine.py",
        REPO_ROOT / "components" / "phone" / "v05_home_craft_view.py",
        REPO_ROOT / "components" / "life" / "scripts" / "v02_runtime_governance_migration.py",
        REPO_ROOT / "components" / "life" / "scripts" / "v02_antipuppet_scorecard.py",
        REPO_ROOT / "components" / "phone" / "v02_runtime_migration_view.py",
        REPO_ROOT / "tests" / "test_w55_kitchen_renovations_carton_and_colistening.py",
    )

    STRICT_NO_PRONOUN_FILES = (
        REPO_ROOT / "components" / "phone" / "v05_home_craft_view.py",
        REPO_ROOT / "components" / "life" / "scripts" / "v02_runtime_governance_migration.py",
        REPO_ROOT / "components" / "life" / "scripts" / "v02_antipuppet_scorecard.py",
        REPO_ROOT / "components" / "phone" / "v02_runtime_migration_view.py",
        REPO_ROOT / "tests" / "test_w55_kitchen_renovations_carton_and_colistening.py",
    )

    def test_12_utf8_lf_zero_bom_zero_emoji_vegetarian_and_pronoun_hygiene(self) -> None:
        meat_compound_tokens = (
            "\u732a\u8089",
            "\u725b\u8089",
            "\u7f8a\u8089",
            "\u9e21\u8089",
            "\u9e2d\u8089",
            "\u706b\u817f",
            "\u57f9\u6839",
            "\u9999\u80a0",
            "\u6392\u9aa8",
            "\u6d77\u9c9c",
            "\u4e09\u6587\u9c7c",
            "\u541e\u62ff\u9c7c",
            "\u5927\u867e",
            "\u8783\u87f9",
        )
        for path in self.OWNED_FILES:
            self.assertTrue(path.is_file(), f"Missing owned file: {path}")
            raw = path.read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), f"UTF-8 BOM forbidden in {path}")
            self.assertNotIn(b"\r", raw, f"CRLF/CR forbidden in {path}")
            text = raw.decode("utf-8")
            bad_so = [ch for ch in text if unicodedata.category(ch) == "So"]
            self.assertEqual(bad_so, [], f"unicode.So symbols forbidden in {path}: {bad_so[:5]!r}")
            if path == REPO_ROOT / "tests" / "test_w55_kitchen_renovations_carton_and_colistening.py":
                for single_meat in ("\u8089", "\u732a", "\u725b", "\u9e21", "\u9e2d", "\u7f8a", "\u9c7c", "\u867e", "\u87f9", "\u8d1d"):
                    self.assertNotIn(single_meat, text, f"Forbidden non-veg char {single_meat!r} in {path}")
            elif path not in (
                REPO_ROOT / "components" / "world" / "scripts" / "v08_universal_matter.py",
                REPO_ROOT / "components" / "world" / "scripts" / "v05_home_craft_engine.py",
            ):
                for tok in meat_compound_tokens:
                    self.assertNotIn(tok, text, f"Forbidden food token {tok!r} in {path}")

        for path in self.STRICT_NO_PRONOUN_FILES:
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("\u5343\u4ee3", text, f"Hardcoded name forbidden in {path}")
            self.assertNotIn("\u5979", text, f"Hardcoded pronoun forbidden in {path}")
            if path == REPO_ROOT / "tests" / "test_w55_kitchen_renovations_carton_and_colistening.py":
                self.assertNotIn("\u4ed6", text, f"Hardcoded pronoun forbidden in {path}")


if __name__ == "__main__":
    unittest.main()
