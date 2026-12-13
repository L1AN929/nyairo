"""Pure, local illumination from declared modes and current physical placement.

No clock, journal, mutations, names-as-capabilities or continuous battery simulation.
An opaque parent confines its light to its contents. The caller supplies only the
objects visible to the relevant actor; this helper returns no source identities.
"""
from collections.abc import Mapping
from typing import Any


def lighting_at_objects(objects: Mapping[str, Mapping[str, Any]], zones: Mapping[str, Any],
                        ambient_by_zone: Mapping[str, str]) -> dict[str, str]:
    def compartment(obj):
        parent = obj.get("parent_id")
        seen = set()
        for _ in range(8):
            if parent in zones:
                return ("zone", parent)
            if not parent or parent in seen:
                return None
            seen.add(parent)
            container = objects.get(parent)
            if not isinstance(container, Mapping):
                return None
            if container.get("open_state") in ("closed", "sealed"):
                return ("closed", parent)
            parent = container.get("parent_id")
        return None

    placements = {oid: compartment(obj) for oid, obj in objects.items()}
    emissions: dict[tuple, set[str]] = {}
    for oid, obj in objects.items():
        where = placements[oid]
        if where is None:
            continue
        caps = (obj.get("use_profile") or {}).get("capabilities") or []
        states = (obj.get("use_state") or {}).get("by_capability") or {}
        for cap in caps:
            if not isinstance(cap, Mapping) or cap.get("kind") != "device":
                continue
            current = states.get(cap.get("capability_id")) or {}
            mode = current.get("current_mode") or cap.get("initial_mode")
            light = (cap.get("mode_light") or {}).get(mode)
            # Remaining resource counts mode-change actions, not running energy.
            if light in ("soft", "bright", "glare"):
                emissions.setdefault(where, set()).add(light)
    result = {}
    for oid, where in placements.items():
        base = (ambient_by_zone.get(where[1], "unknown") if where and where[0] == "zone"
                else "dim" if where else "unknown")
        lights = emissions.get(where, set()) if where else set()
        if base == "glare" or "glare" in lights:
            result[oid] = "glare"
        elif "bright" in lights or base == "comfortable":
            result[oid] = "comfortable"
        elif "soft" in lights or base == "soft_lamp":
            result[oid] = "soft_lamp"
        else:
            result[oid] = base
    return result
