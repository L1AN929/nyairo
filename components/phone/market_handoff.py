#!/usr/bin/env python3
"""集市实物的真实交接：已付款的摊位货物在街角节令集市亲手交到手上。

它解决的问题
------------
v0.2 的 ``market_wish`` 已经按摊位当天的真实标价扣款（见
``2026-12-10-market-wish-actual-quote``），但成交回执只有 ``receipt_only``：钱扣了，
东西从未存在过。本模块把**声明式 SKU 模板**接到 v0.8 真实物质空间上，让一笔集市成交
变成一次真的人对人交接：

* 付款照旧只走 v03 ecology 的单一钱包，本模块从不扣钱、也没有第二本账；
* 只有 ``outing_places_view.market_sku_object_template`` 明确映射的 SKU 才会生成实物，
  未映射的摊位货物保持原来的仅回执交付；
* 实物只能在**她真实站着的街角节令集市**（``v04_neighborhood_living`` 自己推导的
  active 集市窗口）交到手上/放进她真的带出来的容器里。人不在场、集市没开、手里/包里
  没地方，都只保留“已付款、待领取”的状态，绝不把东西凭空放到家里的桌上；
* 一次成交只有一件实物：同一 claim 重放或交付失败后再领，都不会重复扣款或复制物件。

状态文件 ``<root>/phone/market_handoffs.json`` 是交接自己的账：它只记录“这笔已付款的
货该在哪里、以什么状态交接”，钱包余额与扣款真相仍只在 v03 ecology。
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from typing import Any, Mapping, Optional

REPO_ROOT = Path(__file__).resolve().parents[2]
_WORLD_SCRIPTS = REPO_ROOT / "components" / "world" / "scripts"
_LIFE_SCRIPTS = REPO_ROOT / "components" / "life" / "scripts"
for _entry in (str(REPO_ROOT), str(_WORLD_SCRIPTS), str(_LIFE_SCRIPTS)):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

from components.life.scripts import state_tx_guard as _tx  # noqa: E402
from components.world.scripts import v03_economy_illness_bridge as _eco  # noqa: E402
from components.world.scripts import v04_neighborhood_living as _v04  # noqa: E402
from components.world.scripts import v08_universal_matter as _matter  # noqa: E402

MARKET_HANDOFF_SCHEMA = "phone.market.handoff.v1"
MARKET_HANDOFF_FILENAME = "market_handoffs.json"

#: A claim written *before* the wallet debit is attempted.  It is not a sale:
#: it only becomes countable once the single v03 wallet shows the matching debit.
STATUS_PENDING_PAYMENT = "pending_payment"
STATUS_AWAITING = "awaiting_pickup"
STATUS_HANDED_OVER = "handed_over"
_HANDOFF_STATUSES = (STATUS_PENDING_PAYMENT, STATUS_AWAITING, STATUS_HANDED_OVER)

#: The only physical place a mapped market good can be handed over in the daily
#: neighbourhood world.  This is the same real place the world's own seasonal
#: festival projection uses; a same-named place in another world is never faked.
HANDOFF_PLACE_ID = "street_corner"
HANDOFF_WINDOW = "seasonal_festival_active"
HANDOFF_WINDOW_PHASE = "active"

MAX_CLAIMS = 64

REASON_NOT_AT_STALL = "MARKET_HANDOFF_NOT_AT_STALL"
REASON_MARKET_CLOSED = "MARKET_HANDOFF_MARKET_CLOSED"
REASON_NO_CARRIER = "MARKET_HANDOFF_NO_CARRIER"
REASON_NO_ROOM = "MARKET_HANDOFF_NO_ROOM"
REASON_RETRY = "MARKET_HANDOFF_RETRY"
REASON_REFUSED = "MARKET_HANDOFF_REFUSED"
REASON_CLAIM_NOT_FOUND = "MARKET_HANDOFF_CLAIM_NOT_FOUND"
REASON_LEDGER_UNAVAILABLE = "MARKET_HANDOFF_LEDGER_UNAVAILABLE"
#: A paid claim exists but its post-debit confirmation write did not land.  The
#: good is still paid and claimable; only the bookkeeping stays pending.
REASON_CLAIM_PENDING = "MARKET_HANDOFF_CLAIM_PENDING"
#: No matching wallet debit can be found, so nothing may be delivered.
REASON_PAYMENT_UNCONFIRMED = "MARKET_HANDOFF_PAYMENT_UNCONFIRMED"


class MarketHandoffError(ValueError):
    """A claim/ledger fact that must not be silently swallowed."""

    def __init__(self, reason_code: str, message: str = ""):
        super().__init__(message or reason_code)
        self.reason_code = reason_code
        self.message = message or reason_code


def claims_path(root: Path | str) -> Path:
    return Path(root) / "phone" / MARKET_HANDOFF_FILENAME


def _empty_doc() -> dict[str, Any]:
    return {"schema": MARKET_HANDOFF_SCHEMA, "revision": 0, "claims": {}}


def _clean_claim(raw: Any) -> Optional[dict[str, Any]]:
    if not isinstance(raw, Mapping):
        return None
    claim_id = str(raw.get("claim_id") or "").strip()
    status = str(raw.get("status") or "").strip()
    if not claim_id or status not in _HANDOFF_STATUSES:
        return None
    row = dict(raw)
    row["claim_id"] = claim_id
    row["status"] = status
    for key in (
        "stall_code", "stall_title", "wish_id", "goods_title", "item_kind",
        "wallet_currency", "transaction_id", "deliberation_id",
        "purchase_operation_key", "wallet_operation_key", "paid_at", "paid_local_date",
        "handoff_place_id", "handoff_window", "object_id", "carrier_id",
        "handed_over_at", "created_at", "updated_at", "last_attempt_at",
        "last_reason_code",
    ):
        if row.get(key) is not None:
            row[key] = str(row.get(key))
    for key in ("price_jpy", "expected_amount_jpy", "material_units", "attempts"):
        try:
            row[key] = int(row.get(key) or 0)
        except (TypeError, ValueError):
            row[key] = 0
    row["paper_like"] = bool(row.get("paper_like"))
    row["object_present"] = bool(row.get("object_present"))
    return row


def read_market_handoff_claims(root: Path | str) -> tuple[dict[str, Any], Optional[str]]:
    """Zero-write read of the hand-off ledger; malformed files fail closed."""

    path = claims_path(root)
    if path.is_symlink() or not path.is_file():
        return _empty_doc(), None
    try:
        raw = json.loads(path.read_text(encoding="utf8"))
    except (OSError, ValueError):
        return _empty_doc(), "MARKET_HANDOFF_STATE_INVALID"
    if not isinstance(raw, Mapping) or raw.get("schema") != MARKET_HANDOFF_SCHEMA:
        return _empty_doc(), "MARKET_HANDOFF_STATE_INVALID"
    claims_raw = raw.get("claims")
    if not isinstance(claims_raw, Mapping):
        return _empty_doc(), "MARKET_HANDOFF_STATE_INVALID"
    claims: dict[str, dict[str, Any]] = {}
    for key, value in claims_raw.items():
        row = _clean_claim(value)
        if row is not None:
            claims[str(key)] = row
    try:
        revision = int(raw.get("revision") or 0)
    except (TypeError, ValueError):
        revision = 0
    return {"schema": MARKET_HANDOFF_SCHEMA, "revision": revision, "claims": claims}, None


def _trim_claims(doc: dict[str, Any]) -> None:
    claims = doc.get("claims")
    if not isinstance(claims, dict) or len(claims) <= MAX_CLAIMS:
        return
    # Pending pickups are never dropped; only old handed-over rows are pruned.
    handed = [
        (str(row.get("updated_at") or row.get("created_at") or ""), cid)
        for cid, row in claims.items()
        if str(row.get("status") or "") == STATUS_HANDED_OVER
    ]
    handed.sort()
    overflow = len(claims) - MAX_CLAIMS
    for _stamp, cid in handed[:overflow]:
        claims.pop(cid, None)


def _store_doc_locked(root: Path | str, doc: dict[str, Any]) -> None:
    """Persist a doc that was read *inside* the same claims lock."""

    path = claims_path(root)
    doc["schema"] = MARKET_HANDOFF_SCHEMA
    doc["revision"] = int(doc.get("revision") or 0) + 1
    _trim_claims(doc)
    path.parent.mkdir(parents=True, exist_ok=True)
    _tx.atomic_write_json(path, doc)


def _claim_id_for(purchase_operation_key: str, stall_code: str, wish_id: str) -> str:
    seed = "\x00".join((purchase_operation_key, stall_code, wish_id))
    return "mkt_" + hashlib.sha256(seed.encode("utf8")).hexdigest()[:16]


def _object_id_for(claim_id: str) -> str:
    return "mktobj_" + hashlib.sha256(("object\x00" + claim_id).encode("utf8")).hexdigest()[:20]


def _claim_row(
    *,
    claim_id: str,
    status: str,
    stall_code: str,
    stall_title: Optional[str],
    wish_id: str,
    goods_title: str,
    price_jpy: int,
    transaction_id: Optional[str],
    deliberation_id: Optional[str],
    purchase_operation_key: str,
    wallet_operation_key: Optional[str],
    local_date: str,
    stamp: str,
    item_kind: str,
    paper_like: bool,
    material_units: int,
    handoff_place_id: str,
    handoff_window: str,
) -> dict[str, Any]:
    return {
        "claim_id": claim_id,
        "status": status,
        "stall_code": stall_code,
        "stall_title": str(stall_title or "")[:80],
        "wish_id": wish_id,
        "goods_title": str(goods_title or "")[:60],
        "item_kind": str(item_kind or "everyday"),
        "paper_like": bool(paper_like),
        "material_units": max(1, int(material_units or 1)),
        "price_jpy": max(0, int(price_jpy or 0)),
        "expected_amount_jpy": max(0, int(price_jpy or 0)),
        "wallet_currency": "JPY",
        "transaction_id": str(transaction_id or ""),
        "deliberation_id": str(deliberation_id or ""),
        "purchase_operation_key": purchase_operation_key,
        "wallet_operation_key": str(wallet_operation_key or ""),
        "paid_at": str(stamp or ""),
        "paid_local_date": str(local_date or ""),
        "handoff_place_id": str(handoff_place_id or HANDOFF_PLACE_ID),
        "handoff_window": str(handoff_window or HANDOFF_WINDOW),
        "object_id": None,
        "carrier_id": None,
        "handed_over_at": None,
        "attempts": 0,
        "last_attempt_at": None,
        "last_reason_code": None,
        "created_at": str(stamp or ""),
        "updated_at": str(stamp or ""),
    }


def reserve_market_purchase_claim(
    root: Path | str,
    *,
    stall_code: str,
    stall_title: Optional[str],
    wish_id: str,
    goods_title: str,
    price_jpy: int,
    purchase_operation_key: str,
    wallet_operation_key: str,
    local_date: str,
    now_iso: str,
    item_kind: str,
    paper_like: bool,
    material_units: int,
    handoff_place_id: str = HANDOFF_PLACE_ID,
    handoff_window: str = HANDOFF_WINDOW,
) -> dict[str, Any]:
    """Durably write the intent to pay *before* the wallet is touched.

    This row is ``pending_payment``: it is not counted as sold, not offered as a
    pickup, and not delivered.  Its only job is to survive a crash or a failed
    confirmation write between the real debit and the claim bookkeeping, so a
    paid transaction can never lose the identity of what it bought and when.
    Idempotent on the deterministic claim id.
    """

    code = str(stall_code or "").strip()
    wish = str(wish_id or "").strip()
    key = str(purchase_operation_key or "").strip()
    if not code or not wish or not key:
        raise MarketHandoffError("MARKET_HANDOFF_CLAIM_INVALID")
    claim_id = _claim_id_for(key, code, wish)
    path = claims_path(root)
    with _tx.state_file_lock(path):
        doc, reason = read_market_handoff_claims(root)
        if reason is not None:
            raise MarketHandoffError(reason)
        existing = (doc.get("claims") or {}).get(claim_id)
        if isinstance(existing, dict):
            return {
                "claim_id": claim_id,
                "created": False,
                "status": existing.get("status"),
                "claim": dict(existing),
            }
        row = _claim_row(
            claim_id=claim_id,
            status=STATUS_PENDING_PAYMENT,
            stall_code=code,
            stall_title=stall_title,
            wish_id=wish,
            goods_title=goods_title,
            price_jpy=price_jpy,
            transaction_id="",
            deliberation_id="",
            purchase_operation_key=key,
            wallet_operation_key=wallet_operation_key,
            local_date=local_date,
            stamp=now_iso,
            item_kind=item_kind,
            paper_like=paper_like,
            material_units=material_units,
            handoff_place_id=handoff_place_id,
            handoff_window=handoff_window,
        )
        doc.setdefault("claims", {})[claim_id] = row
        _store_doc_locked(root, doc)
    return {
        "claim_id": claim_id,
        "created": True,
        "status": STATUS_PENDING_PAYMENT,
        "claim": dict(row),
    }


def register_market_purchase_claim(
    root: Path | str,
    *,
    stall_code: str,
    stall_title: Optional[str],
    wish_id: str,
    goods_title: str,
    price_jpy: int,
    transaction_id: Optional[str],
    deliberation_id: Optional[str],
    purchase_operation_key: str,
    local_date: str,
    paid_at: str,
    item_kind: str,
    paper_like: bool,
    material_units: int,
    handoff_place_id: str = HANDOFF_PLACE_ID,
    handoff_window: str = HANDOFF_WINDOW,
) -> dict[str, Any]:
    """Confirm one real paid debit as claimable; idempotent on the purchase key.

    When a ``pending_payment`` reservation already exists (the normal path), this
    promotes that same row instead of creating a second one, so the pre-debit and
    post-debit identities are always the same claim.
    """

    code = str(stall_code or "").strip()
    wish = str(wish_id or "").strip()
    key = str(purchase_operation_key or "").strip()
    if not code or not wish or not key:
        raise MarketHandoffError("MARKET_HANDOFF_CLAIM_INVALID")
    claim_id = _claim_id_for(key, code, wish)
    path = claims_path(root)
    with _tx.state_file_lock(path):
        doc, reason = read_market_handoff_claims(root)
        if reason is not None:
            raise MarketHandoffError(reason)
        existing = (doc.get("claims") or {}).get(claim_id)
        if isinstance(existing, dict):
            if str(existing.get("status") or "") == STATUS_HANDED_OVER:
                return {
                    "claim_id": claim_id,
                    "created": False,
                    "promoted": False,
                    "status": STATUS_HANDED_OVER,
                    "claim": dict(existing),
                }
            existing.update({
                "status": STATUS_AWAITING,
                "transaction_id": str(transaction_id or ""),
                "deliberation_id": str(deliberation_id or ""),
                "price_jpy": max(0, int(price_jpy or 0)),
                "expected_amount_jpy": max(0, int(price_jpy or 0)),
                "paid_at": str(paid_at or existing.get("paid_at") or ""),
                "updated_at": str(paid_at or existing.get("updated_at") or ""),
            })
            doc["claims"][claim_id] = existing
            _store_doc_locked(root, doc)
            return {
                "claim_id": claim_id,
                "created": False,
                "promoted": True,
                "status": STATUS_AWAITING,
                "claim": dict(existing),
            }
        row = _claim_row(
            claim_id=claim_id,
            status=STATUS_AWAITING,
            stall_code=code,
            stall_title=stall_title,
            wish_id=wish,
            goods_title=goods_title,
            price_jpy=price_jpy,
            transaction_id=transaction_id,
            deliberation_id=deliberation_id,
            purchase_operation_key=key,
            wallet_operation_key="",
            local_date=local_date,
            stamp=paid_at,
            item_kind=item_kind,
            paper_like=paper_like,
            material_units=material_units,
            handoff_place_id=handoff_place_id,
            handoff_window=handoff_window,
        )
        doc.setdefault("claims", {})[claim_id] = row
        _store_doc_locked(root, doc)
    return {
        "claim_id": claim_id,
        "created": True,
        "promoted": False,
        "status": STATUS_AWAITING,
        "claim": dict(row),
    }


def cancel_market_purchase_claim(root: Path | str, claim_id: str) -> bool:
    """Drop a *pending* reservation whose debit never happened; never a paid claim."""

    cid = str(claim_id or "").strip()
    if not cid:
        return False
    path = claims_path(root)
    with _tx.state_file_lock(path):
        doc, reason = read_market_handoff_claims(root)
        if reason is not None:
            raise MarketHandoffError(reason)
        row = (doc.get("claims") or {}).get(cid)
        if not isinstance(row, dict):
            return False
        if str(row.get("status") or "") != STATUS_PENDING_PAYMENT:
            return False
        # A reservation the single wallet really paid is a claimable good, not a
        # failed intent: never drop its identity (or its pinned wallet proof).
        paid, _entry = _wallet_purchase_fact(root, row)
        if paid is True:
            return False
        doc["claims"].pop(cid, None)
        _store_doc_locked(root, doc)
    return True


def _wallet_purchase_fact(
    root: Path | str, claim: Mapping[str, Any]
) -> tuple[Optional[bool], Optional[dict[str, Any]]]:
    """Did the single v03 wallet really debit this exact purchase?

    ``True``  -- a matching ``INDEPENDENT_PURCHASE_DEBIT`` exists; paid.
    ``False`` -- the wallet is readable and has no such debit; not paid.
    ``None``  -- the wallet cannot be read; payment unknown, so fail closed.

    Matching uses the stored wallet operation key and amount only.  It never
    guesses from an old transaction's title, so unrelated purchases can never be
    mistaken for this market good.
    """

    wallet_key = str(claim.get("wallet_operation_key") or "").strip()
    if not wallet_key:
        return None, None
    try:
        expected = int(claim.get("expected_amount_jpy") or claim.get("price_jpy") or 0)
    except (TypeError, ValueError):
        expected = 0
    try:
        state, reason = _eco.read_stored_ecology_zero_write(root)
    except Exception:  # noqa: BLE001 - an unreadable wallet is not proof of payment
        return None, None
    if reason is not None:
        return None, None
    economy = state.get("economy") if isinstance(state.get("economy"), Mapping) else {}
    credits = economy.get("market_handoff_credits")
    if isinstance(credits, Mapping):
        credit = credits.get(wallet_key)
        if isinstance(credit, Mapping):
            # The wallet pinned this exact debit in the same commit it happened,
            # outside the rolling 256-entry ledger window.  Identity is the
            # operation key alone; the amount is carried for audit, not guessed.
            try:
                credited = int(credit.get("amount_cents") or 0)
            except (TypeError, ValueError):
                credited = 0
            return True, {
                "operation_key": wallet_key,
                "entry_kind": "INDEPENDENT_PURCHASE_DEBIT",
                "amount_cents": credited or expected,
                "transaction_id": str(credit.get("transaction_id") or ""),
                "occurred_at": str(credit.get("occurred_at") or ""),
                "source": "market_handoff_credit",
            }
    for entry in economy.get("ledger_entries") or []:
        if not isinstance(entry, Mapping):
            continue
        if str(entry.get("operation_key") or "") != wallet_key:
            continue
        if str(entry.get("entry_kind") or "") != "INDEPENDENT_PURCHASE_DEBIT":
            continue
        try:
            amount = int(entry.get("amount_cents") or 0)
        except (TypeError, ValueError):
            continue
        if expected and amount != expected:
            continue
        return True, dict(entry)
    return False, None


def _is_paid_claim(root: Path | str, claim: Mapping[str, Any]) -> Optional[bool]:
    status = str(claim.get("status") or "")
    if status in (STATUS_AWAITING, STATUS_HANDED_OVER):
        return True
    if status == STATUS_PENDING_PAYMENT:
        paid, _entry = _wallet_purchase_fact(root, claim)
        return paid
    return False


def find_market_claim(
    root: Path | str,
    *,
    claim_id: Optional[str] = None,
    purchase_operation_key: Optional[str] = None,
    wish_id: Optional[str] = None,
    stall_code: Optional[str] = None,
) -> Optional[dict[str, Any]]:
    doc, reason = read_market_handoff_claims(root)
    if reason is not None:
        return None
    claims = doc.get("claims") or {}
    cid = str(claim_id or "").strip()
    if cid and cid in claims:
        return dict(claims[cid])
    key = str(purchase_operation_key or "").strip()
    if key:
        for row in claims.values():
            if str(row.get("purchase_operation_key") or "") == key:
                return dict(row)
    wish = str(wish_id or "").strip()
    code = str(stall_code or "").strip()
    for row in claims.values():
        if wish and str(row.get("wish_id") or "") == wish:
            if not code or str(row.get("stall_code") or "") == code:
                return dict(row)
    if code:
        for row in claims.values():
            if str(row.get("stall_code") or "") == code:
                return dict(row)
    return None


def market_handoff_status(
    root: Path | str, *, wish_id: Optional[str] = None, stall_code: Optional[str] = None
) -> list[dict[str, Any]]:
    doc, _reason = read_market_handoff_claims(root)
    out: list[dict[str, Any]] = []
    for row in (doc.get("claims") or {}).values():
        if wish_id and str(row.get("wish_id") or "") != str(wish_id):
            continue
        if stall_code and str(row.get("stall_code") or "") != str(stall_code):
            continue
        out.append(dict(row))
    return out


def read_market_pickup_opportunities(
    root: Path | str, *, now_iso: Optional[str] = None
) -> list[dict[str, Any]]:
    """Zero-write list of paid market goods she could pick up *right now*.

    An opportunity only exists while all of these are real facts: the claim is
    still ``awaiting_pickup``, she is genuinely standing in the open street-corner
    market, and a container she is carrying has a free slot.  Nothing is written
    and no object is created -- this is the read side the daily collector uses to
    offer the ordinary optional act "pick up the one already paid for".
    """

    doc, reason = read_market_handoff_claims(root)
    if reason is not None:
        return []
    awaiting: list[dict[str, Any]] = []
    for row in (doc.get("claims") or {}).values():
        if not isinstance(row, Mapping):
            continue
        status = str(row.get("status") or "")
        if status == STATUS_AWAITING:
            awaiting.append(dict(row))
        elif status == STATUS_PENDING_PAYMENT:
            # A reservation only counts once the single wallet shows the debit.
            # Unknown payment is never offered, so nothing can be handed over
            # without proof that it was actually paid for.
            if _is_paid_claim(root, row) is True:
                awaiting.append(dict(row))
    if not awaiting:
        return []
    ok_presence, _reason_code, place = _handoff_presence(root, now_iso)
    if not ok_presence:
        return []
    try:
        space = _matter.read_matter_space_view(root, now_iso=now_iso)
    except Exception:  # noqa: BLE001 - an unreadable matter space offers no option
        return []
    containers = [row for row in _carried_containers(space) if _has_free_slot(row)]
    if not containers:
        return []
    # Never offer more pickups than there are real free slots: making room is what
    # unlocks the next one, so the option list cannot promise more than it can hand over.
    free_slots = sum(
        int(row.get("capacity_slots") or 0) - int(row.get("occupancy") or 0)
        for row in containers
    )
    if free_slots <= 0:
        return []
    container = containers[0]
    container_id = str(container.get("object_id") or "")
    out: list[dict[str, Any]] = []
    for row in sorted(awaiting, key=lambda item: str(item.get("claim_id") or ""))[:free_slots]:
        out.append({
            "claim_id": str(row.get("claim_id") or ""),
            "stall_code": str(row.get("stall_code") or ""),
            "goods_title": str(row.get("goods_title") or "集市小物"),
            "item_kind": str(row.get("item_kind") or "everyday"),
            "carrier_id": container_id,
            "carrier_label_cn": str(container.get("label_cn") or container_id),
            "handoff_place_id": HANDOFF_PLACE_ID,
            "handoff_window": HANDOFF_WINDOW,
            "subject_place_id": place,
        })
    return out


def _update_claim(root: Path | str, claim_id: str, **patch: Any) -> Optional[dict[str, Any]]:
    path = claims_path(root)
    with _tx.state_file_lock(path):
        doc, reason = read_market_handoff_claims(root)
        if reason is not None:
            raise MarketHandoffError(reason)
        row = (doc.get("claims") or {}).get(claim_id)
        if not isinstance(row, dict):
            return None
        row.update({key: value for key, value in patch.items()})
        _store_doc_locked(root, doc)
        return dict(row)


def _release_wallet_credit(root: Path | str, claim: Mapping[str, Any]) -> None:
    """Drop the wallet's pinned proof once the good is actually in hand.

    Best effort: a failed release leaves a small stale proof, never a duplicate
    good or a second charge.  Claims created without a pre-debit reservation have
    no wallet key and simply skip this.
    """

    key = str(claim.get("wallet_operation_key") or "").strip()
    if not key:
        return
    try:
        _eco.release_market_handoff_credit(root, wallet_operation_key=key)
    except Exception:  # noqa: BLE001 - hand-off already happened; release is bookkeeping
        pass


def _handoff_presence(root: Path | str, now_iso: Optional[str]) -> tuple[bool, str, Optional[str]]:
    """Is she really standing in the real, currently-open street-corner market?"""

    try:
        projected = _v04.project_v04_neighborhood(
            root, has_subject_capability=True, now_iso=now_iso
        )
    except Exception:  # noqa: BLE001 - a broken world read is simply not present
        return False, REASON_MARKET_CLOSED, None
    data = projected.get("data") if isinstance(projected.get("data"), Mapping) else projected
    journey = data.get("journey") if isinstance(data.get("journey"), Mapping) else {}
    state = str(journey.get("state") or "").strip().lower()
    place = str(journey.get("current_place_id") or "").strip()
    if state in ("in_transit", "paused_at_node") and not place:
        return False, REASON_NOT_AT_STALL, None
    place = place or "home"
    public_life = data.get("public_life") if isinstance(data.get("public_life"), Mapping) else {}
    festival = public_life.get("seasonal_festival") if isinstance(public_life.get("seasonal_festival"), Mapping) else {}
    phase = str(festival.get("phase") or "").strip().lower()
    if place != HANDOFF_PLACE_ID:
        return False, REASON_NOT_AT_STALL, place
    if phase != HANDOFF_WINDOW_PHASE:
        return False, REASON_MARKET_CLOSED, place
    return True, "", place


def _carried_containers(space: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Containers she is genuinely carrying now (full or not), best first."""

    objects = space.get("objects") if isinstance(space.get("objects"), list) else []
    out: list[dict[str, Any]] = []
    for row in objects:
        if not isinstance(row, Mapping):
            continue
        if not bool(row.get("carried_on_journey")):
            continue
        if int(row.get("capacity_slots") or 0) <= 0:
            continue
        out.append(dict(row))
    defaults = getattr(_matter, "OUTING_CARRIER_DEFAULTS", {}) or {}
    out.sort(key=lambda row: (
        0 if str(row.get("object_id") or "") in defaults else 1,
        str(row.get("object_id") or ""),
    ))
    return out


def _has_free_slot(row: Mapping[str, Any]) -> bool:
    capacity = int(row.get("capacity_slots") or 0)
    return capacity > 0 and int(row.get("occupancy") or 0) < capacity


def market_stall_stock(
    root: Path | str,
    *,
    stall_code: str,
    local_date: str,
    declared_units: Optional[int] = None,
) -> dict[str, Any]:
    """How many units of a declared-stock stall are still sellable today.

    A purchase consumes a unit the moment it becomes a real paid claim: a claim
    is created only after the v03 wallet recorded a ``purchase_transaction_id``,
    and it keeps counting whether the good is still ``awaiting_pickup`` or was
    already handed over.  Replaying the same purchase therefore never consumes a
    second unit (the claim id is stable), and a paid-but-uncollected unit cannot
    be sold to another buy.  Read-only callers (balance, quote, selection) never
    reach this as a write -- the ledger is not touched here.

    ``declared_units=None`` (a legacy catalogue entry) keeps the old semantics:
    no finite stock, no sell-out, ``remaining_units=None``.
    """

    declared: Optional[int]
    if declared_units is None:
        declared = None
    else:
        try:
            declared = int(declared_units)
        except (TypeError, ValueError):
            declared = None
        if declared is not None and declared <= 0:
            declared = None
    if declared is None:
        return {
            "declared_units": None,
            "sold_units": 0,
            "remaining_units": None,
            "sold_out": False,
        }

    doc, reason = read_market_handoff_claims(root)
    if reason is not None:
        raise MarketHandoffError(reason)

    code = str(stall_code or "").strip()
    date = str(local_date or "").strip()
    sold = 0
    for row in (doc.get("claims") or {}).values():
        if str(row.get("stall_code") or "") != code:
            continue
        # Stock is counted per stall and *paid* local date: a payment made on an
        # earlier market day never eats the next day's declared quota.
        if str(row.get("paid_local_date") or "") != date:
            continue
        status = str(row.get("status") or "")
        if status in (STATUS_AWAITING, STATUS_HANDED_OVER):
            sold += 1
            continue
        if status == STATUS_PENDING_PAYMENT:
            paid = _is_paid_claim(root, row)
            if paid is True:
                sold += 1
            elif paid is None:
                # Cannot tell whether money moved; refusing to resell is the only
                # safe answer.  The caller turns this into a named hold.
                raise MarketHandoffError(REASON_LEDGER_UNAVAILABLE)
    remaining = max(0, declared - sold)
    return {
        "declared_units": declared,
        "sold_units": sold,
        "remaining_units": remaining,
        "sold_out": remaining <= 0,
    }


def handoff_market_purchase(
    root: Path | str,
    *,
    claim_id: Optional[str] = None,
    purchase_operation_key: Optional[str] = None,
    wish_id: Optional[str] = None,
    stall_code: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Hand one paid market good over in person; idempotent, never re-charges.

    Returns a dict with ``ok`` and ``status``.  A refusal never writes the object
    and never touches the wallet; the claim simply stays claimable.
    """

    claim = find_market_claim(
        root,
        claim_id=claim_id,
        purchase_operation_key=purchase_operation_key,
        wish_id=wish_id,
        stall_code=stall_code,
    )
    if claim is None:
        return {
            "ok": False,
            "status": "CLAIM_NOT_FOUND",
            "reason_code": REASON_CLAIM_NOT_FOUND,
            "claim_id": str(claim_id or ""),
            "object_id": None,
            "debit_jpy": 0,
        }
    cid = str(claim.get("claim_id") or "")
    status = str(claim.get("status") or "")
    if status == STATUS_HANDED_OVER:
        _release_wallet_credit(root, claim)
        return {
            "ok": True,
            "status": "ALREADY_HANDED_OVER",
            "claim_id": cid,
            "object_id": claim.get("object_id"),
            "carrier_id": claim.get("carrier_id"),
            "no_new_object": True,
            "debit_jpy": 0,
        }
    if status == STATUS_PENDING_PAYMENT:
        # The reservation survived, but its post-debit confirmation did not.  The
        # wallet -- not the gap in bookkeeping -- decides whether this is paid.
        paid, entry = _wallet_purchase_fact(root, claim)
        if paid is not True:
            return {
                "ok": False,
                "status": "AWAITING_PICKUP",
                "reason_code": (
                    REASON_PAYMENT_UNCONFIRMED if paid is False else REASON_LEDGER_UNAVAILABLE
                ),
                "claim_id": cid,
                "object_id": None,
                "debit_jpy": 0,
            }
        try:
            promoted = _update_claim(
                root, cid,
                status=STATUS_AWAITING,
                transaction_id=str(
                    (entry or {}).get("transaction_id")
                    or claim.get("transaction_id")
                    or ""
                ),
                paid_at=str(claim.get("paid_at") or (entry or {}).get("occurred_at") or ""),
                updated_at=str(now_iso or claim.get("updated_at") or ""),
            )
        except MarketHandoffError:
            return {
                "ok": False,
                "status": "AWAITING_PICKUP",
                "reason_code": REASON_LEDGER_UNAVAILABLE,
                "claim_id": cid,
                "object_id": None,
                "debit_jpy": 0,
            }
        if promoted is None:
            return {
                "ok": False,
                "status": "CLAIM_NOT_FOUND",
                "reason_code": REASON_CLAIM_NOT_FOUND,
                "claim_id": cid,
                "object_id": None,
                "debit_jpy": 0,
            }
        claim = promoted

    ok_presence, reason_code, place = _handoff_presence(root, now_iso)
    if not ok_presence:
        _update_claim(
            root, cid,
            attempts=int(claim.get("attempts") or 0) + 1,
            last_attempt_at=str(now_iso or ""),
            last_reason_code=reason_code,
            updated_at=str(now_iso or claim.get("updated_at") or ""),
        )
        return {
            "ok": False,
            "status": "AWAITING_PICKUP",
            "reason_code": reason_code,
            "claim_id": cid,
            "subject_place_id": place,
            "object_id": None,
            "debit_jpy": 0,
        }

    object_id = str(claim.get("object_id") or _object_id_for(cid))
    try:
        space = _matter.read_matter_space_view(root, now_iso=now_iso)
    except Exception as exc:  # noqa: BLE001
        return {
            "ok": False,
            "status": "AWAITING_PICKUP",
            "reason_code": REASON_REFUSED,
            "claim_id": cid,
            "detail": f"{type(exc).__name__}",
            "object_id": None,
            "debit_jpy": 0,
        }

    existing_rows = {
        str(row.get("object_id") or ""): row
        for row in (space.get("objects") or [])
        if isinstance(row, Mapping)
    }
    existing = existing_rows.get(object_id)
    if isinstance(existing, Mapping):
        # The object already landed in an earlier attempt whose bookkeeping was
        # interrupted.  Reconcile to that one object; never create a second.
        carrier_id = str(existing.get("parent_id") or "")
        _update_claim(
            root, cid,
            status=STATUS_HANDED_OVER,
            object_id=object_id,
            carrier_id=carrier_id,
            handed_over_at=str(now_iso or ""),
            object_present=True,
            last_reason_code=None,
            updated_at=str(now_iso or claim.get("updated_at") or ""),
        )
        _release_wallet_credit(root, claim)
        return {
            "ok": True,
            "status": "HANDED_OVER",
            "reconciled": True,
            "claim_id": cid,
            "object_id": object_id,
            "carrier_id": carrier_id,
            "no_new_object": True,
            "debit_jpy": 0,
        }

    all_containers = _carried_containers(space)
    if not all_containers:
        _update_claim(
            root, cid,
            attempts=int(claim.get("attempts") or 0) + 1,
            last_attempt_at=str(now_iso or ""),
            last_reason_code=REASON_NO_CARRIER,
            updated_at=str(now_iso or claim.get("updated_at") or ""),
        )
        return {
            "ok": False,
            "status": "AWAITING_PICKUP",
            "reason_code": REASON_NO_CARRIER,
            "claim_id": cid,
            "object_id": None,
            "debit_jpy": 0,
        }
    usable = [row for row in all_containers if _has_free_slot(row)]
    if not usable:
        _update_claim(
            root, cid,
            attempts=int(claim.get("attempts") or 0) + 1,
            last_attempt_at=str(now_iso or ""),
            last_reason_code=REASON_NO_ROOM,
            updated_at=str(now_iso or claim.get("updated_at") or ""),
        )
        return {
            "ok": False,
            "status": "AWAITING_PICKUP",
            "reason_code": REASON_NO_ROOM,
            "claim_id": cid,
            "object_id": None,
            "debit_jpy": 0,
        }
    container = usable[0]
    container_id = str(container.get("object_id") or "")
    container_label = str(container.get("label_cn") or container_id)

    body = {
        "intent_cn": f"在街角集市接过{claim.get('goods_title') or '小物'}，放进{container_label}",
        "steps": [{
            "op": "INTRODUCE_ITEM",
            "object_id": object_id,
            "label_cn": str(claim.get("goods_title") or "集市小物")[:60],
            "item_kind": str(claim.get("item_kind") or "everyday"),
            "paper_like": bool(claim.get("paper_like")),
            "material_units": max(1, int(claim.get("material_units") or 1)),
            "target_parent_id": container_id,
            "placement_relation": "inside",
        }],
        "operation_key": f"mkt_handoff_{cid}_{container_id}"[:120],
        "expected_revision": int(space.get("revision") or 0),
    }
    try:
        receipt = _matter.compose_open_act(
            root, body, actor_side="subject", now_iso=now_iso
        )
    except _matter.V08MatterError as exc:
        reason = str(exc.reason_code or REASON_REFUSED)
        mapped = {
            "CAPACITY_FULL": REASON_NO_ROOM,
            "INVALID_CONTAINMENT": REASON_NO_CARRIER,
            "INVALID_TARGET": REASON_NO_CARRIER,
            "REVISION_CONFLICT": REASON_RETRY,
        }.get(reason, REASON_REFUSED)
        _update_claim(
            root, cid,
            attempts=int(claim.get("attempts") or 0) + 1,
            last_attempt_at=str(now_iso or ""),
            last_reason_code=mapped,
            updated_at=str(now_iso or claim.get("updated_at") or ""),
        )
        return {
            "ok": False,
            "status": "AWAITING_PICKUP",
            "reason_code": mapped,
            "claim_id": cid,
            "detail": str(exc.message or "")[:160],
            "object_id": None,
            "debit_jpy": 0,
        }

    step_results = receipt.get("step_results") if isinstance(receipt.get("step_results"), list) else []
    landed = step_results[0] if step_results and isinstance(step_results[0], Mapping) else {}
    landed_id = str(landed.get("object_id") or object_id)
    handed = _update_claim(
        root, cid,
        status=STATUS_HANDED_OVER,
        object_id=landed_id,
        carrier_id=container_id,
        handed_over_at=str(now_iso or ""),
        object_present=True,
        last_reason_code=None,
        updated_at=str(now_iso or claim.get("updated_at") or ""),
    )
    _release_wallet_credit(root, handed or claim)
    return {
        "ok": True,
        "status": "HANDED_OVER",
        "claim_id": cid,
        "object_id": landed_id,
        "carrier_id": container_id,
        "carrier_label_cn": container_label,
        "handoff_place_id": HANDOFF_PLACE_ID,
        "handoff_window": HANDOFF_WINDOW,
        "no_new_object": False,
        "debit_jpy": 0,
        "claim": dict(handed or {}),
    }


__all__ = [
    "HANDOFF_PLACE_ID",
    "HANDOFF_WINDOW",
    "MARKET_HANDOFF_FILENAME",
    "MARKET_HANDOFF_SCHEMA",
    "MarketHandoffError",
    "REASON_CLAIM_PENDING",
    "REASON_PAYMENT_UNCONFIRMED",
    "STATUS_PENDING_PAYMENT",
    "STATUS_AWAITING",
    "STATUS_HANDED_OVER",
    "cancel_market_purchase_claim",
    "claims_path",
    "find_market_claim",
    "handoff_market_purchase",
    "market_handoff_status",
    "market_stall_stock",
    "read_market_handoff_claims",
    "read_market_pickup_opportunities",
    "register_market_purchase_claim",
    "reserve_market_purchase_claim",
]
