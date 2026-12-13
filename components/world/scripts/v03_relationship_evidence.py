#!/usr/bin/env python3
"""0.3 Ch.01 concrete shared-experience relationship evidence engine.

Strict guarantees:
- Non-numeric qualitative trust claims only (scores, affection bars, and silence/chat-count
  penalties are strictly rejected).
- Single supported verifiable source class in this slice: ``shared_material`` persisted in
  ``<day_root>/phone/v03_encounters.json`` with ``author_side == "partner"``,
  ``visibility == "shared"``, ``status in ("OPENED_PARTIAL", "USED_IN_WORK")``, and a
  server-computed content/identity digest (``source_digest``).
- Opening/using a material only proves contact with the material, not comprehension,
  correctness, or co-completion; any stance remains the character's independent expression.
- Zero cached source excerpts/titles on disk in ``trust_claims``; every read and context
  injection re-verifies live against ``v03_encounters.json``.
- When any basis becomes invalid (withdrawn, missing, corrupt, content mismatch, or
  unexperienced), ``status`` degrades to ``UNKNOWN`` and all dependent text (``trust_stance``,
  ``reason``, ``prior_stance``, ``prior_reason``, ``resolution_note``, ``dispute.note``,
  ``history`` text, and ``basis`` titles/excerpts) is withheld so stale content cannot be
  resurrected from snapshots or disk caches.
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Optional

TRUST_DOMAINS: tuple[str, ...] = (
    "daily_care",
    "creative_feedback",
    "errands_and_keys",
    "quiet_companionship",
    "craft_exchange",
)

TRUST_DOMAIN_LABELS_CN: dict[str, str] = {
    "creative_feedback": "创作反馈与意见交流",
    "craft_exchange": "手作与共读交流",
    "daily_care": "日常照料",
    "errands_and_keys": "托付与跑腿",
    "quiet_companionship": "安静陪伴",
}

CLAIM_SUPPORTED = "SUPPORTED"
CLAIM_CONTESTED = "CONTESTED"
CLAIM_UNKNOWN = "UNKNOWN"
CLAIM_STATUSES: tuple[str, ...] = (CLAIM_SUPPORTED, CLAIM_CONTESTED, CLAIM_UNKNOWN)

SUPPORTED_BASIS_KINDS: tuple[str, ...] = ("shared_material",)
BASIS_SUPPORTED_MATERIAL_STATUSES: frozenset[str] = frozenset(
    {"OPENED_PARTIAL", "USED_IN_WORK"}
)

EXPLICIT_UNSUPPORTED_BASIS_KINDS: tuple[dict[str, str], ...] = (
    {"kind": "chat_count", "label": "聊天次数/回复频率（原则禁止）"},
    {"kind": "silence_duration", "label": "沉默/未联系时长（原则禁止）"},
    {"kind": "client_summary", "label": "客户端自填摘要或未核验文本"},
    {"kind": "model_self_report", "label": "模型口头自报记得"},
    {"kind": "private_diary", "label": "私密日记或未公开片段"},
    {"kind": "npc_hearsay", "label": "街坊二手听说"},
    {"kind": "received_unopened_material", "label": "尚未翻阅的封存材料"},
    {"kind": "kitchen_or_gift", "label": "厨房消费与礼物托管（本批暂未接入）"},
)

UNSUPPORTED_BASIS_KIND_SET: frozenset[str] = frozenset(
    {
        "chat_count",
        "ephemeral_chat_count",
        "silence_duration",
        "client_summary",
        "arbitrary_text",
        "model_self_report",
        "private_diary",
        "private_encounter",
        "npc_hearsay",
        "received_unopened_material",
        "kitchen_dish",
        "kitchen_or_gift",
        "gift_escrow",
        "contact_event",
    }
)

MAX_BASIS_PER_CLAIM = 8
MAX_CLAIM_HISTORY = 12
_ID_TOKEN_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:\-]{0,119}$")
_BASIS_ITEM_ALLOWED_KEYS: frozenset[str] = frozenset({"kind", "ref_id"})
_NUMERIC_SCORE_HINT_RE = re.compile(
    r"(?:^|\b)(?:score|affinity|affection|intimacy|trust_points?|xp|level)\s*[:=]?\s*\d+",
    re.IGNORECASE,
)


class RelationshipEvidenceError(ValueError):
    """Domain-level error carrying HTTP status and canonical reason_code."""

    def __init__(self, reason_code: str, detail: str = "", *, http_status: int = 400) -> None:
        super().__init__(detail or reason_code)
        self.reason_code = str(reason_code)
        self.detail = str(detail or reason_code)
        self.http_status = int(http_status)


def _clean_text(value: Any, *, field_name: str, max_len: int) -> str:
    if isinstance(value, (int, float, bool)) or not isinstance(value, str):
        raise RelationshipEvidenceError(
            "INVALID_FIELDS", f"{field_name} must be a non-empty string", http_status=400
        )
    cleaned = re.sub(r"[\x00-\x1f\x7f]", " ", value).strip()
    if not cleaned:
        raise RelationshipEvidenceError(
            "INVALID_FIELDS", f"{field_name} cannot be blank", http_status=400
        )
    if len(cleaned) > max_len:
        raise RelationshipEvidenceError(
            "INVALID_FIELDS", f"{field_name} exceeds max length {max_len}", http_status=400
        )
    return cleaned


def _require_id_token(value: Any, *, field_name: str) -> str:
    if not isinstance(value, str) or not _ID_TOKEN_RE.match(value.strip()):
        raise RelationshipEvidenceError(
            "INVALID_FIELDS", f"{field_name} must be a valid id token", http_status=400
        )
    return value.strip()


def _validate_domain(domain: Any) -> str:
    if isinstance(domain, list):
        raise RelationshipEvidenceError(
            "SINGLE_EVENT_GENERALIZATION_FORBIDDEN",
            "A domain claim must target exactly one domain, not a list",
            http_status=400,
        )
    if not isinstance(domain, str) or not domain.strip():
        raise RelationshipEvidenceError(
            "INVALID_FIELDS", f"domain must be one of {list(TRUST_DOMAINS)}", http_status=400
        )
    cleaned = domain.strip()
    if cleaned in ("all", "*", "global", "overall", "full_trust"):
        raise RelationshipEvidenceError(
            "SINGLE_EVENT_GENERALIZATION_FORBIDDEN",
            "Single events cannot generalize to overall/all-domain trust",
            http_status=400,
        )
    if cleaned not in TRUST_DOMAINS:
        raise RelationshipEvidenceError(
            "UNSUPPORTED_TRUST_DOMAIN",
            f"Unsupported trust domain {cleaned!r}; allowed: {list(TRUST_DOMAINS)}",
            http_status=400,
        )
    return cleaned


def compute_shared_material_digest(row: Mapping[str, Any]) -> str:
    """Compute immutable server identity+content digest for one ``shared_material``."""

    env = row.get("content_envelope") if isinstance(row.get("content_envelope"), Mapping) else {}
    material = {
        "material_id": str(row.get("material_id") or ""),
        "title_cn": str(row.get("title_cn") or ""),
        "excerpt_cn": str(row.get("excerpt_cn") or ""),
        "topic_tag": str(row.get("topic_tag") or ""),
        "dropped_at": str(row.get("dropped_at") or ""),
        "author_side": str(env.get("author_side") or "partner"),
        "visibility": str(env.get("visibility") or "shared"),
        "created_at": str(env.get("created_at") or row.get("dropped_at") or ""),
    }
    encoded = json.dumps(
        material, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def read_shared_materials_readonly(
    day_root: Path | str,
) -> tuple[dict[str, dict[str, Any]], str]:
    """Strictly zero-write read of ``<day_root>/phone/v03_encounters.json``.

    Never creates directories or default files.
    Returns ``(materials_by_id, source_state)`` where ``source_state`` is one of:
    ``"ok"``, ``"source_missing"``, ``"source_corrupt"``, ``"source_symlink_refused"``.
    """

    root = Path(day_root)
    if root.is_symlink():
        return {}, "source_symlink_refused"
    phone_dir = root / "phone"
    if phone_dir.is_symlink():
        return {}, "source_symlink_refused"
    enc_path = phone_dir / "v03_encounters.json"
    if enc_path.is_symlink():
        return {}, "source_symlink_refused"
    if not enc_path.exists():
        return {}, "source_missing"
    if not enc_path.is_file():
        return {}, "source_corrupt"
    try:
        raw_text = enc_path.read_text(encoding="utf-8")
        doc = json.loads(raw_text)
    except (OSError, UnicodeDecodeError, ValueError):
        return {}, "source_corrupt"
    if not isinstance(doc, Mapping):
        return {}, "source_corrupt"
    rows = doc.get("shared_materials")
    if rows is None:
        return {}, "ok"
    if not isinstance(rows, list):
        return {}, "source_corrupt"
    by_id: dict[str, dict[str, Any]] = {}
    for row in rows:
        if not isinstance(row, Mapping):
            return {}, "source_corrupt"
        mid = row.get("material_id")
        if isinstance(mid, str) and mid.strip():
            by_id[mid.strip()] = copy.deepcopy(dict(row))
    return by_id, "ok"


def _evaluate_shared_material_row(
    row: Optional[Mapping[str, Any]],
    *,
    source_state: str,
    expected_digest: Optional[str] = None,
) -> tuple[bool, str, dict[str, Any]]:
    """Verify one ``shared_material`` record live."""

    if source_state != "ok":
        return False, source_state, {}
    if not isinstance(row, Mapping):
        return False, "source_missing", {}

    env = row.get("content_envelope") if isinstance(row.get("content_envelope"), Mapping) else {}
    author_side = str(env.get("author_side") or "partner")
    visibility = str(env.get("visibility") or "shared")
    if author_side != "partner" or visibility != "shared":
        return False, "source_visibility_invalid", {}

    status = str(row.get("status") or "").strip().upper()
    if status == "WITHDRAWN" or env.get("withdrawn") is True:
        return False, "source_withdrawn", {}
    if status not in BASIS_SUPPORTED_MATERIAL_STATUSES:
        return False, "source_not_experienced", {}

    actual_digest = compute_shared_material_digest(row)
    if expected_digest and actual_digest != expected_digest:
        return False, "source_content_mismatch", {}

    meta = {
        "title_cn": str(row.get("title_cn") or ""),
        "topic_tag": str(row.get("topic_tag") or ""),
        "source_status": status,
        "opened_pages": list(row.get("opened_pages") or []),
        "used_in_artifact_id": row.get("used_in_artifact_id"),
        "source_digest": actual_digest,
        "dropped_at": row.get("dropped_at"),
        "updated_at": row.get("updated_at"),
    }
    return True, "verified", meta


def _verify_requested_basis(
    day_root: Path | str,
    raw_basis: Any,
    *,
    now_iso: str,
) -> list[dict[str, Any]]:
    if not isinstance(raw_basis, list) or not raw_basis:
        raise RelationshipEvidenceError(
            "BASIS_REQUIRED",
            "A domain trust claim requires at least one verifiable shared_material basis item",
            http_status=400,
        )
    if len(raw_basis) > MAX_BASIS_PER_CLAIM:
        raise RelationshipEvidenceError(
            "INVALID_FIELDS",
            f"basis cannot exceed {MAX_BASIS_PER_CLAIM} items",
            http_status=400,
        )

    parsed_refs: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for idx, entry in enumerate(raw_basis):
        if not isinstance(entry, Mapping):
            raise RelationshipEvidenceError(
                "INVALID_FIELDS", f"basis[{idx}] must be an object", http_status=400
            )
        extra_keys = sorted(set(entry.keys()) - _BASIS_ITEM_ALLOWED_KEYS)
        if extra_keys:
            raise RelationshipEvidenceError(
                "CLIENT_SUMMARY_NOT_AUTHORITATIVE",
                f"basis[{idx}] only accepts kind and ref_id; client fields {extra_keys} are refused",
                http_status=400,
            )
        kind_raw = entry.get("kind")
        if not isinstance(kind_raw, str) or not kind_raw.strip():
            raise RelationshipEvidenceError(
                "INVALID_FIELDS", f"basis[{idx}].kind is required", http_status=400
            )
        kind = kind_raw.strip().lower()
        if kind in UNSUPPORTED_BASIS_KIND_SET or kind not in SUPPORTED_BASIS_KINDS:
            raise RelationshipEvidenceError(
                "UNSUPPORTED_BASIS_SOURCE",
                f"Basis kind {kind!r} is not supported; only {list(SUPPORTED_BASIS_KINDS)} is verifiable",
                http_status=400,
            )
        ref_id = _require_id_token(entry.get("ref_id"), field_name=f"basis[{idx}].ref_id")
        pair = (kind, ref_id)
        if pair not in seen:
            seen.add(pair)
            parsed_refs.append(pair)

    materials_by_id, source_state = read_shared_materials_readonly(day_root)
    if source_state != "ok":
        raise RelationshipEvidenceError(
            "BASIS_SOURCE_UNAVAILABLE",
            f"Verifiable shared_material source is unavailable ({source_state})",
            http_status=409,
        )

    verified_list: list[dict[str, Any]] = []
    for kind, ref_id in parsed_refs:
        row = materials_by_id.get(ref_id)
        if row is None:
            raise RelationshipEvidenceError(
                "BASIS_NOT_VERIFIED",
                f"shared_material {ref_id!r} was not found in persistent encounters store",
                http_status=400,
            )
        ok, state_reason, meta = _evaluate_shared_material_row(row, source_state="ok")
        if not ok:
            if state_reason == "source_withdrawn":
                raise RelationshipEvidenceError(
                    "BASIS_WITHDRAWN",
                    f"shared_material {ref_id!r} was withdrawn and cannot support a claim",
                    http_status=409,
                )
            if state_reason == "source_not_experienced":
                raise RelationshipEvidenceError(
                    "BASIS_NOT_EXPERIENCED",
                    f"shared_material {ref_id!r} has not been opened or used by subject yet",
                    http_status=409,
                )
            if state_reason == "source_visibility_invalid":
                raise RelationshipEvidenceError(
                    "BASIS_VISIBILITY_FORBIDDEN",
                    f"shared_material {ref_id!r} does not satisfy partner/shared visibility",
                    http_status=403,
                )
            raise RelationshipEvidenceError(
                "BASIS_NOT_VERIFIED",
                f"shared_material {ref_id!r} failed verification ({state_reason})",
                http_status=400,
            )
        verified_list.append(
            {
                "kind": kind,
                "ref_id": ref_id,
                "source_digest": meta["source_digest"],
                "verified_at": now_iso,
                "recorded_source_status": meta["source_status"],
            }
        )
    return verified_list


def apply_revise_relationship_claim(
    day_root: Path | str,
    state: dict[str, Any],
    *,
    domain: Any,
    trust_stance: Any,
    scope: Any,
    reason: Any,
    basis: Any,
    expected_claim_revision: Any = None,
    address_dispute: Any = False,
    resolution_note: Any = None,
    shared_with_partner: Any = True,
    now_iso: str,
) -> dict[str, Any]:
    """Subject-only creation or revision of one verified domain trust claim."""

    clean_domain = _validate_domain(domain)
    if isinstance(trust_stance, (int, float, bool)):
        raise RelationshipEvidenceError(
            "NUMERIC_TRUST_FORBIDDEN",
            "trust_stance must be a non-numeric qualitative statement",
            http_status=400,
        )
    clean_stance = _clean_text(trust_stance, field_name="trust_stance", max_len=160)
    if _NUMERIC_SCORE_HINT_RE.search(clean_stance):
        raise RelationshipEvidenceError(
            "NUMERIC_TRUST_FORBIDDEN",
            "trust_stance cannot embed numeric score/xp expressions",
            http_status=400,
        )
    clean_scope = _clean_text(scope, field_name="scope", max_len=160)
    clean_reason = _clean_text(reason, field_name="reason", max_len=240)
    if not isinstance(shared_with_partner, bool):
        if shared_with_partner is None:
            shared_flag = True
        else:
            raise RelationshipEvidenceError(
                "INVALID_FIELDS", "shared_with_partner must be boolean", http_status=400
            )
    else:
        shared_flag = shared_with_partner

    if address_dispute is None:
        ack_dispute = False
    elif isinstance(address_dispute, bool):
        ack_dispute = address_dispute
    else:
        raise RelationshipEvidenceError(
            "INVALID_FIELDS", "address_dispute must be boolean", http_status=400
        )

    ra_root = state.setdefault("relationship_anchors", {})
    partner_bucket = ra_root.setdefault("partner", {})
    claims_map = partner_bucket.setdefault("trust_claims", {})
    existing = claims_map.get(clean_domain) if isinstance(claims_map.get(clean_domain), Mapping) else None
    current_rev = int(existing.get("revision") or 0) if existing is not None else 0

    if current_rev >= 1:
        if expected_claim_revision is None:
            raise RelationshipEvidenceError(
                "CLAIM_REVISION_REQUIRED",
                f"Revising existing claim {clean_domain!r} (rev {current_rev}) requires expected_claim_revision",
                http_status=409,
            )
        if isinstance(expected_claim_revision, bool) or not isinstance(expected_claim_revision, int) or expected_claim_revision < 0:
            raise RelationshipEvidenceError(
                "INVALID_FIELDS",
                "expected_claim_revision must be a non-negative integer",
                http_status=400,
            )
        if expected_claim_revision < current_rev:
            raise RelationshipEvidenceError(
                "STALE_CLAIM_REVISION",
                f"Stale expected_claim_revision {expected_claim_revision} < current revision {current_rev}",
                http_status=409,
            )
        if expected_claim_revision > current_rev:
            raise RelationshipEvidenceError(
                "CLAIM_REVISION_CONFLICT",
                f"expected_claim_revision {expected_claim_revision} != current revision {current_rev}",
                http_status=409,
            )
    elif expected_claim_revision is not None:
        if isinstance(expected_claim_revision, bool) or not isinstance(expected_claim_revision, int) or expected_claim_revision != 0:
            raise RelationshipEvidenceError(
                "CLAIM_REVISION_CONFLICT",
                "expected_claim_revision must be 0 or omitted for a new domain claim",
                http_status=409,
            )

    clean_resolution: Optional[str] = None
    if existing is not None and str(existing.get("status") or "") == CLAIM_CONTESTED:
        if not ack_dispute or resolution_note is None:
            raise RelationshipEvidenceError(
                "DISPUTE_ACKNOWLEDGEMENT_REQUIRED",
                "Re-grounding a CONTESTED claim requires address_dispute=true and resolution_note",
                http_status=409,
            )
        clean_resolution = _clean_text(resolution_note, field_name="resolution_note", max_len=200)
    elif resolution_note is not None:
        clean_resolution = _clean_text(resolution_note, field_name="resolution_note", max_len=200)

    verified_basis = _verify_requested_basis(day_root, basis, now_iso=now_iso)

    # Idempotent no-op if an already SUPPORTED claim has identical semantics and basis digests.
    if existing is not None and str(existing.get("status") or "") == CLAIM_SUPPORTED:
        existing_sig = [
            (str(b.get("kind") or ""), str(b.get("ref_id") or ""), str(b.get("source_digest") or ""))
            for b in (existing.get("basis") or [])
            if isinstance(b, Mapping)
        ]
        new_sig = [
            (b["kind"], b["ref_id"], b["source_digest"]) for b in verified_basis
        ]
        materials_by_id, src_state = read_shared_materials_readonly(day_root)
        live_still_ok = src_state == "ok" and all(
            _evaluate_shared_material_row(
                materials_by_id.get(b["ref_id"]),
                source_state=src_state,
                expected_digest=b["source_digest"],
            )[0]
            for b in verified_basis
        )
        if (
            live_still_ok
            and existing.get("trust_stance") == clean_stance
            and existing.get("scope") == clean_scope
            and existing.get("reason") == clean_reason
            and bool(existing.get("shared_with_partner", True)) == shared_flag
            and existing_sig == new_sig
        ):
            return {
                "target_id": "partner",
                "domain": clean_domain,
                "status": CLAIM_SUPPORTED,
                "revision": current_rev,
                "unchanged": True,
                "basis_refs": [b["ref_id"] for b in verified_basis],
                "numeric_score_forbidden": True,
            }

    new_rev = current_rev + 1
    prior_stance: Optional[str] = None
    prior_reason: Optional[str] = None
    prior_revision: Optional[int] = None
    if existing is not None:
        prior_revision = current_rev
        # Only carry prior text forward if existing basis was still valid; never resurrect invalidated text.
        materials_by_id, src_state = read_shared_materials_readonly(day_root)
        prev_basis = existing.get("basis") if isinstance(existing.get("basis"), list) else []
        prev_valid = src_state == "ok" and bool(prev_basis) and all(
            isinstance(b, Mapping)
            and _evaluate_shared_material_row(
                materials_by_id.get(str(b.get("ref_id") or "")),
                source_state=src_state,
                expected_digest=str(b.get("source_digest") or ""),
            )[0]
            for b in prev_basis
        )
        if prev_valid:
            prior_stance = existing.get("trust_stance")
            prior_reason = existing.get("reason")

    history = list(existing.get("history") or []) if existing is not None and isinstance(existing.get("history"), list) else []
    history.append(
        {
            "revision": new_rev,
            "status": CLAIM_SUPPORTED,
            "trust_stance": clean_stance,
            "scope": clean_scope,
            "reason": clean_reason,
            "resolution_note": clean_resolution,
            "basis_refs": [f"{b['kind']}:{b['ref_id']}" for b in verified_basis],
            "basis_digests": [b["source_digest"] for b in verified_basis],
            "changed_by": "subject",
            "at": now_iso,
        }
    )
    if len(history) > MAX_CLAIM_HISTORY:
        del history[:-MAX_CLAIM_HISTORY]

    record = {
        "domain": clean_domain,
        "trust_stance": clean_stance,
        "scope": clean_scope,
        "reason": clean_reason,
        "prior_stance": prior_stance,
        "prior_reason": prior_reason,
        "prior_revision": prior_revision,
        "resolution_note": clean_resolution,
        "basis": verified_basis,
        "status": CLAIM_SUPPORTED,
        "revision": new_rev,
        "shared_with_partner": shared_flag,
        "updated_at": now_iso,
        "dispute": None,
        "history": history,
    }
    claims_map[clean_domain] = record
    # Sync qualitative string into trust_by_domain for non-numeric visibility when shared.
    tbd = partner_bucket.setdefault("trust_by_domain", {})
    if shared_flag:
        tbd[clean_domain] = clean_stance
    return {
        "target_id": "partner",
        "domain": clean_domain,
        "status": CLAIM_SUPPORTED,
        "revision": new_rev,
        "unchanged": False,
        "basis_refs": [b["ref_id"] for b in verified_basis],
        "numeric_score_forbidden": True,
    }


def apply_dispute_relationship_basis(
    day_root: Path | str,
    state: dict[str, Any],
    *,
    domain: Any,
    reason_note: Any,
    basis_ref_id: Any = None,
    expected_claim_revision: Any = None,
    now_iso: str,
) -> dict[str, Any]:
    """Partner-only action to flag an inaccuracy in a visible domain claim's basis."""

    clean_domain = _validate_domain(domain)
    clean_note = _clean_text(reason_note, field_name="reason_note", max_len=200)
    clean_ref_id: Optional[str] = None
    if basis_ref_id is not None:
        clean_ref_id = _require_id_token(basis_ref_id, field_name="basis_ref_id")

    ra_root = state.get("relationship_anchors") if isinstance(state.get("relationship_anchors"), Mapping) else {}
    partner_bucket = ra_root.get("partner") if isinstance(ra_root.get("partner"), Mapping) else {}
    claims_map = partner_bucket.get("trust_claims") if isinstance(partner_bucket.get("trust_claims"), dict) else {}
    existing = claims_map.get(clean_domain)
    if not isinstance(existing, dict) or not bool(existing.get("shared_with_partner", True)):
        raise RelationshipEvidenceError(
            "CLAIM_NOT_FOUND",
            f"No partner-visible structured claim exists for domain {clean_domain!r}",
            http_status=404,
        )

    current_rev = int(existing.get("revision") or 0)
    if expected_claim_revision is not None:
        if isinstance(expected_claim_revision, bool) or not isinstance(expected_claim_revision, int) or expected_claim_revision < 0:
            raise RelationshipEvidenceError(
                "INVALID_FIELDS", "expected_claim_revision must be a non-negative integer", http_status=400
            )
        if expected_claim_revision < current_rev:
            raise RelationshipEvidenceError(
                "STALE_CLAIM_REVISION",
                f"Stale expected_claim_revision {expected_claim_revision} < current revision {current_rev}",
                http_status=409,
            )
        if expected_claim_revision > current_rev:
            raise RelationshipEvidenceError(
                "CLAIM_REVISION_CONFLICT",
                f"expected_claim_revision {expected_claim_revision} != current revision {current_rev}",
                http_status=409,
            )

    stored_basis = existing.get("basis") if isinstance(existing.get("basis"), list) else []
    if clean_ref_id is not None and not any(
        isinstance(b, Mapping) and str(b.get("ref_id") or "") == clean_ref_id for b in stored_basis
    ):
        raise RelationshipEvidenceError(
            "BASIS_REF_NOT_IN_CLAIM",
            f"basis_ref_id {clean_ref_id!r} is not part of claim {clean_domain!r}",
            http_status=404,
        )

    # Check if source is already invalid; if so, keep/mark honest invalidation rather than faking SUPPORTED.
    materials_by_id, src_state = read_shared_materials_readonly(day_root)
    if src_state == "ok" and stored_basis:
        for b in stored_basis:
            if isinstance(b, Mapping):
                ok, reason_tag, _ = _evaluate_shared_material_row(
                    materials_by_id.get(str(b.get("ref_id") or "")),
                    source_state=src_state,
                    expected_digest=str(b.get("source_digest") or ""),
                )
                if not ok and reason_tag == "source_withdrawn":
                    raise RelationshipEvidenceError(
                        "BASIS_ALREADY_WITHDRAWN",
                        "Cited shared_material is already withdrawn; claim is already invalidated",
                        http_status=409,
                    )

    new_rev = current_rev + 1
    dispute_record = {
        "disputed": True,
        "note": clean_note,
        "basis_ref_id": clean_ref_id,
        "disputed_by": "partner",
        "disputed_at": now_iso,
        "at_revision": current_rev,
    }
    history = list(existing.get("history") or []) if isinstance(existing.get("history"), list) else []
    history.append(
        {
            "revision": new_rev,
            "status": CLAIM_CONTESTED,
            "dispute_note": clean_note,
            "basis_ref_id": clean_ref_id,
            "changed_by": "partner",
            "at": now_iso,
        }
    )
    if len(history) > MAX_CLAIM_HISTORY:
        del history[:-MAX_CLAIM_HISTORY]

    existing["status"] = CLAIM_CONTESTED
    existing["revision"] = new_rev
    existing["dispute"] = dispute_record
    existing["updated_at"] = now_iso
    existing["history"] = history

    return {
        "target_id": "partner",
        "domain": clean_domain,
        "status": CLAIM_CONTESTED,
        "revision": new_rev,
        "dispute": copy.deepcopy(dispute_record),
        "numeric_score_forbidden": True,
    }


def _project_single_structured_claim(
    domain: str,
    raw_claim: Mapping[str, Any],
    *,
    materials_by_id: Mapping[str, Mapping[str, Any]],
    source_state: str,
    has_subject_capability: bool,
) -> dict[str, Any]:
    raw_basis = raw_claim.get("basis") if isinstance(raw_claim.get("basis"), list) else []
    projected_basis: list[dict[str, Any]] = []
    invalidation_reasons: list[str] = []

    for b in raw_basis:
        if not isinstance(b, Mapping):
            invalidation_reasons.append("basis_corrupt")
            continue
        kind = str(b.get("kind") or "")
        ref_id = str(b.get("ref_id") or "")
        expected_digest = str(b.get("source_digest") or "")
        if kind != "shared_material" or not ref_id:
            invalidation_reasons.append("unsupported_basis_source")
            projected_basis.append(
                {
                    "kind": kind or "unknown",
                    "ref_id": ref_id,
                    "valid": False,
                    "state": "unsupported_basis_source",
                    "title_cn": None,
                    "source_status": None,
                    "can_withdraw": False,
                }
            )
            continue
        live_row = materials_by_id.get(ref_id)
        ok, reason_tag, meta = _evaluate_shared_material_row(
            live_row,
            source_state=source_state,
            expected_digest=expected_digest or None,
        )
        if not ok:
            invalidation_reasons.append(reason_tag)
            projected_basis.append(
                {
                    "kind": "shared_material",
                    "ref_id": ref_id,
                    "valid": False,
                    "state": reason_tag,
                    "title_cn": None,
                    "source_status": None,
                    "can_withdraw": False,
                }
            )
        else:
            projected_basis.append(
                {
                    "kind": "shared_material",
                    "ref_id": ref_id,
                    "valid": True,
                    "state": "verified",
                    "title_cn": meta["title_cn"],
                    "topic_tag": meta["topic_tag"],
                    "source_status": meta["source_status"],
                    "opened_pages": meta["opened_pages"],
                    "used_in_artifact_id": meta["used_in_artifact_id"],
                    "verified_at": b.get("verified_at"),
                    "can_withdraw": True,
                }
            )

    all_basis_valid = bool(projected_basis) and all(item["valid"] for item in projected_basis)
    stored_status = str(raw_claim.get("status") or CLAIM_UNKNOWN).upper()
    if stored_status not in CLAIM_STATUSES:
        stored_status = CLAIM_UNKNOWN

    raw_dispute = raw_claim.get("dispute") if isinstance(raw_claim.get("dispute"), Mapping) else None
    raw_history = raw_claim.get("history") if isinstance(raw_claim.get("history"), list) else []

    if not all_basis_valid:
        effective_status = CLAIM_UNKNOWN
        stale_text_withheld = True
        inv_reason = invalidation_reasons[0] if invalidation_reasons else "basis_missing"
        # Strictly mask all source-dependent text across stance, reason, prior, dispute, and history!
        safe_dispute = (
            {
                "disputed": True,
                "note": None,
                "note_withheld": True,
                "disputed_at": raw_dispute.get("disputed_at"),
                "at_revision": raw_dispute.get("at_revision"),
            }
            if raw_dispute is not None
            else None
        )
        safe_history = [
            {
                "revision": h.get("revision"),
                "status": h.get("status"),
                "changed_by": h.get("changed_by"),
                "at": h.get("at"),
                "text_withheld": True,
            }
            for h in raw_history
            if isinstance(h, Mapping)
        ]
        return {
            "domain": domain,
            "domain_label_cn": TRUST_DOMAIN_LABELS_CN.get(domain, domain),
            "source_mode": "verified_evidence",
            "status": effective_status,
            "revision": int(raw_claim.get("revision") or 0),
            "shared_with_partner": bool(raw_claim.get("shared_with_partner", True)),
            "character_perspective_only": True,
            "does_not_prove_comprehension": True,
            "basis_verified": False,
            "has_verifiable_basis": False,
            "stale_text_withheld": True,
            "invalidation_reason": inv_reason,
            "trust_stance": None,
            "scope": None,
            "reason": None,
            "prior_stance": None,
            "prior_reason": None,
            "prior_revision": raw_claim.get("prior_revision"),
            "resolution_note": None,
            "dispute": safe_dispute,
            "basis": projected_basis,
            "history": safe_history if has_subject_capability else safe_history[-4:],
            "updated_at": raw_claim.get("updated_at"),
        }

    effective_status = CLAIM_CONTESTED if stored_status == CLAIM_CONTESTED else CLAIM_SUPPORTED
    safe_history = []
    for h in raw_history:
        if not isinstance(h, Mapping):
            continue
        # Only expose history entries whose recorded digest still matches live sources or partner disputes.
        h_digests = h.get("basis_digests")
        h_refs = h.get("basis_refs")
        if h.get("changed_by") == "subject" and isinstance(h_digests, list) and isinstance(h_refs, list):
            entry_valid = True
            for ref_str, dig in zip(h_refs, h_digests):
                rid = str(ref_str).split(":", 1)[-1]
                ok_h, _, _ = _evaluate_shared_material_row(
                    materials_by_id.get(rid),
                    source_state=source_state,
                    expected_digest=str(dig or ""),
                )
                if not ok_h:
                    entry_valid = False
                    break
            if not entry_valid:
                safe_history.append(
                    {
                        "revision": h.get("revision"),
                        "status": h.get("status"),
                        "changed_by": h.get("changed_by"),
                        "at": h.get("at"),
                        "text_withheld": True,
                    }
                )
                continue
        safe_history.append(copy.deepcopy(dict(h)))

    return {
        "domain": domain,
        "domain_label_cn": TRUST_DOMAIN_LABELS_CN.get(domain, domain),
        "source_mode": "verified_evidence",
        "status": effective_status,
        "revision": int(raw_claim.get("revision") or 0),
        "shared_with_partner": bool(raw_claim.get("shared_with_partner", True)),
        "character_perspective_only": True,
        "does_not_prove_comprehension": True,
        "basis_verified": True,
        "has_verifiable_basis": True,
        "stale_text_withheld": False,
        "invalidation_reason": None,
        "trust_stance": raw_claim.get("trust_stance"),
        "scope": raw_claim.get("scope"),
        "reason": raw_claim.get("reason"),
        "prior_stance": raw_claim.get("prior_stance"),
        "prior_reason": raw_claim.get("prior_reason"),
        "prior_revision": raw_claim.get("prior_revision"),
        "resolution_note": raw_claim.get("resolution_note"),
        "dispute": copy.deepcopy(dict(raw_dispute)) if raw_dispute is not None else None,
        "basis": projected_basis,
        "history": safe_history if has_subject_capability else safe_history[-4:],
        "updated_at": raw_claim.get("updated_at"),
    }


def project_partner_trust_claims_live(
    day_root: Path | str,
    raw_partner_anchors: Mapping[str, Any],
    *,
    has_subject_capability: bool,
) -> tuple[dict[str, dict[str, Any]], dict[str, Any], dict[str, Any]]:
    """Re-verify structured ``trust_claims`` and project legacy ``trust_by_domain`` honestly.

    Returns ``(projected_claims_by_domain, projected_trust_by_domain, meta)``.
    """

    materials_by_id, source_state = read_shared_materials_readonly(day_root)
    raw_claims = (
        raw_partner_anchors.get("trust_claims")
        if isinstance(raw_partner_anchors.get("trust_claims"), Mapping)
        else {}
    )
    raw_tbd = (
        dict(raw_partner_anchors.get("trust_by_domain") or {})
        if isinstance(raw_partner_anchors.get("trust_by_domain"), Mapping)
        else {}
    )

    projected_claims: dict[str, dict[str, Any]] = {}
    projected_tbd: dict[str, Any] = {}

    for domain in TRUST_DOMAINS:
        raw_c = raw_claims.get(domain)
        if isinstance(raw_c, Mapping) and raw_c.get("source_mode") != "legacy_unverified_string":
            shared_flag = bool(raw_c.get("shared_with_partner", True))
            if not has_subject_capability and not shared_flag:
                continue
            proj = _project_single_structured_claim(
                domain,
                raw_c,
                materials_by_id=materials_by_id,
                source_state=source_state,
                has_subject_capability=has_subject_capability,
            )
            projected_claims[domain] = proj
            if proj["stale_text_withheld"]:
                # Never leave expired stance inside trust_by_domain when source invalidated.
                projected_tbd[domain] = "unknown_basis_invalidated"
            elif proj["status"] == CLAIM_CONTESTED:
                projected_tbd[domain] = proj["trust_stance"]
            elif proj["trust_stance"]:
                projected_tbd[domain] = proj["trust_stance"]
        elif domain in raw_tbd and isinstance(raw_tbd[domain], str) and raw_tbd[domain].strip():
            legacy_val = raw_tbd[domain].strip()
            projected_tbd[domain] = legacy_val
            projected_claims[domain] = {
                "domain": domain,
                "domain_label_cn": TRUST_DOMAIN_LABELS_CN.get(domain, domain),
                "source_mode": "legacy_unverified_string",
                "status": CLAIM_UNKNOWN,
                "revision": 0,
                "shared_with_partner": True,
                "character_perspective_only": True,
                "does_not_prove_comprehension": True,
                "basis_verified": False,
                "has_verifiable_basis": False,
                "stale_text_withheld": False,
                "invalidation_reason": "legacy_string_without_verifiable_basis",
                "legacy_stance": legacy_val,
                "trust_stance": None,
                "scope": None,
                "reason": None,
                "prior_stance": None,
                "prior_reason": None,
                "prior_revision": None,
                "resolution_note": None,
                "dispute": None,
                "basis": [],
                "history": [],
                "updated_at": None,
            }

    # Include any extra custom legacy keys in trust_by_domain unchanged (never marked SUPPORTED).
    for k, v in raw_tbd.items():
        if k not in projected_tbd and k not in raw_claims:
            projected_tbd[k] = copy.deepcopy(v)

    meta = {
        "source_state": source_state,
        "supported_basis_kinds": list(SUPPORTED_BASIS_KINDS),
        "unsupported_basis_kinds": list(EXPLICIT_UNSUPPORTED_BASIS_KINDS),
        "supported_domains": [
            {"domain": d, "label_cn": TRUST_DOMAIN_LABELS_CN.get(d, d)}
            for d in TRUST_DOMAINS
        ],
        "numeric_score_forbidden": True,
        "character_perspective_only": True,
    }
    return projected_claims, projected_tbd, meta


__all__ = [
    "BASIS_SUPPORTED_MATERIAL_STATUSES",
    "CLAIM_CONTESTED",
    "CLAIM_STATUSES",
    "CLAIM_SUPPORTED",
    "CLAIM_UNKNOWN",
    "EXPLICIT_UNSUPPORTED_BASIS_KINDS",
    "MAX_BASIS_PER_CLAIM",
    "MAX_CLAIM_HISTORY",
    "RelationshipEvidenceError",
    "SUPPORTED_BASIS_KINDS",
    "TRUST_DOMAINS",
    "TRUST_DOMAIN_LABELS_CN",
    "apply_dispute_relationship_basis",
    "apply_revise_relationship_claim",
    "compute_shared_material_digest",
    "project_partner_trust_claims_live",
    "read_shared_materials_readonly",
]
