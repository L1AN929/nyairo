#!/usr/bin/env python3
"""Deterministic Shiomi City travel and home-delivery timing primitives."""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
import time
from collections.abc import Mapping, Sequence
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator, Optional

import world_foundation as wf
import world_runtime_data as wrd
import world_timeline as wt
#: 业务日界唯一权威（19 章 §一.4）：默认时区与预算同源（固定偏移 +08:00，可配置）。
import business_day_key as _bdk

try:
    import fcntl
except ImportError:  # pragma: no cover - production is POSIX
    fcntl = None

try:  # Windows equivalent of ``flock``: lock one byte of the same lock file.
    import msvcrt
except ImportError:  # pragma: no cover - POSIX
    msvcrt = None


TRAVEL_FEATURE_ENV = "CHIYO_WORLD_TRAVEL_TIME_ENABLED"
DELIVERY_FEATURE_ENV = "CHIYO_WORLD_DELIVERY_TIME_ENABLED"
WORLD_ID = "shiomi_city"
#: 业务日界唯一权威（19 章 §一.4）：默认时区与预算同源（固定偏移 +08:00，可配置）。
WORLD_TIMEZONE = _bdk.DEFAULT_BUSINESS_TZ_LABEL
SCHEMA_VERSION = "world.travel_delivery.v1"
TRAVEL_MODE_WALK = "WALK"
TRAVEL_STATUS_IN_PROGRESS = "IN_PROGRESS"
TRAVEL_STATUS_ARRIVED = "ARRIVED"
TRAVEL_PROJECTION_KIND = "shiomi_world_travel"
STATE_FILENAME = "world_travel_delivery.json"
ROUTE_REVISION = "shiomi-walk-v1"
DELIVERY_MODE = "LOCAL_HOME_DELIVERY"
DELIVERY_DURATION_SECONDS = 2 * 60 * 60
MAX_TRAVELS = 64
MAX_ID_LENGTH = 160
MAX_TEXT_LENGTH = 240

# One deterministic duration for each existing adjacent graph edge.
WALKING_DURATIONS: dict[tuple[str, str], int] = {
    ("home", "nearby_street"): 300,
    ("nearby_street", "home"): 300,
    ("nearby_street", "convenience_store"): 300,
    ("convenience_store", "nearby_street"): 300,
    ("nearby_street", "school"): 780,
    ("school", "nearby_street"): 780,
    ("nearby_street", "park"): 540,
    ("park", "nearby_street"): 540,
    ("nearby_street", "home_goods_store"): 720,
    ("home_goods_store", "nearby_street"): 720,
}

_TRUE_VALUES = frozenset({"1", "true", "yes", "on"})
_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,159}$")
_STATE_KEYS = frozenset({"schema_version", "world_id", "revision", "travels"})
_TRAVEL_KEYS = frozenset(
    {
        "travel_id",
        "execution_id",
        "actor",
        "origin_location_id",
        "destination_location_id",
        "started_at",
        "expected_arrival_at",
        "arrived_at",
        "travel_mode",
        "route_id",
        "route_revision",
        "route_duration_seconds",
        "status",
        "provenance",
    }
)
_VALID_STATUSES = frozenset({TRAVEL_STATUS_IN_PROGRESS, TRAVEL_STATUS_ARRIVED})


class TravelDeliveryError(ValueError):
    """A travel or delivery contract is malformed or unavailable."""


def _copy_json(value: Any) -> Any:
    try:
        return json.loads(
            json.dumps(
                value,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
                allow_nan=False,
            )
        )
    except (TypeError, ValueError) as exc:
        raise TravelDeliveryError("value is not bounded JSON") from exc


def _truthy(value: Any) -> bool:
    return str(value or "").strip().lower() in _TRUE_VALUES


def travel_enabled(environment: Optional[Mapping[str, str]] = None) -> bool:
    return _truthy((environment or os.environ).get(TRAVEL_FEATURE_ENV))


def delivery_enabled(environment: Optional[Mapping[str, str]] = None) -> bool:
    return _truthy((environment or os.environ).get(DELIVERY_FEATURE_ENV))


def feature_enabled(environment: Optional[Mapping[str, str]] = None) -> bool:
    return travel_enabled(environment)


def _home(hermes_home: Optional[Path | str] = None) -> Path:
    raw = hermes_home if hermes_home is not None else os.environ.get("HERMES_HOME")
    path = Path(raw).expanduser() if raw else Path.home() / ".hermes"
    if not path.is_absolute():
        raise TravelDeliveryError("hermes_home must be absolute")
    return path


def state_path(hermes_home: Optional[Path | str] = None) -> Path:
    return _home(hermes_home) / "data" / "world" / STATE_FILENAME


def world_state_path(hermes_home: Optional[Path | str] = None) -> Path:
    return _home(hermes_home) / "data" / "world" / "world_state.json"


def timeline_path(hermes_home: Optional[Path | str] = None) -> Path:
    return _home(hermes_home) / "data" / "world" / "world_timeline.json"


def _text(value: Any, field: str, maximum: int = MAX_TEXT_LENGTH) -> str:
    if not isinstance(value, str):
        raise TravelDeliveryError(f"{field} must be a string")
    result = value.strip()
    if (
        not result
        or len(result) > maximum
        or any(char in result for char in "\r\n\x00")
    ):
        raise TravelDeliveryError(f"{field} is invalid")
    return result


def _id(value: Any, field: str) -> str:
    result = _text(value, field, MAX_ID_LENGTH)
    if not _ID_RE.fullmatch(result):
        raise TravelDeliveryError(f"{field} has invalid characters")
    return result


def _timestamp(value: Any = None, field: str = "timestamp") -> str:
    if value is None:
        instant = datetime.now(timezone.utc)
    elif isinstance(value, datetime):
        instant = value
    else:
        text = _text(value, field, 96)
        normalized = text[:-1] + "+00:00" if text.endswith(("Z", "z")) else text
        try:
            instant = datetime.fromisoformat(normalized)
        except ValueError as exc:
            raise TravelDeliveryError(f"{field} must be ISO datetime") from exc
    if instant.tzinfo is None or instant.utcoffset() is None:
        raise TravelDeliveryError(f"{field} must include timezone")
    return instant.astimezone(timezone.utc).isoformat(timespec="seconds").replace(
        "+00:00", "Z"
    )


def _instant(value: Any = None, field: str = "now") -> datetime:
    normalized = _timestamp(value, field)
    return datetime.fromisoformat(normalized.replace("Z", "+00:00"))


def route_duration_seconds(
    origin_location_id: Any,
    destination_location_id: Any,
    environment: Optional[Mapping[str, str]] = None,
) -> Optional[int]:
    try:
        origin = _id(origin_location_id, "origin_location_id")
        destination = _id(destination_location_id, "destination_location_id")
    except TravelDeliveryError:
        return None
    world = wrd.active_world(environment)
    return world.route_duration_seconds(origin, destination)


def route_id_for(
    origin_location_id: Any,
    destination_location_id: Any,
    environment: Optional[Mapping[str, str]] = None,
) -> str:
    origin = _id(origin_location_id, "origin_location_id")
    destination = _id(destination_location_id, "destination_location_id")
    world = wrd.active_world(environment)
    if world.route_duration_seconds(origin, destination) is None:
        raise TravelDeliveryError("route is not a V1 walking edge")
    return f"{origin}->{destination}"


def direct_execution_id(
    origin_location_id: Any,
    destination_location_id: Any,
    world_revision: Any,
) -> str:
    material = "|".join(
        (
            _id(origin_location_id, "origin_location_id"),
            _id(destination_location_id, "destination_location_id"),
            str(world_revision),
        )
    )
    return "world-direct-" + hashlib.sha256(material.encode("utf-8")).hexdigest()


def _stable_id(
    execution_id: str,
    origin: str,
    destination: str,
    route_revision: str,
) -> str:
    material = "|".join((execution_id, origin, destination, route_revision))
    return "travel-" + hashlib.sha256(material.encode("utf-8")).hexdigest()


def _validate_travel(
    value: Any, environment: Optional[Mapping[str, str]] = None
) -> dict[str, Any]:
    if not isinstance(value, Mapping) or set(value) != _TRAVEL_KEYS:
        raise TravelDeliveryError("travel record has an invalid strict shape")
    world = wrd.active_world(environment)
    route_revision = world.route_revision
    travel_id = _id(value.get("travel_id"), "travel_id")
    execution_id = _id(value.get("execution_id"), "execution_id")
    origin = _id(value.get("origin_location_id"), "origin_location_id")
    destination = _id(value.get("destination_location_id"), "destination_location_id")
    if origin == destination:
        raise TravelDeliveryError("travel origin and destination must differ")
    duration = value.get("route_duration_seconds")
    if isinstance(duration, bool) or not isinstance(duration, int) or duration <= 0:
        raise TravelDeliveryError("route_duration_seconds is invalid")
    if route_duration_seconds(origin, destination, environment) != duration:
        raise TravelDeliveryError("route duration does not match route authority")
    if value.get("actor") != "chiyo":
        raise TravelDeliveryError("travel actor is invalid")
    if value.get("travel_mode") != TRAVEL_MODE_WALK:
        raise TravelDeliveryError("travel mode is invalid")
    route_id = _text(value.get("route_id"), "route_id", MAX_TEXT_LENGTH)
    if route_id != f"{origin}->{destination}":
        raise TravelDeliveryError("route_id is invalid")
    if value.get("route_revision") != route_revision:
        raise TravelDeliveryError("route_revision is invalid")
    if value.get("provenance") != "verified_main_self_move_to":
        raise TravelDeliveryError("travel provenance is invalid")
    started_at = _timestamp(value.get("started_at"), "started_at")
    expected = _timestamp(value.get("expected_arrival_at"), "expected_arrival_at")
    if _instant(expected) <= _instant(started_at):
        raise TravelDeliveryError("expected_arrival_at must be later than started_at")
    status = value.get("status")
    if status not in _VALID_STATUSES:
        raise TravelDeliveryError("travel status is invalid")
    arrived_at = value.get("arrived_at")
    if status == TRAVEL_STATUS_IN_PROGRESS:
        if arrived_at is not None:
            raise TravelDeliveryError("in-progress travel cannot have arrived_at")
    else:
        if arrived_at is None:
            raise TravelDeliveryError("arrived travel must have arrived_at")
        arrived_at = _timestamp(arrived_at, "arrived_at")
        if _instant(arrived_at) < _instant(expected):
            raise TravelDeliveryError("arrived_at precedes expected arrival")
    if travel_id != _stable_id(execution_id, origin, destination, route_revision):
        raise TravelDeliveryError("travel_id is not stable")
    return {
        "travel_id": travel_id,
        "execution_id": execution_id,
        "actor": "chiyo",
        "origin_location_id": origin,
        "destination_location_id": destination,
        "started_at": started_at,
        "expected_arrival_at": expected,
        "arrived_at": arrived_at,
        "travel_mode": TRAVEL_MODE_WALK,
        "route_id": route_id,
        "route_revision": route_revision,
        "route_duration_seconds": duration,
        "status": status,
        "provenance": "verified_main_self_move_to",
    }


def validate_state(
    value: Any, environment: Optional[Mapping[str, str]] = None
) -> dict[str, Any]:
    world = wrd.active_world(environment)
    if not isinstance(value, Mapping) or set(value) != _STATE_KEYS:
        raise TravelDeliveryError("travel state has an invalid strict shape")
    if value.get("schema_version") != SCHEMA_VERSION:
        raise TravelDeliveryError("travel state schema is unsupported")
    if value.get("world_id") != world.world_id:
        raise TravelDeliveryError("travel state world_id is invalid")
    revision = value.get("revision")
    if isinstance(revision, bool) or not isinstance(revision, int) or revision < 1:
        raise TravelDeliveryError("travel state revision is invalid")
    raw = value.get("travels")
    if (
        not isinstance(raw, Sequence)
        or isinstance(raw, (str, bytes, bytearray))
        or len(raw) > MAX_TRAVELS
    ):
        raise TravelDeliveryError("travel state travels are invalid")
    travels = [_validate_travel(item, environment) for item in raw]
    ids = [item["travel_id"] for item in travels]
    executions = [item["execution_id"] for item in travels]
    if len(ids) != len(set(ids)) or len(executions) != len(set(executions)):
        raise TravelDeliveryError("travel identities must be unique")
    return {
        "schema_version": SCHEMA_VERSION,
        "world_id": world.world_id,
        "revision": revision,
        "travels": travels,
    }


def _load(
    path: Path, environment: Optional[Mapping[str, str]] = None
) -> Optional[dict[str, Any]]:
    if not path.exists():
        return None
    try:
        return validate_state(
            json.loads(path.read_text(encoding="utf-8")), environment
        )
    except (OSError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise TravelDeliveryError("travel state cannot be read") from exc


def load_state(
    hermes_home: Optional[Path | str] = None,
    environment: Optional[Mapping[str, str]] = None,
) -> Optional[dict[str, Any]]:
    return _load(state_path(hermes_home), environment)


def _save(
    path: Path,
    state: Mapping[str, Any],
    environment: Optional[Mapping[str, str]] = None,
) -> dict[str, Any]:
    normalized = validate_state(state, environment)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = (
        json.dumps(
            normalized,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )
        + "\n"
    ).encode("utf-8")
    temporary: Optional[str] = None
    try:
        descriptor, temporary = tempfile.mkstemp(
            prefix=f".{path.name}.", dir=str(path.parent), text=False
        )
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
        temporary = None
        os.chmod(path, 0o600)
    except OSError as exc:
        raise TravelDeliveryError("travel state could not be atomically written") from exc
    finally:
        if temporary is not None:
            try:
                os.unlink(temporary)
            except OSError:
                pass
    return normalized


def _lock_acquire(handle) -> None:
    """Exclusive OS-level lock: ``flock`` on POSIX, one-byte ``msvcrt`` lock on Windows."""
    if fcntl is not None:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        return
    if msvcrt is None:  # pragma: no cover - neither backend
        raise TravelDeliveryError("travel state lock unavailable")
    handle.seek(0, os.SEEK_END)
    if handle.tell() == 0:
        handle.write(b"\0")
        handle.flush()
    handle.seek(0)
    while True:
        try:
            msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
            return
        except OSError:
            time.sleep(0.05)


def _lock_release(handle) -> None:
    if fcntl is not None:
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        return
    if msvcrt is not None:
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)


@contextmanager
def _lock(path: Path) -> Iterator[None]:
    if fcntl is None and msvcrt is None:
        raise TravelDeliveryError("travel state lock unavailable")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.with_name(path.name + ".lock").open("a+b") as handle:
        _lock_acquire(handle)
        try:
            yield
        finally:
            _lock_release(handle)


@contextmanager
def _world_lock(path: Path) -> Iterator[None]:
    if fcntl is None and msvcrt is None:
        raise TravelDeliveryError("world state lock unavailable")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.with_name(path.name + ".move.lock").open("a+b") as handle:
        _lock_acquire(handle)
        try:
            yield
        finally:
            _lock_release(handle)


def _empty_state(environment: Optional[Mapping[str, str]] = None) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "world_id": wrd.active_world(environment).world_id,
        "revision": 1,
        "travels": [],
    }


def _current_activity_status(
    hermes_home: Path, environment: Optional[Mapping[str, str]] = None
) -> Optional[str]:
    # 必须用本次请求环境：进程级 XINXI_DIR 会把另一个实例的活动状态串进来。
    values = os.environ if environment is None else environment
    raw_dir = values.get("XINXI_DIR")
    directory = Path(raw_dir).expanduser() if raw_dir else hermes_home / "xinxi"
    path = directory / "current_activity.json"
    if not path.exists():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, TypeError, ValueError, json.JSONDecodeError):
        return "unavailable"
    if not isinstance(payload, Mapping):
        return "unavailable"
    status = payload.get("status")
    return status.strip().lower() if isinstance(status, str) else "unavailable"


def _active_travel(state: Optional[Mapping[str, Any]]) -> Optional[dict[str, Any]]:
    if not isinstance(state, Mapping):
        return None
    for travel in state.get("travels", []):
        if isinstance(travel, Mapping) and travel.get("status") == TRAVEL_STATUS_IN_PROGRESS:
            return dict(travel)
    return None


def _timeline_process_id(travel_id: str) -> str:
    return "travel-process-" + hashlib.sha256(travel_id.encode("utf-8")).hexdigest()


def _travel_projection(
    travel: Mapping[str, Any],
    *,
    hermes_home: Path,
    now: Any = None,
    environment: Optional[Mapping[str, str]] = None,
) -> dict[str, Any]:
    normalized = _validate_travel(travel, environment)
    result: dict[str, Any] = {
        "kind": TRAVEL_PROJECTION_KIND,
        "status": (
            "in_progress"
            if normalized["status"] == TRAVEL_STATUS_IN_PROGRESS
            else "arrived"
        ),
        "travel_id": normalized["travel_id"],
        "origin_location_id": normalized["origin_location_id"],
        "destination_location_id": normalized["destination_location_id"],
        "started_at": normalized["started_at"],
        "expected_arrival_at": normalized["expected_arrival_at"],
        "arrived_at": normalized["arrived_at"],
        "travel_mode": normalized["travel_mode"],
        "route_id": normalized["route_id"],
        "route_revision": normalized["route_revision"],
        "route_duration_seconds": normalized["route_duration_seconds"],
    }
    timeline = wt.WorldTimelineStore(timeline_path(hermes_home)).load()
    if timeline is not None:
        process = next(
            (
                item
                for item in timeline["processes"]
                if item.get("process_id") == _timeline_process_id(normalized["travel_id"])
            ),
            None,
        )
        if process is not None:
            try:
                result["phase"] = wt.resolve_phase(process, _instant(now))
            except Exception:
                pass
    return _copy_json(result)


def plan_travel(
    *,
    origin_location_id: Any,
    destination_location_id: Any,
    hermes_home: Optional[Path | str] = None,
    environment: Optional[Mapping[str, str]] = None,
    now: Any = None,
) -> dict[str, Any]:
    """Validate one bounded WALK route without writing state."""

    if not travel_enabled(environment):
        return {
            "kind": TRAVEL_PROJECTION_KIND,
            "status": "disabled",
            "reason_code": "FEATURE_DISABLED",
        }
    try:
        origin = _id(origin_location_id, "origin_location_id")
        destination = _id(destination_location_id, "destination_location_id")
    except TravelDeliveryError:
        return {
            "kind": TRAVEL_PROJECTION_KIND,
            "status": "rejected",
            "reason_code": "INVALID_ROUTE",
        }
    duration = route_duration_seconds(origin, destination, environment)
    if duration is None:
        return {
            "kind": TRAVEL_PROJECTION_KIND,
            "status": "rejected",
            "reason_code": "ROUTE_NOT_REACHABLE",
            "origin_location_id": origin,
            "destination_location_id": destination,
        }
    activity_status = _current_activity_status(_home(hermes_home), environment)
    if activity_status == "unavailable":
        return {
            "kind": TRAVEL_PROJECTION_KIND,
            "status": "rejected",
            "reason_code": "CURRENT_ACTIVITY_UNAVAILABLE",
        }
    if activity_status == "active":
        return {
            "kind": TRAVEL_PROJECTION_KIND,
            "status": "rejected",
            "reason_code": "ACTIVE_ACTIVITY_CONFLICT",
        }
    state = load_state(hermes_home, environment)
    active = _active_travel(state)
    if active is not None:
        return {
            "kind": TRAVEL_PROJECTION_KIND,
            "status": "rejected",
            "reason_code": "TRAVEL_ALREADY_IN_PROGRESS",
            "travel": _travel_projection(
                active, hermes_home=_home(hermes_home), now=now, environment=environment
            ),
        }
    started = _instant(now)
    expected = started + timedelta(seconds=duration)
    return {
        "kind": TRAVEL_PROJECTION_KIND,
        "status": "ready",
        "reason_code": "ROUTE_READY",
        "origin_location_id": origin,
        "destination_location_id": destination,
        "travel_mode": TRAVEL_MODE_WALK,
        "route_id": f"{origin}->{destination}",
        "route_revision": ROUTE_REVISION,
        "route_duration_seconds": duration,
        "started_at": _timestamp(started, "started_at"),
        "expected_arrival_at": _timestamp(expected, "expected_arrival_at"),
    }


def ensure_travel_timeline_process(
    travel: Mapping[str, Any],
    *,
    hermes_home: Optional[Path | str] = None,
    destination_area_id: Optional[str] = None,
    environment: Optional[Mapping[str, str]] = None,
) -> dict[str, Any]:
    normalized = _validate_travel(travel, environment)
    home = _home(hermes_home)
    path = timeline_path(home)
    if not path.exists() or fcntl is None:
        return {"status": "unavailable", "reason_code": "TIMELINE_NOT_INITIALIZED"}
    process_id = _timeline_process_id(normalized["travel_id"])
    location_area = _text(
        destination_area_id or normalized["destination_location_id"],
        "destination_area_id",
        MAX_ID_LENGTH,
    )
    process = {
        "process_id": process_id,
        "kind": "world_travel_walk",
        "starts_at": normalized["started_at"],
        "expected_end_at": normalized["expected_arrival_at"],
        "location": {
            "place_id": normalized["destination_location_id"],
            "area_id": location_area,
        },
        "status_flags": {"cancelled": False},
        "metadata": {
            "travel_id": normalized["travel_id"],
            "execution_id": normalized["execution_id"],
            "mode": TRAVEL_MODE_WALK,
            "route_id": normalized["route_id"],
            "route_revision": normalized["route_revision"],
            "route_duration_seconds": normalized["route_duration_seconds"],
        },
    }
    lock_path = path.with_name(path.name + ".travel.lock")
    with lock_path.open("a+") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        try:
            store = wt.WorldTimelineStore(path)
            timeline = store.load()
            if timeline is None:
                return {"status": "unavailable", "reason_code": "TIMELINE_NOT_INITIALIZED"}
            if any(item.get("process_id") == process_id for item in timeline["processes"]):
                return {"status": "already_present", "process_id": process_id}
            updated = _copy_json(timeline)
            updated["revision"] = timeline["revision"] + 1
            updated["processes"].append(process)
            store.save(updated, expected_revision=updated["revision"])
            return {
                "status": "created",
                "process_id": process_id,
                "revision": updated["revision"],
            }
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def start_travel(
    *,
    execution_id: Any,
    origin_location_id: Any,
    destination_location_id: Any,
    destination_area_id: Optional[str] = None,
    hermes_home: Optional[Path | str] = None,
    environment: Optional[Mapping[str, str]] = None,
    now: Any = None,
) -> dict[str, Any]:
    """Durably start one WALK process; it does not change World location."""

    if not travel_enabled(environment):
        return {
            "kind": TRAVEL_PROJECTION_KIND,
            "status": "disabled",
            "reason_code": "FEATURE_DISABLED",
        }
    try:
        execution = _id(execution_id, "execution_id")
        origin = _id(origin_location_id, "origin_location_id")
        destination = _id(destination_location_id, "destination_location_id")
        route_revision = wrd.active_world(environment).route_revision
        duration = route_duration_seconds(origin, destination, environment)
        if duration is None:
            raise TravelDeliveryError("route is not reachable")
        started = _instant(now)
    except TravelDeliveryError as exc:
        return {
            "kind": TRAVEL_PROJECTION_KIND,
            "status": "rejected",
            "reason_code": "INVALID_TRAVEL_REQUEST",
            "error_type": type(exc).__name__,
        }
    expected = started + timedelta(seconds=duration)
    record = {
        "travel_id": _stable_id(execution, origin, destination, route_revision),
        "execution_id": execution,
        "actor": "chiyo",
        "origin_location_id": origin,
        "destination_location_id": destination,
        "started_at": _timestamp(started, "started_at"),
        "expected_arrival_at": _timestamp(expected, "expected_arrival_at"),
        "arrived_at": None,
        "travel_mode": TRAVEL_MODE_WALK,
        "route_id": f"{origin}->{destination}",
        "route_revision": route_revision,
        "route_duration_seconds": duration,
        "status": TRAVEL_STATUS_IN_PROGRESS,
        "provenance": "verified_main_self_move_to",
    }
    path = state_path(hermes_home)
    try:
        with _lock(path):
            state = _load(path, environment) or _empty_state(environment)
            existing = next(
                (item for item in state["travels"] if item["execution_id"] == execution),
                None,
            )
            if existing is not None:
                if (
                    existing["origin_location_id"] != origin
                    or existing["destination_location_id"] != destination
                ):
                    return {
                        "kind": TRAVEL_PROJECTION_KIND,
                        "status": "rejected",
                        "reason_code": "EXECUTION_ID_ROUTE_CONFLICT",
                    }
                projection = _travel_projection(
                    existing,
                    hermes_home=_home(hermes_home),
                    now=now,
                    environment=environment,
                )
                return {
                    **projection,
                    "status": "already_started",
                    "reason_code": "IDEMPOTENT_REPLAY",
                    "timeline_status": "already_present",
                }
            active = _active_travel(state)
            if active is not None:
                return {
                    "kind": TRAVEL_PROJECTION_KIND,
                    "status": "rejected",
                    "reason_code": "TRAVEL_ALREADY_IN_PROGRESS",
                }
            normalized = _validate_travel(record, environment)
            updated = dict(state)
            updated["revision"] = state["revision"] + 1
            updated["travels"] = [*state["travels"], normalized]
            _save(path, updated, environment)
        timeline_result = ensure_travel_timeline_process(
            normalized,
            hermes_home=hermes_home,
            destination_area_id=destination_area_id,
            environment=environment,
        )
        projection = _travel_projection(
            normalized,
            hermes_home=_home(hermes_home),
            now=now,
            environment=environment,
        )
        return {
            **projection,
            "status": "started",
            "reason_code": "TRAVEL_STARTED",
            "timeline_status": timeline_result.get("status"),
        }
    except TravelDeliveryError as exc:
        return {
            "kind": TRAVEL_PROJECTION_KIND,
            "status": "failed",
            "reason_code": "TRAVEL_STATE_ERROR",
            "error_type": type(exc).__name__,
        }


def observe_travel(
    *,
    hermes_home: Optional[Path | str] = None,
    environment: Optional[Mapping[str, str]] = None,
    now: Any = None,
) -> dict[str, Any]:
    if not travel_enabled(environment):
        return {
            "kind": TRAVEL_PROJECTION_KIND,
            "status": "disabled",
            "reason_code": "FEATURE_DISABLED",
        }
    state = load_state(hermes_home, environment)
    active = _active_travel(state)
    if active is None:
        return {"kind": TRAVEL_PROJECTION_KIND, "status": "none"}
    return _travel_projection(
        active, hermes_home=_home(hermes_home), now=now, environment=environment
    )


def realize_due_travel(
    *,
    hermes_home: Optional[Path | str] = None,
    environment: Optional[Mapping[str, str]] = None,
    now: Any = None,
) -> dict[str, Any]:
    """Materialize one due arrival with crash-safe, idempotent ordering."""

    if not travel_enabled(environment):
        return {
            "kind": TRAVEL_PROJECTION_KIND,
            "status": "disabled",
            "reason_code": "FEATURE_DISABLED",
        }
    home = _home(hermes_home)
    travel_path = state_path(home)
    if not travel_path.exists():
        return {"kind": TRAVEL_PROJECTION_KIND, "status": "none"}
    instant = _instant(now)
    world_path = world_state_path(home)
    try:
        # Arrival writers take world lock before travel lock.  MOVE_TO starts
        # while holding the same world lock, so lock acquisition is ordered.
        with _world_lock(world_path):
            with _lock(travel_path):
                state = _load(travel_path, environment)
                active = _active_travel(state)
                if active is None:
                    return {"kind": TRAVEL_PROJECTION_KIND, "status": "none"}
                if instant < _instant(active["expected_arrival_at"]):
                    return {
                        **_travel_projection(
                            active, hermes_home=home, now=instant, environment=environment
                        ),
                        "status": "in_progress",
                        "reason_code": "ARRIVAL_NOT_DUE",
                    }
                world_store = wf.WorldStateStore(world_path)
                world_state = world_store.load()
                if world_state is None:
                    return {
                        "kind": TRAVEL_PROJECTION_KIND,
                        "status": "unavailable",
                        "reason_code": "WORLD_NOT_INITIALIZED",
                    }
                world = wrd.active_world(environment)
                location_state = world_state["location"]
                current = world.state_node(
                    location_state["place_id"], location_state.get("area_id")
                )
                if current is None:
                    return {
                        "kind": TRAVEL_PROJECTION_KIND,
                        "status": "uncertain",
                        "reason_code": "WORLD_LOCATION_INVALID",
                    }
                destination = active["destination_location_id"]
                origin = active["origin_location_id"]
                # v0.4：入口区与 place 同义，比较使用归一化节点。
                normalized_destination = world.state_node(*world.split_node(destination))
                normalized_origin = world.state_node(*world.split_node(origin))
                world_changed = False
                if current == normalized_origin:
                    # v0.4：destination 可以是室内复合节点（place/area），
                    # world_state 写拆分后的 place_id + area_id。
                    destination_area = world.area_id_of(destination)
                    destination_place = world.node_place(destination)
                    updated_world = _copy_json(world_state)
                    updated_world["revision"] = world_state["revision"] + 1
                    updated_world["location"] = {
                        "place_id": destination_place,
                        "area_id": destination_area,
                    }
                    updated_world["scene"] = {
                        "scene_id": f"{destination_place}.{destination_area}",
                        "revision": world_state["scene"]["revision"] + 1,
                    }
                    world_store.save(
                        updated_world,
                        expected_revision=updated_world["revision"],
                    )
                    verified_world = world_store.load()
                    verified_location = (
                        world.state_node(
                            verified_world["location"]["place_id"],
                            verified_world["location"].get("area_id"),
                        )
                        if verified_world is not None
                        else None
                    )
                    if verified_location != normalized_destination:
                        return {
                            "kind": TRAVEL_PROJECTION_KIND,
                            "status": "uncertain",
                            "reason_code": "WORLD_POSTCONDITION_FAILED",
                        }
                    world_changed = True
                elif current != normalized_destination:
                    return {
                        "kind": TRAVEL_PROJECTION_KIND,
                        "status": "rejected",
                        "reason_code": "WORLD_LOCATION_CONFLICT",
                        "current_location_id": current,
                    }
                completed = dict(active)
                completed["status"] = TRAVEL_STATUS_ARRIVED
                completed["arrived_at"] = _timestamp(instant, "arrived_at")
                updated_state = dict(state)
                updated_state["revision"] = state["revision"] + 1
                updated_state["travels"] = [
                    completed
                    if item["travel_id"] == active["travel_id"]
                    else item
                    for item in state["travels"]
                ]
                _save(travel_path, updated_state, environment)
                projection = _travel_projection(
                    completed,
                    hermes_home=home,
                    now=instant,
                    environment=environment,
                )
                return {
                    **projection,
                    "status": "arrived",
                    "reason_code": "ARRIVAL_REALIZED",
                    "world_changed": world_changed,
                }
    except TravelDeliveryError as exc:
        return {
            "kind": TRAVEL_PROJECTION_KIND,
            "status": "failed",
            "reason_code": "ARRIVAL_REALIZATION_FAILED",
            "error_type": type(exc).__name__,
        }


def ensure_delivery_timeline_process(
    delivery: Mapping[str, Any],
    *,
    hermes_home: Optional[Path | str] = None,
) -> dict[str, Any]:
    """Append one idempotent factual home-delivery process to Timeline."""

    required = {
        "delivery_id",
        "purchase_transaction_id",
        "purchase_intent_id",
        "item_instance_id",
        "destination_location",
        "purchased_at",
        "expected_delivery_at",
        "status",
        "delivery_provenance",
    }
    if not isinstance(delivery, Mapping) or not required.issubset(set(delivery)):
        return {"status": "rejected", "reason_code": "INVALID_DELIVERY"}
    try:
        delivery_id = _id(delivery.get("delivery_id"), "delivery_id")
        purchased_at = _timestamp(delivery.get("purchased_at"), "purchased_at")
        expected = _timestamp(
            delivery.get("expected_delivery_at"),
            "expected_delivery_at",
        )
        if _instant(expected) <= _instant(purchased_at):
            raise TravelDeliveryError("delivery ETA must be later than purchase")
        transaction_id = _id(
            delivery.get("purchase_transaction_id"),
            "purchase_transaction_id",
        )
        intent_id = _id(delivery.get("purchase_intent_id"), "purchase_intent_id")
        item_id = _id(delivery.get("item_instance_id"), "item_instance_id")
    except TravelDeliveryError as exc:
        return {
            "status": "rejected",
            "reason_code": "INVALID_DELIVERY",
            "error_type": type(exc).__name__,
        }
    if delivery.get("destination_location") != "home/bedroom":
        return {"status": "rejected", "reason_code": "INVALID_DELIVERY_DESTINATION"}
    if delivery.get("status") not in {"PENDING", "DELIVERED"}:
        return {"status": "rejected", "reason_code": "INVALID_DELIVERY_STATUS"}
    if delivery.get("delivery_provenance") != "temporal_home_delivery":
        return {"status": "rejected", "reason_code": "INVALID_DELIVERY_PROVENANCE"}
    path = timeline_path(hermes_home)
    if not path.exists() or fcntl is None:
        return {"status": "unavailable", "reason_code": "TIMELINE_NOT_INITIALIZED"}
    process_id = "delivery-process-" + hashlib.sha256(
        delivery_id.encode("utf-8")
    ).hexdigest()
    process = {
        "process_id": process_id,
        "kind": "world_home_delivery",
        "starts_at": purchased_at,
        "expected_end_at": expected,
        "location": {"place_id": "home", "area_id": "bedroom"},
        "status_flags": {"cancelled": False},
        "metadata": {
            "delivery_id": delivery_id,
            "purchase_transaction_id": transaction_id,
            "purchase_intent_id": intent_id,
            "item_instance_id": item_id,
            "mode": DELIVERY_MODE,
            "delivery_duration_seconds": DELIVERY_DURATION_SECONDS,
        },
    }
    lock_path = path.with_name(path.name + ".delivery.lock")
    with lock_path.open("a+") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        try:
            store = wt.WorldTimelineStore(path)
            timeline = store.load()
            if timeline is None:
                return {
                    "status": "unavailable",
                    "reason_code": "TIMELINE_NOT_INITIALIZED",
                }
            if any(item.get("process_id") == process_id for item in timeline["processes"]):
                return {"status": "already_present", "process_id": process_id}
            updated = _copy_json(timeline)
            updated["revision"] = timeline["revision"] + 1
            updated["processes"].append(process)
            store.save(updated, expected_revision=updated["revision"])
            return {
                "status": "created",
                "process_id": process_id,
                "revision": updated["revision"],
            }
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


__all__ = [
    "DELIVERY_DURATION_SECONDS",
    "DELIVERY_FEATURE_ENV",
    "DELIVERY_MODE",
    "ROUTE_REVISION",
    "SCHEMA_VERSION",
    "STATE_FILENAME",
    "TRAVEL_FEATURE_ENV",
    "TRAVEL_MODE_WALK",
    "TRAVEL_PROJECTION_KIND",
    "TRAVEL_STATUS_ARRIVED",
    "TRAVEL_STATUS_IN_PROGRESS",
    "TravelDeliveryError",
    "WALKING_DURATIONS",
    "companionship_stroll_path",
    "delivery_enabled",
    "direct_execution_id",
    "ensure_delivery_timeline_process",
    "ensure_travel_timeline_process",
    "feature_enabled",
    "load_state",
    "observe_travel",
    "pause_wait_two_minutes",
    "plan_travel",
    "read_companionship_stroll_zero_write",
    "companionship_stroll_path",
    "pause_wait_two_minutes",
    "read_companionship_stroll_zero_write",
    "realize_due_travel",
    "route_duration_seconds",
    "route_id_for",
    "start_loop_stroll",
    "start_travel",
    "start_walking_together",
    "state_path",
    "tick_companionship_stroll",
    "timeline_path",
    "travel_enabled",
    "validate_state",
]


# ---------------------------------------------------------------------------
# 0.5 Step 3: Side-by-Side Stroll (WALKING_TOGETHER), Wait-2-Min & 10m Loop
# ---------------------------------------------------------------------------


def companionship_stroll_path(hermes_home: Optional[Path | str] = None) -> Path:
    return _home(hermes_home) / "data" / "world" / "world_companionship_stroll.json"


def _read_stroll_readonly(path: Path) -> dict[str, Any]:
    if path.is_symlink():
        raise TravelDeliveryError("companionship stroll symlink refused")
    if not path.is_file():
        return {"schema_version": "world.companionship_stroll.v1", "revision": 0, "active": None, "history": [], "ops": {}}
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError) as exc:
        raise TravelDeliveryError(f"companionship stroll corrupt: {exc}") from exc
    if not isinstance(doc, dict):
        raise TravelDeliveryError("companionship stroll must be object")
    doc.setdefault("history", [])
    doc.setdefault("ops", {})
    return doc


def _save_stroll_atomic(path: Path, doc: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = (json.dumps(doc, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
    fd, tmp_name = tempfile.mkstemp(prefix=".stroll_", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(raw)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def read_companionship_stroll_zero_write(hermes_home: Optional[Path | str] = None) -> dict[str, Any]:
    """100% zero-write read of WALKING_TOGETHER / waiting / loop stroll state."""
    path = companionship_stroll_path(hermes_home)
    doc = _read_stroll_readonly(path)
    return {
        "schema_version": doc.get("schema_version"),
        "revision": int(doc.get("revision") or 0),
        "active": doc.get("active"),
        "history_count": len(doc.get("history") or []),
        "llm_calls": 0,
    }


def start_walking_together(
    hermes_home: Optional[Path | str],
    origin_location_id: str,
    destination_location_id: str,
    *,
    now_iso: Optional[str] = None,
    operation_key: Optional[str] = None,
) -> dict[str, Any]:
    """第 70 章双人并肩散步边走边聊（零压力、随时停下、零大模型调用）。"""
    origin = _id(origin_location_id, "origin_location_id")
    dest = _id(destination_location_id, "destination_location_id")
    started = _timestamp(now_iso, "started_at")
    path = companionship_stroll_path(hermes_home)
    op_k = _text(operation_key, "operation_key", 120) if operation_key else None
    doc = _read_stroll_readonly(path)
    if op_k and op_k in doc["ops"]:
        return dict(doc["ops"][op_k])
    session = {
        "mode": "WALKING_TOGETHER",
        "origin_location_id": origin,
        "destination_location_id": dest,
        "shared_conversation": True,
        "impatience_penalty": 0,
        "started_at": started,
        "llm_calls": 0,
    }
    doc["active"] = session
    doc["history"] = [*list(doc.get("history") or [])[-31:], session]
    doc["revision"] = int(doc.get("revision") or 0) + 1
    out = {"ok": True, "status": "applied", "stroll": dict(session), "llm_calls": 0}
    if op_k:
        doc["ops"][op_k] = out
    _save_stroll_atomic(path, doc)
    return out


def pause_wait_two_minutes(
    hermes_home: Optional[Path | str],
    *,
    spot_label: str = "便利店门口",
    wait_seconds: int = 120,
    now_iso: Optional[str] = None,
    operation_key: Optional[str] = None,
) -> dict[str, Any]:
    """第 70 章门口等两分钟温和驻足（不催促、零好感扣分、零大模型调用）。"""
    spot = _text(spot_label, "spot_label", 80)
    secs = max(30, min(600, int(wait_seconds)))
    started_dt = _instant(now_iso, "now_iso")
    until_iso = _timestamp(started_dt + timedelta(seconds=secs), "wait_until")
    path = companionship_stroll_path(hermes_home)
    op_k = _text(operation_key, "operation_key", 120) if operation_key else None
    doc = _read_stroll_readonly(path)
    if op_k and op_k in doc["ops"]:
        return dict(doc["ops"][op_k])
    session = {
        "mode": "WAITING_OUTSIDE",
        "spot_label": spot,
        "wait_seconds": secs,
        "wait_until": until_iso,
        "impatience_penalty": 0,
        "started_at": _timestamp(started_dt, "started_at"),
        "llm_calls": 0,
    }
    doc["active"] = session
    doc["history"] = [*list(doc.get("history") or [])[-31:], session]
    doc["revision"] = int(doc.get("revision") or 0) + 1
    out = {"ok": True, "status": "applied", "stroll": dict(session), "llm_calls": 0}
    if op_k:
        doc["ops"][op_k] = out
    _save_stroll_atomic(path, doc)
    return out


def start_loop_stroll(
    hermes_home: Optional[Path | str],
    *,
    center_location_id: str = "home",
    duration_minutes: int = 10,
    destination_required: bool = False,
    now_iso: Optional[str] = None,
    operation_key: Optional[str] = None,
) -> dict[str, Any]:
    """第 70 章 10 分钟无目的环线吹风散步（不打卡不买东西、零大模型调用）。"""
    center = _id(center_location_id, "center_location_id")
    mins = max(5, min(60, int(duration_minutes)))
    started = _timestamp(now_iso, "started_at")
    path = companionship_stroll_path(hermes_home)
    op_k = _text(operation_key, "operation_key", 120) if operation_key else None
    doc = _read_stroll_readonly(path)
    if op_k and op_k in doc["ops"]:
        return dict(doc["ops"][op_k])
    session = {
        "mode": "LOOP_STROLL",
        "center_location_id": center,
        "return_to": center,
        "duration_minutes": mins,
        "destination_required": bool(destination_required),
        "started_at": started,
        "llm_calls": 0,
    }
    doc["active"] = session
    doc["history"] = [*list(doc.get("history") or [])[-31:], session]
    doc["revision"] = int(doc.get("revision") or 0) + 1
    out = {"ok": True, "status": "applied", "stroll": dict(session), "llm_calls": 0}
    if op_k:
        doc["ops"][op_k] = out
    _save_stroll_atomic(path, doc)
    return out


def _resolve_existing_stroll_file(root_path: Optional[Path | str]) -> tuple[Optional[Path], Path]:
    """Locate an existing world_companionship_stroll.json across direct and managed layouts (zero-write)."""
    base = _home(root_path)
    if base.is_symlink():
        raise TravelDeliveryError("companionship stroll root symlink refused")
    candidates = (
        base / "data" / "world" / "world_companionship_stroll.json",
        base / "one-day" / "world-home" / "data" / "world" / "world_companionship_stroll.json",
        base / "world" / "world_companionship_stroll.json",
    )
    for cand in candidates:
        if cand.is_symlink() or (cand.parent.exists() and cand.parent.is_symlink()):
            raise TravelDeliveryError("companionship stroll symlink refused")
        if cand.is_file():
            return cand, base
    return None, base


def _settle_carried_warm_drink_to_desk(base: Path, now_iso: Optional[str]) -> tuple[list[str], str]:
    """Place any carried warm/hot drink safely onto home_desk when v08_matter_space.json exists.

    Strictly zero-write on matter when v08_matter_space.json is absent.
    """
    default_cue = "自己顺着街边慢慢走回家，顺手带的温热饮品已稳稳搁在书桌上"
    matter_roots: list[Path] = [base]
    try:
        import instance_paths as _ip
        resolved = _ip.resolve_instance_paths(base).day_root
        if resolved not in matter_roots:
            matter_roots.insert(0, resolved)
    except Exception:
        pass
    if base.name == "world-home" and len(base.parents) >= 2:
        cand_parent = base.parents[1]
        if cand_parent not in matter_roots:
            matter_roots.append(cand_parent)

    target_root: Optional[Path] = None
    for cand_root in matter_roots:
        mfile = cand_root / "world" / "v08_matter_space.json"
        try:
            if not cand_root.is_symlink() and not mfile.parent.is_symlink() and not mfile.is_symlink() and mfile.is_file():
                target_root = cand_root
                break
        except OSError:
            continue

    if target_root is None:
        return [], default_cue

    try:
        import v08_universal_matter as _matter
    except ImportError:
        try:
            from components.world.scripts import v08_universal_matter as _matter  # type: ignore[no-redef]
        except ImportError:
            return [], default_cue

    placed_ids: list[str] = []
    labels: list[str] = []
    with _matter.state_file_lock(_matter.state_path(target_root)):
        if not _matter._state_file_exists(target_root):
            return [], default_cue
        _, now_text = _matter._resolve_now(now_iso)
        m_state = _matter._read_state_zero_write(target_root)
        objects = m_state.get("matter_objects")
        zones = m_state.get("zones") if isinstance(m_state.get("zones"), Mapping) else {}
        if not isinstance(objects, dict):
            return [], default_cue
        journey_doc = _matter._read_neighborhood_journey_zero_write(target_root)

        for oid in sorted(objects):
            obj = objects[oid]
            if not isinstance(obj, dict) or not _matter._is_active(obj):
                continue
            is_warm_drink = (
                str(obj.get("item_kind") or "") == "drink"
                and str(obj.get("thermal") or "room") in ("hot", "warm")
            )
            is_warm_cup = (
                str(obj.get("item_kind") or "") == "vessel"
                and (
                    str(obj.get("thermal") or "room") in ("hot", "warm")
                    or any(
                        str((objects.get(cid) or {}).get("item_kind") or "") == "drink"
                        and str((objects.get(cid) or {}).get("thermal") or "room") in ("hot", "warm")
                        for cid in _matter._children_of(m_state, oid)
                    )
                )
            )
            if not (is_warm_drink or is_warm_cup):
                continue
            parent_id = str(obj.get("parent_id") or "")
            if parent_id in ("home_desk", "home_staging_corner") and not obj.get("held_by") and not obj.get("carried_on_journey"):
                continue
            loc = _matter._derive_effective_location_readonly(
                oid,
                objects,
                zones_by_id=zones,
                perspective="partner",
                journey_doc=journey_doc,
            )
            parent_obj = objects.get(parent_id) if parent_id in objects else None
            if is_warm_drink and isinstance(parent_obj, Mapping) and str(parent_obj.get("item_kind") or "") == "vessel":
                # If inside a carried cup/thermos, let the vessel branch move the cup whole.
                continue
            in_bag = bool(
                parent_id in _matter.OUTING_CARRIER_DEFAULTS
                or (isinstance(parent_obj, Mapping) and str(parent_obj.get("kind") or "") == "bag")
            )
            carried = bool(
                obj.get("held_by")
                or obj.get("carried_on_journey")
                or loc["carried_on_journey"]
                or in_bag
            )
            if not carried:
                continue

            desk_cap = int((_matter._zone(m_state, "home_desk") or {}).get("capacity_slots") or 4)
            desk_occ = len(_matter._children_of(m_state, "home_desk"))
            dest_zone = "home_desk" if desk_occ < desk_cap else "home_staging_corner"
            obj["parent_id"] = dest_zone
            obj["held_by"] = None
            obj["carried_on_journey"] = False
            obj["placement_relation"] = "on"
            obj["placed_at"] = now_text
            _matter._refresh_subject_belief(obj)
            placed_ids.append(oid)
            labels.append(str(obj.get("label_cn") or oid))

        if placed_ids:
            _matter._bump(m_state, now_text)
            _matter._bump_subject_view(m_state)
            _matter._atomic_write_state(target_root, m_state)
            return placed_ids, f"自己顺着街边慢慢走回家，把带在手边的「{labels[0]}」稳稳搁在书桌上"

    return [], default_cue


def tick_companionship_stroll(
    root_path: Optional[Path | str],
    *,
    now_iso: Optional[str] = None,
    rain_heavy: bool = False,
    partner_window_closed: bool = False,
) -> dict[str, Any]:
    """Advance companionship stroll lifecycle deterministically (llm_calls == 0).

    - 100% zero-write when ``world_companionship_stroll.json`` is absent.
    - Enforces Unified Forget Barrier ``fail_closed`` before reading or mutating.
    - ``partner_window_closed=True`` mid-stroll settles ``completed_solo_return``
      and places any carried warm drink safely on desk cue.
    - Outdoors (``WALKING_TOGETHER`` / ``LOOP_STROLL``) + ``rain_heavy=True``
      switches cleanly to ``WAITING_UNDER_EAVES`` (``impatience_penalty=0``).
    - ``LOOP_STROLL`` elapsed by ``now_iso`` completes calmly back to ``"home"``.
    """
    existing_path, base = _resolve_existing_stroll_file(root_path)

    try:
        from components.life.scripts import v02_representation_lease_forget as _rlf
    except Exception:
        try:
            import v02_representation_lease_forget as _rlf  # type: ignore[no-redef]
        except Exception:
            _rlf = None  # type: ignore[assignment]
    if _rlf is not None:
        try:
            barrier = _rlf.load_unified_forget_barrier_readonly(base)
        except Exception:
            barrier = {"fail_closed": True}
        if not isinstance(barrier, Mapping) or barrier.get("fail_closed"):
            return {
                "ok": False,
                "status": "fail_closed",
                "reason": "FORGET_BARRIER_CLOSED",
                "fail_closed": True,
                "changed": False,
                "active": None,
                "impatience_penalty": 0,
                "llm_calls": 0,
            }

    if existing_path is None:
        return {
            "ok": True,
            "status": "skipped_absent",
            "changed": False,
            "active": None,
            "impatience_penalty": 0,
            "llm_calls": 0,
        }

    doc = _read_stroll_readonly(existing_path)
    active = doc.get("active")
    if not isinstance(active, Mapping):
        return {
            "ok": True,
            "status": "idle",
            "changed": False,
            "active": None,
            "impatience_penalty": 0,
            "llm_calls": 0,
        }

    now_dt = _instant(now_iso, "now_iso")
    now_ts = _timestamp(now_dt, "now_iso")
    mode = str(active.get("mode") or "").strip().upper()

    # 1) Partner closed window mid-stroll -> gentle solo return home + warm drink on desk cue
    if bool(partner_window_closed) and mode in (
        "WALKING_TOGETHER",
        "LOOP_STROLL",
        "WAITING_OUTSIDE",
        "WAITING_UNDER_EAVES",
    ):
        placed_ids, desk_cue_cn = _settle_carried_warm_drink_to_desk(base, now_iso=now_iso)
        solo_session = {
            **dict(active),
            "previous_mode": mode,
            "mode": "COMPLETED_SOLO_RETURN",
            "status": "completed_solo_return",
            "return_to": "home",
            "returned_to": "home",
            "current_location_id": "home",
            "completed_at": now_ts,
            "impatience_penalty": 0,
            "desk_cue_cn": desk_cue_cn,
            "placed_on_desk_ids": placed_ids,
            "llm_calls": 0,
        }
        doc["active"] = None
        doc["last_completed"] = solo_session
        doc["history"] = [*list(doc.get("history") or [])[-31:], dict(solo_session)]
        doc["revision"] = int(doc.get("revision") or 0) + 1
        _save_stroll_atomic(existing_path, doc)
        return {
            "ok": True,
            "status": "completed_solo_return",
            "changed": True,
            "mode": "COMPLETED_SOLO_RETURN",
            "location_id": "home",
            "returned_to": "home",
            "impatience_penalty": 0,
            "desk_cue_cn": desk_cue_cn,
            "placed_on_desk_ids": placed_ids,
            "stroll": dict(solo_session),
            "active": None,
            "llm_calls": 0,
        }

    # 2) Outdoors + heavy rain -> switch cleanly to WAITING_UNDER_EAVES shelter
    if bool(rain_heavy) and mode in ("WALKING_TOGETHER", "LOOP_STROLL"):
        eaves_session = {
            **dict(active),
            "previous_mode": mode,
            "mode": "WAITING_UNDER_EAVES",
            "sheltered": True,
            "spot_label": str(active.get("spot_label") or "街边屋檐下"),
            "impatience_penalty": 0,
            "sheltered_at": now_ts,
            "llm_calls": 0,
        }
        doc["active"] = eaves_session
        doc["history"] = [*list(doc.get("history") or [])[-31:], dict(eaves_session)]
        doc["revision"] = int(doc.get("revision") or 0) + 1
        _save_stroll_atomic(existing_path, doc)
        return {
            "ok": True,
            "status": "sheltered_under_eaves",
            "changed": True,
            "mode": "WAITING_UNDER_EAVES",
            "impatience_penalty": 0,
            "stroll": dict(eaves_session),
            "active": dict(eaves_session),
            "llm_calls": 0,
        }

    # 3) LOOP_STROLL duration elapsed -> complete calmly back to "home"
    if mode == "LOOP_STROLL":
        started_dt = _instant(active.get("started_at"), "started_at")
        dur_mins = max(1, int(active.get("duration_minutes") or 10))
        if now_dt >= started_dt + timedelta(minutes=dur_mins):
            done_session = {
                **dict(active),
                "previous_mode": mode,
                "mode": "COMPLETED_LOOP_STROLL",
                "status": "completed_loop_stroll",
                "return_to": "home",
                "returned_to": "home",
                "current_location_id": "home",
                "completed_at": now_ts,
                "impatience_penalty": 0,
                "llm_calls": 0,
            }
            doc["active"] = None
            doc["last_completed"] = done_session
            doc["history"] = [*list(doc.get("history") or [])[-31:], dict(done_session)]
            doc["revision"] = int(doc.get("revision") or 0) + 1
            _save_stroll_atomic(existing_path, doc)
            return {
                "ok": True,
                "status": "completed_loop_stroll",
                "changed": True,
                "mode": "COMPLETED_LOOP_STROLL",
                "location_id": "home",
                "returned_to": "home",
                "impatience_penalty": 0,
                "stroll": dict(done_session),
                "active": None,
                "llm_calls": 0,
            }

    return {
        "ok": True,
        "status": "in_progress",
        "changed": False,
        "mode": mode,
        "impatience_penalty": 0,
        "stroll": dict(active),
        "active": dict(active),
        "llm_calls": 0,
    }
