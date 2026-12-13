#!/usr/bin/env python3
"""v04 place booklet: a zero-write adapter for the walk-route note path.

The place booklet already carries firsthand impressions for the neighborhood's real
places.  A saved walk's stops use World place ids (``street_1``), the booklet uses v04
place ids (``street_corner``), so the two can only be joined through the explicit
``CANONICAL_LOCATION_BRIDGE`` -- never a Chinese name or a look-alike id.  If there is
no declared correspondence, ``walk_stop_correspondence`` returns ``None`` and the caller
must not link the two worlds.

This module is deliberately read-only: it calls
``v04_neighborhood_living.load_state_readonly`` and never saves, mutates or creates any
world file.  It does not read the current weather; the booklet entry's own
``recorded_at`` is the only time fact it exposes.
"""

from __future__ import annotations

from pathlib import Path
import sys
from typing import Any, Mapping, Optional

try:  # package import (tests / phone service import ``components.phone``)
    from ..world.scripts import instance_paths as _instance_paths
    from ..world.scripts import v04_neighborhood_living as _v04
except ImportError:  # pragma: no cover - flat import fallback (components/world/scripts)
    _WORLD_SCRIPTS = Path(__file__).resolve().parents[1] / "world" / "scripts"
    if str(_WORLD_SCRIPTS) not in sys.path:
        sys.path.insert(0, str(_WORLD_SCRIPTS))
    import instance_paths as _instance_paths  # type: ignore[no-redef]
    import v04_neighborhood_living as _v04  # type: ignore[no-redef]


def walk_stop_correspondence(world_place_id: Any) -> Optional[dict[str, str]]:
    """Return the declared v04/v05 correspondence for one route stop, or ``None``.

    ``None`` is the honest answer for an unmapped stop and for anything that resolves
    to the home spot (a route stop must be a real outdoor leg).  Callers must not fall
    back to fuzzy matching when this returns ``None``.
    """

    place = str(world_place_id or "").strip()
    if not place:
        return None
    bridge = getattr(_instance_paths, "CANONICAL_LOCATION_BRIDGE", None)
    entry = bridge.get(place) if isinstance(bridge, Mapping) else None
    if not isinstance(entry, Mapping):
        return None
    v04_place_id = str(entry.get("v04_place_id") or "").strip()
    v05_spot_id = str(entry.get("v05_spot_id") or "").strip()
    if not v04_place_id or not v05_spot_id or v05_spot_id == "home":
        return None
    return {
        "world_place_id": place,
        "v04_place_id": v04_place_id,
        "v05_spot_id": v05_spot_id,
    }


def read_place_booklet_entries(root: Path | str) -> tuple[dict[str, dict[str, Any]], Optional[str]]:
    """Read the current booklet entries with zero writes; fail open to ``{}``.

    A missing neighborhood state, a corrupt file or a version the adapter does not
    understand all mean "there is no reusable firsthand entry".  Nothing is created and
    no error is written to disk.
    """

    try:
        state, exists = _v04.load_state_readonly(root)
    except Exception as exc:  # noqa: BLE001 - a read-only link must never break the walk
        return {}, f"PLACE_BOOKLET_UNAVAILABLE:{type(exc).__name__}"
    if not exists or not isinstance(state, Mapping):
        return {}, None
    public_life = state.get("public_life")
    booklet = public_life.get("place_booklet") if isinstance(public_life, Mapping) else None
    raw_entries = booklet.get("entries") if isinstance(booklet, Mapping) else None
    if not isinstance(raw_entries, Mapping):
        return {}, None

    entries: dict[str, dict[str, Any]] = {}
    for raw_place, row in raw_entries.items():
        if not isinstance(row, Mapping):
            continue
        place_id = str(raw_place or "").strip()
        impression = str(row.get("impression") or "").strip()
        if not place_id or not impression:
            continue
        entries[place_id] = {
            "place_id": place_id,
            "place_name": str(row.get("place_name") or "").strip() or None,
            "quietness_band": str(row.get("quietness_band") or "").strip() or None,
            "impression": impression,
            "recorded_at": str(row.get("recorded_at") or "").strip() or None,
        }
    return entries, None


def find_booklet_entry(
    root: Path | str, world_place_id: Any
) -> tuple[Optional[dict[str, Any]], Optional[dict[str, str]]]:
    """Find the booklet entry for one route stop through the canonical bridge."""

    mapped = walk_stop_correspondence(world_place_id)
    if mapped is None:
        return None, None
    entries, _reason = read_place_booklet_entries(root)
    return entries.get(mapped["v04_place_id"]), mapped


__all__ = [
    "find_booklet_entry",
    "read_place_booklet_entries",
    "walk_stop_correspondence",
]
