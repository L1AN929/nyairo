#!/usr/bin/env python3
"""Sandboxed Reality Bridge Gateway for NyAiro v0.3 (Ch.09 / Ch.10 / Ch.11).

Provides an opt-in, offline-first gateway connecting external public signals to
the resident's world without ever transmitting secrets, tokens, or private text:
1. Live public weather sync (Open-Meteo HTTPS allowlist only -> updates
   ``<day_root>/world/weather_state.json`` and appends a sanitized ExternalClaim).
2. Safe RSS/Atom headline reader (HTTPS-only, private/loopback/link-local SSRF
   block, no redirects, 256 KB cap, XXE DOCTYPE/ENTITY rejection, cooldown).
3. Local calendar brief (up to 5 short upcoming items -> sanitized ExternalClaim).

Zero disk writes on GET. Pure UTF-8 LF, zero emojis, zero hardcoded pronouns.
"""
from __future__ import annotations

import copy
import hashlib
import ipaddress
import json
import os
import re
import socket
import sys
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

REPO_ROOT = Path(__file__).resolve().parents[3]
_WORLD_SCRIPTS = REPO_ROOT / "components" / "world" / "scripts"
_LIFE_SCRIPTS = REPO_ROOT / "components" / "life" / "scripts"
for _entry in (str(REPO_ROOT), str(_WORLD_SCRIPTS), str(_LIFE_SCRIPTS)):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

try:
    from components.life.scripts import state_tx_guard as _tx
except Exception:  # pragma: no cover
    import state_tx_guard as _tx  # type: ignore[no-redef]

from components.world.scripts import v03_economy_illness_bridge as _bridge

BJT = timezone(timedelta(hours=8))
GATEWAY_SCHEMA = "v03.reality.gateway.v1"
GATEWAY_FILENAME = "v03_reality_gateway.json"

MAX_CITY_LEN = 40
MAX_RSS_FEEDS = 3
MAX_CALENDAR_ITEMS = 5
MAX_FETCH_BYTES = 262144
DEFAULT_FETCH_TIMEOUT_S = 8.0
DEFAULT_COOLDOWN_MINUTES = 30
MIN_COOLDOWN_MINUTES = 10
MAX_COOLDOWN_MINUTES = 720
NEUTRAL_USER_AGENT = "NyAiro-Reality-Bridge/0.3"
OUTBOUND_PRIVACY_INVARIANT = "ZERO_PRIVATE_DATA_OUTBOUND"

OPEN_METEO_GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"
OPEN_METEO_FORECAST_URL = "https://api.open-meteo.com/v1/forecast"

_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
_XXE_RE = re.compile(rb"<!(?:DOCTYPE|ENTITY)\b", re.IGNORECASE)


class RealityGatewayError(ValueError):
    """Structured error aligned with HTTP status codes."""

    def __init__(
        self,
        reason_code: str,
        *,
        status_code: int = 400,
        details: Optional[Mapping[str, Any]] = None,
    ) -> None:
        super().__init__(reason_code)
        self.reason_code = str(reason_code)
        self.status_code = int(status_code)
        self.details = dict(details or {})


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> None:
        raise RealityGatewayError("REDIRECT_FORBIDDEN", status_code=400)


def gateway_state_path(day_root: Path | str) -> Path:
    return Path(day_root) / "phone" / GATEWAY_FILENAME


def _strip_ctrl_and_emojis(raw: Any, *, max_len: int = 80) -> str:
    if not isinstance(raw, str):
        return ""
    buf: list[str] = []
    for ch in raw:
        cat = unicodedata.category(ch)
        if cat == "So" or cat.startswith("C"):
            continue
        buf.append(ch)
    cleaned = " ".join("".join(buf).split()).strip()
    return cleaned[:max_len]


def _parse_iso(raw: Optional[str]) -> datetime:
    if isinstance(raw, str) and raw.strip():
        txt = raw.strip()
        if txt.endswith(("Z", "z")):
            txt = txt[:-1] + "+00:00"
        try:
            dt = datetime.fromisoformat(txt)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=BJT)
            return dt.astimezone(BJT).replace(microsecond=0)
        except ValueError:
            raise RealityGatewayError("INVALID_TIMESTAMP", status_code=400)
    return datetime.now(BJT).replace(microsecond=0)


def _format_iso(dt: datetime) -> str:
    return dt.astimezone(BJT).replace(microsecond=0).isoformat()


def _is_forbidden_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped is not None:
        return _is_forbidden_ip(ip_obj.ipv4_mapped)
    return (
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
        or not ip_obj.is_global
    )


def _default_dns_resolver(host: str, port: int) -> list[str]:
    infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    ips: list[str] = []
    for info in infos:
        addr = info[4][0]
        if "%" in addr:
            addr = addr.split("%", 1)[0]
        ips.append(addr)
    return ips


def validate_safe_https_url(
    raw_url: Any,
    *,
    resolve_dns: bool = True,
    resolver_fn: Optional[Callable[[str, int], Sequence[str]]] = None,
) -> str:
    """Strict HTTPS-only URL check blocking private/loopback/link-local hosts."""

    if not isinstance(raw_url, str) or not raw_url.strip():
        raise RealityGatewayError("INVALID_URL", status_code=400)
    url = raw_url.strip()
    if len(url) > 512:
        raise RealityGatewayError("INVALID_URL", status_code=400)
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme.lower() != "https":
        raise RealityGatewayError("URL_HTTPS_REQUIRED", status_code=400)
    if parsed.username or parsed.password:
        raise RealityGatewayError("URL_USERINFO_FORBIDDEN", status_code=400)
    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host:
        raise RealityGatewayError("INVALID_URL", status_code=400)
    try:
        port = parsed.port
    except ValueError:
        raise RealityGatewayError("INVALID_URL", status_code=400)
    if port not in (None, 443):
        raise RealityGatewayError("URL_PORT_FORBIDDEN", status_code=400)

    if host == "localhost" or host.endswith((".localhost", ".local", ".internal", ".arpa")):
        raise RealityGatewayError("SSRF_HOST_FORBIDDEN", status_code=400)

    # Reject literal private/loopback/link-local IPs even when resolve_dns=False
    ip_literal: Optional[ipaddress.IPv4Address | ipaddress.IPv6Address] = None
    try:
        ip_literal = ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        ip_literal = None
    if ip_literal is not None and _is_forbidden_ip(ip_literal):
        raise RealityGatewayError("SSRF_IP_FORBIDDEN", status_code=400)

    if resolve_dns:
        lookup = resolver_fn or _default_dns_resolver
        try:
            addrs = list(lookup(host, 443))
        except OSError:
            raise RealityGatewayError("DNS_RESOLUTION_FAILED", status_code=502)
        if not addrs:
            raise RealityGatewayError("DNS_RESOLUTION_FAILED", status_code=502)
        for addr in addrs:
            try:
                ip_obj = ipaddress.ip_address(str(addr).strip("[]"))
            except ValueError:
                raise RealityGatewayError("SSRF_IP_FORBIDDEN", status_code=400)
            if _is_forbidden_ip(ip_obj):
                raise RealityGatewayError("SSRF_IP_FORBIDDEN", status_code=400)

    return url


def _http_fetch_bytes(
    url: str,
    *,
    fetcher_fn: Optional[Callable[[str], bytes]] = None,
    resolver_fn: Optional[Callable[[str, int], Sequence[str]]] = None,
) -> bytes:
    safe_url = validate_safe_https_url(
        url,
        resolve_dns=(fetcher_fn is None),
        resolver_fn=resolver_fn,
    )
    if fetcher_fn is not None:
        raw = fetcher_fn(safe_url)
        if isinstance(raw, str):
            raw_bytes = raw.encode("utf-8")
        elif isinstance(raw, (bytes, bytearray)):
            raw_bytes = bytes(raw)
        else:
            raise RealityGatewayError("UPSTREAM_INVALID_RESPONSE", status_code=502)
        if len(raw_bytes) > MAX_FETCH_BYTES:
            raise RealityGatewayError("RESPONSE_TOO_LARGE", status_code=502)
        return raw_bytes

    opener = urllib.request.build_opener(_NoRedirectHandler())
    req = urllib.request.Request(
        safe_url,
        method="GET",
        headers={
            "User-Agent": NEUTRAL_USER_AGENT,
            "Accept": "application/json, application/rss+xml, application/atom+xml, application/xml, text/xml;q=0.8",
        },
    )
    try:
        with opener.open(req, timeout=DEFAULT_FETCH_TIMEOUT_S) as resp:
            chunks: list[bytes] = []
            total = 0
            while True:
                piece = resp.read(32768)
                if not piece:
                    break
                total += len(piece)
                if total > MAX_FETCH_BYTES:
                    raise RealityGatewayError("RESPONSE_TOO_LARGE", status_code=502)
                chunks.append(piece)
            return b"".join(chunks)
    except RealityGatewayError:
        raise
    except urllib.error.HTTPError as exc:
        if 300 <= exc.code < 400:
            raise RealityGatewayError("REDIRECT_FORBIDDEN", status_code=400)
        raise RealityGatewayError(f"UPSTREAM_HTTP_{exc.code}", status_code=502)
    except (urllib.error.URLError, TimeoutError, OSError):
        raise RealityGatewayError("UPSTREAM_NETWORK_ERROR", status_code=502)


def default_gateway_state() -> dict[str, Any]:
    return {
        "schema": GATEWAY_SCHEMA,
        "enabled": False,
        "weather_city": "",
        "weather_last_sync_at": None,
        "weather_last_summary": None,
        "rss_feeds": [],
        "rss_cooldown_minutes": DEFAULT_COOLDOWN_MINUTES,
        "calendar_brief": [],
        "outbound_privacy_invariant": OUTBOUND_PRIVACY_INVARIANT,
        "last_error_cn": "",
    }


def _normalize_gateway_state(raw: Any) -> dict[str, Any]:
    out = default_gateway_state()
    if not isinstance(raw, Mapping):
        return out
    out["enabled"] = bool(raw.get("enabled", False))
    out["weather_city"] = _strip_ctrl_and_emojis(raw.get("weather_city"), max_len=MAX_CITY_LEN)
    if isinstance(raw.get("weather_last_sync_at"), str) and raw["weather_last_sync_at"].strip():
        out["weather_last_sync_at"] = raw["weather_last_sync_at"].strip()[:64]
    if isinstance(raw.get("weather_last_summary"), Mapping):
        ws = raw["weather_last_summary"]
        out["weather_last_summary"] = {
            "city": _strip_ctrl_and_emojis(ws.get("city"), max_len=MAX_CITY_LEN),
            "weather_cn": _strip_ctrl_and_emojis(ws.get("weather_cn"), max_len=32),
            "temperature_c": ws.get("temperature_c") if isinstance(ws.get("temperature_c"), (int, float)) else None,
            "temperature_band_cn": _strip_ctrl_and_emojis(ws.get("temperature_band_cn"), max_len=40),
            "umbrella_needed": bool(ws.get("umbrella_needed", False)),
            "synced_at": _strip_ctrl_and_emojis(ws.get("synced_at"), max_len=64),
        }
    cooldown = raw.get("rss_cooldown_minutes", DEFAULT_COOLDOWN_MINUTES)
    if isinstance(cooldown, int) and not isinstance(cooldown, bool):
        out["rss_cooldown_minutes"] = max(MIN_COOLDOWN_MINUTES, min(MAX_COOLDOWN_MINUTES, cooldown))

    feeds_out: list[dict[str, Any]] = []
    if isinstance(raw.get("rss_feeds"), list):
        for item in raw["rss_feeds"][:MAX_RSS_FEEDS]:
            if not isinstance(item, Mapping):
                continue
            url = str(item.get("url") or "").strip()
            if not url:
                continue
            fid = _strip_ctrl_and_emojis(item.get("feed_id"), max_len=40) or hashlib.sha256(url.encode("utf-8")).hexdigest()[:10]
            label = _strip_ctrl_and_emojis(item.get("label_cn"), max_len=32) or fid
            titles = [
                _strip_ctrl_and_emojis(t, max_len=80)
                for t in (item.get("last_titles") or [])
                if _strip_ctrl_and_emojis(t, max_len=80)
            ][:3]
            feeds_out.append({
                "feed_id": fid,
                "label_cn": label,
                "url": url,
                "last_sync_at": item.get("last_sync_at") if isinstance(item.get("last_sync_at"), str) else None,
                "last_titles": titles,
            })
    out["rss_feeds"] = feeds_out

    cal_out: list[dict[str, Any]] = []
    if isinstance(raw.get("calendar_brief"), list):
        for row in raw["calendar_brief"][:MAX_CALENDAR_ITEMS]:
            if not isinstance(row, Mapping):
                continue
            ds = str(row.get("date_str") or "").strip()
            title = _strip_ctrl_and_emojis(row.get("title_cn"), max_len=48)
            if not _DATE_RE.match(ds) or not title:
                continue
            hm = str(row.get("time_hm") or "").strip()
            if hm and not _TIME_RE.match(hm):
                hm = ""
            iid = _strip_ctrl_and_emojis(row.get("item_id"), max_len=40) or hashlib.sha256(f"{ds}|{hm}|{title}".encode("utf-8")).hexdigest()[:10]
            cal_out.append({
                "item_id": iid,
                "date_str": ds,
                "time_hm": hm,
                "title_cn": title,
                "added_at": str(row.get("added_at") or "").strip()[:64],
            })
    out["calendar_brief"] = cal_out
    out["last_error_cn"] = _strip_ctrl_and_emojis(raw.get("last_error_cn"), max_len=120)
    return out


def read_gateway_state_zero_write(day_root: Path | str) -> dict[str, Any]:
    path = gateway_state_path(day_root)
    if not path.is_file() or path.is_symlink():
        return default_gateway_state()
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
        return _normalize_gateway_state(loaded)
    except (OSError, ValueError):
        return default_gateway_state()


def project_reality_gateway_zero_write(day_root: Path | str) -> dict[str, Any]:
    """Read-only projection safe for companion GET view (zero disk writes)."""
    return copy.deepcopy(read_gateway_state_zero_write(day_root))


def _save_gateway_state(day_root: Path | str, state: Mapping[str, Any]) -> dict[str, Any]:
    norm = _normalize_gateway_state(state)
    path = gateway_state_path(day_root)
    _tx.atomic_write_json(path, norm)
    return norm


def _wmo_to_cn_and_umbrella(code: Any, precipitation: Any, precip_prob: Any) -> tuple[str, bool]:
    wmo = int(code) if isinstance(code, (int, float)) and not isinstance(code, bool) else -1
    precip = float(precipitation) if isinstance(precipitation, (int, float)) and not isinstance(precipitation, bool) else 0.0
    prob = float(precip_prob) if isinstance(precip_prob, (int, float)) and not isinstance(precip_prob, bool) else 0.0

    if wmo == 0:
        label, rainy = "晴朗", False
    elif wmo in (1, 2):
        label, rainy = "晴间多云", False
    elif wmo == 3:
        label, rainy = "阴天多云", False
    elif wmo in (45, 48):
        label, rainy = "轻雾", False
    elif 51 <= wmo <= 57:
        label, rainy = "毛毛细雨", True
    elif 61 <= wmo <= 67 or 80 <= wmo <= 82:
        label, rainy = "小雨" if wmo in (61, 80) else "阵雨", True
    elif 71 <= wmo <= 77 or wmo in (85, 86):
        label, rainy = "降雪", True
    elif 95 <= wmo <= 99:
        label, rainy = "雷阵雨", True
    else:
        label, rainy = "微云", False

    umbrella = rainy or precip > 0.0 or prob >= 55.0
    return label, umbrella


def _build_temp_band(temp_c: Any, t_min: Any, t_max: Any) -> str:
    lo = t_min if isinstance(t_min, (int, float)) and not isinstance(t_min, bool) else temp_c
    hi = t_max if isinstance(t_max, (int, float)) and not isinstance(t_max, bool) else temp_c
    cur = temp_c if isinstance(temp_c, (int, float)) and not isinstance(temp_c, bool) else hi
    if not isinstance(cur, (int, float)):
        return "温度温和"
    feel = "寒冷" if cur < 6 else ("偏凉" if cur < 16 else ("温和" if cur < 25 else "偏暖热"))
    if isinstance(lo, (int, float)) and isinstance(hi, (int, float)):
        return f"{round(float(lo))}-{round(float(hi))} 度 {feel}"
    return f"{round(float(cur))} 度 {feel}"


def configure_reality_gateway(
    day_root: Path | str,
    payload: Mapping[str, Any],
    *,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    _parse_iso(now_iso)
    path = gateway_state_path(day_root)
    with _tx.state_file_lock(path):
        state = read_gateway_state_zero_write(day_root)
        if "enabled" in payload:
            en = payload.get("enabled")
            if not isinstance(en, bool):
                raise RealityGatewayError("INVALID_FIELDS", status_code=400, details={"invalid_fields": ["enabled"]})
            state["enabled"] = en
        if "weather_city" in payload:
            raw_city = payload.get("weather_city")
            if not isinstance(raw_city, str):
                raise RealityGatewayError("INVALID_FIELDS", status_code=400, details={"invalid_fields": ["weather_city"]})
            state["weather_city"] = _strip_ctrl_and_emojis(raw_city, max_len=MAX_CITY_LEN)
        if "rss_cooldown_minutes" in payload:
            cd = payload.get("rss_cooldown_minutes")
            if not isinstance(cd, int) or isinstance(cd, bool) or cd < MIN_COOLDOWN_MINUTES or cd > MAX_COOLDOWN_MINUTES:
                raise RealityGatewayError("INVALID_FIELDS", status_code=400, details={"invalid_fields": ["rss_cooldown_minutes"]})
            state["rss_cooldown_minutes"] = cd
        if "rss_feeds" in payload:
            raw_feeds = payload.get("rss_feeds")
            if not isinstance(raw_feeds, list) or len(raw_feeds) > MAX_RSS_FEEDS:
                raise RealityGatewayError("INVALID_FIELDS", status_code=400, details={"invalid_fields": ["rss_feeds"]})
            cleaned_feeds: list[dict[str, Any]] = []
            existing_by_url = {f["url"]: f for f in state.get("rss_feeds") or [] if isinstance(f, Mapping) and f.get("url")}
            for row in raw_feeds:
                if not isinstance(row, Mapping):
                    raise RealityGatewayError("INVALID_FIELDS", status_code=400, details={"invalid_fields": ["rss_feeds"]})
                safe_url = validate_safe_https_url(row.get("url"), resolve_dns=False)
                prev = existing_by_url.get(safe_url) or {}
                label = _strip_ctrl_and_emojis(row.get("label_cn"), max_len=32) or prev.get("label_cn") or urllib.parse.urlsplit(safe_url).netloc[:28]
                fid = _strip_ctrl_and_emojis(row.get("feed_id"), max_len=40) or prev.get("feed_id") or hashlib.sha256(safe_url.encode("utf-8")).hexdigest()[:10]
                cleaned_feeds.append({
                    "feed_id": fid,
                    "label_cn": label,
                    "url": safe_url,
                    "last_sync_at": prev.get("last_sync_at"),
                    "last_titles": list(prev.get("last_titles") or [])[:3],
                })
            state["rss_feeds"] = cleaned_feeds
        state["last_error_cn"] = ""
        saved = _save_gateway_state(day_root, state)
    return saved


def sync_live_weather(
    day_root: Path | str,
    payload: Mapping[str, Any],
    *,
    now_iso: Optional[str] = None,
    fetcher_fn: Optional[Callable[[str], bytes]] = None,
    resolver_fn: Optional[Callable[[str, int], Sequence[str]]] = None,
) -> dict[str, Any]:
    now_dt = _parse_iso(now_iso)
    now_str = _format_iso(now_dt)
    path = gateway_state_path(day_root)

    with _tx.state_file_lock(path):
        state = read_gateway_state_zero_write(day_root)
        if not state.get("enabled") and not bool(payload.get("allow_once")):
            raise RealityGatewayError("REALITY_GATEWAY_DISABLED", status_code=409)
        city = _strip_ctrl_and_emojis(payload.get("weather_city"), max_len=MAX_CITY_LEN) or state.get("weather_city") or ""
        if not city:
            raise RealityGatewayError("WEATHER_CITY_REQUIRED", status_code=400)

        geo_url = f"{OPEN_METEO_GEOCODE_URL}?name={urllib.parse.quote(city)}&count=1&language=zh&format=json"
        geo_bytes = _http_fetch_bytes(geo_url, fetcher_fn=fetcher_fn, resolver_fn=resolver_fn)
        try:
            geo_doc = json.loads(geo_bytes.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            raise RealityGatewayError("WEATHER_UPSTREAM_INVALID_JSON", status_code=502)

        results = geo_doc.get("results") if isinstance(geo_doc, Mapping) else None
        if not isinstance(results, list) or not results or not isinstance(results[0], Mapping):
            raise RealityGatewayError("WEATHER_CITY_NOT_FOUND", status_code=404)
        first = results[0]
        lat = first.get("latitude")
        lon = first.get("longitude")
        if not isinstance(lat, (int, float)) or not isinstance(lon, (int, float)):
            raise RealityGatewayError("WEATHER_COORDS_MISSING", status_code=502)
        resolved_city = _strip_ctrl_and_emojis(first.get("name"), max_len=MAX_CITY_LEN) or city

        fc_url = (
            f"{OPEN_METEO_FORECAST_URL}?latitude={float(lat):.4f}&longitude={float(lon):.4f}"
            "&current=temperature_2m,weather_code,precipitation,wind_speed_10m"
            "&daily=temperature_2m_max,temperature_2m_min,precipitation_probability_max"
            "&timezone=auto&forecast_days=1"
        )
        fc_bytes = _http_fetch_bytes(fc_url, fetcher_fn=fetcher_fn, resolver_fn=resolver_fn)
        try:
            fc_doc = json.loads(fc_bytes.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            raise RealityGatewayError("WEATHER_UPSTREAM_INVALID_JSON", status_code=502)

        current = fc_doc.get("current") if isinstance(fc_doc, Mapping) else {}
        daily = fc_doc.get("daily") if isinstance(fc_doc, Mapping) else {}
        if not isinstance(current, Mapping):
            current = {}
        if not isinstance(daily, Mapping):
            daily = {}

        t_max_list = daily.get("temperature_2m_max") if isinstance(daily.get("temperature_2m_max"), list) else []
        t_min_list = daily.get("temperature_2m_min") if isinstance(daily.get("temperature_2m_min"), list) else []
        prob_list = daily.get("precipitation_probability_max") if isinstance(daily.get("precipitation_probability_max"), list) else []

        weather_cn, umbrella = _wmo_to_cn_and_umbrella(
            current.get("weather_code"),
            current.get("precipitation"),
            prob_list[0] if prob_list else 0,
        )
        temp_c = current.get("temperature_2m")
        band_cn = _build_temp_band(
            temp_c,
            t_min_list[0] if t_min_list else None,
            t_max_list[0] if t_max_list else None,
        )

        # Write instance weather snapshot so 2D Room & Daily Living reflect live weather immediately
        weather_doc = {
            "city_cn": resolved_city,
            "weather_cn": weather_cn,
            "temperature_c": round(float(temp_c), 1) if isinstance(temp_c, (int, float)) else None,
            "temperature_band_cn": band_cn,
            "umbrella_needed": bool(umbrella),
            "observed_at": now_str,
            "source": "reality_gateway_open_meteo",
        }
        _tx.atomic_write_json(Path(day_root) / "world" / "weather_state.json", weather_doc)

        summary_obj = {
            "city": resolved_city,
            "weather_cn": weather_cn,
            "temperature_c": weather_doc["temperature_c"],
            "temperature_band_cn": band_cn,
            "umbrella_needed": bool(umbrella),
            "synced_at": now_str,
        }
        state["weather_city"] = city
        state["weather_last_sync_at"] = now_str
        state["weather_last_summary"] = summary_obj
        state["last_error_cn"] = ""
        saved = _save_gateway_state(day_root, state)

    fact_parts = [f"{resolved_city}实况：{weather_cn}", band_cn]
    if weather_doc["temperature_c"] is not None:
        fact_parts.append(f"当前约 {weather_doc['temperature_c']} 度")
    if umbrella:
        fact_parts.append("出门建议带伞")
    _bridge.push_external_fact(
        day_root,
        category="weather",
        source="reality_gateway",
        summary="，".join(fact_parts),
        observed_at=now_str,
        now_iso=now_str,
    )
    return saved


def _parse_feed_titles(xml_bytes: bytes) -> list[str]:
    if _XXE_RE.search(xml_bytes):
        raise RealityGatewayError("RSS_XXE_FORBIDDEN", status_code=400)
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError:
        raise RealityGatewayError("RSS_XML_INVALID", status_code=400)

    titles: list[str] = []
    # Support RSS 2.0 (<channel>/<item>/<title>) and Atom (<feed>/<entry>/<title>) with or without XML namespaces.
    for elem in root.iter():
        tag = elem.tag.split("}", 1)[-1].lower()
        if tag in ("item", "entry"):
            for child in list(elem):
                ctag = child.tag.split("}", 1)[-1].lower()
                if ctag == "title":
                    txt = _strip_ctrl_and_emojis("".join(child.itertext()), max_len=80)
                    if txt and txt not in titles:
                        titles.append(txt)
                    break
        if len(titles) >= 3:
            break
    if not titles:
        raise RealityGatewayError("RSS_EMPTY_TITLES", status_code=400)
    return titles[:3]


def sync_rss_feed(
    day_root: Path | str,
    payload: Mapping[str, Any],
    *,
    now_iso: Optional[str] = None,
    fetcher_fn: Optional[Callable[[str], bytes]] = None,
    resolver_fn: Optional[Callable[[str, int], Sequence[str]]] = None,
) -> dict[str, Any]:
    now_dt = _parse_iso(now_iso)
    now_str = _format_iso(now_dt)
    path = gateway_state_path(day_root)

    with _tx.state_file_lock(path):
        state = read_gateway_state_zero_write(day_root)
        if not state.get("enabled") and not bool(payload.get("allow_once")):
            raise RealityGatewayError("REALITY_GATEWAY_DISABLED", status_code=409)

        feeds = list(state.get("rss_feeds") or [])
        feed_id = _strip_ctrl_and_emojis(payload.get("feed_id"), max_len=40)
        raw_url = payload.get("feed_url") or payload.get("url")
        target_idx = -1
        target_url = ""
        target_label = _strip_ctrl_and_emojis(payload.get("label_cn"), max_len=32)

        if feed_id:
            for idx, item in enumerate(feeds):
                if item.get("feed_id") == feed_id:
                    target_idx = idx
                    target_url = str(item.get("url") or "")
                    if not target_label:
                        target_label = str(item.get("label_cn") or feed_id)
                    break
            if target_idx < 0:
                raise RealityGatewayError("RSS_FEED_NOT_FOUND", status_code=404)
        elif raw_url:
            target_url = validate_safe_https_url(
                raw_url,
                resolve_dns=(fetcher_fn is None),
                resolver_fn=resolver_fn,
            )
            for idx, item in enumerate(feeds):
                if item.get("url") == target_url:
                    target_idx = idx
                    if not target_label:
                        target_label = str(item.get("label_cn") or "")
                    break
            if target_idx < 0:
                if len(feeds) >= MAX_RSS_FEEDS:
                    raise RealityGatewayError("RSS_FEED_LIMIT_REACHED", status_code=400)
                if not target_label:
                    target_label = urllib.parse.urlsplit(target_url).netloc[:28]
                feed_id = hashlib.sha256(target_url.encode("utf-8")).hexdigest()[:10]
        else:
            raise RealityGatewayError("RSS_URL_OR_ID_REQUIRED", status_code=400)

        # Validate saved feed URL with DNS check before fetching
        target_url = validate_safe_https_url(
            target_url,
            resolve_dns=(fetcher_fn is None),
            resolver_fn=resolver_fn,
        )

        cooldown_min = int(state.get("rss_cooldown_minutes") or DEFAULT_COOLDOWN_MINUTES)
        if target_idx >= 0 and not bool(payload.get("force")):
            last_sync = feeds[target_idx].get("last_sync_at")
            if isinstance(last_sync, str) and last_sync.strip():
                last_dt = _parse_iso(last_sync)
                if (now_dt - last_dt).total_seconds() < cooldown_min * 60:
                    raise RealityGatewayError("RSS_COOLDOWN_ACTIVE", status_code=409)

        xml_bytes = _http_fetch_bytes(target_url, fetcher_fn=fetcher_fn, resolver_fn=resolver_fn)
        titles = _parse_feed_titles(xml_bytes)

        updated_entry = {
            "feed_id": feed_id or (feeds[target_idx]["feed_id"] if target_idx >= 0 else hashlib.sha256(target_url.encode("utf-8")).hexdigest()[:10]),
            "label_cn": target_label or "订阅源",
            "url": target_url,
            "last_sync_at": now_str,
            "last_titles": titles,
        }
        if target_idx >= 0:
            feeds[target_idx] = updated_entry
        else:
            feeds.append(updated_entry)

        state["rss_feeds"] = feeds[:MAX_RSS_FEEDS]
        state["last_error_cn"] = ""
        saved = _save_gateway_state(day_root, state)

    summary = f"订阅[{updated_entry['label_cn']}]近况：" + " / ".join(titles)
    _bridge.push_external_fact(
        day_root,
        category="rss_feed",
        source="reality_gateway",
        summary=summary[:260],
        observed_at=now_str,
        now_iso=now_str,
    )
    return saved


def push_calendar_brief(
    day_root: Path | str,
    payload: Mapping[str, Any],
    *,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    now_dt = _parse_iso(now_iso)
    now_str = _format_iso(now_dt)
    raw_items = payload.get("items")
    if not isinstance(raw_items, list) or len(raw_items) > MAX_CALENDAR_ITEMS:
        raise RealityGatewayError("INVALID_FIELDS", status_code=400, details={"invalid_fields": ["items"]})

    cleaned: list[dict[str, Any]] = []
    for row in raw_items:
        if not isinstance(row, Mapping):
            raise RealityGatewayError("INVALID_FIELDS", status_code=400, details={"invalid_fields": ["items"]})
        ds = str(row.get("date_str") or "").strip()
        if not _DATE_RE.match(ds):
            raise RealityGatewayError("INVALID_FIELDS", status_code=400, details={"invalid_fields": ["date_str"]})
        try:
            datetime.strptime(ds, "%Y-%m-%d")
        except ValueError:
            raise RealityGatewayError("INVALID_FIELDS", status_code=400, details={"invalid_fields": ["date_str"]})
        hm = str(row.get("time_hm") or "").strip()
        if hm and not _TIME_RE.match(hm):
            raise RealityGatewayError("INVALID_FIELDS", status_code=400, details={"invalid_fields": ["time_hm"]})
        title = _strip_ctrl_and_emojis(row.get("title_cn"), max_len=48)
        if not title:
            raise RealityGatewayError("INVALID_FIELDS", status_code=400, details={"invalid_fields": ["title_cn"]})
        iid = hashlib.sha256(f"{ds}|{hm}|{title}".encode("utf-8")).hexdigest()[:10]
        cleaned.append({
            "item_id": iid,
            "date_str": ds,
            "time_hm": hm,
            "title_cn": title,
            "added_at": now_str,
        })

    path = gateway_state_path(day_root)
    with _tx.state_file_lock(path):
        state = read_gateway_state_zero_write(day_root)
        state["calendar_brief"] = cleaned
        state["last_error_cn"] = ""
        saved = _save_gateway_state(day_root, state)

    if cleaned:
        brief_bits = [
            f"{it['date_str']}{' ' + it['time_hm'] if it['time_hm'] else ''} {it['title_cn']}"
            for it in cleaned[:3]
        ]
        _bridge.push_external_fact(
            day_root,
            category="calendar",
            source="reality_gateway",
            summary="近期日历提醒：" + "；".join(brief_bits),
            observed_at=now_str,
            now_iso=now_str,
        )
    return saved


__all__ = [
    "DEFAULT_COOLDOWN_MINUTES",
    "GATEWAY_FILENAME",
    "GATEWAY_SCHEMA",
    "MAX_CALENDAR_ITEMS",
    "MAX_FETCH_BYTES",
    "MAX_RSS_FEEDS",
    "OUTBOUND_PRIVACY_INVARIANT",
    "RealityGatewayError",
    "configure_reality_gateway",
    "default_gateway_state",
    "gateway_state_path",
    "project_reality_gateway_zero_write",
    "push_calendar_brief",
    "read_gateway_state_zero_write",
    "sync_live_weather",
    "sync_rss_feed",
    "validate_safe_https_url",
]
