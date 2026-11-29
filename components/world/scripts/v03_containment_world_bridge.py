#!/usr/bin/env python3
"""Ch.31 nested containers -> World object substrate (v0.3 containment bridge).

What this module is
-------------------
The phone/Life containment owner (``stance_containment_view`` and
``life_attention_stance_containment``) models containers and the small items inside
them -- including *nested* containers ("a cup used as a pen holder, standing in a
tray").  The World owner keeps the physical object substrate under
``<world_home>/state`` (or ``<day_root>/world`` in the flat layout).  This module is
the deterministic projection between the two:

* ``sync_containment_to_world_substrate`` writes one atomic
  ``world_containment_projection.json`` that resolves the *effective location* of
  every container and every nested item recursively.  Moving a parent container
  therefore updates the location of every child and grandchild in the same commit;
* ``check_nested_item_reachability`` is a pure read-only traversal that answers
  "can the subject actually take this item out?" -- a closed (or locked) ancestor
  container blocks it with ``CONTAINER_CLOSED`` / ``CONTAINER_LOCKED``, and a
  corrupted container graph is reported with ``CONTAINER_CYCLE_DETECTED`` instead
  of looping forever.

Hard invariants
---------------
* 100% zero write when no world substrate directory exists (no directory, no lock,
  no projection file is created);
* all writes go through ``state_tx_guard`` (exclusive lock + tempfile/fsync/replace);
* pure stdlib, no model calls, no randomness, no background threads.
"""
from __future__ import annotations

import copy
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Optional

HERE = Path(__file__).resolve().parent
_REPO_ROOT = HERE.parents[2]
_LIFE_SCRIPTS = _REPO_ROOT / "components" / "life" / "scripts"
for _path in (str(_LIFE_SCRIPTS), str(_REPO_ROOT), str(HERE)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

try:  # package import
    from components.life.scripts import state_tx_guard as _tx  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover - flat import fallback
    import state_tx_guard as _tx  # type: ignore[no-redef]

PROJECTION_SCHEMA = "world.v03.containment.projection.v1"
PROJECTION_FILENAME = "world_containment_projection.json"

OPEN_CONTAINER_STATES: tuple[str, ...] = ("open_top", "open")
CLOSED_CONTAINER_STATES: tuple[str, ...] = ("closed", "locked")

REASON_CONTAINER_CLOSED = "CONTAINER_CLOSED"
REASON_CONTAINER_LOCKED = "CONTAINER_LOCKED"
REASON_CONTAINER_CYCLE = "CONTAINER_CYCLE_DETECTED"
REASON_ITEM_NOT_FOUND = "ITEM_NOT_FOUND"
REASON_UNKNOWN_CONTAINER = "CONTAINER_NOT_FOUND"


def _now_iso_default() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


# ---------------------------------------------------------------------------------------------
# World substrate resolution (read-only)
# ---------------------------------------------------------------------------------------------


def resolve_world_state_dir(day_root: Path | str) -> Optional[Path]:
    """Resolve the World state directory, or ``None`` when no substrate exists.

    ``<day_root>/one-day/world-home`` is the managed layout (state lives under
    ``.../state``); ``<day_root>/world`` is the flat layout (state lives directly in
    it).  Nothing is created here.
    """

    root = Path(day_root)
    world_home = root / "one-day" / "world-home"
    if world_home.is_dir() and not world_home.is_symlink():
        return world_home / "state"
    flat_world = root / "world"
    if flat_world.is_dir() and not flat_world.is_symlink():
        return flat_world
    loose_home = root / "world-home"
    if loose_home.is_dir() and not loose_home.is_symlink():
        return loose_home / "state"
    return None


# ---------------------------------------------------------------------------------------------
# State shape normalisation
# ---------------------------------------------------------------------------------------------


def _containment_domain(containment_state: Mapping[str, Any]) -> Mapping[str, Any]:
    domain = containment_state.get("containment_domain")
    if isinstance(domain, Mapping):
        return domain
    return containment_state


def _containers_and_items(
    containment_state: Mapping[str, Any],
) -> tuple[list[Mapping[str, Any]], list[Mapping[str, Any]], Optional[str]]:
    domain = _containment_domain(containment_state)
    containers = domain.get("containers")
    items = domain.get("items")
    if not isinstance(containers, list) or not isinstance(items, list):
        return [], [], "CONTAINMENT_STATE_INVALID"
    subject_place = domain.get("subject_place_id")
    return (
        [c for c in containers if isinstance(c, Mapping)],
        [i for i in items if isinstance(i, Mapping)],
        str(subject_place) if subject_place else None,
    )


def _container_index(
    containers: list[Mapping[str, Any]],
) -> dict[str, Mapping[str, Any]]:
    by_id: dict[str, Mapping[str, Any]] = {}
    for container in containers:
        cid = container.get("container_id")
        if isinstance(cid, str) and cid and cid not in by_id:
            by_id[cid] = container
    return by_id


def _safe_ancestor_chain(
    cid: str, by_id: Mapping[str, Mapping[str, Any]]
) -> tuple[list[str], Optional[str]]:
    """``[root, ..., cid]`` and the cycle entry point (or ``None``).  Never raises."""

    chain: list[str] = []
    visited: set[str] = set()
    current: Optional[str] = cid
    while current is not None:
        if current in visited:
            return chain, current
        if current not in by_id:
            return chain, None
        visited.add(current)
        chain.append(current)
        parent = by_id[current].get("parent_container_id")
        current = str(parent) if parent not in (None, "") else None
    chain.reverse()
    return chain, None


def _container_open(container: Mapping[str, Any]) -> bool:
    state = container.get("open_state")
    if state is None:
        opened = container.get("open")
        if isinstance(opened, bool):
            return opened
        return True
    return str(state) in OPEN_CONTAINER_STATES


def _effective_location(
    cid: str,
    by_id: Mapping[str, Mapping[str, Any]],
) -> tuple[Optional[str], list[str], Optional[str]]:
    chain, cycle = _safe_ancestor_chain(cid, by_id)
    if not chain:
        return None, [], cycle
    root_cid = chain[0]
    place = by_id[root_cid].get("place_id")
    return (str(place) if place else None), chain, cycle


def _reachability_for_chain(
    chain: list[str], by_id: Mapping[str, Mapping[str, Any]]
) -> tuple[bool, Optional[str], Optional[str]]:
    """``(reachable, reason_code, blocked_by_container_id)`` walking item -> root."""

    for check_id in reversed(chain):
        container = by_id.get(check_id)
        if container is None:
            return False, REASON_UNKNOWN_CONTAINER, check_id
        if _container_open(container):
            continue
        state = str(container.get("open_state") or "")
        if state == "locked":
            return False, REASON_CONTAINER_LOCKED, check_id
        return False, REASON_CONTAINER_CLOSED, check_id
    return True, None, None


# ---------------------------------------------------------------------------------------------
# Read-only reachability
# ---------------------------------------------------------------------------------------------


def check_nested_item_reachability(
    containment_state: Mapping[str, Any], item_id: str
) -> dict[str, Any]:
    """Can the subject take ``item_id`` out right now?  Pure read, safe on cycles."""

    containers, items, subject_place = _containers_and_items(containment_state)
    if not isinstance(item_id, str) or not item_id:
        return {
            "reachable": False,
            "reason_code": REASON_ITEM_NOT_FOUND,
            "item_id": item_id,
            "blocked_by_container_id": None,
            "ancestor_chain": [],
            "effective_location": None,
            "cycle_detected": False,
        }
    item = next((i for i in items if i.get("item_id") == item_id), None)
    if item is None:
        return {
            "reachable": False,
            "reason_code": REASON_ITEM_NOT_FOUND,
            "item_id": item_id,
            "blocked_by_container_id": None,
            "ancestor_chain": [],
            "effective_location": None,
            "cycle_detected": False,
        }

    by_id = _container_index(containers)
    placement = str(item.get("placement_kind") or "surface")
    parent = item.get("parent_container_id")

    if placement == "hand":
        return {
            "reachable": True,
            "reason_code": None,
            "item_id": item_id,
            "blocked_by_container_id": None,
            "ancestor_chain": [],
            "effective_location": item.get("place_id") or subject_place,
            "placement_kind": placement,
            "held_in_hand": item.get("held_in_hand"),
            "cycle_detected": False,
        }

    if placement == "container" and parent is not None:
        parent_cid = str(parent)
        if parent_cid not in by_id:
            return {
                "reachable": False,
                "reason_code": REASON_UNKNOWN_CONTAINER,
                "item_id": item_id,
                "blocked_by_container_id": parent_cid,
                "ancestor_chain": [],
                "effective_location": None,
                "placement_kind": placement,
                "cycle_detected": False,
            }
        chain, cycle = _safe_ancestor_chain(parent_cid, by_id)
        effective, _, _ = _effective_location(parent_cid, by_id)
        if cycle is not None:
            return {
                "reachable": False,
                "reason_code": REASON_CONTAINER_CYCLE,
                "item_id": item_id,
                "blocked_by_container_id": cycle,
                "ancestor_chain": chain,
                "effective_location": effective,
                "placement_kind": placement,
                "cycle_detected": True,
            }
        reachable, reason, blocked_by = _reachability_for_chain(chain, by_id)
        return {
            "reachable": reachable,
            "reason_code": reason,
            "item_id": item_id,
            "blocked_by_container_id": blocked_by,
            "ancestor_chain": chain,
            "effective_location": effective,
            "placement_kind": placement,
            "cycle_detected": False,
        }

    return {
        "reachable": True,
        "reason_code": None,
        "item_id": item_id,
        "blocked_by_container_id": None,
        "ancestor_chain": [],
        "effective_location": item.get("place_id") or subject_place,
        "placement_kind": placement,
        "cycle_detected": False,
    }


# ---------------------------------------------------------------------------------------------
# Projection builder
# ---------------------------------------------------------------------------------------------


def build_world_containment_projection(
    containment_state: Mapping[str, Any],
    *,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Build (but do not write) the deterministic world containment projection."""

    resolved_now = str(now_iso).strip() if now_iso else _now_iso_default()
    containers, items, subject_place = _containers_and_items(containment_state)
    by_id = _container_index(containers)

    child_containers: dict[str, list[str]] = {cid: [] for cid in by_id}
    for cid, container in by_id.items():
        parent = container.get("parent_container_id")
        if parent is not None and str(parent) in child_containers and str(parent) != cid:
            child_containers[str(parent)].append(cid)
    for cid in child_containers:
        child_containers[cid].sort()

    child_items: dict[str, list[str]] = {cid: [] for cid in by_id}
    for item in items:
        parent = item.get("parent_container_id")
        if item.get("placement_kind") == "container" and parent is not None:
            if str(parent) in child_items:
                child_items[str(parent)].append(str(item.get("item_id")))

    projected_containers: dict[str, dict[str, Any]] = {}
    zones: dict[str, list[str]] = {}
    cycles: dict[str, str] = {}
    for cid in sorted(by_id):
        container = by_id[cid]
        chain, cycle = _safe_ancestor_chain(cid, by_id)
        effective, _, _ = _effective_location(cid, by_id)
        if cycle is not None:
            cycles[cid] = cycle
            effective = str(container.get("place_id") or "") or None
        opened = _container_open(container)
        projected_containers[cid] = {
            "container_id": cid,
            "label": container.get("label"),
            "place_id": container.get("place_id"),
            "room_id": container.get("room_id"),
            "parent_container_id": container.get("parent_container_id"),
            "ancestor_chain": chain,
            "depth": max(len(chain) - 1, 0),
            "effective_location": effective,
            "open_state": container.get("open_state"),
            "open": opened,
            "portable": bool(container.get("portable", True)),
            "capacity": container.get("capacity"),
            "child_container_ids": list(child_containers.get(cid, [])),
            "child_item_ids": list(child_items.get(cid, [])),
            "cycle_detected": cycle is not None,
        }
        if effective:
            zones.setdefault(effective, []).append(cid)

    projected_items: dict[str, dict[str, Any]] = {}
    for item in items:
        item_id = item.get("item_id")
        if not isinstance(item_id, str) or not item_id:
            continue
        placement = str(item.get("placement_kind") or "surface")
        parent = item.get("parent_container_id")
        chain: list[str] = []
        effective = item.get("place_id") or subject_place
        reachable = True
        reason: Optional[str] = None
        blocked_by: Optional[str] = None
        cycle_here = False
        if placement == "container" and parent is not None and str(parent) in by_id:
            chain, cycle = _safe_ancestor_chain(str(parent), by_id)
            effective, _, _ = _effective_location(str(parent), by_id)
            if cycle is not None:
                reachable, reason, blocked_by, cycle_here = (
                    False,
                    REASON_CONTAINER_CYCLE,
                    cycle,
                    True,
                )
            else:
                reachable, reason, blocked_by = _reachability_for_chain(chain, by_id)
        elif placement == "hand":
            effective = item.get("place_id") or subject_place
        projected_items[item_id] = {
            "item_id": item_id,
            "label": item.get("label"),
            "item_class": item.get("item_class"),
            "placement_kind": placement,
            "parent_container_id": parent,
            "ancestor_chain": chain,
            "effective_location": effective,
            "reachable": reachable,
            "unreachable_reason": reason,
            "blocked_by_container_id": blocked_by,
            "cycle_detected": cycle_here,
        }

    for zone in zones:
        zones[zone].sort()

    return {
        "schema": PROJECTION_SCHEMA,
        "generated_at": resolved_now,
        "read_only_source": True,
        "subject_place_id": subject_place,
        "container_count": len(projected_containers),
        "item_count": len(projected_items),
        "nested_container_count": sum(
            1 for c in projected_containers.values() if c["parent_container_id"] is not None
        ),
        "containers": projected_containers,
        "items": projected_items,
        "zones": {zone: zones[zone] for zone in sorted(zones)},
        "cycles": copy.deepcopy(cycles),
        "atomic_parent_move_propagates": True,
    }


# ---------------------------------------------------------------------------------------------
# Write path
# ---------------------------------------------------------------------------------------------


def sync_containment_to_world_substrate(
    day_root: Path | str,
    containment_state: Mapping[str, Any],
    *,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Project the containment state into the World substrate, atomically.

    Returns ``{"ok": True, "written": False, "reason_code": "WORLD_SUBSTRATE_ABSENT"}``
    without touching the filesystem when no World directory exists.
    """

    world_state_dir = resolve_world_state_dir(day_root)
    if world_state_dir is None:
        return {
            "ok": True,
            "written": False,
            "reason_code": "WORLD_SUBSTRATE_ABSENT",
            "projection_path": None,
            "zero_write": True,
            "container_count": 0,
            "item_count": 0,
        }
    if not isinstance(containment_state, Mapping):
        return {
            "ok": False,
            "written": False,
            "reason_code": "CONTAINMENT_STATE_INVALID",
            "projection_path": None,
            "zero_write": True,
        }
    projection = build_world_containment_projection(
        containment_state, now_iso=now_iso
    )
    projection_path = world_state_dir / PROJECTION_FILENAME
    with _tx.state_file_lock(projection_path):
        _tx.atomic_write_json(projection_path, projection)
    return {
        "ok": True,
        "written": True,
        "reason_code": None,
        "projection_path": str(projection_path),
        "zero_write": False,
        "container_count": projection["container_count"],
        "item_count": projection["item_count"],
        "nested_container_count": projection["nested_container_count"],
        "cycle_count": len(projection["cycles"]),
    }


__all__ = [
    "CLOSED_CONTAINER_STATES",
    "OPEN_CONTAINER_STATES",
    "PROJECTION_FILENAME",
    "PROJECTION_SCHEMA",
    "REASON_CONTAINER_CLOSED",
    "REASON_CONTAINER_CYCLE",
    "REASON_CONTAINER_LOCKED",
    "REASON_ITEM_NOT_FOUND",
    "build_world_containment_projection",
    "check_nested_item_reachability",
    "resolve_world_state_dir",
    "sync_containment_to_world_substrate",
]
