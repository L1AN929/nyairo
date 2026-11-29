#!/usr/bin/env python3
"""HTTP view & action gate for ``/api/phone/v05/living-town`` (v0.5 Ch. 117-129).

Contracts:
1. ``read_v05_living_town_view``:
   - 100% zero-write on empty, non-existent, or populated ``day_root``;
   - Returns HTTP 200 envelope (mirrored top-level and ``data``) containing
     ``elevation_map``, ``overlook_sightlines``, ``ground_strata``, ``alley_kitten``,
     ``rare_spectacle``, ``third_spaces``, ``regulars``, ``chalkboard_and_favors``,
     ``partner_presence``, ``ta_presence``, ``umbrella_reunion``, ``world_context``,
     ``allowed_actions``, ``llm_calls=0``, ``zero_write=True``.
2. ``handle_v05_living_town_action`` / ``mutate_v05_living_town_view``:
   - Strict per-action field allowlists and recursive forbidden identity/score key scan
     (``400 INVALID_FIELDS``);
   - Strict role gate (``403 FORBIDDEN_ACTOR_SIDE``) for subject-only actions
     (``set_subject_town_state``, ``advance_town_pulse``).
"""

from __future__ import annotations

import copy
import json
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
from components.world.scripts import v05_living_town_engine as lt_engine

ENDPOINT_PATH = "/api/phone/v05/living-town"
VIEW_SCHEMA = "nyairo.v05.living_town.v1"

FORBIDDEN_IDENTITY_KEYS: frozenset[str] = frozenset({
    "actor_side",
    "author_side",
    "left_by_side",
    "actor",
    "role",
    "caller",
    "caller_side",
    "is_subject",
    "subject_capability",
    "has_subject_capability",
    "visitor_side",
    "perspective",
    "intimacy_score",
    "affection_score",
    "favorability_score",
    "mood_score",
    "bond_score",
})

PARTNER_ALLOWED_ACTIONS: frozenset[str] = frozenset({
    "move_partner_to_spot",
    "invite_walk_together",
    "visit_third_space",
    "log_neighbor_favor",
    "claim_surplus_bag",
    "greet_or_feed_kitten",
    "leave_drifting_book",
    "borrow_or_annotate_drifting_book",
    "post_bulletin_followup",
    "set_smoke_knob",
    "pick_up_on_way_home",
    "deliver_carried_item",
    "claim_or_relay_town_errand",
    "stamp_station_postmark",
    "snap_four_frame_photobooth",
    "observe_regular_taste_note",
    "interact_town_moment",
    "bench_two_min_pause",
    "use_town_footbath",
    "borrow_shop_umbrella",
    "return_shop_umbrella",
    "unlock_shortcut_from_curio_note",
    "attempt_keeper_desire_challenge",
    "record_street_temptation_witness",
    "record_secret_grove_desire_witness",
    "record_act5_plaza_milestone_witness",
})

SUBJECT_ONLY_ACTIONS: frozenset[str] = frozenset({
    "set_subject_town_state",
    "advance_town_pulse",
})

SUBJECT_ALLOWED_ACTIONS: frozenset[str] = PARTNER_ALLOWED_ACTIONS | SUBJECT_ONLY_ACTIONS

ACTION_ALLOWED_FIELDS: dict[str, frozenset[str]] = {
    "move_partner_to_spot": frozenset({
        "action",
        "target_spot_id",
        "spot_id",
        "bringing_umbrella",
        "carried_heavy_count",
        "companion_note",
        "carried_kind",
        "operation_key",
    }),
    "invite_walk_together": frozenset({
        "action",
        "target_spot_id",
        "spot_id",
        "bringing_umbrella",
        "carried_heavy_count",
        "companion_note",
        "operation_key",
    }),
    "visit_third_space": frozenset({
        "action",
        "spot_id",
        "garment_name_cn",
        "carried_kind",
        "note_cn",
        "operation_key",
    }),
    "log_neighbor_favor": frozenset({
        "action",
        "regular_id",
        "favor_kind",
        "note_cn",
        "operation_key",
    }),
    "claim_surplus_bag": frozenset({
        "action",
        "operation_key",
    }),
    "greet_or_feed_kitten": frozenset({
        "action",
        "interaction_kind",
        "spot_id",
        "nickname",
        "note_cn",
        "operation_key",
    }),
    "set_subject_town_state": frozenset({
        "action",
        "ta_location_id",
        "solo_walk_lock",
        "resting",
        "sleeping",
        "sick",
        "refusal_lock_active",
        "returning_home_progress",
        "companion_note",
        "neighbor_encounter",
        "third_space_trace",
        "operation_key",
    }),
    "advance_town_pulse": frozenset({
        "action",
        "elapsed_hours",
        "weather_override",
        "days_lived_override",
        "yesterday_gale",
        "rainy_streak_days",
        "operation_key",
    }),
    "leave_drifting_book": frozenset({
        "action",
        "book_title",
        "slip_note_cn",
        "spot_id",
        "operation_key",
    }),
    "borrow_or_annotate_drifting_book": frozenset({
        "action",
        "book_id",
        "op",
        "margin_note_cn",
        "operation_key",
    }),
    "post_bulletin_followup": frozenset({
        "action",
        "notice_id",
        "title_cn",
        "followup_cn",
        "operation_key",
    }),
    "set_smoke_knob": frozenset({
        "action",
        "smoke_knob",
        "operation_key",
    }),
    "pick_up_on_way_home": frozenset({
        "action",
        "spot_id",
        "item_label_cn",
        "quantity",
        "operation_key",
    }),
    "deliver_carried_item": frozenset({
        "action",
        "target_zone",
        "item_index",
        "item_label_cn",
        "operation_key",
    }),
    "claim_or_relay_town_errand": frozenset({
        "action",
        "op",
        "errand_id",
        "note_cn",
        "operation_key",
    }),
    "stamp_station_postmark": frozenset({
        "action",
        "spot_id",
        "press_strength",
        "close_notebook_immediately",
        "elapsed_seconds_before_close",
        "operation_key",
    }),
    "snap_four_frame_photobooth": frozenset({
        "action",
        "split_mode",
        "operation_key",
    }),
    "observe_regular_taste_note": frozenset({
        "action",
        "regular_id",
        "taste_note_cn",
        "open_thread",
        "operation_key",
    }),
    "interact_town_moment": frozenset({
        "action",
        "moment_kind",
        "spot_id",
        "venue_id",
        "choice",
        "drink_label_cn",
        "rejoin_stroll",
        "duration_minutes",
        "shortcut_id",
        "book_title",
        "margin_note_cn",
        "note_cn",
        "operation_key",
    }),
    "bench_two_min_pause": frozenset({
        "action",
        "spot_id",
        "venue_id",
        "drink_label_cn",
        "rejoin_stroll",
        "note_cn",
        "operation_key",
    }),
    "use_town_footbath": frozenset({
        "action",
        "spot_id",
        "duration_minutes",
        "note_cn",
        "operation_key",
    }),
    "borrow_shop_umbrella": frozenset({
        "action",
        "venue_id",
        "spot_id",
        "note_cn",
        "operation_key",
    }),
    "return_shop_umbrella": frozenset({
        "action",
        "venue_id",
        "spot_id",
        "note_cn",
        "operation_key",
    }),
    "unlock_shortcut_from_curio_note": frozenset({
        "action",
        "shortcut_id",
        "book_title",
        "margin_note_cn",
        "spot_id",
        "operation_key",
    }),
    "attempt_keeper_desire_challenge": frozenset({
        "action",
        "regular_id",
        "desire_id",
        "challenge_mode",
        "swap_item_ref",
        "book_id",
        "note_cn",
        "operation_key",
    }),
    "record_street_temptation_witness": frozenset({
        "action",
        "temptation_id",
        "item_name_cn",
        "spot_id",
        "outcome",
        "desire_id",
        "price_jpy",
        "note_cn",
        "operation_key",
    }),
    "record_secret_grove_desire_witness": frozenset({
        "action",
        "desire_id",
        "glint_kind",
        "territory_mode",
        "carried_kind",
        "note_cn",
        "weather_override",
        "operation_key",
    }),
    "record_act5_plaza_milestone_witness": frozenset({
        "action",
        "milestone_title_cn",
        "desire_id",
        "spot_id",
        "showcase_kind",
        "eleventh_hour_twist_cn",
        "resolution_note_cn",
        "season_index",
        "witness_regular_ids",
        "weather_override",
        "operation_key",
    }),
}

_MIRRORED_DATA_KEYS: tuple[str, ...] = (
    "state_exists",
    "revision",
    "observed_at",
    "barrier_fail_closed",
    "world_context",
    "season_solar",
    "town_bylaws",
    "ferry_and_lamps",
    "world_director",
    "elevation_map",
    "overlook_sightlines",
    "stereo_layers",
    "town_moments",
    "ground_strata",
    "alley_kitten",
    "rare_spectacle",
    "third_spaces",
    "station_stamp",
    "photobooth_strips",
    "regulars",
    "regular_movements",
    "chalkboard_and_favors",
    "partner_presence",
    "ta_presence",
    "umbrella_reunion",
    "sound_scent_map",
    "drifting_bookbox",
    "bulletin_followups",
    "desire_witnesses",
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
        raise lt_engine.V05LivingTownError(400, "INVALID_FIELDS", "Payload nesting depth exceeded")
    if isinstance(node, Mapping):
        for raw_key, raw_val in node.items():
            if not isinstance(raw_key, str) or not raw_key.strip() or raw_key != raw_key.strip():
                raise lt_engine.V05LivingTownError(
                    400,
                    "INVALID_FIELDS",
                    f"Blank or whitespace-padded key forbidden: {raw_key!r}",
                )
            low = raw_key.lower()
            if raw_key in FORBIDDEN_IDENTITY_KEYS or low in FORBIDDEN_IDENTITY_KEYS:
                raise lt_engine.V05LivingTownError(
                    400,
                    "INVALID_FIELDS",
                    f"Forged identity or forbidden field rejected: {raw_key!r}",
                )
            _scan_payload_keys_recursive(raw_val, depth=depth + 1)
    elif isinstance(node, (list, tuple)):
        for item in node:
            _scan_payload_keys_recursive(item, depth=depth + 1)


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


def _probe_mainline_privacy_zero_write(day_root: Optional[Path | str]) -> tuple[bool, set[str], bool]:
    """Return ``(unshared_mainline_active, unshared_ids, private_nook_unshared)`` strictly zero-write."""
    if day_root is None:
        return False, set(), False
    try:
        raw_root = Path(day_root)
        if lt_engine._is_symlink_or_reparse(raw_root):
            return True, set(), True
        try:
            resolved_root = lt_engine._instance_paths.resolve_instance_paths(raw_root).day_root
        except Exception:
            resolved_root = raw_root
        for r in (resolved_root, raw_root):
            if lt_engine._is_symlink_or_reparse(r):
                return True, set(), True
            life_dir = r / "life"
            ml_file = life_dir / "v06_desire_mainline.json"
            if (
                lt_engine._is_symlink_or_reparse(life_dir)
                or lt_engine._is_symlink_or_reparse(ml_file)
                or not lt_engine._is_within_realpath(r, ml_file)
            ):
                return True, set(), True
            if not ml_file.is_file():
                continue
            doc = json.loads(ml_file.read_text(encoding="utf-8"))
            if not isinstance(doc, Mapping):
                continue
            cur = doc.get("current_season") if isinstance(doc.get("current_season"), Mapping) else {}
            unshared_ids: set[str] = set()
            is_unshared = (
                doc.get("shared") is False
                or (bool(cur) and cur.get("shared") is False)
            )
            if is_unshared:
                for k in ("season_id", "mainline_id", "desire_id", "id"):
                    v = cur.get(k) or doc.get(k)
                    if isinstance(v, str) and v.strip():
                        unshared_ids.add(v.strip())
                od = cur.get("open_drawer") if isinstance(cur.get("open_drawer"), Mapping) else {}
                for slot in od.values():
                    if isinstance(slot, Mapping):
                        for sk in ("id", "desire_id"):
                            sv = slot.get(sk)
                            if isinstance(sv, str) and sv.strip():
                                unshared_ids.add(sv.strip())
            terr = cur.get("territory") if isinstance(cur.get("territory"), Mapping) else {}
            tmode = str(terr.get("territory_mode") or "").strip().lower()
            priv_nook = tmode == "private_nook" and not bool(terr.get("corner_shared"))
            return is_unshared, unshared_ids, priv_nook
    except Exception:
        return False, set(), False
    return False, set(), False


def _apply_forget_barrier(
    snapshot: Mapping[str, Any],
    barrier: Mapping[str, Any],
    *,
    has_subject_capability: bool = False,
    day_root: Optional[Path | str] = None,
) -> dict[str, Any]:
    """Filter all living-town item collections and featured refs through the zero-write forget barrier."""
    out = copy.deepcopy(dict(snapshot))
    fail_closed = bool(barrier.get("fail_closed"))
    unshared_ml, unshared_ml_ids, priv_nook_unshared = (
        (False, set(), False)
        if has_subject_capability
        else _probe_mainline_privacy_zero_write(day_root)
    )

    for list_key in ("regulars", "drifting_bookbox", "bulletin_followups", "sound_scent_map", "encounters", "photobooth_strips"):
        if isinstance(out.get(list_key), list):
            out[list_key] = _rlf.filter_collection_by_barrier(out[list_key], barrier)

    if isinstance(out.get("regulars"), list):
        for reg_row in out["regulars"]:
            if not isinstance(reg_row, dict):
                continue
            nb = reg_row.get("thin_notebook")
            if isinstance(nb, dict):
                if fail_closed:
                    nb["taste"] = []
                    nb["known_taste_notes"] = []
                    nb["thread"] = None
                    nb["open_thread"] = None
                    nb["worry"] = ""
                    nb["shop_worry_today"] = ""
                else:
                    if isinstance(nb.get("known_taste_notes"), list):
                        kept_t = [t for t in nb["known_taste_notes"] if not _rlf.is_entity_forget_blocked(str(t), barrier)]
                        nb["known_taste_notes"] = kept_t
                        nb["taste"] = list(kept_t)
                        reg_row["known_taste_notes"] = list(kept_t)
                    if nb.get("open_thread") and _rlf.is_entity_forget_blocked(str(nb["open_thread"]), barrier):
                        nb["open_thread"] = None
                        nb["thread"] = None
                        reg_row["open_thread"] = None

    rmov = out.get("regular_movements")
    if isinstance(rmov, dict):
        if fail_closed:
            rmov["active_errands"] = []
            rmov["by_regular"] = {}
            rmov["shop_openings"] = {}
            pcr = rmov.get("porch_cloth_rescue")
            if isinstance(pcr, dict):
                pcr["last_event"] = None
        else:
            if isinstance(rmov.get("active_errands"), list):
                rmov["active_errands"] = _rlf.filter_collection_by_barrier(rmov["active_errands"], barrier)
            if isinstance(rmov.get("by_regular"), dict):
                rmov["by_regular"] = {
                    rk: rv
                    for rk, rv in rmov["by_regular"].items()
                    if not _rlf.is_entity_forget_blocked(str(rk), barrier)
                    and not _rlf.is_entity_forget_blocked(rv, barrier)
                }

    st_stamp = out.get("station_stamp")
    if isinstance(st_stamp, dict):
        if fail_closed:
            st_stamp["latest"] = None
            st_stamp["stamps"] = []
            st_stamp["count"] = 0
        elif isinstance(st_stamp.get("stamps"), list):
            kept_s = _rlf.filter_collection_by_barrier(st_stamp["stamps"], barrier)
            st_stamp["stamps"] = kept_s
            st_stamp["count"] = len(kept_s)
            st_stamp["latest"] = kept_s[-1] if kept_s else None

    caf = out.get("chalkboard_and_favors")
    if isinstance(caf, dict):
        for sub_key in ("recent_favors", "active_courtesies", "encounters", "notices"):
            if isinstance(caf.get(sub_key), list):
                caf[sub_key] = _rlf.filter_collection_by_barrier(caf[sub_key], barrier)

    ts = out.get("third_spaces")
    if isinstance(ts, dict):
        if isinstance(ts.get("recent_third_space_visits"), list):
            ts["recent_third_space_visits"] = _rlf.filter_collection_by_barrier(
                ts["recent_third_space_visits"], barrier
            )
        overlook = ts.get("hillside_overlook")
        if isinstance(overlook, dict) and isinstance(overlook.get("visible_landmarks"), list):
            overlook["visible_landmarks"] = _rlf.filter_collection_by_barrier(
                overlook["visible_landmarks"], barrier
            )
        laund = ts.get("coin_laundromat")
        if isinstance(laund, dict) and laund.get("last_pocket_find") is not None:
            if fail_closed or _rlf.is_entity_forget_blocked(laund["last_pocket_find"], barrier):
                laund["last_pocket_find"] = None
        if isinstance(ts.get("photobooth_strips"), list):
            ts["photobooth_strips"] = [] if fail_closed else _rlf.filter_collection_by_barrier(ts["photobooth_strips"], barrier)
        ts_st = ts.get("station_stamp")
        if isinstance(ts_st, dict):
            if fail_closed:
                ts_st["latest"] = None
                ts_st["stamps"] = []
                ts_st["count"] = 0
            elif isinstance(ts_st.get("stamps"), list):
                kept_ts_s = _rlf.filter_collection_by_barrier(ts_st["stamps"], barrier)
                ts_st["stamps"] = kept_ts_s
                ts_st["count"] = len(kept_ts_s)
                ts_st["latest"] = kept_ts_s[-1] if kept_ts_s else None

    sight = out.get("overlook_sightlines")
    if isinstance(sight, dict) and isinstance(sight.get("visible_landmarks"), list):
        sight["visible_landmarks"] = _rlf.filter_collection_by_barrier(
            sight["visible_landmarks"], barrier
        )

    strata = out.get("ground_strata")
    if isinstance(strata, dict) and isinstance(strata.get("grove_visits"), list):
        if fail_closed:
            strata["grove_visits"] = []
            strata["grove_visit_count"] = 0
        else:
            strata["grove_visits"] = lt_engine._filter_grove_visits_by_barrier(
                strata["grove_visits"],
                barrier,
                include_private_nook=bool(has_subject_capability),
            )
            strata["grove_visit_count"] = len(strata["grove_visits"])

    emap = out.get("elevation_map")
    if isinstance(emap, dict) and isinstance(emap.get("discovered_shortcuts"), list):
        emap["discovered_shortcuts"] = _rlf.filter_collection_by_barrier(
            emap["discovered_shortcuts"], barrier
        )

    slayers = out.get("stereo_layers")
    if isinstance(slayers, dict):
        if fail_closed:
            slayers["barrier_fail_closed"] = True
            slayers["sea_of_clouds_visible"] = False
            for sub_k in ("night_terrace", "stepping_stones", "viaduct_acoustic_layer", "microclimate_advection"):
                if isinstance(slayers.get(sub_k), dict) and "note_cn" in slayers[sub_k]:
                    slayers[sub_k]["note_cn"] = ""
            for sub_k in ("valley_mist", "ridge_sunlight"):
                if isinstance(slayers.get(sub_k), dict) and "scent_cn" in slayers[sub_k]:
                    slayers[sub_k]["scent_cn"] = ""
        else:
            madv = slayers.get("microclimate_advection")
            if isinstance(madv, dict) and isinstance(madv.get("advected_scent_tags"), list):
                madv["advected_scent_tags"] = [
                    t for t in madv["advected_scent_tags"] if not _rlf.is_entity_forget_blocked(str(t), barrier)
                ]

    tmom = out.get("town_moments")
    if isinstance(tmom, dict):
        if fail_closed:
            tmom["barrier_fail_closed"] = True
            tmom["loaned_umbrella_venue_id"] = None
            tmom["train_cars_passing_cn"] = ""
            tmom["beacon_note_cn"] = ""
            tmom["sea_of_clouds_visible"] = False
            for sub_k, ref_field in (
                ("railway_crossing", "last_pause"),
                ("bench_two_min_pause", "last_pause"),
                ("footbath_spot", "last_used"),
                ("shop_umbrella", "last_event"),
                ("damp_park_bench", "last_resolution"),
                ("missed_market_chalk_trace", "last_observed"),
                ("curio_shortcut_note", "last_curio_note"),
            ):
                sub_d = tmom.get(sub_k)
                if isinstance(sub_d, dict):
                    sub_d[ref_field] = None
                    if "note_cn" in sub_d:
                        sub_d["note_cn"] = ""
                    if sub_k == "shop_umbrella":
                        sub_d["loaned_umbrella_venue_id"] = None
                        sub_d["borrowed_active"] = False
                    if sub_k == "curio_shortcut_note":
                        sub_d["unlocked_shortcuts"] = []
                    if sub_k == "missed_market_chalk_trace":
                        sub_d["active"] = False
                        sub_d["chalk_trace_cn"] = ""
            fw = tmom.get("distant_sea_fireworks")
            if isinstance(fw, dict):
                fw["active"] = False
                fw["audible"] = False
                fw["visible"] = False
                fw["heard"] = False
                fw["note_cn"] = ""
        else:
            if tmom.get("loaned_umbrella_venue_id") and _rlf.is_entity_forget_blocked(
                str(tmom["loaned_umbrella_venue_id"]), barrier
            ):
                tmom["loaned_umbrella_venue_id"] = None
                if isinstance(tmom.get("shop_umbrella"), dict):
                    tmom["shop_umbrella"]["loaned_umbrella_venue_id"] = None
                    tmom["shop_umbrella"]["borrowed_active"] = False
            for sub_k, ref_field in (
                ("railway_crossing", "last_pause"),
                ("bench_two_min_pause", "last_pause"),
                ("footbath_spot", "last_used"),
                ("shop_umbrella", "last_event"),
                ("damp_park_bench", "last_resolution"),
                ("missed_market_chalk_trace", "last_observed"),
                ("curio_shortcut_note", "last_curio_note"),
            ):
                sub_d = tmom.get(sub_k)
                if isinstance(sub_d, dict) and sub_d.get(ref_field) is not None:
                    if _rlf.is_entity_forget_blocked(sub_d[ref_field], barrier):
                        sub_d[ref_field] = None
            curio_d = tmom.get("curio_shortcut_note")
            if isinstance(curio_d, dict) and isinstance(curio_d.get("unlocked_shortcuts"), list):
                curio_d["unlocked_shortcuts"] = [
                    s for s in curio_d["unlocked_shortcuts"] if not _rlf.is_entity_forget_blocked(str(s), barrier)
                ]

    if out.get("rare_spectacle") is not None:
        if fail_closed or _rlf.is_entity_forget_blocked(out["rare_spectacle"], barrier):
            out["rare_spectacle"] = None

    wd = out.get("world_director")
    if isinstance(wd, dict):
        def _filter_director_beats(raw_beats: Any) -> list[dict[str, Any]]:
            if not isinstance(raw_beats, list):
                return []
            kept_b: list[dict[str, Any]] = []
            for beat in raw_beats:
                if not isinstance(beat, Mapping):
                    continue
                if lt_engine._is_desire_witness_row_blocked(beat, barrier):
                    continue
                if not has_subject_capability:
                    if (
                        unshared_ml
                        or beat.get("shared") is False
                        or beat.get("mainline_shared") is False
                        or beat.get("is_private") is True
                        or beat.get("private") is True
                    ):
                        continue
                    bid_desire = str(beat.get("desire_id") or beat.get("season_id") or "").strip()
                    if bid_desire and bid_desire in unshared_ml_ids:
                        continue
                    if (
                        str(beat.get("beat_kind") or "") == "secret_grove_glint"
                        and (
                            priv_nook_unshared
                            or (
                                str(beat.get("territory_mode") or "") == "private_nook"
                                and not bool(beat.get("corner_shared"))
                            )
                        )
                    ):
                        continue
                kept_b.append(copy.deepcopy(dict(beat)))
            return kept_b

        if fail_closed:
            wd["barrier_fail_closed"] = True
            wd["lived_echo_fuel"] = {}
            wd["desire_beats"] = []
            if "desire_witness_beats" in wd:
                wd["desire_witness_beats"] = []
            dr = wd.get("desire_reactive")
            if isinstance(dr, dict):
                dr["barrier_fail_closed"] = True
                dr["desire_active"] = False
                dr["active_act"] = None
                dr["beats"] = []
                dr["vetoed_beats"] = []
                dr["beat_count"] = 0
            ds = wd.get("daily_sheet")
            if isinstance(ds, dict):
                ds["chalkboard_lines"] = []
                ds["planned_errands"] = []
                ds["desire_beats"] = []
                ds["local_3part_fallback_cn"] = ""
        else:
            if isinstance(wd.get("desire_beats"), list):
                wd["desire_beats"] = _filter_director_beats(wd["desire_beats"])
            if isinstance(wd.get("desire_witness_beats"), list):
                wd["desire_witness_beats"] = _filter_director_beats(wd["desire_witness_beats"])
            dr = wd.get("desire_reactive")
            if isinstance(dr, dict):
                if isinstance(dr.get("beats"), list):
                    dr["beats"] = _filter_director_beats(dr["beats"])
                    dr["beat_count"] = len(dr["beats"])
                if isinstance(dr.get("vetoed_beats"), list):
                    dr["vetoed_beats"] = _filter_director_beats(dr["vetoed_beats"])
                if not has_subject_capability and unshared_ml:
                    dr["desire_active"] = False
                    dr["active_act"] = None
            ds = wd.get("daily_sheet")
            if isinstance(ds, dict):
                for lkey in ("chalkboard_lines", "planned_errands"):
                    if isinstance(ds.get(lkey), list):
                        ds[lkey] = _rlf.filter_collection_by_barrier(ds[lkey], barrier)
                if isinstance(ds.get("desire_beats"), list):
                    ds["desire_beats"] = _filter_director_beats(ds["desire_beats"])
            fuel = wd.get("lived_echo_fuel")
            if isinstance(fuel, dict):
                for fkey, fval in list(fuel.items()):
                    if isinstance(fval, list):
                        fuel[fkey] = _rlf.filter_collection_by_barrier(fval, barrier)
                    elif isinstance(fval, dict) and _rlf.is_entity_forget_blocked(fval, barrier):
                        fuel[fkey] = None

    for ref_key in ("partner_presence", "ta_presence", "umbrella_reunion", "alley_kitten"):
        sub = out.get(ref_key)
        if isinstance(sub, dict):
            if ref_key == "partner_presence":
                if fail_closed:
                    sub["partner_carry_slot"] = []
                    sub["held_errand_id"] = None
                    sub["held_errand"] = None
                    sub["street_corner_bump"] = None
                    sub["home_drop_notes"] = []
                else:
                    if isinstance(sub.get("partner_carry_slot"), list):
                        sub["partner_carry_slot"] = _rlf.filter_collection_by_barrier(sub["partner_carry_slot"], barrier)
                    if isinstance(sub.get("home_drop_notes"), list):
                        sub["home_drop_notes"] = _rlf.filter_collection_by_barrier(sub["home_drop_notes"], barrier)
                    if sub.get("held_errand_id") and _rlf.is_entity_forget_blocked(str(sub["held_errand_id"]), barrier):
                        sub["held_errand_id"] = None
                        sub["held_errand"] = None
                    if isinstance(sub.get("street_corner_bump"), dict) and _rlf.is_entity_forget_blocked(sub["street_corner_bump"], barrier):
                        sub["street_corner_bump"] = None
            if fail_closed or _rlf.is_entity_forget_blocked(sub, barrier):
                for txt_key in ("companion_note", "note_cn", "last_seen_note"):
                    if txt_key in sub:
                        sub[txt_key] = ""
                for id_key in ("encounter_id", "trace_id", "event_id", "source_id"):
                    if id_key in sub:
                        sub[id_key] = None

    dw = out.get("desire_witnesses")
    if isinstance(dw, dict):
        if fail_closed:
            dw["barrier_fail_closed"] = True
            dw["keeper_challenges"] = []
            dw["street_temptations"] = []
            dw["secret_grove_witnesses"] = []
            dw["plaza_milestones"] = []
            dw["keeper_obsession_links"] = []
            dw["street_temptation_catalog"] = []
            dw["unlocked_keeper_ids"] = []
            dw["temptation_count"] = 0
            dw["secret_grove_witness_count"] = 0
            dw["plaza_milestone_count"] = 0
            dw["latest_plaza_milestone"] = None
        else:
            for lkey in (
                "keeper_challenges",
                "street_temptations",
                "secret_grove_witnesses",
                "plaza_milestones",
                "keeper_obsession_links",
                "street_temptation_catalog",
            ):
                if isinstance(dw.get(lkey), list):
                    dw[lkey] = _rlf.filter_collection_by_barrier(dw[lkey], barrier)
            if isinstance(dw.get("secret_grove_witnesses"), list) and not has_subject_capability:
                for srow in dw["secret_grove_witnesses"]:
                    if (
                        isinstance(srow, dict)
                        and str(srow.get("territory_mode") or "") == "private_nook"
                        and not bool(srow.get("shared"))
                    ):
                        srow["note_cn"] = ""
                        srow["private_redacted"] = True
            if isinstance(dw.get("unlocked_keeper_ids"), list):
                dw["unlocked_keeper_ids"] = [
                    kid for kid in dw["unlocked_keeper_ids"]
                    if not _rlf.is_entity_forget_blocked(str(kid), barrier)
                ]
            dw["temptation_count"] = len(dw.get("street_temptations") or [])
            dw["secret_grove_witness_count"] = len(dw.get("secret_grove_witnesses") or [])
            pms = dw.get("plaza_milestones") if isinstance(dw.get("plaza_milestones"), list) else []
            dw["plaza_milestone_count"] = len(pms)
            dw["latest_plaza_milestone"] = copy.deepcopy(pms[-1]) if pms else None
    return out


def read_v05_living_town_view(
    day_root: Path | str,
    *,
    has_subject_capability: bool = False,
    now_iso: Optional[str] = None,
    facing_direction: Optional[str] = None,
    sleeping: Optional[bool] = None,
) -> tuple[int, dict[str, Any]]:
    """Read v0.5 Living Town snapshot with 100% zero disk writes and unified forget barrier enforcement."""
    try:
        barrier = _rlf.load_unified_forget_barrier_readonly(day_root)
        snap = _apply_forget_barrier(
            lt_engine.read_living_town_snapshot(
                day_root,
                now_iso=now_iso,
                facing_direction=facing_direction,
                sleeping=sleeping,
                include_private_nook=bool(has_subject_capability),
            ),
            barrier,
            has_subject_capability=bool(has_subject_capability),
            day_root=day_root,
        )
        return 200, _compose_envelope(
            snap,
            has_subject_capability=bool(has_subject_capability),
            read_only=True,
            command_status="READ",
        )
    except lt_engine.V05LivingTownError as exc:
        return _error_response(exc.status_code, exc.reason_code, exc.detail)


def handle_v05_living_town_action(
    day_root: Path | str,
    payload: Any,
    *,
    has_subject_capability: bool = False,
    now_iso: Optional[str] = None,
) -> tuple[int, dict[str, Any]]:
    """Validate strict field allowlist & role boundaries, then mutate living-town state."""
    actor_side = "subject" if bool(has_subject_capability) else "partner"
    if not isinstance(payload, Mapping) or len(payload) == 0:
        return _error_response(400, "INVALID_FIELDS", "Payload must be a non-empty JSON object")
    try:
        _scan_payload_keys_recursive(payload)
        raw_action = payload.get("action")
        if not isinstance(raw_action, str) or not raw_action.strip() or raw_action != raw_action.strip():
            raise lt_engine.V05LivingTownError(400, "INVALID_FIELDS", "Field 'action' must be a non-empty string")
        action = raw_action
        if action not in ACTION_ALLOWED_FIELDS:
            raise lt_engine.V05LivingTownError(400, "INVALID_FIELDS", f"Unknown action: {action!r}")
        allowed_actions = SUBJECT_ALLOWED_ACTIONS if has_subject_capability else PARTNER_ALLOWED_ACTIONS
        if action not in allowed_actions:
            return _error_response(
                403,
                "FORBIDDEN_ACTOR_SIDE",
                f"Action {action!r} is subject-only and forbidden for actor_side={actor_side!r}",
            )
        unknown = sorted(set(payload.keys()) - ACTION_ALLOWED_FIELDS[action])
        if unknown:
            raise lt_engine.V05LivingTownError(
                400,
                "INVALID_FIELDS",
                f"Unknown fields for {action!r}: {unknown}",
            )

        receipt: dict[str, Any]
        if action == "move_partner_to_spot":
            target = payload.get("target_spot_id") or payload.get("spot_id") or ""
            receipt = lt_engine.move_partner_to_spot(
                day_root,
                target_spot_id=str(target),
                bringing_umbrella=bool(payload.get("bringing_umbrella", False)),
                carried_heavy_count=int(payload.get("carried_heavy_count", 0) or 0),
                companion_note=str(payload.get("companion_note") or ""),
                carried_kind=str(payload.get("carried_kind") or "empty"),
                now_iso=now_iso,
            )
        elif action == "invite_walk_together":
            target = payload.get("target_spot_id") or payload.get("spot_id") or ""
            receipt = lt_engine.invite_walk_together(
                day_root,
                target_spot_id=str(target),
                bringing_umbrella=bool(payload.get("bringing_umbrella", False)),
                carried_heavy_count=int(payload.get("carried_heavy_count", 0) or 0),
                companion_note=str(payload.get("companion_note") or ""),
                now_iso=now_iso,
            )
        elif action == "visit_third_space":
            receipt = lt_engine.visit_third_space(
                day_root,
                spot_id=str(payload.get("spot_id") or ""),
                visitor_side=actor_side,
                garment_name_cn=str(payload.get("garment_name_cn") or "棉布外套"),
                carried_kind=str(payload.get("carried_kind") or "empty"),
                note_cn=str(payload.get("note_cn") or ""),
                now_iso=now_iso,
            )
        elif action == "log_neighbor_favor":
            receipt = lt_engine.log_neighbor_favor(
                day_root,
                regular_id=str(payload.get("regular_id") or ""),
                favor_kind=str(payload.get("favor_kind") or "return_umbrella"),
                note_cn=str(payload.get("note_cn") or ""),
                actor_side=actor_side,
                now_iso=now_iso,
            )
        elif action == "claim_surplus_bag":
            receipt = lt_engine.claim_surplus_bag(
                day_root,
                actor_side=actor_side,
                now_iso=now_iso,
            )
        elif action == "greet_or_feed_kitten":
            receipt = lt_engine.greet_or_feed_kitten(
                day_root,
                interaction_kind=str(payload.get("interaction_kind") or "feed"),
                spot_id=(str(payload["spot_id"]) if payload.get("spot_id") is not None else None),
                nickname=(str(payload["nickname"]) if payload.get("nickname") is not None else None),
                note_cn=str(payload.get("note_cn") or ""),
                actor_side=actor_side,
                now_iso=now_iso,
            )
        elif action == "set_subject_town_state":
            receipt = lt_engine.set_subject_town_state(
                day_root,
                ta_location_id=payload.get("ta_location_id"),
                solo_walk_lock=payload.get("solo_walk_lock"),
                resting=payload.get("resting"),
                sleeping=payload.get("sleeping"),
                sick=payload.get("sick"),
                refusal_lock_active=payload.get("refusal_lock_active"),
                returning_home_progress=payload.get("returning_home_progress"),
                companion_note=payload.get("companion_note"),
                neighbor_encounter=payload.get("neighbor_encounter"),
                third_space_trace=payload.get("third_space_trace"),
                now_iso=now_iso,
            )
        elif action == "advance_town_pulse":
            receipt = lt_engine.advance_town_pulse(
                day_root,
                elapsed_hours=float(payload.get("elapsed_hours", 1.0) if payload.get("elapsed_hours") is not None else 1.0),
                weather_override=payload.get("weather_override"),
                days_lived_override=payload.get("days_lived_override"),
                yesterday_gale=payload.get("yesterday_gale"),
                rainy_streak_days=payload.get("rainy_streak_days"),
                now_iso=now_iso,
            )
        elif action == "leave_drifting_book":
            receipt = lt_engine.leave_drifting_book(
                day_root,
                book_title=payload.get("book_title"),
                slip_note_cn=payload.get("slip_note_cn"),
                spot_id=payload.get("spot_id"),
                author_side=actor_side,
                operation_key=payload.get("operation_key"),
                now_iso=now_iso,
            )
        elif action == "borrow_or_annotate_drifting_book":
            receipt = lt_engine.borrow_or_annotate_drifting_book(
                day_root,
                book_id=payload.get("book_id"),
                op=payload.get("op"),
                margin_note_cn=payload.get("margin_note_cn", ""),
                author_side=actor_side,
                operation_key=payload.get("operation_key"),
                now_iso=now_iso,
            )
        elif action == "post_bulletin_followup":
            receipt = lt_engine.post_bulletin_followup(
                day_root,
                notice_id=payload.get("notice_id"),
                title_cn=payload.get("title_cn"),
                followup_cn=payload.get("followup_cn"),
                author_side=actor_side,
                operation_key=payload.get("operation_key"),
                now_iso=now_iso,
            )
        elif action == "set_smoke_knob":
            receipt = lt_engine.set_smoke_knob(
                day_root,
                smoke_knob=payload.get("smoke_knob"),  # type: ignore[arg-type]
                operation_key=payload.get("operation_key"),
                now_iso=now_iso,
            )
        elif action == "pick_up_on_way_home":
            receipt = lt_engine.pick_up_on_way_home(
                day_root,
                spot_id=payload.get("spot_id", "bakery_corner"),  # type: ignore[arg-type]
                item_label_cn=payload.get("item_label_cn"),  # type: ignore[arg-type]
                quantity=payload.get("quantity", 1),  # type: ignore[arg-type]
                actor_side=actor_side,
                operation_key=payload.get("operation_key"),
                now_iso=now_iso,
            )
        elif action == "deliver_carried_item":
            receipt = lt_engine.deliver_carried_item(
                day_root,
                target_zone=payload.get("target_zone", "table"),  # type: ignore[arg-type]
                item_index=payload.get("item_index"),
                item_label_cn=payload.get("item_label_cn"),
                actor_side=actor_side,
                operation_key=payload.get("operation_key"),
                now_iso=now_iso,
            )
        elif action == "claim_or_relay_town_errand":
            receipt = lt_engine.claim_or_relay_town_errand(
                day_root,
                op=payload.get("op"),  # type: ignore[arg-type]
                errand_id=payload.get("errand_id", ""),  # type: ignore[arg-type]
                note_cn=payload.get("note_cn", ""),  # type: ignore[arg-type]
                actor_side=actor_side,
                operation_key=payload.get("operation_key"),
                now_iso=now_iso,
            )
        elif action == "stamp_station_postmark":
            receipt = lt_engine.stamp_station_postmark(
                day_root,
                spot_id=payload.get("spot_id", "river_pier"),  # type: ignore[arg-type]
                press_strength=payload.get("press_strength", "steady"),  # type: ignore[arg-type]
                close_notebook_immediately=payload.get("close_notebook_immediately", False),  # type: ignore[arg-type]
                elapsed_seconds_before_close=payload.get("elapsed_seconds_before_close"),
                actor_side=actor_side,
                operation_key=payload.get("operation_key"),
                now_iso=now_iso,
            )
        elif action == "snap_four_frame_photobooth":
            receipt = lt_engine.snap_four_frame_photobooth(
                day_root,
                split_mode=payload.get("split_mode", False),  # type: ignore[arg-type]
                actor_side=actor_side,
                operation_key=payload.get("operation_key"),
                now_iso=now_iso,
            )
        elif action == "observe_regular_taste_note":
            receipt = lt_engine.observe_regular_taste_note(
                day_root,
                regular_id=payload.get("regular_id"),  # type: ignore[arg-type]
                taste_note_cn=payload.get("taste_note_cn"),  # type: ignore[arg-type]
                open_thread=payload.get("open_thread"),
                actor_side=actor_side,
                operation_key=payload.get("operation_key"),
                now_iso=now_iso,
            )
        elif action == "interact_town_moment":
            receipt = lt_engine.interact_town_moment(
                day_root,
                moment_kind=payload.get("moment_kind"),  # type: ignore[arg-type]
                spot_id=payload.get("spot_id"),
                venue_id=payload.get("venue_id"),
                choice=payload.get("choice"),
                drink_label_cn=payload.get("drink_label_cn"),
                rejoin_stroll=payload.get("rejoin_stroll", True),  # type: ignore[arg-type]
                duration_minutes=payload.get("duration_minutes", 10),  # type: ignore[arg-type]
                shortcut_id=payload.get("shortcut_id"),
                book_title=payload.get("book_title"),
                margin_note_cn=payload.get("margin_note_cn"),
                note_cn=payload.get("note_cn"),
                actor_side=actor_side,
                operation_key=payload.get("operation_key"),
                now_iso=now_iso,
            )
        elif action == "bench_two_min_pause":
            receipt = lt_engine.bench_two_min_pause(
                day_root,
                spot_id=payload.get("spot_id", "convenience_store"),
                venue_id=payload.get("venue_id"),
                drink_label_cn=payload.get("drink_label_cn"),
                rejoin_stroll=payload.get("rejoin_stroll", True),  # type: ignore[arg-type]
                note_cn=payload.get("note_cn"),
                actor_side=actor_side,
                operation_key=payload.get("operation_key"),
                now_iso=now_iso,
            )
        elif action == "use_town_footbath":
            receipt = lt_engine.use_town_footbath(
                day_root,
                spot_id=payload.get("spot_id", "river_pier"),
                duration_minutes=payload.get("duration_minutes", 10),  # type: ignore[arg-type]
                note_cn=payload.get("note_cn"),
                actor_side=actor_side,
                operation_key=payload.get("operation_key"),
                now_iso=now_iso,
            )
        elif action == "borrow_shop_umbrella":
            receipt = lt_engine.borrow_shop_umbrella(
                day_root,
                venue_id=payload.get("venue_id"),
                spot_id=payload.get("spot_id"),
                note_cn=payload.get("note_cn"),
                actor_side=actor_side,
                operation_key=payload.get("operation_key"),
                now_iso=now_iso,
            )
        elif action == "return_shop_umbrella":
            receipt = lt_engine.return_shop_umbrella(
                day_root,
                venue_id=payload.get("venue_id"),
                spot_id=payload.get("spot_id"),
                note_cn=payload.get("note_cn"),
                actor_side=actor_side,
                operation_key=payload.get("operation_key"),
                now_iso=now_iso,
            )
        elif action == "unlock_shortcut_from_curio_note":
            receipt = lt_engine.unlock_shortcut_from_curio_note(
                day_root,
                shortcut_id=payload.get("shortcut_id"),
                book_title=payload.get("book_title"),
                margin_note_cn=payload.get("margin_note_cn"),
                spot_id=payload.get("spot_id", "old_bookshop"),
                actor_side=actor_side,
                operation_key=payload.get("operation_key"),
                now_iso=now_iso,
            )
        elif action == "attempt_keeper_desire_challenge":
            receipt = lt_engine.attempt_keeper_desire_challenge(
                day_root,
                regular_id=payload.get("regular_id"),  # type: ignore[arg-type]
                desire_id=payload.get("desire_id", ""),  # type: ignore[arg-type]
                challenge_mode=payload.get("challenge_mode", "swap_offer"),  # type: ignore[arg-type]
                swap_item_ref=payload.get("swap_item_ref", ""),  # type: ignore[arg-type]
                book_id=payload.get("book_id", ""),  # type: ignore[arg-type]
                note_cn=payload.get("note_cn", ""),  # type: ignore[arg-type]
                actor_side=actor_side,
                operation_key=payload.get("operation_key"),
                now_iso=now_iso,
            )
        elif action == "record_street_temptation_witness":
            receipt = lt_engine.record_street_temptation_witness(
                day_root,
                temptation_id=payload.get("temptation_id"),
                item_name_cn=payload.get("item_name_cn"),
                spot_id=payload.get("spot_id"),
                outcome=payload.get("outcome", "resisted"),  # type: ignore[arg-type]
                desire_id=payload.get("desire_id", ""),  # type: ignore[arg-type]
                price_jpy=payload.get("price_jpy"),
                note_cn=payload.get("note_cn", ""),  # type: ignore[arg-type]
                actor_side=actor_side,
                operation_key=payload.get("operation_key"),
                now_iso=now_iso,
            )
        elif action == "record_secret_grove_desire_witness":
            receipt = lt_engine.record_secret_grove_desire_witness(
                day_root,
                desire_id=payload.get("desire_id", ""),  # type: ignore[arg-type]
                glint_kind=payload.get("glint_kind", "grove_lantern"),  # type: ignore[arg-type]
                territory_mode=payload.get("territory_mode", "shared_open"),  # type: ignore[arg-type]
                carried_kind=payload.get("carried_kind", "book"),  # type: ignore[arg-type]
                note_cn=payload.get("note_cn", ""),  # type: ignore[arg-type]
                weather_override=payload.get("weather_override"),
                actor_side=actor_side,
                operation_key=payload.get("operation_key"),
                now_iso=now_iso,
            )
        elif action == "record_act5_plaza_milestone_witness":
            receipt = lt_engine.record_act5_plaza_milestone_witness(
                day_root,
                milestone_title_cn=payload.get("milestone_title_cn"),  # type: ignore[arg-type]
                desire_id=payload.get("desire_id", ""),  # type: ignore[arg-type]
                spot_id=payload.get("spot_id", "blank_grove"),  # type: ignore[arg-type]
                showcase_kind=payload.get("showcase_kind", "plaza_gathering"),  # type: ignore[arg-type]
                eleventh_hour_twist_cn=payload.get("eleventh_hour_twist_cn", ""),  # type: ignore[arg-type]
                resolution_note_cn=payload.get("resolution_note_cn", ""),  # type: ignore[arg-type]
                season_index=payload.get("season_index", 1),  # type: ignore[arg-type]
                witness_regular_ids=payload.get("witness_regular_ids"),
                weather_override=payload.get("weather_override"),
                actor_side=actor_side,
                operation_key=payload.get("operation_key"),
                now_iso=now_iso,
            )
        else:
            raise lt_engine.V05LivingTownError(400, "INVALID_FIELDS", f"Unsupported action: {action!r}")

        barrier = _rlf.load_unified_forget_barrier_readonly(day_root)
        snap = _apply_forget_barrier(
            lt_engine.read_living_town_snapshot(
                day_root,
                now_iso=now_iso,
                include_private_nook=bool(has_subject_capability),
            ),
            barrier,
            has_subject_capability=bool(has_subject_capability),
            day_root=day_root,
        )
        return 200, _compose_envelope(
            snap,
            has_subject_capability=bool(has_subject_capability),
            read_only=False,
            command_status="APPLIED",
            action_receipt=receipt,
        )
    except lt_engine.V05LivingTownError as exc:
        return _error_response(exc.status_code, exc.reason_code, exc.detail)
    except (TypeError, ValueError) as exc:
        return _error_response(400, "INVALID_FIELDS", str(exc))


def mutate_v05_living_town_view(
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
    return handle_v05_living_town_action(
        day_root,
        payload,
        has_subject_capability=(norm == "subject"),
        now_iso=now_iso,
    )


__all__ = [
    "ACTION_ALLOWED_FIELDS",
    "ENDPOINT_PATH",
    "FORBIDDEN_IDENTITY_KEYS",
    "PARTNER_ALLOWED_ACTIONS",
    "SUBJECT_ALLOWED_ACTIONS",
    "SUBJECT_ONLY_ACTIONS",
    "VIEW_SCHEMA",
    "handle_v05_living_town_action",
    "mutate_v05_living_town_view",
    "read_v05_living_town_view",
]
