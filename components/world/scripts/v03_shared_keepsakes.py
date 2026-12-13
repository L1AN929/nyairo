#!/usr/bin/env python3
"""0.3 Ch.01 Shared Keepsakes (真实物件、真实来由与双方认可的意义).

Strict guarantees:
- First-class verifiable source: ``accepted_item_gift`` — a gift offered by partner
  in ``<day_root>/phone/v03_ecology.json`` (``economy.item_gift_escrow``), accepted by
  subject (``status == "ACCEPTED"``), and physically materialized in
  ``<day_root>/world/v08_matter_space.json`` (``matter_objects[materialized_object_id]``).
- Gift acceptance never implies shared keepsake meaning agreement; proposing a
  keepsake records only the proposer's explanation until the counterparty explicitly
  accepts, declines, or counters with their own explanation.
- Neither side can consent on behalf of the other (403 COUNTERPARTY_CONSENT_REQUIRED).
- Revising, responding, withdrawing, or dissolving requires exact
  ``expected_keepsake_revision`` to prevent stale or late writes from overwriting
  newer consent or withdrawal.
- Physical moves or wear never break the keepsake link; ID reuse, source replacement,
  consumption/discard, private hiding, or missing/corrupt/symlink source files
  immediately degrade projection and context injection to ``INVALIDATED`` and
  withhold all dependent meaning, notes, and history text without reviving cache.
- Note on rollback boundary: if external state files are rolled back bit-for-bit
  with identical fields and timestamps, digest checks treat that snapshot as valid.
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Optional

_WORLD_SCRIPTS_DIR = Path(__file__).resolve().parent
if str(_WORLD_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_WORLD_SCRIPTS_DIR))

try:
    from components.world.scripts import v03_economy_illness_bridge as _eco_bridge
    from components.world.scripts import v08_universal_matter as _matter
except ImportError:  # pragma: no cover - flat script import fallback
    import v03_economy_illness_bridge as _eco_bridge  # type: ignore[no-redef]
    import v08_universal_matter as _matter  # type: ignore[no-redef]


SUPPORTED_KEEPSAKE_SOURCE_KIND = "accepted_item_gift"

KEEPSAKE_PROPOSED = "PROPOSED"
KEEPSAKE_MUTUAL = "MUTUAL"
KEEPSAKE_DECLINED = "DECLINED"
KEEPSAKE_WITHDRAWN = "WITHDRAWN"
KEEPSAKE_DISSOLVED = "DISSOLVED"
KEEPSAKE_INVALIDATED = "INVALIDATED"
KEEPSAKE_STATUSES: tuple[str, ...] = (
    KEEPSAKE_PROPOSED,
    KEEPSAKE_MUTUAL,
    KEEPSAKE_DECLINED,
    KEEPSAKE_WITHDRAWN,
    KEEPSAKE_DISSOLVED,
    KEEPSAKE_INVALIDATED,
)

KEEPSAKE_DECISIONS: frozenset[str] = frozenset({"accept", "decline", "counter"})

MAX_SHARED_KEEPSAKES = 32
MAX_KEEPSAKE_HISTORY = 12
_ID_TOKEN_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:\-]{0,119}$")
_NUMERIC_SCORE_HINT_RE = re.compile(
    r"(?:^|\b)(?:score|affinity|affection|intimacy|trust_points?|xp|level)\s*[:=]?\s*\d+",
    re.IGNORECASE,
)

ITEM_KIND_LABELS_CN: dict[str, str] = {
    "keepsake": "小纪念物",
    "everyday": "日常小物",
    "prepared_food": "做好的食物",
    "drink": "饮品",
    "tool": "小工具",
    "paper": "纸张便签",
    "vessel": "杯盏器皿",
    "ingredient": "食材",
    "snack": "小点心",
    "craft_material": "手作材料",
    "decor": "桌面摆件",
}

ZONE_LABELS_CN: dict[str, str] = {
    "home_desk": "书桌台面",
    "desk_surface": "书桌台面",
    "home_staging_corner": "顺手暂放角",
    "kitchen_counter": "备餐台",
    "dining_table": "餐桌台面",
    "home_fridge": "共享冰箱",
    "home_fridge_door": "冰箱门磁贴墙",
    "kitchen_stove": "灶台热源",
    "kitchen_sink": "厨房水槽",
}


class SharedKeepsakeError(ValueError):
    """Domain-level error carrying HTTP status and canonical reason_code."""

    def __init__(self, reason_code: str, detail: str = "", *, http_status: int = 400) -> None:
        super().__init__(detail or reason_code)
        self.reason_code = str(reason_code)
        self.detail = str(detail or reason_code)
        self.http_status = int(http_status)


def _clean_text(value: Any, *, field_name: str, max_len: int) -> str:
    if isinstance(value, (int, float, bool)) or not isinstance(value, str):
        raise SharedKeepsakeError(
            "INVALID_FIELDS", f"{field_name} must be a non-empty string", http_status=400
        )
    cleaned = re.sub(r"[\x00-\x1f\x7f]", " ", value).strip()
    if not cleaned:
        raise SharedKeepsakeError(
            "INVALID_FIELDS", f"{field_name} cannot be blank", http_status=400
        )
    if len(cleaned) > max_len:
        raise SharedKeepsakeError(
            "INVALID_FIELDS", f"{field_name} exceeds max length {max_len}", http_status=400
        )
    return cleaned


def _optional_text(value: Any, *, field_name: str, max_len: int) -> Optional[str]:
    if value is None:
        return None
    if isinstance(value, (int, float, bool)) or not isinstance(value, str):
        raise SharedKeepsakeError(
            "INVALID_FIELDS", f"{field_name} must be a string", http_status=400
        )
    cleaned = re.sub(r"[\x00-\x1f\x7f]", " ", value).strip()
    if not cleaned:
        return None
    if len(cleaned) > max_len:
        raise SharedKeepsakeError(
            "INVALID_FIELDS", f"{field_name} exceeds max length {max_len}", http_status=400
        )
    return cleaned


def _require_id_token(value: Any, *, field_name: str) -> str:
    if not isinstance(value, str) or not _ID_TOKEN_RE.match(value.strip()):
        raise SharedKeepsakeError(
            "INVALID_FIELDS", f"{field_name} must be a valid id token", http_status=400
        )
    return value.strip()


def _validate_meaning_text(value: Any, *, field_name: str = "meaning") -> str:
    if isinstance(value, (int, float, bool)):
        raise SharedKeepsakeError(
            "NUMERIC_TRUST_FORBIDDEN",
            f"{field_name} must be a qualitative explanation, not a number",
            http_status=400,
        )
    cleaned = _clean_text(value, field_name=field_name, max_len=240)
    if _NUMERIC_SCORE_HINT_RE.search(cleaned):
        raise SharedKeepsakeError(
            "NUMERIC_TRUST_FORBIDDEN",
            f"{field_name} cannot embed numeric score/xp expressions",
            http_status=400,
        )
    return cleaned


def _stable_keepsake_id(gift_id: str, object_id: str, now_iso: str, seq: int) -> str:
    raw = f"{gift_id}|{object_id}|{now_iso}|{seq}".encode("utf-8")
    return "sk_" + hashlib.sha256(raw).hexdigest()[:14]


def compute_gift_origin_digest(gift_doc: Mapping[str, Any]) -> str:
    """Compute immutable origin digest for an accepted item_gift_escrow row."""

    material = {
        "gift_id": str(gift_doc.get("gift_id") or ""),
        "item_label_cn": str(gift_doc.get("item_label_cn") or ""),
        "item_kind": str(gift_doc.get("item_kind") or ""),
        "offered_at": str(gift_doc.get("offered_at") or ""),
        "decided_at": str(gift_doc.get("decided_at") or ""),
        "materialized_object_id": str(gift_doc.get("materialized_object_id") or ""),
        "provenance": str(gift_doc.get("provenance") or "partner_gift"),
        "note": str(gift_doc.get("note") or ""),
        "decision_note": str(gift_doc.get("decision_note") or ""),
    }
    encoded = json.dumps(
        material, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def compute_object_identity_digest(obj_info: Mapping[str, Any]) -> str:
    """Compute immutable identity digest for a world matter object.

    Intentionally excludes ``current_zone_id``, ``parent_id``, ``placed_at``, and
    ``wear_state`` so moving or wearing the object does not break the keepsake link.
    """

    material = {
        "object_id": str(obj_info.get("object_id") or ""),
        "label_cn": str(obj_info.get("label_cn") or ""),
        "item_kind": str(obj_info.get("item_kind") or ""),
        "paper_like": bool(obj_info.get("paper_like")),
        "inscribed_text_cn": str(obj_info.get("inscribed_text_cn") or ""),
    }
    encoded = json.dumps(
        material, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _read_ecology_gifts_zero_write(
    day_root: Path | str,
) -> tuple[dict[str, dict[str, Any]], str]:
    """Read ``<day_root>/phone/v03_ecology.json`` item_gift_escrow zero-write."""

    root = Path(day_root)
    eco_path = _eco_bridge.ecology_state_path(root)
    try:
        if root.is_symlink() or eco_path.parent.is_symlink() or eco_path.is_symlink():
            return {}, "source_symlink_refused"
    except OSError:
        return {}, "source_corrupt"
    if not eco_path.exists():
        return {}, "source_missing"
    if not eco_path.is_file():
        return {}, "source_corrupt"

    doc, err_code = _eco_bridge.read_stored_ecology_zero_write(root)
    if err_code is not None:
        if "SYMLINK" in err_code:
            return {}, "source_symlink_refused"
        return {}, "source_corrupt"
    eco = doc.get("economy")
    if not isinstance(eco, Mapping):
        return {}, "source_corrupt"
    raw_gifts = eco.get("item_gift_escrow")
    if raw_gifts is None:
        return {}, "ok"
    if not isinstance(raw_gifts, Mapping):
        return {}, "source_corrupt"
    out: dict[str, dict[str, Any]] = {}
    for gid, grow in raw_gifts.items():
        if isinstance(gid, str) and gid.strip() and isinstance(grow, Mapping):
            row = copy.deepcopy(dict(grow))
            row.setdefault("gift_id", gid.strip())
            out[gid.strip()] = row
    return out, "ok"


def _zone_label_cn(zone_id: Optional[str], obj_info: Mapping[str, Any]) -> str:
    explicit = str(obj_info.get("current_zone_cn") or "").strip()
    if explicit:
        return explicit
    zid = str(zone_id or "").strip()
    if not zid:
        return "屋里"
    return ZONE_LABELS_CN.get(zid, "屋里共享区域")


def _verify_gift_and_object_live(
    day_root: Path | str,
    *,
    gift_id: Optional[str] = None,
    object_id: Optional[str] = None,
    actor_side: str = "partner",
    expected_gift_digest: Optional[str] = None,
    expected_object_digest: Optional[str] = None,
) -> tuple[bool, str, dict[str, Any]]:
    """Verify both ecology gift receipt and world matter object live (zero-write)."""

    gifts_by_id, eco_state = _read_ecology_gifts_zero_write(day_root)
    if eco_state != "ok":
        return False, eco_state, {"ecology_source_state": eco_state}

    matched_gift: Optional[dict[str, Any]] = None
    if gift_id:
        matched_gift = gifts_by_id.get(gift_id)
    elif object_id:
        for grow in gifts_by_id.values():
            if str(grow.get("materialized_object_id") or "") == object_id:
                matched_gift = grow
                break

    if matched_gift is None:
        return False, "gift_source_missing", {"ecology_source_state": "ok"}

    g_status = str(matched_gift.get("status") or "").upper()
    if g_status != "ACCEPTED":
        return False, "gift_not_accepted", {"ecology_source_state": "ok", "gift_status": g_status}

    mat_oid = str(matched_gift.get("materialized_object_id") or "").strip()
    if not mat_oid:
        return False, "object_not_materialized", {"ecology_source_state": "ok"}

    if object_id and mat_oid != object_id:
        return False, "source_id_mismatch", {"ecology_source_state": "ok"}

    actual_gift_digest = compute_gift_origin_digest(matched_gift)
    if expected_gift_digest and actual_gift_digest != expected_gift_digest:
        return False, "source_id_reused_or_mismatch", {"ecology_source_state": "ok"}

    obj_info = _matter.read_object_provenance_zero_write(
        day_root, mat_oid, actor_side=actor_side
    )
    matter_state = str(obj_info.get("source_state") or "source_corrupt")
    if matter_state != "ok":
        return False, matter_state, {"ecology_source_state": "ok", "matter_source_state": matter_state}

    if not obj_info.get("exists"):
        return False, "object_missing", {"ecology_source_state": "ok", "matter_source_state": "ok"}
    if not obj_info.get("active"):
        if obj_info.get("consumed"):
            return False, "object_consumed", {"ecology_source_state": "ok", "matter_source_state": "ok"}
        if obj_info.get("discarded"):
            return False, "object_discarded", {"ecology_source_state": "ok", "matter_source_state": "ok"}
        return False, "object_removed", {"ecology_source_state": "ok", "matter_source_state": "ok"}

    # Must remain visible to both sides (private zone / private object is invalidated for shared keepsake).
    if not obj_info.get("visible_to_partner") or not obj_info.get("visible"):
        return False, "object_not_visible", {"ecology_source_state": "ok", "matter_source_state": "ok"}

    if str(obj_info.get("lent_by") or "").strip():
        return False, "borrowed_item_not_gift", {"ecology_source_state": "ok", "matter_source_state": "ok"}

    actual_obj_digest = compute_object_identity_digest(obj_info)
    if expected_object_digest and actual_obj_digest != expected_object_digest:
        return False, "source_id_reused_or_mismatch", {"ecology_source_state": "ok", "matter_source_state": "ok"}

    eff_zone = obj_info.get("current_zone_id") or matched_gift.get("materialized_zone_id")
    item_kind = str(obj_info.get("item_kind") or matched_gift.get("item_kind") or "keepsake")
    return True, "verified", {
        "ecology_source_state": "ok",
        "matter_source_state": "ok",
        "source_kind": SUPPORTED_KEEPSAKE_SOURCE_KIND,
        "gift_id": str(matched_gift["gift_id"]),
        "object_id": mat_oid,
        "label_cn": str(obj_info.get("label_cn") or matched_gift.get("item_label_cn") or ""),
        "item_kind": item_kind,
        "item_kind_cn": ITEM_KIND_LABELS_CN.get(item_kind, "日常小物"),
        "offered_at": matched_gift.get("offered_at"),
        "decided_at": matched_gift.get("decided_at"),
        "gift_note": matched_gift.get("note"),
        "decision_note": matched_gift.get("decision_note"),
        "current_zone_id": eff_zone,
        "current_zone_cn": _zone_label_cn(eff_zone, obj_info),
        "wear_state": obj_info.get("wear_state") or "intact",
        "inscribed_text_cn": obj_info.get("inscribed_text_cn"),
        "gift_digest": actual_gift_digest,
        "object_identity_digest": actual_obj_digest,
    }


def _ensure_keepsake_list(state: dict[str, Any]) -> list[dict[str, Any]]:
    ra_root = state.setdefault("relationship_anchors", {})
    partner_bucket = ra_root.setdefault("partner", {})
    raw = partner_bucket.get("shared_keepsakes")
    if not isinstance(raw, list):
        raw = []
        partner_bucket["shared_keepsakes"] = raw
    return raw


def _find_keepsake_index(items: list[dict[str, Any]], keepsake_id: str) -> Optional[int]:
    for idx, row in enumerate(items):
        if isinstance(row, Mapping) and str(row.get("keepsake_id") or "") == keepsake_id:
            return idx
    return None


def _check_expected_revision(
    existing: Optional[Mapping[str, Any]],
    expected_revision: Any,
    *,
    required: bool,
) -> None:
    if existing is None:
        if expected_revision is not None:
            if (
                isinstance(expected_revision, bool)
                or not isinstance(expected_revision, int)
                or expected_revision != 0
            ):
                raise SharedKeepsakeError(
                    "KEEPSAKE_REVISION_CONFLICT",
                    "expected_keepsake_revision must be 0 or omitted for a new keepsake",
                    http_status=409,
                )
        return

    current_rev = int(existing.get("keepsake_revision") or 0)
    if expected_revision is None:
        if required:
            raise SharedKeepsakeError(
                "KEEPSAKE_REVISION_REQUIRED",
                f"Updating keepsake (rev {current_rev}) requires expected_keepsake_revision",
                http_status=409,
            )
        return
    if isinstance(expected_revision, bool) or not isinstance(expected_revision, int) or expected_revision < 0:
        raise SharedKeepsakeError(
            "INVALID_FIELDS",
            "expected_keepsake_revision must be a non-negative integer",
            http_status=400,
        )
    if expected_revision < current_rev:
        raise SharedKeepsakeError(
            "STALE_KEEPSAKE_REVISION",
            f"Stale expected_keepsake_revision {expected_revision} < current revision {current_rev}",
            http_status=409,
        )
    if expected_revision > current_rev:
        raise SharedKeepsakeError(
            "KEEPSAKE_REVISION_CONFLICT",
            f"expected_keepsake_revision {expected_revision} != current revision {current_rev}",
            http_status=409,
        )


def _compact_receipt(rec: Mapping[str, Any]) -> dict[str, Any]:
    """Return structural receipt ONLY — zero free text so replay never leaks stale/private data."""

    return {
        "keepsake_id": str(rec.get("keepsake_id") or ""),
        "source_kind": SUPPORTED_KEEPSAKE_SOURCE_KIND,
        "gift_id": str(rec.get("gift_id") or ""),
        "object_id": str(rec.get("object_id") or ""),
        "status": str(rec.get("status") or KEEPSAKE_PROPOSED),
        "keepsake_revision": int(rec.get("keepsake_revision") or 1),
        "meaning_revision": int(rec.get("meaning_revision") or 1),
        "proposed_by": rec.get("proposed_by"),
        "agreed_by": list(rec.get("agreed_by") or []),
        "declined_by": list(rec.get("declined_by") or []),
        "withdrawn_by": rec.get("withdrawn_by"),
        "retired_by": rec.get("retired_by"),
        "ownership_unchanged": True,
        "economy_unchanged": True,
        "numeric_score_forbidden": True,
    }


def _append_history(
    record: dict[str, Any],
    *,
    action: str,
    actor_side: str,
    meaning: Optional[str],
    note: Optional[str],
    now_iso: str,
) -> None:
    history = list(record.get("history") or []) if isinstance(record.get("history"), list) else []
    history.append(
        {
            "revision": int(record.get("keepsake_revision") or 1),
            "meaning_revision": int(record.get("meaning_revision") or 1),
            "status": record.get("status"),
            "action": action,
            "actor_side": actor_side,
            "meaning": meaning,
            "note": note,
            "gift_digest": record.get("gift_digest"),
            "object_identity_digest": record.get("object_identity_digest"),
            "at": now_iso,
        }
    )
    if len(history) > MAX_KEEPSAKE_HISTORY:
        del history[:-MAX_KEEPSAKE_HISTORY]
    record["history"] = history


def _evict_if_full(items: list[dict[str, Any]]) -> None:
    if len(items) < MAX_SHARED_KEEPSAKES:
        return
    for idx, row in enumerate(items):
        if isinstance(row, Mapping) and str(row.get("status") or "") in (
            KEEPSAKE_DISSOLVED,
            KEEPSAKE_INVALIDATED,
            KEEPSAKE_DECLINED,
            KEEPSAKE_WITHDRAWN,
        ):
            items.pop(idx)
            return
    raise SharedKeepsakeError(
        "SHARED_KEEPSAKES_FULL",
        f"Maximum {MAX_SHARED_KEEPSAKES} active shared keepsakes reached",
        http_status=409,
    )


def apply_propose_shared_keepsake(
    day_root: Path | str,
    state: dict[str, Any],
    *,
    actor_side: str,
    meaning: Any,
    gift_id: Any = None,
    object_id: Any = None,
    keepsake_id: Any = None,
    expected_keepsake_revision: Any = None,
    shared_with_partner: Any = True,
    now_iso: str,
) -> dict[str, Any]:
    """Propose a real accepted gift object as a shared keepsake or revise an existing proposal."""

    if actor_side not in ("partner", "subject"):
        raise SharedKeepsakeError("FORBIDDEN_ACTOR_SIDE", "Invalid actor_side", http_status=403)

    clean_meaning = _validate_meaning_text(meaning, field_name="meaning")
    if shared_with_partner is None:
        shared_flag = True
    elif isinstance(shared_with_partner, bool):
        shared_flag = shared_with_partner
    else:
        raise SharedKeepsakeError("INVALID_FIELDS", "shared_with_partner must be boolean", http_status=400)

    clean_kid = _require_id_token(keepsake_id, field_name="keepsake_id") if keepsake_id is not None else None
    clean_gid = _require_id_token(gift_id, field_name="gift_id") if gift_id is not None else None
    clean_oid = _require_id_token(object_id, field_name="object_id") if object_id is not None else None

    items = _ensure_keepsake_list(state)
    existing_idx: Optional[int] = None
    existing: Optional[dict[str, Any]] = None
    if clean_kid is not None:
        existing_idx = _find_keepsake_index(items, clean_kid)
        if existing_idx is None:
            raise SharedKeepsakeError("KEEPSAKE_NOT_FOUND", f"Unknown keepsake_id: {clean_kid}", http_status=404)
        existing = items[existing_idx]
        _check_expected_revision(existing, expected_keepsake_revision, required=True)
        # Keep bound source ids immutable on existing keepsake.
        bound_gid = str(existing.get("gift_id") or "")
        bound_oid = str(existing.get("object_id") or "")
        if clean_gid and clean_gid != bound_gid:
            raise SharedKeepsakeError("SOURCE_MISMATCH", "gift_id does not match existing keepsake", http_status=409)
        if clean_oid and clean_oid != bound_oid:
            raise SharedKeepsakeError("SOURCE_MISMATCH", "object_id does not match existing keepsake", http_status=409)
        clean_gid = bound_gid
        clean_oid = bound_oid
    else:
        if not clean_gid and not clean_oid:
            raise SharedKeepsakeError(
                "SOURCE_REQUIRED",
                "Either gift_id or object_id (or keepsake_id) is required",
                http_status=400,
            )

    ok, reason_tag, src = _verify_gift_and_object_live(
        day_root,
        gift_id=clean_gid,
        object_id=clean_oid,
        actor_side=actor_side,
        expected_gift_digest=str(existing.get("gift_digest") or "") if existing else None,
        expected_object_digest=str(existing.get("object_identity_digest") or "") if existing else None,
    )
    if not ok:
        if reason_tag in ("gift_not_accepted", "object_not_materialized", "borrowed_item_not_gift"):
            raise SharedKeepsakeError("SOURCE_NOT_ELIGIBLE", f"Source not eligible ({reason_tag})", http_status=409)
        if reason_tag == "object_not_visible":
            raise SharedKeepsakeError("OBJECT_NOT_VISIBLE", "Object is private or not visible to both sides", http_status=403)
        if reason_tag in ("object_consumed", "object_discarded", "object_removed", "source_id_reused_or_mismatch"):
            raise SharedKeepsakeError("OBJECT_UNAVAILABLE", f"World object unavailable ({reason_tag})", http_status=409)
        raise SharedKeepsakeError("SOURCE_UNAVAILABLE", f"Verifiable object source unavailable ({reason_tag})", http_status=409)

    resolved_gid = str(src["gift_id"])
    resolved_oid = str(src["object_id"])

    if existing is None:
        # Check if there is already a non-dissolved keepsake for this object_id.
        for row in items:
            if (
                isinstance(row, Mapping)
                and str(row.get("object_id") or "") == resolved_oid
                and str(row.get("status") or "") != KEEPSAKE_DISSOLVED
            ):
                raise SharedKeepsakeError(
                    "KEEPSAKE_ALREADY_EXISTS",
                    "An active keepsake already exists for this object; pass keepsake_id and expected_keepsake_revision to revise",
                    http_status=409,
                )
        _check_expected_revision(None, expected_keepsake_revision, required=False)
        _evict_if_full(items)
        seq = int(state.get("revision") or 0) + len(items) + 1
        new_kid = _stable_keepsake_id(resolved_gid, resolved_oid, now_iso, seq)
        record: dict[str, Any] = {
            "keepsake_id": new_kid,
            "source_kind": SUPPORTED_KEEPSAKE_SOURCE_KIND,
            "gift_id": resolved_gid,
            "object_id": resolved_oid,
            "gift_digest": src["gift_digest"],
            "object_identity_digest": src["object_identity_digest"],
            "status": KEEPSAKE_PROPOSED,
            "keepsake_revision": 1,
            "meaning_revision": 1,
            "proposed_by": actor_side,
            "proposed_meaning": clean_meaning,
            "agreed_by": [actor_side],
            "declined_by": [],
            "withdrawn_by": None,
            "retired_by": None,
            "response_note": None,
            "withdrawal_note": None,
            "retirement_reason": None,
            "shared_with_partner": shared_flag,
            "created_at": now_iso,
            "updated_at": now_iso,
            "last_revisited_at": now_iso,
            "last_agreed_at": None,
            "history": [],
        }
        _append_history(
            record,
            action="propose",
            actor_side=actor_side,
            meaning=clean_meaning,
            note=None,
            now_iso=now_iso,
        )
        items.append(record)
        return _compact_receipt(record)

    # Re-propose / revise existing keepsake (requires counterparty consent again).
    assert existing is not None and existing_idx is not None
    new_rev = int(existing.get("keepsake_revision") or 0) + 1
    new_m_rev = int(existing.get("meaning_revision") or 0) + 1
    existing["status"] = KEEPSAKE_PROPOSED
    existing["keepsake_revision"] = new_rev
    existing["meaning_revision"] = new_m_rev
    existing["proposed_by"] = actor_side
    existing["proposed_meaning"] = clean_meaning
    existing["agreed_by"] = [actor_side]
    existing["declined_by"] = []
    existing["withdrawn_by"] = None
    existing["retired_by"] = None
    existing["response_note"] = None
    existing["withdrawal_note"] = None
    existing["retirement_reason"] = None
    existing["shared_with_partner"] = shared_flag
    existing["updated_at"] = now_iso
    existing["last_revisited_at"] = now_iso
    _append_history(
        existing,
        action="revise_propose",
        actor_side=actor_side,
        meaning=clean_meaning,
        note=None,
        now_iso=now_iso,
    )
    items[existing_idx] = existing
    return _compact_receipt(existing)


def apply_respond_shared_keepsake(
    day_root: Path | str,
    state: dict[str, Any],
    *,
    actor_side: str,
    keepsake_id: Any,
    decision: Any,
    expected_keepsake_revision: Any,
    counter_meaning: Any = None,
    note: Any = None,
    now_iso: str,
) -> dict[str, Any]:
    """Counterparty responds to a pending keepsake proposal (accept / decline / counter)."""

    if actor_side not in ("partner", "subject"):
        raise SharedKeepsakeError("FORBIDDEN_ACTOR_SIDE", "Invalid actor_side", http_status=403)

    clean_kid = _require_id_token(keepsake_id, field_name="keepsake_id")
    if not isinstance(decision, str) or decision.strip().lower() not in KEEPSAKE_DECISIONS:
        raise SharedKeepsakeError(
            "INVALID_FIELDS", f"decision must be one of {sorted(KEEPSAKE_DECISIONS)}", http_status=400
        )
    dec = decision.strip().lower()
    clean_note = _optional_text(note, field_name="note", max_len=200)

    items = _ensure_keepsake_list(state)
    idx = _find_keepsake_index(items, clean_kid)
    if idx is None:
        raise SharedKeepsakeError("KEEPSAKE_NOT_FOUND", f"Unknown keepsake_id: {clean_kid}", http_status=404)
    rec = items[idx]
    _check_expected_revision(rec, expected_keepsake_revision, required=True)

    cur_status = str(rec.get("status") or "")
    if cur_status == KEEPSAKE_DISSOLVED:
        raise SharedKeepsakeError("KEEPSAKE_DISSOLVED", "Cannot respond to a dissolved keepsake", http_status=409)
    if cur_status == KEEPSAKE_MUTUAL and dec == "accept":
        raise SharedKeepsakeError("KEEPSAKE_ALREADY_MUTUAL", "Keepsake is already mutually agreed", http_status=409)

    proposer = str(rec.get("proposed_by") or "")
    if cur_status == KEEPSAKE_PROPOSED and actor_side == proposer:
        raise SharedKeepsakeError(
            "COUNTERPARTY_CONSENT_REQUIRED",
            "Proposer cannot accept, decline, or counter their own proposal; only the counterparty may respond",
            http_status=403,
        )
    if cur_status != KEEPSAKE_PROPOSED and dec in ("accept", "decline"):
        raise SharedKeepsakeError(
            "KEEPSAKE_NOT_PENDING",
            f"Cannot {dec} a keepsake in status {cur_status!r}; re-propose or counter first",
            http_status=409,
        )

    ok, reason_tag, _ = _verify_gift_and_object_live(
        day_root,
        gift_id=str(rec.get("gift_id") or ""),
        object_id=str(rec.get("object_id") or ""),
        actor_side=actor_side,
        expected_gift_digest=str(rec.get("gift_digest") or ""),
        expected_object_digest=str(rec.get("object_identity_digest") or ""),
    )
    if not ok:
        raise SharedKeepsakeError(
            "SOURCE_INVALIDATED",
            f"Underlying object or gift source is no longer valid ({reason_tag})",
            http_status=409,
        )

    new_rev = int(rec.get("keepsake_revision") or 0) + 1
    rec["keepsake_revision"] = new_rev
    rec["updated_at"] = now_iso
    rec["last_revisited_at"] = now_iso

    if dec == "accept":
        rec["status"] = KEEPSAKE_MUTUAL
        rec["agreed_by"] = ["partner", "subject"]
        rec["declined_by"] = []
        rec["withdrawn_by"] = None
        rec["response_note"] = clean_note
        rec["last_agreed_at"] = now_iso
        _append_history(
            rec,
            action="accept",
            actor_side=actor_side,
            meaning=rec.get("proposed_meaning"),
            note=clean_note,
            now_iso=now_iso,
        )
    elif dec == "decline":
        rec["status"] = KEEPSAKE_DECLINED
        rec["agreed_by"] = []
        rec["declined_by"] = [actor_side]
        rec["withdrawn_by"] = None
        rec["response_note"] = clean_note
        _append_history(
            rec,
            action="decline",
            actor_side=actor_side,
            meaning=rec.get("proposed_meaning"),
            note=clean_note,
            now_iso=now_iso,
        )
    else:  # counter
        clean_counter = _validate_meaning_text(counter_meaning, field_name="counter_meaning")
        rec["meaning_revision"] = int(rec.get("meaning_revision") or 0) + 1
        rec["status"] = KEEPSAKE_PROPOSED
        rec["proposed_by"] = actor_side
        rec["proposed_meaning"] = clean_counter
        rec["agreed_by"] = [actor_side]
        rec["declined_by"] = []
        rec["withdrawn_by"] = None
        rec["response_note"] = clean_note
        _append_history(
            rec,
            action="counter",
            actor_side=actor_side,
            meaning=clean_counter,
            note=clean_note,
            now_iso=now_iso,
        )

    items[idx] = rec
    return _compact_receipt(rec)


def apply_withdraw_shared_keepsake(
    day_root: Path | str,
    state: dict[str, Any],
    *,
    actor_side: str,
    keepsake_id: Any,
    expected_keepsake_revision: Any,
    note: Any = None,
    now_iso: str,
) -> dict[str, Any]:
    """Withdraw actor's own consent/proposal from a keepsake without touching the physical object."""

    if actor_side not in ("partner", "subject"):
        raise SharedKeepsakeError("FORBIDDEN_ACTOR_SIDE", "Invalid actor_side", http_status=403)

    clean_kid = _require_id_token(keepsake_id, field_name="keepsake_id")
    clean_note = _optional_text(note, field_name="note", max_len=200)

    items = _ensure_keepsake_list(state)
    idx = _find_keepsake_index(items, clean_kid)
    if idx is None:
        raise SharedKeepsakeError("KEEPSAKE_NOT_FOUND", f"Unknown keepsake_id: {clean_kid}", http_status=404)
    rec = items[idx]
    _check_expected_revision(rec, expected_keepsake_revision, required=True)

    cur_status = str(rec.get("status") or "")
    if cur_status not in (KEEPSAKE_PROPOSED, KEEPSAKE_MUTUAL):
        raise SharedKeepsakeError(
            "KEEPSAKE_NOT_WITHDRAWABLE",
            f"Cannot withdraw keepsake in status {cur_status!r}",
            http_status=409,
        )
    agreed = list(rec.get("agreed_by") or [])
    if actor_side not in agreed and str(rec.get("proposed_by") or "") != actor_side:
        raise SharedKeepsakeError(
            "FORBIDDEN_ACTOR_SIDE",
            "Actor has not consented to or proposed this keepsake",
            http_status=403,
        )

    rec["keepsake_revision"] = int(rec.get("keepsake_revision") or 0) + 1
    rec["status"] = KEEPSAKE_WITHDRAWN
    rec["agreed_by"] = []
    rec["withdrawn_by"] = actor_side
    rec["withdrawal_note"] = clean_note
    rec["updated_at"] = now_iso
    rec["last_revisited_at"] = now_iso
    _append_history(
        rec,
        action="withdraw",
        actor_side=actor_side,
        meaning=None,
        note=clean_note,
        now_iso=now_iso,
    )
    items[idx] = rec
    return _compact_receipt(rec)


def apply_dissolve_shared_keepsake(
    day_root: Path | str,
    state: dict[str, Any],
    *,
    actor_side: str,
    keepsake_id: Any,
    expected_keepsake_revision: Any,
    reason: Any = None,
    now_iso: str,
) -> dict[str, Any]:
    """Dissolve/retire a keepsake association without destroying the object or refunding gifts."""

    if actor_side not in ("partner", "subject"):
        raise SharedKeepsakeError("FORBIDDEN_ACTOR_SIDE", "Invalid actor_side", http_status=403)

    clean_kid = _require_id_token(keepsake_id, field_name="keepsake_id")
    clean_reason = _optional_text(reason, field_name="reason", max_len=200)

    items = _ensure_keepsake_list(state)
    idx = _find_keepsake_index(items, clean_kid)
    if idx is None:
        raise SharedKeepsakeError("KEEPSAKE_NOT_FOUND", f"Unknown keepsake_id: {clean_kid}", http_status=404)
    rec = items[idx]
    _check_expected_revision(rec, expected_keepsake_revision, required=True)

    if str(rec.get("status") or "") == KEEPSAKE_DISSOLVED:
        raise SharedKeepsakeError("KEEPSAKE_ALREADY_DISSOLVED", "Keepsake is already dissolved", http_status=409)

    rec["keepsake_revision"] = int(rec.get("keepsake_revision") or 0) + 1
    rec["status"] = KEEPSAKE_DISSOLVED
    rec["agreed_by"] = []
    rec["retired_by"] = actor_side
    rec["retirement_reason"] = clean_reason
    rec["updated_at"] = now_iso
    rec["last_revisited_at"] = now_iso
    _append_history(
        rec,
        action="dissolve",
        actor_side=actor_side,
        meaning=None,
        note=clean_reason,
        now_iso=now_iso,
    )
    items[idx] = rec
    return _compact_receipt(rec)


def _project_single_keepsake(
    day_root: Path | str,
    raw_rec: Mapping[str, Any],
    *,
    has_subject_capability: bool,
) -> dict[str, Any]:
    actor_side = "subject" if has_subject_capability else "partner"
    gid = str(raw_rec.get("gift_id") or "")
    oid = str(raw_rec.get("object_id") or "")
    stored_status = str(raw_rec.get("status") or KEEPSAKE_PROPOSED).upper()
    if stored_status not in KEEPSAKE_STATUSES:
        stored_status = KEEPSAKE_INVALIDATED

    ok, reason_tag, src = _verify_gift_and_object_live(
        day_root,
        gift_id=gid,
        object_id=oid,
        actor_side=actor_side,
        expected_gift_digest=str(raw_rec.get("gift_digest") or "") or None,
        expected_object_digest=str(raw_rec.get("object_identity_digest") or "") or None,
    )

    raw_history = raw_rec.get("history") if isinstance(raw_rec.get("history"), list) else []
    if not ok:
        # Strictly withhold all cached meaning, notes, provenance labels, and history text!
        safe_history = [
            {
                "revision": h.get("revision"),
                "meaning_revision": h.get("meaning_revision"),
                "status": h.get("status"),
                "action": h.get("action"),
                "actor_side": h.get("actor_side"),
                "at": h.get("at"),
                "meaning": None,
                "note": None,
                "text_withheld": True,
            }
            for h in raw_history
            if isinstance(h, Mapping)
        ]
        return {
            "keepsake_id": str(raw_rec.get("keepsake_id") or ""),
            "source_kind": SUPPORTED_KEEPSAKE_SOURCE_KIND,
            "gift_id": gid,
            "object_id": oid,
            "status": KEEPSAKE_INVALIDATED,
            "stored_status": stored_status,
            "keepsake_revision": int(raw_rec.get("keepsake_revision") or 0),
            "meaning_revision": int(raw_rec.get("meaning_revision") or 0),
            "shared_with_partner": bool(raw_rec.get("shared_with_partner", True)),
            "source_verified": False,
            "stale_text_withheld": True,
            "invalidation_reason": reason_tag,
            "proposed_by": raw_rec.get("proposed_by"),
            "proposed_meaning": None,
            "agreed_by": [],
            "declined_by": [],
            "withdrawn_by": raw_rec.get("withdrawn_by"),
            "retired_by": raw_rec.get("retired_by"),
            "response_note": None,
            "withdrawal_note": None,
            "retirement_reason": None,
            "provenance": None,
            "created_at": raw_rec.get("created_at"),
            "updated_at": raw_rec.get("updated_at"),
            "last_revisited_at": raw_rec.get("last_revisited_at"),
            "last_agreed_at": raw_rec.get("last_agreed_at"),
            "history": safe_history if has_subject_capability else safe_history[-4:],
            "ownership_unchanged_on_dissolve": True,
            "numeric_score_forbidden": True,
        }

    # Live source verified and visible to both sides.
    # For dissolved keepsakes, still show live object provenance (as object still exists) while marking retired.
    safe_history = []
    for h in raw_history:
        if not isinstance(h, Mapping):
            continue
        h_gd = str(h.get("gift_digest") or "")
        h_od = str(h.get("object_identity_digest") or "")
        if (h_gd and h_gd != src["gift_digest"]) or (h_od and h_od != src["object_identity_digest"]):
            safe_history.append(
                {
                    "revision": h.get("revision"),
                    "meaning_revision": h.get("meaning_revision"),
                    "status": h.get("status"),
                    "action": h.get("action"),
                    "actor_side": h.get("actor_side"),
                    "at": h.get("at"),
                    "meaning": None,
                    "note": None,
                    "text_withheld": True,
                }
            )
        else:
            safe_history.append(
                {
                    "revision": h.get("revision"),
                    "meaning_revision": h.get("meaning_revision"),
                    "status": h.get("status"),
                    "action": h.get("action"),
                    "actor_side": h.get("actor_side"),
                    "meaning": h.get("meaning"),
                    "note": h.get("note"),
                    "at": h.get("at"),
                    "text_withheld": False,
                }
            )

    provenance_out = {
        "source_kind": SUPPORTED_KEEPSAKE_SOURCE_KIND,
        "gift_id": src["gift_id"],
        "object_id": src["object_id"],
        "label_cn": src["label_cn"],
        "item_kind": src["item_kind"],
        "item_kind_cn": src["item_kind_cn"],
        "offered_at": src["offered_at"],
        "decided_at": src["decided_at"],
        "gift_note": src["gift_note"],
        "decision_note": src["decision_note"],
        "current_zone_id": src["current_zone_id"],
        "current_zone_cn": src["current_zone_cn"],
        "wear_state": src["wear_state"],
        "inscribed_text_cn": src["inscribed_text_cn"],
    }
    return {
        "keepsake_id": str(raw_rec.get("keepsake_id") or ""),
        "source_kind": SUPPORTED_KEEPSAKE_SOURCE_KIND,
        "gift_id": gid,
        "object_id": oid,
        "status": stored_status,
        "stored_status": stored_status,
        "keepsake_revision": int(raw_rec.get("keepsake_revision") or 0),
        "meaning_revision": int(raw_rec.get("meaning_revision") or 0),
        "shared_with_partner": bool(raw_rec.get("shared_with_partner", True)),
        "source_verified": True,
        "stale_text_withheld": False,
        "invalidation_reason": None,
        "proposed_by": raw_rec.get("proposed_by"),
        "proposed_meaning": raw_rec.get("proposed_meaning"),
        "agreed_by": list(raw_rec.get("agreed_by") or []),
        "declined_by": list(raw_rec.get("declined_by") or []),
        "withdrawn_by": raw_rec.get("withdrawn_by"),
        "retired_by": raw_rec.get("retired_by"),
        "response_note": raw_rec.get("response_note"),
        "withdrawal_note": raw_rec.get("withdrawal_note"),
        "retirement_reason": raw_rec.get("retirement_reason"),
        "provenance": provenance_out,
        "created_at": raw_rec.get("created_at"),
        "updated_at": raw_rec.get("updated_at"),
        "last_revisited_at": raw_rec.get("last_revisited_at"),
        "last_agreed_at": raw_rec.get("last_agreed_at"),
        "history": safe_history if has_subject_capability else safe_history[-4:],
        "ownership_unchanged_on_dissolve": True,
        "numeric_score_forbidden": True,
    }


def _list_eligible_gift_objects(
    day_root: Path | str,
    *,
    active_bound_object_ids: set[str],
    has_subject_capability: bool,
) -> tuple[list[dict[str, Any]], str, str]:
    gifts_by_id, eco_state = _read_ecology_gifts_zero_write(day_root)
    if eco_state != "ok":
        return [], eco_state, "unknown"

    actor_side = "subject" if has_subject_capability else "partner"
    eligible: list[dict[str, Any]] = []
    matter_state_seen = "ok"
    for gid, grow in sorted(gifts_by_id.items()):
        if str(grow.get("status") or "").upper() != "ACCEPTED":
            continue
        oid = str(grow.get("materialized_object_id") or "").strip()
        if not oid or oid in active_bound_object_ids:
            continue
        ok, reason_tag, src = _verify_gift_and_object_live(
            day_root,
            gift_id=gid,
            object_id=oid,
            actor_side=actor_side,
        )
        if not ok:
            if reason_tag in ("source_missing", "source_corrupt", "source_symlink_refused"):
                matter_state_seen = reason_tag
            continue
        eligible.append(
            {
                "source_kind": SUPPORTED_KEEPSAKE_SOURCE_KIND,
                "gift_id": src["gift_id"],
                "object_id": src["object_id"],
                "label_cn": src["label_cn"],
                "item_kind": src["item_kind"],
                "item_kind_cn": src["item_kind_cn"],
                "current_zone_id": src["current_zone_id"],
                "current_zone_cn": src["current_zone_cn"],
                "offered_at": src["offered_at"],
                "decided_at": src["decided_at"],
                "gift_note": src["gift_note"],
                "decision_note": src["decision_note"],
            }
        )
    return eligible, eco_state, matter_state_seen


def project_shared_keepsakes_live(
    day_root: Path | str,
    raw_partner_anchors: Mapping[str, Any],
    *,
    has_subject_capability: bool,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    """Project live-verified shared keepsakes, eligible gift objects, and legacy text anchors.

    Returns ``(projected_keepsakes, eligible_gift_objects, legacy_anchor_objects, meta)``.
    """

    raw_keepsakes = raw_partner_anchors.get("shared_keepsakes")
    keepsake_rows = raw_keepsakes if isinstance(raw_keepsakes, list) else []

    projected: list[dict[str, Any]] = []
    active_bound_object_ids: set[str] = set()
    for row in keepsake_rows:
        if not isinstance(row, Mapping):
            continue
        if not has_subject_capability and not bool(row.get("shared_with_partner", True)):
            continue
        proj = _project_single_keepsake(
            day_root,
            row,
            has_subject_capability=has_subject_capability,
        )
        projected.append(proj)
        if proj["status"] != KEEPSAKE_DISSOLVED and proj.get("object_id"):
            active_bound_object_ids.add(str(proj["object_id"]))

    eligible, eco_state, matter_state = _list_eligible_gift_objects(
        day_root,
        active_bound_object_ids=active_bound_object_ids,
        has_subject_capability=has_subject_capability,
    )

    raw_legacy = raw_partner_anchors.get("anchor_objects")
    legacy_out: list[dict[str, Any]] = []
    for item in (raw_legacy if isinstance(raw_legacy, list) else []):
        if not isinstance(item, Mapping):
            continue
        if not has_subject_capability and not bool(item.get("shared_with_partner", True)):
            continue
        entry = copy.deepcopy(dict(item))
        entry["source_mode"] = "legacy_unverified_text"
        entry["verified"] = False
        entry["status"] = "LEGACY_UNVERIFIED"
        entry["display_badge_cn"] = "旧日文字记述（尚未关联真实物件与来由）"
        legacy_out.append(entry)

    meta = {
        "source_kind": SUPPORTED_KEEPSAKE_SOURCE_KIND,
        "ecology_source_state": eco_state,
        "matter_source_state": matter_state,
        "total_count": len(projected),
        "mutual_count": sum(1 for k in projected if k["status"] == KEEPSAKE_MUTUAL),
        "proposed_count": sum(1 for k in projected if k["status"] == KEEPSAKE_PROPOSED),
        "invalidated_count": sum(1 for k in projected if k["status"] == KEEPSAKE_INVALIDATED),
        "eligible_gift_count": len(eligible),
        "legacy_unverified_count": len(legacy_out),
        "ownership_unchanged_on_dissolve": True,
        "numeric_score_forbidden": True,
    }
    return projected, eligible, legacy_out, meta


__all__ = [
    "ITEM_KIND_LABELS_CN",
    "KEEPSAKE_DECISIONS",
    "KEEPSAKE_DECLINED",
    "KEEPSAKE_DISSOLVED",
    "KEEPSAKE_INVALIDATED",
    "KEEPSAKE_MUTUAL",
    "KEEPSAKE_PROPOSED",
    "KEEPSAKE_STATUSES",
    "KEEPSAKE_WITHDRAWN",
    "MAX_KEEPSAKE_HISTORY",
    "MAX_SHARED_KEEPSAKES",
    "SUPPORTED_KEEPSAKE_SOURCE_KIND",
    "SharedKeepsakeError",
    "ZONE_LABELS_CN",
    "apply_dissolve_shared_keepsake",
    "apply_propose_shared_keepsake",
    "apply_respond_shared_keepsake",
    "apply_withdraw_shared_keepsake",
    "compute_gift_origin_digest",
    "compute_object_identity_digest",
    "project_shared_keepsakes_live",
]
