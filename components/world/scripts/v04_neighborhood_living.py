#!/usr/bin/env python3
"""v0.4 街区院子、分段干燥、耐受盆栽、有过程出行、纸布手作守恒与旧书店公共生活领域引擎。

对标规划章节：第 38–43、45、46 章及第 47 章做减法原则。
单一确定性状态文件：``<day_root>/world/v04_neighborhood_state.json``。

核心不变式：
1. 纯读投影（``project_v04_neighborhood``）与无状态文件时的 ``advance_v04_neighborhood_processes``
   100% 零磁盘写入（零 mkdir、零临时文件、零 mtime 变化）。
2. 状态落盘采用 ``0600`` 权限同目录临时文件 + ``fsync`` + ``os.replace`` 原子替换；
   拒绝符号链接（``503 STATE_SYMLINK_REFUSED``），损坏 JSON 失败关闭报错（``503 STATE_CORRUPTED``）。
3. 100% 纯标准库确定性运算，零随机数，零付费模型调用（``llm_calls == 0``），
   开源角色包中性默认（回退为 ``"TA"``）。
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import sys
import tempfile
from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

try:  # ``components/life/scripts`` is on sys.path in tests and the life service
    from state_tx_guard import (  # type: ignore[import-not-found]
        reconcile_evicted_or_active_op,
        stamp_receipt,
        state_file_lock,
        trim_receipts_by_op_seq,
    )
except ImportError:  # pragma: no cover - world service bootstrap
    _LIFE_SCRIPTS = Path(__file__).resolve().parents[2] / "life" / "scripts"
    if str(_LIFE_SCRIPTS) not in sys.path:
        sys.path.insert(0, str(_LIFE_SCRIPTS))
    from state_tx_guard import (  # type: ignore[import-not-found,no-redef]
        reconcile_evicted_or_active_op,
        stamp_receipt,
        state_file_lock,
        trim_receipts_by_op_seq,
    )

try:
    from components.world.scripts import v05_season_solar_pulse as _season_solar_pulse
except ImportError:  # pragma: no cover - flat script import fallback
    _WORLD_SCRIPTS_SELF = Path(__file__).resolve().parent
    if str(_WORLD_SCRIPTS_SELF) not in sys.path:
        sys.path.insert(0, str(_WORLD_SCRIPTS_SELF))
    import v05_season_solar_pulse as _season_solar_pulse  # type: ignore[no-redef]

try:
    from components.world.scripts import instance_paths as _instance_paths
except ImportError:  # pragma: no cover - flat script import fallback
    _WORLD_SCRIPTS_SELF = Path(__file__).resolve().parent
    if str(_WORLD_SCRIPTS_SELF) not in sys.path:
        sys.path.insert(0, str(_WORLD_SCRIPTS_SELF))
    import instance_paths as _instance_paths  # type: ignore[no-redef]

ENGINE_SCHEMA = "world.v04.neighborhood_living.v1"
STATE_SCHEMA_VERSION = 1
STATE_DIRNAME = "world"
STATE_FILENAME = "v04_neighborhood_state.json"

DEFAULT_TZ = timezone(timedelta(hours=8))

# ---------------------------------------------------------------------------
# Batch A: Three-Ring Topology, Weather/Drying & Tolerant Potted Plant
# ---------------------------------------------------------------------------

WEATHER_KINDS: tuple[str, ...] = ("clear", "drizzle", "rain")
AIRFLOW_KINDS: tuple[str, ...] = ("weak", "medium", "strong")
SEASON_KINDS: tuple[str, ...] = ("spring", "summer", "autumn", "winter")
SHELTER_KINDS: tuple[str, ...] = ("indoor", "sheltered", "open_air")

BOOKSTORE_OPEN_START_MIN = 10 * 60  # 10:00
BOOKSTORE_OPEN_END_MIN = 19 * 60    # 19:00

# v3.0 Ch.02 Threshold Manifestation Contract: one-time physical states a slow
# variable leaves on a POI (e.g. "旧书店门上贴出转让告示").  Written only through
# ``record_poi_physical_state`` (owner submission mode, receipted & idempotent).
PERCEPTION_TIERS: tuple[str, ...] = ("distant", "mid", "near", "interactive")
MAX_POI_PHYSICAL_STATES = 32

PLACES_BLUEPRINT: tuple[dict[str, Any], ...] = (
    {
        "place_id": "home",
        "name": "家 · 起居与暂放台",
        "ring": "home",
        "shelter": "indoor",
        "supports": ["home_desk", "home_staging_table", "home_rack"],
        "open_window": None,
        "initial_knowledge_status": "visited",
        "clue_note": None,
    },
    {
        "place_id": "porch",
        "name": "家门口 · 有檐门廊与归还箱/留言板",
        "ring": "doorstep",
        "shelter": "sheltered",
        "supports": ["porch_hook", "porch_return_box", "porch_message_board"],
        "open_window": None,
        "initial_knowledge_status": "visited",
        "clue_note": None,
    },
    {
        "place_id": "yard",
        "name": "家门口 · 露天小院、晾晒绳与木长椅",
        "ring": "doorstep",
        "shelter": "open_air",
        "supports": ["yard_line", "yard_bench"],
        "open_window": None,
        "initial_knowledge_status": "visited",
        "clue_note": None,
    },
    {
        "place_id": "street_corner",
        "name": "步行街区 · 坡道街角与共享架/公共告示栏",
        "ring": "neighborhood",
        "shelter": "open_air",
        "supports": ["shared_shelf", "public_notice_board"],
        "open_window": None,
        "initial_knowledge_status": "visited",
        "clue_note": None,
    },
    {
        "place_id": "bookstore",
        "name": "步行街区 · 街角旧书店",
        "ring": "neighborhood",
        "shelter": "indoor",
        "supports": [
            "bookstore_shelf",
            "bookstore_counter",
            "bookstore_display_board",
            "bookstore_return_box",
        ],
        "open_window": "10:00-19:00",
        "initial_knowledge_status": "told_clue",
        "clue_note": "听说坡道街角往石桥方向有一家营业到傍晚的街角旧书店。",
    },
    {
        "place_id": "riverside",
        "name": "步行街区 · 河边长椅步道",
        "ring": "neighborhood",
        "shelter": "open_air",
        "supports": ["riverside_bench"],
        "open_window": None,
        "initial_knowledge_status": "unknown",
        "clue_note": None,
    },
)

PLACES_BY_ID: dict[str, dict[str, Any]] = {
    row["place_id"]: copy.deepcopy(row) for row in PLACES_BLUEPRINT
}

#: Physical support definitions.  ``capacity`` is optional: absent means the
#: support has no declared physical bound (existing worlds keep unlimited
#: behaviour).  A declared positive integer is the maximum number of distinct
#: drying items that may occupy that support at the same time; the owner
#: enforces it on every placement, not per object id or label.
CLOTH_SUPPORTS: dict[str, dict[str, Any]] = {
    "home_rack": {"place_id": "home", "shelter": "indoor", "label": "室内晾衣架"},
    "porch_hook": {
        "place_id": "porch",
        "shelter": "sheltered",
        "label": "门廊檐下挂钩",
        "capacity": 1,
    },
    "yard_line": {"place_id": "yard", "shelter": "open_air", "label": "小院露天晾晒绳"},
    "hand_bag": {"place_id": "carried", "shelter": "enclosed_bag", "label": "随身帆布袋内"},
}

DRY_SLEEP_THRESHOLD = 5.0
DAMP_UPPER_THRESHOLD = 40.0

# Hourly moisture delta at medium airflow (negative = drying, positive = wetting by rain)
BASE_MOISTURE_RATE_PER_HOUR: dict[tuple[str, str], float] = {
    ("open_air", "clear"): -28.0,
    ("open_air", "drizzle"): 18.0,
    ("open_air", "rain"): 45.0,
    ("sheltered", "clear"): -18.0,
    ("sheltered", "drizzle"): -10.0,
    ("sheltered", "rain"): -6.0,
    ("indoor", "clear"): -12.0,
    ("indoor", "drizzle"): -9.0,
    ("indoor", "rain"): -7.5,
    ("enclosed_bag", "clear"): -1.5,
    ("enclosed_bag", "drizzle"): -1.2,
    ("enclosed_bag", "rain"): -1.0,
}

AIRFLOW_DRYING_MULTIPLIER: dict[str, float] = {
    "weak": 0.7,
    "medium": 1.0,
    "strong": 1.35,
}
AIRFLOW_WETTING_MULTIPLIER: dict[str, float] = {
    "weak": 0.9,
    "medium": 1.0,
    "strong": 1.15,
}

PLANT_ALLOWED_PLACES: frozenset[str] = frozenset({"home", "porch", "yard"})
PLANT_STAGES: tuple[str, ...] = (
    "seedling",
    "leafy",
    "thriving",
    "paused",
    "wilting_recoverable",
)

# ---------------------------------------------------------------------------
# Ch.41 §五 / Ch.39 §二: 家与院是同一处够得到的范围；浇花要么真浇到，要么明说够不到
# ---------------------------------------------------------------------------
#: 住处圈层：``home`` 与 ``doorstep`` 两个 ring 同属"家里这一处"（家 / 有檐门廊 / 露天
#: 小院）。这是世界数据里已有的约定——三处之间每段步行各 1 分钟、日常候选从不要求出门、
#: 晾晒收布巾也一直按"门廊一步之遥"处理。所以浇花不额外要求绕路；人在街区里才够不到。
HOUSEHOLD_CARE_RINGS: frozenset[str] = frozenset({"home", "doorstep"})

#: 声明式供水。默认世界只声明一项 **服务**（家里的自来水）：回执写明用了哪项服务，
#: 不伪造库存扣减。要换成有限水量时，在世界状态 ``water_supplies`` 里声明同名项并给
#: ``supply_kind="finite"`` + ``remaining_units``；结算只按实际交付量扣，同一
#: ``operation_key`` 重放不会再浇一次、也不会再扣一次。
WATER_SUPPLY_CATALOG: dict[str, dict[str, Any]] = {
    "home_tap": {
        "source_id": "home_tap",
        "label_cn": "家里的自来水",
        "supply_kind": "service",
        "rings": ("home", "doorstep"),
        "max_per_action": 100.0,
        "note_cn": "接一壶自来水浇下去就够，不用另外背水",
    },
}
DEFAULT_WATER_SOURCE_ID = "home_tap"
PLANT_WATER_DEFAULT_AMOUNT = 45.0

# ---------------------------------------------------------------------------
# Ch.41 §四/§五: Season daylight ecology, tolerant-plant milestones & seasonal market
# ---------------------------------------------------------------------------
# Every value below is a plain deterministic function of the world clock and the
# declared environment.  Zero randomness, zero model calls and zero writes when
# read through the projection: a legacy state file that never carried these keys
# still derives them in memory and is never rewritten by a plain GET.

# Sunlight window per season as ``(start_min, end_min)`` wall-clock minutes.
SEASON_SUNLIGHT_WINDOWS: dict[str, tuple[int, int]] = {
    "winter": (8 * 60, 16 * 60 + 30),
    "summer": (5 * 60 + 30, 19 * 60 + 30),
    "spring": (6 * 60 + 30, 18 * 60),
    "autumn": (6 * 60 + 30, 18 * 60),
}
SEASON_SUNLIGHT_LABELS: dict[str, str] = {
    "winter": "08:00-16:30",
    "summer": "05:30-19:30",
    "spring": "06:30-18:00",
    "autumn": "06:30-18:00",
}
SEASON_SUMMARY_CN: dict[str, str] = {
    "spring": "春日天亮得早，院里光线柔和，坐一会儿正合适。",
    "summer": "夏日白昼很长，傍晚院里有风，适合在外头多待。",
    "autumn": "秋日白昼收短，傍晚凉意渐起，靠窗更暖和些。",
    "winter": "冬日白昼很短，晒得到太阳的时间不多，靠窗更暖。",
}
WINTER_DORMANT_MOISTURE_RATE = 0.55
WINTER_DORMANT_GROWTH_RATE = 0.15
PLANT_LEAF_BASE_COUNT = 3
PLANT_LEAF_MAX_BONUS = 12
PLANT_LEAF_GROWTH_PER_LEAF = 24.0

# Street-corner seasonal markets: fixed calendar dates, missable by design.
FESTIVAL_BY_SEASON: dict[str, str] = {
    "spring": "春种子市",
    "summer": "夏纳凉夜市",
    "autumn": "秋晒叶市",
    "winter": "冬纸灯市",
}
FESTIVAL_EVENT_DAYS: tuple[int, ...] = (12, 24)
FESTIVAL_ACTIVE_START_HOUR = 10
FESTIVAL_ACTIVE_END_HOUR = 18
FESTIVAL_RESIDUAL_HOURS = 48
FESTIVAL_TRACE_ITEMS: tuple[str, ...] = (
    "街角檐下还没撤下的纸灯笼串",
    "巷口集市撤场后的旧木分类回收箱",
)

# ---------------------------------------------------------------------------
# Batch B: Routes & Process-Based Journey
# ---------------------------------------------------------------------------

ROUTES_CATALOG: dict[str, dict[str, Any]] = {
    "home_to_porch": {
        "route_id": "home_to_porch",
        "endpoints": ("home", "porch"),
        "duration_minutes": 1,
        "duration_seconds": 60,
        "sheltered": True,
        "label": "玄关至有檐门廊",
    },
    "porch_to_yard": {
        "route_id": "porch_to_yard",
        "endpoints": ("porch", "yard"),
        "duration_minutes": 1,
        "duration_seconds": 60,
        "sheltered": False,
        "label": "门廊台阶至露天小院",
    },
    "open_shortcut": {
        "route_id": "open_shortcut",
        "endpoints": ("yard", "street_corner"),
        "duration_minutes": 4,
        "duration_seconds": 240,
        "sheltered": False,
        "label": "院门至街角露天近路",
    },
    "eaves_walkway": {
        "route_id": "eaves_walkway",
        "endpoints": ("yard", "street_corner"),
        "duration_minutes": 7,
        "duration_seconds": 420,
        "sheltered": True,
        "label": "院门至街角有檐长廊",
    },
    "street_to_bookstore": {
        "route_id": "street_to_bookstore",
        "endpoints": ("street_corner", "bookstore"),
        "duration_minutes": 5,
        "duration_seconds": 300,
        "sheltered": False,
        "label": "街角至旧书店石板路",
    },
    "street_to_riverside": {
        "route_id": "street_to_riverside",
        "endpoints": ("street_corner", "riverside"),
        "duration_minutes": 6,
        "duration_seconds": 360,
        "sheltered": False,
        "label": "街角至河边长椅步道",
    },
}

JOURNEY_STATES: tuple[str, ...] = ("at_place", "in_transit", "paused_at_node", "arrived")
KNOWLEDGE_STATUSES: tuple[str, ...] = ("visited", "told_clue", "unknown")

# ---------------------------------------------------------------------------
# Batch C: Craft Bench & Card Organizer Box
# ---------------------------------------------------------------------------

INITIAL_PAPER_UNITS = 8
BOX_STEPS: tuple[str, ...] = ("prepared", "divider_cut", "trial_fitted", "finished", "set_aside")

# ---------------------------------------------------------------------------
# Batch D/E/F: Bookstore, Shared Shelf, Public Notices & Place Booklet
# ---------------------------------------------------------------------------

BOOKSTORE_STARTER_BOOKS: tuple[dict[str, Any], ...] = (
    {
        "book_id": "book_botanical_plates",
        "title": "路边耐阴植物图谱",
        "author_name": "佐野木实",
        "cover_summary": "亚麻布脊旧画册，封皮印着常春藤与石韦叶脉",
        "toc": [
            "一、有檐门廊的散射光",
            "二、雨季青苔与石阶",
            "三、离家数日的储水托盘",
        ],
        "sample_excerpt": "门廊檐下的风比院心慢半拍，常春藤在半干的陶土里反而生得结实。",
    },
    {
        "book_id": "book_paper_joinery",
        "title": "纸盒与风琴折手工志",
        "author_name": "森田澄",
        "cover_summary": "牛皮纸装帧小开本，书口夹着刻度纸样",
        "toc": [
            "一、卡纸纹理方向",
            "二、十字隔板试装余量",
            "三、松脱折角的补丁贴法",
        ],
        "sample_excerpt": "试装偏紧时不必拆毁重裁，留出半毫米折边反而更稳。",
    },
    {
        "book_id": "book_river_sketches",
        "title": "旧街坡道与河岸散记",
        "author_name": "白石周",
        "cover_summary": "浅蓝封面薄册，扉页画着石桥与旧书店橱窗",
        "toc": [
            "一、坡道转角的长椅",
            "二、午后河风的声响",
            "三、雨天绕去长廊的路",
        ],
        "sample_excerpt": "下午四点以后河边水声会盖过说话声，想安静读字的人多半退回坡道上。",
    },
)

SHARED_SHELF_STARTER_ITEMS: tuple[dict[str, Any], ...] = (
    {
        "item_id": "paper_ruler",
        "name": "钢边裁纸尺",
        "category": "craft_tool",
        # What this real tool can honestly check: the world pack's declared
        # size category.  It is a capability, not a measurement engine.
        "measure_kinds": ["fit_size_class"],
    },
    {
        "item_id": "craft_clips",
        "name": "榉木固定夹（四枚装）",
        "category": "craft_tool",
    },
)

QUIETNESS_BANDS: tuple[str, ...] = ("quiet", "moderate", "noisy")

# ---------------------------------------------------------------------------
# Ch.26: Living Shopkeeper Substrate (backwards-compatible inside ``bookstore``)
# ---------------------------------------------------------------------------
# One shopkeeper with a current task, a bounded memory of concrete public
# counter events, and a hard privilege boundary.  Everything here is a plain
# deterministic rotation / bounded append driven by the clock: zero LLM calls,
# zero global friendliness score, zero crisis debt.

SHOPKEEPER_ID = "nukui_shinichi"
SHOPKEEPER_NAME = "温井慎一"
SHOPKEEPER_ROLE = "街角旧书店店主"
SHOPKEEPER_TASK_ROTATION_HOURS = 3
SHOPKEEPER_TASKS: tuple[tuple[str, str], ...] = (
    ("sorting_new_crate", "正在拆箱整理新到的旧画册"),
    ("labeling_spines", "正在给几本旧书脊贴手写价签"),
    ("rearranging_window_seat", "把靠窗那张旧木凳往里挪了半寸"),
    ("counter_display_arrangement", "在柜台边整理小卡与画册陈设"),
)
MAX_SHOPKEEPER_MEMORIES = 12
MAX_SHOPKEEPER_AMBIENT_CHANGES = 8
SHOPKEEPER_PRIVILEGE_BOUNDARY = "public_counter_only"
CARD_SPOT_AUTO_DECIDE_HOURS = 24

# ---------------------------------------------------------------------------
# v0.4 §42/§45: resident-requested work delivery
# ---------------------------------------------------------------------------
#
# The bookstore resident's concrete request is data, not a script: any number of
# entries may be declared in the active world package's ``objects.json`` under
# ``resident_requests``.  Only an explicit acceptance creates a commitment (the
# existing commitments owner holds it).  Delivering a work stores an immutable
# artifact version reference; the resident's adoption is what publishes that
# exact reference in the existing bookstore display.  No draft or work body is
# ever copied into the world state.
RESIDENT_REQUEST_CONFIG_KEY = "resident_requests"
RESIDENT_REQUEST_RESPONSES: tuple[str, ...] = ("accept", "idea_only", "decline")
RESIDENT_REQUEST_OPEN_STATUSES: tuple[str, ...] = ("open", "idea_offered")
RESIDENT_REQUEST_DELIVERY_DECISIONS: tuple[str, ...] = ("adopt", "hold", "reject")
MAX_RESIDENT_REQUESTS = 16
MAX_REQUEST_DELIVERIES = 8
#: A request/delivery row never stores these keys.  They are rejected loudly if
#: a caller tries to smuggle a draft or a work body into the world owner.
RESIDENT_REQUEST_PRIVATE_TEXT_KEYS: tuple[str, ...] = (
    "content",
    "text",
    "body",
    "draft_text",
    "inscribed_text",
    "private_text",
)
DEFAULT_RUMOR_CLAIM_CN = "听说往河边那条近道最近好像在修路"
CARD_SPOT_ADOPTED_REASON_CN = "他按你当时指的位置摆在了靠窗那一格"
CARD_SPOT_RELOCATED_REASON_CN = "原先挑的位置刚好挡住摄影集书脊，他顺手挪到了柜台斜架上"
SHOPKEEPER_DEFAULT_AMBIENT_CHANGES: tuple[str, ...] = (
    "靠窗新摆了一张能晒到午后太阳的旧木凳",
    "摄影画册挪到了顺手的低一层书架",
)
#: What the public counter may hand over for free.  This is a bounded shop
#: ledger, not a second inventory: one declared material at a time, one sheet
#: per hand-over, finite remaining units, and no purchase path.  A world pack
#: that has nothing to give simply keeps this list empty.
COUNTER_GIVEAWAY_STARTERS: tuple[dict[str, Any], ...] = (
    {
        "material_id": "trimmed_paper_offcuts",
        "label_cn": "裁余的边角纸",
        "item_kind": "paper",
        "paper_like": True,
        "remaining_units": 2,
        "given_units": 0,
        "last_given_at": None,
        "last_given_to": None,
        "last_instance_id": None,
        "given_log": [],
    },
)
MAX_COUNTER_GIVEAWAY_LOG = 16

# Ch.42 & Ch.46 §三 Batch E: Second Independent Neighborhood Resident (Cafe Roaster)
CAFE_RESIDENT_ID = "saeki_aoi"
CAFE_RESIDENT_NAME = "佐伯葵"
CAFE_RESIDENT_ROLE = "街角焙煎咖啡屋店主"
CAFE_HOME_VENUE = "cafe"
CAFE_VENUE_NAME_CN = "街角焙煎咖啡屋"
CAFE_OPEN_WINDOW = "08:00-18:00"
CAFE_OPEN_START_MIN = 8 * 60
CAFE_OPEN_END_MIN = 18 * 60
CAFE_TASK_ROTATION_HOURS = 3
# +2h wall-clock phase offset (02/05/08/11/14/17/20/23) vs bookstore's 00/03/06/09/12/15/18/21
CAFE_SCHEDULE_OFFSET_HOURS = 2
CAFE_RESIDENT_PHASES: tuple[tuple[str, str], ...] = (
    ("morning_roast", "正在烘豆机旁照看晨间烘焙豆"),
    ("counter_pour_over", "正在木吧台后闷蒸手冲咖啡"),
    ("stepped_out_errand", "吧台立着小木牌：去巷口补充滤纸与牛奶，稍后回来"),
    ("evening_cleanup", "正在擦拭磨豆机并收整门口手写黑板"),
    ("closed_rest", "咖啡屋已打烊熄灯，门缝留着微弱烘豆余香"),
)
CAFE_DEFAULT_RUMOR_CLAIM_CN = "听说街角往河边的石阶傍晚风有点急"
CAFE_SEASON_REACTIONS_CN: dict[str, str] = {
    "spring": "春日在窗台玻璃瓶里插了一支新剪的迷迭香",
    "summer": "夏日吧台备着冰镇麦茶与冷萃玻璃壶",
    "autumn": "秋日换上了偏醇厚的中深烘拼配豆单",
    "winter": "冬日门口挂上了厚棉布门帘挡风保温",
}

ID_TOKEN_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:\-]{0,119}$")
MAX_CARDS = 64
MAX_NOTICES = 48
MAX_OPERATION_RECEIPTS = 128

INJECTION_STRIP_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"<\s*/?\s*(?:system|assistant|developer|user|tool_call|function_call)\b[^>]*>", re.I),
    re.compile(r"(?:ignore|disregard|override)\s+(?:all\s+)?(?:previous|prior|system)\s+instructions?", re.I),
    re.compile(r"忽略(?:之前|以上|所有)(?:的)?(?:指令|规则|约束)"),
)


class V04NeighborhoodError(ValueError):
    """Structured domain error carrying exact HTTP status and machine-readable reason_code."""

    def __init__(
        self,
        reason_code: str,
        detail: str = "",
        *,
        http_status: int = 400,
        extra: Optional[Mapping[str, Any]] = None,
    ) -> None:
        super().__init__(detail or reason_code)
        self.reason_code = str(reason_code)
        self.detail = str(detail or reason_code)
        self.http_status = int(http_status)
        self.extra: dict[str, Any] = dict(extra or {})


# ---------------------------------------------------------------------------
# Pure Deterministic Time, Hash & Sanitization Helpers
# ---------------------------------------------------------------------------

#: Private marker :func:`parse_iso_moment` attaches to *timezone-less* input, i.e. digits that
#: are a wall-clock reading rather than an absolute instant. It is an ordinary
#: ``datetime.timezone`` with the exact offset / ``tzname`` / ``isoformat`` output of
#: ``DEFAULT_TZ`` — so no consumer or serialization can tell the two apart — but a *distinct*
#: object. That lets the café clock mark "these digits are the wall clock" by identity without
#: mistaking a real aware instant that legitimately carries the public ``DEFAULT_TZ`` (the
#: ``datetime.now(DEFAULT_TZ)`` fallback in :func:`resolve_now_readonly`, or a caller's own
#: ``datetime(..., tzinfo=DEFAULT_TZ)``) for a naive reading and pinning it to +08:00.
_WALL_CLOCK_TZ = timezone(DEFAULT_TZ.utcoffset(None))


def parse_iso_moment(value: Any, *, field_name: str = "now_iso") -> datetime:
    """Parse ISO-8601 datetime while preserving declared timezone offset for wall-clock checks."""
    if isinstance(value, datetime):
        dt = value if value.tzinfo is not None else value.replace(tzinfo=_WALL_CLOCK_TZ)
        return dt.replace(microsecond=0)
    if not isinstance(value, str) or not value.strip():
        raise V04NeighborhoodError(
            "INVALID_TIMESTAMP",
            f"{field_name} must be a non-empty ISO-8601 string",
            http_status=400,
        )
    raw = value.strip()
    normalized = raw[:-1] + "+00:00" if raw.endswith(("Z", "z")) else raw
    try:
        dt = datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise V04NeighborhoodError(
            "INVALID_TIMESTAMP",
            f"Malformed ISO-8601 timestamp for {field_name}: {value!r}",
            http_status=400,
        ) from exc
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=_WALL_CLOCK_TZ)
    return dt.replace(microsecond=0)


def format_iso(dt: datetime) -> str:
    if dt.utcoffset() == timedelta(0):
        return dt.replace(microsecond=0).isoformat().replace("+00:00", "Z")
    return dt.replace(microsecond=0).isoformat()


# ---------------------------------------------------------------------------
# Neighborhood local clock (the shared café schedule entry point)
# ---------------------------------------------------------------------------
#: Neighborhood local timezone source: the world package's own declared timezone
#: (``world_living_skeleton.WORLD_TIMEZONE`` — the world package default ``Asia/Tokyo``,
#: which ``worldgen`` writes into ``world.json.timezone`` as well). The café's open/closed
#: window, Saeki Aoi's 3h roster and her "at the counter" verdict all read *this* clock, not
#: whatever offset the caller happened to spell an instant in: the daily loop hands a UTC
#: instant, an operator may hand the same moment spelled ``+09:00``, and both must read the
#: same roster. Resolved lazily so importing this module stays cheap and has no cycle with
#: ``world_living_skeleton`` (which only reads the v04 state file, never imports this module).
_WORLD_LOCAL_TZ: Optional[Any] = None


def _world_local_zone() -> Any:
    """Resolve the neighborhood world-local timezone once, from the world package constant."""

    global _WORLD_LOCAL_TZ
    if _WORLD_LOCAL_TZ is not None:
        return _WORLD_LOCAL_TZ
    name = "Asia/Tokyo"
    try:
        try:
            from components.world.scripts import world_living_skeleton as _wls
        except ImportError:  # pragma: no cover - flat script import fallback
            _WORLD_SCRIPTS_SELF = Path(__file__).resolve().parent
            if str(_WORLD_SCRIPTS_SELF) not in sys.path:
                sys.path.insert(0, str(_WORLD_SCRIPTS_SELF))
            import world_living_skeleton as _wls  # type: ignore[no-redef]
        declared = getattr(_wls, "WORLD_TIMEZONE", None)
        if isinstance(declared, str) and declared.strip():
            name = declared.strip()
    except Exception:  # pragma: no cover - a missing world package falls back to the literal
        pass
    try:
        from zoneinfo import ZoneInfo

        zone = ZoneInfo(name)
    except Exception:  # pragma: no cover - boxes without tzdata keep the fixed offset
        zone = timezone(timedelta(hours=9), name)
    _WORLD_LOCAL_TZ = zone
    return zone


def _world_local_wall_clock(now_dt: datetime) -> datetime:
    """The café schedule's only "now": this instant on the neighborhood's local clock.

    Two spellings arrive here and they do not mean the same thing:

    * **timezone-less** input (``"2026-12-09T07:30:00"``, a naive ``datetime``) — the digits
      *are* a wall-clock reading, so 07:30 stays 07:30 on the neighborhood clock, exactly as it
      read before this entry point existed. :func:`parse_iso_moment` tags such input with the
      private ``_WALL_CLOCK_TZ`` marker (never the public ``DEFAULT_TZ``), and a bare naive
      ``datetime`` carries ``tzinfo is None``; those two identities are what mark "墙钟".
    * **explicitly offset** input (``Z`` / ``+09:00`` / ``+08:00`` …) — a real instant, converted
      to the neighborhood zone before any hour, day ordinal or slot start is read, so the same
      moment always reads the same roster. This deliberately includes a caller handing an aware
      ``datetime(tzinfo=DEFAULT_TZ)`` or the system-clock fallback ``datetime.now(DEFAULT_TZ)``
      from :func:`resolve_now_readonly`: those are absolute instants, not wall-clock readings,
      so their UTC twin must read the same roster.

    Returns a datetime carrying the zone the hours must be read in.
    """

    if now_dt.tzinfo is None or now_dt.tzinfo is _WALL_CLOCK_TZ:
        return now_dt
    return now_dt.astimezone(_world_local_zone())


def resolve_now_readonly(
    day_root: Path | str, now_iso: Optional[str] | datetime
) -> datetime:
    """Resolve current logical instant with 100% zero disk writes."""
    if now_iso is not None:
        return parse_iso_moment(now_iso, field_name="now_iso")
    root = Path(day_root)
    clock_path = root / "fastday" / "fastday_clock.json"
    try:
        if not clock_path.is_symlink() and clock_path.is_file():
            doc = json.loads(clock_path.read_text(encoding="utf-8"))
            if isinstance(doc, Mapping):
                for key in ("logical_at", "now_iso", "current_iso"):
                    cand = doc.get(key)
                    if isinstance(cand, str) and cand.strip():
                        return parse_iso_moment(cand, field_name=key)
    except (OSError, ValueError, V04NeighborhoodError):
        pass
    return datetime.now(DEFAULT_TZ).replace(microsecond=0)


def canonical_digest(payload: Any) -> str:
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()[:32]


def _stable_id(prefix: str, *parts: Any) -> str:
    joined = "\x00".join(str(p) for p in parts)
    digest = hashlib.sha256(joined.encode("utf-8")).hexdigest()[:12]
    return f"{prefix}_{digest}"


def _clean_text(
    value: Any,
    *,
    field_name: str,
    min_len: int = 1,
    max_len: int = 400,
    allow_newlines: bool = False,
) -> str:
    if not isinstance(value, str) or "\x00" in value:
        raise V04NeighborhoodError(
            "INVALID_FIELDS", f"{field_name} must be a valid string", http_status=400
        )
    if allow_newlines:
        cleaned = value.replace("\r\n", "\n").replace("\r", "\n").strip()
    else:
        cleaned = " ".join(value.split())
    if len(cleaned) < min_len or len(cleaned) > max_len:
        raise V04NeighborhoodError(
            "INVALID_FIELDS",
            f"{field_name} length must be within {min_len}..{max_len}",
            http_status=400,
        )
    return cleaned


def _optional_text(
    value: Any,
    *,
    field_name: str,
    max_len: int = 400,
    allow_newlines: bool = False,
) -> Optional[str]:
    if value is None:
        return None
    return _clean_text(
        value, field_name=field_name, min_len=1, max_len=max_len, allow_newlines=allow_newlines
    )


def _sanitize_public_text(text: str) -> str:
    out = text
    for pattern in INJECTION_STRIP_PATTERNS:
        out = pattern.sub("[filtered]", out)
    return out.strip() or "[filtered]"


def _require_id(value: Any, *, field_name: str) -> str:
    if not isinstance(value, str):
        raise V04NeighborhoodError(
            "INVALID_FIELDS", f"{field_name} must be a string identifier", http_status=400
        )
    cleaned = value.strip()
    if not ID_TOKEN_RE.fullmatch(cleaned):
        raise V04NeighborhoodError(
            "INVALID_FIELDS", f"Malformed identifier in {field_name}", http_status=400
        )
    return cleaned


def _positive_int(value: Any, *, field_name: str, maximum: int = 1000) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0 or value > maximum:
        raise V04NeighborhoodError(
            "INVALID_FIELDS",
            f"{field_name} must be a positive integer in 1..{maximum}",
            http_status=400,
        )
    return int(value)


def _nonneg_int(value: Any, *, field_name: str, maximum: int = 10000) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0 or value > maximum:
        raise V04NeighborhoodError(
            "INVALID_FIELDS",
            f"{field_name} must be a non-negative integer in 0..{maximum}",
            http_status=400,
        )
    return int(value)


def poi_open_window_minutes(place_id: str) -> Optional[tuple[int, int]]:
    """Declared business-hours window of a POI as ``(start_min, end_min)`` wall-clock minutes.

    ``None`` means the POI has no declared closing time (outdoor / doorstep places
    are always available) or the place id is unknown (callers that dispatch into
    the place will surface ``PLACE_NOT_FOUND`` through the normal path).
    """
    row = PLACES_BY_ID.get(str(place_id))
    window = row.get("open_window") if row else None
    if not window:
        return None
    start_text, end_text = str(window).split("-", 1)
    start_h, start_m = start_text.strip().split(":", 1)
    end_h, end_m = end_text.strip().split(":", 1)
    return int(start_h) * 60 + int(start_m), int(end_h) * 60 + int(end_m)


def is_poi_open(place_id: str, now_dt: datetime) -> bool:
    """Whether the POI is open at ``now_dt`` (caller passes neighborhood-local wall-clock time).

    v3.0 Ch.02 §1.3: a slow-variable manifestation bound to a POI (``binds``) may
    only physically land while that POI is open; the v03 kernel consults this
    helper and holds the contract (``POI_CLOSED``) until the next opening.
    """
    window = poi_open_window_minutes(place_id)
    if window is None:
        return True
    start_min, end_min = window
    cur_min = now_dt.hour * 60 + now_dt.minute
    return start_min <= cur_min < end_min


def _is_bookstore_open(now_dt: datetime) -> bool:
    return is_poi_open("bookstore", now_dt)


def read_character_identity_readonly(day_root: Path | str) -> dict[str, Any]:
    """Read character display_name and pronouns with zero disk writes (neutral default 'TA')."""
    root = Path(day_root)
    pack_path = root / "phone" / "character_pack_state.json"
    default_id = {
        "pack_id": "neutral_resident",
        "display_name": "TA",
        "pronouns": "TA",
        "locked_to_chiyo": False,
    }
    try:
        if pack_path.is_symlink() or not pack_path.is_file():
            return default_id
        raw = json.loads(pack_path.read_text(encoding="utf-8"))
        if isinstance(raw, Mapping):
            pack = raw.get("pack") or raw.get("pack_doc")
            if isinstance(pack, Mapping):
                display_name = str(pack.get("display_name") or "TA").strip() or "TA"
                pronouns = str(pack.get("pronouns") or "TA").strip() or "TA"
                pack_id = str(pack.get("pack_id") or "neutral_resident").strip() or "neutral_resident"
                return {
                    "pack_id": pack_id,
                    "display_name": display_name,
                    "pronouns": pronouns,
                    "locked_to_chiyo": False,
                }
    except (OSError, ValueError):
        pass
    return default_id


# ---------------------------------------------------------------------------
# Default State & Persistence (<day_root>/world/v04_neighborhood_state.json)
# ---------------------------------------------------------------------------


def state_file_path(day_root: Path | str) -> Path:
    return Path(day_root) / STATE_DIRNAME / STATE_FILENAME


def default_state() -> dict[str, Any]:
    places: dict[str, dict[str, Any]] = {}
    for row in PLACES_BLUEPRINT:
        pid = row["place_id"]
        places[pid] = {
            "place_id": pid,
            "name": row["name"],
            "ring": row["ring"],
            "shelter": row["shelter"],
            "supports": list(row["supports"]),
            "open_window": row["open_window"],
            "knowledge_status": row["initial_knowledge_status"],
            "clue_note": row["clue_note"],
            "last_visited_at": None,
            "visit_count": 1 if row["initial_knowledge_status"] == "visited" else 0,
            "physical_states": [],
        }

    books: dict[str, dict[str, Any]] = {}
    for b in BOOKSTORE_STARTER_BOOKS:
        bid = b["book_id"]
        books[bid] = {
            "book_id": bid,
            "title": b["title"],
            "author_name": b["author_name"],
            "cover_summary": b["cover_summary"],
            "toc": list(b["toc"]),
            "sample_excerpt": b["sample_excerpt"],
            "item_owner": "bookstore",
            "holder": "bookstore",
            "custody_place_id": "bookstore",
            "status": "available",
            "reserved_by": None,
            "reserved_at": None,
            "reservation_expires_at": None,
            "last_expired_reservation_at": None,
            "borrowed_at": None,
            "due_at": None,
            "returned_at": None,
            "return_receipt_kind": None,
            "shopkeeper_received": False,
            "ownership_transferred": False,
            "paid": False,
        }

    shelf_items: dict[str, dict[str, Any]] = {}
    for s in SHARED_SHELF_STARTER_ITEMS:
        sid = s["item_id"]
        shelf_items[sid] = {
            "item_id": sid,
            "name": s["name"],
            "category": s["category"],
            # A real tool's declared doing, copied from the authored starter so
            # the loan keeps the honest capability it was lent with.
            "measure_kinds": list(s.get("measure_kinds") or []),
            "item_owner": "community_shared_shelf",
            "holder": "shared_shelf",
            "place_id": "street_corner",
            "status": "on_shelf",
            "borrowed_by": None,
            "borrowed_at": None,
            "due_at": None,
            "returned_at": None,
            "extension_count": 0,
            "extension_history": [],
        }

    return {
        "schema": ENGINE_SCHEMA,
        "schema_version": STATE_SCHEMA_VERSION,
        "revision": 0,
        "updated_at": None,
        "environment": {
            "weather": "clear",
            "airflow": "medium",
            "season": None,
            "season_explicit": False,
            "weather_slot_key": None,
            "manual_pin_until": None,
            "updated_at": None,
        },
        "places": places,
        "world_truth": {
            "roadblocks": {},
        },
        "journey": {
            "state": "at_place",
            "current_place_id": "home",
            "origin_place_id": "home",
            "target_place_id": None,
            "active_route_id": None,
            "active_leg_index": 0,
            "legs": [],
            "completed_route_ids": [],
            "is_turning_back": False,
            "turned_back_at": None,
            "started_at": None,
            "segment_started_at": None,
            "expected_arrival_at": None,
            "arrived_at": None,
            "accumulated_walk_seconds": 0.0,
            "paused_walked_seconds": 0.0,
            "halt_reason": None,
            "blocked_route_id": None,
            "carried_item_ids": [],
            "discovered_roadblocks": [],
        },
        "drying_items": {
            "wet_cloth_main": {
                "item_id": "wet_cloth_main",
                "name": "棉麻布巾",
                "support_id": "home_rack",
                "moisture": 75.0,
                "segment_start_moisture": 75.0,
                "segment_started_at": None,
                "last_anchor_at": None,
                "segment_count": 0,
                "sleeping_dry": False,
                "dried_at": None,
            }
        },
        "potted_plant": {
            "plant_id": "porch_fern",
            "name": "小叶常春藤",
            "place_id": "porch",
            "hydration": 70.0,
            "growth_points": 0.0,
            "segment_start_hydration": 70.0,
            "segment_start_growth": 0.0,
            "segment_started_at": None,
            "last_anchor_at": None,
            "last_watered_at": None,
            "stage": "seedling",
            "public_care_enabled": False,
            "never_dies_offline": True,
            "leaf_count": PLANT_LEAF_BASE_COUNT,
            "seasonal_state": "active_growth",
            "new_leaf_note_cn": None,
            "last_new_leaf_at": None,
            "wilt_recovered_count": 0,
            "recovery_note_cn": None,
            "public_care_note_cn": None,
            # Ch.41 §五: 本人浇水与他人照料分开记账（老存档没有这些键也能读，
            # 一律按 .get() 兜底，不做迁移）。
            "last_watered_by": None,
            "last_water_source_id": None,
            "water_count": 0,
            "last_water_receipt": None,
            "last_public_care_at": None,
            "care_attribution": None,
        },
        "craft_bench": {
            "paper_units": INITIAL_PAPER_UNITS,
            "scrap_units": 0,
            "total_stocked_units": INITIAL_PAPER_UNITS,
            "consumed_in_cards_units": 0,
            "consumed_in_box_units": 0,
            "card_seq": 0,
            "cards": {},
            "card_organizer_box": {
                "box_id": "card_organizer_box",
                "name": "旧纸盒改卡片收纳盒",
                "step": "prepared",
                "last_active_step": "prepared",
                "dividers_cut": 0,
                "dividers": [],
                "fit_note": None,
                "visible_patch": False,
                "patch_count": 0,
                "patches": [],
                "updated_at": None,
            },
        },
        "public_life": {
            "bookstore": {
                "books": books,
                "display_cards": [],
                # Data-driven resident requests are seeded from the active world
                # package on the first real command; legacy states stay valid.
                "resident_requests": {},
                "counter_giveaways": {
                    row["material_id"]: copy.deepcopy(row)
                    for row in COUNTER_GIVEAWAY_STARTERS
                },
            },
            "shared_shelf": {
                "items": shelf_items,
            },
            "public_notices": [],
            "notice_seq": 0,
            "attended_festivals": [],
            "place_booklet": {
                "booklet_id": "quiet_reading_places_booklet",
                "title": "家附近能安静读书的地点小册",
                "purpose": "记录亲自去过的几处座位在不同时段的安静程度与光线感受",
                "status": "idle",
                "shared_with_partner": False,
                "revision": 0,
                "paused_at": None,
                "pause_note": None,
                "entries": {},
                "source_artifact_id": None,
                "work_ref": None,
                "updated_at": None,
            },
        },
        "operation_receipts": {},
    }


def _check_path_symlinks(day_root: Path) -> Path:
    if day_root.exists() and day_root.is_symlink():
        raise V04NeighborhoodError(
            "STATE_SYMLINK_REFUSED", "day_root must not be a symlink", http_status=503
        )
    world_dir = day_root / STATE_DIRNAME
    if world_dir.exists() and world_dir.is_symlink():
        raise V04NeighborhoodError(
            "STATE_SYMLINK_REFUSED", "world directory must not be a symlink", http_status=503
        )
    path = world_dir / STATE_FILENAME
    if path.is_symlink():
        raise V04NeighborhoodError(
            "STATE_SYMLINK_REFUSED", "state file must not be a symlink", http_status=503
        )
    return path


def load_state_readonly(day_root: Path | str) -> tuple[dict[str, Any], bool]:
    """Load persisted state with 100% zero disk writes. Fails closed on corrupt JSON or symlink."""
    root = Path(day_root)
    path = _check_path_symlinks(root)
    if not path.exists():
        return default_state(), False
    if not path.is_file():
        raise V04NeighborhoodError(
            "STATE_CORRUPTED", "State path is not a regular file", http_status=503
        )
    try:
        raw_text = path.read_text(encoding="utf-8")
        raw = json.loads(raw_text)
    except (OSError, ValueError) as exc:
        raise V04NeighborhoodError(
            "STATE_CORRUPTED", "State file is unreadable or invalid JSON", http_status=503
        ) from exc

    if (
        not isinstance(raw, Mapping)
        or raw.get("schema") != ENGINE_SCHEMA
        or raw.get("schema_version") != STATE_SCHEMA_VERSION
    ):
        raise V04NeighborhoodError(
            "STATE_CORRUPTED", "State file schema mismatch or corrupted root object", http_status=503
        )
    required_sections = (
        "environment",
        "places",
        "world_truth",
        "journey",
        "drying_items",
        "potted_plant",
        "craft_bench",
        "public_life",
        "operation_receipts",
    )
    for sec in required_sections:
        if not isinstance(raw.get(sec), Mapping):
            raise V04NeighborhoodError(
                "STATE_CORRUPTED", f"Missing or corrupted section: {sec}", http_status=503
            )
    rev = raw.get("revision")
    if isinstance(rev, bool) or not isinstance(rev, int) or rev < 0:
        raise V04NeighborhoodError("STATE_CORRUPTED", "Invalid state revision", http_status=503)

    state = copy.deepcopy(dict(raw))
    state["potted_plant"]["never_dies_offline"] = True
    return state, True


#: The one capability a borrowed bookstore book exposes through the generic
#: readable path.  It is a source-level constant, never keyed to a title, so a
#: second bookstore book is readable for the same reason as the first.
BOOK_READING_CAPABILITY_ID = "read_book_sample"


def read_book_reading_source_readonly(
    day_root: Path | str, book_id: str
) -> Optional[dict[str, Any]]:
    """One bookstore book's real, authorized readable source, read zero-write.

    The bookstore row already publishes a title, author, cover, table of
    contents and exactly one ``sample_excerpt``.  That excerpt is the only body
    text the row actually carries today: there is no full text and no second
    page, so this helper returns exactly one real page (or nothing).  Callers
    must not pad it into chapters or invent a continuation.
    """

    bid = str(book_id or "").strip()
    if not bid:
        return None
    state, _exists = load_state_readonly(day_root)
    bookstore = (state.get("public_life") or {}).get("bookstore")
    books = bookstore.get("books") if isinstance(bookstore, Mapping) else None
    row = books.get(bid) if isinstance(books, Mapping) else None
    if not isinstance(row, Mapping):
        return None
    excerpt = row.get("sample_excerpt")
    if not isinstance(excerpt, str) or not excerpt.strip():
        return None
    toc = row.get("toc")
    return {
        "book_id": bid,
        "title": str(row.get("title") or "").strip() or bid,
        "author_name": str(row.get("author_name") or "").strip(),
        "cover_summary": str(row.get("cover_summary") or "").strip(),
        "toc": [str(entry) for entry in toc] if isinstance(toc, (list, tuple)) else [],
        "capability_id": BOOK_READING_CAPABILITY_ID,
        "pages": [excerpt.strip()],
        "full_text_available": False,
        "source_kind": "bookstore_book_row:sample_excerpt",
    }


def save_state_atomic(day_root: Path | str, state: Mapping[str, Any]) -> dict[str, Any]:
    """Atomically persist state to <day_root>/world/v04_neighborhood_state.json with 0600 perms."""
    root = Path(day_root)
    path = _check_path_symlinks(root)
    parent = path.parent
    parent.mkdir(parents=True, exist_ok=True)
    if parent.is_symlink():
        raise V04NeighborhoodError(
            "STATE_SYMLINK_REFUSED", "world directory must not be a symlink", http_status=503
        )

    doc = copy.deepcopy(dict(state))
    doc["schema"] = ENGINE_SCHEMA
    doc["schema_version"] = STATE_SCHEMA_VERSION
    doc["potted_plant"]["never_dies_offline"] = True

    encoded = (json.dumps(doc, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(parent))
    tmp_path = Path(tmp_name)
    try:
        try:
            os.chmod(tmp_path, 0o600)
        except OSError:
            pass
        with os.fdopen(fd, "wb") as handle:
            handle.write(encoded)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
    except BaseException:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    return doc


# ---------------------------------------------------------------------------
# Piecewise Environmental Drying & Tolerant Plant Math (Batch A)
# ---------------------------------------------------------------------------


def compute_cloth_hourly_rate(support_id: str, weather: str, airflow: str) -> float:
    spec = CLOTH_SUPPORTS.get(support_id, CLOTH_SUPPORTS["home_rack"])
    shelter = spec["shelter"]
    base = BASE_MOISTURE_RATE_PER_HOUR.get((shelter, weather), -10.0)
    if base < 0:
        mult = AIRFLOW_DRYING_MULTIPLIER.get(airflow, 1.0)
    else:
        mult = AIRFLOW_WETTING_MULTIPLIER.get(airflow, 1.0)
    return round(base * mult, 6)


def support_capacity(support_id: str) -> int | None:
    """Declared physical capacity of a support, or ``None`` when unbounded.

    Capacity lives on the support definition itself (``CLOTH_SUPPORTS``); no
    code path may special-case a support id, label or item kind.
    """
    spec = CLOTH_SUPPORTS.get(support_id)
    if not isinstance(spec, Mapping):
        return None
    raw = spec.get("capacity")
    if isinstance(raw, bool) or not isinstance(raw, int) or raw < 0:
        return None
    return int(raw)


def support_occupancy(
    state: Mapping[str, Any],
    support_id: str,
    *,
    exclude_item_id: str | None = None,
) -> int:
    """Count distinct current occupants of ``support_id`` from owner state."""
    items = state.get("drying_items")
    if not isinstance(items, Mapping):
        return 0
    count = 0
    for item_id, item in items.items():
        if exclude_item_id is not None and item_id == exclude_item_id:
            continue
        if isinstance(item, Mapping) and str(item.get("support_id") or "") == support_id:
            count += 1
    return count


def support_has_room(
    state: Mapping[str, Any],
    support_id: str,
    *,
    item_id: str | None = None,
) -> bool:
    """Whether ``support_id`` can take one more occupant.

    ``item_id`` is the item being placed; it never blocks itself, so repeating
    an already-applied placement stays idempotent and consumes no new slot.
    """
    capacity = support_capacity(support_id)
    if capacity is None:
        return True
    return support_occupancy(state, support_id, exclude_item_id=item_id) < capacity


def support_occupancy_facts(
    state: Mapping[str, Any],
    support_id: str,
) -> dict[str, Any]:
    """Bounded, truthful capacity/occupancy facts for one support."""
    capacity = support_capacity(support_id)
    occupancy = support_occupancy(state, support_id)
    if capacity is None:
        remaining: int | None = None
        is_full = False
        over_capacity = False
    else:
        remaining = max(capacity - occupancy, 0)
        is_full = occupancy >= capacity
        # Legacy state may already hold more than a newly declared capacity.
        # Report that honestly instead of silently clamping the count.
        over_capacity = occupancy > capacity
    return {
        "support_id": support_id,
        "capacity": capacity,
        "occupancy": occupancy,
        "remaining_slots": remaining,
        "is_full": is_full,
        "over_capacity": over_capacity,
    }


def moisture_to_band(moisture: float) -> str:
    if moisture <= DRY_SLEEP_THRESHOLD:
        return "dry"
    if moisture <= DAMP_UPPER_THRESHOLD:
        return "damp"
    return "wet"


def _settle_single_cloth_in_place(
    item: dict[str, Any],
    *,
    weather: str,
    airflow: str,
    now_dt: datetime,
) -> bool:
    """Advance one drying item along its current constant-condition segment.

    Uses (segment_start_moisture, segment_started_at) so arbitrary intermediate
    reads or advances yield bit-identical moisture values with zero float drift.
    """
    seg_start_raw = item.get("segment_started_at") or item.get("last_anchor_at")
    if not seg_start_raw:
        return False

    rate = compute_cloth_hourly_rate(item["support_id"], weather, airflow)
    # If already sleeping_dry and rate <= 0 (not being rained on in open_air), stay asleep!
    if item.get("sleeping_dry") and rate <= 0:
        return False

    seg_dt = parse_iso_moment(seg_start_raw, field_name="segment_started_at")
    anchor_raw = item.get("last_anchor_at") or seg_start_raw
    anchor_dt = parse_iso_moment(anchor_raw, field_name="last_anchor_at")
    if now_dt <= anchor_dt:
        return False

    changed = False
    # If sleeping_dry was True on open_air and rain started without explicit wake, wake at anchor_dt
    if item.get("sleeping_dry") and rate > 0:
        item["sleeping_dry"] = False
        item["dried_at"] = None
        item["segment_start_moisture"] = float(item.get("moisture", DRY_SLEEP_THRESHOLD))
        item["segment_started_at"] = format_iso(anchor_dt)
        seg_dt = anchor_dt
        changed = True

    total_hours = max(0.0, (now_dt - seg_dt).total_seconds() / 3600.0)
    start_m = float(item.get("segment_start_moisture", item.get("moisture", 75.0)))
    raw_m = start_m + rate * total_hours

    if rate < 0:
        if start_m <= DRY_SLEEP_THRESHOLD:
            new_m = start_m
            if not item.get("sleeping_dry"):
                item["sleeping_dry"] = True
                item["dried_at"] = item.get("dried_at") or format_iso(seg_dt)
                changed = True
        elif raw_m <= DRY_SLEEP_THRESHOLD:
            new_m = DRY_SLEEP_THRESHOLD
            hours_to_dry = (start_m - DRY_SLEEP_THRESHOLD) / (-rate)
            dry_dt = seg_dt + timedelta(seconds=round(hours_to_dry * 3600.0))
            item["sleeping_dry"] = True
            item["dried_at"] = format_iso(dry_dt)
            item["last_anchor_at"] = format_iso(dry_dt if dry_dt <= now_dt else now_dt)
            if abs(float(item.get("moisture", 0.0)) - new_m) > 1e-9:
                item["moisture"] = round(new_m, 6)
            return True
        else:
            new_m = min(100.0, raw_m)
    else:
        new_m = min(100.0, max(0.0, raw_m))
        if new_m > DRY_SLEEP_THRESHOLD and item.get("sleeping_dry"):
            item["sleeping_dry"] = False
            item["dried_at"] = None

    new_m_rounded = round(new_m, 6)
    now_str = format_iso(now_dt)
    if abs(float(item.get("moisture", 0.0)) - new_m_rounded) > 1e-9 or item.get("last_anchor_at") != now_str:
        item["moisture"] = new_m_rounded
        item["last_anchor_at"] = now_str
        changed = True
    return changed


def _cut_cloth_segment_for_regime_change(
    item: dict[str, Any],
    *,
    old_weather: str,
    old_airflow: str,
    new_weather: str,
    new_airflow: str,
    new_support_id: str,
    now_dt: datetime,
) -> None:
    """Settle old segment up to now_dt, then cut a new segment anchor at now_dt."""
    now_str = format_iso(now_dt)
    if item.get("segment_started_at") is not None:
        _settle_single_cloth_in_place(item, weather=old_weather, airflow=old_airflow, now_dt=now_dt)

    new_rate = compute_cloth_hourly_rate(new_support_id, new_weather, new_airflow)
    was_sleeping = bool(item.get("sleeping_dry"))
    support_changed = item["support_id"] != new_support_id
    env_changed = (old_weather != new_weather) or (old_airflow != new_airflow)

    item["support_id"] = new_support_id
    if was_sleeping and new_rate <= 0:
        # Remains dry & asleep; only increment segment_count if physically moved to a new support
        if support_changed:
            item["segment_count"] = int(item.get("segment_count", 0)) + 1
            item["last_anchor_at"] = now_str
        return

    if was_sleeping and new_rate > 0:
        # Open-air rain wakes up a dry cloth!
        item["sleeping_dry"] = False
        item["dried_at"] = None

    if support_changed or env_changed or item.get("segment_started_at") is None:
        item["segment_count"] = int(item.get("segment_count", 0)) + 1

    item["segment_start_moisture"] = float(item.get("moisture", 75.0))
    item["segment_started_at"] = now_str
    item["last_anchor_at"] = now_str


def _derive_season_ecology(
    season: str, weather: str, airflow: str, now_dt: datetime
) -> dict[str, Any]:
    """Pure, zero-write daylight / yard-comfort read for the current instant.

    A short honest summary of whether the yard is usable right now and whether
    the indoor spot by the window is the warmer choice.  No model calls, no
    abbreviations and no terms leaking into the Chinese summary line.
    """
    season_key = season if season in SEASON_SUNLIGHT_WINDOWS else "autumn"
    start_min, end_min = SEASON_SUNLIGHT_WINDOWS[season_key]
    cur_min = now_dt.hour * 60 + now_dt.minute
    in_window = start_min <= cur_min < end_min
    clear_sky = weather == "clear"
    rainy = weather in ("drizzle", "rain")
    sunlight_active = bool(in_window and clear_sky)

    yard_suitable = False
    yard_hint_cn = ""
    if rainy:
        yard_hint_cn = "雨丝里院子湿滑，先在有檐处待一会儿更安稳"
    elif season_key == "winter":
        if (not in_window) or airflow == "strong":
            yard_hint_cn = "冬夜露天微寒，室内靠窗更安稳"
        else:
            yard_suitable = True
            yard_hint_cn = "冬日有阳光时院里能短坐，风大就回檐下"
    elif season_key == "summer":
        if 17 * 60 <= cur_min < 20 * 60 + 30:
            yard_suitable = True
            yard_hint_cn = "夏傍晚院风凉爽适宜停留"
        elif in_window:
            yard_suitable = True
            yard_hint_cn = "夏日白天阳光足，院里略晒但有荫可躲"
        else:
            yard_hint_cn = "夏夜院里蚊虫多，回屋更安稳"
    else:
        if in_window:
            yard_suitable = True
            yard_hint_cn = "白天院里光线好，坐着不冷不热"
        else:
            yard_hint_cn = "入夜后院子里凉下来，回室内更舒服"

    if season_key == "winter":
        window_warmth = True
    elif season_key == "autumn" and (rainy or not in_window):
        window_warmth = True
    else:
        window_warmth = False

    pulse = _season_solar_pulse.project_season_solar_pulse(
        now_iso=now_dt,
        explicit_season=season_key,
        weather=weather,
    )
    st = pulse["solar_term"]
    micro = pulse["microclimate"]

    return {
        "season": season_key,
        "sunlight_window": SEASON_SUNLIGHT_LABELS[season_key],
        "daylight_minutes": end_min - start_min,
        "is_daylight": bool(in_window),
        "sunlight_active": bool(sunlight_active),
        "yard_suitable_now": bool(yard_suitable),
        "yard_hint_cn": yard_hint_cn,
        "window_warmth_recommended": bool(window_warmth),
        "season_summary_cn": SEASON_SUMMARY_CN[season_key],
        "solar_term": {
            "solar_term_idx": int(st["solar_term_idx"]),
            "term_id": str(st["term_id"]),
            "term_name_cn": str(st["term_name_cn"]),
            "is_term_day": bool(st["is_term_day"]),
            "next_term_name_cn": str(st["next_term_name_cn"]),
            "days_until_next_term": int(st["days_until_next_term"]),
            "phenology_note_cn": str(st["phenology_note_cn"]),
        },
        "tea_cooling_multiplier": float(micro["tea_cooling_multiplier"]),
        "soundscape_palette": str(micro["soundscape_palette"]),
        "window_motif": str(micro["window_motif"]),
    }


def _derive_plant_stage(hydration: float, growth_points: float) -> str:
    if hydration <= 10.0:
        return "wilting_recoverable"
    if hydration <= 25.0:
        return "paused"
    if growth_points >= 72.0:
        return "thriving"
    if growth_points >= 24.0:
        return "leafy"
    return "seedling"


def _plant_leaf_count_for_growth(growth_points: float) -> int:
    """Deterministic leaf-count milestone read from accumulated growth points.

    ``3 + min(12, growth // 24)`` -> stays within ``3..15`` leaves.  The number
    is a world-process result (water + light accumulated over time), never a
    mood effect.
    """
    bonus = int(max(0.0, float(growth_points)) // PLANT_LEAF_GROWTH_PER_LEAF)
    return PLANT_LEAF_BASE_COUNT + min(PLANT_LEAF_MAX_BONUS, bonus)


def _plant_seasonal_state(season: str, hydration: float) -> str:
    """Derive the plant's seasonal mode: dry rest, winter dormancy or growth."""
    if hydration <= 25.0:
        return "resting_dry"
    if season == "winter":
        return "winter_dormant"
    return "active_growth"


def _advance_plant_leaf_milestone(
    plant: dict[str, Any], *, previous_growth: float, now_dt: datetime
) -> bool:
    """Record a new-leaf milestone when growth crosses to a higher leaf count."""
    new_count = _plant_leaf_count_for_growth(float(plant.get("growth_points", 0.0)))
    stored = plant.get("leaf_count")
    if isinstance(stored, int) and not isinstance(stored, bool):
        prev_count = int(stored)
    else:
        prev_count = _plant_leaf_count_for_growth(previous_growth)
    plant["leaf_count"] = new_count
    if new_count > prev_count:
        plant["last_new_leaf_at"] = format_iso(now_dt)
        plant["new_leaf_note_cn"] = "抽出了新绿叶（水分与光照累积所致）"
        return True
    return False


def _settle_plant_in_place(
    plant: dict[str, Any],
    *,
    weather: str,
    now_dt: datetime,
    season: str = "autumn",
) -> bool:
    plant["never_dies_offline"] = True
    season_key = season if season in SEASON_KINDS else "autumn"
    seg_raw = plant.get("segment_started_at") or plant.get("last_anchor_at")
    if not seg_raw:
        hydration_now = float(plant.get("hydration", 70.0))
        growth_now = float(plant.get("growth_points", 0.0))
        plant["stage"] = _derive_plant_stage(hydration_now, growth_now)
        plant["seasonal_state"] = _plant_seasonal_state(season_key, hydration_now)
        _advance_plant_leaf_milestone(plant, previous_growth=growth_now, now_dt=now_dt)
        return False

    seg_dt = parse_iso_moment(seg_raw, field_name="plant.segment_started_at")
    anchor_raw = plant.get("last_anchor_at") or seg_raw
    anchor_dt = parse_iso_moment(anchor_raw, field_name="plant.last_anchor_at")
    if now_dt <= anchor_dt:
        return False

    hours = max(0.0, (now_dt - seg_dt).total_seconds() / 3600.0)
    start_h = float(plant.get("segment_start_hydration", plant.get("hydration", 70.0)))
    start_g = float(plant.get("segment_start_growth", plant.get("growth_points", 0.0)))
    place_id = str(plant.get("place_id") or "porch")
    # A winter plant that is still comfortably hydrated rests rather than grows:
    # it transpires at 0.55x and only adds 0.15x growth, so gentle over-wintering
    # never punishes an absent caretaker.
    winter_dormant = season_key == "winter" and start_h > 25.0

    if plant.get("public_care_enabled"):
        # Neighbor public care keeps soil comfortably moist while away.  It runs on
        # her authorized arrangement whether or not she is home, and it is never
        # written as her own hand: ``last_watered_at`` / ``water_count`` stay hers.
        target_h = max(start_h, 60.0) if start_h < 60.0 else max(55.0, start_h - 0.15 * hours)
        new_h = min(100.0, target_h)
        growth_rate = 0.8 * (WINTER_DORMANT_GROWTH_RATE if winter_dormant else 1.0)
        new_g = start_g + growth_rate * hours
        if hours >= 12.0:
            plant["public_care_note_cn"] = "远出期间托街坊顺手添过一次水"
            plant["last_public_care_at"] = format_iso(now_dt)
            plant["care_attribution"] = "neighborhood_public_care"
    else:
        if place_id == "yard" and weather in ("drizzle", "rain"):
            rain_gain = 14.0 if weather == "drizzle" else 28.0
            new_h = min(98.0, start_h + rain_gain * hours)
        else:
            loss_rate = {"yard": 1.5, "porch": 1.0, "home": 0.8}.get(place_id, 1.0)
            if winter_dormant:
                loss_rate *= WINTER_DORMANT_MOISTURE_RATE
            new_h = max(0.0, start_h - loss_rate * hours)

        # Growth accumulates only while well-hydrated (> 25.0)
        if start_h > 25.0:
            loss_rate = {"yard": 1.5, "porch": 1.0, "home": 0.8}.get(place_id, 1.0)
            if winter_dormant:
                loss_rate *= WINTER_DORMANT_MOISTURE_RATE
            if new_h > 25.0 or (place_id == "yard" and weather in ("drizzle", "rain")):
                productive_hours = hours
            else:
                productive_hours = max(0.0, (start_h - 25.0) / loss_rate)
            light_factor = {"yard": 1.25, "porch": 1.1, "home": 0.85}.get(place_id, 1.0)
            growth_rate = 1.2 * light_factor
            if winter_dormant:
                growth_rate *= WINTER_DORMANT_GROWTH_RATE
            new_g = start_g + growth_rate * productive_hours
        else:
            new_g = start_g

    new_h_r = round(new_h, 4)
    new_g_r = round(new_g, 4)
    new_stage = _derive_plant_stage(new_h_r, new_g_r)
    new_seasonal = _plant_seasonal_state(season_key, new_h_r)
    now_str = format_iso(now_dt)
    prev_seasonal = plant.get("seasonal_state")

    changed = (
        abs(float(plant.get("hydration", 0.0)) - new_h_r) > 1e-6
        or abs(float(plant.get("growth_points", 0.0)) - new_g_r) > 1e-6
        or plant.get("stage") != new_stage
        or prev_seasonal != new_seasonal
    )
    plant["hydration"] = new_h_r
    plant["growth_points"] = new_g_r
    plant["stage"] = new_stage
    plant["seasonal_state"] = new_seasonal
    plant["last_anchor_at"] = now_str
    if _advance_plant_leaf_milestone(plant, previous_growth=start_g, now_dt=now_dt):
        changed = True
    return changed


def _reanchor_plant_segment(
    plant: dict[str, Any],
    *,
    old_weather: str,
    now_dt: datetime,
    season: str = "autumn",
) -> None:
    season_key = season if season in SEASON_KINDS else "autumn"
    if plant.get("segment_started_at") is not None:
        _settle_plant_in_place(plant, weather=old_weather, now_dt=now_dt, season=season_key)
    now_str = format_iso(now_dt)
    plant["segment_start_hydration"] = float(plant.get("hydration", 70.0))
    plant["segment_start_growth"] = float(plant.get("growth_points", 0.0))
    plant["segment_started_at"] = now_str
    plant["last_anchor_at"] = now_str
    plant["stage"] = _derive_plant_stage(plant["hydration"], plant["growth_points"])
    plant["seasonal_state"] = _plant_seasonal_state(
        season_key, float(plant.get("hydration", 70.0))
    )


# ---------------------------------------------------------------------------
# Ch.41 §四: Missable street-corner seasonal markets & physical residual traces
# ---------------------------------------------------------------------------


def extract_explicit_season(env: Optional[Mapping[str, Any]]) -> Optional[str]:
    """Return an explicit season override, or ``None`` for dynamic calendar season."""
    if not isinstance(env, Mapping):
        return None
    norm = _season_solar_pulse.normalize_season(env.get("season"))
    if norm is None:
        return None
    if env.get("season_explicit") is True:
        return norm
    if env.get("season_explicit") is False:
        return None
    if env.get("updated_at") is not None:
        return norm
    if "season_explicit" not in env:
        return norm
    return None


def _resolve_effective_season(env: Optional[Mapping[str, Any]], now_dt: datetime) -> str:
    explicit = extract_explicit_season(env)
    if explicit is not None:
        return explicit
    return _season_solar_pulse.resolve_effective_season(now_dt)[0]


def _weather_slot_key(local_dt: datetime) -> str:
    return f"{local_dt.date().isoformat()}:S{int(local_dt.hour) // 6}"


# ---------------------------------------------------------------------------
# Ch.41 §一: 雨停之后露天表面还要湿多久 —— 唯一需要的持久锚点
# ---------------------------------------------------------------------------
# 世界自己的天气记录只有「当前档位 + 它何时被写入」，缺一个可归因的**退雨时刻**，
# 于是"雨刚停、露天椅面还湿着"这件事就没有依据。这里补的最小东西只有一条：
# 在一场雨真的被换成非雨的那个环境写入里，记下这场雨什么时候开始、什么时候停，
# 以及它属于哪个世界。**不记逐分钟湿度**：湿度仍由既有的干燥规则
# （``BASE_MOISTURE_RATE_PER_HOUR`` + ``AIRFLOW_DRYING_MULTIPLIER`` + 同一组阈值）
# 从锚点算出来，读侧永远零写、不采样、不追写历史。
#
# 兼容：老存档没有 ``environment.surface_soak`` 这个键，本模块就不写它（不做迁移）；
# 读不到锚点的一方必须如实说"看不清"，不能拿"现在是晴天"倒推"刚才没下雨"。
RAINY_WEATHER_KINDS: tuple[str, ...] = ("drizzle", "rain")


def resolve_world_id_zero_write(day_root: Path | str) -> Optional[str]:
    """这个实例根自己认定属于哪个世界（零写；没有任何记录时是 ``None``）。"""

    try:
        paths = _instance_paths.resolve_instance_paths(Path(day_root))
    except Exception:  # noqa: BLE001 - 路径都解析不出来就没有归属可言
        return None
    loc_info = _instance_paths.read_canonical_world_location_zero_write(paths.day_root)
    wid = str(loc_info.get("world_id") or "").strip()
    if wid:
        return wid
    try:
        if paths.instance_json is not None and paths.instance_json.is_file() \
                and not paths.instance_json.is_symlink():
            doc = json.loads(paths.instance_json.read_text(encoding="utf-8"))
            if isinstance(doc, Mapping):
                wid = str(doc.get("world_id") or "").strip()
                if wid:
                    return wid
    except (OSError, ValueError):
        pass
    return None


def resolve_world_binding_id_zero_write(day_root: Path | str) -> str:
    """同 ``resolve_world_id_zero_write``，但按既有约定兜底到 ``shiomi_city``。

    锚点写入与读取必须用**同一条**解析，否则同一份根会在两个时刻给出两个世界。
    """
    return resolve_world_id_zero_write(day_root) or "shiomi_city"


def record_surface_soak_transition(
    env: dict[str, Any],
    *,
    old_weather: str,
    new_weather: str,
    new_airflow: str,
    now_str: str,
    world_id: Optional[str],
) -> None:
    """在既有的天气写入里顺手维护那条退雨锚点（只加可选元数据，不改其它字段）。

    只有三种真实情形会动它：

    1. 非雨 → 雨/毛毛雨：一场**新**的雨开始，起点是这次写入的时刻。
    2. 雨/毛毛雨 → 非雨：唯一写 ``ended_at`` 的时刻（真实转换点，不是读取时采样）。
    3. 非雨 → 非雨：一个字都不动——晴天重复写不能把"还要湿多久"的计时重置。

    ``soaked_at`` 用这**场雨**上一次被写进记录的时刻（``environment.updated_at``），
    那是真实数据，不是我们替它编的起始时间。
    """

    prev = env.get("surface_soak")
    spell = dict(prev) if isinstance(prev, Mapping) else {}
    was_wet = old_weather in RAINY_WEATHER_KINDS
    is_wet = new_weather in RAINY_WEATHER_KINDS

    if is_wet:
        if not was_wet or spell.get("ended_at"):
            env["surface_soak"] = {
                "world": world_id,
                "spell_weather": new_weather,
                "soaked_at": now_str,
                "ended_at": None,
                "airflow": new_airflow,
            }
            return
        # 这场雨还在下：保住它自己的起点，只跟着更新档位与气流。
        spell["world"] = world_id
        spell["spell_weather"] = new_weather
        spell["airflow"] = new_airflow
        env["surface_soak"] = spell
        return

    if was_wet:
        env["surface_soak"] = {
            "world": world_id,
            "spell_weather": str(spell.get("spell_weather") or old_weather),
            "soaked_at": (str(spell.get("soaked_at")).strip()
                          if spell.get("soaked_at") else env.get("updated_at")),
            "ended_at": now_str,
            # 退雨之后照这个气流干——干燥速率与这场雨的强度无关。
            "airflow": new_airflow,
        }
        return

    # 非雨 → 非雨：不重置、不追写、不伪造历史。


def _derive_seasonal_festival(
    state: Mapping[str, Any], now_dt: datetime
) -> dict[str, Any]:
    """Pure, zero-write seasonal-market read driven only by the world calendar.

    A street-corner market runs every month on the 12th and 24th, 10:00–18:00
    local.  For 48 hours after it closes, real physical traces remain (an un-taken-
    down lantern string and an old sorting/recycling crate).  Attendance is never
    fabricated: ``attended_firsthand`` only becomes True when the subject actually
    stood at ``street_corner`` during an active window and that festival key was
    recorded on real state by the journey commands.
    """
    env = state.get("environment")
    season = _resolve_effective_season(env if isinstance(env, Mapping) else None, now_dt)
    if season not in FESTIVAL_BY_SEASON:
        season = _season_solar_pulse.resolve_effective_season(now_dt)[0]

    tz = now_dt.tzinfo
    year, month = now_dt.year, now_dt.month
    phase = "quiet"
    festival_key: Optional[str] = None
    residual_traces: list[str] = []

    for day in FESTIVAL_EVENT_DAYS:
        event_day = datetime(year, month, day, tzinfo=tz)
        active_start = event_day.replace(hour=FESTIVAL_ACTIVE_START_HOUR)
        active_end = event_day.replace(hour=FESTIVAL_ACTIVE_END_HOUR)
        residual_end = active_end + timedelta(hours=FESTIVAL_RESIDUAL_HOURS)
        candidate_key = f"festival_{year:04d}{month:02d}{day:02d}"
        if active_start <= now_dt < active_end:
            phase = "active"
            festival_key = candidate_key
            break
        if active_end <= now_dt < residual_end:
            phase = "residual_traces"
            festival_key = candidate_key
            residual_traces = list(FESTIVAL_TRACE_ITEMS)
            break

    festival_name_cn = (
        FESTIVAL_BY_SEASON[season] if phase in ("active", "residual_traces") else None
    )

    public_life = state.get("public_life")
    attended_raw = (
        public_life.get("attended_festivals") if isinstance(public_life, Mapping) else None
    )
    attended = [str(x) for x in attended_raw] if isinstance(attended_raw, list) else []
    attended_firsthand = bool(festival_key is not None and festival_key in attended)

    if phase == "active":
        note_cn = f"街角正在办{festival_name_cn}"
        window_label_cn = f"每月十二日与二十四日上午十点到傍晚六点，街角有{festival_name_cn}"
    elif phase == "residual_traces":
        note_cn = "街角集市已经散了，檐下还留着纸灯笼串与回收箱"
        window_label_cn = "集市散了不到两天，街角还留着一点没撤干净的痕迹"
    else:
        note_cn = "街角这段时间没有集市"
        window_label_cn = "眼下街角没有集市，安静照常"

    return {
        "phase": phase,
        "season": season,
        "place_id": "street_corner",
        "festival_key": festival_key,
        "festival_name_cn": festival_name_cn,
        "residual_traces": residual_traces,
        "attended_firsthand": attended_firsthand,
        "attended_festivals": attended,
        "window_label_cn": window_label_cn,
        "note_cn": note_cn,
    }


def _record_festival_attendance_if_active(
    state: dict[str, Any], now_dt: datetime
) -> bool:
    """Record a firsthand festival visit only while standing at an active market.

    Called exclusively from the real journey commands (``start_journey`` /
    ``advance_or_turnback_journey``) so a plain read can never manufacture a
    shared experience.  Arriving during the leftover-trace window records
    nothing; the subject only sees the physical remains.
    """
    journey = state.get("journey")
    if not isinstance(journey, dict):
        return False
    if str(journey.get("current_place_id") or "") != "street_corner":
        return False
    info = _derive_seasonal_festival(state, now_dt)
    if info.get("phase") != "active":
        return False
    festival_key = info.get("festival_key")
    if not festival_key:
        return False
    public_life = state.get("public_life")
    if not isinstance(public_life, dict):
        return False
    attended = public_life.get("attended_festivals")
    if not isinstance(attended, list):
        attended = []
    if festival_key in attended:
        return False
    attended.append(festival_key)
    public_life["attended_festivals"] = attended
    return True


# ---------------------------------------------------------------------------
# Graph Pathfinding & Journey Settlement (Batch B)
# ---------------------------------------------------------------------------


def _build_route_legs(
    src: str,
    dst: str,
    *,
    branch_route_id: str = "open_shortcut",
) -> list[dict[str, Any]]:
    """Compute unique shortest path legs between src and dst using selected yard<->street branch."""
    if src == dst:
        return []
    if branch_route_id not in ("open_shortcut", "eaves_walkway"):
        branch_route_id = "open_shortcut"

    active_routes = [
        r for rid, r in ROUTES_CATALOG.items()
        if rid not in ("open_shortcut", "eaves_walkway") or rid == branch_route_id
    ]
    adj: dict[str, list[tuple[str, dict[str, Any]]]] = {pid: [] for pid in PLACES_BY_ID}
    for r in active_routes:
        a, b = r["endpoints"]
        adj[a].append((b, r))
        adj[b].append((a, r))

    queue: list[tuple[str, list[dict[str, Any]]]] = [(src, [])]
    seen = {src}
    while queue:
        node, path_so_far = queue.pop(0)
        if node == dst:
            return path_so_far
        for nxt, r in adj.get(node, []):
            if nxt in seen:
                continue
            seen.add(nxt)
            leg = {
                "from_place": node,
                "to_place": nxt,
                "route_id": r["route_id"],
                "duration_seconds": int(r["duration_seconds"]),
            }
            queue.append((nxt, path_so_far + [leg]))

    raise V04NeighborhoodError(
        "UNREACHABLE_PLACE", f"No path from {src!r} to {dst!r}", http_status=409
    )


def _mark_place_visited(state: dict[str, Any], place_id: str, visited_iso: str) -> None:
    place = state["places"].get(place_id)
    if place is not None:
        place["knowledge_status"] = "visited"
        place["last_visited_at"] = visited_iso
        place["visit_count"] = int(place.get("visit_count") or 0) + 1


def _add_discovered_roadblock(journey: dict[str, Any], route_id: str) -> None:
    discovered = list(journey.get("discovered_roadblocks") or [])
    if route_id not in discovered:
        discovered.append(route_id)
        journey["discovered_roadblocks"] = discovered


def _remove_discovered_roadblock(journey: dict[str, Any], route_id: str) -> None:
    discovered = [r for r in (journey.get("discovered_roadblocks") or []) if r != route_id]
    journey["discovered_roadblocks"] = discovered


def _is_route_really_blocked(state: Mapping[str, Any], route_id: str) -> bool:
    rb = (state.get("world_truth") or {}).get("roadblocks", {}).get(route_id)
    return bool(isinstance(rb, Mapping) and rb.get("blocked") is True)


# ---------------------------------------------------------------------------
# Ch.26 §一 / §三 / §四 / §七: Living Shopkeeper Helpers
# ---------------------------------------------------------------------------


def _default_shopkeeper_life() -> dict[str, Any]:
    task_key, task_cn = SHOPKEEPER_TASKS[0]
    return {
        "shopkeeper_name": SHOPKEEPER_NAME,
        "current_task": task_key,
        "current_task_cn": task_cn,
        "current_task_started_at": None,
        "ambient_changes": list(SHOPKEEPER_DEFAULT_AMBIENT_CHANGES),
        "privilege_boundary": SHOPKEEPER_PRIVILEGE_BOUNDARY,
        "private_room_knowledge": False,
        "remembered_interactions": [],
        "card_spot_suggestions": [],
        "heard_rumors": [],
    }


def _ensure_shopkeeper_life(bookstore: dict[str, Any]) -> dict[str, Any]:
    """Lazily normalize ``bookstore["shopkeeper_life"]`` on a mutable state copy.

    Legacy state files never gain this key on a read: projections operate on a
    deep copy, and only a real mutation persists the normalized substrate.
    """
    life = bookstore.get("shopkeeper_life")
    if not isinstance(life, dict):
        life = _default_shopkeeper_life()
        bookstore["shopkeeper_life"] = life
        return life
    for key, val in _default_shopkeeper_life().items():
        if key not in life:
            life[key] = copy.deepcopy(val)
    life["shopkeeper_name"] = SHOPKEEPER_NAME
    life["privilege_boundary"] = SHOPKEEPER_PRIVILEGE_BOUNDARY
    life["private_room_knowledge"] = False
    if not isinstance(life.get("ambient_changes"), list):
        life["ambient_changes"] = list(SHOPKEEPER_DEFAULT_AMBIENT_CHANGES)
    for key in ("remembered_interactions", "card_spot_suggestions", "heard_rumors"):
        if not isinstance(life.get(key), list):
            life[key] = []
    return life


def _shopkeeper_task_for(now_dt: datetime) -> tuple[str, str, datetime]:
    """Deterministic task rotation keyed purely on neighborhood wall-clock time."""
    abs_hours = now_dt.toordinal() * 24 + now_dt.hour
    slot = abs_hours // SHOPKEEPER_TASK_ROTATION_HOURS
    slot_abs_hours = slot * SHOPKEEPER_TASK_ROTATION_HOURS
    start_dt = datetime.fromordinal(slot_abs_hours // 24).replace(tzinfo=now_dt.tzinfo)
    start_dt = start_dt + timedelta(hours=slot_abs_hours % 24)
    key, task_cn = SHOPKEEPER_TASKS[slot % len(SHOPKEEPER_TASKS)]
    return key, task_cn, start_dt


def _append_shopkeeper_ambient(life: dict[str, Any], note_cn: str) -> None:
    changes = [str(x) for x in (life.get("ambient_changes") or []) if str(x).strip()]
    if note_cn in changes:
        changes.remove(note_cn)
    changes.append(note_cn)
    life["ambient_changes"] = changes[-MAX_SHOPKEEPER_AMBIENT_CHANGES:]


def _remember_shopkeeper_interaction(
    life: dict[str, Any], *, kind: str, ref_id: str, note_cn: str, at_iso: str
) -> None:
    """Append one concrete public-counter event; asymmetric facts only, no praise."""
    rows = [r for r in (life.get("remembered_interactions") or []) if isinstance(r, Mapping)]
    rows.append({"kind": kind, "ref_id": ref_id, "note_cn": note_cn, "at": at_iso})
    life["remembered_interactions"] = rows[-MAX_SHOPKEEPER_MEMORIES:]


def _default_counter_giveaways() -> dict[str, dict[str, Any]]:
    return {row["material_id"]: copy.deepcopy(row) for row in COUNTER_GIVEAWAY_STARTERS}


def _ensure_counter_giveaways(bookstore: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Lazily normalize the counter's give-away ledger on a mutable state copy.

    Legacy states never gain this key on a read; only a real counter hand-over
    persists it.  Existing stock is never reset when the starter list changes.
    """
    rows = bookstore.get("counter_giveaways")
    if not isinstance(rows, dict):
        rows = _default_counter_giveaways()
        bookstore["counter_giveaways"] = rows
        return rows
    for material_id, starter in _default_counter_giveaways().items():
        current = rows.get(material_id)
        if not isinstance(current, dict):
            rows[material_id] = starter
            continue
        for key, value in starter.items():
            current.setdefault(key, copy.deepcopy(value))
    return rows


def _read_counter_giveaways(bookstore: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """Zero-write read of the counter ledger, including any pack-declared extras."""
    raw = bookstore.get("counter_giveaways")
    out: dict[str, dict[str, Any]] = _default_counter_giveaways()
    if not isinstance(raw, Mapping):
        return out
    for material_id, starter in out.items():
        row = raw.get(material_id)
        if isinstance(row, Mapping):
            for key, value in row.items():
                starter[key] = copy.deepcopy(value)
    for material_id, row in raw.items():
        mid = str(material_id).strip()
        if mid and mid not in out and isinstance(row, Mapping):
            out[mid] = copy.deepcopy(dict(row))
    return out


# ---------------------------------------------------------------------------
# Resident-requested work: data-driven request config, version refs & decisions
# ---------------------------------------------------------------------------


def _config_text(value: Any, *, max_len: int) -> str:
    if not isinstance(value, str) or "\x00" in value:
        return ""
    return " ".join(value.split()).strip()[:max_len]


def _normalize_resident_request_config(item: Any) -> Optional[dict[str, Any]]:
    """One validated request declaration from ``objects.json``; invalid rows are skipped."""
    if not isinstance(item, Mapping):
        return None
    request_id = _config_text(item.get("request_id"), max_len=119)
    if not request_id or not ID_TOKEN_RE.fullmatch(request_id):
        return None
    title_cn = _config_text(item.get("title_cn"), max_len=120)
    if not title_cn:
        return None
    spec_cn = _config_text(item.get("spec_cn"), max_len=400)
    resident_id = _config_text(item.get("resident_id"), max_len=64) or SHOPKEEPER_ID
    resident_name_cn = _config_text(item.get("resident_name_cn"), max_len=48) or SHOPKEEPER_NAME
    kind = _config_text(item.get("kind"), max_len=40) or "description_card"
    spot_hint_cn = _config_text(item.get("spot_hint_cn"), max_len=120)
    created_at = _config_text(item.get("created_at"), max_len=64) or None
    return {
        "request_id": request_id,
        "resident_id": resident_id,
        "resident_name_cn": resident_name_cn,
        "title_cn": title_cn,
        "spec_cn": spec_cn,
        "kind": kind,
        "spot_hint_cn": spot_hint_cn,
        "created_at": created_at,
    }


def _read_resident_request_configs_zero_write(
    day_root: Path | str,
) -> list[dict[str, Any]]:
    """Read the active world package's ``resident_requests`` with zero disk writes."""
    try:
        paths = _instance_paths.resolve_instance_paths(Path(day_root))
        pkg_dir = paths.world_package_dir
    except Exception:  # noqa: BLE001 - an unreadable binding simply declares no requests
        pkg_dir = None
    if pkg_dir is None:
        try:
            pkg_dir = _instance_paths._locate_world_package_dir(Path(day_root))
        except Exception:  # noqa: BLE001
            pkg_dir = None
    if pkg_dir is None:
        return []
    try:
        doc = _read_optional_json_readonly(Path(pkg_dir) / "objects.json")
    except Exception:  # noqa: BLE001
        return []
    if not isinstance(doc, Mapping):
        return []
    raw_rows = doc.get(RESIDENT_REQUEST_CONFIG_KEY)
    if not isinstance(raw_rows, Sequence) or isinstance(raw_rows, (str, bytes)):
        return []
    out: list[dict[str, Any]] = []
    for item in raw_rows:
        normalized = _normalize_resident_request_config(item)
        if normalized is not None:
            out.append(normalized)
        if len(out) >= MAX_RESIDENT_REQUESTS:
            break
    return out


def _ensure_resident_requests(
    bookstore: dict[str, Any],
    configs: Sequence[Mapping[str, Any]],
) -> dict[str, dict[str, Any]]:
    """Lazily seed/normalize request rows on a mutable copy; never resets a decision."""
    rows = bookstore.get("resident_requests")
    if not isinstance(rows, dict):
        rows = {}
        bookstore["resident_requests"] = rows
    for cfg in configs:
        if not isinstance(cfg, Mapping):
            continue
        rid = str(cfg.get("request_id") or "").strip()
        if not rid or not ID_TOKEN_RE.fullmatch(rid):
            continue
        row = rows.get(rid)
        if not isinstance(row, dict):
            row = {
                "request_id": rid,
                "status": "open",
                "response_kind": None,
                "responded_at": None,
                "response_note_cn": "",
                "commitment_id": None,
                "deliveries": [],
                "adopted_delivery_id": None,
                "adopted_at": None,
                "created_at": cfg.get("created_at"),
                "updated_at": None,
            }
            rows[rid] = row
        # Descriptive fields stay data-driven; outcome fields are never reset.
        row["request_id"] = rid
        row["resident_id"] = str(cfg.get("resident_id") or SHOPKEEPER_ID)
        row["resident_name_cn"] = str(cfg.get("resident_name_cn") or SHOPKEEPER_NAME)
        row["title_cn"] = str(cfg.get("title_cn") or rid)
        row["spec_cn"] = str(cfg.get("spec_cn") or "")
        row["kind"] = str(cfg.get("kind") or "description_card")
        row["spot_hint_cn"] = str(cfg.get("spot_hint_cn") or "")
        row.setdefault("status", "open")
        row.setdefault("response_kind", None)
        row.setdefault("responded_at", None)
        row.setdefault("response_note_cn", "")
        row.setdefault("commitment_id", None)
        row.setdefault("adopted_delivery_id", None)
        row.setdefault("adopted_at", None)
        if not isinstance(row.get("deliveries"), list):
            row["deliveries"] = []
        if row.get("created_at") is None:
            row["created_at"] = cfg.get("created_at")
    return rows


def _request_delivery_view(row: Mapping[str, Any]) -> dict[str, Any]:
    """A delivery row contains only immutable version refs; never a work body."""
    return {
        "delivery_id": row.get("delivery_id"),
        "artifact_id": row.get("artifact_id"),
        "version_id": row.get("version_id"),
        "version_number": row.get("version_number"),
        "title_cn": row.get("title_cn"),
        "delivered_at": row.get("delivered_at"),
        "status": row.get("status"),
        "decision": row.get("decision"),
        "decided_at": row.get("decided_at"),
        "private_text_copied": False,
    }


def _project_resident_requests(bookstore: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Project request rows in a deterministic order with private text impossible."""
    rows = bookstore.get("resident_requests")
    if not isinstance(rows, Mapping):
        return []
    out: list[dict[str, Any]] = []
    for rid in sorted(str(key) for key in rows.keys()):
        row = rows.get(rid)
        if not isinstance(row, Mapping):
            continue
        deliveries = [
            _request_delivery_view(item)
            for item in (row.get("deliveries") or [])
            if isinstance(item, Mapping)
        ][-MAX_REQUEST_DELIVERIES:]
        adopted_delivery_id = row.get("adopted_delivery_id")
        adopted_ref = next(
            (
                {
                    "delivery_id": item.get("delivery_id"),
                    "artifact_id": item.get("artifact_id"),
                    "version_id": item.get("version_id"),
                    "version_number": item.get("version_number"),
                    "title_cn": item.get("title_cn"),
                }
                for item in deliveries
                if accepted_delivery_id(item) == adopted_delivery_id
            ),
            None,
        )
        out.append({
            "request_id": rid,
            "resident_id": row.get("resident_id"),
            "resident_name_cn": row.get("resident_name_cn"),
            "title_cn": row.get("title_cn"),
            "spec_cn": row.get("spec_cn"),
            "kind": row.get("kind"),
            "spot_hint_cn": row.get("spot_hint_cn"),
            "status": row.get("status"),
            "response_kind": row.get("response_kind"),
            "responded_at": row.get("responded_at"),
            "response_note_cn": row.get("response_note_cn") or "",
            "commitment_id": row.get("commitment_id"),
            "created_at": row.get("created_at"),
            "updated_at": row.get("updated_at"),
            "deliveries": deliveries,
            "adopted_delivery_id": adopted_delivery_id,
            "adopted_at": row.get("adopted_at"),
            "adopted_version_ref": adopted_ref,
            "private_text_copied": False,
        })
    return out


def accepted_delivery_id(item: Mapping[str, Any]) -> Any:
    """Small helper kept explicit so the projection never compares a ref to a body."""
    return item.get("delivery_id")


def read_resident_requests_zero_write(
    day_root: Path | str,
    *,
    now_iso: str | datetime | None = None,
    preloaded_state: Optional[Mapping[str, Any]] = None,
) -> list[dict[str, Any]]:
    """Zero-write projection of configured + persisted resident requests."""
    root = Path(day_root)
    if preloaded_state is not None:
        state = copy.deepcopy(dict(preloaded_state))
    else:
        state, _exists = load_state_readonly(root)
    public_life = state.get("public_life") if isinstance(state.get("public_life"), Mapping) else {}
    bookstore = public_life.get("bookstore") if isinstance(public_life, Mapping) else None
    if not isinstance(bookstore, dict):
        bookstore = {}
    _ensure_resident_requests(bookstore, _read_resident_request_configs_zero_write(root))
    return _project_resident_requests(bookstore)


# ---------------------------------------------------------------------------
# v0.4 §42 Return handoff boxes: generic config discovery, validation & intake
# ---------------------------------------------------------------------------

_RETURN_BOX_RECIPIENT_RINGS: dict[str, str] = {
    SHOPKEEPER_ID: "bookstore",
    "bookstore": "bookstore",
    "bookstore_return_box": "bookstore",
    CAFE_RESIDENT_ID: "cafe",
    "cafe": "cafe",
    "community_shared_shelf": "shared_shelf",
    "shared_shelf": "shared_shelf",
}
_RETURN_BOX_DEFAULT_RECIPIENT_BY_RING: dict[str, tuple[str, str]] = {
    "bookstore": (SHOPKEEPER_ID, SHOPKEEPER_NAME),
    "cafe": (CAFE_RESIDENT_ID, CAFE_RESIDENT_NAME),
    "shared_shelf": ("community_shared_shelf", "街角共享架"),
}


def _read_world_package_objects_zero_write(day_root: Path | str) -> list[dict[str, Any]]:
    """Read raw objects from the active world package objects.json with zero writes."""
    base = Path(day_root)
    candidates: list[Path] = []
    try:
        paths = _instance_paths.resolve_instance_paths(base)
        if paths.world_package_dir is not None:
            candidates.append(Path(paths.world_package_dir) / "objects.json")
    except Exception:  # noqa: BLE001
        pass
    try:
        located = _instance_paths._locate_world_package_dir(base)
        if located is not None:
            candidates.append(Path(located) / "objects.json")
    except Exception:  # noqa: BLE001
        pass
    for rel in (
        ("world_package", "objects.json"),
        ("world", "objects.json"),
        ("objects.json",),
        ("one-day", "world-home", "package", "objects.json"),
    ):
        candidates.append(base.joinpath(*rel))

    seen_paths: set[str] = set()
    rows: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for path in candidates:
        key = str(path)
        if key in seen_paths:
            continue
        seen_paths.add(key)
        doc = _read_optional_json_readonly(path)
        if not isinstance(doc, Mapping):
            continue
        raw_objs = doc.get("objects")
        if isinstance(raw_objs, Mapping):
            iter_objs = [
                dict(v, object_id=v.get("object_id") or k)
                for k, v in raw_objs.items()
                if isinstance(v, Mapping)
            ]
        elif isinstance(raw_objs, Sequence) and not isinstance(raw_objs, (str, bytes)):
            iter_objs = [dict(v) for v in raw_objs if isinstance(v, Mapping)]
        else:
            continue
        for item in iter_objs:
            oid = str(item.get("object_id") or item.get("id") or "").strip()
            if not oid or oid in seen_ids:
                continue
            seen_ids.add(oid)
            rows.append(item)
        if rows:
            break
    return rows


def _resolve_box_reachable_places(
    raw_loc: str,
    *,
    day_root: Path,
    extra_aliases: Sequence[Any] = (),
) -> tuple[str, tuple[str, ...]]:
    """Map raw world location_id to canonical v04 place id and reachable aliases."""
    aliases: list[str] = []
    loc_clean = str(raw_loc or "").strip()
    mapped_v04 = ""
    if loc_clean:
        aliases.append(loc_clean)
        try:
            mapped = _instance_paths.map_world_place_to_slices(loc_clean, root=day_root)
            if isinstance(mapped, Mapping):
                mapped_v04 = str(mapped.get("v04_place_id") or "").strip()
        except Exception:  # noqa: BLE001
            mapped_v04 = ""
    if mapped_v04 and mapped_v04 not in aliases:
        aliases.append(mapped_v04)
    for raw_alias in extra_aliases:
        token = str(raw_alias or "").strip()
        if token and token not in aliases:
            aliases.append(token)
    v04_place = mapped_v04 or (aliases[0] if aliases else "")
    if v04_place not in PLACES_BY_ID:
        for cand in aliases:
            if cand in PLACES_BY_ID:
                v04_place = cand
                break
    return v04_place, tuple(aliases)


def _normalize_return_handoff_box(
    obj: Mapping[str, Any],
    *,
    day_root: Path,
) -> Optional[dict[str, Any]]:
    """Normalize one return-box declaration from generic world config (zero hardcoding)."""
    kind = str(obj.get("kind") or obj.get("category") or obj.get("type") or "").strip().lower()
    rh = obj.get("return_handoff") if isinstance(obj.get("return_handoff"), Mapping) else {}
    rr = obj.get("receive_rule") if isinstance(obj.get("receive_rule"), Mapping) else {}
    if kind != "return_box" and not rh and not rr:
        return None
    box_id = str(obj.get("object_id") or obj.get("id") or "").strip()
    if not box_id or not ID_TOKEN_RE.fullmatch(box_id):
        return None
    label_cn = str(
        obj.get("name") or obj.get("label_cn") or obj.get("label") or box_id
    ).strip()[:64] or box_id
    raw_loc = str(
        rh.get("location_id") or obj.get("location_id") or obj.get("room_id") or ""
    ).strip()
    extra_aliases = rh.get("v04_place_aliases") if isinstance(rh.get("v04_place_aliases"), Sequence) else ()
    if isinstance(extra_aliases, (str, bytes)):
        extra_aliases = ()
    v04_place, reachable_places = _resolve_box_reachable_places(
        raw_loc, day_root=day_root, extra_aliases=extra_aliases
    )

    raw_cap = rh.get("capacity_slots")
    if raw_cap is None:
        raw_cap = rh.get("capacity")
    if raw_cap is None:
        raw_cap = obj.get("capacity_slots")
    if raw_cap is None:
        raw_cap = obj.get("capacity")
    if isinstance(raw_cap, int) and not isinstance(raw_cap, bool) and raw_cap >= 0:
        capacity_slots = min(64, int(raw_cap))
    else:
        capacity_slots = 4

    recipient_id = str(
        rh.get("recipient_id") or rr.get("recipient_id") or obj.get("recipient_id") or ""
    ).strip()
    accepts: list[str] = []
    raw_accepts = rh.get("accepts_rings")
    if isinstance(raw_accepts, Sequence) and not isinstance(raw_accepts, (str, bytes)):
        for ring in raw_accepts:
            tok = str(ring or "").strip()
            if tok and tok not in accepts:
                accepts.append(tok)
    single_ring = str(
        rh.get("source_ring") or rr.get("source_ring") or obj.get("source_ring") or ""
    ).strip()
    if single_ring and single_ring not in accepts:
        accepts.append(single_ring)
    if not accepts and recipient_id:
        inferred = _RETURN_BOX_RECIPIENT_RINGS.get(recipient_id)
        if inferred:
            accepts.append(inferred)

    source_ring = accepts[0] if accepts else ""
    if not recipient_id and source_ring in _RETURN_BOX_DEFAULT_RECIPIENT_BY_RING:
        recipient_id = _RETURN_BOX_DEFAULT_RECIPIENT_BY_RING[source_ring][0]
    default_rec_name = _RETURN_BOX_DEFAULT_RECIPIENT_BY_RING.get(source_ring, (recipient_id, recipient_id))[1]
    recipient_name_cn = str(
        rh.get("recipient_name_cn") or rr.get("recipient_name_cn") or default_rec_name or recipient_id
    ).strip()
    after_hours_only = bool(rh.get("after_hours_only", True))
    if "accessible_when_closed" in rh:
        accessible_when_closed = bool(rh.get("accessible_when_closed"))
    elif "accessible_when_closed" in obj:
        accessible_when_closed = bool(obj.get("accessible_when_closed"))
    else:
        accessible_when_closed = True

    return {
        "box_id": box_id,
        "label_cn": label_cn,
        "location_id": raw_loc or v04_place,
        "v04_place_id": v04_place,
        "reachable_places": list(reachable_places),
        "capacity_slots": capacity_slots,
        "recipient_id": recipient_id,
        "recipient_name_cn": recipient_name_cn,
        "source_ring": source_ring,
        "accepts_rings": accepts,
        "after_hours_only": after_hours_only,
        "accessible_when_closed": accessible_when_closed,
    }


def read_return_handoff_boxes_zero_write(day_root: Path | str) -> list[dict[str, Any]]:
    """Discover declared return handoff boxes from world package config, zero-write."""
    root = Path(day_root)
    boxes: list[dict[str, Any]] = []
    seen: set[str] = set()
    for raw_obj in _read_world_package_objects_zero_write(root):
        norm = _normalize_return_handoff_box(raw_obj, day_root=root)
        if norm is None or norm["box_id"] in seen:
            continue
        seen.add(norm["box_id"])
        boxes.append(norm)
    return boxes


def recipient_availability_zero_write(
    day_root: Path | str,
    *,
    source_ring: str = "",
    recipient_id: str = "",
    now_iso: Optional[str | datetime] = None,
) -> dict[str, Any]:
    """Read authoritative resident/venue availability for a return recipient, zero-write."""
    root = Path(day_root)
    now_dt = resolve_now_readonly(root, now_iso)
    ring = str(source_ring or "").strip() or _RETURN_BOX_RECIPIENT_RINGS.get(str(recipient_id or "").strip(), "")
    rec_id = str(recipient_id or "").strip()
    if ring == "cafe" or rec_id == CAFE_RESIDENT_ID:
        cafe = project_second_resident_zero_write(root, now_iso=now_dt)
        open_now = bool(cafe.get("is_open_now"))
        at_counter = bool(cafe.get("at_counter"))
        return {
            "source_ring": "cafe",
            "recipient_id": CAFE_RESIDENT_ID,
            "is_open_now": open_now,
            "at_counter": at_counter,
            "available_now": bool(open_now and at_counter),
            "open_window": CAFE_OPEN_WINDOW,
            "observed_at": format_iso(now_dt),
        }
    if ring == "shared_shelf" or rec_id == "community_shared_shelf":
        return {
            "source_ring": "shared_shelf",
            "recipient_id": "community_shared_shelf",
            "is_open_now": True,
            "at_counter": True,
            "available_now": True,
            "open_window": None,
            "observed_at": format_iso(now_dt),
        }
    open_now = _is_bookstore_open(now_dt)
    return {
        "source_ring": "bookstore",
        "recipient_id": SHOPKEEPER_ID,
        "is_open_now": open_now,
        "at_counter": open_now,
        "available_now": bool(open_now),
        "open_window": "10:00-19:00",
        "observed_at": format_iso(now_dt),
    }


def _read_matter_return_box_contents_zero_write(
    day_root: Path | str,
) -> tuple[bool, dict[str, list[dict[str, Any]]]]:
    """Read active objects grouped by parent_id from v08_matter_space.json, zero-write."""
    path = Path(day_root) / STATE_DIRNAME / "v08_matter_space.json"
    doc = _read_optional_json_readonly(path)
    if not isinstance(doc, Mapping):
        return False, {}
    objs = doc.get("matter_objects")
    if not isinstance(objs, Mapping):
        return True, {}
    by_parent: dict[str, list[dict[str, Any]]] = {}
    for oid in sorted(str(k) for k in objs.keys()):
        obj = objs.get(oid)
        if not isinstance(obj, Mapping):
            continue
        if obj.get("discarded") or obj.get("consumed") or obj.get("returned_out"):
            continue
        pid = str(obj.get("parent_id") or "").strip()
        if not pid:
            continue
        by_parent.setdefault(pid, []).append(dict(obj))
    return True, by_parent


def _box_occupied_count_zero_write(
    state: Mapping[str, Any],
    day_root: Path | str,
    box_id: str,
) -> tuple[int, list[dict[str, Any]]]:
    """Count physical + pending occupants inside ``box_id``, strictly zero-write."""
    _has_matter, by_parent = _read_matter_return_box_contents_zero_write(day_root)
    physical = list(by_parent.get(box_id) or [])
    mirrored_loan_ids: set[str] = set()
    for row in physical:
        meta = row.get("loan_meta")
        if isinstance(meta, Mapping) and meta.get("neighborhood_item_id"):
            mirrored_loan_ids.add(str(meta["neighborhood_item_id"]))

    pending_rows = list(physical)
    pl = state.get("public_life") if isinstance(state.get("public_life"), Mapping) else {}
    books = ((pl.get("bookstore") or {}).get("books")) if isinstance(pl.get("bookstore"), Mapping) else {}
    shelf = ((pl.get("shared_shelf") or {}).get("items")) if isinstance(pl.get("shared_shelf"), Mapping) else {}
    for ring, coll in (("bookstore", books), ("shared_shelf", shelf)):
        if not isinstance(coll, Mapping):
            continue
        for item_id in sorted(str(k) for k in coll.keys()):
            row = coll.get(item_id)
            if not isinstance(row, Mapping) or str(row.get("status") or "") != "return_box_pending":
                continue
            assigned = str(row.get("return_box_id") or row.get("holder") or "").strip()
            if assigned != box_id:
                continue
            if item_id in mirrored_loan_ids:
                continue
            pending_rows.append({
                "object_id": f"nb_{ring}_{item_id}",
                "label_cn": str(row.get("title") or row.get("name") or item_id),
                "loan_meta": {
                    "source_ring": ring,
                    "neighborhood_item_id": item_id,
                    "loan_status": "return_box_pending",
                    "return_box_id": box_id,
                    "returned_at": row.get("returned_at"),
                    "shopkeeper_received": bool(row.get("shopkeeper_received")),
                },
            })
    return len(pending_rows), pending_rows


def _box_accepts_loan(box: Mapping[str, Any], *, source_ring: str, recipient_id: str = "") -> bool:
    accepts = [str(r) for r in (box.get("accepts_rings") or ()) if str(r)]
    box_rec = str(box.get("recipient_id") or "").strip()
    if accepts and source_ring not in accepts:
        return False
    if recipient_id and box_rec and recipient_id != box_rec:
        return False
    if not accepts:
        if not box_rec:
            return False
        expected_rec = _RETURN_BOX_DEFAULT_RECIPIENT_BY_RING.get(source_ring, ("", ""))[0]
        if expected_rec and box_rec != expected_rec:
            return False
    return True


def _resolve_target_return_box(
    root: Path,
    *,
    source_ring: str,
    return_box_id: Optional[str],
    ret_loc: Optional[str],
    presence: Optional[Mapping[str, Any]] = None,
) -> Optional[dict[str, Any]]:
    boxes = read_return_handoff_boxes_zero_write(root)
    if return_box_id is not None:
        matched = next((b for b in boxes if b["box_id"] == return_box_id), None)
        if matched is None:
            raise V04NeighborhoodError(
                "RETURN_BOX_NOT_FOUND",
                f"Return box {return_box_id!r} is not declared in the world package",
                http_status=404,
            )
        return matched
    if not boxes:
        return None
    cur_place = str((presence or {}).get("place_id") or ret_loc or "").strip()
    matching = [b for b in boxes if _box_accepts_loan(b, source_ring=source_ring)]
    if cur_place:
        at_place = [b for b in matching if cur_place in (b.get("reachable_places") or ())]
        if at_place:
            return at_place[0]
    if matching:
        return matching[0]
    return boxes[0]


def project_return_handoff_boxes_zero_write(
    state: Mapping[str, Any],
    day_root: Path | str,
    *,
    now_dt: datetime,
) -> list[dict[str, Any]]:
    """Project declared return boxes with pending vs received item separation, zero-write."""
    root = Path(day_root)
    boxes = read_return_handoff_boxes_zero_write(root)
    if not boxes:
        return []
    pl = state.get("public_life") if isinstance(state.get("public_life"), Mapping) else {}
    books = ((pl.get("bookstore") or {}).get("books")) if isinstance(pl.get("bookstore"), Mapping) else {}
    shelf = ((pl.get("shared_shelf") or {}).get("items")) if isinstance(pl.get("shared_shelf"), Mapping) else {}

    out: list[dict[str, Any]] = []
    for box in boxes:
        bid = str(box["box_id"])
        cap = int(box["capacity_slots"])
        occ_count, raw_occ = _box_occupied_count_zero_write(state, root, bid)
        avail = recipient_availability_zero_write(
            root,
            source_ring=str(box.get("source_ring") or ""),
            recipient_id=str(box.get("recipient_id") or ""),
            now_iso=now_dt,
        )
        pending_items: list[dict[str, Any]] = []
        for entry in raw_occ:
            meta = entry.get("loan_meta") if isinstance(entry.get("loan_meta"), Mapping) else {}
            item_id = str(meta.get("neighborhood_item_id") or entry.get("object_id") or "")
            pending_items.append({
                "object_id": str(entry.get("object_id") or ""),
                "item_id": item_id,
                "label_cn": str(entry.get("label_cn") or item_id),
                "source_ring": str(meta.get("source_ring") or box.get("source_ring") or ""),
                "loan_status": "return_box_pending",
                "receipt_state": "in_box_pending",
                "return_box_id": bid,
                "shopkeeper_received": False,
                "resident_received": False,
                "returned_at": meta.get("returned_at"),
            })

        received_items: list[dict[str, Any]] = []
        for ring, coll in (("bookstore", books), ("shared_shelf", shelf)):
            if not isinstance(coll, Mapping):
                continue
            for item_id in sorted(str(k) for k in coll.keys()):
                row = coll.get(item_id)
                if not isinstance(row, Mapping):
                    continue
                if not row.get("shopkeeper_received"):
                    continue
                if str(row.get("received_from_return_box_id") or "") != bid:
                    continue
                received_items.append({
                    "object_id": f"nb_{ring}_{item_id}",
                    "item_id": item_id,
                    "label_cn": str(row.get("title") or row.get("name") or item_id),
                    "source_ring": ring,
                    "loan_status": "returned_received",
                    "receipt_state": "resident_received",
                    "return_box_id": bid,
                    "shopkeeper_received": True,
                    "resident_received": True,
                    "returned_at": row.get("returned_at"),
                    "received_at": row.get("received_at"),
                })

        is_full = occ_count >= cap
        can_drop = (
            not is_full
            and (bool(box.get("accessible_when_closed", True)) or bool(avail["available_now"]))
            and (not bool(box.get("after_hours_only", True)) or not bool(avail["available_now"]))
        )
        out.append({
            "box_id": bid,
            "label_cn": box["label_cn"],
            "location_id": box["location_id"],
            "v04_place_id": box["v04_place_id"],
            "reachable_places": list(box["reachable_places"]),
            "recipient_id": box["recipient_id"],
            "recipient_name_cn": box["recipient_name_cn"],
            "source_ring": box["source_ring"],
            "accepts_rings": list(box["accepts_rings"]),
            "capacity_slots": cap,
            "occupied_count": occ_count,
            "remaining_slots": max(0, cap - occ_count),
            "is_full": is_full,
            "after_hours_only": bool(box.get("after_hours_only", True)),
            "accessible_when_closed": bool(box.get("accessible_when_closed", True)),
            "recipient_available_now": bool(avail["available_now"]),
            "dropoff_available_now": bool(can_drop),
            "pending_count": len(pending_items),
            "received_count": len(received_items),
            "pending_items": pending_items,
            "received_items": received_items,
            "resident_awareness_inferred": False,
        })
    return out


def _find_resident_request(
    rows: Mapping[str, Any], request_id: str
) -> dict[str, Any]:
    row = rows.get(request_id)
    if not isinstance(row, dict):
        raise V04NeighborhoodError(
            "RESIDENT_REQUEST_NOT_FOUND", f"Unknown resident request {request_id!r}", http_status=404
        )
    return row


def _reject_private_text_in_request_payload(payload: Mapping[str, Any]) -> None:
    for key in RESIDENT_REQUEST_PRIVATE_TEXT_KEYS:
        if payload.get(key) is not None:
            raise V04NeighborhoodError(
                "INVALID_FIELDS",
                f"{key} is not accepted here: the world owner stores only an immutable version reference",
                http_status=400,
            )


def _create_request_commitment(
    day_root: Path | str,
    request: Mapping[str, Any],
    *,
    now_dt: datetime,
    accept_note_cn: str = "",
) -> tuple[str, bool]:
    """Create (or replay) the one commitment an explicit acceptance forms."""
    try:
        from components.world.scripts import world_commitments_engine as _wce
    except ImportError:  # pragma: no cover - flat script import fallback
        import world_commitments_engine as _wce  # type: ignore[no-redef]

    operation_key = _stable_id("reqwork_accept", request.get("request_id"))[:120]
    try:
        result = _wce.create_commitment(
            day_root,
            {
                "kind": "REQUESTED_WORK_DELIVERY",
                "title_cn": str(request.get("title_cn") or request.get("request_id") or "居民的需求"),
                "npc_id": "bookstore_keeper",
                "venue_id": "bookstore",
                "requested_by": "npc",
                "source_ref": str(request.get("request_id") or ""),
                "item_id": str(request.get("request_id") or ""),
                "request_spec_cn": str(request.get("spec_cn") or ""),
                "accept_note_cn": accept_note_cn,
            },
            actor_side="subject",
            operation_key=operation_key,
            now_iso=format_iso(now_dt),
        )
    except Exception as exc:  # noqa: BLE001 - a refused owner is a named refusal, not a fake success
        raise V04NeighborhoodError(
            "COMMITMENT_OWNER_FAILED",
            f"commitment owner refused the acceptance: {type(exc).__name__}: {exc}"[:240],
            http_status=503,
        ) from exc
    commitment_id = str(result.get("commitment_id") or "").strip()
    if not commitment_id:
        raise V04NeighborhoodError(
            "COMMITMENT_OWNER_FAILED",
            "commitment owner returned no commitment_id",
            http_status=503,
        )
    return commitment_id, bool(result.get("already_applied"))


def _requested_work_display_entry(
    request: Mapping[str, Any], delivery: Mapping[str, Any], *, now_str: str
) -> dict[str, Any]:
    """The exact immutable version reference the existing display owner keeps."""
    return {
        "display_kind": "requested_work",
        "request_id": request.get("request_id"),
        "delivery_id": delivery.get("delivery_id"),
        "artifact_id": delivery.get("artifact_id"),
        "version_id": delivery.get("version_id"),
        "version_number": delivery.get("version_number"),
        "title": delivery.get("title_cn") or request.get("title_cn"),
        "displayed_revision": delivery.get("version_number"),
        # No text field at all: the display is a reference to the owner's version.
        "displayed_text": None,
        "private_draft_exposed": False,
        "private_text_copied": False,
        "submitted_at": now_str,
        "resident_adopted_at": now_str,
    }


def _set_request_display_ref(
    bookstore: dict[str, Any],
    request: Mapping[str, Any],
    delivery: Mapping[str, Any],
    *,
    now_str: str,
) -> None:
    """Publish exactly the selected version and remove any older request display."""
    existing = [
        row for row in (bookstore.get("display_cards") or [])
        if isinstance(row, Mapping)
        and not (
            str(row.get("display_kind") or "") == "requested_work"
            and str(row.get("request_id") or "") == str(request.get("request_id") or "")
        )
    ]
    existing.append(_requested_work_display_entry(request, delivery, now_str=now_str))
    bookstore["display_cards"] = existing


def _remove_request_display_ref(bookstore: dict[str, Any], request: Mapping[str, Any]) -> None:
    bookstore["display_cards"] = [
        row for row in (bookstore.get("display_cards") or [])
        if isinstance(row, Mapping)
        and not (
            str(row.get("display_kind") or "") == "requested_work"
            and str(row.get("request_id") or "") == str(request.get("request_id") or "")
        )
    ]


def _apply_requested_delivery_decision(
    bookstore: dict[str, Any],
    request: dict[str, Any],
    delivery: dict[str, Any],
    *,
    outcome: str,
    now_str: str,
) -> bool:
    """Apply one resident decision to the world copy; True when it already matched."""
    status_by_outcome = {"adopt": "adopted", "hold": "held", "reject": "rejected"}
    delivery_status = status_by_outcome[outcome]
    if delivery.get("decision") == outcome and request.get("status") == delivery_status:
        return True
    delivery["decision"] = outcome
    delivery["status"] = delivery_status
    delivery["decided_at"] = now_str
    request["status"] = delivery_status
    request["updated_at"] = now_str
    if outcome == "adopt":
        request["adopted_delivery_id"] = delivery.get("delivery_id")
        request["adopted_at"] = now_str
        _set_request_display_ref(bookstore, request, delivery, now_str=now_str)
    else:
        if request.get("adopted_delivery_id") == delivery.get("delivery_id"):
            request["adopted_delivery_id"] = None
            request["adopted_at"] = None
        _remove_request_display_ref(bookstore, request)
    return False


def _same_local_day(value: Any, now_dt: datetime) -> bool:
    if not value:
        return False
    try:
        at_dt = parse_iso_moment(value, field_name="last_given_at")
    except V04NeighborhoodError:
        return False
    return at_dt.astimezone(now_dt.tzinfo).date() == now_dt.date()


def _project_counter_giveaways(
    bookstore: Mapping[str, Any],
    *,
    now_dt: datetime,
    open_now: bool,
    at_counter: bool,
) -> list[dict[str, Any]]:
    """Project only what the counter can honestly say about free offcuts."""
    rows = _read_counter_giveaways(bookstore)
    out: list[dict[str, Any]] = []
    for material_id in sorted(rows):
        row = rows[material_id]
        remaining = max(0, int(row.get("remaining_units") or 0))
        taken_today = _same_local_day(row.get("last_given_at"), now_dt)
        out.append({
            "material_id": material_id,
            "label_cn": str(row.get("label_cn") or material_id),
            "item_kind": str(row.get("item_kind") or "paper"),
            "paper_like": bool(row.get("paper_like")),
            "remaining_units": remaining,
            "given_units": int(row.get("given_units") or 0),
            "taken_today": taken_today,
            "available_now": bool(open_now and at_counter and remaining > 0 and not taken_today),
            "handover_place_id": "bookstore",
            "handed_by": SHOPKEEPER_NAME,
            "payment_required": False,
            "price_jpy": 0,
            "is_loan": False,
            "due_at": None,
            "relationship_changed": False,
            "debt_created": False,
            "last_given_at": row.get("last_given_at"),
            "last_given_to": row.get("last_given_to"),
        })
    return out


def _card_spot_auto_outcome(suggestion_id: str) -> str:
    digest = hashlib.sha256(str(suggestion_id).encode("utf-8")).hexdigest()
    return "adopted" if int(digest[:8], 16) % 2 == 0 else "relocated"


def _resolve_card_spot_suggestion(
    suggestion: dict[str, Any],
    now_dt: datetime,
    *,
    life: dict[str, Any],
    outcome: Optional[str] = None,
    reason_cn: Optional[str] = None,
) -> bool:
    """Resolve one pending suggestion with a grounded physical reason only."""
    chosen = outcome or _card_spot_auto_outcome(str(suggestion.get("suggestion_id") or ""))
    if chosen not in ("adopted", "relocated"):
        return False
    if not reason_cn:
        reason_cn = (
            CARD_SPOT_ADOPTED_REASON_CN
            if chosen == "adopted"
            else CARD_SPOT_RELOCATED_REASON_CN
        )
    suggestion["status"] = chosen
    suggestion["outcome_reason_cn"] = str(reason_cn)
    suggestion["resolved_at"] = format_iso(now_dt)
    if chosen == "adopted":
        _append_shopkeeper_ambient(
            life, f"柜台边的说明卡摆进了{suggestion.get('spot_note') or '他挑的位置'}"
        )
    else:
        _append_shopkeeper_ambient(life, "说明卡从原位置挪到了柜台斜架，免得挡住摄影集书脊")
    return True


def _settle_shopkeeper_life_in_place(
    state: dict[str, Any], now_dt: datetime
) -> dict[str, int]:
    """Rotate the shopkeeper's current task and auto-resolve card spots after 24h.

    Only ever touches an already-present ``shopkeeper_life`` substrate so a
    legacy file stays byte-identical on plain advance/projection reads.
    """
    counts = {"task_rotated": 0, "card_spots_decided": 0}
    b_store = (state.get("public_life") or {}).get("bookstore")
    if not isinstance(b_store, dict) or not isinstance(b_store.get("shopkeeper_life"), dict):
        return counts
    life = _ensure_shopkeeper_life(b_store)

    task_key, task_cn, start_dt = _shopkeeper_task_for(now_dt)
    start_iso = format_iso(start_dt)
    if life.get("current_task") != task_key:
        life["current_task"] = task_key
        life["current_task_cn"] = task_cn
        life["current_task_started_at"] = start_iso
        counts["task_rotated"] = 1
    elif life.get("current_task_started_at") != start_iso:
        life["current_task_started_at"] = start_iso

    if _is_bookstore_open(now_dt):
        for suggestion in life.get("card_spot_suggestions") or []:
            if not isinstance(suggestion, dict):
                continue
            if suggestion.get("status") != "pending_shopkeeper_review":
                continue
            raw_at = suggestion.get("suggested_at")
            if not raw_at:
                continue
            try:
                suggested_dt = parse_iso_moment(raw_at, field_name="suggested_at")
            except V04NeighborhoodError:
                continue
            if now_dt - suggested_dt >= timedelta(hours=CARD_SPOT_AUTO_DECIDE_HOURS):
                if _resolve_card_spot_suggestion(suggestion, now_dt, life=life):
                    counts["card_spots_decided"] += 1
    return counts


def _is_cafe_open(now_dt: datetime) -> bool:
    local = _world_local_wall_clock(now_dt)
    cur_min = local.hour * 60 + local.minute
    return CAFE_OPEN_START_MIN <= cur_min < CAFE_OPEN_END_MIN


def _cafe_phase_for(now_dt: datetime) -> tuple[str, str, datetime, bool]:
    """Independent 3-hour schedule for Saeki Aoi, offset from Nukui Shinichi's clock.

    Wall-clock hours, day ordinals and the phase-slot start are all read on the neighborhood
    local clock (see :func:`_world_local_wall_clock`), so a UTC instant and the same instant
    spelled ``+09:00`` land on the same phase and the same in/out-of-counter verdict.
    """
    local = _world_local_wall_clock(now_dt)
    shifted_hours = local.toordinal() * 24 + local.hour - CAFE_SCHEDULE_OFFSET_HOURS
    slot = shifted_hours // CAFE_TASK_ROTATION_HOURS
    slot_abs_hours = slot * CAFE_TASK_ROTATION_HOURS + CAFE_SCHEDULE_OFFSET_HOURS
    start_dt = datetime.fromordinal(slot_abs_hours // 24).replace(tzinfo=local.tzinfo)
    start_dt = start_dt + timedelta(hours=slot_abs_hours % 24)
    hour = local.hour
    if 8 <= hour < 11:
        phase_key, phase_cn = CAFE_RESIDENT_PHASES[0]  # morning_roast
        at_counter = True
    elif 11 <= hour < 14:
        phase_key, phase_cn = CAFE_RESIDENT_PHASES[1]  # counter_pour_over
        at_counter = True
    elif 14 <= hour < 17:
        phase_key, phase_cn = CAFE_RESIDENT_PHASES[2]  # stepped_out_errand
        at_counter = False
    elif 17 <= hour < 20:
        phase_key, phase_cn = CAFE_RESIDENT_PHASES[3]  # evening_cleanup
        at_counter = True
    else:
        phase_key, phase_cn = CAFE_RESIDENT_PHASES[4]  # closed_rest
        at_counter = False
    return phase_key, phase_cn, start_dt, at_counter


def _cafe_environment_notes(
    weather: str, season: str, festival_info: Mapping[str, Any]
) -> dict[str, str]:
    if weather in ("drizzle", "rain"):
        weather_cn = "雨天屋檐下挂出了避雨暖歇木牌，门缝飘着深烘豆的热气"
    else:
        weather_cn = "晴天推开了半扇木格窗通风，烘焙香气顺着街角散开"
    season_key = season if season in CAFE_SEASON_REACTIONS_CN else "autumn"
    season_cn = CAFE_SEASON_REACTIONS_CN[season_key]
    fest_phase = str(festival_info.get("phase") or "quiet")
    if fest_phase == "active":
        fest_name = str(festival_info.get("festival_name_cn") or "街角集市")
        market_cn = f"趁{fest_name}在店门口支起了手冲试饮小木架"
    elif fest_phase == "residual_traces":
        market_cn = "集市散场后把门口手冲小木架收进了檐下"
    else:
        market_cn = ""
    parts = [p for p in (weather_cn, market_cn, season_cn) if p]
    return {
        "weather_reaction_cn": weather_cn,
        "season_reaction_cn": season_cn,
        "market_reaction_cn": market_cn,
        "environment_reaction_cn": "；".join(parts),
    }


def _default_cafe_resident_life() -> dict[str, Any]:
    phase_key, phase_cn = CAFE_RESIDENT_PHASES[0]
    return {
        "resident_id": CAFE_RESIDENT_ID,
        "resident_name": CAFE_RESIDENT_NAME,
        "role": CAFE_RESIDENT_ROLE,
        "home_venue": CAFE_HOME_VENUE,
        "current_phase": phase_key,
        "current_phase_cn": phase_cn,
        "current_phase_started_at": None,
        "privilege_boundary": SHOPKEEPER_PRIVILEGE_BOUNDARY,
        "private_room_knowledge": False,
        "favorability_score": None,
        "omission_debt": 0,
        "coaster_notes": [],
        "shared_errand_board": [],
        "remembered_interactions": [],
        "heard_rumors": [],
    }


def _ensure_cafe_resident_life(public_life: dict[str, Any]) -> dict[str, Any]:
    """Lazily normalize ``public_life["cafe_resident"]`` on a mutable state copy."""
    life = public_life.get("cafe_resident")
    if not isinstance(life, dict):
        life = _default_cafe_resident_life()
        public_life["cafe_resident"] = life
        return life
    for key, val in _default_cafe_resident_life().items():
        if key not in life:
            life[key] = copy.deepcopy(val)
    life["resident_id"] = CAFE_RESIDENT_ID
    life["resident_name"] = CAFE_RESIDENT_NAME
    life["role"] = CAFE_RESIDENT_ROLE
    life["home_venue"] = CAFE_HOME_VENUE
    life["privilege_boundary"] = SHOPKEEPER_PRIVILEGE_BOUNDARY
    life["private_room_knowledge"] = False
    life["favorability_score"] = None
    life["omission_debt"] = 0
    for key in ("coaster_notes", "shared_errand_board", "remembered_interactions", "heard_rumors"):
        if not isinstance(life.get(key), list):
            life[key] = []
    return life


def _settle_cafe_resident_in_place(state: dict[str, Any], now_dt: datetime) -> int:
    """Rotate Saeki Aoi's 3h phase only if ``cafe_resident`` already exists on state."""
    pub = state.get("public_life")
    if not isinstance(pub, dict) or not isinstance(pub.get("cafe_resident"), dict):
        return 0
    life = _ensure_cafe_resident_life(pub)
    phase_key, phase_cn, start_dt, _at_counter = _cafe_phase_for(now_dt)
    start_iso = format_iso(start_dt)
    if life.get("current_phase") != phase_key:
        life["current_phase"] = phase_key
        life["current_phase_cn"] = phase_cn
        life["current_phase_started_at"] = start_iso
        return 1
    if life.get("current_phase_started_at") != start_iso:
        life["current_phase_started_at"] = start_iso
    return 0


def _flip_rumors_for_route_in_list(
    rumors_list: Any,
    route_id: str,
    *,
    verified_blocked: bool,
    at_iso: str,
) -> int:
    if not isinstance(rumors_list, list):
        return 0
    flipped = 0
    for rumor in rumors_list:
        if not isinstance(rumor, dict) or rumor.get("route_id") != route_id:
            continue
        if rumor.get("verified_firsthand"):
            continue
        rumor["verified_firsthand"] = True
        rumor["verified_at"] = at_iso
        if verified_blocked:
            rumor["epistemic_status"] = "verified_firsthand"
            rumor["verification_note_cn"] = "亲眼看见了路口的围挡，不只是听说"
        else:
            rumor["epistemic_status"] = "refuted_firsthand"
            rumor["verification_note_cn"] = "走到路口时路面是通的，那条闲话没有应验"
            rumor["refutation_note_cn"] = "走到路口时路面是通的，那条闲话没有应验"
        flipped += 1
    return flipped


def _record_firsthand_rumor_check(
    state: Mapping[str, Any],
    route_id: str,
    *,
    verified_blocked: bool,
    at_iso: str,
) -> int:
    """Flip unverified rumors for ``route_id`` only when the subject stands there.

    Hearing a rumor never itself grants route knowledge; this helper is called
    exclusively on real entrance encounters (roadblock halt or free passage).
    """
    pub = state.get("public_life")
    if not isinstance(pub, Mapping):
        return 0
    flipped = 0
    b_store = pub.get("bookstore")
    if isinstance(b_store, Mapping):
        life = b_store.get("shopkeeper_life")
        if isinstance(life, Mapping):
            flipped += _flip_rumors_for_route_in_list(
                life.get("heard_rumors"),
                route_id,
                verified_blocked=verified_blocked,
                at_iso=at_iso,
            )
    cafe_life = pub.get("cafe_resident")
    if isinstance(cafe_life, Mapping):
        flipped += _flip_rumors_for_route_in_list(
            cafe_life.get("heard_rumors"),
            route_id,
            verified_blocked=verified_blocked,
            at_iso=at_iso,
        )
    return flipped


# ---------------------------------------------------------------------------
# Ch.39 §三–§六: Route Closure Epistemics, Sheltered Detour & Portable Matter
# ---------------------------------------------------------------------------

V08_MATTER_FILENAME = "v08_matter_space.json"
V08_SUBJECT_UNKNOWN_PARENT = "__subject_unknown__"

# Compact, human-readable place names used in the honest transit narration.
_PLACE_SHORT_NAMES: dict[str, str] = {
    "home": "家",
    "porch": "门廊",
    "yard": "小院",
    "street_corner": "街角",
    "bookstore": "旧书店",
    "riverside": "河边",
}


def _place_short_name(place_id: Any) -> str:
    pid = str(place_id or "").strip()
    if pid in _PLACE_SHORT_NAMES:
        return _PLACE_SHORT_NAMES[pid]
    row = PLACES_BY_ID.get(pid)
    if row is not None:
        tail = str(row.get("name") or "").split(" · ")[-1].strip()
        if tail:
            return tail
    return pid or "路上"


def _route_is_sheltered(route_id: Any) -> bool:
    """Whether a catalogued route keeps rain off the walker (honest, no guessing).

    Catalog ``sheltered`` wins; an unknown route id falls back to a plain
    shelter/roof/eaves/indoor keyword read so future sheltered walkways still
    project truthfully instead of defaulting to open air.
    """
    rid = str(route_id or "")
    spec = ROUTES_CATALOG.get(rid)
    if spec is not None:
        return bool(spec.get("sheltered"))
    hay = rid.lower()
    return any(
        tok in hay for tok in ("shelter", "roof", "eaves", "indoor", "porch", "檐", "廊", "屋", "门廊")
    )


def _journey_location_cn(journey: Mapping[str, Any]) -> str:
    """Plain-Chinese honest location line for the current journey state.

    Never claims arrival early: while ``in_transit`` this describes the active
    leg and its shelter cue; a roadblock pause names the junction it stopped at.
    """
    state = str(journey.get("state") or "")
    legs = list(journey.get("legs") or [])
    idx = int(journey.get("active_leg_index") or 0)
    leg = legs[idx] if 0 <= idx < len(legs) else None

    if state == "in_transit":
        if leg is not None:
            frm = _place_short_name(leg.get("from_place"))
            to = _place_short_name(leg.get("to_place"))
        else:
            frm = _place_short_name(journey.get("origin_place_id"))
            to = _place_short_name(journey.get("target_place_id"))
        if bool(journey.get("is_turning_back")):
            if frm and to:
                return f"在从{frm}折返{to}的路上"
            return f"在返回{to or '原处'}的路上"
        cue = "有檐长廊" if _route_is_sheltered(journey.get("active_route_id")) else "露天近道"
        if frm and to:
            return f"在从{frm}前往{to}的路上（{cue}）"
        return f"在路上（{cue}）"

    if state == "paused_at_node":
        anchor = journey.get("current_place_id")
        if not anchor and leg is not None:
            anchor = leg.get("from_place")
        anchor = _place_short_name(anchor or journey.get("origin_place_id"))
        if journey.get("halt_reason") == "ROADBLOCK_ENCOUNTERED":
            return f"停在{anchor}路口（发现前方临时围栏）"
        return f"停在{anchor}附近（稍作停留）"

    pid = journey.get("current_place_id")
    if pid:
        return f"在{_place_short_name(pid)}"
    return ""


def _place_ring(state: Mapping[str, Any], place_id: Any) -> str:
    """The place's ring (``home`` / ``doorstep`` / ``neighborhood``) from real rows."""
    pid = str(place_id or "").strip()
    places = state.get("places") if isinstance(state.get("places"), Mapping) else {}
    row = places.get(pid)
    if not isinstance(row, Mapping):
        row = PLACES_BY_ID.get(pid) or {}
    return str(row.get("ring") or "").strip().lower()


def household_care_scope(state: Mapping[str, Any]) -> dict[str, Any]:
    """Whether she is in the one place-scope that can actually reach home/yard things.

    Reads the existing journey anchor only (the same convention as
    ``_subject_at_bookstore_counter`` and the matter layer's presence read): she is
    in the household scope only when the journey is not moving her and her current
    place sits in the ``home`` / ``doorstep`` rings.  Mid-walk and anywhere in the
    neighbourhood are honestly *not* here -- that is what stops a wilted pot from
    calling for help from across the street, or being watered from there.
    """
    journey = state.get("journey") if isinstance(state.get("journey"), Mapping) else {}
    st = str(journey.get("state") or "").strip().lower()
    pid = str(journey.get("current_place_id") or "").strip()
    if st == "in_transit" or (st == "paused_at_node" and not pid):
        return {
            "place_id": None,
            "ring": "",
            "in_transit": True,
            "reachable": False,
            "reason_code": "IN_TRANSIT",
            "reason_cn": "还在路上，够不到家里和院里的东西",
        }
    place = pid or str(journey.get("origin_place_id") or "").strip() or "home"
    ring = _place_ring(state, place)
    reachable = ring in HOUSEHOLD_CARE_RINGS
    return {
        "place_id": place,
        "ring": ring,
        "in_transit": False,
        "reachable": reachable,
        "reason_code": None if reachable else "AWAY_FROM_HOME",
        "reason_cn": "" if reachable else f"人在{_place_short_name(place)}，够不到家里和院里的东西",
    }


# ---------------------------------------------------------------------------
# Ch.33 / Ch.41 §六: 去小院时的冷热干湿，只按已有空间天气 + 身上衣物回答
# ---------------------------------------------------------------------------
#: Bounded qualitative cues.  They are neither temperature measurements nor health
#: states; wetness never implies illness here.
BODY_DRESSED_SCHEMA = "world.v04.body_dressed_for_weather.v1"
BODY_THERMAL_BANDS: tuple[str, ...] = ("chilly", "cool", "comfortable", "unknown")
BODY_MOISTURE_BANDS: tuple[str, ...] = (
    "dry", "damp", "wet", "exposed_to_rain", "unknown",
)

_BODY_DRESSED_INDOOR_CN = "在室内或有檐处，露天冷热不直接落在身上"
_BODY_DRESSED_HEALTH_CN = "干湿只说明衣物与露天天气的关系，不据此推断生病"
_BODY_DRESSED_BAG_CN = (
    "包里带着的衣物不等于穿在身上：它不提供保暖，也不会成为身上淋湿的那一层"
)


def _read_outerwear_owner_zero_write(
    day_root: Path | str, *, now_iso: Any
) -> Optional[dict[str, Any]]:
    """The one somatic outerwear owner, zero-write; ``None`` when never declared.

    Reads ``phone/somatic_comfort.json`` through that owner's own derivation, so
    the hang-drying elapsed rule is never re-implemented here.
    """
    path = Path(day_root) / "phone" / "somatic_comfort.json"
    if path.is_symlink() or not path.is_file():
        return None
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(raw, Mapping):
        return None
    try:
        from components.phone import somatic_comfort_view as _somatic
    except Exception:
        try:
            import somatic_comfort_view as _somatic  # type: ignore[no-redef]
        except Exception:
            return None
    try:
        # This projection is called with an aware ``datetime``; the owner's elapsed
        # rule parses ISO strings, so hand it the same instant as text.
        moment = (
            now_iso.isoformat(timespec="seconds")
            if isinstance(now_iso, datetime)
            else now_iso
        )
        derived = _somatic.derive_garment(raw, moment)
    except Exception:
        return None
    return derived if isinstance(derived, Mapping) else None


def project_body_dressed_for_weather(
    state: Mapping[str, Any],
    *,
    day_root: Path | str,
    now_iso: Any,
    weather: str,
    season: str,
    season_ecology: Mapping[str, Any],
    include_private: bool = True,
) -> dict[str, Any]:
    """Bounded cold/wet body read for one moment, from existing owners only.

    * Spatial weather comes from this module's own environment (real owner).
    * Clothing comes from the one somatic outerwear owner; only an actually
      ``wear`` garment is on the body.  A hung/stored garment -- or a coat carried
      in a bag -- is not worn: it neither warms nor becomes the body's wet layer.
    * Shelter decides whether open-air weather touches the body at all.  Home,
      porch and indoor places are not open air; the yard, street, riverside and an
      open-air leg are.
    * The garment label is never read as a capability claim, and wetness never
      becomes an illness claim.
    """
    if not include_private:
        return {
            "schema": BODY_DRESSED_SCHEMA,
            "status": "withheld",
            "reason_code": "SUBJECT_ONLY_BODY_READ",
            "read_only": True,
            "private_to_subject": True,
            "llm_calls": 0,
        }

    journey = state.get("journey") if isinstance(state.get("journey"), Mapping) else {}
    j_state = str(journey.get("state") or "").strip().lower()
    active_route = str(journey.get("active_route_id") or "").strip()
    if j_state == "in_transit":
        in_transit = True
        place_id: Optional[str] = None
        shelter = "sheltered" if _route_is_sheltered(active_route) else "open_air"
        location_cn = _journey_location_cn(journey)
    else:
        in_transit = False
        pid = str(
            journey.get("current_place_id") or journey.get("origin_place_id") or ""
        ).strip()
        place_id = pid or None
        row = PLACES_BY_ID.get(pid) or {}
        shelter = str(row.get("shelter") or "").strip().lower()
        location_cn = f"在{_place_short_name(pid)}" if pid else ""

    open_air = shelter == "open_air"
    weather_key = str(weather or "clear").strip().lower()
    rainy = weather_key in RAINY_WEATHER_KINDS
    season_key = str(season or "").strip().lower()
    ecology = season_ecology if isinstance(season_ecology, Mapping) else {}
    daylight = bool(ecology.get("is_daylight", True))
    env = state.get("environment") if isinstance(state.get("environment"), Mapping) else {}
    airflow = str(env.get("airflow") or "medium").strip().lower()

    garment = _read_outerwear_owner_zero_write(day_root, now_iso=now_iso)
    garment_available = bool(
        isinstance(garment, Mapping) and garment.get("status") == "available"
    )
    on_body = bool(garment_available and garment.get("state") == "wear")
    hanging = bool(garment_available and garment.get("state") == "hang")
    # The owner's own derivation already ages a hung garment dry by elapsed time;
    # keep that answer for the hanging coat too.  It is the coat's dampness, not the
    # body's wet-clothes state (``on_body`` stays the only body layer).
    dryness = str(garment.get("dryness") or "unknown") if garment_available else "unknown"
    drying = (
        dict(garment.get("drying"))
        if hanging and isinstance(garment.get("drying"), Mapping)
        else None
    )
    care_scope = household_care_scope(state)
    reachable = bool(care_scope.get("reachable"))

    # -- thermal: only open-air positions get an outdoor cue.
    if not open_air:
        thermal_band = "comfortable"
        thermal_basis = "indoor_or_sheltered"
        thermal_note_cn = _BODY_DRESSED_INDOOR_CN
    else:
        if season_key == "winter":
            base, base_basis = "chilly", "winter_outdoors"
        elif season_key in ("autumn", "spring"):
            if rainy:
                base, base_basis = "chilly", "rain"
            elif not daylight:
                base, base_basis = "chilly", "night_fall"
            elif airflow == "strong":
                base, base_basis = "chilly", "strong_airflow"
            else:
                base, base_basis = "cool", "season_baseline"
        elif season_key == "summer":
            if rainy and not daylight:
                base, base_basis = "cool", "cool_rainy_night"
            else:
                base, base_basis = "comfortable", "summer_outdoors"
        else:
            base, base_basis = "cool", "season_unknown"
        if on_body and dryness == "dry" and base == "chilly":
            thermal_band = "cool"
            thermal_basis = "chilly_mitigated_by_dry_worn_outerwear"
            thermal_note_cn = "身上穿着干爽外套，露天寒意被挡住一层"
        else:
            thermal_band = base
            thermal_basis = base_basis
            if on_body:
                thermal_note_cn = "冷暖按露天天气与身上这件外衣给出"
            else:
                thermal_note_cn = "外衣不在身上，露天冷暖直接落在身上"

    # -- moisture: garment wetness only exists on a worn garment.
    if not open_air:
        moisture_band = "unknown"
        moisture_basis = "indoor_or_sheltered"
        moisture_note_cn = _BODY_DRESSED_INDOOR_CN
    elif not rainy:
        if on_body:
            moisture_band = "dry" if dryness in ("dry", "unknown") else dryness
            moisture_basis = f"worn_outerwear_{moisture_band}"
            moisture_note_cn = "外面没下雨；身上外衣按它自己的干湿记录"
        else:
            moisture_band = "unknown"
            moisture_basis = "no_rain_no_worn_outerwear"
            moisture_note_cn = "外面没下雨，也没有穿在身上的外衣可供判断"
    else:
        if on_body:
            moisture_band = dryness if dryness in ("dry", "damp", "wet") else "unknown"
            moisture_basis = f"worn_outerwear_{moisture_band}"
            moisture_note_cn = "雨落在露天，身上这层外衣的干湿按衣物 owner"
        else:
            moisture_band = "exposed_to_rain"
            moisture_basis = "open_air_rain_without_worn_outerwear"
            moisture_note_cn = "雨落在露天，外衣不在身上；身上的淋湿由这段露天决定"

    outerwear_state = str((garment or {}).get("state") or "") if garment else ""
    if on_body:
        outerwear_status = "worn"
    elif outerwear_state == "hang":
        outerwear_status = "not_worn"
    elif garment:
        outerwear_status = "not_worn"
    else:
        outerwear_status = "not_declared"

    return {
        "schema": BODY_DRESSED_SCHEMA,
        "status": "available",
        "reason_code": None,
        "read_only": True,
        "private_to_subject": True,
        "location": {
            "place_id": place_id,
            "place_label_cn": _place_short_name(place_id) if place_id else "",
            "location_cn": location_cn,
            "shelter": shelter or "unknown",
            "open_air": open_air,
            "in_transit": in_transit,
            "active_route_sheltered": bool(
                in_transit and _route_is_sheltered(active_route)
            ),
        },
        "weather": {
            "value": weather_key,
            "rainy": rainy,
            "season": season_key or None,
            "daylight": daylight,
            "airflow": airflow,
            "applies_to_body": open_air,
        },
        "outerwear": {
            "status": outerwear_status,
            "on_body": on_body,
            "state": outerwear_state or None,
            "garment_id": (garment or {}).get("garment_id") if garment else None,
            "label": (garment or {}).get("label") if garment else None,
            "dryness": dryness,
            "dampness_source": (
                (garment or {}).get("dampness_source") if garment else None
            ),
            "hang_position": (garment or {}).get("hang_position") if garment else None,
            "hanging": hanging,
            "hanging_reachable_here": bool(hanging and reachable),
            "drying": drying,
            "label_read_as_capability": False,
        },
        "body": {
            "thermal_band": thermal_band,
            "thermal_basis": thermal_basis,
            "thermal_note_cn": thermal_note_cn,
            "moisture_band": moisture_band,
            "moisture_basis": moisture_basis,
            "moisture_note_cn": moisture_note_cn,
            "outerwear_on_body": on_body,
            "wearing_wet_outerwear": bool(on_body and dryness in ("damp", "wet")),
        },
        "carried": {
            "bag_contents_are_not_worn": True,
            "worn_is_the_only_thing_that_warms_or_wets": True,
            "note_cn": _BODY_DRESSED_BAG_CN,
        },
        "choice": {
            "outerwear_reachable_here": reachable,
            "can_put_on": bool(reachable and not on_body),
            "can_take_off": bool(on_body),
            "can_hang_wet_coat_here": bool(
                reachable and on_body and dryness in ("damp", "wet")
            ),
            "hang_position_cn": "玄关挂钩" if reachable else None,
            "put_on_action": "wear_outerwear",
            "take_off_action": "hang_outerwear",
            "note_cn": "穿上或脱下都走既有衣物入口，本投影不替本人做选择",
        },
        "health": {
            "illness_claimed": False,
            "wet_does_not_mean_sick": True,
            "note_cn": _BODY_DRESSED_HEALTH_CN,
        },
        "source": "v04_environment+phone_somatic_garment",
        "llm_calls": 0,
    }


def _declared_water_supplies(state: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """Declared supplies: the world rule plus any extra sources the state declares.

    The default world declares one service; a world that wants a finite reservoir
    may declare one in ``state["water_supplies"]`` without touching this module.
    """
    out: dict[str, dict[str, Any]] = {
        sid: dict(src) for sid, src in WATER_SUPPLY_CATALOG.items()
    }
    extra = state.get("water_supplies") if isinstance(state.get("water_supplies"), Mapping) else {}
    for sid, row in extra.items():
        if not isinstance(row, Mapping):
            continue
        merged = dict(out.get(str(sid)) or {})
        merged.update(dict(row))
        merged.setdefault("source_id", str(sid))
        out[str(sid)] = merged
    return out


def _finite_supply_remaining(supplies: Mapping[str, Any], source_id: str) -> float:
    row = supplies.get(source_id) if isinstance(supplies, Mapping) else None
    if not isinstance(row, Mapping):
        return 0.0
    raw = row.get("remaining_units")
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        return 0.0
    return max(0.0, float(raw))


def resolve_plant_water_supply(
    state: Mapping[str, Any],
    *,
    requested_amount: Optional[float] = None,
    preferred_source_id: Optional[str] = None,
) -> dict[str, Any]:
    """Which real supply this watering would use -- and a named reason when none.

    A service is never described as stock on hand (``inventory_deducted`` stays
    False and nothing is written); a source that *is* declared finite only
    delivers what it actually holds, so the delivery amount is the deduction.
    """
    scope = household_care_scope(state)
    if not scope["reachable"]:
        return {
            "available": False,
            "reason_code": "WATER_SOURCE_UNREACHABLE",
            "reason_cn": "水源和花盆都在家里，人不在够得到的地方",
            "scope": scope,
            "source": None,
            "source_id": None,
            "supply_kind": None,
            "delivered_amount": 0.0,
        }

    want: Optional[float] = None
    if isinstance(requested_amount, (int, float)) and not isinstance(requested_amount, bool):
        want = float(requested_amount)

    declared = _declared_water_supplies(state)
    wanted_id = str(preferred_source_id or "").strip()
    if wanted_id:
        if wanted_id not in declared:
            return {
                "available": False,
                "reason_code": "WATER_SOURCE_UNKNOWN",
                "reason_cn": f"这处没有名为 {wanted_id} 的水源",
                "scope": scope,
                "source": None,
                "source_id": None,
                "supply_kind": None,
                "delivered_amount": 0.0,
            }
        order = [wanted_id]
    else:
        order = sorted(declared)

    for sid in order:
        src = declared[sid]
        rings = {str(r).strip().lower() for r in (src.get("rings") or HOUSEHOLD_CARE_RINGS)}
        if scope["ring"] not in rings:
            continue
        cap = float(src.get("max_per_action") or 100.0)
        amount = cap if want is None else min(cap, max(0.0, want))
        kind = str(src.get("supply_kind") or "service").strip().lower()
        if kind == "finite":
            amount = min(amount, _finite_supply_remaining(declared, sid))
        if amount <= 0.0:
            continue
        return {
            "available": True,
            "reason_code": None,
            "reason_cn": "",
            "scope": scope,
            "source": dict(src),
            "source_id": sid,
            "supply_kind": kind,
            "delivered_amount": round(amount, 4),
        }

    return {
        "available": False,
        "reason_code": "NO_WATER_SOURCE",
        "reason_cn": "眼前没有可用的水，这盆先放着也可以",
        "scope": scope,
        "source": None,
        "source_id": None,
        "supply_kind": None,
        "delivered_amount": 0.0,
    }


def _deduct_finite_supply(state: dict[str, Any], source_id: str, amount: float) -> None:
    """Take exactly what was delivered off a finite source (never called for services)."""
    supplies = state.get("water_supplies")
    if not isinstance(supplies, dict):
        supplies = {}
        state["water_supplies"] = supplies
    row = supplies.get(source_id)
    if not isinstance(row, dict):
        row = {}
        supplies[source_id] = row
    remaining = _finite_supply_remaining(supplies, source_id)
    row["remaining_units"] = round(max(0.0, remaining - float(amount)), 4)
    row["supply_kind"] = "finite"


def _read_v08_matter_object_readonly(root: Path, item_id: str) -> Optional[dict[str, Any]]:
    """Read one owned ``v08_universal_matter`` object with zero writes.

    Two-Worlds boundary: this owner only ever reads ``v08_matter_space.json``;
    it never creates, migrates or mutates it.  A missing/symlinked/corrupt file
    simply yields ``None`` so the caller rejects the carry (fail closed).
    """
    path = Path(root) / STATE_DIRNAME / V08_MATTER_FILENAME
    try:
        if path.is_symlink() or not path.is_file():
            return None
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(doc, Mapping):
        return None
    for key in ("matter_objects", "objects"):
        objects = doc.get(key)
        if isinstance(objects, Mapping):
            row = objects.get(item_id)
            if isinstance(row, Mapping):
                return dict(row)
        elif isinstance(objects, list):
            for row in objects:
                if not isinstance(row, Mapping):
                    continue
                oid = row.get("object_id") or row.get("id")
                if str(oid or "") == item_id:
                    return dict(row)
    return None


def _v08_object_portability(row: Mapping[str, Any]) -> str:
    profile = row.get("matter_profile")
    for source in (row, profile if isinstance(profile, Mapping) else None):
        if not isinstance(source, Mapping):
            continue
        raw = source.get("portability")
        if isinstance(raw, str) and raw.strip():
            return raw.strip().lower()
    return ""


def _v08_object_hidden_from_subject(row: Mapping[str, Any]) -> bool:
    """Whether the subject has no legitimate known spot for this v08 object."""
    if row.get("held_by") in ("subject", "partner"):
        # It is literally in her hand: nothing is hidden about where it is.
        return False
    if row.get("not_at_believed_spot") is True:
        return True
    snapshot = row.get("subject_last_seen_snapshot")
    if isinstance(snapshot, Mapping):
        snap_parent = snapshot.get("parent_id")
        if not snap_parent or str(snap_parent) == V08_SUBJECT_UNKNOWN_PARENT:
            return True
        return False
    believed_parent = row.get("subject_last_seen_parent")
    if not believed_parent or str(believed_parent) == V08_SUBJECT_UNKNOWN_PARENT:
        return True
    return False


def _legs_walk_seconds(legs: list[dict[str, Any]], start_index: int = 0) -> int:
    return sum(int(l["duration_seconds"]) for l in legs[start_index:])


def _settle_journey_in_place(state: dict[str, Any], now_dt: datetime) -> bool:
    """Advance in-transit journey up to now_dt, stopping at undiscovered roadblocks or arriving."""
    journey = state["journey"]
    if journey.get("state") != "in_transit":
        return False

    legs: list[dict[str, Any]] = list(journey.get("legs") or [])
    idx = int(journey.get("active_leg_index") or 0)
    seg_raw = journey.get("segment_started_at") or journey.get("started_at")
    if not legs or idx >= len(legs) or not seg_raw:
        dst = journey.get("target_place_id") or journey.get("origin_place_id") or "home"
        journey["state"] = "arrived"
        journey["current_place_id"] = dst
        journey["active_route_id"] = None
        journey["arrived_at"] = format_iso(now_dt)
        _mark_place_visited(state, dst, format_iso(now_dt))
        return True

    cursor_dt = parse_iso_moment(seg_raw, field_name="journey.segment_started_at")
    if now_dt < cursor_dt:
        return False

    changed = False
    is_turning_back = bool(journey.get("is_turning_back"))

    while idx < len(legs):
        leg = legs[idx]
        route_id = leg["route_id"]
        dur_sec = max(1, int(leg["duration_seconds"]))

        # Real-world roadblock check when entering or traversing a forward leg
        if not is_turning_back and _is_route_really_blocked(state, route_id):
            _add_discovered_roadblock(journey, route_id)
            # Ch.26 §四: standing at the entrance now makes the secondhand claim firsthand.
            _record_firsthand_rumor_check(
                state, route_id, verified_blocked=True, at_iso=format_iso(cursor_dt)
            )
            rb_entry = state["world_truth"]["roadblocks"][route_id]
            rb_dt = parse_iso_moment(rb_entry["updated_at"], field_name="roadblock.updated_at")
            if rb_dt <= cursor_dt:
                # Blocked before stepping onto this leg -> halt right at leg["from_place"]
                journey["state"] = "paused_at_node"
                journey["current_place_id"] = leg["from_place"]
                journey["active_leg_index"] = idx
                journey["active_route_id"] = None
                journey["paused_walked_seconds"] = 0.0
                journey["halt_reason"] = "ROADBLOCK_ENCOUNTERED"
                journey["blocked_route_id"] = route_id
                _mark_place_visited(state, leg["from_place"], format_iso(cursor_dt))
                return True
            if rb_dt <= now_dt and rb_dt < cursor_dt + timedelta(seconds=dur_sec):
                # Blocked mid-leg while walking -> pause safely with walked progress preserved
                walked_sec = max(0.0, (rb_dt - cursor_dt).total_seconds())
                journey["state"] = "paused_at_node"
                journey["current_place_id"] = None
                journey["active_leg_index"] = idx
                journey["active_route_id"] = route_id
                journey["paused_walked_seconds"] = round(walked_sec, 3)
                journey["halt_reason"] = "ROADBLOCK_ENCOUNTERED"
                journey["blocked_route_id"] = route_id
                return True

        # Route is physically open -> clear any stale roadblock belief upon traversing
        if route_id in (journey.get("discovered_roadblocks") or []):
            _remove_discovered_roadblock(journey, route_id)
            changed = True
        # Ch.26 §四: reaching the open entrance refutes the shopkeeper's hearsay.
        if _record_firsthand_rumor_check(
            state, route_id, verified_blocked=False, at_iso=format_iso(cursor_dt)
        ):
            changed = True

        leg_end_dt = cursor_dt + timedelta(seconds=dur_sec)
        if now_dt < leg_end_dt:
            if journey.get("active_leg_index") != idx or journey.get("active_route_id") != route_id:
                journey["active_leg_index"] = idx
                journey["active_route_id"] = route_id
                journey["segment_started_at"] = format_iso(cursor_dt)
                changed = True
            return changed

        # Completed this leg!
        completed = list(journey.get("completed_route_ids") or [])
        completed.append(route_id)
        journey["completed_route_ids"] = completed
        journey["accumulated_walk_seconds"] = round(
            float(journey.get("accumulated_walk_seconds") or 0.0) + float(dur_sec), 3
        )
        _mark_place_visited(state, leg["to_place"], format_iso(leg_end_dt))
        cursor_dt = leg_end_dt
        idx += 1
        journey["active_leg_index"] = idx
        journey["segment_started_at"] = format_iso(cursor_dt)
        changed = True

    # All legs completed -> arrived!
    final_place = legs[-1]["to_place"]
    journey["state"] = "arrived"
    journey["current_place_id"] = final_place
    journey["active_route_id"] = None
    journey["paused_walked_seconds"] = 0.0
    journey["halt_reason"] = None
    journey["blocked_route_id"] = None
    journey["arrived_at"] = format_iso(cursor_dt)
    return True


# ---------------------------------------------------------------------------
# Expirations & Unified Process Settlement (Batch D/E + Ch.43)
# ---------------------------------------------------------------------------


def _settle_bookstore_and_notices_in_place(state: dict[str, Any], now_dt: datetime) -> dict[str, int]:
    expired_reservations = 0
    books = state["public_life"]["bookstore"]["books"]
    for book in books.values():
        if book.get("status") == "reserved" and book.get("reservation_expires_at"):
            exp_dt = parse_iso_moment(
                book["reservation_expires_at"], field_name="reservation_expires_at"
            )
            if now_dt >= exp_dt:
                book["status"] = "available"
                book["reserved_by"] = None
                book["last_expired_reservation_at"] = book["reservation_expires_at"]
                book["reservation_expires_at"] = None
                expired_reservations += 1

    expired_notices = 0
    for notice in state["public_life"]["public_notices"]:
        if not notice.get("expired") and notice.get("expires_at"):
            exp_dt = parse_iso_moment(notice["expires_at"], field_name="notice.expires_at")
            if now_dt >= exp_dt:
                notice["expired"] = True
                expired_notices += 1

    return {
        "expired_reservations": expired_reservations,
        "expired_notices": expired_notices,
    }


def settle_all_processes_in_place(state: dict[str, Any], now_dt: datetime) -> dict[str, Any]:
    """Deterministically settle drying, plant, in-transit journey, reservations & notices."""
    env = state["environment"]
    weather = str(env.get("weather") or "clear")
    airflow = str(env.get("airflow") or "medium")
    season = _resolve_effective_season(env, now_dt)

    cloths_advanced = 0
    for item in state["drying_items"].values():
        if _settle_single_cloth_in_place(item, weather=weather, airflow=airflow, now_dt=now_dt):
            cloths_advanced += 1

    plant_advanced = _settle_plant_in_place(
        state["potted_plant"], weather=weather, now_dt=now_dt, season=season
    )
    journey_advanced = _settle_journey_in_place(state, now_dt)
    pub_counts = _settle_bookstore_and_notices_in_place(state, now_dt)
    shopkeeper_counts = _settle_shopkeeper_life_in_place(state, now_dt)
    cafe_phase_rotated = _settle_cafe_resident_in_place(state, now_dt)

    any_changed = (
        cloths_advanced > 0
        or plant_advanced
        or journey_advanced
        or pub_counts["expired_reservations"] > 0
        or pub_counts["expired_notices"] > 0
        or shopkeeper_counts["task_rotated"] > 0
        or shopkeeper_counts["card_spots_decided"] > 0
        or cafe_phase_rotated > 0
    )
    return {
        "changed": any_changed,
        "cloths_advanced": cloths_advanced,
        "plant_advanced": plant_advanced,
        "journey_advanced": journey_advanced,
        "expired_reservations": pub_counts["expired_reservations"],
        "expired_notices": pub_counts["expired_notices"],
        "shopkeeper_task_rotated": shopkeeper_counts["task_rotated"],
        "card_spots_decided": shopkeeper_counts["card_spots_decided"],
        "cafe_phase_rotated": cafe_phase_rotated,
    }


def _settle_pending_return_boxes_in_v04_state(
    state: dict[str, Any],
    day_root: Path,
    *,
    now_dt: datetime,
    target_box_id: Optional[str] = None,
    target_items: Optional[Sequence[tuple[str, str]]] = None,
) -> dict[str, Any]:
    """Settle ``return_box_pending`` loans when their recipient is genuinely available."""
    now_str = format_iso(now_dt)
    boxes_by_id = {b["box_id"]: b for b in read_return_handoff_boxes_zero_write(day_root)}
    pl = state.get("public_life") or {}
    bookstore = pl.get("bookstore") or {}
    books = bookstore.get("books") if isinstance(bookstore.get("books"), dict) else {}
    shelf_block = pl.get("shared_shelf") or {}
    shelf = shelf_block.get("items") if isinstance(shelf_block.get("items"), dict) else {}
    target_set = {(str(r), str(i)) for r, i in target_items} if target_items is not None else None
    received: list[dict[str, Any]] = []
    already_received: list[dict[str, Any]] = []

    life = _ensure_shopkeeper_life(bookstore) if isinstance(bookstore, dict) else None

    for ring, coll in (("bookstore", books), ("shared_shelf", shelf)):
        for item_id in sorted(coll):
            if target_set is not None and (ring, item_id) not in target_set:
                continue
            row = coll.get(item_id)
            if not isinstance(row, dict):
                continue
            st = str(row.get("status") or "")
            if st != "return_box_pending":
                if (
                    bool(row.get("shopkeeper_received"))
                    and row.get("received_from_return_box_id")
                ):
                    already_received.append({
                        "source_ring": ring,
                        "item_id": item_id,
                        "return_box_id": row.get("received_from_return_box_id"),
                        "received_at": row.get("received_at"),
                    })
                continue
            box_id = str(row.get("return_box_id") or row.get("holder") or "bookstore_return_box").strip()
            if target_box_id is not None and box_id != target_box_id:
                continue
            box_spec = boxes_by_id.get(box_id) or {}
            avail = recipient_availability_zero_write(
                day_root,
                source_ring=ring,
                recipient_id=str(box_spec.get("recipient_id") or ""),
                now_iso=now_dt,
            )
            if not avail.get("available_now"):
                continue

            if ring == "bookstore":
                row["status"] = "available"
                row["holder"] = "bookstore"
                row["custody_place_id"] = "bookstore"
                row["return_receipt_kind"] = "shopkeeper_received"
                row["shopkeeper_received"] = True
                row["received_at"] = now_str
                row["received_from_return_box_id"] = box_id
                if life is not None:
                    _remember_shopkeeper_interaction(
                        life,
                        kind="receive_return_box",
                        ref_id=item_id,
                        note_cn=f"开店后从归还箱收回了《{row.get('title') or item_id}》",
                        at_iso=now_str,
                    )
            else:
                row["status"] = "on_shelf"
                row["holder"] = "shared_shelf"
                row["borrowed_by"] = None
                row["place_id"] = "street_corner"
                row["return_receipt_kind"] = "resident_received"
                row["shopkeeper_received"] = True
                row["received_at"] = now_str
                row["received_from_return_box_id"] = box_id
            received.append({
                "source_ring": ring,
                "item_id": item_id,
                "return_box_id": box_id,
                "received_at": now_str,
            })

    return {
        "changed": bool(received),
        "received": received,
        "already_received": already_received,
    }


def process_pending_return_boxes_v04(
    day_root: Path | str,
    *,
    target_box_id: Optional[str] = None,
    target_items: Optional[Sequence[tuple[str, str]]] = None,
    operation_key: Optional[str] = None,
    now_iso: str | datetime | None = None,
) -> dict[str, Any]:
    """Idempotently settle pending return-box loans on v04 state under the file lock."""
    root = Path(day_root)
    with state_file_lock(state_file_path(root)):
        now_dt = resolve_now_readonly(root, now_iso)
        now_str = format_iso(now_dt)
        state, exists = load_state_readonly(root)
        if not exists:
            return {
                "ok": True,
                "changed": False,
                "received": [],
                "already_received": [],
                "revision": int(state.get("revision") or 0),
                "observed_at": now_str,
                "llm_calls": 0,
            }
        op_k = str(operation_key or "").strip() or None
        receipts = state.setdefault("operation_receipts", {})
        if op_k and op_k in receipts:
            cached = copy.deepcopy(dict((receipts[op_k] or {}).get("result") or {}))
            cached["already_applied"] = True
            cached["changed"] = False
            return cached

        outcome = _settle_pending_return_boxes_in_v04_state(
            state,
            root,
            now_dt=now_dt,
            target_box_id=target_box_id,
            target_items=target_items,
        )
        if outcome["changed"]:
            state["revision"] = int(state.get("revision") or 0) + 1
            state["updated_at"] = now_str
            result = {
                "ok": True,
                "changed": True,
                "already_applied": False,
                "received": outcome["received"],
                "already_received": outcome["already_received"],
                "revision": int(state["revision"]),
                "observed_at": now_str,
                "llm_calls": 0,
            }
            if op_k:
                stamp_receipt(
                    state,
                    op_k,
                    {
                        "action": "process_return_boxes",
                        "status": "applied",
                        "ok": True,
                        "revision": state["revision"],
                        "applied_at": now_str,
                        "result": copy.deepcopy(result),
                    },
                    revision=int(state["revision"]),
                    dict_key="operation_receipts",
                    committed_at=now_str,
                )
                trim_receipts_by_op_seq(state, dict_key="operation_receipts", max_keep=MAX_OPERATION_RECEIPTS)
            save_state_atomic(root, state)
            return result
        return {
            "ok": True,
            "changed": False,
            "already_applied": False,
            "received": [],
            "already_received": outcome["already_received"],
            "revision": int(state.get("revision") or 0),
            "observed_at": now_str,
            "llm_calls": 0,
        }


def _has_available_pending_return_boxes_zero_write(
    day_root: Path,
    state: Mapping[str, Any],
    *,
    now_dt: datetime,
) -> bool:
    boxes_by_id = {b["box_id"]: b for b in read_return_handoff_boxes_zero_write(day_root)}
    pl = state.get("public_life") if isinstance(state.get("public_life"), Mapping) else {}
    books = ((pl.get("bookstore") or {}).get("books")) if isinstance(pl.get("bookstore"), Mapping) else {}
    shelf = ((pl.get("shared_shelf") or {}).get("items")) if isinstance(pl.get("shared_shelf"), Mapping) else {}
    for ring, coll in (("bookstore", books), ("shared_shelf", shelf)):
        if not isinstance(coll, Mapping):
            continue
        for row in coll.values():
            if isinstance(row, Mapping) and str(row.get("status") or "") == "return_box_pending":
                bid = str(row.get("return_box_id") or row.get("holder") or "").strip()
                spec = boxes_by_id.get(bid) or {}
                avail = recipient_availability_zero_write(
                    day_root,
                    source_ring=ring,
                    recipient_id=str(spec.get("recipient_id") or ""),
                    now_iso=now_dt,
                )
                if avail.get("available_now"):
                    return True
    _has_matter, by_parent = _read_matter_return_box_contents_zero_write(day_root)
    for children in by_parent.values():
        for obj in children:
            meta = obj.get("loan_meta") if isinstance(obj.get("loan_meta"), Mapping) else {}
            if str(meta.get("loan_status") or "") == "return_box_pending":
                ring = str(meta.get("source_ring") or "")
                rec_id = str(meta.get("recipient_id") or "")
                avail = recipient_availability_zero_write(
                    day_root, source_ring=ring, recipient_id=rec_id, now_iso=now_dt
                )
                if avail.get("available_now"):
                    return True
    return False


def advance_v04_neighborhood_processes(
    day_root: Path | str,
    *,
    now_iso: str | None = None,
) -> dict[str, Any]:
    """Advance existing drying segments, in-transit arrival boundaries, reservations & notices.

    If no state file exists yet, returns quietly with 100% zero disk writes.
    """
    root = Path(day_root)
    state, exists = load_state_readonly(root)
    if not exists:
        matter_path = root / STATE_DIRNAME / "v08_matter_space.json"
        if matter_path.is_file() and not matter_path.is_symlink():
            now_dt_only = resolve_now_readonly(root, now_iso)
            now_str_only = format_iso(now_dt_only)
            try:
                from components.world.scripts import v08_universal_matter as _matter
            except ImportError:
                import v08_universal_matter as _matter  # type: ignore[no-redef]
            intake_only = _matter.process_return_handoff_boxes(root, now_iso=now_str_only)
            rec_cnt = int(intake_only.get("received_count") or 0)
            return {
                "ok": True,
                "advanced": bool(rec_cnt > 0),
                "changed": bool(rec_cnt > 0),
                "settled_count": rec_cnt,
                "changes_count": rec_cnt,
                "return_box_received_count": rec_cnt,
                "revision": 0,
                "observed_at": now_str_only,
                "llm_calls": 0,
                "model_called": False,
            }
        return {"ok": True, "advanced": False, "llm_calls": 0}

    now_dt = resolve_now_readonly(root, now_iso)
    now_str = format_iso(now_dt)
    summary = settle_all_processes_in_place(state, now_dt)
    settled_count = (
        int(summary["cloths_advanced"])
        + (1 if summary["plant_advanced"] else 0)
        + (1 if summary["journey_advanced"] else 0)
        + int(summary["expired_reservations"])
        + int(summary["expired_notices"])
        + int(summary.get("card_spots_decided") or 0)
    )
    if summary["changed"]:
        state["revision"] = int(state.get("revision") or 0) + 1
        state["updated_at"] = now_str
        save_state_atomic(root, state)
        journey_after = state.get("journey") if isinstance(state.get("journey"), Mapping) else {}
        if summary.get("journey_advanced") and str(journey_after.get("state") or "") == "arrived":
            dest = str(journey_after.get("current_place_id") or "street_corner")
            arr_ts = str(journey_after.get("arrived_at") or now_str)
            env_w = str((state.get("environment") or {}).get("weather") or "clear")
            is_rain = env_w in ("rain", "heavy_rain", "storm", "drizzle")
            dest_label = _place_short_name(dest)
            _emit_v04_lived_episode(
                root,
                episode_key=f"v04_outing:arrived:{dest}:{arr_ts}",
                topic=f"{'雨中' if is_rain else ''}步行抵达{dest_label}",
                exact_detail=f"在{env_w}天气里一路步行到了{dest_label}（抵达时间 {arr_ts}）",
                gist_summary=f"{'冒雨' if is_rain else '出门'}走到了{dest_label}",
                occurred_at=arr_ts,
                emotional_salience=0.58 if is_rain else 0.48,
                affect_kind="mood_shift" if is_rain else "affect_pulse",
                affect_intensity=46 if is_rain else 38,
                shared=True,
                source_refs=(("encounter_id", f"v04_arrived_{dest}_{arr_ts}"), ("place_id", dest)),
            )

    box_received_count = 0
    box_received_items: list[dict[str, Any]] = []
    if _has_available_pending_return_boxes_zero_write(root, state, now_dt=now_dt):
        matter_path = root / STATE_DIRNAME / "v08_matter_space.json"
        if matter_path.is_file() and not matter_path.is_symlink():
            try:
                from components.world.scripts import v08_universal_matter as _matter
            except ImportError:
                import v08_universal_matter as _matter  # type: ignore[no-redef]
            intake = _matter.process_return_handoff_boxes(root, now_iso=now_str)
            box_received_count = int(intake.get("received_count") or 0)
            box_received_items = list(intake.get("received") or [])
        else:
            intake_v04 = process_pending_return_boxes_v04(root, now_iso=now_str)
            box_received_items = list(intake_v04.get("received") or [])
            box_received_count = len(box_received_items)
        if box_received_count > 0:
            state, _ = load_state_readonly(root)

    settled_total = settled_count + box_received_count
    any_changed = bool(summary["changed"] or box_received_count > 0)
    summary["return_box_received"] = box_received_count
    if not any_changed:
        return {
            "ok": True,
            "advanced": False,
            "changed": False,
            "settled_count": 0,
            "changes_count": 0,
            "return_box_received_count": 0,
            "revision": int(state.get("revision") or 0),
            "observed_at": now_str,
            "llm_calls": 0,
            "model_called": False,
        }

    return {
        "ok": True,
        "advanced": True,
        "changed": True,
        "settled_count": settled_total,
        "changes_count": settled_total,
        "return_box_received_count": box_received_count,
        "return_box_received": box_received_items,
        "revision": int(state.get("revision") or 0),
        "observed_at": now_str,
        "changes": summary,
        "llm_calls": 0,
        "model_called": False,
    }


def _draw_autonomous_weather(
    *,
    world_id: str,
    slot_key: str,
    effective_season: str,
    solar_term_id: str,
    prev_weather: str,
) -> tuple[str, str]:
    """Deterministic SHA-256 draw for 6-hour autonomous weather & airflow."""
    seed = f"{world_id}|{slot_key}|{effective_season}|{solar_term_id}|{prev_weather}"
    digest = hashlib.sha256(seed.encode("utf-8")).digest()
    roll_w = int.from_bytes(digest[:4], "big") % 100
    roll_a = int.from_bytes(digest[4:8], "big") % 100

    # Seasonal realism weights: (clear, drizzle, rain) summing to 100.
    if effective_season == "spring":
        if solar_term_id in ("qingming", "guyu"):
            w_clear, w_drizzle = 45, 32
        else:
            w_clear, w_drizzle = 55, 27
    elif effective_season == "summer":
        if solar_term_id in ("mangzhong", "xiazhi"):
            w_clear, w_drizzle = 40, 25
        else:
            w_clear, w_drizzle = 58, 17
    elif effective_season == "winter":
        w_clear, w_drizzle = 70, 18
    else:  # autumn
        w_clear, w_drizzle = 66, 20

    # Mild weather continuity: rain tapers toward drizzle rather than strobing abruptly.
    if prev_weather == "rain":
        w_clear = max(25, w_clear - 8)
        w_drizzle = min(50, w_drizzle + 8)
    elif prev_weather == "drizzle":
        w_clear = max(30, w_clear - 4)

    if roll_w < w_clear:
        weather = "clear"
    elif roll_w < w_clear + w_drizzle:
        weather = "drizzle"
    else:
        weather = "rain"

    if weather == "rain":
        a_weak, a_med = 15, 45
    elif weather == "drizzle":
        a_weak, a_med = 25, 55
    elif effective_season in ("winter", "autumn"):
        a_weak, a_med = 25, 50
    else:
        a_weak, a_med = 30, 52

    if roll_a < a_weak:
        airflow = "weak"
    elif roll_a < a_weak + a_med:
        airflow = "medium"
    else:
        airflow = "strong"
    return weather, airflow


def _parse_optional_iso(value: Any) -> Optional[datetime]:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return parse_iso_moment(value, field_name="manual_pin_until")
    except V04NeighborhoodError:
        return None


def _resolve_world_id_zero_write(paths: _instance_paths.InstancePaths) -> str:
    loc_info = _instance_paths.read_canonical_world_location_zero_write(paths.day_root)
    wid = str(loc_info.get("world_id") or "").strip()
    if wid:
        return wid
    if paths.instance_json is not None and paths.instance_json.is_file() and not paths.instance_json.is_symlink():
        try:
            doc = json.loads(paths.instance_json.read_text(encoding="utf-8"))
            if isinstance(doc, Mapping):
                wid = str(doc.get("world_id") or "").strip()
                if wid:
                    return wid
        except (OSError, ValueError):
            pass
    return "shiomi_city"


def advance_autonomous_weather_pulse(
    day_root: Path | str,
    *,
    now_iso: Optional[str] = None,
    force: bool = False,
) -> dict[str, Any]:
    """Advance deterministic 6-hour autonomous weather pulse (S0..S3, zero-LLM).

    Zero-write when ``v04_neighborhood_state.json`` is absent, when the current
    6-hour slot was already settled (and ``force=False``), or while an active
    ``manual_pin_until`` pin holds.
    """
    raw_root = Path(day_root)
    if raw_root.exists() and raw_root.is_symlink():
        raise V04NeighborhoodError(
            "STATE_SYMLINK_REFUSED", "day_root must not be a symlink", http_status=503
        )
    paths = _instance_paths.resolve_instance_paths(raw_root)
    canonical_root = paths.day_root
    local_dt = resolve_now_readonly(canonical_root, now_iso)
    now_str = format_iso(local_dt)
    slot_key = _weather_slot_key(local_dt)

    state, exists = load_state_readonly(canonical_root)
    if not exists:
        return {
            "ok": True,
            "changed": False,
            "slot_key": slot_key,
            "reason": "state_missing",
            "llm_calls": 0,
            "model_called": False,
        }

    env = state["environment"]
    prev_weather = str(env.get("weather") or "clear")
    prev_airflow = str(env.get("airflow") or "medium")
    effective_season = _resolve_effective_season(env, local_dt)

    pin_dt = _parse_optional_iso(env.get("manual_pin_until"))
    if pin_dt is not None and pin_dt > local_dt:
        return {
            "ok": True,
            "changed": False,
            "slot_key": slot_key,
            "weather": prev_weather,
            "airflow": prev_airflow,
            "season": effective_season,
            "manual_pin_until": env.get("manual_pin_until"),
            "reason": "manual_pin_active",
            "llm_calls": 0,
            "model_called": False,
        }

    if not force and env.get("weather_slot_key") == slot_key:
        return {
            "ok": True,
            "changed": False,
            "slot_key": slot_key,
            "weather": prev_weather,
            "airflow": prev_airflow,
            "season": effective_season,
            "reason": "same_slot",
            "llm_calls": 0,
            "model_called": False,
        }

    with state_file_lock(state_file_path(canonical_root)):
        state, exists = load_state_readonly(canonical_root)
        if not exists:
            return {
                "ok": True,
                "changed": False,
                "slot_key": slot_key,
                "reason": "state_missing",
                "llm_calls": 0,
                "model_called": False,
            }
        env = state["environment"]
        prev_weather = str(env.get("weather") or "clear")
        prev_airflow = str(env.get("airflow") or "medium")
        explicit_season = extract_explicit_season(env)
        pulse = _season_solar_pulse.project_season_solar_pulse(
            now_iso=local_dt, explicit_season=explicit_season
        )
        effective_season = str(pulse["season"])
        solar_term_id = str(pulse["solar_term"]["term_id"])

        pin_dt = _parse_optional_iso(env.get("manual_pin_until"))
        if pin_dt is not None and pin_dt > local_dt:
            return {
                "ok": True,
                "changed": False,
                "slot_key": slot_key,
                "weather": prev_weather,
                "airflow": prev_airflow,
                "season": effective_season,
                "manual_pin_until": env.get("manual_pin_until"),
                "reason": "manual_pin_active",
                "llm_calls": 0,
                "model_called": False,
            }
        if not force and env.get("weather_slot_key") == slot_key:
            return {
                "ok": True,
                "changed": False,
                "slot_key": slot_key,
                "weather": prev_weather,
                "airflow": prev_airflow,
                "season": effective_season,
                "reason": "same_slot",
                "llm_calls": 0,
                "model_called": False,
            }

        world_id = _resolve_world_id_zero_write(paths)
        new_weather, new_airflow = _draw_autonomous_weather(
            world_id=world_id,
            slot_key=slot_key,
            effective_season=effective_season,
            solar_term_id=solar_term_id,
            prev_weather=prev_weather,
        )

        if new_weather != prev_weather or new_airflow != prev_airflow:
            for item in state["drying_items"].values():
                _cut_cloth_segment_for_regime_change(
                    item,
                    old_weather=prev_weather,
                    old_airflow=prev_airflow,
                    new_weather=new_weather,
                    new_airflow=new_airflow,
                    new_support_id=item["support_id"],
                    now_dt=local_dt,
                )
            _reanchor_plant_segment(
                state["potted_plant"],
                old_weather=prev_weather,
                now_dt=local_dt,
                season=effective_season,
            )

        record_surface_soak_transition(
            env,
            old_weather=prev_weather,
            new_weather=new_weather,
            new_airflow=new_airflow,
            now_str=now_str,
            world_id=world_id,
        )
        env["weather"] = new_weather
        env["airflow"] = new_airflow
        env["weather_slot_key"] = slot_key
        if pin_dt is not None and pin_dt <= local_dt:
            env["manual_pin_until"] = None
        if explicit_season is None:
            env["season"] = None
            env["season_explicit"] = False
        env["updated_at"] = now_str
        state["potted_plant"]["seasonal_state"] = _plant_seasonal_state(
            effective_season, float(state["potted_plant"].get("hydration", 70.0))
        )
        state["revision"] = int(state.get("revision") or 0) + 1
        state["updated_at"] = now_str
        save_state_atomic(canonical_root, state)

    return {
        "ok": True,
        "changed": True,
        "weather_changed": bool(new_weather != prev_weather or new_airflow != prev_airflow),
        "slot_key": slot_key,
        "weather": new_weather,
        "airflow": new_airflow,
        "previous_weather": prev_weather,
        "previous_airflow": prev_airflow,
        "season": effective_season,
        "solar_term_id": solar_term_id,
        "revision": int(state["revision"]),
        "updated_at": now_str,
        "llm_calls": 0,
        "model_called": False,
    }


# ---------------------------------------------------------------------------
# Pure Projection (100% Zero Disk Writes, Perspective Redaction)
# ---------------------------------------------------------------------------


def _project_shopkeeper_life(life: Mapping[str, Any]) -> dict[str, Any]:
    """Project the public-counter shopkeeper view with private drafts strictly withheld."""
    suggestions: list[dict[str, Any]] = []
    for row in life.get("card_spot_suggestions") or []:
        if not isinstance(row, Mapping):
            continue
        suggestions.append({
            "suggestion_id": row.get("suggestion_id"),
            "card_id": row.get("card_id"),
            "spot_note": row.get("spot_note"),
            "suggested_at": row.get("suggested_at"),
            "status": row.get("status"),
            "outcome_reason_cn": row.get("outcome_reason_cn") or "",
            "resolved_at": row.get("resolved_at"),
            # What the subject herself has been told at the counter (never the
            # same thing as the world's latest decision).
            "subject_learned_status": row.get("subject_learned_status"),
            "subject_learned_at": row.get("subject_learned_at"),
        })
    rumors: list[dict[str, Any]] = []
    for row in life.get("heard_rumors") or []:
        if not isinstance(row, Mapping):
            continue
        vf = bool(row.get("verified_firsthand"))
        ep_status = str(row.get("epistemic_status") or "").strip()
        if not ep_status:
            if vf and row.get("refutation_note_cn"):
                ep_status = "refuted_firsthand"
            elif vf:
                ep_status = "verified_firsthand"
            else:
                ep_status = "hearsay_unverified"
        rumors.append({
            "rumor_id": row.get("rumor_id"),
            "source_resident_id": SHOPKEEPER_ID,
            "source_name": row.get("source_name"),
            "route_id": row.get("route_id"),
            "claim_cn": row.get("claim_cn"),
            "heard_at": row.get("heard_at"),
            "epistemic_status": ep_status,
            "verified_firsthand": vf,
            "refutation_note_cn": row.get("refutation_note_cn") or "",
            "verification_note_cn": row.get("verification_note_cn") or "",
        })
    memories = [
        copy.deepcopy(dict(r))
        for r in (life.get("remembered_interactions") or [])
        if isinstance(r, Mapping)
    ]
    return {
        "resident_id": SHOPKEEPER_ID,
        "resident_name": SHOPKEEPER_NAME,
        "shopkeeper_name": SHOPKEEPER_NAME,
        "role": SHOPKEEPER_ROLE,
        "home_venue": "bookstore",
        "venue_name_cn": "街角旧书店",
        "open_window": "10:00-19:00",
        "schedule_rotation_hours": SHOPKEEPER_TASK_ROTATION_HOURS,
        "schedule_offset_hours": 0,
        "current_phase": life.get("current_task"),
        "current_phase_cn": life.get("current_task_cn"),
        "current_phase_started_at": life.get("current_task_started_at"),
        "current_task": life.get("current_task"),
        "current_task_cn": life.get("current_task_cn"),
        "current_task_started_at": life.get("current_task_started_at"),
        "ambient_changes": [
            str(x) for x in (life.get("ambient_changes") or [])
        ][-MAX_SHOPKEEPER_AMBIENT_CHANGES:],
        "privilege_boundary": SHOPKEEPER_PRIVILEGE_BOUNDARY,
        "private_room_knowledge": False,
        "warehouse_access": False,
        "inventory_rewrite_authority": False,
        "private_drafts_exposed": False,
        "favorability_score": None,
        "omission_debt": 0,
        "remembered_interactions": memories[-MAX_SHOPKEEPER_MEMORIES:],
        "card_spot_suggestions": suggestions[-MAX_SHOPKEEPER_MEMORIES:],
        "heard_rumors": rumors[-MAX_SHOPKEEPER_MEMORIES:],
    }


def _project_cafe_resident_life(
    life: Mapping[str, Any],
    *,
    weather: str,
    season: str,
    festival_info: Mapping[str, Any],
    now_dt: datetime,
) -> dict[str, Any]:
    """Project second independent resident (Saeki Aoi) under public_counter_only laws."""
    phase_key, phase_cn, start_dt, at_counter = _cafe_phase_for(now_dt)
    start_iso = format_iso(start_dt)
    env_notes = _cafe_environment_notes(weather, season, festival_info)
    rumors: list[dict[str, Any]] = []
    for row in life.get("heard_rumors") or []:
        if not isinstance(row, Mapping):
            continue
        vf = bool(row.get("verified_firsthand"))
        ep_status = str(row.get("epistemic_status") or "").strip()
        if not ep_status:
            if vf and row.get("refutation_note_cn"):
                ep_status = "refuted_firsthand"
            elif vf:
                ep_status = "verified_firsthand"
            else:
                ep_status = "hearsay_unverified"
        rumors.append({
            "rumor_id": row.get("rumor_id"),
            "source_resident_id": CAFE_RESIDENT_ID,
            "source_name": row.get("source_name") or CAFE_RESIDENT_NAME,
            "route_id": row.get("route_id"),
            "claim_cn": row.get("claim_cn"),
            "heard_at": row.get("heard_at"),
            "epistemic_status": ep_status,
            "verified_firsthand": vf,
            "refutation_note_cn": row.get("refutation_note_cn") or "",
            "verification_note_cn": row.get("verification_note_cn") or "",
        })
    coaster_notes = [
        copy.deepcopy(dict(r))
        for r in (life.get("coaster_notes") or [])
        if isinstance(r, Mapping)
    ][-MAX_SHOPKEEPER_MEMORIES:]
    errand_board = [
        copy.deepcopy(dict(r))
        for r in (life.get("shared_errand_board") or [])
        if isinstance(r, Mapping)
    ][-MAX_SHOPKEEPER_MEMORIES:]
    memories = [
        copy.deepcopy(dict(r))
        for r in (life.get("remembered_interactions") or [])
        if isinstance(r, Mapping)
    ][-MAX_SHOPKEEPER_MEMORIES:]
    return {
        "resident_id": CAFE_RESIDENT_ID,
        "resident_name": CAFE_RESIDENT_NAME,
        "shopkeeper_name": CAFE_RESIDENT_NAME,
        "role": CAFE_RESIDENT_ROLE,
        "home_venue": CAFE_HOME_VENUE,
        "venue_name_cn": CAFE_VENUE_NAME_CN,
        "open_window": CAFE_OPEN_WINDOW,
        "is_open_now": _is_cafe_open(now_dt),
        "at_counter": bool(at_counter),
        "schedule_rotation_hours": CAFE_TASK_ROTATION_HOURS,
        "schedule_offset_hours": CAFE_SCHEDULE_OFFSET_HOURS,
        "current_phase": phase_key,
        "current_phase_cn": phase_cn,
        "current_phase_started_at": start_iso,
        "current_task": phase_key,
        "current_task_cn": phase_cn,
        "current_task_started_at": start_iso,
        "weather_reaction_cn": env_notes["weather_reaction_cn"],
        "season_reaction_cn": env_notes["season_reaction_cn"],
        "market_reaction_cn": env_notes["market_reaction_cn"],
        "environment_reaction_cn": env_notes["environment_reaction_cn"],
        "privilege_boundary": SHOPKEEPER_PRIVILEGE_BOUNDARY,
        "private_room_knowledge": False,
        "warehouse_access": False,
        "inventory_rewrite_authority": False,
        "private_drafts_exposed": False,
        "favorability_score": None,
        "omission_debt": 0,
        "coaster_notes": coaster_notes,
        "shared_errand_board": errand_board,
        "remembered_interactions": memories,
        "heard_rumors": rumors[-MAX_SHOPKEEPER_MEMORIES:],
    }


def _effective_carried_location(journey: Mapping[str, Any]) -> str:
    if journey.get("state") == "in_transit":
        rid = journey.get("active_route_id") or "transit"
        return f"in_transit:{rid}"
    return str(journey.get("current_place_id") or journey.get("origin_place_id") or "home")


def project_v04_neighborhood(
    day_root: Path | str,
    *,
    has_subject_capability: bool = False,
    now_iso: str | datetime | None = None,
    preloaded_state: Optional[Mapping[str, Any]] = None,
) -> dict[str, Any]:
    """Project full v0.4 neighborhood view in memory with 100% zero disk writes."""
    raw_root = Path(day_root)
    if raw_root.exists() and raw_root.is_symlink():
        raise V04NeighborhoodError(
            "STATE_SYMLINK_REFUSED", "day_root must not be a symlink", http_status=503
        )
    paths = _instance_paths.resolve_instance_paths(raw_root)
    root = paths.day_root
    now_dt = resolve_now_readonly(root, now_iso)
    now_str = format_iso(now_dt)
    identity = read_character_identity_readonly(root)

    if preloaded_state is None:
        raw_state, state_exists = load_state_readonly(root)
    else:
        raw_state = copy.deepcopy(dict(preloaded_state))
        state_exists = True

    working = copy.deepcopy(raw_state)
    env_raw = working["environment"]
    # Ch.26 & Ch.42: normalize living residents inside the in-memory copy only.
    _ensure_shopkeeper_life(working["public_life"]["bookstore"])
    _ensure_resident_requests(
        working["public_life"]["bookstore"],
        _read_resident_request_configs_zero_write(root),
    )
    _ensure_cafe_resident_life(working["public_life"])
    settle_all_processes_in_place(working, now_dt)

    # Canonical world -> v04 location projection (in-memory only, zero-write) when no
    # v04-internal journey has moved or is currently in transit.
    j_work = working.get("journey")
    if (
        isinstance(j_work, dict)
        and j_work.get("state") == "at_place"
        and j_work.get("arrived_at") is None
        and j_work.get("started_at") is None
    ):
        world_loc = _instance_paths.read_canonical_world_location_zero_write(root)
        if world_loc.get("found") and world_loc.get("v04_place_id") in working["places"]:
            j_work["current_place_id"] = str(world_loc["v04_place_id"])

    perspective = "her_private" if has_subject_capability else "partner_default"
    weather = str(env_raw.get("weather") or "clear")
    airflow = str(env_raw.get("airflow") or "medium")
    season = _resolve_effective_season(env_raw, now_dt)
    bookstore_open = _is_bookstore_open(now_dt)
    season_ecology = _derive_season_ecology(season, weather, airflow, now_dt)
    festival_info = _derive_seasonal_festival(working, now_dt)

    # 1. Places & local ground exposure
    places_out: dict[str, dict[str, Any]] = {}
    ground_by_place: dict[str, str] = {}
    for pid, p_raw in working["places"].items():
        shelter = p_raw["shelter"]
        if shelter == "open_air":
            ground = "wet" if weather == "rain" else ("damp" if weather == "drizzle" else "dry")
        else:
            ground = "dry"
        ground_by_place[pid] = ground
        is_open_now = bookstore_open if pid == "bookstore" else True
        places_out[pid] = {
            "place_id": pid,
            "name": p_raw["name"],
            "ring": p_raw["ring"],
            "shelter": shelter,
            "supports": list(p_raw.get("supports") or []),
            "open_window": p_raw.get("open_window"),
            "is_open_now": is_open_now,
            "ground_state": ground,
            "knowledge_status": p_raw["knowledge_status"],
            "clue_note": p_raw.get("clue_note"),
            "last_visited_at": p_raw.get("last_visited_at"),
            "visit_count": int(p_raw.get("visit_count") or 0),
            "physical_states": [
                dict(s) for s in (p_raw.get("physical_states") or []) if isinstance(s, Mapping)
            ],
        }

    environment_out: dict[str, Any] = {
        "weather": weather,
        "airflow": airflow,
        "season": season,
        "yard_bench_damp": weather in ("drizzle", "rain"),
        "porch_sheltered_dry": True,
        "ground_by_place": ground_by_place,
        "season_ecology": season_ecology,
        "festival_traces": {
            "phase": festival_info["phase"],
            "festival_name_cn": festival_info.get("festival_name_cn"),
            "residual_traces": list(festival_info.get("residual_traces") or []),
        },
        "updated_at": env_raw.get("updated_at"),
    }

    # 2. Journey & finite map knowledge
    j_raw = working["journey"]
    legs: list[dict[str, Any]] = list(j_raw.get("legs") or [])
    idx = int(j_raw.get("active_leg_index") or 0)
    total_trip_sec = sum(int(l["duration_seconds"]) for l in legs)
    done_legs_sec = sum(int(l["duration_seconds"]) for l in legs[:idx])
    in_leg_sec = 0.0
    if j_raw.get("state") == "in_transit" and idx < len(legs) and j_raw.get("segment_started_at"):
        seg_dt = parse_iso_moment(j_raw["segment_started_at"], field_name="segment_started_at")
        in_leg_sec = max(0.0, min(float(legs[idx]["duration_seconds"]), (now_dt - seg_dt).total_seconds()))
    elif j_raw.get("state") == "paused_at_node":
        in_leg_sec = float(j_raw.get("paused_walked_seconds") or 0.0)

    if j_raw.get("state") == "arrived":
        progress_ratio = 1.0
    elif total_trip_sec > 0 and j_raw.get("state") in ("in_transit", "paused_at_node"):
        progress_ratio = round(min(1.0, (done_legs_sec + in_leg_sec) / float(total_trip_sec)), 4)
    else:
        progress_ratio = 0.0

    discovered_rbs = list(j_raw.get("discovered_roadblocks") or [])
    routes_view: dict[str, dict[str, Any]] = {}
    for rid, rspec in ROUTES_CATALOG.items():
        routes_view[rid] = {
            "route_id": rid,
            "endpoints": list(rspec["endpoints"]),
            "duration_minutes": rspec["duration_minutes"],
            "duration_seconds": rspec["duration_seconds"],
            "sheltered": rspec["sheltered"],
            "label": rspec["label"],
            "known_blocked_to_subject": rid in discovered_rbs,
        }

    carried_ids = list(j_raw.get("carried_item_ids") or [])
    carried_loc = _effective_carried_location(j_raw)
    active_route_id = j_raw.get("active_route_id")
    # Honest shelter cue is only meaningful while actually walking an active leg.
    active_route_sheltered = bool(
        j_raw.get("state") == "in_transit"
        and active_route_id
        and _route_is_sheltered(active_route_id)
    )

    journey_out: dict[str, Any] = {
        "state": j_raw["state"],
        "current_place_id": j_raw.get("current_place_id"),
        "origin_place_id": j_raw.get("origin_place_id"),
        "target_place_id": j_raw.get("target_place_id"),
        "active_route_id": active_route_id,
        "active_route_sheltered": active_route_sheltered,
        "transit_location_cn": _journey_location_cn(j_raw),
        "planned_route_ids": [l["route_id"] for l in legs],
        "completed_route_ids": list(j_raw.get("completed_route_ids") or []),
        "is_turning_back": bool(j_raw.get("is_turning_back")),
        "turned_back_at": j_raw.get("turned_back_at"),
        "started_at": j_raw.get("started_at"),
        "segment_started_at": j_raw.get("segment_started_at"),
        "expected_arrival_at": j_raw.get("expected_arrival_at"),
        "arrived_at": j_raw.get("arrived_at"),
        "progress_ratio": progress_ratio,
        "elapsed_current_trip_seconds": round(done_legs_sec + in_leg_sec, 3),
        "accumulated_walk_seconds": round(
            float(j_raw.get("accumulated_walk_seconds") or 0.0)
            + (in_leg_sec if j_raw.get("state") in ("in_transit", "paused_at_node") else 0.0),
            3,
        ),
        "halt_reason": j_raw.get("halt_reason"),
        "blocked_route_id": j_raw.get("blocked_route_id"),
        "carried_item_ids": carried_ids,
        "carried_effective_location": carried_loc,
        "discovered_roadblocks": discovered_rbs,
        "routes_catalog": routes_view,
        "visited_place_ids": [
            pid for pid, p in places_out.items() if p["knowledge_status"] == "visited"
        ],
        "known_map_place_ids": [
            pid for pid, p in places_out.items() if p["knowledge_status"] in ("visited", "told_clue")
        ],
    }

    # 3. Drying items & Potted plant (Courtyard & Domestic)
    # Ch.43 §四: the same zero-write presence read the cloth command/候选 uses —
    # 家/门廊/院是同一处够得到的范围，人在路上或街区里就看不到这里的布巾。
    care_scope = household_care_scope(working)
    # Same owner facts the placement handler enforces, exposed read-only so the
    # character-facing view and daily choices agree with the committed state.
    support_facts: dict[str, dict[str, Any]] = {
        sid: support_occupancy_facts(working, sid) for sid in CLOTH_SUPPORTS
    }
    drying_out: dict[str, dict[str, Any]] = {}
    for iid, d_raw in working["drying_items"].items():
        sup_id = d_raw["support_id"]
        sup_meta = CLOTH_SUPPORTS.get(sup_id, CLOTH_SUPPORTS["home_rack"])
        sup_facts = support_facts.get(sup_id) or support_occupancy_facts(working, sup_id)
        eff_place = carried_loc if sup_id == "hand_bag" else sup_meta["place_id"]
        m_val = round(float(d_raw.get("moisture", 75.0)), 4)
        rate_now = compute_cloth_hourly_rate(sup_id, weather, airflow)
        m_band = moisture_to_band(m_val)
        drying_out[iid] = {
            "item_id": iid,
            "cloth_id": iid,
            "name": d_raw["name"],
            "label": d_raw["name"],
            "support_id": sup_id,
            "spot_id": sup_id,
            "support_label": sup_meta["label"],
            "support_capacity": sup_facts["capacity"],
            "support_occupancy": sup_facts["occupancy"],
            "support_remaining_slots": sup_facts["remaining_slots"],
            "support_is_full": sup_facts["is_full"],
            "support_over_capacity": sup_facts["over_capacity"],
            "shelter": sup_meta["shelter"],
            "effective_place_id": eff_place,
            "moisture": m_val,
            "moisture_band": m_band,
            "state": m_band,
            "status": m_band,
            "hourly_moisture_rate": rate_now,
            "sleeping_dry": bool(d_raw.get("sleeping_dry")),
            "dried_at": d_raw.get("dried_at"),
            "last_anchor_at": d_raw.get("last_anchor_at"),
            "segment_count": int(d_raw.get("segment_count") or 0),
            "observable_from_here": True,
        }
        if (
            has_subject_capability
            and not care_scope.get("reachable")
            and sup_id != "hand_bag"
        ):
            # 在外不透视：布巾挂在自家室内/门廊/院里，人在路上或街区里感知不到
            # 它的精确湿度（同 Ch.39 §四 的观察边界）。随身帆布袋里的布巾跟人走，
            # 仍可感知；世界真相与伴侣视角不变，回到住处范围立刻恢复。
            drying_out[iid].update(
                {
                    "observable_from_here": False,
                    "moisture": None,
                    "moisture_band": None,
                    "state": None,
                    "status": None,
                    "hourly_moisture_rate": None,
                    "sleeping_dry": None,
                    "dried_at": None,
                }
            )

    plant_raw = working["potted_plant"]
    plant_hydration = round(float(plant_raw.get("hydration", 70.0)), 4)
    plant_growth = round(float(plant_raw.get("growth_points", 0.0)), 4)
    stored_leaf_count = plant_raw.get("leaf_count")
    if isinstance(stored_leaf_count, int) and not isinstance(stored_leaf_count, bool):
        plant_leaf_count = int(stored_leaf_count)
    else:
        plant_leaf_count = _plant_leaf_count_for_growth(plant_growth)
    # Ch.41 §五: whether she can reach the pot at all, and which real supply stands
    # behind a watering.  Both are derived here, zero-write, from the same journey
    # anchor and the same declared sources the command handler enforces.
    water_supply = resolve_plant_water_supply(working)
    supply_src = water_supply.get("source") or {}
    water_supply_out: dict[str, Any] = {
        "available": bool(water_supply.get("available")),
        "source_id": water_supply.get("source_id"),
        "label_cn": str(supply_src.get("label_cn") or ""),
        "supply_kind": water_supply.get("supply_kind"),
        "note_cn": str(supply_src.get("note_cn") or ""),
        "max_per_action": float(supply_src.get("max_per_action") or 0.0),
        "remaining_amount": (
            float(supply_src.get("remaining_units"))
            if isinstance(supply_src.get("remaining_units"), (int, float))
            and not isinstance(supply_src.get("remaining_units"), bool)
            else None
        ),
        "inventory_deducted": False,
        "reason_code": water_supply.get("reason_code"),
        "reason_cn": str(water_supply.get("reason_cn") or ""),
    }
    plant_out: dict[str, Any] = {
        "plant_id": plant_raw["plant_id"],
        "name": plant_raw["name"],
        "place_id": plant_raw["place_id"],
        "place_label_cn": _place_short_name(plant_raw["place_id"]),
        "hydration": plant_hydration,
        "growth_points": plant_growth,
        "stage": plant_raw["stage"],
        "public_care_enabled": bool(plant_raw.get("public_care_enabled")),
        "never_dies_offline": True,
        "last_watered_at": plant_raw.get("last_watered_at"),
        "last_watered_by": plant_raw.get("last_watered_by"),
        "water_count": int(plant_raw.get("water_count") or 0),
        "last_water_receipt": copy.deepcopy(plant_raw.get("last_water_receipt") or {}),
        "last_water_source_id": plant_raw.get("last_water_source_id"),
        "last_public_care_at": plant_raw.get("last_public_care_at"),
        "care_attribution": str(plant_raw.get("care_attribution") or ""),
        "care_scope": {
            "place_id": care_scope.get("place_id"),
            "ring": care_scope.get("ring"),
            "in_transit": bool(care_scope.get("in_transit")),
            "reachable": bool(care_scope.get("reachable")),
            "reason_code": care_scope.get("reason_code"),
            "reason_cn": str(care_scope.get("reason_cn") or ""),
        },
        "care_reachable_now": bool(care_scope.get("reachable")),
        "care_blocked_reason_cn": str(care_scope.get("reason_cn") or ""),
        "water_supply": water_supply_out,
        "last_anchor_at": plant_raw.get("last_anchor_at"),
        # Ch.41 §五: honest, derived plant milestones (never written by a plain read).
        "leaf_count": plant_leaf_count,
        "seasonal_state": _plant_seasonal_state(season, plant_hydration),
        "new_leaf_note_cn": plant_raw.get("new_leaf_note_cn") or "",
        "last_new_leaf_at": plant_raw.get("last_new_leaf_at"),
        "wilt_recovered_count": int(plant_raw.get("wilt_recovered_count") or 0),
        "recovery_note_cn": plant_raw.get("recovery_note_cn") or "",
        "public_care_note_cn": plant_raw.get("public_care_note_cn") or "",
        "observable_from_here": True,
    }
    if has_subject_capability and not care_scope.get("reachable"):
        # 在外不透视：本人此刻看不到家里那盆的真实状态（调度器知道不等于本人看得见，
        # 同 Ch.39 §四 的封路观察规则）。状态本身原样留在世界真相里，回来到够得到的
        # 地方立刻恢复；伴侣/用户视角（has_subject_capability=False）仍看到完整事实。
        plant_out.update(
            {
                "observable_from_here": False,
                "hydration": None,
                "stage": None,
                "seasonal_state": None,
                "leaf_count": None,
                "new_leaf_note_cn": "",
                "recovery_note_cn": "",
                "public_care_note_cn": "",
                "last_new_leaf_at": None,
                "last_watered_at": None,
                "last_water_receipt": {},
            }
        )

    drying_supports_out: list[dict[str, Any]] = []
    for sid, spec in CLOTH_SUPPORTS.items():
        facts = support_facts.get(sid) or support_occupancy_facts(working, sid)
        drying_supports_out.append(
            {
                "support_id": sid,
                "label": spec.get("label"),
                "place_id": spec.get("place_id"),
                "shelter": spec.get("shelter"),
                "capacity": facts["capacity"],
                "occupancy": facts["occupancy"],
                "remaining_slots": facts["remaining_slots"],
                "is_full": facts["is_full"],
                "over_capacity": facts["over_capacity"],
            }
        )

    courtyard_out: dict[str, Any] = {
        "plants": [copy.deepcopy(plant_out)],
        "drying_rack": [copy.deepcopy(v) for v in drying_out.values()],
        "potted_plant": copy.deepcopy(plant_out),
        "drying_items": copy.deepcopy(drying_out),
        "drying_supports": drying_supports_out,
        "yard_bench_damp": environment_out["yard_bench_damp"],
        "porch_sheltered_dry": True,
    }

    # 4. Craft bench & perspective-isolated cards
    cb_raw = working["craft_bench"]
    paper_u = int(cb_raw["paper_units"])
    scrap_u = int(cb_raw["scrap_units"])
    stocked_u = int(cb_raw["total_stocked_units"])
    cards_u = int(cb_raw["consumed_in_cards_units"])
    box_u = int(cb_raw["consumed_in_box_units"])
    conservation_ok = (paper_u + scrap_u + cards_u + box_u) == stocked_u and min(
        paper_u, scrap_u, cards_u, box_u
    ) >= 0

    cards_list: list[dict[str, Any]] = []
    cards_by_id: dict[str, dict[str, Any]] = {}
    for cid, c_raw in cb_raw["cards"].items():
        shared_flag = bool(c_raw.get("shared_or_displayed"))
        eff_loc = carried_loc if cid in carried_ids else str(c_raw.get("place_id") or "home")
        card_proj: dict[str, Any] = {
            "card_id": cid,
            "title": c_raw["title"],
            "material_units": int(c_raw["material_units"]),
            "inscribed_revision": int(c_raw.get("inscribed_revision") or 0),
            "shared_or_displayed": shared_flag,
            "displayed_at_bookstore": bool(c_raw.get("displayed_at_bookstore")),
            "displayed_revision": c_raw.get("displayed_revision"),
            "effective_place_id": eff_loc,
            "source_artifact_id": c_raw.get("source_artifact_id"),
            "work_ref": c_raw.get("work_ref"),
            "created_at": c_raw.get("created_at"),
            "inscribed_at": c_raw.get("inscribed_at"),
        }
        if has_subject_capability:
            card_proj["inscribed_text"] = c_raw.get("inscribed_text")
            card_proj["draft_text"] = c_raw.get("draft_text")
            card_proj["withheld"] = False
            card_proj["draft_withheld"] = False
        else:
            # Partner default: private cards hide inscribed_text; drafts are ALWAYS isolated
            if shared_flag:
                # If displayed at bookstore at a specific revision, show that revision's text or current shared text
                shown_text = (
                    c_raw.get("displayed_text")
                    if c_raw.get("displayed_at_bookstore") and c_raw.get("displayed_text") is not None
                    else c_raw.get("inscribed_text")
                )
                card_proj["inscribed_text"] = shown_text
                card_proj["withheld"] = False
            else:
                card_proj["inscribed_text"] = None
                card_proj["withheld"] = True
            card_proj["draft_text"] = None
            card_proj["draft_withheld"] = c_raw.get("draft_text") is not None

        cards_list.append(card_proj)
        cards_by_id[cid] = card_proj

    box_out = copy.deepcopy(cb_raw["card_organizer_box"])
    craft_bench_out: dict[str, Any] = {
        "paper_units": paper_u,
        "scrap_units": scrap_u,
        "total_stocked_units": stocked_u,
        "consumed_in_cards_units": cards_u,
        "consumed_in_box_units": box_u,
        "integer_conservation_holds": conservation_ok,
        "cards": cards_list,
        "cards_by_id": cards_by_id,
        "card_organizer_box": box_out,
    }

    # 5. Public life: Bookstore, Shared Shelf, Public Notices, Roadblocks & Place Booklet
    pl_raw = working["public_life"]
    b_raw = pl_raw["bookstore"]
    books_list: list[dict[str, Any]] = []
    books_by_id: dict[str, dict[str, Any]] = {}
    for bid, bk in b_raw["books"].items():
        custody_loc = (
            carried_loc
            if (bk.get("holder") == "subject" and bid in carried_ids)
            else bk.get("custody_place_id")
        )
        bk_proj: dict[str, Any] = {
            "book_id": bid,
            "title": bk["title"],
            "author_name": bk["author_name"],
            "cover_summary": bk["cover_summary"],
            "toc": list(bk["toc"]),
            "full_text_dumped": False,
            "item_owner": bk["item_owner"],
            "holder": bk["holder"],
            "custody_place_id": custody_loc,
            "status": bk["status"],
            "reserved_by": bk.get("reserved_by"),
            "reserved_at": bk.get("reserved_at"),
            "reservation_expires_at": bk.get("reservation_expires_at"),
            "last_expired_reservation_at": bk.get("last_expired_reservation_at"),
            "borrowed_at": bk.get("borrowed_at"),
            "due_at": bk.get("due_at"),
            "returned_at": bk.get("returned_at"),
            "return_receipt_kind": bk.get("return_receipt_kind"),
            "return_box_id": bk.get("return_box_id"),
            "pending_in_return_box": bk.get("status") == "return_box_pending",
            "shopkeeper_received": bool(bk.get("shopkeeper_received")),
            "resident_received": bool(bk.get("shopkeeper_received")),
            "receipt_state": (
                "in_box_pending"
                if bk.get("status") == "return_box_pending"
                else ("resident_received" if bk.get("shopkeeper_received") else None)
            ),
            "received_at": bk.get("received_at"),
            "received_from_return_box_id": bk.get("received_from_return_box_id"),
            "ownership_transferred": False,
            "paid": False,
        }
        books_list.append(bk_proj)
        books_by_id[bid] = bk_proj

    return_boxes_out = project_return_handoff_boxes_zero_write(working, root, now_dt=now_dt)
    bookstore_boxes = [
        copy.deepcopy(b)
        for b in return_boxes_out
        if "bookstore" in (b.get("accepts_rings") or ()) or b.get("source_ring") == "bookstore"
    ]
    subject_at_counter = _subject_at_bookstore_counter(working)
    bookstore_out: dict[str, Any] = {
        "place_id": "bookstore",
        "shop_name": "街角旧书店",
        "shopkeeper_name": SHOPKEEPER_NAME,
        "open_window": "10:00-19:00",
        "is_open_now": bookstore_open,
        "return_box_available": bool(
            any(b.get("dropoff_available_now") for b in bookstore_boxes)
            if bookstore_boxes
            else True
        ),
        "return_boxes": bookstore_boxes,
        "books": books_list,
        "books_by_id": books_by_id,
        "display_cards": copy.deepcopy(b_raw.get("display_cards") or []),
        "resident_requests": _project_resident_requests(b_raw),
        "counter_giveaways": _project_counter_giveaways(
            b_raw,
            now_dt=now_dt,
            open_now=bookstore_open,
            at_counter=subject_at_counter,
        ),
        "shopkeeper_life": _project_shopkeeper_life(b_raw.get("shopkeeper_life") or {}),
    }

    shelf_list: list[dict[str, Any]] = []
    shelf_by_id: dict[str, dict[str, Any]] = {}
    for sid, s_item in pl_raw["shared_shelf"]["items"].items():
        eff_loc = (
            carried_loc
            if (s_item.get("holder") == "subject" and sid in carried_ids)
            else s_item.get("place_id")
        )
        s_proj = copy.deepcopy(s_item)
        s_proj["tool_id"] = sid
        s_proj["label"] = s_item.get("name")
        s_proj["effective_place_id"] = eff_loc
        s_proj["affection_score_coupled"] = False
        request = s_item.get("extension_request")
        s_proj["extension_status"] = request.get("state") if isinstance(request, Mapping) else "not_requested"
        s_proj["extension_request"] = copy.deepcopy(request) if isinstance(request, Mapping) else None
        s_proj["can_respond_extension"] = bool(
            not has_subject_capability
            and s_item.get("status") == "borrowed"
            and s_item.get("holder") == "subject"
            and isinstance(request, Mapping) and request.get("state") == "pending"
            and request.get("loan_id") == s_item.get("loan_id")
            and request.get("borrowed_at") == s_item.get("borrowed_at")
            and request.get("base_due_at") == s_item.get("due_at")
        )
        shelf_list.append(s_proj)
        shelf_by_id[sid] = s_proj

    shared_shelf_out: dict[str, Any] = {
        "place_id": "street_corner",
        "items": shelf_list,
        "tools": copy.deepcopy(shelf_list),
        "items_by_id": shelf_by_id,
        "tools_by_id": copy.deepcopy(shelf_by_id),
        "affection_score_coupled": False,
    }

    notices_out: list[dict[str, Any]] = []
    for n_raw in pl_raw["public_notices"]:
        is_read = bool(n_raw.get("read_by_subject"))
        is_exp = bool(n_raw.get("expired"))
        show_body = bool(is_read or not has_subject_capability)
        notices_out.append({
            "notice_id": n_raw["notice_id"],
            "title": n_raw["title"],
            "passing_summary": "有一张已过期的旧纸" if is_exp else "有一张新纸",
            "body": n_raw["body"] if show_body else None,
            "body_withheld_until_read": not is_read,
            "author_name": n_raw["author_name"],
            "posted_at": n_raw["posted_at"],
            "expires_at": n_raw["expires_at"],
            "expired": is_exp,
            "read_by_subject": is_read,
            "read_at": n_raw.get("read_at"),
            "related_route_id": n_raw.get("related_route_id") if show_body else None,
            "roadblock_edge": n_raw.get("related_route_id") if show_body else None,
            "roadblock_claim": n_raw.get("roadblock_claim") if show_body else None,
            "text_origin": "public_notice_board",
        })

    # Roadblocks view: Subject view NEVER leaks undiscovered roadblocks!
    roadblocks_out: list[dict[str, Any]] = []
    if has_subject_capability:
        for rid in discovered_rbs:
            rb_truth = working["world_truth"]["roadblocks"].get(rid)
            roadblocks_out.append({
                "route_id": rid,
                "known_blocked": True,
                "reason": rb_truth.get("reason") if isinstance(rb_truth, Mapping) else "已知封路线索",
            })
    else:
        for rid, rb_info in working["world_truth"]["roadblocks"].items():
            if isinstance(rb_info, Mapping) and rb_info.get("blocked"):
                roadblocks_out.append({
                    "route_id": rid,
                    "blocked": True,
                    "reason": rb_info.get("reason"),
                    "updated_at": rb_info.get("updated_at"),
                    "discovered_by_subject": rid in discovered_rbs,
                })

    # Place booklet with strict privacy default
    bk_raw = pl_raw["place_booklet"]
    bk_shared = bool(bk_raw.get("shared_with_partner"))
    if has_subject_capability or bk_shared:
        entries_list = [copy.deepcopy(v) for v in (bk_raw.get("entries") or {}).values()]
        booklet_out: dict[str, Any] = {
            "booklet_id": bk_raw["booklet_id"],
            "title": bk_raw["title"],
            "purpose": bk_raw["purpose"],
            "status": bk_raw["status"],
            "shared_with_partner": bk_shared,
            "withheld": False,
            "revision": int(bk_raw.get("revision") or 0),
            "paused_at": bk_raw.get("paused_at"),
            "pause_note": bk_raw.get("pause_note"),
            "entries": entries_list,
            "entries_by_place": copy.deepcopy(bk_raw.get("entries") or {}),
            "source_artifact_id": bk_raw.get("source_artifact_id"),
            "work_ref": bk_raw.get("work_ref"),
            "zero_failure_penalty": True,
            "zero_nag_reminders": True,
            "updated_at": bk_raw.get("updated_at"),
        }
    else:
        booklet_out = {
            "booklet_id": bk_raw["booklet_id"],
            "title": None,
            "purpose": None,
            "status": "private_withheld",
            "shared_with_partner": False,
            "withheld": True,
            "revision": 0,
            "paused_at": None,
            "pause_note": None,
            "entries": [],
            "entries_by_place": {},
            "source_artifact_id": None,
            "work_ref": None,
            "zero_failure_penalty": True,
            "zero_nag_reminders": True,
            "updated_at": None,
        }

    living_shopkeeper_out = copy.deepcopy(bookstore_out["shopkeeper_life"])
    second_resident_out = _project_cafe_resident_life(
        pl_raw.get("cafe_resident") or {},
        weather=weather,
        season=season,
        festival_info=festival_info,
        now_dt=now_dt,
    )
    independent_residents_out = [
        copy.deepcopy(living_shopkeeper_out),
        copy.deepcopy(second_resident_out),
    ]
    if has_subject_capability:
        concern_tinted_shelf_out = project_concern_tinted_shelf_zero_write(
            root,
            now_iso=now_str,
            preloaded_state=working,
            auto_discover_concerns=True,
        )
    else:
        concern_tinted_shelf_out = _project_partner_scrubbed_shelf_zero_write(working)

    bookstore_out["concern_tinted_shelf"] = copy.deepcopy(concern_tinted_shelf_out)

    public_life_out: dict[str, Any] = {
        "bookstore": bookstore_out,
        "shared_shelf": shared_shelf_out,
        "return_boxes": copy.deepcopy(return_boxes_out),
        "public_notices": notices_out,
        "roadblocks": roadblocks_out,
        "place_booklet": booklet_out,
        "place_booklets": [copy.deepcopy(booklet_out)],
        "seasonal_festival": copy.deepcopy(festival_info),
        "living_shopkeeper": copy.deepcopy(living_shopkeeper_out),
        "second_resident": copy.deepcopy(second_resident_out),
        "independent_residents": copy.deepcopy(independent_residents_out),
    }

    # Ch.33 / Ch.41 §六: cold/wet at the yard is derived from this spot's weather
    # plus the one garment actually worn.  A hung or bag-carried coat is not on the
    # body; the read is subject-private, zero-write and never an illness claim.
    environment_out["body_dressed"] = project_body_dressed_for_weather(
        working,
        day_root=root,
        now_iso=now_dt,
        weather=weather,
        season=season,
        season_ecology=season_ecology,
        include_private=bool(has_subject_capability),
    )

    rev_int = int(working.get("revision") or 0)
    data_block: dict[str, Any] = {
        "revision": rev_int,
        "identity": identity,
        "environment": environment_out,
        "weather_and_ground": copy.deepcopy(environment_out),
        "places": places_out,
        "journey": journey_out,
        "drying_items": drying_out,
        "potted_plant": plant_out,
        "courtyard": courtyard_out,
        "craft_bench": craft_bench_out,
        "crafts": copy.deepcopy(craft_bench_out),
        "public_notices": copy.deepcopy(notices_out),
        "roadblocks": copy.deepcopy(roadblocks_out),
        "shared_shelf": copy.deepcopy(shared_shelf_out),
        "bookstore": copy.deepcopy(bookstore_out),
        "return_boxes": copy.deepcopy(return_boxes_out),
        "concern_tinted_shelf": concern_tinted_shelf_out,
        "living_shopkeeper": living_shopkeeper_out,
        "second_resident": second_resident_out,
        "independent_residents": independent_residents_out,
        "place_booklets": [copy.deepcopy(booklet_out)],
        "public_life": public_life_out,
    }

    return {
        "perspective": perspective,
        "has_subject_capability": bool(has_subject_capability),
        "revision": rev_int,
        "observed_at": now_str,
        "identity": copy.deepcopy(identity),
        "character": copy.deepcopy(identity),
        "llm_calls": 0,
        "data": data_block,
    }


# ---------------------------------------------------------------------------
# 12 Domain Command Handlers (Batches A–F)
# ---------------------------------------------------------------------------


def _handle_set_local_weather(
    state: dict[str, Any], payload: Mapping[str, Any], *, now_dt: datetime,
    root: Path | str | None = None,
) -> dict[str, Any]:
    weather = _clean_text(payload.get("weather"), field_name="weather", max_len=24)
    if weather not in WEATHER_KINDS:
        raise V04NeighborhoodError(
            "INVALID_FIELDS", f"weather must be one of {WEATHER_KINDS}", http_status=400
        )
    env = state["environment"]
    old_weather = str(env.get("weather") or "clear")
    old_airflow = str(env.get("airflow") or "medium")
    old_season = _resolve_effective_season(env, now_dt)

    new_airflow = old_airflow
    if payload.get("airflow") is not None:
        new_airflow = _clean_text(payload.get("airflow"), field_name="airflow", max_len=24)
        if new_airflow not in AIRFLOW_KINDS:
            raise V04NeighborhoodError(
                "INVALID_FIELDS", f"airflow must be one of {AIRFLOW_KINDS}", http_status=400
            )

    explicit_season_requested = payload.get("season") is not None
    if explicit_season_requested:
        new_season = _clean_text(payload.get("season"), field_name="season", max_len=24)
        if new_season not in SEASON_KINDS:
            raise V04NeighborhoodError(
                "INVALID_FIELDS", f"season must be one of {SEASON_KINDS}", http_status=400
            )
        effective_season = new_season
    else:
        existing_explicit = extract_explicit_season(env)
        new_season = existing_explicit
        effective_season = existing_explicit or _season_solar_pulse.resolve_effective_season(
            now_dt
        )[0]

    # Cut segment for all drying items & reanchor plant under old weather first
    for item in state["drying_items"].values():
        _cut_cloth_segment_for_regime_change(
            item,
            old_weather=old_weather,
            old_airflow=old_airflow,
            new_weather=weather,
            new_airflow=new_airflow,
            new_support_id=item["support_id"],
            now_dt=now_dt,
        )
    _reanchor_plant_segment(
        state["potted_plant"], old_weather=old_weather, now_dt=now_dt, season=old_season
    )

    now_str = format_iso(now_dt)
    pin_until_dt = now_dt + timedelta(hours=6)
    if payload.get("manual_pin_until") is not None:
        pin_until_dt = parse_iso_moment(
            payload.get("manual_pin_until"), field_name="manual_pin_until"
        )
    record_surface_soak_transition(
        env,
        old_weather=old_weather,
        new_weather=weather,
        new_airflow=new_airflow,
        now_str=now_str,
        world_id=(resolve_world_binding_id_zero_write(root) if root is not None else None),
    )
    env["weather"] = weather
    env["airflow"] = new_airflow
    env["season"] = new_season
    env["season_explicit"] = bool(new_season is not None)
    env["weather_slot_key"] = _weather_slot_key(now_dt)
    env["manual_pin_until"] = format_iso(pin_until_dt)
    env["updated_at"] = now_str
    state["potted_plant"]["seasonal_state"] = _plant_seasonal_state(
        effective_season, float(state["potted_plant"].get("hydration", 70.0))
    )
    return {
        "weather": weather,
        "airflow": new_airflow,
        "season": effective_season,
        "updated_at": now_str,
    }


def _handle_hang_or_collect_cloth(
    state: dict[str, Any],
    payload: Mapping[str, Any],
    *,
    now_dt: datetime,
    actor_side: str = "subject",
) -> dict[str, Any]:
    item_id = (
        _require_id(payload["item_id"], field_name="item_id")
        if payload.get("item_id") is not None
        else "wet_cloth_main"
    )
    items = state["drying_items"]
    now_str = format_iso(now_dt)
    env = state["environment"]
    weather = str(env.get("weather") or "clear")
    airflow = str(env.get("airflow") or "medium")

    raw_op = payload.get("operation")
    if raw_op is not None:
        op = _clean_text(raw_op, field_name="operation", max_len=32)
    elif payload.get("target_support") is not None:
        op = "hang"
    elif payload.get("moisture") is not None:
        op = "wet"
    else:
        op = "collect"

    if op not in ("hang", "move", "collect", "wet"):
        raise V04NeighborhoodError(
            "INVALID_FIELDS",
            "operation must be one of ('hang', 'move', 'collect', 'wet')",
            http_status=400,
        )

    # Ch.43 §四: 挂/挪/收/打湿布巾都是本人亲手做的体力活。人在路上或街区里时，
    # 手上够不到家、门廊和院里的布巾，远程命令必须具名拒绝且一个字都不落账。
    # 只收紧本人（subject）动作：伴侣/家人代为搭手、以及世界自己的天气推进仍是
    # 各自合法的入口，不因为本人出门就被冻结。
    actor_label = str(actor_side or "subject").strip().lower() or "subject"
    if actor_label == "subject":
        scope = household_care_scope(state)
        if not scope["reachable"]:
            op_cn = {
                "hang": "挂布巾",
                "move": "挪布巾",
                "collect": "收布巾",
                "wet": "打湿布巾",
            }.get(op, "动布巾")
            raise V04NeighborhoodError(
                "NOT_AT_CLOTH",
                f"{op_cn}要人在家里这一处：{scope['reason_cn']}",
                http_status=409,
                extra={
                    "subject_place_id": scope.get("place_id"),
                    "in_transit": bool(scope.get("in_transit")),
                    "required_rings": sorted(HOUSEHOLD_CARE_RINGS),
                },
            )

    if item_id not in items:
        label = _optional_text(payload.get("name"), field_name="name", max_len=80) or "棉麻布巾"
        items[item_id] = {
            "item_id": item_id,
            "name": label,
            "support_id": "home_rack",
            "moisture": 75.0,
            "segment_start_moisture": 75.0,
            "segment_started_at": now_str,
            "last_anchor_at": now_str,
            "segment_count": 0,
            "sleeping_dry": False,
            "dried_at": None,
        }

    item = items[item_id]
    if payload.get("name") is not None:
        item["name"] = _clean_text(payload["name"], field_name="name", max_len=80)

    if op == "collect":
        target_sup = (
            _clean_text(payload["target_support"], field_name="target_support", max_len=32)
            if payload.get("target_support") is not None
            else "home_rack"
        )
    elif op in ("hang", "move"):
        if payload.get("target_support") is None:
            raise V04NeighborhoodError(
                "INVALID_FIELDS", "target_support is required for hang/move", http_status=400
            )
        target_sup = _clean_text(payload["target_support"], field_name="target_support", max_len=32)
    else:
        target_sup = (
            _clean_text(payload["target_support"], field_name="target_support", max_len=32)
            if payload.get("target_support") is not None
            else item["support_id"]
        )

    if target_sup not in CLOTH_SUPPORTS:
        raise V04NeighborhoodError(
            "INVALID_FIELDS",
            f"target_support must be one of {tuple(CLOTH_SUPPORTS)}",
            http_status=400,
        )

    # Ch.46 §五: a real support cannot take more physical occupants than its
    # declaration allows.  Checked before any state change, so a rejected
    # placement leaves the item exactly where it was and never evicts the
    # existing occupant.  The item itself is excluded: replaying an already
    # applied placement stays idempotent and consumes no extra slot.
    capacity = support_capacity(target_sup)
    if capacity is not None:
        occupancy = support_occupancy(state, target_sup, exclude_item_id=item_id)
        if occupancy >= capacity:
            raise V04NeighborhoodError(
                "SUPPORT_AT_CAPACITY",
                f"Support {target_sup!r} is at capacity ({occupancy}/{capacity})",
                http_status=409,
                extra={
                    "support_id": target_sup,
                    "capacity": capacity,
                    "occupancy": occupancy,
                    "item_id": item_id,
                    "current_support_id": item.get("support_id"),
                },
            )

    if payload.get("moisture") is not None:
        m_in = payload["moisture"]
        if isinstance(m_in, bool) or not isinstance(m_in, (int, float)):
            raise V04NeighborhoodError("INVALID_FIELDS", "moisture must be numeric", http_status=400)
        m_val = float(m_in)
        if m_val < 0.0 or m_val > 100.0:
            raise V04NeighborhoodError(
                "INVALID_FIELDS", "moisture must be within 0.0..100.0", http_status=400
            )
        if item.get("segment_started_at") is not None:
            _settle_single_cloth_in_place(item, weather=weather, airflow=airflow, now_dt=now_dt)
        item["moisture"] = round(m_val, 6)
        item["segment_start_moisture"] = round(m_val, 6)
        item["sleeping_dry"] = m_val <= DRY_SLEEP_THRESHOLD
        item["dried_at"] = now_str if item["sleeping_dry"] else None
        item["support_id"] = target_sup
        item["segment_started_at"] = now_str
        item["last_anchor_at"] = now_str
        item["segment_count"] = int(item.get("segment_count", 0)) + 1
    elif op == "wet":
        if item.get("segment_started_at") is not None:
            _settle_single_cloth_in_place(item, weather=weather, airflow=airflow, now_dt=now_dt)
        item["moisture"] = 80.0
        item["segment_start_moisture"] = 80.0
        item["sleeping_dry"] = False
        item["dried_at"] = None
        item["support_id"] = target_sup
        item["segment_started_at"] = now_str
        item["last_anchor_at"] = now_str
        item["segment_count"] = int(item.get("segment_count", 0)) + 1
    else:
        _cut_cloth_segment_for_regime_change(
            item,
            old_weather=weather,
            old_airflow=airflow,
            new_weather=weather,
            new_airflow=airflow,
            new_support_id=target_sup,
            now_dt=now_dt,
        )

    # Sync carried_item_ids parent-chain with hand_bag
    carried = list(state["journey"].get("carried_item_ids") or [])
    if item["support_id"] == "hand_bag":
        if item_id not in carried:
            carried.append(item_id)
    else:
        carried = [x for x in carried if x != item_id]
    state["journey"]["carried_item_ids"] = carried

    return {
        "item_id": item_id,
        "support_id": item["support_id"],
        "moisture": round(float(item["moisture"]), 4),
        "moisture_band": moisture_to_band(float(item["moisture"])),
        "sleeping_dry": bool(item["sleeping_dry"]),
        "segment_count": int(item["segment_count"]),
    }


def _handle_water_or_move_plant(
    state: dict[str, Any],
    payload: Mapping[str, Any],
    *,
    now_dt: datetime,
    actor_side: str = "subject",
) -> dict[str, Any]:
    plant = state["potted_plant"]
    if payload.get("plant_id") is not None:
        pid = _require_id(payload["plant_id"], field_name="plant_id")
        if pid != plant["plant_id"]:
            raise V04NeighborhoodError("PLANT_NOT_FOUND", f"Unknown plant {pid!r}", http_status=404)

    weather = str(state["environment"].get("weather") or "clear")
    season = _resolve_effective_season(state["environment"], now_dt)
    _reanchor_plant_segment(plant, old_weather=weather, now_dt=now_dt, season=season)
    now_str = format_iso(now_dt)

    raw_op = payload.get("operation")
    if raw_op is not None:
        op = _clean_text(raw_op, field_name="operation", max_len=32)
    elif payload.get("target_place") is not None:
        op = "move"
    elif payload.get("public_care_enabled") is not None:
        op = "toggle_public_care"
    else:
        op = "water"

    if op not in ("water", "move", "toggle_public_care"):
        raise V04NeighborhoodError(
            "INVALID_FIELDS",
            "operation must be one of ('water', 'move', 'toggle_public_care')",
            http_status=400,
        )

    if op == "water":
        amt_raw = payload.get("water_amount", PLANT_WATER_DEFAULT_AMOUNT)
        if isinstance(amt_raw, bool) or not isinstance(amt_raw, (int, float)) or amt_raw <= 0 or amt_raw > 100:
            raise V04NeighborhoodError(
                "INVALID_FIELDS", "water_amount must be within (0, 100]", http_status=400
            )
        # Ch.41 §五: water either really reaches the pot or nothing is claimed.  No
        # watering from across the street, and no inventing a supply that is not there.
        supply = resolve_plant_water_supply(
            state,
            requested_amount=float(amt_raw),
            preferred_source_id=payload.get("water_source_id"),
        )
        if not supply["available"]:
            scope = supply.get("scope") or {}
            raise V04NeighborhoodError(
                str(supply.get("reason_code") or "NO_WATER_SOURCE"),
                str(supply.get("reason_cn") or "现在浇不了这盆花"),
                http_status=409,
                extra={
                    "subject_place_id": scope.get("place_id"),
                    "in_transit": bool(scope.get("in_transit")),
                    "required_rings": sorted(HOUSEHOLD_CARE_RINGS),
                },
            )
        delivered = float(supply["delivered_amount"])
        hydration_before = round(float(plant["hydration"]), 4)
        actor_label = str(actor_side or "subject").strip().lower() or "subject"
        # Only her own hand counts as her personal care; a partner-side command is
        # recorded as an assist, never re-labelled as her having done it herself.
        attribution = "subject_personal" if actor_label == "subject" else "partner_assist"
        was_wilting = (
            plant.get("stage") == "wilting_recoverable"
            or float(plant.get("hydration", 0.0)) <= 10.0
        )
        new_h = min(100.0, float(plant["hydration"]) + delivered)
        plant["hydration"] = round(new_h, 4)
        plant["segment_start_hydration"] = plant["hydration"]
        plant["last_watered_at"] = now_str
        plant["last_watered_by"] = actor_label
        plant["water_count"] = int(plant.get("water_count") or 0) + 1
        plant["last_water_source_id"] = str(supply["source_id"])
        supply_kind = str(supply.get("supply_kind") or "service")
        label_cn = str((supply.get("source") or {}).get("label_cn") or supply["source_id"])
        if supply_kind == "finite":
            _deduct_finite_supply(state, str(supply["source_id"]), delivered)
            supply_note_cn = f"用了{label_cn}里的一定量（有限水量，按实际用量扣减）"
        else:
            supply_note_cn = f"用了{label_cn}（供水服务，不扣库存）"
        plant["last_water_receipt"] = {
            "water_source_id": str(supply["source_id"]),
            "water_source_label_cn": label_cn,
            "supply_kind": supply_kind,
            "inventory_deducted": supply_kind == "finite",
            "delivered_amount": round(delivered, 4),
            "hydration_before": hydration_before,
            "hydration_after": float(plant["hydration"]),
            "care_attribution": attribution,
            "watered_by": actor_label,
            "watered_at": now_str,
            "note_cn": supply_note_cn,
        }
        plant["care_attribution"] = attribution
        plant["stage"] = _derive_plant_stage(plant["hydration"], float(plant["growth_points"]))
        if was_wilting and plant["hydration"] > 10.0:
            plant["wilt_recovered_count"] = int(plant.get("wilt_recovered_count") or 0) + 1
            plant["recovery_note_cn"] = "浇水后垂下去的叶片慢慢舒展回来了"
        plant["seasonal_state"] = _plant_seasonal_state(
            season, float(plant["hydration"])
        )
    elif op == "move":
        if payload.get("target_place") is None:
            raise V04NeighborhoodError(
                "INVALID_FIELDS", "target_place is required for move", http_status=400
            )
        target_place = _clean_text(payload["target_place"], field_name="target_place", max_len=32)
        if target_place not in PLANT_ALLOWED_PLACES:
            raise V04NeighborhoodError(
                "INVALID_PLANT_PLACE",
                f"target_place must be one of {sorted(PLANT_ALLOWED_PLACES)}",
                http_status=400,
            )
        # Moving a pot is physical work at the pot, not a remote edit.
        scope = household_care_scope(state)
        if not scope["reachable"]:
            raise V04NeighborhoodError(
                "NOT_AT_PLANT",
                f"搬花盆要人在家：{scope['reason_cn']}",
                http_status=409,
                extra={
                    "subject_place_id": scope.get("place_id"),
                    "in_transit": bool(scope.get("in_transit")),
                    "required_rings": sorted(HOUSEHOLD_CARE_RINGS),
                },
            )
        plant["place_id"] = target_place
    elif op == "toggle_public_care":
        # A standing arrangement she authorizes; it is a rule for neighbours, never a
        # claim that she personally cared, and it keeps running while she is away.
        if payload.get("public_care_enabled") is None:
            plant["public_care_enabled"] = not bool(plant.get("public_care_enabled"))
        else:
            val = payload["public_care_enabled"]
            if not isinstance(val, bool):
                raise V04NeighborhoodError(
                    "INVALID_FIELDS", "public_care_enabled must be boolean", http_status=400
                )
            plant["public_care_enabled"] = val

    plant["never_dies_offline"] = True
    plant["segment_started_at"] = now_str
    plant["last_anchor_at"] = now_str
    result: dict[str, Any] = {
        "plant_id": plant["plant_id"],
        "place_id": plant["place_id"],
        "hydration": plant["hydration"],
        "stage": plant["stage"],
        "public_care_enabled": plant["public_care_enabled"],
        "never_dies_offline": True,
        "care_attribution": str(plant.get("care_attribution") or ""),
        "last_watered_at": plant.get("last_watered_at"),
    }
    if op == "water":
        result["water_receipt"] = copy.deepcopy(plant.get("last_water_receipt") or {})
        result["note_cn"] = str((plant.get("last_water_receipt") or {}).get("note_cn") or "")
    elif op == "toggle_public_care":
        result["note_cn"] = (
            "已把这盆交给街坊的公共照料安排，人不在时也照旧进行"
            if plant.get("public_care_enabled")
            else "取消了这盆的公共照料安排"
        )
        result["care_attribution"] = "neighborhood_public_care_arrangement"
    return result


def _handle_set_roadblock(
    state: dict[str, Any], payload: Mapping[str, Any], *, now_dt: datetime
) -> dict[str, Any]:
    route_id = _clean_text(payload.get("route_id"), field_name="route_id", max_len=48)
    if route_id not in ROUTES_CATALOG:
        raise V04NeighborhoodError(
            "INVALID_FIELDS", f"Unknown route_id {route_id!r}", http_status=400
        )
    blocked_raw = payload.get("blocked", True)
    if not isinstance(blocked_raw, bool):
        raise V04NeighborhoodError("INVALID_FIELDS", "blocked must be boolean", http_status=400)
    reason = _optional_text(payload.get("reason"), field_name="reason", max_len=160) or "临时围栏施工"
    now_str = format_iso(now_dt)

    # IMPORTANT (Ch. 39 §四): Only updates world_truth! Never auto-pushes into journey.discovered_roadblocks!
    rbs = state["world_truth"]["roadblocks"]
    if blocked_raw:
        rbs[route_id] = {
            "route_id": route_id,
            "blocked": True,
            "reason": reason,
            "updated_at": now_str,
        }
    else:
        rbs.pop(route_id, None)

    return {
        "route_id": route_id,
        "blocked": blocked_raw,
        "reason": reason if blocked_raw else None,
        "subject_omniscient_notified": False,
    }


def _validate_carriable_item(
    state: Mapping[str, Any], item_id: str, *, root: Optional[Path] = None
) -> None:
    if item_id in state["drying_items"]:
        return
    if item_id in state["craft_bench"]["cards"]:
        return
    bk = state["public_life"]["bookstore"]["books"].get(item_id)
    if bk is not None and bk.get("holder") == "subject":
        return
    sh = state["public_life"]["shared_shelf"]["items"].get(item_id)
    if sh is not None and sh.get("holder") == "subject":
        return
    if item_id == state["public_life"]["place_booklet"]["booklet_id"]:
        return
    # Cross-domain portable matter (Ch.39 §六): recognise an active v08 object
    # strictly read-only, without ever writing the matter owner's file.
    if root is not None:
        row = _read_v08_matter_object_readonly(Path(root), item_id)
        if row is not None:
            if row.get("consumed") or row.get("discarded") or row.get("returned_out"):
                raise V04NeighborhoodError(
                    "ITEM_NOT_CARRIABLE",
                    f"Item {item_id!r} is no longer physically present",
                    http_status=409,
                )
            if _v08_object_portability(row) == "fixed":
                raise V04NeighborhoodError(
                    "ITEM_NOT_CARRIABLE",
                    f"Item {item_id!r} is fixed in place and cannot be carried",
                    http_status=409,
                )
            # Carrying is a subject capability: Two-Worlds safety forbids
            # picking up matter the subject has never legitimately seen.
            if _v08_object_hidden_from_subject(row):
                raise V04NeighborhoodError(
                    "ITEM_NOT_CARRIABLE",
                    f"Item {item_id!r} is not at a spot the subject knows",
                    http_status=409,
                )
            return
    raise V04NeighborhoodError(
        "ITEM_NOT_CARRIABLE", f"Item {item_id!r} does not exist or is not in subject custody", http_status=409
    )


def _handle_start_journey(
    state: dict[str, Any],
    payload: Mapping[str, Any],
    *,
    now_dt: datetime,
    root: Optional[Path] = None,
) -> dict[str, Any]:
    journey = state["journey"]
    if journey.get("state") == "in_transit":
        raise V04NeighborhoodError(
            "ALREADY_IN_TRANSIT",
            "Subject is currently in transit; advance or turn_back before starting a new journey",
            http_status=409,
        )
    if journey.get("state") == "paused_at_node" and journey.get("current_place_id") is None:
        raise V04NeighborhoodError(
            "PAUSED_MID_SEGMENT",
            "Subject is paused mid-segment at a roadblock; call advance_or_turnback_journey with turn_back first",
            http_status=409,
        )

    # Standing at the street corner while a market is active makes the visit firsthand.
    _record_festival_attendance_if_active(state, now_dt)

    src = str(journey.get("current_place_id") or journey.get("origin_place_id") or "home")
    raw_dst = payload.get("target_place") or payload.get("destination")
    raw_route = payload.get("route_id")
    raw_branch = payload.get("preferred_branch")

    chosen_route: Optional[str] = None
    if raw_route is not None:
        chosen_route = _clean_text(raw_route, field_name="route_id", max_len=48)
        if chosen_route not in ROUTES_CATALOG:
            raise V04NeighborhoodError(
                "INVALID_FIELDS", f"Unknown route_id {chosen_route!r}", http_status=400
            )
    if raw_branch is not None:
        branch_clean = _clean_text(raw_branch, field_name="preferred_branch", max_len=48)
        if branch_clean not in ("open_shortcut", "eaves_walkway"):
            raise V04NeighborhoodError(
                "INVALID_FIELDS",
                "preferred_branch must be 'open_shortcut' or 'eaves_walkway'",
                http_status=400,
            )
        chosen_route = chosen_route or branch_clean

    if raw_dst is not None:
        dst = _clean_text(raw_dst, field_name="target_place", max_len=48)
        if dst not in PLACES_BY_ID:
            raise V04NeighborhoodError(
                "INVALID_FIELDS", f"Unknown target_place {dst!r}", http_status=400
            )
    elif chosen_route is not None:
        ep_a, ep_b = ROUTES_CATALOG[chosen_route]["endpoints"]
        if src == ep_a:
            dst = ep_b
        elif src == ep_b:
            dst = ep_a
        else:
            raise V04NeighborhoodError(
                "ROUTE_NOT_ADJACENT",
                f"Current place {src!r} is not an endpoint of route {chosen_route!r}",
                http_status=409,
            )
    else:
        raise V04NeighborhoodError(
            "INVALID_FIELDS", "Provide target_place (or destination) or adjacent route_id", http_status=400
        )

    if dst == src:
        raise V04NeighborhoodError(
            "ALREADY_AT_PLACE", f"Already at {dst!r}", http_status=409
        )

    # Choose branch between yard and street_corner
    discovered = list(journey.get("discovered_roadblocks") or [])
    if chosen_route in ("open_shortcut", "eaves_walkway"):
        branch = chosen_route
    elif "open_shortcut" in discovered and "eaves_walkway" not in discovered:
        branch = "eaves_walkway"
    else:
        branch = "open_shortcut"

    legs = _build_route_legs(src, dst, branch_route_id=branch)
    if chosen_route is not None and all(l["route_id"] != chosen_route for l in legs):
        raise V04NeighborhoodError(
            "ROUTE_MISMATCH",
            f"Route {chosen_route!r} is not part of path from {src!r} to {dst!r}",
            http_status=409,
        )

    # Carry items update
    if payload.get("carry_item_ids") is not None:
        raw_carry = payload["carry_item_ids"]
        if not isinstance(raw_carry, list):
            raise V04NeighborhoodError(
                "INVALID_FIELDS", "carry_item_ids must be a list of item IDs", http_status=400
            )
        dedup_carry: list[str] = []
        for entry in raw_carry:
            cid = _require_id(entry, field_name="carry_item_ids[]")
            _validate_carriable_item(state, cid, root=root)
            if cid not in dedup_carry:
                dedup_carry.append(cid)
        # Keep borrowed items & sync cloth support if wet_cloth_main carried
        for cloth_id, cloth in state["drying_items"].items():
            if cloth_id in dedup_carry and cloth["support_id"] != "hand_bag":
                env = state["environment"]
                _cut_cloth_segment_for_regime_change(
                    cloth,
                    old_weather=str(env.get("weather") or "clear"),
                    old_airflow=str(env.get("airflow") or "medium"),
                    new_weather=str(env.get("weather") or "clear"),
                    new_airflow=str(env.get("airflow") or "medium"),
                    new_support_id="hand_bag",
                    now_dt=now_dt,
                )
        journey["carried_item_ids"] = dedup_carry

    now_str = format_iso(now_dt)
    first_leg = legs[0]
    first_route = first_leg["route_id"]

    # Standing at src (entrance of first_route), real roadblock is directly observable!
    if _is_route_really_blocked(state, first_route):
        _add_discovered_roadblock(journey, first_route)
        _record_firsthand_rumor_check(
            state, first_route, verified_blocked=True, at_iso=now_str
        )
        journey["state"] = "paused_at_node"
        journey["current_place_id"] = src
        journey["origin_place_id"] = src
        journey["target_place_id"] = dst
        journey["active_route_id"] = None
        journey["active_leg_index"] = 0
        journey["legs"] = legs
        journey["paused_walked_seconds"] = 0.0
        journey["halt_reason"] = "ROADBLOCK_ENCOUNTERED"
        journey["blocked_route_id"] = first_route
        return {
            "outcome": "halted_by_roadblock_at_entrance",
            "state": "paused_at_node",
            "at_place_id": src,
            "encountered_roadblock": first_route,
            "discovered_roadblocks": list(journey["discovered_roadblocks"]),
        }

    # Clear stale false rumor if real entrance is open
    if first_route in discovered:
        _remove_discovered_roadblock(journey, first_route)
    # Standing at the open entrance refutes the shopkeeper's hearsay firsthand.
    _record_firsthand_rumor_check(
        state, first_route, verified_blocked=False, at_iso=now_str
    )

    total_sec = sum(int(l["duration_seconds"]) for l in legs)
    exp_dt = now_dt + timedelta(seconds=total_sec)
    journey["state"] = "in_transit"
    journey["current_place_id"] = None
    journey["origin_place_id"] = src
    journey["target_place_id"] = dst
    journey["active_route_id"] = first_route
    journey["active_leg_index"] = 0
    journey["legs"] = legs
    journey["completed_route_ids"] = []
    journey["is_turning_back"] = False
    journey["turned_back_at"] = None
    journey["started_at"] = now_str
    journey["segment_started_at"] = now_str
    journey["expected_arrival_at"] = format_iso(exp_dt)
    journey["arrived_at"] = None
    journey["paused_walked_seconds"] = 0.0
    journey["halt_reason"] = None
    journey["blocked_route_id"] = None

    return {
        "outcome": "departed",
        "state": "in_transit",
        "origin_place_id": src,
        "target_place_id": dst,
        "active_route_id": first_route,
        "planned_route_ids": [l["route_id"] for l in legs],
        "expected_arrival_at": journey["expected_arrival_at"],
        "carried_item_ids": list(journey.get("carried_item_ids") or []),
    }


def _handle_advance_or_turnback_journey(
    state: dict[str, Any], payload: Mapping[str, Any], *, now_dt: datetime
) -> dict[str, Any]:
    journey = state["journey"]
    raw_op = payload.get("operation")
    op = _clean_text(raw_op, field_name="operation", max_len=32) if raw_op is not None else "advance"
    if op not in ("advance", "turn_back", "pause", "resume", "reroute"):
        raise V04NeighborhoodError(
            "INVALID_FIELDS",
            "operation must be one of ('advance', 'turn_back', 'pause', 'resume', 'reroute')",
            http_status=400,
        )

    now_str = format_iso(now_dt)

    # Arriving at street_corner while a market is active is a firsthand visit; a
    # later arrival only sees the leftover physical traces and records nothing.
    _record_festival_attendance_if_active(state, now_dt)

    if op == "advance":
        # Note: pre-command settlement already ran _settle_journey_in_place(state, now_dt)
        return {
            "operation": "advance",
            "state": journey["state"],
            "current_place_id": journey.get("current_place_id"),
            "active_route_id": journey.get("active_route_id"),
            "halt_reason": journey.get("halt_reason"),
            "discovered_roadblocks": list(journey.get("discovered_roadblocks") or []),
        }

    if op == "pause":
        if journey.get("state") != "in_transit":
            raise V04NeighborhoodError("NOT_IN_TRANSIT", "Journey is not in transit", http_status=409)
        legs = list(journey.get("legs") or [])
        idx = int(journey.get("active_leg_index") or 0)
        seg_dt = parse_iso_moment(journey["segment_started_at"], field_name="segment_started_at")
        walked_on_leg = max(0.0, (now_dt - seg_dt).total_seconds())
        journey["state"] = "paused_at_node"
        journey["paused_walked_seconds"] = round(walked_on_leg, 3)
        journey["halt_reason"] = "USER_PAUSED"
        return {
            "operation": "pause",
            "state": "paused_at_node",
            "paused_walked_seconds": journey["paused_walked_seconds"],
        }

    if op == "resume":
        if journey.get("state") != "paused_at_node" or journey.get("halt_reason") == "ROADBLOCK_ENCOUNTERED":
            raise V04NeighborhoodError(
                "CANNOT_RESUME", "No user-paused journey available to resume", http_status=409
            )
        legs = list(journey.get("legs") or [])
        idx = int(journey.get("active_leg_index") or 0)
        already = float(journey.get("paused_walked_seconds") or 0.0)
        rem_on_leg = max(1, round(float(legs[idx]["duration_seconds"]) - already))
        legs[idx] = dict(legs[idx], duration_seconds=rem_on_leg)
        journey["accumulated_walk_seconds"] = round(
            float(journey.get("accumulated_walk_seconds") or 0.0) + already, 3
        )
        journey["legs"] = legs
        journey["state"] = "in_transit"
        journey["segment_started_at"] = now_str
        journey["paused_walked_seconds"] = 0.0
        journey["halt_reason"] = None
        rem_total = sum(int(l["duration_seconds"]) for l in legs[idx:])
        journey["expected_arrival_at"] = format_iso(now_dt + timedelta(seconds=rem_total))
        return {
            "operation": "resume",
            "state": "in_transit",
            "expected_arrival_at": journey["expected_arrival_at"],
        }

    if op == "reroute":
        state_label = journey.get("state")
        if state_label not in ("in_transit", "paused_at_node"):
            raise V04NeighborhoodError(
                "NOT_IN_TRANSIT",
                "reroute requires journey to be in_transit or paused_at_node",
                http_status=409,
            )
        target = journey.get("target_place_id")
        if not target:
            raise V04NeighborhoodError(
                "NO_TARGET", "reroute requires an active journey target", http_status=409
            )

        legs = list(journey.get("legs") or [])
        idx = int(journey.get("active_leg_index") or 0)
        walked_now = 0.0
        if state_label == "in_transit":
            if idx < len(legs) and journey.get("segment_started_at"):
                seg_dt = parse_iso_moment(
                    journey["segment_started_at"], field_name="segment_started_at"
                )
                walked_now = max(
                    0.0,
                    min(float(legs[idx]["duration_seconds"]), (now_dt - seg_dt).total_seconds()),
                )
            anchor = (
                str(legs[idx]["from_place"])
                if idx < len(legs)
                else str(journey.get("current_place_id") or journey.get("origin_place_id") or "home")
            )
        elif journey.get("current_place_id"):
            anchor = str(journey["current_place_id"])
        else:
            walked_now = float(journey.get("paused_walked_seconds") or 0.0)
            anchor = (
                str(legs[idx]["from_place"])
                if idx < len(legs)
                else str(journey.get("origin_place_id") or "home")
            )

        # Body effort already spent is never rolled back: bank any partial walk
        # into the accumulated total before rebuilding the remaining legs.
        if walked_now > 0:
            journey["accumulated_walk_seconds"] = round(
                float(journey.get("accumulated_walk_seconds") or 0.0) + walked_now, 3
            )
        journey["paused_walked_seconds"] = 0.0

        raw_pref = payload.get("preferred_branch")
        branch: Optional[str] = None
        if raw_pref is not None:
            branch = _clean_text(raw_pref, field_name="preferred_branch", max_len=48)
            if branch not in ("open_shortcut", "eaves_walkway"):
                raise V04NeighborhoodError(
                    "INVALID_FIELDS",
                    "preferred_branch must be 'open_shortcut' or 'eaves_walkway'",
                    http_status=400,
                )

        discovered = list(journey.get("discovered_roadblocks") or [])
        blocked = str(journey.get("blocked_route_id") or "")
        if branch is None:
            if blocked == "open_shortcut":
                branch = "eaves_walkway"
            elif blocked == "eaves_walkway":
                branch = "open_shortcut"
            elif "open_shortcut" in discovered:
                branch = "eaves_walkway"
            else:
                branch = "eaves_walkway"

        if anchor == target:
            journey["state"] = "arrived"
            journey["current_place_id"] = anchor
            journey["active_route_id"] = None
            journey["active_leg_index"] = 0
            journey["legs"] = []
            journey["paused_walked_seconds"] = 0.0
            journey["halt_reason"] = None
            journey["blocked_route_id"] = None
            journey["arrived_at"] = now_str
            _mark_place_visited(state, anchor, now_str)
            return {
                "operation": "reroute",
                "outcome": "already_at_target",
                "state": "arrived",
                "current_place_id": anchor,
                "accumulated_walk_seconds": journey["accumulated_walk_seconds"],
            }

        new_legs = _build_route_legs(anchor, target, branch_route_id=branch)
        first_route = new_legs[0]["route_id"] if new_legs else None

        # Standing at the junction, a real closure on the chosen entrance is
        # directly observable. Discover it honestly and stay put -- never loop.
        if first_route is not None and _is_route_really_blocked(state, first_route):
            _add_discovered_roadblock(journey, first_route)
            journey["state"] = "paused_at_node"
            journey["current_place_id"] = anchor
            journey["active_route_id"] = None
            journey["active_leg_index"] = 0
            journey["legs"] = new_legs
            journey["paused_walked_seconds"] = 0.0
            journey["halt_reason"] = "ROADBLOCK_ENCOUNTERED"
            journey["blocked_route_id"] = first_route
            _mark_place_visited(state, anchor, now_str)
            return {
                "operation": "reroute",
                "outcome": "halted_by_roadblock_at_entrance",
                "state": "paused_at_node",
                "at_place_id": anchor,
                "encountered_roadblock": first_route,
                "discovered_roadblocks": list(journey.get("discovered_roadblocks") or []),
                "accumulated_walk_seconds": journey["accumulated_walk_seconds"],
            }

        total_sec = _legs_walk_seconds(new_legs)
        journey["state"] = "in_transit"
        journey["current_place_id"] = None
        journey["target_place_id"] = target
        journey["active_route_id"] = first_route
        journey["active_leg_index"] = 0
        journey["legs"] = new_legs
        journey["is_turning_back"] = False
        journey["turned_back_at"] = None
        journey["segment_started_at"] = now_str
        journey["expected_arrival_at"] = format_iso(now_dt + timedelta(seconds=total_sec))
        journey["arrived_at"] = None
        journey["halt_reason"] = None
        journey["blocked_route_id"] = None
        return {
            "operation": "reroute",
            "outcome": "rerouted",
            "state": "in_transit",
            "target_place_id": target,
            "active_route_id": first_route,
            "preferred_branch": branch,
            "planned_route_ids": [l["route_id"] for l in new_legs],
            "expected_arrival_at": journey["expected_arrival_at"],
            "accumulated_walk_seconds": journey["accumulated_walk_seconds"],
        }

    # op == "turn_back"
    if journey.get("state") not in ("in_transit", "paused_at_node"):
        raise V04NeighborhoodError(
            "NOT_IN_TRANSIT",
            "turn_back requires journey to be in_transit or paused_at_node",
            http_status=409,
        )

    legs = list(journey.get("legs") or [])
    idx = int(journey.get("active_leg_index") or 0)
    return_target = (
        _clean_text(payload["return_to_place"], field_name="return_to_place", max_len=48)
        if payload.get("return_to_place") is not None
        else str(journey.get("origin_place_id") or "home")
    )
    if return_target not in PLACES_BY_ID:
        raise V04NeighborhoodError(
            "INVALID_FIELDS", f"Unknown return_to_place {return_target!r}", http_status=400
        )

    walked_on_current_leg = 0.0
    if journey.get("state") == "in_transit" and idx < len(legs) and journey.get("segment_started_at"):
        seg_dt = parse_iso_moment(journey["segment_started_at"], field_name="segment_started_at")
        walked_on_current_leg = max(
            0.0, min(float(legs[idx]["duration_seconds"]), (now_dt - seg_dt).total_seconds())
        )
    elif journey.get("state") == "paused_at_node":
        walked_on_current_leg = float(journey.get("paused_walked_seconds") or 0.0)

    # Preserve forward walked time in accumulated_walk_seconds (never erase or teleport!)
    journey["accumulated_walk_seconds"] = round(
        float(journey.get("accumulated_walk_seconds") or 0.0) + walked_on_current_leg, 3
    )

    return_legs: list[dict[str, Any]] = []
    if walked_on_current_leg > 0 and idx < len(legs):
        cur_leg = legs[idx]
        return_legs.append({
            "from_place": cur_leg["to_place"],
            "to_place": cur_leg["from_place"],
            "route_id": cur_leg["route_id"],
            "duration_seconds": max(1, round(walked_on_current_leg)),
        })
        anchor_node = cur_leg["from_place"]
    else:
        anchor_node = (
            str(journey.get("current_place_id"))
            if journey.get("current_place_id")
            else (legs[idx]["from_place"] if idx < len(legs) else return_target)
        )

    if anchor_node != return_target:
        # Reverse previously walked legs or build clean path from anchor_node back to return_target
        discovered = list(journey.get("discovered_roadblocks") or [])
        branch = "eaves_walkway" if ("open_shortcut" in discovered and "eaves_walkway" not in discovered) else "open_shortcut"
        return_legs.extend(_build_route_legs(anchor_node, return_target, branch_route_id=branch))

    if not return_legs:
        journey["state"] = "at_place"
        journey["current_place_id"] = return_target
        journey["target_place_id"] = None
        journey["active_route_id"] = None
        journey["legs"] = []
        journey["active_leg_index"] = 0
        journey["is_turning_back"] = True
        journey["turned_back_at"] = now_str
        journey["paused_walked_seconds"] = 0.0
        journey["halt_reason"] = None
        return {
            "operation": "turn_back",
            "state": "at_place",
            "current_place_id": return_target,
            "return_duration_seconds": 0,
            "accumulated_walk_seconds": journey["accumulated_walk_seconds"],
        }

    total_ret_sec = sum(int(l["duration_seconds"]) for l in return_legs)
    journey["state"] = "in_transit"
    journey["current_place_id"] = None
    journey["target_place_id"] = return_target
    journey["legs"] = return_legs
    journey["active_leg_index"] = 0
    journey["active_route_id"] = return_legs[0]["route_id"]
    journey["is_turning_back"] = True
    journey["turned_back_at"] = now_str
    journey["segment_started_at"] = now_str
    journey["expected_arrival_at"] = format_iso(now_dt + timedelta(seconds=total_ret_sec))
    journey["arrived_at"] = None
    journey["paused_walked_seconds"] = 0.0
    journey["halt_reason"] = None
    journey["blocked_route_id"] = None

    return {
        "operation": "turn_back",
        "state": "in_transit",
        "target_place_id": return_target,
        "active_route_id": journey["active_route_id"],
        "return_duration_seconds": total_ret_sec,
        "expected_arrival_at": journey["expected_arrival_at"],
        "accumulated_walk_seconds": journey["accumulated_walk_seconds"],
    }


def _handle_craft_paper_or_box(
    state: dict[str, Any], payload: Mapping[str, Any], *, now_dt: datetime
) -> dict[str, Any]:
    cb = state["craft_bench"]
    op = _clean_text(payload.get("operation"), field_name="operation", max_len=40)
    now_str = format_iso(now_dt)

    if op in BOX_STEPS:
        target_step_shortcut: Optional[str] = op
        op = "box_step"
    else:
        target_step_shortcut = None

    if op == "restock_paper":
        units = _positive_int(payload.get("units", 4), field_name="units", maximum=500)
        cb["paper_units"] = int(cb["paper_units"]) + units
        cb["total_stocked_units"] = int(cb["total_stocked_units"]) + units
        return {
            "operation": "restock_paper",
            "paper_units": cb["paper_units"],
            "total_stocked_units": cb["total_stocked_units"],
        }

    if op == "cut_card":
        units = _positive_int(payload.get("units", 1), field_name="units", maximum=64)
        scrap_loss = _nonneg_int(payload.get("scrap_loss", 0), field_name="scrap_loss", maximum=64)
        if scrap_loss >= units:
            raise V04NeighborhoodError(
                "INVALID_FIELDS", "scrap_loss must be strictly less than units consumed", http_status=400
            )
        if int(cb["paper_units"]) < units:
            raise V04NeighborhoodError(
                "INSUFFICIENT_MATERIAL",
                f"Need {units} paper_units, only {cb['paper_units']} available",
                http_status=409,
            )
        if len(cb["cards"]) >= MAX_CARDS:
            raise V04NeighborhoodError("CARD_LIMIT_REACHED", "Too many cards on bench", http_status=409)

        if payload.get("card_id") is not None:
            cid = _require_id(payload["card_id"], field_name="card_id")
            if cid in cb["cards"]:
                raise V04NeighborhoodError("CARD_ID_EXISTS", f"Card {cid!r} already exists", http_status=409)
        else:
            cb["card_seq"] = int(cb.get("card_seq") or 0) + 1
            cid = f"card_{cb['card_seq']:03d}"

        card_units = units - scrap_loss
        cb["paper_units"] = int(cb["paper_units"]) - units
        cb["scrap_units"] = int(cb["scrap_units"]) + scrap_loss
        cb["consumed_in_cards_units"] = int(cb["consumed_in_cards_units"]) + card_units

        title = _optional_text(payload.get("title"), field_name="title", max_len=80) or "手裁纸卡"
        draft_text = _optional_text(
            payload.get("draft_text"), field_name="draft_text", max_len=600, allow_newlines=True
        )
        src_art = _optional_text(
            payload.get("source_artifact_id"), field_name="source_artifact_id", max_len=160
        )
        work_ref = _optional_text(payload.get("work_ref"), field_name="work_ref", max_len=160)

        card_doc = {
            "card_id": cid,
            "title": title,
            "material_units": card_units,
            "inscribed_text": None,
            "inscribed_revision": 0,
            "draft_text": draft_text,
            "shared_or_displayed": False,
            "displayed_at_bookstore": False,
            "displayed_revision": None,
            "displayed_text": None,
            "place_id": "home",
            "source_artifact_id": src_art,
            "work_ref": work_ref,
            "created_at": now_str,
            "inscribed_at": None,
        }
        cb["cards"][cid] = card_doc
        return {
            "operation": "cut_card",
            "card_id": cid,
            "material_units": card_units,
            "paper_units": cb["paper_units"],
            "scrap_units": cb["scrap_units"],
        }

    if op == "edit_card_draft":
        cid = _require_id(payload.get("card_id"), field_name="card_id")
        card = cb["cards"].get(cid)
        if card is None:
            raise V04NeighborhoodError("CARD_NOT_FOUND", f"Unknown card {cid!r}", http_status=404)
        draft = _clean_text(
            payload.get("draft_text") if payload.get("draft_text") is not None else payload.get("text"),
            field_name="draft_text",
            max_len=600,
            allow_newlines=True,
        )
        card["draft_text"] = draft
        # Crucial (Ch.40 §五): editing draft NEVER mutates inscribed_text or inscribed_revision!
        return {
            "operation": "edit_card_draft",
            "card_id": cid,
            "inscribed_revision": card["inscribed_revision"],
            "inscribed_text_unchanged": True,
        }

    if op == "inscribe_card":
        cid = _require_id(payload.get("card_id"), field_name="card_id")
        card = cb["cards"].get(cid)
        if card is None:
            raise V04NeighborhoodError("CARD_NOT_FOUND", f"Unknown card {cid!r}", http_status=404)
        if int(card.get("inscribed_revision") or 0) >= 1:
            raise V04NeighborhoodError(
                "CARD_ALREADY_INSCRIBED",
                "Card already has inscribed_revision >= 1; use transcribe_card to re-label/transcribe",
                http_status=409,
            )
        text = _clean_text(
            payload.get("text"), field_name="text", max_len=600, allow_newlines=True
        )
        card["inscribed_text"] = text
        card["inscribed_revision"] = 1
        card["inscribed_at"] = now_str
        if payload.get("title") is not None:
            card["title"] = _clean_text(payload["title"], field_name="title", max_len=80)
        if payload.get("draft_text") is not None:
            card["draft_text"] = _clean_text(
                payload["draft_text"], field_name="draft_text", max_len=600, allow_newlines=True
            )
        if payload.get("shared_or_displayed") is not None:
            if not isinstance(payload["shared_or_displayed"], bool):
                raise V04NeighborhoodError(
                    "INVALID_FIELDS", "shared_or_displayed must be boolean", http_status=400
                )
            card["shared_or_displayed"] = payload["shared_or_displayed"]
        if payload.get("source_artifact_id") is not None:
            card["source_artifact_id"] = _clean_text(
                payload["source_artifact_id"], field_name="source_artifact_id", max_len=160
            )
        if payload.get("work_ref") is not None:
            card["work_ref"] = _clean_text(payload["work_ref"], field_name="work_ref", max_len=160)

        return {
            "operation": "inscribe_card",
            "card_id": cid,
            "inscribed_revision": 1,
            "shared_or_displayed": card["shared_or_displayed"],
        }

    if op == "transcribe_card":
        cid = _require_id(payload.get("card_id"), field_name="card_id")
        card = cb["cards"].get(cid)
        if card is None:
            raise V04NeighborhoodError("CARD_NOT_FOUND", f"Unknown card {cid!r}", http_status=404)
        raw_txt = payload.get("text") if payload.get("text") is not None else card.get("draft_text")
        text = _clean_text(raw_txt, field_name="text", max_len=600, allow_newlines=True)
        card["inscribed_text"] = text
        card["inscribed_revision"] = int(card.get("inscribed_revision") or 0) + 1
        card["inscribed_at"] = now_str
        if payload.get("shared_or_displayed") is not None:
            if not isinstance(payload["shared_or_displayed"], bool):
                raise V04NeighborhoodError(
                    "INVALID_FIELDS", "shared_or_displayed must be boolean", http_status=400
                )
            card["shared_or_displayed"] = payload["shared_or_displayed"]
        return {
            "operation": "transcribe_card",
            "card_id": cid,
            "inscribed_revision": card["inscribed_revision"],
            "shared_or_displayed": card["shared_or_displayed"],
        }

    if op == "share_card":
        cid = _require_id(payload.get("card_id"), field_name="card_id")
        card = cb["cards"].get(cid)
        if card is None:
            raise V04NeighborhoodError("CARD_NOT_FOUND", f"Unknown card {cid!r}", http_status=404)
        if int(card.get("inscribed_revision") or 0) < 1:
            raise V04NeighborhoodError(
                "CARD_NOT_INSCRIBED", "Inscribe card before sharing", http_status=409
            )
        flag = payload.get("shared_or_displayed", True)
        if not isinstance(flag, bool):
            raise V04NeighborhoodError(
                "INVALID_FIELDS", "shared_or_displayed must be boolean", http_status=400
            )
        card["shared_or_displayed"] = flag
        return {
            "operation": "share_card",
            "card_id": cid,
            "shared_or_displayed": flag,
        }

    if op in ("box_step", "advance_box", "set_aside_box"):
        box = cb["card_organizer_box"]
        if op == "set_aside_box":
            target_step = "set_aside"
        else:
            raw_step = target_step_shortcut or payload.get("target_step")
            target_step = _clean_text(raw_step, field_name="target_step", max_len=32)
        if target_step not in BOX_STEPS:
            raise V04NeighborhoodError(
                "INVALID_FIELDS", f"target_step must be one of {BOX_STEPS}", http_status=400
            )

        if target_step == "divider_cut":
            need_cut = int(box.get("dividers_cut") or 0) == 0 or payload.get("units") is not None
            if need_cut:
                units = _positive_int(payload.get("units", 1), field_name="units", maximum=32)
                scrap_loss = _nonneg_int(payload.get("scrap_loss", 0), field_name="scrap_loss", maximum=32)
                if scrap_loss >= units:
                    raise V04NeighborhoodError(
                        "INVALID_FIELDS", "scrap_loss must be less than units", http_status=400
                    )
                if int(cb["paper_units"]) < units:
                    raise V04NeighborhoodError(
                        "INSUFFICIENT_MATERIAL",
                        f"Need {units} paper_units for divider, only {cb['paper_units']} available",
                        http_status=409,
                    )
                div_units = units - scrap_loss
                cb["paper_units"] = int(cb["paper_units"]) - units
                cb["scrap_units"] = int(cb["scrap_units"]) + scrap_loss
                cb["consumed_in_box_units"] = int(cb["consumed_in_box_units"]) + div_units
                box["dividers_cut"] = int(box.get("dividers_cut") or 0) + 1
                dividers = list(box.get("dividers") or [])
                dividers.append({
                    "divider_id": f"divider_{box['dividers_cut']:02d}",
                    "material_units": div_units,
                    "cut_at": now_str,
                })
                box["dividers"] = dividers
        elif target_step in ("trial_fitted", "finished") and int(box.get("dividers_cut") or 0) == 0:
            raise V04NeighborhoodError(
                "DIVIDER_REQUIRED",
                "Cut at least one divider ('divider_cut') before trial_fitted or finished",
                http_status=409,
            )

        if target_step == "set_aside":
            if box.get("step") != "set_aside":
                box["last_active_step"] = box.get("step")
            box["step"] = "set_aside"
        else:
            box["step"] = target_step
            box["last_active_step"] = target_step

        if payload.get("fit_note") is not None:
            box["fit_note"] = _clean_text(payload["fit_note"], field_name="fit_note", max_len=240)
        box["updated_at"] = now_str
        return {
            "operation": "box_step",
            "step": box["step"],
            "dividers_cut": box["dividers_cut"],
            "fit_note": box["fit_note"],
            "paper_units": cb["paper_units"],
        }

    if op == "repair_patch":
        box = cb["card_organizer_box"]
        if payload.get("units") is not None:
            units = _nonneg_int(payload["units"], field_name="units", maximum=16)
            if units > 0:
                if int(cb["paper_units"]) < units:
                    raise V04NeighborhoodError(
                        "INSUFFICIENT_MATERIAL",
                        f"Need {units} paper_units for patch, only {cb['paper_units']} available",
                        http_status=409,
                    )
                cb["paper_units"] = int(cb["paper_units"]) - units
                cb["consumed_in_box_units"] = int(cb["consumed_in_box_units"]) + units
        patch_note = (
            _optional_text(payload.get("patch_note"), field_name="patch_note", max_len=240)
            or "局部修补松脱标签与纸隔板折角"
        )
        box["visible_patch"] = True
        box["patch_count"] = int(box.get("patch_count") or 0) + 1
        patches = list(box.get("patches") or [])
        patches.append({
            "patch_id": f"patch_{box['patch_count']:02d}",
            "note": patch_note,
            "visible_patch": True,
            "patched_at": now_str,
        })
        box["patches"] = patches
        box["updated_at"] = now_str
        return {
            "operation": "repair_patch",
            "visible_patch": True,
            "patch_count": box["patch_count"],
            "patch_note": patch_note,
        }

    raise V04NeighborhoodError(
        "INVALID_FIELDS", f"Unsupported craft operation {op!r}", http_status=400
    )


_CONCERN_SEGMENT_SPLIT_RE = re.compile(r"[^0-9A-Za-z一-鿿]+")
_CJK_RUN_RE = re.compile(r"[一-鿿]+")


def _book_concern_corpus(book: Mapping[str, Any]) -> str:
    """Flatten the browseable non-full-text fields of one book into one haystack."""
    parts: list[str] = [
        str(book.get("title") or ""),
        str(book.get("cover_summary") or ""),
    ]
    toc = book.get("toc")
    if isinstance(toc, (list, tuple)):
        parts.extend(str(entry) for entry in toc)
    parts.append(str(book.get("sample_excerpt") or ""))
    return "\n".join(parts)


def _iter_concern_segments(cue: str) -> list[str]:
    return [seg for seg in _CONCERN_SEGMENT_SPLIT_RE.split(cue) if seg]


def _match_concern_cues(
    book: Mapping[str, Any],
    focus_question: str,
    concern_keywords: Sequence[str],
) -> list[str]:
    """Return the cue fragments that catch the eye for this book (never mutates the book)."""
    corpus = _book_concern_corpus(book)
    hay = corpus.casefold()
    cues: list[str] = []
    if isinstance(focus_question, str) and focus_question.strip():
        cues.append(focus_question.strip())
    for kw in concern_keywords or ():
        if isinstance(kw, str) and kw.strip():
            cues.append(kw.strip())

    matched: list[str] = []
    for cue in cues:
        for seg in _iter_concern_segments(cue):
            seg_fold = seg.casefold()
            if seg_fold in hay:
                matched.append(seg)
                continue
            # Chinese cues are compound words; a 2-character landmark is enough to
            # let the eye catch the shelf without pretending the book was understood.
            if len(seg) >= 2 and _CJK_RUN_RE.fullmatch(seg):
                for i in range(len(seg) - 1):
                    gram = seg[i : i + 2]
                    if gram in corpus:
                        matched.append(gram)
                        break

    deduped: list[str] = []
    for item in matched:
        if item not in deduped:
            deduped.append(item)
    return deduped


def _concern_noticed_angle(
    book: Mapping[str, Any],
    focus_question: str,
    matched_cues: Sequence[str],
) -> str:
    """Explain, in-world, why the gaze stopped on this spine (not what the whole book says)."""
    title = str(book.get("title") or "")
    question = focus_question.strip() if isinstance(focus_question, str) else ""
    if matched_cues:
        cue_text = "、".join(list(matched_cues)[:3])
        if question:
            return (
                f"刚才眼角停在这本《{title}》上：书里“{cue_text}”这一角，"
                f"正好接上了你心里惦记的“{question}”。"
            )
        return f"刚才眼角停在这本《{title}》上：书里“{cue_text}”这一角和你此刻惦记的事对上了。"
    if question:
        return f"你翻着《{title}》，心里惦记的“{question}”暂时没在封面、目录和试读里落定。"
    return f"你翻着《{title}》，暂时没有哪一角特别勾住你此刻的念头。"


def _book_in_shelf_view_range(book: Mapping[str, Any]) -> bool:
    """Whether the book currently sits inside the shelf field of view."""
    status = str(book.get("status") or "")
    if status in ("available", "reserved"):
        return True
    return (
        str(book.get("custody_place_id") or "") == "bookstore"
        and str(book.get("holder") or "") == "bookstore"
    )


def _read_optional_json_readonly(path: Path) -> Optional[Mapping[str, Any]]:
    """Read an optional JSON mapping with 100% zero disk writes (symlink-safe)."""
    try:
        if path.is_symlink() or not path.is_file():
            return None
        doc = json.loads(path.read_text(encoding="utf-8"))
        return doc if isinstance(doc, Mapping) else None
    except (OSError, UnicodeError, ValueError, TypeError):
        return None


def _gather_subject_shelf_concerns_readonly(
    root: Path, state: Mapping[str, Any]
) -> tuple[str, list[str], list[dict[str, Any]]]:
    """Gather subject-side active concerns in memory with 100% zero disk writes."""
    focus_candidates: list[str] = []
    keyword_candidates: list[str] = []
    concern_rows: list[dict[str, Any]] = []
    seen_texts: set[str] = set()

    def _add_concern(text: Any, *, source: str, cid: str = "", as_focus: bool = False) -> None:
        cleaned = " ".join(str(text or "").split()).strip()
        if not cleaned or cleaned in seen_texts:
            return
        seen_texts.add(cleaned)
        concern_id = str(cid or _stable_id("concern", source, cleaned))
        concern_rows.append({
            "concern_id": concern_id,
            "concern_text": cleaned,
            "source": source,
        })
        if as_focus and not focus_candidates:
            focus_candidates.append(cleaned)
        else:
            keyword_candidates.append(cleaned)

    pub = state.get("public_life")
    b_store = pub.get("bookstore") if isinstance(pub, Mapping) else None
    shelf_focus = b_store.get("last_shelf_focus") if isinstance(b_store, Mapping) else None
    if isinstance(shelf_focus, Mapping):
        fq = shelf_focus.get("focus_question")
        if isinstance(fq, str) and fq.strip():
            _add_concern(fq, source="bookstore_focus", as_focus=True)
        for kw in shelf_focus.get("concern_keywords") or ():
            if isinstance(kw, str) and kw.strip():
                _add_concern(kw, source="bookstore_keyword")

    echoes_doc = _read_optional_json_readonly(root / "phone" / "v08_emergent_echoes.json")
    if isinstance(echoes_doc, Mapping):
        for row in echoes_doc.get("future_self_questions") or []:
            if not isinstance(row, Mapping) or str(row.get("status") or "") != "open":
                continue
            qid = str(row.get("question_id") or "")
            _add_concern(
                row.get("question_cn"),
                source="future_self_question",
                cid=qid,
                as_focus=True,
            )
            for kw in row.get("keywords") or ():
                if isinstance(kw, str) and kw.strip():
                    _add_concern(kw, source="future_self_keyword")
        for row in echoes_doc.get("day_directions") or []:
            if not isinstance(row, Mapping) or str(row.get("status") or "") == "faded":
                continue
            _add_concern(row.get("horizon_note_cn"), source="emergent_day_direction")

    elastic_doc = _read_optional_json_readonly(root / "phone" / "v04_elastic_play.json")
    if isinstance(elastic_doc, Mapping):
        dd = elastic_doc.get("day_direction")
        if isinstance(dd, Mapping) and str(dd.get("status") or "") not in ("idle", "cleared", "dropped"):
            _add_concern(
                dd.get("current_focus") or dd.get("direction"),
                source="elastic_day_direction",
                cid=str(dd.get("direction_id") or ""),
                as_focus=True,
            )
            _add_concern(dd.get("direction"), source="elastic_day_direction")
        for proj in elastic_doc.get("personal_projects") or []:
            if not isinstance(proj, Mapping):
                continue
            if str(proj.get("status") or "") in ("paused", "retired", "dropped"):
                continue
            _add_concern(
                proj.get("purpose_cn") or proj.get("next_step_cn"),
                source="personal_project",
                cid=str(proj.get("project_id") or ""),
            )

    resolved_paths = _instance_paths.resolve_instance_paths(root)
    agency_candidates = (
        resolved_paths.agency_depth_state_json,
        root / "state" / "v02_agency_depth_state.json",
        root / "phone" / "v02_agency_depth_state.json",
        resolved_paths.legacy_nested_agency_depth_json,
    )
    seen_agency: set[str] = set()
    for agency_path in agency_candidates:
        akey = str(agency_path)
        if akey in seen_agency:
            continue
        seen_agency.add(akey)
        agency_doc = _read_optional_json_readonly(agency_path)
        if not isinstance(agency_doc, Mapping):
            continue
        for inq in agency_doc.get("inquiries") or []:
            if not isinstance(inq, Mapping):
                continue
            if str(inq.get("status") or "").upper() not in ("OPEN", "INVESTIGATING", "ACTIVE"):
                continue
            _add_concern(
                inq.get("question") or inq.get("topic") or inq.get("title"),
                source="agency_inquiry",
                cid=str(inq.get("inquiry_id") or ""),
                as_focus=True,
            )

    cb = state.get("craft_bench")
    box = cb.get("card_organizer_box") if isinstance(cb, Mapping) else None
    if isinstance(box, Mapping) and box.get("fit_note"):
        _add_concern(box.get("fit_note"), source="craft_box_fit_note")

    primary_focus = focus_candidates[0] if focus_candidates else ""
    extra_keywords = [kw for kw in keyword_candidates if kw != primary_focus]
    return primary_focus, extra_keywords, concern_rows


def _build_public_shelf_books(
    books: Mapping[str, Any], display_cards: Sequence[Any]
) -> tuple[list[str], list[dict[str, Any]], list[dict[str, Any]]]:
    public_cards: list[dict[str, Any]] = []
    for card in display_cards or ():
        if not isinstance(card, Mapping):
            continue
        public_cards.append({
            "card_id": str(card.get("card_id") or ""),
            "title": str(card.get("title") or ""),
            "displayed_revision": card.get("displayed_revision"),
            "displayed_text": str(card.get("displayed_text") or ""),
            "private_draft_exposed": False,
        })
    public_notes = [c["displayed_text"] for c in public_cards if c["displayed_text"]]

    in_range_ids: list[str] = []
    public_books: list[dict[str, Any]] = []
    for raw_bid, book in books.items():
        if not isinstance(book, Mapping) or not _book_in_shelf_view_range(book):
            continue
        bid = str(raw_bid)
        in_range_ids.append(bid)
        public_books.append({
            "book_id": bid,
            "title": str(book.get("title") or ""),
            "author_name": str(book.get("author_name") or ""),
            "cover_summary": str(book.get("cover_summary") or ""),
            "status": str(book.get("status") or "available"),
            "public_display_notes": list(public_notes),
            "in_range": True,
            "full_text_dumped": False,
        })
    return in_range_ids, public_books, public_cards


def _project_partner_scrubbed_shelf_zero_write(state: Mapping[str, Any]) -> dict[str, Any]:
    """Deep-scrubbed partner shelf view: zero private concerns, zero matched cues, zero counts."""
    public_life = state.get("public_life")
    bookstore = public_life.get("bookstore") if isinstance(public_life, Mapping) else None
    books = bookstore.get("books") if isinstance(bookstore, Mapping) else None
    if not isinstance(books, Mapping):
        books = {}
    display_cards = (
        bookstore.get("display_cards") if isinstance(bookstore, Mapping) else None
    ) or []
    in_range_ids, public_books, public_cards = _build_public_shelf_books(books, display_cards)
    return {
        "in_range_book_ids": in_range_ids,
        "noticed_items": [],
        "tinted_books": [],
        "untinted_books": copy.deepcopy(public_books),
        "public_shelf_books": public_books,
        "public_display_cards": public_cards,
        "active_concerns": [],
        "focus_question": "",
        "concern_keywords": [],
        "private_concerns_scrubbed": True,
        "llm_calls": 0,
        "zero_write": True,
    }


def project_concern_tinted_shelf_zero_write(
    day_root: Path | str,
    *,
    focus_question: str = "",
    concern_keywords: Sequence[str] = (),
    now_iso: str | None = None,
    preloaded_state: Optional[Mapping[str, Any]] = None,
    auto_discover_concerns: bool = False,
) -> dict[str, Any]:
    """Zero-write projection of the bookstore shelf under one concern filter (Ch.23).

    Only books inside the shelf field of view are considered.  A book is ``noticed``
    when its title / cover summary / TOC / sample excerpt matches the current
    ``focus_question`` or ``concern_keywords``; noticing one slice of the cover or
    TOC never means the whole book was understood or dumped.  When nothing matches,
    ``noticed_items`` is an honest empty list.

    Reads ``load_state_readonly`` only: no mkdir, no temp file, no mtime change,
    ``llm_calls == 0``.
    """
    root = Path(day_root)
    if preloaded_state is None:
        state, _exists = load_state_readonly(root)
    else:
        state = dict(preloaded_state)

    public_life = state.get("public_life")
    bookstore = public_life.get("bookstore") if isinstance(public_life, Mapping) else None
    books = bookstore.get("books") if isinstance(bookstore, Mapping) else None
    if not isinstance(books, Mapping):
        books = {}
    display_cards = (
        bookstore.get("display_cards") if isinstance(bookstore, Mapping) else None
    ) or []

    focus_clean = " ".join(str(focus_question).split()) if focus_question else ""
    keywords_clean: list[str] = []
    for kw in concern_keywords or ():
        if isinstance(kw, str):
            cleaned_kw = " ".join(kw.split())
            if cleaned_kw:
                keywords_clean.append(cleaned_kw)

    active_concerns: list[dict[str, Any]] = []
    if auto_discover_concerns and not focus_clean and not keywords_clean:
        focus_clean, keywords_clean, active_concerns = _gather_subject_shelf_concerns_readonly(
            root, state
        )
    else:
        if focus_clean:
            active_concerns.append({
                "concern_id": _stable_id("concern", "explicit_focus", focus_clean),
                "concern_text": focus_clean,
                "source": "explicit_focus",
            })
        for kw in keywords_clean:
            active_concerns.append({
                "concern_id": _stable_id("concern", "explicit_keyword", kw),
                "concern_text": kw,
                "source": "explicit_keyword",
            })

    in_range_book_ids, public_books, public_cards = _build_public_shelf_books(books, display_cards)
    public_by_id = {b["book_id"]: b for b in public_books}
    noticed_items: list[dict[str, Any]] = []
    untinted_books: list[dict[str, Any]] = []
    for book_id in in_range_book_ids:
        book = books.get(book_id)
        if not isinstance(book, Mapping):
            continue
        matched = _match_concern_cues(book, focus_clean, keywords_clean)
        if not matched:
            untinted_books.append(copy.deepcopy(public_by_id[book_id]))
            continue
        noticed_items.append(
            {
                "book_id": book_id,
                "title": str(book.get("title") or ""),
                "noticed_angle_cn": _concern_noticed_angle(book, focus_clean, matched),
                "matched_cues": matched,
                "in_range": True,
                "noticed": True,
                "understood": False,
                "full_text_dumped": False,
            }
        )

    return {
        "in_range_book_ids": in_range_book_ids,
        "noticed_items": noticed_items,
        "tinted_books": copy.deepcopy(noticed_items),
        "untinted_books": untinted_books,
        "public_shelf_books": public_books,
        "public_display_cards": public_cards,
        "active_concerns": active_concerns,
        "focus_question": focus_clean,
        "concern_keywords": keywords_clean,
        "private_concerns_scrubbed": False,
        "llm_calls": 0,
        "zero_write": True,
    }


def _subject_at_bookstore_counter(state: Mapping[str, Any]) -> bool:
    """Whether the subject's body is standing at the bookstore counter right now.

    Reads the existing v04 journey anchor only (no new field, no shadow presence
    flag): ``at_place``/``arrived`` *and* ``current_place_id == "bookstore"``.
    Walking there, pausing at a junction, or standing anywhere else means the
    counter -- and anything on it -- is out of sight.
    """
    journey = state.get("journey") if isinstance(state.get("journey"), Mapping) else {}
    place = str(journey.get("current_place_id") or "").strip().lower()
    st = str(journey.get("state") or "").strip().lower()
    return place == "bookstore" and st in ("at_place", "arrived")


def active_subject_reservation_ids(
    state: Mapping[str, Any], now_dt: datetime
) -> list[str]:
    """Book ids the subject herself reserved and may still pick up right now.

    The book row is the only authority: ``status == "reserved"``,
    ``reserved_by == "subject"`` and a ``reservation_expires_at`` strictly in the
    future.  At or past the deadline the row no longer counts as an active
    agreement even on a zero-write read where the settle pass has not run yet, so
    an expired hold can never be renewed or enforced through the old record.
    """
    public_life = state.get("public_life") if isinstance(state, Mapping) else None
    bookstore = public_life.get("bookstore") if isinstance(public_life, Mapping) else None
    books = bookstore.get("books") if isinstance(bookstore, Mapping) else None
    if not isinstance(books, Mapping):
        return []
    active: list[str] = []
    for bid in sorted(books):
        book = books.get(bid)
        if not isinstance(book, Mapping):
            continue
        if str(book.get("status") or "") != "reserved":
            continue
        if str(book.get("reserved_by") or "") != "subject":
            continue
        if not book.get("reservation_expires_at"):
            continue
        try:
            expires_at = parse_iso_moment(
                book["reservation_expires_at"], field_name="reservation_expires_at"
            )
        except V04NeighborhoodError:
            continue
        if now_dt < expires_at:
            active.append(str(bid))
    return active


def _handle_bookstore_service(
    state: dict[str, Any],
    payload: Mapping[str, Any],
    *,
    now_dt: datetime,
    root: Path | str,
    actor_side: str = "subject",
) -> dict[str, Any]:
    raw_svc = payload.get("service") if payload.get("service") is not None else payload.get("operation")
    svc = _clean_text(raw_svc, field_name="service", max_len=40)
    b_store = state["public_life"]["bookstore"]
    books = b_store["books"]
    open_now = _is_bookstore_open(now_dt)
    now_str = format_iso(now_dt)
    life = _ensure_shopkeeper_life(b_store)
    # Data-driven resident requests are seeded lazily on the mutable world copy;
    # an already recorded answer/decision/delivery is never reset.
    request_rows = _ensure_resident_requests(
        b_store, _read_resident_request_configs_zero_write(root)
    )
    # Keep the persisted task block aligned with the clock after lazy normalization.
    _settle_shopkeeper_life_in_place(state, now_dt)

    if svc == "browse_book":
        if not open_now:
            raise V04NeighborhoodError(
                "BOOKSTORE_CLOSED", "Bookstore is only open 10:00-19:00", http_status=409
            )
        bid = _require_id(payload.get("book_id"), field_name="book_id")
        book = books.get(bid)
        if book is None:
            raise V04NeighborhoodError("BOOK_NOT_FOUND", f"Unknown book {bid!r}", http_status=404)
        browse_result: dict[str, Any] = {
            "service": "browse_book",
            "book_id": bid,
            "title": book["title"],
            "author_name": book["author_name"],
            "cover_summary": book["cover_summary"],
            "toc": list(book["toc"]),
            "sample_excerpt": book["sample_excerpt"],
            "full_text_dumped": False,
        }
        if (
            payload.get("focus_question") is not None
            or payload.get("concern_keywords") is not None
        ):
            focus_clean = (
                _clean_text(payload["focus_question"], field_name="focus_question", max_len=200)
                if payload.get("focus_question") is not None
                else ""
            )
            keywords_clean: list[str] = []
            raw_keywords = payload.get("concern_keywords")
            if raw_keywords is not None:
                if isinstance(raw_keywords, (str, bytes)) or not isinstance(
                    raw_keywords, (list, tuple)
                ):
                    raise V04NeighborhoodError(
                        "INVALID_FIELDS",
                        "concern_keywords must be a list of strings",
                        http_status=400,
                    )
                for item in raw_keywords:
                    keywords_clean.append(
                        _clean_text(item, field_name="concern_keywords", max_len=80)
                    )
            matched = _match_concern_cues(book, focus_clean, keywords_clean)
            b_store["last_shelf_focus"] = {
                "focus_question": focus_clean,
                "concern_keywords": list(keywords_clean),
                "updated_at": now_str,
            }
            browse_result["focus_question"] = focus_clean
            browse_result["noticed_angle_cn"] = _concern_noticed_angle(book, focus_clean, matched)
            browse_result["understood"] = False
            browse_result["full_text_dumped"] = False
        return browse_result

    if svc == "reserve_book":
        if not open_now:
            raise V04NeighborhoodError(
                "BOOKSTORE_CLOSED", "Bookstore is only open 10:00-19:00", http_status=409
            )
        bid = _require_id(payload.get("book_id"), field_name="book_id")
        book = books.get(bid)
        if book is None:
            raise V04NeighborhoodError("BOOK_NOT_FOUND", f"Unknown book {bid!r}", http_status=404)
        if book["status"] != "available":
            raise V04NeighborhoodError(
                "BOOK_NOT_AVAILABLE",
                f"Book {bid!r} is currently {book['status']!r}",
                http_status=409,
            )
        if payload.get("expires_at") is not None:
            exp_dt = parse_iso_moment(payload["expires_at"], field_name="expires_at")
            if exp_dt <= now_dt:
                raise V04NeighborhoodError(
                    "INVALID_FIELDS", "expires_at must be in the future", http_status=400
                )
        else:
            hold_h_raw = payload.get("hold_hours", 24)
            if isinstance(hold_h_raw, bool) or not isinstance(hold_h_raw, (int, float)) or hold_h_raw <= 0 or hold_h_raw > 168:
                raise V04NeighborhoodError(
                    "INVALID_FIELDS", "hold_hours must be within (0, 168]", http_status=400
                )
            exp_dt = now_dt + timedelta(seconds=round(float(hold_h_raw) * 3600.0))

        book["status"] = "reserved"
        book["reserved_by"] = "subject"
        book["reserved_at"] = now_str
        book["reservation_expires_at"] = format_iso(exp_dt)
        book["ownership_transferred"] = False
        book["paid"] = False
        return {
            "service": "reserve_book",
            "book_id": bid,
            "status": "reserved",
            "expires_at": book["reservation_expires_at"],
            "ownership_transferred": False,
            "paid": False,
        }

    if svc == "borrow_book":
        if not open_now:
            raise V04NeighborhoodError(
                "BOOKSTORE_CLOSED", "Bookstore is only open 10:00-19:00", http_status=409
            )
        bid = _require_id(payload.get("book_id"), field_name="book_id")
        book = books.get(bid)
        if book is None:
            raise V04NeighborhoodError("BOOK_NOT_FOUND", f"Unknown book {bid!r}", http_status=404)
        if book["status"] not in ("available", "reserved"):
            raise V04NeighborhoodError(
                "BOOK_NOT_AVAILABLE",
                f"Book {bid!r} cannot be borrowed in state {book['status']!r}",
                http_status=409,
            )
        if book["status"] == "reserved":
            # Ch.42 §三 预留：留在柜台的那一册只交回给预留的人，而且必须在营业的柜台
            # 当面交接。到期释放已由 settle 在命令前完成，所以过了约定时间就不再是
            # 有效预留，旧的约定不能变成强取，也不会自动续期；没取也不扣任何关系。
            if str(book.get("reserved_by") or "") != "subject":
                raise V04NeighborhoodError(
                    "BOOK_NOT_AVAILABLE",
                    f"Book {bid!r} is reserved for another holder",
                    http_status=409,
                )
            if not _subject_at_bookstore_counter(state):
                raise V04NeighborhoodError(
                    "NOT_AT_COUNTER",
                    "A reserved book can only be picked up in person at the bookstore counter",
                    http_status=409,
                )
        loan_days = _positive_int(payload.get("loan_days", 7), field_name="loan_days", maximum=30)
        book["status"] = "borrowed"
        book["holder"] = "subject"
        book["custody_place_id"] = str(state["journey"].get("current_place_id") or "bookstore")
        book["reserved_by"] = None
        book["reservation_expires_at"] = None
        book["borrowed_at"] = now_str
        book["due_at"] = format_iso(now_dt + timedelta(days=loan_days))
        book["return_receipt_kind"] = None
        book["shopkeeper_received"] = False
        book["ownership_transferred"] = False

        carried = list(state["journey"].get("carried_item_ids") or [])
        for extra in (bid, payload.get("carrier_item_id")):
            token = str(extra or "").strip()
            if token and token not in carried:
                carried.append(token)
        state["journey"]["carried_item_ids"] = carried
        _remember_shopkeeper_interaction(
            life,
            kind="borrow_book",
            ref_id=bid,
            note_cn=f"借走了《{book['title']}》",
            at_iso=now_str,
        )

        return {
            "service": "borrow_book",
            "book_id": bid,
            "status": "borrowed",
            "item_owner": "bookstore",
            "holder": "subject",
            "due_at": book["due_at"],
            "ownership_transferred": False,
        }

    if svc == "return_book":
        bid = _require_id(payload.get("book_id"), field_name="book_id")
        book = books.get(bid)
        if book is None:
            raise V04NeighborhoodError("BOOK_NOT_FOUND", f"Unknown book {bid!r}", http_status=404)
        if book["status"] != "borrowed" or book.get("holder") != "subject":
            raise V04NeighborhoodError(
                "BOOK_NOT_BORROWED", f"Book {bid!r} is not currently borrowed by subject", http_status=409
            )
        via_box = payload.get("via_return_box", False)
        if not isinstance(via_box, bool):
            raise V04NeighborhoodError(
                "INVALID_FIELDS", "via_return_box must be boolean", http_status=400
            )
        raw_box_id = (
            _require_id(payload["return_box_id"], field_name="return_box_id")
            if payload.get("return_box_id") is not None
            else None
        )
        ret_loc = "bookstore"
        if payload.get("return_location") is not None:
            ret_loc = _clean_text(payload["return_location"], field_name="return_location", max_len=48)
            known_box_places = {
                p
                for b in read_return_handoff_boxes_zero_write(root)
                for p in (b.get("reachable_places") or ())
            }
            if ret_loc not in ("porch", "bookstore") and ret_loc not in known_box_places:
                raise V04NeighborhoodError(
                    "INVALID_FIELDS", "return_location must be a known return place", http_status=400
                )

        use_return_box = (not open_now) or via_box or ret_loc == "porch" or raw_box_id is not None
        target_box: Optional[dict[str, Any]] = None
        if use_return_box:
            journey_doc = state.get("journey") if isinstance(state.get("journey"), Mapping) else {}
            j_state = str(journey_doc.get("state") or "").strip().lower()
            in_transit = j_state in ("in_transit", "paused_at_node") and not str(journey_doc.get("current_place_id") or "").strip()
            j_place = str(journey_doc.get("current_place_id") or "home").strip()
            target_box = _resolve_target_return_box(
                root,
                source_ring="bookstore",
                return_box_id=raw_box_id,
                ret_loc=ret_loc,
                presence={"in_transit": in_transit, "place_id": j_place},
            )
            if target_box is not None:
                if not _box_accepts_loan(target_box, source_ring="bookstore"):
                    raise V04NeighborhoodError(
                        "WRONG_RETURN_RECIPIENT",
                        f"Return box {target_box['box_id']!r} is not designated for this item's recipient",
                        http_status=409,
                    )
                if (not open_now) and not bool(target_box.get("accessible_when_closed", True)):
                    raise V04NeighborhoodError(
                        "UNREACHABLE_RETURN_BOX",
                        f"Return box {target_box['box_id']!r} is inaccessible when closed",
                        http_status=409,
                    )
                if raw_box_id is not None:
                    if open_now and bool(target_box.get("after_hours_only", True)):
                        raise V04NeighborhoodError(
                            "RESIDENT_CURRENTLY_AVAILABLE",
                            "Shopkeeper is open now; return directly at counter",
                            http_status=409,
                        )
                    if in_transit or j_place not in (target_box.get("reachable_places") or ()):
                        raise V04NeighborhoodError(
                            "UNREACHABLE_RETURN_BOX",
                            f"Subject at {j_place!r} cannot reach return box {target_box['box_id']!r}",
                            http_status=409,
                        )
                occ_count, _occ_rows = _box_occupied_count_zero_write(state, root, target_box["box_id"])
                if occ_count >= int(target_box["capacity_slots"]):
                    raise V04NeighborhoodError(
                        "CAPACITY_FULL",
                        f"Return box {target_box['box_id']!r} is full ({occ_count}/{target_box['capacity_slots']})",
                        http_status=409,
                    )

        # Remove both v04 item id and v08 physical mirror id from carried items
        drop_carry = {bid, f"nb_bookstore_{bid}"}
        state["journey"]["carried_item_ids"] = [
            x for x in (state["journey"].get("carried_item_ids") or []) if x not in drop_carry
        ]
        book["returned_at"] = now_str
        book["due_at"] = None

        # Crucial (Ch.42 §三): closed store or return box NEVER fakes shopkeeper_received!
        if use_return_box:
            box_holder = target_box["box_id"] if target_box is not None else "bookstore_return_box"
            box_place = (
                str(target_box.get("v04_place_id") or ret_loc)
                if target_box is not None
                else ret_loc
            )
            book["status"] = "return_box_pending"
            book["holder"] = box_holder
            book["return_box_id"] = target_box["box_id"] if target_box is not None else None
            book["custody_place_id"] = box_place
            book["return_receipt_kind"] = "return_box_pending"
            book["shopkeeper_received"] = False
            book["received_at"] = None
            book["received_from_return_box_id"] = None
        else:
            book["status"] = "available"
            book["holder"] = "bookstore"
            book["return_box_id"] = None
            book["custody_place_id"] = "bookstore"
            book["return_receipt_kind"] = "shopkeeper_received"
            book["shopkeeper_received"] = True
            book["received_at"] = now_str
            book["received_from_return_box_id"] = None
            _remember_shopkeeper_interaction(
                life,
                kind="return_book",
                ref_id=bid,
                note_cn=f"把《{book['title']}》还回了柜台",
                at_iso=now_str,
            )

        return {
            "service": "return_book",
            "book_id": bid,
            "status": book["status"],
            "return_receipt_kind": book["return_receipt_kind"],
            "shopkeeper_received": book["shopkeeper_received"],
            "return_box_id": book.get("return_box_id"),
            "custody_place_id": book["custody_place_id"],
        }

    if svc == "submit_display_card":
        if not open_now:
            raise V04NeighborhoodError(
                "BOOKSTORE_CLOSED", "Bookstore is only open 10:00-19:00", http_status=409
            )
        cid = _require_id(payload.get("card_id"), field_name="card_id")
        card = state["craft_bench"]["cards"].get(cid)
        if card is None:
            raise V04NeighborhoodError("CARD_NOT_FOUND", f"Unknown card {cid!r}", http_status=404)
        rev = int(card.get("inscribed_revision") or 0)
        if rev < 1 or not card.get("inscribed_text"):
            raise V04NeighborhoodError(
                "CARD_NOT_INSCRIBED", "Only an inscribed card version can be submitted for display", http_status=409
            )
        exact_text = str(card["inscribed_text"])
        card["shared_or_displayed"] = True
        card["displayed_at_bookstore"] = True
        card["displayed_revision"] = rev
        card["displayed_text"] = exact_text
        card["place_id"] = "bookstore"

        state["journey"]["carried_item_ids"] = [
            x for x in (state["journey"].get("carried_item_ids") or []) if x != cid
        ]

        display_cards = [
            d for d in (b_store.get("display_cards") or []) if d.get("card_id") != cid
        ]
        display_entry = {
            "card_id": cid,
            "title": card["title"],
            "displayed_revision": rev,
            "displayed_text": exact_text,
            "private_draft_exposed": False,
            "submitted_at": now_str,
        }
        display_cards.append(display_entry)
        b_store["display_cards"] = display_cards
        _remember_shopkeeper_interaction(
            life,
            kind="submit_display_card",
            ref_id=cid,
            note_cn=f"把《{card['title']}》的说明卡留在了柜台展示面",
            at_iso=now_str,
        )
        return {
            "service": "submit_display_card",
            "card_id": cid,
            "displayed_revision": rev,
            "displayed_text": exact_text,
            "private_draft_exposed": False,
        }

    if svc in ("share_shopkeeper_rumor", "note_rumor"):
        # Explicit rumor exchange is allowed whenever the subject is at the shop
        # counter (the shop owner may pass on hearsay outside posted hours too);
        # unlike card/borrow actions it is not gated on 10:00-19:00.
        route_id = _clean_text(payload.get("route_id"), field_name="route_id", max_len=48)
        if route_id not in ROUTES_CATALOG:
            raise V04NeighborhoodError(
                "INVALID_FIELDS", f"Unknown route_id {route_id!r}", http_status=400
            )
        claim_cn = (
            _optional_text(payload.get("claim_cn"), field_name="claim_cn", max_len=200)
            or DEFAULT_RUMOR_CLAIM_CN
        )
        rumors = [r for r in (life.get("heard_rumors") or []) if isinstance(r, dict)]
        existing = next(
            (
                r
                for r in rumors
                if r.get("route_id") == route_id
                and r.get("claim_cn") == claim_cn
                and not r.get("verified_firsthand")
            ),
            None,
        )
        if existing is not None:
            rumor = existing
            replay = True
        else:
            rumor = {
                "rumor_id": _stable_id("rumor", route_id, claim_cn, now_str),
                "source_name": SHOPKEEPER_NAME,
                "route_id": route_id,
                "claim_cn": claim_cn,
                "heard_at": now_str,
                "verified_firsthand": False,
                "refutation_note_cn": "",
            }
            rumors.append(rumor)
            life["heard_rumors"] = rumors[-MAX_SHOPKEEPER_MEMORIES:]
            replay = False
        # CRITICAL: hearsay NEVER writes journey.discovered_roadblocks or world_truth.
        return {
            "service": "share_shopkeeper_rumor",
            "rumor_id": rumor["rumor_id"],
            "route_id": route_id,
            "claim_cn": claim_cn,
            "source_name": SHOPKEEPER_NAME,
            "verified_firsthand": bool(rumor.get("verified_firsthand")),
            "known_blocked_to_subject": route_id
            in (state["journey"].get("discovered_roadblocks") or []),
            "replay": replay,
        }

    if svc == "suggest_card_spot":
        if not open_now:
            raise V04NeighborhoodError(
                "BOOKSTORE_CLOSED", "Bookstore is only open 10:00-19:00", http_status=409
            )
        cid = _require_id(payload.get("card_id"), field_name="card_id")
        card = state["craft_bench"]["cards"].get(cid)
        if card is None:
            raise V04NeighborhoodError("CARD_NOT_FOUND", f"Unknown card {cid!r}", http_status=404)
        if int(card.get("inscribed_revision") or 0) < 1:
            raise V04NeighborhoodError(
                "CARD_NOT_INSCRIBED",
                "Only an inscribed card version can be suggested for a display spot",
                http_status=409,
            )
        spot_note = _clean_text(payload.get("spot_note"), field_name="spot_note", max_len=120)
        suggestions = [
            s for s in (life.get("card_spot_suggestions") or []) if isinstance(s, dict)
        ]
        suggestion_id = _stable_id("sugg", cid, spot_note, now_str, len(suggestions))
        suggestion = {
            "suggestion_id": suggestion_id,
            "card_id": cid,
            "spot_note": spot_note,
            "suggested_at": now_str,
            "status": "pending_shopkeeper_review",
            "outcome_reason_cn": "",
            "resolved_at": None,
            # Filled only by a real counter inquiry (see ``ask_card_spot``).
            "subject_learned_status": None,
            "subject_learned_reason_cn": "",
            "subject_learned_at": None,
            "subject_learned_how": "",
        }
        suggestions.append(suggestion)
        life["card_spot_suggestions"] = suggestions[-MAX_SHOPKEEPER_MEMORIES:]
        _remember_shopkeeper_interaction(
            life,
            kind="suggest_card_spot",
            ref_id=suggestion_id,
            note_cn=f"指着{spot_note}，说这张卡也许能摆在那里",
            at_iso=now_str,
        )
        return {
            "service": "suggest_card_spot",
            "suggestion_id": suggestion_id,
            "card_id": cid,
            "spot_note": spot_note,
            "status": "pending_shopkeeper_review",
            "outcome_reason_cn": "",
        }

    if svc == "ask_card_spot":
        # Ch.26 §七 / Ch.42 §五: the display result is a world fact the subject only
        # learns first-hand.  Asking is a real counter act -- closed shop or a body
        # that is not standing at the counter gets no answer at all (never a
        # private/remote reply, never a promised outcome).
        if not open_now:
            raise V04NeighborhoodError(
                "BOOKSTORE_CLOSED", "Bookstore is only open 10:00-19:00", http_status=409
            )
        if not _subject_at_bookstore_counter(state):
            raise V04NeighborhoodError(
                "NOT_AT_COUNTER",
                "A card's display result can only be asked about at the bookstore counter",
                http_status=409,
            )
        suggestions = [
            s for s in (life.get("card_spot_suggestions") or []) if isinstance(s, dict)
        ]
        raw_sid = payload.get("suggestion_id")
        raw_cid = payload.get("card_id")
        if raw_sid is not None:
            sid = _require_id(raw_sid, field_name="suggestion_id")
            target = next((s for s in suggestions if s.get("suggestion_id") == sid), None)
        elif raw_cid is not None:
            cid_lookup = _require_id(raw_cid, field_name="card_id")
            target = next(
                (s for s in reversed(suggestions) if s.get("card_id") == cid_lookup), None
            )
        else:
            target = suggestions[-1] if suggestions else None
        if target is None:
            raise V04NeighborhoodError(
                "SUGGESTION_NOT_FOUND",
                "No card spot suggestion of hers on record to ask about",
                http_status=404,
            )
        status = str(target.get("status") or "").strip().lower()
        decided = status in ("adopted", "relocated")
        reason_cn = str(target.get("outcome_reason_cn") or "") if decided else ""
        # What *she* learns right now, not what the world will decide later: the
        # snapshot is what she may carry away and retell.  A later world change
        # stays unknown to her until she asks again at the counter.
        target["subject_learned_status"] = status
        target["subject_learned_reason_cn"] = reason_cn
        target["subject_learned_at"] = now_str
        target["subject_learned_how"] = "asked_at_counter"
        card_row = (state.get("craft_bench") or {}).get("cards", {}).get(
            str(target.get("card_id") or "")
        )
        card_lbl = (
            str(card_row.get("title") or "").strip()
            if isinstance(card_row, Mapping)
            else ""
        ) or str(target.get("card_id") or "")
        _remember_shopkeeper_interaction(
            life,
            kind="ask_card_spot",
            ref_id=str(target.get("suggestion_id") or ""),
            note_cn=f"回来问那张《{card_lbl}》的卡片最后摆哪儿了",
            at_iso=now_str,
        )
        return {
            "service": "ask_card_spot",
            "suggestion_id": target.get("suggestion_id"),
            "card_id": target.get("card_id"),
            "spot_note": target.get("spot_note"),
            "suggested_at": target.get("suggested_at"),
            # Honest record: pending stays pending -- no invented decision, no promise.
            "status": status,
            "decided": decided,
            "outcome_reason_cn": reason_cn,
            "resolved_at": target.get("resolved_at") if decided else None,
            "shopkeeper_current_task_cn": str(life.get("current_task_cn") or ""),
            "asked_in_person": True,
            "learned_at": now_str,
            "reply_source": "shopkeeper_life.card_spot_suggestions",
        }

    if svc == "decide_card_spot":
        suggestions = [
            s
            for s in (life.get("card_spot_suggestions") or [])
            if isinstance(s, dict)
        ]
        raw_sid = payload.get("suggestion_id")
        if raw_sid is not None:
            sid = _require_id(raw_sid, field_name="suggestion_id")
            target = next(
                (s for s in suggestions if s.get("suggestion_id") == sid), None
            )
            if target is None:
                raise V04NeighborhoodError(
                    "SUGGESTION_NOT_FOUND", f"Unknown suggestion {sid!r}", http_status=404
                )
        else:
            pending = [
                s
                for s in suggestions
                if s.get("status") == "pending_shopkeeper_review"
            ]
            if not pending:
                raise V04NeighborhoodError(
                    "SUGGESTION_NOT_FOUND", "No pending card spot suggestion to decide", http_status=404
                )
            target = pending[-1]

        if target.get("status") != "pending_shopkeeper_review":
            # Idempotent replay: an already resolved suggestion keeps its outcome.
            return {
                "service": "decide_card_spot",
                "suggestion_id": target.get("suggestion_id"),
                "card_id": target.get("card_id"),
                "status": target.get("status"),
                "outcome_reason_cn": target.get("outcome_reason_cn"),
                "resolved_at": target.get("resolved_at"),
                "replay": True,
            }

        outcome = _clean_text(payload.get("outcome"), field_name="outcome", max_len=24)
        if outcome not in ("adopted", "relocated"):
            raise V04NeighborhoodError(
                "INVALID_FIELDS", "outcome must be 'adopted' or 'relocated'", http_status=400
            )
        reason_cn = _optional_text(payload.get("reason_cn"), field_name="reason_cn", max_len=200)
        _resolve_card_spot_suggestion(
            target, now_dt, life=life, outcome=outcome, reason_cn=reason_cn
        )
        return {
            "service": "decide_card_spot",
            "suggestion_id": target["suggestion_id"],
            "card_id": target["card_id"],
            "status": target["status"],
            "outcome_reason_cn": target["outcome_reason_cn"],
            "resolved_at": target["resolved_at"],
            "replay": False,
        }

    # ------------------------------------------------------------------
    # Resident-requested work: answer, deliver one immutable version, decide
    # ------------------------------------------------------------------
    if svc == "respond_to_resident_request":
        # Only an explicit acceptance forms a commitment.  An idea or a refusal
        # is a real answer too, but it leaves the commitment owner untouched.
        if not open_now:
            raise V04NeighborhoodError(
                "BOOKSTORE_CLOSED", "Bookstore is only open 10:00-19:00", http_status=409
            )
        if not _subject_at_bookstore_counter(state):
            raise V04NeighborhoodError(
                "NOT_AT_COUNTER",
                "A resident's request can only be answered in person at the bookstore counter",
                http_status=409,
            )
        rid = _require_id(payload.get("request_id"), field_name="request_id")
        response = _clean_text(payload.get("response"), field_name="response", max_len=16)
        if response not in RESIDENT_REQUEST_RESPONSES:
            raise V04NeighborhoodError(
                "INVALID_FIELDS",
                "response must be 'accept', 'idea_only' or 'decline'",
                http_status=400,
            )
        note_cn = _optional_text(
            payload.get("response_note"), field_name="response_note", max_len=200
        ) or ""
        request = _find_resident_request(request_rows, rid)
        status_now = str(request.get("status") or "open").strip().lower()
        status_by_response = {
            "accept": "accepted",
            "idea_only": "idea_offered",
            "decline": "declined",
        }
        if (
            (status_now == "accepted" and response == "accept")
            or (status_now == "declined" and response == "decline")
            or (status_now == "idea_offered" and response == "idea_only")
        ):
            return {
                "service": "respond_to_resident_request",
                "request_id": rid,
                "status": status_now,
                "response_kind": response,
                "response_note_cn": str(request.get("response_note_cn") or ""),
                "responded_at": request.get("responded_at"),
                "commitment_id": request.get("commitment_id"),
                "commitment_created": False,
                "replay": True,
            }
        if status_now not in RESIDENT_REQUEST_OPEN_STATUSES:
            raise V04NeighborhoodError(
                "ALREADY_RESPONDED",
                "This resident request already has a different answer",
                http_status=409,
            )
        commitment_id = request.get("commitment_id")
        commitment_created = False
        if response == "accept":
            commitment_id, already = _create_request_commitment(
                root, request, now_dt=now_dt, accept_note_cn=note_cn
            )
            commitment_created = not already
            request["commitment_id"] = commitment_id
        request["status"] = status_by_response[response]
        request["response_kind"] = response
        request["responded_at"] = now_str
        request["response_note_cn"] = note_cn
        request["updated_at"] = now_str
        request_title = str(request.get("title_cn") or rid)
        note_by_response = {
            "accept": f"在柜台答应了替店主做《{request_title}》",
            "idea_only": f"跟店主说《{request_title}》先只是个想法，还没答应做",
            "decline": f"在柜台婉拒了《{request_title}》这个请求",
        }
        _remember_shopkeeper_interaction(
            life,
            kind=f"resident_request_{response}",
            ref_id=rid,
            note_cn=note_by_response[response],
            at_iso=now_str,
        )
        return {
            "service": "respond_to_resident_request",
            "request_id": rid,
            "status": request["status"],
            "response_kind": response,
            "response_note_cn": note_cn,
            "responded_at": now_str,
            "commitment_id": commitment_id,
            "commitment_created": commitment_created,
            "replay": False,
        }

    if svc == "deliver_requested_work":
        # A delivery carries only the exact immutable version reference.  Any
        # attempt to hand over a body through this door is refused by name.
        if not open_now:
            raise V04NeighborhoodError(
                "BOOKSTORE_CLOSED", "Bookstore is only open 10:00-19:00", http_status=409
            )
        if not _subject_at_bookstore_counter(state):
            raise V04NeighborhoodError(
                "NOT_AT_COUNTER",
                "A finished work can only be handed over in person at the bookstore counter",
                http_status=409,
            )
        _reject_private_text_in_request_payload(payload)
        rid = _require_id(payload.get("request_id"), field_name="request_id")
        artifact_id = _require_id(payload.get("artifact_id"), field_name="artifact_id")
        version_id = _require_id(payload.get("version_id"), field_name="version_id")
        version_number: Optional[int] = None
        if payload.get("version_number") is not None:
            version_number = _positive_int(
                payload.get("version_number"), field_name="version_number", maximum=1_000_000
            )
        title_cn = _optional_text(
            payload.get("title_cn"), field_name="title_cn", max_len=120
        ) or ""
        request = _find_resident_request(request_rows, rid)
        title_cn = title_cn or str(request.get("title_cn") or rid)
        deliveries = request.get("deliveries")
        if not isinstance(deliveries, list):
            deliveries = []
            request["deliveries"] = deliveries
        delivery_id = _stable_id("requested_delivery", rid, artifact_id, version_id)
        existing = next(
            (
                item
                for item in deliveries
                if isinstance(item, Mapping) and item.get("delivery_id") == delivery_id
            ),
            None,
        )
        if existing is not None:
            return {
                "service": "deliver_requested_work",
                "request_id": rid,
                "delivery_id": delivery_id,
                "artifact_id": existing.get("artifact_id"),
                "version_id": existing.get("version_id"),
                "version_number": existing.get("version_number"),
                "title_cn": existing.get("title_cn"),
                "status": existing.get("status"),
                "commitment_id": request.get("commitment_id"),
                "private_text_copied": False,
                "replay": True,
            }
        if str(request.get("status") or "").strip().lower() != "accepted":
            raise V04NeighborhoodError(
                "REQUEST_NOT_ACCEPTED",
                "Only an explicitly accepted request can receive a delivered version",
                http_status=409,
            )
        if len(deliveries) >= MAX_REQUEST_DELIVERIES:
            raise V04NeighborhoodError(
                "DELIVERY_LIMIT_REACHED",
                "This request already holds the maximum number of delivered versions",
                http_status=409,
            )
        delivery = {
            "delivery_id": delivery_id,
            "artifact_id": artifact_id,
            "version_id": version_id,
            "version_number": version_number,
            "title_cn": title_cn,
            "delivered_at": now_str,
            "status": "pending_resident_review",
            "decision": None,
            "decided_at": None,
            # This row never holds a body; the display/caller reads the owner.
            "private_text_copied": False,
        }
        deliveries.append(delivery)
        request["status"] = "delivered"
        request["updated_at"] = now_str
        _remember_shopkeeper_interaction(
            life,
            kind="deliver_requested_work",
            ref_id=delivery_id,
            note_cn=f"把《{title_cn}》的一份版本交到店主手上，等店主看过再说",
            at_iso=now_str,
        )
        return {
            "service": "deliver_requested_work",
            "request_id": rid,
            "delivery_id": delivery_id,
            "artifact_id": artifact_id,
            "version_id": version_id,
            "version_number": version_number,
            "title_cn": title_cn,
            "status": "pending_resident_review",
            "commitment_id": request.get("commitment_id"),
            "private_text_copied": False,
            "replay": False,
        }

    if svc == "decide_requested_delivery":
        # The resident -- never the maker -- decides whether this exact version
        # goes on the shop display.  Adopt publishes only the version reference.
        if str(actor_side or "subject").strip().lower() == "subject":
            raise V04NeighborhoodError(
                "FORBIDDEN_ACTOR_SIDE",
                "Only the resident decides on a delivered version",
                http_status=403,
            )
        rid = _require_id(payload.get("request_id"), field_name="request_id")
        decision = _clean_text(payload.get("decision"), field_name="decision", max_len=16)
        if decision not in RESIDENT_REQUEST_DELIVERY_DECISIONS:
            raise V04NeighborhoodError(
                "INVALID_FIELDS",
                "decision must be 'adopt', 'hold' or 'reject'",
                http_status=400,
            )
        request = _find_resident_request(request_rows, rid)
        deliveries = [
            item for item in (request.get("deliveries") or []) if isinstance(item, dict)
        ]
        raw_did = payload.get("delivery_id")
        if raw_did is not None:
            did = _require_id(raw_did, field_name="delivery_id")
            target = next((item for item in deliveries if item.get("delivery_id") == did), None)
            if target is None:
                raise V04NeighborhoodError(
                    "DELIVERY_NOT_FOUND", f"Unknown delivery {did!r}", http_status=404
                )
        else:
            pending = [
                item
                for item in deliveries
                if item.get("status") == "pending_resident_review"
            ]
            if pending:
                target = pending[-1]
            elif deliveries:
                # Replay/continuation: the latest version is the one the resident
                # already held or decided on; the checks below keep it honest.
                target = deliveries[-1]
            else:
                raise V04NeighborhoodError(
                    "DELIVERY_NOT_FOUND",
                    "No delivered version is waiting for the resident's decision",
                    http_status=404,
                )
        expected_status = {"adopt": "adopted", "hold": "held", "reject": "rejected"}[decision]
        status_now = str(request.get("status") or "").strip().lower()
        already_same = target.get("decision") == decision and status_now == expected_status
        if not already_same:
            if target.get("decision") in ("adopt", "reject"):
                raise V04NeighborhoodError(
                    "DELIVERY_ALREADY_DECIDED",
                    "This delivered version already has a final resident decision",
                    http_status=409,
                )
            if status_now not in ("delivered", "held"):
                raise V04NeighborhoodError(
                    "REQUEST_NOT_DELIVERED",
                    "The resident can only decide after a version has been delivered",
                    http_status=409,
                )
        commitment_id = str(request.get("commitment_id") or "").strip()
        if not already_same and decision != "hold" and commitment_id:
            try:
                from components.world.scripts import world_commitments_engine as _wce
            except ImportError:  # pragma: no cover - flat script import fallback
                import world_commitments_engine as _wce  # type: ignore[no-redef]
            try:
                _wce.update_requested_work_commitment(
                    root,
                    commitment_id=commitment_id,
                    outcome=("adopted" if decision == "adopt" else "rejected"),
                    operation_key=_stable_id(
                        "requested_work_decision", rid, target.get("delivery_id"), decision
                    )[:120],
                    now_iso=now_str,
                )
            except Exception as exc:  # noqa: BLE001 - the owner refusal is named, not faked
                raise V04NeighborhoodError(
                    "COMMITMENT_OWNER_FAILED",
                    f"commitment owner refused the decision: {type(exc).__name__}: {exc}"[:240],
                    http_status=503,
                ) from exc
        _apply_requested_delivery_decision(
            b_store, request, target, outcome=decision, now_str=now_str
        )
        adopted_ref = None
        if decision == "adopt":
            adopted_ref = {
                "delivery_id": target.get("delivery_id"),
                "artifact_id": target.get("artifact_id"),
                "version_id": target.get("version_id"),
                "version_number": target.get("version_number"),
                "title_cn": target.get("title_cn"),
            }
        return {
            "service": "decide_requested_delivery",
            "request_id": rid,
            "delivery_id": target.get("delivery_id"),
            "decision": decision,
            "status": request.get("status"),
            "commitment_id": commitment_id or None,
            "adopted_version_ref": adopted_ref,
            "display_ref_published": decision == "adopt",
            "private_text_copied": False,
            "replay": already_same,
        }

    if svc in ("take_counter_offcut", "ask_for_counter_offcut"):
        # A free offcut is an in-person public-counter hand-over, never a
        # purchase, a loan with a due date, or a remote delivery.  Closed shop
        # or a body that is not at the counter gets a named refusal and no
        # invented conversation; the ledger is untouched.
        if not open_now:
            raise V04NeighborhoodError(
                "BOOKSTORE_CLOSED", "Bookstore is only open 10:00-19:00", http_status=409
            )
        if not _subject_at_bookstore_counter(state):
            raise V04NeighborhoodError(
                "NOT_AT_COUNTER",
                "A counter offcut can only change hands in person at the open counter",
                http_status=409,
            )
        rows = _ensure_counter_giveaways(b_store)
        requested_mid: Optional[str] = None
        if payload.get("material_id") is not None:
            requested_mid = _require_id(payload.get("material_id"), field_name="material_id")

        def _usable(material_id: str) -> bool:
            row = rows.get(material_id)
            if not isinstance(row, dict):
                return False
            return (
                int(row.get("remaining_units") or 0) > 0
                and not _same_local_day(row.get("last_given_at"), now_dt)
            )

        chosen_mid: Optional[str] = None
        if requested_mid is not None and _usable(requested_mid):
            chosen_mid = requested_mid
        if chosen_mid is None:
            for material_id in sorted(rows):
                if _usable(material_id):
                    chosen_mid = material_id
                    break
        if chosen_mid is None:
            if requested_mid is not None and requested_mid in rows:
                if int((rows[requested_mid] or {}).get("remaining_units") or 0) <= 0:
                    raise V04NeighborhoodError(
                        "OFFCUT_NONE_LEFT",
                        "The counter has no offcut of that material left to give",
                        http_status=409,
                    )
            if any(
                int((row or {}).get("remaining_units") or 0) > 0
                for row in rows.values()
                if isinstance(row, Mapping)
            ):
                raise V04NeighborhoodError(
                    "OFFCUT_ALREADY_TAKEN_TODAY",
                    "One free offcut per material per day; the old option is spent for today",
                    http_status=409,
                )
            raise V04NeighborhoodError(
                "OFFCUT_NOT_AVAILABLE",
                "The counter currently has nothing it is giving away",
                http_status=409,
            )

        row = rows[chosen_mid]
        label_cn = str(row.get("label_cn") or chosen_mid)
        instance_id = _stable_id("bookstore_offcut", chosen_mid, now_dt.date().isoformat())
        row["remaining_units"] = max(0, int(row.get("remaining_units") or 0) - 1)
        row["given_units"] = int(row.get("given_units") or 0) + 1
        row["last_given_at"] = now_str
        row["last_given_to"] = "subject"
        row["last_instance_id"] = instance_id
        log = [entry for entry in (row.get("given_log") or []) if isinstance(entry, Mapping)]
        log.append({
            "instance_id": instance_id,
            "at": now_str,
            "carrier_item_id": str(payload.get("carrier_item_id") or "").strip() or None,
        })
        row["given_log"] = [dict(entry) for entry in log[-MAX_COUNTER_GIVEAWAY_LOG:]]

        carried = list(state["journey"].get("carried_item_ids") or [])
        for extra in (instance_id, payload.get("carrier_item_id")):
            token = str(extra or "").strip()
            if token and token not in carried:
                carried.append(token)
        state["journey"]["carried_item_ids"] = carried
        _remember_shopkeeper_interaction(
            life,
            kind="give_counter_offcut",
            ref_id=instance_id,
            note_cn=f"从柜台边的裁余纸里拿了一张{label_cn}",
            at_iso=now_str,
        )
        return {
            "service": svc,
            "material_id": chosen_mid,
            "label_cn": label_cn,
            "item_kind": str(row.get("item_kind") or "paper"),
            "paper_like": bool(row.get("paper_like")),
            "material_units": 1,
            "instance_id": instance_id,
            "handed_to": "subject",
            "handed_by": SHOPKEEPER_NAME,
            "handover_place_id": "bookstore",
            "handover_kind": "in_person_at_public_counter",
            "remaining_units": int(row.get("remaining_units") or 0),
            "given_units": int(row.get("given_units") or 0),
            "taken_today": True,
            "payment_required": False,
            "price_jpy": 0,
            "is_loan": False,
            "due_at": None,
            "relationship_changed": False,
            "debt_created": False,
            "affection_score_coupled": False,
        }

    if svc == "shop_ambient_shift":
        # Gentle non-crisis shelf/seat update; no business-hours gate.
        change_note = _clean_text(
            payload.get("change_note"), field_name="change_note", max_len=200
        )
        _append_shopkeeper_ambient(life, change_note)
        return {
            "service": "shop_ambient_shift",
            "change_note": change_note,
            "crisis": False,
            "ambient_changes": list(life.get("ambient_changes") or []),
        }

    raise V04NeighborhoodError(
        "INVALID_FIELDS", f"Unsupported bookstore service {svc!r}", http_status=400
    )


def _handle_shared_shelf_loan(
    state: dict[str, Any],
    payload: Mapping[str, Any],
    *,
    actor_side: str,
    now_dt: datetime,
    root: Path | str | None = None,
) -> dict[str, Any]:
    iid = _require_id(payload.get("item_id"), field_name="item_id")
    shelf = state["public_life"]["shared_shelf"]["items"]
    item = shelf.get(iid)
    if item is None:
        raise V04NeighborhoodError(
            "SHARED_ITEM_NOT_FOUND", f"Unknown shared shelf item {iid!r}", http_status=404
        )
    op = _clean_text(payload.get("operation"), field_name="operation", max_len=32)
    now_str = format_iso(now_dt)

    if op == "borrow":
        if item["status"] != "on_shelf":
            raise V04NeighborhoodError(
                "ITEM_ALREADY_BORROWED", f"Item {iid!r} is already borrowed", http_status=409
            )
        loan_h = _positive_int(payload.get("loan_hours", 48), field_name="loan_hours", maximum=336)
        item["status"] = "borrowed"
        item["holder"] = actor_side
        item["borrowed_by"] = actor_side
        item["borrowed_at"] = now_str
        item["due_at"] = format_iso(now_dt + timedelta(hours=loan_h))
        item["returned_at"] = None
        # Each borrowing has its own identity; an old response cannot extend a
        # later borrowing of the same shelf item, even at the same clock instant.
        item["loan_id"] = f"sloan:{int(state.get('revision') or 0) + 1}:{canonical_digest(iid)[:16]}"
        item.pop("extension_request", None)
        if actor_side == "subject":
            carried = list(state["journey"].get("carried_item_ids") or [])
            for extra in (iid, payload.get("carrier_item_id")):
                token = str(extra or "").strip()
                if token and token not in carried:
                    carried.append(token)
            state["journey"]["carried_item_ids"] = carried
        return {
            "operation": "borrow",
            "item_id": iid,
            "holder": actor_side,
            "loan_id": item["loan_id"],
            "due_at": item["due_at"],
            "affection_score_coupled": False,
        }

    if op == "return":
        if item["status"] != "borrowed":
            raise V04NeighborhoodError(
                "ITEM_NOT_BORROWED", f"Item {iid!r} is not currently borrowed", http_status=409
            )
        raw_box_id = (
            _require_id(payload["return_box_id"], field_name="return_box_id")
            if payload.get("return_box_id") is not None
            else None
        )
        via_box = bool(payload.get("via_return_box", False))
        target_box: Optional[dict[str, Any]] = None
        if root is not None and (raw_box_id is not None or via_box):
            journey_doc = state.get("journey") if isinstance(state.get("journey"), Mapping) else {}
            j_state = str(journey_doc.get("state") or "").strip().lower()
            in_transit = j_state in ("in_transit", "paused_at_node") and not str(journey_doc.get("current_place_id") or "").strip()
            j_place = str(journey_doc.get("current_place_id") or "home").strip()
            target_box = _resolve_target_return_box(
                Path(root),
                source_ring="shared_shelf",
                return_box_id=raw_box_id,
                ret_loc=j_place,
                presence={"in_transit": in_transit, "place_id": j_place},
            )
            if target_box is not None:
                if not _box_accepts_loan(target_box, source_ring="shared_shelf"):
                    raise V04NeighborhoodError(
                        "WRONG_RETURN_RECIPIENT",
                        f"Return box {target_box['box_id']!r} is not designated for this item's recipient",
                        http_status=409,
                    )
                if raw_box_id is not None and (
                    in_transit or j_place not in (target_box.get("reachable_places") or ())
                ):
                    raise V04NeighborhoodError(
                        "UNREACHABLE_RETURN_BOX",
                        f"Subject at {j_place!r} cannot reach return box {target_box['box_id']!r}",
                        http_status=409,
                    )
                occ_count, _occ_rows = _box_occupied_count_zero_write(state, Path(root), target_box["box_id"])
                if occ_count >= int(target_box["capacity_slots"]):
                    raise V04NeighborhoodError(
                        "CAPACITY_FULL",
                        f"Return box {target_box['box_id']!r} is full ({occ_count}/{target_box['capacity_slots']})",
                        http_status=409,
                    )
        drop_carry = {iid, f"nb_shared_shelf_{iid}"}
        state["journey"]["carried_item_ids"] = [
            x for x in (state["journey"].get("carried_item_ids") or []) if x not in drop_carry
        ]
        if target_box is not None and (raw_box_id is not None or via_box):
            item["status"] = "return_box_pending"
            item["holder"] = target_box["box_id"]
            item["return_box_id"] = target_box["box_id"]
            item["due_at"] = None
            item["returned_at"] = now_str
            item["place_id"] = target_box["v04_place_id"]
            item["return_receipt_kind"] = "return_box_pending"
            item["shopkeeper_received"] = False
            item["received_at"] = None
            item["received_from_return_box_id"] = None
            return {
                "operation": "return",
                "item_id": iid,
                "status": "return_box_pending",
                "return_receipt_kind": "return_box_pending",
                "shopkeeper_received": False,
                "return_box_id": target_box["box_id"],
                "affection_score_coupled": False,
            }
        item["status"] = "on_shelf"
        item["holder"] = "shared_shelf"
        item["borrowed_by"] = None
        item["due_at"] = None
        item["returned_at"] = now_str
        item["place_id"] = "street_corner"
        item["return_box_id"] = None
        item["return_receipt_kind"] = "resident_received"
        return {
            "operation": "return",
            "item_id": iid,
            "status": "on_shelf",
            "affection_score_coupled": False,
        }

    if op in ("request_extension", "respond_extension"):
        required_actor = "subject" if op == "request_extension" else "partner"
        if actor_side != required_actor:
            raise V04NeighborhoodError(
                "FORBIDDEN_ACTOR_SIDE", "Only the borrower may ask and the lender side may answer", http_status=403
            )
        if item["status"] != "borrowed" or not item.get("due_at"):
            raise V04NeighborhoodError(
                "ITEM_NOT_BORROWED", f"Item {iid!r} is not currently borrowed", http_status=409
            )
        if item.get("borrowed_by") != "subject" or item.get("holder") != "subject":
            raise V04NeighborhoodError("FORBIDDEN_ACTOR_SIDE", "This is not the subject's loan", http_status=403)
        request = item.get("extension_request")
        if op == "request_extension":
            if payload.get("loan_id") is not None and payload["loan_id"] != item.get("loan_id"):
                raise V04NeighborhoodError("EXTENSION_REQUEST_STALE", "This opportunity belongs to an older loan", http_status=409)
            if isinstance(request, Mapping) and request.get("state") == "pending":
                raise V04NeighborhoodError(
                    "EXTENSION_REQUEST_PENDING", "This loan already has a pending request", http_status=409
                )
            extra_h = _positive_int(payload.get("extra_hours", 24), field_name="extra_hours", maximum=168)
            reason = _optional_text(
                payload.get("reason") if payload.get("reason") is not None else payload.get("note"),
                field_name="reason", max_len=200,
            ) or "还想再用一阵，申请晚些归还"
            request = {
                "request_id": f"sext:{int(state.get('revision') or 0) + 1}:{canonical_digest(iid)[:16]}",
                "loan_id": item.get("loan_id"),
                "borrowed_at": item.get("borrowed_at"),
                "base_due_at": item["due_at"],
                "requested_at": now_str,
                "requested_by": actor_side,
                "extra_hours": extra_h,
                "reason": reason,
                "state": "pending",
                "responded_at": None,
                "responded_by": None,
            }
            item["extension_request"] = request
        else:
            request_id = _require_id(payload.get("request_id"), field_name="request_id")
            response = _clean_text(payload.get("response"), field_name="response", max_len=16)
            if response not in ("accept", "decline"):
                raise V04NeighborhoodError("INVALID_FIELDS", "response must be accept or decline", http_status=400)
            if not isinstance(request, dict) or request.get("request_id") != request_id:
                raise V04NeighborhoodError("EXTENSION_REQUEST_STALE", "No matching request on this loan", http_status=409)
            if request.get("state") != "pending":
                raise V04NeighborhoodError("EXTENSION_REQUEST_RESOLVED", "This request already has an answer", http_status=409)
            if (request.get("loan_id") != item.get("loan_id")
                    or request.get("borrowed_at") != item.get("borrowed_at")
                    or request.get("base_due_at") != item.get("due_at")):
                raise V04NeighborhoodError("EXTENSION_REQUEST_STALE", "The loan has changed since the request", http_status=409)
            if response == "accept":
                base_due = parse_iso_moment(item["due_at"], field_name="due_at")
                item["due_at"] = format_iso(max(base_due, now_dt) + timedelta(hours=request["extra_hours"]))
                item["extension_count"] = int(item.get("extension_count") or 0) + 1
            request["state"] = "accepted" if response == "accept" else "declined"
            request["responded_at"] = now_str
            request["responded_by"] = actor_side
            request["response"] = response
            request["new_due_at"] = item["due_at"]
            hist = list(item.get("extension_history") or [])
            hist.append({
                **copy.deepcopy(request),
                "extended_at": now_str if response == "accept" else None,
                "affection_penalty": 0,
            })
            item["extension_history"] = hist
        return {
            "operation": op,
            "item_id": iid,
            "request_id": request["request_id"],
            "extension_status": request["state"],
            "extension_request": copy.deepcopy(request),
            "extension_count": int(item.get("extension_count") or 0),
            "due_at": item["due_at"],
            "new_due_at": item["due_at"] if request["state"] == "accepted" else None,
            "affection_penalty": 0,
            "affection_score_coupled": False,
        }

    raise V04NeighborhoodError(
        "INVALID_FIELDS",
        "operation must be one of ('borrow', 'return', 'request_extension', 'respond_extension')",
        http_status=400,
    )


def _handle_post_public_notice(
    state: dict[str, Any],
    payload: Mapping[str, Any],
    *,
    actor_side: str,
    now_dt: datetime,
) -> dict[str, Any]:
    pl = state["public_life"]
    notices = pl["public_notices"]
    if len(notices) >= MAX_NOTICES:
        notices.pop(0)

    title = _sanitize_public_text(_clean_text(payload.get("title"), field_name="title", max_len=100))
    body = _sanitize_public_text(
        _clean_text(payload.get("body"), field_name="body", max_len=600, allow_newlines=True)
    )
    default_author = "街区维护栏" if actor_side == "partner" else "街坊便签"
    author_name = _sanitize_public_text(
        _optional_text(payload.get("author_name"), field_name="author_name", max_len=60) or default_author
    )
    now_str = format_iso(now_dt)

    if payload.get("notice_id") is not None:
        nid = _require_id(payload["notice_id"], field_name="notice_id")
        if any(n["notice_id"] == nid for n in notices):
            raise V04NeighborhoodError("NOTICE_ID_EXISTS", f"Notice {nid!r} already exists", http_status=409)
    else:
        pl["notice_seq"] = int(pl.get("notice_seq") or 0) + 1
        nid = f"notice_{pl['notice_seq']:03d}"

    if payload.get("expires_at") is not None:
        exp_dt = parse_iso_moment(payload["expires_at"], field_name="expires_at")
    else:
        vh_raw = payload.get("valid_hours", 48)
        if isinstance(vh_raw, bool) or not isinstance(vh_raw, (int, float)) or vh_raw <= 0 or vh_raw > 720:
            raise V04NeighborhoodError(
                "INVALID_FIELDS", "valid_hours must be within (0, 720]", http_status=400
            )
        exp_dt = now_dt + timedelta(seconds=round(float(vh_raw) * 3600.0))

    rel_route: Optional[str] = None
    rb_claim: Optional[str] = None
    if payload.get("related_route_id") is not None:
        rel_route = _clean_text(payload["related_route_id"], field_name="related_route_id", max_len=48)
        if rel_route not in ROUTES_CATALOG:
            raise V04NeighborhoodError(
                "INVALID_FIELDS", f"Unknown related_route_id {rel_route!r}", http_status=400
            )
        raw_claim = payload.get("roadblock_claim", "blocked")
        rb_claim = _clean_text(raw_claim, field_name="roadblock_claim", max_len=24)
        if rb_claim not in ("blocked", "clear"):
            raise V04NeighborhoodError(
                "INVALID_FIELDS", "roadblock_claim must be 'blocked' or 'clear'", http_status=400
            )
    elif payload.get("roadblock_claim") is not None:
        raise V04NeighborhoodError(
            "INVALID_FIELDS", "roadblock_claim requires related_route_id", http_status=400
        )

    is_expired = now_dt >= exp_dt
    notice_doc = {
        "notice_id": nid,
        "title": title,
        "body": body,
        "author_name": author_name,
        "posted_at": now_str,
        "expires_at": format_iso(exp_dt),
        "expired": is_expired,
        "read_by_subject": False,
        "read_at": None,
        "related_route_id": rel_route,
        "roadblock_claim": rb_claim,
    }
    notices.append(notice_doc)
    return {
        "notice_id": nid,
        "title": title,
        "passing_summary": "有一张新纸",
        "read_by_subject": False,
        "expired": is_expired,
    }


def _apply_notice_route_claim(
    journey: dict[str, Any], notice: Mapping[str, Any]
) -> Optional[str]:
    """Fold one *read, still-valid* public notice into the subject's route knowledge.

    Ch.39 §三–§四 / Ch.26 §四: a posted paper is someone else's statement, not
    the subject's observation.  A "blocked" warning may be accepted as a known
    closure (she can then choose the detour), but a "clear"/"restored" claim must
    never erase a closure she already knows -- an announcement changing does not
    mean the road changed, and she cannot verify it from home.  Only physically
    reaching an open entrance (``_settle_journey_in_place``) corrects the belief.

    Returns the ``related_route_id`` only when a claim was actually taken up;
    an expired paper, an unlabelled one, or a "clear" claim returns ``None`` so
    nothing is silently turned into current passability.
    """
    if notice.get("expired"):
        return None
    rel_route = notice.get("related_route_id")
    if not rel_route:
        return None
    if notice.get("roadblock_claim") == "blocked":
        _add_discovered_roadblock(journey, rel_route)
        return str(rel_route)
    return None


def _notice_board_place_ids(state: Mapping[str, Any]) -> set[str]:
    """Places that really declare a public notice board in this world's own data.

    The board is a physical thing on a place, so the capability is read off
    ``places[*]["supports"]`` instead of any hardcoded place id or notice title.
    An empty set means this world has no board anywhere: nobody can read a paper.
    """
    places = state.get("places") if isinstance(state.get("places"), Mapping) else {}
    out: set[str] = set()
    for pid, place in places.items():
        if not isinstance(place, Mapping):
            continue
        supports = place.get("supports")
        if isinstance(supports, (list, tuple, set, frozenset)) and "public_notice_board" in supports:
            out.add(str(pid))
    return out


def _handle_read_public_notice(
    state: dict[str, Any], payload: Mapping[str, Any], *, now_dt: datetime
) -> dict[str, Any]:
    notices = state["public_life"]["public_notices"]
    now_str = format_iso(now_dt)
    journey = state["journey"]

    # Ch.42 §三 / Ch.39 §三: a notice is a paper nailed to a board, not a broadcast.
    # Reading it takes standing at a place whose own data declares a public notice
    # board.  From home, from anywhere else, or still on the road (where
    # ``current_place_id`` is None) there is no paper in front of her: refuse
    # without revealing a body, without marking anything read, and without
    # touching what she already knows about the roads.
    board_places = _notice_board_place_ids(state)
    journey_state = str(journey.get("state") or "").strip().lower()
    place_now = str(journey.get("current_place_id") or "").strip()
    at_notice_board = (
        bool(board_places)
        and place_now in board_places
        and journey_state not in ("in_transit", "paused_at_node")
    )
    if not at_notice_board:
        raise V04NeighborhoodError(
            "NOT_AT_NOTICE_BOARD",
            "人还没走到有公共告示栏的地方，读不到墙上的那张纸",
            http_status=409,
        )

    target_notices: list[dict[str, Any]] = []
    if payload.get("notice_id") is not None:
        nid = _require_id(payload["notice_id"], field_name="notice_id")
        found = next((n for n in notices if n["notice_id"] == nid), None)
        if found is None:
            raise V04NeighborhoodError("NOTICE_NOT_FOUND", f"Notice {nid!r} not found", http_status=404)
        target_notices.append(found)
    else:
        target_notices = list(notices)

    read_items: list[dict[str, Any]] = []
    synced_routes: list[str] = []
    for notice in target_notices:
        exp_dt = parse_iso_moment(notice["expires_at"], field_name="expires_at")
        if now_dt >= exp_dt:
            notice["expired"] = True
        notice["read_by_subject"] = True
        notice["read_at"] = notice.get("read_at") or now_str

        rel_route = notice.get("related_route_id")
        claim = notice.get("roadblock_claim")
        # Expired, unlabelled or "clear" papers never rewrite route knowledge;
        # only an accepted "blocked" warning can join it here.
        synced = _apply_notice_route_claim(journey, notice)
        if synced is not None:
            synced_routes.append(synced)

        read_items.append({
            "notice_id": notice["notice_id"],
            "title": notice["title"],
            "body": notice["body"],
            "expired": notice["expired"],
            "related_route_id": rel_route,
            "roadblock_claim": claim,
        })

    return {
        "read_notices": read_items,
        "synced_roadblock_routes": synced_routes,
        "discovered_roadblocks": list(journey.get("discovered_roadblocks") or []),
    }


def _handle_record_poi_physical_state(
    state: dict[str, Any], payload: Mapping[str, Any], *, now_dt: datetime
) -> dict[str, Any]:
    """v3.0 Ch.02: receive ONE one-time physical state left by a slow-variable manifestation.

    Owner submission mode: this handler is only reachable through
    ``apply_v04_neighborhood_command`` (operation_key idempotency + receipt), so a
    replay of the same manifestation can never write a second physical state.
    Never touches knowledge_status upward past ``told_clue`` (in-person visits own
    ``visited``), and never records quietness — the place-booklet firsthand rule
    (``亲历前不得记安静度``) stays intact.
    """
    places = state["places"]
    place_id = (
        _clean_text(payload.get("place_id"), field_name="place_id", max_len=48)
        if payload.get("place_id") is not None
        else "bookstore"
    )
    if place_id not in places:
        raise V04NeighborhoodError(
            "PLACE_NOT_FOUND", f"Place {place_id!r} is not part of the neighborhood", http_status=404
        )
    place = places[place_id]
    physical_states = place.setdefault("physical_states", [])
    if not isinstance(physical_states, list):
        raise V04NeighborhoodError(
            "STATE_CORRUPTED", "physical_states must be a list", http_status=503
        )
    if len(physical_states) >= MAX_POI_PHYSICAL_STATES:
        raise V04NeighborhoodError(
            "POI_PHYSICAL_STATES_FULL",
            f"Place {place_id!r} already carries {MAX_POI_PHYSICAL_STATES} one-time physical states",
            http_status=409,
        )

    state_id = _require_id(payload.get("state_id"), field_name="state_id")
    if any(s.get("state_id") == state_id for s in physical_states if isinstance(s, Mapping)):
        raise V04NeighborhoodError(
            "POI_STATE_EXISTS", f"Physical state {state_id!r} already exists", http_status=409
        )
    label = _sanitize_public_text(_clean_text(payload.get("label"), field_name="label", max_len=120))
    source_ref = _clean_text(payload.get("source_ref"), field_name="source_ref", max_len=128)
    perception_tier = _clean_text(payload.get("perception_tier"), field_name="perception_tier", max_len=16)
    if perception_tier not in PERCEPTION_TIERS:
        raise V04NeighborhoodError(
            "INVALID_FIELDS", f"perception_tier must be one of {PERCEPTION_TIERS}", http_status=400
        )
    manifested_at = (
        format_iso(parse_iso_moment(payload["manifested_at"], field_name="manifested_at"))
        if payload.get("manifested_at") is not None
        else format_iso(now_dt)
    )

    doc = {
        "state_id": state_id,
        "label": label,
        "source_ref": source_ref,
        "perception_tier": perception_tier,
        "manifested_at": manifested_at,
        "one_time": True,
        "retracted": False,
    }
    physical_states.append(doc)

    # knowledge_status bridge: an unwitnessed manifestation is available as rumor
    # (told_clue); "visited" stays exclusive to in-person journeys.
    knowledge_after = place.get("knowledge_status")
    if knowledge_after == "unknown":
        place["knowledge_status"] = "told_clue"
        place["clue_note"] = f"街坊传闻：{label}"
        place["told_clue_from"] = source_ref
        place["told_clue_at"] = manifested_at
        knowledge_after = "told_clue"

    return {
        "operation": "record_poi_physical_state",
        "place_id": place_id,
        "state_id": state_id,
        "perception_tier": perception_tier,
        "manifested_at": manifested_at,
        "one_time": True,
        "knowledge_status_after": knowledge_after,
        "physical_state_count": len(physical_states),
    }


def _handle_update_place_booklet(
    state: dict[str, Any], payload: Mapping[str, Any], *, now_dt: datetime
) -> dict[str, Any]:
    booklet = state["public_life"]["place_booklet"]
    now_str = format_iso(now_dt)

    raw_op = payload.get("operation")
    if raw_op is not None:
        op = _clean_text(raw_op, field_name="operation", max_len=32)
    elif payload.get("pause") is True:
        op = "pause_booklet"
    elif payload.get("place_id") is None and payload.get("shared_with_partner") is not None:
        op = "set_sharing"
    else:
        op = "record_entry"

    if op in ("add_entry", "update_entry"):
        op = "record_entry"

    if payload.get("title") is not None:
        booklet["title"] = _clean_text(payload["title"], field_name="title", max_len=100)
    if payload.get("purpose") is not None:
        booklet["purpose"] = _clean_text(payload["purpose"], field_name="purpose", max_len=240)
    if payload.get("source_artifact_id") is not None:
        booklet["source_artifact_id"] = _clean_text(
            payload["source_artifact_id"], field_name="source_artifact_id", max_len=160
        )
    if payload.get("work_ref") is not None:
        booklet["work_ref"] = _clean_text(payload["work_ref"], field_name="work_ref", max_len=160)
    if payload.get("shared_with_partner") is not None:
        if not isinstance(payload["shared_with_partner"], bool):
            raise V04NeighborhoodError(
                "INVALID_FIELDS", "shared_with_partner must be boolean", http_status=400
            )
        booklet["shared_with_partner"] = payload["shared_with_partner"]

    if op == "pause_booklet":
        pause_note = (
            _optional_text(
                payload.get("note") if payload.get("note") is not None else payload.get("impression"),
                field_name="note",
                max_len=200,
            )
            or "暂时不想做了"
        )
        booklet["status"] = "paused"
        booklet["paused_at"] = now_str
        booklet["pause_note"] = pause_note
        booklet["updated_at"] = now_str
        return {
            "operation": "pause_booklet",
            "status": "paused",
            "pause_note": pause_note,
            "failure_penalty": 0,
            "reminders_active": False,
        }

    if op == "resume_booklet":
        booklet["status"] = "active"
        booklet["paused_at"] = None
        booklet["updated_at"] = now_str
        return {
            "operation": "resume_booklet",
            "status": "active",
        }

    if op == "set_sharing":
        booklet["updated_at"] = now_str
        return {
            "operation": "set_sharing",
            "shared_with_partner": booklet["shared_with_partner"],
        }

    if op == "record_entry":
        pid = _clean_text(payload.get("place_id"), field_name="place_id", max_len=48)
        if pid not in PLACES_BY_ID:
            raise V04NeighborhoodError("INVALID_FIELDS", f"Unknown place_id {pid!r}", http_status=400)

        # Strict firsthand visited guard (Ch.45 §二)
        place_state = state["places"][pid]
        if place_state.get("knowledge_status") != "visited":
            raise V04NeighborhoodError(
                "PLACE_NOT_VISITED_YET",
                f"Place {pid!r} has knowledge_status={place_state.get('knowledge_status')!r}; visit in person before recording firsthand quietness",
                http_status=409,
            )

        q_band = (
            _clean_text(payload["quietness_band"], field_name="quietness_band", max_len=24)
            if payload.get("quietness_band") is not None
            else "quiet"
        )
        if q_band not in QUIETNESS_BANDS:
            raise V04NeighborhoodError(
                "INVALID_FIELDS", f"quietness_band must be one of {QUIETNESS_BANDS}", http_status=400
            )

        raw_imp = payload.get("impression") if payload.get("impression") is not None else payload.get("note")
        impression = _clean_text(raw_imp, field_name="impression", max_len=500, allow_newlines=True)
        next_hint = _optional_text(payload.get("next_step_hint"), field_name="next_step_hint", max_len=200)

        entry = {
            "place_id": pid,
            "place_name": place_state["name"],
            "quietness_band": q_band,
            "impression": impression,
            "next_step_hint": next_hint,
            "recorded_at": now_str,
        }
        booklet["entries"][pid] = entry
        booklet["status"] = "active"
        booklet["paused_at"] = None
        booklet["revision"] = int(booklet.get("revision") or 0) + 1
        booklet["updated_at"] = now_str
        return {
            "operation": "record_entry",
            "place_id": pid,
            "quietness_band": q_band,
            "booklet_revision": booklet["revision"],
            "shared_with_partner": booklet["shared_with_partner"],
        }

    raise V04NeighborhoodError(
        "INVALID_FIELDS", f"Unsupported booklet operation {op!r}", http_status=400
    )


def project_second_resident_zero_write(
    day_root: Path | str,
    *,
    now_iso: str | datetime | None = None,
) -> dict[str, Any]:
    """Zero-write projection of the second independent neighborhood resident (Saeki Aoi)."""
    root = Path(day_root)
    now_dt = resolve_now_readonly(root, now_iso)
    raw_state, _ = load_state_readonly(root)
    working = copy.deepcopy(raw_state)
    _ensure_cafe_resident_life(working["public_life"])
    env = working["environment"]
    weather = str(env.get("weather") or "clear")
    season = _resolve_effective_season(env, now_dt)
    festival_info = _derive_seasonal_festival(working, now_dt)
    return _project_cafe_resident_life(
        working["public_life"]["cafe_resident"],
        weather=weather,
        season=season,
        festival_info=festival_info,
        now_dt=now_dt,
    )


def _handle_interact_cafe_resident(
    state: dict[str, Any], payload: Mapping[str, Any], *, now_dt: datetime
) -> dict[str, Any]:
    """Handle public-counter interactions with Saeki Aoi at the roastery cafe."""
    pub = state["public_life"]
    cafe_life = _ensure_cafe_resident_life(pub)
    _settle_cafe_resident_in_place(state, now_dt)
    now_str = format_iso(now_dt)
    phase_key, phase_cn, start_dt, at_counter = _cafe_phase_for(now_dt)
    open_now = _is_cafe_open(now_dt)
    env = state["environment"]
    weather = str(env.get("weather") or "clear")
    season = _resolve_effective_season(env, now_dt)
    festival_info = _derive_seasonal_festival(state, now_dt)
    env_notes = _cafe_environment_notes(weather, season, festival_info)

    raw_op = payload.get("operation") if payload.get("operation") is not None else payload.get("service")
    if raw_op is not None:
        op = _clean_text(raw_op, field_name="operation", max_len=40)
    elif payload.get("coaster_note") is not None or payload.get("note") is not None:
        op = "leave_cafe_coaster_note"
    elif payload.get("errand_note") is not None:
        op = "post_shared_errand"
    elif payload.get("route_id") is not None:
        op = "share_cafe_rumor"
    else:
        op = "check_neighbor_schedule"

    if op in ("leave_cafe_coaster_note", "coaster_note"):
        raw_note = (
            payload.get("coaster_note")
            if payload.get("coaster_note") is not None
            else payload.get("note")
        )
        note_text = _sanitize_public_text(
            _clean_text(raw_note, field_name="coaster_note", max_len=240)
        )
        coasters = [c for c in (cafe_life.get("coaster_notes") or []) if isinstance(c, dict)]
        coaster_id = _stable_id("coaster", note_text, now_str, len(coasters))
        received_in_person = bool(open_now and at_counter)
        entry = {
            "coaster_id": coaster_id,
            "note_cn": note_text,
            "left_at": now_str,
            "resident_phase_at_drop": phase_key,
            "received_in_person": received_in_person,
            "custody_spot": "counter_hand_received" if received_in_person else "counter_tray_pending",
            "privilege_boundary": SHOPKEEPER_PRIVILEGE_BOUNDARY,
            "favorability_score": None,
            "omission_debt": 0,
        }
        coasters.append(entry)
        cafe_life["coaster_notes"] = coasters[-MAX_SHOPKEEPER_MEMORIES:]
        _remember_shopkeeper_interaction(
            cafe_life,
            kind="leave_cafe_coaster_note",
            ref_id=coaster_id,
            note_cn=(
                "在吧台杯垫夹上留了一张便签（店主当面收在木托盘边）"
                if received_in_person
                else "在吧台门口托盘夹上留了一张杯垫便签（待店主回吧台查看）"
            ),
            at_iso=now_str,
        )
        return {
            "operation": "leave_cafe_coaster_note",
            "resident_id": CAFE_RESIDENT_ID,
            "resident_name": CAFE_RESIDENT_NAME,
            "coaster_id": coaster_id,
            "note_cn": note_text,
            "received_in_person": received_in_person,
            "current_phase": phase_key,
            "privilege_boundary": SHOPKEEPER_PRIVILEGE_BOUNDARY,
            "favorability_score": None,
            "omission_debt": 0,
        }

    if op in ("post_shared_errand", "shared_errand_board"):
        raw_err = (
            payload.get("errand_note")
            if payload.get("errand_note") is not None
            else payload.get("note")
        )
        errand_text = _sanitize_public_text(
            _clean_text(raw_err, field_name="errand_note", max_len=240)
        )
        board = [e for e in (cafe_life.get("shared_errand_board") or []) if isinstance(e, dict)]
        errand_id = _stable_id("errand", errand_text, now_str, len(board))
        item = {
            "errand_id": errand_id,
            "note_cn": errand_text,
            "posted_at": now_str,
            "status": "posted_optional",
            "favorability_score": None,
            "omission_debt": 0,
        }
        board.append(item)
        cafe_life["shared_errand_board"] = board[-MAX_SHOPKEEPER_MEMORIES:]
        _remember_shopkeeper_interaction(
            cafe_life,
            kind="post_shared_errand",
            ref_id=errand_id,
            note_cn="在咖啡屋门口街坊顺手板上贴了一条便签",
            at_iso=now_str,
        )
        return {
            "operation": "post_shared_errand",
            "resident_id": CAFE_RESIDENT_ID,
            "errand_id": errand_id,
            "note_cn": errand_text,
            "status": "posted_optional",
            "favorability_score": None,
            "omission_debt": 0,
        }

    if op in ("share_cafe_rumor", "note_rumor"):
        route_id = _clean_text(payload.get("route_id"), field_name="route_id", max_len=48)
        if route_id not in ROUTES_CATALOG:
            raise V04NeighborhoodError(
                "INVALID_FIELDS", f"Unknown route_id {route_id!r}", http_status=400
            )
        claim_cn = (
            _optional_text(payload.get("claim_cn"), field_name="claim_cn", max_len=200)
            or CAFE_DEFAULT_RUMOR_CLAIM_CN
        )
        rumors = [r for r in (cafe_life.get("heard_rumors") or []) if isinstance(r, dict)]
        existing = next(
            (
                r
                for r in rumors
                if r.get("route_id") == route_id
                and r.get("claim_cn") == claim_cn
                and not r.get("verified_firsthand")
            ),
            None,
        )
        if existing is not None:
            rumor = existing
            replay = True
        else:
            rumor = {
                "rumor_id": _stable_id("cafe_rumor", route_id, claim_cn, now_str),
                "source_resident_id": CAFE_RESIDENT_ID,
                "source_name": CAFE_RESIDENT_NAME,
                "route_id": route_id,
                "claim_cn": claim_cn,
                "heard_at": now_str,
                "epistemic_status": "hearsay_unverified",
                "verified_firsthand": False,
                "refutation_note_cn": "",
                "verification_note_cn": "",
            }
            rumors.append(rumor)
            cafe_life["heard_rumors"] = rumors[-MAX_SHOPKEEPER_MEMORIES:]
            replay = False
        # CRITICAL: hearsay NEVER modifies journey.discovered_roadblocks or world_truth.roadblocks!
        return {
            "operation": "share_cafe_rumor",
            "rumor_id": rumor["rumor_id"],
            "source_resident_id": CAFE_RESIDENT_ID,
            "source_name": CAFE_RESIDENT_NAME,
            "route_id": route_id,
            "claim_cn": claim_cn,
            "epistemic_status": rumor.get("epistemic_status") or "hearsay_unverified",
            "verified_firsthand": bool(rumor.get("verified_firsthand")),
            "known_blocked_to_subject": route_id
            in (state["journey"].get("discovered_roadblocks") or []),
            "replay": replay,
        }

    if op == "check_neighbor_schedule":
        return {
            "operation": "check_neighbor_schedule",
            "resident_id": CAFE_RESIDENT_ID,
            "resident_name": CAFE_RESIDENT_NAME,
            "role": CAFE_RESIDENT_ROLE,
            "home_venue": CAFE_HOME_VENUE,
            "open_window": CAFE_OPEN_WINDOW,
            "is_open_now": open_now,
            "at_counter": bool(at_counter),
            "current_phase": phase_key,
            "current_phase_cn": phase_cn,
            "current_phase_started_at": format_iso(start_dt),
            "weather_reaction_cn": env_notes["weather_reaction_cn"],
            "market_reaction_cn": env_notes["market_reaction_cn"],
            "privilege_boundary": SHOPKEEPER_PRIVILEGE_BOUNDARY,
            "private_room_knowledge": False,
            "favorability_score": None,
            "omission_debt": 0,
        }

    raise V04NeighborhoodError(
        "INVALID_FIELDS", f"Unsupported cafe resident operation {op!r}", http_status=400
    )


# ---------------------------------------------------------------------------
# Unified Command Application with Idempotency & CAS
# ---------------------------------------------------------------------------


def _emit_v04_lived_episode(
    day_root: Path | str,
    *,
    episode_key: str,
    topic: str,
    exact_detail: str,
    gist_summary: str,
    occurred_at: str,
    emotional_salience: float = 0.48,
    affect_kind: Optional[str] = "affect_pulse",
    affect_intensity: int = 38,
    shared: bool = True,
    source_refs: tuple[tuple[str, str], ...] = (),
) -> dict[str, Any]:
    """Best-effort canonical memory sink hook for notable v04 neighborhood outings (write-path only)."""
    try:
        try:
            from components.life.scripts import lived_memory_sink as _lms
        except ImportError:
            _life_dir = str(Path(__file__).resolve().parents[2] / "life" / "scripts")
            if _life_dir not in sys.path:
                sys.path.insert(0, _life_dir)
            import lived_memory_sink as _lms  # type: ignore[no-redef]
        ev = _lms.LivedEpisodeEvent(
            episode_key=episode_key,
            domain="v04_outing",
            topic=topic,
            exact_detail=exact_detail,
            gist_summary=gist_summary,
            occurred_at=occurred_at,
            emotional_salience=emotional_salience,
            affect_kind=affect_kind,
            affect_intensity=affect_intensity,
            shared=shared,
            source_refs=source_refs,
        )
        return _lms.emit_lived_episode_safe(day_root, ev, now_iso=occurred_at)
    except Exception as exc:
        return {"ok": False, "recorded": False, "reason": f"SINK_IMPORT:{type(exc).__name__}", "llm_calls": 0}


def _maybe_emit_v04_command_episode(
    day_root: Path | str,
    *,
    action: str,
    payload: Mapping[str, Any],
    result: Mapping[str, Any],
    projected: Mapping[str, Any],
    now_iso: str,
) -> Optional[dict[str, Any]]:
    env = projected.get("environment") if isinstance(projected.get("environment"), Mapping) else {}
    weather = str(env.get("weather") or "clear").strip().lower()
    is_rainy = weather in ("rain", "heavy_rain", "storm", "drizzle")
    rev = projected.get("revision")
    op_tok = str(payload.get("operation_key") or f"rev_{rev}").strip()[:64]

    if action == "start_journey":
        dest = str(
            result.get("target_place_id")
            or result.get("target_place")
            or payload.get("target_place")
            or payload.get("destination")
            or payload.get("target_place_id")
            or "street_corner"
        )
        route_id = str(result.get("active_route_id") or "")
        dest_label = _place_short_name(dest)
        refs: list[tuple[str, str]] = [("encounter_id", f"v04_start_{op_tok}"), ("place_id", dest)]
        if route_id:
            refs.append(("route_id", route_id))
        return _emit_v04_lived_episode(
            day_root,
            episode_key=f"v04_outing:start_journey:{dest}:{op_tok}",
            topic=f"{'雨天' if is_rainy else '街区'}出门前往{dest_label}",
            exact_detail=f"在{weather}天气从住处出发前往{dest_label}" + (f"（经由 {route_id}）" if route_id else ""),
            gist_summary=f"{'冒雨' if is_rainy else '出门'}去了一趟{dest_label}",
            occurred_at=now_iso,
            emotional_salience=0.58 if is_rainy else 0.46,
            affect_kind="mood_shift" if is_rainy else "affect_pulse",
            affect_intensity=46 if is_rainy else 36,
            shared=True,
            source_refs=tuple(refs),
        )

    if action == "advance_or_turnback_journey":
        st = str(result.get("state") or "")
        halt = str(result.get("halt_reason") or "")
        op_name = str(result.get("operation") or "advance")
        if st == "arrived" or halt == "ROADBLOCK_ENCOUNTERED" or op_name == "turn_back":
            place_id = str(
                result.get("current_place_id")
                or result.get("target_place_id")
                or result.get("at_place_id")
                or "street_corner"
            )
            place_label = _place_short_name(place_id)
            blocked_r = str(result.get("encountered_roadblock") or "")
            refs = [("encounter_id", f"v04_jstep_{op_tok}"), ("place_id", place_id)]
            if blocked_r:
                refs.append(("route_id", blocked_r))
            if halt == "ROADBLOCK_ENCOUNTERED":
                topic = f"街区路阻发现：{place_label}"
                detail = f"途经{place_label}时发现路线受阻（{blocked_r or '前方施工'}）"
                gist = f"出门走到{place_label}附近发现前路临时受阻"
            elif op_name == "turn_back":
                topic = f"街区折返：{place_label}"
                detail = f"在{weather}天气决定中途折返前往{place_label}"
                gist = f"半路决定折返回{place_label}"
            else:
                topic = f"{'雨中' if is_rainy else ''}抵达{place_label}"
                detail = f"在{weather}天气步行到达了{place_label}"
                gist = f"{'冒雨' if is_rainy else '步行'}到了{place_label}"
            return _emit_v04_lived_episode(
                day_root,
                episode_key=f"v04_outing:journey_step:{op_name}:{place_id}:{op_tok}",
                topic=topic,
                exact_detail=detail,
                gist_summary=gist,
                occurred_at=now_iso,
                emotional_salience=0.56 if (is_rainy or halt == "ROADBLOCK_ENCOUNTERED") else 0.48,
                affect_kind="mood_shift" if is_rainy else "affect_pulse",
                affect_intensity=44 if is_rainy else 38,
                shared=True,
                source_refs=tuple(refs),
            )
        return None

    if action == "interact_cafe_resident":
        op_name = str(result.get("operation") or "")
        if op_name not in ("leave_cafe_coaster_note", "post_shared_errand", "share_cafe_rumor"):
            return None
        item_id = str(
            result.get("coaster_id")
            or result.get("errand_id")
            or result.get("rumor_id")
            or f"cafe_{op_tok}"
        )
        note_body = str(result.get("note_cn") or result.get("claim_cn") or "").strip()
        return _emit_v04_lived_episode(
            day_root,
            episode_key=f"v04_outing:cafe:{op_name}:{item_id}",
            topic=f"咖啡屋邻里互动：{CAFE_RESIDENT_NAME}",
            exact_detail=f"在烘焙咖啡屋与{CAFE_RESIDENT_NAME}互动（{op_name}）：{note_body}",
            gist_summary=f"在街角咖啡屋和{CAFE_RESIDENT_NAME}留了便签或聊了几句",
            occurred_at=now_iso,
            emotional_salience=0.50,
            affect_kind="affect_pulse",
            affect_intensity=40,
            shared=True,
            source_refs=(("encounter_id", item_id), ("resident_id", CAFE_RESIDENT_ID)),
        )

    # A remote request/answer is not a bookstore visit or an affect pulse.
    if action == "shared_shelf_loan" and result.get("operation") in ("request_extension", "respond_extension"):
        return None

    if action in ("bookstore_service", "shared_shelf_loan"):
        item_id = str(
            result.get("reservation_id")
            or result.get("loan_id")
            or result.get("suggestion_id")
            or result.get("book_id")
            or f"{action}_{op_tok}"
        )
        b_refs: list[tuple[str, str]] = [("encounter_id", item_id), ("place_id", "bookstore")]
        if result.get("book_id"):
            b_refs.append(("book_id", str(result["book_id"])))
        detail_txt = str(result.get("note_cn") or result.get("title_cn") or result.get("service") or action)
        return _emit_v04_lived_episode(
            day_root,
            episode_key=f"v04_outing:{action}:{item_id}",
            topic="旧书店借阅与翻看",
            exact_detail=f"在旧书店办理了{action}：{detail_txt}",
            gist_summary=f"在街角旧书店翻看或借了书（{detail_txt[:60]}）",
            occurred_at=now_iso,
            emotional_salience=0.48,
            affect_kind="affect_pulse",
            affect_intensity=38,
            shared=True,
            source_refs=tuple(b_refs),
        )

    if action in ("post_public_notice", "read_public_notice"):
        nid = str(result.get("notice_id") or payload.get("notice_id") or f"notice_{op_tok}")
        ntitle = str(result.get("title_cn") or result.get("content_cn") or "街区布告栏消息")
        return _emit_v04_lived_episode(
            day_root,
            episode_key=f"v04_outing:{action}:{nid}:{op_tok}",
            topic=f"街区布告栏：{ntitle[:40]}",
            exact_detail=f"在街区布告栏{('贴出' if action == 'post_public_notice' else '留意到')}：{ntitle}",
            gist_summary=f"留意到街区布告栏消息：{ntitle[:60]}",
            occurred_at=now_iso,
            emotional_salience=0.46,
            affect_kind="affect_pulse",
            affect_intensity=36,
            shared=True,
            source_refs=(("notice_id", nid), ("encounter_id", f"{action}_{nid}")),
        )

    if action in ("record_poi_physical_state", "update_place_booklet"):
        pid = str(result.get("place_id") or payload.get("place_id") or "street_corner")
        plabel = _place_short_name(pid)
        note_s = str(result.get("note_cn") or result.get("entry_cn") or payload.get("note_cn") or plabel)
        return _emit_v04_lived_episode(
            day_root,
            episode_key=f"v04_outing:{action}:{pid}:{op_tok}",
            topic=f"街区角落发现：{plabel}",
            exact_detail=f"记下了{plabel}的一处真实见闻：{note_s}",
            gist_summary=f"在{plabel}有了新的街区小发现",
            occurred_at=now_iso,
            emotional_salience=0.48,
            affect_kind="affect_pulse",
            affect_intensity=38,
            shared=True,
            source_refs=(("encounter_id", f"v04_disc_{pid}_{op_tok}"), ("place_id", pid)),
        )

    if action == "craft_paper_or_box" and str(result.get("step") or "").strip().lower() == "finished":
        proj_id = f"v04_box_{op_tok}"
        return _emit_v04_lived_episode(
            day_root,
            episode_key=f"v04_outing:craft_finished:{proj_id}",
            topic="完成手工分格收纳盒",
            exact_detail="在书桌边一步步完成了手工分格收纳盒的裁切与装订",
            gist_summary="做好了一只手工分格收纳盒",
            occurred_at=now_iso,
            emotional_salience=0.58,
            affect_kind="mood_shift",
            affect_intensity=46,
            shared=True,
            source_refs=(("project_id", proj_id),),
        )

    return None


def apply_v04_neighborhood_command(
    day_root: Path | str,
    payload: Mapping[str, Any],
    *,
    actor_side: str,
    now_iso: str | None = None,
) -> tuple[str, dict[str, Any], dict[str, Any]]:
    """Apply one validated neighborhood command with operation_key idempotency & CAS.

    Returns ``(status_label, action_result, projected_envelope_core)`` where
    ``status_label`` is ``"applied"`` or ``"already_applied"``.  The whole
    Read -> reconcile -> validate -> mutate -> save cycle is serialized by the
    shared file lock; zero-write projections never take it.
    """

    with state_file_lock(state_file_path(day_root)):
        status_label, result, projected = _apply_v04_neighborhood_command_locked(
            day_root, payload, actor_side=actor_side, now_iso=now_iso
        )
    if status_label == "applied":
        eff_iso = str(projected.get("updated_at") or projected.get("observed_at") or now_iso or "")
        _maybe_emit_v04_command_episode(
            day_root,
            action=str(payload.get("action") or "").strip(),
            payload=payload,
            result=result,
            projected=projected,
            now_iso=eff_iso,
        )
    return status_label, result, projected


def _apply_v04_neighborhood_command_locked(
    day_root: Path | str,
    payload: Mapping[str, Any],
    *,
    actor_side: str,
    now_iso: str | None = None,
) -> tuple[str, dict[str, Any], dict[str, Any]]:
    root = Path(day_root)
    now_dt = resolve_now_readonly(root, now_iso)
    now_str = format_iso(now_dt)
    state, _ = load_state_readonly(root)

    action = str(payload["action"]).strip()
    if action == "shared_shelf_loan":
        operation = str(payload.get("operation") or "").strip()
        required_actor = {"request_extension": "subject", "respond_extension": "partner"}.get(operation)
        if required_actor is not None and actor_side != required_actor:
            raise V04NeighborhoodError("FORBIDDEN_ACTOR_SIDE", "Invalid side for this loan negotiation", http_status=403)
    op_key: Optional[str] = None
    if payload.get("operation_key") is not None:
        op_key = _clean_text(payload["operation_key"], field_name="operation_key", max_len=128)

    semantic_payload = {
        k: v
        for k, v in payload.items()
        if k not in ("operation_key", "intent_fingerprint", "expected_revision")
    }
    explicit_fp = (
        _clean_text(payload["intent_fingerprint"], field_name="intent_fingerprint", max_len=128)
        if payload.get("intent_fingerprint") is not None
        else ""
    )
    intent_fp = canonical_digest({
        "action": action,
        "actor_side": actor_side,
        "semantic": semantic_payload,
        "explicit_fp": explicit_fp,
    })

    # 2. Optional expected_revision CAS check (parsed before replay reconciliation
    # so an evicted key can be classified as a stale retry).
    exp_rev: Optional[int] = None
    if payload.get("expected_revision") is not None:
        raw_rev = payload["expected_revision"]
        if isinstance(raw_rev, bool) or not isinstance(raw_rev, int) or raw_rev < 0:
            raise V04NeighborhoodError(
                "INVALID_FIELDS", "expected_revision must be a non-negative integer", http_status=400
            )
        exp_rev = int(raw_rev)

    # 1. Idempotent replay check (active receipt first, then the eviction ring
    # and the ``phone/operations.jsonl`` journal for long-horizon retries).
    receipts = state["operation_receipts"]
    if op_key is not None and op_key in receipts:
        prev = receipts[op_key]
        if prev.get("intent_fingerprint") != intent_fp:
            raise V04NeighborhoodError(
                "OPERATION_KEY_CONFLICT",
                "Same operation_key reused with a different command payload",
                http_status=409,
            )
        projected = project_v04_neighborhood(
            root,
            has_subject_capability=(actor_side == "subject"),
            now_iso=now_dt,  # keep the wall-clock/absolute-instant spelling intact
            preloaded_state=state,
        )
        return "already_applied", copy.deepcopy(prev.get("result") or {}), projected

    if op_key is not None:
        outcome, detail = reconcile_evicted_or_active_op(
            root,
            state,
            op_key,
            dict_key="operation_receipts",
            expected_revision=exp_rev,
            payload_hash=intent_fp,
        )
        if outcome == "conflict":
            raise V04NeighborhoodError(
                "OPERATION_KEY_CONFLICT",
                "Same operation_key reused with a different command payload",
                http_status=409,
            )
        if outcome == "expired":
            raise V04NeighborhoodError(
                "RETRY_WINDOW_EXPIRED",
                f"operation_key {op_key!r} is older than the retained retry window",
                http_status=409,
                extra=detail or {},
            )
        if outcome in ("hit_full", "hit_evicted"):
            projected = project_v04_neighborhood(
                root,
                has_subject_capability=(actor_side == "subject"),
                now_iso=now_dt,  # keep the wall-clock/absolute-instant spelling intact
                preloaded_state=state,
            )
            return "already_applied", copy.deepcopy(detail or {}), projected

    if exp_rev is not None and int(state["revision"]) != exp_rev:
        raise V04NeighborhoodError(
            "REVISION_CONFLICT",
            f"Expected revision {exp_rev}, current revision is {state['revision']}",
            http_status=409,
        )

    # 3. Settle existing due boundaries up to now_dt BEFORE applying new command (Ch.43 §五)
    settle_all_processes_in_place(state, now_dt)

    # 4. Dispatch domain action
    if action == "set_local_weather":
        result = _handle_set_local_weather(state, payload, now_dt=now_dt, root=root)
    elif action == "hang_or_collect_cloth":
        result = _handle_hang_or_collect_cloth(
            state, payload, now_dt=now_dt, actor_side=actor_side
        )
    elif action == "water_or_move_plant":
        result = _handle_water_or_move_plant(
            state, payload, now_dt=now_dt, actor_side=actor_side
        )
    elif action == "set_roadblock":
        result = _handle_set_roadblock(state, payload, now_dt=now_dt)
    elif action == "start_journey":
        result = _handle_start_journey(state, payload, now_dt=now_dt, root=root)
    elif action == "advance_or_turnback_journey":
        result = _handle_advance_or_turnback_journey(state, payload, now_dt=now_dt)
    elif action == "craft_paper_or_box":
        result = _handle_craft_paper_or_box(state, payload, now_dt=now_dt)
    elif action == "bookstore_service":
        result = _handle_bookstore_service(
            state, payload, now_dt=now_dt, root=root, actor_side=actor_side
        )
    elif action == "shared_shelf_loan":
        result = _handle_shared_shelf_loan(
            state, payload, actor_side=actor_side, now_dt=now_dt, root=root
        )
    elif action == "post_public_notice":
        result = _handle_post_public_notice(state, payload, actor_side=actor_side, now_dt=now_dt)
    elif action == "read_public_notice":
        result = _handle_read_public_notice(state, payload, now_dt=now_dt)
    elif action == "record_poi_physical_state":
        result = _handle_record_poi_physical_state(state, payload, now_dt=now_dt)
    elif action == "update_place_booklet":
        result = _handle_update_place_booklet(state, payload, now_dt=now_dt)
    elif action == "interact_cafe_resident":
        result = _handle_interact_cafe_resident(state, payload, now_dt=now_dt)
    else:
        raise V04NeighborhoodError("INVALID_FIELDS", f"Unknown action {action!r}", http_status=400)

    state["revision"] = int(state.get("revision") or 0) + 1
    state["updated_at"] = now_str

    if op_key is not None:
        stamp_receipt(
            state,
            op_key,
            {
                "intent_fingerprint": intent_fp,
                "action": action,
                "actor_side": actor_side,
                "status": "applied",
                "ok": True,
                "revision": state["revision"],
                "applied_at": now_str,
                "result": copy.deepcopy(result),
            },
            revision=int(state["revision"]),
            dict_key="operation_receipts",
            payload_hash=intent_fp,
            committed_at=now_str,
        )
        trim_receipts_by_op_seq(
            state,
            dict_key="operation_receipts",
            max_keep=MAX_OPERATION_RECEIPTS,
        )

    save_state_atomic(root, state)

    projected = project_v04_neighborhood(
        root,
        has_subject_capability=(actor_side == "subject"),
        now_iso=now_dt,  # keep the wall-clock/absolute-instant spelling intact
        preloaded_state=state,
    )
    return "applied", result, projected


# ---------------------------------------------------------------------------
# 0.5 Step 3: Consignment Craft Micro-Income, 4-Stage Street Project & Calm Gate
# ---------------------------------------------------------------------------

V05_MOMENTS_FILENAME = "v05_neighborhood_moments.json"
V05_CONSIGNMENT_VENUES: tuple[str, ...] = ("bookstore_bookband", "cafe_postcard")
CALM_GATE_LIGHT_EVENTS: tuple[str, ...] = (
    "巷口烤红薯推车",
    "旧书店木箱新孤品",
    "面包房傍晚打折袋",
    "布告栏寻猫启事更新",
)
RARE_INTERLUDE_MIN_GAP_DAYS = 12


def _v05_hmod(seed_text: str, mod: int) -> int:
    digest = hashlib.sha256(seed_text.encode("utf-8")).hexdigest()
    return int(digest[:12], 16) % mod


def v05_moments_state_path(day_root: Path | str) -> Path:
    return Path(day_root) / STATE_DIRNAME / V05_MOMENTS_FILENAME


def _default_v05_moments_state() -> dict[str, Any]:
    return {
        "schema_version": 1,
        "revision": 0,
        "earned_wallet_jpy": 0,
        "consignments": [],
        "notice_followups": [],
        "slow_project_start_day": 1,
        "last_rare_day": None,
        "rare_interlude_log": [],
        "operation_receipts": {},
    }


def _load_v05_moments_readonly(day_root: Path | str) -> tuple[bool, dict[str, Any]]:
    path = v05_moments_state_path(day_root)
    if path.is_symlink():
        raise V04NeighborhoodError("STATE_SYMLINK_REFUSED", "Refusing symlink v05 moments state", http_status=503)
    if not path.is_file():
        return False, _default_v05_moments_state()
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError) as exc:
        raise V04NeighborhoodError("STATE_CORRUPTED", f"Corrupt v05 moments state: {exc}", http_status=503) from exc
    if not isinstance(doc, Mapping):
        raise V04NeighborhoodError("STATE_CORRUPTED", "v05 moments state must be a JSON object", http_status=503)
    merged = _default_v05_moments_state()
    for k in merged:
        if k in doc:
            merged[k] = copy.deepcopy(doc[k])
    return True, merged


def _save_v05_moments_atomic(day_root: Path | str, state: Mapping[str, Any]) -> None:
    path = v05_moments_state_path(day_root)
    if path.is_symlink():
        raise V04NeighborhoodError("STATE_SYMLINK_REFUSED", "Refusing symlink v05 moments state", http_status=503)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = (json.dumps(state, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
    fd, tmp_name = tempfile.mkstemp(prefix=".v05_moments_", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(payload)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def street_slow_project_stage(day_index: int, start_day: int = 1) -> str:
    """分四阶段自然演进的花店门口木花架慢工程（零大模型调用）。"""
    elapsed = int(day_index) - int(start_day)
    if elapsed < 0:
        return "巷口如常，花店门口空着"
    if elapsed == 0:
        return "花店门口堆着几块新松木板和工具箱"
    if elapsed in (1, 2):
        return "两层阶梯木架已经钉好，还没刷漆，带一点木屑香"
    return "豆绿色新木花架已刷好漆，摆满了刚到的秋海棠"


def schedule_week_with_calm_gate(world_seed: str, week_index: int) -> list[Optional[str]]:
    """第 104 章平静闸门：每周 7 天至多每天 1 件轻偶遇，且至少保底 3 个纯平淡日（None）。"""
    plan: list[Optional[str]] = []
    active_days = 0
    for dow in range(7):
        if active_days >= 4:
            plan.append(None)
            continue
        roll = _v05_hmod(f"{world_seed}:w{int(week_index)}:d{dow}", 10)
        if roll < 5:
            ev = CALM_GATE_LIGHT_EVENTS[_v05_hmod(f"{world_seed}:ev:w{int(week_index)}:d{dow}", len(CALM_GATE_LIGHT_EVENTS))]
            plan.append(ev)
            active_days += 1
        else:
            plan.append(None)
    return plan


def can_trigger_rare_interlude(
    last_rare_day: Optional[int],
    current_day: int,
    min_gap_days: int = RARE_INTERLUDE_MIN_GAP_DAYS,
) -> bool:
    """停电夜、初雪、清晨半句梦影等稀有插曲两次间隔不少于 12 天。"""
    if last_rare_day is None:
        return True
    return (int(current_day) - int(last_rare_day)) >= int(min_gap_days)


def consign_work_at_venue(
    day_root: Path | str,
    *,
    consignment_id: str,
    venue: str,
    work_title_cn: str,
    work_ref: str,
    unit_price_jpy: int = 420,
    posted_day: int = 1,
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """登记在旧书店荐书腰封或咖啡馆明信片架的真实寄售作品（慢卖零奇迹瞬销）。"""
    cid = _clean_text(consignment_id, field_name="consignment_id", max_len=64)
    v_clean = _clean_text(venue, field_name="venue", max_len=40)
    if v_clean not in V05_CONSIGNMENT_VENUES:
        raise V04NeighborhoodError("INVALID_FIELDS", f"venue must be one of {V05_CONSIGNMENT_VENUES}", http_status=400)
    title = _clean_text(work_title_cn, field_name="work_title_cn", max_len=120)
    wref = _clean_text(work_ref, field_name="work_ref", max_len=160)
    price = max(100, min(5000, int(unit_price_jpy)))
    now_str = now_iso or format_iso(resolve_now_readonly(Path(day_root), None))

    with state_file_lock(v05_moments_state_path(day_root)):
        _, st = _load_v05_moments_readonly(day_root)
        op_k = _clean_text(operation_key, field_name="operation_key", max_len=96) if operation_key else None
        if op_k and op_k in st["operation_receipts"]:
            return copy.deepcopy(st["operation_receipts"][op_k])
        if any(str(row.get("consignment_id")) == cid for row in st["consignments"]):
            raise V04NeighborhoodError("CONSIGNMENT_EXISTS", f"Consignment {cid!r} already exists", http_status=409)
        entry = {
            "consignment_id": cid,
            "venue": v_clean,
            "work_title_cn": title,
            "work_ref": wref,
            "unit_price_jpy": price,
            "posted_day": int(posted_day),
            "status": "CONSIGNED",
            "sold_day": None,
            "sold_at": None,
            "created_at": now_str,
        }
        st["consignments"].append(entry)
        st["revision"] = int(st.get("revision") or 0) + 1
        out = {
            "ok": True,
            "status": "CONSIGNED",
            "consignment": copy.deepcopy(entry),
            "earned_wallet_jpy": int(st["earned_wallet_jpy"]),
            "earned_wallet": int(st["earned_wallet_jpy"]),
            "outbound_push_allowed": False,
            "llm_calls": 0,
        }
        if op_k:
            st["operation_receipts"][op_k] = copy.deepcopy(out)
        _save_v05_moments_atomic(day_root, st)
        return out


def settle_consignment_sales(
    day_root: Path | str,
    *,
    world_seed: str = "seed_town",
    current_day: int,
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """按日期确定性缓慢成交寄售作品并入账 ``earned_wallet``（慢卖、绝不在上架当天瞬售）。"""
    now_str = now_iso or format_iso(resolve_now_readonly(Path(day_root), None))
    with state_file_lock(v05_moments_state_path(day_root)):
        _, st = _load_v05_moments_readonly(day_root)
        op_k = _clean_text(operation_key, field_name="operation_key", max_len=96) if operation_key else None
        if op_k and op_k in st["operation_receipts"]:
            return copy.deepcopy(st["operation_receipts"][op_k])
        newly_sold: list[dict[str, Any]] = []
        for row in st["consignments"]:
            if row.get("status") != "CONSIGNED":
                continue
            elapsed = int(current_day) - int(row.get("posted_day") or 0)
            if elapsed < 2:
                continue
            cid = str(row.get("consignment_id") or "")
            if elapsed >= 4 or _v05_hmod(f"{world_seed}:consign:{cid}:{int(current_day)}", 3) == 0:
                row["status"] = "SOLD"
                row["sold_day"] = int(current_day)
                row["sold_at"] = now_str
                st["earned_wallet_jpy"] = int(st.get("earned_wallet_jpy") or 0) + int(row.get("unit_price_jpy") or 0)
                newly_sold.append(copy.deepcopy(row))
        st["revision"] = int(st.get("revision") or 0) + 1
        out = {
            "ok": True,
            "newly_sold": newly_sold,
            "earned_wallet_jpy": int(st["earned_wallet_jpy"]),
            "earned_wallet": int(st["earned_wallet_jpy"]),
            "llm_calls": 0,
        }
        if op_k:
            st["operation_receipts"][op_k] = copy.deepcopy(out)
        _save_v05_moments_atomic(day_root, st)
        return out


def record_rare_interlude_check(
    day_root: Path | str,
    *,
    interlude_kind: str,
    current_day: int,
    min_gap_days: int = RARE_INTERLUDE_MIN_GAP_DAYS,
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """第 104 章稀有插曲调度检查：距上次稀有插曲不足 12 天时具名拒绝，不连演戏剧。"""
    kind = _clean_text(interlude_kind, field_name="interlude_kind", max_len=64)
    now_str = now_iso or format_iso(resolve_now_readonly(Path(day_root), None))
    with state_file_lock(v05_moments_state_path(day_root)):
        _, st = _load_v05_moments_readonly(day_root)
        op_k = _clean_text(operation_key, field_name="operation_key", max_len=96) if operation_key else None
        if op_k and op_k in st["operation_receipts"]:
            return copy.deepcopy(st["operation_receipts"][op_k])
        last_day = st.get("last_rare_day")
        if not can_trigger_rare_interlude(last_day, current_day, min_gap_days=min_gap_days):
            raise V04NeighborhoodError(
                "CALM_GATE_RARE_GAP_ACTIVE",
                f"Rare interlude {kind!r} blocked within {min_gap_days}-day calm gap",
                http_status=409,
            )
        st["last_rare_day"] = int(current_day)
        st["rare_interlude_log"].append({
            "kind": kind,
            "day_index": int(current_day),
            "triggered_at": now_str,
        })
        st["rare_interlude_log"] = st["rare_interlude_log"][-64:]
        st["revision"] = int(st.get("revision") or 0) + 1
        out = {
            "ok": True,
            "allowed": True,
            "interlude_kind": kind,
            "day_index": int(current_day),
            "last_rare_day": int(current_day),
            "llm_calls": 0,
        }
        if op_k:
            st["operation_receipts"][op_k] = copy.deepcopy(out)
        _save_v05_moments_atomic(day_root, st)
        return out


def read_v05_world_moments_zero_write(
    day_root: Path | str,
    *,
    world_seed: str = "seed_town",
    day_index: int = 1,
    week_index: int = 0,
) -> dict[str, Any]:
    """100% 零写入投影 0.5 Step 3 小镇烟火与平静闸门状态。"""
    exists, st = _load_v05_moments_readonly(day_root)
    start_day = int(st.get("slow_project_start_day") or 1)
    week_plan = schedule_week_with_calm_gate(world_seed, week_index)
    return {
        "state_exists": bool(exists),
        "revision": int(st.get("revision") or 0),
        "earned_wallet_jpy": int(st.get("earned_wallet_jpy") or 0),
        "earned_wallet": int(st.get("earned_wallet_jpy") or 0),
        "consignments": copy.deepcopy(st.get("consignments") or []),
        "street_slow_project_stage": street_slow_project_stage(day_index, start_day=start_day),
        "calm_gate_week_plan": week_plan,
        "calm_gate_quiet_days_count": sum(1 for item in week_plan if item is None),
        "last_rare_day": st.get("last_rare_day"),
        "rare_interlude_log": copy.deepcopy(st.get("rare_interlude_log") or []),
        "outbound_push_allowed": False,
        "llm_calls": 0,
    }


__all__ = [
    "AIRFLOW_KINDS",
    "BOOKSTORE_STARTER_BOOKS",
    "BOX_STEPS",
    "CAFE_HOME_VENUE",
    "CAFE_RESIDENT_ID",
    "CAFE_RESIDENT_NAME",
    "CAFE_RESIDENT_PHASES",
    "CAFE_RESIDENT_ROLE",
    "CLOTH_SUPPORTS",
    "DRY_SLEEP_THRESHOLD",
    "ENGINE_SCHEMA",
    "INITIAL_PAPER_UNITS",
    "JOURNEY_STATES",
    "KNOWLEDGE_STATUSES",
    "MAX_POI_PHYSICAL_STATES",
    "PERCEPTION_TIERS",
    "PLACES_BLUEPRINT",
    "PLACES_BY_ID",
    "PLANT_ALLOWED_PLACES",
    "PLANT_STAGES",
    "ROUTES_CATALOG",
    "SEASON_KINDS",
    "SHARED_SHELF_STARTER_ITEMS",
    "SHOPKEEPER_ID",
    "SHOPKEEPER_NAME",
    "STATE_DIRNAME",
    "STATE_FILENAME",
    "STATE_SCHEMA_VERSION",
    "V04NeighborhoodError",
    "V05_CONSIGNMENT_VENUES",
    "RAINY_WEATHER_KINDS",
    "WEATHER_KINDS",
    "advance_autonomous_weather_pulse",
    "advance_v04_neighborhood_processes",
    "apply_v04_neighborhood_command",
    "can_trigger_rare_interlude",
    "canonical_digest",
    "compute_cloth_hourly_rate",
    "consign_work_at_venue",
    "default_state",
    "extract_explicit_season",
    "format_iso",
    "load_state_readonly",
    "moisture_to_band",
    "parse_iso_moment",
    "process_pending_return_boxes_v04",
    "project_concern_tinted_shelf_zero_write",
    "project_return_handoff_boxes_zero_write",
    "project_second_resident_zero_write",
    "project_v04_neighborhood",
    "read_character_identity_readonly",
    "read_return_handoff_boxes_zero_write",
    "read_v05_world_moments_zero_write",
    "recipient_availability_zero_write",
    "record_rare_interlude_check",
    "record_surface_soak_transition",
    "resolve_now_readonly",
    "resolve_world_binding_id_zero_write",
    "resolve_world_id_zero_write",
    "save_state_atomic",
    "schedule_week_with_calm_gate",
    "settle_all_processes_in_place",
    "settle_consignment_sales",
    "state_file_path",
    "street_slow_project_stage",
    "v05_moments_state_path",
]
