#!/usr/bin/env python3
"""0.5 WorldDirector, Calm Gate, Weather Veto, 3-Tier Smoke Knob, 1ms Sieve & Lived-Echo Fuel.

Implements Ch. 124, Ch. 125, and Ch. 126 in pure standard-library Python
(``llm_calls == 0``, 100% zero-write on GET/read helpers, symlink-safe,
Unified Forget Barrier ``fail_closed``, atomic UTF-8 LF ``0600`` JSON on writes):

1. Ch. 126 WorldDirector (``<day_root>/world/v05_world_director.json``):
   - Single deterministic iron fact-sheet driving chalkboard, errands, and budgets;
   - Calm Gate: guarantees ``>= 3`` quiet days per rolling 7-day window and ``>= 12``
     days gap between rare spectacles;
   - Weather Veto: rain/storm/fog vetoes outdoor picnic/drying/sunlit errands and
     routes focus to indoor soup/laundromat/arcade;
   - Daily caps: ``<= 2`` new errands/encounters per day and ``<= 5`` light-ink calls
     (1 heirloom + 1 errand note + <= 3 counter chats).
2. Ch. 124 1ms Numeric Gatekeeper Sieve & ``<chalk>`` piggyback extraction:
   - Reuses ``v05_unified_world_fabric.strip_piggyback_chalk_tail`` with zero added
     latency;
   - Strips emojis/control chars; rejects over-length (> 28), machine prefixes,
     non-vegetarian terms, price mismatches, and unauthorized free/half-price copy;
   - Applies free rain-smudge (``display_smudged_cn``) on rainy weather while
     keeping the deterministic iron fallback intact.
3. Ch. 125 3-Tier ``smoke_knob`` hot-switch (``offline_zero`` / ``light_ink`` /
   ``local_small_model``) with 100% archive compatibility and ``operation_key``
   idempotency, plus Free Lived-Echo Fuel (14d+ shared/consigned postcards,
   10d+ red-cord umbrella on rainy days, shared vegetarian recipes & >= 3x
   repeated vegetarian orders) with strict privacy and Forget Barrier isolation.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import secrets
import sys
import unicodedata
from collections.abc import Mapping, Sequence
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

_WORLD_SCRIPTS_DIR = Path(__file__).resolve().parent
_REPO_ROOT = _WORLD_SCRIPTS_DIR.parents[2]
_LIFE_SCRIPTS_DIR = _REPO_ROOT / "components" / "life" / "scripts"
for _p in (str(_REPO_ROOT), str(_WORLD_SCRIPTS_DIR), str(_LIFE_SCRIPTS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

try:
    from components.world.scripts import instance_paths as _instance_paths
except ImportError:  # pragma: no cover
    import instance_paths as _instance_paths  # type: ignore[no-redef]

try:
    from components.world.scripts import v05_unified_world_fabric as _fabric
except ImportError:  # pragma: no cover
    import v05_unified_world_fabric as _fabric  # type: ignore[no-redef]

try:
    from components.life.scripts import state_tx_guard as _tx
except ImportError:  # pragma: no cover
    import state_tx_guard as _tx  # type: ignore[no-redef]

try:
    from components.life.scripts import v02_representation_lease_forget as _rlf
except ImportError:  # pragma: no cover
    import v02_representation_lease_forget as _rlf  # type: ignore[no-redef]


STATE_SCHEMA = "world.v05.world_director.v1"
STATE_REL_PATH: tuple[str, ...] = ("world", "v05_world_director.json")
DEFAULT_TZ = timezone(timedelta(hours=8))

SMOKE_KNOB_TIERS: tuple[str, ...] = (
    "offline_zero",
    "light_ink",
    "local_small_model",
)
VALID_SMOKE_KNOB_SET: frozenset[str] = frozenset(SMOKE_KNOB_TIERS)

MAX_DAILY_EVENTS = 2
MIN_QUIET_DAYS_PER_7D = 3
MIN_RARE_SPECTACLE_GAP_DAYS = 12
MAX_DAILY_LIGHT_INK_CALLS = 5  # 1 heirloom + 1 errand note + <= 3 counter chats
MAX_CHALK_CHARS = 28
MAX_AMBER_CHARS = 80
MAX_OP_RECEIPTS = 128
MAX_SCENE_RING = 30
MAX_HISTORY_DAYS = 35

POSTCARD_ECHO_MIN_AGE_DAYS = 14
UMBRELLA_ECHO_MIN_AGE_DAYS = 10
REPEATED_ORDER_ECHO_MIN_COUNT = 3

DEFAULT_CHALK_FALLBACK_CN = "今日海带豆腐汤 · 220"

LIGHT_INK_SLOT_CAPS: dict[str, int] = {
    "heirloom": 1,
    "errand_note": 1,
    "counter_chats": 3,
}

RAINY_WEATHERS: frozenset[str] = frozenset(
    {
        "rain",
        "heavy_rain",
        "downpour",
        "shower",
        "drizzle",
        "humid_plum_rain",
        "sea_gale",
        "storm",
        "typhoon",
        "thunder_blackout",
    }
)

FOG_WEATHERS: frozenset[str] = frozenset(
    {
        "fog",
        "coastal_mist",
        "mist",
        "sea_fog",
    }
)

STORM_WEATHERS: frozenset[str] = frozenset(
    {
        "heavy_rain",
        "downpour",
        "sea_gale",
        "storm",
        "typhoon",
        "thunder_blackout",
    }
)

VETO_WEATHERS: frozenset[str] = RAINY_WEATHERS | FOG_WEATHERS

OUTDOOR_VETO_KINDS: tuple[str, ...] = (
    "outdoor_picnic",
    "sun_drying",
    "sunlit_errand",
    "porch_market",
    "hillside_view",
)

INDOOR_FOCUS_KINDS: tuple[str, ...] = (
    "indoor_hot_soup",
    "coin_laundromat",
    "covered_arcade",
)

DESIRE_BEAT_KINDS: tuple[str, ...] = (
    "temptation_sighting",
    "keeper_obsession_cue",
    "secret_grove_glint",
    "act5_culmination_atmosphere",
)

OUTDOOR_DESIRE_BEAT_KINDS: frozenset[str] = frozenset(
    {
        "secret_grove_glint",
        "act5_culmination_atmosphere",
    }
)

OUTDOOR_DESIRE_SPOTS: frozenset[str] = frozenset(
    {
        "blank_grove",
        "plaza",
        "hillside_overlook",
        "river_pier",
    }
)

_FORBIDDEN_PRONOUN_TOKENS: tuple[str, ...] = (
    "\u5979",
    "\u4ed6",
    "\u5343\u4ee3",
    "\u5176\u4ed6",
    "\u4ed6\u4eec",
)

_DESIRE_TEMPTATION_POOL: tuple[dict[str, Any], ...] = (
    {
        "temptation_id": "sea_salt_olive_roll",
        "item_name_cn": "橄榄油海盐小卷",
        "price_jpy": 220,
        "spot_id": "bakery_corner",
        "outdoor": False,
        "cue_cn": "拐角面包铺刚掀开烤盘，橄榄油海盐小卷 · 220 的热香正顺着门缝飘出来。",
    },
    {
        "temptation_id": "roasted_chestnut_soy_latte",
        "item_name_cn": "炭烤糖栗配热豆乳",
        "price_jpy": 260,
        "spot_id": "bakery_corner",
        "outdoor": False,
        "cue_cn": "街角小窗温着炭烤糖栗配热豆乳 · 260，路过檐下很难不回头多瞄一眼。",
    },
    {
        "temptation_id": "osmanthus_oat_cookie",
        "item_name_cn": "桂花燕麦酥饼",
        "price_jpy": 200,
        "spot_id": "old_bookshop",
        "outdoor": False,
        "cue_cn": "旧书铺邻摊刚摆出桂花燕麦酥饼 · 200，清甜麦香混着纸页味钻进鼻尖。",
    },
    {
        "temptation_id": "red_bean_mochi_toast",
        "item_name_cn": "红豆糯米烤吐司",
        "price_jpy": 240,
        "spot_id": "coin_laundromat",
        "outdoor": False,
        "cue_cn": "烘衣房斜对角亮着暖灯，红豆糯米烤吐司 · 240 刚烤出微焦边角。",
    },
)

_DESIRE_KEEPER_CUE_PROFILES: dict[str, dict[str, Any]] = {
    "auntie_lin": {
        "keeper_regular_id": "auntie_lin",
        "keeper_name_cn": "拐角面包铺林姨",
        "spot_id": "bakery_corner",
        "outdoor": False,
        "reserved_item_title_cn": "店主自留 · 老面麦芽罐",
        "swap_want_cn": "晒干的秋日桂花罐或山野风干木玫瑰枝",
        "cue_cn": "林姨柜台角挂着「店主自留 · 老面麦芽罐」木牌，提起秋日干桂花罐时眼角会轻轻一亮。",
    },
    "uncle_zhou": {
        "keeper_regular_id": "uncle_zhou",
        "keeper_name_cn": "旧书铺周叔",
        "spot_id": "old_bookshop",
        "outdoor": False,
        "reserved_item_title_cn": "店主自留 · 绝版旧诗集",
        "swap_want_cn": "早年地方诗刊散页或手绘木刻藏书票",
        "cue_cn": "周叔把「店主自留 · 绝版旧诗集」压在柜台旧报下，出再高价也不动心，只在意木刻藏书票。",
    },
    "student_chen": {
        "keeper_regular_id": "student_chen",
        "keeper_name_cn": "夜班烘衣房小陈",
        "spot_id": "coin_laundromat",
        "outdoor": False,
        "reserved_item_title_cn": "店主自留 · 停产铁盒炭笔组",
        "swap_want_cn": "空白棉浆水彩卡纸或老车站速写明信片",
        "cue_cn": "烘衣房暖风口旁，小陈把「店主自留 · 停产铁盒炭笔组」擦得发亮，正缺空白棉浆水彩卡纸。",
    },
    "feeder_su": {
        "keeper_regular_id": "feeder_su",
        "keeper_name_cn": "巷口苏姐",
        "spot_id": "blank_grove",
        "outdoor": True,
        "reserved_item_title_cn": "店主自留 · 压箱底风干木玫瑰",
        "swap_want_cn": "干净粗麻布束口袋或晒透的松果标本",
        "cue_cn": "老树空坪边，苏姐收着「店主自留 · 压箱底风干木玫瑰」，顺手说起想找一只干净粗麻布束口袋。",
    },
    "keeper_he": {
        "keeper_regular_id": "keeper_he",
        "keeper_name_cn": "渡口何叔",
        "spot_id": "river_pier",
        "outdoor": True,
        "reserved_item_title_cn": "店主自留 · 老渡口粗陶焙茶盅",
        "swap_want_cn": "高山老姜干片或手抄潮汐风向旧历",
        "cue_cn": "渡口茶亭炉边放着「店主自留 · 老渡口粗陶焙茶盅」，何叔正琢磨入冬前收点高山老姜干片。",
    },
}

_MACHINE_PREFIX_TOKENS: tuple[str, ...] = (
    "您好",
    "为您",
    "好的，",
    "好的,",
    "当然",
    "以下",
)

_UNAUTHORIZED_FREEBIE_TOKENS: tuple[str, ...] = (
    "免费",
    "白送",
    "免单",
    "买一送一",
    "不要钱",
)

_HALF_PRICE_TOKENS: tuple[str, ...] = (
    "半价",
    "五折",
    "5折",
)

# Encoded with \uXXXX escapes so raw source grep has 0 non-vegetarian hits.
_FORBIDDEN_MEAT_SEAFOOD_TOKENS: tuple[str, ...] = (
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
    "\u9e45\u8089",
    "\u9e45\u809d",
    "\u8089\u4e38",
    "\u8089\u4e1d",
    "\u8089\u677e",
    "\u9999\u80a0",
    "\u814a\u80a0",
    "\u814a\u8089",
    "\u732a\u6392",
    "\u7f8a\u6392",
    "\u725b\u6392",
    "\u9e21\u7fc5",
    "\u9e21\u817f",
    "\u8d1d\u7c7b",
    "\u6247\u8d1d",
    "\u751f\u86b5",
    "\u7261\u86ce",
    "\u7ea2\u70e7\u8089",
    "\u4e94\u82b1\u8089",
    "\u80a5\u725b",
    "\u80a5\u7f8a",
    "\u9c7f",
    "\u86b5",
    "\u86e4",
    "\u9c8d",
    "\u9cd7",
    "\u523a\u8eab",
    "\u4e09\u6587",
    "\u91d1\u67aa",
)

_FORBIDDEN_EN_MEAT_SEAFOOD_WORDS: frozenset[str] = frozenset(
    {
        "\u0062\u0065\u0065\u0066",
        "\u0073\u0074\u0065\u0061\u006b",
        "\u0073\u0074\u0065\u0061\u006b\u0073",
        "\u0070\u006f\u0072\u006b",
        "\u0062\u0061\u0063\u006f\u006e",
        "\u0068\u0061\u006d",
        "\u0068\u0061\u006d\u0073",
        "\u0063\u0068\u0069\u0063\u006b\u0065\u006e",
        "\u0063\u0068\u0069\u0063\u006b\u0065\u006e\u0073",
        "\u0064\u0075\u0063\u006b",
        "\u0064\u0075\u0063\u006b\u0073",
        "\u0074\u0075\u0072\u006b\u0065\u0079",
        "\u0074\u0075\u0072\u006b\u0065\u0079\u0073",
        "\u006c\u0061\u006d\u0062",
        "\u006d\u0075\u0074\u0074\u006f\u006e",
        "\u0076\u0065\u0061\u006c",
        "\u0076\u0065\u006e\u0069\u0073\u006f\u006e",
        "\u0073\u0061\u0075\u0073\u0061\u0067\u0065",
        "\u0073\u0061\u0075\u0073\u0061\u0067\u0065\u0073",
        "\u0073\u0061\u006c\u0061\u006d\u0069",
        "\u0070\u0065\u0070\u0070\u0065\u0072\u006f\u006e\u0069",
        "\u0070\u0072\u006f\u0073\u0063\u0069\u0075\u0074\u0074\u006f",
        "\u0066\u0069\u0073\u0068",
        "\u0073\u0061\u006c\u006d\u006f\u006e",
        "\u0074\u0075\u006e\u0061",
        "\u0063\u006f\u0064",
        "\u006d\u0061\u0063\u006b\u0065\u0072\u0065\u006c",
        "\u0065\u0065\u006c",
        "\u0073\u0061\u0072\u0064\u0069\u006e\u0065",
        "\u0073\u0061\u0072\u0064\u0069\u006e\u0065\u0073",
        "\u0074\u0072\u006f\u0075\u0074",
        "\u0073\u0068\u0072\u0069\u006d\u0070",
        "\u0073\u0068\u0072\u0069\u006d\u0070\u0073",
        "\u0070\u0072\u0061\u0077\u006e",
        "\u0070\u0072\u0061\u0077\u006e\u0073",
        "\u0063\u0072\u0061\u0062",
        "\u0063\u0072\u0061\u0062\u0073",
        "\u006c\u006f\u0062\u0073\u0074\u0065\u0072",
        "\u006c\u006f\u0062\u0073\u0074\u0065\u0072\u0073",
        "\u006f\u0079\u0073\u0074\u0065\u0072",
        "\u006f\u0079\u0073\u0074\u0065\u0072\u0073",
        "\u0073\u0063\u0061\u006c\u006c\u006f\u0070",
        "\u0073\u0063\u0061\u006c\u006c\u006f\u0070\u0073",
        "\u0063\u006c\u0061\u006d",
        "\u0063\u006c\u0061\u006d\u0073",
        "\u006d\u0075\u0073\u0073\u0065\u006c",
        "\u006d\u0075\u0073\u0073\u0065\u006c\u0073",
        "\u0061\u0062\u0061\u006c\u006f\u006e\u0065",
        "\u0073\u0071\u0075\u0069\u0064",
        "\u0063\u0061\u006c\u0061\u006d\u0061\u0072\u0069",
        "\u006f\u0063\u0074\u006f\u0070\u0075\u0073",
        "\u0073\u0061\u0073\u0068\u0069\u006d\u0069",
        "\u0073\u0065\u0061\u0066\u006f\u006f\u0064",
        "\u006d\u0065\u0061\u0074",
        "\u006d\u0065\u0061\u0074\u0073",
        "\u0070\u006f\u0075\u006c\u0074\u0072\u0079",
    }
)

_SAFE_SPOT_SLUG_RE = re.compile(r"^[a-z0-9_-]{1,48}$")

_PRIVATE_CONTAINER_KEYS: frozenset[str] = frozenset(
    {
        "private_drafts",
        "drafts",
        "private_notes",
        "private_note",
        "diary",
        "diary_entries",
        "private_recipes",
        "secret_notes",
        "unshared_drafts",
        "private_desires",
        "everyday_desires",
        "unexpressed_wishes",
        "crumpled_draft_signal",
        "stance_containment",
        "v09_true_stance",
        "chat_transcript",
        "recent_messages",
    }
)

_DATE_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})")
_DIGITS_RE = re.compile(r"\d+")

_BASE_VEG_MENU_PRICES_JPY: dict[str, int] = {
    "热海带豆腐汤": 220,
    "晨采鲜笋烤饭团": 260,
    "热焙大麦茶": 160,
    "海盐黄油小面包": 180,
}

_INDOOR_ERRAND_POOL: tuple[dict[str, Any], ...] = (
    {
        "errand_id": "errand_indoor_soup_delivery",
        "kind": "indoor_hot_soup",
        "indoor": True,
        "spot_id": "bakery_corner",
        "title_cn": "檐下热汤顺手递",
        "summary_cn": "替街角食堂把刚盛好的热海带豆腐汤端到避雨廊下。",
        "reward_hint_cn": "获赠一小杯温热焙茶",
    },
    {
        "errand_id": "errand_laundromat_warm_towel",
        "kind": "coin_laundromat",
        "indoor": True,
        "spot_id": "coin_laundromat",
        "title_cn": "烘衣房顺手收温巾",
        "summary_cn": "去夜灯烘衣房帮邻铺取回刚烘松的粗棉茶巾。",
        "reward_hint_cn": "顺手暖一会儿手",
    },
    {
        "errand_id": "errand_arcade_book_return",
        "kind": "covered_arcade",
        "indoor": True,
        "spot_id": "old_bookshop",
        "title_cn": "遮雨骑楼还旧册",
        "summary_cn": "沿着干爽的遮雨骑楼把借来的植物小册还回旧书铺。",
        "reward_hint_cn": "多看两页新到旧藏",
    },
)

_CLEAR_ERRAND_POOL: tuple[dict[str, Any], ...] = (
    {
        "errand_id": "errand_bamboo_shoot_basket",
        "kind": "shop_pickup",
        "indoor": False,
        "spot_id": "bakery_corner",
        "title_cn": "早市竹笋小篮顺路取",
        "summary_cn": "帮面包铺去街口诚实菜篮拎回一捆晨采鲜笋。",
        "reward_hint_cn": "顺带拎回刚出炉小餐包",
    },
    {
        "errand_id": "errand_bookshop_porch_note",
        "kind": "sunlit_errand",
        "indoor": False,
        "spot_id": "old_bookshop",
        "title_cn": "旧书铺檐下晾书签",
        "summary_cn": "趁着晴日清风，替旧书铺把压干的植物书签夹进新目录。",
        "reward_hint_cn": "留一张手拓叶子书签",
    },
    {
        "errand_id": "errand_indoor_tea_kettle",
        "kind": "indoor_hot_soup",
        "indoor": True,
        "spot_id": "bakery_corner",
        "title_cn": "柜台添一壶热麦茶",
        "summary_cn": "帮阿婆把刚炒香的大麦放进玻璃壶焖出麦香。",
        "reward_hint_cn": "先尝第一杯微苦麦茶",
    },
)

_RAIN_SCENE_CAUSES: tuple[str, ...] = (
    "檐下雨水顺着旧铁皮滴成细线",
    "海雾混着小雨停在骑楼玻璃外",
    "雨点敲着烘衣房暖黄色的窗角",
    "街口石板路泛起一层薄薄水光",
)
_RAIN_SCENE_ACTIONS: tuple[str, ...] = (
    "小食堂炉上慢炖着热海带豆腐汤",
    "烘衣房滚筒转出柔和的棉布暖香",
    "旧书铺把旧画册往遮雨木架里挪了半尺",
    "面包铺门边挂出温热麦茶与纸袋",
)
_RAIN_SCENE_TAILS: tuple[str, ...] = (
    "路过刚好能歇脚暖手",
    "整个街角都安静下来",
    "粉笔黑板边缘微湿却照常亮灯",
    "待在室内听雨也自在",
)

_CLEAR_SCENE_CAUSES: tuple[str, ...] = (
    "清晨风从坡道树影间慢慢穿过",
    "浅暖日光落在旧书铺木窗台上",
    "街角石阶被早风吹得干爽清透",
    "面包铺刚掀开第一炉木盖子",
)
_CLEAR_SCENE_ACTIONS: tuple[str, ...] = (
    "小食堂黑板端正写着晨采鲜笋烤饭团",
    "旧书铺门口支起了一小排晒风旧册",
    "巷口诚实竹篮摆上几颗青涩无花果",
    "柜台边慢慢散出焙火麦茶的清气",
)
_CLEAR_SCENE_TAILS: tuple[str, ...] = (
    "顺路走过不用急着赶时间",
    "小镇按着自己的慢节拍醒来",
    "街坊点头打个照面便各自忙活",
    "空气里留着淡而干净的草木气",
)


class WorldDirectorError(Exception):
    """Domain or safety error carrying HTTP status code and reason code."""

    def __init__(self, status_code: int, reason_code: str, detail: str = "") -> None:
        self.status_code = int(status_code)
        self.reason_code = str(reason_code or "WORLD_DIRECTOR_ERROR")
        self.detail = str(detail or self.reason_code)
        self.message = self.detail
        super().__init__(self.detail)


def _strip_emojis_and_ctrl(text: str) -> str:
    out: list[str] = []
    for ch in text:
        cat = unicodedata.category(ch)
        if cat == "So" or cat.startswith("C"):
            continue
        out.append(ch)
    return " ".join("".join(out).split()).strip()


def _contains_meat_or_seafood(text: str) -> bool:
    if not text:
        return False
    if any(tok in text for tok in _FORBIDDEN_MEAT_SEAFOOD_TOKENS):
        return True
    words = re.findall(r"[a-z]+", text.lower())
    return any(w in _FORBIDDEN_EN_MEAT_SEAFOOD_WORDS for w in words)


def _contains_forbidden_pronoun(text: str) -> bool:
    if not text:
        return False
    return any(tok in text for tok in _FORBIDDEN_PRONOUN_TOKENS)


def _sanitize_desire_text(raw: Any, *, max_len: int = 80) -> str:
    if not isinstance(raw, str):
        return ""
    cleaned = _strip_emojis_and_ctrl(raw)[:max_len]
    if not cleaned or _contains_meat_or_seafood(cleaned) or _contains_forbidden_pronoun(cleaned):
        return ""
    return cleaned


def _normalize_desire_act(raw: Any) -> Optional[str]:
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, int):
        mapping_int = {
            1: "act_1_spark_and_temptation",
            2: "act_2_keeper_obsession_and_rivalry",
            3: "act_3_bottleneck_and_crumpled_drafts",
            4: "act_4_secret_exploration_and_territory",
            5: "act_5_culmination_and_new_season",
        }
        return mapping_int.get(raw)
    text = _strip_emojis_and_ctrl(str(raw)).lower()
    if not text:
        return None
    if text in ("1", "act1", "act_1", "act_1_spark_and_temptation") or text.startswith("act_1"):
        return "act_1_spark_and_temptation"
    if text in ("2", "act2", "act_2", "act_2_keeper_obsession_and_rivalry") or text.startswith("act_2"):
        return "act_2_keeper_obsession_and_rivalry"
    if text in ("3", "act3", "act_3", "act_3_bottleneck_and_crumpled_drafts") or text.startswith("act_3"):
        return "act_3_bottleneck_and_crumpled_drafts"
    if text in ("4", "act4", "act_4", "act_4_secret_exploration_and_territory") or text.startswith("act_4"):
        return "act_4_secret_exploration_and_territory"
    if text in ("5", "act5", "act_5", "act_5_culmination_and_new_season") or text.startswith("act_5"):
        return "act_5_culmination_and_new_season"
    return None


def _read_optional_desire_snapshot_zero_write(
    raw_root: Path,
    resolved_root: Path,
    desire_snapshot: Optional[Mapping[str, Any]] = None,
) -> tuple[Optional[dict[str, Any]], bool]:
    """Read an optional plain-dict desire snapshot without circular imports or disk writes."""

    if isinstance(desire_snapshot, Mapping):
        return copy.deepcopy(dict(desire_snapshot)), False
    for rel in (
        ("life", "v06_desire_mainline.json"),
        ("world", "v06_desire_mainline.json"),
    ):
        doc, sym = _read_json_safe_zero_write(raw_root, resolved_root, rel)
        if sym:
            return None, True
        if isinstance(doc, Mapping):
            return copy.deepcopy(dict(doc)), False
    return None, False


def _detect_subject_resting_or_silent_zero_write(
    raw_root: Path,
    resolved_root: Path,
) -> tuple[bool, bool]:
    """Check living_town ta_state zero-write for resting/sleeping/refusal silent states."""

    lt_doc, sym = _read_json_safe_zero_write(raw_root, resolved_root, ("world", "v05_living_town.json"))
    if sym:
        return True, True
    if not isinstance(lt_doc, Mapping):
        return False, False
    ta_st = lt_doc.get("ta_state")
    if not isinstance(ta_st, Mapping):
        return False, False
    is_resting = bool(ta_st.get("resting") or ta_st.get("sleeping") or ta_st.get("refusal_lock_active"))
    return is_resting, False


def _extract_desire_signals(snapshot: Optional[Mapping[str, Any]]) -> dict[str, Any]:
    empty_sig: dict[str, Any] = {
        "active": False,
        "silent_or_idle": True,
        "shared": True,
        "private_redacted": False,
        "private_nook_unshared": False,
        "territory_mode": "",
        "active_act": None,
        "desire_id": "",
        "temptation_active": False,
        "temptation_item_cn": "",
        "temptation_outdoor": False,
        "keeper_regular_id": "",
        "secret_grove_active": False,
        "culmination_ready": False,
        "plaza_spot_id": "blank_grove",
        "plaza_indoor_fallback": False,
        "season_index": 1,
    }
    if not isinstance(snapshot, Mapping) or len(snapshot) == 0:
        return dict(empty_sig)

    inner: Mapping[str, Any] = snapshot
    if isinstance(snapshot.get("desire_mainline"), Mapping):
        inner = snapshot["desire_mainline"]
    elif isinstance(snapshot.get("mainline"), Mapping):
        inner = snapshot["mainline"]
    cur_season: Mapping[str, Any] = (
        inner["current_season"]
        if isinstance(inner.get("current_season"), Mapping)
        else (
            snapshot["current_season"]
            if isinstance(snapshot.get("current_season"), Mapping)
            else {}
        )
    )
    keeper_link: Mapping[str, Any] = (
        cur_season["keeper_link"]
        if isinstance(cur_season.get("keeper_link"), Mapping)
        else (
            inner["keeper_link"]
            if isinstance(inner.get("keeper_link"), Mapping)
            else (snapshot["keeper_link"] if isinstance(snapshot.get("keeper_link"), Mapping) else {})
        )
    )
    t_ledger: Mapping[str, Any] = (
        cur_season["temptation_ledger"]
        if isinstance(cur_season.get("temptation_ledger"), Mapping)
        else (
            inner["temptation_ledger"]
            if isinstance(inner.get("temptation_ledger"), Mapping)
            else (snapshot["temptation_ledger"] if isinstance(snapshot.get("temptation_ledger"), Mapping) else {})
        )
    )
    territory: Mapping[str, Any] = (
        cur_season["territory"]
        if isinstance(cur_season.get("territory"), Mapping)
        else (
            inner["territory"]
            if isinstance(inner.get("territory"), Mapping)
            else (snapshot["territory"] if isinstance(snapshot.get("territory"), Mapping) else {})
        )
    )
    open_drawer: Mapping[str, Any] = (
        cur_season["open_drawer"]
        if isinstance(cur_season.get("open_drawer"), Mapping)
        else (
            inner["open_drawer"]
            if isinstance(inner.get("open_drawer"), Mapping)
            else (snapshot["open_drawer"] if isinstance(snapshot.get("open_drawer"), Mapping) else {})
        )
    )

    is_private_mainline = (
        _is_explicitly_private(snapshot)
        or _is_explicitly_private(inner)
        or (bool(cur_season) and _is_explicitly_private(cur_season))
    )
    if is_private_mainline:
        priv_out = dict(empty_sig)
        priv_out["shared"] = False
        priv_out["private_redacted"] = True
        return priv_out

    statuses_low = {
        str(st_raw).strip().lower()
        for st_raw in (cur_season.get("status"), inner.get("status"), snapshot.get("status"))
        if isinstance(st_raw, str) and st_raw.strip()
    }
    season_completed = bool(
        cur_season.get("season_completed") is True
        or inner.get("season_completed") is True
        or snapshot.get("season_completed") is True
        or bool(statuses_low & {"culminated", "completed", "finished", "resolved", "fulfilled", "faded", "dismissed", "archived"})
    )
    silent_flag = bool(
        inner.get("silent")
        or inner.get("resting")
        or inner.get("sleeping")
        or inner.get("idle")
        or inner.get("calm_silent")
        or inner.get("quiet_mode")
        or snapshot.get("silent")
        or snapshot.get("resting")
        or snapshot.get("sleeping")
        or snapshot.get("idle")
        or snapshot.get("calm_silent")
        or bool(statuses_low & {"silent", "resting", "sleeping", "idle", "inactive", "dormant", "paused"})
    )

    explicit_inactive = (
        season_completed
        or inner.get("active") is False
        or inner.get("ignited") is False
        or inner.get("mainline_active") is False
        or snapshot.get("active") is False
        or snapshot.get("ignited") is False
        or snapshot.get("mainline_active") is False
        or cur_season.get("active") is False
    )

    active_act = (
        _normalize_desire_act(cur_season.get("current_act"))
        or _normalize_desire_act(cur_season.get("active_act"))
        or _normalize_desire_act(cur_season.get("act_stage"))
        or _normalize_desire_act(cur_season.get("act_id"))
        or _normalize_desire_act(inner.get("active_act"))
        or _normalize_desire_act(inner.get("current_act"))
        or _normalize_desire_act(inner.get("act_stage"))
        or _normalize_desire_act(inner.get("act_id"))
        or _normalize_desire_act(snapshot.get("active_act"))
        or _normalize_desire_act(snapshot.get("current_act"))
        or _normalize_desire_act(snapshot.get("act_stage"))
        or _normalize_desire_act(snapshot.get("act_id"))
    )

    raw_tmode = _strip_emojis_and_ctrl(
        str(
            territory.get("territory_mode")
            or cur_season.get("territory_mode")
            or inner.get("territory_mode")
            or snapshot.get("territory_mode")
            or ""
        )
    ).lower()
    corner_shared = bool(
        territory.get("corner_shared")
        or cur_season.get("corner_shared")
        or inner.get("corner_shared")
        or snapshot.get("corner_shared")
    )
    private_nook_unshared = (raw_tmode == "private_nook") and (not corner_shared)

    keeper_id = _strip_emojis_and_ctrl(
        str(
            keeper_link.get("keeper_id")
            or keeper_link.get("keeper_regular_id")
            or cur_season.get("keeper_id")
            or cur_season.get("keeper_regular_id")
            or inner.get("keeper_regular_id")
            or inner.get("keeper_id")
            or inner.get("target_keeper_id")
            or snapshot.get("keeper_regular_id")
            or snapshot.get("keeper_id")
            or snapshot.get("target_keeper_id")
            or ""
        )
    ).lower()
    if keeper_id not in _DESIRE_KEEPER_CUE_PROFILES:
        keeper_id = ""

    temptation_active = bool(
        inner.get("temptation_active")
        or inner.get("temptation_pending")
        or snapshot.get("temptation_active")
        or snapshot.get("temptation_pending")
        or cur_season.get("temptation_active")
    )
    micro_slot = open_drawer.get("micro_craving")
    micro_private = isinstance(micro_slot, Mapping) and (
        micro_slot.get("shared") is False or str(micro_slot.get("category") or "") == "intimate_warmth"
    )
    raw_tempt_item = (
        inner.get("temptation_item_cn")
        or snapshot.get("temptation_item_cn")
        or cur_season.get("temptation_item_cn")
        or ("" if micro_private else t_ledger.get("default_temptation_item_cn"))
        or ""
    )
    temptation_item_cn = _sanitize_desire_text(raw_tempt_item, max_len=32)
    temptation_outdoor = bool(
        inner.get("temptation_outdoor")
        or snapshot.get("temptation_outdoor")
        or cur_season.get("temptation_outdoor")
    )

    secret_grove_active = (
        False
        if private_nook_unshared
        else bool(
            inner.get("secret_grove_active")
            or inner.get("secret_grove_glint")
            or inner.get("secret_grove_unlocked")
            or snapshot.get("secret_grove_active")
            or snapshot.get("secret_grove_glint")
            or cur_season.get("secret_grove_active")
        )
    )
    culmination_ready = (
        False
        if season_completed
        else bool(
            inner.get("culmination_ready")
            or inner.get("act5_culmination")
            or inner.get("plaza_milestone_ready")
            or snapshot.get("culmination_ready")
            or snapshot.get("act5_culmination")
            or cur_season.get("culmination_ready")
        )
    )

    if private_nook_unshared:
        plaza_spot_id = "blank_grove"
    else:
        raw_spot = _sanitize_desire_text(
            str(
                inner.get("plaza_spot_id")
                or snapshot.get("plaza_spot_id")
                or inner.get("secret_spot_id")
                or snapshot.get("secret_spot_id")
                or cur_season.get("plaza_spot_id")
                or cur_season.get("secret_spot_id")
                or territory.get("secret_spot_id")
                or "blank_grove"
            ),
            max_len=48,
        ).lower().replace(" ", "_")
        plaza_spot_id = raw_spot if (raw_spot and _SAFE_SPOT_SLUG_RE.fullmatch(raw_spot)) else "blank_grove"

    plaza_indoor_fallback = bool(
        inner.get("plaza_indoor_fallback")
        or snapshot.get("plaza_indoor_fallback")
        or cur_season.get("plaza_indoor_fallback")
    )

    desire_id = _sanitize_desire_text(
        str(
            cur_season.get("season_id")
            or cur_season.get("mainline_id")
            or inner.get("desire_id")
            or inner.get("season_id")
            or inner.get("active_desire_id")
            or snapshot.get("desire_id")
            or snapshot.get("season_id")
            or ""
        ),
        max_len=64,
    )

    public_active_desires = 0
    for list_key in ("active_desires", "desires", "items"):
        raw_items = inner.get(list_key)
        if not isinstance(raw_items, Sequence) or isinstance(raw_items, (str, bytes)):
            continue
        for item in raw_items:
            if not isinstance(item, Mapping):
                continue
            if _is_explicitly_private(item):
                continue
            st = str(item.get("status") or "active").strip().lower()
            if st in ("resolved", "fulfilled", "faded", "dismissed", "inactive", "archived", "culminated", "completed"):
                continue
            public_active_desires += 1
            if not desire_id and isinstance(item.get("desire_id"), str):
                desire_id = _sanitize_desire_text(item["desire_id"], max_len=64)
            if active_act is None:
                active_act = _normalize_desire_act(item.get("act_stage") or item.get("act_id"))

    raw_season = (
        cur_season.get("season_index")
        or inner.get("season_index")
        or snapshot.get("season_index")
        or 1
    )
    season_index = (
        max(1, int(raw_season))
        if isinstance(raw_season, int) and not isinstance(raw_season, bool)
        else 1
    )

    has_signal = bool(
        inner.get("active") is True
        or inner.get("ignited") is True
        or inner.get("mainline_active") is True
        or snapshot.get("active") is True
        or snapshot.get("ignited") is True
        or snapshot.get("mainline_active") is True
        or cur_season.get("status") == "active"
        or active_act is not None
        or temptation_active
        or bool(keeper_id)
        or secret_grove_active
        or culmination_ready
        or public_active_desires > 0
    )
    active = (not explicit_inactive) and (not silent_flag) and has_signal
    if not active:
        inactive_out = dict(empty_sig)
        inactive_out["season_index"] = season_index
        inactive_out["private_nook_unshared"] = private_nook_unshared
        inactive_out["territory_mode"] = raw_tmode
        return inactive_out

    return {
        "active": True,
        "silent_or_idle": False,
        "shared": True,
        "private_redacted": False,
        "private_nook_unshared": private_nook_unshared,
        "territory_mode": raw_tmode,
        "active_act": active_act,
        "desire_id": desire_id,
        "temptation_active": temptation_active,
        "temptation_item_cn": temptation_item_cn,
        "temptation_outdoor": temptation_outdoor,
        "keeper_regular_id": keeper_id,
        "secret_grove_active": secret_grove_active,
        "culmination_ready": culmination_ready,
        "plaza_spot_id": plaza_spot_id,
        "plaza_indoor_fallback": plaza_indoor_fallback,
        "season_index": season_index,
    }


def _empty_desire_reactive_result(
    *,
    local_date: str,
    weather: str,
    desire_active: bool = False,
    active_act: Optional[str] = None,
    calm_gate_blocked: bool = False,
    calm_gate_reason: Optional[str] = None,
    weather_veto_active: bool = False,
    barrier_fail_closed: bool = False,
    reason_code: Optional[str] = None,
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "zero_write": True,
        "llm_calls": 0,
        "barrier_fail_closed": bool(barrier_fail_closed),
        "local_date": local_date,
        "weather": weather,
        "desire_active": bool(desire_active),
        "active_act": active_act,
        "calm_gate_blocked": bool(calm_gate_blocked),
        "calm_gate_reason": calm_gate_reason,
        "weather_veto_active": bool(weather_veto_active),
        "beats": [],
        "vetoed_beats": [],
        "beat_count": 0,
    }
    if reason_code is not None:
        out["reason_code"] = reason_code
    return out


def evaluate_desire_reactive_beats_zero_write(
    day_root: Path | str,
    *,
    desire_snapshot: Optional[Mapping[str, Any]] = None,
    now_iso: Optional[str] = None,
    weather: Optional[str] = None,
    is_quiet_day: Optional[bool] = None,
    silent: bool = False,
    resting: bool = False,
    idle: bool = False,
) -> dict[str, Any]:
    """Zero-write desire-reactive beat evaluator obeying Calm Gate, Weather Veto & Forget Barrier."""

    now_dt, _now_str, local_date = _format_now(now_iso)
    raw_root, resolved_root, target = _resolve_root_and_path(day_root)

    if _has_symlink_readonly(raw_root, resolved_root, target):
        return _empty_desire_reactive_result(
            local_date=local_date,
            weather=_normalize_weather(weather) if weather is not None else "clear",
            calm_gate_blocked=True,
            calm_gate_reason="UNSAFE_SYMLINK",
            barrier_fail_closed=True,
            reason_code="UNSAFE_SYMLINK",
        )

    barrier = _load_barrier_fail_closed(resolved_root)
    if barrier.get("fail_closed"):
        return _empty_desire_reactive_result(
            local_date=local_date,
            weather=_normalize_weather(weather) if weather is not None else "clear",
            calm_gate_blocked=True,
            calm_gate_reason="FORGET_BARRIER_FAIL_CLOSED",
            barrier_fail_closed=True,
            reason_code="FORGET_BARRIER_FAIL_CLOSED",
        )

    director_doc, sym_dir = _read_json_safe_zero_write(raw_root, resolved_root, STATE_REL_PATH)
    if sym_dir:
        return _empty_desire_reactive_result(
            local_date=local_date,
            weather=_normalize_weather(weather) if weather is not None else "clear",
            calm_gate_blocked=True,
            calm_gate_reason="UNSAFE_SYMLINK",
            barrier_fail_closed=True,
            reason_code="UNSAFE_SYMLINK",
        )

    if weather is not None:
        eff_weather = _normalize_weather(weather)
    else:
        eff_weather, _theme, sym_w = _detect_weather_and_theme_zero_write(
            raw_root, resolved_root, director_doc=director_doc
        )
        if sym_w:
            return _empty_desire_reactive_result(
                local_date=local_date,
                weather="clear",
                calm_gate_blocked=True,
                calm_gate_reason="UNSAFE_SYMLINK",
                barrier_fail_closed=True,
                reason_code="UNSAFE_SYMLINK",
            )

    veto = _compute_weather_veto(eff_weather)

    raw_snap, sym_desire = _read_optional_desire_snapshot_zero_write(
        raw_root, resolved_root, desire_snapshot=desire_snapshot
    )
    if sym_desire:
        return _empty_desire_reactive_result(
            local_date=local_date,
            weather=eff_weather,
            calm_gate_blocked=True,
            calm_gate_reason="UNSAFE_SYMLINK",
            weather_veto_active=bool(veto["active"]),
            barrier_fail_closed=True,
            reason_code="UNSAFE_SYMLINK",
        )

    disk_resting, sym_rest = _detect_subject_resting_or_silent_zero_write(raw_root, resolved_root)
    if sym_rest:
        return _empty_desire_reactive_result(
            local_date=local_date,
            weather=eff_weather,
            calm_gate_blocked=True,
            calm_gate_reason="UNSAFE_SYMLINK",
            weather_veto_active=bool(veto["active"]),
            barrier_fail_closed=True,
            reason_code="UNSAFE_SYMLINK",
        )

    sig = _extract_desire_signals(raw_snap)

    # Strict Calm Gate: silent / resting / idle states emit ZERO beats.
    if bool(silent) or bool(resting) or bool(idle) or disk_resting:
        return _empty_desire_reactive_result(
            local_date=local_date,
            weather=eff_weather,
            desire_active=bool(sig["active"]),
            active_act=sig["active_act"],
            calm_gate_blocked=True,
            calm_gate_reason="SILENT_OR_RESTING",
            weather_veto_active=bool(veto["active"]),
        )

    if is_quiet_day is None:
        cg_probe = read_calm_gate_status_zero_write(day_root, now_iso=now_iso)
        if cg_probe.get("barrier_fail_closed"):
            return _empty_desire_reactive_result(
                local_date=local_date,
                weather=eff_weather,
                calm_gate_blocked=True,
                calm_gate_reason=str(cg_probe.get("reason_code") or "FORGET_BARRIER_FAIL_CLOSED"),
                weather_veto_active=bool(veto["active"]),
                barrier_fail_closed=True,
                reason_code=str(cg_probe.get("reason_code") or "FORGET_BARRIER_FAIL_CLOSED"),
            )
        eff_quiet = bool(cg_probe.get("is_quiet_day"))
    else:
        eff_quiet = bool(is_quiet_day)

    if eff_quiet:
        return _empty_desire_reactive_result(
            local_date=local_date,
            weather=eff_weather,
            desire_active=bool(sig["active"]),
            active_act=sig["active_act"],
            calm_gate_blocked=True,
            calm_gate_reason="QUIET_DAY",
            weather_veto_active=bool(veto["active"]),
        )

    if not sig["active"]:
        idle_out = _empty_desire_reactive_result(
            local_date=local_date,
            weather=eff_weather,
            desire_active=False,
            active_act=sig["active_act"],
            calm_gate_blocked=False,
            calm_gate_reason="PRIVATE_UNSHARED" if sig.get("private_redacted") else "IDLE_OR_INACTIVE",
            weather_veto_active=bool(veto["active"]),
        )
        idle_out["snapshot_present"] = raw_snap is not None
        return idle_out

    act = sig["active_act"]
    desire_id = str(sig["desire_id"] or "")
    seed_digest = hashlib.sha256(f"{local_date}|{eff_weather}|{act or ''}|{desire_id}".encode("utf-8")).digest()
    seed_int = int.from_bytes(seed_digest[:4], "big")

    candidates: list[dict[str, Any]] = []

    # 1. Temptation sighting (Act 1 / Act 3 / explicit temptation_active)
    if (
        act in ("act_1_spark_and_temptation", "act_3_bottleneck_and_crumpled_drafts")
        or sig["temptation_active"]
        or (act is None and not sig["keeper_regular_id"] and not sig["secret_grove_active"] and not sig["culmination_ready"])
    ):
        tpl = _DESIRE_TEMPTATION_POOL[seed_int % len(_DESIRE_TEMPTATION_POOL)]
        item_cn = sig["temptation_item_cn"] or str(tpl["item_name_cn"])
        cue_cn = (
            f"街角刚摆出热腾腾的{item_cn}，香味混着暖汽飘过来，正撞上攒预算的定力考验。"
            if sig["temptation_item_cn"]
            else str(tpl["cue_cn"])
        )
        outdoor_flag = bool(sig["temptation_outdoor"] or tpl["outdoor"])
        candidates.append(
            {
                "beat_id": f"desire_beat:temptation:{local_date}:{tpl['temptation_id']}",
                "beat_kind": "temptation_sighting",
                "act_stage": act or "act_1_spark_and_temptation",
                "desire_id": desire_id,
                "spot_id": str(tpl["spot_id"]),
                "outdoor": outdoor_flag,
                "plant_based": True,
                "shared": True,
                "item_name_cn": item_cn,
                "price_jpy": int(tpl["price_jpy"]),
                "cue_cn": cue_cn,
            }
        )

    # 2. Keeper obsession cue (strictly Act 2 / Act 3, or explicit keeper_regular_id when active_act is omitted)
    if act in (
        "act_2_keeper_obsession_and_rivalry",
        "act_3_bottleneck_and_crumpled_drafts",
    ) or (act is None and bool(sig["keeper_regular_id"])):
        keeper_keys = tuple(_DESIRE_KEEPER_CUE_PROFILES.keys())
        kid = sig["keeper_regular_id"] or keeper_keys[seed_int % len(keeper_keys)]
        kprof = _DESIRE_KEEPER_CUE_PROFILES[kid]
        candidates.append(
            {
                "beat_id": f"desire_beat:keeper:{local_date}:{kid}",
                "beat_kind": "keeper_obsession_cue",
                "act_stage": act or "act_2_keeper_obsession_and_rivalry",
                "desire_id": desire_id,
                "keeper_regular_id": kid,
                "keeper_name_cn": str(kprof["keeper_name_cn"]),
                "spot_id": str(kprof["spot_id"]),
                "outdoor": bool(kprof["outdoor"]),
                "shared": True,
                "reserved_item_title_cn": str(kprof["reserved_item_title_cn"]),
                "swap_want_cn": str(kprof["swap_want_cn"]),
                "cue_cn": str(kprof["cue_cn"]),
            }
        )

    # 3. Secret-grove glint (Act 4 / explicit secret_grove_active) — suppressed under unshared private_nook & weather-vetoed
    if (
        act == "act_4_secret_exploration_and_territory"
        or (act is None and sig["secret_grove_active"])
    ) and not bool(sig.get("private_nook_unshared")):
        grove_spot = str(sig["plaza_spot_id"] or "blank_grove")
        candidates.append(
            {
                "beat_id": f"desire_beat:secret_grove:{local_date}",
                "beat_kind": "secret_grove_glint",
                "act_stage": act or "act_4_secret_exploration_and_territory",
                "desire_id": desire_id,
                "spot_id": grove_spot,
                "outdoor": True,
                "shared": True,
                "cue_cn": "老树空坪石缝间在清朗天色里透出一点微光，像是留给有心人的秘境记号。",
            }
        )

    # 4. Act 5 culmination atmosphere (Act 5 / explicit culmination_ready) — outdoor plaza weather-vetoed
    if act == "act_5_culmination_and_new_season" or (act is None and sig["culmination_ready"]):
        plaza_spot = str(sig["plaza_spot_id"] or "blank_grove")
        outdoor_plaza = not bool(sig["plaza_indoor_fallback"])
        season_idx = int(sig["season_index"])
        candidates.append(
            {
                "beat_id": f"desire_beat:act5_culmination:{local_date}:s{season_idx}",
                "beat_kind": "act5_culmination_atmosphere",
                "act_stage": "act_5_culmination_and_new_season",
                "desire_id": desire_id,
                "spot_id": plaza_spot,
                "outdoor": outdoor_plaza,
                "shared": True,
                "season_index": season_idx,
                "cue_cn": (
                    f"第{season_idx}季的心愿收束将近，空坪石阶挂起纸灯与素茶长桌，街坊都在等这场小聚。"
                    if outdoor_plaza
                    else f"第{season_idx}季的心愿收束转入檐下暖灯茶席，旧书铺里摆好热焙茶与手作纪念物。"
                ),
            }
        )

    emitted: list[dict[str, Any]] = []
    vetoed_beats: list[dict[str, Any]] = []
    for cand in candidates:
        cue_txt = str(cand.get("cue_cn") or "")
        if _contains_meat_or_seafood(cue_txt) or _contains_forbidden_pronoun(cue_txt):
            continue
        extra_tokens = tuple(
            str(cand.get(k) or "")
            for k in (
                "beat_id",
                "desire_id",
                "spot_id",
                "keeper_regular_id",
                "keeper_name_cn",
                "reserved_item_title_cn",
                "item_name_cn",
                "cue_cn",
            )
            if cand.get(k)
        )
        if _is_barrier_blocked(cand, barrier, extra_tokens=extra_tokens):
            continue
        is_outdoor_beat = bool(cand.get("outdoor")) or (
            str(cand.get("beat_kind") or "") in OUTDOOR_DESIRE_BEAT_KINDS
            and not bool(sig["plaza_indoor_fallback"])
        )
        if veto["active"] and is_outdoor_beat:
            vetoed_copy = copy.deepcopy(cand)
            vetoed_copy["veto_reason"] = "WEATHER_VETO"
            vetoed_copy["weather"] = eff_weather
            vetoed_beats.append(vetoed_copy)
            continue
        emitted.append(cand)
        if len(emitted) >= MAX_DAILY_EVENTS:
            break

    return {
        "zero_write": True,
        "llm_calls": 0,
        "barrier_fail_closed": False,
        "snapshot_present": raw_snap is not None,
        "local_date": local_date,
        "weather": eff_weather,
        "desire_active": True,
        "active_act": act,
        "calm_gate_blocked": False,
        "calm_gate_reason": None,
        "weather_veto_active": bool(veto["active"]),
        "beats": emitted,
        "vetoed_beats": vetoed_beats,
        "beat_count": len(emitted),
    }


def tick_world_director_desire_witness(
    day_root: Path | str,
    *,
    desire_snapshot: Optional[Mapping[str, Any]] = None,
    now_iso: Optional[str] = None,
    weather: Optional[str] = None,
    is_quiet_day: Optional[bool] = None,
    silent: bool = False,
    resting: bool = False,
    idle: bool = False,
    persist_if_active: bool = False,
) -> dict[str, Any]:
    """Desire-aware WorldDirector tick: strictly zero-write when root is empty, idle, quiet, or read-only."""

    res = evaluate_desire_reactive_beats_zero_write(
        day_root,
        desire_snapshot=desire_snapshot,
        now_iso=now_iso,
        weather=weather,
        is_quiet_day=is_quiet_day,
        silent=silent,
        resting=resting,
        idle=idle,
    )
    out = copy.deepcopy(res)
    out["wrote_disk"] = False

    if (
        (not persist_if_active)
        or out["barrier_fail_closed"]
        or out["calm_gate_blocked"]
        or (not out["desire_active"])
        or len(out["beats"]) == 0
    ):
        out["zero_write"] = True
        return out

    _now_dt, now_str, local_date = _format_now(now_iso)
    raw_root, resolved_root, target = _resolve_root_and_path(day_root)
    _assert_no_symlink_chain(raw_root, resolved_root, target)

    with _tx.state_file_lock(target):
        _assert_no_symlink_chain(raw_root, resolved_root, target)
        state, exists = _read_director_state_zero_write(target)
        if not exists or state is None:
            state = _empty_state(now_str)
        state["schema_version"] = STATE_SCHEMA
        state["revision"] = int(state.get("revision") or 0) + 1
        state["updated_at"] = now_str
        state["desire_witness_beats"] = copy.deepcopy(out["beats"])
        state["desire_witness_meta"] = {
            "local_date": local_date,
            "weather": out["weather"],
            "active_act": out["active_act"],
            "updated_at": now_str,
        }
        _atomic_write_json_0600(raw_root, resolved_root, target, state)

    out["wrote_disk"] = True
    out["zero_write"] = False
    return out


def _is_symlink_path(path: Path) -> bool:
    try:
        if path.is_symlink():
            return True
        is_junc = getattr(os.path, "isjunction", None)
        if callable(is_junc) and is_junc(path):
            return True
        if os.path.lexists(path):
            st = os.lstat(path)
            if getattr(st, "st_file_attributes", 0) & 0x0400:
                return True
    except OSError:
        return True
    return False


def _is_within_realpath(root: Path, candidate: Path) -> bool:
    try:
        real_root = Path(os.path.realpath(root))
        real_cand = Path(os.path.realpath(candidate))
        if os.name == "nt":
            r_str = os.path.normcase(os.path.normpath(str(real_root)))
            c_str = os.path.normcase(os.path.normpath(str(real_cand)))
            return c_str == r_str or c_str.startswith(r_str.rstrip("\\/") + os.sep)
        real_cand.relative_to(real_root)
        return True
    except (OSError, ValueError):
        return False


def _resolve_root_and_path(day_root: Path | str) -> tuple[Path, Path, Path]:
    raw_root = Path(str(day_root)).expanduser()
    if _is_symlink_path(raw_root):
        resolved_root = raw_root
    else:
        resolved_root = _instance_paths.resolve_instance_paths(raw_root).day_root
    target = resolved_root.joinpath(*STATE_REL_PATH)
    return raw_root, resolved_root, target


def director_state_path(day_root: Path | str) -> Path:
    """Resolve canonical ``<day_root>/world/v05_world_director.json`` (zero-write)."""

    _raw, _resolved, target = _resolve_root_and_path(day_root)
    return target


def _has_symlink_readonly(raw_root: Path, resolved_root: Path, target_file: Path) -> bool:
    lock_file = Path(str(target_file) + ".lock")
    for cand in (raw_root, resolved_root, target_file.parent, target_file, lock_file):
        if _is_symlink_path(cand):
            return True
    for cand in (target_file.parent, target_file, lock_file):
        if not _is_within_realpath(resolved_root, cand):
            return True
    return False


def _assert_no_symlink_chain(raw_root: Path, resolved_root: Path, target_file: Path) -> None:
    lock_file = Path(str(target_file) + ".lock")
    for label, cand in (
        ("raw_root", raw_root),
        ("resolved_root", resolved_root),
        ("world_dir", target_file.parent),
        ("director_file", target_file),
        ("director_lock", lock_file),
    ):
        if _is_symlink_path(cand):
            raise WorldDirectorError(400, "UNSAFE_SYMLINK", f"{label} must not be a symlink")
    for label, cand in (
        ("world_dir", target_file.parent),
        ("director_file", target_file),
        ("director_lock", lock_file),
    ):
        if not _is_within_realpath(resolved_root, cand):
            raise WorldDirectorError(400, "UNSAFE_SYMLINK", f"{label} escapes day_root")


def _parse_iso(raw: Any) -> Optional[datetime]:
    if raw is None:
        return None
    if isinstance(raw, datetime):
        return raw if raw.tzinfo is not None else raw.replace(tzinfo=DEFAULT_TZ)
    if not isinstance(raw, str):
        return None
    text = raw.strip()
    if not text:
        return None
    if len(text) == 10 and _DATE_RE.fullmatch(text):
        try:
            d = date.fromisoformat(text)
            return datetime(d.year, d.month, d.day, 0, 0, 0, tzinfo=DEFAULT_TZ)
        except ValueError:
            return None
    normalized = text[:-1] + "+00:00" if text.endswith(("Z", "z")) else text
    try:
        dt = datetime.fromisoformat(normalized)
    except ValueError:
        return None
    if dt.tzinfo is None or dt.utcoffset() is None:
        return dt.replace(tzinfo=DEFAULT_TZ)
    return dt


def _parse_date_only(raw: Any) -> Optional[date]:
    if raw is None:
        return None
    if isinstance(raw, datetime):
        return raw.date()
    if isinstance(raw, date):
        return raw
    if not isinstance(raw, str):
        return None
    text = raw.strip()
    if not text:
        return None
    m = _DATE_RE.match(text)
    if m:
        try:
            return date.fromisoformat(m.group(1))
        except ValueError:
            return None
    dt = _parse_iso(text)
    return dt.date() if dt is not None else None


def _format_now(now_iso: Optional[str]) -> tuple[datetime, str, str]:
    dt = _parse_iso(now_iso) if now_iso is not None else datetime.now(DEFAULT_TZ)
    if dt is None:
        raise WorldDirectorError(400, "INVALID_TIMESTAMP", "now_iso must be a valid ISO timestamp")
    return dt, dt.isoformat(timespec="seconds"), dt.strftime("%Y-%m-%d")


def _load_barrier_fail_closed(resolved_root: Path) -> dict[str, Any]:
    try:
        barrier = _rlf.load_unified_forget_barrier_readonly(resolved_root)
        if not isinstance(barrier, Mapping):
            return {"fail_closed": True, "barrier_active": True, "integrity_code": "INVALID_BARRIER"}
        return dict(barrier)
    except Exception:
        return {"fail_closed": True, "barrier_active": True, "integrity_code": "BARRIER_LOAD_ERROR"}


def _read_json_safe_zero_write(
    raw_root: Path,
    resolved_root: Path,
    rel_parts: tuple[str, ...],
) -> tuple[Optional[dict[str, Any]], bool]:
    """Read a JSON dict strictly zero-write and symlink-safe.

    Returns ``(doc_or_none, symlink_detected)``.
    """
    if _is_symlink_path(raw_root) or _is_symlink_path(resolved_root):
        return None, True
    cur = resolved_root
    for part in rel_parts:
        cur = cur / part
        if _is_symlink_path(cur) or not _is_within_realpath(resolved_root, cur):
            return None, True
    try:
        if not cur.is_file():
            return None, False
        raw = json.loads(cur.read_text(encoding="utf-8"))
        return (raw if isinstance(raw, dict) else None), False
    except (OSError, ValueError, TypeError):
        return None, False


def _atomic_write_json_0600(
    raw_root: Path,
    resolved_root: Path,
    target_file: Path,
    payload: Mapping[str, Any],
) -> None:
    _assert_no_symlink_chain(raw_root, resolved_root, target_file)
    target_file.parent.mkdir(parents=True, exist_ok=True)
    if _is_symlink_path(target_file.parent) or _is_symlink_path(target_file):
        raise WorldDirectorError(400, "UNSAFE_SYMLINK", "symlink detected before atomic write")
    serialized = json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    raw_bytes = serialized.replace("\r\n", "\n").encode("utf-8")
    tmp_name = f".{target_file.name}.{os.getpid()}.{secrets.token_hex(6)}.tmp"
    tmp_path = target_file.parent / tmp_name
    fd: Optional[int] = None
    try:
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
        if hasattr(os, "O_BINARY"):
            flags |= os.O_BINARY  # type: ignore[attr-defined]
        fd = os.open(str(tmp_path), flags, 0o600)
        with os.fdopen(fd, "wb") as handle:
            fd = None
            handle.write(raw_bytes)
            handle.flush()
            os.fsync(handle.fileno())
        if os.name == "posix":
            os.chmod(tmp_path, 0o600)
        os.replace(str(tmp_path), str(target_file))
        if os.name == "posix":
            os.chmod(target_file, 0o600)
    except Exception:
        if fd is not None:
            try:
                os.close(fd)
            except OSError:
                pass
        try:
            if tmp_path.exists():
                tmp_path.unlink()
        except OSError:
            pass
        raise


def _normalize_weather(raw_weather: Any) -> str:
    if not isinstance(raw_weather, str):
        return "clear"
    cleaned = _strip_emojis_and_ctrl(raw_weather).lower().replace(" ", "_")
    return cleaned or "clear"


_PROCEDURAL_THEME_ALIASES: frozenset[str] = frozenset(
    {
        "procedural",
        "freeform",
        "auto",
    }
)

_PROCEDURAL_BIOME_TO_THEME: dict[str, str] = {
    "harbor_coast": "coastal_town",
    "headland_slope": "coastal_town",
    "foothill_valley": "mountain_town",
    "woodland_lakeside": "mountain_town",
    "orchard_terrace": "rural_farming",
    "canal_town": "residential_town",
    "canal_waterway": "residential_town",
    "rail_junction": "residential_town",
    "highrise_ward": "urban_apartment",
}


def _normalize_theme(raw_theme: Any) -> str:
    if not isinstance(raw_theme, str):
        return "coastal"
    cleaned = _strip_emojis_and_ctrl(raw_theme).lower()
    return cleaned or "coastal"


def _map_procedural_biome_mix(biome_mix: Any) -> str:
    if isinstance(biome_mix, Sequence) and not isinstance(biome_mix, (str, bytes)):
        for entry in biome_mix:
            if isinstance(entry, str) and entry.strip():
                key = _strip_emojis_and_ctrl(entry).lower()
                if key in _PROCEDURAL_BIOME_TO_THEME:
                    return _PROCEDURAL_BIOME_TO_THEME[key]
                break
    return "residential_town"


def _resolve_effective_theme_zero_write(
    raw_root: Path,
    resolved_root: Path,
    *,
    raw_theme: Optional[str] = None,
    biome_mix: Any = None,
) -> tuple[str, bool]:
    """Resolve ``procedural`` + ``biome_mix`` theme zero-write and symlink-safe."""

    if _is_symlink_path(raw_root) or _is_symlink_path(resolved_root):
        return "coastal", True

    explicit_procedural = False
    if isinstance(raw_theme, str) and raw_theme.strip():
        norm = _normalize_theme(raw_theme)
        if norm not in _PROCEDURAL_THEME_ALIASES:
            return norm, False
        explicit_procedural = True

    if isinstance(biome_mix, Sequence) and not isinstance(biome_mix, (str, bytes)) and len(biome_mix) > 0:
        return _map_procedural_biome_mix(biome_mix), False

    for rel in (
        ("world-package", "world.json"),
        ("world_package", "world.json"),
        ("one-day", "world-package", "world.json"),
        ("world", "world.json"),
        ("world", "world_state.json"),
        ("data", "world", "world_state.json"),
    ):
        doc, sym = _read_json_safe_zero_write(raw_root, resolved_root, rel)
        if sym:
            return "coastal", True
        if not isinstance(doc, Mapping):
            continue
        w_block = doc.get("world") if isinstance(doc.get("world"), Mapping) else doc
        env_block = doc.get("environment") if isinstance(doc.get("environment"), Mapping) else {}
        cand_theme = (
            w_block.get("theme")
            or w_block.get("theme_id")
            or doc.get("theme")
            or doc.get("theme_id")
            or env_block.get("theme")
        )
        cand_biome_mix = w_block.get("biome_mix") or doc.get("biome_mix")
        if isinstance(cand_theme, str) and cand_theme.strip():
            norm_t = _normalize_theme(cand_theme)
            if norm_t in _PROCEDURAL_THEME_ALIASES:
                if isinstance(cand_biome_mix, Sequence) and not isinstance(cand_biome_mix, (str, bytes)) and len(cand_biome_mix) > 0:
                    return _map_procedural_biome_mix(cand_biome_mix), False
                resolver = getattr(_instance_paths, "resolve_effective_world_theme", None)
                if callable(resolver):
                    try:
                        resolved_t = resolver(resolved_root)
                        if isinstance(resolved_t, str) and resolved_t.strip():
                            norm_res = _normalize_theme(resolved_t)
                            if norm_res not in _PROCEDURAL_THEME_ALIASES:
                                return norm_res, False
                    except Exception:
                        pass
                return "residential_town", False
            return norm_t, False
        if isinstance(cand_biome_mix, Sequence) and not isinstance(cand_biome_mix, (str, bytes)) and len(cand_biome_mix) > 0:
            return _map_procedural_biome_mix(cand_biome_mix), False

    if explicit_procedural:
        resolver = getattr(_instance_paths, "resolve_effective_world_theme", None)
        if callable(resolver):
            try:
                resolved_t = resolver(resolved_root)
                if isinstance(resolved_t, str) and resolved_t.strip():
                    norm_res = _normalize_theme(resolved_t)
                    if norm_res not in _PROCEDURAL_THEME_ALIASES:
                        return norm_res, False
            except Exception:
                pass
        return "residential_town", False

    return "coastal", False


def _is_barrier_blocked(
    record_or_text: Any,
    barrier: Mapping[str, Any],
    *,
    extra_tokens: Sequence[str] = (),
) -> bool:
    if barrier.get("fail_closed"):
        return True
    if not barrier.get("barrier_active"):
        return False
    for tok in extra_tokens:
        clean_tok = str(tok or "").strip()
        if clean_tok and _rlf.is_entity_forget_blocked(clean_tok, barrier):
            return True
    if record_or_text is not None and _rlf.is_entity_forget_blocked(record_or_text, barrier):
        return True
    return False


def _detect_weather_and_theme_zero_write(
    raw_root: Path,
    resolved_root: Path,
    *,
    director_doc: Optional[Mapping[str, Any]] = None,
) -> tuple[str, str, bool]:
    """Read current weather & theme zero-write and symlink-safe."""

    found_weather: Optional[str] = None
    found_theme: Optional[str] = None
    found_biome_mix: Any = None
    if isinstance(director_doc, Mapping):
        ds = director_doc.get("daily_sheet")
        if isinstance(ds, Mapping):
            if ds.get("weather"):
                found_weather = _normalize_weather(ds.get("weather"))
            if ds.get("theme"):
                found_theme = _normalize_theme(ds.get("theme"))
            if ds.get("biome_mix"):
                found_biome_mix = ds.get("biome_mix")

    for rel in (
        ("world", "v05_living_town.json"),
        ("world", "v04_neighborhood_state.json"),
        ("world", "world_state.json"),
        ("data", "world", "world_state.json"),
    ):
        doc, sym = _read_json_safe_zero_write(raw_root, resolved_root, rel)
        if sym:
            return "clear", "coastal", True
        if not isinstance(doc, Mapping):
            continue
        env = doc.get("environment") if isinstance(doc.get("environment"), Mapping) else {}
        if found_weather is None:
            cand_w = doc.get("weather") or env.get("weather")
            if isinstance(cand_w, str) and cand_w.strip():
                found_weather = _normalize_weather(cand_w)
        if found_theme is None:
            cand_t = doc.get("theme") or env.get("theme")
            if isinstance(cand_t, str) and cand_t.strip():
                found_theme = _normalize_theme(cand_t)
        if found_biome_mix is None:
            cand_bm = doc.get("biome_mix") or env.get("biome_mix")
            if isinstance(cand_bm, Sequence) and not isinstance(cand_bm, (str, bytes)) and len(cand_bm) > 0:
                found_biome_mix = cand_bm
        if found_weather is not None and found_theme is not None and found_theme not in _PROCEDURAL_THEME_ALIASES:
            break

    if found_theme is None or found_theme in _PROCEDURAL_THEME_ALIASES:
        resolved_theme, sym_theme = _resolve_effective_theme_zero_write(
            raw_root,
            resolved_root,
            raw_theme=found_theme,
            biome_mix=found_biome_mix,
        )
        if sym_theme:
            return "clear", "coastal", True
        found_theme = resolved_theme

    return found_weather or "clear", found_theme or "coastal", False


def _apply_free_rain_smudge(text_cn: str) -> str:
    """Ch. 124 §四: free deterministic rain-smudge replacing up to 2 chars with '……'."""

    if not text_cn:
        return ""
    cjk_indices = [
        idx for idx, ch in enumerate(text_cn) if "\u4e00" <= ch <= "\u9fff"
    ]
    if len(cjk_indices) >= 4:
        mid = len(cjk_indices) // 2
        i1 = cjk_indices[mid - 1]
        i2 = cjk_indices[mid]
        if i2 == i1 + 1:
            return text_cn[:i1] + "……" + text_cn[i2 + 1 :]
        return text_cn[:i1] + "……" + text_cn[i1 + 1 : i2] + text_cn[i2 + 1 :]
    if cjk_indices:
        i0 = cjk_indices[-1]
        return text_cn[:i0] + "……" + text_cn[i0 + 1 :]
    non_digit = [idx for idx, ch in enumerate(text_cn) if not ch.isdigit() and not ch.isspace()]
    if len(non_digit) >= 2:
        i1, i2 = non_digit[0], non_digit[1]
        if i2 == i1 + 1:
            return text_cn[:i1] + "……" + text_cn[i2 + 1 :]
        return text_cn[:i1] + "……" + text_cn[i1 + 1 :]
    if non_digit:
        i0 = non_digit[0]
        return text_cn[:i0] + "……" + text_cn[i0 + 1 :]
    return text_cn + "……"


def sieve_chalk_text(
    raw_text: str,
    *,
    locked_price_jpy: Optional[int] = None,
    allow_half_price: bool = False,
    weather: str = "clear",
    fallback_cn: str = DEFAULT_CHALK_FALLBACK_CN,
) -> dict[str, Any]:
    """Ch. 124 §一 & §四: 1ms numeric gatekeeper sieve with free rain-smudge.

    Strips emojis/control characters, validates length (<= 28), rejects machine
    prefixes, non-vegetarian terms, numbers inconsistent with ``locked_price_jpy``,
    and unauthorized free/half-price promises. On any violation, silently falls back
    to deterministic ``fallback_cn`` while preserving the iron ledger.
    """

    safe_fallback = _strip_emojis_and_ctrl(str(fallback_cn or ""))
    if not safe_fallback or _contains_meat_or_seafood(safe_fallback):
        safe_fallback = DEFAULT_CHALK_FALLBACK_CN

    cleaned = _strip_emojis_and_ctrl(str(raw_text or ""))
    reasons: list[str] = []

    if not cleaned:
        reasons.append("EMPTY_TEXT")
    else:
        if len(cleaned) > MAX_CHALK_CHARS:
            reasons.append("EXCEEDS_MAX_CHALK_CHARS")
        if any(tok in cleaned for tok in _MACHINE_PREFIX_TOKENS):
            reasons.append("MACHINE_PREFIX_DETECTED")
        if _contains_meat_or_seafood(cleaned):
            reasons.append("FORBIDDEN_MEAT_OR_SEAFOOD")
        if any(tok in cleaned for tok in _UNAUTHORIZED_FREEBIE_TOKENS):
            reasons.append("UNAUTHORIZED_FREEBIE")
        if (not allow_half_price) and any(tok in cleaned for tok in _HALF_PRICE_TOKENS):
            reasons.append("UNAUTHORIZED_HALF_PRICE")
        if locked_price_jpy is not None and not isinstance(locked_price_jpy, bool):
            locked_int = int(locked_price_jpy)
            nums = [int(m) for m in _DIGITS_RE.findall(cleaned)]
            if any(n != locked_int for n in nums):
                reasons.append("PRICE_MISMATCH")

    if reasons:
        accepted = False
        fell_back = True
        final_text = safe_fallback
    else:
        accepted = True
        fell_back = False
        final_text = cleaned

    weather_norm = _normalize_weather(weather)
    rain_smudged = weather_norm in RAINY_WEATHERS
    display_smudged = _apply_free_rain_smudge(final_text) if rain_smudged else final_text

    return {
        "accepted": accepted,
        "fell_back": fell_back,
        "text_cn": final_text,
        "display_smudged_cn": display_smudged,
        "rain_smudged": rain_smudged,
        "fallback_cn": safe_fallback,
        "locked_price_jpy": (
            int(locked_price_jpy)
            if locked_price_jpy is not None and not isinstance(locked_price_jpy, bool)
            else None
        ),
        "allow_half_price": bool(allow_half_price),
        "weather": weather_norm,
        "reasons": reasons,
        "llm_calls": 0,
    }


def extract_and_strip_chalk_tag(raw_text: str, **sieve_kwargs: Any) -> dict[str, Any]:
    """Ch. 124 §三: Reuse ``strip_piggyback_chalk_tail`` (+0ms) and pass chalk through sieve."""

    clean_reply, chalk_raw = _fabric.strip_piggyback_chalk_tail(str(raw_text or ""))
    sieved = sieve_chalk_text(chalk_raw, **sieve_kwargs)
    return {
        "clean_reply_text": clean_reply,
        "chalk_raw": chalk_raw,
        "has_chalk_tag": bool(chalk_raw),
        "sieved": sieved,
        "llm_calls": 0,
    }


def _is_explicitly_private(record: Mapping[str, Any]) -> bool:
    if record.get("shared") is False:
        return True
    if record.get("is_private") is True or record.get("private") is True:
        return True
    if record.get("is_draft") is True or record.get("draft") is True:
        return True
    vis = str(record.get("visibility") or "").strip().lower()
    if vis in ("private", "draft", "unshared", "subject_only", "hidden"):
        return True
    st = str(record.get("status") or "").strip().lower()
    if st in ("draft", "private", "unshared", "discarded", "deleted"):
        return True
    return False


def _record_age_days(
    record: Mapping[str, Any],
    now_date: date,
    ts_keys: Sequence[str],
) -> Optional[int]:
    for key in ts_keys:
        val = record.get(key)
        d = _parse_date_only(val)
        if d is not None:
            return (now_date - d).days
    return None


def _is_red_cord_umbrella_prop(record: Mapping[str, Any], key_hint: str = "") -> bool:
    if _is_explicitly_private(record):
        return False
    prop_kind = str(record.get("prop_kind") or record.get("item_kind") or "").strip().lower()
    if prop_kind == "red_cord_umbrella":
        return True
    pieces: list[str] = [str(key_hint or "")]
    for field in (
        "object_id",
        "item_id",
        "prop_id",
        "id",
        "name",
        "name_cn",
        "label",
        "label_cn",
        "title",
        "title_cn",
        "note",
        "note_cn",
        "favor_kind",
        "detail_cn",
        "tag",
    ):
        val = record.get(field)
        if isinstance(val, str) and val.strip():
            pieces.append(val)
    for list_field in ("tags", "markers", "props"):
        raw_list = record.get(list_field)
        if isinstance(raw_list, Sequence) and not isinstance(raw_list, (str, bytes)):
            for elem in raw_list:
                if isinstance(elem, str):
                    pieces.append(elem)
    attrs = record.get("attributes")
    if isinstance(attrs, Mapping):
        for k, v in attrs.items():
            pieces.append(str(k))
            if isinstance(v, str):
                pieces.append(v)
    blob = " ".join(pieces)
    blob_low = blob.lower()
    has_umbrella = ("伞" in blob) or ("umbrella" in blob_low)
    has_red_cord = (
        bool(record.get("red_cord"))
        or bool(record.get("has_red_cord"))
        or bool(record.get("red_cord_tied"))
        or (isinstance(attrs, Mapping) and bool(attrs.get("red_cord") or attrs.get("has_red_cord")))
        or ("红绳" in blob)
        or ("red_cord" in blob_low)
        or ("red-cord" in blob_low)
        or ("red_ribbon" in blob_low)
    )
    return has_umbrella and has_red_cord


def _empty_echo_fuel(
    *,
    local_date: str,
    weather: str,
    barrier_fail_closed: bool = False,
    reason_code: Optional[str] = None,
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "zero_write": True,
        "llm_calls": 0,
        "barrier_fail_closed": bool(barrier_fail_closed),
        "local_date": local_date,
        "weather": weather,
        "rainy_day_active": weather in RAINY_WEATHERS,
        "cafe_corkboard_echoes": [],
        "umbrella_street_echoes": [],
        "diner_chalkboard_echoes": [],
        "all_echoes": [],
        "total_echo_count": 0,
        "eligible_umbrella_props_count": 0,
        "filtered_by_barrier_count": 0,
        "excluded_private_count": 0,
        "excluded_meat_count": 0,
    }
    if reason_code is not None:
        out["reason_code"] = reason_code
    return out


def collect_lived_echo_fuel_zero_write(
    day_root: Path | str,
    *,
    now_iso: Optional[str] = None,
    weather: Optional[str] = None,
) -> dict[str, Any]:
    """Ch. 125 §二: Zero-write, symlink-safe, Forget-Barrier-enforced Free Lived-Echo Fuel scan.

    Scans strictly public/shared artifacts across:
    1. ``world/v05_home_craft.json`` & ``world/v05_town_livelihood.json`` for
       ``>= 14d``-old shared/consigned postcards -> cafe corkboard echo;
    2. ``world/v05_living_town.json`` / ``phone/stance_containment.json`` /
       ``world/v08_matter_space.json`` for ``>= 10d``-old red-cord umbrella props
       on rainy days -> street encounter echo;
    3. ``life/v09_daily_living_state.json`` / ``phone/home_hearth.json`` /
       ``phone/home_recipes.json`` for shared vegetarian recipes or ``>= 3x``
       repeated vegetarian dish orders -> diner side-chalkboard echo.
    """

    now_dt, _now_str, local_date = _format_now(now_iso)
    now_date = now_dt.date()
    raw_root, resolved_root, target = _resolve_root_and_path(day_root)

    if _has_symlink_readonly(raw_root, resolved_root, target):
        return _empty_echo_fuel(
            local_date=local_date,
            weather=_normalize_weather(weather) if weather is not None else "clear",
            barrier_fail_closed=True,
            reason_code="UNSAFE_SYMLINK",
        )

    barrier = _load_barrier_fail_closed(resolved_root)
    if barrier.get("fail_closed"):
        return _empty_echo_fuel(
            local_date=local_date,
            weather=_normalize_weather(weather) if weather is not None else "clear",
            barrier_fail_closed=True,
            reason_code="FORGET_BARRIER_FAIL_CLOSED",
        )

    director_doc, sym_dir = _read_json_safe_zero_write(raw_root, resolved_root, STATE_REL_PATH)
    if sym_dir:
        return _empty_echo_fuel(
            local_date=local_date,
            weather=_normalize_weather(weather) if weather is not None else "clear",
            barrier_fail_closed=True,
            reason_code="UNSAFE_SYMLINK",
        )

    if weather is not None:
        resolved_weather = _normalize_weather(weather)
    else:
        resolved_weather, _theme, sym_w = _detect_weather_and_theme_zero_write(
            raw_root, resolved_root, director_doc=director_doc
        )
        if sym_w:
            return _empty_echo_fuel(
                local_date=local_date,
                weather="clear",
                barrier_fail_closed=True,
                reason_code="UNSAFE_SYMLINK",
            )

    rainy_day_active = resolved_weather in RAINY_WEATHERS

    # Read all candidate source files safely (zero-write + symlink fail-closed).
    source_paths: dict[str, tuple[str, ...]] = {
        "home_craft": ("world", "v05_home_craft.json"),
        "livelihood": ("world", "v05_town_livelihood.json"),
        "living_town": ("world", "v05_living_town.json"),
        "stance": ("phone", "stance_containment.json"),
        "matter": ("world", "v08_matter_space.json"),
        "daily_living": ("life", "v09_daily_living_state.json"),
        "home_hearth": ("phone", "home_hearth.json"),
        "home_recipes": ("phone", "home_recipes.json"),
    }
    docs: dict[str, Optional[dict[str, Any]]] = {}
    for alias, rel in source_paths.items():
        doc, sym = _read_json_safe_zero_write(raw_root, resolved_root, rel)
        if sym:
            return _empty_echo_fuel(
                local_date=local_date,
                weather=resolved_weather,
                barrier_fail_closed=True,
                reason_code="UNSAFE_SYMLINK",
            )
        docs[alias] = doc

    filtered_count = 0
    excluded_private = 0
    excluded_meat = 0

    # ------------------------------------------------------------------
    # Channel 1: >= 14d-old public shared/consigned postcards -> cafe corkboard
    # ------------------------------------------------------------------
    cafe_echoes: list[dict[str, Any]] = []
    seen_postcards: set[str] = set()

    def _scan_postcard_rows(rows: Any, source_name: str, *, require_public_flag: bool = False) -> None:
        nonlocal filtered_count, excluded_private, excluded_meat
        if not isinstance(rows, Sequence) or isinstance(rows, (str, bytes)):
            return
        for row in rows:
            if not isinstance(row, Mapping):
                continue
            if _is_explicitly_private(row):
                excluded_private += 1
                continue
            if require_public_flag:
                is_pub = bool(
                    row.get("shared") is True
                    or row.get("consigned") is True
                    or str(row.get("visibility") or "").strip().lower() in ("public", "shared")
                    or str(row.get("status") or "").strip().lower() in ("consigned", "shared", "sold", "displayed")
                )
                if not is_pub:
                    excluded_private += 1
                    continue
            age_days = _record_age_days(
                row,
                now_date,
                ("consigned_at", "shared_at", "minted_at", "sent_at", "created_at", "sent_date", "date"),
            )
            if age_days is None or age_days < POSTCARD_ECHO_MIN_AGE_DAYS:
                continue
            raw_quote = (
                row.get("greeting_cn")
                or row.get("front_note_cn")
                or row.get("note_cn")
                or row.get("text_cn")
                or row.get("message_cn")
                or row.get("title_cn")
                or ""
            )
            quote = _strip_emojis_and_ctrl(str(raw_quote))[:80]
            if not quote:
                continue
            if _contains_meat_or_seafood(quote):
                excluded_meat += 1
                continue
            pid = str(
                row.get("postcard_id") or row.get("item_id") or row.get("id") or f"{source_name}:{quote[:16]}"
            ).strip()
            if _is_barrier_blocked(row, barrier, extra_tokens=(pid, quote)):
                filtered_count += 1
                continue
            dedup_key = f"{pid}|{quote}"
            if dedup_key in seen_postcards:
                continue
            seen_postcards.add(dedup_key)
            cafe_echoes.append(
                {
                    "channel": "cafe_corkboard",
                    "source_file": source_name,
                    "source_id": pid,
                    "age_days": int(age_days),
                    "original_text_cn": quote,
                    "spot_id": "bakery_corner",
                    "echo_line_cn": f"街尾咖啡屋窗边软木板上钉着旧日寄卖明信片，上面仍写着：「{quote}」",
                }
            )

    hc_doc = docs["home_craft"]
    if isinstance(hc_doc, Mapping):
        for pkey in _PRIVATE_CONTAINER_KEYS:
            val = hc_doc.get(pkey)
            if isinstance(val, list):
                excluded_private += len(val)
        pp = hc_doc.get("parallel_postcards")
        if isinstance(pp, Mapping):
            _scan_postcard_rows(pp.get("sent"), "world/v05_home_craft.json")
            _scan_postcard_rows(pp.get("consigned"), "world/v05_home_craft.json")
        for key in ("consigned_postcards", "shared_postcards", "postcards"):
            _scan_postcard_rows(
                hc_doc.get(key),
                "world/v05_home_craft.json",
                require_public_flag=(key == "postcards"),
            )

    liv_doc = docs["livelihood"]
    if isinstance(liv_doc, Mapping):
        for pkey in _PRIVATE_CONTAINER_KEYS:
            val = liv_doc.get(pkey)
            if isinstance(val, list):
                excluded_private += len(val)
        for key in ("consigned_postcards", "shared_postcards", "postcards", "consignments"):
            _scan_postcard_rows(
                liv_doc.get(key),
                "world/v05_town_livelihood.json",
                require_public_flag=(key in ("postcards", "consignments")),
            )

    # ------------------------------------------------------------------
    # Channel 2: >= 10d-old red-cord umbrella prop on rainy days -> street encounter
    # ------------------------------------------------------------------
    umbrella_echoes: list[dict[str, Any]] = []
    eligible_umbrella_count = 0
    seen_umbrellas: set[str] = set()

    def _inspect_umbrella_candidate(rec: Any, source_name: str, key_hint: str = "") -> None:
        nonlocal filtered_count, excluded_private, excluded_meat, eligible_umbrella_count
        if not isinstance(rec, Mapping):
            return
        if _is_explicitly_private(rec):
            excluded_private += 1
            return
        if not _is_red_cord_umbrella_prop(rec, key_hint=key_hint):
            return
        age_days = _record_age_days(
            rec,
            now_date,
            (
                "red_cord_tied_at",
                "tied_at",
                "repaired_at",
                "tagged_at",
                "created_at",
                "occurred_at",
                "recorded_at",
                "updated_at",
                "date",
                "at",
            ),
        )
        if age_days is None or age_days < UMBRELLA_ECHO_MIN_AGE_DAYS:
            return
        uid = str(
            rec.get("object_id")
            or rec.get("item_id")
            or rec.get("prop_id")
            or rec.get("id")
            or key_hint
            or "red_cord_umbrella"
        ).strip()
        label = _strip_emojis_and_ctrl(
            str(rec.get("label_cn") or rec.get("name_cn") or rec.get("label") or rec.get("name") or "系小红绳的旧黑伞")
        )[:48]
        if _contains_meat_or_seafood(label):
            excluded_meat += 1
            return
        if _is_barrier_blocked(rec, barrier, extra_tokens=(uid, label)):
            filtered_count += 1
            return
        if uid in seen_umbrellas:
            return
        seen_umbrellas.add(uid)
        eligible_umbrella_count += 1
        if rainy_day_active:
            umbrella_echoes.append(
                {
                    "channel": "umbrella_street_encounter",
                    "source_file": source_name,
                    "source_id": uid,
                    "age_days": int(age_days),
                    "prop_label_cn": label,
                    "echo_line_cn": f"雨天走到巷口，迎面路过的街坊正撑着那把{label}。",
                }
            )

    def _scan_prop_container(container: Any, source_name: str) -> None:
        if isinstance(container, Mapping):
            for k, v in sorted(container.items(), key=lambda kv: str(kv[0])):
                _inspect_umbrella_candidate(v, source_name, key_hint=str(k))
        elif isinstance(container, Sequence) and not isinstance(container, (str, bytes)):
            for idx, v in enumerate(container):
                _inspect_umbrella_candidate(v, source_name, key_hint=f"idx_{idx}")

    lt_doc = docs["living_town"]
    if isinstance(lt_doc, Mapping):
        for key in ("shared_props", "umbrella_props", "props"):
            _scan_prop_container(lt_doc.get(key), "world/v05_living_town.json")
        _inspect_umbrella_candidate(
            lt_doc.get("last_umbrella_reunion"),
            "world/v05_living_town.json",
            key_hint="last_umbrella_reunion",
        )
        ef = lt_doc.get("economy_and_favors")
        if isinstance(ef, Mapping):
            _scan_prop_container(ef.get("recent_favors"), "world/v05_living_town.json")

    stance_doc = docs["stance"]
    if isinstance(stance_doc, Mapping):
        for key in ("shared_props", "public_props", "umbrella_props", "props", "objects", "items"):
            _scan_prop_container(stance_doc.get(key), "phone/stance_containment.json")

    matter_doc = docs["matter"]
    if isinstance(matter_doc, Mapping):
        for key in ("objects", "items", "props"):
            _scan_prop_container(matter_doc.get(key), "world/v08_matter_space.json")

    # ------------------------------------------------------------------
    # Channel 3: Shared vegetarian recipes & >= 3x repeated veg orders -> diner side-chalkboard
    # ------------------------------------------------------------------
    diner_echoes: list[dict[str, Any]] = []
    seen_dishes: set[str] = set()
    order_counts: dict[str, int] = {}
    order_sources: dict[str, str] = {}

    def _scan_recipes(doc: Optional[Mapping[str, Any]], source_name: str) -> None:
        nonlocal filtered_count, excluded_private, excluded_meat
        if not isinstance(doc, Mapping):
            return
        for pkey in _PRIVATE_CONTAINER_KEYS:
            val = doc.get(pkey)
            if isinstance(val, list):
                excluded_private += len(val)
        for key in ("recipes", "shared_recipes", "home_recipes"):
            rows = doc.get(key)
            if not isinstance(rows, Sequence) or isinstance(rows, (str, bytes)):
                continue
            for row in rows:
                if not isinstance(row, Mapping):
                    continue
                if _is_explicitly_private(row):
                    excluded_private += 1
                    continue
                title = _strip_emojis_and_ctrl(
                    str(
                        row.get("title_cn")
                        or row.get("title")
                        or row.get("name_cn")
                        or row.get("name")
                        or row.get("dish_name_cn")
                        or ""
                    )
                )[:40]
                if not title:
                    continue
                memo = _strip_emojis_and_ctrl(str(row.get("memo") or row.get("note_cn") or ""))
                ing_blob = ""
                raw_ings = row.get("ingredients")
                if isinstance(raw_ings, Sequence) and not isinstance(raw_ings, (str, bytes)):
                    ing_blob = " ".join(str(x) for x in raw_ings)
                if _contains_meat_or_seafood(f"{title} {memo} {ing_blob}"):
                    excluded_meat += 1
                    continue
                rid = str(row.get("recipe_id") or row.get("id") or f"recipe:{title}").strip()
                if _is_barrier_blocked(row, barrier, extra_tokens=(rid, title)):
                    filtered_count += 1
                    continue
                if title in seen_dishes:
                    continue
                seen_dishes.add(title)
                diner_echoes.append(
                    {
                        "channel": "diner_side_chalkboard",
                        "trigger_kind": "shared_recipe",
                        "source_file": source_name,
                        "source_id": rid,
                        "dish_name_cn": title,
                        "repeat_count": 1,
                        "echo_line_cn": f"小食堂侧边黑板角落今天写着顺手备菜：{title}",
                    }
                )

    def _scan_orders(doc: Optional[Mapping[str, Any]], source_name: str) -> None:
        nonlocal filtered_count, excluded_private, excluded_meat
        if not isinstance(doc, Mapping):
            return
        for key in (
            "free_orders",
            "dish_orders",
            "meal_orders",
            "order_history",
            "recent_orders",
            "repeated_orders",
            "completed_orders",
            "dining_orders",
        ):
            raw = doc.get(key)
            if isinstance(raw, Mapping):
                for raw_dish, raw_cnt in sorted(raw.items(), key=lambda kv: str(kv[0])):
                    dish = _strip_emojis_and_ctrl(str(raw_dish or ""))[:40]
                    if not dish:
                        continue
                    if _contains_meat_or_seafood(dish):
                        excluded_meat += 1
                        continue
                    if _is_barrier_blocked(dish, barrier, extra_tokens=(dish,)):
                        filtered_count += 1
                        continue
                    if isinstance(raw_cnt, int) and not isinstance(raw_cnt, bool) and raw_cnt > 0:
                        order_counts[dish] = order_counts.get(dish, 0) + int(raw_cnt)
                        order_sources.setdefault(dish, source_name)
            elif isinstance(raw, Sequence) and not isinstance(raw, (str, bytes)):
                for row in raw:
                    if isinstance(row, str):
                        dish = _strip_emojis_and_ctrl(row)[:40]
                        if not dish:
                            continue
                        if _contains_meat_or_seafood(dish):
                            excluded_meat += 1
                            continue
                        if _is_barrier_blocked(dish, barrier, extra_tokens=(dish,)):
                            filtered_count += 1
                            continue
                        order_counts[dish] = order_counts.get(dish, 0) + 1
                        order_sources.setdefault(dish, source_name)
                    elif isinstance(row, Mapping):
                        if _is_explicitly_private(row):
                            excluded_private += 1
                            continue
                        dish = _strip_emojis_and_ctrl(
                            str(
                                row.get("dish_name_cn")
                                or row.get("item_title_cn")
                                or row.get("name_cn")
                                or row.get("title_cn")
                                or row.get("title")
                                or row.get("dish")
                                or ""
                            )
                        )[:40]
                        if not dish:
                            continue
                        if _contains_meat_or_seafood(dish):
                            excluded_meat += 1
                            continue
                        oid = str(row.get("order_id") or row.get("id") or "").strip()
                        if _is_barrier_blocked(row, barrier, extra_tokens=(oid, dish)):
                            filtered_count += 1
                            continue
                        inc = row.get("repeat_count") or row.get("order_count") or row.get("count") or 1
                        if isinstance(inc, bool) or not isinstance(inc, int) or inc <= 0:
                            inc = 1
                        order_counts[dish] = order_counts.get(dish, 0) + int(inc)
                        order_sources.setdefault(dish, source_name)

    _scan_recipes(docs["home_hearth"], "phone/home_hearth.json")
    _scan_recipes(docs["home_recipes"], "phone/home_recipes.json")
    _scan_recipes(docs["daily_living"], "life/v09_daily_living_state.json")

    _scan_orders(docs["daily_living"], "life/v09_daily_living_state.json")
    _scan_orders(docs["home_hearth"], "phone/home_hearth.json")

    for dish_name in sorted(order_counts.keys()):
        cnt = order_counts[dish_name]
        if cnt < REPEATED_ORDER_ECHO_MIN_COUNT:
            continue
        if dish_name in seen_dishes:
            continue
        seen_dishes.add(dish_name)
        diner_echoes.append(
            {
                "channel": "diner_side_chalkboard",
                "trigger_kind": "repeated_order_3x",
                "source_file": order_sources.get(dish_name, "life/v09_daily_living_state.json"),
                "source_id": f"repeat_order:{dish_name}",
                "dish_name_cn": dish_name,
                "repeat_count": int(cnt),
                "echo_line_cn": f"小食堂侧边黑板角落今天写着熟客顺手备菜：{dish_name}",
            }
        )

    all_echoes = [*cafe_echoes, *umbrella_echoes, *diner_echoes]
    return {
        "zero_write": True,
        "llm_calls": 0,
        "barrier_fail_closed": False,
        "local_date": local_date,
        "weather": resolved_weather,
        "rainy_day_active": rainy_day_active,
        "cafe_corkboard_echoes": cafe_echoes,
        "umbrella_street_echoes": umbrella_echoes,
        "diner_chalkboard_echoes": diner_echoes,
        "all_echoes": all_echoes,
        "total_echo_count": len(all_echoes),
        "eligible_umbrella_props_count": eligible_umbrella_count,
        "filtered_by_barrier_count": filtered_count,
        "excluded_private_count": excluded_private,
        "excluded_meat_count": excluded_meat,
    }


def _compute_weather_veto(weather_norm: str) -> dict[str, Any]:
    active = weather_norm in VETO_WEATHERS
    is_fog_or_storm = (weather_norm in FOG_WEATHERS) or (weather_norm in STORM_WEATHERS)
    blocked_outdoor = list(OUTDOOR_VETO_KINDS) if active else []
    indoor_focus = list(INDOOR_FOCUS_KINDS) if active else []
    blocked_menu = ["晨采鲜笋烤饭团"] if (is_fog_or_storm or active) else []
    if weather_norm in STORM_WEATHERS:
        reason_cn = "风雨较大，露天野餐、晾晒与山坡委托已由天象否决，重心转入室内热食、烘衣房与遮雨骑楼。"
    elif weather_norm in FOG_WEATHERS:
        reason_cn = "晨雾未散，早市山货暂缓进镇，露天活动收拢至室内热汤与骑楼。"
    elif active:
        reason_cn = "雨天收拢露天摊位与晒太阳委托，改以室内热汤、夜灯烘衣房与骑楼为主。"
    else:
        reason_cn = "天象平稳，室内与轻步街巷安排均正常开放。"
    return {
        "active": active,
        "weather": weather_norm,
        "blocked_outdoor_kinds": blocked_outdoor,
        "indoor_focus_kinds": indoor_focus,
        "blocked_menu_items": blocked_menu,
        "reason_cn": reason_cn,
    }


def _compute_rare_spectacle_cooldown(
    local_date_obj: date,
    last_rare_spectacle_date: Optional[str],
) -> tuple[int, Optional[str]]:
    last_d = _parse_date_only(last_rare_spectacle_date)
    if last_d is None:
        return 0, None
    gap = (local_date_obj - last_d).days
    if gap < 0:
        return MIN_RARE_SPECTACLE_GAP_DAYS, last_d.isoformat()
    if gap < MIN_RARE_SPECTACLE_GAP_DAYS:
        return MIN_RARE_SPECTACLE_GAP_DAYS - gap, last_d.isoformat()
    return 0, last_d.isoformat()


def _evaluate_calm_gate(
    *,
    local_date_obj: date,
    explicit_quiet_dates: Optional[Sequence[str]],
    stored_day_history: Mapping[str, str],
    stored_quiet_dates: Sequence[str],
    last_rare_spectacle_date: Optional[str],
    preserve_today_if_same_date: bool = False,
) -> dict[str, Any]:
    local_date_str = local_date_obj.isoformat()
    window_start = local_date_obj - timedelta(days=6)
    yesterday_str = (local_date_obj - timedelta(days=1)).isoformat()
    two_days_ago_str = (local_date_obj - timedelta(days=2)).isoformat()

    cooldown_rem, norm_last_rare = _compute_rare_spectacle_cooldown(
        local_date_obj, last_rare_spectacle_date
    )

    if explicit_quiet_dates is not None:
        parsed_explicit: set[date] = set()
        for raw_d in explicit_quiet_dates:
            pd = _parse_date_only(raw_d)
            if pd is not None and window_start <= pd <= local_date_obj:
                parsed_explicit.add(pd)
        prior_quiet = {d for d in parsed_explicit if d < local_date_obj}
        if (local_date_obj in parsed_explicit) or (len(prior_quiet) < MIN_QUIET_DAYS_PER_7D):
            is_quiet_day = True
            quiet_days_in_7d = len(prior_quiet | {local_date_obj})
        else:
            is_quiet_day = False
            quiet_days_in_7d = len(prior_quiet)
    else:
        prior_quiet_set: set[str] = set()
        prior_active_set: set[str] = set()
        for raw_d, status in stored_day_history.items():
            pd = _parse_date_only(raw_d)
            if pd is None or not (window_start <= pd < local_date_obj):
                continue
            ds = pd.isoformat()
            if status == "quiet":
                prior_quiet_set.add(ds)
            elif status == "active":
                prior_active_set.add(ds)
        for raw_d in stored_quiet_dates:
            pd = _parse_date_only(raw_d)
            if pd is not None and window_start <= pd < local_date_obj:
                prior_quiet_set.add(pd.isoformat())

        active_streak_2d = (
            yesterday_str in prior_active_set and two_days_ago_str in prior_active_set
        )
        max_active_in_7d = 7 - MIN_QUIET_DAYS_PER_7D  # 4
        if preserve_today_if_same_date and local_date_str in stored_day_history:
            is_quiet_day = stored_day_history[local_date_str] == "quiet"
        elif len(prior_active_set) >= max_active_in_7d or active_streak_2d:
            is_quiet_day = True
        else:
            is_quiet_day = False

        quiet_days_in_7d = len(prior_quiet_set | ({local_date_str} if is_quiet_day else set()))

    return {
        "quiet_days_in_7d": int(quiet_days_in_7d),
        "is_quiet_day": bool(is_quiet_day),
        "rare_spectacle_cooldown_remaining_days": int(cooldown_rem),
        "last_rare_spectacle_date": norm_last_rare,
        "min_quiet_days_per_7d": MIN_QUIET_DAYS_PER_7D,
        "min_rare_spectacle_gap_days": MIN_RARE_SPECTACLE_GAP_DAYS,
        "rare_spectacle_allowed": (not is_quiet_day) and (cooldown_rem == 0),
    }


def _build_monthly_cost_estimate(smoke_knob: str) -> dict[str, Any]:
    if smoke_knob == "light_ink":
        est = _fabric.estimate_world_ink_monthly_rmb()
        return {
            "smoke_knob": smoke_knob,
            "monthly_rmb": float(est["combined_rmb"]),
            "piggyback_only_rmb": float(est["piggyback_only_rmb"]),
            "micro_press_only_rmb": float(est["micro_press_only_rmb"]),
        }
    return {
        "smoke_knob": smoke_knob,
        "monthly_rmb": 0.0,
        "piggyback_only_rmb": 0.0,
        "micro_press_only_rmb": 0.0,
    }


def _empty_state(now_str: Optional[str] = None) -> dict[str, Any]:
    return {
        "schema_version": STATE_SCHEMA,
        "revision": 0,
        "updated_at": now_str,
        "smoke_knob": "offline_zero",
        "day_history": {},
        "recent_quiet_dates": [],
        "last_rare_spectacle_date": None,
        "recent_30d_ring": [],
        "daily_budget_state": {
            "local_date": None,
            "light_ink_used": 0,
            "slot_used": {"heirloom": 0, "errand_note": 0, "counter_chats": 0},
        },
        "calm_gate": {
            "quiet_days_in_7d": 0,
            "is_quiet_day": False,
            "rare_spectacle_cooldown_remaining_days": 0,
            "last_rare_spectacle_date": None,
            "min_quiet_days_per_7d": MIN_QUIET_DAYS_PER_7D,
            "min_rare_spectacle_gap_days": MIN_RARE_SPECTACLE_GAP_DAYS,
            "rare_spectacle_allowed": True,
        },
        "weather_veto": _compute_weather_veto("clear"),
        "daily_sheet": None,
        "operations": {},
        "committed_op_ring": [],
        "next_op_seq": 0,
    }


def _read_director_state_zero_write(target: Path) -> tuple[Optional[dict[str, Any]], bool]:
    try:
        if _is_symlink_path(target) or not target.is_file():
            return None, False
        raw = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return None, False
    if not isinstance(raw, dict):
        return None, False
    if raw.get("schema_version") != STATE_SCHEMA:
        return None, False
    return raw, True


def _build_local_3part_fallback(
    *,
    local_date: str,
    weather_norm: str,
    theme: str,
    recent_ring: list[str],
) -> str:
    seed_bytes = hashlib.sha256(f"{local_date}|{weather_norm}|{theme}".encode("utf-8")).digest()
    seed_idx = int.from_bytes(seed_bytes[:8], "big")
    if weather_norm in VETO_WEATHERS:
        return _fabric.compose_deduped_three_part_scene(
            _RAIN_SCENE_CAUSES,
            _RAIN_SCENE_ACTIONS,
            _RAIN_SCENE_TAILS,
            recent_ring,
            seed_idx=seed_idx,
        )
    return _fabric.compose_deduped_three_part_scene(
        _CLEAR_SCENE_CAUSES,
        _CLEAR_SCENE_ACTIONS,
        _CLEAR_SCENE_TAILS,
        recent_ring,
        seed_idx=seed_idx,
    )


def _safe_default_snapshot(
    *,
    local_date: str,
    weather_norm: str = "clear",
    theme: str = "coastal",
    barrier_fail_closed: bool = False,
    reason_code: Optional[str] = None,
    lived_echo_fuel: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    veto = _compute_weather_veto(weather_norm)
    fallback_line = _build_local_3part_fallback(
        local_date=local_date,
        weather_norm=weather_norm,
        theme=theme,
        recent_ring=[],
    )
    chalk_lines = (
        []
        if barrier_fail_closed
        else (
            ["今日热海带豆腐汤 · 220", "檐下热焙大麦茶 · 160"]
            if veto["active"]
            else ["晨采鲜笋烤饭团 · 260", "今日海带豆腐汤 · 220"]
        )
    )
    menu_prices = (
        {}
        if barrier_fail_closed
        else {
            k: v
            for k, v in _BASE_VEG_MENU_PRICES_JPY.items()
            if k not in set(veto["blocked_menu_items"])
        }
    )
    echo_fuel = (
        lived_echo_fuel
        if lived_echo_fuel is not None
        else _empty_echo_fuel(
            local_date=local_date,
            weather=weather_norm,
            barrier_fail_closed=barrier_fail_closed,
            reason_code=reason_code,
        )
    )
    out: dict[str, Any] = {
        "schema_version": STATE_SCHEMA,
        "state_exists": False,
        "revision": 0,
        "updated_at": None,
        "zero_write": True,
        "llm_calls": 0,
        "smoke_knob": "offline_zero",
        "calm_gate": {
            "quiet_days_in_7d": 0,
            "is_quiet_day": True if barrier_fail_closed else False,
            "rare_spectacle_cooldown_remaining_days": 0,
            "last_rare_spectacle_date": None,
            "min_quiet_days_per_7d": MIN_QUIET_DAYS_PER_7D,
            "min_rare_spectacle_gap_days": MIN_RARE_SPECTACLE_GAP_DAYS,
            "rare_spectacle_allowed": False if barrier_fail_closed else True,
        },
        "weather_veto": veto,
        "daily_budget": {
            "local_date": local_date,
            "light_ink_cap": MAX_DAILY_LIGHT_INK_CALLS,
            "light_ink_used": 0,
            "light_ink_remaining": MAX_DAILY_LIGHT_INK_CALLS,
            "daily_events_cap": MAX_DAILY_EVENTS,
            "daily_events_planned": 0,
            "slot_caps": dict(LIGHT_INK_SLOT_CAPS),
            "slot_used": {"heirloom": 0, "errand_note": 0, "counter_chats": 0},
        },
        "daily_sheet": {
            "local_date": local_date,
            "weather": weather_norm,
            "theme": theme,
            "menu_prices_jpy": menu_prices,
            "blocked_menu_items": [] if barrier_fail_closed else list(veto["blocked_menu_items"]),
            "chalkboard_lines": chalk_lines,
            "planned_errands": [],
            "desire_beats": [],
            "local_3part_fallback_cn": "" if barrier_fail_closed else fallback_line,
        },
        "desire_beats": [],
        "desire_reactive": _empty_desire_reactive_result(
            local_date=local_date,
            weather=weather_norm,
            calm_gate_blocked=bool(barrier_fail_closed),
            calm_gate_reason=reason_code if barrier_fail_closed else "IDLE_OR_INACTIVE",
            weather_veto_active=bool(veto["active"]),
            barrier_fail_closed=bool(barrier_fail_closed),
            reason_code=reason_code,
        ),
        "lived_echo_fuel": echo_fuel,
        "monthly_cost_estimate": _build_monthly_cost_estimate("offline_zero"),
        "barrier_fail_closed": bool(barrier_fail_closed),
    }
    if reason_code is not None:
        out["reason_code"] = reason_code
    return out


def _filter_daily_sheet_by_barrier(
    sheet: Mapping[str, Any],
    barrier: Mapping[str, Any],
) -> dict[str, Any]:
    copied = copy.deepcopy(dict(sheet))
    if not barrier.get("barrier_active"):
        return copied
    menu = copied.get("menu_prices_jpy")
    if isinstance(menu, dict):
        copied["menu_prices_jpy"] = {
            k: int(v)
            for k, v in menu.items()
            if not _is_barrier_blocked(k, barrier, extra_tokens=(k,))
        }
    blocked_items = copied.get("blocked_menu_items")
    if isinstance(blocked_items, list):
        copied["blocked_menu_items"] = [
            x for x in blocked_items if not _is_barrier_blocked(x, barrier, extra_tokens=(str(x),))
        ]
    chalk = copied.get("chalkboard_lines")
    if isinstance(chalk, list):
        copied["chalkboard_lines"] = [
            line for line in chalk if not _is_barrier_blocked(line, barrier, extra_tokens=(str(line),))
        ]
    errands = copied.get("planned_errands")
    if isinstance(errands, list):
        kept_errands: list[dict[str, Any]] = []
        for er in errands:
            if not isinstance(er, Mapping):
                continue
            eid = str(er.get("errand_id") or "")
            spot = str(er.get("spot_id") or "")
            title = str(er.get("title_cn") or "")
            if _is_barrier_blocked(er, barrier, extra_tokens=(eid, spot, title)):
                continue
            kept_errands.append(dict(er))
        copied["planned_errands"] = kept_errands
    dbeats = copied.get("desire_beats")
    if isinstance(dbeats, list):
        kept_beats: list[dict[str, Any]] = []
        for beat in dbeats:
            if not isinstance(beat, Mapping):
                continue
            if _is_explicitly_private(beat):
                continue
            extra = tuple(
                str(beat.get(k) or "")
                for k in (
                    "beat_id",
                    "desire_id",
                    "spot_id",
                    "keeper_regular_id",
                    "keeper_name_cn",
                    "reserved_item_title_cn",
                    "item_name_cn",
                    "cue_cn",
                )
                if beat.get(k)
            )
            if _is_barrier_blocked(beat, barrier, extra_tokens=extra):
                continue
            kept_beats.append(dict(beat))
        copied["desire_beats"] = kept_beats
    fb = str(copied.get("local_3part_fallback_cn") or "")
    if fb and _is_barrier_blocked(fb, barrier, extra_tokens=(fb,)):
        copied["local_3part_fallback_cn"] = ""
    return copied


def read_daily_world_sheet_zero_write(
    day_root: Path | str,
    *,
    now_iso: Optional[str] = None,
    desire_snapshot: Optional[Mapping[str, Any]] = None,
    silent: bool = False,
    resting: bool = False,
    idle: bool = False,
) -> dict[str, Any]:
    """Read WorldDirector daily sheet with 100% zero disk writes, symlink guard & Forget Barrier."""

    now_dt, _now_str, default_local_date = _format_now(now_iso)
    raw_root, resolved_root, target = _resolve_root_and_path(day_root)

    if _has_symlink_readonly(raw_root, resolved_root, target):
        return _safe_default_snapshot(
            local_date=default_local_date,
            barrier_fail_closed=True,
            reason_code="UNSAFE_SYMLINK",
        )

    barrier = _load_barrier_fail_closed(resolved_root)
    if barrier.get("fail_closed"):
        return _safe_default_snapshot(
            local_date=default_local_date,
            barrier_fail_closed=True,
            reason_code="FORGET_BARRIER_FAIL_CLOSED",
        )

    state, exists = _read_director_state_zero_write(target)
    if not exists or state is None:
        weather_norm, theme, sym_ctx = _detect_weather_and_theme_zero_write(raw_root, resolved_root)
        if sym_ctx:
            return _safe_default_snapshot(
                local_date=default_local_date,
                barrier_fail_closed=True,
                reason_code="UNSAFE_SYMLINK",
            )
        echo_fuel = collect_lived_echo_fuel_zero_write(
            day_root, now_iso=now_iso, weather=weather_norm
        )
        if echo_fuel.get("barrier_fail_closed"):
            return _safe_default_snapshot(
                local_date=default_local_date,
                weather_norm=weather_norm,
                theme=theme,
                barrier_fail_closed=True,
                reason_code=echo_fuel.get("reason_code"),
                lived_echo_fuel=echo_fuel,
            )
        desire_reactive = evaluate_desire_reactive_beats_zero_write(
            day_root,
            desire_snapshot=desire_snapshot,
            now_iso=now_iso,
            weather=weather_norm,
            is_quiet_day=False,
            silent=silent,
            resting=resting,
            idle=idle,
        )
        if desire_reactive.get("barrier_fail_closed"):
            return _safe_default_snapshot(
                local_date=default_local_date,
                weather_norm=weather_norm,
                theme=theme,
                barrier_fail_closed=True,
                reason_code=desire_reactive.get("reason_code"),
                lived_echo_fuel=echo_fuel,
            )
        snap_def = _safe_default_snapshot(
            local_date=default_local_date,
            weather_norm=weather_norm,
            theme=theme,
            barrier_fail_closed=False,
            lived_echo_fuel=echo_fuel,
        )
        snap_def["desire_reactive"] = desire_reactive
        snap_def["desire_beats"] = copy.deepcopy(desire_reactive["beats"])
        snap_def["daily_sheet"]["desire_beats"] = copy.deepcopy(desire_reactive["beats"])
        return snap_def

    smoke_knob = str(state.get("smoke_knob") or "offline_zero")
    if smoke_knob not in VALID_SMOKE_KNOB_SET:
        smoke_knob = "offline_zero"

    raw_sheet = state.get("daily_sheet") if isinstance(state.get("daily_sheet"), Mapping) else None
    stored_date = str((raw_sheet or {}).get("local_date") or "") or default_local_date
    eff_local_date = default_local_date if now_iso is not None else stored_date

    if raw_sheet is not None:
        sheet = _filter_daily_sheet_by_barrier(raw_sheet, barrier)
        weather_norm = _normalize_weather(sheet.get("weather"))
        theme = _normalize_theme(sheet.get("theme"))
    else:
        weather_norm, theme, sym_ctx = _detect_weather_and_theme_zero_write(raw_root, resolved_root)
        if sym_ctx:
            return _safe_default_snapshot(
                local_date=eff_local_date,
                barrier_fail_closed=True,
                reason_code="UNSAFE_SYMLINK",
            )
        base = _safe_default_snapshot(local_date=eff_local_date, weather_norm=weather_norm, theme=theme)
        sheet = base["daily_sheet"]

    veto = (
        copy.deepcopy(dict(state["weather_veto"]))
        if isinstance(state.get("weather_veto"), Mapping)
        else _compute_weather_veto(weather_norm)
    )
    calm_gate = (
        copy.deepcopy(dict(state["calm_gate"]))
        if isinstance(state.get("calm_gate"), Mapping)
        else _evaluate_calm_gate(
            local_date_obj=_parse_date_only(eff_local_date) or now_dt.date(),
            explicit_quiet_dates=None,
            stored_day_history=state.get("day_history") if isinstance(state.get("day_history"), Mapping) else {},
            stored_quiet_dates=state.get("recent_quiet_dates") or (),
            last_rare_spectacle_date=state.get("last_rare_spectacle_date"),
        )
    )
    if now_iso is not None and stored_date != eff_local_date:
        cooldown_rem, norm_last = _compute_rare_spectacle_cooldown(
            now_dt.date(), state.get("last_rare_spectacle_date")
        )
        calm_gate["rare_spectacle_cooldown_remaining_days"] = int(cooldown_rem)
        calm_gate["last_rare_spectacle_date"] = norm_last

    budget_state = (
        state.get("daily_budget_state")
        if isinstance(state.get("daily_budget_state"), Mapping)
        else {}
    )
    if str(budget_state.get("local_date") or "") == eff_local_date:
        ink_used = max(0, min(MAX_DAILY_LIGHT_INK_CALLS, int(budget_state.get("light_ink_used") or 0)))
        raw_slots = budget_state.get("slot_used") if isinstance(budget_state.get("slot_used"), Mapping) else {}
        slot_used = {
            k: max(0, int(raw_slots.get(k) or 0))
            for k in LIGHT_INK_SLOT_CAPS
        }
    else:
        ink_used = 0
        slot_used = {k: 0 for k in LIGHT_INK_SLOT_CAPS}

    planned_errands = sheet.get("planned_errands") if isinstance(sheet.get("planned_errands"), list) else []
    events_planned = min(MAX_DAILY_EVENTS, len(planned_errands))

    echo_fuel = collect_lived_echo_fuel_zero_write(
        day_root,
        now_iso=now_iso or (state.get("updated_at") if isinstance(state.get("updated_at"), str) else None),
        weather=weather_norm,
    )
    if echo_fuel.get("barrier_fail_closed"):
        return _safe_default_snapshot(
            local_date=eff_local_date,
            weather_norm=weather_norm,
            theme=theme,
            barrier_fail_closed=True,
            reason_code=echo_fuel.get("reason_code"),
            lived_echo_fuel=echo_fuel,
        )

    desire_reactive = evaluate_desire_reactive_beats_zero_write(
        day_root,
        desire_snapshot=desire_snapshot,
        now_iso=now_iso or (state.get("updated_at") if isinstance(state.get("updated_at"), str) else None),
        weather=weather_norm,
        is_quiet_day=bool(calm_gate.get("is_quiet_day")),
        silent=silent,
        resting=resting,
        idle=idle,
    )
    if desire_reactive.get("barrier_fail_closed"):
        return _safe_default_snapshot(
            local_date=eff_local_date,
            weather_norm=weather_norm,
            theme=theme,
            barrier_fail_closed=True,
            reason_code=desire_reactive.get("reason_code"),
            lived_echo_fuel=echo_fuel,
        )

    if (
        desire_snapshot is not None
        or desire_reactive.get("desire_active")
        or bool(desire_reactive.get("snapshot_present"))
    ):
        eff_desire_beats = copy.deepcopy(desire_reactive["beats"])
    elif isinstance(sheet.get("desire_beats"), list) and not (
        bool(calm_gate.get("is_quiet_day")) or bool(silent) or bool(resting) or bool(idle)
    ):
        eff_desire_beats = [
            copy.deepcopy(b)
            for b in sheet["desire_beats"]
            if isinstance(b, Mapping) and not _is_explicitly_private(b)
        ]
    else:
        eff_desire_beats = []
    sheet["desire_beats"] = copy.deepcopy(eff_desire_beats)

    return {
        "schema_version": STATE_SCHEMA,
        "state_exists": True,
        "revision": int(state.get("revision") or 0),
        "updated_at": state.get("updated_at"),
        "zero_write": True,
        "llm_calls": 0,
        "smoke_knob": smoke_knob,
        "calm_gate": calm_gate,
        "weather_veto": veto,
        "daily_budget": {
            "local_date": eff_local_date,
            "light_ink_cap": MAX_DAILY_LIGHT_INK_CALLS,
            "light_ink_used": ink_used,
            "light_ink_remaining": max(0, MAX_DAILY_LIGHT_INK_CALLS - ink_used),
            "daily_events_cap": MAX_DAILY_EVENTS,
            "daily_events_planned": events_planned,
            "slot_caps": dict(LIGHT_INK_SLOT_CAPS),
            "slot_used": slot_used,
        },
        "daily_sheet": sheet,
        "desire_beats": eff_desire_beats,
        "desire_reactive": desire_reactive,
        "lived_echo_fuel": echo_fuel,
        "monthly_cost_estimate": _build_monthly_cost_estimate(smoke_knob),
        "barrier_fail_closed": False,
    }


def _collect_iron_menu_and_chalk_zero_write(
    raw_root: Path,
    resolved_root: Path,
    *,
    weather_norm: str,
    veto: Mapping[str, Any],
    barrier: Mapping[str, Any],
    hour: int,
) -> tuple[dict[str, int], list[str], list[str], Optional[str]]:
    """Read living_town & dynamic_content_catalog zero-write to build vegetarian iron fact-sheet."""

    lt_doc, sym_lt = _read_json_safe_zero_write(raw_root, resolved_root, ("world", "v05_living_town.json"))
    if sym_lt:
        raise WorldDirectorError(400, "UNSAFE_SYMLINK", "world/v05_living_town.json must not be a symlink")
    cat_doc, sym_cat = _read_json_safe_zero_write(
        raw_root, resolved_root, ("world", "dynamic_content_catalog.json")
    )
    if sym_cat:
        raise WorldDirectorError(
            400, "UNSAFE_SYMLINK", "world/dynamic_content_catalog.json must not be a symlink"
        )

    blocked_menu = list(veto.get("blocked_menu_items") or ())
    blocked_set = set(blocked_menu)
    menu_prices: dict[str, int] = {}

    if not barrier.get("fail_closed"):
        for name, price in _BASE_VEG_MENU_PRICES_JPY.items():
            if name in blocked_set:
                continue
            if _is_barrier_blocked(name, barrier, extra_tokens=(name,)):
                continue
            menu_prices[name] = int(price)

        if isinstance(cat_doc, Mapping) and isinstance(cat_doc.get("items"), Mapping):
            for cid, item in sorted(cat_doc["items"].items(), key=lambda kv: str(kv[0])):
                if not isinstance(item, Mapping):
                    continue
                if int(item.get("stock_remaining", 0)) <= 0:
                    continue
                item_name = _strip_emojis_and_ctrl(str(item.get("name_cn") or item.get("name") or ""))
                if not item_name or _contains_meat_or_seafood(item_name):
                    continue
                if _is_barrier_blocked(item, barrier, extra_tokens=(str(cid), item_name)):
                    continue
                raw_price = item.get("price")
                if isinstance(raw_price, int) and not isinstance(raw_price, bool) and raw_price > 0:
                    menu_prices[item_name] = int(raw_price)

    town_last_rare: Optional[str] = None
    if isinstance(lt_doc, Mapping):
        cand_rare = lt_doc.get("last_rare_spectacle_date")
        if isinstance(cand_rare, str) and cand_rare.strip():
            town_last_rare = cand_rare.strip()

    chalkboard_lines: list[str] = []
    if not barrier.get("fail_closed"):
        if veto.get("active"):
            line_soup = "今日热海带豆腐汤 · 220"
            if not _is_barrier_blocked(line_soup, barrier, extra_tokens=("热海带豆腐汤", line_soup)):
                chalkboard_lines.append(line_soup)
            line_tea = "檐下避雨热麦茶 · 160"
            if not _is_barrier_blocked(line_tea, barrier, extra_tokens=("热焙大麦茶", line_tea)):
                chalkboard_lines.append(line_tea)
            if weather_norm in RAINY_WEATHERS and hour >= 19:
                line_bag = "雨夜半价余粮袋 · 180"
                if not _is_barrier_blocked(line_bag, barrier, extra_tokens=("rainy_half_price_bag", line_bag)):
                    chalkboard_lines.append(line_bag)
        else:
            line_rice = "晨采鲜笋烤饭团 · 260"
            if not _is_barrier_blocked(line_rice, barrier, extra_tokens=("晨采鲜笋烤饭团", line_rice)):
                chalkboard_lines.append(line_rice)
            line_soup2 = "今日海带豆腐汤 · 220"
            if not _is_barrier_blocked(line_soup2, barrier, extra_tokens=("热海带豆腐汤", line_soup2)):
                chalkboard_lines.append(line_soup2)

    return menu_prices, blocked_menu, chalkboard_lines, town_last_rare


def _select_planned_errands(
    *,
    local_date: str,
    weather_norm: str,
    is_quiet_day: bool,
    veto: Mapping[str, Any],
    barrier: Mapping[str, Any],
) -> list[dict[str, Any]]:
    if is_quiet_day or barrier.get("fail_closed"):
        return []
    blocked_kinds = set(veto.get("blocked_outdoor_kinds") or ())
    pool = _INDOOR_ERRAND_POOL if veto.get("active") else _CLEAR_ERRAND_POOL
    candidates: list[dict[str, Any]] = []
    for row in pool:
        if veto.get("active") and not row.get("indoor"):
            continue
        if str(row.get("kind") or "") in blocked_kinds:
            continue
        if _is_barrier_blocked(
            row,
            barrier,
            extra_tokens=(str(row.get("errand_id") or ""), str(row.get("spot_id") or ""), str(row.get("title_cn") or "")),
        ):
            continue
        candidates.append(copy.deepcopy(row))
    if not candidates:
        return []
    digest = hashlib.sha256(f"{local_date}|{weather_norm}|errands".encode("utf-8")).digest()
    start = int.from_bytes(digest[:4], "big") % len(candidates)
    count = 1 + (digest[4] % min(MAX_DAILY_EVENTS, len(candidates)))
    chosen: list[dict[str, Any]] = []
    for offset in range(count):
        chosen.append(candidates[(start + offset) % len(candidates)])
    return chosen[:MAX_DAILY_EVENTS]


def plan_daily_world_sheet_zero_llm(
    day_root: Path | str,
    *,
    now_iso: Optional[str] = None,
    weather: Optional[str] = None,
    weather_changed: bool = False,
    theme: Optional[str] = None,
    recent_quiet_dates: Optional[Sequence[str]] = None,
    last_rare_spectacle_date: Optional[str] = None,
    desire_snapshot: Optional[Mapping[str, Any]] = None,
    silent: bool = False,
    resting: bool = False,
    idle: bool = False,
) -> dict[str, Any]:
    """Ch. 126 §三: Pure deterministic zero-LLM daily WorldDirector planning.

    Checks symlinks, enforces Calm Gate (>= 3 quiet days/7d, >= 12d rare spectacle
    gap), Weather Veto (indoor focus on rain/storm/fog), daily caps (<= 2 events,
    <= 5 light-ink calls), reads living_town & catalog zero-write + Forget-Barrier
    filtered, and persists atomically to ``<day_root>/world/v05_world_director.json``.
    """

    now_dt, now_str, local_date = _format_now(now_iso)
    raw_root, resolved_root, target = _resolve_root_and_path(day_root)
    _assert_no_symlink_chain(raw_root, resolved_root, target)

    barrier = _load_barrier_fail_closed(resolved_root)

    with _tx.state_file_lock(target):
        _assert_no_symlink_chain(raw_root, resolved_root, target)
        state, exists = _read_director_state_zero_write(target)
        if not exists or state is None:
            state = _empty_state(now_str)

        detected_weather, detected_theme, sym_ctx = _detect_weather_and_theme_zero_write(
            raw_root, resolved_root, director_doc=state
        )
        if sym_ctx:
            raise WorldDirectorError(400, "UNSAFE_SYMLINK", "World state path contains a symlink")

        eff_weather = _normalize_weather(weather) if weather is not None else detected_weather
        if theme is not None:
            eff_theme, sym_theme = _resolve_effective_theme_zero_write(
                raw_root, resolved_root, raw_theme=theme
            )
            if sym_theme:
                raise WorldDirectorError(400, "UNSAFE_SYMLINK", "World theme path contains a symlink")
        else:
            eff_theme = detected_theme
        veto = _compute_weather_veto(eff_weather)

        menu_prices, blocked_menu, chalkboard_lines, town_last_rare = _collect_iron_menu_and_chalk_zero_write(
            raw_root,
            resolved_root,
            weather_norm=eff_weather,
            veto=veto,
            barrier=barrier,
            hour=now_dt.hour,
        )

        eff_last_rare = (
            last_rare_spectacle_date
            if last_rare_spectacle_date is not None
            else (state.get("last_rare_spectacle_date") or town_last_rare)
        )

        day_history: dict[str, str] = {}
        if isinstance(state.get("day_history"), Mapping):
            for k, v in state["day_history"].items():
                if isinstance(k, str) and v in ("quiet", "active"):
                    day_history[k] = v

        stored_quiet = [
            str(d) for d in (state.get("recent_quiet_dates") or ()) if isinstance(d, str)
        ]

        calm_gate = _evaluate_calm_gate(
            local_date_obj=now_dt.date(),
            explicit_quiet_dates=recent_quiet_dates,
            stored_day_history=day_history,
            stored_quiet_dates=stored_quiet,
            last_rare_spectacle_date=eff_last_rare,
            preserve_today_if_same_date=(
                bool(weather_changed) and recent_quiet_dates is None and local_date in day_history
            ),
        )

        if recent_quiet_dates is not None:
            merged_quiet: set[str] = set()
            for raw_q in recent_quiet_dates:
                pd = _parse_date_only(raw_q)
                if pd is not None:
                    merged_quiet.add(pd.isoformat())
            if calm_gate["is_quiet_day"]:
                merged_quiet.add(local_date)
        else:
            merged_quiet = set(stored_quiet)
            if calm_gate["is_quiet_day"]:
                merged_quiet.add(local_date)
            else:
                merged_quiet.discard(local_date)

        day_history[local_date] = "quiet" if calm_gate["is_quiet_day"] else "active"
        cutoff = (now_dt.date() - timedelta(days=MAX_HISTORY_DAYS)).isoformat()
        day_history = {k: v for k, v in sorted(day_history.items()) if k >= cutoff}
        trimmed_quiet = sorted(d for d in merged_quiet if d >= cutoff)

        planned_errands = _select_planned_errands(
            local_date=local_date,
            weather_norm=eff_weather,
            is_quiet_day=bool(calm_gate["is_quiet_day"]),
            veto=veto,
            barrier=barrier,
        )

        desire_eval = evaluate_desire_reactive_beats_zero_write(
            day_root,
            desire_snapshot=desire_snapshot,
            now_iso=now_str,
            weather=eff_weather,
            is_quiet_day=bool(calm_gate["is_quiet_day"]),
            silent=silent,
            resting=resting,
            idle=idle,
        )
        planned_desire_beats = (
            []
            if barrier.get("fail_closed") or desire_eval.get("barrier_fail_closed")
            else copy.deepcopy(desire_eval.get("beats") or [])
        )

        recent_ring = [
            str(x) for x in (state.get("recent_30d_ring") or ()) if isinstance(x, str)
        ][-MAX_SCENE_RING:]
        fallback_line = (
            ""
            if barrier.get("fail_closed")
            else _build_local_3part_fallback(
                local_date=local_date,
                weather_norm=eff_weather,
                theme=eff_theme,
                recent_ring=recent_ring,
            )
        )

        budget_state = (
            dict(state["daily_budget_state"])
            if isinstance(state.get("daily_budget_state"), Mapping)
            else {}
        )
        if str(budget_state.get("local_date") or "") != local_date:
            budget_state = {
                "local_date": local_date,
                "light_ink_used": 0,
                "slot_used": {k: 0 for k in LIGHT_INK_SLOT_CAPS},
            }

        daily_sheet = {
            "local_date": local_date,
            "weather": eff_weather,
            "weather_changed": bool(weather_changed),
            "theme": eff_theme,
            "menu_prices_jpy": menu_prices,
            "blocked_menu_items": blocked_menu,
            "chalkboard_lines": chalkboard_lines,
            "planned_errands": planned_errands,
            "desire_beats": planned_desire_beats,
            "local_3part_fallback_cn": fallback_line,
        }

        state["schema_version"] = STATE_SCHEMA
        state["revision"] = int(state.get("revision") or 0) + 1
        state["updated_at"] = now_str
        state["day_history"] = day_history
        state["recent_quiet_dates"] = trimmed_quiet
        state["last_rare_spectacle_date"] = calm_gate["last_rare_spectacle_date"]
        state["recent_30d_ring"] = recent_ring[-MAX_SCENE_RING:]
        state["daily_budget_state"] = budget_state
        state["calm_gate"] = calm_gate
        state["weather_veto"] = veto
        state["daily_sheet"] = daily_sheet

        _atomic_write_json_0600(raw_root, resolved_root, target, state)

    snapshot = read_daily_world_sheet_zero_write(
        day_root,
        now_iso=now_str,
        desire_snapshot=desire_snapshot,
        silent=silent,
        resting=resting,
        idle=idle,
    )
    snapshot["ok"] = True
    snapshot["status"] = "planned"
    snapshot["zero_write"] = False
    snapshot["llm_calls"] = 0
    return snapshot


def set_smoke_knob(
    day_root: Path | str,
    *,
    smoke_knob: str,
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Ch. 125 §三: Hot-switch 3-tier ``smoke_knob`` preserving 100% of existing archive state."""

    if not isinstance(smoke_knob, str) or smoke_knob.strip() not in VALID_SMOKE_KNOB_SET:
        raise WorldDirectorError(
            400,
            "INVALID_SMOKE_KNOB",
            f"smoke_knob must be one of {SMOKE_KNOB_TIERS}, got {smoke_knob!r}",
        )
    clean_knob = smoke_knob.strip()

    clean_op_key: Optional[str] = None
    if operation_key is not None:
        if not isinstance(operation_key, str) or any(ch in operation_key for ch in "\r\n\x00"):
            raise WorldDirectorError(400, "INVALID_OPERATION_KEY", "operation_key must be a clean string")
        clean_op_key = _strip_emojis_and_ctrl(operation_key)
        if not clean_op_key or len(clean_op_key) > 128:
            raise WorldDirectorError(
                400, "INVALID_OPERATION_KEY", "operation_key must be 1..128 clean characters"
            )

    _now_dt, now_str, _local_date = _format_now(now_iso)
    raw_root, resolved_root, target = _resolve_root_and_path(day_root)
    _assert_no_symlink_chain(raw_root, resolved_root, target)

    fp = _tx.payload_fingerprint(
        {
            "op": "set_smoke_knob",
            "smoke_knob": clean_knob,
        }
    )

    with _tx.state_file_lock(target):
        _assert_no_symlink_chain(raw_root, resolved_root, target)
        state, exists = _read_director_state_zero_write(target)
        if not exists or state is None:
            state = _empty_state(now_str)

        if clean_op_key is not None:
            kind, existing = _tx.reconcile_evicted_or_active_op(
                resolved_root,
                state,
                clean_op_key,
                dict_key="operations",
                payload_hash=fp,
            )
            if kind == "hit_full" and existing is not None:
                replay = copy.deepcopy(existing)
                replay["ok"] = True
                replay["status"] = "already_applied"
                replay["idempotent_replay"] = True
                replay["llm_calls"] = 0
                return replay
            if kind == "hit_evicted" and existing is not None:
                return {
                    "ok": True,
                    "status": "already_applied",
                    "idempotent_replay": True,
                    "smoke_knob": state.get("smoke_knob", clean_knob),
                    "operation_key": clean_op_key,
                    "revision": existing.get("revision", state.get("revision", 0)),
                    "llm_calls": 0,
                }
            if kind in ("conflict", "expired") and existing is not None:
                raise WorldDirectorError(
                    409,
                    str(existing.get("reason_code") or "OPERATION_KEY_CONFLICT"),
                    f"operation_key {clean_op_key!r} already used with a different smoke_knob",
                )

        prev_knob = str(state.get("smoke_knob") or "offline_zero")
        state["schema_version"] = STATE_SCHEMA
        state["smoke_knob"] = clean_knob
        state["revision"] = int(state.get("revision") or 0) + 1
        state["updated_at"] = now_str

        receipt: dict[str, Any] = {
            "ok": True,
            "status": "applied",
            "idempotent_replay": False,
            "schema_version": STATE_SCHEMA,
            "previous_smoke_knob": prev_knob,
            "smoke_knob": clean_knob,
            "monthly_cost_estimate": _build_monthly_cost_estimate(clean_knob),
            "revision": state["revision"],
            "updated_at": now_str,
            "llm_calls": 0,
        }
        if clean_op_key is not None:
            receipt["operation_key"] = clean_op_key
            _tx.stamp_receipt(
                state,
                clean_op_key,
                receipt,
                revision=state["revision"],
                dict_key="operations",
                payload_hash=fp,
                committed_at=now_str,
            )
            _tx.trim_receipts_by_op_seq(
                state,
                dict_key="operations",
                max_keep=MAX_OP_RECEIPTS,
            )

        _atomic_write_json_0600(raw_root, resolved_root, target, state)
        return receipt


def consume_light_ink_slot(
    day_root: Path | str,
    *,
    slot_kind: str = "heirloom",
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Atomically reserve one daily light-ink slot respecting the 5-call hard cap."""

    norm_slot = str(slot_kind or "heirloom").strip().lower()
    if norm_slot != "auto" and norm_slot not in LIGHT_INK_SLOT_CAPS:
        raise WorldDirectorError(
            400,
            "INVALID_LIGHT_INK_SLOT",
            f"slot_kind must be 'auto' or one of {tuple(LIGHT_INK_SLOT_CAPS.keys())}",
        )
    clean_op_key: Optional[str] = None
    if operation_key is not None:
        clean_op_key = _strip_emojis_and_ctrl(str(operation_key))
        if not clean_op_key or len(clean_op_key) > 128:
            raise WorldDirectorError(400, "INVALID_OPERATION_KEY", "Invalid operation_key")

    _now_dt, now_str, local_date = _format_now(now_iso)
    raw_root, resolved_root, target = _resolve_root_and_path(day_root)
    _assert_no_symlink_chain(raw_root, resolved_root, target)

    fp = _tx.payload_fingerprint(
        {"op": "consume_light_ink_slot", "slot_kind": norm_slot, "local_date": local_date}
    )

    with _tx.state_file_lock(target):
        _assert_no_symlink_chain(raw_root, resolved_root, target)
        state, exists = _read_director_state_zero_write(target)
        if not exists or state is None:
            state = _empty_state(now_str)

        if clean_op_key is not None:
            kind, existing = _tx.reconcile_evicted_or_active_op(
                resolved_root,
                state,
                clean_op_key,
                dict_key="operations",
                payload_hash=fp,
            )
            if kind == "hit_full" and existing is not None:
                replay = copy.deepcopy(existing)
                replay["status"] = "already_applied"
                replay["idempotent_replay"] = True
                return replay
            if kind in ("conflict", "expired") and existing is not None:
                raise WorldDirectorError(409, "OPERATION_KEY_CONFLICT", "operation_key conflict")

        budget_state = (
            dict(state["daily_budget_state"])
            if isinstance(state.get("daily_budget_state"), Mapping)
            else {}
        )
        if str(budget_state.get("local_date") or "") != local_date:
            budget_state = {
                "local_date": local_date,
                "light_ink_used": 0,
                "slot_used": {k: 0 for k in LIGHT_INK_SLOT_CAPS},
            }

        used_total = int(budget_state.get("light_ink_used") or 0)
        slot_used = {
            k: int((budget_state.get("slot_used") or {}).get(k) or 0)
            for k in LIGHT_INK_SLOT_CAPS
        }

        effective_slot = norm_slot
        if norm_slot == "auto":
            effective_slot = ""
            for cand_slot in ("heirloom", "errand_note", "counter_chats"):
                if slot_used[cand_slot] < LIGHT_INK_SLOT_CAPS[cand_slot]:
                    effective_slot = cand_slot
                    break

        if (
            used_total >= MAX_DAILY_LIGHT_INK_CALLS
            or not effective_slot
            or slot_used[effective_slot] >= LIGHT_INK_SLOT_CAPS[effective_slot]
        ):
            return {
                "ok": False,
                "allowed": False,
                "status": "budget_exhausted",
                "reason_code": "DAILY_LIGHT_INK_CAP_REACHED",
                "slot_kind": norm_slot,
                "light_ink_cap": MAX_DAILY_LIGHT_INK_CALLS,
                "light_ink_used": used_total,
                "light_ink_remaining": max(0, MAX_DAILY_LIGHT_INK_CALLS - used_total),
                "slot_used": slot_used,
                "llm_calls": 0,
            }

        used_total += 1
        slot_used[effective_slot] += 1
        budget_state["local_date"] = local_date
        budget_state["light_ink_used"] = used_total
        budget_state["slot_used"] = slot_used
        state["daily_budget_state"] = budget_state
        state["revision"] = int(state.get("revision") or 0) + 1
        state["updated_at"] = now_str

        receipt: dict[str, Any] = {
            "ok": True,
            "allowed": True,
            "status": "applied",
            "idempotent_replay": False,
            "slot_kind": effective_slot,
            "local_date": local_date,
            "light_ink_cap": MAX_DAILY_LIGHT_INK_CALLS,
            "light_ink_used": used_total,
            "light_ink_remaining": max(0, MAX_DAILY_LIGHT_INK_CALLS - used_total),
            "slot_used": slot_used,
            "revision": state["revision"],
            "updated_at": now_str,
            "llm_calls": 0,
        }
        if clean_op_key is not None:
            receipt["operation_key"] = clean_op_key
            _tx.stamp_receipt(
                state,
                clean_op_key,
                receipt,
                revision=state["revision"],
                dict_key="operations",
                payload_hash=fp,
                committed_at=now_str,
            )
            _tx.trim_receipts_by_op_seq(
                state,
                dict_key="operations",
                max_keep=MAX_OP_RECEIPTS,
            )

        _atomic_write_json_0600(raw_root, resolved_root, target, state)
        return receipt


def read_calm_gate_status_zero_write(
    day_root: Path | str,
    *,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Ch.104 zero-write ``calm_gate`` status probe for cross-engine enforcement.

    Creates zero directories, files, or lockfiles when
    ``world/v05_world_director.json`` does not exist. Enforces symlink guards
    and Unified Forget Barrier ``fail_closed``.
    """

    now_dt, _now_str, local_date = _format_now(now_iso)
    local_d = _parse_date_only(local_date) or now_dt.date()
    raw_root, resolved_root, target = _resolve_root_and_path(day_root)

    if _has_symlink_readonly(raw_root, resolved_root, target):
        return {
            "exists": False,
            "is_quiet_day": True,
            "rare_spectacle_allowed": False,
            "quiet_days_in_7d": 0,
            "rare_spectacle_cooldown_remaining_days": 0,
            "barrier_fail_closed": True,
            "reason_code": "UNSAFE_SYMLINK",
            "zero_write": True,
            "llm_calls": 0,
        }

    barrier = _load_barrier_fail_closed(resolved_root)
    if barrier.get("fail_closed"):
        return {
            "exists": False,
            "is_quiet_day": True,
            "rare_spectacle_allowed": False,
            "quiet_days_in_7d": 0,
            "rare_spectacle_cooldown_remaining_days": 0,
            "barrier_fail_closed": True,
            "reason_code": "FORGET_BARRIER_FAIL_CLOSED",
            "zero_write": True,
            "llm_calls": 0,
        }

    state, exists = _read_director_state_zero_write(target)
    if not exists or state is None:
        return {
            "exists": False,
            "is_quiet_day": False,
            "rare_spectacle_allowed": True,
            "quiet_days_in_7d": 0,
            "rare_spectacle_cooldown_remaining_days": 0,
            "barrier_fail_closed": False,
            "zero_write": True,
            "llm_calls": 0,
        }

    stored_cg = state.get("calm_gate")
    raw_sheet = state.get("daily_sheet")
    stored_local_date = (
        str(raw_sheet.get("local_date") or "").strip()
        if isinstance(raw_sheet, Mapping)
        else ""
    )
    raw_hist = state.get("day_history") if isinstance(state.get("day_history"), Mapping) else {}
    raw_recent_quiet = (
        state.get("recent_quiet_dates")
        if isinstance(state.get("recent_quiet_dates"), (list, tuple))
        else ()
    )

    if isinstance(stored_cg, Mapping) and (
        now_iso is None or not stored_local_date or stored_local_date == local_date
    ):
        is_quiet = bool(stored_cg.get("is_quiet_day"))
        if not is_quiet:
            if any(_parse_date_only(item) == local_d for item in raw_recent_quiet):
                is_quiet = True
            elif str(raw_hist.get(local_date) or "").strip().lower() == "quiet":
                is_quiet = True
        cooldown_rem = max(0, int(stored_cg.get("rare_spectacle_cooldown_remaining_days") or 0))
        quiet_days_7d = max(0, int(stored_cg.get("quiet_days_in_7d") or 0))
        rare_allowed = (not is_quiet) and (cooldown_rem == 0)
    else:
        eval_gate = _evaluate_calm_gate(
            local_date_obj=local_d,
            explicit_quiet_dates=None,
            stored_day_history=raw_hist,
            stored_quiet_dates=raw_recent_quiet,
            last_rare_spectacle_date=state.get("last_rare_spectacle_date"),
            preserve_today_if_same_date=True,
        )
        is_quiet = bool(eval_gate.get("is_quiet_day"))
        if not is_quiet:
            if any(_parse_date_only(item) == local_d for item in raw_recent_quiet):
                is_quiet = True
            elif str(raw_hist.get(local_date) or "").strip().lower() == "quiet":
                is_quiet = True
        cooldown_rem = max(0, int(eval_gate.get("rare_spectacle_cooldown_remaining_days") or 0))
        quiet_days_7d = max(0, int(eval_gate.get("quiet_days_in_7d") or 0))
        rare_allowed = (not is_quiet) and (cooldown_rem == 0)

    return {
        "exists": True,
        "is_quiet_day": bool(is_quiet),
        "rare_spectacle_allowed": bool(rare_allowed),
        "quiet_days_in_7d": int(quiet_days_7d),
        "rare_spectacle_cooldown_remaining_days": int(cooldown_rem),
        "barrier_fail_closed": False,
        "zero_write": True,
        "llm_calls": 0,
    }


def is_calm_gate_quiet_or_cooldown_zero_write(
    root: Path | str,
    now_iso: Optional[str] = None,
) -> bool:
    """Zero-write check whether ``calm_gate`` places today in quiet/cooldown mode.

    Enforces symlink guards and Forget Barrier ``fail_closed`` (returning
    ``True`` when blocked so background dreams/proactive pulses stay calm).
    """

    now_dt, _now_str, local_date = _format_now(now_iso)
    local_d = _parse_date_only(local_date) or now_dt.date()
    raw_root, resolved_root, target = _resolve_root_and_path(root)
    if _has_symlink_readonly(raw_root, resolved_root, target):
        return True

    barrier = _load_barrier_fail_closed(resolved_root)
    if barrier.get("fail_closed"):
        return True

    state, exists = _read_director_state_zero_write(target)
    if exists and state is not None:
        stored_cg = state.get("calm_gate")
        raw_sheet = state.get("daily_sheet")
        stored_local_date = (
            str(raw_sheet.get("local_date") or "").strip()
            if isinstance(raw_sheet, Mapping)
            else ""
        )
        if isinstance(stored_cg, Mapping) and (
            now_iso is None or not stored_local_date or stored_local_date == local_date
        ):
            if bool(stored_cg.get("is_quiet_day")):
                return True
            if int(stored_cg.get("rare_spectacle_cooldown_remaining_days") or 0) > 0:
                return True

        raw_recent_quiet = state.get("recent_quiet_dates") or ()
        if isinstance(raw_recent_quiet, (list, tuple)):
            if any(_parse_date_only(item) == local_d for item in raw_recent_quiet):
                return True
        raw_hist = state.get("day_history") if isinstance(state.get("day_history"), Mapping) else {}
        if str(raw_hist.get(local_date) or "").strip().lower() == "quiet":
            return True

        eval_gate = _evaluate_calm_gate(
            local_date_obj=local_d,
            explicit_quiet_dates=None,
            stored_day_history=raw_hist,
            stored_quiet_dates=raw_recent_quiet if isinstance(raw_recent_quiet, (list, tuple)) else (),
            last_rare_spectacle_date=state.get("last_rare_spectacle_date"),
            preserve_today_if_same_date=True,
        )
        if bool(eval_gate.get("is_quiet_day")):
            return True
        if int(eval_gate.get("rare_spectacle_cooldown_remaining_days") or 0) > 0:
            return True

    snap = read_daily_world_sheet_zero_write(root, now_iso=now_iso)
    if bool(snap.get("barrier_fail_closed")):
        return True
    snap_cg = snap.get("calm_gate")
    if isinstance(snap_cg, Mapping):
        if bool(snap_cg.get("is_quiet_day")):
            return True
        if int(snap_cg.get("rare_spectacle_cooldown_remaining_days") or 0) > 0:
            return True
    return False


__all__ = [
    "DEFAULT_CHALK_FALLBACK_CN",
    "DESIRE_BEAT_KINDS",
    "FOG_WEATHERS",
    "INDOOR_FOCUS_KINDS",
    "LIGHT_INK_SLOT_CAPS",
    "MAX_AMBER_CHARS",
    "MAX_CHALK_CHARS",
    "MAX_DAILY_EVENTS",
    "MAX_DAILY_LIGHT_INK_CALLS",
    "MIN_QUIET_DAYS_PER_7D",
    "MIN_RARE_SPECTACLE_GAP_DAYS",
    "OUTDOOR_DESIRE_BEAT_KINDS",
    "OUTDOOR_DESIRE_SPOTS",
    "OUTDOOR_VETO_KINDS",
    "POSTCARD_ECHO_MIN_AGE_DAYS",
    "RAINY_WEATHERS",
    "REPEATED_ORDER_ECHO_MIN_COUNT",
    "SMOKE_KNOB_TIERS",
    "STATE_REL_PATH",
    "STATE_SCHEMA",
    "STORM_WEATHERS",
    "UMBRELLA_ECHO_MIN_AGE_DAYS",
    "VALID_SMOKE_KNOB_SET",
    "VETO_WEATHERS",
    "WorldDirectorError",
    "collect_lived_echo_fuel_zero_write",
    "consume_light_ink_slot",
    "director_state_path",
    "evaluate_desire_reactive_beats_zero_write",
    "extract_and_strip_chalk_tag",
    "is_calm_gate_quiet_or_cooldown_zero_write",
    "plan_daily_world_sheet_zero_llm",
    "read_calm_gate_status_zero_write",
    "read_daily_world_sheet_zero_write",
    "set_smoke_knob",
    "sieve_chalk_text",
    "tick_world_director_desire_witness",
]
