#!/usr/bin/env python3
"""HTTP view & action gate for ``/api/phone/v05/home-craft`` (v0.5 Ch. 67, 98, 103, 106, 112).

Contracts:
1. ``read_v05_home_craft_view``:
   - 100% zero-write on empty, non-existent, or populated ``day_root``;
   - Returns HTTP 200 envelope (mirrored top-level and ``data``) containing
     ``object_patina``, ``home_arrangement``, ``moving_carton``,
     ``parallel_postcards``, ``world_context``, ``season_solar``,
     ``allowed_actions``, ``llm_calls=0``, ``zero_write=True``.
2. ``handle_v05_home_craft_action`` / ``mutate_v05_home_craft_view``:
   - Strict per-action field allowlists and recursive forbidden identity/score
     key scan (``400 INVALID_FIELDS``);
   - Server-derived ``author_side`` from verified capability (never from body);
   - Real PNG steganographic postcard mint & import via
     ``v05_unified_world_fabric.embed_postcard_png_chunk`` /
     ``extract_postcard_png_chunk``.
"""

from __future__ import annotations

import copy
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Optional

REPO_ROOT = Path(__file__).resolve().parents[2]
_WORLD_SCRIPTS = REPO_ROOT / "components" / "world" / "scripts"
_LIFE_SCRIPTS = REPO_ROOT / "components" / "life" / "scripts"
for _entry in (str(REPO_ROOT), str(_WORLD_SCRIPTS), str(_LIFE_SCRIPTS)):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

from components.life.scripts import v02_representation_lease_forget as _rlf
from components.world.scripts import v05_home_craft_engine as hc_engine

ENDPOINT_PATH = "/api/phone/v05/home-craft"
VIEW_SCHEMA = "nyairo.v05.home_craft.v1"

FORBIDDEN_IDENTITY_KEYS: frozenset[str] = frozenset({
    "actor_side",
    "author_side",
    "proposed_by",
    "resolved_by",
    "packed_by_side",
    "minted_by_side",
    "imported_by_side",
    "actor",
    "role",
    "caller",
    "caller_side",
    "is_subject",
    "subject_capability",
    "has_subject_capability",
    "visitor_side",
    "viewer_side",
    "perspective",
    "intimacy_score",
    "affection_score",
    "favorability_score",
    "mood_score",
    "bond_score",
    "durability_pct",
    "wear_pct",
})

CRUMPLED_DRAFT_FORBIDDEN_EXACT_KEYS: frozenset[str] = frozenset({
    "text",
    "content",
    "body",
    "note",
    "note_cn",
    "draft",
    "raw_text",
    "message",
    "snippet",
    "quote",
    "summary",
    "summary_cn",
    "title",
    "title_cn",
    "html",
    "markdown",
    "file",
    "data",
    "base64",
})

CRUMPLED_DRAFT_FORBIDDEN_SUBSTRINGS: tuple[str, ...] = (
    "text",
    "content",
    "body",
    "note",
    "draft",
)

PARTNER_ALLOWED_ACTIONS: frozenset[str] = frozenset({
    "log_object_patina_or_repair",
    "propose_arrangement_change",
    "resolve_arrangement_compromise",
    "pack_moving_carton",
    "unpack_carton_item",
    "dispose_settled_carton",
    "mint_parallel_postcard",
    "import_parallel_postcard",
    "signal_crumpled_draft",
    "export_pocket_tape",
    "import_pocket_tape",
    "play_pocket_tape",
    "stop_pocket_tape",
    "tune_desk_radio",
    "share_music_box_track",
    "plant_or_import_seed_card",
    "export_cutting_seed_card",
    "harvest_herb_leaf",
    "record_cowork_wrap_sheet",
    "prepare_special_day_keepsake",
    "mint_shortwave_callsign",
    "tune_shortwave_callsign",
    "record_pitfall_map_note",
    "snap_half_frame_exposure",
    "develop_half_frame_roll",
    "update_room_moment_state",
    "settle_shared_sanctuary_layout",
    "mint_act5_commemorative_heirloom",
})

SUBJECT_ONLY_ACTIONS: frozenset[str] = frozenset({
    "log_subject_crumpled_sheet",
    "unlock_subject_creative_corner",
})

SUBJECT_FORBIDDEN_PARTNER_ONLY_ACTIONS: frozenset[str] = frozenset({
    "signal_crumpled_draft",
})

SUBJECT_ALLOWED_ACTIONS: frozenset[str] = (
    (PARTNER_ALLOWED_ACTIONS - SUBJECT_FORBIDDEN_PARTNER_ONLY_ACTIONS) | SUBJECT_ONLY_ACTIONS
)

ACTION_ALLOWED_FIELDS: dict[str, frozenset[str]] = {
    "log_object_patina_or_repair": frozenset({
        "action",
        "object_id",
        "event_kind",
        "note_cn",
        "operation_key",
    }),
    "propose_arrangement_change": frozenset({
        "action",
        "object_id",
        "target_zone",
        "reason_cn",
        "operation_key",
    }),
    "resolve_arrangement_compromise": frozenset({
        "action",
        "proposal_id",
        "decision",
        "compromise_zone",
        "note_cn",
        "operation_key",
    }),
    "pack_moving_carton": frozenset({
        "action",
        "origin_town_cn",
        "items",
        "operation_key",
    }),
    "unpack_carton_item": frozenset({
        "action",
        "carton_id",
        "item_id",
        "target_zone",
        "settle_note_cn",
        "operation_key",
    }),
    "dispose_settled_carton": frozenset({
        "action",
        "carton_id",
        "mode",
        "operation_key",
        "now_iso",
    }),
    "mint_parallel_postcard": frozenset({
        "action",
        "greeting_cn",
        "sender_label_cn",
        "town_name_cn",
        "operation_key",
    }),
    "import_parallel_postcard": frozenset({
        "action",
        "png_base64",
        "from_friend_note_cn",
        "operation_key",
    }),
    "signal_crumpled_draft": frozenset({
        "action",
        "disposal_kind",
        "operation_key",
    }),
    "export_pocket_tape": frozenset({
        "action",
        "title_cn",
        "rain_density",
        "hearth_crackle",
        "distant_train_per_hour",
        "base_freq_hz",
        "master_gain",
        "window_open_muffle_factor",
        "operation_key",
        "now_iso",
    }),
    "import_pocket_tape": frozenset({
        "action",
        "tape_json",
        "operation_key",
        "now_iso",
    }),
    "play_pocket_tape": frozenset({
        "action",
        "tape_id",
        "operation_key",
        "now_iso",
    }),
    "stop_pocket_tape": frozenset({
        "action",
        "operation_key",
        "now_iso",
    }),
    "tune_desk_radio": frozenset({
        "action",
        "station",
        "station_id",
        "powered_on",
        "tuning_offset",
        "operation_key",
        "now_iso",
    }),
    "share_music_box_track": frozenset({
        "action",
        "title",
        "title_cn",
        "duration_sec",
        "mood_note_cn",
        "operation_key",
        "now_iso",
    }),
    "plant_or_import_seed_card": frozenset({
        "action",
        "seed_json",
        "herb_kind",
        "nickname_cn",
        "grown_days",
        "operation_key",
        "now_iso",
    }),
    "export_cutting_seed_card": frozenset({
        "action",
        "pot_id",
        "operation_key",
        "now_iso",
    }),
    "harvest_herb_leaf": frozenset({
        "action",
        "pot_id",
        "use_for",
        "operation_key",
        "now_iso",
    }),
    "record_cowork_wrap_sheet": frozenset({
        "action",
        "duration_minutes",
        "dialogue_rounds",
        "focus_topic_cn",
        "warm_beverage_cn",
        "next_bookmark_cn",
        "operation_key",
        "now_iso",
    }),
    "prepare_special_day_keepsake": frozenset({
        "action",
        "occasion_kind",
        "title_cn",
        "declared_birthday_mmdd",
        "local_date",
        "operation_key",
        "now_iso",
    }),
    "mint_shortwave_callsign": frozenset({
        "action",
        "operation_key",
        "now_iso",
    }),
    "tune_shortwave_callsign": frozenset({
        "action",
        "callsign",
        "operation_key",
        "now_iso",
    }),
    "record_pitfall_map_note": frozenset({
        "action",
        "place_id",
        "note_cn",
        "color_mode",
        "evidence_ref",
        "operation_key",
        "now_iso",
    }),
    "snap_half_frame_exposure": frozenset({
        "action",
        "scene_cn",
        "start_new_roll",
        "operation_key",
        "now_iso",
    }),
    "develop_half_frame_roll": frozenset({
        "action",
        "operation_key",
        "now_iso",
    }),
    "update_room_moment_state": frozenset({
        "action",
        "sun_jar_active",
        "sun_jar_contents_cn",
        "kettle_start_boil",
        "kettle_boil_started_at",
        "kettle_reset",
        "book_title_cn",
        "book_current_page",
        "book_total_pages",
        "book_flip_delta",
        "book_flip_count",
        "outdoor_temp_c",
        "consecutive_cool_days",
        "sofa_fleece_draped",
        "rain_stopped_at",
        "eaves_material",
        "first_snow_morning",
        "outdoor_step_taken",
        "radio_powered_on",
        "radio_tuning_offset",
        "chair_tilt_deg",
        "indoor_lux",
        "outdoor_lux",
        "operation_key",
        "now_iso",
    }),
    "log_subject_crumpled_sheet": frozenset({
        "action",
        "disposal_kind",
        "project_label_cn",
        "private_note_cn",
        "desire_id",
        "season_id",
        "shared",
        "operation_key",
        "now_iso",
    }),
    "unlock_subject_creative_corner": frozenset({
        "action",
        "corner_title_cn",
        "micro_zone",
        "visibility_mode",
        "shared",
        "public_exterior_cn",
        "invited_peek_hint_cn",
        "private_interior_note_cn",
        "desire_id",
        "season_id",
        "operation_key",
        "now_iso",
    }),
    "settle_shared_sanctuary_layout": frozenset({
        "action",
        "layout_name_cn",
        "shared_zones",
        "ritual_note_cn",
        "compromise_mode",
        "desire_id",
        "season_id",
        "operation_key",
        "now_iso",
    }),
    "mint_act5_commemorative_heirloom": frozenset({
        "action",
        "title_cn",
        "inscription_cn",
        "display_zone",
        "season_index",
        "arc_summary_cn",
        "desire_id",
        "season_id",
        "operation_key",
        "now_iso",
    }),
}

_MIRRORED_DATA_KEYS: tuple[str, ...] = (
    "state_exists",
    "revision",
    "observed_at",
    "barrier_blocked",
    "barrier_fail_closed",
    "forget_barrier_fail_closed",
    "reason_code",
    "world_context",
    "season_solar",
    "object_patina",
    "home_arrangement",
    "moving_carton",
    "parallel_postcards",
    "crumpled_draft_signal",
    "subject_crumpled_sheets",
    "subject_creative_corner",
    "shared_sanctuary_layout",
    "act5_commemorative_heirlooms",
    "desire_craft_witnesses",
    "pocket_tapes",
    "pocket_tape_deck",
    "music_box_tracks",
    "co_listening",
    "herb_pots",
    "cowork_wrap_sheets",
    "cowork_wrap_sheet_active",
    "cowork_wrap_sheet_topic_cn",
    "special_day_keepsakes",
    "special_day_keepsake_title",
    "shortwave_station",
    "lunar_pulse",
    "distant_pulse",
    "pitfall_map_notes",
    "weekly_evidence_chain",
    "micro_optics_and_acoustics",
    "half_frame_roll",
    "room_moments",
    "allowed_actions",
    "action_receipt",
    "llm_calls",
    "zero_write",
)


def _error_response(
    status_code: int,
    reason_code: str,
    detail: str = "",
    *,
    extra: Optional[Mapping[str, Any]] = None,
) -> tuple[int, dict[str, Any]]:
    code_str = str(reason_code)
    body: dict[str, Any] = {
        "ok": False,
        "status": "rejected" if status_code < 500 else "unavailable",
        "command_status": "REJECTED",
        "schema": VIEW_SCHEMA,
        "endpoint": ENDPOINT_PATH,
        "reason_code": code_str,
        "error_code": code_str,
        "detail": str(detail or code_str),
        "llm_calls": 0,
        "data": {},
    }
    if extra:
        body.update(dict(extra))
    return int(status_code), body


def _scan_payload_keys_recursive(node: Any, *, depth: int = 0) -> None:
    if depth > 6:
        raise hc_engine.V05HomeCraftError(400, "INVALID_FIELDS", "Payload nesting depth exceeded")
    if isinstance(node, Mapping):
        for raw_key, raw_val in node.items():
            if not isinstance(raw_key, str) or not raw_key.strip() or raw_key != raw_key.strip():
                raise hc_engine.V05HomeCraftError(
                    400,
                    "INVALID_FIELDS",
                    f"Blank or whitespace-padded key forbidden: {raw_key!r}",
                )
            low = raw_key.lower()
            if raw_key in FORBIDDEN_IDENTITY_KEYS or low in FORBIDDEN_IDENTITY_KEYS:
                raise hc_engine.V05HomeCraftError(
                    400,
                    "INVALID_FIELDS",
                    f"Forged identity or forbidden field rejected: {raw_key!r}",
                )
            _scan_payload_keys_recursive(raw_val, depth=depth + 1)
    elif isinstance(node, (list, tuple)):
        for item in node:
            _scan_payload_keys_recursive(item, depth=depth + 1)


def _scan_crumpled_draft_raw_text_forbidden(node: Any, *, depth: int = 0) -> None:
    """Recursively reject ANY raw-text/content/body/note/draft/file/data key on signal_crumpled_draft."""
    if depth > 12:
        raise hc_engine.V05HomeCraftError(
            400,
            "RAW_TEXT_FORBIDDEN",
            "Crumpled draft disposal must never transmit raw text or content",
        )
    if isinstance(node, Mapping):
        for raw_key, raw_val in node.items():
            if isinstance(raw_key, str):
                low = raw_key.strip().lower()
                if low in CRUMPLED_DRAFT_FORBIDDEN_EXACT_KEYS or any(
                    sub in low for sub in CRUMPLED_DRAFT_FORBIDDEN_SUBSTRINGS
                ):
                    raise hc_engine.V05HomeCraftError(
                        400,
                        "RAW_TEXT_FORBIDDEN",
                        "Crumpled draft disposal must never transmit raw text or content",
                    )
            _scan_crumpled_draft_raw_text_forbidden(raw_val, depth=depth + 1)
    elif isinstance(node, (list, tuple)):
        for item in node:
            _scan_crumpled_draft_raw_text_forbidden(item, depth=depth + 1)


def _compose_envelope(
    snapshot: Mapping[str, Any],
    *,
    has_subject_capability: bool,
    read_only: bool,
    command_status: str,
    action_receipt: Optional[Mapping[str, Any]] = None,
) -> dict[str, Any]:
    data: dict[str, Any] = {
        k: copy.deepcopy(snapshot[k])
        for k in _MIRRORED_DATA_KEYS
        if k in snapshot
    }
    data["allowed_actions"] = sorted(
        SUBJECT_ALLOWED_ACTIONS if has_subject_capability else PARTNER_ALLOWED_ACTIONS
    )
    data["perspective"] = "subject" if has_subject_capability else "partner"
    data["llm_calls"] = 0
    data["zero_write"] = bool(read_only)
    if action_receipt is not None:
        data["action_receipt"] = copy.deepcopy(dict(action_receipt))

    envelope: dict[str, Any] = {
        "ok": True,
        "status": "ok",
        "command_status": command_status,
        "read_only": bool(read_only),
        "schema": VIEW_SCHEMA,
        "endpoint": ENDPOINT_PATH,
        "data": data,
    }
    for key, val in data.items():
        envelope[key] = copy.deepcopy(val)
    return envelope


def _apply_forget_barrier(
    snapshot: Mapping[str, Any],
    barrier: Mapping[str, Any],
    *,
    has_subject_capability: bool = False,
) -> dict[str, Any]:
    """Filter all home-craft collections and featured refs through the zero-write forget barrier."""
    out = copy.deepcopy(dict(snapshot))
    fail_closed = bool(barrier.get("fail_closed"))

    if isinstance(out.get("object_patina"), list):
        out["object_patina"] = hc_engine._filter_craft_list_by_barrier(out["object_patina"], barrier)

    ha = out.get("home_arrangement")
    if isinstance(ha, dict):
        if isinstance(ha.get("proposals"), list):
            ha["proposals"] = _rlf.filter_collection_by_barrier(ha["proposals"], barrier)
            ha["open_count"] = sum(
                1
                for prop in ha["proposals"]
                if isinstance(prop, Mapping)
                and str(prop.get("status") or "").strip().lower() in ("open", "pending")
            )

    mc = out.get("moving_carton")
    if isinstance(mc, dict) and isinstance(mc.get("cartons"), list):
        orig_len = len(mc["cartons"])
        mc["cartons"] = _rlf.filter_collection_by_barrier(mc["cartons"], barrier)
        if fail_closed:
            mc["unpacked_remaining_total"] = 0
        elif len(mc["cartons"]) != orig_len or barrier.get("barrier_active"):
            remaining = 0
            for carton in mc["cartons"]:
                if not isinstance(carton, Mapping):
                    continue
                items = carton.get("items")
                if isinstance(items, list):
                    remaining += sum(
                        1
                        for it in items
                        if isinstance(it, Mapping)
                        and not bool(it.get("unpacked"))
                        and str(it.get("status") or "").strip().lower() != "unpacked"
                    )
            mc["unpacked_remaining_total"] = remaining

    pp = out.get("parallel_postcards")
    if isinstance(pp, dict):
        for sub_key in ("sent", "received"):
            if isinstance(pp.get(sub_key), list):
                pp[sub_key] = _rlf.filter_collection_by_barrier(pp[sub_key], barrier)

    if out.get("crumpled_draft_signal") is not None:
        if fail_closed or _rlf.is_entity_forget_blocked(out["crumpled_draft_signal"], barrier):
            out["crumpled_draft_signal"] = None

    # Wave 60-B: Subject crumpled sheets, creative corner, shared sanctuary layout, Act 5 heirlooms
    obs_dt_w60 = hc_engine._parse_now(out.get("observed_at"))
    if "subject_crumpled_sheets" in out:
        out["subject_crumpled_sheets"] = hc_engine._project_subject_crumpled_sheets_zero_write(
            out.get("subject_crumpled_sheets"),
            now_dt=obs_dt_w60,
            barrier=barrier,
            include_subject_private=bool(has_subject_capability),
        )
    if "subject_creative_corner" in out:
        out["subject_creative_corner"] = hc_engine._project_subject_creative_corner_zero_write(
            out.get("subject_creative_corner"),
            barrier=barrier,
            include_subject_private=bool(has_subject_capability),
        )
    if "shared_sanctuary_layout" in out:
        out["shared_sanctuary_layout"] = hc_engine._project_shared_sanctuary_layout_zero_write(
            out.get("shared_sanctuary_layout"),
            barrier=barrier,
        )
    if "act5_commemorative_heirlooms" in out:
        out["act5_commemorative_heirlooms"] = hc_engine._project_act5_commemorative_heirlooms_zero_write(
            out.get("act5_commemorative_heirlooms"),
            barrier=barrier,
        )
    if "desire_craft_witnesses" in out or any(
        k in out
        for k in (
            "subject_crumpled_sheets",
            "subject_creative_corner",
            "shared_sanctuary_layout",
            "act5_commemorative_heirlooms",
        )
    ):
        out["desire_craft_witnesses"] = {
            "subject_crumpled_sheets": copy.deepcopy(out.get("subject_crumpled_sheets")),
            "subject_creative_corner": copy.deepcopy(out.get("subject_creative_corner")),
            "shared_sanctuary_layout": copy.deepcopy(out.get("shared_sanctuary_layout")),
            "act5_commemorative_heirlooms": copy.deepcopy(out.get("act5_commemorative_heirlooms") or []),
            "barrier_fail_closed": bool(fail_closed),
        }

    for list_key in (
        "pocket_tapes",
        "music_box_tracks",
        "herb_pots",
        "cowork_wrap_sheets",
        "special_day_keepsakes",
        "pitfall_map_notes",
    ):
        if isinstance(out.get(list_key), list):
            out[list_key] = hc_engine._filter_craft_list_by_barrier(out[list_key], barrier)

    if isinstance(out.get("pocket_tape_deck"), Mapping):
        if fail_closed or hc_engine._is_craft_entity_blocked(out["pocket_tape_deck"], barrier):
            out["pocket_tape_deck"] = hc_engine._empty_pocket_tape_deck()

    if isinstance(out.get("co_listening"), dict):
        cl_out = out["co_listening"]
        if fail_closed:
            cl_out["pocket_tape_deck"] = hc_engine._empty_pocket_tape_deck()
            cl_out["latest_music_box_track"] = None
            if isinstance(cl_out.get("desk_radio"), dict):
                cl_out["desk_radio"]["fm_station_id"] = None
                cl_out["desk_radio"]["fm_station_label_cn"] = ""
                cl_out["desk_radio"]["fm_freq_mhz"] = None
        else:
            mb_after = out.get("music_box_tracks") if isinstance(out.get("music_box_tracks"), list) else []
            cl_out["latest_music_box_track"] = copy.deepcopy(mb_after[-1]) if mb_after else None
            if isinstance(out.get("pocket_tape_deck"), Mapping):
                cl_out["pocket_tape_deck"] = {
                    **copy.deepcopy(dict(out["pocket_tape_deck"])),
                    "audible": bool(out["pocket_tape_deck"].get("playing")),
                    "unaffected_by_ac_blackout": True,
                }

    if isinstance(out.get("shortwave_station"), Mapping):
        if fail_closed or hc_engine._is_craft_entity_blocked(out["shortwave_station"], barrier):
            out["shortwave_station"] = hc_engine._empty_shortwave_station()

    wec = out.get("weekly_evidence_chain")
    if isinstance(wec, dict):
        if fail_closed:
            wec["stops"] = []
            wec["stop_count"] = 0
            wec["active_stop_place_id"] = None
            wec["barrier_blocked"] = True
            wec["fail_closed"] = True
        elif isinstance(wec.get("stops"), list):
            wec["stops"] = hc_engine._filter_craft_list_by_barrier(wec["stops"], barrier)
            wec["stop_count"] = len(wec["stops"])
            wec["active_stop_place_id"] = next(
                (str(s["place_id"]) for s in wec["stops"] if bool(s.get("active_now"))),
                None,
            )

    if fail_closed:
        obs_dt = hc_engine._parse_now(out.get("observed_at"))
        rc = str(out.get("reason_code") or barrier.get("integrity_code") or "FORGET_BARRIER_FAIL_CLOSED")
        out["micro_optics_and_acoustics"] = hc_engine._fail_closed_micro_optics_and_acoustics(
            obs_dt, reason_code=rc
        )
        out["half_frame_roll"] = hc_engine._empty_half_frame_roll()
        out["room_moments"] = hc_engine._fail_closed_room_moments(obs_dt, reason_code=rc)
    else:
        if isinstance(out.get("half_frame_roll"), Mapping):
            out["half_frame_roll"] = hc_engine._project_half_frame_roll_zero_write(
                out["half_frame_roll"], barrier
            )
        moa = out.get("micro_optics_and_acoustics")
        if isinstance(moa, dict):
            obg = moa.get("open_book_geometry")
            if isinstance(obg, dict):
                bt = str(obg.get("title_cn") or "")
                if bt and _rlf.is_entity_forget_blocked(bt, barrier):
                    obg["title_cn"] = ""
            dss = moa.get("dusk_scanline_and_surfaces")
            if isinstance(dss, dict) and isinstance(dss.get("tabletop_water_rings"), list):
                dss["tabletop_water_rings"] = hc_engine._filter_craft_list_by_barrier(
                    dss["tabletop_water_rings"], barrier
                )
                dss["active_ring_dry_center_ratio"] = (
                    dss["tabletop_water_rings"][0].get("ring_dry_center_ratio")
                    if dss["tabletop_water_rings"]
                    else None
                )
        rm_out = out.get("room_moments")
        if isinstance(rm_out, dict):
            jar_out = rm_out.get("window_sun_jar")
            if isinstance(jar_out, dict):
                jc = str(jar_out.get("contents_cn") or "")
                if jc and _rlf.is_entity_forget_blocked(jc, barrier):
                    jar_out["contents_cn"] = "窗台香草冷泡茶"
            for bk_key in ("open_book", "m07_open_book"):
                bk_out = rm_out.get(bk_key)
                if isinstance(bk_out, dict):
                    bt = str(bk_out.get("title_cn") or "")
                    if bt and _rlf.is_entity_forget_blocked(bt, barrier):
                        bk_out["title_cn"] = ""

    sheets_after = out.get("cowork_wrap_sheets") if isinstance(out.get("cowork_wrap_sheets"), list) else []
    out["cowork_wrap_sheet_active"] = (not fail_closed) and len(sheets_after) > 0
    out["cowork_wrap_sheet_topic_cn"] = (
        str(sheets_after[-1].get("focus_topic_cn") or "") if (not fail_closed and sheets_after) else ""
    )
    keepsakes_after = (
        out.get("special_day_keepsakes") if isinstance(out.get("special_day_keepsakes"), list) else []
    )
    out["special_day_keepsake_title"] = (
        str(keepsakes_after[-1].get("title_cn") or "") if (not fail_closed and keepsakes_after) else ""
    )

    if fail_closed:
        out["barrier_blocked"] = True
        out["barrier_fail_closed"] = True
        out["forget_barrier_fail_closed"] = True

    return out


def read_v05_home_craft_view(
    day_root: Path | str,
    *,
    has_subject_capability: bool = False,
    now_iso: Optional[str] = None,
) -> tuple[int, dict[str, Any]]:
    """Read v0.5 Home Craft snapshot with 100% zero disk writes and unified forget barrier enforcement."""
    try:
        barrier = _rlf.load_unified_forget_barrier_readonly(day_root)
        snap = _apply_forget_barrier(
            hc_engine.read_home_craft_snapshot(
                day_root,
                now_iso=now_iso,
                include_subject_private=bool(has_subject_capability),
            ),
            barrier,
            has_subject_capability=bool(has_subject_capability),
        )
        return 200, _compose_envelope(
            snap,
            has_subject_capability=bool(has_subject_capability),
            read_only=True,
            command_status="READ",
        )
    except hc_engine.V05HomeCraftError as exc:
        return _error_response(exc.status_code, exc.reason_code, exc.detail)


def handle_v05_home_craft_action(
    day_root: Path | str,
    payload: Any,
    *,
    has_subject_capability: bool = False,
    now_iso: Optional[str] = None,
) -> tuple[int, dict[str, Any]]:
    """Validate strict field allowlist & identity boundaries, then mutate home-craft state."""
    actor_side = "subject" if bool(has_subject_capability) else "partner"
    if not isinstance(payload, Mapping) or len(payload) == 0:
        return _error_response(400, "INVALID_FIELDS", "Payload must be a non-empty JSON object")
    try:
        if payload.get("action") == "signal_crumpled_draft" and not has_subject_capability:
            _scan_crumpled_draft_raw_text_forbidden(payload)
        _scan_payload_keys_recursive(payload)
        raw_action = payload.get("action")
        if not isinstance(raw_action, str) or not raw_action.strip() or raw_action != raw_action.strip():
            raise hc_engine.V05HomeCraftError(400, "INVALID_FIELDS", "Field 'action' must be a non-empty string")
        action = raw_action
        if action not in ACTION_ALLOWED_FIELDS:
            raise hc_engine.V05HomeCraftError(400, "INVALID_FIELDS", f"Unknown action: {action!r}")
        allowed_actions = SUBJECT_ALLOWED_ACTIONS if has_subject_capability else PARTNER_ALLOWED_ACTIONS
        if action not in allowed_actions:
            return _error_response(
                403,
                "FORBIDDEN_ACTOR_SIDE",
                f"Action {action!r} is forbidden for actor_side={actor_side!r}",
            )
        if action == "signal_crumpled_draft":
            _scan_crumpled_draft_raw_text_forbidden(payload)
        if action == "share_music_box_track":
            for raw_k, raw_v in payload.items():
                k_low = str(raw_k).lower()
                if isinstance(raw_v, (bytes, bytearray)) or any(
                    tok in k_low for tok in ("audio", "pcm", "wav", "mp3", "bytes", "blob", "base64", "data")
                ):
                    raise hc_engine.V05HomeCraftError(
                        400,
                        "RAW_AUDIO_FORBIDDEN",
                        f"Raw audio payload field {raw_k!r} is forbidden; music box shares metadata only",
                    )
                if any(tok in k_low for tok in ("path", "file", "uri", "url")):
                    raise hc_engine.V05HomeCraftError(
                        400,
                        "PATH_LEAK_FORBIDDEN",
                        f"Local filesystem path field {raw_k!r} is forbidden; music box shares metadata only",
                    )
        unknown = sorted(set(payload.keys()) - ACTION_ALLOWED_FIELDS[action])
        if unknown:
            raise hc_engine.V05HomeCraftError(
                400,
                "INVALID_FIELDS",
                f"Unknown fields for {action!r}: {unknown}",
            )

        receipt: dict[str, Any]
        if action == "log_object_patina_or_repair":
            receipt = hc_engine.log_object_patina_or_repair(
                day_root,
                object_id=payload.get("object_id"),
                event_kind=payload.get("event_kind"),
                note_cn=payload.get("note_cn"),
                author_side=actor_side,
                operation_key=payload.get("operation_key"),
                now_iso=now_iso,
            )
        elif action == "propose_arrangement_change":
            receipt = hc_engine.propose_arrangement_change(
                day_root,
                object_id=payload.get("object_id"),
                target_zone=payload.get("target_zone"),
                reason_cn=payload.get("reason_cn"),
                author_side=actor_side,
                operation_key=payload.get("operation_key"),
                now_iso=now_iso,
            )
        elif action == "resolve_arrangement_compromise":
            receipt = hc_engine.resolve_arrangement_compromise(
                day_root,
                proposal_id=payload.get("proposal_id"),
                decision=payload.get("decision"),
                compromise_zone=payload.get("compromise_zone"),
                note_cn=payload.get("note_cn", ""),
                author_side=actor_side,
                operation_key=payload.get("operation_key"),
                now_iso=now_iso,
            )
        elif action == "pack_moving_carton":
            receipt = hc_engine.pack_moving_carton(
                day_root,
                origin_town_cn=payload.get("origin_town_cn"),
                items=payload.get("items"),
                author_side=actor_side,
                operation_key=payload.get("operation_key"),
                now_iso=now_iso,
            )
        elif action == "unpack_carton_item":
            receipt = hc_engine.unpack_carton_item(
                day_root,
                carton_id=payload.get("carton_id"),
                item_id=payload.get("item_id"),
                target_zone=payload.get("target_zone"),
                settle_note_cn=payload.get("settle_note_cn", ""),
                author_side=actor_side,
                operation_key=payload.get("operation_key"),
                now_iso=now_iso,
            )
        elif action == "dispose_settled_carton":
            eff_now = now_iso if now_iso is not None else payload.get("now_iso")
            receipt = hc_engine.dispose_settled_carton(
                day_root,
                carton_id=payload.get("carton_id"),
                mode=payload.get("mode", "fold_under_bed"),
                author_side=actor_side,
                operation_key=payload.get("operation_key"),
                now_iso=eff_now,
            )
        elif action == "mint_parallel_postcard":
            receipt = hc_engine.mint_parallel_postcard(
                day_root,
                greeting_cn=payload.get("greeting_cn"),
                sender_label_cn=payload.get("sender_label_cn"),
                town_name_cn=payload.get("town_name_cn"),
                author_side=actor_side,
                operation_key=payload.get("operation_key"),
                now_iso=now_iso,
            )
        elif action == "import_parallel_postcard":
            receipt = hc_engine.import_parallel_postcard(
                day_root,
                png_base64=payload.get("png_base64"),
                from_friend_note_cn=payload.get("from_friend_note_cn", ""),
                author_side=actor_side,
                operation_key=payload.get("operation_key"),
                now_iso=now_iso,
            )
        elif action == "signal_crumpled_draft":
            receipt = hc_engine.signal_crumpled_draft(
                day_root,
                disposal_kind=payload.get("disposal_kind"),
                author_side=actor_side,
                operation_key=payload.get("operation_key"),
                now_iso=now_iso,
            )
        elif action == "export_pocket_tape":
            eff_now = now_iso if now_iso is not None else payload.get("now_iso")
            receipt = hc_engine.export_pocket_tape(
                day_root,
                title_cn=payload.get("title_cn"),
                rain_density=payload.get("rain_density", 0.5),
                hearth_crackle=payload.get("hearth_crackle", 0.35),
                distant_train_per_hour=payload.get("distant_train_per_hour", 2),
                base_freq_hz=payload.get("base_freq_hz", 220.0),
                master_gain=payload.get("master_gain", 0.18),
                window_open_muffle_factor=payload.get("window_open_muffle_factor", 0.65),
                author_side=actor_side,
                operation_key=payload.get("operation_key"),
                now_iso=eff_now,
            )
        elif action == "import_pocket_tape":
            eff_now = now_iso if now_iso is not None else payload.get("now_iso")
            receipt = hc_engine.import_pocket_tape(
                day_root,
                tape_json=payload.get("tape_json"),
                author_side=actor_side,
                operation_key=payload.get("operation_key"),
                now_iso=eff_now,
            )
        elif action == "play_pocket_tape":
            eff_now = now_iso if now_iso is not None else payload.get("now_iso")
            receipt = hc_engine.play_pocket_tape(
                day_root,
                tape_id=payload.get("tape_id"),
                author_side=actor_side,
                operation_key=payload.get("operation_key"),
                now_iso=eff_now,
            )
        elif action == "stop_pocket_tape":
            eff_now = now_iso if now_iso is not None else payload.get("now_iso")
            receipt = hc_engine.stop_pocket_tape(
                day_root,
                author_side=actor_side,
                operation_key=payload.get("operation_key"),
                now_iso=eff_now,
            )
        elif action == "tune_desk_radio":
            eff_now = now_iso if now_iso is not None else payload.get("now_iso")
            receipt = hc_engine.tune_desk_radio(
                day_root,
                station=payload.get("station"),
                station_id=payload.get("station_id"),
                powered_on=payload.get("powered_on"),
                tuning_offset=payload.get("tuning_offset"),
                author_side=actor_side,
                operation_key=payload.get("operation_key"),
                now_iso=eff_now,
            )
        elif action == "share_music_box_track":
            eff_now = now_iso if now_iso is not None else payload.get("now_iso")
            receipt = hc_engine.share_music_box_track(
                day_root,
                title=payload.get("title"),
                title_cn=payload.get("title_cn"),
                duration_sec=payload.get("duration_sec"),
                mood_note_cn=payload.get("mood_note_cn", ""),
                author_side=actor_side,
                operation_key=payload.get("operation_key"),
                now_iso=eff_now,
            )
        elif action == "plant_or_import_seed_card":
            eff_now = now_iso if now_iso is not None else payload.get("now_iso")
            receipt = hc_engine.plant_or_import_seed_card(
                day_root,
                herb_kind=payload.get("herb_kind"),
                seed_json=payload.get("seed_json"),
                nickname_cn=payload.get("nickname_cn"),
                grown_days=payload.get("grown_days"),
                author_side=actor_side,
                operation_key=payload.get("operation_key"),
                now_iso=eff_now,
            )
        elif action == "export_cutting_seed_card":
            eff_now = now_iso if now_iso is not None else payload.get("now_iso")
            receipt = hc_engine.export_cutting_seed_card(
                day_root,
                pot_id=payload.get("pot_id"),
                author_side=actor_side,
                operation_key=payload.get("operation_key"),
                now_iso=eff_now,
            )
        elif action == "harvest_herb_leaf":
            eff_now = now_iso if now_iso is not None else payload.get("now_iso")
            receipt = hc_engine.harvest_herb_leaf(
                day_root,
                pot_id=payload.get("pot_id"),
                use_for=payload.get("use_for"),
                author_side=actor_side,
                operation_key=payload.get("operation_key"),
                now_iso=eff_now,
            )
        elif action == "record_cowork_wrap_sheet":
            eff_now = now_iso if now_iso is not None else payload.get("now_iso")
            receipt = hc_engine.record_cowork_wrap_sheet(
                day_root,
                duration_minutes=payload.get("duration_minutes", 0),
                dialogue_rounds=payload.get("dialogue_rounds", 0),
                focus_topic_cn=payload.get("focus_topic_cn"),
                warm_beverage_cn=payload.get("warm_beverage_cn", "温焙大麦茶"),
                next_bookmark_cn=payload.get("next_bookmark_cn"),
                author_side=actor_side,
                operation_key=payload.get("operation_key"),
                now_iso=eff_now,
            )
        elif action == "prepare_special_day_keepsake":
            eff_now = now_iso if now_iso is not None else payload.get("now_iso")
            receipt = hc_engine.prepare_special_day_keepsake(
                day_root,
                occasion_kind=payload.get("occasion_kind"),
                title_cn=payload.get("title_cn"),
                declared_birthday_mmdd=payload.get("declared_birthday_mmdd"),
                local_date=payload.get("local_date"),
                author_side=actor_side,
                operation_key=payload.get("operation_key"),
                now_iso=eff_now,
            )
        elif action == "mint_shortwave_callsign":
            eff_now = now_iso if now_iso is not None else payload.get("now_iso")
            receipt = hc_engine.mint_shortwave_callsign(
                day_root,
                operation_key=payload.get("operation_key"),
                author_side=actor_side,
                now_iso=eff_now,
            )
        elif action == "tune_shortwave_callsign":
            eff_now = now_iso if now_iso is not None else payload.get("now_iso")
            receipt = hc_engine.tune_shortwave_callsign(
                day_root,
                callsign=payload.get("callsign"),
                operation_key=payload.get("operation_key"),
                author_side=actor_side,
                now_iso=eff_now,
            )
        elif action == "record_pitfall_map_note":
            eff_now = now_iso if now_iso is not None else payload.get("now_iso")
            receipt = hc_engine.record_pitfall_map_note(
                day_root,
                place_id=payload.get("place_id"),
                note_cn=payload.get("note_cn"),
                color_mode=payload.get("color_mode"),
                evidence_ref=payload.get("evidence_ref", ""),
                actor_side=actor_side,
                operation_key=payload.get("operation_key"),
                now_iso=eff_now,
            )
        elif action == "snap_half_frame_exposure":
            eff_now = now_iso if now_iso is not None else payload.get("now_iso")
            receipt = hc_engine.snap_half_frame_exposure(
                day_root,
                scene_cn=payload.get("scene_cn"),
                start_new_roll=payload.get("start_new_roll", False),
                author_side=actor_side,
                operation_key=payload.get("operation_key"),
                now_iso=eff_now,
            )
        elif action == "develop_half_frame_roll":
            eff_now = now_iso if now_iso is not None else payload.get("now_iso")
            receipt = hc_engine.develop_half_frame_roll(
                day_root,
                author_side=actor_side,
                operation_key=payload.get("operation_key"),
                now_iso=eff_now,
            )
        elif action == "update_room_moment_state":
            eff_now = now_iso if now_iso is not None else payload.get("now_iso")
            receipt = hc_engine.update_room_moment_state(
                day_root,
                sun_jar_active=payload.get("sun_jar_active"),
                sun_jar_contents_cn=payload.get("sun_jar_contents_cn"),
                kettle_start_boil=payload.get("kettle_start_boil"),
                kettle_boil_started_at=payload.get("kettle_boil_started_at"),
                kettle_reset=payload.get("kettle_reset"),
                book_title_cn=payload.get("book_title_cn"),
                book_current_page=payload.get("book_current_page"),
                book_total_pages=payload.get("book_total_pages"),
                book_flip_delta=payload.get("book_flip_delta"),
                book_flip_count=payload.get("book_flip_count"),
                outdoor_temp_c=payload.get("outdoor_temp_c"),
                consecutive_cool_days=payload.get("consecutive_cool_days"),
                sofa_fleece_draped=payload.get("sofa_fleece_draped"),
                rain_stopped_at=payload.get("rain_stopped_at"),
                eaves_material=payload.get("eaves_material"),
                first_snow_morning=payload.get("first_snow_morning"),
                outdoor_step_taken=payload.get("outdoor_step_taken"),
                radio_powered_on=payload.get("radio_powered_on"),
                radio_tuning_offset=payload.get("radio_tuning_offset"),
                chair_tilt_deg=payload.get("chair_tilt_deg"),
                indoor_lux=payload.get("indoor_lux"),
                outdoor_lux=payload.get("outdoor_lux"),
                author_side=actor_side,
                operation_key=payload.get("operation_key"),
                now_iso=eff_now,
            )
        elif action == "log_subject_crumpled_sheet":
            eff_now = now_iso if now_iso is not None else payload.get("now_iso")
            receipt = hc_engine.log_subject_crumpled_sheet(
                day_root,
                disposal_kind=payload.get("disposal_kind", "wastebasket"),
                project_label_cn=payload.get("project_label_cn", ""),
                private_note_cn=payload.get("private_note_cn", ""),
                desire_id=payload.get("desire_id", ""),
                season_id=payload.get("season_id", ""),
                shared=payload.get("shared", False),
                author_side=actor_side,
                operation_key=payload.get("operation_key"),
                now_iso=eff_now,
            )
        elif action == "unlock_subject_creative_corner":
            eff_now = now_iso if now_iso is not None else payload.get("now_iso")
            receipt = hc_engine.unlock_subject_creative_corner(
                day_root,
                corner_title_cn=payload.get("corner_title_cn"),
                micro_zone=payload.get("micro_zone", "desk"),
                visibility_mode=payload.get("visibility_mode", "private_nook"),
                shared=payload.get("shared"),
                public_exterior_cn=payload.get("public_exterior_cn", ""),
                invited_peek_hint_cn=payload.get("invited_peek_hint_cn", ""),
                private_interior_note_cn=payload.get("private_interior_note_cn", ""),
                desire_id=payload.get("desire_id", ""),
                season_id=payload.get("season_id", ""),
                author_side=actor_side,
                operation_key=payload.get("operation_key"),
                now_iso=eff_now,
            )
        elif action == "settle_shared_sanctuary_layout":
            eff_now = now_iso if now_iso is not None else payload.get("now_iso")
            receipt = hc_engine.settle_shared_sanctuary_layout(
                day_root,
                layout_name_cn=payload.get("layout_name_cn"),
                shared_zones=payload.get("shared_zones"),
                ritual_note_cn=payload.get("ritual_note_cn", ""),
                compromise_mode=payload.get("compromise_mode", "co_arranged"),
                desire_id=payload.get("desire_id", ""),
                season_id=payload.get("season_id", ""),
                author_side=actor_side,
                operation_key=payload.get("operation_key"),
                now_iso=eff_now,
            )
        elif action == "mint_act5_commemorative_heirloom":
            eff_now = now_iso if now_iso is not None else payload.get("now_iso")
            receipt = hc_engine.mint_act5_commemorative_heirloom(
                day_root,
                title_cn=payload.get("title_cn"),
                inscription_cn=payload.get("inscription_cn", ""),
                display_zone=payload.get("display_zone", "entryway_shelf"),
                season_index=payload.get("season_index", 1),
                arc_summary_cn=payload.get("arc_summary_cn", ""),
                desire_id=payload.get("desire_id", ""),
                season_id=payload.get("season_id", ""),
                author_side=actor_side,
                operation_key=payload.get("operation_key"),
                now_iso=eff_now,
            )
        else:
            raise hc_engine.V05HomeCraftError(400, "INVALID_FIELDS", f"Unsupported action: {action!r}")

        eff_snap_now = now_iso if now_iso is not None else payload.get("now_iso")
        barrier = _rlf.load_unified_forget_barrier_readonly(day_root)
        snap = _apply_forget_barrier(
            hc_engine.read_home_craft_snapshot(
                day_root,
                now_iso=eff_snap_now,
                include_subject_private=bool(has_subject_capability),
            ),
            barrier,
            has_subject_capability=bool(has_subject_capability),
        )
        return 200, _compose_envelope(
            snap,
            has_subject_capability=bool(has_subject_capability),
            read_only=False,
            command_status="APPLIED",
            action_receipt=receipt,
        )
    except hc_engine.V05HomeCraftError as exc:
        return _error_response(exc.status_code, exc.reason_code, exc.detail)
    except (TypeError, ValueError) as exc:
        return _error_response(400, "INVALID_FIELDS", str(exc))


def mutate_v05_home_craft_view(
    day_root: Path | str,
    payload: Any,
    *,
    actor_side: str = "partner",
    now_iso: Optional[str] = None,
) -> tuple[int, dict[str, Any]]:
    norm = str(actor_side or "partner").strip().lower()
    if norm == "her":
        norm = "subject"
    if norm not in ("partner", "subject"):
        return _error_response(403, "FORBIDDEN_ACTOR_SIDE", f"Unsupported actor_side: {actor_side!r}")
    return handle_v05_home_craft_action(
        day_root,
        payload,
        has_subject_capability=(norm == "subject"),
        now_iso=now_iso,
    )


__all__ = [
    "ACTION_ALLOWED_FIELDS",
    "CRUMPLED_DRAFT_FORBIDDEN_EXACT_KEYS",
    "CRUMPLED_DRAFT_FORBIDDEN_SUBSTRINGS",
    "ENDPOINT_PATH",
    "FORBIDDEN_IDENTITY_KEYS",
    "PARTNER_ALLOWED_ACTIONS",
    "SUBJECT_ALLOWED_ACTIONS",
    "SUBJECT_FORBIDDEN_PARTNER_ONLY_ACTIONS",
    "SUBJECT_ONLY_ACTIONS",
    "VIEW_SCHEMA",
    "handle_v05_home_craft_action",
    "mutate_v05_home_craft_view",
    "read_v05_home_craft_view",
]
