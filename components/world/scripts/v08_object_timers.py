"""One bounded mode timeout per real activation; no autonomous activity claims."""
from collections.abc import Mapping
from datetime import datetime, timedelta
from typing import Any


def _time(value: Any):
    if not isinstance(value, str):
        return None
    try:
        result = datetime.fromisoformat(value)
        return result if result.tzinfo is not None else None
    except ValueError:
        return None


def timer_projection(cap: Mapping[str, Any], state: Mapping[str, Any], now: datetime | None = None) -> dict[str, Any]:
    mode = state.get("current_mode") or cap.get("initial_mode")
    rule = (cap.get("mode_timeouts") or {}).get(mode)
    if not rule:
        out = {"timer_status": "inactive"}
        if state.get("last_auto_transition_at"):
            out["last_auto_transition_at"] = state["last_auto_transition_at"]
            out["last_auto_transition_from"] = state.get("last_auto_transition_from")
            out["last_auto_transition_to"] = state.get("last_auto_transition_to")
        return out
    started = _time(state.get("mode_started_at"))
    if started is None:
        return {"timer_status": "unknown"}
    deadline = started + timedelta(minutes=rule["minutes"])
    return {"timer_status": "due" if now and now >= deadline else "running",
            "mode_deadline_at": deadline.isoformat(timespec="seconds"), "timer_next_mode": rule["next_mode"]}


def settle_object_timers(obj: dict[str, Any], now: datetime) -> bool:
    caps = (obj.get("use_profile") or {}).get("capabilities") or ()
    states = (obj.get("use_state") or {}).get("by_capability") or {}
    changed = False
    for cap in caps:
        if not isinstance(cap, Mapping) or cap.get("kind") != "device" or not cap.get("mode_timeouts"):
            continue
        state = states.get(cap.get("capability_id"))
        if not isinstance(state, dict):
            continue
        projection = timer_projection(cap, state, now)
        if projection["timer_status"] != "due":
            continue
        old_mode = state.get("current_mode")
        state["current_mode"] = projection["timer_next_mode"]
        state["mode_started_at"] = projection["mode_deadline_at"]
        state["last_auto_transition_at"] = projection["mode_deadline_at"]
        state["last_auto_transition_from"] = old_mode
        state["last_auto_transition_to"] = projection["timer_next_mode"]
        changed = True
    return changed
