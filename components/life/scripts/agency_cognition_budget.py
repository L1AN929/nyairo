"""LPC0B sections 23/24/25/51: the real cognition budget.

Authority: the order requires an actual budget system (calls/hour, calls/day, input tokens,
output tokens, provider-reported usage, and cost only when the provider reports it), an
emergency hard cap that guards against code bugs, and caps that are *derived from measured
shadow traffic* rather than invented up front.

Cost policy: if the provider reports a cost we record it; if it does not we record
`UNKNOWN`.  No dollar figure is ever fabricated (order section 23).

The ledger is append-only JSONL plus an atomically replaced snapshot, under the Life
Runtime's own state root, so it survives a restart and can be read by the soak monitor.
Crash honesty (LPC0B-R2)
------------------------
A reservation whose process died between "reserved" and a known outcome must not be silently
closed as OK or as PROVIDER_ERROR: it is recorded as ``SEND_STATE_UNKNOWN``, so the ledger shows
the call as *possibly billed but unknowable*.  A result that arrived after its own deadline is
closed as ``LATE_DISCARDED`` -- it was paid for, and it was thrown away.
"""
from __future__ import annotations

import json
import os
import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Mapping, Optional

BJT = timezone(timedelta(hours=8))

COST_UNKNOWN = "UNKNOWN"

#: Statuses a reservation can end in.
OUTCOME_OK = "OK"
OUTCOME_PROVIDER_ERROR = "PROVIDER_ERROR"
OUTCOME_SCHEMA_REJECT = "SCHEMA_REJECT"
OUTCOME_STALE = "STALE"
OUTCOME_BUDGET_EXHAUSTED = "BUDGET_EXHAUSTED"
OUTCOME_NOT_CONFIGURED = "NOT_CONFIGURED"
OUTCOME_NOT_CONFIGURED = "NOT_CONFIGURED"
#: LPC0B-R2 Gap 2: the transport returned after its deadline; paid for, discarded.
OUTCOME_LATE_DISCARDED = "LATE_DISCARDED"
#: LPC0B-R2 Gap 1: reserved, then the process died before any outcome was knowable.
OUTCOME_SEND_STATE_UNKNOWN = "SEND_STATE_UNKNOWN"

class BudgetExhausted(RuntimeError):
    """Refused before any provider call.  Not a model choice."""

    def __init__(self, scope: str, detail: str) -> None:
        super().__init__(f"BUDGET_EXHAUSTED:{scope}: {detail}")
        self.scope = scope


@dataclass
class Reservation:
    reservation_id: str
    request_key: str
    reserved_at: str
    hour_bucket: str
    day_bucket: str
    granted: bool = True
    outcome: Optional[str] = None
    settled_at: Optional[str] = None
    input_tokens: Optional[int] = None
    output_tokens: Optional[int] = None
    total_tokens: Optional[int] = None
    cost_usd: Any = None
    latency_ms: Optional[int] = None
    detail: Optional[str] = None


def _now_iso() -> str:
    return datetime.now(BJT).isoformat(timespec="seconds")


def _bucket_hour() -> str:
    return datetime.now(BJT).strftime("%Y-%m-%dT%H")


def _bucket_day() -> str:
    return datetime.now(BJT).strftime("%Y-%m-%d")


class CognitionBudget:
    """Token/call budget with an emergency hard cap that is always enforced."""

    def __init__(
        self,
        directory: Path | str,
        *,
        max_calls_per_hour: Optional[int] = None,
        max_calls_per_day: Optional[int] = None,
        max_input_tokens_per_day: Optional[int] = None,
        max_output_tokens_per_day: Optional[int] = None,
        emergency_max_calls_per_hour: int = 60,
        emergency_max_calls_per_day: int = 240,
        concurrency: int = 1,
    ) -> None:
        self.dir = Path(directory)
        self.ledger_path = self.dir / "cognition_budget_ledger.jsonl"
        self.snapshot_path = self.dir / "cognition_budget.json"
        self.max_calls_per_hour = max_calls_per_hour
        self.max_calls_per_day = max_calls_per_day
        self.max_input_tokens_per_day = max_input_tokens_per_day
        self.max_output_tokens_per_day = max_output_tokens_per_day
        self.emergency_max_calls_per_hour = int(emergency_max_calls_per_hour)
        self.emergency_max_calls_per_day = int(emergency_max_calls_per_day)
        self.concurrency = int(concurrency)
        self._counters: dict[str, dict[str, int]] = {}
        self._unknown_request_keys: set[str] = set()
        self._unknown_accounted: set[str] = set()
        self._reservation_by_key: dict[str, str] = {}
        self._settled_request_keys: set[str] = set()
        self._ledger_lock = threading.RLock()
        self._load()

    # -- persistence -----------------------------------------------------------------

    def _load(self) -> None:
        try:
            self._rebuild_counters()
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise RuntimeError("COGNITION_BUDGET_LEDGER_CORRUPT") from exc

    def _rebuild_counters(self) -> None:
        """Rebuild ceiling counters idempotently from reservations and unknown-only attempts."""
        self._counters.clear()
        reservations: list[Mapping[str, Any]] = []
        reserved_keys: set[str] = set()
        unknown: dict[str, Mapping[str, Any]] = {}
        try:
            lines = self.ledger_path.read_text(encoding="utf-8").splitlines()
        except FileNotFoundError:
            return
        for line in lines:
            if not line.strip():
                continue
            row = json.loads(line)
            event = row.get("event")
            if event == "reserve":
                reservations.append(row)
                reserved_keys.add(str(row.get("request_key") or ""))
            elif event == "unknown_send_state":
                unknown[str(row.get("request_key") or "")] = row
            elif event == "settle":
                request_key = str(row.get("request_key") or "")
                if row.get("outcome") not in (OUTCOME_SEND_STATE_UNKNOWN, OUTCOME_LATE_DISCARDED):
                    unknown.pop(request_key, None)
        self._reservation_by_key = {}
        for row in reservations:
            self._reservation_by_key.setdefault(str(row.get("request_key") or ""),
                                                str(row.get("reservation_id") or ""))
        settled_keys = {str(row.get("request_key") or "") for line in lines if line.strip()
                        for row in [json.loads(line)] if row.get("event") == "settle"
                        and row.get("outcome") not in (OUTCOME_SEND_STATE_UNKNOWN,
                                                        OUTCOME_LATE_DISCARDED)}
        self._settled_request_keys = settled_keys
        self._unknown_request_keys = set(unknown)
        self._unknown_accounted = {key for key, row in unknown.items()
                                   if not row.get("reservation_exists") and key not in reserved_keys}
        rows = [row for row in reservations
                if str(row.get("request_key") or "") not in settled_keys
                and str(row.get("request_key") or "") not in unknown]
        rows += [row for key, row in unknown.items() if key not in reserved_keys
                 and not row.get("reservation_exists")]
        for row in rows:
            hour = str(row.get("hour_bucket") or "")
            day = str(row.get("day_bucket") or "")
            for bucket in (hour, day):
                self._counters.setdefault(bucket, {"calls": 0, "input_tokens": 0, "output_tokens": 0})
            self._counters[hour]["calls"] += 1
            self._counters[day]["calls"] += 1
        for line in lines:
            if not line.strip():
                continue
            row = json.loads(line)
            if row.get("event") != "settle" or row.get("outcome") in (
                    OUTCOME_SEND_STATE_UNKNOWN, OUTCOME_LATE_DISCARDED):
                continue
            day = str(row.get("day_bucket") or "")
            self._counters.setdefault(day, {"calls": 0, "input_tokens": 0, "output_tokens": 0})
            for name in ("input_tokens", "output_tokens"):
                if isinstance(row.get(name), int):
                    self._counters[day][name] += row[name]

    def _apply(self, row: Mapping[str, Any]) -> None:
        hour = str(row.get("hour_bucket") or "")
        day = str(row.get("day_bucket") or "")
        for bucket in (hour, day):
            self._counters.setdefault(bucket, {"calls": 0, "input_tokens": 0, "output_tokens": 0})
        if row.get("event") == "unknown_send_state":
            request_key = str(row.get("request_key") or "")
            if request_key and request_key not in self._unknown_request_keys:
                self._unknown_request_keys.add(request_key)
                if (row.get("reservation_id") is None
                        and not row.get("reservation_exists")
                        and request_key not in self._unknown_accounted):
                    self._counters[hour]["calls"] += 1
                    self._counters[day]["calls"] += 1
                    self._unknown_accounted.add(request_key)
            return
        if row.get("event") == "reserve":
            reservation_id = str(row.get("reservation_id") or "")
            request_key = str(row.get("request_key") or "")
            if request_key and reservation_id:
                self._reservation_by_key[request_key] = reservation_id
        if row.get("event") == "settle":
            settled_key = str(row.get("request_key") or "")
            self._unknown_request_keys.discard(settled_key)
            if row.get("outcome") not in (OUTCOME_SEND_STATE_UNKNOWN, OUTCOME_LATE_DISCARDED):
                self._settled_request_keys.add(settled_key)
        if row.get("event") != "settle" and not row.get("granted"):
            return
        if row.get("event") == "reserve":
            # Reservations count against ceilings even before a provider result settles.
            self._counters[hour]["calls"] += 1
            self._counters[day]["calls"] += 1
            return
        if row.get("event") != "settle":
            return
        # Settlement updates token usage only; it must not count a second call.
        for name, key in (("input_tokens", "input_tokens"), ("output_tokens", "output_tokens")):
            value = row.get(key)
            if isinstance(value, int):
                self._counters[day][name] += value

    def _append(self, row: Mapping[str, Any]) -> None:
        with self._ledger_lock:
            self._append_locked(row)

    def _append_locked(self, row: Mapping[str, Any]) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        try:
            with self.ledger_path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(dict(row), ensure_ascii=False, separators=(",", ":")) + "\n")
                handle.flush()
                os.fsync(handle.fileno())
        except OSError as exc:
            raise RuntimeError("COGNITION_BUDGET_LEDGER_WRITE_FAILED") from exc
        self._apply(row)
        self._write_snapshot()

    def _write_snapshot(self) -> None:
        doc = json.dumps(self.snapshot(), indent=2, ensure_ascii=False) + "\n"
        tmp = self.snapshot_path.with_name(f".{self.snapshot_path.name}.tmp.{uuid.uuid4().hex}")
        try:
            with tmp.open("w", encoding="utf-8") as handle:
                handle.write(doc)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp, self.snapshot_path)
        except OSError as exc:
            raise RuntimeError("COGNITION_BUDGET_SNAPSHOT_WRITE_FAILED") from exc

    # -- accounting ------------------------------------------------------------------

    def _count(self, bucket: str, key: str) -> int:
        return int(self._counters.get(bucket, {}).get(key, 0))

    def snapshot(self) -> dict[str, Any]:
        hour, day = _bucket_hour(), _bucket_day()
        h = self._counters.get(hour, {"calls": 0, "input_tokens": 0, "output_tokens": 0})
        d = self._counters.get(day, {"calls": 0, "input_tokens": 0, "output_tokens": 0})
        return {
            "schema": "lpc0b.cognition_budget.v1",
            "at": _now_iso(),
            "hour_bucket": hour, "day_bucket": day,
            "calls_this_hour": h["calls"], "calls_today": d["calls"],
            "input_tokens_today": d["input_tokens"], "output_tokens_today": d["output_tokens"],
            "limits": {
                "max_calls_per_hour": self.max_calls_per_hour,
                "max_calls_per_day": self.max_calls_per_day,
                "max_input_tokens_per_day": self.max_input_tokens_per_day,
                "max_output_tokens_per_day": self.max_output_tokens_per_day,
                "emergency_max_calls_per_hour": self.emergency_max_calls_per_hour,
                "emergency_max_calls_per_day": self.emergency_max_calls_per_day,
                "concurrency": self.concurrency,
            },
            "cost_policy": "provider-reported cost only; otherwise UNKNOWN",
        }

    def check(self) -> dict[str, Any]:
        """Raise BudgetExhausted if a provider call must not be made right now."""
        hour, day = _bucket_hour(), _bucket_day()
        ch, cd = self._count(hour, "calls"), self._count(day, "calls")
        if ch >= self.emergency_max_calls_per_hour:
            raise BudgetExhausted("emergency_hour", f"{ch} >= {self.emergency_max_calls_per_hour}")
        if cd >= self.emergency_max_calls_per_day:
            raise BudgetExhausted("emergency_day", f"{cd} >= {self.emergency_max_calls_per_day}")
        if self.max_calls_per_hour is not None and ch >= self.max_calls_per_hour:
            raise BudgetExhausted("calls_per_hour", f"{ch} >= {self.max_calls_per_hour}")
        if self.max_calls_per_day is not None and cd >= self.max_calls_per_day:
            raise BudgetExhausted("calls_per_day", f"{cd} >= {self.max_calls_per_day}")
        if self.max_input_tokens_per_day is not None and self._count(day, "input_tokens") >= self.max_input_tokens_per_day:
            raise BudgetExhausted("input_tokens_per_day", f"{self._count(day, 'input_tokens')}")
        if self.max_output_tokens_per_day is not None and self._count(day, "output_tokens") >= self.max_output_tokens_per_day:
            raise BudgetExhausted("output_tokens_per_day", f"{self._count(day, 'output_tokens')}")
        return {"granted": True, "calls_this_hour": ch, "calls_today": cd}

    def reserve(self, *, request_key: str) -> Reservation:
        with self._ledger_lock:
            if (self._reservation_by_key.get(request_key)
                    or request_key in self._settled_request_keys
                    or request_key in self._unknown_request_keys):
                raise RuntimeError("COGNITION_BUDGET_DUPLICATE_REQUEST_KEY")
            if any(row.get("event") == "reserve" and row.get("request_key") == request_key
                   for row in self._read_ledger_rows()):
                raise RuntimeError("COGNITION_BUDGET_DUPLICATE_REQUEST_KEY")
            self.check()
            reservation = Reservation(
                reservation_id=f"cres:{uuid.uuid4().hex[:16]}", request_key=request_key,
                reserved_at=_now_iso(), hour_bucket=_bucket_hour(), day_bucket=_bucket_day(),
            )
            self._append({
                "event": "reserve", "reservation_id": reservation.reservation_id,
                "request_key": request_key, "granted": True,
                "hour_bucket": reservation.hour_bucket, "day_bucket": reservation.day_bucket,
                "at": reservation.reserved_at,
            })
            return reservation

    def refuse(self, *, request_key: str, scope: str, detail: str) -> Reservation:
        reservation = Reservation(
            reservation_id=f"cres:{uuid.uuid4().hex[:16]}", request_key=request_key,
            reserved_at=_now_iso(), hour_bucket=_bucket_hour(), day_bucket=_bucket_day(),
            granted=False, outcome=OUTCOME_BUDGET_EXHAUSTED, settled_at=_now_iso(),
            detail=f"{scope}: {detail}",
        )
        self._append({
            "event": "refuse", "reservation_id": reservation.reservation_id,
            "request_key": request_key, "granted": False,
            "hour_bucket": reservation.hour_bucket, "day_bucket": reservation.day_bucket,
            "scope": scope, "detail": detail, "at": reservation.reserved_at,
        })
        return reservation


    def _read_ledger_rows(self) -> list[dict[str, Any]]:
        try:
            return [json.loads(line) for line in self.ledger_path.read_text(encoding="utf-8").splitlines()
                    if line.strip()]
        except FileNotFoundError:
            return []

    def mark_send_state_unknown(self, *, request_key: str, transport_attempt_id: Optional[str] = None,
                                detail: Optional[str] = None) -> dict[str, Any]:
        """LPC0B-R2 Gap 1: close a reservation whose outcome is unknowable.

        Written when a process died between SEND_STARTED and RESPONSE_RECEIVED.  This row is NOT
        a success and NOT an error: it records that the provider may have been paid for a call
        nobody can read back.  It never grants a retry.
        """
        with self._ledger_lock:
            if any(row.get("request_key") == request_key and row.get("event") == "unknown_send_state"
                   for row in self._read_ledger_rows()):
                return {"event": "unknown_send_state", "request_key": request_key,
                        "outcome": OUTCOME_SEND_STATE_UNKNOWN, "duplicate": True}
            reservation_id = self._reservation_by_key.get(request_key)
            reserved = next((item for item in self._read_ledger_rows()
                             if item.get("event") == "reserve" and item.get("request_key") == request_key), None)
            if reserved is not None:
                reservation_id = reserved.get("reservation_id")
            elif reservation_id is not None:
                reserved = {"reservation_id": reservation_id}
            row = {
                "event": "unknown_send_state", "reservation_id": reservation_id,
                "reservation_exists": bool(reserved),
                "request_key": request_key, "granted": False,
                "hour_bucket": _bucket_hour(), "day_bucket": _bucket_day(),
                "outcome": OUTCOME_SEND_STATE_UNKNOWN,
                "transport_attempt_id": transport_attempt_id,
                "detail": detail, "at": _now_iso(),
            }
            self._append(row)
            if reserved is None:
                bucket = row["hour_bucket"]
                day = row["day_bucket"]
                self._unknown_accounted.add(request_key)
                self._counters.setdefault(bucket, {"calls": 0, "input_tokens": 0, "output_tokens": 0})
                self._counters.setdefault(day, {"calls": 0, "input_tokens": 0, "output_tokens": 0})
                self._counters[bucket]["calls"] += 1
                self._counters[day]["calls"] += 1
                self._write_snapshot()
            return row

    def settle(self, reservation: Reservation, *, outcome: str, result: Any = None,
               detail: Optional[str] = None) -> Reservation:
        with self._ledger_lock:
            rows = self._read_ledger_rows()
            if any(row.get("event") == "settle" and
                   row.get("reservation_id") == reservation.reservation_id for row in rows):
                return reservation
            if not any(row.get("event") == "reserve" and
                       row.get("reservation_id") == reservation.reservation_id for row in rows):
                raise RuntimeError("COGNITION_BUDGET_RESERVATION_MISSING")
            reservation.outcome = outcome
            reservation.settled_at = _now_iso()
            reservation.detail = detail
            row: dict[str, Any] = {
                "event": "settle", "reservation_id": reservation.reservation_id,
                "request_key": reservation.request_key, "granted": False,
                "hour_bucket": reservation.hour_bucket, "day_bucket": reservation.day_bucket,
                "outcome": outcome, "detail": detail, "at": reservation.settled_at,
            }
            if result is not None:
                reservation.input_tokens = getattr(result, "input_tokens", None)
                reservation.output_tokens = getattr(result, "output_tokens", None)
                reservation.total_tokens = getattr(result, "total_tokens", None)
                reservation.latency_ms = getattr(result, "latency_ms", None)
                reported = getattr(result, "reported_cost_usd", None)
                reservation.cost_usd = reported if isinstance(reported, (int, float)) else COST_UNKNOWN
                row.update({"input_tokens": reservation.input_tokens,
                            "output_tokens": reservation.output_tokens,
                            "total_tokens": reservation.total_tokens,
                            "latency_ms": reservation.latency_ms,
                            "cost_usd": reservation.cost_usd,
                            "usage_source": getattr(result, "usage_source", None),
                            "provider": getattr(result, "provider", None),
                            "model": getattr(result, "model", None)})
            self._append(row)
            return reservation


def aggregate_ledger(path: Path | str) -> dict[str, Any]:
    """Read the ledger into the metrics the shadow report needs (order section 44)."""
    rows: list[dict[str, Any]] = []
    try:
        for line in Path(path).read_text(encoding="utf-8").splitlines():
            if line.strip():
                rows.append(json.loads(line))
    except (OSError, ValueError):
        pass
    settles = [r for r in rows if r.get("event") == "settle"]
    reserves = [r for r in rows if r.get("event") == "reserve"]
    refusals = [r for r in rows if r.get("event") == "refuse"]
    unknown_states = [r for r in rows if r.get("event") == "unknown_send_state"]
    latencies = sorted(int(r["latency_ms"]) for r in settles if isinstance(r.get("latency_ms"), int))
    in_tok = [int(r["input_tokens"]) for r in settles if isinstance(r.get("input_tokens"), int)]
    out_tok = [int(r["output_tokens"]) for r in settles if isinstance(r.get("output_tokens"), int)]

    def pct(values: list[int], q: float) -> Optional[int]:
        if not values:
            return None
        idx = min(len(values) - 1, max(0, int(round(q * (len(values) - 1)))))
        return values[idx]

    costs = [r.get("cost_usd") for r in settles]
    cost_known = [c for c in costs if isinstance(c, (int, float))]
    return {
        "provider_calls_reserved": len(reserves),
        "provider_calls_settled": len(settles),
        "provider_calls_refused": len(refusals),
        # LPC0B-R2: a reservation with no knowable outcome, and a result that arrived too late.
        "provider_calls_send_state_unknown": len(unknown_states),
        "provider_calls_late_discarded": sum(1 for r in settles
                                             if r.get("outcome") == OUTCOME_LATE_DISCARDED),
        "outcomes": {k: sum(1 for r in settles if r.get("outcome") == k)
                     for k in sorted({str(r.get("outcome")) for r in settles})},
        "input_tokens_total": sum(in_tok) or 0,
        "output_tokens_total": sum(out_tok) or 0,
        "input_tokens_p95": pct(sorted(in_tok), 0.95),
        "output_tokens_avg": (sum(out_tok) // len(out_tok)) if out_tok else None,
        "latency_ms_p50": pct(latencies, 0.50),
        "latency_ms_p95": pct(latencies, 0.95),
        "cost_usd_total": round(sum(cost_known), 6) if cost_known else COST_UNKNOWN,
        "cost_reporting": "provider_reported" if cost_known else "UNKNOWN",
    }


# ---------------------------------------------------------------------------
# Ch.94 Persisted RMB/Token Cost Honesty Ledger & power_saving_quiet
# ---------------------------------------------------------------------------

COST_HONESTY_SCHEMA = "nyairo.v09.cost_honesty_ledger.v1"
COST_HONESTY_REL_PATH: tuple[str, ...] = ("state", "v09_cost_honesty_ledger.json")
POWER_SAVING_QUIET_DAILY_BG_CAP = 2
DEFAULT_DAILY_BG_LLM_CAP = 3
MAX_COST_DAILY_BUCKETS = 45
DEFAULT_USD_TO_RMB_RATE = 7.25

# Transparent reference rates in RMB per 1,000,000 tokens when provider does not report RMB/USD.
_DEFAULT_INPUT_RMB_PER_1M = 2.0
_DEFAULT_CACHED_INPUT_RMB_PER_1M = 0.25
_DEFAULT_OUTPUT_RMB_PER_1M = 8.0

_AUTONOMOUS_BG_SOURCES: frozenset[str] = frozenset({
    "daily_living_planner",
    "daily_living_director",
    "plan_today",
    "replan_moment",
    "world_content",
    "world_director",
    "autonomous_background",
    "background",
})

_WORKSPACE_INIT_MARKER_DIRS: tuple[str, ...] = (
    "phone",
    "life",
    "world",
    "state",
    "memory",
    "governance",
    "one-day",
)

_CANONICAL_INSTANCE_SUBDIRS: frozenset[str] = frozenset({
    "one-day",
    "world-home",
    "world",
    "life",
    "body",
    "memory",
    "state",
    "phone",
    "run",
    "chiyo",
    "data",
})


def _is_empty_existing_dir(path: Path) -> bool:
    try:
        if path.is_symlink() or not path.is_dir():
            return False
        return not any(path.iterdir())
    except OSError:
        return False


def _parse_cost_now(now_iso: Optional[str] = None) -> tuple[datetime, str, str]:
    if isinstance(now_iso, str) and now_iso.strip():
        txt = now_iso.strip()
        if txt.endswith("Z") or txt.endswith("z"):
            txt = txt[:-1] + "+00:00"
        try:
            dt = datetime.fromisoformat(txt)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=BJT)
            else:
                dt = dt.astimezone(BJT)
            return dt, dt.isoformat(timespec="seconds"), dt.strftime("%Y-%m-%d")
        except ValueError:
            pass
    dt = datetime.now(BJT)
    return dt, dt.isoformat(timespec="seconds"), dt.strftime("%Y-%m-%d")


def _resolve_cost_day_root_readonly(day_root: Path | str) -> Path:
    raw = Path(str(day_root)).expanduser()
    base_p = raw if raw.is_absolute() else Path(os.path.abspath(str(raw)))
    if _is_empty_existing_dir(base_p):
        return raw
    try:
        from components.world.scripts import instance_paths as _ip
        resolved = _ip.resolve_instance_paths(raw).day_root
        if resolved != base_p:
            try:
                rel_parts = base_p.relative_to(resolved).parts
            except ValueError:
                return raw
            if not rel_parts or any(seg not in _CANONICAL_INSTANCE_SUBDIRS for seg in rel_parts):
                return raw
        return resolved
    except Exception:
        return raw


def _cost_ledger_path(resolved_root: Path) -> Path:
    return resolved_root.joinpath(*COST_HONESTY_REL_PATH)


def _has_cost_symlink(raw_root: Path, resolved_root: Path, ledger_path: Path) -> bool:
    lock_path = Path(str(ledger_path) + ".lock")
    for cand in (raw_root, resolved_root, ledger_path.parent, ledger_path, lock_path):
        try:
            if cand.is_symlink():
                return True
        except OSError:
            return True
    return False


def _is_workspace_initialized_readonly(resolved_root: Path) -> bool:
    try:
        if not resolved_root.exists() or resolved_root.is_symlink() or not resolved_root.is_dir():
            return False
    except OSError:
        return False
    for dname in _WORKSPACE_INIT_MARKER_DIRS:
        cand = resolved_root / dname
        try:
            if cand.is_dir() and not cand.is_symlink():
                return True
        except OSError:
            continue
    return False


def _read_power_saving_quiet_override_zero_write(resolved_root: Path) -> Optional[bool]:
    rm_path = resolved_root / "phone" / "v02_runtime_migration.json"
    try:
        if rm_path.is_file() and not rm_path.is_symlink():
            doc = json.loads(rm_path.read_text(encoding="utf-8"))
            if isinstance(doc, Mapping):
                if isinstance(doc.get("power_saving_quiet"), bool):
                    return bool(doc["power_saving_quiet"])
                mcfg = doc.get("mode_config")
                if isinstance(mcfg, Mapping) and isinstance(mcfg.get("power_saving_quiet"), bool):
                    return bool(mcfg["power_saving_quiet"])
    except Exception:
        pass
    return None


def _empty_cost_bucket() -> dict[str, Any]:
    return {
        "prompt_tokens": 0,
        "cached_tokens": 0,
        "completion_tokens": 0,
        "rmb": 0.0,
        "llm_calls": 0,
        "autonomous_bg_llm_calls": 0,
        "local_zero_cost_calls": 0,
        "by_source": {},
    }


def _default_cost_ledger_state() -> dict[str, Any]:
    return {
        "schema": COST_HONESTY_SCHEMA,
        "revision": 0,
        "updated_at": None,
        "power_saving_quiet": False,
        "total_prompt_tokens": 0,
        "total_cached_tokens": 0,
        "total_completion_tokens": 0,
        "total_local_zero_cost_calls": 0,
        "last_model_id": "",
        "last_source": "",
        "cost_basis": "zero_local",
        "daily_buckets": {},
    }


def _nonneg_int_or_zero(val: Any) -> int:
    if isinstance(val, bool) or val is None:
        return 0
    if isinstance(val, int):
        return max(0, val)
    if isinstance(val, float):
        return max(0, int(round(val)))
    if isinstance(val, str) and val.strip().isdigit():
        return max(0, int(val.strip()))
    return 0


def _extract_token_and_rmb_telemetry(
    usage: Optional[Mapping[str, Any]],
    *,
    model_id: str,
    source: str,
) -> dict[str, Any]:
    u = dict(usage) if isinstance(usage, Mapping) else {}
    prompt_tok = _nonneg_int_or_zero(
        u.get("prompt_tokens") if u.get("prompt_tokens") is not None else u.get("input_tokens")
    )
    comp_tok = _nonneg_int_or_zero(
        u.get("completion_tokens") if u.get("completion_tokens") is not None else u.get("output_tokens")
    )
    raw_cached = u.get("cache_read_tokens")
    if raw_cached is None:
        raw_cached = u.get("cached_tokens")
    if raw_cached is None:
        raw_cached = u.get("cache_read_input_tokens")
    if raw_cached is None:
        raw_cached = u.get("prompt_cache_hit_tokens")
    if raw_cached is None and isinstance(u.get("prompt_tokens_details"), Mapping):
        raw_cached = u["prompt_tokens_details"].get("cached_tokens")
    cached_tok = min(prompt_tok, _nonneg_int_or_zero(raw_cached))

    norm_model = str(model_id or "").strip().lower()
    norm_source = str(source or "chat").strip().lower() or "chat"
    explicit_usage_unknown = bool(u.get("usage_known") is False)
    is_local_zero = bool(
        (not explicit_usage_unknown)
        and (
            u.get("local_zero_cost") is True
            or norm_source in ("local", "deterministic", "offline", "local_zero_cost")
            or (
                usage is None
                and norm_model in ("", "local", "offline", "deterministic")
            )
            or (
                prompt_tok == 0
                and comp_tok == 0
                and u.get("cost_rmb") is None
                and u.get("reported_cost_rmb") is None
                and u.get("cost_usd") is None
                and u.get("reported_cost_usd") is None
                and (usage is None or norm_model.startswith(("local", "ollama", "offline")))
            )
        )
    )

    raw_rmb = u.get("cost_rmb") if u.get("cost_rmb") is not None else u.get("reported_cost_rmb")
    raw_usd = u.get("cost_usd") if u.get("cost_usd") is not None else u.get("reported_cost_usd")
    fx_raw = u.get("usd_to_rmb_rate")
    fx_rate = (
        float(fx_raw)
        if isinstance(fx_raw, (int, float)) and not isinstance(fx_raw, bool) and float(fx_raw) > 0
        else DEFAULT_USD_TO_RMB_RATE
    )

    usage_known = (not explicit_usage_unknown) and (is_local_zero or prompt_tok > 0 or comp_tok > 0)
    cost_known = True

    if is_local_zero:
        rmb_delta = 0.0
        basis = "zero_local"
    elif isinstance(raw_rmb, (int, float)) and not isinstance(raw_rmb, bool) and float(raw_rmb) >= 0.0:
        rmb_delta = float(raw_rmb)
        basis = "provider_reported"
    elif isinstance(raw_usd, (int, float)) and not isinstance(raw_usd, bool) and float(raw_usd) >= 0.0:
        rmb_delta = float(raw_usd) * fx_rate
        basis = "provider_reported"
    elif prompt_tok > 0 or comp_tok > 0:
        in_rate = _DEFAULT_INPUT_RMB_PER_1M
        cached_rate = _DEFAULT_CACHED_INPUT_RMB_PER_1M
        out_rate = _DEFAULT_OUTPUT_RMB_PER_1M
        if "flash" in norm_model or "mini" in norm_model or "lite" in norm_model:
            in_rate, cached_rate, out_rate = 1.0, 0.15, 4.0
        uncached_in = max(0, prompt_tok - cached_tok)
        rmb_delta = (
            (uncached_in * in_rate) + (cached_tok * cached_rate) + (comp_tok * out_rate)
        ) / 1_000_000.0
        basis = "token_rate_estimate"
    else:
        rmb_delta = 0.0
        usage_known = False
        cost_known = False
        basis = "unknown_usage"

    return {
        "prompt_tokens": prompt_tok,
        "cached_tokens": cached_tok,
        "completion_tokens": comp_tok,
        "rmb_delta": round(max(0.0, rmb_delta), 8),
        "is_local_zero_cost": is_local_zero,
        "is_autonomous_bg": (not is_local_zero) and (norm_source in _AUTONOMOUS_BG_SOURCES),
        "cost_basis": basis,
        "usage_known": usage_known,
        "cost_known": cost_known,
        "source": norm_source[:48],
        "model_id": str(model_id or "").strip()[:120],
    }


def _project_cost_ledger_view(
    state: Mapping[str, Any],
    *,
    state_exists: bool,
    now_dt: datetime,
    now_str: str,
    today_key: str,
    power_saving_override: Optional[bool] = None,
    fail_closed: bool = False,
    corrupt: bool = False,
) -> dict[str, Any]:
    if fail_closed or corrupt:
        return {
            "schema": COST_HONESTY_SCHEMA,
            "state_exists": bool(state_exists),
            "observed_at": now_str,
            "day_key": today_key,
            "prompt_tokens": 0,
            "cached_tokens": 0,
            "completion_tokens": 0,
            "total_tokens": 0,
            "cache_hit_ratio": 0.0,
            "today_rmb": 0.0,
            "rolling_30d_rmb": 0.0,
            "local_zero_cost_calls": 0,
            "total_prompt_tokens": 0,
            "total_cached_tokens": 0,
            "total_completion_tokens": 0,
            "total_local_zero_cost_calls": 0,
            "autonomous_bg_llm_calls_today": 0,
            "autonomous_bg_llm_daily_cap": POWER_SAVING_QUIET_DAILY_BG_CAP,
            "power_saving_quiet": True if fail_closed else False,
            "cost_basis": "fail_closed",
            "forget_barrier_fail_closed": bool(fail_closed),
            "corrupt": bool(corrupt),
            "zero_write": True,
            "llm_calls": 0,
        }

    buckets = state.get("daily_buckets") if isinstance(state.get("daily_buckets"), Mapping) else {}
    today_b = buckets.get(today_key) if isinstance(buckets.get(today_key), Mapping) else {}
    p_tok = _nonneg_int_or_zero(today_b.get("prompt_tokens"))
    c_tok = min(p_tok, _nonneg_int_or_zero(today_b.get("cached_tokens")))
    o_tok = _nonneg_int_or_zero(today_b.get("completion_tokens"))
    local_zero_today = _nonneg_int_or_zero(today_b.get("local_zero_cost_calls"))
    bg_calls_today = _nonneg_int_or_zero(today_b.get("autonomous_bg_llm_calls"))
    today_rmb = round(max(0.0, float(today_b.get("rmb") or 0.0)), 6)

    today_date = now_dt.date()
    rolling_30d = 0.0
    rolling_p_tok = 0
    rolling_c_tok = 0
    for d_key, b_row in buckets.items():
        if not isinstance(b_row, Mapping):
            continue
        try:
            b_date = datetime.strptime(str(d_key)[:10], "%Y-%m-%d").date()
        except ValueError:
            continue
        age_days = (today_date - b_date).days
        if 0 <= age_days < 30:
            rolling_30d += max(0.0, float(b_row.get("rmb") or 0.0))
            bp = _nonneg_int_or_zero(b_row.get("prompt_tokens"))
            bc = min(bp, _nonneg_int_or_zero(b_row.get("cached_tokens")))
            rolling_p_tok += bp
            rolling_c_tok += bc

    total_p = max(p_tok, _nonneg_int_or_zero(state.get("total_prompt_tokens")))
    total_c = min(total_p, max(c_tok, _nonneg_int_or_zero(state.get("total_cached_tokens"))))
    total_o = max(o_tok, _nonneg_int_or_zero(state.get("total_completion_tokens")))
    total_local_zero = max(
        local_zero_today,
        _nonneg_int_or_zero(state.get("total_local_zero_cost_calls")),
    )

    denom_p = p_tok if p_tok > 0 else (rolling_p_tok if rolling_p_tok > 0 else total_p)
    numer_c = c_tok if p_tok > 0 else (rolling_c_tok if rolling_p_tok > 0 else total_c)
    hit_ratio = round(numer_c / float(denom_p), 4) if denom_p > 0 else 0.0

    ps_quiet = (
        bool(power_saving_override)
        if power_saving_override is not None
        else bool(state.get("power_saving_quiet", False))
    )

    return {
        "schema": COST_HONESTY_SCHEMA,
        "state_exists": bool(state_exists),
        "revision": _nonneg_int_or_zero(state.get("revision")),
        "updated_at": state.get("updated_at"),
        "observed_at": now_str,
        "day_key": today_key,
        "prompt_tokens": p_tok,
        "cached_tokens": c_tok,
        "completion_tokens": o_tok,
        "total_tokens": p_tok + o_tok,
        "cache_hit_ratio": hit_ratio,
        "today_rmb": today_rmb,
        "rolling_30d_rmb": round(rolling_30d, 6),
        "local_zero_cost_calls": total_local_zero,
        "today_local_zero_cost_calls": local_zero_today,
        "total_prompt_tokens": total_p,
        "total_cached_tokens": total_c,
        "total_completion_tokens": total_o,
        "total_local_zero_cost_calls": total_local_zero,
        "autonomous_bg_llm_calls_today": bg_calls_today,
        "autonomous_bg_llm_daily_cap": (
            POWER_SAVING_QUIET_DAILY_BG_CAP if ps_quiet else DEFAULT_DAILY_BG_LLM_CAP
        ),
        "power_saving_quiet": ps_quiet,
        "last_model_id": str(state.get("last_model_id") or ""),
        "last_source": str(state.get("last_source") or ""),
        "cost_basis": str(state.get("cost_basis") or "zero_local"),
        "forget_barrier_fail_closed": False,
        "corrupt": False,
        "zero_write": True,
        "llm_calls": 0,
    }


def read_cost_honesty_ledger_zero_write(
    day_root: Path | str | None,
    *,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """100% zero-write reader for ``state/v09_cost_honesty_ledger.json`` (Ch.94)."""
    now_dt, now_str, today_key = _parse_cost_now(now_iso)
    if day_root is None or not str(day_root).strip():
        return _project_cost_ledger_view(
            _default_cost_ledger_state(),
            state_exists=False,
            now_dt=now_dt,
            now_str=now_str,
            today_key=today_key,
        )

    raw_root = Path(str(day_root)).expanduser()
    resolved_root = _resolve_cost_day_root_readonly(raw_root)
    ledger_path = _cost_ledger_path(resolved_root)
    if _has_cost_symlink(raw_root, resolved_root, ledger_path):
        return _project_cost_ledger_view(
            _default_cost_ledger_state(),
            state_exists=False,
            now_dt=now_dt,
            now_str=now_str,
            today_key=today_key,
            fail_closed=True,
        )

    try:
        from components.life.scripts import v02_representation_lease_forget as _rlf_cost
        barrier = _rlf_cost.load_unified_forget_barrier_readonly(resolved_root)
        if isinstance(barrier, Mapping) and bool(barrier.get("fail_closed")):
            return _project_cost_ledger_view(
                _default_cost_ledger_state(),
                state_exists=ledger_path.is_file(),
                now_dt=now_dt,
                now_str=now_str,
                today_key=today_key,
                fail_closed=True,
            )
    except Exception:
        pass

    ps_override = _read_power_saving_quiet_override_zero_write(resolved_root)
    if not ledger_path.exists():
        return _project_cost_ledger_view(
            _default_cost_ledger_state(),
            state_exists=False,
            now_dt=now_dt,
            now_str=now_str,
            today_key=today_key,
            power_saving_override=ps_override,
        )

    try:
        if not ledger_path.is_file():
            raise ValueError("not regular file")
        parsed = json.loads(ledger_path.read_text(encoding="utf-8"))
        if not isinstance(parsed, Mapping) or parsed.get("schema") != COST_HONESTY_SCHEMA:
            raise ValueError("schema mismatch")
    except Exception:
        return _project_cost_ledger_view(
            _default_cost_ledger_state(),
            state_exists=True,
            now_dt=now_dt,
            now_str=now_str,
            today_key=today_key,
            fail_closed=True,
            corrupt=True,
        )

    state = _default_cost_ledger_state()
    state.update(dict(parsed))
    return _project_cost_ledger_view(
        state,
        state_exists=True,
        now_dt=now_dt,
        now_str=now_str,
        today_key=today_key,
        power_saving_override=ps_override,
    )


def record_turn_cost_telemetry(
    day_root: Path | str | None,
    *,
    usage: Optional[Mapping[str, Any]] = None,
    model_id: str = "",
    source: str = "chat",
    power_saving_quiet: Optional[bool] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Atomically record RMB/token/cache telemetry into ``state/v09_cost_honesty_ledger.json``.

    Strictly zero-write on empty/unbootstrapped roots: writes ONLY when workspace
    foundation/phone/life/world/state directories already exist under ``day_root``.
    """
    now_dt, now_str, today_key = _parse_cost_now(now_iso)
    if day_root is None or not str(day_root).strip():
        view = _project_cost_ledger_view(
            _default_cost_ledger_state(),
            state_exists=False,
            now_dt=now_dt,
            now_str=now_str,
            today_key=today_key,
        )
        return {**view, "ok": True, "recorded": False, "reason_code": "NO_DAY_ROOT"}

    raw_root = Path(str(day_root)).expanduser()
    if _is_empty_existing_dir(raw_root):
        view = _project_cost_ledger_view(
            _default_cost_ledger_state(),
            state_exists=False,
            now_dt=now_dt,
            now_str=now_str,
            today_key=today_key,
        )
        return {**view, "ok": True, "recorded": False, "reason_code": "UNINITIALIZED_ROOT"}

    resolved_root = _resolve_cost_day_root_readonly(raw_root)
    ledger_path = _cost_ledger_path(resolved_root)
    if _has_cost_symlink(raw_root, resolved_root, ledger_path):
        view = _project_cost_ledger_view(
            _default_cost_ledger_state(),
            state_exists=False,
            now_dt=now_dt,
            now_str=now_str,
            today_key=today_key,
            fail_closed=True,
        )
        return {**view, "ok": False, "recorded": False, "reason_code": "UNSAFE_SYMLINK"}

    try:
        from components.life.scripts import v02_representation_lease_forget as _rlf_cost
        barrier = _rlf_cost.load_unified_forget_barrier_readonly(resolved_root)
        if isinstance(barrier, Mapping) and bool(barrier.get("fail_closed")):
            view = _project_cost_ledger_view(
                _default_cost_ledger_state(),
                state_exists=ledger_path.is_file(),
                now_dt=now_dt,
                now_str=now_str,
                today_key=today_key,
                fail_closed=True,
            )
            return {
                **view,
                "ok": False,
                "recorded": False,
                "reason_code": "FORGET_BARRIER_FAIL_CLOSED",
            }
    except Exception:
        pass

    if not _is_workspace_initialized_readonly(resolved_root):
        view = _project_cost_ledger_view(
            _default_cost_ledger_state(),
            state_exists=False,
            now_dt=now_dt,
            now_str=now_str,
            today_key=today_key,
        )
        return {**view, "ok": True, "recorded": False, "reason_code": "UNINITIALIZED_ROOT"}

    try:
        from components.life.scripts import state_tx_guard as _tx_guard
    except ImportError:  # pragma: no cover
        import state_tx_guard as _tx_guard  # type: ignore[no-redef]

    telemetry = _extract_token_and_rmb_telemetry(usage, model_id=model_id, source=source)
    ledger_path.parent.mkdir(parents=True, exist_ok=True)
    if _has_cost_symlink(raw_root, resolved_root, ledger_path):
        view = _project_cost_ledger_view(
            _default_cost_ledger_state(),
            state_exists=False,
            now_dt=now_dt,
            now_str=now_str,
            today_key=today_key,
            fail_closed=True,
        )
        return {**view, "ok": False, "recorded": False, "reason_code": "UNSAFE_SYMLINK"}

    with _tx_guard.state_file_lock(ledger_path):
        state = _default_cost_ledger_state()
        if ledger_path.is_file() and not ledger_path.is_symlink():
            try:
                existing_doc = json.loads(ledger_path.read_text(encoding="utf-8"))
                if isinstance(existing_doc, Mapping) and existing_doc.get("schema") == COST_HONESTY_SCHEMA:
                    state.update(dict(existing_doc))
            except Exception:
                pass

        buckets_raw = state.get("daily_buckets")
        buckets: dict[str, Any] = dict(buckets_raw) if isinstance(buckets_raw, Mapping) else {}
        cur_b_raw = buckets.get(today_key)
        cur_b = _empty_cost_bucket()
        if isinstance(cur_b_raw, Mapping):
            cur_b.update(dict(cur_b_raw))

        p_tok = telemetry["prompt_tokens"]
        c_tok = telemetry["cached_tokens"]
        o_tok = telemetry["completion_tokens"]
        rmb_delta = telemetry["rmb_delta"]

        cur_b["prompt_tokens"] = _nonneg_int_or_zero(cur_b.get("prompt_tokens")) + p_tok
        cur_b["cached_tokens"] = _nonneg_int_or_zero(cur_b.get("cached_tokens")) + c_tok
        cur_b["completion_tokens"] = _nonneg_int_or_zero(cur_b.get("completion_tokens")) + o_tok
        cur_b["rmb"] = round(max(0.0, float(cur_b.get("rmb") or 0.0)) + rmb_delta, 8)
        if telemetry["is_local_zero_cost"]:
            cur_b["local_zero_cost_calls"] = _nonneg_int_or_zero(cur_b.get("local_zero_cost_calls")) + 1
            state["total_local_zero_cost_calls"] = (
                _nonneg_int_or_zero(state.get("total_local_zero_cost_calls")) + 1
            )
        else:
            cur_b["llm_calls"] = _nonneg_int_or_zero(cur_b.get("llm_calls")) + 1
            if telemetry["is_autonomous_bg"]:
                cur_b["autonomous_bg_llm_calls"] = (
                    _nonneg_int_or_zero(cur_b.get("autonomous_bg_llm_calls")) + 1
                )

        by_src = dict(cur_b.get("by_source") or {}) if isinstance(cur_b.get("by_source"), Mapping) else {}
        src_key = telemetry["source"]
        by_src[src_key] = _nonneg_int_or_zero(by_src.get(src_key)) + 1
        cur_b["by_source"] = by_src

        buckets[today_key] = cur_b
        if len(buckets) > MAX_COST_DAILY_BUCKETS:
            for stale_k in sorted(buckets.keys())[: len(buckets) - MAX_COST_DAILY_BUCKETS]:
                buckets.pop(stale_k, None)
        state["daily_buckets"] = buckets

        state["total_prompt_tokens"] = _nonneg_int_or_zero(state.get("total_prompt_tokens")) + p_tok
        state["total_cached_tokens"] = _nonneg_int_or_zero(state.get("total_cached_tokens")) + c_tok
        state["total_completion_tokens"] = _nonneg_int_or_zero(state.get("total_completion_tokens")) + o_tok
        if isinstance(power_saving_quiet, bool):
            state["power_saving_quiet"] = power_saving_quiet
        if isinstance(usage, Mapping) and isinstance(usage.get("power_saving_quiet"), bool):
            state["power_saving_quiet"] = bool(usage["power_saving_quiet"])
        if telemetry["model_id"]:
            state["last_model_id"] = telemetry["model_id"]
        state["last_source"] = src_key
        if not telemetry["is_local_zero_cost"] or state.get("cost_basis") in (None, "", "zero_local"):
            state["cost_basis"] = telemetry["cost_basis"]
        state["revision"] = _nonneg_int_or_zero(state.get("revision")) + 1
        state["updated_at"] = now_str

        _tx_guard.atomic_write_json(ledger_path, state, sort_keys=True)
        raw_bytes = ledger_path.read_bytes()
        if b"\r\n" in raw_bytes:
            ledger_path.write_bytes(raw_bytes.replace(b"\r\n", b"\n"))

    ps_override = _read_power_saving_quiet_override_zero_write(resolved_root)
    projected = _project_cost_ledger_view(
        state,
        state_exists=True,
        now_dt=now_dt,
        now_str=now_str,
        today_key=today_key,
        power_saving_override=ps_override,
    )
    return {
        **projected,
        "ok": True,
        "recorded": True,
        "zero_write": False,
    }


def set_power_saving_quiet_mode(
    day_root: Path | str | None,
    enabled: bool,
    *,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Toggle ``power_saving_quiet`` (`<=2` autonomous background LLM calls/day) on initialized roots."""
    if not isinstance(enabled, bool):
        raise ValueError("INVALID_FIELDS: enabled must be a strict boolean")
    return record_turn_cost_telemetry(
        day_root,
        usage={"local_zero_cost": True, "power_saving_quiet": enabled},
        model_id="local",
        source="power_saving_toggle",
        power_saving_quiet=enabled,
        now_iso=now_iso,
    )
