#!/usr/bin/env python3
"""HTTP 视图与权限闸门封装：``/api/phone/v04/neighborhood``（v0.4 街区院子·手作守恒·书店公共生活）。

职责边界：
1. ``read_v04_neighborhood_view``：
   - 100% 零磁盘写入（零新建目录、零临时文件、零 mtime 变动）；
   - 按 ``has_subject_capability`` 严格区分 ``"her_private"`` 与 ``"partner_default"`` 视角：
     - ``partner_default`` 隐藏未公开私人卡片正文（``inscribed_text=None, withheld=True``）、
       全部私人草稿（``draft_text=None``）及未共享的地点小册（``withheld=True``）；
     - ``her_private`` 严格遵守前方封路非全知与公共告示未走近阅读不展开正文边界。
2. ``mutate_v04_neighborhood_view``：
   - 严格校验 ``ACTION_ALLOWED_FIELDS``，拒绝未知字段、空键及伪造身份/好感分数键（``400 INVALID_FIELDS``）；
   - 按 ``actor_side``（``"partner"`` vs ``"subject"``，兼容 ``"her"`` 归一为 ``"subject"``）校验权限，
     越权调用一律返回 ``403 FORBIDDEN_ACTOR_SIDE``；
   - 支持 ``operation_key`` 幂等重放（``status: "applied" | "already_applied"``）与 ``expected_revision`` CAS。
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
from components.world.scripts import v04_neighborhood_living as engine

V04_NEIGHBORHOOD_SCHEMA = "phone.v04.neighborhood.v1"
ENDPOINT_PATH = "/api/phone/v04/neighborhood"

COMMON_COMMAND_FIELDS: frozenset[str] = frozenset({
    "action",
    "operation_key",
    "intent_fingerprint",
    "expected_revision",
})

# Forbidden identity, privilege, economy & mood/affection score keys (aligned with PhoneHTTPServer)
FORBIDDEN_SCORE_AND_MOOD_KEYS: frozenset[str] = frozenset({
    "mood_delta",
    "affection_score",
    "affection_delta",
    "favorability",
    "intimacy_score",
    "relationship_score",
    "obedience_score",
    "xp",
    "xp_points",
    "skill_level",
})

FORBIDDEN_FOREIGN_KEYS: frozenset[str] = FORBIDDEN_SCORE_AND_MOOD_KEYS | frozenset({
    "uid",
    "euid",
    "gid",
    "authority",
    "authorities",
    "main_self_verified",
    "confirm_apply",
    "home",
    "hermes_home",
    "world_home",
    "profile",
    "profile_home",
    "owner",
    "subject",
    "subject_id",
    "subject_ref",
    "price",
    "balance",
    "current_balance",
    "currency",
    "binding",
    "source",
    "actor",
    "actor_id",
    "actor_ref",
    "actor_side",
    "has_subject_capability",
    "verified_main_self",
    "grant_id",
    "workspace_id",
    "artifact_id",
    "adult_confirmed",
    "deploy_enabled",
    "phase_lock",
})

ACTION_ALLOWED_FIELDS: dict[str, frozenset[str]] = {
    # Partner + Subject shared environment & neighborhood actions (6)
    "set_local_weather": COMMON_COMMAND_FIELDS | frozenset({
        "weather",
        "airflow",
        "season",
        "note",
    }),
    "water_or_move_plant": COMMON_COMMAND_FIELDS | frozenset({
        "plant_id",
        "operation",
        "op_kind",
        "op",
        "target_place",
        "target_place_id",
        "public_care_enabled",
        "water_amount",
        "water_source_id",
        "water_source",
        "note",
    }),
    "hang_or_collect_cloth": COMMON_COMMAND_FIELDS | frozenset({
        "item_id",
        "cloth_id",
        "name",
        "label",
        "operation",
        "op_kind",
        "op",
        "target_support",
        "spot_id",
        "moisture",
        "note",
    }),
    "post_public_notice": COMMON_COMMAND_FIELDS | frozenset({
        "notice_id",
        "title",
        "body",
        "author_name",
        "valid_hours",
        "expires_at",
        "related_route_id",
        "roadblock_edge",
        "roadblock_claim",
    }),
    "set_roadblock": COMMON_COMMAND_FIELDS | frozenset({
        "route_id",
        "blocked",
        "reason",
    }),
    "shared_shelf_loan": COMMON_COMMAND_FIELDS | frozenset({
        "item_id",
        "tool_id",
        "operation",
        "op_kind",
        "op",
        "loan_hours",
        "extra_hours",
        "extension_hours",
        "request_id",
        "response",
        "loan_id",
        # Ch.42 §三: the container she really carried out; the hand-over puts the
        # borrowed thing into *that* carrier, and never into a bag left at home.
        "carrier_item_id",
        "reason",
        "note",
    }),
    # Subject-exclusive embodied journey, craft, bookstore & booklet actions (+6 = 12)
    "start_journey": COMMON_COMMAND_FIELDS | frozenset({
        "target_place",
        "destination",
        "route_id",
        "preferred_branch",
        "carry_item_ids",
        "note",
    }),
    "advance_or_turnback_journey": COMMON_COMMAND_FIELDS | frozenset({
        "operation",
        "return_to_place",
        "preferred_branch",
        "note",
    }),
    "read_public_notice": COMMON_COMMAND_FIELDS | frozenset({
        "notice_id",
    }),
    "craft_paper_or_box": COMMON_COMMAND_FIELDS | frozenset({
        "operation",
        "units",
        "scrap_loss",
        "card_id",
        "title",
        "text",
        "draft_text",
        "shared_or_displayed",
        "target_step",
        "fit_note",
        "patch_note",
        "source_artifact_id",
        "work_ref",
    }),
    "bookstore_service": COMMON_COMMAND_FIELDS | frozenset({
        "service",
        "operation",
        "book_id",
        "hold_hours",
        "expires_at",
        "loan_days",
        "via_return_box",
        "return_location",
        "card_id",
        "source_artifact_id",
        "work_ref",
        "note",
        # Ch.23: concern-tinted shelf browsing (finite view, no full-text dump)
        "focus_question",
        "concern_keywords",
        # Ch.26 §四/§七: secondhand rumor source & measured card-spot help
        "route_id",
        "claim_cn",
        "spot_note",
        "suggestion_id",
        "outcome",
        "reason_cn",
        "change_note",
        # Ch.40 §三/§四: a free counter offcut is a bounded in-person hand-over.
        "material_id",
        "carrier_item_id",
        # Resident-requested work: one explicit answer, one immutable version
        # reference per delivery, and the resident's own decision.  No body key
        # is accepted here -- the display reads the artifact owner's version.
        "request_id",
        "response",
        "response_note",
        "delivery_id",
        "artifact_id",
        "version_id",
        "version_number",
        "decision",
        "title_cn",
    }),
    "update_place_booklet": COMMON_COMMAND_FIELDS | frozenset({
        "operation",
        "place_id",
        "quietness_band",
        "impression",
        "note",
        "next_step_hint",
        "title",
        "purpose",
        "shared_with_partner",
        "pause",
        "source_artifact_id",
        "work_ref",
    }),
    "interact_cafe_resident": COMMON_COMMAND_FIELDS | frozenset({
        "operation",
        "service",
        "coaster_note",
        "coaster_text",
        "note",
        "errand_note",
        "route_id",
        "claim_cn",
    }),
}

PARTNER_ALLOWED_ACTIONS: frozenset[str] = frozenset({
    "set_local_weather",
    "water_or_move_plant",
    "hang_or_collect_cloth",
    "post_public_notice",
    "set_roadblock",
    "shared_shelf_loan",
})

SUBJECT_ALLOWED_ACTIONS: frozenset[str] = PARTNER_ALLOWED_ACTIONS | frozenset({
    "start_journey",
    "advance_or_turnback_journey",
    "read_public_notice",
    "craft_paper_or_box",
    "bookstore_service",
    "update_place_booklet",
})

# Batch E second independent resident public-counter action (preserves core 6/12 sets)
EXTENDED_SUBJECT_RESIDENT_ACTIONS: frozenset[str] = frozenset({
    "interact_cafe_resident",
})


def _error_response(
    status_code: int,
    reason_code: str,
    *,
    detail: str = "",
    extra: Optional[Mapping[str, Any]] = None,
) -> tuple[int, dict[str, Any]]:
    code_str = str(reason_code)
    status_tag = (
        "not_found"
        if status_code == 404
        else ("unavailable" if status_code >= 500 else "rejected")
    )
    body: dict[str, Any] = {
        "ok": False,
        "status": status_tag,
        "command_status": "REJECTED",
        "schema": V04_NEIGHBORHOOD_SCHEMA,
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


def _scan_payload_keys_recursive(
    node: Any, *, depth: int = 0, allow_keys: frozenset[str] = frozenset()
) -> tuple[list[str], bool]:
    """Scan nested structures for blank/non-string keys, excessive depth, or forbidden keys.

    ``allow_keys`` is a narrow, action-scoped exemption: a work delivery needs the
    immutable ``artifact_id`` reference the display later reads, while every other
    surface keeps refusing that key outright.
    """
    if depth > 6:
        return ["<max_depth_exceeded>"], False
    bad_keys: list[str] = []
    mood_smuggle = False
    if isinstance(node, Mapping):
        for raw_k, raw_v in node.items():
            if not isinstance(raw_k, str) or not raw_k.strip() or raw_k != raw_k.strip():
                bad_keys.append(str(raw_k))
                continue
            low_k = raw_k.lower()
            if low_k in FORBIDDEN_SCORE_AND_MOOD_KEYS:
                mood_smuggle = True
                bad_keys.append(raw_k)
                continue
            if (
                raw_k in FORBIDDEN_FOREIGN_KEYS or low_k in FORBIDDEN_FOREIGN_KEYS
            ) and raw_k not in allow_keys and low_k not in allow_keys:
                bad_keys.append(raw_k)
                continue
            sub_bad, sub_mood = _scan_payload_keys_recursive(
                raw_v, depth=depth + 1, allow_keys=allow_keys
            )
            bad_keys.extend(sub_bad)
            mood_smuggle = mood_smuggle or sub_mood
    elif isinstance(node, (list, tuple)):
        for item in node:
            sub_bad, sub_mood = _scan_payload_keys_recursive(
                item, depth=depth + 1, allow_keys=allow_keys
            )
            bad_keys.extend(sub_bad)
            mood_smuggle = mood_smuggle or sub_mood
    return bad_keys, mood_smuggle


def _normalize_actor_side(actor_side: Any) -> Optional[str]:
    if not isinstance(actor_side, str):
        return None
    cleaned = actor_side.strip().lower()
    if cleaned in ("subject", "her"):
        return "subject"
    if cleaned == "partner":
        return "partner"
    return None


def _compose_envelope(
    projected: Mapping[str, Any],
    *,
    status_label: str,
    read_only: bool,
    extra_top: Optional[Mapping[str, Any]] = None,
) -> dict[str, Any]:
    data_block = copy.deepcopy(dict(projected["data"]))
    data_block["read_only"] = bool(read_only)
    data_block.setdefault("schema", V04_NEIGHBORHOOD_SCHEMA)
    data_block.setdefault("revision", int(projected["revision"]))
    data_block.setdefault("perspective", projected["perspective"])
    data_block.setdefault("character", copy.deepcopy(projected["character"]))

    envelope: dict[str, Any] = {
        "ok": True,
        "status": status_label,
        "reason_code": None,
        "schema": V04_NEIGHBORHOOD_SCHEMA,
        "endpoint": ENDPOINT_PATH,
        "read_only": bool(read_only),
        "perspective": projected["perspective"],
        "view": projected["perspective"],
        "has_subject_capability": bool(projected["has_subject_capability"]),
        "revision": int(projected["revision"]),
        "observed_at": projected["observed_at"],
        "llm_calls": 0,
        "character": copy.deepcopy(projected["character"]),
    }

    # Mirror all core data keys at top-level for ergonomic access by PhoneHTTPServer, desktop & tests
    for key, val in data_block.items():
        if key not in ("read_only",):
            envelope[key] = copy.deepcopy(val)

    if extra_top:
        for key, val in extra_top.items():
            envelope[key] = copy.deepcopy(val)
            data_block[key] = copy.deepcopy(val)

    envelope["data"] = data_block
    return envelope


_NEIGHBORHOOD_PRESERVE_KEYS: frozenset = frozenset({
    "revision",
    "identity",
    "character",
    "schema",
    "perspective",
    "read_only",
    "places",
    "environment",
    "weather_and_ground",
    "private_concerns_scrubbed",
    "public_care_enabled",
    "never_dies_offline",
    "at_counter",
    "is_open_now",
    "open_window",
    "home_venue",
    "venue_name_cn",
    "role",
    "resident_id",
    "resident_name",
    "resident_name_cn",
    "shopkeeper_name",
    "schedule_rotation_hours",
    "schedule_offset_hours",
    "current_phase",
    "box_id",
    "location_id",
    "v04_place_id",
    "reachable_places",
    "recipient_id",
    "recipient_name_cn",
    "source_ring",
    "accepts_rings",
    "capacity_slots",
    "occupied_count",
    "remaining_slots",
    "is_full",
    "after_hours_only",
    "accessible_when_closed",
    "recipient_available_now",
    "dropoff_available_now",
    "pending_count",
    "received_count",
    "resident_awareness_inferred",
    "return_box_available",
    "return_box_id",
    "pending_in_return_box",
    "shopkeeper_received",
    "resident_received",
    "receipt_state",
    "return_receipt_kind",
    "returned_at",
    "received_at",
    "received_from_return_box_id",
})


def _apply_forget_barrier(
    projected: Mapping[str, Any],
    barrier: Mapping[str, Any],
) -> dict[str, Any]:
    """Filter all neighborhood notices, outings, craft/bookstore/booklet/resident collections through the zero-write barrier."""
    out = copy.deepcopy(dict(projected))
    data = out.get("data")
    if not isinstance(data, dict):
        return out
    fail_closed = bool(barrier.get("fail_closed"))

    for list_key in ("public_notices", "place_booklets", "independent_residents", "return_boxes"):
        if isinstance(data.get(list_key), list):
            data[list_key] = _rlf.filter_collection_by_barrier(data[list_key], barrier)

    for sub_key in (
        "roadblocks",
        "drying_items",
        "courtyard",
        "craft_bench",
        "crafts",
        "shared_shelf",
        "bookstore",
        "concern_tinted_shelf",
        "living_shopkeeper",
        "second_resident",
        "public_life",
        "return_boxes",
    ):
        val = data.get(sub_key)
        if isinstance(val, list):
            data[sub_key] = _rlf.filter_collection_by_barrier(val, barrier)
        elif isinstance(val, Mapping):
            data[sub_key] = _rlf.filter_document_by_barrier(
                val,
                barrier,
                preserve_keys=_NEIGHBORHOOD_PRESERVE_KEYS,
                nullable_entity_keys=("potted_plant", "place_booklet"),
            )

    plant = data.get("potted_plant")
    if isinstance(plant, Mapping):
        plant_id = str(plant.get("plant_id") or "")
        if fail_closed or _rlf.is_entity_forget_blocked(plant, barrier) or (
            plant_id and _rlf.is_entity_forget_blocked(plant_id, barrier)
        ):
            data["potted_plant"] = None

    journey = data.get("journey")
    if isinstance(journey, dict):
        for jlist in ("carry_item_ids", "planned_route_ids", "completed_route_ids"):
            if isinstance(journey.get(jlist), list):
                journey[jlist] = _rlf.filter_collection_by_barrier(journey[jlist], barrier)
        if fail_closed or _rlf.is_entity_forget_blocked(journey, barrier):
            for jkey in ("active_route_id", "target_place_id", "transit_location_cn", "note"):
                if jkey in journey:
                    journey[jkey] = None if jkey.endswith("_id") else ""

    return out


def read_v04_neighborhood_view(
    day_root: Path | str,
    *,
    has_subject_capability: bool = False,
    now_iso: str | None = None,
) -> tuple[int, dict[str, Any]]:
    """Read v0.4 neighborhood view with 100% zero disk writes and unified forget barrier enforcement."""
    try:
        barrier = _rlf.load_unified_forget_barrier_readonly(day_root)
        projected = _apply_forget_barrier(
            engine.project_v04_neighborhood(
                Path(day_root),
                has_subject_capability=bool(has_subject_capability),
                now_iso=now_iso,
            ),
            barrier,
        )
        envelope = _compose_envelope(
            projected,
            status_label="ok",
            read_only=True,
        )
        return 200, envelope
    except engine.V04NeighborhoodError as exc:
        return _error_response(
            exc.http_status, exc.reason_code, detail=exc.detail, extra=exc.extra
        )


def _normalize_command_aliases(action: str, payload: Mapping[str, Any]) -> dict[str, Any]:
    out = dict(payload)
    if action == "water_or_move_plant":
        if "operation" not in out:
            if "op_kind" in out:
                out["operation"] = out.pop("op_kind")
            elif "op" in out:
                out["operation"] = out.pop("op")
        else:
            out.pop("op_kind", None)
            out.pop("op", None)
        if "target_place" not in out and "target_place_id" in out:
            out["target_place"] = out.pop("target_place_id")
        else:
            out.pop("target_place_id", None)
        if "water_source_id" not in out and "water_source" in out:
            out["water_source_id"] = out.pop("water_source")
        else:
            out.pop("water_source", None)
    elif action == "hang_or_collect_cloth":
        if "item_id" not in out and "cloth_id" in out:
            out["item_id"] = out.pop("cloth_id")
        else:
            out.pop("cloth_id", None)
        if "name" not in out and "label" in out:
            out["name"] = out.pop("label")
        else:
            out.pop("label", None)
        if "target_support" not in out and "spot_id" in out:
            out["target_support"] = out.pop("spot_id")
        else:
            out.pop("spot_id", None)
        if "operation" not in out:
            if "op_kind" in out:
                out["operation"] = out.pop("op_kind")
            elif "op" in out:
                out["operation"] = out.pop("op")
        else:
            out.pop("op_kind", None)
            out.pop("op", None)
        raw_op = str(out.get("operation") or "").strip().lower()
        if raw_op == "wet_and_hang":
            out["operation"] = "wet"
            out.setdefault("target_support", "yard_line")
        elif raw_op == "move_spot":
            out["operation"] = "move"
        elif raw_op == "hang":
            out.setdefault("target_support", "yard_line")
    elif action == "post_public_notice":
        if "related_route_id" not in out and "roadblock_edge" in out:
            out["related_route_id"] = out.pop("roadblock_edge")
        else:
            out.pop("roadblock_edge", None)
    elif action == "shared_shelf_loan":
        if "item_id" not in out and "tool_id" in out:
            out["item_id"] = out.pop("tool_id")
        else:
            out.pop("tool_id", None)
        if "operation" not in out:
            if "op_kind" in out:
                out["operation"] = out.pop("op_kind")
            elif "op" in out:
                out["operation"] = out.pop("op")
        else:
            out.pop("op_kind", None)
            out.pop("op", None)
        if "extra_hours" not in out and "extension_hours" in out:
            out["extra_hours"] = out.pop("extension_hours")
        else:
            out.pop("extension_hours", None)
    elif action == "interact_cafe_resident":
        if "coaster_note" not in out and "coaster_text" in out:
            out["coaster_note"] = out.pop("coaster_text")
        else:
            out.pop("coaster_text", None)
    return out


# ---------------------------------------------------------------------------
# Ch.42 physical loan hand-over: one authority for phone, daily chain & acts
# ---------------------------------------------------------------------------

#: The v0.8 matter ledger inside a day root.  Its presence is what tells this
#: surface whether the instance owns a physical custody book at all.
_MATTER_STATE_RELPATH: tuple[str, str] = ("world", "v08_matter_space.json")
_SHARED_SHELF_RING = "shared_shelf"


def _matter_module():
    """The v0.8 matter engine, imported lazily: it is the owner of custody."""

    from components.world.scripts import v08_universal_matter as matter

    return matter


def _matter_space_present(day_root: Path) -> bool:
    """Does this instance own a physical matter ledger?

    A root that never materialised the v0.8 space holds only the v0.4 lender
    book.  There is then no second book to keep in step, so those instances keep
    the historical v0.4 behaviour byte for byte (old saves stay usable).
    """

    try:
        path = day_root.joinpath(*_MATTER_STATE_RELPATH)
        return path.is_file() and not path.is_symlink()
    except OSError:
        return False


def _shelf_item_label_zero_write(day_root: Path, item_id: str) -> str:
    """The item's real name from the lender ledger, read without writing."""

    try:
        state, _exists = engine.load_state_readonly(day_root)
        row = state["public_life"]["shared_shelf"]["items"].get(item_id)
        if isinstance(row, Mapping):
            label = row.get("name") or row.get("label")
            if isinstance(label, str) and label.strip():
                return label.strip()
    except Exception:  # noqa: BLE001 - a missing ledger just means "no label yet"
        pass
    return item_id


def _require_loan_place(
    matter,
    day_root: Path,
    *,
    which: str,
    detail: str,
    source_ring: str = _SHARED_SHELF_RING,
) -> None:
    """A hand-over happens where the lender really is, never at a distance."""

    presence = matter.loan_handover_presence_zero_write(day_root, source_ring=source_ring)
    place_ids = (
        (presence["handover_place_id"],)
        if which == "handover"
        else tuple(presence["return_place_ids"])
    )
    if not presence.get("known"):
        return
    if presence.get("in_transit") or presence.get("place_id") not in place_ids:
        raise engine.V04NeighborhoodError(
            "NOT_AT_LENDER",
            detail,
            http_status=409,
            extra={
                "subject_place_id": presence.get("place_id"),
                "required_place_ids": sorted(place_ids),
                "in_transit": bool(presence.get("in_transit")),
            },
        )


def _shared_shelf_handoff_envelope(
    day_root: Path,
    receipt: Mapping[str, Any],
    *,
    operation: str,
    item_id: str,
    now_iso: Optional[str],
) -> tuple[int, dict[str, Any]]:
    """Same request/reply shape as the plain command, now backed by real custody."""

    projected = engine.project_v04_neighborhood(
        day_root, has_subject_capability=True, now_iso=now_iso
    )
    shelf = (
        projected.get("data", {}).get("public_life", {}).get("shared_shelf", {})
        if isinstance(projected.get("data"), Mapping)
        else {}
    )
    by_id = shelf.get("items_by_id") if isinstance(shelf, Mapping) else {}
    row = by_id.get(item_id) if isinstance(by_id, Mapping) else {}
    row = row if isinstance(row, Mapping) else {}
    steps = receipt.get("step_results")
    step_result = (
        steps[0] if isinstance(steps, list) and steps and isinstance(steps[0], Mapping) else {}
    )
    if operation == "borrow":
        result: dict[str, Any] = {
            "operation": "borrow",
            "item_id": item_id,
            "holder": str(row.get("holder") or "subject"),
            "due_at": row.get("due_at") or step_result.get("due_at"),
            "affection_score_coupled": False,
        }
    else:
        result = {
            "operation": "return",
            "item_id": item_id,
            "status": str(row.get("status") or "on_shelf"),
            "affection_score_coupled": False,
        }
    already_applied = bool(receipt.get("already_applied"))
    status_label = "already_applied" if already_applied else "applied"
    envelope = _compose_envelope(
        projected,
        status_label=status_label,
        read_only=False,
        extra_top={
            "action": "shared_shelf_loan",
            "actor_side": "subject",
            "already_applied": already_applied,
            "command_status": "DUPLICATE" if already_applied else "APPLIED",
            "result": result,
        },
    )
    return 200, envelope


def _route_shared_shelf_handoff(
    day_root: Path,
    *,
    action: str,
    payload: Mapping[str, Any],
    actor_side: str,
    now_iso: Optional[str],
) -> Optional[tuple[int, dict[str, Any]]]:
    """Run one real borrow / return through the shared physical authority.

    ``shared_shelf_loan`` used to rewrite the shelf ledger from wherever the
    caller stood.  A borrow or a return is a hand-over, so on an instance that
    owns a matter space this command now runs the very same primitives the daily
    chain and ``compose_open_act`` use: it refuses from anywhere but the shelf,
    puts what she borrows into a container she actually carried out (or her
    hand), keeps exactly one home object per lender item, and hands it back only
    at the shelf with the thing on her.

    Returns ``None`` when the command is still a plain ledger move and must keep
    its old behaviour: a partner's bookkeeping, a remote extension request, or a
    root with no matter ledger at all.
    """

    if action != "shared_shelf_loan" or actor_side != "subject":
        return None
    operation = str(payload.get("operation") or "").strip().lower()
    if operation not in ("borrow", "return"):
        return None  # request/response stay remote; only acceptance changes the due date
    item_id = str(payload.get("item_id") or "").strip()
    if not item_id:
        return None  # let the v0.4 gate answer with its own 404 / invalid-field
    if not _matter_space_present(day_root):
        return None
    matter = _matter_module()
    try:
        if operation == "borrow":
            _require_loan_place(
                matter,
                day_root,
                which="handover",
                detail="先走到街角共享架再借：借来的东西得当场交到手上",
            )
            label = _shelf_item_label_zero_write(day_root, item_id)
            step: dict[str, Any] = {
                "op": "BORROW_NEIGHBORHOOD_ITEM",
                "source_ring": _SHARED_SHELF_RING,
                "neighborhood_item_id": item_id,
                "object_id": f"nb_{_SHARED_SHELF_RING}_{item_id}",
            }
            if payload.get("loan_hours") is not None:
                step["loan_hours"] = payload["loan_hours"]
            carrier_id = str(payload.get("carrier_item_id") or "").strip()
            if carrier_id:
                step["carry_carrier_id"] = carrier_id
            if payload.get("expected_revision") is not None:
                step["v04_expected_revision"] = payload["expected_revision"]
            act_payload: dict[str, Any] = {
                "intent_cn": f"在街角共享架把「{label}」借到手上",
                "steps": [step],
            }
            if payload.get("operation_key") is not None:
                act_payload["operation_key"] = payload["operation_key"]
            receipt = matter.compose_open_act(
                day_root, act_payload, actor_side="subject", now_iso=now_iso
            )
        else:
            mirror = matter.read_loan_mirror_zero_write(
                day_root, item_id=item_id, source_ring=_SHARED_SHELF_RING, live_only=False
            )
            _require_loan_place(
                matter,
                day_root,
                which="return",
                detail="先走到街角共享架再还：途中不能把借来的东西提前放回架上",
            )
            if mirror is None:
                # A loan made before the custody mirror existed: the historical
                # v0.4-only close still runs (below), idempotent on its own key,
                # and nothing is swallowed -- she just has to be at the shelf.
                return None
            step = {"op": "RETURN_BORROWED_ITEM", "object_id": mirror["object_id"]}
            if payload.get("expected_revision") is not None:
                step["v04_expected_revision"] = payload["expected_revision"]
            act_payload = {
                "intent_cn": f"把借来的「{_shelf_item_label_zero_write(day_root, item_id)}」还回街角共享架",
                "steps": [step],
            }
            if payload.get("operation_key") is not None:
                act_payload["operation_key"] = payload["operation_key"]
            receipt = matter.compose_open_act(
                day_root, act_payload, actor_side="subject", now_iso=now_iso
            )
    except matter.V08MatterError as exc:
        reason_code = exc.reason_code
        status_code = int(exc.status_code)
        detail = str(exc.message)
        if operation == "return" and reason_code in ("OBJECT_NOT_FOUND", "NOT_A_LOAN_ITEM"):
            # The home mirror already left custody: from the shelf's side this
            # loan is simply closed, which is what the plain command says too.
            reason_code = "ITEM_NOT_BORROWED"
            status_code = 409
            detail = f"Item {item_id!r} is not currently borrowed"
        raise engine.V04NeighborhoodError(
            reason_code, detail, http_status=status_code
        ) from exc
    return _shared_shelf_handoff_envelope(
        day_root, receipt, operation=operation, item_id=item_id, now_iso=now_iso
    )


def mutate_v04_neighborhood_view(
    day_root: Path | str,
    payload: Mapping[str, Any],
    *,
    actor_side: str,
    now_iso: str | None = None,
) -> tuple[int, dict[str, Any]]:
    """Validate strict field whitelist & actor_side gate, then execute one v0.4 command."""
    if not isinstance(payload, Mapping) or len(payload) == 0:
        return _error_response(
            400,
            "INVALID_FIELDS",
            detail="Request payload must be a non-empty JSON object",
            extra={"invalid_fields": ["<root>"]},
        )

    raw_action_hint = payload.get("action")
    raw_service_hint = (
        payload.get("service") if payload.get("service") is not None else payload.get("operation")
    )
    delivery_exempt = frozenset()
    if (
        raw_action_hint == "bookstore_service"
        and isinstance(raw_service_hint, str)
        and raw_service_hint.strip() == "deliver_requested_work"
    ):
        delivery_exempt = frozenset({"artifact_id"})
    bad_nested, mood_smuggle = _scan_payload_keys_recursive(
        payload, allow_keys=delivery_exempt
    )
    if bad_nested:
        meta: dict[str, Any] = {"invalid_fields": sorted(set(bad_nested))}
        if mood_smuggle:
            meta["mood_delta_forbidden"] = True
        return _error_response(
            400,
            "INVALID_FIELDS",
            detail=f"Forbidden or malformed fields: {sorted(set(bad_nested))}",
            extra=meta,
        )

    raw_action = payload.get("action")
    if not isinstance(raw_action, str) or not raw_action.strip() or raw_action != raw_action.strip():
        return _error_response(
            400,
            "INVALID_FIELDS",
            detail="Field 'action' must be a non-empty trimmed string",
            extra={"invalid_fields": ["action"]},
        )
    action = raw_action.strip()
    if action not in ACTION_ALLOWED_FIELDS:
        return _error_response(
            400,
            "INVALID_FIELDS",
            detail=f"Unknown action {action!r}",
            extra={"action": action, "invalid_fields": ["action"]},
        )

    allowed_keys = ACTION_ALLOWED_FIELDS[action]
    invalid_fields: list[str] = []
    for key, val in payload.items():
        if key not in allowed_keys:
            invalid_fields.append(key)
            continue
        if val is None or (isinstance(val, str) and not val.strip()) or val == {}:
            invalid_fields.append(key)

    if invalid_fields:
        return _error_response(
            400,
            "INVALID_FIELDS",
            detail=f"Invalid or unknown fields for {action}: {sorted(set(invalid_fields))}",
            extra={"invalid_fields": sorted(set(invalid_fields))},
        )

    norm_actor = _normalize_actor_side(actor_side)
    if norm_actor is None:
        return _error_response(
            403,
            "FORBIDDEN_ACTOR_SIDE",
            detail=f"Invalid actor_side: {actor_side!r}",
            extra={"actor_side": actor_side, "action": action},
        )
    if norm_actor == "partner" and action not in PARTNER_ALLOWED_ACTIONS:
        raw_cafe_op = payload.get("operation") if payload.get("operation") is not None else payload.get("service")
        is_partner_coaster = (
            action == "interact_cafe_resident"
            and raw_cafe_op in (None, "leave_cafe_coaster_note", "coaster_note")
            and any(
                isinstance(payload.get(k), str) and str(payload.get(k)).strip()
                for k in ("coaster_note", "coaster_text", "note")
            )
            and payload.get("errand_note") is None
            and payload.get("route_id") is None
            and payload.get("claim_cn") is None
        )
        raw_service = (
            payload.get("service") if payload.get("service") is not None else payload.get("operation")
        )
        # The resident -- never the maker -- decides whether a delivered version
        # is adopted.  That one service is the partner's own counter action.
        is_partner_delivery_decision = (
            action == "bookstore_service"
            and isinstance(raw_service, str)
            and raw_service.strip() == "decide_requested_delivery"
        )
        if not is_partner_coaster and not is_partner_delivery_decision:
            return _error_response(
                403,
                "FORBIDDEN_ACTOR_SIDE",
                detail=f"actor_side='partner' cannot execute {action!r}",
                extra={"actor_side": "partner", "action": action},
            )
    if norm_actor == "subject" and action not in (
        SUBJECT_ALLOWED_ACTIONS | EXTENDED_SUBJECT_RESIDENT_ACTIONS
    ):
        return _error_response(
            403,
            "FORBIDDEN_ACTOR_SIDE",
            detail=f"actor_side='subject' cannot execute {action!r}",
            extra={"actor_side": "subject", "action": action},
        )

    try:
        norm_payload = _normalize_command_aliases(action, payload)
        if action == "shared_shelf_loan":
            required_actor = {"request_extension": "subject", "respond_extension": "partner"}.get(str(norm_payload.get("operation") or ""))
            if required_actor is not None and norm_actor != required_actor:
                return _error_response(403, "FORBIDDEN_ACTOR_SIDE", detail="借用方只能申请延期，出借方才能明确回应")
        handoff = _route_shared_shelf_handoff(
            Path(day_root),
            action=action,
            payload=norm_payload,
            actor_side=norm_actor,
            now_iso=now_iso,
        )
        if handoff is not None:
            return handoff
        status_label, action_result, projected = engine.apply_v04_neighborhood_command(
            Path(day_root),
            norm_payload,
            actor_side=norm_actor,
            now_iso=now_iso,
        )
        envelope = _compose_envelope(
            projected,
            status_label=status_label,
            read_only=False,
            extra_top={
                "action": action,
                "actor_side": norm_actor,
                "already_applied": status_label == "already_applied",
                "command_status": "DUPLICATE" if status_label == "already_applied" else "APPLIED",
                "result": action_result,
            },
        )
        return 200, envelope
    except engine.V04NeighborhoodError as exc:
        return _error_response(
            exc.http_status, exc.reason_code, detail=exc.detail, extra=exc.extra
        )


def v04_neighborhood_state_path(day_root: Path | str) -> Path:
    """Return canonical state file path ``<day_root>/world/v04_neighborhood_state.json``."""
    return engine.state_file_path(day_root)


__all__ = [
    "ACTION_ALLOWED_FIELDS",
    "COMMON_COMMAND_FIELDS",
    "ENDPOINT_PATH",
    "FORBIDDEN_FOREIGN_KEYS",
    "PARTNER_ALLOWED_ACTIONS",
    "SUBJECT_ALLOWED_ACTIONS",
    "V04_NEIGHBORHOOD_SCHEMA",
    "mutate_v04_neighborhood_view",
    "read_v04_neighborhood_view",
    "v04_neighborhood_state_path",
]
