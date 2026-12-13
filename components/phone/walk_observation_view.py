#!/usr/bin/env python3
"""One real stop on her own saved walk can leave a concrete on-site note.

A staged walk already persists which stop she actually reached, on which trip
(``journey_seq``).  This module adds the one missing experience: at that stop she may
save a *text* note, and later re-reading the route names the exact trip and stop the
note came from.  It reuses, read-only, what already exists:

* the route's own real progress/visit facts in ``outing_places_view`` (the proof that
  she was physically at this stop on this trip);
* the v04 place booklet's firsthand impression for the same place, when its own
  ``recorded_at`` falls inside this trip -- reused as the note text, never rewritten;
* the real outing record (bench visit) for the same stop, kept only as an evidence ref;
* the route's real ``album_artifact_id`` photo, which stays a photo at route level and is
  never claimed by a text note.

It never invents a note from a place name or from the current weather, never writes for
a stop that was not reached, never overwrites an earlier trip's note, and never exposes
the private text to the partner view (``routes_market_block(subject_view=False)``).
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
import sys
from typing import Any, Mapping, Optional

try:  # package import (tests / phone service import ``components.phone``)
    from . import outing_places_view as _outing
    from . import place_booklet_readonly_adapter as _booklet
except ImportError:  # pragma: no cover - flat import fallback (components/phone on sys.path)
    _PHONE_DIR = Path(__file__).resolve().parent
    if str(_PHONE_DIR) not in sys.path:
        sys.path.insert(0, str(_PHONE_DIR))
    import outing_places_view as _outing  # type: ignore[no-redef]
    import place_booklet_readonly_adapter as _booklet  # type: ignore[no-redef]


class WalkObservationRefused(Exception):
    """A named refusal: the note was not written and nothing was changed."""

    def __init__(self, reason_code: str, **detail: Any) -> None:
        super().__init__(reason_code)
        self.reason_code = str(reason_code)
        self.detail = dict(detail)


def _parse_iso(value: Any) -> Optional[datetime]:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return datetime.fromisoformat(value.strip())
    except ValueError:
        return None


def _between(value: Any, start: Any, end: Any) -> bool:
    """True when ``start <= value <= end`` and all three are comparable moments."""

    moment = _parse_iso(value)
    upper = _parse_iso(end)
    lower = _parse_iso(start)
    if moment is None or upper is None:
        return False
    try:
        if moment > upper:
            return False
        return lower is None or moment >= lower
    except TypeError:  # mixed naive/aware timestamps are not evidence
        return False


def _latest_outing_visit_id(
    root: Path | str, place_id: str, started_at: Any, now_iso: str
) -> Optional[str]:
    """The real bench visit for this stop in this trip, if one was logged.

    Only the visit's identity is reused; its note is the settlement caption, not her
    words, so it is never copied into the on-site note.
    """

    try:
        state, reason = _outing.read_bench_bookstore_state(root)
    except Exception:  # noqa: BLE001 - evidence is optional, the route progress is the proof
        return None
    if reason is not None:
        return None
    candidates = [
        row
        for row in state.get("bench_visits") or []
        if str(row.get("place_id") or "") == place_id
        and _between(row.get("visited_at"), started_at, now_iso)
    ]
    if not candidates:
        return None
    return max(candidates, key=lambda row: str(row.get("visited_at") or ""))["visit_id"]


def _route_by_id(state: Mapping[str, Any], route_id: str) -> Optional[dict[str, Any]]:
    for route in state.get("routes") or []:
        if isinstance(route, Mapping) and route.get("route_id") == route_id:
            return dict(route)
    return None


def record_walk_observation_from_walk(
    root: Path | str,
    *,
    route_id: str,
    journey_seq: int,
    stop_index: int,
    place_id: str,
    text: Optional[str] = None,
    operation_key: str,
    now_iso: str,
    reuse_booklet: bool = True,
) -> dict[str, Any]:
    """Save one text note at the stop she is standing at right now.

    ``text`` may be omitted only when the place booklet already carries a firsthand
    impression recorded during *this* trip; otherwise the call refuses with
    ``WALK_OBSERVATION_TEXT_REQUIRED`` instead of inventing words for her.
    """

    state, reason = _outing.read_routes_market_state(root)
    if reason is not None:
        raise WalkObservationRefused("ROUTES_MARKET_" + reason)
    route = _route_by_id(state, route_id)
    if route is None:
        raise WalkObservationRefused("WALK_ROUTE_NOT_FOUND")

    clean_key = str(operation_key or "").strip()
    for existing in route.get("observations") or []:
        if existing.get("operation_key") == clean_key:
            return {"status": "UNCHANGED", "observation": dict(existing), "route": route}

    # The map must actually correspond: an explicit canonical bridge entry for both the
    # World place and a non-home v05 spot.  No correspondence -> no linkage.
    if _booklet.walk_stop_correspondence(place_id) is None:
        raise WalkObservationRefused("WALK_OBSERVATION_MAP_UNPROVEN", place_id=place_id)

    walk = dict(route.get("walk_state") or {})
    if journey_seq != int(walk.get("journey_seq") or 0):
        raise WalkObservationRefused(
            "WALK_OBSERVATION_STALE_JOURNEY",
            journey_seq=journey_seq,
            current_journey_seq=int(walk.get("journey_seq") or 0),
        )
    if str(walk.get("status") or "") not in (
        _outing.WALK_STAGE_AT_STOP,
        _outing.WALK_STAGE_COMPLETED,
    ):
        raise WalkObservationRefused("WALK_OBSERVATION_STOP_NOT_REACHED")
    if stop_index != int(walk.get("reached_stop_index") if walk.get("reached_stop_index") is not None else -1):
        raise WalkObservationRefused("WALK_OBSERVATION_STOP_NOT_REACHED")
    places = list(route.get("place_ids") or [])
    if stop_index < 0 or stop_index >= len(places) or places[stop_index] != place_id:
        raise WalkObservationRefused("WALK_OBSERVATION_STOP_MISMATCH")

    explicit = text if (isinstance(text, str) and text.strip()) else None
    if text is not None and not isinstance(text, str):
        raise WalkObservationRefused("WALK_OBSERVATION_TEXT_INVALID")
    chosen_text: Optional[str] = explicit
    source = "text"
    if chosen_text is None:
        if not reuse_booklet:
            raise WalkObservationRefused("WALK_OBSERVATION_TEXT_REQUIRED")
        entry, _mapped = _booklet.find_booklet_entry(root, place_id)
        if entry is None:
            raise WalkObservationRefused("WALK_OBSERVATION_TEXT_REQUIRED")
        # An entry from an earlier trip is not this trip's observation.
        if not _between(entry.get("recorded_at"), walk.get("started_at"), now_iso):
            raise WalkObservationRefused("WALK_OBSERVATION_TEXT_REQUIRED")
        chosen_text = str(entry.get("impression") or "").strip()
        if not chosen_text:
            raise WalkObservationRefused("WALK_OBSERVATION_TEXT_REQUIRED")
        source = "place_booklet"

    visit_id = _latest_outing_visit_id(
        root, place_id, walk.get("started_at"), now_iso
    )
    next_state, observation, changed = _outing.apply_record_saved_walk_observation(
        state,
        route_id=route_id,
        journey_seq=journey_seq,
        stop_index=stop_index,
        place_id=place_id,
        text=chosen_text,
        operation_key=clean_key,
        source=source,
        visit_id=visit_id,
        now_iso=now_iso,
    )
    if changed:
        _outing.write_routes_market_state(root, next_state)
    updated_route = _route_by_id(next_state, route_id) or route
    return {
        "status": "APPLIED" if changed else "UNCHANGED",
        "observation": dict(observation),
        "route": updated_route,
    }


def _source_unavailable(reason_code: str) -> dict[str, Any]:
    return {"ok": False, "reason_code": str(reason_code)}


def personal_project_walk_observation_source(
    root: Path | str,
    *,
    route_id: str,
    observation_id: str,
    journey_seq: int,
    stop_index: int,
    place_id: str,
    subject_view: bool = False,
) -> dict[str, Any]:
    """Re-read one persisted route note for a personal-project page.

    The route owner keeps the note; this adapter only proves the reference still
    names the exact trip and stop that were really reached.  A missing route or
    observation, or a reference whose route/trip/stop/place does not match the
    stored note, is withheld -- never patched from a copy.  A route note is
    subject-private: the partner view can never resolve it, even when the project
    page itself was shared.  Zero writes.
    """

    # Route notes are her own private record.  There is no route-note share
    # mechanism, so a partner page must degrade to an empty, withheld source.
    if not subject_view:
        return _source_unavailable("WALK_OBSERVATION_PRIVATE")

    state, reason = _outing.read_routes_market_state(root)
    if reason is not None:
        return _source_unavailable("ROUTES_MARKET_UNAVAILABLE")
    route = _route_by_id(state, str(route_id or ""))
    if route is None:
        return _source_unavailable("WALK_OBSERVATION_ROUTE_NOT_FOUND")
    observation = next(
        (
            dict(row)
            for row in route.get("observations") or []
            if isinstance(row, Mapping) and row.get("observation_id") == observation_id
        ),
        None,
    )
    if observation is None:
        return _source_unavailable("WALK_OBSERVATION_NOT_FOUND")

    # The reference must name this exact note and this exact reach.  A forged or
    # stale trip/stop/place identity is refused instead of silently re-bound.
    if (
        observation.get("route_id") != route.get("route_id")
        or isinstance(journey_seq, bool)
        or not isinstance(journey_seq, int)
        or observation.get("journey_seq") != journey_seq
        or isinstance(stop_index, bool)
        or not isinstance(stop_index, int)
        or observation.get("stop_index") != stop_index
        or observation.get("place_id") != place_id
        or observation.get("route_id") != route_id
    ):
        return _source_unavailable("WALK_OBSERVATION_REF_MISMATCH")

    places = list(route.get("place_ids") or [])
    index = observation.get("stop_index")
    if (
        not isinstance(index, int)
        or index < 0
        or index >= len(places)
        or places[index] != observation.get("place_id")
    ):
        return _source_unavailable("WALK_OBSERVATION_REF_MISMATCH")

    text = observation.get("text")
    if not isinstance(text, str) or not text:
        return _source_unavailable("WALK_OBSERVATION_TEXT_MISSING")

    return {
        "ok": True,
        "view": "subject",
        "route_id": route.get("route_id"),
        "observation_id": observation.get("observation_id"),
        "journey_seq": observation.get("journey_seq"),
        "stop_index": observation.get("stop_index"),
        "place_id": observation.get("place_id"),
        "excerpt": text,
        "route_title": route.get("title"),
        "stop_name": observation.get("place_id"),
        "kind": observation.get("kind"),
        "source": observation.get("source"),
        "reached_at": observation.get("reached_at"),
        "recorded_at": observation.get("recorded_at"),
        "visit_id": observation.get("visit_id"),
    }


__all__ = [
    "WalkObservationRefused",
    "record_walk_observation_from_walk",
    "personal_project_walk_observation_source",
]
