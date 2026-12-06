#!/usr/bin/env python3
"""v0.9 Phone HTTP View: ``/api/phone/v09/daily-living``.

Responsibilities & Contracts (Master Blueprint §6.1):
1. ``read_v09_daily_living_view``:
   - 100% zero-write (0 dirs, 0 files, 0 ``.lock`` files, 0 mtime changes, ``llm_calls == 0``);
     a missing state file still yields a complete honest projection with
     ``state_exists: False``.
   - ``has_subject_capability`` selects ``view = "subject" | "partner"``; the projection
     itself is shared partner-visible daily life (no private payload is leaked).
2. ``mutate_v09_daily_living_view``:
   - Rejects payloads nested deeper than ``MAX_PAYLOAD_DEPTH`` (10) with
     ``400 JSON_TOO_DEEP`` before any dispatch.
   - Partner-allowed: ``bring_meal_treat``, ``leave_sleep_note``,
     ``leave_after_class_note``, ``leave_outing_note``, ``quiet_study_company``,
     ``update_timetable``, ``update_sleep_rhythm``.
   - Subject-only (``403 FORBIDDEN_ACTOR_SIDE`` for any other actor):
     ``start_meal``, ``finish_meal``, ``start_sleep``, ``wake_up``,
     ``attend_class``, ``start_study``, ``finish_study``, ``take_nap``,
     ``go_to_library``, ``attend_club``, ``go_errand_outing``, ``prepare_meal``,
     ``take_shower``.
"""
from __future__ import annotations

import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Optional

REPO_ROOT = Path(__file__).resolve().parents[2]
_LIFE_SCRIPTS = REPO_ROOT / "components" / "life" / "scripts"
if str(_LIFE_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_LIFE_SCRIPTS))

try:
    from components.life.scripts import phone_reading as _reading
    from components.life.scripts import v09_daily_living_routine as _routine
except ImportError:  # pragma: no cover - flat script import fallback
    import phone_reading as _reading
    import v09_daily_living_routine as _routine  # type: ignore[no-redef]


ROUTE_V09_DAILY_LIVING = "/api/phone/v09/daily-living"
ENDPOINT_PATH = ROUTE_V09_DAILY_LIVING
VIEW_SCHEMA = "phone.v09.daily_living.v1"
MAX_PAYLOAD_DEPTH = 10

PARTNER_ALLOWED_ACTIONS = _routine.PARTNER_ALLOWED_ACTIONS
SUBJECT_ONLY_ACTIONS = _routine.SUBJECT_ONLY_ACTIONS
ALL_ALLOWED_ACTIONS = _routine.ALL_ALLOWED_ACTIONS


def _payload_depth(value: Any, depth: int = 1) -> int:
    """Recursively measure nesting depth, short-circuiting once the ceiling is crossed."""

    if depth > MAX_PAYLOAD_DEPTH:
        return depth
    if isinstance(value, Mapping):
        deepest = depth
        for item in value.values():
            deepest = max(deepest, _payload_depth(item, depth + 1))
            if deepest > MAX_PAYLOAD_DEPTH:
                return deepest
        return deepest
    if isinstance(value, (list, tuple)):
        deepest = depth
        for item in value:
            deepest = max(deepest, _payload_depth(item, depth + 1))
            if deepest > MAX_PAYLOAD_DEPTH:
                return deepest
        return deepest
    return depth


def _error_response(
    status_code: int,
    reason_code: str,
    detail: Any = "",
    *,
    view: str = "partner",
) -> tuple[int, dict[str, Any]]:
    return int(status_code), {
        "ok": False,
        "status": "refused",
        "command_status": "REJECTED",
        "schema": VIEW_SCHEMA,
        "endpoint": ENDPOINT_PATH,
        "view": view,
        "perspective": view,
        "zero_write": True,
        "llm_calls": 0,
        "reason_code": str(reason_code),
        "error_code": str(reason_code),
        "detail": detail,
        "data": {},
    }


def _project_daily_living_view(day_root: Path | str, actor_side: str, now_iso: Optional[str]) -> dict[str, Any]:
    data = _routine.read_daily_living_projection(day_root, now_iso=now_iso)
    booklet = _reading.read_visible_pages_anti_spoiler_zero_write(day_root, viewer_side=actor_side)
    if booklet.get("available"):
        data["desk_booklet_progress"] = {
            key: booklet[key] for key in ("title", "ta_current_page", "partner_current_page", "total_pages")
        }
    return data


def read_v09_daily_living_view(
    day_root: Path | str,
    *,
    has_subject_capability: bool = False,
    now_iso: Optional[str] = None,
) -> tuple[int, dict[str, Any]]:
    """Read ``GET /api/phone/v09/daily-living`` (100% zero-write)."""

    actor_side = "subject" if bool(has_subject_capability) else "partner"
    try:
        data = _project_daily_living_view(day_root, actor_side, now_iso)
    except _routine.DailyLivingError as exc:
        return _error_response(exc.status_code, exc.reason_code, exc.detail, view=actor_side)
    except Exception as exc:  # pragma: no cover - defensive read guard
        return _error_response(
            503, "DAILY_LIVING_UNAVAILABLE", str(exc)[:180], view=actor_side
        )

    return 200, {
        "ok": True,
        "status": "ok",
        "command_status": "READ",
        "schema": VIEW_SCHEMA,
        "endpoint": ENDPOINT_PATH,
        "view": actor_side,
        "perspective": actor_side,
        "zero_write": True,
        "llm_calls": 0,
        "data": data,
    }


def mutate_v09_daily_living_view(
    day_root: Path | str,
    payload: Any,
    *,
    actor_side: str = "partner",
    now_iso: Optional[str] = None,
    llm_proposal_fn: Any = None,
    env: Optional[Mapping[str, str]] = None,
) -> tuple[int, dict[str, Any]]:
    """Execute one guarded write on ``POST /api/phone/v09/daily-living``."""

    side = str(actor_side or "partner").strip().lower()
    if side not in ("partner", "subject"):
        return _error_response(403, "FORBIDDEN_ACTOR_SIDE", f"Unsupported actor_side: {actor_side!r}")

    if not isinstance(payload, Mapping) or not payload:
        return _error_response(
            400, "INVALID_FIELDS", "payload must be a non-empty JSON object", view=side
        )

    if _payload_depth(payload) > MAX_PAYLOAD_DEPTH:
        return _error_response(
            400,
            "JSON_TOO_DEEP",
            f"payload nesting exceeds {MAX_PAYLOAD_DEPTH} levels",
            view=side,
        )

    action = payload.get("action")
    if isinstance(action, str) and action.strip() and action.strip() not in ALL_ALLOWED_ACTIONS:
        return _error_response(400, "UNKNOWN_ACTION", f"Unsupported action: {action}", view=side)

    try:
        receipt = _routine.apply_daily_living_action(
            day_root,
            payload,
            actor_side=side,
            now_iso=now_iso,
            llm_proposal_fn=llm_proposal_fn,
            env=env,
        )
    except _routine.DailyLivingError as exc:
        return _error_response(exc.status_code, exc.reason_code, exc.detail, view=side)
    except Exception as exc:  # pragma: no cover - defensive write guard
        return _error_response(
            503, "DAILY_LIVING_UNAVAILABLE", str(exc)[:180], view=side
        )

    try:
        fresh_data = _project_daily_living_view(day_root, side, now_iso)
    except Exception:  # pragma: no cover - projection best effort after write
        fresh_data = {}

    replayed = bool(receipt.get("idempotent_replay"))
    llm_calls = 0 if replayed else int(receipt.get("llm_calls") or 0)
    return 200, {
        "ok": True,
        "status": "already_applied" if replayed else "applied",
        "command_status": "ALREADY_APPLIED" if replayed else "APPLIED",
        "schema": VIEW_SCHEMA,
        "endpoint": ENDPOINT_PATH,
        "view": side,
        "perspective": side,
        "zero_write": replayed,
        "action": receipt.get("action"),
        "receipt": receipt,
        "llm_calls": llm_calls,
        "data": fresh_data,
    }


__all__ = [
    "ALL_ALLOWED_ACTIONS",
    "ENDPOINT_PATH",
    "PARTNER_ALLOWED_ACTIONS",
    "ROUTE_V09_DAILY_LIVING",
    "SUBJECT_ONLY_ACTIONS",
    "VIEW_SCHEMA",
    "mutate_v09_daily_living_view",
    "read_v09_daily_living_view",
]
