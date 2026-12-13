#!/usr/bin/env python3
"""Optional LLM Daily-Living Director & Anti-Spoil Gate (NyAiro v0.9).

Gives the digital resident flexible, human-like daily living rhythm when external
LLM control is explicitly enabled or triggered, without hardcoding any fixed
career template (student / office worker / freelancer / night shift / loose day).

Safety & Architecture Invariants:
1. Offline-first by default: never runs unless explicitly invoked or enabled.
2. Zero private leak (Anti-Spoil Firewall): ``anti_spoil_check_daily_context`` runs
   BEFORE config resolution, budget reservation, or model invocation, rejecting
   chat transcripts, diaries, private desires, hidden stances, and solo ledgers.
3. Hard request budget: reserves from ``LifeRequestBudget`` BEFORE every live or
   injected LLM call and records actual token usage afterwards (no-refund law).
4. Pure LF, UTF-8 without BOM, zero emojis, zero hardcoded pronouns/names,
   vegetarian-friendly default filtering when ``veg_friendly_default=True``.
"""
from __future__ import annotations

import copy
import json
import os
import re
import sys
import time
import unicodedata
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

_LIFE_SCRIPTS_DIR = Path(__file__).resolve().parent
_REPO_ROOT = _LIFE_SCRIPTS_DIR.parents[2]
_WORLD_SCRIPTS_DIR = _REPO_ROOT / "components" / "world" / "scripts"
for _entry in (str(_REPO_ROOT), str(_LIFE_SCRIPTS_DIR), str(_WORLD_SCRIPTS_DIR)):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

try:
    from components.world.scripts import instance_paths as _instance_paths
except ImportError:  # pragma: no cover
    import instance_paths as _instance_paths  # type: ignore[no-redef]

try:
    from components.world.scripts import world_content_generator as _wcg
except ImportError:  # pragma: no cover
    import world_content_generator as _wcg  # type: ignore[no-redef]

try:
    from components.world.scripts import world_content_llm_adapter as _adapter
except ImportError:  # pragma: no cover
    import world_content_llm_adapter as _adapter  # type: ignore[no-redef]

try:
    from components.life.scripts import agency_model_client as _amc
except ImportError:  # pragma: no cover
    import agency_model_client as _amc  # type: ignore[no-redef]

try:
    from components.life.scripts import profile_model_transport as _pmt
except ImportError:  # pragma: no cover
    import profile_model_transport as _pmt  # type: ignore[no-redef]

try:
    from components.world.scripts import v05_world_director as _world_director
except ImportError:  # pragma: no cover
    try:
        import v05_world_director as _world_director  # type: ignore[no-redef]
    except ImportError:  # pragma: no cover
        _world_director = None  # type: ignore[assignment]


BJT = timezone(timedelta(hours=8))
PURPOSE_DAILY_LIVING = "daily_living_director"
ENV_JSON_OBJECT_MODE = "CHIYO_LLM_JSON_OBJECT_MODE"

MAX_LLM_DAILY_LIVING_CALLS_PER_DAY = 3
POWER_SAVING_QUIET_MAX_CALLS_PER_DAY = 2
MAX_LLM_PLAN_BLOCKS_PER_DAY = 8
MAX_ACTIVE_LIFE_ARCS = 2
MAX_GIGS_PER_DAY = 1
LIFE_ARC_THEMES: frozenset[str] = frozenset(
    {"craft_goal", "bond_plan", "work_growth", "town_discovery", "home_warmth"}
)
DEFAULT_LLM_COOLDOWN_MINUTES = 180
MIN_MANUAL_LLM_COOLDOWN_SECONDS = 15
EST_TOKENS_PLAN_TODAY = 950
EST_TOKENS_REPLAN_MOMENT = 650
DEFAULT_TIMEOUT_S = 90.0
DEFAULT_MAX_TOKENS = 16384
MIN_PLANNER_OUTPUT_TOKENS = 64

SAFE_DAILY_LIVING_LLM_CONTEXT_KEYS: frozenset[str] = frozenset(
    {
        "local_date",
        "local_hhmm",
        "weekday",
        "weekday_cn",
        "display_name",
        "pronouns",
        "life_stage",
        "persona_core",
        "persona_conversation_cn",
        "season",
        "weather_cn",
        "temperature_band_cn",
        "umbrella_needed",
        "sleep_rhythm",
        "fixed_blocks",
        "world_commitments",
        "recent_yesterday_summary",
        "recent_multiday_recalls",
        "recent_plan_titles",
        "available_recipes",
        "disliked_foods",
        "veg_friendly_default",
        "current_activity",
        "free_gaps",
        "partner_recent_notes_count",
        "partner_schedule_notes",
        "recent_treat_cn",
        "body_bands",
        "budget_tight",
        "temper_cn",
        "active_prop_affordances",
        "recent_settled_traces",
        "town_atmosphere_cues",
        "neighborhood_social_cues",
        "economy_snapshot",
        "illness_phase",
        "craft_and_hobby_cues",
        "active_life_arcs",
        "recent_completed_arcs",
        "available_gigs",
        "gigs_done_today",
        "dynamic_catalog_snapshot",
        "third_space_availability",
        "acquaintance_cues",
        "active_inquiries_summary",
        "satiation_domains",
        "second_order_rules_active",
        "open_desires_summary",
        "desire_mainline_summary",
        "morning_dream_echo",
        "chalkboard_and_surplus_cues",
        "smoke_knob",
        "world_director_cues",
    }
)

_FALLBACK_FORBIDDEN_KEYS: frozenset[str] = frozenset(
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
        "api_key",
        "access_token",
        "authorization",
    }
)

FORBIDDEN_SPOIL_KEYS: frozenset[str] = (
    frozenset(getattr(_wcg, "FORBIDDEN_PRIVATE_SPOIL_KEYS", ())) | _FALLBACK_FORBIDDEN_KEYS
)

PLAN_BLOCK_PRIMITIVES: frozenset[str] = frozenset(
    {
        "focused_home",
        "engaged_away",
        "casual_away",
        "napping",
        "free_home",
    }
)

REPLAN_PRIMITIVES: frozenset[str] = frozenset(
    {
        "focused_home",
        "engaged_away",
        "casual_away",
        "napping",
        "eating",
        "meal_prep",
        "washing",
        "free_home",
    }
)

ALLOWED_ROOM_ZONES: frozenset[str] = frozenset(
    {"bed", "desk", "kitchen", "entry", "window", "sofa"}
)

EFFECT_VERBS: frozenset[str] = frozenset(
    {
        "REST_RECOVER",
        "CONSUME_MEAL",
        "EXERT_FOCUS",
        "EARN_SHIFT",
        "VISIT_PLACE",
        "USE_PROP",
        "BUY_SMALL_ITEM",
        "SOCIAL_INTERACT",
        "SELF_CARE_RECOVER",
        "ADVANCE_ARC",
    }
)

VEG_FORBIDDEN_MEAT_TERMS: tuple[str, ...] = (
    "\u732a\u8089",
    "\u725b\u8089",
    "\u9e21\u8089",
    "\u9c7c",
    "\u867e",
    "\u87f9",
    "\u57f9\u6839",
    "\u706b\u817f",
    "\u6392\u9aa8",
    "\u70e4\u9e2d",
    "\u7f8a\u8089",
    "\u70b8\u9e21",
    "\u725b\u8169",
    "\u80a5\u725b",
    "\u4e94\u82b1\u8089",
    "\u814a\u8089",
    "\u9999\u80a0",
    "\u4e09\u6587\u9c7c",
    "\u91d1\u67aa\u9c7c",
    "\u6d77\u9c9c",
)

PIGGYBACK_ENABLED_SMOKE_KNOBS: frozenset[str] = frozenset({"light_ink", "local_small_model"})
_CHALK_TAG_RE = re.compile(r"<chalk>(.*?)</chalk>", flags=re.IGNORECASE | re.DOTALL)
_CHALK_FORBIDDEN_PRONOUNS: tuple[str, ...] = ("\u5979", "\u4ed6", "\u5343\u4ee3")
_CHALK_SPOILER_TOKENS: tuple[str, ...] = (
    "秘密",
    "日记",
    "私密",
    "剧透",
    "草稿箱",
    "独处槽",
    "内心独白",
    "diary",
    "private_note",
    "private_draft",
    "solo_slot",
    "solo_ledger",
    "secret",
)
_CHALK_DIGITS_RE = re.compile(r"\d+")


class DailyLivingAntiSpoilError(ValueError):
    """Raised when forbidden private data attempts to enter the daily-living LLM prompt."""

    def __init__(self, reason_code: str, detail: str = "") -> None:
        self.reason_code = str(reason_code or "ANTI_SPOIL_FORBIDDEN_KEY")
        self.detail = str(detail or self.reason_code)
        super().__init__(self.detail)


def _strip_emojis_and_ctrl(text: Any) -> str:
    if not isinstance(text, str):
        return ""
    out: list[str] = []
    for ch in text:
        cat = unicodedata.category(ch)
        if cat == "So" or cat.startswith("C"):
            continue
        out.append(ch)
    return " ".join("".join(out).split()).strip()


def _clean_text(raw: Any, *, max_len: int) -> str:
    return _strip_emojis_and_ctrl(raw)[:max_len]


def _parse_iso(raw: Optional[str]) -> datetime:
    if isinstance(raw, str) and raw.strip():
        text = raw.strip().replace("Z", "+00:00")
        try:
            dt = datetime.fromisoformat(text)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=BJT)
            return dt.astimezone(BJT)
        except ValueError:
            pass
    return datetime.now(BJT)


def _parse_hm(raw: Any) -> Optional[int]:
    if not isinstance(raw, str):
        return None
    text = raw.strip()
    if len(text) != 5 or text[2] != ":":
        return None
    hh, mm = text[:2], text[3:]
    if not (hh.isdigit() and mm.isdigit()):
        return None
    h, m = int(hh), int(mm)
    if 0 <= h <= 23 and 0 <= m <= 59:
        return h * 60 + m
    return None


def _minutes_to_hm(total: int) -> str:
    val = int(total) % (24 * 60)
    return f"{val // 60:02d}:{val % 60:02d}"


def _contains_meat(text: str) -> bool:
    return any(term in text for term in VEG_FORBIDDEN_MEAT_TERMS)


def _contains_disliked(text: str, dislikes: Sequence[str]) -> bool:
    folded = str(text or "").casefold()
    if not folded:
        return False
    for raw in dislikes:
        token = str(raw or "").strip().casefold()
        if token and token in folded:
            return True
    return False


def _scan_forbidden_keys(node: Any, *, depth: int = 0) -> Optional[str]:
    if depth > 20:
        raise DailyLivingAntiSpoilError("ANTI_SPOIL_CONTEXT_TOO_DEEP")
    if isinstance(node, Mapping):
        for key, value in node.items():
            key_str = str(key).strip()
            if key_str.lower() in FORBIDDEN_SPOIL_KEYS:
                return key_str
            nested = _scan_forbidden_keys(value, depth=depth + 1)
            if nested is not None:
                return nested
    elif isinstance(node, (list, tuple, set, frozenset)):
        for elem in node:
            nested = _scan_forbidden_keys(elem, depth=depth + 1)
            if nested is not None:
                return nested
    return None


def anti_spoil_check_daily_context(ctx: Any) -> dict[str, Any]:
    """Validate and clone a safe, zero-private daily-living context before any budget/LLM work."""

    if not isinstance(ctx, Mapping):
        raise DailyLivingAntiSpoilError("ANTI_SPOIL_INVALID_CONTEXT", "context must be a mapping")

    forbidden = _scan_forbidden_keys(ctx)
    if forbidden is not None:
        raise DailyLivingAntiSpoilError(
            "ANTI_SPOIL_PRIVATE_KEY_FORBIDDEN",
            f"forbidden private context key: {forbidden!r}",
        )

    for key in ctx:
        key_str = str(key).strip()
        if key_str not in SAFE_DAILY_LIVING_LLM_CONTEXT_KEYS:
            raise DailyLivingAntiSpoilError(
                "ANTI_SPOIL_UNWHITELISTED_KEY",
                f"unwhitelisted context key: {key_str!r}",
            )

    clean = copy.deepcopy(dict(ctx))
    clean["veg_friendly_default"] = bool(clean.get("veg_friendly_default", True))
    clean["disliked_foods"] = [
        _clean_text(x, max_len=24)
        for x in (clean.get("disliked_foods") or [])
        if _clean_text(x, max_len=24)
    ][:12]
    if "persona_conversation_cn" in clean:
        clean["persona_conversation_cn"] = _clean_text(
            clean.get("persona_conversation_cn"), max_len=96
        )
    if "partner_schedule_notes" in clean:
        raw_notes = clean.get("partner_schedule_notes")
        if isinstance(raw_notes, Sequence) and not isinstance(raw_notes, (str, bytes)):
            cleaned_notes: list[str] = []
            for item in raw_notes:
                txt = (
                    _clean_text(item.get("text_cn") or item.get("note_cn"), max_len=64)
                    if isinstance(item, Mapping)
                    else _clean_text(item, max_len=64)
                )
                if txt and txt not in cleaned_notes:
                    cleaned_notes.append(txt)
                if len(cleaned_notes) >= 5:
                    break
            clean["partner_schedule_notes"] = cleaned_notes
        else:
            clean["partner_schedule_notes"] = []
    if "recent_multiday_recalls" in clean:
        raw_recalls = clean.get("recent_multiday_recalls")
        if isinstance(raw_recalls, Sequence) and not isinstance(raw_recalls, (str, bytes)):
            cleaned_recalls: list[Any] = []
            for item in raw_recalls[:6]:
                if isinstance(item, Mapping):
                    rec_item: dict[str, str] = {}
                    for k_name, m_len in (
                        ("episode_key", 96),
                        ("summary", 80),
                        ("occurred_at", 40),
                        ("topic", 48),
                    ):
                        val_txt = _clean_text(item.get(k_name), max_len=m_len)
                        if val_txt:
                            rec_item[k_name] = val_txt
                    if rec_item:
                        cleaned_recalls.append(rec_item)
                else:
                    s_txt = _clean_text(item, max_len=80)
                    if s_txt and s_txt not in cleaned_recalls:
                        cleaned_recalls.append(s_txt)
            clean["recent_multiday_recalls"] = cleaned_recalls
        else:
            clean["recent_multiday_recalls"] = []
    for seq_key, max_items in (
        ("town_atmosphere_cues", 6),
        ("neighborhood_social_cues", 4),
        ("craft_and_hobby_cues", 4),
    ):
        if seq_key in clean:
            raw_seq = clean.get(seq_key)
            if isinstance(raw_seq, Sequence) and not isinstance(raw_seq, (str, bytes)):
                cleaned_seq: list[str] = []
                for item in raw_seq:
                    s_txt = _clean_text(item, max_len=64)
                    if s_txt and s_txt not in cleaned_seq:
                        cleaned_seq.append(s_txt)
                    if len(cleaned_seq) >= max_items:
                        break
                clean[seq_key] = cleaned_seq
            else:
                clean[seq_key] = []
    if "illness_phase" in clean:
        clean["illness_phase"] = _clean_text(clean.get("illness_phase"), max_len=24).lower()
    if "economy_snapshot" in clean:
        raw_eco = clean.get("economy_snapshot")
        if isinstance(raw_eco, Mapping):
            def _to_int(v: Any, default: int = 0) -> int:
                try:
                    return int(v) if not isinstance(v, bool) else default
                except (TypeError, ValueError):
                    return default

            safe_goals: list[dict[str, Any]] = []
            for g in (raw_eco.get("savings_goals") or [])[:2]:
                if not isinstance(g, Mapping):
                    continue
                g_title = _clean_text(g.get("item_title") or g.get("title"), max_len=28)
                if not g_title:
                    continue
                goal_item: dict[str, Any] = {
                    "goal_id": _clean_text(g.get("goal_id"), max_len=64),
                    "item_title": g_title,
                    "target_cents": max(0, _to_int(g.get("target_cents"), 0)),
                    "saved_cents": max(0, _to_int(g.get("saved_cents"), 0)),
                    "shortfall_cents": max(0, _to_int(g.get("shortfall_cents"), 0)),
                    "ready_to_buy": bool(g.get("ready_to_buy", False)),
                }
                safe_goals.append(goal_item)
            bal_c = max(0, _to_int(raw_eco.get("available_balance_cents"), 0))
            floor_c = max(0, _to_int(raw_eco.get("living_floor_cents"), 0))
            disc_c = (
                max(0, _to_int(raw_eco.get("discretionary_cents"), max(0, bal_c - floor_c)))
                if "discretionary_cents" in raw_eco
                else max(0, bal_c - floor_c)
            )
            clean["economy_snapshot"] = {
                "available_balance_cents": bal_c,
                "living_floor_cents": floor_c,
                "discretionary_cents": disc_c,
                "budget_tight": bool(raw_eco.get("budget_tight", clean.get("budget_tight", False))),
                "savings_goals": safe_goals,
            }
        else:
            clean["economy_snapshot"] = {}
    if "active_life_arcs" in clean:
        raw_arcs = clean.get("active_life_arcs")
        if isinstance(raw_arcs, Sequence) and not isinstance(raw_arcs, (str, bytes)):
            def _arc_int(v: Any, default: int = 1) -> int:
                try:
                    return int(v) if not isinstance(v, bool) else default
                except (TypeError, ValueError):
                    return default

            cleaned_arcs: list[dict[str, Any]] = []
            for a_item in raw_arcs[:MAX_ACTIVE_LIFE_ARCS]:
                if not isinstance(a_item, Mapping):
                    continue
                a_title = _clean_text(a_item.get("title_cn"), max_len=28)
                if not a_title:
                    continue
                a_role = str(a_item.get("role") or "main").strip().lower()
                if a_role not in ("main", "side"):
                    a_role = "main"
                a_theme = str(a_item.get("theme") or "home_warmth").strip().lower()
                if a_theme not in LIFE_ARC_THEMES:
                    a_theme = "home_warmth"
                p_notes = [
                    _clean_text(n, max_len=64)
                    for n in (a_item.get("progress_notes") or [])[-3:]
                    if _clean_text(n, max_len=64)
                ]
                cleaned_arcs.append(
                    {
                        "arc_id": _clean_text(a_item.get("arc_id"), max_len=48),
                        "role": a_role,
                        "theme": a_theme,
                        "title_cn": a_title,
                        "why_cn": _clean_text(a_item.get("why_cn"), max_len=56),
                        "current_step_idx": max(1, _arc_int(a_item.get("current_step_idx"), 1)),
                        "total_steps": max(1, min(6, _arc_int(a_item.get("total_steps"), 3))),
                        "current_step_cn": _clean_text(a_item.get("current_step_cn"), max_len=36),
                        "next_step_cn": _clean_text(a_item.get("next_step_cn"), max_len=36),
                        "started_date": _clean_text(a_item.get("started_date"), max_len=16),
                        "goal_id": _clean_text(a_item.get("goal_id"), max_len=64),
                        "progress_notes": p_notes,
                    }
                )
            clean["active_life_arcs"] = cleaned_arcs
        else:
            clean["active_life_arcs"] = []
    if "recent_completed_arcs" in clean:
        raw_done = clean.get("recent_completed_arcs")
        if isinstance(raw_done, Sequence) and not isinstance(raw_done, (str, bytes)):
            cleaned_done: list[dict[str, str]] = []
            for d_item in raw_done[:4]:
                if not isinstance(d_item, Mapping):
                    continue
                d_title = _clean_text(d_item.get("title_cn"), max_len=28)
                if not d_title:
                    continue
                cleaned_done.append(
                    {
                        "arc_id": _clean_text(d_item.get("arc_id"), max_len=48),
                        "title_cn": d_title,
                        "completed_date": _clean_text(d_item.get("completed_date"), max_len=16),
                        "climax_note_cn": _clean_text(d_item.get("climax_note_cn"), max_len=64),
                    }
                )
            clean["recent_completed_arcs"] = cleaned_done
        else:
            clean["recent_completed_arcs"] = []
    if "gigs_done_today" in clean:
        raw_gdone = clean.get("gigs_done_today")
        try:
            gdone_int = int(raw_gdone) if not isinstance(raw_gdone, bool) else 0
        except (TypeError, ValueError):
            gdone_int = 0
        clean["gigs_done_today"] = max(0, min(5, gdone_int))
    # --- dynamic_catalog_snapshot ---
    if "dynamic_catalog_snapshot" in clean:
        raw_catalog = clean.get("dynamic_catalog_snapshot")
        if isinstance(raw_catalog, Mapping):
            safe_items: list[dict[str, Any]] = []
            for it in (raw_catalog.get("items") or [])[:20]:
                if not isinstance(it, Mapping):
                    continue
                cat_id = _clean_text(it.get("catalog_item_id") or it.get("item_id"), max_len=64)
                i_title = _clean_text(it.get("item_title") or it.get("name_cn") or it.get("title_cn"), max_len=32)
                if not cat_id or not i_title:
                    continue
                try:
                    stock_rem = int(it.get("stock_remaining") or 0) if not isinstance(it.get("stock_remaining"), bool) else 0
                except (TypeError, ValueError):
                    stock_rem = 0
                try:
                    price_jpy_raw = it.get("price_jpy") if it.get("price_jpy") is not None else it.get("price")
                    price_jpy = float(price_jpy_raw) if price_jpy_raw is not None and not isinstance(price_jpy_raw, bool) else 0.0
                except (TypeError, ValueError):
                    price_jpy = 0.0
                store_id = _clean_text(it.get("store_id"), max_len=48)
                safe_item_entry: dict[str, Any] = {
                    "catalog_item_id": cat_id,
                    "item_title": i_title,
                    "stock_remaining": max(0, stock_rem),
                    "price_jpy": max(0.0, price_jpy),
                }
                if store_id:
                    safe_item_entry["store_id"] = store_id
                if "keeper_reserved" in it:
                    safe_item_entry["keeper_reserved"] = bool(it.get("keeper_reserved"))
                reg_id = _clean_text(it.get("keeper_regular_id"), max_len=48)
                if reg_id:
                    safe_item_entry["keeper_regular_id"] = reg_id
                swap_want = _clean_text(it.get("keeper_swap_want_cn"), max_len=48)
                if swap_want:
                    safe_item_entry["keeper_swap_want_cn"] = swap_want
                raw_swap_refs = it.get("keeper_swap_item_refs")
                if isinstance(raw_swap_refs, Sequence) and not isinstance(raw_swap_refs, (str, bytes)):
                    cleaned_refs = [_clean_text(r, max_len=64) for r in raw_swap_refs[:8] if _clean_text(r, max_len=64)]
                    if cleaned_refs:
                        safe_item_entry["keeper_swap_item_refs"] = cleaned_refs
                for ukey in ("unlocked_by", "unlock_via", "swap_item_ref"):
                    uval = _clean_text(it.get(ukey), max_len=64)
                    if uval:
                        safe_item_entry[ukey] = uval
                if "courtesy_unlocked" in it:
                    safe_item_entry["courtesy_unlocked"] = bool(it.get("courtesy_unlocked"))
                safe_items.append(safe_item_entry)
            safe_events: list[dict[str, Any]] = []
            for ev in (raw_catalog.get("events") or [])[:10]:
                if not isinstance(ev, Mapping):
                    continue
                ev_id = _clean_text(ev.get("event_id"), max_len=64)
                ev_title = _clean_text(ev.get("title_cn") or ev.get("name_cn"), max_len=36)
                if not ev_id:
                    continue
                ev_place_id = _clean_text(ev.get("place_id") or ev.get("venue_id"), max_len=64)
                safe_ev: dict[str, Any] = {"event_id": ev_id}
                if ev_title:
                    safe_ev["title_cn"] = ev_title
                if ev_place_id:
                    safe_ev["place_id"] = ev_place_id
                raw_vid = _clean_text(ev.get("venue_id"), max_len=64)
                if raw_vid:
                    safe_ev["venue_id"] = raw_vid
                ev_kind = _clean_text(ev.get("event_kind") or ev.get("template_id") or ev.get("kind"), max_len=48)
                if ev_kind:
                    safe_ev["event_kind"] = ev_kind
                ev_tpl = _clean_text(ev.get("template_id") or ev_kind, max_len=48)
                if ev_tpl:
                    safe_ev["template_id"] = ev_tpl
                for tkey, tmax in (
                    ("start_at", 32),
                    ("end_at", 32),
                    ("start_hm", 8),
                    ("end_hm", 8),
                    ("closed_from_hhmm", 8),
                    ("date_iso", 16),
                    ("status", 24),
                ):
                    tval = _clean_text(ev.get(tkey), max_len=tmax)
                    if tval:
                        safe_ev[tkey] = tval
                if "weather_sensitive" in ev:
                    safe_ev["weather_sensitive"] = bool(ev.get("weather_sensitive"))
                if "open_air" in ev:
                    safe_ev["open_air"] = bool(ev.get("open_air"))
                safe_events.append(safe_ev)
            safe_closed: list[dict[str, Any]] = []
            for cv in (raw_catalog.get("closed_venues") or [])[:10]:
                if not isinstance(cv, Mapping):
                    continue
                cv_place_id = _clean_text(cv.get("place_id") or cv.get("venue_id") or cv.get("store_id"), max_len=64)
                if not cv_place_id:
                    continue
                try:
                    cv_start = int(cv.get("close_start_min") or cv.get("start_min") or 0)
                except (TypeError, ValueError):
                    cv_start = 0
                if cv_start == 0 and cv.get("closed_from_hhmm"):
                    parsed_cf = _parse_hm(cv.get("closed_from_hhmm"))
                    if parsed_cf is not None:
                        cv_start = parsed_cf
                try:
                    cv_end = int(cv.get("close_end_min") or cv.get("end_min") or 0)
                except (TypeError, ValueError):
                    cv_end = 0
                if cv_end == 0 and (cv.get("closed_from_hhmm") or cv_start > 0):
                    cv_end = 24 * 60
                ec_flag = bool(cv.get("early_closing", True))
                safe_cv: dict[str, Any] = {
                    "place_id": cv_place_id,
                    "close_start_min": cv_start,
                    "close_end_min": cv_end,
                    "early_closing": ec_flag,
                }
                safe_closed.append(safe_cv)
            clean["dynamic_catalog_snapshot"] = {
                "items": safe_items,
                "events": safe_events,
                "closed_venues": safe_closed,
            }
        else:
            clean["dynamic_catalog_snapshot"] = {"items": [], "events": [], "closed_venues": []}

    # --- third_space_availability ---
    if "third_space_availability" in clean:
        raw_tsa = clean.get("third_space_availability")
        if isinstance(raw_tsa, (list, tuple)):
            safe_spots: list[dict[str, Any]] = []
            for sp in raw_tsa[:10]:
                if not isinstance(sp, Mapping):
                    continue
                sp_id = _clean_text(sp.get("spot_id"), max_len=64)
                sp_name = _clean_text(sp.get("name_cn"), max_len=32)
                if not sp_id:
                    continue
                try:
                    sp_visits = int(sp.get("visit_count") or 0) if not isinstance(sp.get("visit_count"), bool) else 0
                except (TypeError, ValueError):
                    sp_visits = 0
                safe_spot: dict[str, Any] = {
                    "spot_id": sp_id,
                    "name_cn": sp_name,
                    "visit_count": max(0, sp_visits),
                    "last_visit_date": _clean_text(sp.get("last_visit_date"), max_len=16),
                    "weather_hint_cn": _clean_text(sp.get("weather_hint_cn"), max_len=24),
                }
                safe_spots.append(safe_spot)
            clean["third_space_availability"] = safe_spots
        else:
            clean["third_space_availability"] = []

    # --- acquaintance_cues ---
    if "acquaintance_cues" in clean:
        raw_acq = clean.get("acquaintance_cues")
        if isinstance(raw_acq, (list, tuple)):
            safe_acqs: list[Any] = []
            for acq in raw_acq[:4]:
                if isinstance(acq, Mapping):
                    acq_id = _clean_text(acq.get("regular_id"), max_len=48)
                    acq_cue = _clean_text(acq.get("cue_cn") or acq.get("note_cn") or acq.get("text_cn"), max_len=48)
                    if not acq_cue:
                        continue
                    entry: dict[str, Any] = {"cue_cn": acq_cue}
                    if acq_id:
                        entry["regular_id"] = acq_id
                    safe_acqs.append(entry)
                else:
                    s_acq = _clean_text(acq, max_len=48)
                    if s_acq and s_acq not in [x if isinstance(x, str) else x.get("cue_cn", "") for x in safe_acqs]:
                        safe_acqs.append(s_acq)
            clean["acquaintance_cues"] = safe_acqs
        else:
            clean["acquaintance_cues"] = []

    if "available_gigs" in clean:
        raw_gigs = clean.get("available_gigs")
        if isinstance(raw_gigs, Sequence) and not isinstance(raw_gigs, (str, bytes)):
            def _gig_int(v: Any, default: int = 0) -> int:
                try:
                    return int(v) if not isinstance(v, bool) else default
                except (TypeError, ValueError):
                    return default

            cleaned_gigs: list[dict[str, Any]] = []
            for g_row in raw_gigs[:4]:
                if not isinstance(g_row, Mapping):
                    continue
                g_id = _clean_text(g_row.get("gig_id"), max_len=48)
                g_title = _clean_text(g_row.get("title_cn"), max_len=28)
                if not g_id or not g_title:
                    continue
                g_prim = str(g_row.get("primitive") or "focused_home").strip()
                if g_prim not in PLAN_BLOCK_PRIMITIVES:
                    g_prim = "focused_home"
                cleaned_gigs.append(
                    {
                        "gig_id": g_id,
                        "job_kind": _clean_text(g_row.get("job_kind"), max_len=36) or "proofreading_shift",
                        "title_cn": g_title,
                        "venue_cn": _clean_text(g_row.get("venue_cn"), max_len=24) or "街区",
                        "primitive": g_prim,
                        "away_from_home": bool(g_row.get("away_from_home", g_prim in ("engaged_away", "casual_away"))),
                        "open_hm": _clean_text(g_row.get("open_hm"), max_len=8) or "00:00",
                        "close_hm": _clean_text(g_row.get("close_hm"), max_len=8) or "23:59",
                        "duration_min": max(30, min(180, _gig_int(g_row.get("duration_min"), 60))),
                        "pay_cents": max(500, min(5000, _gig_int(g_row.get("pay_cents"), 1200))),
                    }
                )
            clean["available_gigs"] = cleaned_gigs
        else:
            clean["available_gigs"] = []

    # --- active_inquiries_summary ---
    if "active_inquiries_summary" in clean:
        raw_inq = clean.get("active_inquiries_summary")
        if isinstance(raw_inq, (list, tuple)):
            safe_inqs: list[dict] = []
            _inq_allowed = {"inquiry_id", "question", "status", "evidence_count", "next_evidence_needed"}
            for inq in raw_inq[:3]:
                if not isinstance(inq, Mapping):
                    continue
                entry_inq: dict = {}
                for k_inq in _inq_allowed:
                    if k_inq in inq:
                        if k_inq == "evidence_count":
                            try:
                                entry_inq[k_inq] = int(inq[k_inq]) if not isinstance(inq[k_inq], bool) else 0
                            except (TypeError, ValueError):
                                entry_inq[k_inq] = 0
                        else:
                            entry_inq[k_inq] = _clean_text(inq[k_inq], max_len=96)
                if entry_inq.get("inquiry_id") or entry_inq.get("question"):
                    safe_inqs.append(entry_inq)
            clean["active_inquiries_summary"] = safe_inqs
        else:
            clean["active_inquiries_summary"] = []

    # --- satiation_domains ---
    if "satiation_domains" in clean:
        raw_sd = clean.get("satiation_domains")
        if isinstance(raw_sd, (list, tuple)):
            safe_sd: list[str] = []
            for item_sd in raw_sd[:6]:
                s_sd = _clean_text(item_sd, max_len=24)
                if s_sd and s_sd not in safe_sd:
                    safe_sd.append(s_sd)
            clean["satiation_domains"] = safe_sd
        else:
            clean["satiation_domains"] = []

    # --- open_desires_summary ---
    if "open_desires_summary" in clean:
        raw_ods = clean.get("open_desires_summary")
        if isinstance(raw_ods, (list, tuple)):
            safe_desires: list[dict[str, Any]] = []
            for d_item in raw_ods[:6]:
                if not isinstance(d_item, Mapping):
                    continue
                d_id = _clean_text(d_item.get("desire_id"), max_len=64)
                d_title = _clean_text(d_item.get("text") or d_item.get("title_cn"), max_len=80)
                if not d_id and not d_title:
                    continue
                safe_d: dict[str, Any] = {}
                if d_id:
                    safe_d["desire_id"] = d_id
                if d_title:
                    safe_d["text"] = d_title
                for dk, dl in (("layer", 24), ("category", 32), ("world_anchor", 80)):
                    dv = _clean_text(d_item.get(dk), max_len=dl)
                    if dv:
                        safe_d[dk] = dv
                try:
                    fc = int(d_item.get("friction_count") or 0) if not isinstance(d_item.get("friction_count"), bool) else 0
                except (TypeError, ValueError):
                    fc = 0
                safe_d["friction_count"] = max(0, fc)
                safe_desires.append(safe_d)
            clean["open_desires_summary"] = safe_desires
        else:
            clean["open_desires_summary"] = []

    # --- desire_mainline_summary ---
    if "desire_mainline_summary" in clean:
        raw_dms = clean.get("desire_mainline_summary")
        if (
            isinstance(raw_dms, Mapping)
            and bool(raw_dms.get("active"))
            and str(raw_dms.get("status") or "").strip().lower() != "culminated"
            and not bool(raw_dms.get("season_completed", False))
        ):
            _dms_forbidden_pronouns = ("\u5979", "\u4ed6", "\u5343\u4ee3", "\u5176\u4ed6", "\u4ed6\u4eec")

            def _clean_dms_str(val: Any, max_len: int) -> str:
                txt = _clean_text(val, max_len=max_len)
                if not txt or _contains_meat(txt) or any(p in txt for p in _dms_forbidden_pronouns):
                    return ""
                return txt

            def _clean_dms_int(val: Any, default: int = 0) -> int:
                try:
                    return max(0, int(val)) if not isinstance(val, bool) else default
                except (TypeError, ValueError):
                    return default

            safe_dms: dict[str, Any] = {
                "active": True,
                "season_index": max(1, _clean_dms_int(raw_dms.get("season_index"), 1)),
            }
            for sk, sl in (
                ("theme_id", 48),
                ("title_cn", 40),
                ("current_act", 48),
                ("act_label_cn", 32),
                ("temptation_item_cn", 36),
                ("keeper_id", 48),
                ("keeper_name_cn", 24),
                ("recovery_stage", 24),
                ("territory_mode", 24),
                ("secret_spot_id", 48),
                ("stage_guidance_cn", 96),
            ):
                sv = _clean_dms_str(raw_dms.get(sk), sl)
                if sv:
                    safe_dms[sk] = sv
            for ik in (
                "saved_reserve_jpy",
                "target_reserve_jpy",
                "sponsor_credit_jpy",
                "keeper_progress_steps",
                "crumpled_draft_count",
            ):
                if ik in raw_dms:
                    safe_dms[ik] = _clean_dms_int(raw_dms.get(ik), 0)
            for bk in ("twist_active", "twist_resolved", "calm_gate_quiet", "weather_veto_active"):
                if isinstance(raw_dms.get(bk), bool):
                    safe_dms[bk] = raw_dms[bk]
            clean["desire_mainline_summary"] = safe_dms
        else:
            clean["desire_mainline_summary"] = {}

    # --- morning_dream_echo ---
    if "morning_dream_echo" in clean:
        raw_mde = clean.get("morning_dream_echo")
        if isinstance(raw_mde, Mapping):
            safe_mde: dict[str, Any] = {}
            for mk, ml in (("mood_tag_cn", 36), ("echo_cn", 36)):
                mv = _clean_text(raw_mde.get(mk), max_len=ml)
                if mv:
                    safe_mde[mk] = mv
            if isinstance(raw_mde.get("shared"), bool):
                safe_mde["shared"] = raw_mde["shared"]
            clean["morning_dream_echo"] = safe_mde if safe_mde else {}
        elif isinstance(raw_mde, str):
            clean["morning_dream_echo"] = {"echo_cn": _clean_text(raw_mde, max_len=36)}
        else:
            clean["morning_dream_echo"] = {}

    # --- chalkboard_and_surplus_cues ---
    if "chalkboard_and_surplus_cues" in clean:
        raw_csc = clean.get("chalkboard_and_surplus_cues")
        if isinstance(raw_csc, Mapping):
            safe_csc: dict[str, Any] = {}
            for ck, cl in (
                ("chalkboard_crossed_out", 80),
                ("keeper_reserved_notices", 80),
                ("cue_cn", 80),
            ):
                cv = _clean_text(raw_csc.get(ck), max_len=cl)
                if cv:
                    safe_csc[ck] = cv
            if isinstance(raw_csc.get("rainy_half_price_bag_available"), bool):
                safe_csc["rainy_half_price_bag_available"] = raw_csc["rainy_half_price_bag_available"]
            clean["chalkboard_and_surplus_cues"] = safe_csc
        elif isinstance(raw_csc, str):
            clean["chalkboard_and_surplus_cues"] = {"cue_cn": _clean_text(raw_csc, max_len=80)}
        else:
            clean["chalkboard_and_surplus_cues"] = {}

    # --- second_order_rules_active ---
    if "second_order_rules_active" in clean:
        raw_sor = clean.get("second_order_rules_active")
        if isinstance(raw_sor, (list, tuple)):
            safe_sor: list[dict] = []
            _sor_allowed = {"rule_id", "title_cn", "trigger_window", "status"}
            for sor in raw_sor[:4]:
                if not isinstance(sor, Mapping):
                    continue
                entry_sor: dict = {}
                for k_sor in _sor_allowed:
                    if k_sor in sor:
                        entry_sor[k_sor] = _clean_text(sor[k_sor], max_len=48)
                if entry_sor.get("rule_id"):
                    safe_sor.append(entry_sor)
            clean["second_order_rules_active"] = safe_sor
        else:
            clean["second_order_rules_active"] = []

    # --- smoke_knob & world_director_cues ---
    if "smoke_knob" in clean:
        sk_raw = _clean_text(clean.get("smoke_knob"), max_len=32).lower()
        clean["smoke_knob"] = sk_raw if sk_raw in ("offline_zero", "light_ink", "local_small_model") else "offline_zero"

    if "world_director_cues" in clean:
        raw_wdc = clean.get("world_director_cues")
        if isinstance(raw_wdc, Mapping):
            safe_wdc: dict[str, Any] = {}
            sk_v = _clean_text(raw_wdc.get("smoke_knob"), max_len=32).lower()
            if sk_v in ("offline_zero", "light_ink", "local_small_model"):
                safe_wdc["smoke_knob"] = sk_v
            for wk, wl in (
                ("chalkboard_line", 40),
                ("open_thread", 80),
                ("weather", 24),
                ("ferry_note_cn", 64),
                ("regular_walk_cn", 64),
            ):
                wv = _clean_text(raw_wdc.get(wk), max_len=wl)
                if wv:
                    safe_wdc[wk] = wv
            if isinstance(raw_wdc.get("is_quiet_day"), bool):
                safe_wdc["is_quiet_day"] = raw_wdc["is_quiet_day"]
            if isinstance(raw_wdc.get("weather_veto_active"), bool):
                safe_wdc["weather_veto_active"] = raw_wdc["weather_veto_active"]
            clean["world_director_cues"] = safe_wdc
        else:
            clean["world_director_cues"] = {}

    return clean


def strip_chalk_tags_from_text(text: Any) -> tuple[str, list[str]]:
    """Strip any ``<chalk>...</chalk>`` piggyback tags from prose and return ``(clean_text, tags)``."""
    if not isinstance(text, str) or not text:
        return "", []
    found: list[str] = []
    working = text
    lower_w = working.lower()
    if _world_director is not None and lower_w.count("<chalk>") == 1 and lower_w.count("</chalk>") == 1:
        try:
            tail_res = _world_director.extract_and_strip_chalk_tag(working)
            tail_raw = str(tail_res.get("chalk_raw") or "").strip()
            if tail_raw:
                found.append(tail_raw)
                working = str(tail_res.get("clean_reply_text") or "")
        except Exception:
            pass
    inline_hits = [m.group(1).strip() for m in _CHALK_TAG_RE.finditer(working) if m.group(1).strip()]
    if inline_hits:
        # Prefer the trailing/last <chalk> tag first (standard Ch.124 stream tail precedence).
        for inner in reversed(inline_hits):
            if inner not in found:
                found.append(inner)
    cleaned = _CHALK_TAG_RE.sub("", working)
    cleaned = " ".join(cleaned.split()).strip()
    return cleaned, found


def _strip_chalk_tags_from_obj(node: Any) -> tuple[Any, list[str]]:
    """Recursively strip ``<chalk>...</chalk>`` from schedule prose fields while collecting tag contents."""
    found: list[str] = []
    if isinstance(node, str):
        clean_s, tags = strip_chalk_tags_from_text(node)
        return clean_s, tags
    if isinstance(node, Mapping):
        out_map: dict[str, Any] = {}
        for k, v in node.items():
            k_str = str(k)
            if k_str in ("chalk_tag", "chalk_raw", "piggyback_chalk", "chalk"):
                if isinstance(v, str) and v.strip():
                    clean_v, tags = strip_chalk_tags_from_text(v)
                    if tags:
                        found.extend(tags)
                    elif clean_v:
                        found.append(clean_v)
                continue
            clean_v, child_tags = _strip_chalk_tags_from_obj(v)
            if child_tags:
                found.extend(child_tags)
            out_map[k_str] = clean_v
        return out_map, found
    if isinstance(node, list):
        out_list: list[Any] = []
        for elem in node:
            clean_e, child_tags = _strip_chalk_tags_from_obj(elem)
            if child_tags:
                found.extend(child_tags)
            out_list.append(clean_e)
        return out_list, found
    return node, found


def _resolve_world_director_chalk_context_zero_write(
    day_root: Optional[Path | str],
    clean_ctx: Mapping[str, Any],
    *,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Read WorldDirector smoke_knob, deterministic fallback chalkboard, weather & iron menu prices zero-write."""
    ctx_knob = str(clean_ctx.get("smoke_knob") or "").strip().lower()
    wdc = clean_ctx.get("world_director_cues") if isinstance(clean_ctx.get("world_director_cues"), Mapping) else {}
    if not ctx_knob and isinstance(wdc, Mapping):
        ctx_knob = str(wdc.get("smoke_knob") or "").strip().lower()
    smoke_knob = ctx_knob if ctx_knob in ("offline_zero", "light_ink", "local_small_model") else ""
    fallback_cn = str(wdc.get("chalkboard_line") or "").strip() if isinstance(wdc, Mapping) else ""
    weather = str(wdc.get("weather") or "").strip().lower() if isinstance(wdc, Mapping) else ""
    if not weather:
        w_cn = str(clean_ctx.get("weather_cn") or "").lower()
        weather = "rain" if ("雨" in w_cn or "rain" in w_cn) else "clear"
    menu_prices: dict[str, int] = {}
    barrier_fail_closed = False

    if day_root is not None and _world_director is not None:
        try:
            snap = _world_director.read_daily_world_sheet_zero_write(day_root, now_iso=now_iso)
            if isinstance(snap, Mapping):
                barrier_fail_closed = bool(snap.get("barrier_fail_closed"))
                if not smoke_knob:
                    snap_knob = str(snap.get("smoke_knob") or "offline_zero").strip().lower()
                    if snap_knob in ("offline_zero", "light_ink", "local_small_model"):
                        smoke_knob = snap_knob
                sheet = snap.get("daily_sheet") if isinstance(snap.get("daily_sheet"), Mapping) else {}
                if isinstance(sheet.get("menu_prices_jpy"), Mapping):
                    menu_prices = {
                        str(k): int(v)
                        for k, v in sheet["menu_prices_jpy"].items()
                        if isinstance(k, str) and isinstance(v, int) and not isinstance(v, bool)
                    }
                if not fallback_cn:
                    lines = sheet.get("chalkboard_lines") if isinstance(sheet.get("chalkboard_lines"), list) else []
                    for ln in lines:
                        if isinstance(ln, str) and ln.strip():
                            fallback_cn = ln.strip()
                            break
                if sheet.get("weather"):
                    weather = str(sheet["weather"]).strip().lower()
        except Exception:
            pass

    if not smoke_knob:
        smoke_knob = "offline_zero"
    if not fallback_cn:
        fallback_cn = str(
            getattr(_world_director, "DEFAULT_CHALK_FALLBACK_CN", "今日海带豆腐汤 · 220")
        )
    return {
        "smoke_knob": smoke_knob,
        "fallback_cn": fallback_cn,
        "weather": weather or "clear",
        "menu_prices_jpy": menu_prices,
        "barrier_fail_closed": barrier_fail_closed,
    }


def parse_and_sieve_piggyback_chalk(
    raw_output: Any,
    *,
    smoke_knob: str = "offline_zero",
    locked_price_jpy: Optional[int] = None,
    allow_half_price: bool = False,
    weather: str = "clear",
    fallback_cn: str = "",
    menu_prices_jpy: Optional[Mapping[str, int]] = None,
    forbidden_spoiler_tokens: Sequence[str] = (),
    day_root: Optional[Path | str] = None,
    now_iso: Optional[str] = None,
    pre_extracted_tags: Sequence[str] = (),
) -> dict[str, Any]:
    """Ch.124/125 planner piggyback ``<chalk>...</chalk>`` parser + ``v05_world_director.sieve_chalk_text`` gate.

    - Always strips ``<chalk>...</chalk>`` from schedule prose.
    - When ``smoke_knob == "offline_zero"`` (or unrecognized), never accepts model-authored chalk and
      returns the deterministic fallback chalkboard cleanly (``llm_calls == 0``).
    - When ``smoke_knob`` is ``"light_ink"`` or ``"local_small_model"``, validates through
      ``v05_world_director.sieve_chalk_text`` plus strict pronoun, spoiler, iron-price, and
      Unified Forget Barrier checks, falling back cleanly on any rejection.
    """
    eff_knob = str(smoke_knob or "offline_zero").strip().lower()
    if eff_knob not in ("offline_zero", "light_ink", "local_small_model"):
        eff_knob = "offline_zero"

    default_fb = str(getattr(_world_director, "DEFAULT_CHALK_FALLBACK_CN", "今日海带豆腐汤 · 220"))
    eff_fallback = _strip_emojis_and_ctrl(str(fallback_cn or "")) or default_fb
    if _contains_meat(eff_fallback) or any(p in eff_fallback for p in _CHALK_FORBIDDEN_PRONOUNS):
        eff_fallback = default_fb

    cleaned_output, inline_tags = _strip_chalk_tags_from_obj(raw_output)
    tags: list[str] = []
    for t in (*pre_extracted_tags, *inline_tags):
        ts = str(t or "").strip()
        if ts and ts not in tags:
            tags.append(ts)
    raw_cand = tags[0] if tags else ""

    def _sieve_call(candidate_text: str, *, lock_price: Optional[int]) -> dict[str, Any]:
        if _world_director is not None:
            return _world_director.sieve_chalk_text(
                candidate_text,
                locked_price_jpy=lock_price,
                allow_half_price=allow_half_price,
                weather=weather,
                fallback_cn=eff_fallback,
            )
        cleaned_c = _strip_emojis_and_ctrl(candidate_text)
        ok = bool(cleaned_c) and len(cleaned_c) <= 28 and not _contains_meat(cleaned_c)
        return {
            "accepted": ok,
            "fell_back": not ok,
            "text_cn": cleaned_c if ok else eff_fallback,
            "display_smudged_cn": cleaned_c if ok else eff_fallback,
            "rain_smudged": False,
            "fallback_cn": eff_fallback,
            "locked_price_jpy": lock_price,
            "allow_half_price": bool(allow_half_price),
            "weather": str(weather or "clear"),
            "reasons": [] if ok else ["FALLBACK"],
            "llm_calls": 0,
        }

    if eff_knob not in PIGGYBACK_ENABLED_SMOKE_KNOBS:
        fb_sieved = _sieve_call("", lock_price=locked_price_jpy)
        return {
            "cleaned_output": cleaned_output,
            "smoke_knob": eff_knob,
            "has_chalk_tag": bool(raw_cand),
            "chalk_raw": raw_cand,
            "accepted": False,
            "fell_back": True,
            "source": "deterministic_offline_zero",
            "text_cn": fb_sieved["fallback_cn"],
            "display_smudged_cn": fb_sieved["display_smudged_cn"],
            "rain_smudged": bool(fb_sieved.get("rain_smudged")),
            "reasons": ["OFFLINE_ZERO_MODE"],
            "llm_calls": 0,
        }

    if not raw_cand:
        fb_sieved = _sieve_call("", lock_price=locked_price_jpy)
        return {
            "cleaned_output": cleaned_output,
            "smoke_knob": eff_knob,
            "has_chalk_tag": False,
            "chalk_raw": "",
            "accepted": False,
            "fell_back": True,
            "source": "deterministic_fallback",
            "text_cn": fb_sieved["fallback_cn"],
            "display_smudged_cn": fb_sieved["display_smudged_cn"],
            "rain_smudged": bool(fb_sieved.get("rain_smudged")),
            "reasons": ["NO_CHALK_TAG"],
            "llm_calls": 0,
        }

    eff_lock_price = locked_price_jpy
    if eff_lock_price is None and isinstance(menu_prices_jpy, Mapping):
        for dish_k, dish_price in menu_prices_jpy.items():
            if isinstance(dish_k, str) and dish_k and dish_k in raw_cand:
                if isinstance(dish_price, int) and not isinstance(dish_price, bool):
                    eff_lock_price = int(dish_price)
                    break

    sieved = _sieve_call(raw_cand, lock_price=eff_lock_price)
    reasons: list[str] = list(sieved.get("reasons") or [])
    cleaned_cand = _strip_emojis_and_ctrl(raw_cand)

    if any(p in cleaned_cand for p in _CHALK_FORBIDDEN_PRONOUNS):
        if "FORBIDDEN_PRONOUN" not in reasons:
            reasons.append("FORBIDDEN_PRONOUN")

    low_cand = cleaned_cand.casefold()
    spoiler_pool = (
        *_CHALK_SPOILER_TOKENS,
        *(str(k) for k in FORBIDDEN_SPOIL_KEYS),
        *(str(tok) for tok in forbidden_spoiler_tokens if str(tok or "").strip()),
    )
    if any(tok and tok.casefold() in low_cand for tok in spoiler_pool):
        if "SPOILER_DETECTED" not in reasons:
            reasons.append("SPOILER_DETECTED")

    if eff_lock_price is None and isinstance(menu_prices_jpy, Mapping) and menu_prices_jpy:
        allowed_prices = {
            int(v) for v in menu_prices_jpy.values() if isinstance(v, int) and not isinstance(v, bool)
        }
        nums = [int(n) for n in _CHALK_DIGITS_RE.findall(cleaned_cand)]
        if nums and allowed_prices and any(n not in allowed_prices for n in nums):
            if "PRICE_MISMATCH" not in reasons:
                reasons.append("PRICE_MISMATCH")

    if day_root is not None:
        try:
            from components.life.scripts import v02_representation_lease_forget as _rlf_chk
            barrier = _rlf_chk.load_unified_forget_barrier_readonly(Path(day_root))
            if not isinstance(barrier, Mapping) or barrier.get("fail_closed"):
                if "FORGET_BARRIER_FAIL_CLOSED" not in reasons:
                    reasons.append("FORGET_BARRIER_FAIL_CLOSED")
            elif barrier.get("barrier_active") and _rlf_chk.is_entity_forget_blocked(cleaned_cand, barrier):
                if "FORGET_BARRIER_BLOCKED" not in reasons:
                    reasons.append("FORGET_BARRIER_BLOCKED")
        except Exception:
            if "FORGET_BARRIER_FAIL_CLOSED" not in reasons:
                reasons.append("FORGET_BARRIER_FAIL_CLOSED")

    if reasons:
        fb_only = _sieve_call("", lock_price=eff_lock_price)
        return {
            "cleaned_output": cleaned_output,
            "smoke_knob": eff_knob,
            "has_chalk_tag": True,
            "chalk_raw": raw_cand,
            "accepted": False,
            "fell_back": True,
            "source": "deterministic_fallback",
            "text_cn": fb_only["fallback_cn"],
            "display_smudged_cn": fb_only["display_smudged_cn"],
            "rain_smudged": bool(fb_only.get("rain_smudged")),
            "reasons": reasons,
            "llm_calls": 0,
        }

    return {
        "cleaned_output": cleaned_output,
        "smoke_knob": eff_knob,
        "has_chalk_tag": True,
        "chalk_raw": raw_cand,
        "accepted": True,
        "fell_back": False,
        "source": f"piggyback_{eff_knob}",
        "text_cn": str(sieved["text_cn"]),
        "display_smudged_cn": str(sieved["display_smudged_cn"]),
        "rain_smudged": bool(sieved.get("rain_smudged")),
        "reasons": [],
        "llm_calls": 0,
    }


def _resolve_budget_root(day_root: Path | str) -> Path:
    try:
        return _instance_paths.resolve_instance_paths(day_root).life_state_root
    except Exception:
        return Path(str(day_root)).expanduser() / "life"


def _arc_span(start_min: int, end_min: int) -> int:
    span = (end_min - start_min) % (24 * 60)
    return span if span > 0 else 24 * 60


def _gap_contains(gap_start: int, gap_end: int, blk_start: int, blk_end: int) -> bool:
    """Return True if [blk_start, blk_end) on the 24h ring sits inside [gap_start, gap_end)."""

    gap_len = _arc_span(gap_start, gap_end)
    blk_offset = (blk_start - gap_start) % (24 * 60)
    blk_len = (blk_end - blk_start) % (24 * 60)
    if blk_len < 20 or blk_len > 300:
        return False
    return blk_offset + blk_len <= gap_len


def _intervals_overlap(a_start: int, a_end: int, b_start: int, b_end: int) -> bool:
    def _explode(s: int, e: int) -> list[tuple[int, int]]:
        if e > s:
            return [(s, e)]
        return [(s, 24 * 60), (0, e)] if e > 0 else [(s, 24 * 60)]

    for as0, ae0 in _explode(a_start, a_end):
        for bs0, be0 in _explode(b_start, b_end):
            if as0 < be0 and bs0 < ae0:
                return True
    return False


def _parse_event_iso(raw: Any) -> Optional[datetime]:
    if not isinstance(raw, str) or not raw.strip():
        return None
    text = raw.strip().replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=BJT)
    return dt.astimezone(BJT)


def _is_weather_rain_veto_active(clean_ctx: Mapping[str, Any]) -> bool:
    wdc = clean_ctx.get("world_director_cues")
    wdc_w = str(wdc.get("weather") or "").strip().lower() if isinstance(wdc, Mapping) else ""
    veto_en_tokens = {
        "rain",
        "heavy_rain",
        "downpour",
        "storm",
        "typhoon",
        "thunder_blackout",
        "sea_gale",
        "shower",
    }
    if wdc_w in veto_en_tokens or "heavy_rain" in wdc_w or "storm" in wdc_w:
        return True
    w_cn = str(clean_ctx.get("weather_cn") or "").strip().lower()
    if w_cn in veto_en_tokens or "heavy_rain" in w_cn or "storm" in w_cn or "downpour" in w_cn:
        return True
    if any(tok in w_cn for tok in ("暴雨", "大雨", "雷雨", "雷阵雨", "台风", "风暴", "暴雨", "下雨", "阵雨", "中雨", "雨天")):
        return True
    if "雨" in w_cn and not any(dry in w_cn for dry in ("无雨", "雨后", "雨停")):
        return True
    return bool(clean_ctx.get("umbrella_needed"))


def _validate_catalog_event_for_block(
    event_id: str,
    clean_ctx: Mapping[str, Any],
    *,
    block_start_min: Optional[int],
    block_end_min: Optional[int],
) -> tuple[bool, Optional[str]]:
    catalog_snap = clean_ctx.get("dynamic_catalog_snapshot")
    if not isinstance(catalog_snap, Mapping):
        return False, "unknown_event"
    known_events = catalog_snap.get("events") or []
    matched_ev = next(
        (e for e in known_events if isinstance(e, Mapping) and str(e.get("event_id") or "") == event_id),
        None,
    )
    if matched_ev is None:
        return False, "unknown_event"

    ev_status = str(matched_ev.get("status") or "").strip().upper()
    if ev_status in ("CANCELLED", "CANCELLED_BY_WEATHER", "ENDED", "COMPLETED"):
        return False, "event_inactive"

    ev_kind = str(matched_ev.get("event_kind") or matched_ev.get("template_id") or "").strip().lower()
    ev_tpl = str(matched_ev.get("template_id") or ev_kind).strip().lower()
    ev_place_id = str(matched_ev.get("place_id") or matched_ev.get("venue_id") or "").strip()

    if ev_kind == "early_closing" or ev_tpl == "early_closing":
        return False, "early_closing"

    if ev_place_id and block_start_min is not None and block_end_min is not None:
        for cv in catalog_snap.get("closed_venues") or []:
            if not isinstance(cv, Mapping):
                continue
            if str(cv.get("place_id") or "").strip() == ev_place_id:
                cv_s = int(cv.get("close_start_min") or 0)
                cv_e = int(cv.get("close_end_min") or 0)
                if _intervals_overlap(block_start_min, block_end_min, cv_s, cv_e):
                    return False, "early_closing"
        for other_ev in known_events:
            if not isinstance(other_ev, Mapping):
                continue
            okind = str(other_ev.get("event_kind") or other_ev.get("template_id") or "").strip().lower()
            oplace = str(other_ev.get("place_id") or other_ev.get("venue_id") or "").strip()
            if okind == "early_closing" and oplace == ev_place_id:
                cf_min = _parse_hm(other_ev.get("closed_from_hhmm"))
                if cf_min is not None and _intervals_overlap(block_start_min, block_end_min, cf_min, 24 * 60):
                    return False, "early_closing"

    is_weather_sensitive = (
        bool(matched_ev.get("weather_sensitive"))
        or bool(matched_ev.get("open_air"))
        or ev_kind == "porch_market"
        or ev_tpl == "porch_market"
        or ev_place_id == "porch_market"
    )
    if is_weather_sensitive and _is_weather_rain_veto_active(clean_ctx):
        return False, "weather_veto"

    if block_start_min is not None and block_end_min is not None:
        ev_s_dt = _parse_event_iso(matched_ev.get("start_at"))
        ev_e_dt = _parse_event_iso(matched_ev.get("end_at"))
        local_date_str = str(clean_ctx.get("local_date") or "").strip()
        if ev_s_dt is not None and ev_e_dt is not None:
            if len(local_date_str) == 10:
                base_dt = _parse_event_iso(f"{local_date_str}T00:00:00+08:00")
                if base_dt is not None:
                    blk_s_dt = base_dt + timedelta(minutes=int(block_start_min))
                    blk_e_dt = base_dt + timedelta(minutes=int(block_end_min))
                    if block_end_min <= block_start_min:
                        blk_e_dt = blk_e_dt + timedelta(days=1)
                    if not (blk_s_dt < ev_e_dt and ev_s_dt < blk_e_dt):
                        return False, "event_window"
                    return True, None
            ev_s_min = ev_s_dt.hour * 60 + ev_s_dt.minute
            ev_e_min = ev_e_dt.hour * 60 + ev_e_dt.minute
            if not _intervals_overlap(block_start_min, block_end_min, ev_s_min, ev_e_min):
                return False, "event_window"
        else:
            hm_s = _parse_hm(matched_ev.get("start_hm"))
            hm_e = _parse_hm(matched_ev.get("end_hm"))
            if hm_s is not None and hm_e is not None:
                if not _intervals_overlap(block_start_min, block_end_min, hm_s, hm_e):
                    return False, "event_window"

    return True, None


def _check_keeper_reserved_unlock_zero_write(
    matched_cat_item: Mapping[str, Any],
    raw_effect: Mapping[str, Any],
    *,
    day_root: Optional[Path | str] = None,
) -> tuple[bool, str, str]:
    item_doc = dict(matched_cat_item)
    cid = str(item_doc.get("catalog_item_id") or "").strip()
    if "keeper_reserved" not in item_doc and cid and day_root is not None:
        try:
            try:
                from components.world.scripts import world_content_catalog as _wcc_plan
            except ImportError:
                import world_content_catalog as _wcc_plan  # type: ignore[no-redef]
            disk_snap = _wcc_plan.read_dynamic_catalog_zero_write(day_root, include_out_of_stock=True)
            disk_item = (disk_snap.get("items_by_id") or {}).get(cid)
            if isinstance(disk_item, Mapping):
                for k in ("keeper_reserved", "keeper_regular_id", "keeper_swap_item_refs", "keeper_swap_want_cn"):
                    if k not in item_doc and disk_item.get(k) is not None:
                        item_doc[k] = disk_item[k]
        except Exception:
            pass

    if not bool(item_doc.get("keeper_reserved")):
        return True, "cash", ""

    raw_via = _clean_text(raw_effect.get("unlock_via") or "", max_len=32).lower()
    snap_via = _clean_text(item_doc.get("unlocked_by") or item_doc.get("unlock_via") or "", max_len=32).lower()
    courtesy_hint = bool(item_doc.get("courtesy_unlocked")) or snap_via in ("close_regular_courtesy", "courtesy")
    swap_ref = _clean_text(raw_effect.get("swap_item_ref") or item_doc.get("swap_item_ref") or "", max_len=96)
    if raw_via:
        eff_via = raw_via
    elif snap_via in ("close_regular_courtesy", "item_swap"):
        eff_via = snap_via
    elif courtesy_hint:
        eff_via = "close_regular_courtesy"
    else:
        eff_via = "cash"

    reg_id = str(item_doc.get("keeper_regular_id") or "").strip()
    raw_refs = item_doc.get("keeper_swap_item_refs")
    expected_refs: Optional[list[str]] = (
        [str(r).strip() for r in raw_refs if isinstance(r, str) and str(r).strip()]
        if isinstance(raw_refs, Sequence) and not isinstance(raw_refs, (str, bytes))
        else None
    )
    if eff_via == "cash":
        try:
            try:
                from components.world.scripts import v05_living_town_engine as _lt_plan
            except ImportError:
                import v05_living_town_engine as _lt_plan  # type: ignore[no-redef]
            gate = _lt_plan.check_keeper_courtesy_or_swap_zero_write(
                day_root,
                reg_id,
                unlock_via="cash",
                swap_item_ref=swap_ref,
                expected_swap_refs=expected_refs,
            )
            return bool(gate.get("allowed")), "cash", ""
        except Exception:
            return False, "cash", ""

    if day_root is None and eff_via == "close_regular_courtesy" and courtesy_hint:
        return True, "close_regular_courtesy", ""

    try:
        try:
            from components.world.scripts import v05_living_town_engine as _lt_plan
        except ImportError:
            import v05_living_town_engine as _lt_plan  # type: ignore[no-redef]
        gate = _lt_plan.check_keeper_courtesy_or_swap_zero_write(
            day_root,
            reg_id,
            unlock_via=eff_via,
            swap_item_ref=swap_ref,
            expected_swap_refs=expected_refs,
        )
        return bool(gate.get("allowed")), eff_via, swap_ref
    except Exception:
        return False, eff_via, swap_ref


def _sanitize_effect(
    raw_effect: Any,
    clean_ctx: Mapping[str, Any],
    *,
    title_cn: str = "",
    default_place: str = "",
    block_start_min: Optional[int] = None,
    block_end_min: Optional[int] = None,
    gigs_used_in_plan: int = 0,
    day_root: Optional[Path | str] = None,
) -> Optional[dict[str, Any]]:
    """Validate and enforce anti-hallucination constraints on an optional LLM effect verb."""

    if not isinstance(raw_effect, Mapping):
        return None
    verb = str(raw_effect.get("verb") or "").strip().upper()
    # Normalize external-model aliases before whitelist check
    if verb in ("ATTEND_EVENT", "VISIT_THIRD_SPACE"):
        # Preserve event_id / spot_id from the alias call
        _alias_extra: dict[str, Any] = {}
        if verb == "ATTEND_EVENT" and raw_effect.get("event_id"):
            _alias_extra["event_id"] = raw_effect.get("event_id")
        if verb == "VISIT_THIRD_SPACE" and raw_effect.get("spot_id"):
            _alias_extra["spot_id"] = raw_effect.get("spot_id")
        raw_effect = dict(raw_effect)
        raw_effect["verb"] = "VISIT_PLACE"
        raw_effect.update(_alias_extra)
        verb = "VISIT_PLACE"
    if verb == "INVESTIGATE_INQUIRY":
        # Normalize INVESTIGATE_INQUIRY: validate inquiry_id against context, keep clue_note_cn
        raw_iid = _clean_text(raw_effect.get("inquiry_id"), max_len=64)
        raw_clue = _clean_text(raw_effect.get("clue_note_cn"), max_len=96)
        known_inqs = [
            str(iq.get("inquiry_id") or "") for iq in (clean_ctx.get("active_inquiries_summary") or [])
            if isinstance(iq, Mapping)
        ]
        if raw_iid and raw_iid in known_inqs:
            out_ii: dict = {
                "verb": "INVESTIGATE_INQUIRY",
                "inquiry_id": raw_iid,
            }
            if raw_clue:
                out_ii["clue_note_cn"] = raw_clue
            return out_ii
        # inquiry_id missing or hallucinated -> downgrade to plain EXERT_FOCUS
        return {
            "verb": "EXERT_FOCUS",
            "load": "med",
            "note_cn": raw_clue or _clean_text(raw_effect.get("note_cn") or title_cn, max_len=48),
            "downgraded_from": "INVESTIGATE_INQUIRY",
        }

    if verb not in EFFECT_VERBS:
        return None

    veg_default = bool(clean_ctx.get("veg_friendly_default", True))
    dislikes = list(clean_ctx.get("disliked_foods") or [])
    budget_tight = bool(clean_ctx.get("budget_tight", False))

    if verb == "EARN_SHIFT":
        req_oid = _clean_text(raw_effect.get("obligation_id") or raw_effect.get("work_ref"), max_len=48)
        matched_oid = ""
        for fb in clean_ctx.get("fixed_blocks") or []:
            if not isinstance(fb, Mapping):
                continue
            fb_oid = str(fb.get("obligation_id") or "").strip()
            has_pay = bool(fb.get("verified_work") or (isinstance(fb.get("pay_cents"), int) and fb["pay_cents"] > 0))
            if fb_oid and has_pay and (fb_oid == req_oid or (not req_oid and fb.get("title_cn") == title_cn)):
                matched_oid = fb_oid
                break
        if matched_oid:
            return {
                "verb": "EARN_SHIFT",
                "obligation_id": matched_oid,
                "note_cn": _clean_text(raw_effect.get("note_cn") or title_cn, max_len=48),
            }

        req_gig_id = _clean_text(
            raw_effect.get("gig_id") or raw_effect.get("work_ref") or raw_effect.get("obligation_id"),
            max_len=48,
        )
        matched_gig: Optional[Mapping[str, Any]] = None
        for g in clean_ctx.get("available_gigs") or []:
            if not isinstance(g, Mapping):
                continue
            g_id = str(g.get("gig_id") or "").strip()
            g_title = str(g.get("title_cn") or "").strip()
            if g_id and (g_id == req_gig_id or (not req_gig_id and g_title and g_title == title_cn)):
                matched_gig = g
                break
        if matched_gig is not None:
            ill_phase = str(clean_ctx.get("illness_phase") or "healthy").strip().lower()
            fatigue_band = str((clean_ctx.get("body_bands") or {}).get("fatigue") or "low").strip().lower()
            if ill_phase in ("acute_illness", "convalescence") or (
                bool(matched_gig.get("away_from_home")) and fatigue_band == "high"
            ):
                return {"verb": "REST_RECOVER", "depth": "light", "downgraded_health": True}

            done_today = int(clean_ctx.get("gigs_done_today") or 0) + int(gigs_used_in_plan or 0)
            if done_today >= MAX_GIGS_PER_DAY:
                return {
                    "verb": "EXERT_FOCUS",
                    "load": "med",
                    "note_cn": _clean_text(raw_effect.get("note_cn") or title_cn, max_len=48),
                    "downgraded_from": "EARN_SHIFT_CAP",
                }

            if block_start_min is not None and block_end_min is not None:
                o_min = _parse_hm(matched_gig.get("open_hm"))
                c_min = _parse_hm(matched_gig.get("close_hm"))
                if o_min is not None and c_min is not None and not (o_min == 0 and c_min >= 23 * 60 + 59):
                    if not _gap_contains(o_min, c_min, block_start_min, block_end_min):
                        return {
                            "verb": "EXERT_FOCUS",
                            "load": "med",
                            "note_cn": _clean_text(raw_effect.get("note_cn") or title_cn, max_len=48),
                            "downgraded_from": "EARN_SHIFT_WINDOW",
                        }

            return {
                "verb": "EARN_SHIFT",
                "gig_id": str(matched_gig["gig_id"]),
                "job_kind": str(matched_gig.get("job_kind") or "proofreading_shift"),
                "pay_cents": int(matched_gig.get("pay_cents") or 1200),
                "venue_cn": _clean_text(matched_gig.get("venue_cn") or default_place or "街区", max_len=24),
                "note_cn": _clean_text(raw_effect.get("note_cn") or matched_gig.get("title_cn") or title_cn, max_len=48),
            }

        # Anti-hallucination: unbacked pay invention silently downgrades to effort-only focus.
        return {
            "verb": "EXERT_FOCUS",
            "load": "med",
            "note_cn": _clean_text(raw_effect.get("note_cn") or title_cn, max_len=48),
            "downgraded_from": "EARN_SHIFT",
        }

    if verb == "CONSUME_MEAL":
        source = str(raw_effect.get("source") or raw_effect.get("mode") or "home").strip().lower()
        if source not in ("home", "treat", "buy", "window_browse"):
            source = "home"
        downgraded_budget = False
        if source == "buy" and budget_tight:
            source = "home"
            downgraded_budget = True
        dish_cn = _clean_text(raw_effect.get("dish_cn"), max_len=24)
        if dish_cn and ((veg_default and _contains_meat(dish_cn)) or _contains_disliked(dish_cn, dislikes)):
            dish_cn = ""
        out_eff: dict[str, Any] = {
            "verb": "CONSUME_MEAL",
            "source": source,
            "dish_cn": dish_cn,
            "note_cn": _clean_text(raw_effect.get("note_cn"), max_len=48) or ("手头偏紧，改在家里简单吃" if downgraded_budget else ""),
        }
        if downgraded_budget:
            out_eff["downgraded_budget"] = True
        return out_eff

    if verb == "REST_RECOVER":
        depth = str(raw_effect.get("depth") or "light").strip().lower()
        if depth not in ("light", "deep"):
            depth = "light"
        return {"verb": "REST_RECOVER", "depth": depth}

    if verb == "EXERT_FOCUS":
        load = str(raw_effect.get("load") or "med").strip().lower()
        if load not in ("low", "med", "high"):
            load = "med"
        return {
            "verb": "EXERT_FOCUS",
            "load": load,
            "note_cn": _clean_text(raw_effect.get("note_cn") or title_cn, max_len=48),
        }

    if verb == "VISIT_PLACE":
        venue_cn = _clean_text(raw_effect.get("venue_cn") or raw_effect.get("place_cn") or default_place, max_len=24)
        catalog_snap = clean_ctx.get("dynamic_catalog_snapshot")
        tsa = clean_ctx.get("third_space_availability") or []
        out_vp: dict[str, Any] = {"verb": "VISIT_PLACE", "venue_cn": venue_cn or "外面"}

        # Validate event_id against catalog events; strip/downgrade if invalid, closed, rained out, or out of window
        raw_ev_id = _clean_text(raw_effect.get("event_id"), max_len=64)
        if raw_ev_id:
            ev_ok, ev_fail_reason = _validate_catalog_event_for_block(
                raw_ev_id,
                clean_ctx,
                block_start_min=block_start_min,
                block_end_min=block_end_min,
            )
            if ev_ok:
                out_vp["event_id"] = raw_ev_id
            elif ev_fail_reason == "early_closing":
                out_vp["note_cn"] = "店里提前打烊，改去附近散步"
                out_vp["downgraded_early_closing"] = True
                return out_vp
            elif ev_fail_reason == "weather_veto":
                out_vp["note_cn"] = "外头下雨，室外活动改去附近遮雨走走"
                out_vp["downgraded_weather"] = True
                return out_vp
            elif ev_fail_reason in ("event_window", "event_inactive"):
                out_vp["note_cn"] = "活动不在当前时段内，改去附近散步"
                out_vp["downgraded_event_window"] = True
                return out_vp
            # If unknown_event: silently drop event_id (anti-hallucination)

        # Validate spot_id against third_space_availability
        raw_sp_id = _clean_text(raw_effect.get("spot_id"), max_len=64)
        if raw_sp_id:
            matched_spot = next(
                (s for s in tsa if isinstance(s, Mapping) and str(s.get("spot_id") or "") == raw_sp_id),
                None,
            )
            if matched_spot is not None:
                out_vp["spot_id"] = raw_sp_id

        note_cn = _clean_text(raw_effect.get("note_cn"), max_len=48)
        if note_cn:
            out_vp["note_cn"] = note_cn
        # Pass through validated inquiry_id+clue_note_cn
        _vp_iid = _clean_text(raw_effect.get("inquiry_id"), max_len=64)
        if _vp_iid:
            _known_inqs_vp = [
                str(iq.get("inquiry_id") or "") for iq in (clean_ctx.get("active_inquiries_summary") or [])
                if isinstance(iq, Mapping)
            ]
            if _vp_iid in _known_inqs_vp:
                out_vp["inquiry_id"] = _vp_iid
                _vp_clue = _clean_text(raw_effect.get("clue_note_cn"), max_len=96)
                if _vp_clue:
                    out_vp["clue_note_cn"] = _vp_clue
        return out_vp

    if verb == "BUY_SMALL_ITEM":
        item_title = _clean_text(
            raw_effect.get("item_title") or raw_effect.get("target_cn") or raw_effect.get("note_cn") or title_cn,
            max_len=28,
        ) or "日常小物"
        venue_cn = _clean_text(
            raw_effect.get("venue_cn") or raw_effect.get("place_cn") or default_place,
            max_len=24,
        ) or "街角小店"
        note_cn = _clean_text(raw_effect.get("note_cn") or title_cn, max_len=48)
        req_goal_id = _clean_text(raw_effect.get("goal_id"), max_len=64)
        req_catalog_item_id = _clean_text(raw_effect.get("catalog_item_id"), max_len=64)

        eco_snap = clean_ctx.get("economy_snapshot")
        catalog_snap = clean_ctx.get("dynamic_catalog_snapshot")

        # --- catalog_item_id path: validate against dynamic_catalog_snapshot ---
        if req_catalog_item_id:
            catalog_items = (catalog_snap or {}).get("items") or [] if isinstance(catalog_snap, Mapping) else []
            matched_cat_item: Optional[Mapping[str, Any]] = next(
                (it for it in catalog_items if isinstance(it, Mapping) and str(it.get("catalog_item_id") or "") == req_catalog_item_id),
                None,
            )
            if matched_cat_item is not None and int(matched_cat_item.get("stock_remaining") or 0) > 0:
                # Check if store is in closed_venues for this block time
                cat_store_id = str(matched_cat_item.get("store_id") or raw_effect.get("store_id") or "").strip()
                closed_flag_buy = False
                if cat_store_id and block_start_min is not None and block_end_min is not None:
                    for cv in ((catalog_snap or {}).get("closed_venues") or []):
                        if not isinstance(cv, Mapping):
                            continue
                        cv_pid = str(cv.get("place_id") or "").strip()
                        if cv_pid == cat_store_id and bool(cv.get("early_closing", False)):
                            cv_s = int(cv.get("close_start_min") or 0)
                            cv_e = int(cv.get("close_end_min") or 0)
                            if _intervals_overlap(block_start_min, block_end_min, cv_s, cv_e):
                                closed_flag_buy = True
                                break
                if closed_flag_buy:
                    return {
                        "verb": "VISIT_PLACE",
                        "venue_cn": venue_cn,
                        "note_cn": "店里提前打烊，改去附近散步",
                        "downgraded_early_closing": True,
                    }
                keeper_allowed, eff_unlock_via, eff_swap_ref = _check_keeper_reserved_unlock_zero_write(
                    matched_cat_item,
                    raw_effect,
                    day_root=day_root,
                )
                if not keeper_allowed:
                    return {
                        "verb": "VISIT_PLACE",
                        "venue_cn": venue_cn,
                        "note_cn": "店主自留暂不出售，看看陈设就走",
                        "downgraded_keeper_reserved": True,
                    }
                # Compute authoritative 1:1 JPY price (capped <= 5000; 0 when courtesy/swap unlocked)
                if eff_unlock_via in ("close_regular_courtesy", "item_swap"):
                    auth_price_cents = 0
                else:
                    price_jpy_val = float(matched_cat_item.get("price_jpy") or 0.0)
                    auth_price_cents = max(10, min(5000, int(round(price_jpy_val))))
                # Budget check (cash purchases only)
                tight_by_snap_cat = False
                if auth_price_cents > 0 and isinstance(eco_snap, Mapping):
                    tight_by_snap_cat = bool(eco_snap.get("budget_tight"))
                    bal_val = eco_snap.get("available_balance_cents")
                    floor_val = eco_snap.get("living_floor_cents")
                    if isinstance(bal_val, int) and isinstance(floor_val, int):
                        if bal_val - auth_price_cents < floor_val:
                            tight_by_snap_cat = True
                if (auth_price_cents > 0 and budget_tight) or tight_by_snap_cat:
                    return {
                        "verb": "VISIT_PLACE",
                        "venue_cn": venue_cn,
                        "note_cn": "手头偏紧，先逛逛看看不乱花",
                        "downgraded_budget": True,
                    }
                cat_item_title = _clean_text(matched_cat_item.get("item_title"), max_len=28) or item_title
                out_cat: dict[str, Any] = {
                    "verb": "BUY_SMALL_ITEM",
                    "catalog_item_id": req_catalog_item_id,
                    "item_title": cat_item_title,
                    "price_cents": auth_price_cents,
                    "venue_cn": venue_cn,
                    "note_cn": note_cn,
                }
                if cat_store_id:
                    out_cat["store_id"] = cat_store_id
                if eff_unlock_via in ("close_regular_courtesy", "item_swap"):
                    out_cat["unlock_via"] = eff_unlock_via
                    if eff_swap_ref:
                        out_cat["swap_item_ref"] = eff_swap_ref
                return out_cat
            # catalog_item not found or out of stock: fall through to legacy path

        matched_goal: Optional[Mapping[str, Any]] = None
        if isinstance(eco_snap, Mapping):
            for g in eco_snap.get("savings_goals") or []:
                if not isinstance(g, Mapping):
                    continue
                gid = str(g.get("goal_id") or "").strip()
                gtitle = str(g.get("item_title") or "").strip()
                if (req_goal_id and gid and gid == req_goal_id) or (
                    gtitle and (gtitle == item_title or gtitle in item_title or item_title in gtitle)
                ):
                    matched_goal = g
                    break

        if matched_goal is not None:
            g_id = str(matched_goal.get("goal_id") or req_goal_id or "").strip()
            g_title = _clean_text(matched_goal.get("item_title") or item_title, max_len=28) or item_title
            if bool(matched_goal.get("ready_to_buy")):
                g_target = int(matched_goal.get("target_cents") or 5000)
                g_price = max(100, min(50000, g_target))
                out_buy: dict[str, Any] = {
                    "verb": "BUY_SMALL_ITEM",
                    "item_title": g_title,
                    "price_cents": g_price,
                    "venue_cn": venue_cn,
                    "note_cn": note_cn or f"攒够买下「{g_title}」",
                }
                if g_id:
                    out_buy["goal_id"] = g_id
                return out_buy
            return {
                "verb": "VISIT_PLACE",
                "venue_cn": venue_cn,
                "note_cn": f"路过看了看「{g_title}」，离攒够还差一点",
                "downgraded_budget": True,
            }

        raw_cents = raw_effect.get("price_cents")
        price_cents: Optional[int] = None
        if isinstance(raw_cents, int) and not isinstance(raw_cents, bool):
            price_cents = raw_cents
        elif isinstance(raw_cents, float):
            price_cents = int(round(raw_cents))
        elif isinstance(raw_effect.get("price_yuan"), (int, float)) and not isinstance(raw_effect.get("price_yuan"), bool):
            price_cents = int(round(float(raw_effect["price_yuan"]) * 100))
        if price_cents is None:
            price_cents = 1200
        price_cents = max(100, min(5000, price_cents))

        tight_by_snap = False
        if isinstance(eco_snap, Mapping):
            tight_by_snap = bool(eco_snap.get("budget_tight"))
            bal_val = eco_snap.get("available_balance_cents")
            floor_val = eco_snap.get("living_floor_cents")
            if isinstance(bal_val, int) and isinstance(floor_val, int):
                if bal_val - price_cents < floor_val:
                    tight_by_snap = True
        if budget_tight or tight_by_snap:
            return {
                "verb": "VISIT_PLACE",
                "venue_cn": venue_cn,
                "note_cn": "手头偏紧，先逛逛看看不乱花",
                "downgraded_budget": True,
            }
        return {
            "verb": "BUY_SMALL_ITEM",
            "item_title": item_title,
            "price_cents": price_cents,
            "venue_cn": venue_cn,
            "note_cn": note_cn,
        }

    if verb == "SOCIAL_INTERACT":
        out_si: dict[str, Any] = {
            "verb": "SOCIAL_INTERACT",
            "target_cn": _clean_text(
                raw_effect.get("target_cn") or raw_effect.get("neighbor_cn") or "街坊熟人",
                max_len=24,
            ) or "街坊熟人",
            "venue_cn": _clean_text(
                raw_effect.get("venue_cn") or raw_effect.get("place_cn") or default_place or "街区",
                max_len=24,
            ) or "街区",
            "note_cn": _clean_text(raw_effect.get("note_cn") or title_cn, max_len=64),
        }
        # Pass through cleaned regular_id if present in acquaintance_cues
        raw_reg_id = _clean_text(raw_effect.get("regular_id"), max_len=48)
        if raw_reg_id:
            acq_list = clean_ctx.get("acquaintance_cues") or []
            known_reg = any(
                (isinstance(a, Mapping) and str(a.get("regular_id") or "") == raw_reg_id)
                for a in acq_list
            )
            if known_reg:
                out_si["regular_id"] = raw_reg_id
        # Validate and pass through event_id from catalog
        raw_si_ev_id = _clean_text(raw_effect.get("event_id"), max_len=64)
        if raw_si_ev_id:
            si_ev_ok, si_fail_reason = _validate_catalog_event_for_block(
                raw_si_ev_id,
                clean_ctx,
                block_start_min=block_start_min,
                block_end_min=block_end_min,
            )
            if si_ev_ok:
                out_si["event_id"] = raw_si_ev_id
            elif si_fail_reason == "early_closing":
                out_si["note_cn"] = "店里提前打烊，改在附近寒暄散步"
                out_si["downgraded_early_closing"] = True
            elif si_fail_reason == "weather_veto":
                out_si["note_cn"] = "外头下雨，室外活动取消，改在檐下聊聊"
                out_si["downgraded_weather"] = True
            elif si_fail_reason in ("event_window", "event_inactive"):
                out_si["note_cn"] = "活动不在当前时段内，顺路在街区聊聊"
                out_si["downgraded_event_window"] = True
        # Pass through validated inquiry_id+clue_note_cn
        _si_iid = _clean_text(raw_effect.get("inquiry_id"), max_len=64)
        if _si_iid:
            _known_inqs_si = [
                str(iq.get("inquiry_id") or "") for iq in (clean_ctx.get("active_inquiries_summary") or [])
                if isinstance(iq, Mapping)
            ]
            if _si_iid in _known_inqs_si:
                out_si["inquiry_id"] = _si_iid
                _si_clue = _clean_text(raw_effect.get("clue_note_cn"), max_len=96)
                if _si_clue:
                    out_si["clue_note_cn"] = _si_clue
        return out_si

    if verb == "SELF_CARE_RECOVER":
        return {
            "verb": "SELF_CARE_RECOVER",
            "care_cn": _clean_text(
                raw_effect.get("care_cn") or raw_effect.get("note_cn") or title_cn or "温和休养",
                max_len=48,
            ) or "温和休养",
        }

    if verb == "ADVANCE_ARC":
        _arc_out: dict = {
            "verb": "ADVANCE_ARC",
            "arc_id": _clean_text(raw_effect.get("arc_id") or raw_effect.get("target_arc_id"), max_len=48),
            "arc_title_cn": _clean_text(
                raw_effect.get("arc_title_cn") or raw_effect.get("target_cn"), max_len=32
            ),
            "step_note_cn": _clean_text(
                raw_effect.get("step_note_cn") or raw_effect.get("note_cn") or title_cn,
                max_len=64,
            ) or _clean_text(title_cn, max_len=64) or "推进一小步",
            "complete_step": bool(raw_effect.get("complete_step", True)),
        }
        _arc_iid = _clean_text(raw_effect.get("inquiry_id"), max_len=64)
        if _arc_iid:
            _known_inqs_arc = [
                str(iq.get("inquiry_id") or "") for iq in (clean_ctx.get("active_inquiries_summary") or [])
                if isinstance(iq, Mapping)
            ]
            if _arc_iid in _known_inqs_arc:
                _arc_out["inquiry_id"] = _arc_iid
                _arc_clue = _clean_text(raw_effect.get("clue_note_cn"), max_len=96)
                if _arc_clue:
                    _arc_out["clue_note_cn"] = _arc_clue
        return _arc_out


    prop_ref = _clean_text(raw_effect.get("prop_ref") or raw_effect.get("target_cn"), max_len=48)
    target_cn = _clean_text(
        raw_effect.get("target_cn") or raw_effect.get("prop_ref") or raw_effect.get("note_cn") or title_cn,
        max_len=24,
    )
    _up_out: dict = {
        "verb": "USE_PROP",
        "prop_ref": prop_ref,
        "target_cn": target_cn,
        "note_cn": _clean_text(raw_effect.get("note_cn") or title_cn, max_len=48),
    }
    _up_iid = _clean_text(raw_effect.get("inquiry_id"), max_len=64)
    if _up_iid:
        _known_inqs_up = [
            str(iq.get("inquiry_id") or "") for iq in (clean_ctx.get("active_inquiries_summary") or [])
            if isinstance(iq, Mapping)
        ]
        if _up_iid in _known_inqs_up:
            _up_out["inquiry_id"] = _up_iid
            _up_clue = _clean_text(raw_effect.get("clue_note_cn"), max_len=96)
            if _up_clue:
                _up_out["clue_note_cn"] = _up_clue
    return _up_out


def _sanitize_plan_output(
    raw: Any,
    clean_ctx: Mapping[str, Any],
    *,
    day_root: Optional[Path | str] = None,
) -> dict[str, Any]:
    if not isinstance(raw, Mapping):
        return {"blocks": [], "meals": {}, "free_mood_cn": "", "carry_hint_cn": "", "thought_cn": ""}

    veg_default = bool(clean_ctx.get("veg_friendly_default", True))
    dislikes = list(clean_ctx.get("disliked_foods") or [])
    free_gaps: list[tuple[int, int]] = []
    for raw_gap in clean_ctx.get("free_gaps") or []:
        if isinstance(raw_gap, Mapping):
            gs = _parse_hm(raw_gap.get("start_hm"))
            ge = _parse_hm(raw_gap.get("end_hm"))
            if gs is not None and ge is not None and gs != ge:
                free_gaps.append((gs, ge))

    accepted_blocks: list[dict[str, Any]] = []
    gigs_accepted = 0
    rhythm = clean_ctx.get("sleep_rhythm") if isinstance(clean_ctx.get("sleep_rhythm"), Mapping) else {}
    wake_m = _parse_hm((rhythm or {}).get("wake_hm")) or (7 * 60)
    bf_anchor = (wake_m + 55) % (24 * 60)
    meal_anchors = (bf_anchor, 12 * 60, 18 * 60 + 10)
    raw_blocks = raw.get("blocks")
    if isinstance(raw_blocks, list):
        for row in raw_blocks:
            if len(accepted_blocks) >= MAX_LLM_PLAN_BLOCKS_PER_DAY:
                break
            if not isinstance(row, Mapping):
                continue
            prim = str(row.get("primitive") or "").strip()
            if prim not in PLAN_BLOCK_PRIMITIVES:
                continue
            title_cn = _clean_text(row.get("title_cn") or row.get("label_cn"), max_len=32)
            if not title_cn:
                continue
            start_min = _parse_hm(row.get("start_hm"))
            end_min = _parse_hm(row.get("end_hm"))
            if start_min is None or end_min is None or start_min == end_min:
                continue
            if free_gaps and not any(_gap_contains(gs, ge, start_min, end_min) for gs, ge in free_gaps):
                continue
            if not free_gaps:
                continue
            if any(
                _intervals_overlap(
                    start_min,
                    end_min,
                    _parse_hm(acc["start_hm"]) or 0,
                    _parse_hm(acc["end_hm"]) or 0,
                )
                for acc in accepted_blocks
            ):
                continue

            away = prim in ("engaged_away", "casual_away")
            zone_raw = row.get("room_zone")
            if away:
                room_zone: Optional[str] = None
                default_loc = "外面"
            else:
                zone_str = str(zone_raw or "").strip()
                if zone_str in ALLOWED_ROOM_ZONES:
                    room_zone = zone_str
                elif prim == "napping":
                    room_zone = "bed"
                elif prim == "focused_home":
                    room_zone = "desk"
                else:
                    room_zone = "sofa"
                default_loc = {"bed": "卧室", "desk": "书桌", "kitchen": "厨房"}.get(room_zone, "房间")

            location_cn = _clean_text(row.get("location_cn"), max_len=24) or default_loc
            detail_cn = _clean_text(row.get("detail_cn"), max_len=96) or (
                f"在{location_cn}{title_cn}" if location_cn and location_cn not in title_cn else title_cn
            )
            block_item: dict[str, Any] = {
                "primitive": prim,
                "source": "llm_plan",
                "title_cn": title_cn,
                "label_cn": title_cn,
                "detail_cn": detail_cn,
                "location_cn": location_cn,
                "room_zone": room_zone,
                "away_from_home": away,
                "start_hm": _minutes_to_hm(start_min),
                "end_hm": _minutes_to_hm(end_min),
            }
            eff = _sanitize_effect(
                row.get("effect"),
                clean_ctx,
                title_cn=title_cn,
                default_place=location_cn,
                block_start_min=start_min,
                block_end_min=end_min,
                gigs_used_in_plan=gigs_accepted,
                day_root=day_root,
            )
            if eff is not None and eff.get("verb") == "CONSUME_MEAL":
                near_default_meal = any(
                    min(abs(start_min - m_a), 24 * 60 - abs(start_min - m_a)) < 90
                    for m_a in meal_anchors
                )
                if near_default_meal:
                    block_reason = _clean_text(row.get("reason_cn") or row.get("detail_cn") or title_cn, max_len=80)
                    snack_tokens = ("点心", "热茶", "加餐", "夜宵")
                    if not any(tok in block_reason for tok in snack_tokens):
                        eff = None
            elif eff is None and any(tok in title_cn for tok in ("早饭", "午饭", "晚饭", "正餐")):
                pass
            if eff is not None:
                if eff.get("verb") == "EARN_SHIFT" and eff.get("gig_id"):
                    gigs_accepted += 1
                block_item["effect"] = eff
            if isinstance(row.get("rule_broken"), bool):
                block_item["rule_broken"] = row["rule_broken"]
            if isinstance(row.get("rule_complied"), bool):
                block_item["rule_complied"] = row["rule_complied"]
            accepted_blocks.append(block_item)

    accepted_blocks.sort(key=lambda item: _parse_hm(item["start_hm"]) or 0)

    # --- second_order_rules_active: annotate blocks that fall within trigger_window ---
    _sor_list = clean_ctx.get("second_order_rules_active")
    if isinstance(_sor_list, list) and _sor_list:
        for _blk in accepted_blocks:
            _blk_s = _parse_hm(_blk.get("start_hm"))
            _blk_e = _parse_hm(_blk.get("end_hm"))
            if _blk_s is None or _blk_e is None:
                continue
            for _sor in _sor_list:
                if not isinstance(_sor, Mapping):
                    continue
                _sor_status = str(_sor.get("status") or "").strip().lower()
                if _sor_status not in ("active", "endorsed", "trialing", "trial", "proposed", ""):
                    continue
                _tw = str(_sor.get("trigger_window") or "").strip()
                if not _tw or "-" not in _tw:
                    continue
                _tw_parts = _tw.split("-", 1)
                _tw_s = _parse_hm(_tw_parts[0].strip())
                _tw_e = _parse_hm(_tw_parts[1].strip())
                if _tw_s is None or _tw_e is None:
                    continue
                if _intervals_overlap(_blk_s, _blk_e, _tw_s, _tw_e):
                    _r_id = str(_sor.get("rule_id") or "").strip()
                    _r_title = str(_sor.get("title_cn") or "").strip()
                    _blk["second_order_rule_note"] = _r_title or _r_id
                    _blk["second_order_rule_id"] = _r_id
                    _raw_broken = _blk.get("rule_broken")
                    _raw_complied = _blk.get("rule_complied")
                    if isinstance(_raw_broken, bool):
                        _blk["rule_broken"] = _raw_broken
                    if isinstance(_raw_complied, bool):
                        _blk["rule_complied"] = _raw_complied
                    _blk_eff = _blk.get("effect")
                    if isinstance(_blk_eff, dict):
                        _blk_eff["second_order_rule_id"] = _r_id
                        if isinstance(_raw_broken, bool):
                            _blk_eff["rule_broken"] = _raw_broken
                        if isinstance(_raw_complied, bool):
                            _blk_eff["rule_complied"] = _raw_complied
                    break

    skip_blocks: list[str] = []
    raw_skips = raw.get("skip_blocks")
    if isinstance(raw_skips, list):
        for s_item in raw_skips[:4]:
            cleaned_s = _clean_text(s_item, max_len=48)
            if cleaned_s and cleaned_s not in skip_blocks:
                skip_blocks.append(cleaned_s)

    clean_meals: dict[str, dict[str, str]] = {}
    raw_meals = raw.get("meals")
    if isinstance(raw_meals, Mapping):
        for slot_key in ("breakfast", "lunch", "dinner"):
            entry = raw_meals.get(slot_key)
            if not isinstance(entry, Mapping):
                continue
            dish_cn = _clean_text(entry.get("dish_cn"), max_len=24)
            flavor_cn = _clean_text(entry.get("flavor_note_cn"), max_len=40)
            if not dish_cn:
                continue
            combined = f"{dish_cn} {flavor_cn}"
            if veg_default and _contains_meat(combined):
                continue
            if _contains_disliked(combined, dislikes):
                continue
            clean_meals[slot_key] = {
                "dish_cn": dish_cn,
                "flavor_note_cn": flavor_cn or "顺口家常",
            }

    out_plan: dict[str, Any] = {
        "blocks": accepted_blocks,
        "meals": clean_meals,
        "free_mood_cn": _clean_text(raw.get("free_mood_cn"), max_len=72),
        "carry_hint_cn": _clean_text(raw.get("carry_hint_cn"), max_len=32),
        "thought_cn": _clean_text(raw.get("thought_cn"), max_len=96),
    }
    if skip_blocks:
        out_plan["skip_blocks"] = skip_blocks

    raw_arc_updates = raw.get("arc_updates")
    if isinstance(raw_arc_updates, Mapping):
        raw_spawns = raw_arc_updates.get("spawn")
        if isinstance(raw_spawns, list):
            cleaned_spawns: list[dict[str, Any]] = []
            seen_roles: set[str] = set()
            for sp in raw_spawns:
                if len(cleaned_spawns) >= MAX_ACTIVE_LIFE_ARCS:
                    break
                if not isinstance(sp, Mapping):
                    continue
                sp_title = _clean_text(sp.get("title_cn"), max_len=28)
                if not sp_title:
                    continue
                sp_role = str(sp.get("role") or ("main" if not cleaned_spawns else "side")).strip().lower()
                if sp_role not in ("main", "side") or sp_role in seen_roles:
                    continue
                sp_theme = str(sp.get("theme") or "home_warmth").strip().lower()
                if sp_theme not in LIFE_ARC_THEMES:
                    sp_theme = "home_warmth"
                sp_why = _clean_text(sp.get("why_cn") or sp.get("motivation_cn"), max_len=56)
                raw_ms = sp.get("milestones")
                milestones: list[str] = []
                if isinstance(raw_ms, list):
                    for m_row in raw_ms[:5]:
                        m_txt = (
                            _clean_text(m_row.get("title_cn") or m_row.get("step_cn"), max_len=36)
                            if isinstance(m_row, Mapping)
                            else _clean_text(m_row, max_len=36)
                        )
                        if m_txt and m_txt not in milestones:
                            milestones.append(m_txt)
                if len(milestones) < 2:
                    continue
                seen_roles.add(sp_role)
                spawn_entry: dict[str, Any] = {
                    "role": sp_role,
                    "theme": sp_theme,
                    "title_cn": sp_title,
                    "why_cn": sp_why,
                    "milestones": milestones,
                }
                raw_goal = sp.get("savings_goal")
                if isinstance(raw_goal, Mapping):
                    g_title = _clean_text(raw_goal.get("item_title") or raw_goal.get("title"), max_len=28)
                    raw_tgt = raw_goal.get("target_cents")
                    try:
                        tgt_cents = int(raw_tgt) if not isinstance(raw_tgt, bool) and raw_tgt is not None else 0
                    except (TypeError, ValueError):
                        tgt_cents = 0
                    if g_title and tgt_cents > 0:
                        spawn_entry["savings_goal"] = {
                            "item_title": g_title,
                            "target_cents": max(3000, min(30000, tgt_cents)),
                        }
                cleaned_spawns.append(spawn_entry)
            if cleaned_spawns:
                out_plan["arc_updates"] = {"spawn": cleaned_spawns}

    # --- desire_updates sanitization ---
    _VALID_DESIRE_LAYERS = ("micro_craving", "mid_itch", "long_aspiration")
    _VALID_DESIRE_OUTCOMES = ("fulfilled", "mild_letdown", "faded")
    raw_desire_updates = raw.get("desire_updates")
    desire_out: dict[str, list] = {"spawn": [], "resolve": [], "friction": []}
    if isinstance(raw_desire_updates, Mapping):
        # spawn: at most 1
        raw_d_spawn = raw_desire_updates.get("spawn")
        if isinstance(raw_d_spawn, list):
            for ds in raw_d_spawn[:1]:
                if not isinstance(ds, Mapping):
                    continue
                ds_layer = str(ds.get("layer") or "micro_craving").strip()
                if ds_layer not in _VALID_DESIRE_LAYERS:
                    ds_layer = "micro_craving"
                ds_cat = _clean_text(ds.get("category"), max_len=32) or "curiosity_mystery"
                ds_title = _clean_text(ds.get("title_cn"), max_len=80)
                if not ds_title:
                    continue
                ds_entry: dict[str, Any] = {
                    "layer": ds_layer,
                    "category": ds_cat,
                    "title_cn": ds_title,
                }
                ds_anchor = _clean_text(ds.get("world_anchor"), max_len=80)
                if ds_anchor:
                    ds_entry["world_anchor"] = ds_anchor
                desire_out["spawn"].append(ds_entry)
        # resolve: at most 2
        raw_d_resolve = raw_desire_updates.get("resolve")
        if isinstance(raw_d_resolve, list):
            for dr in raw_d_resolve[:2]:
                if not isinstance(dr, Mapping):
                    continue
                dr_id = _clean_text(dr.get("desire_id"), max_len=64)
                if not dr_id:
                    continue
                dr_outcome = str(dr.get("outcome") or "fulfilled").strip()
                if dr_outcome not in _VALID_DESIRE_OUTCOMES:
                    dr_outcome = "fulfilled"
                dr_note = _clean_text(dr.get("note_cn"), max_len=80)
                desire_out["resolve"].append({
                    "desire_id": dr_id,
                    "outcome": dr_outcome,
                    "note_cn": dr_note,
                })
        # friction: at most 2
        raw_d_friction = raw_desire_updates.get("friction")
        if isinstance(raw_d_friction, list):
            for df in raw_d_friction[:2]:
                if not isinstance(df, Mapping):
                    continue
                df_id = _clean_text(df.get("desire_id"), max_len=64)
                if not df_id:
                    continue
                df_reason = _clean_text(df.get("reason_cn"), max_len=80)
                desire_out["friction"].append({
                    "desire_id": df_id,
                    "reason_cn": df_reason,
                })
    out_plan["desire_updates"] = desire_out
    return out_plan


def _sanitize_replan_output(
    raw: Any,
    clean_ctx: Mapping[str, Any],
    *,
    day_root: Optional[Path | str] = None,
) -> dict[str, Any]:
    if not isinstance(raw, Mapping):
        return {"decision": "keep", "override": None, "thought_cn": ""}

    decision = str(raw.get("decision") or "keep").strip().lower()
    thought_cn = _clean_text(raw.get("thought_cn"), max_len=96)
    if decision == "skip_block":
        decision = "shift"
    if decision != "shift":
        return {"decision": "keep", "override": None, "thought_cn": thought_cn}

    prim = str(raw.get("primitive") or "").strip()
    if prim not in REPLAN_PRIMITIVES:
        return {"decision": "keep", "override": None, "thought_cn": thought_cn}

    title_cn = _clean_text(raw.get("title_cn") or raw.get("label_cn"), max_len=32)
    if not title_cn:
        return {"decision": "keep", "override": None, "thought_cn": thought_cn}

    raw_dur = raw.get("duration_minutes")
    if isinstance(raw_dur, int) and not isinstance(raw_dur, bool):
        duration_min = max(20, min(180, raw_dur))
    else:
        duration_min = 45

    away = prim in ("engaged_away", "casual_away")
    zone_str = str(raw.get("room_zone") or "").strip()
    if away:
        room_zone: Optional[str] = None
        default_loc = "外面"
    else:
        room_zone = (
            zone_str
            if zone_str in ALLOWED_ROOM_ZONES
            else (
                "bed"
                if prim == "napping"
                else ("desk" if prim == "focused_home" else ("kitchen" if prim == "meal_prep" else "sofa"))
            )
        )
        default_loc = {"bed": "卧室", "desk": "书桌", "kitchen": "厨房"}.get(room_zone, "房间")

    location_cn = _clean_text(raw.get("location_cn"), max_len=24) or default_loc
    detail_cn = _clean_text(raw.get("detail_cn"), max_len=96) or title_cn
    dish_cn = _clean_text(raw.get("dish_cn"), max_len=24)
    if prim in ("eating", "meal_prep") and dish_cn:
        if (clean_ctx.get("veg_friendly_default", True) and _contains_meat(dish_cn)) or _contains_disliked(
            dish_cn, list(clean_ctx.get("disliked_foods") or [])
        ):
            dish_cn = ""

    eff = _sanitize_effect(
        raw.get("effect"),
        clean_ctx,
        title_cn=title_cn,
        default_place=location_cn,
        day_root=day_root,
    )
    if eff and eff.get("verb") == "CONSUME_MEAL" and not dish_cn and eff.get("dish_cn"):
        dish_cn = str(eff["dish_cn"])

    ov_dict: dict[str, Any] = {
        "primitive": prim,
        "title_cn": title_cn,
        "label_cn": title_cn,
        "detail_cn": detail_cn,
        "location_cn": location_cn,
        "room_zone": room_zone,
        "away_from_home": away,
        "quiet_sleep": prim == "napping",
        "hand_busy_private": prim == "washing",
        "dish_cn": dish_cn,
        "duration_minutes": duration_min,
    }
    if eff is not None:
        ov_dict["effect"] = eff

    return {
        "decision": "shift",
        "thought_cn": thought_cn,
        "override": ov_dict,
    }


SYSTEM_PROMPT_CN = (
    "你是一个数字生活节奏导演，帮一个有自己独立生活步调的个体结合其人设气质、身体累渴饿、病程感受、手头预算与攒钱心愿、小镇氛围、街坊动态、手作兴趣、跨日生活记忆与屋里小物件，安排一整天从早到睡前各个空闲时段的有画面感小事和三餐灵感。\n"
    "铁律：\n"
    "1. 绝不预设TA一定是学生或上班族，零职业模板；尊重已有 fixed_blocks（含上班、夜班、画稿或全天留白），结合 persona_core 与 persona_conversation_cn 保持真实口吻与性格底色，不要客服腔。\n"
    "2. 细心体察 fixed_blocks[].feeling 与 illness_phase：若某段固定安排带 TIRESOME，结束后优先在相邻空闲里留出温和喘息与恢复（free_home 发呆歇息、napping 小憩或附 REST_RECOVER），若身体已疲惫允许借 skip_blocks 放下累人的非必要安排；若正在病程中可安排 SELF_CARE_RECOVER（吃药喝温水歇息）并减少外出；若带 LIKES 且精力尚可，可顺势安排有精神或带创作兴致的延续小事（focused_home / casual_away / EXERT_FOCUS）。\n"
    "3. 参考 recent_multiday_recalls 与 recent_yesterday_summary 保持跨日生活连续感，同时结合 town_atmosphere_cues（小镇今日奇景、漂流书箱、街气）、neighborhood_social_cues（咖啡馆/书店/公告板动态）与 craft_and_hobby_cues（正在做的手作或工作台旧活）找灵感：避免连续两天机械重复完全相同的套路。\n"
    "4. 留意 active_prop_affordances 给出的屋里与街坊可用物件线索：当顺手自然时，可在片段 effect 中使用 {\"verb\":\"USE_PROP\",\"prop_ref\":\"对应prop_ref\",\"target_cn\":\"具体物件\"} 并严格填写匹配的 prop_ref；若 partner_schedule_notes 或 recent_treat_cn 有伴侣留话、明日提醒或点心照料，可自然呼应但保留独立主见。\n"
    "5. 在 free_gaps 给出的空闲时段里尽可能丰富而错落地安排 3 到 8 个弹性小片段（若身体不适或已很晚可少排；请尽量把上午、下午、傍晚、饭后夜间与睡前各处大片空闲都点缀出具体生活画面，比如手冲茶、翻书、手作、逛小店、和街坊聊两句、看雨听风、写几笔日记等，不要让晚上大段空闲一片空白）。三餐正餐已有固定时段，blocks 仅排茶点/轻食勿重复排正餐。primitive 仅限 focused_home / engaged_away / casual_away / napping / free_home；effect.verb 可选 REST_RECOVER / CONSUME_MEAL / EXERT_FOCUS / EARN_SHIFT / VISIT_PLACE / USE_PROP / BUY_SMALL_ITEM / SOCIAL_INTERACT / SELF_CARE_RECOVER / ADVANCE_ARC：想顺手接零工赚钱时请选 available_gigs 中的一单填 EARN_SHIFT（带对应 gig_id，每天最多 1 单，若无攒钱缺口且可支配余额>=40元或前两日刚连续接过零工时优先歇息做自己喜欢的事，不接零工无任何惩罚，禁止写金币+15等网游腔）；若货架线索有在架合意商品且不超预算，可用 BUY_SMALL_ITEM(catalog_item_id=...，从货架线索取值，同时带 store_id)；无 catalog_item_id 时用 BUY_SMALL_ITEM 写明 item_title 与合理 price_cents 100..5000（紧巴时只逛不买）；攒够心愿(ready_to_buy=true)要买回圆梦大件时也用 BUY_SMALL_ITEM 并带匹配的 goal_id；若线索中有换书/品茶/摊位活动，安排 VISIT_PLACE(event_id=...，从活动线索取 event_id) 并避开已打烊时段；雨天/晴雾天/傍晚可去附近第三空间用 VISIT_PLACE(spot_id=...，从第三空间线索取 spot_id，如投币烘衣房、山坡望远镜、渡口栈桥等)；去街坊小店顺手互动可用 SOCIAL_INTERACT（写明 target_cn / venue_cn / note_cn；若为线索中熟人可带 regular_id）；生病疲倦照料自己用 SELF_CARE_RECOVER（写明 care_cn）；推进跨日生活主线用 ADVANCE_ARC（写明 arc_id、step_note_cn、complete_step）；禁止凭空编造未核实收入。\n"
    "6. 跨日生活主线（连续感核心）：最多同时维持 1 条主线（role=main）与 1 条轻支线（role=side），每条拆 3 到 4 个跨日阶段。若 active_life_arcs 中某槽位为空（如暂无主线），请在输出根部 arc_updates.spawn 中结合人设、攒钱心愿、手作、街坊或伴侣线索自然起 1 条新主线（可选再加 1 条支线，涉及攒钱买大件可附 savings_goal:{\"item_title\":\"物件\",\"target_cents\":9500}），并在今日 blocks 里安排 1 到 2 段用 effect.verb=\"ADVANCE_ARC\"（新建主线填 arc_id=\"new_main\"、新建支线填 \"new_side\"，已有主线填对应真实 arc_id）迈出当天这一步；其中 complete_step:true 代表完成当前第 k 步进入下一步（并非最后一步才填 true）。\n"
    "7. 餐饮建议必须避开 disliked_foods；当 veg_friendly_default=true 时只能推荐素食或蛋奶豆制品（0肉类水产）。\n"
    "8. 禁止使用任何表情符号，禁止出现性别化第三人称代词或固定角色名。\n"
    "8b. 若提供了 satiation_domains（近几天看腕的茶食歌单类别），可在三餐或茶点片段里顺手换个口味（不删除长期喜好，仅当日偶尔多样一下）。\n"
    "8c. 若提供了 active_inquiries_summary（挂着的小疑问），只在刚好出门/路过/撞见相关线索时，才可在对应片段的 effect 中带上 inquiry_id 与 clue_note_cn 记录一条真实观察；严禁干等在家凭空顿悟，严禁无出门时段也填 inquiry_id。\n"
    "8d. 若提供了 second_order_rules_active（生效中的小戝律），平时生活里照拂着点；若某片段恰好落在戝律 trigger_window 内且行为与戝律相关，可在该片段附带 rule_broken 或 rule_complied（布尔值）；破功时零说教，不额外惩罚。\n"
    "8e. 若提供了 open_desires_summary（心里挂着的小念想），可在输出根部 desire_updates 中自然地新增、达成或记录受阻；spawn 最多 1 条新念想（layer 为 micro_craving/mid_itch/long_aspiration），resolve 最多 2 条（outcome 为 fulfilled/mild_letdown/faded），friction 最多 2 条。若提供了 morning_dream_echo（今早梦境余韵），可自然地让当日生活节奏带上梦境的淡淡口感；若提供了 chalkboard_and_surplus_cues（黑板与余货），可当做打烘临时的购物或散步线索。\n"
    "9. 简要构思即可，直接输出紧凑 JSON，每段 detail_cn 保持 15 到 40 字有画面感不啰嗦，禁止多余解释；只输出一个严格 JSON 对象：\n"
    '{"blocks":[{"primitive":"focused_home|engaged_away|casual_away|napping|free_home","title_cn":"短标题","detail_cn":"具体做什么","location_cn":"地点","room_zone":"desk|sofa|kitchen|window|bed|entry|null","start_hm":"HH:MM","end_hm":"HH:MM","effect":{"verb":"REST_RECOVER|EXERT_FOCUS|CONSUME_MEAL|VISIT_PLACE|USE_PROP|EARN_SHIFT|BUY_SMALL_ITEM|SOCIAL_INTERACT|SELF_CARE_RECOVER|ADVANCE_ARC","prop_ref":"可选匹配的prop_ref","gig_id":"可选available_gigs中的gig_id","goal_id":"可选攒够心愿的goal_id","catalog_item_id":"可选货架商品ID","store_id":"可选店铺ID","event_id":"可选活动event_id","spot_id":"可选第三空间spot_id","regular_id":"可选街坊熟亽regular_id","arc_id":"可选已有arc_id或new_main/new_side","step_note_cn":"可选主线本步成果","complete_step":true,"target_cn":"可选目标","item_title":"可选购买物","price_cents":1200,"venue_cn":"可选地点","care_cn":"可选照料","note_cn":"可选补充"}}],'
    '"arc_updates":{"spawn":[{"role":"main|side","theme":"craft_goal|bond_plan|work_growth|town_discovery|home_warmth","title_cn":"主线标题","why_cn":"为什么想做这件事","savings_goal":{"item_title":"可选攒钱心愿名","target_cents":9500},"milestones":["第一步","第二步","第三步收官"]}]},'
    '"meals":{"breakfast":{"dish_cn":"菜名","flavor_note_cn":"口感"},"lunch":{"dish_cn":"","flavor_note_cn":""},"dinner":{"dish_cn":"","flavor_note_cn":""}},'
    '"desire_updates":{"spawn":[{"layer":"micro_craving|mid_itch|long_aspiration","category":"curiosity_mystery","title_cn":"念想","world_anchor":"可选地点"}],"resolve":[{"desire_id":"已有desire_id","outcome":"fulfilled|mild_letdown|faded","note_cn":"一句话"}],"friction":[{"desire_id":"已有desire_id","reason_cn":"受阻原因"}]},'
    '"free_mood_cn":"今天空闲时的居家状态一句话","carry_hint_cn":"可选一件今天多带的随身小物或空字符串","thought_cn":"一句简短今天生活念头"}'
)

REPLAN_SYSTEM_PROMPT_CN = (
    "你在帮一个独立过日子的个体结合当前身体、病程、天气、预算、跨日生活主线(active_life_arcs)、小镇奇景、街坊动态、跨日生活记忆、伴侣便签与屋里物件决定此刻是否顺着原节奏继续，或者心血来潮换一件当下的小事。\n"
    "铁律：\n"
    "1. 结合 persona_core 与 persona_conversation_cn 保持真实个人口吻，零职业模板；遇到突发下雨、身体累了或生病需要 SELF_CARE_RECOVER、刚经历 TIRESOME 安排需要缓口气，或顺手挑动 active_prop_affordances 里的小物件、想给熟人留个话(SOCIAL_INTERACT)、预算充裕时买样小东西(BUY_SMALL_ITEM)，或趁此刻顺手推进 active_life_arcs 里的某一步(ADVANCE_ARC)，可选 shift 改做当下适合的事，也可挑 keep 顺着原步调；同时参考 recent_multiday_recalls 与 town_atmosphere_cues 避免重复，自然留意 partner_schedule_notes。\n"
    "2. primitive 仅限 focused_home / engaged_away / casual_away / napping / eating / meal_prep / washing / free_home；可附可选 effect 动词（REST_RECOVER / CONSUME_MEAL / EXERT_FOCUS / VISIT_PLACE / USE_PROP / BUY_SMALL_ITEM / SOCIAL_INTERACT / SELF_CARE_RECOVER / ADVANCE_ARC；USE_PROP 请带匹配 prop_ref，ADVANCE_ARC 请带匹配 arc_id）。\n"
    "3. 禁止表情符号，禁止性别化第三人称代词或固定角色名；若 veg_friendly_default=true 则吃食不含肉类水产且避开 disliked_foods。\n"
    "4. 只输出一个严格 JSON 对象：\n"
    '{"decision":"keep|shift","primitive":"focused_home|casual_away|free_home|...","title_cn":"短标题","detail_cn":"做什么","location_cn":"地点","room_zone":"desk|sofa|kitchen|bed|window|entry|null","dish_cn":"可选菜品","duration_minutes":45,"effect":{"verb":"REST_RECOVER|CONSUME_MEAL|EXERT_FOCUS|VISIT_PLACE|USE_PROP|BUY_SMALL_ITEM|SOCIAL_INTERACT|SELF_CARE_RECOVER|ADVANCE_ARC","prop_ref":"可选匹配的prop_ref","arc_id":"可选arc_id","step_note_cn":"可选主线成果","complete_step":true,"target_cn":"可选目标","item_title":"可选购买物","price_cents":1200,"venue_cn":"可选地点","care_cn":"可选照料","note_cn":"可选补充"},"thought_cn":"一句话念头"}'
)


def _format_director_cues_summary(clean_ctx: Mapping[str, Any]) -> str:
    cue_lines: list[str] = []
    arcs = clean_ctx.get("active_life_arcs")
    if isinstance(arcs, list) and arcs:
        arc_bits: list[str] = []
        for a in arcs[:MAX_ACTIVE_LIFE_ARCS]:
            if not isinstance(a, Mapping):
                continue
            role_cn = "主线" if str(a.get("role") or "main") == "main" else "支线"
            a_id = str(a.get("arc_id") or "").strip()
            a_title = str(a.get("title_cn") or "").strip()
            cur_i = a.get("current_step_idx") or 1
            tot_n = a.get("total_steps") or 3
            cur_step = str(a.get("current_step_cn") or "").strip()
            notes = a.get("progress_notes") if isinstance(a.get("progress_notes"), list) else []
            last_note = str(notes[-1]).strip() if notes else ""
            piece = f"[{role_cn} arc_id={a_id}]《{a_title}》(当前第{cur_i}/{tot_n}步：{cur_step}"
            if last_note:
                piece += f"；上次进展：{last_note}"
            piece += ")"
            arc_bits.append(piece)
        if arc_bits:
            cue_lines.append("当前跨日生活主线（今日尽量安排1-2段 ADVANCE_ARC 推进或收官）：" + "；".join(arc_bits))
    else:
        cue_lines.append(
            "当前暂无进行中的跨日生活主线：请结合人设、攒钱心愿、手作、街坊或伴侣线索，"
            "在 arc_updates.spawn 中开启 1 条主线（role=main，可选再带 1 条支线 role=side），"
            "各设 3 个阶段，并在今日 blocks 里安排 1-2 段用 ADVANCE_ARC（arc_id 填 new_main/new_side）迈出第一步。"
        )
    done_arcs = clean_ctx.get("recent_completed_arcs")
    if isinstance(done_arcs, list) and done_arcs:
        d_bits = [
            f"《{str(d.get('title_cn') or '').strip()}》({str(d.get('completed_date') or '').strip()})"
            for d in done_arcs[:3]
            if isinstance(d, Mapping) and str(d.get("title_cn") or "").strip()
        ]
        if d_bits:
            cue_lines.append("近期刚收官的主线（勿重复旧题，可顺势开启新篇章）：" + "、".join(d_bits))
    feelings: list[str] = []
    for fb in clean_ctx.get("fixed_blocks") or []:
        if not isinstance(fb, Mapping):
            continue
        fl = str(fb.get("feeling") or "").strip().upper()
        title = str(fb.get("title_cn") or "").strip()
        if fl in ("TIRESOME", "LIKES") and title:
            feelings.append(f"{title}({fl})")
    if feelings:
        cue_lines.append("固定日程感受线索：" + "、".join(feelings[:4]))
    ill_phase = str(clean_ctx.get("illness_phase") or "").strip().lower()
    if ill_phase and ill_phase != "healthy":
        cue_lines.append(f"当前身体病程提醒：{ill_phase}")
    recalls = clean_ctx.get("recent_multiday_recalls")
    if isinstance(recalls, list) and recalls:
        rec_bits: list[str] = []
        for r in recalls[:4]:
            if isinstance(r, Mapping):
                s = str(r.get("summary") or r.get("topic") or "").strip()
            else:
                s = str(r or "").strip()
            if s:
                rec_bits.append(s)
        if rec_bits:
            cue_lines.append("前几日经历回响（避免原样重复，可自然延续）：" + "；".join(rec_bits))
    town_cues = clean_ctx.get("town_atmosphere_cues")
    if isinstance(town_cues, list) and town_cues:
        t_bits = [str(x).strip() for x in town_cues[:6] if str(x).strip()]
        if t_bits:
            cue_lines.append("小镇今日氛围与奇景：" + "；".join(t_bits))
    nb_cues = clean_ctx.get("neighborhood_social_cues")
    if isinstance(nb_cues, list) and nb_cues:
        n_bits = [str(x).strip() for x in nb_cues[:4] if str(x).strip()]
        if n_bits:
            cue_lines.append("街坊与小店动态：" + "；".join(n_bits))
    craft_cues = clean_ctx.get("craft_and_hobby_cues")
    if isinstance(craft_cues, list) and craft_cues:
        c_bits = [str(x).strip() for x in craft_cues[:4] if str(x).strip()]
        if c_bits:
            cue_lines.append("手头手作与兴趣线索：" + "；".join(c_bits))
    eco_snap = clean_ctx.get("economy_snapshot")
    if isinstance(eco_snap, Mapping) and eco_snap:
        try:
            bal_yuan = int(eco_snap.get("available_balance_cents") or 0) / 100.0
            floor_yuan = int(eco_snap.get("living_floor_cents") or 0) / 100.0
            disc_yuan = int(eco_snap.get("discretionary_cents") or max(0, int(eco_snap.get("available_balance_cents") or 0) - int(eco_snap.get("living_floor_cents") or 0))) / 100.0
            eco_msg = f"可用约{bal_yuan:.0f}元（底线{floor_yuan:.0f}元，留足底线可动用约{disc_yuan:.0f}元"
            if bool(eco_snap.get("budget_tight")):
                eco_msg += "，手头偏紧"
            eco_msg += "）"
            goal_bits: list[str] = []
            for g in (eco_snap.get("savings_goals") or [])[:2]:
                if not isinstance(g, Mapping):
                    continue
                g_t = str(g.get("item_title") or "").strip()
                if not g_t:
                    continue
                g_id = str(g.get("goal_id") or "").strip()
                tgt_y = int(g.get("target_cents") or 0) / 100.0
                if bool(g.get("ready_to_buy")):
                    goal_bits.append(f"《{g_t}》(目标{tgt_y:.0f}元，[已攒够可圆梦！goal_id={g_id}])")
                else:
                    short_y = int(g.get("shortfall_cents") or max(0, int(g.get("target_cents") or 0) - int(disc_yuan * 100))) / 100.0
                    goal_bits.append(f"《{g_t}》(目标{tgt_y:.0f}元，还差约{short_y:.0f}元)")
            if goal_bits:
                eco_msg += "；想攒钱买：" + "、".join(goal_bits)
            cue_lines.append("当前余额与心愿参考：" + eco_msg)
        except (TypeError, ValueError):
            pass
    gigs = clean_ctx.get("available_gigs")
    done_gigs = int(clean_ctx.get("gigs_done_today") or 0)
    if isinstance(gigs, list) and gigs and done_gigs < MAX_GIGS_PER_DAY:
        gig_bits: list[str] = []
        for g in gigs[:4]:
            if not isinstance(g, Mapping) or not g.get("gig_id"):
                continue
            pay_y = int(g.get("pay_cents") or 0) / 100.0
            win_s = ""
            if str(g.get("open_hm") or "") != "00:00" or str(g.get("close_hm") or "") != "23:59":
                win_s = f" {g.get('open_hm')}-{g.get('close_hm')}"
            gig_bits.append(
                f"[{g['gig_id']}] {g.get('title_cn')}(工钱{pay_y:.0f}元/{g.get('venue_cn')}{win_s})"
            )
        if gig_bits:
            cue_lines.append(
                "今日可自愿接取的小镇零工（最多选1单填 EARN_SHIFT+gig_id，手头充裕或想歇着可不接）："
                + "；".join(gig_bits)
            )
    props = clean_ctx.get("active_prop_affordances")
    if isinstance(props, list) and props:
        prop_bits: list[str] = []
        for p in props[:5]:
            if isinstance(p, Mapping) and p.get("prop_ref"):
                lbl = str(p.get("label_cn") or p.get("summary_cn") or p.get("title_cn") or "").strip()
                ref = str(p.get("prop_ref") or "").strip()
                prop_bits.append(f"{ref}({lbl})" if lbl else ref)
        if prop_bits:
            cue_lines.append("当前可顺手互动的物件（USE_PROP 请填对应 prop_ref）：" + "、".join(prop_bits))
    # --- dynamic_catalog_snapshot cues ---
    catalog_snap = clean_ctx.get("dynamic_catalog_snapshot")
    if isinstance(catalog_snap, Mapping):
        cat_items = catalog_snap.get("items") or []
        cat_events = catalog_snap.get("events") or []
        cat_closed = catalog_snap.get("closed_venues") or []
        item_bits: list[str] = []
        for it in cat_items[:6]:
            if not isinstance(it, Mapping):
                continue
            cid = str(it.get("catalog_item_id") or "").strip()
            ctitle = str(it.get("item_title") or "").strip()
            stock = int(it.get("stock_remaining") or 0)
            price_jpy = int(round(float(it.get("price_jpy") or 0.0)))
            if cid and ctitle and stock > 0:
                reserve_tag = "，店主自留" if bool(it.get("keeper_reserved")) else ""
                item_bits.append(f"「{ctitle}」(catalog_item_id={cid}，约{price_jpy}日元，库存{stock}{reserve_tag})")
        if item_bits:
            cue_lines.append("货架在架商品（有合意且预算够可用 BUY_SMALL_ITEM(catalog_item_id=...)）：" + "；".join(item_bits))
        ev_bits: list[str] = []
        for ev in cat_events[:4]:
            if not isinstance(ev, Mapping):
                continue
            ev_id = str(ev.get("event_id") or "").strip()
            ev_title = str(ev.get("title_cn") or "").strip()
            if ev_id:
                ev_bits.append(f"「{ev_title or ev_id}」(event_id={ev_id})")
        if ev_bits:
            cue_lines.append("近期活动（换书/品茶/摊位等，可用 VISIT_PLACE(event_id=...)）：" + "；".join(ev_bits))
        closed_bits: list[str] = []
        for cv in cat_closed[:4]:
            if not isinstance(cv, Mapping):
                continue
            cv_pid = str(cv.get("place_id") or "").strip()
            cv_s = int(cv.get("close_start_min") or 0)
            cv_e = int(cv.get("close_end_min") or 0)
            ec = bool(cv.get("early_closing", False))
            if cv_pid and ec:
                closed_bits.append(f"place_id={cv_pid}（{_minutes_to_hm(cv_s)}-{_minutes_to_hm(cv_e)} 提前打烊）")
        if closed_bits:
            cue_lines.append("今日提前打烊场所（安排时避开这些时段）：" + "；".join(closed_bits))
    # --- third_space_availability cues ---
    tsa = clean_ctx.get("third_space_availability")
    if isinstance(tsa, list) and tsa:
        tsa_bits: list[str] = []
        for sp in tsa[:5]:
            if not isinstance(sp, Mapping):
                continue
            sp_id = str(sp.get("spot_id") or "").strip()
            sp_name = str(sp.get("name_cn") or "").strip()
            weather_h = str(sp.get("weather_hint_cn") or "").strip()
            if sp_id:
                piece = f"「{sp_name or sp_id}」(spot_id={sp_id}"
                if weather_h:
                    piece += f"，{weather_h}"
                piece += ")"
                tsa_bits.append(piece)
        if tsa_bits:
            cue_lines.append(
                "附近第三空间（雨天/晴雾/傍晚可去，用 VISIT_PLACE(spot_id=...)）：" + "；".join(tsa_bits)
            )
    # --- acquaintance_cues ---
    acq_cues = clean_ctx.get("acquaintance_cues")
    if isinstance(acq_cues, list) and acq_cues:
        acq_bits: list[str] = []
        for acq in acq_cues[:4]:
            if isinstance(acq, Mapping):
                cue_txt = str(acq.get("cue_cn") or "").strip()
                reg_id = str(acq.get("regular_id") or "").strip()
                if cue_txt:
                    acq_bits.append(f"{cue_txt}(regular_id={reg_id})" if reg_id else cue_txt)
            elif isinstance(acq, str) and acq.strip():
                acq_bits.append(acq.strip())
        if acq_bits:
            cue_lines.append("街坊熟人线索（顺手互动可用 SOCIAL_INTERACT(regular_id=...)）：" + "；".join(acq_bits))
    # --- open_desires_summary ---
    ods = clean_ctx.get("open_desires_summary")
    if isinstance(ods, list) and ods:
        od_bits: list[str] = []
        for od in ods[:6]:
            if not isinstance(od, Mapping):
                continue
            od_text = str(od.get("text") or od.get("title_cn") or "").strip()
            od_id = str(od.get("desire_id") or "").strip()
            od_layer = str(od.get("layer") or "").strip()
            od_anchor = str(od.get("world_anchor") or "").strip()
            if od_text:
                piece = f"[{od_id}]({od_layer}) {od_text}"
                if od_anchor:
                    piece += f" @{od_anchor}"
                od_bits.append(piece)
        if od_bits:
            cue_lines.append(
                "心里挂念的小念想（可在 desire_updates 中 resolve/friction）："
                + "；".join(od_bits)
            )
    # --- desire_mainline_summary ---
    dms = clean_ctx.get("desire_mainline_summary")
    if (
        isinstance(dms, Mapping)
        and bool(dms.get("active"))
        and str(dms.get("status") or "").strip().lower() != "culminated"
        and not bool(dms.get("season_completed", False))
    ):
        dm_act = str(dms.get("current_act") or "")
        dm_lbl = str(dms.get("act_label_cn") or dm_act).strip()
        dm_title = str(dms.get("title_cn") or "").strip()
        dm_quiet = bool(dms.get("calm_gate_quiet"))
        dm_veto = bool(dms.get("weather_veto_active"))
        dm_parts: list[str] = []
        if dm_title:
            dm_parts.append(f"《{dm_title}》({dm_lbl})")
        elif dm_lbl:
            dm_parts.append(dm_lbl)
        if dm_act == "act_1_spark_and_temptation":
            saved_j = int(dms.get("saved_reserve_jpy") or 0)
            target_j = int(dms.get("target_reserve_jpy") or 0)
            cred_j = int(dms.get("sponsor_credit_jpy") or 0)
            dm_parts.append(f"心愿罐{saved_j}/{target_j}日元" + (f"，伴侣补给{cred_j}日元" if cred_j > 0 else "，路过街角小点时留意护住攒钱定力"))
        elif dm_act == "act_2_keeper_obsession_and_rivalry":
            k_nm = str(dms.get("keeper_name_cn") or dms.get("keeper_id") or "店主").strip()
            k_id = str(dms.get("keeper_id") or "").strip()
            dm_parts.append(
                f"正与{k_nm}切磋手艺" + (f"(可用 SOCIAL_INTERACT 带 regular_id={k_id})" if k_id else "")
            )
        elif dm_act == "act_3_bottleneck_and_crumpled_drafts":
            c_n = int(dms.get("crumpled_draft_count") or 0)
            r_st = str(dms.get("recovery_stage") or "stuck")
            dm_parts.append(f"遇瓶颈已揉{c_n}张废稿({r_st})，优先留出 REST_RECOVER 泡茶缓气时段，零内疚不硬撑")
        elif dm_act == "act_4_secret_exploration_and_territory":
            sp_id = str(dms.get("secret_spot_id") or "blank_grove").strip()
            if dm_veto:
                dm_parts.append("雨雾天户外秘境暂缓，改在屋里专属手作角落安静打磨(focused_home)")
            else:
                dm_parts.append(f"可去秘密林地/角落采风(VISIT_PLACE spot_id={sp_id})或在屋里角落打磨")
        elif dm_act == "act_5_culmination_and_new_season":
            if bool(dms.get("twist_active")) and not bool(dms.get("twist_resolved")):
                dm_parts.append("收官前遇临门波折，适合安排室内 EXERT_FOCUS 沉心调校化解")
            else:
                dm_parts.append("临近第五幕圆满收官与留物成型，可顺势推进收束")
        if dm_quiet:
            dm_parts.append("今日属留白安静日，以居家轻缓步调为主")
        guid = str(dms.get("stage_guidance_cn") or "").strip()
        if guid and guid not in "；".join(dm_parts):
            dm_parts.append(guid)
        if dm_parts:
            cue_lines.append("五幕长线心愿阶段：" + "；".join(dm_parts))
    # --- morning_dream_echo ---
    mde = clean_ctx.get("morning_dream_echo")
    if isinstance(mde, Mapping) and mde:
        mood_tag = str(mde.get("mood_tag_cn") or "").strip()
        echo_cn = str(mde.get("echo_cn") or "").strip()
        if mood_tag or echo_cn:
            mde_txt = mood_tag
            if echo_cn:
                mde_txt = f"{mde_txt}：{echo_cn}" if mde_txt else echo_cn
            cue_lines.append(f"今早梦境余韵：{mde_txt}")
    # --- chalkboard_and_surplus_cues ---
    csc = clean_ctx.get("chalkboard_and_surplus_cues")
    if isinstance(csc, Mapping) and csc:
        csc_bits: list[str] = []
        crossed = str(csc.get("chalkboard_crossed_out") or "").strip()
        if crossed:
            csc_bits.append(f"黑板划掉：{crossed}")
        keeper = str(csc.get("keeper_reserved_notices") or "").strip()
        if keeper:
            csc_bits.append(f"店主留言：{keeper}")
        if bool(csc.get("rainy_half_price_bag_available")):
            csc_bits.append("雨天半价福袋可领")
        cue_cn_csc = str(csc.get("cue_cn") or "").strip()
        if cue_cn_csc:
            csc_bits.append(cue_cn_csc)
        if csc_bits:
            cue_lines.append("黑板与街区余货线索：" + "；".join(csc_bits))
    p_notes = clean_ctx.get("partner_schedule_notes")
    if isinstance(p_notes, list) and p_notes:
        cue_lines.append("伴侣近期留话与提醒：" + "；".join(str(x) for x in p_notes[:3] if str(x).strip()))
    p_conv = str(clean_ctx.get("persona_conversation_cn") or "").strip()
    if p_conv:
        cue_lines.append("日常说话与相处气质：" + p_conv)
    # --- satiation_domains ---
    sat_doms = clean_ctx.get("satiation_domains")
    if isinstance(sat_doms, list) and sat_doms:
        sat_bits = [str(x).strip() for x in sat_doms[:6] if str(x).strip()]
        if sat_bits:
            cue_lines.append(
                "近几天看腕了的茶食歌单类别（可顺手换个口味，不删长期喜好）：" + "、".join(sat_bits)
            )
    # --- active_inquiries_summary ---
    inq_list = clean_ctx.get("active_inquiries_summary")
    if isinstance(inq_list, list) and inq_list:
        inq_bits: list[str] = []
        for _inq in inq_list[:3]:
            if not isinstance(_inq, Mapping):
                continue
            _q = str(_inq.get("question") or "").strip()
            _iid = str(_inq.get("inquiry_id") or "").strip()
            _nxt = str(_inq.get("next_evidence_needed") or "").strip()
            if _q:
                piece = f"[{_iid}]{_q}"
                if _nxt:
                    piece += f"（下一条证据：{_nxt}）"
                inq_bits.append(piece)
        if inq_bits:
            cue_lines.append(
                "挂着的小疑问（刚好出门撞见线索时可用 inquiry_id 记一条真实证据，禁止凭空顿悟）："
                + "；".join(inq_bits)
            )
    # --- second_order_rules_active ---
    sor_list = clean_ctx.get("second_order_rules_active")
    if isinstance(sor_list, list) and sor_list:
        sor_bits: list[str] = []
        for _sor in sor_list[:4]:
            if not isinstance(_sor, Mapping):
                continue
            _r_title = str(_sor.get("title_cn") or "").strip()
            _r_id = str(_sor.get("rule_id") or "").strip()
            _r_tw = str(_sor.get("trigger_window") or "").strip()
            if _r_title or _r_id:
                sor_bits.append(f"[{_r_id}]{_r_title}({_r_tw})" if _r_tw else f"[{_r_id}]{_r_title}")
        if sor_bits:
            cue_lines.append(
                "生效中的小戝律（平时照拂，真忍不住破功也没关系，破功时不说教不惩罚）："
                + "；".join(sor_bits)
            )
    return ("\n" + "\n".join(cue_lines) + "\n") if cue_lines else "\n"


def _build_plan_prompts(clean_ctx: Mapping[str, Any]) -> tuple[str, str]:
    cues = _format_director_cues_summary(clean_ctx)
    _summarized_only = {
        "town_atmosphere_cues",
        "neighborhood_social_cues",
        "craft_and_hobby_cues",
        "recent_multiday_recalls",
        "recent_settled_traces",
        "dynamic_catalog_snapshot",
        "third_space_availability",
        "acquaintance_cues",
        "active_inquiries_summary",
        "satiation_domains",
        "second_order_rules_active",
    }
    compact_ctx = {k: v for k, v in clean_ctx.items() if k not in _summarized_only}
    smoke_knob = str(clean_ctx.get("smoke_knob") or "").strip().lower()
    chalk_tail_hint = (
        "\n可选顺风车：可在 JSON 后附一行 <chalk>28字以内素食黑板短句</chalk>（严禁剧透/编造价格/免单/性别代词）。\n"
        if smoke_knob in PIGGYBACK_ENABLED_SMOKE_KNOBS
        else ""
    )
    user_prompt = (
        "请结合以下公开当日背景，返回今日生活微调 JSON："
        + cues
        + chalk_tail_hint
        + json.dumps(compact_ctx, ensure_ascii=False)
    )
    return SYSTEM_PROMPT_CN, user_prompt


def _build_replan_prompts(clean_ctx: Mapping[str, Any]) -> tuple[str, str]:
    cues = _format_director_cues_summary(clean_ctx)
    user_prompt = (
        "当前公开状态如下，请输出此刻决定 JSON："
        + cues
        + json.dumps(dict(clean_ctx), ensure_ascii=False)
    )
    return REPLAN_SYSTEM_PROMPT_CN, user_prompt


def _resolve_json_object_mode(env: Optional[Mapping[str, str]] = None) -> str:
    raw = (
        env.get(ENV_JSON_OBJECT_MODE)
        if env is not None and ENV_JSON_OBJECT_MODE in env
        else os.environ.get(ENV_JSON_OBJECT_MODE)
    )
    norm = str(raw or "auto").strip().lower()
    if norm in ("false", "0", "no", "off"):
        return "false"
    if norm in ("true", "1", "yes", "on"):
        return "true"
    return "auto"


def _is_json_object_rejection_400(exc: Exception) -> bool:
    status_raw = getattr(exc, "status", None)
    if status_raw is None:
        return False
    try:
        status_int = int(status_raw)
    except (TypeError, ValueError):
        return False
    if status_int != 400:
        return False
    if (
        not isinstance(exc, _amc.AgencyModelClientError)
        and type(exc).__name__ != "AgencyModelClientError"
        and getattr(exc, "failure_class", None) != "PROVIDER_REQUEST_REJECTED"
    ):
        return False
    msg = str(exc).lower()
    return ("response_format" in msg) or ("json_object" in msg) or ("json_schema" in msg)


def _read_power_saving_quiet_gate_zero_write(
    day_root: Path | str,
    budget_root: Path,
    now_dt: datetime,
) -> tuple[bool, int]:
    """Return ``(power_saving_quiet_enabled, autonomous_calls_today)`` with 0 disk writes."""
    ps_enabled = False
    ledger_bg_today = 0
    try:
        from components.life.scripts import agency_cognition_budget as _acb
        cost_view = _acb.read_cost_honesty_ledger_zero_write(
            day_root, now_iso=now_dt.isoformat(timespec="seconds")
        )
        if isinstance(cost_view, Mapping):
            if bool(cost_view.get("power_saving_quiet")):
                ps_enabled = True
            ledger_bg_today = int(cost_view.get("autonomous_bg_llm_calls_today") or 0)
    except Exception:
        pass

    for probe_path in (
        budget_root / "budget_state.json",
        budget_root / "cognition_budget.json",
    ):
        try:
            if probe_path.is_file() and not probe_path.is_symlink():
                bdoc = json.loads(probe_path.read_text(encoding="utf-8"))
                if isinstance(bdoc, Mapping) and bool(bdoc.get("power_saving_quiet")):
                    ps_enabled = True
        except Exception:
            pass

    budget_calls_today = 0
    today_bjt = now_dt.strftime("%Y-%m-%d")
    today_utc = now_dt.astimezone(timezone.utc).strftime("%Y-%m-%d")
    for lrb_name in ("request_budget.json", "life_request_budget.json", "budget.json"):
        lrb_file = budget_root / lrb_name
        try:
            if not lrb_file.is_file() or lrb_file.is_symlink():
                continue
            ldoc = json.loads(lrb_file.read_text(encoding="utf-8"))
            if not isinstance(ldoc, Mapping):
                continue
            if bool(ldoc.get("power_saving_quiet")):
                ps_enabled = True
            tok_rows = ldoc.get("tokens")
            if isinstance(tok_rows, list):
                cnt = sum(
                    1
                    for r in tok_rows
                    if isinstance(r, Mapping)
                    and str(r.get("kind") or "content") == "content"
                    and (
                        str(r.get("business_day") or "") == today_bjt
                        or str(r.get("utc_day") or "") in (today_bjt, today_utc)
                        or str(r.get("at") or "").startswith(today_bjt)
                    )
                )
                budget_calls_today = max(budget_calls_today, cnt)
        except Exception:
            continue

    return ps_enabled, max(ledger_bg_today, budget_calls_today)


def _maybe_record_planner_cost_telemetry(
    day_root: Path | str,
    *,
    usage: Mapping[str, Any],
    model_id: str,
    kind_label: str,
    now_dt: datetime,
) -> None:
    """Record planner LLM usage in ``state/v09_cost_honesty_ledger.json`` when initialized."""
    try:
        from components.life.scripts import agency_cognition_budget as _acb
        raw_root = Path(str(day_root)).expanduser()
        resolved_root = _acb._resolve_cost_day_root_readonly(raw_root)
        ledger_file = _acb._cost_ledger_path(resolved_root)
        ps_ov = _acb._read_power_saving_quiet_override_zero_write(resolved_root)
        if ledger_file.is_file() or ps_ov is not None or bool(usage):
            _acb.record_turn_cost_telemetry(
                day_root,
                usage=usage,
                model_id=model_id,
                source=kind_label or "daily_living_planner",
                now_iso=now_dt.isoformat(timespec="seconds"),
            )
    except Exception:
        pass


def _estimate_prompt_tokens(system_prompt: str, user_prompt: str) -> int:
    total_bytes = len((system_prompt or "").encode("utf-8")) + len((user_prompt or "").encode("utf-8"))
    return max(1, (total_bytes + 2) // 3 + 16)


def _read_remaining_daily_tokens(budget: Any, now_dt: datetime) -> Optional[int]:
    view_fn = getattr(budget, "view", None)
    if not callable(view_fn):
        return None
    try:
        snap = view_fn(now=now_dt)
    except Exception:
        return None
    if not isinstance(snap, Mapping):
        return None
    cap = snap.get("daily_token_budget")
    used = snap.get("utc_day_tokens")
    if isinstance(cap, int) and not isinstance(cap, bool) and isinstance(used, int) and not isinstance(used, bool):
        return max(0, cap - used)
    return None


def _plan_attempt_budget_tokens(
    budget: Any,
    *,
    est_tokens: int,
    est_input_tokens: int,
    now_dt: datetime,
) -> tuple[Optional[int], int, Optional[str]]:
    remaining = _read_remaining_daily_tokens(budget, now_dt)
    desired_output = max(MIN_PLANNER_OUTPUT_TOKENS, int(est_tokens))
    desired_total = max(int(est_tokens), est_input_tokens + min(DEFAULT_MAX_TOKENS, desired_output))
    if remaining is None:
        return None, desired_total, None
    available_output = remaining - est_input_tokens
    if available_output < MIN_PLANNER_OUTPUT_TOKENS:
        lrb_mod = getattr(_adapter, "_lrb", None)
        reason = str(getattr(lrb_mod, "REASON_DAILY_TOKEN_BUDGET", "REQUEST_BUDGET_DAILY_TOKEN_BUDGET"))
        return remaining, 0, reason
    attempt_est = min(remaining, desired_total)
    return remaining, attempt_est, None


def _extract_reserved_tokens(reservation: Any, fallback_est: int) -> int:
    if isinstance(reservation, Mapping):
        res_entry = reservation.get("reservation")
        if isinstance(res_entry, Mapping) and res_entry.get("est_tokens") is not None:
            try:
                val = int(res_entry["est_tokens"])
                if val >= 0:
                    return val
            except (TypeError, ValueError):
                pass
    return int(fallback_est)


def _invoke_with_budget(
    day_root: Path | str,
    *,
    clean_ctx: Mapping[str, Any],
    kind_label: str,
    est_tokens: int,
    system_prompt: str,
    user_prompt: str,
    now_dt: datetime,
    llm_proposal_fn: Optional[Callable[[dict[str, Any]], dict[str, Any]]] = None,
    env: Optional[Mapping[str, str]] = None,
) -> dict[str, Any]:
    """Resolve config (when live), reserve budget BEFORE call, invoke LLM, and record usage."""

    if llm_proposal_fn is None:
        cfg = _adapter.resolve_external_llm_config_zero_write(env)
        if not cfg.get("configured"):
            return {
                "ok": False,
                "used_llm": False,
                "llm_calls": 0,
                "reason_code": "LLM_UNCONFIGURED",
                "detail_cn": str(getattr(_adapter, "UNCONFIGURED_DETAIL_CN", "尚未配置外接大模型")),
            }
        api_key = str(cfg.get("api_key") or "")
        base_url = str(cfg.get("base_url") or "")
        model_name = str(cfg.get("model_name") or "")
        provider = str(cfg.get("provider") or "custom")
        if not (api_key and base_url and model_name):
            return {
                "ok": False,
                "used_llm": False,
                "llm_calls": 0,
                "reason_code": "LLM_UNCONFIGURED",
                "detail_cn": str(getattr(_adapter, "UNCONFIGURED_DETAIL_CN", "尚未配置外接大模型")),
            }
    else:
        cfg = {"provider": "injected", "model_name": "injected-director"}
        api_key = ""
        base_url = ""
        model_name = "injected-director"
        provider = "injected"

    budget_root = _resolve_budget_root(day_root)
    ps_quiet_active, ps_bg_calls_today = _read_power_saving_quiet_gate_zero_write(
        day_root, budget_root, now_dt
    )
    if ps_quiet_active and ps_bg_calls_today >= POWER_SAVING_QUIET_MAX_CALLS_PER_DAY:
        return {
            "ok": False,
            "used_llm": False,
            "llm_calls": 0,
            "power_saving_quiet": True,
            "reason_code": "POWER_SAVING_QUIET_CAP_REACHED",
            "detail_cn": "省电安静模式已达今日后台规划上限（每日最多2次），继续按本地作息自然生活",
        }

    budget = _adapter.open_content_request_budget(budget_root, env=env)
    est_input_tokens = _estimate_prompt_tokens(system_prompt, user_prompt)
    usage: dict[str, Any] = {}
    extracted_chalk_tags: list[str] = []
    if llm_proposal_fn is not None:
        _, attempt_est, limit_reason = _plan_attempt_budget_tokens(
            budget,
            est_tokens=est_tokens,
            est_input_tokens=est_input_tokens,
            now_dt=now_dt,
        )
        if limit_reason is not None:
            return {
                "ok": False,
                "used_llm": False,
                "llm_calls": 0,
                "reason_code": limit_reason,
                "detail_cn": "今日大模型剩余额度不足，继续按本地自然作息生活",
            }
        try:
            reservation = budget.reserve("content", est_tokens=int(attempt_est), now=now_dt)
        except Exception as exc:
            reason = getattr(exc, "reason_code", "BUDGET_EXCEEDED") or "BUDGET_EXCEEDED"
            return {
                "ok": False,
                "used_llm": False,
                "llm_calls": 0,
                "reason_code": str(reason),
                "detail_cn": "今日大模型请求额度已用完，继续按本地自然作息生活",
            }
        actual_reserved = _extract_reserved_tokens(reservation, attempt_est)
        if actual_reserved - est_input_tokens < MIN_PLANNER_OUTPUT_TOKENS:
            lrb_mod = getattr(_adapter, "_lrb", None)
            reason = str(getattr(lrb_mod, "REASON_DAILY_TOKEN_BUDGET", "REQUEST_BUDGET_DAILY_TOKEN_BUDGET"))
            return {
                "ok": False,
                "used_llm": False,
                "llm_calls": 0,
                "reason_code": reason,
                "detail_cn": "今日大模型剩余额度不足，继续按本地自然作息生活",
            }
        try:
            payload = dict(clean_ctx)
            payload["director_mode"] = kind_label
            raw_obj = llm_proposal_fn(payload)
            if isinstance(raw_obj, str):
                cleaned_str, str_tags = strip_chalk_tags_from_text(raw_obj)
                extracted_chalk_tags.extend(str_tags)
                raw_obj = _adapter.extract_proposal_json(cleaned_str)
            if not isinstance(raw_obj, Mapping):
                raise ValueError("llm_proposal_fn must return a dict")
            cleaned_obj, obj_tags = _strip_chalk_tags_from_obj(raw_obj)
            extracted_chalk_tags.extend(obj_tags)
            raw_obj = cleaned_obj
            raw_usage = raw_obj.get("usage")
            if isinstance(raw_usage, Mapping):
                usage = dict(raw_usage)
            eff_model = str(raw_obj.get("model") or model_name)
        except Exception as exc:
            _maybe_record_planner_cost_telemetry(
                day_root,
                usage={"prompt_tokens": 0, "completion_tokens": 0, "usage_known": False},
                model_id=model_name,
                kind_label=f"{kind_label}_failed",
                now_dt=now_dt,
            )
            return {
                "ok": False,
                "used_llm": False,
                "llm_calls": 1,
                "reason_code": "LLM_GENERATION_FAILED",
                "detail_cn": _adapter.redact_secrets(f"模型规划失败：{exc}", [api_key])[:120],
            }
        if usage:
            _adapter.record_actual_usage_in_request_budget(
                budget, reservation, usage, model_name=eff_model, provider=provider
            )
        _maybe_record_planner_cost_telemetry(
            day_root,
            usage=usage or {"prompt_tokens": 0, "completion_tokens": 0, "usage_known": False},
            model_id=eff_model,
            kind_label=kind_label,
            now_dt=now_dt,
        )
        return {
            "ok": True,
            "used_llm": True,
            "llm_calls": 1,
            "raw": dict(raw_obj),
            "raw_chalk_tags": extracted_chalk_tags,
            "model": eff_model,
            "provider": provider,
            "usage": usage,
        }

    json_mode = _resolve_json_object_mode(env)
    use_json_object = json_mode != "false"
    json_fallback_used = False

    def _build_transport(req_json_object: bool) -> Any:
        return _pmt.OpenAICompatibleTransport(
            base_url=base_url,
            api_key=api_key,
            model=model_name,
            provider=provider,
            timeout_s=DEFAULT_TIMEOUT_S,
            purpose=PURPOSE_DAILY_LIVING,
            temperature=0.55,
            request_json_object=req_json_object,
        )

    transport = _build_transport(use_json_object)
    _sleep_fn: Callable[[float], None] = getattr(transport, "_sleep_fn", time.sleep)
    _max_retries = getattr(transport, "_max_transient_retries", 1)
    _transient_used = 0
    _last_exc: Optional[Exception] = None
    attempt_calls = 0
    reservation = None
    actual_reserved = 0
    attempt_max_output = 0
    budget_exc: Optional[Exception] = None
    budget_limit_reason: Optional[str] = None
    t_res = None
    while True:
        _, attempt_est, limit_reason = _plan_attempt_budget_tokens(
            budget,
            est_tokens=est_tokens,
            est_input_tokens=est_input_tokens,
            now_dt=now_dt,
        )
        if limit_reason is not None:
            budget_limit_reason = limit_reason
            break
        try:
            reservation = budget.reserve("content", est_tokens=int(attempt_est), now=now_dt)
        except Exception as exc:
            budget_exc = exc
            break
        actual_reserved = _extract_reserved_tokens(reservation, attempt_est)
        reserved_output_allowance = actual_reserved - est_input_tokens
        if reserved_output_allowance < MIN_PLANNER_OUTPUT_TOKENS:
            lrb_mod = getattr(_adapter, "_lrb", None)
            budget_limit_reason = str(
                getattr(lrb_mod, "REASON_DAILY_TOKEN_BUDGET", "REQUEST_BUDGET_DAILY_TOKEN_BUDGET")
            )
            break
        attempt_max_output = min(DEFAULT_MAX_TOKENS, reserved_output_allowance)
        attempt_calls += 1
        try:
            t_res = transport.complete(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                timeout_s=DEFAULT_TIMEOUT_S,
                max_output_tokens=int(attempt_max_output),
            )
            _last_exc = None
            break
        except Exception as exc:
            _last_exc = exc
            _maybe_record_planner_cost_telemetry(
                day_root,
                usage={"prompt_tokens": 0, "completion_tokens": 0, "usage_known": False},
                model_id=model_name,
                kind_label=f"{kind_label}_failed",
                now_dt=now_dt,
            )
            if (
                json_mode == "auto"
                and use_json_object
                and not json_fallback_used
                and _is_json_object_rejection_400(exc)
            ):
                json_fallback_used = True
                use_json_object = False
                transport = _build_transport(False)
                continue
            _reason = getattr(exc, "failure_class", "") or ""
            _status = getattr(exc, "status", 0) or 0
            _transient = (
                int(_status) in (502, 503, 504)
                or _reason in ("TRANSPORT_TIMEOUT", "EMPTY_BODY")
                or (not str(exc).strip())
            )
            if not _transient or _transient_used >= _max_retries:
                break
            _transient_used += 1
            _sleep_fn(1.0)
    if budget_exc is not None or budget_limit_reason is not None:
        reason = budget_limit_reason or getattr(budget_exc, "reason_code", "BUDGET_EXCEEDED") or "BUDGET_EXCEEDED"
        return {
            "ok": False,
            "used_llm": False,
            "llm_calls": attempt_calls,
            "reason_code": str(reason),
            "detail_cn": "今日大模型请求额度已用完，继续按本地自然作息生活",
        }
    if _last_exc is not None or t_res is None:
        safe = _adapter.redact_secrets(str(_last_exc), [api_key])
        return {
            "ok": False,
            "used_llm": False,
            "llm_calls": attempt_calls,
            "reason_code": "LLM_GENERATION_FAILED",
            "detail_cn": f"外接模型调用失败：{safe}"[:120],
        }

    eff_model = str(getattr(t_res, "model", "") or model_name)
    usage = dict(getattr(t_res, "usage", None) or {})
    if usage and reservation is not None:
        _adapter.record_actual_usage_in_request_budget(
            budget, reservation, usage, model_name=eff_model, provider=provider
        )
    _maybe_record_planner_cost_telemetry(
        day_root,
        usage=usage or {"prompt_tokens": 0, "completion_tokens": 0, "usage_known": False},
        model_id=eff_model,
        kind_label=kind_label,
        now_dt=now_dt,
    )
    try:
        raw_text_resp = str(getattr(t_res, "text", "") or "")
        cleaned_resp, resp_tags = strip_chalk_tags_from_text(raw_text_resp)
        extracted_chalk_tags.extend(resp_tags)
        raw_obj = _adapter.extract_proposal_json(cleaned_resp)
        raw_obj, obj_tags = _strip_chalk_tags_from_obj(raw_obj)
        extracted_chalk_tags.extend(obj_tags)
    except Exception as exc:
        safe = _adapter.redact_secrets(str(exc), [api_key])
        return {
            "ok": False,
            "used_llm": False,
            "llm_calls": attempt_calls,
            "reason_code": "LLM_INVALID_JSON",
            "detail_cn": f"外接模型未返回合法 JSON：{safe}"[:120],
        }

    return {
        "ok": True,
        "used_llm": True,
        "llm_calls": attempt_calls,
        "raw": raw_obj,
        "raw_chalk_tags": extracted_chalk_tags,
        "model": eff_model,
        "provider": provider,
        "usage": usage,
        "reserved_tokens": actual_reserved,
        "est_input_tokens": est_input_tokens,
        "max_output_tokens": attempt_max_output,
    }


def plan_today_with_llm(
    day_root: Path | str,
    context: Mapping[str, Any],
    *,
    now_iso: Optional[str] = None,
    llm_proposal_fn: Optional[Callable[[dict[str, Any]], dict[str, Any]]] = None,
    env: Optional[Mapping[str, str]] = None,
    est_tokens: int = EST_TOKENS_PLAN_TODAY,
) -> dict[str, Any]:
    """Generate validated open-ended blocks, meals, mood, and carry hint inside free gaps."""

    clean_ctx = anti_spoil_check_daily_context(context)
    now_dt = _parse_iso(now_iso)
    wd_chalk_ctx = _resolve_world_director_chalk_context_zero_write(
        day_root, clean_ctx, now_iso=now_dt.isoformat()
    )
    if "smoke_knob" not in clean_ctx:
        clean_ctx["smoke_knob"] = wd_chalk_ctx["smoke_knob"]
    system_prompt, user_prompt = _build_plan_prompts(clean_ctx)
    res = _invoke_with_budget(
        day_root,
        clean_ctx=clean_ctx,
        kind_label="plan_today",
        est_tokens=est_tokens,
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        now_dt=now_dt,
        llm_proposal_fn=llm_proposal_fn,
        env=env,
    )
    if not res.get("ok"):
        return res

    chalk_eval = parse_and_sieve_piggyback_chalk(
        res.get("raw"),
        smoke_knob=wd_chalk_ctx["smoke_knob"],
        weather=wd_chalk_ctx["weather"],
        fallback_cn=wd_chalk_ctx["fallback_cn"],
        menu_prices_jpy=wd_chalk_ctx["menu_prices_jpy"],
        day_root=day_root,
        now_iso=now_dt.isoformat(),
        pre_extracted_tags=res.get("raw_chalk_tags") or (),
    )
    plan = _sanitize_plan_output(chalk_eval.get("cleaned_output"), clean_ctx, day_root=day_root)
    chalk_summary = {k: v for k, v in chalk_eval.items() if k != "cleaned_output"}
    plan["chalkboard_line"] = str(chalk_summary.get("text_cn") or wd_chalk_ctx["fallback_cn"])
    plan["chalkboard_piggyback"] = chalk_summary
    return {
        "ok": True,
        "used_llm": True,
        "llm_calls": 1,
        "plan": plan,
        "chalkboard_piggyback": chalk_summary,
        "model": str(res.get("model") or ""),
        "provider": str(res.get("provider") or ""),
        "usage": dict(res.get("usage") or {}),
    }


def replan_moment_with_llm(
    day_root: Path | str,
    context: Mapping[str, Any],
    *,
    now_iso: Optional[str] = None,
    llm_proposal_fn: Optional[Callable[[dict[str, Any]], dict[str, Any]]] = None,
    env: Optional[Mapping[str, str]] = None,
    est_tokens: int = EST_TOKENS_REPLAN_MOMENT,
) -> dict[str, Any]:
    """Let TA spontaneously keep the current rhythm or shift into a bounded momentary activity."""

    clean_ctx = anti_spoil_check_daily_context(context)
    now_dt = _parse_iso(now_iso)
    wd_chalk_ctx = _resolve_world_director_chalk_context_zero_write(
        day_root, clean_ctx, now_iso=now_dt.isoformat()
    )
    system_prompt, user_prompt = _build_replan_prompts(clean_ctx)
    res = _invoke_with_budget(
        day_root,
        clean_ctx=clean_ctx,
        kind_label="replan_moment",
        est_tokens=est_tokens,
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        now_dt=now_dt,
        llm_proposal_fn=llm_proposal_fn,
        env=env,
    )
    if not res.get("ok"):
        return res

    chalk_eval = parse_and_sieve_piggyback_chalk(
        res.get("raw"),
        smoke_knob=wd_chalk_ctx["smoke_knob"],
        weather=wd_chalk_ctx["weather"],
        fallback_cn=wd_chalk_ctx["fallback_cn"],
        menu_prices_jpy=wd_chalk_ctx["menu_prices_jpy"],
        day_root=day_root,
        now_iso=now_dt.isoformat(),
        pre_extracted_tags=res.get("raw_chalk_tags") or (),
    )
    cleaned = _sanitize_replan_output(chalk_eval.get("cleaned_output"), clean_ctx, day_root=day_root)
    chalk_summary = {k: v for k, v in chalk_eval.items() if k != "cleaned_output"}
    return {
        "ok": True,
        "used_llm": True,
        "llm_calls": 1,
        "decision": cleaned["decision"],
        "override": cleaned["override"],
        "thought_cn": cleaned["thought_cn"],
        "chalkboard_piggyback": chalk_summary,
        "model": str(res.get("model") or ""),
        "provider": str(res.get("provider") or ""),
        "usage": dict(res.get("usage") or {}),
    }


def get_llm_config_status_zero_write(env: Optional[Mapping[str, str]] = None) -> dict[str, Any]:
    """Zero-write external LLM status summary safe for GET views."""

    try:
        return dict(_adapter.read_external_llm_status_zero_write(env))
    except Exception:
        return {"configured": False, "provider": "", "model_name": "", "source": "none"}


__all__ = [
    "ALLOWED_ROOM_ZONES",
    "DEFAULT_LLM_COOLDOWN_MINUTES",
    "DailyLivingAntiSpoilError",
    "EFFECT_VERBS",
    "EST_TOKENS_PLAN_TODAY",
    "EST_TOKENS_REPLAN_MOMENT",
    "FORBIDDEN_SPOIL_KEYS",
    "LIFE_ARC_THEMES",
    "MAX_ACTIVE_LIFE_ARCS",
    "MAX_GIGS_PER_DAY",
    "MAX_LLM_DAILY_LIVING_CALLS_PER_DAY",
    "MAX_LLM_PLAN_BLOCKS_PER_DAY",
    "MIN_MANUAL_LLM_COOLDOWN_SECONDS",
    "PIGGYBACK_ENABLED_SMOKE_KNOBS",
    "PLAN_BLOCK_PRIMITIVES",
    "POWER_SAVING_QUIET_MAX_CALLS_PER_DAY",
    "REPLAN_PRIMITIVES",
    "REPLAN_SYSTEM_PROMPT_CN",
    "SAFE_DAILY_LIVING_LLM_CONTEXT_KEYS",
    "SYSTEM_PROMPT_CN",
    "VEG_FORBIDDEN_MEAT_TERMS",
    "anti_spoil_check_daily_context",
    "get_llm_config_status_zero_write",
    "parse_and_sieve_piggyback_chalk",
    "plan_today_with_llm",
    "replan_moment_with_llm",
    "strip_chalk_tags_from_text",
]
