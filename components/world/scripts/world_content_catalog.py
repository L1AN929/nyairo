#!/usr/bin/env python3
"""Unified Single-Definition Dynamic Content Catalog (v0.9 Pillar B).

One validated record in ``<day_root>/world/dynamic_content_catalog.json`` drives:
1. Store shelf display (``world_open_storefront.store_shelf_for_location``),
2. Counter & verified purchase resolution + finite stock enforcement
   (``world_property_economy``),
3. Owned item capability & consumable relief (``world_consumable_contract``),
4. Declared room light source (``world_room_environment.declaration_of_catalog``
   when ``template_id == "decor_fixture"`` and ``light_band`` is set),
5. Atomic finite stock decrement persisted across restarts.

All read helpers are 100% zero-write (0 dirs, 0 files, 0 ``.lock`` files) and
enforce ``v02_representation_lease_forget.load_unified_forget_barrier_readonly``.
All write helpers reject symlinks, acquire ``state_tx_guard.state_file_lock``,
enforce ``operation_key`` idempotency, and persist atomic UTF-8 LF JSON with
``0600`` permissions + ``fsync`` + ``os.replace``.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass
import hashlib
import json
import os
import re
import secrets
import sys
import unicodedata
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
    from components.world.scripts import instance_paths as _instance_paths
except ImportError:  # pragma: no cover
    import instance_paths as _instance_paths  # type: ignore[no-redef]

try:
    from components.world.scripts import world_open_storefront as _storefront
except ImportError:  # pragma: no cover
    import world_open_storefront as _storefront  # type: ignore[no-redef]

try:
    from components.life.scripts import state_tx_guard as _tx
except ImportError:  # pragma: no cover
    import state_tx_guard as _tx  # type: ignore[no-redef]

try:
    from components.life.scripts import v02_representation_lease_forget as _forget
except ImportError:  # pragma: no cover
    import v02_representation_lease_forget as _forget  # type: ignore[no-redef]


SCHEMA = "world.v09.dynamic_content_catalog.v1"
STATE_REL_PATH: tuple[str, ...] = ("world", "dynamic_content_catalog.json")
DEFAULT_TZ = timezone(timedelta(hours=8))
CURRENCY = "JPY"

MAX_CATALOG_ITEMS = 128
MAX_CATALOG_EVENTS = 64
MAX_OP_RECEIPTS = 200
MAX_STOCK_UNITS = 999
DEFAULT_INITIAL_STOCK = 3

_CUSTOM_PRICE_MIN = 10
_CUSTOM_PRICE_MAX = 50_000

_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,95}$")
_HHMM_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")
_DATE_ISO_RE = re.compile(r"^[1-9]\d{3}-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])$")

_CAPABILITY_HANDHELD: dict[str, bool] = {
    "takeable": True,
    "portable": True,
    "placeable": True,
    "fixed": False,
}
_CAPABILITY_FIXED: dict[str, bool] = {
    "takeable": False,
    "portable": False,
    "placeable": True,
    "fixed": True,
}

ALLOWED_LIGHT_BANDS: tuple[Optional[str], ...] = (None, "dim", "moderate", "bright")
ALLOWED_FIXTURE_SURFACES: frozenset[str] = frozenset({"desk_surface", "chair_surface"})
ALLOWED_CONTAINER_CAPABILITIES: frozenset[str] = frozenset(
    {"STORE_ITEMS", "ATTACH_LABEL", "ADD_NOTE", "BREW_OR_DRINK"}
)
ALLOWED_SWEETNESS_LEVELS: frozenset[str] = frozenset(
    {"unsweetened", "light", "medium", "sweet"}
)
ALLOWED_WARMTH_EFFECTS: frozenset[str] = frozenset(
    {"warming", "neutral", "cooling"}
)
MAX_SWEETNESS_CHARS = 24
MAX_WARMTH_CHARS = 24
MAX_INGREDIENTS_COUNT = 8
MAX_INGREDIENT_ITEM_CHARS = 16

_CONSUMABLE_TEMPLATES: frozenset[str] = frozenset(
    {"drink_warm", "meal_light", "snack_portable"}
)

ITEM_CAPABILITY_TEMPLATES: dict[str, dict[str, Any]] = {
    "drink_warm": {
        "template_id": "drink_warm",
        "category": "drink",
        "usable_kind": "CARRY",
        "capability": dict(_CAPABILITY_HANDHELD),
        "declaration": {"surfaces": (), "relocatable": False, "usable_kind": "CARRY"},
        "matter_defaults": {
            "item_kind": "drink",
            "thermal": "warm",
            "portions": 1,
            "shelf_life_hours": 12,
        },
        "portions_range": (1, 4),
        "optional_fields": (
            "aroma_cn",
            "taste_note_cn",
            "sweetness_cn",
            "sweetness_level",
            "warmth_cn",
            "warmth_effect",
            "ingredients_cn",
            "portions",
            "shelf_life_hours",
        ),
    },
    "meal_light": {
        "template_id": "meal_light",
        "category": "food",
        "usable_kind": "CARRY",
        "capability": dict(_CAPABILITY_HANDHELD),
        "declaration": {"surfaces": (), "relocatable": False, "usable_kind": "CARRY"},
        "matter_defaults": {
            "item_kind": "prepared_food",
            "cook_state": "cooked",
            "thermal": "warm",
            "portions": 1,
            "shelf_life_hours": 24,
        },
        "portions_range": (1, 4),
        "optional_fields": (
            "aroma_cn",
            "taste_note_cn",
            "sweetness_cn",
            "sweetness_level",
            "warmth_cn",
            "warmth_effect",
            "ingredients_cn",
            "portions",
            "shelf_life_hours",
        ),
    },
    "snack_portable": {
        "template_id": "snack_portable",
        "category": "food",
        "usable_kind": "CARRY",
        "capability": dict(_CAPABILITY_HANDHELD),
        "declaration": {"surfaces": (), "relocatable": False, "usable_kind": "CARRY"},
        "matter_defaults": {
            "item_kind": "prepared_food",
            "thermal": "room",
            "portions": 2,
            "shelf_life_hours": 72,
        },
        "portions_range": (1, 6),
        "optional_fields": (
            "aroma_cn",
            "taste_note_cn",
            "sweetness_cn",
            "sweetness_level",
            "warmth_cn",
            "warmth_effect",
            "ingredients_cn",
            "portions",
            "shelf_life_hours",
            "reusable_container_spec",
        ),
    },
    "desk_vessel": {
        "template_id": "desk_vessel",
        "category": "daily",
        "usable_kind": "CARRY",
        "capability": dict(_CAPABILITY_HANDHELD),
        "declaration": {"surfaces": (), "relocatable": False, "usable_kind": "CARRY"},
        "matter_defaults": {
            "item_kind": "vessel",
            "capacity_slots": 3,
            "drinkware": True,
            "material_cn": "陶瓷",
        },
        "capacity_slots_range": (1, 6),
        "optional_fields": ("capacity_slots", "drinkware", "material_cn"),
    },
    "decor_fixture": {
        "template_id": "decor_fixture",
        "category": "furnish",
        "usable_kind": "FURNISH",
        "capability": dict(_CAPABILITY_FIXED),
        "declaration": {"surfaces": (), "relocatable": True, "usable_kind": "FURNISH"},
        "matter_defaults": {
            "item_kind": "fixture",
            "surfaces": [],
            "light_band": None,
        },
        "optional_fields": ("surfaces", "light_band", "material_cn"),
    },
    "reading_booklet": {
        "template_id": "reading_booklet",
        "category": "reading",
        "usable_kind": "CARRY",
        "capability": dict(_CAPABILITY_HANDHELD),
        "declaration": {"surfaces": (), "relocatable": False, "usable_kind": "CARRY"},
        "matter_defaults": {
            "item_kind": "paper",
            "paper_like": True,
            "pages_count": 8,
            "topic_tags": [],
            "argument_thesis_cn": "",
            "sample_excerpt_cn": "",
        },
        "pages_count_range": (1, 32),
        "optional_fields": (
            "pages_count",
            "topic_tags",
            "argument_thesis_cn",
            "sample_excerpt_cn",
        ),
    },
}

EVENT_TEMPLATES: dict[str, dict[str, Any]] = {
    "book_swap": {
        "template_id": "book_swap",
        "open_air": False,
        "weather_sensitive": False,
        "required_fields": ("venue_id", "swap_titles", "start_at", "end_at"),
    },
    "tea_tasting": {
        "template_id": "tea_tasting",
        "open_air": False,
        "weather_sensitive": False,
        "required_fields": (
            "venue_id",
            "featured_catalog_item_id",
            "sample_stock",
            "start_at",
            "end_at",
        ),
    },
    "early_closing": {
        "template_id": "early_closing",
        "open_air": False,
        "weather_sensitive": False,
        "required_fields": ("venue_id", "closed_from_hhmm", "reason_notice_cn", "date_iso"),
    },
    "porch_market": {
        "template_id": "porch_market",
        "open_air": True,
        "weather_sensitive": True,
        "required_fields": ("venue_id", "featured_item_ids", "start_at", "end_at"),
    },
}

FORBIDDEN_CANDIDATE_FIELDS: frozenset[str] = frozenset(
    {
        "custom_code",
        "affection_delta",
        "affection_score",
        "force_subject_preference",
        "grant_capability",
        "script",
        "eval",
        "exec",
        "python_code",
        "shell_command",
        "override_need",
        "force_liking",
        "subject_preference_override",
        "bypass_stock",
        "free_money",
    }
)

_COMMON_ITEM_KEYS: frozenset[str] = frozenset(
    {
        "template_id",
        "store_id",
        "name_cn",
        "name",
        "description_cn",
        "description",
        "category",
        "price_tier",
        "price",
        "custom_price",
        "stock_initial",
        "initial_stock",
        "stock",
        "stock_remaining",
        "season",
        "available_from",
        "available_until",
        "source_kind",
        "trigger_reason",
        "attributes",
        "matter_profile",
        "freshness",
        "spoiled",
        "keeper_reserved",
        "keeper_regular_id",
        "keeper_swap_want_cn",
        "keeper_swap_item_refs",
        "amber_inscription",
        "inscription_legibility",
        "material_units",
        "patina_source_item_id",
    }
)

MAX_AMBER_CHARS = 80
ALLOWED_INSCRIPTION_LEGIBILITIES: frozenset[str] = frozenset({"clear", "rain_stained"})
RAIN_STAINED_SUFFIX_CN = "水渍洇开看不清"
_AMBER_RAINY_WEATHERS: frozenset[str] = frozenset(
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
_HEIRLOOM_TEMPLATES: frozenset[str] = frozenset(
    {"reading_booklet", "desk_vessel", "decor_fixture"}
)

KEEPER_SELF_RESERVED_CODE = "KEEPER_SELF_RESERVED"
KEEPER_SELF_RESERVED_DISPLAY_CN = "店主自留 · 暂不出售"
ALLOWED_UNLOCK_VIA: frozenset[str] = frozenset(
    {"cash", "item_swap", "close_regular_courtesy"}
)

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


@dataclass(frozen=True)
class CatalogKeeperReserveSpec:
    """Ch.130 §四 optional shopkeeper self-reserve metadata on a catalog item."""

    keeper_reserved: bool = False
    keeper_regular_id: str = ""
    keeper_swap_want_cn: str = ""
    keeper_swap_item_refs: tuple[str, ...] = ()


def _contains_meat_or_seafood(text: str) -> bool:
    return any(tok in text for tok in _FORBIDDEN_MEAT_SEAFOOD_TOKENS)


def _deterministic_birth_amber_cn(
    *,
    store_id: str,
    name_cn: str,
    template_id: str,
    season: str = "",
) -> str:
    """Ch. 125 §一: Deterministic zero-LLM birth-amber inscription (<= 80 chars, veg-safe)."""

    season_label = {
        "spring": "春日",
        "summer": "夏末",
        "autumn": "秋日",
        "winter": "冬日",
    }.get(str(season or "").strip().lower(), "旧年")
    digest = hashlib.sha256(f"{store_id}|{name_cn}|{template_id}|{season}".encode("utf-8")).digest()
    idx = digest[0] % 3
    if template_id == "reading_booklet":
        templates = (
            f"{season_label}旧书箱里淘来的{name_cn}，扉页边缘留着铅笔小字与晒干海石竹气息。",
            f"在{store_id}木架角落收下的{name_cn}，末页折角处夹着一张旧日车票签。",
            f"{season_label}在渡口等船时翻过的{name_cn}，纸边微黄而铅笔注记依然清晰。",
        )
    elif template_id == "desk_vessel":
        templates = (
            f"{season_label}从旧货架捧回的{name_cn}，器底留着温水久浸出的浅淡釉痕。",
            f"在{store_id}木柜深处寻得的{name_cn}，杯沿摸得到手工拉坯留下的细密纹路。",
            f"{season_label}收在案头木箱里的{name_cn}，胎体厚实，还带着淡淡焙茶暖气。",
        )
    elif template_id == "decor_fixture":
        templates = (
            f"{season_label}旧铺转手留下的{name_cn}，木框转角刻着早年等船时画下的细小记号。",
            f"从{store_id}窗边搬来的{name_cn}，边角被海风吹出柔和包浆与浅淡木纹。",
            f"{season_label}修补过榫头的{name_cn}，底座内侧用铅笔写着一串旧日门牌号。",
        )
    else:
        templates = (
            f"{season_label}初上货架的{name_cn}，边角留着当年手写纸签与淡淡草木气息。",
            f"在{store_id}旧木箱里翻出的{name_cn}，包装纸上还印着细小的旧日邮戳。",
            f"{season_label}留作孤品陈列的{name_cn}，签条背面写着一笔清淡的天气小记。",
        )
    picked = _strip_emojis_and_ctrl(templates[idx])
    if _contains_meat_or_seafood(picked):
        picked = f"{season_label}初见于旧木架的孤品，边角留着铅笔小字与淡淡草木气息。"
    return picked[:MAX_AMBER_CHARS]


def _stain_amber_trailing_clause(amber_text: str) -> str:
    """Ch. 125 §一: Deterministically rain-stain only the trailing clause without erasing origin."""

    clean = _strip_emojis_and_ctrl(str(amber_text or ""))
    if not clean:
        return RAIN_STAINED_SUFFIX_CN
    if RAIN_STAINED_SUFFIX_CN in clean:
        return clean[:MAX_AMBER_CHARS]
    trimmed = clean.rstrip("。！？!?；;，, ")
    cut_pos = -1
    for sep in ("，", "；", "、", ",", ";", "。"):
        pos = trimmed.rfind(sep)
        if pos >= 4 and pos > cut_pos:
            cut_pos = pos
    if cut_pos >= 4:
        lead = trimmed[:cut_pos].rstrip("，,；;、。 ")
    else:
        half = max(4, min(len(trimmed) // 2, MAX_AMBER_CHARS - len(RAIN_STAINED_SUFFIX_CN) - 2))
        lead = trimmed[:half]
    max_lead = MAX_AMBER_CHARS - len(RAIN_STAINED_SUFFIX_CN) - 1
    lead = lead[:max_lead]
    return f"{lead}，{RAIN_STAINED_SUFFIX_CN}"[:MAX_AMBER_CHARS]

_COMMON_EVENT_KEYS: frozenset[str] = frozenset(
    {
        "template_id",
        "event_id",
        "venue_id",
        "store_id",
        "title_cn",
        "description_cn",
        "start_at",
        "end_at",
        "date_iso",
        "closed_from_hhmm",
        "reason_notice_cn",
        "swap_titles",
        "featured_catalog_item_id",
        "sample_stock",
        "featured_item_ids",
        "open_air",
        "weather_sensitive",
        "season",
        "source_kind",
        "trigger_reason",
    }
)

_GENERATION_SOURCE_KINDS: frozenset[str] = frozenset(
    {"llm_scoped_generation", "deterministic_generation"}
)


class WorldCatalogError(ValueError):
    """Domain or safety error for the dynamic content catalog."""

    def __init__(
        self,
        reason_code: str,
        detail: str = "",
        *,
        status_code: int = 400,
        display_cn: str = "",
    ) -> None:
        self.reason_code = str(reason_code or "CATALOG_ERROR")
        self.detail = str(detail or display_cn or self.reason_code)
        self.status_code = int(status_code)
        self.display_cn = str(display_cn or self.detail)
        super().__init__(self.detail)


def _strip_emojis_and_ctrl(text: str) -> str:
    out: list[str] = []
    for ch in text:
        cat = unicodedata.category(ch)
        if cat == "So" or cat.startswith("C"):
            continue
        out.append(ch)
    return " ".join("".join(out).split()).strip()


def _clean_text(raw: Any, *, max_len: int, allow_empty: bool = False) -> Optional[str]:
    if raw is None:
        return "" if allow_empty else None
    if not isinstance(raw, str):
        return None
    if any(ch in raw for ch in "\r\n\x00"):
        return None
    cleaned = _strip_emojis_and_ctrl(raw)
    if not cleaned:
        return "" if allow_empty else None
    if len(cleaned) > max_len:
        return None
    return cleaned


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
    normalized = text[:-1] + "+00:00" if text.endswith(("Z", "z")) else text
    try:
        dt = datetime.fromisoformat(normalized)
    except ValueError:
        return None
    if dt.tzinfo is None or dt.utcoffset() is None:
        return dt.replace(tzinfo=DEFAULT_TZ)
    return dt


def _format_now(now_iso: Optional[str]) -> tuple[datetime, str]:
    dt = _parse_iso(now_iso) if now_iso is not None else datetime.now(DEFAULT_TZ)
    if dt is None:
        raise WorldCatalogError("INVALID_TIMESTAMP", "now_iso must be a valid ISO timestamp")
    return dt, dt.isoformat(timespec="seconds")


def _find_forbidden_key(obj: Any, *, _depth: int = 0) -> Optional[str]:
    if _depth > 16:
        return "__MAX_DEPTH__"
    if isinstance(obj, Mapping):
        for k, v in obj.items():
            key_norm = str(k).strip().lower()
            if key_norm in FORBIDDEN_CANDIDATE_FIELDS:
                return str(k)
            nested = _find_forbidden_key(v, _depth=_depth + 1)
            if nested is not None:
                return nested
    elif isinstance(obj, (list, tuple, set, frozenset)):
        for elem in obj:
            nested = _find_forbidden_key(elem, _depth=_depth + 1)
            if nested is not None:
                return nested
    return None


def _is_symlink_path(path: Path) -> bool:
    try:
        return path.is_symlink()
    except OSError:
        return True


def _resolve_root_and_path(day_root: Path | str) -> tuple[Path, Path, Path]:
    raw_path = Path(str(day_root)).expanduser()
    resolved_root = _instance_paths.resolve_instance_paths(raw_path).day_root
    target = resolved_root.joinpath(*STATE_REL_PATH)
    return raw_path, resolved_root, target


def _assert_no_symlink_chain(raw_root: Path, resolved_root: Path, target_file: Path) -> None:
    lock_file = Path(str(target_file) + ".lock")
    for label, cand in (
        ("input_root", raw_root),
        ("day_root", resolved_root),
        ("world_dir", target_file.parent),
        ("catalog_file", target_file),
        ("catalog_lock", lock_file),
    ):
        if _is_symlink_path(cand):
            raise WorldCatalogError("UNSAFE_SYMLINK", f"{label} must not be a symlink")


def _has_symlink_readonly(raw_root: Path, resolved_root: Path, target_file: Path) -> bool:
    for cand in (raw_root, resolved_root, target_file.parent, target_file):
        if _is_symlink_path(cand):
            return True
    return False


def _empty_state(now_str: Optional[str] = None) -> dict[str, Any]:
    return {
        "schema": SCHEMA,
        "revision": 0,
        "updated_at": now_str,
        "items": {},
        "events": {},
        "store_cooldowns": {},
        "operations": {},
        "committed_op_ring": [],
        "next_op_seq": 0,
        "evicted_up_to_revision": 0,
    }


def _read_state_file_zero_write(target: Path) -> tuple[Optional[dict[str, Any]], bool]:
    try:
        if _is_symlink_path(target) or not target.is_file():
            return None, False
        raw = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return None, False
    if not isinstance(raw, dict):
        return None, False
    if raw.get("schema") != SCHEMA:
        return None, False
    return raw, True


def _atomic_write_json_0600(
    raw_root: Path,
    resolved_root: Path,
    target_file: Path,
    payload: Mapping[str, Any],
) -> None:
    _assert_no_symlink_chain(raw_root, resolved_root, target_file)
    target_file.parent.mkdir(parents=True, exist_ok=True)
    if _is_symlink_path(target_file.parent) or _is_symlink_path(target_file):
        raise WorldCatalogError("UNSAFE_SYMLINK", "symlink detected before atomic write")
    serialized = (
        json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    )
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


def catalog_state_path(day_root: Path | str) -> Path:
    """Resolve canonical ``<day_root>/world/dynamic_content_catalog.json`` (zero-write)."""

    _raw, resolved_root, target = _resolve_root_and_path(day_root)
    return target


def _validate_reusable_container_spec(raw: Any) -> tuple[bool, Optional[dict[str, Any]], Optional[str]]:
    if raw is None:
        return True, None, None
    if not isinstance(raw, Mapping):
        return False, None, "INVALID_REUSABLE_CONTAINER_SPEC"
    forbidden = _find_forbidden_key(raw)
    if forbidden is not None:
        return False, None, "FORBIDDEN_CANDIDATE_FIELD"
    allowed_keys = frozenset(
        {
            "container_kind",
            "label_cn",
            "capacity_slots",
            "drinkware",
            "supported_capabilities",
            "material_cn",
        }
    )
    if not set(raw.keys()).issubset(allowed_keys):
        return False, None, "FORBIDDEN_CANDIDATE_FIELD"
    container_kind = _clean_text(raw.get("container_kind") or "cookie_tin", max_len=48)
    if not container_kind or not _SAFE_ID_RE.fullmatch(container_kind):
        return False, None, "INVALID_REUSABLE_CONTAINER_SPEC"
    label_cn = _clean_text(raw.get("label_cn") or "铁皮收纳盒", max_len=48)
    if not label_cn:
        return False, None, "INVALID_REUSABLE_CONTAINER_SPEC"
    raw_cap = raw.get("capacity_slots", 4)
    if isinstance(raw_cap, bool) or not isinstance(raw_cap, int) or not (1 <= raw_cap <= 12):
        return False, None, "INVALID_REUSABLE_CONTAINER_SPEC"
    drinkware = bool(raw.get("drinkware", False))
    if "drinkware" in raw and not isinstance(raw["drinkware"], bool):
        return False, None, "INVALID_REUSABLE_CONTAINER_SPEC"
    raw_caps = raw.get("supported_capabilities")
    if raw_caps is None:
        caps = ["STORE_ITEMS", "ATTACH_LABEL", "ADD_NOTE"]
        if drinkware:
            caps.append("BREW_OR_DRINK")
    else:
        if not isinstance(raw_caps, Sequence) or isinstance(raw_caps, (str, bytes)):
            return False, None, "INVALID_REUSABLE_CONTAINER_SPEC"
        caps = []
        for c in raw_caps:
            if not isinstance(c, str) or c not in ALLOWED_CONTAINER_CAPABILITIES:
                return False, None, "UNSUPPORTED_CAPABILITY_TEMPLATE"
            if c not in caps:
                caps.append(c)
        if not caps:
            return False, None, "INVALID_REUSABLE_CONTAINER_SPEC"
    material_cn = _clean_text(raw.get("material_cn") or "", max_len=32, allow_empty=True)
    if material_cn is None:
        return False, None, "INVALID_REUSABLE_CONTAINER_SPEC"
    cleaned: dict[str, Any] = {
        "container_kind": container_kind,
        "label_cn": label_cn,
        "capacity_slots": int(raw_cap),
        "drinkware": drinkware,
        "supported_capabilities": caps,
    }
    if material_cn:
        cleaned["material_cn"] = material_cn
    return True, cleaned, None


def _validate_consumable_sensory_fields(
    pick_fn: Any,
) -> tuple[bool, Optional[dict[str, Any]], Optional[str]]:
    """Validate optional bounded vegetarian-safe flavor/warmth/ingredient fields."""

    aroma_cn = _clean_text(pick_fn("aroma_cn", ""), max_len=60, allow_empty=True)
    taste_note_cn = _clean_text(pick_fn("taste_note_cn", ""), max_len=80, allow_empty=True)
    if aroma_cn is None or taste_note_cn is None:
        return False, None, "INVALID_TEMPLATE_ATTRIBUTES"
    if _contains_meat_or_seafood(aroma_cn) or _contains_meat_or_seafood(taste_note_cn):
        return False, None, "NON_VEGETARIAN_ITEM"

    raw_sw_cn = pick_fn("sweetness_cn", None)
    sweetness_cn = ""
    if raw_sw_cn is not None:
        cleaned_sw = _clean_text(raw_sw_cn, max_len=MAX_SWEETNESS_CHARS, allow_empty=True)
        if cleaned_sw is None:
            return False, None, "INVALID_TEMPLATE_ATTRIBUTES"
        if _contains_meat_or_seafood(cleaned_sw):
            return False, None, "NON_VEGETARIAN_ITEM"
        sweetness_cn = cleaned_sw

    raw_sw_lvl = pick_fn("sweetness_level", None)
    sweetness_level: Optional[str] = None
    if raw_sw_lvl is not None:
        if not isinstance(raw_sw_lvl, str):
            return False, None, "INVALID_TEMPLATE_ATTRIBUTES"
        lvl = raw_sw_lvl.strip().lower()
        if lvl:
            if lvl not in ALLOWED_SWEETNESS_LEVELS:
                return False, None, "INVALID_TEMPLATE_ATTRIBUTES"
            sweetness_level = lvl

    raw_w_cn = pick_fn("warmth_cn", None)
    warmth_cn = ""
    if raw_w_cn is not None:
        cleaned_w = _clean_text(raw_w_cn, max_len=MAX_WARMTH_CHARS, allow_empty=True)
        if cleaned_w is None:
            return False, None, "INVALID_TEMPLATE_ATTRIBUTES"
        if _contains_meat_or_seafood(cleaned_w):
            return False, None, "NON_VEGETARIAN_ITEM"
        warmth_cn = cleaned_w

    raw_w_eff = pick_fn("warmth_effect", None)
    warmth_effect: Optional[str] = None
    if raw_w_eff is not None:
        if not isinstance(raw_w_eff, str):
            return False, None, "INVALID_TEMPLATE_ATTRIBUTES"
        eff = raw_w_eff.strip().lower()
        if eff:
            if eff not in ALLOWED_WARMTH_EFFECTS:
                return False, None, "INVALID_TEMPLATE_ATTRIBUTES"
            warmth_effect = eff

    raw_ing = pick_fn("ingredients_cn", None)
    ingredients_cn: list[str] = []
    if raw_ing is not None:
        if (
            not isinstance(raw_ing, (list, tuple))
            or len(raw_ing) > MAX_INGREDIENTS_COUNT
        ):
            return False, None, "INVALID_TEMPLATE_ATTRIBUTES"
        for elem in raw_ing:
            cleaned_ing = _clean_text(elem, max_len=MAX_INGREDIENT_ITEM_CHARS)
            if not cleaned_ing:
                return False, None, "INVALID_TEMPLATE_ATTRIBUTES"
            if _contains_meat_or_seafood(cleaned_ing):
                return False, None, "NON_VEGETARIAN_ITEM"
            if cleaned_ing not in ingredients_cn:
                ingredients_cn.append(cleaned_ing)

    return (
        True,
        {
            "aroma_cn": aroma_cn,
            "taste_note_cn": taste_note_cn,
            "sweetness_cn": sweetness_cn,
            "sweetness_level": sweetness_level,
            "warmth_cn": warmth_cn,
            "warmth_effect": warmth_effect,
            "ingredients_cn": ingredients_cn,
        },
        None,
    )


def validate_candidate_item(
    raw: Mapping[str, Any],
    *,
    allowed_store_ids: Optional[Sequence[str]] = None,
) -> tuple[bool, Optional[dict[str, Any]], Optional[str]]:
    """Validate one candidate item against the 6 canonical capability templates."""

    if not isinstance(raw, Mapping):
        return False, None, "INVALID_CANDIDATE_ITEM"

    if _find_forbidden_key(raw) is not None:
        return False, None, "FORBIDDEN_CANDIDATE_FIELD"

    template_id = str(raw.get("template_id") or "").strip()
    template = ITEM_CAPABILITY_TEMPLATES.get(template_id)
    if template is None:
        return False, None, "UNSUPPORTED_CAPABILITY_TEMPLATE"

    allowed_top_keys = _COMMON_ITEM_KEYS | frozenset(template.get("optional_fields") or ())
    unknown_keys = set(raw.keys()) - allowed_top_keys
    if unknown_keys:
        return False, None, "FORBIDDEN_CANDIDATE_FIELD"

    store_id = str(raw.get("store_id") or "").strip()
    if not store_id or not _SAFE_ID_RE.fullmatch(store_id):
        return False, None, "INVALID_STORE_ID"
    if allowed_store_ids is not None:
        allowed_set = {str(s).strip() for s in allowed_store_ids if str(s).strip()}
        if store_id not in allowed_set:
            return False, None, "STORE_NOT_ALLOWED"

    name_cn = _clean_text(
        raw.get("name_cn") if raw.get("name_cn") is not None else raw.get("name"),
        max_len=40,
    )
    if not name_cn:
        return False, None, "INVALID_ITEM_NAME"

    raw_desc = (
        raw.get("description_cn")
        if raw.get("description_cn") is not None
        else raw.get("description")
    )
    if raw_desc is None:
        description_cn = f"在售的{name_cn}"
    else:
        description_cn = _clean_text(raw_desc, max_len=120)
        if not description_cn:
            return False, None, "INVALID_ITEM_DESCRIPTION"

    category = str(template["category"])
    explicit_cat = raw.get("category")
    if explicit_cat is not None and str(explicit_cat).strip() != category:
        return False, None, "TEMPLATE_CATEGORY_MISMATCH"

    price_tier = str(raw.get("price_tier") or "standard").strip()
    if price_tier not in _storefront.PRICE_TIERS:
        return False, None, "INVALID_PRICE_TIER"

    raw_price = raw.get("custom_price") if raw.get("custom_price") is not None else raw.get("price")
    custom_price: Optional[int] = None
    if raw_price is not None:
        if (
            isinstance(raw_price, bool)
            or not isinstance(raw_price, int)
            or not (_CUSTOM_PRICE_MIN <= raw_price <= _CUSTOM_PRICE_MAX)
        ):
            return False, None, "INVALID_ITEM_PRICE"
        custom_price = int(raw_price)

    price = _storefront.resolve_item_price_jpy(
        location_id=store_id,
        category=category,
        price_tier=price_tier,
        item_name=name_cn,
        custom_price=custom_price,
    )

    raw_stock_init = (
        raw.get("stock_initial")
        if raw.get("stock_initial") is not None
        else (
            raw.get("initial_stock")
            if raw.get("initial_stock") is not None
            else raw.get("stock", DEFAULT_INITIAL_STOCK)
        )
    )
    if (
        isinstance(raw_stock_init, bool)
        or not isinstance(raw_stock_init, int)
        or not (1 <= raw_stock_init <= MAX_STOCK_UNITS)
    ):
        return False, None, "INVALID_STOCK_VALUE"
    stock_initial = int(raw_stock_init)

    raw_stock_rem = raw.get("stock_remaining")
    if raw_stock_rem is None:
        stock_remaining = stock_initial
    else:
        if (
            isinstance(raw_stock_rem, bool)
            or not isinstance(raw_stock_rem, int)
            or not (0 <= raw_stock_rem <= stock_initial)
        ):
            return False, None, "INVALID_STOCK_VALUE"
        stock_remaining = int(raw_stock_rem)

    # Merge optional nested attributes / matter_profile cleanly without forbidden keys.
    extra_attr_sources: list[Mapping[str, Any]] = []
    for container_key in ("matter_profile", "attributes"):
        block = raw.get(container_key)
        if block is not None:
            if not isinstance(block, Mapping):
                return False, None, "INVALID_TEMPLATE_ATTRIBUTES"
            allowed_sub = (
                frozenset(template.get("optional_fields") or ())
                | frozenset((template.get("matter_defaults") or {}).keys())
                | frozenset({"material_units"})
            )
            if not set(block.keys()).issubset(allowed_sub):
                return False, None, "FORBIDDEN_CANDIDATE_FIELD"
            extra_attr_sources.append(block)

    def _pick(field: str, default: Any = None) -> Any:
        if field in raw and raw[field] is not None:
            return raw[field]
        for src in extra_attr_sources:
            if field in src and src[field] is not None:
                return src[field]
        return default

    matter_profile: dict[str, Any] = copy.deepcopy(template["matter_defaults"])
    declaration: dict[str, Any] = dict(template["declaration"])
    capability: dict[str, Any] = dict(template["capability"])
    reusable_container_spec: Optional[dict[str, Any]] = None
    light_band: Optional[str] = None
    surfaces_list: list[str] = []

    if template_id == "drink_warm":
        if _contains_meat_or_seafood(name_cn) or _contains_meat_or_seafood(description_cn):
            return False, None, "NON_VEGETARIAN_ITEM"
        portions = _pick("portions", 1)
        if isinstance(portions, bool) or not isinstance(portions, int) or not (1 <= portions <= 4):
            return False, None, "INVALID_TEMPLATE_ATTRIBUTES"
        shelf_life = _pick("shelf_life_hours", 12)
        if isinstance(shelf_life, bool) or not isinstance(shelf_life, int) or not (1 <= shelf_life <= 168):
            return False, None, "INVALID_TEMPLATE_ATTRIBUTES"
        ok_sens, sensory, sens_err = _validate_consumable_sensory_fields(_pick)
        if not ok_sens or sensory is None:
            return False, None, sens_err or "INVALID_TEMPLATE_ATTRIBUTES"
        matter_profile.update(
            {
                "portions": int(portions),
                "shelf_life_hours": int(shelf_life),
                **sensory,
            }
        )
    elif template_id == "meal_light":
        if _contains_meat_or_seafood(name_cn) or _contains_meat_or_seafood(description_cn):
            return False, None, "NON_VEGETARIAN_ITEM"
        portions = _pick("portions", 1)
        if isinstance(portions, bool) or not isinstance(portions, int) or not (1 <= portions <= 4):
            return False, None, "INVALID_TEMPLATE_ATTRIBUTES"
        shelf_life = _pick("shelf_life_hours", 24)
        if isinstance(shelf_life, bool) or not isinstance(shelf_life, int) or not (1 <= shelf_life <= 168):
            return False, None, "INVALID_TEMPLATE_ATTRIBUTES"
        ok_sens, sensory, sens_err = _validate_consumable_sensory_fields(_pick)
        if not ok_sens or sensory is None:
            return False, None, sens_err or "INVALID_TEMPLATE_ATTRIBUTES"
        matter_profile.update(
            {
                "portions": int(portions),
                "shelf_life_hours": int(shelf_life),
                **sensory,
            }
        )
    elif template_id == "snack_portable":
        if _contains_meat_or_seafood(name_cn) or _contains_meat_or_seafood(description_cn):
            return False, None, "NON_VEGETARIAN_ITEM"
        portions = _pick("portions", 2)
        if isinstance(portions, bool) or not isinstance(portions, int) or not (1 <= portions <= 6):
            return False, None, "INVALID_TEMPLATE_ATTRIBUTES"
        shelf_life = _pick("shelf_life_hours", 72)
        if isinstance(shelf_life, bool) or not isinstance(shelf_life, int) or not (1 <= shelf_life <= 720):
            return False, None, "INVALID_TEMPLATE_ATTRIBUTES"
        ok_sens, sensory, sens_err = _validate_consumable_sensory_fields(_pick)
        if not ok_sens or sensory is None:
            return False, None, sens_err or "INVALID_TEMPLATE_ATTRIBUTES"
        ok_spec, cleaned_spec, spec_err = _validate_reusable_container_spec(
            _pick("reusable_container_spec", None)
        )
        if not ok_spec:
            return False, None, spec_err or "INVALID_REUSABLE_CONTAINER_SPEC"
        reusable_container_spec = cleaned_spec
        matter_profile.update(
            {
                "portions": int(portions),
                "shelf_life_hours": int(shelf_life),
                **sensory,
                "reusable_container_spec": copy.deepcopy(cleaned_spec),
            }
        )
    elif template_id == "desk_vessel":
        cap_slots = _pick("capacity_slots", 3)
        if isinstance(cap_slots, bool) or not isinstance(cap_slots, int) or not (1 <= cap_slots <= 6):
            return False, None, "INVALID_TEMPLATE_ATTRIBUTES"
        raw_drinkware = _pick("drinkware", True)
        if not isinstance(raw_drinkware, bool):
            return False, None, "INVALID_TEMPLATE_ATTRIBUTES"
        material_cn = _clean_text(_pick("material_cn", "陶瓷"), max_len=32)
        if not material_cn:
            return False, None, "INVALID_TEMPLATE_ATTRIBUTES"
        matter_profile.update(
            {
                "capacity_slots": int(cap_slots),
                "drinkware": bool(raw_drinkware),
                "material_cn": material_cn,
            }
        )
    elif template_id == "decor_fixture":
        raw_surfaces = _pick("surfaces", ())
        if raw_surfaces is None:
            raw_surfaces = ()
        if not isinstance(raw_surfaces, (list, tuple)):
            return False, None, "INVALID_TEMPLATE_ATTRIBUTES"
        for surf in raw_surfaces:
            if not isinstance(surf, str) or surf not in ALLOWED_FIXTURE_SURFACES:
                return False, None, "INVALID_TEMPLATE_ATTRIBUTES"
            if surf not in surfaces_list:
                surfaces_list.append(surf)
        raw_band = _pick("light_band", None)
        if raw_band is not None:
            if not isinstance(raw_band, str) or raw_band.strip() not in ("dim", "moderate", "bright"):
                return False, None, "INVALID_LIGHT_BAND"
            light_band = raw_band.strip()
        material_cn = _clean_text(_pick("material_cn", ""), max_len=32, allow_empty=True)
        if material_cn is None:
            return False, None, "INVALID_TEMPLATE_ATTRIBUTES"
        declaration = {
            "surfaces": list(surfaces_list),
            "relocatable": True,
            "usable_kind": "FURNISH",
        }
        if light_band is not None:
            declaration["light_band"] = light_band
        matter_profile.update(
            {
                "surfaces": list(surfaces_list),
                "light_band": light_band,
            }
        )
        if material_cn:
            matter_profile["material_cn"] = material_cn
    elif template_id == "reading_booklet":
        pages_count = _pick("pages_count", 8)
        if isinstance(pages_count, bool) or not isinstance(pages_count, int) or not (1 <= pages_count <= 32):
            return False, None, "INVALID_TEMPLATE_ATTRIBUTES"
        raw_tags = _pick("topic_tags", [])
        if not isinstance(raw_tags, (list, tuple)) or len(raw_tags) > 6:
            return False, None, "INVALID_TEMPLATE_ATTRIBUTES"
        tags: list[str] = []
        for tag in raw_tags:
            cleaned_tag = _clean_text(tag, max_len=24)
            if not cleaned_tag:
                return False, None, "INVALID_TEMPLATE_ATTRIBUTES"
            if cleaned_tag not in tags:
                tags.append(cleaned_tag)
        thesis_cn = _clean_text(_pick("argument_thesis_cn", ""), max_len=160, allow_empty=True)
        excerpt_cn = _clean_text(_pick("sample_excerpt_cn", ""), max_len=240, allow_empty=True)
        if thesis_cn is None or excerpt_cn is None:
            return False, None, "INVALID_TEMPLATE_ATTRIBUTES"
        matter_profile.update(
            {
                "pages_count": int(pages_count),
                "topic_tags": tags,
                "argument_thesis_cn": thesis_cn,
                "sample_excerpt_cn": excerpt_cn,
            }
        )

    season = _clean_text(raw.get("season") or "", max_len=24, allow_empty=True)
    if season is None:
        return False, None, "INVALID_TEMPLATE_ATTRIBUTES"

    available_from = raw.get("available_from")
    available_until = raw.get("available_until")
    avail_from_iso: Optional[str] = None
    avail_until_iso: Optional[str] = None
    if available_from is not None:
        dt_from = _parse_iso(available_from)
        if dt_from is None:
            return False, None, "INVALID_TIMESTAMP"
        avail_from_iso = dt_from.isoformat(timespec="seconds")
    if available_until is not None:
        dt_until = _parse_iso(available_until)
        if dt_until is None:
            return False, None, "INVALID_TIMESTAMP"
        avail_until_iso = dt_until.isoformat(timespec="seconds")

    raw_keeper_reserved = raw.get("keeper_reserved", False)
    if not isinstance(raw_keeper_reserved, bool):
        return False, None, "INVALID_KEEPER_RESERVE_SPEC"
    keeper_reserved = bool(raw_keeper_reserved)

    raw_keeper_reg = raw.get("keeper_regular_id")
    keeper_regular_id = ""
    if raw_keeper_reg is not None and str(raw_keeper_reg).strip():
        cand_reg = str(raw_keeper_reg).strip()
        if not _SAFE_ID_RE.fullmatch(cand_reg):
            return False, None, "INVALID_KEEPER_RESERVE_SPEC"
        keeper_regular_id = cand_reg

    keeper_swap_want_cn = _clean_text(
        raw.get("keeper_swap_want_cn") or "", max_len=80, allow_empty=True
    )
    if keeper_swap_want_cn is None or _contains_meat_or_seafood(keeper_swap_want_cn):
        return False, None, "INVALID_KEEPER_RESERVE_SPEC"

    raw_swap_refs = raw.get("keeper_swap_item_refs", ())
    if raw_swap_refs is None:
        raw_swap_refs = ()
    if (
        not isinstance(raw_swap_refs, Sequence)
        or isinstance(raw_swap_refs, (str, bytes))
        or len(raw_swap_refs) > 16
    ):
        return False, None, "INVALID_KEEPER_RESERVE_SPEC"
    clean_swap_refs: list[str] = []
    for ref in raw_swap_refs:
        if not isinstance(ref, str):
            return False, None, "INVALID_KEEPER_RESERVE_SPEC"
        ref_clean = ref.strip()
        if not ref_clean or not _SAFE_ID_RE.fullmatch(ref_clean) or _contains_meat_or_seafood(ref_clean):
            return False, None, "INVALID_KEEPER_RESERVE_SPEC"
        if ref_clean not in clean_swap_refs:
            clean_swap_refs.append(ref_clean)

    if keeper_reserved and (_contains_meat_or_seafood(name_cn) or _contains_meat_or_seafood(description_cn)):
        return False, None, "INVALID_KEEPER_RESERVE_SPEC"

    keeper_spec = CatalogKeeperReserveSpec(
        keeper_reserved=keeper_reserved,
        keeper_regular_id=keeper_regular_id,
        keeper_swap_want_cn=keeper_swap_want_cn,
        keeper_swap_item_refs=tuple(clean_swap_refs),
    )

    # Ch. 125 §一: Birth-Amber inscription, legibility, material_units & patina_source_item_id
    raw_amber = raw.get("amber_inscription")
    amber_inscription = ""
    if raw_amber is not None:
        cleaned_amber = _clean_text(raw_amber, max_len=MAX_AMBER_CHARS, allow_empty=True)
        if cleaned_amber is None or _contains_meat_or_seafood(cleaned_amber):
            return False, None, "INVALID_AMBER_INSCRIPTION"
        amber_inscription = cleaned_amber

    raw_legibility = raw.get("inscription_legibility")
    if raw_legibility is None or str(raw_legibility).strip() == "":
        inscription_legibility = "clear"
    else:
        if not isinstance(raw_legibility, str) or raw_legibility.strip() not in ALLOWED_INSCRIPTION_LEGIBILITIES:
            return False, None, "INVALID_AMBER_INSCRIPTION"
        inscription_legibility = raw_legibility.strip()

    raw_mat_units = _pick("material_units", None)
    material_units: Optional[int] = None
    if raw_mat_units is not None:
        if isinstance(raw_mat_units, bool) or not isinstance(raw_mat_units, int) or not (1 <= raw_mat_units <= 24):
            return False, None, "INVALID_TEMPLATE_ATTRIBUTES"
        material_units = int(raw_mat_units)
        matter_profile["material_units"] = material_units

    raw_patina_src = raw.get("patina_source_item_id")
    patina_source_item_id = ""
    if raw_patina_src is not None and str(raw_patina_src).strip():
        if not isinstance(raw_patina_src, str):
            return False, None, "INVALID_TEMPLATE_ATTRIBUTES"
        cand_patina = raw_patina_src.strip()
        if not _SAFE_ID_RE.fullmatch(cand_patina) or _contains_meat_or_seafood(cand_patina):
            return False, None, "INVALID_TEMPLATE_ATTRIBUTES"
        patina_source_item_id = cand_patina

    catalog_item_id = _storefront.stable_shop_item_id(store_id, name_cn, category)
    consumable_declaration = _storefront.consumable_declaration_for(category, price_tier)

    # Ensure declaration surfaces is JSON-serializable list while keeping canonical keys.
    decl_json = dict(declaration)
    decl_json["surfaces"] = list(decl_json.get("surfaces") or ())

    record: dict[str, Any] = {
        "catalog_item_id": catalog_item_id,
        "template_id": template_id,
        "store_id": store_id,
        "name_cn": name_cn,
        "name": name_cn,
        "description_cn": description_cn,
        "description": description_cn,
        "category": category,
        "price_tier": price_tier,
        "price": int(price),
        "currency": CURRENCY,
        "usable_kind": str(template["usable_kind"]),
        "capability": capability,
        "declaration": decl_json,
        "consumable_declaration": consumable_declaration,
        "matter_profile": matter_profile,
        "stock_initial": stock_initial,
        "stock_remaining": stock_remaining,
        "total_sold": 0,
        "season": season,
        "available_from": avail_from_iso,
        "available_until": avail_until_iso,
        "is_dynamic_catalog_item": True,
        "is_open_store_item": True,
        "open_order": False,
        "keeper_reserved": keeper_spec.keeper_reserved,
        "keeper_regular_id": keeper_spec.keeper_regular_id,
        "keeper_swap_want_cn": keeper_spec.keeper_swap_want_cn,
        "keeper_swap_item_refs": keeper_spec.keeper_swap_item_refs,
        "amber_inscription": amber_inscription,
        "amber_origin_inscription": amber_inscription,
        "inscription_legibility": inscription_legibility,
        "patina_source_item_id": patina_source_item_id,
    }
    if material_units is not None:
        record["material_units"] = material_units
    if keeper_spec.keeper_reserved:
        record["keeper_display_tag_cn"] = KEEPER_SELF_RESERVED_DISPLAY_CN
    if template_id in _CONSUMABLE_TEMPLATES:
        record["aroma_cn"] = str(matter_profile.get("aroma_cn") or "")
        record["taste_note_cn"] = str(matter_profile.get("taste_note_cn") or "")
        record["sweetness_cn"] = str(matter_profile.get("sweetness_cn") or "")
        record["sweetness_level"] = matter_profile.get("sweetness_level")
        record["warmth_cn"] = str(matter_profile.get("warmth_cn") or "")
        record["warmth_effect"] = matter_profile.get("warmth_effect")
        record["ingredients_cn"] = list(matter_profile.get("ingredients_cn") or [])
    if reusable_container_spec is not None:
        record["reusable_container_spec"] = copy.deepcopy(reusable_container_spec)
    if template_id == "decor_fixture":
        record["surfaces"] = list(surfaces_list)
        record["light_band"] = light_band
    return True, record, None


def validate_candidate_event(
    raw: Mapping[str, Any],
    *,
    allowed_venue_ids: Optional[Sequence[str]] = None,
) -> tuple[bool, Optional[dict[str, Any]], Optional[str]]:
    """Validate one candidate event against the 4 canonical event templates."""

    if not isinstance(raw, Mapping):
        return False, None, "INVALID_CANDIDATE_EVENT"

    if _find_forbidden_key(raw) is not None:
        return False, None, "FORBIDDEN_CANDIDATE_FIELD"

    template_id = str(raw.get("template_id") or "").strip()
    template = EVENT_TEMPLATES.get(template_id)
    if template is None:
        return False, None, "UNSUPPORTED_CAPABILITY_TEMPLATE"

    unknown_keys = set(raw.keys()) - _COMMON_EVENT_KEYS
    if unknown_keys:
        return False, None, "FORBIDDEN_CANDIDATE_FIELD"

    venue_id = str(raw.get("venue_id") or raw.get("store_id") or "").strip()
    if not venue_id or not _SAFE_ID_RE.fullmatch(venue_id):
        return False, None, "INVALID_VENUE_ID"
    if allowed_venue_ids is not None:
        allowed_set = {str(v).strip() for v in allowed_venue_ids if str(v).strip()}
        if venue_id not in allowed_set:
            return False, None, "VENUE_NOT_ALLOWED"

    title_cn = _clean_text(raw.get("title_cn") or "", max_len=60, allow_empty=True)
    desc_cn = _clean_text(raw.get("description_cn") or "", max_len=160, allow_empty=True)
    if title_cn is None or desc_cn is None:
        return False, None, "INVALID_EVENT_TEXT"

    record: dict[str, Any] = {
        "template_id": template_id,
        "venue_id": venue_id,
        "open_air": bool(template["open_air"]),
        "weather_sensitive": bool(template["weather_sensitive"]),
    }

    if template_id == "book_swap":
        raw_titles = raw.get("swap_titles")
        if not isinstance(raw_titles, (list, tuple)) or not (1 <= len(raw_titles) <= 8):
            return False, None, "INVALID_EVENT_FIELDS"
        titles: list[str] = []
        for t in raw_titles:
            ct = _clean_text(t, max_len=48)
            if not ct:
                return False, None, "INVALID_EVENT_FIELDS"
            if ct not in titles:
                titles.append(ct)
        dt_s = _parse_iso(raw.get("start_at"))
        dt_e = _parse_iso(raw.get("end_at"))
        if dt_s is None or dt_e is None or dt_e <= dt_s:
            return False, None, "INVALID_EVENT_WINDOW"
        record.update(
            {
                "title_cn": title_cn or "店内旧书交换角",
                "description_cn": desc_cn or f"{venue_id}开展旧书交换",
                "swap_titles": titles,
                "start_at": dt_s.isoformat(timespec="seconds"),
                "end_at": dt_e.isoformat(timespec="seconds"),
            }
        )
    elif template_id == "tea_tasting":
        feat_id = str(raw.get("featured_catalog_item_id") or "").strip()
        if not feat_id or not _SAFE_ID_RE.fullmatch(feat_id):
            return False, None, "INVALID_EVENT_FIELDS"
        sample_stock = raw.get("sample_stock")
        if (
            isinstance(sample_stock, bool)
            or not isinstance(sample_stock, int)
            or not (1 <= sample_stock <= 50)
        ):
            return False, None, "INVALID_EVENT_FIELDS"
        dt_s = _parse_iso(raw.get("start_at"))
        dt_e = _parse_iso(raw.get("end_at"))
        if dt_s is None or dt_e is None or dt_e <= dt_s:
            return False, None, "INVALID_EVENT_WINDOW"
        record.update(
            {
                "title_cn": title_cn or "当季试茶席",
                "description_cn": desc_cn or f"{venue_id}提供当季茶饮试饮",
                "featured_catalog_item_id": feat_id,
                "sample_stock": int(sample_stock),
                "start_at": dt_s.isoformat(timespec="seconds"),
                "end_at": dt_e.isoformat(timespec="seconds"),
            }
        )
    elif template_id == "early_closing":
        closed_from = str(raw.get("closed_from_hhmm") or "").strip()
        if not _HHMM_RE.fullmatch(closed_from):
            return False, None, "INVALID_EVENT_FIELDS"
        date_iso = str(raw.get("date_iso") or "").strip()
        if not _DATE_ISO_RE.fullmatch(date_iso):
            return False, None, "INVALID_EVENT_FIELDS"
        reason_notice = _clean_text(raw.get("reason_notice_cn"), max_len=120)
        if not reason_notice:
            return False, None, "INVALID_EVENT_FIELDS"
        record.update(
            {
                "title_cn": title_cn or "临时提前打烊告示",
                "description_cn": desc_cn or reason_notice,
                "closed_from_hhmm": closed_from,
                "reason_notice_cn": reason_notice,
                "date_iso": date_iso,
            }
        )
    elif template_id == "porch_market":
        raw_ids = raw.get("featured_item_ids")
        if not isinstance(raw_ids, (list, tuple)) or len(raw_ids) > 12:
            return False, None, "INVALID_EVENT_FIELDS"
        feat_ids: list[str] = []
        for fid in raw_ids:
            f_str = str(fid or "").strip()
            if not f_str or not _SAFE_ID_RE.fullmatch(f_str):
                return False, None, "INVALID_EVENT_FIELDS"
            if f_str not in feat_ids:
                feat_ids.append(f_str)
        dt_s = _parse_iso(raw.get("start_at"))
        dt_e = _parse_iso(raw.get("end_at"))
        if dt_s is None or dt_e is None or dt_e <= dt_s:
            return False, None, "INVALID_EVENT_WINDOW"
        record.update(
            {
                "title_cn": title_cn or "檐下露天小集",
                "description_cn": desc_cn or f"{venue_id}门口摆出露天小摊",
                "featured_item_ids": feat_ids,
                "start_at": dt_s.isoformat(timespec="seconds"),
                "end_at": dt_e.isoformat(timespec="seconds"),
            }
        )

    season = _clean_text(raw.get("season") or "", max_len=24, allow_empty=True)
    if season is None:
        return False, None, "INVALID_EVENT_FIELDS"
    record["season"] = season

    raw_eid = raw.get("event_id")
    if raw_eid is not None:
        eid = str(raw_eid).strip()
        if not eid or not _SAFE_ID_RE.fullmatch(eid):
            return False, None, "INVALID_EVENT_ID"
        record["event_id"] = eid
    else:
        anchor = record.get("start_at") or record.get("date_iso") or ""
        digest = hashlib.sha256(
            f"{venue_id}|{template_id}|{anchor}|{record['title_cn']}".encode("utf-8")
        ).hexdigest()[:10]
        safe_venue = re.sub(r"[^A-Za-z0-9._-]+", "_", venue_id).strip("_")[:32] or "venue"
        record["event_id"] = f"evt:{safe_venue}:{template_id}:{digest}"

    return True, record, None


_BUILTIN_KEEPER_KEEPSAKE_RAW_SPECS: tuple[dict[str, Any], ...] = (
    {
        "template_id": "reading_booklet",
        "store_id": "old_bookshop",
        "name_cn": "店主自留 · 绝版旧诗集",
        "description_cn": "店主自留 · 暂不出售。周叔压在柜台玻璃下的早年活字排印小诗集，纸边微黄而装帧完好。",
        "price_tier": "hearty",
        "price": 1280,
        "stock_initial": 1,
        "pages_count": 24,
        "topic_tags": ["旧诗集", "活字印本", "小店旧藏"],
        "argument_thesis_cn": "收录海坡小镇早年散佚的四季短诗与散记。",
        "sample_excerpt_cn": "雨停后的石阶留着一盏路灯的倒影。",
        "keeper_reserved": True,
        "keeper_regular_id": "uncle_zhou",
        "keeper_swap_want_cn": "早年地方诗刊散页或手绘木刻藏书票",
        "keeper_swap_item_refs": (
            "rare_poetry_chapbook",
            "woodcut_exlibris",
            "vintage_zine_issue",
            "handbound_verse_notes",
        ),
    },
    {
        "template_id": "desk_vessel",
        "store_id": "bakery_corner",
        "name_cn": "店主自留 · 老面麦芽罐",
        "description_cn": "店主自留 · 暂不出售。林姨留在木架顶层的粗陶老面麦芽罐，釉色温润厚实。",
        "price_tier": "hearty",
        "price": 1200,
        "stock_initial": 1,
        "capacity_slots": 3,
        "drinkware": False,
        "material_cn": "粗陶木盖",
        "keeper_reserved": True,
        "keeper_regular_id": "auntie_lin",
        "keeper_swap_want_cn": "晒干的秋日桂花罐或山野风干木玫瑰枝",
        "keeper_swap_item_refs": (
            "dried_osmanthus_jar",
            "dried_wood_rose",
            "mountain_herb_bundle",
            "autumn_malt_starter",
        ),
    },
)


def _build_builtin_keeper_keepsakes() -> tuple[dict[str, Any], ...]:
    built: list[dict[str, Any]] = []
    for raw_spec in _BUILTIN_KEEPER_KEEPSAKE_RAW_SPECS:
        ok, norm, err = validate_candidate_item(raw_spec)
        if not ok or norm is None:  # pragma: no cover
            raise RuntimeError(f"Invalid builtin keeper keepsake {raw_spec!r}: {err}")
        norm["source_kind"] = "builtin_keeper_keepsake"
        norm["trigger_reason"] = "KEEPER_SELF_RESERVE"
        built.append(norm)
    return tuple(built)


KEEPER_KEEPSAKE_ITEMS: tuple[dict[str, Any], ...] = _build_builtin_keeper_keepsakes()
KEEPER_KEEPSAKES_BY_ID: dict[str, dict[str, Any]] = {
    row["catalog_item_id"]: row for row in KEEPER_KEEPSAKE_ITEMS
}


def get_keeper_keepsake_items() -> list[dict[str, Any]]:
    """Return deep copies of the 2 canonical non-meat shopkeeper self-reserved keepsakes."""

    return [copy.deepcopy(row) for row in KEEPER_KEEPSAKE_ITEMS]


def _normalize_keeper_fields_inplace(entry: dict[str, Any]) -> dict[str, Any]:
    reserved = bool(entry.get("keeper_reserved", False))
    entry["keeper_reserved"] = reserved
    entry["keeper_regular_id"] = str(entry.get("keeper_regular_id") or "").strip()
    entry["keeper_swap_want_cn"] = str(entry.get("keeper_swap_want_cn") or "").strip()
    raw_refs = entry.get("keeper_swap_item_refs")
    if isinstance(raw_refs, Sequence) and not isinstance(raw_refs, (str, bytes)):
        entry["keeper_swap_item_refs"] = tuple(
            str(r).strip() for r in raw_refs if isinstance(r, str) and str(r).strip()
        )
    else:
        entry["keeper_swap_item_refs"] = ()
    if reserved and not entry.get("keeper_display_tag_cn"):
        entry["keeper_display_tag_cn"] = KEEPER_SELF_RESERVED_DISPLAY_CN
    amber_val = str(entry.get("amber_inscription") or "").strip()
    entry["amber_inscription"] = amber_val
    origin_val = str(entry.get("amber_origin_inscription") or amber_val).strip()
    entry["amber_origin_inscription"] = origin_val
    leg = str(entry.get("inscription_legibility") or "clear").strip()
    entry["inscription_legibility"] = leg if leg in ALLOWED_INSCRIPTION_LEGIBILITIES else "clear"
    entry["patina_source_item_id"] = str(entry.get("patina_source_item_id") or "").strip()
    _normalize_consumable_fields_inplace(entry)
    return entry


def _normalize_consumable_fields_inplace(entry: dict[str, Any]) -> dict[str, Any]:
    """Ensure consumable items project bounded veg-safe flavor/warmth/ingredient fields on both top-level and matter_profile."""

    tpl_id = str(entry.get("template_id") or "").strip()
    if tpl_id not in _CONSUMABLE_TEMPLATES:
        return entry
    mp_raw = entry.get("matter_profile")
    mp: dict[str, Any] = dict(mp_raw) if isinstance(mp_raw, Mapping) else {}

    def _pick_str(key: str, max_len: int) -> str:
        raw_val = entry.get(key)
        if not isinstance(raw_val, str) or not raw_val.strip():
            raw_val = mp.get(key)
        if not isinstance(raw_val, str):
            return ""
        cleaned = _strip_emojis_and_ctrl(raw_val)[:max_len]
        if not cleaned or _contains_meat_or_seafood(cleaned):
            return ""
        return cleaned

    aroma_cn = _pick_str("aroma_cn", 60)
    taste_note_cn = _pick_str("taste_note_cn", 80)
    sweetness_cn = _pick_str("sweetness_cn", MAX_SWEETNESS_CHARS)
    warmth_cn = _pick_str("warmth_cn", MAX_WARMTH_CHARS)

    raw_sw_lvl = entry.get("sweetness_level") if entry.get("sweetness_level") is not None else mp.get("sweetness_level")
    sweetness_level: Optional[str] = None
    if isinstance(raw_sw_lvl, str):
        lvl = raw_sw_lvl.strip().lower()
        if lvl in ALLOWED_SWEETNESS_LEVELS:
            sweetness_level = lvl

    raw_w_eff = entry.get("warmth_effect") if entry.get("warmth_effect") is not None else mp.get("warmth_effect")
    warmth_effect: Optional[str] = None
    if isinstance(raw_w_eff, str):
        eff = raw_w_eff.strip().lower()
        if eff in ALLOWED_WARMTH_EFFECTS:
            warmth_effect = eff

    raw_ing = entry.get("ingredients_cn") if entry.get("ingredients_cn") is not None else mp.get("ingredients_cn")
    ingredients_cn: list[str] = []
    if isinstance(raw_ing, Sequence) and not isinstance(raw_ing, (str, bytes)):
        for elem in list(raw_ing)[:MAX_INGREDIENTS_COUNT]:
            if not isinstance(elem, str):
                continue
            cleaned_ing = _strip_emojis_and_ctrl(elem)[:MAX_INGREDIENT_ITEM_CHARS]
            if cleaned_ing and not _contains_meat_or_seafood(cleaned_ing) and cleaned_ing not in ingredients_cn:
                ingredients_cn.append(cleaned_ing)

    projected = {
        "aroma_cn": aroma_cn,
        "taste_note_cn": taste_note_cn,
        "sweetness_cn": sweetness_cn,
        "sweetness_level": sweetness_level,
        "warmth_cn": warmth_cn,
        "warmth_effect": warmth_effect,
        "ingredients_cn": ingredients_cn,
    }
    mp.update(projected)
    entry["matter_profile"] = mp
    for k, v in projected.items():
        entry[k] = list(v) if isinstance(v, list) else v
    return entry


def _is_blocked_by_barrier(record: Mapping[str, Any], id_key: str, barrier: Mapping[str, Any]) -> bool:
    if barrier.get("fail_closed"):
        return True
    for scalar_key in (id_key, "keeper_regular_id", "name_cn", "title_cn"):
        entity_val = str(record.get(scalar_key) or "").strip()
        if entity_val and _forget.is_entity_forget_blocked(entity_val, barrier):
            return True
    if _forget.is_entity_forget_blocked(record, barrier):
        return True
    return False


def read_dynamic_catalog_zero_write(
    day_root: Path | str,
    *,
    store_id: Optional[str] = None,
    include_out_of_stock: bool = True,
    include_keeper_keepsakes: bool = False,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Read dynamic catalog items & events with 100% zero disk writes and forget-barrier enforcement."""

    raw_root, resolved_root, target = _resolve_root_and_path(day_root)
    if _has_symlink_readonly(raw_root, resolved_root, target):
        return {
            "schema": SCHEMA,
            "exists": False,
            "revision": 0,
            "updated_at": None,
            "items": [],
            "items_by_id": {},
            "events": [],
            "events_by_id": {},
            "store_cooldowns": {},
            "barrier_fail_closed": True,
            "barrier_filtered_count": 0,
            "reason_code": "UNSAFE_SYMLINK",
            "read_is_pure": True,
            "llm_calls": 0,
        }

    barrier = _forget.load_unified_forget_barrier_readonly(resolved_root)
    if barrier.get("fail_closed"):
        return {
            "schema": SCHEMA,
            "exists": target.is_file(),
            "revision": 0,
            "updated_at": None,
            "items": [],
            "items_by_id": {},
            "events": [],
            "events_by_id": {},
            "store_cooldowns": {},
            "barrier_fail_closed": True,
            "barrier_filtered_count": 0,
            "read_is_pure": True,
            "llm_calls": 0,
        }

    state, exists = _read_state_file_zero_write(target)
    store_filter = str(store_id).strip() if store_id is not None and str(store_id).strip() else None

    if not exists or state is None:
        if not include_keeper_keepsakes:
            return {
                "schema": SCHEMA,
                "exists": False,
                "revision": 0,
                "updated_at": None,
                "items": [],
                "items_by_id": {},
                "events": [],
                "events_by_id": {},
                "store_cooldowns": {},
                "barrier_fail_closed": False,
                "barrier_filtered_count": 0,
                "read_is_pure": True,
                "llm_calls": 0,
            }
        state = _empty_state(None)

    now_dt = _parse_iso(now_iso) if now_iso is not None else None

    raw_items_state = state.get("items") if isinstance(state.get("items"), Mapping) else {}
    raw_items: dict[str, Any] = dict(raw_items_state)
    if include_keeper_keepsakes:
        for ks_id, ks_doc in KEEPER_KEEPSAKES_BY_ID.items():
            if ks_id not in raw_items:
                raw_items[ks_id] = ks_doc
    raw_events = state.get("events") if isinstance(state.get("events"), Mapping) else {}
    raw_cooldowns = (
        state.get("store_cooldowns") if isinstance(state.get("store_cooldowns"), Mapping) else {}
    )

    items_out: list[dict[str, Any]] = []
    items_by_id: dict[str, dict[str, Any]] = {}
    filtered_count = 0

    for item_id in sorted(raw_items.keys()):
        entry = raw_items[item_id]
        if not isinstance(entry, Mapping):
            continue
        if _is_blocked_by_barrier(entry, "catalog_item_id", barrier):
            filtered_count += 1
            continue
        if store_filter is not None and str(entry.get("store_id") or "") != store_filter:
            continue
        stock_rem = int(entry.get("stock_remaining", 0))
        if not include_out_of_stock and stock_rem <= 0:
            continue
        if now_dt is not None:
            avail_until = _parse_iso(entry.get("available_until"))
            if avail_until is not None and now_dt > avail_until and not include_out_of_stock:
                continue
        copied = _normalize_keeper_fields_inplace(copy.deepcopy(dict(entry)))
        if copied["keeper_swap_item_refs"]:
            copied["keeper_swap_item_refs"] = tuple(
                r for r in copied["keeper_swap_item_refs"] if not _forget.is_entity_forget_blocked(r, barrier)
            )
        items_out.append(copied)
        items_by_id[str(copied.get("catalog_item_id") or item_id)] = copied

    events_out: list[dict[str, Any]] = []
    events_by_id: dict[str, dict[str, Any]] = {}
    for event_id in sorted(raw_events.keys()):
        ev = raw_events[event_id]
        if not isinstance(ev, Mapping):
            continue
        if _is_blocked_by_barrier(ev, "event_id", barrier):
            filtered_count += 1
            continue
        if store_filter is not None and str(ev.get("venue_id") or "") != store_filter:
            continue
        ev_copy = copy.deepcopy(dict(ev))
        if isinstance(ev_copy.get("claimed_participant_intent_ids"), Sequence) and not isinstance(
            ev_copy.get("claimed_participant_intent_ids"), (str, bytes)
        ):
            ev_copy["claimed_participant_intent_ids"] = [
                str(x) for x in ev_copy["claimed_participant_intent_ids"] if isinstance(x, str) and x
            ]
        events_out.append(ev_copy)
        events_by_id[str(ev_copy.get("event_id") or event_id)] = ev_copy

    return {
        "schema": SCHEMA,
        "exists": exists,
        "revision": int(state.get("revision") or 0),
        "updated_at": state.get("updated_at"),
        "items": items_out,
        "items_by_id": items_by_id,
        "events": events_out,
        "events_by_id": events_by_id,
        "store_cooldowns": {str(k): str(v) for k, v in raw_cooldowns.items() if isinstance(v, str)},
        "barrier_fail_closed": False,
        "barrier_filtered_count": filtered_count,
        "read_is_pure": True,
        "llm_calls": 0,
    }


def _check_committed_operation_zero_write(
    day_root: Path | str,
    operation_key: Optional[str],
) -> Optional[dict[str, Any]]:
    """Zero-write check whether ``operation_key`` is already recorded on disk."""

    if not operation_key:
        return None
    raw_root, resolved_root, target = _resolve_root_and_path(day_root)
    if _has_symlink_readonly(raw_root, resolved_root, target):
        return None
    state, exists = _read_state_file_zero_write(target)
    if not exists or state is None:
        return None
    ops = state.get("operations")
    if isinstance(ops, Mapping) and operation_key in ops and isinstance(ops[operation_key], Mapping):
        return copy.deepcopy(dict(ops[operation_key]))
    return None


def _enforce_collection_bounds(state: dict[str, Any]) -> None:
    items = state.get("items")
    if isinstance(items, dict) and len(items) > MAX_CATALOG_ITEMS:
        ordered = sorted(
            items.items(),
            key=lambda kv: (
                0 if int((kv[1] or {}).get("stock_remaining", 0)) <= 0 else 1,
                str((kv[1] or {}).get("updated_at") or (kv[1] or {}).get("registered_at") or ""),
                kv[0],
            ),
        )
        drop_n = len(items) - MAX_CATALOG_ITEMS
        for key, _val in ordered[:drop_n]:
            items.pop(key, None)

    events = state.get("events")
    if isinstance(events, dict) and len(events) > MAX_CATALOG_EVENTS:
        ordered_ev = sorted(
            events.items(),
            key=lambda kv: (
                str((kv[1] or {}).get("updated_at") or (kv[1] or {}).get("registered_at") or ""),
                kv[0],
            ),
        )
        drop_n = len(events) - MAX_CATALOG_EVENTS
        for key, _val in ordered_ev[:drop_n]:
            events.pop(key, None)


_TIER_BOUNDS_EXEMPT_SOURCES: frozenset[str] = frozenset(
    {"patina_trade_in", "town_livelihood_trade_in", "builtin_keeper_keepsake"}
)


def _should_skip_item_tier_bounds(
    item: Mapping[str, Any],
    *,
    source_kind: str,
    trigger_reason: str,
) -> bool:
    src_l = str(source_kind or "").strip().lower()
    trg_u = str(trigger_reason or "").strip().upper()
    if src_l in _TIER_BOUNDS_EXEMPT_SOURCES:
        return True
    if any(tok in trg_u for tok in ("PATINA", "TRADE_IN", "KEEPER_SELF_RESERVE")):
        return True
    if bool(item.get("patina_source_item_id")) or bool(item.get("keeper_reserved")):
        return True
    if (
        str(item.get("template_id") or "") in _HEIRLOOM_TEMPLATES
        and int(item.get("stock_initial") or 0) == 1
        and ("HEIRLOOM" in trg_u or "CURIO" in trg_u)
    ):
        return True
    return False


def _apply_tier_bounds_to_normalized_item(
    day_root: Path | str,
    raw_item: Mapping[str, Any],
    normalized: dict[str, Any],
    *,
    explicit_store_tier: Optional[str] = None,
) -> None:
    """Apply store-tier price & stock bounds to a validated catalog item in place."""

    try:
        from components.world.scripts import world_content_generator as _wcg
    except ImportError:  # pragma: no cover
        try:
            import world_content_generator as _wcg  # type: ignore[no-redef]
        except ImportError:
            return

    resolve_fn = getattr(_wcg, "resolve_store_tier_zero_write", None)
    if callable(resolve_fn):
        eff_tier = str(
            resolve_fn(
                day_root,
                str(normalized.get("store_id") or ""),
                explicit_tier=explicit_store_tier,
            )
            or "neighborhood"
        )
    else:
        eff_tier = str(explicit_store_tier or "neighborhood").strip().lower() or "neighborhood"

    bound_input: dict[str, Any] = {
        "template_id": normalized.get("template_id"),
        "category": normalized.get("category"),
        "price_tier": normalized.get("price_tier"),
        "name_cn": normalized.get("name_cn"),
        "stock_initial": normalized.get("stock_initial"),
    }
    has_explicit_price = (
        raw_item.get("price") is not None or raw_item.get("custom_price") is not None
    )
    if has_explicit_price:
        bound_input["price"] = normalized.get("price")

    bounded = _wcg.apply_catalog_price_stock_bounds(bound_input, store_tier=eff_tier)
    normalized["price"] = int(bounded["price"])
    new_init = int(bounded["stock_initial"])
    normalized["stock_initial"] = new_init
    if raw_item.get("stock_remaining") is None:
        normalized["stock_remaining"] = new_init
    else:
        normalized["stock_remaining"] = max(
            0, min(int(normalized.get("stock_remaining", new_init)), new_init)
        )


def register_catalog_batch(
    day_root: Path | str,
    *,
    items: Sequence[Mapping[str, Any]] = (),
    events: Sequence[Mapping[str, Any]] = (),
    source_kind: str = "deterministic_seed",
    trigger_reason: str = "SCHEDULED_RESTOCK",
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
    allowed_store_ids: Optional[Sequence[str]] = None,
    allowed_venue_ids: Optional[Sequence[str]] = None,
    cooldown_store_id: Optional[str] = None,
    min_cooldown_seconds: int = 0,
    enforce_tier_bounds: bool = True,
    store_tier: Optional[str] = None,
    skip_tier_bounds: bool = False,
) -> dict[str, Any]:
    """Validate and atomically register a batch of dynamic catalog items & events."""

    _now_dt, now_str = _format_now(now_iso)
    clean_source = _clean_text(source_kind, max_len=48) or "deterministic_seed"
    clean_trigger = _clean_text(trigger_reason, max_len=64) or "SCHEDULED_RESTOCK"
    clean_op_key: Optional[str] = None
    if operation_key is not None:
        clean_op_key = _clean_text(operation_key, max_len=128)
        if not clean_op_key:
            raise WorldCatalogError("INVALID_OPERATION_KEY", "operation_key must be non-empty")

    apply_bounds_globally = bool(enforce_tier_bounds) and not bool(skip_tier_bounds)
    valid_items: list[dict[str, Any]] = []
    valid_events: list[dict[str, Any]] = []
    rejected_candidates: list[dict[str, Any]] = []

    for idx, raw_item in enumerate(items or ()):
        ok, normalized, reason = validate_candidate_item(
            raw_item, allowed_store_ids=allowed_store_ids
        )
        if ok and normalized is not None:
            if apply_bounds_globally and not _should_skip_item_tier_bounds(
                normalized,
                source_kind=clean_source,
                trigger_reason=clean_trigger,
            ):
                _apply_tier_bounds_to_normalized_item(
                    day_root,
                    raw_item,
                    normalized,
                    explicit_store_tier=store_tier,
                )
            normalized["source_kind"] = clean_source
            normalized["trigger_reason"] = clean_trigger
            normalized["registered_at"] = now_str
            normalized["updated_at"] = now_str
            valid_items.append(normalized)
        else:
            rejected_candidates.append(
                {
                    "kind": "item",
                    "index": idx,
                    "reason_code": reason or "INVALID_CANDIDATE_ITEM",
                    "template_id": str(raw_item.get("template_id") or "")
                    if isinstance(raw_item, Mapping)
                    else "",
                    "name_cn": str(raw_item.get("name_cn") or raw_item.get("name") or "")
                    if isinstance(raw_item, Mapping)
                    else "",
                }
            )

    for idx, raw_event in enumerate(events or ()):
        ok, normalized_ev, reason = validate_candidate_event(
            raw_event, allowed_venue_ids=allowed_venue_ids
        )
        if ok and normalized_ev is not None:
            normalized_ev["source_kind"] = clean_source
            normalized_ev["trigger_reason"] = clean_trigger
            normalized_ev["registered_at"] = now_str
            normalized_ev["updated_at"] = now_str
            valid_events.append(normalized_ev)
        else:
            rejected_candidates.append(
                {
                    "kind": "event",
                    "index": idx,
                    "reason_code": reason or "INVALID_CANDIDATE_EVENT",
                    "template_id": str(raw_event.get("template_id") or "")
                    if isinstance(raw_event, Mapping)
                    else "",
                }
            )

    raw_root, resolved_root, target = _resolve_root_and_path(day_root)
    _assert_no_symlink_chain(raw_root, resolved_root, target)

    if not valid_items and not valid_events:
        has_input = bool(items) or bool(events)
        return {
            "ok": not has_input,
            "status": "rejected" if has_input else "noop",
            "reason_code": (
                rejected_candidates[0]["reason_code"] if rejected_candidates else None
            ),
            "catalog_path": str(target),
            "revision": 0,
            "registered_items": [],
            "registered_events": [],
            "rejected_candidates": rejected_candidates,
            "source_kind": clean_source,
            "trigger_reason": clean_trigger,
            "updated_at": now_str,
            "llm_calls": 0,
        }

    fp = _tx.payload_fingerprint(
        {
            "op": "register_catalog_batch",
            "items": [
                {
                    "catalog_item_id": row["catalog_item_id"],
                    "template_id": row["template_id"],
                    "store_id": row["store_id"],
                    "price": row["price"],
                    "stock_initial": row["stock_initial"],
                }
                for row in valid_items
            ],
            "events": [
                {
                    "event_id": ev["event_id"],
                    "template_id": ev["template_id"],
                    "venue_id": ev["venue_id"],
                }
                for ev in valid_events
            ],
            "source_kind": clean_source,
            "trigger_reason": clean_trigger,
        }
    )

    with _tx.state_file_lock(target):
        _assert_no_symlink_chain(raw_root, resolved_root, target)
        state, exists = _read_state_file_zero_write(target)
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
                replay["ok"] = True
                return replay
            if kind == "hit_evicted" and existing is not None:
                return {
                    "ok": True,
                    "status": "already_applied",
                    "idempotent_replay": True,
                    "operation_key": clean_op_key,
                    "revision": existing.get("revision", state.get("revision", 0)),
                    "catalog_path": str(target),
                    "registered_items": [],
                    "registered_events": [],
                    "rejected_candidates": rejected_candidates,
                    "llm_calls": 0,
                }
            if kind in ("conflict", "expired") and existing is not None:
                return {
                    "ok": False,
                    "status": "rejected",
                    "reason_code": existing.get("reason_code", "OPERATION_KEY_CONFLICT"),
                    "operation_key": clean_op_key,
                    "catalog_path": str(target),
                    "registered_items": [],
                    "registered_events": [],
                    "rejected_candidates": rejected_candidates,
                    "llm_calls": 0,
                }

        items_map = state.setdefault("items", {})
        events_map = state.setdefault("events", {})
        cooldowns_map = state.setdefault("store_cooldowns", {})

        if (
            cooldown_store_id
            and min_cooldown_seconds > 0
            and clean_source in _GENERATION_SOURCE_KINDS
            and isinstance(cooldowns_map.get(cooldown_store_id), str)
        ):
            last_cd = _parse_iso(cooldowns_map[cooldown_store_id])
            if last_cd is not None and (_now_dt - last_cd).total_seconds() < min_cooldown_seconds:
                return {
                    "ok": False,
                    "status": "cooldown_active",
                    "reason_code": "GENERATION_COOLDOWN_ACTIVE",
                    "store_id": cooldown_store_id,
                    "last_generated_at": cooldowns_map[cooldown_store_id],
                    "cooldown_hours": max(1, int(min_cooldown_seconds // 3600)),
                    "llm_calls": 0,
                    "registered_items": [],
                    "registered_events": [],
                    "rejected_candidates": [],
                }

        stored_items: list[dict[str, Any]] = []
        touched_stores: set[str] = set()
        for item in valid_items:
            cid = item["catalog_item_id"]
            prev = items_map.get(cid)
            to_store = copy.deepcopy(item)
            if isinstance(prev, Mapping):
                to_store["registered_at"] = prev.get("registered_at") or now_str
                to_store["total_sold"] = int(prev.get("total_sold", 0))
                prev_patina = str(prev.get("patina_source_item_id") or "").strip()
                if prev_patina and not str(to_store.get("patina_source_item_id") or "").strip():
                    to_store["patina_source_item_id"] = prev_patina
                if "material_units" in prev and "material_units" not in to_store:
                    to_store["material_units"] = prev["material_units"]
                prev_amber = str(prev.get("amber_inscription") or "").strip()
                if prev_amber:
                    # Ch. 125 §一: Birth-Amber is inscribed ONCE on creation and preserved across updates.
                    to_store["amber_inscription"] = prev_amber
                    to_store["amber_origin_inscription"] = str(
                        prev.get("amber_origin_inscription") or prev_amber
                    ).strip()
                    prev_leg = str(prev.get("inscription_legibility") or "clear").strip()
                    to_store["inscription_legibility"] = (
                        prev_leg if prev_leg in ALLOWED_INSCRIPTION_LEGIBILITIES else "clear"
                    )
            if not str(to_store.get("amber_inscription") or "").strip():
                is_heirloom = bool(
                    to_store.get("keeper_reserved")
                    or to_store.get("patina_source_item_id")
                    or (
                        str(to_store.get("template_id") or "") in _HEIRLOOM_TEMPLATES
                        and int(to_store.get("stock_initial") or 0) == 1
                    )
                    or "HEIRLOOM" in clean_trigger.upper()
                    or "CURIO" in clean_trigger.upper()
                )
                if is_heirloom:
                    auto_amber = _deterministic_birth_amber_cn(
                        store_id=str(to_store.get("store_id") or ""),
                        name_cn=str(to_store.get("name_cn") or ""),
                        template_id=str(to_store.get("template_id") or ""),
                        season=str(to_store.get("season") or ""),
                    )
                    to_store["amber_inscription"] = auto_amber
                    to_store["amber_origin_inscription"] = auto_amber
                    to_store["inscription_legibility"] = "clear"
            elif not str(to_store.get("amber_origin_inscription") or "").strip():
                to_store["amber_origin_inscription"] = str(to_store["amber_inscription"]).strip()
            items_map[cid] = to_store
            stored_items.append(copy.deepcopy(to_store))
            touched_stores.add(str(to_store["store_id"]))

        stored_events: list[dict[str, Any]] = []
        for ev in valid_events:
            eid = ev["event_id"]
            prev_ev = events_map.get(eid)
            to_store_ev = copy.deepcopy(ev)
            if isinstance(prev_ev, Mapping):
                to_store_ev["registered_at"] = prev_ev.get("registered_at") or now_str
                if isinstance(prev_ev.get("claimed_participant_intent_ids"), list):
                    to_store_ev["claimed_participant_intent_ids"] = list(
                        prev_ev["claimed_participant_intent_ids"]
                    )
            events_map[eid] = to_store_ev
            stored_events.append(copy.deepcopy(to_store_ev))
            touched_stores.add(str(to_store_ev["venue_id"]))

        if clean_source in _GENERATION_SOURCE_KINDS:
            for sid in sorted(touched_stores):
                cooldowns_map[sid] = now_str

        _enforce_collection_bounds(state)

        state["revision"] = int(state.get("revision") or 0) + 1
        state["updated_at"] = now_str

        result: dict[str, Any] = {
            "ok": True,
            "status": "applied",
            "idempotent_replay": False,
            "revision": state["revision"],
            "catalog_path": str(target),
            "registered_items": stored_items,
            "registered_events": stored_events,
            "rejected_candidates": rejected_candidates,
            "source_kind": clean_source,
            "trigger_reason": clean_trigger,
            "updated_at": now_str,
            "llm_calls": 0,
        }
        if clean_op_key is not None:
            result["operation_key"] = clean_op_key
            _tx.stamp_receipt(
                state,
                clean_op_key,
                result,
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
        return result


def seed_keeper_keepsakes(
    day_root: Path | str,
    *,
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Register the 2 canonical shopkeeper self-reserved keepsakes into ``dynamic_content_catalog.json``."""

    return register_catalog_batch(
        day_root,
        items=[copy.deepcopy(spec) for spec in _BUILTIN_KEEPER_KEEPSAKE_RAW_SPECS],
        source_kind="builtin_keeper_keepsake",
        trigger_reason="KEEPER_SELF_RESERVE",
        operation_key=operation_key,
        now_iso=now_iso,
    )


def _format_keeper_reserved_display(item: Mapping[str, Any]) -> str:
    title = str(item.get("name_cn") or item.get("name") or "").strip()
    want = str(item.get("keeper_swap_want_cn") or "").strip()
    head = (
        title
        if title.startswith(KEEPER_SELF_RESERVED_DISPLAY_CN)
        else f"{KEEPER_SELF_RESERVED_DISPLAY_CN} · {title}"
        if title
        else KEEPER_SELF_RESERVED_DISPLAY_CN
    )
    if KEEPER_SELF_RESERVED_DISPLAY_CN not in head:
        head = f"{KEEPER_SELF_RESERVED_DISPLAY_CN}（{head}）"
    if want:
        return f"{head}（仅限以「{want}」置换或熟客礼遇相让）"
    return f"{head}（仅限以物易物或熟客礼遇相让）"


def _evaluate_keeper_reserve_gate_zero_write(
    day_root: Optional[Path | str],
    item: Mapping[str, Any],
    *,
    unlock_via: str = "cash",
    swap_item_ref: str = "",
) -> dict[str, Any]:
    try:
        from components.world.scripts import v05_living_town_engine as _lt_engine
    except ImportError:  # pragma: no cover
        import v05_living_town_engine as _lt_engine  # type: ignore[no-redef]

    keeper_reg_id = str(item.get("keeper_regular_id") or "").strip()
    raw_refs = item.get("keeper_swap_item_refs")
    item_refs: tuple[str, ...] = (
        tuple(str(r).strip() for r in raw_refs if isinstance(r, str) and str(r).strip())
        if isinstance(raw_refs, Sequence) and not isinstance(raw_refs, (str, bytes))
        else ()
    )
    gate = _lt_engine.check_keeper_courtesy_or_swap_zero_write(
        day_root,
        keeper_reg_id,
        unlock_via=unlock_via,
        swap_item_ref=swap_item_ref,
        expected_swap_refs=item_refs,
    )
    display_cn = _format_keeper_reserved_display(item)
    out = dict(gate)
    out["display_cn"] = display_cn
    return out


def _is_catalog_item_spoiled(item_doc: Mapping[str, Any]) -> bool:
    if not isinstance(item_doc, Mapping):
        return False
    if item_doc.get("spoiled") is True:
        return True
    if str(item_doc.get("freshness") or "").strip().lower() == "spoiled":
        return True
    mp = item_doc.get("matter_profile")
    if isinstance(mp, Mapping):
        if mp.get("spoiled") is True:
            return True
        if str(mp.get("freshness") or "").strip().lower() == "spoiled":
            return True
    return False


def validate_catalog_purchase(
    item_or_id: Mapping[str, Any] | str,
    *,
    day_root: Optional[Path | str] = None,
    unlock_via: str = "cash",
    swap_item_ref: str = "",
    quantity: int = 1,
    raise_on_error: bool = False,
) -> dict[str, Any]:
    """Zero-write catalog purchase/checkout validator enforcing ``409 KEEPER_SELF_RESERVED``."""

    if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity <= 0:
        err_qty = {
            "ok": False,
            "allowed": False,
            "status": "rejected",
            "status_code": 400,
            "reason_code": "INVALID_QUANTITY",
            "zero_write": True,
            "llm_calls": 0,
        }
        if raise_on_error:
            raise WorldCatalogError("INVALID_QUANTITY", "quantity must be a positive integer", status_code=400)
        return err_qty

    item_doc: Optional[dict[str, Any]] = None
    cid = ""

    if isinstance(item_or_id, Mapping):
        item_doc = _normalize_keeper_fields_inplace(copy.deepcopy(dict(item_or_id)))
        cid = str(item_doc.get("catalog_item_id") or "").strip()
        if day_root is not None:
            raw_r, res_r, tgt = _resolve_root_and_path(day_root)
            if _has_symlink_readonly(raw_r, res_r, tgt):
                disp_sym = _format_keeper_reserved_display(item_doc)
                if raise_on_error:
                    raise WorldCatalogError("UNSAFE_SYMLINK", disp_sym, status_code=409, display_cn=disp_sym)
                return {
                    "ok": False,
                    "allowed": False,
                    "status": "rejected",
                    "status_code": 409,
                    "reason_code": "UNSAFE_SYMLINK",
                    "catalog_item_id": cid,
                    "barrier_fail_closed": True,
                    "zero_write": True,
                    "llm_calls": 0,
                }
            barrier = _forget.load_unified_forget_barrier_readonly(res_r)
            if _is_blocked_by_barrier(item_doc, "catalog_item_id", barrier):
                rc = (
                    KEEPER_SELF_RESERVED_CODE
                    if item_doc.get("keeper_reserved")
                    else "FORGET_BARRIER_BLOCKED"
                )
                disp_blk = _format_keeper_reserved_display(item_doc)
                if raise_on_error:
                    raise WorldCatalogError(rc, disp_blk, status_code=409, display_cn=disp_blk)
                return {
                    "ok": False,
                    "allowed": False,
                    "status": "rejected",
                    "status_code": 409,
                    "reason_code": rc,
                    "catalog_item_id": cid,
                    "barrier_fail_closed": bool(barrier.get("fail_closed")),
                    "display_cn": disp_blk,
                    "zero_write": True,
                    "llm_calls": 0,
                }
    else:
        cid = str(item_or_id or "").strip()
        if not cid or not _SAFE_ID_RE.fullmatch(cid):
            if raise_on_error:
                raise WorldCatalogError("INVALID_CATALOG_ITEM_ID", "Invalid catalog_item_id", status_code=400)
            return {
                "ok": False,
                "allowed": False,
                "status": "rejected",
                "status_code": 400,
                "reason_code": "INVALID_CATALOG_ITEM_ID",
                "catalog_item_id": cid,
                "zero_write": True,
                "llm_calls": 0,
            }
        if day_root is not None:
            snap = read_dynamic_catalog_zero_write(
                day_root,
                include_out_of_stock=True,
                include_keeper_keepsakes=True,
            )
            if snap.get("barrier_fail_closed"):
                ks_fallback = KEEPER_KEEPSAKES_BY_ID.get(cid)
                rc = KEEPER_SELF_RESERVED_CODE if ks_fallback is not None else "FORGET_BARRIER_BLOCKED"
                disp = (
                    _format_keeper_reserved_display(ks_fallback)
                    if ks_fallback is not None
                    else KEEPER_SELF_RESERVED_DISPLAY_CN
                )
                if raise_on_error:
                    raise WorldCatalogError(rc, disp, status_code=409, display_cn=disp)
                return {
                    "ok": False,
                    "allowed": False,
                    "status": "rejected",
                    "status_code": 409,
                    "reason_code": rc,
                    "catalog_item_id": cid,
                    "barrier_fail_closed": True,
                    "display_cn": disp,
                    "zero_write": True,
                    "llm_calls": 0,
                }
            found = (snap.get("items_by_id") or {}).get(cid)
            if isinstance(found, Mapping):
                item_doc = _normalize_keeper_fields_inplace(copy.deepcopy(dict(found)))
        elif cid in KEEPER_KEEPSAKES_BY_ID:
            item_doc = _normalize_keeper_fields_inplace(copy.deepcopy(KEEPER_KEEPSAKES_BY_ID[cid]))

    if item_doc is None:
        if raise_on_error:
            raise WorldCatalogError("DYNAMIC_ITEM_NOT_FOUND", f"Item not found: {cid}", status_code=404)
        return {
            "ok": False,
            "allowed": False,
            "status": "not_found",
            "status_code": 404,
            "reason_code": "DYNAMIC_ITEM_NOT_FOUND",
            "catalog_item_id": cid,
            "zero_write": True,
            "llm_calls": 0,
        }

    if _is_catalog_item_spoiled(item_doc):
        if raise_on_error:
            raise WorldCatalogError("ITEM_SPOILED", "Item is spoiled and cannot be purchased", status_code=409)
        return {
            "ok": False,
            "allowed": False,
            "status": "rejected",
            "status_code": 409,
            "http_status": 409,
            "reason_code": "ITEM_SPOILED",
            "catalog_item_id": cid,
            "freshness": "spoiled",
            "spoiled": True,
            "zero_write": True,
            "llm_calls": 0,
        }

    stock_rem = int(item_doc.get("stock_remaining", 1))
    if bool(item_doc.get("keeper_reserved")):
        gate = _evaluate_keeper_reserve_gate_zero_write(
            day_root,
            item_doc,
            unlock_via=unlock_via,
            swap_item_ref=swap_item_ref,
        )
        display_cn = str(gate["display_cn"])
        if not gate.get("allowed"):
            if raise_on_error:
                raise WorldCatalogError(
                    KEEPER_SELF_RESERVED_CODE,
                    display_cn,
                    status_code=409,
                    display_cn=display_cn,
                )
            return {
                "ok": False,
                "allowed": False,
                "status": "rejected",
                "status_code": 409,
                "http_status": 409,
                "reason_code": KEEPER_SELF_RESERVED_CODE,
                "catalog_item_id": cid,
                "keeper_reserved": True,
                "keeper_regular_id": str(item_doc.get("keeper_regular_id") or ""),
                "swap_want_cn": str(item_doc.get("keeper_swap_want_cn") or ""),
                "display_cn": display_cn,
                "message_cn": display_cn,
                "detail": display_cn,
                "unlocked_by": None,
                "familiarity_tier": gate.get("familiarity_tier"),
                "barrier_fail_closed": bool(gate.get("barrier_fail_closed", False)),
                "zero_write": True,
                "llm_calls": 0,
            }
        if stock_rem < quantity:
            if raise_on_error:
                raise WorldCatalogError("ITEM_OUT_OF_STOCK", "Item out of stock", status_code=409)
            return {
                "ok": False,
                "allowed": False,
                "status": "rejected",
                "status_code": 409,
                "reason_code": "ITEM_OUT_OF_STOCK",
                "catalog_item_id": cid,
                "stock_remaining": stock_rem,
                "requested_quantity": quantity,
                "zero_write": True,
                "llm_calls": 0,
            }
        unlocked_by = str(gate["unlocked_by"])
        res_ok: dict[str, Any] = {
            "ok": True,
            "allowed": True,
            "status": "allowed",
            "status_code": 200,
            "http_status": 200,
            "reason_code": "OK",
            "catalog_item_id": cid,
            "name_cn": str(item_doc.get("name_cn") or item_doc.get("name") or ""),
            "keeper_reserved": True,
            "keeper_regular_id": str(item_doc.get("keeper_regular_id") or ""),
            "unlocked_by": unlocked_by,
            "unlock_via": unlocked_by,
            "price_paid_cents": 0,
            "price_paid_jpy": 0,
            "stock_remaining": stock_rem,
            "zero_write": True,
            "llm_calls": 0,
        }
        if gate.get("matched_swap_item_ref"):
            res_ok["matched_swap_item_ref"] = gate["matched_swap_item_ref"]
        if gate.get("familiarity_tier"):
            res_ok["familiarity_tier"] = gate["familiarity_tier"]
        return res_ok

    if stock_rem < quantity:
        if raise_on_error:
            raise WorldCatalogError("ITEM_OUT_OF_STOCK", "Item out of stock", status_code=409)
        return {
            "ok": False,
            "allowed": False,
            "status": "rejected",
            "status_code": 409,
            "reason_code": "ITEM_OUT_OF_STOCK",
            "catalog_item_id": cid,
            "stock_remaining": stock_rem,
            "requested_quantity": quantity,
            "zero_write": True,
            "llm_calls": 0,
        }

    unit_price = int(item_doc.get("price") or 0)
    return {
        "ok": True,
        "allowed": True,
        "status": "allowed",
        "status_code": 200,
        "http_status": 200,
        "reason_code": "OK",
        "catalog_item_id": cid,
        "name_cn": str(item_doc.get("name_cn") or item_doc.get("name") or ""),
        "keeper_reserved": False,
        "unlocked_by": "cash",
        "unlock_via": "cash",
        "price_paid_cents": unit_price * quantity,
        "price_paid_jpy": unit_price * quantity,
        "stock_remaining": stock_rem,
        "zero_write": True,
        "llm_calls": 0,
    }


def decrement_dynamic_item_stock(
    day_root: Path | str,
    *,
    catalog_item_id: str,
    purchase_intent_id: str,
    quantity: int = 1,
    unlock_via: str = "cash",
    swap_item_ref: str = "",
    allow_builtin_keepsake: bool = False,
    raise_on_reserved: bool = False,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Atomically decrement ``stock_remaining`` idempotently by ``purchase_intent_id``.

    Refuses with ``409 KEEPER_SELF_RESERVED`` (``店主自留 · 暂不出售``) when
    ``keeper_reserved=True`` unless unlocked via ``item_swap`` or ``close_regular_courtesy``.
    Refuses with ``ITEM_OUT_OF_STOCK`` when ``stock_remaining < quantity``.
    """

    _now_dt, now_str = _format_now(now_iso)
    cid = str(catalog_item_id or "").strip()
    intent = str(purchase_intent_id or "").strip()
    via_norm = str(unlock_via or "cash").strip().lower() or "cash"
    swap_norm = _clean_text(swap_item_ref or "", max_len=96, allow_empty=True) or ""

    if not cid or not _SAFE_ID_RE.fullmatch(cid):
        return {
            "ok": False,
            "status": "rejected",
            "status_code": 400,
            "reason_code": "INVALID_CATALOG_ITEM_ID",
        }
    if not intent or len(intent) > 128 or any(ch in intent for ch in "\r\n\x00"):
        return {
            "ok": False,
            "status": "rejected",
            "status_code": 400,
            "reason_code": "INVALID_PURCHASE_INTENT_ID",
        }
    if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity <= 0:
        return {
            "ok": False,
            "status": "rejected",
            "status_code": 400,
            "reason_code": "INVALID_QUANTITY",
        }

    raw_root, resolved_root, target = _resolve_root_and_path(day_root)
    _assert_no_symlink_chain(raw_root, resolved_root, target)

    # Zero-write pre-lock check for unseeded builtin keepsakes or fail-closed keeper reserve
    # so refused 409 KEEPER_SELF_RESERVED on an empty day_root writes 0 files/locks.
    pre_state, pre_exists = _read_state_file_zero_write(target)
    pre_item: Optional[Mapping[str, Any]] = None
    if pre_exists and isinstance(pre_state, Mapping) and isinstance(pre_state.get("items"), Mapping):
        cand_it = pre_state["items"].get(cid)
        if isinstance(cand_it, Mapping):
            pre_item = cand_it
    if pre_item is None and allow_builtin_keepsake and cid in KEEPER_KEEPSAKES_BY_ID:
        pre_item = KEEPER_KEEPSAKES_BY_ID[cid]

    if isinstance(pre_item, Mapping) and bool(pre_item.get("keeper_reserved")):
        pre_gate = _evaluate_keeper_reserve_gate_zero_write(
            resolved_root,
            pre_item,
            unlock_via=via_norm,
            swap_item_ref=swap_norm,
        )
        if not pre_gate.get("allowed"):
            disp_pre = str(pre_gate["display_cn"])
            if raise_on_reserved:
                raise WorldCatalogError(
                    KEEPER_SELF_RESERVED_CODE,
                    disp_pre,
                    status_code=409,
                    display_cn=disp_pre,
                )
            return {
                "ok": False,
                "status": "rejected",
                "status_code": 409,
                "http_status": 409,
                "reason_code": KEEPER_SELF_RESERVED_CODE,
                "catalog_item_id": cid,
                "purchase_intent_id": intent,
                "keeper_reserved": True,
                "keeper_regular_id": str(pre_item.get("keeper_regular_id") or ""),
                "swap_want_cn": str(pre_item.get("keeper_swap_want_cn") or ""),
                "display_cn": disp_pre,
                "message_cn": disp_pre,
                "detail": disp_pre,
                "unlocked_by": None,
                "stock_remaining": int(pre_item.get("stock_remaining", 0)),
            }

    op_key = f"stock_dec:{intent}"
    fp_payload: dict[str, Any] = {
        "op": "decrement_dynamic_item_stock",
        "catalog_item_id": cid,
        "purchase_intent_id": intent,
        "quantity": int(quantity),
    }
    if via_norm != "cash" or swap_norm:
        fp_payload["unlock_via"] = via_norm
        fp_payload["swap_item_ref"] = swap_norm
    fp = _tx.payload_fingerprint(fp_payload)

    with _tx.state_file_lock(target):
        _assert_no_symlink_chain(raw_root, resolved_root, target)
        state, exists = _read_state_file_zero_write(target)
        if not exists or state is None:
            if allow_builtin_keepsake and cid in KEEPER_KEEPSAKES_BY_ID:
                state = _empty_state(now_str)
                state["items"][cid] = copy.deepcopy(KEEPER_KEEPSAKES_BY_ID[cid])
            else:
                return {
                    "ok": False,
                    "status": "not_found",
                    "status_code": 404,
                    "reason_code": "DYNAMIC_ITEM_NOT_FOUND",
                    "catalog_item_id": cid,
                }

        kind, existing = _tx.reconcile_evicted_or_active_op(
            resolved_root,
            state,
            op_key,
            dict_key="operations",
            payload_hash=fp,
        )
        if kind == "hit_full" and existing is not None:
            replay = copy.deepcopy(existing)
            replay["status"] = "already_applied"
            replay["idempotent_replay"] = True
            replay["ok"] = True
            return replay
        if kind == "hit_evicted" and existing is not None:
            cur_item = (state.get("items") or {}).get(cid)
            return {
                "ok": True,
                "status": "already_applied",
                "idempotent_replay": True,
                "catalog_item_id": cid,
                "purchase_intent_id": intent,
                "stock_remaining": (
                    int(cur_item.get("stock_remaining", 0))
                    if isinstance(cur_item, Mapping)
                    else 0
                ),
                "revision": existing.get("revision", state.get("revision", 0)),
            }
        if kind in ("conflict", "expired") and existing is not None:
            return {
                "ok": False,
                "status": "rejected",
                "status_code": 409,
                "reason_code": existing.get("reason_code", "OPERATION_KEY_CONFLICT"),
                "catalog_item_id": cid,
                "purchase_intent_id": intent,
            }

        items_map = state.setdefault("items", {})
        item = items_map.get(cid) if isinstance(items_map, dict) else None
        if not isinstance(item, dict) and allow_builtin_keepsake and cid in KEEPER_KEEPSAKES_BY_ID:
            item = copy.deepcopy(KEEPER_KEEPSAKES_BY_ID[cid])
            items_map[cid] = item
        if not isinstance(item, dict):
            return {
                "ok": False,
                "status": "not_found",
                "status_code": 404,
                "reason_code": "DYNAMIC_ITEM_NOT_FOUND",
                "catalog_item_id": cid,
            }

        if _is_catalog_item_spoiled(item):
            return {
                "ok": False,
                "status": "rejected",
                "status_code": 409,
                "http_status": 409,
                "reason_code": "ITEM_SPOILED",
                "catalog_item_id": cid,
                "purchase_intent_id": intent,
                "freshness": "spoiled",
                "spoiled": True,
                "zero_write": True,
                "stock_remaining": int(item.get("stock_remaining", 0)),
            }

        unlocked_by: str = "cash"
        price_paid_cents: int = int(item.get("price") or 0) * int(quantity)
        matched_swap_ref: Optional[str] = None
        if bool(item.get("keeper_reserved")):
            gate = _evaluate_keeper_reserve_gate_zero_write(
                resolved_root,
                item,
                unlock_via=via_norm,
                swap_item_ref=swap_norm,
            )
            if not gate.get("allowed"):
                disp_in = str(gate["display_cn"])
                if raise_on_reserved:
                    raise WorldCatalogError(
                        KEEPER_SELF_RESERVED_CODE,
                        disp_in,
                        status_code=409,
                        display_cn=disp_in,
                    )
                return {
                    "ok": False,
                    "status": "rejected",
                    "status_code": 409,
                    "http_status": 409,
                    "reason_code": KEEPER_SELF_RESERVED_CODE,
                    "catalog_item_id": cid,
                    "purchase_intent_id": intent,
                    "keeper_reserved": True,
                    "keeper_regular_id": str(item.get("keeper_regular_id") or ""),
                    "swap_want_cn": str(item.get("keeper_swap_want_cn") or ""),
                    "display_cn": disp_in,
                    "message_cn": disp_in,
                    "detail": disp_in,
                    "unlocked_by": None,
                    "stock_remaining": int(item.get("stock_remaining", 0)),
                }
            unlocked_by = str(gate["unlocked_by"])
            price_paid_cents = 0
            if gate.get("matched_swap_item_ref"):
                matched_swap_ref = str(gate["matched_swap_item_ref"])

        current_stock = int(item.get("stock_remaining", 0))
        if current_stock < int(quantity):
            return {
                "ok": False,
                "status": "rejected",
                "status_code": 409,
                "reason_code": "ITEM_OUT_OF_STOCK",
                "catalog_item_id": cid,
                "purchase_intent_id": intent,
                "stock_remaining": current_stock,
                "requested_quantity": int(quantity),
            }

        new_stock = current_stock - int(quantity)
        item["stock_remaining"] = new_stock
        item["total_sold"] = int(item.get("total_sold", 0)) + int(quantity)
        item["updated_at"] = now_str
        state["revision"] = int(state.get("revision") or 0) + 1
        state["updated_at"] = now_str

        receipt: dict[str, Any] = {
            "ok": True,
            "status": "applied",
            "status_code": 200,
            "idempotent_replay": False,
            "catalog_item_id": cid,
            "purchase_intent_id": intent,
            "quantity": int(quantity),
            "stock_before": current_stock,
            "stock_remaining": new_stock,
            "unlocked_by": unlocked_by,
            "price_paid_cents": price_paid_cents,
            "revision": state["revision"],
            "updated_at": now_str,
        }
        if matched_swap_ref is not None:
            receipt["matched_swap_item_ref"] = matched_swap_ref
        _tx.stamp_receipt(
            state,
            op_key,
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


def checkout_catalog_item(
    day_root: Path | str,
    *,
    catalog_item_id: str,
    purchase_intent_id: str = "checkout-default",
    quantity: int = 1,
    unlock_via: str = "cash",
    swap_item_ref: str = "",
    raise_on_error: bool = False,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Checkout a dynamic catalog item or builtin keeper keepsake with Ch.130 §四 reserve rules."""

    res = decrement_dynamic_item_stock(
        day_root,
        catalog_item_id=catalog_item_id,
        purchase_intent_id=purchase_intent_id,
        quantity=quantity,
        unlock_via=unlock_via,
        swap_item_ref=swap_item_ref,
        allow_builtin_keepsake=True,
        raise_on_reserved=raise_on_error,
        now_iso=now_iso,
    )
    if not res.get("ok") and raise_on_error:
        raise WorldCatalogError(
            str(res.get("reason_code") or "CATALOG_ERROR"),
            str(res.get("display_cn") or res.get("detail") or res.get("reason_code") or ""),
            status_code=int(res.get("status_code") or 409),
            display_cn=str(res.get("display_cn") or ""),
        )
    return res


def decrement_event_sample_stock(
    day_root: Path | str,
    *,
    event_id: str,
    participant_intent_id: str,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Atomically and idempotently decrement ``sample_stock`` for a ``tea_tasting`` event.

    Tracks claimed ``participant_intent_id``s on the event record so duplicate calls with
    the same ``participant_intent_id`` return ``ok=True, already_claimed=True`` without
    double-decrementing stock (even after ``sample_stock`` reaches 0).
    """

    _now_dt, now_str = _format_now(now_iso)
    eid = str(event_id or "").strip()
    intent = str(participant_intent_id or "").strip()

    if not eid or not _SAFE_ID_RE.fullmatch(eid):
        return {
            "ok": False,
            "status": "rejected",
            "status_code": 400,
            "reason_code": "INVALID_EVENT_ID",
            "event_id": eid,
            "participant_intent_id": intent,
            "remaining_stock": 0,
            "sample_stock": 0,
            "already_claimed": False,
            "featured_catalog_item_id": "",
            "llm_calls": 0,
        }
    if not intent or len(intent) > 128 or any(ch in intent for ch in "\r\n\x00"):
        return {
            "ok": False,
            "status": "rejected",
            "status_code": 400,
            "reason_code": "INVALID_PARTICIPANT_INTENT_ID",
            "event_id": eid,
            "participant_intent_id": intent,
            "remaining_stock": 0,
            "sample_stock": 0,
            "already_claimed": False,
            "featured_catalog_item_id": "",
            "llm_calls": 0,
        }

    raw_root, resolved_root, target = _resolve_root_and_path(day_root)
    _assert_no_symlink_chain(raw_root, resolved_root, target)

    barrier = _forget.load_unified_forget_barrier_readonly(resolved_root)
    if barrier.get("fail_closed") or _forget.is_entity_forget_blocked(eid, barrier):
        return {
            "ok": False,
            "status": "rejected",
            "status_code": 409,
            "reason_code": "FORGET_BARRIER_BLOCKED",
            "barrier_fail_closed": bool(barrier.get("fail_closed")),
            "event_id": eid,
            "participant_intent_id": intent,
            "remaining_stock": 0,
            "sample_stock": 0,
            "already_claimed": False,
            "featured_catalog_item_id": "",
            "zero_write": True,
            "llm_calls": 0,
        }

    op_key = f"evt_sample_dec:{eid}:{intent}"
    fp = _tx.payload_fingerprint(
        {
            "op": "decrement_event_sample_stock",
            "event_id": eid,
            "participant_intent_id": intent,
        }
    )

    with _tx.state_file_lock(target):
        _assert_no_symlink_chain(raw_root, resolved_root, target)
        state, exists = _read_state_file_zero_write(target)
        if not exists or state is None:
            return {
                "ok": False,
                "status": "not_found",
                "status_code": 404,
                "reason_code": "EVENT_NOT_FOUND",
                "event_id": eid,
                "participant_intent_id": intent,
                "remaining_stock": 0,
                "sample_stock": 0,
                "already_claimed": False,
                "featured_catalog_item_id": "",
                "llm_calls": 0,
            }

        events_map = state.get("events")
        ev = events_map.get(eid) if isinstance(events_map, dict) else None
        if not isinstance(ev, dict):
            return {
                "ok": False,
                "status": "not_found",
                "status_code": 404,
                "reason_code": "EVENT_NOT_FOUND",
                "event_id": eid,
                "participant_intent_id": intent,
                "remaining_stock": 0,
                "sample_stock": 0,
                "already_claimed": False,
                "featured_catalog_item_id": "",
                "llm_calls": 0,
            }

        if _is_blocked_by_barrier(ev, "event_id", barrier):
            return {
                "ok": False,
                "status": "rejected",
                "status_code": 409,
                "reason_code": "FORGET_BARRIER_BLOCKED",
                "event_id": eid,
                "participant_intent_id": intent,
                "remaining_stock": 0,
                "sample_stock": 0,
                "already_claimed": False,
                "featured_catalog_item_id": "",
                "llm_calls": 0,
            }

        if str(ev.get("template_id") or "").strip() != "tea_tasting":
            return {
                "ok": False,
                "status": "rejected",
                "status_code": 400,
                "reason_code": "EVENT_NOT_TEA_TASTING",
                "event_id": eid,
                "participant_intent_id": intent,
                "remaining_stock": 0,
                "sample_stock": 0,
                "already_claimed": False,
                "featured_catalog_item_id": "",
                "llm_calls": 0,
            }

        featured_cid = str(ev.get("featured_catalog_item_id") or "").strip()
        current_stock = max(0, int(ev.get("sample_stock") or 0))
        raw_claimed = ev.get("claimed_participant_intent_ids")
        claimed_list: list[str] = (
            [str(x) for x in raw_claimed if isinstance(x, str) and x]
            if isinstance(raw_claimed, list)
            else []
        )

        if intent in claimed_list:
            return {
                "ok": True,
                "status": "already_claimed",
                "status_code": 200,
                "idempotent_replay": True,
                "already_claimed": True,
                "event_id": eid,
                "participant_intent_id": intent,
                "remaining_stock": current_stock,
                "sample_stock": current_stock,
                "featured_catalog_item_id": featured_cid,
                "revision": int(state.get("revision") or 0),
                "llm_calls": 0,
            }

        kind, existing = _tx.reconcile_evicted_or_active_op(
            resolved_root,
            state,
            op_key,
            dict_key="operations",
            payload_hash=fp,
        )
        if kind in ("hit_full", "hit_evicted") and existing is not None:
            return {
                "ok": True,
                "status": "already_claimed",
                "status_code": 200,
                "idempotent_replay": True,
                "already_claimed": True,
                "event_id": eid,
                "participant_intent_id": intent,
                "remaining_stock": current_stock,
                "sample_stock": current_stock,
                "featured_catalog_item_id": featured_cid,
                "revision": int(existing.get("revision") or state.get("revision") or 0),
                "llm_calls": 0,
            }

        if current_stock <= 0:
            return {
                "ok": False,
                "status": "rejected",
                "status_code": 409,
                "reason_code": "EVENT_SAMPLE_OUT_OF_STOCK",
                "idempotent_replay": False,
                "already_claimed": False,
                "event_id": eid,
                "participant_intent_id": intent,
                "remaining_stock": 0,
                "sample_stock": 0,
                "featured_catalog_item_id": featured_cid,
                "llm_calls": 0,
            }

        new_stock = current_stock - 1
        ev["sample_stock"] = new_stock
        claimed_list.append(intent)
        ev["claimed_participant_intent_ids"] = claimed_list
        ev["updated_at"] = now_str
        state["revision"] = int(state.get("revision") or 0) + 1
        state["updated_at"] = now_str

        receipt: dict[str, Any] = {
            "ok": True,
            "status": "applied",
            "status_code": 200,
            "idempotent_replay": False,
            "already_claimed": False,
            "event_id": eid,
            "participant_intent_id": intent,
            "stock_before": current_stock,
            "remaining_stock": new_stock,
            "sample_stock": new_stock,
            "featured_catalog_item_id": featured_cid,
            "revision": state["revision"],
            "updated_at": now_str,
            "llm_calls": 0,
        }
        _tx.stamp_receipt(
            state,
            op_key,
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


def restock_dynamic_item(
    day_root: Path | str,
    *,
    catalog_item_id: str,
    add_units: int,
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Atomically add stock units to an existing dynamic catalog item."""

    _now_dt, now_str = _format_now(now_iso)
    cid = str(catalog_item_id or "").strip()
    if not cid or not _SAFE_ID_RE.fullmatch(cid):
        return {
            "ok": False,
            "status": "rejected",
            "reason_code": "INVALID_CATALOG_ITEM_ID",
        }
    if (
        isinstance(add_units, bool)
        or not isinstance(add_units, int)
        or not (1 <= add_units <= MAX_STOCK_UNITS)
    ):
        return {
            "ok": False,
            "status": "rejected",
            "reason_code": "INVALID_RESTOCK_UNITS",
        }
    clean_op_key: Optional[str] = None
    if operation_key is not None:
        clean_op_key = _clean_text(operation_key, max_len=128)
        if not clean_op_key:
            return {
                "ok": False,
                "status": "rejected",
                "reason_code": "INVALID_OPERATION_KEY",
            }

    raw_root, resolved_root, target = _resolve_root_and_path(day_root)
    _assert_no_symlink_chain(raw_root, resolved_root, target)

    fp = _tx.payload_fingerprint(
        {
            "op": "restock_dynamic_item",
            "catalog_item_id": cid,
            "add_units": int(add_units),
        }
    )

    with _tx.state_file_lock(target):
        _assert_no_symlink_chain(raw_root, resolved_root, target)
        state, exists = _read_state_file_zero_write(target)
        if not exists or state is None:
            return {
                "ok": False,
                "status": "not_found",
                "reason_code": "DYNAMIC_ITEM_NOT_FOUND",
                "catalog_item_id": cid,
            }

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
                replay["ok"] = True
                return replay
            if kind == "hit_evicted" and existing is not None:
                return {
                    "ok": True,
                    "status": "already_applied",
                    "idempotent_replay": True,
                    "catalog_item_id": cid,
                    "revision": existing.get("revision", state.get("revision", 0)),
                }
            if kind in ("conflict", "expired") and existing is not None:
                return {
                    "ok": False,
                    "status": "rejected",
                    "reason_code": existing.get("reason_code", "OPERATION_KEY_CONFLICT"),
                    "catalog_item_id": cid,
                }

        items_map = state.get("items")
        item = items_map.get(cid) if isinstance(items_map, dict) else None
        if not isinstance(item, dict):
            return {
                "ok": False,
                "status": "not_found",
                "reason_code": "DYNAMIC_ITEM_NOT_FOUND",
                "catalog_item_id": cid,
            }

        before = int(item.get("stock_remaining", 0))
        after = min(MAX_STOCK_UNITS, before + int(add_units))
        item["stock_remaining"] = after
        item["stock_initial"] = max(int(item.get("stock_initial", 0)), after)
        item["updated_at"] = now_str
        state["revision"] = int(state.get("revision") or 0) + 1
        state["updated_at"] = now_str

        receipt: dict[str, Any] = {
            "ok": True,
            "status": "applied",
            "idempotent_replay": False,
            "catalog_item_id": cid,
            "add_units": int(add_units),
            "stock_before": before,
            "stock_remaining": after,
            "revision": state["revision"],
            "updated_at": now_str,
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


def apply_open_window_rain_to_amber(
    day_root: Path | str,
    *,
    open_window: bool,
    weather: str,
    operation_key: Optional[str] = None,
    catalog_item_id: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Ch. 125 §一: Deterministically rain-stain trailing amber inscription on open-window rain.

    Pure zero-LLM helper (``llm_calls == 0``). When ``open_window`` is False or
    ``weather`` is not rainy, performs 100% zero disk writes. When open-window rain
    occurs, stains the trailing clause to ``"水渍洇开看不清"`` and sets
    ``inscription_legibility="rain_stained"`` while preserving historical origin
    (``amber_origin_inscription``, ``registered_at``, ``patina_source_item_id``).
    """

    weather_norm = _strip_emojis_and_ctrl(str(weather or "")).lower().replace(" ", "_") or "clear"
    raw_root, resolved_root, target = _resolve_root_and_path(day_root)
    _assert_no_symlink_chain(raw_root, resolved_root, target)

    if (not bool(open_window)) or (weather_norm not in _AMBER_RAINY_WEATHERS):
        return {
            "ok": True,
            "status": "noop",
            "idempotent_replay": False,
            "open_window": bool(open_window),
            "weather": weather_norm,
            "stained_item_ids": [],
            "stained_count": 0,
            "stained_items": [],
            "zero_write": True,
            "llm_calls": 0,
        }

    _now_dt, now_str = _format_now(now_iso)
    clean_op_key: Optional[str] = None
    if operation_key is not None:
        clean_op_key = _clean_text(operation_key, max_len=128)
        if not clean_op_key:
            raise WorldCatalogError("INVALID_OPERATION_KEY", "operation_key must be non-empty")

    target_cid = str(catalog_item_id).strip() if catalog_item_id is not None and str(catalog_item_id).strip() else None
    fp = _tx.payload_fingerprint(
        {
            "op": "apply_open_window_rain_to_amber",
            "open_window": True,
            "weather": weather_norm,
            "catalog_item_id": target_cid or "*",
        }
    )

    with _tx.state_file_lock(target):
        _assert_no_symlink_chain(raw_root, resolved_root, target)
        state, exists = _read_state_file_zero_write(target)
        if not exists or state is None:
            return {
                "ok": True,
                "status": "noop",
                "idempotent_replay": False,
                "open_window": True,
                "weather": weather_norm,
                "stained_item_ids": [],
                "stained_count": 0,
                "stained_items": [],
                "llm_calls": 0,
            }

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
                    "open_window": True,
                    "weather": weather_norm,
                    "stained_item_ids": [],
                    "stained_count": 0,
                    "stained_items": [],
                    "revision": existing.get("revision", state.get("revision", 0)),
                    "llm_calls": 0,
                }
            if kind in ("conflict", "expired") and existing is not None:
                return {
                    "ok": False,
                    "status": "rejected",
                    "status_code": 409,
                    "reason_code": existing.get("reason_code", "OPERATION_KEY_CONFLICT"),
                    "operation_key": clean_op_key,
                    "llm_calls": 0,
                }

        items_map = state.get("items")
        if not isinstance(items_map, dict):
            items_map = {}

        stained_ids: list[str] = []
        stained_summaries: list[dict[str, Any]] = []
        for cid in sorted(items_map.keys()):
            if target_cid is not None and cid != target_cid:
                continue
            item = items_map.get(cid)
            if not isinstance(item, dict):
                continue
            cur_amber = str(item.get("amber_inscription") or "").strip()
            if not cur_amber:
                continue
            if str(item.get("inscription_legibility") or "clear") == "rain_stained":
                continue
            origin = str(item.get("amber_origin_inscription") or cur_amber).strip()
            item["amber_origin_inscription"] = origin
            stained_text = _stain_amber_trailing_clause(cur_amber)
            item["amber_inscription"] = stained_text
            item["inscription_legibility"] = "rain_stained"
            item["updated_at"] = now_str
            stained_ids.append(cid)
            stained_summaries.append(
                {
                    "catalog_item_id": cid,
                    "name_cn": str(item.get("name_cn") or ""),
                    "amber_inscription": stained_text,
                    "amber_origin_inscription": origin,
                    "inscription_legibility": "rain_stained",
                    "registered_at": item.get("registered_at"),
                }
            )

        if stained_ids or clean_op_key is not None:
            state["revision"] = int(state.get("revision") or 0) + (1 if stained_ids else 0)
            state["updated_at"] = now_str

        receipt: dict[str, Any] = {
            "ok": True,
            "status": "applied" if stained_ids else "noop",
            "idempotent_replay": False,
            "open_window": True,
            "weather": weather_norm,
            "stained_item_ids": stained_ids,
            "stained_count": len(stained_ids),
            "stained_items": stained_summaries,
            "revision": int(state.get("revision") or 0),
            "updated_at": now_str,
            "llm_calls": 0,
        }
        if clean_op_key is not None:
            receipt["operation_key"] = clean_op_key
            _tx.stamp_receipt(
                state,
                clean_op_key,
                receipt,
                revision=int(state.get("revision") or 0),
                dict_key="operations",
                payload_hash=fp,
                committed_at=now_str,
            )
            _tx.trim_receipts_by_op_seq(
                state,
                dict_key="operations",
                max_keep=MAX_OP_RECEIPTS,
            )
        if stained_ids or clean_op_key is not None:
            _atomic_write_json_0600(raw_root, resolved_root, target, state)
        return receipt


def find_dynamic_fixture_light_declaration_zero_write(
    day_root_or_home: Optional[Path | str],
    catalog_item_id: str,
) -> Optional[dict[str, Any]]:
    """Zero-write room light fixture lookup for dynamic ``decor_fixture`` lamps."""

    if day_root_or_home is None or not isinstance(catalog_item_id, str):
        return None
    cid = catalog_item_id.strip()
    if not cid:
        return None
    snap = read_dynamic_catalog_zero_write(day_root_or_home, include_out_of_stock=True)
    if snap.get("barrier_fail_closed"):
        return None
    item = (snap.get("items_by_id") or {}).get(cid)
    if not isinstance(item, Mapping):
        return None
    if str(item.get("template_id") or "") != "decor_fixture":
        return None
    light_band = item.get("light_band")
    if light_band is None and isinstance(item.get("declaration"), Mapping):
        light_band = item["declaration"].get("light_band")
    if not isinstance(light_band, str) or light_band not in ("dim", "moderate", "bright"):
        return None
    return {
        "catalog_item_id": cid,
        "powerable": True,
        "light_band": light_band,
        "declared_source": f"catalog:{cid}",
        "label": str(item.get("name_cn") or item.get("name") or cid),
    }


__all__ = [
    "ALLOWED_CONTAINER_CAPABILITIES",
    "ALLOWED_FIXTURE_SURFACES",
    "ALLOWED_INSCRIPTION_LEGIBILITIES",
    "ALLOWED_LIGHT_BANDS",
    "ALLOWED_SWEETNESS_LEVELS",
    "ALLOWED_UNLOCK_VIA",
    "ALLOWED_WARMTH_EFFECTS",
    "CURRENCY",
    "CatalogKeeperReserveSpec",
    "DEFAULT_INITIAL_STOCK",
    "EVENT_TEMPLATES",
    "FORBIDDEN_CANDIDATE_FIELDS",
    "ITEM_CAPABILITY_TEMPLATES",
    "KEEPER_KEEPSAKES_BY_ID",
    "KEEPER_KEEPSAKE_ITEMS",
    "KEEPER_SELF_RESERVED_CODE",
    "KEEPER_SELF_RESERVED_DISPLAY_CN",
    "MAX_AMBER_CHARS",
    "MAX_CATALOG_EVENTS",
    "MAX_CATALOG_ITEMS",
    "MAX_INGREDIENTS_COUNT",
    "MAX_INGREDIENT_ITEM_CHARS",
    "MAX_SWEETNESS_CHARS",
    "MAX_WARMTH_CHARS",
    "RAIN_STAINED_SUFFIX_CN",
    "SCHEMA",
    "STATE_REL_PATH",
    "WorldCatalogError",
    "apply_open_window_rain_to_amber",
    "catalog_state_path",
    "checkout_catalog_item",
    "decrement_dynamic_item_stock",
    "decrement_event_sample_stock",
    "find_dynamic_fixture_light_declaration_zero_write",
    "get_keeper_keepsake_items",
    "read_dynamic_catalog_zero_write",
    "register_catalog_batch",
    "restock_dynamic_item",
    "seed_keeper_keepsakes",
    "validate_candidate_event",
    "validate_candidate_item",
    "validate_catalog_purchase",
]
