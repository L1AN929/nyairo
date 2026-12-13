#!/usr/bin/env python3
"""Bounded co-listening agreement and real playback segment helper for ``stance_containment_view``.

Truth & boundary contract (Ch. 13 §3/4/7):
- Records only factual local playback intervals observed while an explicit
  subject-accepted co-listening agreement bound to ``(audio_note_id,
  note_identity, media_sha256)`` is active.
- Never extrapolates across paused, seeked, hidden, exited, declined, or
  withdrawn intervals.
- Never claims audio understanding, melody perception, preference formation,
  relationship debt, or automatic chat reply (``llm_calls == 0``).
- Never forces a pause on ``primary_activity`` (e.g. own writing work).
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import re
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Callable, Mapping, Optional

COLISTENING_STATUSES: tuple[str, ...] = (
    "NONE",
    "PENDING",
    "ACTIVE",
    "DECLINED",
    "WITHDRAWN",
    "ENDED",
)

MAX_COLISTENING_SEGMENTS = 24
MAX_SEGMENT_STEP_SECONDS = 12.0
MIN_SEGMENT_SPAN_SECONDS = 0.05
MAX_PUBLIC_NOTE = 160
MAX_TITLE = 80
MAX_RUN_ID = 120

SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")
LOCAL_ID_RE = re.compile(r"^[A-Za-z0-9._:\-]{1,120}$")

COLISTENING_ACTIONS: frozenset[str] = frozenset({
    "propose_colistening",
    "respond_colistening",
    "withdraw_colistening",
    "end_colistening",
    "invalidate_colistening_source",
    "record_colistening_segment",
})

COLISTENING_SUBJECT_ACTIONS: frozenset[str] = frozenset({
    "respond_colistening",
})

COLISTENING_SYNC_ACTIONS: frozenset[str] = frozenset({
    "propose_colistening",
    "respond_colistening",
    "withdraw_colistening",
    "end_colistening",
    "invalidate_colistening_source",
})

COLISTENING_ACTION_ALLOWED_FIELDS: dict[str, frozenset[str]] = {
    "propose_colistening": frozenset({
        "action",
        "actor",
        "audio_note_id",
        "note_identity",
        "media_sha256",
        "title_cn",
        "duration_seconds",
        "target_mode",
        "declared_minutes",
        "note",
        "use_existing_copresence",
        "expected_revision",
        "operation_key",
    }),
    "respond_colistening": frozenset({
        "action",
        "actor",
        "decision",
        "invitation_id",
        "note",
        "expected_revision",
        "operation_key",
    }),
    "withdraw_colistening": frozenset({
        "action",
        "actor",
        "invitation_id",
        "note",
        "expected_revision",
        "operation_key",
    }),
    "end_colistening": frozenset({
        "action",
        "actor",
        "agreement_id",
        "invitation_id",
        "note",
        "also_exit_copresence",
        "expected_revision",
        "operation_key",
    }),
    "invalidate_colistening_source": frozenset({
        "action",
        "actor",
        "audio_note_id",
        "note_identity",
        "media_sha256",
        "reason",
        "expected_revision",
        "operation_key",
    }),
    "record_colistening_segment": frozenset({
        "action",
        "actor",
        "agreement_id",
        "audio_note_id",
        "note_identity",
        "media_sha256",
        "run_id",
        "generation",
        "sequence",
        "start_seconds",
        "end_seconds",
        "wall_elapsed_ms",
        "expected_revision",
        "operation_key",
    }),
}


def default_colistening_state() -> dict[str, Any]:
    return {
        "status": "NONE",
        "awaiting_actor": None,
        "invitation_id": None,
        "agreement_id": None,
        "session_id": None,
        "target_mode": "quiet_parallel",
        "declared_minutes": None,
        "audio_note_id": None,
        "note_identity": None,
        "media_sha256": None,
        "title_cn": None,
        "duration_seconds": None,
        "proposer": None,
        "decided_by": None,
        "ended_by": None,
        "end_reason": None,
        "note": None,
        "proposed_at": None,
        "accepted_at": None,
        "declined_at": None,
        "ended_at": None,
        "last_generation": 0,
        "last_sequence": 0,
        "active_run_id": None,
        "active_run_segment_id": None,
    }


def _opt_str(value: Any, *, max_len: int, reason_code: str) -> Optional[str]:
    if value is None:
        return None
    if not isinstance(value, str) or "\x00" in value or "\r" in value or "\n" in value:
        raise ValueError(reason_code)
    cleaned = " ".join(value.split())
    if not cleaned or len(cleaned) > max_len:
        raise ValueError(reason_code)
    return cleaned


def _opt_id(value: Any, *, reason_code: str) -> Optional[str]:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(reason_code)
    cleaned = value.strip()
    if not LOCAL_ID_RE.match(cleaned):
        raise ValueError(reason_code)
    return cleaned


def _opt_sha256(value: Any, *, reason_code: str) -> Optional[str]:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(reason_code)
    cleaned = value.strip().lower()
    if not SHA256_HEX_RE.match(cleaned):
        raise ValueError(reason_code)
    return cleaned


def _opt_iso(value: Any) -> Optional[str]:
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        return None
    return value.strip()[:48]


def _require_nonneg_int(value: Any, *, reason_code: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(reason_code)
    return int(value)


def _require_number_range(
    value: Any, *, minimum: float, maximum: float, reason_code: str
) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(reason_code)
    val = float(value)
    if not math.isfinite(val) or val < minimum or val > maximum:
        raise ValueError(reason_code)
    return round(val, 2)


def validate_colistening_state(
    cp_raw: Mapping[str, Any],
    segments_raw: Any,
    *,
    active_modes: tuple[str, ...],
    max_minutes: int,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Validate stored ``colistening`` and ``colistening_segments`` (backwards-compatible)."""
    cl_raw = cp_raw.get("colistening")
    if cl_raw is None:
        validated_cl = default_colistening_state()
    else:
        if not isinstance(cl_raw, Mapping):
            raise ValueError("invalid colistening state")
        status = cl_raw.get("status", "NONE")
        if status not in COLISTENING_STATUSES:
            raise ValueError("invalid colistening status")
        target_mode = cl_raw.get("target_mode", "quiet_parallel")
        if target_mode not in active_modes:
            raise ValueError("invalid colistening target_mode")
        decl_raw = cl_raw.get("declared_minutes")
        decl_min: Optional[int] = None
        if decl_raw is not None:
            if isinstance(decl_raw, bool) or not isinstance(decl_raw, int) or decl_raw < 1 or decl_raw > max_minutes:
                raise ValueError("invalid colistening declared_minutes")
            decl_min = int(decl_raw)
        dur_raw = cl_raw.get("duration_seconds")
        dur_val: Optional[float] = None
        if dur_raw is not None:
            dur_val = _require_number_range(dur_raw, minimum=0.5, maximum=600.0, reason_code="invalid colistening duration")
        awaiting = cl_raw.get("awaiting_actor")
        if awaiting not in (None, "subject", "partner"):
            raise ValueError("invalid colistening awaiting_actor")
        validated_cl = {
            "status": status,
            "awaiting_actor": awaiting,
            "invitation_id": _opt_id(cl_raw.get("invitation_id"), reason_code="invalid invitation_id"),
            "agreement_id": _opt_id(cl_raw.get("agreement_id"), reason_code="invalid agreement_id"),
            "session_id": _opt_id(cl_raw.get("session_id"), reason_code="invalid session_id"),
            "target_mode": target_mode,
            "declared_minutes": decl_min,
            "audio_note_id": _opt_id(cl_raw.get("audio_note_id"), reason_code="invalid audio_note_id"),
            "note_identity": _opt_sha256(cl_raw.get("note_identity"), reason_code="invalid note_identity"),
            "media_sha256": _opt_sha256(cl_raw.get("media_sha256"), reason_code="invalid media_sha256"),
            "title_cn": _opt_str(cl_raw.get("title_cn"), max_len=MAX_TITLE, reason_code="invalid title_cn"),
            "duration_seconds": dur_val,
            "proposer": _opt_str(cl_raw.get("proposer"), max_len=24, reason_code="invalid proposer"),
            "decided_by": _opt_str(cl_raw.get("decided_by"), max_len=24, reason_code="invalid decided_by"),
            "ended_by": _opt_str(cl_raw.get("ended_by"), max_len=24, reason_code="invalid ended_by"),
            "end_reason": _opt_str(cl_raw.get("end_reason"), max_len=MAX_PUBLIC_NOTE, reason_code="invalid end_reason"),
            "note": _opt_str(cl_raw.get("note"), max_len=MAX_PUBLIC_NOTE, reason_code="invalid note"),
            "proposed_at": _opt_iso(cl_raw.get("proposed_at")),
            "accepted_at": _opt_iso(cl_raw.get("accepted_at")),
            "declined_at": _opt_iso(cl_raw.get("declined_at")),
            "ended_at": _opt_iso(cl_raw.get("ended_at")),
            "last_generation": _require_nonneg_int(cl_raw.get("last_generation", 0), reason_code="invalid last_generation"),
            "last_sequence": _require_nonneg_int(cl_raw.get("last_sequence", 0), reason_code="invalid last_sequence"),
            "active_run_id": _opt_id(cl_raw.get("active_run_id"), reason_code="invalid active_run_id"),
            "active_run_segment_id": _opt_id(cl_raw.get("active_run_segment_id"), reason_code="invalid active_run_segment_id"),
        }

    if segments_raw is None:
        return validated_cl, []
    if not isinstance(segments_raw, list) or len(segments_raw) > MAX_COLISTENING_SEGMENTS:
        raise ValueError("invalid colistening_segments")

    validated_segs: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for row in segments_raw:
        if not isinstance(row, Mapping):
            raise ValueError("invalid colistening segment row")
        seg_id = _opt_id(row.get("segment_id"), reason_code="invalid segment_id")
        if not seg_id or seg_id in seen_ids:
            raise ValueError("duplicate or missing segment_id")
        seen_ids.add(seg_id)
        start_s = _require_number_range(row.get("start_seconds"), minimum=0.0, maximum=600.0, reason_code="invalid start_seconds")
        end_s = _require_number_range(row.get("end_seconds"), minimum=0.0, maximum=600.25, reason_code="invalid end_seconds")
        if end_s <= start_s:
            raise ValueError("invalid segment bounds")
        played_s = _require_number_range(row.get("played_seconds"), minimum=0.01, maximum=600.25, reason_code="invalid played_seconds")
        validated_segs.append({
            "segment_id": seg_id,
            "run_id": _opt_id(row.get("run_id"), reason_code="invalid run_id") or seg_id,
            "agreement_id": _opt_id(row.get("agreement_id"), reason_code="invalid agreement_id") or "",
            "session_id": _opt_id(row.get("session_id"), reason_code="invalid session_id") or "",
            "audio_note_id": _opt_id(row.get("audio_note_id"), reason_code="invalid audio_note_id") or "",
            "note_identity": _opt_sha256(row.get("note_identity"), reason_code="invalid note_identity") or "",
            "media_sha256": _opt_sha256(row.get("media_sha256"), reason_code="invalid media_sha256") or "",
            "title_cn": _opt_str(row.get("title_cn"), max_len=MAX_TITLE, reason_code="invalid title_cn") or "声音便笺",
            "start_seconds": start_s,
            "end_seconds": end_s,
            "played_seconds": played_s,
            "copresence_mode": _opt_str(row.get("copresence_mode"), max_len=48, reason_code="invalid copresence_mode") or "quiet_parallel",
            "primary_activity_id": _opt_id(row.get("primary_activity_id"), reason_code="invalid primary_activity_id"),
            "primary_activity_label": _opt_str(row.get("primary_activity_label"), max_len=MAX_TITLE, reason_code="invalid primary_activity_label"),
            "primary_activity_status": _opt_str(row.get("primary_activity_status"), max_len=24, reason_code="invalid primary_activity_status"),
            "recorded_at": _opt_iso(row.get("recorded_at")),
            "updated_at": _opt_iso(row.get("updated_at")),
            "generation": _require_nonneg_int(row.get("generation", 0), reason_code="invalid generation"),
            "sequence": _require_nonneg_int(row.get("sequence", 0), reason_code="invalid sequence"),
            "evidence_basis": "local_playback_with_active_copresence",
            "audio_understanding_claimed": False,
            "auto_reply_triggered": False,
        })
    return validated_cl, validated_segs


def read_crossmodal_audio_notes_readonly(
    root: Optional[Path | str],
) -> tuple[dict[str, dict[str, Any]], str]:
    """Read ``phone/v02_crossmodal.json`` audio notes keyed by ``audio_note_id`` (zero writes).

    Returns ``(notes_by_id, status)`` where ``status`` is ``"ok"``, ``"absent"``, or ``"corrupt"``.
    """
    if not root:
        return {}, "absent"
    cm_path = Path(root) / "phone" / "v02_crossmodal.json"
    try:
        if cm_path.is_symlink():
            return {}, "corrupt"
        if not cm_path.exists():
            return {}, "absent"
        if not cm_path.is_file():
            return {}, "corrupt"
        raw = json.loads(cm_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}, "corrupt"
    if not isinstance(raw, Mapping):
        return {}, "corrupt"
    out: dict[str, dict[str, Any]] = {}
    for item in (raw.get("audio_notes") or [])[:32]:
        if not isinstance(item, Mapping):
            continue
        nid = str(item.get("audio_note_id") or "").strip()
        digest = str(item.get("sha256_hex") or "").strip()
        created = str(item.get("created_at") or "").strip()
        if not nid or not digest or not created or nid in out:
            continue
        expected_identity = hashlib.sha256(f"{nid}\x00{digest}\x00{created}".encode("utf-8")).hexdigest()
        entry = dict(item)
        entry["expected_note_identity"] = expected_identity
        out[nid] = entry
    return out, "ok"


def on_copresence_closed(
    dt_dom: dict[str, Any],
    *,
    actor: str,
    now_iso: str,
    reason: str,
) -> None:
    """Close any pending or active co-listening state when desk copresence turns off."""
    cp = dt_dom.get("copresence")
    if not isinstance(cp, dict):
        return
    cl = cp.get("colistening")
    if not isinstance(cl, dict):
        return
    status = str(cl.get("status") or "NONE")
    if status == "PENDING":
        cl["status"] = "WITHDRAWN"
        cl["awaiting_actor"] = None
        cl["ended_by"] = actor
        cl["ended_at"] = now_iso
        cl["end_reason"] = reason
        cl["agreement_id"] = None
        cl["active_run_id"] = None
        cl["active_run_segment_id"] = None
    elif status == "ACTIVE":
        cl["status"] = "ENDED"
        cl["awaiting_actor"] = None
        cl["ended_by"] = actor
        cl["ended_at"] = now_iso
        cl["end_reason"] = reason
        cl["active_run_id"] = None
        cl["active_run_segment_id"] = None


def project_colistening_block(
    root: Optional[Path | str],
    *,
    copresence_raw: Mapping[str, Any],
    segments_raw: list[dict[str, Any]],
    effective_cp_mode: str,
    subject_view: bool,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Build zero-write projection of current co-listening agreement and bounded segments."""
    notes_by_id, cm_status = read_crossmodal_audio_notes_readonly(root)
    cl_raw = copresence_raw.get("colistening")
    cl = copy.deepcopy(dict(cl_raw)) if isinstance(cl_raw, Mapping) else default_colistening_state()

    status = str(cl.get("status") or "NONE")
    nid = str(cl.get("audio_note_id") or "")
    note_meta = notes_by_id.get(nid) if (nid and cm_status == "ok") else None
    note_unshared = bool(note_meta is not None and not subject_view and note_meta.get("shared") is not True)
    note_visible = bool(cm_status == "ok" and note_meta is not None and (subject_view or note_meta.get("shared") is True))
    identity_matches = bool(
        note_visible
        and note_meta is not None
        and cl.get("note_identity")
        and note_meta.get("expected_note_identity") == cl.get("note_identity")
    )

    source_status = "ok"
    if cm_status == "corrupt":
        source_status = "crossmodal_unreadable"
    elif status in ("PENDING", "ACTIVE"):
        if note_unshared:
            source_status = "note_unshared"
        elif not note_visible:
            source_status = "note_unavailable"
        elif not identity_matches:
            source_status = "note_identity_mismatch"
        elif status == "ACTIVE" and effective_cp_mode == "off":
            source_status = "copresence_expired"

    effective_active = bool(cm_status == "ok" and status == "ACTIVE" and source_status == "ok" and effective_cp_mode != "off")
    if status in ("PENDING", "ACTIVE") and not note_visible and not subject_view:
        # Unshared or unreadable note must not leak title to partner view.
        cl["title_cn"] = None

    cl.update({
        "effective_active": effective_active,
        "agreement_valid": effective_active,
        "source_available": bool(cm_status == "ok" and note_visible and identity_matches) if nid else False,
        "source_status": source_status,
        "crossmodal_status": cm_status,
        "evidence_basis": "local_playback_with_active_copresence",
        "audio_understanding_claimed": False,
        "auto_reply_triggered": False,
        "hijacks_primary_activity": False,
        "zero_exit_debt": True,
    })

    projected_segments: list[dict[str, Any]] = []
    if cm_status == "corrupt" and not subject_view:
        return cl, projected_segments
    for seg in (segments_raw or [])[:MAX_COLISTENING_SEGMENTS]:
        if not isinstance(seg, Mapping):
            continue
        seg_nid = str(seg.get("audio_note_id") or "")
        seg_meta = notes_by_id.get(seg_nid) if (seg_nid and cm_status == "ok") else None
        seg_visible = bool(cm_status == "ok" and seg_meta is not None and (subject_view or seg_meta.get("shared") is True))
        if seg_meta is not None and not subject_view and seg_meta.get("shared") is not True:
            # Withhold segments whose backing audio note was explicitly marked unshared.
            continue
        seg_id_match = bool(
            seg_visible
            and seg_meta is not None
            and seg.get("note_identity")
            and seg_meta.get("expected_note_identity") == seg.get("note_identity")
        )
        row = copy.deepcopy(dict(seg))
        row.update({
            "note_present": seg_visible,
            "note_identity_matches": seg_id_match,
            "source_available": bool(cm_status == "ok" and seg_visible and seg_id_match),
            "source_status": "crossmodal_unreadable" if cm_status == "corrupt" else ("ok" if (seg_visible and seg_id_match) else "note_unavailable"),
            "evidence_basis": "local_playback_with_active_copresence",
            "audio_understanding_claimed": False,
            "auto_reply_triggered": False,
            "hijacks_primary_activity": False,
        })
        projected_segments.append(row)

    return cl, projected_segments


def handle_colistening_action(
    *,
    action: str,
    payload: Mapping[str, Any],
    root: Path,
    state: dict[str, Any],
    now_dt: datetime,
    now_iso: str,
    subject_view: bool,
    resolve_actor: Callable[..., str],
    active_modes: tuple[str, ...],
    default_minutes: int,
    max_minutes: int,
    stable_id_fn: Callable[..., str],
    cps_session_id_fn: Callable[..., str],
    validation_err: type[Exception],
    permission_err: type[Exception],
    not_found_err: type[Exception],
    conflict_err: type[Exception],
) -> tuple[dict[str, Any], Optional[dict[str, Any]]]:
    """Execute one co-listening action inside ``stance_containment_view``'s state lock.

    Returns ``(extra_commit_fields, immediate_ignored_payload)``. When the
    second tuple element is not None, caller must return it without writing
    disk state (e.g. out-of-order generation/sequence).
    """
    dt_dom = state["desk_table_domain"]
    cp = dt_dom["copresence"]
    pa = dt_dom["primary_activity"]
    cl = cp.setdefault("colistening", default_colistening_state())
    segments: list[dict[str, Any]] = dt_dom.setdefault("colistening_segments", [])
    notes_by_id, cm_status = read_crossmodal_audio_notes_readonly(root)
    rev = int(state.get("revision") or 0)

    def _effective_cp_mode() -> str:
        mode = str(cp.get("mode") or "off")
        if mode == "off":
            return "off"
        exp = cp.get("expected_end_at")
        if isinstance(exp, str) and exp.strip():
            txt = exp.strip()
            if txt.endswith("Z"):
                txt = txt[:-1] + "+00:00"
            try:
                exp_dt = datetime.fromisoformat(txt)
                if exp_dt.tzinfo is None:
                    exp_dt = exp_dt.replace(tzinfo=now_dt.tzinfo)
                if exp_dt <= now_dt:
                    return "off"
            except ValueError:
                pass
        return mode

    def _require_id_field(key: str, reason_code: str) -> str:
        val = payload.get(key)
        if not isinstance(val, str) or not LOCAL_ID_RE.match(val.strip()):
            raise validation_err(reason_code)
        return val.strip()

    def _require_sha_field(key: str, reason_code: str) -> str:
        val = payload.get(key)
        if not isinstance(val, str) or not SHA256_HEX_RE.match(val.strip().lower()):
            raise validation_err(reason_code)
        return val.strip().lower()

    def _opt_public_note() -> Optional[str]:
        if "note" not in payload:
            return None
        raw = payload.get("note")
        if not isinstance(raw, str) or "\x00" in raw or "\r" in raw or "\n" in raw:
            raise validation_err("NOTE_INVALID")
        cleaned = " ".join(raw.split())
        if not cleaned or len(cleaned) > MAX_PUBLIC_NOTE:
            raise validation_err("NOTE_INVALID")
        return cleaned

    if action == "propose_colistening":
        actor = resolve_actor(payload, key="actor", subject_view=subject_view)
        if actor != "partner":
            raise permission_err("PARTNER_PROPOSAL_ONLY")
        audio_note_id = _require_id_field("audio_note_id", "AUDIO_NOTE_ID_INVALID")
        note_identity = _require_sha_field("note_identity", "NOTE_IDENTITY_INVALID")
        media_sha256 = _require_sha_field("media_sha256", "MEDIA_SHA256_INVALID")

        raw_dur = payload.get("duration_seconds")
        try:
            duration_seconds = _require_number_range(
                raw_dur, minimum=0.5, maximum=600.0, reason_code="DURATION_INVALID"
            )
        except ValueError as exc:
            raise validation_err(str(exc)) from exc

        if cm_status == "corrupt":
            raise conflict_err("CROSSMODAL_STATE_UNREADABLE")
        note_meta = notes_by_id.get(audio_note_id)
        if note_meta is None:
            raise not_found_err("AUDIO_NOTE_NOT_FOUND")
        if note_meta.get("shared") is not True:
            raise permission_err("AUDIO_NOTE_NOT_SHARED")
        if note_meta.get("expected_note_identity") != note_identity:
            raise conflict_err("COLISTENING_NOTE_IDENTITY_MISMATCH")

        use_existing = payload.get("use_existing_copresence", False)
        if not isinstance(use_existing, bool):
            raise validation_err("USE_EXISTING_COPRESENCE_INVALID")

        eff_mode = _effective_cp_mode()
        if use_existing:
            if eff_mode == "off":
                raise conflict_err("COPRESENCE_NOT_ACTIVE")
            target_mode = eff_mode
        else:
            raw_mode = payload.get("target_mode", "quiet_parallel")
            if not isinstance(raw_mode, str) or raw_mode not in active_modes:
                raise validation_err("COPRESENCE_MODE_INVALID")
            target_mode = raw_mode

        if "declared_minutes" in payload:
            dm = payload.get("declared_minutes")
            if isinstance(dm, bool) or not isinstance(dm, int) or dm < 1 or dm > max_minutes:
                raise validation_err("DECLARED_MINUTES_INVALID")
            decl_min = int(dm)
        else:
            decl_min = int(cp.get("declared_minutes") or default_minutes)

        title_src = str(note_meta.get("title_cn") or "").strip()
        if not title_src and "title_cn" in payload:
            raw_t = payload.get("title_cn")
            if isinstance(raw_t, str):
                title_src = " ".join(raw_t.split())[:MAX_TITLE]
        title_cn = title_src[:MAX_TITLE] or "声音便笺"
        note_text = _opt_public_note()

        inv_id = stable_id_fn("colinv", audio_note_id, note_identity, media_sha256, now_iso, rev + 1)
        cl.clear()
        cl.update({
            "status": "PENDING",
            "awaiting_actor": "subject",
            "invitation_id": inv_id,
            "agreement_id": None,
            "session_id": cp.get("session_id") if use_existing and eff_mode != "off" else None,
            "target_mode": target_mode,
            "declared_minutes": decl_min,
            "audio_note_id": audio_note_id,
            "note_identity": note_identity,
            "media_sha256": media_sha256,
            "title_cn": title_cn,
            "duration_seconds": duration_seconds,
            "proposer": actor,
            "decided_by": None,
            "ended_by": None,
            "end_reason": None,
            "note": note_text,
            "proposed_at": now_iso,
            "accepted_at": None,
            "declined_at": None,
            "ended_at": None,
            "last_generation": 0,
            "last_sequence": 0,
            "active_run_id": None,
            "active_run_segment_id": None,
        })
        return {
            "invitation_id": inv_id,
            "colistening_status": "PENDING",
            "audio_note_id": audio_note_id,
            "media_sha256": media_sha256,
            "hijacks_primary_activity": False,
        }, None

    if action == "respond_colistening":
        if not subject_view:
            raise permission_err("SUBJECT_CAPABILITY_REQUIRED")
        actor = resolve_actor(payload, key="actor", subject_view=subject_view)
        decision = payload.get("decision")
        if decision not in ("accept", "decline"):
            raise validation_err("COLISTENING_DECISION_INVALID")
        note_text = _opt_public_note()

        status = str(cl.get("status") or "NONE")
        if status == "WITHDRAWN":
            raise conflict_err("COLISTENING_INVITATION_WITHDRAWN")
        if status != "PENDING" or not cl.get("invitation_id"):
            raise not_found_err("COLISTENING_INVITATION_NOT_FOUND")
        if cl.get("proposer") == actor:
            raise conflict_err("SELF_COUNTERSIGN_FORBIDDEN")
        if actor != "subject":
            raise permission_err("SUBJECT_CAPABILITY_REQUIRED")
        if "invitation_id" not in payload:
            raise validation_err("INVITATION_ID_REQUIRED")
        req_inv = _require_id_field("invitation_id", "INVITATION_ID_INVALID")
        if req_inv != cl.get("invitation_id"):
            raise conflict_err("COLISTENING_INVITATION_STALE")

        if decision == "decline":
            cl["status"] = "DECLINED"
            cl["awaiting_actor"] = None
            cl["decided_by"] = actor
            cl["declined_at"] = now_iso
            cl["ended_at"] = now_iso
            cl["end_reason"] = note_text or "declined_by_subject"
            cl["agreement_id"] = None
            cl["active_run_id"] = None
            cl["active_run_segment_id"] = None
            return {
                "decision": "decline",
                "colistening_status": "DECLINED",
                "zero_exit_debt": True,
                "hijacks_primary_activity": False,
            }, None

        # Accept: verify source still exists and is shared, and honor ATOMIC only for break_chat
        if cm_status == "corrupt":
            raise conflict_err("CROSSMODAL_STATE_UNREADABLE")
        nid = str(cl.get("audio_note_id") or "")
        note_meta = notes_by_id.get(nid)
        if note_meta is None or note_meta.get("shared") is not True or note_meta.get("expected_note_identity") != cl.get("note_identity"):
            raise conflict_err("COLISTENING_SOURCE_INVALIDATED")

        target_mode = str(cl.get("target_mode") or "quiet_parallel")
        if target_mode == "break_chat" and pa["status"] == "ACTIVE" and pa["interruptibility"] == "ATOMIC":
            raise conflict_err("PRIMARY_ACTIVITY_ATOMIC_BOUNDARY")

        eff_mode = _effective_cp_mode()
        decl_min = int(cl.get("declared_minutes") or default_minutes)
        if eff_mode == "off":
            sess_id = cps_session_id_fn(cl["invitation_id"], now_iso, rev + 1)
            end_iso = (now_dt + timedelta(minutes=decl_min)).isoformat(timespec="seconds")
            cp["session_id"] = sess_id
            cp["mode"] = target_mode
            cp["attached_to_activity_id"] = pa["activity_id"]
            cp["started_at"] = now_iso
            cp["expected_end_at"] = end_iso
            cp["declared_minutes"] = decl_min
            cp["initiated_by"] = cl.get("proposer")
            cp["last_changed_by"] = actor
            cp["note"] = cl.get("note")
            cp["pending_proposal"] = None
        else:
            sess_id = cp.get("session_id") or cps_session_id_fn(cl["invitation_id"], now_iso, rev + 1)
            cp["session_id"] = sess_id
            cp["attached_to_activity_id"] = pa["activity_id"]
            cp["last_changed_by"] = actor

        agr_id = stable_id_fn("colagr", cl["invitation_id"], cl["media_sha256"], now_iso, rev + 1)
        cl["status"] = "ACTIVE"
        cl["awaiting_actor"] = None
        cl["agreement_id"] = agr_id
        cl["session_id"] = sess_id
        cl["decided_by"] = actor
        cl["accepted_at"] = now_iso
        cl["declined_at"] = None
        cl["ended_at"] = None
        cl["end_reason"] = None
        if note_text:
            cl["note"] = note_text
        cl["last_generation"] = 0
        cl["last_sequence"] = 0
        cl["active_run_id"] = None
        cl["active_run_segment_id"] = None
        return {
            "decision": "accept",
            "colistening_status": "ACTIVE",
            "agreement_id": agr_id,
            "session_id": sess_id,
            "copresence_mode": cp["mode"],
            "hijacks_primary_activity": False,
        }, None

    if action == "withdraw_colistening":
        actor = resolve_actor(payload, key="actor", subject_view=subject_view)
        note_text = _opt_public_note()
        status = str(cl.get("status") or "NONE")
        if status == "ACTIVE":
            raise conflict_err("COLISTENING_ALREADY_ACTIVE")
        if status != "PENDING" or not cl.get("invitation_id"):
            raise conflict_err("COLISTENING_NOT_PENDING")
        if cl.get("proposer") != actor:
            raise permission_err("FORBIDDEN_ACTOR_SIDE")
        if "invitation_id" not in payload:
            raise validation_err("INVITATION_ID_REQUIRED")
        req_inv = _require_id_field("invitation_id", "INVITATION_ID_INVALID")
        if req_inv != cl.get("invitation_id"):
            raise conflict_err("COLISTENING_INVITATION_STALE")

        cl["status"] = "WITHDRAWN"
        cl["awaiting_actor"] = None
        cl["ended_by"] = actor
        cl["ended_at"] = now_iso
        cl["end_reason"] = note_text or f"withdrawn_by_{actor}"
        cl["agreement_id"] = None
        cl["active_run_id"] = None
        cl["active_run_segment_id"] = None
        return {
            "colistening_status": "WITHDRAWN",
            "zero_exit_debt": True,
            "hijacks_primary_activity": False,
        }, None

    if action == "end_colistening":
        actor = resolve_actor(payload, key="actor", subject_view=subject_view)
        note_text = _opt_public_note()
        also_exit = payload.get("also_exit_copresence", False)
        if not isinstance(also_exit, bool):
            raise validation_err("ALSO_EXIT_COPRESENCE_INVALID")
        status = str(cl.get("status") or "NONE")
        if status == "PENDING":
            if cl.get("proposer") != actor:
                raise permission_err("FORBIDDEN_ACTOR_SIDE")
            req_target = payload.get("invitation_id") if "invitation_id" in payload else payload.get("agreement_id")
            if req_target is None:
                raise validation_err("INVITATION_ID_REQUIRED")
            if not isinstance(req_target, str) or not LOCAL_ID_RE.match(req_target.strip()):
                raise validation_err("INVITATION_ID_INVALID")
            if req_target.strip() != cl.get("invitation_id"):
                raise conflict_err("COLISTENING_INVITATION_STALE")
            cl["status"] = "WITHDRAWN"
            cl["awaiting_actor"] = None
            cl["ended_by"] = actor
            cl["ended_at"] = now_iso
            cl["end_reason"] = note_text or f"withdrawn_by_{actor}"
            cl["agreement_id"] = None
        elif status == "ACTIVE":
            if "agreement_id" not in payload:
                raise validation_err("AGREEMENT_ID_REQUIRED")
            req_agr = _require_id_field("agreement_id", "AGREEMENT_ID_INVALID")
            if req_agr != cl.get("agreement_id"):
                raise conflict_err("COLISTENING_AGREEMENT_MISMATCH")
            cl["status"] = "ENDED"
            cl["awaiting_actor"] = None
            cl["ended_by"] = actor
            cl["ended_at"] = now_iso
            cl["end_reason"] = note_text or f"ended_by_{actor}"
        else:
            raise conflict_err("COLISTENING_NOT_ACTIVE")
        cl["active_run_id"] = None
        cl["active_run_segment_id"] = None
        if also_exit:
            cp["mode"] = "off"
            cp["session_id"] = None
            cp["attached_to_activity_id"] = None
            cp["started_at"] = None
            cp["expected_end_at"] = None
            cp["declared_minutes"] = None
            cp["last_changed_by"] = actor
            cp["last_exit_by"] = actor
            cp["last_exit_at"] = now_iso
            cp["pending_proposal"] = None
        return {
            "colistening_status": cl["status"],
            "ended_by": actor,
            "zero_exit_debt": True,
            "hijacks_primary_activity": False,
        }, None

    if action == "invalidate_colistening_source":
        actor = resolve_actor(payload, key="actor", subject_view=subject_view)
        audio_note_id = _require_id_field("audio_note_id", "AUDIO_NOTE_ID_INVALID")
        req_identity = _require_sha_field("note_identity", "NOTE_IDENTITY_INVALID") if "note_identity" in payload else None
        req_media_sha = _require_sha_field("media_sha256", "MEDIA_SHA256_INVALID") if "media_sha256" in payload else None
        req_reason = None
        if "reason" in payload:
            raw_r = payload.get("reason")
            if not isinstance(raw_r, str) or not raw_r.strip() or len(raw_r.strip()) > MAX_PUBLIC_NOTE:
                raise validation_err("REASON_INVALID")
            req_reason = " ".join(raw_r.split())

        changed = False
        if (
            cl.get("audio_note_id") == audio_note_id
            and (req_identity is None or cl.get("note_identity") == req_identity)
            and (req_media_sha is None or cl.get("media_sha256") == req_media_sha)
        ):
            status = str(cl.get("status") or "NONE")
            if status == "PENDING":
                cl["status"] = "WITHDRAWN"
                cl["awaiting_actor"] = None
                cl["ended_by"] = actor
                cl["ended_at"] = now_iso
                cl["end_reason"] = req_reason or "source_changed"
                cl["agreement_id"] = None
                changed = True
            elif status == "ACTIVE":
                cl["status"] = "ENDED"
                cl["awaiting_actor"] = None
                cl["ended_by"] = actor
                cl["ended_at"] = now_iso
                cl["end_reason"] = req_reason or "source_changed"
                changed = True
            cl["active_run_id"] = None
            cl["active_run_segment_id"] = None
        return {
            "source_invalidated": changed,
            "colistening_status": cl.get("status"),
            "hijacks_primary_activity": False,
        }, None

    if action == "record_colistening_segment":
        actor = resolve_actor(payload, key="actor", subject_view=subject_view)
        if actor != "partner":
            raise permission_err("FORBIDDEN_ACTOR_SIDE")
        agr_id = _require_id_field("agreement_id", "AGREEMENT_ID_INVALID")
        audio_note_id = _require_id_field("audio_note_id", "AUDIO_NOTE_ID_INVALID")
        note_identity = _require_sha_field("note_identity", "NOTE_IDENTITY_INVALID")
        media_sha256 = _require_sha_field("media_sha256", "MEDIA_SHA256_INVALID")
        run_id = _require_id_field("run_id", "RUN_ID_INVALID")

        raw_gen = payload.get("generation")
        raw_seq = payload.get("sequence")
        if isinstance(raw_gen, bool) or not isinstance(raw_gen, int) or raw_gen < 1:
            raise validation_err("GENERATION_INVALID")
        if isinstance(raw_seq, bool) or not isinstance(raw_seq, int) or raw_seq < 1:
            raise validation_err("SEQUENCE_INVALID")
        generation = int(raw_gen)
        sequence = int(raw_seq)

        try:
            start_s = _require_number_range(payload.get("start_seconds"), minimum=0.0, maximum=600.0, reason_code="START_SECONDS_INVALID")
            end_s = _require_number_range(payload.get("end_seconds"), minimum=0.0, maximum=600.25, reason_code="END_SECONDS_INVALID")
        except ValueError as exc:
            raise validation_err(str(exc)) from exc

        wall_ms: Optional[int] = None
        if "wall_elapsed_ms" in payload:
            raw_w = payload.get("wall_elapsed_ms")
            if isinstance(raw_w, bool) or not isinstance(raw_w, int) or raw_w < 0 or raw_w > 600_000:
                raise validation_err("WALL_ELAPSED_MS_INVALID")
            wall_ms = int(raw_w)

        status = str(cl.get("status") or "NONE")
        if status != "ACTIVE" or not cl.get("agreement_id"):
            raise conflict_err("COLISTENING_NOT_ACTIVE")
        eff_mode = _effective_cp_mode()
        if eff_mode == "off":
            raise conflict_err("COPRESENCE_EXPIRED")
        if agr_id != cl.get("agreement_id"):
            raise conflict_err("COLISTENING_AGREEMENT_MISMATCH")
        if audio_note_id != cl.get("audio_note_id") or note_identity != cl.get("note_identity") or media_sha256 != cl.get("media_sha256"):
            raise conflict_err("COLISTENING_MEDIA_MISMATCH")

        if cm_status == "corrupt":
            raise conflict_err("CROSSMODAL_STATE_UNREADABLE")
        note_meta = notes_by_id.get(audio_note_id)
        if note_meta is None or note_meta.get("shared") is not True or note_meta.get("expected_note_identity") != note_identity:
            raise conflict_err("COLISTENING_SOURCE_INVALIDATED")

        max_dur = float(cl.get("duration_seconds") or 600.0)
        if end_s <= start_s or end_s > max_dur + 0.25:
            raise validation_err("SEGMENT_BOUNDS_INVALID")
        if round(end_s - start_s, 2) < MIN_SEGMENT_SPAN_SECONDS:
            raise validation_err("SEGMENT_TOO_SHORT")

        last_gen = int(cl.get("last_generation") or 0)
        last_seq = int(cl.get("last_sequence") or 0)
        if generation < last_gen or (generation == last_gen and sequence <= last_seq):
            return {}, {
                "ok": True,
                "status": "ignored",
                "ignored": True,
                "changed": False,
                "reason_code": "STALE_PLAYBACK_ORDER",
                "colistening_status": status,
                "agreement_id": agr_id,
            }

        # Do not reopen or stretch an older closed run_id if a newer run already occurred.
        if run_id != cl.get("active_run_id"):
            for old_seg in segments:
                if isinstance(old_seg, Mapping) and old_seg.get("run_id") == run_id:
                    return {}, {
                        "ok": True,
                        "status": "ignored",
                        "ignored": True,
                        "changed": False,
                        "reason_code": "STALE_RUN_ID",
                        "colistening_status": status,
                        "agreement_id": agr_id,
                    }

        max_wall_step = (wall_ms / 1000.0) * 1.6 + 1.5 if wall_ms is not None else MAX_SEGMENT_STEP_SECONDS

        target_seg: Optional[dict[str, Any]] = None
        if cl.get("active_run_id") == run_id and cl.get("active_run_segment_id"):
            for seg in segments:
                if isinstance(seg, dict) and seg.get("segment_id") == cl.get("active_run_segment_id") and seg.get("run_id") == run_id and seg.get("agreement_id") == agr_id:
                    target_seg = seg
                    break

        if target_seg is not None:
            if abs(start_s - float(target_seg["start_seconds"])) > 0.12:
                raise conflict_err("SEGMENT_START_MISMATCH")
            prev_end = float(target_seg["end_seconds"])
            if end_s < prev_end - 0.01:
                raise conflict_err("SEGMENT_BACKWARD_PROGRESS")
            if end_s <= prev_end:
                cl["last_generation"] = generation
                cl["last_sequence"] = sequence
                return {
                    "segment_id": target_seg["segment_id"],
                    "unchanged": True,
                    "hijacks_primary_activity": False,
                }, None
            step = end_s - prev_end
            if step > MAX_SEGMENT_STEP_SECONDS or step > max_wall_step:
                raise conflict_err("SEGMENT_JUMP_DETECTED")
            target_seg["end_seconds"] = end_s
            target_seg["played_seconds"] = round(end_s - float(target_seg["start_seconds"]), 2)
            target_seg["generation"] = generation
            target_seg["sequence"] = sequence
            target_seg["updated_at"] = now_iso
            seg_out = target_seg
        else:
            span = end_s - start_s
            if span > MAX_SEGMENT_STEP_SECONDS or span > max_wall_step:
                raise conflict_err("SEGMENT_JUMP_DETECTED")
            seg_id = stable_id_fn("clseg", agr_id, run_id, generation, sequence, rev + 1)
            seg_out = {
                "segment_id": seg_id,
                "run_id": run_id,
                "agreement_id": agr_id,
                "session_id": str(cl.get("session_id") or cp.get("session_id") or ""),
                "audio_note_id": audio_note_id,
                "note_identity": note_identity,
                "media_sha256": media_sha256,
                "title_cn": str(cl.get("title_cn") or note_meta.get("title_cn") or "声音便笺")[:MAX_TITLE],
                "start_seconds": start_s,
                "end_seconds": end_s,
                "played_seconds": round(span, 2),
                "copresence_mode": eff_mode,
                "primary_activity_id": pa.get("activity_id"),
                "primary_activity_label": pa.get("label"),
                "primary_activity_status": pa.get("status"),
                "recorded_at": now_iso,
                "updated_at": now_iso,
                "generation": generation,
                "sequence": sequence,
                "evidence_basis": "local_playback_with_active_copresence",
                "audio_understanding_claimed": False,
                "auto_reply_triggered": False,
            }
            segments.insert(0, seg_out)
            del segments[MAX_COLISTENING_SEGMENTS:]
            cl["active_run_id"] = run_id
            cl["active_run_segment_id"] = seg_id

        cl["last_generation"] = generation
        cl["last_sequence"] = sequence
        return {
            "segment_id": seg_out["segment_id"],
            "segment": copy.deepcopy(seg_out),
            "colistening_status": "ACTIVE",
            "hijacks_primary_activity": False,
        }, None

    raise validation_err(f"UNKNOWN_COLISTENING_ACTION:{action}")
