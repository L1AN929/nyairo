#!/usr/bin/env python3
"""Scoped World Content Generator & Anti-Spoil Firewall (v0.9 Pillar B).

Generates store-scoped seasonal/epoch content batches either:
1. Deterministically offline (``llm_proposal_fn is None``, ``llm_calls == 0``)
   using SHA-256 combinators over ``(instance_seed, theme, store_id, season,
   trigger_epoch)``, OR
2. Via an injected scoped proposal callback (``llm_proposal_fn``) strictly
   gated by:
   - ``anti_spoil_guard(raw_context)`` BEFORE cooldown, budget, or callback,
   - per-store cooldown (``MIN_GENERATION_COOLDOWN_HOURS = 12``),
   - ``budget.reserve(REQUEST_KIND_CONTENT, est_tokens=..., now=...)`` BEFORE
     invoking ``llm_proposal_fn``,
   - canonical validation through ``world_content_catalog``.

Zero private desires, chat transcripts, diaries, or hidden stances may ever
enter the generator context.
"""
from __future__ import annotations

import copy
import hashlib
import json
import sys
import unicodedata
from collections.abc import Callable, Mapping, Sequence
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
    from components.world.scripts import world_content_catalog as _catalog
except ImportError:  # pragma: no cover
    import world_content_catalog as _catalog  # type: ignore[no-redef]

try:
    from components.life.scripts import life_request_budget as _budget_mod
except ImportError:  # pragma: no cover
    import life_request_budget as _budget_mod  # type: ignore[no-redef]

try:
    from components.world.scripts import world_open_storefront as _storefront
except ImportError:  # pragma: no cover
    try:
        import world_open_storefront as _storefront  # type: ignore[no-redef]
    except ImportError:
        _storefront = None  # type: ignore[assignment]

try:
    from components.world.scripts import v05_world_director as _director
except ImportError:  # pragma: no cover
    try:
        import v05_world_director as _director  # type: ignore[no-redef]
    except ImportError:
        _director = None  # type: ignore[assignment]


DEFAULT_TZ = timezone(timedelta(hours=8))
MIN_GENERATION_COOLDOWN_HOURS = 12
DEFAULT_EST_TOKENS = 1200

_UNSOLICITED_CURIO_TRIGGER_REASONS: frozenset[str] = frozenset(
    {
        "DAILY_CURIO",
        "UNSOLICITED_CURIO",
        "CURIO_SPAWN",
        "DAILY_EVENT",
        "UNSOLICITED_EVENT",
        "PROACTIVE_CURIO",
        "PASSING_CURIO",
    }
)


def read_calm_gate_for_world_generation_zero_write(
    day_root: Path | str,
    *,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Zero-write Ch.104 calm_gate check for unsolicited curios, events, and refreshes."""

    if _director is not None:
        probe = getattr(_director, "read_calm_gate_status_zero_write", None)
        if callable(probe):
            try:
                status = probe(day_root, now_iso=now_iso)
                if isinstance(status, Mapping):
                    return dict(status)
            except Exception:
                pass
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

REQUEST_KIND_CONTENT: str = getattr(_budget_mod, "REQUEST_KIND_CONTENT", "content")
RequestBudgetError = getattr(_budget_mod, "RequestBudgetError", RuntimeError)


def _is_request_budget_error(exc: BaseException) -> bool:
    if isinstance(exc, RequestBudgetError):
        return True
    return type(exc).__name__ == "RequestBudgetError" and hasattr(exc, "reason_code")


class AntiSpoilViolationError(ValueError):
    """Raised when private desires, chat logs, diaries, or hidden stances leak into world generation."""

    def __init__(self, reason_code: str, offending_key: str = "") -> None:
        self.reason_code = str(reason_code or "ANTI_SPOIL_PRIVATE_KEY_FORBIDDEN")
        self.offending_key = str(offending_key or "")
        detail = (
            f"{self.reason_code}: forbidden private context key {self.offending_key!r}"
            if self.offending_key
            else self.reason_code
        )
        super().__init__(detail)


FORBIDDEN_PRIVATE_SPOIL_KEYS: frozenset[str] = frozenset(
    {
        "private_desires",
        "everyday_desires",
        "unexpressed_wishes",
        "retained_concerns",
        "turn_only_buffer",
        "chat_transcript",
        "recent_messages",
        "partner_chat",
        "diary",
        "diary_entries",
        "private_note",
        "private_drafts",
        "stance_containment",
        "v09_true_stance",
        "subject_last_seen_place",
        "solo_slot",
        "solo_ledger",
        "incoming_user_text",
        "ephemeral_turn_hint",
    }
)

PUBLIC_WORLD_CONTEXT_WHITELIST: frozenset[str] = frozenset(
    {
        "world_id",
        "theme",
        "seed",
        "season",
        "solar_term",
        "weather",
        "store_id",
        "store_name",
        "store_tier",
        "allowed_templates",
        "existing_item_names",
        "public_placed_orders_only",
        "store_sales_counts",
    }
)

_PUBLIC_ORDER_ALLOWED_KEYS: frozenset[str] = frozenset(
    {
        "order_id",
        "commitment_id",
        "venue_id",
        "store_id",
        "item_title_cn",
        "template_id",
        "status",
        "due_at",
    }
)

VALID_STORE_TIERS: tuple[str, ...] = (
    "corner",
    "neighborhood",
    "campus",
    "artisan",
    "boutique",
)

STORE_DEFAULT_TIERS: dict[str, str] = {
    "bakery_corner": "corner",
    "convenience_store": "corner",
    "tea_stall": "corner",
    "small_diner": "corner",
    "home_goods_store": "neighborhood",
    "old_bookshop": "neighborhood",
    "bookstore": "neighborhood",
    "bookshop": "neighborhood",
    "tea_house": "neighborhood",
    "cafe": "artisan",
    "saeki_cafe": "artisan",
    "cafe_corner": "artisan",
    "craft_corner": "boutique",
}


def _strip_emojis_and_ctrl(text: str) -> str:
    out: list[str] = []
    for ch in text:
        cat = unicodedata.category(ch)
        if cat == "So" or cat.startswith("C"):
            continue
        out.append(ch)
    return " ".join("".join(out).split()).strip()


def _clean_str(raw: Any, *, max_len: int = 80, default: str = "") -> str:
    if not isinstance(raw, str):
        return default
    cleaned = _strip_emojis_and_ctrl(raw)
    if not cleaned:
        return default
    return cleaned[:max_len]


def _scan_forbidden_private_keys(obj: Any, *, _depth: int = 0) -> Optional[str]:
    if _depth > 20:
        raise AntiSpoilViolationError("ANTI_SPOIL_CONTEXT_TOO_DEEP")
    if isinstance(obj, Mapping):
        for key, value in obj.items():
            key_str = str(key).strip()
            key_norm = key_str.lower()
            if key_norm in FORBIDDEN_PRIVATE_SPOIL_KEYS:
                return key_str
            nested = _scan_forbidden_private_keys(value, _depth=_depth + 1)
            if nested is not None:
                return nested
    elif isinstance(obj, (list, tuple, set, frozenset)):
        for elem in obj:
            nested = _scan_forbidden_private_keys(elem, _depth=_depth + 1)
            if nested is not None:
                return nested
    return None


def anti_spoil_guard(raw_context: Mapping[str, Any]) -> dict[str, Any]:
    """Recursively verify zero private desire/chat/diary keys exist and return a strict
    public-world-only whitelist dict (``world_id``, ``theme``, ``seed``, ``season``,
    ``solar_term``, ``weather``, ``store_id``, ``store_name``, ``allowed_templates``,
    ``existing_item_names``, ``public_placed_orders_only``, ``store_sales_counts``).

    Raises ``AntiSpoilViolationError`` on any smuggled private key at any nesting depth.
    """

    if not isinstance(raw_context, Mapping):
        raise AntiSpoilViolationError("INVALID_WORLD_CONTEXT")

    offending = _scan_forbidden_private_keys(raw_context)
    if offending is not None:
        raise AntiSpoilViolationError(
            "ANTI_SPOIL_PRIVATE_KEY_FORBIDDEN", offending_key=offending
        )

    clean: dict[str, Any] = {}
    if "world_id" in raw_context:
        clean["world_id"] = _clean_str(raw_context.get("world_id"), max_len=64, default="shiomi_city")
    if "theme" in raw_context:
        clean["theme"] = _clean_str(raw_context.get("theme"), max_len=32, default="coastal")
    if "seed" in raw_context:
        raw_seed = raw_context.get("seed")
        if isinstance(raw_seed, int) and not isinstance(raw_seed, bool):
            clean["seed"] = str(raw_seed)
        else:
            clean["seed"] = _clean_str(raw_seed, max_len=64, default="default")
    if "season" in raw_context:
        clean["season"] = _clean_str(raw_context.get("season"), max_len=24, default="spring").lower()
    if "solar_term" in raw_context:
        clean["solar_term"] = _clean_str(raw_context.get("solar_term"), max_len=32, default="")
    if "weather" in raw_context:
        clean["weather"] = _clean_str(raw_context.get("weather"), max_len=32, default="clear").lower()
    if "store_id" in raw_context:
        clean["store_id"] = _clean_str(raw_context.get("store_id"), max_len=64, default="")
    if "store_name" in raw_context:
        clean["store_name"] = _clean_str(raw_context.get("store_name"), max_len=64, default="")
    if "store_tier" in raw_context:
        raw_st = _clean_str(raw_context.get("store_tier"), max_len=24, default="").lower()
        if raw_st in VALID_STORE_TIERS:
            clean["store_tier"] = raw_st
    if "allowed_templates" in raw_context:
        raw_tpls = raw_context.get("allowed_templates")
        if isinstance(raw_tpls, Sequence) and not isinstance(raw_tpls, (str, bytes)):
            clean["allowed_templates"] = [
                str(t).strip()
                for t in raw_tpls
                if isinstance(t, str) and str(t).strip() in _catalog.ITEM_CAPABILITY_TEMPLATES
            ]
        else:
            clean["allowed_templates"] = []
    if "existing_item_names" in raw_context:
        raw_names = raw_context.get("existing_item_names")
        if isinstance(raw_names, Sequence) and not isinstance(raw_names, (str, bytes)):
            clean["existing_item_names"] = [
                _clean_str(n, max_len=48)
                for n in list(raw_names)[:64]
                if isinstance(n, str) and _clean_str(n, max_len=48)
            ]
        else:
            clean["existing_item_names"] = []
    if "public_placed_orders_only" in raw_context:
        raw_orders = raw_context.get("public_placed_orders_only")
        sanitized_orders: list[dict[str, Any]] = []
        if isinstance(raw_orders, Sequence) and not isinstance(raw_orders, (str, bytes)):
            for row in list(raw_orders)[:24]:
                if not isinstance(row, Mapping):
                    continue
                sanitized_row: dict[str, Any] = {}
                for ok_key in _PUBLIC_ORDER_ALLOWED_KEYS:
                    if ok_key in row and row[ok_key] is not None:
                        val = row[ok_key]
                        if isinstance(val, str):
                            cleaned_val = _clean_str(val, max_len=80)
                            if cleaned_val:
                                sanitized_row[ok_key] = cleaned_val
                        elif isinstance(val, int) and not isinstance(val, bool):
                            sanitized_row[ok_key] = int(val)
                if sanitized_row:
                    sanitized_orders.append(sanitized_row)
        clean["public_placed_orders_only"] = sanitized_orders
    if "store_sales_counts" in raw_context:
        raw_sales = raw_context.get("store_sales_counts")
        sanitized_sales: dict[str, int] = {}
        if isinstance(raw_sales, Mapping):
            for raw_item_id, raw_count in sorted(
                raw_sales.items(), key=lambda kv: str(kv[0])
            )[:64]:
                if not isinstance(raw_item_id, str):
                    continue
                clean_item_id = _clean_str(raw_item_id, max_len=96)
                if not clean_item_id:
                    continue
                if isinstance(raw_count, int) and not isinstance(raw_count, bool) and raw_count > 0:
                    sanitized_sales[clean_item_id] = int(raw_count)
        clean["store_sales_counts"] = sanitized_sales

    return clean


def _read_json_zero_write(path: Path) -> Optional[dict[str, Any]]:
    try:
        if path.is_symlink() or not path.is_file():
            return None
        doc = json.loads(path.read_text(encoding="utf-8"))
        return doc if isinstance(doc, dict) else None
    except (OSError, ValueError, TypeError):
        return None


def _default_templates_for_store(store_id: str, store_name: str = "") -> list[str]:
    hint = f"{store_id} {store_name}".lower()
    if any(k in hint for k in ("book", "书")):
        return ["reading_booklet", "desk_vessel", "decor_fixture"]
    if any(k in hint for k in ("cafe", "tea", "coffee", "bakery", "茶", "咖", "面包", "甜")):
        return ["drink_warm", "snack_portable", "meal_light", "desk_vessel"]
    if any(k in hint for k in ("home_goods", "furnish", "craft", "家居", "杂货", "器皿", "手作")):
        return ["decor_fixture", "desk_vessel", "snack_portable"]
    return ["drink_warm", "snack_portable", "meal_light", "desk_vessel", "reading_booklet"]


def _lookup_topology_store_meta_zero_write(
    day_root: Optional[Path | str],
    store_id: str,
) -> tuple[Optional[str], Optional[str]]:
    """Zero-write lookup of ``(store_name, store_tier)`` from ``topology.json`` if present."""

    clean_store = str(store_id or "").strip()
    if day_root is None or not clean_store:
        return None, None
    try:
        paths = _instance_paths.resolve_instance_paths(day_root)
        canonical_root = paths.day_root
        pkg_dir = paths.world_package_dir
    except Exception:
        canonical_root = Path(str(day_root)).expanduser()
        pkg_dir = None

    candidates: list[Path] = []
    if pkg_dir is not None:
        candidates.append(pkg_dir / "topology.json")
    for cand in (
        canonical_root / "world-package" / "topology.json",
        canonical_root / "world_package" / "topology.json",
        canonical_root / "world" / "topology.json",
        canonical_root / "topology.json",
    ):
        if cand not in candidates:
            candidates.append(cand)

    for topo_path in candidates:
        try:
            if topo_path.parent.is_symlink() or topo_path.is_symlink():
                continue
        except OSError:
            continue
        topo = _read_json_zero_write(topo_path)
        if not isinstance(topo, Mapping):
            continue
        for loc in topo.get("locations") or ():
            if not isinstance(loc, Mapping):
                continue
            if str(loc.get("location_id") or "").strip() == clean_store:
                raw_name = loc.get("name")
                name_val = str(raw_name).strip() if isinstance(raw_name, str) and raw_name.strip() else None
                raw_tier = str(loc.get("store_tier") or "").strip().lower()
                tier_val = raw_tier if raw_tier in VALID_STORE_TIERS else None
                return name_val, tier_val
    return None, None


def resolve_store_tier_zero_write(
    day_root: Optional[Path | str],
    store_id: str,
    *,
    explicit_tier: Optional[str] = None,
) -> str:
    """Resolve canonical ``store_tier`` via explicit override -> ``topology.json`` -> ``STORE_DEFAULT_TIERS`` -> ``neighborhood``."""

    if explicit_tier is not None:
        clean_explicit = str(explicit_tier).strip().lower()
        if clean_explicit in VALID_STORE_TIERS:
            return clean_explicit
    clean_store = str(store_id or "").strip()
    _topo_name, topo_tier = _lookup_topology_store_meta_zero_write(day_root, clean_store)
    if topo_tier in VALID_STORE_TIERS:
        return str(topo_tier)
    default_tier = STORE_DEFAULT_TIERS.get(clean_store.lower())
    if default_tier in VALID_STORE_TIERS:
        return default_tier
    return "neighborhood"


def _build_public_world_context_zero_write(
    day_root: Path | str,
    *,
    store_id: str,
    now_dt: datetime,
) -> dict[str, Any]:
    paths = _instance_paths.resolve_instance_paths(day_root)
    canonical_root = paths.day_root
    world_doc = (
        _read_json_zero_write(paths.world_state_json)
        or _read_json_zero_write(canonical_root / "world" / "world_state.json")
        or _read_json_zero_write(canonical_root / "data" / "world" / "world_state.json")
        or {}
    )
    inst_doc = (
        _read_json_zero_write(paths.instance_json) if paths.instance_json is not None else None
    ) or _read_json_zero_write(canonical_root / "run" / "nyairo-day.instance.json") or {}
    nb_doc = _read_json_zero_write(canonical_root / "world" / "v04_neighborhood_state.json") or {}

    world_id = str(world_doc.get("world_id") or inst_doc.get("world_id") or "shiomi_city")
    seed = str(
        inst_doc.get("world_seed")
        or inst_doc.get("seed")
        or world_doc.get("world_seed")
        or world_id
    )
    raw_theme = str(inst_doc.get("theme") or world_doc.get("theme") or "").strip()
    if not raw_theme or raw_theme.lower() in ("procedural", "freeform", "auto"):
        resolver = getattr(_instance_paths, "resolve_effective_world_theme", None)
        resolved_t: Optional[str] = None
        if callable(resolver):
            try:
                cand_t = resolver(canonical_root)
                if isinstance(cand_t, str) and cand_t.strip():
                    resolved_t = cand_t.strip()
            except Exception:
                resolved_t = None
        if not resolved_t and _director is not None:
            dir_resolver = getattr(_director, "_resolve_effective_theme_zero_write", None)
            if callable(dir_resolver):
                try:
                    cand_t, _sym = dir_resolver(Path(str(day_root)).expanduser(), canonical_root, raw_theme=raw_theme or None)
                    if isinstance(cand_t, str) and cand_t.strip():
                        resolved_t = cand_t.strip()
                except Exception:
                    resolved_t = None
        theme = resolved_t or (raw_theme if raw_theme else "coastal")
    else:
        theme = raw_theme
    env_nb = nb_doc.get("environment") if isinstance(nb_doc.get("environment"), Mapping) else {}
    env_w = world_doc.get("environment") if isinstance(world_doc.get("environment"), Mapping) else {}

    month = now_dt.month
    inferred_season = (
        "spring"
        if month in (3, 4, 5)
        else ("summer" if month in (6, 7, 8) else ("autumn" if month in (9, 10, 11) else "winter"))
    )
    season = str(env_nb.get("season") or env_w.get("season") or inferred_season).strip().lower()
    solar_term = str(env_nb.get("solar_term") or env_w.get("solar_term") or "").strip()
    weather = str(env_nb.get("weather") or env_w.get("weather") or "clear").strip().lower()

    topo_name, topo_tier = _lookup_topology_store_meta_zero_write(canonical_root, store_id)
    store_name = topo_name or store_id
    store_tier = resolve_store_tier_zero_write(
        canonical_root, store_id, explicit_tier=topo_tier
    )

    existing_snap = _catalog.read_dynamic_catalog_zero_write(
        canonical_root, store_id=store_id, include_out_of_stock=True
    )
    existing_names = [
        str(row.get("name_cn") or row.get("name") or "")
        for row in existing_snap.get("items") or []
        if isinstance(row, Mapping) and (row.get("name_cn") or row.get("name"))
    ]

    public_signals = collect_public_store_signals_zero_write(canonical_root, store_id)
    raw_public_ctx = {
        "world_id": world_id,
        "theme": theme,
        "seed": seed,
        "season": season,
        "solar_term": solar_term,
        "weather": weather,
        "store_id": store_id,
        "store_name": store_name,
        "store_tier": store_tier,
        "allowed_templates": _default_templates_for_store(store_id, store_name),
        "existing_item_names": existing_names,
        "public_placed_orders_only": list(public_signals.get("public_placed_orders_only") or []),
        "store_sales_counts": dict(public_signals.get("store_sales_counts") or {}),
    }
    return anti_spoil_guard(raw_public_ctx)


def _sha_idx(material: str, modulo: int) -> int:
    if modulo <= 0:
        return 0
    digest = hashlib.sha256(material.encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big") % modulo


_SEASON_DRINK_POOL: dict[str, tuple[tuple[str, str, str, str, str], ...]] = {
    "spring": (
        ("雨前明前绿茶", "budget", "清浅豆香", "回甘利落微涩", "当季头茬细嫩茶叶现冲的热茶"),
        ("焙火春乌龙", "standard", "浅兰花焙香", "茶汤微醇不甜腻", "轻焙火春茶，温热饮用"),
        ("柚花白茶热饮", "standard", "淡柚花香", "入口柔和带微苦回甘", "干柚花与寿眉拼配的热泡茶"),
    ),
    "summer": (
        ("炭焙麦茶热杯", "budget", "炒麦焦香", "微苦爽口无糖", "粗麦现煮的热麦茶，解腻清爽"),
        ("青梅陈皮热饮", "standard", "微酸陈皮香", "酸涩中带淡淡回甜", "青梅干配老陈皮慢泡的温饮"),
        ("姜丝玄米茶", "standard", "炒米焦香", "米香明显略带辛感", "玄米配少量嫩姜丝冲泡的热茶"),
    ),
    "autumn": (
        ("慢焙桂花乌龙", "standard", "干桂花与炭焙香", "汤色琥珀微苦回甘", "秋日现窨干桂花配重焙乌龙"),
        ("陈皮熟普热杯", "standard", "木质陈香", "口感厚实略带药香", "小火焖泡的陈皮熟普热饮"),
        ("红枣焙茶", "budget", "微甜枣香与焙火香", "余味温和不齁甜", "无额外加糖的烘青焙茶配干枣片"),
    ),
    "winter": (
        ("炭焙黑豆茶", "budget", "烘烤黑豆香", "汤感温厚带微焦味", "现炒黑豆冲泡的冬日无咖啡因热饮"),
        ("肉桂烤苹果热饮", "standard", "肉桂与焦糖果香", "微酸温热偏浓郁", "烤苹果片配整根肉桂小火煮制"),
        ("重焙茎茶", "standard", "焦糖木质焙香", "微苦后段清甜", "低温慢焙的冬令茎茶热杯"),
    ),
}

_SEASON_SNACK_POOL: dict[str, tuple[tuple[str, str, str, dict[str, Any]], ...]] = {
    "spring": (
        (
            "海盐黄油小饼干铁盒",
            "standard",
            "酥松微咸，黄油与粗盐颗粒分明",
            {
                "container_kind": "cookie_tin",
                "label_cn": "浅青色铁皮饼干盒",
                "capacity_slots": 4,
                "drinkware": False,
                "supported_capabilities": ["STORE_ITEMS", "ATTACH_LABEL", "ADD_NOTE"],
                "material_cn": "马口铁",
            },
        ),
        (
            "艾草米香酥片盒",
            "budget",
            "草本微苦伴米香，口感偏干脆",
            {
                "container_kind": "cookie_tin",
                "label_cn": "小号方形点心铁盒",
                "capacity_slots": 3,
                "drinkware": False,
                "supported_capabilities": ["STORE_ITEMS", "ATTACH_LABEL", "ADD_NOTE"],
                "material_cn": "马口铁",
            },
        ),
    ),
    "summer": (
        (
            "柠檬皮脆饼铁罐",
            "standard",
            "微酸带柑橘皮苦香，质地偏脆",
            {
                "container_kind": "cookie_tin",
                "label_cn": "圆筒点心铁罐",
                "capacity_slots": 4,
                "drinkware": False,
                "supported_capabilities": ["STORE_ITEMS", "ATTACH_LABEL", "ADD_NOTE"],
                "material_cn": "马口铁",
            },
        ),
        (
            "白芝麻薄脆饼盒",
            "budget",
            "烘烤芝麻香气明显，微咸低糖",
            {
                "container_kind": "cookie_tin",
                "label_cn": "扁平点心铁盒",
                "capacity_slots": 4,
                "drinkware": False,
                "supported_capabilities": ["STORE_ITEMS", "ATTACH_LABEL", "ADD_NOTE"],
                "material_cn": "马口铁",
            },
        ),
    ),
    "autumn": (
        (
            "栗子荞麦曲奇铁盒",
            "standard",
            "粗粮微糙带烤栗仁香，甜度克制",
            {
                "container_kind": "cookie_tin",
                "label_cn": "深棕铁皮饼干盒",
                "capacity_slots": 5,
                "drinkware": False,
                "supported_capabilities": ["STORE_ITEMS", "ATTACH_LABEL", "ADD_NOTE"],
                "material_cn": "马口铁",
            },
        ),
        (
            "桂花核桃酥盒",
            "standard",
            "酥皮微油伴核桃焙香，甜味偏淡",
            {
                "container_kind": "cookie_tin",
                "label_cn": "八角铁皮点心盒",
                "capacity_slots": 4,
                "drinkware": False,
                "supported_capabilities": ["STORE_ITEMS", "ATTACH_LABEL", "ADD_NOTE"],
                "material_cn": "马口铁",
            },
        ),
    ),
    "winter": (
        (
            "姜味燕麦饼干铁盒",
            "standard",
            "辛辣姜粉与烤燕麦交织，越嚼越硬实",
            {
                "container_kind": "cookie_tin",
                "label_cn": "厚壁铁皮饼干盒",
                "capacity_slots": 5,
                "drinkware": False,
                "supported_capabilities": ["STORE_ITEMS", "ATTACH_LABEL", "ADD_NOTE"],
                "material_cn": "马口铁",
            },
        ),
        (
            "黑可可海盐脆片盒",
            "budget",
            "微苦高可可味，尾段带海盐咸感",
            {
                "container_kind": "cookie_tin",
                "label_cn": "哑光小铁盒",
                "capacity_slots": 3,
                "drinkware": False,
                "supported_capabilities": ["STORE_ITEMS", "ATTACH_LABEL", "ADD_NOTE"],
                "material_cn": "马口铁",
            },
        ),
    ),
}

_MEAL_POOL: tuple[tuple[str, str, str, str], ...] = (
    ("烤时蔬厚蛋三明治", "budget", "微焦吐司夹软嫩厚蛋与烤菜，盐味适中", "现烤简餐三明治"),
    ("菌菇杂粮温热饭团", "budget", "微咸菌菇酱拌入粗粮米饭，紧实耐饱", "街角热柜手作饭团"),
    ("味噌烤豆腐便当", "standard", "豆香浓重伴微咸赤味噌，配两道清炒小菜", "午间限量轻食便当"),
    ("土豆玉米奶油浓汤杯", "standard", "质地偏稠，胡椒味明显，温热顶饱", "配烤面包边的浓汤简餐"),
)

_VESSEL_POOL: tuple[tuple[str, str, int, bool, str, str], ...] = (
    ("粗陶宽口马克杯", "standard", 3, True, "粗陶", "釉面略带手工颗粒的日常宽口杯"),
    ("素白玻璃冷水杯", "budget", 2, True, "硼硅玻璃", "壁厚均匀的透明案头水杯"),
    ("原木分格笔筒", "budget", 5, False, "榉木", "适合收纳文具与纸条的案头木筒"),
    ("青灰釉小茶杯", "standard", 2, True, "瓷土", "杯壁略厚的青灰釉面品茶杯"),
)

_FIXTURE_POOL: tuple[tuple[str, str, tuple[str, ...], Optional[str], str, str], ...] = (
    ("磨砂玻璃小台灯", "budget", (), "dim", "磨砂玻璃与木座", "光线柔和偏暗的桌角小台灯"),
    ("折纸罩暖光工作灯", "standard", (), "moderate", "厚纸罩与铁艺", "适合桌面阅读的中等亮度台灯"),
    ("素木窗边矮几", "standard", ("desk_surface",), None, "原木", "靠窗可放杯碟与小册子的素木矮几"),
    ("黄铜罩立式阅读灯", "hearty", (), "bright", "黄铜与亚麻", "照明清晰的立式阅读灯具"),
)

_BOOKLET_POOL: tuple[tuple[str, str, int, list[str], str, str], ...] = (
    (
        "潮汐与码头气象札记",
        "budget",
        16,
        ["气象", "海岸", "地方记录"],
        "记录风向与潮位变化时，连续对照三日气压比单日经验更可靠。",
        "十月中旬西北风起前，水面常先出现细碎短浪，再伴随气压缓慢下沉。",
    ),
    (
        "器物修补手记小册",
        "standard",
        24,
        ["手作", "修补", "日常物"],
        "保留修补痕迹并非缺陷，而是器物继续参与日常使用的证明。",
        "裂口沿釉面延伸未透底时，清理缝隙后以生漆薄涂，干透仍可盛放干物。",
    ),
    (
        "街区旧木窗测绘册",
        "standard",
        20,
        ["建筑", "街巷", "观察"],
        "老街区采光差异多来自檐口伸出比例与窗棂开合方式，而非朝向本身。",
        "同样朝南的二层木窗，若外檐伸出超过六十厘米，正午直射光会明显退缩。",
    ),
    (
        "烘焙火候对照简册",
        "budget",
        12,
        ["茶饮", "火候", "饮食"],
        "焙火程度决定香气走向，轻焙留花香，重焙出木质焦韵与微苦。",
        "相同茶青在低温延长二十分钟复焙后，青味退去，汤感更沉但鲜爽度下降。",
    ),
)


_ITEM_SENSORY_META: dict[str, dict[str, Any]] = {
    "雨前明前绿茶": {
        "sweetness_cn": "无糖清回甘",
        "sweetness_level": "unsweetened",
        "warmth_cn": "温热舒口",
        "warmth_effect": "neutral",
        "ingredients_cn": ["明前绿茶", "山泉水"],
    },
    "焙火春乌龙": {
        "sweetness_cn": "无糖醇和",
        "sweetness_level": "unsweetened",
        "warmth_cn": "温润暖手",
        "warmth_effect": "warming",
        "ingredients_cn": ["春乌龙茶", "净水"],
    },
    "柚花白茶热饮": {
        "sweetness_cn": "清淡花甜",
        "sweetness_level": "light",
        "warmth_cn": "微温柔润",
        "warmth_effect": "neutral",
        "ingredients_cn": ["干柚花", "寿眉白茶"],
    },
    "炭焙麦茶热杯": {
        "sweetness_cn": "无糖焦香",
        "sweetness_level": "unsweetened",
        "warmth_cn": "温热解腻",
        "warmth_effect": "neutral",
        "ingredients_cn": ["焙炒大麦", "净水"],
    },
    "青梅陈皮热饮": {
        "sweetness_cn": "微酸淡甜",
        "sweetness_level": "light",
        "warmth_cn": "温热开胃",
        "warmth_effect": "neutral",
        "ingredients_cn": ["干青梅", "陈皮", "冰糖少许"],
    },
    "姜丝玄米茶": {
        "sweetness_cn": "无糖微辛",
        "sweetness_level": "unsweetened",
        "warmth_cn": "暖身驱湿",
        "warmth_effect": "warming",
        "ingredients_cn": ["炒玄米", "煎茶", "嫩姜丝"],
    },
    "慢焙桂花乌龙": {
        "sweetness_cn": "无糖带花甘",
        "sweetness_level": "unsweetened",
        "warmth_cn": "秋日温热",
        "warmth_effect": "warming",
        "ingredients_cn": ["干桂花", "重焙乌龙"],
    },
    "陈皮熟普热杯": {
        "sweetness_cn": "无糖厚润",
        "sweetness_level": "unsweetened",
        "warmth_cn": "醇厚暖胃",
        "warmth_effect": "warming",
        "ingredients_cn": ["老陈皮", "熟普洱茶"],
    },
    "红枣焙茶": {
        "sweetness_cn": "自然微甜",
        "sweetness_level": "light",
        "warmth_cn": "温热暖手",
        "warmth_effect": "warming",
        "ingredients_cn": ["焙茶", "干红枣片"],
    },
    "炭焙黑豆茶": {
        "sweetness_cn": "无糖豆香",
        "sweetness_level": "unsweetened",
        "warmth_cn": "冬日暖身",
        "warmth_effect": "warming",
        "ingredients_cn": ["现炒黑豆", "热水"],
    },
    "肉桂烤苹果热饮": {
        "sweetness_cn": "适中果甜",
        "sweetness_level": "medium",
        "warmth_cn": "滚热驱寒",
        "warmth_effect": "warming",
        "ingredients_cn": ["烤苹果片", "整根肉桂", "红茶"],
    },
    "重焙茎茶": {
        "sweetness_cn": "无糖焦甜韵",
        "sweetness_level": "unsweetened",
        "warmth_cn": "沉稳温热",
        "warmth_effect": "warming",
        "ingredients_cn": ["慢焙茎茶", "净水"],
    },
    "海盐黄油小饼干铁盒": {
        "aroma_cn": "焦香黄油气",
        "sweetness_cn": "淡甜微咸",
        "sweetness_level": "light",
        "warmth_cn": "常温酥脆",
        "warmth_effect": "neutral",
        "ingredients_cn": ["小麦粉", "发酵黄油", "海盐"],
    },
    "艾草米香酥片盒": {
        "aroma_cn": "清浅艾叶草香",
        "sweetness_cn": "微甜不腻",
        "sweetness_level": "light",
        "warmth_cn": "常温轻脆",
        "warmth_effect": "neutral",
        "ingredients_cn": ["粳米粉", "干艾草粉", "白芝麻"],
    },
    "柠檬皮脆饼铁罐": {
        "aroma_cn": "清新柑橘皮香",
        "sweetness_cn": "淡甜微酸",
        "sweetness_level": "light",
        "warmth_cn": "清爽常温",
        "warmth_effect": "cooling",
        "ingredients_cn": ["小麦粉", "风干柠檬皮", "蔗糖"],
    },
    "白芝麻薄脆饼盒": {
        "aroma_cn": "焙烤白芝麻香",
        "sweetness_cn": "低糖微咸",
        "sweetness_level": "light",
        "warmth_cn": "常温干爽",
        "warmth_effect": "neutral",
        "ingredients_cn": ["白芝麻", "低筋面粉", "植物油"],
    },
    "栗子荞麦曲奇铁盒": {
        "aroma_cn": "烤栗仁与荞麦香",
        "sweetness_cn": "克制微甜",
        "sweetness_level": "light",
        "warmth_cn": "常温温润",
        "warmth_effect": "warming",
        "ingredients_cn": ["荞麦粉", "烤栗仁", "黄油"],
    },
    "桂花核桃酥盒": {
        "aroma_cn": "干桂花与烤核桃香",
        "sweetness_cn": "微甜酥香",
        "sweetness_level": "light",
        "warmth_cn": "常温厚实",
        "warmth_effect": "warming",
        "ingredients_cn": ["核桃仁", "干桂花", "小麦粉"],
    },
    "姜味燕麦饼干铁盒": {
        "aroma_cn": "辛暖姜粉与烤麦香",
        "sweetness_cn": "红糖微甜",
        "sweetness_level": "light",
        "warmth_cn": "辛温暖胃",
        "warmth_effect": "warming",
        "ingredients_cn": ["燕麦片", "老姜粉", "红糖"],
    },
    "黑可可海盐脆片盒": {
        "aroma_cn": "醇苦可可焙香",
        "sweetness_cn": "低糖微苦",
        "sweetness_level": "light",
        "warmth_cn": "常温厚韵",
        "warmth_effect": "neutral",
        "ingredients_cn": ["黑可可粉", "海盐", "全麦粉"],
    },
    "烤时蔬厚蛋三明治": {
        "aroma_cn": "焦香吐司与烤蔬香",
        "sweetness_cn": "无糖咸鲜",
        "sweetness_level": "unsweetened",
        "warmth_cn": "微温现烤",
        "warmth_effect": "warming",
        "ingredients_cn": ["全麦吐司", "厚煎蛋", "烤彩椒", "西葫芦"],
    },
    "菌菇杂粮温热饭团": {
        "aroma_cn": "杂粮米香与炒菌菇香",
        "sweetness_cn": "无糖咸香",
        "sweetness_level": "unsweetened",
        "warmth_cn": "热柜温热",
        "warmth_effect": "warming",
        "ingredients_cn": ["糙米", "香菇", "杏鲍菇", "海苔"],
    },
    "味噌烤豆腐便当": {
        "aroma_cn": "赤味噌炙烤豆香",
        "sweetness_cn": "微咸带酱甜",
        "sweetness_level": "light",
        "warmth_cn": "温热轻食",
        "warmth_effect": "warming",
        "ingredients_cn": ["老豆腐", "赤味噌", "当季青菜", "杂粮饭"],
    },
    "土豆玉米奶油浓汤杯": {
        "aroma_cn": "甜玉米与现磨胡椒香",
        "sweetness_cn": "玉米自然淡甜",
        "sweetness_level": "light",
        "warmth_cn": "滚热暖胃",
        "warmth_effect": "warming",
        "ingredients_cn": ["土豆", "甜玉米", "淡奶油", "黑胡椒"],
    },
}

_BOOK_ORDER_CUES: tuple[str, ...] = ("书", "册", "集", "刊", "诗", "画册", "图鉴", "笔记", "手记", "志", "读物")
_DRINK_ORDER_CUES: tuple[str, ...] = ("茶", "咖啡", "饮", "拿铁", "乌龙", "玄米", "可可", "热杯", "热饮")
_SNACK_ORDER_CUES: tuple[str, ...] = ("饼", "酥", "曲奇", "糕", "点心", "铁盒", "面包", "脆片")
_MEAL_ORDER_CUES: tuple[str, ...] = ("饭团", "三明治", "便当", "浓汤", "简餐", "轻食", "热汤")
_VESSEL_ORDER_CUES: tuple[str, ...] = ("杯", "碗", "壶", "罐", "筒", "陶", "瓷", "器皿")
_FIXTURE_ORDER_CUES: tuple[str, ...] = ("灯", "矮几", "木架", "摆件", "陈设")


def _analyze_public_signals_for_generation(
    clean_ctx: Mapping[str, Any],
    allowed_templates: Sequence[str],
) -> dict[str, Any]:
    """Derive deterministic template affinity & event cues strictly from public signals."""

    allowed_set = set(allowed_templates)
    scores: dict[str, int] = {tpl: 0 for tpl in allowed_templates}
    ordered_book_titles: list[str] = []
    has_book_order = False
    has_warm_drink_order = False
    warm_drink_sold_total = 0
    total_sold = 0

    raw_orders = clean_ctx.get("public_placed_orders_only")
    if isinstance(raw_orders, Sequence) and not isinstance(raw_orders, (str, bytes)):
        for row in raw_orders:
            if not isinstance(row, Mapping):
                continue
            if row.get("shared") is False:
                continue
            tpl = str(row.get("template_id") or "").strip()
            title = _clean_str(row.get("item_title_cn"), max_len=48)
            if tpl in allowed_set:
                scores[tpl] = scores.get(tpl, 0) + 3
            if tpl == "reading_booklet" or (title and any(k in title for k in _BOOK_ORDER_CUES)):
                has_book_order = True
                if "reading_booklet" in allowed_set:
                    scores["reading_booklet"] = scores.get("reading_booklet", 0) + 4
                if title and title not in ordered_book_titles:
                    ordered_book_titles.append(title)
            if tpl == "drink_warm" or (title and any(k in title for k in _DRINK_ORDER_CUES)):
                has_warm_drink_order = True
                if "drink_warm" in allowed_set:
                    scores["drink_warm"] = scores.get("drink_warm", 0) + 4
            if title and any(k in title for k in _SNACK_ORDER_CUES) and "snack_portable" in allowed_set:
                scores["snack_portable"] = scores.get("snack_portable", 0) + 3
            if title and any(k in title for k in _MEAL_ORDER_CUES) and "meal_light" in allowed_set:
                scores["meal_light"] = scores.get("meal_light", 0) + 3
            if title and any(k in title for k in _VESSEL_ORDER_CUES) and "desk_vessel" in allowed_set:
                scores["desk_vessel"] = scores.get("desk_vessel", 0) + 3
            if title and any(k in title for k in _FIXTURE_ORDER_CUES) and "decor_fixture" in allowed_set:
                scores["decor_fixture"] = scores.get("decor_fixture", 0) + 3

    raw_sales = clean_ctx.get("store_sales_counts")
    if isinstance(raw_sales, Mapping):
        for raw_cid, raw_cnt in raw_sales.items():
            if not isinstance(raw_cid, str) or isinstance(raw_cnt, bool) or not isinstance(raw_cnt, int) or raw_cnt <= 0:
                continue
            cnt = int(raw_cnt)
            total_sold += cnt
            cat = ""
            if _storefront is not None:
                parsed_id = _storefront.parse_shop_item_id(raw_cid)
                if parsed_id is not None:
                    cat = str(parsed_id[1]).lower()
            if not cat:
                low_id = raw_cid.lower()
                if any(tok in low_id for tok in (":drink:", "tea", "drink", "coffee", "latte")):
                    cat = "drink"
                elif any(tok in low_id for tok in (":reading:", "book", "zine", "pamphlet")):
                    cat = "reading"
                elif any(tok in low_id for tok in (":food:", "snack", "meal", "cookie", "bread")):
                    cat = "food"
                elif any(tok in low_id for tok in (":furnish:", "lamp", "fixture", "decor")):
                    cat = "furnish"
                elif any(tok in low_id for tok in (":daily:", "vessel", "mug", "cup")):
                    cat = "daily"
            if cat == "drink":
                warm_drink_sold_total += cnt
                if "drink_warm" in allowed_set:
                    scores["drink_warm"] = scores.get("drink_warm", 0) + cnt * 2
            elif cat == "reading":
                if "reading_booklet" in allowed_set:
                    scores["reading_booklet"] = scores.get("reading_booklet", 0) + cnt * 2
            elif cat == "food":
                if "snack_portable" in allowed_set:
                    scores["snack_portable"] = scores.get("snack_portable", 0) + cnt
                if "meal_light" in allowed_set:
                    scores["meal_light"] = scores.get("meal_light", 0) + cnt
            elif cat == "daily":
                if "desk_vessel" in allowed_set:
                    scores["desk_vessel"] = scores.get("desk_vessel", 0) + cnt
            elif cat == "furnish":
                if "decor_fixture" in allowed_set:
                    scores["decor_fixture"] = scores.get("decor_fixture", 0) + cnt

    return {
        "scores": scores,
        "ordered_book_titles": ordered_book_titles[:4],
        "has_book_order": has_book_order,
        "has_warm_drink_order": has_warm_drink_order,
        "warm_drink_sold_total": warm_drink_sold_total,
        "total_sold": total_sold,
    }


def _pick_unused_pool_entry(
    pool: Sequence[tuple[Any, ...]],
    start_idx: int,
    blocked_names: set[str],
) -> Optional[tuple[Any, ...]]:
    if not pool:
        return None
    n = len(pool)
    for step in range(n):
        cand = pool[(start_idx + step) % n]
        if str(cand[0]) not in blocked_names:
            return cand
    return None


def _deterministic_propose_batch(
    clean_ctx: Mapping[str, Any],
    *,
    store_id: str,
    trigger_reason: str,
    now_dt: datetime,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    seed = str(clean_ctx.get("seed") or clean_ctx.get("world_id") or "default")
    theme = str(clean_ctx.get("theme") or "coastal")
    season = str(clean_ctx.get("season") or "spring").lower()
    if season not in _SEASON_DRINK_POOL:
        season = "spring"
    store_tier = str(clean_ctx.get("store_tier") or "").strip().lower()
    if store_tier not in VALID_STORE_TIERS:
        store_tier = STORE_DEFAULT_TIERS.get(store_id.lower(), "neighborhood")
    trigger_epoch = f"{now_dt.year}-{now_dt.month:02d}-{(now_dt.day - 1) // 3}:{trigger_reason}"
    base_key = f"{seed}|{theme}|{store_id}|{season}|{trigger_epoch}"

    allowed = list(clean_ctx.get("allowed_templates") or _default_templates_for_store(store_id))
    allowed = [t for t in allowed if t in _catalog.ITEM_CAPABILITY_TEMPLATES]
    if not allowed:
        allowed = ["drink_warm", "snack_portable"]

    signals = _analyze_public_signals_for_generation(clean_ctx, allowed)
    tpl_scores: dict[str, int] = signals["scores"]
    has_any_signal_score = any(v > 0 for v in tpl_scores.values())

    existing_names = {str(n) for n in (clean_ctx.get("existing_item_names") or ())}
    used_names: set[str] = set(existing_names)
    item_count = 1 + _sha_idx(base_key + ":count", min(3, len(allowed)))  # 1..3 items
    chosen_templates: list[str] = []
    if has_any_signal_score:
        ranked = sorted(
            allowed,
            key=lambda tpl: (-tpl_scores.get(tpl, 0), _sha_idx(base_key + ":tpl_tie:" + tpl, 10000)),
        )
        for tpl in ranked:
            if tpl not in chosen_templates:
                chosen_templates.append(tpl)
            if len(chosen_templates) >= item_count:
                break
    else:
        start_offset = _sha_idx(base_key + ":tpl_start", len(allowed))
        for i in range(item_count):
            tpl = allowed[(start_offset + i) % len(allowed)]
            if tpl not in chosen_templates:
                chosen_templates.append(tpl)

    # Also append remaining allowed templates as fallback candidates if a pool is fully saturated.
    candidate_order = list(chosen_templates) + [t for t in allowed if t not in chosen_templates]

    def _build_item_for_template(tpl: str, idx: int) -> Optional[dict[str, Any]]:
        salt = f"{base_key}:item:{idx}:{tpl}"
        stock_val = 2 + _sha_idx(salt + ":stock", 4)  # 2..5 finite stock
        if tpl == "drink_warm":
            pool = _SEASON_DRINK_POOL[season]
            pick = _pick_unused_pool_entry(pool, _sha_idx(salt, len(pool)), used_names)
            if pick is None:
                return None
            name_cn, tier, aroma, taste, desc = pick
            sens = _ITEM_SENSORY_META.get(name_cn, {})
            row: dict[str, Any] = {
                "template_id": "drink_warm",
                "store_id": store_id,
                "name_cn": name_cn,
                "description_cn": desc,
                "price_tier": tier,
                "stock_initial": stock_val,
                "portions": 1,
                "shelf_life_hours": 12,
                "aroma_cn": aroma,
                "taste_note_cn": taste,
                "season": season,
            }
            for sk in ("sweetness_cn", "sweetness_level", "warmth_cn", "warmth_effect", "ingredients_cn"):
                if sk in sens:
                    row[sk] = copy.deepcopy(sens[sk])
            return row
        if tpl == "snack_portable":
            pool_s = _SEASON_SNACK_POOL[season]
            pick_s = _pick_unused_pool_entry(pool_s, _sha_idx(salt, len(pool_s)), used_names)
            if pick_s is None:
                return None
            name_cn, tier, taste, container_spec = pick_s
            sens = _ITEM_SENSORY_META.get(name_cn, {})
            row = {
                "template_id": "snack_portable",
                "store_id": store_id,
                "name_cn": name_cn,
                "description_cn": f"便携分装的{name_cn}，空盒可留作案头收纳",
                "price_tier": tier,
                "stock_initial": stock_val,
                "portions": 3,
                "shelf_life_hours": 72,
                "taste_note_cn": taste,
                "reusable_container_spec": copy.deepcopy(container_spec),
                "season": season,
            }
            for sk in ("aroma_cn", "sweetness_cn", "sweetness_level", "warmth_cn", "warmth_effect", "ingredients_cn"):
                if sk in sens:
                    row[sk] = copy.deepcopy(sens[sk])
            return row
        if tpl == "meal_light":
            pick_m = _pick_unused_pool_entry(_MEAL_POOL, _sha_idx(salt, len(_MEAL_POOL)), used_names)
            if pick_m is None:
                return None
            name_cn, tier, taste, desc = pick_m
            sens = _ITEM_SENSORY_META.get(name_cn, {})
            row = {
                "template_id": "meal_light",
                "store_id": store_id,
                "name_cn": name_cn,
                "description_cn": desc,
                "price_tier": tier,
                "stock_initial": stock_val,
                "portions": 1,
                "shelf_life_hours": 24,
                "taste_note_cn": taste,
                "season": season,
            }
            for sk in ("aroma_cn", "sweetness_cn", "sweetness_level", "warmth_cn", "warmth_effect", "ingredients_cn"):
                if sk in sens:
                    row[sk] = copy.deepcopy(sens[sk])
            return row
        if tpl == "desk_vessel":
            pick_v = _pick_unused_pool_entry(_VESSEL_POOL, _sha_idx(salt, len(_VESSEL_POOL)), used_names)
            if pick_v is None:
                return None
            name_cn, tier, slots, is_drinkware, mat, desc = pick_v
            return {
                "template_id": "desk_vessel",
                "store_id": store_id,
                "name_cn": name_cn,
                "description_cn": desc,
                "price_tier": tier,
                "stock_initial": stock_val,
                "capacity_slots": slots,
                "drinkware": is_drinkware,
                "material_cn": mat,
                "season": season,
            }
        if tpl == "decor_fixture":
            pick_f = _pick_unused_pool_entry(_FIXTURE_POOL, _sha_idx(salt, len(_FIXTURE_POOL)), used_names)
            if pick_f is None:
                return None
            name_cn, tier, surfs, band, mat, desc = pick_f
            return {
                "template_id": "decor_fixture",
                "store_id": store_id,
                "name_cn": name_cn,
                "description_cn": desc,
                "price_tier": tier,
                "stock_initial": min(stock_val, 3),
                "surfaces": list(surfs),
                "light_band": band,
                "material_cn": mat,
                "season": season,
            }
        if tpl == "reading_booklet":
            pick_b = _pick_unused_pool_entry(_BOOKLET_POOL, _sha_idx(salt, len(_BOOKLET_POOL)), used_names)
            if pick_b is None:
                return None
            name_cn, tier, pages, tags, thesis, excerpt = pick_b
            return {
                "template_id": "reading_booklet",
                "store_id": store_id,
                "name_cn": name_cn,
                "description_cn": f"共{pages}页的小开本主题册子",
                "price_tier": tier,
                "stock_initial": stock_val,
                "pages_count": pages,
                "topic_tags": list(tags),
                "argument_thesis_cn": thesis,
                "sample_excerpt_cn": excerpt,
                "season": season,
            }
        return None

    items: list[dict[str, Any]] = []
    emitted_templates: list[str] = []
    for idx, tpl in enumerate(candidate_order):
        if len(items) >= item_count:
            break
        built = _build_item_for_template(tpl, idx)
        if built is None:
            continue
        bounded = apply_catalog_price_stock_bounds(built, store_tier=store_tier)
        built["category"] = bounded["category"]
        built["price_tier"] = bounded["price_tier"]
        built["price"] = bounded["price"]
        built["stock_initial"] = bounded["stock_initial"]
        used_names.add(str(built["name_cn"]))
        items.append(built)
        emitted_templates.append(tpl)

    events: list[dict[str, Any]] = []
    weather_norm = str(clean_ctx.get("weather") or "clear").strip().lower()
    veto_weathers = getattr(
        _director,
        "VETO_WEATHERS",
        frozenset({"rain", "heavy_rain", "downpour", "storm", "typhoon", "sea_gale", "fog", "coastal_mist"}),
    )
    weather_vetoed = weather_norm in veto_weathers
    has_book_order = bool(signals["has_book_order"])
    ordered_book_titles: list[str] = list(signals["ordered_book_titles"])
    warm_drink_signal = bool(signals["warm_drink_sold_total"] > 0 or signals["has_warm_drink_order"])
    signal_driven_event = has_book_order or warm_drink_signal

    # Emit 0-1 deterministic seasonal venue event (respecting Ch.126 weather veto for open-air events)
    if (signal_driven_event or _sha_idx(base_key + ":emit_event", 2) == 1) and items:
        start_dt = now_dt + timedelta(hours=2)
        end_dt = start_dt + timedelta(hours=4)
        first_item = items[0]
        ok_first, norm_first, _err = _catalog.validate_candidate_item(first_item)
        first_cid = norm_first["catalog_item_id"] if (ok_first and norm_first) else ""

        drink_item = next((it for it in items if it.get("template_id") == "drink_warm"), None)
        drink_cid = ""
        if drink_item is not None:
            ok_dr, norm_dr, _err_dr = _catalog.validate_candidate_item(drink_item)
            if ok_dr and norm_dr:
                drink_cid = str(norm_dr["catalog_item_id"])

        booklet_item = next((it for it in items if it.get("template_id") == "reading_booklet"), None)

        if has_book_order:
            swap_titles: list[str] = []
            for title_cand in (
                ([booklet_item["name_cn"]] if booklet_item is not None else [])
                + ordered_book_titles
                + ["街区风物笔记"]
            ):
                clean_t = _clean_str(title_cand, max_len=48)
                if clean_t and clean_t not in swap_titles:
                    swap_titles.append(clean_t)
                if len(swap_titles) >= 4:
                    break
            events.append(
                {
                    "template_id": "book_swap",
                    "venue_id": store_id,
                    "title_cn": "当季旧书交换台",
                    "swap_titles": swap_titles or ["街区风物笔记"],
                    "start_at": start_dt.isoformat(timespec="seconds"),
                    "end_at": end_dt.isoformat(timespec="seconds"),
                    "season": season,
                }
            )
        elif warm_drink_signal and drink_cid:
            events.append(
                {
                    "template_id": "tea_tasting",
                    "venue_id": store_id,
                    "title_cn": "新茶小杯试饮",
                    "featured_catalog_item_id": drink_cid,
                    "sample_stock": 6,
                    "start_at": start_dt.isoformat(timespec="seconds"),
                    "end_at": end_dt.isoformat(timespec="seconds"),
                    "season": season,
                }
            )
        elif "reading_booklet" in emitted_templates:
            swap_lead = booklet_item["name_cn"] if booklet_item is not None else first_item["name_cn"]
            events.append(
                {
                    "template_id": "book_swap",
                    "venue_id": store_id,
                    "title_cn": "当季旧书交换台",
                    "swap_titles": [swap_lead, "街区风物笔记"],
                    "start_at": start_dt.isoformat(timespec="seconds"),
                    "end_at": end_dt.isoformat(timespec="seconds"),
                    "season": season,
                }
            )
        elif first_item.get("template_id") == "drink_warm" and first_cid:
            events.append(
                {
                    "template_id": "tea_tasting",
                    "venue_id": store_id,
                    "title_cn": "新茶小杯试饮",
                    "featured_catalog_item_id": first_cid,
                    "sample_stock": 6,
                    "start_at": start_dt.isoformat(timespec="seconds"),
                    "end_at": end_dt.isoformat(timespec="seconds"),
                    "season": season,
                }
            )
        elif first_cid and (not weather_vetoed):
            events.append(
                {
                    "template_id": "porch_market",
                    "venue_id": store_id,
                    "title_cn": "檐下小摊上新",
                    "featured_item_ids": [first_cid],
                    "start_at": start_dt.isoformat(timespec="seconds"),
                    "end_at": end_dt.isoformat(timespec="seconds"),
                    "season": season,
                }
            )

    return items, events


def _filter_events_with_director(
    events: Sequence[Any],
    *,
    is_quiet_day: bool,
    weather_veto_active: bool,
    max_events: int,
) -> tuple[list[Any], list[dict[str, Any]]]:
    kept: list[Any] = []
    vetoed: list[dict[str, Any]] = []
    for ev in events:
        if not isinstance(ev, Mapping):
            kept.append(ev)
            continue
        tpl_id = str(ev.get("template_id") or "").strip()
        tpl_spec = _catalog.EVENT_TEMPLATES.get(tpl_id)
        if is_quiet_day:
            vetoed.append({"template_id": tpl_id, "reason_code": "CALM_GATE_QUIET_DAY"})
            continue
        is_open_air = bool(
            ev.get("open_air")
            or ev.get("weather_sensitive")
            or (isinstance(tpl_spec, Mapping) and (tpl_spec.get("open_air") or tpl_spec.get("weather_sensitive")))
        )
        if weather_veto_active and is_open_air:
            vetoed.append({"template_id": tpl_id, "reason_code": "WEATHER_VETO_OUTDOOR"})
            continue
        if len(kept) >= max_events:
            vetoed.append({"template_id": tpl_id, "reason_code": "DAILY_EVENTS_CAP_REACHED"})
            continue
        kept.append(ev)
    return kept, vetoed


def _sanitize_proposal_chalk_and_amber(
    raw_proposal: Any,
    *,
    weather: str,
) -> tuple[Optional[dict[str, Any]], Optional[dict[str, Any]]]:
    """Strip any piggyback ``<chalk>...</chalk>`` tail safely before JSON parsing."""

    extracted_chalk: Optional[dict[str, Any]] = None
    parse_target = raw_proposal
    if isinstance(raw_proposal, str) and _director is not None:
        ext = _director.extract_and_strip_chalk_tag(raw_proposal, weather=weather)
        parse_target = ext["clean_reply_text"]
        if ext.get("has_chalk_tag"):
            extracted_chalk = dict(ext["sieved"])
    parsed = _parse_proposal_output(parse_target)
    if parsed is None:
        return None, extracted_chalk
    if extracted_chalk is None and _director is not None:
        for ckey in ("chalk_line", "chalk_cn", "chalk"):
            cand_chalk = parsed.get(ckey)
            if isinstance(cand_chalk, str) and cand_chalk.strip():
                extracted_chalk = _director.sieve_chalk_text(cand_chalk, weather=weather)
                break
    return parsed, extracted_chalk


def _parse_proposal_output(raw_output: Any) -> Optional[dict[str, Any]]:
    if isinstance(raw_output, Mapping):
        return dict(raw_output)
    if isinstance(raw_output, str):
        text = raw_output.strip()
        if not text:
            return None
        try:
            parsed = json.loads(text)
        except ValueError:
            return None
        return dict(parsed) if isinstance(parsed, Mapping) else None
    return None


def _compute_deterministic_batch_fingerprint_zero_write(
    *,
    clean_ctx: Mapping[str, Any],
    existing_op: Mapping[str, Any],
    explicit_existing_names: bool,
    store_id: str,
    trigger_reason: str,
    source_kind: str,
    now_dt: datetime,
    now_was_explicit: bool,
) -> Optional[str]:
    """Recompute register_catalog_batch payload_hash zero-write to verify idempotent replay vs conflict."""

    pre_op_ctx = copy.deepcopy(dict(clean_ctx))
    if not explicit_existing_names:
        created_names = {
            str(row.get("name_cn") or "")
            for row in (existing_op.get("registered_items") or ())
            if isinstance(row, Mapping) and row.get("name_cn")
        }
        if created_names:
            pre_op_ctx["existing_item_names"] = [
                n for n in (pre_op_ctx.get("existing_item_names") or ()) if str(n) not in created_names
            ]

    eff_dt = now_dt
    if not now_was_explicit:
        prev_dt = _catalog._parse_iso(existing_op.get("updated_at"))
        if prev_dt is not None:
            prev_epoch = f"{prev_dt.year}-{prev_dt.month:02d}-{(prev_dt.day - 1) // 3}:{trigger_reason}"
            cur_epoch = f"{now_dt.year}-{now_dt.month:02d}-{(now_dt.day - 1) // 3}:{trigger_reason}"
            if prev_epoch == cur_epoch:
                eff_dt = prev_dt

    cand_items, cand_events = _deterministic_propose_batch(
        pre_op_ctx,
        store_id=store_id,
        trigger_reason=trigger_reason,
        now_dt=eff_dt,
    )
    valid_items: list[dict[str, Any]] = []
    for raw_item in cand_items:
        ok_it, norm_it, _err = _catalog.validate_candidate_item(raw_item, allowed_store_ids=(store_id,))
        if ok_it and norm_it is not None:
            valid_items.append(norm_it)
    valid_events: list[dict[str, Any]] = []
    for raw_ev in cand_events:
        ok_ev, norm_ev, _err = _catalog.validate_candidate_event(raw_ev, allowed_venue_ids=(store_id,))
        if ok_ev and norm_ev is not None:
            valid_events.append(norm_ev)
    if not valid_items and not valid_events:
        return None

    clean_source = _catalog._clean_text(source_kind, max_len=48) or "deterministic_seed"
    clean_trigger = _catalog._clean_text(trigger_reason, max_len=64) or "SCHEDULED_RESTOCK"
    return _catalog._tx.payload_fingerprint(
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


def generate_world_content_batch(
    day_root: Path | str,
    *,
    store_id: str,
    trigger_reason: str = "SEASON_SHIFT",
    world_context: Optional[Mapping[str, Any]] = None,
    llm_proposal_fn: Optional[Callable[[dict[str, Any]], Any]] = None,
    budget: Optional[Any] = None,
    est_tokens: int = DEFAULT_EST_TOKENS,
    force_cooldown_bypass: bool = False,
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
    generation_mode: Optional[str] = None,
) -> dict[str, Any]:
    """Generate and register a store-scoped world content batch (offline or budgeted LLM)."""

    now_dt, now_str = _catalog._format_now(now_iso)
    clean_store_id = str(store_id or "").strip()
    if not clean_store_id or not _catalog._SAFE_ID_RE.fullmatch(clean_store_id):
        return {
            "ok": False,
            "status": "rejected",
            "reason_code": "INVALID_STORE_ID",
            "store_id": clean_store_id,
            "llm_calls": 0,
            "registered_items": [],
            "registered_events": [],
            "rejected_candidates": [],
        }

    if generation_mode is not None:
        if not isinstance(generation_mode, str) or generation_mode not in ("offline", "llm"):
            return {
                "ok": False,
                "status": "rejected",
                "reason_code": "INVALID_GENERATION_MODE",
                "store_id": clean_store_id,
                "llm_calls": 0,
                "registered_items": [],
                "registered_events": [],
                "rejected_candidates": [],
            }
    if generation_mode == "offline":
        effective_llm_fn: Optional[Callable[[dict[str, Any]], Any]] = None
        use_llm_mode = False
    elif generation_mode == "llm":
        effective_llm_fn = llm_proposal_fn
        use_llm_mode = True
    else:
        effective_llm_fn = llm_proposal_fn
        use_llm_mode = llm_proposal_fn is not None

    # 1. Anti-spoil guard MUST run BEFORE cooldown, budget reservation, or callback!
    if world_context is not None:
        clean_ctx = anti_spoil_guard(world_context)
    else:
        clean_ctx = {}

    public_defaults = _build_public_world_context_zero_write(
        day_root, store_id=clean_store_id, now_dt=now_dt
    )
    merged_ctx = dict(public_defaults)
    merged_ctx.update(clean_ctx)
    merged_ctx["store_id"] = clean_store_id
    if not merged_ctx.get("allowed_templates"):
        merged_ctx["allowed_templates"] = _default_templates_for_store(
            clean_store_id, str(merged_ctx.get("store_name") or "")
        )
    clean_ctx = anti_spoil_guard(merged_ctx)

    # 2. Zero-write idempotency pre-check so duplicate retries never burn budget,
    #    while reusing an operation_key with a different payload returns 409 OPERATION_KEY_CONFLICT.
    clean_op_key = str(operation_key).strip() if operation_key else ""
    if clean_op_key:
        existing_op = _catalog._check_committed_operation_zero_write(day_root, clean_op_key)
        if existing_op is not None:
            expected_source = (
                "llm_scoped_generation" if use_llm_mode else "deterministic_generation"
            )
            expected_trigger = _catalog._clean_text(trigger_reason, max_len=64) or "SCHEDULED_RESTOCK"
            recorded_source = str(existing_op.get("source_kind") or "")
            recorded_trigger = str(existing_op.get("trigger_reason") or "")
            recorded_stores: set[str] = set()
            for row in existing_op.get("registered_items") or ():
                if isinstance(row, Mapping) and row.get("store_id"):
                    recorded_stores.add(str(row["store_id"]))
            for ev in existing_op.get("registered_events") or ():
                if isinstance(ev, Mapping) and ev.get("venue_id"):
                    recorded_stores.add(str(ev["venue_id"]))
            if existing_op.get("store_id"):
                recorded_stores.add(str(existing_op["store_id"]))

            conflict = False
            if recorded_source and recorded_source != expected_source:
                conflict = True
            elif recorded_trigger and recorded_trigger != expected_trigger:
                conflict = True
            elif recorded_stores and clean_store_id not in recorded_stores:
                conflict = True
            elif not use_llm_mode:
                stored_hash = str(existing_op.get("payload_hash") or "")
                if stored_hash:
                    cand_fp = _compute_deterministic_batch_fingerprint_zero_write(
                        clean_ctx=clean_ctx,
                        existing_op=existing_op,
                        explicit_existing_names=bool(
                            isinstance(world_context, Mapping) and "existing_item_names" in world_context
                        ),
                        store_id=clean_store_id,
                        trigger_reason=trigger_reason,
                        source_kind=expected_source,
                        now_dt=now_dt,
                        now_was_explicit=now_iso is not None,
                    )
                    if cand_fp and cand_fp != stored_hash:
                        conflict = True
            else:
                if isinstance(world_context, Mapping) and world_context.get("season"):
                    req_season = str(world_context.get("season") or "").strip().lower()
                    recorded_seasons = {
                        str(row.get("season") or "").strip().lower()
                        for row in (existing_op.get("registered_items") or ())
                        if isinstance(row, Mapping) and row.get("season")
                    }
                    if req_season and recorded_seasons and req_season not in recorded_seasons:
                        conflict = True

            if conflict:
                return {
                    "ok": False,
                    "status": "rejected",
                    "status_code": 409,
                    "reason_code": "OPERATION_KEY_CONFLICT",
                    "detail": f"operation_key {clean_op_key!r} already committed with a different payload",
                    "operation_key": clean_op_key,
                    "store_id": clean_store_id,
                    "llm_calls": 0,
                    "registered_items": [],
                    "registered_events": [],
                    "rejected_candidates": [],
                }

            replay = copy.deepcopy(existing_op)
            replay["ok"] = True
            replay["status"] = "already_applied"
            replay["idempotent_replay"] = True
            replay["llm_calls"] = 0
            return replay

    # 3. Per-store cooldown check (zero-write; backward clock elapsed_s < 0 also stays blocked!)
    snap = _catalog.read_dynamic_catalog_zero_write(day_root, store_id=clean_store_id)
    if snap.get("barrier_fail_closed") and snap.get("reason_code") == "UNSAFE_SYMLINK":
        raise _catalog.WorldCatalogError("UNSAFE_SYMLINK", "catalog path contains symlink")

    cooldowns = snap.get("store_cooldowns") or {}
    if not force_cooldown_bypass and clean_store_id in cooldowns:
        last_dt = _catalog._parse_iso(cooldowns[clean_store_id])
        if last_dt is not None:
            elapsed_s = (now_dt - last_dt).total_seconds()
            if elapsed_s < (MIN_GENERATION_COOLDOWN_HOURS * 3600):
                return {
                    "ok": False,
                    "status": "cooldown_active",
                    "reason_code": "GENERATION_COOLDOWN_ACTIVE",
                    "store_id": clean_store_id,
                    "last_generated_at": cooldowns[clean_store_id],
                    "cooldown_hours": MIN_GENERATION_COOLDOWN_HOURS,
                    "llm_calls": 0,
                    "registered_items": [],
                    "registered_events": [],
                    "rejected_candidates": [],
                }

    # 3B. Zero-write WorldDirector check (Ch. 104/124/125/126): smoke_knob, calm gate,
    #     weather veto, and daily light-ink budget cap.
    calm_status = read_calm_gate_for_world_generation_zero_write(day_root, now_iso=now_str)
    director_snap: dict[str, Any] = {}
    if _director is not None:
        try:
            director_snap = _director.read_daily_world_sheet_zero_write(day_root, now_iso=now_str)
        except Exception:
            director_snap = {}

    director_exists = bool(director_snap.get("state_exists") or calm_status.get("exists"))
    smoke_knob = str(director_snap.get("smoke_knob") or "offline_zero")
    calm_gate = director_snap.get("calm_gate") if isinstance(director_snap.get("calm_gate"), Mapping) else {}
    director_veto = (
        director_snap.get("weather_veto") if isinstance(director_snap.get("weather_veto"), Mapping) else {}
    )
    director_budget = (
        director_snap.get("daily_budget") if isinstance(director_snap.get("daily_budget"), Mapping) else {}
    )
    director_sheet = (
        director_snap.get("daily_sheet") if isinstance(director_snap.get("daily_sheet"), Mapping) else {}
    )
    is_quiet_day = bool(
        (calm_status.get("exists") and calm_status.get("is_quiet_day"))
        or (director_exists and calm_gate.get("is_quiet_day"))
    )
    eff_weather = str(
        clean_ctx.get("weather") or director_sheet.get("weather") or "clear"
    ).strip().lower()
    veto_weathers = getattr(
        _director,
        "VETO_WEATHERS",
        frozenset({"rain", "heavy_rain", "downpour", "storm", "typhoon", "sea_gale", "fog", "coastal_mist"}),
    )
    weather_veto_active = bool(
        (eff_weather in veto_weathers) or (director_exists and director_veto.get("active"))
    )
    max_daily_events = int(
        director_budget.get("daily_events_cap")
        or getattr(_director, "MAX_DAILY_EVENTS", 2)
    )
    light_ink_remaining = int(
        director_budget.get(
            "light_ink_remaining",
            getattr(_director, "MAX_DAILY_LIGHT_INK_CALLS", 5),
        )
    )
    director_routed_offline = False
    director_route_reason: Optional[str] = None

    if is_quiet_day and str(trigger_reason or "").strip().upper() in _UNSOLICITED_CURIO_TRIGGER_REASONS:
        return {
            "ok": True,
            "status": "suppressed",
            "suppressed": True,
            "suppression_reason": "calm_quiet",
            "reason_code": "CALM_GATE_QUIET_DAY",
            "store_id": clean_store_id,
            "trigger_reason": str(trigger_reason),
            "mode": "suppressed",
            "generation_mode": "offline",
            "zero_write": True,
            "llm_calls": 0,
            "registered_items": [],
            "registered_events": [],
            "rejected_candidates": [],
            "clean_context": clean_ctx,
            "director_meta": {
                "state_exists": director_exists,
                "smoke_knob": smoke_knob,
                "is_quiet_day": True,
                "suppression_reason": "calm_quiet",
                "weather_veto_active": weather_veto_active,
                "light_ink_remaining": light_ink_remaining,
                "routed_offline": True,
                "route_reason": "CALM_GATE_QUIET_DAY",
                "vetoed_events": [],
            },
        }

    if use_llm_mode and director_exists:
        if smoke_knob == "offline_zero":
            use_llm_mode = False
            effective_llm_fn = None
            director_routed_offline = True
            director_route_reason = "SMOKE_KNOB_OFFLINE_ZERO"
        elif smoke_knob == "light_ink" and light_ink_remaining <= 0:
            use_llm_mode = False
            effective_llm_fn = None
            director_routed_offline = True
            director_route_reason = "DAILY_LIGHT_INK_CAP_REACHED"

    # 4A. Deterministic offline mode (llm_calls == 0)
    resolved_store_tier = str(clean_ctx.get("store_tier") or "").strip().lower()
    if resolved_store_tier not in VALID_STORE_TIERS:
        resolved_store_tier = resolve_store_tier_zero_write(day_root, clean_store_id)

    if not use_llm_mode:
        proposed_items, proposed_events = _deterministic_propose_batch(
            clean_ctx,
            store_id=clean_store_id,
            trigger_reason=trigger_reason,
            now_dt=now_dt,
        )
        filtered_events, vetoed_events = _filter_events_with_director(
            proposed_events,
            is_quiet_day=is_quiet_day,
            weather_veto_active=weather_veto_active,
            max_events=max_daily_events,
        )
        reg = _catalog.register_catalog_batch(
            day_root,
            items=proposed_items,
            events=filtered_events,
            source_kind="deterministic_generation",
            trigger_reason=trigger_reason,
            operation_key=operation_key,
            now_iso=now_str,
            allowed_store_ids=(clean_store_id,),
            allowed_venue_ids=(clean_store_id,),
            cooldown_store_id=None if force_cooldown_bypass else clean_store_id,
            min_cooldown_seconds=0 if force_cooldown_bypass else (MIN_GENERATION_COOLDOWN_HOURS * 3600),
            store_tier=resolved_store_tier,
        )
        reg["mode"] = "deterministic"
        reg["generation_mode"] = "offline"
        reg["store_id"] = clean_store_id
        reg["llm_calls"] = 0
        reg["clean_context"] = clean_ctx
        reg["director_meta"] = {
            "state_exists": director_exists,
            "smoke_knob": smoke_knob,
            "is_quiet_day": is_quiet_day,
            "suppression_reason": "calm_quiet" if is_quiet_day else None,
            "weather_veto_active": weather_veto_active,
            "light_ink_remaining": light_ink_remaining,
            "routed_offline": director_routed_offline,
            "route_reason": director_route_reason,
            "vetoed_events": vetoed_events,
        }
        if is_quiet_day:
            reg["events_suppressed"] = True
            reg["suppression_reason"] = "calm_quiet"
        return reg

    # 4B. Scoped budgeted proposal mode
    auto_adapter_mod: Optional[Any] = None
    if effective_llm_fn is None:
        try:
            from components.world.scripts import world_content_llm_adapter as _llm_adapter
        except ImportError:  # pragma: no cover
            import world_content_llm_adapter as _llm_adapter  # type: ignore[no-redef]
        auto_adapter_mod = _llm_adapter
        effective_llm_fn = _llm_adapter.build_live_world_content_llm_proposal_fn()
        if budget is None:
            resolved_paths = _instance_paths.resolve_instance_paths(day_root)
            budget = _llm_adapter.open_content_request_budget(resolved_paths.life_state_root)

    reservation: Optional[dict[str, Any]] = None
    if budget is not None:
        try:
            reservation = budget.reserve(
                REQUEST_KIND_CONTENT,
                est_tokens=int(est_tokens),
                now=now_dt,
            )
        except Exception as exc:
            if not _is_request_budget_error(exc):
                raise
            return {
                "ok": False,
                "status": "budget_refused",
                "reason_code": str(getattr(exc, "reason_code", "") or "REQUEST_BUDGET_REFUSED"),
                "detail": str(getattr(exc, "detail", "") or str(exc)),
                "store_id": clean_store_id,
                "mode": "llm_scoped",
                "generation_mode": "llm",
                "llm_calls": 0,
                "registered_items": [],
                "registered_events": [],
                "rejected_candidates": [],
            }

    try:
        raw_proposal = effective_llm_fn(copy.deepcopy(clean_ctx))
    except Exception as exc:
        if reservation is not None:
            try:
                setattr(exc, "budget_reservation", reservation)
            except Exception:
                pass
            if auto_adapter_mod is not None:
                meta_exc = dict(getattr(effective_llm_fn, "last_metadata", None) or {})
                usage_exc = dict(meta_exc.get("usage") or {})
                if usage_exc:
                    try:
                        auto_adapter_mod.record_actual_usage_in_request_budget(
                            budget,
                            reservation,
                            usage_exc,
                            model_name=str(meta_exc.get("model_name") or ""),
                            provider=str(meta_exc.get("provider") or ""),
                        )
                    except Exception:
                        pass
        raise
    if auto_adapter_mod is not None and reservation is not None:
        meta_ok = dict(getattr(effective_llm_fn, "last_metadata", None) or {})
        usage_ok = dict(meta_ok.get("usage") or {})
        if usage_ok:
            try:
                auto_adapter_mod.record_actual_usage_in_request_budget(
                    budget,
                    reservation,
                    usage_ok,
                    model_name=str(meta_ok.get("model_name") or ""),
                    provider=str(meta_ok.get("provider") or ""),
                )
            except Exception:
                pass
    parsed, extracted_chalk = _sanitize_proposal_chalk_and_amber(
        raw_proposal, weather=eff_weather
    )
    if parsed is None:
        return {
            "ok": False,
            "status": "invalid_proposal",
            "reason_code": "INVALID_PROPOSAL_FORMAT",
            "store_id": clean_store_id,
            "mode": "llm_scoped",
            "generation_mode": "llm",
            "llm_calls": 1,
            "budget_reservation": reservation,
            "registered_items": [],
            "registered_events": [],
            "rejected_candidates": [],
        }

    raw_items = parsed.get("items") if isinstance(parsed.get("items"), Sequence) and not isinstance(parsed.get("items"), (str, bytes)) else []
    raw_events = parsed.get("events") if isinstance(parsed.get("events"), Sequence) and not isinstance(parsed.get("events"), (str, bytes)) else []

    store_tier = resolved_store_tier
    if isinstance(world_context, Mapping):
        requested_tier = str(world_context.get("store_tier") or "").strip().lower()
        if requested_tier in VALID_STORE_TIERS:
            store_tier = requested_tier

    # Catalog rejects any key outside its template contract (notably ``price_jpy``), so the
    # bounded price/stock are copied onto only the catalog-allowed keys.
    _BOUNDED_COPY_KEYS = (
        "category",
        "price_tier",
        "price",
        "stock",
        "initial_stock",
        "stock_initial",
    )
    scoped_items: list[dict[str, Any]] = []
    first_locked_price: Optional[int] = None
    for row in raw_items:
        if isinstance(row, Mapping):
            copy_row = dict(row)
            if "store_id" not in copy_row or copy_row.get("store_id") is None:
                copy_row["store_id"] = clean_store_id
            # Strip any piggyback <chalk> tag accidentally placed in item description.
            for desc_key in ("description_cn", "description"):
                if isinstance(copy_row.get(desc_key), str) and "<chalk>" in copy_row[desc_key] and _director is not None:
                    ext_d = _director.extract_and_strip_chalk_tag(copy_row[desc_key], weather=eff_weather)
                    copy_row[desc_key] = ext_d["clean_reply_text"] or copy_row.get("name_cn") or "在售小物"
                    if extracted_chalk is None and ext_d.get("has_chalk_tag"):
                        extracted_chalk = dict(ext_d["sieved"])
            # Sanitize optional Birth-Amber inscription (<= 80 chars, emoji-stripped, veg-checked).
            if "amber_inscription" in copy_row and copy_row["amber_inscription"] is not None:
                raw_amb = copy_row["amber_inscription"]
                if isinstance(raw_amb, str):
                    clean_amb = _strip_emojis_and_ctrl(raw_amb)[: _catalog.MAX_AMBER_CHARS]
                    if not clean_amb or _catalog._contains_meat_or_seafood(clean_amb):
                        copy_row.pop("amber_inscription", None)
                    else:
                        copy_row["amber_inscription"] = clean_amb
                else:
                    copy_row.pop("amber_inscription", None)
            bounded = apply_catalog_price_stock_bounds(copy_row, store_tier=store_tier)
            for key in _BOUNDED_COPY_KEYS:
                copy_row[key] = bounded[key]
            if first_locked_price is None and isinstance(copy_row.get("price"), int):
                first_locked_price = int(copy_row["price"])
            # ``price_jpy``, ``custom_price`` and ``stock_remaining`` must never bypass catalog bounds.
            copy_row.pop("price_jpy", None)
            copy_row.pop("custom_price", None)
            copy_row.pop("stock_remaining", None)
            scoped_items.append(copy_row)
        else:
            scoped_items.append(row)  # type: ignore[arg-type]

    if extracted_chalk is not None and _director is not None and first_locked_price is not None:
        raw_chalk_src = extracted_chalk.get("text_cn") if extracted_chalk.get("accepted") else ""
        if isinstance(raw_proposal, str):
            ext_final = _director.extract_and_strip_chalk_tag(
                raw_proposal,
                locked_price_jpy=first_locked_price,
                weather=eff_weather,
            )
            if ext_final.get("has_chalk_tag"):
                extracted_chalk = dict(ext_final["sieved"])
        elif raw_chalk_src:
            extracted_chalk = _director.sieve_chalk_text(
                str(raw_chalk_src),
                locked_price_jpy=first_locked_price,
                weather=eff_weather,
            )

    scoped_events: list[dict[str, Any]] = []
    for ev in raw_events:
        if isinstance(ev, Mapping):
            copy_ev = dict(ev)
            if "venue_id" not in copy_ev and "store_id" not in copy_ev:
                copy_ev["venue_id"] = clean_store_id
            scoped_events.append(copy_ev)
        else:
            scoped_events.append(ev)  # type: ignore[arg-type]

    filtered_scoped_events, vetoed_events = _filter_events_with_director(
        scoped_events,
        is_quiet_day=is_quiet_day,
        weather_veto_active=weather_veto_active,
        max_events=max_daily_events,
    )

    reg = _catalog.register_catalog_batch(
        day_root,
        items=scoped_items,
        events=filtered_scoped_events,
        source_kind="llm_scoped_generation",
        trigger_reason=trigger_reason,
        operation_key=operation_key,
        now_iso=now_str,
        allowed_store_ids=(clean_store_id,),
        allowed_venue_ids=(clean_store_id,),
        cooldown_store_id=None if force_cooldown_bypass else clean_store_id,
        min_cooldown_seconds=0 if force_cooldown_bypass else (MIN_GENERATION_COOLDOWN_HOURS * 3600),
        store_tier=store_tier,
    )
    if director_exists and smoke_knob == "light_ink" and _director is not None:
        try:
            slot_res = _director.consume_light_ink_slot(
                day_root,
                slot_kind="auto",
                now_iso=now_str,
            )
            if isinstance(slot_res, Mapping) and "light_ink_remaining" in slot_res:
                light_ink_remaining = int(slot_res["light_ink_remaining"])
        except Exception:
            pass
    reg["mode"] = "llm_scoped"
    reg["generation_mode"] = "llm"
    reg["store_id"] = clean_store_id
    reg["llm_calls"] = 1
    reg["clean_context"] = clean_ctx
    reg["director_meta"] = {
        "state_exists": director_exists,
        "smoke_knob": smoke_knob,
        "is_quiet_day": is_quiet_day,
        "suppression_reason": "calm_quiet" if is_quiet_day else None,
        "weather_veto_active": weather_veto_active,
        "light_ink_remaining": light_ink_remaining,
        "routed_offline": False,
        "route_reason": None,
        "vetoed_events": vetoed_events,
    }
    if is_quiet_day:
        reg["events_suppressed"] = True
        reg["suppression_reason"] = "calm_quiet"
    if extracted_chalk is not None:
        reg["extracted_chalk"] = extracted_chalk
    if reservation is not None:
        reg["budget_reservation"] = reservation
    return reg


# ---------------------------------------------------------------------------
# Section 21 #2/#4: public storefront signals, refresh window & catalog bounds
# ---------------------------------------------------------------------------

_STORE_TIER_PRICE_FACTOR: dict[str, float] = {
    "corner": 0.82,
    "neighborhood": 1.0,
    "campus": 0.9,
    "artisan": 1.18,
    "boutique": 1.35,
}

_STORE_TIER_STOCK_FACTOR: dict[str, float] = {
    "corner": 1.0,
    "neighborhood": 1.0,
    "campus": 1.25,
    "artisan": 0.8,
    "boutique": 0.7,
}

_CATEGORY_PRICE_FALLBACK_JPY: dict[str, tuple[int, int]] = {
    "drink": (110, 760),
    "food": (150, 1080),
    "ingredient": (120, 1280),
    "reading": (220, 1680),
    "daily": (150, 1580),
    "furnish": (780, 4800),
}

_CATEGORY_STOCK_BOUNDS: dict[str, tuple[int, int]] = {
    "drink": (2, 6),
    "food": (2, 7),
    "ingredient": (4, 12),
    "reading": (2, 8),
    "daily": (2, 6),
    "furnish": (1, 3),
}

_MAX_BOUNDED_STOCK = 24
_PRICE_FLOOR_JPY = 10
_PRICE_CEILING_JPY = 50_000
_CATALOG_STATE_RELPATH = ("world", "dynamic_content_catalog.json")

_TEMPLATE_TO_CATEGORY: dict[str, str] = {
    "drink_warm": "drink",
    "meal_light": "food",
    "snack_portable": "food",
    "desk_vessel": "daily",
    "decor_fixture": "furnish",
    "reading_booklet": "reading",
}

_ITEM_KIND_TO_CATEGORY: dict[str, str] = {
    "drink": "drink",
    "food": "food",
    "prepared_food": "food",
    "ingredient": "ingredient",
    "reading": "reading",
    "paper": "reading",
    "book": "reading",
    "daily": "daily",
    "vessel": "daily",
    "furnish": "furnish",
    "fixture": "furnish",
}


def _bounded_int(value: Any) -> Optional[int]:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return int(value)


def _resolve_item_category(item: Mapping[str, Any]) -> str:
    explicit = str(item.get("category") or "").strip().lower()
    if explicit in _CATEGORY_PRICE_FALLBACK_JPY:
        return explicit
    template_id = str(item.get("template_id") or "").strip().lower()
    if template_id in _TEMPLATE_TO_CATEGORY:
        return _TEMPLATE_TO_CATEGORY[template_id]
    item_kind = str(item.get("item_kind") or "").strip().lower()
    return _ITEM_KIND_TO_CATEGORY.get(item_kind, "daily")


def _resolve_price_tier(item: Mapping[str, Any]) -> str:
    tiers = getattr(_storefront, "PRICE_TIERS", ("budget", "standard", "hearty"))
    tier = str(item.get("price_tier") or "standard").strip().lower()
    return tier if tier in tiers else "standard"


def _price_bounds_jpy(category: str, tier: str, store_tier: str) -> tuple[int, int]:
    ranges = getattr(_storefront, "TIER_PRICE_RANGES_JPY", {}) or {}
    base = ranges.get((category, tier)) or ranges.get((category, "standard"))
    if base is None:
        low, high = _CATEGORY_PRICE_FALLBACK_JPY.get(category, (150, 900))
        scale = {"budget": 0.6, "standard": 1.0, "hearty": 1.6}.get(tier, 1.0)
        low, high = int(round(low * scale)), int(round(high * scale))
    else:
        low, high = int(base[0]), int(base[1])
    factor = _STORE_TIER_PRICE_FACTOR.get(store_tier, 1.0)
    low = max(_PRICE_FLOOR_JPY, int(round(low * factor)))
    high = min(_PRICE_CEILING_JPY, max(low + 1, int(round(high * factor))))
    return low, high


def _stock_bounds(category: str, store_tier: str) -> tuple[int, int]:
    low, high = _CATEGORY_STOCK_BOUNDS.get(category, (2, 6))
    factor = _STORE_TIER_STOCK_FACTOR.get(store_tier, 1.0)
    low = max(1, int(round(low * factor)))
    high = max(low, min(_MAX_BOUNDED_STOCK, int(round(high * factor))))
    return low, high


def apply_catalog_price_stock_bounds(
    item: Mapping[str, Any],
    *,
    store_tier: str = "neighborhood",
) -> dict[str, Any]:
    """Deterministically clamp an LLM-proposed item's price and initial stock.

    The caller only supplies ``name_cn`` / recipe ingredients / ``aroma_cn`` /
    ``taste_note_cn``; category, tier, price and stock always derive from
    deterministic rule-based bounds. Never mutates ``item``.
    """

    source = item if isinstance(item, Mapping) else {}
    clean_tier = str(store_tier or "neighborhood").strip().lower()
    if clean_tier not in VALID_STORE_TIERS:
        clean_tier = "neighborhood"
    category = _resolve_item_category(source)
    price_tier = _resolve_price_tier(source)

    low_price, high_price = _price_bounds_jpy(category, price_tier, clean_tier)
    proposed_price = _bounded_int(source.get("price_jpy"))
    if proposed_price is None:
        proposed_price = _bounded_int(source.get("custom_price"))
    if proposed_price is None:
        proposed_price = _bounded_int(source.get("price"))
    if proposed_price is None:
        name = str(source.get("name_cn") or source.get("name") or "")
        material = f"{name}|{category}|{price_tier}|{clean_tier}"
        proposed_price = low_price + _sha_idx(material, high_price - low_price + 1)
    bounded_price = max(low_price, min(high_price, proposed_price))

    low_stock, high_stock = _stock_bounds(category, clean_tier)
    proposed_stock = _bounded_int(source.get("initial_stock"))
    if proposed_stock is None:
        proposed_stock = _bounded_int(source.get("stock_initial"))
    if proposed_stock is None:
        proposed_stock = _bounded_int(source.get("stock"))
    if proposed_stock is None:
        name = str(source.get("name_cn") or source.get("name") or "")
        material = f"stock|{name}|{category}|{clean_tier}"
        proposed_stock = low_stock + _sha_idx(material, high_stock - low_stock + 1)
    bounded_stock = max(low_stock, min(high_stock, proposed_stock))

    out = copy.deepcopy(dict(source))
    out["category"] = category
    out["price_tier"] = price_tier
    out["price"] = bounded_price
    out["price_jpy"] = bounded_price
    out["stock"] = bounded_stock
    out["initial_stock"] = bounded_stock
    out["stock_initial"] = bounded_stock
    return out


def _public_world_roots_zero_write(day_root: Path | str) -> list[Path]:
    try:
        paths = _instance_paths.resolve_instance_paths(day_root)
        canonical_root = paths.day_root
        world_home = paths.world_home
    except Exception:
        canonical_root = Path(str(day_root)).expanduser()
        world_home = canonical_root
    roots: list[Path] = []
    for candidate in (
        canonical_root,
        world_home,
        canonical_root / "one-day",
        canonical_root / "one-day" / "world-home",
        canonical_root / "world-home",
    ):
        if candidate not in roots:
            roots.append(candidate)
    return roots


def _read_store_state_zero_write(
    roots: Sequence[Path],
    filename: str,
) -> Optional[dict[str, Any]]:
    for root in roots:
        try:
            if root.is_symlink():
                continue
        except OSError:
            continue
        for rel_dir in (("world",), ("state",), ("world", "state"), ("data", "world")):
            parent = root.joinpath(*rel_dir)
            try:
                if parent.is_symlink():
                    continue
            except OSError:
                continue
            doc = _read_json_zero_write(parent / filename)
            if isinstance(doc, dict):
                return doc
    return None


def _iter_commitment_rows_zero_write(state: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    raw = state.get("commitments")
    rows: list[Mapping[str, Any]] = []
    if isinstance(raw, Mapping):
        for key in sorted(raw.keys()):
            row = raw[key]
            if isinstance(row, Mapping):
                copy_row = dict(row)
                copy_row.setdefault("commitment_id", str(key))
                rows.append(copy_row)
    elif isinstance(raw, Sequence) and not isinstance(raw, (str, bytes)):
        for row in raw:
            if isinstance(row, Mapping):
                rows.append(dict(row))
    return rows


def _clean_store_key(value: Any) -> str:
    return _clean_str(value, max_len=64).strip().lower()


def _build_public_order_row(
    row: Mapping[str, Any],
    *,
    store_id: str,
    store_key: str,
) -> Optional[dict[str, Any]]:
    if row.get("shared") is False:
        return None
    kind = str(row.get("kind") or row.get("commitment_kind") or "").strip().upper()
    if kind and kind != "BOOK_OR_ITEM_RESERVATION":
        return None
    venue = str(row.get("venue_id") or row.get("store_id") or "").strip()
    if store_key and _clean_store_key(venue) != store_key:
        return None
    order_id = _clean_str(row.get("commitment_id") or row.get("order_id"), max_len=96)
    if not order_id:
        return None
    resolved_store = store_id or _clean_str(venue, max_len=64)
    clean: dict[str, Any] = {
        "order_id": order_id,
        "commitment_id": order_id,
        "store_id": resolved_store,
        "venue_id": _clean_str(venue, max_len=64, default=resolved_store),
        "item_title_cn": _clean_str(
            row.get("item_title_cn") or row.get("title_cn") or row.get("item_name_cn"),
            max_len=80,
        ),
        "status": _clean_str(row.get("state") or row.get("status"), max_len=40),
    }
    raw_tpl = row.get("template_id")
    if not raw_tpl and isinstance(row.get("catalog_item_spec"), Mapping):
        raw_tpl = row["catalog_item_spec"].get("template_id")
    template_id = _clean_str(raw_tpl, max_len=48)
    if template_id and template_id in _catalog.ITEM_CAPABILITY_TEMPLATES:
        clean["template_id"] = template_id
    due_at = _clean_str(row.get("arrival_due_at") or row.get("due_at"), max_len=40)
    if due_at:
        clean["due_at"] = due_at
    return {k: v for k, v in clean.items() if v not in ("", None)}


def _count_store_sales_zero_write(
    economy_state: Optional[Mapping[str, Any]],
    store_item_ids: set[str],
    catalog_items: Sequence[Mapping[str, Any]] = (),
) -> dict[str, int]:
    counts: dict[str, int] = {}
    if not store_item_ids:
        # A store with no items must never inherit other stores' DEBIT transactions.
        return counts

    econ_counts: dict[str, int] = {}
    if isinstance(economy_state, Mapping):
        raw_txs = economy_state.get("transactions")
        if not (isinstance(raw_txs, Sequence) and not isinstance(raw_txs, (str, bytes))):
            raw_txs = economy_state.get("ledger")
        if isinstance(raw_txs, Sequence) and not isinstance(raw_txs, (str, bytes)):
            for tx in raw_txs:
                if not isinstance(tx, Mapping):
                    continue
                direction = str(tx.get("direction") or tx.get("kind") or "").upper()
                if direction != "DEBIT":
                    continue
                item_id = _clean_str(
                    tx.get("catalog_item_id") or tx.get("item_id"),
                    max_len=96,
                )
                if not item_id or item_id not in store_item_ids:
                    continue
                econ_counts[item_id] = econ_counts.get(item_id, 0) + 1

    catalog_counts: dict[str, int] = {}
    for row in catalog_items or ():
        if not isinstance(row, Mapping):
            continue
        item_id = _clean_str(row.get("catalog_item_id"), max_len=96)
        if not item_id or item_id not in store_item_ids:
            continue
        raw_sold = row.get("total_sold")
        if isinstance(raw_sold, int) and not isinstance(raw_sold, bool) and raw_sold > 0:
            catalog_counts[item_id] = max(catalog_counts.get(item_id, 0), int(raw_sold))

    for item_id in sorted(store_item_ids):
        merged = max(econ_counts.get(item_id, 0), catalog_counts.get(item_id, 0))
        if merged > 0:
            counts[item_id] = merged
    return counts


def collect_public_store_signals_zero_write(
    day_root: Path | str,
    store_id: str,
) -> dict[str, Any]:
    """Collect public placed orders & per-item sales counts for one store, zero-write.

    Only existing regular non-symlink JSON state is inspected (commitments,
    storefront economy ledger, dynamic catalog). Chat transcripts, diaries,
    ``everyday_desires``, ``private_note`` and any ``shared: false`` wish are
    never read; everything returned is washed through ``anti_spoil_guard``.
    """

    clean_store_id = _clean_str(store_id, max_len=64)
    store_key = _clean_store_key(clean_store_id)
    roots = _public_world_roots_zero_write(day_root)

    try:
        paths = _instance_paths.resolve_instance_paths(day_root)
        canonical_root = paths.day_root
        economy_path_hint: Optional[Path] = paths.economy_state_json
    except Exception:
        canonical_root = Path(str(day_root)).expanduser()
        economy_path_hint = None

    catalog_snap: dict[str, Any] = {}
    try:
        catalog_snap = _catalog.read_dynamic_catalog_zero_write(
            day_root, store_id=clean_store_id or None, include_out_of_stock=True
        )
    except Exception:
        catalog_snap = {}

    barrier: Mapping[str, Any] = {}
    try:
        barrier = _catalog._forget.load_unified_forget_barrier_readonly(canonical_root)
    except Exception:
        barrier = {}

    if catalog_snap.get("barrier_fail_closed") or barrier.get("fail_closed"):
        return {
            "ok": True,
            "zero_write": True,
            "store_id": clean_store_id,
            "public_placed_orders_only": [],
            "store_sales_counts": {},
            "barrier_fail_closed": True,
            "source": "barrier_fail_closed",
            "llm_calls": 0,
        }

    commitments_state = _read_store_state_zero_write(roots, "npc_commitments_state.json")
    economy_state = _read_store_state_zero_write(roots, "world_property_economy.json")
    if economy_state is None and economy_path_hint is not None:
        try:
            if not economy_path_hint.parent.is_symlink():
                economy_state = _read_json_zero_write(economy_path_hint)
        except OSError:
            economy_state = None

    catalog_items = [
        row
        for row in (catalog_snap.get("items") or ())
        if isinstance(row, Mapping)
    ]
    store_item_ids = {
        str(row.get("catalog_item_id") or "").strip()
        for row in catalog_items
        if str(row.get("catalog_item_id") or "").strip()
    }

    public_orders: list[dict[str, Any]] = []
    if isinstance(commitments_state, Mapping):
        for row in _iter_commitment_rows_zero_write(commitments_state):
            if barrier and _catalog._is_blocked_by_barrier(row, "commitment_id", barrier):
                continue
            built = _build_public_order_row(
                row, store_id=clean_store_id, store_key=store_key
            )
            if built is not None:
                public_orders.append(built)

    sales_counts = _count_store_sales_zero_write(
        economy_state,
        store_item_ids,
        catalog_items=catalog_items,
    )

    source = "absent"
    if commitments_state is not None or economy_state is not None or catalog_snap.get("exists"):
        source = "present"

    try:
        # The collected public-signal payload is washed through the same
        # whitelist guard: any smuggled private key raises and nothing passes.
        guarded = anti_spoil_guard(
            {
                "store_id": clean_store_id,
                "public_placed_orders_only": public_orders,
                "store_sales_counts": sales_counts,
            }
        )
    except AntiSpoilViolationError:
        return {
            "ok": True,
            "zero_write": True,
            "store_id": clean_store_id,
            "public_placed_orders_only": [],
            "store_sales_counts": {},
            "source": "sanitized_reject",
            "llm_calls": 0,
        }

    return {
        "ok": True,
        "zero_write": True,
        "store_id": clean_store_id,
        "public_placed_orders_only": list(guarded.get("public_placed_orders_only") or []),
        "store_sales_counts": dict(guarded.get("store_sales_counts") or {}),
        "source": source,
        "llm_calls": 0,
    }


def _parse_iso_datetime(raw: Any) -> Optional[datetime]:
    if not isinstance(raw, str) or not raw.strip():
        return None
    text = raw.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=DEFAULT_TZ)
    return dt


def is_refresh_window_due_zero_write(
    day_root: Path | str,
    store_id: str,
    now_iso: Optional[str] = None,
    *,
    interval_hours: int = 24,
) -> bool:
    """Zero-write check whether ``store_id`` may refresh its storefront content.

    Returns ``False`` when no storefront world state exists at all (prevents
    cold-start idle spin). With a storefront state file present, ``True`` means
    the stored generation timestamp is missing or at least ``interval_hours`` old.
    """

    clean_store_id = str(store_id or "").strip()
    if not clean_store_id:
        return False
    try:
        snap = _catalog.read_dynamic_catalog_zero_write(
            day_root, store_id=clean_store_id, include_out_of_stock=True
        )
    except Exception:
        return False
    if not snap.get("exists") or snap.get("barrier_fail_closed"):
        return False

    calm_status = read_calm_gate_for_world_generation_zero_write(day_root, now_iso=now_iso)
    if calm_status.get("barrier_fail_closed") or (
        calm_status.get("exists") and calm_status.get("is_quiet_day")
    ):
        return False

    now_dt = _parse_iso_datetime(now_iso) or datetime.now(timezone.utc)
    cooldowns = snap.get("store_cooldowns") or {}
    last_dt = _parse_iso_datetime(cooldowns.get(clean_store_id)) if isinstance(cooldowns, Mapping) else None
    if last_dt is None:
        last_dt = _parse_iso_datetime(snap.get("updated_at"))
    if last_dt is None:
        return True

    interval = max(1, int(interval_hours))
    elapsed_hours = (now_dt - last_dt).total_seconds() / 3600.0
    return elapsed_hours >= interval


__all__ = [
    "AntiSpoilViolationError",
    "DEFAULT_EST_TOKENS",
    "FORBIDDEN_PRIVATE_SPOIL_KEYS",
    "MIN_GENERATION_COOLDOWN_HOURS",
    "PUBLIC_WORLD_CONTEXT_WHITELIST",
    "REQUEST_KIND_CONTENT",
    "STORE_DEFAULT_TIERS",
    "VALID_STORE_TIERS",
    "anti_spoil_guard",
    "apply_catalog_price_stock_bounds",
    "collect_public_store_signals_zero_write",
    "generate_world_content_batch",
    "is_refresh_window_due_zero_write",
    "read_calm_gate_for_world_generation_zero_write",
    "resolve_store_tier_zero_write",
]
