#!/usr/bin/env python3
"""具身冷暖干湿 / 窗扇与外衣 / 桌边温饮靠垫：一个纯投影 + 一份显式仿真状态。

它是什么
--------
四层分开（设计 33/34/37）：

1. **世界环境物件**：真实 ``PhoneWorld.snapshot()`` 的当前 place/area、灯光、
   当天 ambient 模板声景；
2. **Body 姿态负荷**：真实 Body 的 pose / recovery / needs 档位 / signals /
   rest_evidence（只投影档位，不出现裸浮点）；
3. **有界感觉投影**：本模块只给有限四类 ``thermal/moisture/posture/tactile``，
   每类带有限 quality/salience/region/source_refs；没有证据就是 unknown/无信号；
4. **认知解释选择**：不在本模块。这里不声称主观感受、不把报错/延迟/额度映射疼痛，
   也不写 Body。

窗扇开关、外衣穿挂、局部位置、桌边温饮/靠垫是**本实例的局部仿真条件**，
没有 World owner 字段可复用，统一标 ``phone_slice_simulation``。它们不是世界测量：
不复制 Body/世界位置，不另建动作或权限账本，只记本单实际条件、局部位置引用、
revision 与时间。

它不是什么
----------
* 不因卧室名字就说窗边；只有本人显式声明 ``window_side`` 且绑定同一 place/area，
  才可能有窗侧 cool 信号。
* 不把 ambient 雨声当淋湿证据；微潮只来自本人显式申报（``self_declared_simulation``）。
* 不把温饮说成已经喝下；拿起与真实饮用分开，饮用只走既有 owner 的 ``CONSUME``
  通道，重放不二次摄入。
* 照顾不涨关系、不消解争执、不授权亲密、不劫持 Activity/阅读断点。
"""
from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Optional

try:  # package import (tests / phone service import ``components.phone``)
    from ..life.scripts import state_tx_guard as _tx  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover - flat import fallback (components/phone on sys.path)
    import sys as _sys

    _LIFE_SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "life" / "scripts"
    if str(_LIFE_SCRIPTS_DIR) not in _sys.path:
        _sys.path.insert(0, str(_LIFE_SCRIPTS_DIR))
    import state_tx_guard as _tx  # type: ignore[no-redef]

try:  # package import
    from ..world.scripts import v05_season_solar_pulse as _season_pulse  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover - flat import fallback
    import sys as _sys_world

    _WORLD_SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "world" / "scripts"
    if str(_WORLD_SCRIPTS_DIR) not in _sys_world.path:
        _sys_world.path.insert(0, str(_WORLD_SCRIPTS_DIR))
    import v05_season_solar_pulse as _season_pulse  # type: ignore[no-redef]

try:  # package import
    from ..world.scripts import instance_paths as _instance_paths  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover - flat import fallback
    import sys as _sys_world_paths

    _WORLD_PATHS_DIR = Path(__file__).resolve().parents[1] / "world" / "scripts"
    if str(_WORLD_PATHS_DIR) not in _sys_world_paths.path:
        _sys_world_paths.path.insert(0, str(_WORLD_PATHS_DIR))
    import instance_paths as _instance_paths  # type: ignore[no-redef]

try:  # package import
    from ..world.scripts import v08_composable_body as _composable_body  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover - flat import fallback
    try:
        import v08_composable_body as _composable_body  # type: ignore[no-redef]
    except ImportError:
        _composable_body = None  # type: ignore[assignment]

try:  # package import
    from ..life.scripts import v02_representation_lease_forget as _rlf  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover - flat import fallback
    try:
        import v02_representation_lease_forget as _rlf  # type: ignore[no-redef]
    except ImportError:
        _rlf = None  # type: ignore[assignment]

try:  # package import
    from ..world.scripts import v08_microzone_ecology as _microzone  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover - flat import fallback
    try:
        import v08_microzone_ecology as _microzone  # type: ignore[no-redef]
    except ImportError:
        _microzone = None  # type: ignore[assignment]

STATE_SCHEMA_VERSION = 1
STATE_DIRNAME = "phone"
STATE_FILENAME = "somatic_comfort.json"

SOMATIC_SCHEMA = "phone.body.somatic.v1"
GARMENT_WINDOW_SCHEMA = "phone.body.garment_window.v1"
CARE_SCHEMA = "phone.body.care_offering.v1"

SIMULATION_SOURCE = "phone_slice_simulation"
SELF_DECLARED_SOURCE = "self_declared_simulation"
VERIFIED_OUTDOOR_EXPOSURE_SOURCE = "verified_outdoor_rain_exposure"
WORLD_READ_SOURCE = "world_phone_world.snapshot"
BODY_SIGNAL_SOURCE = "world_phone_world.snapshot.body"

RAIN_EXPOSURE_WEATHERS = frozenset({"drizzle", "rain", "shower", "storm", "heavy_rain"})
HEAVY_RAIN_EXPOSURE_WEATHERS = frozenset({"rain", "storm", "heavy_rain"})
OUTDOOR_EXPOSURE_MIN_SECONDS = 180.0
OUTDOOR_EXPOSURE_WET_SECONDS = 600.0
DEFAULT_OUTERWEAR_GARMENT_ID = "daily_coat"
DEFAULT_OUTERWEAR_LABEL = "日常外套"
MAX_EXPOSURE_OPERATION_KEYS = 64

MODALITIES = ("thermal", "moisture", "posture", "tactile")
SALIENCE = ("none", "low", "medium", "high")
WINDOW_STATES = ("open", "ajar", "closed")
LOCAL_ZONES = ("window_side", "desk_side", "elsewhere", "unknown")
GARMENT_STATES = ("wear", "hang")
DRYNESS_STATES = ("dry", "damp", "wet", "unknown")
CARE_SLOTS = ("drink", "cushion")
DRINK_KINDS = ("warm_water", "hot_tea")
CUSHION_KINDS = ("floor_cushion",)
CARE_ACTORS = ("her", "partner")
CARE_POSITIONS = ("hand_side", "desk_side")
DRINK_STATES = ("available", "taken", "consumed", "stowed", "withdrawn")
CUSHION_STATES = ("available", "in_use", "stowed", "withdrawn")
TEMPERATURE_BANDS = ("warm", "tepid", "room_temp")
THERMAL_PULSE_EFFECTS = ("warming", "cooling")
MAX_THERMAL_PULSE_KEYS = 32

_FORBIDDEN_SOMATIC_NON_VEG_CJK: tuple[str, ...] = (
    "\u732a\u8089",
    "\u725b\u8089",
    "\u9e21\u8089",
    "\u9c7c",
    "\u867e",
    "\u8783",
    "\u87f9",
    "\u57f9\u6839",
    "\u706b\u817f",
    "\u6392\u9aa8",
    "\u70e4\u9e2d",
    "\u7f8a\u8089",
    "\u70b8\u9e21",
    "\u725b\u8169",
    "\u6d77\u9c9c",
    "\u9e2d\u8089",
    "\u8089\u4e38",
    "\u8089\u4e1d",
    "\u8089\u677e",
    "\u9999\u80a0",
    "\u814a\u8089",
    "\u7f8a\u6392",
    "\u725b\u6392",
    "\u9e21\u7fc5",
    "\u9e21\u817f",
    "\u8d1d\u7c7b",
)
_FORBIDDEN_SOMATIC_NON_VEG_EN: frozenset[str] = frozenset(
    {
        "\u006d\u0061\u0063\u006b\u0065\u0072\u0065\u006c",
        "\u0070\u006f\u0072\u006b",
        "\u0062\u0065\u0065\u0066",
        "\u0063\u0068\u0069\u0063\u006b\u0065\u006e",
        "\u0073\u0068\u0072\u0069\u006d\u0070",
        "\u0063\u0072\u0061\u0062",
        "\u0073\u0065\u0061\u0066\u006f\u006f\u0064",
        "\u0062\u0061\u0063\u006f\u006e",
        "\u0073\u0061\u006c\u006d\u006f\u006e",
        "\u0074\u0075\u006e\u0061",
        "\u0073\u0061\u0075\u0073\u0061\u0067\u0065",
        "\u0073\u0074\u0065\u0061\u006b",
        "\u006c\u0061\u006d\u0062",
        "\u0066\u0069\u0073\u0068",
        "\u006d\u0065\u0061\u0074",
    }
)


def _contains_non_veg_somatic(text: str) -> bool:
    if not text:
        return False
    if any(tok in text for tok in _FORBIDDEN_SOMATIC_NON_VEG_CJK):
        return True
    import re as _re_som

    words = _re_som.findall(r"[a-z]+", text.lower())
    return any(w in _FORBIDDEN_SOMATIC_NON_VEG_EN for w in words)

#: 固定有界速率：挂起来的微潮外衣 6 小时确定性干燥；温饮 30 分钟回室温。
#: 两条都只按 elapsed 派生，不落盘、不刷新、不因聊天结束瞬变。
DRYING_SECONDS = 6 * 3600
COOLING_SECONDS = 30 * 60

MAX_LABEL = 40
MAX_GARMENT_ID = 80
MAX_HANG_POSITION = 40
MAX_OFFER_ID = 160

NO_WEATHER_AUTHORITY = "NO_WEATHER_AUTHORITY"
AMBIENT_IS_TEMPLATE = "AMBIENT_IS_TEMPLATE_NOT_WETNESS_EVIDENCE"
NO_POSTURE_DURATION = "NO_POSTURE_DURATION_EVIDENCE"
LOCATION_UNREADABLE = "LOCAL_POSITION_UNREADABLE"
LOCATION_UNSTABLE = "LOCAL_POSITION_UNSTABLE"

#: Micro-zone authority copied onto a *read* snapshot only (never persisted): the
#: phone keeps her own ``local_position`` declaration, while the projection needs
#: to know whether that declaration still describes where she actually is.
EFFECTIVE_SPOT_KEY = "_effective_microzone_spot_id"


def _one_line(value: Any, limit: int) -> str:
    return " ".join(str(value or "").split())[:limit]


def _optional_text(value: Any, limit: int) -> Optional[str]:
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text:
        return None
    return text[:limit]


def _int_or_none(value: Any) -> Optional[int]:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return int(value)


def parse_instant(value: Any) -> Optional[datetime]:
    """Read one owner/local timestamp; an unreadable value stays ``None`` (never guessed)."""

    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        try:
            return datetime.fromtimestamp(float(value), tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        moment = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment


def _iso(value: Any) -> Optional[str]:
    moment = parse_instant(value)
    return moment.isoformat(timespec="seconds") if moment is not None else None


def _elapsed_seconds(start: Any, now: Any) -> Optional[float]:
    started = parse_instant(start)
    moment = parse_instant(now)
    if started is None or moment is None:
        return None
    return (moment - started).total_seconds()


# ---------------------------------------------------------------------------------------------
# the one local simulation state
# ---------------------------------------------------------------------------------------------


def state_path(root: Path | str) -> Path:
    return Path(root) / STATE_DIRNAME / STATE_FILENAME


def empty_state() -> dict[str, Any]:
    return {
        "schema_version": STATE_SCHEMA_VERSION,
        "revision": 0,
        "updated_at": None,
        "window": {"state": None, "updated_at": None},
        "local_position": {"zone": None, "bound_place_id": None,
                           "bound_area_id": None, "declared_at": None},
        "garment": {"garment_id": None, "label": None, "state": None,
                    "dryness": None, "dampness_source": None,
                    "wetted_at": None, "exposure_operation_keys": [],
                    "hang_position": None, "drying": None},
        "care": {"drink": None, "cushion": None},
        "sanctioned_messy_date": None,
        "sanctioned_messy_note_cn": None,
        "bedside_low_table_ready": False,
        "thermal_pulse": None,
    }


def _validate_thermal_pulse(raw: Any) -> Optional[dict[str, Any]]:
    if raw is None:
        return None
    if not isinstance(raw, Mapping):
        raise ValueError("invalid thermal_pulse")
    eff = str(raw.get("warmth_effect") or "").strip().lower()
    if eff not in THERMAL_PULSE_EFFECTS:
        raise ValueError("invalid thermal_pulse warmth_effect")
    quality = str(raw.get("quality") or ("warm" if eff == "warming" else "cool")).strip().lower()
    if quality not in ("warm", "cool"):
        raise ValueError("invalid thermal_pulse quality")
    applied_at = _iso(raw.get("applied_at"))
    if applied_at is None:
        raise ValueError("invalid thermal_pulse applied_at")
    cooling_sec = _int_or_none(raw.get("cooling_seconds")) or COOLING_SECONDS
    if cooling_sec <= 0:
        raise ValueError("invalid thermal_pulse cooling_seconds")
    import math as _m_tp

    raw_lvl = raw.get("warmth_level", 0.5)
    if isinstance(raw_lvl, bool) or not isinstance(raw_lvl, (int, float)) or not _m_tp.isfinite(float(raw_lvl)):
        raise ValueError("invalid thermal_pulse warmth_level")
    lvl = max(0.0, min(1.0, float(raw_lvl)))

    raw_delta = raw.get("warmth_delta", 0.0)
    if isinstance(raw_delta, bool) or not isinstance(raw_delta, (int, float)) or not _m_tp.isfinite(float(raw_delta)):
        raise ValueError("invalid thermal_pulse warmth_delta")
    delta = max(-1.0, min(1.0, float(raw_delta)))

    raw_tend = raw.get("temperature_tendency", 0.0)
    if isinstance(raw_tend, bool) or not isinstance(raw_tend, (int, float)) or not _m_tp.isfinite(float(raw_tend)):
        raise ValueError("invalid thermal_pulse temperature_tendency")
    tend = max(-1.0, min(1.0, float(raw_tend)))

    raw_ops = raw.get("operation_keys")
    ops_out = (
        [str(x).strip()[:160] for x in raw_ops if isinstance(x, str) and x.strip()][-MAX_THERMAL_PULSE_KEYS:]
        if isinstance(raw_ops, list)
        else []
    )
    return {
        "warmth_effect": eff,
        "quality": quality,
        "item_title": _optional_text(raw.get("item_title"), MAX_LABEL),
        "warmth_level": round(lvl, 4),
        "warmth_delta": round(delta, 4),
        "temperature_tendency": round(tend, 4),
        "applied_at": applied_at,
        "cooling_seconds": int(cooling_sec),
        "operation_keys": ops_out,
    }


def _validate_drying(raw: Any) -> Optional[dict[str, Any]]:
    if raw is None:
        return None
    if not isinstance(raw, Mapping):
        raise ValueError("invalid drying")
    started_at = _iso(raw.get("started_at"))
    total = _int_or_none(raw.get("total_seconds"))
    if started_at is None or total is None or total <= 0:
        raise ValueError("invalid drying")
    return {"started_at": started_at, "total_seconds": int(total)}


def _validate_offer(raw: Any, slot: str) -> Optional[dict[str, Any]]:
    if raw is None:
        return None
    if not isinstance(raw, Mapping):
        raise ValueError("invalid offer")
    states = DRINK_STATES if slot == "drink" else CUSHION_STATES
    offer: dict[str, Any] = {
        "slot": slot,
        "offer_id": _optional_text(raw.get("offer_id"), MAX_OFFER_ID),
        "kind": _optional_text(raw.get("kind"), 40),
        "actor_side": _optional_text(raw.get("actor_side"), 20),
        "position": _optional_text(raw.get("position"), 20),
        "bound_place_id": _optional_text(raw.get("bound_place_id"), 80),
        "bound_area_id": _optional_text(raw.get("bound_area_id"), 80),
        "offered_at": _iso(raw.get("offered_at")),
        "state": str(raw.get("state") or ""),
        "taken_at": _iso(raw.get("taken_at")),
        "used_at": _iso(raw.get("used_at")),
        "closed_at": _iso(raw.get("closed_at")),
    }
    if offer["offer_id"] is None or offer["kind"] is None or offer["actor_side"] is None \
            or offer["position"] is None or offer["state"] not in states:
        raise ValueError("invalid offer")
    if offer["bound_place_id"] is None or offer["bound_area_id"] is None:
        raise ValueError("invalid offer binding")
    if slot == "drink":
        offered = parse_instant(offer["offered_at"])
        if offered is None:
            raise ValueError("invalid drink offer time")
        offer["temperature"] = {
            "placed_at": offered.isoformat(timespec="seconds"),
            "initial": "warm",
            "final": "room_temp",
            "cooling_seconds": COOLING_SECONDS,
        }
        offer["bound_item_instance_id"] = _optional_text(
            raw.get("bound_item_instance_id"), 160)
        offer["bound_item_label"] = _optional_text(raw.get("bound_item_label"), MAX_LABEL)
        offer["drink_operation_key"] = _optional_text(raw.get("drink_operation_key"), 160)
        offer["receipt_ref"] = _optional_text(raw.get("receipt_ref"), 160)
        offer["consumed_at"] = _iso(raw.get("consumed_at"))
        offer["pending_unknown"] = bool(raw.get("pending_unknown"))
    return offer


def _validate_state(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, Mapping):
        raise ValueError("state is not an object")
    if raw.get("schema_version") != STATE_SCHEMA_VERSION:
        raise ValueError("unsupported schema")
    revision = raw.get("revision")
    if isinstance(revision, bool) or not isinstance(revision, int) or revision < 0:
        raise ValueError("invalid revision")
    window_raw = raw.get("window") if isinstance(raw.get("window"), Mapping) else {}
    window_state = window_raw.get("state")
    if window_state is not None and window_state not in WINDOW_STATES:
        raise ValueError("invalid window state")
    position_raw = raw.get("local_position") \
        if isinstance(raw.get("local_position"), Mapping) else {}
    zone = position_raw.get("zone")
    if zone is not None and zone not in LOCAL_ZONES:
        raise ValueError("invalid local zone")
    garment_raw = raw.get("garment") \
        if isinstance(raw.get("garment"), Mapping) else {}
    garment_state = garment_raw.get("state")
    if garment_state is not None and garment_state not in GARMENT_STATES:
        raise ValueError("invalid garment state")
    dryness = garment_raw.get("dryness")
    if dryness is not None and dryness not in DRYNESS_STATES:
        raise ValueError("invalid garment dryness")
    care_raw = raw.get("care") if isinstance(raw.get("care"), Mapping) else {}
    return {
        "schema_version": STATE_SCHEMA_VERSION,
        "revision": int(revision),
        "updated_at": _iso(raw.get("updated_at")),
        "window": {
            "state": window_state,
            "updated_at": _iso(window_raw.get("updated_at")),
        },
        "local_position": {
            "zone": zone,
            "bound_place_id": _optional_text(position_raw.get("bound_place_id"), 80),
            "bound_area_id": _optional_text(position_raw.get("bound_area_id"), 80),
            "declared_at": _iso(position_raw.get("declared_at")),
        },
        "garment": {
            "garment_id": _optional_text(garment_raw.get("garment_id"), MAX_GARMENT_ID),
            "label": _optional_text(garment_raw.get("label"), MAX_LABEL),
            "state": garment_state,
            "dryness": dryness,
            "dampness_source": _optional_text(garment_raw.get("dampness_source"), 64),
            "wetted_at": _iso(garment_raw.get("wetted_at")),
            "exposure_operation_keys": [
                str(item).strip()[:160]
                for item in (garment_raw.get("exposure_operation_keys") or [])
                if isinstance(item, str) and item.strip()
            ][-MAX_EXPOSURE_OPERATION_KEYS:]
            if isinstance(garment_raw.get("exposure_operation_keys"), list)
            else [],
            "hang_position": _optional_text(garment_raw.get("hang_position"),
                                            MAX_HANG_POSITION),
            "drying": _validate_drying(garment_raw.get("drying")),
        },
        "care": {
            "drink": _validate_offer(care_raw.get("drink"), "drink"),
            "cushion": _validate_offer(care_raw.get("cushion"), "cushion"),
        },
        "sanctioned_messy_date": _optional_text(raw.get("sanctioned_messy_date"), 10),
        "sanctioned_messy_note_cn": _optional_text(raw.get("sanctioned_messy_note_cn"), 80),
        "bedside_low_table_ready": bool(raw.get("bedside_low_table_ready")),
        "thermal_pulse": _validate_thermal_pulse(raw.get("thermal_pulse")),
    }


def _effective_microzone_spot_zero_write(root: Path | str) -> Optional[str]:
    """The micro-zone's own current spot, read-only; unknown stays ``None``.

    Only an explicit, valid ``active_spot_id`` inside an existing
    ``world/v08_microzone_state.json`` counts.  A missing file, an unreadable
    file, or a file without a valid spot is *not* evidence about her position,
    so the caller keeps the previous declaration-based semantics instead of
    inventing a room spot.
    """

    if _microzone is None:
        return None
    try:
        path = _microzone.state_path(root)
        if not path.is_file() or path.is_symlink():
            return None
        document = json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001 - an unreadable micro-zone is simply unknown
        return None
    if not isinstance(document, Mapping):
        return None
    spot = document.get("active_spot_id")
    if isinstance(spot, str) and spot.strip() in _microzone.SPOT_IDS:
        return spot.strip()
    return None


def read_state(root: Path | str) -> tuple[dict[str, Any], Optional[str]]:
    """Read the one local file.  Missing = empty; corrupt = fail closed, never guessed.

    A successful read also carries the micro-zone's authoritative current spot in
    ``EFFECTIVE_SPOT_KEY`` so pure projections can tell a still-valid window-side
    declaration from a stale one.  That marker is derived on every read and is
    stripped by ``_validate_state`` before any write, so it is never persisted.
    """

    path = state_path(root)
    if path.is_symlink():
        return empty_state(), "SOMATIC_STATE_SYMLINK"
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return empty_state(), None
    except (OSError, ValueError):
        return empty_state(), "SOMATIC_STATE_UNREADABLE"
    try:
        state = _validate_state(raw)
    except ValueError:
        return empty_state(), "SOMATIC_STATE_INVALID"
    spot = _effective_microzone_spot_zero_write(root)
    if spot is not None:
        state[EFFECTIVE_SPOT_KEY] = spot
    return state, None


def write_state(root: Path | str, state: Mapping[str, Any]) -> dict[str, Any]:
    normalized = _validate_state(dict(state))
    path = state_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(normalized, ensure_ascii=False, sort_keys=True,
                         separators=(",", ":")) + "\n"
    descriptor, temporary = tempfile.mkstemp(prefix="." + path.name + ".",
                                             dir=str(path.parent), text=True)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        try:
            os.chmod(temporary, 0o600)
        except OSError:
            pass
        os.replace(temporary, path)
        temporary = None
    finally:
        if temporary is not None:
            try:
                os.unlink(temporary)
            except OSError:
                pass
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return normalized


def _bump(state: Mapping[str, Any], now_iso: str) -> dict[str, Any]:
    out = _validate_state(dict(state))
    out["revision"] = int(out["revision"]) + 1
    out["updated_at"] = _iso(now_iso)
    return out


# ---------------------------------------------------------------------------------------------
# window / local position / outerwear
# ---------------------------------------------------------------------------------------------


def set_window(state: Mapping[str, Any], value: Any,
               now_iso: str) -> tuple[dict[str, Any], bool, Optional[str]]:
    if not isinstance(value, str) or value not in WINDOW_STATES:
        return _validate_state(dict(state)), False, "WINDOW_STATE_INVALID"
    current = _validate_state(dict(state))
    if current["window"]["state"] == value:
        return current, False, None
    current["window"] = {"state": value, "updated_at": _iso(now_iso)}
    return _bump(current, now_iso), True, None


def set_local_position(state: Mapping[str, Any], *, zone: Any, place_id: Any, area_id: Any,
                       now_iso: str) -> tuple[dict[str, Any], bool, Optional[str]]:
    if not isinstance(zone, str) or zone not in LOCAL_ZONES or zone == "unknown":
        return _validate_state(dict(state)), False, "LOCAL_ZONE_INVALID"
    place = _optional_text(place_id, 80)
    area = _optional_text(area_id, 80)
    if place is None or area is None:
        return _validate_state(dict(state)), False, LOCATION_UNREADABLE
    current = _validate_state(dict(state))
    existing = current["local_position"]
    if (existing["zone"] == zone and existing["bound_place_id"] == place
            and existing["bound_area_id"] == area):
        return current, False, None
    current["local_position"] = {"zone": zone, "bound_place_id": place,
                                 "bound_area_id": area,
                                 "declared_at": _iso(now_iso)}
    return _bump(current, now_iso), True, None


def _normalized_dryness(value: Any, *, default: Optional[str]) -> Optional[str]:
    if value is None:
        return default
    if not isinstance(value, str) or value not in DRYNESS_STATES:
        return None
    return value


def wear_outerwear(state: Mapping[str, Any], *, garment_id: Any, label: Any,
                   dryness: Any, now_iso: str
                   ) -> tuple[dict[str, Any], bool, Optional[str]]:
    garment = _optional_text(garment_id, MAX_GARMENT_ID)
    if garment is None:
        return _validate_state(dict(state)), False, "GARMENT_ID_INVALID"
    clean_label = _optional_text(label, MAX_LABEL)
    current = _validate_state(dict(state))
    existing = current["garment"]
    chosen = _normalized_dryness(dryness, default="unknown")
    if chosen is None:
        return current, False, "GARMENT_DRYNESS_INVALID"
    if (existing["state"] == "wear" and existing["garment_id"] == garment
            and existing["label"] == clean_label and existing["dryness"] == chosen):
        return current, False, None
    wetted_at: Optional[str] = None
    if chosen in ("damp", "wet"):
        if (existing["garment_id"] == garment
                and existing["dryness"] in ("damp", "wet")
                and existing.get("wetted_at")):
            wetted_at = existing["wetted_at"]
        else:
            wetted_at = _iso(now_iso)
    current["garment"] = {
        "garment_id": garment,
        "label": clean_label,
        "state": "wear",
        "dryness": chosen,
        # Manual declaration stays SELF_DECLARED_SOURCE; real outdoor rain exposure
        # enters exclusively via record_outdoor_weather_exposure.
        "dampness_source": SELF_DECLARED_SOURCE,
        "wetted_at": wetted_at,
        "exposure_operation_keys": list(existing.get("exposure_operation_keys") or []),
        "hang_position": None,
        # Wearing it ends any hanging/drying observation; it is never both.
        "drying": None,
    }
    return _bump(current, now_iso), True, None


def hang_outerwear(state: Mapping[str, Any], *, garment_id: Any, hang_position: Any,
                   dryness: Any, now_iso: str
                   ) -> tuple[dict[str, Any], bool, Optional[str]]:
    garment = _optional_text(garment_id, MAX_GARMENT_ID)
    position = _optional_text(hang_position, MAX_HANG_POSITION)
    if garment is None:
        return _validate_state(dict(state)), False, "GARMENT_ID_INVALID"
    if position is None:
        return _validate_state(dict(state)), False, "HANG_POSITION_INVALID"
    current = _validate_state(dict(state))
    existing = current["garment"]
    if existing["state"] == "hang" and existing["garment_id"] == garment \
            and existing["hang_position"] == position:
        # Same intent: never reset the drying start, never bump the revision.
        if dryness is None:
            return current, False, None
        chosen = _normalized_dryness(dryness, default=existing["dryness"])
        if chosen is None:
            return current, False, "GARMENT_DRYNESS_INVALID"
        if chosen == existing["dryness"]:
            return current, False, None
    default_dryness = (
        existing["dryness"]
        if (
            dryness is None
            and existing["state"] == "wear"
            and existing["garment_id"] == garment
            and existing["dryness"] in ("damp", "wet")
        )
        else "unknown"
    )
    chosen = _normalized_dryness(dryness, default=default_dryness)
    if chosen is None:
        return current, False, "GARMENT_DRYNESS_INVALID"
    drying = existing["drying"] if (existing["state"] == "hang"
                                    and existing["garment_id"] == garment
                                    and existing["dryness"] in ("damp", "wet")
                                    and chosen in ("damp", "wet")
                                    and existing["drying"] is not None) else None
    if chosen in ("damp", "wet") and drying is None:
        drying = {"started_at": _iso(now_iso), "total_seconds": DRYING_SECONDS}
    preserved_source = (
        VERIFIED_OUTDOOR_EXPOSURE_SOURCE
        if (
            existing["garment_id"] == garment
            and existing.get("dampness_source") == VERIFIED_OUTDOOR_EXPOSURE_SOURCE
            and chosen in ("damp", "wet")
        )
        else SELF_DECLARED_SOURCE
    )
    wetted_at = (
        existing.get("wetted_at")
        if (existing["garment_id"] == garment and chosen in ("damp", "wet"))
        else None
    )
    current["garment"] = {
        "garment_id": garment,
        "label": existing["label"] if existing["garment_id"] == garment else None,
        "state": "hang",
        "dryness": chosen,
        "dampness_source": preserved_source,
        "wetted_at": wetted_at,
        "exposure_operation_keys": list(existing.get("exposure_operation_keys") or []),
        "hang_position": position,
        "drying": drying,
    }
    return _bump(current, now_iso), True, None


def derive_garment(state: Mapping[str, Any], now_iso: Any) -> dict[str, Any]:
    """The garment as it is now, including the elapsed-only drying derivation."""

    garment = state.get("garment") or {}
    if not garment.get("state"):
        return {"status": "unknown", "reason_code": "OUTERWEAR_NOT_DECLARED",
                "state": None, "dryness": "unknown", "garment_id": None,
                "label": None, "hang_position": None, "dampness_source": None,
                "wetted_at": None, "drying": None,
                "source": SIMULATION_SOURCE, "simulation": True,
                "rewrites_body": False}
    damp_src = garment.get("dampness_source")
    row: dict[str, Any] = {
        "status": "available",
        "reason_code": None,
        "state": garment.get("state"),
        "dryness": garment.get("dryness") or "unknown",
        "garment_id": garment.get("garment_id"),
        "label": garment.get("label"),
        "hang_position": garment.get("hang_position"),
        "dampness_source": damp_src,
        "wetted_at": garment.get("wetted_at"),
        "source": (
            VERIFIED_OUTDOOR_EXPOSURE_SOURCE
            if damp_src == VERIFIED_OUTDOOR_EXPOSURE_SOURCE
            else SIMULATION_SOURCE
        ),
        "simulation": damp_src != VERIFIED_OUTDOOR_EXPOSURE_SOURCE,
        "rewrites_body": False,
        "drying": None,
    }
    drying = garment.get("drying")
    if garment.get("state") == "hang" and isinstance(drying, Mapping):
        elapsed = _elapsed_seconds(drying.get("started_at"), now_iso)
        total = _int_or_none(drying.get("total_seconds")) or DRYING_SECONDS
        if elapsed is None:
            row["dryness"] = "unknown"
            row["drying"] = {"status": "unknown", "reason_code": "CLOCK_UNAVAILABLE",
                             "started_at": drying.get("started_at"),
                             "total_seconds": total, "derived": True,
                             "source": SIMULATION_SOURCE}
        elif elapsed < 0:
            # A backwards clock never warms or dries anything, and never invents progress.
            row["dryness"] = "unknown"
            row["drying"] = {"status": "unknown", "reason_code": "CLOCK_ROLLBACK",
                             "started_at": drying.get("started_at"),
                             "total_seconds": total, "elapsed_seconds": elapsed,
                             "derived": True, "source": SIMULATION_SOURCE}
        else:
            if elapsed >= total:
                derived = "dry"
            elif garment.get("dryness") == "wet" and elapsed < (total / 2.0):
                derived = "wet"
            else:
                derived = "damp"
            row["dryness"] = derived
            row["drying"] = {"status": "derived", "reason_code": None,
                             "started_at": drying.get("started_at"),
                             "total_seconds": total,
                             "elapsed_seconds": round(elapsed, 3),
                             "remaining_seconds": max(0, int(total - elapsed)),
                             "derived": True, "source": SIMULATION_SOURCE}
    return row


def record_outdoor_weather_exposure(
    root: Path | str,
    *,
    place_id: str,
    weather: str,
    duration_seconds: float,
    has_umbrella: bool = False,
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Record verified outdoor rain exposure onto worn outerwear (idempotent, zero-LLM).

    Passive indoor ambient sound templates never enter here and remain governed by
    ``AMBIENT_IS_TEMPLATE_NOT_WETNESS_EVIDENCE``.  Indoor/sheltered places, non-rain
    weather, umbrella protection, or brief exposures (< 180s) are 100% zero-write no-ops.
    """

    paths = _instance_paths.resolve_instance_paths(root)
    day_root = paths.day_root
    slice_info = _instance_paths.map_world_place_to_slices(str(place_id or ""))
    is_outdoor = bool(slice_info.get("is_outdoor"))
    norm_weather = str(weather or "").strip().lower()
    if isinstance(duration_seconds, bool) or not isinstance(duration_seconds, (int, float)):
        dur = 0.0
    else:
        import math as _math

        dur = float(duration_seconds) if _math.isfinite(float(duration_seconds)) else 0.0
    umbrella = bool(has_umbrella)
    eff_now = _iso(now_iso) or datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")

    base_meta = {
        "ok": True,
        "place_id": slice_info.get("world_place_id"),
        "v04_place_id": slice_info.get("v04_place_id"),
        "is_outdoor": is_outdoor,
        "weather": norm_weather,
        "duration_seconds": round(max(0.0, dur), 3),
        "has_umbrella": umbrella,
        "llm_calls": 0,
    }
    if not is_outdoor:
        return {
            **base_meta,
            "exposed": False,
            "changed": False,
            "replayed": False,
            "reason_code": "INDOOR_OR_SHELTERED",
        }
    if norm_weather not in RAIN_EXPOSURE_WEATHERS:
        return {
            **base_meta,
            "exposed": False,
            "changed": False,
            "replayed": False,
            "reason_code": "WEATHER_NOT_RAIN",
        }
    if umbrella:
        return {
            **base_meta,
            "exposed": False,
            "changed": False,
            "replayed": False,
            "reason_code": "PROTECTED_BY_UMBRELLA",
        }
    if dur < OUTDOOR_EXPOSURE_MIN_SECONDS:
        return {
            **base_meta,
            "exposed": False,
            "changed": False,
            "replayed": False,
            "reason_code": "EXPOSURE_TOO_BRIEF",
        }

    clean_op_key = _optional_text(operation_key, 160)
    target_dryness = (
        "wet"
        if (norm_weather in HEAVY_RAIN_EXPOSURE_WEATHERS and dur >= OUTDOOR_EXPOSURE_WET_SECONDS)
        else "damp"
    )

    with _tx.state_file_lock(state_path(day_root)):
        current, state_reason = read_state(day_root)
        if state_reason is not None:
            return {
                **base_meta,
                "ok": False,
                "exposed": False,
                "changed": False,
                "replayed": False,
                "reason_code": state_reason,
            }
        existing = current["garment"]
        existing_ops = list(existing.get("exposure_operation_keys") or [])
        if clean_op_key is not None and clean_op_key in existing_ops:
            return {
                **base_meta,
                "exposed": True,
                "changed": False,
                "replayed": True,
                "reason_code": "ALREADY_APPLIED",
                "garment_id": existing.get("garment_id"),
                "dryness": existing.get("dryness"),
                "dampness_source": existing.get("dampness_source"),
                "wetted_at": existing.get("wetted_at"),
                "revision": current.get("revision"),
                "garment": derive_garment(current, eff_now),
            }

        garment_id = existing.get("garment_id") or DEFAULT_OUTERWEAR_GARMENT_ID
        label = existing.get("label") or (
            DEFAULT_OUTERWEAR_LABEL if garment_id == DEFAULT_OUTERWEAR_GARMENT_ID else None
        )
        effective_dryness = (
            "wet"
            if (existing.get("state") == "wear" and existing.get("dryness") == "wet")
            else target_dryness
        )
        wetted_at = (
            existing.get("wetted_at")
            if (
                existing.get("state") == "wear"
                and existing.get("dryness") in ("damp", "wet")
                and existing.get("wetted_at")
            )
            else eff_now
        )
        next_ops = list(existing_ops)
        if clean_op_key is not None:
            next_ops.append(clean_op_key)
            next_ops = next_ops[-MAX_EXPOSURE_OPERATION_KEYS:]

        next_state = _validate_state(dict(current))
        next_state["garment"] = {
            "garment_id": garment_id,
            "label": label,
            "state": "wear",
            "dryness": effective_dryness,
            "dampness_source": VERIFIED_OUTDOOR_EXPOSURE_SOURCE,
            "wetted_at": wetted_at,
            "exposure_operation_keys": next_ops,
            "hang_position": None,
            "drying": None,
        }
        bumped = _bump(next_state, eff_now)
        written = write_state(day_root, bumped)
        return {
            **base_meta,
            "exposed": True,
            "changed": True,
            "replayed": False,
            "reason_code": None,
            "garment_id": garment_id,
            "dryness": effective_dryness,
            "dampness_source": VERIFIED_OUTDOOR_EXPOSURE_SOURCE,
            "wetted_at": wetted_at,
            "revision": written.get("revision"),
            "garment": derive_garment(written, eff_now),
        }


# ---------------------------------------------------------------------------------------------
# care offerings: one drink slot + one cushion slot
# ---------------------------------------------------------------------------------------------


def _location_match(offer: Mapping[str, Any], place_id: Any, area_id: Any) -> Optional[bool]:
    if not offer:
        return None
    place = _optional_text(place_id, 80)
    area = _optional_text(area_id, 80)
    if place is None or area is None:
        return None
    return (offer.get("bound_place_id") == place
            and offer.get("bound_area_id") == area)


def _new_offer(*, slot: str, kind: str, actor_side: str, position: str,
               place_id: str, area_id: str, now_iso: str,
               bound_item: Optional[Mapping[str, Any]]) -> dict[str, Any]:
    offered_at = _iso(now_iso) or now_iso
    offer: dict[str, Any] = {
        "slot": slot,
        "offer_id": "%s:%s:%s:%s:%s:%s" % (slot, kind, actor_side, place_id, area_id,
                                            offered_at)[:MAX_OFFER_ID],
        "kind": kind,
        "actor_side": actor_side,
        "position": position,
        "bound_place_id": place_id,
        "bound_area_id": area_id,
        "offered_at": offered_at,
        "state": "available",
        "taken_at": None,
        "used_at": None,
        "closed_at": None,
    }
    if slot == "drink":
        offer["temperature"] = {"placed_at": offered_at, "initial": "warm",
                                "final": "room_temp", "cooling_seconds": COOLING_SECONDS}
        offer["bound_item_instance_id"] = (bound_item or {}).get("item_instance_id")
        offer["bound_item_label"] = (bound_item or {}).get("label")
        offer["drink_operation_key"] = None
        offer["receipt_ref"] = None
        offer["consumed_at"] = None
        offer["pending_unknown"] = False
    return offer


def offer_care(state: Mapping[str, Any], *, slot: Any, kind: Any, actor_side: Any,
               position: Any, place_id: Any, area_id: Any, now_iso: str,
               bound_item: Optional[Mapping[str, Any]] = None
               ) -> tuple[dict[str, Any], bool, Optional[str], Optional[dict[str, Any]]]:
    """Place one bounded local offer.  Same content never resets placed/cooling time."""

    current = _validate_state(dict(state))
    if slot not in CARE_SLOTS:
        return current, False, "CARE_SLOT_INVALID", None
    if actor_side not in CARE_ACTORS:
        return current, False, "CARE_ACTOR_INVALID", None
    if position not in CARE_POSITIONS:
        return current, False, "CARE_POSITION_INVALID", None
    if slot == "drink":
        if kind not in DRINK_KINDS:
            return current, False, "DRINK_KIND_INVALID", None
    elif kind not in CUSHION_KINDS:
        return current, False, "CUSHION_KIND_INVALID", None
    place = _optional_text(place_id, 80)
    area = _optional_text(area_id, 80)
    if place is None or area is None:
        return current, False, LOCATION_UNREADABLE, None
    item = None
    if slot == "drink" and isinstance(bound_item, Mapping):
        item_id = _optional_text(bound_item.get("item_instance_id"), 160)
        if item_id is not None:
            item = {"item_instance_id": item_id,
                    "label": _optional_text(bound_item.get("label"), MAX_LABEL)}
    existing = current["care"].get(slot)
    if isinstance(existing, Mapping):
        if existing.get("state") in ("taken", "in_use", "consumed"):
            return current, False, "CARE_SLOT_LOCKED_BY_SUBJECT", existing
        if (existing.get("state") == "available"
                and existing.get("kind") == kind
                and existing.get("actor_side") == actor_side
                and existing.get("position") == position
                and existing.get("bound_place_id") == place
                and existing.get("bound_area_id") == area):
            return current, False, None, existing
    current["care"][slot] = _new_offer(slot=slot, kind=str(kind), actor_side=str(actor_side),
                                       position=str(position), place_id=place, area_id=area,
                                       now_iso=now_iso, bound_item=item)
    return _bump(current, now_iso), True, None, current["care"][slot]


def _care_row(state: Mapping[str, Any], slot: str) -> Optional[dict[str, Any]]:
    care = state.get("care") or {}
    row = care.get(slot)
    return dict(row) if isinstance(row, Mapping) else None


def take_drink(state: Mapping[str, Any], *, place_id: Any, area_id: Any, now_iso: str
               ) -> tuple[dict[str, Any], bool, Optional[str], Optional[dict[str, Any]]]:
    current = _validate_state(dict(state))
    row = _care_row(current, "drink")
    if row is None:
        return current, False, "NO_DRINK_OFFER", None
    if row.get("state") == "taken":
        return current, False, None, row
    if row.get("state") != "available":
        return current, False, "DRINK_NOT_AVAILABLE", row
    if _location_match(row, place_id, area_id) is not True:
        return current, False, "LOCATION_CHANGED", row
    row["state"] = "taken"
    row["taken_at"] = _iso(now_iso)
    current["care"]["drink"] = row
    return _bump(current, now_iso), True, None, row


def mark_drink_result(state: Mapping[str, Any], *, outcome: str, receipt_ref: Any,
                      operation_key: Any, now_iso: str
                      ) -> tuple[dict[str, Any], bool]:
    """Apply one owner outcome to the local slot; the owner already decided the intake."""

    current = _validate_state(dict(state))
    existing = _care_row(current, "drink")
    if existing is None:
        return current, False
    if existing.get("state") == "consumed" and outcome == "consumed":
        # The terminal local fact is recorded once; a replay never re-stamps the time.
        return current, False
    row = dict(existing)
    key = _optional_text(operation_key, 160)
    if outcome == "consumed":
        row["state"] = "consumed"
        row["consumed_at"] = _iso(now_iso) or row.get("consumed_at")
        row["receipt_ref"] = _optional_text(receipt_ref, 160) or row.get("receipt_ref")
        row["drink_operation_key"] = key
        row["pending_unknown"] = False
    elif outcome == "unknown":
        # Never mark consumed while the owner is unknown; reconcile with the same key.
        row["pending_unknown"] = True
        row["drink_operation_key"] = key
    elif outcome == "refused":
        row["pending_unknown"] = False
        row["drink_operation_key"] = key
    else:
        return current, False
    if row == existing:
        return current, False
    current["care"]["drink"] = row
    return _bump(current, now_iso), True


def use_cushion(state: Mapping[str, Any], *, pose: Any, place_id: Any, area_id: Any,
                now_iso: str
                ) -> tuple[dict[str, Any], bool, Optional[str], Optional[dict[str, Any]]]:
    current = _validate_state(dict(state))
    row = _care_row(current, "cushion")
    if row is None:
        return current, False, "NO_CUSHION_OFFER", None
    if row.get("state") == "in_use":
        if pose == "seated" and _location_match(row, place_id, area_id) is True:
            return current, False, None, row
        return current, False, ("POSTURE_NOT_SEATED" if pose != "seated"
                                else "LOCATION_CHANGED"), row
    if row.get("state") != "available":
        return current, False, "CUSHION_NOT_AVAILABLE", row
    if _location_match(row, place_id, area_id) is not True:
        return current, False, "LOCATION_CHANGED", row
    if pose != "seated":
        # A cushion on the floor is a support condition, not a remote support claim.
        return current, False, "POSTURE_NOT_SEATED", row
    row["state"] = "in_use"
    row["used_at"] = _iso(now_iso)
    current["care"]["cushion"] = row
    return _bump(current, now_iso), True, None, row


def stow_care(state: Mapping[str, Any], *, slot: Any, now_iso: str
              ) -> tuple[dict[str, Any], bool, Optional[str], Optional[dict[str, Any]]]:
    current = _validate_state(dict(state))
    if slot not in CARE_SLOTS:
        return current, False, "CARE_SLOT_INVALID", None
    row = _care_row(current, str(slot))
    if row is None:
        return current, False, "NO_CARE_OFFER", None
    if row.get("state") in ("stowed", "withdrawn", "consumed"):
        return current, False, "CARE_ALREADY_CLOSED", row
    row["state"] = "stowed"
    row["closed_at"] = _iso(now_iso)
    current["care"][str(slot)] = row
    return _bump(current, now_iso), True, None, row


def withdraw_care(state: Mapping[str, Any], *, slot: Any, now_iso: str
                  ) -> tuple[dict[str, Any], bool, Optional[str], Optional[dict[str, Any]]]:
    """A partner may only withdraw an offer the subject has not touched."""

    current = _validate_state(dict(state))
    if slot not in CARE_SLOTS:
        return current, False, "CARE_SLOT_INVALID", None
    row = _care_row(current, str(slot))
    if row is None:
        return current, False, "NO_CARE_OFFER", None
    if row.get("actor_side") != "partner":
        return current, False, "WITHDRAW_NOT_OWNER", row
    if row.get("state") == "withdrawn":
        return current, False, None, row
    if row.get("state") != "available":
        return current, False, "SUBJECT_HAS_TOUCHED", row
    row["state"] = "withdrawn"
    row["closed_at"] = _iso(now_iso)
    current["care"][str(slot)] = row
    return _bump(current, now_iso), True, None, row


def temperature_band(offer: Mapping[str, Any], now_iso: Any) -> dict[str, Any]:
    temperature = offer.get("temperature") if isinstance(offer.get("temperature"),
                                                          Mapping) else {}
    placed = temperature.get("placed_at") or offer.get("offered_at")
    total = _int_or_none(temperature.get("cooling_seconds")) or COOLING_SECONDS
    elapsed = _elapsed_seconds(placed, now_iso)
    base = {"placed_at": _iso(placed), "initial": "warm", "final": "room_temp",
            "cooling_seconds": total, "source": SIMULATION_SOURCE,
            "derived_from_elapsed": True, "never_rewritten": True}
    if elapsed is None:
        base.update({"band": "unknown", "reason_code": "CLOCK_UNAVAILABLE",
                     "elapsed_seconds": None})
        return base
    if elapsed < 0:
        # A backwards clock does not reheat; it makes the band unknown, conservatively.
        base.update({"band": "unknown", "reason_code": "CLOCK_ROLLBACK",
                     "elapsed_seconds": elapsed})
        return base
    if elapsed < total / 3:
        band = "warm"
    elif elapsed < (2 * total) / 3:
        band = "tepid"
    else:
        band = "room_temp"
    base.update({"band": band, "reason_code": None,
                 "elapsed_seconds": round(elapsed, 3)})
    return base


def derive_care(state: Mapping[str, Any], *, now_iso: Any, place_id: Any, area_id: Any,
                pose: Any) -> dict[str, Any]:
    drink = _care_row(state, "drink")
    cushion = _care_row(state, "cushion")
    drink_out: Optional[dict[str, Any]] = None
    if drink is not None:
        match = _location_match(drink, place_id, area_id)
        drink_out = {
            "slot": "drink", "kind": drink.get("kind"),
            "actor_side": drink.get("actor_side"), "position": drink.get("position"),
            "state": drink.get("state"),
            "bound": {"place_id": drink.get("bound_place_id"),
                      "area_id": drink.get("bound_area_id")},
            "location_match": match,
            "available_here": bool(drink.get("state") == "available" and match is True),
            "taken": drink.get("state") in ("taken", "consumed"),
            "temperature": temperature_band(drink, now_iso),
            "bound_item": ({"item_instance_id": drink.get("bound_item_instance_id"),
                            "label": drink.get("bound_item_label")}
                           if drink.get("bound_item_instance_id") else None),
            "drink_supported": bool(drink.get("bound_item_instance_id")),
            "receipt_ref": drink.get("receipt_ref"),
            "consumed_at": drink.get("consumed_at"),
            "pending_unknown": bool(drink.get("pending_unknown")),
            "source": SIMULATION_SOURCE, "simulation": True,
            "changes_needs": False,
        }
        if not drink_out["drink_supported"]:
            drink_out["drink_reason_code"] = "NO_THIRST_RELIEVING_CONSUMABLE"
    cushion_out: Optional[dict[str, Any]] = None
    if cushion is not None:
        match = _location_match(cushion, place_id, area_id)
        support_active = bool(cushion.get("state") == "in_use" and match is True
                              and pose == "seated")
        reason = None
        if cushion.get("state") == "in_use" and not support_active:
            if pose != "seated":
                reason = "POSTURE_CHANGED"
            elif match is not True:
                reason = "LOCATION_CHANGED"
        cushion_out = {
            "slot": "cushion", "kind": cushion.get("kind"),
            "actor_side": cushion.get("actor_side"), "position": cushion.get("position"),
            "state": cushion.get("state"),
            "bound": {"place_id": cushion.get("bound_place_id"),
                      "area_id": cushion.get("bound_area_id")},
            "location_match": match,
            "available_here": bool(cushion.get("state") == "available" and match is True),
            "support_active": support_active,
            "support_reason_code": reason,
            "support_rechecked": True,
            "source": SIMULATION_SOURCE, "simulation": True,
            "changes_needs": False,
        }
    return {"drink": drink_out, "cushion": cushion_out,
            "slots": {"drink": 1, "cushion": 1},
            "offer_source": SIMULATION_SOURCE,
            "changes_relationship": False, "changes_activity": False,
            "auto_follows_location": False}


# ---------------------------------------------------------------------------------------------
# the bounded four-modality projection
# ---------------------------------------------------------------------------------------------


def world_context(world_result: Mapping[str, Any]) -> dict[str, Any]:
    data = world_result.get("data") if isinstance(world_result.get("data"), Mapping) else {}
    location = data.get("location") if isinstance(data.get("location"), Mapping) else {}
    world = data.get("world") if isinstance(data.get("world"), Mapping) else {}
    environment = data.get("local_environment") \
        if isinstance(data.get("local_environment"), Mapping) else {}
    light = environment.get("light") if isinstance(environment.get("light"),
                                                   Mapping) else {}
    travel = data.get("travel") if isinstance(data.get("travel"), Mapping) else {}
    available = bool(world_result.get("ok") and location.get("status") == "available")
    return {
        "status": "available" if available else "unavailable",
        "reason_code": None if available else str(
            location.get("reason_code") or world_result.get("reason_code")
            or "WORLD_UNAVAILABLE"),
        "place_id": location.get("place_id") if available else None,
        "area_id": location.get("area_id") if available else None,
        "home": bool(location.get("home")) if available else None,
        "local_time": world.get("local_time"),
        "local_date": world.get("local_date"),
        "light": {"status": str(light.get("status") or "unknown"),
                  "reason_code": light.get("reason_code") or None,
                  "power": light.get("power"), "band": light.get("band"),
                  "source": "world_room_environment"},
        "travelling": str(travel.get("status") or "") == "in_progress",
        "source": WORLD_READ_SOURCE,
    }


def body_context(body_view: Mapping[str, Any]) -> dict[str, Any]:
    raw_data = body_view.get("data")
    data = raw_data if isinstance(raw_data, Mapping) else {}
    needs = data.get("needs")
    return {
        "status": str(body_view.get("status") or "unavailable"),
        "reason_code": body_view.get("reason_code") or None,
        "pose": data.get("pose"),
        "orientation": data.get("orientation"),
        "recovery": data.get("recovery") if isinstance(data.get("recovery"),
                                                        Mapping) else None,
        "signals": [row for row in (data.get("signals") or []) if isinstance(row, Mapping)],
        "needs": dict(needs) if isinstance(needs, Mapping) else None,
        "needs_status": "available" if isinstance(needs, Mapping) else "unknown",
        "rest_evidence": data.get("rest_evidence"),
        "signals_status": data.get("signals_status"),
        "bands_only": True,
        "raw_values_exposed": False,
        "source": BODY_SIGNAL_SOURCE,
    }


def _region(world: Mapping[str, Any], local_position: Mapping[str, Any],
            bound_match: Optional[bool]) -> dict[str, Any]:
    zone = local_position.get("zone") or "unknown"
    return {
        "place_id": world.get("place_id"),
        "area_id": world.get("area_id"),
        "local_zone": zone,
        "local_zone_source": SIMULATION_SOURCE,
        "area_source": WORLD_READ_SOURCE,
        "bound": {"place_id": local_position.get("bound_place_id"),
                  "area_id": local_position.get("bound_area_id")},
        "at_declared_position": bound_match,
    }


def _modality(name: str, *, status: str, quality: Optional[str], salience: str,
              region: Mapping[str, Any], source_refs: list[str], simulation: bool,
              reason_code: Optional[str] = None, **extra: Any) -> dict[str, Any]:
    if salience not in SALIENCE:
        raise ValueError("invalid salience")
    row = {
        "modality": name,
        "status": status,
        "quality": quality,
        "salience": salience,
        "region": dict(region),
        "source_refs": [str(item) for item in source_refs],
        "simulation": bool(simulation),
        "reason_code": reason_code,
        "claims_subjective_experience": False,
        "diagnoses_pain": False,
    }
    row.update(extra)
    return row


def _local_position_match(state: Mapping[str, Any], world: Mapping[str, Any]
                          ) -> Optional[bool]:
    position = state.get("local_position") or {}
    if not position.get("zone") or position.get("zone") == "unknown":
        return None
    if world.get("status") != "available":
        return None
    return (position.get("bound_place_id") == world.get("place_id")
            and position.get("bound_area_id") == world.get("area_id"))


def _seasonal_context_readonly(
    world_result: Mapping[str, Any],
    world: Mapping[str, Any],
    now_iso: Any,
) -> dict[str, Any]:
    """Pure zero-write seasonal/solar-term context for somatic and care views."""
    moment = parse_instant(now_iso) or parse_instant(world.get("local_time"))
    if moment is None:
        local_date = world.get("local_date")
        if isinstance(local_date, str) and local_date.strip():
            moment = parse_instant(local_date.strip() + "T12:00:00+08:00")
    if moment is None:
        return {
            "status": "unavailable",
            "reason_code": "CLOCK_UNAVAILABLE",
            "season": None,
            "solar_term_name_cn": None,
            "sunlight_window": None,
            "tea_cooling_multiplier": None,
            "seasonal_thermal_note_cn": None,
        }
    raw_data = world_result.get("data") if isinstance(world_result.get("data"), Mapping) else {}
    world_block = raw_data.get("world") if isinstance(raw_data.get("world"), Mapping) else {}
    explicit_season = _season_pulse.normalize_season(world_block.get("season"))
    pulse = _season_pulse.project_season_solar_pulse(
        now_iso=moment,
        explicit_season=explicit_season,
    )
    micro = pulse["microclimate"]
    solar_term = pulse["solar_term"]
    return {
        "season": str(pulse["season"]),
        "season_label_cn": str(pulse["season_label_cn"]),
        "solar_term_name_cn": str(solar_term["term_name_cn"]),
        "solar_term_idx": int(solar_term["solar_term_idx"]),
        "sunlight_window": str(micro["sunlight_window"]),
        "tea_cooling_multiplier": float(micro["tea_cooling_multiplier"]),
        "seasonal_thermal_note_cn": str(micro["seasonal_thermal_note_cn"]),
    }


def _load_somatic_forget_barrier_zero_write(root: Path | str) -> dict[str, Any]:
    if _rlf is None:
        return {"fail_closed": True, "barrier_active": True}
    try:
        loader = getattr(_rlf, "load_unified_forget_barrier", None)
        if callable(loader):
            try:
                barrier = loader(root, fail_closed=True)
            except TypeError:
                barrier = loader(root)
        else:
            barrier = _rlf.load_unified_forget_barrier_readonly(root)
        if not isinstance(barrier, Mapping):
            return {"fail_closed": True, "barrier_active": True}
        return dict(barrier)
    except Exception:
        return {"fail_closed": True, "barrier_active": True}


def project_composable_somatic_hints_zero_write(
    root: Path | str,
    *,
    has_subject_capability: bool = False,
    now_iso: Optional[str] = None,
    weather_summary: Optional[str] = None,
    season: Optional[str] = None,
    window_state: Optional[str] = None,
    room_chill: Optional[Any] = None,
    sleep_debt: Optional[Any] = None,
) -> dict[str, Any]:
    """Zero-write gentle opt-in somatic hints from Ch.51 composable body modules.

    Strictly subject-private by default; partner perspective sees nothing unless an
    active enabled module explicitly opted into ``share_general_discomfort_hint=True``,
    in which case only the neutral general discomfort hint is surfaced.
    """
    perspective = "subject" if has_subject_capability else "partner"
    barrier = _load_somatic_forget_barrier_zero_write(root)
    if bool(barrier.get("fail_closed")):
        return {
            "perspective": perspective,
            "available": False,
            "hints": [],
            "general_discomfort_hint_cn": None,
            "private_to_subject": not has_subject_capability,
            "fail_closed": True,
            "llm_calls": 0,
        }
    if _composable_body is None:
        return {
            "perspective": perspective,
            "available": False,
            "hints": [],
            "general_discomfort_hint_cn": None,
            "private_to_subject": True,
            "fail_closed": False,
            "llm_calls": 0,
        }

    projected = _composable_body.read_composable_body_zero_write(
        root,
        has_subject_capability=bool(has_subject_capability),
        now_iso=now_iso,
        weather_summary=weather_summary,
        season=season,
        window_state=window_state,
        room_chill=room_chill,
        sleep_debt=sleep_debt,
    )
    barrier_active = bool(barrier.get("barrier_active") or barrier.get("blocked_ids"))

    def _blocked(item: Any) -> bool:
        if not barrier_active or _rlf is None:
            return False
        return bool(_rlf.is_entity_forget_blocked(item, barrier))

    raw_general = projected.get("general_discomfort_hint_cn")
    general_hint = (
        str(raw_general).strip()
        if isinstance(raw_general, str) and raw_general.strip() and not _blocked(raw_general)
        else None
    )

    if not has_subject_capability:
        partner_hints = (
            [{"kind": "general_discomfort_hint", "hint_cn": general_hint}]
            if general_hint
            else []
        )
        return {
            "perspective": "partner",
            "available": bool(general_hint),
            "hints": partner_hints,
            "general_discomfort_hint_cn": general_hint,
            "private_to_subject": False if general_hint else True,
            "fail_closed": False,
            "llm_calls": 0,
        }

    hints: list[dict[str, Any]] = []
    menstrual = projected.get("menstrual_cycle")
    if isinstance(menstrual, Mapping) and menstrual.get("enabled"):
        m_feeling = str(menstrual.get("current_feeling_cn") or "").strip()
        if m_feeling and not _blocked(m_feeling):
            hints.append({
                "pack_id": "menstrual_cycle",
                "hint_cn": m_feeling,
                "phase": "active" if menstrual.get("in_active_window") else "pre_window",
            })

    opt_mods = projected.get("optional_modules")
    if isinstance(opt_mods, Mapping):
        for mod_id, mod in opt_mods.items():
            if not isinstance(mod, Mapping):
                continue
            if not (mod.get("enabled") and mod.get("active")):
                continue
            line = str(mod.get("current_feeling_cn") or "").strip()
            if line and not _blocked(line):
                hints.append({
                    "pack_id": str(mod_id),
                    "hint_cn": line,
                    "trigger_cues": list(mod.get("trigger_cues") or []),
                })

    return {
        "perspective": "subject",
        "available": bool(hints),
        "hints": hints,
        "general_discomfort_hint_cn": general_hint,
        "private_to_subject": True,
        "fail_closed": False,
        "llm_calls": 0,
    }


def somatic_block(*, world_result: Mapping[str, Any], body_view: Mapping[str, Any],
                  state: Mapping[str, Any], state_reason: Optional[str],
                  now_iso: Any, soundscape: Optional[Mapping[str, Any]] = None,
                  root: Optional[Path | str] = None,
                  has_subject_capability: bool = False,
                  weather_summary: Optional[str] = None,
                  sleep_debt: Optional[Any] = None,
                  ) -> dict[str, Any]:
    """The pure four-layer read: real owners + this instance's explicit simulation."""

    world = world_context(world_result)
    body = body_context(body_view)
    garment = derive_garment(state, now_iso)
    position = state.get("local_position") or {}
    match = _local_position_match(state, world)
    effective_spot = state.get(EFFECTIVE_SPOT_KEY)
    region = _region(world, position, match)
    window_state = (state.get("window") or {}).get("state")
    care = derive_care(state, now_iso=now_iso, place_id=world.get("place_id"),
                       area_id=world.get("area_id"), pose=body.get("pose"))
    pose = body.get("pose")

    # -- thermal: only a declared window-side position plus a known open window is cool.
    if world.get("status") != "available":
        thermal = _modality("thermal", status="unknown", quality=None, salience="none",
                            region=region, source_refs=["world:location"],
                            simulation=False, reason_code=world.get("reason_code"))
    elif window_state not in WINDOW_STATES:
        thermal = _modality("thermal", status="unknown", quality=None, salience="none",
                            region=region, source_refs=["local:window"],
                            simulation=True, reason_code="WINDOW_STATE_UNKNOWN")
    elif window_state == "closed":
        thermal = _modality("thermal", status="none", quality=None, salience="none",
                            region=region,
                            source_refs=["local:window:closed"],
                            simulation=True,
                            reason_code="WINDOW_CLOSED_NO_THERMAL_SOURCE")
    elif (match is not True or position.get("zone") != "window_side"
          or (effective_spot is not None and effective_spot != "window_side")):
        # Being in a bedroom is not evidence of standing by its window; and once the
        # micro-zone's own current spot says she is elsewhere, a stale phone-side
        # window declaration is no longer evidence of a current window-side chill.
        # The phone declaration itself stays untouched on disk.
        thermal = _modality("thermal", status="unknown", quality=None, salience="none",
                            region=region,
                            source_refs=["local:window:%s" % window_state],
                            simulation=True,
                            reason_code="NO_WINDOW_PROXIMITY_EVIDENCE",
                            effective_spot_id=effective_spot)
    else:
        thermal = _modality(
            "thermal", status="available", quality="cool",
            # SALIENCE is the module's own closed vocabulary; "mild" was never in
            # it and an ajar window raised ValueError instead of projecting.
            salience="low" if window_state == "ajar" else "medium",
            region=region,
            source_refs=["local:window:%s" % window_state,
                         "local:position:window_side",
                         "world:area:%s" % (world.get("area_id") or "unknown")],
            simulation=True,
            limitation="cool is a bounded local projection, not a temperature measurement")

    tp_raw = state.get("thermal_pulse")
    if (
        thermal.get("status") != "available"
        and world.get("status") == "available"
        and isinstance(tp_raw, Mapping)
        and tp_raw.get("warmth_effect") in THERMAL_PULSE_EFFECTS
    ):
        tp_elapsed = _elapsed_seconds(tp_raw.get("applied_at"), now_iso)
        tp_total = _int_or_none(tp_raw.get("cooling_seconds")) or COOLING_SECONDS
        if tp_elapsed is not None and 0.0 <= tp_elapsed < float(tp_total):
            tp_eff = str(tp_raw.get("warmth_effect"))
            tp_qual = "warm" if tp_eff == "warming" else "cool"
            tp_sal = "medium" if tp_elapsed < (tp_total / 2.0) else "low"
            thermal = _modality(
                "thermal",
                status="available",
                quality=tp_qual,
                salience=tp_sal,
                region=region,
                source_refs=["local:thermal_pulse:%s" % tp_eff],
                simulation=True,
                limitation="consumed drink/food thermal sensation is a bounded fading projection",
            )

    # -- moisture: only a worn outerwear she explicitly declared.  Rain sound is not wetness.
    if garment.get("status") != "available":
        moisture = _modality("moisture", status="unknown", quality=None, salience="none",
                             region=region, source_refs=["local:garment"],
                             simulation=True, reason_code="OUTERWEAR_NOT_DECLARED")
    elif garment.get("state") != "wear":
        moisture = _modality("moisture", status="none", quality=None, salience="none",
                             region=region, source_refs=["local:garment:hang"],
                             simulation=True, reason_code="OUTERWEAR_NOT_WORN")
    else:
        dryness = garment.get("dryness")
        damp_src = garment.get("dampness_source")
        is_sim = damp_src != VERIFIED_OUTDOOR_EXPOSURE_SOURCE
        if dryness == "wet":
            moisture = _modality("moisture", status="available", quality="wet",
                                 salience="high", region=region,
                                 source_refs=["local:garment:%s:wet"
                                              % garment.get("garment_id")],
                                 simulation=is_sim,
                                 dampness_source=damp_src,
                                 wetted_at=garment.get("wetted_at"))
        elif dryness == "damp":
            moisture = _modality("moisture", status="available", quality="damp",
                                 salience="medium", region=region,
                                 source_refs=["local:garment:%s:damp"
                                              % garment.get("garment_id")],
                                 simulation=is_sim,
                                 dampness_source=damp_src,
                                 wetted_at=garment.get("wetted_at"))
        elif dryness == "dry":
            moisture = _modality("moisture", status="available", quality="dry",
                                 salience="low", region=region,
                                 source_refs=["local:garment:%s:dry"
                                              % garment.get("garment_id")],
                                 simulation=True,
                                 dampness_source=damp_src)
        else:
            moisture = _modality("moisture", status="unknown", quality=None,
                                 salience="none", region=region,
                                 source_refs=["local:garment:%s"
                                              % garment.get("garment_id")],
                                 simulation=True, reason_code="GARMENT_DRYNESS_UNKNOWN")

    # -- posture: real pose + real rest surface; no duration, so no "sat too long".
    if body.get("status") == "unavailable" or pose is None:
        posture = _modality("posture", status="unknown", quality=None, salience="none",
                            region=region, source_refs=["body:pose"],
                            simulation=False,
                            reason_code=body.get("reason_code") or "BODY_VIEW_UNAVAILABLE")
    else:
        cushion_active = bool((care.get("cushion") or {}).get("support_active"))
        rest_evidence = body.get("rest_evidence")
        if rest_evidence:
            quality = "supported_world_surface"
            sources = ["body:pose:%s" % pose, "body:rest_evidence:%s" % rest_evidence]
        elif cushion_active:
            quality = "supported_local_cushion"
            sources = ["body:pose:%s" % pose, "local:cushion:support_active"]
        elif pose == "seated":
            quality = "seated_support_unverified"
            sources = ["body:pose:seated"]
        elif pose == "lying":
            quality = "lying"
            sources = ["body:pose:lying"]
        elif pose == "standing":
            quality = "standing"
            sources = ["body:pose:standing"]
        else:
            quality = "transitioning"
            sources = ["body:pose:%s" % pose]
        posture = _modality("posture", status="available", quality=quality,
                            salience="low", region=region, source_refs=sources,
                            simulation=bool(cushion_active and not rest_evidence),
                            sustained_duration_seconds=None,
                            duration_reason_code=NO_POSTURE_DURATION,
                            pain_claim=None,
                            pain_reason_code="NO_PAIN_AUTHORITY")

    # -- tactile: a warm cup is only "held" after she really took it.
    drink = care.get("drink")
    if not drink:
        tactile = _modality("tactile", status="none", quality=None, salience="none",
                            region=region, source_refs=["local:care:drink"],
                            simulation=True, reason_code="NO_DRINK_OFFER")
    else:
        band = (drink.get("temperature") or {}).get("band")
        state_name = drink.get("state")
        if state_name == "taken" and band in ("warm", "tepid"):
            tactile = _modality("tactile", status="available", quality="held_warm_contact",
                                salience="medium", region=region,
                                source_refs=["local:care:drink:taken",
                                             "local:care:temperature:%s" % band],
                                simulation=True)
        elif state_name == "available" and band in ("warm", "tepid") \
                and drink.get("location_match") is True:
            tactile = _modality("tactile", status="available",
                                quality="reachable_warm_object", salience="low",
                                region=region,
                                source_refs=["local:care:drink:available",
                                             "local:care:temperature:%s" % band],
                                simulation=True,
                                note="reachable only; she has not taken the cup")
        elif state_name == "consumed":
            tactile = _modality("tactile", status="none", quality=None, salience="none",
                                region=region, source_refs=["local:care:drink:consumed"],
                                simulation=True, reason_code="DRINK_ALREADY_CONSUMED")
        elif band == "room_temp" and state_name in ("available", "taken"):
            tactile = _modality("tactile", status="available",
                                quality="reachable_room_temp_object", salience="low",
                                region=region,
                                source_refs=["local:care:drink:%s" % state_name,
                                             "local:care:temperature:room_temp"],
                                simulation=True)
        else:
            tactile = _modality("tactile", status="none", quality=None, salience="none",
                                region=region, source_refs=["local:care:drink"],
                                simulation=True, reason_code="NO_TACTILE_SIGNAL")

    ambient = dict(soundscape) if isinstance(soundscape, Mapping) else {
        "available": False, "reason_code": "AMBIENT_UNAVAILABLE", "events": [],
        "template_projection": True, "is_weather": False}
    ambient["template_projection"] = True
    ambient["is_weather"] = False
    ambient["not_evidence_of_wetness"] = True
    ambient["note"] = "ambient 是当天模板声景；雨意/声景都不是淋湿或气象证据"

    modalities = {"thermal": thermal, "moisture": moisture,
                  "posture": posture, "tactile": tactile}
    local_state_ok = state_reason is None
    world_data = world_result.get("data")
    world_block = (world_data.get("world")
                   if isinstance(world_data, Mapping)
                   and isinstance(world_data.get("world"), Mapping) else {})
    seasonal_ctx = _seasonal_context_readonly(world_result, world, now_iso)
    result: dict[str, Any] = {
        "schema": SOMATIC_SCHEMA,
        "read_only": True,
        "observed_at": _iso(now_iso),
        "revision": _int_or_none(state.get("revision")),
        "local_state": {"status": "available" if local_state_ok else "unavailable",
                        "reason_code": state_reason,
                        "source": SIMULATION_SOURCE},
        "body": body,
        "world": {"place_id": world.get("place_id"), "area_id": world.get("area_id"),
                  "status": world.get("status"), "reason_code": world.get("reason_code"),
                  "local_date": world.get("local_date"),
                  "local_time": world.get("local_time"),
                  "light": world.get("light"),
                  "world_revision": world_block.get("revision"),
                  "source": WORLD_READ_SOURCE},
        "ambient": ambient,
        "weather": {"value": None, "status": "unavailable",
                    "reason_code": NO_WEATHER_AUTHORITY, "is_weather_authority": False},
        "seasonal_context": seasonal_ctx,
        "modalities": modalities,
        "modality_count": len(MODALITIES),
        "available_modalities": [name for name in MODALITIES
                                 if modalities[name]["status"] == "available"],
        "unknown_modalities": [name for name in MODALITIES
                               if modalities[name]["status"] == "unknown"],
        "temporal_alignment": {
            "atomic_snapshot": False,
            "status": "partial" if local_state_ok else "partial",
            "reason_code": "INDEPENDENT_OWNER_READS",
            "note": "World 与 Body 是独立 owner 读；本地仿真条件也有自己的 revision，"
                    "不声称一次原子快照",
        },
        "layers": {
            "world_environment": {"in_scope": True, "source": WORLD_READ_SOURCE},
            "body_pose_load": {"in_scope": True, "source": BODY_SIGNAL_SOURCE},
            "bounded_projection": {"in_scope": True, "writes_body": False,
                                   "claims_subjective_experience": False,
                                   "maps_errors_to_pain": False},
            "cognition_choice": {"in_scope": False,
                                 "note": "本模块不替她解释或选择"},
        },
        "simulation_sources": [SIMULATION_SOURCE, SELF_DECLARED_SOURCE],
        "raw_body_values_exposed": False,
        "private_text_included": False,
        "local_only": True,
    }
    if root is not None:
        result["composable_body_hints"] = project_composable_somatic_hints_zero_write(
            root,
            has_subject_capability=bool(has_subject_capability),
            now_iso=_iso(now_iso),
            weather_summary=weather_summary,
            season=str(seasonal_ctx.get("season") or "") or None,
            window_state=str(window_state) if isinstance(window_state, str) else None,
            room_chill=state.get("room_chill"),
            sleep_debt=sleep_debt,
        )
    return result


# ---------------------------------------------------------------------------------------------
# the two read blocks for the explicit slices
# ---------------------------------------------------------------------------------------------


def garment_window_block(*, world_result: Mapping[str, Any], state: Mapping[str, Any],
                         state_reason: Optional[str], now_iso: Any) -> dict[str, Any]:
    world = world_context(world_result)
    position = state.get("local_position") or {}
    match = _local_position_match(state, world)
    garment = derive_garment(state, now_iso)
    return {
        "schema": GARMENT_WINDOW_SCHEMA,
        "read_only": True,
        "observed_at": _iso(now_iso),
        "revision": _int_or_none(state.get("revision")),
        "local_state": {"status": "available" if state_reason is None else "unavailable",
                        "reason_code": state_reason, "source": SIMULATION_SOURCE},
        "world": {"status": world.get("status"), "place_id": world.get("place_id"),
                  "area_id": world.get("area_id"), "travelling": world.get("travelling"),
                  "source": WORLD_READ_SOURCE},
        "window": {"state": (state.get("window") or {}).get("state"),
                   "updated_at": (state.get("window") or {}).get("updated_at"),
                   "source": SIMULATION_SOURCE, "simulation": True,
                   "states": list(WINDOW_STATES)},
        "local_position": {"zone": position.get("zone"),
                           "bound_place_id": position.get("bound_place_id"),
                           "bound_area_id": position.get("bound_area_id"),
                           "declared_at": position.get("declared_at"),
                           "at_declared_position": match,
                           "source": SIMULATION_SOURCE, "simulation": True},
        "garment": garment,
        "mutual_exclusion": {"wearing_and_hanging_impossible": True,
                             "states": list(GARMENT_STATES),
                             "dryness_states": list(DRYNESS_STATES)},
        "drying": {"supported": True, "only_declared_offline_drying": True,
                   "rate_seconds": DRYING_SECONDS,
                   "derived_from_elapsed": True, "writes_progress": False,
                   "source": SIMULATION_SOURCE},
        "weather": {"value": None, "status": "unavailable",
                    "reason_code": NO_WEATHER_AUTHORITY},
        "private_text_included": False,
        "local_only": True,
        "note": "窗与衣物都是本实例局部仿真；微潮只来自本人显式申报，"
                "不因 ambient 雨声自动生成淋湿。",
    }


def care_offering_block(*, world_result: Mapping[str, Any], body_view: Mapping[str, Any],
                        state: Mapping[str, Any], state_reason: Optional[str],
                        now_iso: Any) -> dict[str, Any]:
    world = world_context(world_result)
    body = body_context(body_view)
    care = derive_care(state, now_iso=now_iso, place_id=world.get("place_id"),
                       area_id=world.get("area_id"), pose=body.get("pose"))
    return {
        "schema": CARE_SCHEMA,
        "read_only": True,
        "observed_at": _iso(now_iso),
        "revision": _int_or_none(state.get("revision")),
        "local_state": {"status": "available" if state_reason is None else "unavailable",
                        "reason_code": state_reason, "source": SIMULATION_SOURCE},
        "world": {"status": world.get("status"), "place_id": world.get("place_id"),
                  "area_id": world.get("area_id"), "travelling": world.get("travelling"),
                  "source": WORLD_READ_SOURCE},
        "body": {"status": body.get("status"), "pose": body.get("pose"),
                 "source": BODY_SIGNAL_SOURCE},
        "drink": care["drink"],
        "cushion": care["cushion"],
        "slots": care["slots"],
        "seasonal_context": _seasonal_context_readonly(world_result, world, now_iso),
        "offer_source": SIMULATION_SOURCE,
        "temperature_source": SIMULATION_SOURCE,
        "support_source": SIMULATION_SOURCE,
        "changes_needs": False,
        "changes_relationship": False,
        "changes_activity": False,
        "auto_follows_location": False,
        "drink_is_existing_owner_consume": True,
        "private_text_included": False,
        "local_only": True,
        "note": "放下只表示 available；拿起与饮用分开；靠垫只有真正使用且仍在同一"
                "place/area 的坐姿里才 support active。",
    }


# ---------------------------------------------------------------------------------------------
# v0.3 GAP-08 Integer ConsumeReceipt + Real body_lived_needs Thirst Relief & Action Validation
# ---------------------------------------------------------------------------------------------

DRINK_NUTRIENT_RECIPES: dict[str, dict[str, Any]] = {
    "warm_water": {
        "amount_mg": 200_000,
        "energy_mJ": 0,
        "thirst_relief": 0.35,
        "hunger_relief": 0.0,
        "nutrient_profile_version": "v03.drink.1",
    },
    "hot_tea": {
        "amount_mg": 200_000,
        "energy_mJ": 8_000,
        "thirst_relief": 0.32,
        "hunger_relief": 0.02,
        "nutrient_profile_version": "v03.drink.1",
    },
}

ALL_SOMATIC_ACTIONS = frozenset({
    "set_window",
    "set_local_position",
    "wear_outerwear",
    "hang_outerwear",
    "offer",
    "take",
    "drink",
    "use",
    "stow",
    "withdraw",
    "declare_sanctioned_messy_day",
})


def _load_bln_module() -> Any:
    try:
        from components.world.scripts import body_lived_needs as bln

        return bln
    except ImportError:
        import body_lived_needs as bln  # type: ignore[no-redef]

        return bln


def _load_br_module() -> Optional[Any]:
    try:
        from components.world.scripts import body_runtime as br

        return br
    except Exception:
        try:
            import body_runtime as br  # type: ignore[no-redef]

            return br
        except Exception:
            return None


def _lived_needs_file_path(root: Path) -> Path:
    return root / "body" / "lived_needs.json"


def _lived_needs_acks_path(root: Path) -> Path:
    return root / "body" / "lived_needs_acks.json"


def _candidate_runtime_paths(root: Path) -> list[Path]:
    paths = _instance_paths.resolve_instance_paths(root)
    raw_candidates: list[Path] = [
        paths.body_runtime_json,
        paths.world_home / "data" / "body" / "runtime.json",
        paths.day_root / "one-day" / "world-home" / "data" / "body" / "runtime.json",
        paths.day_root / "data" / "body" / "runtime.json",
        paths.day_root / "world" / "data" / "body" / "runtime.json",
        root / "data" / "body" / "runtime.json",
        root / "world" / "data" / "body" / "runtime.json",
    ]
    for inst_name in ("instance.json", "phone/instance.json", "phone_instance.json"):
        inst_file = root / inst_name
        if inst_file.exists() and not inst_file.is_symlink():
            try:
                inst = json.loads(inst_file.read_text(encoding="utf-8"))
                wh = str(inst.get("world_home") or "").strip() if isinstance(inst, Mapping) else ""
                if wh:
                    wh_path = Path(wh).expanduser()
                    if not wh_path.is_absolute():
                        wh_path = paths.day_root / wh_path
                    raw_candidates.append(wh_path / "data" / "body" / "runtime.json")
            except Exception:
                pass
    deduped: list[Path] = []
    seen: set[str] = set()
    for cand in raw_candidates:
        key = str(cand)
        if key not in seen:
            seen.add(key)
            deduped.append(cand)
    return deduped


def _atomic_write_json_doc(path: Path, doc: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(doc, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    fd, tmp_name = tempfile.mkstemp(prefix="." + path.name + ".", dir=str(path.parent), text=True)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, path)
        tmp_name = ""
    finally:
        if tmp_name and os.path.exists(tmp_name):
            try:
                os.unlink(tmp_name)
            except OSError:
                pass


def read_lived_needs_snapshot(root: Path | str) -> dict[str, Any]:
    """100% zero-write read of current ``body_lived_needs`` state & qualitative bands."""
    rpath = Path(root)
    paths = _instance_paths.resolve_instance_paths(rpath)
    bln = _load_bln_module()

    for rt_path in _candidate_runtime_paths(rpath):
        if rt_path.is_file() and not rt_path.is_symlink():
            try:
                rt = json.loads(rt_path.read_text(encoding="utf-8"))
                if isinstance(rt, Mapping) and isinstance(rt.get("lived_needs"), Mapping):
                    validated = bln.validate_state(rt["lived_needs"])
                    return {
                        "status": "available",
                        "source_path": str(rt_path),
                        "levels": dict(validated["levels"]),
                        "bands": bln.bands({"lived_needs": validated}),
                    }
            except Exception:
                continue

    for ln_path in (_lived_needs_file_path(paths.day_root), _lived_needs_file_path(rpath)):
        if ln_path.is_file() and not ln_path.is_symlink():
            try:
                raw_ln = json.loads(ln_path.read_text(encoding="utf-8"))
                validated = bln.validate_state(raw_ln)
                return {
                    "status": "available",
                    "source_path": str(ln_path),
                    "levels": dict(validated["levels"]),
                    "bands": bln.bands({"lived_needs": validated}),
                }
            except Exception:
                return {"status": "corrupt", "source_path": str(ln_path), "levels": None, "bands": None}

    profile_dirs: list[Path] = [
        paths.body_dir,
        paths.world_home / "data" / "body",
        rpath / "data" / "body",
        paths.day_root / "body",
        rpath / "body",
        rpath / "world" / "data" / "body",
    ]
    seen_dirs: set[str] = set()
    for prof_dir in profile_dirs:
        key = str(prof_dir)
        if key in seen_dirs:
            continue
        seen_dirs.add(key)
        prof = bln.load_profile(prof_dir) if prof_dir.exists() else None
        if prof is not None:
            init_st = bln.initial_state(prof)
            return {
                "status": "profile_ready",
                "source_path": str(bln.profile_path(prof_dir)),
                "levels": dict(init_st["levels"]),
                "bands": bln.bands({"lived_needs": init_st}),
            }

    return {"status": "unconfigured", "source_path": None, "levels": None, "bands": None}


def _resolve_runtime_authority(rpath: Path, paths: Any) -> tuple[Optional[Path], Optional[Path]]:
    """Return ``(body_dir, runtime_path)`` when a real World/Body runtime authority exists."""
    if paths.body_runtime_json.is_file() and not paths.body_runtime_json.is_symlink():
        return paths.body_runtime_json.parent, paths.body_runtime_json
    for marker_name in ("profile.json", "lived_needs_profile.json"):
        marker_file = paths.body_dir / marker_name
        if marker_file.is_file() and not marker_file.is_symlink():
            return paths.body_dir, paths.body_dir / "runtime.json"
    for cand in _candidate_runtime_paths(rpath):
        if cand.is_file() and not cand.is_symlink():
            return cand.parent, cand
        for marker_name in ("profile.json", "lived_needs_profile.json"):
            cand_marker = cand.parent / marker_name
            if cand_marker.is_file() and not cand_marker.is_symlink():
                return cand.parent, cand
    if bool(getattr(paths, "is_managed_instance", False)):
        if paths.body_dir.is_dir() and not paths.body_dir.is_symlink():
            return paths.body_dir, paths.body_dir / "runtime.json"
        if (
            paths.world_home != paths.day_root
            and paths.world_home.is_dir()
            and not paths.world_home.is_symlink()
        ):
            return paths.body_dir, paths.body_dir / "runtime.json"
    return None, None


def apply_lived_needs_relief(
    root: Path | str,
    *,
    hunger_relief: float = 0.0,
    thirst_relief: float = 0.0,
    toilet_relief: float = 0.0,
    receipt_id: str,
    now_iso: str,
    auto_initialize: bool = True,
) -> dict[str, Any]:
    """Idempotently apply real hunger/thirst relief to ``body_lived_needs`` by ``receipt_id`` (GAP-08).

    When the canonical World/Body runtime authority (``runtime.json``,
    ``<body_dir>/profile.json``, ``<body_dir>/lived_needs_profile.json``, or a
    managed instance ``world_home``) exists, this mutates ``runtime.json``
    exclusively under the ``BodyStore`` lock, appends a ``CAUSE_LIVED_NEEDS``
    transition to ``transitions.jsonl``, and NEVER creates the legacy shadow
    ``body/lived_needs.json``. The shadow file is retained ONLY as a fallback
    for standalone unit-test roots lacking ``world_home/data/body``.
    """
    rpath = Path(root)
    paths = _instance_paths.resolve_instance_paths(rpath)
    day_root = paths.day_root
    bln = _load_bln_module()
    eff_now = _iso(now_iso) or now_iso

    acks_path = _lived_needs_acks_path(day_root)
    with _tx.state_file_lock(acks_path):
        acks_doc: dict[str, Any] = {"revision": 0, "acks": {}}
        if acks_path.is_file() and not acks_path.is_symlink():
            try:
                loaded_acks = json.loads(acks_path.read_text(encoding="utf-8"))
                if isinstance(loaded_acks, Mapping) and isinstance(loaded_acks.get("acks"), Mapping):
                    acks_doc = {
                        "revision": int(loaded_acks.get("revision") or 0),
                        "acks": dict(loaded_acks["acks"]),
                    }
            except Exception:
                pass

        if receipt_id in acks_doc["acks"]:
            prev_ack = dict(acks_doc["acks"][receipt_id])
            prev_ack["replayed"] = True
            return prev_ack

        relief_inputs: list[dict[str, Any]] = []
        if hunger_relief > 0.0:
            relief_inputs.append({"class": "LIVED_NEED_RELIEF", "need": "hunger", "amount": float(hunger_relief), "source_ref": receipt_id})
        if thirst_relief > 0.0:
            relief_inputs.append({"class": "LIVED_NEED_RELIEF", "need": "thirst", "amount": float(thirst_relief), "source_ref": receipt_id})
        if toilet_relief > 0.0:
            relief_inputs.append({"class": "LIVED_NEED_RELIEF", "need": "toilet", "amount": float(toilet_relief), "source_ref": receipt_id})

        authority_body_dir, authority_runtime_path = _resolve_runtime_authority(rpath, paths)

        if authority_body_dir is not None and authority_runtime_path is not None:
            br = _load_br_module()
            transition_id: Optional[str] = None
            body_version: Optional[int] = None

            if br is not None:
                store = br.BodyStore(authority_body_dir)
                with br._locked(store.runtime_path):
                    if store.runtime_path.is_file() and not store.runtime_path.is_symlink():
                        loaded_rt, _migrated = store.load_runtime_with_migration()
                        if loaded_rt is None:
                            loaded_rt = br.initial_runtime(at=eff_now)
                    else:
                        loaded_rt = br.initial_runtime(at=eff_now)

                    if loaded_rt.get("lived_needs") is None:
                        prof = bln.load_profile(authority_body_dir)
                        if prof is not None:
                            init_ln = bln.initial_state(prof)
                        elif auto_initialize:
                            default_prof = bln.build_profile(hunger=0.62, thirst=0.75, toilet=0.18)
                            init_ln = bln.initial_state(default_prof)
                        else:
                            return {
                                "applied": False,
                                "receipt_id": receipt_id,
                                "reason_code": "LIVED_NEEDS_NOT_ENABLED",
                                "authority": "body_runtime",
                            }
                        before_rt = br.upgrade_to_v2(loaded_rt, init_ln)
                    else:
                        before_rt = br.validate_runtime(loaded_rt)

                    ln_state = bln.validate_state(before_rt["lived_needs"])
                    before_levels = dict(ln_state["levels"])
                    before_bands = bln.bands({"lived_needs": ln_state})
                    updated_ln, deltas = bln.apply_advance(ln_state, hours=0.0, relief=relief_inputs)
                    after_levels = dict(updated_ln["levels"])
                    after_bands = bln.bands({"lived_needs": updated_ln})

                    after_rt = dict(before_rt)
                    after_rt["lived_needs"] = updated_ln
                    after_rt["version"] = int(before_rt["version"]) + 1
                    after_rt = br.validate_runtime(after_rt)
                    br._atomic_write(store.runtime_path, after_rt)
                    body_version = int(after_rt["version"])

                transition = br.build_transition(
                    before_rt,
                    after_rt,
                    at=eff_now,
                    cause_class=br.CAUSE_LIVED_NEEDS,
                    input_summary={
                        "receipt_id": receipt_id,
                        "relief": relief_inputs,
                        "deltas": {k: round(v, 4) for k, v in deltas.items()},
                    },
                )
                store.append_transition(transition)
                transition_id = str(transition["transition_id"])
            else:
                with _tx.state_file_lock(authority_runtime_path):
                    parsed_rt: dict[str, Any] = {}
                    if authority_runtime_path.is_file() and not authority_runtime_path.is_symlink():
                        parsed_rt = dict(json.loads(authority_runtime_path.read_text(encoding="utf-8")))
                    if isinstance(parsed_rt.get("lived_needs"), Mapping):
                        ln_state = bln.validate_state(parsed_rt["lived_needs"])
                    else:
                        prof = bln.load_profile(authority_body_dir)
                        if prof is not None:
                            ln_state = bln.initial_state(prof)
                        elif auto_initialize:
                            default_prof = bln.build_profile(hunger=0.62, thirst=0.75, toilet=0.18)
                            ln_state = bln.initial_state(default_prof)
                        else:
                            return {
                                "applied": False,
                                "receipt_id": receipt_id,
                                "reason_code": "LIVED_NEEDS_NOT_ENABLED",
                                "authority": "body_runtime",
                            }
                    before_levels = dict(ln_state["levels"])
                    before_bands = bln.bands({"lived_needs": ln_state})
                    updated_ln, deltas = bln.apply_advance(ln_state, hours=0.0, relief=relief_inputs)
                    after_levels = dict(updated_ln["levels"])
                    after_bands = bln.bands({"lived_needs": updated_ln})
                    parsed_rt["schema_version"] = "body.runtime.v2"
                    parsed_rt["lived_needs"] = updated_ln
                    parsed_rt["version"] = int(parsed_rt.get("version") or 0) + 1
                    _atomic_write_json_doc(authority_runtime_path, parsed_rt)
                    body_version = int(parsed_rt["version"])

            body_rev = int(acks_doc["revision"]) + 1
            ack_record: dict[str, Any] = {
                "applied": True,
                "replayed": False,
                "receipt_id": receipt_id,
                "authority": "body_runtime",
                "runtime_path": str(authority_runtime_path),
                "body_revision": body_rev,
                "body_version": body_version,
                "transition_id": transition_id,
                "occurred_at": eff_now,
                "before_levels": {k: round(v, 4) for k, v in before_levels.items()},
                "after_levels": {k: round(v, 4) for k, v in after_levels.items()},
                "before_bands": before_bands,
                "after_bands": after_bands,
                "deltas": {k: round(v, 4) for k, v in deltas.items()},
            }
            acks_doc["revision"] = body_rev
            acks_doc["acks"][receipt_id] = ack_record
            _atomic_write_json_doc(acks_path, acks_doc)
            return ack_record

        # Legacy fallback ONLY for standalone unit tests lacking world_home/data/body
        ln_state: Optional[dict[str, Any]] = None
        ln_path = _lived_needs_file_path(day_root)
        if ln_path.is_file() and not ln_path.is_symlink():
            try:
                ln_state = bln.validate_state(json.loads(ln_path.read_text(encoding="utf-8")))
            except Exception:
                ln_state = None

        if ln_state is None:
            for prof_dir in (paths.body_dir, rpath / "data" / "body", day_root / "body", rpath / "body"):
                prof = bln.load_profile(prof_dir) if prof_dir.exists() else None
                if prof is not None:
                    ln_state = bln.initial_state(prof)
                    break

        if ln_state is None:
            if not auto_initialize:
                return {
                    "applied": False,
                    "receipt_id": receipt_id,
                    "reason_code": "LIVED_NEEDS_NOT_ENABLED",
                    "authority": "legacy_lived_needs_file",
                }
            default_prof = bln.build_profile(hunger=0.62, thirst=0.75, toilet=0.18)
            ln_state = bln.initial_state(default_prof)

        before_levels = dict(ln_state["levels"])
        before_bands = bln.bands({"lived_needs": ln_state})
        updated_ln, deltas = bln.apply_advance(ln_state, hours=0.0, relief=relief_inputs)
        after_levels = dict(updated_ln["levels"])
        after_bands = bln.bands({"lived_needs": updated_ln})

        _atomic_write_json_doc(ln_path, updated_ln)

        body_rev = int(acks_doc["revision"]) + 1
        ack_record = {
            "applied": True,
            "replayed": False,
            "receipt_id": receipt_id,
            "authority": "legacy_lived_needs_file",
            "body_revision": body_rev,
            "occurred_at": eff_now,
            "before_levels": {k: round(v, 4) for k, v in before_levels.items()},
            "after_levels": {k: round(v, 4) for k, v in after_levels.items()},
            "before_bands": before_bands,
            "after_bands": after_bands,
            "deltas": {k: round(v, 4) for k, v in deltas.items()},
        }
        acks_doc["revision"] = body_rev
        acks_doc["acks"][receipt_id] = ack_record
        _atomic_write_json_doc(acks_path, acks_doc)
        return ack_record


def apply_thermal_drink_or_food_pulse(
    day_root: Path | str,
    *,
    warmth_effect: str,
    item_title: str = "",
    freshness: str = "fresh",
    operation_key: Optional[str] = None,
    receipt_id: Optional[str] = None,
    now_iso: Optional[str] = None,
    auto_initialize: bool = True,
) -> dict[str, Any]:
    """Record bounded thermal sensation / relief from a fresh warming or cooling consumable.

    Pure deterministic (``llm_calls == 0``), zero effect and zero disk writes when
    ``freshness == "spoiled"`` or ``warmth_effect not in ("warming", "cooling")``.
    When a canonical ``body_runtime`` authority exists, applies a legal ``ENVIRONMENT``
    temperature_tendency pulse clamped to ``[0.0, 1.0]`` under ``BodyStore`` lock.
    """
    rpath = Path(day_root)
    try:
        if rpath.is_symlink():
            return {
                "ok": False,
                "applied": False,
                "changed": False,
                "replayed": False,
                "warmth_delta": 0.0,
                "comfort_delta": 0.0,
                "reason_code": "SOMATIC_STATE_SYMLINK",
                "zero_write": True,
                "llm_calls": 0,
            }
    except OSError:
        return {
            "ok": False,
            "applied": False,
            "changed": False,
            "replayed": False,
            "warmth_delta": 0.0,
            "comfort_delta": 0.0,
            "reason_code": "SOMATIC_STATE_UNREADABLE",
            "zero_write": True,
            "llm_calls": 0,
        }

    paths = _instance_paths.resolve_instance_paths(rpath)
    resolved_day_root = paths.day_root
    if resolved_day_root.is_symlink():
        return {
            "ok": False,
            "applied": False,
            "changed": False,
            "replayed": False,
            "warmth_delta": 0.0,
            "comfort_delta": 0.0,
            "reason_code": "SOMATIC_STATE_SYMLINK",
            "zero_write": True,
            "llm_calls": 0,
        }

    norm_freshness = str(freshness or "fresh").strip().lower()
    norm_effect = str(warmth_effect or "").strip().lower()
    import unicodedata as _ud_tp

    clean_chars = [
        ch for ch in str(item_title or "")
        if _ud_tp.category(ch) != "So" and not _ud_tp.category(ch).startswith("C")
    ]
    clean_title = " ".join("".join(clean_chars).split()).strip()[:MAX_LABEL]

    if norm_freshness == "spoiled":
        return {
            "ok": False,
            "applied": False,
            "changed": False,
            "replayed": False,
            "freshness": norm_freshness,
            "warmth_effect": norm_effect,
            "item_title": clean_title,
            "warmth_delta": 0.0,
            "comfort_delta": 0.0,
            "reason_code": "ITEM_SPOILED",
            "zero_write": True,
            "llm_calls": 0,
        }

    if norm_effect not in THERMAL_PULSE_EFFECTS:
        return {
            "ok": True,
            "applied": False,
            "changed": False,
            "replayed": False,
            "freshness": norm_freshness,
            "warmth_effect": norm_effect,
            "item_title": clean_title,
            "warmth_delta": 0.0,
            "comfort_delta": 0.0,
            "reason_code": "NO_THERMAL_EFFECT",
            "zero_write": True,
            "llm_calls": 0,
        }

    if clean_title and _contains_non_veg_somatic(clean_title):
        return {
            "ok": False,
            "applied": False,
            "changed": False,
            "replayed": False,
            "freshness": norm_freshness,
            "warmth_effect": norm_effect,
            "item_title": "",
            "warmth_delta": 0.0,
            "comfort_delta": 0.0,
            "reason_code": "NON_VEGETARIAN_FORBIDDEN",
            "zero_write": True,
            "llm_calls": 0,
        }

    eff_now = _iso(now_iso) or datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
    clean_op_key = _optional_text(operation_key if operation_key is not None else receipt_id, 160)
    tendency = 0.65 if norm_effect == "warming" else -0.65
    quality = "warm" if norm_effect == "warming" else "cool"

    import math as _math_tp

    def _step_warmth(before_w: float, before_c: float) -> tuple[float, float]:
        bw = max(0.0, min(1.0, float(before_w)))
        bc = max(0.0, min(1.0, float(before_c)))
        target_w = max(0.0, min(1.0, 0.50 + 0.40 * tendency))
        factor = 1.0 - _math_tp.exp(-0.90 * 0.25)
        approached = bw + (target_w - bw) * factor
        if norm_effect == "warming":
            aw = min(1.0, max(bw + 0.03, approached))
            c_step = 0.03 if bw < 0.45 else 0.02
        else:
            aw = max(0.0, min(bw - 0.03, approached))
            c_step = 0.03 if bw > 0.55 else 0.02
        aw = max(0.0, min(1.0, aw))
        ac = max(0.0, min(1.0, bc + c_step))
        return aw, ac

    target_state_path = state_path(resolved_day_root)
    if target_state_path.parent.is_symlink() or target_state_path.is_symlink():
        return {
            "ok": False,
            "applied": False,
            "changed": False,
            "replayed": False,
            "warmth_delta": 0.0,
            "comfort_delta": 0.0,
            "reason_code": "SOMATIC_STATE_SYMLINK",
            "zero_write": True,
            "llm_calls": 0,
        }

    with _tx.state_file_lock(target_state_path):
        current, state_reason = read_state(resolved_day_root)
        if state_reason is not None:
            return {
                "ok": False,
                "applied": False,
                "changed": False,
                "replayed": False,
                "warmth_delta": 0.0,
                "comfort_delta": 0.0,
                "reason_code": state_reason,
                "zero_write": True,
                "llm_calls": 0,
            }

        existing_tp = current.get("thermal_pulse") if isinstance(current.get("thermal_pulse"), Mapping) else None
        existing_ops = list((existing_tp or {}).get("operation_keys") or [])
        if clean_op_key is not None and clean_op_key in existing_ops:
            cur_lvl = float((existing_tp or {}).get("warmth_level", 0.5))
            return {
                "ok": True,
                "applied": True,
                "changed": False,
                "replayed": True,
                "warmth_effect": norm_effect,
                "quality": quality,
                "item_title": clean_title,
                "freshness": norm_freshness,
                "temperature_tendency": tendency,
                "before_warmth": round(cur_lvl, 4),
                "after_warmth": round(cur_lvl, 4),
                "warmth_level": round(cur_lvl, 4),
                "warmth_delta": 0.0,
                "comfort_delta": 0.0,
                "reason_code": "ALREADY_APPLIED",
                "revision": current.get("revision"),
                "occurred_at": (existing_tp or {}).get("applied_at") or eff_now,
                "llm_calls": 0,
            }

        authority_body_dir, authority_runtime_path = _resolve_runtime_authority(rpath, paths)
        br = _load_br_module() if (authority_body_dir is not None and authority_runtime_path is not None) else None
        used_body_runtime = False
        transition_id: Optional[str] = None
        body_version: Optional[int] = None

        if (
            br is not None
            and authority_body_dir is not None
            and authority_runtime_path is not None
            and (authority_runtime_path.is_file() or auto_initialize)
        ):
            legal_env_inputs = br.normalize_inputs(
                [{"class": br.INPUT_CLASS_ENVIRONMENT, "temperature_tendency": tendency}]
            )
            store = br.BodyStore(authority_body_dir)
            with br._locked(store.runtime_path):
                if store.runtime_path.is_file() and not store.runtime_path.is_symlink():
                    loaded_rt, _mig = store.load_runtime_with_migration()
                    before_rt = br.validate_runtime(loaded_rt) if loaded_rt is not None else br.initial_runtime(at=eff_now)
                else:
                    before_rt = br.initial_runtime(at=eff_now)

                before_warmth = float(before_rt["somatic"]["warmth"])
                before_comfort = float(before_rt["somatic"]["comfort"])
                after_warmth, after_comfort = _step_warmth(before_warmth, before_comfort)

                after_rt = dict(before_rt)
                next_somatic = dict(before_rt["somatic"])
                next_somatic["warmth"] = after_warmth
                next_somatic["comfort"] = after_comfort
                after_rt["somatic"] = next_somatic
                after_rt["version"] = int(before_rt["version"]) + 1
                after_rt = br.validate_runtime(after_rt)
                br._atomic_write(store.runtime_path, after_rt)
                body_version = int(after_rt["version"])
                used_body_runtime = True

            transition = br.build_transition(
                before_rt,
                after_rt,
                at=eff_now,
                cause_class=br.CAUSE_ENVIRONMENT,
                input_summary={
                    "environment": legal_env_inputs,
                    "warmth_effect": norm_effect,
                    "item_title": clean_title,
                    "operation_key": clean_op_key,
                },
            )
            store.append_transition(transition)
            transition_id = str(transition["transition_id"])
        else:
            prev_active_w = 0.50
            if isinstance(existing_tp, Mapping):
                tp_el = _elapsed_seconds(existing_tp.get("applied_at"), eff_now)
                tp_tot = _int_or_none(existing_tp.get("cooling_seconds")) or COOLING_SECONDS
                if tp_el is not None and 0.0 <= tp_el < float(tp_tot):
                    prev_active_w = float(existing_tp.get("warmth_level", 0.50))
            before_warmth = prev_active_w
            before_comfort = 0.70
            after_warmth, after_comfort = _step_warmth(before_warmth, before_comfort)

        warmth_delta = round(after_warmth - before_warmth, 4)
        comfort_delta = round(after_comfort - before_comfort, 4)
        next_ops = list(existing_ops)
        if clean_op_key is not None:
            next_ops.append(clean_op_key)
            next_ops = next_ops[-MAX_THERMAL_PULSE_KEYS:]

        next_state = _validate_state(dict(current))
        next_state["thermal_pulse"] = {
            "warmth_effect": norm_effect,
            "quality": quality,
            "item_title": clean_title or None,
            "warmth_level": round(after_warmth, 4),
            "warmth_delta": warmth_delta,
            "temperature_tendency": tendency,
            "applied_at": eff_now,
            "cooling_seconds": COOLING_SECONDS,
            "operation_keys": next_ops,
        }
        bumped = _bump(next_state, eff_now)
        written = write_state(resolved_day_root, bumped)

        out: dict[str, Any] = {
            "ok": True,
            "applied": True,
            "changed": True,
            "replayed": False,
            "warmth_effect": norm_effect,
            "quality": quality,
            "item_title": clean_title,
            "freshness": norm_freshness,
            "temperature_tendency": tendency,
            "before_warmth": round(before_warmth, 4),
            "after_warmth": round(after_warmth, 4),
            "warmth_level": round(after_warmth, 4),
            "warmth_delta": warmth_delta,
            "comfort_delta": comfort_delta,
            "authority": "body_runtime" if used_body_runtime else SIMULATION_SOURCE,
            "revision": written.get("revision"),
            "occurred_at": eff_now,
            "llm_calls": 0,
        }
        if transition_id is not None:
            out["transition_id"] = transition_id
            out["body_version"] = body_version
        return out


def _load_rlf_module() -> Optional[Any]:
    try:
        from components.life.scripts import v02_representation_lease_forget as _rlf
        return _rlf
    except Exception:
        try:
            import v02_representation_lease_forget as _rlf  # type: ignore[no-redef]
            return _rlf
        except Exception:
            return None


def _is_regular_non_symlink(rpath: Path, target: Path) -> bool:
    """Zero-write symlink check for target and intermediate dirs up to rpath."""
    try:
        cur = target
        while True:
            if cur.is_symlink():
                return False
            if cur == rpath or cur.parent == cur:
                break
            cur = cur.parent
        return target.is_file()
    except OSError:
        return False


def is_cup_occupied_by_stationery(
    root: Path | str,
    container_id: str = "ceramic_mug",
    *,
    include_matter_space: bool = True,
) -> bool:
    """Zero-write cross-store check: True if ``container_id`` holds stationery/non-drink items.

    Checks three sources with 0 disk writes and Unified Forget Barrier enforcement:
    1. ``life/attention_stance_containment.json`` & ``phone/stance_containment.json``
    2. ``personal_objects_taxonomy.check_vessel_ready_for_drink_zero_write``
    3. ``world/v08_matter_space.json`` active non-drink child objects of the same vessel ID
    """
    cid = str(container_id or "").strip()
    if not cid:
        return False
    rpath = Path(root)
    _rlf = _load_rlf_module()
    barrier: Optional[Mapping[str, Any]] = None
    if _rlf is not None:
        try:
            barrier = _rlf.load_unified_forget_barrier_readonly(rpath)
        except Exception:
            barrier = {"fail_closed": True}
    if isinstance(barrier, Mapping):
        if bool(barrier.get("fail_closed")):
            return False
        if _rlf is not None and _rlf.is_entity_forget_blocked(cid, barrier):
            return False

    def _blocked(entity: Any, extra_id: str = "") -> bool:
        if _rlf is None or not isinstance(barrier, Mapping):
            return False
        if _rlf.is_entity_forget_blocked(entity, barrier):
            return True
        if extra_id and _rlf.is_entity_forget_blocked(extra_id, barrier):
            return True
        return False

    stationery_classes = {"writing_tool", "stationery", "pen", "clip"}
    # Source 1: stance containment JSON files (zero-write)
    for candidate in (
        rpath / "life" / "attention_stance_containment.json",
        rpath / "phone" / "stance_containment.json",
    ):
        if not _is_regular_non_symlink(rpath, candidate):
            continue
        try:
            doc = json.loads(candidate.read_text(encoding="utf-8"))
        except Exception:
            continue
        cdom = doc.get("containment_domain")
        if not isinstance(cdom, Mapping):
            continue
        items = cdom.get("items")
        if isinstance(items, Mapping):
            item_iter = items.values()
        elif isinstance(items, list):
            item_iter = items
        else:
            continue
        for it in item_iter:
            if not isinstance(it, Mapping):
                continue
            parent_cid = str(it.get("parent_container_id") or it.get("container_id") or "")
            if it.get("placement_kind") == "container" and parent_cid == cid:
                iid_raw = str(it.get("item_id") or "").strip()
                if _blocked(it, iid_raw):
                    continue
                iclass = str(it.get("item_class") or "").lower()
                iid = iid_raw.lower()
                if iclass in stationery_classes or "pen" in iid or "pencil" in iid or "brush" in iid:
                    return True

    # Source 2: personal_objects_taxonomy (already zero-write + Forget Barrier)
    try:
        from components.world.scripts import personal_objects_taxonomy as _pot
    except ImportError:
        try:
            import personal_objects_taxonomy as _pot  # type: ignore[no-redef]
        except ImportError:
            _pot = None  # type: ignore[assignment]
    if _pot is not None:
        ready, reason, _ = _pot.check_vessel_ready_for_drink_zero_write(rpath, cid)
        if not ready and reason == "VESSEL_OCCUPIED_BY_STORED_ITEMS":
            return True

    # Source 3: world/v08_matter_space.json non-drink active child objects (zero-write)
    if include_matter_space:
        matter_path = rpath / "world" / "v08_matter_space.json"
        if _is_regular_non_symlink(rpath, matter_path):
            try:
                mstate = json.loads(matter_path.read_text(encoding="utf-8"))
            except Exception:
                mstate = None
            mobjs = mstate.get("matter_objects") if isinstance(mstate, Mapping) else None
            if isinstance(mobjs, Mapping):
                for moid, mobj in mobjs.items():
                    if not isinstance(mobj, Mapping):
                        continue
                    if bool(mobj.get("discarded")) or bool(mobj.get("consumed")):
                        continue
                    if str(mobj.get("parent_id") or "").strip() != cid:
                        continue
                    if _blocked(mobj, str(moid)):
                        continue
                    mk = str(mobj.get("item_kind") or "").strip().lower()
                    if mk not in ("drink", "beverage", "liquid"):
                        return True
    return False


def drink_care(
    root: Path | str,
    *,
    actor_side: str = "her",
    place_id: str = "home",
    area_id: str = "bedroom",
    container_id: Optional[str] = None,
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> tuple[int, dict[str, Any]]:
    """Consume the taken drink and genuinely relieve ``body_lived_needs.thirst``.

    The whole read-check-mutate-write cycle (state read, idempotency check, slot
    consumption, lived-needs relief, receipt ack) runs inside ``state_file_lock``.
    Replay or a concurrent ``offer`` / ``set_window`` therefore never double-deducts
    thirst nor writes a duplicate consume receipt. The lock is reentrant, so the
    nested call from ``mutate_somatic_comfort_view`` is safe.
    """
    rpath = Path(root)
    with _tx.state_file_lock(state_path(rpath)):
        return _drink_care_locked(
            rpath,
            actor_side=actor_side,
            place_id=place_id,
            area_id=area_id,
            container_id=container_id,
            operation_key=operation_key,
            now_iso=now_iso,
        )


def _drink_care_locked(
    root: Path | str,
    *,
    actor_side: str = "her",
    place_id: str = "home",
    area_id: str = "bedroom",
    container_id: Optional[str] = None,
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> tuple[int, dict[str, Any]]:
    """Inner write body; callers must already hold ``state_file_lock``."""
    rpath = Path(root)
    eff_now = _iso(now_iso) or datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")

    if actor_side not in ("her", "subject"):
        return 403, {"ok": False, "reason_code": "CAPABILITY_REQUIRED", "consumed": False}

    target_cup = str(container_id or "").strip()
    if target_cup and is_cup_occupied_by_stationery(rpath, target_cup):
        return 409, {
            "ok": False,
            "reason_code": "CUP_OCCUPIED_BY_STATIONERY",
            "container_id": target_cup,
            "remedy_hint_cn": "粗陶马克杯里还插着笔，先把笔拿出来，或者换备用空杯倒水吧",
            "changes_relationship": False,
            "consumed": False,
        }

    current, state_reason = read_state(rpath)
    if state_reason is not None:
        return 503, {"ok": False, "reason_code": state_reason, "consumed": False}

    row = _care_row(current, "drink")
    if row is None:
        return 409, {"ok": False, "reason_code": "NO_DRINK_OFFER", "consumed": False}

    bound_id = str(row.get("bound_item_instance_id") or "")
    if bound_id == "ceramic_mug" or target_cup == "ceramic_mug":
        if is_cup_occupied_by_stationery(rpath, "ceramic_mug"):
            return 409, {
                "ok": False,
                "reason_code": "CUP_OCCUPIED_BY_STATIONERY",
                "container_id": "ceramic_mug",
                "remedy_hint_cn": "粗陶马克杯里还插着笔，先把笔拿出来，或者换备用空杯倒水吧",
                "changes_relationship": False,
                "consumed": False,
            }

    if row.get("state") == "consumed":
        existing_rcpt = str(row.get("receipt_ref") or f"rcpt-somatic-{row.get('offer_id')}")
        ln_snap = read_lived_needs_snapshot(rpath)
        return 200, {
            "ok": True,
            "status": "already_applied",
            "action": "drink",
            "slot": "drink",
            "changed": False,
            "replayed": True,
            "consumed": True,
            "receipt_ref": existing_rcpt,
            "lived_needs": ln_snap,
        }

    if row.get("state") != "taken":
        return 409, {
            "ok": False,
            "reason_code": "DRINK_REQUIRES_TAKE_FIRST",
            "state": row.get("state"),
            "consumed": False,
        }

    if _location_match(row, place_id, area_id) is False:
        return 409, {"ok": False, "reason_code": "LOCATION_CHANGED", "consumed": False}

    kind = str(row.get("kind") or "warm_water")
    recipe = DRINK_NUTRIENT_RECIPES.get(kind, DRINK_NUTRIENT_RECIPES["warm_water"])
    op_key = _optional_text(operation_key, 160) or f"somatic-drink:{row.get('offer_id')}"
    import hashlib as _hl

    receipt_id = "rcpt_drink_" + _hl.sha256(
        f"{row.get('offer_id')}|{op_key}|{kind}".encode("utf-8")
    ).hexdigest()[:16]

    ver_before = int(current.get("revision") or 0)
    next_state, changed = mark_drink_result(
        current,
        outcome="consumed",
        receipt_ref=receipt_id,
        operation_key=op_key,
        now_iso=eff_now,
    )
    written = write_state(rpath, next_state) if changed else current
    ver_after = int(written.get("revision") or ver_before)

    consume_receipt = {
        "receipt_id": receipt_id,
        "operation_key": op_key,
        "item_id": bound_id or f"care_drink:{kind}",
        "item_version_before": ver_before,
        "amount_mg": int(recipe["amount_mg"]),
        "energy_mJ": int(recipe["energy_mJ"]),
        "nutrient_profile_version": str(recipe["nutrient_profile_version"]),
        "occurred_at": eff_now,
        "world_version_after": ver_after,
    }
    ingest_ack = apply_lived_needs_relief(
        rpath,
        hunger_relief=float(recipe["hunger_relief"]),
        thirst_relief=float(recipe["thirst_relief"]),
        receipt_id=receipt_id,
        now_iso=eff_now,
        auto_initialize=True,
    )

    return 200, {
        "ok": True,
        "status": "applied",
        "action": "drink",
        "slot": "drink",
        "changed": bool(changed),
        "replayed": False,
        "consumed": True,
        "revision": ver_after,
        "consume_receipt": consume_receipt,
        "body_ingest_ack": ingest_ack,
        "lived_needs": read_lived_needs_snapshot(rpath),
    }


def mutate_somatic_comfort_view(
    root: Path | str,
    payload: Mapping[str, Any],
    *,
    actor_side: str = "her",
    place_id: str = "home",
    area_id: str = "bedroom",
    pose: str = "seated",
    now_iso: Optional[str] = None,
) -> tuple[int, dict[str, Any]]:
    """Unified validated action handler for somatic comfort (window/garment + care/drink with real thirst relief).

    Runs the whole read-check-mutate-write cycle inside ``state_file_lock`` so
    concurrent ``offer`` / ``set_window`` / ``drink`` writers serialize on one fresh
    snapshot. The ``drink`` branch re-enters ``drink_care`` on the same reentrant lock.
    """
    if not isinstance(payload, Mapping):
        return 400, {"ok": False, "reason_code": "INVALID_JSON_OBJECT"}
    rpath = Path(root)
    with _tx.state_file_lock(state_path(rpath)):
        return _mutate_somatic_comfort_view_locked(
            rpath,
            payload,
            actor_side=actor_side,
            place_id=place_id,
            area_id=area_id,
            pose=pose,
            now_iso=now_iso,
        )


def _mutate_somatic_comfort_view_locked(
    root: Path | str,
    payload: Mapping[str, Any],
    *,
    actor_side: str = "her",
    place_id: str = "home",
    area_id: str = "bedroom",
    pose: str = "seated",
    now_iso: Optional[str] = None,
) -> tuple[int, dict[str, Any]]:
    """Inner write body; callers must already hold ``state_file_lock``."""
    if not isinstance(payload, Mapping):
        return 400, {"ok": False, "reason_code": "INVALID_JSON_OBJECT"}
    for k in payload:
        if not isinstance(k, str) or not k.strip():
            return 400, {"ok": False, "reason_code": "EMPTY_FIELD_NAME"}

    raw_action = payload.get("action")
    if not isinstance(raw_action, str) or not raw_action.strip():
        return 400, {"ok": False, "reason_code": "ACTION_REQUIRED"}
    action = raw_action.strip().lower()
    if action not in ALL_SOMATIC_ACTIONS:
        return 400, {"ok": False, "reason_code": "CARE_ACTION_UNSUPPORTED", "action": action}

    allowed_by_action: dict[str, frozenset[str]] = {
        "set_window": frozenset({"action", "state"}),
        "set_local_position": frozenset({"action", "zone"}),
        "wear_outerwear": frozenset({"action", "garment_id", "label", "dryness"}),
        "hang_outerwear": frozenset({"action", "garment_id", "hang_position", "dryness"}),
        "offer": frozenset({
            "action", "slot", "kind", "actor_side", "position",
            "bound_item", "container_id", "use_spare_cup", "spare_cup_id",
        }),
        "take": frozenset({"action", "slot"}),
        "drink": frozenset({"action", "slot", "container_id", "operation_key"}),
        "use": frozenset({"action", "slot"}),
        "stow": frozenset({"action", "slot"}),
        "withdraw": frozenset({"action", "slot"}),
        "declare_sanctioned_messy_day": frozenset({"action", "local_date", "note_cn", "operation_key"}),
    }
    extra = sorted(set(payload.keys()) - allowed_by_action[action])
    if extra:
        return 400, {"ok": False, "reason_code": f"UNKNOWN_FIELD:{','.join(extra)}"}

    rpath = Path(root)
    eff_now = _iso(now_iso) or datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")

    if action == "drink":
        slot = str(payload.get("slot") or "drink")
        if slot != "drink":
            return 409, {"ok": False, "reason_code": "CARE_SLOT_ACTION_MISMATCH"}
        return drink_care(
            rpath,
            actor_side=actor_side,
            place_id=place_id,
            area_id=area_id,
            container_id=_optional_text(payload.get("container_id"), 80),
            operation_key=_optional_text(payload.get("operation_key"), 160),
            now_iso=eff_now,
        )

    current, state_reason = read_state(rpath)
    if state_reason is not None:
        return 503, {"ok": False, "reason_code": state_reason}

    if action in ("set_window", "set_local_position", "wear_outerwear", "hang_outerwear", "take", "use", "stow"):
        if actor_side not in ("her", "subject"):
            return 403, {"ok": False, "reason_code": "CAPABILITY_REQUIRED"}

    offer_extra_meta: dict[str, Any] = {}
    if action == "set_window":
        new_state, changed, error = set_window(current, payload.get("state"), eff_now)
        offer = None
    elif action == "set_local_position":
        new_state, changed, error = set_local_position(
            current, zone=payload.get("zone"), place_id=place_id, area_id=area_id, now_iso=eff_now
        )
        offer = None
    elif action == "wear_outerwear":
        new_state, changed, error = wear_outerwear(
            current,
            garment_id=payload.get("garment_id"),
            label=payload.get("label"),
            dryness=payload.get("dryness"),
            now_iso=eff_now,
        )
        offer = None
    elif action == "hang_outerwear":
        new_state, changed, error = hang_outerwear(
            current,
            garment_id=payload.get("garment_id"),
            hang_position=payload.get("hang_position"),
            dryness=payload.get("dryness"),
            now_iso=eff_now,
        )
        offer = None
    elif action == "offer":
        offer_actor = str(payload.get("actor_side") or ("her" if actor_side in ("her", "subject") else "partner"))
        if offer_actor == "subject":
            offer_actor = "her"
        if offer_actor == "her" and actor_side not in ("her", "subject"):
            return 403, {"ok": False, "reason_code": "CAPABILITY_REQUIRED"}
        effective_bound_item: Optional[Mapping[str, Any]] = (
            payload.get("bound_item") if isinstance(payload.get("bound_item"), Mapping) else None
        )
        offer_extra_meta["changes_relationship"] = False
        if payload.get("slot") == "drink":
            bound_map = effective_bound_item if isinstance(effective_bound_item, Mapping) else {}
            explicit_cup_id = str(
                bound_map.get("item_instance_id") or payload.get("container_id") or ""
            ).strip()
            raw_use_spare = payload.get("use_spare_cup", False)
            if not isinstance(raw_use_spare, bool):
                return 400, {"ok": False, "reason_code": "USE_SPARE_CUP_INVALID"}
            use_spare = raw_use_spare
            spare_cup_id = str(payload.get("spare_cup_id") or "").strip()
            if explicit_cup_id:
                if not use_spare and is_cup_occupied_by_stationery(rpath, explicit_cup_id):
                    return 409, {
                        "ok": False,
                        "reason_code": "CUP_OCCUPIED_BY_STATIONERY",
                        "container_id": explicit_cup_id,
                        "remedy_hint_cn": "粗陶马克杯里还插着笔，先把笔拿出来，或者换备用空杯倒水吧",
                        "changes_relationship": False,
                    }
                if use_spare:
                    if spare_cup_id and is_cup_occupied_by_stationery(rpath, spare_cup_id):
                        return 409, {
                            "ok": False,
                            "reason_code": "CUP_OCCUPIED_BY_STATIONERY",
                            "container_id": spare_cup_id,
                            "remedy_hint_cn": "备用杯里也插着笔或小物，先把笔拿出来，或者换一只空杯倒水吧",
                            "changes_relationship": False,
                        }
                    effective_bound_item = (
                        {"item_instance_id": spare_cup_id, "label": "备用空杯"}
                        if spare_cup_id
                        else None
                    )
                elif effective_bound_item is None:
                    effective_bound_item = {"item_instance_id": explicit_cup_id, "label": None}
            else:
                if use_spare and spare_cup_id and is_cup_occupied_by_stationery(rpath, spare_cup_id):
                    return 409, {
                        "ok": False,
                        "reason_code": "CUP_OCCUPIED_BY_STATIONERY",
                        "container_id": spare_cup_id,
                        "remedy_hint_cn": "备用杯里也插着笔或小物，先把笔拿出来，或者换一只空杯倒水吧",
                        "changes_relationship": False,
                    }
                if use_spare and spare_cup_id:
                    effective_bound_item = {"item_instance_id": spare_cup_id, "label": "备用空杯"}
                elif is_cup_occupied_by_stationery(rpath, "ceramic_mug"):
                    offer_extra_meta["desk_cup_occupied"] = True
                    offer_extra_meta["remedy_hint_cn"] = "桌边粗陶马克杯里正插着笔，已改用备用空杯递上温水"
        new_state, changed, error, offer = offer_care(
            current,
            slot=payload.get("slot"),
            kind=payload.get("kind"),
            actor_side=offer_actor,
            position=payload.get("position"),
            place_id=place_id,
            area_id=area_id,
            now_iso=eff_now,
            bound_item=effective_bound_item,
        )
    elif action == "take":
        if payload.get("slot") != "drink":
            return 409, {"ok": False, "reason_code": "CARE_SLOT_ACTION_MISMATCH"}
        new_state, changed, error, offer = take_drink(current, place_id=place_id, area_id=area_id, now_iso=eff_now)
    elif action == "use":
        if payload.get("slot") != "cushion":
            return 409, {"ok": False, "reason_code": "CARE_SLOT_ACTION_MISMATCH"}
        new_state, changed, error, offer = use_cushion(
            current, pose=pose, place_id=place_id, area_id=area_id, now_iso=eff_now
        )
    elif action == "stow":
        new_state, changed, error, offer = stow_care(current, slot=payload.get("slot"), now_iso=eff_now)
    elif action == "withdraw":
        new_state, changed, error, offer = withdraw_care(current, slot=payload.get("slot"), now_iso=eff_now)
    elif action == "declare_sanctioned_messy_day":
        from datetime import timedelta as _td
        _LOCAL_TZ = timezone(_td(hours=8))
        raw_date = payload.get("local_date")
        if raw_date is not None:
            if not isinstance(raw_date, str) or len(raw_date.strip()) != 10:
                return 400, {"ok": False, "reason_code": "LOCAL_DATE_INVALID"}
            local_date = raw_date.strip()
            # validate YYYY-MM-DD format
            try:
                datetime.strptime(local_date, "%Y-%m-%d")
            except ValueError:
                return 400, {"ok": False, "reason_code": "LOCAL_DATE_INVALID"}
        else:
            local_date = datetime.now(tz=_LOCAL_TZ).strftime("%Y-%m-%d")
        raw_note = payload.get("note_cn")
        if raw_note is not None:
            if not isinstance(raw_note, str):
                return 400, {"ok": False, "reason_code": "NOTE_CN_INVALID"}
            note_cn = " ".join(raw_note.split()).strip()
            if len(note_cn) > 80 or not note_cn:
                return 400, {"ok": False, "reason_code": "NOTE_CN_INVALID"}
        else:
            note_cn = None
        raw_opk = payload.get("operation_key")
        if raw_opk is not None:
            if not isinstance(raw_opk, str) or not raw_opk.strip():
                return 400, {"ok": False, "reason_code": "OPERATION_KEY_INVALID"}
        if (
            current.get("sanctioned_messy_date") == local_date
            and current.get("bedside_low_table_ready") is True
        ):
            return 200, {
                "ok": True,
                "status": "already_applied",
                "action": action,
                "changed": False,
                "revision": current.get("revision"),
                "sanctioned_messy_date": local_date,
            }
        current["sanctioned_messy_date"] = local_date
        current["sanctioned_messy_note_cn"] = note_cn
        current["bedside_low_table_ready"] = True
        new_state = _bump(current, eff_now)
        written = write_state(rpath, new_state)
        return 200, {
            "ok": True,
            "status": "applied",
            "action": action,
            "changed": True,
            "revision": written.get("revision"),
            "sanctioned_messy_date": local_date,
            "bedside_low_table_ready": True,
        }
    else:
        return 400, {"ok": False, "reason_code": "CARE_ACTION_UNSUPPORTED"}

    if error is not None:
        http_code = 400 if error.endswith("_INVALID") else 409
        return http_code, {"ok": False, "reason_code": error}

    if not changed:
        out_unchanged: dict[str, Any] = {
            "ok": True,
            "status": "already_applied",
            "action": action,
            "changed": False,
            "revision": current.get("revision"),
            "offer": offer,
        }
        out_unchanged.update(offer_extra_meta)
        return 200, out_unchanged

    written = write_state(rpath, new_state)
    out_written: dict[str, Any] = {
        "ok": True,
        "status": "applied",
        "action": action,
        "changed": True,
        "revision": written.get("revision"),
        "offer": offer,
    }
    out_written.update(offer_extra_meta)
    return 200, out_written


__all__ = [
    "ALL_SOMATIC_ACTIONS",
    "AMBIENT_IS_TEMPLATE",
    "BODY_SIGNAL_SOURCE",
    "CARE_ACTORS",
    "CARE_POSITIONS",
    "CARE_SCHEMA",
    "CARE_SLOTS",
    "COOLING_SECONDS",
    "CUSHION_KINDS",
    "CUSHION_STATES",
    "DRINK_KINDS",
    "DRINK_NUTRIENT_RECIPES",
    "DRINK_STATES",
    "DRYNESS_STATES",
    "DRYING_SECONDS",
    "GARMENT_STATES",
    "GARMENT_WINDOW_SCHEMA",
    "LOCAL_ZONES",
    "LOCATION_UNREADABLE",
    "LOCATION_UNSTABLE",
    "MAX_LABEL",
    "MODALITIES",
    "NO_POSTURE_DURATION",
    "NO_WEATHER_AUTHORITY",
    "SALIENCE",
    "SELF_DECLARED_SOURCE",
    "SIMULATION_SOURCE",
    "SOMATIC_SCHEMA",
    "STATE_FILENAME",
    "STATE_SCHEMA_VERSION",
    "TEMPERATURE_BANDS",
    "THERMAL_PULSE_EFFECTS",
    "VERIFIED_OUTDOOR_EXPOSURE_SOURCE",
    "WINDOW_STATES",
    "WORLD_READ_SOURCE",
    "apply_lived_needs_relief",
    "apply_thermal_drink_or_food_pulse",
    "body_context",
    "care_offering_block",
    "derive_care",
    "derive_garment",
    "drink_care",
    "empty_state",
    "garment_window_block",
    "hang_outerwear",
    "is_cup_occupied_by_stationery",
    "mark_drink_result",
    "mutate_somatic_comfort_view",
    "offer_care",
    "parse_instant",
    "project_composable_somatic_hints_zero_write",
    "read_lived_needs_snapshot",
    "read_state",
    "record_outdoor_weather_exposure",
    "set_local_position",
    "set_window",
    "somatic_block",
    "state_path",
    "stow_care",
    "take_drink",
    "temperature_band",
    "use_cushion",
    "wear_outerwear",
    "withdraw_care",
    "world_context",
    "write_state",
    "declare_sanctioned_messy_day",
]
