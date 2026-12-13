#!/usr/bin/env python3
"""Deterministic, location-scoped ambient facts for the Shiomi World.

The daily set is materialized from the authoritative World local date. This
module deliberately has no store, Life authority, or background runner: an
observation can reconstruct the same bounded facts after a restart, while an
unobserved past day naturally expires.

有限跨天事件（finite）是世界包作者给出**: 固定身份、明确起止日期与阶段**的
环境事实：同一事件在相邻两天给出不同阶段的叙述，期限结束后自然消失，事后
（+8/+16 天、远未来）不会自动复活，也不会滚动生成新身份。阶段只复用既有
``local_date`` / ``valid_from`` / ``valid_until`` / ``payload.summary`` 字段，
不新增持久账本、不改对外事件 schema。

旧 ``worldgen.ambient.v1`` 包（五字段单日模板）与内建单日模板的行为不变；
v2 包由 ``components/worldgen/schema.py`` 显式分流，旧读端拒绝 v2、不自动降级。
"""

from __future__ import annotations

import json
import os
import re
import sys
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, tzinfo
from pathlib import Path
from typing import Any, Optional

import world_runtime_data as wrd
#: 业务日界唯一权威（19 章 §一.4）：默认时区与预算同源（固定偏移 +08:00，可配置），
#: 不再各自硬编码 ``Asia/Tokyo``。
import business_day_key as _bdk


FEATURE_ENV = "CHIYO_WORLD_AMBIENT_EVENTS_ENABLED"
WORLD_ID = "shiomi_city"
WORLD_TIMEZONE = _bdk.DEFAULT_BUSINESS_TZ_LABEL
SCHEMA_VERSION = "world.ambient.event.v1"
MAX_EVENTS_PER_DAY = 3
MAX_SUMMARY_LENGTH = 240

#: 模板目录的三个类别；只是目录元信息，不进入事件投影字段。
CATEGORY_DAILY = "daily"
CATEGORY_CHANGING = "changing"
CATEGORY_CROSS_DAY = "cross_day"
_TEMPLATE_CATEGORIES = frozenset(
    {CATEGORY_DAILY, CATEGORY_CHANGING, CATEGORY_CROSS_DAY}
)

KNOWN_LOCATION_IDS = frozenset(
    {"home", "nearby_street", "school", "convenience_store", "park", "home_goods_store"}
)
_EVENT_FIELDS = frozenset(
    {
        "event_id",
        "world_id",
        "local_date",
        "location_id",
        "event_type",
        "payload",
        "valid_from",
        "valid_until",
        "provenance",
    }
)
_FORBIDDEN_FIELDS = frozenset(
    {
        "priority",
        "importance",
        "interest_score",
        "chiyo_should_act",
        "reward",
        "penalty",
        "quest",
        "goal",
        "emotion_effect",
    }
)


class AmbientWorldEventError(ValueError):
    """Raised when an ambient event contract is malformed."""


FINITE_PROVENANCE = "world_finite_event_v2"
#: 有限事件身份的字符边界（世界包作者指定，跨重启/重读必须稳定）。
_FINITE_IDENTITY_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")


@dataclass(frozen=True)
class _FinitePhase:
    """有限事件在某个明确世界日期上的一个阶段。"""

    local_date: date
    start_hour: int
    end_hour: int
    summary: str
    #: 作者声明的可听投影：False=不可听、True=summary 即听觉描述、
    #: str=明确听觉描述、None=未声明（读端不得把全文当隔墙可听）。
    audible: Any = None


@dataclass(frozen=True)
class _FiniteSpec:
    """作者指定的有限事件：固定身份 + 明确起止 + 阶段 + 结束原因。"""

    identity: str
    starts_on: date
    ends_on: date
    end_reason: str
    phases: tuple[_FinitePhase, ...]


@dataclass(frozen=True)
class _Template:
    event_type: str
    location_id: str
    summary: str
    start_hour: int
    end_hour: int
    category: str = CATEGORY_DAILY
    finite: Optional[_FiniteSpec] = None
    #: 同上：作者声明的可听投影；None 表示未声明。
    audible: Any = None


#: 默认世界（汐见市）的有效模板目录：24 条，日常/会变/跨天各 8 条。
#:
#: * 日常：稳定的、不推进的环境小事；
#: * 会变：由既有 World 本地时间窗驱动的状态事实（不是真实动作结果）；
#: * 跨天：同一事件身份在周期内相邻两天给出不同阶段，周期结束即到期。
#: 不写具体价格、库存、气象权威、NPC 承诺或用户收到的消息；文案只是
#: 世界包环境叙述，不授予动作许可。
_TEMPLATES = (
    # -- 日常小事（8 条，含既有两条） -------------------------------------
    _Template(
        "school_notice", "school", "今天公告栏贴了文化祭筹备通知", 0, 24, audible=False
    ),
    _Template(
        "home_window_sound",
        "home",
        "窗外风声清缓，远处偶有街巷轻响",
        0,
        24,
        audible=True,
    ),
    _Template(
        "convenience_store_morning_delivery",
        "convenience_store",
        "早班的送货车停在便利店后门",
        6,
        10,
        audible="便利店后门传来送货车停靠和卸货的声响",
    ),
    _Template(
        "school_gate_sweeping",
        "school",
        "校门口有人在扫落叶",
        7,
        9,
        audible="校门口传来扫帚扫过落叶的沙沙声",
    ),
    _Template(
        "home_goods_store_display",
        "home_goods_store",
        "家居店把新到的坐垫摆到门口",
        9,
        19,
        audible=False,
    ),
    _Template(
        "park_free_paper",
        "park",
        "长椅上放着一份被翻过的免费传单",
        7,
        19,
        audible=False,
    ),
    _Template(
        "nearby_street_school_children",
        "nearby_street",
        "放学时段有几个学生从街口经过",
        15,
        17,
        audible="放学时段街口传来几个学生说笑着经过的声音",
    ),
    _Template(
        "home_morning_light",
        "home",
        "早晨的光从窗帘缝里照进来",
        6,
        9,
        audible=False,
    ),
    # -- 会变（8 条，含既有三条；全部为时间窗事实） ------------------------
    _Template(
        "park_maintenance",
        "park",
        "草坪一部分正在维护",
        8,
        18,
        category=CATEGORY_CHANGING,
        audible="草坪那边传来维护作业的声响",
    ),
    _Template(
        "convenience_store_promotion",
        "convenience_store",
        "晚间饭团打折",
        18,
        22,
        category=CATEGORY_CHANGING,
        audible=False,
    ),
    _Template(
        "street_construction",
        "nearby_street",
        "路边正在修排水管",
        6,
        20,
        category=CATEGORY_CHANGING,
        audible="路边传来修排水管的敲击声",
    ),
    _Template(
        "school_afternoon_practice",
        "school",
        "操场上传来社团练习的声音",
        15,
        18,
        category=CATEGORY_CHANGING,
        audible=True,
    ),
    _Template(
        "convenience_store_evening_queue",
        "convenience_store",
        "傍晚的便利店收银台前排着两三个人",
        17,
        20,
        category=CATEGORY_CHANGING,
        audible=False,
    ),
    _Template(
        "park_sunset_shadows",
        "park",
        "太阳偏西，长椅的影子拉得很长",
        16,
        19,
        category=CATEGORY_CHANGING,
        audible=False,
    ),
    _Template(
        "home_goods_store_closing",
        "home_goods_store",
        "家居店店员开始把门口的样品收回店里",
        17,
        19,
        category=CATEGORY_CHANGING,
        audible="家居店门口传来搬动样品的声响",
    ),
    _Template(
        "nearby_street_evening_lights",
        "nearby_street",
        "街灯亮了，路面比白天暗",
        18,
        22,
        category=CATEGORY_CHANGING,
        audible=False,
    ),
    # -- 有限跨天（8 条；固定世界日期 2026-10-24～2026-11-01，每天恰有两条
    #    处于阶段中；期限后消失，之后 +8/+16/远未来都不再复活） ----------------
    _Template(
        "street_drainage_notice",
        "nearby_street",
        "街口贴出排水管施工的预告",
        7,
        24,
        category=CATEGORY_CROSS_DAY,
        finite=_FiniteSpec(
            identity="street_drainage_notice_20261024",
            starts_on=date(2026, 10, 24),
            ends_on=date(2026, 10, 25),
            end_reason="施工结束，围挡撤除",
            phases=(
                _FinitePhase(
                    date(2026, 10, 24),
                    7,
                    24,
                    "街口贴出排水管施工的预告，写着明天开始",
                    audible=False,
                ),
                _FinitePhase(
                    date(2026, 10, 25),
                    6,
                    18,
                    "排水管施工开始了，半条路面围了起来",
                    audible="街口传来排水管施工的敲击声",
                ),
            ),
        ),
    ),
    _Template(
        "park_lawn_rest",
        "park",
        "草坪边立起轮休养护的牌子",
        8,
        20,
        category=CATEGORY_CROSS_DAY,
        finite=_FiniteSpec(
            identity="park_lawn_rest_20261025",
            starts_on=date(2026, 10, 25),
            ends_on=date(2026, 10, 26),
            end_reason="轮休养护期满，围栏撤走",
            phases=(
                _FinitePhase(
                    date(2026, 10, 25),
                    8,
                    20,
                    "公园草坪边立起牌子，说这周要轮休养护",
                    audible=False,
                ),
                _FinitePhase(
                    date(2026, 10, 26),
                    8,
                    18,
                    "草坪的一半被围起来养护，另一半还能走",
                    audible=False,
                ),
            ),
        ),
    ),
    _Template(
        "school_culture_festival_prep",
        "school",
        "公告栏贴出文化祭筹备安排",
        9,
        17,
        category=CATEGORY_CROSS_DAY,
        finite=_FiniteSpec(
            identity="school_culture_festival_prep_20261026",
            starts_on=date(2026, 10, 26),
            ends_on=date(2026, 10, 27),
            end_reason="筹备布置结束，场地恢复上课",
            phases=(
                _FinitePhase(
                    date(2026, 10, 26),
                    9,
                    17,
                    "公告栏贴出文化祭筹备安排，周五开始布置",
                    audible=False,
                ),
                _FinitePhase(
                    date(2026, 10, 27),
                    9,
                    16,
                    "几间教室开始搬桌椅，准备文化祭布置",
                    audible="几间教室里传来搬动桌椅的声响",
                ),
            ),
        ),
    ),
    _Template(
        "store_sidewalk_repair",
        "convenience_store",
        "便利店门前的人行道画了维修标记",
        8,
        20,
        category=CATEGORY_CROSS_DAY,
        finite=_FiniteSpec(
            identity="store_sidewalk_repair_20261027",
            starts_on=date(2026, 10, 27),
            ends_on=date(2026, 10, 28),
            end_reason="人行道维修结束，窄道撤除",
            phases=(
                _FinitePhase(
                    date(2026, 10, 27),
                    8,
                    20,
                    "便利店门前的人行道画了维修标记",
                    audible=False,
                ),
                _FinitePhase(
                    date(2026, 10, 28),
                    7,
                    17,
                    "人行道维修开始，门口留出一条窄道",
                    audible="便利店门前传来路面维修的敲击声",
                ),
            ),
        ),
    ),
    _Template(
        "home_goods_delivery_arrival",
        "home_goods_store",
        "家居店说新一批货明天到",
        10,
        19,
        category=CATEGORY_CROSS_DAY,
        finite=_FiniteSpec(
            identity="home_goods_delivery_arrival_20261028",
            starts_on=date(2026, 10, 28),
            ends_on=date(2026, 10, 29),
            end_reason="新货上架完毕，纸箱清走",
            phases=(
                _FinitePhase(
                    date(2026, 10, 28),
                    10,
                    19,
                    "家居店说新一批货明天到，今天先清出货架",
                    audible=False,
                ),
                _FinitePhase(
                    date(2026, 10, 29),
                    10,
                    18,
                    "新货到了，店员在拆箱上架",
                    audible="家居店里传来拆箱和搬动货品的声响",
                ),
            ),
        ),
    ),
    _Template(
        "home_water_notice",
        "home",
        "楼下的告示说明天上午要检修水管",
        12,
        23,
        category=CATEGORY_CROSS_DAY,
        finite=_FiniteSpec(
            identity="home_water_notice_20261029",
            starts_on=date(2026, 10, 29),
            ends_on=date(2026, 10, 30),
            end_reason="水管检修完成，供水恢复正常",
            phases=(
                _FinitePhase(
                    date(2026, 10, 29), 12, 23, "楼下的告示说明天上午要检修水管"
                ),
                _FinitePhase(
                    date(2026, 10, 30), 9, 15, "上午水管检修，水龙头的水流变细了"
                ),
            ),
        ),
    ),
    _Template(
        "nearby_street_leaf_cleanup",
        "nearby_street",
        "街道边堆着一袋袋落叶",
        8,
        18,
        category=CATEGORY_CROSS_DAY,
        finite=_FiniteSpec(
            identity="nearby_street_leaf_cleanup_20261030",
            starts_on=date(2026, 10, 30),
            ends_on=date(2026, 10, 31),
            end_reason="落叶清运完成，街道恢复",
            phases=(
                _FinitePhase(
                    date(2026, 10, 30), 8, 18, "街道边堆着一袋袋落叶，还没人收走"
                ),
                _FinitePhase(
                    date(2026, 10, 31), 7, 16, "清运车来了，落叶袋被搬上车"
                ),
            ),
        ),
    ),
    _Template(
        "park_event_stage_setup",
        "park",
        "公园空地上开始搭周末活动用的小棚子",
        9,
        19,
        category=CATEGORY_CROSS_DAY,
        finite=_FiniteSpec(
            identity="park_event_stage_setup_20261031",
            starts_on=date(2026, 10, 31),
            ends_on=date(2026, 11, 1),
            end_reason="活动结束，棚子拆走",
            phases=(
                _FinitePhase(
                    date(2026, 10, 31), 9, 19, "公园空地上开始搭一个周末活动用的小棚子"
                ),
                _FinitePhase(
                    date(2026, 11, 1), 8, 20, "小棚子搭好了，有人在往里搬折叠椅"
                ),
            ),
        ),
    ),
)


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
        raise AmbientWorldEventError("ambient event is not bounded JSON") from exc


def _truthy(value: Any) -> bool:
    return str(value or "").strip().lower() in {"1", "true", "yes", "on"}


def feature_enabled(environment: Optional[Mapping[str, str]] = None) -> bool:
    return _truthy((environment or os.environ).get(FEATURE_ENV))


def _require_date(value: Any) -> date:
    if isinstance(value, datetime) or not isinstance(value, date):
        raise AmbientWorldEventError("local_date must be a date")
    return value


def _zone(timezone_name: str) -> tzinfo:
    if not isinstance(timezone_name, str) or not timezone_name.strip():
        raise AmbientWorldEventError("timezone_name is invalid")
    # 业务日界共享解析（偏移拼写与 IANA 名都接受）；未知拼写仍然 fail closed。
    zone = _bdk.resolve_zone(timezone_name.strip())
    if zone is None:
        raise AmbientWorldEventError("timezone_name is invalid")
    return zone


def _bounded_summary(value: Any) -> str:
    if not isinstance(value, str):
        raise AmbientWorldEventError("event summary must be text")
    result = value.strip()
    if not result or len(result) > MAX_SUMMARY_LENGTH:
        raise AmbientWorldEventError("event summary is outside its bound")
    return result


def _bounded_audible(value: Any) -> Any:
    """Author-declared audible projection: bool or bounded explicit text."""

    if value is None or isinstance(value, bool):
        return value
    if not isinstance(value, str):
        raise AmbientWorldEventError("event audible projection is invalid")
    result = value.strip()
    if not result or len(result) > MAX_SUMMARY_LENGTH:
        raise AmbientWorldEventError("event audible projection is outside its bound")
    return result


def _boundary(local_date: date, hour: int, zone: tzinfo) -> datetime:
    if hour == 24:
        local_date = local_date + timedelta(days=1)
        hour = 0
    if not isinstance(hour, int) or not 0 <= hour <= 23:
        raise AmbientWorldEventError("event boundary is invalid")
    return datetime.combine(local_date, time(hour=hour), tzinfo=zone)


def _build_event(
    template: _Template,
    local_date: date,
    zone: tzinfo,
    environment: Optional[Mapping[str, str]] = None,
) -> dict[str, Any]:
    valid_from = _boundary(local_date, template.start_hour, zone)
    valid_until = _boundary(local_date, template.end_hour, zone)
    event = {
        "event_id": f"ambient-{local_date.isoformat()}-{template.event_type}",
        "world_id": wrd.active_world(environment).world_id,
        "local_date": local_date.isoformat(),
        "location_id": template.location_id,
        "event_type": template.event_type,
        "payload": {"summary": template.summary},
        "valid_from": valid_from.isoformat(timespec="seconds"),
        "valid_until": valid_until.isoformat(timespec="seconds"),
        "provenance": "world_local_day_deterministic_v1",
    }
    return _validate_event(event, zone, environment)


def _finite_phase_for_day(
    template: _Template, day: date
) -> Optional[_FinitePhase]:
    """有限跨天模板在 ``day`` 的阶段；不在起止范围内或当天无阶段返回 None。"""

    spec = template.finite
    if spec is None:
        return None
    if day < spec.starts_on or day > spec.ends_on:
        return None
    for phase in spec.phases:
        if phase.local_date == day:
            return phase
    return None


def _build_finite_event(
    template: _Template,
    local_date: date,
    phase: _FinitePhase,
    zone: tzinfo,
    environment: Optional[Mapping[str, str]] = None,
) -> dict[str, Any]:
    """有限跨天阶段事件：身份由世界包作者固定，窗口与叙述用当天阶段。

    同一事件在起止范围内相邻日期生成同一个 ``event_id``；期限结束后不再生成，
    不会按观察日或进程启动日滚动出新身份。
    """

    spec = template.finite
    if spec is None:
        raise AmbientWorldEventError("finite event template is missing its spec")
    valid_from = _boundary(local_date, phase.start_hour, zone)
    valid_until = _boundary(local_date, phase.end_hour, zone)
    event = {
        "event_id": f"ambient-finite-{spec.identity}",
        "world_id": wrd.active_world(environment).world_id,
        "local_date": local_date.isoformat(),
        "location_id": template.location_id,
        "event_type": template.event_type,
        "payload": {"summary": phase.summary},
        "valid_from": valid_from.isoformat(timespec="seconds"),
        "valid_until": valid_until.isoformat(timespec="seconds"),
        "provenance": FINITE_PROVENANCE,
    }
    return _validate_event(event, zone, environment)


def _validate_event(
    event: Mapping[str, Any],
    zone: tzinfo,
    environment: Optional[Mapping[str, str]] = None,
) -> dict[str, Any]:
    world = wrd.active_world(environment)
    if not isinstance(event, Mapping) or set(event) != _EVENT_FIELDS:
        raise AmbientWorldEventError("ambient event has an invalid schema")
    if not isinstance(event["event_id"], str) or not event["event_id"].strip():
        raise AmbientWorldEventError("event_id is invalid")
    if event["world_id"] != world.world_id:
        raise AmbientWorldEventError("ambient event world mismatch")
    try:
        parsed_date = date.fromisoformat(event["local_date"])
    except (TypeError, ValueError) as exc:
        raise AmbientWorldEventError("local_date is invalid") from exc
    if event["location_id"] not in world.known_location_ids:
        raise AmbientWorldEventError("ambient event location is invalid")
    if not isinstance(event["event_type"], str) or not event["event_type"].strip():
        raise AmbientWorldEventError("event_type is invalid")
    payload = event["payload"]
    if not isinstance(payload, Mapping) or set(payload) != {"summary"}:
        raise AmbientWorldEventError("ambient payload is not bounded factual data")
    _bounded_summary(payload["summary"])
    if not isinstance(event["provenance"], str) or not event["provenance"].strip():
        raise AmbientWorldEventError("provenance is invalid")
    try:
        valid_from = datetime.fromisoformat(event["valid_from"])
        valid_until = datetime.fromisoformat(event["valid_until"])
    except (TypeError, ValueError) as exc:
        raise AmbientWorldEventError("event validity window is invalid") from exc
    if (
        valid_from.tzinfo is None
        or valid_from.utcoffset() is None
        or valid_until.tzinfo is None
        or valid_until.utcoffset() is None
        or valid_from >= valid_until
        or valid_from.astimezone(zone).date() != parsed_date
        or valid_until.astimezone(zone).date()
        not in {parsed_date, parsed_date + timedelta(days=1)}
    ):
        raise AmbientWorldEventError("event validity window is inconsistent")
    if _FORBIDDEN_FIELDS.intersection(event) or _FORBIDDEN_FIELDS.intersection(payload):
        raise AmbientWorldEventError("ambient event contains a forbidden authority field")
    return _copy_json(dict(event))


def _finite_from_mapping(raw: Any) -> _FiniteSpec:
    if not isinstance(raw, Mapping) or set(raw) != {
        "identity",
        "starts_on",
        "ends_on",
        "end_reason",
        "phases",
    }:
        raise AmbientWorldEventError("finite event spec has an invalid schema")
    identity = raw["identity"]
    if not isinstance(identity, str) or not _FINITE_IDENTITY_RE.fullmatch(identity):
        raise AmbientWorldEventError("finite event identity is invalid")
    try:
        starts_on = date.fromisoformat(raw["starts_on"])
        ends_on = date.fromisoformat(raw["ends_on"])
    except (TypeError, ValueError) as exc:
        raise AmbientWorldEventError("finite event date range is invalid") from exc
    if isinstance(raw["starts_on"], datetime) or isinstance(raw["ends_on"], datetime):
        raise AmbientWorldEventError("finite event date range is invalid")
    if starts_on > ends_on:
        raise AmbientWorldEventError("finite event date range is reversed")
    end_reason = raw["end_reason"]
    if not isinstance(end_reason, str):
        raise AmbientWorldEventError("finite event end_reason is invalid")
    end_reason = end_reason.strip()
    if not end_reason or len(end_reason) > 120:
        raise AmbientWorldEventError("finite event end_reason is outside its bound")
    phases_raw = raw["phases"]
    if not isinstance(phases_raw, (list, tuple)) or not phases_raw:
        raise AmbientWorldEventError("finite event phases are required")
    phases: list[_FinitePhase] = []
    previous: Optional[date] = None
    for item in phases_raw:
        required = {"local_date", "start_hour", "end_hour", "summary"}
        if (
            not isinstance(item, Mapping)
            or not required.issubset(item)
            or set(item) - required - {"audible"}
        ):
            raise AmbientWorldEventError("finite event phase has an invalid schema")
        try:
            local_date = date.fromisoformat(item["local_date"])
        except (TypeError, ValueError) as exc:
            raise AmbientWorldEventError("finite event phase date is invalid") from exc
        if isinstance(item["local_date"], datetime) or not (
            starts_on <= local_date <= ends_on
        ):
            raise AmbientWorldEventError("finite event phase date is outside its range")
        if previous is not None and local_date <= previous:
            raise AmbientWorldEventError("finite event phases are not strictly ordered")
        previous = local_date
        start_hour = item["start_hour"]
        end_hour = item["end_hour"]
        if not isinstance(start_hour, int) or not 0 <= start_hour <= 24:
            raise AmbientWorldEventError("finite event phase start_hour is invalid")
        if not isinstance(end_hour, int) or not 0 <= end_hour <= 24:
            raise AmbientWorldEventError("finite event phase end_hour is invalid")
        if start_hour == end_hour:
            raise AmbientWorldEventError("finite event phase window is empty")
        phases.append(
            _FinitePhase(
                local_date=local_date,
                start_hour=start_hour,
                end_hour=end_hour,
                summary=_bounded_summary(item["summary"]),
                audible=_bounded_audible(item.get("audible")),
            )
        )
    return _FiniteSpec(
        identity=identity,
        starts_on=starts_on,
        ends_on=ends_on,
        end_reason=end_reason,
        phases=tuple(phases),
    )


def _template_from_mapping(item: Mapping[str, Any]) -> _Template:
    if not isinstance(item, Mapping):
        raise AmbientWorldEventError("ambient template is invalid")
    category = item.get("category", CATEGORY_DAILY)
    if category not in _TEMPLATE_CATEGORIES:
        raise AmbientWorldEventError("ambient template category is invalid")
    kind = item.get("kind")
    finite_raw = item.get("finite")
    finite: Optional[_FiniteSpec] = None
    if kind is None:
        # v1 包（五字段）与内建单日模板：没有显式类型，也不允许跨天字段，
        # 不把普通模板隐式解释成有限事件。
        if finite_raw is not None:
            raise AmbientWorldEventError("ambient finite spec requires an explicit kind")
        if category == CATEGORY_CROSS_DAY:
            raise AmbientWorldEventError("cross_day ambient template requires a finite spec")
    elif kind == "single_day":
        if finite_raw is not None:
            raise AmbientWorldEventError("single_day ambient template cannot carry a finite spec")
        if category == CATEGORY_CROSS_DAY:
            raise AmbientWorldEventError("single_day ambient template cannot be cross_day")
    elif kind == "finite":
        if item.get("category", CATEGORY_CROSS_DAY) != CATEGORY_CROSS_DAY:
            raise AmbientWorldEventError("finite ambient template requires cross_day category")
        category = CATEGORY_CROSS_DAY
        finite = _finite_from_mapping(finite_raw)
    else:
        raise AmbientWorldEventError("ambient template kind is invalid")
    start_hour = item.get("start_hour")
    end_hour = item.get("end_hour")
    if finite is not None:
        # v2 包只声明阶段窗口；目录默认窗口取第一阶段（内建映射可显式覆盖）。
        start_hour = finite.phases[0].start_hour if start_hour is None else start_hour
        end_hour = finite.phases[0].end_hour if end_hour is None else end_hour
    elif start_hour is None or end_hour is None:
        raise AmbientWorldEventError("ambient template window is missing")
    return _Template(
        event_type=item["event_type"],
        location_id=item["location_id"],
        summary=item["summary"],
        start_hour=start_hour,
        end_hour=end_hour,
        category=category,
        finite=finite,
        audible=_bounded_audible(item.get("audible")),
    )


def _active_templates(
    environment: Optional[Mapping[str, str]] = None,
) -> tuple[_Template, ...]:
    """活动世界的环境事件模板（未配置世界包时即汐见市 _TEMPLATES）。"""
    world = wrd.active_world(environment)
    return tuple(_template_from_mapping(item) for item in world.ambient_templates)


#: 支持作者可听声明的世界包格式。旧 v1 包继续按既有读法保读，不强制升级。
AUDIBLE_DECLARATION_SCHEMA = "worldgen.ambient.v2"


def audible_declaration_capable(
    environment: Optional[Mapping[str, str]] = None,
) -> bool:
    """Whether the active world package opted into explicit audible declarations."""

    try:
        world = wrd.active_world(environment)
    except Exception:
        return False
    return getattr(world, "ambient_schema_version", None) == AUDIBLE_DECLARATION_SCHEMA


def declared_audible_projection(
    event: Mapping[str, Any],
    *,
    environment: Optional[Mapping[str, str]] = None,
) -> Optional[dict[str, Any]]:
    """Author-declared audible projection for one materialized ambient event.

    ``None`` means the author made no declaration; readers must not treat the
    whole summary as through-wall audible in that case.  Otherwise returns
    ``{"audible": False}`` for an explicitly silent fact, or
    ``{"audible": True, "summary": "<text>"}`` for an audible one.  This is a
    structured lookup by ``event_type`` / phase date -- never a guess from the
    free-text summary.
    """

    event_type = str(event.get("event_type") or "").strip()
    if not event_type:
        return None
    try:
        templates = _active_templates(environment)
    except Exception:
        return None
    for template in templates:
        if template.event_type != event_type:
            continue
        declared = template.audible
        if template.finite is not None:
            day_text = str(event.get("local_date") or "").strip()
            for phase in template.finite.phases:
                if phase.local_date.isoformat() != day_text:
                    continue
                declared = phase.audible if phase.audible is not None else template.audible
                break
            else:
                return None
        if declared is None:
            return None
        if declared is False:
            return {"audible": False}
        if declared is True:
            summary = event.get("payload")
            text = (
                _bounded_summary(summary.get("summary"))
                if isinstance(summary, Mapping)
                else ""
            )
            return {"audible": True, "summary": text}
        return {"audible": True, "summary": _bounded_summary(declared)}
    return None


#: Where a followable sound's text came from.  A caller may treat this as a *reason* to
#: walk toward the place, never as an action grant.
FOLLOWABLE_SOUND_SOURCE = "world_ambient_events.followable_sound_source"


def followable_sound_source(
    event: Mapping[str, Any],
    *,
    environment: Optional[Mapping[str, str]] = None,
) -> Optional[dict[str, Any]]:
    """The bounded, author-declared audible fact one ambient event really contributes.

    This is the read-only projection for callers that may treat a sound as a *reason* to
    walk toward the place that produced it.  It returns ``None`` when the author made no
    ``audible`` declaration -- the v2 "邻处传来无法分辨内容的环境声" fallback is the lack
    of a specific source, not a followable one -- when the event is explicitly silent, or
    when the declared text is empty.  Audibility is never guessed from the summary, and
    nothing here writes, ranks, scores or authorizes an action.
    """

    declared = declared_audible_projection(event, environment=environment)
    if not isinstance(declared, Mapping) or declared.get("audible") is not True:
        return None
    text = str(declared.get("summary") or "").strip()
    if not text:
        return None
    return {
        "event_id": str(event.get("event_id") or "").strip() or None,
        "event_type": str(event.get("event_type") or "").strip() or None,
        "location_id": str(event.get("location_id") or "").strip() or None,
        "summary": _bounded_summary(text),
        "valid_from": str(event.get("valid_from") or "").strip() or None,
        "valid_until": str(event.get("valid_until") or "").strip() or None,
        "source": FOLLOWABLE_SOUND_SOURCE,
        "action_grant": False,
    }


_RAIN_SOUND_TOKENS: tuple[str, ...] = (
    "雨声",
    "雨点",
    "雨帘",
    "积水",
    "细雨",
    "暴雨",
    "落雨",
)
_RAINY_WEATHERS: frozenset[str] = frozenset(
    {
        "drizzle",
        "rain",
        "shower",
        "heavy_rain",
        "humid_plum_rain",
        "storm",
        "thunder_blackout",
        "sea_gale",
    }
)
_CLEAR_WINDOW_SOUNDS: tuple[str, ...] = (
    "窗外风声清缓，远处偶有街巷轻响",
    "窗外日光清亮，微风拂过檐角和树梢",
    "窗外天色晴朗，巷口传来几声轻缓鸟鸣",
)
_CLOUDY_WINDOW_SOUNDS: tuple[str, ...] = (
    "窗外云色平缓，微风贴着屋檐轻轻拂过",
    "窗外安静偏阴，偶有远处巷口的轻缓脚步声",
)
_WINDY_WINDOW_SOUNDS: tuple[str, ...] = (
    "窗外风声一阵阵掠过屋檐，树叶沙沙作响",
    "窗外起了些风，玻璃窗框轻轻响了一声",
)
_SNOW_WINDOW_SOUNDS: tuple[str, ...] = (
    "窗外安静沉实，远处杂音都被寒意压低了些",
)
_RAIN_WINDOW_SOUNDS: tuple[str, ...] = (
    "窗外雨声变大",
)


def _has_rain_sound(summary: str) -> bool:
    return any(tok in summary for tok in _RAIN_SOUND_TOKENS)


def _weather_appropriate_window_sound(day: date, weather: str) -> str:
    low = str(weather or "").strip().lower()
    if low in _RAINY_WEATHERS:
        return _RAIN_WINDOW_SOUNDS[day.toordinal() % len(_RAIN_WINDOW_SOUNDS)]
    if low in {"windy", "breezy_cool"}:
        return _WINDY_WINDOW_SOUNDS[day.toordinal() % len(_WINDY_WINDOW_SOUNDS)]
    if low in {"cloudy", "overcast", "fog", "coastal_mist"}:
        return _CLOUDY_WINDOW_SOUNDS[day.toordinal() % len(_CLOUDY_WINDOW_SOUNDS)]
    if low == "snow":
        return _SNOW_WINDOW_SOUNDS[day.toordinal() % len(_SNOW_WINDOW_SOUNDS)]
    return _CLEAR_WINDOW_SOUNDS[day.toordinal() % len(_CLEAR_WINDOW_SOUNDS)]


def _candidate_day_roots_zero_write(
    day_root: Optional[Path | str] = None,
    environment: Optional[Mapping[str, str]] = None,
) -> list[Path]:
    """Discover candidate instance roots strictly read-only without touching disk."""
    candidates: list[Path] = []
    if day_root is not None and str(day_root).strip():
        candidates.append(Path(day_root))

    env_map = environment if environment is not None else os.environ
    for env_key in ("CHIYO_DAY_ROOT", "CHIYO_INSTANCE_ROOT", "NYAIRO_DAY_ROOT"):
        env_val = str(env_map.get(env_key) or "").strip()
        if env_val:
            candidates.append(Path(env_val))

    try:
        frame = sys._getframe(2)
        depth = 0
        while frame is not None and depth < 8:
            loc = frame.f_locals
            for key in ("day_root", "hermes_home"):
                val = loc.get(key)
                if isinstance(val, (str, Path)) and str(val).strip():
                    candidates.append(Path(val))
            caller_self = loc.get("self")
            if caller_self is not None and (
                hasattr(caller_self, "world_home") or hasattr(caller_self, "environment")
            ):
                for attr in ("root", "world_home"):
                    val = getattr(caller_self, attr, None)
                    if isinstance(val, (str, Path)) and str(val).strip():
                        candidates.append(Path(val))
            frame = frame.f_back
            depth += 1
    except Exception:
        pass

    deduped: list[Path] = []
    seen: set[str] = set()
    for base in candidates:
        for probe in (base, base.parent, base.parent.parent):
            key = str(probe)
            if key and key not in seen:
                seen.add(key)
                deduped.append(probe)
    return deduped


def _resolve_live_weather_zero_write(
    *,
    weather: Optional[str] = None,
    day_root: Optional[Path | str] = None,
    environment: Optional[Mapping[str, str]] = None,
) -> Optional[str]:
    """Read live weather explicitly or zero-write from ``v04_neighborhood_state.json``."""
    if isinstance(weather, str) and weather.strip():
        return weather.strip().lower()
    for root in _candidate_day_roots_zero_write(day_root=day_root, environment=environment):
        state_file = root / "world" / "v04_neighborhood_state.json"
        try:
            if state_file.is_symlink() or not state_file.is_file():
                continue
            doc = json.loads(state_file.read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError):
            continue
        if not isinstance(doc, Mapping):
            continue
        env_blk = doc.get("environment")
        if isinstance(env_blk, Mapping):
            raw_w = env_blk.get("weather")
            if isinstance(raw_w, str) and raw_w.strip():
                return raw_w.strip().lower()
    return None


def _apply_weather_to_templates(
    day: date,
    templates: tuple[_Template, ...],
    live_weather: Optional[str],
) -> tuple[_Template, ...]:
    """Filter or adapt rain-sound templates to stay coherent with live weather."""
    if not live_weather:
        return templates
    is_rainy = live_weather in _RAINY_WEATHERS
    adapted: list[_Template] = []
    for template in templates:
        if template.finite is not None:
            adapted.append(template)
            continue
        if template.event_type == "home_window_sound":
            if is_rainy:
                summary = (
                    template.summary
                    if _has_rain_sound(template.summary)
                    else _weather_appropriate_window_sound(day, live_weather)
                )
            else:
                summary = (
                    _weather_appropriate_window_sound(day, live_weather)
                    if _has_rain_sound(template.summary) or template.summary == _CLEAR_WINDOW_SOUNDS[0]
                    else template.summary
                )
            adapted.append(
                _Template(
                    event_type=template.event_type,
                    location_id=template.location_id,
                    summary=summary,
                    start_hour=template.start_hour,
                    end_hour=template.end_hour,
                    category=template.category,
                    finite=template.finite,
                    audible=template.audible,
                )
            )
            continue
        if not is_rainy and _has_rain_sound(template.summary):
            continue
        adapted.append(template)
    return tuple(adapted) if adapted else templates


def _resolve_zone_for_call(
    timezone_name: str,
    *,
    environment: Optional[Mapping[str, str]] = None,
    day_root: Optional[Path | str] = None,
) -> tzinfo:
    """Resolve explicit timezone or default instance +08:00 business timezone."""
    if timezone_name != WORLD_TIMEZONE:
        return _zone(timezone_name)
    if isinstance(environment, Mapping):
        for env_key in _bdk.ENV_KEYS:
            raw_tz = environment.get(env_key)
            if isinstance(raw_tz, str) and raw_tz.strip():
                parsed = _bdk.resolve_zone(raw_tz.strip())
                if parsed is not None:
                    return parsed
    if day_root is not None:
        policy_tz = _bdk.resolve_default_business_tz(Path(day_root))
        if policy_tz is not None:
            return policy_tz
    return _zone(WORLD_TIMEZONE)


def align_local_time(
    now: datetime,
    *,
    timezone_name: str = WORLD_TIMEZONE,
    environment: Optional[Mapping[str, str]] = None,
    day_root: Optional[Path | str] = None,
) -> str:
    """Format an aware timestamp in the resolved world/instance timezone (default ``+08:00``)."""
    if not isinstance(now, datetime) or now.tzinfo is None or now.utcoffset() is None:
        raise AmbientWorldEventError("now must be timezone-aware")
    zone = _resolve_zone_for_call(timezone_name, environment=environment, day_root=day_root)
    return now.astimezone(zone).isoformat(timespec="seconds")


def _select_events(
    day: date,
    templates: tuple[_Template, ...],
    zone: tzinfo,
    environment: Optional[Mapping[str, str]] = None,
    *,
    live_weather: Optional[str] = None,
) -> list[dict[str, Any]]:
    """按既有每日上限选事件：跨天阶段优先占位，其余给单日轮转。"""

    coherent_templates = _apply_weather_to_templates(day, templates, live_weather)
    cross_events: list[dict[str, Any]] = []
    daily_templates: list[_Template] = []
    for template in coherent_templates:
        if template.finite is None:
            daily_templates.append(template)
            continue
        phase = _finite_phase_for_day(template, day)
        if phase is None:
            continue
        cross_events.append(
            _build_finite_event(template, day, phase, zone, environment)
        )
    remaining = MAX_EVENTS_PER_DAY - len(cross_events)
    selected: list[_Template] = []
    if remaining > 0 and daily_templates:
        start = day.toordinal() % len(daily_templates)
        selected = [
            daily_templates[(start + offset) % len(daily_templates)]
            for offset in range(min(remaining, len(daily_templates)))
        ]
    events = cross_events + [
        _build_event(template, day, zone, environment) for template in selected
    ]
    return events[:MAX_EVENTS_PER_DAY]


def materialize_ambient_events(
    local_date: date,
    *,
    timezone_name: str = WORLD_TIMEZONE,
    allowed_location_ids: Optional[Iterable[str]] = None,
    environment: Optional[Mapping[str, str]] = None,
    weather: Optional[str] = None,
    day_root: Optional[Path | str] = None,
) -> list[dict[str, Any]]:
    """Derive the stable bounded event set for one World-local calendar day."""

    day = _require_date(local_date)
    zone = _resolve_zone_for_call(timezone_name, environment=environment, day_root=day_root)
    templates = _active_templates(environment)
    known = wrd.active_world(environment).known_location_ids
    allowed = known if allowed_location_ids is None else set(allowed_location_ids)
    if not known.issubset(allowed):
        raise AmbientWorldEventError("ambient template location catalog is incomplete")
    live_weather = _resolve_live_weather_zero_write(
        weather=weather, day_root=day_root, environment=environment
    )
    events = _select_events(
        day, templates, zone, environment, live_weather=live_weather
    )
    if len(events) > MAX_EVENTS_PER_DAY:
        raise AmbientWorldEventError("daily ambient event bound exceeded")
    return _copy_json(events)


def active_ambient_events(
    local_date: date,
    now: datetime,
    *,
    timezone_name: str = WORLD_TIMEZONE,
    allowed_location_ids: Optional[Iterable[str]] = None,
    relevant_location_ids: Optional[Iterable[str]] = None,
    environment: Optional[Mapping[str, str]] = None,
    weather: Optional[str] = None,
    day_root: Optional[Path | str] = None,
) -> list[dict[str, Any]]:
    """Return only current, location-relevant facts for one local day."""

    day = _require_date(local_date)
    if not isinstance(now, datetime) or now.tzinfo is None or now.utcoffset() is None:
        raise AmbientWorldEventError("now must be timezone-aware")
    zone = _resolve_zone_for_call(timezone_name, environment=environment, day_root=day_root)
    local_now = now.astimezone(zone)
    if local_now.date() != day:
        return []
    known = wrd.active_world(environment).known_location_ids
    relevant = None
    if relevant_location_ids is not None:
        if isinstance(relevant_location_ids, (str, bytes)):
            raise AmbientWorldEventError("relevant_location_ids must be an iterable")
        relevant = set(relevant_location_ids)
        if not relevant.issubset(known):
            raise AmbientWorldEventError("relevant location is invalid")
    result: list[dict[str, Any]] = []
    for event in materialize_ambient_events(
        day,
        timezone_name=timezone_name,
        allowed_location_ids=allowed_location_ids,
        environment=environment,
        weather=weather,
        day_root=day_root,
    ):
        if relevant is not None and event["location_id"] not in relevant:
            continue
        valid_from = datetime.fromisoformat(event["valid_from"])
        valid_until = datetime.fromisoformat(event["valid_until"])
        if valid_from <= local_now < valid_until:
            result.append(event)
    return _copy_json(result)


def ambient_template_catalog(
    environment: Optional[Mapping[str, str]] = None,
) -> dict[str, Any]:
    """活动世界的有效模板目录（元信息，不参与事件投影字段）。

    这是给测试与工程目录使用的只读视图：条目数、三类计数、有限跨天事件
    的固定身份/起止/阶段/结束原因。它不是事件实例，不产生候选，也不授予
    动作许可。
    """

    world = wrd.active_world(environment)
    templates = _active_templates(environment)
    counts = {CATEGORY_DAILY: 0, CATEGORY_CHANGING: 0, CATEGORY_CROSS_DAY: 0}
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for template in templates:
        if template.event_type in seen:
            raise AmbientWorldEventError("ambient template event_type is duplicated")
        seen.add(template.event_type)
        counts[template.category] += 1
        finite = template.finite
        rows.append(
            {
                "event_type": template.event_type,
                "category": template.category,
                "location_id": template.location_id,
                "summary": template.summary,
                "start_hour": template.start_hour,
                "end_hour": template.end_hour,
                "cross_day": finite is not None,
                "finite": finite is not None,
                "identity": finite.identity if finite else None,
                "starts_on": finite.starts_on.isoformat() if finite else None,
                "ends_on": finite.ends_on.isoformat() if finite else None,
                "end_reason": finite.end_reason if finite else None,
                "audible": template.audible,
                "phases": [
                    {
                        "local_date": phase.local_date.isoformat(),
                        "start_hour": phase.start_hour,
                        "end_hour": phase.end_hour,
                        "summary": phase.summary,
                        "audible": phase.audible,
                    }
                    for phase in (finite.phases if finite else ())
                ],
            }
        )
    return {
        "world_id": world.world_id,
        "total": len(templates),
        "unique_total": len(seen),
        "categories": counts,
        "cross_day_supported": counts[CATEGORY_CROSS_DAY] > 0,
        "max_events_per_day": MAX_EVENTS_PER_DAY,
        "templates": rows,
    }


__all__ = [
    "AmbientWorldEventError",
    "AUDIBLE_DECLARATION_SCHEMA",
    "CATEGORY_CHANGING",
    "CATEGORY_CROSS_DAY",
    "CATEGORY_DAILY",
    "FEATURE_ENV",
    "FINITE_PROVENANCE",
    "KNOWN_LOCATION_IDS",
    "MAX_EVENTS_PER_DAY",
    "SCHEMA_VERSION",
    "WORLD_ID",
    "WORLD_TIMEZONE",
    "active_ambient_events",
    "align_local_time",
    "audible_declaration_capable",
    "ambient_template_catalog",
    "declared_audible_projection",
    "feature_enabled",
    "followable_sound_source",
    "FOLLOWABLE_SOUND_SOURCE",
    "materialize_ambient_events",
]
