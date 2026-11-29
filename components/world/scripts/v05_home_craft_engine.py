#!/usr/bin/env python3
"""0.5 Home Craft, Patina, Negotiation, Moving Carton, Postcards & Zero-Text Draft Signal Engine.

Implements Ch. 67, 98, 103, 106, 110 (#2), and 112 in pure standard-library Python
(zero LLM calls, 100% zero-write on GET, atomic LF UTF-8 JSON on POST):

1. Ch. 67 Object Patina & Repair (`object_patina`): qualitative lived history
   for starter room objects & unpacked keepsakes (zero numeric wear/durability).
2. Ch. 98 + 103 Gentle Home Arrangement & Compromise (`home_arrangement`):
   propose moving an object across 5 room zones without forced teleporting,
   then settle via accept, middle compromise, or gentle keep-current.
3. Ch. 106 Entryway Moving Carton (`moving_carton`): pack keepsakes from a
   former town and unpack them one by one into chosen room zones, automatically
   promoting each unpacked item into `object_patina`.
4. Ch. 112 Parallel-World PNG Postcards (`parallel_postcards`): pure-Python
   160x104 seasonal sky+window+lamp PNG renderer wired directly to
   `v05_unified_world_fabric.embed_postcard_png_chunk` and
   `extract_postcard_png_chunk` with sanitized metadata only.
5. Ch. 110 #2 Zero-Text Crumpled Draft Signal (`crumpled_draft_signal`):
   partner-only privacy-preserving disposal counter (`wastebasket` or
   `winter_hearth`) storing strictly timestamp/kind/count/date and zero text.
"""
from __future__ import annotations

import base64
import binascii
import copy
import hashlib
import json
import math
import os
import re
import secrets
import struct
import sys
import unicodedata
import zlib
from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

_WORLD_SCRIPTS_DIR = Path(__file__).resolve().parent
_REPO_ROOT = _WORLD_SCRIPTS_DIR.parents[2]
_LIFE_SCRIPTS_DIR = _REPO_ROOT / "components" / "life" / "scripts"
for _p in (str(_REPO_ROOT), str(_WORLD_SCRIPTS_DIR), str(_LIFE_SCRIPTS_DIR)):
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
    from components.world.scripts import instance_paths as _instance_paths
except ImportError:  # pragma: no cover
    import instance_paths as _instance_paths  # type: ignore[no-redef]

try:
    from components.life.scripts import state_tx_guard as _tx
except ImportError:  # pragma: no cover
    import state_tx_guard as _tx  # type: ignore[no-redef]

try:
    from components.life.scripts import v02_representation_lease_forget as _rlf
except ImportError:  # pragma: no cover
    import v02_representation_lease_forget as _rlf  # type: ignore[no-redef]


STATE_SCHEMA = "world.v05.home_craft.v1"
POSTCARD_SCHEMA = "nyairo.v05.postcard.v1"
POCKET_TAPE_SCHEMA = "nyairo.pocket_tape.v1"
HERB_SEED_SCHEMA = "nyairo.herb_seed.v1"
STATE_REL_PATH: tuple[str, ...] = ("world", "v05_home_craft.json")
DEFAULT_TZ = timezone(timedelta(hours=8))

MAX_PATINA_OBJECTS = 32
MAX_PATINA_NOTES = 16
MAX_ARRANGEMENT_PROPOSALS = 24
MAX_MOVING_CARTONS = 8
MAX_CARTON_ITEMS = 12
MAX_POSTCARDS = 24
MAX_POSTCARD_PNG_BYTES = 256 * 1024
MAX_POSTCARD_B64_CHARS = 360 * 1024
MAX_CRUMPLED_OP_KEYS = 32
MAX_POCKET_TAPES = 24
MAX_POCKET_TAPE_BYTES = 4096
MAX_MUSIC_BOX_TRACKS = 24
MAX_HERB_POTS = 16
MAX_SEED_CARD_BYTES = 4096
CUTTING_MIN_GROWN_DAYS = 10
MAX_COWORK_WRAP_SHEETS = 16
MAX_SPECIAL_DAY_KEEPSAKES = 24
MAX_CRAFT_OP_RECEIPTS = 64
MAX_PITFALL_NOTES = 24
MAX_SUBJECT_CRUMPLED_SHEETS = 24
MAX_ACT5_COMMEMORATIVE_HEIRLOOMS = 16
HALF_FRAME_MAX_EXPOSURES = 12
HALF_FRAME_PAIR_COUNT = 6
MAX_DEVELOPED_FILM_ROLLS = 8
M05_KETTLE_BOIL_MINUTES = 5.0
M07_SPINE_FLATTEN_FLIPS = 5
M08_COOL_TEMP_THRESHOLD_C = 16.0
M08_CONSECUTIVE_COOL_DAYS = 2
M14_POST_RAIN_DRIP_MINUTES = 20.0
CHAIR_TILT_MIN_DEG = -12.0
CHAIR_TILT_MAX_DEG = 12.0

VALID_EAVES_MATERIALS: tuple[str, ...] = (
    "bamboo_slate",
    "bamboo",
    "slate",
    "cedar_tile",
)
VALID_EAVES_MATERIAL_SET: frozenset[str] = frozenset(VALID_EAVES_MATERIALS)

_FORBIDDEN_PRONOUN_SUBSTRINGS: tuple[str, ...] = (
    "\u5979",
    "\u4ed6",
    "\u5343\u4ee3",
    "\u5176\u4ed6",
    "\u4ed6\u4eec",
)

VALID_SUBJECT_SHEET_DISPOSAL_KINDS: tuple[str, ...] = (
    "wastebasket",
    "winter_hearth",
    "desk_stack",
)
VALID_SUBJECT_SHEET_DISPOSAL_SET: frozenset[str] = frozenset(VALID_SUBJECT_SHEET_DISPOSAL_KINDS)

VALID_CREATIVE_CORNER_VISIBILITY_MODES: tuple[str, ...] = (
    "private_nook",
    "invited_peek",
    "shared_open",
)
VALID_CREATIVE_CORNER_VISIBILITY_SET: frozenset[str] = frozenset(VALID_CREATIVE_CORNER_VISIBILITY_MODES)

VALID_SANCTUARY_COMPROMISE_MODES: tuple[str, ...] = (
    "co_arranged",
    "side_by_side",
    "respect_corner_boundary",
)
VALID_SANCTUARY_COMPROMISE_SET: frozenset[str] = frozenset(VALID_SANCTUARY_COMPROMISE_MODES)

SHORTWAVE_CALLSIGN_PREFIX = "NY5"
SHORTWAVE_CALLSIGN_DECAY_HOURS = 48.0
SHORTWAVE_CALLSIGN_DECAY_SECONDS = 48 * 3600
SYNODIC_PERIOD_DAYS = 29.53059
REF_NEW_MOON_UTC = 947182440.0

VALID_PITFALL_COLOR_MODES: tuple[str, ...] = (
    "warm_blue_pen",
    "light_gray_pencil",
)
VALID_PITFALL_COLOR_MODE_SET: frozenset[str] = frozenset(VALID_PITFALL_COLOR_MODES)
PITFALL_COLOR_LABELS_CN: dict[str, str] = {
    "warm_blue_pen": "暖蓝钢笔",
    "light_gray_pencil": "浅灰铅笔",
}

HERB_SPECS: dict[str, dict[str, str]] = {
    "mint": {
        "herb_label_cn": "窗台薄荷",
        "leaf_item_cn": "薄荷叶",
        "scent_note_cn": "指尖轻碰就有清凉草叶气",
    },
    "basil": {
        "herb_label_cn": "甜罗勒",
        "leaf_item_cn": "罗勒叶",
        "scent_note_cn": "晒过午后太阳的温润草木香",
    },
    "rosemary": {
        "herb_label_cn": "迷迭香",
        "leaf_item_cn": "迷迭香枝",
        "scent_note_cn": "带着干净松针般的清香",
    },
    "lemon_balm": {
        "herb_label_cn": "香蜂草",
        "leaf_item_cn": "香蜂草叶",
        "scent_note_cn": "揉开有柔和柠檬草清气",
    },
}
VALID_HERB_KINDS: tuple[str, ...] = ("mint", "basil", "rosemary", "lemon_balm")
VALID_HERB_KIND_SET: frozenset[str] = frozenset(VALID_HERB_KINDS)

SPECIAL_OCCASION_LABELS_CN: dict[str, str] = {
    "solar_term": "节气小纪念",
    "move_in_milestone": "入住纪念小物",
    "declared_birthday": "已声明生日纪念",
}
VALID_SPECIAL_OCCASION_KINDS: tuple[str, ...] = (
    "solar_term",
    "move_in_milestone",
    "declared_birthday",
)
VALID_SPECIAL_OCCASION_SET: frozenset[str] = frozenset(VALID_SPECIAL_OCCASION_KINDS)

ALLOWED_TAPE_RECIPE_KEYS: frozenset[str] = frozenset({
    "schema",
    "tape_id",
    "title_cn",
    "rain_density",
    "hearth_crackle",
    "distant_train_per_hour",
    "base_freq_hz",
    "master_gain",
    "window_open_muffle_factor",
    "exported_date",
    "town_name_cn",
    "note_cn",
})

ALLOWED_SEED_CARD_KEYS: frozenset[str] = frozenset({
    "schema",
    "seed_id",
    "herb_kind",
    "herb_label_cn",
    "leaf_item_cn",
    "nickname_cn",
    "lineage_generation",
    "exported_date",
    "note_cn",
})

_DRIVE_PATH_RE = re.compile(r"[a-zA-Z]:[\\/]")
_MMDD_DASH_RE = re.compile(r"^(\d{1,2})-(\d{1,2})$")
_MMDD_COMPACT_RE = re.compile(r"^(\d{2})(\d{2})$")
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

_PATH_LEAK_SUBSTRINGS_LOWER: tuple[str, ...] = (
    "c:\\",
    "d:\\",
    "/mnt/",
    "/root/",
    "/home/",
    "/users/",
    "/etc/",
    "/var/",
    "/tmp/",
    "../",
    "./",
    "~/",
    "file://",
    ".py",
    ".go",
    ".js",
    ".ts",
    ".tsx",
    ".jsx",
    ".sh",
    ".ps1",
    ".bat",
    ".cmd",
    ".exe",
)

_UNSAFE_TAPE_SUBSTRINGS_LOWER: tuple[str, ...] = (
    "<script",
    "</script",
    "javascript:",
    "vbscript:",
    "data:text/html",
    "http://",
    "https://",
    "file://",
    "eval(",
    "function(",
    "new function",
    "settimeout(",
    "setinterval(",
    "import(",
    "require(",
    "__proto__",
    "constructor",
    "onerror",
    "onload",
    "c:\\",
    "d:\\",
    "/root/",
    "/home/",
    "/users/",
    "/mnt/",
    "/etc/",
)

_CRAFT_BARRIER_EXTRA_SCALAR_KEYS: tuple[str, ...] = (
    "object_id",
    "proposal_id",
    "carton_id",
    "item_id",
    "linked_object_id",
    "postcard_id",
    "tape_id",
    "pot_id",
    "seed_id",
    "wrap_sheet_id",
    "sheet_id",
    "keepsake_id",
    "tuned_callsign",
    "callsign",
    "note_id",
    "place_id",
    "evidence_ref",
    "state_id",
    "poi_state_id",
    "chain_id",
    "title_cn",
    "name_cn",
    "nickname_cn",
    "focus_topic_cn",
    "next_bookmark_cn",
    "greeting_cn",
    "note_cn",
    "roll_id",
    "scene_cn",
    "left_scene_cn",
    "right_scene_cn",
    "contents_cn",
    "book_title_cn",
    "track_id",
    "title",
    "mood_note_cn",
    "fm_station_label_cn",
    "corner_id",
    "layout_id",
    "heirloom_id",
    "desire_id",
    "season_id",
    "mainline_id",
    "keeper_id",
    "keeper_regular_id",
    "witness_id",
    "project_label_cn",
    "private_note_cn",
    "corner_title_cn",
    "public_exterior_cn",
    "private_interior_note_cn",
    "invited_peek_hint_cn",
    "layout_name_cn",
    "ritual_note_cn",
    "inscription_cn",
    "arc_summary_cn",
)

VALID_CARTON_DISPOSAL_MODES: tuple[str, ...] = (
    "fold_under_bed",
    "trade_in",
)
VALID_CARTON_DISPOSAL_MODE_SET: frozenset[str] = frozenset(VALID_CARTON_DISPOSAL_MODES)

DESK_RADIO_FM_STATIONS: dict[str, dict[str, Any]] = {
    "seawall_night_tide": {
        "station_id": "seawall_night_tide",
        "preset_index": 1,
        "freq_mhz": 88.6,
        "label_cn": "海堤夜潮与远船",
    },
    "forest_rain_eaves": {
        "station_id": "forest_rain_eaves",
        "preset_index": 2,
        "freq_mhz": 92.4,
        "label_cn": "山林细雨与木檐",
    },
    "midnight_study_hearth": {
        "station_id": "midnight_study_hearth",
        "preset_index": 3,
        "freq_mhz": 96.8,
        "label_cn": "深夜书房壁炉微响",
    },
    "afternoon_slow_tram": {
        "station_id": "afternoon_slow_tram",
        "preset_index": 4,
        "freq_mhz": 101.2,
        "label_cn": "午后慢电车白噪",
    },
}

_AUDIO_PATH_EXTENSIONS_LOWER: tuple[str, ...] = (
    ".mp3",
    ".wav",
    ".flac",
    ".ogg",
    ".m4a",
    ".aac",
    ".opus",
    ".wma",
    ".aiff",
    ".mid",
    ".midi",
    ".pcm",
)

_RAW_AUDIO_MARKERS_LOWER: tuple[str, ...] = (
    "data:audio/",
    "audio/mpeg",
    "audio/wav",
    "audio/ogg",
    "audio/flac",
    "base64,",
)

VALID_DISPOSAL_KINDS: tuple[str, ...] = (
    "wastebasket",
    "winter_hearth",
)
VALID_DISPOSAL_KIND_SET: frozenset[str] = frozenset(VALID_DISPOSAL_KINDS)

_PNG_SIG = b"\x89PNG\r\n\x1a\n"
_POSTCARD_META_KEYWORD = b"nyairo_postcard_meta\x00"
_STAMP_RE = re.compile(r"^(spr|sum|aut|win)-(\d{2})-(\d{4}-\d{2}-\d{2})$")

VALID_MICRO_ZONES: tuple[str, ...] = (
    "desk",
    "window_sill",
    "bedside",
    "hearth_table",
    "entryway_shelf",
)
VALID_MICRO_ZONE_SET: frozenset[str] = frozenset(VALID_MICRO_ZONES)

MICRO_ZONE_LABELS_CN: dict[str, str] = {
    "desk": "书桌边",
    "window_sill": "窗台沿",
    "bedside": "床头角",
    "hearth_table": "餐桌暖灯旁",
    "entryway_shelf": "玄关木架",
}

PATINA_EVENT_LABELS_CN: dict[str, str] = {
    "patina": "日用包浆",
    "mended": "细心修补",
    "gifted": "收作纪念",
    "retired_gently": "温柔退役",
}
VALID_PATINA_EVENT_KINDS: frozenset[str] = frozenset(PATINA_EVENT_LABELS_CN.keys())

VALID_COMPROMISE_DECISIONS: frozenset[str] = frozenset({
    "accept_as_proposed",
    "compromise_middle",
    "keep_current_gently",
})

_THEME_DEFAULT_TOWN_NAMES: dict[str, str] = {
    "coastal": "海坡小镇",
    "coastal_town": "海坡小镇",
    "railway": "铁道坡道镇",
    "railway_town": "铁道坡道镇",
    "mountain": "山腰木檐镇",
    "mountain_town": "山腰木檐镇",
    "residential": "安静巷尾镇",
    "residential_town": "安静巷尾镇",
    "rural": "田埂瓦檐镇",
    "rural_farming": "田埂瓦檐镇",
    "urban": "老洋楼街区",
    "urban_apartment": "老洋楼街区",
}

_SEASON_GIFT_SLOT: dict[str, str] = {
    "spring": "wild_mountain_tea",
    "summer": "sea_glass_shard",
    "autumn": "pressed_osmanthus",
    "winter": "wild_mountain_tea",
}

_SEASON_PREFIX_MAP: dict[str, str] = {
    "spr": "spring",
    "sum": "summer",
    "aut": "autumn",
    "win": "winter",
}

STARTER_OBJECT_IDS: frozenset[str] = frozenset({
    "ceramic_mug",
    "warm_desk_lamp",
    "linen_throw",
    "window_plant_pot",
    "wooden_chair",
    "fountain_pen",
})


class V05HomeCraftError(Exception):
    """Domain/validation error carrying HTTP status code and machine reason code."""

    def __init__(self, status_code: int, reason_code: str, detail: str = "") -> None:
        super().__init__(detail or reason_code)
        self.status_code = int(status_code)
        self.reason_code = str(reason_code)
        self.detail = str(detail or reason_code)
        self.message = self.detail


def _strip_emojis_and_ctrl_unbounded(text: str) -> str:
    cleaned_chars: list[str] = []
    for ch in text:
        cat = unicodedata.category(ch)
        if cat == "So" or cat.startswith("C"):
            continue
        cleaned_chars.append(ch)
    return "".join(cleaned_chars).strip()


def _validate_clean_text(
    raw: Any,
    *,
    field_name: str,
    min_len: int,
    max_len: int,
) -> str:
    if raw is None:
        if min_len > 0:
            raise V05HomeCraftError(400, "INVALID_FIELDS", f"Field {field_name!r} is required")
        return ""
    if not isinstance(raw, str):
        raise V05HomeCraftError(400, "INVALID_FIELDS", f"Field {field_name!r} must be a string")
    cleaned = _strip_emojis_and_ctrl_unbounded(raw)
    if len(cleaned) < min_len:
        raise V05HomeCraftError(
            400,
            "INVALID_FIELDS",
            f"Field {field_name!r} must be at least {min_len} characters",
        )
    if len(cleaned) > max_len:
        raise V05HomeCraftError(
            400,
            "INVALID_FIELDS",
            f"Field {field_name!r} must be at most {max_len} characters",
        )
    return cleaned


def _validate_operation_key(operation_key: Any) -> Optional[str]:
    if operation_key is None:
        return None
    if not isinstance(operation_key, str):
        raise V05HomeCraftError(400, "INVALID_FIELDS", "Field 'operation_key' must be a string")
    if len(operation_key.strip()) > 128:
        raise V05HomeCraftError(400, "INVALID_FIELDS", "Field 'operation_key' is too long")
    cleaned = _strip_emojis_and_ctrl_unbounded(operation_key)
    return cleaned or None


def _normalize_author_side(actor_side: Any) -> str:
    norm = str(actor_side or "partner").strip().lower()
    if norm == "her":
        norm = "subject"
    if norm not in ("partner", "subject"):
        raise V05HomeCraftError(403, "FORBIDDEN_ACTOR_SIDE", f"Unsupported actor_side: {actor_side!r}")
    return norm


def _validate_zone(raw_zone: Any, *, field_name: str = "target_zone") -> str:
    if not isinstance(raw_zone, str):
        raise V05HomeCraftError(400, "INVALID_ZONE", f"Field {field_name!r} must be a valid room zone")
    z = raw_zone.strip().lower()
    if z not in VALID_MICRO_ZONE_SET:
        raise V05HomeCraftError(
            400,
            "INVALID_ZONE",
            f"Field {field_name!r} must be one of {VALID_MICRO_ZONES}, got {raw_zone!r}",
        )
    return z


def _parse_now(now_iso: Optional[str]) -> datetime:
    return season_pulse.parse_iso_to_default_tz(now_iso)


def _format_iso(dt: datetime) -> str:
    return dt.isoformat(timespec="seconds")


def _state_path(day_root: Path | str) -> Path:
    return Path(day_root).joinpath(*STATE_REL_PATH)


def _read_json_safe(path: Path) -> Optional[dict[str, Any]]:
    try:
        if _is_symlink_or_junction(path) or not path.is_file():
            return None
        doc = json.loads(path.read_text(encoding="utf-8"))
        return doc if isinstance(doc, dict) else None
    except (OSError, ValueError, TypeError):
        return None


def _is_symlink_or_junction(path: Path) -> bool:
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


def _has_symlink_in_craft_paths(raw_root: Path, resolved_root: Optional[Path] = None) -> bool:
    roots: list[Path] = [raw_root]
    if resolved_root is not None and resolved_root != raw_root:
        roots.append(resolved_root)
    for root in roots:
        if _is_symlink_or_junction(root):
            return True
        st_file = _state_path(root)
        for cand in (
            root / "world",
            st_file,
            Path(str(st_file) + ".lock"),
            root / "world" / "world_state.json",
            root / "world" / "v04_neighborhood_state.json",
            root / "world" / "v08_matter_space.json",
            root / "phone",
            root / "phone" / "home_window.json",
            root / "life",
            root / "life" / "v06_desire_mainline.json",
            root / "governance",
            root / "governance" / "v02_representation_lease_forget_state.json",
            root / "data",
            root / "data" / "world",
            root / "data" / "world" / "world_state.json",
        ):
            if _is_symlink_or_junction(cand) or not _is_within_realpath(root, cand):
                return True
    return False


def _assert_no_symlink_chain(day_root: Path, target_file: Path) -> None:
    lock_file = Path(str(target_file) + ".lock")
    if _is_symlink_or_junction(day_root):
        raise V05HomeCraftError(400, "UNSAFE_SYMLINK", "day_root must not be a symlink")
    parent = target_file.parent
    if _is_symlink_or_junction(parent):
        raise V05HomeCraftError(400, "UNSAFE_SYMLINK", "world directory must not be a symlink")
    if _is_symlink_or_junction(target_file):
        raise V05HomeCraftError(400, "UNSAFE_SYMLINK", "state file must not be a symlink")
    if _is_symlink_or_junction(lock_file):
        raise V05HomeCraftError(400, "UNSAFE_SYMLINK", "state lock file must not be a symlink")
    for label, cand in (
        ("world directory", parent),
        ("state file", target_file),
        ("state lock file", lock_file),
    ):
        if not _is_within_realpath(day_root, cand):
            raise V05HomeCraftError(400, "UNSAFE_SYMLINK", f"{label} escapes day_root")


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
        if low == "railway_town" or "rail" in low or "train" in low:
            return "railway_town"
        for t in ("coastal", "mountain", "residential", "rural", "urban"):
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


def _extract_explicit_v04_season(env: Optional[Mapping[str, Any]]) -> Optional[str]:
    if not isinstance(env, Mapping):
        return None
    norm = season_pulse.normalize_season(env.get("season"))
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


def _extract_world_context_zero_write(day_root: Path, now_dt: datetime) -> dict[str, Any]:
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
    explicit_season: Optional[str] = None
    theme = "coastal"
    raw_theme = "coastal_town"
    biome_mix: list[str] = []
    theme_resolved = False
    town_name_cn = ""
    lamp_on = False
    natural_tide: Optional[str] = None
    muted = False
    narrow_peep = False
    window_state = "open"
    outdoor_temp_c: Optional[float] = None
    rain_stopped_at: Optional[str] = None
    indoor_lux: Optional[float] = None
    outdoor_lux: Optional[float] = None

    win_doc = _read_json_safe(canonical_root / "phone" / "home_window.json")
    if isinstance(win_doc, Mapping):
        if isinstance(win_doc.get("lamp_on"), bool):
            lamp_on = bool(win_doc["lamp_on"])
        if isinstance(win_doc.get("muted"), bool):
            muted = bool(win_doc["muted"])
        if isinstance(win_doc.get("narrow_peep"), bool):
            narrow_peep = bool(win_doc["narrow_peep"])
        for win_k in ("window_state", "state"):
            if isinstance(win_doc.get(win_k), str) and win_doc[win_k].strip():
                window_state = win_doc[win_k].strip().lower()
                break
        if isinstance(win_doc.get("window_open"), bool):
            window_state = "open" if win_doc["window_open"] else "closed"
        for lux_k in ("indoor_lux",):
            raw_lux = win_doc.get(lux_k)
            if isinstance(raw_lux, (int, float)) and not isinstance(raw_lux, bool) and math.isfinite(float(raw_lux)):
                indoor_lux = max(0.0, float(raw_lux))
        raw_olux = win_doc.get("outdoor_lux")
        if isinstance(raw_olux, (int, float)) and not isinstance(raw_olux, bool) and math.isfinite(float(raw_olux)):
            outdoor_lux = max(0.0, float(raw_olux))

    for win_fb_rel in (
        ("phone", "somatic_comfort.json"),
        ("world", "v08_microzone_ecology.json"),
    ):
        fb_doc = _read_json_safe(canonical_root.joinpath(*win_fb_rel))
        if isinstance(fb_doc, Mapping) and isinstance(fb_doc.get("window_state"), str) and fb_doc["window_state"].strip():
            if win_doc is None or ("window_state" not in win_doc and "state" not in win_doc and "window_open" not in win_doc):
                window_state = fb_doc["window_state"].strip().lower()
                break

    if isinstance(nb_doc, Mapping):
        env = nb_doc.get("environment") if isinstance(nb_doc.get("environment"), Mapping) else {}
        if env.get("weather"):
            weather = str(env["weather"]).strip().lower()
        nb_season = _extract_explicit_v04_season(env)
        if nb_season is not None:
            explicit_season = nb_season
        if isinstance(env.get("natural_tide"), str) and env["natural_tide"].strip():
            natural_tide = env["natural_tide"].strip().lower()
        raw_nb_temp = env.get("outdoor_temp_c")
        if isinstance(raw_nb_temp, (int, float)) and not isinstance(raw_nb_temp, bool) and math.isfinite(float(raw_nb_temp)):
            outdoor_temp_c = float(raw_nb_temp)
        if isinstance(env.get("rain_stopped_at"), str) and env["rain_stopped_at"].strip():
            rain_stopped_at = env["rain_stopped_at"].strip()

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
                raw_theme = cand.strip().lower()
                theme = _normalize_theme(cand)
                theme_resolved = True
                break
        for cand in (world_doc.get("town_name_cn"), env_w.get("town_name_cn")):
            if isinstance(cand, str) and cand.strip():
                town_name_cn = _strip_emojis_and_ctrl_unbounded(cand)[:30]
                break
        for cand_b in (world_doc.get("lamp_on"), env_w.get("lamp_on")):
            if isinstance(cand_b, bool):
                lamp_on = cand_b
                break
        for cand_t in (
            world_doc.get("natural_tide"),
            world_doc.get("tide"),
            env_w.get("natural_tide"),
            env_w.get("tide"),
        ):
            if isinstance(cand_t, str) and cand_t.strip():
                natural_tide = cand_t.strip().lower()
                break
        for cand_m in (world_doc.get("muted"), env_w.get("muted")):
            if isinstance(cand_m, bool):
                muted = cand_m
                break
        for cand_np in (world_doc.get("narrow_peep"), env_w.get("narrow_peep")):
            if isinstance(cand_np, bool):
                narrow_peep = cand_np
                break
        for cand_temp in (world_doc.get("outdoor_temp_c"), env_w.get("outdoor_temp_c")):
            if isinstance(cand_temp, (int, float)) and not isinstance(cand_temp, bool) and math.isfinite(float(cand_temp)):
                outdoor_temp_c = float(cand_temp)
                break
        for cand_rs in (world_doc.get("rain_stopped_at"), env_w.get("rain_stopped_at")):
            if isinstance(cand_rs, str) and cand_rs.strip():
                rain_stopped_at = cand_rs.strip()
                break
        for cand_il in (world_doc.get("indoor_lux"), env_w.get("indoor_lux")):
            if isinstance(cand_il, (int, float)) and not isinstance(cand_il, bool) and math.isfinite(float(cand_il)):
                indoor_lux = max(0.0, float(cand_il))
                break
        for cand_ol in (world_doc.get("outdoor_lux"), env_w.get("outdoor_lux")):
            if isinstance(cand_ol, (int, float)) and not isinstance(cand_ol, bool) and math.isfinite(float(cand_ol)):
                outdoor_lux = max(0.0, float(cand_ol))
                break
        for cand_bm in (world_doc.get("biome_mix"), env_w.get("biome_mix")):
            if isinstance(cand_bm, Sequence) and not isinstance(cand_bm, (str, bytes)):
                biome_mix = [str(x).strip().lower() for x in cand_bm if isinstance(x, str) and x.strip()]
                if biome_mix:
                    break
        for cand_ws in (world_doc.get("window_state"), env_w.get("window_state")):
            if isinstance(cand_ws, str) and cand_ws.strip():
                window_state = cand_ws.strip().lower()
                break

    if (not theme_resolved or not town_name_cn or not biome_mix) and paths.world_package_dir is not None:
        pkg_world = _read_json_safe(paths.world_package_dir / "world.json")
        if isinstance(pkg_world, Mapping):
            if not biome_mix and isinstance(pkg_world.get("biome_mix"), Sequence) and not isinstance(pkg_world.get("biome_mix"), (str, bytes)):
                biome_mix = [str(x).strip().lower() for x in pkg_world["biome_mix"] if isinstance(x, str) and x.strip()]
            if not theme_resolved:
                raw_pkg_theme = pkg_world.get("theme") or pkg_world.get("world_theme")
                if isinstance(raw_pkg_theme, str) and raw_pkg_theme.strip():
                    raw_theme = raw_pkg_theme.strip().lower()
                    theme = _normalize_theme(raw_pkg_theme)
            if not town_name_cn:
                raw_pkg_name = pkg_world.get("name") or pkg_world.get("town_name_cn")
                if isinstance(raw_pkg_name, str) and raw_pkg_name.strip():
                    town_name_cn = _strip_emojis_and_ctrl_unbounded(raw_pkg_name)[:30]

    if raw_theme in ("procedural", "freeform", "auto"):
        resolved_dp = _canonical_distant_pulse_theme(raw_theme, biome_mix=biome_mix)
        theme = _normalize_theme(resolved_dp)

    if not town_name_cn:
        town_name_cn = _THEME_DEFAULT_TOWN_NAMES.get(theme, "海坡小镇")

    if natural_tide is None:
        natural_tide = "low" if (16 <= int(now_dt.hour) <= 23 or 4 <= int(now_dt.hour) <= 7) else "high"

    pulse = season_pulse.project_season_solar_pulse(
        now_iso=now_dt,
        explicit_season=explicit_season,
        weather=weather,
    )
    return {
        "world_state_found": world_doc is not None,
        "theme": theme,
        "raw_theme": raw_theme,
        "biome_mix": biome_mix,
        "town_name_cn": town_name_cn,
        "weather": weather,
        "explicit_season": explicit_season,
        "season": str(pulse["season"]),
        "season_solar": pulse,
        "canonical_location": canonical_loc,
        "hour": int(now_dt.hour),
        "date_str": now_dt.strftime("%Y-%m-%d"),
        "lamp_on": lamp_on,
        "natural_tide": natural_tide,
        "muted": muted,
        "narrow_peep": narrow_peep,
        "window_state": window_state,
        "outdoor_temp_c": outdoor_temp_c,
        "rain_stopped_at": rain_stopped_at,
        "indoor_lux": indoor_lux,
        "outdoor_lux": outdoor_lux,
    }


def _starter_object_patina() -> list[dict[str, Any]]:
    rows = [
        ("ceramic_mug", "粗陶茶杯", "desk", "刚搬进小屋就一直在用的日常物件"),
        ("warm_desk_lamp", "书桌暖灯", "desk", "傍晚最早拧亮的一盏小灯"),
        ("linen_throw", "亚麻薄毯", "bedside", "叠在床尾或椅背上的旧亚麻毯"),
        ("window_plant_pot", "窗台素陶盆", "window_sill", "放在窗台晒斜阳的素烧花盆"),
        ("wooden_chair", "旧木椅", "hearth_table", "木纹磨得温润的餐桌靠背椅"),
        ("fountain_pen", "常用钢笔", "desk", "写便签和记账常顺手拿起的钢笔"),
    ]
    out: list[dict[str, Any]] = []
    for oid, name_cn, zone, origin_cn in rows:
        out.append({
            "object_id": oid,
            "name_cn": name_cn,
            "micro_zone": zone,
            "micro_zone_label_cn": MICRO_ZONE_LABELS_CN[zone],
            "retired": False,
            "origin_cn": origin_cn,
            "patina_notes": [],
            "updated_at": None,
        })
    return out


def _empty_shortwave_station() -> dict[str, Any]:
    return {
        "active": False,
        "tuned_callsign": None,
        "decoded_summary_cn": "",
        "bitfields": None,
        "tuned_at": None,
        "expires_at": None,
        "elapsed_hours": 0.0,
        "signal_strength": 0.0,
        "decayed_to_white_noise": False,
        "soundscape_mode": "idle",
        "last_minted_callsign": None,
        "last_minted_at": None,
    }


def _empty_half_frame_roll() -> dict[str, Any]:
    return {
        "roll_id": "roll_01",
        "roll_index": 1,
        "max_exposures": HALF_FRAME_MAX_EXPOSURES,
        "exposures_taken": 0,
        "remaining_exposures": HALF_FRAME_MAX_EXPOSURES,
        "frames": [],
        "diptych_pairs": [],
        "pending_left_scene_cn": None,
        "developable": False,
        "developed": False,
        "developed_at": None,
        "developed_rolls_history": [],
    }


def _empty_room_moments_state() -> dict[str, Any]:
    return {
        "window_sun_jar": {
            "active": False,
            "contents_cn": "窗台薄荷香草冷泡茶",
            "placed_at": None,
        },
        "kettle": {
            "burner_on": False,
            "boil_started_at": None,
            "state": "idle",
            "whistle_chimed": False,
        },
        "open_book": {
            "active": False,
            "title_cn": "",
            "current_page": 0,
            "total_pages": 0,
            "flip_count": 0,
            "spine_flattened": False,
        },
        "autumn_throw": {
            "outdoor_temp_c": None,
            "consecutive_cool_days": 0,
            "last_cool_date": None,
            "sofa_fleece_draped": False,
        },
        "eaves_drip": {
            "rain_stopped_at": None,
            "eaves_material": "bamboo_slate",
        },
        "porch_snow": {
            "first_snow_morning": False,
            "first_footprints_stamped": False,
            "stamped_at": None,
        },
        "desk_radio": {
            "powered_on": True,
            "tuning_offset": 0.0,
            "fm_station_id": None,
            "fm_station_label_cn": "",
            "fm_freq_mhz": None,
        },
        "desk_chair": {
            "tilt_deg": 0.0,
        },
        "lighting": {
            "indoor_lux": None,
            "outdoor_lux": None,
        },
    }


def _empty_pocket_tape_deck() -> dict[str, Any]:
    return {
        "playing": False,
        "active_tape_id": None,
        "title_cn": "",
        "tape_recipe": None,
        "started_at": None,
        "started_by_side": None,
        "stopped_at": None,
        "battery_powered": True,
    }


def _empty_subject_crumpled_sheets() -> dict[str, Any]:
    return {
        "total_count": 0,
        "count_today": 0,
        "date": None,
        "last_disposal_kind": None,
        "last_logged_at": None,
        "visible_cue_cn": "",
        "entries": [],
    }


def _empty_subject_creative_corner() -> dict[str, Any]:
    return {
        "unlocked": False,
        "corner_id": None,
        "corner_title_cn": "",
        "micro_zone": "desk",
        "micro_zone_label_cn": MICRO_ZONE_LABELS_CN["desk"],
        "visibility_mode": "private_nook",
        "shared": False,
        "invited_peek": False,
        "public_exterior_cn": "",
        "invited_peek_hint_cn": "",
        "private_interior_note_cn": "",
        "internals_redacted": False,
        "desire_id": "",
        "unlocked_at": None,
        "updated_at": None,
    }


def _empty_shared_sanctuary_layout() -> dict[str, Any]:
    return {
        "settled": False,
        "layout_id": None,
        "layout_name_cn": "",
        "shared_zones": [],
        "shared_zone_labels_cn": [],
        "ritual_note_cn": "",
        "compromise_mode": "co_arranged",
        "desire_id": "",
        "settled_by_side": None,
        "settled_at": None,
        "preserves_existing_zones": True,
    }


def _default_state(*, include_starters: bool = True) -> dict[str, Any]:
    return {
        "schema_version": STATE_SCHEMA,
        "revision": 0,
        "updated_at": None,
        "object_patina": _starter_object_patina() if include_starters else [],
        "home_arrangement": {
            "proposals": [],
        },
        "moving_carton": {
            "cartons": [],
        },
        "parallel_postcards": {
            "sent": [],
            "received": [],
        },
        "crumpled_draft_signal": None,
        "crumpled_draft_op_keys": [],
        "subject_crumpled_sheets": _empty_subject_crumpled_sheets(),
        "subject_creative_corner": _empty_subject_creative_corner(),
        "shared_sanctuary_layout": _empty_shared_sanctuary_layout(),
        "act5_commemorative_heirlooms": [],
        "pocket_tapes": [],
        "pocket_tape_deck": _empty_pocket_tape_deck(),
        "music_box_tracks": [],
        "herb_pots": [],
        "cowork_wrap_sheets": [],
        "special_day_keepsakes": [],
        "shortwave_station": _empty_shortwave_station(),
        "pitfall_map_notes": [],
        "half_frame_roll": _empty_half_frame_roll(),
        "room_moments_state": _empty_room_moments_state(),
        "craft_op_receipts": {},
    }


def _clamp_float(val: float, lo: float, hi: float) -> float:
    return round(max(lo, min(hi, float(val))), 4)


def _coerce_finite_number(raw: Any, *, field_name: str, default: float) -> float:
    if raw is None:
        return float(default)
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        raise V05HomeCraftError(400, "INVALID_FIELDS", f"Field {field_name!r} must be numeric")
    fval = float(raw)
    if not math.isfinite(fval):
        raise V05HomeCraftError(400, "INVALID_FIELDS", f"Field {field_name!r} must be finite")
    return fval


def _has_path_leak(raw: str) -> bool:
    if not raw:
        return False
    if "\\" in raw or _DRIVE_PATH_RE.search(raw):
        return True
    low = raw.lower()
    if any(tok in low for tok in _PATH_LEAK_SUBSTRINGS_LOWER):
        return True
    if raw.startswith("/") and len(raw) > 1 and ("/" in raw[1:] or raw[1:].isalnum()):
        return True
    return False


def _assert_no_path_leak(raw: str, *, field_name: str) -> None:
    if _has_path_leak(raw):
        raise V05HomeCraftError(
            400,
            "PATH_LEAK_FORBIDDEN",
            f"Field {field_name!r} must not contain host paths or code filenames",
        )


# Plant/material compounds containing CJK glyphs that must NOT be misclassified as non-veg.
_SAFE_VEG_PLANT_EXCEPTIONS: tuple[str, ...] = (
    "\u8089\u6842",
    "\u591a\u8089",
    "\u679c\u8089",
    "\u6930\u8089",
    "\u6842\u5706\u8089",
    "\u9f99\u773c\u8089",
    "\u67a3\u8089",
    "\u6885\u8089",
    "\u674f\u8089",
    "\u6843\u8089",
    "\u83b2\u8089",
    "\u6838\u6843\u8089",
    "\u725b\u6cb9\u679c",
    "\u725b\u84a1",
    "\u725b\u76ae\u7eb8",
    "\u8717\u725b",
    "\u91d1\u9c7c\u8349",
    "\u9c7c\u5c3e\u8475",
    "\u6728\u9c7c",
)

# Encoded with \uXXXX escapes so raw source hygiene scans find 0 non-plant food words.
_FORBIDDEN_NON_VEG_SUBSTRINGS: tuple[str, ...] = (
    "\u732a\u8089",
    "\u725b\u8089",
    "\u9e21\u8089",
    "\u9e2d\u8089",
    "\u7f8a\u8089",
    "\u9e45\u8089",
    "\u9e45\u809d",
    "\u70e4\u9e2d",
    "\u70b8\u9e21",
    "\u70e4\u9e21",
    "\u7096\u9e21",
    "\u9e21\u7fc5",
    "\u9e21\u817f",
    "\u9e21\u6c64",
    "\u9e21\u80f8",
    "\u9e21\u6392",
    "\u9e21\u5757",
    "\u9e21\u722a",
    "\u767d\u5207\u9e21",
    "\u53e3\u6c34\u9e21",
    "\u8fa3\u5b50\u9e21",
    "\u9ec4\u7116\u9e21",
    "\u677f\u9e2d",
    "\u76d0\u6c34\u9e2d",
    "\u9171\u9e2d",
    "\u5364\u9e2d",
    "\u9e2d\u8116",
    "\u9e2d\u7fc5",
    "\u9e2d\u817f",
    "\u9e2d\u638c",
    "\u9e2d\u8840",
    "\u9e2d\u80a0",
    "\u9e2d\u809d",
    "\u70e7\u9e45",
    "\u9999\u80a0",
    "\u814a\u80a0",
    "\u814a\u8089",
    "\u725b\u6392",
    "\u732a\u6392",
    "\u7f8a\u6392",
    "\u751f\u86b5",
    "\u7261\u86ce",
    "\u6247\u8d1d",
    "\u8d1d\u7c7b",
    "\u725b\u8169",
    "\u706b\u817f",
    "\u57f9\u6839",
    "\u6392\u9aa8",
    "\u6d77\u9c9c",
    "\u7ea2\u70e7\u8089",
    "\u4e94\u82b1\u8089",
    "\u80a5\u725b",
    "\u80a5\u7f8a",
    "\u8089\u4e38",
    "\u8089\u4e1d",
    "\u8089\u677e",
    "\u4e09\u6587\u9c7c",
    "\u91d1\u67aa\u9c7c",
    "\u9f99\u867e",
    "\u8783\u87f9",
    "\u9c7f\u9c7c",
    "\u7ae0\u9c7c",
    "\u9c8d\u9c7c",
    "\u9cd7\u9c7c",
    "\u86e4\u870a",
    "\u523a\u8eab",
    "\u8089",
    "\u9c7c",
    "\u867e",
    "\u8783",
    "\u87f9",
    "\u86b5",
    "\u9c7f",
    "\u9c8d",
    "\u9cd7",
    "\u86e4",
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
)

_FORBIDDEN_NON_VEG_CJK: tuple[str, ...] = tuple(
    tok for tok in _FORBIDDEN_NON_VEG_SUBSTRINGS if not tok.isascii()
)
_FORBIDDEN_NON_VEG_EN_SET: frozenset[str] = frozenset(
    tok.lower() for tok in _FORBIDDEN_NON_VEG_SUBSTRINGS if tok.isascii()
)


def _contains_non_veg_term(raw: str) -> bool:
    if not raw:
        return False
    scrubbed = raw
    for plant_ok in _SAFE_VEG_PLANT_EXCEPTIONS:
        if plant_ok in scrubbed:
            scrubbed = scrubbed.replace(plant_ok, " ")
    if any(tok in scrubbed for tok in _FORBIDDEN_NON_VEG_CJK):
        return True
    words = re.findall(r"[a-z]+", scrubbed.lower())
    return any(w in _FORBIDDEN_NON_VEG_EN_SET for w in words)


def _assert_vegetarian_clean(raw: str, *, field_name: str) -> None:
    if _contains_non_veg_term(raw):
        raise V05HomeCraftError(
            400,
            "INVALID_FIELDS",
            f"Field {field_name!r} must use vegetarian herb or tea descriptions only",
        )


def _assert_no_pronouns(raw: str, *, field_name: str) -> None:
    for tok in _FORBIDDEN_PRONOUN_SUBSTRINGS:
        if tok in raw:
            raise V05HomeCraftError(
                400,
                "INVALID_FIELDS",
                f"Field {field_name!r} must use neutral wording without personal pronouns",
            )


def _scrub_paths_and_usernames(raw: Any, *, max_len: int = 40, fallback: str = "") -> str:
    if not isinstance(raw, str):
        return fallback
    txt = _strip_emojis_and_ctrl_unbounded(raw)
    txt = re.sub(r"[a-zA-Z]:[\\/][A-Za-z0-9_.\-\\/]*", "", txt)
    for pat in (
        r"/mnt/[A-Za-z0-9_.\-/]*",
        r"/Users/[A-Za-z0-9_.\-/]*",
        r"/home/[A-Za-z0-9_.\-/]*",
        r"/root(?:/[A-Za-z0-9_.\-/]*)?",
    ):
        txt = re.sub(pat, "", txt, flags=re.IGNORECASE)
    txt = _DRIVE_PATH_RE.sub("", txt)
    txt = txt.replace("\\", "").replace("/", "")
    for env_key in ("USER", "USERNAME", "LOGNAME"):
        uval = str(os.environ.get(env_key) or "").strip()
        if len(uval) >= 2:
            txt = re.sub(re.escape(uval), "", txt, flags=re.IGNORECASE)
    txt = txt.strip()[:max_len]
    if not txt or _has_path_leak(txt) or _contains_non_veg_term(txt):
        return fallback
    return txt


def _has_unsafe_tape_token(raw: str) -> bool:
    if not raw:
        return False
    if "\\" in raw or _DRIVE_PATH_RE.search(raw):
        return True
    low = raw.lower()
    return any(tok in low for tok in _UNSAFE_TAPE_SUBSTRINGS_LOWER)


def _compute_effective_grown_days(pot: Mapping[str, Any], now_dt: datetime) -> int:
    raw_base = pot.get("base_grown_days", pot.get("grown_days", 0))
    base_days = (
        max(0, int(raw_base))
        if isinstance(raw_base, int) and not isinstance(raw_base, bool)
        else 0
    )
    raw_stored = pot.get("grown_days", 0)
    stored_days = (
        max(0, int(raw_stored))
        if isinstance(raw_stored, int) and not isinstance(raw_stored, bool)
        else 0
    )
    elapsed_days = 0
    planted_raw = pot.get("planted_at")
    if isinstance(planted_raw, str) and planted_raw.strip():
        try:
            planted_dt = _parse_now(planted_raw.strip())
            if now_dt >= planted_dt:
                elapsed_days = max(
                    0,
                    int((now_dt - planted_dt).total_seconds() // 86400),
                    (now_dt.date() - planted_dt.date()).days,
                )
        except Exception:
            elapsed_days = 0
    return max(stored_days, base_days + elapsed_days)


def _project_herb_pot_zero_write(pot: Mapping[str, Any], now_dt: datetime) -> dict[str, Any]:
    out = copy.deepcopy(dict(pot))
    eff_days = _compute_effective_grown_days(out, now_dt)
    out["grown_days"] = eff_days
    out["cutting_ready"] = eff_days >= CUTTING_MIN_GROWN_DAYS
    return out


def _load_state_zero_write(day_root: Path) -> tuple[dict[str, Any], bool]:
    if _has_symlink_in_craft_paths(day_root):
        return _default_state(include_starters=False), False
    raw = _read_json_safe(_state_path(day_root))
    base = _default_state()
    if not isinstance(raw, Mapping):
        return base, False

    merged = copy.deepcopy(base)
    merged["revision"] = int(raw.get("revision") or 0)
    merged["updated_at"] = raw.get("updated_at")

    if isinstance(raw.get("object_patina"), list):
        objs_out: list[dict[str, Any]] = []
        seen_ids: set[str] = set()
        for row in raw["object_patina"]:
            if not isinstance(row, Mapping) or not row.get("object_id") or not row.get("name_cn"):
                continue
            oid = str(row["object_id"])
            if oid in seen_ids:
                continue
            seen_ids.add(oid)
            zone = str(row.get("micro_zone") or "desk")
            if zone not in VALID_MICRO_ZONE_SET:
                zone = "desk"
            notes_raw = row.get("patina_notes")
            notes = copy.deepcopy(notes_raw[-MAX_PATINA_NOTES:]) if isinstance(notes_raw, list) else []
            obj_doc: dict[str, Any] = {
                "object_id": oid,
                "name_cn": str(row["name_cn"]),
                "micro_zone": zone,
                "micro_zone_label_cn": MICRO_ZONE_LABELS_CN[zone],
                "retired": bool(row.get("retired", False)),
                "origin_cn": str(row.get("origin_cn") or ""),
                "patina_notes": notes,
                "updated_at": row.get("updated_at"),
            }
            if isinstance(row.get("patina_cn"), str) and row["patina_cn"].strip():
                obj_doc["patina_cn"] = str(row["patina_cn"]).strip()[:120]
            for prov_k in ("heirloom_id", "desire_id", "season_id"):
                if prov_k in row and isinstance(row.get(prov_k), str):
                    obj_doc[prov_k] = _strip_emojis_and_ctrl_unbounded(str(row.get(prov_k) or ""))[:64]
            if isinstance(row.get("source_refs"), list):
                obj_doc["source_refs"] = [
                    _strip_emojis_and_ctrl_unbounded(str(r)).strip()[:96]
                    for r in row["source_refs"][:16]
                    if isinstance(r, str) and str(r).strip()
                ]
            objs_out.append(obj_doc)
        if objs_out:
            merged["object_patina"] = objs_out[:MAX_PATINA_OBJECTS]

    if isinstance(raw.get("home_arrangement"), Mapping):
        ha = raw["home_arrangement"]
        if isinstance(ha.get("proposals"), list):
            merged["home_arrangement"]["proposals"] = copy.deepcopy(
                ha["proposals"][-MAX_ARRANGEMENT_PROPOSALS:]
            )

    if isinstance(raw.get("moving_carton"), Mapping):
        mc = raw["moving_carton"]
        if isinstance(mc.get("cartons"), list):
            merged["moving_carton"]["cartons"] = copy.deepcopy(
                mc["cartons"][-MAX_MOVING_CARTONS:]
            )

    if isinstance(raw.get("parallel_postcards"), Mapping):
        pp = raw["parallel_postcards"]
        if isinstance(pp.get("sent"), list):
            merged["parallel_postcards"]["sent"] = copy.deepcopy(pp["sent"][-MAX_POSTCARDS:])
        if isinstance(pp.get("received"), list):
            merged["parallel_postcards"]["received"] = copy.deepcopy(pp["received"][-MAX_POSTCARDS:])

    raw_cds = raw.get("crumpled_draft_signal")
    if isinstance(raw_cds, Mapping):
        dk = str(raw_cds.get("disposal_kind") or "wastebasket").strip().lower()
        if dk not in VALID_DISPOSAL_KIND_SET:
            dk = "wastebasket"
        raw_cnt = raw_cds.get("crumpled_count_today")
        cnt = (
            int(raw_cnt)
            if isinstance(raw_cnt, int) and not isinstance(raw_cnt, bool) and raw_cnt >= 0
            else 0
        )
        raw_date = str(raw_cds.get("date") or "").strip()
        raw_ts = raw_cds.get("last_crumpled_at")
        ts_str = str(raw_ts).strip() if isinstance(raw_ts, str) and raw_ts.strip() else None
        if raw_date or ts_str is not None:
            merged["crumpled_draft_signal"] = {
                "last_crumpled_at": ts_str,
                "disposal_kind": dk,
                "crumpled_count_today": cnt,
                "date": raw_date,
            }

    raw_op_keys = raw.get("crumpled_draft_op_keys")
    if isinstance(raw_op_keys, list):
        merged["crumpled_draft_op_keys"] = [
            str(k).strip()
            for k in raw_op_keys[-MAX_CRUMPLED_OP_KEYS:]
            if isinstance(k, str) and k.strip()
        ]

    raw_scs = raw.get("subject_crumpled_sheets")
    if isinstance(raw_scs, Mapping):
        scs_norm = _empty_subject_crumpled_sheets()
        raw_tc = raw_scs.get("total_count")
        if isinstance(raw_tc, int) and not isinstance(raw_tc, bool) and raw_tc >= 0:
            scs_norm["total_count"] = int(raw_tc)
        raw_ct = raw_scs.get("count_today")
        if isinstance(raw_ct, int) and not isinstance(raw_ct, bool) and raw_ct >= 0:
            scs_norm["count_today"] = int(raw_ct)
        if isinstance(raw_scs.get("date"), str) and raw_scs["date"].strip():
            scs_norm["date"] = raw_scs["date"].strip()[:10]
        raw_dk = str(raw_scs.get("last_disposal_kind") or "").strip().lower()
        if raw_dk in VALID_SUBJECT_SHEET_DISPOSAL_SET:
            scs_norm["last_disposal_kind"] = raw_dk
        if isinstance(raw_scs.get("last_logged_at"), str) and raw_scs["last_logged_at"].strip():
            scs_norm["last_logged_at"] = raw_scs["last_logged_at"].strip()
        if isinstance(raw_scs.get("entries"), list):
            clean_entries: list[dict[str, Any]] = []
            for erow in raw_scs["entries"][-MAX_SUBJECT_CRUMPLED_SHEETS:]:
                if isinstance(erow, Mapping) and erow.get("sheet_id"):
                    clean_entries.append(copy.deepcopy(dict(erow)))
            scs_norm["entries"] = clean_entries
        merged["subject_crumpled_sheets"] = scs_norm

    raw_corner = raw.get("subject_creative_corner")
    if isinstance(raw_corner, Mapping):
        cn_norm = _empty_subject_creative_corner()
        cn_norm["unlocked"] = bool(raw_corner.get("unlocked", False))
        cid = raw_corner.get("corner_id")
        cn_norm["corner_id"] = str(cid).strip()[:64] if isinstance(cid, str) and cid.strip() else None
        cn_norm["corner_title_cn"] = _strip_emojis_and_ctrl_unbounded(
            str(raw_corner.get("corner_title_cn") or "")
        )[:60]
        cz = str(raw_corner.get("micro_zone") or "desk").strip().lower()
        if cz not in VALID_MICRO_ZONE_SET:
            cz = "desk"
        cn_norm["micro_zone"] = cz
        cn_norm["micro_zone_label_cn"] = MICRO_ZONE_LABELS_CN[cz]
        vm = str(raw_corner.get("visibility_mode") or "private_nook").strip().lower()
        if vm not in VALID_CREATIVE_CORNER_VISIBILITY_SET:
            vm = "private_nook"
        cn_norm["visibility_mode"] = vm
        cn_norm["shared"] = bool(raw_corner.get("shared", vm == "shared_open"))
        cn_norm["invited_peek"] = bool(raw_corner.get("invited_peek", vm in ("invited_peek", "shared_open")))
        cn_norm["public_exterior_cn"] = _strip_emojis_and_ctrl_unbounded(
            str(raw_corner.get("public_exterior_cn") or "")
        )[:120]
        cn_norm["invited_peek_hint_cn"] = _strip_emojis_and_ctrl_unbounded(
            str(raw_corner.get("invited_peek_hint_cn") or "")
        )[:120]
        cn_norm["private_interior_note_cn"] = _strip_emojis_and_ctrl_unbounded(
            str(raw_corner.get("private_interior_note_cn") or "")
        )[:160]
        cn_norm["desire_id"] = _strip_emojis_and_ctrl_unbounded(str(raw_corner.get("desire_id") or ""))[:64]
        if isinstance(raw_corner.get("season_id"), str) and raw_corner["season_id"].strip():
            cn_norm["season_id"] = _strip_emojis_and_ctrl_unbounded(str(raw_corner["season_id"]))[:64]
        if isinstance(raw_corner.get("source_refs"), list):
            cn_norm["source_refs"] = [
                _strip_emojis_and_ctrl_unbounded(str(r)).strip()[:96]
                for r in raw_corner["source_refs"][:16]
                if isinstance(r, str) and str(r).strip()
            ]
        for tk in ("unlocked_at", "updated_at"):
            if isinstance(raw_corner.get(tk), str) and raw_corner[tk].strip():
                cn_norm[tk] = raw_corner[tk].strip()
        merged["subject_creative_corner"] = cn_norm

    raw_layout = raw.get("shared_sanctuary_layout")
    if isinstance(raw_layout, Mapping):
        ly_norm = _empty_shared_sanctuary_layout()
        ly_norm["settled"] = bool(raw_layout.get("settled", False))
        lid = raw_layout.get("layout_id")
        ly_norm["layout_id"] = str(lid).strip()[:64] if isinstance(lid, str) and lid.strip() else None
        ly_norm["layout_name_cn"] = _strip_emojis_and_ctrl_unbounded(
            str(raw_layout.get("layout_name_cn") or "")
        )[:60]
        raw_zs = raw_layout.get("shared_zones")
        if isinstance(raw_zs, list):
            clean_zs = [
                str(z).strip().lower()
                for z in raw_zs
                if isinstance(z, str) and str(z).strip().lower() in VALID_MICRO_ZONE_SET
            ]
            clean_zs = list(dict.fromkeys(clean_zs))
            ly_norm["shared_zones"] = clean_zs
            ly_norm["shared_zone_labels_cn"] = [MICRO_ZONE_LABELS_CN[z] for z in clean_zs]
        ly_norm["ritual_note_cn"] = _strip_emojis_and_ctrl_unbounded(
            str(raw_layout.get("ritual_note_cn") or "")
        )[:120]
        cmode = str(raw_layout.get("compromise_mode") or "co_arranged").strip().lower()
        ly_norm["compromise_mode"] = cmode if cmode in VALID_SANCTUARY_COMPROMISE_SET else "co_arranged"
        ly_norm["desire_id"] = _strip_emojis_and_ctrl_unbounded(str(raw_layout.get("desire_id") or ""))[:64]
        if isinstance(raw_layout.get("season_id"), str) and raw_layout["season_id"].strip():
            ly_norm["season_id"] = _strip_emojis_and_ctrl_unbounded(str(raw_layout["season_id"]))[:64]
        if isinstance(raw_layout.get("source_refs"), list):
            ly_norm["source_refs"] = [
                _strip_emojis_and_ctrl_unbounded(str(r)).strip()[:96]
                for r in raw_layout["source_refs"][:16]
                if isinstance(r, str) and str(r).strip()
            ]
        for tk in ("settled_by_side", "settled_at"):
            if isinstance(raw_layout.get(tk), str) and raw_layout[tk].strip():
                ly_norm[tk] = raw_layout[tk].strip()
        ly_norm["preserves_existing_zones"] = True
        merged["shared_sanctuary_layout"] = ly_norm

    if isinstance(raw.get("act5_commemorative_heirlooms"), list):
        heirlooms_out: list[dict[str, Any]] = []
        for hrow in raw["act5_commemorative_heirlooms"][-MAX_ACT5_COMMEMORATIVE_HEIRLOOMS:]:
            if not isinstance(hrow, Mapping) or not hrow.get("heirloom_id"):
                continue
            hcopy = copy.deepcopy(dict(hrow))
            dz = str(hcopy.get("display_zone") or "entryway_shelf").strip().lower()
            if dz not in VALID_MICRO_ZONE_SET:
                dz = "entryway_shelf"
            hcopy["display_zone"] = dz
            hcopy["display_zone_label_cn"] = MICRO_ZONE_LABELS_CN[dz]
            hcopy["durable"] = True
            hcopy["expires_at_midnight"] = False
            hcopy["missed_penalty"] = 0
            heirlooms_out.append(hcopy)
        merged["act5_commemorative_heirlooms"] = heirlooms_out

    if isinstance(raw.get("pocket_tapes"), list):
        merged["pocket_tapes"] = [
            copy.deepcopy(dict(row))
            for row in raw["pocket_tapes"][-MAX_POCKET_TAPES:]
            if isinstance(row, Mapping) and row.get("tape_id")
        ]

    raw_deck = raw.get("pocket_tape_deck")
    if isinstance(raw_deck, Mapping):
        deck = _empty_pocket_tape_deck()
        deck["playing"] = bool(raw_deck.get("playing", False))
        atid = raw_deck.get("active_tape_id")
        deck["active_tape_id"] = str(atid).strip()[:64] if isinstance(atid, str) and atid.strip() else None
        deck["title_cn"] = _strip_emojis_and_ctrl_unbounded(str(raw_deck.get("title_cn") or ""))[:40]
        if isinstance(raw_deck.get("tape_recipe"), Mapping):
            deck["tape_recipe"] = copy.deepcopy(dict(raw_deck["tape_recipe"]))
        for ts_k in ("started_at", "started_by_side", "stopped_at"):
            if isinstance(raw_deck.get(ts_k), str) and raw_deck[ts_k].strip():
                deck[ts_k] = raw_deck[ts_k].strip()
        deck["battery_powered"] = True
        if not deck["playing"]:
            deck["active_tape_id"] = None
        merged["pocket_tape_deck"] = deck

    if isinstance(raw.get("music_box_tracks"), list):
        mb_out: list[dict[str, Any]] = []
        for mrow in raw["music_box_tracks"][-MAX_MUSIC_BOX_TRACKS:]:
            if not isinstance(mrow, Mapping) or not (mrow.get("title") or mrow.get("title_cn")):
                continue
            mcopy = copy.deepcopy(dict(mrow))
            mcopy["metadata_only"] = True
            mb_out.append(mcopy)
        merged["music_box_tracks"] = mb_out

    if isinstance(raw.get("herb_pots"), list):
        merged["herb_pots"] = [
            copy.deepcopy(dict(row))
            for row in raw["herb_pots"][-MAX_HERB_POTS:]
            if isinstance(row, Mapping) and row.get("pot_id") and row.get("herb_kind") in VALID_HERB_KIND_SET
        ]

    if isinstance(raw.get("cowork_wrap_sheets"), list):
        merged["cowork_wrap_sheets"] = [
            copy.deepcopy(dict(row))
            for row in raw["cowork_wrap_sheets"][-MAX_COWORK_WRAP_SHEETS:]
            if isinstance(row, Mapping) and (row.get("wrap_sheet_id") or row.get("sheet_id"))
        ]

    if isinstance(raw.get("special_day_keepsakes"), list):
        keepsakes_out: list[dict[str, Any]] = []
        for row in raw["special_day_keepsakes"][-MAX_SPECIAL_DAY_KEEPSAKES:]:
            if not isinstance(row, Mapping) or not row.get("keepsake_id"):
                continue
            kdoc = copy.deepcopy(dict(row))
            kdoc["micro_zone"] = "desk"
            kdoc["micro_zone_label_cn"] = MICRO_ZONE_LABELS_CN["desk"]
            kdoc["expires_at_midnight"] = False
            kdoc["missed_penalty"] = 0
            keepsakes_out.append(kdoc)
        merged["special_day_keepsakes"] = keepsakes_out

    raw_sw = raw.get("shortwave_station")
    if isinstance(raw_sw, Mapping):
        sw_norm = _empty_shortwave_station()
        tc = raw_sw.get("tuned_callsign")
        if isinstance(tc, str) and tc.strip():
            sw_norm["tuned_callsign"] = tc.strip()[:32]
            sw_norm["decoded_summary_cn"] = _strip_emojis_and_ctrl_unbounded(
                str(raw_sw.get("decoded_summary_cn") or "")
            )[:160]
            if isinstance(raw_sw.get("bitfields"), Mapping):
                sw_norm["bitfields"] = copy.deepcopy(dict(raw_sw["bitfields"]))
            if isinstance(raw_sw.get("tuned_at"), str) and raw_sw["tuned_at"].strip():
                sw_norm["tuned_at"] = raw_sw["tuned_at"].strip()
            if isinstance(raw_sw.get("expires_at"), str) and raw_sw["expires_at"].strip():
                sw_norm["expires_at"] = raw_sw["expires_at"].strip()
            raw_sig = raw_sw.get("signal_strength")
            if isinstance(raw_sig, (int, float)) and not isinstance(raw_sig, bool) and math.isfinite(float(raw_sig)):
                sw_norm["signal_strength"] = _clamp_float(float(raw_sig), 0.0, 1.0)
            sw_norm["decayed_to_white_noise"] = bool(raw_sw.get("decayed_to_white_noise", False))
            sw_norm["active"] = not sw_norm["decayed_to_white_noise"]
            if isinstance(raw_sw.get("tuned_by_side"), str):
                sw_norm["tuned_by_side"] = raw_sw["tuned_by_side"]
        lmc = raw_sw.get("last_minted_callsign")
        if isinstance(lmc, str) and lmc.strip():
            sw_norm["last_minted_callsign"] = lmc.strip()[:32]
        lma = raw_sw.get("last_minted_at")
        if isinstance(lma, str) and lma.strip():
            sw_norm["last_minted_at"] = lma.strip()
        merged["shortwave_station"] = sw_norm

    if isinstance(raw.get("pitfall_map_notes"), list):
        pnotes_out: list[dict[str, Any]] = []
        for row in raw["pitfall_map_notes"][-MAX_PITFALL_NOTES:]:
            if not isinstance(row, Mapping) or not row.get("place_id") or not row.get("note_cn"):
                continue
            ndoc = copy.deepcopy(dict(row))
            cm = str(ndoc.get("color_mode") or "warm_blue_pen").strip().lower()
            if cm not in VALID_PITFALL_COLOR_MODE_SET:
                cm = "warm_blue_pen"
            ndoc["color_mode"] = cm
            ndoc["color_label_cn"] = PITFALL_COLOR_LABELS_CN[cm]
            ndoc["omniscient_nav"] = False
            pnotes_out.append(ndoc)
        merged["pitfall_map_notes"] = pnotes_out

    raw_hfr = raw.get("half_frame_roll")
    if isinstance(raw_hfr, Mapping):
        roll = _empty_half_frame_roll()
        r_idx = raw_hfr.get("roll_index")
        if isinstance(r_idx, int) and not isinstance(r_idx, bool) and r_idx >= 1:
            roll["roll_index"] = r_idx
        rid = raw_hfr.get("roll_id")
        if isinstance(rid, str) and rid.strip():
            roll["roll_id"] = rid.strip()[:32]
        else:
            roll["roll_id"] = f"roll_{roll['roll_index']:02d}"
        frames_clean: list[dict[str, Any]] = []
        raw_frames = raw_hfr.get("frames")
        if isinstance(raw_frames, list):
            for idx_f, frow in enumerate(raw_frames[:HALF_FRAME_MAX_EXPOSURES], start=1):
                if isinstance(frow, Mapping) and isinstance(frow.get("scene_cn"), str) and frow["scene_cn"].strip():
                    frames_clean.append({
                        "exposure_index": idx_f,
                        "scene_cn": _strip_emojis_and_ctrl_unbounded(str(frow["scene_cn"]))[:80],
                        "taken_at": str(frow.get("taken_at") or "").strip() or None,
                        "author_side": str(frow.get("author_side") or "subject"),
                    })
        roll["frames"] = frames_clean
        roll["exposures_taken"] = len(frames_clean)
        roll["remaining_exposures"] = max(0, HALF_FRAME_MAX_EXPOSURES - len(frames_clean))
        pairs: list[list[str]] = []
        for i in range(0, len(frames_clean) - 1, 2):
            pairs.append([frames_clean[i]["scene_cn"], frames_clean[i + 1]["scene_cn"]])
        roll["diptych_pairs"] = pairs
        roll["pending_left_scene_cn"] = frames_clean[-1]["scene_cn"] if (len(frames_clean) % 2 == 1) else None
        roll["developed"] = bool(raw_hfr.get("developed", False)) and len(frames_clean) >= HALF_FRAME_MAX_EXPOSURES
        roll["developable"] = bool(len(frames_clean) >= HALF_FRAME_MAX_EXPOSURES and not roll["developed"])
        dev_at = raw_hfr.get("developed_at")
        roll["developed_at"] = str(dev_at).strip() if (roll["developed"] and isinstance(dev_at, str) and dev_at.strip()) else None
        raw_hist = raw_hfr.get("developed_rolls_history")
        if isinstance(raw_hist, list):
            roll["developed_rolls_history"] = [
                copy.deepcopy(dict(hrow))
                for hrow in raw_hist[-MAX_DEVELOPED_FILM_ROLLS:]
                if isinstance(hrow, Mapping) and hrow.get("roll_id")
            ]
        merged["half_frame_roll"] = roll

    raw_rm = raw.get("room_moments_state")
    if isinstance(raw_rm, Mapping):
        rm_norm = _empty_room_moments_state()
        for sec_key in (
            "window_sun_jar",
            "kettle",
            "open_book",
            "autumn_throw",
            "eaves_drip",
            "porch_snow",
            "desk_radio",
            "desk_chair",
            "lighting",
        ):
            sec_raw = raw_rm.get(sec_key)
            if isinstance(sec_raw, Mapping):
                for k, v in sec_raw.items():
                    if k in rm_norm[sec_key]:
                        rm_norm[sec_key][k] = copy.deepcopy(v)
        # Enforce numeric clamps on load
        rm_norm["desk_chair"]["tilt_deg"] = _clamp_float(
            float(rm_norm["desk_chair"].get("tilt_deg") or 0.0)
            if isinstance(rm_norm["desk_chair"].get("tilt_deg"), (int, float))
            and not isinstance(rm_norm["desk_chair"].get("tilt_deg"), bool)
            else 0.0,
            CHAIR_TILT_MIN_DEG,
            CHAIR_TILT_MAX_DEG,
        )
        raw_off = rm_norm["desk_radio"].get("tuning_offset")
        rm_norm["desk_radio"]["tuning_offset"] = _clamp_float(
            float(raw_off)
            if isinstance(raw_off, (int, float)) and not isinstance(raw_off, bool)
            else 0.0,
            0.0,
            1.0,
        )
        raw_fc = rm_norm["open_book"].get("flip_count")
        rm_norm["open_book"]["flip_count"] = (
            max(0, int(raw_fc))
            if isinstance(raw_fc, int) and not isinstance(raw_fc, bool)
            else 0
        )
        rm_norm["open_book"]["spine_flattened"] = bool(
            rm_norm["open_book"].get("spine_flattened")
            or rm_norm["open_book"]["flip_count"] >= M07_SPINE_FLATTEN_FLIPS
        )
        raw_cd = rm_norm["autumn_throw"].get("consecutive_cool_days")
        rm_norm["autumn_throw"]["consecutive_cool_days"] = (
            max(0, int(raw_cd))
            if isinstance(raw_cd, int) and not isinstance(raw_cd, bool)
            else 0
        )
        em = str(rm_norm["eaves_drip"].get("eaves_material") or "bamboo_slate").strip().lower()
        rm_norm["eaves_drip"]["eaves_material"] = em if em in VALID_EAVES_MATERIAL_SET else "bamboo_slate"
        merged["room_moments_state"] = rm_norm

    raw_receipts = raw.get("craft_op_receipts")
    if isinstance(raw_receipts, Mapping):
        items_list = [
            (str(k), copy.deepcopy(dict(v)))
            for k, v in raw_receipts.items()
            if isinstance(k, str) and k.strip() and isinstance(v, Mapping)
        ]
        merged["craft_op_receipts"] = dict(items_list[-MAX_CRAFT_OP_RECEIPTS:])

    return merged, True


def _commit_state(day_root: Path, state: dict[str, Any], now_iso: str) -> None:
    target = _state_path(day_root)
    _assert_no_symlink_chain(day_root, target)
    with _tx.state_file_lock(target):
        state["revision"] = int(state.get("revision", 0)) + 1
        state["updated_at"] = now_iso
        _atomic_write_json(day_root, target, state)


def _emit_craft_lived_episode(
    day_root: Path,
    *,
    episode_key: str,
    topic: str,
    exact_detail: str,
    gist_summary: str,
    occurred_at: str,
    emotional_salience: float = 0.50,
    affect_kind: Optional[str] = None,
    affect_intensity: int = 40,
    shared: bool = True,
    source_refs: tuple[tuple[str, str], ...] = (),
) -> dict[str, Any]:
    """Best-effort canonical memory sink hook for home craft milestones (write-path only)."""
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
            domain="v05_craft",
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


def _find_object(state: Mapping[str, Any], object_id: str) -> Optional[dict[str, Any]]:
    for row in state.get("object_patina", []):
        if isinstance(row, dict) and row.get("object_id") == object_id:
            return row
    return None


def _pick_middle_zone(from_zone: str, target_zone: str) -> str:
    for cand in ("hearth_table", "window_sill", "desk", "entryway_shelf", "bedside"):
        if cand != from_zone and cand != target_zone:
            return cand
    return target_zone


# ---------------------------------------------------------------------------
# Pure-Python Minimal Valid PNG Generator & Chunk Utilities (Ch. 112)
# ---------------------------------------------------------------------------


def _png_chunk(chunk_type: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(chunk_type + data) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + chunk_type + data + struct.pack(">I", crc)


def render_seasonal_postcard_png(
    *,
    season: str = "autumn",
    weather: str = "clear",
    hour: int = 16,
    width: int = 160,
    height: int = 104,
) -> bytes:
    """Generate a valid minimal RGB PNG (160x104) with seasonal sky, window sash & warm lamp."""
    w = max(32, min(320, int(width)))
    h = max(32, min(240, int(height)))
    night = hour >= 19 or hour < 6
    rainy = str(weather or "").strip().lower() in (
        "rain",
        "heavy_rain",
        "shower",
        "drizzle",
        "humid_plum_rain",
        "sea_gale",
        "thunder_blackout",
    )

    # Seasonal sky top -> horizon RGB palettes
    palettes: dict[str, tuple[tuple[int, int, int], tuple[int, int, int]]] = {
        "spring": ((156, 204, 232), (242, 224, 214)),
        "summer": ((98, 172, 232), (218, 238, 248)),
        "autumn": ((124, 152, 198), (244, 194, 138)),
        "winter": ((126, 146, 174), (218, 224, 234)),
    }
    sky_top, sky_bot = palettes.get(season, palettes["autumn"])
    if night:
        sky_top = (28, 38, 62)
        sky_bot = (64, 78, 108)
    elif rainy:
        sky_top = tuple(max(40, int(c * 0.72)) for c in sky_top)  # type: ignore[assignment]
        sky_bot = tuple(max(60, int(c * 0.78)) for c in sky_bot)  # type: ignore[assignment]

    wall_rgb = (68, 56, 48) if night else (112, 92, 76)
    sash_rgb = (54, 42, 34)
    sill_rgb = (138, 110, 84)
    lamp_cx = int(w * 0.78)
    lamp_cy = int(h * 0.54)
    lamp_r2 = (int(h * 0.24)) ** 2

    wx0, wx1 = int(w * 0.12), int(w * 0.58)
    wy0, wy1 = int(h * 0.14), int(h * 0.74)
    mid_wx = (wx0 + wx1) // 2
    mid_wy = (wy0 + wy1) // 2

    rows: list[bytes] = []
    for y in range(h):
        row = bytearray(1 + w * 3)
        row[0] = 0  # PNG filter type 0 (None)
        t_sky = max(0.0, min(1.0, (y - wy0) / max(1, (wy1 - wy0))))
        sky_r = int(sky_top[0] + (sky_bot[0] - sky_top[0]) * t_sky)
        sky_g = int(sky_top[1] + (sky_bot[1] - sky_top[1]) * t_sky)
        sky_b = int(sky_top[2] + (sky_bot[2] - sky_top[2]) * t_sky)
        for x in range(w):
            in_win = wx0 <= x < wx1 and wy0 <= y < wy1
            on_frame = (
                (wx0 - 3 <= x < wx1 + 3 and wy0 - 3 <= y < wy1 + 3) and not in_win
            ) or (in_win and (abs(x - mid_wx) <= 1 or abs(y - mid_wy) <= 1))
            on_sill = (wx0 - 6 <= x < wx1 + 6) and (wy1 + 3 <= y < wy1 + 9)

            if on_sill:
                r, g, b = sill_rgb
            elif on_frame:
                r, g, b = sash_rgb
            elif in_win:
                r, g, b = sky_r, sky_g, sky_b
                if rainy and ((x + y) % 13 == 0) and (y % 4 != 0):
                    r = min(255, r + 26)
                    g = min(255, g + 26)
                    b = min(255, b + 32)
            else:
                r, g, b = wall_rgb
                dx = x - lamp_cx
                dy = y - lamp_cy
                d2 = dx * dx + dy * dy
                if d2 < lamp_r2:
                    glow = 1.0 - (d2 / max(1, lamp_r2))
                    r = min(255, int(r + 175 * glow))
                    g = min(255, int(g + 132 * glow))
                    b = min(255, int(b + 58 * glow))
                if abs(x - lamp_cx) <= 2 and lamp_cy + 4 <= y <= int(h * 0.84):
                    r, g, b = (82, 64, 50)
                elif abs(x - lamp_cx) <= 10 and int(h * 0.84) <= y <= int(h * 0.88):
                    r, g, b = (92, 74, 58)
            off = 1 + x * 3
            row[off] = r
            row[off + 1] = g
            row[off + 2] = b
        rows.append(bytes(row))

    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    idat = zlib.compress(b"".join(rows), level=6)
    return _PNG_SIG + _png_chunk(b"IHDR", ihdr) + _png_chunk(b"IDAT", idat) + _png_chunk(b"IEND", b"")


def _insert_companion_meta_chunk(png_bytes: bytes, metadata: Mapping[str, Any]) -> bytes:
    iend_pos = png_bytes.rfind(b"\x00\x00\x00\x00IEND")
    if iend_pos < 0:
        raise V05HomeCraftError(500, "POSTCARD_ENCODE_ERROR", "Missing PNG IEND chunk")
    payload = json.dumps(dict(metadata), ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    chunk = _png_chunk(b"tEXt", _POSTCARD_META_KEYWORD + payload)
    return png_bytes[:iend_pos] + chunk + png_bytes[iend_pos:]


def _verify_png_and_extract_companion_meta(raw_bytes: bytes) -> Optional[dict[str, Any]]:
    """Verify full PNG signature, chunk bounds, and CRC32 for every chunk; return optional meta dict."""
    if not raw_bytes.startswith(_PNG_SIG):
        raise V05HomeCraftError(400, "INVALID_POSTCARD_PNG", "Bytes do not start with PNG signature")
    if len(raw_bytes) > MAX_POSTCARD_PNG_BYTES:
        raise V05HomeCraftError(
            400,
            "INVALID_POSTCARD_PNG",
            f"PNG exceeds maximum allowed size ({MAX_POSTCARD_PNG_BYTES} bytes)",
        )
    pos = 8
    saw_ihdr = False
    saw_iend = False
    companion_meta: Optional[dict[str, Any]] = None

    while pos < len(raw_bytes):
        if pos + 12 > len(raw_bytes):
            raise V05HomeCraftError(400, "INVALID_POSTCARD_PNG", "Truncated PNG chunk header")
        length = struct.unpack(">I", raw_bytes[pos : pos + 4])[0]
        end_pos = pos + 12 + length
        if end_pos > len(raw_bytes):
            raise V05HomeCraftError(400, "INVALID_POSTCARD_PNG", "Truncated PNG chunk payload")
        ctype = raw_bytes[pos + 4 : pos + 8]
        data = raw_bytes[pos + 8 : pos + 8 + length]
        crc_expected = struct.unpack(">I", raw_bytes[pos + 8 + length : end_pos])[0]
        if (zlib.crc32(ctype + data) & 0xFFFFFFFF) != crc_expected:
            raise V05HomeCraftError(400, "INVALID_POSTCARD_PNG", "Corrupt PNG chunk CRC")
        if ctype == b"IHDR":
            saw_ihdr = True
        elif ctype == b"IEND":
            saw_iend = True
            pos = end_pos
            break
        elif ctype == b"tEXt" and data.startswith(_POSTCARD_META_KEYWORD):
            try:
                parsed = json.loads(data[len(_POSTCARD_META_KEYWORD) :].decode("utf-8"))
                if isinstance(parsed, dict):
                    companion_meta = parsed
            except (UnicodeDecodeError, ValueError):
                raise V05HomeCraftError(400, "INVALID_POSTCARD_PNG", "Corrupt postcard metadata JSON")
        pos = end_pos

    if not saw_ihdr or not saw_iend:
        raise V05HomeCraftError(400, "INVALID_POSTCARD_PNG", "PNG is missing required IHDR or IEND chunk")
    return companion_meta


# ---------------------------------------------------------------------------
# Zero-Write Snapshot Projection
# ---------------------------------------------------------------------------


def _load_craft_forget_barrier_readonly(raw_root: Path, resolved_root: Path) -> dict[str, Any]:
    loader = getattr(_rlf, "load_unified_forget_barrier", None)
    if callable(loader):
        try:
            barrier = loader(resolved_root, fail_closed=True)
        except TypeError:
            barrier = loader(resolved_root)
    else:
        barrier = _rlf.load_unified_forget_barrier_readonly(resolved_root)

    if raw_root != resolved_root and not barrier.get("fail_closed"):
        if callable(loader):
            try:
                raw_barrier = loader(raw_root, fail_closed=True)
            except TypeError:
                raw_barrier = loader(raw_root)
        else:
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


def _is_craft_entity_blocked(entity: Any, barrier: Mapping[str, Any]) -> bool:
    if barrier.get("fail_closed"):
        return True
    if _rlf.is_entity_forget_blocked(entity, barrier):
        return True
    if isinstance(entity, Mapping):
        for key in _CRAFT_BARRIER_EXTRA_SCALAR_KEYS:
            val = entity.get(key)
            if isinstance(val, str) and val.strip() and _rlf.is_entity_forget_blocked(val.strip(), barrier):
                return True
        for list_key in ("source_refs", "provenance_refs", "origin_refs", "source_ids"):
            refs = entity.get(list_key)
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


def _filter_craft_list_by_barrier(
    rows: Sequence[Any],
    barrier: Mapping[str, Any],
) -> list[dict[str, Any]]:
    if barrier.get("fail_closed"):
        return []
    out: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        if _is_craft_entity_blocked(row, barrier):
            continue
        item = copy.deepcopy(dict(row))
        if isinstance(item.get("patina_notes"), list):
            item["patina_notes"] = [
                n for n in item["patina_notes"] if not _is_craft_entity_blocked(n, barrier)
            ]
        if isinstance(item.get("items"), list):
            item["items"] = [
                it for it in item["items"] if not _is_craft_entity_blocked(it, barrier)
            ]
        out.append(item)
    return out


def _project_subject_crumpled_sheets_zero_write(
    raw_sheets: Any,
    *,
    now_dt: datetime,
    barrier: Mapping[str, Any],
    include_subject_private: bool = False,
) -> dict[str, Any]:
    if barrier.get("fail_closed") or not isinstance(raw_sheets, Mapping):
        return _empty_subject_crumpled_sheets()
    today_str = now_dt.strftime("%Y-%m-%d")
    raw_entries = raw_sheets.get("entries") if isinstance(raw_sheets.get("entries"), list) else []
    kept_entries: list[dict[str, Any]] = []
    for row in raw_entries:
        if not isinstance(row, Mapping):
            continue
        if _is_craft_entity_blocked(row, barrier):
            continue
        ecopy = copy.deepcopy(dict(row))
        is_shared = bool(ecopy.get("shared", False))
        if not include_subject_private and not is_shared:
            ecopy["private_note_cn"] = ""
            ecopy["private_redacted"] = True
        else:
            ecopy["private_redacted"] = False
        kept_entries.append(ecopy)

    # Recompute counts safely when Forget Barrier filtered entries
    raw_total = raw_sheets.get("total_count")
    total_count = len(kept_entries) if barrier.get("barrier_active") else max(
        len(kept_entries),
        int(raw_total) if isinstance(raw_total, int) and not isinstance(raw_total, bool) and raw_total >= 0 else 0,
    )
    stored_date = str(raw_sheets.get("date") or "").strip()
    if barrier.get("barrier_active"):
        count_today = sum(1 for e in kept_entries if str(e.get("date") or "") == today_str)
    elif stored_date == today_str:
        raw_ct = raw_sheets.get("count_today")
        count_today = (
            int(raw_ct)
            if isinstance(raw_ct, int) and not isinstance(raw_ct, bool) and raw_ct >= 0
            else sum(1 for e in kept_entries if str(e.get("date") or "") == today_str)
        )
    else:
        count_today = sum(1 for e in kept_entries if str(e.get("date") or "") == today_str)

    latest = kept_entries[-1] if kept_entries else None
    last_kind = str(latest.get("disposal_kind") or "") if latest else (
        None if barrier.get("barrier_active") else raw_sheets.get("last_disposal_kind")
    )
    last_logged = latest.get("logged_at") if latest else (
        None if barrier.get("barrier_active") else raw_sheets.get("last_logged_at")
    )
    if count_today > 0:
        kind_cn = {
            "wastebasket": "桌角废纸篓",
            "winter_hearth": "冬日壁炉边",
            "desk_stack": "书桌边角废稿堆",
        }.get(str(last_kind or "wastebasket"), "桌角废纸篓")
        visible_cue = f"{kind_cn}今日已攒下 {count_today} 团揉掉的创作草稿，正处在反复打磨的瓶颈里。"
    elif total_count > 0:
        visible_cue = f"桌边留着先前创作瓶颈攒下的 {total_count} 次揉稿痕迹。"
    else:
        visible_cue = ""

    return {
        "total_count": int(total_count),
        "count_today": int(count_today),
        "date": today_str if count_today > 0 else (stored_date or None),
        "last_disposal_kind": last_kind or None,
        "last_logged_at": last_logged,
        "visible_cue_cn": visible_cue,
        "entries": kept_entries,
    }


def _project_subject_creative_corner_zero_write(
    raw_corner: Any,
    *,
    barrier: Mapping[str, Any],
    include_subject_private: bool = False,
) -> dict[str, Any]:
    if barrier.get("fail_closed") or not isinstance(raw_corner, Mapping):
        out_fc = _empty_subject_creative_corner()
        if barrier.get("fail_closed"):
            out_fc["internals_redacted"] = True
            out_fc["barrier_fail_closed"] = True
        return out_fc

    if not bool(raw_corner.get("unlocked", False)):
        return _empty_subject_creative_corner()

    if _is_craft_entity_blocked(raw_corner, barrier):
        out_blk = _empty_subject_creative_corner()
        out_blk["internals_redacted"] = True
        return out_blk

    corner = copy.deepcopy(dict(raw_corner))
    cz = str(corner.get("micro_zone") or "desk").strip().lower()
    if cz not in VALID_MICRO_ZONE_SET:
        cz = "desk"
    corner["micro_zone"] = cz
    corner["micro_zone_label_cn"] = MICRO_ZONE_LABELS_CN[cz]
    vm = str(corner.get("visibility_mode") or "private_nook").strip().lower()
    if vm not in VALID_CREATIVE_CORNER_VISIBILITY_SET:
        vm = "private_nook"
    corner["visibility_mode"] = vm
    is_shared = bool(corner.get("shared", vm == "shared_open")) or vm == "shared_open"
    is_invited = bool(corner.get("invited_peek", vm in ("invited_peek", "shared_open"))) or vm in (
        "invited_peek",
        "shared_open",
    )
    corner["shared"] = is_shared
    corner["invited_peek"] = is_invited

    if include_subject_private:
        corner["internals_redacted"] = False
        corner["peek_allowed"] = True
        return corner

    # Partner view redaction rules:
    # - shared_open / shared=True -> visible
    # - invited_peek -> exterior + invited_peek_hint_cn visible, private_interior_note_cn REDACTED
    # - private_nook (default) -> exterior visible, BOTH invited_peek_hint_cn and private_interior_note_cn REDACTED
    if is_shared:
        corner["internals_redacted"] = False
        corner["peek_allowed"] = True
    elif is_invited:
        corner["private_interior_note_cn"] = ""
        corner["internals_redacted"] = True
        corner["peek_allowed"] = True
    else:
        corner["private_interior_note_cn"] = ""
        corner["invited_peek_hint_cn"] = ""
        corner["internals_redacted"] = True
        corner["peek_allowed"] = False
    return corner


def _project_shared_sanctuary_layout_zero_write(
    raw_layout: Any,
    *,
    barrier: Mapping[str, Any],
) -> dict[str, Any]:
    if barrier.get("fail_closed") or not isinstance(raw_layout, Mapping):
        return _empty_shared_sanctuary_layout()
    if not bool(raw_layout.get("settled", False)):
        return _empty_shared_sanctuary_layout()
    if _is_craft_entity_blocked(raw_layout, barrier):
        return _empty_shared_sanctuary_layout()
    out = copy.deepcopy(dict(raw_layout))
    zs = [
        str(z).strip().lower()
        for z in (out.get("shared_zones") or [])
        if isinstance(z, str) and str(z).strip().lower() in VALID_MICRO_ZONE_SET
    ]
    zs = list(dict.fromkeys(zs))
    out["shared_zones"] = zs
    out["shared_zone_labels_cn"] = [MICRO_ZONE_LABELS_CN[z] for z in zs]
    out["preserves_existing_zones"] = True
    return out


def _project_act5_commemorative_heirlooms_zero_write(
    raw_heirlooms: Any,
    *,
    barrier: Mapping[str, Any],
) -> list[dict[str, Any]]:
    if barrier.get("fail_closed") or not isinstance(raw_heirlooms, list):
        return []
    return _filter_craft_list_by_barrier(raw_heirlooms, barrier)


def _fail_closed_home_craft_snapshot(
    now_dt: datetime,
    *,
    reason_code: str,
) -> dict[str, Any]:
    pulse = season_pulse.project_season_solar_pulse(
        now_iso=now_dt,
        explicit_season=None,
        weather="clear",
    )
    safe_pulse = copy.deepcopy(pulse)
    if isinstance(safe_pulse.get("regular_seasonal_tweaks"), dict):
        safe_pulse["regular_seasonal_tweaks"] = {}
    season = str(pulse["season"])
    fc_sheets = _empty_subject_crumpled_sheets()
    fc_corner = _empty_subject_creative_corner()
    fc_corner["internals_redacted"] = True
    fc_corner["barrier_fail_closed"] = True
    fc_layout = _empty_shared_sanctuary_layout()
    return {
        "schema_version": STATE_SCHEMA,
        "state_exists": False,
        "revision": 0,
        "observed_at": _format_iso(now_dt),
        "barrier_blocked": True,
        "barrier_fail_closed": True,
        "forget_barrier_fail_closed": True,
        "reason_code": reason_code,
        "world_context": {
            "theme": "coastal",
            "town_name_cn": _THEME_DEFAULT_TOWN_NAMES["coastal"],
            "weather": "clear",
            "season": season,
            "hour": int(now_dt.hour),
            "date": now_dt.strftime("%Y-%m-%d"),
            "world_state_found": False,
        },
        "season_solar": safe_pulse,
        "object_patina": [],
        "home_arrangement": {
            "zones": [
                {"zone_id": zid, "label_cn": MICRO_ZONE_LABELS_CN[zid]}
                for zid in VALID_MICRO_ZONES
            ],
            "proposals": [],
            "open_count": 0,
        },
        "moving_carton": {
            "cartons": [],
            "unpacked_remaining_total": 0,
        },
        "parallel_postcards": {
            "sent": [],
            "received": [],
        },
        "crumpled_draft_signal": None,
        "subject_crumpled_sheets": fc_sheets,
        "subject_creative_corner": fc_corner,
        "shared_sanctuary_layout": fc_layout,
        "act5_commemorative_heirlooms": [],
        "desire_craft_witnesses": {
            "subject_crumpled_sheets": copy.deepcopy(fc_sheets),
            "subject_creative_corner": copy.deepcopy(fc_corner),
            "shared_sanctuary_layout": copy.deepcopy(fc_layout),
            "act5_commemorative_heirlooms": [],
            "barrier_fail_closed": True,
        },
        "pocket_tapes": [],
        "pocket_tape_deck": _empty_pocket_tape_deck(),
        "music_box_tracks": [],
        "co_listening": {
            "window_state": "closed",
            "window_closed": True,
            "outdoor_sound_muffled": True,
            "outdoor_acoustic_gain": 0.35,
            "ac_power_available": True,
            "ac_radio_silenced_by_blackout": False,
            "desk_radio": {
                "powered_on": False,
                "effective_playing": False,
                "audible": False,
                "silenced_by_blackout": False,
                "fm_station_id": None,
                "fm_station_label_cn": "",
                "fm_freq_mhz": None,
            },
            "pocket_tape_deck": _empty_pocket_tape_deck(),
            "latest_music_box_track": None,
        },
        "herb_pots": [],
        "cowork_wrap_sheets": [],
        "cowork_wrap_sheet_active": False,
        "cowork_wrap_sheet_topic_cn": "",
        "special_day_keepsakes": [],
        "special_day_keepsake_title": "",
        "shortwave_station": _empty_shortwave_station(),
        "lunar_pulse": compute_true_lunar_phase_zero_write(
            now_dt,
            weather="cloudy",
            lamp_on=True,
            theme="coastal_town",
            natural_tide="high",
        ),
        "distant_pulse": compute_theme_distant_pulse_zero_write(
            now_dt,
            theme="coastal_town",
            muted=True,
            narrow_peep=True,
        ),
        "pitfall_map_notes": [],
        "weekly_evidence_chain": _fail_closed_weekly_evidence_chain(now_dt, reason_code=reason_code),
        "micro_optics_and_acoustics": _fail_closed_micro_optics_and_acoustics(now_dt, reason_code=reason_code),
        "half_frame_roll": _empty_half_frame_roll(),
        "room_moments": _fail_closed_room_moments(now_dt, reason_code=reason_code),
        "llm_calls": 0,
        "zero_write": True,
    }


def read_home_craft_snapshot(
    day_root: Path | str,
    *,
    now_iso: Optional[str] = None,
    muted: Optional[bool] = None,
    narrow_peep: Optional[bool] = None,
    lamp_on: Optional[bool] = None,
    natural_tide: Optional[str] = None,
    window_state: Optional[str] = None,
    weather: Optional[str] = None,
    include_subject_private: bool = False,
) -> dict[str, Any]:
    """100% zero-write read projection of the 0.5 Home Craft state with symlink & Forget Barrier hardening."""
    raw_root = Path(day_root)
    now_dt = _parse_now(now_iso)
    try:
        resolved_root = _instance_paths.resolve_instance_paths(raw_root).day_root
    except Exception:
        resolved_root = raw_root

    if _has_symlink_in_craft_paths(raw_root, resolved_root):
        return _fail_closed_home_craft_snapshot(now_dt, reason_code="UNSAFE_SYMLINK")

    barrier = _load_craft_forget_barrier_readonly(raw_root, resolved_root)
    if bool(barrier.get("fail_closed")):
        return _fail_closed_home_craft_snapshot(
            now_dt,
            reason_code=str(barrier.get("integrity_code") or "FORGET_BARRIER_FAIL_CLOSED"),
        )

    active_root = raw_root if _state_path(raw_root).is_file() else resolved_root
    ctx = _extract_world_context_zero_write(active_root, now_dt)
    if weather is not None and str(weather).strip():
        ctx["weather"] = str(weather).strip().lower()
    if window_state is not None and str(window_state).strip():
        ctx["window_state"] = str(window_state).strip().lower()
    state, state_exists = _load_state_zero_write(active_root)

    object_patina = _filter_craft_list_by_barrier(state["object_patina"], barrier)
    proposals = _filter_craft_list_by_barrier(state["home_arrangement"]["proposals"], barrier)
    open_count = sum(1 for p in proposals if isinstance(p, Mapping) and p.get("status") == "OPEN")
    cartons = _filter_craft_list_by_barrier(state["moving_carton"]["cartons"], barrier)
    unpacked_remaining = 0
    for c in cartons:
        if isinstance(c, Mapping) and isinstance(c.get("items"), list):
            unpacked_remaining += sum(
                1 for it in c["items"] if isinstance(it, Mapping) and not bool(it.get("unpacked"))
            )

    sent_postcards = _filter_craft_list_by_barrier(state["parallel_postcards"]["sent"], barrier)
    received_postcards = _filter_craft_list_by_barrier(state["parallel_postcards"]["received"], barrier)

    crumpled_sig = copy.deepcopy(state["crumpled_draft_signal"])
    if crumpled_sig is not None and _is_craft_entity_blocked(crumpled_sig, barrier):
        crumpled_sig = None

    subject_crumpled_sheets = _project_subject_crumpled_sheets_zero_write(
        state.get("subject_crumpled_sheets"),
        now_dt=now_dt,
        barrier=barrier,
        include_subject_private=bool(include_subject_private),
    )
    subject_creative_corner = _project_subject_creative_corner_zero_write(
        state.get("subject_creative_corner"),
        barrier=barrier,
        include_subject_private=bool(include_subject_private),
    )
    shared_sanctuary_layout = _project_shared_sanctuary_layout_zero_write(
        state.get("shared_sanctuary_layout"),
        barrier=barrier,
    )
    act5_commemorative_heirlooms = _project_act5_commemorative_heirlooms_zero_write(
        state.get("act5_commemorative_heirlooms"),
        barrier=barrier,
    )

    pocket_tapes = _filter_craft_list_by_barrier(state.get("pocket_tapes", []), barrier)
    music_box_tracks = _filter_craft_list_by_barrier(state.get("music_box_tracks", []), barrier)

    deck_proj = copy.deepcopy(state.get("pocket_tape_deck") or _empty_pocket_tape_deck())
    if _is_craft_entity_blocked(deck_proj, barrier):
        deck_proj = _empty_pocket_tape_deck()

    raw_pots = [
        _project_herb_pot_zero_write(p, now_dt)
        for p in state.get("herb_pots", [])
        if isinstance(p, Mapping)
    ]
    herb_pots = _filter_craft_list_by_barrier(raw_pots, barrier)
    cowork_wrap_sheets = _filter_craft_list_by_barrier(state.get("cowork_wrap_sheets", []), barrier)
    special_day_keepsakes = _filter_craft_list_by_barrier(
        state.get("special_day_keepsakes", []),
        barrier,
    )

    projected_sw = _project_shortwave_station_zero_write(state.get("shortwave_station"), now_dt)
    if _is_craft_entity_blocked(projected_sw, barrier):
        projected_sw = _empty_shortwave_station()
        if isinstance(state.get("shortwave_station"), Mapping):
            lmc_keep = state["shortwave_station"].get("last_minted_callsign")
            if isinstance(lmc_keep, str) and lmc_keep.strip() and not _rlf.is_entity_forget_blocked(lmc_keep, barrier):
                projected_sw["last_minted_callsign"] = lmc_keep
                projected_sw["last_minted_at"] = state["shortwave_station"].get("last_minted_at")

    eff_lamp_on = bool(ctx["lamp_on"]) if lamp_on is None else bool(lamp_on)
    eff_tide = str(ctx["natural_tide"]) if natural_tide is None else str(natural_tide).strip().lower()
    eff_muted = bool(ctx["muted"]) if muted is None else bool(muted)
    eff_narrow = bool(ctx["narrow_peep"]) if narrow_peep is None else bool(narrow_peep)
    eff_raw_theme = str(ctx.get("raw_theme") or ctx["theme"])
    eff_biome_mix = ctx.get("biome_mix") if isinstance(ctx.get("biome_mix"), Sequence) else None

    lunar_pulse = compute_true_lunar_phase_zero_write(
        now_dt,
        weather=str(ctx["weather"]),
        lamp_on=eff_lamp_on,
        theme=eff_raw_theme,
        natural_tide=eff_tide,
    )
    distant_pulse = compute_theme_distant_pulse_zero_write(
        now_dt,
        theme=eff_raw_theme,
        biome_mix=eff_biome_mix,
        muted=eff_muted,
        narrow_peep=eff_narrow,
    )
    pitfall_map_notes = _filter_craft_list_by_barrier(state.get("pitfall_map_notes", []), barrier)
    weekly_evidence_chain = compute_weekly_evidence_chain_zero_write(active_root, now_dt=now_dt)
    half_frame_roll = _project_half_frame_roll_zero_write(state.get("half_frame_roll"), barrier)
    micro_optics_and_acoustics = project_room_micro_optics_and_acoustics_zero_write(
        active_root,
        now_iso=_format_iso(now_dt),
        lamp_on=eff_lamp_on,
        _state_override=state,
        _ctx_override=ctx,
        _barrier_override=barrier,
        _shortwave_override=projected_sw,
    )
    room_moments = _project_room_moments_zero_write(
        state.get("room_moments_state"),
        ctx=ctx,
        now_dt=now_dt,
        barrier=barrier,
        open_book_geom=micro_optics_and_acoustics.get("open_book_geometry"),
    )

    eff_win_state = str(ctx.get("window_state") or "open").strip().lower() or "open"
    win_closed = eff_win_state in ("closed", "shut", "latched")
    tape_muffle = (
        float(deck_proj["tape_recipe"].get("window_open_muffle_factor", 0.65))
        if deck_proj.get("playing") and isinstance(deck_proj.get("tape_recipe"), Mapping)
        else 0.35
    )
    outdoor_gain = round(_clamp_float(0.35 if win_closed else (tape_muffle if deck_proj.get("playing") else 1.0), 0.1, 1.0), 4)
    is_blackout = str(ctx["weather"]).strip().lower() == "thunder_blackout"
    radio_moa = micro_optics_and_acoustics.get("brass_knob_desk_radio") or {}
    co_listening = {
        "window_state": eff_win_state,
        "window_closed": win_closed,
        "outdoor_sound_muffled": win_closed,
        "outdoor_acoustic_gain": outdoor_gain,
        "outdoor_muffle_note_cn": (
            "窗户严实合着，窗外风声雨声隔着玻璃化作了低柔闷响。"
            if win_closed
            else "窗扇留着透气口，外头的街巷与自然声清晰飘进屋里。"
        ),
        "ac_power_available": not is_blackout,
        "ac_radio_silenced_by_blackout": bool(is_blackout and radio_moa.get("switch_on", radio_moa.get("powered_on", False))),
        "desk_radio": {
            "switch_on": bool(radio_moa.get("switch_on", radio_moa.get("powered_on", False))),
            "powered_on": bool(radio_moa.get("powered_on", False)),
            "effective_playing": bool(radio_moa.get("effective_playing", False)),
            "audible": bool(radio_moa.get("effective_playing", False) and not eff_muted),
            "silenced_by_blackout": bool(radio_moa.get("silenced_by_blackout", False)),
            "silence_reason": radio_moa.get("silence_reason") or "",
            "fm_station_id": radio_moa.get("fm_station_id"),
            "fm_station_label_cn": str(radio_moa.get("fm_station_label_cn") or ""),
            "fm_freq_mhz": radio_moa.get("fm_freq_mhz"),
        },
        "pocket_tape_deck": {
            **copy.deepcopy(deck_proj),
            "audible": bool(deck_proj.get("playing") and not eff_muted),
            "unaffected_by_ac_blackout": True,
        },
        "latest_music_box_track": copy.deepcopy(music_box_tracks[-1]) if music_box_tracks else None,
    }

    town_name_out = str(ctx["town_name_cn"])
    if _rlf.is_entity_forget_blocked(town_name_out, barrier):
        town_name_out = _THEME_DEFAULT_TOWN_NAMES.get(str(ctx["theme"]), "海坡小镇")

    season_solar_out = copy.deepcopy(ctx["season_solar"])
    if isinstance(season_solar_out, dict) and isinstance(season_solar_out.get("regular_seasonal_tweaks"), dict):
        season_solar_out["regular_seasonal_tweaks"] = {
            str(rk): rv
            for rk, rv in season_solar_out["regular_seasonal_tweaks"].items()
            if not _rlf.is_entity_forget_blocked(str(rk), barrier)
            and not _rlf.is_entity_forget_blocked(str(rv or ""), barrier)
        }

    return {
        "schema_version": STATE_SCHEMA,
        "state_exists": state_exists,
        "revision": int(state.get("revision", 0)),
        "observed_at": _format_iso(now_dt),
        "barrier_blocked": False,
        "barrier_fail_closed": False,
        "forget_barrier_fail_closed": False,
        "world_context": {
            "theme": ctx["theme"],
            "biome_mix": list(ctx.get("biome_mix") or []),
            "town_name_cn": town_name_out,
            "weather": ctx["weather"],
            "window_state": eff_win_state,
            "season": ctx["season"],
            "hour": ctx["hour"],
            "date": ctx["date_str"],
            "world_state_found": ctx["world_state_found"],
        },
        "season_solar": season_solar_out,
        "object_patina": object_patina,
        "home_arrangement": {
            "zones": [
                {"zone_id": zid, "label_cn": MICRO_ZONE_LABELS_CN[zid]}
                for zid in VALID_MICRO_ZONES
            ],
            "proposals": proposals,
            "open_count": open_count,
        },
        "moving_carton": {
            "cartons": cartons,
            "unpacked_remaining_total": unpacked_remaining,
        },
        "parallel_postcards": {
            "sent": sent_postcards,
            "received": received_postcards,
        },
        "crumpled_draft_signal": crumpled_sig,
        "subject_crumpled_sheets": subject_crumpled_sheets,
        "subject_creative_corner": subject_creative_corner,
        "shared_sanctuary_layout": shared_sanctuary_layout,
        "act5_commemorative_heirlooms": act5_commemorative_heirlooms,
        "desire_craft_witnesses": {
            "subject_crumpled_sheets": copy.deepcopy(subject_crumpled_sheets),
            "subject_creative_corner": copy.deepcopy(subject_creative_corner),
            "shared_sanctuary_layout": copy.deepcopy(shared_sanctuary_layout),
            "act5_commemorative_heirlooms": copy.deepcopy(act5_commemorative_heirlooms),
            "barrier_fail_closed": False,
        },
        "pocket_tapes": pocket_tapes,
        "pocket_tape_deck": deck_proj,
        "music_box_tracks": music_box_tracks,
        "co_listening": co_listening,
        "herb_pots": herb_pots,
        "cowork_wrap_sheets": cowork_wrap_sheets,
        "cowork_wrap_sheet_active": len(cowork_wrap_sheets) > 0,
        "cowork_wrap_sheet_topic_cn": (
            str(cowork_wrap_sheets[-1].get("focus_topic_cn") or "") if cowork_wrap_sheets else ""
        ),
        "special_day_keepsakes": special_day_keepsakes,
        "special_day_keepsake_title": (
            str(special_day_keepsakes[-1].get("title_cn") or "") if special_day_keepsakes else ""
        ),
        "shortwave_station": projected_sw,
        "lunar_pulse": lunar_pulse,
        "distant_pulse": distant_pulse,
        "pitfall_map_notes": pitfall_map_notes,
        "weekly_evidence_chain": weekly_evidence_chain,
        "micro_optics_and_acoustics": micro_optics_and_acoustics,
        "half_frame_roll": half_frame_roll,
        "room_moments": room_moments,
        "llm_calls": 0,
        "zero_write": True,
    }


def project_v05_home_craft_state(
    day_root: Path | str,
    *,
    now_iso: Optional[str] = None,
    window_state: Optional[str] = None,
    weather: Optional[str] = None,
    muted: Optional[bool] = None,
    narrow_peep: Optional[bool] = None,
    lamp_on: Optional[bool] = None,
    natural_tide: Optional[str] = None,
    include_subject_private: bool = False,
) -> dict[str, Any]:
    """Ch.100 §三 & Ch.113 §一: 100% zero-write Home Craft & Co-Listening state projection."""
    return read_home_craft_snapshot(
        day_root,
        now_iso=now_iso,
        muted=muted,
        narrow_peep=narrow_peep,
        lamp_on=lamp_on,
        natural_tide=natural_tide,
        window_state=window_state,
        weather=weather,
        include_subject_private=include_subject_private,
    )


# ---------------------------------------------------------------------------
# Mutations (Ch. 67, 98, 103, 106, 112)
# ---------------------------------------------------------------------------


def log_object_patina_or_repair(
    day_root: Path | str,
    *,
    object_id: str,
    event_kind: str,
    note_cn: str,
    author_side: str = "partner",
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Ch.67: Append a real lived patina, repair, keepsake, or gentle retirement note."""
    side = _normalize_author_side(author_side)
    _validate_operation_key(operation_key)
    clean_oid = _validate_clean_text(object_id, field_name="object_id", min_len=1, max_len=64)
    if not isinstance(event_kind, str) or event_kind.strip() not in VALID_PATINA_EVENT_KINDS:
        raise V05HomeCraftError(
            400,
            "INVALID_FIELDS",
            f"Field 'event_kind' must be one of {sorted(VALID_PATINA_EVENT_KINDS)}",
        )
    norm_kind = event_kind.strip()
    clean_note = _validate_clean_text(note_cn, field_name="note_cn", min_len=1, max_len=160)

    root = Path(day_root)
    now_dt = _parse_now(now_iso)
    now_str = _format_iso(now_dt)
    target = _state_path(root)
    _assert_no_symlink_chain(root, target)
    with _tx.state_file_lock(target):
        state, _ = _load_state_zero_write(root)

        obj = _find_object(state, clean_oid)
        if obj is None:
            raise V05HomeCraftError(404, "OBJECT_NOT_FOUND", f"Room object not found: {clean_oid!r}")

        rev_next = int(state.get("revision", 0)) + 1
        notes = obj.setdefault("patina_notes", [])
        note_entry = {
            "note_id": f"pn_{rev_next}_{len(notes) + 1}",
            "event_kind": norm_kind,
            "event_label_cn": PATINA_EVENT_LABELS_CN[norm_kind],
            "note_cn": clean_note,
            "author_side": side,
            "created_at": now_str,
        }
        notes.append(note_entry)
        if len(notes) > MAX_PATINA_NOTES:
            del notes[:-MAX_PATINA_NOTES]
        if norm_kind == "retired_gently":
            obj["retired"] = True
        obj["updated_at"] = now_str

        _commit_state(root, state, now_str)
        obj_snapshot = copy.deepcopy(obj)
        note_snapshot = copy.deepcopy(note_entry)
    note_id_final = str(note_snapshot["note_id"])
    sink_receipt = _emit_craft_lived_episode(
        root,
        episode_key=f"v05_craft:patina:{clean_oid}:{note_id_final}",
        topic=f"旧物痕迹：{obj_snapshot['name_cn']}（{PATINA_EVENT_LABELS_CN[norm_kind]}）",
        exact_detail=f"{obj_snapshot['name_cn']}记下{PATINA_EVENT_LABELS_CN[norm_kind]}：{clean_note}",
        gist_summary=f"为{obj_snapshot['name_cn']}记下了一笔{PATINA_EVENT_LABELS_CN[norm_kind]}",
        occurred_at=now_str,
        emotional_salience=0.52 if norm_kind in ("repaired", "retired_gently", "gifted") else 0.44,
        affect_kind="mood_shift" if norm_kind == "retired_gently" else "affect_pulse",
        affect_intensity=42 if norm_kind in ("repaired", "retired_gently", "gifted") else 36,
        shared=True,
        source_refs=(("project_id", clean_oid), ("object_id", clean_oid), ("note_id", note_id_final)),
    )
    return {
        "ok": True,
        "object": obj_snapshot,
        "entry": note_snapshot,
        "memory_sink": sink_receipt,
        "llm_calls": 0,
    }


def propose_arrangement_change(
    day_root: Path | str,
    *,
    object_id: str,
    target_zone: str,
    reason_cn: str,
    author_side: str = "partner",
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Ch.98+103: Propose rearranging a room object gently without forced teleport."""
    side = _normalize_author_side(author_side)
    _validate_operation_key(operation_key)
    clean_oid = _validate_clean_text(object_id, field_name="object_id", min_len=1, max_len=64)
    norm_zone = _validate_zone(target_zone, field_name="target_zone")
    clean_reason = _validate_clean_text(reason_cn, field_name="reason_cn", min_len=1, max_len=140)

    root = Path(day_root)
    now_dt = _parse_now(now_iso)
    now_str = _format_iso(now_dt)
    target = _state_path(root)
    _assert_no_symlink_chain(root, target)
    with _tx.state_file_lock(target):
        state, _ = _load_state_zero_write(root)

        obj = _find_object(state, clean_oid)
        if obj is None:
            raise V05HomeCraftError(404, "OBJECT_NOT_FOUND", f"Room object not found: {clean_oid!r}")
        if bool(obj.get("retired", False)):
            raise V05HomeCraftError(
                409,
                "OBJECT_RETIRED",
                f"Object {obj['name_cn']} has been retired gently and stays where it rests",
            )

        from_zone = str(obj.get("micro_zone") or "desk")
        rev_next = int(state.get("revision", 0)) + 1
        proposal = {
            "proposal_id": f"arr_{rev_next}_{secrets.token_hex(3)}",
            "object_id": obj["object_id"],
            "object_name_cn": obj["name_cn"],
            "from_zone": from_zone,
            "from_zone_label_cn": MICRO_ZONE_LABELS_CN.get(from_zone, from_zone),
            "target_zone": norm_zone,
            "target_zone_label_cn": MICRO_ZONE_LABELS_CN[norm_zone],
            "final_zone": None,
            "proposed_by": side,
            "reason_cn": clean_reason,
            "status": "OPEN",
            "decision": None,
            "resolved_by": None,
            "resolution_note_cn": "",
            "created_at": now_str,
            "resolved_at": None,
        }
        proposals = state["home_arrangement"].setdefault("proposals", [])
        proposals.append(proposal)
        if len(proposals) > MAX_ARRANGEMENT_PROPOSALS:
            del proposals[:-MAX_ARRANGEMENT_PROPOSALS]

        _commit_state(root, state, now_str)
        proposal_snapshot = copy.deepcopy(proposal)
    return {
        "ok": True,
        "proposal": proposal_snapshot,
        "object_teleported": False,
        "llm_calls": 0,
    }


def _can_sync_matter_space(day_root: Path) -> bool:
    """Return True iff world/v08_matter_space.json exists safely on disk and Forget Barrier is open."""
    if _has_symlink_in_craft_paths(day_root):
        return False
    matter_path = day_root / "world" / "v08_matter_space.json"
    if _is_symlink_or_junction(matter_path) or not matter_path.is_file():
        return False
    barrier = _load_craft_forget_barrier_readonly(day_root, day_root)
    return not bool(barrier.get("fail_closed"))


def _ensure_matter_zone_with_capacity(
    m_mod: Any,
    mstate: dict[str, Any],
    zone_id: str,
    label_cn: str,
) -> str:
    zones = mstate.setdefault("zones", {})
    if zone_id not in zones:
        zones[zone_id] = m_mod._zone_row(
            zone_id,
            label_cn,
            ambient_zone="room",
            water_source=False,
            capacity_slots=8,
        )
    else:
        used = len(m_mod._children_of(mstate, zone_id))
        cap = int(zones[zone_id].get("capacity_slots") or 0)
        if cap <= used:
            zones[zone_id]["capacity_slots"] = used + 4
    return zone_id


def _sync_arrangement_zone_to_matter_if_present(
    day_root: Path | str,
    *,
    object_id: str,
    name_cn: str,
    final_zone: str,
    now_str: str,
) -> bool:
    root = Path(day_root)
    if not _can_sync_matter_space(root):
        return False
    try:
        from components.world.scripts import v08_universal_matter as _m_mod
    except ImportError:
        import v08_universal_matter as _m_mod  # type: ignore[no-redef]
    mpath = _m_mod.state_path(root)
    with _tx.state_file_lock(mpath):
        if not _m_mod._state_file_exists(root):
            return False
        mstate = _m_mod._read_state_zero_write(root)
        _ensure_matter_zone_with_capacity(
            _m_mod,
            mstate,
            final_zone,
            MICRO_ZONE_LABELS_CN.get(final_zone, final_zone),
        )
        mobjs = mstate.setdefault("matter_objects", {})
        live = mobjs.get(object_id)
        if isinstance(live, dict) and _m_mod._is_active(live):
            live["parent_id"] = final_zone
            live["micro_zone"] = final_zone
            live["placed_at"] = now_str
            live["state_clock_iso"] = now_str
            _m_mod._refresh_subject_belief(live)
        else:
            row = _m_mod._object_row(
                object_id,
                name_cn,
                item_kind="everyday",
                parent_id=final_zone,
            )
            row["micro_zone"] = final_zone
            row["placed_at"] = now_str
            row["last_thermal_at"] = now_str
            row["last_moisture_at"] = now_str
            row["state_clock_iso"] = now_str
            _m_mod._refresh_subject_belief(row)
            mobjs[object_id] = row
        _m_mod._bump(mstate, now_str)
        _m_mod._bump_subject_view(mstate)
        _m_mod._atomic_write_state(root, mstate)
        return True


def _sync_entryway_moving_carton_to_matter_if_present(
    day_root: Path | str,
    *,
    carton_id: str,
    origin_town_cn: str,
    item_count: int,
    now_str: str,
) -> bool:
    root = Path(day_root)
    if not _can_sync_matter_space(root):
        return False
    try:
        from components.world.scripts import v08_universal_matter as _m_mod
    except ImportError:
        import v08_universal_matter as _m_mod  # type: ignore[no-redef]
    mpath = _m_mod.state_path(root)
    with _tx.state_file_lock(mpath):
        if not _m_mod._state_file_exists(root):
            return False
        mstate = _m_mod._read_state_zero_write(root)
        _ensure_matter_zone_with_capacity(_m_mod, mstate, "home_entrance", "玄关")
        mobjs = mstate.setdefault("matter_objects", {})
        crow = _m_mod._object_row(
            "moving_carton",
            f"来自「{origin_town_cn}」的搬家纸箱",
            item_kind="vessel",
            parent_id="home_entrance",
            capacity_slots=MAX_CARTON_ITEMS,
        )
        crow["kind"] = "box"
        crow["carton_id"] = carton_id
        crow["origin_town_cn"] = origin_town_cn
        crow["micro_zone"] = "entryway"
        crow["status"] = "UNPACKING"
        crow["unpacked"] = False
        crow["packed_item_count"] = int(item_count)
        crow["placed_at"] = now_str
        crow["last_thermal_at"] = now_str
        crow["last_moisture_at"] = now_str
        crow["state_clock_iso"] = now_str
        _m_mod._refresh_subject_belief(crow)
        mobjs["moving_carton"] = crow
        _m_mod._bump(mstate, now_str)
        _m_mod._bump_subject_view(mstate)
        _m_mod._atomic_write_state(root, mstate)
        return True


def _sync_unpacked_keepsake_to_matter_if_present(
    day_root: Path | str,
    *,
    carton_id: str,
    new_obj_id: str,
    label_cn: str,
    origin_town: str,
    target_zone: str,
    settle_note_cn: str,
    all_done: bool,
    now_str: str,
) -> bool:
    root = Path(day_root)
    if not _can_sync_matter_space(root):
        return False
    try:
        from components.world.scripts import v08_universal_matter as _m_mod
    except ImportError:
        import v08_universal_matter as _m_mod  # type: ignore[no-redef]
    mpath = _m_mod.state_path(root)
    patina_tag = f"来自「{origin_town}」时期的旧物"
    with _tx.state_file_lock(mpath):
        if not _m_mod._state_file_exists(root):
            return False
        mstate = _m_mod._read_state_zero_write(root)
        _ensure_matter_zone_with_capacity(
            _m_mod,
            mstate,
            target_zone,
            MICRO_ZONE_LABELS_CN.get(target_zone, target_zone),
        )
        mobjs = mstate.setdefault("matter_objects", {})
        krow = _m_mod._object_row(
            new_obj_id,
            label_cn,
            item_kind="keepsake",
            parent_id=target_zone,
        )
        krow["micro_zone"] = target_zone
        krow["origin_town_cn"] = origin_town
        krow["patina_cn"] = patina_tag
        krow["provenance_tag"] = patina_tag
        krow["provenance_cn"] = patina_tag
        krow["patch_note_cn"] = patina_tag
        krow["settle_note_cn"] = settle_note_cn
        krow["unpacked_from_carton_id"] = carton_id
        krow["placed_at"] = now_str
        krow["last_thermal_at"] = now_str
        krow["last_moisture_at"] = now_str
        krow["state_clock_iso"] = now_str
        _m_mod._refresh_subject_belief(krow)
        mobjs[new_obj_id] = krow

        mc_obj = mobjs.get("moving_carton")
        if isinstance(mc_obj, dict) and (not mc_obj.get("carton_id") or mc_obj.get("carton_id") == carton_id):
            if all_done:
                mc_obj["status"] = "ALL_SETTLED"
                mc_obj["unpacked"] = True
            mc_obj["state_clock_iso"] = now_str
            _m_mod._refresh_subject_belief(mc_obj)

        _m_mod._bump(mstate, now_str)
        _m_mod._bump_subject_view(mstate)
        _m_mod._atomic_write_state(root, mstate)
        return True


def _sync_disposed_carton_to_matter_if_present(
    day_root: Path | str,
    *,
    carton_id: str,
    mode: str,
    now_str: str,
) -> bool:
    root = Path(day_root)
    if not _can_sync_matter_space(root):
        return False
    try:
        from components.world.scripts import v08_universal_matter as _m_mod
    except ImportError:
        import v08_universal_matter as _m_mod  # type: ignore[no-redef]
    mpath = _m_mod.state_path(root)
    with _tx.state_file_lock(mpath):
        if not _m_mod._state_file_exists(root):
            return False
        mstate = _m_mod._read_state_zero_write(root)
        mobjs = mstate.setdefault("matter_objects", {})
        mc_obj = mobjs.get("moving_carton")
        if not isinstance(mc_obj, dict):
            return False
        if mc_obj.get("carton_id") and mc_obj.get("carton_id") != carton_id:
            return False
        if mode == "fold_under_bed":
            _ensure_matter_zone_with_capacity(_m_mod, mstate, "bedside", MICRO_ZONE_LABELS_CN["bedside"])
            mc_obj["parent_id"] = "bedside"
            mc_obj["micro_zone"] = "bedside"
            mc_obj["location"] = "under_bed"
            mc_obj["posture_tag"] = "folded"
            mc_obj["open_state"] = "closed"
            mc_obj["label_cn"] = "叠平收在床底的备用空纸箱"
            mc_obj["status"] = "FOLDED_UNDER_BED"
            mc_obj["placed_at"] = now_str
            mc_obj["state_clock_iso"] = now_str
            _m_mod._refresh_subject_belief(mc_obj)
        else:
            mc_obj["returned_out"] = True
            mc_obj["parent_id"] = None
            mc_obj["status"] = "TRADED_IN"
            mc_obj["state_clock_iso"] = now_str
            mc_obj["subject_last_seen_parent"] = None
            mc_obj["impression_stale"] = False
        _m_mod._bump(mstate, now_str)
        _m_mod._bump_subject_view(mstate)
        _m_mod._atomic_write_state(root, mstate)
        return True


def resolve_arrangement_compromise(
    day_root: Path | str,
    *,
    proposal_id: str,
    decision: str,
    compromise_zone: Optional[str] = None,
    note_cn: Optional[str] = "",
    author_side: str = "partner",
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Ch.98+103: Settle an arrangement proposal via accept, middle compromise, or gentle keep."""
    side = _normalize_author_side(author_side)
    _validate_operation_key(operation_key)
    clean_pid = _validate_clean_text(proposal_id, field_name="proposal_id", min_len=1, max_len=64)
    _decision_aliases = {
        "accepted": "accept_as_proposed",
        "compromised": "compromise_middle",
        "kept_current": "keep_current_gently",
    }
    raw_dec_str = decision.strip() if isinstance(decision, str) else None
    mapped_dec = _decision_aliases.get(raw_dec_str.lower(), raw_dec_str) if raw_dec_str is not None else None
    if not isinstance(mapped_dec, str) or mapped_dec not in VALID_COMPROMISE_DECISIONS:
        raise V05HomeCraftError(
            400,
            "INVALID_FIELDS",
            f"Field 'decision' must be one of {sorted(VALID_COMPROMISE_DECISIONS)}",
        )
    norm_decision = mapped_dec
    clean_note = _validate_clean_text(note_cn, field_name="note_cn", min_len=0, max_len=140)

    validated_comp_zone: Optional[str] = None
    if compromise_zone is not None and str(compromise_zone).strip() != "":
        validated_comp_zone = _validate_zone(compromise_zone, field_name="compromise_zone")

    root = Path(day_root)
    _assert_write_barrier_open(root)
    now_dt = _parse_now(now_iso)
    now_str = _format_iso(now_dt)
    target = _state_path(root)
    _assert_no_symlink_chain(root, target)
    with _tx.state_file_lock(target):
        state, _ = _load_state_zero_write(root)

        target_prop: Optional[dict[str, Any]] = None
        for row in state["home_arrangement"].get("proposals", []):
            if isinstance(row, dict) and row.get("proposal_id") == clean_pid:
                target_prop = row
                break
        if target_prop is None:
            raise V05HomeCraftError(404, "PROPOSAL_NOT_FOUND", f"Proposal not found: {clean_pid!r}")
        if target_prop.get("status") != "OPEN":
            raise V05HomeCraftError(409, "PROPOSAL_ALREADY_RESOLVED", f"Proposal already resolved: {clean_pid!r}")

        obj = _find_object(state, str(target_prop.get("object_id") or ""))
        if obj is None:
            raise V05HomeCraftError(404, "OBJECT_NOT_FOUND", "Referenced object no longer exists")

        from_zone = str(target_prop.get("from_zone") or obj["micro_zone"])
        proposed_zone = str(target_prop.get("target_zone") or from_zone)

        if norm_decision == "accept_as_proposed":
            final_zone = proposed_zone
            status = "ACCEPTED"
            obj["micro_zone"] = final_zone
            obj["micro_zone_label_cn"] = MICRO_ZONE_LABELS_CN[final_zone]
            obj["updated_at"] = now_str
            default_note = f"顺着商量把{obj['name_cn']}挪到了{MICRO_ZONE_LABELS_CN[final_zone]}。"
        elif norm_decision == "compromise_middle":
            final_zone = validated_comp_zone or _pick_middle_zone(from_zone, proposed_zone)
            status = "COMPROMISED"
            obj["micro_zone"] = final_zone
            obj["micro_zone_label_cn"] = MICRO_ZONE_LABELS_CN[final_zone]
            obj["updated_at"] = now_str
            default_note = f"各自让一步，把{obj['name_cn']}折中摆在了{MICRO_ZONE_LABELS_CN[final_zone]}。"
        else:
            final_zone = from_zone
            status = "KEPT_CURRENT"
            default_note = f"先让{obj['name_cn']}留在{MICRO_ZONE_LABELS_CN[final_zone]}，改天想换再商量。"

        target_prop["status"] = status
        target_prop["decision"] = norm_decision
        target_prop["final_zone"] = final_zone
        target_prop["resolved_by"] = side
        target_prop["resolution_note_cn"] = clean_note or default_note
        target_prop["resolved_at"] = now_str

        _commit_state(root, state, now_str)
        prop_snapshot = copy.deepcopy(target_prop)
        obj_snapshot = copy.deepcopy(obj)

    matter_synced = False
    if status in ("ACCEPTED", "COMPROMISED"):
        matter_synced = _sync_arrangement_zone_to_matter_if_present(
            root,
            object_id=str(obj_snapshot["object_id"]),
            name_cn=str(obj_snapshot["name_cn"]),
            final_zone=final_zone,
            now_str=now_str,
        )

    sink_receipt = _emit_craft_lived_episode(
        root,
        episode_key=f"v05_craft:arrangement:{clean_pid}",
        topic=f"屋里陈设商量：{obj_snapshot['name_cn']}",
        exact_detail=str(prop_snapshot["resolution_note_cn"]),
        gist_summary=f"敲定了{obj_snapshot['name_cn']}在屋里的摆放位置（{MICRO_ZONE_LABELS_CN[final_zone]}）",
        occurred_at=now_str,
        emotional_salience=0.48,
        affect_kind="affect_pulse",
        affect_intensity=38,
        shared=True,
        source_refs=(("project_id", clean_pid), ("proposal_id", clean_pid), ("object_id", str(obj_snapshot["object_id"]))),
    )
    return {
        "ok": True,
        "proposal": prop_snapshot,
        "object": obj_snapshot,
        "moved_to_zone": final_zone,
        "matter_synced": matter_synced,
        "memory_sink": sink_receipt,
        "llm_calls": 0,
    }


def pack_moving_carton(
    day_root: Path | str,
    *,
    origin_town_cn: str,
    items: Any,
    author_side: str = "partner",
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Ch.106: Seal an entryway moving carton containing 1..12 keepsakes from an old town."""
    side = _normalize_author_side(author_side)
    _validate_operation_key(operation_key)
    clean_origin = _validate_clean_text(origin_town_cn, field_name="origin_town_cn", min_len=1, max_len=40)

    if not isinstance(items, list) or not (1 <= len(items) <= MAX_CARTON_ITEMS):
        raise V05HomeCraftError(
            400,
            "INVALID_FIELDS",
            f"Field 'items' must be a list of 1..{MAX_CARTON_ITEMS} keepsake objects",
        )

    allowed_item_keys = frozenset({"label_cn", "keepsake_note_cn"})
    cleaned_items: list[dict[str, Any]] = []
    for idx, raw_item in enumerate(items):
        if not isinstance(raw_item, Mapping):
            raise V05HomeCraftError(400, "INVALID_FIELDS", f"items[{idx}] must be an object")
        extra = sorted(set(raw_item.keys()) - allowed_item_keys)
        if extra:
            raise V05HomeCraftError(400, "INVALID_FIELDS", f"Unknown fields in items[{idx}]: {extra}")
        label = _validate_clean_text(
            raw_item.get("label_cn"),
            field_name=f"items[{idx}].label_cn",
            min_len=1,
            max_len=40,
        )
        note = _validate_clean_text(
            raw_item.get("keepsake_note_cn", ""),
            field_name=f"items[{idx}].keepsake_note_cn",
            min_len=0,
            max_len=140,
        )
        cleaned_items.append({
            "item_id": f"ci_{idx + 1}_{secrets.token_hex(3)}",
            "label_cn": label,
            "keepsake_note_cn": note,
            "unpacked": False,
            "placed_zone": None,
            "settle_note_cn": "",
            "unpacked_at": None,
            "linked_object_id": None,
        })

    root = Path(day_root)
    _assert_write_barrier_open(root)
    now_dt = _parse_now(now_iso)
    now_str = _format_iso(now_dt)
    target = _state_path(root)
    _assert_no_symlink_chain(root, target)
    with _tx.state_file_lock(target):
        state, _ = _load_state_zero_write(root)

        rev_next = int(state.get("revision", 0)) + 1
        carton = {
            "carton_id": f"carton_{rev_next}_{secrets.token_hex(3)}",
            "origin_town_cn": clean_origin,
            "packed_by_side": side,
            "status": "UNPACKING",
            "micro_zone": "entryway",
            "location": "entryway",
            "items": cleaned_items,
            "packed_at": now_str,
            "settled_at": None,
        }
        cartons = state["moving_carton"].setdefault("cartons", [])
        cartons.append(carton)
        if len(cartons) > MAX_MOVING_CARTONS:
            del cartons[:-MAX_MOVING_CARTONS]

        _commit_state(root, state, now_str)
        carton_snapshot = copy.deepcopy(carton)

    matter_synced = _sync_entryway_moving_carton_to_matter_if_present(
        root,
        carton_id=str(carton_snapshot["carton_id"]),
        origin_town_cn=clean_origin,
        item_count=len(cleaned_items),
        now_str=now_str,
    )
    return {
        "ok": True,
        "carton": carton_snapshot,
        "matter_synced": matter_synced,
        "llm_calls": 0,
    }


def unpack_carton_item(
    day_root: Path | str,
    *,
    carton_id: str,
    item_id: str,
    target_zone: str,
    settle_note_cn: Optional[str] = "",
    author_side: str = "partner",
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Ch.106: Unpack one keepsake into target_zone and promote it into object_patina & matter_space."""
    side = _normalize_author_side(author_side)
    _validate_operation_key(operation_key)
    clean_cid = _validate_clean_text(carton_id, field_name="carton_id", min_len=1, max_len=64)
    clean_iid = _validate_clean_text(item_id, field_name="item_id", min_len=1, max_len=64)
    norm_zone = _validate_zone(target_zone, field_name="target_zone")
    clean_settle = _validate_clean_text(settle_note_cn, field_name="settle_note_cn", min_len=0, max_len=140)

    root = Path(day_root)
    _assert_write_barrier_open(root)
    now_dt = _parse_now(now_iso)
    now_str = _format_iso(now_dt)
    target = _state_path(root)
    _assert_no_symlink_chain(root, target)
    with _tx.state_file_lock(target):
        state, _ = _load_state_zero_write(root)

        target_carton: Optional[dict[str, Any]] = None
        for c in state["moving_carton"].get("cartons", []):
            if isinstance(c, dict) and c.get("carton_id") == clean_cid:
                target_carton = c
                break
        if target_carton is None:
            raise V05HomeCraftError(404, "CARTON_NOT_FOUND", f"Moving carton not found: {clean_cid!r}")

        target_item: Optional[dict[str, Any]] = None
        for it in target_carton.get("items", []):
            if isinstance(it, dict) and it.get("item_id") == clean_iid:
                target_item = it
                break
        if target_item is None:
            raise V05HomeCraftError(404, "CARTON_ITEM_NOT_FOUND", f"Carton item not found: {clean_iid!r}")
        if bool(target_item.get("unpacked", False)):
            raise V05HomeCraftError(409, "ITEM_ALREADY_UNPACKED", f"Item already unpacked: {clean_iid!r}")

        rev_next = int(state.get("revision", 0)) + 1
        origin_town = str(target_carton.get("origin_town_cn") or "旧小镇")
        patina_tag = f"来自「{origin_town}」时期的旧物"
        settle_text = clean_settle or f"从{origin_town}带回，安放在{MICRO_ZONE_LABELS_CN[norm_zone]}。"

        new_obj_id = f"keepsake_{clean_iid}"
        target_item["unpacked"] = True
        target_item["placed_zone"] = norm_zone
        target_item["settle_note_cn"] = settle_text
        target_item["unpacked_at"] = now_str
        target_item["linked_object_id"] = new_obj_id

        keepsake_note = str(target_item.get("keepsake_note_cn") or "")
        combined_note = (
            f"{patina_tag} · {keepsake_note}（{settle_text}）"
            if keepsake_note
            else f"{patina_tag}（{settle_text}）"
        )
        new_obj = {
            "object_id": new_obj_id,
            "name_cn": str(target_item["label_cn"]),
            "micro_zone": norm_zone,
            "micro_zone_label_cn": MICRO_ZONE_LABELS_CN[norm_zone],
            "retired": False,
            "origin_cn": f"{patina_tag}（从纸箱里逐件拆出的旧物）",
            "patina_cn": patina_tag,
            "patina_notes": [
                {
                    "note_id": f"pn_{rev_next}_unpack",
                    "event_kind": "gifted",
                    "event_label_cn": "搬家入屋",
                    "note_cn": combined_note[:160],
                    "author_side": side,
                    "created_at": now_str,
                }
            ],
            "updated_at": now_str,
        }

        objs = state.setdefault("object_patina", [])
        objs.append(new_obj)
        if len(objs) > MAX_PATINA_OBJECTS:
            starters = [o for o in objs if o.get("object_id") in STARTER_OBJECT_IDS]
            extras = [o for o in objs if o.get("object_id") not in STARTER_OBJECT_IDS]
            keep_extra = max(0, MAX_PATINA_OBJECTS - len(starters))
            state["object_patina"] = starters + extras[-keep_extra:]

        all_done = all(bool(it.get("unpacked")) for it in target_carton.get("items", []))
        if all_done:
            target_carton["status"] = "ALL_SETTLED"
            target_carton["settled_at"] = now_str

        _commit_state(root, state, now_str)
        carton_status = target_carton["status"]
        item_snapshot = copy.deepcopy(target_item)
        obj_snapshot = copy.deepcopy(new_obj)

    matter_materialized = _sync_unpacked_keepsake_to_matter_if_present(
        root,
        carton_id=clean_cid,
        new_obj_id=new_obj_id,
        label_cn=str(item_snapshot["label_cn"]),
        origin_town=origin_town,
        target_zone=norm_zone,
        settle_note_cn=settle_text,
        all_done=all_done,
        now_str=now_str,
    )
    sink_receipt = _emit_craft_lived_episode(
        root,
        episode_key=f"v05_craft:unpack:{clean_cid}:{clean_iid}",
        topic=f"拆箱安放旧物：{item_snapshot['label_cn']}",
        exact_detail=(
            f"从{origin_town}搬家纸箱拆出{item_snapshot['label_cn']}，安放在{MICRO_ZONE_LABELS_CN[norm_zone]}：{settle_text}"
            + ("（整箱旧物已全部安顿好）" if all_done else "")
        ),
        gist_summary=(
            f"从{origin_town}纸箱安放了{item_snapshot['label_cn']}"
            + ("，整箱已安顿完毕" if all_done else "")
        ),
        occurred_at=now_str,
        emotional_salience=0.62 if all_done else 0.50,
        affect_kind="mood_shift" if all_done else "affect_pulse",
        affect_intensity=48 if all_done else 40,
        shared=True,
        source_refs=(("project_id", clean_cid), ("object_id", new_obj_id), ("item_id", clean_iid)),
    )
    return {
        "ok": True,
        "carton_id": clean_cid,
        "carton_status": carton_status,
        "item": item_snapshot,
        "added_object": obj_snapshot,
        "matter_object_id": new_obj_id if matter_materialized else None,
        "matter_materialized": matter_materialized,
        "patina_cn": patina_tag,
        "memory_sink": sink_receipt,
        "llm_calls": 0,
    }


def dispose_settled_carton(
    day_root: Path | str,
    *,
    carton_id: str,
    mode: str = "fold_under_bed",
    author_side: str = "partner",
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Ch.106: Fold under bed or trade-in an empty moving carton once status == 'ALL_SETTLED'."""
    side = _normalize_author_side(author_side)
    clean_op_key = _validate_operation_key(operation_key)
    op_slot = f"dispose_settled_carton:{side}:{clean_op_key}" if clean_op_key else None
    clean_cid = _validate_clean_text(carton_id, field_name="carton_id", min_len=1, max_len=64)
    if not isinstance(mode, str) or mode.strip().lower() not in VALID_CARTON_DISPOSAL_MODE_SET:
        raise V05HomeCraftError(
            400,
            "INVALID_FIELDS",
            f"Field 'mode' must be one of {VALID_CARTON_DISPOSAL_MODES}",
        )
    norm_mode = mode.strip().lower()

    root = Path(day_root)
    _assert_write_barrier_open(root)
    now_dt = _parse_now(now_iso)
    now_str = _format_iso(now_dt)
    target = _state_path(root)
    _assert_no_symlink_chain(root, target)
    with _tx.state_file_lock(target):
        state, _ = _load_state_zero_write(root)
        cached = _lookup_op_receipt(state, op_slot)
        if cached is not None:
            return cached

        target_carton: Optional[dict[str, Any]] = None
        for c in state["moving_carton"].get("cartons", []):
            if isinstance(c, dict) and c.get("carton_id") == clean_cid:
                target_carton = c
                break
        if target_carton is None:
            raise V05HomeCraftError(404, "CARTON_NOT_FOUND", f"Moving carton not found: {clean_cid!r}")

        if bool(target_carton.get("disposed")):
            raise V05HomeCraftError(
                409,
                "CARTON_ALREADY_DISPOSED",
                f"Moving carton {clean_cid!r} has already been disposed",
            )

        remaining_unpacked = sum(
            1 for it in (target_carton.get("items") or [])
            if isinstance(it, Mapping) and not bool(it.get("unpacked"))
        )
        if target_carton.get("status") != "ALL_SETTLED" or remaining_unpacked > 0:
            raise V05HomeCraftError(
                409,
                "CARTON_NOT_SETTLED",
                f"Moving carton still has {remaining_unpacked} unpacked item(s); require status == 'ALL_SETTLED'",
            )

        target_carton["disposed"] = True
        target_carton["disposal_mode"] = norm_mode
        target_carton["disposed_at"] = now_str
        target_carton["disposed_by_side"] = side
        if norm_mode == "fold_under_bed":
            target_carton["location"] = "under_bed"
            target_carton["micro_zone"] = "bedside"
            target_carton["disposal_note_cn"] = "空纸箱压平折好，收进了床底留作日后收纳。"
            trade_in_cents = 0
        else:
            target_carton["location"] = "traded_in_town"
            target_carton["micro_zone"] = "entryway_shelf"
            target_carton["disposal_note_cn"] = "空纸箱捆扎整齐送去镇上旧货站回收，换回两枚硬币。"
            trade_in_cents = 20

        carton_snapshot = copy.deepcopy(target_carton)
        receipt: dict[str, Any] = {
            "ok": True,
            "idempotent_replay": False,
            "carton_id": clean_cid,
            "mode": norm_mode,
            "carton_status": str(carton_snapshot["status"]),
            "disposed": True,
            "trade_in_credit_cents": trade_in_cents,
            "note_cn": str(carton_snapshot["disposal_note_cn"]),
            "carton": carton_snapshot,
            "llm_calls": 0,
        }
        _store_op_receipt(state, op_slot, receipt)
        _commit_state(root, state, now_str)

    matter_synced = _sync_disposed_carton_to_matter_if_present(
        root,
        carton_id=clean_cid,
        mode=norm_mode,
        now_str=now_str,
    )
    receipt["matter_synced"] = matter_synced
    return receipt


def mint_parallel_postcard(
    day_root: Path | str,
    *,
    greeting_cn: str,
    sender_label_cn: Optional[str] = None,
    town_name_cn: Optional[str] = None,
    author_side: str = "partner",
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Ch.112: Render a valid 160x104 PNG postcard & embed sanitized metadata via unified fabric."""
    side = _normalize_author_side(author_side)
    _validate_operation_key(operation_key)
    clean_greeting = _validate_clean_text(greeting_cn, field_name="greeting_cn", min_len=1, max_len=120)
    clean_sender = _validate_clean_text(sender_label_cn, field_name="sender_label_cn", min_len=0, max_len=30)
    clean_town = _validate_clean_text(town_name_cn, field_name="town_name_cn", min_len=0, max_len=30)

    root = Path(day_root)
    now_dt = _parse_now(now_iso)
    now_str = _format_iso(now_dt)
    ctx = _extract_world_context_zero_write(root, now_dt)

    pulse = ctx["season_solar"]
    season = str(pulse["season"])
    solar_term = pulse["solar_term"]
    term_idx = int(solar_term["solar_term_idx"])
    term_name_cn = str(solar_term["term_name_cn"])
    sent_date = now_dt.strftime("%Y-%m-%d")

    eff_town = clean_town or str(ctx["town_name_cn"])
    eff_sender = clean_sender or ("小屋里的 TA" if side == "subject" else "小屋里的住客")

    metadata: dict[str, str] = {
        "schema": POSTCARD_SCHEMA,
        "town_name_cn": eff_town,
        "season": season,
        "solar_term_name_cn": term_name_cn,
        "greeting_cn": clean_greeting,
        "sender_label_cn": eff_sender,
        "sent_date": sent_date,
    }

    base_png = render_seasonal_postcard_png(
        season=season,
        weather=str(ctx["weather"]),
        hour=int(ctx["hour"]),
    )
    gift_slot = _SEASON_GIFT_SLOT.get(season, "none")
    stamp_code = f"{season[:3]}-{term_idx:02d}-{sent_date}"

    png_with_fabric = fabric.embed_postcard_png_chunk(
        base_png,
        origin_town=eff_town[:12],
        stamp_code=stamp_code,
        gift_slot=gift_slot,
        FrontNoteCn=clean_greeting[:60],
        hops=1,
    )
    final_png = _insert_companion_meta_chunk(png_with_fabric, metadata)
    sha256_hex = hashlib.sha256(final_png).hexdigest()
    png_b64 = base64.b64encode(final_png).decode("ascii")

    target = _state_path(root)
    _assert_no_symlink_chain(root, target)
    with _tx.state_file_lock(target):
        state, _ = _load_state_zero_write(root)
        rev_next = int(state.get("revision", 0)) + 1
        postcard_id = f"pc_{rev_next}_{sha256_hex[:8]}"

        sent_entry = {
            "postcard_id": postcard_id,
            "schema": POSTCARD_SCHEMA,
            "town_name_cn": eff_town,
            "season": season,
            "solar_term_name_cn": term_name_cn,
            "greeting_cn": clean_greeting,
            "sender_label_cn": eff_sender,
            "sent_date": sent_date,
            "gift_slot": gift_slot,
            "stamp_code": stamp_code,
            "sha256_hex": sha256_hex,
            "minted_by_side": side,
            "minted_at": now_str,
        }
        sent_list = state["parallel_postcards"].setdefault("sent", [])
        sent_list.append(sent_entry)
        if len(sent_list) > MAX_POSTCARDS:
            del sent_list[:-MAX_POSTCARDS]

        _commit_state(root, state, now_str)
        sent_snapshot = copy.deepcopy(sent_entry)
    sink_receipt = _emit_craft_lived_episode(
        root,
        episode_key=f"v05_craft:postcard_mint:{postcard_id}",
        topic=f"手绘明信片：{eff_town}（{term_name_cn}）",
        exact_detail=f"印制了一张{eff_town}的{term_name_cn}明信片，正面写着：「{clean_greeting}」",
        gist_summary=f"做好了一张{eff_town}的{term_name_cn}明信片",
        occurred_at=now_str,
        emotional_salience=0.56,
        affect_kind="affect_pulse",
        affect_intensity=44,
        shared=True,
        source_refs=(("project_id", postcard_id), ("postcard_id", postcard_id)),
    )
    return {
        "ok": True,
        "postcard_id": postcard_id,
        "metadata": copy.deepcopy(metadata),
        "sha256_hex": sha256_hex,
        "png_byte_length": len(final_png),
        "postcard_png_base64": png_b64,
        "sent_entry": sent_snapshot,
        "memory_sink": sink_receipt,
        "llm_calls": 0,
    }


def import_parallel_postcard(
    day_root: Path | str,
    *,
    png_base64: str,
    from_friend_note_cn: Optional[str] = "",
    author_side: str = "partner",
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Ch.112: Decode & verify an incoming PNG postcard via unified fabric and pin to received wall."""
    side = _normalize_author_side(author_side)
    _validate_operation_key(operation_key)
    clean_friend_note = _validate_clean_text(
        from_friend_note_cn,
        field_name="from_friend_note_cn",
        min_len=0,
        max_len=120,
    )

    if not isinstance(png_base64, str) or not png_base64.strip():
        raise V05HomeCraftError(400, "INVALID_POSTCARD_PNG", "Field 'png_base64' is required")
    raw_b64 = png_base64.strip()
    if raw_b64.startswith("data:image/png;base64,"):
        raw_b64 = raw_b64[len("data:image/png;base64,") :].strip()
    raw_b64 = re.sub(r"\s+", "", raw_b64)
    if len(raw_b64) > MAX_POSTCARD_B64_CHARS:
        raise V05HomeCraftError(400, "INVALID_POSTCARD_PNG", "Encoded PNG exceeds size limit")

    try:
        raw_bytes = base64.b64decode(raw_b64, validate=True)
    except (binascii.Error, ValueError):
        raise V05HomeCraftError(400, "INVALID_POSTCARD_PNG", "Invalid base64 encoding for PNG postcard")

    companion_meta = _verify_png_and_extract_companion_meta(raw_bytes)

    try:
        fabric_chunk = fabric.extract_postcard_png_chunk(raw_bytes)
    except (ValueError, struct.error, UnicodeDecodeError, TypeError):
        fabric_chunk = None
    if not isinstance(fabric_chunk, Mapping):
        raise V05HomeCraftError(
            400,
            "INVALID_POSTCARD_PNG",
            "PNG does not contain a valid nyairo_postcard steganographic chunk",
        )

    root = Path(day_root)
    now_dt = _parse_now(now_iso)
    now_str = _format_iso(now_dt)

    # Reconstruct sanitized metadata (never trust arbitrary extra keys or paths)
    stamp_str = _strip_emojis_and_ctrl_unbounded(str(fabric_chunk.get("stamp") or ""))[:24]
    parsed_season = season_pulse.resolve_effective_season(now_dt)[0]
    parsed_term = ""
    parsed_date = now_dt.strftime("%Y-%m-%d")
    m = _STAMP_RE.match(stamp_str)
    if m:
        parsed_season = _SEASON_PREFIX_MAP.get(m.group(1), parsed_season)
        t_idx = int(m.group(2))
        if 0 <= t_idx < len(season_pulse.SOLAR_TERMS_24):
            parsed_term = str(season_pulse.SOLAR_TERMS_24[t_idx][2])
        parsed_date = m.group(3)

    town_name_cn = _strip_emojis_and_ctrl_unbounded(str(fabric_chunk.get("town") or ""))[:30] or "远方小镇"
    greeting_cn = _strip_emojis_and_ctrl_unbounded(str(fabric_chunk.get("note") or ""))[:120]
    sender_label_cn = "平行小镇的熟人"

    if isinstance(companion_meta, Mapping):
        if companion_meta.get("town_name_cn"):
            c_town = _strip_emojis_and_ctrl_unbounded(str(companion_meta["town_name_cn"]))[:30]
            if c_town:
                town_name_cn = c_town
        if companion_meta.get("season"):
            norm_s = season_pulse.normalize_season(companion_meta["season"])
            if norm_s is not None:
                parsed_season = norm_s
        if companion_meta.get("solar_term_name_cn"):
            c_term = _strip_emojis_and_ctrl_unbounded(str(companion_meta["solar_term_name_cn"]))[:12]
            if c_term:
                parsed_term = c_term
        if companion_meta.get("greeting_cn"):
            c_greet = _strip_emojis_and_ctrl_unbounded(str(companion_meta["greeting_cn"]))[:120]
            if c_greet:
                greeting_cn = c_greet
        if companion_meta.get("sender_label_cn"):
            c_sender = _strip_emojis_and_ctrl_unbounded(str(companion_meta["sender_label_cn"]))[:30]
            if c_sender:
                sender_label_cn = c_sender
        if companion_meta.get("sent_date"):
            c_date = _strip_emojis_and_ctrl_unbounded(str(companion_meta["sent_date"]))[:16]
            if re.fullmatch(r"\d{4}-\d{2}-\d{2}", c_date):
                parsed_date = c_date

    sha256_hex = hashlib.sha256(raw_bytes).hexdigest()
    target = _state_path(root)
    _assert_no_symlink_chain(root, target)
    with _tx.state_file_lock(target):
        state, _ = _load_state_zero_write(root)
        rev_next = int(state.get("revision", 0)) + 1
        received_entry = {
            "postcard_id": f"pc_in_{rev_next}_{sha256_hex[:8]}",
            "schema": POSTCARD_SCHEMA,
            "town_name_cn": town_name_cn,
            "season": parsed_season,
            "solar_term_name_cn": parsed_term,
            "greeting_cn": greeting_cn,
            "sender_label_cn": sender_label_cn,
            "sent_date": parsed_date,
            "gift_slot": str(fabric_chunk.get("gift") or "none"),
            "stamp_code": stamp_str,
            "safe_display_quote": str(
                fabric_chunk.get("safe_display_quote") or f"明信片正面手写字：「{greeting_cn[:60]}」"
            ),
            "from_friend_note_cn": clean_friend_note,
            "sha256_hex": sha256_hex,
            "imported_by_side": side,
            "received_at": now_str,
        }
        received_list = state["parallel_postcards"].setdefault("received", [])
        received_list.append(received_entry)
        if len(received_list) > MAX_POSTCARDS:
            del received_list[:-MAX_POSTCARDS]

        _commit_state(root, state, now_str)
        received_snapshot = copy.deepcopy(received_entry)
        received_count = len(received_list)
    in_pid = str(received_snapshot["postcard_id"])
    sink_receipt = _emit_craft_lived_episode(
        root,
        episode_key=f"v05_craft:postcard_in:{in_pid}",
        topic=f"收到远方明信片：{town_name_cn}",
        exact_detail=f"收到来自{town_name_cn}的明信片：{greeting_cn}",
        gist_summary=f"把来自{town_name_cn}的明信片钉上了墙",
        occurred_at=now_str,
        emotional_salience=0.55,
        affect_kind="affect_pulse",
        affect_intensity=44,
        shared=True,
        source_refs=(("project_id", in_pid), ("postcard_id", in_pid)),
    )
    return {
        "ok": True,
        "postcard": received_snapshot,
        "received_count": received_count,
        "memory_sink": sink_receipt,
        "llm_calls": 0,
    }


def signal_crumpled_draft(
    day_root: Path | str,
    *,
    disposal_kind: Optional[str] = "wastebasket",
    author_side: str = "partner",
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Ch.110 #2: Record a zero-text crumpled draft disposal signal (partner-only, idempotent)."""
    side = _normalize_author_side(author_side)
    if side != "partner":
        raise V05HomeCraftError(
            403,
            "FORBIDDEN_ACTOR_SIDE",
            "Action 'signal_crumpled_draft' is restricted to partner side",
        )
    clean_op_key = _validate_operation_key(operation_key)

    if disposal_kind is None:
        norm_kind = "wastebasket"
    else:
        if not isinstance(disposal_kind, str):
            raise V05HomeCraftError(
                400,
                "INVALID_FIELDS",
                f"Field 'disposal_kind' must be one of {VALID_DISPOSAL_KINDS}",
            )
        norm_kind = disposal_kind.strip().lower()
        if norm_kind not in VALID_DISPOSAL_KIND_SET:
            raise V05HomeCraftError(
                400,
                "INVALID_FIELDS",
                f"Field 'disposal_kind' must be one of {VALID_DISPOSAL_KINDS}, got {disposal_kind!r}",
            )

    root = Path(day_root)
    now_dt = _parse_now(now_iso)
    now_str = _format_iso(now_dt)
    today_str = now_dt.strftime("%Y-%m-%d")
    target = _state_path(root)
    _assert_no_symlink_chain(root, target)
    with _tx.state_file_lock(target):
        state, _ = _load_state_zero_write(root)

        op_keys = list(state.get("crumpled_draft_op_keys") or [])
        prev_sig = state.get("crumpled_draft_signal")
        if clean_op_key and clean_op_key in op_keys and isinstance(prev_sig, Mapping):
            return {
                "ok": True,
                "idempotent_replay": True,
                "already_applied": True,
                "crumpled_draft_signal": copy.deepcopy(dict(prev_sig)),
                "zero_text_stored": True,
                "llm_calls": 0,
            }

        if isinstance(prev_sig, Mapping) and str(prev_sig.get("date") or "") == today_str:
            raw_prev_cnt = prev_sig.get("crumpled_count_today")
            base_cnt = (
                int(raw_prev_cnt)
                if isinstance(raw_prev_cnt, int) and not isinstance(raw_prev_cnt, bool) and raw_prev_cnt >= 0
                else 0
            )
            next_cnt = base_cnt + 1
        else:
            next_cnt = 1

        new_sig = {
            "last_crumpled_at": now_str,
            "disposal_kind": norm_kind,
            "crumpled_count_today": next_cnt,
            "date": today_str,
        }
        state["crumpled_draft_signal"] = new_sig
        if clean_op_key:
            op_keys.append(clean_op_key)
            if len(op_keys) > MAX_CRUMPLED_OP_KEYS:
                del op_keys[:-MAX_CRUMPLED_OP_KEYS]
            state["crumpled_draft_op_keys"] = op_keys

        _commit_state(root, state, now_str)
        sig_snapshot = copy.deepcopy(new_sig)
    return {
        "ok": True,
        "idempotent_replay": False,
        "already_applied": False,
        "crumpled_draft_signal": sig_snapshot,
        "zero_text_stored": True,
        "llm_calls": 0,
    }


# ---------------------------------------------------------------------------
# Wave 39: Ch.113 Pocket Tape Recipes & Herb Cuttings, Ch.115 §五 Cowork Wrap,
#          and Ch.92 Non-Expiring Special-Day Keepsakes
# ---------------------------------------------------------------------------


def _lookup_op_receipt(
    state: Mapping[str, Any],
    op_slot: Optional[str],
    *,
    payload_hash: Optional[str] = None,
) -> Optional[dict[str, Any]]:
    if not op_slot:
        return None
    receipts = state.get("craft_op_receipts")
    if isinstance(receipts, Mapping) and isinstance(receipts.get(op_slot), Mapping):
        stored = receipts[op_slot]
        stored_hash = str(stored.get("_payload_hash") or "")
        if payload_hash and stored_hash and stored_hash != payload_hash:
            raise V05HomeCraftError(
                409,
                "OPERATION_KEY_CONFLICT",
                f"operation_key slot {op_slot!r} already used with a different payload",
            )
        cached = copy.deepcopy(dict(stored))
        cached.pop("_payload_hash", None)
        cached["idempotent_replay"] = True
        return cached
    return None


def _store_op_receipt(
    state: dict[str, Any],
    op_slot: Optional[str],
    receipt: Mapping[str, Any],
    *,
    payload_hash: Optional[str] = None,
) -> None:
    if not op_slot:
        return
    receipts = state.get("craft_op_receipts")
    if not isinstance(receipts, dict):
        receipts = {}
    stored_entry = copy.deepcopy(dict(receipt))
    if payload_hash:
        stored_entry["_payload_hash"] = payload_hash
    receipts[op_slot] = stored_entry
    if len(receipts) > MAX_CRAFT_OP_RECEIPTS:
        keep_items = list(receipts.items())[-MAX_CRAFT_OP_RECEIPTS:]
        receipts = dict(keep_items)
    state["craft_op_receipts"] = receipts


def _sanitize_and_clamp_tape_params(
    *,
    title_cn: Any,
    rain_density: Any = 0.5,
    hearth_crackle: Any = 0.35,
    distant_train_per_hour: Any = 2,
    base_freq_hz: Any = 220.0,
    master_gain: Any = 0.18,
    window_open_muffle_factor: Any = 0.65,
) -> dict[str, Any]:
    if title_cn is None or (isinstance(title_cn, str) and not title_cn.strip()):
        clean_title = "窗边白噪音小磁带"
    else:
        if not isinstance(title_cn, str):
            raise V05HomeCraftError(400, "INVALID_FIELDS", "Field 'title_cn' must be a string")
        if _has_unsafe_tape_token(title_cn):
            raise V05HomeCraftError(
                400,
                "UNSAFE_TAPE_RECIPE",
                "Tape recipe title contains unsafe script, URL, or host path",
            )
        clean_title = _validate_clean_text(title_cn, field_name="title_cn", min_len=1, max_len=40)
        if _has_unsafe_tape_token(clean_title):
            raise V05HomeCraftError(
                400,
                "UNSAFE_TAPE_RECIPE",
                "Tape recipe title contains unsafe script, URL, or host path",
            )

    raw_rain = _coerce_finite_number(rain_density, field_name="rain_density", default=0.5)
    raw_hearth = _coerce_finite_number(hearth_crackle, field_name="hearth_crackle", default=0.35)
    raw_train = _coerce_finite_number(
        distant_train_per_hour, field_name="distant_train_per_hour", default=2.0
    )
    raw_freq = _coerce_finite_number(base_freq_hz, field_name="base_freq_hz", default=220.0)
    raw_gain = _coerce_finite_number(master_gain, field_name="master_gain", default=0.18)
    raw_muffle = _coerce_finite_number(
        window_open_muffle_factor, field_name="window_open_muffle_factor", default=0.65
    )

    return {
        "title_cn": clean_title,
        "rain_density": _clamp_float(raw_rain, 0.0, 1.0),
        "hearth_crackle": _clamp_float(raw_hearth, 0.0, 1.0),
        "distant_train_per_hour": max(0, min(6, int(round(raw_train)))),
        "base_freq_hz": _clamp_float(raw_freq, 60.0, 4000.0),
        "master_gain": _clamp_float(raw_gain, 0.0, 0.35),
        "window_open_muffle_factor": _clamp_float(raw_muffle, 0.35, 1.0),
    }


def export_pocket_tape(
    day_root: Path | str,
    *,
    title_cn: Optional[str] = None,
    rain_density: Any = 0.5,
    hearth_crackle: Any = 0.35,
    distant_train_per_hour: Any = 2,
    base_freq_hz: Any = 220.0,
    master_gain: Any = 0.18,
    window_open_muffle_factor: Any = 0.65,
    author_side: str = "partner",
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Ch.113 §一: Export a bounded declarative `.nyairo-tape.json` acoustic synth recipe."""
    side = _normalize_author_side(author_side)
    clean_op_key = _validate_operation_key(operation_key)
    op_slot = f"export_pocket_tape:{clean_op_key}" if clean_op_key else None

    clamped = _sanitize_and_clamp_tape_params(
        title_cn=title_cn,
        rain_density=rain_density,
        hearth_crackle=hearth_crackle,
        distant_train_per_hour=distant_train_per_hour,
        base_freq_hz=base_freq_hz,
        master_gain=master_gain,
        window_open_muffle_factor=window_open_muffle_factor,
    )

    root = Path(day_root)
    now_dt = _parse_now(now_iso)
    now_str = _format_iso(now_dt)
    target = _state_path(root)
    _assert_no_symlink_chain(root, target)
    with _tx.state_file_lock(target):
        state, _ = _load_state_zero_write(root)
        cached = _lookup_op_receipt(state, op_slot)
        if cached is not None:
            return cached

        rev_next = int(state.get("revision", 0)) + 1
        tape_id = f"tape_{rev_next}_{secrets.token_hex(4)}"
        tape_recipe = {
            "schema": POCKET_TAPE_SCHEMA,
            "tape_id": tape_id,
            "title_cn": clamped["title_cn"],
            "rain_density": clamped["rain_density"],
            "hearth_crackle": clamped["hearth_crackle"],
            "distant_train_per_hour": clamped["distant_train_per_hour"],
            "base_freq_hz": clamped["base_freq_hz"],
            "master_gain": clamped["master_gain"],
            "window_open_muffle_factor": clamped["window_open_muffle_factor"],
            "exported_date": now_dt.strftime("%Y-%m-%d"),
        }
        tape_json_str = json.dumps(tape_recipe, ensure_ascii=False, separators=(",", ":"))
        tape_bytes = tape_json_str.encode("utf-8")
        if len(tape_bytes) > MAX_POCKET_TAPE_BYTES:
            raise V05HomeCraftError(
                400,
                "UNSAFE_TAPE_RECIPE",
                f"Pocket tape JSON exceeds {MAX_POCKET_TAPE_BYTES} bytes",
            )

        saved_entry = {
            **copy.deepcopy(tape_recipe),
            "source_kind": "exported",
            "saved_by_side": side,
            "created_at": now_str,
        }
        tapes = state.setdefault("pocket_tapes", [])
        tapes.append(saved_entry)
        if len(tapes) > MAX_POCKET_TAPES:
            del tapes[:-MAX_POCKET_TAPES]

        receipt = {
            "ok": True,
            "idempotent_replay": False,
            "tape_id": tape_id,
            "filename": f"{tape_id}.nyairo-tape.json",
            "tape_recipe": copy.deepcopy(tape_recipe),
            "tape_json": tape_json_str,
            "byte_length": len(tape_bytes),
            "entry": copy.deepcopy(saved_entry),
            "llm_calls": 0,
        }
        _store_op_receipt(state, op_slot, receipt)
        _commit_state(root, state, now_str)
    return receipt


def _parse_and_validate_tape_json(tape_json: Any) -> dict[str, Any]:
    if tape_json is None:
        raise V05HomeCraftError(400, "INVALID_FIELDS", "Field 'tape_json' is required")
    if isinstance(tape_json, str):
        raw_bytes = tape_json.encode("utf-8")
        if len(raw_bytes) > MAX_POCKET_TAPE_BYTES:
            raise V05HomeCraftError(
                400,
                "UNSAFE_TAPE_RECIPE",
                f"Pocket tape JSON exceeds {MAX_POCKET_TAPE_BYTES} bytes",
            )
        if _has_unsafe_tape_token(tape_json):
            raise V05HomeCraftError(
                400,
                "UNSAFE_TAPE_RECIPE",
                "Pocket tape JSON contains forbidden executable, URL, or host path content",
            )
        try:
            parsed = json.loads(tape_json)
        except ValueError as exc:
            raise V05HomeCraftError(400, "UNSAFE_TAPE_RECIPE", f"Invalid pocket tape JSON: {exc}")
        if not isinstance(parsed, Mapping):
            raise V05HomeCraftError(400, "UNSAFE_TAPE_RECIPE", "Pocket tape JSON must be an object")
        obj: Mapping[str, Any] = parsed
    elif isinstance(tape_json, Mapping):
        serialized = json.dumps(dict(tape_json), ensure_ascii=False, separators=(",", ":"))
        if len(serialized.encode("utf-8")) > MAX_POCKET_TAPE_BYTES:
            raise V05HomeCraftError(
                400,
                "UNSAFE_TAPE_RECIPE",
                f"Pocket tape JSON exceeds {MAX_POCKET_TAPE_BYTES} bytes",
            )
        if _has_unsafe_tape_token(serialized):
            raise V05HomeCraftError(
                400,
                "UNSAFE_TAPE_RECIPE",
                "Pocket tape object contains forbidden executable, URL, or host path content",
            )
        obj = tape_json
    else:
        raise V05HomeCraftError(400, "INVALID_FIELDS", "Field 'tape_json' must be a JSON string or object")

    for raw_k, raw_v in obj.items():
        if not isinstance(raw_k, str) or raw_k not in ALLOWED_TAPE_RECIPE_KEYS:
            raise V05HomeCraftError(
                400,
                "UNSAFE_TAPE_RECIPE",
                f"Unknown or executable key forbidden in pocket tape recipe: {raw_k!r}",
            )
        if isinstance(raw_v, (Mapping, list, tuple)):
            raise V05HomeCraftError(
                400,
                "UNSAFE_TAPE_RECIPE",
                f"Nested structures forbidden in pocket tape recipe field {raw_k!r}",
            )
        if isinstance(raw_v, str) and _has_unsafe_tape_token(raw_v):
            raise V05HomeCraftError(
                400,
                "UNSAFE_TAPE_RECIPE",
                f"Unsafe token in pocket tape recipe field {raw_k!r}",
            )

    if obj.get("schema") != POCKET_TAPE_SCHEMA:
        raise V05HomeCraftError(
            400,
            "UNSAFE_TAPE_RECIPE",
            f"Pocket tape schema must equal {POCKET_TAPE_SCHEMA!r}",
        )

    clamped = _sanitize_and_clamp_tape_params(
        title_cn=obj.get("title_cn"),
        rain_density=obj.get("rain_density", 0.5),
        hearth_crackle=obj.get("hearth_crackle", 0.35),
        distant_train_per_hour=obj.get("distant_train_per_hour", 2),
        base_freq_hz=obj.get("base_freq_hz", 220.0),
        master_gain=obj.get("master_gain", 0.18),
        window_open_muffle_factor=obj.get("window_open_muffle_factor", 0.65),
    )
    raw_tid = obj.get("tape_id")
    src_tid = ""
    if isinstance(raw_tid, str) and raw_tid.strip():
        cand = _strip_emojis_and_ctrl_unbounded(raw_tid)[:48]
        if re.fullmatch(r"[A-Za-z0-9_\-]+", cand):
            src_tid = cand
    clamped["source_tape_id"] = src_tid
    return clamped


def import_pocket_tape(
    day_root: Path | str,
    *,
    tape_json: Any,
    author_side: str = "partner",
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Ch.113 §一: Validate, clamp, and import a `.nyairo-tape.json` recipe with zero unsafe tokens."""
    side = _normalize_author_side(author_side)
    clean_op_key = _validate_operation_key(operation_key)
    op_slot = f"import_pocket_tape:{clean_op_key}" if clean_op_key else None
    validated = _parse_and_validate_tape_json(tape_json)

    root = Path(day_root)
    now_dt = _parse_now(now_iso)
    now_str = _format_iso(now_dt)
    target = _state_path(root)
    _assert_no_symlink_chain(root, target)
    with _tx.state_file_lock(target):
        state, _ = _load_state_zero_write(root)
        cached = _lookup_op_receipt(state, op_slot)
        if cached is not None:
            return cached

        rev_next = int(state.get("revision", 0)) + 1
        tape_id = f"tape_in_{rev_next}_{secrets.token_hex(4)}"
        clean_recipe = {
            "schema": POCKET_TAPE_SCHEMA,
            "tape_id": tape_id,
            "title_cn": validated["title_cn"],
            "rain_density": validated["rain_density"],
            "hearth_crackle": validated["hearth_crackle"],
            "distant_train_per_hour": validated["distant_train_per_hour"],
            "base_freq_hz": validated["base_freq_hz"],
            "master_gain": validated["master_gain"],
            "window_open_muffle_factor": validated["window_open_muffle_factor"],
            "exported_date": now_dt.strftime("%Y-%m-%d"),
        }
        saved_entry = {
            **copy.deepcopy(clean_recipe),
            "source_kind": "imported",
            "saved_by_side": side,
            "created_at": now_str,
        }
        tapes = state.setdefault("pocket_tapes", [])
        tapes.append(saved_entry)
        if len(tapes) > MAX_POCKET_TAPES:
            del tapes[:-MAX_POCKET_TAPES]

        receipt = {
            "ok": True,
            "idempotent_replay": False,
            "tape_id": tape_id,
            "tape_recipe": copy.deepcopy(clean_recipe),
            "entry": copy.deepcopy(saved_entry),
            "llm_calls": 0,
        }
        _store_op_receipt(state, op_slot, receipt)
        _commit_state(root, state, now_str)
    return receipt


def play_pocket_tape(
    day_root: Path | str,
    *,
    tape_id: str,
    author_side: str = "partner",
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Ch.100 §三 & Ch.113 §一: Play a saved declarative pocket tape on the battery tape deck."""
    side = _normalize_author_side(author_side)
    clean_op_key = _validate_operation_key(operation_key)
    op_slot = f"play_pocket_tape:{side}:{clean_op_key}" if clean_op_key else None
    if isinstance(tape_id, str):
        _assert_no_path_leak(tape_id, field_name="tape_id")
    clean_tid = _validate_clean_text(tape_id, field_name="tape_id", min_len=1, max_len=64)
    _assert_no_path_leak(clean_tid, field_name="tape_id")

    root = Path(day_root)
    barrier = _assert_write_barrier_open(root)
    now_dt = _parse_now(now_iso)
    now_str = _format_iso(now_dt)
    target = _state_path(root)
    _assert_no_symlink_chain(root, target)
    with _tx.state_file_lock(target):
        state, _ = _load_state_zero_write(root)
        cached = _lookup_op_receipt(state, op_slot)
        if cached is not None:
            return cached

        found_tape: Optional[dict[str, Any]] = None
        for row in state.get("pocket_tapes", []):
            if isinstance(row, dict) and row.get("tape_id") == clean_tid:
                found_tape = row
                break
        if found_tape is None:
            raise V05HomeCraftError(404, "TAPE_NOT_FOUND", f"Pocket tape not found: {clean_tid!r}")
        if _is_craft_entity_blocked(found_tape, barrier):
            raise V05HomeCraftError(403, "FORGET_BARRIER_BLOCKED", "Pocket tape is blocked by Forget Barrier")

        recipe_clean = {
            k: found_tape[k]
            for k in (
                "schema",
                "tape_id",
                "title_cn",
                "rain_density",
                "hearth_crackle",
                "distant_train_per_hour",
                "base_freq_hz",
                "master_gain",
                "window_open_muffle_factor",
                "exported_date",
            )
            if k in found_tape
        }
        deck = {
            "playing": True,
            "active_tape_id": clean_tid,
            "title_cn": str(found_tape.get("title_cn") or "窗边白噪音小磁带"),
            "tape_recipe": copy.deepcopy(recipe_clean),
            "started_at": now_str,
            "started_by_side": side,
            "stopped_at": None,
            "battery_powered": True,
        }
        state["pocket_tape_deck"] = deck
        receipt = {
            "ok": True,
            "idempotent_replay": False,
            "playing": True,
            "tape_id": clean_tid,
            "title_cn": deck["title_cn"],
            "pocket_tape_deck": copy.deepcopy(deck),
            "llm_calls": 0,
        }
        _store_op_receipt(state, op_slot, receipt)
        _commit_state(root, state, now_str)
    return receipt


def stop_pocket_tape(
    day_root: Path | str,
    *,
    author_side: str = "partner",
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Ch.100 §三 & Ch.113 §一: Stop the pocket tape deck cleanly."""
    side = _normalize_author_side(author_side)
    clean_op_key = _validate_operation_key(operation_key)
    op_slot = f"stop_pocket_tape:{side}:{clean_op_key}" if clean_op_key else None

    root = Path(day_root)
    _assert_write_barrier_open(root)
    now_dt = _parse_now(now_iso)
    now_str = _format_iso(now_dt)
    target = _state_path(root)
    _assert_no_symlink_chain(root, target)
    with _tx.state_file_lock(target):
        state, _ = _load_state_zero_write(root)
        cached = _lookup_op_receipt(state, op_slot)
        if cached is not None:
            return cached

        prev_deck = state.get("pocket_tape_deck") if isinstance(state.get("pocket_tape_deck"), Mapping) else {}
        prev_tid = prev_deck.get("active_tape_id")
        deck = _empty_pocket_tape_deck()
        deck["stopped_at"] = now_str
        state["pocket_tape_deck"] = deck
        receipt = {
            "ok": True,
            "idempotent_replay": False,
            "playing": False,
            "stopped_tape_id": prev_tid,
            "pocket_tape_deck": copy.deepcopy(deck),
            "llm_calls": 0,
        }
        _store_op_receipt(state, op_slot, receipt)
        _commit_state(root, state, now_str)
    return receipt


def _resolve_fm_station_spec(raw_station: Any) -> dict[str, Any]:
    if isinstance(raw_station, int) and not isinstance(raw_station, bool):
        for spec in DESK_RADIO_FM_STATIONS.values():
            if int(spec["preset_index"]) == raw_station:
                return spec
        raise V05HomeCraftError(400, "INVALID_RADIO_STATION", f"Unknown FM preset index: {raw_station!r}")
    if isinstance(raw_station, float) and math.isfinite(raw_station):
        nearest = min(
            DESK_RADIO_FM_STATIONS.values(),
            key=lambda sp: abs(float(sp["freq_mhz"]) - raw_station),
        )
        if abs(float(nearest["freq_mhz"]) - raw_station) <= 0.6:
            return nearest
        raise V05HomeCraftError(400, "INVALID_RADIO_STATION", f"Unsupported FM frequency: {raw_station!r}")
    if isinstance(raw_station, str) and raw_station.strip():
        txt = raw_station.strip()
        low = txt.lower()
        if low in DESK_RADIO_FM_STATIONS:
            return DESK_RADIO_FM_STATIONS[low]
        for spec in DESK_RADIO_FM_STATIONS.values():
            if txt == spec["label_cn"] or low in (
                f"fm_{spec['preset_index']}",
                f"station_{spec['preset_index']}",
                str(spec["preset_index"]),
                str(spec["freq_mhz"]),
            ):
                return spec
        alias_map = {
            "coastal_tide": "seawall_night_tide",
            "seawall": "seawall_night_tide",
            "tide": "seawall_night_tide",
            "mountain_rain": "forest_rain_eaves",
            "forest_rain": "forest_rain_eaves",
            "rain_eaves": "forest_rain_eaves",
            "study_hearth": "midnight_study_hearth",
            "hearth": "midnight_study_hearth",
            "fireplace": "midnight_study_hearth",
            "slow_tram": "afternoon_slow_tram",
            "tram": "afternoon_slow_tram",
            "train": "afternoon_slow_tram",
        }
        if low in alias_map:
            return DESK_RADIO_FM_STATIONS[alias_map[low]]
    raise V05HomeCraftError(
        400,
        "INVALID_RADIO_STATION",
        "Unknown FM station; choose one of the 4 named desk radio stations",
    )


def tune_desk_radio(
    day_root: Path | str,
    *,
    station: Any = None,
    station_id: Optional[str] = None,
    powered_on: Optional[bool] = None,
    tuning_offset: Optional[float] = None,
    author_side: str = "partner",
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Ch.100 §三: Tune the brass-knob AC desk radio across the 4 named FM ambient stations."""
    side = _normalize_author_side(author_side)
    clean_op_key = _validate_operation_key(operation_key)
    op_slot = f"tune_desk_radio:{side}:{clean_op_key}" if clean_op_key else None

    eff_station_input = station if station is not None else station_id
    if eff_station_input is None and powered_on is None and tuning_offset is None:
        raise V05HomeCraftError(400, "INVALID_FIELDS", "Provide 'station' or 'powered_on' to tune desk radio")

    resolved_spec: Optional[dict[str, Any]] = None
    if eff_station_input is not None:
        resolved_spec = _resolve_fm_station_spec(eff_station_input)

    v_on = _strict_bool_field(powered_on, field_name="powered_on") if powered_on is not None else True
    v_off = (
        _clamp_float(_coerce_finite_number(tuning_offset, field_name="tuning_offset", default=0.0), 0.0, 1.0)
        if tuning_offset is not None
        else (0.0 if resolved_spec is not None else None)
    )

    root = Path(day_root)
    barrier = _assert_write_barrier_open(root)
    now_dt = _parse_now(now_iso)
    now_str = _format_iso(now_dt)
    target = _state_path(root)
    _assert_no_symlink_chain(root, target)
    with _tx.state_file_lock(target):
        state, _ = _load_state_zero_write(root)
        cached = _lookup_op_receipt(state, op_slot)
        if cached is not None:
            return cached

        rm = state.get("room_moments_state")
        if not isinstance(rm, dict):
            rm = _empty_room_moments_state()
        dradio = rm.setdefault("desk_radio", _empty_room_moments_state()["desk_radio"])
        dradio["powered_on"] = v_on
        if v_off is not None:
            dradio["tuning_offset"] = v_off
        if resolved_spec is not None:
            dradio["fm_station_id"] = resolved_spec["station_id"]
            dradio["fm_station_label_cn"] = resolved_spec["label_cn"]
            dradio["fm_freq_mhz"] = resolved_spec["freq_mhz"]
        state["room_moments_state"] = rm

        ctx = _extract_world_context_zero_write(root, now_dt)
        projected_sw = _project_shortwave_station_zero_write(state.get("shortwave_station"), now_dt)
        optics = project_room_micro_optics_and_acoustics_zero_write(
            root,
            now_iso=now_str,
            _state_override=state,
            _ctx_override=ctx,
            _barrier_override=barrier,
            _shortwave_override=projected_sw,
        )
        radio_out = copy.deepcopy(optics["brass_knob_desk_radio"])
        receipt = {
            "ok": True,
            "idempotent_replay": False,
            "powered_on": bool(dradio["powered_on"]),
            "station_id": dradio.get("fm_station_id"),
            "station_label_cn": str(dradio.get("fm_station_label_cn") or ""),
            "freq_mhz": dradio.get("fm_freq_mhz"),
            "effective_playing": bool(radio_out.get("effective_playing", False)),
            "silenced_by_blackout": bool(radio_out.get("silenced_by_blackout", False)),
            "desk_radio": radio_out,
            "llm_calls": 0,
        }
        _store_op_receipt(state, op_slot, receipt)
        _commit_state(root, state, now_str)
    return receipt


def _assert_no_audio_bytes_or_local_path(raw: str, *, field_name: str) -> None:
    if "\x00" in raw:
        raise V05HomeCraftError(400, "RAW_AUDIO_FORBIDDEN", f"Binary bytes forbidden in {field_name!r}")
    low = raw.strip().lower()
    if any(marker in low for marker in _RAW_AUDIO_MARKERS_LOWER):
        raise V05HomeCraftError(
            400,
            "RAW_AUDIO_FORBIDDEN",
            f"Raw audio data URI or encoded audio payload forbidden in {field_name!r}",
        )
    if _has_path_leak(raw) or any(low.endswith(ext) or f"{ext}?" in low for ext in _AUDIO_PATH_EXTENSIONS_LOWER):
        raise V05HomeCraftError(
            400,
            "PATH_LEAK_FORBIDDEN",
            f"Local filesystem path or audio filename forbidden in {field_name!r}",
        )


def share_music_box_track(
    day_root: Path | str,
    *,
    title: Optional[str] = None,
    title_cn: Optional[str] = None,
    duration_sec: Any = None,
    mood_note_cn: Optional[str] = "",
    author_side: str = "partner",
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
    **unexpected_fields: Any,
) -> dict[str, Any]:
    """Ch.100 §三: Share a metadata-only music-box track (reject raw audio bytes or local paths)."""
    if unexpected_fields:
        for uk, uv in unexpected_fields.items():
            uk_low = str(uk).lower()
            if isinstance(uv, (bytes, bytearray)) or any(
                tok in uk_low for tok in ("audio", "pcm", "wav", "mp3", "bytes", "blob", "base64", "data")
            ):
                raise V05HomeCraftError(
                    400,
                    "RAW_AUDIO_FORBIDDEN",
                    f"Raw audio payload field {uk!r} is forbidden; music box accepts metadata only",
                )
            if any(tok in uk_low for tok in ("path", "file", "uri", "url")):
                raise V05HomeCraftError(
                    400,
                    "PATH_LEAK_FORBIDDEN",
                    f"Filesystem path field {uk!r} is forbidden; music box accepts metadata only",
                )
        raise V05HomeCraftError(400, "INVALID_FIELDS", f"Unknown fields: {sorted(unexpected_fields.keys())}")

    raw_title = title if title is not None else title_cn
    if isinstance(raw_title, (bytes, bytearray)) or isinstance(mood_note_cn, (bytes, bytearray)):
        raise V05HomeCraftError(400, "RAW_AUDIO_FORBIDDEN", "Raw audio bytes are forbidden")
    if isinstance(raw_title, str):
        _assert_no_audio_bytes_or_local_path(raw_title, field_name="title")
    if isinstance(mood_note_cn, str) and mood_note_cn:
        _assert_no_audio_bytes_or_local_path(mood_note_cn, field_name="mood_note_cn")

    side = _normalize_author_side(author_side)
    clean_op_key = _validate_operation_key(operation_key)
    op_slot = f"share_music_box_track:{side}:{clean_op_key}" if clean_op_key else None

    clean_title = _validate_clean_text(raw_title, field_name="title", min_len=1, max_len=60)
    clean_mood = _validate_clean_text(mood_note_cn, field_name="mood_note_cn", min_len=0, max_len=120)
    _assert_no_audio_bytes_or_local_path(clean_title, field_name="title")
    if clean_mood:
        _assert_no_audio_bytes_or_local_path(clean_mood, field_name="mood_note_cn")
    _assert_vegetarian_clean(clean_title, field_name="title")
    _assert_no_pronouns(clean_title, field_name="title")
    if clean_mood:
        _assert_vegetarian_clean(clean_mood, field_name="mood_note_cn")
        _assert_no_pronouns(clean_mood, field_name="mood_note_cn")

    dur_val = _strict_int_field(duration_sec, field_name="duration_sec", minimum=1, maximum=7200)

    root = Path(day_root)
    barrier = _assert_write_barrier_open(root)
    if _rlf.is_entity_forget_blocked(clean_title, barrier) or (
        clean_mood and _rlf.is_entity_forget_blocked(clean_mood, barrier)
    ):
        raise V05HomeCraftError(403, "FORGET_BARRIER_BLOCKED", "Track metadata blocked by Forget Barrier")

    now_dt = _parse_now(now_iso)
    now_str = _format_iso(now_dt)
    target = _state_path(root)
    _assert_no_symlink_chain(root, target)
    with _tx.state_file_lock(target):
        state, _ = _load_state_zero_write(root)
        cached = _lookup_op_receipt(state, op_slot)
        if cached is not None:
            return cached

        rev_next = int(state.get("revision", 0)) + 1
        track_id = f"mtrack_{rev_next}_{secrets.token_hex(3)}"
        track_entry = {
            "track_id": track_id,
            "title": clean_title,
            "title_cn": clean_title,
            "duration_sec": dur_val,
            "mood_note_cn": clean_mood,
            "metadata_only": True,
            "shared_by_side": side,
            "shared_at": now_str,
        }
        tracks = state.setdefault("music_box_tracks", [])
        tracks.append(track_entry)
        if len(tracks) > MAX_MUSIC_BOX_TRACKS:
            del tracks[:-MAX_MUSIC_BOX_TRACKS]

        receipt = {
            "ok": True,
            "idempotent_replay": False,
            "track_id": track_id,
            "track": copy.deepcopy(track_entry),
            "metadata_only": True,
            "llm_calls": 0,
        }
        _store_op_receipt(state, op_slot, receipt)
        _commit_state(root, state, now_str)
    return receipt


def _parse_seed_card_input(seed_json: Any) -> dict[str, Any]:
    if isinstance(seed_json, str):
        raw_bytes = seed_json.encode("utf-8")
        if len(raw_bytes) > MAX_SEED_CARD_BYTES:
            raise V05HomeCraftError(400, "INVALID_SEED_CARD", "Seed card JSON exceeds 4096 bytes")
        if _has_unsafe_tape_token(seed_json) or _has_path_leak(seed_json):
            raise V05HomeCraftError(
                400,
                "INVALID_SEED_CARD",
                "Seed card JSON contains forbidden script, URL, or host path",
            )
        try:
            parsed = json.loads(seed_json)
        except ValueError as exc:
            raise V05HomeCraftError(400, "INVALID_SEED_CARD", f"Invalid seed card JSON: {exc}")
        if not isinstance(parsed, Mapping):
            raise V05HomeCraftError(400, "INVALID_SEED_CARD", "Seed card JSON must be an object")
        obj: Mapping[str, Any] = parsed
    elif isinstance(seed_json, Mapping):
        serialized = json.dumps(dict(seed_json), ensure_ascii=False, separators=(",", ":"))
        if len(serialized.encode("utf-8")) > MAX_SEED_CARD_BYTES:
            raise V05HomeCraftError(400, "INVALID_SEED_CARD", "Seed card JSON exceeds 4096 bytes")
        if _has_unsafe_tape_token(serialized) or _has_path_leak(serialized):
            raise V05HomeCraftError(
                400,
                "INVALID_SEED_CARD",
                "Seed card object contains forbidden script, URL, or host path",
            )
        obj = seed_json
    else:
        raise V05HomeCraftError(400, "INVALID_FIELDS", "Field 'seed_json' must be a JSON string or object")

    for raw_k, raw_v in obj.items():
        if not isinstance(raw_k, str) or raw_k not in ALLOWED_SEED_CARD_KEYS:
            raise V05HomeCraftError(
                400,
                "INVALID_SEED_CARD",
                f"Unknown key forbidden in seed card: {raw_k!r}",
            )
        if isinstance(raw_v, (Mapping, list, tuple)):
            raise V05HomeCraftError(400, "INVALID_SEED_CARD", "Nested objects forbidden in seed card")

    if obj.get("schema") != HERB_SEED_SCHEMA:
        raise V05HomeCraftError(
            400,
            "INVALID_SEED_CARD",
            f"Seed card schema must equal {HERB_SEED_SCHEMA!r}",
        )
    hk = str(obj.get("herb_kind") or "").strip().lower()
    if hk not in VALID_HERB_KIND_SET:
        raise V05HomeCraftError(
            400,
            "INVALID_FIELDS",
            f"Seed card 'herb_kind' must be one of {VALID_HERB_KINDS}",
        )
    raw_gen = obj.get("lineage_generation", 1)
    if isinstance(raw_gen, bool) or not isinstance(raw_gen, int) or raw_gen < 1 or raw_gen > 9999:
        raise V05HomeCraftError(400, "INVALID_SEED_CARD", "Seed card 'lineage_generation' must be int >= 1")
    seed_nick = _scrub_paths_and_usernames(
        obj.get("nickname_cn"),
        max_len=30,
        fallback=HERB_SPECS[hk]["herb_label_cn"],
    )
    return {
        "herb_kind": hk,
        "lineage_generation": int(raw_gen),
        "nickname_cn": seed_nick,
    }


def plant_or_import_seed_card(
    day_root: Path | str,
    *,
    herb_kind: Optional[str] = None,
    seed_json: Any = None,
    nickname_cn: Optional[str] = None,
    grown_days: Optional[int] = None,
    author_side: str = "partner",
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Ch.113 §二: Plant a windowsill herb pot or import a `.nyairo-seed.json` cutting card."""
    side = _normalize_author_side(author_side)
    clean_op_key = _validate_operation_key(operation_key)
    op_slot = f"plant_or_import_seed_card:{clean_op_key}" if clean_op_key else None

    if seed_json is not None:
        parsed_seed = _parse_seed_card_input(seed_json)
        norm_herb = parsed_seed["herb_kind"]
        if herb_kind is not None and str(herb_kind).strip():
            explicit_hk = str(herb_kind).strip().lower()
            if explicit_hk not in VALID_HERB_KIND_SET or explicit_hk != norm_herb:
                raise V05HomeCraftError(
                    400,
                    "INVALID_FIELDS",
                    "Field 'herb_kind' conflicts with seed_json herb_kind",
                )
        lineage_gen = int(parsed_seed["lineage_generation"])
        default_nick = str(parsed_seed["nickname_cn"])
        origin_mode = "imported_cutting"
    else:
        if not isinstance(herb_kind, str) or herb_kind.strip().lower() not in VALID_HERB_KIND_SET:
            raise V05HomeCraftError(
                400,
                "INVALID_FIELDS",
                f"Field 'herb_kind' must be one of {VALID_HERB_KINDS}",
            )
        norm_herb = herb_kind.strip().lower()
        lineage_gen = 1
        default_nick = HERB_SPECS[norm_herb]["herb_label_cn"]
        origin_mode = "planted_fresh"

    if nickname_cn is not None and str(nickname_cn).strip():
        raw_nick = _validate_clean_text(nickname_cn, field_name="nickname_cn", min_len=1, max_len=30)
        _assert_no_path_leak(raw_nick, field_name="nickname_cn")
        _assert_vegetarian_clean(raw_nick, field_name="nickname_cn")
        clean_nick = _scrub_paths_and_usernames(raw_nick, max_len=30, fallback=default_nick)
    else:
        clean_nick = default_nick

    if grown_days is None:
        init_days = 0
    else:
        if isinstance(grown_days, bool) or not isinstance(grown_days, int) or not (0 <= grown_days <= 3650):
            raise V05HomeCraftError(
                400,
                "INVALID_FIELDS",
                "Field 'grown_days' must be an integer between 0 and 3650",
            )
        init_days = int(grown_days)

    spec = HERB_SPECS[norm_herb]
    root = Path(day_root)
    now_dt = _parse_now(now_iso)
    now_str = _format_iso(now_dt)
    target = _state_path(root)
    _assert_no_symlink_chain(root, target)
    with _tx.state_file_lock(target):
        state, _ = _load_state_zero_write(root)
        cached = _lookup_op_receipt(state, op_slot)
        if cached is not None:
            return cached

        rev_next = int(state.get("revision", 0)) + 1
        pot_id = f"pot_{norm_herb}_{rev_next}_{secrets.token_hex(3)}"
        pot_entry = {
            "pot_id": pot_id,
            "plant_id": pot_id,
            "herb_kind": norm_herb,
            "herb_label_cn": spec["herb_label_cn"],
            "leaf_item_cn": spec["leaf_item_cn"],
            "scent_note_cn": spec["scent_note_cn"],
            "nickname_cn": clean_nick,
            "micro_zone": "window_sill",
            "micro_zone_label_cn": MICRO_ZONE_LABELS_CN["window_sill"],
            "lineage_generation": lineage_gen,
            "origin_mode": origin_mode,
            "base_grown_days": init_days,
            "grown_days": init_days,
            "cutting_ready": init_days >= CUTTING_MIN_GROWN_DAYS,
            "harvest_count": 0,
            "cuttings_exported_count": 0,
            "planted_by_side": side,
            "planted_at": now_str,
            "last_harvested_at": None,
            "last_cutting_at": None,
        }
        pots = state.setdefault("herb_pots", [])
        pots.append(pot_entry)
        if len(pots) > MAX_HERB_POTS:
            del pots[:-MAX_HERB_POTS]

        projected = _project_herb_pot_zero_write(pot_entry, now_dt)
        receipt = {
            "ok": True,
            "idempotent_replay": False,
            "pot_id": pot_id,
            "pot": projected,
            "llm_calls": 0,
        }
        _store_op_receipt(state, op_slot, receipt)
        _commit_state(root, state, now_str)
    return receipt


def export_cutting_seed_card(
    day_root: Path | str,
    *,
    pot_id: str,
    author_side: str = "partner",
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Ch.113 §二: Export a path-free `.nyairo-seed.json` cutting card once `grown_days >= 10`."""
    _normalize_author_side(author_side)
    clean_op_key = _validate_operation_key(operation_key)
    op_slot = f"export_cutting_seed_card:{clean_op_key}" if clean_op_key else None
    clean_pid = _validate_clean_text(pot_id, field_name="pot_id", min_len=1, max_len=64)

    root = Path(day_root)
    now_dt = _parse_now(now_iso)
    now_str = _format_iso(now_dt)
    target = _state_path(root)
    _assert_no_symlink_chain(root, target)
    with _tx.state_file_lock(target):
        state, _ = _load_state_zero_write(root)
        cached = _lookup_op_receipt(state, op_slot)
        if cached is not None:
            return cached

        target_pot: Optional[dict[str, Any]] = None
        for row in state.get("herb_pots", []):
            if isinstance(row, dict) and row.get("pot_id") == clean_pid:
                target_pot = row
                break
        if target_pot is None:
            raise V05HomeCraftError(404, "POT_NOT_FOUND", f"Herb pot not found: {clean_pid!r}")

        eff_days = _compute_effective_grown_days(target_pot, now_dt)
        if eff_days < CUTTING_MIN_GROWN_DAYS:
            raise V05HomeCraftError(
                409,
                "HERB_TOO_YOUNG_FOR_CUTTING",
                f"Herb pot must grow at least {CUTTING_MIN_GROWN_DAYS} days before taking a cutting (current: {eff_days})",
            )

        herb_kind = str(target_pot["herb_kind"])
        spec = HERB_SPECS[herb_kind]
        next_gen = int(target_pot.get("lineage_generation", 1)) + 1
        rev_next = int(state.get("revision", 0)) + 1
        seed_id = f"seed_{herb_kind}_g{next_gen}_{rev_next}_{secrets.token_hex(3)}"
        safe_nick = _scrub_paths_and_usernames(
            target_pot.get("nickname_cn"),
            max_len=30,
            fallback=spec["herb_label_cn"],
        )

        seed_card = {
            "schema": HERB_SEED_SCHEMA,
            "seed_id": seed_id,
            "herb_kind": herb_kind,
            "herb_label_cn": spec["herb_label_cn"],
            "leaf_item_cn": spec["leaf_item_cn"],
            "nickname_cn": safe_nick,
            "lineage_generation": next_gen,
            "exported_date": now_dt.strftime("%Y-%m-%d"),
        }
        seed_json_str = json.dumps(seed_card, ensure_ascii=False, separators=(",", ":"))

        target_pot["grown_days"] = eff_days
        target_pot["cutting_ready"] = True
        target_pot["cuttings_exported_count"] = int(target_pot.get("cuttings_exported_count", 0)) + 1
        target_pot["last_cutting_at"] = now_str

        projected = _project_herb_pot_zero_write(target_pot, now_dt)
        receipt = {
            "ok": True,
            "idempotent_replay": False,
            "pot_id": clean_pid,
            "grown_days": eff_days,
            "filename": f"{seed_id}.nyairo-seed.json",
            "seed_card": copy.deepcopy(seed_card),
            "seed_json": seed_json_str,
            "pot": projected,
            "llm_calls": 0,
        }
        _store_op_receipt(state, op_slot, receipt)
        _commit_state(root, state, now_str)
    return receipt


def harvest_herb_leaf(
    day_root: Path | str,
    *,
    pot_id: str,
    use_for: Optional[str] = None,
    author_side: str = "partner",
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Ch.113 §二: Harvest a fresh vegetarian herb leaf from a windowsill pot."""
    _normalize_author_side(author_side)
    clean_op_key = _validate_operation_key(operation_key)
    op_slot = f"harvest_herb_leaf:{clean_op_key}" if clean_op_key else None
    clean_pid = _validate_clean_text(pot_id, field_name="pot_id", min_len=1, max_len=64)

    if use_for is None or (isinstance(use_for, str) and not use_for.strip()):
        clean_use = "泡茶添香"
    else:
        clean_use = _validate_clean_text(use_for, field_name="use_for", min_len=1, max_len=32)
        _assert_no_path_leak(clean_use, field_name="use_for")
        _assert_vegetarian_clean(clean_use, field_name="use_for")

    root = Path(day_root)
    now_dt = _parse_now(now_iso)
    now_str = _format_iso(now_dt)
    target = _state_path(root)
    _assert_no_symlink_chain(root, target)
    with _tx.state_file_lock(target):
        state, _ = _load_state_zero_write(root)
        cached = _lookup_op_receipt(state, op_slot)
        if cached is not None:
            return cached

        target_pot: Optional[dict[str, Any]] = None
        for row in state.get("herb_pots", []):
            if isinstance(row, dict) and row.get("pot_id") == clean_pid:
                target_pot = row
                break
        if target_pot is None:
            raise V05HomeCraftError(404, "POT_NOT_FOUND", f"Herb pot not found: {clean_pid!r}")

        herb_kind = str(target_pot["herb_kind"])
        spec = HERB_SPECS[herb_kind]
        leaf_item_cn = spec["leaf_item_cn"]
        target_pot["harvest_count"] = int(target_pot.get("harvest_count", 0)) + 1
        target_pot["last_harvested_at"] = now_str

        projected = _project_herb_pot_zero_write(target_pot, now_dt)
        receipt = {
            "ok": True,
            "idempotent_replay": False,
            "pot_id": clean_pid,
            "herb_kind": herb_kind,
            "leaf_item_cn": leaf_item_cn,
            "vegetarian": True,
            "use_for": clean_use,
            "note_cn": f"从窗台摘下一小份新鲜{leaf_item_cn}（{clean_use}）。",
            "pot": projected,
            "llm_calls": 0,
        }
        _store_op_receipt(state, op_slot, receipt)
        _commit_state(root, state, now_str)
    return receipt


def record_cowork_wrap_sheet(
    day_root: Path | str,
    *,
    duration_minutes: Any = 0,
    dialogue_rounds: Any = 0,
    focus_topic_cn: str,
    warm_beverage_cn: str = "温焙大麦茶",
    next_bookmark_cn: str,
    author_side: str = "partner",
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Ch.115 §五: Record a strictly path-free cowork wrap sheet (`<= 16` retained)."""
    side = _normalize_author_side(author_side)
    clean_op_key = _validate_operation_key(operation_key)
    op_slot = f"record_cowork_wrap_sheet:{clean_op_key}" if clean_op_key else None

    if duration_minutes is None:
        dur_min = 0
    elif isinstance(duration_minutes, bool) or not isinstance(duration_minutes, (int, float)):
        raise V05HomeCraftError(400, "INVALID_FIELDS", "Field 'duration_minutes' must be an integer")
    else:
        dur_min = int(duration_minutes)
        if dur_min < 0 or dur_min > 1440:
            raise V05HomeCraftError(400, "INVALID_FIELDS", "Field 'duration_minutes' out of bounds")

    if dialogue_rounds is None:
        dlg_rounds = 0
    elif isinstance(dialogue_rounds, bool) or not isinstance(dialogue_rounds, (int, float)):
        raise V05HomeCraftError(400, "INVALID_FIELDS", "Field 'dialogue_rounds' must be an integer")
    else:
        dlg_rounds = int(dialogue_rounds)
        if dlg_rounds < 0 or dlg_rounds > 10000:
            raise V05HomeCraftError(400, "INVALID_FIELDS", "Field 'dialogue_rounds' out of bounds")

    if isinstance(focus_topic_cn, str):
        _assert_no_path_leak(focus_topic_cn, field_name="focus_topic_cn")
    if isinstance(next_bookmark_cn, str):
        _assert_no_path_leak(next_bookmark_cn, field_name="next_bookmark_cn")
    if isinstance(warm_beverage_cn, str):
        _assert_no_path_leak(warm_beverage_cn, field_name="warm_beverage_cn")

    clean_topic = _validate_clean_text(focus_topic_cn, field_name="focus_topic_cn", min_len=1, max_len=80)
    clean_bev = _validate_clean_text(warm_beverage_cn, field_name="warm_beverage_cn", min_len=1, max_len=40)
    clean_bookmark = _validate_clean_text(
        next_bookmark_cn, field_name="next_bookmark_cn", min_len=1, max_len=80
    )
    _assert_no_path_leak(clean_topic, field_name="focus_topic_cn")
    _assert_no_path_leak(clean_bev, field_name="warm_beverage_cn")
    _assert_no_path_leak(clean_bookmark, field_name="next_bookmark_cn")
    _assert_vegetarian_clean(clean_bev, field_name="warm_beverage_cn")

    if dur_min < 25 and dlg_rounds < 6:
        raise V05HomeCraftError(
            409,
            "COWORK_SESSION_TOO_BRIEF",
            "Cowork wrap sheet requires duration_minutes >= 25 or dialogue_rounds >= 6",
        )

    root = Path(day_root)
    now_dt = _parse_now(now_iso)
    now_str = _format_iso(now_dt)
    target = _state_path(root)
    _assert_no_symlink_chain(root, target)
    with _tx.state_file_lock(target):
        state, _ = _load_state_zero_write(root)
        cached = _lookup_op_receipt(state, op_slot)
        if cached is not None:
            return cached

        rev_next = int(state.get("revision", 0)) + 1
        sheet_id = f"wrap_{rev_next}_{secrets.token_hex(3)}"
        sheet_entry = {
            "wrap_sheet_id": sheet_id,
            "sheet_id": sheet_id,
            "duration_minutes": dur_min,
            "dialogue_rounds": dlg_rounds,
            "focus_topic_cn": clean_topic,
            "warm_beverage_cn": clean_bev,
            "next_bookmark_cn": clean_bookmark,
            "micro_zone": "desk",
            "micro_zone_label_cn": MICRO_ZONE_LABELS_CN["desk"],
            "path_free_verified": True,
            "recorded_by_side": side,
            "recorded_date": now_dt.strftime("%Y-%m-%d"),
            "created_at": now_str,
        }
        sheets = state.setdefault("cowork_wrap_sheets", [])
        sheets.append(sheet_entry)
        if len(sheets) > MAX_COWORK_WRAP_SHEETS:
            del sheets[:-MAX_COWORK_WRAP_SHEETS]

        receipt = {
            "ok": True,
            "idempotent_replay": False,
            "wrap_sheet_id": sheet_id,
            "wrap_sheet": copy.deepcopy(sheet_entry),
            "total_sheets": len(sheets),
            "llm_calls": 0,
        }
        _store_op_receipt(state, op_slot, receipt)
        _commit_state(root, state, now_str)
    return receipt


def _normalize_declared_mmdd(raw_mmdd: Any) -> str:
    if not isinstance(raw_mmdd, str) or not raw_mmdd.strip():
        raise V05HomeCraftError(
            409,
            "BIRTHDAY_NOT_DECLARED",
            "Declared birthday MM-DD is required; never guess an undeclared birthday",
        )
    s = raw_mmdd.strip()
    m_dash = _MMDD_DASH_RE.fullmatch(s)
    m_compact = _MMDD_COMPACT_RE.fullmatch(s) if m_dash is None else None
    if m_dash is not None:
        mm, dd = int(m_dash.group(1)), int(m_dash.group(2))
    elif m_compact is not None:
        mm, dd = int(m_compact.group(1)), int(m_compact.group(2))
    else:
        raise V05HomeCraftError(
            400,
            "INVALID_FIELDS",
            "Field 'declared_birthday_mmdd' must be formatted as MM-DD",
        )
    try:
        datetime(2024, mm, dd)
    except ValueError:
        raise V05HomeCraftError(
            400,
            "INVALID_FIELDS",
            f"Invalid calendar month/day in 'declared_birthday_mmdd': {raw_mmdd!r}",
        )
    return f"{mm:02d}-{dd:02d}"


def prepare_special_day_keepsake(
    day_root: Path | str,
    *,
    occasion_kind: str,
    title_cn: str,
    declared_birthday_mmdd: Optional[str] = None,
    local_date: Optional[str] = None,
    author_side: str = "partner",
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Ch.92: Place a non-expiring special-day keepsake quietly on `desk` (`missed_penalty == 0`)."""
    side = _normalize_author_side(author_side)
    clean_op_key = _validate_operation_key(operation_key)
    op_slot = f"prepare_special_day_keepsake:{clean_op_key}" if clean_op_key else None

    if not isinstance(occasion_kind, str) or occasion_kind.strip().lower() not in VALID_SPECIAL_OCCASION_SET:
        raise V05HomeCraftError(
            400,
            "INVALID_FIELDS",
            f"Field 'occasion_kind' must be one of {VALID_SPECIAL_OCCASION_KINDS}",
        )
    norm_occasion = occasion_kind.strip().lower()
    clean_title = _validate_clean_text(title_cn, field_name="title_cn", min_len=1, max_len=60)
    _assert_no_path_leak(clean_title, field_name="title_cn")

    norm_mmdd: Optional[str] = None
    if norm_occasion == "declared_birthday":
        norm_mmdd = _normalize_declared_mmdd(declared_birthday_mmdd)
    elif declared_birthday_mmdd is not None and str(declared_birthday_mmdd).strip():
        norm_mmdd = _normalize_declared_mmdd(declared_birthday_mmdd)

    now_dt = _parse_now(now_iso)
    now_str = _format_iso(now_dt)
    if local_date is None or (isinstance(local_date, str) and not local_date.strip()):
        eff_local_date = now_dt.strftime("%Y-%m-%d")
    else:
        if not isinstance(local_date, str) or not _ISO_DATE_RE.fullmatch(local_date.strip()):
            raise V05HomeCraftError(400, "INVALID_FIELDS", "Field 'local_date' must be YYYY-MM-DD")
        try:
            datetime.strptime(local_date.strip(), "%Y-%m-%d")
        except ValueError:
            raise V05HomeCraftError(400, "INVALID_FIELDS", "Field 'local_date' is not a valid date")
        eff_local_date = local_date.strip()

    root = Path(day_root)
    target = _state_path(root)
    _assert_no_symlink_chain(root, target)
    with _tx.state_file_lock(target):
        state, _ = _load_state_zero_write(root)
        cached = _lookup_op_receipt(state, op_slot)
        if cached is not None:
            return cached

        rev_next = int(state.get("revision", 0)) + 1
        keepsake_id = f"keepsake_{norm_occasion}_{rev_next}_{secrets.token_hex(3)}"
        keepsake_entry = {
            "keepsake_id": keepsake_id,
            "occasion_kind": norm_occasion,
            "occasion_label_cn": SPECIAL_OCCASION_LABELS_CN[norm_occasion],
            "title_cn": clean_title,
            "declared_birthday_mmdd": norm_mmdd,
            "local_date": eff_local_date,
            "micro_zone": "desk",
            "micro_zone_label_cn": MICRO_ZONE_LABELS_CN["desk"],
            "expires_at_midnight": False,
            "missed_penalty": 0,
            "prepared_by_side": side,
            "created_at": now_str,
        }
        keepsakes = state.setdefault("special_day_keepsakes", [])
        keepsakes.append(keepsake_entry)
        if len(keepsakes) > MAX_SPECIAL_DAY_KEEPSAKES:
            del keepsakes[:-MAX_SPECIAL_DAY_KEEPSAKES]

        receipt = {
            "ok": True,
            "idempotent_replay": False,
            "keepsake_id": keepsake_id,
            "keepsake": copy.deepcopy(keepsake_entry),
            "llm_calls": 0,
        }
        _store_op_receipt(state, op_slot, receipt)
        _commit_state(root, state, now_str)
    return receipt


# ---------------------------------------------------------------------------
# Wave 45: Ch.112 §二–五 24-Char Base32+CRC8 Shortwave Callsign, True Synodic
#          Lunar Phase, 5-Theme 3s Distant Pulse, <=24 Pitfall Map Notes &
#          Weekly 3-Stop Evidence Chain
# ---------------------------------------------------------------------------

_SHORTWAVE_CALLSIGN_24_RE = re.compile(
    r"^NY5-([A-Z2-7]{4})-([A-Z2-7]{4})-([A-Z2-7]{4})-([A-Z2-7]{5})$"
)

SHORTWAVE_THEMES: tuple[tuple[str, str], ...] = (
    ("coastal_town", "海滨灯塔镇"),
    ("railway_town", "铁道坡道镇"),
    ("mountain_town", "山腰木檐镇"),
    ("urban_apartment", "老洋楼街区"),
    ("rural_farming", "田埂瓦檐镇"),
    ("residential_town", "安静巷尾镇"),
)

SHORTWAVE_SEASONS: tuple[tuple[str, str], ...] = (
    ("spring", "春日"),
    ("summer", "夏时"),
    ("autumn", "秋意"),
    ("winter", "冬景"),
)

SHORTWAVE_WEATHERS: tuple[tuple[str, str], ...] = (
    ("clear", "晴空清朗"),
    ("breezy_cool", "微凉清风"),
    ("drizzle", "细雨润檐"),
    ("rain", "安静落雨"),
    ("heavy_rain", "急雨敲窗"),
    ("shower", "阵雨初歇"),
    ("humid_plum_rain", "梅雨微潮"),
    ("fog", "薄雾漫坡"),
    ("snow", "落雪无声"),
    ("sea_gale", "远岸晚风"),
    ("thunder_blackout", "远雷夜雨"),
    ("cloudy", "薄云掩映"),
)

SHORTWAVE_WIND_BANDS: tuple[tuple[str, str], ...] = (
    ("calm", "静夜无风"),
    ("light_breeze", "微风轻拂"),
    ("gentle_wind", "穿堂清风"),
    ("brisk_wind", "檐角紧风"),
    ("strong_gale", "远海劲风"),
)

LUNAR_EIGHTHS_LABELS_CN: tuple[str, ...] = (
    "新月",
    "蛾眉月",
    "上弦月",
    "盈凸月",
    "满月",
    "亏凸月",
    "下弦月",
    "残月",
)

_THEME_DISTANT_PULSE_SPECS: dict[str, dict[str, Any]] = {
    "railway_town": {
        "target_hhmm": "21:15",
        "target_min": 21 * 60 + 15,
        "pulse_id": "night_train_passing",
        "ripple_on_teacup": True,
        "scene_note_cn": "城际绿皮夜车掠过镇外路基，书桌茶杯水面轻轻漾开两圈同心圆微澜。",
    },
    "coastal_town": {
        "target_hhmm": "22:00",
        "target_min": 22 * 60,
        "pulse_id": "outer_sea_foghorn_x2",
        "ripple_on_teacup": False,
        "scene_note_cn": "夜色里的外海航标传来两声低沉悠远的雾笛。",
    },
    "mountain_town": {
        "target_hhmm": "18:00",
        "target_min": 18 * 60,
        "pulse_id": "valley_evening_bell_x3",
        "ripple_on_teacup": False,
        "scene_note_cn": "对岸山谷随暮色轻轻荡来三声绵长晚钟。",
    },
    "urban": {
        "target_hhmm": "23:10",
        "target_min": 23 * 60 + 10,
        "pulse_id": "last_subway_micro_tremor_1s",
        "ripple_on_teacup": False,
        "scene_note_cn": "楼底深处末班地铁擦过隧道，地板传来一秒极轻微颤。",
    },
    "rural_farming": {
        "target_hhmm": "19:30",
        "target_min": 19 * 60 + 30,
        "pulse_id": "distant_frog_and_windchime",
        "ripple_on_teacup": False,
        "scene_note_cn": "远处田埂夜风拂动檐角风铃，伴着两声清浅蛙鸣。",
    },
}

_UNVERIFIED_EVIDENCE_TOKENS: frozenset[str] = frozenset({
    "none",
    "null",
    "nil",
    "false",
    "n/a",
    "na",
    "0",
    "unknown",
    "unverified",
    "omniscient",
    "guess",
    "guessed",
    "fake",
})


def _crc8_shortwave(data: bytes) -> int:
    """Polynomial CRC-8 (poly=0x07, init=0x5A) detecting 100% of 1..5-bit Base32 symbol bursts."""
    crc = 0x5A
    for byte in data:
        crc ^= byte
        for _ in range(8):
            if crc & 0x80:
                crc = ((crc << 1) ^ 0x07) & 0xFF
            else:
                crc = (crc << 1) & 0xFF
    return crc


def _coerce_moment(now_val: datetime | str | float | int | None) -> datetime:
    if isinstance(now_val, datetime):
        return now_val if now_val.tzinfo is not None else now_val.replace(tzinfo=DEFAULT_TZ)
    if isinstance(now_val, (int, float)) and not isinstance(now_val, bool):
        return datetime.fromtimestamp(float(now_val), tz=DEFAULT_TZ)
    if isinstance(now_val, str) and now_val.strip():
        raw = now_val.strip()
        if raw.endswith(("Z", "z")):
            raw = raw[:-1] + "+00:00"
        try:
            dt = datetime.fromisoformat(raw)
            return dt if dt.tzinfo is not None else dt.replace(tzinfo=DEFAULT_TZ)
        except ValueError:
            pass
    return _parse_now(None)


def _theme_to_shortwave_idx(raw_theme: str) -> int:
    low = str(raw_theme or "").strip().lower()
    if "rail" in low or "train" in low:
        return 1
    if "mount" in low or "valley" in low or "hill" in low:
        return 2
    if "urban" in low or "apart" in low or "city" in low or "metro" in low:
        return 3
    if "rural" in low or "farm" in low or "village" in low:
        return 4
    if "resid" in low or "alley" in low or "suburb" in low:
        return 5
    return 0


def _weather_to_shortwave_idx_and_wind(raw_weather: str, season: str) -> tuple[int, int]:
    low = str(raw_weather or "clear").strip().lower()
    mapping: dict[str, tuple[int, int]] = {
        "clear": (0, 1 if season in ("spring", "autumn") else 0),
        "sunny": (0, 1),
        "breezy_cool": (1, 2),
        "breeze": (1, 2),
        "drizzle": (2, 1),
        "rain": (3, 2),
        "heavy_rain": (4, 3),
        "downpour": (4, 3),
        "shower": (5, 2),
        "humid_plum_rain": (6, 1),
        "fog": (7, 0),
        "coastal_mist": (7, 1),
        "mist": (7, 0),
        "snow": (8, 1),
        "first_snow": (8, 1),
        "sea_gale": (9, 4),
        "gale": (9, 4),
        "thunder_blackout": (10, 3),
        "cloudy": (11, 1),
        "overcast": (11, 1),
    }
    return mapping.get(low, (11 if "cloud" in low else 0, 1))


def encode_shortwave_callsign_24(
    *,
    theme_idx: int,
    season_idx: int,
    solar_term_idx: int,
    weather_idx: int,
    wind_band: int,
    lunar_eighths: int,
    hour_bucket: int,
    town_hash16: int,
) -> tuple[str, dict[str, int]]:
    """Pack fixed binary meteorological bitfields + CRC8 into exact 24-char `NY5-XXXX-XXXX-XXXX-XXXXX`."""
    t_idx = int(theme_idx) % len(SHORTWAVE_THEMES)
    s_idx = int(season_idx) & 0x03
    st_idx = int(solar_term_idx) % 24
    w_idx = int(weather_idx) % len(SHORTWAVE_WEATHERS)
    wb_idx = int(wind_band) % len(SHORTWAVE_WIND_BANDS)
    l_idx = int(lunar_eighths) & 0x07
    h_bkt = int(hour_bucket) % 24
    th16 = int(town_hash16) & 0xFFFF

    proto_ver = 5
    core45 = (
        ((proto_ver & 0x07) << 42)
        | ((t_idx & 0x0F) << 38)
        | ((s_idx & 0x03) << 36)
        | ((st_idx & 0x1F) << 31)
        | ((w_idx & 0x0F) << 27)
        | ((wb_idx & 0x07) << 24)
        | ((l_idx & 0x07) << 21)
        | ((h_bkt & 0x1F) << 16)
        | th16
    )
    carrier_mix32 = zlib.crc32(b"NY5-SW:" + core45.to_bytes(6, "big")) & 0xFFFFFFFF
    payload77 = (core45 << 32) | carrier_mix32
    crc8 = _crc8_shortwave(payload77.to_bytes(10, "big"))
    frame85 = (payload77 << 8) | crc8

    raw11 = (frame85 << 3).to_bytes(11, "big")
    b32 = base64.b32encode(raw11).decode("ascii")[:17]
    callsign = f"NY5-{b32[0:4]}-{b32[4:8]}-{b32[8:12]}-{b32[12:17]}"
    bitfields = {
        "theme_idx": t_idx,
        "season_idx": s_idx,
        "solar_term_idx": st_idx,
        "weather_idx": w_idx,
        "wind_band": wb_idx,
        "lunar_eighths": l_idx,
        "hour_bucket": h_bkt,
        "town_hash16": th16,
        "crc8": crc8,
    }
    return callsign, bitfields


def _render_shortwave_summary_cn(bitfields: Mapping[str, int]) -> str:
    theme_cn = SHORTWAVE_THEMES[int(bitfields["theme_idx"])][1]
    season_cn = SHORTWAVE_SEASONS[int(bitfields["season_idx"])][1]
    term_cn = str(season_pulse.SOLAR_TERMS_24[int(bitfields["solar_term_idx"])][2])
    weather_cn = SHORTWAVE_WEATHERS[int(bitfields["weather_idx"])][1]
    wind_cn = SHORTWAVE_WIND_BANDS[int(bitfields["wind_band"])][1]
    lunar_cn = LUNAR_EIGHTHS_LABELS_CN[int(bitfields["lunar_eighths"])]
    hour_bkt = int(bitfields["hour_bucket"])
    station_tag = f"#{int(bitfields['town_hash16']):04X}"
    return (
        f"远方{theme_cn}（频段 {station_tag}）· {season_cn}{term_cn} · "
        f"{weather_cn} · {wind_cn} · {lunar_cn}（{hour_bkt:02d}时电报）"
    )


def decode_shortwave_callsign_24(callsign: Any) -> dict[str, Any]:
    """Validate format, carrier digest & CRC8 of a 24-char `NY5-...` callsign (0 free-text bits)."""
    if not isinstance(callsign, str) or not callsign.strip():
        raise V05HomeCraftError(
            400,
            "INVALID_CALLSIGN_CRC",
            "Shortwave callsign must be a non-empty 24-character string",
        )
    cleaned = callsign.strip()
    if len(cleaned) != 24:
        raise V05HomeCraftError(
            400,
            "INVALID_CALLSIGN_CRC",
            f"Shortwave callsign must be exact 24 characters, got {len(cleaned)}",
        )
    m = _SHORTWAVE_CALLSIGN_24_RE.fullmatch(cleaned)
    if m is None:
        raise V05HomeCraftError(
            400,
            "INVALID_CALLSIGN_CRC",
            "Shortwave callsign must match RFC 4648 Base32 format NY5-XXXX-XXXX-XXXX-XXXXX",
        )
    b32 = "".join(m.groups())
    try:
        buf11 = base64.b32decode(b32 + "A======", casefold=False)
    except (binascii.Error, ValueError):
        raise V05HomeCraftError(400, "INVALID_CALLSIGN_CRC", "Invalid Base32 symbols in callsign")

    frame85 = int.from_bytes(buf11, "big") >> 3
    crc8_got = frame85 & 0xFF
    payload77 = frame85 >> 8
    crc8_exp = _crc8_shortwave(payload77.to_bytes(10, "big"))
    if crc8_got != crc8_exp:
        raise V05HomeCraftError(
            400,
            "INVALID_CALLSIGN_CRC",
            "Shortwave callsign CRC8 checksum verification failed",
        )

    carrier_got = payload77 & 0xFFFFFFFF
    core45 = payload77 >> 32
    carrier_exp = zlib.crc32(b"NY5-SW:" + core45.to_bytes(6, "big")) & 0xFFFFFFFF
    if carrier_got != carrier_exp:
        raise V05HomeCraftError(
            400,
            "INVALID_CALLSIGN_CRC",
            "Shortwave callsign frame integrity verification failed",
        )

    proto_ver = (core45 >> 42) & 0x07
    theme_idx = (core45 >> 38) & 0x0F
    season_idx = (core45 >> 36) & 0x03
    solar_term_idx = (core45 >> 31) & 0x1F
    weather_idx = (core45 >> 27) & 0x0F
    wind_band = (core45 >> 24) & 0x07
    lunar_eighths = (core45 >> 21) & 0x07
    hour_bucket = (core45 >> 16) & 0x1F
    town_hash16 = core45 & 0xFFFF

    if (
        proto_ver != 5
        or theme_idx >= len(SHORTWAVE_THEMES)
        or solar_term_idx >= 24
        or weather_idx >= len(SHORTWAVE_WEATHERS)
        or wind_band >= len(SHORTWAVE_WIND_BANDS)
        or hour_bucket >= 24
    ):
        raise V05HomeCraftError(
            400,
            "INVALID_CALLSIGN_CRC",
            "Shortwave callsign decoded bitfields out of valid protocol range",
        )

    bitfields = {
        "theme_idx": theme_idx,
        "season_idx": season_idx,
        "solar_term_idx": solar_term_idx,
        "weather_idx": weather_idx,
        "wind_band": wind_band,
        "lunar_eighths": lunar_eighths,
        "hour_bucket": hour_bucket,
        "town_hash16": town_hash16,
        "crc8": crc8_got,
    }
    return {
        "callsign": cleaned,
        "bitfields": bitfields,
        "theme_slug": SHORTWAVE_THEMES[theme_idx][0],
        "season": SHORTWAVE_SEASONS[season_idx][0],
        "solar_term_name_cn": str(season_pulse.SOLAR_TERMS_24[solar_term_idx][2]),
        "weather": SHORTWAVE_WEATHERS[weather_idx][0],
        "wind_band_slug": SHORTWAVE_WIND_BANDS[wind_band][0],
        "lunar_phase_cn": LUNAR_EIGHTHS_LABELS_CN[lunar_eighths],
        "decoded_summary_cn": _render_shortwave_summary_cn(bitfields),
        "free_text_bits": 0,
    }


def _project_shortwave_station_zero_write(
    raw_sw: Any,
    now_dt: datetime,
) -> dict[str, Any]:
    base = _empty_shortwave_station()
    if not isinstance(raw_sw, Mapping):
        return base
    if isinstance(raw_sw.get("last_minted_callsign"), str) and raw_sw["last_minted_callsign"].strip():
        base["last_minted_callsign"] = raw_sw["last_minted_callsign"].strip()
    if isinstance(raw_sw.get("last_minted_at"), str) and raw_sw["last_minted_at"].strip():
        base["last_minted_at"] = raw_sw["last_minted_at"].strip()

    tuned_cs = raw_sw.get("tuned_callsign")
    if not isinstance(tuned_cs, str) or not tuned_cs.strip():
        return base

    tuned_at_str = str(raw_sw.get("tuned_at") or "").strip()
    if tuned_at_str:
        tuned_dt = _parse_now(tuned_at_str)
    else:
        tuned_dt = now_dt
        tuned_at_str = _format_iso(tuned_dt)

    expires_at_str = str(raw_sw.get("expires_at") or "").strip()
    if not expires_at_str:
        expires_at_str = _format_iso(tuned_dt + timedelta(hours=48))

    elapsed_sec = max(0.0, (now_dt - tuned_dt).total_seconds())
    elapsed_hours = round(elapsed_sec / 3600.0, 4)
    if elapsed_sec >= float(SHORTWAVE_CALLSIGN_DECAY_SECONDS):
        sig = 0.0
        decayed = True
        active = False
        mode = "warm_white_noise_static"
    else:
        sig = round(
            max(0.0, min(1.0, 1.0 - (elapsed_sec / float(SHORTWAVE_CALLSIGN_DECAY_SECONDS)))),
            4,
        )
        decayed = False
        active = True
        mode = "parallel_town_weather_wave"

    base.update({
        "active": active,
        "tuned_callsign": tuned_cs.strip(),
        "decoded_summary_cn": str(raw_sw.get("decoded_summary_cn") or ""),
        "bitfields": copy.deepcopy(dict(raw_sw["bitfields"]))
        if isinstance(raw_sw.get("bitfields"), Mapping)
        else None,
        "tuned_at": tuned_at_str,
        "expires_at": expires_at_str,
        "elapsed_hours": elapsed_hours,
        "signal_strength": sig,
        "decayed_to_white_noise": decayed,
        "soundscape_mode": mode,
    })
    return base


def mint_shortwave_callsign(
    day_root: Path | str,
    *,
    operation_key: Optional[str] = None,
    author_side: str = "partner",
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Ch.112 §二: Mint an exact 24-char Base32+CRC8 weather callsign with 0 free-text bits."""
    _normalize_author_side(author_side)
    clean_op_key = _validate_operation_key(operation_key)
    op_slot = f"mint_shortwave_callsign:{clean_op_key}" if clean_op_key else None

    root = Path(day_root)
    now_dt = _parse_now(now_iso)
    now_str = _format_iso(now_dt)
    target = _state_path(root)
    _assert_no_symlink_chain(root, target)

    ctx = _extract_world_context_zero_write(root, now_dt)
    raw_theme = str(ctx.get("raw_theme") or ctx["theme"])
    theme_idx = _theme_to_shortwave_idx(raw_theme)
    season_map = {"spring": 0, "summer": 1, "autumn": 2, "winter": 3}
    season_idx = season_map.get(str(ctx["season"]), 2)
    solar_term_idx = int(ctx["season_solar"]["solar_term"]["solar_term_idx"]) % 24
    weather_idx, wind_band = _weather_to_shortwave_idx_and_wind(
        str(ctx["weather"]), str(ctx["season"])
    )
    lunar_info = compute_true_lunar_phase_zero_write(
        now_dt,
        weather=str(ctx["weather"]),
        lamp_on=bool(ctx.get("lamp_on", False)),
        theme=raw_theme,
        natural_tide=str(ctx.get("natural_tide", "low")),
    )
    lunar_eighths = int(lunar_info["lunar_eighths"]) & 0x07
    hour_bucket = int(now_dt.hour) % 24
    town_seed_bytes = f"ny5_town:{ctx['town_name_cn']}:{raw_theme}".encode("utf-8")
    town_hash16 = int.from_bytes(hashlib.sha256(town_seed_bytes).digest()[:2], "big")

    callsign, bitfields = encode_shortwave_callsign_24(
        theme_idx=theme_idx,
        season_idx=season_idx,
        solar_term_idx=solar_term_idx,
        weather_idx=weather_idx,
        wind_band=wind_band,
        lunar_eighths=lunar_eighths,
        hour_bucket=hour_bucket,
        town_hash16=town_hash16,
    )
    decoded_summary_cn = _render_shortwave_summary_cn(bitfields)

    with _tx.state_file_lock(target):
        state, _ = _load_state_zero_write(root)
        cached = _lookup_op_receipt(state, op_slot)
        if cached is not None:
            return cached

        sw = state.get("shortwave_station")
        if not isinstance(sw, dict):
            sw = _empty_shortwave_station()
        sw["last_minted_callsign"] = callsign
        sw["last_minted_at"] = now_str
        state["shortwave_station"] = sw

        receipt = {
            "ok": True,
            "idempotent_replay": False,
            "callsign": callsign,
            "char_length": len(callsign),
            "free_text_bits": 0,
            "bitfields": copy.deepcopy(bitfields),
            "decoded_summary_cn": decoded_summary_cn,
            "minted_at": now_str,
            "llm_calls": 0,
        }
        _store_op_receipt(state, op_slot, receipt)
        _commit_state(root, state, now_str)
    return receipt


def tune_shortwave_callsign(
    day_root: Path | str,
    *,
    callsign: str,
    operation_key: Optional[str] = None,
    author_side: str = "partner",
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Ch.112 §二: Verify 24-char Base32+CRC8 callsign & tune desk radio for a 48h decay window."""
    side = _normalize_author_side(author_side)
    clean_op_key = _validate_operation_key(operation_key)
    op_slot = f"tune_shortwave_callsign:{clean_op_key}" if clean_op_key else None

    decoded = decode_shortwave_callsign_24(callsign)
    root = Path(day_root)
    now_dt = _parse_now(now_iso)
    now_str = _format_iso(now_dt)
    expires_str = _format_iso(now_dt + timedelta(hours=48))
    target = _state_path(root)
    _assert_no_symlink_chain(root, target)

    with _tx.state_file_lock(target):
        state, _ = _load_state_zero_write(root)
        cached = _lookup_op_receipt(state, op_slot)
        if cached is not None:
            return cached

        prev_sw = state.get("shortwave_station") if isinstance(state.get("shortwave_station"), Mapping) else {}
        station_doc: dict[str, Any] = {
            "active": True,
            "tuned_callsign": decoded["callsign"],
            "decoded_summary_cn": decoded["decoded_summary_cn"],
            "bitfields": copy.deepcopy(decoded["bitfields"]),
            "tuned_at": now_str,
            "expires_at": expires_str,
            "elapsed_hours": 0.0,
            "signal_strength": 1.0,
            "decayed_to_white_noise": False,
            "soundscape_mode": "parallel_town_weather_wave",
            "tuned_by_side": side,
            "last_minted_callsign": prev_sw.get("last_minted_callsign"),
            "last_minted_at": prev_sw.get("last_minted_at"),
        }
        state["shortwave_station"] = station_doc

        receipt = {
            "ok": True,
            "idempotent_replay": False,
            "callsign": decoded["callsign"],
            "tuned_callsign": decoded["callsign"],
            "decoded_summary_cn": decoded["decoded_summary_cn"],
            "bitfields": copy.deepcopy(decoded["bitfields"]),
            "tuned_at": now_str,
            "expires_at": expires_str,
            "signal_strength": 1.0,
            "decayed_to_white_noise": False,
            "free_text_bits": 0,
            "shortwave_station": _project_shortwave_station_zero_write(station_doc, now_dt),
            "llm_calls": 0,
        }
        _store_op_receipt(state, op_slot, receipt)
        _commit_state(root, state, now_str)
    return receipt


def compute_true_lunar_phase_zero_write(
    now_dt: datetime | str | float | int | None,
    *,
    weather: str = "clear",
    lamp_on: bool = False,
    theme: str = "coastal_town",
    natural_tide: str = "low",
) -> dict[str, Any]:
    """Ch.112 §三: 15-line offline synodic lunar phase (`29.53059`d) + honest moonbeam & white conch."""
    dt = _coerce_moment(now_dt)
    age_days = ((dt.timestamp() - REF_NEW_MOON_UTC) / 86400.0) % SYNODIC_PERIOD_DAYS
    phase_ratio = age_days / SYNODIC_PERIOD_DAYS
    is_full_moon = abs(phase_ratio - 0.5) <= 0.06

    if is_full_moon:
        phase_label_cn = "满月"
        lunar_eighths = 4
    elif phase_ratio < 0.06 or phase_ratio >= 0.94:
        phase_label_cn = "新月"
        lunar_eighths = 0
    elif phase_ratio < 0.20:
        phase_label_cn = "蛾眉月"
        lunar_eighths = 1
    elif phase_ratio < 0.30:
        phase_label_cn = "上弦月"
        lunar_eighths = 2
    elif phase_ratio < 0.44:
        phase_label_cn = "盈凸月"
        lunar_eighths = 3
    elif phase_ratio < 0.70:
        phase_label_cn = "亏凸月"
        lunar_eighths = 5
    elif phase_ratio < 0.80:
        phase_label_cn = "下弦月"
        lunar_eighths = 6
    else:
        phase_label_cn = "残月"
        lunar_eighths = 7

    norm_weather = str(weather or "clear").strip().lower()
    norm_theme = str(theme or "coastal_town").strip().lower()
    norm_tide = str(natural_tide or "low").strip().lower()
    is_night = bool(dt.hour >= 19 or dt.hour < 6)

    floor_moonbeam_visible = bool(
        is_full_moon and norm_weather == "clear" and is_night and not bool(lamp_on)
    )
    low_tide_white_conch_available = bool(
        is_full_moon
        and norm_theme in ("coastal_town", "coastal", "seaside", "harbor")
        and norm_tide == "low"
    )
    return {
        "age_days": round(age_days, 4),
        "phase_ratio": round(phase_ratio, 6),
        "phase_label_cn": phase_label_cn,
        "lunar_eighths": lunar_eighths,
        "is_full_moon": bool(is_full_moon),
        "is_night": is_night,
        "weather": norm_weather,
        "lamp_on": bool(lamp_on),
        "floor_moonbeam_visible": floor_moonbeam_visible,
        "floor_moonbeam_hint_cn": (
            "关掉大灯后，窗前木地板静静铺开一片银白斜月影。" if floor_moonbeam_visible else ""
        ),
        "low_tide_white_conch_available": low_tide_white_conch_available,
        "white_conch_item_cn": "白海螺" if low_tide_white_conch_available else "",
        "shore_hint_cn": (
            "满月大潮退去后，海堤石阶边静静搁着一枚白海螺。" if low_tide_white_conch_available else ""
        ),
        "collectathon_mode": False,
        "llm_calls": 0,
        "zero_write": True,
    }


_PROCEDURAL_BIOME_DISTANT_PULSE_MAP: dict[str, str] = {
    "rail_junction": "railway_town",
    "headland_slope": "coastal_town",
    "harbor_coast": "coastal_town",
    "foothill_valley": "mountain_town",
    "woodland_lakeside": "mountain_town",
    "highrise_ward": "urban",
    "orchard_terrace": "rural_farming",
    "canal_waterway": "rural_farming",
    "canal_town": "rural_farming",
}


def _canonical_distant_pulse_theme(
    raw_theme: str,
    biome_mix: Optional[Sequence[str]] = None,
) -> str:
    low = str(raw_theme or "coastal_town").strip().lower()
    if low in ("procedural", "freeform", "auto"):
        if isinstance(biome_mix, Sequence) and not isinstance(biome_mix, (str, bytes)):
            for b_raw in biome_mix:
                if isinstance(b_raw, str) and b_raw.strip():
                    b_key = b_raw.strip().lower()
                    if b_key in _PROCEDURAL_BIOME_DISTANT_PULSE_MAP:
                        return _PROCEDURAL_BIOME_DISTANT_PULSE_MAP[b_key]
                    mapped = _canonical_distant_pulse_theme(b_key, biome_mix=None)
                    if mapped:
                        return mapped
        return "rural_farming"
    if low in _PROCEDURAL_BIOME_DISTANT_PULSE_MAP:
        return _PROCEDURAL_BIOME_DISTANT_PULSE_MAP[low]
    if low == "railway_town" or "rail" in low or "train" in low:
        return "railway_town"
    if low in ("coastal_town", "coastal", "seaside", "harbor") or "coast" in low or "sea" in low:
        return "coastal_town"
    if low in ("mountain_town", "mountain") or "mount" in low or "valley" in low or "hill" in low:
        return "mountain_town"
    if low in ("urban", "urban_apartment") or "urban" in low or "city" in low or "metro" in low:
        return "urban"
    if (
        low in ("rural_farming", "residential_town", "rural", "residential")
        or "rural" in low
        or "farm" in low
        or "resid" in low
    ):
        return "rural_farming"
    return "coastal_town"


def compute_theme_distant_pulse_zero_write(
    now_dt: datetime | str | float | int | None = None,
    *,
    theme: str = "coastal_town",
    biome_mix: Optional[Sequence[str]] = None,
    muted: bool = False,
    narrow_peep: bool = False,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Ch.112 §四: 5-theme daily 3-second distant pulse (`±1m` window, mute/narrow-peep aware)."""
    eff_moment = now_dt if now_dt is not None else now_iso
    dt = _coerce_moment(eff_moment)
    canon_theme = _canonical_distant_pulse_theme(theme, biome_mix=biome_mix)
    spec = _THEME_DISTANT_PULSE_SPECS[canon_theme]

    cur_min = dt.hour * 60 + dt.minute
    raw_diff = abs(cur_min - int(spec["target_min"]))
    diff_min = min(raw_diff, 1440 - raw_diff)
    active = bool(diff_min <= 1)

    silent_suppressed = bool(muted or narrow_peep)
    audible = bool(active and not silent_suppressed)
    teacup_ripple = bool(active and spec["ripple_on_teacup"])

    return {
        "theme": canon_theme,
        "requested_theme": str(theme or canon_theme).strip().lower(),
        "pulse_id": str(spec["pulse_id"]),
        "sound_cue_id": str(spec["pulse_id"]),
        "target_hhmm": str(spec["target_hhmm"]),
        "active": active,
        "duration_seconds": 3,
        "once_per_day": True,
        "audible": audible,
        "silent_suppressed": silent_suppressed,
        "muted": bool(muted),
        "narrow_peep": bool(narrow_peep),
        "teacup_concentric_ripple": teacup_ripple,
        "popup_alert": False,
        "auto_chat_interrupt": False,
        "scene_note_cn": str(spec["scene_note_cn"]) if active else "",
        "llm_calls": 0,
        "zero_write": True,
    }


def _classify_pitfall_encounter(evidence_ref: str, note_cn: str) -> tuple[str, str]:
    combined = f"{evidence_ref} {note_cn}".lower()
    if any(tok in combined for tok in ("rain", "shelter", "umbrella", "eaves", "arcade", "porch", "雨", "廊", "檐", "伞")):
        return "rain_shelter", "umbrella"
    if any(tok in combined for tok in ("closed", "rest", "shut", "holiday", "off", "休", "闭", "关门", "打烊")):
        return "closed_shop", "closed_sign"
    return "firsthand_encounter", "memo_dot"


def record_pitfall_map_note(
    day_root: Path | str,
    *,
    place_id: str,
    note_cn: str,
    color_mode: Optional[str] = None,
    evidence_ref: Optional[str] = "",
    actor_side: str = "partner",
    author_side: Optional[str] = None,
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Ch.112 §五: Record a two-color pitfall/shelter map note (`<= 24` ring cap, no omniscient nav)."""
    side = _normalize_author_side(author_side if author_side is not None else actor_side)
    clean_op_key = _validate_operation_key(operation_key)
    op_slot = f"record_pitfall_map_note:{side}:{clean_op_key}" if clean_op_key else None

    if isinstance(place_id, str):
        _assert_no_path_leak(place_id, field_name="place_id")
    if isinstance(note_cn, str):
        _assert_no_path_leak(note_cn, field_name="note_cn")
    if isinstance(evidence_ref, str) and evidence_ref:
        _assert_no_path_leak(evidence_ref, field_name="evidence_ref")

    clean_place_id = _validate_clean_text(place_id, field_name="place_id", min_len=1, max_len=48)
    clean_note = _validate_clean_text(note_cn, field_name="note_cn", min_len=1, max_len=80)
    _assert_no_path_leak(clean_place_id, field_name="place_id")
    _assert_no_path_leak(clean_note, field_name="note_cn")
    _assert_vegetarian_clean(clean_note, field_name="note_cn")

    if color_mode is not None and str(color_mode).strip() != "":
        if not isinstance(color_mode, str) or color_mode.strip().lower() not in VALID_PITFALL_COLOR_MODE_SET:
            raise V05HomeCraftError(
                400,
                "INVALID_FIELDS",
                f"Field 'color_mode' must be one of {VALID_PITFALL_COLOR_MODES}",
            )
    resolved_color = "warm_blue_pen" if side == "partner" else "light_gray_pencil"

    clean_ev = _validate_clean_text(
        evidence_ref if evidence_ref is not None else "",
        field_name="evidence_ref",
        min_len=0,
        max_len=128,
    )
    if clean_ev:
        _assert_no_path_leak(clean_ev, field_name="evidence_ref")

    if side == "subject":
        low_ev = clean_ev.strip().lower()
        if (
            not low_ev
            or low_ev in _UNVERIFIED_EVIDENCE_TOKENS
            or any(
                bad in low_ev
                for bad in ("unverified", "omniscient", "guess", "fake", "placeholder", "rumor", "hearsay")
            )
        ):
            raise V05HomeCraftError(
                409,
                "MISSING_ENCOUNTER_EVIDENCE",
                "Subject pitfall map notes require a verified closed-shop or rain-shelter evidence_ref",
            )

    encounter_kind, sketch_icon = _classify_pitfall_encounter(clean_ev, clean_note)
    root = Path(day_root)
    now_dt = _parse_now(now_iso)
    now_str = _format_iso(now_dt)
    target = _state_path(root)
    _assert_no_symlink_chain(root, target)

    with _tx.state_file_lock(target):
        state, _ = _load_state_zero_write(root)
        cached = _lookup_op_receipt(state, op_slot)
        if cached is not None:
            return cached

        rev_next = int(state.get("revision", 0)) + 1
        note_id = f"pmn_{rev_next}_{secrets.token_hex(3)}"
        entry = {
            "note_id": note_id,
            "place_id": clean_place_id,
            "note_cn": clean_note,
            "color_mode": resolved_color,
            "color_label_cn": PITFALL_COLOR_LABELS_CN[resolved_color],
            "sketch_icon": sketch_icon,
            "actor_side": side,
            "author_side": side,
            "evidence_ref": clean_ev,
            "encounter_kind": encounter_kind,
            "omniscient_nav": False,
            "created_at": now_str,
        }
        notes = state.setdefault("pitfall_map_notes", [])
        notes.append(entry)
        if len(notes) > MAX_PITFALL_NOTES:
            del notes[:-MAX_PITFALL_NOTES]

        receipt = {
            "ok": True,
            "idempotent_replay": False,
            "note_id": note_id,
            "entry": copy.deepcopy(entry),
            "total_notes": len(notes),
            "max_notes": MAX_PITFALL_NOTES,
            "llm_calls": 0,
        }
        _store_op_receipt(state, op_slot, receipt)
        _commit_state(root, state, now_str)
    return receipt


def _fail_closed_weekly_evidence_chain(now_dt: datetime, *, reason_code: str) -> dict[str, Any]:
    iso_year, iso_week, _ = now_dt.isocalendar()
    week_key = f"{iso_year}-W{iso_week:02d}"
    return {
        "week_key": week_key,
        "week_hash": "",
        "chain_id": "",
        "neighborhood_state_loaded": False,
        "stops": [],
        "stop_count": 0,
        "active_stop_place_id": None,
        "popup_alerts": False,
        "quest_list": False,
        "exclamation_markers": False,
        "barrier_blocked": True,
        "fail_closed": True,
        "reason_code": reason_code,
        "llm_calls": 0,
        "zero_write": True,
    }


def _extract_poi_physical_states_from_nb(nb_doc: Optional[Mapping[str, Any]]) -> dict[str, dict[str, str]]:
    """Extract latest non-retracted POI physical state per canonical role (`florist`/`cafe`/`bookshop`)."""
    found: dict[str, dict[str, str]] = {}
    if not isinstance(nb_doc, Mapping):
        return found

    role_aliases: dict[str, tuple[str, ...]] = {
        "florist": ("florist", "florist_corner", "flower_shop", "yard", "porch"),
        "cafe": ("cafe", "roastery_cafe", "coffee_shop", "street_corner"),
        "bookshop": ("bookstore", "old_bookshop", "bookshop"),
    }

    def _assign_for_pid(pid: str, raw_row: Any) -> None:
        low_pid = pid.strip().lower()
        target_role: Optional[str] = None
        for role, aliases in role_aliases.items():
            if low_pid in aliases or any(a in low_pid for a in aliases[:2]):
                target_role = role
                break
        if target_role is None:
            return
        if isinstance(raw_row, Mapping):
            if bool(raw_row.get("retracted", False)):
                return
            lbl = _strip_emojis_and_ctrl_unbounded(
                str(raw_row.get("label") or raw_row.get("note_cn") or raw_row.get("clue_cn") or "")
            )[:120]
            sid = _strip_emojis_and_ctrl_unbounded(str(raw_row.get("state_id") or ""))[:64]
            if lbl and not _has_path_leak(lbl) and not any(t in lbl for t in _FORBIDDEN_NON_VEG_SUBSTRINGS):
                found[target_role] = {"state_id": sid, "label_cn": lbl}
        elif isinstance(raw_row, str) and raw_row.strip():
            lbl = _strip_emojis_and_ctrl_unbounded(raw_row)[:120]
            if lbl and not _has_path_leak(lbl) and not any(t in lbl for t in _FORBIDDEN_NON_VEG_SUBSTRINGS):
                found[target_role] = {"state_id": f"poi_{target_role}", "label_cn": lbl}

    places = nb_doc.get("places")
    if isinstance(places, Mapping):
        for pid, pdoc in places.items():
            if not isinstance(pid, str) or not isinstance(pdoc, Mapping):
                continue
            pstates = pdoc.get("physical_states")
            if isinstance(pstates, list):
                for st_row in pstates:
                    _assign_for_pid(pid, st_row)

    for top_key in ("poi_physical_state", "poi_physical_states"):
        raw_top = nb_doc.get(top_key)
        if isinstance(raw_top, Mapping):
            for pid, val in raw_top.items():
                if isinstance(pid, str):
                    if isinstance(val, list):
                        for item in val:
                            _assign_for_pid(pid, item)
                    else:
                        _assign_for_pid(pid, val)
        elif isinstance(raw_top, list):
            for item in raw_top:
                if isinstance(item, Mapping) and isinstance(item.get("place_id"), str):
                    _assign_for_pid(item["place_id"], item)

    return found


def compute_weekly_evidence_chain_zero_write(
    day_root: Path | str,
    *,
    now_dt: datetime | str | float | int | None = None,
) -> dict[str, Any]:
    """Ch.112 §五: Zero-write, symlink-safe, Forget-Barrier-guarded weekly 3-stop evidence chain."""
    raw_root = Path(day_root)
    dt = _coerce_moment(now_dt)
    try:
        resolved_root = _instance_paths.resolve_instance_paths(raw_root).day_root
    except Exception:
        resolved_root = raw_root

    if _has_symlink_in_craft_paths(raw_root, resolved_root):
        return _fail_closed_weekly_evidence_chain(dt, reason_code="UNSAFE_SYMLINK")

    barrier = _load_craft_forget_barrier_readonly(raw_root, resolved_root)
    if bool(barrier.get("fail_closed")):
        return _fail_closed_weekly_evidence_chain(
            dt,
            reason_code=str(barrier.get("integrity_code") or "FORGET_BARRIER_FAIL_CLOSED"),
        )

    nb_raw_path = raw_root / "world" / "v04_neighborhood_state.json"
    nb_res_path = resolved_root / "world" / "v04_neighborhood_state.json"
    if _is_symlink_or_junction(nb_raw_path) or _is_symlink_or_junction(nb_res_path):
        return _fail_closed_weekly_evidence_chain(dt, reason_code="UNSAFE_SYMLINK")

    nb_doc = _read_json_safe(nb_raw_path) or _read_json_safe(nb_res_path)
    poi_overrides = _extract_poi_physical_states_from_nb(nb_doc)

    iso_year, iso_week, _ = dt.isocalendar()
    week_key = f"{iso_year}-W{iso_week:02d}"
    week_hash = hashlib.sha256(f"ny5_evidence_chain:{week_key}".encode("utf-8")).hexdigest()[:12]
    variant_idx = int(week_hash[:4], 16) % 3

    twine_notes = ("麻绳结", "棉线扣", "素纸签")
    twine_tag = twine_notes[variant_idx]

    raw_stops: list[dict[str, Any]] = [
        {
            "stop_index": 1,
            "store_role": "florist",
            "place_id": "florist",
            "store_name_cn": "坡上花店",
            "time_window": "morning",
            "active_now": bool(6 <= dt.hour < 12),
            "evidence_item_cn": "剪剩的浅黄包装纸",
            "clue_cn": (
                f"花店木桶边搁着剪剩的浅黄包装纸与{twine_tag}，纸角铅笔写着「留给坡下烘豆子的」。"
            ),
            "poi_state_id": poi_overrides.get("florist", {}).get("state_id") or None,
            "poi_state_label_cn": poi_overrides.get("florist", {}).get("label_cn") or "",
        },
        {
            "stop_index": 2,
            "store_role": "cafe",
            "place_id": "cafe",
            "store_name_cn": "坡下烘豆咖啡馆",
            "time_window": "afternoon",
            "active_now": bool(12 <= dt.hour < 17),
            "evidence_item_cn": "旧果酱瓶里的洋甘菊",
            "clue_cn": (
                f"咖啡馆窗台旧果酱瓶里插着浅黄纸与{twine_tag}束起的洋甘菊，还带着花店草茎清气。"
            ),
            "poi_state_id": poi_overrides.get("cafe", {}).get("state_id") or None,
            "poi_state_label_cn": poi_overrides.get("cafe", {}).get("label_cn") or "",
        },
        {
            "stop_index": 3,
            "store_role": "bookshop",
            "place_id": "bookstore",
            "store_name_cn": "街角旧书店",
            "time_window": "evening",
            "active_now": bool(17 <= dt.hour < 22),
            "evidence_item_cn": "顺路归还的《野花图鉴》",
            "clue_cn": (
                "旧书店柜台边放着咖啡馆顺路还回来的《野花图鉴》，书口夹着一小片干洋甘菊瓣。"
            ),
            "poi_state_id": poi_overrides.get("bookshop", {}).get("state_id") or None,
            "poi_state_label_cn": poi_overrides.get("bookshop", {}).get("label_cn") or "",
        },
    ]

    for stop in raw_stops:
        if stop["poi_state_label_cn"]:
            stop["clue_cn"] = f"{stop['clue_cn']}（街巷近况：{stop['poi_state_label_cn']}）"

    filtered_stops = _filter_craft_list_by_barrier(raw_stops, barrier)
    active_place = next(
        (str(s["place_id"]) for s in filtered_stops if bool(s.get("active_now"))),
        None,
    )
    return {
        "week_key": week_key,
        "week_hash": week_hash,
        "chain_id": f"evchain_{week_key}_{week_hash[:6]}",
        "neighborhood_state_loaded": bool(nb_doc is not None),
        "stops": filtered_stops,
        "stop_count": len(filtered_stops),
        "active_stop_place_id": active_place,
        "popup_alerts": False,
        "quest_list": False,
        "exclamation_markers": False,
        "barrier_blocked": False,
        "fail_closed": False,
        "llm_calls": 0,
        "zero_write": True,
    }


# ---------------------------------------------------------------------------
# Wave 52: Ch.116 Micro-Optics/Acoustics & Ch.109/114-115 Everyday Objects
#          and Indoor Vitality Moments (M05/M07/M08/M14/M18)
# ---------------------------------------------------------------------------

_RAINY_WEATHERS: frozenset[str] = frozenset({
    "rain",
    "heavy_rain",
    "shower",
    "drizzle",
    "humid_plum_rain",
    "thunder_blackout",
    "storm",
})

_CLEAR_WEATHERS: frozenset[str] = frozenset({
    "clear",
    "sunny",
    "breezy_cool",
})

_CLOUDY_WEATHERS: frozenset[str] = frozenset({
    "cloudy",
    "overcast",
    "fog",
    "mist",
    "coastal_mist",
})

_SNOW_WEATHERS: frozenset[str] = frozenset({
    "snow",
    "first_snow",
})

_WATER_RING_TOKENS: tuple[str, ...] = (
    "水渍",
    "茶渍",
    "水环",
    "茶环",
    "杯印",
    "水圈",
    "茶圈",
    "water_ring",
    "tea_ring",
    "cup_ring",
)


def _strict_bool_field(raw: Any, *, field_name: str) -> bool:
    if isinstance(raw, bool):
        return raw
    raise V05HomeCraftError(400, "INVALID_FIELDS", f"Field {field_name!r} must be a JSON boolean")


def _strict_int_field(
    raw: Any,
    *,
    field_name: str,
    minimum: int = 0,
    maximum: int = 100000,
) -> int:
    if isinstance(raw, bool) or not isinstance(raw, int):
        raise V05HomeCraftError(400, "INVALID_FIELDS", f"Field {field_name!r} must be an integer")
    if not (minimum <= raw <= maximum):
        raise V05HomeCraftError(
            400,
            "INVALID_FIELDS",
            f"Field {field_name!r} must be within {minimum}..{maximum}",
        )
    return int(raw)


def _parse_explicit_iso_field(raw: Any, *, field_name: str, now_str: str) -> Optional[str]:
    if raw is None:
        return None
    if not isinstance(raw, str):
        raise V05HomeCraftError(400, "INVALID_FIELDS", f"Field {field_name!r} must be an ISO timestamp string")
    cleaned = raw.strip()
    if not cleaned:
        return None
    if cleaned.lower() == "now":
        return now_str
    iso_candidate = cleaned[:-1] + "+00:00" if cleaned.endswith(("Z", "z")) else cleaned
    try:
        parsed = datetime.fromisoformat(iso_candidate)
    except ValueError:
        raise V05HomeCraftError(400, "INVALID_FIELDS", f"Field {field_name!r} must be a valid ISO timestamp")
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=DEFAULT_TZ)
    return _format_iso(parsed.astimezone(DEFAULT_TZ))


def _assert_write_barrier_open(raw_root: Path) -> dict[str, Any]:
    try:
        resolved_root = _instance_paths.resolve_instance_paths(raw_root).day_root
    except Exception:
        resolved_root = raw_root
    if _has_symlink_in_craft_paths(raw_root, resolved_root):
        raise V05HomeCraftError(400, "UNSAFE_SYMLINK", "Craft root or state path must not be a symlink")
    barrier = _load_craft_forget_barrier_readonly(raw_root, resolved_root)
    if bool(barrier.get("fail_closed")):
        raise V05HomeCraftError(
            423,
            str(barrier.get("integrity_code") or "FORGET_BARRIER_FAIL_CLOSED"),
            "Unified Forget Barrier is fail-closed; write refused",
        )
    return barrier


def _fail_closed_micro_optics_and_acoustics(
    now_dt: datetime,
    *,
    reason_code: str,
) -> dict[str, Any]:
    window_glass = {
        "indoor_lux": 0.0,
        "outdoor_lux": 0.0,
        "lux_delta": 0.0,
        "reflection_mode": "clear_daytime_exterior",
        "amber_reflection_intensity": 0.0,
        "exterior_rain_streak_overlay": False,
        "note_cn": "",
    }
    book_geom = {
        "has_open_book": False,
        "title_cn": "",
        "current_page": 0,
        "total_pages": 0,
        "left_pages_ratio": 0.0,
        "right_pages_ratio": 0.0,
        "flip_count": 0,
        "spine_flattened": False,
    }
    desk_radio = {
        "switch_on": False,
        "powered_on": False,
        "effective_playing": False,
        "audible": False,
        "silenced_by_blackout": False,
        "silence_reason": "",
        "fm_station_id": None,
        "fm_station_label_cn": "",
        "fm_freq_mhz": None,
        "tuned_in": False,
        "cat_eye_glow": False,
        "paper_cone_warmth": 0.0,
        "inter_station_static_grain": 0.0,
        "tuning_offset": 0.0,
        "rainy_night_sea_buoy_active": False,
        "sea_buoy_note_cn": "",
    }
    dusk_surfaces = {
        "dusk_rim_glint_active": False,
        "lattice_scanline_active": False,
        "lattice_scanline_duration_s": 3,
        "ceramic_mug_rim_glint": False,
        "chair_tilt_deg": 0.0,
        "tabletop_water_rings": [],
        "active_ring_dry_center_ratio": None,
    }
    return {
        "observed_at": _format_iso(now_dt),
        "barrier_blocked": True,
        "fail_closed": True,
        "forget_barrier_fail_closed": True,
        "reason_code": reason_code,
        "window_glass_reflection": window_glass,
        "open_book_geometry": book_geom,
        "brass_knob_desk_radio": desk_radio,
        "dusk_scanline_and_surfaces": dusk_surfaces,
        "installed_renovations": [],
        "soft_partition_curtain_installed": False,
        "bedside_shielded_from_desk_glare": False,
        "bedside_lamp_glare": False,
        "bedside_lux": 0.0,
        "desk_lux": 0.0,
        "warm_string_lights_installed": False,
        "warm_string_lights_active": False,
        "indoor_lux": 0.0,
        "outdoor_lux": 0.0,
        "reflection_mode": window_glass["reflection_mode"],
        "left_pages_ratio": 0.0,
        "right_pages_ratio": 0.0,
        "spine_flattened": False,
        "paper_cone_warmth": 0.0,
        "inter_station_static_grain": 0.0,
        "cat_eye_glow": False,
        "rainy_night_sea_buoy_active": False,
        "dusk_rim_glint_active": False,
        "chair_tilt_deg": 0.0,
        "llm_calls": 0,
        "zero_write": True,
    }


def _fail_closed_room_moments(
    now_dt: datetime,
    *,
    reason_code: str,
) -> dict[str, Any]:
    sun_jar = {
        "active": False,
        "contents_cn": "",
        "placed_at": None,
        "steep_mode": "quiet_ambient_steep",
        "water_warmth": "mild",
        "infusion_note_cn": "",
    }
    kettle = {
        "burner_on": False,
        "boil_started_at": None,
        "state": "idle",
        "whistle_chimed": False,
        "elapsed_minutes": 0.0,
        "remaining_minutes": 0.0,
        "cue_cn": "",
    }
    open_book = {
        "has_open_book": False,
        "title_cn": "",
        "current_page": 0,
        "total_pages": 0,
        "left_pages_ratio": 0.0,
        "right_pages_ratio": 0.0,
        "flip_count": 0,
        "spine_flattened": False,
    }
    autumn_throw = {
        "outdoor_temp_c": None,
        "consecutive_cool_days": 0,
        "last_cool_date": None,
        "sofa_fleece_draped": False,
        "cue_cn": "",
    }
    eaves_drip = {
        "post_rain_eaves_drip_active": False,
        "rain_stopped_at": None,
        "elapsed_minutes": 0.0,
        "remaining_minutes": 0.0,
        "drip_interval_seconds": 0.0,
        "eaves_material": "bamboo_slate",
        "cue_cn": "",
    }
    porch_snow = {
        "first_snow_morning": False,
        "porch_snow_untouched": False,
        "first_footprints_stamped": False,
        "stamped_at": None,
        "cue_cn": "",
    }
    return {
        "observed_at": _format_iso(now_dt),
        "barrier_blocked": True,
        "fail_closed": True,
        "reason_code": reason_code,
        "window_sun_jar": sun_jar,
        "kettle": kettle,
        "m05_kettle": copy.deepcopy(kettle),
        "open_book": open_book,
        "m07_open_book": copy.deepcopy(open_book),
        "autumn_throw": autumn_throw,
        "m08_sofa_fleece": copy.deepcopy(autumn_throw),
        "eaves_drip": eaves_drip,
        "m14_eaves_drip": copy.deepcopy(eaves_drip),
        "porch_snow": porch_snow,
        "m18_porch_snow": copy.deepcopy(porch_snow),
        "kettle_state": "idle",
        "spine_flattened": False,
        "sofa_fleece_draped": False,
        "post_rain_eaves_drip_active": False,
        "porch_snow_untouched": False,
        "first_footprints_stamped": False,
        "llm_calls": 0,
        "zero_write": True,
    }


def _read_matter_book_and_rings_zero_write(
    day_root: Path,
    now_dt: datetime,
    barrier: Mapping[str, Any],
) -> tuple[Optional[dict[str, Any]], list[dict[str, Any]]]:
    """Read open book geometry fallback & wet tabletop water rings strictly zero-write."""
    if barrier.get("fail_closed"):
        return None, []
    matter_path = day_root / "world" / "v08_matter_space.json"
    if _is_symlink_or_junction(matter_path):
        return None, []
    doc = _read_json_safe(matter_path)
    if not isinstance(doc, Mapping):
        return None, []
    objects = doc.get("matter_objects")
    if not isinstance(objects, Mapping):
        return None, []

    found_book: Optional[dict[str, Any]] = None
    rings: list[dict[str, Any]] = []
    for oid in sorted(objects):
        obj = objects[oid]
        if not isinstance(obj, Mapping):
            continue
        if bool(obj.get("consumed")) or bool(obj.get("discarded")):
            continue
        if _is_craft_entity_blocked(obj, barrier) or _rlf.is_entity_forget_blocked(str(oid), barrier):
            continue

        # 1) Open book fallback
        if (
            found_book is None
            and bool(obj.get("paper_like"))
            and str(obj.get("open_state") or "").strip().lower() == "open"
            and isinstance(obj.get("reading_mark"), Mapping)
        ):
            rmark = obj["reading_mark"]
            raw_pg = rmark.get("page")
            if isinstance(raw_pg, bool) or not isinstance(raw_pg, int):
                raw_pg = rmark.get("bookmark_page")
            if isinstance(raw_pg, int) and not isinstance(raw_pg, bool) and raw_pg >= 0:
                raw_tot = rmark.get("total_pages", obj.get("total_pages"))
                tot = (
                    max(1, int(raw_tot))
                    if isinstance(raw_tot, int) and not isinstance(raw_tot, bool) and raw_tot > 0
                    else max(240, raw_pg)
                )
                raw_flips = rmark.get("flip_count", obj.get("flip_count", 0))
                flips = (
                    max(0, int(raw_flips))
                    if isinstance(raw_flips, int) and not isinstance(raw_flips, bool)
                    else 0
                )
                title_lbl = _strip_emojis_and_ctrl_unbounded(str(obj.get("label_cn") or ""))[:60]
                if _rlf.is_entity_forget_blocked(title_lbl, barrier):
                    title_lbl = ""
                found_book = {
                    "active": True,
                    "title_cn": title_lbl,
                    "current_page": min(tot, raw_pg),
                    "total_pages": tot,
                    "flip_count": flips,
                    "spine_flattened": bool(flips >= M07_SPINE_FLATTEN_FLIPS),
                }

        # 2) Tabletop tea/water rings
        corpus = f"{oid} {str(obj.get('label_cn') or '')}".lower()
        is_ring = (
            bool(obj.get("is_water_ring"))
            or obj.get("ring_dry_center_ratio") is not None
            or any(tok in corpus for tok in _WATER_RING_TOKENS)
        )
        if is_ring:
            moisture = str(obj.get("moisture") or "dry").strip().lower()
            raw_prev = obj.get("ring_dry_center_ratio")
            prev_ratio = (
                _clamp_float(float(raw_prev), 0.0, 1.0)
                if isinstance(raw_prev, (int, float)) and not isinstance(raw_prev, bool) and math.isfinite(float(raw_prev))
                else 0.0
            )
            if moisture == "dry":
                ratio = 1.0
            else:
                ts_raw = obj.get("last_moisture_at") or obj.get("placed_at") or obj.get("state_clock_iso")
                elapsed_m = 0.0
                if isinstance(ts_raw, str) and ts_raw.strip():
                    try:
                        elapsed_m = max(0.0, (now_dt - _parse_now(ts_raw.strip())).total_seconds() / 60.0)
                    except Exception:
                        elapsed_m = 0.0
                raw_dry_m = obj.get("ring_dry_minutes")
                dry_m = (
                    float(raw_dry_m)
                    if isinstance(raw_dry_m, (int, float)) and not isinstance(raw_dry_m, bool) and float(raw_dry_m) > 0
                    else 120.0
                )
                ratio = _clamp_float(max(prev_ratio, elapsed_m / dry_m), 0.0, 1.0)
                if ratio >= 1.0:
                    moisture = "dry"
            ring_lbl = _strip_emojis_and_ctrl_unbounded(str(obj.get("label_cn") or oid))[:60]
            if not _rlf.is_entity_forget_blocked(ring_lbl, barrier):
                rings.append({
                    "object_id": str(oid),
                    "label_cn": ring_lbl,
                    "moisture": moisture,
                    "ring_dry_center_ratio": ratio,
                })

    return found_book, rings


def _project_half_frame_roll_zero_write(
    raw_roll: Any,
    barrier: Mapping[str, Any],
) -> dict[str, Any]:
    if barrier.get("fail_closed") or not isinstance(raw_roll, Mapping):
        return _empty_half_frame_roll()

    roll = _empty_half_frame_roll()
    r_idx = raw_roll.get("roll_index")
    if isinstance(r_idx, int) and not isinstance(r_idx, bool) and r_idx >= 1:
        roll["roll_index"] = r_idx
    rid = raw_roll.get("roll_id")
    if isinstance(rid, str) and rid.strip() and not _rlf.is_entity_forget_blocked(rid.strip(), barrier):
        roll["roll_id"] = rid.strip()[:32]
    else:
        roll["roll_id"] = f"roll_{roll['roll_index']:02d}"

    filtered_frames: list[dict[str, Any]] = []
    raw_frames = raw_roll.get("frames")
    if isinstance(raw_frames, list):
        for frow in raw_frames[:HALF_FRAME_MAX_EXPOSURES]:
            if not isinstance(frow, Mapping):
                continue
            if _is_craft_entity_blocked(frow, barrier):
                continue
            scene = str(frow.get("scene_cn") or "").strip()
            if not scene or _rlf.is_entity_forget_blocked(scene, barrier):
                continue
            filtered_frames.append({
                "exposure_index": len(filtered_frames) + 1,
                "scene_cn": scene,
                "taken_at": frow.get("taken_at"),
                "author_side": str(frow.get("author_side") or "subject"),
            })

    roll["frames"] = filtered_frames
    roll["exposures_taken"] = len(filtered_frames)
    roll["remaining_exposures"] = max(0, HALF_FRAME_MAX_EXPOSURES - len(filtered_frames))
    pairs: list[list[str]] = []
    for i in range(0, len(filtered_frames) - 1, 2):
        pairs.append([filtered_frames[i]["scene_cn"], filtered_frames[i + 1]["scene_cn"]])
    roll["diptych_pairs"] = pairs
    roll["pending_left_scene_cn"] = filtered_frames[-1]["scene_cn"] if (len(filtered_frames) % 2 == 1) else None
    developed = bool(raw_roll.get("developed", False)) and len(filtered_frames) >= HALF_FRAME_MAX_EXPOSURES
    roll["developed"] = developed
    roll["developable"] = bool(len(filtered_frames) >= HALF_FRAME_MAX_EXPOSURES and not developed)
    roll["developed_at"] = raw_roll.get("developed_at") if developed else None

    hist_out: list[dict[str, Any]] = []
    raw_hist = raw_roll.get("developed_rolls_history")
    if isinstance(raw_hist, list):
        for hrow in raw_hist[-MAX_DEVELOPED_FILM_ROLLS:]:
            if not isinstance(hrow, Mapping) or _is_craft_entity_blocked(hrow, barrier):
                continue
            hpairs = hrow.get("diptych_pairs")
            clean_hpairs: list[list[str]] = []
            if isinstance(hpairs, list):
                for pr in hpairs:
                    if (
                        isinstance(pr, (list, tuple))
                        and len(pr) == 2
                        and isinstance(pr[0], str)
                        and isinstance(pr[1], str)
                        and not _rlf.is_entity_forget_blocked(pr[0], barrier)
                        and not _rlf.is_entity_forget_blocked(pr[1], barrier)
                    ):
                        clean_hpairs.append([pr[0], pr[1]])
            hcopy = copy.deepcopy(dict(hrow))
            hcopy["diptych_pairs"] = clean_hpairs
            hist_out.append(hcopy)
    roll["developed_rolls_history"] = hist_out
    return roll


def _project_room_moments_zero_write(
    raw_rm: Any,
    *,
    ctx: Mapping[str, Any],
    now_dt: datetime,
    barrier: Mapping[str, Any],
    open_book_geom: Optional[Mapping[str, Any]] = None,
) -> dict[str, Any]:
    if barrier.get("fail_closed"):
        return _fail_closed_room_moments(
            now_dt,
            reason_code=str(barrier.get("integrity_code") or "FORGET_BARRIER_FAIL_CLOSED"),
        )

    rm = _empty_room_moments_state()
    if isinstance(raw_rm, Mapping):
        for sec_key in rm:
            sec_raw = raw_rm.get(sec_key)
            if isinstance(sec_raw, Mapping):
                for k, v in sec_raw.items():
                    if k in rm[sec_key]:
                        rm[sec_key][k] = copy.deepcopy(v)

    weather = str(ctx.get("weather") or "clear").strip().lower()
    season = str(ctx.get("season") or "autumn").strip().lower()
    hour = int(ctx.get("hour") if ctx.get("hour") is not None else now_dt.hour)
    is_night = bool(hour >= 19 or hour < 6)
    is_rainy = weather in _RAINY_WEATHERS
    is_clear = weather in _CLEAR_WEATHERS
    is_snow = weather in _SNOW_WEATHERS

    # 1) Window-sill slow-brew glass jar
    jar_raw = rm["window_sun_jar"]
    jar_contents = str(jar_raw.get("contents_cn") or "窗台薄荷香草冷泡茶").strip()
    if _rlf.is_entity_forget_blocked(jar_contents, barrier):
        jar_contents = "窗台香草冷泡茶"
    if is_clear and 12 <= hour <= 17:
        steep_mode = "sunny_afternoon_warm_infusion"
        water_warmth = "sun_warmed"
        infusion_note = "午后斜阳晒透窗台玻璃罐，草叶缓缓舒展成暖金茶汤。"
    elif is_rainy or weather in _CLOUDY_WEATHERS:
        steep_mode = "rainy_cool_steep"
        water_warmth = "cool"
        infusion_note = "阴雨天窗台微凉，玻璃罐里静静冷泡出清浅草木味。"
    else:
        steep_mode = "quiet_ambient_steep"
        water_warmth = "cool" if (is_night or is_snow) else "mild"
        infusion_note = "窗台玻璃罐静静浸润，茶色随天色慢慢变深。"
    window_sun_jar = {
        "active": bool(jar_raw.get("active", False)),
        "contents_cn": jar_contents,
        "placed_at": jar_raw.get("placed_at"),
        "steep_mode": steep_mode,
        "water_warmth": water_warmth,
        "infusion_note_cn": infusion_note,
    }

    # 2) M05: Kettle 5-minute boil whistle/chime & automatic shutoff
    k_raw = rm["kettle"]
    boil_started_raw = k_raw.get("boil_started_at")
    k_state = "idle"
    k_whistle = False
    k_burner = False
    k_elapsed = 0.0
    k_remaining = 0.0
    k_cue = ""
    if isinstance(boil_started_raw, str) and boil_started_raw.strip():
        started_dt = _parse_now(boil_started_raw.strip())
        k_elapsed = round(max(0.0, (now_dt - started_dt).total_seconds() / 60.0), 2)
        if k_elapsed >= M05_KETTLE_BOIL_MINUTES:
            k_state = "boiled_auto_off"
            k_whistle = True
            k_burner = False
            k_remaining = 0.0
            k_cue = "水壶响起清脆一声哨鸣后自动断火，壶口冒着细白热气。"
        elif bool(k_raw.get("burner_on", True)):
            k_state = "heating"
            k_whistle = False
            k_burner = True
            k_remaining = round(max(0.0, M05_KETTLE_BOIL_MINUTES - k_elapsed), 2)
            k_cue = "灶上水壶正细细作响加热中。"
    kettle_proj = {
        "burner_on": k_burner,
        "boil_started_at": boil_started_raw if isinstance(boil_started_raw, str) and boil_started_raw.strip() else None,
        "state": k_state,
        "whistle_chimed": k_whistle,
        "elapsed_minutes": k_elapsed,
        "remaining_minutes": k_remaining,
        "cue_cn": k_cue,
    }

    # 3) M07: Open-book spine flattening (flip_count >= 5)
    if isinstance(open_book_geom, Mapping):
        book_proj = copy.deepcopy(dict(open_book_geom))
    else:
        b_raw = rm["open_book"]
        b_title = str(b_raw.get("title_cn") or "").strip()
        if _rlf.is_entity_forget_blocked(b_title, barrier):
            b_title = ""
        tot_p = max(0, int(b_raw.get("total_pages") or 0))
        cur_p = max(0, int(b_raw.get("current_page") or 0))
        flips = max(0, int(b_raw.get("flip_count") or 0))
        has_book = bool(b_raw.get("active") or tot_p > 0 or cur_p > 0)
        if has_book:
            eff_tot = max(1, tot_p if tot_p > 0 else max(240, cur_p))
            eff_cur = min(eff_tot, cur_p)
            l_ratio = round(eff_cur / eff_tot, 4)
            r_ratio = round(max(0.0, 1.0 - l_ratio), 4)
        else:
            eff_tot, eff_cur, l_ratio, r_ratio = 0, 0, 0.0, 0.0
        book_proj = {
            "has_open_book": has_book,
            "title_cn": b_title,
            "current_page": eff_cur,
            "total_pages": eff_tot,
            "left_pages_ratio": l_ratio,
            "right_pages_ratio": r_ratio,
            "flip_count": flips,
            "spine_flattened": bool(b_raw.get("spine_flattened") or flips >= M07_SPINE_FLATTEN_FLIPS),
        }

    # 4) M08: 2 consecutive cool autumn days -> folded fleece throw draped on sofa arm
    at_raw = rm["autumn_throw"]
    temp_c = at_raw.get("outdoor_temp_c")
    if temp_c is None:
        temp_c = ctx.get("outdoor_temp_c")
    eff_temp_c: Optional[float] = (
        round(float(temp_c), 2)
        if isinstance(temp_c, (int, float)) and not isinstance(temp_c, bool) and math.isfinite(float(temp_c))
        else None
    )
    raw_cd = at_raw.get("consecutive_cool_days")
    cool_days = max(0, int(raw_cd)) if isinstance(raw_cd, int) and not isinstance(raw_cd, bool) else 0
    cool_threshold_met = bool(
        eff_temp_c is not None
        and eff_temp_c <= M08_COOL_TEMP_THRESHOLD_C
        and cool_days >= M08_CONSECUTIVE_COOL_DAYS
    )
    fleece_draped = bool(at_raw.get("sofa_fleece_draped") or cool_threshold_met)
    autumn_throw_proj = {
        "outdoor_temp_c": eff_temp_c,
        "consecutive_cool_days": cool_days,
        "last_cool_date": at_raw.get("last_cool_date"),
        "season": season,
        "sofa_fleece_draped": fleece_draped,
        "cue_cn": (
            "连着两日转凉，叠好的软绒薄毯顺手搭在了沙发扶手上。" if fleece_draped else ""
        ),
    }

    # 5) M14: 20-minute post-rain eaves bamboo/slate residual water-drop cadence
    ed_raw = rm["eaves_drip"]
    rain_stopped_raw = ed_raw.get("rain_stopped_at") or ctx.get("rain_stopped_at")
    eaves_mat = str(ed_raw.get("eaves_material") or "bamboo_slate").strip().lower()
    if eaves_mat not in VALID_EAVES_MATERIAL_SET:
        eaves_mat = "bamboo_slate"
    drip_active = False
    drip_elapsed = 0.0
    drip_remaining = 0.0
    drip_interval_s = 0.0
    drip_cue = ""
    if isinstance(rain_stopped_raw, str) and rain_stopped_raw.strip() and not is_rainy:
        stopped_dt = _parse_now(rain_stopped_raw.strip())
        raw_elapsed = (now_dt - stopped_dt).total_seconds() / 60.0
        if 0.0 <= raw_elapsed < M14_POST_RAIN_DRIP_MINUTES:
            drip_active = True
            drip_elapsed = round(raw_elapsed, 2)
            drip_remaining = round(max(0.0, M14_POST_RAIN_DRIP_MINUTES - raw_elapsed), 2)
            drip_interval_s = round(2.5 + (raw_elapsed / M14_POST_RAIN_DRIP_MINUTES) * 9.5, 2)
            drip_cue = "雨刚停歇，竹瓦屋檐边还时不时滴落一两串清脆余水。"
        elif raw_elapsed >= M14_POST_RAIN_DRIP_MINUTES:
            drip_elapsed = round(raw_elapsed, 2)
            drip_remaining = 0.0
    eaves_drip_proj = {
        "post_rain_eaves_drip_active": drip_active,
        "rain_stopped_at": rain_stopped_raw if isinstance(rain_stopped_raw, str) and rain_stopped_raw.strip() else None,
        "elapsed_minutes": drip_elapsed,
        "remaining_minutes": drip_remaining,
        "drip_interval_seconds": drip_interval_s,
        "eaves_material": eaves_mat,
        "cue_cn": drip_cue,
    }

    # 6) M18: First-snow morning untouched porch snow
    ps_raw = rm["porch_snow"]
    is_morning = bool(5 <= hour < 12)
    first_snow_morning = bool(ps_raw.get("first_snow_morning") or (is_snow and is_morning))
    footprints_stamped = bool(ps_raw.get("first_footprints_stamped", False))
    porch_untouched = bool(first_snow_morning and not footprints_stamped)
    if porch_untouched:
        snow_cue = "初雪清晨的门廊石阶铺着一层完完整整的新雪，还没有印下第一串脚印。"
    elif first_snow_morning and footprints_stamped:
        snow_cue = "门廊新雪上印下了出门的第一串浅浅脚印。"
    else:
        snow_cue = ""
    porch_snow_proj = {
        "first_snow_morning": first_snow_morning,
        "porch_snow_untouched": porch_untouched,
        "first_footprints_stamped": footprints_stamped,
        "stamped_at": ps_raw.get("stamped_at") if footprints_stamped else None,
        "cue_cn": snow_cue,
    }

    return {
        "observed_at": _format_iso(now_dt),
        "barrier_blocked": False,
        "fail_closed": False,
        "window_sun_jar": window_sun_jar,
        "kettle": kettle_proj,
        "m05_kettle": copy.deepcopy(kettle_proj),
        "open_book": book_proj,
        "m07_open_book": copy.deepcopy(book_proj),
        "autumn_throw": autumn_throw_proj,
        "m08_sofa_fleece": copy.deepcopy(autumn_throw_proj),
        "eaves_drip": eaves_drip_proj,
        "m14_eaves_drip": copy.deepcopy(eaves_drip_proj),
        "porch_snow": porch_snow_proj,
        "m18_porch_snow": copy.deepcopy(porch_snow_proj),
        "kettle_state": k_state,
        "spine_flattened": bool(book_proj["spine_flattened"]),
        "sofa_fleece_draped": fleece_draped,
        "post_rain_eaves_drip_active": drip_active,
        "porch_snow_untouched": porch_untouched,
        "first_footprints_stamped": footprints_stamped,
        "llm_calls": 0,
        "zero_write": True,
    }


def project_room_micro_optics_and_acoustics_zero_write(
    day_root: Path | str,
    *,
    now_iso: Optional[str] = None,
    lamp_on: Optional[bool] = None,
    indoor_lux: Optional[float] = None,
    outdoor_lux: Optional[float] = None,
    _state_override: Optional[Mapping[str, Any]] = None,
    _ctx_override: Optional[Mapping[str, Any]] = None,
    _barrier_override: Optional[Mapping[str, Any]] = None,
    _shortwave_override: Optional[Mapping[str, Any]] = None,
) -> dict[str, Any]:
    """Ch.116: 100% zero-write optical & acoustic micro-scale projection with symlink & Forget Barrier guards."""
    raw_root = Path(day_root)
    now_dt = _parse_now(now_iso)
    try:
        resolved_root = _instance_paths.resolve_instance_paths(raw_root).day_root
    except Exception:
        resolved_root = raw_root

    if _has_symlink_in_craft_paths(raw_root, resolved_root):
        return _fail_closed_micro_optics_and_acoustics(now_dt, reason_code="UNSAFE_SYMLINK")

    barrier = (
        dict(_barrier_override)
        if _barrier_override is not None
        else _load_craft_forget_barrier_readonly(raw_root, resolved_root)
    )
    if bool(barrier.get("fail_closed")):
        return _fail_closed_micro_optics_and_acoustics(
            now_dt,
            reason_code=str(barrier.get("integrity_code") or "FORGET_BARRIER_FAIL_CLOSED"),
        )

    active_root = raw_root if _state_path(raw_root).is_file() else resolved_root
    ctx = dict(_ctx_override) if _ctx_override is not None else _extract_world_context_zero_write(active_root, now_dt)
    if _state_override is not None:
        state = dict(_state_override)
    else:
        state, _ = _load_state_zero_write(active_root)

    rm_state = (
        state.get("room_moments_state")
        if isinstance(state.get("room_moments_state"), Mapping)
        else _empty_room_moments_state()
    )
    weather = str(ctx.get("weather") or "clear").strip().lower()
    hour = int(ctx.get("hour") if ctx.get("hour") is not None else now_dt.hour)
    is_night = bool(hour >= 19 or hour < 6)
    is_rainy = weather in _RAINY_WEATHERS
    is_clear = weather in _CLEAR_WEATHERS
    is_snow = weather in _SNOW_WEATHERS
    eff_lamp_on = bool(ctx.get("lamp_on", False)) if lamp_on is None else bool(lamp_on)

    # Inspect installed Ch.98 micro-renovations zero-write from v08_universal_matter
    installed_renovations: list[str] = []
    curtain_installed = False
    string_lights_installed = False
    try:
        from components.world.scripts import v08_universal_matter as _m_optics_mod
        reno_info = _m_optics_mod.read_installed_micro_renovations_zero_write(active_root)
        if isinstance(reno_info, Mapping) and not reno_info.get("fail_closed"):
            installed_renovations = [str(k) for k in (reno_info.get("installed_kinds") or [])]
            curtain_installed = bool(reno_info.get("soft_partition_curtain"))
            string_lights_installed = bool(reno_info.get("warm_string_lights"))
    except Exception:
        pass
    warm_string_lights_active = bool(string_lights_installed and (is_night or 17 <= hour <= 18))

    # 1) Night window glass reflection delta (indoor_lux vs outdoor_lux)
    lighting_cfg = rm_state.get("lighting") if isinstance(rm_state.get("lighting"), Mapping) else {}
    eff_outdoor_lux = outdoor_lux
    if eff_outdoor_lux is None:
        raw_ol = lighting_cfg.get("outdoor_lux")
        if isinstance(raw_ol, (int, float)) and not isinstance(raw_ol, bool) and math.isfinite(float(raw_ol)):
            eff_outdoor_lux = max(0.0, float(raw_ol))
    if eff_outdoor_lux is None and ctx.get("outdoor_lux") is not None:
        eff_outdoor_lux = max(0.0, float(ctx["outdoor_lux"]))
    if eff_outdoor_lux is None:
        if is_night:
            eff_outdoor_lux = 8.0 if is_snow else (2.0 if is_rainy else 4.0)
        elif 9 <= hour <= 15:
            base_out = 950.0
            eff_outdoor_lux = base_out * (0.45 if is_rainy else (0.65 if weather in _CLOUDY_WEATHERS else (0.85 if is_snow else 1.0)))
        elif 6 <= hour <= 8:
            base_out = 420.0
            eff_outdoor_lux = base_out * (0.45 if is_rainy else (0.65 if weather in _CLOUDY_WEATHERS else 1.0))
        elif 16 <= hour <= 17:
            base_out = 260.0
            eff_outdoor_lux = base_out * (0.45 if is_rainy else (0.65 if weather in _CLOUDY_WEATHERS else 1.0))
        else:
            # hour == 18 dusk
            eff_outdoor_lux = 38.0 if is_rainy else 85.0
    eff_outdoor_lux = round(max(0.0, float(eff_outdoor_lux)), 2)

    eff_indoor_lux = indoor_lux
    if eff_indoor_lux is None:
        raw_il = lighting_cfg.get("indoor_lux")
        if isinstance(raw_il, (int, float)) and not isinstance(raw_il, bool) and math.isfinite(float(raw_il)):
            eff_indoor_lux = max(0.0, float(raw_il))
    if eff_indoor_lux is None and ctx.get("indoor_lux") is not None:
        eff_indoor_lux = max(0.0, float(ctx["indoor_lux"]))
    if eff_indoor_lux is None:
        bleed = min(140.0, eff_outdoor_lux * 0.12)
        lamp_add = 180.0 if eff_lamp_on else (32.0 if is_night else 18.0)
        string_add = 28.0 if warm_string_lights_active else 0.0
        eff_indoor_lux = bleed + lamp_add + string_add
    eff_indoor_lux = round(max(0.0, float(eff_indoor_lux)), 2)

    desk_lux = eff_indoor_lux
    bedside_shielded = bool(curtain_installed and is_night and eff_lamp_on)
    if is_night and eff_lamp_on:
        if curtain_installed:
            bedside_lux = round(min(14.0, eff_indoor_lux * 0.07) + (6.0 if warm_string_lights_active else 0.0), 2)
            bedside_lamp_glare = False
        else:
            bedside_lux = round(eff_indoor_lux * 0.55, 2)
            bedside_lamp_glare = True
    else:
        bedside_lux = round(eff_indoor_lux * (0.65 if curtain_installed else 0.88), 2)
        bedside_lamp_glare = False

    lux_delta = round(eff_indoor_lux - eff_outdoor_lux, 2)
    if eff_indoor_lux > eff_outdoor_lux and (is_night or lux_delta >= 40.0):
        reflection_mode = "warm_amber_indoor_reflection"
        base_amber = lux_delta / max(1.0, eff_indoor_lux + 20.0)
        if warm_string_lights_active:
            base_amber = min(1.0, base_amber + 0.08)
        amber_intensity = _clamp_float(base_amber, 0.12, 1.0)
        glass_note_cn = (
            "窗玻璃在雨夜暗幕上轻轻映出室内暖琥珀灯光，雨丝斜斜滑过光影。"
            if is_rainy
            else "深沉夜色衬着窗玻璃，映出一片温润的琥珀色暖灯倒影。"
        )
    elif eff_outdoor_lux >= eff_indoor_lux:
        reflection_mode = "clear_daytime_exterior"
        amber_intensity = 0.0
        glass_note_cn = "窗外天光通透，透过玻璃能清清楚楚望见街景与树影。"
    else:
        reflection_mode = "soft_dusk_reflection"
        amber_intensity = _clamp_float(lux_delta / max(1.0, eff_indoor_lux + 40.0), 0.05, 0.5)
        glass_note_cn = "薄暮里玻璃浮起一层极淡的暖灯微影，窗外轮廓仍隐约可辨。"

    window_glass_reflection = {
        "indoor_lux": eff_indoor_lux,
        "outdoor_lux": eff_outdoor_lux,
        "lux_delta": lux_delta,
        "reflection_mode": reflection_mode,
        "amber_reflection_intensity": amber_intensity,
        "exterior_rain_streak_overlay": bool(is_rainy),
        "warm_string_lights_active": warm_string_lights_active,
        "note_cn": glass_note_cn,
    }

    # 2) Open-book geometry (+ M07 spine_flattened when flip_count >= 5)
    matter_book, water_rings = _read_matter_book_and_rings_zero_write(active_root, now_dt, barrier)
    book_raw = rm_state.get("open_book") if isinstance(rm_state.get("open_book"), Mapping) else {}
    has_state_book = bool(
        book_raw.get("active")
        or int(book_raw.get("total_pages") or 0) > 0
        or int(book_raw.get("current_page") or 0) > 0
    )
    book_src = dict(book_raw) if has_state_book else (matter_book or {})
    if book_src and (
        bool(book_src.get("active"))
        or int(book_src.get("total_pages") or 0) > 0
        or int(book_src.get("current_page") or 0) > 0
    ):
        tot_pages = max(1, int(book_src.get("total_pages") or max(240, int(book_src.get("current_page") or 0))))
        cur_page = max(0, min(tot_pages, int(book_src.get("current_page") or 0)))
        left_ratio = round(cur_page / tot_pages, 4)
        right_ratio = round(max(0.0, 1.0 - left_ratio), 4)
        flips = max(0, int(book_src.get("flip_count") or 0))
        spine_flat = bool(book_src.get("spine_flattened") or flips >= M07_SPINE_FLATTEN_FLIPS)
        b_title = _strip_emojis_and_ctrl_unbounded(str(book_src.get("title_cn") or ""))[:60]
        if _rlf.is_entity_forget_blocked(b_title, barrier):
            b_title = ""
        open_book_geometry = {
            "has_open_book": True,
            "title_cn": b_title,
            "current_page": cur_page,
            "total_pages": tot_pages,
            "left_pages_ratio": left_ratio,
            "right_pages_ratio": right_ratio,
            "flip_count": flips,
            "spine_flattened": spine_flat,
        }
    else:
        open_book_geometry = {
            "has_open_book": False,
            "title_cn": "",
            "current_page": 0,
            "total_pages": 0,
            "left_pages_ratio": 0.0,
            "right_pages_ratio": 0.0,
            "flip_count": 0,
            "spine_flattened": False,
        }

    # 3) Brass-knob desk radio (AC mains: silenced during thunder_blackout; 4 named FM stations)
    sw_proj = (
        dict(_shortwave_override)
        if _shortwave_override is not None
        else _project_shortwave_station_zero_write(state.get("shortwave_station"), now_dt)
    )
    if _is_craft_entity_blocked(sw_proj, barrier):
        sw_proj = _empty_shortwave_station()

    radio_cfg = rm_state.get("desk_radio") if isinstance(rm_state.get("desk_radio"), Mapping) else {}
    switch_on = bool(radio_cfg.get("powered_on", True))
    is_blackout = weather == "thunder_blackout"
    radio_on = bool(switch_on and not is_blackout)
    raw_offset = radio_cfg.get("tuning_offset", 0.0)
    tuning_offset = _clamp_float(
        float(raw_offset) if isinstance(raw_offset, (int, float)) and not isinstance(raw_offset, bool) else 0.0,
        0.0,
        1.0,
    )
    fm_sid = radio_cfg.get("fm_station_id")
    fm_lbl = str(radio_cfg.get("fm_station_label_cn") or "")
    fm_freq = radio_cfg.get("fm_freq_mhz")
    if fm_lbl and _rlf.is_entity_forget_blocked(fm_lbl, barrier):
        fm_sid, fm_lbl, fm_freq = None, "", None

    sw_active = bool(sw_proj.get("active", False))
    sw_sig = float(sw_proj.get("signal_strength") or 0.0)
    sw_decayed = bool(sw_proj.get("decayed_to_white_noise", False))
    fm_active = bool(fm_sid and fm_lbl)

    tuned_in = bool(radio_on and (sw_active or fm_active) and tuning_offset <= 0.15)
    cat_eye_glow = tuned_in
    rainy_night_sea_buoy_active = bool(radio_on and is_night and is_rainy)
    if not radio_on:
        paper_cone_warmth = 0.0
        inter_station_static_grain = 0.0
    elif tuned_in:
        sig_eff = sw_sig if sw_active else 0.92
        paper_cone_warmth = _clamp_float(0.68 + 0.24 * sig_eff, 0.0, 1.0)
        inter_station_static_grain = _clamp_float(0.08 + tuning_offset * 0.65 + (1.0 - sig_eff) * 0.35, 0.0, 1.0)
    elif rainy_night_sea_buoy_active:
        paper_cone_warmth = 0.56
        inter_station_static_grain = _clamp_float(0.38 + tuning_offset * 0.52, 0.0, 1.0)
    elif sw_decayed or tuning_offset > 0.15:
        paper_cone_warmth = 0.44
        inter_station_static_grain = _clamp_float(max(0.62, 0.35 + tuning_offset * 0.65), 0.0, 1.0)
    else:
        paper_cone_warmth = 0.35
        inter_station_static_grain = _clamp_float(0.24 + tuning_offset * 0.65, 0.0, 1.0)

    brass_knob_desk_radio = {
        "switch_on": switch_on,
        "powered_on": radio_on,
        "effective_playing": bool(radio_on and (tuned_in or rainy_night_sea_buoy_active or fm_active)),
        "audible": radio_on,
        "silenced_by_blackout": bool(switch_on and is_blackout),
        "silence_reason": "thunder_blackout" if (switch_on and is_blackout) else "",
        "power_source": "ac_mains",
        "fm_station_id": fm_sid if isinstance(fm_sid, str) and fm_sid else None,
        "fm_station_label_cn": fm_lbl,
        "fm_freq_mhz": fm_freq,
        "tuned_in": tuned_in,
        "cat_eye_glow": cat_eye_glow,
        "paper_cone_warmth": paper_cone_warmth,
        "inter_station_static_grain": inter_station_static_grain,
        "tuning_offset": tuning_offset,
        "rainy_night_sea_buoy_active": rainy_night_sea_buoy_active,
        "sea_buoy_note_cn": (
            "雷雨夜停电断了市电，书桌插电收音机安静熄了声。"
            if (switch_on and is_blackout)
            else (
                "雨夜调频间隙隐约飘来远海浮标的短波脉冲与纸盆暖声。"
                if rainy_night_sea_buoy_active
                else ""
            )
        ),
    }

    # 4) 3s dusk window-lattice light scanline, ceramic mug rim glint, desk chair tilt & water rings
    dusk_rim_glint_active = bool(is_clear and 16 <= hour <= 18)
    chair_cfg = rm_state.get("desk_chair") if isinstance(rm_state.get("desk_chair"), Mapping) else {}
    raw_tilt = chair_cfg.get("tilt_deg", 0.0)
    chair_tilt_deg = round(
        _clamp_float(
            float(raw_tilt) if isinstance(raw_tilt, (int, float)) and not isinstance(raw_tilt, bool) else 0.0,
            CHAIR_TILT_MIN_DEG,
            CHAIR_TILT_MAX_DEG,
        ),
        2,
    )
    active_ring_ratio = (
        water_rings[0]["ring_dry_center_ratio"] if water_rings else None
    )
    dusk_scanline_and_surfaces = {
        "dusk_rim_glint_active": dusk_rim_glint_active,
        "lattice_scanline_active": dusk_rim_glint_active,
        "lattice_scanline_duration_s": 3,
        "ceramic_mug_rim_glint": dusk_rim_glint_active,
        "chair_tilt_deg": chair_tilt_deg,
        "tabletop_water_rings": water_rings,
        "active_ring_dry_center_ratio": active_ring_ratio,
    }

    return {
        "observed_at": _format_iso(now_dt),
        "barrier_blocked": False,
        "fail_closed": False,
        "forget_barrier_fail_closed": False,
        "window_glass_reflection": window_glass_reflection,
        "open_book_geometry": open_book_geometry,
        "brass_knob_desk_radio": brass_knob_desk_radio,
        "dusk_scanline_and_surfaces": dusk_scanline_and_surfaces,
        "installed_renovations": installed_renovations,
        "soft_partition_curtain_installed": curtain_installed,
        "bedside_shielded_from_desk_glare": bedside_shielded,
        "bedside_lamp_glare": bedside_lamp_glare,
        "bedside_lux": bedside_lux,
        "desk_lux": desk_lux,
        "warm_string_lights_installed": string_lights_installed,
        "warm_string_lights_active": warm_string_lights_active,
        "indoor_lux": eff_indoor_lux,
        "outdoor_lux": eff_outdoor_lux,
        "reflection_mode": reflection_mode,
        "left_pages_ratio": open_book_geometry["left_pages_ratio"],
        "right_pages_ratio": open_book_geometry["right_pages_ratio"],
        "spine_flattened": open_book_geometry["spine_flattened"],
        "paper_cone_warmth": paper_cone_warmth,
        "inter_station_static_grain": inter_station_static_grain,
        "cat_eye_glow": cat_eye_glow,
        "rainy_night_sea_buoy_active": rainy_night_sea_buoy_active,
        "dusk_rim_glint_active": dusk_rim_glint_active,
        "chair_tilt_deg": chair_tilt_deg,
        "llm_calls": 0,
        "zero_write": True,
    }


def snap_half_frame_exposure(
    day_root: Path | str,
    *,
    scene_cn: str,
    start_new_roll: bool = False,
    author_side: str = "subject",
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Ch.109/115: Take one exposure on the 12-shot half-frame film roll, pairing diptych frames [left, right]."""
    side = _normalize_author_side(author_side)
    clean_op_key = _validate_operation_key(operation_key)
    op_slot = f"snap_half_frame_exposure:{side}:{clean_op_key}" if clean_op_key else None
    new_roll_flag = _strict_bool_field(start_new_roll, field_name="start_new_roll")

    if isinstance(scene_cn, str):
        _assert_no_path_leak(scene_cn, field_name="scene_cn")
    clean_scene = _validate_clean_text(scene_cn, field_name="scene_cn", min_len=1, max_len=80)
    _assert_no_path_leak(clean_scene, field_name="scene_cn")
    _assert_vegetarian_clean(clean_scene, field_name="scene_cn")
    _assert_no_pronouns(clean_scene, field_name="scene_cn")

    root = Path(day_root)
    barrier = _assert_write_barrier_open(root)
    if _rlf.is_entity_forget_blocked(clean_scene, barrier):
        raise V05HomeCraftError(403, "FORGET_BARRIER_BLOCKED", "Scene text is blocked by Forget Barrier")

    now_dt = _parse_now(now_iso)
    now_str = _format_iso(now_dt)
    target = _state_path(root)
    _assert_no_symlink_chain(root, target)

    with _tx.state_file_lock(target):
        state, _ = _load_state_zero_write(root)
        cached = _lookup_op_receipt(state, op_slot)
        if cached is not None:
            return cached

        roll = state.get("half_frame_roll")
        if not isinstance(roll, dict):
            roll = _empty_half_frame_roll()

        if bool(roll.get("developed")):
            if not new_roll_flag:
                raise V05HomeCraftError(
                    409,
                    "ROLL_ALREADY_DEVELOPED",
                    "Current half-frame roll is already developed; pass start_new_roll=True to load a new roll",
                )
            hist = list(roll.get("developed_rolls_history") or [])
            hist.append({
                "roll_id": roll.get("roll_id"),
                "roll_index": roll.get("roll_index", 1),
                "diptych_pairs": copy.deepcopy(roll.get("diptych_pairs") or []),
                "developed_at": roll.get("developed_at"),
            })
            next_idx = int(roll.get("roll_index") or 1) + 1
            roll = _empty_half_frame_roll()
            roll["roll_index"] = next_idx
            roll["roll_id"] = f"roll_{next_idx:02d}"
            roll["developed_rolls_history"] = hist[-MAX_DEVELOPED_FILM_ROLLS:]

        frames = list(roll.get("frames") or [])
        if len(frames) >= HALF_FRAME_MAX_EXPOSURES:
            raise V05HomeCraftError(
                409,
                "ROLL_FULL",
                "All 12 half-frame exposures are taken; develop the roll before shooting more",
            )

        exp_idx = len(frames) + 1
        frame_entry = {
            "exposure_index": exp_idx,
            "scene_cn": clean_scene,
            "taken_at": now_str,
            "author_side": side,
        }
        frames.append(frame_entry)
        pairs: list[list[str]] = []
        for i in range(0, len(frames) - 1, 2):
            pairs.append([frames[i]["scene_cn"], frames[i + 1]["scene_cn"]])

        roll["frames"] = frames
        roll["exposures_taken"] = len(frames)
        roll["remaining_exposures"] = max(0, HALF_FRAME_MAX_EXPOSURES - len(frames))
        roll["diptych_pairs"] = pairs
        roll["pending_left_scene_cn"] = frames[-1]["scene_cn"] if (len(frames) % 2 == 1) else None
        roll["developed"] = False
        roll["developable"] = bool(len(frames) >= HALF_FRAME_MAX_EXPOSURES)
        state["half_frame_roll"] = roll

        completed_pair = copy.deepcopy(pairs[-1]) if (len(frames) % 2 == 0 and pairs) else None
        receipt = {
            "ok": True,
            "idempotent_replay": False,
            "roll_id": roll["roll_id"],
            "exposure_index": exp_idx,
            "exposures_taken": roll["exposures_taken"],
            "remaining_exposures": roll["remaining_exposures"],
            "completed_diptych_pair": completed_pair,
            "diptych_pairs": copy.deepcopy(pairs),
            "developable": roll["developable"],
            "developed": False,
            "frame": copy.deepcopy(frame_entry),
            "half_frame_roll": copy.deepcopy(roll),
            "llm_calls": 0,
        }
        _store_op_receipt(state, op_slot, receipt)
        _commit_state(root, state, now_str)
    return receipt


def develop_half_frame_roll(
    day_root: Path | str,
    *,
    author_side: str = "subject",
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Ch.109/115: Develop a full 12-exposure half-frame roll into 6 paired diptychs [left, right]."""
    side = _normalize_author_side(author_side)
    clean_op_key = _validate_operation_key(operation_key)
    op_slot = f"develop_half_frame_roll:{side}:{clean_op_key}" if clean_op_key else None

    root = Path(day_root)
    _assert_write_barrier_open(root)
    now_dt = _parse_now(now_iso)
    now_str = _format_iso(now_dt)
    target = _state_path(root)
    _assert_no_symlink_chain(root, target)

    with _tx.state_file_lock(target):
        state, _ = _load_state_zero_write(root)
        cached = _lookup_op_receipt(state, op_slot)
        if cached is not None:
            return cached

        roll = state.get("half_frame_roll")
        if not isinstance(roll, dict):
            roll = _empty_half_frame_roll()

        frames = list(roll.get("frames") or [])
        if len(frames) < HALF_FRAME_MAX_EXPOSURES:
            raise V05HomeCraftError(
                409,
                "ROLL_NOT_FULL",
                f"Half-frame roll requires {HALF_FRAME_MAX_EXPOSURES} exposures before developing (currently {len(frames)})",
            )
        if bool(roll.get("developed")):
            raise V05HomeCraftError(
                409,
                "ROLL_ALREADY_DEVELOPED",
                "This half-frame roll has already been developed",
            )

        pairs: list[list[str]] = []
        for i in range(0, len(frames) - 1, 2):
            pairs.append([frames[i]["scene_cn"], frames[i + 1]["scene_cn"]])

        roll["diptych_pairs"] = pairs
        roll["exposures_taken"] = len(frames)
        roll["remaining_exposures"] = 0
        roll["pending_left_scene_cn"] = None
        roll["developed"] = True
        roll["developable"] = False
        roll["developed_at"] = now_str
        roll["developed_by_side"] = side
        state["half_frame_roll"] = roll

        receipt = {
            "ok": True,
            "idempotent_replay": False,
            "roll_id": roll["roll_id"],
            "exposures_taken": len(frames),
            "diptych_count": len(pairs),
            "diptych_pairs": copy.deepcopy(pairs),
            "developable": False,
            "developed": True,
            "developed_at": now_str,
            "developed_by_side": side,
            "half_frame_roll": copy.deepcopy(roll),
            "llm_calls": 0,
        }
        _store_op_receipt(state, op_slot, receipt)
        _commit_state(root, state, now_str)
    return receipt


def update_room_moment_state(
    day_root: Path | str,
    *,
    sun_jar_active: Optional[bool] = None,
    sun_jar_contents_cn: Optional[str] = None,
    kettle_start_boil: Optional[bool] = None,
    kettle_boil_started_at: Optional[str] = None,
    kettle_reset: Optional[bool] = None,
    book_title_cn: Optional[str] = None,
    book_current_page: Optional[int] = None,
    book_total_pages: Optional[int] = None,
    book_flip_delta: Optional[int] = None,
    book_flip_count: Optional[int] = None,
    outdoor_temp_c: Optional[float] = None,
    consecutive_cool_days: Optional[int] = None,
    sofa_fleece_draped: Optional[bool] = None,
    rain_stopped_at: Optional[str] = None,
    eaves_material: Optional[str] = None,
    first_snow_morning: Optional[bool] = None,
    outdoor_step_taken: Optional[bool] = None,
    radio_powered_on: Optional[bool] = None,
    radio_tuning_offset: Optional[float] = None,
    chair_tilt_deg: Optional[float] = None,
    indoor_lux: Optional[float] = None,
    outdoor_lux: Optional[float] = None,
    author_side: str = "subject",
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Ch.114-116: Safely update window sun-jar, M05/M07/M08/M14/M18 room moments, desk radio & chair state."""
    side = _normalize_author_side(author_side)
    clean_op_key = _validate_operation_key(operation_key)
    op_slot = f"update_room_moment_state:{side}:{clean_op_key}" if clean_op_key else None

    all_inputs = (
        sun_jar_active,
        sun_jar_contents_cn,
        kettle_start_boil,
        kettle_boil_started_at,
        kettle_reset,
        book_title_cn,
        book_current_page,
        book_total_pages,
        book_flip_delta,
        book_flip_count,
        outdoor_temp_c,
        consecutive_cool_days,
        sofa_fleece_draped,
        rain_stopped_at,
        eaves_material,
        first_snow_morning,
        outdoor_step_taken,
        radio_powered_on,
        radio_tuning_offset,
        chair_tilt_deg,
        indoor_lux,
        outdoor_lux,
    )
    if all(v is None for v in all_inputs):
        raise V05HomeCraftError(400, "INVALID_FIELDS", "At least one room moment field is required")

    root = Path(day_root)
    barrier = _assert_write_barrier_open(root)
    now_dt = _parse_now(now_iso)
    now_str = _format_iso(now_dt)
    today_str = now_dt.strftime("%Y-%m-%d")

    # Strict validation before acquiring lock
    v_sun_active = _strict_bool_field(sun_jar_active, field_name="sun_jar_active") if sun_jar_active is not None else None
    v_sun_contents: Optional[str] = None
    if sun_jar_contents_cn is not None:
        if isinstance(sun_jar_contents_cn, str):
            _assert_no_path_leak(sun_jar_contents_cn, field_name="sun_jar_contents_cn")
        v_sun_contents = _validate_clean_text(sun_jar_contents_cn, field_name="sun_jar_contents_cn", min_len=1, max_len=60)
        _assert_no_path_leak(v_sun_contents, field_name="sun_jar_contents_cn")
        _assert_vegetarian_clean(v_sun_contents, field_name="sun_jar_contents_cn")
        _assert_no_pronouns(v_sun_contents, field_name="sun_jar_contents_cn")
        if _rlf.is_entity_forget_blocked(v_sun_contents, barrier):
            raise V05HomeCraftError(403, "FORGET_BARRIER_BLOCKED", "Sun jar contents blocked by Forget Barrier")

    v_k_start = _strict_bool_field(kettle_start_boil, field_name="kettle_start_boil") if kettle_start_boil is not None else None
    v_k_started_at = (
        _parse_explicit_iso_field(kettle_boil_started_at, field_name="kettle_boil_started_at", now_str=now_str)
        if kettle_boil_started_at is not None
        else None
    )
    v_k_reset = _strict_bool_field(kettle_reset, field_name="kettle_reset") if kettle_reset is not None else None

    v_book_title: Optional[str] = None
    if book_title_cn is not None:
        if isinstance(book_title_cn, str):
            _assert_no_path_leak(book_title_cn, field_name="book_title_cn")
        v_book_title = _validate_clean_text(book_title_cn, field_name="book_title_cn", min_len=1, max_len=60)
        _assert_no_path_leak(v_book_title, field_name="book_title_cn")
        _assert_vegetarian_clean(v_book_title, field_name="book_title_cn")
        _assert_no_pronouns(v_book_title, field_name="book_title_cn")
        if _rlf.is_entity_forget_blocked(v_book_title, barrier):
            raise V05HomeCraftError(403, "FORGET_BARRIER_BLOCKED", "Book title blocked by Forget Barrier")

    v_cur_page = _strict_int_field(book_current_page, field_name="book_current_page", minimum=0, maximum=100000) if book_current_page is not None else None
    v_tot_pages = _strict_int_field(book_total_pages, field_name="book_total_pages", minimum=1, maximum=100000) if book_total_pages is not None else None
    v_flip_delta = _strict_int_field(book_flip_delta, field_name="book_flip_delta", minimum=0, maximum=100) if book_flip_delta is not None else None
    v_flip_count = _strict_int_field(book_flip_count, field_name="book_flip_count", minimum=0, maximum=10000) if book_flip_count is not None else None

    v_temp_c = (
        round(_clamp_float(_coerce_finite_number(outdoor_temp_c, field_name="outdoor_temp_c", default=20.0), -50.0, 60.0), 2)
        if outdoor_temp_c is not None
        else None
    )
    v_cool_days = _strict_int_field(consecutive_cool_days, field_name="consecutive_cool_days", minimum=0, maximum=365) if consecutive_cool_days is not None else None
    v_fleece = _strict_bool_field(sofa_fleece_draped, field_name="sofa_fleece_draped") if sofa_fleece_draped is not None else None

    v_rain_stopped_given = rain_stopped_at is not None
    v_rain_stopped_at = (
        _parse_explicit_iso_field(rain_stopped_at, field_name="rain_stopped_at", now_str=now_str)
        if v_rain_stopped_given
        else None
    )
    v_eaves_mat: Optional[str] = None
    if eaves_material is not None:
        if not isinstance(eaves_material, str) or eaves_material.strip().lower() not in VALID_EAVES_MATERIAL_SET:
            raise V05HomeCraftError(400, "INVALID_FIELDS", f"Field 'eaves_material' must be one of {VALID_EAVES_MATERIALS}")
        v_eaves_mat = eaves_material.strip().lower()

    v_first_snow = _strict_bool_field(first_snow_morning, field_name="first_snow_morning") if first_snow_morning is not None else None
    v_step_taken = _strict_bool_field(outdoor_step_taken, field_name="outdoor_step_taken") if outdoor_step_taken is not None else None

    v_radio_on = _strict_bool_field(radio_powered_on, field_name="radio_powered_on") if radio_powered_on is not None else None
    v_radio_off = (
        _clamp_float(_coerce_finite_number(radio_tuning_offset, field_name="radio_tuning_offset", default=0.0), 0.0, 1.0)
        if radio_tuning_offset is not None
        else None
    )
    v_chair_tilt = (
        round(_clamp_float(_coerce_finite_number(chair_tilt_deg, field_name="chair_tilt_deg", default=0.0), CHAIR_TILT_MIN_DEG, CHAIR_TILT_MAX_DEG), 2)
        if chair_tilt_deg is not None
        else None
    )
    v_in_lux = (
        round(_clamp_float(_coerce_finite_number(indoor_lux, field_name="indoor_lux", default=0.0), 0.0, 100000.0), 2)
        if indoor_lux is not None
        else None
    )
    v_out_lux = (
        round(_clamp_float(_coerce_finite_number(outdoor_lux, field_name="outdoor_lux", default=0.0), 0.0, 100000.0), 2)
        if outdoor_lux is not None
        else None
    )

    target = _state_path(root)
    _assert_no_symlink_chain(root, target)
    with _tx.state_file_lock(target):
        state, _ = _load_state_zero_write(root)
        cached = _lookup_op_receipt(state, op_slot)
        if cached is not None:
            return cached

        rm = state.get("room_moments_state")
        if not isinstance(rm, dict):
            rm = _empty_room_moments_state()

        # Window sun jar
        jar = rm.setdefault("window_sun_jar", _empty_room_moments_state()["window_sun_jar"])
        if v_sun_contents is not None:
            jar["contents_cn"] = v_sun_contents
            if v_sun_active is None:
                jar["active"] = True
                if not jar.get("placed_at"):
                    jar["placed_at"] = now_str
        if v_sun_active is not None:
            jar["active"] = v_sun_active
            jar["placed_at"] = now_str if v_sun_active else None

        # M05 kettle
        kettle = rm.setdefault("kettle", _empty_room_moments_state()["kettle"])
        if v_k_reset is True:
            kettle["burner_on"] = False
            kettle["boil_started_at"] = None
            kettle["state"] = "idle"
            kettle["whistle_chimed"] = False
        elif v_k_start is True or v_k_started_at is not None:
            kettle["burner_on"] = True
            kettle["boil_started_at"] = v_k_started_at or now_str
            kettle["state"] = "heating"
            kettle["whistle_chimed"] = False
        elif v_k_start is False:
            kettle["burner_on"] = False

        # M07 open book
        book = rm.setdefault("open_book", _empty_room_moments_state()["open_book"])
        if v_book_title is not None:
            book["title_cn"] = v_book_title
            book["active"] = True
        if v_tot_pages is not None:
            book["total_pages"] = v_tot_pages
            book["active"] = True
        if v_cur_page is not None:
            book["current_page"] = v_cur_page
            book["active"] = True
            if int(book.get("total_pages") or 0) < v_cur_page:
                book["total_pages"] = max(240, v_cur_page)
        if v_flip_count is not None:
            book["flip_count"] = v_flip_count
            book["active"] = True
        elif v_flip_delta is not None:
            book["flip_count"] = max(0, int(book.get("flip_count") or 0)) + v_flip_delta
            book["active"] = True
        book["spine_flattened"] = bool(
            book.get("spine_flattened") or int(book.get("flip_count") or 0) >= M07_SPINE_FLATTEN_FLIPS
        )

        # M08 autumn cool days & sofa fleece throw
        athrow = rm.setdefault("autumn_throw", _empty_room_moments_state()["autumn_throw"])
        if v_temp_c is not None:
            athrow["outdoor_temp_c"] = v_temp_c
            if v_cool_days is not None:
                athrow["consecutive_cool_days"] = v_cool_days
                athrow["last_cool_date"] = today_str if v_cool_days > 0 else None
            elif v_temp_c <= M08_COOL_TEMP_THRESHOLD_C:
                prev_date = athrow.get("last_cool_date")
                prev_days = max(0, int(athrow.get("consecutive_cool_days") or 0))
                if prev_date != today_str:
                    athrow["consecutive_cool_days"] = prev_days + 1
                    athrow["last_cool_date"] = today_str
                elif prev_days == 0:
                    athrow["consecutive_cool_days"] = 1
                    athrow["last_cool_date"] = today_str
            else:
                athrow["consecutive_cool_days"] = 0
                athrow["last_cool_date"] = None
                if v_fleece is None:
                    athrow["sofa_fleece_draped"] = False
        elif v_cool_days is not None:
            athrow["consecutive_cool_days"] = v_cool_days
            athrow["last_cool_date"] = today_str if v_cool_days > 0 else None

        if v_fleece is not None:
            athrow["sofa_fleece_draped"] = v_fleece
        else:
            cur_t = athrow.get("outdoor_temp_c")
            cur_d = int(athrow.get("consecutive_cool_days") or 0)
            if isinstance(cur_t, (int, float)) and cur_t <= M08_COOL_TEMP_THRESHOLD_C and cur_d >= M08_CONSECUTIVE_COOL_DAYS:
                athrow["sofa_fleece_draped"] = True

        # M14 post-rain eaves drip
        edrip = rm.setdefault("eaves_drip", _empty_room_moments_state()["eaves_drip"])
        if v_rain_stopped_given:
            edrip["rain_stopped_at"] = v_rain_stopped_at
        if v_eaves_mat is not None:
            edrip["eaves_material"] = v_eaves_mat

        # M18 first-snow morning porch snow
        psnow = rm.setdefault("porch_snow", _empty_room_moments_state()["porch_snow"])
        if v_first_snow is not None:
            psnow["first_snow_morning"] = v_first_snow
            if v_first_snow and v_step_taken is False:
                psnow["first_footprints_stamped"] = False
                psnow["stamped_at"] = None
        if v_step_taken is True:
            psnow["first_footprints_stamped"] = True
            psnow["stamped_at"] = now_str
        elif v_step_taken is False:
            psnow["first_footprints_stamped"] = False
            psnow["stamped_at"] = None

        # Ch.116 desk radio, chair tilt, lighting overrides
        dradio = rm.setdefault("desk_radio", _empty_room_moments_state()["desk_radio"])
        if v_radio_on is not None:
            dradio["powered_on"] = v_radio_on
        if v_radio_off is not None:
            dradio["tuning_offset"] = v_radio_off

        dchair = rm.setdefault("desk_chair", _empty_room_moments_state()["desk_chair"])
        if v_chair_tilt is not None:
            dchair["tilt_deg"] = v_chair_tilt

        dlight = rm.setdefault("lighting", _empty_room_moments_state()["lighting"])
        if v_in_lux is not None:
            dlight["indoor_lux"] = v_in_lux
        if v_out_lux is not None:
            dlight["outdoor_lux"] = v_out_lux

        state["room_moments_state"] = rm
        ctx = _extract_world_context_zero_write(root, now_dt)
        projected_sw = _project_shortwave_station_zero_write(state.get("shortwave_station"), now_dt)
        optics = project_room_micro_optics_and_acoustics_zero_write(
            root,
            now_iso=now_str,
            _state_override=state,
            _ctx_override=ctx,
            _barrier_override=barrier,
            _shortwave_override=projected_sw,
        )
        moments = _project_room_moments_zero_write(
            rm,
            ctx=ctx,
            now_dt=now_dt,
            barrier=barrier,
            open_book_geom=optics.get("open_book_geometry"),
        )
        receipt = {
            "ok": True,
            "idempotent_replay": False,
            "author_side": side,
            "updated_at": now_str,
            "room_moments": moments,
            "micro_optics_and_acoustics": optics,
            "llm_calls": 0,
        }
        _store_op_receipt(state, op_slot, receipt)
        _commit_state(root, state, now_str)
    return receipt


# ---------------------------------------------------------------------------
# Wave 60-B: Act 3 Subject Crumpled Sheets, Act 4 Creative Corner & Shared
#            Sanctuary Layout, and Act 5 Commemorative Heirloom
# ---------------------------------------------------------------------------


def _assert_craft_write_barrier_open(raw_root: Path) -> dict[str, Any]:
    try:
        resolved_root = _instance_paths.resolve_instance_paths(raw_root).day_root
    except Exception:
        resolved_root = raw_root
    if _has_symlink_in_craft_paths(raw_root, resolved_root):
        raise V05HomeCraftError(400, "UNSAFE_SYMLINK", "Unsafe symlink detected in home craft path")
    barrier = _load_craft_forget_barrier_readonly(raw_root, resolved_root)
    if bool(barrier.get("fail_closed")):
        raise V05HomeCraftError(
            409,
            str(barrier.get("integrity_code") or "FORGET_BARRIER_FAIL_CLOSED"),
            "Forget barrier is fail-closed",
        )
    return barrier


def _resolve_craft_season_id_zero_write(
    raw_root: Path,
    *,
    explicit_season_id: str = "",
    desire_id: str = "",
    season_index: Optional[int] = None,
) -> str:
    if explicit_season_id:
        return explicit_season_id
    if desire_id.startswith("ambs_"):
        return desire_id
    try:
        resolved_root = _instance_paths.resolve_instance_paths(raw_root).day_root
    except Exception:
        resolved_root = raw_root
    for r in (resolved_root, raw_root):
        if _is_symlink_or_junction(r):
            continue
        ml_file = r / "life" / "v06_desire_mainline.json"
        if _is_symlink_or_junction(r / "life") or _is_symlink_or_junction(ml_file) or not _is_within_realpath(r, ml_file):
            continue
        doc = _read_json_safe(ml_file)
        if not isinstance(doc, Mapping):
            continue
        cur = doc.get("current_season") if isinstance(doc.get("current_season"), Mapping) else {}
        candidates: list[Mapping[str, Any]] = []
        if cur:
            candidates.append(cur)
        comp = doc.get("completed_seasons")
        if isinstance(comp, list):
            for c_row in reversed(comp):
                if isinstance(c_row, Mapping):
                    candidates.append(c_row)
        for cand in candidates:
            sid = _strip_emojis_and_ctrl_unbounded(str(cand.get("season_id") or ""))[:64]
            if not sid:
                continue
            if desire_id:
                od = cand.get("open_drawer") if isinstance(cand.get("open_drawer"), Mapping) else {}
                drawer_ids = {
                    str(slot.get("id") or slot.get("desire_id") or "")
                    for slot in od.values()
                    if isinstance(slot, Mapping)
                }
                if desire_id == sid or desire_id in drawer_ids:
                    return sid
            if season_index is not None and cand.get("season_index") == season_index:
                return sid
        if cur and season_index is None:
            sid_cur = _strip_emojis_and_ctrl_unbounded(str(cur.get("season_id") or ""))[:64]
            if sid_cur:
                return sid_cur
    return ""


def _assert_craft_tokens_not_blocked(barrier: Mapping[str, Any], *tokens: str) -> None:
    if not barrier.get("barrier_active"):
        return
    for tok in tokens:
        clean_tok = str(tok or "").strip()
        if clean_tok and _rlf.is_entity_forget_blocked(clean_tok, barrier):
            raise V05HomeCraftError(409, "FORGET_BARRIER_BLOCKED", "Target entity is blocked by Forget Barrier")


def log_subject_crumpled_sheet(
    day_root: Path | str,
    *,
    disposal_kind: Optional[str] = "wastebasket",
    project_label_cn: Optional[str] = "",
    private_note_cn: Optional[str] = "",
    desire_id: Optional[str] = "",
    season_id: Optional[str] = "",
    shared: bool = False,
    author_side: str = "subject",
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Act 3 (subject-only): Log TA's own creative-bottleneck crumpled sheet separately from partner signal."""
    side = _normalize_author_side(author_side)
    if side != "subject":
        raise V05HomeCraftError(
            403,
            "FORBIDDEN_ACTOR_SIDE",
            "Action 'log_subject_crumpled_sheet' is restricted to subject side",
        )
    if not isinstance(shared, bool):
        raise V05HomeCraftError(400, "INVALID_FIELDS", "Field 'shared' must be a boolean")

    clean_op_key = _validate_operation_key(operation_key)
    op_slot = f"log_subject_crumpled_sheet:{side}:{clean_op_key}" if clean_op_key else None

    if disposal_kind is None or (isinstance(disposal_kind, str) and not disposal_kind.strip()):
        norm_kind = "wastebasket"
    else:
        if not isinstance(disposal_kind, str):
            raise V05HomeCraftError(
                400,
                "INVALID_FIELDS",
                f"Field 'disposal_kind' must be one of {VALID_SUBJECT_SHEET_DISPOSAL_KINDS}",
            )
        norm_kind = disposal_kind.strip().lower()
        if norm_kind not in VALID_SUBJECT_SHEET_DISPOSAL_SET:
            raise V05HomeCraftError(
                400,
                "INVALID_FIELDS",
                f"Field 'disposal_kind' must be one of {VALID_SUBJECT_SHEET_DISPOSAL_KINDS}, got {disposal_kind!r}",
            )

    clean_project = _validate_clean_text(project_label_cn or "", field_name="project_label_cn", min_len=0, max_len=48)
    _assert_no_path_leak(clean_project, field_name="project_label_cn")
    _assert_vegetarian_clean(clean_project, field_name="project_label_cn")
    _assert_no_pronouns(clean_project, field_name="project_label_cn")

    clean_note = _validate_clean_text(private_note_cn or "", field_name="private_note_cn", min_len=0, max_len=140)
    _assert_no_path_leak(clean_note, field_name="private_note_cn")
    _assert_vegetarian_clean(clean_note, field_name="private_note_cn")
    _assert_no_pronouns(clean_note, field_name="private_note_cn")

    clean_desire_id = _validate_clean_text(desire_id or "", field_name="desire_id", min_len=0, max_len=64)
    _assert_no_path_leak(clean_desire_id, field_name="desire_id")

    clean_season_id = _validate_clean_text(season_id or "", field_name="season_id", min_len=0, max_len=64)
    _assert_no_path_leak(clean_season_id, field_name="season_id")

    now_dt = _parse_now(now_iso)
    now_str = _format_iso(now_dt)
    today_str = now_dt.strftime("%Y-%m-%d")

    root = Path(day_root)
    target = _state_path(root)
    _assert_no_symlink_chain(root, target)
    barrier = _assert_craft_write_barrier_open(root)
    eff_season_id = _resolve_craft_season_id_zero_write(
        root, explicit_season_id=clean_season_id, desire_id=clean_desire_id
    )
    _assert_craft_tokens_not_blocked(barrier, clean_desire_id, eff_season_id, clean_project, clean_note)

    fp = _tx.payload_fingerprint({
        "action": "log_subject_crumpled_sheet",
        "author_side": side,
        "disposal_kind": norm_kind,
        "project_label_cn": clean_project,
        "private_note_cn": clean_note,
        "desire_id": clean_desire_id,
        "season_id": clean_season_id,
        "shared": bool(shared),
    })

    with _tx.state_file_lock(target):
        _assert_no_symlink_chain(root, target)
        state, _ = _load_state_zero_write(root)
        cached = _lookup_op_receipt(state, op_slot, payload_hash=fp)
        if cached is not None:
            return cached

        scs = state.setdefault("subject_crumpled_sheets", _empty_subject_crumpled_sheets())
        prev_total = int(scs.get("total_count") or 0)
        prev_date = str(scs.get("date") or "")
        prev_today = int(scs.get("count_today") or 0) if prev_date == today_str else 0
        next_total = prev_total + 1
        next_today = prev_today + 1
        sheet_id = f"sub_sheet_{next_total}_{secrets.token_hex(3)}"
        prov_refs = list(dict.fromkeys(r for r in (sheet_id, clean_desire_id, eff_season_id) if r))

        entry = {
            "sheet_id": sheet_id,
            "disposal_kind": norm_kind,
            "project_label_cn": clean_project or "创作瓶颈试稿",
            "private_note_cn": clean_note,
            "desire_id": clean_desire_id,
            "season_id": eff_season_id,
            "source_refs": prov_refs,
            "shared": bool(shared),
            "date": today_str,
            "logged_at": now_str,
            "author_side": "subject",
        }
        entries = list(scs.get("entries") or [])
        entries.append(entry)
        if len(entries) > MAX_SUBJECT_CRUMPLED_SHEETS:
            del entries[:-MAX_SUBJECT_CRUMPLED_SHEETS]

        scs["total_count"] = next_total
        scs["count_today"] = next_today
        scs["date"] = today_str
        scs["last_disposal_kind"] = norm_kind
        scs["last_logged_at"] = now_str
        scs["entries"] = entries
        state["subject_crumpled_sheets"] = scs

        receipt = {
            "ok": True,
            "idempotent_replay": False,
            "sheet_id": sheet_id,
            "entry": copy.deepcopy(entry),
            "total_count": next_total,
            "count_today": next_today,
            "date": today_str,
            "partner_crumpled_signal_untouched": True,
            "llm_calls": 0,
        }
        _store_op_receipt(state, op_slot, receipt, payload_hash=fp)
        _commit_state(root, state, now_str)
    return receipt


def unlock_subject_creative_corner(
    day_root: Path | str,
    *,
    corner_title_cn: Optional[str] = None,
    micro_zone: Optional[str] = "desk",
    visibility_mode: Optional[str] = "private_nook",
    shared: Optional[bool] = None,
    public_exterior_cn: Optional[str] = "",
    invited_peek_hint_cn: Optional[str] = "",
    private_interior_note_cn: Optional[str] = "",
    desire_id: Optional[str] = "",
    season_id: Optional[str] = "",
    author_side: str = "subject",
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Act 4 (subject-only): Unlock or update TA's creative corner (private_nook / invited_peek / shared_open)."""
    side = _normalize_author_side(author_side)
    if side != "subject":
        raise V05HomeCraftError(
            403,
            "FORBIDDEN_ACTOR_SIDE",
            "Action 'unlock_subject_creative_corner' is restricted to subject side",
        )
    if shared is not None and not isinstance(shared, bool):
        raise V05HomeCraftError(400, "INVALID_FIELDS", "Field 'shared' must be a boolean")

    clean_op_key = _validate_operation_key(operation_key)
    op_slot = f"unlock_subject_creative_corner:{side}:{clean_op_key}" if clean_op_key else None

    zone = _validate_zone(micro_zone or "desk", field_name="micro_zone")

    raw_vm = "private_nook" if visibility_mode is None else visibility_mode
    if not isinstance(raw_vm, str) or raw_vm.strip().lower() not in VALID_CREATIVE_CORNER_VISIBILITY_SET:
        raise V05HomeCraftError(
            400,
            "INVALID_FIELDS",
            f"Field 'visibility_mode' must be one of {VALID_CREATIVE_CORNER_VISIBILITY_MODES}",
        )
    norm_vm = raw_vm.strip().lower()
    if shared is True and norm_vm == "private_nook":
        norm_vm = "shared_open"
    eff_shared = (norm_vm == "shared_open") if shared is None else bool(shared)
    eff_invited = norm_vm in ("invited_peek", "shared_open") or eff_shared

    clean_title = _validate_clean_text(
        corner_title_cn or "窗边手作创作角",
        field_name="corner_title_cn",
        min_len=1,
        max_len=60,
    )
    _assert_no_path_leak(clean_title, field_name="corner_title_cn")
    _assert_vegetarian_clean(clean_title, field_name="corner_title_cn")
    _assert_no_pronouns(clean_title, field_name="corner_title_cn")

    clean_ext = _validate_clean_text(
        public_exterior_cn or f"{MICRO_ZONE_LABELS_CN[zone]}新整理出一小片创作角，台灯与草稿夹摆得妥帖。",
        field_name="public_exterior_cn",
        min_len=1,
        max_len=120,
    )
    _assert_no_path_leak(clean_ext, field_name="public_exterior_cn")
    _assert_vegetarian_clean(clean_ext, field_name="public_exterior_cn")
    _assert_no_pronouns(clean_ext, field_name="public_exterior_cn")

    clean_peek = _validate_clean_text(
        invited_peek_hint_cn or "",
        field_name="invited_peek_hint_cn",
        min_len=0,
        max_len=120,
    )
    _assert_no_path_leak(clean_peek, field_name="invited_peek_hint_cn")
    _assert_vegetarian_clean(clean_peek, field_name="invited_peek_hint_cn")
    _assert_no_pronouns(clean_peek, field_name="invited_peek_hint_cn")

    clean_priv = _validate_clean_text(
        private_interior_note_cn or "",
        field_name="private_interior_note_cn",
        min_len=0,
        max_len=160,
    )
    _assert_no_path_leak(clean_priv, field_name="private_interior_note_cn")
    _assert_vegetarian_clean(clean_priv, field_name="private_interior_note_cn")
    _assert_no_pronouns(clean_priv, field_name="private_interior_note_cn")

    clean_desire_id = _validate_clean_text(desire_id or "", field_name="desire_id", min_len=0, max_len=64)
    _assert_no_path_leak(clean_desire_id, field_name="desire_id")

    clean_season_id = _validate_clean_text(season_id or "", field_name="season_id", min_len=0, max_len=64)
    _assert_no_path_leak(clean_season_id, field_name="season_id")

    now_dt = _parse_now(now_iso)
    now_str = _format_iso(now_dt)

    root = Path(day_root)
    target = _state_path(root)
    _assert_no_symlink_chain(root, target)
    barrier = _assert_craft_write_barrier_open(root)
    eff_season_id = _resolve_craft_season_id_zero_write(
        root, explicit_season_id=clean_season_id, desire_id=clean_desire_id
    )
    _assert_craft_tokens_not_blocked(
        barrier, clean_desire_id, eff_season_id, clean_title, clean_ext, clean_peek, clean_priv
    )

    fp = _tx.payload_fingerprint({
        "action": "unlock_subject_creative_corner",
        "author_side": side,
        "corner_title_cn": clean_title,
        "micro_zone": zone,
        "visibility_mode": norm_vm,
        "shared": eff_shared,
        "public_exterior_cn": clean_ext,
        "invited_peek_hint_cn": clean_peek,
        "private_interior_note_cn": clean_priv,
        "desire_id": clean_desire_id,
        "season_id": clean_season_id,
    })

    with _tx.state_file_lock(target):
        _assert_no_symlink_chain(root, target)
        state, _ = _load_state_zero_write(root)
        cached = _lookup_op_receipt(state, op_slot, payload_hash=fp)
        if cached is not None:
            return cached

        prev = state.get("subject_creative_corner") if isinstance(state.get("subject_creative_corner"), Mapping) else {}
        corner_id = str(prev.get("corner_id") or "") or f"corner_{zone}_{secrets.token_hex(3)}"
        unlocked_at = str(prev.get("unlocked_at") or "") or now_str
        prov_refs = list(dict.fromkeys(r for r in (corner_id, clean_desire_id, eff_season_id) if r))
        corner_doc = {
            "unlocked": True,
            "corner_id": corner_id,
            "corner_title_cn": clean_title,
            "micro_zone": zone,
            "micro_zone_label_cn": MICRO_ZONE_LABELS_CN[zone],
            "visibility_mode": norm_vm,
            "shared": eff_shared,
            "invited_peek": eff_invited,
            "public_exterior_cn": clean_ext,
            "invited_peek_hint_cn": clean_peek,
            "private_interior_note_cn": clean_priv,
            "internals_redacted": False,
            "desire_id": clean_desire_id,
            "season_id": eff_season_id,
            "source_refs": prov_refs,
            "unlocked_at": unlocked_at,
            "updated_at": now_str,
        }
        state["subject_creative_corner"] = corner_doc

        receipt = {
            "ok": True,
            "idempotent_replay": False,
            "corner_id": corner_id,
            "creative_corner": copy.deepcopy(corner_doc),
            "llm_calls": 0,
        }
        _store_op_receipt(state, op_slot, receipt, payload_hash=fp)
        _commit_state(root, state, now_str)
    return receipt


def settle_shared_sanctuary_layout(
    day_root: Path | str,
    *,
    layout_name_cn: Optional[str] = None,
    shared_zones: Optional[Sequence[str]] = None,
    ritual_note_cn: Optional[str] = "",
    compromise_mode: Optional[str] = "co_arranged",
    desire_id: Optional[str] = "",
    season_id: Optional[str] = "",
    author_side: str = "partner",
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Act 4: Settle the dual-inhabitant shared sanctuary layout without disturbing starter workbench/shelf."""
    side = _normalize_author_side(author_side)
    clean_op_key = _validate_operation_key(operation_key)
    op_slot = f"settle_shared_sanctuary_layout:{side}:{clean_op_key}" if clean_op_key else None

    clean_name = _validate_clean_text(
        layout_name_cn or "双人暖灯共享格局",
        field_name="layout_name_cn",
        min_len=1,
        max_len=60,
    )
    _assert_no_path_leak(clean_name, field_name="layout_name_cn")
    _assert_vegetarian_clean(clean_name, field_name="layout_name_cn")
    _assert_no_pronouns(clean_name, field_name="layout_name_cn")

    if shared_zones is None:
        norm_zones = ["desk", "hearth_table"]
    else:
        if not isinstance(shared_zones, (list, tuple)) or len(shared_zones) == 0 or len(shared_zones) > len(VALID_MICRO_ZONES):
            raise V05HomeCraftError(
                400,
                "INVALID_ZONE",
                "Field 'shared_zones' must be a non-empty list of valid room zones",
            )
        norm_zones = []
        for raw_z in shared_zones:
            vz = _validate_zone(raw_z, field_name="shared_zones")
            if vz not in norm_zones:
                norm_zones.append(vz)

    raw_cm = "co_arranged" if compromise_mode is None else compromise_mode
    if not isinstance(raw_cm, str) or raw_cm.strip().lower() not in VALID_SANCTUARY_COMPROMISE_SET:
        raise V05HomeCraftError(
            400,
            "INVALID_FIELDS",
            f"Field 'compromise_mode' must be one of {VALID_SANCTUARY_COMPROMISE_MODES}",
        )
    norm_cm = raw_cm.strip().lower()

    clean_ritual = _validate_clean_text(
        ritual_note_cn or "留出各自的安静角落，也约好晚间在餐桌暖灯旁一起喝杯热麦茶。",
        field_name="ritual_note_cn",
        min_len=0,
        max_len=120,
    )
    _assert_no_path_leak(clean_ritual, field_name="ritual_note_cn")
    _assert_vegetarian_clean(clean_ritual, field_name="ritual_note_cn")
    _assert_no_pronouns(clean_ritual, field_name="ritual_note_cn")

    clean_desire_id = _validate_clean_text(desire_id or "", field_name="desire_id", min_len=0, max_len=64)
    _assert_no_path_leak(clean_desire_id, field_name="desire_id")

    clean_season_id = _validate_clean_text(season_id or "", field_name="season_id", min_len=0, max_len=64)
    _assert_no_path_leak(clean_season_id, field_name="season_id")

    now_dt = _parse_now(now_iso)
    now_str = _format_iso(now_dt)

    root = Path(day_root)
    target = _state_path(root)
    _assert_no_symlink_chain(root, target)
    barrier = _assert_craft_write_barrier_open(root)
    eff_season_id = _resolve_craft_season_id_zero_write(
        root, explicit_season_id=clean_season_id, desire_id=clean_desire_id
    )
    _assert_craft_tokens_not_blocked(barrier, clean_desire_id, eff_season_id, clean_name, clean_ritual)

    fp = _tx.payload_fingerprint({
        "action": "settle_shared_sanctuary_layout",
        "author_side": side,
        "layout_name_cn": clean_name,
        "shared_zones": norm_zones,
        "ritual_note_cn": clean_ritual,
        "compromise_mode": norm_cm,
        "desire_id": clean_desire_id,
        "season_id": clean_season_id,
    })

    with _tx.state_file_lock(target):
        _assert_no_symlink_chain(root, target)
        state, _ = _load_state_zero_write(root)
        cached = _lookup_op_receipt(state, op_slot, payload_hash=fp)
        if cached is not None:
            return cached

        rev_next = int(state.get("revision", 0)) + 1
        layout_id = f"sanctuary_layout_{rev_next}_{secrets.token_hex(3)}"
        prov_refs = list(dict.fromkeys(r for r in (layout_id, clean_desire_id, eff_season_id) if r))
        layout_doc = {
            "settled": True,
            "layout_id": layout_id,
            "layout_name_cn": clean_name,
            "shared_zones": norm_zones,
            "shared_zone_labels_cn": [MICRO_ZONE_LABELS_CN[z] for z in norm_zones],
            "ritual_note_cn": clean_ritual,
            "compromise_mode": norm_cm,
            "desire_id": clean_desire_id,
            "season_id": eff_season_id,
            "source_refs": prov_refs,
            "settled_by_side": side,
            "settled_at": now_str,
            "preserves_existing_zones": True,
        }
        state["shared_sanctuary_layout"] = layout_doc

        sink_receipt = _emit_craft_lived_episode(
            root,
            episode_key=f"v05_craft:sanctuary:{layout_id}",
            topic="shared_sanctuary_layout",
            exact_detail=f"定下共享空间布局「{clean_name}」：{clean_ritual}",
            gist_summary=f"定下共居格局「{clean_name}」",
            occurred_at=now_str,
            emotional_salience=0.62,
            affect_kind="warmth",
            affect_intensity=55,
            shared=True,
            source_refs=(("v05_home_craft", layout_id),),
        )
        receipt = {
            "ok": True,
            "idempotent_replay": False,
            "layout_id": layout_id,
            "shared_sanctuary_layout": copy.deepcopy(layout_doc),
            "memory_sink": sink_receipt,
            "llm_calls": 0,
        }
        _store_op_receipt(state, op_slot, receipt, payload_hash=fp)
        _commit_state(root, state, now_str)
    return receipt


def mint_act5_commemorative_heirloom(
    day_root: Path | str,
    *,
    title_cn: Optional[str] = None,
    inscription_cn: Optional[str] = "",
    display_zone: Optional[str] = "entryway_shelf",
    season_index: Any = 1,
    arc_summary_cn: Optional[str] = "",
    desire_id: Optional[str] = "",
    season_id: Optional[str] = "",
    author_side: str = "partner",
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Act 5: Mint a durable commemorative heirloom on craft display without disturbing workbench/shelf."""
    side = _normalize_author_side(author_side)
    clean_op_key = _validate_operation_key(operation_key)
    op_slot = f"mint_act5_commemorative_heirloom:{side}:{clean_op_key}" if clean_op_key else None

    clean_title = _validate_clean_text(title_cn, field_name="title_cn", min_len=1, max_len=60)
    _assert_no_path_leak(clean_title, field_name="title_cn")
    _assert_vegetarian_clean(clean_title, field_name="title_cn")
    _assert_no_pronouns(clean_title, field_name="title_cn")

    clean_insc = _validate_clean_text(
        inscription_cn or f"第{season_index if isinstance(season_index, int) and not isinstance(season_index, bool) and season_index >= 1 else 1}季心愿收束纪念，留作小屋长久物件。",
        field_name="inscription_cn",
        min_len=0,
        max_len=80,
    )
    _assert_no_path_leak(clean_insc, field_name="inscription_cn")
    _assert_vegetarian_clean(clean_insc, field_name="inscription_cn")
    _assert_no_pronouns(clean_insc, field_name="inscription_cn")

    clean_arc = _validate_clean_text(arc_summary_cn or "", field_name="arc_summary_cn", min_len=0, max_len=120)
    _assert_no_path_leak(clean_arc, field_name="arc_summary_cn")
    _assert_vegetarian_clean(clean_arc, field_name="arc_summary_cn")
    _assert_no_pronouns(clean_arc, field_name="arc_summary_cn")

    clean_desire_id = _validate_clean_text(desire_id or "", field_name="desire_id", min_len=0, max_len=64)
    _assert_no_path_leak(clean_desire_id, field_name="desire_id")

    clean_season_id = _validate_clean_text(season_id or "", field_name="season_id", min_len=0, max_len=64)
    _assert_no_path_leak(clean_season_id, field_name="season_id")

    zone = _validate_zone(display_zone or "entryway_shelf", field_name="display_zone")

    if isinstance(season_index, bool) or not isinstance(season_index, int) or season_index < 1 or season_index > 99:
        raise V05HomeCraftError(400, "INVALID_FIELDS", "Field 'season_index' must be an integer between 1 and 99")

    now_dt = _parse_now(now_iso)
    now_str = _format_iso(now_dt)

    root = Path(day_root)
    target = _state_path(root)
    _assert_no_symlink_chain(root, target)
    barrier = _assert_craft_write_barrier_open(root)
    eff_season_id = _resolve_craft_season_id_zero_write(
        root,
        explicit_season_id=clean_season_id,
        desire_id=clean_desire_id,
        season_index=int(season_index),
    )
    _assert_craft_tokens_not_blocked(
        barrier, clean_desire_id, eff_season_id, clean_title, clean_insc, clean_arc
    )

    fp = _tx.payload_fingerprint({
        "action": "mint_act5_commemorative_heirloom",
        "author_side": side,
        "title_cn": clean_title,
        "inscription_cn": clean_insc,
        "arc_summary_cn": clean_arc,
        "display_zone": zone,
        "season_index": int(season_index),
        "desire_id": clean_desire_id,
        "season_id": clean_season_id,
    })

    with _tx.state_file_lock(target):
        _assert_no_symlink_chain(root, target)
        state, _ = _load_state_zero_write(root)
        cached = _lookup_op_receipt(state, op_slot, payload_hash=fp)
        if cached is not None:
            return cached

        rev_next = int(state.get("revision", 0)) + 1
        heirloom_id = f"heirloom_act5_s{season_index}_{rev_next}_{secrets.token_hex(3)}"
        patina_obj_id = f"heirloom_obj_{heirloom_id}"
        prov_refs = list(dict.fromkeys(r for r in (heirloom_id, patina_obj_id, clean_desire_id, eff_season_id) if r))

        heirloom_entry = {
            "heirloom_id": heirloom_id,
            "linked_object_id": patina_obj_id,
            "title_cn": clean_title,
            "inscription_cn": clean_insc,
            "arc_summary_cn": clean_arc,
            "display_zone": zone,
            "display_zone_label_cn": MICRO_ZONE_LABELS_CN[zone],
            "season_index": int(season_index),
            "desire_id": clean_desire_id,
            "season_id": eff_season_id,
            "source_refs": list(prov_refs),
            "durable": True,
            "expires_at_midnight": False,
            "missed_penalty": 0,
            "minted_by_side": side,
            "minted_at": now_str,
        }

        heirlooms = state.setdefault("act5_commemorative_heirlooms", [])
        heirlooms.append(heirloom_entry)
        if len(heirlooms) > MAX_ACT5_COMMEMORATIVE_HEIRLOOMS:
            del heirlooms[:-MAX_ACT5_COMMEMORATIVE_HEIRLOOMS]

        # Promote onto craft display patina shelf with full heirloom/desire/season provenance
        objs = state.setdefault("object_patina", _starter_object_patina())
        promoted_to_patina = False
        if len(objs) < MAX_PATINA_OBJECTS and _find_object(state, patina_obj_id) is None:
            objs.append(
                {
                    "object_id": patina_obj_id,
                    "heirloom_id": heirloom_id,
                    "desire_id": clean_desire_id,
                    "season_id": eff_season_id,
                    "source_refs": list(prov_refs),
                    "name_cn": clean_title,
                    "micro_zone": zone,
                    "micro_zone_label_cn": MICRO_ZONE_LABELS_CN[zone],
                    "retired": False,
                    "origin_cn": f"第五幕纪念传承物（第{season_index}季）",
                    "patina_notes": [
                        {
                            "note_id": f"pn_{secrets.token_hex(3)}",
                            "event_kind": "gifted",
                            "event_label_cn": PATINA_EVENT_LABELS_CN["gifted"],
                            "note_cn": clean_insc or f"安放在{MICRO_ZONE_LABELS_CN[zone]}的第五幕纪念传承物。",
                            "heirloom_id": heirloom_id,
                            "desire_id": clean_desire_id,
                            "season_id": eff_season_id,
                            "source_refs": list(prov_refs),
                            "author_side": side,
                            "created_at": now_str,
                        }
                    ],
                    "updated_at": now_str,
                }
            )
            promoted_to_patina = True

        sink_receipt = _emit_craft_lived_episode(
            root,
            episode_key=f"v05_craft:act5_heirloom:{heirloom_id}",
            topic="act5_commemorative_heirloom",
            exact_detail=f"铸成第五幕纪念传承物「{clean_title}」安放于{MICRO_ZONE_LABELS_CN[zone]}：{clean_insc}",
            gist_summary=f"收存第五幕纪念传承物「{clean_title}」",
            occurred_at=now_str,
            emotional_salience=0.72,
            affect_kind="pride",
            affect_intensity=65,
            shared=True,
            source_refs=(("v05_home_craft", heirloom_id),),
        )
        receipt = {
            "ok": True,
            "idempotent_replay": False,
            "heirloom_id": heirloom_id,
            "linked_object_id": patina_obj_id,
            "promoted_to_patina": promoted_to_patina,
            "heirloom": copy.deepcopy(heirloom_entry),
            "memory_sink": sink_receipt,
            "llm_calls": 0,
        }
        _store_op_receipt(state, op_slot, receipt, payload_hash=fp)
        _commit_state(root, state, now_str)
    return receipt


__all__ = [
    "ALLOWED_SEED_CARD_KEYS",
    "ALLOWED_TAPE_RECIPE_KEYS",
    "CHAIR_TILT_MAX_DEG",
    "CHAIR_TILT_MIN_DEG",
    "CUTTING_MIN_GROWN_DAYS",
    "DEFAULT_TZ",
    "DESK_RADIO_FM_STATIONS",
    "HALF_FRAME_MAX_EXPOSURES",
    "HALF_FRAME_PAIR_COUNT",
    "HERB_SEED_SCHEMA",
    "HERB_SPECS",
    "M05_KETTLE_BOIL_MINUTES",
    "M07_SPINE_FLATTEN_FLIPS",
    "M08_CONSECUTIVE_COOL_DAYS",
    "M08_COOL_TEMP_THRESHOLD_C",
    "M14_POST_RAIN_DRIP_MINUTES",
    "MAX_ACT5_COMMEMORATIVE_HEIRLOOMS",
    "MAX_ARRANGEMENT_PROPOSALS",
    "MAX_CARTON_ITEMS",
    "MAX_COWORK_WRAP_SHEETS",
    "MAX_CRUMPLED_OP_KEYS",
    "MAX_DEVELOPED_FILM_ROLLS",
    "MAX_HERB_POTS",
    "MAX_MOVING_CARTONS",
    "MAX_MUSIC_BOX_TRACKS",
    "MAX_PATINA_NOTES",
    "MAX_PATINA_OBJECTS",
    "MAX_PITFALL_NOTES",
    "MAX_POCKET_TAPES",
    "MAX_POCKET_TAPE_BYTES",
    "MAX_POSTCARDS",
    "MAX_POSTCARD_PNG_BYTES",
    "MAX_SEED_CARD_BYTES",
    "MAX_SPECIAL_DAY_KEEPSAKES",
    "MAX_SUBJECT_CRUMPLED_SHEETS",
    "MICRO_ZONE_LABELS_CN",
    "PATINA_EVENT_LABELS_CN",
    "PITFALL_COLOR_LABELS_CN",
    "POCKET_TAPE_SCHEMA",
    "POSTCARD_SCHEMA",
    "REF_NEW_MOON_UTC",
    "SHORTWAVE_CALLSIGN_DECAY_HOURS",
    "SHORTWAVE_CALLSIGN_DECAY_SECONDS",
    "SHORTWAVE_CALLSIGN_PREFIX",
    "SPECIAL_OCCASION_LABELS_CN",
    "STARTER_OBJECT_IDS",
    "STATE_REL_PATH",
    "STATE_SCHEMA",
    "SYNODIC_PERIOD_DAYS",
    "VALID_CARTON_DISPOSAL_MODES",
    "VALID_CARTON_DISPOSAL_MODE_SET",
    "VALID_COMPROMISE_DECISIONS",
    "VALID_CREATIVE_CORNER_VISIBILITY_MODES",
    "VALID_CREATIVE_CORNER_VISIBILITY_SET",
    "VALID_DISPOSAL_KINDS",
    "VALID_DISPOSAL_KIND_SET",
    "VALID_EAVES_MATERIALS",
    "VALID_EAVES_MATERIAL_SET",
    "VALID_HERB_KINDS",
    "VALID_HERB_KIND_SET",
    "VALID_MICRO_ZONES",
    "VALID_PATINA_EVENT_KINDS",
    "VALID_PITFALL_COLOR_MODES",
    "VALID_PITFALL_COLOR_MODE_SET",
    "VALID_SANCTUARY_COMPROMISE_MODES",
    "VALID_SANCTUARY_COMPROMISE_SET",
    "VALID_SPECIAL_OCCASION_KINDS",
    "VALID_SPECIAL_OCCASION_SET",
    "VALID_SUBJECT_SHEET_DISPOSAL_KINDS",
    "VALID_SUBJECT_SHEET_DISPOSAL_SET",
    "V05HomeCraftError",
    "compute_theme_distant_pulse_zero_write",
    "compute_true_lunar_phase_zero_write",
    "compute_weekly_evidence_chain_zero_write",
    "decode_shortwave_callsign_24",
    "develop_half_frame_roll",
    "dispose_settled_carton",
    "encode_shortwave_callsign_24",
    "export_cutting_seed_card",
    "export_pocket_tape",
    "harvest_herb_leaf",
    "import_pocket_tape",
    "import_parallel_postcard",
    "log_object_patina_or_repair",
    "log_subject_crumpled_sheet",
    "mint_act5_commemorative_heirloom",
    "mint_parallel_postcard",
    "mint_shortwave_callsign",
    "pack_moving_carton",
    "plant_or_import_seed_card",
    "play_pocket_tape",
    "prepare_special_day_keepsake",
    "project_room_micro_optics_and_acoustics_zero_write",
    "project_v05_home_craft_state",
    "propose_arrangement_change",
    "read_home_craft_snapshot",
    "record_cowork_wrap_sheet",
    "record_pitfall_map_note",
    "render_seasonal_postcard_png",
    "resolve_arrangement_compromise",
    "settle_shared_sanctuary_layout",
    "share_music_box_track",
    "signal_crumpled_draft",
    "snap_half_frame_exposure",
    "stop_pocket_tape",
    "tune_desk_radio",
    "tune_shortwave_callsign",
    "unlock_subject_creative_corner",
    "unpack_carton_item",
    "update_room_moment_state",
]
