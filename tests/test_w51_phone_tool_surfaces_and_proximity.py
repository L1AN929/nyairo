#!/usr/bin/env python3
"""Wave 51 end-to-end tests for Phone Tool sub-action unblocking, Ch.62
REMOTE_PHONE_MESSAGE proximity guard, and GET/POST /api/phone/world/stroll.

Covers:
1. Frozen invariants (len(LIFE_UPDATE_SURFACES) == 37, GET_ROUTES == 24 untouched)
   and file hygiene (pure UTF-8 LF, zero BOM, zero CRLF, zero unicode.So emojis,
   zero forbidden pronouns/name tokens, zero meat/seafood terms).
2. Unblocked 10 safe subject v05_home_craft actions under v04_elastic_play,
   6 safe subject v05_living_town actions under v04_neighborhood,
   6 v08_living_traces actions, 4 companionship stroll actions + world_stroll
   read surface, plus Ch.133 core_fields hints -- verified both in pre-flight
   and end-to-end via phone_handler over live loopback PhoneHTTPServer.
3. All existing _PARTNER_ONLY_SUBACTIONS + newly added set_smoke_knob still
   refused with PARTNER_IMPERSONATION_REFUSED.
4. Ch.62 REMOTE_PHONE_MESSAGE proximity guard (REQUIRES_IN_ROOM_PRESENCE):
   fires ONLY on explicit remote channels (weixin / telegram / qqbot via
   platform, channel, or session_id -> lookup_session_auth_context), with
   security error precedence (PARTNER_IMPERSONATION_REFUSED /
   CLIENT_IDENTITY_REFUSED) winning first; leaves remote reads, notes,
   diary_write, camera, purchase, autonomy_rhythm, emotional_tension, and
   local channels (cli / api_server / desktop / omitted kwargs) intact.
5. GET/POST /api/phone/world/stroll HTTP route gates: 100% zero-write GET,
   CSRF + capability separation (subject_view=True vs partner door
   subject_view=False with partner_window_closed), forged identity refusal,
   and Unified Forget Barrier fail_closed on both GET and POST.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import socket
import sys
import tempfile
import unicodedata
import unittest
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
for _entry in (
    str(ROOT),
    str(ROOT / "chiyo_bundle"),
    str(ROOT / "components"),
    str(ROOT / "components" / "life" / "scripts"),
    str(ROOT / "components" / "world" / "scripts"),
    str(ROOT / "components" / "world" / "service"),
    str(ROOT / "components" / "world" / "service" / "bridge"),
    str(ROOT / "components" / "supply"),
    str(ROOT / "scripts"),
    str(Path(__file__).resolve().parent),
):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

_HERMES_VENDOR = ROOT / "vendor" / "hermes"
if _HERMES_VENDOR.exists() and str(_HERMES_VENDOR) not in sys.path:
    sys.path.append(str(_HERMES_VENDOR))
elif "agent.context_compressor" not in sys.modules:
    import types as _types

    _agent_pkg = _types.ModuleType("agent")
    _cc_mod = _types.ModuleType("agent.context_compressor")

    class _StubContextCompressor:
        def __init__(self, **kwargs: Any) -> None:
            self.kwargs = kwargs

        def on_session_reset(self) -> None:
            pass

        def get_status(self) -> dict[str, Any]:
            return {}

    _cc_mod.ContextCompressor = _StubContextCompressor  # type: ignore[attr-defined]
    sys.modules["agent"] = _agent_pkg
    sys.modules["agent.context_compressor"] = _cc_mod
    if "hermes_constants" not in sys.modules:
        _hc_mod = _types.ModuleType("hermes_constants")
        _hc_mod.get_hermes_home = lambda: Path(os.environ.get("HERMES_HOME", str(ROOT)))  # type: ignore[attr-defined]
        sys.modules["hermes_constants"] = _hc_mod

from chiyo_bundle import hermes_plugin, phone_tool  # noqa: E402
from components.phone import capability as phone_capability  # noqa: E402
from scripts import v02_wall_clock_soak as soak_runner  # noqa: E402

POSIX_ONLY = unittest.skipUnless(
    hasattr(socket, "AF_UNIX") and os.name == "posix",
    "Requires POSIX AF_UNIX/flock (run inside WSL)",
)

FORBIDDEN_PRONOUN_TOKENS: tuple[str, ...] = ("\u5979", "\u4ed6", "\u5343\u4ee3")
MEAT_SEAFOOD_TERMS: tuple[str, ...] = (
    "\u8089", "\u732a", "\u725b", "\u9e21", "\u9e2d", "\u7f8a", "\u9c7c",
    "\u867e", "\u87f9", "\u8d1d", "\u706b\u817f", "\u57f9\u6839",
    "\u9999\u80a0", "\u6392\u9aa8", "\u6d77\u9c9c",
)


def _snapshot_tree(root: Path) -> dict[str, tuple[int, int, str]]:
    snap: dict[str, tuple[int, int, str]] = {}
    if not root.exists():
        return snap
    for p in sorted(root.rglob("*")):
        if p.name.endswith((".sqlite-shm", ".sqlite-wal")):
            continue
        rel = p.relative_to(root).as_posix()
        try:
            st = p.lstat()
        except FileNotFoundError:
            continue
        if p.is_file() and not p.is_symlink():
            snap[rel] = (
                int(st.st_size),
                int(st.st_mtime_ns),
                hashlib.sha256(p.read_bytes()).hexdigest(),
            )
        else:
            dir_mtime = 0 if rel == "data" else int(st.st_mtime_ns)
            snap[rel] = (0, dir_mtime, "dir")
    return snap


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )


class TestW51StaticInvariantsAndPreflight(unittest.TestCase):
    def test_01_frozen_invariants_and_file_hygiene(self) -> None:
        self.assertEqual(len(phone_tool.LIFE_UPDATE_SURFACES), 37)
        self.assertEqual(len(soak_runner.GET_ROUTES), 24)
        self.assertEqual(len(set(soak_runner.GET_ROUTES)), 24)
        self.assertEqual(phone_tool.READ_ACTIONS.get("world_stroll"), "/api/phone/world/stroll")
        self.assertIn("world_stroll", phone_tool._SUBJECT_VIEW_READ_ACTIONS)
        self.assertIn("world_stroll", phone_tool.ACTIONS)

        owned_paths = (
            ROOT / "chiyo_bundle" / "phone_tool.py",
            ROOT / "components" / "phone" / "service.py",
            ROOT / "components" / "phone" / "server.py",
            Path(__file__).resolve(),
        )
        for path in owned_paths:
            raw = path.read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), f"UTF-8 BOM in {path}")
            self.assertNotIn(b"\r\n", raw, f"CRLF in {path}")
            self.assertNotIn(b"\r", raw, f"CR in {path}")
            text = raw.decode("utf-8")
            emojis = [ch for ch in text if unicodedata.category(ch) == "So"]
            self.assertEqual(emojis, [], f"unicode.So emoji in {path}: {emojis[:5]}")

        self_text = Path(__file__).resolve().read_text(encoding="utf-8")
        for bad in FORBIDDEN_PRONOUN_TOKENS + MEAT_SEAFOOD_TERMS:
            self.assertNotIn(bad, self_text, f"Forbidden token {bad!r} in test file")

    def test_02_hints_routing_and_partner_only_subactions(self) -> None:
        # 1) Ch.133 + 10 home_craft actions in v04_elastic_play hints & routing
        ep_hint = phone_tool._surface_supported_hint("v04_elastic_play")
        self.assertIsNotNone(ep_hint)
        assert ep_hint is not None

        ch133_actions = (
            "save_two_phrasings",
            "propose_or_respond_experiment",
            "teach_scoped_preference",
            "share_reading_notice",
            "share_distinct_annotation",
            "draw_tiebreaker_lot",
            "tear_tiebreaker_lot",
        )
        for act in ch133_actions:
            self.assertIn(act, ep_hint["subject_actions"], act)
            self.assertIn(act, ep_hint["core_fields"], act)

        home_craft_10 = (
            "export_pocket_tape",
            "import_pocket_tape",
            "plant_or_import_seed_card",
            "export_cutting_seed_card",
            "harvest_herb_leaf",
            "record_cowork_wrap_sheet",
            "prepare_special_day_keepsake",
            "mint_shortwave_callsign",
            "tune_shortwave_callsign",
            "record_pitfall_map_note",
        )
        for act in home_craft_10:
            self.assertIn(act, ep_hint["subject_actions"], act)
            self.assertIn(act, ep_hint["core_fields"], act)
            surf, path, body, cap_req = phone_tool._prepare_life_update(
                {"target_surface": "v04_elastic_play", "payload": {"action": act}},
                key=f"op_{act}",
            )
            self.assertEqual(surf, "v04_elastic_play")
            self.assertEqual(path, "/api/phone/v05/home-craft")
            self.assertTrue(cap_req)
            self.assertEqual(body["operation_key"], f"op_{act}")

        # 2) 6 living_town + 4 world_stroll actions under v04_neighborhood
        nb_hint = phone_tool._surface_supported_hint("v04_neighborhood")
        self.assertIsNotNone(nb_hint)
        assert nb_hint is not None
        living_town_6 = (
            "pick_up_on_way_home",
            "deliver_carried_item",
            "claim_or_relay_town_errand",
            "stamp_station_postmark",
            "snap_four_frame_photobooth",
            "observe_regular_taste_note",
        )
        for act in living_town_6:
            self.assertIn(act, nb_hint["subject_actions"], act)
            self.assertIn(act, nb_hint["core_fields"], act)
            surf, path, body, cap_req = phone_tool._prepare_life_update(
                {"target_surface": "v04_neighborhood", "payload": {"action": act}},
                key=f"op_{act}",
            )
            self.assertEqual(surf, "v04_neighborhood")
            self.assertEqual(path, "/api/phone/v05/living-town")
            self.assertTrue(cap_req)
            self.assertEqual(body["operation_key"], f"op_{act}")

        stroll_4 = (
            "start_walking_together",
            "pause_wait_two_minutes",
            "start_loop_stroll",
            "tick_companionship_stroll",
        )
        for act in stroll_4:
            self.assertIn(act, nb_hint["subject_actions"], act)
            self.assertIn(act, nb_hint["core_fields"], act)
            surf, path, body, cap_req = phone_tool._prepare_life_update(
                {"target_surface": "v04_neighborhood", "payload": {"action": act}},
                key=f"op_{act}",
            )
            self.assertEqual(surf, "v04_neighborhood")
            self.assertEqual(path, "/api/phone/world/stroll")
            self.assertTrue(cap_req)
            self.assertEqual(body["operation_key"], f"op_{act}")

        # 3) 6 v08_living_traces actions
        lt_hint = phone_tool._surface_supported_hint("v08_living_traces")
        self.assertIsNotNone(lt_hint)
        assert lt_hint is not None
        living_traces_6 = (
            "name_personal_corner",
            "pin_corkboard_card",
            "unpin_corkboard_card",
            "negotiate_shared_lamp_move",
            "collect_secondhand_or_reef_curio",
            "unpack_parcel_at_entrance",
        )
        for act in living_traces_6:
            self.assertIn(act, phone_tool._V08_LIVING_TRACES_OPKEY_SUBACTIONS, act)
            self.assertIn(act, phone_tool._V08_LIVING_TRACES_CAPABILITY_SUBACTIONS, act)
            self.assertIn(act, lt_hint["subject_actions"], act)
            self.assertIn(act, lt_hint["core_fields"], act)
            surf, path, body, cap_req = phone_tool._prepare_life_update(
                {"target_surface": "v08_living_traces", "payload": {"action": act}},
                key=f"op_{act}",
            )
            self.assertEqual(surf, "v08_living_traces")
            self.assertEqual(path, "/api/phone/v08/living-traces")
            self.assertTrue(cap_req)
            self.assertEqual(body["operation_key"], f"op_{act}")

        # 4) Partner-only subactions MUST remain blocked with PARTNER_IMPERSONATION_REFUSED
        partner_only_cases = (
            ("v04_elastic_play", "pack_moving_carton"),
            ("v04_elastic_play", "import_parallel_postcard"),
            ("v04_elastic_play", "signal_crumpled_draft"),
            ("v04_elastic_play", "SIGNAL_CRUMPLED_DRAFT"),
            ("v04_neighborhood", "move_partner_to_spot"),
            ("v04_neighborhood", "invite_walk_together"),
            ("v04_neighborhood", "set_smoke_knob"),
            ("v04_neighborhood", "SET_SMOKE_KNOB"),
        )
        for surf, act in partner_only_cases:
            with self.assertRaises(phone_tool.PhoneToolRefused, msg=(surf, act)) as ctx:
                phone_tool._prepare_life_update(
                    {"target_surface": surf, "payload": {"action": act}},
                    key="op_partner_refuse",
                )
            self.assertEqual(ctx.exception.reason_code, "PARTNER_IMPERSONATION_REFUSED")


@POSIX_ONLY
class TestW51LiveHttpSurfacesStrollAndProximity(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        import autonomy_rhythm_fixture as fixture

        cls.fixture = fixture
        cls._saved_env = dict(os.environ)
        os.environ["CHIYO_WORLD_LOCAL_OWNER_PHONE"] = fixture.SUBJECT
        cls.temp_dir = Path(tempfile.mkdtemp(prefix="w51-phone-surfaces-"))
        cls.server_root = cls.temp_dir / "instance"
        cls.stack = fixture.build_stack(cls.server_root, port=0)
        fixture.serve_stack(cls.stack)
        cls.base_url = cls.stack.base
        cls.cap_path, cls.cap_obj = phone_capability.issue(
            cls.stack.root,
            subject=fixture.SUBJECT,
            endpoint=cls.base_url,
        )
        cls.stack.server.set_capability(cls.cap_obj)
        cls.profile_home = cls.temp_dir / "hermes_profile"
        (cls.profile_home / "chiyo").mkdir(parents=True, exist_ok=True)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.fixture.close_stack(cls.stack)
        shutil.rmtree(cls.temp_dir, ignore_errors=True)
        os.environ.clear()
        os.environ.update(cls._saved_env)

    def setUp(self) -> None:
        self.stack.service._world_clock = lambda: datetime(
            2026, 11, 22, 15, 30, tzinfo=timezone(timedelta(hours=8))
        )
        # Clean state files that might interfere across tests
        for rel in (
            ("data", "world", "world_companionship_stroll.json"),
            ("one-day", "world-home", "data", "world", "world_companionship_stroll.json"),
            ("world", "v05_home_craft.json"),
            ("world", "v05_living_town.json"),
            ("phone", "v08_living_traces.json"),
            ("world", "v08_matter_space.json"),
            ("governance", "v02_representation_lease_forget_state.json"),
        ):
            p = self.stack.root.joinpath(*rel)
            if p.exists() or p.is_symlink():
                p.unlink()
        self._write_profile()

    def _write_profile(self, *, write_enabled: bool = True, private_artifacts: bool = True) -> None:
        cfg: dict[str, Any] = {
            "cli_owner": True,
            "local_owner_uid": os.getuid(),
            "memory": False,
            "memory_tool_policy": "restricted",
            "gateway_bindings": {
                "weixin": ["dm:owner"],
                "telegram": ["dm:owner"],
                "qqbot": ["dm:owner"],
                "api_server": ["dm:local-owner"],
                "desktop": ["dm:local-owner"],
            },
            "phone": {
                "enabled": True,
                "base_url": self.base_url,
                "profile_home": str(self.stack.root),
                "write_enabled": write_enabled,
                "private_artifacts": private_artifacts,
            },
        }
        (self.profile_home / "chiyo" / "config.json").write_text(
            json.dumps(cfg, ensure_ascii=False), encoding="utf-8"
        )

    def _call(self, action: str, *, kwargs_extra: Optional[dict[str, Any]] = None, **args: Any) -> dict[str, Any]:
        payload = {"action": action, **args}
        call_kwargs: dict[str, Any] = {"hermes_home": str(self.profile_home)}
        if kwargs_extra:
            call_kwargs.update(kwargs_extra)
        raw = phone_tool.phone_handler(payload, **call_kwargs)
        return json.loads(raw)

    def _http(
        self,
        method: str,
        path: str,
        body: Optional[dict[str, Any]] = None,
        *,
        csrf: bool = False,
        capability: Optional[str] = None,
    ) -> tuple[int, dict[str, Any]]:
        raw = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(self.base_url + path, data=raw, method=method)
        req.add_header("Accept", "application/json")
        if csrf:
            req.add_header("X-CSRF-Token", self.stack.csrf_token)
        if capability is not None:
            req.add_header("X-Phone-Capability", capability)
        if raw is not None:
            req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                return int(resp.status), json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            return int(exc.code), json.loads(exc.read().decode("utf-8"))

    def test_01_all_ten_v05_home_craft_actions_live_via_phone_handler(self) -> None:
        # 1. export_pocket_tape
        r_exp = self._call(
            "phone_life_update",
            target_surface="v04_elastic_play",
            payload={
                "action": "export_pocket_tape",
                "title_cn": "冬夜窗雨磁带",
                "rain_density": 0.6,
                "hearth_crackle": 0.3,
                "distant_train_per_hour": 2,
                "base_freq_hz": 210.0,
                "master_gain": 0.2,
                "window_open_muffle_factor": 0.65,
            },
        )
        self.assertTrue(r_exp["ok"], r_exp)
        tape_json = r_exp["result"]["action_receipt"]["tape_json"]

        # 2. import_pocket_tape
        r_imp = self._call(
            "phone_life_update",
            target_surface="v04_elastic_play",
            payload={"action": "import_pocket_tape", "tape_json": tape_json},
        )
        self.assertTrue(r_imp["ok"], r_imp)

        # 3. plant_or_import_seed_card
        r_plant = self._call(
            "phone_life_update",
            target_surface="v04_elastic_play",
            payload={
                "action": "plant_or_import_seed_card",
                "herb_kind": "mint",
                "nickname_cn": "窗台薄荷小盆",
                "grown_days": 12,
            },
        )
        self.assertTrue(r_plant["ok"], r_plant)
        pot_id = r_plant["result"]["action_receipt"]["pot"]["pot_id"]

        # 4. export_cutting_seed_card
        r_cut = self._call(
            "phone_life_update",
            target_surface="v04_elastic_play",
            payload={"action": "export_cutting_seed_card", "pot_id": pot_id},
        )
        self.assertTrue(r_cut["ok"], r_cut)

        # 5. harvest_herb_leaf
        r_harv = self._call(
            "phone_life_update",
            target_surface="v04_elastic_play",
            payload={
                "action": "harvest_herb_leaf",
                "pot_id": pot_id,
                "use_for": "冲泡温热薄荷茶",
            },
        )
        self.assertTrue(r_harv["ok"], r_harv)

        # 6. record_cowork_wrap_sheet
        r_wrap = self._call(
            "phone_life_update",
            target_surface="v04_elastic_play",
            payload={
                "action": "record_cowork_wrap_sheet",
                "duration_minutes": 35,
                "dialogue_rounds": 7,
                "focus_topic_cn": "整理今日阅读卡片索引",
                "warm_beverage_cn": "热焙大麦茶",
                "next_bookmark_cn": "下次接着整理第三节",
            },
        )
        self.assertTrue(r_wrap["ok"], r_wrap)

        # 7. prepare_special_day_keepsake
        r_keep = self._call(
            "phone_life_update",
            target_surface="v04_elastic_play",
            payload={
                "action": "prepare_special_day_keepsake",
                "occasion_kind": "solar_term",
                "title_cn": "小雪松果压花卡",
                "local_date": "2026-11-22",
            },
        )
        self.assertTrue(r_keep["ok"], r_keep)

        # 8. mint_shortwave_callsign
        r_mint = self._call(
            "phone_life_update",
            target_surface="v04_elastic_play",
            payload={"action": "mint_shortwave_callsign"},
        )
        self.assertTrue(r_mint["ok"], r_mint)
        callsign = r_mint["result"]["action_receipt"]["callsign"]

        # 9. tune_shortwave_callsign
        r_tune = self._call(
            "phone_life_update",
            target_surface="v04_elastic_play",
            payload={"action": "tune_shortwave_callsign", "callsign": callsign},
        )
        self.assertTrue(r_tune["ok"], r_tune)

        # 10. record_pitfall_map_note
        r_pit = self._call(
            "phone_life_update",
            target_surface="v04_elastic_play",
            payload={
                "action": "record_pitfall_map_note",
                "place_id": "old_bookshop",
                "note_cn": "雨天木台阶有点滑，傍晚慢些走",
                "evidence_ref": "closed_shop:old_bookshop",
            },
        )
        self.assertTrue(r_pit["ok"], r_pit)

    def test_02_all_six_v05_living_town_actions_live_via_phone_handler(self) -> None:
        # 1. pick_up_on_way_home
        r_pick = self._call(
            "phone_life_update",
            target_surface="v04_neighborhood",
            payload={
                "action": "pick_up_on_way_home",
                "spot_id": "bakery_corner",
                "item_label_cn": "黑糖燕麦吐司",
                "quantity": 1,
            },
        )
        self.assertTrue(r_pick["ok"], r_pick)

        # 2. deliver_carried_item
        r_deliv = self._call(
            "phone_life_update",
            target_surface="v04_neighborhood",
            payload={
                "action": "deliver_carried_item",
                "target_zone": "table",
                "item_index": 0,
            },
        )
        self.assertTrue(r_deliv["ok"], r_deliv)

        # 3. claim_or_relay_town_errand
        r_err = self._call(
            "phone_life_update",
            target_surface="v04_neighborhood",
            payload={
                "action": "claim_or_relay_town_errand",
                "op": "claim",
                "errand_id": "errand_bakery_loaf_01",
                "note_cn": "顺手捎一袋燕麦方包",
            },
        )
        self.assertTrue(r_err["ok"], r_err)

        # 4. stamp_station_postmark
        r_stamp = self._call(
            "phone_life_update",
            target_surface="v04_neighborhood",
            payload={
                "action": "stamp_station_postmark",
                "spot_id": "river_pier",
                "press_strength": "steady",
            },
        )
        self.assertTrue(r_stamp["ok"], r_stamp)

        # 5. snap_four_frame_photobooth
        r_photo = self._call(
            "phone_life_update",
            target_surface="v04_neighborhood",
            payload={"action": "snap_four_frame_photobooth", "split_mode": False},
        )
        self.assertTrue(r_photo["ok"], r_photo)

        # 6. observe_regular_taste_note
        r_taste = self._call(
            "phone_life_update",
            target_surface="v04_neighborhood",
            payload={
                "action": "observe_regular_taste_note",
                "regular_id": "uncle_zhou",
                "taste_note_cn": "喜欢清淡热乌龙茶",
            },
        )
        self.assertTrue(r_taste["ok"], r_taste)

    def test_03_all_six_v08_living_traces_actions_live_via_phone_handler(self) -> None:
        # 1. name_personal_corner
        r_corner = self._call(
            "phone_life_update",
            target_surface="v08_living_traces",
            payload={
                "action": "name_personal_corner",
                "zone_id": "home_desk",
                "nickname_cn": "靠窗小书桌",
                "shared_with_partner": True,
            },
        )
        self.assertTrue(r_corner["ok"], r_corner)

        # 2. pin_corkboard_card
        r_pin = self._call(
            "phone_life_update",
            target_surface="v08_living_traces",
            payload={"action": "pin_corkboard_card", "card_id": "card_w51_01"},
        )
        self.assertTrue(r_pin["ok"], r_pin)

        # 3. unpin_corkboard_card
        r_unpin = self._call(
            "phone_life_update",
            target_surface="v08_living_traces",
            payload={"action": "unpin_corkboard_card", "card_id": "card_w51_01"},
        )
        self.assertTrue(r_unpin["ok"], r_unpin)

        # 4. negotiate_shared_lamp_move
        r_lamp = self._call(
            "phone_life_update",
            target_surface="v08_living_traces",
            payload={"action": "negotiate_shared_lamp_move", "requested_zone": "window_sill"},
        )
        self.assertTrue(r_lamp["ok"], r_lamp)

        # 5. collect_secondhand_or_reef_curio
        r_curio = self._call(
            "phone_life_update",
            target_surface="v08_living_traces",
            payload={
                "action": "collect_secondhand_or_reef_curio",
                "source_kind": "secondhand",
                "day_index": 1,
            },
        )
        self.assertTrue(r_curio["ok"], r_curio)

        # 6. unpack_parcel_at_entrance
        r_parcel = self._call(
            "phone_life_update",
            target_surface="v08_living_traces",
            payload={
                "action": "unpack_parcel_at_entrance",
                "parcel_id": "parcel_w51_01",
                "item_label_cn": "棉布小手账",
                "item_kind": "paper",
                "target_parent_id": "home_desk",
                "delivered_to_entrance": True,
            },
        )
        self.assertTrue(r_parcel["ok"], r_parcel)

    def test_04_world_stroll_http_routes_zero_write_gates_and_phone_handler(self) -> None:
        # 1. GET /api/phone/world/stroll is 100% zero-write when absent
        before = _snapshot_tree(self.stack.root)
        code_g0, doc_g0 = self._http("GET", "/api/phone/world/stroll")
        self.assertEqual(code_g0, 200, doc_g0)
        self.assertEqual(doc_g0["perspective"], "partner")
        self.assertIsNone(doc_g0["active"])
        self.assertEqual(doc_g0["history_count"], 0)
        self.assertEqual(_snapshot_tree(self.stack.root), before)

        r_read0 = self._call("world_stroll")
        self.assertTrue(r_read0["ok"], r_read0)
        self.assertEqual(r_read0["result"]["perspective"], "subject")
        self.assertEqual(_snapshot_tree(self.stack.root), before)

        # 2. HTTP guards: query string, CSRF, capability, forged identity
        self.assertEqual(self._http("GET", "/api/phone/world/stroll?x=1")[0], 400)
        self.assertEqual(
            self._http("GET", "/api/phone/world/stroll", capability="wrong-cap-token")[0],
            403,
        )
        self.assertEqual(
            self._http(
                "POST",
                "/api/phone/world/stroll",
                {"action": "start_loop_stroll"},
                csrf=False,
            )[0],
            403,
        )
        self.assertEqual(
            self._http(
                "POST",
                "/api/phone/world/stroll",
                {"action": "start_loop_stroll"},
                csrf=True,
                capability="wrong-cap-token",
            )[0],
            403,
        )
        for bad_key in ("uid", "authority", "actor_side", "capability"):
            c_id, d_id = self._http(
                "POST",
                "/api/phone/world/stroll",
                {"action": "start_loop_stroll", bad_key: "forged"},
                csrf=True,
            )
            self.assertEqual(c_id, 409, (bad_key, d_id))
            self.assertIn("CLIENT_IDENTITY_REFUSED", str(d_id.get("reason_code") or ""))

        # 3. All 4 stroll actions via phone_handler
        r_walk = self._call(
            "phone_life_update",
            target_surface="v04_neighborhood",
            payload={
                "action": "start_walking_together",
                "origin_location_id": "home",
                "destination_location_id": "park",
            },
        )
        self.assertTrue(r_walk["ok"], r_walk)
        self.assertEqual(r_walk["result"]["active"]["mode"], "WALKING_TOGETHER")

        r_wait = self._call(
            "phone_life_update",
            target_surface="v04_neighborhood",
            payload={
                "action": "pause_wait_two_minutes",
                "spot_label": "便利店门口",
                "wait_seconds": 120,
            },
        )
        self.assertTrue(r_wait["ok"], r_wait)
        self.assertEqual(r_wait["result"]["active"]["mode"], "WAITING_OUTSIDE")

        r_loop = self._call(
            "phone_life_update",
            target_surface="v04_neighborhood",
            payload={
                "action": "start_loop_stroll",
                "center_location_id": "home",
                "duration_minutes": 10,
                "destination_required": False,
            },
        )
        self.assertTrue(r_loop["ok"], r_loop)
        self.assertEqual(r_loop["result"]["active"]["mode"], "LOOP_STROLL")

        r_rain = self._call(
            "phone_life_update",
            target_surface="v04_neighborhood",
            payload={"action": "tick_companionship_stroll", "rain_heavy": True},
        )
        self.assertTrue(r_rain["ok"], r_rain)
        self.assertEqual(r_rain["result"]["active"]["mode"], "WAITING_UNDER_EAVES")

        r_read1 = self._call("world_stroll")
        self.assertTrue(r_read1["ok"], r_read1)
        self.assertEqual(r_read1["result"]["active"]["mode"], "WAITING_UNDER_EAVES")

        # 4. Partner door (subject_view=False, CSRF only) closes window -> completed_solo_return
        c_part, d_part = self._http(
            "POST",
            "/api/phone/world/stroll",
            {"action": "tick_companionship_stroll", "partner_window_closed": True},
            csrf=True,
        )
        self.assertEqual(c_part, 200, d_part)
        self.assertEqual(d_part["perspective"], "partner")
        self.assertEqual(d_part["action_receipt"]["status"], "completed_solo_return")
        self.assertIsNone(d_part["active"])

        # 5. Unified Forget Barrier fail_closed on both GET and POST
        r_loop2 = self._call(
            "phone_life_update",
            target_surface="v04_neighborhood",
            payload={"action": "start_loop_stroll", "center_location_id": "home"},
        )
        self.assertTrue(r_loop2["ok"], r_loop2)

        fb_path = self.stack.root / "governance" / "v02_representation_lease_forget_state.json"
        fb_path.parent.mkdir(parents=True, exist_ok=True)
        fb_path.write_text("{corrupt-json", encoding="utf-8")

        before_fc = _snapshot_tree(self.stack.root)
        c_fc_g, d_fc_g = self._http("GET", "/api/phone/world/stroll")
        self.assertEqual(c_fc_g, 200, d_fc_g)
        self.assertTrue(d_fc_g["fail_closed"])
        self.assertTrue(d_fc_g["forget_barrier_fail_closed"])
        self.assertIsNone(d_fc_g["active"])
        self.assertEqual(_snapshot_tree(self.stack.root), before_fc)

        c_fc_p, d_fc_p = self._http(
            "POST",
            "/api/phone/world/stroll",
            {"action": "start_loop_stroll"},
            csrf=True,
        )
        self.assertEqual(c_fc_p, 503, d_fc_p)
        self.assertEqual(d_fc_p["reason_code"], "FORGET_BARRIER_FAIL_CLOSED")

    def test_05_ch62_remote_proximity_guard_precedence_and_local_unblocked(self) -> None:
        # 1. Remote channels refuse physical in-room actions with REQUIRES_IN_ROOM_PRESENCE
        remote_cases = (
            (
                {"platform": "weixin", "conversation_key": "dm:owner"},
                "world_action",
                {"world_action": "PICK_UP", "params": {"object_id": "mug_1", "slot_id": "left_hand"}},
            ),
            (
                {"platform": "telegram", "conversation_key": "dm:owner"},
                "world_action",
                {"world_action": "TOGGLE_FIXTURE", "params": {"object_id": "lamp_1", "state": "off"}},
            ),
            (
                {"platform": "qqbot", "conversation_key": "dm:owner"},
                "phone_life_update",
                {"target_surface": "stance_containment", "payload": {"action": "propose_copresence", "target_mode": "side_by_side"}},
            ),
            (
                {"channel": "wechat"},
                "phone_life_update",
                {"target_surface": "body_care", "payload": {"action": "drink", "slot": "drink"}},
            ),
            (
                {"platform": "weixin", "conversation_key": "dm:owner"},
                "phone_life_update",
                {"target_surface": "adult_intimacy", "payload": {"action": "propose_scene"}},
            ),
            (
                {"platform": "telegram", "conversation_key": "dm:owner"},
                "phone_life_update",
                {"target_surface": "v03_embodied_social", "payload": {"action": "cook_or_brew", "title": "热豆乳茶"}},
            ),
        )
        for kw, act, extra in remote_cases:
            res = self._call(act, kwargs_extra=kw, **extra)
            self.assertFalse(res["ok"], (kw, act, extra, res))
            self.assertEqual(res["reason_code"], "REQUIRES_IN_ROOM_PRESENCE", (kw, act, extra, res))

        # 2. Lazy session_id lookup via hermes_plugin.lookup_session_auth_context
        with mock.patch.object(
            hermes_plugin,
            "lookup_session_auth_context",
            return_value=("weixin", "dm:owner"),
        ):
            res_sess = self._call(
                "phone_life_update",
                kwargs_extra={"session_id": "sess-remote-wx"},
                target_surface="stance_containment",
                payload={"action": "prepare_table_dish", "title": "桂花糕"},
            )
            self.assertFalse(res_sess["ok"], res_sess)
            self.assertEqual(res_sess["reason_code"], "REQUIRES_IN_ROOM_PRESENCE")

        # 3. Security error precedence: PARTNER_IMPERSONATION_REFUSED & CLIENT_IDENTITY_REFUSED win first
        res_imp = self._call(
            "phone_life_update",
            kwargs_extra={"platform": "weixin", "conversation_key": "dm:owner"},
            target_surface="stance_containment",
            payload={"action": "partner_bring_snack", "title": "豆沙包"},
        )
        self.assertFalse(res_imp["ok"])
        self.assertEqual(res_imp["reason_code"], "PARTNER_IMPERSONATION_REFUSED")

        res_id = self._call(
            "phone_life_update",
            kwargs_extra={"platform": "weixin", "conversation_key": "dm:owner"},
            target_surface="stance_containment",
            payload={"action": "propose_copresence", "uid": 0},
        )
        self.assertFalse(res_id["ok"])
        self.assertEqual(res_id["reason_code"], "CLIENT_IDENTITY_REFUSED")

        res_wid = self._call(
            "world_action",
            kwargs_extra={"platform": "weixin", "conversation_key": "dm:owner"},
            world_action="PICK_UP",
            params={"object_id": "mug_1", "slot_id": "left_hand", "uid": 0},
        )
        self.assertFalse(res_wid["ok"])
        self.assertEqual(res_wid["reason_code"], "CLIENT_IDENTITY_REFUSED")

        # 4. Remote channels keep reads, notes, autonomy_rhythm, emotional_tension allowed
        for remote_kw in (
            {"platform": "weixin", "conversation_key": "dm:owner"},
            {"platform": "telegram", "conversation_key": "dm:owner"},
            {"platform": "qqbot", "conversation_key": "dm:owner"},
        ):
            r_world = self._call("world", kwargs_extra=remote_kw)
            self.assertTrue(r_world["ok"], (remote_kw, r_world))
            r_stroll = self._call("world_stroll", kwargs_extra=remote_kw)
            self.assertTrue(r_stroll["ok"], (remote_kw, r_stroll))

        r_note = self._call(
            "note_save",
            kwargs_extra={"platform": "weixin", "conversation_key": "dm:owner"},
            title="远程备忘",
            body="回去泡壶热茶",
        )
        self.assertTrue(r_note["ok"], r_note)

        r_em = self._call(
            "phone_life_update",
            kwargs_extra={"platform": "telegram", "conversation_key": "dm:owner"},
            target_surface="emotional_tension",
            payload={
                "action": "add_missing_note",
                "source_ref": "note_w51_1",
                "source_domain": "life",
                "kind": "FOUND",
                "summary": "路上看见风铃晃动",
            },
        )
        self.assertTrue(r_em["ok"], r_em)

        r_auto = self._call(
            "phone_life_update",
            kwargs_extra={"platform": "qqbot", "conversation_key": "dm:owner"},
            target_surface="autonomy_rhythm",
            payload={
                "action": "hold_subject_topic",
                "topic_label": "周末画展",
                "reason": "MID_TELLING",
            },
        )
        self.assertTrue(r_auto["ok"], r_auto)

        for allowed_action, allowed_extra in (
            ("world_action", {"world_action": "MOVE", "params": {"destination_location_id": "nearby_street"}}),
            ("phone_life_update", {"target_surface": "body_care", "payload": {"action": "withdraw", "slot": "drink"}}),
            ("phone_life_update", {"target_surface": "adult_intimacy", "payload": {"action": "stop_scene", "permit_id": "p_none", "reason": "rest"}}),
            ("diary_write", {"body": "远程写下一句今日随感", "operation_key": "remote-diary-1"}),
            ("purchase", {"catalog_item_id": "virtual_snack_wafer", "operation_key": "remote-buy-1"}),
            ("camera", {"scene": "雨后窗台薄荷小盆", "caption": "远程拍一张看看", "operation_key": "remote-cam-1"}),
        ):
            # Note: camera/diary/purchase/world_action may return domain refusal/success depending
            # on local fixture state, but MUST NEVER be refused by REQUIRES_IN_ROOM_PRESENCE.
            if allowed_action == "camera":
                with mock.patch.object(phone_tool, "_request", return_value=(200, {"ok": True, "status": "applied", "data": {}})):
                    r_ok = self._call(
                        allowed_action,
                        kwargs_extra={"platform": "weixin", "conversation_key": "dm:owner"},
                        **allowed_extra,
                    )
            else:
                r_ok = self._call(
                    allowed_action,
                    kwargs_extra={"platform": "weixin", "conversation_key": "dm:owner"},
                    **allowed_extra,
                )
            self.assertNotEqual(r_ok.get("reason_code"), "REQUIRES_IN_ROOM_PRESENCE", (allowed_action, r_ok))

        # 5. Local channels (cli / api_server / desktop / omitted) never trigger proximity refusal
        for local_kw in (
            {},
            {"platform": "cli"},
            {"platform": "api_server", "conversation_key": "dm:local-owner"},
            {"platform": "desktop", "conversation_key": "dm:local-owner"},
        ):
            r_local = self._call(
                "phone_life_update",
                kwargs_extra=local_kw,
                target_surface="stance_containment",
                payload={"action": "propose_copresence", "target_mode": "side_by_side", "declared_minutes": 15},
            )
            self.assertNotEqual(r_local.get("reason_code"), "REQUIRES_IN_ROOM_PRESENCE", (local_kw, r_local))


if __name__ == "__main__":
    unittest.main(verbosity=2)
