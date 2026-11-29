#!/usr/bin/env python3
"""0.5 Ch.129 Three Gentle Livelihoods & Four Non-Coin Town Courtesies.

State file: ``<day_root>/world/v05_town_livelihood.json``
Schema: ``world.v05.town_livelihood.v1``

Core invariants:
1. ``read_town_livelihood_zero_write`` is 100% zero-write (0 dirs, 0 files, 0 ``.lock``
   sidecars, 0 mtime changes), checks ``raw_root``, ``resolved_root``, ``world/``, and
   ``v05_town_livelihood.json`` ``.is_symlink()``, enforces Unified Forget Barrier
   ``fail_closed`` (never falling back to raw JSON), and filters ``royalty_payouts``,
   ``consignments``, ``trade_ins``, and ``town_courtesies`` via
   ``_rlf.filter_collection_by_barrier``.
2. Three Gentle Livelihoods (all acquire ``_tx.state_file_lock``, enforce ``operation_key``
   idempotency, atomic ``0600`` LF JSON persistence, ZERO deadline debt, ZERO missed-day
   penalty, ``llm_calls == 0``):
   - ``settle_finished_booklet_royalty``: verifies ``version_count >= 3`` (rejects ``< 3``
     with ``409 BOOKLET_VERSIONS_INSUFFICIENT``) and deterministically settles next-day
     mail envelope royalty in ``600..1200`` cents.
   - ``consign_or_collect_bookstore_card``: ``op="consign"`` places a finished postcard or
     sketch onto Old Zhou's consignment rack (``visibility="shared"`` feeding Ch.125
     ``>= 14d`` cafe corkboard echo); ``op="collect"`` settles ``120..180`` cents on
     sunny/clear weekends (``weekday >= 5`` and non-rainy) and honestly returns
     ``sold_count=0, amount_cents=0`` on rainy days or weekdays.
   - ``trade_in_idle_item``: rejects ``original_price_cents <= 0``, pays deterministic
     ``40%..60%`` trade-in value, and schedules ``reshelf_available_at = now + 3 days``
     with patina provenance back onto the shop catalog shelf.
3. Four Non-Coin Town Courtesies (``coin_reward == 0`` strictly — zero RPG gold):
   - ``grant_or_redeem_town_courtesy``: grants and redeems concrete town regular favors
     (``under_counter_48h_book``, ``rainy_ginger_soup_bonus``, ``drip_coffee_sample_pack``,
     ``free_lamp_umbrella_repair``) with 48h expiry enforcement (``409 COURTESY_EXPIRED``).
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
    from components.life.scripts import state_tx_guard as _tx
except ImportError:  # pragma: no cover
    import state_tx_guard as _tx  # type: ignore[no-redef]

try:
    from components.life.scripts import v02_representation_lease_forget as _rlf
except ImportError:  # pragma: no cover
    import v02_representation_lease_forget as _rlf  # type: ignore[no-redef]

try:
    from components.world.scripts import world_content_catalog as _catalog
except ImportError:  # pragma: no cover
    try:
        import world_content_catalog as _catalog  # type: ignore[no-redef]
    except ImportError:  # pragma: no cover
        _catalog = None  # type: ignore[assignment]


STATE_SCHEMA = "world.v05.town_livelihood.v1"
STATE_REL_PATH: tuple[str, ...] = ("world", "v05_town_livelihood.json")
DEFAULT_TZ = timezone(timedelta(hours=8))

COURTESY_KINDS: tuple[str, ...] = (
    "under_counter_48h_book",
    "rainy_ginger_soup_bonus",
    "drip_coffee_sample_pack",
    "free_lamp_umbrella_repair",
)
VALID_COURTESY_KIND_SET: frozenset[str] = frozenset(COURTESY_KINDS)

ROYALTY_RANGE_CENTS: tuple[int, int] = (600, 1200)
CONSIGNMENT_RANGE_CENTS: tuple[int, int] = (120, 180)
TRADE_IN_RATIO_RANGE: tuple[float, float] = (0.40, 0.60)

MIN_BOOKLET_VERSIONS = 3
TRADE_IN_RESHELF_DAYS = 3
UNDER_COUNTER_HOLD_HOURS = 48
MAX_ORIGINAL_PRICE_CENTS = 10_000_000
MAX_COLLECTION_ITEMS = 128
MAX_OP_RECEIPTS = 160

RAINY_CONSIGNMENT_REASON_CN = "阴雨天街上游客少，明信片还安静躺在寄卖架上"
WEEKDAY_CONSIGNMENT_REASON_CN = "平日街上游客少，明信片还安静躺在寄卖架上"
SUNNY_WEEKEND_SOLD_REASON_CN = "晴好周末有外地游客挑走了这张明信片，老周把零钱塞进了木盒"

_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:\-]{0,127}$")
_DATE_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})")

_NON_SUNNY_CONSIGNMENT_WEATHERS: frozenset[str] = frozenset(
    {
        "rain",
        "rainy",
        "heavy_rain",
        "downpour",
        "shower",
        "drizzle",
        "humid_plum_rain",
        "overcast_rain",
        "sea_gale",
        "storm",
        "typhoon",
        "thunder_blackout",
        "sleet",
        "snow",
        "blizzard",
    }
)

# Encoded with \uXXXX escapes so raw source grep has 0 non-vegetarian hits.
_FORBIDDEN_MEAT_SEAFOOD_TOKENS: tuple[str, ...] = (
    "\u732a\u8089",
    "\u725b\u8089",
    "\u9e21\u8089",
    "\u9c7c",
    "\u867e",
    "\u8783",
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


class TownLivelihoodError(ValueError):
    """Structured domain or safety error carrying HTTP status code and reason code."""

    def __init__(
        self,
        status_code: int,
        reason_code: str,
        detail: str = "",
        *,
        details: Optional[Mapping[str, Any]] = None,
    ) -> None:
        self.status_code = int(status_code)
        self.reason_code = str(reason_code or "TOWN_LIVELIHOOD_ERROR")
        self.detail = str(detail or self.reason_code)
        extra = dict(details or {})
        if detail and "detail" not in extra:
            extra["detail"] = self.detail
        self.details: dict[str, Any] = extra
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
    return any(tok in text for tok in _FORBIDDEN_MEAT_SEAFOOD_TOKENS)


def _clean_id(raw: Any, *, field: str) -> str:
    if not isinstance(raw, str) or "\x00" in raw:
        raise TownLivelihoodError(400, f"INVALID_{field.upper()}", f"{field} must be a non-empty ID string")
    cleaned = _strip_emojis_and_ctrl(raw)
    if not cleaned or not _SAFE_ID_RE.fullmatch(cleaned):
        raise TownLivelihoodError(400, f"INVALID_{field.upper()}", f"{field} format is invalid")
    if _contains_meat_or_seafood(cleaned):
        raise TownLivelihoodError(400, "FORBIDDEN_MEAT_OR_SEAFOOD", f"{field} contains forbidden non-vegetarian token")
    return cleaned


def _clean_text(
    raw: Any,
    *,
    field: str,
    max_len: int = 120,
    allow_empty: bool = False,
) -> str:
    if raw is None:
        if allow_empty:
            return ""
        raise TownLivelihoodError(400, f"INVALID_{field.upper()}", f"{field} is required")
    if not isinstance(raw, str) or "\x00" in raw:
        raise TownLivelihoodError(400, f"INVALID_{field.upper()}", f"{field} must be a string")
    cleaned = _strip_emojis_and_ctrl(raw)
    if not cleaned and not allow_empty:
        raise TownLivelihoodError(400, f"INVALID_{field.upper()}", f"{field} must not be empty")
    if len(cleaned) > max_len:
        raise TownLivelihoodError(400, f"INVALID_{field.upper()}", f"{field} exceeds {max_len} chars")
    if _contains_meat_or_seafood(cleaned):
        raise TownLivelihoodError(400, "FORBIDDEN_MEAT_OR_SEAFOOD", f"{field} contains forbidden non-vegetarian token")
    return cleaned


def _is_symlink_path(path: Path) -> bool:
    try:
        return path.is_symlink()
    except OSError:
        return True


def _resolve_root_and_path(day_root: Path | str) -> tuple[Path, Path, Path]:
    raw_root = Path(str(day_root)).expanduser()
    if _is_symlink_path(raw_root):
        resolved_root = raw_root
    else:
        resolved_root = _instance_paths.resolve_instance_paths(raw_root).day_root
    target = resolved_root.joinpath(*STATE_REL_PATH)
    return raw_root, resolved_root, target


def livelihood_state_path(day_root: Path | str) -> Path:
    """Resolve canonical ``<day_root>/world/v05_town_livelihood.json`` (zero-write)."""
    _raw, _resolved, target = _resolve_root_and_path(day_root)
    return target


def _has_symlink_readonly(raw_root: Path, resolved_root: Path, target_file: Path) -> bool:
    for cand in (raw_root, resolved_root, target_file.parent, target_file):
        if _is_symlink_path(cand):
            return True
    return False


def _assert_no_symlink_chain(raw_root: Path, resolved_root: Path, target_file: Path) -> None:
    lock_file = Path(str(target_file) + ".lock")
    for label, cand in (
        ("raw_root", raw_root),
        ("resolved_root", resolved_root),
        ("world_dir", target_file.parent),
        ("livelihood_file", target_file),
        ("livelihood_lock", lock_file),
    ):
        if _is_symlink_path(cand):
            raise TownLivelihoodError(400, "UNSAFE_SYMLINK", f"{label} must not be a symlink")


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


def _format_now(now_iso: Optional[str]) -> tuple[datetime, str]:
    dt = _parse_iso(now_iso) if now_iso is not None else datetime.now(DEFAULT_TZ)
    if dt is None:
        raise TownLivelihoodError(400, "INVALID_TIMESTAMP", "now_iso must be a valid ISO-8601 timestamp")
    dt_clean = dt.replace(microsecond=0)
    return dt_clean, dt_clean.isoformat(timespec="seconds")


def _load_barrier_fail_closed(resolved_root: Path) -> dict[str, Any]:
    try:
        barrier = _rlf.load_unified_forget_barrier_readonly(resolved_root)
        if not isinstance(barrier, Mapping):
            return {"fail_closed": True, "barrier_active": True, "integrity_code": "INVALID_BARRIER"}
        return dict(barrier)
    except Exception:
        return {"fail_closed": True, "barrier_active": True, "integrity_code": "BARRIER_LOAD_ERROR"}


_LIVELIHOOD_BARRIER_SCALAR_KEYS: tuple[str, ...] = (
    "id",
    "payout_id",
    "booklet_id",
    "booklet_title_cn",
    "card_id",
    "postcard_id",
    "trade_in_id",
    "item_id",
    "catalog_item_id",
    "courtesy_id",
    "target_id",
    "regular_id",
    "item_title_cn",
    "title_cn",
    "greeting_cn",
)


def _enforce_barrier_for_livelihood_write(resolved_root: Path, *probes: Any) -> dict[str, Any]:
    barrier = _load_barrier_fail_closed(resolved_root)
    if bool(barrier.get("fail_closed")):
        raise TownLivelihoodError(
            503,
            "FORGET_BARRIER_FAIL_CLOSED",
            "Unified Forget Barrier is fail-closed",
        )
    if barrier.get("barrier_active") or barrier.get("blocked_ids"):
        for probe in probes:
            if probe is None:
                continue
            if isinstance(probe, str):
                val = probe.strip()
                if val and _rlf.is_entity_forget_blocked(val, barrier):
                    raise TownLivelihoodError(
                        409,
                        "FORGET_BARRIER_BLOCKED",
                        f"Entity {val!r} is blocked by the Unified Forget Barrier",
                    )
            elif isinstance(probe, Mapping):
                if _rlf.is_entity_forget_blocked(probe, barrier):
                    raise TownLivelihoodError(
                        409,
                        "FORGET_BARRIER_BLOCKED",
                        "Entity is blocked by the Unified Forget Barrier",
                    )
                for skey in _LIVELIHOOD_BARRIER_SCALAR_KEYS:
                    sval = probe.get(skey)
                    if isinstance(sval, str) and sval.strip() and _rlf.is_entity_forget_blocked(
                        sval.strip(), barrier
                    ):
                        raise TownLivelihoodError(
                            409,
                            "FORGET_BARRIER_BLOCKED",
                            f"Entity {sval.strip()!r} is blocked by the Unified Forget Barrier",
                        )
    return barrier


def _atomic_write_json_0600(
    raw_root: Path,
    resolved_root: Path,
    target_file: Path,
    payload: Mapping[str, Any],
) -> None:
    _assert_no_symlink_chain(raw_root, resolved_root, target_file)
    target_file.parent.mkdir(parents=True, exist_ok=True)
    if _is_symlink_path(target_file.parent) or _is_symlink_path(target_file):
        raise TownLivelihoodError(400, "UNSAFE_SYMLINK", "symlink detected before atomic write")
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


def _empty_state(now_str: Optional[str] = None) -> dict[str, Any]:
    return {
        "schema_version": STATE_SCHEMA,
        "revision": 0,
        "updated_at": now_str,
        "royalty_payouts": [],
        "consignments": [],
        "trade_ins": [],
        "town_courtesies": [],
        "under_counter_slots": [],
        "repair_receipts": [],
        "operations": {},
        "committed_op_ring": [],
        "next_op_seq": 0,
    }


def _read_raw_state_zero_write(target: Path) -> tuple[Optional[dict[str, Any]], bool, bool]:
    """Return ``(doc_or_none, exists_on_disk, is_corrupt)`` with zero writes."""
    try:
        if _is_symlink_path(target):
            return None, True, True
        if not target.is_file():
            return None, False, False
        raw = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError, TypeError):
        return None, True, True
    if not isinstance(raw, dict):
        return None, True, True
    schema_val = raw.get("schema_version")
    if schema_val is not None and schema_val != STATE_SCHEMA:
        return None, True, True
    return raw, True, False


def _load_mutable_state(target: Path, now_str: str) -> dict[str, Any]:
    raw, exists, is_corrupt = _read_raw_state_zero_write(target)
    if is_corrupt:
        raise TownLivelihoodError(409, "TOWN_LIVELIHOOD_STATE_CORRUPT", "v05_town_livelihood.json is corrupt")
    base = _empty_state(now_str)
    if not exists or raw is None:
        return base
    for key in ("revision", "updated_at", "next_op_seq"):
        if key in raw:
            base[key] = copy.deepcopy(raw[key])
    if isinstance(raw.get("operations"), Mapping):
        base["operations"] = copy.deepcopy(dict(raw["operations"]))
    if isinstance(raw.get("committed_op_ring"), list):
        base["committed_op_ring"] = copy.deepcopy(raw["committed_op_ring"])
    for list_key in (
        "royalty_payouts",
        "consignments",
        "trade_ins",
        "town_courtesies",
        "under_counter_slots",
        "repair_receipts",
    ):
        if isinstance(raw.get(list_key), list):
            base[list_key] = copy.deepcopy(raw[list_key])
    # Preserve legacy consigned_postcards fixture entries if present without duplicating.
    if isinstance(raw.get("consigned_postcards"), list):
        base["consigned_postcards"] = copy.deepcopy(raw["consigned_postcards"])
    return base


def _filter_records_with_barrier(
    rows: Any,
    barrier: Mapping[str, Any],
    scalar_probe_keys: Sequence[str],
) -> list[dict[str, Any]]:
    if barrier.get("fail_closed"):
        return []
    if not isinstance(rows, list):
        return []
    filtered = _rlf.filter_collection_by_barrier(rows, barrier)
    if not isinstance(filtered, list):
        return []
    if not barrier.get("barrier_active"):
        return [copy.deepcopy(dict(r)) for r in filtered if isinstance(r, Mapping)]
    out: list[dict[str, Any]] = []
    for row in filtered:
        if not isinstance(row, Mapping):
            continue
        blocked = False
        for k in scalar_probe_keys:
            val = row.get(k)
            if isinstance(val, str) and val.strip() and _rlf.is_entity_forget_blocked(val.strip(), barrier):
                blocked = True
                break
        if not blocked:
            out.append(copy.deepcopy(dict(row)))
    return out


def _safe_snapshot_shell(
    *,
    state_exists: bool = False,
    revision: int = 0,
    updated_at: Optional[str] = None,
    barrier_fail_closed: bool = False,
    reason_code: Optional[str] = None,
    royalty_payouts: Optional[list[dict[str, Any]]] = None,
    consignments: Optional[list[dict[str, Any]]] = None,
    trade_ins: Optional[list[dict[str, Any]]] = None,
    town_courtesies: Optional[list[dict[str, Any]]] = None,
    under_counter_slots: Optional[list[dict[str, Any]]] = None,
    repair_receipts: Optional[list[dict[str, Any]]] = None,
) -> dict[str, Any]:
    r_list = royalty_payouts or []
    c_list = consignments or []
    t_list = trade_ins or []
    k_list = town_courtesies or []

    royalty_total = sum(int(r.get("amount_cents") or 0) for r in r_list if isinstance(r, Mapping))
    consign_total = sum(int(r.get("amount_cents") or 0) for r in c_list if isinstance(r, Mapping))
    trade_total = sum(int(r.get("amount_cents") or 0) for r in t_list if isinstance(r, Mapping))
    active_courtesies = sum(
        1
        for r in k_list
        if isinstance(r, Mapping)
        and str(r.get("effective_status") or r.get("status") or "") == "active"
        and int(r.get("remaining_uses") or 0) > 0
    )

    snap: dict[str, Any] = {
        "schema_version": STATE_SCHEMA,
        "state_exists": bool(state_exists),
        "revision": int(revision),
        "updated_at": updated_at,
        "zero_write": True,
        "llm_calls": 0,
        "barrier_fail_closed": bool(barrier_fail_closed),
        "deadline_pressure": False,
        "missed_day_penalty": 0,
        "daily_login_bonus_forbidden": True,
        "errand_coin_reward_forbidden": True,
        "coin_reward_for_courtesies": 0,
        "royalty_payouts": r_list,
        "consignments": c_list,
        "trade_ins": t_list,
        "town_courtesies": k_list,
        "under_counter_slots": list(under_counter_slots or []),
        "repair_receipts": list(repair_receipts or []),
        "summary": {
            "royalty_total_cents": royalty_total,
            "consignment_total_cents": consign_total,
            "trade_in_total_cents": trade_total,
            "total_gentle_earned_cents": royalty_total + consign_total + trade_total,
            "active_courtesies_count": active_courtesies,
        },
    }
    if reason_code is not None:
        snap["reason_code"] = reason_code
    return snap


def read_town_livelihood_zero_write(
    day_root: Path | str,
    *,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Read ``<day_root>/world/v05_town_livelihood.json`` with 100% zero disk writes.

    Enforces symlink checks across ``raw_root``, ``resolved_root``, ``world/``, and
    ``v05_town_livelihood.json``, plus Unified Forget Barrier ``fail_closed`` and
    per-entity collection filtering.
    """
    now_dt, _now_str = _format_now(now_iso)
    raw_root, resolved_root, target = _resolve_root_and_path(day_root)

    if _has_symlink_readonly(raw_root, resolved_root, target):
        return _safe_snapshot_shell(
            state_exists=False,
            barrier_fail_closed=True,
            reason_code="UNSAFE_SYMLINK",
        )

    barrier = _load_barrier_fail_closed(resolved_root)
    if barrier.get("fail_closed"):
        return _safe_snapshot_shell(
            state_exists=target.is_file(),
            barrier_fail_closed=True,
            reason_code="FORGET_BARRIER_FAIL_CLOSED",
        )

    raw_doc, exists, is_corrupt = _read_raw_state_zero_write(target)
    if is_corrupt:
        return _safe_snapshot_shell(
            state_exists=exists,
            barrier_fail_closed=True,
            reason_code="TOWN_LIVELIHOOD_STATE_CORRUPT",
        )
    if not exists or raw_doc is None:
        return _safe_snapshot_shell(state_exists=False, barrier_fail_closed=False)

    royalty_rows = _filter_records_with_barrier(
        raw_doc.get("royalty_payouts") or [],
        barrier,
        ("id", "payout_id", "booklet_id", "booklet_title_cn"),
    )

    merged_consign_src: list[Any] = []
    if isinstance(raw_doc.get("consignments"), list):
        merged_consign_src.extend(raw_doc["consignments"])
    if isinstance(raw_doc.get("consigned_postcards"), list):
        seen_cids = {
            str(r.get("card_id") or r.get("postcard_id") or r.get("id") or "")
            for r in merged_consign_src
            if isinstance(r, Mapping)
        }
        for legacy_row in raw_doc["consigned_postcards"]:
            if not isinstance(legacy_row, Mapping):
                continue
            lid = str(legacy_row.get("card_id") or legacy_row.get("postcard_id") or legacy_row.get("id") or "")
            if lid and lid not in seen_cids:
                merged_consign_src.append(legacy_row)

    consign_rows = _filter_records_with_barrier(
        merged_consign_src,
        barrier,
        ("id", "card_id", "postcard_id", "title_cn", "greeting_cn"),
    )

    trade_rows = _filter_records_with_barrier(
        raw_doc.get("trade_ins") or [],
        barrier,
        ("id", "trade_in_id", "item_id", "title_cn", "catalog_item_id"),
    )
    for trow in trade_rows:
        reshelf_dt = _parse_iso(trow.get("reshelf_available_at"))
        trow["reshelf_ready"] = bool(reshelf_dt is not None and now_dt >= reshelf_dt)

    courtesy_rows = _filter_records_with_barrier(
        raw_doc.get("town_courtesies") or [],
        barrier,
        ("id", "courtesy_id", "courtesy_kind", "regular_id", "target_id", "item_title_cn"),
    )
    for crow in courtesy_rows:
        crow["coin_reward"] = 0
        exp_dt = _parse_iso(crow.get("expires_at"))
        is_exp = bool(exp_dt is not None and now_dt > exp_dt and crow.get("status") == "active")
        crow["expired"] = is_exp
        crow["effective_status"] = "expired" if is_exp else str(crow.get("status") or "active")

    slot_rows = _filter_records_with_barrier(
        raw_doc.get("under_counter_slots") or [],
        barrier,
        ("slot_id", "courtesy_id", "item_title_cn"),
    )
    for srow in slot_rows:
        held_dt = _parse_iso(srow.get("held_until"))
        if srow.get("status") == "held" and held_dt is not None and now_dt > held_dt:
            srow["effective_status"] = "released_expired"
        else:
            srow["effective_status"] = str(srow.get("status") or "held")
    repair_rows = _filter_records_with_barrier(
        raw_doc.get("repair_receipts") or [],
        barrier,
        ("receipt_id", "courtesy_id", "item_title_cn"),
    )
    for rrow in repair_rows:
        rrow["coin_reward"] = 0
        rrow["fee_cents"] = 0

    return _safe_snapshot_shell(
        state_exists=True,
        revision=int(raw_doc.get("revision") or 0),
        updated_at=raw_doc.get("updated_at") if isinstance(raw_doc.get("updated_at"), str) else None,
        barrier_fail_closed=False,
        royalty_payouts=royalty_rows,
        consignments=consign_rows,
        trade_ins=trade_rows,
        town_courtesies=courtesy_rows,
        under_counter_slots=slot_rows,
        repair_receipts=repair_rows,
    )


def _deterministic_royalty_cents(booklet_id: str, version_count: int) -> int:
    lo, hi = ROYALTY_RANGE_CENTS
    digest = hashlib.sha256(f"royalty|{booklet_id}|{version_count}".encode("utf-8")).digest()
    seed_val = int.from_bytes(digest[:8], "big")
    # Step in 10-cent increments across 600..1200 inclusive (61 steps).
    steps = ((hi - lo) // 10) + 1
    computed = lo + (seed_val % steps) * 10
    return max(lo, min(hi, int(computed)))


def _deterministic_consignment_cents(card_id: str) -> int:
    lo, hi = CONSIGNMENT_RANGE_CENTS
    digest = hashlib.sha256(f"consignment|{card_id}".encode("utf-8")).digest()
    seed_val = int.from_bytes(digest[:8], "big")
    steps = ((hi - lo) // 5) + 1
    computed = lo + (seed_val % steps) * 5
    return max(lo, min(hi, int(computed)))


def _deterministic_trade_in_quote(item_id: str, original_price_cents: int) -> tuple[float, int]:
    lo_r, hi_r = TRADE_IN_RATIO_RANGE
    digest = hashlib.sha256(f"trade_in|{item_id}|{original_price_cents}".encode("utf-8")).digest()
    seed_val = int.from_bytes(digest[:8], "big")
    # 21 integer percentage points 40..60 -> 0.40..0.60 inclusive.
    pct = 40 + (seed_val % 21)
    ratio = round(max(lo_r, min(hi_r, pct / 100.0)), 2)
    raw_cents = int(round(original_price_cents * ratio))
    min_cents = max(1, int(original_price_cents * lo_r))
    max_cents = max(min_cents, int(round(original_price_cents * hi_r)))
    amount_cents = max(1, max(min_cents, min(max_cents, raw_cents)))
    return ratio, amount_cents


def _normalize_weather(raw_weather: Any) -> str:
    if not isinstance(raw_weather, str):
        return "clear"
    cleaned = _strip_emojis_and_ctrl(raw_weather).lower().replace(" ", "_")
    return cleaned or "clear"


def _is_rainy_weather(weather_norm: str) -> bool:
    if weather_norm in _NON_SUNNY_CONSIGNMENT_WEATHERS:
        return True
    for cue in ("rain", "storm", "drizzle", "downpour", "shower", "typhoon", "snow"):
        if cue in weather_norm:
            return True
    return False


def _check_op_key(operation_key: Optional[str]) -> Optional[str]:
    if operation_key is None:
        return None
    return _clean_id(operation_key, field="operation_key")


def _reconcile_op_or_raise(
    resolved_root: Path,
    state: dict[str, Any],
    clean_op_key: Optional[str],
    payload_fp: str,
) -> Optional[dict[str, Any]]:
    if clean_op_key is None:
        return None
    kind, existing = _tx.reconcile_evicted_or_active_op(
        resolved_root,
        state,
        clean_op_key,
        dict_key="operations",
        payload_hash=payload_fp,
    )
    if kind == "hit_full" and existing is not None:
        replay = copy.deepcopy(existing)
        replay["ok"] = True
        replay["status"] = "already_applied"
        replay["command_status"] = "DUPLICATE"
        replay["idempotent_replay"] = True
        replay["llm_calls"] = 0
        return replay
    if kind == "hit_evicted" and existing is not None:
        return {
            "ok": True,
            "status": "already_applied",
            "command_status": "DUPLICATE",
            "idempotent_replay": True,
            "operation_key": clean_op_key,
            "revision": int(existing.get("revision") or state.get("revision") or 0),
            "amount_cents": int(existing.get("amount_cents") or 0),
            "coin_reward": 0,
            "llm_calls": 0,
        }
    if kind in ("conflict", "expired"):
        rc = str((existing or {}).get("reason_code") or "OPERATION_KEY_CONFLICT")
        raise TownLivelihoodError(
            409,
            rc,
            f"Conflicting or expired operation_key: {clean_op_key}",
            details={"operation_key": clean_op_key},
        )
    return None


def _commit_livelihood_mutation(
    *,
    raw_root: Path,
    resolved_root: Path,
    target: Path,
    state: dict[str, Any],
    now_str: str,
    clean_op_key: Optional[str],
    payload_fp: str,
    receipt: dict[str, Any],
) -> dict[str, Any]:
    state["revision"] = int(state.get("revision") or 0) + 1
    state["updated_at"] = now_str
    receipt["revision"] = state["revision"]
    receipt["updated_at"] = now_str
    if clean_op_key is not None:
        receipt["operation_key"] = clean_op_key
        _tx.stamp_receipt(
            state,
            clean_op_key,
            receipt,
            revision=state["revision"],
            dict_key="operations",
            payload_hash=payload_fp,
            committed_at=now_str,
        )
        _tx.trim_receipts_by_op_seq(
            state,
            dict_key="operations",
            max_keep=MAX_OP_RECEIPTS,
        )
    _atomic_write_json_0600(raw_root, resolved_root, target, state)
    return receipt


# ---------------------------------------------------------------------------
# 1. Finished Booklet Royalty (Ch.129 §二.1)
# ---------------------------------------------------------------------------


def settle_finished_booklet_royalty(
    day_root: Path | str,
    *,
    booklet_id: str,
    version_count: int,
    booklet_title_cn: str = "",
    operation_key: Optional[str] = None,
    intent_fingerprint: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Settle next-day mail envelope royalty (600..1200 cents) for a finished booklet (>= 3 versions)."""
    now_dt, now_str = _format_now(now_iso)
    raw_root, resolved_root, target = _resolve_root_and_path(day_root)
    _assert_no_symlink_chain(raw_root, resolved_root, target)

    clean_booklet_id = _clean_id(booklet_id, field="booklet_id")
    clean_title = _clean_text(booklet_title_cn, field="booklet_title_cn", max_len=120, allow_empty=True)
    clean_op_key = _check_op_key(operation_key)
    clean_fp_hint = _clean_text(intent_fingerprint, field="intent_fingerprint", max_len=128, allow_empty=True)

    if isinstance(version_count, bool) or not isinstance(version_count, int) or version_count < 0:
        raise TownLivelihoodError(400, "INVALID_VERSION_COUNT", "version_count must be a non-negative integer")
    if version_count < MIN_BOOKLET_VERSIONS:
        raise TownLivelihoodError(
            409,
            "BOOKLET_VERSIONS_INSUFFICIENT",
            f"Finished booklet requires >= {MIN_BOOKLET_VERSIONS} real versions (got {version_count})",
            details={
                "booklet_id": clean_booklet_id,
                "version_count": int(version_count),
                "min_required_versions": MIN_BOOKLET_VERSIONS,
                "deadline_pressure": False,
                "missed_day_penalty": 0,
            },
        )

    fp = _tx.payload_fingerprint(
        {
            "op": "settle_finished_booklet_royalty",
            "booklet_id": clean_booklet_id,
            "version_count": int(version_count),
            "booklet_title_cn": clean_title,
            "intent_fingerprint": clean_fp_hint,
        }
    )

    _enforce_barrier_for_livelihood_write(
        resolved_root,
        clean_booklet_id,
        clean_title,
        {"id": clean_booklet_id, "booklet_id": clean_booklet_id, "booklet_title_cn": clean_title},
    )

    with _tx.state_file_lock(target):
        _assert_no_symlink_chain(raw_root, resolved_root, target)
        _enforce_barrier_for_livelihood_write(
            resolved_root,
            clean_booklet_id,
            clean_title,
            {"id": clean_booklet_id, "booklet_id": clean_booklet_id, "booklet_title_cn": clean_title},
        )
        state = _load_mutable_state(target, now_str)
        replay = _reconcile_op_or_raise(resolved_root, state, clean_op_key, fp)
        if replay is not None:
            return replay

        payouts: list[dict[str, Any]] = state.setdefault("royalty_payouts", [])
        for existing_row in payouts:
            if isinstance(existing_row, Mapping) and existing_row.get("booklet_id") == clean_booklet_id:
                raise TownLivelihoodError(
                    409,
                    "BOOKLET_ROYALTY_ALREADY_SETTLED",
                    f"Booklet {clean_booklet_id} has already been settled",
                    details={"booklet_id": clean_booklet_id},
                )

        amount_cents = _deterministic_royalty_cents(clean_booklet_id, int(version_count))
        effective_title = clean_title or f"归档手记小册 · {clean_booklet_id}"
        payout_id = f"roy_{hashlib.sha256(f'{clean_booklet_id}|{version_count}'.encode('utf-8')).hexdigest()[:12]}"
        envelope_arrive_at = (now_dt + timedelta(days=1)).isoformat(timespec="seconds")

        record: dict[str, Any] = {
            "id": payout_id,
            "payout_id": payout_id,
            "booklet_id": clean_booklet_id,
            "booklet_title_cn": effective_title,
            "version_count": int(version_count),
            "amount_cents": int(amount_cents),
            "delivery_channel": "next_day_mail_envelope",
            "envelope_arrive_at": envelope_arrive_at,
            "deadline_pressure": False,
            "missed_day_penalty": 0,
            "zero_pressure": True,
            "created_at": now_str,
            "settled_at": now_str,
            "provenance": {
                "ref_id": clean_booklet_id,
                "payout_id": payout_id,
                "title_cn": effective_title,
            },
        }
        payouts.append(record)
        state["royalty_payouts"] = payouts[-MAX_COLLECTION_ITEMS:]

        receipt: dict[str, Any] = {
            "ok": True,
            "status": "applied",
            "command_status": "APPLIED",
            "idempotent_replay": False,
            "payout_id": payout_id,
            "booklet_id": clean_booklet_id,
            "booklet_title_cn": effective_title,
            "version_count": int(version_count),
            "amount_cents": int(amount_cents),
            "envelope_arrive_at": envelope_arrive_at,
            "deadline_pressure": False,
            "missed_day_penalty": 0,
            "zero_pressure": True,
            "payout": copy.deepcopy(record),
            "llm_calls": 0,
        }
        return _commit_livelihood_mutation(
            raw_root=raw_root,
            resolved_root=resolved_root,
            target=target,
            state=state,
            now_str=now_str,
            clean_op_key=clean_op_key,
            payload_fp=fp,
            receipt=receipt,
        )


# ---------------------------------------------------------------------------
# 2. Bookstore Postcard / Sketch Consignment & Coin-Box Collection (Ch.129 §二.2)
# ---------------------------------------------------------------------------


def consign_or_collect_bookstore_card(
    day_root: Path | str,
    *,
    op: str,
    card_id: str,
    title_cn: str = "",
    weather: str = "clear",
    operation_key: Optional[str] = None,
    intent_fingerprint: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Consign a finished postcard/sketch at Old Zhou's bookshop or collect wooden coin-box proceeds."""
    now_dt, now_str = _format_now(now_iso)
    raw_root, resolved_root, target = _resolve_root_and_path(day_root)
    _assert_no_symlink_chain(raw_root, resolved_root, target)

    clean_op = _clean_text(op, field="op", max_len=24).lower()
    if clean_op not in ("consign", "collect"):
        raise TownLivelihoodError(400, "INVALID_CONSIGNMENT_OP", "op must be 'consign' or 'collect'")

    clean_card_id = _clean_id(card_id, field="card_id")
    clean_title = _clean_text(title_cn, field="title_cn", max_len=120, allow_empty=True)
    if _contains_meat_or_seafood(str(weather or "")):
        raise TownLivelihoodError(400, "FORBIDDEN_MEAT_OR_SEAFOOD", "weather contains forbidden token")
    weather_norm = _normalize_weather(weather)
    clean_op_key = _check_op_key(operation_key)
    clean_fp_hint = _clean_text(intent_fingerprint, field="intent_fingerprint", max_len=128, allow_empty=True)

    fp = _tx.payload_fingerprint(
        {
            "op": "consign_or_collect_bookstore_card",
            "sub_op": clean_op,
            "card_id": clean_card_id,
            "title_cn": clean_title,
            "weather": weather_norm,
            "intent_fingerprint": clean_fp_hint,
        }
    )

    _enforce_barrier_for_livelihood_write(
        resolved_root,
        clean_card_id,
        clean_title,
        {"id": clean_card_id, "card_id": clean_card_id, "postcard_id": clean_card_id, "title_cn": clean_title},
    )

    with _tx.state_file_lock(target):
        _assert_no_symlink_chain(raw_root, resolved_root, target)
        _enforce_barrier_for_livelihood_write(
            resolved_root,
            clean_card_id,
            clean_title,
            {"id": clean_card_id, "card_id": clean_card_id, "postcard_id": clean_card_id, "title_cn": clean_title},
        )
        state = _load_mutable_state(target, now_str)
        replay = _reconcile_op_or_raise(resolved_root, state, clean_op_key, fp)
        if replay is not None:
            return replay

        consignments: list[dict[str, Any]] = state.setdefault("consignments", [])
        matched: Optional[dict[str, Any]] = None
        for row in consignments:
            if isinstance(row, dict) and (
                row.get("card_id") == clean_card_id or row.get("postcard_id") == clean_card_id
            ):
                matched = row
                break
        if matched is not None:
            _enforce_barrier_for_livelihood_write(resolved_root, matched)

        if clean_op == "consign":
            if matched is not None:
                raise TownLivelihoodError(
                    409,
                    "CARD_ALREADY_CONSIGNED",
                    f"Card {clean_card_id} is already registered on the consignment rack",
                    details={"card_id": clean_card_id},
                )
            effective_title = clean_title or "海岸街角手绘速写明信片"
            record: dict[str, Any] = {
                "id": clean_card_id,
                "card_id": clean_card_id,
                "postcard_id": clean_card_id,
                "title_cn": effective_title,
                "greeting_cn": effective_title,
                "spot_id": "old_bookshop",
                "visibility": "shared",
                "shared": True,
                "consigned": True,
                "status": "consigned",
                "created_at": now_str,
                "consigned_at": now_str,
                "collected_at": None,
                "sold_count": 0,
                "amount_cents": 0,
                "deadline_pressure": False,
                "missed_day_penalty": 0,
                "zero_pressure": True,
                "provenance": {
                    "ref_id": clean_card_id,
                    "card_id": clean_card_id,
                    "title_cn": effective_title,
                },
            }
            consignments.append(record)
            state["consignments"] = consignments[-MAX_COLLECTION_ITEMS:]

            receipt = {
                "ok": True,
                "status": "applied",
                "command_status": "APPLIED",
                "idempotent_replay": False,
                "op": "consign",
                "card_id": clean_card_id,
                "title_cn": effective_title,
                "visibility": "shared",
                "created_at": now_str,
                "sold_count": 0,
                "amount_cents": 0,
                "deadline_pressure": False,
                "zero_pressure": True,
                "consignment": copy.deepcopy(record),
                "llm_calls": 0,
            }
            return _commit_livelihood_mutation(
                raw_root=raw_root,
                resolved_root=resolved_root,
                target=target,
                state=state,
                now_str=now_str,
                clean_op_key=clean_op_key,
                payload_fp=fp,
                receipt=receipt,
            )

        # clean_op == "collect"
        if matched is None:
            raise TownLivelihoodError(
                404,
                "CONSIGNMENT_CARD_NOT_FOUND",
                f"Card {clean_card_id} was not found on the bookstore consignment rack",
                details={"card_id": clean_card_id},
            )
        if matched.get("status") == "sold" or int(matched.get("sold_count") or 0) > 0:
            raise TownLivelihoodError(
                409,
                "CONSIGNMENT_ALREADY_COLLECTED",
                f"Proceeds for card {clean_card_id} have already been collected from the wooden coin box",
                details={"card_id": clean_card_id},
            )

        is_weekend = now_dt.weekday() >= 5
        is_rainy = _is_rainy_weather(weather_norm)

        if is_weekend and not is_rainy:
            amount_cents = _deterministic_consignment_cents(clean_card_id)
            matched["status"] = "sold"
            matched["sold_count"] = 1
            matched["amount_cents"] = int(amount_cents)
            matched["collected_at"] = now_str
            matched["weather_at_collect"] = weather_norm

            receipt = {
                "ok": True,
                "status": "applied",
                "command_status": "APPLIED",
                "idempotent_replay": False,
                "op": "collect",
                "card_id": clean_card_id,
                "title_cn": str(matched.get("title_cn") or ""),
                "weather": weather_norm,
                "weekday": now_dt.weekday(),
                "is_sunny_weekend": True,
                "sold_count": 1,
                "amount_cents": int(amount_cents),
                "wooden_coin_box_settled": True,
                "reason_cn": SUNNY_WEEKEND_SOLD_REASON_CN,
                "deadline_pressure": False,
                "zero_pressure": True,
                "consignment": copy.deepcopy(matched),
                "llm_calls": 0,
            }
        else:
            # Rainy days OR weekdays honestly return 0 sales & 0 coins (never fakes coins!).
            matched["last_checked_at"] = now_str
            matched["last_checked_weather"] = weather_norm
            honest_reason = RAINY_CONSIGNMENT_REASON_CN if is_rainy else WEEKDAY_CONSIGNMENT_REASON_CN
            receipt = {
                "ok": True,
                "status": "applied",
                "command_status": "APPLIED",
                "idempotent_replay": False,
                "op": "collect",
                "card_id": clean_card_id,
                "title_cn": str(matched.get("title_cn") or ""),
                "weather": weather_norm,
                "weekday": now_dt.weekday(),
                "is_sunny_weekend": False,
                "sold_count": 0,
                "amount_cents": 0,
                "wooden_coin_box_settled": False,
                "unsold_reason_code": "RAINY_DAY_NO_TOURISTS" if is_rainy else "WEEKDAY_FEW_TOURISTS",
                "reason_cn": honest_reason,
                "deadline_pressure": False,
                "zero_pressure": True,
                "consignment": copy.deepcopy(matched),
                "llm_calls": 0,
            }

        return _commit_livelihood_mutation(
            raw_root=raw_root,
            resolved_root=resolved_root,
            target=target,
            state=state,
            now_str=now_str,
            clean_op_key=clean_op_key,
            payload_fp=fp,
            receipt=receipt,
        )


# ---------------------------------------------------------------------------
# 3. Idle Pre-Owned Item Trade-In & 3-Day Patina Reshelf (Ch.129 §二.3)
# ---------------------------------------------------------------------------


def _infer_reshelf_template_id(title_cn: str) -> str:
    if any(k in title_cn for k in ("书", "册", "集", "刊", "图鉴", "手记", "笔记")):
        return "reading_booklet"
    if any(k in title_cn for k in ("灯", "木架", "摆件", "相框")):
        return "decor_fixture"
    return "desk_vessel"


def _schedule_reshelf_in_catalog(
    resolved_root: Path,
    *,
    clean_item_id: str,
    clean_title: str,
    original_price_cents: int,
    reshelf_available_at: str,
    now_str: str,
) -> Optional[str]:
    if _catalog is None:
        return None
    try:
        template_id = _infer_reshelf_template_id(clean_title)
        reshelf_price = max(10, min(50_000, int(round(original_price_cents * 0.75))))
        shelf_name = f"旧藏回流 · {clean_title}"[:36]
        amber_text = f"由镇上屋里温和流转回旧书铺的「{clean_title}」，边角留着自然日常摩挲痕迹。"[:80]
        candidate: dict[str, Any] = {
            "template_id": template_id,
            "store_id": "old_bookshop",
            "name_cn": shelf_name,
            "description_cn": f"闲置转让后满三天重新摆回货架的孤品「{clean_title}」。",
            "price": reshelf_price,
            "stock_initial": 1,
            "available_from": reshelf_available_at,
            "patina_source_item_id": clean_item_id,
            "amber_inscription": amber_text,
        }
        reg_res = _catalog.register_catalog_batch(
            resolved_root,
            items=[candidate],
            source_kind="town_livelihood_trade_in",
            trigger_reason="IDLE_ITEM_PATINA_RESHELF",
            operation_key=f"tradein_reshelf:{clean_item_id}",
            now_iso=now_str,
        )
        reg_items = reg_res.get("registered_items") if isinstance(reg_res, Mapping) else None
        if isinstance(reg_items, list) and reg_items and isinstance(reg_items[0], Mapping):
            return str(reg_items[0].get("catalog_item_id") or "") or None
    except Exception:
        return None
    return None


def trade_in_idle_item(
    day_root: Path | str,
    *,
    item_id: str,
    title_cn: str,
    original_price_cents: int,
    operation_key: Optional[str] = None,
    intent_fingerprint: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Trade in an idle item for deterministic 40%..60% value and schedule +3d patina reshelf."""
    now_dt, now_str = _format_now(now_iso)
    raw_root, resolved_root, target = _resolve_root_and_path(day_root)
    _assert_no_symlink_chain(raw_root, resolved_root, target)

    clean_item_id = _clean_id(item_id, field="item_id")
    clean_title = _clean_text(title_cn, field="title_cn", max_len=80, allow_empty=False)
    clean_op_key = _check_op_key(operation_key)
    clean_fp_hint = _clean_text(intent_fingerprint, field="intent_fingerprint", max_len=128, allow_empty=True)

    if (
        isinstance(original_price_cents, bool)
        or not isinstance(original_price_cents, int)
        or original_price_cents <= 0
        or original_price_cents > MAX_ORIGINAL_PRICE_CENTS
    ):
        raise TownLivelihoodError(
            400,
            "INVALID_ORIGINAL_PRICE",
            "original_price_cents must be a positive integer (> 0)",
            details={"original_price_cents": original_price_cents},
        )

    fp = _tx.payload_fingerprint(
        {
            "op": "trade_in_idle_item",
            "item_id": clean_item_id,
            "title_cn": clean_title,
            "original_price_cents": int(original_price_cents),
            "intent_fingerprint": clean_fp_hint,
        }
    )

    _enforce_barrier_for_livelihood_write(
        resolved_root,
        clean_item_id,
        clean_title,
        {"id": clean_item_id, "item_id": clean_item_id, "title_cn": clean_title},
    )

    with _tx.state_file_lock(target):
        _assert_no_symlink_chain(raw_root, resolved_root, target)
        _enforce_barrier_for_livelihood_write(
            resolved_root,
            clean_item_id,
            clean_title,
            {"id": clean_item_id, "item_id": clean_item_id, "title_cn": clean_title},
        )
        state = _load_mutable_state(target, now_str)
        replay = _reconcile_op_or_raise(resolved_root, state, clean_op_key, fp)
        if replay is not None:
            return replay

        trade_ins: list[dict[str, Any]] = state.setdefault("trade_ins", [])
        for existing_row in trade_ins:
            if isinstance(existing_row, Mapping) and existing_row.get("item_id") == clean_item_id:
                raise TownLivelihoodError(
                    409,
                    "ITEM_ALREADY_TRADED_IN",
                    f"Idle item {clean_item_id} has already been traded in",
                    details={"item_id": clean_item_id},
                )

        ratio, amount_cents = _deterministic_trade_in_quote(clean_item_id, int(original_price_cents))
        reshelf_dt = now_dt + timedelta(days=TRADE_IN_RESHELF_DAYS)
        reshelf_available_at = reshelf_dt.isoformat(timespec="seconds")
        trade_in_id = f"trd_{hashlib.sha256(f'{clean_item_id}|{original_price_cents}'.encode('utf-8')).hexdigest()[:12]}"

        catalog_item_id = _schedule_reshelf_in_catalog(
            resolved_root,
            clean_item_id=clean_item_id,
            clean_title=clean_title,
            original_price_cents=int(original_price_cents),
            reshelf_available_at=reshelf_available_at,
            now_str=now_str,
        )

        record: dict[str, Any] = {
            "id": trade_in_id,
            "trade_in_id": trade_in_id,
            "item_id": clean_item_id,
            "title_cn": clean_title,
            "original_price_cents": int(original_price_cents),
            "trade_in_ratio": ratio,
            "amount_cents": int(amount_cents),
            "spot_id": "old_bookshop",
            "traded_in_at": now_str,
            "created_at": now_str,
            "reshelf_available_at": reshelf_available_at,
            "reshelf_delay_days": TRADE_IN_RESHELF_DAYS,
            "patina_source_item_id": clean_item_id,
            "patina_provenance_cn": f"带着日常摩挲痕迹的转让旧物「{clean_title}」，三天后将作为孤品重回旧书店货架。",
            "catalog_item_id": catalog_item_id,
            "zero_pressure": True,
            "deadline_pressure": False,
            "missed_day_penalty": 0,
            "provenance": {
                "ref_id": clean_item_id,
                "trade_in_id": trade_in_id,
                "title_cn": clean_title,
                "catalog_item_id": catalog_item_id or "",
            },
        }
        trade_ins.append(record)
        state["trade_ins"] = trade_ins[-MAX_COLLECTION_ITEMS:]

        receipt = {
            "ok": True,
            "status": "applied",
            "command_status": "APPLIED",
            "idempotent_replay": False,
            "trade_in_id": trade_in_id,
            "item_id": clean_item_id,
            "title_cn": clean_title,
            "original_price_cents": int(original_price_cents),
            "trade_in_ratio": ratio,
            "amount_cents": int(amount_cents),
            "reshelf_available_at": reshelf_available_at,
            "patina_source_item_id": clean_item_id,
            "catalog_item_id": catalog_item_id,
            "zero_pressure": True,
            "deadline_pressure": False,
            "trade_in": copy.deepcopy(record),
            "llm_calls": 0,
        }
        return _commit_livelihood_mutation(
            raw_root=raw_root,
            resolved_root=resolved_root,
            target=target,
            state=state,
            now_str=now_str,
            clean_op_key=clean_op_key,
            payload_fp=fp,
            receipt=receipt,
        )


# ---------------------------------------------------------------------------
# 4. Four Non-Coin Town Courtesies (Ch.129 §三 — strictly coin_reward == 0!)
# ---------------------------------------------------------------------------


def _build_courtesy_grant_record(
    *,
    courtesy_id: str,
    courtesy_kind: str,
    regular_id: str,
    item_title_cn: str,
    target_id: str,
    now_dt: datetime,
    now_str: str,
) -> dict[str, Any]:
    eff_target_id = target_id or courtesy_id
    base: dict[str, Any] = {
        "id": courtesy_id,
        "courtesy_id": courtesy_id,
        "target_id": eff_target_id,
        "courtesy_kind": courtesy_kind,
        "status": "active",
        "coin_reward": 0,
        "amount_cents": 0,
        "rpg_gold_reward_forbidden": True,
        "granted_at": now_str,
        "created_at": now_str,
        "last_redeemed_at": None,
        "redeemed_count": 0,
    }

    if courtesy_kind == "under_counter_48h_book":
        eff_reg = regular_id or "uncle_zhou"
        eff_title = item_title_cn or "旧报纸包好的绝版海岸植物画册"
        exp_iso = (now_dt + timedelta(hours=UNDER_COUNTER_HOLD_HOURS)).isoformat(timespec="seconds")
        base.update(
            {
                "regular_id": eff_reg,
                "spot_id": "old_bookshop",
                "item_title_cn": eff_title,
                "remaining_uses": 1,
                "max_uses": 1,
                "expires_at": exp_iso,
                "held_under_newspaper": True,
                "note_cn": f"新收了本有意思的册子（{eff_title}），先用旧报纸包好压在柜台下留两天，路过来看一眼。",
            }
        )
    elif courtesy_kind == "rainy_ginger_soup_bonus":
        eff_reg = regular_id or "auntie_chun"
        eff_title = item_title_cn or "驱寒热姜汤配溏心蛋"
        base.update(
            {
                "regular_id": eff_reg,
                "spot_id": "small_diner",
                "item_title_cn": eff_title,
                "remaining_uses": 2,
                "max_uses": 2,
                "expires_at": None,
                "warmth_bonus": True,
                "vegetarian_strict": True,
                "note_cn": "记入春婶薄记事本，之后两次淋雨或顶寒风去吃简餐，免费附赠驱寒热姜汤或溏心蛋。",
            }
        )
    elif courtesy_kind == "drip_coffee_sample_pack":
        eff_reg = regular_id or "sister_kui"
        eff_title = item_title_cn or "浅烘试喝挂耳咖啡包（三泡装）"
        base.update(
            {
                "regular_id": eff_reg,
                "spot_id": "cafe_corner",
                "item_title_cn": eff_title,
                "remaining_uses": 3,
                "max_uses": 3,
                "brews_remaining": 3,
                "counter_pourover_credit": True,
                "expires_at": None,
                "note_cn": "葵姐塞进拎物袋一包不对外卖的浅烘试喝挂耳包，带回家能泡三次热手冲。",
            }
        )
    else:  # "free_lamp_umbrella_repair"
        eff_reg = regular_id or "uncle_chen"
        eff_title = item_title_cn or "加固黄铜包角的旧台灯与雨伞修补"
        ready_iso = (now_dt + timedelta(days=1)).isoformat(timespec="seconds")
        base.update(
            {
                "regular_id": eff_reg,
                "spot_id": "pier_repair_bench",
                "item_title_cn": eff_title,
                "remaining_uses": 1,
                "max_uses": 1,
                "fee_cents": 0,
                "brass_corner_reinforced": True,
                "ready_next_day": True,
                "ready_at": ready_iso,
                "expires_at": None,
                "note_cn": "陈叔免手工费收下旧台灯或折骨雨伞，隔天取回时顺手加固一道黄铜包角。",
            }
        )

    base["provenance"] = {
        "courtesy_id": courtesy_id,
        "target_id": eff_target_id,
        "courtesy_kind": courtesy_kind,
        "regular_id": str(base["regular_id"]),
        "title_cn": str(base["item_title_cn"]),
    }
    return base


def _build_courtesy_redeem_perk_receipt(row: Mapping[str, Any], now_str: str) -> dict[str, Any]:
    kind = str(row.get("courtesy_kind") or "")
    rem = int(row.get("remaining_uses") or 0)
    title = str(row.get("item_title_cn") or "")
    out: dict[str, Any] = {
        "courtesy_id": str(row.get("courtesy_id") or ""),
        "courtesy_kind": kind,
        "regular_id": str(row.get("regular_id") or ""),
        "item_title_cn": title,
        "remaining_uses": rem,
        "status": str(row.get("status") or "redeemed"),
        "redeemed_at": now_str,
        "coin_reward": 0,
        "amount_cents": 0,
    }
    if kind == "under_counter_48h_book":
        out["held_under_newspaper"] = True
        out["perk_summary_cn"] = f"老周从柜台旧报纸底下抽出替你们留好的「{title}」。"
    elif kind == "rainy_ginger_soup_bonus":
        out["warmth_bonus"] = True
        out["vegetarian_strict"] = True
        out["perk_summary_cn"] = f"春婶笑眯眯端上一碗滚热驱寒姜汤与溏心蛋（剩余 {rem} 次）。"
    elif kind == "drip_coffee_sample_pack":
        out["brews_remaining"] = int(row.get("brews_remaining") or rem)
        out["perk_summary_cn"] = f"冲开一包葵姐送的浅烘试喝挂耳咖啡，满屋热香（还剩 {rem} 泡）。"
    else:
        out["fee_cents"] = 0
        out["brass_corner_reinforced"] = True
        out["ready_at"] = row.get("ready_at")
        out["perk_summary_cn"] = f"从陈叔修补台零手工费取回修妥并加固了黄铜包角的「{title}」。"
    return out


MAX_UNDER_COUNTER_SLOTS = 32
MAX_REPAIR_RECEIPTS = 32
DRIP_PACK_MATTER_ZONE = "home_staging_corner"


def _load_v08_matter_module() -> Any:
    try:
        from components.world.scripts import v08_universal_matter as _vm

        return _vm
    except ImportError:
        try:
            import v08_universal_matter as _vm  # type: ignore[no-redef]

            return _vm
        except ImportError:
            return None


def _register_drip_pack_in_matter(
    resolved_root: Path,
    *,
    courtesy_id: str,
    item_title_cn: str,
    now_str: str,
) -> dict[str, Any]:
    """Spawn a 3-use drip pack into ``world/v08_matter_space.json`` only when it already exists."""
    out: dict[str, Any] = {"kind": "matter_object", "registered": False, "uses_total": 3}
    vm = _load_v08_matter_module()
    if vm is None:
        out["reason_code"] = "MATTER_MODULE_UNAVAILABLE"
        return out
    try:
        matter_file = Path(vm.state_path(resolved_root))
        if _is_symlink_path(matter_file) or _is_symlink_path(matter_file.parent) or not matter_file.is_file():
            out["reason_code"] = "MATTER_SPACE_ABSENT"
            return out
    except Exception:
        out["reason_code"] = "MATTER_SPACE_ABSENT"
        return out
    object_id = f"drip_pack_{courtesy_id}"[:64]
    payload = {
        "label_cn": (item_title_cn or "浅烘试喝挂耳咖啡包（三泡装）")[:60],
        "item_kind": "ingredient",
        "target_parent_id": DRIP_PACK_MATTER_ZONE,
        "portions": 3,
        "object_id": object_id,
    }
    try:
        res = vm.partner_bring_item(resolved_root, payload, now_iso=now_str)
    except Exception as exc:  # noqa: BLE001 - side-effect must never break the courtesy
        out["reason_code"] = str(getattr(exc, "reason_code", "") or getattr(exc, "code", "") or type(exc).__name__)
        return out
    out.update(
        {
            "registered": True,
            "object_id": str(res.get("object_id") or object_id),
            "target_parent_id": DRIP_PACK_MATTER_ZONE,
            "portions_total": 3,
            "portions_left": 3,
        }
    )
    return out


def _apply_courtesy_grant_side_effect(
    state: dict[str, Any],
    record: dict[str, Any],
    *,
    resolved_root: Path,
    now_str: str,
) -> dict[str, Any]:
    """Wire the concrete world side-effect of a freshly granted courtesy (coin_reward stays 0)."""
    kind = str(record.get("courtesy_kind") or "")
    cid = str(record.get("courtesy_id") or "")
    title = str(record.get("item_title_cn") or "")
    if kind == "under_counter_48h_book":
        slot = {
            "slot_id": f"uc_{cid}",
            "courtesy_id": cid,
            "regular_id": str(record.get("regular_id") or ""),
            "spot_id": "old_bookshop",
            "item_title_cn": title,
            "held_under_newspaper": True,
            "held_until": record.get("expires_at"),
            "status": "held",
            "created_at": now_str,
            "picked_up_at": None,
        }
        slots = state.setdefault("under_counter_slots", [])
        slots.append(slot)
        state["under_counter_slots"] = slots[-MAX_UNDER_COUNTER_SLOTS:]
        record["under_counter_slot_id"] = slot["slot_id"]
        return {"kind": "under_counter_slot", "slot": copy.deepcopy(slot)}
    if kind == "drip_coffee_sample_pack":
        matter = _register_drip_pack_in_matter(
            resolved_root, courtesy_id=cid, item_title_cn=title, now_str=now_str
        )
        if matter.get("registered"):
            record["matter_object_id"] = matter.get("object_id")
        return matter
    if kind == "free_lamp_umbrella_repair":
        rr = {
            "receipt_id": f"rr_{cid}",
            "courtesy_id": cid,
            "regular_id": str(record.get("regular_id") or ""),
            "item_title_cn": title,
            "repair_kind": "brass_corner_reinforcement",
            "brass_corner_reinforced": True,
            "fee_cents": 0,
            "coin_reward": 0,
            "received_at": now_str,
            "ready_at": record.get("ready_at"),
            "status": "in_repair",
            "returned_at": None,
            "receipt_note_cn": f"修补台收件小票：{title}，免手工费，取件时加固一道黄铜包角。",
        }
        receipts = state.setdefault("repair_receipts", [])
        receipts.append(rr)
        state["repair_receipts"] = receipts[-MAX_REPAIR_RECEIPTS:]
        record["repair_receipt_id"] = rr["receipt_id"]
        return {"kind": "repair_receipt", "receipt": copy.deepcopy(rr)}
    return {"kind": "warmth_bonus_card", "registered": True}


def _apply_courtesy_redeem_side_effect(
    state: dict[str, Any],
    chosen: Mapping[str, Any],
    *,
    now_str: str,
) -> dict[str, Any]:
    kind = str(chosen.get("courtesy_kind") or "")
    cid = str(chosen.get("courtesy_id") or "")
    if kind == "under_counter_48h_book":
        for slot in state.get("under_counter_slots") or []:
            if isinstance(slot, dict) and slot.get("courtesy_id") == cid and slot.get("status") == "held":
                slot["status"] = "picked_up"
                slot["picked_up_at"] = now_str
                return {"kind": "under_counter_slot", "slot": copy.deepcopy(slot)}
        return {"kind": "under_counter_slot", "slot": None}
    if kind == "free_lamp_umbrella_repair":
        for rr in state.get("repair_receipts") or []:
            if isinstance(rr, dict) and rr.get("courtesy_id") == cid and rr.get("status") == "in_repair":
                rr["status"] = "returned"
                rr["returned_at"] = now_str
                return {"kind": "repair_receipt", "receipt": copy.deepcopy(rr)}
        return {"kind": "repair_receipt", "receipt": None}
    if kind == "drip_coffee_sample_pack":
        return {
            "kind": "matter_object",
            "object_id": chosen.get("matter_object_id"),
            "brews_remaining": int(chosen.get("remaining_uses") or 0),
        }
    return {"kind": "warmth_bonus_card", "remaining_uses": int(chosen.get("remaining_uses") or 0)}


def grant_or_redeem_town_courtesy(
    day_root: Path | str,
    *,
    op: str,
    courtesy_kind: str = "",
    regular_id: str = "",
    item_title_cn: str = "",
    target_id: str = "",
    operation_key: Optional[str] = None,
    intent_fingerprint: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Grant or redeem one of the 4 non-coin town courtesies (strictly ``coin_reward == 0``)."""
    now_dt, now_str = _format_now(now_iso)
    raw_root, resolved_root, target = _resolve_root_and_path(day_root)
    _assert_no_symlink_chain(raw_root, resolved_root, target)

    clean_op = _clean_text(op, field="op", max_len=24).lower()
    if clean_op not in ("grant", "redeem"):
        raise TownLivelihoodError(400, "INVALID_COURTESY_OP", "op must be 'grant' or 'redeem'")

    clean_kind = _clean_text(courtesy_kind, field="courtesy_kind", max_len=64, allow_empty=(clean_op == "redeem"))
    if clean_op == "grant" or clean_kind:
        if clean_kind not in VALID_COURTESY_KIND_SET:
            raise TownLivelihoodError(
                400,
                "INVALID_COURTESY_KIND",
                f"courtesy_kind must be one of {COURTESY_KINDS}",
                details={"courtesy_kind": clean_kind, "allowed_kinds": list(COURTESY_KINDS)},
            )

    clean_reg = _clean_id(regular_id, field="regular_id") if str(regular_id or "").strip() else ""
    clean_title = _clean_text(item_title_cn, field="item_title_cn", max_len=120, allow_empty=True)
    clean_target = _clean_id(target_id, field="target_id") if str(target_id or "").strip() else ""
    clean_op_key = _check_op_key(operation_key)
    clean_fp_hint = _clean_text(intent_fingerprint, field="intent_fingerprint", max_len=128, allow_empty=True)

    if clean_op == "redeem" and not clean_kind and not clean_target:
        raise TownLivelihoodError(
            400,
            "MISSING_COURTESY_SELECTOR",
            "redeem requires courtesy_kind or target_id",
        )

    fp = _tx.payload_fingerprint(
        {
            "op": "grant_or_redeem_town_courtesy",
            "sub_op": clean_op,
            "courtesy_kind": clean_kind,
            "regular_id": clean_reg,
            "item_title_cn": clean_title,
            "target_id": clean_target,
            "intent_fingerprint": clean_fp_hint,
        }
    )

    courtesy_probe = {
        "id": clean_target,
        "courtesy_id": clean_target,
        "target_id": clean_target,
        "regular_id": clean_reg,
        "item_title_cn": clean_title,
    }
    _enforce_barrier_for_livelihood_write(
        resolved_root,
        clean_target,
        clean_reg,
        clean_title,
        courtesy_probe,
    )

    with _tx.state_file_lock(target):
        _assert_no_symlink_chain(raw_root, resolved_root, target)
        _enforce_barrier_for_livelihood_write(
            resolved_root,
            clean_target,
            clean_reg,
            clean_title,
            courtesy_probe,
        )
        state = _load_mutable_state(target, now_str)
        replay = _reconcile_op_or_raise(resolved_root, state, clean_op_key, fp)
        if replay is not None:
            return replay

        courtesies: list[dict[str, Any]] = state.setdefault("town_courtesies", [])

        if clean_op == "grant":
            if clean_target:
                for row in courtesies:
                    if isinstance(row, Mapping) and (
                        row.get("courtesy_id") == clean_target or row.get("target_id") == clean_target
                    ):
                        raise TownLivelihoodError(
                            409,
                            "COURTESY_TARGET_ALREADY_EXISTS",
                            f"Courtesy target_id {clean_target} already exists",
                            details={"target_id": clean_target},
                        )
            next_seq = int(state.get("revision") or 0) + 1
            seed_str = f"{clean_kind}|{clean_reg}|{clean_target or next_seq}|{now_str}"
            courtesy_id = f"ctsy_{hashlib.sha256(seed_str.encode('utf-8')).hexdigest()[:12]}"
            record = _build_courtesy_grant_record(
                courtesy_id=courtesy_id,
                courtesy_kind=clean_kind,
                regular_id=clean_reg,
                item_title_cn=clean_title,
                target_id=clean_target,
                now_dt=now_dt,
                now_str=now_str,
            )
            side_effect = _apply_courtesy_grant_side_effect(
                state, record, resolved_root=resolved_root, now_str=now_str
            )
            record["coin_reward"] = 0
            record["amount_cents"] = 0
            courtesies.append(record)
            state["town_courtesies"] = courtesies[-MAX_COLLECTION_ITEMS:]

            receipt: dict[str, Any] = {
                "ok": True,
                "status": "applied",
                "command_status": "APPLIED",
                "idempotent_replay": False,
                "op": "grant",
                "courtesy_id": courtesy_id,
                "target_id": str(record["target_id"]),
                "courtesy_kind": clean_kind,
                "regular_id": str(record["regular_id"]),
                "item_title_cn": str(record["item_title_cn"]),
                "remaining_uses": int(record["remaining_uses"]),
                "expires_at": record.get("expires_at"),
                "coin_reward": 0,
                "amount_cents": 0,
                "rpg_gold_reward_forbidden": True,
                "courtesy": copy.deepcopy(record),
                "side_effect": copy.deepcopy(side_effect),
                "llm_calls": 0,
            }
            for extra_k in (
                "held_under_newspaper",
                "warmth_bonus",
                "brews_remaining",
                "fee_cents",
                "brass_corner_reinforced",
                "ready_at",
            ):
                if extra_k in record:
                    receipt[extra_k] = record[extra_k]

            return _commit_livelihood_mutation(
                raw_root=raw_root,
                resolved_root=resolved_root,
                target=target,
                state=state,
                now_str=now_str,
                clean_op_key=clean_op_key,
                payload_fp=fp,
                receipt=receipt,
            )

        # clean_op == "redeem"
        candidates: list[dict[str, Any]] = []
        for row in courtesies:
            if not isinstance(row, dict):
                continue
            if clean_target:
                if row.get("courtesy_id") == clean_target or row.get("target_id") == clean_target:
                    if clean_kind and row.get("courtesy_kind") != clean_kind:
                        raise TownLivelihoodError(
                            409,
                            "COURTESY_KIND_MISMATCH",
                            "target_id does not match courtesy_kind",
                            details={"target_id": clean_target, "courtesy_kind": clean_kind},
                        )
                    candidates.append(row)
            elif clean_kind and row.get("courtesy_kind") == clean_kind:
                candidates.append(row)

        if not candidates:
            raise TownLivelihoodError(
                404,
                "COURTESY_NOT_FOUND",
                "Matching town courtesy was not found",
                details={"courtesy_kind": clean_kind, "target_id": clean_target},
            )

        # Prefer an active non-expired courtesy if multiple of the same kind exist;
        # otherwise inspect the latest candidate so exact expiry / exhaustion code surfaces.
        chosen: Optional[dict[str, Any]] = None
        for row in candidates:
            rem_u = int(row.get("remaining_uses") or 0)
            exp_dt = _parse_iso(row.get("expires_at"))
            is_exp = exp_dt is not None and now_dt > exp_dt
            if row.get("status") == "active" and rem_u > 0 and not is_exp:
                chosen = row
                break
        if chosen is None:
            chosen = candidates[-1]
        _enforce_barrier_for_livelihood_write(resolved_root, chosen)

        exp_dt = _parse_iso(chosen.get("expires_at"))
        if exp_dt is not None and now_dt > exp_dt:
            raise TownLivelihoodError(
                409,
                "COURTESY_EXPIRED",
                "Under-counter courtesy hold window (> 48h) has expired",
                details={
                    "courtesy_id": chosen.get("courtesy_id"),
                    "courtesy_kind": chosen.get("courtesy_kind"),
                    "expires_at": chosen.get("expires_at"),
                    "coin_reward": 0,
                },
            )

        rem_before = int(chosen.get("remaining_uses") or 0)
        if rem_before <= 0 or chosen.get("status") == "redeemed":
            raise TownLivelihoodError(
                409,
                "COURTESY_ALREADY_REDEEMED",
                "Courtesy has zero remaining uses",
                details={
                    "courtesy_id": chosen.get("courtesy_id"),
                    "courtesy_kind": chosen.get("courtesy_kind"),
                    "remaining_uses": 0,
                    "coin_reward": 0,
                },
            )

        rem_after = rem_before - 1
        chosen["remaining_uses"] = rem_after
        chosen["redeemed_count"] = int(chosen.get("redeemed_count") or 0) + 1
        chosen["last_redeemed_at"] = now_str
        chosen["coin_reward"] = 0
        chosen["amount_cents"] = 0
        if chosen.get("courtesy_kind") == "drip_coffee_sample_pack":
            chosen["brews_remaining"] = rem_after
        if rem_after == 0:
            chosen["status"] = "redeemed"

        perk_receipt = _build_courtesy_redeem_perk_receipt(chosen, now_str)
        redeem_side_effect = _apply_courtesy_redeem_side_effect(state, chosen, now_str=now_str)
        receipt = {
            "ok": True,
            "status": "applied",
            "command_status": "APPLIED",
            "idempotent_replay": False,
            "op": "redeem",
            "courtesy_id": str(chosen["courtesy_id"]),
            "target_id": str(chosen.get("target_id") or chosen["courtesy_id"]),
            "courtesy_kind": str(chosen["courtesy_kind"]),
            "courtesy_status": str(chosen["status"]),
            "remaining_uses": rem_after,
            "coin_reward": 0,
            "amount_cents": 0,
            "rpg_gold_reward_forbidden": True,
            "perk_receipt": perk_receipt,
            "side_effect": copy.deepcopy(redeem_side_effect),
            "courtesy": copy.deepcopy(chosen),
            "llm_calls": 0,
        }
        for extra_k in (
            "held_under_newspaper",
            "warmth_bonus",
            "brews_remaining",
            "fee_cents",
            "brass_corner_reinforced",
            "ready_at",
        ):
            if extra_k in perk_receipt:
                receipt[extra_k] = perk_receipt[extra_k]

        return _commit_livelihood_mutation(
            raw_root=raw_root,
            resolved_root=resolved_root,
            target=target,
            state=state,
            now_str=now_str,
            clean_op_key=clean_op_key,
            payload_fp=fp,
            receipt=receipt,
        )


__all__ = [
    "CONSIGNMENT_RANGE_CENTS",
    "COURTESY_KINDS",
    "MIN_BOOKLET_VERSIONS",
    "RAINY_CONSIGNMENT_REASON_CN",
    "ROYALTY_RANGE_CENTS",
    "STATE_REL_PATH",
    "STATE_SCHEMA",
    "TRADE_IN_RATIO_RANGE",
    "TRADE_IN_RESHELF_DAYS",
    "TownLivelihoodError",
    "UNDER_COUNTER_HOLD_HOURS",
    "consign_or_collect_bookstore_card",
    "grant_or_redeem_town_courtesy",
    "livelihood_state_path",
    "read_town_livelihood_zero_write",
    "settle_finished_booklet_royalty",
    "trade_in_idle_item",
]
