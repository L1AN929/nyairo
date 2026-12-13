#!/usr/bin/env python3
"""v0.3 unification: one co-presence truth across three owners (GAP-02 / GAP-06 / ERR-03).

Why this module exists
----------------------
Three long-lived owners each keep a slice of "we are together right now":

* ``phone/stance_containment.json`` -- the attached desk co-presence bracket
  (``quiet_parallel`` / ``focused_do_not_disturb`` / ``break_chat`` / ``off``);
* ``phone/v03_embodied_social.json`` -- the partner avatar presence & physical contact
  (``partner_presence``, ``user_avatar_proxy``, ``copresence_session``);
* ``life/co_presence.json`` -- the finite co-presence protocol session (AG/LR owners).

Nothing here is a new state machine.  This module is a thin, deterministic bridge:

1. ``canonical_copresence_id`` normalises the legacy ``cpa_`` / ``cp_`` session
   prefixes to the canonical ``cps_`` form (ERR-03) while keeping the original
   value visible as an alias;
2. ``read_unified_copresence_readonly`` synthesises one read-only summary out of
   the three files and never writes (not even a lock or a directory);
3. ``sync_copresence_across_surfaces`` propagates an explicit enter/leave across
   the *existing* peer files only, with a re-entrancy guard so the three owners
   can never bounce writes between each other.

Invariants
----------
* Zero writes on any read path (no ``.lock`` file, no parent directory creation).
* Peer propagation never creates a state file that did not already exist.
* An exit from any surface cascades departure to the other surfaces, releases the
  embodied hand/contact lock and pauses an ACTIVE adult scene permit, safely.
* Pure stdlib.  No model calls, no randomness, no background threads.
"""
from __future__ import annotations

import copy
import hashlib
import json
import sys
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Optional

HERE = Path(__file__).resolve().parent
_REPO_ROOT = HERE.parents[2]
_WORLD_SCRIPTS = _REPO_ROOT / "components" / "world" / "scripts"
for _path in (str(HERE), str(_REPO_ROOT), str(_WORLD_SCRIPTS),
              str(_REPO_ROOT / "components" / "native")):
    if _path not in sys.path:
        sys.path.insert(0, _path)

try:  # package import (tests / phone service import ``components``)
    from components.life.scripts import state_tx_guard as _tx  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover - flat import fallback
    import state_tx_guard as _tx  # type: ignore[no-redef]

UNIFIED_SCHEMA = "life.v03.copresence.unified.v1"
SYNC_SCHEMA = "life.v03.copresence.sync.v1"
BEDSIDE_SCHEMA = "life.v03.bedside.presence.v1"
ARBITRATION_SCHEMA = "life.v03.multidevice.arbitration.v1"

CANONICAL_COPRESENCE_PREFIX = "cps_"
LEGACY_COPRESENCE_PREFIXES: tuple[str, ...] = ("cpa_", "cp_")

SURFACE_STANCE = "stance_containment"
SURFACE_EMBODIED = "v03_embodied_social"
SURFACE_LIFE = "life_co_presence"
SOURCE_SURFACES: tuple[str, ...] = (SURFACE_STANCE, SURFACE_EMBODIED, SURFACE_LIFE)

STANCE_FILENAME = "stance_containment.json"
EMBODIED_FILENAME = "v03_embodied_social.json"
LIFE_FILENAME = "co_presence.json"
BEDSIDE_FILENAME = "v03_bedside_presence.json"

#: Ch.93 multi-device presence channels (strict priority order: desktop > lan_bedside > remote_phone).
DEVICE_CHANNEL_DESKTOP = "desktop_in_room"
DEVICE_CHANNEL_LAN_BEDSIDE = "lan_bedside"
DEVICE_CHANNEL_REMOTE_PHONE = "remote_phone_message"
DEVICE_CHANNELS: tuple[str, ...] = (
    DEVICE_CHANNEL_DESKTOP,
    DEVICE_CHANNEL_LAN_BEDSIDE,
    DEVICE_CHANNEL_REMOTE_PHONE,
)
BEDSIDE_MODES: tuple[str, ...] = ("off", DEVICE_CHANNEL_LAN_BEDSIDE)

#: The only stance-mode word that means "there is a bracket at all".
STANCE_MODE_OFF = "off"

# ---------------------------------------------------------------------------------------------
# Spatial continuity of the anchored shared scene
# ---------------------------------------------------------------------------------------------
#: Pure v0.3 instances have no neighborhood world.  They keep the original "same desk"
#: semantics untouched; a missing world is *not* evidence that she left.
SPATIAL_SCHEMA = "life.v03.copresence.spatial.v1"
NEIGHBORHOOD_STATE_REL = ("world", "v04_neighborhood_state.json")
#: The same home-ground ids ``lived_context_bridge`` uses: these stay inside the
#: anchored scene; anything else is a real absence.
HOME_GROUND_PLACE_IDS: frozenset[str] = frozenset({"", "home", "porch", "yard"})

COPRESENCE_LOCALE_APART = "apart"
COPRESENCE_LOCALE_SHARED = "at_shared_scene"
COPRESENCE_LOCALE_REMOTE = "remote_contact"
COPRESENCE_LOCALE_REUNION_PENDING = "reunion_unconfirmed"

#: Re-entrancy guard.  ``threading.local`` keeps one in-flight set per thread; the
#: explicit ``_syncing`` set is the belt to the file-lock braces.
_SYNC_STATE = threading.local()


def _in_flight() -> set[str]:
    bucket = getattr(_SYNC_STATE, "syncing", None)
    if bucket is None:
        bucket = set()
        _SYNC_STATE.syncing = bucket
    return bucket


def _now_iso_default() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


# ---------------------------------------------------------------------------------------------
# ERR-03: canonical co-presence session IDs
# ---------------------------------------------------------------------------------------------


def canonical_copresence_id(raw_id: Any) -> Optional[str]:
    """Return the canonical ``cps_<...>`` session ID for any legacy spelling.

    ``cpa_abc`` -> ``cps_abc``; ``cp_abc`` -> ``cps_abc``; ``cps_abc`` -> unchanged;
    ``cps-abc`` -> ``cps_abc``.  Unknown IDs are returned stripped and untouched --
    the normaliser never invents a different identity for an unrecognised value.
    """

    if raw_id is None:
        return None
    text = str(raw_id).strip()
    if not text:
        return None
    if text.startswith(CANONICAL_COPRESENCE_PREFIX):
        return text
    if text.startswith("cps-"):
        return CANONICAL_COPRESENCE_PREFIX + text[4:]
    for legacy in LEGACY_COPRESENCE_PREFIXES:
        if text.startswith(legacy):
            return CANONICAL_COPRESENCE_PREFIX + text[len(legacy):]
    return text


def copresence_id_aliases(raw_id: Any) -> list[str]:
    """Every observed spelling for one session, canonical first, for traceability."""

    canonical = canonical_copresence_id(raw_id)
    if canonical is None:
        return []
    aliases = [canonical]
    text = str(raw_id).strip()
    if text and text != canonical:
        aliases.append(text)
    return aliases


def _synthesize_cps_id(*parts: Any) -> Optional[str]:
    """Deterministic canonical ID for an owner that never minted one itself."""

    material = "\x00".join(str(part) for part in parts if part not in (None, ""))
    if not material:
        return None
    digest = hashlib.sha256(material.encode("utf-8")).hexdigest()[:16]
    return CANONICAL_COPRESENCE_PREFIX + digest


# ---------------------------------------------------------------------------------------------
# Zero-write readers
# ---------------------------------------------------------------------------------------------


def _read_json_mapping(path: Path) -> Optional[dict[str, Any]]:
    """Read one regular JSON object without ever touching the filesystem for writes."""

    try:
        if path.is_symlink() or not path.is_file():
            return None
        parsed = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return None
    return dict(parsed) if isinstance(parsed, Mapping) else None


def stance_state_path(day_root: Path | str) -> Path:
    return Path(day_root) / "phone" / STANCE_FILENAME


def embodied_state_path(day_root: Path | str) -> Path:
    return Path(day_root) / "phone" / EMBODIED_FILENAME


def bedside_state_path(day_root: Path | str) -> Path:
    return Path(day_root) / "phone" / BEDSIDE_FILENAME


def resolve_life_state_root(day_root: Path | str) -> Path:
    """Zero-write replica of the instance's Life state root resolution."""

    base = Path(day_root)
    instance_file = base / "one-day" / "instance.json"
    doc = _read_json_mapping(instance_file)
    if doc is not None:
        env = doc.get("environment")
        if isinstance(env, Mapping):
            recorded = str(env.get("NYA02_RESIDENT_STATE") or "").strip()
            if recorded:
                return Path(recorded)
    nested = base / "one-day" / "life" / "state"
    if nested.is_dir():
        return nested
    flat = base / "life" / "state"
    if flat.is_dir():
        return flat
    direct = base / "life"
    if (direct / LIFE_FILENAME).is_file():
        return direct
    return nested


def life_state_path(day_root: Path | str) -> Path:
    return resolve_life_state_root(day_root) / LIFE_FILENAME


def _parse_iso_dt(value: Any) -> Optional[datetime]:
    """Tolerant ISO parser; an unparseable / empty value is simply unknown."""

    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (ValueError, TypeError):
        return None


def _v04_place_label(places: Any, place_id: Any) -> Optional[str]:
    """Short place name from ``places[pid].name`` (tail after ``·``), id as fallback."""

    if not place_id:
        return None
    row = places.get(place_id) if isinstance(places, Mapping) else None
    name = str(row.get("name") or "").strip() if isinstance(row, Mapping) else ""
    if not name:
        return str(place_id)
    tail = name.split("·")[-1].strip() or name
    return tail[:18]


def read_subject_spatial_continuity_readonly(day_root: Path | str) -> dict[str, Any]:
    """Read the real v0.4 journey anchor only.  Zero writes, no owner import.

    The character's physical presence is *not* part of the three co-presence
    owners; it lives in the neighborhood journey.  This helper is a pure read so
    the ordinary co-presence view can stop claiming a desk that she has physically
    left, without turning the journey into a co-presence writer.

    ``character_locale`` is one of ``home_ground`` / ``away`` / ``in_transit`` /
    ``unknown``.  A missing (or unreadable) neighborhood world yields ``unknown``
    with ``state_available=False``: pure v0.3 instances keep their old semantics.
    There is no user-location owner, so ``user_presence`` is always ``unknown``.
    """

    base: dict[str, Any] = {
        "schema": SPATIAL_SCHEMA,
        "read_only": True,
        "zero_write": True,
        "state_available": False,
        "source": None,
        "journey_state": None,
        "current_place_id": None,
        "origin_place_id": None,
        "target_place_id": None,
        "place_label": None,
        "target_place_label": None,
        "character_locale": "unknown",
        "at_home_ground": None,
        "settled_at": None,
        "departed_at": None,
        "home_ground_place_ids": sorted(p for p in HOME_GROUND_PLACE_IDS if p),
        "user_location_owner": False,
        "user_presence": "unknown",
        "reason_code": "NEIGHBORHOOD_WORLD_ABSENT",
    }

    path = Path(day_root).joinpath(*NEIGHBORHOOD_STATE_REL)
    try:
        if path.is_symlink() or path.parent.is_symlink() or not path.is_file():
            return base
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        base["reason_code"] = "NEIGHBORHOOD_WORLD_UNREADABLE"
        return base
    if not isinstance(doc, Mapping):
        base["reason_code"] = "NEIGHBORHOOD_WORLD_UNREADABLE"
        return base

    journey = doc.get("journey")
    if not isinstance(journey, Mapping):
        base["reason_code"] = "JOURNEY_SECTION_MISSING"
        return base
    places = doc.get("places") if isinstance(doc.get("places"), Mapping) else {}

    state = str(journey.get("state") or "").strip().lower()
    pid = str(journey.get("current_place_id") or "").strip()
    origin = str(journey.get("origin_place_id") or "").strip() or None
    target = str(journey.get("target_place_id") or "").strip() or None

    if state == "in_transit":
        character_locale = "in_transit"
        at_home: Optional[bool] = None
    elif pid and pid in HOME_GROUND_PLACE_IDS:
        character_locale = "home_ground"
        at_home = True
    elif pid:
        character_locale = "away"
        at_home = False
    elif state == "paused_at_node":
        # Paused mid-segment without an anchor: still out on the street.
        character_locale = "in_transit"
        at_home = None
    else:
        character_locale = "unknown"
        at_home = None

    settled = str(journey.get("arrived_at") or "").strip() or None
    base.update(
        {
            "state_available": True,
            "source": "world/v04_neighborhood_state.json",
            "journey_state": state or None,
            "current_place_id": pid or None,
            "origin_place_id": origin,
            "target_place_id": target,
            "place_label": _v04_place_label(places, pid),
            "target_place_label": _v04_place_label(places, target),
            "character_locale": character_locale,
            "at_home_ground": at_home,
            "settled_at": settled if character_locale == "home_ground" else None,
            "departed_at": str(journey.get("started_at") or "").strip() or None,
            "reason_code": None,
        }
    )
    return base


def _session_predates_return(
    session_started_at: Optional[str], settled_at: Optional[str]
) -> bool:
    """True when the still-open session was opened before she got back home.

    A bracket opened before the outing cannot prove the two of them are sitting
    together again; only a session started at/after the real return can.
    """

    if not settled_at:
        return False
    if not session_started_at:
        return True  # a trip happened and we cannot date the session: fail closed
    start_dt = _parse_iso_dt(session_started_at)
    settled_dt = _parse_iso_dt(settled_at)
    if start_dt is None or settled_dt is None:
        return True
    return start_dt < settled_dt


def _fresh_home_acceptance_confirms_return(
    accepted_at: Optional[str],
    accepted_locale: Optional[str],
    accepted_session_id: Optional[str],
    session_id: Optional[str],
    returned_at: Optional[str],
) -> bool:
    """True only for a real owner acceptance made at home *after* the return.

    ``respond_copresence accept`` records ``accepted_locale`` from the real v0.4
    journey anchor at that moment.  An agreement reached online while she is in
    transit / away is a genuine online consent, but it must never be filled in as
    a home reunion by itself.  Dropping or declining the proposal writes no
    acceptance fact at all, so it cannot confirm either.
    """

    if accepted_locale != "home_ground":
        return False
    if not accepted_at or not returned_at:
        return False
    if accepted_session_id != session_id:
        return False
    accepted_dt = _parse_iso_dt(accepted_at)
    returned_dt = _parse_iso_dt(returned_at)
    if accepted_dt is None or returned_dt is None:
        return False
    return accepted_dt >= returned_dt


def _resolve_spatial_copresence_locale(
    spatial: Mapping[str, Any],
    *,
    active: bool,
    session_started_at: Optional[str],
    accepted_at: Optional[str] = None,
    accepted_locale: Optional[str] = None,
    accepted_session_id: Optional[str] = None,
    session_id: Optional[str] = None,
) -> dict[str, Any]:
    """Turn the real journey anchor into the ordinary co-presence locale.

    * ``at_shared_scene`` -- physically home at the anchored desk (or a legacy
      instance with no neighborhood world: original semantics);
    * ``remote_contact`` -- she is genuinely out; the relationship/online contact
      stays, but the ordinary view must not claim the same desk;
    * ``reunion_unconfirmed`` -- she is home again, but the old session predates
      the return and cannot assert they re-seated;
    * ``apart`` -- no co-presence session at all.
    """

    resolved: dict[str, Any] = {
        "copresence_locale": COPRESENCE_LOCALE_APART,
        "physical_copresence": False,
        "in_room": False,
        "reunion_confirmed": False,
        "reunion_confirmed_at": None,
        "reunion_confirmation": None,
        "session_started_at": session_started_at,
        "returned_at": None,
        "reason_code": None,
    }
    if not active:
        return resolved

    character_locale = str(spatial.get("character_locale") or "unknown")
    if character_locale in ("unknown", "legacy_unknown"):
        # No neighborhood world (or it is unreadable): pure v0.3 instance.
        resolved.update(
            {
                "copresence_locale": COPRESENCE_LOCALE_SHARED,
                "physical_copresence": True,
                "in_room": True,
                "reunion_confirmed": True,
                "reason_code": "LEGACY_ANCHORED_SCENE",
            }
        )
        return resolved

    if character_locale in ("in_transit", "away"):
        resolved.update(
            {
                "copresence_locale": COPRESENCE_LOCALE_REMOTE,
                "reason_code": (
                    "CHARACTER_IN_TRANSIT_REMOTE_CONTACT"
                    if character_locale == "in_transit"
                    else "CHARACTER_AWAY_REMOTE_CONTACT"
                ),
            }
        )
        return resolved

    # home_ground
    returned_at = spatial.get("settled_at")
    resolved["returned_at"] = returned_at
    if _session_predates_return(session_started_at, returned_at):
        if _fresh_home_acceptance_confirms_return(
            accepted_at,
            accepted_locale,
            accepted_session_id,
            session_id,
            returned_at,
        ):
            resolved.update(
                {
                    "copresence_locale": COPRESENCE_LOCALE_SHARED,
                    "physical_copresence": True,
                    "in_room": True,
                    "reunion_confirmed": True,
                    "reunion_confirmed_at": accepted_at,
                    "reunion_confirmation": "fresh_home_acceptance",
                    "reason_code": "REUNION_CONFIRMED_BY_FRESH_ACCEPT",
                }
            )
            return resolved
        resolved.update(
            {
                "copresence_locale": COPRESENCE_LOCALE_REUNION_PENDING,
                "reason_code": "SESSION_PREDATES_RETURN",
            }
        )
        return resolved
    resolved.update(
        {
            "copresence_locale": COPRESENCE_LOCALE_SHARED,
            "physical_copresence": True,
            "in_room": True,
            "reunion_confirmed": True,
            "reunion_confirmation": "session_started_after_return",
        }
    )
    return resolved


def _read_stance_slice(root: Path) -> dict[str, Any]:
    doc = _read_json_mapping(stance_state_path(root))
    empty = {
        "active": False,
        "mode": STANCE_MODE_OFF,
        "session_id": None,
        "presence": "absent",
        "place_id": None,
        "zone": None,
        "state_available": False,
        "reason_code": "STANCE_STATE_ABSENT",
        "started_at": None,
        "accepted_at": None,
        "accepted_locale": None,
        "accepted_session_id": None,
    }
    if doc is None:
        return empty
    domain = doc.get("desk_table_domain")
    cp = domain.get("copresence") if isinstance(domain, Mapping) else None
    containment = doc.get("containment_domain")
    if not isinstance(cp, Mapping):
        empty["reason_code"] = "STANCE_COPRESENCE_MISSING"
        return empty
    mode = str(cp.get("mode") or STANCE_MODE_OFF)
    active = mode != STANCE_MODE_OFF
    place_id = None
    if isinstance(containment, Mapping):
        raw_place = containment.get("subject_place_id")
        place_id = str(raw_place) if raw_place else None
    return {
        "active": active,
        "mode": mode,
        "session_id": cp.get("session_id") if active else None,
        "presence": "beside_at_desk" if active else "absent",
        "place_id": place_id,
        "zone": place_id,
        "state_available": True,
        "reason_code": None,
        "started_at": cp.get("started_at") if active else None,
        # Real owner acceptance fact (``respond_copresence accept``).  These are
        # what let a fresh home invitation confirm the old bracket again without
        # rewriting ``started_at``.
        "accepted_at": cp.get("accepted_at") if active else None,
        "accepted_locale": cp.get("accepted_locale") if active else None,
        "accepted_session_id": cp.get("accepted_session_id") if active else None,
    }


def _read_embodied_slice(root: Path, *, now_iso: Optional[str] = None) -> dict[str, Any]:
    doc = _read_json_mapping(embodied_state_path(root))
    empty = {
        "active": False,
        "mode": STANCE_MODE_OFF,
        "session_id": None,
        "presence": "absent",
        "place_id": None,
        "zone": None,
        "state_available": False,
        "reason_code": "EMBODIED_STATE_ABSENT",
        "expired_by_clock": False,
        "copresence_started_at": None,
    }
    if doc is None:
        return empty
    contact = doc.get("embodied_contact")
    if not isinstance(contact, Mapping):
        empty["reason_code"] = "EMBODIED_CONTACT_MISSING"
        return empty
    presence = str(contact.get("partner_presence") or "absent")
    avatar = contact.get("user_avatar_proxy")
    zone = None
    expires_at = None
    if isinstance(avatar, Mapping):
        raw_zone = avatar.get("zone")
        zone = str(raw_zone) if raw_zone else None
        raw_exp = avatar.get("expires_at")
        expires_at = str(raw_exp) if raw_exp else None
    expired = False
    if expires_at and now_iso:
        try:
            exp = datetime.fromisoformat(expires_at.replace("Z", "+00:00"))
            now_dt = datetime.fromisoformat(str(now_iso).replace("Z", "+00:00"))
            expired = now_dt >= exp
        except (ValueError, TypeError):
            expired = False
    active = presence != "absent" and not expired
    cps = contact.get("copresence_session")
    session_id = cps.get("session_id") if isinstance(cps, Mapping) else None
    cps_started_at = (
        cps.get("started_at") if isinstance(cps, Mapping) else None
    )
    return {
        "active": active,
        "mode": "attached" if active else STANCE_MODE_OFF,
        "session_id": canonical_copresence_id(session_id) if active else None,
        "presence": presence,
        "place_id": zone,
        "zone": zone,
        "state_available": True,
        "reason_code": None,
        "expired_by_clock": expired,
        "copresence_started_at": cps_started_at if active else None,
    }


def _read_life_slice(root: Path) -> dict[str, Any]:
    path = life_state_path(root)
    doc = _read_json_mapping(path)
    empty = {
        "active": False,
        "mode": STANCE_MODE_OFF,
        "session_id": None,
        "presence": "absent",
        "place_id": None,
        "zone": None,
        "state_available": False,
        "reason_code": "LIFE_CO_PRESENCE_ABSENT",
        "session_state": "NONE",
    }
    if doc is None:
        return empty
    state = str(doc.get("state") or "NONE")
    active = state == "OPEN"
    raw_sid = doc.get("session_id") or doc.get("invitation_id")
    canonical = canonical_copresence_id(raw_sid)
    if canonical is not None and not canonical.startswith(CANONICAL_COPRESENCE_PREFIX):
        canonical = _synthesize_cps_id("life_co_presence", raw_sid)
    return {
        "active": active,
        "mode": str(doc.get("mode") or ("attached" if active else STANCE_MODE_OFF)),
        "session_id": canonical if active else None,
        "presence": "present" if active else "absent",
        "place_id": None,
        "zone": None,
        "state_available": True,
        "reason_code": None,
        "session_state": state,
    }


def read_unified_copresence_readonly(
    day_root: Path | str, *, now_iso: Optional[str] = None
) -> dict[str, Any]:
    """Synthesise the one co-presence truth from the three owners.  Zero disk writes.

    ``now_iso`` is optional on purpose: when it is omitted no clock-derived expiry is
    applied, so the synthesis is a pure function of the bytes on disk.
    """

    root = Path(day_root)
    stores = {
        SURFACE_STANCE: _read_stance_slice(root),
        SURFACE_EMBODIED: _read_embodied_slice(root, now_iso=now_iso),
        SURFACE_LIFE: _read_life_slice(root),
    }
    sources = [name for name in SOURCE_SURFACES if stores[name]["active"]]

    raw_ids: list[Any] = []
    for name in SOURCE_SURFACES:
        slice_id = stores[name]["session_id"]
        if slice_id:
            raw_ids.append(slice_id)
    # Re-read raw (pre-canonical) IDs for alias traceability.
    stance_doc = _read_json_mapping(stance_state_path(root)) or {}
    embodied_doc = _read_json_mapping(embodied_state_path(root)) or {}
    life_doc = _read_json_mapping(life_state_path(root)) or {}
    raw_candidates: list[Any] = []
    dt_dom = stance_doc.get("desk_table_domain")
    if isinstance(dt_dom, Mapping) and isinstance(dt_dom.get("copresence"), Mapping):
        raw_candidates.append(dt_dom["copresence"].get("session_id"))
    ec_dom = embodied_doc.get("embodied_contact")
    if isinstance(ec_dom, Mapping) and isinstance(ec_dom.get("copresence_session"), Mapping):
        raw_candidates.append(ec_dom["copresence_session"].get("session_id"))
    raw_candidates.append(life_doc.get("session_id"))
    raw_candidates.append(life_doc.get("invitation_id"))

    aliases: list[str] = []
    for candidate in raw_candidates:
        for alias in copresence_id_aliases(candidate):
            if alias not in aliases:
                aliases.append(alias)

    canonical_session = next(
        (str(sid) for sid in raw_ids if sid), None
    ) or (aliases[0] if aliases and sources else None)

    if SURFACE_EMBODIED in sources and stores[SURFACE_EMBODIED]["presence"] != "absent":
        presence = stores[SURFACE_EMBODIED]["presence"]
    elif SURFACE_STANCE in sources:
        presence = "beside_at_desk"
    elif SURFACE_LIFE in sources:
        presence = "present"
    else:
        presence = "absent"

    place_id = None
    for name in (SURFACE_STANCE, SURFACE_EMBODIED):
        candidate = stores[name]["place_id"]
        if candidate:
            place_id = candidate
            break

    mode = STANCE_MODE_OFF
    for name in (SURFACE_STANCE, SURFACE_EMBODIED, SURFACE_LIFE):
        candidate = stores[name]["mode"]
        if candidate and candidate != STANCE_MODE_OFF:
            mode = candidate
            break

    # Spatial continuity: the three owners say "the bracket is open"; the real
    # journey anchor says whether the two of them are still physically at the
    # anchored scene.  Read-only, and only consulted when a bracket is active.
    spatial = read_subject_spatial_continuity_readonly(root)
    session_started_at = (
        stores[SURFACE_STANCE].get("started_at")
        or stores[SURFACE_EMBODIED].get("copresence_started_at")
    )
    spatial_locale = _resolve_spatial_copresence_locale(
        spatial,
        active=bool(sources),
        session_started_at=session_started_at,
        accepted_at=stores[SURFACE_STANCE].get("accepted_at"),
        accepted_locale=stores[SURFACE_STANCE].get("accepted_locale"),
        accepted_session_id=stores[SURFACE_STANCE].get("accepted_session_id"),
        session_id=stores[SURFACE_STANCE].get("session_id"),
    )
    anchored_scene_place_id = place_id
    if spatial_locale["copresence_locale"] == COPRESENCE_LOCALE_REMOTE:
        # The relationship / online contact is still live, but the ordinary
        # co-presence view must not claim the desk or "beside_at_desk".
        presence = "remote_contact"
        place_id = spatial.get("current_place_id") or None
    elif spatial_locale["copresence_locale"] == COPRESENCE_LOCALE_REUNION_PENDING:
        presence = "reunion_unconfirmed"
        place_id = None

    return {
        "schema": UNIFIED_SCHEMA,
        "read_only": True,
        "zero_write": True,
        "active": bool(sources),
        "presence": presence,
        "place_id": place_id,
        "zone": place_id,
        "mode": mode,
        "session_id": canonical_session,
        "session_id_aliases": aliases,
        "locale": "attached_bracket" if SURFACE_STANCE in sources else (
            "embodied_only" if SURFACE_EMBODIED in sources else (
                "life_protocol_only" if SURFACE_LIFE in sources else "apart"
            )
        ),
        "copresence_locale": spatial_locale["copresence_locale"],
        "physical_copresence": bool(spatial_locale["physical_copresence"]),
        "in_room": bool(spatial_locale["in_room"]),
        "reunion_confirmed": bool(spatial_locale["reunion_confirmed"]),
        "reunion_confirmed_at": spatial_locale.get("reunion_confirmed_at"),
        "reunion_confirmation": spatial_locale.get("reunion_confirmation"),
        "reunion_reason_code": spatial_locale.get("reason_code"),
        "character_place_id": spatial.get("current_place_id"),
        "character_place_label": (
            spatial.get("place_label") or spatial.get("target_place_label")
        ),
        "anchored_scene_place_id": anchored_scene_place_id,
        "spatial_continuity": spatial,
        "source_surfaces": sources,
        "source_count": len(sources),
        "consistent": len(sources) <= 1 or canonical_session is not None,
        "stores": copy.deepcopy(stores),
        "canonical_prefix": CANONICAL_COPRESENCE_PREFIX,
        "legacy_prefixes_accepted": list(LEGACY_COPRESENCE_PREFIXES),
    }


def describe_quiet_company_presentation(
    *,
    name: str,
    mode: str,
    unified: Mapping[str, Any],
) -> Optional[dict[str, Any]]:
    """User-facing quiet-company wording for a *remote* / *unconfirmed* scene.

    Returns ``None`` when the ordinary physical wording still applies
    (``at_shared_scene`` / ``apart``), so callers keep their existing four-mode
    descriptions unchanged.  The remote wording keeps the relationship and the
    online channel explicit while refusing to say the two are still at the same
    desk; it never claims the user is beside her, and never invents a companion.
    """

    locale = str(unified.get("copresence_locale") or COPRESENCE_LOCALE_APART)
    if locale not in (COPRESENCE_LOCALE_REMOTE, COPRESENCE_LOCALE_REUNION_PENDING):
        return None

    spatial = unified.get("spatial_continuity")
    spatial = spatial if isinstance(spatial, Mapping) else {}
    journey_state = str(spatial.get("journey_state") or "")
    place_label = unified.get("character_place_label") or spatial.get("place_label")
    target_label = spatial.get("target_place_label") or place_label

    if locale == COPRESENCE_LOCALE_REMOTE:
        if journey_state == "in_transit":
            where = (
                f"正往{target_label}去、路上还没到"
                if target_label
                else "还在路上"
            )
        elif place_label:
            where = f"人已经在{place_label}"
        else:
            where = "人在外面"
        if mode == "focused_do_not_disturb":
            line = (
                f"{name}挂着专注勿扰的木牌继续手头的事，不过{where}；"
                f"除非紧急，先不打扰。"
            )
        elif mode == "break_chat":
            line = (
                f"{name}出门了，{where}，愿意的话可以线上聊几句；"
                f"桌边那种面对面闲聊这会儿没有。"
            )
        else:
            line = (
                f"{name}还在安静做自己的事，不过{where}；"
                f"你们仍可线上联系，但这会儿不是同桌共处。"
            )
        return {
            "copresence_locale": locale,
            "status_line": line,
            "physical_copresence": False,
            "in_room": False,
            "reunion_confirmed": True,
            "reason_code": unified.get("reunion_reason_code"),
        }

    line = (
        f"{name}已经回到家里，但先前那场共处是在出门前开的，"
        f"不能据此说你们又坐回了同一张桌；想再坐到一起，需要一次新的确认。"
    )
    return {
        "copresence_locale": locale,
        "status_line": line,
        "physical_copresence": False,
        "in_room": False,
        "reunion_confirmed": False,
        "reason_code": unified.get("reunion_reason_code"),
    }


# ---------------------------------------------------------------------------------------------
# Peer writers (only for files that already exist)
# ---------------------------------------------------------------------------------------------


def _import_stance_view() -> Any:
    try:
        from components.phone import stance_containment_view as view
        return view
    except Exception:  # pragma: no cover - flat layout fallback
        phone_dir = _REPO_ROOT / "components" / "phone"
        if str(phone_dir) not in sys.path:
            sys.path.insert(0, str(phone_dir))
        import stance_containment_view as view  # type: ignore[no-redef]
        return view


def _import_ecology() -> Any:
    import v03_embodied_npc_ecology as ecology  # noqa: F401
    return ecology


def _stance_mode_for_presence(presence: str, mode: Optional[str]) -> str:
    if mode in ("quiet_parallel", "focused_do_not_disturb", "break_chat"):
        return str(mode)
    if presence == "absent":
        return STANCE_MODE_OFF
    return "quiet_parallel"


def _write_stance_peer(
    root: Path,
    *,
    active: bool,
    presence: str,
    mode: Optional[str],
    session_id: Optional[str],
    now_iso: str,
) -> dict[str, Any]:
    path = stance_state_path(root)
    if not path.is_file() or path.is_symlink():
        return {"surface": SURFACE_STANCE, "synced": False, "reason_code": "PEER_ABSENT"}
    view = _import_stance_view()
    with _tx.state_file_lock(path):
        state, reason = view.read_stance_containment_state(root)
        if reason is not None:
            return {"surface": SURFACE_STANCE, "synced": False, "reason_code": reason}
        desk = state.get("desk_table_domain")
        if not isinstance(desk, dict) or not isinstance(desk.get("copresence"), dict):
            return {
                "surface": SURFACE_STANCE,
                "synced": False,
                "reason_code": "STANCE_COPRESENCE_MISSING",
            }
        cp = desk["copresence"]
        if active:
            cp["mode"] = _stance_mode_for_presence(presence, mode)
            cp["session_id"] = cp.get("session_id") or session_id
            cp["started_at"] = cp.get("started_at") or now_iso
            cp["last_changed_by"] = cp.get("last_changed_by") or "unified_sync"
            cp["pending_proposal"] = None
        else:
            cp["mode"] = STANCE_MODE_OFF
            cp["session_id"] = None
            cp["attached_to_activity_id"] = None
            cp["started_at"] = None
            cp["expected_end_at"] = None
            cp["declared_minutes"] = None
            cp["last_changed_by"] = "unified_sync"
            cp["last_exit_by"] = "unified_sync"
            cp["last_exit_at"] = now_iso
            cp["pending_proposal"] = None
        state["revision"] = int(state.get("revision") or 0) + 1
        state["updated_at"] = now_iso
        written = view.write_stance_containment_state(root, state)
    return {
        "surface": SURFACE_STANCE,
        "synced": True,
        "reason_code": None,
        "mode": written["desk_table_domain"]["copresence"]["mode"],
        "session_id": written["desk_table_domain"]["copresence"]["session_id"],
    }


def _write_embodied_peer(
    root: Path,
    *,
    active: bool,
    presence: str,
    session_id: Optional[str],
    now_iso: str,
) -> dict[str, Any]:
    path = embodied_state_path(root)
    if not path.is_file() or path.is_symlink():
        return {"surface": SURFACE_EMBODIED, "synced": False, "reason_code": "PEER_ABSENT"}
    ecology = _import_ecology()
    with _tx.state_file_lock(path):
        state = ecology.load_state_readonly(root)
        target_presence = presence if active else "absent"
        if target_presence not in getattr(ecology, "PARTNER_PRESENCE_MODES", ()):
            target_presence = "beside_at_desk" if active else "absent"
        result = ecology.apply_set_partner_presence(
            state,
            presence_mode=target_presence,
            actor_side="partner",
            now_iso=now_iso,
        )
        contact = state.get("embodied_contact")
        if isinstance(contact, dict) and active and session_id:
            cps = contact.get("copresence_session")
            if isinstance(cps, dict):
                cps["session_id"] = cps.get("session_id") or session_id
        state["revision"] = int(state.get("revision") or 0) + 1
        state["updated_at"] = now_iso
        ecology.save_state_atomic(root, state)
    return {
        "surface": SURFACE_EMBODIED,
        "synced": True,
        "reason_code": None,
        "presence": result.get("partner_presence"),
        "released_contact": bool(result.get("contact_auto_released")),
        "freed_hand_slots": list(result.get("freed_hand_slots") or []),
        "session_id": (result.get("copresence_session") or {}).get("session_id")
        if isinstance(result.get("copresence_session"), Mapping)
        else None,
    }


def _write_life_peer(
    root: Path,
    *,
    active: bool,
    mode: Optional[str],
    session_id: Optional[str],
    now_iso: str,
) -> dict[str, Any]:
    path = life_state_path(root)
    if not path.is_file() or path.is_symlink():
        return {"surface": SURFACE_LIFE, "synced": False, "reason_code": "PEER_ABSENT"}
    with _tx.state_file_lock(path):
        doc = _read_json_mapping(path)
        if doc is None:
            return {
                "surface": SURFACE_LIFE,
                "synced": False,
                "reason_code": "LIFE_CO_PRESENCE_UNREADABLE",
            }
        if active:
            doc["state"] = "OPEN"
            doc.setdefault("opened_at", now_iso)
            doc["session_id"] = canonical_copresence_id(session_id) or doc.get("session_id")
            # Only the Life owner's own mode words may rewrite its slot; a phone-side
            # bracket word (``quiet_parallel`` / ``attached``) must not leak into it.
            if mode in ("FINITE_CO_PRESENCE", "PRIVATE_INTIMATE"):
                doc["mode"] = mode
        else:
            doc["state"] = "CLOSED"
            doc["closed_at"] = now_iso
            current = doc.get("session_id")
            if current:
                doc["last_session_id"] = canonical_copresence_id(current)
        _tx.atomic_write_json(path, doc)
    return {
        "surface": SURFACE_LIFE,
        "synced": True,
        "reason_code": None,
        "session_state": doc.get("state"),
        "session_id": doc.get("session_id"),
    }


# ---------------------------------------------------------------------------------------------
# Cross-surface sync
# ---------------------------------------------------------------------------------------------


def sync_copresence_across_surfaces(
    day_root: Path | str,
    *,
    source_surface: str,
    active: bool,
    presence: str,
    mode: Optional[str] = None,
    session_id: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Propagate one explicit co-presence transition to the existing peer surfaces.

    The source surface is never re-written (its own owner already did that).  A peer
    state file is only touched when it already exists, so a read-only or empty instance
    is never given a state file it did not have.  When the transition is a departure
    (``active is False``) the embodied peer is always asked to go ``absent`` -- which
    releases any active hand/contact lock -- and an ACTIVE adult scene permit is paused.
    """

    if source_surface not in SOURCE_SURFACES:
        raise ValueError("unknown source_surface: %r" % (source_surface,))
    root = Path(day_root)
    resolved_now = str(now_iso).strip() if now_iso else _now_iso_default()
    canonical_session = canonical_copresence_id(session_id)
    active_flag = bool(active)
    presence_word = str(presence or "").strip() or ("present" if active_flag else "absent")
    cascade_departure = (not active_flag) and presence_word == "absent"

    # One in-flight sync per (thread, root): a peer writer that ever called back into
    # this function would be skipped instead of recursing across surfaces.
    guard_key = str(root.resolve() if root.exists() else root)
    in_flight = _in_flight()
    if guard_key in in_flight:
        return {
            "ok": True,
            "schema": SYNC_SCHEMA,
            "source_surface": source_surface,
            "reentrant": True,
            "reason_code": "REENTRANT_SYNC_SKIPPED",
            "synced_surfaces": [],
            "skipped_surfaces": [],
            "cascaded_departure": False,
            "adult_permit_cascade": {"cascaded": False, "paused_permit_ids": []},
        }
    in_flight.add(guard_key)
    try:
        results: list[dict[str, Any]] = []
        # A proposal/decline is not a transition: nothing is entered and nobody left.
        should_propagate = active_flag or cascade_departure
        for target in SOURCE_SURFACES:
            if target == source_surface:
                continue
            if not should_propagate:
                results.append(
                    {
                        "surface": target,
                        "synced": False,
                        "reason_code": "NO_TRANSITION",
                    }
                )
                continue
            if target == SURFACE_STANCE:
                results.append(
                    _write_stance_peer(
                        root,
                        active=active_flag,
                        presence=presence_word,
                        mode=mode,
                        session_id=canonical_session,
                        now_iso=resolved_now,
                    )
                )
            elif target == SURFACE_EMBODIED:
                results.append(
                    _write_embodied_peer(
                        root,
                        active=active_flag,
                        presence=presence_word,
                        session_id=canonical_session,
                        now_iso=resolved_now,
                    )
                )
            else:
                results.append(
                    _write_life_peer(
                        root,
                        active=active_flag,
                        mode=mode,
                        session_id=canonical_session,
                        now_iso=resolved_now,
                    )
                )

        permit_cascade: dict[str, Any] = {"cascaded": False, "paused_permit_ids": []}
        if cascade_departure:
            try:
                view = _import_stance_view()
                permit_cascade = view.cascade_pause_adult_scene_permit(
                    root, now_iso=resolved_now, reason="COPRESENCE_UNIFIED_EXIT"
                )
            except Exception as exc:  # defensive: a peer failure must never break the owner
                permit_cascade = {
                    "cascaded": False,
                    "paused_permit_ids": [],
                    "reason_code": "ADULT_PERMIT_CASCADE_FAILED",
                    "detail": "%s: %s" % (type(exc).__name__, exc),
                }

        synced = [row["surface"] for row in results if row.get("synced")]
        skipped = [row["surface"] for row in results if not row.get("synced")]
        return {
            "ok": True,
            "schema": SYNC_SCHEMA,
            "source_surface": source_surface,
            "active": active_flag,
            "presence": presence_word,
            "mode": mode,
            "session_id": canonical_session,
            "reentrant": False,
            "reason_code": None,
            "synced_surfaces": synced,
            "skipped_surfaces": skipped,
            "surface_results": results,
            "cascaded_departure": bool(cascade_departure),
            "adult_permit_cascade": permit_cascade,
            "read_only_projection": False,
        }
    finally:
        in_flight.discard(guard_key)


# ---------------------------------------------------------------------------------------------
# Ch.93: LAN bedside window mode & multi-device presence arbitration
# ---------------------------------------------------------------------------------------------


def _read_bedside_slice(root: Path) -> dict[str, Any]:
    """100% zero-write read of LAN bedside window mode state."""
    path = bedside_state_path(root)
    empty: dict[str, Any] = {
        "enabled": False,
        "mode": STANCE_MODE_OFF,
        "channel": None,
        "low_disturbance": False,
        "dim_screen": False,
        "quiet_audio": False,
        "proactive_interrupts_suppressed": False,
        "device_id": None,
        "session_id": None,
        "updated_at": None,
        "revision": 0,
        "state_available": False,
        "reason_code": "BEDSIDE_STATE_ABSENT",
    }
    if path.is_symlink():
        empty["reason_code"] = "BEDSIDE_STATE_SYMLINK"
        return empty
    doc = _read_json_mapping(path)
    if doc is None:
        return empty
    enabled = bool(doc.get("enabled", False)) and str(doc.get("mode") or STANCE_MODE_OFF) == DEVICE_CHANNEL_LAN_BEDSIDE
    low_dist = bool(doc.get("low_disturbance", True)) if enabled else False
    return {
        "enabled": enabled,
        "mode": DEVICE_CHANNEL_LAN_BEDSIDE if enabled else STANCE_MODE_OFF,
        "channel": DEVICE_CHANNEL_LAN_BEDSIDE if enabled else None,
        "low_disturbance": low_dist,
        "dim_screen": bool(doc.get("dim_screen", True)) if enabled else False,
        "quiet_audio": bool(doc.get("quiet_audio", True)) if enabled else False,
        "proactive_interrupts_suppressed": bool(enabled and low_dist),
        "device_id": str(doc["device_id"]) if doc.get("device_id") else None,
        "session_id": canonical_copresence_id(doc.get("session_id")) if enabled else None,
        "updated_at": doc.get("updated_at"),
        "revision": int(doc.get("revision") or 0),
        "state_available": True,
        "reason_code": None,
    }


def set_bedside_window_mode(
    day_root: Path | str,
    *,
    enabled: Optional[bool] = None,
    mode: Optional[str] = None,
    device_id: Optional[str] = None,
    low_disturbance: bool = True,
    dim_screen: bool = True,
    quiet_audio: bool = True,
    session_id: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Explicitly enable or disable Ch.93 low-disturbance LAN bedside window mode.

    Persists atomically to ``<day_root>/phone/v03_bedside_presence.json`` under
    ``state_file_lock`` with symlink guards and zero model calls.
    """
    if mode is not None:
        if not isinstance(mode, str):
            raise ValueError("BEDSIDE_MODE_INVALID")
        mode_norm = mode.strip().lower()
        if mode_norm not in BEDSIDE_MODES:
            raise ValueError(f"BEDSIDE_MODE_INVALID:{mode}")
        if enabled is not None:
            if not isinstance(enabled, bool):
                raise ValueError("BEDSIDE_ENABLED_INVALID")
            if enabled and mode_norm == STANCE_MODE_OFF:
                raise ValueError("BEDSIDE_MODE_CONFLICT")
            if not enabled and mode_norm == DEVICE_CHANNEL_LAN_BEDSIDE:
                raise ValueError("BEDSIDE_MODE_CONFLICT")
        enabled_flag = mode_norm == DEVICE_CHANNEL_LAN_BEDSIDE
    else:
        if enabled is not None and not isinstance(enabled, bool):
            raise ValueError("BEDSIDE_ENABLED_INVALID")
        enabled_flag = True if enabled is None else bool(enabled)
        mode_norm = DEVICE_CHANNEL_LAN_BEDSIDE if enabled_flag else STANCE_MODE_OFF

    clean_device_id: Optional[str] = None
    if device_id is not None:
        if not isinstance(device_id, str) or "\x00" in device_id:
            raise ValueError("BEDSIDE_DEVICE_ID_INVALID")
        stripped = device_id.strip()
        if len(stripped) > 80:
            raise ValueError("BEDSIDE_DEVICE_ID_INVALID")
        clean_device_id = stripped or None

    root = Path(day_root)
    phone_dir = root / "phone"
    path = bedside_state_path(root)
    for guard_path in (root, phone_dir, path):
        if guard_path.exists() and guard_path.is_symlink():
            raise ValueError("BEDSIDE_STATE_SYMLINK")

    resolved_now = str(now_iso).strip() if now_iso else _now_iso_default()
    canonical_sid = canonical_copresence_id(session_id) if enabled_flag else None

    with _tx.state_file_lock(path):
        existing = _read_json_mapping(path) or {}
        next_rev = int(existing.get("revision") or 0) + 1
        low_dist_val = bool(low_disturbance) if enabled_flag else False
        doc: dict[str, Any] = {
            "schema": BEDSIDE_SCHEMA,
            "revision": next_rev,
            "updated_at": resolved_now,
            "enabled": enabled_flag,
            "mode": mode_norm,
            "channel": DEVICE_CHANNEL_LAN_BEDSIDE if enabled_flag else None,
            "low_disturbance": low_dist_val,
            "dim_screen": bool(dim_screen) if enabled_flag else False,
            "quiet_audio": bool(quiet_audio) if enabled_flag else False,
            "proactive_interrupts_suppressed": bool(enabled_flag and low_dist_val),
            "device_id": clean_device_id if enabled_flag else None,
            "session_id": canonical_sid,
        }
        _tx.atomic_write_json(path, doc)

    return {
        "ok": True,
        "schema": BEDSIDE_SCHEMA,
        "llm_calls": 0,
        **doc,
    }


def arbitrate_multidevice_presence_readonly(
    day_root: Path | str,
    *,
    now_iso: Optional[str] = None,
    active_channels: Optional[list[str] | tuple[str, ...] | Mapping[str, Any]] = None,
    desktop_active: Optional[bool] = None,
    lan_bedside_active: Optional[bool] = None,
    remote_phone_active: Optional[bool] = None,
) -> dict[str, Any]:
    """Arbitrate presence across ``desktop_in_room``, ``lan_bedside``, and ``remote_phone_message``.

    Strictly 100% zero-write: creates no files, locks, or directories when state is absent.
    Priority order: ``desktop_in_room`` > ``lan_bedside`` (low-disturbance bedside mode)
    > ``remote_phone_message``.
    """
    root = Path(day_root)
    unified = read_unified_copresence_readonly(root, now_iso=now_iso)
    bedside = _read_bedside_slice(root)

    explicit_map: dict[str, bool] = {}
    if active_channels is not None:
        if isinstance(active_channels, Mapping):
            for ch_name, ch_val in active_channels.items():
                key = str(ch_name).strip()
                if key not in DEVICE_CHANNELS:
                    raise ValueError(f"UNKNOWN_DEVICE_CHANNEL:{key}")
                explicit_map[key] = bool(ch_val)
        elif isinstance(active_channels, (list, tuple, set, frozenset)):
            seen: set[str] = set()
            for item in active_channels:
                key = str(item).strip()
                if key not in DEVICE_CHANNELS:
                    raise ValueError(f"UNKNOWN_DEVICE_CHANNEL:{key}")
                seen.add(key)
            for ch in DEVICE_CHANNELS:
                explicit_map[ch] = ch in seen
        else:
            raise ValueError("ACTIVE_CHANNELS_INVALID")

    desktop_on = (
        bool(desktop_active)
        if desktop_active is not None
        else (
            explicit_map[DEVICE_CHANNEL_DESKTOP]
            if DEVICE_CHANNEL_DESKTOP in explicit_map
            else (
                bool(unified.get("active"))
                and bool(unified.get("in_room", True))
            )
        )
    )
    bedside_on = (
        bool(lan_bedside_active)
        if lan_bedside_active is not None
        else (
            explicit_map[DEVICE_CHANNEL_LAN_BEDSIDE]
            if DEVICE_CHANNEL_LAN_BEDSIDE in explicit_map
            else bool(bedside.get("enabled"))
        )
    )
    remote_on = (
        bool(remote_phone_active)
        if remote_phone_active is not None
        else (
            explicit_map[DEVICE_CHANNEL_REMOTE_PHONE]
            if DEVICE_CHANNEL_REMOTE_PHONE in explicit_map
            else (
                unified.get("copresence_locale")
                == COPRESENCE_LOCALE_REMOTE
            )
        )
    )

    channels_map = {
        DEVICE_CHANNEL_DESKTOP: desktop_on,
        DEVICE_CHANNEL_LAN_BEDSIDE: bedside_on,
        DEVICE_CHANNEL_REMOTE_PHONE: remote_on,
    }
    detected = [ch for ch in DEVICE_CHANNELS if channels_map[ch]]

    bedside_low_disturbance = (
        bool(bedside.get("low_disturbance", True))
        if bedside.get("state_available")
        else True
    )
    bedside_dim = (
        bool(bedside.get("dim_screen", True))
        if bedside.get("state_available")
        else True
    )
    bedside_quiet = (
        bool(bedside.get("quiet_audio", True))
        if bedside.get("state_available")
        else True
    )

    if desktop_on:
        winning: Optional[str] = DEVICE_CHANNEL_DESKTOP
        suppressed = [ch for ch in detected if ch != DEVICE_CHANNEL_DESKTOP]
        in_room = True
        low_dist = False
        delivery_policy = "in_room_direct"
        reason = "DESKTOP_IN_ROOM_PRIORITY"
    elif bedside_on:
        winning = DEVICE_CHANNEL_LAN_BEDSIDE
        suppressed = [ch for ch in detected if ch != DEVICE_CHANNEL_LAN_BEDSIDE]
        in_room = False
        low_dist = bedside_low_disturbance
        delivery_policy = "bedside_low_disturbance"
        reason = "LAN_BEDSIDE_LOW_DISTURBANCE"
    elif remote_on:
        winning = DEVICE_CHANNEL_REMOTE_PHONE
        suppressed = []
        in_room = False
        low_dist = False
        delivery_policy = "remote_async_message"
        reason = "REMOTE_PHONE_MESSAGE_ONLY"
    else:
        winning = None
        suppressed = []
        in_room = False
        low_dist = False
        delivery_policy = "idle_remote_fallback"
        reason = "NO_ACTIVE_DEVICE"

    return {
        "schema": ARBITRATION_SCHEMA,
        "read_only": True,
        "zero_write": True,
        "llm_calls": 0,
        "winning_channel": winning,
        "primary_channel": winning,
        "active_channel": winning,
        "fallback_channel": DEVICE_CHANNEL_REMOTE_PHONE if winning is None else winning,
        "detected_channels": detected,
        "suppressed_channels": suppressed,
        "channels": channels_map,
        "in_room_copresence": in_room,
        "low_disturbance": low_dist,
        "proactive_interrupts_suppressed": bool(winning == DEVICE_CHANNEL_LAN_BEDSIDE and low_dist),
        "delivery_policy": delivery_policy,
        "arbitration_reason": reason,
        "bedside": {
            "enabled": bedside_on,
            "mode": DEVICE_CHANNEL_LAN_BEDSIDE if bedside_on else STANCE_MODE_OFF,
            "low_disturbance": bedside_low_disturbance if bedside_on else False,
            "dim_screen": bedside_dim if bedside_on else False,
            "quiet_audio": bedside_quiet if bedside_on else False,
            "proactive_interrupts_suppressed": bool(bedside_on and bedside_low_disturbance),
            "device_id": bedside.get("device_id"),
            "session_id": bedside.get("session_id"),
            "state_available": bool(bedside.get("state_available")),
        },
        "unified_copresence": unified,
    }


__all__ = [
    "ARBITRATION_SCHEMA",
    "BEDSIDE_FILENAME",
    "BEDSIDE_MODES",
    "BEDSIDE_SCHEMA",
    "CANONICAL_COPRESENCE_PREFIX",
    "DEVICE_CHANNELS",
    "DEVICE_CHANNEL_DESKTOP",
    "DEVICE_CHANNEL_LAN_BEDSIDE",
    "DEVICE_CHANNEL_REMOTE_PHONE",
    "COPRESENCE_LOCALE_APART",
    "COPRESENCE_LOCALE_REMOTE",
    "COPRESENCE_LOCALE_REUNION_PENDING",
    "COPRESENCE_LOCALE_SHARED",
    "HOME_GROUND_PLACE_IDS",
    "LEGACY_COPRESENCE_PREFIXES",
    "NEIGHBORHOOD_STATE_REL",
    "SOURCE_SURFACES",
    "SPATIAL_SCHEMA",
    "SURFACE_EMBODIED",
    "SURFACE_LIFE",
    "SURFACE_STANCE",
    "SYNC_SCHEMA",
    "UNIFIED_SCHEMA",
    "arbitrate_multidevice_presence_readonly",
    "bedside_state_path",
    "canonical_copresence_id",
    "copresence_id_aliases",
    "describe_quiet_company_presentation",
    "embodied_state_path",
    "life_state_path",
    "read_subject_spatial_continuity_readonly",
    "read_unified_copresence_readonly",
    "resolve_life_state_root",
    "set_bedside_window_mode",
    "stance_state_path",
    "sync_copresence_across_surfaces",
]
