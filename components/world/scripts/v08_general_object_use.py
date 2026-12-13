#!/usr/bin/env python3
"""Declarative object capability profiles and generic use execution for v0.8 matter.

One data-driven capability model shared across consumables, finite-page
readables, and mode/resource/cooldown devices without branching on item names
or bespoke per-object routes.

Design constraints:
- No arbitrary scripts/DSL/expressions; strictly bounded declarative specs.
- Resource cost and effects come only from the verified object descriptor.
- Caller parameters cannot overwrite result fields (``resource_left``,
  ``current_page``, ``current_mode``, ``use_count``, ``body_relief``).
- Partner side can never trigger ``consume`` or mutate Subject Body state.
- ``device`` consequences are strictly limited to declared mode/resource/
  cooldown state transitions unless a real owner port is explicitly wired.
"""

from __future__ import annotations

import copy
import math
import re
from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Optional

CAPABILITY_KINDS: tuple[str, ...] = ("consume", "readable", "device")
ACTOR_ROLES: tuple[str, ...] = ("subject", "partner")
WARMTH_EFFECTS: tuple[str, ...] = ("warming", "neutral", "cooling")
NEED_KEYS: tuple[str, ...] = ("hunger", "thirst", "toilet")

MAX_CAPABILITIES_PER_OBJECT = 6
MAX_CAPABILITY_ID_CHARS = 48
MAX_LABEL_CHARS = 40
MAX_PAGES_COUNT = 48
MAX_PAGE_CHARS = 400
MAX_MODES_COUNT = 12
MAX_MODE_CHARS = 32
MAX_RESOURCE_NAME_CHARS = 24
MAX_RESOURCE_VALUE = 999
MAX_RESOURCE_COST = 99
MAX_COOLDOWN_MINUTES = 1440
MAX_STEP_PAGES = 10
#: A bounded media session is a *finite* number of discrete uses of one device.
#: The owner derives the step counter from persisted state; a caller never supplies it.
MAX_SESSION_STEPS = 24
MEDIA_SESSION_STATUSES: tuple[str, ...] = ("in_progress", "completed")
MEDIA_SESSION_KEYS: frozenset[str] = frozenset({"target_steps", "step_cost", "step_label_cn"})
CONSUME_NEED_MIN_LEVEL = 0.50
DEFAULT_READABLE_REOFFER_MINUTES = 30
DEFAULT_DEVICE_REOFFER_MINUTES = 120
#: Item kinds that count as a container's *declared* content for intake purpose.
#: Everything else inside a drink vessel is an incompatible solid unless it
#: declares its own compatibility (assembly part / ``container_compatible``).
EDIBLE_CONTENT_KINDS: tuple[str, ...] = ("drink", "prepared_food", "ingredient")
#: Postures that keep a row on a carrier's *outside*: never interior content.
EXTERIOR_PLACEMENT_RELATIONS: frozenset[str] = frozenset({
    "draped_on", "leaning_on", "attached_to",
})

_CAP_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,47}$")

_PROFILE_ALLOWED_KEYS: frozenset[str] = frozenset({"capabilities"})
_CAP_COMMON_KEYS: frozenset[str] = frozenset({
    "capability_id",
    "kind",
    "label_cn",
    "allowed_actors",
    "requires_modes",
})
_CAP_CONSUME_KEYS: frozenset[str] = _CAP_COMMON_KEYS | frozenset({
    "need_effects",
    "warmth_effect",
})
_CAP_READABLE_KEYS: frozenset[str] = _CAP_COMMON_KEYS | frozenset({
    "pages",
    "default_step_pages",
    "requires_light",
})
_CAP_DEVICE_KEYS: frozenset[str] = _CAP_COMMON_KEYS | frozenset({
    "mode_timeouts",
    "mode_costs",
    "stop_modes",
    "mode_light",
    "modes",
    "initial_mode",
    "resource_name_cn",
    "resource_initial",
    "resource_key",
    "resource_capacity",
    "resource_cost",
    "cooldown_minutes",
    "media_session",
})

_FORBIDDEN_CALLER_RESULT_KEYS: frozenset[str] = frozenset({
    "local_light",
    "reading_light",
    "availability",
    "requires_modes",
    "mode_started_at",
    "mode_deadline_at",
    "timer_status",
    "last_auto_transition_at",
    "resource_left",
    "current_page",
    "current_mode",
    "use_count",
    "cooldown_until_iso",
    "consume_resource",
    "body_relief",
    "lived_needs",
    "lived_need_effects",
    "last_read_page_content_cn",
    # Media-session progress is the owner's own persisted fact; a caller can never
    # declare how many steps a session has already taken or that it is complete.
    "session_step",
    "session_target_steps",
    "session_complete",
    "session_status",
    "session_started_at",
    "session_updated_at",
})

_DEFAULT_CONSUME_NEED_EFFECTS: dict[str, dict[str, float]] = {
    "drink": {"thirst": 0.25},
    "prepared_food": {"hunger": 0.28},
    "ingredient": {"hunger": 0.15},
}


class GeneralUseValidationError(ValueError):
    """Structured error mapped by v08_universal_matter to V08MatterError."""

    def __init__(self, reason_code: str, message: str, *, status_code: int = 400) -> None:
        super().__init__(message)
        self.reason_code = reason_code
        self.message = message
        self.status_code = status_code


def _err(reason_code: str, message: str, *, status_code: int = 400) -> GeneralUseValidationError:
    return GeneralUseValidationError(reason_code, message, status_code=status_code)


def _clean_text(value: Any, *, field: str, min_len: int = 1, max_len: int = 120) -> str:
    if not isinstance(value, str):
        raise _err("INVALID_FIELDS", f"{field} must be a string")
    text = value.strip()
    if len(text) < min_len or len(text) > max_len:
        raise _err("INVALID_FIELDS", f"{field} must be {min_len}..{max_len} characters")
    return text


def _clean_int(value: Any, *, field: str, minimum: int, maximum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise _err("INVALID_FIELDS", f"{field} must be an integer")
    if value < minimum or value > maximum:
        raise _err("INVALID_FIELDS", f"{field} must be between {minimum} and {maximum}")
    return int(value)


def _clean_float(value: Any, *, field: str, minimum: float, maximum: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise _err("INVALID_FIELDS", f"{field} must be a finite number")
    num = float(value)
    if math.isnan(num) or math.isinf(num):
        raise _err("INVALID_FIELDS", f"{field} must be finite")
    if num < minimum or num > maximum:
        raise _err("INVALID_FIELDS", f"{field} must be within [{minimum}, {maximum}]")
    return round(num, 4)


def _parse_iso(value: Any) -> Optional[datetime]:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        dt = datetime.fromisoformat(value.strip())
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone(timedelta(hours=8)))
    return dt


def _format_iso(dt: datetime) -> str:
    return dt.isoformat(timespec="seconds")


def normalize_use_profile(raw: Any) -> dict[str, Any]:
    """Validate and normalize a declarative ``use_profile`` dict."""
    if not isinstance(raw, Mapping):
        raise _err("INVALID_FIELDS", "use_profile must be a JSON object")
    unknown_top = set(raw.keys()) - _PROFILE_ALLOWED_KEYS
    if unknown_top:
        raise _err("INVALID_FIELDS", f"use_profile has unsupported keys: {sorted(unknown_top)}")

    raw_caps = raw.get("capabilities")
    if not isinstance(raw_caps, Sequence) or isinstance(raw_caps, (str, bytes)):
        raise _err("INVALID_FIELDS", "use_profile.capabilities must be a list")
    if not (1 <= len(raw_caps) <= MAX_CAPABILITIES_PER_OBJECT):
        raise _err(
            "INVALID_FIELDS",
            f"use_profile.capabilities must have 1..{MAX_CAPABILITIES_PER_OBJECT} entries",
        )

    seen_ids: set[str] = set()
    normalized_caps: list[dict[str, Any]] = []
    for idx, entry in enumerate(raw_caps):
        if not isinstance(entry, Mapping):
            raise _err("INVALID_FIELDS", f"capabilities[{idx}] must be an object")
        kind = str(entry.get("kind") or "").strip().lower()
        if kind not in CAPABILITY_KINDS:
            raise _err(
                "INVALID_FIELDS",
                f"capabilities[{idx}].kind must be one of {CAPABILITY_KINDS}",
            )

        cap_id_raw = entry.get("capability_id")
        if cap_id_raw is None:
            cap_id = f"{kind}_{idx + 1}"
        else:
            cap_id = _clean_text(
                cap_id_raw,
                field=f"capabilities[{idx}].capability_id",
                min_len=1,
                max_len=MAX_CAPABILITY_ID_CHARS,
            )
            if not _CAP_ID_RE.match(cap_id):
                raise _err(
                    "INVALID_FIELDS",
                    f"capabilities[{idx}].capability_id must be a safe ASCII token",
                )
        if cap_id in seen_ids:
            raise _err("INVALID_FIELDS", f"duplicate capability_id: {cap_id}")
        seen_ids.add(cap_id)

        allowed_actors = ["subject"]
        if entry.get("allowed_actors") is not None:
            raw_actors = entry.get("allowed_actors")
            if not isinstance(raw_actors, Sequence) or isinstance(raw_actors, (str, bytes)) or not raw_actors:
                raise _err("INVALID_FIELDS", f"capabilities[{idx}].allowed_actors must be a non-empty list")
            cleaned_actors: list[str] = []
            for a in raw_actors:
                actor = str(a).strip().lower() if isinstance(a, str) else ""
                if actor not in ACTOR_ROLES:
                    raise _err("INVALID_FIELDS", f"capabilities[{idx}].allowed_actors has invalid actor")
                if actor not in cleaned_actors:
                    cleaned_actors.append(actor)
            if kind == "consume" and "partner" in cleaned_actors:
                raise _err(
                    "FORBIDDEN_ACTOR_SIDE",
                    "consume capability cannot allow partner to consume on subject behalf",
                    status_code=403,
                )
            allowed_actors = cleaned_actors

        cap_out: dict[str, Any] = {
            "capability_id": cap_id,
            "kind": kind,
            "allowed_actors": allowed_actors,
        }
        if entry.get("label_cn") is not None:
            cap_out["label_cn"] = _clean_text(
                entry.get("label_cn"),
                field=f"capabilities[{idx}].label_cn",
                min_len=1,
                max_len=MAX_LABEL_CHARS,
            )

        if kind == "consume":
            unknown = set(entry.keys()) - _CAP_CONSUME_KEYS
            if unknown:
                raise _err("INVALID_FIELDS", f"capabilities[{idx}] has unknown keys: {sorted(unknown)}")
            raw_effects = entry.get("need_effects")
            need_effects: dict[str, float] = {}
            if raw_effects is not None:
                if not isinstance(raw_effects, Mapping):
                    raise _err("INVALID_FIELDS", f"capabilities[{idx}].need_effects must be an object")
                for nk, nv in raw_effects.items():
                    key_str = str(nk).strip().lower()
                    if key_str not in NEED_KEYS:
                        raise _err("INVALID_FIELDS", f"unsupported need key in need_effects: {nk!r}")
                    val = _clean_float(nv, field=f"need_effects.{key_str}", minimum=0.0, maximum=1.0)
                    if val > 0.0:
                        need_effects[key_str] = val
            cap_out["need_effects"] = need_effects
            if entry.get("warmth_effect") is not None:
                we = str(entry.get("warmth_effect") or "").strip().lower()
                if we not in WARMTH_EFFECTS:
                    raise _err("INVALID_FIELDS", f"capabilities[{idx}].warmth_effect is invalid")
                cap_out["warmth_effect"] = we

        elif kind == "readable":
            unknown = set(entry.keys()) - _CAP_READABLE_KEYS
            if unknown:
                raise _err("INVALID_FIELDS", f"capabilities[{idx}] has unknown keys: {sorted(unknown)}")
            raw_pages = entry.get("pages")
            pages: list[str] = []
            if raw_pages is not None:
                if not isinstance(raw_pages, Sequence) or isinstance(raw_pages, (str, bytes)):
                    raise _err("INVALID_FIELDS", f"capabilities[{idx}].pages must be a list of strings")
                if len(raw_pages) > MAX_PAGES_COUNT:
                    raise _err(
                        "INVALID_FIELDS",
                        f"capabilities[{idx}].pages exceeds {MAX_PAGES_COUNT} pages",
                    )
                for p_idx, page_val in enumerate(raw_pages):
                    pages.append(
                        _clean_text(
                            page_val,
                            field=f"capabilities[{idx}].pages[{p_idx}]",
                            min_len=1,
                            max_len=MAX_PAGE_CHARS,
                        )
                    )
            cap_out["pages"] = pages
            if "requires_light" in entry:
                if not isinstance(entry["requires_light"], bool):
                    raise _err("INVALID_FIELDS", "requires_light must be a boolean")
                cap_out["requires_light"] = entry["requires_light"]
            step_pages = 1
            if entry.get("default_step_pages") is not None:
                step_pages = _clean_int(
                    entry.get("default_step_pages"),
                    field=f"capabilities[{idx}].default_step_pages",
                    minimum=1,
                    maximum=MAX_STEP_PAGES,
                )
            cap_out["default_step_pages"] = step_pages

        else:  # device
            unknown = set(entry.keys()) - _CAP_DEVICE_KEYS
            if unknown:
                raise _err("INVALID_FIELDS", f"capabilities[{idx}] has unknown keys: {sorted(unknown)}")
            raw_modes = entry.get("modes")
            if not isinstance(raw_modes, Sequence) or isinstance(raw_modes, (str, bytes)):
                raise _err("INVALID_FIELDS", f"capabilities[{idx}].modes must be a non-empty list")
            if not (1 <= len(raw_modes) <= MAX_MODES_COUNT):
                raise _err(
                    "INVALID_FIELDS",
                    f"capabilities[{idx}].modes must have 1..{MAX_MODES_COUNT} entries",
                )
            modes: list[str] = []
            for m_idx, raw_m in enumerate(raw_modes):
                mode_str = _clean_text(
                    raw_m,
                    field=f"capabilities[{idx}].modes[{m_idx}]",
                    min_len=1,
                    max_len=MAX_MODE_CHARS,
                )
                if mode_str in modes:
                    raise _err("INVALID_FIELDS", f"duplicate mode in capabilities[{idx}]: {mode_str}")
                modes.append(mode_str)
            init_mode = modes[0]
            if entry.get("initial_mode") is not None:
                init_mode = _clean_text(
                    entry.get("initial_mode"),
                    field=f"capabilities[{idx}].initial_mode",
                    min_len=1,
                    max_len=MAX_MODE_CHARS,
                )
                if init_mode not in modes:
                    raise _err("INVALID_FIELDS", f"capabilities[{idx}].initial_mode must be in modes")
            cap_out["modes"] = modes
            cap_out["initial_mode"] = init_mode
            if "mode_timeouts" in entry:
                rules = entry["mode_timeouts"]
                if not isinstance(rules, Mapping) or not rules or len(rules) >= len(modes) or init_mode in rules:
                    raise _err("INVALID_FIELDS", "mode_timeouts require a non-timed initial mode and at least one timed mode")
                clean_rules = {}
                for mode, rule in rules.items():
                    if mode not in modes or not isinstance(rule, Mapping) or set(rule) != {"minutes", "next_mode"}:
                        raise _err("INVALID_FIELDS", "each timed mode requires minutes and next_mode")
                    minutes = _clean_int(rule["minutes"], field="timeout minutes", minimum=1, maximum=1440)
                    next_mode = rule["next_mode"]
                    if not isinstance(next_mode, str) or next_mode not in modes or next_mode in rules:
                        raise _err("INVALID_FIELDS", "a timer must end in a declared non-timed mode")
                    clean_rules[mode] = {"minutes": minutes, "next_mode": next_mode}
                cap_out["mode_timeouts"] = clean_rules
            if "mode_light" in entry:
                lights = entry["mode_light"]
                if not isinstance(lights, Mapping) or any(
                    mode not in modes or value not in ("off", "soft", "bright", "glare")
                    for mode, value in lights.items()
                ):
                    raise _err("INVALID_FIELDS", "mode_light must map declared modes to off/soft/bright/glare")
                cap_out["mode_light"] = dict(lights)

            if entry.get("resource_name_cn") is not None:
                cap_out["resource_name_cn"] = _clean_text(
                    entry.get("resource_name_cn"),
                    field=f"capabilities[{idx}].resource_name_cn",
                    min_len=1,
                    max_len=MAX_RESOURCE_NAME_CHARS,
                )
            res_init: Optional[int] = None
            if entry.get("resource_initial") is not None:
                res_init = _clean_int(
                    entry.get("resource_initial"),
                    field=f"capabilities[{idx}].resource_initial",
                    minimum=0,
                    maximum=MAX_RESOURCE_VALUE,
                )
            cap_out["resource_initial"] = res_init
            if "resource_key" in entry or "resource_capacity" in entry:
                key = _clean_text(entry.get("resource_key"), field="resource_key", max_len=48)
                capacity = _clean_int(entry.get("resource_capacity"), field="resource_capacity", minimum=1, maximum=MAX_RESOURCE_VALUE)
                if res_init is None or res_init > capacity:
                    raise _err("INVALID_FIELDS", "transferable resource requires a finite initial amount within capacity")
                cap_out["resource_key"] = key
                cap_out["resource_capacity"] = capacity
            if entry.get("resource_cost") is not None:
                res_cost = _clean_int(
                    entry.get("resource_cost"),
                    field=f"capabilities[{idx}].resource_cost",
                    minimum=0,
                    maximum=MAX_RESOURCE_COST,
                )
            else:
                res_cost = 1 if res_init is not None else 0
            if res_init is None and res_cost > 0:
                raise _err(
                    "INVALID_FIELDS",
                    f"capabilities[{idx}].resource_cost > 0 requires resource_initial",
                )
            cap_out["resource_cost"] = res_cost
            if "mode_costs" in entry:
                costs = entry["mode_costs"]
                if not isinstance(costs, Mapping) or not costs or any(mode not in modes for mode in costs):
                    raise _err("INVALID_FIELDS", "mode_costs must map declared modes to resource costs")
                clean_costs = {m: _clean_int(v, field="mode cost", minimum=0, maximum=MAX_RESOURCE_COST) for m, v in costs.items()}
                if res_init is None and any(clean_costs.values()):
                    raise _err("INVALID_FIELDS", "positive mode cost requires a finite resource")
                cap_out["mode_costs"] = clean_costs
            if "stop_modes" in entry:
                stops = entry["stop_modes"]
                if not isinstance(stops, list) or not stops or len(stops) > MAX_MODES_COUNT or any(not isinstance(m, str) or m not in modes for m in stops) or len(set(stops)) != len(stops):
                    raise _err("INVALID_FIELDS", "stop_modes must be distinct declared modes")
                for mode in stops:
                    if device_mode_cost(cap_out, mode) != 0 or mode in cap_out.get("mode_timeouts", {}) or cap_out.get("mode_light", {}).get(mode, "off") != "off":
                        raise _err("INVALID_FIELDS", "a stop mode must cost zero, emit no light and have no timer")
                cap_out["stop_modes"] = list(stops)

            cooldown = 0
            if entry.get("cooldown_minutes") is not None:
                cooldown = _clean_int(
                    entry.get("cooldown_minutes"),
                    field=f"capabilities[{idx}].cooldown_minutes",
                    minimum=0,
                    maximum=MAX_COOLDOWN_MINUTES,
                )
            cap_out["cooldown_minutes"] = cooldown

            if entry.get("media_session") is not None:
                raw_session = entry["media_session"]
                if not isinstance(raw_session, Mapping):
                    raise _err("INVALID_FIELDS", f"capabilities[{idx}].media_session must be an object")
                unknown_session = set(raw_session.keys()) - MEDIA_SESSION_KEYS
                if unknown_session:
                    raise _err(
                        "INVALID_FIELDS",
                        f"capabilities[{idx}].media_session has unknown keys: {sorted(unknown_session)}",
                    )
                target_steps = _clean_int(
                    raw_session.get("target_steps"),
                    field=f"capabilities[{idx}].media_session.target_steps",
                    minimum=1,
                    maximum=MAX_SESSION_STEPS,
                )
                if raw_session.get("step_cost") is not None:
                    step_cost = _clean_int(
                        raw_session.get("step_cost"),
                        field=f"capabilities[{idx}].media_session.step_cost",
                        minimum=0,
                        maximum=MAX_RESOURCE_COST,
                    )
                    if step_cost > 0 and res_init is None:
                        raise _err(
                            "INVALID_FIELDS",
                            f"capabilities[{idx}].media_session.step_cost > 0 requires resource_initial",
                        )
                else:
                    step_cost = res_cost
                session_out: dict[str, Any] = {
                    "target_steps": target_steps,
                    "step_cost": step_cost,
                }
                if raw_session.get("step_label_cn") is not None:
                    session_out["step_label_cn"] = _clean_text(
                        raw_session.get("step_label_cn"),
                        field=f"capabilities[{idx}].media_session.step_label_cn",
                        min_len=1,
                        max_len=MAX_LABEL_CHARS,
                    )
                cap_out["media_session"] = session_out

        normalized_caps.append(cap_out)

    # Cross references are checked after every capability is known. Conditions
    # are ANDed, each mode list is ORed; there are no scripts or implicit names.
    by_id = {cap["capability_id"]: cap for cap in normalized_caps}
    for entry, cap in zip(raw_caps, normalized_caps):
        if "requires_modes" not in entry:
            continue
        conditions = entry["requires_modes"]
        if not isinstance(conditions, list) or not 1 <= len(conditions) < MAX_CAPABILITIES_PER_OBJECT:
            raise _err("INVALID_FIELDS", "requires_modes must contain 1..5 conditions")
        clean = []
        seen = set()
        for condition in conditions:
            if not isinstance(condition, Mapping) or set(condition) != {"capability_id", "modes"}:
                raise _err("INVALID_FIELDS", "each mode condition needs capability_id and modes")
            dep_id = condition["capability_id"]
            if not isinstance(dep_id, str) or dep_id == cap["capability_id"] or dep_id in seen:
                raise _err("INVALID_FIELDS", "mode conditions cannot repeat or refer to themselves")
            dep = by_id.get(dep_id)
            modes = condition["modes"]
            if not dep or dep["kind"] != "device" or not isinstance(modes, list) or not modes:
                raise _err("INVALID_FIELDS", "mode condition must refer to a declared device")
            if len(modes) > MAX_MODES_COUNT or any(not isinstance(m, str) or m not in dep["modes"] for m in modes) or len(set(modes)) != len(modes):
                raise _err("INVALID_FIELDS", "mode condition contains duplicate or undeclared modes")
            seen.add(dep_id)
            clean.append({"capability_id": dep_id, "modes": list(modes)})
        cap["requires_modes"] = clean
    def visit(cid: str, path: set[str]) -> None:
        if cid in path:
            raise _err("INVALID_FIELDS", "cyclic mode conditions are not supported")
        for condition in by_id[cid].get("requires_modes", ()):
            visit(condition["capability_id"], path | {cid})
    for cid in by_id:
        visit(cid, set())
    return {"capabilities": normalized_caps}


def device_mode_cost(cap: Mapping[str, Any], mode: str) -> int:
    return int((cap.get("mode_costs") or {}).get(mode, cap.get("resource_cost") or 0))


def device_target_mode(cap: Mapping[str, Any], state: Mapping[str, Any], requested: Any = None) -> str:
    modes = list(cap.get("modes") or [])
    if not modes:
        raise _err("CAPABILITY_NOT_SUPPORTED", "device has no declared modes", status_code=409)
    if requested is not None:
        mode = _clean_text(requested, field="mode", max_len=MAX_MODE_CHARS)
        if mode not in modes:
            raise _err("INVALID_MODE", "requested mode is not declared", status_code=409)
        return mode
    previous = state.get("current_mode") or cap.get("initial_mode") or modes[0]
    return modes[(modes.index(previous) + 1) % len(modes)] if previous in modes else modes[0]


def capability_availability(obj: Mapping[str, Any], cap: Mapping[str, Any]) -> dict[str, Any]:
    """Check mode preconditions against this snapshot, without writes/auto-use.

    A prerequisite describes the controller's actual mode, not whether the
    controller could currently be switched (cooldown, resource cost, etc.).
    """
    conditions = cap.get("requires_modes") or ()
    if not conditions:
        return {"available": True}
    profile = obj.get("use_profile") or {}
    caps = {c.get("capability_id"): c for c in profile.get("capabilities", ()) if isinstance(c, Mapping)}
    states = (obj.get("use_state") or {}).get("by_capability") or {}
    unmet = []
    for condition in conditions:
        dep = caps.get(condition.get("capability_id"))
        modes = condition.get("modes") or ()
        if not dep or dep.get("kind") != "device" or not modes:
            return {"available": False, "reason_code": "USE_CONDITION_UNMET", "message_cn": "这项用途的状态条件暂不可确认。"}
        state = states.get(dep["capability_id"]) or {}
        current = state.get("current_mode") or dep.get("initial_mode")
        if current not in modes:
            label = str(dep.get("label_cn") or "设备状态")
            unmet.append(f"{label}需处于「{' / '.join(modes)}」（当前：{current or '未知'}）")
    if unmet:
        return {"available": False, "reason_code": "USE_CONDITION_UNMET", "message_cn": "；".join(unmet)[:480]}
    return {"available": True}


def require_capability_conditions(obj: Mapping[str, Any], cap: Mapping[str, Any]) -> None:
    available = capability_availability(obj, cap)
    if not available["available"]:
        raise _err("USE_CONDITION_UNMET", available["message_cn"], status_code=409)


def initial_use_state(use_profile: Optional[Mapping[str, Any]]) -> dict[str, Any]:
    """Build initial runtime state per declared capability without storing full pages."""
    if not isinstance(use_profile, Mapping):
        return {}
    caps = use_profile.get("capabilities")
    if not isinstance(caps, Sequence):
        return {}
    by_cap: dict[str, dict[str, Any]] = {}
    for cap in caps:
        if not isinstance(cap, Mapping):
            continue
        cid = str(cap.get("capability_id") or "")
        kind = str(cap.get("kind") or "")
        if not cid:
            continue
        if kind == "readable":
            pages = cap.get("pages") if isinstance(cap.get("pages"), Sequence) else []
            by_cap[cid] = {
                "kind": "readable",
                "current_page": 0,
                "total_pages": len(pages),
                "last_read_page_content_cn": None,
                "last_read_at": None,
                "use_count": 0,
            }
        elif kind == "device":
            by_cap[cid] = {
                "kind": "device",
                "current_mode": cap.get("initial_mode"),
                "resource_left": cap.get("resource_initial"),
                "cooldown_until_iso": None,
                "last_used_at": None,
                "use_count": 0,
            }
            session = cap.get("media_session")
            if isinstance(session, Mapping):
                by_cap[cid].update(
                    session_step=0,
                    session_target_steps=int(session.get("target_steps") or 0),
                    session_complete=False,
                    session_status="in_progress",
                    session_started_at=None,
                    session_updated_at=None,
                )
        elif kind == "consume":
            by_cap[cid] = {
                "kind": "consume",
                "use_count": 0,
                "last_used_at": None,
            }
    return {"by_capability": by_cap}


def ensure_use_state(obj: dict[str, Any]) -> dict[str, Any]:
    """Ensure ``obj['use_state']`` stays aligned with ``obj['use_profile']``."""
    profile = obj.get("use_profile")
    if not isinstance(profile, Mapping):
        return {}
    state = obj.get("use_state")
    if not isinstance(state, dict):
        state = initial_use_state(profile)
        obj["use_state"] = state
        return state
    by_cap = state.setdefault("by_capability", {})
    if not isinstance(by_cap, dict):
        state = initial_use_state(profile)
        obj["use_state"] = state
        return state
    defaults = initial_use_state(profile).get("by_capability", {})
    for cid, def_row in defaults.items():
        if cid not in by_cap or not isinstance(by_cap[cid], dict):
            by_cap[cid] = copy.deepcopy(def_row)
            continue
        # A previously saved row may predate a newly declared media session (or a
        # session added to an old object).  Its progress fields are owner state and
        # are filled from the declaration, never from the caller.
        if "session_step" in def_row and "session_step" not in by_cap[cid]:
            for key in (
                "session_step",
                "session_target_steps",
                "session_complete",
                "session_status",
                "session_started_at",
                "session_updated_at",
            ):
                by_cap[cid][key] = copy.deepcopy(def_row[key])
    return state


def declares_readable_capability(obj: Mapping[str, Any]) -> bool:
    """True when the row's own declarative profile offers a readable capability.

    Used by the carrier laws so any real readable row -- a borrowed book whose
    source was bound from its lender, or an authored notebook -- can hold a
    tucked physical page marker without a name/id special case.
    """

    profile = obj.get("use_profile") if isinstance(obj, Mapping) else None
    if not isinstance(profile, Mapping):
        return False
    for cap in profile.get("capabilities") or ():
        if isinstance(cap, Mapping) and str(cap.get("kind") or "").lower() == "readable":
            return True
    return False


def readable_page_position(obj: Mapping[str, Any]) -> Optional[int]:
    """The real page she has already reached in this row, or ``None``.

    Reads only the persisted ``use_state`` of a declared readable capability:
    a row that was never opened has no acquired position, so this returns
    ``None`` rather than inventing page 1.  Page markers and the reading
    breakpoint stay separate facts; this helper never moves either.
    """

    profile = obj.get("use_profile") if isinstance(obj, Mapping) else None
    state = obj.get("use_state") if isinstance(obj, Mapping) else None
    if not isinstance(profile, Mapping) or not isinstance(state, Mapping):
        return None
    by_cap = state.get("by_capability")
    if not isinstance(by_cap, Mapping):
        return None
    for cap in profile.get("capabilities") or ():
        if not isinstance(cap, Mapping) or str(cap.get("kind") or "").lower() != "readable":
            continue
        cid = str(cap.get("capability_id") or "")
        st = by_cap.get(cid) if cid else None
        if not isinstance(st, Mapping):
            continue
        page = st.get("current_page")
        if isinstance(page, int) and not isinstance(page, bool) and page >= 1:
            return page
    return None


def project_use_profile_and_state(
    obj: Mapping[str, Any],
    *,
    now_dt: Optional[datetime] = None,
) -> tuple[Optional[dict[str, Any]], Optional[dict[str, Any]]]:
    """Build a zero-write projection of ``use_profile`` & ``use_state``."""
    profile = obj.get("use_profile")
    if not isinstance(profile, Mapping):
        return None, None
    caps_raw = profile.get("capabilities")
    if not isinstance(caps_raw, Sequence):
        return None, None

    state_raw = obj.get("use_state") if isinstance(obj.get("use_state"), Mapping) else {}
    by_cap_raw = (
        state_raw.get("by_capability")
        if isinstance(state_raw.get("by_capability"), Mapping)
        else {}
    )

    caps_out: list[dict[str, Any]] = []
    states_out: dict[str, dict[str, Any]] = {}
    for cap in caps_raw:
        if not isinstance(cap, Mapping):
            continue
        cid = str(cap.get("capability_id") or "")
        kind = str(cap.get("kind") or "")
        if not cid or kind not in CAPABILITY_KINDS:
            continue
        cap_proj: dict[str, Any] = {
            "capability_id": cid,
            "kind": kind,
            "allowed_actors": list(cap.get("allowed_actors") or ["subject"]),
        }
        if cap.get("label_cn"):
            cap_proj["label_cn"] = str(cap["label_cn"])
        if cap.get("requires_modes"):
            cap_proj["requires_modes"] = copy.deepcopy(cap["requires_modes"])
            cap_proj["availability"] = capability_availability(obj, cap)

        st = by_cap_raw.get(cid) if isinstance(by_cap_raw.get(cid), Mapping) else {}
        if kind == "consume":
            cap_proj["need_effects"] = copy.deepcopy(dict(cap.get("need_effects") or {}))
            if cap.get("warmth_effect"):
                cap_proj["warmth_effect"] = str(cap["warmth_effect"])
            states_out[cid] = {
                "kind": "consume",
                "use_count": int(st.get("use_count") or 0),
                "last_used_at": st.get("last_used_at"),
            }
        elif kind == "readable":
            pages = cap.get("pages") if isinstance(cap.get("pages"), Sequence) else []
            cap_proj["requires_light"] = cap.get("requires_light") is True
            cap_proj["total_pages"] = len(pages)
            cap_proj["has_content"] = len(pages) > 0
            cap_proj["default_step_pages"] = int(cap.get("default_step_pages") or 1)
            cur_page = int(st.get("current_page") or 0)
            states_out[cid] = {
                "kind": "readable",
                "current_page": cur_page,
                "total_pages": len(pages),
                "has_content": len(pages) > 0,
                "last_read_page_content_cn": (
                    st.get("last_read_page_content_cn") if cur_page >= 1 else None
                ),
                "last_read_at": st.get("last_read_at"),
                "use_count": int(st.get("use_count") or 0),
            }
        else:  # device
            modes = list(cap.get("modes") or [])
            if cap.get("mode_timeouts"):
                cap_proj["mode_timeouts"] = copy.deepcopy(cap["mode_timeouts"])
            for field in ("mode_costs", "stop_modes"):
                if cap.get(field):
                    cap_proj[field] = copy.deepcopy(cap[field])
            if cap.get("mode_light"):
                cap_proj["mode_light"] = copy.deepcopy(cap["mode_light"])
            cap_proj["modes"] = modes
            cap_proj["initial_mode"] = cap.get("initial_mode") or (modes[0] if modes else None)
            if cap.get("resource_name_cn"):
                cap_proj["resource_name_cn"] = str(cap["resource_name_cn"])
            cap_proj["resource_initial"] = cap.get("resource_initial")
            if cap.get("resource_key"):
                cap_proj["resource_key"] = cap["resource_key"]
                cap_proj["resource_capacity"] = cap["resource_capacity"]
            cap_proj["resource_cost"] = int(cap.get("resource_cost") or 0)
            cap_proj["cooldown_minutes"] = int(cap.get("cooldown_minutes") or 0)
            session = cap.get("media_session")
            if isinstance(session, Mapping):
                cap_proj["media_session"] = copy.deepcopy(dict(session))
            cd_iso = st.get("cooldown_until_iso")
            cd_active = False
            if now_dt is not None and isinstance(cd_iso, str):
                cd_dt = _parse_iso(cd_iso)
                if cd_dt is not None and now_dt < cd_dt:
                    cd_active = True
            states_out[cid] = {
                "kind": "device",
                "current_mode": st.get("current_mode") or cap_proj["initial_mode"],
                "resource_left": (
                    st.get("resource_left")
                    if "resource_left" in st
                    else cap.get("resource_initial")
                ),
                "cooldown_until_iso": cd_iso,
                "cooldown_active": cd_active,
                "last_used_at": st.get("last_used_at"),
                "use_count": int(st.get("use_count") or 0),
            }
            if isinstance(session, Mapping):
                target_steps = int(st.get("session_target_steps") or session.get("target_steps") or 0)
                step = min(int(st.get("session_step") or 0), target_steps) if target_steps else 0
                states_out[cid].update(
                    session_step=step,
                    session_target_steps=target_steps,
                    session_complete=bool(target_steps) and step >= target_steps,
                    session_status=(
                        "completed" if target_steps and step >= target_steps else "in_progress"
                    ),
                    session_started_at=st.get("session_started_at"),
                    session_updated_at=st.get("session_updated_at"),
                )
            if cap.get("mode_timeouts"):
                try:
                    from components.world.scripts.v08_object_timers import timer_projection
                except ImportError:
                    from v08_object_timers import timer_projection
                states_out[cid].update(timer_projection(cap, st, now_dt))
        caps_out.append(cap_proj)

    return {"capabilities": caps_out}, {"by_capability": states_out}


def resolve_consume_need_effects(
    obj: Mapping[str, Any],
    *,
    portions: int = 1,
) -> tuple[dict[str, float], Optional[str]]:
    """Compute bounded need effects and warmth effect from the object descriptor."""
    profile = obj.get("use_profile")
    warmth_effect: Optional[str] = None
    base_effects: Optional[dict[str, float]] = None

    if isinstance(profile, Mapping):
        for cap in profile.get("capabilities") or ():
            if isinstance(cap, Mapping) and str(cap.get("kind") or "") == "consume":
                raw_eff = cap.get("need_effects")
                if isinstance(raw_eff, Mapping):
                    base_effects = {
                        k: float(raw_eff[k])
                        for k in NEED_KEYS
                        if k in raw_eff and float(raw_eff[k]) > 0.0
                    }
                if cap.get("warmth_effect"):
                    warmth_effect = str(cap["warmth_effect"])
                break

    if base_effects is None:
        item_kind = str(obj.get("item_kind") or "")
        base_effects = dict(_DEFAULT_CONSUME_NEED_EFFECTS.get(item_kind, {}))

    scaled: dict[str, float] = {}
    mult = max(1, int(portions))
    for k, val in base_effects.items():
        if val > 0.0:
            scaled[k] = round(min(1.0, val * mult), 4)
    return scaled, warmth_effect


def _row_is_live(row: Any) -> bool:
    """A row counts as real content only while it is still active matter."""

    if not isinstance(row, Mapping):
        return False
    if row.get("active") is False:
        return False
    for key in ("consumed", "discarded", "returned_out"):
        if row.get(key):
            return False
    return True


def _declares_container_compatibility(row: Mapping[str, Any], container_id: str) -> bool:
    """True when the row itself declares it belongs inside this container.

    Only declarations already carried by the matter substrate count:

    * the row is a fitted assembly part of the container (``assembled_into_id``)
      -- the door a自带滤芯 or any legal accessory walks through;
    * the row (or its authored ``matter_profile``) declares
      ``container_compatible`` as true.

    Labels and ids are never consulted, so a name like ``pen``/``笔筒``/``cup``
    cannot change the judgement either way.
    """

    if container_id and str(row.get("assembled_into_id") or "") == container_id:
        return True
    if row.get("container_compatible") is True:
        return True
    profile = row.get("matter_profile")
    if isinstance(profile, Mapping) and profile.get("container_compatible") is True:
        return True
    return False


def container_content_report(
    objects: Mapping[str, Any],
    container_id: str,
    *,
    exclude_ids: Sequence[str] = (),
) -> dict[str, Any]:
    """Describe what really sits *inside* one container right now.

    Splits the container's direct interior children into declared edible content
    (``EDIBLE_CONTENT_KINDS``), declared compatible accessories (assembly parts
    or ``container_compatible`` rows) and incompatible solids.  Only the last
    group occupies the interior against the container's ordinary use; an
    exterior posture (draped/leaning/attached) never counts as content.
    """

    cid = str(container_id or "")
    container = objects.get(cid) if isinstance(objects, Mapping) else None
    skip = {str(item) for item in exclude_ids if str(item)}
    edible_ids: list[str] = []
    accessory_ids: list[str] = []
    incompatible_ids: list[str] = []
    if cid and isinstance(objects, Mapping):
        for oid in sorted(objects):
            if oid == cid or oid in skip:
                continue
            row = objects.get(oid)
            if not _row_is_live(row):
                continue
            if str(row.get("parent_id") or "") != cid:
                continue
            if row.get("held_by"):
                # Held in hand is not content of this container.
                continue
            if str(row.get("placement_relation") or "") in EXTERIOR_PLACEMENT_RELATIONS:
                continue
            item_kind = str(row.get("item_kind") or "")
            if item_kind in EDIBLE_CONTENT_KINDS:
                edible_ids.append(oid)
            elif _declares_container_compatibility(row, cid):
                accessory_ids.append(oid)
            else:
                incompatible_ids.append(oid)

    def _label(oid: str) -> str:
        row = objects.get(oid) if isinstance(objects, Mapping) else None
        text = str((row or {}).get("label_cn") or "").strip()
        return text or oid

    return {
        "container_id": cid,
        "container_label_cn": _label(cid) if cid else "",
        "edible_ids": edible_ids,
        "edible_labels": [_label(oid) for oid in edible_ids],
        "accessory_ids": accessory_ids,
        "accessory_labels": [_label(oid) for oid in accessory_ids],
        "incompatible_ids": incompatible_ids,
        "incompatible_labels": [_label(oid) for oid in incompatible_ids],
        "blocked": bool(incompatible_ids),
        # Real acceptance conditions of the container itself, read honestly and
        # never invented: an absent field simply stays ``None``.
        "accepting": (
            str((container or {}).get("open_state") or "open") == "open"
            and not bool((container or {}).get("sealed"))
        ) if isinstance(container, Mapping) else None,
        "cleanliness": (container or {}).get("cleanliness") if isinstance(container, Mapping) else None,
    }


def content_use_block(
    objects: Mapping[str, Any],
    obj: Mapping[str, Any],
) -> Optional[dict[str, Any]]:
    """Return the real block when a drink vessel's contents forbid its own use.

    Two shapes are covered by the same rule, and only real drink vessels
    (``item_kind == "vessel"``) are judged -- a drink carried in a bag beside a
    notebook is still a drink:

    * the row *is* the vessel (a cup she wants to drink from / pour into);
    * the row is edible content whose host vessel is occupied by incompatible
      solids (a drink sitting in a cup full of pens).

    ``None`` means nothing is in the way -- including the ordinary case of a cup
    that merely holds its own drink, or one carrying a declared accessory.
    """

    if not isinstance(obj, Mapping):
        return None
    oid = str(obj.get("object_id") or "")
    if str(obj.get("item_kind") or "") == "vessel":
        report = container_content_report(objects, oid)
    else:
        parent_id = str(obj.get("parent_id") or "")
        if not parent_id:
            return None
        parent = objects.get(parent_id) if isinstance(objects, Mapping) else None
        if not isinstance(parent, Mapping) or str(parent.get("item_kind") or "") != "vessel":
            return None
        report = container_content_report(objects, parent_id, exclude_ids=(oid,))
    if not report["blocked"]:
        return None
    return {
        "reason_code": "CONTAINER_CONTENT_INCOMPATIBLE",
        "container_id": report["container_id"],
        "container_label_cn": report["container_label_cn"],
        "blocking_ids": list(report["incompatible_ids"]),
        "blocking_labels": list(report["incompatible_labels"]),
    }


def _select_capability(
    obj: Mapping[str, Any],
    step: Mapping[str, Any],
    *,
    actor_side: str,
) -> dict[str, Any]:
    profile = obj.get("use_profile")
    if not isinstance(profile, Mapping):
        raise _err(
            "CAPABILITY_NOT_SUPPORTED",
            "this object has no declared use_profile capabilities",
            status_code=409,
        )
    caps = [c for c in (profile.get("capabilities") or []) if isinstance(c, Mapping)]
    if not caps:
        raise _err(
            "CAPABILITY_NOT_SUPPORTED",
            "this object has no declared capabilities",
            status_code=409,
        )

    req_id = step.get("capability_id")
    if req_id is not None:
        cid = _clean_text(req_id, field="capability_id", min_len=1, max_len=MAX_CAPABILITY_ID_CHARS)
        matched = next((dict(c) for c in caps if str(c.get("capability_id")) == cid), None)
        if matched is None:
            raise _err(
                "CAPABILITY_NOT_SUPPORTED",
                f"object does not support capability {cid!r}",
                status_code=409,
            )
    else:
        has_mode = step.get("mode") is not None
        has_page = step.get("page") is not None or step.get("step_pages") is not None
        has_portions = step.get("portions") is not None
        kind_hints: list[str] = []
        if has_mode:
            kind_hints.append("device")
        if has_page:
            kind_hints.append("readable")
        if has_portions:
            kind_hints.append("consume")
        if len(set(kind_hints)) > 1:
            raise _err(
                "INVALID_FIELDS",
                "conflicting capability parameters without capability_id",
                status_code=400,
            )
        if kind_hints:
            filtered = [dict(c) for c in caps if c.get("kind") == kind_hints[0]]
            if not filtered:
                raise _err(
                    "CAPABILITY_NOT_SUPPORTED",
                    f"object has no {kind_hints[0]} capability",
                    status_code=409,
                )
            if len(filtered) > 1:
                raise _err(
                    "CAPABILITY_AMBIGUOUS",
                    "object has multiple matching capabilities; specify capability_id",
                    status_code=409,
                )
            matched = filtered[0]
        elif len(caps) == 1:
            matched = dict(caps[0])
        else:
            raise _err(
                "CAPABILITY_AMBIGUOUS",
                "object has multiple capabilities; specify capability_id",
                status_code=409,
            )

    allowed = list(matched.get("allowed_actors") or ["subject"])
    if actor_side not in allowed:
        raise _err(
            "FORBIDDEN_ACTOR_SIDE",
            f"{actor_side} is not allowed to use capability {matched.get('capability_id')}",
            status_code=403,
        )
    if matched.get("kind") == "consume" and actor_side != "subject":
        raise _err(
            "FORBIDDEN_ACTOR_SIDE",
            "partner cannot consume food or drink on the subject's behalf",
            status_code=403,
        )
    return matched


def apply_use_object(
    obj: dict[str, Any],
    step: Mapping[str, Any],
    *,
    actor_side: str,
    now_dt: datetime,
    now_text: str,
    consume_executor: Optional[Callable[[], dict[str, Any]]] = None,
    reading_light: Optional[str] = None,
) -> dict[str, Any]:
    """Execute one generic ``USE_OBJECT`` step against a validated object."""
    forbidden_present = sorted(_FORBIDDEN_CALLER_RESULT_KEYS & set(step.keys()))
    if forbidden_present:
        raise _err(
            "INVALID_FIELDS",
            f"caller cannot override result fields: {forbidden_present}",
            status_code=400,
        )

    cap = _select_capability(obj, step, actor_side=actor_side)
    cid = str(cap["capability_id"])
    kind = str(cap["kind"])
    state = ensure_use_state(obj)
    cap_state = state["by_capability"][cid]
    session_spec = cap.get("media_session") if kind == "device" else None
    # A declared media session advances exactly one owner-derived step when the
    # caller names no mode.  The step number is never taken from the request.
    is_session_step = isinstance(session_spec, Mapping) and step.get("mode") is None
    if kind == "device" and not is_session_step:
        target_mode = device_target_mode(cap, cap_state, step.get("mode"))
        stopping = target_mode in (cap.get("stop_modes") or ())
    else:
        target_mode = None
        stopping = False
    if not stopping:
        require_capability_conditions(obj, cap)

    if kind == "consume":
        for bad_key in ("mode", "page", "step_pages"):
            if step.get(bad_key) is not None:
                raise _err(
                    "CAPABILITY_NOT_SUPPORTED",
                    f"consume capability does not accept {bad_key}",
                    status_code=409,
                )
        if consume_executor is None:
            raise _err("INVALID_TARGET", "consume_executor missing", status_code=500)
        receipt = consume_executor()
        cap_state["use_count"] = int(cap_state.get("use_count") or 0) + 1
        cap_state["last_used_at"] = now_text
        receipt["via_capability_id"] = cid
        return receipt

    if kind == "readable":
        if cap.get("requires_light") is True and reading_light not in ("comfortable", "soft_lamp"):
            code = "READING_GLARE" if reading_light == "glare" else "READING_LIGHT_UNAVAILABLE"
            raise _err(code, "先调整此处的光线，再继续阅读。", status_code=409)
        for bad_key in ("mode", "portions"):
            if step.get(bad_key) is not None:
                raise _err(
                    "CAPABILITY_NOT_SUPPORTED",
                    f"readable capability does not accept {bad_key}",
                    status_code=409,
                )
        pages = list(cap.get("pages") or [])
        total_pages = len(pages)
        if total_pages <= 0:
            raise _err(
                "NO_READABLE_CONTENT",
                "this object has no readable page content configured",
                status_code=409,
            )
        cur_page = int(cap_state.get("current_page") or 0)
        if step.get("page") is not None:
            if step.get("step_pages") is not None:
                raise _err("INVALID_FIELDS", "specify either page or step_pages, not both")
            target_page = _clean_int(step.get("page"), field="page", minimum=1, maximum=total_pages)
        else:
            step_pages = int(cap.get("default_step_pages") or 1)
            if step.get("step_pages") is not None:
                step_pages = _clean_int(
                    step.get("step_pages"),
                    field="step_pages",
                    minimum=1,
                    maximum=MAX_STEP_PAGES,
                )
            if cur_page >= total_pages:
                raise _err(
                    "END_OF_READABLE",
                    "already at the last page; pass explicit page to revisit",
                    status_code=409,
                )
            target_page = min(total_pages, cur_page + step_pages)

        page_content = str(pages[target_page - 1])
        cap_state["current_page"] = target_page
        cap_state["total_pages"] = total_pages
        cap_state["last_read_page_content_cn"] = page_content
        cap_state["last_read_at"] = now_text
        cap_state["use_count"] = int(cap_state.get("use_count") or 0) + 1
        return {
            "op": "USE_OBJECT",
            "status": "applied",
            "object_id": obj.get("object_id"),
            "label_cn": obj.get("label_cn"),
            "capability_id": cid,
            "capability_kind": "readable",
            "previous_page": cur_page,
            "current_page": target_page,
            "total_pages": total_pages,
            "page_content_cn": page_content,
            "finished": target_page >= total_pages,
            "at": now_text,
        }

    # kind == "device"
    for bad_key in ("page", "step_pages", "portions"):
        if step.get(bad_key) is not None:
            raise _err(
                "CAPABILITY_NOT_SUPPORTED",
                f"device capability does not accept {bad_key}",
                status_code=409,
            )
    if isinstance(session_spec, Mapping) and step.get("mode") is None:
        target_steps = int(session_spec.get("target_steps") or 0)
        if target_steps <= 0:
            raise _err(
                "CAPABILITY_NOT_SUPPORTED",
                "media session has no configured target",
                status_code=409,
            )
        cur_step = int(cap_state.get("session_step") or 0)
        if cur_step >= target_steps:
            raise _err(
                "SESSION_COMPLETE",
                "this media session has already reached its configured end",
                status_code=409,
            )
        cost = int(session_spec.get("step_cost") or 0)
        res_left = cap_state.get("resource_left")
        if res_left is not None and cost > 0 and int(res_left) < cost:
            raise _err(
                "RESOURCE_EXHAUSTED",
                f"device {cid} has {res_left} left, needs {cost} for the next session step",
                status_code=409,
            )
        new_res_left = (int(res_left) - cost) if res_left is not None else None
        new_step = min(target_steps, cur_step + 1)
        complete = new_step >= target_steps
        cap_state["session_step"] = new_step
        cap_state["session_target_steps"] = target_steps
        cap_state["session_complete"] = complete
        cap_state["session_status"] = "completed" if complete else "in_progress"
        if not cap_state.get("session_started_at"):
            cap_state["session_started_at"] = now_text
        cap_state["session_updated_at"] = now_text
        cap_state["resource_left"] = new_res_left
        cap_state["last_used_at"] = now_text
        cap_state["use_count"] = int(cap_state.get("use_count") or 0) + 1
        step_label = str(session_spec.get("step_label_cn") or "用一下")
        res_label = str(cap.get("resource_name_cn") or "次数")
        if new_res_left is not None:
            note = f"{step_label} {new_step}/{target_steps}，剩余{res_label} {new_res_left}"
        else:
            note = f"{step_label} {new_step}/{target_steps}"
        return {
            "op": "USE_OBJECT",
            "status": "applied",
            "object_id": obj.get("object_id"),
            "label_cn": obj.get("label_cn"),
            "capability_id": cid,
            "capability_kind": "device",
            "session_step": new_step,
            "session_target_steps": target_steps,
            "session_complete": complete,
            "session_status": cap_state["session_status"],
            "resource_cost_applied": cost,
            "resource_left": new_res_left,
            "use_count": int(cap_state["use_count"]),
            "status_note_cn": note,
            "at": now_text,
        }
    modes = list(cap.get("modes") or [])
    if not modes:
        raise _err("CAPABILITY_NOT_SUPPORTED", "device has no declared modes", status_code=409)
    prev_mode = str(cap_state.get("current_mode") or cap.get("initial_mode") or modes[0])
    if target_mode == prev_mode and (cap.get("mode_costs") or cap.get("stop_modes")):
        return {"op":"USE_OBJECT", "status":"applied", "object_id":obj.get("object_id"), "capability_id":cid,
                "capability_kind":"device", "previous_mode":prev_mode, "current_mode":prev_mode,
                "resource_cost_applied":0, "resource_left":cap_state.get("resource_left"),
                "unchanged":True, "status_note_cn":f"已经处于「{prev_mode}」，没有重复消耗或重新计时。", "at":now_text}

    cd_iso = cap_state.get("cooldown_until_iso")
    cd_dt = _parse_iso(cd_iso)
    if not stopping and cd_dt is not None and now_dt < cd_dt:
        raise _err(
            "COOLDOWN_ACTIVE",
            f"device {cid} is cooling down until {cd_iso}",
            status_code=409,
        )

    cost = device_mode_cost(cap, target_mode)
    res_left = cap_state.get("resource_left")
    if res_left is not None:
        if int(res_left) < cost:
            raise _err(
                "RESOURCE_EXHAUSTED",
                f"device {cid} has {res_left} left, needs {cost}",
                status_code=409,
            )
        new_res_left: Optional[int] = int(res_left) - cost
    else:
        new_res_left = None

    cooldown_minutes = int(cap.get("cooldown_minutes") or 0)
    next_cd_iso: Optional[str] = cd_iso if stopping else None
    if not stopping and cooldown_minutes > 0:
        next_cd_iso = _format_iso(now_dt + timedelta(minutes=cooldown_minutes))

    cap_state["current_mode"] = target_mode
    if cap.get("mode_timeouts"):
        cap_state["mode_started_at"] = now_text
        for key in ("last_auto_transition_at", "last_auto_transition_from", "last_auto_transition_to"):
            cap_state.pop(key, None)
    cap_state["resource_left"] = new_res_left
    cap_state["cooldown_until_iso"] = next_cd_iso
    cap_state["last_used_at"] = now_text
    cap_state["use_count"] = int(cap_state.get("use_count") or 0) + 1

    res_label = str(cap.get("resource_name_cn") or "次数")
    if new_res_left is not None:
        status_note = f"状态已切换为「{target_mode}」，剩余{res_label} {new_res_left}"
    else:
        status_note = f"状态已切换为「{target_mode}」"

    return {
        "op": "USE_OBJECT",
        "status": "applied",
        "object_id": obj.get("object_id"),
        "label_cn": obj.get("label_cn"),
        "capability_id": cid,
        "capability_kind": "device",
        "previous_mode": prev_mode,
        "current_mode": target_mode,
        "resource_cost_applied": cost,
        "resource_left": new_res_left,
        "cooldown_until_iso": next_cd_iso,
        "use_count": int(cap_state["use_count"]),
        "status_note_cn": status_note,
        "at": now_text,
    }


def discover_use_profile_opportunities(
    objects: Mapping[str, Mapping[str, Any]],
    *,
    actor_side: str = "subject",
    now_dt: datetime,
    body_needs: Optional[Mapping[str, float]] = None,
    body_warmth: Optional[float] = None,
    is_scalding_fn: Optional[Callable[[Mapping[str, Any]], bool]] = None,
    max_items: int = 2,
) -> list[dict[str, Any]]:
    """Discover bounded, zero-write everyday opportunities from declarative ``use_profile``.

    Never branches on item names or IDs.  Respects real Body need gates for
    ``consume`` (no blind eating without real need), finite-page completion for
    ``readable``, cooldown/resource/re-offer spacing for ``device``, and
    ``allowed_actors`` boundaries.
    """
    limit = max(0, int(max_items))
    if actor_side not in ACTOR_ROLES or limit == 0:
        return []

    warmth_val = float(body_warmth) if isinstance(body_warmth, (int, float)) and not isinstance(body_warmth, bool) else 0.5
    candidates: list[tuple[tuple[Any, ...], dict[str, Any]]] = []

    for oid in sorted(objects):
        obj = objects.get(oid)
        if not isinstance(obj, Mapping):
            continue
        if obj.get("consumed") or obj.get("discarded") or obj.get("returned_out"):
            continue
        profile = obj.get("use_profile")
        if not isinstance(profile, Mapping):
            continue
        caps = profile.get("capabilities")
        if not isinstance(caps, Sequence) or isinstance(caps, (str, bytes)):
            continue

        raw_state = obj.get("use_state") if isinstance(obj.get("use_state"), Mapping) else {}
        by_cap = raw_state.get("by_capability") if isinstance(raw_state.get("by_capability"), Mapping) else {}
        label = str(obj.get("label_cn") or oid).strip() or oid

        for cap in caps:
            if not isinstance(cap, Mapping):
                continue
            cid = str(cap.get("capability_id") or "").strip()
            kind = str(cap.get("kind") or "").strip().lower()
            if not cid or kind not in CAPABILITY_KINDS:
                continue
            allowed = list(cap.get("allowed_actors") or ["subject"])
            if actor_side not in allowed:
                continue
            condition_ok = capability_availability(obj, cap)["available"]
            if not condition_ok and not (kind == "device" and cap.get("stop_modes")):
                continue
            st = by_cap.get(cid) if isinstance(by_cap.get(cid), Mapping) else {}

            if kind == "consume":
                if actor_side != "subject":
                    continue
                item_kind = str(obj.get("item_kind") or "")
                if item_kind not in ("prepared_food", "drink", "ingredient"):
                    continue
                if str(obj.get("freshness") or "") == "spoiled":
                    continue
                if str(obj.get("cook_state") or "none") == "raw" and (
                    item_kind == "prepared_food" or bool(obj.get("requires_cooking"))
                ):
                    continue
                portions_left = obj.get("portions_left")
                if not isinstance(portions_left, int) or isinstance(portions_left, bool):
                    portions_left = 1
                if portions_left <= 0:
                    continue
                if callable(is_scalding_fn) and is_scalding_fn(obj):
                    continue
                sc_dt = _parse_iso(obj.get("scalding_until_iso"))
                if sc_dt is not None and now_dt < sc_dt:
                    continue
                # Real occupancy first: a drink sitting in a container that also
                # holds incompatible solids cannot be taken in, so it is never
                # offered as a ready choice (the same rule blocks execution).
                if content_use_block(objects, obj) is not None:
                    continue

                if not isinstance(body_needs, Mapping):
                    continue
                need_effects, warmth_eff = resolve_consume_need_effects(obj, portions=1)
                matched_need_max = max(
                    (
                        float(body_needs.get(nk) or 0.0)
                        for nk, eff in need_effects.items()
                        if float(eff or 0.0) > 0.0
                    ),
                    default=0.0,
                )
                thermal_need = (
                    (warmth_eff == "warming" and warmth_val <= 0.35)
                    or (warmth_eff == "cooling" and warmth_val >= 0.75)
                )
                if matched_need_max < CONSUME_NEED_MIN_LEVEL and not thermal_need:
                    continue

                cap_label = str(cap.get("label_cn") or ("喝一口" if item_kind == "drink" else "吃一份")).strip()
                last_used = str(st.get("last_used_at") or "")
                candidates.append((
                    (0, -round(matched_need_max, 4), last_used, oid, cid),
                    {
                        "object_id": oid,
                        "capability_id": cid,
                        "capability_kind": "consume",
                        "target_ref": f"v08_matter:use:{oid}:{cid}",
                        "title_hint": f"手边有「{label}」，可以{cap_label}"[:120],
                        "availability_basis": "MATTER_USE_PROFILE_CONSUME",
                        "open_act_payload": {
                            "intent_cn": f"取用一份「{label}」"[:120],
                            "steps": [{
                                "op": "USE_OBJECT",
                                "object_id": oid,
                                "capability_id": cid,
                                "portions": 1,
                            }],
                        },
                    },
                ))

            elif kind == "readable":
                if cap.get("requires_light") is True and obj.get("_reading_light") not in ("comfortable", "soft_lamp"):
                    continue
                pages = cap.get("pages")
                if not isinstance(pages, Sequence) or isinstance(pages, (str, bytes)) or len(pages) <= 0:
                    continue
                total_pages = len(pages)
                cur_page = int(st.get("current_page") or 0)
                if cur_page >= total_pages:
                    continue
                last_read_dt = _parse_iso(st.get("last_read_at"))
                if last_read_dt is not None and now_dt < (
                    last_read_dt + timedelta(minutes=DEFAULT_READABLE_REOFFER_MINUTES)
                ):
                    continue
                step_pages = int(cap.get("default_step_pages") or 1)
                cap_label = str(cap.get("label_cn") or "翻一页").strip()
                last_read = str(st.get("last_read_at") or "")
                candidates.append((
                    (1, 0.0, last_read, oid, cid),
                    {
                        "object_id": oid,
                        "capability_id": cid,
                        "capability_kind": "readable",
                        "target_ref": f"v08_matter:use:{oid}:{cid}",
                        "title_hint": f"桌边摆着「{label}」，可以{cap_label}（第 {cur_page + 1}/{total_pages} 页）"[:120],
                        "availability_basis": "MATTER_USE_PROFILE_READABLE",
                        "open_act_payload": {
                            "intent_cn": f"翻阅「{label}」"[:120],
                            "steps": [{
                                "op": "USE_OBJECT",
                                "object_id": oid,
                                "capability_id": cid,
                                "step_pages": step_pages,
                            }],
                        },
                    },
                ))

            elif isinstance(cap.get("media_session"), Mapping):
                # A bounded media session: offer exactly the next owner-derived step
                # until the configured target is really reached.  A completed session
                # is never offered again, and no mode is flipped by discovery.
                session_spec = cap["media_session"]
                target_steps = int(session_spec.get("target_steps") or 0)
                cur_step = int(st.get("session_step") or 0)
                if target_steps <= 0 or cur_step >= target_steps:
                    continue
                cost = int(session_spec.get("step_cost") or 0)
                res_left = st.get("resource_left")
                if res_left is not None and cost > 0 and int(res_left) < cost:
                    continue
                step_label = str(session_spec.get("step_label_cn") or "用一下").strip()
                last_used = str(st.get("last_used_at") or "")
                candidates.append((
                    (2, 0.0, last_used, oid, cid),
                    {
                        "object_id": oid,
                        "capability_id": cid,
                        "capability_kind": "device",
                        "media_session": True,
                        "media_session_target_steps": target_steps,
                        "target_ref": f"v08_matter:use:{oid}:{cid}",
                        "title_hint": (
                            f"手边有「{label}」，可以{step_label}"
                            f"（第 {cur_step + 1}/{target_steps} 段）"
                        )[:120],
                        "availability_basis": "MATTER_USE_PROFILE_MEDIA_SESSION",
                        "open_act_payload": {
                            "intent_cn": f"用「{label}」{step_label}"[:120],
                            "media_session_target_steps": target_steps,
                            "steps": [{
                                "op": "USE_OBJECT",
                                "object_id": oid,
                                "capability_id": cid,
                            }],
                        },
                    },
                ))

            else:  # device
                modes = list(cap.get("modes") or [])
                if not modes:
                    continue
                cur_mode = str(st.get("current_mode") or cap.get("initial_mode") or modes[0])
                next_mode = device_target_mode(cap, st)
                stopping = next_mode in (cap.get("stop_modes") or ())
                if not condition_ok and not stopping:
                    continue
                cd_dt = _parse_iso(st.get("cooldown_until_iso"))
                if not stopping and cd_dt is not None and now_dt < cd_dt:
                    continue
                cost = device_mode_cost(cap, next_mode)
                res_left = st.get("resource_left")
                if res_left is not None and int(res_left) < cost:
                    continue
                cd_mins = int(cap.get("cooldown_minutes") or 0)
                use_count = int(st.get("use_count") or 0)
                if len(modes) <= 1 and res_left is None and cd_mins <= 0 and use_count >= 1:
                    continue
                if cd_mins <= 0:
                    last_used_dt = _parse_iso(st.get("last_used_at"))
                    if last_used_dt is not None and now_dt < (
                        last_used_dt + timedelta(minutes=DEFAULT_DEVICE_REOFFER_MINUTES)
                    ):
                        continue

                cap_label = str(cap.get("label_cn") or "拨一下档位").strip()
                last_used = str(st.get("last_used_at") or "")
                candidates.append((
                    (2, 0.0, last_used, oid, cid),
                    {
                        "object_id": oid,
                        "capability_id": cid,
                        "capability_kind": "device",
                        "target_ref": f"v08_matter:use:{oid}:{cid}",
                        "title_hint": f"手边有「{label}」，可以{cap_label}（切到 {next_mode}）"[:120],
                        "availability_basis": "MATTER_USE_PROFILE_DEVICE",
                        "open_act_payload": {
                            "intent_cn": f"使用「{label}」切到「{next_mode}」"[:120],
                            "steps": [{
                                "op": "USE_OBJECT",
                                "object_id": oid,
                                "capability_id": cid,
                                "mode": next_mode,
                            }],
                        },
                    },
                ))

    # The same finite pools can supply a recovery opportunity. This proposes a
    # real transfer; it does not replenish anything during discovery.
    try:
        from components.world.scripts.v08_object_resources import discover_transfers
    except ImportError:
        from v08_object_resources import discover_transfers
    for row in discover_transfers(objects, actor_side):
        candidates.append(((2, -1.0, "", row["object_id"], row["capability_id"]), row))
    candidates.sort(key=lambda item: item[0])
    out: list[dict[str, Any]] = []
    seen_objects: set[str] = set()
    # Keep object diversity first within the bounded slot budget.
    for _key, row in candidates:
        oid = str(row["object_id"])
        if oid in seen_objects:
            continue
        seen_objects.add(oid)
        out.append(row)
        if len(out) >= limit:
            return out
    for _key, row in candidates:
        if row in out:
            continue
        out.append(row)
        if len(out) >= limit:
            break
    return out


__all__ = [
    "ACTOR_ROLES",
    "CAPABILITY_KINDS",
    "CONSUME_NEED_MIN_LEVEL",
    "DEFAULT_DEVICE_REOFFER_MINUTES",
    "DEFAULT_READABLE_REOFFER_MINUTES",
    "EDIBLE_CONTENT_KINDS",
    "EXTERIOR_PLACEMENT_RELATIONS",
    "GeneralUseValidationError",
    "MAX_CAPABILITIES_PER_OBJECT",
    "MAX_COOLDOWN_MINUTES",
    "MAX_MODES_COUNT",
    "MAX_PAGES_COUNT",
    "MAX_PAGE_CHARS",
    "MAX_RESOURCE_COST",
    "MAX_RESOURCE_VALUE",
    "MAX_SESSION_STEPS",
    "MAX_STEP_PAGES",
    "MEDIA_SESSION_KEYS",
    "MEDIA_SESSION_STATUSES",
    "NEED_KEYS",
    "WARMTH_EFFECTS",
    "apply_use_object",
    "container_content_report",
    "content_use_block",
    "declares_readable_capability",
    "discover_use_profile_opportunities",
    "ensure_use_state",
    "initial_use_state",
    "normalize_use_profile",
    "project_use_profile_and_state",
    "readable_page_position",
    "resolve_consume_need_effects",
]
