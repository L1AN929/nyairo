#!/usr/bin/env python3
"""Tests for 0.3 general object use profiles, USE_OBJECT, and real Body relief recovery."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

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

from chiyo_bundle import lived_context_bridge as context_bridge  # noqa: E402
from chiyo_bundle import phone_tool  # noqa: E402
from components.phone import capability as phone_capability  # noqa: E402
from components.phone import server as phone_server  # noqa: E402
from components.phone import service as phone_service  # noqa: E402
from components.phone import somatic_comfort_view as somatic_view  # noqa: E402
from components.phone import v08_living_traces_view as lt_view  # noqa: E402
from components.world.scripts import body_lived_needs as bln  # noqa: E402
from components.world.scripts import v08_universal_matter as matter  # noqa: E402

T0 = "2026-12-07T14:00:00+08:00"
T_LATER_10 = "2026-12-07T14:10:00+08:00"
T_LATER_40 = "2026-12-07T14:40:00+08:00"


class V08GeneralObjectUseTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="v08-gen-use-")
        self.root = Path(self._tmp.name)
        self.day_root = self.root / "day"
        self.world_home = self.root / "world_home"
        self.profile_home = self.root / "profile"
        self.day_root.mkdir(parents=True, exist_ok=True)
        self.world_home.mkdir(parents=True, exist_ok=True)
        self.profile_home.mkdir(parents=True, exist_ok=True)

        (self.day_root / "instance.json").write_text(
            json.dumps(
                {
                    "root": str(self.day_root),
                    "world_home": str(self.world_home),
                    "subject": "gen_use_test_subject",
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        self.body_dir = self.world_home / "data" / "body"
        self.body_dir.mkdir(parents=True, exist_ok=True)
        prof = bln.build_profile(hunger=0.78, thirst=0.80, toilet=0.15, body_id="body_gen_use")
        bln.save_profile(self.body_dir, prof)
        (self.body_dir / "runtime.json").write_text(
            json.dumps(
                {
                    "schema_version": "body.runtime.v2",
                    "kind": "body_runtime_state",
                    "runtime_version": "embodiment.runtime.v1",
                    "body_id": "body_gen_use",
                    "version": 1,
                    "valid_from": T0,
                    "last_advanced_at": T0,
                    "somatic": {
                        "fatigue": 0.15,
                        "activation": 0.50,
                        "comfort": 0.70,
                        "sensory_load": 0.10,
                        "tension": 0.15,
                        "warmth": 0.50,
                    },
                    "recovery": {
                        "state": "inactive",
                        "started_at": None,
                        "last_advanced_at": None,
                        "mode": None,
                        "progress": 0.0,
                        "trend": "stalled",
                    },
                    "signal_latch": {},
                    "lived_needs": bln.initial_state(prof),
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _read_body_levels(self) -> dict[str, float]:
        rt = json.loads((self.body_dir / "runtime.json").read_text(encoding="utf-8"))
        return dict(rt["lived_needs"]["levels"])

    def _start_http_and_phone_tool(self) -> tuple[phone_server.PhoneHTTPServer, int, str]:
        inst = {
            "root": str(self.day_root),
            "world_home": str(self.world_home),
            "subject": "gen_use_test_subject",
            "supply_socket": str(self.day_root / "supply.sock"),
            "private_items_artifact_id": "priv-art-1",
            "artifact_grant_id": "grant-1",
            "workspace_id": "ws-1",
        }
        svc = phone_service.PhoneService(inst, life_state_root=self.day_root)
        cap_tok = "gen-use-test-cap-0123456789"
        init_cap = phone_capability.Capability(
            token=cap_tok,
            subject=inst["subject"],
            endpoint="http://127.0.0.1:1",
            issued_at=T0,
        )
        httpd = phone_server.PhoneHTTPServer(
            ("127.0.0.1", 0),
            service=svc,
            csrf_token="gen-use-csrf",
            capability=init_cap,
        )
        port = int(httpd.server_address[1])
        httpd.set_capability(
            phone_capability.Capability(
                token=cap_tok,
                subject=inst["subject"],
                endpoint=f"http://127.0.0.1:{port}",
                issued_at=T0,
            )
        )
        chiyo_dir = self.profile_home / "chiyo"
        chiyo_dir.mkdir(parents=True, exist_ok=True)
        (chiyo_dir / "config.json").write_text(
            json.dumps(
                {
                    "day_root": str(self.day_root),
                    "gateway_bindings": {"api_server": ["dm:local-owner"]},
                    "phone": {
                        "enabled": True,
                        "write_enabled": True,
                        "private_artifacts": True,
                        "base_url": f"http://127.0.0.1:{port}",
                        "profile_home": str(self.day_root),
                        "capability": cap_tok,
                    },
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        return httpd, port, cap_tok

    def test_two_foods_apply_configured_body_relief_and_discard_is_not_intake(self) -> None:
        # Food 1: high hunger relief, 2 portions
        matter.partner_bring_item(
            self.day_root,
            {
                "object_id": "food_bento_01",
                "label_cn": "热鸡蛋便当",
                "item_kind": "prepared_food",
                "target_parent_id": "dining_table",
                "cook_state": "cooked",
                "portions": 2,
                "use_profile": {
                    "capabilities": [
                        {
                            "capability_id": "eat_bento",
                            "kind": "consume",
                            "need_effects": {"hunger": 0.42, "thirst": 0.05},
                            "warmth_effect": "warming",
                        }
                    ]
                },
            },
            now_iso=T0,
        )
        # Drink 2: thirst relief, 2 portions, consumed via USE_OBJECT
        matter.partner_bring_item(
            self.day_root,
            {
                "object_id": "drink_lemon_01",
                "label_cn": "青柠气泡水",
                "item_kind": "drink",
                "target_parent_id": "home_staging_corner",
                "portions": 2,
                "use_profile": {
                    "capabilities": [
                        {
                            "capability_id": "sip_lemon",
                            "kind": "consume",
                            "need_effects": {"thirst": 0.34},
                            "warmth_effect": "cooling",
                        }
                    ]
                },
            },
            now_iso=T0,
        )

        # Food 3: spoiled/discarded must NEVER touch Body
        matter.compose_open_act(
            self.day_root,
            {
                "intent_cn": "放入一颗快过期的饭团",
                "steps": [
                    {
                        "op": "INTRODUCE_ITEM",
                        "object_id": "bad_rice_01",
                        "label_cn": "隔夜饭团",
                        "item_kind": "prepared_food",
                        "target_parent_id": "kitchen_counter",
                        "cook_state": "cooked",
                        "portions": 1,
                        "use_profile": {
                            "capabilities": [
                                {"capability_id": "eat_bad", "kind": "consume", "need_effects": {"hunger": 0.5}}
                            ]
                        },
                    }
                ],
            },
            now_iso=T0,
        )

        r1 = matter.compose_open_act(
            self.day_root,
            {
                "intent_cn": "吃一份便当",
                "operation_key": "eat-bento-1",
                "steps": [{"op": "CONSUME_PORTION", "object_id": "food_bento_01", "portions": 1}],
            },
            now_iso=T0,
        )
        self.assertEqual(r1["status"], "applied")
        self.assertEqual(r1["body_sync_status"], "synced")
        self.assertTrue(r1["fully_settled"])
        levels_1 = self._read_body_levels()
        self.assertAlmostEqual(levels_1["hunger"], 0.78 - 0.42, places=4)
        self.assertAlmostEqual(levels_1["thirst"], 0.80 - 0.05, places=4)

        # Replay same operation_key must NOT double-deduct portions or Body
        r1_rep = matter.compose_open_act(
            self.day_root,
            {
                "intent_cn": "吃一份便当",
                "operation_key": "eat-bento-1",
                "steps": [{"op": "CONSUME_PORTION", "object_id": "food_bento_01", "portions": 1}],
            },
            now_iso=T0,
        )
        self.assertTrue(r1_rep["already_applied"])
        self.assertAlmostEqual(self._read_body_levels()["hunger"], 0.36, places=4)

        # Consume drink via generic USE_OBJECT
        r2 = matter.compose_open_act(
            self.day_root,
            {
                "intent_cn": "喝一口青柠气泡水",
                "operation_key": "drink-lemon-1",
                "steps": [{"op": "USE_OBJECT", "object_id": "drink_lemon_01", "capability_id": "sip_lemon"}],
            },
            now_iso=T0,
        )
        self.assertEqual(r2["body_sync_status"], "synced")
        self.assertEqual(r2["step_results"][0]["via_capability_id"], "sip_lemon")
        levels_2 = self._read_body_levels()
        self.assertAlmostEqual(levels_2["thirst"], 0.80 - 0.05 - 0.34, places=4)

        # Discard must not touch Body
        d_res = matter.compose_open_act(
            self.day_root,
            {
                "intent_cn": "扔掉隔夜饭团",
                "steps": [{"op": "DISCARD_ITEM", "object_id": "bad_rice_01", "reason_cn": "不吃了"}],
            },
            now_iso=T0,
        )
        self.assertEqual(d_res["body_sync_status"], "none")
        self.assertAlmostEqual(self._read_body_levels()["hunger"], 0.36, places=4)

    def test_combo_devices_and_third_runtime_config_object_no_code_changes(self) -> None:
        # Device 1 (phone-like combo): readable + device with locked resource cost=1
        matter.partner_bring_item(
            self.day_root,
            {
                "object_id": "phone_like_01",
                "label_cn": "便携电子小本",
                "item_kind": "everyday",
                "target_parent_id": "home_staging_corner",
                "use_profile": {
                    "capabilities": [
                        {
                            "capability_id": "screen_pages",
                            "kind": "readable",
                            "allowed_actors": ["subject", "partner"],
                            "pages": ["第1页：今日备忘与清单", "第2页：海边散步路线"],
                        },
                        {
                            "capability_id": "power_mode",
                            "kind": "device",
                            "allowed_actors": ["subject", "partner"],
                            "modes": ["standby", "reading", "muted"],
                            "initial_mode": "standby",
                            "resource_name_cn": "电量",
                            "resource_initial": 2,
                            "resource_cost": 1,
                        },
                    ]
                },
            },
            now_iso=T0,
        )
        # Device 2 (computer-like combo): readable + device with cooldown
        matter.compose_open_act(
            self.day_root,
            {
                "intent_cn": "摆上桌面终端",
                "steps": [
                    {
                        "op": "INTRODUCE_ITEM",
                        "object_id": "pc_like_01",
                        "label_cn": "桌面工作屏",
                        "item_kind": "everyday",
                        "target_parent_id": "dining_table",
                        "use_profile": {
                            "capabilities": [
                                {
                                    "capability_id": "manual_pages",
                                    "kind": "readable",
                                    "allowed_actors": ["subject"],
                                    "pages": ["工作屏第1页：快捷键表", "工作屏第2页：离线记录规范"],
                                },
                                {
                                    "capability_id": "screen_state",
                                    "kind": "device",
                                    "allowed_actors": ["subject"],
                                    "modes": ["sleep", "active"],
                                    "initial_mode": "sleep",
                                    "cooldown_minutes": 30,
                                },
                            ]
                        },
                    }
                ],
            },
            now_iso=T0,
        )

        # Third unseen random-named object configured purely via world-package/objects.json
        pkg_dir = self.day_root / "world-package"
        pkg_dir.mkdir(parents=True, exist_ok=True)
        (pkg_dir / "objects.json").write_text(
            json.dumps(
                {
                    "objects": [
                        {
                            "object_id": "astral_dial_998",
                            "label_cn": "星图调谐盘",
                            "location_id": "home",
                            "parent_id": "home_staging_corner",
                            "matter_profile": {"item_kind": "everyday"},
                            "use_profile": {
                                "capabilities": [
                                    {
                                        "capability_id": "dial_notes",
                                        "kind": "readable",
                                        "allowed_actors": ["subject", "partner"],
                                        "pages": ["星图甲页：猎户座刻度", "星图乙页：海平线校准"],
                                    },
                                    {
                                        "capability_id": "dial_band",
                                        "kind": "device",
                                        "allowed_actors": ["subject", "partner"],
                                        "modes": ["idle", "band_a", "band_b"],
                                        "initial_mode": "idle",
                                        "resource_name_cn": "发条",
                                        "resource_initial": 2,
                                        "resource_cost": 1,
                                    },
                                ]
                            },
                        }
                    ]
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

        # Same USE_OBJECT flow operates Device 1, Device 2, and unhardcoded Device 3!
        read1 = matter.compose_open_act(
            self.day_root,
            {
                "intent_cn": "翻看便携电子小本",
                "steps": [{"op": "USE_OBJECT", "object_id": "phone_like_01", "capability_id": "screen_pages"}],
            },
            now_iso=T0,
        )
        self.assertEqual(read1["step_results"][0]["current_page"], 1)
        self.assertEqual(read1["step_results"][0]["page_content_cn"], "第1页：今日备忘与清单")

        # Partner reads page 2 on shared phone_like_01
        read2 = matter.partner_use_shared_object(
            self.day_root,
            {"object_id": "phone_like_01", "capability_id": "screen_pages", "step_pages": 1},
            now_iso=T0,
        )
        self.assertEqual(read2["current_page"], 2)
        self.assertEqual(read2["page_content_cn"], "第2页：海边散步路线")

        # Past end refuses honestly
        with self.assertRaises(matter.V08MatterError) as end_ctx:
            matter.partner_use_shared_object(
                self.day_root,
                {"object_id": "phone_like_01", "capability_id": "screen_pages", "step_pages": 1},
                now_iso=T0,
            )
        self.assertEqual(end_ctx.exception.reason_code, "END_OF_READABLE")

        # Device 2: reads manual page 1 AND switches mode with cooldown enforced
        pc_read = matter.compose_open_act(
            self.day_root,
            {
                "intent_cn": "查看工作屏说明",
                "steps": [{"op": "USE_OBJECT", "object_id": "pc_like_01", "capability_id": "manual_pages"}],
            },
            now_iso=T0,
        )
        self.assertEqual(pc_read["step_results"][0]["current_page"], 1)
        self.assertEqual(pc_read["step_results"][0]["page_content_cn"], "工作屏第1页：快捷键表")

        pc_use = matter.compose_open_act(
            self.day_root,
            {
                "intent_cn": "切桌面工作屏",
                "steps": [{"op": "USE_OBJECT", "object_id": "pc_like_01", "capability_id": "screen_state", "mode": "active"}],
            },
            now_iso=T0,
        )
        self.assertEqual(pc_use["step_results"][0]["current_mode"], "active")
        with self.assertRaises(matter.V08MatterError) as cd_ctx:
            matter.compose_open_act(
                self.day_root,
                {
                    "intent_cn": "冷却期内再切",
                    "steps": [{"op": "USE_OBJECT", "object_id": "pc_like_01", "capability_id": "screen_state", "mode": "sleep"}],
                },
                now_iso=T_LATER_10,
            )
        self.assertEqual(cd_ctx.exception.reason_code, "COOLDOWN_ACTIVE")
        pc_after = matter.compose_open_act(
            self.day_root,
            {
                "intent_cn": "冷却后切回待机",
                "steps": [{"op": "USE_OBJECT", "object_id": "pc_like_01", "capability_id": "screen_state", "mode": "sleep"}],
            },
            now_iso=T_LATER_40,
        )
        self.assertEqual(pc_after["step_results"][0]["current_mode"], "sleep")

        # Third pure-config object executes via same USE_OBJECT & partner_use_shared_object!
        third_read = matter.compose_open_act(
            self.day_root,
            {
                "intent_cn": "看星图调谐盘第一页",
                "steps": [{"op": "USE_OBJECT", "object_id": "astral_dial_998", "capability_id": "dial_notes"}],
            },
            now_iso=T0,
        )
        self.assertEqual(third_read["step_results"][0]["page_content_cn"], "星图甲页：猎户座刻度")

        third_mode = matter.partner_use_shared_object(
            self.day_root,
            {"object_id": "astral_dial_998", "capability_id": "dial_band", "mode": "band_a"},
            now_iso=T0,
        )
        self.assertEqual(third_mode["current_mode"], "band_a")
        self.assertEqual(third_mode["resource_left"], 1)
        self.assertEqual(third_mode["resource_cost_applied"], 1)

        third_mode2 = matter.partner_use_shared_object(
            self.day_root,
            {"object_id": "astral_dial_998", "capability_id": "dial_band", "mode": "band_b"},
            now_iso=T0,
        )
        self.assertEqual(third_mode2["resource_left"], 0)
        with self.assertRaises(matter.V08MatterError) as res_ctx:
            matter.partner_use_shared_object(
                self.day_root,
                {"object_id": "astral_dial_998", "capability_id": "dial_band", "mode": "idle"},
                now_iso=T0,
            )
        self.assertEqual(res_ctx.exception.reason_code, "RESOURCE_EXHAUSTED")

    def test_negative_controls_validation_permissions_cas_and_empty_readable(self) -> None:
        # Empty readable must refuse honestly
        matter.partner_bring_item(
            self.day_root,
            {
                "object_id": "blank_pad_01",
                "label_cn": "空白小本",
                "item_kind": "paper",
                "target_parent_id": "home_staging_corner",
                "use_profile": {
                    "capabilities": [
                        {
                            "capability_id": "read_blank",
                            "kind": "readable",
                            "allowed_actors": ["subject", "partner"],
                            "pages": [],
                        }
                    ]
                },
            },
            now_iso=T0,
        )
        with self.assertRaises(matter.V08MatterError) as empty_ctx:
            matter.compose_open_act(
                self.day_root,
                {"intent_cn": "读空白本", "steps": [{"op": "USE_OBJECT", "object_id": "blank_pad_01"}]},
                now_iso=T0,
            )
        self.assertEqual(empty_ctx.exception.reason_code, "NO_READABLE_CONTENT")

        # Duplicate capability_id, bool/negative/NaN, consume partner actor all rejected
        for bad_up in (
            {"capabilities": [{"capability_id": "a", "kind": "readable", "pages": ["x"]}, {"capability_id": "a", "kind": "device", "modes": ["on"]}]},
            {"capabilities": [{"capability_id": "d1", "kind": "device", "modes": ["on"], "resource_initial": True}]},
            {"capabilities": [{"capability_id": "d2", "kind": "device", "modes": ["on"], "resource_initial": -1}]},
            {"capabilities": [{"capability_id": "d3", "kind": "device", "modes": ["on"], "resource_cost": 1}]},
            {"capabilities": [{"capability_id": "c1", "kind": "consume", "need_effects": {"hunger": float("nan")}}]},
            {"capabilities": [{"capability_id": "c2", "kind": "consume", "allowed_actors": ["partner"]}]},
        ):
            with self.assertRaises(matter.V08MatterError):
                matter.partner_bring_item(
                    self.day_root,
                    {
                        "label_cn": "非法物件",
                        "item_kind": "everyday",
                        "target_parent_id": "home_desk",
                        "use_profile": bad_up,
                    },
                    now_iso=T0,
                )

        # Caller trying to bypass resource cost or inject result state -> 400 INVALID_FIELDS
        matter.partner_bring_item(
            self.day_root,
            {
                "object_id": "lock_dev_01",
                "label_cn": "锁定耗材机",
                "item_kind": "everyday",
                "target_parent_id": "home_staging_corner",
                "use_profile": {
                    "capabilities": [
                        {
                            "capability_id": "dev_main",
                            "kind": "device",
                            "allowed_actors": ["subject", "partner"],
                            "modes": ["off", "on"],
                            "resource_initial": 2,
                            "resource_cost": 1,
                        }
                    ]
                },
            },
            now_iso=T0,
        )
        for bad_step in (
            {"op": "USE_OBJECT", "object_id": "lock_dev_01", "consume_resource": 0},
            {"op": "USE_OBJECT", "object_id": "lock_dev_01", "consume_resource": -1},
            {"op": "USE_OBJECT", "object_id": "lock_dev_01", "resource_left": 99},
            {"op": "USE_OBJECT", "object_id": "lock_dev_01", "current_mode": "on"},
        ):
            with self.assertRaises(matter.V08MatterError) as bypass_ctx:
                matter.compose_open_act(
                    self.day_root,
                    {"intent_cn": "绕过耗材", "steps": [bad_step]},
                    now_iso=T0,
                )
            self.assertEqual(bypass_ctx.exception.reason_code, "INVALID_FIELDS")

        # Capability mismatch & invalid mode & CAS revision conflict
        with self.assertRaises(matter.V08MatterError) as mis_ctx:
            matter.compose_open_act(
                self.day_root,
                {"intent_cn": "给设备翻页", "steps": [{"op": "USE_OBJECT", "object_id": "lock_dev_01", "page": 1}]},
                now_iso=T0,
            )
        self.assertEqual(mis_ctx.exception.reason_code, "CAPABILITY_NOT_SUPPORTED")

        with self.assertRaises(matter.V08MatterError) as rev_ctx:
            matter.compose_open_act(
                self.day_root,
                {
                    "intent_cn": "旧版本号执行",
                    "expected_revision": 0,
                    "steps": [{"op": "USE_OBJECT", "object_id": "lock_dev_01", "mode": "on"}],
                },
                now_iso=T0,
            )
        self.assertEqual(rev_ctx.exception.reason_code, "REVISION_CONFLICT")

        # Partner cannot call compose_open_act via HTTP view (403 FORBIDDEN_PARTNER_ACTION)
        st_code, st_body = lt_view.mutate_v08_living_traces_view(
            self.day_root,
            {"action": "compose_open_act", "intent_cn": "代用", "steps": [{"op": "USE_OBJECT", "object_id": "lock_dev_01"}]},
            actor_side="partner",
            now_iso=T0,
        )
        self.assertEqual(st_code, 403)
        self.assertEqual(st_body["reason_code"], "FORBIDDEN_PARTNER_ACTION")

        # Private drawer object invisible to partner_use_shared_object
        matter.compose_open_act(
            self.day_root,
            {
                "intent_cn": "放私密小记进抽屉",
                "steps": [
                    {
                        "op": "INTRODUCE_ITEM",
                        "object_id": "priv_pad_01",
                        "label_cn": "私密小本",
                        "item_kind": "paper",
                        "target_parent_id": "subject_private_drawer",
                        "use_profile": {
                            "capabilities": [
                                {"capability_id": "r_priv", "kind": "readable", "allowed_actors": ["subject", "partner"], "pages": ["私密页"]}
                            ]
                        },
                    }
                ],
            },
            now_iso=T0,
        )
        with self.assertRaises(matter.V08MatterError) as priv_ctx:
            matter.partner_use_shared_object(
                self.day_root,
                {"object_id": "priv_pad_01", "capability_id": "r_priv"},
                now_iso=T0,
            )
        self.assertEqual(priv_ctx.exception.reason_code, "OBJECT_NOT_FOUND")

    def test_cross_file_body_failure_and_new_process_recovery_idempotent(self) -> None:
        matter.partner_bring_item(
            self.day_root,
            {
                "object_id": "soup_recover_01",
                "label_cn": "热玉米汤",
                "item_kind": "prepared_food",
                "target_parent_id": "dining_table",
                "cook_state": "cooked",
                "portions": 2,
                "use_profile": {
                    "capabilities": [
                        {
                            "capability_id": "eat_soup",
                            "kind": "consume",
                            "need_effects": {"hunger": 0.35},
                        }
                    ]
                },
            },
            now_iso=T0,
        )

        before_hunger = self._read_body_levels()["hunger"]
        with mock.patch.object(
            somatic_view,
            "apply_lived_needs_relief",
            side_effect=RuntimeError("simulated cross-file body crash"),
        ):
            res = matter.compose_open_act(
                self.day_root,
                {
                    "intent_cn": "喝玉米汤",
                    "operation_key": "recover-soup-op-1",
                    "steps": [{"op": "CONSUME_PORTION", "object_id": "soup_recover_01", "portions": 1}],
                },
                now_iso=T0,
            )

        self.assertEqual(res["status"], "applied")
        self.assertEqual(res["body_sync_status"], "pending_retry")
        self.assertFalse(res["fully_settled"])
        self.assertEqual(res["step_results"][0]["body_relief_status"], "pending_retry")
        # HTTP envelope must report honest partial status (never full settlement while Body is pending)
        env = lt_view._compose_envelope(res, action="compose_open_act", perspective="subject")
        self.assertEqual(env["status"], "partial")
        self.assertFalse(env["fully_settled"])
        self.assertIn("身体感知同步暂未落盘", env["honest_settlement_cn"])
        # Food portion WAS deducted atomically, Body NOT yet updated
        state_mid = matter._read_state_zero_write(self.day_root)
        self.assertEqual(state_mid["matter_objects"]["soup_recover_01"]["portions_left"], 1)
        self.assertEqual(len(state_mid["pending_body_reliefs"]), 1)
        self.assertAlmostEqual(self._read_body_levels()["hunger"], before_hunger, places=4)

        # Fresh Python subprocess recovers queued relief via REAL daily tick runtime entrypoint
        # (no direct flush_pending_body_reliefs call!) and replays operation_key without double-eating!
        recovery_code = """
import json, sys
from pathlib import Path
root = Path(sys.argv[1])
day_root = Path(sys.argv[2])
for p in (str(root), str(root / "components"), str(root / "components" / "life" / "scripts"), str(root / "components" / "world" / "scripts")):
    if p not in sys.path:
        sys.path.insert(0, p)
from components.life.scripts import v02_v03_daily_loop_bridge as bridge
from components.world.scripts import v08_universal_matter as m
tick = bridge.run_v02_v03_daily_tick(day_root, now_iso=sys.argv[3])
replay = m.compose_open_act(
    day_root,
    {"intent_cn": "喝玉米汤", "operation_key": "recover-soup-op-1", "steps": [{"op": "CONSUME_PORTION", "object_id": "soup_recover_01", "portions": 1}]},
    now_iso=sys.argv[3],
)
print(json.dumps({"tick_flush": tick.get("body_relief_flush"), "replay": replay}, ensure_ascii=False))
"""
        proc = subprocess.run(
            [sys.executable, "-c", recovery_code, str(ROOT), str(self.day_root), T_LATER_10],
            capture_output=True,
            text=True,
            encoding="utf-8",
            env={**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"},
            check=True,
        )
        out = json.loads(proc.stdout.strip().splitlines()[-1])
        self.assertIsNotNone(out["tick_flush"])
        self.assertEqual(out["tick_flush"]["status"], "synced")
        self.assertEqual(out["tick_flush"]["remaining"], 0)
        self.assertTrue(out["replay"]["already_applied"])
        self.assertEqual(out["replay"]["body_sync_status"], "synced")
        self.assertTrue(out["replay"]["fully_settled"])

        state_after = matter._read_state_zero_write(self.day_root)
        self.assertEqual(state_after["matter_objects"]["soup_recover_01"]["portions_left"], 1)
        self.assertEqual(len(state_after["pending_body_reliefs"]), 0)
        self.assertAlmostEqual(self._read_body_levels()["hunger"], before_hunger - 0.35, places=4)

    def test_phone_tool_http_and_lived_context_bridge_end_to_end(self) -> None:
        import threading

        httpd, _port, _tok = self._start_http_and_phone_tool()
        t = threading.Thread(target=httpd.serve_forever, daemon=True)
        t.start()
        try:
            matter.partner_bring_item(
                self.day_root,
                {
                    "object_id": "ctx_reader_01",
                    "label_cn": "海风小读物",
                    "item_kind": "paper",
                    "target_parent_id": "home_staging_corner",
                    "use_profile": {
                        "capabilities": [
                            {
                                "capability_id": "read_sea",
                                "kind": "readable",
                                "allowed_actors": ["subject", "partner"],
                                "pages": ["第一页：潮汐记录", "第二页：灯塔值班"],
                            },
                            {
                                "capability_id": "lamp_backlight",
                                "kind": "device",
                                "allowed_actors": ["subject", "partner"],
                                "modes": ["off", "soft"],
                                "initial_mode": "off",
                            },
                        ]
                    },
                },
                now_iso=T0,
            )

            # Subject invokes phone_tool -> PhoneHTTPServer -> v08_universal_matter
            raw_res = phone_tool.phone_handler(
                {
                    "action": "phone_life_update",
                    "target_surface": "v08_living_traces",
                    "payload": {
                        "action": "compose_open_act",
                        "intent_cn": "打开海风小读物看第一页",
                        "steps": [
                            {"op": "USE_OBJECT", "object_id": "ctx_reader_01", "capability_id": "read_sea"},
                            {"op": "USE_OBJECT", "object_id": "ctx_reader_01", "capability_id": "lamp_backlight", "mode": "soft"},
                        ],
                    },
                },
                hermes_home=str(self.profile_home),
                platform="api_server",
                conversation_key="dm:local-owner",
            )
            parsed = json.loads(raw_res)
            self.assertTrue(parsed["ok"])
            step_results = parsed["result"]["step_results"]
            self.assertEqual(step_results[0]["page_content_cn"], "第一页：潮汐记录")
            self.assertEqual(step_results[1]["current_mode"], "soft")

            # Subject impersonation of partner_use_shared_object refused by phone_tool
            raw_ref = phone_tool.phone_handler(
                {
                    "action": "phone_life_update",
                    "target_surface": "v08_living_traces",
                    "payload": {"action": "partner_use_shared_object", "object_id": "ctx_reader_01"},
                },
                hermes_home=str(self.profile_home),
                platform="api_server",
                conversation_key="dm:local-owner",
            )
            ref_parsed = json.loads(raw_ref)
            self.assertFalse(ref_parsed["ok"])
            self.assertEqual(ref_parsed["reason_code"], "PARTNER_IMPERSONATION_REFUSED")

            # Honest phone_tool pending message when Body relief is pending
            soup2 = matter.partner_bring_item(
                self.day_root,
                {
                    "object_id": "ctx_tea_01",
                    "label_cn": "热大麦茶",
                    "item_kind": "drink",
                    "target_parent_id": "dining_table",
                    "portions": 1,
                    "use_profile": {
                        "capabilities": [
                            {"capability_id": "sip_tea", "kind": "consume", "need_effects": {"thirst": 0.2}}
                        ]
                    },
                },
                now_iso=T0,
            )
            self.assertEqual(soup2["object_id"], "ctx_tea_01")
            with mock.patch.object(
                somatic_view, "apply_lived_needs_relief", side_effect=RuntimeError("simulated body down")
            ):
                raw_part = phone_tool.phone_handler(
                    {
                        "action": "phone_life_update",
                        "target_surface": "v08_living_traces",
                        "operation_key": "pt-ctx-tea-pending",
                        "payload": {
                            "action": "compose_open_act",
                            "intent_cn": "喝热大麦茶",
                            "steps": [{"op": "CONSUME_PORTION", "object_id": "ctx_tea_01", "portions": 1}],
                        },
                    },
                    hermes_home=str(self.profile_home),
                    platform="api_server",
                    conversation_key="dm:local-owner",
                )
            part_parsed = json.loads(raw_part)
            self.assertTrue(part_parsed["ok"])
            self.assertEqual(part_parsed["status"], "partial")
            self.assertFalse(part_parsed["result"]["fully_settled"])
            self.assertIn("尚未完全完成", part_parsed["message"])

            # Next normal phone_tool compose_open_act flushes queued Body relief automatically!
            raw_flush = phone_tool.phone_handler(
                {
                    "action": "phone_life_update",
                    "target_surface": "v08_living_traces",
                    "operation_key": "pt-ctx-flush-next",
                    "payload": {
                        "action": "compose_open_act",
                        "intent_cn": "继续看书",
                        "steps": [{"op": "USE_OBJECT", "object_id": "ctx_reader_01", "capability_id": "read_sea", "step_pages": 1}],
                    },
                },
                hermes_home=str(self.profile_home),
                platform="api_server",
                conversation_key="dm:local-owner",
            )
            flush_parsed = json.loads(raw_flush)
            self.assertTrue(flush_parsed["ok"])
            self.assertEqual(flush_parsed["status"], "applied")
            self.assertTrue(flush_parsed["result"]["fully_settled"])
            self.assertEqual(len(matter._read_state_zero_write(self.day_root)["pending_body_reliefs"]), 0)

            # Context bridge summarizes read progress and mode zero-write
            ctx = context_bridge.build_lived_turn_context(self.profile_home, incoming_text="海风小读物看到哪了")
            self.assertIn("海风小读物读到第2/2页", ctx)
            self.assertIn("海风小读物处于soft", ctx)
        finally:
            httpd.shutdown()
            httpd.server_close()


if __name__ == "__main__":
    unittest.main()
