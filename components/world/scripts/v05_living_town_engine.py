#!/usr/bin/env python3
"""0.5 Living Town & Dual-Map Engine (Ch. 117-129, zero-LLM, zero-write-on-read).

Wires the pure physics and narrative primitives in ``v05_unified_world_fabric.py``
into a persistent, deterministic living-town state machine stored at
``<day_root>/world/v05_living_town.json``:

1. Elevation map, slope walk cost, mossy shortcuts & overlook sightlines (Ch. 117)
2. Compact time strata (puddle / snowbank / blank grove), growing alley kitten &
   honest rare spectacles (Ch. 119, 122)
3. Zero-purchase third spaces (coin laundromat spin with pocket finds, hillside
   overlook telescope + offline lunar phase, river pier ferry/breeze) (Ch. 120)
4. 5 schedule-driven town regulars with 30-day deduped 3-part living scenes and
   non-numeric qualitative familiarity (Ch. 123, 128)
5. Upstream chalkboard, milk bottle packaging, rainy-night half-price surplus
   bags & warm non-monetary town courtesies (Ch. 121, 129)
6. Dual-embodied map presence, strict agency-respecting walk invitations &
   unplanned midway umbrella reunion (Ch. 127)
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
for _p in (str(_REPO_ROOT), str(_WORLD_SCRIPTS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

try:
    from components.world.scripts import v05_unified_world_fabric as fabric
except ImportError:  # pragma: no cover
    import v05_unified_world_fabric as fabric  # type: ignore[no-redef]

try:
    from components.world.scripts import v05_season_solar_pulse as season_pulse
except ImportError:  # pragma: no cover
    import v05_season_solar_pulse as season_pulse  # type: ignore[no-redef]

try:
    from components.world.scripts import world_daily_rhythm as _wdr
except ImportError:  # pragma: no cover
    import world_daily_rhythm as _wdr  # type: ignore[no-redef]

try:
    from components.worldgen import procedural as _wg_procedural
except ImportError:  # pragma: no cover
    _wg_procedural = None  # type: ignore[assignment]


def _load_world_director_module() -> Any:
    try:
        from components.world.scripts import v05_world_director as _wd

        return _wd
    except ImportError:
        try:
            import v05_world_director as _wd  # type: ignore[no-redef]

            return _wd
        except ImportError:
            return None

try:
    from components.world.scripts import instance_paths as _instance_paths
except ImportError:  # pragma: no cover
    import instance_paths as _instance_paths  # type: ignore[no-redef]

try:
    from components.life.scripts import state_tx_guard as _tx
except ImportError:  # pragma: no cover
    _LIFE_SCRIPTS_DIR = _REPO_ROOT / "components" / "life" / "scripts"
    if str(_LIFE_SCRIPTS_DIR) not in sys.path:
        sys.path.insert(0, str(_LIFE_SCRIPTS_DIR))
    import state_tx_guard as _tx  # type: ignore[no-redef]

try:
    from components.life.scripts import v02_representation_lease_forget as _rlf
except ImportError:  # pragma: no cover
    _LIFE_SCRIPTS_DIR_RLF = _REPO_ROOT / "components" / "life" / "scripts"
    if str(_LIFE_SCRIPTS_DIR_RLF) not in sys.path:
        sys.path.insert(0, str(_LIFE_SCRIPTS_DIR_RLF))
    import v02_representation_lease_forget as _rlf  # type: ignore[no-redef]

_SEASON_SNOW_SHADE_FACTOR: dict[str, float] = {
    "winter": 0.55,
    "autumn": 0.35,
    "spring": 0.28,
    "summer": 0.20,
}


STATE_SCHEMA = "world.v05.living_town.v1"
STATE_REL_PATH: tuple[str, ...] = ("world", "v05_living_town.json")
WORLD_DIRECTOR_REL_PATH: tuple[str, ...] = ("world", "v05_world_director.json")
WORLD_DIRECTOR_SCHEMA = "world.v05.world_director.v1"
SMOKE_KNOB_TIERS: tuple[str, ...] = ("offline_zero", "light_ink", "local_small_model")
RARE_SPECTACLE_COOLDOWN_DAYS = 12
TIER3_RARE_SPECTACLE_IDS: frozenset[str] = frozenset({
    "first_snow_hush",
    "hillside_sea_of_clouds",
    "sunshower_double_rainbow",
    "august_new_moon_bioluminescent_surf",
})
VALID_FACING_DIRECTIONS: frozenset[str] = frozenset({"east", "west", "north", "south"})
NORTH_WALL_IVY_STAGES: tuple[str, ...] = (
    "spring_sprout",
    "summer_canopy",
    "autumn_crimson",
    "winter_bare",
)
GROVE_OUTCOME_BY_STAGE_CN: dict[str, str] = {
    "老树下的留白空坪": "unsettled",
    "老树遮雨读书廊": "reading_pavilion",
    "树荫青石野餐台": "picnic_stone_table",
    "向阳木阶歇脚台": "sunny_cat_steps",
}
GROVE_READING_KINDS: frozenset[str] = frozenset({
    "book",
    "stationery",
    "tea",
    "hot_tea",
    "warm_tea",
})
GROVE_PICNIC_KINDS: frozenset[str] = frozenset({
    "food",
    "drink",
    "ingredient",
    "bread",
    "fruit",
    "pastry",
    "snack",
})
DEFAULT_TZ = timezone(timedelta(hours=8))

MAX_THIRD_SPACE_VISITS = 16
MAX_GROVE_VISITS = 24
MAX_FAVOR_LOGS = 24
MAX_FAMILIARITY_NOTES = 8
MAX_SCENE_RING = 30
MAX_DRIFTING_BOOKS = 16
MAX_BOOK_MARGIN_NOTES = 12
MAX_BULLETIN_NOTICES = 16
MAX_BULLETIN_FOLLOWUPS = 6
DEFAULT_BULLETIN_NOTICE_ID = "notice_alley_cat"

PARTNER_PRESENCE_STATES: tuple[str, ...] = ("away_outside", "at_home", "co_walking")
MAX_PARTNER_CARRY_ITEMS = 2
MAX_PARTNER_COMPACT_BYTES = 80
MAX_REGULAR_NOTEBOOK_BYTES = 128
MAX_REGULAR_TASTE_NOTES = 2
TASTE_LEARN_THRESHOLD = 2
MAX_STATION_STAMPS = 16
MAX_PHOTOBOOTH_STRIPS = 16
MAX_HOME_DROP_NOTES = 8
MAX_COMPLETED_ERRANDS = 16
MAX_APPLIED_OPS = 64
STATION_STAMP_DRY_SECONDS = 90
CROSSING_BARRIER_WAIT_SECONDS = 90
BENCH_TWO_MIN_PAUSE_SECONDS = 120
POST_RAIN_DAMP_BENCH_MINUTES = 60
PHOTOBOOTH_MATERIAL_UNITS = 2
PHOTOBOOTH_DEVELOP_MINUTES = 5
PORCH_CLOTH_RESCUE_COOLDOWN_DAYS = 14
WEATHER_SHIFT_MAX_MINUTES = 12

VALID_DAMP_BENCH_CHOICES: tuple[str, ...] = ("wipe_handkerchief", "shift_dry_pavilion")
VALID_UMBRELLA_VENUES: frozenset[str] = frozenset({
    "bakery_corner",
    "old_bookshop",
    "coin_laundromat",
    "river_pier",
    "convenience_store",
})
STORM_OR_HEAVY_RAIN_WEATHERS: frozenset[str] = frozenset({
    "heavy_rain",
    "downpour",
    "storm",
    "typhoon",
    "thunder_blackout",
    "sea_gale",
    "gale",
    "rainstorm",
})

VALID_STAMP_STRENGTHS: tuple[str, ...] = ("light", "steady", "heavy")
VALID_ERRAND_OPS: tuple[str, ...] = ("claim", "relay_to_subject", "complete")
VALID_DELIVERY_ZONES: dict[str, str] = {
    "table": "table",
    "dining_table": "table",
    "kitchen": "kitchen",
    "kitchen_counter": "kitchen",
    "porch": "porch",
    "entryway": "porch",
    "desk": "desk",
    "cabinet": "kitchen",
}
HEAVY_RAIN_WEATHERS: frozenset[str] = frozenset({
    "heavy_rain",
    "downpour",
    "storm",
    "typhoon",
    "thunder_blackout",
    "sea_gale",
})
_FAMILIARITY_TIER_RANK: dict[str, int] = {
    "stranger": 0,
    "nodding": 1,
    "acquaintance": 1,
    "regular": 2,
    "warm_acquaintance": 2,
    "close_regular": 3,
}
_RANK_TO_CANONICAL_TIER: dict[int, str] = {
    0: "stranger",
    1: "nodding",
    2: "regular",
    3: "close_regular",
}
_SPOT_COMPACT_CODES: dict[str, str] = {
    "home": "hm",
    "bakery_corner": "bk",
    "old_bookshop": "bs",
    "coin_laundromat": "ld",
    "hillside_overlook": "ov",
    "river_pier": "rp",
    "blank_grove": "bg",
    "away": "aw",
}
_REGULAR_COMPACT_CODES: dict[str, str] = {
    "auntie_lin": "al",
    "uncle_zhou": "uz",
    "student_chen": "sc",
    "feeder_su": "fs",
    "keeper_he": "kh",
}
_TIER_COMPACT_CODES: dict[str, str] = {
    "stranger": "s",
    "nodding": "n",
    "regular": "r",
    "close_regular": "c",
}
_THREAD_COMPACT_CODES: dict[str, str] = {
    "borrowed_umbrella_unreturned": "umb_out",
    "borrowed_book_unreturned": "bk_out",
    "milk_bottle_unreturned": "mlk_out",
    "lamp_repair_pending": "lmp_rep",
}
_WORRY_COMPACT_CODES: dict[str, str] = {
    "morning_fog_no_ferry_greens": "fog_grn",
    "damp_fog_airing_books": "fog_bks",
    "fog_damp_sketch_paper": "fog_ppr",
    "fog_damp_alley_cat_mat": "fog_cat",
    "rain_slow_bread_footfall": "rn_brd",
    "rain_damp_return_box": "rn_box",
    "rain_full_dryer_queue": "rn_dry",
    "rain_sheltered_cat_bowl": "rn_cat",
    "rain_ginger_tea_pot_low": "rn_tea",
    "snow_slow_flour_cart": "sn_flr",
    "cold_draft_door_frame": "sn_dor",
    "snow_warm_dryer_rush": "sn_dry",
    "snow_warm_cat_box": "sn_cat",
    "snow_pier_steps_icy": "sn_ice",
    "early_bamboo_shoots_low": "cl_bmb",
    "low_counter_change_coins": "cl_chg",
    "need_soft_charcoal_stick": "cl_chr",
    "sunlit_cat_water_refill": "cl_cat",
    "tea_urn_ginger_slices_low": "cl_gng",
}
_SHOP_BASE_OPEN_MINUTES: dict[str, int] = {
    "bakery_corner": 6 * 60,
    "old_bookshop": 10 * 60,
    "river_pier": 8 * 60,
}

RAINY_WEATHERS: frozenset[str] = frozenset({
    "rain",
    "heavy_rain",
    "shower",
    "drizzle",
    "humid_plum_rain",
    "sea_gale",
    "thunder_blackout",
})

MISTY_WEATHERS: frozenset[str] = frozenset({
    "coastal_mist",
    "fog",
    "breezy_cool",
})

OUTDOOR_DESIRE_VETO_WEATHERS: frozenset[str] = (
    RAINY_WEATHERS
    | STORM_OR_HEAVY_RAIN_WEATHERS
    | frozenset({"fog", "coastal_mist", "mist", "sea_fog"})
)

VALID_THEMES: tuple[str, ...] = ("coastal", "mountain", "residential", "rural", "urban")

CORE_SPOT_IDS: tuple[str, ...] = (
    "home",
    "bakery_corner",
    "old_bookshop",
    "coin_laundromat",
    "hillside_overlook",
    "river_pier",
    "blank_grove",
)
VALID_SPOT_IDS: frozenset[str] = frozenset(CORE_SPOT_IDS)
PARTNER_VALID_LOCATIONS: frozenset[str] = VALID_SPOT_IDS | frozenset({"away"})

THIRD_SPACE_SPOT_IDS: tuple[str, ...] = (
    "coin_laundromat",
    "hillside_overlook",
    "river_pier",
    "blank_grove",
)

SPOT_ELEVATION_SPECS: dict[str, dict[str, Any]] = {
    "home": {
        "elevation_m": 12,
        "slope_style": "gentle",
        "grade_pct": 3,
        "base_seconds_from_home": 60,
        "kind": "home",
    },
    "bakery_corner": {
        "elevation_m": 16,
        "slope_style": "gentle",
        "grade_pct": 4,
        "base_seconds_from_home": 140,
        "kind": "shop",
    },
    "old_bookshop": {
        "elevation_m": 20,
        "slope_style": "gentle",
        "grade_pct": 5,
        "base_seconds_from_home": 185,
        "kind": "shop",
    },
    "coin_laundromat": {
        "elevation_m": 14,
        "slope_style": "gentle",
        "grade_pct": 2,
        "base_seconds_from_home": 150,
        "kind": "third_space",
    },
    "hillside_overlook": {
        "elevation_m": 42,
        "slope_style": "stepped",
        "grade_pct": 12,
        "base_seconds_from_home": 300,
        "kind": "third_space",
    },
    "river_pier": {
        "elevation_m": 0,
        "slope_style": "stepped",
        "grade_pct": 8,
        "base_seconds_from_home": 220,
        "kind": "third_space",
    },
    "blank_grove": {
        "elevation_m": 26,
        "slope_style": "gentle",
        "grade_pct": 6,
        "base_seconds_from_home": 205,
        "kind": "third_space",
    },
}

THEME_SPOT_NAMES: dict[str, dict[str, str]] = {
    "coastal": {
        "home": "海坡小屋",
        "bakery_corner": "拐角海盐面包铺",
        "old_bookshop": "潮汐旧书铺",
        "coin_laundromat": "夜灯自助烘衣房",
        "hillside_overlook": "灯塔上坡眺望台",
        "river_pier": "老防波堤渡口",
        "blank_grove": "老榕树下留白空坪",
    },
    "mountain": {
        "home": "山腰木檐小屋",
        "bakery_corner": "拐角窑烤面包铺",
        "old_bookshop": "松阴旧书铺",
        "coin_laundromat": "山街暖风烘衣房",
        "hillside_overlook": "云岭石阶眺望台",
        "river_pier": "溪谷木栈渡口",
        "blank_grove": "老杉树下留白空坪",
    },
    "residential": {
        "home": "安静巷尾小屋",
        "bakery_corner": "拐角热炉面包铺",
        "old_bookshop": "檐下旧书铺",
        "coin_laundromat": "街角自助烘衣房",
        "hillside_overlook": "公园坡顶眺望台",
        "river_pier": "运河石阶水岸",
        "blank_grove": "老槐树下留白空坪",
    },
    "rural": {
        "home": "田埂瓦檐小屋",
        "bakery_corner": "村口麦香面包铺",
        "old_bookshop": "仓房旧书铺",
        "coin_laundromat": "镇口自助烘衣房",
        "hillside_overlook": "茶坡高岗眺望台",
        "river_pier": "小河木桥渡口",
        "blank_grove": "老樟树下留白空坪",
    },
    "urban": {
        "home": "老洋楼顶层小屋",
        "bakery_corner": "巷口手作面包铺",
        "old_bookshop": "转角独立旧书铺",
        "coin_laundromat": "深巷自助烘衣房",
        "hillside_overlook": "高架天台眺望台",
        "river_pier": "滨水老码头",
        "blank_grove": "老梧桐下留白空坪",
    },
}

_LOCATION_ALIASES: dict[str, str] = {
    "home": "home",
    "at_home": "home",
    "home_living": "home",
    "home/bedroom": "home",
    "home/living": "home",
    "home/living_room": "home",
    "home/study": "home",
    "home/kitchen": "home",
    "home/kitchenette": "home",
    "home/study_nook": "home",
    "home/entryway": "home",
    "home/porch": "home",
    "home/yard": "home",
    "home/veranda": "home",
    "home/balcony": "home",
    "porch": "home",
    "yard": "home",
    "courtyard": "home",
    "veranda": "home",
    "room": "home",
    "bakery": "bakery_corner",
    "bakery_corner": "bakery_corner",
    "street_corner": "bakery_corner",
    "slope_corner": "bakery_corner",
    "apothecary": "bakery_corner",
    "cafe": "bakery_corner",
    "diner": "bakery_corner",
    "convenience_store": "bakery_corner",
    "flower_shop": "bakery_corner",
    "general_store": "bakery_corner",
    "barn_store": "bakery_corner",
    "farmers_market": "bakery_corner",
    "market": "bakery_corner",
    "coffee_stand": "bakery_corner",
    "arcade_plaza": "bakery_corner",
    "main_street": "bakery_corner",
    "street_front": "bakery_corner",
    "nearby_street": "bakery_corner",
    "street_1": "bakery_corner",
    "street_2": "bakery_corner",
    "street_4": "bakery_corner",
    "bookstore": "old_bookshop",
    "bookshop": "old_bookshop",
    "old_bookshop": "old_bookshop",
    "craft_shop": "old_bookshop",
    "home_goods_store": "old_bookshop",
    "stationery_store": "old_bookshop",
    "library": "old_bookshop",
    "reading_point": "old_bookshop",
    "school": "old_bookshop",
    "laundromat": "coin_laundromat",
    "coin_laundromat": "coin_laundromat",
    "community_center": "coin_laundromat",
    "inn": "coin_laundromat",
    "overlook": "hillside_overlook",
    "hillside_overlook": "hillside_overlook",
    "hillside": "hillside_overlook",
    "park": "hillside_overlook",
    "viewpoint": "hillside_overlook",
    "observatory": "hillside_overlook",
    "lighthouse": "hillside_overlook",
    "cape_lighthouse": "hillside_overlook",
    "hiking_trail": "hillside_overlook",
    "cedar_trail": "hillside_overlook",
    "terrace_meadow": "hillside_overlook",
    "crossing_terrace": "hillside_overlook",
    "playground": "hillside_overlook",
    "balcony": "hillside_overlook",
    "street_5": "hillside_overlook",
    "pier": "river_pier",
    "riverside": "river_pier",
    "river_pier": "river_pier",
    "seawall": "river_pier",
    "beach": "river_pier",
    "boat_landing": "river_pier",
    "lakeside_pier": "river_pier",
    "arched_bridge_garden": "river_pier",
    "canal_walk": "river_pier",
    "reed_boardwalk": "river_pier",
    "hot_spring": "river_pier",
    "onsen": "river_pier",
    "spring_pavilion": "river_pier",
    "station": "river_pier",
    "street_3": "river_pier",
    "\u0066\u0069\u0073\u0068_market": "river_pier",
    "grove": "blank_grove",
    "blank_grove": "blank_grove",
    "shrine": "blank_grove",
    "farm": "blank_grove",
    "harvest_shed": "blank_grove",
}

_SAFE_SPOT_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,47}$")

ADJACENT_EDGE_SPECS: dict[tuple[str, str], dict[str, Any]] = {
    ("bakery_corner", "home"): {
        "base_seconds": 140,
        "slope_style": "gentle",
        "shortcut_id": "moss_home_bakery",
        "shortcut_name_cn": "墙根青苔近道（家与面包铺之间）",
    },
    ("coin_laundromat", "home"): {
        "base_seconds": 150,
        "slope_style": "gentle",
        "shortcut_id": "moss_home_laundromat",
        "shortcut_name_cn": "旧石板排水沟捷径（家与烘衣房之间）",
    },
    ("bakery_corner", "old_bookshop"): {
        "base_seconds": 135,
        "slope_style": "gentle",
        "shortcut_id": "moss_bakery_bookshop",
        "shortcut_name_cn": "窄檐串巷近路（面包铺与旧书铺之间）",
    },
    ("blank_grove", "old_bookshop"): {
        "base_seconds": 165,
        "slope_style": "gentle",
        "shortcut_id": "moss_bookshop_grove",
        "shortcut_name_cn": "砖墙野蕨小径（旧书铺与留白空坪之间）",
    },
    ("blank_grove", "hillside_overlook"): {
        "base_seconds": 210,
        "slope_style": "stepped",
        "shortcut_id": "moss_grove_overlook",
        "shortcut_name_cn": "半山青苔石阶（留白空坪与眺望台之间）",
    },
    ("coin_laundromat", "river_pier"): {
        "base_seconds": 190,
        "slope_style": "stepped",
        "shortcut_id": "moss_laundromat_pier",
        "shortcut_name_cn": "旧石坎斜坡近道（烘衣房与渡口之间）",
    },
    ("bakery_corner", "river_pier"): {
        "base_seconds": 205,
        "slope_style": "stepped",
        "shortcut_id": "moss_bakery_pier",
        "shortcut_name_cn": "邮筒旁下坡捷径（面包铺与渡口之间）",
    },
    ("hillside_overlook", "old_bookshop"): {
        "base_seconds": 240,
        "slope_style": "stepped",
        "shortcut_id": "moss_bookshop_overlook",
        "shortcut_name_cn": "老电线杆后山石径（旧书铺与眺望台之间）",
    },
}

_LAUNDROMAT_POCKET_POOL: tuple[Optional[dict[str, Any]], ...] = (
    {
        "item_id": "receipt_stub",
        "name_cn": "旧书铺泛黄小票",
        "paper_like": True,
        "note_cn": "口袋深处摸出半张旧书铺小票，被烘衣机余温烤得微卷。",
    },
    {
        "item_id": "spare_button",
        "name_cn": "棕色备用木扣",
        "paper_like": False,
        "note_cn": "一颗磨圆了边角的木扣安静躺在口袋底，摸起来温温的。",
    },
    None,
    {
        "item_id": "dry_leaf",
        "name_cn": "烘脆的梧桐干叶",
        "paper_like": True,
        "note_cn": "不知哪天顺手塞进兜里的树叶，烘完后带着干爽的草木味。",
    },
    {
        "item_id": "ten_yen_coin",
        "name_cn": "十日元旧硬币",
        "paper_like": False,
        "note_cn": "滚筒停稳后在口袋缝里摸到一枚旧硬币，刚好够下次再多烘几分钟。",
    },
)

FAVOR_KIND_LABELS: dict[str, str] = {
    "return_umbrella": "归还借来的旧伞",
    "watch_stall": "帮忙看顾一会儿铺面",
    "bring_ginger_tea": "顺路带去一杯热姜茶",
    "share_spare_book": "顺手分享一本闲置旧书",
    "return_milk_bottle": "把洗净的玻璃奶瓶放回木箱",
    "help_carry_flour": "搭手拎进一袋面粉",
    "clean_cat_bowl": "顺手替巷口换了干净猫水碗",
}

KEEPER_SELF_RESERVED_CODE = "KEEPER_SELF_RESERVED"
KEEPER_SELF_RESERVED_DISPLAY_CN = "店主自留 · 暂不出售"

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
    "\u869d",
    "\u86e4",
    "\u9c8d",
    "\u9cd7",
    "\u523a\u8eab",
    "\u4e09\u6587",
    "\u91d1\u67aa",
)

_FORBIDDEN_ENGLISH_MEAT_WORDS: frozenset[str] = frozenset({
    "\u006d\u0061\u0063\u006b\u0065\u0072\u0065\u006c",
    "\u0070\u006f\u0072\u006b",
    "\u0062\u0065\u0065\u0066",
    "\u0063\u0068\u0069\u0063\u006b\u0065\u006e",
    "\u0063\u0068\u0069\u0063\u006b\u0065\u006e\u0073",
    "\u0064\u0075\u0063\u006b",
    "\u0064\u0075\u0063\u006b\u0073",
    "\u0074\u0075\u0072\u006b\u0065\u0079",
    "\u0074\u0075\u0072\u006b\u0065\u0079\u0073",
    "\u0068\u0061\u006d",
    "\u0068\u0061\u006d\u0073",
    "\u006d\u0075\u0074\u0074\u006f\u006e",
    "\u0076\u0065\u0061\u006c",
    "\u0076\u0065\u006e\u0069\u0073\u006f\u006e",
    "\u0073\u0068\u0072\u0069\u006d\u0070",
    "\u0073\u0068\u0072\u0069\u006d\u0070\u0073",
    "\u0063\u0072\u0061\u0062",
    "\u0063\u0072\u0061\u0062\u0073",
    "\u0073\u0065\u0061\u0066\u006f\u006f\u0064",
    "\u0062\u0061\u0063\u006f\u006e",
    "\u0073\u0061\u006c\u006d\u006f\u006e",
    "\u0074\u0075\u006e\u0061",
    "\u0063\u006f\u0064",
    "\u0065\u0065\u006c",
    "\u0073\u0061\u0072\u0064\u0069\u006e\u0065",
    "\u0073\u0061\u0072\u0064\u0069\u006e\u0065\u0073",
    "\u0074\u0072\u006f\u0075\u0074",
    "\u0073\u0061\u0075\u0073\u0061\u0067\u0065",
    "\u0073\u0061\u0075\u0073\u0061\u0067\u0065\u0073",
    "\u0073\u0061\u006c\u0061\u006d\u0069",
    "\u0070\u0065\u0070\u0070\u0065\u0072\u006f\u006e\u0069",
    "\u0070\u0072\u006f\u0073\u0063\u0069\u0075\u0074\u0074\u006f",
    "\u0073\u0074\u0065\u0061\u006b",
    "\u0073\u0074\u0065\u0061\u006b\u0073",
    "\u006c\u0061\u006d\u0062",
    "\u0066\u0069\u0073\u0068",
    "\u006d\u0065\u0061\u0074",
    "\u006d\u0065\u0061\u0074\u0073",
    "\u0070\u006f\u0075\u006c\u0074\u0072\u0079",
    "\u0070\u0072\u0061\u0077\u006e",
    "\u0070\u0072\u0061\u0077\u006e\u0073",
    "\u0073\u0071\u0075\u0069\u0064",
    "\u0063\u0061\u006c\u0061\u006d\u0061\u0072\u0069",
    "\u006f\u0063\u0074\u006f\u0070\u0075\u0073",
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
    "\u0073\u0061\u0073\u0068\u0069\u006d\u0069",
})


#: Canonical location / catalog IDs are structural slugs, never food names.  They are
#: stripped before the plant-based hygiene scan so e.g. the procedural morning-market
#: slug (``\u0066\u0069\u0073\u0068_market``) keeps working for shops, keepsakes and
#: orders, while real non-vegetarian dish names/descriptions remain strictly blocked.
_CANONICAL_SHOP_ID_RE = re.compile(
    r"shop_(?:item|slot):([A-Za-z0-9._-]+):"
    r"(?:food|ingredient|drink|reading|daily|furnish|snack):[A-Za-z0-9]+"
)
WHITELISTED_LOCATION_SLUGS: tuple[str, ...] = ("\u0066\u0069\u0073\u0068_market",)
_WHITELISTED_SLUG_RE = re.compile(
    r"(?<![A-Za-z0-9])(?:"
    + "|".join(re.escape(s) for s in WHITELISTED_LOCATION_SLUGS)
    + r")(?:[_-][0-9]{1,3})?(?![A-Za-z0-9])",
    re.IGNORECASE,
)


def strip_canonical_location_ids(text: str) -> str:
    """Remove canonical shop/location ID slugs before running food-name hygiene scans."""
    if not text:
        return ""
    reduced = _CANONICAL_SHOP_ID_RE.sub(lambda m: f" {m.group(1)} ", str(text))
    return _WHITELISTED_SLUG_RE.sub(" ", reduced)


def _contains_meat_or_seafood(text: str) -> bool:
    if not text:
        return False
    text = strip_canonical_location_ids(text)
    if any(tok in text for tok in _FORBIDDEN_MEAT_SEAFOOD_TOKENS):
        return True
    words = re.findall(r"[a-z]+", text.lower())
    return any(w in _FORBIDDEN_ENGLISH_MEAT_WORDS for w in words)


def _stable_keepsake_item_id(spot_id: str, category: str, title_cn: str) -> str:
    digest = hashlib.sha256(f"{spot_id}|{category}|{title_cn}".encode("utf-8")).hexdigest()[:8]
    return f"shop_item:{spot_id}:{category}:{digest}"


KEEPER_OBSESSION_PROFILES: tuple[dict[str, Any], ...] = (
    {
        "keeper_regular_id": "auntie_lin",
        "spot_id": "bakery_corner",
        "obsession_label_cn": "攒着山里果木熏干的桂花罐与粗陶老面麦芽罐",
        "reserved_item_id": _stable_keepsake_item_id("bakery_corner", "daily", "店主自留 · 老面麦芽罐"),
        "reserved_item_title_cn": "店主自留 · 老面麦芽罐",
        "reserved_status_cn": KEEPER_SELF_RESERVED_DISPLAY_CN,
        "swap_want_cn": "晒干的秋日桂花罐或山野风干木玫瑰枝",
        "swap_item_refs": (
            "dried_osmanthus_jar",
            "dried_wood_rose",
            "mountain_herb_bundle",
            "autumn_malt_starter",
        ),
    },
    {
        "keeper_regular_id": "uncle_zhou",
        "spot_id": "old_bookshop",
        "obsession_label_cn": "收集早年活字排印的绝版旧诗集与手工木刻藏书票",
        "reserved_item_id": _stable_keepsake_item_id("old_bookshop", "reading", "店主自留 · 绝版旧诗集"),
        "reserved_item_title_cn": "店主自留 · 绝版旧诗集",
        "reserved_status_cn": KEEPER_SELF_RESERVED_DISPLAY_CN,
        "swap_want_cn": "早年地方诗刊散页或手绘木刻藏书票",
        "swap_item_refs": (
            "rare_poetry_chapbook",
            "woodcut_exlibris",
            "vintage_zine_issue",
            "handbound_verse_notes",
        ),
    },
    {
        "keeper_regular_id": "student_chen",
        "spot_id": "coin_laundromat",
        "obsession_label_cn": "搜集停产铁盒装炭笔与老车站速写明信片",
        "reserved_item_id": _stable_keepsake_item_id("coin_laundromat", "daily", "店主自留 · 停产铁盒炭笔组"),
        "reserved_item_title_cn": "店主自留 · 停产铁盒炭笔组",
        "reserved_status_cn": KEEPER_SELF_RESERVED_DISPLAY_CN,
        "swap_want_cn": "空白棉浆水彩卡纸或老车站速写明信片",
        "swap_item_refs": (
            "cotton_watercolor_card",
            "station_sketch_postcard",
            "vintage_charcoal_tin",
        ),
    },
    {
        "keeper_regular_id": "feeder_su",
        "spot_id": "blank_grove",
        "obsession_label_cn": "留存压平的四时树叶标本与风干草木花枝",
        "reserved_item_id": _stable_keepsake_item_id("blank_grove", "daily", "店主自留 · 压箱底风干木玫瑰"),
        "reserved_item_title_cn": "店主自留 · 压箱底风干木玫瑰",
        "reserved_status_cn": KEEPER_SELF_RESERVED_DISPLAY_CN,
        "swap_want_cn": "干净粗麻布束口袋或晒透的松果标本",
        "swap_item_refs": (
            "linen_pouch",
            "dried_pinecone_specimen",
            "pressed_ginkgo_card",
        ),
    },
    {
        "keeper_regular_id": "keeper_he",
        "spot_id": "river_pier",
        "obsession_label_cn": "珍藏老渡船黄铜旧船牌与陈年粗陶焙茶盅",
        "reserved_item_id": _stable_keepsake_item_id("river_pier", "daily", "店主自留 · 老渡口粗陶焙茶盅"),
        "reserved_item_title_cn": "店主自留 · 老渡口粗陶焙茶盅",
        "reserved_status_cn": KEEPER_SELF_RESERVED_DISPLAY_CN,
        "swap_want_cn": "高山老姜干片或手抄潮汐风向旧历",
        "swap_item_refs": (
            "dried_ginger_slices",
            "handcopied_tide_almanac",
            "roasted_twig_tea_pack",
        ),
    },
)

KEEPER_OBSESSION_BY_REGULAR_ID: dict[str, dict[str, Any]] = {
    row["keeper_regular_id"]: row for row in KEEPER_OBSESSION_PROFILES
}

MAX_KEEPER_DESIRE_CHALLENGES = 16
MAX_STREET_TEMPTATION_WITNESSES = 24
MAX_SECRET_GROVE_WITNESSES = 16
MAX_PLAZA_MILESTONE_WITNESSES = 16

VALID_KEEPER_CHALLENGE_MODES: tuple[str, ...] = (
    "swap_offer",
    "courtesy_ask",
    "bookbox_clue",
    "cash_bid",
)
VALID_TEMPTATION_OUTCOMES: tuple[str, ...] = (
    "spotted",
    "resisted",
    "slipped_up",
    "partner_treat",
)
VALID_SECRET_GROVE_GLINT_KINDS: tuple[str, ...] = (
    "grove_lantern",
    "hidden_stone_cache",
    "drifting_book_map",
    "moss_shortcut_trace",
)
VALID_TERRITORY_MODES: tuple[str, ...] = (
    "shared_open",
    "private_nook",
    "invited_peek",
)
VALID_PLAZA_SHOWCASE_KINDS: tuple[str, ...] = (
    "plaza_gathering",
    "bookshop_window",
    "tea_tasting_table",
    "candlelight_evening",
)

_FORBIDDEN_PRONOUN_TOKENS: tuple[str, ...] = (
    "\u5979",
    "\u4ed6",
    "\u5343\u4ee3",
    "\u5176\u4ed6",
    "\u4ed6\u4eec",
)

PLANT_BASED_STREET_TEMPTATIONS: tuple[dict[str, Any], ...] = (
    {
        "temptation_id": "sea_salt_olive_roll",
        "item_name_cn": "橄榄油海盐小卷",
        "spot_id": "bakery_corner",
        "price_jpy": 220,
        "scent_cue_cn": "刚出炉的麦香混着海盐暖气从面包铺门缝飘到街角。",
        "plant_based": True,
    },
    {
        "temptation_id": "roasted_chestnut_soy_latte",
        "item_name_cn": "炭烤糖栗配热豆乳",
        "spot_id": "bakery_corner",
        "price_jpy": 260,
        "scent_cue_cn": "糖炒栗子的焦甜配着热豆乳微汽，在微凉傍晚格外勾人。",
        "plant_based": True,
    },
    {
        "temptation_id": "osmanthus_oat_cookie",
        "item_name_cn": "桂花燕麦酥饼",
        "spot_id": "old_bookshop",
        "price_jpy": 200,
        "scent_cue_cn": "旧书铺邻摊烤盘刚掀开，桂花和焙香燕麦的气味漫过骑楼。",
        "plant_based": True,
    },
    {
        "temptation_id": "roasted_barley_ginger_tea",
        "item_name_cn": "黑糖老姜热麦茶",
        "spot_id": "river_pier",
        "price_jpy": 180,
        "scent_cue_cn": "渡口茶亭炉上咕嘟温着老姜黑糖麦茶，白雾卷着辛甜飘过木阶。",
        "plant_based": True,
    },
    {
        "temptation_id": "red_bean_mochi_toast",
        "item_name_cn": "红豆糯米烤吐司",
        "spot_id": "coin_laundromat",
        "price_jpy": 240,
        "scent_cue_cn": "烘衣房斜对角的炭烤小窗飘来红豆和焦脆吐司的暖香。",
        "plant_based": True,
    },
)

PLANT_BASED_STREET_TEMPTATION_BY_ID: dict[str, dict[str, Any]] = {
    row["temptation_id"]: row for row in PLANT_BASED_STREET_TEMPTATIONS
}

REGULAR_BLUEPRINTS: tuple[dict[str, Any], ...] = (
    {
        "regular_id": "auntie_lin",
        "name_cn": "拐角面包铺林姨",
        "role_cn": "拐角面包铺店主",
        "home_spot": "bakery_corner",
        "courtesy_cn": "面包铺多留一只刚出炉的盐卷",
        "keeper_obsession": KEEPER_OBSESSION_BY_REGULAR_ID["auntie_lin"],
        "causes": (
            "清晨炉火刚升稳",
            "檐口挂起雨帘前",
            "面粉袋刚拆开半口",
            "傍晚风里带了点凉意",
        ),
        "actions": (
            "林姨把烤盘轻轻叩在木案上",
            "林姨擦净玻璃柜上的水雾",
            "林姨在门边挂好牛皮纸余粮袋",
            "林姨顺手翻了翻门外小黑板",
        ),
        "tails": (
            "巷口飘出一阵暖烘烘的麦香",
            "路过的人都会下意识放慢半步",
            "纸袋口折得整整齐齐",
            "炉子边留着一点不刺眼的暖光",
        ),
    },
    {
        "regular_id": "uncle_zhou",
        "name_cn": "旧书铺周叔",
        "role_cn": "旧书铺店主",
        "home_spot": "old_bookshop",
        "courtesy_cn": "旧书铺帮你把要找的画册先压在柜台下",
        "keeper_obsession": KEEPER_OBSESSION_BY_REGULAR_ID["uncle_zhou"],
        "causes": (
            "午后光影斜过木书架",
            "刚收来一捆旧杂志",
            "傍晚合上第一扇木门板前",
            "巷子刚安静下来",
        ),
        "actions": (
            "周叔用棉布掸去书脊浮灰",
            "周叔给旧画册夹上泛黄纸签",
            "周叔提着搪瓷壶替巷侧猫碗添水",
            "周叔戴着老花镜誊抄借阅目录",
        ),
        "tails": (
            "门口风铃偶尔轻响一声",
            "屋里满是晒过太阳的旧纸气味",
            "墙根那只小碗始终干干净净",
            "柜台角压着几张整齐的书单",
        ),
    },
    {
        "regular_id": "student_chen",
        "name_cn": "夜班烘衣房小陈",
        "role_cn": "夜班烘衣房常客",
        "home_spot": "coin_laundromat",
        "courtesy_cn": "烘衣房角落多留一只暖烘烘的折叠凳",
        "keeper_obsession": KEEPER_OBSESSION_BY_REGULAR_ID["student_chen"],
        "causes": (
            "滚筒刚转到慢速散热档",
            "晚班收工后的深巷风凉",
            "玻璃门外路灯亮成一排",
            "等衣服烘干的这二十分钟",
        ),
        "actions": (
            "小陈靠在暖气口边速写窗外屋脊",
            "小陈把帆布包垫在膝头改草图",
            "小陈听着衣物翻滚声发了一会儿呆",
            "小陈顺手把散落的杂志码回长凳角",
        ),
        "tails": (
            "铅笔沙沙声混在低沉机器声里",
            "屋里弥漫着温和的皂粉气息",
            "谁进来都不打扰彼此的安静",
            "窗玻璃上浮着一层柔软白雾",
        ),
    },
    {
        "regular_id": "feeder_su",
        "name_cn": "巷口喂猫的苏姐",
        "role_cn": "巷口熟脸街坊",
        "home_spot": "blank_grove",
        "courtesy_cn": "巷口顺手帮你留意那只橘猫常晒太阳的墙头",
        "keeper_obsession": KEEPER_OBSESSION_BY_REGULAR_ID["feeder_su"],
        "causes": (
            "天刚蒙蒙亮起风时",
            "傍晚炊烟散在坡巷上空",
            "雨点变小刚停的间隙",
            "老树影子拉长到石阶边",
        ),
        "actions": (
            "苏姐蹲在树根旁收起吃空的纸碟",
            "苏姐轻轻敲了敲塑料盒边缘",
            "苏姐往避雨瓦片下放了一小把干粮",
            "苏姐拿干布抹了抹石阶上的积水",
        ),
        "tails": (
            "矮墙后立刻探出两只警觉的猫耳",
            "巷口地面收拾得不留一点碎屑",
            "熟人经过时会自然点个头",
            "风吹过树梢落下一两片干叶",
        ),
    },
    {
        "regular_id": "keeper_he",
        "name_cn": "渡口茶亭何叔",
        "role_cn": "渡口茶亭看亭人",
        "home_spot": "river_pier",
        "courtesy_cn": "雨天路过渡口时茶亭多温着半杯姜茶",
        "keeper_obsession": KEEPER_OBSESSION_BY_REGULAR_ID["keeper_he"],
        "causes": (
            "清晨风面还算平整",
            "渡船汽笛刚在远岸响过",
            "雨丝斜斜打湿木亭栏杆",
            "水色在暮色里沉下来",
        ),
        "actions": (
            "何叔把粗瓷茶壶挪到小炉边保温",
            "何叔擦净木牌上的下一班船时刻",
            "何叔搬出两只干爽竹凳放在檐下",
            "何叔望了望坡顶方向的风色",
        ),
        "tails": (
            "水汽里混着淡淡老姜和焙茶香",
            "等船的人不必买什么也能歇脚",
            "岸边缆绳随水波轻晃",
            "亭角那盏暖黄灯泡很早就亮着",
        ),
    },
)

REGULAR_BY_ID: dict[str, dict[str, Any]] = {
    row["regular_id"]: row for row in REGULAR_BLUEPRINTS
}


class V05LivingTownError(Exception):
    """Domain/validation error carrying HTTP status code and machine reason code."""

    def __init__(self, status_code: int, reason_code: str, detail: str = "") -> None:
        super().__init__(detail or reason_code)
        self.status_code = int(status_code)
        self.reason_code = str(reason_code)
        self.detail = str(detail or reason_code)
        self.message = self.detail


def _strip_emojis_and_ctrl(text: str, max_len: int = 120) -> str:
    cleaned_chars: list[str] = []
    for ch in text:
        cat = unicodedata.category(ch)
        if cat == "So" or cat.startswith("C"):
            continue
        cleaned_chars.append(ch)
    return "".join(cleaned_chars).strip()[:max_len]


def _validate_clean_text(
    raw: Any,
    *,
    field_name: str,
    min_len: int,
    max_len: int,
) -> str:
    if raw is None:
        if min_len > 0:
            raise V05LivingTownError(400, "INVALID_FIELDS", f"Field {field_name!r} is required")
        return ""
    if not isinstance(raw, str):
        raise V05LivingTownError(400, "INVALID_FIELDS", f"Field {field_name!r} must be a string")
    cleaned_chars: list[str] = []
    for ch in raw:
        cat = unicodedata.category(ch)
        if cat == "So" or cat.startswith("C"):
            continue
        cleaned_chars.append(ch)
    cleaned = "".join(cleaned_chars).strip()
    if len(cleaned) < min_len:
        raise V05LivingTownError(
            400,
            "INVALID_FIELDS",
            f"Field {field_name!r} must be at least {min_len} characters",
        )
    if len(cleaned) > max_len:
        raise V05LivingTownError(
            400,
            "INVALID_FIELDS",
            f"Field {field_name!r} must be at most {max_len} characters",
        )
    return cleaned


def _validate_operation_key(operation_key: Any) -> Optional[str]:
    if operation_key is None:
        return None
    if not isinstance(operation_key, str):
        raise V05LivingTownError(400, "INVALID_FIELDS", "Field 'operation_key' must be a string")
    cleaned = _strip_emojis_and_ctrl(operation_key, 128)
    if len(operation_key.strip()) > 128:
        raise V05LivingTownError(400, "INVALID_FIELDS", "Field 'operation_key' is too long")
    return cleaned or None


def _normalize_author_side(actor_side: Any) -> str:
    norm = str(actor_side or "partner").strip().lower()
    if norm == "her":
        norm = "subject"
    if norm not in ("partner", "subject"):
        raise V05LivingTownError(403, "FORBIDDEN_ACTOR_SIDE", f"Unsupported actor_side: {actor_side!r}")
    return norm


def _parse_now(now_iso: Optional[str]) -> datetime:
    return season_pulse.parse_iso_to_default_tz(now_iso)


def _format_iso(dt: datetime) -> str:
    return dt.isoformat(timespec="seconds")


def _state_path(day_root: Path | str) -> Path:
    return Path(day_root).joinpath(*STATE_REL_PATH)


def _is_symlink_or_reparse(path: Path) -> bool:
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


def _read_json_safe(path: Path) -> Optional[dict[str, Any]]:
    try:
        if _is_symlink_or_reparse(path) or not path.is_file():
            return None
        doc = json.loads(path.read_text(encoding="utf-8"))
        return doc if isinstance(doc, dict) else None
    except (OSError, ValueError, TypeError):
        return None


def _assert_no_symlink_chain(day_root: Path, target_file: Path) -> None:
    lock_file = Path(str(target_file) + ".lock")
    for label, cand in (
        ("day_root", day_root),
        ("world directory", target_file.parent),
        ("state file", target_file),
        ("state lock", lock_file),
    ):
        if _is_symlink_or_reparse(cand):
            raise V05LivingTownError(400, "UNSAFE_SYMLINK", f"{label} must not be a symlink")
    for label, cand in (
        ("world directory", target_file.parent),
        ("state file", target_file),
        ("state lock", lock_file),
    ):
        if not _is_within_realpath(day_root, cand):
            raise V05LivingTownError(400, "UNSAFE_SYMLINK", f"{label} escapes day_root")


def _assert_town_paths_safe(day_root: Path | str) -> tuple[Path, Path]:
    raw_root = Path(day_root)
    if _is_symlink_or_reparse(raw_root):
        raise V05LivingTownError(400, "UNSAFE_SYMLINK", "day_root must not be a symlink")
    try:
        resolved_root = _instance_paths.resolve_instance_paths(raw_root).day_root
    except Exception:
        resolved_root = raw_root
    _assert_no_symlink_chain(raw_root, _state_path(raw_root))
    if resolved_root != raw_root:
        _assert_no_symlink_chain(resolved_root, _state_path(resolved_root))
    return raw_root, resolved_root


def _truncate_utf8(text: str, max_bytes: int) -> str:
    if max_bytes <= 0 or not text:
        return ""
    raw = text.encode("utf-8")
    if len(raw) <= max_bytes:
        return text
    out_chars: list[str] = []
    used = 0
    for ch in text:
        ch_len = len(ch.encode("utf-8"))
        if used + ch_len > max_bytes:
            break
        out_chars.append(ch)
        used += ch_len
    return "".join(out_chars)


def _reconcile_operation_key(
    state: Mapping[str, Any],
    op_key: Optional[str],
    payload_hash: str,
) -> Optional[dict[str, Any]]:
    if not op_key:
        return None
    ops = state.get("applied_ops")
    if not isinstance(ops, Mapping):
        return None
    existing = ops.get(op_key)
    if not isinstance(existing, Mapping):
        return None
    if str(existing.get("payload_hash") or "") != payload_hash:
        raise V05LivingTownError(
            409,
            "OPERATION_KEY_CONFLICT",
            f"operation_key {op_key!r} already used with a different payload",
        )
    receipt = existing.get("receipt")
    if isinstance(receipt, Mapping):
        out = copy.deepcopy(dict(receipt))
        out["idempotent_replay"] = True
        out["operation_key"] = op_key
        out["llm_calls"] = 0
        return out
    return {"ok": True, "idempotent_replay": True, "operation_key": op_key, "llm_calls": 0}


def _store_operation_receipt(
    state: dict[str, Any],
    op_key: Optional[str],
    payload_hash: str,
    receipt: Mapping[str, Any],
) -> None:
    if not op_key:
        return
    ops = state.setdefault("applied_ops", {})
    order = state.setdefault("applied_op_order", [])
    if op_key in order:
        order.remove(op_key)
    order.append(op_key)
    ops[op_key] = {
        "payload_hash": payload_hash,
        "receipt": copy.deepcopy(dict(receipt)),
    }
    while len(order) > MAX_APPLIED_OPS:
        evicted = order.pop(0)
        ops.pop(evicted, None)


def _atomic_write_json(day_root: Path, target_file: Path, payload: Mapping[str, Any]) -> None:
    _assert_no_symlink_chain(day_root, target_file)
    target_file.parent.mkdir(parents=True, exist_ok=True)
    serialized = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    raw_bytes = serialized.replace("\r\n", "\n").encode("utf-8")
    tmp_name = f".{target_file.name}.{os.getpid()}.{secrets.token_hex(6)}.tmp"
    tmp_path = target_file.parent / tmp_name
    try:
        with open(tmp_path, "wb") as fh:
            fh.write(raw_bytes)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, target_file)
    except Exception:
        try:
            if tmp_path.exists():
                tmp_path.unlink()
        except OSError:
            pass
        raise


def _normalize_theme(raw: Any) -> str:
    if isinstance(raw, str):
        low = raw.strip().lower()
        for t in VALID_THEMES:
            if low == t or low.startswith(f"{t}_") or low.endswith(f"_{t}"):
                return t
        if "coast" in low or "sea" in low or "harbor" in low:
            return "coastal"
        if "mount" in low or "hill" in low or "valley" in low:
            return "mountain"
        if "rural" in low or "village" in low or "farm" in low:
            return "rural"
        if "urban" in low or "city" in low or "metro" in low:
            return "urban"
        if "resid" in low or "suburb" in low or "alley" in low:
            return "residential"
    return "coastal"


def _normalize_spot_id(raw: Any, *, allow_away: bool = False, default: str = "home") -> str:
    area_hint: Optional[str] = None
    if isinstance(raw, Mapping):
        raw_area = raw.get("area_id")
        if isinstance(raw_area, str) and raw_area.strip():
            area_hint = raw_area.strip().lower()
        for k in ("location_id", "place_id", "spot_id", "current_place_id", "id"):
            if raw.get(k):
                raw = raw.get(k)
                break
    if isinstance(raw, str):
        key = raw.strip().lower()
        if allow_away and key in ("away", "away_outside"):
            return "away"
        if key in _LOCATION_ALIASES:
            return _LOCATION_ALIASES[key]
        if key in VALID_SPOT_IDS:
            return key
        if "/" in key:
            p_part, a_part = key.split("/", 1)
            p_part = p_part.strip()
            a_part = a_part.strip()
            if p_part == "home" and _SAFE_SPOT_ID_RE.fullmatch(a_part):
                return "home"
        bridge_key = f"{key}/{area_hint}" if area_hint else key
        bridge_entry = (
            _instance_paths.CANONICAL_LOCATION_BRIDGE.get(bridge_key)
            or _instance_paths.CANONICAL_LOCATION_BRIDGE.get(key)
        )
        if bridge_entry is not None:
            mapped_spot = str(bridge_entry.get("v05_spot_id") or "")
            if mapped_spot in VALID_SPOT_IDS:
                return mapped_spot
        # Bounded prefix/token matcher for generated worldgen/procedural location IDs.
        # Unknown gibberish strings remain unmatched and fall through to ``default``.
        if _SAFE_SPOT_ID_RE.fullmatch(key):
            tokens = tuple(tok for tok in re.split(r"[_-]+", key) if tok)
            if key.startswith(("street_", "branch_street_", "main_street", "alley_", "lane_", "road_")) or any(
                t in ("street", "avenue", "promenade", "alley", "lane", "plaza", "arcade") for t in tokens
            ):
                return "bakery_corner"
            if any(t in ("book", "bookstore", "bookshop", "library", "craft", "stationery", "reading", "school") for t in tokens):
                return "old_bookshop"
            if "laundromat" in tokens or "inn" in tokens or key == "community_center" or key.endswith("_community_center"):
                return "coin_laundromat"
            if any(
                t in ("overlook", "viewpoint", "observatory", "lighthouse", "hillside", "hill", "trail", "meadow", "terrace", "park", "playground", "ridge", "peak", "summit")
                for t in tokens
            ):
                return "hillside_overlook"
            if any(
                t in ("pier", "river", "riverside", "lakeside", "lake", "canal", "beach", "shore", "seawall", "harbor", "port", "boat", "landing", "bridge", "boardwalk", "station", "spring", "onsen", "waterfront")
                for t in tokens
            ):
                return "river_pier"
            if any(t in ("grove", "shrine", "temple", "forest", "woods", "farm", "orchard", "garden", "shed") for t in tokens):
                return "blank_grove"
            if any(
                t in ("bakery", "cafe", "coffee", "diner", "store", "shop", "market", "flower", "barn", "apothecary", "stand")
                for t in tokens
            ):
                return "bakery_corner"
            if any(t in ("home", "porch", "yard", "veranda", "courtyard", "bedroom", "kitchen", "kitchenette") for t in tokens):
                return "home"
    return default


def _spot_name_cn(
    theme: str,
    spot_id: str,
    topology_by_spot: Optional[Mapping[str, Any]] = None,
) -> str:
    if spot_id == "away":
        return "暂时外出不在镇上"
    if isinstance(topology_by_spot, Mapping):
        rows = topology_by_spot.get(spot_id)
        if isinstance(rows, list) and rows:
            exact = [r for r in rows if isinstance(r, Mapping) and r.get("location_id") == spot_id]
            for row in exact + [r for r in rows if isinstance(r, Mapping)]:
                if row.get("localized_name") is False:
                    continue
                name = _strip_emojis_and_ctrl(str(row.get("name_cn") or ""), 32)
                if name and not _contains_meat_or_seafood(name):
                    return name
    table = THEME_SPOT_NAMES.get(theme, THEME_SPOT_NAMES["coastal"])
    return table.get(spot_id, spot_id)


def _ctx_topology_by_spot(ctx: Optional[Mapping[str, Any]]) -> Optional[Mapping[str, Any]]:
    if isinstance(ctx, Mapping) and isinstance(ctx.get("topology_by_spot"), Mapping):
        return ctx["topology_by_spot"]
    return None


def _resolve_theme_from_raw(raw: Any) -> Optional[str]:
    """Normalize a raw theme string; procedural aliases return ``None`` (unresolved)."""
    if not isinstance(raw, str) or not raw.strip():
        return None
    low = raw.strip().lower()
    if low in _instance_paths.PROCEDURAL_THEME_ALIASES:
        return None
    return _normalize_theme(low)


def _canonical_edge(spot_a: str, spot_b: str) -> tuple[str, str]:
    return (spot_a, spot_b) if spot_a <= spot_b else (spot_b, spot_a)


def _edge_key(spot_a: str, spot_b: str) -> str:
    a, b = _canonical_edge(spot_a, spot_b)
    return f"{a}__{b}"


def _adjacent_spots_for(spot_id: str) -> list[str]:
    out: list[str] = []
    for a, b in ADJACENT_EDGE_SPECS:
        if a == spot_id:
            out.append(b)
        elif b == spot_id:
            out.append(a)
    return sorted(out)


def _is_rainy(weather: str) -> bool:
    return str(weather).strip().lower() in RAINY_WEATHERS


def _unit_float_or_none(raw: Any) -> Optional[float]:
    """Normalize a 0..1 (or 0..100) numeric body reading; ``None`` when absent/invalid."""
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        return None
    val = float(raw)
    if val != val:  # NaN
        return None
    if val > 1.0:
        val = val / 100.0
    return max(0.0, min(1.0, val))


def _build_regular_overlays_zero_write(
    npcs_doc: Optional[Mapping[str, Any]],
    topology_by_id: Mapping[str, Mapping[str, Any]],
) -> dict[str, dict[str, Any]]:
    """Ch.128: overlay active ``world-package/npcs.json`` adults onto REGULAR_BLUEPRINTS by venue spot."""
    if not isinstance(npcs_doc, Mapping):
        return {}
    rows = npcs_doc.get("npcs")
    if not isinstance(rows, list):
        return {}
    by_spot: dict[str, list[str]] = {}
    for bp in REGULAR_BLUEPRINTS:
        by_spot.setdefault(str(bp["home_spot"]), []).append(str(bp["regular_id"]))
    overlays: dict[str, dict[str, Any]] = {}
    for row in rows[:64]:
        if not isinstance(row, Mapping):
            continue
        if str(row.get("age_classification") or "adult").strip().lower() == "minor":
            continue
        venue_id = str(row.get("home_base_area") or row.get("location_id") or row.get("venue_id") or "").strip().lower()
        if not venue_id or not _SAFE_SPOT_ID_RE.fullmatch(venue_id) or venue_id == "home":
            continue
        name_cn = _strip_emojis_and_ctrl(str(row.get("display_name") or row.get("name") or ""), 24)
        role_cn = _strip_emojis_and_ctrl(str(row.get("public_role") or row.get("role") or ""), 24)
        if not name_cn or _contains_meat_or_seafood(name_cn):
            continue
        if role_cn and _contains_meat_or_seafood(role_cn):
            role_cn = ""
        topo_row = topology_by_id.get(venue_id) if isinstance(topology_by_id, Mapping) else None
        if isinstance(topo_row, Mapping) and topo_row.get("v05_spot_id") in VALID_SPOT_IDS:
            spot = str(topo_row["v05_spot_id"])
            venue_name = str(topo_row.get("name_cn") or "") if topo_row.get("localized_name") is not False else ""
        else:
            spot = _normalize_spot_id(venue_id, default="")
            venue_name = ""
        if spot not in VALID_SPOT_IDS or spot == "home":
            continue
        for rid in by_spot.get(spot, []):
            if rid in overlays:
                continue
            overlays[rid] = {
                "regular_id": rid,
                "world_npc_id": _strip_emojis_and_ctrl(str(row.get("npc_id") or ""), 64),
                "name_cn": name_cn,
                "role_cn": role_cn,
                "venue_id": venue_id,
                "venue_name_cn": venue_name,
                "home_spot": spot,
            }
            break
    return overlays


def _effective_regular_bp(bp: Mapping[str, Any], ctx: Optional[Mapping[str, Any]]) -> dict[str, Any]:
    """Return a REGULAR_BLUEPRINTS row with the active world's npcs.json overlay applied."""
    out = dict(bp)
    overlays = ctx.get("regular_overlays") if isinstance(ctx, Mapping) else None
    ov = overlays.get(str(bp["regular_id"])) if isinstance(overlays, Mapping) else None
    if isinstance(ov, Mapping) and ov.get("name_cn"):
        out["blueprint_name_cn"] = str(bp["name_cn"])
        out["name_cn"] = str(ov["name_cn"])
        if ov.get("role_cn"):
            out["role_cn"] = str(ov["role_cn"])
        out["world_npc_id"] = ov.get("world_npc_id") or None
        out["venue_id"] = ov.get("venue_id") or None
        out["venue_name_cn"] = ov.get("venue_name_cn") or ""
        out["world_overlay"] = True
    else:
        out["world_overlay"] = False
    return out


def regular_id_for_venue_zero_write(
    day_root: Path | str,
    venue_id: str,
    *,
    now_iso: Optional[str] = None,
) -> Optional[str]:
    """Zero-write lookup: which town regular keeps ``venue_id`` (npcs.json overlay first, then spot)."""
    vid = str(venue_id or "").strip().lower()
    if not vid or not _SAFE_SPOT_ID_RE.fullmatch(vid):
        return None
    ctx = _extract_world_context_zero_write(Path(day_root), _parse_now(now_iso))
    overlays = ctx.get("regular_overlays") if isinstance(ctx.get("regular_overlays"), Mapping) else {}
    for rid, ov in overlays.items():
        if isinstance(ov, Mapping) and ov.get("venue_id") == vid:
            return str(rid)
    topo_row = (ctx.get("topology_by_id") or {}).get(vid)
    spot = (
        str(topo_row.get("v05_spot_id"))
        if isinstance(topo_row, Mapping) and topo_row.get("v05_spot_id") in VALID_SPOT_IDS
        else _normalize_spot_id(vid, default="")
    )
    if spot not in VALID_SPOT_IDS or spot == "home":
        return None
    for bp in REGULAR_BLUEPRINTS:
        if bp["home_spot"] == spot:
            return str(bp["regular_id"])
    return None


def _read_subject_sleeping_zero_write(canonical_root: Path, now_dt: datetime) -> bool:
    """Zero-write check of life/v09_daily_living_state.json & body/v08_composable_body_pack.json for deep sleep."""
    life_dir = canonical_root / "life"
    state_file = life_dir / "v09_daily_living_state.json"
    try:
        if canonical_root.is_symlink() or life_dir.is_symlink() or state_file.is_symlink():
            return False
    except OSError:
        return False
    doc = _read_json_safe(state_file)
    if isinstance(doc, Mapping):
        if doc.get("sleeping") is True or doc.get("deep_sleep") is True or doc.get("quiet_sleep") is True:
            return True
        top_prim = str(
            doc.get("primitive") or doc.get("current_primitive") or doc.get("kind") or doc.get("phase") or doc.get("status") or ""
        ).strip().lower()
        if top_prim in ("sleeping", "deep_sleep", "sleep"):
            return True
        for sub_key in (
            "active_override",
            "live_override",
            "last_tick_marker",
            "current_phase",
            "current_block",
            "sleep_state",
            "sleep",
            "routine",
        ):
            sub = doc.get(sub_key)
            if not isinstance(sub, Mapping):
                continue
            sub_sleep = (
                sub.get("sleeping") is True
                or sub.get("deep_sleep") is True
                or sub.get("quiet_sleep") is True
                or str(
                    sub.get("primitive") or sub.get("kind") or sub.get("phase") or sub.get("status") or ""
                ).strip().lower()
                in ("sleeping", "deep_sleep", "sleep")
            )
            if not sub_sleep:
                continue
            if sub_key == "last_tick_marker":
                ticked_raw = sub.get("ticked_at")
                if isinstance(ticked_raw, str) and ticked_raw.strip():
                    try:
                        age_sec = (now_dt - _parse_now(ticked_raw)).total_seconds()
                        if age_sec < -60.0 or age_sec > 14 * 3600:
                            continue
                    except Exception:
                        pass
            else:
                started_raw = sub.get("started_at")
                if isinstance(started_raw, str) and started_raw.strip():
                    try:
                        if _parse_now(started_raw) > now_dt:
                            continue
                    except Exception:
                        pass
                ends_raw = sub.get("ends_at")
                if isinstance(ends_raw, str) and ends_raw.strip():
                    try:
                        if _parse_now(ends_raw) <= now_dt:
                            continue
                    except Exception:
                        pass
            return True

    body_dir = canonical_root / "body"
    body_pack_file = body_dir / "v08_composable_body_pack.json"
    try:
        if body_dir.is_symlink() or body_pack_file.is_symlink() or not body_pack_file.is_file():
            return False
    except OSError:
        return False
    bdoc = _read_json_safe(body_pack_file)
    if not isinstance(bdoc, Mapping):
        return False
    packs = bdoc.get("packs")
    nocturnal = packs.get("nocturnal_emission") if isinstance(packs, Mapping) else None
    sleep_acts = nocturnal.get("sleep_activities") if isinstance(nocturnal, Mapping) else None
    if isinstance(sleep_acts, Mapping):
        for act in sleep_acts.values():
            if not isinstance(act, Mapping):
                continue
            if act.get("woke_at_iso") or act.get("woke_at") or str(act.get("status") or "").strip().lower() in ("woken", "closed", "ended"):
                continue
            started_iso = act.get("started_at_iso") or act.get("started_at")
            if isinstance(started_iso, str) and started_iso.strip():
                try:
                    if _parse_now(started_iso) > now_dt:
                        continue
                except Exception:
                    pass
            planned_wake = act.get("planned_wake_iso") or act.get("ends_at")
            if isinstance(planned_wake, str) and planned_wake.strip():
                try:
                    if _parse_now(planned_wake) <= now_dt:
                        continue
                except Exception:
                    pass
            return True
    return False


def _extract_explicit_v04_season(env: Optional[Mapping[str, Any]]) -> Optional[str]:
    if not isinstance(env, Mapping):
        return None
    norm = season_pulse.normalize_season(env.get("season"))
    if norm is None:
        return None
    if env.get("season_explicit") is True:
        return norm
    if env.get("updated_at") is not None:
        return norm
    if "season_explicit" not in env:
        return norm
    return None


def _extract_world_context_zero_write(
    day_root: Path,
    now_dt: datetime,
    *,
    facing_direction: Optional[str] = None,
    sleeping: Optional[bool] = None,
) -> dict[str, Any]:
    """Read-only inspection of canonical World state, v04 weather & refusal/body files."""
    paths = _instance_paths.resolve_instance_paths(day_root)
    canonical_root = paths.day_root
    world_doc = (
        _read_json_safe(paths.world_state_json)
        or _read_json_safe(canonical_root / "world" / "world_state.json")
        or _read_json_safe(canonical_root / "data" / "world" / "world_state.json")
        or _read_json_safe(canonical_root / "world_state.json")
    )
    nb_doc = _read_json_safe(canonical_root / "world" / "v04_neighborhood_state.json")
    canonical_loc = _instance_paths.read_canonical_world_location_zero_write(canonical_root)

    weather = "clear"
    ground_state: Optional[str] = None
    explicit_season: Optional[str] = None
    theme = "coastal"
    theme_resolved = False
    seed_key = "coastal_default"
    raw_local_bylaws: Optional[Mapping[str, Any]] = None
    fog_streak_days = 0
    resolved_facing = ""
    ext_last_spectacle_date: Optional[str] = None
    explicit_low_tide: Optional[bool] = None
    ext_rain_cleared_at: Optional[str] = None
    ext_minutes_since_rain_cleared: Optional[float] = None
    ext_missed_morning_market: Optional[bool] = None
    ws_sleeping = False
    ta_location_id = (
        str(canonical_loc["v05_spot_id"])
        if canonical_loc.get("found") and canonical_loc.get("v05_spot_id") in VALID_SPOT_IDS
        else "home"
    )
    ta_world_place_id: Optional[str] = None
    if canonical_loc.get("found"):
        raw_cp = str(canonical_loc.get("world_place_id") or "").strip().lower()
        if raw_cp and _SAFE_SPOT_ID_RE.fullmatch(raw_cp):
            ta_world_place_id = raw_cp
    world_name_cn = ""
    topology_places: list[dict[str, Any]] = []
    topology_by_id: dict[str, dict[str, Any]] = {}
    topology_by_spot: dict[str, list[dict[str, Any]]] = {}
    days_lived = 0
    yesterday_gale = False
    rainy_streak_days = 0
    ws_resting = False
    ws_sick = False
    ws_refusal_lock = False
    ws_solo_lock = False
    ws_route_origin: Optional[str] = None
    ws_route_target: Optional[str] = None
    ws_progress_ratio: Optional[float] = None

    if isinstance(nb_doc, Mapping):
        env = nb_doc.get("environment") if isinstance(nb_doc.get("environment"), Mapping) else {}
        if env.get("weather"):
            weather = str(env["weather"]).strip().lower()
        for gkey in ("ground_state", "ground_wetness", "ground"):
            if isinstance(env.get(gkey), str) and str(env.get(gkey)).strip():
                ground_state = str(env.get(gkey)).strip().lower()
                break
        if ground_state is None and isinstance(env.get("ground_by_place"), Mapping):
            vals = [
                str(v or "").strip().lower()
                for v in env["ground_by_place"].values()
                if str(v or "").strip()
            ]
            wet_vals = [v for v in vals if v not in ("dry", "normal")]
            if wet_vals:
                ground_state = wet_vals[0]
            elif vals:
                ground_state = "dry"
        if ground_state is None and env.get("yard_bench_damp") is True:
            ground_state = "damp"
        nb_season = _extract_explicit_v04_season(env)
        if nb_season is not None:
            explicit_season = nb_season
        if isinstance(env.get("fog_streak_days"), int) and not isinstance(env.get("fog_streak_days"), bool):
            fog_streak_days = max(0, int(env["fog_streak_days"]))
        if isinstance(env.get("facing_direction"), str) and env["facing_direction"].strip():
            resolved_facing = env["facing_direction"].strip().lower()
        if isinstance(env.get("low_tide"), bool):
            explicit_low_tide = bool(env["low_tide"])
        elif isinstance(env.get("tide_state") or env.get("tide"), str):
            t_s = str(env.get("tide_state") or env.get("tide") or "").strip().lower()
            if t_s in ("low", "low_tide", "ebb"):
                explicit_low_tide = True
            elif t_s in ("high", "high_tide", "flood"):
                explicit_low_tide = False
        if isinstance(env.get("rain_cleared_at"), str) and env["rain_cleared_at"].strip():
            ext_rain_cleared_at = env["rain_cleared_at"].strip()
        if isinstance(env.get("minutes_since_rain_cleared"), (int, float)) and not isinstance(env.get("minutes_since_rain_cleared"), bool):
            ext_minutes_since_rain_cleared = float(env["minutes_since_rain_cleared"])
        if isinstance(env.get("missed_morning_market"), bool):
            ext_missed_morning_market = bool(env["missed_morning_market"])

    if isinstance(world_doc, Mapping):
        env_w = world_doc.get("environment") if isinstance(world_doc.get("environment"), Mapping) else {}
        for cand in (world_doc.get("weather"), env_w.get("weather")):
            if isinstance(cand, str) and cand.strip():
                weather = cand.strip().lower()
                break
        for cand in (world_doc.get("season"), env_w.get("season")):
            norm_s = season_pulse.normalize_season(cand)
            if norm_s is not None:
                explicit_season = norm_s
                break
        for cand in (
            world_doc.get("world_theme"),
            world_doc.get("theme"),
            world_doc.get("town_theme"),
            world_doc.get("setting_theme"),
            env_w.get("theme"),
        ):
            if isinstance(cand, str) and cand.strip():
                resolved_cand = _resolve_theme_from_raw(cand)
                if resolved_cand is None:
                    # Procedural world_state theme: defer to biome-aware package resolution.
                    eff_ws = _instance_paths.effective_theme_from_world_doc(world_doc)
                    if eff_ws and isinstance(world_doc.get("biome_mix"), list):
                        theme = _normalize_theme(eff_ws)
                        theme_resolved = True
                    break
                theme = resolved_cand
                theme_resolved = True
                break
        for s_cand in (world_doc.get("seed"), world_doc.get("world_id")):
            if s_cand is not None and str(s_cand).strip():
                seed_key = str(s_cand).strip()
                break
        if isinstance(world_doc.get("local_bylaws"), Mapping):
            raw_local_bylaws = world_doc["local_bylaws"]
        for f_cand in (world_doc.get("fog_streak_days"), env_w.get("fog_streak_days")):
            if isinstance(f_cand, int) and not isinstance(f_cand, bool):
                fog_streak_days = max(fog_streak_days, int(f_cand))
        for dir_cand in (world_doc.get("facing_direction"), env_w.get("facing_direction")):
            if isinstance(dir_cand, str) and dir_cand.strip():
                resolved_facing = dir_cand.strip().lower()
                break
        if isinstance(world_doc.get("last_rare_spectacle_date"), str) and world_doc["last_rare_spectacle_date"].strip():
            ext_last_spectacle_date = world_doc["last_rare_spectacle_date"].strip()[:10]
        if not canonical_loc.get("found"):
            for cand in (
                world_doc.get("location_id"),
                world_doc.get("current_location_id"),
                world_doc.get("location"),
            ):
                if cand is not None:
                    ta_location_id = _normalize_spot_id(cand, default="home")
                    raw_cand_str = (
                        str(cand.get("place_id") or cand.get("location_id") or "").strip().lower()
                        if isinstance(cand, Mapping)
                        else str(cand).strip().lower()
                    )
                    if "/" in raw_cand_str:
                        raw_cand_str = raw_cand_str.split("/", 1)[0].strip()
                    if raw_cand_str and _SAFE_SPOT_ID_RE.fullmatch(raw_cand_str):
                        ta_world_place_id = raw_cand_str
                    break
        timeline = world_doc.get("timeline") if isinstance(world_doc.get("timeline"), Mapping) else {}
        for cand in (
            world_doc.get("days_lived"),
            world_doc.get("living_days"),
            world_doc.get("day_index"),
            timeline.get("days_lived"),
        ):
            if isinstance(cand, (int, float)) and not isinstance(cand, bool):
                days_lived = max(0, int(cand))
                break
        if isinstance(world_doc.get("yesterday_gale"), bool):
            yesterday_gale = bool(world_doc["yesterday_gale"])
        if isinstance(world_doc.get("rainy_streak_days"), int) and not isinstance(world_doc.get("rainy_streak_days"), bool):
            rainy_streak_days = max(0, int(world_doc["rainy_streak_days"]))

        ws_refusal_lock = bool(
            world_doc.get("refusal_lock_active")
            or world_doc.get("refusal_lock")
        )
        ws_solo_lock = bool(world_doc.get("solo_walk_lock"))
        ws_resting = bool(world_doc.get("resting") or world_doc.get("is_resting"))
        ws_sick = bool(world_doc.get("sick") or world_doc.get("is_sick"))
        if world_doc.get("sleeping") is True or world_doc.get("deep_sleep") is True:
            ws_sleeping = True
        for t_cand_src in (world_doc, env_w):
            if isinstance(t_cand_src.get("low_tide"), bool):
                explicit_low_tide = bool(t_cand_src["low_tide"])
            elif isinstance(t_cand_src.get("tide_state") or t_cand_src.get("tide"), str):
                t_val = str(t_cand_src.get("tide_state") or t_cand_src.get("tide") or "").strip().lower()
                if t_val in ("low", "low_tide", "ebb"):
                    explicit_low_tide = True
                elif t_val in ("high", "high_tide", "flood"):
                    explicit_low_tide = False
            if isinstance(t_cand_src.get("rain_cleared_at"), str) and t_cand_src["rain_cleared_at"].strip():
                ext_rain_cleared_at = t_cand_src["rain_cleared_at"].strip()
            if isinstance(t_cand_src.get("minutes_since_rain_cleared"), (int, float)) and not isinstance(t_cand_src.get("minutes_since_rain_cleared"), bool):
                ext_minutes_since_rain_cleared = float(t_cand_src["minutes_since_rain_cleared"])
            if isinstance(t_cand_src.get("missed_morning_market"), bool):
                ext_missed_morning_market = bool(t_cand_src["missed_morning_market"])

        act = str(world_doc.get("activity") or world_doc.get("status") or "").strip().lower()
        if act in ("rest", "resting", "sleep", "sleeping", "nap", "quiet_rest", "sick_rest"):
            ws_resting = True
        if act in ("sleep", "sleeping", "deep_sleep"):
            ws_sleeping = True
        if act in ("sick", "ill", "fever", "sick_rest"):
            ws_sick = True

        body = world_doc.get("body") if isinstance(world_doc.get("body"), Mapping) else {}
        health = world_doc.get("health") if isinstance(world_doc.get("health"), Mapping) else {}
        for section in (body, health):
            st = str(section.get("status") or section.get("state") or "").strip().lower()
            if st in ("resting", "rest", "sleep", "sleeping", "exhausted", "fatigued"):
                ws_resting = True
            if st in ("sleep", "sleeping", "deep_sleep") or section.get("sleeping") is True:
                ws_sleeping = True
            if st in ("sick", "ill", "fever", "unwell", "recovering"):
                ws_sick = True
            if section.get("sick") or section.get("is_sick") or section.get("illness"):
                ws_sick = True
            if section.get("resting") or section.get("needs_rest"):
                ws_resting = True

        route = world_doc.get("route") if isinstance(world_doc.get("route"), Mapping) else {}
        if route.get("origin") and route.get("target"):
            ws_route_origin = _normalize_spot_id(route.get("origin"), default=ta_location_id)
            ws_route_target = _normalize_spot_id(route.get("target"), default="home")
            if isinstance(route.get("progress_ratio"), (int, float)):
                ws_progress_ratio = max(0.0, min(1.0, float(route["progress_ratio"])))

    pkg_npcs_doc: Optional[Mapping[str, Any]] = None
    pkg_dirs_to_try: list[Path] = []
    if paths.world_package_dir is not None:
        pkg_dirs_to_try.append(paths.world_package_dir)
    for fallback_pkg in (
        canonical_root / "one-day" / "world-package",
        canonical_root / "world-package",
        canonical_root / "world_package",
    ):
        if fallback_pkg not in pkg_dirs_to_try:
            pkg_dirs_to_try.append(fallback_pkg)
    for pkg_dir in pkg_dirs_to_try:
        try:
            if pkg_dir.is_symlink() or not pkg_dir.is_dir():
                continue
        except OSError:
            continue
        pkg_world = _read_json_safe(pkg_dir / "world.json")
        pkg_topo = _read_json_safe(pkg_dir / "topology.json")
        if pkg_npcs_doc is None:
            pkg_npcs_doc = _read_json_safe(pkg_dir / "npcs.json")
        if isinstance(pkg_world, Mapping):
            if not theme_resolved:
                eff_pkg_theme = _instance_paths.effective_theme_from_world_doc(pkg_world)
                if eff_pkg_theme:
                    theme = _normalize_theme(eff_pkg_theme)
                    theme_resolved = True
            if seed_key == "coastal_default":
                for p_s in (pkg_world.get("seed"), pkg_world.get("world_id")):
                    if p_s is not None and str(p_s).strip():
                        seed_key = str(p_s).strip()
                        break
            if not world_name_cn:
                raw_wn = _strip_emojis_and_ctrl(str(pkg_world.get("name") or pkg_world.get("title") or ""), 32)
                if raw_wn and not _contains_meat_or_seafood(raw_wn):
                    world_name_cn = raw_wn
            if raw_local_bylaws is None and isinstance(pkg_world.get("local_bylaws"), Mapping):
                raw_local_bylaws = pkg_world["local_bylaws"]
        if isinstance(pkg_topo, Mapping) and not topology_places:
            raw_locs = pkg_topo.get("locations")
            if not isinstance(raw_locs, list):
                raw_locs = pkg_topo.get("places")
            if isinstance(raw_locs, list):
                seen_topo_ids: set[str] = set()
                for item in raw_locs:
                    if not isinstance(item, Mapping):
                        continue
                    loc_id = str(item.get("location_id") or item.get("id") or "").strip().lower()
                    if not loc_id or loc_id in seen_topo_ids or not _SAFE_SPOT_ID_RE.fullmatch(loc_id):
                        continue
                    seen_topo_ids.add(loc_id)
                    loc_kind = _strip_emojis_and_ctrl(str(item.get("kind") or "").strip().lower(), 24)
                    if loc_id == "home" or loc_kind in ("home", "residence"):
                        mapped_spot = "home"
                    else:
                        mapped_spot = _normalize_spot_id(loc_id, allow_away=False, default="")
                        if mapped_spot not in VALID_SPOT_IDS:
                            bridged = _instance_paths.map_world_place_to_slices(
                                loc_id, topology_kind=loc_kind or None
                            )
                            mapped_spot = str(bridged.get("v05_spot_id") or "")
                            if mapped_spot == "home":
                                mapped_spot = "bakery_corner"
                    if mapped_spot not in VALID_SPOT_IDS:
                        mapped_spot = "bakery_corner"
                    raw_loc_name = _strip_emojis_and_ctrl(str(item.get("name") or ""), 32)
                    localized = True
                    if not raw_loc_name or _contains_meat_or_seafood(raw_loc_name):
                        raw_loc_name = _spot_name_cn(theme, mapped_spot)
                        localized = False
                    entry = {
                        "location_id": loc_id,
                        "name_cn": raw_loc_name,
                        "kind": loc_kind or "place",
                        "v05_spot_id": mapped_spot,
                        "localized_name": localized,
                    }
                    topology_places.append(entry)
                    topology_by_id[loc_id] = entry
                    topology_by_spot.setdefault(mapped_spot, []).append(entry)
                    if len(topology_places) >= 64:
                        break
        if isinstance(pkg_world, Mapping) or topology_places:
            break

    if not theme_resolved:
        try:
            eff_root_theme = _instance_paths.resolve_effective_world_theme(canonical_root)
        except Exception:
            eff_root_theme = ""
        if eff_root_theme:
            theme = _normalize_theme(eff_root_theme)
            theme_resolved = True

    regular_overlays = _build_regular_overlays_zero_write(pkg_npcs_doc, topology_by_id)

    ext_fatigue: Optional[float] = None
    ext_stamina: Optional[float] = None
    fatigue_sources: list[Mapping[str, Any]] = []
    if isinstance(world_doc, Mapping):
        fatigue_sources.append(world_doc)
        for sec_key in ("body", "health", "vitals"):
            if isinstance(world_doc.get(sec_key), Mapping):
                fatigue_sources.append(world_doc[sec_key])
    for rel_body in (("world", "body_state.json"), ("state", "body_state.json")):
        body_doc = _read_json_safe(canonical_root.joinpath(*rel_body))
        if isinstance(body_doc, Mapping):
            fatigue_sources.append(body_doc)
    for src in fatigue_sources:
        if ext_fatigue is None:
            ext_fatigue = _unit_float_or_none(src.get("fatigue"))
        if ext_stamina is None:
            ext_stamina = _unit_float_or_none(src.get("stamina"))

    # Read-only scan of common refusal/body sidecars if present
    for rel in (
        ("state", "refusal_lock.json"),
        ("world", "refusal_lock.json"),
        ("phone", "refusal_lock.json"),
        ("state", "v02_refusal_state.json"),
        ("world", "body_state.json"),
        ("state", "body_state.json"),
    ):
        doc = _read_json_safe(canonical_root.joinpath(*rel))
        if not isinstance(doc, Mapping):
            continue
        if doc.get("refusal_lock_active") or doc.get("active") is True or doc.get("locked") is True:
            if "refusal" in rel[-1]:
                ws_refusal_lock = True
        if doc.get("refusal_lock_active"):
            ws_refusal_lock = True
        if doc.get("solo_walk_lock"):
            ws_solo_lock = True
        if doc.get("resting") or doc.get("is_resting"):
            ws_resting = True
        if doc.get("sick") or doc.get("is_sick") or doc.get("illness_active"):
            ws_sick = True
        st = str(doc.get("status") or doc.get("state") or "").strip().lower()
        if st in ("resting", "rest", "sleep", "sleeping", "exhausted"):
            ws_resting = True
        if st in ("sleep", "sleeping", "deep_sleep") or doc.get("sleeping") is True:
            ws_sleeping = True
        if st in ("sick", "ill", "fever", "unwell"):
            ws_sick = True

    if _read_subject_sleeping_zero_write(canonical_root, now_dt):
        ws_sleeping = True

    wd_doc = _read_json_safe(canonical_root.joinpath(*WORLD_DIRECTOR_REL_PATH))
    if isinstance(wd_doc, Mapping) and ext_last_spectacle_date is None:
        raw_wd_spec = wd_doc.get("last_rare_spectacle_date")
        if isinstance(raw_wd_spec, str) and raw_wd_spec.strip():
            ext_last_spectacle_date = raw_wd_spec.strip()[:10]

    if facing_direction is not None and str(facing_direction).strip():
        cand_dir = str(facing_direction).strip().lower()
        if cand_dir in VALID_FACING_DIRECTIONS:
            resolved_facing = cand_dir
        else:
            resolved_facing = _strip_emojis_and_ctrl(cand_dir, 16)

    if rainy_streak_days == 0 and _is_rainy(weather):
        rainy_streak_days = 1
    if fog_streak_days == 0 and weather in ("fog", "coastal_mist", "sea_gale"):
        fog_streak_days = 1

    pulse = season_pulse.project_season_solar_pulse(
        now_iso=now_dt,
        explicit_season=explicit_season,
        weather=weather,
    )
    season = str(pulse["season"])
    eff_ground_state = ground_state or ("wet" if _is_rainy(weather) else "dry")
    local_bylaws = _resolve_local_bylaws_blueprint(seed_key, theme, raw_local_bylaws)

    return {
        "world_state_found": world_doc is not None,
        "theme": theme,
        "seed_key": seed_key,
        "local_bylaws": local_bylaws,
        "fog_streak_days": fog_streak_days,
        "facing_direction": resolved_facing,
        "last_rare_spectacle_date": ext_last_spectacle_date,
        "weather": weather,
        "ground_state": eff_ground_state,
        "season": season,
        "season_solar": pulse,
        "month": int(now_dt.month),
        "hour": int(now_dt.hour),
        "minute": int(now_dt.minute),
        "second": int(now_dt.second),
        "weekday": int(now_dt.weekday()),
        "date_str": now_dt.strftime("%Y-%m-%d"),
        "day_of_month": int(now_dt.day),
        "unix_seconds": float(now_dt.timestamp()),
        "ta_location_id": ta_location_id,
        "ta_world_place_id": ta_world_place_id,
        "world_name_cn": world_name_cn,
        "topology_places": topology_places,
        "topology_by_id": topology_by_id,
        "topology_by_spot": topology_by_spot,
        "regular_overlays": regular_overlays,
        "external_fatigue": ext_fatigue,
        "external_stamina": ext_stamina,
        "days_lived": days_lived,
        "yesterday_gale": yesterday_gale,
        "rainy_streak_days": rainy_streak_days,
        "explicit_low_tide": explicit_low_tide,
        "rain_cleared_at": ext_rain_cleared_at,
        "minutes_since_rain_cleared": ext_minutes_since_rain_cleared,
        "missed_morning_market": ext_missed_morning_market,
        "external_sleeping": ws_sleeping,
        "explicit_sleeping": (bool(sleeping) if isinstance(sleeping, bool) else None),
        "external_resting": ws_resting,
        "external_sick": ws_sick,
        "external_refusal_lock": ws_refusal_lock,
        "external_solo_walk_lock": ws_solo_lock,
        "external_route_origin": ws_route_origin,
        "external_route_target": ws_route_target,
        "external_progress_ratio": ws_progress_ratio,
    }


def _familiarity_tier_from_favor_count(favor_count: int) -> str:
    if favor_count >= 3:
        return "close_regular"
    if favor_count >= 1:
        return "regular"
    return "nodding"


def _resolve_regular_familiarity_tier(saved_row: Mapping[str, Any]) -> str:
    for tier_key in ("familiarity_tier", "tier"):
        raw_tier = saved_row.get(tier_key)
        if isinstance(raw_tier, str) and raw_tier.strip():
            norm_tier = _strip_emojis_and_ctrl(raw_tier.strip().lower(), 32)
            if norm_tier in (
                "close_regular",
                "regular",
                "warm_acquaintance",
                "acquaintance",
                "nodding",
                "stranger",
            ):
                return norm_tier
    for band_key in ("familiarity_band", "familiarity_status"):
        raw_band = saved_row.get(band_key)
        if isinstance(raw_band, str) and raw_band.strip():
            clean_band = _strip_emojis_and_ctrl(raw_band.strip(), 32)
            if clean_band in ("会互相留一盏灯", "close_regular"):
                return "close_regular"
    return _familiarity_tier_from_favor_count(int(saved_row.get("favor_count") or 0))


def _monotonic_familiarity_tier(current_tier: str, candidate_tier: str) -> str:
    cur_rank = _FAMILIARITY_TIER_RANK.get(str(current_tier or "stranger").strip().lower(), 1)
    cand_rank = _FAMILIARITY_TIER_RANK.get(str(candidate_tier or "stranger").strip().lower(), 1)
    return _RANK_TO_CANONICAL_TIER[max(cur_rank, cand_rank)]


def _sanitize_keeper_obsession_dict(
    regular_id: str,
    override: Optional[Mapping[str, Any]] = None,
) -> Optional[dict[str, Any]]:
    base = KEEPER_OBSESSION_BY_REGULAR_ID.get(regular_id)
    if base is None and not isinstance(override, Mapping):
        return None
    src: dict[str, Any] = dict(base) if base is not None else {"keeper_regular_id": regular_id}
    if isinstance(override, Mapping):
        for k_str, max_c in (
            ("obsession_label_cn", 80),
            ("reserved_item_id", 96),
            ("reserved_item_title_cn", 48),
            ("swap_want_cn", 80),
            ("spot_id", 48),
        ):
            val = override.get(k_str)
            if isinstance(val, str) and val.strip():
                cleaned_val = _strip_emojis_and_ctrl(val, max_c)
                if cleaned_val and not _contains_meat_or_seafood(cleaned_val):
                    src[k_str] = cleaned_val
        raw_refs = override.get("swap_item_refs")
        if isinstance(raw_refs, Sequence) and not isinstance(raw_refs, (str, bytes)):
            clean_refs: list[str] = []
            for r in raw_refs[:16]:
                if isinstance(r, str) and r.strip():
                    cr = _strip_emojis_and_ctrl(r, 96)
                    if cr and not _contains_meat_or_seafood(cr) and cr not in clean_refs:
                        clean_refs.append(cr)
            if clean_refs:
                src["swap_item_refs"] = tuple(clean_refs)
    refs_tuple = tuple(str(r) for r in (src.get("swap_item_refs") or ()) if str(r).strip())
    return {
        "keeper_regular_id": str(src.get("keeper_regular_id") or regular_id),
        "spot_id": str(src.get("spot_id") or REGULAR_BY_ID.get(regular_id, {}).get("home_spot") or "home"),
        "obsession_label_cn": str(src.get("obsession_label_cn") or ""),
        "reserved_item_id": str(src.get("reserved_item_id") or ""),
        "reserved_item_title_cn": str(src.get("reserved_item_title_cn") or ""),
        "reserved_status_cn": KEEPER_SELF_RESERVED_DISPLAY_CN,
        "swap_want_cn": str(src.get("swap_want_cn") or ""),
        "swap_item_refs": list(refs_tuple),
    }


def _resolve_local_bylaws_blueprint(
    seed_key: str,
    theme: str,
    raw_bylaws: Optional[Mapping[str, Any]] = None,
) -> dict[str, Any]:
    if _wg_procedural is not None:
        base = _wg_procedural.synthesize_local_bylaws(seed_key, theme=theme)
    else:  # pragma: no cover
        base = {
            "supply_lifeline": "island_ferry_0900",
            "town_biorhythm": "siesta_bamboo_curtain_13_15",
            "rain_covered_arcade": True,
            "street_trust_corners": {
                "enabled": True,
                "dietary_policy": "plant_based_only",
                "seasonal_items": ["figs", "bamboo_shoots", "lemongrass"],
            },
        }
    if not isinstance(raw_bylaws, Mapping):
        return base
    merged = copy.deepcopy(base)
    raw_sup = str(raw_bylaws.get("supply_lifeline") or "").strip()
    if raw_sup in ("island_ferry_0900", "midnight_freight_2330"):
        merged["supply_lifeline"] = raw_sup
    raw_bio = str(raw_bylaws.get("town_biorhythm") or "").strip()
    if raw_bio in ("siesta_bamboo_curtain_13_15", "early_mist_market_0530"):
        merged["town_biorhythm"] = raw_bio
    if isinstance(raw_bylaws.get("rain_covered_arcade"), bool):
        merged["rain_covered_arcade"] = bool(raw_bylaws["rain_covered_arcade"])
    elif isinstance(raw_bylaws.get("rain_covered_arcade"), Mapping):
        merged["rain_covered_arcade"] = bool(raw_bylaws["rain_covered_arcade"].get("enabled", True))
    if isinstance(raw_bylaws.get("street_trust_corners"), Mapping):
        raw_tc = raw_bylaws["street_trust_corners"]
        raw_items = raw_tc.get("seasonal_items")
        if isinstance(raw_items, list):
            clean_items = [
                str(x).strip()
                for x in raw_items
                if str(x).strip() in ("figs", "bamboo_shoots", "lemongrass")
                and not _contains_meat_or_seafood(str(x))
            ]
            if clean_items:
                merged["street_trust_corners"]["seasonal_items"] = clean_items
    return merged


def _normalize_grove_visit_kind(raw_kind: Any) -> str:
    clean = str(raw_kind or "empty").strip().lower()
    if clean in GROVE_READING_KINDS:
        return clean
    if clean in GROVE_PICNIC_KINDS:
        return "food" if clean in ("bread", "fruit", "pastry", "snack") else clean
    return "empty"


def _evolve_blank_grove_extended(
    days_lived: int,
    grove_visits: Sequence[Mapping[str, Any]],
    *,
    weekday: Optional[int] = None,
    hour: Optional[int] = None,
    weather: Optional[str] = None,
) -> dict[str, Any]:
    """Ch.118 §四 wrapper normalizing tea/stationery/book visits before calling sealed fabric.evolve_blank_grove_lot."""
    normalized_records: list[dict[str, str]] = []
    for rec in grove_visits:
        if not isinstance(rec, Mapping):
            continue
        raw_kind = str(rec.get("carried_kind") or "empty").strip().lower()
        if raw_kind in GROVE_READING_KINDS:
            mapped_kind = "book"
        elif raw_kind in GROVE_PICNIC_KINDS:
            mapped_kind = "food"
        else:
            mapped_kind = "empty"
        normalized_records.append({"carried_kind": mapped_kind})

    stage_cn = fabric.evolve_blank_grove_lot(int(days_lived), normalized_records)
    outcome_id = GROVE_OUTCOME_BY_STAGE_CN.get(stage_cn, "unsettled")
    rain_sheltered_reading = outcome_id == "reading_pavilion"
    if outcome_id != "picnic_stone_table":
        saturday_market_active = False
    elif weekday is None:
        saturday_market_active = True
    else:
        saturday_market_active = (
            int(weekday) == 5
            and (hour is None or 6 <= int(hour) <= 13)
            and not _is_rainy(str(weather or "clear"))
        )

    if outcome_id != "sunny_cat_steps":
        sunlit_cat_steps_active = False
    elif weather is None:
        sunlit_cat_steps_active = True
    else:
        sunlit_cat_steps_active = (
            not _is_rainy(str(weather))
            and str(weather).strip().lower() != "snow"
        )

    return {
        "grove_stage": stage_cn,
        "grove_outcome_id": outcome_id,
        "days_lived_threshold": 14,
        "visits_threshold": 5,
        "rain_sheltered_reading": rain_sheltered_reading,
        "saturday_market_active": saturday_market_active,
        "saturday_market_unlocked": outcome_id == "picnic_stone_table",
        "sunlit_cat_steps_active": sunlit_cat_steps_active,
        "sunlit_cat_steps_unlocked": outcome_id == "sunny_cat_steps",
    }


def _compute_north_wall_ivy(ctx: Mapping[str, Any]) -> dict[str, Any]:
    """Ch.119 §二: Deterministic accumulated-temperature (>5C) stage for old bookshop north-wall Boston ivy."""
    season = str(ctx.get("season") or "autumn").strip().lower()
    month = int(ctx.get("month", 10))
    day_of_month = max(1, min(31, int(ctx.get("day_of_month", 15))))
    days_lived = max(0, int(ctx.get("days_lived", 0)))

    if season == "spring":
        m_idx = (month - 3) if month in (3, 4, 5) else 1
        progress = min(1.0, max(0.0, (m_idx * 30 + day_of_month) / 92.0))
        accumulated_temp_c = round(95.0 + progress * 320.0, 1)
        stage = "spring_sprout"
        desc_cn = "四月积温渐升，北墙爬山虎刚抽出浅绿新芽探上一楼窗台，把旧町名牌半遮半掩。"
    elif season == "summer":
        m_idx = (month - 6) if month in (6, 7, 8) else 1
        progress = min(1.0, max(0.0, (m_idx * 30 + day_of_month) / 92.0))
        accumulated_temp_c = round(680.0 + progress * 940.0, 1)
        stage = "summer_canopy"
        desc_cn = "盛夏积温充沛，浓密绿叶把旧书铺北墙遮去大半，搪瓷旧町名牌完全藏进凉荫里。"
    elif season == "autumn":
        m_idx = (month - 9) if month in (9, 10, 11) else 1
        progress = min(1.0, max(0.0, (m_idx * 30 + day_of_month) / 91.0))
        accumulated_temp_c = round(1720.0 + progress * 380.0, 1)
        stage = "autumn_crimson"
        desc_cn = "深秋风口降温，北墙爬山虎叶片染成胭脂深红，随风簌簌轻响。"
    else:
        accumulated_temp_c = 0.0
        stage = "winter_bare"
        desc_cn = "入冬北风刮落满墙枯叶，藏了整整半年的褪色搪瓷旧町名牌与老砖缝重新清晰露出来。"

    enamel_visible = stage == "winter_bare"
    second_year_extension_cm = 16 if days_lived >= 365 else 0
    return {
        "spot_id": "old_bookshop",
        "stage": stage,
        "accumulated_temp_c": accumulated_temp_c,
        "base_temp_threshold_c": 5.0,
        "enamel_town_plaque_visible": enamel_visible,
        "second_year_eave_extension_cm": second_year_extension_cm,
        "description_cn": desc_cn,
    }


def _default_state(ctx: Mapping[str, Any]) -> dict[str, Any]:
    regulars_state: dict[str, dict[str, Any]] = {}
    for bp in REGULAR_BLUEPRINTS:
        regulars_state[bp["regular_id"]] = {
            "familiarity_notes": [],
            "favor_count": 0,
            "familiarity_tier": "nodding",
            "unlocked_courtesy_cn": None,
            "last_scene_cn": "",
            "last_encounter_at": None,
            "known_taste_notes": [],
            "taste_observations": {},
            "open_thread": None,
            "last_favor_day": None,
            "keeper_obsession_unlocked": False,
            "keeper_obsession_unlocked_at": None,
            "keeper_obsession_clue_found": False,
        }
    grove_init = _evolve_blank_grove_extended(int(ctx["days_lived"]), [])

    return {
        "schema_version": STATE_SCHEMA,
        "revision": 0,
        "updated_at": None,
        "applied_ops": {},
        "applied_op_order": [],
        "last_rare_spectacle_date": None,
        "fog_suspended_prev_date": None,
        "alley_tail_lamp_repaired": False,
        "edge_walk_counts": {},
        "discovered_shortcuts": [],
        "ground_strata": {
            "puddle_depth": 0.65 if _is_rainy(str(ctx["weather"])) else 0.0,
            "snowbank_depth": 18.0 if str(ctx["weather"]) == "snow" else 0.0,
            "hours_since_stop": 0.0 if (_is_rainy(str(ctx["weather"])) or str(ctx["weather"]) == "snow") else 4.0,
            "puddle_reflects_lantern": _is_rainy(str(ctx["weather"])),
            "snowbank_crust_mm": 18.0 if str(ctx["weather"]) == "snow" else 0.0,
            "grove_stage": grove_init["grove_stage"],
            "grove_outcome_id": grove_init["grove_outcome_id"],
            "grove_visits": [],
        },
        "alley_kitten": {
            "feeding_count": 0,
            "greeting_count": 0,
            "nickname": None,
            "last_seen_spot": "blank_grove",
            "last_seen_note": "常在老树根和矮墙影子里打盹。",
            "last_interaction_at": None,
        },
        "third_spaces": {
            "laundromat_spin_count": 0,
            "last_pocket_find": None,
            "recent_third_space_visits": [],
            "station_stamps": [],
            "photobooth_strips": [],
        },
        "regulars": regulars_state,
        "regular_errand_traces": {
            "uncle_zhou": {
                "last_lozenge_errand_date": None,
            },
        },
        "porch_cloth_rescue": {
            "last_rescued_date": None,
            "rescue_count": 0,
            "last_event": None,
        },
        "scene_ring_30d": [],
        "economy_and_favors": {
            "yesterday_gale": bool(ctx["yesterday_gale"]),
            "rainy_streak_days": int(ctx["rainy_streak_days"]),
            "bottles_returned_this_week": 0,
            "carrying_empty_bottle": False,
            "surplus_bag_claimed_date": None,
            "surplus_bag_claim_count": 0,
            "recent_favors": [],
        },
        "partner_presence": {
            "location_id": "home",
            "status": "home",
            "presence_state": "at_home",
            "bringing_umbrella": False,
            "companion_note": "在屋里慢慢待着。",
            "last_walk_seconds": 0,
            "last_body_tag": "steady",
            "partner_carry_slot": [],
            "held_errand_id": None,
            "held_errand": None,
            "dual_walk": False,
            "guest_mode": "solo",
            "street_corner_bump": None,
            "updated_at": None,
        },
        "home_delivery_notes": [],
        "completed_errands": [],
        "ta_state": {
            "location_override": None,
            "solo_walk_lock": False,
            "resting": False,
            "sleeping": False,
            "sick": False,
            "refusal_lock_active": False,
            "returning_home_progress": None,
            "companion_note": "",
            "updated_at": None,
        },
        "town_moments_state": {
            "last_crossing_pause": None,
            "crossing_pause_count": 0,
            "last_bench_pause": None,
            "bench_pause_count": 0,
            "last_footbath": None,
            "footbath_count": 0,
            "foot_warmth_recovered": False,
            "loaned_umbrella_venue_id": None,
            "loaned_umbrella_borrowed_at": None,
            "loaned_umbrella_return_count": 0,
            "last_umbrella_event": None,
            "rain_cleared_at": None,
            "last_damp_bench_action": None,
            "missed_market_date": None,
            "last_market_trace_seen": None,
            "curio_unlocked_shortcuts": [],
            "last_curio_note": None,
        },
        "last_umbrella_reunion": {
            "met_midway": False,
            "meet_node": None,
            "remaining_ratio": 1.0,
            "note_cn": "",
            "occurred_at": None,
        },
        "drifting_bookbox": _starter_drifting_bookbox(),
        "bulletin_followups": _starter_bulletin_followups(),
        "desire_witnesses": {
            "keeper_challenges": [],
            "street_temptations": [],
            "secret_grove_witnesses": [],
            "plaza_milestones": [],
        },
    }


def _starter_drifting_bookbox() -> list[dict[str, Any]]:
    return [
        {
            "book_id": "book_starter_tide_notes",
            "book_title": "小镇潮汐与四季草木笔记",
            "spot_id": "old_bookshop",
            "status": "IN_BOX",
            "left_by_side": "town",
            "slip_note_cn": "旧书铺木箱里常放着的一本旧册子，扉页夹着半张手绘散步路线，翻完放回箱子就好。",
            "margin_notes": [
                {
                    "note_id": "mn_starter_1",
                    "author_side": "town",
                    "op": "return_with_note",
                    "note_cn": "周叔在页边记了一行字：落雨下午泡杯热茶翻第十八页最安稳。",
                    "created_at": "2026-10-01T10:00:00+08:00",
                }
            ],
            "created_at": "2026-10-01T10:00:00+08:00",
        }
    ]


def _starter_bulletin_followups() -> list[dict[str, Any]]:
    return [
        {
            "notice_id": DEFAULT_BULLETIN_NOTICE_ID,
            "title_cn": "巷口橘猫的小铜铃找回来啦",
            "created_at": "2026-10-01T09:00:00+08:00",
            "followups": [
                {
                    "followup_id": "fu_starter_1",
                    "author_side": "town",
                    "followup_cn": "苏姐昨晚在老树根旁捡到小铜铃，已暂放旧书铺柜台角，主人路过随时能领走。",
                    "created_at": "2026-10-01T18:00:00+08:00",
                }
            ],
        }
    ]


# ---------------------------------------------------------------------------
# Ch.101 Public town memory: drifting booklet swaps, bulletin Day+3/Day+7 progress,
# seasonal street props & 2-hop proximity detail gating (all deterministic, zero-LLM)
# ---------------------------------------------------------------------------

BOOKBOX_SWAP_MIN_DAYS = 2
BULLETIN_PROGRESS_DAY = 3
BULLETIN_ARCHIVE_DAY = 7
BULLETIN_BOARD_SPOT_ID = "bakery_corner"
PUBLIC_MEMORY_DETAIL_MAX_HOPS = 2

TOWN_BOOKLET_POOL: tuple[dict[str, str], ...] = (
    {
        "book_title": "坡道邮筒旁的四季散步小册",
        "excerpt_cn": "第三页写着：雨停后半小时，石阶缝里的青苔最亮。",
    },
    {
        "book_title": "旧书铺手抄草木图谱",
        "excerpt_cn": "扉页夹着一片压平的银杏叶，旁边用铅笔写着别急着翻过去。",
    },
    {
        "book_title": "渡口茶亭的晚风笔记",
        "excerpt_cn": "有一行歪歪的小字：等船的人，不买什么也可以坐一会儿。",
    },
    {
        "book_title": "烘衣房长凳上的速写合集",
        "excerpt_cn": "几页炭笔速写画着窗外屋脊，角落标着烘干所需的二十分钟。",
    },
    {
        "book_title": "小镇麦香巷口地图",
        "excerpt_cn": "用彩铅圈出清晨最先飘出麦香的三条小巷。",
    },
    {
        "book_title": "老树下留白空坪观察记",
        "excerpt_cn": "记着同一棵老树在晴天和雾天投下的两种影子。",
    },
)

BULLETIN_PROGRESS_NOTES_CN: tuple[str, ...] = (
    "下方添了一行进展小字，说事情正慢慢有了着落。",
    "有人在角落补了一句：已经转告给相关的街坊了。",
    "布告边缘多了一张小便签，写着谢谢大家留意。",
)
BULLETIN_ARCHIVE_NOTE_CN = "贴满一周后，这张布告被细心揭下，收进布告栏旁的木盒里归档。"

SEASONAL_STREET_PROPS: dict[str, dict[str, str]] = {
    "summer": {
        "prop_id": "early_summer_glass_wind_chime",
        "name_cn": "初夏玻璃风铃",
        "spot_id": "bakery_corner",
        "detail_cn": "面包铺檐下挂起一串玻璃风铃，风一过就叮叮作响。",
    },
    "autumn": {
        "prop_id": "autumn_wind_cloth_curtain",
        "name_cn": "秋风布帘",
        "spot_id": "old_bookshop",
        "detail_cn": "旧书铺门口换上了厚实的靛蓝布帘，被秋风轻轻掀起一角。",
    },
    "winter": {
        "prop_id": "year_end_pine_window_sticker",
        "name_cn": "岁末松枝窗贴",
        "spot_id": "coin_laundromat",
        "detail_cn": "烘衣房玻璃门上贴了松枝剪纸窗贴，雾气里透着暖光。",
    },
}


def _parse_iso_dt_safe(raw: Any) -> Optional[datetime]:
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        return season_pulse.parse_iso_to_default_tz(raw.strip())
    except Exception:
        return None


def _spot_hop_distances(origin: str) -> dict[str, int]:
    """BFS hop counts over the canonical town adjacency graph."""
    adjacency: dict[str, set[str]] = {}
    for a, b in ADJACENT_EDGE_SPECS:
        adjacency.setdefault(a, set()).add(b)
        adjacency.setdefault(b, set()).add(a)
    start = origin if origin in VALID_SPOT_IDS else "home"
    dist = {start: 0}
    frontier = [start]
    while frontier:
        nxt: list[str] = []
        for node in frontier:
            for nb in sorted(adjacency.get(node, ())):
                if nb not in dist:
                    dist[nb] = dist[node] + 1
                    nxt.append(nb)
        frontier = nxt
    return dist


def _swap_aged_bookbox_in_place(
    state: dict[str, Any],
    now_dt: datetime,
    seed_key: str,
) -> list[dict[str, Any]]:
    """Swap IN_BOX books resting >= 2 days into a seed-derived town booklet (deterministic)."""
    swaps: list[dict[str, Any]] = []
    box = state.get("drifting_bookbox")
    if not isinstance(box, list):
        return swaps
    now_str = _format_iso(now_dt)
    for book in box:
        if not isinstance(book, dict) or str(book.get("status") or "") != "IN_BOX":
            continue
        anchor = _parse_iso_dt_safe(book.get("last_swapped_at")) or _parse_iso_dt_safe(book.get("created_at"))
        if anchor is None or (now_dt - anchor) < timedelta(days=BOOKBOX_SWAP_MIN_DAYS):
            continue
        swap_count = int(book.get("swap_count") or 0)
        pool_idx = _deterministic_seed(f"{seed_key}|{book.get('book_id')}|{swap_count}") % len(TOWN_BOOKLET_POOL)
        old_title = str(book.get("book_title") or "")
        if TOWN_BOOKLET_POOL[pool_idx]["book_title"] == old_title:
            pool_idx = (pool_idx + 1) % len(TOWN_BOOKLET_POOL)
        booklet = TOWN_BOOKLET_POOL[pool_idx]
        notes = book.get("margin_notes") if isinstance(book.get("margin_notes"), list) else []
        prior_note = ""
        for note in reversed(notes):
            if isinstance(note, Mapping) and str(note.get("note_cn") or "").strip():
                prior_note = _strip_emojis_and_ctrl(str(note["note_cn"]), 80)
                break
        if not prior_note:
            prior_note = _strip_emojis_and_ctrl(str(book.get("slip_note_cn") or ""), 80)
        book["swapped_from_title"] = old_title
        book["book_title"] = booklet["book_title"]
        book["excerpt_cn"] = booklet["excerpt_cn"]
        book["prior_margin_note_cn"] = prior_note
        book["margin_notes"] = []
        book["left_by_side"] = "town"
        book["swap_count"] = swap_count + 1
        book["last_swapped_at"] = now_str
        swaps.append(
            {
                "book_id": str(book.get("book_id") or ""),
                "book_title": booklet["book_title"],
                "excerpt_cn": booklet["excerpt_cn"],
                "prior_margin_note_cn": prior_note,
                "swapped_from_title": old_title,
                "swapped_at": now_str,
            }
        )
    return swaps


def _advance_bulletin_followups_in_place(state: dict[str, Any], now_dt: datetime) -> list[dict[str, Any]]:
    """Day +3 progress note, then Day +7 archived cleanup, for every bulletin notice."""
    changes: list[dict[str, Any]] = []
    notices = state.get("bulletin_followups")
    if not isinstance(notices, list):
        return changes
    now_str = _format_iso(now_dt)
    for notice in notices:
        if not isinstance(notice, dict):
            continue
        created = _parse_iso_dt_safe(notice.get("created_at"))
        if created is None:
            continue
        age = now_dt - created
        nid = str(notice.get("notice_id") or "")
        title = str(notice.get("title_cn") or "")
        if age >= timedelta(days=BULLETIN_PROGRESS_DAY) and not notice.get("day3_progress_note_cn"):
            note_idx = _deterministic_seed(f"bulletin|{nid}") % len(BULLETIN_PROGRESS_NOTES_CN)
            notice["day3_progress_note_cn"] = f"「{title}」贴出第三天，{BULLETIN_PROGRESS_NOTES_CN[note_idx]}"
            notice["day3_progress_at"] = now_str
            notice["progress_stage"] = "day3_progress"
            changes.append({"notice_id": nid, "stage": "day3_progress"})
        if age >= timedelta(days=BULLETIN_ARCHIVE_DAY) and not notice.get("archived"):
            notice["archived"] = True
            notice["archived_at"] = now_str
            notice["archive_note_cn"] = BULLETIN_ARCHIVE_NOTE_CN
            notice["progress_stage"] = "archived"
            changes.append({"notice_id": nid, "stage": "archived"})
    return changes


def _seasonal_prop_keys(season: str, month: int) -> list[str]:
    keys: list[str] = []
    if season == "summer" or month in (5, 6):
        keys.append("summer")
    if season == "autumn":
        keys.append("autumn")
    if season == "winter" or month in (12, 1):
        keys.append("winter")
    return list(dict.fromkeys(keys))


def _project_public_memory_zero_write(
    state: Mapping[str, Any],
    ctx: Mapping[str, Any],
    *,
    barrier: Optional[Mapping[str, Any]] = None,
    observer_spot_id: str = "home",
) -> dict[str, Any]:
    """Ch.101/103 public town memory with 2-hop proximity detail gating (always zero-write)."""
    eff_barrier: Mapping[str, Any] = barrier if isinstance(barrier, Mapping) else {}
    observer = observer_spot_id if observer_spot_id in VALID_SPOT_IDS else "home"
    hops = _spot_hop_distances(observer)
    theme = str(ctx.get("theme") or "coastal")
    topo = _ctx_topology_by_spot(ctx)
    unreachable = len(VALID_SPOT_IDS) + 1

    def _visible(spot: str) -> tuple[int, bool]:
        h = int(hops.get(spot, unreachable))
        return h, h <= PUBLIC_MEMORY_DETAIL_MAX_HOPS

    booklets: list[dict[str, Any]] = []
    if not eff_barrier.get("fail_closed"):
        for book in state.get("drifting_bookbox") or []:
            if not isinstance(book, Mapping) or _rlf.is_entity_forget_blocked(book, eff_barrier):
                continue
            spot = str(book.get("spot_id") or "old_bookshop")
            h, vis = _visible(spot)
            row: dict[str, Any] = {
                "book_id": str(book.get("book_id") or ""),
                "book_title": str(book.get("book_title") or ""),
                "status": str(book.get("status") or ""),
                "spot_id": spot,
                "spot_name_cn": _spot_name_cn(theme, spot, topo),
                "hops": h,
                "detail_visible": vis,
                "swap_count": int(book.get("swap_count") or 0),
            }
            if vis:
                row["excerpt_cn"] = str(book.get("excerpt_cn") or "")
                row["prior_margin_note_cn"] = str(book.get("prior_margin_note_cn") or "")
                row["swapped_from_title"] = str(book.get("swapped_from_title") or "")
            booklets.append(row)

    threads: list[dict[str, Any]] = []
    if not eff_barrier.get("fail_closed"):
        board_hops, board_vis = _visible(BULLETIN_BOARD_SPOT_ID)
        for notice in state.get("bulletin_followups") or []:
            if not isinstance(notice, Mapping) or _rlf.is_entity_forget_blocked(notice, eff_barrier):
                continue
            fus = [f for f in (notice.get("followups") or []) if isinstance(f, Mapping)]
            row = {
                "notice_id": str(notice.get("notice_id") or ""),
                "title_cn": str(notice.get("title_cn") or ""),
                "progress_stage": str(notice.get("progress_stage") or "posted"),
                "archived": bool(notice.get("archived")),
                "spot_id": BULLETIN_BOARD_SPOT_ID,
                "hops": board_hops,
                "detail_visible": board_vis,
                "followup_count": len(fus),
            }
            if board_vis:
                row["latest_followup_cn"] = str(fus[-1].get("followup_cn") or "") if fus else ""
                row["day3_progress_note_cn"] = str(notice.get("day3_progress_note_cn") or "")
                if notice.get("archived"):
                    row["archive_note_cn"] = str(notice.get("archive_note_cn") or "")
            threads.append(row)

    props: list[dict[str, Any]] = []
    for key in _seasonal_prop_keys(str(ctx.get("season") or ""), int(ctx.get("month") or 0)):
        spec = SEASONAL_STREET_PROPS[key]
        if _rlf.is_entity_forget_blocked(spec["prop_id"], eff_barrier):
            continue
        h, vis = _visible(spec["spot_id"])
        prop_row: dict[str, Any] = {
            "prop_id": spec["prop_id"],
            "name_cn": spec["name_cn"],
            "spot_id": spec["spot_id"],
            "spot_name_cn": _spot_name_cn(theme, spec["spot_id"], topo),
            "hops": h,
            "detail_visible": vis,
        }
        if vis:
            prop_row["detail_cn"] = spec["detail_cn"]
        props.append(prop_row)

    return {
        "observer_spot_id": observer,
        "detail_max_hops": PUBLIC_MEMORY_DETAIL_MAX_HOPS,
        "drifting_booklets": booklets,
        "bulletin_threads": threads,
        "active_bulletin_count": sum(1 for t in threads if not t["archived"]),
        "seasonal_street_props": props,
        "llm_calls": 0,
        "zero_write": True,
    }


def _load_state_zero_write(day_root: Path, ctx: Mapping[str, Any]) -> tuple[dict[str, Any], bool]:
    path = _state_path(day_root)
    raw = _read_json_safe(path)
    base = _default_state(ctx)
    if not isinstance(raw, Mapping):
        return base, False

    merged = copy.deepcopy(base)
    merged["revision"] = int(raw.get("revision") or 0)
    merged["updated_at"] = raw.get("updated_at")
    if isinstance(raw.get("applied_ops"), Mapping):
        merged["applied_ops"] = {
            str(k): copy.deepcopy(dict(v))
            for k, v in list(raw["applied_ops"].items())[-MAX_APPLIED_OPS:]
            if isinstance(v, Mapping)
        }
    if isinstance(raw.get("applied_op_order"), list):
        merged["applied_op_order"] = [
            str(k) for k in raw["applied_op_order"][-MAX_APPLIED_OPS:] if str(k) in merged["applied_ops"]
        ]
    if isinstance(raw.get("last_rare_spectacle_date"), str) and len(raw["last_rare_spectacle_date"].strip()) >= 10:
        merged["last_rare_spectacle_date"] = raw["last_rare_spectacle_date"].strip()[:10]
    if isinstance(raw.get("fog_suspended_prev_date"), str) and len(raw["fog_suspended_prev_date"].strip()) >= 10:
        merged["fog_suspended_prev_date"] = raw["fog_suspended_prev_date"].strip()[:10]
    if isinstance(raw.get("alley_tail_lamp_repaired"), bool):
        merged["alley_tail_lamp_repaired"] = bool(raw["alley_tail_lamp_repaired"])
    if isinstance(raw.get("edge_walk_counts"), Mapping):
        merged["edge_walk_counts"] = {
            str(k): int(v) for k, v in raw["edge_walk_counts"].items() if isinstance(v, int)
        }
    if isinstance(raw.get("discovered_shortcuts"), list):
        merged["discovered_shortcuts"] = copy.deepcopy(raw["discovered_shortcuts"][:16])

    if isinstance(raw.get("ground_strata"), Mapping):
        gs = raw["ground_strata"]
        for k in ("puddle_depth", "snowbank_depth", "hours_since_stop", "snowbank_crust_mm"):
            if isinstance(gs.get(k), (int, float)):
                merged["ground_strata"][k] = float(gs[k])
        if isinstance(gs.get("puddle_reflects_lantern"), bool):
            merged["ground_strata"]["puddle_reflects_lantern"] = gs["puddle_reflects_lantern"]
        if isinstance(gs.get("grove_stage"), str) and gs["grove_stage"].strip():
            merged["ground_strata"]["grove_stage"] = gs["grove_stage"].strip()
        if isinstance(gs.get("grove_outcome_id"), str) and gs["grove_outcome_id"].strip():
            merged["ground_strata"]["grove_outcome_id"] = gs["grove_outcome_id"].strip()
        if isinstance(gs.get("grove_visits"), list):
            merged["ground_strata"]["grove_visits"] = copy.deepcopy(gs["grove_visits"][-MAX_GROVE_VISITS:])
        if isinstance(gs.get("last_rare_spectacle_date"), str) and not merged.get("last_rare_spectacle_date"):
            merged["last_rare_spectacle_date"] = gs["last_rare_spectacle_date"].strip()[:10]

    if isinstance(raw.get("alley_kitten"), Mapping):
        ak = raw["alley_kitten"]
        for k in ("feeding_count", "greeting_count"):
            if isinstance(ak.get(k), int):
                merged["alley_kitten"][k] = max(0, int(ak[k]))
        for k in ("nickname", "last_seen_spot", "last_seen_note", "last_interaction_at"):
            if k in ak:
                merged["alley_kitten"][k] = ak[k]

    if isinstance(raw.get("third_spaces"), Mapping):
        ts = raw["third_spaces"]
        if isinstance(ts.get("laundromat_spin_count"), int):
            merged["third_spaces"]["laundromat_spin_count"] = max(0, int(ts["laundromat_spin_count"]))
        if "last_pocket_find" in ts:
            merged["third_spaces"]["last_pocket_find"] = copy.deepcopy(ts["last_pocket_find"])
        if isinstance(ts.get("recent_third_space_visits"), list):
            merged["third_spaces"]["recent_third_space_visits"] = copy.deepcopy(
                ts["recent_third_space_visits"][-MAX_THIRD_SPACE_VISITS:]
            )
        if isinstance(ts.get("station_stamps"), list):
            merged["third_spaces"]["station_stamps"] = copy.deepcopy(
                [row for row in ts["station_stamps"] if isinstance(row, Mapping)][-MAX_STATION_STAMPS:]
            )
        if isinstance(ts.get("photobooth_strips"), list):
            merged["third_spaces"]["photobooth_strips"] = copy.deepcopy(
                [row for row in ts["photobooth_strips"] if isinstance(row, Mapping)][-MAX_PHOTOBOOTH_STRIPS:]
            )

    raw_regs_obj = raw.get("regulars")
    reg_lookup: dict[str, Mapping[str, Any]] = {}
    if isinstance(raw_regs_obj, Mapping):
        for rk, rv in raw_regs_obj.items():
            if isinstance(rv, Mapping):
                reg_lookup[str(rk)] = rv
    elif isinstance(raw_regs_obj, list):
        for rv in raw_regs_obj:
            if isinstance(rv, Mapping) and rv.get("regular_id"):
                reg_lookup[str(rv["regular_id"])] = rv
    if isinstance(raw.get("acquaintances"), list):
        for aq in raw["acquaintances"]:
            if isinstance(aq, Mapping) and aq.get("regular_id") and str(aq["regular_id"]) not in reg_lookup:
                reg_lookup[str(aq["regular_id"])] = aq

    for rid, default_row in merged["regulars"].items():
        saved_row = reg_lookup.get(rid)
        if isinstance(saved_row, Mapping):
            if isinstance(saved_row.get("familiarity_notes"), list):
                default_row["familiarity_notes"] = list(saved_row["familiarity_notes"][-MAX_FAMILIARITY_NOTES:])
            if isinstance(saved_row.get("favor_count"), int) and not isinstance(saved_row.get("favor_count"), bool):
                default_row["favor_count"] = max(0, int(saved_row["favor_count"]))
            default_row["familiarity_tier"] = _resolve_regular_familiarity_tier(saved_row)
            if "unlocked_courtesy_cn" in saved_row:
                default_row["unlocked_courtesy_cn"] = saved_row["unlocked_courtesy_cn"]
            if isinstance(saved_row.get("last_scene_cn"), str):
                default_row["last_scene_cn"] = saved_row["last_scene_cn"]
            if "last_encounter_at" in saved_row:
                default_row["last_encounter_at"] = saved_row["last_encounter_at"]
            if isinstance(saved_row.get("keeper_obsession"), Mapping):
                default_row["keeper_obsession"] = _sanitize_keeper_obsession_dict(rid, saved_row["keeper_obsession"])
            if isinstance(saved_row.get("town_courtesy_granted_tiers"), list):
                default_row["town_courtesy_granted_tiers"] = [
                    str(t) for t in saved_row["town_courtesy_granted_tiers"][:4] if str(t) in TOWN_COURTESY_GRANT_TIERS
                ]
            if isinstance(saved_row.get("known_taste_notes"), list):
                clean_tastes: list[str] = []
                for t_raw in saved_row["known_taste_notes"]:
                    if isinstance(t_raw, str):
                        ct = _strip_emojis_and_ctrl(t_raw, 16)
                        if ct and not _contains_meat_or_seafood(ct) and ct not in clean_tastes:
                            clean_tastes.append(ct)
                    if len(clean_tastes) >= MAX_REGULAR_TASTE_NOTES:
                        break
                default_row["known_taste_notes"] = clean_tastes
            if isinstance(saved_row.get("taste_observations"), Mapping):
                clean_obs: dict[str, int] = {}
                for ok_k, ok_v in list(saved_row["taste_observations"].items())[:16]:
                    ck = _strip_emojis_and_ctrl(str(ok_k), 16)
                    if ck and not _contains_meat_or_seafood(ck) and isinstance(ok_v, int) and not isinstance(ok_v, bool) and ok_v > 0:
                        clean_obs[ck] = int(ok_v)
                default_row["taste_observations"] = clean_obs
            if isinstance(saved_row.get("open_thread"), str) and saved_row["open_thread"].strip():
                c_th = _strip_emojis_and_ctrl(saved_row["open_thread"], 40)
                if c_th and not _contains_meat_or_seafood(c_th):
                    default_row["open_thread"] = c_th
            elif saved_row.get("open_thread") is None and "open_thread" in saved_row:
                default_row["open_thread"] = None
            if isinstance(saved_row.get("last_favor_day"), str) and len(saved_row["last_favor_day"].strip()) >= 10:
                default_row["last_favor_day"] = saved_row["last_favor_day"].strip()[:10]
            if isinstance(saved_row.get("keeper_obsession_unlocked"), bool):
                default_row["keeper_obsession_unlocked"] = bool(saved_row["keeper_obsession_unlocked"])
            if isinstance(saved_row.get("keeper_obsession_unlocked_at"), str) and saved_row["keeper_obsession_unlocked_at"].strip():
                default_row["keeper_obsession_unlocked_at"] = saved_row["keeper_obsession_unlocked_at"].strip()
            if isinstance(saved_row.get("keeper_obsession_clue_found"), bool):
                default_row["keeper_obsession_clue_found"] = bool(saved_row["keeper_obsession_clue_found"])

    if isinstance(raw.get("regular_errand_traces"), Mapping):
        ret = raw["regular_errand_traces"]
        if isinstance(ret.get("uncle_zhou"), Mapping):
            uz_date = ret["uncle_zhou"].get("last_lozenge_errand_date")
            if isinstance(uz_date, str) and len(uz_date.strip()) >= 10:
                merged["regular_errand_traces"]["uncle_zhou"]["last_lozenge_errand_date"] = uz_date.strip()[:10]

    if isinstance(raw.get("porch_cloth_rescue"), Mapping):
        pcr = raw["porch_cloth_rescue"]
        if isinstance(pcr.get("last_rescued_date"), str) and len(pcr["last_rescued_date"].strip()) >= 10:
            merged["porch_cloth_rescue"]["last_rescued_date"] = pcr["last_rescued_date"].strip()[:10]
        if isinstance(pcr.get("rescue_count"), int) and not isinstance(pcr.get("rescue_count"), bool):
            merged["porch_cloth_rescue"]["rescue_count"] = max(0, int(pcr["rescue_count"]))
        if isinstance(pcr.get("last_event"), Mapping):
            merged["porch_cloth_rescue"]["last_event"] = copy.deepcopy(dict(pcr["last_event"]))

    if isinstance(raw.get("scene_ring_30d"), list):
        merged["scene_ring_30d"] = [str(x) for x in raw["scene_ring_30d"][-MAX_SCENE_RING:]]

    if isinstance(raw.get("economy_and_favors"), Mapping):
        ef = raw["economy_and_favors"]
        for k in ("yesterday_gale", "carrying_empty_bottle"):
            if isinstance(ef.get(k), bool):
                merged["economy_and_favors"][k] = ef[k]
        for k in ("rainy_streak_days", "bottles_returned_this_week", "surplus_bag_claim_count"):
            if isinstance(ef.get(k), int):
                merged["economy_and_favors"][k] = max(0, int(ef[k]))
        if "surplus_bag_claimed_date" in ef:
            merged["economy_and_favors"]["surplus_bag_claimed_date"] = ef["surplus_bag_claimed_date"]
        if isinstance(ef.get("recent_favors"), list):
            merged["economy_and_favors"]["recent_favors"] = copy.deepcopy(ef["recent_favors"][-MAX_FAVOR_LOGS:])

    if isinstance(raw.get("partner_presence"), Mapping):
        pp = raw["partner_presence"]
        for k in (
            "location_id",
            "raw_location_id",
            "status",
            "bringing_umbrella",
            "companion_note",
            "last_walk_seconds",
            "last_body_tag",
            "updated_at",
            "dual_walk",
            "guest_mode",
        ):
            if k in pp:
                merged["partner_presence"][k] = pp[k]
        raw_ps = pp.get("presence_state")
        if isinstance(raw_ps, str) and raw_ps in PARTNER_PRESENCE_STATES:
            merged["partner_presence"]["presence_state"] = raw_ps
        else:
            st_val = str(merged["partner_presence"].get("status") or "home")
            loc_val = _normalize_spot_id(merged["partner_presence"].get("location_id"), allow_away=True, default="home")
            if st_val == "walking_together":
                merged["partner_presence"]["presence_state"] = "co_walking"
            elif loc_val == "home" and st_val == "home":
                merged["partner_presence"]["presence_state"] = "at_home"
            else:
                merged["partner_presence"]["presence_state"] = "away_outside"
        if isinstance(pp.get("partner_carry_slot"), list):
            clean_slot: list[dict[str, Any]] = []
            for item in pp["partner_carry_slot"]:
                if isinstance(item, Mapping):
                    lbl = _strip_emojis_and_ctrl(str(item.get("item_label_cn") or ""), 24)
                    if lbl and not _contains_meat_or_seafood(lbl):
                        qty = item.get("quantity", 1)
                        if isinstance(qty, bool) or not isinstance(qty, int) or qty < 1 or qty > 2:
                            qty = 1
                        disp = _strip_emojis_and_ctrl(str(item.get("display_cn") or f"{lbl}×{qty}"), 28)
                        clean_slot.append({
                            "item_label_cn": lbl,
                            "quantity": qty,
                            "display_cn": disp,
                            "spot_id": _normalize_spot_id(item.get("spot_id"), default="bakery_corner"),
                            "picked_at": item.get("picked_at"),
                        })
                if len(clean_slot) >= MAX_PARTNER_CARRY_ITEMS:
                    break
            merged["partner_presence"]["partner_carry_slot"] = clean_slot
        raw_err = pp.get("held_errand_id")
        if isinstance(raw_err, str) and raw_err.strip():
            ce = _strip_emojis_and_ctrl(raw_err, 64)
            if ce and not _contains_meat_or_seafood(ce):
                merged["partner_presence"]["held_errand_id"] = ce
        elif "held_errand_id" in pp and raw_err is None:
            merged["partner_presence"]["held_errand_id"] = None
        if isinstance(pp.get("held_errand"), Mapping):
            merged["partner_presence"]["held_errand"] = copy.deepcopy(dict(pp["held_errand"]))
        if isinstance(pp.get("street_corner_bump"), Mapping):
            merged["partner_presence"]["street_corner_bump"] = copy.deepcopy(dict(pp["street_corner_bump"]))

    if isinstance(raw.get("home_delivery_notes"), list):
        merged["home_delivery_notes"] = copy.deepcopy(
            [row for row in raw["home_delivery_notes"] if isinstance(row, Mapping)][-MAX_HOME_DROP_NOTES:]
        )

    if isinstance(raw.get("completed_errands"), list):
        merged["completed_errands"] = copy.deepcopy(
            [row for row in raw["completed_errands"] if isinstance(row, Mapping)][-MAX_COMPLETED_ERRANDS:]
        )

    if isinstance(raw.get("ta_state"), Mapping):
        ts_ta = raw["ta_state"]
        for k in (
            "location_override",
            "raw_location_id",
            "solo_walk_lock",
            "resting",
            "sleeping",
            "sick",
            "refusal_lock_active",
            "returning_home_progress",
            "companion_note",
            "updated_at",
        ):
            if k in ts_ta:
                merged["ta_state"][k] = ts_ta[k]

    if isinstance(raw.get("town_moments_state"), Mapping):
        tms_raw = raw["town_moments_state"]
        tms_out = merged["town_moments_state"]
        for int_k in (
            "crossing_pause_count",
            "bench_pause_count",
            "footbath_count",
            "loaned_umbrella_return_count",
        ):
            if isinstance(tms_raw.get(int_k), int) and not isinstance(tms_raw.get(int_k), bool):
                tms_out[int_k] = max(0, int(tms_raw[int_k]))
        if isinstance(tms_raw.get("foot_warmth_recovered"), bool):
            tms_out["foot_warmth_recovered"] = bool(tms_raw["foot_warmth_recovered"])
        for str_k in ("loaned_umbrella_venue_id", "loaned_umbrella_borrowed_at", "rain_cleared_at", "missed_market_date"):
            val_s = tms_raw.get(str_k)
            if isinstance(val_s, str) and val_s.strip():
                tms_out[str_k] = _strip_emojis_and_ctrl(val_s.strip(), 64)
            elif str_k in tms_raw and val_s is None:
                tms_out[str_k] = None
        for map_k in (
            "last_crossing_pause",
            "last_bench_pause",
            "last_footbath",
            "last_umbrella_event",
            "last_damp_bench_action",
            "last_market_trace_seen",
            "last_curio_note",
        ):
            if isinstance(tms_raw.get(map_k), Mapping):
                tms_out[map_k] = copy.deepcopy(dict(tms_raw[map_k]))
        if isinstance(tms_raw.get("curio_unlocked_shortcuts"), list):
            tms_out["curio_unlocked_shortcuts"] = [
                _strip_emojis_and_ctrl(str(x), 48)
                for x in tms_raw["curio_unlocked_shortcuts"][:16]
                if isinstance(x, str) and str(x).strip()
            ]

    if isinstance(raw.get("last_umbrella_reunion"), Mapping):
        merged["last_umbrella_reunion"].update(copy.deepcopy(raw["last_umbrella_reunion"]))

    if isinstance(raw.get("drifting_bookbox"), list):
        books_out: list[dict[str, Any]] = []
        for row in raw["drifting_bookbox"][-MAX_DRIFTING_BOOKS:]:
            if isinstance(row, Mapping) and row.get("book_id") and row.get("book_title"):
                item = copy.deepcopy(dict(row))
                notes = item.get("margin_notes")
                item["margin_notes"] = (
                    list(notes[-MAX_BOOK_MARGIN_NOTES:]) if isinstance(notes, list) else []
                )
                books_out.append(item)
        merged["drifting_bookbox"] = books_out

    if isinstance(raw.get("bulletin_followups"), list):
        notices_out: list[dict[str, Any]] = []
        for row in raw["bulletin_followups"][-MAX_BULLETIN_NOTICES:]:
            if isinstance(row, Mapping) and row.get("notice_id"):
                item = copy.deepcopy(dict(row))
                fus = item.get("followups")
                item["followups"] = (
                    list(fus[-MAX_BULLETIN_FOLLOWUPS:]) if isinstance(fus, list) else []
                )
                notices_out.append(item)
        merged["bulletin_followups"] = notices_out

    if isinstance(raw.get("desire_witnesses"), Mapping):
        dw_raw = raw["desire_witnesses"]
        dw_out = merged["desire_witnesses"]
        for k_name, cap in (
            ("keeper_challenges", MAX_KEEPER_DESIRE_CHALLENGES),
            ("street_temptations", MAX_STREET_TEMPTATION_WITNESSES),
            ("secret_grove_witnesses", MAX_SECRET_GROVE_WITNESSES),
            ("plaza_milestones", MAX_PLAZA_MILESTONE_WITNESSES),
        ):
            raw_list = dw_raw.get(k_name)
            if isinstance(raw_list, list):
                cleaned_rows: list[dict[str, Any]] = []
                for entry in raw_list[-cap:]:
                    if not isinstance(entry, Mapping):
                        continue
                    ecopy = copy.deepcopy(dict(entry))
                    blob = " ".join(str(v) for v in ecopy.values() if isinstance(v, str))
                    if _contains_meat_or_seafood(blob):
                        continue
                    cleaned_rows.append(ecopy)
                dw_out[k_name] = cleaned_rows

    return merged, True


def _deterministic_seed(tag: str) -> int:
    digest = hashlib.sha256(tag.encode("utf-8")).digest()
    return int.from_bytes(digest[:4], "big")


def _compute_walk_between(
    state: Mapping[str, Any],
    from_spot: str,
    to_spot: str,
    *,
    carried_heavy_count: int = 0,
) -> dict[str, Any]:
    if from_spot == "away" or to_spot == "away":
        return {
            "from_spot": from_spot,
            "to_spot": to_spot,
            "from_elevation_m": 0,
            "from_z_elev": 0,
            "elevation_m": 0,
            "z_elev": 0,
            "walk_seconds": 0,
            "base_walk_seconds": 0,
            "elevation_delta": 0,
            "elevation_delta_m": 0,
            "body_tag": "off_town_transition",
            "is_adjacent": False,
            "shortcut_applied": False,
            "shortcut_id": None,
        }

    elev_from = int(SPOT_ELEVATION_SPECS[from_spot]["elevation_m"])
    elev_to = int(SPOT_ELEVATION_SPECS[to_spot]["elevation_m"])
    if from_spot == to_spot:
        return {
            "from_spot": from_spot,
            "to_spot": to_spot,
            "from_elevation_m": elev_from,
            "from_z_elev": elev_from,
            "elevation_m": elev_to,
            "z_elev": elev_to,
            "walk_seconds": 0,
            "base_walk_seconds": 0,
            "elevation_delta": 0,
            "elevation_delta_m": 0,
            "body_tag": "steady",
            "is_adjacent": False,
            "shortcut_applied": False,
            "shortcut_id": None,
        }

    edge = _canonical_edge(from_spot, to_spot)
    edge_spec = ADJACENT_EDGE_SPECS.get(edge)
    is_adjacent = edge_spec is not None
    if edge_spec is not None:
        base_sec = int(edge_spec["base_seconds"])
        slope_style = str(edge_spec["slope_style"])
    else:
        base_sec = max(
            180,
            abs(
                int(SPOT_ELEVATION_SPECS[from_spot]["base_seconds_from_home"])
                - int(SPOT_ELEVATION_SPECS[to_spot]["base_seconds_from_home"])
            )
            + 120,
        )
        slope_style = (
            "stepped"
            if (
                SPOT_ELEVATION_SPECS[from_spot]["slope_style"] == "stepped"
                or SPOT_ELEVATION_SPECS[to_spot]["slope_style"] == "stepped"
            )
            else "gentle"
        )

    raw_walk = fabric.compute_slope_walk_seconds(
        base_sec,
        elev_from,
        elev_to,
        slope_style=slope_style,
        carried_heavy_count=max(0, int(carried_heavy_count)),
    )
    walk_seconds = int(raw_walk["walk_seconds"])
    shortcut_applied = False
    shortcut_id: Optional[str] = None
    if edge_spec is not None:
        ekey = _edge_key(from_spot, to_spot)
        discovered_ids = {
            str(item.get("shortcut_id") or "")
            for item in state.get("discovered_shortcuts", [])
            if isinstance(item, Mapping)
        }
        if int(state.get("edge_walk_counts", {}).get(ekey, 0)) >= 2 or str(edge_spec["shortcut_id"]) in discovered_ids:
            shortcut_applied = True
            shortcut_id = str(edge_spec["shortcut_id"])
            walk_seconds = max(45, int(round(walk_seconds * 0.85)))

    elev_delta = int(raw_walk["elevation_delta"])
    return {
        "from_spot": from_spot,
        "to_spot": to_spot,
        "from_elevation_m": elev_from,
        "from_z_elev": elev_from,
        "elevation_m": elev_to,
        "z_elev": elev_to,
        "walk_seconds": walk_seconds,
        "base_walk_seconds": int(raw_walk["walk_seconds"]),
        "elevation_delta": elev_delta,
        "elevation_delta_m": elev_delta,
        "body_tag": str(raw_walk["body_tag"]),
        "is_adjacent": is_adjacent,
        "shortcut_applied": shortcut_applied,
        "shortcut_id": shortcut_id,
    }


def _record_edge_walk_and_shortcut(
    state: dict[str, Any],
    from_spot: str,
    to_spot: str,
    now_iso: str,
) -> Optional[dict[str, Any]]:
    if from_spot == to_spot or from_spot not in VALID_SPOT_IDS or to_spot not in VALID_SPOT_IDS:
        return None
    edge = _canonical_edge(from_spot, to_spot)
    edge_spec = ADJACENT_EDGE_SPECS.get(edge)
    if edge_spec is None:
        return None

    ekey = _edge_key(from_spot, to_spot)
    counts = state.setdefault("edge_walk_counts", {})
    counts[ekey] = int(counts.get(ekey, 0)) + 1

    existing_ids = {str(item.get("shortcut_id")) for item in state.get("discovered_shortcuts", [])}
    if counts[ekey] >= 2 and edge_spec["shortcut_id"] not in existing_ids:
        entry = {
            "shortcut_id": str(edge_spec["shortcut_id"]),
            "edge": [edge[0], edge[1]],
            "name_cn": str(edge_spec["shortcut_name_cn"]),
            "walk_count": counts[ekey],
            "unlocked_at": now_iso,
        }
        state.setdefault("discovered_shortcuts", []).append(entry)
        return entry
    for item in state.get("discovered_shortcuts", []):
        if item.get("shortcut_id") == edge_spec["shortcut_id"]:
            item["walk_count"] = counts[ekey]
            break
    return None


def _resolve_kitten_view(state: Mapping[str, Any], days_lived: int, theme: str) -> dict[str, Any]:
    ak = state["alley_kitten"]
    if days_lived <= 6:
        stage = "tiny_kitten"
        stage_label_cn = "巴掌大奶猫"
        appearance_cn = "缩在纸箱阴影里的巴掌大奶猫，尾巴还立不稳。"
    elif days_lived <= 29:
        stage = "curious_juvenile"
        stage_label_cn = "满巷蹿的小半大猫"
        appearance_cn = "耳朵支棱、满巷蹿的小半大猫，听见脚步会先躲到花盆后头偷看。"
    else:
        stage = "sunlit_regular"
        stage_label_cn = "蹲墙头晒太阳的熟脸橘猫"
        appearance_cn = "蹲在矮墙头晒太阳的熟脸橘猫，看见熟人走过会慢悠悠甩两下尾巴。"

    last_spot = _normalize_spot_id(ak.get("last_seen_spot"), default="blank_grove")
    return {
        "days_lived": int(days_lived),
        "stage": stage,
        "stage_label_cn": stage_label_cn,
        "appearance_cn": appearance_cn,
        "feeding_count": int(ak.get("feeding_count", 0)),
        "greeting_count": int(ak.get("greeting_count", 0)),
        "nickname": ak.get("nickname"),
        "last_seen_spot": last_spot,
        "last_seen_spot_name_cn": _spot_name_cn(theme, last_spot),
        "last_seen_note": str(ak.get("last_seen_note") or "在老树影子里晒太阳。"),
        "last_interaction_at": ak.get("last_interaction_at"),
    }


def _project_ground_strata(
    state: Mapping[str, Any],
    ctx: Mapping[str, Any],
) -> dict[str, Any]:
    gs = state["ground_strata"]
    days_lived = int(ctx["days_lived"])
    grove_visits = list(gs.get("grove_visits", []))
    season = str(ctx.get("season") or "autumn")
    weather = str(ctx.get("weather") or "clear")
    grove_evo = _evolve_blank_grove_extended(
        days_lived,
        grove_visits,
        weekday=ctx.get("weekday"),
        hour=ctx.get("hour"),
        weather=weather,
    )
    grove_stage = str(grove_evo["grove_stage"])
    ivy = _compute_north_wall_ivy(ctx)
    shade_factor = 0.35 if weather == "snow" else _SEASON_SNOW_SHADE_FACTOR.get(season, 0.35)
    pulse = ctx.get("season_solar") if isinstance(ctx.get("season_solar"), Mapping) else {}
    micro = pulse.get("microclimate") if isinstance(pulse.get("microclimate"), Mapping) else {}
    seasonal_tone_cn = str(
        micro.get("blank_grove_tone_cn")
        or season_pulse.SEASON_MICROCLIMATE_PROFILES.get(season, season_pulse.SEASON_MICROCLIMATE_PROFILES["autumn"])["blank_grove_tone_cn"]
    )

    settled = fabric.settle_ground_puddle_and_snowbank(
        hours_since_stop=float(gs.get("hours_since_stop", 4.0)),
        initial_water=float(gs.get("puddle_depth", 0.0)),
        initial_snow_mm=float(gs.get("snowbank_depth", 0.0)),
        shade_factor=shade_factor,
    )
    compact_core = {
        "p": round(float(gs.get("puddle_depth", 0.0)), 2),
        "s": round(float(gs.get("snowbank_depth", 0.0)), 1),
        "h": round(float(gs.get("hours_since_stop", 4.0)), 1),
        "l": bool(settled["puddle_reflects_lantern"]),
        "c": float(settled["snowbank_crust_mm"]),
        "g": grove_evo["grove_outcome_id"],
        "n": len(grove_visits),
        "i": ivy["stage"][0],
    }
    compact_bytes = len(json.dumps(compact_core, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))

    return {
        "puddle_depth": round(float(gs.get("puddle_depth", 0.0)), 2),
        "snowbank_depth": round(float(gs.get("snowbank_depth", 0.0)), 1),
        "hours_since_stop": round(float(gs.get("hours_since_stop", 4.0)), 1),
        "puddle_reflects_lantern": bool(settled["puddle_reflects_lantern"]),
        "snowbank_crust_mm": float(settled["snowbank_crust_mm"]),
        "grove_stage": grove_stage,
        "grove_outcome_id": grove_evo["grove_outcome_id"],
        "days_lived_threshold": int(grove_evo["days_lived_threshold"]),
        "visits_threshold": int(grove_evo["visits_threshold"]),
        "rain_sheltered_reading": bool(grove_evo["rain_sheltered_reading"]),
        "saturday_market_active": bool(grove_evo["saturday_market_active"]),
        "saturday_market_unlocked": bool(grove_evo["saturday_market_unlocked"]),
        "sunlit_cat_steps_active": bool(grove_evo["sunlit_cat_steps_active"]),
        "sunlit_cat_steps_unlocked": bool(grove_evo["sunlit_cat_steps_unlocked"]),
        "north_wall_ivy_stage": str(ivy["stage"]),
        "north_wall_ivy_accumulated_temp_c": float(ivy["accumulated_temp_c"]),
        "enamel_town_plaque_visible": bool(ivy["enamel_town_plaque_visible"]),
        "north_wall_ivy": ivy,
        "seasonal_tone_cn": seasonal_tone_cn,
        "grove_visit_count": len(grove_visits),
        "grove_visits": copy.deepcopy(grove_visits),
        "compact_strata_bytes": compact_bytes,
    }


def _parse_iso_date_safe(raw_date: Any) -> Optional[date]:
    if not isinstance(raw_date, str) or len(raw_date.strip()) < 10:
        return None
    try:
        return date.fromisoformat(raw_date.strip()[:10])
    except ValueError:
        return None


def _rare_spectacle_cooldown_status(
    current_date_str: str,
    last_rare_spectacle_date: Optional[str],
) -> tuple[bool, int]:
    cur_d = _parse_iso_date_safe(current_date_str)
    last_d = _parse_iso_date_safe(last_rare_spectacle_date)
    if cur_d is None or last_d is None:
        return False, 0
    gap = (cur_d - last_d).days
    if gap == 0:
        return False, 0
    if 0 < gap < RARE_SPECTACLE_COOLDOWN_DAYS:
        return True, RARE_SPECTACLE_COOLDOWN_DAYS - gap
    if gap < 0 and abs(gap) < RARE_SPECTACLE_COOLDOWN_DAYS:
        return True, RARE_SPECTACLE_COOLDOWN_DAYS - abs(gap)
    return False, 0


def _compute_rare_spectacle(
    ctx: Mapping[str, Any],
    strata: Mapping[str, Any],
    lunar: Mapping[str, Any],
    *,
    last_rare_spectacle_date: Optional[str] = None,
    facing_direction: Optional[str] = None,
) -> Optional[dict[str, Any]]:
    weather = str(ctx["weather"]).strip().lower()
    hour = int(ctx["hour"])
    day_of_month = int(ctx["day_of_month"])
    month = int(ctx.get("month") or _parse_iso_date_safe(ctx.get("date_str") or "2026-10-01").month)  # type: ignore[union-attr]
    season = str(ctx.get("season") or "autumn")
    eff_last_date = (
        last_rare_spectacle_date
        if last_rare_spectacle_date is not None
        else ctx.get("last_rare_spectacle_date")
    )
    in_cooldown, cooldown_remaining = _rare_spectacle_cooldown_status(
        str(ctx.get("date_str") or ""),
        str(eff_last_date) if eff_last_date else None,
    )
    if in_cooldown:
        return None

    norm_facing = str(
        facing_direction if facing_direction is not None else (ctx.get("facing_direction") or "")
    ).strip().lower()

    if weather == "snow" and (hour >= 20 or hour <= 7 or float(strata["snowbank_depth"]) <= 20.0):
        return {
            "spectacle_id": "first_snow_hush",
            "title_cn": "初雪静巷",
            "spot_id": "blank_grove",
            "elevation_m": SPOT_ELEVATION_SPECS["blank_grove"]["elevation_m"],
            "z_elev": SPOT_ELEVATION_SPECS["blank_grove"]["elevation_m"],
            "noise_dampening_ratio": 0.58,
            "cross_street_noise_zeroed": True,
            "cooldown_days": RARE_SPECTACLE_COOLDOWN_DAYS,
            "cooldown_remaining_days": cooldown_remaining,
            "outbound_push_allowed": False,
            "description_cn": "细雪压住整条巷子的脚步声，户外底噪压低一半以上，旧木檐下只剩一片安安静静的白。",
        }

    if weather in MISTY_WEATHERS and 5 <= hour <= 8:
        return {
            "spectacle_id": "hillside_sea_of_clouds",
            "title_cn": "坡顶晨雾云海",
            "spot_id": "hillside_overlook",
            "elevation_m": SPOT_ELEVATION_SPECS["hillside_overlook"]["elevation_m"],
            "z_elev": SPOT_ELEVATION_SPECS["hillside_overlook"]["elevation_m"],
            "fog_ceiling_elevation_m": 24,
            "cooldown_days": RARE_SPECTACLE_COOLDOWN_DAYS,
            "cooldown_remaining_days": cooldown_remaining,
            "outbound_push_allowed": False,
            "description_cn": "山坡下方全被薄白晨雾盖住，站在高处石阶上只看见几片屋脊浮在雾面。",
        }

    is_sunshower = weather in ("sunshower", "sun_shower") or (
        season == "summer"
        and 16 <= hour <= 19
        and (
            weather in ("shower", "drizzle")
            or (
                weather == "clear"
                and 0.0 < float(strata.get("hours_since_stop", 4.0)) <= 0.5
                and float(strata.get("puddle_depth", 0.0)) > 0.0
            )
        )
    )
    if is_sunshower:
        if norm_facing == "east":
            return {
                "spectacle_id": "sunshower_double_rainbow",
                "title_cn": "东天太阳雨双彩虹",
                "spot_id": "river_pier",
                "elevation_m": SPOT_ELEVATION_SPECS["river_pier"]["elevation_m"],
                "sky_sector": "east",
                "facing_direction": "east",
                "double_rainbow_visible": True,
                "window_tint_cue_only": False,
                "window_tint_cue_cn": "清透金粉亮色漫过水岸，正东天空横跨一主一霓两道彩虹。",
                "cooldown_days": RARE_SPECTACLE_COOLDOWN_DAYS,
                "cooldown_remaining_days": cooldown_remaining,
                "outbound_push_allowed": False,
                "description_cn": "西边斜阳穿过刚停的急雨，面向正东水岸抬头，恰撞见横跨东天的一主一霓双彩虹。",
            }
        return {
            "spectacle_id": "sunshower_window_tint_cue",
            "title_cn": "窗外清透金粉天光",
            "spot_id": "home",
            "elevation_m": SPOT_ELEVATION_SPECS["home"]["elevation_m"],
            "sky_sector": "east",
            "required_facing_direction": "east",
            "facing_direction": norm_facing or "non_east",
            "double_rainbow_visible": False,
            "window_tint_cue_only": True,
            "window_tint_cue_cn": "窗外天光泛着奇异的清透金粉亮色，当前朝向被屋墙挡住视线。",
            "cooldown_days": RARE_SPECTACLE_COOLDOWN_DAYS,
            "cooldown_remaining_days": cooldown_remaining,
            "outbound_push_allowed": False,
            "description_cn": "窗外天光泛着奇异的清透金粉亮色，当前朝向被屋墙挡住视线。",
        }

    lunar_age = float(lunar.get("lunar_age_days", 15.0))
    is_new_moon = (
        lunar_age <= 1.8
        or lunar_age >= 27.73
        or bool(lunar.get("is_new_moon_window"))
    )
    if (
        month == 8
        and (hour >= 20 or hour <= 3)
        and weather in ("clear", "breezy_cool", "sea_breeze")
        and is_new_moon
    ):
        return {
            "spectacle_id": "august_new_moon_bioluminescent_surf",
            "title_cn": "八月暗月荧光浪",
            "spot_id": "river_pier",
            "elevation_m": SPOT_ELEVATION_SPECS["river_pier"]["elevation_m"],
            "requires_unlit_dark_beach": True,
            "scoop_glow_seconds": 2,
            "bottle_collectible_allowed": False,
            "cooldown_days": RARE_SPECTACLE_COOLDOWN_DAYS,
            "cooldown_remaining_days": cooldown_remaining,
            "outbound_push_allowed": False,
            "description_cn": "八月新月暗夜避开码头强光路灯往暗滩走二十步，拍岸浪沫碎开一弯幽蓝微光，掬水晃动两秒闪过蓝星即归清透。",
        }

    if weather in ("clear", "breezy_cool", "drizzle") and 20 <= hour <= 22 and (
        day_of_month % 5 == 0 or bool(lunar.get("is_full_moon_window"))
    ):
        return {
            "spectacle_id": "missed_ferry_pier_glow",
            "title_cn": "末班渡口水光",
            "spot_id": "river_pier",
            "elevation_m": SPOT_ELEVATION_SPECS["river_pier"]["elevation_m"],
            "outbound_push_allowed": False,
            "description_cn": "末班船刚离岸不久，浮标灯和月色在水面拉出一道晃动的长光带。",
        }

    if weather == "clear" and 17 <= hour <= 18 and (
        day_of_month % 4 == 0 or bool(strata.get("puddle_reflects_lantern"))
    ):
        return {
            "spectacle_id": "sunset_lantern_cascade",
            "title_cn": "晚霞斜坡灯影",
            "spot_id": "hillside_overlook",
            "elevation_m": SPOT_ELEVATION_SPECS["hillside_overlook"]["elevation_m"],
            "outbound_push_allowed": False,
            "description_cn": "夕阳贴着坡道屋檐斜切下来，石阶和水洼顺着地势亮成一串暖色。",
        }

    pulse = ctx.get("season_solar") if isinstance(ctx.get("season_solar"), Mapping) else {}
    solar_term = pulse.get("solar_term") if isinstance(pulse.get("solar_term"), Mapping) else {}
    is_term_day = bool(solar_term.get("is_term_day", False))
    fair_sky = weather in ("clear", "breezy_cool", "cold_clear")

    if fair_sky:
        if season == "spring" and (is_term_day or (9 <= hour <= 17 and day_of_month % 7 == 0)):
            return {
                "spectacle_id": "spring_petal_drift",
                "title_cn": "春巷落瓣微风",
                "spot_id": "blank_grove",
                "elevation_m": SPOT_ELEVATION_SPECS["blank_grove"]["elevation_m"],
                "outbound_push_allowed": False,
                "description_cn": "春风斜过老树枝梢，零星浅色花瓣慢慢落进石阶缝里，整条巷子显得格外松弛。",
            }
        if season == "summer" and (is_term_day or (19 <= hour <= 22 and day_of_month % 7 == 0)):
            return {
                "spectacle_id": "summer_firefly_pier_breeze",
                "title_cn": "夏夜渡口流萤晚风",
                "spot_id": "river_pier",
                "elevation_m": SPOT_ELEVATION_SPECS["river_pier"]["elevation_m"],
                "outbound_push_allowed": False,
                "description_cn": "夏夜退热后的水岸微风贴着栏杆吹过，草丛与木桩边偶有零星流萤轻轻一闪。",
            }
        if season == "autumn" and (is_term_day or (15 <= hour <= 17 and day_of_month % 7 == 0)):
            return {
                "spectacle_id": "autumn_ginkgo_golden_steps",
                "title_cn": "深秋石阶金叶斜阳",
                "spot_id": "hillside_overlook",
                "elevation_m": SPOT_ELEVATION_SPECS["hillside_overlook"]["elevation_m"],
                "outbound_push_allowed": False,
                "description_cn": "低斜的秋阳照在半山石阶上，风一吹过，金黄银杏叶顺着台阶边缘铺出一道亮色。",
            }
        if season == "winter" and (is_term_day or (6 <= hour <= 9 and day_of_month % 7 == 0)):
            return {
                "spectacle_id": "winter_rime_roof_glint",
                "title_cn": "冬晨屋脊薄霜晴光",
                "spot_id": "hillside_overlook",
                "elevation_m": SPOT_ELEVATION_SPECS["hillside_overlook"]["elevation_m"],
                "outbound_push_allowed": False,
                "description_cn": "寒晨瓦檐与坡道木栏覆着一层极细的白霜，头一缕晴光落下来时泛起清亮微光。",
            }

    return None


def _regular_schedule_state(regular_id: str, hour: int, weather: str) -> tuple[str, bool, str]:
    rainy = _is_rainy(weather)
    if regular_id == "auntie_lin":
        if 6 <= hour <= 11:
            return "bakery_corner", True, "早炉刚开，柜台边排满热盐卷。"
        if 12 <= hour <= 17:
            return "bakery_corner", True, "午后揉面补货，顺手照看门外小黑板。"
        if 18 <= hour <= 21:
            note = "雨夜七点后把未卖完的面包扎成半价余粮袋。" if rainy else "傍晚擦净玻璃柜，准备慢慢收炉。"
            return "bakery_corner", True, note
        return "bakery_corner", False, "铺子熄了招牌灯，回楼上歇息了。"

    if regular_id == "uncle_zhou":
        if 10 <= hour <= 11:
            return "old_bookshop", True, "上午刚卸下木门板，在店里整理旧书目录与画册。"
        if 12 <= hour <= 18:
            return "old_bookshop", True, "下午在灯下整理旧书目录与画册。"
        if 19 <= hour <= 20:
            if weather == "heavy_rain":
                return "old_bookshop", True, "雨势太大，在门廊内侧替巷口猫碗留了干粮。"
            return "blank_grove", True, "傍晚提着水壶出来替巷侧猫碗添水。"
        return "old_bookshop", False, "木门板已合上，店里只留一盏小台灯。"

    if regular_id == "student_chen":
        if hour >= 19 or hour <= 2:
            return "coin_laundromat", True, "晚班后来烘衣房等滚筒停稳，顺手画速写。"
        if 14 <= hour <= 17:
            return "old_bookshop", True, "下午在旧书铺翻看老画报和设计集。"
        return "coin_laundromat", False, "白天补觉或忙功课，还没出门。"

    if regular_id == "feeder_su":
        if (6 <= hour <= 8) or (17 <= hour <= 19):
            spot = "bakery_corner" if weather == "heavy_rain" else "blank_grove"
            note = "躲在面包铺屋檐下唤巷口的小猫。" if weather == "heavy_rain" else "一早一晚准点来老树下照看巷口小猫。"
            return spot, True, note
        if hour == 10:
            return "bakery_corner", True, "上午顺路买两只吐司，和林姨聊两句天色。"
        return "blank_grove", False, "忙自家事务去了，傍晚还会绕来巷口。"

    # keeper_he
    if 8 <= hour <= 12:
        if weather in ("clear", "breezy_cool"):
            return "hillside_overlook", True, "上午上坡晾茶叶顺便看海风走势。"
        return "river_pier", True, "雨天守在渡口茶亭里温着一壶老姜茶。"
    if 13 <= hour <= 20:
        note = "雨丝飘进亭角，炉上始终温着半壶热姜茶。" if rainy else "守在渡口木亭里看船期，偶尔给熟脸倒杯热茶。"
        return "river_pier", True, note
    return "river_pier", False, "末班船过后收好竹凳，回屋歇着了。"


def _qualitative_familiarity(favor_count: int) -> tuple[str, str]:
    if favor_count <= 0:
        return "点头之交", "平时碰面会温和点个头"
    if favor_count <= 2:
        return "常打招呼", "顺路遇上会互相搭把手、聊两句天气"
    return "会互相留一盏灯", "常来常往的熟脸街坊，彼此记挂着生活小事"


_REGULAR_CLOSED_SCENES: dict[str, dict[str, tuple[str, ...]]] = {
    "auntie_lin": {
        "causes": (
            "夜里招牌灯刚熄下",
            "打烊后的铺子静悄悄的",
            "清晨开炉前的微凉空巷",
        ),
        "actions": (
            "林姨把木案上的烤盘收整归位",
            "林姨隔着玻璃柜检查了明早的面团",
            "林姨在屋里备好明早要用的盐与黄油",
        ),
        "tails": (
            "玻璃门里只剩一点安稳余温",
            "铺前石阶清清爽爽",
            "明早推门时又会飘出新炉麦香",
        ),
    },
    "uncle_zhou": {
        "causes": (
            "上午开铺前木门板还虚掩着",
            "夜里木门板已经合拢",
            "巷子刚安静下来",
        ),
        "actions": (
            "周叔在柜台后静静理着待上架的旧画册",
            "周叔坐在小台灯下誊抄借阅目录",
            "周叔用棉布先掸去书脊浮灰",
        ),
        "tails": (
            "屋里满是晒过太阳的旧纸气味",
            "门板外的小巷清亮安静",
            "柜台角压着几张整齐的书单",
        ),
    },
    "student_chen": {
        "causes": (
            "上午窗帘还拉着半幅",
            "白天补觉后的屋里静悄悄的",
            "傍晚出发前整理着画具",
        ),
        "actions": (
            "小陈把速写本和铅笔留在桌角歇着",
            "小陈在屋里慢慢修补昨天画到一半的草图",
            "小陈还没背上帆布包出门",
        ),
        "tails": (
            "烘衣房角落此刻安安静静空着折凳",
            "要等下午逛书铺或晚班后才会在巷口碰见",
            "桌边搁着一只洗净的旧马克杯",
        ),
    },
    "feeder_su": {
        "causes": (
            "上午刚忙完一轮喂猫",
            "白天巷口老树下风轻日净",
            "夜里巷子彻底静了下来",
        ),
        "actions": (
            "苏姐刚收拾完猫碟回屋忙家事去了",
            "苏姐留在矮墙根的猫水碗干干净净",
            "苏姐提前替墙根纸箱理平了旧毛巾",
        ),
        "tails": (
            "石阶干爽整洁，橘猫在墙头眯眼打盹",
            "巷口地面收拾得不留一点碎屑",
            "等傍晚苏姐忙完还会顺路绕过来看猫",
        ),
    },
    "keeper_he": {
        "causes": (
            "夜里末班船过后水面彻底静下来",
            "清晨开亭前水岸还带着凉气",
        ),
        "actions": (
            "何叔收好檐下竹凳回屋歇着了",
            "何叔把粗瓷茶壶洗净倒扣在木架上",
        ),
        "tails": (
            "岸边缆绳随水波轻晃",
            "渡口木亭安安静静守着水岸",
        ),
    },
}

_REGULAR_EXTRA_COHERENT_POOLS: dict[str, dict[str, tuple[str, ...]]] = {
    "auntie_lin": {
        "causes": (
            "上午阳光照进面包铺",
            "午后巷口风面平缓",
            "烤箱计时器刚轻响一声",
        ),
        "actions": (
            "林姨把刚出炉的盐卷码进藤篮",
            "林姨拿干布拭亮木柜边角",
        ),
        "tails": (
            "柜台边整齐摆着温热面包",
        ),
    },
    "uncle_zhou": {
        "causes": (
            "上午刚卸下木门板",
            "窗外天光匀净照进旧书铺",
        ),
        "actions": (
            "周叔顺手把门边木箱里的画册理平",
        ),
        "tails": (),
    },
    "student_chen": {
        "causes": (
            "午后靠窗书架边格外安静",
            "下午刚从巷口逛进旧书铺",
        ),
        "actions": (
            "小陈站在木架旁翻看老画报和设计集",
        ),
        "tails": (
            "屋里弥漫着晒过太阳的旧纸气味",
        ),
    },
    "feeder_su": {
        "causes": (
            "上午老树叶影晃在石阶边",
            "晴天风里带着干爽草木气",
            "午后巷口难得安静",
        ),
        "actions": (
            "苏姐把干净猫水碗摆回矮墙阴凉处",
            "苏姐顺手拾起树根旁飘落的几片干叶",
        ),
        "tails": (),
    },
    "keeper_he": {
        "causes": (
            "上午坡顶天光清亮",
            "午后水岸风纹平展",
        ),
        "actions": (
            "何叔在坡顶晾开一筛茶叶顺便看海风",
            "何叔顺手替茶亭木桌抹去细灰",
        ),
        "tails": (
            "远处渡口水面风纹清透",
            "山风里带着淡淡干茶香",
        ),
    },
}

_SCENE_RAIN_ONLY_TOKENS: tuple[str, ...] = ("雨帘", "雨点", "雨丝", "雨夜", "避雨", "落雨")
_SCENE_PUDDLE_ONLY_TOKENS: tuple[str, ...] = ("积水", "水洼")
_SCENE_MORNING_TOKENS: tuple[str, ...] = ("清晨", "早炉", "晨间", "上午", "开铺前")
_SCENE_EARLY_DAWN_TOKENS: tuple[str, ...] = ("天刚蒙蒙亮",)
_SCENE_AFTERNOON_TOKENS: tuple[str, ...] = ("午后", "下午")
_SCENE_DAYTIME_TOKENS: tuple[str, ...] = ("白天", "晴天", "阳光", "天光")
_SCENE_EVENING_TOKENS: tuple[str, ...] = ("傍晚", "暮色", "老树影子拉长", "合上第一扇木门板")
_SCENE_NIGHT_TOKENS: tuple[str, ...] = ("晚班", "路灯亮成一排", "深夜", "夜里", "末班船过后", "打烊后")
_SCENE_LAUNDROMAT_TOKENS: tuple[str, ...] = ("滚筒", "烘干", "烘衣房", "皂粉", "暖气口", "白雾")
_SCENE_PIER_TOKENS: tuple[str, ...] = ("渡船", "下一班船", "木亭", "缆绳", "茶亭", "亭角", "水色", "水岸")
_SCENE_OVERLOOK_TOKENS: tuple[str, ...] = ("坡顶", "晾开一筛茶叶", "山风")


def _fragment_matches_live_context(
    text: str,
    *,
    hour: int,
    rainy: bool,
    wet_ground: bool,
    spot_id: str,
    is_out_now: bool,
) -> bool:
    if any(tok in text for tok in _SCENE_RAIN_ONLY_TOKENS) and not rainy:
        return False
    if "余粮袋" in text and not (rainy and hour >= 18):
        return False
    if any(tok in text for tok in _SCENE_PUDDLE_ONLY_TOKENS) and not wet_ground:
        return False
    if any(tok in text for tok in _SCENE_EARLY_DAWN_TOKENS) and not (5 <= hour <= 8):
        return False
    if any(tok in text for tok in _SCENE_MORNING_TOKENS) and not (5 <= hour <= 11):
        return False
    if any(tok in text for tok in _SCENE_AFTERNOON_TOKENS) and not (12 <= hour <= 17):
        return False
    if any(tok in text for tok in _SCENE_DAYTIME_TOKENS) and not (6 <= hour <= 17):
        return False
    if any(tok in text for tok in _SCENE_EVENING_TOKENS) and not (16 <= hour <= 20):
        return False
    if any(tok in text for tok in _SCENE_NIGHT_TOKENS) and not (hour >= 18 or hour <= 5):
        return False
    if "很早就亮着" in text and not (hour >= 16 or hour <= 6 or rainy):
        return False
    if "干爽" in text and rainy:
        return False
    if is_out_now and spot_id == "old_bookshop" and any(tok in text for tok in _SCENE_LAUNDROMAT_TOKENS):
        return False
    if is_out_now and spot_id == "hillside_overlook" and any(tok in text for tok in _SCENE_PIER_TOKENS):
        return False
    if is_out_now and spot_id == "river_pier" and any(tok in text for tok in _SCENE_OVERLOOK_TOKENS):
        return False
    return True


def _compose_coherent_regular_scene(
    bp: Mapping[str, Any],
    *,
    hour: int,
    weather: str,
    is_out_now: bool,
    spot_id: str,
    puddle_depth: float,
    ground_state: str,
    ring: list[str],
    seed_idx: int,
) -> str:
    rid = str(bp["regular_id"])
    rainy = _is_rainy(weather)
    wet_ground = rainy or float(puddle_depth) > 0.0 or str(ground_state or "dry").strip().lower() not in ("dry", "normal", "")

    if not is_out_now and rid in _REGULAR_CLOSED_SCENES:
        closed_pool = _REGULAR_CLOSED_SCENES[rid]
        raw_causes: Sequence[str] = closed_pool["causes"]
        raw_actions: Sequence[str] = closed_pool["actions"]
        raw_tails: Sequence[str] = closed_pool["tails"]
    else:
        extra = _REGULAR_EXTRA_COHERENT_POOLS.get(rid, {})
        raw_causes = tuple(bp["causes"]) + tuple(extra.get("causes", ()))
        raw_actions = tuple(bp["actions"]) + tuple(extra.get("actions", ()))
        raw_tails = tuple(bp["tails"]) + tuple(extra.get("tails", ()))

    def _filter_pool(items: Sequence[str], fallback_text: str) -> list[str]:
        kept = [
            item
            for item in items
            if _fragment_matches_live_context(
                item,
                hour=hour,
                rainy=rainy,
                wet_ground=wet_ground,
                spot_id=spot_id,
                is_out_now=is_out_now,
            )
        ]
        if kept:
            return kept
        # Relax time-only cues while strictly keeping weather/puddle safety
        safe = [
            item
            for item in items
            if not (not rainy and any(tok in item for tok in _SCENE_RAIN_ONLY_TOKENS))
            and not (not wet_ground and any(tok in item for tok in _SCENE_PUDDLE_ONLY_TOKENS))
            and not ("余粮袋" in item and not (rainy and hour >= 18))
        ]
        return safe or [fallback_text]

    causes = _filter_pool(raw_causes, "小镇巷口此刻安静平缓")
    actions = _filter_pool(raw_actions, f"{bp['name_cn']}按自己的步调打理着手边小事")
    tails = _filter_pool(raw_tails, "空气里透着安稳的日常节奏")
    return fabric.compose_deduped_three_part_scene(
        causes,
        actions,
        tails,
        ring,
        seed_idx=seed_idx,
    )


def _is_keeper_obsession_forget_blocked(
    regular_id: str,
    obs: Mapping[str, Any],
    barrier: Mapping[str, Any],
) -> bool:
    if barrier.get("fail_closed"):
        return True
    if _rlf.is_entity_forget_blocked(regular_id, barrier):
        return True
    if _rlf.is_entity_forget_blocked(obs, barrier):
        return True
    for scalar_key in (
        "keeper_regular_id",
        "reserved_item_id",
        "reserved_item_title_cn",
        "obsession_label_cn",
        "swap_want_cn",
    ):
        val = str(obs.get(scalar_key) or "").strip()
        if val and _rlf.is_entity_forget_blocked(val, barrier):
            return True
    return False


def _project_keeper_obsessions_zero_write(
    state: Mapping[str, Any],
    ctx: Mapping[str, Any],
    *,
    state_exists: bool = False,
    barrier: Optional[Mapping[str, Any]] = None,
) -> list[dict[str, Any]]:
    theme = str(ctx.get("theme") or "coastal")
    eff_barrier: Mapping[str, Any] = barrier if isinstance(barrier, Mapping) else {}
    if eff_barrier.get("fail_closed"):
        return []
    out: list[dict[str, Any]] = []
    regulars_map = state.get("regulars") if isinstance(state.get("regulars"), Mapping) else {}
    for bp in REGULAR_BLUEPRINTS:
        rid = str(bp["regular_id"])
        saved = regulars_map.get(rid) if isinstance(regulars_map.get(rid), Mapping) else {}
        if _rlf.is_entity_forget_blocked(rid, eff_barrier) or _rlf.is_entity_forget_blocked(saved, eff_barrier):
            continue
        obs = _sanitize_keeper_obsession_dict(
            rid,
            saved.get("keeper_obsession") if isinstance(saved.get("keeper_obsession"), Mapping) else None,
        )
        if obs is None or _is_keeper_obsession_forget_blocked(rid, obs, eff_barrier):
            continue
        filtered_refs = [
            str(r)
            for r in (obs.get("swap_item_refs") or [])
            if str(r).strip() and not _rlf.is_entity_forget_blocked(str(r), eff_barrier)
        ]
        fam_tier = _resolve_regular_familiarity_tier(saved)
        spot_id = str(obs.get("spot_id") or bp["home_spot"])
        out.append({
            "keeper_regular_id": rid,
            "regular_id": rid,
            "keeper_name_cn": str(bp["name_cn"]),
            "spot_id": spot_id,
            "spot_name_cn": _spot_name_cn(theme, spot_id),
            "obsession_label_cn": str(obs["obsession_label_cn"]),
            "reserved_item_id": str(obs["reserved_item_id"]),
            "reserved_item_title_cn": str(obs["reserved_item_title_cn"]),
            "reserved_status_cn": KEEPER_SELF_RESERVED_DISPLAY_CN,
            "swap_want_cn": str(obs["swap_want_cn"]),
            "swap_item_refs": filtered_refs,
            "familiarity_tier": fam_tier,
            "courtesy_unlocked": bool(state_exists and fam_tier == "close_regular"),
        })
    return out


def _compute_weather_shifted_opening(
    spot_id: str,
    date_str: str,
    weather: str,
    base_open_minutes: int,
) -> dict[str, Any]:
    """Ch.123 §四: Deterministic ±12m weather-shifted shop opening (never a mechanical :00:00 clock)."""
    h = _deterministic_seed(f"{spot_id}|{date_str}|{weather}|open_shift")
    w_low = str(weather or "clear").strip().lower()
    if _is_rainy(w_low) or w_low in ("snow", "fog", "coastal_mist", "mist", "sea_fog"):
        shift_min = 3 + (h % 10)  # +3 .. +12
    else:
        raw_shift = (h % 19) - 12  # -12 .. +6
        shift_min = -2 if raw_shift == 0 else raw_shift
    shift_min = max(-WEATHER_SHIFT_MAX_MINUTES, min(WEATHER_SHIFT_MAX_MINUTES, int(shift_min)))
    shifted_total = max(0, min(23 * 60 + 59, int(base_open_minutes) + shift_min))
    return {
        "spot_id": spot_id,
        "base_open_hhmm": f"{int(base_open_minutes) // 60:02d}:{int(base_open_minutes) % 60:02d}",
        "weather_shift_minutes": shift_min,
        "shifted_open_minutes": shifted_total,
        "shifted_open_hhmm": f"{shifted_total // 60:02d}:{shifted_total % 60:02d}",
        "mechanical_clock": False,
        "weather": w_low,
        "date": date_str,
    }


def _project_regular_movements_zero_write(
    state: Mapping[str, Any],
    ctx: Mapping[str, Any],
    *,
    barrier: Optional[Mapping[str, Any]] = None,
) -> dict[str, Any]:
    """Ch.123: Deterministic cross-spot regular errands, ±12m shop openings & porch rescue summary."""
    eff_barrier: Mapping[str, Any] = barrier if isinstance(barrier, Mapping) else {}
    if eff_barrier.get("fail_closed"):
        return {
            "active_errands": [],
            "by_regular": {},
            "shop_openings": {},
            "porch_cloth_rescue": {
                "last_rescued_date": None,
                "rescue_count": 0,
                "last_event": None,
                "guaranteed": False,
            },
        }

    hour = int(ctx["hour"])
    minute = int(ctx["minute"])
    total_min = hour * 60 + minute
    date_str = str(ctx["date_str"])
    weather = str(ctx["weather"])
    cur_date = _parse_iso_date_safe(date_str)

    shop_openings: dict[str, dict[str, Any]] = {}
    for sid, base_min in _SHOP_BASE_OPEN_MINUTES.items():
        if not _rlf.is_entity_forget_blocked(sid, eff_barrier):
            shop_openings[sid] = _compute_weather_shifted_opening(sid, date_str, weather, base_min)

    by_regular: dict[str, dict[str, Any]] = {}
    active_errands: list[dict[str, Any]] = []

    if not _rlf.is_entity_forget_blocked("uncle_zhou", eff_barrier) and not _rlf.is_entity_forget_blocked("old_bookshop", eff_barrier):
        traces = state.get("regular_errand_traces") if isinstance(state.get("regular_errand_traces"), Mapping) else {}
        uz_trace = traces.get("uncle_zhou") if isinstance(traces.get("uncle_zhou"), Mapping) else {}
        last_errand_date = _parse_iso_date_safe(uz_trace.get("last_lozenge_errand_date"))

        sign_text = "去坡道口换零钱买润喉糖，两点半前回来，还书先放门口木箱"
        t_start = 14 * 60 + 10
        t_arrive = 14 * 60 + 13
        t_leave_apoth = 14 * 60 + 22
        t_return = 14 * 60 + 25

        if t_start <= total_min < t_arrive:
            phase = "en_route_out"
            in_transit = True
            encounterable_on_slope = True
            encounterable_at_apothecary = False
            current_node = "slope_path"
            counter_empty = True
            wooden_sign_cn = sign_text
            lozenge_tin_on_counter = False
            lozenge_days_rem = 0
        elif t_arrive <= total_min < t_leave_apoth:
            phase = "at_apothecary"
            in_transit = True
            encounterable_on_slope = False
            encounterable_at_apothecary = True
            current_node = "slope_corner"
            counter_empty = True
            wooden_sign_cn = sign_text
            lozenge_tin_on_counter = False
            lozenge_days_rem = 0
        elif t_leave_apoth <= total_min < t_return:
            phase = "en_route_back"
            in_transit = True
            encounterable_on_slope = True
            encounterable_at_apothecary = False
            current_node = "slope_path"
            counter_empty = True
            wooden_sign_cn = sign_text
            lozenge_tin_on_counter = False
            lozenge_days_rem = 0
        else:
            in_transit = False
            encounterable_on_slope = False
            encounterable_at_apothecary = False
            current_node = "old_bookshop"
            counter_empty = False
            wooden_sign_cn = ""
            if total_min >= t_return:
                phase = "returned_to_shop"
                lozenge_tin_on_counter = True
                lozenge_days_rem = 2
            elif last_errand_date is not None and cur_date is not None and 1 <= (cur_date - last_errand_date).days <= 2:
                phase = "at_shop"
                lozenge_tin_on_counter = True
                lozenge_days_rem = max(0, 2 - (cur_date - last_errand_date).days)
            else:
                phase = "at_shop"
                lozenge_tin_on_counter = False
                lozenge_days_rem = 0

        zhou_mov = {
            "regular_id": "uncle_zhou",
            "name_cn": "旧书铺周叔",
            "origin_spot": "old_bookshop",
            "destination_spot": "slope_corner",
            "destination_spot_id": "bakery_corner",
            "window": "14:10-14:25",
            "phase": phase,
            "in_transit": in_transit,
            "encounterable_on_slope": encounterable_on_slope,
            "encounterable_at_apothecary": encounterable_at_apothecary,
            "current_node": current_node,
            "counter_empty": counter_empty,
            "wooden_sign_cn": wooden_sign_cn,
            "lozenge_tin_on_counter": lozenge_tin_on_counter,
            "lozenge_tin_days_remaining": lozenge_days_rem,
            "purpose_cn": "去坡道口药铺换零钱顺便买盒铁盒润喉糖",
        }
        by_regular["uncle_zhou"] = zhou_mov
        if in_transit:
            active_errands.append(copy.deepcopy(zhou_mov))

    pcr_raw = state.get("porch_cloth_rescue") if isinstance(state.get("porch_cloth_rescue"), Mapping) else {}
    last_ev = pcr_raw.get("last_event")
    if isinstance(last_ev, Mapping) and _rlf.is_entity_forget_blocked(last_ev, eff_barrier):
        last_ev = None

    return {
        "active_errands": active_errands,
        "by_regular": by_regular,
        "shop_openings": shop_openings,
        "porch_cloth_rescue": {
            "last_rescued_date": pcr_raw.get("last_rescued_date"),
            "rescue_count": int(pcr_raw.get("rescue_count") or 0),
            "last_event": copy.deepcopy(dict(last_ev)) if isinstance(last_ev, Mapping) else None,
            "guaranteed": False,
        },
    }


def _derive_regular_shop_worry_today(
    regular_id: str,
    world_director: Optional[Mapping[str, Any]],
    ctx: Mapping[str, Any],
) -> str:
    """Ch.128 §二: Plant-only daily worry synced from v05_world_director daily sheet (strictly vegetarian)."""
    if isinstance(world_director, Mapping) and world_director.get("barrier_fail_closed"):
        return ""
    wd_sheet = (
        world_director.get("daily_sheet")
        if isinstance(world_director, Mapping) and isinstance(world_director.get("daily_sheet"), Mapping)
        else {}
    )
    wd_veto = (
        world_director.get("weather_veto")
        if isinstance(world_director, Mapping) and isinstance(world_director.get("weather_veto"), Mapping)
        else {}
    )
    eff_weather = str(wd_sheet.get("weather") or ctx.get("weather") or "clear").strip().lower()
    veto_active = bool(wd_veto.get("active", False))

    if eff_weather in ("fog", "coastal_mist", "mist", "sea_fog"):
        table = {
            "auntie_lin": "morning_fog_no_ferry_greens",
            "uncle_zhou": "damp_fog_airing_books",
            "student_chen": "fog_damp_sketch_paper",
            "feeder_su": "fog_damp_alley_cat_mat",
            "keeper_he": "morning_fog_no_ferry_greens",
        }
    elif _is_rainy(eff_weather) or veto_active:
        table = {
            "auntie_lin": "rain_slow_bread_footfall",
            "uncle_zhou": "rain_damp_return_box",
            "student_chen": "rain_full_dryer_queue",
            "feeder_su": "rain_sheltered_cat_bowl",
            "keeper_he": "rain_ginger_tea_pot_low",
        }
    elif eff_weather == "snow":
        table = {
            "auntie_lin": "snow_slow_flour_cart",
            "uncle_zhou": "cold_draft_door_frame",
            "student_chen": "snow_warm_dryer_rush",
            "feeder_su": "snow_warm_cat_box",
            "keeper_he": "snow_pier_steps_icy",
        }
    else:
        table = {
            "auntie_lin": "early_bamboo_shoots_low",
            "uncle_zhou": "low_counter_change_coins",
            "student_chen": "need_soft_charcoal_stick",
            "feeder_su": "sunlit_cat_water_refill",
            "keeper_he": "tea_urn_ginger_slices_low",
        }

    worry = table.get(regular_id, "morning_fog_no_ferry_greens")
    if _contains_meat_or_seafood(worry):
        worry = "morning_fog_no_ferry_greens"
    return worry


def _build_regular_thin_notebook(
    regular_id: str,
    bp: Mapping[str, Any],
    saved: Mapping[str, Any],
    fam_tier: str,
    shop_worry_today: str,
    *,
    barrier: Optional[Mapping[str, Any]] = None,
) -> dict[str, Any]:
    """Ch.128 §二: Per-regular <128B thin notebook with monotonic non-numeric tier & zero score bars."""
    eff_barrier: Mapping[str, Any] = barrier if isinstance(barrier, Mapping) else {}
    raw_tastes = saved.get("known_taste_notes") if isinstance(saved.get("known_taste_notes"), list) else []
    known_tastes: list[str] = []
    for item in raw_tastes:
        if isinstance(item, str):
            clean_t = _strip_emojis_and_ctrl(item, 16)
            if (
                clean_t
                and not _contains_meat_or_seafood(clean_t)
                and not _rlf.is_entity_forget_blocked(clean_t, eff_barrier)
                and clean_t not in known_tastes
            ):
                known_tastes.append(clean_t)
        if len(known_tastes) >= MAX_REGULAR_TASTE_NOTES:
            break

    raw_thread = saved.get("open_thread")
    open_thread: Optional[str] = None
    if isinstance(raw_thread, str) and raw_thread.strip():
        clean_th = _strip_emojis_and_ctrl(raw_thread, 40)
        if (
            clean_th
            and not _contains_meat_or_seafood(clean_th)
            and not _rlf.is_entity_forget_blocked(clean_th, eff_barrier)
        ):
            open_thread = clean_th

    raw_favor_day = saved.get("last_favor_day")
    last_favor_day: Optional[str] = None
    if isinstance(raw_favor_day, str) and len(raw_favor_day.strip()) >= 10:
        last_favor_day = raw_favor_day.strip()[:10]

    eff_worry = shop_worry_today
    if eff_worry and (_contains_meat_or_seafood(eff_worry) or _rlf.is_entity_forget_blocked(eff_worry, eff_barrier)):
        eff_worry = ""

    # Compact 6-field core {id, tier, taste, thread, favor_day, worry} guaranteed <= 128 UTF-8 bytes
    compact_id = _REGULAR_COMPACT_CODES.get(regular_id, _truncate_utf8(regular_id, 4))
    compact_tier = _TIER_COMPACT_CODES.get(fam_tier, "n")
    compact_taste = [_truncate_utf8(t, 12) for t in known_tastes[:MAX_REGULAR_TASTE_NOTES]]
    compact_thread = (
        _THREAD_COMPACT_CODES.get(open_thread, _truncate_utf8(open_thread, 8))
        if open_thread
        else ""
    )
    compact_favor_day = last_favor_day.replace("-", "")[2:8] if last_favor_day else ""
    compact_worry = (
        _WORRY_COMPACT_CODES.get(eff_worry, _truncate_utf8(eff_worry, 8))
        if eff_worry
        else ""
    )
    compact_core = {
        "id": compact_id,
        "tier": compact_tier,
        "taste": compact_taste,
        "thread": compact_thread,
        "favor_day": compact_favor_day,
        "worry": compact_worry,
    }
    compact_bytes = len(
        json.dumps(compact_core, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    )

    return {
        "id": regular_id,
        "regular_id": regular_id,
        "name_cn": str(bp["name_cn"]),
        "tier": fam_tier,
        "familiarity_tier": fam_tier,
        "taste": list(known_tastes),
        "known_taste_notes": list(known_tastes),
        "thread": open_thread,
        "open_thread": open_thread,
        "favor_day": last_favor_day,
        "last_favor_day": last_favor_day,
        "worry": eff_worry,
        "shop_worry_today": eff_worry,
        "compact_notebook_core": compact_core,
        "compact_notebook_bytes": compact_bytes,
    }


def _project_regulars_zero_write(
    state: Mapping[str, Any],
    ctx: Mapping[str, Any],
    *,
    strata: Optional[Mapping[str, Any]] = None,
    barrier: Optional[Mapping[str, Any]] = None,
    world_director: Optional[Mapping[str, Any]] = None,
    regular_movements: Optional[Mapping[str, Any]] = None,
) -> list[dict[str, Any]]:
    eff_barrier: Mapping[str, Any] = barrier if isinstance(barrier, Mapping) else {}
    if eff_barrier.get("fail_closed"):
        return []
    hour = int(ctx["hour"])
    weather = str(ctx["weather"])
    theme = str(ctx["theme"])
    date_str = str(ctx["date_str"])
    season = str(ctx.get("season") or "autumn")
    ground_state = str(ctx.get("ground_state") or ("wet" if _is_rainy(weather) else "dry"))
    gs = strata if isinstance(strata, Mapping) else state.get("ground_strata", {})
    puddle_depth = float(gs.get("puddle_depth", 0.0)) if isinstance(gs, Mapping) else 0.0
    pulse = ctx.get("season_solar") if isinstance(ctx.get("season_solar"), Mapping) else {}
    tweaks = pulse.get("regular_seasonal_tweaks") if isinstance(pulse.get("regular_seasonal_tweaks"), Mapping) else {}
    mov_by_reg = (
        regular_movements.get("by_regular")
        if isinstance(regular_movements, Mapping) and isinstance(regular_movements.get("by_regular"), Mapping)
        else {}
    )
    shop_openings = (
        regular_movements.get("shop_openings")
        if isinstance(regular_movements, Mapping) and isinstance(regular_movements.get("shop_openings"), Mapping)
        else {}
    )

    # Work on a throwaway copy of the ring so read path is strictly zero-write.
    ring_copy = list(state.get("scene_ring_30d", []))
    out: list[dict[str, Any]] = []
    for base_bp in REGULAR_BLUEPRINTS:
        bp = _effective_regular_bp(base_bp, ctx)
        rid = bp["regular_id"]
        saved = state["regulars"][rid]
        if _rlf.is_entity_forget_blocked(rid, eff_barrier) or _rlf.is_entity_forget_blocked(saved, eff_barrier):
            continue
        cur_spot, is_out_now, schedule_note_cn = _regular_schedule_state(rid, hour, weather)
        reg_mov = mov_by_reg.get(rid) if isinstance(mov_by_reg.get(rid), Mapping) else None
        if isinstance(reg_mov, Mapping) and reg_mov.get("in_transit"):
            cur_spot = str(reg_mov.get("destination_spot_id") or cur_spot)
            schedule_note_cn = str(reg_mov.get("purpose_cn") or schedule_note_cn)

        seed_idx = _deterministic_seed(f"{date_str}|{hour}|{weather}|{rid}")
        scene_cn = _compose_coherent_regular_scene(
            bp,
            hour=hour,
            weather=weather,
            is_out_now=is_out_now,
            spot_id=cur_spot,
            puddle_depth=puddle_depth,
            ground_state=ground_state,
            ring=ring_copy,
            seed_idx=seed_idx,
        )
        fam_status, favor_balance_cn = _qualitative_familiarity(int(saved.get("favor_count", 0)))
        fam_tier = _resolve_regular_familiarity_tier(saved)
        seasonal_item_cn = str(
            tweaks.get(rid)
            or season_pulse.REGULAR_SEASONAL_TWEAKS.get(season, season_pulse.REGULAR_SEASONAL_TWEAKS["autumn"]).get(rid, "")
        )
        fam_notes = [
            str(n)
            for n in saved.get("familiarity_notes", [])
            if not _rlf.is_entity_forget_blocked(str(n), eff_barrier)
        ]
        obs_dict = _sanitize_keeper_obsession_dict(
            rid,
            saved.get("keeper_obsession") if isinstance(saved.get("keeper_obsession"), Mapping) else None,
        )
        if obs_dict is not None and _is_keeper_obsession_forget_blocked(rid, obs_dict, eff_barrier):
            obs_dict = None
        elif obs_dict is not None:
            obs_dict["swap_item_refs"] = [
                str(r)
                for r in (obs_dict.get("swap_item_refs") or [])
                if str(r).strip() and not _rlf.is_entity_forget_blocked(str(r), eff_barrier)
            ]
        unlocked_courtesy = saved.get("unlocked_courtesy_cn")
        if isinstance(unlocked_courtesy, str) and _rlf.is_entity_forget_blocked(unlocked_courtesy, eff_barrier):
            unlocked_courtesy = None

        shop_worry = _derive_regular_shop_worry_today(rid, world_director, ctx)
        thin_nb = _build_regular_thin_notebook(
            rid,
            bp,
            saved,
            fam_tier,
            shop_worry,
            barrier=eff_barrier,
        )
        home_spot = str(bp["home_spot"])
        open_spec = shop_openings.get(home_spot) if isinstance(shop_openings.get(home_spot), Mapping) else None
        reg_entry: dict[str, Any] = {
            "regular_id": rid,
            "name_cn": bp["name_cn"],
            "role_cn": bp["role_cn"],
            "current_spot": cur_spot,
            "current_spot_name_cn": _spot_name_cn(theme, cur_spot, _ctx_topology_by_spot(ctx)),
            "is_out_now": is_out_now,
            "schedule_note_cn": schedule_note_cn,
            "season": season,
            "seasonal_item_cn": seasonal_item_cn,
            "living_scene_cn": scene_cn,
            "last_persisted_scene_cn": str(saved.get("last_scene_cn") or ""),
            "familiarity_tier": fam_tier,
            "familiarity_status": fam_status,
            "favor_balance": favor_balance_cn,
            "familiarity_notes": fam_notes,
            "unlocked_courtesy_cn": unlocked_courtesy,
            "keeper_obsession": obs_dict,
            "last_encounter_at": saved.get("last_encounter_at"),
            "known_taste_notes": list(thin_nb["known_taste_notes"]),
            "open_thread": thin_nb["open_thread"],
            "last_favor_day": thin_nb["last_favor_day"],
            "shop_worry_today": thin_nb["shop_worry_today"],
            "thin_notebook": thin_nb,
        }
        if bp.get("world_overlay"):
            reg_entry["world_overlay"] = True
            reg_entry["world_npc_id"] = bp.get("world_npc_id")
            reg_entry["venue_id"] = bp.get("venue_id")
            reg_entry["venue_name_cn"] = str(bp.get("venue_name_cn") or "")
            reg_entry["blueprint_name_cn"] = str(bp.get("blueprint_name_cn") or "")
        if isinstance(open_spec, Mapping):
            reg_entry["weather_shift_minutes"] = int(open_spec["weather_shift_minutes"])
            reg_entry["shifted_open_hhmm"] = str(open_spec["shifted_open_hhmm"])
        if isinstance(reg_mov, Mapping):
            reg_entry["movement"] = copy.deepcopy(dict(reg_mov))
            reg_entry["counter_empty"] = bool(reg_mov["counter_empty"])
            reg_entry["wooden_sign_cn"] = str(reg_mov["wooden_sign_cn"])
            reg_entry["lozenge_tin_on_counter"] = bool(reg_mov["lozenge_tin_on_counter"])
        out.append(reg_entry)
    return out


def resolve_overlook_sightlines(
    observer_elev_or_root: Any,
    weather: str = "clear",
    targets: Optional[Sequence[Mapping[str, Any]]] = None,
    *,
    now_iso: Optional[str] = None,
) -> Any:
    """Resolve Ch.117 overlook sightlines from raw targets (supporting z_elev) or a day_root."""
    if isinstance(observer_elev_or_root, (Path, str)) and targets is None:
        snap = read_living_town_snapshot(observer_elev_or_root, now_iso=now_iso)
        return snap["overlook_sightlines"]
    obs_z = int(observer_elev_or_root)
    norm_targets: list[dict[str, Any]] = []
    for row in targets or ():
        if not isinstance(row, Mapping):
            continue
        item = dict(row)
        t_elev = int(
            item.get(
                "elevation",
                item.get("elevation_m", item.get("z_elev", 0)),
            )
        )
        item["elevation"] = t_elev
        item["elevation_m"] = t_elev
        item["z_elev"] = t_elev
        norm_targets.append(item)
    return fabric.resolve_overlook_sightlines(obs_z, weather, norm_targets)


def _build_elevation_map_and_sightlines(
    state: Mapping[str, Any],
    ctx: Mapping[str, Any],
    strata: Mapping[str, Any],
    lunar: Mapping[str, Any],
) -> tuple[dict[str, Any], dict[str, Any]]:
    theme = str(ctx["theme"])
    weather = str(ctx["weather"])
    hour = int(ctx["hour"])
    rainy = _is_rainy(weather)

    macro_map = {
        "river_pier": "渡口木亭亮起暖灯，水面停着小渡船" if hour >= 18 else "渡口水面风纹平展，几只水鸟贴岸掠过",
        "bakery_corner": "拐角面包铺雨檐下飘出暖黄灯光" if rainy else "拐角面包铺烟囱升起一缕淡白麦香",
        "blank_grove": f"{strata['grove_stage']}下偶尔有熟脸街坊慢步停驻",
        "old_bookshop": "旧书铺门口摊开两箱晒太阳的旧画册" if not rainy else "旧书铺玻璃窗内透出安静阅读灯",
        "coin_laundromat": "烘衣房玻璃门泛着温热雾气，滚筒缓缓转动",
        "home": "自家小屋窗檐在坡道中段安安静静立着",
        "hillside_overlook": "坡顶石阶风声清透，可以俯看整片小镇屋脊",
    }

    topo_by_spot = ctx.get("topology_by_spot") if isinstance(ctx.get("topology_by_spot"), Mapping) else {}
    topo_places_all = ctx.get("topology_places") if isinstance(ctx.get("topology_places"), list) else []

    spots_list: list[dict[str, Any]] = []
    for sid in CORE_SPOT_IDS:
        spec = SPOT_ELEVATION_SPECS[sid]
        walk_home = _compute_walk_between(state, "home", sid)
        mapped_places = [
            {
                "location_id": str(row.get("location_id") or ""),
                "name_cn": str(row.get("name_cn") or ""),
                "kind": str(row.get("kind") or "place"),
            }
            for row in (topo_by_spot.get(sid) or ())
            if isinstance(row, Mapping) and row.get("location_id")
        ]
        spot_elev = int(spec["elevation_m"])
        spots_list.append({
            "spot_id": sid,
            "name_cn": _spot_name_cn(theme, sid),
            "elevation_m": spot_elev,
            "z_elev": spot_elev,
            "slope_style": str(spec["slope_style"]),
            "grade_pct": int(spec["grade_pct"]),
            "kind": str(spec["kind"]),
            "adjacent_spots": _adjacent_spots_for(sid),
            "walk_from_home_seconds": int(walk_home["walk_seconds"]),
            "walk_from_home_body_tag": str(walk_home["body_tag"]),
            "macro_activity_cn": macro_map[sid],
            "world_places": mapped_places,
        })

    overlook_elev = int(SPOT_ELEVATION_SPECS["hillside_overlook"]["elevation_m"])
    sightline_targets = [
        {
            "spot_id": "river_pier",
            "elevation": SPOT_ELEVATION_SPECS["river_pier"]["elevation_m"],
            "elevation_m": SPOT_ELEVATION_SPECS["river_pier"]["elevation_m"],
            "z_elev": SPOT_ELEVATION_SPECS["river_pier"]["elevation_m"],
            "macro_activity_cn": macro_map["river_pier"],
        },
        {
            "spot_id": "bakery_corner",
            "elevation": SPOT_ELEVATION_SPECS["bakery_corner"]["elevation_m"],
            "elevation_m": SPOT_ELEVATION_SPECS["bakery_corner"]["elevation_m"],
            "z_elev": SPOT_ELEVATION_SPECS["bakery_corner"]["elevation_m"],
            "macro_activity_cn": macro_map["bakery_corner"],
        },
        {
            "spot_id": "blank_grove",
            "elevation": SPOT_ELEVATION_SPECS["blank_grove"]["elevation_m"],
            "elevation_m": SPOT_ELEVATION_SPECS["blank_grove"]["elevation_m"],
            "z_elev": SPOT_ELEVATION_SPECS["blank_grove"]["elevation_m"],
            "macro_activity_cn": macro_map["blank_grove"],
        },
    ]
    visible_landmarks = resolve_overlook_sightlines(
        overlook_elev,
        weather,
        sightline_targets,
    )
    if visible_landmarks:
        sight_note = f"站在{_spot_name_cn(theme, 'hillside_overlook')}往下望，能清楚看见 {len(visible_landmarks)} 处小镇动静。"
    else:
        sight_note = "水汽和雨雾遮住了低坡屋脊，远处只剩几团柔化的轮廓。"

    elevation_map = {
        "theme": theme,
        "min_elevation_m": 0,
        "min_z_elev": 0,
        "max_elevation_m": 42,
        "max_z_elev": 42,
        "spots": spots_list,
        "world_topology_places": [copy.deepcopy(dict(row)) for row in topo_places_all if isinstance(row, Mapping)],
        "discovered_shortcuts": copy.deepcopy(state.get("discovered_shortcuts", [])),
        "edge_walk_counts": copy.deepcopy(state.get("edge_walk_counts", {})),
    }
    overlook_sightlines = {
        "observer_spot_id": "hillside_overlook",
        "observer_spot_name_cn": _spot_name_cn(theme, "hillside_overlook"),
        "observer_elevation_m": overlook_elev,
        "elevation_m": overlook_elev,
        "z_elev": overlook_elev,
        "weather": weather,
        "visibility_clear": len(visible_landmarks) > 0,
        "visible_landmarks": visible_landmarks,
        "lunar_phase": lunar,
        "note_cn": sight_note,
    }
    return elevation_map, overlook_sightlines


def _build_ferry_timetable(ctx: Mapping[str, Any]) -> dict[str, Any]:
    """Ch.122 §一: Punctual :00/:30 ferry timetable with :28/:58 whistle, missed boat & 18:25 return."""
    hour = int(ctx["hour"])
    minute = int(ctx["minute"])
    total_min = hour * 60 + minute
    in_day_service = 360 <= total_min <= 1110  # 06:00 .. 18:30
    prep_whistle_active = bool(358 <= total_min < 1110 and minute in (28, 58))
    audible_spots = ["river_pier", "bakery_corner", "coin_laundromat"]
    last_ferry_three_whistles = bool(hour == 18 and 25 <= minute <= 29)
    auto_board_last_ferry_return = bool(total_min >= 18 * 60 + 25)
    boarding_now = bool(in_day_service and minute in (0, 30))
    missed_boat = bool(360 < total_min < 1110 and (minute % 30 != 0))
    minutes_since_departure = (minute % 30) if in_day_service else None
    next_in = ((30 - (minute % 30)) % 30) if in_day_service else None

    if missed_boat:
        choices = ["wait_on_pier_bench", "take_bay_gravel_road"]
        just_departed = bool((minute % 30) <= 5)
        status_note_cn = (
            "小渡轮刚离岸十来米犁开白浪，木缆桩上落了两三只水鸟；可坐栈桥旧长椅等下一班，或改走绕海湾碎石路。"
            if just_departed
            else f"上一班渡轮已开出，距下一班还有 {next_in} 分钟，可在栈桥吹海风歇脚或改走海湾碎石路。"
        )
    elif auto_board_last_ferry_return:
        choices = ["auto_return_to_town_pier"]
        just_departed = False
        status_note_cn = "傍晚 18:25 码头连响三声催客长笛，岛上行人已稳妥搭上末班船归镇，绝不困在岛上过夜。"
    elif boarding_now:
        choices = ["board_ferry_now", "wait_on_pier_bench"]
        just_departed = False
        status_note_cn = "绿白小渡轮正准点靠在木栈桥边，踏板平稳敞开。"
    else:
        choices = ["wait_for_morning_ferry"]
        just_departed = False
        status_note_cn = "清晨首班渡轮将于 06:00 准点发船。"

    return {
        "schedule_minutes": [0, 30],
        "service_window": "06:00-18:30",
        "boarding_now": boarding_now,
        "prep_whistle_active": prep_whistle_active,
        "prep_whistle_minutes": [28, 58],
        "audible_at": list(audible_spots),
        "prep_whistle": {
            "active": prep_whistle_active,
            "minutes": [28, 58],
            "audible_at": list(audible_spots),
        },
        "missed_boat": missed_boat,
        "just_departed": just_departed,
        "minutes_since_departure": minutes_since_departure,
        "next_departure_minutes": next_in,
        "choices": choices,
        "last_ferry_whistle_time": "18:25",
        "last_ferry_three_whistles": last_ferry_three_whistles,
        "whistle_count": 3 if last_ferry_three_whistles else (1 if prep_whistle_active else 0),
        "auto_board_last_ferry_return": auto_board_last_ferry_return,
        "stranded_overnight_possible": False,
        "error_popup": False,
        "status_note_cn": status_note_cn,
    }


def _evaluate_single_sodium_lamp(
    now_sec: int,
    sunrise_min: int,
    ignite_sec: int,
) -> tuple[str, bool, float]:
    dawn_off_sec = max(0, (sunrise_min - 10) * 60)
    if now_sec < dawn_off_sec:
        return "warm_amber", True, 1.0
    if now_sec < ignite_sec:
        return "off", False, 0.0
    elapsed = now_sec - ignite_sec
    if elapsed < 90:
        return "dim_orange_warmup_90s", True, round(elapsed / 90.0, 3)
    return "warm_amber", True, 1.0


def _project_ferry_and_lamps_zero_write(
    state: Mapping[str, Any],
    ctx: Mapping[str, Any],
) -> dict[str, Any]:
    """Ch.122 §一 & §二: Ferry timetable + dusk sodium streetlamp elevation cascade with 90s warm-up."""
    season = str(ctx.get("season") or "autumn")
    profile = season_pulse.SEASON_MICROCLIMATE_PROFILES.get(
        season,
        season_pulse.SEASON_MICROCLIMATE_PROFILES["autumn"],
    )
    sunrise_min = int(profile["sunrise_min"])
    sunset_min = int(profile["sunset_min"])
    now_sec = int(ctx["hour"]) * 3600 + int(ctx["minute"]) * 60 + int(ctx.get("second", 0))

    ferry_timetable = _build_ferry_timetable(ctx)
    repaired = bool(state.get("alley_tail_lamp_repaired", False))
    seed_int = _deterministic_seed(f"alley_tail|{ctx.get('seed_key', 'coastal')}|{ctx.get('theme', 'coastal')}")
    flicker_spots = ("coin_laundromat", "bakery_corner", "old_bookshop")
    flicker_spot_id = flicker_spots[seed_int % len(flicker_spots)]
    flicker_lamp_id = f"lamp_alley_tail_{(seed_int % 3) + 1}"

    by_spot: dict[str, dict[str, Any]] = {}
    for sid in CORE_SPOT_IDS:
        elev_m = int(SPOT_ELEVATION_SPECS[sid]["elevation_m"])
        ignite_min = round((sunset_min - 5.0) + (elev_m / 42.0) * 10.0, 2)
        base_ignite_sec = int(round(ignite_min * 60))
        sub_states: list[str] = []
        lit_count = 0
        warmup_vals: list[float] = []
        for idx_sub in range(4):
            st, is_lit, w_prog = _evaluate_single_sodium_lamp(
                now_sec,
                sunrise_min,
                base_ignite_sec + idx_sub * 15,
            )
            sub_states.append(st)
            if is_lit:
                lit_count += 1
            warmup_vals.append(w_prog)
        primary_state = sub_states[0]
        if "dim_orange_warmup_90s" in sub_states:
            primary_state = "dim_orange_warmup_90s"
        elif lit_count == 4:
            primary_state = "warm_amber"
        elif lit_count == 0:
            primary_state = "off"

        by_spot[sid] = {
            "spot_id": sid,
            "elevation_m": elev_m,
            "z_elev": elev_m,
            "ignition_minute": ignite_min,
            "lit_ratio": round(lit_count / 4.0, 2),
            "state": primary_state,
            "warmup_progress": round(sum(warmup_vals) / 4.0, 3),
            "has_flickering_tail_lamp": (sid == flicker_spot_id and not repaired),
        }

    mid_spots = ("home", "coin_laundromat", "bakery_corner", "old_bookshop", "blank_grove")
    mid_lit_ratio = round(sum(by_spot[s]["lit_ratio"] for s in mid_spots) / len(mid_spots), 2)
    if any(by_spot[s]["state"] == "dim_orange_warmup_90s" for s in mid_spots):
        mid_state = "dim_orange_warmup_90s"
    elif mid_lit_ratio >= 1.0:
        mid_state = "warm_amber"
    elif mid_lit_ratio <= 0.0:
        mid_state = "off"
    else:
        mid_state = "dim_orange_warmup_90s"

    low_entry = dict(by_spot["river_pier"])
    low_entry["zone_id"] = "low_alley"
    low_entry["lead_minutes_before_hilltop"] = round(
        by_spot["hillside_overlook"]["ignition_minute"] - by_spot["river_pier"]["ignition_minute"],
        2,
    )
    hill_entry = dict(by_spot["hillside_overlook"])
    hill_entry["zone_id"] = "hilltop_overlook"
    mid_entry = {
        "zone_id": "mid_slope",
        "elevation_m": 18,
        "z_elev": 18,
        "ignition_minute": by_spot["old_bookshop"]["ignition_minute"],
        "lit_ratio": mid_lit_ratio,
        "state": mid_state,
        "warmup_progress": round(sum(by_spot[s]["warmup_progress"] for s in mid_spots) / len(mid_spots), 3),
    }

    zones = {
        "low_alley": low_entry,
        "river_pier": copy.deepcopy(low_entry),
        "mid_slope": mid_entry,
        "hilltop_overlook": hill_entry,
        "hillside_overlook": copy.deepcopy(hill_entry),
    }
    total_lit_ratio = round(sum(by_spot[s]["lit_ratio"] for s in CORE_SPOT_IDS) / len(CORE_SPOT_IDS), 3)
    weather = str(ctx.get("weather") or "clear")
    breezy_now = weather in ("sea_breeze", "breezy_cool", "sea_gale", "rain", "heavy_rain")

    return {
        "season": season,
        "sunrise_min": sunrise_min,
        "sunset_min": sunset_min,
        "warmup_seconds": 90,
        "low_alley_lead_minutes": low_entry["lead_minutes_before_hilltop"],
        "total_lit_ratio": total_lit_ratio,
        "zones": zones,
        "by_spot": by_spot,
        "flickering_lamp_count": 0 if repaired else 1,
        "flickering_alley_tail_lamp": {
            "lamp_id": flicker_lamp_id,
            "spot_id": flicker_spot_id,
            "zone_id": "low_alley",
            "flickering_enabled": not repaired,
            "flickering_now": (not repaired) and by_spot[flicker_spot_id]["lit_ratio"] > 0.0 and breezy_now,
            "repaired_by_electrician": repaired,
        },
        "ferry_timetable": ferry_timetable,
    }


def _project_town_bylaws_zero_write(
    state: Mapping[str, Any],
    ctx: Mapping[str, Any],
) -> dict[str, Any]:
    """Ch.118: Project live local town bylaws (supply lifeline, biorhythm, arcade, honesty corner)."""
    bylaws = copy.deepcopy(dict(ctx["local_bylaws"]))
    weather = str(ctx.get("weather") or "clear").strip().lower()
    season = str(ctx.get("season") or "autumn")
    hour = int(ctx.get("hour", 10))
    minute = int(ctx.get("minute", 0))

    supply = str(bylaws.get("supply_lifeline") or "island_ferry_0900")
    thick_fog = weather in ("fog", "coastal_mist", "sea_gale")
    fog_streak = max(0, int(ctx.get("fog_streak_days", 0)))
    prev_fog_date = _parse_iso_date_safe(state.get("fog_suspended_prev_date"))
    cur_date = _parse_iso_date_safe(ctx.get("date_str"))
    if thick_fog and prev_fog_date is not None and cur_date is not None and (cur_date - prev_fog_date).days == 1:
        fog_streak = max(fog_streak, 2)

    if supply == "island_ferry_0900":
        fog_suspended_today = bool(thick_fog and fog_streak <= 1)
        free_ginger_tea_urn = fog_suspended_today
        new_stock_suspended = fog_suspended_today
        fullest_shelf_now = (9 <= hour <= 11) and not fog_suspended_today
        coupling_chime_now = False
    else:
        fog_suspended_today = False
        free_ginger_tea_urn = False
        new_stock_suspended = False
        fullest_shelf_now = 0 <= hour < 2
        coupling_chime_now = hour == 23 and 28 <= minute <= 32

    bio = str(bylaws.get("town_biorhythm") or "siesta_bamboo_curtain_13_15")
    if bio == "siesta_bamboo_curtain_13_15":
        siesta_active = 13 <= hour < 15
        walk_pace_multiplier = 0.75 if siesta_active else 1.0
        summer_night_extended = season == "summer" and ((19 <= hour <= 21) or (hour == 22 and minute <= 30))
        early_mist_market_open = False
    else:
        siesta_active = False
        walk_pace_multiplier = 1.0
        summer_night_extended = False
        early_mist_market_open = (hour == 5 and minute >= 30) or (6 <= hour <= 11)

    arcade_enabled = bool(bylaws.get("rain_covered_arcade", False))
    trust = bylaws.get("street_trust_corners") if isinstance(bylaws.get("street_trust_corners"), dict) else {}
    by_season = trust.get("items_by_season") if isinstance(trust.get("items_by_season"), Mapping) else {}
    current_trust_item = copy.deepcopy(
        dict(by_season.get(season) or {"item_id": "figs", "name_cn": "带白霜无花果", "price_jpy": 200})
    )

    bylaws["live_status"] = {
        "fog_streak_days": fog_streak,
        "fog_max_consecutive_suspension_days": 1 if supply == "island_ferry_0900" else 0,
        "ferry_stock_suspended_today": new_stock_suspended,
        "free_ginger_tea_urn": free_ginger_tea_urn,
        "bakery_convenience_fullest_now": fullest_shelf_now,
        "freight_coupling_chime_now": coupling_chime_now,
        "bamboo_curtains_down_now": siesta_active,
        "walk_pace_multiplier": walk_pace_multiplier,
        "summer_night_open_until_2230": summer_night_extended,
        "early_mist_market_open_now": early_mist_market_open,
        "all_night_open_spots": ["coin_laundromat", "convenience_store"],
        "all_night_open_count": 2,
        "covered_arcade_promenade_active": bool(arcade_enabled and _is_rainy(weather)),
        "current_trust_basket_item": current_trust_item,
    }
    return bylaws


def _project_station_stamp_zero_write(
    state: Mapping[str, Any],
    now_dt: datetime,
    *,
    barrier: Optional[Mapping[str, Any]] = None,
) -> dict[str, Any]:
    """Ch.120 §三: Zero-write station chipped rubber stamp projection with 90s ink drying physics."""
    eff_barrier: Mapping[str, Any] = barrier if isinstance(barrier, Mapping) else {}
    if eff_barrier.get("fail_closed"):
        return {
            "chipped_corner": "bottom_left",
            "dry_seconds_required": STATION_STAMP_DRY_SECONDS,
            "count": 0,
            "latest": None,
            "stamps": [],
        }

    ts = state.get("third_spaces") if isinstance(state.get("third_spaces"), Mapping) else {}
    raw_stamps = ts.get("station_stamps") if isinstance(ts.get("station_stamps"), list) else []
    projected: list[dict[str, Any]] = []
    for row in raw_stamps:
        if not isinstance(row, Mapping):
            continue
        if _rlf.is_entity_forget_blocked(row, eff_barrier):
            continue
        item = copy.deepcopy(dict(row))
        stamped_raw = item.get("stamped_at")
        elapsed_sec = 0.0
        if isinstance(stamped_raw, str) and stamped_raw.strip():
            try:
                stamped_dt = _parse_now(stamped_raw)
                elapsed_sec = max(0.0, (now_dt - stamped_dt).total_seconds())
            except Exception:
                elapsed_sec = 0.0
        dried_initially = bool(item.get("dried_at_stamp", False))
        ink_dry = dried_initially or (elapsed_sec >= float(STATION_STAMP_DRY_SECONDS))
        item["moisture"] = "dry" if ink_dry else "damp"
        item["ink_dry"] = ink_dry
        item["seconds_until_dry"] = 0 if ink_dry else max(0, int(round(STATION_STAMP_DRY_SECONDS - elapsed_sec)))
        projected.append(item)

    return {
        "chipped_corner": "bottom_left",
        "dry_seconds_required": STATION_STAMP_DRY_SECONDS,
        "count": len(projected),
        "latest": copy.deepcopy(projected[-1]) if projected else None,
        "stamps": projected,
    }


def _project_photobooth_strips_zero_write(
    state: Mapping[str, Any],
    now_dt: datetime,
    *,
    barrier: Optional[Mapping[str, Any]] = None,
) -> list[dict[str, Any]]:
    """Ch.120 §四: Zero-write railway-bridge red-curtain 4-frame photobooth projection."""
    eff_barrier: Mapping[str, Any] = barrier if isinstance(barrier, Mapping) else {}
    if eff_barrier.get("fail_closed"):
        return []
    ts = state.get("third_spaces") if isinstance(state.get("third_spaces"), Mapping) else {}
    raw_strips = ts.get("photobooth_strips") if isinstance(ts.get("photobooth_strips"), list) else []
    projected: list[dict[str, Any]] = []
    for row in raw_strips:
        if not isinstance(row, Mapping):
            continue
        if _rlf.is_entity_forget_blocked(row, eff_barrier):
            continue
        item = copy.deepcopy(dict(row))
        snapped_raw = item.get("snapped_at")
        elapsed_min = 0.0
        if isinstance(snapped_raw, str) and snapped_raw.strip():
            try:
                snapped_dt = _parse_now(snapped_raw)
                elapsed_min = max(0.0, (now_dt - snapped_dt).total_seconds() / 60.0)
            except Exception:
                elapsed_min = 0.0
        item["developed"] = elapsed_min >= float(PHOTOBOOTH_DEVELOP_MINUTES)
        item["develop_progress"] = round(min(1.0, elapsed_min / float(PHOTOBOOTH_DEVELOP_MINUTES)), 2)
        projected.append(item)
    return projected


def _project_third_spaces(
    state: Mapping[str, Any],
    ctx: Mapping[str, Any],
    sightlines: Mapping[str, Any],
    strata: Mapping[str, Any],
    lunar: Mapping[str, Any],
    *,
    ferry_timetable: Optional[Mapping[str, Any]] = None,
    station_stamp: Optional[Mapping[str, Any]] = None,
    photobooth_strips: Optional[Sequence[Mapping[str, Any]]] = None,
) -> dict[str, Any]:
    theme = str(ctx["theme"])
    weather = str(ctx["weather"])
    hour = int(ctx["hour"])
    minute = int(ctx["minute"])
    rainy = _is_rainy(weather)

    next_ferry_in_min = (30 - (minute % 30)) % 30
    if next_ferry_in_min == 0:
        next_ferry_in_min = 30
    ferry_active = 6 <= hour <= 22
    eff_timetable = (
        copy.deepcopy(dict(ferry_timetable))
        if isinstance(ferry_timetable, Mapping)
        else _build_ferry_timetable(ctx)
    )
    pier_bench_note = (
        "暮色后渡口长椅有晚风，适合安静坐一会儿看水面晃光。"
        if hour >= 18
        else "靠岸长椅空着大半，风带着水汽吹过，不用消费也能歇脚。"
    )
    if rainy:
        pier_bench_note = "细雨敲打亭檐，木长椅往里挪了半尺，听水声格外安稳。"

    ts = state["third_spaces"]
    eff_stamp = (
        copy.deepcopy(dict(station_stamp))
        if isinstance(station_stamp, Mapping)
        else {
            "chipped_corner": "bottom_left",
            "dry_seconds_required": STATION_STAMP_DRY_SECONDS,
            "count": 0,
            "latest": None,
            "stamps": [],
        }
    )
    eff_strips = [copy.deepcopy(dict(s)) for s in (photobooth_strips or ())]
    return {
        "coin_laundromat": {
            "spot_id": "coin_laundromat",
            "name_cn": _spot_name_cn(theme, "coin_laundromat"),
            "elevation_m": SPOT_ELEVATION_SPECS["coin_laundromat"]["elevation_m"],
            "z_elev": SPOT_ELEVATION_SPECS["coin_laundromat"]["elevation_m"],
            "spin_count": int(ts.get("laundromat_spin_count", 0)),
            "ambiance_cn": "滚筒低声转着，玻璃门凝着柔雾，角落长凳一直暖烘烘的。",
            "last_pocket_find": copy.deepcopy(ts.get("last_pocket_find")),
        },
        "hillside_overlook": {
            "spot_id": "hillside_overlook",
            "name_cn": _spot_name_cn(theme, "hillside_overlook"),
            "elevation_m": SPOT_ELEVATION_SPECS["hillside_overlook"]["elevation_m"],
            "z_elev": SPOT_ELEVATION_SPECS["hillside_overlook"]["elevation_m"],
            "telescope_clear": bool(sightlines["visibility_clear"]),
            "visible_landmarks": list(sightlines["visible_landmarks"]),
            "lunar_phase": copy.deepcopy(lunar),
            "ambiance_cn": (
                "免费投币望远镜拆掉了锁扣，晴朗时能把渡口和面包铺屋檐尽收眼底。"
                if sightlines["visibility_clear"]
                else "镜片蒙着薄雾，只能辨出山下零星几盏暖灯，吹吹风也很舒服。"
            ),
        },
        "river_pier": {
            "spot_id": "river_pier",
            "name_cn": _spot_name_cn(theme, "river_pier"),
            "elevation_m": SPOT_ELEVATION_SPECS["river_pier"]["elevation_m"],
            "z_elev": SPOT_ELEVATION_SPECS["river_pier"]["elevation_m"],
            "ferry_running": ferry_active,
            "next_ferry_minutes": next_ferry_in_min if ferry_active else None,
            "ferry_timetable": eff_timetable,
            "sparkler_bench_open": (18 <= hour <= 22 and not rainy),
            "ambiance_cn": pier_bench_note,
        },
        "blank_grove": {
            "spot_id": "blank_grove",
            "name_cn": _spot_name_cn(theme, "blank_grove"),
            "elevation_m": SPOT_ELEVATION_SPECS["blank_grove"]["elevation_m"],
            "z_elev": SPOT_ELEVATION_SPECS["blank_grove"]["elevation_m"],
            "grove_stage": str(strata["grove_stage"]),
            "grove_outcome_id": str(strata.get("grove_outcome_id") or "unsettled"),
            "seasonal_tone_cn": str(strata.get("seasonal_tone_cn") or ""),
            "ambiance_cn": f"这片空地如今慢慢长成了「{strata['grove_stage']}」，谁来都能安安静静歇脚。",
        },
        "station_stamp": eff_stamp,
        "photobooth_strips": eff_strips,
        "recent_third_space_visits": copy.deepcopy(ts.get("recent_third_space_visits", [])),
    }


def _project_chalkboard_and_favors(
    state: Mapping[str, Any],
    ctx: Mapping[str, Any],
    *,
    barrier: Optional[Mapping[str, Any]] = None,
    keeper_obsessions: Optional[Sequence[Mapping[str, Any]]] = None,
) -> dict[str, Any]:
    eff_barrier: Mapping[str, Any] = barrier if isinstance(barrier, Mapping) else {}
    ef = state["economy_and_favors"]
    weather = str(ctx["weather"])
    hour = int(ctx["hour"])
    date_str = str(ctx["date_str"])

    morning_weather = "rain" if _is_rainy(weather) else weather
    rainy_streak = max(int(ef.get("rainy_streak_days", 0)), int(ctx["rainy_streak_days"]))
    yesterday_gale = bool(ef.get("yesterday_gale", False) or ctx["yesterday_gale"])
    bottles_returned = int(ef.get("bottles_returned_this_week", 0))
    carrying_empty = bool(ef.get("carrying_empty_bottle", False))

    upstream = fabric.apply_upstream_blackboard_and_milk_bottles(
        morning_weather=morning_weather,
        yesterday_gale=yesterday_gale,
        rainy_streak_days=rainy_streak,
        bottles_returned_this_week=bottles_returned,
        carrying_empty_bottle=carrying_empty,
    )

    diner_special = str(upstream.get("diner_special") or "")
    if not diner_special or _contains_meat_or_seafood(diner_special):
        diner_special = "热海带豆腐汤" if morning_weather in ("rain", "sea_gale") else "晨采鲜笋烤饭团"

    crossed_out = str(upstream.get("chalkboard_crossed_out") or "")
    if crossed_out and _contains_meat_or_seafood(crossed_out):
        crossed_out = "晨采鲜笋烤饭团"
    raw_custom_crossed = ef.get("chalkboard_crossed_out")
    if isinstance(raw_custom_crossed, str) and raw_custom_crossed.strip():
        cleaned_crossed = _strip_emojis_and_ctrl(raw_custom_crossed, 48)
        if cleaned_crossed and not _contains_meat_or_seafood(cleaned_crossed):
            crossed_out = cleaned_crossed
    if crossed_out and (
        eff_barrier.get("fail_closed")
        or _rlf.is_entity_forget_blocked(crossed_out, eff_barrier)
        or _rlf.is_entity_forget_blocked("chalkboard_crossed_out", eff_barrier)
    ):
        crossed_out = ""
    if diner_special and (
        eff_barrier.get("fail_closed")
        or _rlf.is_entity_forget_blocked(diner_special, eff_barrier)
    ):
        diner_special = ""

    already_claimed_today = (ef.get("surplus_bag_claimed_date") == date_str)
    bakery_blocked = bool(
        eff_barrier.get("fail_closed")
        or _rlf.is_entity_forget_blocked("auntie_lin", eff_barrier)
        or _rlf.is_entity_forget_blocked("bakery_corner", eff_barrier)
        or _rlf.is_entity_forget_blocked("rainy_half_price_bag", eff_barrier)
    )
    surplus_available = (
        not bakery_blocked
        and _is_rainy(weather)
        and (hour >= 19)
        and (not already_claimed_today)
    )
    if bakery_blocked:
        surplus_note = ""
    elif surplus_available:
        surplus_note = "雨夜七点后，林姨把未卖完的面包扎成半价余粮袋挂在门边，顺路就能拎走。"
    elif already_claimed_today:
        surplus_note = "今晚的雨夜半价余粮袋已经领走了，林姨说改天落雨再留。"
    else:
        surplus_note = "只有在下雨天的傍晚七点以后，面包铺才会有半价余粮袋。"

    active_courtesies = [
        {
            "regular_id": bp["regular_id"],
            "name_cn": bp["name_cn"],
            "courtesy_cn": state["regulars"][bp["regular_id"]]["unlocked_courtesy_cn"],
        }
        for bp in REGULAR_BLUEPRINTS
        if state["regulars"][bp["regular_id"]].get("unlocked_courtesy_cn")
        and not _rlf.is_entity_forget_blocked(bp["regular_id"], eff_barrier)
        and not _rlf.is_entity_forget_blocked(
            str(state["regulars"][bp["regular_id"]]["unlocked_courtesy_cn"]), eff_barrier
        )
    ]
    recent_favors = _rlf.filter_collection_by_barrier(
        copy.deepcopy(ef.get("recent_favors", [])), eff_barrier
    )

    pulse = ctx.get("season_solar") if isinstance(ctx.get("season_solar"), Mapping) else {}
    micro = pulse.get("microclimate") if isinstance(pulse.get("microclimate"), Mapping) else {}
    solar_term = pulse.get("solar_term") if isinstance(pulse.get("solar_term"), Mapping) else {}

    return {
        "diner_special": diner_special,
        "seasonal_special_cn": str(micro.get("diner_seasonal_special_cn") or ""),
        "solar_term_name_cn": str(solar_term.get("term_name_cn") or ""),
        "chalkboard_crossed_out": crossed_out,
        "bakery_extra": "" if eff_barrier.get("fail_closed") else upstream["bakery_extra"],
        "milk_packaging": upstream["milk_packaging"],
        "milk_price_jpy": int(upstream["milk_price_jpy"]),
        "bottles_returned_this_week": bottles_returned,
        "rainy_streak_days": rainy_streak,
        "yesterday_gale": yesterday_gale,
        "rainy_half_price_bag_available": surplus_available,
        "surplus_bag_already_claimed_today": already_claimed_today,
        "surplus_bag_claim_count": int(ef.get("surplus_bag_claim_count", 0)),
        "surplus_bag_note_cn": surplus_note,
        "active_courtesies": active_courtesies,
        "recent_favors": recent_favors if isinstance(recent_favors, list) else [],
        "keeper_obsessions": [copy.deepcopy(dict(k)) for k in (keeper_obsessions or ())],
    }


def _resolve_ta_presence(
    state: Mapping[str, Any],
    ctx: Mapping[str, Any],
) -> dict[str, Any]:
    ta_s = state["ta_state"]
    theme = str(ctx["theme"])
    loc = ta_s.get("location_override") or ctx["ta_location_id"] or "home"
    loc = _normalize_spot_id(loc, default="home")

    solo_lock = bool(ta_s.get("solo_walk_lock") or ctx["external_solo_walk_lock"])
    resting = bool(ta_s.get("resting") or ctx["external_resting"])
    sleeping = (
        bool(ctx["explicit_sleeping"])
        if ctx.get("explicit_sleeping") is not None
        else bool(ta_s.get("sleeping") or ctx.get("external_sleeping"))
    )
    sick = bool(ta_s.get("sick") or ctx["external_sick"])
    refusal_lock = bool(ta_s.get("refusal_lock_active") or ctx["external_refusal_lock"])

    progress = ta_s.get("returning_home_progress")
    if progress is None:
        progress = ctx["external_progress_ratio"]

    if sick:
        status = "sick_rest"
    elif resting:
        status = "resting"
    elif refusal_lock:
        status = "quiet_boundary"
    elif solo_lock:
        status = "solo_walk"
    elif state["partner_presence"].get("status") == "walking_together" and state["partner_presence"].get("location_id") == loc:
        status = "walking_together"
    elif loc == "home":
        status = "home"
    else:
        status = "in_town"

    topo_by_id = ctx.get("topology_by_id") if isinstance(ctx.get("topology_by_id"), Mapping) else {}
    world_place_id: Optional[str] = None
    if ta_s.get("location_override"):
        raw_ov = str(ta_s.get("raw_location_id") or "").strip().lower()
        if raw_ov and _SAFE_SPOT_ID_RE.fullmatch(raw_ov) and _normalize_spot_id(raw_ov, default="") == loc:
            world_place_id = raw_ov
    elif ctx.get("ta_world_place_id"):
        world_place_id = str(ctx.get("ta_world_place_id") or "").strip().lower() or None
    if world_place_id is None and loc in topo_by_id:
        world_place_id = loc
    topo_ta = topo_by_id.get(world_place_id) if world_place_id else None
    world_place_name_cn = (
        str(topo_ta.get("name_cn") or "")
        if isinstance(topo_ta, Mapping) and topo_ta.get("name_cn")
        else _spot_name_cn(theme, loc, _ctx_topology_by_spot(ctx))
    )

    loc_elev = int(SPOT_ELEVATION_SPECS[loc]["elevation_m"])
    return {
        "location_id": loc,
        "location_name_cn": _spot_name_cn(theme, loc, _ctx_topology_by_spot(ctx)),
        "elevation_m": loc_elev,
        "z_elev": loc_elev,
        "world_place_id": world_place_id or loc,
        "world_place_name_cn": world_place_name_cn,
        "status": status,
        "solo_walk_lock": solo_lock,
        "resting": resting,
        "sleeping": sleeping,
        "sick": sick,
        "refusal_lock_active": refusal_lock,
        "returning_home_progress": progress,
        "route_origin": ctx["external_route_origin"],
        "route_target": ctx["external_route_target"],
        "companion_note": str(ta_s.get("companion_note") or ""),
        "updated_at": ta_s.get("updated_at"),
    }


def _build_compact_partner_core(
    presence_state: str,
    spot_id: str,
    carry_slot: Sequence[Mapping[str, Any]],
    held_errand_id: Optional[str],
) -> tuple[dict[str, Any], int]:
    """Ch.127 §二: <80B compact 4-field partner core representing {presence_state, spot, carry, errand}."""
    p_code = {"away_outside": "a", "at_home": "h", "co_walking": "w"}.get(presence_state, "a")
    s_code = _SPOT_COMPACT_CODES.get(spot_id, _truncate_utf8(spot_id or "hm", 2))
    c_list: list[str] = []
    for item in list(carry_slot)[:MAX_PARTNER_CARRY_ITEMS]:
        lbl = str(item.get("item_label_cn") or item.get("display_cn") or "").strip()
        qty = int(item.get("quantity") or 1)
        short_lbl = _truncate_utf8(lbl, 12)
        c_list.append(f"{short_lbl}x{qty}")
    e_code = _truncate_utf8(str(held_errand_id or "").strip(), 10)
    core = {
        "p": p_code,
        "s": s_code,
        "c": c_list,
        "e": e_code,
    }
    byte_len = len(json.dumps(core, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    return core, byte_len


def _evaluate_street_corner_bump(
    state: Mapping[str, Any],
    ctx: Mapping[str, Any],
    *,
    partner_trigger: str,
    partner_target_spot: str,
    prev_spot: str,
    now_str: str,
) -> Optional[dict[str, Any]]:
    """Ch.127 §三: Deterministic street-corner bump when partner heads home/picks up while TA is out."""
    ta_presence = _resolve_ta_presence(state, ctx)
    ta_loc = str(ta_presence.get("location_id") or "home")
    if ta_loc == "home" or ta_loc not in VALID_SPOT_IDS:
        return None
    if (
        ta_presence.get("sick")
        or ta_presence.get("resting")
        or ta_presence.get("refusal_lock_active")
    ):
        return None

    triggered = False
    bump_spot = "bakery_corner" if ta_loc == "bakery_corner" else ta_loc
    if partner_trigger == "pick_up_on_way_home":
        triggered = True
        bump_spot = "bakery_corner" if (ta_loc == "bakery_corner" or partner_target_spot == "bakery_corner") else ta_loc
    elif partner_trigger == "move_partner_to_spot":
        if partner_target_spot == "home" and (ta_loc == "bakery_corner" or prev_spot != "home"):
            triggered = True
            bump_spot = "bakery_corner" if ta_loc == "bakery_corner" else ta_loc
        elif partner_target_spot == ta_loc and partner_target_spot != "home":
            triggered = True
            bump_spot = ta_loc

    if not triggered:
        return None

    theme = str(ctx.get("theme") or "coastal")
    date_str = str(ctx.get("date_str") or "")
    rev_next = int(state.get("revision", 0)) + 1
    carry_slot = state.get("partner_presence", {}).get("partner_carry_slot") or []
    carried_labels = [
        str(it.get("display_cn") or it.get("item_label_cn") or "")
        for it in carry_slot
        if isinstance(it, Mapping)
    ]
    spot_label = _spot_name_cn(theme, bump_spot, _ctx_topology_by_spot(ctx))
    if carried_labels:
        joined = "、".join(carried_labels)
        note_cn = f"在{spot_label}街角迎面撞见正在外头办事的 TA，手里正好拎着{joined}，干脆顺路一块儿往家走。"
    else:
        note_cn = f"在{spot_label}街角恰好和出门办事的 TA 擦肩撞见，相视一笑后顺路结伴走了一段。"
    return {
        "bumped": True,
        "encounter_id": f"bump_{date_str}_{rev_next}",
        "spot_id": bump_spot,
        "spot_alias": "street_corner",
        "spot_name_cn": spot_label,
        "ta_spot_id": ta_loc,
        "partner_trigger": partner_trigger,
        "carried_items": carried_labels,
        "note_cn": note_cn,
        "occurred_at": now_str,
        "forced_popup": False,
    }


def _resolve_partner_presence(
    state: Mapping[str, Any],
    ctx: Mapping[str, Any],
    *,
    barrier: Optional[Mapping[str, Any]] = None,
) -> dict[str, Any]:
    eff_barrier: Mapping[str, Any] = barrier if isinstance(barrier, Mapping) else {}
    fail_closed = bool(eff_barrier.get("fail_closed"))
    pp = state["partner_presence"]
    theme = str(ctx["theme"])
    loc = _normalize_spot_id(pp.get("location_id"), allow_away=True, default="home")
    status = str(pp.get("status") or ("home" if loc == "home" else ("away" if loc == "away" else "in_town")))
    if status not in ("home", "in_town", "walking_together", "away"):
        status = "home" if loc == "home" else "in_town"

    if status == "walking_together":
        presence_state = "co_walking"
    elif loc == "home" and status == "home":
        presence_state = "at_home"
    else:
        presence_state = "away_outside"
    dual_walk = presence_state == "co_walking"
    guest_mode = "dual_walk" if dual_walk else "solo"

    raw_slot = pp.get("partner_carry_slot") if isinstance(pp.get("partner_carry_slot"), list) else []
    carry_slot: list[dict[str, Any]] = []
    if not fail_closed:
        for item in raw_slot:
            if isinstance(item, Mapping) and not _rlf.is_entity_forget_blocked(item, eff_barrier):
                carry_slot.append(copy.deepcopy(dict(item)))
            if len(carry_slot) >= MAX_PARTNER_CARRY_ITEMS:
                break

    held_errand_id = None if fail_closed else pp.get("held_errand_id")
    if isinstance(held_errand_id, str) and _rlf.is_entity_forget_blocked(held_errand_id, eff_barrier):
        held_errand_id = None
    held_errand = None if fail_closed else copy.deepcopy(pp.get("held_errand"))
    if isinstance(held_errand, Mapping) and _rlf.is_entity_forget_blocked(held_errand, eff_barrier):
        held_errand = None
        held_errand_id = None

    bump = None if fail_closed else copy.deepcopy(pp.get("street_corner_bump"))
    if isinstance(bump, Mapping) and _rlf.is_entity_forget_blocked(bump, eff_barrier):
        bump = None

    raw_drops = state.get("home_delivery_notes") if isinstance(state.get("home_delivery_notes"), list) else []
    home_drops = (
        []
        if fail_closed
        else _rlf.filter_collection_by_barrier(copy.deepcopy(raw_drops), eff_barrier)
    )

    compact_core, compact_bytes = _build_compact_partner_core(
        presence_state,
        loc,
        carry_slot,
        str(held_errand_id) if held_errand_id else None,
    )

    topo_by_id = ctx.get("topology_by_id") if isinstance(ctx.get("topology_by_id"), Mapping) else {}
    p_world_place_id: Optional[str] = None
    if not fail_closed:
        raw_pp_loc = str(pp.get("raw_location_id") or "").strip().lower()
        if raw_pp_loc and _SAFE_SPOT_ID_RE.fullmatch(raw_pp_loc):
            if loc == "away" or _normalize_spot_id(raw_pp_loc, allow_away=True, default="") == loc:
                p_world_place_id = raw_pp_loc
        if p_world_place_id is None and loc in topo_by_id:
            p_world_place_id = loc
    topo_pp = topo_by_id.get(p_world_place_id) if (p_world_place_id and not fail_closed) else None
    p_world_place_name_cn = (
        str(topo_pp.get("name_cn") or "")
        if isinstance(topo_pp, Mapping) and topo_pp.get("name_cn")
        else _spot_name_cn(theme, loc, _ctx_topology_by_spot(ctx))
    )

    return {
        "location_id": loc,
        "location_name_cn": _spot_name_cn(theme, loc, _ctx_topology_by_spot(ctx)),
        "world_place_id": p_world_place_id or loc,
        "world_place_name_cn": p_world_place_name_cn,
        "status": status,
        "presence_state": presence_state,
        "bringing_umbrella": bool(pp.get("bringing_umbrella", False)),
        "companion_note": "" if fail_closed else str(pp.get("companion_note") or ""),
        "last_walk_seconds": int(pp.get("last_walk_seconds", 0)),
        "last_body_tag": str(pp.get("last_body_tag") or "steady"),
        "partner_carry_slot": carry_slot,
        "held_errand_id": held_errand_id,
        "held_errand": held_errand,
        "dual_walk": dual_walk,
        "guest_mode": guest_mode,
        "street_corner_bump": bump,
        "home_drop_notes": home_drops if isinstance(home_drops, list) else [],
        "compact_partner_core": compact_core,
        "compact_partner_bytes": compact_bytes,
        "zero_absence_debt": True,
        "updated_at": pp.get("updated_at"),
    }


_SPOT_SEASON_SCENT: dict[str, dict[str, str]] = {
    "home": {
        "spring": "窗台绿植嫩叶与温热清茶香",
        "summer": "晾晒棉布气息和微凉麦茶味",
        "autumn": "旧木书桌与刚冲开的焙茶暖香",
        "winter": "暖灯烘出的木质气与杯口姜茶蒸汽",
    },
    "bakery_corner": {
        "spring": "刚出炉的艾草盐卷与黄油麦香",
        "summer": "柠檬海盐面包皮与微甜酵香",
        "autumn": "肉桂苹果卷与烤栗子吐司焦香",
        "winter": "热红豆奶油包与厚切烤面包的暖甜味",
    },
    "old_bookshop": {
        "spring": "晒过暖阳的泛黄纸页与淡淡松木架香",
        "summer": "竹帘透进的微风混着旧油墨和棉线装帧味",
        "autumn": "夹着干银杏叶的老画册与微涩纸香",
        "winter": "厚棉帘里拢住的旧书墨香与小暖器微燥味",
    },
    "coin_laundromat": {
        "spring": "干净皂粉与烘干棉麻衣物的轻软暖气",
        "summer": "滚筒散出的微热洗衣液香与街角草木味",
        "autumn": "厚外套烘透后的蓬松棉香和淡淡柔顺剂味",
        "winter": "热乎乎的毛衣羊毛气与白雾里的暖皂香",
    },
    "hillside_overlook": {
        "spring": "坡道青草新芽与远处飘来的淡花香",
        "summer": "晒热的石阶气息混着山坡高处清爽草风",
        "autumn": "干爽松针、落叶与低斜秋阳里的微凉风味",
        "winter": "清冽寒风里的薄霜味与远处屋顶淡淡烟火气",
    },
    "river_pier": {
        "spring": "水岸湿润芦苇气与茶亭新茶清香",
        "summer": "凉爽水汽、旧木桩味与壶里冰镇麦茶香",
        "autumn": "平缓水波带起的微凉水气与老炉焙茶香",
        "winter": "寒水雾气里飘来的老姜茶与木亭炭火暖味",
    },
    "blank_grove": {
        "spring": "老树嫩叶、湿润泥土与碎瓣清香",
        "summer": "浓荫底下的青苔凉气与晒暖树皮味",
        "autumn": "脚边干脆落叶与树根处的泥土草木气",
        "winter": "清瘦枯枝、冷石阶与冬日晴光里的干冷空气",
    },
}

_SPOT_TIME_SOUND: dict[str, dict[str, str]] = {
    "home": {
        "morning": "清晨烧水壶轻响与窗外零星早起鸟鸣",
        "midday": "午后钟表慢走声与远处巷口偶有车轮滚过",
        "evening": "傍晚厨台轻碰瓷碗声和楼下街坊归家脚步",
        "night": "深夜台灯极轻电流声与屋檐外安稳夜风",
    },
    "bakery_corner": {
        "morning": "烤盘叩在木案的清脆声与炉门开合暖响",
        "midday": "揉面声、纸袋摩挲声和路人简短寒暄",
        "evening": "收炉擦拭玻璃柜声与门外小黑板轻晃声",
        "night": "铺子熄灯后的安静巷口只剩远处路灯嗡鸣",
    },
    "old_bookshop": {
        "morning": "木门板逐扇卸下的轻响与翻书沙沙声",
        "midday": "门口铜风铃偶尔轻晃和纸页翻动的慢节奏",
        "evening": "周叔收拾旧画册的轻响与檐下细碎归鸟声",
        "night": "木门合拢后的深巷寂静与偶尔掠过的晚风",
    },
    "coin_laundromat": {
        "morning": "清晨空旷滚筒低沉均匀转动的白噪音",
        "midday": "几台烘衣机错落运转声和硬币落槽脆响",
        "evening": "下班后烘衣房稳定的低频嗡鸣与玻璃门开关声",
        "night": "深夜温暖滚筒翻滚衣物声伴着笔尖轻划纸面",
    },
    "hillside_overlook": {
        "morning": "山坡清晨开阔风声与山下初醒的零星人声",
        "midday": "高处穿风掠过护栏声和远处小镇隐约动静",
        "evening": "暮色风声放缓，山下偶尔传来晚炊与车铃",
        "night": "夜风贴着石阶掠过，整座坡下显得格外安静",
    },
    "river_pier": {
        "morning": "早班渡船轻靠木桩声与水面柔和拍岸声",
        "midday": "岸边缆绳随波轻晃和茶亭竹凳挪动声",
        "evening": "暮色渡船远岸汽笛与水面细密波纹拍打声",
        "night": "停航后缓慢的潮水拍岸声与木亭风声",
    },
    "blank_grove": {
        "morning": "树冠晨风沙沙作响与矮墙边小猫轻巧落脚声",
        "midday": "枝叶在日光里轻晃和石阶边偶尔经过的慢步声",
        "evening": "傍晚树影拉长时的低缓风声与街坊轻声招呼",
        "night": "老树叶隙漏下的夜风声与墙根安安静静的虫息",
    },
}

_WEATHER_SENSORY_MOD: dict[str, tuple[str, str, str]] = {
    "rain": (
        "混着雨滴打湿青石板的清润土气",
        "夹着雨丝敲打檐口与积水的沙沙声",
        "空气湿润微凉，衣领边沾着细软水汽",
    ),
    "snow": (
        "带着细雪落地的冷冽干净气息",
        "雪意把远处杂音压得格外低沉轻软",
        "冷空气清脆沉实，呼气在半空聚成一小团白雾",
    ),
    "mist": (
        "裹着薄雾里柔和的水汽与草木回甘",
        "雾气让远处声响都隔了一层软纱般轻缓",
        "风面柔湿微凉，指尖能感到空气里薄薄一层水意",
    ),
    "clear": (
        "被干爽天光晒得格外通透明净",
        "四周动静清亮分明，听着很舒展",
        "空气干爽利落，拂在脸上节奏刚好",
    ),
}

_SEASON_AIR_BASE: dict[str, str] = {
    "spring": "春日微风松软不扎人",
    "summer": "夏时气朗偏暖，树荫与水边才添一丝凉意",
    "autumn": "秋风干爽清脆，贴着袖口带点微凉",
    "winter": "冬意冷冽紧实，进屋靠近暖源格外熨帖",
}


def _time_bucket(hour: int) -> str:
    if 5 <= hour <= 10:
        return "morning"
    if 11 <= hour <= 16:
        return "midday"
    if 17 <= hour <= 20:
        return "evening"
    return "night"


def _weather_bucket(weather: str) -> str:
    low = str(weather or "clear").strip().lower()
    if low == "snow":
        return "snow"
    if _is_rainy(low):
        return "rain"
    if low in MISTY_WEATHERS:
        return "mist"
    return "clear"


def _project_sound_scent_map(ctx: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Ch.97 zero-write sensory map (scent, sound, tactile air) for all 7 core town spots."""
    theme = str(ctx["theme"])
    season = str(ctx.get("season") or "autumn")
    if season not in season_pulse.VALID_SEASONS:
        season = "autumn"
    weather = str(ctx.get("weather") or "clear")
    hour = int(ctx.get("hour", 10))
    tb = _time_bucket(hour)
    wb = _weather_bucket(weather)
    pulse = ctx.get("season_solar") if isinstance(ctx.get("season_solar"), Mapping) else {}
    solar_term = pulse.get("solar_term") if isinstance(pulse.get("solar_term"), Mapping) else {}
    term_name = str(solar_term.get("term_name_cn") or "")
    season_air = _SEASON_AIR_BASE.get(season, _SEASON_AIR_BASE["autumn"])
    w_scent, w_sound, w_air = _WEATHER_SENSORY_MOD[wb]

    spot_air_nuance: dict[str, str] = {
        "home": "屋里比屋外更安稳暖和" if wb in ("rain", "snow") or season == "winter" else "窗边风流柔和",
        "bakery_corner": "铺门附近始终烘着一层烤炉暖流",
        "old_bookshop": "木书架之间干爽静定",
        "coin_laundromat": "烘衣机排出的热风把屋角烘得暖融融的",
        "hillside_overlook": "坡顶地势高，风速比巷底明显更开阔",
        "river_pier": "贴近水面，风里始终多带三分水凉",
        "blank_grove": "老树冠挡住直射风日，石阶旁最透气",
    }

    is_valley_mist = bool(wb in ("mist", "rain") or hour < 9 or hour >= 18)
    advection_mode = "valley_mist" if is_valley_mist else "ridge_sunlight"
    mid_slope_recipients = frozenset({"home", "coin_laundromat", "bakery_corner", "old_bookshop"})
    advected_clause = (
        "顺坡薄雾捎来一丝烤面包麦香、糖炒烤栗子与桂花清气"
        if is_valley_mist
        else "顺坡微风捎来一丝烤面包麦香、烤栗子甜香与桂花松针气"
    )

    out: list[dict[str, Any]] = []
    for sid in CORE_SPOT_IDS:
        base_scent = _SPOT_SEASON_SCENT[sid][season]
        base_sound = _SPOT_TIME_SOUND[sid][tb]
        term_prefix = f"{term_name}时节，" if term_name else ""
        advected_here = sid in mid_slope_recipients
        if advected_here:
            scent_cn = f"{term_prefix}{base_scent}，{advected_clause}，{w_scent}。"
            scent_tags = ["bakery", "roasted_chestnut", "osmanthus"]
        elif sid in ("hillside_overlook", "blank_grove"):
            scent_cn = f"{term_prefix}{base_scent}，{w_scent}。"
            scent_tags = ["osmanthus", "pine", "roasted_chestnut"]
        else:
            scent_cn = f"{term_prefix}{base_scent}，{w_scent}。"
            scent_tags = ["rain" if wb == "rain" else "pine", "osmanthus"]
        sound_cn = f"{base_sound}，{w_sound}。"
        tactile_air_cn = f"{season_air}；{spot_air_nuance[sid]}，{w_air}。"
        spot_elev = int(SPOT_ELEVATION_SPECS[sid]["elevation_m"])
        out.append({
            "spot_id": sid,
            "name_cn": _spot_name_cn(theme, sid, _ctx_topology_by_spot(ctx)),
            "elevation_m": spot_elev,
            "z_elev": spot_elev,
            "scent_cn": scent_cn,
            "sound_cn": sound_cn,
            "tactile_air_cn": tactile_air_cn,
            "advection_mode": advection_mode,
            "advected_from_upper_slope": advected_here,
            "advected_scent_tags": scent_tags,
            "snow_acoustic_damping": (wb == "snow"),
            "season": season,
            "weather": weather,
        })
    return out


def _resolve_low_tide_status(ctx: Mapping[str, Any]) -> bool:
    exp = ctx.get("explicit_low_tide")
    if isinstance(exp, bool):
        return exp
    hour = int(ctx.get("hour", 10))
    days_lived = int(ctx.get("days_lived", 0))
    peak_evening = 16 + (days_lived % 3)
    peak_morning = 4 + (days_lived % 3)
    return bool(
        (peak_evening <= hour < peak_evening + 2)
        or (peak_morning <= hour < peak_morning + 2)
    )


def _compute_minutes_since_rain_cleared(
    state: Mapping[str, Any],
    ctx: Mapping[str, Any],
    strata: Mapping[str, Any],
    now_dt: datetime,
) -> Optional[float]:
    weather = str(ctx.get("weather") or "clear").strip().lower()
    if _is_rainy(weather) or weather == "snow":
        return None
    ext_min = ctx.get("minutes_since_rain_cleared")
    if isinstance(ext_min, (int, float)) and not isinstance(ext_min, bool) and ext_min >= 0:
        return round(float(ext_min), 1)
    tms = state.get("town_moments_state") if isinstance(state.get("town_moments_state"), Mapping) else {}
    raw_cleared = ctx.get("rain_cleared_at") or tms.get("rain_cleared_at")
    if isinstance(raw_cleared, str) and raw_cleared.strip():
        try:
            cleared_dt = _parse_now(raw_cleared)
            delta_m = (now_dt - cleared_dt).total_seconds() / 60.0
            if delta_m >= 0.0:
                return round(delta_m, 1)
        except Exception:
            pass
    puddle_depth = float(strata.get("puddle_depth", 0.0))
    hrs_stop = float(strata.get("hours_since_stop", 4.0))
    if puddle_depth > 0.0 and 0.0 < hrs_stop <= 3.0:
        return round(hrs_stop * 60.0, 1)
    return None


def _project_stereo_layers_zero_write(
    state: Mapping[str, Any],
    ctx: Mapping[str, Any],
    strata: Mapping[str, Any],
    now_dt: datetime,
) -> dict[str, Any]:
    """Ch.117 Stereo Vertical Town Layers & Downhill Micro-Climate Scent Advection (zero-write)."""
    weather = str(ctx.get("weather") or "clear").strip().lower()
    hour = int(ctx.get("hour", 10))
    rainy = _is_rainy(weather)
    wb = _weather_bucket(weather)

    # 1. night_terrace: evening/night upper-slope lookout layer
    night_active = bool(hour >= 18 or hour < 5)
    harbor_lights_visible = bool(
        night_active and weather not in ("fog", "heavy_rain", "downpour", "storm", "typhoon")
    )
    if night_active and harbor_lights_visible:
        terrace_note_cn = "入夜站在坡顶眺望台俯看，港湾与低巷暖黄灯火沿坡铺开，山脊凉风贴着衣领吹过。"
    elif night_active:
        terrace_note_cn = "夜雾轻拢坡顶眺望台，山脊凉风里透出山下港湾柔化的暖光。"
    else:
        terrace_note_cn = "白日坡顶天光敞亮，待暮色四合后港湾暖灯与山脊晚风便会浮现。"
    night_terrace = {
        "active": night_active,
        "spot_id": "hillside_overlook",
        "elevation_m": SPOT_ELEVATION_SPECS["hillside_overlook"]["elevation_m"],
        "z_elev": SPOT_ELEVATION_SPECS["hillside_overlook"]["elevation_m"],
        "harbor_warm_lights_below": night_active,
        "harbor_lights_visible": harbor_lights_visible,
        "cool_ridge_breeze": night_active,
        "breeze_tag": "cool_ridge_breeze" if night_active else "daylight_slope_breeze",
        "note_cn": terrace_note_cn,
    }

    # 2. stepping_stones_passable: ONLY when low tide AND non-stormy/non-heavy-rain weather
    is_low_tide = _resolve_low_tide_status(ctx)
    weather_safe_for_stones = weather not in STORM_OR_HEAVY_RAIN_WEATHERS
    stepping_stones_passable = bool(is_low_tide and weather_safe_for_stones)
    if stepping_stones_passable:
        stones_note_cn = "退潮时分溪口与浅滩露出干爽青石跳岩，风平雨歇，可稳步踩石过岸。"
    elif is_low_tide:
        stones_note_cn = "急雨或大风漫过溪口浅滩，青石跳岩湿滑半没入水，宜改走上方木栈桥。"
    else:
        stones_note_cn = "当前正值涨潮水满，青石跳岩潜入水面之下，需由栈桥绕行。"

    # 3. viaduct_acoustic_layer: muffled overhead train rumble + sheltered dry underpass during rain
    snow_damping = bool(weather == "snow")
    viaduct_note_cn = (
        "高架铁道桥拱把急雨挡在外侧，桥洞下石砖干爽可避雨，头顶偶有电车闷响低缓滚过。"
        if rainy
        else "高架铁道石拱下阴凉干爽，头顶轨道偶尔传来闷闷的电车滚轮声。"
    )
    viaduct_acoustic_layer = {
        "spot_id": "river_pier",
        "elevation_m": 4,
        "z_elev": 4,
        "overhead_track_elevation_m": 14,
        "muffled_overhead_train_rumble": True,
        "acoustic_profile": "snow_damped_muffled_rumble" if snow_damping else "muffled_overhead_train_rumble",
        "sheltered_dry_underpass": True,
        "sheltered_during_rain": rainy,
        "underpass_ground_state": "dry",
        "snow_acoustic_damping": snow_damping,
        "note_cn": viaduct_note_cn,
    }

    # 4. Downhill micro-climate scent advection (valley_mist / ridge_sunlight)
    is_valley_mist = bool(wb in ("mist", "rain") or hour < 9 or hour >= 18)
    advection_mode = "valley_mist" if is_valley_mist else "ridge_sunlight"
    scent_tags = ["bakery", "roasted_chestnut", "osmanthus"]
    valley_mist_cn = "顺坡沉降的山谷薄雾把高处桂花、糖炒烤栗子与拐角烤面包麦香慢悠悠带进中坡巷弄。"
    ridge_sunlight_cn = "坡脊晴光烘暖石阶，微风顺着坡道把桂花、烤栗子甜香与热炉面包麦香捎向中坡窗檐。"

    min_since_rain = _compute_minutes_since_rain_cleared(state, ctx, strata, now_dt)
    post_rain_mist = bool(min_since_rain is not None and min_since_rain <= 120.0)
    sea_of_clouds_visible = bool(
        not rainy
        and weather != "snow"
        and (weather in ("fog", "coastal_mist", "mist") or post_rain_mist)
    )

    return {
        "night_terrace": night_terrace,
        "stepping_stones_passable": stepping_stones_passable,
        "stepping_stones": {
            "passable": stepping_stones_passable,
            "low_tide": is_low_tide,
            "tide_state": "low_tide" if is_low_tide else "high_tide",
            "weather_safe": weather_safe_for_stones,
            "spot_id": "river_pier",
            "elevation_m": 0,
            "z_elev": 0,
            "note_cn": stones_note_cn,
        },
        "viaduct_acoustic_layer": viaduct_acoustic_layer,
        "valley_mist": {
            "active": is_valley_mist,
            "direction": "downhill",
            "from_elevation_m": 42,
            "to_elevation_m": 12,
            "scent_tags": list(scent_tags),
            "scent_cn": valley_mist_cn,
        },
        "ridge_sunlight": {
            "active": not is_valley_mist,
            "direction": "downhill",
            "from_elevation_m": 42,
            "to_elevation_m": 12,
            "scent_tags": list(scent_tags),
            "scent_cn": ridge_sunlight_cn,
        },
        "microclimate_advection": {
            "mode": advection_mode,
            "direction": "downhill",
            "upper_slope_sources": ["hillside_overlook", "blank_grove", "old_bookshop", "bakery_corner"],
            "mid_slope_lanes": ["old_bookshop", "bakery_corner", "coin_laundromat", "home"],
            "advected_scent_tags": list(scent_tags),
            "note_cn": valley_mist_cn if is_valley_mist else ridge_sunlight_cn,
        },
        "snow_acoustic_damping": snow_damping,
        "sea_of_clouds_visible": sea_of_clouds_visible,
    }


def _project_town_moments_zero_write(
    state: Mapping[str, Any],
    ctx: Mapping[str, Any],
    strata: Mapping[str, Any],
    stereo_layers: Mapping[str, Any],
    now_dt: datetime,
    *,
    barrier: Optional[Mapping[str, Any]] = None,
) -> dict[str, Any]:
    """Zero-write projection of Town Vitality Moments (M20/M25/M27/M29/M30/M32/M33/M34/M36)."""
    eff_barrier: Mapping[str, Any] = barrier if isinstance(barrier, Mapping) else {}
    fail_closed = bool(eff_barrier.get("fail_closed"))
    weather = str(ctx.get("weather") or "clear").strip().lower()
    season = str(ctx.get("season") or "autumn").strip().lower()
    hour = int(ctx.get("hour", 10))
    minute = int(ctx.get("minute", 0))
    month = int(ctx.get("month", 10))
    day_of_month = int(ctx.get("day_of_month", 15))
    weekday = int(ctx.get("weekday", 0))
    rainy = _is_rainy(weather)

    tms = state.get("town_moments_state") if isinstance(state.get("town_moments_state"), Mapping) else {}
    ta_s = state.get("ta_state") if isinstance(state.get("ta_state"), Mapping) else {}

    # M20: 90s railway crossing barrier pause
    train_cars_cn = "叮当降杆声后，两节黄绿相间的海风慢行电车稳稳驶过道口，安静等栏杆抬起一共九十秒。"
    gate_down_now = bool(6 <= hour <= 23 and (minute % 15 in (0, 1)))
    last_crossing = copy.deepcopy(tms.get("last_crossing_pause")) if not fail_closed else None
    if last_crossing is not None and _rlf.is_entity_forget_blocked(last_crossing, eff_barrier):
        last_crossing = None

    # M25: Convenience-store warm-drink bench 2-minute rest & spontaneous stroll rejoin
    last_bench = copy.deepcopy(tms.get("last_bench_pause")) if not fail_closed else None
    if last_bench is not None and _rlf.is_entity_forget_blocked(last_bench, eff_barrier):
        last_bench = None
    rejoin_active = bool(isinstance(last_bench, Mapping) and last_bench.get("stroll_rejoined"))

    # M27: Late-night warm beacon wired from world_daily_rhythm
    try:
        rhythm_doc = _wdr.daily_rhythm(now_dt)
        conv_avail = _wdr.location_availability("convenience_store", now_dt)
        vend_avail = _wdr.location_availability("vending_corner", now_dt)
        beacon_active = bool(rhythm_doc.get("late_night_beacon_active"))
        beacon_note_cn = str(rhythm_doc.get("beacon_note_cn") or "")
    except Exception:  # pragma: no cover
        beacon_active = bool(hour >= 23 or hour < 5)
        beacon_note_cn = "便利店柜台边与街角自动贩卖机还亮着安静暖光" if beacon_active else ""
        conv_avail = {
            "location_id": "convenience_store",
            "status": "OPEN" if 7 <= hour < 23 else "CLOSED",
            "reason_code": "WITHIN_OPEN_HOURS" if 7 <= hour < 23 else "OUTSIDE_OPEN_HOURS",
            "late_night_beacon_active": beacon_active,
            "beacon_note_cn": beacon_note_cn,
        }
        vend_avail = {
            "location_id": "vending_corner",
            "status": "OPEN",
            "reason_code": "ALWAYS_AVAILABLE",
            "late_night_beacon_active": beacon_active,
            "beacon_note_cn": beacon_note_cn,
        }

    # M29: Warm footbath spot
    cool_weather = bool(
        season in ("autumn", "winter")
        or weather in ("snow", "breezy_cool", "rain", "drizzle", "fog", "coastal_mist", "cold_clear")
        or hour >= 19
        or hour < 8
    )
    last_footbath = copy.deepcopy(tms.get("last_footbath")) if not fail_closed else None
    if last_footbath is not None and _rlf.is_entity_forget_blocked(last_footbath, eff_barrier):
        last_footbath = None
    foot_warmth_recovered = False if fail_closed else bool(tms.get("foot_warmth_recovered", False))

    # M30: Rainy-day borrowed shop umbrella state machine
    loaned_vid: Optional[str] = None if fail_closed else tms.get("loaned_umbrella_venue_id")
    if loaned_vid and _rlf.is_entity_forget_blocked(str(loaned_vid), eff_barrier):
        loaned_vid = None
    last_umb_ev = copy.deepcopy(tms.get("last_umbrella_event")) if not fail_closed else None
    if last_umb_ev is not None and _rlf.is_entity_forget_blocked(last_umb_ev, eff_barrier):
        last_umb_ev = None
    return_ready = bool(loaned_vid and not rainy)

    # M32: 1-hour post-rain damp park bench
    min_since_rain = _compute_minutes_since_rain_cleared(state, ctx, strata, now_dt)
    bench_damp_after_rain = bool(
        not rainy
        and weather != "snow"
        and min_since_rain is not None
        and 0.0 <= min_since_rain <= float(POST_RAIN_DAMP_BENCH_MINUTES)
    )
    last_damp_res = copy.deepcopy(tms.get("last_damp_bench_action")) if not fail_closed else None
    if last_damp_res is not None and _rlf.is_entity_forget_blocked(last_damp_res, eff_barrier):
        last_damp_res = None

    # M33: Missed morning-market next-day chalk arrows & leftover crate trace
    cur_date = _parse_iso_date_safe(ctx.get("date_str"))
    missed_d = _parse_iso_date_safe(tms.get("missed_market_date"))
    grove_visits = strata.get("grove_visits") if isinstance(strata.get("grove_visits"), list) else []
    yesterday_str = (cur_date - timedelta(days=1)).isoformat() if cur_date is not None else ""
    attended_yesterday_market = any(
        isinstance(v, Mapping) and str(v.get("visited_at") or "")[:10] == yesterday_str
        for v in grove_visits
    )
    missed_by_date = bool(
        cur_date is not None and missed_d is not None and 0 <= (cur_date - missed_d).days <= 1
    )
    ext_missed = ctx.get("missed_morning_market")
    if isinstance(ext_missed, bool):
        chalk_trace_active = bool(ext_missed and not rainy)
    else:
        chalk_trace_active = bool(
            not rainy
            and (
                missed_by_date
                or (weekday == 6 and not attended_yesterday_market)
            )
        )
    if fail_closed:
        chalk_trace_active = False
    last_mkt_obs = copy.deepcopy(tms.get("last_market_trace_seen")) if not fail_closed else None
    if last_mkt_obs is not None and _rlf.is_entity_forget_blocked(last_mkt_obs, eff_barrier):
        last_mkt_obs = None

    # M34: Secondhand bookshop/curio margin pencil note shortcuts
    raw_curio_ids = [] if fail_closed else list(tms.get("curio_unlocked_shortcuts") or [])
    curio_ids = [
        str(sid)
        for sid in raw_curio_ids
        if str(sid) and not _rlf.is_entity_forget_blocked(str(sid), eff_barrier)
    ]
    last_curio = copy.deepcopy(tms.get("last_curio_note")) if not fail_closed else None
    if last_curio is not None and _rlf.is_entity_forget_blocked(last_curio, eff_barrier):
        last_curio = None

    # M36: Late-summer evening distant sea fireworks (strictly suppressed in deep sleep!)
    subject_sleeping = (
        bool(ctx["explicit_sleeping"])
        if ctx.get("explicit_sleeping") is not None
        else bool(ta_s.get("sleeping") or ctx.get("external_sleeping"))
    )
    is_late_summer = bool(
        month == 8
        or (month == 7 and day_of_month >= 20)
        or (season == "summer" and month == 9 and day_of_month <= 10)
    )
    is_evening = bool(18 <= hour <= 22)
    fireworks_weather_ok = bool(
        not rainy
        and weather != "snow"
        and weather not in STORM_OR_HEAVY_RAIN_WEATHERS
    )
    is_fireworks_window = bool(is_late_summer and is_evening and fireworks_weather_ok)
    suppressed_by_sleep = bool(is_fireworks_window and subject_sleeping)
    fireworks_active = bool(is_fireworks_window and not subject_sleeping and not fail_closed)
    fireworks_note_cn = (
        "夏末傍晚远海方向隐约滚来几声低沉闷响，坡顶与水岸天际偶尔绽开一小团柔和花火余光。"
        if fireworks_active
        else ""
    )

    snow_damping = bool(stereo_layers.get("snow_acoustic_damping", weather == "snow"))
    sea_of_clouds_vis = False if fail_closed else bool(stereo_layers.get("sea_of_clouds_visible", False))

    return {
        "barrier_fail_closed": fail_closed,
        "crossing_barrier_wait_s": CROSSING_BARRIER_WAIT_SECONDS,
        "train_cars_passing_cn": "" if fail_closed else train_cars_cn,
        "railway_crossing": {
            "moment_id": "M20",
            "spot_id": "river_pier",
            "crossing_barrier_wait_s": CROSSING_BARRIER_WAIT_SECONDS,
            "gate_down_now": gate_down_now,
            "train_cars_passing_cn": "" if fail_closed else train_cars_cn,
            "calm_wait": True,
            "frustration_penalty": 0,
            "impatience_penalty": 0,
            "pause_count": 0 if fail_closed else int(tms.get("crossing_pause_count", 0)),
            "last_pause": last_crossing,
        },
        "bench_two_min_pause": {
            "moment_id": "M25",
            "spot_id": "bakery_corner",
            "venue_id": "convenience_store",
            "pause_seconds": BENCH_TWO_MIN_PAUSE_SECONDS,
            "pause_minutes": 2,
            "warm_drink_cn": "" if fail_closed else "罐装热焙麦茶",
            "spontaneous_stroll_rejoin": rejoin_active,
            "impatience_penalty": 0,
            "pause_count": 0 if fail_closed else int(tms.get("bench_pause_count", 0)),
            "last_pause": last_bench,
        },
        "late_night_beacon_active": beacon_active,
        "beacon_note_cn": "" if fail_closed else beacon_note_cn,
        "late_night_beacon": {
            "moment_id": "M27",
            "late_night_beacon_active": beacon_active,
            "beacon_note_cn": "" if fail_closed else beacon_note_cn,
            "convenience_store_availability": conv_avail,
            "vending_corner_availability": vend_avail,
        },
        "footbath_spot": {
            "moment_id": "M29",
            "spot_id": "river_pier",
            "available": True,
            "rising_steam_visible": cool_weather,
            "foot_warmth_recovered": foot_warmth_recovered,
            "use_count": 0 if fail_closed else int(tms.get("footbath_count", 0)),
            "note_cn": (
                ""
                if fail_closed
                else (
                    "石砌暖足汤池面浮起一层细白热气，坐下泡一会儿脚背就暖透了。"
                    if cool_weather
                    else "木檐下的浅石暖足池水色清澈温润，随时能坐下歇脚暖足。"
                )
            ),
            "last_used": last_footbath,
        },
        "loaned_umbrella_venue_id": loaned_vid,
        "shop_umbrella": {
            "moment_id": "M30",
            "loaned_umbrella_venue_id": loaned_vid,
            "borrowed_active": bool(loaned_vid),
            "borrowed_at": None if fail_closed else tms.get("loaned_umbrella_borrowed_at"),
            "return_ready_on_clear_visit": return_ready,
            "return_count": 0 if fail_closed else int(tms.get("loaned_umbrella_return_count", 0)),
            "zero_guilt_debt": True,
            "guilt_penalty": 0,
            "debt_score": 0,
            "last_event": last_umb_ev,
            "note_cn": (
                ""
                if fail_closed
                else (
                    "雨天顺手借走铺门伞筒里的竹柄旧伞，等天晴顺路捎回即可，全无催促与人情负担。"
                    if loaned_vid
                    else "落雨经过熟铺门口时，伞筒里常备着可顺手借用的竹柄旧伞。"
                )
            ),
        },
        "bench_damp_after_rain": bench_damp_after_rain,
        "damp_park_bench": {
            "moment_id": "M32",
            "spot_id": "blank_grove",
            "bench_damp_after_rain": bench_damp_after_rain,
            "window_minutes": POST_RAIN_DAMP_BENCH_MINUTES,
            "minutes_since_rain_cleared": min_since_rain,
            "fallback_options": list(VALID_DAMP_BENCH_CHOICES) if bench_damp_after_rain else [],
            "last_resolution": last_damp_res,
            "note_cn": (
                ""
                if fail_closed
                else (
                    "阵雨刚停不到一小时，公园木长椅面还挂着细密水珠，可用手帕擦干或挪去干爽木亭。"
                    if bench_damp_after_rain
                    else "公园木长椅面干爽透气，随时能落座歇脚。"
                )
            ),
        },
        "missed_market_chalk_trace": {
            "moment_id": "M33",
            "active": chalk_trace_active,
            "spot_id": "blank_grove",
            "chalk_arrows_visible": chalk_trace_active,
            "leftover_crate_visible": chalk_trace_active,
            "guilt_penalty": 0,
            "chalk_trace_cn": (
                "青石板边还留着早市没被冲净的白粉笔小箭头，老树旁叠着两只空木菜筐与干爽竹叶。"
                if chalk_trace_active
                else ""
            ),
            "last_observed": last_mkt_obs,
        },
        "curio_shortcut_note": {
            "moment_id": "M34",
            "spot_id": "old_bookshop",
            "unlocked_shortcuts": curio_ids,
            "last_curio_note": last_curio,
        },
        "distant_sea_fireworks": {
            "moment_id": "M36",
            "active": fireworks_active,
            "audible": fireworks_active,
            "visible": fireworks_active,
            "heard": fireworks_active,
            "is_late_summer_evening": bool(is_late_summer and is_evening),
            "subject_sleeping": subject_sleeping,
            "suppressed_by_deep_sleep": suppressed_by_sleep,
            "outbound_push_allowed": False,
            "note_cn": fireworks_note_cn,
        },
        "snow_acoustic_damping": snow_damping,
        "sea_of_clouds_visible": sea_of_clouds_vis,
    }


def _load_town_forget_barrier_readonly(raw_root: Path, resolved_root: Path) -> dict[str, Any]:
    barrier = _rlf.load_unified_forget_barrier_readonly(resolved_root)
    if raw_root != resolved_root and not barrier.get("fail_closed"):
        raw_barrier = _rlf.load_unified_forget_barrier_readonly(raw_root)
        if raw_barrier.get("fail_closed"):
            return raw_barrier
        if raw_barrier.get("barrier_active"):
            merged = dict(barrier)
            merged["barrier_active"] = True
            for set_key in (
                "blocked_ids",
                "active_hold_ids",
                "tombstone_digests",
                "opaque_tokens",
                "vc_sealed_digests",
            ):
                merged[set_key] = set(barrier.get(set_key) or ()) | set(raw_barrier.get(set_key) or ())
            if not merged.get("hmac_key_hex") and raw_barrier.get("hmac_key_hex"):
                merged["hmac_key_hex"] = raw_barrier["hmac_key_hex"]
            return merged
    return barrier


def _fail_closed_world_director_sheet(now_dt: datetime, *, reason_code: str = "FAIL_CLOSED") -> dict[str, Any]:
    local_date = now_dt.strftime("%Y-%m-%d")
    return {
        "schema_version": WORLD_DIRECTOR_SCHEMA,
        "state_exists": False,
        "zero_write": True,
        "llm_calls": 0,
        "barrier_fail_closed": True,
        "reason_code": reason_code,
        "smoke_knob": "offline_zero",
        "calm_gate": {
            "quiet_days_in_7d": 3,
            "is_quiet_day": True,
            "rare_spectacle_cooldown_remaining_days": 0,
        },
        "weather_veto": {
            "active": False,
            "blocked_outdoor_kinds": [],
        },
        "daily_budget": {
            "light_ink_cap": 5,
            "light_ink_used": 0,
            "light_ink_remaining": 5,
            "daily_events_cap": 2,
            "daily_events_planned": 0,
        },
        "daily_sheet": {
            "local_date": local_date,
            "weather": "clear",
            "chalkboard_lines": [],
            "planned_errands": [],
            "desire_beats": [],
            "local_3part_fallback_cn": "",
        },
        "desire_beats": [],
        "desire_reactive": {
            "zero_write": True,
            "llm_calls": 0,
            "barrier_fail_closed": True,
            "local_date": local_date,
            "weather": "clear",
            "desire_active": False,
            "active_act": None,
            "calm_gate_blocked": True,
            "calm_gate_reason": reason_code,
            "weather_veto_active": False,
            "beats": [],
            "vetoed_beats": [],
            "beat_count": 0,
            "reason_code": reason_code,
        },
        "lived_echo_fuel": {},
    }


def _read_world_director_zero_write(
    raw_root: Path,
    resolved_root: Path,
    active_root: Path,
    now_dt: datetime,
    barrier: Mapping[str, Any],
) -> dict[str, Any]:
    """Zero-write + symlink-safe + Forget-Barrier fail-closed reader for world/v05_world_director.json."""
    for root_cand in (raw_root, resolved_root):
        if _is_symlink_or_reparse(root_cand):
            return _fail_closed_world_director_sheet(now_dt, reason_code="UNSAFE_SYMLINK")
        wd_file = root_cand.joinpath(*WORLD_DIRECTOR_REL_PATH)
        wd_lock = Path(str(wd_file) + ".lock")
        for sub_cand in (root_cand / "world", wd_file, wd_lock):
            if _is_symlink_or_reparse(sub_cand) or not _is_within_realpath(root_cand, sub_cand):
                return _fail_closed_world_director_sheet(now_dt, reason_code="UNSAFE_SYMLINK")

    if bool(barrier.get("fail_closed")):
        return _fail_closed_world_director_sheet(
            now_dt,
            reason_code=str(barrier.get("integrity_code") or "FORGET_BARRIER_FAIL_CLOSED"),
        )

    def _filter_wd_beats(raw_beats: Any) -> list[dict[str, Any]]:
        if not isinstance(raw_beats, list):
            return []
        kept: list[dict[str, Any]] = []
        for beat in raw_beats:
            if not isinstance(beat, Mapping):
                continue
            if beat.get("shared") is False or beat.get("is_private") is True or beat.get("private") is True:
                continue
            if _is_desire_witness_row_blocked(beat, barrier):
                continue
            kept.append(copy.deepcopy(dict(beat)))
        return kept

    wd_mod = _load_world_director_module()
    if wd_mod is not None and hasattr(wd_mod, "read_daily_world_sheet_zero_write"):
        try:
            sheet = wd_mod.read_daily_world_sheet_zero_write(active_root, now_iso=_format_iso(now_dt))
            if isinstance(sheet, Mapping):
                out = copy.deepcopy(dict(sheet))
                out["zero_write"] = True
                out["llm_calls"] = 0
                if isinstance(out.get("desire_beats"), list):
                    out["desire_beats"] = _filter_wd_beats(out["desire_beats"])
                dr = out.get("desire_reactive")
                if isinstance(dr, dict):
                    if isinstance(dr.get("beats"), list):
                        dr["beats"] = _filter_wd_beats(dr["beats"])
                        dr["beat_count"] = len(dr["beats"])
                    if isinstance(dr.get("vetoed_beats"), list):
                        dr["vetoed_beats"] = _filter_wd_beats(dr["vetoed_beats"])
                ds = out.get("daily_sheet")
                if isinstance(ds, dict):
                    for lkey in ("chalkboard_lines", "planned_errands"):
                        if isinstance(ds.get(lkey), list):
                            ds[lkey] = _rlf.filter_collection_by_barrier(ds[lkey], barrier)
                    if isinstance(ds.get("desire_beats"), list):
                        ds["desire_beats"] = _filter_wd_beats(ds["desire_beats"])
                return out
        except Exception:
            pass

    wd_path = active_root.joinpath(*WORLD_DIRECTOR_REL_PATH)
    raw_wd = _read_json_safe(wd_path)
    knob = "offline_zero"
    state_exists = False
    chalk_lines: list[Any] = []
    errands: list[Any] = []
    fallback_cn = "今日海带豆腐汤 · 220"
    if isinstance(raw_wd, Mapping):
        state_exists = True
        cand_knob = str(raw_wd.get("smoke_knob") or "offline_zero").strip()
        if cand_knob in SMOKE_KNOB_TIERS:
            knob = cand_knob
        raw_ds = raw_wd.get("daily_sheet")
        if isinstance(raw_ds, Mapping):
            if isinstance(raw_ds.get("chalkboard_lines"), list):
                chalk_lines = _rlf.filter_collection_by_barrier(list(raw_ds["chalkboard_lines"]), barrier)
            if isinstance(raw_ds.get("planned_errands"), list):
                errands = _rlf.filter_collection_by_barrier(list(raw_ds["planned_errands"]), barrier)
            if isinstance(raw_ds.get("local_3part_fallback_cn"), str):
                clean_fb = _strip_emojis_and_ctrl(raw_ds["local_3part_fallback_cn"], 80)
                if clean_fb and not _contains_meat_or_seafood(clean_fb):
                    fallback_cn = clean_fb

    return {
        "schema_version": WORLD_DIRECTOR_SCHEMA,
        "state_exists": state_exists,
        "zero_write": True,
        "llm_calls": 0,
        "barrier_fail_closed": False,
        "smoke_knob": knob,
        "calm_gate": {
            "quiet_days_in_7d": 3,
            "is_quiet_day": False,
            "rare_spectacle_cooldown_remaining_days": 0,
        },
        "weather_veto": {
            "active": False,
            "blocked_outdoor_kinds": [],
        },
        "daily_budget": {
            "light_ink_cap": 5,
            "light_ink_used": 0,
            "light_ink_remaining": 5,
            "daily_events_cap": 2,
            "daily_events_planned": len(errands),
        },
        "daily_sheet": {
            "local_date": now_dt.strftime("%Y-%m-%d"),
            "weather": "clear",
            "chalkboard_lines": chalk_lines,
            "planned_errands": errands,
            "local_3part_fallback_cn": fallback_cn,
        },
        "lived_echo_fuel": {},
    }


def _contains_forbidden_pronouns(text: str) -> bool:
    if not text:
        return False
    return any(tok in text for tok in _FORBIDDEN_PRONOUN_TOKENS)


def _assert_no_forbidden_pronouns(text: str, *, field_name: str) -> None:
    if _contains_forbidden_pronouns(text):
        raise V05LivingTownError(
            400,
            "INVALID_FIELDS",
            f"{field_name} must use neutral wording (TA/对方/店主/熟人)",
        )


def _validate_plant_and_pronoun_safe_text(
    value: Any,
    *,
    field_name: str,
    max_len: int = 96,
    default_text: str = "",
    required: bool = False,
) -> str:
    if value is None or (isinstance(value, str) and not value.strip()):
        if required:
            raise V05LivingTownError(400, "INVALID_FIELDS", f"{field_name} is required")
        return default_text
    if not isinstance(value, str):
        raise V05LivingTownError(400, "INVALID_FIELDS", f"{field_name} must be a string")
    cleaned = "".join(
        ch
        for ch in value
        if unicodedata.category(ch) != "So" and not unicodedata.category(ch).startswith("C")
    ).strip()
    if not cleaned:
        if required:
            raise V05LivingTownError(400, "INVALID_FIELDS", f"{field_name} is required")
        return default_text
    if len(cleaned) > max_len:
        raise V05LivingTownError(
            400,
            "INVALID_FIELDS",
            f"{field_name} must be at most {max_len} characters",
        )
    if _contains_meat_or_seafood(cleaned):
        raise V05LivingTownError(400, "NON_VEGETARIAN_CONTENT", f"{field_name} contains non-vegetarian terms")
    _assert_no_forbidden_pronouns(cleaned, field_name=field_name)
    return cleaned


def _has_blocked_provenance_refs(row: Mapping[str, Any], barrier: Mapping[str, Any]) -> bool:
    for list_key in ("source_refs", "provenance_refs", "origin_refs", "source_ids"):
        refs = row.get(list_key)
        if not isinstance(refs, Sequence) or isinstance(refs, (str, bytes)):
            continue
        for ref in refs:
            if isinstance(ref, str) and ref.strip() and _rlf.is_entity_forget_blocked(ref.strip(), barrier):
                return True
            if isinstance(ref, (list, tuple)):
                for part in ref:
                    if isinstance(part, str) and part.strip() and _rlf.is_entity_forget_blocked(part.strip(), barrier):
                        return True
    return False


def _is_grove_visit_blocked(row: Any, barrier: Mapping[str, Any]) -> bool:
    if barrier.get("fail_closed"):
        return True
    if _rlf.is_entity_forget_blocked(row, barrier):
        return True
    if isinstance(row, Mapping):
        if _has_blocked_provenance_refs(row, barrier):
            return True
        for key in (
            "witness_id",
            "desire_id",
            "season_id",
            "visit_id",
            "regular_id",
            "keeper_regular_id",
            "note_cn",
            "carried_kind",
        ):
            val = row.get(key)
            if isinstance(val, str) and val.strip() and _rlf.is_entity_forget_blocked(val.strip(), barrier):
                return True
    return False


def _filter_grove_visits_by_barrier(
    rows: Any,
    barrier: Mapping[str, Any],
    *,
    include_private_nook: bool = False,
) -> list[dict[str, Any]]:
    if barrier.get("fail_closed") or not isinstance(rows, Sequence) or isinstance(rows, (str, bytes)):
        return []
    out: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        if _is_grove_visit_blocked(row, barrier):
            continue
        vcopy = copy.deepcopy(dict(row))
        if (
            not include_private_nook
            and str(vcopy.get("territory_mode") or "") == "private_nook"
            and vcopy.get("shared") is False
        ):
            vcopy["note_cn"] = "老树空坪一处安静留白驻足。"
        out.append(vcopy)
    return out


def _is_desire_witness_row_blocked(row: Mapping[str, Any], barrier: Mapping[str, Any]) -> bool:
    if barrier.get("fail_closed"):
        return True
    if _rlf.is_entity_forget_blocked(row, barrier):
        return True
    if _has_blocked_provenance_refs(row, barrier):
        return True
    for key in (
        "beat_id",
        "challenge_id",
        "witness_id",
        "milestone_id",
        "desire_id",
        "season_id",
        "regular_id",
        "keeper_regular_id",
        "keeper_id",
        "keeper_name_cn",
        "reserved_item_title_cn",
        "spot_id",
        "temptation_id",
        "item_name_cn",
        "cue_cn",
        "note_cn",
        "milestone_title_cn",
        "book_id",
        "swap_item_ref",
        "eleventh_hour_twist_cn",
        "resolution_note_cn",
    ):
        val = row.get(key)
        if isinstance(val, str) and val.strip() and _rlf.is_entity_forget_blocked(val.strip(), barrier):
            return True
    return False


def _project_desire_witnesses_zero_write(
    state: Mapping[str, Any],
    ctx: Mapping[str, Any],
    *,
    state_exists: bool,
    barrier: Mapping[str, Any],
    keeper_obsessions: Sequence[Mapping[str, Any]],
    include_private_nook: bool = False,
) -> dict[str, Any]:
    if barrier.get("fail_closed"):
        return {
            "barrier_fail_closed": True,
            "keeper_challenges": [],
            "street_temptations": [],
            "secret_grove_witnesses": [],
            "plaza_milestones": [],
            "keeper_obsession_links": [],
            "street_temptation_catalog": [],
            "unlocked_keeper_ids": [],
            "temptation_count": 0,
            "secret_grove_witness_count": 0,
            "plaza_milestone_count": 0,
            "latest_plaza_milestone": None,
        }

    dw = state.get("desire_witnesses") if isinstance(state.get("desire_witnesses"), Mapping) else {}
    regulars_map = state.get("regulars") if isinstance(state.get("regulars"), Mapping) else {}

    def _filter_rows(raw_rows: Any) -> list[dict[str, Any]]:
        if not isinstance(raw_rows, list):
            return []
        out_rows: list[dict[str, Any]] = []
        for entry in raw_rows:
            if not isinstance(entry, Mapping):
                continue
            if _is_desire_witness_row_blocked(entry, barrier):
                continue
            out_rows.append(copy.deepcopy(dict(entry)))
        return out_rows

    keeper_challenges = _filter_rows(dw.get("keeper_challenges"))
    street_temptations = _filter_rows(dw.get("street_temptations"))
    secret_grove_rows = _filter_rows(dw.get("secret_grove_witnesses"))
    for srow in secret_grove_rows:
        if (
            not include_private_nook
            and str(srow.get("territory_mode") or "") == "private_nook"
            and not bool(srow.get("shared"))
        ):
            srow["note_cn"] = ""
            srow["private_redacted"] = True
        else:
            srow["private_redacted"] = False
    plaza_milestones = _filter_rows(dw.get("plaza_milestones"))

    challenge_counts: dict[str, int] = {}
    for crow in keeper_challenges:
        rk = str(crow.get("regular_id") or "")
        if rk:
            challenge_counts[rk] = challenge_counts.get(rk, 0) + 1

    keeper_links: list[dict[str, Any]] = []
    unlocked_keeper_ids: list[str] = []
    for krow in keeper_obsessions:
        if not isinstance(krow, Mapping):
            continue
        rid = str(krow.get("keeper_regular_id") or krow.get("regular_id") or "")
        saved_r = regulars_map.get(rid) if isinstance(regulars_map.get(rid), Mapping) else {}
        unlocked = bool(saved_r.get("keeper_obsession_unlocked", False))
        clue_found = bool(saved_r.get("keeper_obsession_clue_found", False))
        if unlocked and rid and not _rlf.is_entity_forget_blocked(rid, barrier):
            unlocked_keeper_ids.append(rid)
        link = copy.deepcopy(dict(krow))
        link["obsession_unlocked"] = unlocked
        link["unlocked_at"] = saved_r.get("keeper_obsession_unlocked_at") if unlocked else None
        link["clue_found"] = clue_found
        link["challenge_count"] = challenge_counts.get(rid, 0)
        keeper_links.append(link)

    theme = str(ctx.get("theme") or "coastal")
    catalog_out: list[dict[str, Any]] = []
    for tpl in PLANT_BASED_STREET_TEMPTATIONS:
        if _is_desire_witness_row_blocked(tpl, barrier):
            continue
        c_row = copy.deepcopy(dict(tpl))
        c_row["spot_name_cn"] = _spot_name_cn(theme, str(tpl["spot_id"]))
        catalog_out.append(c_row)

    return {
        "barrier_fail_closed": False,
        "keeper_challenges": keeper_challenges,
        "street_temptations": street_temptations,
        "secret_grove_witnesses": secret_grove_rows,
        "plaza_milestones": plaza_milestones,
        "keeper_obsession_links": keeper_links,
        "street_temptation_catalog": catalog_out,
        "unlocked_keeper_ids": unlocked_keeper_ids,
        "temptation_count": len(street_temptations),
        "secret_grove_witness_count": len(secret_grove_rows),
        "plaza_milestone_count": len(plaza_milestones),
        "latest_plaza_milestone": copy.deepcopy(plaza_milestones[-1]) if plaza_milestones else None,
    }


def _fail_closed_living_town_snapshot(
    now_dt: datetime,
    *,
    reason_code: str,
) -> dict[str, Any]:
    pulse = season_pulse.project_season_solar_pulse(
        now_iso=now_dt,
        explicit_season=None,
        weather="clear",
    )
    season = str(pulse["season"])
    safe_bylaws = _resolve_local_bylaws_blueprint("coastal_default", "coastal", None)
    safe_ctx: dict[str, Any] = {
        "world_state_found": False,
        "theme": "coastal",
        "seed_key": "coastal_default",
        "local_bylaws": safe_bylaws,
        "fog_streak_days": 0,
        "facing_direction": "",
        "last_rare_spectacle_date": None,
        "weather": "clear",
        "ground_state": "dry",
        "season": season,
        "season_solar": pulse,
        "month": int(now_dt.month),
        "hour": int(now_dt.hour),
        "minute": int(now_dt.minute),
        "second": int(now_dt.second),
        "weekday": int(now_dt.weekday()),
        "date_str": now_dt.strftime("%Y-%m-%d"),
        "day_of_month": int(now_dt.day),
        "unix_seconds": float(now_dt.timestamp()),
        "ta_location_id": "home",
        "days_lived": 0,
        "yesterday_gale": False,
        "rainy_streak_days": 0,
        "explicit_low_tide": False,
        "rain_cleared_at": None,
        "minutes_since_rain_cleared": None,
        "missed_morning_market": False,
        "external_sleeping": False,
        "explicit_sleeping": None,
        "external_resting": False,
        "external_sick": False,
        "external_refusal_lock": False,
        "external_solo_walk_lock": False,
        "external_route_origin": None,
        "external_route_target": None,
        "external_progress_ratio": None,
    }
    base_state = _default_state(safe_ctx)
    base_state["drifting_bookbox"] = []
    base_state["bulletin_followups"] = []
    safe_pulse = copy.deepcopy(pulse)
    if isinstance(safe_pulse.get("regular_seasonal_tweaks"), dict):
        safe_pulse["regular_seasonal_tweaks"] = {}
    lunar = fabric.compute_offline_lunar_phase(safe_ctx["unix_seconds"], weather="clear")
    strata = _project_ground_strata(base_state, safe_ctx)
    elevation_map, overlook_sightlines = _build_elevation_map_and_sightlines(base_state, safe_ctx, strata, lunar)
    overlook_sightlines["visible_landmarks"] = []
    ferry_and_lamps = _project_ferry_and_lamps_zero_write(base_state, safe_ctx)
    town_bylaws = _project_town_bylaws_zero_write(base_state, safe_ctx)
    fail_barrier = {"fail_closed": True}
    station_stamp = _project_station_stamp_zero_write(base_state, now_dt, barrier=fail_barrier)
    photobooth_strips = _project_photobooth_strips_zero_write(base_state, now_dt, barrier=fail_barrier)
    regular_movements = _project_regular_movements_zero_write(base_state, safe_ctx, barrier=fail_barrier)
    third_spaces = _project_third_spaces(
        base_state,
        safe_ctx,
        overlook_sightlines,
        strata,
        lunar,
        ferry_timetable=ferry_and_lamps["ferry_timetable"],
        station_stamp=station_stamp,
        photobooth_strips=photobooth_strips,
    )
    alley_kitten = _resolve_kitten_view(base_state, 0, "coastal")
    alley_kitten["last_seen_note"] = ""
    partner_presence = _resolve_partner_presence(base_state, safe_ctx, barrier=fail_barrier)
    partner_presence["companion_note"] = ""
    ta_presence = _resolve_ta_presence(base_state, safe_ctx)
    ta_presence["companion_note"] = ""
    stereo_layers = _project_stereo_layers_zero_write(base_state, safe_ctx, strata, now_dt)
    stereo_layers["barrier_fail_closed"] = True
    overlook_sightlines["sea_of_clouds_visible"] = False
    town_moments = _project_town_moments_zero_write(
        base_state,
        safe_ctx,
        strata,
        stereo_layers,
        now_dt,
        barrier=fail_barrier,
    )
    return {
        "schema_version": STATE_SCHEMA,
        "state_exists": False,
        "revision": 0,
        "observed_at": _format_iso(now_dt),
        "barrier_fail_closed": True,
        "forget_barrier_fail_closed": True,
        "reason_code": reason_code,
        "world_context": {
            "theme": "coastal",
            "weather": "clear",
            "season": season,
            "hour": safe_ctx["hour"],
            "date": safe_ctx["date_str"],
            "days_lived": 0,
            "facing_direction": "",
            "world_state_found": False,
        },
        "season_solar": safe_pulse,
        "town_bylaws": town_bylaws,
        "ferry_and_lamps": ferry_and_lamps,
        "world_director": _fail_closed_world_director_sheet(now_dt, reason_code=reason_code),
        "elevation_map": elevation_map,
        "overlook_sightlines": overlook_sightlines,
        "stereo_layers": stereo_layers,
        "town_moments": town_moments,
        "ground_strata": strata,
        "alley_kitten": alley_kitten,
        "rare_spectacle": None,
        "third_spaces": third_spaces,
        "station_stamp": station_stamp,
        "photobooth_strips": photobooth_strips,
        "regulars": [],
        "regular_movements": regular_movements,
        "keeper_obsessions": [],
        "chalkboard_crossed_out": "",
        "rainy_half_price_bag_available": False,
        "chalkboard_and_favors": {
            "diner_special": "",
            "seasonal_special_cn": "",
            "solar_term_name_cn": "",
            "chalkboard_crossed_out": "",
            "bakery_extra": "",
            "milk_packaging": "玻璃瓶装鲜奶",
            "milk_price_jpy": 150,
            "bottles_returned_this_week": 0,
            "rainy_streak_days": 0,
            "yesterday_gale": False,
            "rainy_half_price_bag_available": False,
            "surplus_bag_already_claimed_today": False,
            "surplus_bag_claim_count": 0,
            "surplus_bag_note_cn": "",
            "active_courtesies": [],
            "recent_favors": [],
            "keeper_obsessions": [],
        },
        "partner_presence": partner_presence,
        "ta_presence": ta_presence,
        "umbrella_reunion": copy.deepcopy(base_state["last_umbrella_reunion"]),
        "sound_scent_map": [],
        "drifting_bookbox": [],
        "bulletin_followups": [],
        "desire_witnesses": _project_desire_witnesses_zero_write(
            base_state,
            safe_ctx,
            state_exists=False,
            barrier=fail_barrier,
            keeper_obsessions=(),
            include_private_nook=False,
        ),
        "llm_calls": 0,
        "zero_write": True,
    }


def read_living_town_snapshot(
    day_root: Path | str,
    *,
    now_iso: Optional[str] = None,
    facing_direction: Optional[str] = None,
    sleeping: Optional[bool] = None,
    include_private_nook: bool = False,
) -> dict[str, Any]:
    """100% zero-write read projection of the 0.5 Living Town state."""
    raw_root = Path(day_root)
    now_dt = _parse_now(now_iso)
    try:
        resolved_root = _instance_paths.resolve_instance_paths(raw_root).day_root
    except Exception:
        resolved_root = raw_root

    if _has_symlink_in_town_paths(raw_root, resolved_root):
        return _fail_closed_living_town_snapshot(now_dt, reason_code="UNSAFE_SYMLINK")

    barrier = _load_town_forget_barrier_readonly(raw_root, resolved_root)
    if bool(barrier.get("fail_closed")):
        return _fail_closed_living_town_snapshot(
            now_dt,
            reason_code=str(barrier.get("integrity_code") or "FORGET_BARRIER_FAIL_CLOSED"),
        )

    active_root = raw_root if _state_path(raw_root).is_file() else resolved_root
    ctx = _extract_world_context_zero_write(
        active_root,
        now_dt,
        facing_direction=facing_direction,
        sleeping=sleeping,
    )
    state, state_exists = _load_state_zero_write(active_root, ctx)

    lunar = fabric.compute_offline_lunar_phase(ctx["unix_seconds"], weather=str(ctx["weather"]))
    strata = _project_ground_strata(state, ctx)
    if isinstance(strata.get("grove_visits"), list):
        strata["grove_visits"] = _filter_grove_visits_by_barrier(
            strata["grove_visits"],
            barrier,
            include_private_nook=bool(include_private_nook),
        )
        strata["grove_visit_count"] = len(strata["grove_visits"])
    elevation_map, overlook_sightlines = _build_elevation_map_and_sightlines(state, ctx, strata, lunar)
    if isinstance(elevation_map.get("discovered_shortcuts"), list):
        elevation_map["discovered_shortcuts"] = _rlf.filter_collection_by_barrier(
            elevation_map["discovered_shortcuts"], barrier
        )
    if isinstance(elevation_map.get("world_topology_places"), list):
        elevation_map["world_topology_places"] = _rlf.filter_collection_by_barrier(
            elevation_map["world_topology_places"], barrier
        )
    if isinstance(elevation_map.get("spots"), list):
        for spot_row in elevation_map["spots"]:
            if isinstance(spot_row, dict) and isinstance(spot_row.get("world_places"), list):
                spot_row["world_places"] = _rlf.filter_collection_by_barrier(
                    spot_row["world_places"], barrier
                )
    if isinstance(overlook_sightlines.get("visible_landmarks"), list):
        overlook_sightlines["visible_landmarks"] = _rlf.filter_collection_by_barrier(
            overlook_sightlines["visible_landmarks"], barrier
        )
    alley_kitten = _resolve_kitten_view(state, int(ctx["days_lived"]), str(ctx["theme"]))
    if _rlf.is_entity_forget_blocked(alley_kitten, barrier):
        alley_kitten["last_seen_note"] = ""
    eff_last_spec_date = state.get("last_rare_spectacle_date") or ctx.get("last_rare_spectacle_date")
    rare_spectacle = _compute_rare_spectacle(
        ctx,
        strata,
        lunar,
        last_rare_spectacle_date=eff_last_spec_date,
        facing_direction=ctx.get("facing_direction"),
    )
    if rare_spectacle is not None and _rlf.is_entity_forget_blocked(rare_spectacle, barrier):
        rare_spectacle = None
    ferry_and_lamps = _project_ferry_and_lamps_zero_write(state, ctx)
    town_bylaws = _project_town_bylaws_zero_write(state, ctx)
    world_director = _read_world_director_zero_write(
        raw_root,
        resolved_root,
        active_root,
        now_dt,
        barrier,
    )
    station_stamp = _project_station_stamp_zero_write(state, now_dt, barrier=barrier)
    photobooth_strips = _project_photobooth_strips_zero_write(state, now_dt, barrier=barrier)
    regular_movements = _project_regular_movements_zero_write(state, ctx, barrier=barrier)
    third_spaces = _project_third_spaces(
        state,
        ctx,
        overlook_sightlines,
        strata,
        lunar,
        ferry_timetable=ferry_and_lamps["ferry_timetable"],
        station_stamp=station_stamp,
        photobooth_strips=photobooth_strips,
    )
    if isinstance(third_spaces.get("recent_third_space_visits"), list):
        third_spaces["recent_third_space_visits"] = _rlf.filter_collection_by_barrier(
            third_spaces["recent_third_space_visits"], barrier
        )
    laund = third_spaces.get("coin_laundromat")
    if isinstance(laund, dict) and laund.get("last_pocket_find") is not None:
        if _rlf.is_entity_forget_blocked(laund["last_pocket_find"], barrier):
            laund["last_pocket_find"] = None

    regulars = _project_regulars_zero_write(
        state,
        ctx,
        strata=strata,
        barrier=barrier,
        world_director=world_director,
        regular_movements=regular_movements,
    )
    keeper_obsessions = _project_keeper_obsessions_zero_write(
        state,
        ctx,
        state_exists=state_exists,
        barrier=barrier,
    )
    chalkboard_and_favors = _project_chalkboard_and_favors(
        state,
        ctx,
        barrier=barrier,
        keeper_obsessions=keeper_obsessions,
    )
    partner_presence = _resolve_partner_presence(state, ctx, barrier=barrier)
    if _rlf.is_entity_forget_blocked(partner_presence, barrier):
        partner_presence["companion_note"] = ""
    ta_presence = _resolve_ta_presence(state, ctx)
    if _rlf.is_entity_forget_blocked(ta_presence, barrier):
        ta_presence["companion_note"] = ""
    public_memory = _project_public_memory_zero_write(
        state,
        ctx,
        barrier=barrier,
        observer_spot_id=str(ta_presence.get("location_id") or "home"),
    )
    umbrella_reunion = copy.deepcopy(state["last_umbrella_reunion"])
    if _rlf.is_entity_forget_blocked(umbrella_reunion, barrier):
        umbrella_reunion["note_cn"] = ""
    sound_scent_map = _rlf.filter_collection_by_barrier(_project_sound_scent_map(ctx), barrier)
    drifting_bookbox = _rlf.filter_collection_by_barrier(copy.deepcopy(state["drifting_bookbox"]), barrier)
    bulletin_followups = _rlf.filter_collection_by_barrier(copy.deepcopy(state["bulletin_followups"]), barrier)
    stereo_layers = _project_stereo_layers_zero_write(state, ctx, strata, now_dt)
    overlook_sightlines["sea_of_clouds_visible"] = bool(stereo_layers["sea_of_clouds_visible"])
    town_moments = _project_town_moments_zero_write(
        state,
        ctx,
        strata,
        stereo_layers,
        now_dt,
        barrier=barrier,
    )

    season_solar_out = copy.deepcopy(ctx["season_solar"])
    if isinstance(season_solar_out, dict) and isinstance(season_solar_out.get("regular_seasonal_tweaks"), dict):
        season_solar_out["regular_seasonal_tweaks"] = {
            str(rk): rv
            for rk, rv in season_solar_out["regular_seasonal_tweaks"].items()
            if not _rlf.is_entity_forget_blocked(str(rk), barrier)
            and not _rlf.is_entity_forget_blocked(str(rv or ""), barrier)
        }

    desire_witnesses = _project_desire_witnesses_zero_write(
        state,
        ctx,
        state_exists=state_exists,
        barrier=barrier,
        keeper_obsessions=keeper_obsessions,
        include_private_nook=bool(include_private_nook),
    )

    return {
        "schema_version": STATE_SCHEMA,
        "state_exists": state_exists,
        "revision": int(state.get("revision", 0)),
        "observed_at": _format_iso(now_dt),
        "barrier_fail_closed": False,
        "forget_barrier_fail_closed": False,
        "world_context": {
            "theme": ctx["theme"],
            "world_name_cn": str(ctx.get("world_name_cn") or ""),
            "topology_place_count": len(elevation_map.get("world_topology_places") or []),
            "weather": ctx["weather"],
            "season": ctx["season"],
            "hour": ctx["hour"],
            "date": ctx["date_str"],
            "days_lived": ctx["days_lived"],
            "facing_direction": ctx["facing_direction"],
            "world_state_found": ctx["world_state_found"],
        },
        "season_solar": season_solar_out,
        "town_bylaws": town_bylaws,
        "ferry_and_lamps": ferry_and_lamps,
        "world_director": world_director,
        "elevation_map": elevation_map,
        "overlook_sightlines": overlook_sightlines,
        "stereo_layers": stereo_layers,
        "town_moments": town_moments,
        "ground_strata": strata,
        "alley_kitten": alley_kitten,
        "rare_spectacle": rare_spectacle,
        "third_spaces": third_spaces,
        "station_stamp": station_stamp,
        "photobooth_strips": photobooth_strips,
        "regulars": regulars,
        "regular_movements": regular_movements,
        "keeper_obsessions": keeper_obsessions,
        "chalkboard_crossed_out": str(chalkboard_and_favors["chalkboard_crossed_out"]),
        "rainy_half_price_bag_available": bool(chalkboard_and_favors["rainy_half_price_bag_available"]),
        "chalkboard_and_favors": chalkboard_and_favors,
        "partner_presence": partner_presence,
        "ta_presence": ta_presence,
        "umbrella_reunion": umbrella_reunion,
        "sound_scent_map": sound_scent_map if isinstance(sound_scent_map, list) else [],
        "drifting_bookbox": drifting_bookbox if isinstance(drifting_bookbox, list) else [],
        "bulletin_followups": bulletin_followups if isinstance(bulletin_followups, list) else [],
        "public_memory": public_memory,
        "desire_witnesses": desire_witnesses,
        "llm_calls": 0,
        "zero_write": True,
    }


def check_keeper_courtesy_or_swap_zero_write(
    day_root: Optional[Path | str],
    regular_id: str,
    *,
    unlock_via: str = "cash",
    swap_item_ref: str = "",
    expected_swap_refs: Optional[Sequence[str]] = None,
) -> dict[str, Any]:
    """Zero-write gate checking whether a keeper's self-reserved item unlocks via swap or close_regular."""
    rid = _strip_emojis_and_ctrl(str(regular_id or ""), 64)
    via = _strip_emojis_and_ctrl(str(unlock_via or "cash"), 48).lower() or "cash"
    swap_ref = _strip_emojis_and_ctrl(str(swap_item_ref or ""), 96)
    base_obs = _sanitize_keeper_obsession_dict(rid) if rid else None
    swap_want_cn = str(base_obs.get("swap_want_cn") or "") if isinstance(base_obs, Mapping) else ""
    display_cn = (
        f"{KEEPER_SELF_RESERVED_DISPLAY_CN}（可凭「{swap_want_cn}」以物易物或熟客相让）"
        if swap_want_cn
        else KEEPER_SELF_RESERVED_DISPLAY_CN
    )

    barrier: dict[str, Any] = {}
    state_exists = False
    saved_reg: Mapping[str, Any] = {}
    resolved_tier = "nodding"

    if day_root is not None and str(day_root).strip():
        raw_root = Path(str(day_root))
        try:
            resolved_root = _instance_paths.resolve_instance_paths(raw_root).day_root
        except Exception:
            resolved_root = raw_root

        if _has_symlink_in_town_paths(raw_root, resolved_root):
            return {
                "ok": False,
                "allowed": False,
                "status_code": 409,
                "reason_code": KEEPER_SELF_RESERVED_CODE,
                "barrier_reason": "UNSAFE_SYMLINK",
                "barrier_fail_closed": True,
                "regular_id": rid,
                "unlock_via": via,
                "unlocked_by": None,
                "familiarity_tier": "none",
                "display_cn": display_cn,
                "zero_write": True,
                "llm_calls": 0,
            }

        barrier = _load_town_forget_barrier_readonly(raw_root, resolved_root)
        if bool(barrier.get("fail_closed")):
            return {
                "ok": False,
                "allowed": False,
                "status_code": 409,
                "reason_code": KEEPER_SELF_RESERVED_CODE,
                "barrier_reason": str(barrier.get("integrity_code") or "FORGET_BARRIER_FAIL_CLOSED"),
                "barrier_fail_closed": True,
                "regular_id": rid,
                "unlock_via": via,
                "unlocked_by": None,
                "familiarity_tier": "none",
                "display_cn": display_cn,
                "zero_write": True,
                "llm_calls": 0,
            }

        if (rid and _rlf.is_entity_forget_blocked(rid, barrier)) or (
            swap_ref and _rlf.is_entity_forget_blocked(swap_ref, barrier)
        ):
            return {
                "ok": False,
                "allowed": False,
                "status_code": 409,
                "reason_code": KEEPER_SELF_RESERVED_CODE,
                "forget_blocked": True,
                "barrier_fail_closed": False,
                "regular_id": rid,
                "unlock_via": via,
                "unlocked_by": None,
                "familiarity_tier": "none",
                "display_cn": display_cn,
                "zero_write": True,
                "llm_calls": 0,
            }

        active_root = raw_root if _state_path(raw_root).is_file() else resolved_root
        raw_doc = _read_json_safe(_state_path(active_root))
        if isinstance(raw_doc, Mapping):
            state_exists = True
            raw_regs = raw_doc.get("regulars")
            if isinstance(raw_regs, Mapping) and isinstance(raw_regs.get(rid), Mapping):
                saved_reg = raw_regs[rid]
            elif isinstance(raw_regs, list):
                for entry in raw_regs:
                    if isinstance(entry, Mapping) and str(entry.get("regular_id") or "") == rid:
                        saved_reg = entry
                        break
            if not saved_reg and isinstance(raw_doc.get("acquaintances"), list):
                for entry in raw_doc["acquaintances"]:
                    if isinstance(entry, Mapping) and str(entry.get("regular_id") or "") == rid:
                        saved_reg = entry
                        break
            if saved_reg:
                if _rlf.is_entity_forget_blocked(saved_reg, barrier):
                    return {
                        "ok": False,
                        "allowed": False,
                        "status_code": 409,
                        "reason_code": KEEPER_SELF_RESERVED_CODE,
                        "forget_blocked": True,
                        "barrier_fail_closed": False,
                        "regular_id": rid,
                        "unlock_via": via,
                        "unlocked_by": None,
                        "familiarity_tier": "none",
                        "display_cn": display_cn,
                        "zero_write": True,
                        "llm_calls": 0,
                    }
                resolved_tier = _resolve_regular_familiarity_tier(saved_reg)
                if isinstance(saved_reg.get("keeper_obsession"), Mapping):
                    base_obs = _sanitize_keeper_obsession_dict(rid, saved_reg["keeper_obsession"])

    allowed_swap_refs: list[str] = []
    if expected_swap_refs is not None:
        for r in expected_swap_refs:
            cr = _strip_emojis_and_ctrl(str(r or ""), 96)
            if cr and not _rlf.is_entity_forget_blocked(cr, barrier) and cr not in allowed_swap_refs:
                allowed_swap_refs.append(cr)
    if isinstance(base_obs, Mapping):
        if _is_keeper_obsession_forget_blocked(rid, base_obs, barrier):
            return {
                "ok": False,
                "allowed": False,
                "status_code": 409,
                "reason_code": KEEPER_SELF_RESERVED_CODE,
                "forget_blocked": True,
                "barrier_fail_closed": False,
                "regular_id": rid,
                "unlock_via": via,
                "unlocked_by": None,
                "familiarity_tier": resolved_tier,
                "display_cn": display_cn,
                "zero_write": True,
                "llm_calls": 0,
            }
        for r in (base_obs.get("swap_item_refs") or ()):
            cr = _strip_emojis_and_ctrl(str(r or ""), 96)
            if cr and not _rlf.is_entity_forget_blocked(cr, barrier) and cr not in allowed_swap_refs:
                allowed_swap_refs.append(cr)

    if via == "item_swap":
        if swap_ref and swap_ref in allowed_swap_refs:
            return {
                "ok": True,
                "allowed": True,
                "status_code": 200,
                "reason_code": "OK",
                "regular_id": rid,
                "unlock_via": "item_swap",
                "unlocked_by": "item_swap",
                "matched_swap_item_ref": swap_ref,
                "familiarity_tier": resolved_tier,
                "barrier_fail_closed": False,
                "display_cn": KEEPER_SELF_RESERVED_DISPLAY_CN,
                "zero_write": True,
                "llm_calls": 0,
            }
        return {
            "ok": False,
            "allowed": False,
            "status_code": 409,
            "reason_code": KEEPER_SELF_RESERVED_CODE,
            "regular_id": rid,
            "unlock_via": "item_swap",
            "unlocked_by": None,
            "familiarity_tier": resolved_tier,
            "barrier_fail_closed": False,
            "display_cn": display_cn,
            "zero_write": True,
            "llm_calls": 0,
        }

    if via == "close_regular_courtesy":
        if rid and state_exists and resolved_tier == "close_regular":
            return {
                "ok": True,
                "allowed": True,
                "status_code": 200,
                "reason_code": "OK",
                "regular_id": rid,
                "unlock_via": "close_regular_courtesy",
                "unlocked_by": "close_regular_courtesy",
                "familiarity_tier": "close_regular",
                "barrier_fail_closed": False,
                "display_cn": KEEPER_SELF_RESERVED_DISPLAY_CN,
                "zero_write": True,
                "llm_calls": 0,
            }
        return {
            "ok": False,
            "allowed": False,
            "status_code": 409,
            "reason_code": KEEPER_SELF_RESERVED_CODE,
            "regular_id": rid,
            "unlock_via": "close_regular_courtesy",
            "unlocked_by": None,
            "familiarity_tier": resolved_tier,
            "barrier_fail_closed": False,
            "display_cn": display_cn,
            "zero_write": True,
            "llm_calls": 0,
        }

    return {
        "ok": False,
        "allowed": False,
        "status_code": 409,
        "reason_code": KEEPER_SELF_RESERVED_CODE,
        "regular_id": rid,
        "unlock_via": via,
        "unlocked_by": None,
        "familiarity_tier": resolved_tier,
        "barrier_fail_closed": False,
        "display_cn": display_cn,
        "zero_write": True,
        "llm_calls": 0,
    }


_REGULAR_NON_MONETARY_PRIVILEGES: dict[str, tuple[str, ...]] = {
    "auntie_lin": (
        "面包铺后门留一只刚出炉的盐卷",
        "雨夜七点后顺手替熟脸留一份余粮面包袋",
    ),
    "uncle_zhou": (
        "48h柜台留好书与要找的旧画册",
        "免费修旧台灯线扣或开胶书脊",
    ),
    "student_chen": (
        "烘衣房暖风口旁留一只干爽折叠凳",
        "顺手帮忙免费修旧台灯松动的底座",
    ),
    "feeder_su": (
        "顺路帮忙留意巷口橘猫常晒太阳的墙头",
        "落雨前顺手提醒收起檐边晾物",
    ),
    "keeper_he": (
        "雨夜热姜汤在渡口茶亭小炉温着",
        "起风天提前捎话告知末班渡船时刻",
    ),
}

_THIRD_SPACE_WEATHER_HINTS: dict[str, dict[str, str]] = {
    "coin_laundromat": {
        "rain": "落雨湿冷时适合顺路烘衣暖手",
        "snow": "落雪天滚筒暖风把屋角烘得暖融融",
        "mist": "薄雾微潮时玻璃门里干爽暖和",
        "clear": "全天暖灯亮着，不用消费也能歇脚",
    },
    "hillside_overlook": {
        "rain": "雨雾遮住远景，石阶湿滑宜缓行",
        "snow": "雪后坡顶风急但屋脊雪色清亮",
        "mist": "薄雾漫过半坡，隐约露出几片屋脊",
        "clear": "晴日视野通透，免费望远镜能望见渡口与街角",
    },
    "river_pier": {
        "rain": "细雨敲打木亭檐角，长椅退入内侧可听水避雨",
        "snow": "寒水风凉，木亭内侧可避风歇脚",
        "mist": "水岸薄雾轻拢，渡船汽笛隔雾传来",
        "clear": "水岸风平，靠岸长椅适合吹风看水波",
    },
    "blank_grove": {
        "rain": "树冠漏下零星雨滴，石阶微湿宜短暂停驻",
        "snow": "老树枝头覆雪，留白空坪格外安静",
        "mist": "林间雾气微润，落叶软软铺在脚边",
        "clear": "老树浓荫透气，随时能安安静静坐一会儿",
    },
}

_NEIGHBOR_NAME_CUES: tuple[tuple[str, str], ...] = (
    ("林姨", "拐角面包铺林姨"),
    ("周叔", "旧书铺周叔"),
    ("老周", "旧书铺周叔"),
    ("小陈", "夜班烘衣房小陈"),
    ("苏姐", "巷口苏姐"),
    ("何叔", "渡口何叔"),
)


def _infer_hearsay_source_cn(raw_source: Any, text_body: str, author_side: str) -> str:
    if isinstance(raw_source, str) and raw_source.strip():
        cleaned_src = _strip_emojis_and_ctrl(raw_source, 24)
        if cleaned_src:
            return cleaned_src
    for cue, canonical_name in _NEIGHBOR_NAME_CUES:
        if cue in text_body:
            return canonical_name
    if author_side == "partner":
        return "同行伴侣"
    return "布告栏街坊"


def _format_hearsay_text_cn(source_cn: str, raw_body: str) -> str:
    clean_body = _strip_emojis_and_ctrl(raw_body, 140)
    if not clean_body:
        return ""
    if clean_body.startswith("听") and ("说的：" in clean_body[:24] or "说：" in clean_body[:24]):
        if "说的：" in clean_body[:24]:
            return clean_body
        head, _, rest = clean_body.partition("说：")
        return f"{head}说的：{rest}"[:160]
    return f"听{source_cn}说的：{clean_body}"[:160]


def _has_symlink_in_town_paths(raw_root: Path, canonical_root: Path) -> bool:
    roots: list[Path] = [raw_root]
    if canonical_root != raw_root:
        roots.append(canonical_root)
    for root in roots:
        if _is_symlink_or_reparse(root):
            return True
        st_file = _state_path(root)
        wd_file = root.joinpath(*WORLD_DIRECTOR_REL_PATH)
        sub_candidates = (
            root / "world",
            st_file,
            Path(str(st_file) + ".lock"),
            wd_file,
            Path(str(wd_file) + ".lock"),
            root / "life",
            root / "life" / "v09_daily_living_state.json",
            root / "life" / "v06_desire_mainline.json",
            root / "governance",
            root / "governance" / "v02_representation_lease_forget_state.json",
        )
        for cand in sub_candidates:
            if _is_symlink_or_reparse(cand) or not _is_within_realpath(root, cand):
                return True
    return False


def read_third_spaces_and_acquaintances_zero_write(
    day_root: Path | str,
    *,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """100% zero-write read projection for third spaces, non-monetary acquaintances & hearsay."""
    raw_root = Path(day_root)
    now_dt = _parse_now(now_iso)
    observed_str = _format_iso(now_dt)

    try:
        resolved_root = _instance_paths.resolve_instance_paths(raw_root).day_root
    except Exception:
        resolved_root = raw_root

    if _has_symlink_in_town_paths(raw_root, resolved_root):
        return {
            "schema_version": STATE_SCHEMA,
            "ok": True,
            "zero_write": True,
            "state_exists": False,
            "barrier_fail_closed": True,
            "forget_barrier_fail_closed": True,
            "observed_at": observed_str,
            "weather": "clear",
            "theme": "coastal",
            "third_spaces": {},
            "acquaintances": [],
            "hearsay_notes": [],
            "llm_calls": 0,
        }

    barrier = _rlf.load_unified_forget_barrier_readonly(resolved_root)
    if bool(barrier.get("fail_closed")):
        return {
            "schema_version": STATE_SCHEMA,
            "ok": True,
            "zero_write": True,
            "state_exists": False,
            "barrier_fail_closed": True,
            "forget_barrier_fail_closed": True,
            "observed_at": observed_str,
            "weather": "clear",
            "theme": "coastal",
            "third_spaces": {},
            "acquaintances": [],
            "hearsay_notes": [],
            "llm_calls": 0,
        }

    active_root = raw_root if _state_path(raw_root).is_file() else resolved_root
    state_file = _state_path(active_root)
    raw_doc = _read_json_safe(state_file)
    if not isinstance(raw_doc, Mapping):
        return {
            "schema_version": STATE_SCHEMA,
            "ok": True,
            "zero_write": True,
            "state_exists": False,
            "barrier_fail_closed": False,
            "forget_barrier_fail_closed": False,
            "observed_at": observed_str,
            "weather": "clear",
            "theme": "coastal",
            "third_spaces": {},
            "acquaintances": [],
            "hearsay_notes": [],
            "llm_calls": 0,
        }

    ctx = _extract_world_context_zero_write(active_root, now_dt)
    state, _ = _load_state_zero_write(active_root, ctx)
    theme = str(ctx["theme"])
    weather = str(ctx["weather"])
    wb = _weather_bucket(weather)
    severe_weather = weather in ("sea_gale", "thunder_blackout")

    # 1. Project third_spaces
    raw_ts_block = raw_doc.get("third_spaces") if isinstance(raw_doc.get("third_spaces"), Mapping) else {}
    recent_visits = [
        v
        for v in (state.get("third_spaces", {}).get("recent_third_space_visits") or [])
        if isinstance(v, Mapping)
        and not _rlf.is_entity_forget_blocked(v, barrier)
        and not _rlf.is_entity_forget_blocked(str(v.get("visit_id") or ""), barrier)
    ]
    grove_visits = [
        gv
        for gv in (state.get("ground_strata", {}).get("grove_visits") or [])
        if isinstance(gv, Mapping) and not _rlf.is_entity_forget_blocked(gv, barrier)
    ]
    spin_count = int(state.get("third_spaces", {}).get("laundromat_spin_count") or 0)

    third_spaces_out: dict[str, dict[str, Any]] = {}
    for sp_id in THIRD_SPACE_SPOT_IDS:
        if _rlf.is_entity_forget_blocked(sp_id, barrier):
            continue
        raw_sp = raw_ts_block.get(sp_id) if isinstance(raw_ts_block.get(sp_id), Mapping) else {}
        if isinstance(raw_sp, Mapping) and _rlf.is_entity_forget_blocked(raw_sp, barrier):
            continue

        sp_visits = [v for v in recent_visits if str(v.get("spot_id") or "") == sp_id]
        visit_dates: list[str] = []
        for v in sp_visits:
            v_at = str(v.get("visited_at") or v.get("date") or "").strip()
            if len(v_at) >= 10:
                visit_dates.append(v_at[:10])

        raw_traces = (
            raw_sp.get("visit_traces") or raw_sp.get("traces")
            if isinstance(raw_sp, Mapping)
            else None
        )
        raw_trace_count = 0
        if isinstance(raw_traces, list):
            for rt in raw_traces:
                if isinstance(rt, Mapping) and not _rlf.is_entity_forget_blocked(rt, barrier):
                    raw_trace_count += 1
                    rt_at = str(rt.get("date") or rt.get("visited_at") or "").strip()
                    if len(rt_at) >= 10:
                        visit_dates.append(rt_at[:10])

        explicit_count = 0
        if isinstance(raw_sp, Mapping):
            for ck in ("visit_count", "total_visits"):
                cv = raw_sp.get(ck)
                if isinstance(cv, int) and not isinstance(cv, bool) and cv > explicit_count:
                    explicit_count = cv
            raw_lvd = str(raw_sp.get("last_visit_date") or "").strip()
            if len(raw_lvd) >= 10:
                visit_dates.append(raw_lvd[:10])

        total_visits = max(len(sp_visits), raw_trace_count, explicit_count)
        if sp_id == "coin_laundromat":
            total_visits = max(total_visits, spin_count)
        elif sp_id == "blank_grove":
            total_visits = max(total_visits, len(grove_visits))
            for gv in grove_visits:
                gv_at = str(gv.get("visited_at") or "").strip()
                if len(gv_at) >= 10:
                    visit_dates.append(gv_at[:10])

        last_visit_date = max(visit_dates) if visit_dates else ""
        sp_name_cn = (
            _strip_emojis_and_ctrl(str(raw_sp.get("name_cn") or ""), 32)
            if isinstance(raw_sp, Mapping) and raw_sp.get("name_cn")
            else ""
        ) or _spot_name_cn(theme, sp_id)
        weather_hint_cn = _THIRD_SPACE_WEATHER_HINTS[sp_id][wb]
        open_now = True if sp_id == "coin_laundromat" else (not severe_weather)

        third_spaces_out[sp_id] = {
            "spot_id": sp_id,
            "name_cn": sp_name_cn,
            "visit_count": total_visits,
            "total_visits": total_visits,
            "last_visit_date": last_visit_date,
            "weather_hint_cn": weather_hint_cn,
            "weather": weather,
            "open_now": open_now,
        }

    # 2. Project acquaintances (non-monetary town privileges)
    raw_regs = raw_doc.get("regulars") if isinstance(raw_doc.get("regulars"), Mapping) else {}
    ranked_acqs: list[tuple[tuple[int, int, int], dict[str, Any]]] = []
    seen_reg_ids: set[str] = set()

    for idx, bp in enumerate(REGULAR_BLUEPRINTS):
        rid = str(bp["regular_id"])
        seen_reg_ids.add(rid)
        if _rlf.is_entity_forget_blocked(rid, barrier):
            continue
        saved = state["regulars"].get(rid, {})
        raw_saved = raw_regs.get(rid) if isinstance(raw_regs.get(rid), Mapping) else {}
        if _rlf.is_entity_forget_blocked(saved, barrier) or _rlf.is_entity_forget_blocked(raw_saved, barrier):
            continue

        favor_count = int(saved.get("favor_count") or 0)
        raw_fav_logs = (
            (raw_saved.get("favor_logs") or raw_saved.get("favors") or [])
            if isinstance(raw_saved, Mapping)
            else []
        )
        clean_fav_notes: list[str] = []
        if isinstance(raw_fav_logs, list):
            for fl in raw_fav_logs:
                if isinstance(fl, Mapping) and not _rlf.is_entity_forget_blocked(fl, barrier):
                    fn = _strip_emojis_and_ctrl(str(fl.get("note_cn") or fl.get("description_cn") or ""), 64)
                    if fn:
                        clean_fav_notes.append(fn)
                elif isinstance(fl, str) and not _rlf.is_entity_forget_blocked(fl, barrier):
                    fn = _strip_emojis_and_ctrl(fl, 64)
                    if fn:
                        clean_fav_notes.append(fn)
            favor_count = max(favor_count, len(clean_fav_notes))

        fam_notes = [
            str(n)
            for n in (saved.get("familiarity_notes") or [])
            if not _rlf.is_entity_forget_blocked(str(n), barrier)
        ]
        fam_band, _ = _qualitative_familiarity(favor_count)
        if favor_count == 0 and fam_notes:
            fam_band = "常打招呼"
        if isinstance(raw_saved, Mapping) and isinstance(raw_saved.get("familiarity_band"), str) and raw_saved["familiarity_band"].strip():
            fam_band = _strip_emojis_and_ctrl(raw_saved["familiarity_band"], 16) or fam_band

        priv_hints: list[str] = []

        def _push_hint(h_raw: Any) -> None:
            if not isinstance(h_raw, str) or not h_raw.strip():
                return
            if _rlf.is_entity_forget_blocked(h_raw, barrier):
                return
            cleaned_h = _strip_emojis_and_ctrl(h_raw, 64)
            if cleaned_h and cleaned_h not in priv_hints:
                priv_hints.append(cleaned_h)

        if isinstance(raw_saved, Mapping) and isinstance(raw_saved.get("privilege_hints_cn"), list):
            for h_item in raw_saved["privilege_hints_cn"]:
                _push_hint(h_item)
        _push_hint(saved.get("unlocked_courtesy_cn"))
        for fn in clean_fav_notes:
            _push_hint(fn)
        default_privs = _REGULAR_NON_MONETARY_PRIVILEGES.get(rid, ())
        if favor_count > 0 or fam_notes or saved.get("unlocked_courtesy_cn"):
            for dp in default_privs:
                _push_hint(dp)
        elif default_privs:
            _push_hint(default_privs[0])

        has_interaction = bool(favor_count > 0 or fam_notes or saved.get("unlocked_courtesy_cn") or saved.get("last_encounter_at"))
        name_cn = (
            _strip_emojis_and_ctrl(str(raw_saved.get("name_cn") or ""), 24)
            if isinstance(raw_saved, Mapping) and raw_saved.get("name_cn")
            else ""
        ) or str(bp["name_cn"])

        ranked_acqs.append((
            (0 if has_interaction else 1, -favor_count, idx),
            {
                "regular_id": rid,
                "name_cn": name_cn,
                "familiarity_band": fam_band,
                "favor_count": favor_count,
                "privilege_hints_cn": priv_hints[:4],
            },
        ))

    # Support any extra custom regular/acquaintance entries present in raw JSON
    extra_acq_sources: list[tuple[str, Mapping[str, Any]]] = []
    for extra_rid, extra_doc in raw_regs.items():
        if str(extra_rid) not in seen_reg_ids and isinstance(extra_doc, Mapping):
            extra_acq_sources.append((str(extra_rid), extra_doc))
    if isinstance(raw_doc.get("acquaintances"), list):
        for i_ex, ex_row in enumerate(raw_doc["acquaintances"]):
            if isinstance(ex_row, Mapping):
                ex_id = str(ex_row.get("regular_id") or f"extra_{i_ex}")
                if ex_id not in seen_reg_ids:
                    seen_reg_ids.add(ex_id)
                    extra_acq_sources.append((ex_id, ex_row))

    for ex_idx, (ex_id, ex_doc) in enumerate(extra_acq_sources):
        if _rlf.is_entity_forget_blocked(ex_id, barrier) or _rlf.is_entity_forget_blocked(ex_doc, barrier):
            continue
        ex_name = _strip_emojis_and_ctrl(str(ex_doc.get("name_cn") or ex_id), 24)
        ex_band = _strip_emojis_and_ctrl(str(ex_doc.get("familiarity_band") or "常打招呼"), 16) or "常打招呼"
        ex_hints: list[str] = []
        raw_ex_hints = ex_doc.get("privilege_hints_cn") or ex_doc.get("favor_logs") or ex_doc.get("favors") or []
        if isinstance(raw_ex_hints, list):
            for eh in raw_ex_hints:
                eh_str = (
                    str(eh.get("note_cn") or eh.get("description_cn") or "")
                    if isinstance(eh, Mapping)
                    else str(eh)
                )
                clean_eh = _strip_emojis_and_ctrl(eh_str, 64)
                if clean_eh and not _rlf.is_entity_forget_blocked(clean_eh, barrier) and clean_eh not in ex_hints:
                    ex_hints.append(clean_eh)
        ranked_acqs.append((
            (0 if ex_hints else 1, -len(ex_hints), 100 + ex_idx),
            {
                "regular_id": ex_id,
                "name_cn": ex_name,
                "familiarity_band": ex_band,
                "favor_count": len(ex_hints),
                "privilege_hints_cn": ex_hints[:4],
            },
        ))

    ranked_acqs.sort(key=lambda pair: pair[0])
    acquaintances_out = [row for _, row in ranked_acqs]

    # 3. Project hearsay_notes (secondhand rumors from bulletin board / gossip; never firsthand truth)
    hearsay_out: list[dict[str, Any]] = []
    seen_hearsay_texts: set[str] = set()

    def _append_hearsay(
        *,
        note_id: str,
        raw_source: Any,
        raw_body: str,
        author_side: str = "town",
        created_at: Optional[str] = None,
    ) -> None:
        source_cn = _infer_hearsay_source_cn(raw_source, raw_body, author_side)
        formatted = _format_hearsay_text_cn(source_cn, raw_body)
        if not formatted or formatted in seen_hearsay_texts:
            return
        seen_hearsay_texts.add(formatted)
        hearsay_out.append({
            "note_id": note_id,
            "reported": True,
            "verified": False,
            "epistemic_status": "hearsay_unverified",
            "hearsay_source_cn": source_cn,
            "text_cn": formatted,
            "created_at": created_at,
        })

    for raw_key in ("hearsay_notes", "chalkboard_hearsay", "gossip"):
        raw_list = raw_doc.get(raw_key)
        if isinstance(raw_list, list):
            for idx_h, h_item in enumerate(raw_list):
                if isinstance(h_item, Mapping):
                    if _rlf.is_entity_forget_blocked(h_item, barrier):
                        continue
                    hid = _strip_emojis_and_ctrl(str(h_item.get("note_id") or h_item.get("id") or f"{raw_key}_{idx_h}"), 48)
                    if hid and _rlf.is_entity_forget_blocked(hid, barrier):
                        continue
                    body_txt = str(h_item.get("text_cn") or h_item.get("note_cn") or h_item.get("rumor_cn") or "")
                    _append_hearsay(
                        note_id=hid or f"{raw_key}_{idx_h}",
                        raw_source=h_item.get("hearsay_source_cn") or h_item.get("source_cn") or h_item.get("speaker_cn"),
                        raw_body=body_txt,
                        author_side=str(h_item.get("author_side") or "town"),
                        created_at=str(h_item.get("created_at") or "") or None,
                    )
                elif isinstance(h_item, str) and not _rlf.is_entity_forget_blocked(h_item, barrier):
                    _append_hearsay(
                        note_id=f"{raw_key}_{idx_h}",
                        raw_source=None,
                        raw_body=h_item,
                    )

    for notice in state.get("bulletin_followups") or []:
        if not isinstance(notice, Mapping):
            continue
        nid = str(notice.get("notice_id") or "").strip()
        if _rlf.is_entity_forget_blocked(notice, barrier) or (nid and _rlf.is_entity_forget_blocked(nid, barrier)):
            continue
        n_title = _strip_emojis_and_ctrl(str(notice.get("title_cn") or ""), 48)
        for fu in notice.get("followups") or []:
            if not isinstance(fu, Mapping):
                continue
            fuid = str(fu.get("followup_id") or "").strip()
            if _rlf.is_entity_forget_blocked(fu, barrier) or (fuid and _rlf.is_entity_forget_blocked(fuid, barrier)):
                continue
            a_side = str(fu.get("author_side") or "town").strip().lower()
            if a_side == "subject":
                continue
            fu_body = _strip_emojis_and_ctrl(str(fu.get("followup_cn") or ""), 120)
            if not fu_body:
                continue
            combined_body = f"{n_title}，{fu_body}" if (n_title and n_title not in fu_body) else fu_body
            _append_hearsay(
                note_id=fuid or nid or "bulletin_hearsay",
                raw_source=fu.get("hearsay_source_cn") or notice.get("hearsay_source_cn"),
                raw_body=combined_body,
                author_side=a_side,
                created_at=str(fu.get("created_at") or notice.get("created_at") or "") or None,
            )

    nb_doc = _read_json_safe(active_root / "world" / "v04_neighborhood_state.json")
    if isinstance(nb_doc, Mapping):
        nb_hearsay = nb_doc.get("npc_errands_and_hearsay")
        if isinstance(nb_hearsay, list):
            for idx_nh, nh in enumerate(nb_hearsay):
                if not isinstance(nh, Mapping):
                    continue
                if str(nh.get("kind") or "").strip().lower() != "hearsay":
                    continue
                if bool(nh.get("verified")):
                    continue
                if _rlf.is_entity_forget_blocked(nh, barrier):
                    continue
                nh_id = str(nh.get("entry_id") or nh.get("id") or f"v04_hs_{idx_nh}")
                if _rlf.is_entity_forget_blocked(nh_id, barrier):
                    continue
                nh_body = str(nh.get("text_cn") or nh.get("note_cn") or nh.get("claim_cn") or "")
                _append_hearsay(
                    note_id=nh_id,
                    raw_source=nh.get("hearsay_source_cn") or nh.get("hearsay_from"),
                    raw_body=nh_body,
                    created_at=str(nh.get("recorded_at") or nh.get("created_at") or "") or None,
                )

    return {
        "schema_version": STATE_SCHEMA,
        "ok": True,
        "zero_write": True,
        "state_exists": True,
        "barrier_fail_closed": False,
        "forget_barrier_fail_closed": False,
        "observed_at": observed_str,
        "weather": weather,
        "theme": theme,
        "third_spaces": third_spaces_out,
        "acquaintances": acquaintances_out,
        "hearsay_notes": hearsay_out[:12],
        "llm_calls": 0,
    }


def _commit_state(day_root: Path, state: dict[str, Any], now_iso: str) -> None:
    with _tx.state_file_lock(_state_path(day_root)):
        state["revision"] = int(state.get("revision", 0)) + 1
        state["updated_at"] = now_iso
        _atomic_write_json(day_root, _state_path(day_root), state)


def _emit_town_lived_episode(
    day_root: Path,
    *,
    episode_key: str,
    topic: str,
    exact_detail: str,
    gist_summary: str,
    occurred_at: str,
    emotional_salience: float = 0.48,
    affect_kind: Optional[str] = None,
    affect_intensity: int = 38,
    shared: bool = True,
    source_refs: tuple[tuple[str, str], ...] = (),
) -> dict[str, Any]:
    """Best-effort canonical memory sink hook (strictly write-path only, zero LLM)."""
    try:
        try:
            from components.life.scripts import lived_memory_sink as _lms
        except ImportError:
            _life_dir = str(_REPO_ROOT / "components" / "life" / "scripts")
            if _life_dir not in sys.path:
                sys.path.insert(0, _life_dir)
            import lived_memory_sink as _lms  # type: ignore[no-redef]
        ev = _lms.LivedEpisodeEvent(
            episode_key=episode_key,
            domain="v05_town",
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


def _advance_strata_in_place(
    state: dict[str, Any],
    *,
    weather: str,
    days_lived: int,
    elapsed_hours: float = 1.0,
    season: str = "autumn",
) -> dict[str, Any]:
    gs = state["ground_strata"]
    water = float(gs.get("puddle_depth", 0.0))
    snow = float(gs.get("snowbank_depth", 0.0))
    hrs = float(gs.get("hours_since_stop", 0.0))

    if _is_rainy(weather):
        water = min(3.0, round(water + 0.45 * max(0.5, elapsed_hours), 2))
        hrs = 0.0
    elif weather == "snow":
        snow = min(120.0, round(snow + 6.0 * max(0.5, elapsed_hours), 1))
        hrs = 0.0
    else:
        hrs = round(hrs + max(0.25, elapsed_hours), 2)

    shade_factor = 0.35 if weather == "snow" else _SEASON_SNOW_SHADE_FACTOR.get(season, 0.35)
    settled = fabric.settle_ground_puddle_and_snowbank(
        hours_since_stop=hrs,
        initial_water=water,
        initial_snow_mm=snow,
        shade_factor=shade_factor,
    )
    if not _is_rainy(weather):
        water = round(max(0.0, water - hrs * 0.12), 2)
    if weather != "snow":
        snow = float(settled["snowbank_crust_mm"])

    gs["puddle_depth"] = water
    gs["snowbank_depth"] = snow
    gs["hours_since_stop"] = hrs
    gs["puddle_reflects_lantern"] = bool(settled["puddle_reflects_lantern"])
    gs["snowbank_crust_mm"] = float(settled["snowbank_crust_mm"])
    grove_evo = _evolve_blank_grove_extended(days_lived, gs.get("grove_visits", []), weather=weather)
    gs["grove_stage"] = grove_evo["grove_stage"]
    gs["grove_outcome_id"] = grove_evo["grove_outcome_id"]
    gs["days_lived_threshold"] = grove_evo["days_lived_threshold"]
    gs["visits_threshold"] = grove_evo["visits_threshold"]
    gs["rain_sheltered_reading"] = grove_evo["rain_sheltered_reading"]
    gs["saturday_market_active"] = grove_evo["saturday_market_active"]
    gs["sunlit_cat_steps_active"] = grove_evo["sunlit_cat_steps_active"]
    return copy.deepcopy(gs)


def _append_third_space_trace(
    state: dict[str, Any],
    *,
    spot_id: str,
    theme: str,
    visitor_side: str,
    note_cn: str,
    ambiance_cn: str,
    pocket_find: Optional[dict[str, Any]],
    now_iso: str,
) -> dict[str, Any]:
    ts = state["third_spaces"]
    visits = ts.setdefault("recent_third_space_visits", [])
    visit_entry = {
        "visit_id": f"ts_{int(state.get('revision', 0)) + 1}_{len(visits) + 1}",
        "spot_id": spot_id,
        "spot_name_cn": _spot_name_cn(theme, spot_id),
        "visitor_side": visitor_side,
        "note_cn": note_cn,
        "ambiance_cn": ambiance_cn,
        "pocket_find": copy.deepcopy(pocket_find),
        "visited_at": now_iso,
    }
    visits.append(visit_entry)
    if len(visits) > MAX_THIRD_SPACE_VISITS:
        del visits[:-MAX_THIRD_SPACE_VISITS]
    return visit_entry


def visit_third_space(
    day_root: Path | str,
    *,
    spot_id: str,
    visitor_side: str = "partner",
    garment_name_cn: str = "棉布外套",
    carried_kind: str = "empty",
    note_cn: str = "",
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Visit a zero-purchase third space and leave a bounded shared trace."""
    norm_spot = _normalize_spot_id(spot_id, default="")
    if norm_spot not in THIRD_SPACE_SPOT_IDS:
        raise V05LivingTownError(
            400,
            "INVALID_THIRD_SPACE",
            f"spot_id must be one of {THIRD_SPACE_SPOT_IDS}, got {spot_id!r}",
        )

    root = Path(day_root)
    now_dt = _parse_now(now_iso)
    now_str = _format_iso(now_dt)
    ctx = _extract_world_context_zero_write(root, now_dt)
    theme = str(ctx["theme"])
    weather = str(ctx["weather"])
    clean_note = _strip_emojis_and_ctrl(str(note_cn or ""), 80)

    pocket_find_out: Optional[dict[str, Any]] = None
    spun_garments: list[dict[str, Any]] = []
    telescope_view: Optional[dict[str, Any]] = None
    ferry_pulse: Optional[dict[str, Any]] = None
    ambiance_cn = ""

    with _tx.state_file_lock(_state_path(root)):
        state, _ = _load_state_zero_write(root, ctx)

        if norm_spot == "coin_laundromat":
            spin_idx = int(state["third_spaces"].get("laundromat_spin_count", 0))
            candidate = _LAUNDROMAT_POCKET_POOL[spin_idx % len(_LAUNDROMAT_POCKET_POOL)]
            clean_garment = _strip_emojis_and_ctrl(str(garment_name_cn or "棉布外套"), 24) or "棉布外套"
            pocket_in: list[dict[str, Any]] = []
            if candidate is not None:
                pocket_in.append({
                    "item_id": candidate["item_id"],
                    "name_cn": candidate["name_cn"],
                    "paper_like": bool(candidate["paper_like"]),
                    "moisture": "damp",
                    "thermal": "cool",
                })
            spun_garments = fabric.settle_laundromat_spin_with_pockets([
                {
                    "garment_name_cn": clean_garment,
                    "moisture": "damp",
                    "thermal": "cool",
                    "pocket_items": pocket_in,
                }
            ])
            state["third_spaces"]["laundromat_spin_count"] = spin_idx + 1
            if spun_garments and spun_garments[0].get("pocket_items"):
                settled_item = dict(spun_garments[0]["pocket_items"][0])
                settled_item["note_cn"] = candidate["note_cn"] if candidate else ""
                pocket_find_out = settled_item
                state["third_spaces"]["last_pocket_find"] = copy.deepcopy(settled_item)
                ambiance_cn = f"滚筒停稳后，{clean_garment}暖烘烘的，口袋里摸出了{settled_item['name_cn']}。"
            else:
                ambiance_cn = f"滚筒停稳后，{clean_garment}彻底烘干带点皂粉余温，口袋空空但很舒服。"
            if not clean_note:
                clean_note = ambiance_cn

        elif norm_spot == "hillside_overlook":
            lunar = fabric.compute_offline_lunar_phase(ctx["unix_seconds"], weather=weather)
            strata = _project_ground_strata(state, ctx)
            _, sightlines = _build_elevation_map_and_sightlines(state, ctx, strata, lunar)
            telescope_view = {
                "visibility_clear": sightlines["visibility_clear"],
                "visible_landmarks": sightlines["visible_landmarks"],
                "lunar_phase": lunar,
                "note_cn": sightlines["note_cn"],
            }
            ambiance_cn = sightlines["note_cn"]
            if not clean_note:
                clean_note = "在坡顶望远镜旁吹了一会儿风。"

        elif norm_spot == "river_pier":
            hour = int(ctx["hour"])
            minute = int(ctx["minute"])
            next_min = (30 - (minute % 30)) % 30 or 30
            ferry_running = 6 <= hour <= 22
            ferry_pulse = {
                "ferry_running": ferry_running,
                "next_ferry_minutes": next_min if ferry_running else None,
                "sparkler_bench_open": (18 <= hour <= 22 and not _is_rainy(weather)),
            }
            ambiance_cn = (
                f"在渡口长椅听了一会儿水声，距下一班船大约 {next_min} 分钟。"
                if ferry_running
                else "渡口已经停航，水面安静映着岸边路灯。"
            )
            if not clean_note:
                clean_note = ambiance_cn

        else:  # blank_grove
            clean_kind = _normalize_grove_visit_kind(carried_kind)
            visits = state["ground_strata"].setdefault("grove_visits", [])
            visits.append({
                "carried_kind": clean_kind,
                "actor": visitor_side,
                "visited_at": now_str,
            })
            if len(visits) > MAX_GROVE_VISITS:
                del visits[:-MAX_GROVE_VISITS]
            grove_evo = _evolve_blank_grove_extended(
                int(ctx["days_lived"]),
                visits,
                weekday=ctx.get("weekday"),
                hour=ctx.get("hour"),
                weather=weather,
            )
            new_stage = str(grove_evo["grove_stage"])
            state["ground_strata"]["grove_stage"] = new_stage
            state["ground_strata"]["grove_outcome_id"] = str(grove_evo["grove_outcome_id"])
            ambiance_cn = f"在「{new_stage}」停了一会儿，落叶轻轻挨着鞋边。"
            if not clean_note:
                clean_note = ambiance_cn

        _advance_strata_in_place(
            state,
            weather=weather,
            days_lived=int(ctx["days_lived"]),
            elapsed_hours=0.5,
            season=str(ctx["season"]),
        )
        trace = _append_third_space_trace(
            state,
            spot_id=norm_spot,
            theme=theme,
            visitor_side=visitor_side,
            note_cn=clean_note,
            ambiance_cn=ambiance_cn,
            pocket_find=pocket_find_out,
            now_iso=now_str,
        )
        _commit_state(root, state, now_str)
        grove_stage_out = state["ground_strata"]["grove_stage"]
        is_dual_walk = (
            str(state.get("partner_presence", {}).get("status") or "") == "walking_together"
            or str(state.get("partner_presence", {}).get("presence_state") or "") == "co_walking"
        )
    spot_label = _spot_name_cn(theme, norm_spot, _ctx_topology_by_spot(ctx))
    visit_id = str(trace.get("visit_id") or f"ts_{now_str}")
    sink_receipt = _emit_town_lived_episode(
        root,
        episode_key=f"v05_town:visit:{visit_id}",
        topic=f"{spot_label}小停留",
        exact_detail=f"在{spot_label}停留：{ambiance_cn}" + (f"（{clean_note}）" if clean_note and clean_note != ambiance_cn else ""),
        gist_summary=f"去了{spot_label}，{ambiance_cn[:90]}",
        occurred_at=now_str,
        emotional_salience=0.52 if pocket_find_out else 0.44,
        affect_kind="affect_pulse",
        affect_intensity=42 if pocket_find_out else 34,
        shared=True,
        source_refs=(("encounter_id", visit_id), ("spot_id", norm_spot)),
    )

    return {
        "ok": True,
        "spot_id": norm_spot,
        "spot_name_cn": spot_label,
        "ambiance_cn": ambiance_cn,
        "pocket_find": pocket_find_out,
        "spun_garments": spun_garments,
        "telescope_view": telescope_view,
        "ferry_pulse": ferry_pulse,
        "grove_stage": grove_stage_out,
        "dual_walk": is_dual_walk,
        "guest_mode": "dual_walk" if is_dual_walk else "solo",
        "visit_trace": trace,
        "memory_sink": sink_receipt,
        "llm_calls": 0,
    }


def log_neighbor_favor(
    day_root: Path | str,
    *,
    regular_id: str,
    favor_kind: str = "return_umbrella",
    note_cn: str = "",
    actor_side: str = "partner",
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Record a warm non-monetary town favor & unlock a grounded town courtesy."""
    rid = str(regular_id or "").strip()
    if rid not in REGULAR_BY_ID:
        raise V05LivingTownError(
            400,
            "UNKNOWN_REGULAR",
            f"regular_id must be one of {sorted(REGULAR_BY_ID)}, got {regular_id!r}",
        )
    fkind = str(favor_kind or "").strip().lower()
    if fkind not in FAVOR_KIND_LABELS:
        raise V05LivingTownError(
            400,
            "INVALID_FAVOR_KIND",
            f"favor_kind must be one of {sorted(FAVOR_KIND_LABELS)}, got {favor_kind!r}",
        )

    root = Path(day_root)
    now_dt = _parse_now(now_iso)
    now_str = _format_iso(now_dt)
    ctx = _extract_world_context_zero_write(root, now_dt)
    bp = REGULAR_BY_ID[rid]
    clean_note = _strip_emojis_and_ctrl(str(note_cn or ""), 80) or FAVOR_KIND_LABELS[fkind]
    hour = int(ctx["hour"])
    weather = str(ctx["weather"])
    ground_state = str(ctx.get("ground_state") or ("wet" if _is_rainy(weather) else "dry"))
    cur_spot, is_out_now, _ = _regular_schedule_state(rid, hour, weather)

    with _tx.state_file_lock(_state_path(root)):
        state, _ = _load_state_zero_write(root, ctx)
        reg = state["regulars"][rid]
        prev_tier = _resolve_regular_familiarity_tier(reg)
        reg["favor_count"] = int(reg.get("favor_count", 0)) + 1
        reg["familiarity_tier"] = _monotonic_familiarity_tier(
            prev_tier,
            _familiarity_tier_from_favor_count(reg["favor_count"]),
        )
        reg["last_encounter_at"] = now_str
        reg["last_favor_day"] = str(ctx["date_str"])

        open_thread_cleared = False
        cur_thread = reg.get("open_thread")
        if (
            fkind == "return_umbrella"
            and isinstance(cur_thread, str)
            and ("umbrella" in cur_thread.lower() or "伞" in cur_thread)
        ):
            reg["open_thread"] = None
            open_thread_cleared = True

        notes = reg.setdefault("familiarity_notes", [])
        notes.append(f"{ctx['date_str']}：{clean_note}")
        if len(notes) > MAX_FAMILIARITY_NOTES:
            del notes[:-MAX_FAMILIARITY_NOTES]

        newly_unlocked = reg.get("unlocked_courtesy_cn") is None
        reg["unlocked_courtesy_cn"] = str(bp["courtesy_cn"])

        seed_idx = _deterministic_seed(f"{now_str}|{rid}|{fkind}|{reg['favor_count']}")
        puddle_depth = float(state.get("ground_strata", {}).get("puddle_depth", 0.0))
        scene_cn = _compose_coherent_regular_scene(
            bp,
            hour=hour,
            weather=weather,
            is_out_now=is_out_now,
            spot_id=cur_spot,
            puddle_depth=puddle_depth,
            ground_state=ground_state,
            ring=state.setdefault("scene_ring_30d", []),
            seed_idx=seed_idx,
        )
        reg["last_scene_cn"] = scene_cn

        if fkind == "return_milk_bottle":
            state["economy_and_favors"]["bottles_returned_this_week"] = (
                int(state["economy_and_favors"].get("bottles_returned_this_week", 0)) + 1
            )
            state["economy_and_favors"]["carrying_empty_bottle"] = False

        favor_record = {
            "favor_id": f"fav_{int(state.get('revision', 0)) + 1}",
            "regular_id": rid,
            "regular_name_cn": bp["name_cn"],
            "favor_kind": fkind,
            "favor_label_cn": FAVOR_KIND_LABELS[fkind],
            "note_cn": clean_note,
            "actor_side": actor_side,
            "courtesy_cn": reg["unlocked_courtesy_cn"],
            "coin_reward": 0,
            "recorded_at": now_str,
        }
        favors = state["economy_and_favors"].setdefault("recent_favors", [])
        favors.append(favor_record)
        if len(favors) > MAX_FAVOR_LOGS:
            del favors[:-MAX_FAVOR_LOGS]

        _commit_state(root, state, now_str)
        favor_count_out = int(reg["favor_count"])
        fam_tier_out = str(reg["familiarity_tier"])
        unlocked_courtesy_out = reg["unlocked_courtesy_cn"]
        open_thread_out = reg.get("open_thread")
        wd_sync = _read_world_director_zero_write(root, root, root, now_dt, {})
        worry_out = _derive_regular_shop_worry_today(rid, wd_sync, ctx)
        thin_nb_out = _build_regular_thin_notebook(rid, bp, reg, fam_tier_out, worry_out)
    favor_id = str(favor_record["favor_id"])
    sink_receipt = _emit_town_lived_episode(
        root,
        episode_key=f"v05_town:favor:{favor_id}",
        topic=f"小镇邻里照应：{bp['name_cn']}",
        exact_detail=f"与{bp['name_cn']}（{FAVOR_KIND_LABELS[fkind]}）：{clean_note}。{scene_cn}",
        gist_summary=f"和{bp['name_cn']}有了邻里互动（{FAVOR_KIND_LABELS[fkind]}）：{clean_note}",
        occurred_at=now_str,
        emotional_salience=0.58 if newly_unlocked else 0.48,
        affect_kind="mood_shift" if newly_unlocked else "affect_pulse",
        affect_intensity=46 if newly_unlocked else 38,
        shared=True,
        source_refs=(("encounter_id", favor_id), ("regular_id", rid)),
    )
    fam_status, favor_balance_cn = _qualitative_familiarity(favor_count_out)
    return {
        "ok": True,
        "regular_id": rid,
        "regular_name_cn": bp["name_cn"],
        "favor_kind": fkind,
        "note_cn": clean_note,
        "familiarity_tier": fam_tier_out,
        "familiarity_status": fam_status,
        "favor_balance": favor_balance_cn,
        "unlocked_courtesy_cn": unlocked_courtesy_out,
        "courtesy_newly_unlocked": newly_unlocked,
        "open_thread": open_thread_out,
        "open_thread_cleared": open_thread_cleared,
        "thin_notebook": thin_nb_out,
        "coin_reward": 0,
        "living_scene_cn": scene_cn,
        "favor_record": favor_record,
        "memory_sink": sink_receipt,
        "llm_calls": 0,
    }


def claim_surplus_bag(
    day_root: Path | str,
    *,
    actor_side: str = "partner",
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Claim Auntie Lin's rainy-night half-price surplus bag when genuinely available."""
    root = Path(day_root)
    now_dt = _parse_now(now_iso)
    now_str = _format_iso(now_dt)
    ctx = _extract_world_context_zero_write(root, now_dt)

    weather = str(ctx["weather"])
    hour = int(ctx["hour"])
    date_str = str(ctx["date_str"])
    ground_state = str(ctx.get("ground_state") or ("wet" if _is_rainy(weather) else "dry"))

    if not (_is_rainy(weather) and hour >= 19):
        raise V05LivingTownError(
            409,
            "SURPLUS_BAG_UNAVAILABLE",
            "当前不是下雨天傍晚七点以后，面包铺暂未挂出雨夜半价余粮袋。",
        )

    pre_state, _ = _load_state_zero_write(root, ctx)
    if pre_state["economy_and_favors"].get("surplus_bag_claimed_date") == date_str:
        raise V05LivingTownError(
            409,
            "SURPLUS_BAG_ALREADY_CLAIMED",
            "今晚的雨夜半价余粮袋已经领过了，不再重复领取。",
        )

    bp = REGULAR_BY_ID["auntie_lin"]
    cur_spot, is_out_now, _ = _regular_schedule_state("auntie_lin", hour, weather)

    with _tx.state_file_lock(_state_path(root)):
        state, _ = _load_state_zero_write(root, ctx)
        ef = state["economy_and_favors"]
        if ef.get("surplus_bag_claimed_date") == date_str:
            raise V05LivingTownError(
                409,
                "SURPLUS_BAG_ALREADY_CLAIMED",
                "今晚的雨夜半价余粮袋已经领过了，不再重复领取。",
            )

        ef["surplus_bag_claimed_date"] = date_str
        ef["surplus_bag_claim_count"] = int(ef.get("surplus_bag_claim_count", 0)) + 1

        puddle_depth = float(state.get("ground_strata", {}).get("puddle_depth", 0.0))
        scene_cn = _compose_coherent_regular_scene(
            bp,
            hour=hour,
            weather=weather,
            is_out_now=is_out_now,
            spot_id=cur_spot,
            puddle_depth=puddle_depth,
            ground_state=ground_state,
            ring=state.setdefault("scene_ring_30d", []),
            seed_idx=_deterministic_seed(f"{now_str}|surplus_bag"),
        )
        state["regulars"]["auntie_lin"]["last_scene_cn"] = scene_cn
        state["regulars"]["auntie_lin"]["last_encounter_at"] = now_str

        _commit_state(root, state, now_str)
        claim_count_out = ef["surplus_bag_claim_count"]
    surplus_enc_id = f"surplus_bag_{date_str}"
    sink_receipt = _emit_town_lived_episode(
        root,
        episode_key=f"v05_town:surplus_bag:{date_str}",
        topic="雨夜面包铺余粮袋",
        exact_detail=f"在雨夜从林阿姨面包铺领了半价余粮袋：牛皮纸袋里装了一只盐卷、半条核桃吐司和一只苹果小餐包。{scene_cn}",
        gist_summary="雨夜去面包铺领了一袋温热的半价余粮面包",
        occurred_at=now_str,
        emotional_salience=0.54,
        affect_kind="affect_pulse",
        affect_intensity=42,
        shared=True,
        source_refs=(("encounter_id", surplus_enc_id), ("regular_id", "auntie_lin")),
    )
    return {
        "ok": True,
        "claimed": True,
        "claimed_date": date_str,
        "actor_side": actor_side,
        "bag_contents_cn": "牛皮纸袋里装了一只盐卷、半条核桃吐司和一只苹果小餐包。",
        "living_scene_cn": scene_cn,
        "claim_count": claim_count_out,
        "memory_sink": sink_receipt,
        "llm_calls": 0,
    }


def greet_or_feed_kitten(
    day_root: Path | str,
    *,
    interaction_kind: str = "feed",
    spot_id: Optional[str] = None,
    nickname: Optional[str] = None,
    note_cn: str = "",
    actor_side: str = "partner",
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Greet or feed the growing alley kitten and persist its sighting note."""
    kind = str(interaction_kind or "feed").strip().lower()
    if kind not in ("greet", "feed"):
        raise V05LivingTownError(400, "INVALID_INTERACTION_KIND", "interaction_kind must be 'greet' or 'feed'")

    norm_spot: Optional[str] = None
    if spot_id is not None:
        norm_spot = _normalize_spot_id(spot_id, default="")
        if norm_spot not in VALID_SPOT_IDS:
            raise V05LivingTownError(400, "INVALID_SPOT_ID", f"Unknown spot_id: {spot_id!r}")

    clean_nick: Optional[str] = None
    if nickname is not None:
        clean_nick = _strip_emojis_and_ctrl(str(nickname), 12)
        if not clean_nick:
            raise V05LivingTownError(400, "INVALID_NICKNAME", "nickname must not be empty")

    root = Path(day_root)
    now_dt = _parse_now(now_iso)
    now_str = _format_iso(now_dt)
    ctx = _extract_world_context_zero_write(root, now_dt)

    with _tx.state_file_lock(_state_path(root)):
        state, _ = _load_state_zero_write(root, ctx)
        ak = state["alley_kitten"]
        if norm_spot is not None:
            ak["last_seen_spot"] = norm_spot
        if clean_nick is not None:
            ak["nickname"] = clean_nick

        if kind == "feed":
            ak["feeding_count"] = int(ak.get("feeding_count", 0)) + 1
        else:
            ak["greeting_count"] = int(ak.get("greeting_count", 0)) + 1

        clean_note = _strip_emojis_and_ctrl(str(note_cn or ""), 80)
        if not clean_note:
            spot_label = _spot_name_cn(str(ctx["theme"]), ak["last_seen_spot"], _ctx_topology_by_spot(ctx))
            clean_note = (
                f"在{spot_label}旁放了一小把干粮，它凑近嗅了两下就安心吃起来。"
                if kind == "feed"
                else f"在{spot_label}墙头冲它轻唤了一声，它慢悠悠眨了眨眼。"
            )
        ak["last_seen_note"] = clean_note
        ak["last_interaction_at"] = now_str

        _commit_state(root, state, now_str)
        kitten_view = _resolve_kitten_view(state, int(ctx["days_lived"]), str(ctx["theme"]))
        k_seq = int(ak["feeding_count"] if kind == "feed" else ak["greeting_count"])
        k_nick = ak.get("nickname") or "小橘猫"
        k_spot = str(ak["last_seen_spot"])
    k_enc_id = f"kitten_{kind}_{ctx['date_str']}_{k_seq}"
    sink_receipt = _emit_town_lived_episode(
        root,
        episode_key=f"v05_town:kitten:{k_enc_id}",
        topic=f"巷口小猫照面（{k_nick}）",
        exact_detail=clean_note,
        gist_summary=f"在巷口遇见并{'喂了' if kind == 'feed' else '招呼了'}小猫：{clean_note[:80]}",
        occurred_at=now_str,
        emotional_salience=0.46,
        affect_kind="affect_pulse",
        affect_intensity=36,
        shared=True,
        source_refs=(("encounter_id", k_enc_id), ("spot_id", k_spot)),
    )
    return {
        "ok": True,
        "interaction_kind": kind,
        "actor_side": actor_side,
        "alley_kitten": kitten_view,
        "memory_sink": sink_receipt,
        "llm_calls": 0,
    }


def move_partner_to_spot(
    day_root: Path | str,
    *,
    target_spot_id: str,
    bringing_umbrella: bool = False,
    carried_heavy_count: int = 0,
    companion_note: str = "",
    carried_kind: str = "empty",
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Move partner across the town elevation map, track shortcuts & evaluate midway umbrella reunion."""
    norm_target = _normalize_spot_id(target_spot_id, allow_away=True, default="")
    if norm_target not in PARTNER_VALID_LOCATIONS:
        raise V05LivingTownError(
            400,
            "INVALID_SPOT_ID",
            f"target_spot_id must be a valid town spot or 'away', got {target_spot_id!r}",
        )
    if isinstance(carried_heavy_count, bool) or not isinstance(carried_heavy_count, int) or carried_heavy_count < 0:
        raise V05LivingTownError(400, "INVALID_FIELDS", "carried_heavy_count must be a non-negative integer")

    root = Path(day_root)
    now_dt = _parse_now(now_iso)
    now_str = _format_iso(now_dt)
    ctx = _extract_world_context_zero_write(root, now_dt)

    with _tx.state_file_lock(_state_path(root)):
        state, _ = _load_state_zero_write(root, ctx)

        pp = state["partner_presence"]
        prev_spot = _normalize_spot_id(pp.get("location_id"), allow_away=True, default="home")
        was_together = str(pp.get("status") or "") == "walking_together"

        walk_info = _compute_walk_between(
            state,
            prev_spot,
            norm_target,
            carried_heavy_count=carried_heavy_count,
        )
        shortcut_unlocked = _record_edge_walk_and_shortcut(state, prev_spot, norm_target, now_str)

        if norm_target == "blank_grove" and prev_spot != "blank_grove":
            clean_kind = _normalize_grove_visit_kind(carried_kind)
            visits = state["ground_strata"].setdefault("grove_visits", [])
            visits.append({"carried_kind": clean_kind, "actor": "partner", "visited_at": now_str})
            if len(visits) > MAX_GROVE_VISITS:
                del visits[:-MAX_GROVE_VISITS]
            grove_evo = _evolve_blank_grove_extended(
                int(ctx["days_lived"]),
                visits,
                weekday=ctx.get("weekday"),
                hour=ctx.get("hour"),
                weather=str(ctx["weather"]),
            )
            state["ground_strata"]["grove_stage"] = str(grove_evo["grove_stage"])
            state["ground_strata"]["grove_outcome_id"] = str(grove_evo["grove_outcome_id"])

        ta_presence = _resolve_ta_presence(state, ctx)
        ta_loc = str(ta_presence["location_id"])
        rainy = _is_rainy(str(ctx["weather"]))
        departing_from_home = (prev_spot == "home" and norm_target in VALID_SPOT_IDS and norm_target != "home")

        ta_out_nearby = (
            ta_loc in VALID_SPOT_IDS
            and ta_loc != "home"
            and (
                ta_loc == norm_target
                or ta_loc in _adjacent_spots_for(norm_target)
                or ta_loc in _adjacent_spots_for("home")
                or ta_presence.get("route_target") == "home"
            )
        )
        if rainy and bool(bringing_umbrella) and departing_from_home and ta_out_nearby:
            progress = ta_presence.get("returning_home_progress")
            if progress is None:
                progress = 0.45
            reunion_raw = fabric.check_midway_umbrella_reunion(
                partner_departing_from_home=True,
                subject_route=(ta_loc, "home"),
                subject_progress_ratio=float(progress),
                pre_agreed_together=was_together,
            )
        else:
            reunion_raw = fabric.check_midway_umbrella_reunion(
                partner_departing_from_home=False,
                subject_route=None,
                subject_progress_ratio=0.0,
                pre_agreed_together=was_together,
            )

        met_midway = bool(reunion_raw["met_midway"])
        reunion_note = (
            "雨中半路巷口正好迎面撞上，伞往中间偏了一点，剩下半段路并肩慢慢走回家。"
            if met_midway
            else ""
        )
        reunion_record = {
            "met_midway": met_midway,
            "meet_node": reunion_raw["meet_node"],
            "remaining_ratio": float(reunion_raw["remaining_ratio"]),
            "ta_from_spot": ta_loc if met_midway else None,
            "partner_target_spot": norm_target if met_midway else None,
            "note_cn": reunion_note,
            "occurred_at": now_str if met_midway else None,
        }
        state["last_umbrella_reunion"] = reunion_record

        new_status = "home" if norm_target == "home" else ("away" if norm_target == "away" else "in_town")
        new_presence_state = "at_home" if norm_target == "home" else "away_outside"
        bump_event = _evaluate_street_corner_bump(
            state,
            ctx,
            partner_trigger="move_partner_to_spot",
            partner_target_spot=norm_target,
            prev_spot=prev_spot,
            now_str=now_str,
        )
        clean_note = _strip_emojis_and_ctrl(str(companion_note or ""), 80)
        if not clean_note:
            if met_midway:
                clean_note = reunion_note
            elif bump_event is not None:
                clean_note = str(bump_event["note_cn"])[:80]
            elif norm_target == "home":
                clean_note = "顺坡走回小屋里了。"
            elif norm_target == "away":
                clean_note = "暂时外出办事，晚些再回镇上。"
            else:
                clean_note = f"带着伞往{_spot_name_cn(str(ctx['theme']), norm_target, _ctx_topology_by_spot(ctx))}走去。" if bringing_umbrella else f"慢慢走到{_spot_name_cn(str(ctx['theme']), norm_target, _ctx_topology_by_spot(ctx))}。"

        raw_target_key = str(target_spot_id or "").strip().lower()
        pp["location_id"] = norm_target
        pp["raw_location_id"] = raw_target_key if _SAFE_SPOT_ID_RE.fullmatch(raw_target_key) else norm_target
        pp["status"] = new_status
        pp["presence_state"] = new_presence_state
        pp["dual_walk"] = False
        pp["guest_mode"] = "solo"
        pp["street_corner_bump"] = bump_event
        pp["bringing_umbrella"] = bool(bringing_umbrella)
        pp["companion_note"] = clean_note
        pp["last_walk_seconds"] = int(walk_info["walk_seconds"])
        pp["last_body_tag"] = str(walk_info["body_tag"])
        pp["updated_at"] = now_str

        _advance_strata_in_place(
            state,
            weather=str(ctx["weather"]),
            days_lived=int(ctx["days_lived"]),
            elapsed_hours=0.25,
            season=str(ctx["season"]),
        )
        _commit_state(root, state, now_str)
        partner_presence_out = _resolve_partner_presence(state, ctx)

    return {
        "ok": True,
        "from_spot": prev_spot,
        "target_spot_id": norm_target,
        "target_spot_name_cn": _spot_name_cn(str(ctx["theme"]), norm_target, _ctx_topology_by_spot(ctx)),
        "walk": walk_info,
        "shortcut_unlocked": shortcut_unlocked,
        "umbrella_reunion": reunion_record,
        "street_corner_bump": bump_event,
        "partner_presence": partner_presence_out,
        "llm_calls": 0,
    }


WALK_EXPOSED_UPHILL_SPOTS: frozenset[str] = frozenset({"hillside_overlook", "river_pier"})
WALK_COUNTER_SPOT_FOR: dict[str, str] = {
    "hillside_overlook": "old_bookshop",
    "river_pier": "bakery_corner",
}
WALK_FATIGUE_THRESHOLD = 0.62
WALK_LOW_STAMINA_THRESHOLD = 0.35
WALK_COUNTER_WEATHERS: frozenset[str] = RAINY_WEATHERS | STORM_OR_HEAVY_RAIN_WEATHERS | frozenset(
    {"rainy", "thunderstorm", "stormy", "sleet"}
)


def _walk_counter_spot_proposal(
    state: Mapping[str, Any],
    ctx: Mapping[str, Any],
    norm_target: str,
    *,
    ta_fatigue: Optional[float] = None,
    ta_stamina: Optional[float] = None,
) -> Optional[dict[str, Any]]:
    """Ch.103: propose a comfortable nearby counter-spot instead of an exposed/uphill walk."""
    if norm_target not in WALK_EXPOSED_UPHILL_SPOTS:
        return None
    ta_s = state.get("ta_state") if isinstance(state.get("ta_state"), Mapping) else {}
    fatigue = _unit_float_or_none(ta_fatigue)
    if fatigue is None:
        fatigue = _unit_float_or_none(ta_s.get("fatigue"))
    if fatigue is None:
        fatigue = _unit_float_or_none(ctx.get("external_fatigue"))
    stamina = _unit_float_or_none(ta_stamina)
    if stamina is None:
        stamina = _unit_float_or_none(ta_s.get("stamina"))
    if stamina is None:
        stamina = _unit_float_or_none(ctx.get("external_stamina"))
    weather = str(ctx.get("weather") or "").strip().lower()

    reason: Optional[str] = None
    if fatigue is not None and fatigue >= WALK_FATIGUE_THRESHOLD:
        reason = "fatigue"
    elif stamina is not None and stamina <= WALK_LOW_STAMINA_THRESHOLD:
        reason = "low_stamina"
    elif weather in WALK_COUNTER_WEATHERS:
        reason = "weather"
    if reason is None:
        return None

    theme = str(ctx.get("theme") or "coastal")
    topo = _ctx_topology_by_spot(ctx)
    counter_spot = WALK_COUNTER_SPOT_FOR[norm_target]
    counter_name = _spot_name_cn(theme, counter_spot, topo)
    target_name = _spot_name_cn(theme, norm_target, topo)
    if reason == "weather":
        reply_hint = f"外面雨势不小，去{target_name}有点湿滑，TA 提议不如先去近一点的{counter_name}坐坐。"
    else:
        reply_hint = f"TA 今天有些累了，爬去{target_name}会吃力，想先换到近一点的{counter_name}歇歇脚。"
    return {
        "ok": True,
        "accepted": False,
        "outcome": "COUNTER_SPOT_PROPOSED",
        "counter_compromise_proposed": True,
        "counter_reason": reason,
        "counter_spot_id": counter_spot,
        "counter_spot_name_cn": counter_name,
        "target_spot_id": norm_target,
        "target_spot_name_cn": target_name,
        "reply_hint": reply_hint,
        "ta_moved": False,
        "fatigue": fatigue,
        "stamina": stamina,
        "weather": weather,
        "llm_calls": 0,
        "zero_write": True,
    }


def invite_walk_together(
    day_root: Path | str,
    *,
    target_spot_id: str,
    bringing_umbrella: bool = False,
    carried_heavy_count: int = 0,
    companion_note: str = "",
    ta_fatigue: Optional[float] = None,
    ta_stamina: Optional[float] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Invite TA to walk together, strictly respecting rest/illness/refusal/solo-walk agency."""
    norm_target = _normalize_spot_id(target_spot_id, allow_away=False, default="")
    if norm_target not in VALID_SPOT_IDS:
        raise V05LivingTownError(
            400,
            "INVALID_SPOT_ID",
            f"target_spot_id must be one of {CORE_SPOT_IDS}, got {target_spot_id!r}",
        )
    if isinstance(carried_heavy_count, bool) or not isinstance(carried_heavy_count, int) or carried_heavy_count < 0:
        raise V05LivingTownError(400, "INVALID_FIELDS", "carried_heavy_count must be a non-negative integer")

    root = Path(day_root)
    now_dt = _parse_now(now_iso)
    now_str = _format_iso(now_dt)
    ctx = _extract_world_context_zero_write(root, now_dt)
    theme = str(ctx["theme"])

    def _decline_payload(cur_state: Mapping[str, Any], cur_ta: Mapping[str, Any]) -> Optional[dict[str, Any]]:
        if not (
            cur_ta["sick"]
            or cur_ta["resting"]
            or cur_ta["refusal_lock_active"]
            or cur_ta["solo_walk_lock"]
        ):
            return None
        if cur_ta["sick"]:
            reason = "sick"
            reply_hint = "TA 这会儿身子不太舒服，正安安静静歇着，先不约出门走坡道，回头再慢慢逛。"
        elif cur_ta["resting"]:
            reason = "resting"
            reply_hint = "TA 正在屋里歇息养神，先不打扰 TA 的节奏，等睡醒缓过来再说。"
        elif cur_ta["refusal_lock_active"]:
            reason = "refusal_lock"
            reply_hint = "TA 眼下想先静一静、保留一点独处空间，把决定权留给 TA 就好。"
        else:
            reason = "solo_walk_lock"
            reply_hint = "TA 今天想一个人按自己的步速慢慢走一段，顺路碰见打个招呼就好。"

        # Zero-write decline: NEVER force TA or mutate presence on refusal.
        return {
            "ok": True,
            "accepted": False,
            "outcome": "TA_PREFERS_SOLO_OR_REST",
            "decline_reason": reason,
            "reply_hint": reply_hint,
            "ta_moved": False,
            "target_spot_id": norm_target,
            "ta_presence": dict(cur_ta),
            "partner_presence": _resolve_partner_presence(cur_state, ctx),
            "llm_calls": 0,
            "zero_write": True,
        }

    # Pre-lock zero-write check so a declined invite never creates a .lock file on disk.
    pre_state, _ = _load_state_zero_write(root, ctx)
    pre_decline = _decline_payload(pre_state, _resolve_ta_presence(pre_state, ctx))
    if pre_decline is not None:
        return pre_decline

    # Ch.103: fatigue / rain on an exposed or uphill target -> gentle counter-spot (zero-write).
    counter_payload = _walk_counter_spot_proposal(
        pre_state,
        ctx,
        norm_target,
        ta_fatigue=ta_fatigue,
        ta_stamina=ta_stamina,
    )
    if counter_payload is not None:
        return counter_payload

    with _tx.state_file_lock(_state_path(root)):
        state, _ = _load_state_zero_write(root, ctx)
        ta_presence = _resolve_ta_presence(state, ctx)
        in_lock_decline = _decline_payload(state, ta_presence)
        if in_lock_decline is not None:
            return in_lock_decline

        prev_spot = str(ta_presence["location_id"])
        walk_info = _compute_walk_between(
            state,
            prev_spot,
            norm_target,
            carried_heavy_count=carried_heavy_count,
        )
        shortcut_unlocked = _record_edge_walk_and_shortcut(state, prev_spot, norm_target, now_str)

        clean_note = _strip_emojis_and_ctrl(str(companion_note or ""), 80) or (
            f"和 TA 顺路一起往{_spot_name_cn(theme, norm_target, _ctx_topology_by_spot(ctx))}慢慢走去。"
        )
        raw_target_key = str(target_spot_id or "").strip().lower()
        clean_raw_target = raw_target_key if _SAFE_SPOT_ID_RE.fullmatch(raw_target_key) else norm_target
        pp = state["partner_presence"]
        pp["location_id"] = norm_target
        pp["raw_location_id"] = clean_raw_target
        pp["status"] = "walking_together"
        pp["presence_state"] = "co_walking"
        pp["dual_walk"] = True
        pp["guest_mode"] = "dual_walk"
        pp["bringing_umbrella"] = bool(bringing_umbrella)
        pp["companion_note"] = clean_note
        pp["last_walk_seconds"] = int(walk_info["walk_seconds"])
        pp["last_body_tag"] = str(walk_info["body_tag"])
        pp["updated_at"] = now_str

        state["ta_state"]["location_override"] = norm_target
        state["ta_state"]["raw_location_id"] = clean_raw_target
        state["ta_state"]["companion_note"] = clean_note
        state["ta_state"]["updated_at"] = now_str

        _advance_strata_in_place(
            state,
            weather=str(ctx["weather"]),
            days_lived=int(ctx["days_lived"]),
            elapsed_hours=0.25,
            season=str(ctx["season"]),
        )
        _commit_state(root, state, now_str)
        partner_presence_out = _resolve_partner_presence(state, ctx)
        ta_presence_out = _resolve_ta_presence(state, ctx)

    return {
        "ok": True,
        "accepted": True,
        "outcome": "WALKING_TOGETHER",
        "reply_hint": f"TA 点点头应了下来，两个人一起往{_spot_name_cn(theme, norm_target, _ctx_topology_by_spot(ctx))}走去。",
        "ta_moved": True,
        "dual_walk": True,
        "guest_mode": "dual_walk",
        "from_spot": prev_spot,
        "target_spot_id": norm_target,
        "target_spot_name_cn": _spot_name_cn(theme, norm_target, _ctx_topology_by_spot(ctx)),
        "walk": walk_info,
        "shortcut_unlocked": shortcut_unlocked,
        "partner_presence": partner_presence_out,
        "ta_presence": ta_presence_out,
        "llm_calls": 0,
        "zero_write": False,
    }


def set_subject_town_state(
    day_root: Path | str,
    *,
    ta_location_id: Optional[str] = None,
    carried_heavy_count: int = 0,
    solo_walk_lock: Optional[bool] = None,
    resting: Optional[bool] = None,
    sleeping: Optional[bool] = None,
    sick: Optional[bool] = None,
    refusal_lock_active: Optional[bool] = None,
    returning_home_progress: Optional[float] = None,
    companion_note: Optional[str] = None,
    neighbor_encounter: Optional[Mapping[str, Any]] = None,
    third_space_trace: Optional[Mapping[str, Any]] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Subject-only state mutation: TA sets own location, solo-walk/rest boundaries & traces."""
    if all(
        v is None
        for v in (
            ta_location_id,
            solo_walk_lock,
            resting,
            sleeping,
            sick,
            refusal_lock_active,
            returning_home_progress,
            companion_note,
            neighbor_encounter,
            third_space_trace,
        )
    ):
        raise V05LivingTownError(400, "INVALID_FIELDS", "At least one subject town state field is required")

    norm_loc: Optional[str] = None
    if ta_location_id is not None:
        norm_loc = _normalize_spot_id(ta_location_id, default="")
        if norm_loc not in VALID_SPOT_IDS:
            raise V05LivingTownError(400, "INVALID_SPOT_ID", f"Unknown ta_location_id: {ta_location_id!r}")

    for flag_name, flag_val in (
        ("solo_walk_lock", solo_walk_lock),
        ("resting", resting),
        ("sleeping", sleeping),
        ("sick", sick),
        ("refusal_lock_active", refusal_lock_active),
    ):
        if flag_val is not None and not isinstance(flag_val, bool):
            raise V05LivingTownError(400, "INVALID_FIELDS", f"Field {flag_name!r} must be a boolean")

    norm_progress: Optional[float] = None
    if returning_home_progress is not None:
        if isinstance(returning_home_progress, bool) or not isinstance(returning_home_progress, (int, float)):
            raise V05LivingTownError(400, "INVALID_FIELDS", "returning_home_progress must be a number in [0, 1]")
        val = float(returning_home_progress)
        if val < 0.0 or val > 1.0:
            raise V05LivingTownError(400, "INVALID_FIELDS", "returning_home_progress must be in [0.0, 1.0]")
        norm_progress = round(val, 2)

    enc_rid: Optional[str] = None
    enc_note = ""
    if neighbor_encounter is not None:
        if not isinstance(neighbor_encounter, Mapping):
            raise V05LivingTownError(400, "INVALID_FIELDS", "neighbor_encounter must be an object")
        enc_rid = str(neighbor_encounter.get("regular_id") or "").strip()
        if enc_rid not in REGULAR_BY_ID:
            raise V05LivingTownError(400, "UNKNOWN_REGULAR", f"Unknown regular_id: {enc_rid!r}")
        enc_note = _strip_emojis_and_ctrl(str(neighbor_encounter.get("note_cn") or "路过时点了点头，聊了两句天色。"), 80)

    t_spot: Optional[str] = None
    if third_space_trace is not None:
        if not isinstance(third_space_trace, Mapping):
            raise V05LivingTownError(400, "INVALID_FIELDS", "third_space_trace must be an object")
        t_spot = _normalize_spot_id(third_space_trace.get("spot_id"), default="")
        if t_spot not in THIRD_SPACE_SPOT_IDS:
            raise V05LivingTownError(400, "INVALID_THIRD_SPACE", f"spot_id must be one of {THIRD_SPACE_SPOT_IDS}")

    root = Path(day_root)
    now_dt = _parse_now(now_iso)
    now_str = _format_iso(now_dt)
    ctx = _extract_world_context_zero_write(root, now_dt)
    theme = str(ctx["theme"])
    hour = int(ctx["hour"])
    weather = str(ctx["weather"])
    ground_state = str(ctx.get("ground_state") or ("wet" if _is_rainy(weather) else "dry"))

    walk_info: Optional[dict[str, Any]] = None
    shortcut_unlocked: Optional[dict[str, Any]] = None
    encounter_out: Optional[dict[str, Any]] = None
    trace_out: Optional[dict[str, Any]] = None

    with _tx.state_file_lock(_state_path(root)):
        state, _ = _load_state_zero_write(root, ctx)
        ta_s = state["ta_state"]
        prev_loc = str(_resolve_ta_presence(state, ctx)["location_id"])

        if norm_loc is not None:
            eff_heavy = (
                max(0, int(carried_heavy_count))
                if isinstance(carried_heavy_count, int) and not isinstance(carried_heavy_count, bool)
                else 0
            )
            walk_info = _compute_walk_between(
                state,
                prev_loc,
                norm_loc,
                carried_heavy_count=eff_heavy,
            )
            shortcut_unlocked = _record_edge_walk_and_shortcut(state, prev_loc, norm_loc, now_str)
            ta_s["location_override"] = norm_loc
            raw_ta_key = str(ta_location_id or "").strip().lower()
            ta_s["raw_location_id"] = raw_ta_key if _SAFE_SPOT_ID_RE.fullmatch(raw_ta_key) else norm_loc

        for flag_name, flag_val in (
            ("solo_walk_lock", solo_walk_lock),
            ("resting", resting),
            ("sleeping", sleeping),
            ("sick", sick),
            ("refusal_lock_active", refusal_lock_active),
        ):
            if flag_val is not None:
                ta_s[flag_name] = flag_val

        if norm_progress is not None:
            ta_s["returning_home_progress"] = norm_progress

        if companion_note is not None:
            ta_s["companion_note"] = _strip_emojis_and_ctrl(str(companion_note), 80)

        # If TA enables solo lock / rest / sleep / sick / refusal, gently release partner's walking_together status.
        if ta_s["solo_walk_lock"] or ta_s["resting"] or ta_s.get("sleeping") or ta_s["sick"] or ta_s["refusal_lock_active"]:
            if state["partner_presence"].get("status") == "walking_together":
                p_loc = str(state["partner_presence"].get("location_id") or "home")
                state["partner_presence"]["status"] = "home" if p_loc == "home" else "in_town"
                state["partner_presence"]["presence_state"] = "at_home" if p_loc == "home" else "away_outside"
                state["partner_presence"]["dual_walk"] = False
                state["partner_presence"]["guest_mode"] = "solo"

        if enc_rid is not None:
            bp = REGULAR_BY_ID[enc_rid]
            reg = state["regulars"][enc_rid]
            cur_spot, is_out_now, _ = _regular_schedule_state(enc_rid, hour, weather)
            puddle_depth = float(state.get("ground_strata", {}).get("puddle_depth", 0.0))
            scene_cn = _compose_coherent_regular_scene(
                bp,
                hour=hour,
                weather=weather,
                is_out_now=is_out_now,
                spot_id=cur_spot,
                puddle_depth=puddle_depth,
                ground_state=ground_state,
                ring=state.setdefault("scene_ring_30d", []),
                seed_idx=_deterministic_seed(f"{now_str}|subject|{enc_rid}"),
            )
            reg["last_scene_cn"] = scene_cn
            reg["last_encounter_at"] = now_str
            notes = reg.setdefault("familiarity_notes", [])
            notes.append(f"{ctx['date_str']}：{enc_note}")
            if len(notes) > MAX_FAMILIARITY_NOTES:
                del notes[:-MAX_FAMILIARITY_NOTES]
            encounter_out = {
                "regular_id": enc_rid,
                "regular_name_cn": bp["name_cn"],
                "note_cn": enc_note,
                "living_scene_cn": scene_cn,
            }

        if third_space_trace is not None and t_spot is not None:
            t_note = _strip_emojis_and_ctrl(
                str(third_space_trace.get("note_cn") or f"在{_spot_name_cn(theme, t_spot, _ctx_topology_by_spot(ctx))}静静坐了一会儿。"),
                80,
            )
            if t_spot == "blank_grove":
                ck = _normalize_grove_visit_kind(third_space_trace.get("carried_kind"))
                g_visits = state["ground_strata"].setdefault("grove_visits", [])
                g_visits.append({"carried_kind": ck, "actor": "subject", "visited_at": now_str})
                if len(g_visits) > MAX_GROVE_VISITS:
                    del g_visits[:-MAX_GROVE_VISITS]
                grove_evo = _evolve_blank_grove_extended(
                    int(ctx["days_lived"]),
                    g_visits,
                    weekday=ctx.get("weekday"),
                    hour=ctx.get("hour"),
                    weather=weather,
                )
                state["ground_strata"]["grove_stage"] = str(grove_evo["grove_stage"])
                state["ground_strata"]["grove_outcome_id"] = str(grove_evo["grove_outcome_id"])
            trace_out = _append_third_space_trace(
                state,
                spot_id=t_spot,
                theme=theme,
                visitor_side="subject",
                note_cn=t_note,
                ambiance_cn=t_note,
                pocket_find=None,
                now_iso=now_str,
            )

        ta_s["updated_at"] = now_str
        _commit_state(root, state, now_str)
        ta_presence_out = _resolve_ta_presence(state, ctx)

    return {
        "ok": True,
        "ta_presence": ta_presence_out,
        "walk": walk_info,
        "shortcut_unlocked": shortcut_unlocked,
        "neighbor_encounter": encounter_out,
        "third_space_trace": trace_out,
        "llm_calls": 0,
    }


def advance_town_pulse(
    day_root: Path | str,
    *,
    elapsed_hours: float = 1.0,
    weather_override: Optional[str] = None,
    days_lived_override: Optional[int] = None,
    yesterday_gale: Optional[bool] = None,
    rainy_streak_days: Optional[int] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Subject / daily-loop write helper advancing strata, kitten snapshot & regular sighting."""
    if isinstance(elapsed_hours, bool) or not isinstance(elapsed_hours, (int, float)) or elapsed_hours <= 0:
        raise V05LivingTownError(400, "INVALID_FIELDS", "elapsed_hours must be a positive number")
    eff_hours = min(48.0, float(elapsed_hours))

    if days_lived_override is not None:
        if isinstance(days_lived_override, bool) or not isinstance(days_lived_override, int) or days_lived_override < 0:
            raise V05LivingTownError(400, "INVALID_FIELDS", "days_lived_override must be a non-negative integer")
    if yesterday_gale is not None and not isinstance(yesterday_gale, bool):
        raise V05LivingTownError(400, "INVALID_FIELDS", "yesterday_gale must be a boolean")
    if rainy_streak_days is not None:
        if isinstance(rainy_streak_days, bool) or not isinstance(rainy_streak_days, int) or rainy_streak_days < 0:
            raise V05LivingTownError(400, "INVALID_FIELDS", "rainy_streak_days must be a non-negative integer")

    root = Path(day_root)
    now_dt = _parse_now(now_iso)
    now_str = _format_iso(now_dt)
    ctx = _extract_world_context_zero_write(root, now_dt)

    weather = str(weather_override).strip().lower() if isinstance(weather_override, str) and weather_override.strip() else str(ctx["weather"])
    days_lived = int(days_lived_override) if days_lived_override is not None else int(ctx["days_lived"])
    ground_state = "wet" if _is_rainy(weather) else str(ctx.get("ground_state") or "dry")
    hour = int(ctx["hour"])

    with _tx.state_file_lock(_state_path(root)):
        state, _ = _load_state_zero_write(root, ctx)

        if yesterday_gale is not None:
            state["economy_and_favors"]["yesterday_gale"] = yesterday_gale
        if rainy_streak_days is not None:
            state["economy_and_favors"]["rainy_streak_days"] = rainy_streak_days

        was_rainy_ground = (
            float(state["ground_strata"].get("puddle_depth", 0.0)) > 0.0
            and float(state["ground_strata"].get("hours_since_stop", 4.0)) == 0.0
        )

        strata_after = _advance_strata_in_place(
            state,
            weather=weather,
            days_lived=days_lived,
            elapsed_hours=eff_hours,
            season=str(ctx["season"]),
        )
        tms_pulse = state.setdefault("town_moments_state", {})
        if _is_rainy(weather):
            tms_pulse["rain_cleared_at"] = None
        elif was_rainy_ground:
            tms_pulse["rain_cleared_at"] = _format_iso(now_dt - timedelta(hours=eff_hours))
        if int(ctx.get("weekday", 0)) == 5 and hour >= 14:
            g_vis = state["ground_strata"].get("grove_visits") or []
            visited_today = any(
                isinstance(v, Mapping) and str(v.get("visited_at") or "")[:10] == str(ctx["date_str"])
                for v in g_vis
            )
            if not visited_today:
                tms_pulse["missed_market_date"] = str(ctx["date_str"])

        # Pick one currently-out regular deterministically to record a non-repeating sighting
        out_regulars = [
            bp for bp in REGULAR_BLUEPRINTS
            if _regular_schedule_state(bp["regular_id"], hour, weather)[1]
        ]
        sighting_out: Optional[dict[str, Any]] = None
        if out_regulars:
            pick_idx = _deterministic_seed(f"{now_str}|{weather}|{state.get('revision', 0)}") % len(out_regulars)
            chosen = out_regulars[pick_idx]
            rid = chosen["regular_id"]
            cur_spot, is_out_now, _ = _regular_schedule_state(rid, hour, weather)
            puddle_depth = float(strata_after.get("puddle_depth", 0.0))
            scene_cn = _compose_coherent_regular_scene(
                chosen,
                hour=hour,
                weather=weather,
                is_out_now=is_out_now,
                spot_id=cur_spot,
                puddle_depth=puddle_depth,
                ground_state=ground_state,
                ring=state.setdefault("scene_ring_30d", []),
                seed_idx=_deterministic_seed(f"{now_str}|pulse|{rid}|{state.get('revision', 0)}"),
            )
            state["regulars"][rid]["last_scene_cn"] = scene_cn
            state["regulars"][rid]["last_encounter_at"] = now_str
            sighting_out = {
                "regular_id": rid,
                "regular_name_cn": _effective_regular_bp(chosen, ctx)["name_cn"],
                "spot_id": cur_spot,
                "living_scene_cn": scene_cn,
            }

        pulse_ctx = dict(ctx)
        pulse_ctx["weather"] = weather
        pulse_ctx["days_lived"] = days_lived
        pulse_lunar = fabric.compute_offline_lunar_phase(pulse_ctx["unix_seconds"], weather=weather)
        eff_last_spec_date = state.get("last_rare_spectacle_date") or pulse_ctx.get("last_rare_spectacle_date")
        rare_spec = _compute_rare_spectacle(
            pulse_ctx,
            strata_after,
            pulse_lunar,
            last_rare_spectacle_date=eff_last_spec_date,
            facing_direction=pulse_ctx.get("facing_direction"),
        )
        if isinstance(rare_spec, Mapping) and str(rare_spec.get("spectacle_id") or "") in TIER3_RARE_SPECTACLE_IDS:
            state["last_rare_spectacle_date"] = str(pulse_ctx["date_str"])

        if weather in ("fog", "coastal_mist", "sea_gale"):
            prev_fog_d = _parse_iso_date_safe(state.get("fog_suspended_prev_date"))
            cur_d = _parse_iso_date_safe(pulse_ctx["date_str"])
            if prev_fog_d is None or (cur_d is not None and (cur_d - prev_fog_d).days > 1):
                state["fog_suspended_prev_date"] = str(pulse_ctx["date_str"])

        if int(ctx["hour"]) * 60 + int(ctx["minute"]) >= 14 * 60 + 25:
            state.setdefault("regular_errand_traces", {}).setdefault("uncle_zhou", {})[
                "last_lozenge_errand_date"
            ] = str(ctx["date_str"])

        bookbox_swaps = _swap_aged_bookbox_in_place(state, now_dt, str(ctx.get("seed_key") or "coastal_default"))
        bulletin_progress = _advance_bulletin_followups_in_place(state, now_dt)

        kitten_snapshot = _resolve_kitten_view(state, days_lived, str(ctx["theme"]))
        _commit_state(root, state, now_str)
        scene_ring_size_out = len(state.get("scene_ring_30d", []))

    sink_receipts: list[dict[str, Any]] = []
    if isinstance(rare_spec, Mapping) and rare_spec.get("spectacle_id"):
        spec_id = str(rare_spec["spectacle_id"])
        spec_enc = f"spectacle_{spec_id}_{ctx['date_str']}"
        sink_receipts.append(
            _emit_town_lived_episode(
                root,
                episode_key=f"v05_town:spectacle:{spec_enc}",
                topic=f"难得镇景：{rare_spec.get('title_cn') or spec_id}",
                exact_detail=str(rare_spec.get("description_cn") or rare_spec.get("title_cn") or spec_id),
                gist_summary=f"在镇上撞见了{rare_spec.get('title_cn') or spec_id}",
                occurred_at=now_str,
                emotional_salience=0.72,
                affect_kind="mood_shift",
                affect_intensity=56,
                shared=True,
                source_refs=(
                    ("encounter_id", spec_enc),
                    ("spectacle_id", spec_id),
                    ("spot_id", str(rare_spec.get("spot_id") or "home")),
                ),
            )
        )

    return {
        "ok": True,
        "elapsed_hours": eff_hours,
        "weather": weather,
        "ground_strata": strata_after,
        "alley_kitten": kitten_snapshot,
        "regular_sighting": sighting_out,
        "rare_spectacle": rare_spec,
        "scene_ring_size": scene_ring_size_out,
        "bookbox_swaps": bookbox_swaps,
        "bulletin_progress": bulletin_progress,
        "memory_sinks": sink_receipts,
        "llm_calls": 0,
    }


def leave_drifting_book(
    day_root: Path | str,
    *,
    book_title: str,
    slip_note_cn: str,
    spot_id: Optional[str] = "old_bookshop",
    author_side: str = "partner",
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Ch.101: Place a book with a quiet slip note into the town drifting bookbox."""
    side = _normalize_author_side(author_side)
    _validate_operation_key(operation_key)
    clean_title = _validate_clean_text(book_title, field_name="book_title", min_len=1, max_len=60)
    clean_slip = _validate_clean_text(slip_note_cn, field_name="slip_note_cn", min_len=1, max_len=160)
    raw_spot = "old_bookshop" if spot_id is None or str(spot_id).strip() == "" else spot_id
    norm_spot = _normalize_spot_id(raw_spot, default="")
    if norm_spot not in VALID_SPOT_IDS:
        raise V05LivingTownError(400, "INVALID_SPOT_ID", f"Unknown spot_id: {spot_id!r}")

    root = Path(day_root)
    now_dt = _parse_now(now_iso)
    now_str = _format_iso(now_dt)
    ctx = _extract_world_context_zero_write(root, now_dt)

    with _tx.state_file_lock(_state_path(root)):
        state, _ = _load_state_zero_write(root, ctx)
        rev_next = int(state.get("revision", 0)) + 1
        entry = {
            "book_id": f"book_{rev_next}_{secrets.token_hex(3)}",
            "book_title": clean_title,
            "spot_id": norm_spot,
            "status": "IN_BOX",
            "left_by_side": side,
            "slip_note_cn": clean_slip,
            "margin_notes": [],
            "created_at": now_str,
        }
        box = state.setdefault("drifting_bookbox", [])
        box.append(entry)
        if len(box) > MAX_DRIFTING_BOOKS:
            del box[:-MAX_DRIFTING_BOOKS]

        _commit_state(root, state, now_str)
        box_count_out = len(box)
    return {
        "ok": True,
        "book": copy.deepcopy(entry),
        "bookbox_count": box_count_out,
        "llm_calls": 0,
    }


def borrow_or_annotate_drifting_book(
    day_root: Path | str,
    *,
    book_id: str,
    op: str,
    margin_note_cn: Optional[str] = "",
    author_side: str = "partner",
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Ch.101: Borrow a drifting book or return it with a quiet reader margin note."""
    side = _normalize_author_side(author_side)
    _validate_operation_key(operation_key)
    clean_book_id = _validate_clean_text(book_id, field_name="book_id", min_len=1, max_len=64)
    if not isinstance(op, str) or op.strip() not in ("borrow", "return_with_note"):
        raise V05LivingTownError(
            400,
            "INVALID_FIELDS",
            "Field 'op' must be 'borrow' or 'return_with_note'",
        )
    norm_op = op.strip()
    clean_margin = _validate_clean_text(margin_note_cn, field_name="margin_note_cn", min_len=0, max_len=160)

    root = Path(day_root)
    now_dt = _parse_now(now_iso)
    now_str = _format_iso(now_dt)
    ctx = _extract_world_context_zero_write(root, now_dt)

    if not _state_path(root).is_file():
        starter_ids = {row.get("book_id") for row in _starter_drifting_bookbox()}
        if clean_book_id not in starter_ids:
            raise V05LivingTownError(404, "BOOK_NOT_FOUND", f"Drifting book not found: {clean_book_id!r}")

    with _tx.state_file_lock(_state_path(root)):
        state, _ = _load_state_zero_write(root, ctx)
        target: Optional[dict[str, Any]] = None
        for row in state.get("drifting_bookbox", []):
            if isinstance(row, dict) and row.get("book_id") == clean_book_id:
                target = row
                break
        if target is None:
            raise V05LivingTownError(404, "BOOK_NOT_FOUND", f"Drifting book not found: {clean_book_id!r}")

        target["status"] = "BORROWED" if norm_op == "borrow" else "IN_BOX"
        note_entry: Optional[dict[str, Any]] = None
        if clean_margin:
            notes = target.setdefault("margin_notes", [])
            note_entry = {
                "note_id": f"mn_{int(state.get('revision', 0)) + 1}_{len(notes) + 1}",
                "author_side": side,
                "op": norm_op,
                "note_cn": clean_margin,
                "created_at": now_str,
            }
            notes.append(note_entry)
            if len(notes) > MAX_BOOK_MARGIN_NOTES:
                del notes[:-MAX_BOOK_MARGIN_NOTES]

        _commit_state(root, state, now_str)
        target_copy = copy.deepcopy(target)
    return {
        "ok": True,
        "book": target_copy,
        "op": norm_op,
        "margin_note": note_entry,
        "author_side": side,
        "llm_calls": 0,
    }


def post_bulletin_followup(
    day_root: Path | str,
    *,
    notice_id: Optional[str] = None,
    title_cn: Optional[str] = None,
    followup_cn: str = "",
    author_side: str = "partner",
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Ch.101: Append a warm continuity follow-up to the town bulletin board."""
    side = _normalize_author_side(author_side)
    _validate_operation_key(operation_key)
    clean_followup = _validate_clean_text(followup_cn, field_name="followup_cn", min_len=1, max_len=180)
    clean_title = _validate_clean_text(title_cn, field_name="title_cn", min_len=0, max_len=60)
    clean_notice_id = _validate_clean_text(notice_id, field_name="notice_id", min_len=0, max_len=64)

    root = Path(day_root)
    now_dt = _parse_now(now_iso)
    now_str = _format_iso(now_dt)
    ctx = _extract_world_context_zero_write(root, now_dt)

    with _tx.state_file_lock(_state_path(root)):
        state, _ = _load_state_zero_write(root, ctx)
        notices = state.setdefault("bulletin_followups", [])
        rev_next = int(state.get("revision", 0)) + 1
        target: Optional[dict[str, Any]] = None

        if clean_notice_id:
            for row in notices:
                if isinstance(row, dict) and row.get("notice_id") == clean_notice_id:
                    target = row
                    break
            if target is None:
                target = {
                    "notice_id": clean_notice_id,
                    "title_cn": clean_title or "小镇布告栏新消息",
                    "created_at": now_str,
                    "followups": [],
                }
                notices.append(target)
        elif clean_title:
            for row in notices:
                if isinstance(row, dict) and row.get("title_cn") == clean_title:
                    target = row
                    break
            if target is None:
                target = {
                    "notice_id": f"notice_{rev_next}_{secrets.token_hex(3)}",
                    "title_cn": clean_title,
                    "created_at": now_str,
                    "followups": [],
                }
                notices.append(target)
        else:
            for row in notices:
                if isinstance(row, dict) and row.get("notice_id") == DEFAULT_BULLETIN_NOTICE_ID:
                    target = row
                    break
            if target is None:
                target = {
                    "notice_id": DEFAULT_BULLETIN_NOTICE_ID,
                    "title_cn": "巷口橘猫的小铜铃找回来啦",
                    "created_at": now_str,
                    "followups": [],
                }
                notices.append(target)

        fus = target.setdefault("followups", [])
        fu_entry = {
            "followup_id": f"fu_{rev_next}_{len(fus) + 1}",
            "author_side": side,
            "followup_cn": clean_followup,
            "created_at": now_str,
        }
        fus.append(fu_entry)
        if len(fus) > MAX_BULLETIN_FOLLOWUPS:
            del fus[:-MAX_BULLETIN_FOLLOWUPS]
        if len(notices) > MAX_BULLETIN_NOTICES:
            del notices[:-MAX_BULLETIN_NOTICES]

        _commit_state(root, state, now_str)
        target_copy = copy.deepcopy(target)
        notice_count_out = len(notices)
    notice_id_final = str(target_copy["notice_id"])
    followup_id_final = str(fu_entry["followup_id"])
    sink_receipt = _emit_town_lived_episode(
        root,
        episode_key=f"v05_town:notice:{notice_id_final}:{followup_id_final}",
        topic=f"小镇布告栏：{target_copy['title_cn']}",
        exact_detail=f"布告栏「{target_copy['title_cn']}」添了新后续：{clean_followup}",
        gist_summary=f"留意到小镇布告栏关于「{target_copy['title_cn']}」的后续消息",
        occurred_at=now_str,
        emotional_salience=0.46,
        affect_kind="affect_pulse",
        affect_intensity=36,
        shared=True,
        source_refs=(("notice_id", notice_id_final), ("encounter_id", followup_id_final)),
    )
    return {
        "ok": True,
        "notice": target_copy,
        "followup": fu_entry,
        "notice_count": notice_count_out,
        "memory_sink": sink_receipt,
        "llm_calls": 0,
    }


def set_smoke_knob(
    day_root: Path | str,
    *,
    smoke_knob: str,
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Ch.125 §一: Set 3-tier smoke_knob via v05_world_director (or atomic fallback if module unavailable)."""
    clean_op_key = _validate_operation_key(operation_key)
    if not isinstance(smoke_knob, str) or not smoke_knob.strip() or smoke_knob != smoke_knob.strip():
        raise V05LivingTownError(400, "INVALID_SMOKE_KNOB", f"Invalid smoke_knob: {smoke_knob!r}")
    if smoke_knob not in SMOKE_KNOB_TIERS:
        raise V05LivingTownError(
            400,
            "INVALID_SMOKE_KNOB",
            f"smoke_knob must be one of {SMOKE_KNOB_TIERS}, got {smoke_knob!r}",
        )

    raw_root = Path(day_root)
    try:
        resolved_root = _instance_paths.resolve_instance_paths(raw_root).day_root
    except Exception:
        resolved_root = raw_root
    target_file = raw_root.joinpath(*WORLD_DIRECTOR_REL_PATH)
    _assert_no_symlink_chain(raw_root, target_file)
    if resolved_root != raw_root:
        _assert_no_symlink_chain(resolved_root, resolved_root.joinpath(*WORLD_DIRECTOR_REL_PATH))

    wd_mod = _load_world_director_module()
    if wd_mod is not None and hasattr(wd_mod, "set_smoke_knob"):
        try:
            res = wd_mod.set_smoke_knob(
                raw_root,
                smoke_knob=smoke_knob,
                operation_key=clean_op_key,
                now_iso=now_iso,
            )
            if isinstance(res, Mapping):
                out = dict(res)
                out.setdefault("ok", True)
                out.setdefault("smoke_knob", smoke_knob)
                out["llm_calls"] = 0
                return out
        except V05LivingTownError:
            raise
        except Exception as exc:
            status_code = getattr(exc, "status_code", 400)
            reason_code = getattr(exc, "reason_code", "INVALID_SMOKE_KNOB")
            raise V05LivingTownError(int(status_code), str(reason_code), str(exc)) from exc

    now_dt = _parse_now(now_iso)
    now_str = _format_iso(now_dt)
    with _tx.state_file_lock(target_file):
        existing = _read_json_safe(target_file)
        doc: dict[str, Any] = dict(existing) if isinstance(existing, Mapping) else {
            "schema_version": WORLD_DIRECTOR_SCHEMA,
            "revision": 0,
        }
        seen_ops = doc.get("applied_operation_keys")
        seen_list = list(seen_ops[-64:]) if isinstance(seen_ops, list) else []
        if clean_op_key and clean_op_key in seen_list:
            return {
                "ok": True,
                "smoke_knob": str(doc.get("smoke_knob") or smoke_knob),
                "idempotent_replay": True,
                "operation_key": clean_op_key,
                "llm_calls": 0,
            }
        prev_knob = str(doc.get("smoke_knob") or "offline_zero")
        doc["schema_version"] = str(doc.get("schema_version") or WORLD_DIRECTOR_SCHEMA)
        doc["smoke_knob"] = smoke_knob
        doc["revision"] = int(doc.get("revision") or 0) + 1
        doc["updated_at"] = now_str
        if clean_op_key:
            seen_list.append(clean_op_key)
            doc["applied_operation_keys"] = seen_list[-64:]
        _atomic_write_json(raw_root, target_file, doc)

    return {
        "ok": True,
        "previous_smoke_knob": prev_knob,
        "smoke_knob": smoke_knob,
        "idempotent_replay": False,
        "operation_key": clean_op_key,
        "updated_at": now_str,
        "llm_calls": 0,
    }


TOWN_COURTESY_GRANT_TIERS: tuple[str, ...] = ("regular", "close_regular")
#: Deterministic non-coin courtesy per regular (titles strictly plant-based).
REGULAR_TOWN_COURTESY_PLAN: dict[str, dict[str, str]] = {
    "uncle_zhou": {"courtesy_kind": "under_counter_48h_book", "item_title_cn": "旧报纸包好的绝版海岸植物画册"},
    "auntie_lin": {"courtesy_kind": "drip_coffee_sample_pack", "item_title_cn": "浅烘试喝挂耳咖啡包（三泡装）"},
    "student_chen": {"courtesy_kind": "free_lamp_umbrella_repair", "item_title_cn": "加固黄铜包角的旧台灯与雨伞修补"},
    "feeder_su": {"courtesy_kind": "free_lamp_umbrella_repair", "item_title_cn": "折骨旧雨伞的黄铜包角修补"},
    "keeper_he": {"courtesy_kind": "rainy_ginger_soup_bonus", "item_title_cn": "驱寒老姜焙茶与烤红薯"},
}


def _load_town_livelihood_module() -> Any:
    try:
        from components.world.scripts import v05_town_livelihood as _tl

        return _tl
    except ImportError:
        try:
            import v05_town_livelihood as _tl  # type: ignore[no-redef]

            return _tl
        except ImportError:
            return None


def _grant_errand_town_courtesy(
    day_root: Path,
    *,
    regular_id: str,
    tier: str,
    now_str: str,
) -> dict[str, Any]:
    """Grant one deterministic non-coin courtesy (``coin_reward == 0``) for a familiarity milestone."""
    plan = REGULAR_TOWN_COURTESY_PLAN.get(regular_id) or REGULAR_TOWN_COURTESY_PLAN["uncle_zhou"]
    target_id = f"ctsy_errand_{regular_id}_{tier}"
    base_out: dict[str, Any] = {
        "granted": False,
        "already_granted": False,
        "courtesy_kind": plan["courtesy_kind"],
        "regular_id": regular_id,
        "familiarity_tier": tier,
        "target_id": target_id,
        "coin_reward": 0,
        "amount_cents": 0,
    }
    tl = _load_town_livelihood_module()
    if tl is None:
        base_out["reason_code"] = "TOWN_LIVELIHOOD_UNAVAILABLE"
        return base_out
    try:
        receipt = tl.grant_or_redeem_town_courtesy(
            day_root,
            op="grant",
            courtesy_kind=plan["courtesy_kind"],
            regular_id=regular_id,
            item_title_cn=plan["item_title_cn"],
            target_id=target_id,
            now_iso=now_str,
        )
    except Exception as exc:  # noqa: BLE001 - a courtesy must never break the errand itself
        code = str(getattr(exc, "reason_code", "") or type(exc).__name__)
        if code == "COURTESY_TARGET_ALREADY_EXISTS":
            base_out["already_granted"] = True
        base_out["reason_code"] = code
        return base_out
    base_out.update(
        {
            "granted": True,
            "courtesy_id": str(receipt.get("courtesy_id") or ""),
            "item_title_cn": str(receipt.get("item_title_cn") or plan["item_title_cn"]),
            "remaining_uses": int(receipt.get("remaining_uses") or 0),
            "expires_at": receipt.get("expires_at"),
            "side_effect": copy.deepcopy(receipt.get("side_effect")),
            "coin_reward": 0,
            "amount_cents": 0,
        }
    )
    return base_out


def _infer_errand_regular_id(errand_id: str, note_cn: str = "") -> str:
    blob = f"{errand_id} {note_cn}".lower()
    if any(k in blob for k in ("zhou", "book", "书", "周叔", "润喉")):
        return "uncle_zhou"
    if any(k in blob for k in ("chen", "laund", "towel", "烘衣", "小陈")):
        return "student_chen"
    if any(k in blob for k in ("su", "cat", "grove", "猫", "苏姐")):
        return "feeder_su"
    if any(k in blob for k in ("he", "pier", "ferry", "ginger", "渡口", "何叔", "姜茶")):
        return "keeper_he"
    return "auntie_lin"


def pick_up_on_way_home(
    day_root: Path | str,
    *,
    spot_id: str = "bakery_corner",
    item_label_cn: str = "",
    quantity: int = 1,
    actor_side: str = "partner",
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Ch.127 §二/三: Pick up a plant-based item (max 2 slots) on the way home & check street-corner bump."""
    side = _normalize_author_side(actor_side)
    clean_op_key = _validate_operation_key(operation_key)
    raw_spot = "bakery_corner" if (spot_id is None or str(spot_id).strip() == "") else spot_id
    norm_spot = _normalize_spot_id(raw_spot, allow_away=False, default="")
    if norm_spot not in VALID_SPOT_IDS or norm_spot == "home":
        raise V05LivingTownError(
            400,
            "INVALID_SPOT_ID",
            f"spot_id must be a valid outdoor town spot, got {spot_id!r}",
        )
    clean_label = _validate_clean_text(item_label_cn, field_name="item_label_cn", min_len=1, max_len=24)
    if _contains_meat_or_seafood(clean_label):
        raise V05LivingTownError(
            400,
            "NON_VEGETARIAN_ITEM",
            "Only plant-based items may be carried in partner_carry_slot",
        )
    if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity < 1 or quantity > 2:
        raise V05LivingTownError(400, "INVALID_FIELDS", "Field 'quantity' must be an integer in 1..2")

    raw_root, _resolved_root = _assert_town_paths_safe(day_root)
    now_dt = _parse_now(now_iso)
    now_str = _format_iso(now_dt)
    ctx = _extract_world_context_zero_write(raw_root, now_dt)

    fp = _tx.payload_fingerprint({
        "op": "pick_up_on_way_home",
        "spot_id": norm_spot,
        "item_label_cn": clean_label,
        "quantity": int(quantity),
        "actor_side": side,
    })

    with _tx.state_file_lock(_state_path(raw_root)):
        _assert_town_paths_safe(raw_root)
        state, _ = _load_state_zero_write(raw_root, ctx)
        replay = _reconcile_operation_key(state, clean_op_key, fp)
        if replay is not None:
            return replay

        pp = state["partner_presence"]
        slot = pp.setdefault("partner_carry_slot", [])
        if len(slot) >= MAX_PARTNER_CARRY_ITEMS:
            raise V05LivingTownError(
                409,
                "CARRY_SLOT_FULL",
                f"partner_carry_slot already holds {MAX_PARTNER_CARRY_ITEMS} items",
            )

        display_cn = clean_label if "×" in clean_label else f"{clean_label}×{quantity}"
        item_entry = {
            "item_label_cn": clean_label,
            "quantity": int(quantity),
            "display_cn": display_cn,
            "spot_id": norm_spot,
            "picked_by": side,
            "picked_at": now_str,
        }
        slot.append(item_entry)

        prev_spot = _normalize_spot_id(pp.get("location_id"), allow_away=True, default="home")
        was_co_walking = (
            str(pp.get("status") or "") == "walking_together"
            or str(pp.get("presence_state") or "") == "co_walking"
        )
        if not was_co_walking:
            raw_pick_key = str(raw_spot or "").strip().lower()
            pp["location_id"] = norm_spot
            pp["raw_location_id"] = raw_pick_key if _SAFE_SPOT_ID_RE.fullmatch(raw_pick_key) else norm_spot
            pp["status"] = "in_town"
            pp["presence_state"] = "away_outside"
            pp["dual_walk"] = False
            pp["guest_mode"] = "solo"
        pp["updated_at"] = now_str

        bump_event = _evaluate_street_corner_bump(
            state,
            ctx,
            partner_trigger="pick_up_on_way_home",
            partner_target_spot=norm_spot,
            prev_spot=prev_spot,
            now_str=now_str,
        )
        pp["street_corner_bump"] = bump_event
        if bump_event is not None:
            pp["companion_note"] = str(bump_event["note_cn"])[:80]
        else:
            pp["companion_note"] = f"回家顺路在{_spot_name_cn(str(ctx['theme']), norm_spot, _ctx_topology_by_spot(ctx))}捎了{display_cn}。"

        partner_presence_out = _resolve_partner_presence(state, ctx)
        receipt = {
            "ok": True,
            "picked_item": copy.deepcopy(item_entry),
            "partner_carry_slot": copy.deepcopy(partner_presence_out["partner_carry_slot"]),
            "street_corner_bump": copy.deepcopy(bump_event),
            "partner_presence": partner_presence_out,
            "idempotent_replay": False,
            "operation_key": clean_op_key,
            "llm_calls": 0,
        }
        _store_operation_receipt(state, clean_op_key, fp, receipt)
        _commit_state(raw_root, state, now_str)
    return receipt


def deliver_carried_item(
    day_root: Path | str,
    *,
    target_zone: str = "table",
    item_index: Optional[int] = None,
    item_label_cn: Optional[str] = None,
    actor_side: str = "partner",
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Ch.127 §二: Place a carried item onto home table/kitchen with a gentle aroma/warmth note (no forced popup)."""
    side = _normalize_author_side(actor_side)
    clean_op_key = _validate_operation_key(operation_key)
    raw_zone = str(target_zone or "table").strip().lower()
    if raw_zone not in VALID_DELIVERY_ZONES:
        raise V05LivingTownError(
            400,
            "INVALID_FIELDS",
            f"target_zone must be one of {sorted(VALID_DELIVERY_ZONES)}, got {target_zone!r}",
        )
    norm_zone = VALID_DELIVERY_ZONES[raw_zone]

    if item_index is not None:
        if isinstance(item_index, bool) or not isinstance(item_index, int) or item_index < 0:
            raise V05LivingTownError(400, "INVALID_FIELDS", "Field 'item_index' must be a non-negative integer")

    clean_match_label = ""
    if item_label_cn is not None:
        clean_match_label = _validate_clean_text(item_label_cn, field_name="item_label_cn", min_len=0, max_len=28)

    raw_root, _resolved_root = _assert_town_paths_safe(day_root)
    now_dt = _parse_now(now_iso)
    now_str = _format_iso(now_dt)
    ctx = _extract_world_context_zero_write(raw_root, now_dt)

    fp = _tx.payload_fingerprint({
        "op": "deliver_carried_item",
        "target_zone": norm_zone,
        "item_index": item_index,
        "item_label_cn": clean_match_label,
        "actor_side": side,
    })

    zone_labels_cn = {
        "table": "餐桌",
        "kitchen": "厨房台面",
        "porch": "玄关木柜",
        "desk": "书桌角",
    }

    with _tx.state_file_lock(_state_path(raw_root)):
        _assert_town_paths_safe(raw_root)
        state, _ = _load_state_zero_write(raw_root, ctx)
        replay = _reconcile_operation_key(state, clean_op_key, fp)
        if replay is not None:
            return replay

        pp = state["partner_presence"]
        slot = pp.setdefault("partner_carry_slot", [])
        if not slot:
            raise V05LivingTownError(409, "CARRY_SLOT_EMPTY", "partner_carry_slot is empty")

        chosen_idx: Optional[int] = None
        if item_index is not None:
            if item_index >= len(slot):
                raise V05LivingTownError(404, "ITEM_NOT_FOUND", f"item_index {item_index} out of range")
            chosen_idx = item_index
        elif clean_match_label:
            for idx, entry in enumerate(slot):
                if (
                    str(entry.get("item_label_cn") or "") == clean_match_label
                    or str(entry.get("display_cn") or "") == clean_match_label
                    or clean_match_label in str(entry.get("display_cn") or "")
                ):
                    chosen_idx = idx
                    break
            if chosen_idx is None:
                raise V05LivingTownError(404, "ITEM_NOT_FOUND", f"Carried item not found: {clean_match_label!r}")
        else:
            chosen_idx = 0

        delivered = slot.pop(chosen_idx)
        disp = str(delivered.get("display_cn") or delivered.get("item_label_cn") or "")
        z_cn = zone_labels_cn.get(norm_zone, "餐桌")
        aroma_note_cn = f"顺路带回的{disp}轻轻搁在{z_cn}上，纸袋还留着一点温热香气，不用弹窗催促。"

        delivery_entry = {
            "delivery_id": f"drop_{int(state.get('revision', 0)) + 1}_{secrets.token_hex(2)}",
            "item_label_cn": str(delivered.get("item_label_cn") or ""),
            "quantity": int(delivered.get("quantity") or 1),
            "display_cn": disp,
            "target_zone": norm_zone,
            "target_zone_cn": z_cn,
            "aroma_warmth_note_cn": aroma_note_cn,
            "forced_popup": False,
            "delivered_by": side,
            "delivered_at": now_str,
        }
        drops = state.setdefault("home_delivery_notes", [])
        drops.append(delivery_entry)
        if len(drops) > MAX_HOME_DROP_NOTES:
            del drops[:-MAX_HOME_DROP_NOTES]

        was_co_walking = (
            str(pp.get("status") or "") == "walking_together"
            or str(pp.get("presence_state") or "") == "co_walking"
        )
        if not was_co_walking:
            pp["location_id"] = "home"
            pp["status"] = "home"
            pp["presence_state"] = "at_home"
            pp["dual_walk"] = False
            pp["guest_mode"] = "solo"
        pp["companion_note"] = aroma_note_cn[:80]
        pp["updated_at"] = now_str

        partner_presence_out = _resolve_partner_presence(state, ctx)
        receipt = {
            "ok": True,
            "delivered_item": copy.deepcopy(delivered),
            "target_zone": norm_zone,
            "aroma_warmth_note_cn": aroma_note_cn,
            "forced_popup": False,
            "delivery_note": copy.deepcopy(delivery_entry),
            "remaining_carry_slot": copy.deepcopy(partner_presence_out["partner_carry_slot"]),
            "partner_presence": partner_presence_out,
            "idempotent_replay": False,
            "operation_key": clean_op_key,
            "llm_calls": 0,
        }
        _store_operation_receipt(state, clean_op_key, fp, receipt)
        _commit_state(raw_root, state, now_str)

    _emit_town_lived_episode(
        raw_root,
        episode_key=f"v05_town:delivery:{delivery_entry['delivery_id']}",
        topic=f"回家顺路带回：{disp}",
        exact_detail=aroma_note_cn,
        gist_summary=f"把顺路捎回的{disp}放在了{z_cn}",
        occurred_at=now_str,
        emotional_salience=0.45,
        affect_kind="affect_pulse",
        affect_intensity=36,
        shared=True,
        source_refs=(("encounter_id", str(delivery_entry["delivery_id"])), ("spot_id", "home")),
    )
    return receipt


def claim_or_relay_town_errand(
    day_root: Path | str,
    *,
    op: str,
    errand_id: str = "",
    note_cn: str = "",
    actor_side: str = "partner",
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Ch.127 §三: Claim, relay to TA, or complete a street-board errand slip (coin_reward == 0 strictly)."""
    side = _normalize_author_side(actor_side)
    clean_op_key = _validate_operation_key(operation_key)
    if not isinstance(op, str) or op.strip() not in VALID_ERRAND_OPS:
        raise V05LivingTownError(
            400,
            "INVALID_FIELDS",
            f"Field 'op' must be one of {VALID_ERRAND_OPS}, got {op!r}",
        )
    norm_op = op.strip()
    clean_errand_id = _validate_clean_text(errand_id, field_name="errand_id", min_len=0, max_len=64)
    clean_note = _validate_clean_text(note_cn, field_name="note_cn", min_len=0, max_len=120)
    if _contains_meat_or_seafood(clean_errand_id) or _contains_meat_or_seafood(clean_note):
        raise V05LivingTownError(
            400,
            "NON_VEGETARIAN_ITEM",
            "Town errands must remain strictly plant-based",
        )
    if norm_op == "claim" and not clean_errand_id:
        raise V05LivingTownError(400, "INVALID_FIELDS", "Field 'errand_id' is required for op='claim'")

    raw_root, _resolved_root = _assert_town_paths_safe(day_root)
    now_dt = _parse_now(now_iso)
    now_str = _format_iso(now_dt)
    ctx = _extract_world_context_zero_write(raw_root, now_dt)

    fp = _tx.payload_fingerprint({
        "op": "claim_or_relay_town_errand",
        "errand_op": norm_op,
        "errand_id": clean_errand_id,
        "note_cn": clean_note,
        "actor_side": side,
    })

    with _tx.state_file_lock(_state_path(raw_root)):
        _assert_town_paths_safe(raw_root)
        state, _ = _load_state_zero_write(raw_root, ctx)
        replay = _reconcile_operation_key(state, clean_op_key, fp)
        if replay is not None:
            return replay

        pp = state["partner_presence"]
        cur_held_id = pp.get("held_errand_id")
        cur_held = pp.get("held_errand") if isinstance(pp.get("held_errand"), dict) else None
        completed_by: Optional[str] = None
        favor_record: Optional[dict[str, Any]] = None
        town_courtesy_out: Optional[dict[str, Any]] = None

        if norm_op == "claim":
            if cur_held_id and str(cur_held_id) != clean_errand_id:
                raise V05LivingTownError(
                    409,
                    "ERRAND_SLOT_FULL",
                    f"Already holding street-board errand slip {cur_held_id!r} (max 1)",
                )
            eff_id = clean_errand_id
            errand_doc = {
                "errand_id": eff_id,
                "status": "claimed",
                "claimed_by": side,
                "relayed_to": None,
                "completed_by": None,
                "regular_id": _infer_errand_regular_id(eff_id, clean_note),
                "note_cn": clean_note or "顺手从街口木牌揭下一张邻里小委托。",
                "coin_reward": 0,
                "claimed_at": now_str,
                "updated_at": now_str,
            }
            pp["held_errand_id"] = eff_id
            pp["held_errand"] = errand_doc
            pp["updated_at"] = now_str
        elif norm_op == "relay_to_subject":
            eff_id = clean_errand_id or str(cur_held_id or "")
            if not eff_id:
                raise V05LivingTownError(404, "ERRAND_NOT_FOUND", "No held errand slip to relay")
            if cur_held_id and str(cur_held_id) != eff_id:
                raise V05LivingTownError(409, "ERRAND_MISMATCH", f"Held errand is {cur_held_id!r}, not {eff_id!r}")
            errand_doc = copy.deepcopy(cur_held) if isinstance(cur_held, dict) else {
                "errand_id": eff_id,
                "claimed_by": side,
                "regular_id": _infer_errand_regular_id(eff_id, clean_note),
                "claimed_at": now_str,
            }
            errand_doc["errand_id"] = eff_id
            errand_doc["status"] = "relayed_to_subject"
            errand_doc["relayed_to"] = "subject"
            errand_doc["completed_by"] = None
            errand_doc["note_cn"] = clean_note or "路过街口木牌揭下这张小委托，有空顺路的话一起照应。"
            errand_doc["coin_reward"] = 0
            errand_doc["updated_at"] = now_str
            pp["held_errand_id"] = eff_id
            pp["held_errand"] = errand_doc
            pp["updated_at"] = now_str
        else:  # complete
            eff_id = clean_errand_id or str(cur_held_id or "")
            if not eff_id:
                raise V05LivingTownError(404, "ERRAND_NOT_FOUND", "No held or specified errand slip to complete")
            if cur_held_id and clean_errand_id and str(cur_held_id) != clean_errand_id:
                raise V05LivingTownError(409, "ERRAND_MISMATCH", f"Held errand is {cur_held_id!r}, not {clean_errand_id!r}")
            is_co_walking = (
                str(pp.get("status") or "") == "walking_together"
                or str(pp.get("presence_state") or "") == "co_walking"
            )
            completed_by = "together" if is_co_walking else side
            rid = (
                str(cur_held.get("regular_id"))
                if isinstance(cur_held, dict) and cur_held.get("regular_id") in REGULAR_BY_ID
                else _infer_errand_regular_id(eff_id, clean_note)
            )
            bp = REGULAR_BY_ID[rid]
            reg = state["regulars"][rid]
            prev_tier = _resolve_regular_familiarity_tier(reg)
            reg["favor_count"] = int(reg.get("favor_count", 0)) + 1
            reg["familiarity_tier"] = _monotonic_familiarity_tier(
                prev_tier,
                _familiarity_tier_from_favor_count(reg["favor_count"]),
            )
            reg["last_favor_day"] = str(ctx["date_str"])
            reg["last_encounter_at"] = now_str
            if reg.get("unlocked_courtesy_cn") is None:
                reg["unlocked_courtesy_cn"] = str(bp["courtesy_cn"])
            done_note = clean_note or f"顺手完成了街口委托（{eff_id}）"
            notes = reg.setdefault("familiarity_notes", [])
            notes.append(f"{ctx['date_str']}：{done_note}")
            if len(notes) > MAX_FAMILIARITY_NOTES:
                del notes[:-MAX_FAMILIARITY_NOTES]

            favor_record = {
                "favor_id": f"fav_{int(state.get('revision', 0)) + 1}",
                "regular_id": rid,
                "regular_name_cn": _effective_regular_bp(bp, ctx)["name_cn"],
                "favor_kind": "town_errand",
                "favor_label_cn": "顺手办妥街口委托",
                "errand_id": eff_id,
                "note_cn": done_note,
                "actor_side": side,
                "completed_by": completed_by,
                "courtesy_cn": reg["unlocked_courtesy_cn"],
                "coin_reward": 0,
                "recorded_at": now_str,
            }
            favors = state["economy_and_favors"].setdefault("recent_favors", [])
            favors.append(favor_record)
            if len(favors) > MAX_FAVOR_LOGS:
                del favors[:-MAX_FAVOR_LOGS]

            # Ch.129: reaching familiar / close_regular grants one non-coin town courtesy.
            reached_tier = str(reg["familiarity_tier"])
            if reached_tier in TOWN_COURTESY_GRANT_TIERS:
                granted_tiers = reg.setdefault("town_courtesy_granted_tiers", [])
                if reached_tier not in granted_tiers:
                    town_courtesy_out = _grant_errand_town_courtesy(
                        raw_root,
                        regular_id=rid,
                        tier=reached_tier,
                        now_str=now_str,
                    )
                    if town_courtesy_out.get("granted") or town_courtesy_out.get("already_granted"):
                        granted_tiers.append(reached_tier)
                    favor_record["town_courtesy"] = copy.deepcopy(town_courtesy_out)

            errand_doc = {
                "errand_id": eff_id,
                "status": "completed",
                "claimed_by": str(cur_held.get("claimed_by") or side) if isinstance(cur_held, dict) else side,
                "relayed_to": cur_held.get("relayed_to") if isinstance(cur_held, dict) else None,
                "completed_by": completed_by,
                "regular_id": rid,
                "note_cn": done_note,
                "coin_reward": 0,
                "completed_at": now_str,
                "updated_at": now_str,
            }
            comp_list = state.setdefault("completed_errands", [])
            comp_list.append(copy.deepcopy(errand_doc))
            if len(comp_list) > MAX_COMPLETED_ERRANDS:
                del comp_list[:-MAX_COMPLETED_ERRANDS]

            pp["held_errand_id"] = None
            pp["held_errand"] = None
            pp["updated_at"] = now_str

        partner_presence_out = _resolve_partner_presence(state, ctx)
        receipt = {
            "ok": True,
            "op": norm_op,
            "errand_id": eff_id,
            "status": str(errand_doc["status"]),
            "completed_by": completed_by,
            "coin_reward": 0,
            "held_errand_id": partner_presence_out["held_errand_id"],
            "errand": copy.deepcopy(errand_doc),
            "favor_record": copy.deepcopy(favor_record),
            "town_courtesy": copy.deepcopy(town_courtesy_out),
            "partner_presence": partner_presence_out,
            "idempotent_replay": False,
            "operation_key": clean_op_key,
            "llm_calls": 0,
        }
        _store_operation_receipt(state, clean_op_key, fp, receipt)
        _commit_state(raw_root, state, now_str)
    return receipt


def observe_regular_taste_note(
    day_root: Path | str,
    *,
    regular_id: str,
    taste_note_cn: str,
    open_thread: Optional[str] = None,
    actor_side: str = "partner",
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Ch.128 §二: Record a vegetarian diet/habit observation; promote into known_taste_notes only after >=2 observations."""
    _normalize_author_side(actor_side)
    clean_op_key = _validate_operation_key(operation_key)
    rid = str(regular_id or "").strip()
    if rid not in REGULAR_BY_ID:
        raise V05LivingTownError(
            400,
            "UNKNOWN_REGULAR",
            f"regular_id must be one of {sorted(REGULAR_BY_ID)}, got {regular_id!r}",
        )
    clean_taste = _validate_clean_text(taste_note_cn, field_name="taste_note_cn", min_len=1, max_len=16)
    if _contains_meat_or_seafood(clean_taste):
        raise V05LivingTownError(
            400,
            "NON_VEGETARIAN_ITEM",
            "known_taste_notes must remain strictly vegetarian/plant-based",
        )

    clean_thread: Optional[str] = None
    if open_thread is not None and str(open_thread).strip() != "":
        clean_thread = _validate_clean_text(open_thread, field_name="open_thread", min_len=1, max_len=40)
        if _contains_meat_or_seafood(clean_thread):
            raise V05LivingTownError(
                400,
                "NON_VEGETARIAN_ITEM",
                "open_thread must remain strictly vegetarian/plant-based",
            )

    raw_root, _resolved_root = _assert_town_paths_safe(day_root)
    now_dt = _parse_now(now_iso)
    now_str = _format_iso(now_dt)
    ctx = _extract_world_context_zero_write(raw_root, now_dt)
    bp = _effective_regular_bp(REGULAR_BY_ID[rid], ctx)

    fp = _tx.payload_fingerprint({
        "op": "observe_regular_taste_note",
        "regular_id": rid,
        "taste_note_cn": clean_taste,
        "open_thread": clean_thread,
    })

    with _tx.state_file_lock(_state_path(raw_root)):
        _assert_town_paths_safe(raw_root)
        state, _ = _load_state_zero_write(raw_root, ctx)
        replay = _reconcile_operation_key(state, clean_op_key, fp)
        if replay is not None:
            return replay

        reg = state["regulars"][rid]
        obs_map = reg.setdefault("taste_observations", {})
        new_count = int(obs_map.get(clean_taste, 0)) + 1
        obs_map[clean_taste] = new_count
        if len(obs_map) > 16:
            oldest_key = next(iter(obs_map))
            if oldest_key != clean_taste:
                obs_map.pop(oldest_key, None)

        known = reg.setdefault("known_taste_notes", [])
        newly_learned = False
        capacity_reached = False
        if new_count >= TASTE_LEARN_THRESHOLD:
            if clean_taste not in known:
                if len(known) < MAX_REGULAR_TASTE_NOTES:
                    known.append(clean_taste)
                    newly_learned = True
                else:
                    capacity_reached = True
        learned = clean_taste in known

        if clean_thread is not None:
            reg["open_thread"] = clean_thread

        prev_tier = _resolve_regular_familiarity_tier(reg)
        total_obs = sum(int(v) for v in obs_map.values() if isinstance(v, int))
        cand_tier = "nodding" if (prev_tier == "stranger" and total_obs >= 3) else prev_tier
        reg["familiarity_tier"] = _monotonic_familiarity_tier(prev_tier, cand_tier)
        reg["last_encounter_at"] = now_str

        wd_sync = _read_world_director_zero_write(raw_root, _resolved_root, raw_root, now_dt, {})
        worry = _derive_regular_shop_worry_today(rid, wd_sync, ctx)
        thin_nb = _build_regular_thin_notebook(rid, bp, reg, str(reg["familiarity_tier"]), worry)
        receipt = {
            "ok": True,
            "regular_id": rid,
            "taste_note_cn": clean_taste,
            "observation_count": new_count,
            "learn_threshold": TASTE_LEARN_THRESHOLD,
            "learned": learned,
            "newly_learned": newly_learned,
            "capacity_reached": capacity_reached,
            "known_taste_notes": list(thin_nb["known_taste_notes"]),
            "open_thread": thin_nb["open_thread"],
            "familiarity_tier": thin_nb["familiarity_tier"],
            "thin_notebook": thin_nb,
            "idempotent_replay": False,
            "operation_key": clean_op_key,
            "llm_calls": 0,
        }
        _store_operation_receipt(state, clean_op_key, fp, receipt)
        _commit_state(raw_root, state, now_str)
    return receipt


record_taste_observation = observe_regular_taste_note


def set_regular_open_thread(
    day_root: Path | str,
    *,
    regular_id: str,
    open_thread: Optional[str],
    actor_side: str = "partner",
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Ch.128 §二: Set or clear a regular's single open_thread slot (max 1)."""
    _normalize_author_side(actor_side)
    clean_op_key = _validate_operation_key(operation_key)
    rid = str(regular_id or "").strip()
    if rid not in REGULAR_BY_ID:
        raise V05LivingTownError(
            400,
            "UNKNOWN_REGULAR",
            f"regular_id must be one of {sorted(REGULAR_BY_ID)}, got {regular_id!r}",
        )
    clean_thread: Optional[str] = None
    if open_thread is not None and str(open_thread).strip() != "":
        clean_thread = _validate_clean_text(open_thread, field_name="open_thread", min_len=1, max_len=40)
        if _contains_meat_or_seafood(clean_thread):
            raise V05LivingTownError(400, "NON_VEGETARIAN_ITEM", "open_thread must remain plant-based")

    raw_root, _resolved_root = _assert_town_paths_safe(day_root)
    now_dt = _parse_now(now_iso)
    now_str = _format_iso(now_dt)
    ctx = _extract_world_context_zero_write(raw_root, now_dt)
    bp = REGULAR_BY_ID[rid]

    fp = _tx.payload_fingerprint({
        "op": "set_regular_open_thread",
        "regular_id": rid,
        "open_thread": clean_thread,
    })

    with _tx.state_file_lock(_state_path(raw_root)):
        _assert_town_paths_safe(raw_root)
        state, _ = _load_state_zero_write(raw_root, ctx)
        replay = _reconcile_operation_key(state, clean_op_key, fp)
        if replay is not None:
            return replay

        reg = state["regulars"][rid]
        reg["open_thread"] = clean_thread
        fam_tier = _resolve_regular_familiarity_tier(reg)
        wd_sync = _read_world_director_zero_write(raw_root, _resolved_root, raw_root, now_dt, {})
        worry = _derive_regular_shop_worry_today(rid, wd_sync, ctx)
        thin_nb = _build_regular_thin_notebook(rid, bp, reg, fam_tier, worry)
        receipt = {
            "ok": True,
            "regular_id": rid,
            "open_thread": thin_nb["open_thread"],
            "thin_notebook": thin_nb,
            "idempotent_replay": False,
            "operation_key": clean_op_key,
            "llm_calls": 0,
        }
        _store_operation_receipt(state, clean_op_key, fp, receipt)
        _commit_state(raw_root, state, now_str)
    return receipt


def _compute_porch_rescue_outcome(
    *,
    neighbor_is_home: bool,
    weather: str,
    days_since_last_rescue: int,
    cloth_label_cn: str,
) -> dict[str, Any]:
    w_low = str(weather or "clear").strip().lower()
    cond_home = bool(neighbor_is_home)
    cond_heavy = w_low in HEAVY_RAIN_WEATHERS
    cond_gap = int(days_since_last_rescue) >= PORCH_CLOTH_RESCUE_COOLDOWN_DAYS
    rescued = bool(cond_home and cond_heavy and cond_gap)

    missing: list[str] = []
    if not cond_home:
        missing.append("neighbor_not_home")
    if not cond_heavy:
        missing.append("weather_not_heavy_rain")
    if not cond_gap:
        missing.append("cooldown_under_14d")

    if rescued:
        cloth_location = "porch_hook"
        cloth_moisture = "dry"
        note_cn = f"傍晚回屋发现院里晾的{cloth_label_cn}被隔壁街坊顺手挪到门廊挂钩下，压着半张手写字条。"
        honest_reason = "ALL_THREE_CONDITIONS_MET"
    else:
        cloth_location = "yard_line"
        cloth_moisture = "soaked" if cond_heavy else ("damp" if _is_rainy(w_low) else "dry")
        note_cn = f"院里晾的{cloth_label_cn}照实挂在露天绳上，没有程序保底替收。"
        honest_reason = "NO_GUARANTEED_RESCUE"

    return {
        "rescued": rescued,
        "guaranteed": False,
        "weather": w_low,
        "days_since_last_rescue": int(days_since_last_rescue),
        "cooldown_days_required": PORCH_CLOTH_RESCUE_COOLDOWN_DAYS,
        "conditions": {
            "neighbor_is_home": cond_home,
            "is_heavy_rain": cond_heavy,
            "days_since_last_rescue_ge_14": cond_gap,
        },
        "missing_conditions": missing,
        "cloth_label_cn": cloth_label_cn,
        "cloth_location": cloth_location,
        "cloth_moisture": cloth_moisture,
        "honest_reason": honest_reason,
        "note_cn": note_cn,
    }


def evaluate_porch_cloth_rescue_zero_write(
    day_root: Path | str,
    *,
    neighbor_is_home: bool,
    weather: Optional[str] = None,
    days_since_last_rescue: Optional[int] = None,
    cloth_label_cn: str = "小院棉布",
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Ch.123 §五: Zero-write non-guaranteed porch-cloth rescue check (requires ALL 3 conditions)."""
    if not isinstance(neighbor_is_home, bool):
        raise V05LivingTownError(400, "INVALID_FIELDS", "Field 'neighbor_is_home' must be a boolean")
    if days_since_last_rescue is not None:
        if isinstance(days_since_last_rescue, bool) or not isinstance(days_since_last_rescue, int) or days_since_last_rescue < 0:
            raise V05LivingTownError(400, "INVALID_FIELDS", "days_since_last_rescue must be a non-negative integer")
    clean_cloth = _validate_clean_text(cloth_label_cn, field_name="cloth_label_cn", min_len=1, max_len=24)
    if _contains_meat_or_seafood(clean_cloth):
        raise V05LivingTownError(400, "NON_VEGETARIAN_ITEM", "cloth_label_cn must not contain forbidden words")

    raw_root = Path(day_root)
    now_dt = _parse_now(now_iso)
    try:
        resolved_root = _instance_paths.resolve_instance_paths(raw_root).day_root
    except Exception:
        resolved_root = raw_root

    if _has_symlink_in_town_paths(raw_root, resolved_root):
        return {
            "ok": True,
            "rescued": False,
            "guaranteed": False,
            "barrier_fail_closed": True,
            "reason_code": "UNSAFE_SYMLINK",
            "zero_write": True,
            "llm_calls": 0,
        }

    barrier = _load_town_forget_barrier_readonly(raw_root, resolved_root)
    if bool(barrier.get("fail_closed")):
        return {
            "ok": True,
            "rescued": False,
            "guaranteed": False,
            "barrier_fail_closed": True,
            "reason_code": str(barrier.get("integrity_code") or "FORGET_BARRIER_FAIL_CLOSED"),
            "zero_write": True,
            "llm_calls": 0,
        }

    active_root = raw_root if _state_path(raw_root).is_file() else resolved_root
    ctx = _extract_world_context_zero_write(active_root, now_dt)
    state, _ = _load_state_zero_write(active_root, ctx)
    eff_weather = str(weather).strip().lower() if isinstance(weather, str) and weather.strip() else str(ctx["weather"])

    if days_since_last_rescue is not None:
        eff_days = int(days_since_last_rescue)
    else:
        last_str = state.get("porch_cloth_rescue", {}).get("last_rescued_date")
        last_d = _parse_iso_date_safe(last_str)
        cur_d = _parse_iso_date_safe(ctx["date_str"])
        if last_d is None or cur_d is None:
            eff_days = PORCH_CLOTH_RESCUE_COOLDOWN_DAYS
        else:
            eff_days = max(0, (cur_d - last_d).days)

    outcome = _compute_porch_rescue_outcome(
        neighbor_is_home=neighbor_is_home,
        weather=eff_weather,
        days_since_last_rescue=eff_days,
        cloth_label_cn=clean_cloth,
    )
    outcome.update({
        "ok": True,
        "barrier_fail_closed": False,
        "observed_at": _format_iso(now_dt),
        "zero_write": True,
        "llm_calls": 0,
    })
    return outcome


def settle_porch_cloth_rescue(
    day_root: Path | str,
    *,
    neighbor_is_home: bool,
    weather: Optional[str] = None,
    days_since_last_rescue: Optional[int] = None,
    cloth_label_cn: str = "小院棉布",
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Ch.123 §五: Persistently settle non-guaranteed porch-cloth rescue (ALL 3 conditions required)."""
    clean_op_key = _validate_operation_key(operation_key)
    if not isinstance(neighbor_is_home, bool):
        raise V05LivingTownError(400, "INVALID_FIELDS", "Field 'neighbor_is_home' must be a boolean")
    if days_since_last_rescue is not None:
        if isinstance(days_since_last_rescue, bool) or not isinstance(days_since_last_rescue, int) or days_since_last_rescue < 0:
            raise V05LivingTownError(400, "INVALID_FIELDS", "days_since_last_rescue must be a non-negative integer")
    clean_cloth = _validate_clean_text(cloth_label_cn, field_name="cloth_label_cn", min_len=1, max_len=24)
    if _contains_meat_or_seafood(clean_cloth):
        raise V05LivingTownError(400, "NON_VEGETARIAN_ITEM", "cloth_label_cn must not contain forbidden words")

    raw_root, _resolved_root = _assert_town_paths_safe(day_root)
    now_dt = _parse_now(now_iso)
    now_str = _format_iso(now_dt)
    ctx = _extract_world_context_zero_write(raw_root, now_dt)
    eff_weather = str(weather).strip().lower() if isinstance(weather, str) and weather.strip() else str(ctx["weather"])

    fp = _tx.payload_fingerprint({
        "op": "settle_porch_cloth_rescue",
        "neighbor_is_home": neighbor_is_home,
        "weather": eff_weather,
        "days_since_last_rescue": days_since_last_rescue,
        "cloth_label_cn": clean_cloth,
    })

    with _tx.state_file_lock(_state_path(raw_root)):
        _assert_town_paths_safe(raw_root)
        state, _ = _load_state_zero_write(raw_root, ctx)
        replay = _reconcile_operation_key(state, clean_op_key, fp)
        if replay is not None:
            return replay

        pcr = state.setdefault("porch_cloth_rescue", {"last_rescued_date": None, "rescue_count": 0, "last_event": None})
        if days_since_last_rescue is not None:
            eff_days = int(days_since_last_rescue)
        else:
            last_d = _parse_iso_date_safe(pcr.get("last_rescued_date"))
            cur_d = _parse_iso_date_safe(ctx["date_str"])
            eff_days = PORCH_CLOTH_RESCUE_COOLDOWN_DAYS if (last_d is None or cur_d is None) else max(0, (cur_d - last_d).days)

        outcome = _compute_porch_rescue_outcome(
            neighbor_is_home=neighbor_is_home,
            weather=eff_weather,
            days_since_last_rescue=eff_days,
            cloth_label_cn=clean_cloth,
        )
        if outcome["rescued"]:
            pcr["last_rescued_date"] = str(ctx["date_str"])
            pcr["rescue_count"] = int(pcr.get("rescue_count") or 0) + 1
        pcr["last_event"] = {
            **copy.deepcopy(outcome),
            "settled_at": now_str,
        }

        receipt = {
            "ok": True,
            **outcome,
            "last_rescued_date": pcr.get("last_rescued_date"),
            "rescue_count": int(pcr.get("rescue_count") or 0),
            "settled_at": now_str,
            "idempotent_replay": False,
            "operation_key": clean_op_key,
            "zero_write": False,
            "llm_calls": 0,
        }
        _store_operation_receipt(state, clean_op_key, fp, receipt)
        _commit_state(raw_root, state, now_str)
    return receipt


def stamp_station_postmark(
    day_root: Path | str,
    *,
    spot_id: str = "river_pier",
    press_strength: str = "steady",
    close_notebook_immediately: bool = False,
    elapsed_seconds_before_close: Optional[float] = None,
    actor_side: str = "partner",
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Ch.120 §三: Station chipped-corner rubber stamp with 90s ink drying & opposite-page mirror imprint."""
    side = _normalize_author_side(actor_side)
    clean_op_key = _validate_operation_key(operation_key)
    raw_spot = "river_pier" if (spot_id is None or str(spot_id).strip() == "") else spot_id
    norm_spot = _normalize_spot_id(raw_spot, allow_away=False, default="")
    if norm_spot not in VALID_SPOT_IDS:
        raise V05LivingTownError(400, "INVALID_SPOT_ID", f"Unknown spot_id: {spot_id!r}")
    if not isinstance(press_strength, str) or press_strength.strip() not in VALID_STAMP_STRENGTHS:
        raise V05LivingTownError(
            400,
            "INVALID_FIELDS",
            f"Field 'press_strength' must be one of {VALID_STAMP_STRENGTHS}, got {press_strength!r}",
        )
    norm_strength = press_strength.strip()
    if not isinstance(close_notebook_immediately, bool):
        raise V05LivingTownError(400, "INVALID_FIELDS", "Field 'close_notebook_immediately' must be a boolean")
    if elapsed_seconds_before_close is not None:
        if (
            isinstance(elapsed_seconds_before_close, bool)
            or not isinstance(elapsed_seconds_before_close, (int, float))
            or float(elapsed_seconds_before_close) < 0.0
        ):
            raise V05LivingTownError(
                400,
                "INVALID_FIELDS",
                "Field 'elapsed_seconds_before_close' must be a non-negative number",
            )

    raw_root, _resolved_root = _assert_town_paths_safe(day_root)
    now_dt = _parse_now(now_iso)
    now_str = _format_iso(now_dt)
    ctx = _extract_world_context_zero_write(raw_root, now_dt)
    theme = str(ctx["theme"])

    fp = _tx.payload_fingerprint({
        "op": "stamp_station_postmark",
        "spot_id": norm_spot,
        "press_strength": norm_strength,
        "close_notebook_immediately": close_notebook_immediately,
        "elapsed_seconds_before_close": elapsed_seconds_before_close,
        "actor_side": side,
    })

    strength_meta = {
        "light": ("faint_missing_ink", "按轻了一点，左下角磕缺的橡皮纪念章边缘发虚缺墨。"),
        "steady": ("crisp_woodgrain", "稳按一秒，左下角磕缺一小口的橡皮风物章木纹清晰端正。"),
        "heavy": ("bleeding_heavy_ink", "重按两秒半，红印泥微洇毛边，纸面墨迹润润的。"),
    }
    ink_impression, strength_note_cn = strength_meta[norm_strength]
    wait_sec = (
        float(elapsed_seconds_before_close)
        if elapsed_seconds_before_close is not None
        else (0.0 if close_notebook_immediately else 0.0)
    )
    closed_before_dry = bool(close_notebook_immediately and wait_sec < float(STATION_STAMP_DRY_SECONDS))
    dried_at_stamp = bool(elapsed_seconds_before_close is not None and wait_sec >= float(STATION_STAMP_DRY_SECONDS))
    moisture = "dry" if dried_at_stamp else "damp"
    open_state = "closed" if close_notebook_immediately else "open"
    mirror_note_cn = (
        "未满 90 秒便立刻合上本子，左边对页蹭出一枚左右反转的淡淡红印泥反印。"
        if closed_before_dry
        else "摊开本子透了一会儿风，纸面没有蹭脏对页。"
    )

    with _tx.state_file_lock(_state_path(raw_root)):
        _assert_town_paths_safe(raw_root)
        state, _ = _load_state_zero_write(raw_root, ctx)
        replay = _reconcile_operation_key(state, clean_op_key, fp)
        if replay is not None:
            return replay

        rev_next = int(state.get("revision", 0)) + 1
        stamp_entry = {
            "stamp_id": f"stamp_{rev_next}_{secrets.token_hex(2)}",
            "spot_id": norm_spot,
            "spot_name_cn": _spot_name_cn(theme, norm_spot, _ctx_topology_by_spot(ctx)),
            "chipped_corner": "bottom_left",
            "chipped_corner_stamp": True,
            "press_strength": norm_strength,
            "ink_impression": ink_impression,
            "close_notebook_immediately": close_notebook_immediately,
            "open_state": open_state,
            "opposite_page_mirror_imprint": closed_before_dry,
            "moisture": moisture,
            "ink_dry": dried_at_stamp,
            "dried_at_stamp": dried_at_stamp,
            "dry_seconds_required": STATION_STAMP_DRY_SECONDS,
            "dry_at": _format_iso(now_dt + timedelta(seconds=STATION_STAMP_DRY_SECONDS)),
            "note_cn": f"{strength_note_cn}{mirror_note_cn}",
            "actor_side": side,
            "stamped_at": now_str,
        }
        stamps = state["third_spaces"].setdefault("station_stamps", [])
        stamps.append(stamp_entry)
        if len(stamps) > MAX_STATION_STAMPS:
            del stamps[:-MAX_STATION_STAMPS]

        receipt = {
            "ok": True,
            "stamp": copy.deepcopy(stamp_entry),
            "opposite_page_mirror_imprint": closed_before_dry,
            "moisture": moisture,
            "dry_seconds_required": STATION_STAMP_DRY_SECONDS,
            "idempotent_replay": False,
            "operation_key": clean_op_key,
            "llm_calls": 0,
        }
        _store_operation_receipt(state, clean_op_key, fp, receipt)
        _commit_state(raw_root, state, now_str)
    return receipt


def snap_four_frame_photobooth(
    day_root: Path | str,
    *,
    split_mode: bool = False,
    actor_side: str = "partner",
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Ch.120 §四: Railway-bridge red-curtain 4-frame monochrome photobooth (2 material units, 5m develop, 1+1 split)."""
    side = _normalize_author_side(actor_side)
    clean_op_key = _validate_operation_key(operation_key)
    if not isinstance(split_mode, bool):
        raise V05LivingTownError(400, "INVALID_FIELDS", "Field 'split_mode' must be a boolean")

    raw_root, _resolved_root = _assert_town_paths_safe(day_root)
    now_dt = _parse_now(now_iso)
    now_str = _format_iso(now_dt)
    ctx = _extract_world_context_zero_write(raw_root, now_dt)

    fp = _tx.payload_fingerprint({
        "op": "snap_four_frame_photobooth",
        "split_mode": split_mode,
        "actor_side": side,
    })

    with _tx.state_file_lock(_state_path(raw_root)):
        _assert_town_paths_safe(raw_root)
        state, _ = _load_state_zero_write(raw_root, ctx)
        replay = _reconcile_operation_key(state, clean_op_key, fp)
        if replay is not None:
            return replay

        pp = state["partner_presence"]
        is_dual = (
            str(pp.get("status") or "") == "walking_together"
            or str(pp.get("presence_state") or "") == "co_walking"
        )
        has_umbrella = bool(pp.get("bringing_umbrella", False))
        weather = str(ctx["weather"])
        rev_next = int(state.get("revision", 0)) + 1

        frames_cn = [
            "第一格：钻进铁道桥下暗红绒布帘，肩并肩挤在小圆凳上试镜头。" if is_dual else "第一格：掀开铁道桥下暗红绒布帘，坐定在小圆凳上试镜头。",
            "第二格：手边斜靠着还带雨汽的长柄伞，红灯毫无预警地闪了第二下。" if (has_umbrella or _is_rainy(weather)) else "第二格：红灯干脆利落连闪，不修图也不重拍，记下此刻真实的围巾褶皱。",
            "第三格：暗红帘底恰好溜过半截巷口小猫的尾巴，黑白相纸如实定格。",
            "第四格：两人对着镜头忍不住笑出声，竖长四格黑白相纸缓缓吐出槽口。" if is_dual else "第四格：伴着铁道桥闷响定格末帧，竖长四格黑白相纸缓缓吐出槽口。",
        ]

        if split_mode:
            upper_half: Optional[str] = "corkboard_pin"
            lower_half: Optional[str] = "booklet_bookmark"
            upper_units = 1
            lower_units = 1
            split_parts = [
                {
                    "part": "upper_half",
                    "placement": "corkboard_pin",
                    "material_units": 1,
                    "label_cn": "上半截四格相纸（钉软木照片板）",
                },
                {
                    "part": "lower_half",
                    "placement": "booklet_bookmark",
                    "material_units": 1,
                    "label_cn": "下半截四格相纸（夹进共读书册当书签）",
                },
            ]
            conservation_total = upper_units + lower_units
            split_op: Optional[str] = "SPLIT_MATERIAL"
        else:
            upper_half = None
            lower_half = None
            upper_units = 0
            lower_units = 0
            split_parts = []
            conservation_total = PHOTOBOOTH_MATERIAL_UNITS
            split_op = None

        strip_entry = {
            "strip_id": f"photo_{rev_next}_{secrets.token_hex(2)}",
            "spot_id": "river_pier",
            "location_cn": "铁道桥下红绒帘四格黑白快照亭",
            "curtain_color": "dark_red_velvet",
            "filter_mode": "monochrome_4frame",
            "retake_allowed": False,
            "frame_count": 4,
            "frames_cn": frames_cn,
            "dual_walk": is_dual,
            "material_units": PHOTOBOOTH_MATERIAL_UNITS,
            "develop_minutes": PHOTOBOOTH_DEVELOP_MINUTES,
            "developed": False,
            "develop_progress": 0.0,
            "developed_at": _format_iso(now_dt + timedelta(minutes=PHOTOBOOTH_DEVELOP_MINUTES)),
            "split_mode": split_mode,
            "split_operation": split_op,
            "upper_half": upper_half,
            "lower_half": lower_half,
            "upper_half_units": upper_units,
            "lower_half_units": lower_units,
            "split_parts": split_parts,
            "conservation_total_units": conservation_total,
            "conservation_ok": (conservation_total == PHOTOBOOTH_MATERIAL_UNITS),
            "actor_side": side,
            "snapped_at": now_str,
        }
        strips = state["third_spaces"].setdefault("photobooth_strips", [])
        strips.append(strip_entry)
        if len(strips) > MAX_PHOTOBOOTH_STRIPS:
            del strips[:-MAX_PHOTOBOOTH_STRIPS]

        receipt = {
            "ok": True,
            "strip": copy.deepcopy(strip_entry),
            "material_units": PHOTOBOOTH_MATERIAL_UNITS,
            "develop_minutes": PHOTOBOOTH_DEVELOP_MINUTES,
            "split_mode": split_mode,
            "upper_half": upper_half,
            "lower_half": lower_half,
            "conservation_total_units": conservation_total,
            "conservation_ok": True,
            "idempotent_replay": False,
            "operation_key": clean_op_key,
            "llm_calls": 0,
        }
        _store_operation_receipt(state, clean_op_key, fp, receipt)
        _commit_state(raw_root, state, now_str)
    return receipt


_NON_TOWN_INDOOR_PLACES: frozenset[str] = frozenset(
    {
        "away",
        "away_outside",
        "bedroom",
        "living",
        "living_room",
        "study",
        "study_nook",
        "kitchen",
        "kitchenette",
        "bathroom",
        "entryway",
        "desk",
        "desk_inner",
        "window_side",
        "room",
        "office",
        "museum",
        "cinema",
        "hospital",
        "subway",
        "home/bedroom",
        "home/living",
        "home/living_room",
        "home/study",
        "home/study_nook",
        "home/kitchen",
        "home/kitchenette",
        "home/entryway",
    }
)


def record_subject_outing_transition(
    day_root: Path | str,
    *,
    target_spot_id: str,
    from_spot: Optional[str] = None,
    carried_heavy_count: int = 0,
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Ch.117 & Ch.114/127: Record subject slope walk transition, mossy shortcuts & midway umbrella check."""
    if not isinstance(target_spot_id, str) or not target_spot_id.strip():
        return {"ok": False, "skipped": True, "reason_code": "NON_TOWN_INDOOR_PLACE", "llm_calls": 0}

    raw_key = target_spot_id.strip().lower()
    if raw_key in _NON_TOWN_INDOOR_PLACES:
        return {"ok": False, "skipped": True, "reason_code": "NON_TOWN_INDOOR_PLACE", "llm_calls": 0}
    if "/" in raw_key:
        p_part, a_part = raw_key.split("/", 1)
        if p_part.strip() == "home" and a_part.strip() not in ("porch", "yard", "veranda", "balcony"):
            return {"ok": False, "skipped": True, "reason_code": "NON_TOWN_INDOOR_PLACE", "llm_calls": 0}

    norm_target = _normalize_spot_id(raw_key, allow_away=False, default="")
    if norm_target not in VALID_SPOT_IDS:
        return {"ok": False, "skipped": True, "reason_code": "NON_TOWN_INDOOR_PLACE", "llm_calls": 0}

    eff_heavy = (
        max(0, int(carried_heavy_count))
        if isinstance(carried_heavy_count, int) and not isinstance(carried_heavy_count, bool)
        else 0
    )
    clean_op_key = _validate_operation_key(operation_key)
    raw_root, resolved_root = _assert_town_paths_safe(day_root)
    barrier = _load_town_forget_barrier_readonly(raw_root, resolved_root)
    if bool(barrier.get("fail_closed")):
        return {
            "ok": False,
            "skipped": True,
            "barrier_fail_closed": True,
            "reason_code": str(barrier.get("integrity_code") or "FORGET_BARRIER_FAIL_CLOSED"),
            "llm_calls": 0,
        }

    active_root = raw_root if _state_path(raw_root).is_file() else resolved_root
    now_dt = _parse_now(now_iso)
    now_str = _format_iso(now_dt)
    ctx = _extract_world_context_zero_write(active_root, now_dt)
    theme = str(ctx["theme"])
    weather = str(ctx["weather"])

    fp = _tx.payload_fingerprint(
        {
            "op": "record_subject_outing_transition",
            "from_spot": str(from_spot or "").strip().lower(),
            "target_spot_id": norm_target,
            "carried_heavy_count": eff_heavy,
        }
    )

    if clean_op_key is not None:
        pre_state, _ = _load_state_zero_write(active_root, ctx)
        replay = _reconcile_operation_key(pre_state, clean_op_key, fp)
        if replay is not None:
            return replay

    pre_state, _ = _load_state_zero_write(active_root, ctx)
    prev_spot = str(_resolve_ta_presence(pre_state, ctx)["location_id"])
    if isinstance(from_spot, str) and from_spot.strip():
        cand_from = _normalize_spot_id(from_spot.strip().lower(), allow_away=False, default="")
        if cand_from in VALID_SPOT_IDS and cand_from != prev_spot:
            with _tx.state_file_lock(_state_path(active_root)):
                seed_state, _ = _load_state_zero_write(active_root, ctx)
                seed_state["ta_state"]["location_id"] = cand_from
                seed_state["ta_state"]["raw_location_id"] = cand_from
                seed_state["ta_state"]["updated_at"] = now_str
                _commit_state(active_root, seed_state, now_str)
            pre_state, _ = _load_state_zero_write(active_root, ctx)
            prev_spot = cand_from

    subj_res = set_subject_town_state(
        active_root,
        ta_location_id=raw_key if _SAFE_SPOT_ID_RE.fullmatch(raw_key) else norm_target,
        carried_heavy_count=eff_heavy,
        now_iso=now_str,
    )
    walk_info = dict(subj_res.get("walk") or _compute_walk_between(pre_state, prev_spot, norm_target, carried_heavy_count=eff_heavy))
    shortcut_unlocked = subj_res.get("shortcut_unlocked")
    newly_unlocked_shortcuts: list[dict[str, Any]] = (
        [copy.deepcopy(dict(shortcut_unlocked))] if isinstance(shortcut_unlocked, Mapping) else []
    )

    elev_from = int(SPOT_ELEVATION_SPECS[prev_spot]["elevation_m"])
    elev_to = int(SPOT_ELEVATION_SPECS[norm_target]["elevation_m"])
    elev_delta_m = int(elev_to - elev_from)
    if elev_delta_m > 0:
        mapped_body_tag = "uphill_strain"
    elif elev_delta_m < 0:
        mapped_body_tag = "downhill_breeze_in_collar"
    else:
        mapped_body_tag = "level"

    midway_umbrella_met = False
    reunion_record: dict[str, Any] = {
        "met_midway": False,
        "meet_node": None,
        "remaining_ratio": 1.0,
        "ta_from_spot": None,
        "partner_target_spot": None,
        "note_cn": "",
        "occurred_at": None,
    }

    with _tx.state_file_lock(_state_path(active_root)):
        state, _ = _load_state_zero_write(active_root, ctx)
        pp = state["partner_presence"]
        ta_p = _resolve_ta_presence(state, ctx)
        p_loc = _normalize_spot_id(pp.get("location_id"), allow_away=True, default="home")
        was_together = (
            str(pp.get("status") or "") == "walking_together"
            or str(pp.get("presence_state") or "") == "co_walking"
        )
        partner_outdoors_in_town = (p_loc in VALID_SPOT_IDS and p_loc != "home")
        rainy = _is_rainy(weather)
        can_reunite = (
            rainy
            and partner_outdoors_in_town
            and bool(pp.get("bringing_umbrella", False))
            and not was_together
            and not bool(ta_p.get("refusal_lock_active"))
            and not bool(ta_p.get("solo_walk_lock"))
            and prev_spot != norm_target
            and (
                norm_target == "home"
                or norm_target == p_loc
                or prev_spot == p_loc
                or p_loc in _adjacent_spots_for(norm_target)
                or p_loc in _adjacent_spots_for(prev_spot)
            )
        )
        if can_reunite:
            progress = ta_p.get("returning_home_progress")
            if progress is None:
                progress = 0.45
            route_origin = prev_spot if norm_target == "home" else norm_target
            reunion_raw = fabric.check_midway_umbrella_reunion(
                partner_departing_from_home=True,
                subject_route=(route_origin, "home"),
                subject_progress_ratio=float(progress),
                pre_agreed_together=False,
            )
            midway_umbrella_met = bool(reunion_raw.get("met_midway"))
            if midway_umbrella_met:
                reunion_note = "雨中半路巷口正好迎面碰上，伞往中间偏了一点，剩下半段路并肩慢慢走。"
                reunion_record = {
                    "met_midway": True,
                    "meet_node": reunion_raw["meet_node"],
                    "remaining_ratio": float(reunion_raw["remaining_ratio"]),
                    "ta_from_spot": prev_spot,
                    "partner_target_spot": p_loc,
                    "note_cn": reunion_note,
                    "occurred_at": now_str,
                }
                state["last_umbrella_reunion"] = reunion_record

        receipt: dict[str, Any] = {
            "ok": True,
            "skipped": False,
            "from_spot": prev_spot,
            "target_spot_id": norm_target,
            "target_spot_name_cn": _spot_name_cn(theme, norm_target, _ctx_topology_by_spot(ctx)),
            "from_elevation_m": elev_from,
            "from_z_elev": elev_from,
            "elevation_m": elev_to,
            "z_elev": elev_to,
            "elevation_delta_m": elev_delta_m,
            "walk_seconds": int(walk_info["walk_seconds"]),
            "body_tag": mapped_body_tag,
            "walk": walk_info,
            "newly_unlocked_shortcuts": newly_unlocked_shortcuts,
            "shortcut_unlocked": shortcut_unlocked,
            "midway_umbrella_met": midway_umbrella_met,
            "umbrella_reunion": reunion_record,
            "ta_presence": _resolve_ta_presence(state, ctx),
            "idempotent_replay": False,
            "llm_calls": 0,
        }
        if clean_op_key is not None:
            receipt["operation_key"] = clean_op_key
            _store_operation_receipt(state, clean_op_key, fp, receipt)
        if midway_umbrella_met or clean_op_key is not None:
            _commit_state(active_root, state, now_str)

    return receipt


def settle_dynamic_item_consumption(
    day_root: Path | str,
    item_doc: Optional[Mapping[str, Any]] = None,
    *,
    operation_key: Optional[str] = None,
    idempotency_key: Optional[str] = None,
    now_iso: Optional[str] = None,
    **extra_fields: Any,
) -> dict[str, Any]:
    """Idempotently settle dynamic item sensory tasting into lived memory (llm_calls == 0)."""
    raw_root = Path(day_root)
    try:
        resolved_root = _instance_paths.resolve_instance_paths(raw_root).day_root
    except Exception:
        resolved_root = raw_root

    if _has_symlink_in_town_paths(raw_root, resolved_root):
        return {
            "ok": False,
            "settled": False,
            "duplicate": False,
            "blocked": True,
            "reason_code": "UNSAFE_SYMLINK",
            "zero_write": True,
            "llm_calls": 0,
        }

    barrier = _load_town_forget_barrier_readonly(raw_root, resolved_root)
    if bool(barrier.get("fail_closed")):
        return {
            "ok": False,
            "settled": False,
            "duplicate": False,
            "blocked": True,
            "reason_code": str(barrier.get("integrity_code") or "FORGET_BARRIER_FAIL_CLOSED"),
            "zero_write": True,
            "llm_calls": 0,
        }

    source: dict[str, Any] = {}
    if isinstance(item_doc, Mapping):
        source.update(dict(item_doc))
    if extra_fields:
        source.update(extra_fields)
    for nested_k in ("sensory_profile", "item_meta", "matter_profile"):
        nested_v = source.get(nested_k)
        if isinstance(nested_v, Mapping):
            for nk, nv in nested_v.items():
                source.setdefault(nk, nv)

    freshness = str(source.get("freshness") or "fresh").strip().lower()
    if freshness == "spoiled":
        return {
            "ok": False,
            "settled": False,
            "duplicate": False,
            "blocked": False,
            "reason_code": "ITEM_SPOILED",
            "zero_write": True,
            "llm_calls": 0,
        }

    item_id = _strip_emojis_and_ctrl(
        str(source.get("item_id") or source.get("catalog_item_id") or source.get("object_id") or ""),
        96,
    )
    if not item_id:
        return {
            "ok": False,
            "settled": False,
            "duplicate": False,
            "blocked": False,
            "reason_code": "ITEM_ID_REQUIRED",
            "zero_write": True,
            "llm_calls": 0,
        }

    name_cn = _strip_emojis_and_ctrl(
        str(source.get("name_cn") or source.get("title_cn") or source.get("name") or item_id),
        80,
    ) or item_id
    store_id = _strip_emojis_and_ctrl(str(source.get("store_id") or source.get("venue_id") or ""), 64)
    aroma_cn = _strip_emojis_and_ctrl(str(source.get("aroma_cn") or ""), 80)
    taste_note_cn = _strip_emojis_and_ctrl(str(source.get("taste_note_cn") or ""), 120)
    sweetness_cn = _strip_emojis_and_ctrl(str(source.get("sweetness_cn") or ""), 40)
    warmth_cn = _strip_emojis_and_ctrl(str(source.get("warmth_cn") or ""), 40)

    raw_ings = source.get("ingredients_cn")
    if isinstance(raw_ings, str):
        ing_joined = _strip_emojis_and_ctrl(raw_ings, 160)
    elif isinstance(raw_ings, Sequence) and not isinstance(raw_ings, (bytes, bytearray)):
        ing_parts = [_strip_emojis_and_ctrl(str(x), 40) for x in raw_ings if str(x or "").strip()][:8]
        ing_joined = "、".join(p for p in ing_parts if p)
    else:
        ing_joined = ""

    for check_txt in (name_cn, aroma_cn, taste_note_cn, sweetness_cn, warmth_cn, ing_joined):
        if check_txt and _contains_meat_or_seafood(check_txt):
            return {
                "ok": False,
                "settled": False,
                "duplicate": False,
                "blocked": True,
                "reason_code": "NON_VEGETARIAN_ITEM",
                "zero_write": True,
                "llm_calls": 0,
            }

    raw_op_k = operation_key or idempotency_key or source.get("operation_key")
    clean_op_k = _strip_emojis_and_ctrl(str(raw_op_k), 128) if isinstance(raw_op_k, str) and raw_op_k.strip() else None

    now_dt = _parse_now(now_iso)
    now_str = _format_iso(now_dt)
    local_date = now_dt.strftime("%Y-%m-%d")
    safe_tok = re.sub(r"[^A-Za-z0-9._-]+", "_", item_id).strip("_")[:48] or "item"
    sha_short = hashlib.sha256(
        f"{item_id}|{name_cn}|{aroma_cn}|{taste_note_cn}".encode("utf-8")
    ).hexdigest()[:8]
    episode_key = (
        f"dyn_item:{re.sub(r'[^A-Za-z0-9._:-]+', '_', clean_op_k)[:80]}"
        if clean_op_k
        else f"dyn_item:{local_date}:{safe_tok}:{sha_short}"
    )

    receipt_path = resolved_root / "life" / "dynamic_item_consumption_receipts.json"
    if receipt_path.parent.is_symlink() or receipt_path.is_symlink():
        return {
            "ok": False,
            "settled": False,
            "duplicate": False,
            "blocked": True,
            "reason_code": "UNSAFE_SYMLINK",
            "zero_write": True,
            "llm_calls": 0,
        }

    dedup_key = clean_op_k or episode_key
    existing_doc = _read_json_safe(receipt_path) or {}
    existing_map = existing_doc.get("receipts") if isinstance(existing_doc.get("receipts"), Mapping) else existing_doc
    if isinstance(existing_map, Mapping) and (dedup_key in existing_map or episode_key in existing_map):
        prev = existing_map.get(dedup_key) or existing_map.get(episode_key) or {}
        return {
            "ok": True,
            "settled": False,
            "deduped": True,
            "duplicate": True,
            "idempotent_replay": True,
            "blocked": False,
            "operation_key": clean_op_k,
            "episode_key": episode_key,
            "memory_id": str(prev.get("memory_id") or "") if isinstance(prev, Mapping) else "",
            "domain": "v09_world_event",
            "llm_calls": 0,
        }

    lead = f"在{store_id}尝了「{name_cn}」" if store_id else f"尝了「{name_cn}」"
    parts = [lead]
    if aroma_cn:
        parts.append(f"香气是{aroma_cn}")
    if taste_note_cn:
        parts.append(f"口感{taste_note_cn}")
    if sweetness_cn:
        parts.append(f"甜度{sweetness_cn}")
    if warmth_cn:
        parts.append(f"温度{warmth_cn}")
    if ing_joined:
        parts.append(f"用料有{ing_joined}")
    detail = "，".join(parts)[:600]
    gist = f"尝过「{name_cn}」" + (f"：{aroma_cn}" if aroma_cn else "") + (
        f"，{taste_note_cn}" if taste_note_cn else ""
    )
    refs: list[tuple[str, str]] = [("item_id", item_id)]
    if store_id:
        refs.append(("store_id", store_id))

    try:
        from components.life.scripts import lived_memory_sink as _sink
    except ImportError:
        import lived_memory_sink as _sink  # type: ignore[no-redef]

    sink_res = _sink.emit_lived_episode_safe(
        resolved_root,
        _sink.LivedEpisodeEvent(
            episode_key=episode_key,
            domain="v09_world_event",
            topic=f"尝鲜：{name_cn}"[:100],
            exact_detail=detail,
            gist_summary=gist[:240],
            occurred_at=now_str,
            emotional_salience=0.47,
            affect_kind="affect_pulse",
            affect_intensity=38,
            shared=True,
            source_refs=tuple(refs),
        ),
        now_iso=now_str,
    )
    if sink_res.get("blocked"):
        return {
            "ok": False,
            "settled": False,
            "duplicate": False,
            "blocked": True,
            "reason_code": str(sink_res.get("reason") or "FORGET_BARRIER_BLOCKED"),
            "operation_key": clean_op_k,
            "episode_key": episode_key,
            "domain": "v09_world_event",
            "zero_write": True,
            "llm_calls": 0,
        }

    if sink_res.get("ok"):
        with _tx.state_file_lock(receipt_path):
            cur_doc = _read_json_safe(receipt_path)
            receipts_dict: dict[str, Any] = {}
            if isinstance(cur_doc, Mapping):
                if isinstance(cur_doc.get("receipts"), Mapping):
                    receipts_dict = dict(cur_doc["receipts"])
                else:
                    receipts_dict = {
                        k: v for k, v in cur_doc.items() if isinstance(v, Mapping)
                    }
            entry_rec = {
                "memory_id": str(sink_res.get("memory_id") or ""),
                "domain": "v09_world_event",
                "settled_at": now_str,
                "item_id": item_id,
                "operation_key": clean_op_k,
            }
            receipts_dict[episode_key] = entry_rec
            if clean_op_k:
                receipts_dict[clean_op_k] = entry_rec
            _atomic_write_json(
                resolved_root,
                receipt_path,
                {"updated_at": now_str, "receipts": receipts_dict},
            )

    return {
        "ok": bool(sink_res.get("ok")),
        "settled": bool(sink_res.get("recorded")),
        "deduped": bool(sink_res.get("deduped")),
        "duplicate": False,
        "idempotent_replay": False,
        "blocked": False,
        "operation_key": clean_op_k,
        "episode_key": episode_key,
        "memory_id": sink_res.get("memory_id"),
        "domain": "v09_world_event",
        "stores": sink_res.get("stores", {}),
        "llm_calls": 0,
    }


def _guard_moment_mutation_paths_and_barrier(day_root: Path | str) -> tuple[Path, Path, Path]:
    raw_root, resolved_root = _assert_town_paths_safe(day_root)
    if _has_symlink_in_town_paths(raw_root, resolved_root):
        raise V05LivingTownError(400, "UNSAFE_SYMLINK", "Unsafe symlink detected in town or life path")
    barrier = _load_town_forget_barrier_readonly(raw_root, resolved_root)
    if bool(barrier.get("fail_closed")):
        raise V05LivingTownError(
            409,
            str(barrier.get("integrity_code") or "FORGET_BARRIER_FAIL_CLOSED"),
            "Forget barrier is fail-closed",
        )
    active_root = raw_root if _state_path(raw_root).is_file() else resolved_root
    return raw_root, resolved_root, active_root


def _validate_optional_plant_safe_text(
    value: Any,
    *,
    field_name: str,
    max_len: int = 96,
    default_text: str = "",
) -> str:
    if value is None or (isinstance(value, str) and not value.strip()):
        return default_text
    if not isinstance(value, str):
        raise V05LivingTownError(400, "INVALID_FIELDS", f"{field_name} must be a string")
    cleaned = _strip_emojis_and_ctrl(value, max_len)
    if not cleaned:
        return default_text
    if _contains_meat_or_seafood(cleaned):
        raise V05LivingTownError(400, "NON_VEGETARIAN_CONTENT", f"{field_name} contains non-vegetarian terms")
    return cleaned


def bench_two_min_pause(
    day_root: Path | str,
    *,
    spot_id: Optional[str] = "convenience_store",
    venue_id: Optional[str] = None,
    drink_label_cn: Optional[str] = None,
    rejoin_stroll: bool = True,
    note_cn: Optional[str] = None,
    actor_side: str = "partner",
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """M25: Convenience-store warm-drink bench 2-minute rest & spontaneous stroll rejoin."""
    side = _normalize_author_side(actor_side)
    clean_op_key = _validate_operation_key(operation_key)
    if not isinstance(rejoin_stroll, bool):
        raise V05LivingTownError(400, "INVALID_FIELDS", "rejoin_stroll must be a boolean")
    raw_spot = str(venue_id or spot_id or "convenience_store").strip().lower()
    if not raw_spot or not _SAFE_SPOT_ID_RE.fullmatch(raw_spot):
        raise V05LivingTownError(400, "INVALID_SPOT_ID", f"Invalid spot_id/venue_id: {raw_spot!r}")
    norm_spot = _normalize_spot_id(raw_spot, default="")
    if norm_spot not in VALID_SPOT_IDS:
        raise V05LivingTownError(400, "INVALID_SPOT_ID", f"Unknown spot_id: {raw_spot!r}")

    clean_drink = _validate_optional_plant_safe_text(
        drink_label_cn,
        field_name="drink_label_cn",
        max_len=36,
        default_text="罐装热焙麦茶",
    )
    clean_note = _validate_optional_plant_safe_text(
        note_cn,
        field_name="note_cn",
        max_len=96,
        default_text=f"在便利店门外长椅捧着{clean_drink}歇脚两分钟，暖意缓过来后自然接回散步节奏。",
    )

    _, resolved_root, active_root = _guard_moment_mutation_paths_and_barrier(day_root)
    now_dt = _parse_now(now_iso)
    now_str = _format_iso(now_dt)
    ctx = _extract_world_context_zero_write(active_root, now_dt)

    fp = _tx.payload_fingerprint({
        "op": "bench_two_min_pause",
        "spot_id": norm_spot,
        "venue_id": raw_spot,
        "drink_label_cn": clean_drink,
        "rejoin_stroll": rejoin_stroll,
        "actor_side": side,
    })

    with _tx.state_file_lock(_state_path(active_root)):
        _assert_town_paths_safe(active_root)
        state, _ = _load_state_zero_write(active_root, ctx)
        replay = _reconcile_operation_key(state, clean_op_key, fp)
        if replay is not None:
            return replay

        ta_p = _resolve_ta_presence(state, ctx)
        ta_locked = bool(
            ta_p.get("solo_walk_lock")
            or ta_p.get("resting")
            or ta_p.get("sleeping")
            or ta_p.get("sick")
            or ta_p.get("refusal_lock_active")
        )
        stroll_rejoined = bool(rejoin_stroll and not ta_locked)
        pp = state["partner_presence"]
        if side == "partner":
            pp["location_id"] = norm_spot
            pp["raw_location_id"] = raw_spot
            pp["updated_at"] = now_str
            if stroll_rejoined:
                pp["status"] = "walking_together"
                pp["presence_state"] = "co_walking"
                pp["dual_walk"] = True
                pp["guest_mode"] = "dual_walk"
                pp["companion_note"] = clean_note[:80]

        tms = state.setdefault("town_moments_state", {})
        count_next = int(tms.get("bench_pause_count", 0)) + 1
        tms["bench_pause_count"] = count_next
        pause_entry = {
            "moment_id": "M25",
            "spot_id": norm_spot,
            "venue_id": raw_spot,
            "pause_seconds": BENCH_TWO_MIN_PAUSE_SECONDS,
            "pause_minutes": 2,
            "drink_label_cn": clean_drink,
            "stroll_rejoined": stroll_rejoined,
            "impatience_penalty": 0,
            "actor_side": side,
            "note_cn": clean_note,
            "paused_at": now_str,
        }
        tms["last_bench_pause"] = pause_entry

        receipt: dict[str, Any] = {
            "ok": True,
            "moment_id": "M25",
            "pause_seconds": BENCH_TWO_MIN_PAUSE_SECONDS,
            "pause_minutes": 2,
            "spot_id": norm_spot,
            "venue_id": raw_spot,
            "drink_label_cn": clean_drink,
            "stroll_rejoined": stroll_rejoined,
            "impatience_penalty": 0,
            "bench_pause": copy.deepcopy(pause_entry),
            "idempotent_replay": False,
            "operation_key": clean_op_key,
            "llm_calls": 0,
        }
        if side == "subject" and (resolved_root / "data" / "body").exists():
            try:
                from components.phone import somatic_comfort_view as _scv
                receipt["somatic_warmth_pulse"] = _scv.apply_thermal_drink_or_food_pulse(
                    resolved_root,
                    warmth_effect="warming",
                    item_title=clean_drink,
                    freshness="fresh",
                    operation_key=(f"m25_bench:{clean_op_key}" if clean_op_key else None),
                    now_iso=now_str,
                )
            except Exception:
                pass
        _store_operation_receipt(state, clean_op_key, fp, receipt)
        _commit_state(active_root, state, now_str)
    return receipt


def use_town_footbath(
    day_root: Path | str,
    *,
    spot_id: Optional[str] = "river_pier",
    duration_minutes: int = 10,
    note_cn: Optional[str] = None,
    actor_side: str = "subject",
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """M29: Warm footbath spot recovering foot warmth + rising steam in cool weather + optional somatic pulse."""
    side = _normalize_author_side(actor_side)
    clean_op_key = _validate_operation_key(operation_key)
    if isinstance(duration_minutes, bool) or not isinstance(duration_minutes, int) or duration_minutes < 1 or duration_minutes > 60:
        raise V05LivingTownError(400, "INVALID_FIELDS", "duration_minutes must be an integer in [1, 60]")
    norm_spot = _normalize_spot_id(spot_id or "river_pier", default="")
    if norm_spot not in VALID_SPOT_IDS:
        raise V05LivingTownError(400, "INVALID_SPOT_ID", f"Unknown spot_id: {spot_id!r}")

    _, resolved_root, active_root = _guard_moment_mutation_paths_and_barrier(day_root)
    now_dt = _parse_now(now_iso)
    now_str = _format_iso(now_dt)
    ctx = _extract_world_context_zero_write(active_root, now_dt)
    season = str(ctx.get("season") or "autumn").strip().lower()
    weather = str(ctx.get("weather") or "clear").strip().lower()
    hour = int(ctx.get("hour", 10))
    cool_weather = bool(
        season in ("autumn", "winter")
        or weather in ("snow", "breezy_cool", "rain", "drizzle", "fog", "coastal_mist", "cold_clear")
        or hour >= 19
        or hour < 8
    )
    default_note = (
        "石砌暖足汤池面浮起一层细白热气，坐下泡一会儿脚背就暖透了。"
        if cool_weather
        else "木檐下的浅石暖足池水色清澈温润，泡了一会儿双脚轻松暖和。"
    )
    clean_note = _validate_optional_plant_safe_text(
        note_cn,
        field_name="note_cn",
        max_len=96,
        default_text=default_note,
    )

    fp = _tx.payload_fingerprint({
        "op": "use_town_footbath",
        "spot_id": norm_spot,
        "duration_minutes": duration_minutes,
        "actor_side": side,
    })

    with _tx.state_file_lock(_state_path(active_root)):
        _assert_town_paths_safe(active_root)
        state, _ = _load_state_zero_write(active_root, ctx)
        replay = _reconcile_operation_key(state, clean_op_key, fp)
        if replay is not None:
            return replay

        somatic_pulse: Optional[dict[str, Any]] = None
        if side == "subject" or (resolved_root / "data" / "body").exists() or (resolved_root / "phone" / "somatic_comfort.json").exists():
            try:
                from components.phone import somatic_comfort_view as _scv
                somatic_pulse = _scv.apply_thermal_drink_or_food_pulse(
                    resolved_root,
                    warmth_effect="warming",
                    item_title="石砌暖足汤热流",
                    freshness="fresh",
                    operation_key=(f"m29_footbath:{clean_op_key}" if clean_op_key else None),
                    now_iso=now_str,
                )
            except Exception:
                somatic_pulse = None

        tms = state.setdefault("town_moments_state", {})
        use_next = int(tms.get("footbath_count", 0)) + 1
        tms["footbath_count"] = use_next
        tms["foot_warmth_recovered"] = True
        fb_entry = {
            "moment_id": "M29",
            "spot_id": norm_spot,
            "duration_minutes": duration_minutes,
            "foot_warmth_recovered": True,
            "rising_steam_visible": cool_weather,
            "actor_side": side,
            "note_cn": clean_note,
            "used_at": now_str,
        }
        tms["last_footbath"] = fb_entry

        receipt = {
            "ok": True,
            "moment_id": "M29",
            "spot_id": norm_spot,
            "duration_minutes": duration_minutes,
            "foot_warmth_recovered": True,
            "rising_steam_visible": cool_weather,
            "somatic_warmth_pulse": somatic_pulse,
            "footbath": copy.deepcopy(fb_entry),
            "idempotent_replay": False,
            "operation_key": clean_op_key,
            "llm_calls": 0,
        }
        _store_operation_receipt(state, clean_op_key, fp, receipt)
        _commit_state(active_root, state, now_str)
    return receipt


def borrow_shop_umbrella(
    day_root: Path | str,
    *,
    venue_id: Optional[str] = None,
    spot_id: Optional[str] = None,
    note_cn: Optional[str] = None,
    actor_side: str = "subject",
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """M30: Borrow a shop umbrella on a rainy day -> loaned_umbrella_venue_id (zero guilt/debt)."""
    side = _normalize_author_side(actor_side)
    clean_op_key = _validate_operation_key(operation_key)
    raw_venue = str(venue_id or spot_id or "bakery_corner").strip().lower()
    if not raw_venue or not _SAFE_SPOT_ID_RE.fullmatch(raw_venue):
        raise V05LivingTownError(400, "INVALID_SPOT_ID", f"Invalid venue_id: {raw_venue!r}")
    norm_spot = _normalize_spot_id(raw_venue, default="")
    if raw_venue not in VALID_UMBRELLA_VENUES and norm_spot not in VALID_UMBRELLA_VENUES:
        raise V05LivingTownError(400, "INVALID_SPOT_ID", f"Unsupported umbrella venue: {raw_venue!r}")
    eff_venue = raw_venue if raw_venue in VALID_UMBRELLA_VENUES else norm_spot

    clean_note = _validate_optional_plant_safe_text(
        note_cn,
        field_name="note_cn",
        max_len=96,
        default_text="雨天顺手借走铺门伞筒里的竹柄旧伞，等天晴顺路捎回即可，全无催促与人情负担。",
    )

    _, _, active_root = _guard_moment_mutation_paths_and_barrier(day_root)
    now_dt = _parse_now(now_iso)
    now_str = _format_iso(now_dt)
    ctx = _extract_world_context_zero_write(active_root, now_dt)
    weather = str(ctx.get("weather") or "clear").strip().lower()

    fp = _tx.payload_fingerprint({
        "op": "borrow_shop_umbrella",
        "venue_id": eff_venue,
        "actor_side": side,
    })

    with _tx.state_file_lock(_state_path(active_root)):
        _assert_town_paths_safe(active_root)
        state, _ = _load_state_zero_write(active_root, ctx)
        replay = _reconcile_operation_key(state, clean_op_key, fp)
        if replay is not None:
            return replay

        if not _is_rainy(weather):
            raise V05LivingTownError(
                409,
                "UMBRELLA_NOT_NEEDED_CLEAR_SKY",
                "当前并未落雨，无需借用铺门备用雨伞。",
            )
        tms = state.setdefault("town_moments_state", {})
        cur_loan = tms.get("loaned_umbrella_venue_id")
        if cur_loan and cur_loan != eff_venue:
            raise V05LivingTownError(
                409,
                "UMBRELLA_ALREADY_BORROWED",
                f"手上已有一把从 {cur_loan} 借来的旧伞，顺路归还后再借即可。",
            )

        tms["loaned_umbrella_venue_id"] = eff_venue
        tms["loaned_umbrella_borrowed_at"] = now_str
        ev = {
            "moment_id": "M30",
            "op": "borrow",
            "loaned_umbrella_venue_id": eff_venue,
            "spot_id": norm_spot,
            "zero_guilt_debt": True,
            "guilt_penalty": 0,
            "debt_score": 0,
            "actor_side": side,
            "note_cn": clean_note,
            "occurred_at": now_str,
        }
        tms["last_umbrella_event"] = ev
        if side == "partner":
            state["partner_presence"]["bringing_umbrella"] = True

        receipt = {
            "ok": True,
            "moment_id": "M30",
            "op": "borrow",
            "loaned_umbrella_venue_id": eff_venue,
            "spot_id": norm_spot,
            "zero_guilt_debt": True,
            "guilt_penalty": 0,
            "debt_score": 0,
            "event": copy.deepcopy(ev),
            "idempotent_replay": False,
            "operation_key": clean_op_key,
            "llm_calls": 0,
        }
        _store_operation_receipt(state, clean_op_key, fp, receipt)
        _commit_state(active_root, state, now_str)
    return receipt


def return_shop_umbrella(
    day_root: Path | str,
    *,
    venue_id: Optional[str] = None,
    spot_id: Optional[str] = None,
    note_cn: Optional[str] = None,
    actor_side: str = "subject",
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """M30: Return borrowed shop umbrella on next clear/passing visit (zero guilt/debt)."""
    side = _normalize_author_side(actor_side)
    clean_op_key = _validate_operation_key(operation_key)
    req_venue_raw = str(venue_id or spot_id or "").strip().lower()
    if req_venue_raw and not _SAFE_SPOT_ID_RE.fullmatch(req_venue_raw):
        raise V05LivingTownError(400, "INVALID_SPOT_ID", f"Invalid venue_id: {req_venue_raw!r}")

    clean_note = _validate_optional_plant_safe_text(
        note_cn,
        field_name="note_cn",
        max_len=96,
        default_text="天色放晴顺路把借来的旧伞放回铺门伞筒，店主笑着点点头。",
    )

    _, _, active_root = _guard_moment_mutation_paths_and_barrier(day_root)
    now_dt = _parse_now(now_iso)
    now_str = _format_iso(now_dt)
    ctx = _extract_world_context_zero_write(active_root, now_dt)
    weather = str(ctx.get("weather") or "clear").strip().lower()

    fp = _tx.payload_fingerprint({
        "op": "return_shop_umbrella",
        "venue_id": req_venue_raw,
        "actor_side": side,
    })

    with _tx.state_file_lock(_state_path(active_root)):
        _assert_town_paths_safe(active_root)
        state, _ = _load_state_zero_write(active_root, ctx)
        replay = _reconcile_operation_key(state, clean_op_key, fp)
        if replay is not None:
            return replay

        tms = state.setdefault("town_moments_state", {})
        cur_loan = tms.get("loaned_umbrella_venue_id")
        if not cur_loan:
            raise V05LivingTownError(
                409,
                "NO_LOANED_UMBRELLA",
                "当前没有借用中的铺门雨伞。",
            )
        if req_venue_raw and req_venue_raw != cur_loan:
            if _normalize_spot_id(req_venue_raw, default="") != _normalize_spot_id(cur_loan, default="__none__"):
                raise V05LivingTownError(
                    409,
                    "UMBRELLA_VENUE_MISMATCH",
                    f"这把旧伞是从 {cur_loan} 借出的，顺路经过原铺面再归还即可。",
                )

        returned_venue = str(cur_loan)
        norm_spot = _normalize_spot_id(returned_venue, default="bakery_corner")
        tms["loaned_umbrella_venue_id"] = None
        tms["loaned_umbrella_borrowed_at"] = None
        ret_count = int(tms.get("loaned_umbrella_return_count", 0)) + 1
        tms["loaned_umbrella_return_count"] = ret_count

        spot_to_reg = {
            "bakery_corner": "auntie_lin",
            "old_bookshop": "uncle_zhou",
            "coin_laundromat": "student_chen",
            "river_pier": "keeper_he",
        }
        reg_id = spot_to_reg.get(norm_spot)
        if reg_id and reg_id in state["regulars"]:
            cur_th = str(state["regulars"][reg_id].get("open_thread") or "")
            if cur_th and ("umbrella" in cur_th.lower() or "伞" in cur_th):
                state["regulars"][reg_id]["open_thread"] = None

        ev = {
            "moment_id": "M30",
            "op": "return",
            "returned_venue_id": returned_venue,
            "loaned_umbrella_venue_id": None,
            "spot_id": norm_spot,
            "returned_on_clear_visit": not _is_rainy(weather),
            "return_count": ret_count,
            "zero_guilt_debt": True,
            "guilt_penalty": 0,
            "debt_score": 0,
            "actor_side": side,
            "note_cn": clean_note,
            "occurred_at": now_str,
        }
        tms["last_umbrella_event"] = ev

        receipt = {
            "ok": True,
            "moment_id": "M30",
            "op": "return",
            "returned_venue_id": returned_venue,
            "loaned_umbrella_venue_id": None,
            "returned_on_clear_visit": not _is_rainy(weather),
            "return_count": ret_count,
            "zero_guilt_debt": True,
            "guilt_penalty": 0,
            "debt_score": 0,
            "event": copy.deepcopy(ev),
            "idempotent_replay": False,
            "operation_key": clean_op_key,
            "llm_calls": 0,
        }
        _store_operation_receipt(state, clean_op_key, fp, receipt)
        _commit_state(active_root, state, now_str)
    return receipt


def unlock_shortcut_from_curio_note(
    day_root: Path | str,
    *,
    shortcut_id: Optional[str] = None,
    book_title: Optional[str] = None,
    margin_note_cn: Optional[str] = None,
    spot_id: Optional[str] = "old_bookshop",
    actor_side: str = "subject",
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """M34: Secondhand bookshop/curio pencil margin note unlocking a hidden moss_* stone-step shortcut."""
    side = _normalize_author_side(actor_side)
    clean_op_key = _validate_operation_key(operation_key)
    norm_spot = _normalize_spot_id(spot_id or "old_bookshop", default="")
    if norm_spot not in VALID_SPOT_IDS:
        raise V05LivingTownError(400, "INVALID_SPOT_ID", f"Unknown spot_id: {spot_id!r}")

    shortcut_lookup: dict[str, tuple[tuple[str, str], dict[str, Any]]] = {
        str(spec["shortcut_id"]): (edge, spec)
        for edge, spec in ADJACENT_EDGE_SPECS.items()
    }
    preferred_order = (
        "moss_bookshop_overlook",
        "moss_grove_overlook",
        "moss_bookshop_grove",
        "moss_bakery_bookshop",
        "moss_bakery_pier",
        "moss_laundromat_pier",
        "moss_home_bakery",
        "moss_home_laundromat",
    )

    req_sid: Optional[str] = None
    if shortcut_id is not None and str(shortcut_id).strip():
        req_sid = str(shortcut_id).strip()
        if req_sid not in shortcut_lookup:
            raise V05LivingTownError(400, "INVALID_SHORTCUT_ID", f"Unknown moss_* shortcut_id: {req_sid!r}")

    clean_title = _validate_optional_plant_safe_text(
        book_title,
        field_name="book_title",
        max_len=48,
        default_text="地方风物旧画册",
    )
    clean_margin = _validate_optional_plant_safe_text(
        margin_note_cn,
        field_name="margin_note_cn",
        max_len=120,
        default_text="前人在旧书页边用铅笔淡写：绕过旧书铺后老电线杆，青苔石阶近道直通坡顶眺望台。",
    )

    _, _, active_root = _guard_moment_mutation_paths_and_barrier(day_root)
    now_dt = _parse_now(now_iso)
    now_str = _format_iso(now_dt)
    ctx = _extract_world_context_zero_write(active_root, now_dt)

    fp = _tx.payload_fingerprint({
        "op": "unlock_shortcut_from_curio_note",
        "shortcut_id": req_sid or "auto",
        "book_title": clean_title,
        "margin_note_cn": clean_margin,
        "actor_side": side,
    })

    with _tx.state_file_lock(_state_path(active_root)):
        _assert_town_paths_safe(active_root)
        state, _ = _load_state_zero_write(active_root, ctx)
        replay = _reconcile_operation_key(state, clean_op_key, fp)
        if replay is not None:
            return replay

        existing_ids = {
            str(item.get("shortcut_id") or "")
            for item in state.get("discovered_shortcuts", [])
            if isinstance(item, Mapping)
        }
        chosen_sid = req_sid
        if chosen_sid is None:
            for cand_sid in preferred_order:
                if cand_sid not in existing_ids:
                    chosen_sid = cand_sid
                    break
            if chosen_sid is None:
                chosen_sid = "moss_bookshop_overlook"

        edge, edge_spec = shortcut_lookup[chosen_sid]
        ekey = _edge_key(edge[0], edge[1])
        counts = state.setdefault("edge_walk_counts", {})
        counts[ekey] = max(2, int(counts.get(ekey, 0)))

        newly_unlocked = chosen_sid not in existing_ids
        shortcut_entry = {
            "shortcut_id": chosen_sid,
            "edge": [edge[0], edge[1]],
            "name_cn": str(edge_spec["shortcut_name_cn"]),
            "unlocked_via": "curio_margin_pencil_note",
            "source_spot_id": norm_spot,
            "book_title": clean_title,
            "margin_note_cn": clean_margin,
            "walk_count": counts[ekey],
            "unlocked_at": now_str,
        }
        if newly_unlocked:
            state.setdefault("discovered_shortcuts", []).append(shortcut_entry)
        else:
            for item in state.get("discovered_shortcuts", []):
                if isinstance(item, Mapping) and item.get("shortcut_id") == chosen_sid:
                    if isinstance(item, dict):
                        item.setdefault("unlocked_via", "curio_margin_pencil_note")
                        item["margin_note_cn"] = clean_margin
                        shortcut_entry = copy.deepcopy(item)
                    break

        tms = state.setdefault("town_moments_state", {})
        curio_list = tms.setdefault("curio_unlocked_shortcuts", [])
        if chosen_sid not in curio_list:
            curio_list.append(chosen_sid)
        tms["last_curio_note"] = {
            "moment_id": "M34",
            "shortcut_id": chosen_sid,
            "book_title": clean_title,
            "margin_note_cn": clean_margin,
            "spot_id": norm_spot,
            "actor_side": side,
            "unlocked_at": now_str,
        }

        walk_after = _compute_walk_between(state, edge[0], edge[1])
        receipt = {
            "ok": True,
            "moment_id": "M34",
            "shortcut_id": chosen_sid,
            "newly_unlocked": newly_unlocked,
            "shortcut": copy.deepcopy(shortcut_entry),
            "walk_preview": walk_after,
            "discovered_shortcut_ids": [
                str(it.get("shortcut_id"))
                for it in state.get("discovered_shortcuts", [])
                if isinstance(it, Mapping) and it.get("shortcut_id")
            ],
            "idempotent_replay": False,
            "operation_key": clean_op_key,
            "llm_calls": 0,
        }
        _store_operation_receipt(state, clean_op_key, fp, receipt)
        _commit_state(active_root, state, now_str)
    return receipt


def interact_town_moment(
    day_root: Path | str,
    *,
    moment_kind: str,
    spot_id: Optional[str] = None,
    venue_id: Optional[str] = None,
    choice: Optional[str] = None,
    drink_label_cn: Optional[str] = None,
    rejoin_stroll: bool = True,
    duration_minutes: int = 10,
    shortcut_id: Optional[str] = None,
    book_title: Optional[str] = None,
    margin_note_cn: Optional[str] = None,
    note_cn: Optional[str] = None,
    actor_side: str = "partner",
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Unified dispatcher for Town Vitality Moments (M20/M25/M29/M30/M32/M33/M34)."""
    if not isinstance(moment_kind, str) or not moment_kind.strip():
        raise V05LivingTownError(400, "INVALID_FIELDS", "moment_kind must be a non-empty string")
    kind = moment_kind.strip().lower()

    if kind in ("bench_two_min_pause", "m25", "convenience_bench"):
        return bench_two_min_pause(
            day_root,
            spot_id=spot_id,
            venue_id=venue_id,
            drink_label_cn=drink_label_cn,
            rejoin_stroll=rejoin_stroll,
            note_cn=note_cn,
            actor_side=actor_side,
            operation_key=operation_key,
            now_iso=now_iso,
        )
    if kind in ("footbath", "use_town_footbath", "m29"):
        return use_town_footbath(
            day_root,
            spot_id=spot_id or "river_pier",
            duration_minutes=duration_minutes,
            note_cn=note_cn,
            actor_side=actor_side,
            operation_key=operation_key,
            now_iso=now_iso,
        )
    if kind in ("borrow_shop_umbrella", "m30_borrow"):
        return borrow_shop_umbrella(
            day_root,
            venue_id=venue_id,
            spot_id=spot_id,
            note_cn=note_cn,
            actor_side=actor_side,
            operation_key=operation_key,
            now_iso=now_iso,
        )
    if kind in ("return_shop_umbrella", "m30_return"):
        return return_shop_umbrella(
            day_root,
            venue_id=venue_id,
            spot_id=spot_id,
            note_cn=note_cn,
            actor_side=actor_side,
            operation_key=operation_key,
            now_iso=now_iso,
        )
    if kind in ("unlock_shortcut_from_curio_note", "curio_shortcut", "m34"):
        return unlock_shortcut_from_curio_note(
            day_root,
            shortcut_id=shortcut_id,
            book_title=book_title,
            margin_note_cn=margin_note_cn,
            spot_id=spot_id or "old_bookshop",
            actor_side=actor_side,
            operation_key=operation_key,
            now_iso=now_iso,
        )

    side = _normalize_author_side(actor_side)
    clean_op_key = _validate_operation_key(operation_key)
    _, _, active_root = _guard_moment_mutation_paths_and_barrier(day_root)
    now_dt = _parse_now(now_iso)
    now_str = _format_iso(now_dt)
    ctx = _extract_world_context_zero_write(active_root, now_dt)

    if kind in ("railway_crossing", "crossing_barrier", "m20"):
        norm_spot = _normalize_spot_id(spot_id or "river_pier", default="")
        if norm_spot not in VALID_SPOT_IDS:
            raise V05LivingTownError(400, "INVALID_SPOT_ID", f"Unknown spot_id: {spot_id!r}")
        train_cn = "叮当降杆声后，两节黄绿相间的海风慢行电车稳稳驶过道口，安静等栏杆抬起一共九十秒。"
        clean_note = _validate_optional_plant_safe_text(
            note_cn,
            field_name="note_cn",
            max_len=96,
            default_text=train_cn,
        )
        fp = _tx.payload_fingerprint({
            "op": "interact_town_moment",
            "moment_kind": "railway_crossing",
            "spot_id": norm_spot,
            "actor_side": side,
        })
        with _tx.state_file_lock(_state_path(active_root)):
            _assert_town_paths_safe(active_root)
            state, _ = _load_state_zero_write(active_root, ctx)
            replay = _reconcile_operation_key(state, clean_op_key, fp)
            if replay is not None:
                return replay
            tms = state.setdefault("town_moments_state", {})
            p_cnt = int(tms.get("crossing_pause_count", 0)) + 1
            tms["crossing_pause_count"] = p_cnt
            entry = {
                "moment_id": "M20",
                "spot_id": norm_spot,
                "crossing_barrier_wait_s": CROSSING_BARRIER_WAIT_SECONDS,
                "train_cars_passing_cn": train_cn,
                "calm_wait": True,
                "frustration_penalty": 0,
                "impatience_penalty": 0,
                "actor_side": side,
                "note_cn": clean_note,
                "paused_at": now_str,
            }
            tms["last_crossing_pause"] = entry
            receipt = {
                "ok": True,
                "moment_id": "M20",
                "crossing_barrier_wait_s": CROSSING_BARRIER_WAIT_SECONDS,
                "train_cars_passing_cn": train_cn,
                "calm_wait": True,
                "frustration_penalty": 0,
                "impatience_penalty": 0,
                "crossing_pause": copy.deepcopy(entry),
                "idempotent_replay": False,
                "operation_key": clean_op_key,
                "llm_calls": 0,
            }
            _store_operation_receipt(state, clean_op_key, fp, receipt)
            _commit_state(active_root, state, now_str)
        return receipt

    if kind in ("damp_park_bench", "post_rain_bench", "m32"):
        eff_choice = str(choice or "wipe_handkerchief").strip().lower()
        if eff_choice not in VALID_DAMP_BENCH_CHOICES:
            raise V05LivingTownError(
                400,
                "INVALID_CHOICE",
                f"choice must be one of {VALID_DAMP_BENCH_CHOICES}, got {choice!r}",
            )
        norm_spot = _normalize_spot_id(spot_id or "blank_grove", default="")
        if norm_spot not in VALID_SPOT_IDS:
            raise V05LivingTownError(400, "INVALID_SPOT_ID", f"Unknown spot_id: {spot_id!r}")
        default_res_cn = (
            "掏出棉布手帕轻轻擦干木长椅水珠，树荫下风气清爽怡人。"
            if eff_choice == "wipe_handkerchief"
            else "顺步挪进旁侧干爽遮雨木亭落座，避开湿椅面安稳歇脚。"
        )
        clean_note = _validate_optional_plant_safe_text(
            note_cn,
            field_name="note_cn",
            max_len=96,
            default_text=default_res_cn,
        )
        fp = _tx.payload_fingerprint({
            "op": "interact_town_moment",
            "moment_kind": "damp_park_bench",
            "choice": eff_choice,
            "spot_id": norm_spot,
            "actor_side": side,
        })
        with _tx.state_file_lock(_state_path(active_root)):
            _assert_town_paths_safe(active_root)
            state, _ = _load_state_zero_write(active_root, ctx)
            replay = _reconcile_operation_key(state, clean_op_key, fp)
            if replay is not None:
                return replay
            strata_cur = _project_ground_strata(state, ctx)
            min_since_rain = _compute_minutes_since_rain_cleared(state, ctx, strata_cur, now_dt)
            was_damp = bool(
                not _is_rainy(str(ctx["weather"]))
                and min_since_rain is not None
                and 0.0 <= min_since_rain <= float(POST_RAIN_DAMP_BENCH_MINUTES)
            )
            tms = state.setdefault("town_moments_state", {})
            res_entry = {
                "moment_id": "M32",
                "spot_id": norm_spot,
                "choice": eff_choice,
                "bench_was_damp": was_damp,
                "seat_dry_ready": True,
                "shifted_to_pavilion": (eff_choice == "shift_dry_pavilion"),
                "wiped_with_handkerchief": (eff_choice == "wipe_handkerchief"),
                "actor_side": side,
                "note_cn": clean_note,
                "resolved_at": now_str,
            }
            tms["last_damp_bench_action"] = res_entry
            receipt = {
                "ok": True,
                "moment_id": "M32",
                "choice": eff_choice,
                "bench_was_damp": was_damp,
                "seat_dry_ready": True,
                "resolution": copy.deepcopy(res_entry),
                "idempotent_replay": False,
                "operation_key": clean_op_key,
                "llm_calls": 0,
            }
            _store_operation_receipt(state, clean_op_key, fp, receipt)
            _commit_state(active_root, state, now_str)
        return receipt

    if kind in ("missed_market_chalk_trace", "missed_morning_market", "m33"):
        norm_spot = _normalize_spot_id(spot_id or "blank_grove", default="")
        if norm_spot not in VALID_SPOT_IDS:
            raise V05LivingTownError(400, "INVALID_SPOT_ID", f"Unknown spot_id: {spot_id!r}")
        trace_cn = "青石板边还留着早市没被冲净的白粉笔小箭头，老树旁叠着两只空木菜筐与干爽竹叶。"
        clean_note = _validate_optional_plant_safe_text(
            note_cn,
            field_name="note_cn",
            max_len=96,
            default_text=trace_cn,
        )
        fp = _tx.payload_fingerprint({
            "op": "interact_town_moment",
            "moment_kind": "missed_market_chalk_trace",
            "spot_id": norm_spot,
            "actor_side": side,
        })
        with _tx.state_file_lock(_state_path(active_root)):
            _assert_town_paths_safe(active_root)
            state, _ = _load_state_zero_write(active_root, ctx)
            replay = _reconcile_operation_key(state, clean_op_key, fp)
            if replay is not None:
                return replay
            tms = state.setdefault("town_moments_state", {})
            tms["missed_market_date"] = str(ctx["date_str"])
            obs_entry = {
                "moment_id": "M33",
                "spot_id": norm_spot,
                "chalk_arrows_visible": True,
                "leftover_crate_visible": True,
                "guilt_penalty": 0,
                "chalk_trace_cn": trace_cn,
                "actor_side": side,
                "note_cn": clean_note,
                "observed_at": now_str,
            }
            tms["last_market_trace_seen"] = obs_entry
            receipt = {
                "ok": True,
                "moment_id": "M33",
                "chalk_arrows_visible": True,
                "leftover_crate_visible": True,
                "guilt_penalty": 0,
                "chalk_trace_cn": trace_cn,
                "observation": copy.deepcopy(obs_entry),
                "idempotent_replay": False,
                "operation_key": clean_op_key,
                "llm_calls": 0,
            }
            _store_operation_receipt(state, clean_op_key, fp, receipt)
            _commit_state(active_root, state, now_str)
        return receipt

    raise V05LivingTownError(400, "INVALID_MOMENT_KIND", f"Unknown moment_kind: {moment_kind!r}")


# ---------------------------------------------------------------------------
# Wave 60-B: Desire Arc Witnesses (Keeper Obsession Challenges, Plant-Based
#            Street Temptations, Act 4 Secret-Grove & Act 5 Plaza Milestones)
# ---------------------------------------------------------------------------


def attempt_keeper_desire_challenge(
    day_root: Path | str,
    *,
    regular_id: str,
    desire_id: str = "",
    challenge_mode: str = "swap_offer",
    swap_item_ref: str = "",
    book_id: str = "",
    note_cn: str = "",
    actor_side: str = "partner",
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Act 2: Connect desire arc with keeper obsessions, drifting_bookbox clues & swap/courtesy unlock."""
    side = _normalize_author_side(actor_side)
    clean_op_key = _validate_operation_key(operation_key)

    rid = _strip_emojis_and_ctrl(str(regular_id or ""), 48).lower()
    if rid not in KEEPER_OBSESSION_BY_REGULAR_ID:
        raise V05LivingTownError(400, "INVALID_REGULAR_ID", f"Unknown keeper regular_id: {regular_id!r}")

    mode = _strip_emojis_and_ctrl(str(challenge_mode or "swap_offer"), 32).lower()
    if mode not in VALID_KEEPER_CHALLENGE_MODES:
        raise V05LivingTownError(
            400,
            "INVALID_FIELDS",
            f"challenge_mode must be one of {VALID_KEEPER_CHALLENGE_MODES}, got {challenge_mode!r}",
        )

    clean_desire_id = _validate_plant_and_pronoun_safe_text(
        desire_id, field_name="desire_id", max_len=64, default_text=""
    )
    clean_swap_ref = _validate_plant_and_pronoun_safe_text(
        swap_item_ref, field_name="swap_item_ref", max_len=96, default_text=""
    )
    clean_book_id = _validate_plant_and_pronoun_safe_text(
        book_id, field_name="book_id", max_len=64, default_text=""
    )
    clean_note = _validate_plant_and_pronoun_safe_text(
        note_cn, field_name="note_cn", max_len=120, default_text=""
    )

    _, _resolved_root, active_root = _guard_moment_mutation_paths_and_barrier(day_root)
    now_dt = _parse_now(now_iso)
    now_str = _format_iso(now_dt)
    ctx = _extract_world_context_zero_write(active_root, now_dt)

    fp = _tx.payload_fingerprint({
        "op": "attempt_keeper_desire_challenge",
        "regular_id": rid,
        "desire_id": clean_desire_id,
        "challenge_mode": mode,
        "swap_item_ref": clean_swap_ref,
        "book_id": clean_book_id,
        "actor_side": side,
    })

    with _tx.state_file_lock(_state_path(active_root)):
        _assert_town_paths_safe(active_root)
        state, _ = _load_state_zero_write(active_root, ctx)
        replay = _reconcile_operation_key(state, clean_op_key, fp)
        if replay is not None:
            return replay

        bp = REGULAR_BY_ID[rid]
        reg_row = state["regulars"][rid]
        base_obs = _sanitize_keeper_obsession_dict(
            rid,
            reg_row.get("keeper_obsession") if isinstance(reg_row.get("keeper_obsession"), Mapping) else None,
        ) or copy.deepcopy(KEEPER_OBSESSION_BY_REGULAR_ID[rid])
        fam_tier = _resolve_regular_familiarity_tier(reg_row)
        allowed_swaps = [str(r) for r in (base_obs.get("swap_item_refs") or ())]
        swap_want_cn = str(base_obs.get("swap_want_cn") or "")
        reserved_title = str(base_obs.get("reserved_item_title_cn") or KEEPER_SELF_RESERVED_DISPLAY_CN)
        keeper_name = str(bp["name_cn"])

        unlocked = False
        clue_revealed = False
        matched_book_id: Optional[str] = None
        status = "declined_self_reserved"
        reason_code = KEEPER_SELF_RESERVED_CODE
        outcome_cn = ""

        if mode == "cash_bid":
            outcome_cn = (
                f"{keeper_name}摆手婉拒了加价：{reserved_title}只凭「{swap_want_cn}」以物易物或熟客相让。"
            )
        elif mode == "bookbox_clue":
            box = state.get("drifting_bookbox") if isinstance(state.get("drifting_bookbox"), list) else []
            chosen_book: Optional[Mapping[str, Any]] = None
            if clean_book_id:
                for brow in box:
                    if isinstance(brow, Mapping) and str(brow.get("book_id") or "") == clean_book_id:
                        chosen_book = brow
                        break
            if chosen_book is None and box:
                chosen_book = box[-1] if isinstance(box[-1], Mapping) else None
            if chosen_book is not None:
                matched_book_id = str(chosen_book.get("book_id") or "")
                clue_revealed = True
                reg_row["keeper_obsession_clue_found"] = True
                status = "clue_found"
                reason_code = "CLUE_FOUND"
                outcome_cn = (
                    f"从漂流书箱的页边批注里摸清了{keeper_name}的小私心：对方正留心「{swap_want_cn}」。"
                )
            else:
                status = "no_bookbox_clue"
                reason_code = "NO_BOOKBOX_CLUE"
                outcome_cn = "漂流书箱眼下空着，没翻出与店主私心相关的旧批注。"
        elif mode == "swap_offer":
            if clean_swap_ref and clean_swap_ref in allowed_swaps:
                unlocked = True
                reg_row["keeper_obsession_unlocked"] = True
                reg_row["keeper_obsession_unlocked_at"] = now_str
                status = "unlocked"
                reason_code = "OK"
                outcome_cn = (
                    f"{keeper_name}接过「{clean_swap_ref}」后笑着摘下自留木牌，把「{reserved_title}」割爱相让。"
                )
            else:
                status = "wrong_swap_item"
                reason_code = KEEPER_SELF_RESERVED_CODE
                outcome_cn = (
                    f"{keeper_name}礼貌摇了摇头，这份物件没对上心头所好；对方真正惦记的是「{swap_want_cn}」。"
                )
        elif mode == "courtesy_ask":
            if fam_tier == "close_regular":
                unlocked = True
                reg_row["keeper_obsession_unlocked"] = True
                reg_row["keeper_obsession_unlocked_at"] = now_str
                status = "unlocked"
                reason_code = "OK"
                outcome_cn = (
                    f"念着长久往来的熟稔情分，{keeper_name}爽快摘下木牌，将「{reserved_title}」相让。"
                )
            else:
                status = "familiarity_insufficient"
                reason_code = KEEPER_SELF_RESERVED_CODE
                outcome_cn = (
                    f"与{keeper_name}还停在{fam_tier}的往来阶段，对方仍把「{reserved_title}」留在柜台后。"
                )

        dw = state.setdefault(
            "desire_witnesses",
            {
                "keeper_challenges": [],
                "street_temptations": [],
                "secret_grove_witnesses": [],
                "plaza_milestones": [],
            },
        )
        challenges = dw.setdefault("keeper_challenges", [])
        challenge_id = f"kchal_{rid}_{len(challenges) + 1}_{secrets.token_hex(3)}"
        entry = {
            "challenge_id": challenge_id,
            "regular_id": rid,
            "keeper_regular_id": rid,
            "keeper_name_cn": keeper_name,
            "spot_id": str(base_obs.get("spot_id") or bp["home_spot"]),
            "desire_id": clean_desire_id,
            "challenge_mode": mode,
            "swap_item_ref": clean_swap_ref,
            "book_id": matched_book_id or clean_book_id,
            "status": status,
            "reason_code": reason_code,
            "unlocked": unlocked,
            "clue_revealed": clue_revealed,
            "familiarity_tier": fam_tier,
            "reserved_item_id": str(base_obs.get("reserved_item_id") or ""),
            "reserved_item_title_cn": reserved_title,
            "swap_want_cn": swap_want_cn,
            "outcome_cn": outcome_cn,
            "note_cn": clean_note,
            "actor_side": side,
            "occurred_at": now_str,
        }
        challenges.append(entry)
        if len(challenges) > MAX_KEEPER_DESIRE_CHALLENGES:
            del challenges[:-MAX_KEEPER_DESIRE_CHALLENGES]

        sink_receipt = None
        if unlocked:
            sink_receipt = _emit_town_lived_episode(
                active_root,
                episode_key=f"v05_town:keeper_challenge:{challenge_id}",
                topic="keeper_obsession_unlocked",
                exact_detail=outcome_cn,
                gist_summary=f"解开{keeper_name}的自留私心「{reserved_title}」",
                occurred_at=now_str,
                emotional_salience=0.64,
                affect_kind="pride",
                affect_intensity=55,
                shared=True,
                source_refs=(("v05_living_town", challenge_id),),
            )

        receipt = {
            "ok": True,
            "idempotent_replay": False,
            "challenge_id": challenge_id,
            "status": status,
            "reason_code": reason_code,
            "unlocked": unlocked,
            "clue_revealed": clue_revealed,
            "swap_want_cn": swap_want_cn,
            "swap_item_refs": allowed_swaps if (clue_revealed or unlocked) else [],
            "challenge": copy.deepcopy(entry),
            "memory_sink": sink_receipt,
            "llm_calls": 0,
        }
        _store_operation_receipt(state, clean_op_key, fp, receipt)
        _commit_state(active_root, state, now_str)
    return receipt


def record_street_temptation_witness(
    day_root: Path | str,
    *,
    temptation_id: Optional[str] = None,
    item_name_cn: Optional[str] = None,
    spot_id: Optional[str] = None,
    outcome: str = "resisted",
    desire_id: str = "",
    price_jpy: Optional[int] = None,
    note_cn: str = "",
    actor_side: str = "partner",
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Act 1 / ongoing: Record a 100% plant-based street food/drink temptation witness."""
    side = _normalize_author_side(actor_side)
    clean_op_key = _validate_operation_key(operation_key)

    norm_outcome = _strip_emojis_and_ctrl(str(outcome or "resisted"), 32).lower()
    if norm_outcome not in VALID_TEMPTATION_OUTCOMES:
        raise V05LivingTownError(
            400,
            "INVALID_FIELDS",
            f"outcome must be one of {VALID_TEMPTATION_OUTCOMES}, got {outcome!r}",
        )

    tpl: Optional[Mapping[str, Any]] = None
    clean_tid = ""
    if temptation_id is not None and str(temptation_id).strip():
        clean_tid = _strip_emojis_and_ctrl(str(temptation_id), 48).lower()
        tpl = PLANT_BASED_STREET_TEMPTATION_BY_ID.get(clean_tid)
        if tpl is None:
            raise V05LivingTownError(400, "INVALID_TEMPTATION_ID", f"Unknown temptation_id: {temptation_id!r}")

    if item_name_cn is not None and str(item_name_cn).strip():
        clean_item = _validate_plant_and_pronoun_safe_text(
            item_name_cn, field_name="item_name_cn", max_len=40, required=True
        )
    elif tpl is not None:
        clean_item = str(tpl["item_name_cn"])
    else:
        tpl = PLANT_BASED_STREET_TEMPTATIONS[0]
        clean_tid = str(tpl["temptation_id"])
        clean_item = str(tpl["item_name_cn"])

    raw_spot = spot_id if (spot_id is not None and str(spot_id).strip()) else (
        str(tpl["spot_id"]) if tpl is not None else "bakery_corner"
    )
    norm_spot = _normalize_spot_id(raw_spot, default="")
    if norm_spot not in VALID_SPOT_IDS:
        raise V05LivingTownError(400, "INVALID_SPOT_ID", f"Unknown spot_id: {spot_id!r}")

    if price_jpy is None:
        eff_price = int(tpl["price_jpy"]) if tpl is not None else 220
    else:
        if isinstance(price_jpy, bool) or not isinstance(price_jpy, int) or price_jpy < 0 or price_jpy > 50000:
            raise V05LivingTownError(400, "INVALID_FIELDS", "price_jpy must be an integer between 0 and 50000")
        eff_price = int(price_jpy)

    clean_desire_id = _validate_plant_and_pronoun_safe_text(
        desire_id, field_name="desire_id", max_len=64, default_text=""
    )
    default_note_map = {
        "spotted": f"路过街角闻到刚出炉的{clean_item}，忍不住多停了半步。",
        "resisted": f"站在{clean_item}摊前咽了咽口水，最终还是为了长线预算稳住了脚步。",
        "slipped_up": f"没抵住{clean_item}的热香破戒买了一份，拎着纸袋回屋心里有点虚。",
        "partner_treat": f"对方顺手买了一份{clean_item}一起分着吃，预算也没伤筋动骨。",
    }
    clean_note = _validate_plant_and_pronoun_safe_text(
        note_cn,
        field_name="note_cn",
        max_len=120,
        default_text=default_note_map[norm_outcome],
    )

    _, _resolved_root, active_root = _guard_moment_mutation_paths_and_barrier(day_root)
    now_dt = _parse_now(now_iso)
    now_str = _format_iso(now_dt)
    ctx = _extract_world_context_zero_write(active_root, now_dt)
    theme = str(ctx.get("theme") or "coastal")

    fp = _tx.payload_fingerprint({
        "op": "record_street_temptation_witness",
        "temptation_id": clean_tid or "custom",
        "item_name_cn": clean_item,
        "spot_id": norm_spot,
        "outcome": norm_outcome,
        "desire_id": clean_desire_id,
        "price_jpy": eff_price,
        "actor_side": side,
    })

    with _tx.state_file_lock(_state_path(active_root)):
        _assert_town_paths_safe(active_root)
        state, _ = _load_state_zero_write(active_root, ctx)
        replay = _reconcile_operation_key(state, clean_op_key, fp)
        if replay is not None:
            return replay

        dw = state.setdefault(
            "desire_witnesses",
            {
                "keeper_challenges": [],
                "street_temptations": [],
                "secret_grove_witnesses": [],
                "plaza_milestones": [],
            },
        )
        tlist = dw.setdefault("street_temptations", [])
        witness_id = f"tempt_{len(tlist) + 1}_{secrets.token_hex(3)}"
        entry = {
            "witness_id": witness_id,
            "temptation_id": clean_tid or "custom_plant_based",
            "item_name_cn": clean_item,
            "plant_based": True,
            "spot_id": norm_spot,
            "spot_name_cn": _spot_name_cn(theme, norm_spot),
            "price_jpy": eff_price,
            "outcome": norm_outcome,
            "desire_id": clean_desire_id,
            "weather_at_witness": str(ctx.get("weather") or "clear"),
            "note_cn": clean_note,
            "actor_side": side,
            "occurred_at": now_str,
        }
        tlist.append(entry)
        if len(tlist) > MAX_STREET_TEMPTATION_WITNESSES:
            del tlist[:-MAX_STREET_TEMPTATION_WITNESSES]

        receipt = {
            "ok": True,
            "idempotent_replay": False,
            "witness_id": witness_id,
            "plant_based": True,
            "witness": copy.deepcopy(entry),
            "llm_calls": 0,
        }
        _store_operation_receipt(state, clean_op_key, fp, receipt)
        _commit_state(active_root, state, now_str)
    return receipt


def _check_outdoor_desire_calm_and_weather_gate(
    active_root: Path,
    ctx: Mapping[str, Any],
    now_dt: datetime,
    *,
    weather_override: Optional[str] = None,
    check_weather_veto: bool = True,
) -> str:
    """Enforce Calm Gate (quiet day) and Weather Veto zero-write before mutating outdoor desire witnesses."""
    now_str = _format_iso(now_dt)
    today_str = now_dt.strftime("%Y-%m-%d")
    wd_path = active_root.joinpath(*WORLD_DIRECTOR_REL_PATH)
    wd_doc = _read_json_safe(wd_path)
    ds = wd_doc.get("daily_sheet") if isinstance(wd_doc, Mapping) and isinstance(wd_doc.get("daily_sheet"), Mapping) else None
    ds_today = ds if isinstance(ds, Mapping) and str(ds.get("local_date") or "").strip() == today_str else None

    is_quiet_day = False
    if ds_today is not None and isinstance(ds_today.get("is_quiet_day"), bool):
        is_quiet_day = bool(ds_today["is_quiet_day"])
    else:
        wd_mod = _load_world_director_module()
        if wd_mod is not None and hasattr(wd_mod, "read_calm_gate_status_zero_write"):
            try:
                cg_probe = wd_mod.read_calm_gate_status_zero_write(active_root, now_iso=now_str)
                if isinstance(cg_probe, Mapping):
                    if cg_probe.get("barrier_fail_closed"):
                        raise V05LivingTownError(
                            409,
                            str(cg_probe.get("reason_code") or "FORGET_BARRIER_FAIL_CLOSED"),
                            "Forget barrier is fail-closed",
                        )
                    is_quiet_day = bool(cg_probe.get("is_quiet_day"))
            except V05LivingTownError:
                raise
            except Exception:
                pass
        elif isinstance(wd_doc, Mapping):
            cg_doc = wd_doc.get("calm_gate")
            if isinstance(cg_doc, Mapping) and bool(cg_doc.get("is_quiet_day")):
                is_quiet_day = True

    if is_quiet_day:
        raise V05LivingTownError(
            409,
            "CALM_GATE",
            "Outdoor desire witness is paused on a Calm Gate quiet day",
        )

    if weather_override is not None and str(weather_override).strip():
        eff_weather = _strip_emojis_and_ctrl(str(weather_override), 32).lower().replace(" ", "_") or "clear"
    else:
        ctx_weather = _strip_emojis_and_ctrl(str(ctx.get("weather") or "clear"), 32).lower().replace(" ", "_") or "clear"
        if ctx_weather != "clear":
            eff_weather = ctx_weather
        elif ds_today is not None and isinstance(ds_today.get("weather"), str) and ds_today["weather"].strip():
            eff_weather = _strip_emojis_and_ctrl(ds_today["weather"], 32).lower().replace(" ", "_") or "clear"
        else:
            eff_weather = "clear"

    if check_weather_veto and eff_weather in OUTDOOR_DESIRE_VETO_WEATHERS:
        raise V05LivingTownError(
            409,
            "WEATHER_VETO",
            f"Outdoor desire witness is vetoed by weather={eff_weather!r}",
        )
    return eff_weather


def record_secret_grove_desire_witness(
    day_root: Path | str,
    *,
    desire_id: str = "",
    glint_kind: str = "grove_lantern",
    territory_mode: str = "shared_open",
    carried_kind: str = "book",
    note_cn: str = "",
    weather_override: Optional[str] = None,
    actor_side: str = "partner",
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Act 4: Record a secret-grove desire witness linked to blank_grove evolution & territory privacy."""
    side = _normalize_author_side(actor_side)
    clean_op_key = _validate_operation_key(operation_key)

    norm_glint = _strip_emojis_and_ctrl(str(glint_kind or "grove_lantern"), 32).lower()
    if norm_glint not in VALID_SECRET_GROVE_GLINT_KINDS:
        raise V05LivingTownError(
            400,
            "INVALID_FIELDS",
            f"glint_kind must be one of {VALID_SECRET_GROVE_GLINT_KINDS}, got {glint_kind!r}",
        )

    norm_mode = _strip_emojis_and_ctrl(str(territory_mode or "shared_open"), 32).lower()
    if norm_mode not in VALID_TERRITORY_MODES:
        raise V05LivingTownError(
            400,
            "INVALID_FIELDS",
            f"territory_mode must be one of {VALID_TERRITORY_MODES}, got {territory_mode!r}",
        )

    norm_carried = _strip_emojis_and_ctrl(str(carried_kind or "book"), 32).lower() or "book"
    clean_desire_id = _validate_plant_and_pronoun_safe_text(
        desire_id, field_name="desire_id", max_len=64, default_text=""
    )
    clean_note = _validate_plant_and_pronoun_safe_text(
        note_cn,
        field_name="note_cn",
        max_len=120,
        default_text="在老树留白空坪石缝旁记下一处静谧秘境线索。",
    )

    raw_root, resolved_root, active_root = _guard_moment_mutation_paths_and_barrier(day_root)
    barrier = _load_town_forget_barrier_readonly(raw_root, resolved_root)
    if clean_desire_id and _rlf.is_entity_forget_blocked(clean_desire_id, barrier):
        raise V05LivingTownError(409, "FORGET_BARRIER_BLOCKED", "desire_id is blocked by Forget Barrier")

    now_dt = _parse_now(now_iso)
    now_str = _format_iso(now_dt)
    ctx = _extract_world_context_zero_write(active_root, now_dt)
    eff_weather = _check_outdoor_desire_calm_and_weather_gate(
        active_root,
        ctx,
        now_dt,
        weather_override=weather_override,
        check_weather_veto=True,
    )
    theme = str(ctx.get("theme") or "coastal")
    shared_flag = norm_mode != "private_nook"

    fp = _tx.payload_fingerprint({
        "op": "record_secret_grove_desire_witness",
        "desire_id": clean_desire_id,
        "glint_kind": norm_glint,
        "territory_mode": norm_mode,
        "carried_kind": norm_carried,
        "actor_side": side,
    })

    with _tx.state_file_lock(_state_path(active_root)):
        _assert_town_paths_safe(active_root)
        state, _ = _load_state_zero_write(active_root, ctx)
        replay = _reconcile_operation_key(state, clean_op_key, fp)
        if replay is not None:
            return replay

        dw = state.setdefault(
            "desire_witnesses",
            {
                "keeper_challenges": [],
                "street_temptations": [],
                "secret_grove_witnesses": [],
                "plaza_milestones": [],
            },
        )
        slist = dw.setdefault("secret_grove_witnesses", [])
        witness_id = f"grove_w_{len(slist) + 1}_{secrets.token_hex(3)}"
        prov_refs = [r for r in (witness_id, clean_desire_id) if r]

        # Link naturally with blank_grove evolution while preserving full provenance for Forget Barrier
        gs = state.setdefault("ground_strata", {})
        gvisits = gs.setdefault("grove_visits", [])
        gvisits.append({
            "visitor_side": side,
            "carried_kind": norm_carried,
            "note_cn": clean_note if shared_flag else "老树空坪一处安静留白驻足。",
            "visited_at": now_str,
            "witness_id": witness_id,
            "desire_id": clean_desire_id,
            "territory_mode": norm_mode,
            "shared": shared_flag,
            "source_refs": list(prov_refs),
        })
        if len(gvisits) > MAX_GROVE_VISITS:
            del gvisits[:-MAX_GROVE_VISITS]
        grove_evo = _evolve_blank_grove_extended(
            int(ctx.get("days_lived") or 0),
            gvisits,
            weekday=ctx.get("weekday"),
            hour=ctx.get("hour"),
            weather=eff_weather,
        )
        gs["grove_stage"] = grove_evo["grove_stage"]
        gs["grove_outcome_id"] = grove_evo["grove_outcome_id"]

        entry = {
            "witness_id": witness_id,
            "desire_id": clean_desire_id,
            "source_refs": list(prov_refs),
            "spot_id": "blank_grove",
            "spot_name_cn": _spot_name_cn(theme, "blank_grove"),
            "glint_kind": norm_glint,
            "territory_mode": norm_mode,
            "shared": shared_flag,
            "carried_kind": norm_carried,
            "grove_stage": grove_evo["grove_stage"],
            "grove_outcome_id": grove_evo["grove_outcome_id"],
            "weather_at_witness": eff_weather,
            "note_cn": clean_note,
            "actor_side": side,
            "occurred_at": now_str,
        }
        slist.append(entry)
        if len(slist) > MAX_SECRET_GROVE_WITNESSES:
            del slist[:-MAX_SECRET_GROVE_WITNESSES]

        receipt = {
            "ok": True,
            "idempotent_replay": False,
            "witness_id": witness_id,
            "grove_stage": grove_evo["grove_stage"],
            "grove_outcome_id": grove_evo["grove_outcome_id"],
            "witness": copy.deepcopy(entry),
            "llm_calls": 0,
        }
        _store_operation_receipt(state, clean_op_key, fp, receipt)
        _commit_state(active_root, state, now_str)
    return receipt


def record_act5_plaza_milestone_witness(
    day_root: Path | str,
    *,
    milestone_title_cn: str,
    desire_id: str = "",
    spot_id: str = "blank_grove",
    showcase_kind: str = "plaza_gathering",
    eleventh_hour_twist_cn: str = "",
    resolution_note_cn: str = "",
    season_index: int = 1,
    witness_regular_ids: Optional[Sequence[str]] = None,
    weather_override: Optional[str] = None,
    actor_side: str = "partner",
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Act 5: Persist a permanent town plaza/showcase milestone witness & commemorative bulletin record."""
    side = _normalize_author_side(actor_side)
    clean_op_key = _validate_operation_key(operation_key)

    clean_title = _validate_plant_and_pronoun_safe_text(
        milestone_title_cn, field_name="milestone_title_cn", max_len=60, required=True
    )
    clean_desire_id = _validate_plant_and_pronoun_safe_text(
        desire_id, field_name="desire_id", max_len=64, default_text=""
    )
    norm_spot = _normalize_spot_id(spot_id or "blank_grove", default="")
    if norm_spot not in VALID_SPOT_IDS:
        raise V05LivingTownError(400, "INVALID_SPOT_ID", f"Unknown spot_id: {spot_id!r}")

    norm_showcase = _strip_emojis_and_ctrl(str(showcase_kind or "plaza_gathering"), 32).lower()
    if norm_showcase not in VALID_PLAZA_SHOWCASE_KINDS:
        raise V05LivingTownError(
            400,
            "INVALID_FIELDS",
            f"showcase_kind must be one of {VALID_PLAZA_SHOWCASE_KINDS}, got {showcase_kind!r}",
        )

    if isinstance(season_index, bool) or not isinstance(season_index, int) or season_index < 1 or season_index > 99:
        raise V05LivingTownError(400, "INVALID_FIELDS", "season_index must be an integer between 1 and 99")

    clean_twist = _validate_plant_and_pronoun_safe_text(
        eleventh_hour_twist_cn, field_name="eleventh_hour_twist_cn", max_len=120, default_text=""
    )
    clean_resolution = _validate_plant_and_pronoun_safe_text(
        resolution_note_cn,
        field_name="resolution_note_cn",
        max_len=140,
        default_text=f"与街坊一同在空坪点亮纸灯，把「{clean_title}」稳稳留在小镇记忆里。",
    )

    clean_witness_regs: list[str] = []
    if witness_regular_ids is None:
        clean_witness_regs = ["auntie_lin", "uncle_zhou"]
    else:
        if not isinstance(witness_regular_ids, (list, tuple)):
            raise V05LivingTownError(400, "INVALID_FIELDS", "witness_regular_ids must be a list of regular IDs")
        for raw_rid in witness_regular_ids:
            crid = _strip_emojis_and_ctrl(str(raw_rid or ""), 48).lower()
            if crid not in REGULAR_BY_ID:
                raise V05LivingTownError(400, "INVALID_REGULAR_ID", f"Unknown witness regular_id: {raw_rid!r}")
            if crid not in clean_witness_regs:
                clean_witness_regs.append(crid)

    raw_root, resolved_root, active_root = _guard_moment_mutation_paths_and_barrier(day_root)
    barrier = _load_town_forget_barrier_readonly(raw_root, resolved_root)
    if clean_desire_id and _rlf.is_entity_forget_blocked(clean_desire_id, barrier):
        raise V05LivingTownError(409, "FORGET_BARRIER_BLOCKED", "desire_id is blocked by Forget Barrier")

    now_dt = _parse_now(now_iso)
    now_str = _format_iso(now_dt)
    ctx = _extract_world_context_zero_write(active_root, now_dt)
    is_outdoor_showcase = not (
        norm_spot in ("old_bookshop", "bakery_corner", "coin_laundromat", "home")
        and norm_showcase == "bookshop_window"
    )
    eff_weather = _check_outdoor_desire_calm_and_weather_gate(
        active_root,
        ctx,
        now_dt,
        weather_override=weather_override,
        check_weather_veto=is_outdoor_showcase,
    )
    theme = str(ctx.get("theme") or "coastal")

    fp = _tx.payload_fingerprint({
        "op": "record_act5_plaza_milestone_witness",
        "milestone_title_cn": clean_title,
        "desire_id": clean_desire_id,
        "spot_id": norm_spot,
        "showcase_kind": norm_showcase,
        "season_index": season_index,
        "actor_side": side,
    })

    with _tx.state_file_lock(_state_path(active_root)):
        _assert_town_paths_safe(active_root)
        state, _ = _load_state_zero_write(active_root, ctx)
        replay = _reconcile_operation_key(state, clean_op_key, fp)
        if replay is not None:
            return replay

        dw = state.setdefault(
            "desire_witnesses",
            {
                "keeper_challenges": [],
                "street_temptations": [],
                "secret_grove_witnesses": [],
                "plaza_milestones": [],
            },
        )
        plist = dw.setdefault("plaza_milestones", [])
        milestone_id = f"plaza_act5_s{season_index}_{len(plist) + 1}_{secrets.token_hex(3)}"
        prov_refs = [r for r in (milestone_id, clean_desire_id) if r]
        entry = {
            "milestone_id": milestone_id,
            "milestone_title_cn": clean_title,
            "desire_id": clean_desire_id,
            "source_refs": list(prov_refs),
            "spot_id": norm_spot,
            "spot_name_cn": _spot_name_cn(theme, norm_spot),
            "showcase_kind": norm_showcase,
            "eleventh_hour_twist_cn": clean_twist,
            "resolution_note_cn": clean_resolution,
            "season_index": int(season_index),
            "witness_regular_ids": clean_witness_regs,
            "witness_regular_names_cn": [str(REGULAR_BY_ID[r]["name_cn"]) for r in clean_witness_regs],
            "weather_at_witness": eff_weather,
            "permanent_town_mark": True,
            "actor_side": side,
            "occurred_at": now_str,
        }
        plist.append(entry)
        if len(plist) > MAX_PLAZA_MILESTONE_WITNESSES:
            del plist[:-MAX_PLAZA_MILESTONE_WITNESSES]

        # Post a commemorative notice onto the public town bulletin board with full provenance
        notices = state.setdefault("bulletin_followups", _starter_bulletin_followups())
        notice_id = f"notice_{milestone_id}"
        notices.append({
            "notice_id": notice_id,
            "milestone_id": milestone_id,
            "desire_id": clean_desire_id,
            "source_refs": list(prov_refs),
            "title_cn": f"第{season_index}季小镇留念：{clean_title}",
            "created_at": now_str,
            "followups": [
                {
                    "followup_id": f"fu_{secrets.token_hex(3)}",
                    "author_side": side,
                    "followup_cn": clean_resolution,
                    "created_at": now_str,
                }
            ],
        })
        if len(notices) > MAX_BULLETIN_NOTICES:
            del notices[:-MAX_BULLETIN_NOTICES]

        sink_receipt = _emit_town_lived_episode(
            active_root,
            episode_key=f"v05_town:act5_plaza:{milestone_id}",
            topic="act5_plaza_milestone",
            exact_detail=f"第{season_index}季第五幕小镇留念「{clean_title}」：{clean_resolution}",
            gist_summary=f"在小镇留下第{season_index}季里程碑「{clean_title}」",
            occurred_at=now_str,
            emotional_salience=0.75,
            affect_kind="pride",
            affect_intensity=65,
            shared=True,
            source_refs=(("v05_living_town", milestone_id),),
        )
        receipt = {
            "ok": True,
            "idempotent_replay": False,
            "milestone_id": milestone_id,
            "bulletin_notice_id": notice_id,
            "milestone": copy.deepcopy(entry),
            "memory_sink": sink_receipt,
            "llm_calls": 0,
        }
        _store_operation_receipt(state, clean_op_key, fp, receipt)
        _commit_state(active_root, state, now_str)
    return receipt


project = read_living_town_snapshot


__all__ = [
    "ADJACENT_EDGE_SPECS",
    "BOOKBOX_SWAP_MIN_DAYS",
    "BULLETIN_ARCHIVE_DAY",
    "BULLETIN_PROGRESS_DAY",
    "MAX_KEEPER_DESIRE_CHALLENGES",
    "MAX_PLAZA_MILESTONE_WITNESSES",
    "MAX_SECRET_GROVE_WITNESSES",
    "MAX_STREET_TEMPTATION_WITNESSES",
    "PLANT_BASED_STREET_TEMPTATIONS",
    "PLANT_BASED_STREET_TEMPTATION_BY_ID",
    "REGULAR_TOWN_COURTESY_PLAN",
    "SEASONAL_STREET_PROPS",
    "TOWN_BOOKLET_POOL",
    "TOWN_COURTESY_GRANT_TIERS",
    "VALID_KEEPER_CHALLENGE_MODES",
    "VALID_PLAZA_SHOWCASE_KINDS",
    "VALID_SECRET_GROVE_GLINT_KINDS",
    "VALID_TEMPTATION_OUTCOMES",
    "VALID_TERRITORY_MODES",
    "WALK_COUNTER_SPOT_FOR",
    "WALK_FATIGUE_THRESHOLD",
    "WHITELISTED_LOCATION_SLUGS",
    "regular_id_for_venue_zero_write",
    "strip_canonical_location_ids",
    "CORE_SPOT_IDS",
    "DEFAULT_BULLETIN_NOTICE_ID",
    "FAVOR_KIND_LABELS",
    "GROVE_OUTCOME_BY_STAGE_CN",
    "HEAVY_RAIN_WEATHERS",
    "KEEPER_OBSESSION_BY_REGULAR_ID",
    "KEEPER_OBSESSION_PROFILES",
    "KEEPER_SELF_RESERVED_CODE",
    "KEEPER_SELF_RESERVED_DISPLAY_CN",
    "MAX_BOOK_MARGIN_NOTES",
    "MAX_BULLETIN_FOLLOWUPS",
    "MAX_BULLETIN_NOTICES",
    "MAX_DRIFTING_BOOKS",
    "MAX_PARTNER_CARRY_ITEMS",
    "MAX_PARTNER_COMPACT_BYTES",
    "MAX_REGULAR_NOTEBOOK_BYTES",
    "MAX_REGULAR_TASTE_NOTES",
    "NORTH_WALL_IVY_STAGES",
    "PARTNER_PRESENCE_STATES",
    "PARTNER_VALID_LOCATIONS",
    "PHOTOBOOTH_DEVELOP_MINUTES",
    "PHOTOBOOTH_MATERIAL_UNITS",
    "PORCH_CLOTH_RESCUE_COOLDOWN_DAYS",
    "RARE_SPECTACLE_COOLDOWN_DAYS",
    "REGULAR_BLUEPRINTS",
    "REGULAR_BY_ID",
    "SMOKE_KNOB_TIERS",
    "SPOT_ELEVATION_SPECS",
    "STATE_REL_PATH",
    "STATE_SCHEMA",
    "STATION_STAMP_DRY_SECONDS",
    "TASTE_LEARN_THRESHOLD",
    "THEME_SPOT_NAMES",
    "THIRD_SPACE_SPOT_IDS",
    "TIER3_RARE_SPECTACLE_IDS",
    "VALID_DELIVERY_ZONES",
    "VALID_ERRAND_OPS",
    "VALID_FACING_DIRECTIONS",
    "VALID_SPOT_IDS",
    "VALID_STAMP_STRENGTHS",
    "VALID_THEMES",
    "V05LivingTownError",
    "WEATHER_SHIFT_MAX_MINUTES",
    "WORLD_DIRECTOR_REL_PATH",
    "advance_town_pulse",
    "attempt_keeper_desire_challenge",
    "bench_two_min_pause",
    "borrow_or_annotate_drifting_book",
    "borrow_shop_umbrella",
    "check_keeper_courtesy_or_swap_zero_write",
    "claim_or_relay_town_errand",
    "claim_surplus_bag",
    "deliver_carried_item",
    "evaluate_porch_cloth_rescue_zero_write",
    "greet_or_feed_kitten",
    "interact_town_moment",
    "invite_walk_together",
    "leave_drifting_book",
    "log_neighbor_favor",
    "move_partner_to_spot",
    "observe_regular_taste_note",
    "pick_up_on_way_home",
    "post_bulletin_followup",
    "project",
    "read_living_town_snapshot",
    "read_third_spaces_and_acquaintances_zero_write",
    "record_act5_plaza_milestone_witness",
    "record_secret_grove_desire_witness",
    "record_street_temptation_witness",
    "record_subject_outing_transition",
    "record_taste_observation",
    "resolve_overlook_sightlines",
    "return_shop_umbrella",
    "set_regular_open_thread",
    "set_smoke_knob",
    "set_subject_town_state",
    "settle_dynamic_item_consumption",
    "settle_porch_cloth_rescue",
    "snap_four_frame_photobooth",
    "stamp_station_postmark",
    "unlock_shortcut_from_curio_note",
    "use_town_footbath",
    "visit_third_space",
]
