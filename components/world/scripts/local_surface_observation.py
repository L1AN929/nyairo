#!/usr/bin/env python3
"""Ch.41 §一/§二：同一处地方，雨后的表面到底干不干 —— 只读、零写的局部表面观察。

这个模块只回答一件事
--------------------
把**这个世界此刻真实的天气记录**与**这个街区包里这张家具自己所在的室内/露天条件**放在
一起，算出一个具体表面此刻的观察档位（``wet`` / ``damp`` / ``dry`` / ``unknown``），并把
算它用到的每一条事实具名带出来（``basis``），好让调用方知道"湿"是从哪条事实来的。

它不是什么
----------
* **不是第二套天气。** 天气只有一处来源：同一实例根下
  ``world/v04_neighborhood_state.json`` 的 ``environment``。文件不存在、schema 不对、
  或读不出来，就一律 ``unknown`` 并且不产出任何提示——绝不拿"现在天晴"倒推"刚才没下雨"，
  也绝不把另一个存档/另一个数据根的天气当成本世界刚下过雨。
* **不是第二套场所。** 地点、区域、家具、以及"这个地点自己声明了坐下"的 affordance，
  全部来自当前实例绑定的那个世界包（``world-package/`` 的 ``scene.json`` 导航、``objects.json``、
  ``rules.json``）。代码里没有 ``park`` / ``bench_park`` / "长椅" / 地图 id 之类的字面量。
* **不是全图扫描。** ``perceived_seat_surfaces`` 只回答她此刻真的站在那个地点时能看见的
  东西；不在场的那个地点一个字段都不出现——"世界知道 ≠ 她知道"。

为什么不直接抄 v0.4 的 ``ground_state``
--------------------------------------
``project_v04_neighborhood`` 给六个粗粒度分片各判一个 ``ground_state``，那是"露天=湿"的
一刀切：街角咖啡店在世界包里的真实区域是 ``room``，而 v04 的六分片把 cafe 映射成
``street_corner``（露天）。照抄分片遮蔽就会把屋里那张椅子也判成湿的——"同天下雨，别处一律湿"
正是本模块要避免的事。所以 v0.4 分片的 ``shelter`` 只作为一条**参考事实**
（``v04_slice_shelter``）带出来，判档用的是包里家具自己所在区域的 ``kind``。

雨停之后那一段（真实缺口怎么补上的，而不是省略）
------------------------------------------------
v0.4 的世界状态只存**当前**天气和它何时被写入，不存"退雨时刻"。于是"雨停以后，露天表面
还要再湿一阵"这件事本来没有可归因的记录。本单补的**不是**第二套天气，而是同一条环境写入上
的一条最小锚点：``environment.surface_soak``（谁在什么时候把这场雨写进来、这场雨什么时候
停、属于哪个世界）。它由世界自己的天气写入处维护（``set_local_weather`` 与自主天气脉冲），
**读取侧一律不写**：不在她读椅子、打开界面、刷新时采样，也不给老存档追写一段并不存在的
雨史。

残余湿滞本身也不再是新规则：湿度仍用世界自己那套晾晒量与干燥速率从锚点算出来
（``BASE_MOISTURE_RATE_PER_HOUR[("open_air", "clear")]`` × 气流倍率，档位用同一条
``moisture_to_band``），所以"多久才干"是世界规则的有界结果，不是一个拍出来的数字。

看到与看不到的分界仍然是可归因的：没有锚点（老存档、这个世界的记录里还没停过雨）、
锚点归属的世界与当前实例根不是同一个、或者世界包与实例根在"这是哪个世界"上互相矛盾时，
露天表面**一律 ``unknown``**——既不假称湿，也不假称干。
"""

from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Optional

_WORLD_SCRIPTS_SELF = Path(__file__).resolve().parent
if str(_WORLD_SCRIPTS_SELF) not in sys.path:  # pragma: no cover - 与同目录模块同一套约定
    sys.path.insert(0, str(_WORLD_SCRIPTS_SELF))

import instance_paths as _instance_paths  # noqa: E402

SCHEMA = "world.local_surface.v1"

#: 世界包用它自己声明的 affordance 说"这里可以坐下"。这是一小张**动词**表（和 Life 侧
#: ``STAY_DESCRIPTOR_PREFERENCE`` 同一种东西），不是物品名、不是地图 id：认出"该地点自己
#: 声明了坐下"之后，具体是哪张家具仍然只从包里的 ``furniture_map`` / ``objects.json`` 读。
SEAT_AFFORDANCE_IDS: frozenset[str] = frozenset({"SIT", "SIT_AT_CAFE"})

SURFACE_BAND_WET = "wet"
SURFACE_BAND_DAMP = "damp"
SURFACE_BAND_DRY = "dry"
SURFACE_BAND_UNKNOWN = "unknown"
SURFACE_BANDS: tuple[str, ...] = (
    SURFACE_BAND_WET, SURFACE_BAND_DAMP, SURFACE_BAND_DRY, SURFACE_BAND_UNKNOWN,
)

EXPOSURE_OPEN_AIR = "open_air"
EXPOSURE_INDOOR = "indoor"
EXPOSURE_UNKNOWN = "unknown"

#: 世界包 ``scene.json`` 导航里区域的 ``kind``。只认这两个明确的；别的（走廊、台阶、
#: 将来的"有檐"之类）一律 ``unknown``，不猜。
OUTDOOR_AREA_KINDS: frozenset[str] = frozenset({"outdoor"})
INDOOR_AREA_KINDS: frozenset[str] = frozenset({"room", "indoor", "interior"})

#: 露天表面在**正在下**的天气下此刻是什么状态；遮雨/室内永远不因为这个档位变湿。
#: 这张表同时是世界认得的天气档位白名单（``clear`` 在里面，但它的干湿不由这张表定：
#: 晴天要按退雨锚点算残余湿滞，见 :func:`_residual_open_air`）。
OPEN_AIR_BAND_BY_WEATHER: dict[str, str] = {
    "clear": SURFACE_BAND_DRY,
    "drizzle": SURFACE_BAND_DAMP,
    "rain": SURFACE_BAND_WET,
}

#: 正在下的是雨（会往露天表面上加水）；``clear`` 不进这张表：晴天要按退雨锚点算残余湿滞。
RAINING_WEATHER_KINDS: frozenset[str] = frozenset({"drizzle", "rain"})

#: 这条锚点在世界状态文件里的确切位置（``basis`` 里带出来，方便追到这里）。
SOAK_ANCHOR_PATH = "environment.surface_soak"

#: 只有这几类家具会被当成"要坐的表面"；灯具、花圃、告示栏、货架都不算。
SEAT_OBJECT_KINDS: frozenset[str] = frozenset({"furniture", "seat", "table", "bench"})


# ---------------------------------------------------------------------------
# 只读读取：同一实例根下的世界包与 v0.4 环境
# ---------------------------------------------------------------------------


def _read_json_mapping(path: Path) -> Optional[dict[str, Any]]:
    """读一个 JSON 对象，失败返回 ``None``（零写、零创建、符号链接不跟）。"""

    import json

    try:
        if path.is_symlink() or not path.is_file():
            return None
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return payload if isinstance(payload, Mapping) else None


def package_dir_for_zero_write(day_root: Path | str) -> Optional[Path]:
    """当前实例绑定的世界包目录，读不到就是 ``None``（不猜、不兜底到别的目录）。"""

    locate = getattr(_instance_paths, "_locate_world_package_dir", None)
    if not callable(locate):
        return None
    try:
        return locate(day_root)
    except Exception:  # noqa: BLE001 - 包装载失败不是"这里没有家具"
        return None


def _load_state_zero_write(day_root: Path | str) -> tuple[Optional[dict[str, Any]], bool, Optional[dict[str, Any]]]:
    """一次只读解析 v0.4 世界状态：``(state, exists, refusal)``。

    每轮只解析一次——这一轮所有"这个世界的天气/到访记录"都从这同一份内存快照读，避免同一份
    文件在一轮里被解析两遍而给出两个不同的当下。
    """

    try:
        import v04_neighborhood_living as engine
    except Exception as error:  # noqa: BLE001
        return None, False, {"reason_code": "WEATHER_ENGINE_UNAVAILABLE",
                             "detail": "%s: %s" % (type(error).__name__, error)}
    try:
        state, exists = engine.load_state_readonly(day_root)
    except Exception as error:  # noqa: BLE001 - 损坏的状态是"读不到"，不是"晴天"
        return None, False, {"reason_code": "WEATHER_STATE_UNREADABLE",
                             "detail": "%s: %s" % (type(error).__name__, error)}
    return state, bool(exists), None


def read_environment_zero_write(
    day_root: Path | str,
    *,
    state: Optional[Mapping[str, Any]] = None,
    exists: Optional[bool] = None,
    refusal: Optional[Mapping[str, Any]] = None,
) -> dict[str, Any]:
    """同一世界自己的天气记录：``weather`` / ``airflow`` / 何时写入。

    唯一的天气来源。读不到（文件不存在、schema 不符、被换成符号链接）就返回
    ``{"available": False, "reason_code": ...}``，绝不从别处补一个天气。
    """

    if state is None and refusal is None:
        state, exists, refusal = _load_state_zero_write(day_root)
    if refusal is not None:
        return {"available": False,
                "reason_code": str(refusal.get("reason_code") or "WEATHER_UNAVAILABLE"),
                "detail": refusal.get("detail")}
    if not exists:
        return {"available": False, "reason_code": "WEATHER_STATE_MISSING",
                "detail": "world/v04_neighborhood_state.json 不存在；本世界没有天气记录"}
    env = (state or {}).get("environment") if isinstance((state or {}).get("environment"), Mapping) else {}
    weather = str(env.get("weather") or "").strip().lower()
    if weather not in OPEN_AIR_BAND_BY_WEATHER:
        return {"available": False, "reason_code": "WEATHER_VALUE_UNKNOWN",
                "detail": "weather=%r" % (env.get("weather"),)}
    since = env.get("updated_at")
    soak = env.get("surface_soak") if isinstance(env.get("surface_soak"), Mapping) else None
    return {
        "available": True,
        "weather": weather,
        "airflow": str(env.get("airflow") or "").strip().lower() or None,
        "since": str(since).strip() if isinstance(since, str) and since.strip() else None,
        "weather_slot_key": (str(env.get("weather_slot_key")).strip()
                             if env.get("weather_slot_key") else None),
        # 同一世界自己记下的退雨锚点（老存档没有这条：``None``，不做迁移、不追写）。
        "surface_soak": dict(soak) if soak is not None else None,
        "source": "%s#environment" % _state_rel_path(),
    }


def _state_rel_path() -> str:
    return "%s/%s" % ("world", "v04_neighborhood_state.json")


def _place_slice_shelter(day_root: Path | str, location_id: str) -> Optional[str]:
    """v0.4 六分片对这个地点声明的遮蔽（参考事实，不用来判档）。"""

    try:
        mapped = _instance_paths.map_world_place_to_slices(location_id, None, root=day_root)
    except Exception:  # noqa: BLE001
        return None
    v04_place = str(mapped.get("v04_place_id") or "")
    if not v04_place:
        return None
    try:
        import v04_neighborhood_living as engine
    except Exception:  # noqa: BLE001
        return None
    row = engine.PLACES_BY_ID.get(v04_place) or {}
    shelter = str(row.get("shelter") or "").strip().lower()
    return shelter or None


def _familiarity(
    day_root: Path | str,
    location_id: str,
    *,
    state: Optional[Mapping[str, Any]] = None,
    exists: Optional[bool] = None,
    refusal: Optional[Mapping[str, Any]] = None,
) -> dict[str, Any]:
    """她是不是真的去过那儿（同一世界自己的到访记录），没有就如实说没有。"""

    try:
        mapped = _instance_paths.map_world_place_to_slices(location_id, None, root=day_root)
    except Exception:  # noqa: BLE001
        mapped = {}
    v04_place = str(mapped.get("v04_place_id") or "")
    if not v04_place:
        return {"known": False, "reason_code": "SLICE_UNMAPPED"}
    if state is None and refusal is None:
        state, exists, refusal = _load_state_zero_write(day_root)
    if refusal is not None:
        return {"known": False, "reason_code": "VISIT_RECORD_UNREADABLE"}
    if not exists:
        return {"known": False, "reason_code": "VISIT_RECORD_MISSING"}
    place = ((state or {}).get("places") or {}).get(v04_place) or {}
    status = str(place.get("knowledge_status") or "").strip().lower()
    count = place.get("visit_count")
    count = int(count) if isinstance(count, int) and not isinstance(count, bool) else 0
    return {
        "known": True,
        "v04_place_id": v04_place,
        "knowledge_status": status or None,
        "visit_count": count,
        "last_visited_at": place.get("last_visited_at"),
        "familiar": bool(count > 0 or status == "visited"),
    }


# ---------------------------------------------------------------------------
# 雨停之后的那一段：退雨锚点 × 世界自己的干燥规则
# ---------------------------------------------------------------------------


def _package_world_id(package_dir: Optional[Path]) -> Optional[str]:
    """这个世界包自己说它是哪个世界（``world.json`` 的 ``world_id``），读不到就是 ``None``。"""

    if package_dir is None:
        return None
    doc = _read_json_mapping(package_dir / "world.json") or {}
    world_id = str(doc.get("world_id") or "").strip()
    return world_id or None


def _soak_anchor(
    day_root: Path | str,
    env: Mapping[str, Any],
    *,
    package_dir: Optional[Path] = None,
) -> dict[str, Any]:
    """那条退雨锚点到底能不能用：本世界的、真的停过雨的、世界对得上的。

    零写。任何一条不成立都返回 ``usable: False`` 并具名原因——调用方据此判 ``unknown``，
    绝不用"现在是晴天"补一段并不存在的雨史。
    """

    try:
        import v04_neighborhood_living as engine
    except Exception as error:  # noqa: BLE001
        return {"usable": False, "anchor": None, "reason_code": "WEATHER_ENGINE_UNAVAILABLE",
                "detail": "%s: %s" % (type(error).__name__, error)}

    raw = env.get("surface_soak") if isinstance(env, Mapping) else None
    if not isinstance(raw, Mapping):
        return {"usable": False, "anchor": None, "reason_code": "RAIN_END_RECORD_MISSING"}

    resolve_binding = getattr(engine, "resolve_world_binding_id_zero_write", None)
    resolve_recorded = getattr(engine, "resolve_world_id_zero_write", None)
    owner_world = resolve_binding(day_root) if callable(resolve_binding) else None
    if not owner_world:
        return {"usable": False, "anchor": None, "reason_code": "WORLD_BINDING_UNKNOWN"}
    anchor_world = str(raw.get("world") or "").strip()
    package_world = _package_world_id(package_dir)
    binding = {"owner_world": owner_world, "anchor_world": anchor_world or None,
               "package_world_id": package_world}
    if not anchor_world or anchor_world != owner_world:
        # 锚点属于另一个世界：同一根里换过作者世界时，绝不把那份天气当这个椅子的。
        return {"usable": False, "anchor": None, "reason_code": "WORLD_BINDING_MISMATCH",
                "detail": binding}
    recorded = resolve_recorded(day_root) if callable(resolve_recorded) else None
    if recorded and package_world and recorded != package_world:
        # 包说它是 A，实例根自己的记录说是 B：这条绑定没核实过，不猜。
        return {"usable": False, "anchor": None, "reason_code": "WORLD_PACKAGE_MISMATCH",
                "detail": binding}
    ended_at = str(raw.get("ended_at") or "").strip()
    if not ended_at:
        return {"usable": False, "anchor": None, "reason_code": "RAIN_END_RECORD_OPEN",
                "detail": binding}
    return {
        "usable": True,
        "reason_code": None,
        "anchor": {
            "world": anchor_world,
            "spell_weather": str(raw.get("spell_weather") or "").strip().lower() or None,
            "soaked_at": str(raw.get("soaked_at") or "").strip() or None,
            "ended_at": ended_at,
            "airflow": str(raw.get("airflow") or "").strip().lower() or None,
        },
        "binding": binding,
    }


def _spell_end_moisture(spell: Optional[str], engine: Any) -> Optional[float]:
    """一场雨停下时露天表面带多少水（和世界自己的晾晒模型同一套量纲）。

    ``rain`` 是淋透；``drizzle`` 只到"潮透"那条既有阈值的上沿。这里没有新的经验常数：
    两个端点都是世界自己的阈值（100 = 饱和，``DAMP_UPPER_THRESHOLD`` = 湿与潮的分界）。
    """

    if spell == "rain":
        return 100.0
    if spell == "drizzle":
        return float(engine.DAMP_UPPER_THRESHOLD)
    return None


def _residual_open_air(
    day_root: Path | str,
    env: Mapping[str, Any],
    now_dt: datetime,
    *,
    package_dir: Optional[Path] = None,
) -> dict[str, Any]:
    """雨停之后露天表面此刻的档位：从退雨锚点 + 世界自己的干燥速率推出来。零写。"""

    soak = _soak_anchor(day_root, env, package_dir=package_dir)
    if not soak.get("usable"):
        return {"band": SURFACE_BAND_UNKNOWN, "lane": "no_anchor",
                "reason_code": soak.get("reason_code"), "anchor": None,
                "binding": soak.get("detail"), "detail": soak.get("detail")}
    anchor = dict(soak["anchor"])
    try:
        import v04_neighborhood_living as engine
    except Exception as error:  # noqa: BLE001
        return {"band": SURFACE_BAND_UNKNOWN, "lane": "no_anchor",
                "reason_code": "WEATHER_ENGINE_UNAVAILABLE", "anchor": anchor,
                "detail": "%s: %s" % (type(error).__name__, error)}
    spell = anchor.get("spell_weather")
    start_moisture = _spell_end_moisture(spell, engine)
    if start_moisture is None:
        return {"band": SURFACE_BAND_UNKNOWN, "lane": "no_anchor",
                "reason_code": "SPELL_WEATHER_UNKNOWN", "anchor": anchor}
    ended_dt = _parse_moment(anchor.get("ended_at"))
    if ended_dt is None:
        return {"band": SURFACE_BAND_UNKNOWN, "lane": "no_anchor",
                "reason_code": "RAIN_END_RECORD_UNREADABLE", "anchor": anchor}
    airflow = anchor.get("airflow") or str(env.get("airflow") or "").strip().lower() or "medium"
    base_rate = engine.BASE_MOISTURE_RATE_PER_HOUR.get(("open_air", "clear"), -28.0)
    multiplier = engine.AIRFLOW_DRYING_MULTIPLIER.get(airflow, 1.0)
    rate_per_hour = float(base_rate) * float(multiplier)
    hours = max(0.0, (now_dt - ended_dt).total_seconds() / 3600.0)
    moisture = max(0.0, float(start_moisture) + rate_per_hour * hours)
    band = engine.moisture_to_band(moisture)
    minutes_since_end = int(hours * 60)
    to_dry_minutes = None
    if rate_per_hour < 0:
        to_dry_minutes = int(round((float(start_moisture) - float(engine.DRY_SLEEP_THRESHOLD))
                                   / (-rate_per_hour) * 60))
    return {
        "band": band,
        "lane": "residual",
        "reason_code": None,
        "anchor": anchor,
        "moisture": round(moisture, 3),
        "rate_per_hour": round(rate_per_hour, 3),
        "minutes_since_rain_end": minutes_since_end,
        "minutes_until_dry": to_dry_minutes,
        "binding": soak.get("binding"),
    }


def _parse_moment(value: Any) -> Optional[datetime]:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        moment = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


# ---------------------------------------------------------------------------
# 世界包事实：一个地点里有哪些"要坐的表面"，各自在什么条件下
# ---------------------------------------------------------------------------


def _package_seat_rows(package_dir: Path, location_id: str) -> list[dict[str, Any]]:
    """包里这个地点自己的家具与坐下的 affordance（全部来自数据）。"""

    scene = _read_json_mapping(package_dir / "scene.json") or {}
    objects_doc = _read_json_mapping(package_dir / "objects.json") or {}
    rules_doc = _read_json_mapping(package_dir / "rules.json") or {}

    navigation = scene.get("navigation") if isinstance(scene.get("navigation"), Mapping) else {}
    place_nav = navigation.get(location_id) if isinstance(navigation.get(location_id), Mapping) else None
    if not place_nav:
        return []

    # 1. 这个地点自己声明了"可以坐下"吗？没有就不产表面事实（不是我们替它加的）。
    rules = rules_doc.get("location_rules") if isinstance(rules_doc.get("location_rules"), Mapping) else {}
    place_rules = rules.get(location_id) if isinstance(rules.get(location_id), Mapping) else {}
    declared_seats = [str(item.get("affordance_id") or "").strip()
                      for item in (place_rules.get("affordances") or [])
                      if isinstance(item, Mapping)]
    sitting = [aff for aff in declared_seats if aff in SEAT_AFFORDANCE_IDS]
    if not sitting:
        return []

    # 2. 家具 → 区域：只从包自己的 furniture_map 读，不按坐标或名字猜。
    area_kinds: dict[str, str] = {}
    for area in place_nav.get("areas") or []:
        if not isinstance(area, Mapping):
            continue
        area_id = str(area.get("area_id") or "").strip()
        if area_id:
            area_kinds[area_id] = str(area.get("kind") or "").strip().lower()
    furniture_map = (place_nav.get("furniture_map")
                     if isinstance(place_nav.get("furniture_map"), Mapping) else {})

    # 3. 物件身份：objects.json 里这个地点自己的条目（name 也从数据来，不写死"长椅"）。
    objects_by_id: dict[str, dict[str, Any]] = {}
    for row in objects_doc.get("objects") or []:
        if not isinstance(row, Mapping):
            continue
        object_id = str(row.get("object_id") or "").strip()
        if object_id and str(row.get("location_id") or "").strip() == location_id:
            objects_by_id[object_id] = dict(row)

    rows: list[dict[str, Any]] = []
    for area_id, object_ids in sorted(furniture_map.items()):
        area_kind = area_kinds.get(str(area_id), "")
        for raw_object_id in object_ids or []:
            object_id = str(raw_object_id or "").strip()
            meta = objects_by_id.get(object_id)
            if not meta:
                continue
            if str(meta.get("kind") or "").strip().lower() not in SEAT_OBJECT_KINDS:
                continue
            rows.append({
                "object_id": object_id,
                "name": " ".join(str(meta.get("name") or "").split())[:40] or object_id,
                "note": " ".join(str(meta.get("note") or "").split())[:120] or None,
                "area_id": str(area_id),
                "area_kind": area_kind or None,
                "sitting_affordance": sitting[0],
            })
    return rows


def _exposure_for_area_kind(area_kind: Optional[str]) -> str:
    kind = str(area_kind or "").strip().lower()
    if kind in OUTDOOR_AREA_KINDS:
        return EXPOSURE_OPEN_AIR
    if kind in INDOOR_AREA_KINDS:
        return EXPOSURE_INDOOR
    return EXPOSURE_UNKNOWN


def _minutes_since(since: Optional[str], now_dt: datetime) -> Optional[int]:
    if not since:
        return None
    try:
        moment = datetime.fromisoformat(str(since).replace("Z", "+00:00"))
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return max(0, int((now_dt - moment).total_seconds() // 60))


def _band_and_note(
    *, name: str, exposure: str, weather: Optional[str], wet_minutes: Optional[int],
    residual: Optional[Mapping[str, Any]] = None,
) -> tuple[str, str]:
    """表面此刻的观察档位 + 她当场看得见的一句话（只陈述事实，不指挥她坐或不坐）。

    露天那一路分两条：正在下的雨按当前档位算；停了的雨按退雨锚点算残余湿滞——锚点不成立
    就 ``unknown``，绝不把"现在是晴天"写成"表面已经干了"。
    """

    if exposure == EXPOSURE_UNKNOWN or not weather:
        return SURFACE_BAND_UNKNOWN, "%s的表面这会儿看不清干湿。" % name
    if exposure == EXPOSURE_INDOOR:
        return SURFACE_BAND_DRY, "%s在室内，表面是干的。" % name
    if weather not in RAINING_WEATHER_KINDS:
        return _residual_band_and_note(name=name, residual=residual or {})
    band = OPEN_AIR_BAND_BY_WEATHER.get(weather, SURFACE_BAND_UNKNOWN)
    span = _minutes_since_text(wet_minutes)
    if band == SURFACE_BAND_WET:
        return band, "%s是露天的，表面湿着%s。" % (name, "，已经淋了 " + span if span else "")
    if band == SURFACE_BAND_DAMP:
        return band, "%s是露天的，表面发潮%s。" % (name, "，已经潮了 " + span if span else "")
    return SURFACE_BAND_UNKNOWN, "%s的表面这会儿看不清干湿。" % name


def _residual_band_and_note(*, name: str, residual: Mapping[str, Any]) -> tuple[str, str]:
    """雨停之后的那段：湿 → 潮 → 干，全部从锚点与世界自己的干燥速率算出来。"""

    band = str(residual.get("band") or SURFACE_BAND_UNKNOWN)
    since_end = _minutes_since_text(residual.get("minutes_since_rain_end"))
    if band == SURFACE_BAND_WET:
        return band, "%s是露天的，雨才停，表面还湿着%s。" % (
            name, "，停了 " + since_end if since_end else "")
    if band == SURFACE_BAND_DAMP:
        return band, "%s是露天的，雨停了一阵，表面还发潮%s。" % (
            name, "，停了 " + since_end if since_end else "")
    if band == SURFACE_BAND_DRY:
        return band, "%s是露天的，雨停之后表面已经干了%s。" % (
            name, "，停了 " + since_end if since_end else "")
    return SURFACE_BAND_UNKNOWN, "%s的表面这会儿看不清干湿。" % name


def _minutes_since_text(minutes: Optional[int]) -> str:
    if not minutes:
        return ""
    if minutes < 60:
        return "%d 分钟" % minutes
    hours, rest = divmod(minutes, 60)
    return "%d 小时%s" % (hours, (" %d 分钟" % rest) if rest else "")


# ---------------------------------------------------------------------------
# 世界真相（每个地点都能算）× 她此刻能看见什么（只有她站的地方）
# ---------------------------------------------------------------------------


def seat_surfaces_for_place(
    day_root: Path | str,
    location_id: str,
    *,
    now_iso: Optional[str] = None,
    environment: Optional[Mapping[str, Any]] = None,
) -> dict[str, Any]:
    """一个地点此刻的表面世界真相。零写；读不到就 ``seats: []`` + reason。"""

    package_dir = package_dir_for_zero_write(day_root)
    if package_dir is None:
        return {"location_id": location_id, "seats": [],
                "reason_code": "WORLD_PACKAGE_UNAVAILABLE"}
    state, exists, refusal = _load_state_zero_write(day_root)
    env = (dict(environment) if isinstance(environment, Mapping)
           else read_environment_zero_write(day_root, state=state, exists=exists,
                                            refusal=refusal))
    rows = _package_seat_rows(package_dir, location_id)
    if not rows:
        return {"location_id": location_id, "seats": [], "reason_code": None,
                "weather": env.get("weather") if env.get("available") else None}

    now_dt = _resolve_now(day_root, now_iso)
    weather = env.get("weather") if env.get("available") else None
    wet_minutes = _minutes_since(env.get("since") if env.get("available") else None, now_dt)
    slice_shelter = _place_slice_shelter(day_root, location_id)
    familiar = _familiarity(day_root, location_id, state=state, exists=exists,
                            refusal=refusal)
    # 雨停了才需要这条：正在下雨时按当前档位算，锚点只解释"停了以后还湿多久"。
    residual: Optional[dict[str, Any]] = None
    if weather and weather not in RAINING_WEATHER_KINDS:
        residual = _residual_open_air(day_root, env, now_dt, package_dir=package_dir)

    seats: list[dict[str, Any]] = []
    for row in rows:
        exposure = _exposure_for_area_kind(row.get("area_kind"))
        band, note_cn = _band_and_note(
            name=row["name"], exposure=exposure, weather=weather, wet_minutes=wet_minutes,
            residual=residual)
        seats.append({
            "object_id": row["object_id"],
            "name": row["name"],
            "note": row["note"],
            "location_id": location_id,
            "area_id": row["area_id"],
            "area_kind": row["area_kind"],
            "exposure": exposure,
            "sitting_affordance": row["sitting_affordance"],
            "surface_band": band,
            "observable_note_cn": note_cn,
            "basis": {
                "weather_source": env.get("source") if env.get("available") else None,
                "weather": weather,
                "weather_since": env.get("since") if env.get("available") else None,
                "weather_slot_key": env.get("weather_slot_key") if env.get("available") else None,
                "wet_for_minutes": wet_minutes,
                "exposure_from": "world-package/scene.json#navigation.%s.furniture_map/%s"
                                 % (location_id, row["area_id"]),
                "area_kind": row["area_kind"],
                "v04_slice_shelter": slice_shelter,
                "rain_end_anchor": (dict(residual.get("anchor"))
                                    if (residual or {}).get("anchor") else None),
                "rain_end_anchor_source": (SOAK_ANCHOR_PATH
                                           if (residual or {}).get("anchor") else None),
                "residual_lane": (residual or {}).get("lane"),
                "residual_reason_code": (residual or {}).get("reason_code"),
                "minutes_since_rain_end": (residual or {}).get("minutes_since_rain_end"),
                "residual_moisture": (residual or {}).get("moisture"),
                "drying_rate_per_hour": (residual or {}).get("rate_per_hour"),
                "drying_minutes_to_dry": (residual or {}).get("minutes_until_dry"),
                "world_binding": (residual or {}).get("binding"),
            },
        })
    return {
        "location_id": location_id,
        "seats": seats,
        "reason_code": None if env.get("available") else (env.get("reason_code")
                                                          or "WEATHER_UNAVAILABLE"),
        "weather": weather,
        "weather_available": bool(env.get("available")),
        "residual": residual,
        "familiarity": familiar,
    }


def _resolve_now(day_root: Path | str, now_iso: Optional[str]) -> datetime:
    """同一个世界自己的时钟：给了 ``now_iso`` 就用它，否则用 v0.4 的只读当下。"""

    if isinstance(now_iso, str) and now_iso.strip():
        try:
            moment = datetime.fromisoformat(now_iso.strip().replace("Z", "+00:00"))
        except ValueError:
            moment = None
        if moment is not None:
            return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)
    try:
        import v04_neighborhood_living as engine
        return engine.resolve_now_readonly(day_root, None)
    except Exception:  # noqa: BLE001
        return datetime.now(timezone.utc)


def perceived_seat_surfaces(
    day_root: Path | str,
    *,
    current_location: Optional[str],
    now_iso: Optional[str] = None,
) -> Optional[dict[str, Any]]:
    """她此刻**真的站在那儿**才有的表面观察；不在场就是 ``None``（不给远处补事实）。

    返回 ``None`` 的每一种原因都是真的：没有世界包 / 不知道她在哪 / 那个地点不在这个包里 /
    那个地点没有声明的坐处 / 这个世界根本没有可归因的天气记录。调用方不许把 ``None``
    读成"那儿是干的"——没有事实的时候就是没有事实，旧调用保持安静。
    """

    package_dir = package_dir_for_zero_write(day_root)
    if package_dir is None:
        return None
    location = str(current_location or "").strip()
    if not location:
        return None
    if not _location_in_package(package_dir, location):
        return None
    projected = seat_surfaces_for_place(day_root, location, now_iso=now_iso)
    if not projected.get("seats"):
        return None
    # 没有天气记录就没有可信档位：不产出"看不清干湿"这种噪音提示去挤占这一轮的注意。
    if not projected.get("weather_available"):
        return None
    # 看不清的那几张不出声：宁可这一轮没有这条事实，也不把 unknown 写成"干的"。
    observed = [item for item in projected.get("seats") or []
                if str(item.get("surface_band") or "") != SURFACE_BAND_UNKNOWN]
    if not observed:
        return None
    projected = dict(projected)
    projected["seats"] = observed
    projected["schema"] = SCHEMA
    projected["observed_at"] = _iso(_resolve_now(day_root, now_iso))
    return projected


def _location_in_package(package_dir: Path, location_id: str) -> bool:
    scene = _read_json_mapping(package_dir / "scene.json") or {}
    navigation = scene.get("navigation") if isinstance(scene.get("navigation"), Mapping) else {}
    return isinstance(navigation.get(location_id), Mapping)


def _iso(moment: datetime) -> str:
    return moment.isoformat()


def surface_hint_cn(projected: Mapping[str, Any]) -> str:
    """把一次在场观察压成一句她能看懂的现场提示（不命令、不评价坐不坐下）。"""

    seats = [item for item in projected.get("seats") or [] if isinstance(item, Mapping)]
    if not seats:
        return ""
    parts: list[str] = []
    for item in seats:
        note = str(item.get("observable_note_cn") or "").strip()
        if note and note not in parts:
            parts.append(note)
    if not parts:
        return ""
    return " ".join(parts)[:120]


__all__ = [
    "SCHEMA",
    "SEAT_AFFORDANCE_IDS",
    "SURFACE_BANDS",
    "package_dir_for_zero_write",
    "read_environment_zero_write",
    "seat_surfaces_for_place",
    "perceived_seat_surfaces",
    "surface_hint_cn",
]
