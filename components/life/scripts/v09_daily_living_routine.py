#!/usr/bin/env python3
"""NyAiro v0.9 Open-Ended 24h Daily Living Engine + Optional LLM Director.

Decouples universal physical/circadian states (5 orthogonal primitives on a 24h
circadian ring) from arbitrary human schedules and identities (zero hardcoded
career or student templates, zero occupation enum sprawl).

Core guarantees:
1. Blank open-ended default (``neutral_resident``): zero invented courses, zero
   forced campus/club/study blocks, zero hardcoded ``校园卡`` or ``速写本``.
2. Multi-source zero-write read composition: character pack ``obligations`` with
   explicit slots, worn accessories, world commitments, acute sick-leave rest,
   shared home veg recipes, catalog food accents, and conversation dislike filters.
3. Full circadian ring (mod 1440): normal sleepers, late sleepers, and night-shift
   daytime sleepers (with cross-midnight ``end_hm < start_hm`` blocks) all share
   one geometric model.
4. Optional LLM director (``llm_control.enabled=False`` by default): bounded,
   anti-spoil-checked, budget-reserved planning for spontaneous free-gap plans
   and momentary mood shifts while keeping ``GET`` 100% zero-write and ``llm_calls == 0``.
5. Pure LF, UTF-8 without BOM, zero emojis, zero hardcoded names/pronouns, and
   vegetarian-friendly default dishes.
"""
from __future__ import annotations

import copy
import hashlib
import json
import re
import sys
import unicodedata
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

_SCRIPTS_DIR = Path(__file__).resolve().parent
_REPO_ROOT = _SCRIPTS_DIR.parents[2]
_WORLD_SCRIPTS_DIR = _REPO_ROOT / "components" / "world" / "scripts"
_PHONE_DIR = _REPO_ROOT / "components" / "phone"
for _entry in (str(_REPO_ROOT), str(_SCRIPTS_DIR), str(_WORLD_SCRIPTS_DIR), str(_PHONE_DIR)):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

try:
    from components.life.scripts import life_dwell as _dwell
    from components.life.scripts import state_tx_guard as _tx
except ImportError:  # pragma: no cover
    import life_dwell as _dwell
    import state_tx_guard as _tx  # type: ignore[no-redef]

try:
    from components.life.scripts import v09_daily_living_llm_planner as _llm_planner
except ImportError:  # pragma: no cover
    import v09_daily_living_llm_planner as _llm_planner  # type: ignore[no-redef]

try:
    from components.world.scripts import instance_paths as _instance_paths
except ImportError:  # pragma: no cover
    import instance_paths as _instance_paths  # type: ignore[no-redef]


SCHEMA = "life.v09.daily_living.v1"
STATE_REL_PATH = ("life", "v09_daily_living_state.json")
MAX_COURSES_PER_DAY = 6
MAX_BLOCKS_PER_DAY = 8
MAX_TIMETABLE_TITLE = 40
MAX_NOTE_CHARS = 80
MAX_ITEM_CHARS = 30
MAX_RECENT_NOTES = 6
MAX_DATE_OVERRIDES = 14
MAX_OPERATION_KEY_CHARS = 120
MAX_OP_RECEIPTS = 64

BJT = timezone(timedelta(hours=8))
_EPOCH = datetime(2000, 1, 1, tzinfo=BJT)

WEEKDAY_CN: dict[int, str] = {
    1: "周一",
    2: "周二",
    3: "周三",
    4: "周四",
    5: "周五",
    6: "周六",
    7: "周日",
}

_HM_RE = re.compile(r"^(?:[01]\d|2[0-3]):[0-5]\d$")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

DEFAULT_SLEEP_RHYTHM: dict[str, str] = {
    "wake_hm": "07:30",
    "sleep_hm": "23:15",
    "weekend_wake_hm": "08:30",
}

DEFAULT_WEEKLY_SCHEDULE: dict[str, list[dict[str, Any]]] = {
    str(d): [] for d in range(1, 8)
}
# Compatibility alias retained for existing callers; clean blank open schedule.
DEFAULT_WEEKLY_TIMETABLE: dict[str, list[dict[str, Any]]] = DEFAULT_WEEKLY_SCHEDULE

PRIMITIVES: frozenset[str] = frozenset({
    "sleeping",
    "napping",
    "washing",
    "meal_prep",
    "eating",
    "focused_home",
    "engaged_away",
    "casual_away",
    "free_home",
})

BLOCK_PRIMITIVES: frozenset[str] = frozenset({
    "engaged_away",
    "casual_away",
    "focused_home",
    "free_home",
    "napping",
})

ALLOWED_ROOM_ZONES: frozenset[str] = frozenset({
    "bed",
    "desk",
    "kitchen",
    "entry",
    "window",
    "sofa",
})

PARTNER_ALLOWED_ACTIONS: frozenset[str] = frozenset({
    "bring_meal_treat",
    "leave_sleep_note",
    "leave_return_note",
    "leave_after_class_note",
    "leave_outing_note",
    "quiet_company",
    "quiet_study_company",
    "update_schedule",
    "update_timetable",
    "upsert_date_override",
    "update_sleep_rhythm",
    "update_llm_control",
    "llm_plan_today",
    "llm_replan_now",
})

SUBJECT_ONLY_ACTIONS: frozenset[str] = frozenset({
    "start_activity",
    "finish_activity",
    "skip_block",
    "start_meal",
    "finish_meal",
    "start_sleep",
    "wake_up",
    "attend_class",
    "start_study",
    "finish_study",
    "take_nap",
    "go_to_library",
    "attend_club",
    "go_errand_outing",
    "prepare_meal",
    "take_shower",
})

ALL_ALLOWED_ACTIONS: frozenset[str] = PARTNER_ALLOWED_ACTIONS | SUBJECT_ONLY_ACTIONS

SMUGGLED_ACTOR_KEYS: frozenset[str] = frozenset({
    "actor_side",
    "author_side",
    "author",
    "uid",
    "user_id",
    "subject_id",
    "chiyo_id",
    "role",
})

_DEFAULT_LLM_CONTROL: dict[str, Any] = {
    "enabled": False,
    "auto_daily_plan": True,
    "cooldown_minutes": _llm_planner.DEFAULT_LLM_COOLDOWN_MINUTES,
    "veg_friendly_default": True,
    "last_plan_date": "",
    "last_call_at": "",
    "last_decision_cn": "",
    "last_model": "",
    "last_error_cn": "",
    "calls_today": 0,
    "calls_date": "",
}

_AWAY_PRIMITIVES: frozenset[str] = frozenset({"engaged_away", "casual_away"})
_AWAY_LEGACY_KINDS: frozenset[str] = frozenset({
    "engaged_away",
    "casual_away",
    "in_class",
    "library_study",
    "club_activity",
    "errand_outing",
})

# Expanded vegetarian / egg / dairy / tofu / noodle / porridge rotation.
_VEG_BREAKFASTS: tuple[tuple[str, str], ...] = (
    ("热豆浆与红豆包", "豆香温热、甜而不腻"),
    ("奶香吐司配煎蛋", "奶香松软、蛋香温柔"),
    ("小米南瓜粥与花卷", "绵软暖胃、带着南瓜的清甜"),
    ("桂圆红枣燕麦碗", "温润香甜、饱腹轻柔"),
    ("葱花鸡蛋饼配热茶", "外酥里嫩、茶汤清暖"),
    ("黑芝麻糊配烤馒头片", "浓香醇厚、微脆温和"),
    ("蔬菜蛋花小馄饨", "清汤暖胃、馅心鲜爽"),
    ("核桃全麦贝果配燕麦饮", "麦香扎实、温和不腻"),
)
_VEG_LUNCHES: tuple[tuple[str, str], ...] = (
    ("番茄鸡蛋面", "酸甜开胃、汤头清爽"),
    ("滑蛋土豆盖饭", "蛋香绵密、土豆软糯"),
    ("清汤时蔬面", "清汤鲜美、蔬菜爽口"),
    ("香菇油菜豆腐饭", "菌香浓郁、豆腐滑嫩"),
    ("青椒土豆丝盖饭", "爽脆下饭、微咸家常"),
    ("玉米胡萝卜鸡蛋炒饭", "粒粒分明、清甜不油"),
    ("酸汤菌菇手工面", "微酸开胃、菇香清亮"),
    ("麻酱时蔬荞麦拌面", "酱香醇厚、爽利耐饿"),
)
_VEG_DINNERS: tuple[tuple[str, str], ...] = (
    ("暖胃豆腐羹与杂粮饭", "豆腐滑嫩、杂粮暖胃"),
    ("菌菇蛋花汤面", "菌菇鲜香、蛋花轻柔"),
    ("桂花红豆粥配烤馒头片", "桂花清甜、红豆绵软"),
    ("山药南瓜清炖", "山药粉糯、南瓜甘甜"),
    ("番茄豆腐炖粉丝", "汤汁浓郁、暖身舒缓"),
    ("莲藕花生玉米甜汤与小点", "清润甘甜、轻巧不胀肚"),
    ("白菜香菇煨面", "软和入味、热气温柔"),
    ("红薯小米粥配蒸蛋", "温柔绵滑、夜里好消化"),
)

_MEAL_LABEL_TO_SLOT: dict[str, str] = {
    "早饭": "breakfast",
    "早餐": "breakfast",
    "醒后简餐": "breakfast",
    "午饭": "lunch",
    "午餐": "lunch",
    "中段正餐": "lunch",
    "晚饭": "dinner",
    "晚餐": "dinner",
    "晚间正餐": "dinner",
}

_JOURNAL_TITLES: dict[str, str] = {
    "sleep_note": "枕边留言",
    "after_class_note": "回来再看",
    "return_note": "回来再看",
    "study_company": "安静陪伴",
    "quiet_company": "安静陪伴",
    "outing_note": "出门留言",
    "llm_plan": "今日小规划",
    "llm_replan": "念头微调",
}

_WORLD_FOOD_KEYWORDS: tuple[str, ...] = ("catalog", "storefront", "menu", "food", "dish", "drink")
_WORLD_WEATHER_KEYWORDS: tuple[str, ...] = ("weather", "season", "climate")
_UMBRELLA_ITEM_CN = "折叠晴雨伞"
_MAX_SCHEDULE_SPAN_MINUTES = 16 * 60


class DailyLivingError(Exception):
    """Structured refusal with an explicit HTTP status and reason code."""

    def __init__(self, status_code: int, reason_code: str, detail: Any = "") -> None:
        super().__init__(str(detail) or reason_code)
        self.status_code = int(status_code)
        self.reason_code = str(reason_code)
        self.detail = detail


# ---------------------------------------------------------------------------------------------
# Small deterministic helpers
# ---------------------------------------------------------------------------------------------


def _strip_so(text: str) -> str:
    return "".join(
        ch for ch in text if unicodedata.category(ch) != "So" and not unicodedata.category(ch).startswith("C")
    )


def _parse_iso_strict(raw: Any) -> Optional[datetime]:
    if not isinstance(raw, str) or not raw.strip():
        return None
    text = raw.strip().replace("Z", "+00:00")
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=BJT)
    return moment.astimezone(BJT)


def _parse_now(now_iso: Optional[str]) -> datetime:
    parsed = _parse_iso_strict(now_iso)
    return parsed if parsed is not None else datetime.now(BJT)


def _safe_int(value: Any, default: int = 0) -> int:
    if isinstance(value, bool):
        return default
    if isinstance(value, int):
        return int(value)
    if isinstance(value, str):
        try:
            return int(value.strip())
        except ValueError:
            return default
    return default


def _hm_to_minutes(hm: str) -> int:
    hour, minute = hm.split(":")
    return int(hour) * 60 + int(minute)


def _minutes_to_hm(total: int) -> str:
    val = int(total) % (24 * 60)
    return f"{val // 60:02d}:{val % 60:02d}"


def _validate_hm(value: Any, field: str) -> str:
    if not isinstance(value, str) or not _HM_RE.match(value.strip()):
        raise DailyLivingError(400, "INVALID_TIME_FORMAT", f"{field} must be a strict HH:MM string")
    return value.strip()


def _block_duration_min(start_hm: str, end_hm: str) -> int:
    start_m = _hm_to_minutes(start_hm)
    end_m = _hm_to_minutes(end_hm)
    if start_m == end_m:
        return 0
    return (end_m - start_m) % (24 * 60)


def _sanitize_text(value: Any, *, field: str, max_len: int, required: bool = True) -> str:
    if not isinstance(value, str):
        if required:
            raise DailyLivingError(400, "INVALID_FIELDS", f"{field} must be a string")
        return ""
    cleaned = " ".join(_strip_so(value.replace("\r", " ").replace("\n", " ")).split())
    if not cleaned:
        if required:
            raise DailyLivingError(400, "INVALID_FIELDS", f"{field} must not be blank")
        return ""
    return cleaned[:max_len]


def _is_regular_file(path: Path) -> bool:
    try:
        if path.is_symlink() or path.parent.is_symlink() or path.parent.parent.is_symlink():
            return False
        return path.is_file()
    except OSError:
        return False


def _assert_safe_state_path(day_root: Path | str, state_path: Path) -> None:
    raw_root = Path(str(day_root)).expanduser()
    resolved_root = state_path.parent.parent
    for candidate in (raw_root, resolved_root, state_path.parent, state_path, Path(f"{state_path}.lock")):
        try:
            if candidate.is_symlink():
                raise DailyLivingError(
                    503,
                    "UNSAFE_SYMLINK",
                    f"Refusing symlinked daily-living path: {candidate.name}",
                )
        except OSError as exc:
            raise DailyLivingError(
                503, "STATE_UNREADABLE", f"Cannot inspect state path: {type(exc).__name__}"
            ) from exc


def _read_json_readonly(path: Path) -> Optional[dict[str, Any]]:
    if not _is_regular_file(path):
        return None
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError, TypeError):
        return None
    return dict(doc) if isinstance(doc, Mapping) else None


def _resolve_day_root(day_root: Path | str) -> Path:
    try:
        return _instance_paths.resolve_instance_paths(day_root).day_root
    except Exception:  # pragma: no cover
        return Path(str(day_root)).expanduser()


def daily_living_state_path(day_root: Path | str) -> Path:
    """Return canonical ``<day_root>/life/v09_daily_living_state.json`` (zero-write)."""

    return _resolve_day_root(day_root).joinpath(*STATE_REL_PATH)


def _normalize_block_item(raw: Any, *, default_source: str = "custom_schedule") -> Optional[dict[str, Any]]:
    if not isinstance(raw, Mapping):
        return None
    title = _sanitize_text(
        raw.get("title_cn") or raw.get("title") or raw.get("label_cn") or raw.get("course_title_cn"),
        field="block.title",
        max_len=MAX_TIMETABLE_TITLE,
        required=False,
    )
    start = raw.get("start_hm") or raw.get("start_hhmm")
    end = raw.get("end_hm") or raw.get("end_hhmm")
    if not title or not isinstance(start, str) or not isinstance(end, str):
        return None
    start_s, end_s = start.strip(), end.strip()
    if not (_HM_RE.match(start_s) and _HM_RE.match(end_s)):
        return None
    dur = _block_duration_min(start_s, end_s)
    if dur <= 0 or dur > _MAX_SCHEDULE_SPAN_MINUTES:
        return None

    raw_prim = str(raw.get("primitive") or "").strip()
    raw_kind = str(raw.get("kind") or "").strip()
    if raw_prim in BLOCK_PRIMITIVES:
        primitive = raw_prim
    elif raw_kind in ("studying", "focused_home"):
        primitive = "focused_home"
    elif raw_kind in ("errand_outing", "casual_away"):
        primitive = "casual_away"
    elif raw_kind == "afternoon_nap":
        primitive = "napping"
    elif raw_kind == "free_living":
        primitive = "free_home"
    else:
        away_flag = raw.get("away_from_home")
        if away_flag is False:
            primitive = "focused_home"
        else:
            primitive = "engaged_away"

    away = bool(raw.get("away_from_home")) if "away_from_home" in raw else (primitive in _AWAY_PRIMITIVES)
    default_loc = "外面" if away else "书桌"
    location_cn = _sanitize_text(
        raw.get("location_cn") or raw.get("place_cn") or default_loc,
        field="block.location_cn",
        max_len=MAX_TIMETABLE_TITLE,
        required=False,
    ) or default_loc
    detail_cn = _sanitize_text(
        raw.get("detail_cn"),
        field="block.detail_cn",
        max_len=MAX_NOTE_CHARS,
        required=False,
    )
    room_zone_raw = str(raw.get("room_zone") or "").strip()
    if away:
        room_zone: Optional[str] = None
    elif room_zone_raw in ALLOWED_ROOM_ZONES:
        room_zone = room_zone_raw
    elif primitive == "focused_home":
        room_zone = "desk"
    elif primitive == "napping":
        room_zone = "bed"
    else:
        room_zone = "sofa"

    legacy_kind = raw_kind if raw_kind in (
        "in_class",
        "studying",
        "library_study",
        "club_activity",
        "errand_outing",
        "afternoon_nap",
    ) else primitive
    at_campus = bool(raw.get("at_campus")) or legacy_kind in ("in_class", "library_study", "club_activity")
    course_title = str(raw.get("course_title") or "").strip()[:MAX_TIMETABLE_TITLE] or None
    if legacy_kind == "in_class" and course_title is None:
        course_title = title

    block_out: dict[str, Any] = {
        "title": title,
        "title_cn": title,
        "label_cn": str(raw.get("label_cn") or title)[:MAX_TIMETABLE_TITLE],
        "detail_cn": detail_cn or (title if location_cn in title else f"在{location_cn}{title}"),
        "primitive": primitive,
        "kind": legacy_kind,
        "source": str(raw.get("source") or default_source),
        "start_hm": start_s,
        "end_hm": end_s,
        "location_cn": location_cn,
        "room_zone": room_zone,
        "away_from_home": bool(away),
        "at_campus": bool(at_campus),
        "course_title": course_title,
    }
    ob_id = str(raw.get("obligation_id") or "").strip()[:48]
    if ob_id:
        block_out["obligation_id"] = ob_id
    raw_pay = raw.get("pay_cents")
    if isinstance(raw_pay, int) and not isinstance(raw_pay, bool) and raw_pay > 0:
        block_out["pay_cents"] = min(50_000, int(raw_pay))
    raw_job = str(raw.get("job_kind") or "").strip()[:48]
    if raw_job:
        block_out["job_kind"] = raw_job
    raw_feel = str(raw.get("feeling") or "").strip().upper()
    if raw_feel in ("LIKES", "NEUTRAL", "TIRESOME"):
        block_out["feeling"] = raw_feel
    raw_eff = raw.get("effect")
    if isinstance(raw_eff, Mapping) and str(raw_eff.get("verb") or "").strip():
        block_out["effect"] = copy.deepcopy(dict(raw_eff))
    return block_out


def _default_state(now_dt: datetime) -> dict[str, Any]:
    iso = now_dt.replace(microsecond=0).isoformat()
    return {
        "schema": SCHEMA,
        "revision": 0,
        "created_at": iso,
        "updated_at": iso,
        "sleep_rhythm": dict(DEFAULT_SLEEP_RHYTHM),
        "weekly_schedule": copy.deepcopy(DEFAULT_WEEKLY_SCHEDULE),
        "weekly_timetable": copy.deepcopy(DEFAULT_WEEKLY_SCHEDULE),
        "date_overrides": {},
        "llm_control": copy.deepcopy(_DEFAULT_LLM_CONTROL),
        "llm_day_plan": {},
        "last_tick_marker": None,
        "pending_memory_events": [],
        "settled_slot_keys": [],
        "settled_traces": [],
        "yesterday_traces": [],
        "workbench_touched_date": "",
        "touched_refs": [],
        "day_counters": {
            "local_date": now_dt.date().isoformat(),
            "meals_today": 0,
            "blocks_done_today": 0,
            "classes_done_today": 0,
            "study_done_today": 0,
            "treats_today": 0,
        },
        "active_override": None,
        "treats": [],
        "partner_notes": [],
        "journal_history": {},
        "yesterday_journal_summary": "",
        "life_arcs": {"active": [], "completed": []},
        "gigs_claimed_date": "",
        "gigs_claimed_today": [],
    }


def _normalize_life_arcs(raw: Any) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {"active": [], "completed": []}
    if not isinstance(raw, Mapping):
        return out

    seen_roles: set[str] = set()
    seen_ids: set[str] = set()
    for row in (raw.get("active") or []):
        if len(out["active"]) >= 2:
            break
        if not isinstance(row, Mapping):
            continue
        title_cn = _strip_so(str(row.get("title_cn") or "")).strip()[:28]
        if not title_cn:
            continue
        role = str(row.get("role") or ("main" if "main" not in seen_roles else "side")).strip().lower()
        if role not in ("main", "side") or role in seen_roles:
            continue
        arc_id = str(row.get("arc_id") or "").strip()[:48] or (
            f"arc_{hashlib.sha256(f'{role}|{title_cn}'.encode('utf-8')).hexdigest()[:8]}"
        )
        if arc_id in seen_ids:
            continue
        theme = str(row.get("theme") or "home_warmth").strip().lower()
        if theme not in getattr(_llm_planner, "LIFE_ARC_THEMES", ("home_warmth",)):
            theme = "home_warmth"
        milestones_out: list[dict[str, Any]] = []
        active_assigned = False
        for m_idx, m_row in enumerate(list(row.get("milestones") or [])[:5], 1):
            if isinstance(m_row, Mapping):
                m_title = _strip_so(str(m_row.get("title_cn") or m_row.get("step_cn") or "")).strip()[:36]
                m_status = str(m_row.get("status") or "pending").strip().lower()
                m_done_at = str(m_row.get("done_at") or "")[:32]
            else:
                m_title = _strip_so(str(m_row or "")).strip()[:36]
                m_status = "pending"
                m_done_at = ""
            if not m_title:
                continue
            if m_status not in ("done", "active", "pending"):
                m_status = "pending"
            if m_status == "active":
                if active_assigned:
                    m_status = "pending"
                else:
                    active_assigned = True
            elif m_status == "pending" and not active_assigned:
                m_status = "active"
                active_assigned = True
            item_m: dict[str, Any] = {
                "step_idx": len(milestones_out) + 1,
                "title_cn": m_title,
                "status": m_status,
            }
            if m_done_at and m_status == "done":
                item_m["done_at"] = m_done_at
            milestones_out.append(item_m)
        if not milestones_out:
            continue
        cur_step_idx = len(milestones_out)
        for m_item in milestones_out:
            if m_item["status"] != "done":
                cur_step_idx = int(m_item["step_idx"])
                break
        notes = [
            _strip_so(str(n or "")).strip()[:72]
            for n in (row.get("progress_notes") or [])[-8:]
            if _strip_so(str(n or "")).strip()
        ]
        seen_roles.add(role)
        seen_ids.add(arc_id)
        out["active"].append(
            {
                "arc_id": arc_id,
                "role": role,
                "theme": theme,
                "title_cn": title_cn,
                "why_cn": _strip_so(str(row.get("why_cn") or "")).strip()[:56],
                "milestones": milestones_out,
                "current_step_idx": cur_step_idx,
                "started_date": str(row.get("started_date") or "")[:16],
                "last_advanced_date": str(row.get("last_advanced_date") or "")[:16],
                "last_step_completed_date": str(row.get("last_step_completed_date") or "")[:16],
                "goal_id": str(row.get("goal_id") or "")[:64],
                "status": "active",
                "progress_notes": notes,
            }
        )

    for c_row in (raw.get("completed") or [])[-8:]:
        if not isinstance(c_row, Mapping):
            continue
        c_title = _strip_so(str(c_row.get("title_cn") or "")).strip()[:28]
        if not c_title:
            continue
        out["completed"].append(
            {
                "arc_id": str(c_row.get("arc_id") or "")[:48],
                "role": str(c_row.get("role") or "main")[:16],
                "theme": str(c_row.get("theme") or "home_warmth")[:24],
                "title_cn": c_title,
                "completed_date": str(c_row.get("completed_date") or "")[:16],
                "climax_note_cn": _strip_so(str(c_row.get("climax_note_cn") or "")).strip()[:72],
            }
        )
    return out


def _project_life_arcs_summary(state: Mapping[str, Any]) -> dict[str, Any]:
    arcs = _normalize_life_arcs(state.get("life_arcs"))
    active_out: list[dict[str, Any]] = []
    for a in arcs["active"]:
        ms = list(a.get("milestones") or [])
        total = max(1, len(ms))
        done_n = sum(1 for m in ms if str(m.get("status") or "") == "done")
        cur_m = next((m for m in ms if str(m.get("status") or "") != "done"), ms[-1] if ms else {})
        nxt_m = next(
            (m for m in ms if int(m.get("step_idx") or 0) > int(cur_m.get("step_idx") or 0)),
            {},
        )
        active_out.append(
            {
                "arc_id": a["arc_id"],
                "role": a["role"],
                "theme": a["theme"],
                "title_cn": a["title_cn"],
                "why_cn": a["why_cn"],
                "current_step_idx": int(a.get("current_step_idx") or 1),
                "done_steps": done_n,
                "total_steps": total,
                "current_step_cn": str(cur_m.get("title_cn") or ""),
                "next_step_cn": str(nxt_m.get("title_cn") or ""),
                "started_date": a["started_date"],
                "last_advanced_date": a["last_advanced_date"],
                "last_step_completed_date": a.get("last_step_completed_date", ""),
                "goal_id": a.get("goal_id", ""),
                "progress_notes": list(a.get("progress_notes") or [])[-3:],
                "milestones": copy.deepcopy(ms),
            }
        )
    return {"active": active_out, "completed": list(arcs["completed"])}


def _is_goal_owned_zero_write(resolved_root: Optional[Path], goal_id: str) -> bool:
    if resolved_root is None or not goal_id:
        return False
    try:
        from components.phone import v03_ecology_view as _eco_v
        code, body = _eco_v.read_v03_ecology_view(resolved_root, has_subject_capability=True)
        if code == 200 and isinstance(body, Mapping):
            goals = ((body.get("data") or {}).get("economy") or {}).get("savings_goals") or []
            for g in goals:
                if isinstance(g, Mapping) and str(g.get("goal_id") or "") == goal_id:
                    return str(g.get("state") or "").upper() == "OWNED"
    except Exception:
        pass
    return False


def _complete_arc_by_goal_purchase(
    state: dict[str, Any],
    *,
    goal_id: str,
    item_title: str,
    local_date: str,
    now_iso: str,
) -> Optional[dict[str, Any]]:
    arcs = _normalize_life_arcs(state.get("life_arcs"))
    active = arcs["active"]
    target_idx: Optional[int] = None
    for i, a in enumerate(active):
        if goal_id and str(a.get("goal_id") or "") == goal_id:
            target_idx = i
            break
    if target_idx is None and item_title:
        for i, a in enumerate(active):
            a_title = str(a.get("title_cn") or "")
            if item_title in a_title or a_title in item_title:
                target_idx = i
                break
    if target_idx is None:
        return None

    arc = active[target_idx]
    climax_note = f"终于把心心念念的「{item_title}」买回家了"
    for m in arc.get("milestones") or []:
        if isinstance(m, dict):
            m["status"] = "done"
            if not m.get("done_at"):
                m["done_at"] = now_iso[:32]
    completed_entry = {
        "arc_id": str(arc["arc_id"]),
        "role": str(arc.get("role") or "main"),
        "theme": str(arc.get("theme") or "home_warmth"),
        "title_cn": str(arc["title_cn"]),
        "completed_date": local_date,
        "climax_note_cn": _strip_so(climax_note)[:72],
    }
    del active[target_idx]
    comp_list = list(arcs["completed"])
    comp_list.append(completed_entry)
    arcs["completed"] = comp_list[-8:]
    state["life_arcs"] = arcs
    return {
        "completed_arc": True,
        "arc_id": completed_entry["arc_id"],
        "title_cn": completed_entry["title_cn"],
        "climax_note_cn": completed_entry["climax_note_cn"],
    }


def _apply_llm_arc_spawns(
    state: dict[str, Any],
    plan_blocks: list[dict[str, Any]],
    arc_updates: Any,
    *,
    local_date: str,
    resolved_root: Optional[Path] = None,
    now_iso: str = "",
) -> dict[str, Any]:
    arcs = _normalize_life_arcs(state.get("life_arcs"))
    existing_roles = {str(a.get("role") or "") for a in arcs["active"]}
    spawned_map: dict[str, str] = {}
    spawned_list: list[dict[str, Any]] = []

    raw_spawns = arc_updates.get("spawn") if isinstance(arc_updates, Mapping) else None
    if isinstance(raw_spawns, list):
        for sp in raw_spawns:
            if len(arcs["active"]) >= 2:
                break
            if not isinstance(sp, Mapping):
                continue
            sp_role = str(sp.get("role") or ("main" if "main" not in existing_roles else "side")).strip().lower()
            if sp_role not in ("main", "side") or sp_role in existing_roles:
                continue
            sp_title = _strip_so(str(sp.get("title_cn") or "")).strip()[:28]
            raw_ms = [
                _strip_so(str(m or "")).strip()[:36]
                for m in (sp.get("milestones") or [])[:5]
                if _strip_so(str(m or "")).strip()
            ]
            if not sp_title or len(raw_ms) < 2:
                continue
            digest = hashlib.sha256(f"{local_date}|{sp_role}|{sp_title}".encode("utf-8")).hexdigest()[:4]
            arc_id = f"arc_{local_date.replace('-', '')}_{sp_role}_{digest}"
            ms_docs = [
                {
                    "step_idx": idx,
                    "title_cn": m_title,
                    "status": "active" if idx == 1 else "pending",
                }
                for idx, m_title in enumerate(raw_ms, 1)
            ]
            bound_goal_id = ""
            raw_sg = sp.get("savings_goal")
            if resolved_root is not None and isinstance(raw_sg, Mapping):
                sg_title = _strip_so(str(raw_sg.get("item_title") or raw_sg.get("title") or "")).strip()[:28]
                sg_tgt = _safe_int(raw_sg.get("target_cents"), 0)
                if sg_title and sg_tgt > 0:
                    try:
                        from components.phone import v03_ecology_view as _eco_sg
                        sg_code_r, sg_body_r = _eco_sg.read_v03_ecology_view(
                            resolved_root, has_subject_capability=True, now_iso=now_iso or f"{local_date}T07:35:00+08:00"
                        )
                        if sg_code_r == 200 and isinstance(sg_body_r, Mapping):
                            for eg in ((sg_body_r.get("data") or {}).get("economy") or {}).get("savings_goals") or []:
                                if (
                                    isinstance(eg, Mapping)
                                    and str(eg.get("state") or "").upper() != "OWNED"
                                    and str(eg.get("item_title") or "").strip() == sg_title
                                ):
                                    bound_goal_id = str(eg.get("goal_id") or "")[:64]
                                    break
                        if not bound_goal_id:
                            set_c, set_b = _eco_sg.mutate_v03_ecology_view(
                                resolved_root,
                                {
                                    "action": "set_savings_goal",
                                    "item_title": sg_title,
                                    "target_cents": max(3000, min(30000, sg_tgt)),
                                    "shared_with_partner": True,
                                },
                                actor_side="subject",
                                now_iso=now_iso or f"{local_date}T07:35:00+08:00",
                            )
                            if set_c == 200 and isinstance(set_b, Mapping):
                                data_b = set_b.get("data") if isinstance(set_b.get("data"), Mapping) else {}
                                rcpt_b = (
                                    set_b.get("receipt")
                                    if isinstance(set_b.get("receipt"), Mapping)
                                    else (
                                        set_b.get("last_receipt")
                                        if isinstance(set_b.get("last_receipt"), Mapping)
                                        else (data_b.get("receipt") if isinstance(data_b.get("receipt"), Mapping) else {})
                                    )
                                )
                                bound_goal_id = str(
                                    set_b.get("goal_id")
                                    or rcpt_b.get("goal_id")
                                    or data_b.get("goal_id")
                                    or ""
                                )[:64]
                                if not bound_goal_id:
                                    eco_b = data_b.get("economy") if isinstance(data_b.get("economy"), Mapping) else {}
                                    for eg2 in eco_b.get("savings_goals") or []:
                                        if isinstance(eg2, Mapping) and str(eg2.get("item_title") or "").strip() == sg_title:
                                            bound_goal_id = str(eg2.get("goal_id") or "")[:64]
                                            break
                    except Exception:
                        pass

            arc_doc = {
                "arc_id": arc_id,
                "role": sp_role,
                "theme": str(sp.get("theme") or "home_warmth").strip().lower(),
                "title_cn": sp_title,
                "why_cn": _strip_so(str(sp.get("why_cn") or "")).strip()[:56],
                "milestones": ms_docs,
                "current_step_idx": 1,
                "started_date": local_date,
                "last_advanced_date": "",
                "last_step_completed_date": "",
                "goal_id": bound_goal_id,
                "status": "active",
                "progress_notes": [],
            }
            arcs["active"].append(arc_doc)
            existing_roles.add(sp_role)
            spawned_map[f"new_{sp_role}"] = arc_id
            spawned_map[sp_role] = arc_id
            spawned_list.append(copy.deepcopy(arc_doc))

    active_by_id = {str(a["arc_id"]): a for a in arcs["active"]}
    active_by_title = {str(a["title_cn"]): str(a["arc_id"]) for a in arcs["active"]}
    default_main_id = next(
        (str(a["arc_id"]) for a in arcs["active"] if str(a.get("role") or "") == "main"),
        str(arcs["active"][0]["arc_id"]) if arcs["active"] else "",
    )
    for blk in plan_blocks:
        if not isinstance(blk, dict):
            continue
        eff = blk.get("effect")
        if not isinstance(eff, dict) or str(eff.get("verb") or "").upper() != "ADVANCE_ARC":
            continue
        raw_id = str(eff.get("arc_id") or "").strip()
        raw_title = str(eff.get("arc_title_cn") or "").strip()
        resolved_id = ""
        if raw_id in active_by_id:
            resolved_id = raw_id
        elif raw_id.lower() in spawned_map:
            resolved_id = spawned_map[raw_id.lower()]
        elif raw_title and raw_title in active_by_title:
            resolved_id = active_by_title[raw_title]
        elif default_main_id:
            resolved_id = default_main_id
        if resolved_id:
            eff["arc_id"] = resolved_id
            if not eff.get("arc_title_cn") and resolved_id in active_by_id:
                eff["arc_title_cn"] = str(active_by_id[resolved_id]["title_cn"])

    state["life_arcs"] = arcs
    return {"spawned": spawned_list}


def _advance_life_arc_in_state(
    state: dict[str, Any],
    *,
    arc_id: str,
    arc_title_cn: str,
    step_note_cn: str,
    complete_step: bool,
    local_date: str,
    now_iso: str,
    resolved_root: Optional[Path] = None,
) -> Optional[dict[str, Any]]:
    arcs = _normalize_life_arcs(state.get("life_arcs"))
    active = arcs["active"]
    if not active:
        state["life_arcs"] = arcs
        return None

    target_idx: Optional[int] = None
    for i, a in enumerate(active):
        if arc_id and str(a.get("arc_id") or "") == arc_id:
            target_idx = i
            break
    if target_idx is None and arc_title_cn:
        for i, a in enumerate(active):
            if str(a.get("title_cn") or "") == arc_title_cn:
                target_idx = i
                break
    if target_idx is None:
        for i, a in enumerate(active):
            if str(a.get("role") or "") == "main":
                target_idx = i
                break
        if target_idx is None:
            target_idx = 0

    arc = active[target_idx]
    note_line = f"{local_date[5:]} {_strip_so(step_note_cn).strip()[:56]}".strip()
    notes = list(arc.get("progress_notes") or [])
    if note_line and note_line not in notes:
        notes.append(note_line)
    arc["progress_notes"] = notes[-8:]
    arc["last_advanced_date"] = local_date

    milestones = list(arc.get("milestones") or [])
    total = max(1, len(milestones))
    cur_m = next((m for m in milestones if str(m.get("status") or "") != "done"), None)
    finished_step_cn = str((cur_m or {}).get("title_cn") or "")

    remaining_count = sum(1 for m in milestones if str(m.get("status") or "") != "done")
    bound_goal_id = str(arc.get("goal_id") or "").strip()
    blocked_by_unbought_goal = (
        remaining_count == 1
        and bool(bound_goal_id)
        and not _is_goal_owned_zero_write(resolved_root, bound_goal_id)
    )
    already_completed_today = str(arc.get("last_step_completed_date") or "") == local_date
    should_complete = (
        cur_m is not None
        and not already_completed_today
        and not blocked_by_unbought_goal
        and (bool(complete_step) or bool(step_note_cn.strip()))
    )

    if should_complete and cur_m is not None:
        cur_m["status"] = "done"
        cur_m["done_at"] = now_iso[:32]
        arc["last_step_completed_date"] = local_date
        nxt_m = next((m for m in milestones if str(m.get("status") or "") != "done"), None)
        if nxt_m is not None:
            nxt_m["status"] = "active"
            arc["current_step_idx"] = int(nxt_m.get("step_idx") or 1)
            done_n = sum(1 for m in milestones if str(m.get("status") or "") == "done")
            state["life_arcs"] = arcs
            return {
                "completed_arc": False,
                "arc_id": str(arc["arc_id"]),
                "title_cn": str(arc["title_cn"]),
                "finished_step_cn": finished_step_cn,
                "next_step_cn": str(nxt_m.get("title_cn") or ""),
                "done_steps": done_n,
                "total_steps": total,
            }

        completed_entry = {
            "arc_id": str(arc["arc_id"]),
            "role": str(arc.get("role") or "main"),
            "theme": str(arc.get("theme") or "home_warmth"),
            "title_cn": str(arc["title_cn"]),
            "completed_date": local_date,
            "climax_note_cn": _strip_so(step_note_cn or finished_step_cn).strip()[:72],
        }
        del active[target_idx]
        comp_list = list(arcs["completed"])
        comp_list.append(completed_entry)
        arcs["completed"] = comp_list[-8:]
        state["life_arcs"] = arcs
        return {
            "completed_arc": True,
            "arc_id": completed_entry["arc_id"],
            "title_cn": completed_entry["title_cn"],
            "finished_step_cn": finished_step_cn,
            "next_step_cn": "",
            "done_steps": total,
            "total_steps": total,
            "climax_note_cn": completed_entry["climax_note_cn"],
        }

    done_n = sum(1 for m in milestones if str(m.get("status") or "") == "done")
    state["life_arcs"] = arcs
    return {
        "completed_arc": False,
        "arc_id": str(arc["arc_id"]),
        "title_cn": str(arc["title_cn"]),
        "finished_step_cn": finished_step_cn,
        "next_step_cn": finished_step_cn,
        "done_steps": done_n,
        "total_steps": total,
    }


def _normalize_llm_control(raw: Any) -> dict[str, Any]:
    out = copy.deepcopy(_DEFAULT_LLM_CONTROL)
    if isinstance(raw, Mapping):
        out["enabled"] = bool(raw.get("enabled", False))
        out["auto_daily_plan"] = bool(raw.get("auto_daily_plan", True))
        cd = _safe_int(raw.get("cooldown_minutes"), _llm_planner.DEFAULT_LLM_COOLDOWN_MINUTES)
        out["cooldown_minutes"] = max(15, min(720, cd))
        out["veg_friendly_default"] = bool(raw.get("veg_friendly_default", True))
        out["last_plan_date"] = str(raw.get("last_plan_date") or "")[:16]
        out["last_call_at"] = str(raw.get("last_call_at") or "")[:40]
        out["last_decision_cn"] = _strip_so(str(raw.get("last_decision_cn") or ""))[:80]
        out["last_model"] = str(raw.get("last_model") or "")[:64]
        out["last_error_cn"] = _strip_so(str(raw.get("last_error_cn") or ""))[:120]
        out["calls_today"] = max(0, _safe_int(raw.get("calls_today"), 0))
        out["calls_date"] = str(raw.get("calls_date") or "")[:16]
    return out


def _normalize_state(doc: Mapping[str, Any], now_dt: datetime) -> dict[str, Any]:
    state = _default_state(now_dt)
    state.update(copy.deepcopy(dict(doc)))

    rhythm = state.get("sleep_rhythm")
    merged_rhythm = dict(DEFAULT_SLEEP_RHYTHM)
    if isinstance(rhythm, Mapping):
        for key in DEFAULT_SLEEP_RHYTHM:
            val = rhythm.get(key)
            if isinstance(val, str) and _HM_RE.match(val):
                merged_rhythm[key] = val
    state["sleep_rhythm"] = merged_rhythm

    raw_sched = state.get("weekly_schedule")
    if not isinstance(raw_sched, Mapping):
        raw_sched = state.get("weekly_timetable")
    merged_sched = copy.deepcopy(DEFAULT_WEEKLY_SCHEDULE)
    if isinstance(raw_sched, Mapping):
        for key in ("1", "2", "3", "4", "5", "6", "7"):
            items = raw_sched.get(key)
            if isinstance(items, list):
                normed = [
                    blk
                    for item in items
                    if (blk := _normalize_block_item(item, default_source="custom_schedule")) is not None
                ][:MAX_BLOCKS_PER_DAY]
                normed.sort(key=lambda b: _hm_to_minutes(str(b["start_hm"])))
                merged_sched[key] = normed
    state["weekly_schedule"] = merged_sched
    state["weekly_timetable"] = copy.deepcopy(merged_sched)

    raw_overrides = state.get("date_overrides")
    clean_overrides: dict[str, Any] = {}
    if isinstance(raw_overrides, Mapping):
        for dkey in sorted(str(k) for k in raw_overrides.keys())[-MAX_DATE_OVERRIDES:]:
            if not _DATE_RE.match(dkey):
                continue
            ov = raw_overrides.get(dkey)
            if not isinstance(ov, Mapping):
                continue
            mode = str(ov.get("mode") or "replace").strip()
            if mode not in ("replace", "day_off"):
                continue
            blocks = [
                blk
                for item in (ov.get("blocks") or [])
                if (blk := _normalize_block_item(item, default_source="date_override")) is not None
            ][:MAX_BLOCKS_PER_DAY]
            blocks.sort(key=lambda b: _hm_to_minutes(str(b["start_hm"])))
            clean_overrides[dkey] = {"mode": mode, "blocks": blocks}
    state["date_overrides"] = clean_overrides

    state["llm_control"] = _normalize_llm_control(state.get("llm_control"))
    raw_plan = state.get("llm_day_plan")
    state["llm_day_plan"] = dict(raw_plan) if isinstance(raw_plan, Mapping) else {}

    counters = state.get("day_counters")
    if not isinstance(counters, Mapping):
        counters = {}
    state["day_counters"] = {
        "local_date": str(counters.get("local_date") or now_dt.date().isoformat()),
        "meals_today": max(0, min(3, _safe_int(counters.get("meals_today"), 0))),
        "blocks_done_today": max(0, _safe_int(counters.get("blocks_done_today"), 0)),
        "classes_done_today": max(0, _safe_int(counters.get("classes_done_today"), 0)),
        "study_done_today": max(0, _safe_int(counters.get("study_done_today"), 0)),
        "treats_today": max(0, _safe_int(counters.get("treats_today"), 0)),
        "meal_slots_done": [
            str(s) for s in (counters.get("meal_slots_done") or []) if isinstance(s, str) and s
        ][:8],
        "class_keys_done": [
            str(s) for s in (counters.get("class_keys_done") or []) if isinstance(s, str) and s
        ][:16],
    }
    state["revision"] = max(0, _safe_int(state.get("revision"), 0))
    if "next_op_seq" in state:
        state["next_op_seq"] = max(0, _safe_int(state.get("next_op_seq"), 0))

    if not isinstance(state.get("treats"), list):
        state["treats"] = []
    if not isinstance(state.get("partner_notes"), list):
        state["partner_notes"] = []
    if not isinstance(state.get("active_override"), Mapping):
        state["active_override"] = None
    if not isinstance(state.get("last_tick_marker"), Mapping):
        state["last_tick_marker"] = None
    if not isinstance(state.get("journal_history"), Mapping):
        state["journal_history"] = {}
    else:
        state["journal_history"] = {
            str(key): list(value) if isinstance(value, list) else []
            for key, value in state["journal_history"].items()
            if isinstance(key, str)
        }
    state["life_arcs"] = _normalize_life_arcs(state.get("life_arcs"))
    if not isinstance(state.get("gigs_claimed_date"), str):
        state["gigs_claimed_date"] = ""
    if not isinstance(state.get("gigs_claimed_today"), list):
        state["gigs_claimed_today"] = []
    else:
        state["gigs_claimed_today"] = [
            str(g)[:48] for g in state["gigs_claimed_today"] if isinstance(g, str) and g.strip()
        ][:4]
    if not isinstance(state.get("yesterday_journal_summary"), str):
        state["yesterday_journal_summary"] = ""
    raw_settled_keys = state.get("settled_slot_keys")
    state["settled_slot_keys"] = (
        [str(k)[:120] for k in raw_settled_keys if isinstance(k, str) and k.strip()][-64:]
        if isinstance(raw_settled_keys, list)
        else []
    )
    raw_pending_mem = state.get("pending_memory_events")
    clean_pending_mem: list[dict[str, Any]] = []
    seen_pending_keys: set[str] = set()
    if isinstance(raw_pending_mem, list):
        for item in raw_pending_mem:
            if not isinstance(item, Mapping):
                continue
            ep_key = str(item.get("episode_key") or "").strip()[:160]
            if not ep_key or ep_key in seen_pending_keys:
                continue
            seen_pending_keys.add(ep_key)
            clean_pending_mem.append(copy.deepcopy(dict(item)))
    state["pending_memory_events"] = clean_pending_mem
    raw_traces = state.get("settled_traces")
    clean_traces: list[dict[str, Any]] = []
    if isinstance(raw_traces, list):
        for tr in raw_traces[-16:]:
            if not isinstance(tr, Mapping):
                continue
            s_cn = _sanitize_text(tr.get("summary_cn"), field="trace.summary_cn", max_len=120, required=False)
            if not s_cn:
                continue
            clean_traces.append(
                {
                    "local_date": str(tr.get("local_date") or "")[:16],
                    "slot_key": str(tr.get("slot_key") or "")[:120],
                    "at": str(tr.get("at") or "")[:40],
                    "primitive": str(tr.get("primitive") or "")[:32],
                    "summary_cn": s_cn,
                }
            )
    state["settled_traces"] = clean_traces
    raw_y_traces = state.get("yesterday_traces")
    state["yesterday_traces"] = (
        [
            t_cn
            for t in raw_y_traces
            if isinstance(t, str) and (t_cn := _sanitize_text(t, field="y_trace", max_len=120, required=False))
        ][:6]
        if isinstance(raw_y_traces, list)
        else []
    )
    raw_wb_date = str(state.get("workbench_touched_date") or "").strip()
    state["workbench_touched_date"] = raw_wb_date[:16] if _DATE_RE.match(raw_wb_date[:10]) else ""
    raw_touched = state.get("touched_refs")
    state["touched_refs"] = (
        [str(r).strip()[:120] for r in raw_touched if isinstance(r, str) and r.strip()][-32:]
        if isinstance(raw_touched, list)
        else []
    )
    return state


# ---------------------------------------------------------------------------------------------
# Zero-write multi-source readers (character pack / illness / world commitments / recipes)
# ---------------------------------------------------------------------------------------------


def _resolve_obligation_pay_cents(ob: Mapping[str, Any]) -> int:
    raw_pay = ob.get("pay")
    if (
        isinstance(raw_pay, (list, tuple))
        and len(raw_pay) == 2
        and isinstance(raw_pay[0], int)
        and isinstance(raw_pay[1], int)
        and not isinstance(raw_pay[0], bool)
        and not isinstance(raw_pay[1], bool)
        and raw_pay[0] > 0
        and raw_pay[1] >= raw_pay[0]
    ):
        return min(50_000, max(1, (raw_pay[0] + raw_pay[1]) // 2))
    if isinstance(raw_pay, int) and not isinstance(raw_pay, bool) and raw_pay > 0:
        return min(50_000, int(raw_pay))
    raw_pc = ob.get("pay_cents")
    if isinstance(raw_pc, int) and not isinstance(raw_pc, bool) and raw_pc > 0:
        return min(50_000, int(raw_pc))
    return 0


def _format_conversation_cue(raw_conv: Any) -> str:
    if isinstance(raw_conv, str):
        return _sanitize_text(raw_conv, field="persona.conv", max_len=80, required=False)
    if not isinstance(raw_conv, Mapping):
        return ""
    jump_map = {
        "FINISHES_FIRST": "习惯先把眼前话题聊完",
        "ASKS": "话题跳太快会追问一句",
        "LETS_GO": "顺着新话题自然接话",
    }
    bits: list[str] = []
    for text_key in ("style_cn", "tone_cn", "note_cn", "summary_cn", "style", "tone", "note"):
        val = raw_conv.get(text_key)
        if isinstance(val, str) and val.strip():
            cleaned = _sanitize_text(val, field="conv.text", max_len=60, required=False)
            if cleaned and cleaned not in bits:
                bits.append(cleaned)
    raw_jumps = raw_conv.get("when_jumped")
    if isinstance(raw_jumps, list):
        for j in raw_jumps:
            mapped = jump_map.get(str(j or "").strip().upper(), "")
            if mapped and mapped not in bits:
                bits.append(mapped)
    elif isinstance(raw_jumps, str):
        mapped = jump_map.get(raw_jumps.strip().upper(), "")
        if mapped and mapped not in bits:
            bits.append(mapped)
    hold_min = raw_conv.get("thread_hold_min")
    if isinstance(hold_min, int) and not isinstance(hold_min, bool):
        if hold_min >= 45:
            bits.append("聊起投缘的事会记挂挺久")
        elif 0 < hold_min <= 15:
            bits.append("话头轻快不拘泥")
    return _strip_so("；".join(bits))[:80]


def _read_character_context_zero_write(
    day_root: Optional[Path],
    weekday: int,
) -> dict[str, Any]:
    default_ctx: dict[str, Any] = {
        "pack_id": "default",
        "display_name": "TA",
        "pronouns": "TA",
        "life_stage": "working_adult",
        "persona_core": "",
        "persona_conversation_cn": "",
        "temper_cn": "",
        "accessories": [],
        "pack_blocks": [],
        "prev_pack_blocks": [],
    }
    if day_root is None:
        return default_ctx
    try:
        from components.phone import sensory_character_view as _scv
    except Exception:
        try:
            import sensory_character_view as _scv  # type: ignore[no-redef]
        except Exception:
            return default_ctx
    try:
        char_state, _err = _scv.read_character_pack_state(day_root)
    except Exception:
        return default_ctx
    if not isinstance(char_state, Mapping):
        return default_ctx
    pack = char_state.get("pack_doc")
    if not isinstance(pack, Mapping):
        return default_ctx

    adult = pack.get("adult") if isinstance(pack.get("adult"), Mapping) else {}
    persona = pack.get("persona") if isinstance(pack.get("persona"), Mapping) else {}
    temper_raw = pack.get("temper") if isinstance(pack.get("temper"), Mapping) else {}
    hurt_map = {
        "SAYS_IT": "难受会直说",
        "GOES_QUIET": "闷着自己缓一缓",
        "SHARP_JOKE": "偶尔嘴硬打趣",
    }
    hurt_vals = [hurt_map.get(str(x or "").upper(), "") for x in (temper_raw.get("when_hurt") or [])]
    temper_bits = [h for h in hurt_vals if h]
    if str(temper_raw.get("space") or "").upper() == "UNTIL_SLEEP":
        temper_bits.append("需要独自睡一觉翻篇")
    temper_cn = _strip_so("、".join(temper_bits))[:60]

    conv_parts: list[str] = []
    for cand_conv in (persona.get("conversation"), pack.get("conversation")):
        cue = _format_conversation_cue(cand_conv)
        if cue and cue not in conv_parts:
            conv_parts.append(cue)
    behavior_raw = persona.get("behavior")
    if isinstance(behavior_raw, str) and behavior_raw.strip():
        beh_cue = _sanitize_text(behavior_raw, field="persona.behavior", max_len=60, required=False)
        if beh_cue and beh_cue not in conv_parts:
            conv_parts.append(beh_cue)
    persona_conversation_cn = _strip_so("；".join(conv_parts))[:80]

    accessories: list[str] = []
    for raw_acc in char_state.get("everyday_accessories") or []:
        if isinstance(raw_acc, Mapping):
            if str(raw_acc.get("mode") or "").strip().lower() == "stowed":
                continue
            label = str(raw_acc.get("label_cn") or raw_acc.get("label") or raw_acc.get("kind") or "").strip()
        elif isinstance(raw_acc, str):
            label = raw_acc.strip()
        else:
            label = ""
        if label and label not in accessories:
            accessories.append(label[:MAX_ITEM_CHARS])

    _ob_day_map = {"mon": 1, "tue": 2, "wed": 3, "thu": 4, "fri": 5, "sat": 6, "sun": 7}
    prev_weekday = ((weekday - 2) % 7) + 1
    pack_blocks: list[dict[str, Any]] = []
    prev_pack_blocks: list[dict[str, Any]] = []
    for ob in pack.get("obligations") or []:
        if not isinstance(ob, Mapping):
            continue
        slots = ob.get("slots")
        if not isinstance(slots, list):
            continue
        ob_kind = str(ob.get("kind") or "").upper()
        ob_id = str(ob.get("id") or ob.get("obligation_id") or "").strip()[:48]
        pay_cents = _resolve_obligation_pay_cents(ob)
        job_kind = str(ob.get("job_kind") or "").strip()[:48]
        raw_feel = str(ob.get("feeling") or "").strip().upper()
        ob_feeling = raw_feel if raw_feel in ("LIKES", "NEUTRAL", "TIRESOME") else ""
        title = _sanitize_text(
            ob.get("label_cn") or ob.get("title_cn") or ob.get("title") or ob.get("label"),
            field="ob.title",
            max_len=MAX_TIMETABLE_TITLE,
            required=False,
        )
        if not title:
            title = "日常课程" if ob_kind == "STUDY" else ("工作排班" if ob_kind == "WORK" else "固定安排")
        inst_kind = str(ob.get("institution_kind") or "").strip().lower()
        travel_val = ob.get("travel_min")
        at_home = bool(ob.get("at_home")) or (
            isinstance(travel_val, int) and not isinstance(travel_val, bool) and travel_val == 0
        ) or inst_kind in ("home", "remote", "studio_home", "home_studio")
        loc_cn = _sanitize_text(
            ob.get("location_cn") or ob.get("place_cn") or ("家里" if at_home else "外面"),
            field="ob.loc",
            max_len=MAX_TIMETABLE_TITLE,
            required=False,
        )
        for slot in slots:
            if not isinstance(slot, Mapping):
                continue
            days = slot.get("days")
            parsed_days: list[int] = []
            if isinstance(days, list) and days:
                for d in days:
                    if isinstance(d, int) and not isinstance(d, bool):
                        parsed_days.append(d)
                    elif isinstance(d, str):
                        mapped = _ob_day_map.get(d.strip().lower()[:3])
                        if mapped is not None:
                            parsed_days.append(mapped)
                        elif d.strip().isdigit():
                            parsed_days.append(int(d.strip()))
            raw_item: dict[str, Any] = {
                "title_cn": title,
                "start_hm": slot.get("start_hm") or slot.get("start"),
                "end_hm": slot.get("end_hm") or slot.get("end"),
                "location_cn": loc_cn,
                "primitive": "focused_home" if at_home else "engaged_away",
                "away_from_home": not at_home,
                "at_campus": ob_kind == "STUDY" and not at_home,
                "source": "pack_obligation",
            }
            if ob_id:
                raw_item["obligation_id"] = ob_id
            if pay_cents > 0:
                raw_item["pay_cents"] = pay_cents
            if job_kind:
                raw_item["job_kind"] = job_kind
            if ob_feeling:
                raw_item["feeling"] = ob_feeling
            if not parsed_days or weekday in parsed_days:
                normed = _normalize_block_item(raw_item, default_source="pack_obligation")
                if normed is not None:
                    pack_blocks.append(normed)
            if not parsed_days or prev_weekday in parsed_days:
                normed_prev = _normalize_block_item(raw_item, default_source="pack_obligation")
                if normed_prev is not None:
                    prev_pack_blocks.append(normed_prev)

    return {
        "pack_id": str(pack.get("pack_id") or pack.get("id") or "default")[:48],
        "display_name": str(pack.get("display_name") or "TA")[:24],
        "pronouns": str(pack.get("pronouns") or "TA")[:8],
        "life_stage": str(adult.get("life_stage") or "working_adult")[:32],
        "persona_core": _strip_so(str(persona.get("core") or ""))[:120],
        "persona_conversation_cn": persona_conversation_cn,
        "temper_cn": temper_cn,
        "accessories": accessories[:4],
        "pack_blocks": pack_blocks[:MAX_BLOCKS_PER_DAY],
        "prev_pack_blocks": prev_pack_blocks[:MAX_BLOCKS_PER_DAY],
    }


_ILLNESS_PROP_LABELS: dict[str, str] = {
    "prodrome": "有点打不起精神",
    "acute_illness": "身体不舒服需静养",
    "acute": "身体不舒服需静养",
    "convalescence": "大病初愈休养中",
    "convalescent": "大病初愈休养中",
}
_SICK_LEAVE_REST_PHASES: frozenset[str] = frozenset({
    "acute_illness",
    "acute",
    "convalescence",
    "convalescent",
    "sick",
    "fever",
    "bed_rest",
    "ill",
    "sick_leave",
})
_ILLNESS_SHOCK_PHASES: frozenset[str] = frozenset({
    "prodrome",
    "acute_illness",
    "acute",
    "convalescence",
    "convalescent",
})


def _read_illness_phase_zero_write(day_root: Optional[Path]) -> tuple[str, bool]:
    if day_root is None:
        return "healthy", False
    resolved = _resolve_day_root(day_root)
    roots = (resolved,) if resolved == Path(day_root) else (resolved, Path(day_root))
    for base in roots:
        for rel in (
            ("phone", "v03_ecology.json"),
            ("world", "v03_ecology_state.json"),
            ("phone", "v03_ecology_state.json"),
            ("world", "v03_ecology.json"),
        ):
            cand = base.joinpath(*rel)
            if not _is_regular_file(cand):
                continue
            doc = _read_json_readonly(cand)
            if not isinstance(doc, Mapping):
                continue
            ill_raw = doc.get("illness")
            ill = ill_raw if isinstance(ill_raw, Mapping) else {}
            phase = str(
                ill.get("phase")
                or ill.get("stage")
                or ill.get("state")
                or ill.get("status")
                or (ill_raw if isinstance(ill_raw, str) else "")
                or doc.get("illness_phase")
                or ""
            ).strip().lower()
            explicit_sick = any(
                x is True
                for x in (
                    doc.get("sick_leave"),
                    doc.get("acute_illness"),
                    doc.get("acute"),
                    ill.get("sick_leave"),
                    ill.get("acute_illness"),
                    ill.get("acute"),
                    ill.get("active"),
                    ill.get("is_sick"),
                    ill.get("is_ill"),
                )
            )
            if phase or explicit_sick:
                return (phase or ("acute_illness" if explicit_sick else "healthy")), explicit_sick

    try:
        from components.phone import emotional_tension_view as _etv
    except Exception:
        try:
            import emotional_tension_view as _etv  # type: ignore[no-redef]
        except Exception:
            return "healthy", False
    try:
        ill_view = _etv._read_ecology_illness_readonly(day_root)
    except Exception:
        return "healthy", False
    if not isinstance(ill_view, Mapping):
        return "healthy", False
    v_phase = str(ill_view.get("phase") or "healthy").strip().lower()
    v_flag = bool(ill_view.get("sick_leave") or ill_view.get("acute"))
    return v_phase, v_flag


def _read_sick_leave_zero_write(day_root: Optional[Path]) -> bool:
    phase, explicit_flag = _read_illness_phase_zero_write(day_root)
    return bool(explicit_flag or phase in _SICK_LEAVE_REST_PHASES)


def _read_world_commitment_blocks_zero_write(
    day_root: Optional[Path],
    now_dt: datetime,
) -> list[dict[str, Any]]:
    if day_root is None:
        return []
    try:
        from components.world.scripts import world_commitments_engine as _wce
    except Exception:
        try:
            import world_commitments_engine as _wce  # type: ignore[no-redef]
        except Exception:
            return []
    try:
        doc = _wce.read_world_commitments_zero_write(
            day_root,
            actor_side="partner",
            now_iso=now_dt.replace(microsecond=0).isoformat(),
        )
    except Exception:
        return []
    if not isinstance(doc, Mapping) or doc.get("forget_barrier_fail_closed"):
        return []
    local_date = now_dt.date().isoformat()
    blocks: list[dict[str, Any]] = []
    for cm in doc.get("active_commitments") or doc.get("commitments") or []:
        if not isinstance(cm, Mapping):
            continue
        status = str(cm.get("state") or cm.get("status") or "").upper()
        if status not in ("SCHEDULED", "ACTIVE_WINDOW", "RESCHEDULED_INDOOR"):
            continue
        due_iso = str(
            cm.get("window_start_at")
            or cm.get("due_at")
            or cm.get("scheduled_at")
            or cm.get("window_start")
            or ""
        )
        due_dt = _parse_iso_strict(due_iso)
        if due_dt is None or due_dt.date().isoformat() != local_date:
            continue
        start_hm = due_dt.strftime("%H:%M")
        dur_min = max(30, min(120, _safe_int(cm.get("duration_minutes"), 60)))
        end_hm = _minutes_to_hm(due_dt.hour * 60 + due_dt.minute + dur_min)
        title = _sanitize_text(
            cm.get("title_cn") or cm.get("title") or cm.get("item_title_cn") or "出门约定",
            field="cm.title",
            max_len=MAX_TIMETABLE_TITLE,
            required=False,
        ) or "出门约定"
        loc = _sanitize_text(
            cm.get("venue_label_cn") or cm.get("location_cn") or cm.get("venue_id") or "街区",
            field="cm.loc",
            max_len=MAX_TIMETABLE_TITLE,
            required=False,
        ) or "街区"
        normed = _normalize_block_item(
            {
                "title_cn": title,
                "start_hm": start_hm,
                "end_hm": end_hm,
                "location_cn": loc,
                "primitive": "casual_away",
                "away_from_home": True,
                "source": "world_commitment",
            },
            default_source="world_commitment",
        )
        if normed is not None:
            blocks.append(normed)
    return blocks[:3]


_ET_WEEKDAY_CODES: tuple[str, ...] = ("MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN")
_ET_SKIP_VALUES: frozenset[str] = frozenset({
    "SKIP",
    "SKIPPED",
    "LEAVE",
    "LEFT",
    "CANCELLED",
    "CANCELED",
    "DECLINED",
    "DECLINE",
})
_ET_ACCEPT_VALUES: frozenset[str] = frozenset({
    "ACCEPT",
    "ACCEPTED",
    "ATTEND",
    "ATTENDED",
    "ACTIVE",
})
_ET_DEADLINE_CLOSED: frozenset[str] = frozenset({
    "COMPLETED",
    "COMPLETE",
    "CANCELLED",
    "CANCELED",
    "DROPPED",
    "DONE",
    "EXPIRED",
})


def _et_iter_records(source: Any, id_keys: tuple[str, ...] = ()) -> list[dict[str, Any]]:
    """Iterate a dict/list of runtime records without mutating the source."""

    records: list[dict[str, Any]] = []
    if isinstance(source, Mapping):
        for key, value in source.items():
            if not isinstance(value, Mapping):
                continue
            rec = dict(value)
            for id_key in id_keys:
                if not rec.get(id_key):
                    rec[id_key] = str(key)
                    break
            records.append(rec)
    elif isinstance(source, list):
        for value in source:
            if isinstance(value, Mapping):
                records.append(dict(value))
    return records


def _et_applies_today(
    rec: Mapping[str, Any],
    *,
    weekday_code: str,
    weekday_num: int,
    local_date: str,
) -> bool:
    for date_key in ("date", "local_date", "day_date", "on_date"):
        raw_date = rec.get(date_key)
        if isinstance(raw_date, str) and raw_date.strip():
            return raw_date.strip()[:10] == local_date
    for wd_key in ("weekday", "day_of_week"):
        raw_wd = rec.get(wd_key)
        if isinstance(raw_wd, str) and raw_wd.strip():
            wd = raw_wd.strip().upper()
            if wd[:3] == weekday_code:
                return True
            if wd.isdigit():
                return int(wd) == weekday_num
            return False
        if isinstance(raw_wd, int) and not isinstance(raw_wd, bool):
            return raw_wd == weekday_num
    for list_key in ("weekdays", "days"):
        raw_days = rec.get(list_key)
        if isinstance(raw_days, list) and raw_days:
            for item in raw_days:
                if isinstance(item, int) and not isinstance(item, bool):
                    if item == weekday_num:
                        return True
                    continue
                text = str(item).strip().upper()
                if text[:3] == weekday_code:
                    return True
                if text.isdigit() and int(text) == weekday_num:
                    return True
            return False
    # No explicit date/weekday constraint: one-off runtime item counts as today.
    return True


def _et_pick_hm(rec: Mapping[str, Any], keys: tuple[str, ...]) -> Optional[str]:
    for key in keys:
        raw = rec.get(key)
        if isinstance(raw, str) and _HM_RE.match(raw.strip()):
            return raw.strip()
    return None


def _et_decision_text(value: Any) -> str:
    return str(value or "").strip().upper()


def _et_norm_runtime_block(
    *,
    title: str,
    start_hm: str,
    end_hm: str,
    away: bool,
) -> Optional[dict[str, Any]]:
    return _normalize_block_item(
        {
            "title_cn": title,
            "start_hm": start_hm,
            "end_hm": end_hm,
            "location_cn": "外面" if away else "家里",
            "primitive": "engaged_away" if away else "focused_home",
            "away_from_home": away,
            "source": "runtime_obligation",
        },
        default_source="runtime_obligation",
    )


def _read_emotional_tension_obligations_zero_write(
    day_root: Optional[Path],
    now_dt: datetime,
) -> list[dict[str, Any]]:
    """Read Ch.39 runtime schedule facts from ``<day_root>/phone/emotional_tension.json``.

    STRICTLY zero-write: a missing/symlinked/unreadable file yields ``[]`` and never
    creates directories, files, or locks. Malformed timestamps and colliding
    overlaps are skipped so a corrupt runtime document never blocks the day.
    """

    if day_root is None:
        return []
    path = Path(day_root) / "phone" / "emotional_tension.json"
    if not _is_regular_file(path):
        return []
    doc = _read_json_readonly(path)
    if not isinstance(doc, Mapping):
        return []

    weekday_num = int(now_dt.isoweekday())
    weekday_code = _ET_WEEKDAY_CODES[weekday_num - 1]
    local_date = now_dt.date().isoformat()

    sched = doc.get("schedule_domain")
    if not isinstance(sched, Mapping):
        sched = {}
    obligation_decisions = sched.get("occurrence_decisions")
    if not isinstance(obligation_decisions, Mapping):
        obligation_decisions = {}
    offer_decisions = sched.get("offer_decisions")
    if not isinstance(offer_decisions, Mapping):
        offer_decisions = {}
    if not offer_decisions:
        for alias in ("schedule_offers", "offers"):
            candidate = doc.get(alias)
            if isinstance(candidate, Mapping):
                offer_decisions = candidate
                break
    flat_decisions = doc.get("decisions") if isinstance(doc.get("decisions"), Mapping) else {}

    accepted_offer_ids = {
        str(offer_id)
        for offer_id, decision in offer_decisions.items()
        if _et_decision_text(decision) in _ET_ACCEPT_VALUES
    }

    raw_blocks: list[dict[str, Any]] = []

    # 1. Runtime fixed obligations active on today's weekday/date.
    obligation_src = sched.get("obligations")
    if obligation_src is None:
        obligation_src = doc.get("obligations")
    for rec in _et_iter_records(obligation_src, ("obligation_id", "id")):
        if _et_decision_text(rec.get("status")) in _ET_SKIP_VALUES:
            continue
        if not _et_applies_today(
            rec,
            weekday_code=weekday_code,
            weekday_num=weekday_num,
            local_date=local_date,
        ):
            continue
        start_hm = _et_pick_hm(rec, ("start_hhmm", "start_hm", "start", "from_hm"))
        end_hm = _et_pick_hm(rec, ("end_hhmm", "end_hm", "end", "to_hm"))
        if not start_hm or not end_hm:
            continue
        oid = str(rec.get("obligation_id") or rec.get("id") or "").strip()
        decision_text = ""
        if oid:
            occ_id = f"{oid}@{local_date}T{start_hm}"
            for key in (occ_id, oid, f"{local_date}:{oid}"):
                if key in obligation_decisions:
                    decision_text = _et_decision_text(obligation_decisions.get(key))
                    break
                if key in flat_decisions:
                    decision_text = _et_decision_text(flat_decisions.get(key))
                    break
        if decision_text in _ET_SKIP_VALUES:
            continue
        title = _sanitize_text(
            rec.get("title_cn")
            or rec.get("label_cn")
            or rec.get("title")
            or rec.get("label")
            or rec.get("kind"),
            field="et.obligation.title",
            max_len=MAX_TIMETABLE_TITLE,
            required=False,
        )
        if not title:
            title = "固定安排"
        away = bool(rec.get("away_from_home")) if "away_from_home" in rec else not bool(rec.get("at_home", False))
        block = _et_norm_runtime_block(
            title=title, start_hm=start_hm, end_hm=end_hm, away=away
        )
        if block is not None:
            raw_blocks.append(block)

    # 2. Accepted runtime offers that carry explicit clock windows for today.
    offer_src = sched.get("schedule_offers")
    if offer_src is None:
        offer_src = doc.get("schedule_offers")
    if offer_src is None:
        offer_src = doc.get("offers")
    for rec in _et_iter_records(offer_src, ("offer_id", "id")):
        offer_id = str(rec.get("offer_id") or rec.get("id") or "").strip()
        decision_text = _et_decision_text(
            rec.get("decision") or rec.get("status") or rec.get("state")
        )
        if offer_id in accepted_offer_ids:
            decision_text = "ACCEPTED"
        if decision_text not in _ET_ACCEPT_VALUES:
            continue
        start_hm = _et_pick_hm(rec, ("start_hhmm", "start_hm", "start", "from_hm"))
        end_hm = _et_pick_hm(rec, ("end_hhmm", "end_hm", "end", "to_hm"))
        if start_hm and end_hm:
            if not _et_applies_today(
                rec,
                weekday_code=weekday_code,
                weekday_num=weekday_num,
                local_date=local_date,
            ):
                continue
        else:
            start_dt = _parse_iso_strict(
                rec.get("start_at") or rec.get("scheduled_at") or rec.get("starts_at")
            )
            end_dt = _parse_iso_strict(
                rec.get("end_at") or rec.get("ends_at") or rec.get("due_at")
            )
            if start_dt is None or end_dt is None:
                continue
            if start_dt.date().isoformat() != local_date and end_dt.date().isoformat() != local_date:
                continue
            start_hm = start_dt.strftime("%H:%M")
            end_hm = end_dt.strftime("%H:%M")
        title = _sanitize_text(
            rec.get("title_cn") or rec.get("title") or rec.get("kind") or "接下的委托",
            field="et.offer.title",
            max_len=MAX_TIMETABLE_TITLE,
            required=False,
        ) or "接下的委托"
        away = bool(rec.get("away_from_home")) if "away_from_home" in rec else True
        block = _et_norm_runtime_block(
            title=title, start_hm=start_hm, end_hm=end_hm, away=away
        )
        if block is not None:
            raw_blocks.append(block)

    # 3. Active deadlines due today (due_at minus minutes forms the work window).
    deadline_src = sched.get("deadlines")
    if deadline_src is None:
        deadline_src = doc.get("deadlines")
    for rec in _et_iter_records(deadline_src, ("offer_id", "deadline_id", "id")):
        status_text = _et_decision_text(rec.get("status") or rec.get("state"))
        if status_text in _ET_DEADLINE_CLOSED or rec.get("completed_at"):
            continue
        due_dt = _parse_iso_strict(
            rec.get("due_at") or rec.get("deadline_at") or rec.get("due_date")
        )
        if due_dt is None or due_dt.date().isoformat() != local_date:
            continue
        minutes = max(15, min(16 * 60, _safe_int(rec.get("minutes"), 60)))
        start_min = due_dt.hour * 60 + due_dt.minute - minutes
        if start_min < 0:
            start_min = 0
        start_hm = _minutes_to_hm(start_min)
        end_hm = due_dt.strftime("%H:%M")
        title = _sanitize_text(
            rec.get("title_cn") or rec.get("title") or "委托截止",
            field="et.deadline.title",
            max_len=MAX_TIMETABLE_TITLE,
            required=False,
        ) or "委托截止"
        away = bool(rec.get("away_from_home")) if "away_from_home" in rec else False
        block = _et_norm_runtime_block(
            title=title, start_hm=start_hm, end_hm=end_hm, away=away
        )
        if block is not None:
            raw_blocks.append(block)

    # 4. Today's declared busy periods that carry explicit HH:MM windows.
    busy_src = doc.get("busy_periods")
    if busy_src is None:
        busy_src = sched.get("busy_periods")
    for rec in _et_iter_records(busy_src):
        if not _et_applies_today(
            rec,
            weekday_code=weekday_code,
            weekday_num=weekday_num,
            local_date=local_date,
        ):
            continue
        start_hm = _et_pick_hm(rec, ("start_hhmm", "start_hm", "start", "begin"))
        end_hm = _et_pick_hm(rec, ("end_hhmm", "end_hm", "end", "finish"))
        if not start_hm or not end_hm:
            continue
        title = _sanitize_text(
            rec.get("title_cn") or rec.get("title") or rec.get("label") or "忙碌时段",
            field="et.busy.title",
            max_len=MAX_TIMETABLE_TITLE,
            required=False,
        ) or "忙碌时段"
        away = bool(rec.get("away_from_home")) if "away_from_home" in rec else False
        block = _et_norm_runtime_block(
            title=title, start_hm=start_hm, end_hm=end_hm, away=away
        )
        if block is not None:
            raw_blocks.append(block)

    # Deterministic order + drop colliding overlaps so one bad runtime row cannot
    # produce a double-booked timeline.
    raw_blocks.sort(key=lambda item: (_hm_to_minutes(str(item["start_hm"])), _hm_to_minutes(str(item["end_hm"]))))
    accepted: list[dict[str, Any]] = []
    accepted_ranges: list[tuple[int, int]] = []
    for block in raw_blocks:
        s_min = _hm_to_minutes(str(block["start_hm"]))
        e_min = _hm_to_minutes(str(block["end_hm"]))
        if e_min <= s_min:
            continue
        if any(s_min < other_e and other_s < e_min for other_s, other_e in accepted_ranges):
            continue
        accepted.append(block)
        accepted_ranges.append((s_min, e_min))
    return accepted[:MAX_BLOCKS_PER_DAY]


def _read_recipes_and_dislikes_zero_write(
    day_root: Optional[Path],
    *,
    veg_default: bool,
) -> tuple[list[str], list[str]]:
    recipes: list[str] = []
    dislikes: list[str] = []
    if day_root is None:
        return recipes, dislikes

    try:
        from components.phone import home_hearth_view as _hhv
    except Exception:
        try:
            import home_hearth_view as _hhv  # type: ignore[no-redef]
        except Exception:
            _hhv = None  # type: ignore[assignment]
    if _hhv is not None:
        try:
            rec_state, err = _hhv.read_recipes_state(day_root)
            if err is None and isinstance(rec_state, Mapping):
                for row in rec_state.get("recipes") or []:
                    if not isinstance(row, Mapping):
                        continue
                    title = str(row.get("title_cn") or row.get("title") or "").strip()[:MAX_ITEM_CHARS]
                    if not title:
                        continue
                    if veg_default and any(t in title for t in _llm_planner.VEG_FORBIDDEN_MEAT_TERMS):
                        continue
                    recipes.append(title)
        except Exception:
            pass

    ext_path = Path(day_root) / "memory" / "v09_chat_turn_extractor_state.json"
    if _is_regular_file(ext_path):
        try:
            from components.life.scripts import v09_chat_turn_extractor as _ext
            if not _ext.load_barrier_readonly(day_root).get("fail_closed"):
                ext_doc = _ext.load_state_readonly(day_root)
                raw_records = ext_doc.get("records")
                rec_iter = (
                    raw_records.values()
                    if isinstance(raw_records, Mapping)
                    else (raw_records if isinstance(raw_records, list) else ())
                )
                for rec in rec_iter:
                    if not isinstance(rec, Mapping):
                        continue
                    if str(rec.get("kind") or "") == "dislike":
                        det = _strip_so(str(rec.get("exact_detail") or "")).strip()
                        if 0 < len(det) <= 12 and not any(p in det for p in ("。", "？", "！", "\n")):
                            if det not in dislikes:
                                dislikes.append(det)
        except Exception:
            pass

    return recipes[:12], dislikes[:12]


def _recipe_adjustment_projection(raw: Any, *, recipe_id: str) -> Optional[dict[str, Any]]:
    """The authored next-time note plus its real cooking-receipt provenance (read-only).

    Only a note she wrote after a real cook is surfaced.  It carries the receipt reference
    (dish object id + the ingredient ids the dish was made from) so the "why" is traceable,
    and it explicitly does not claim that anything was tasted, debited or auto-applied.
    """

    if not isinstance(raw, Mapping):
        return None
    text = str(raw.get("text") or "").strip()[:180]
    receipt = raw.get("receipt_ref") if isinstance(raw.get("receipt_ref"), Mapping) else {}
    dish_id = str(receipt.get("dish_object_id") or "").strip()
    if not text or not dish_id:
        return None
    ingredients = [
        str(entry).strip()[:80]
        for entry in (receipt.get("made_from_object_ids") or [])
        if isinstance(entry, str) and entry.strip()
    ]
    if not ingredients:
        return None
    return {
        "text": text,
        "author_side": "her",
        "recipe_id": str(raw.get("recipe_id") or recipe_id or ""),
        "revision": _safe_int(raw.get("revision"), 0) or None,
        "updated_at": str(raw.get("updated_at") or "")[:40] or None,
        "receipt_ref": {
            "dish_object_id": dish_id,
            "dish_label_cn": str(receipt.get("dish_label_cn") or "")[:60] or None,
            "made_from_object_ids": ingredients[:8],
            "cook_state": "cooked",
            "cooked_at": str(receipt.get("cooked_at") or "")[:40] or None,
            "source": "v08_universal_matter",
        },
        "provenance": "actual_cook_receipt",
        "auto_generated": False,
        "ingredients_debited": False,
        "cooked_claimed": False,
        "tasted_claimed": False,
        "cooking_count_is_not_preference": True,
    }


def _read_recipe_cards_zero_write(
    day_root: Optional[Path],
    *,
    veg_default: bool = True,
) -> list[dict[str, Any]]:
    """Read the shared recipe cards plus their authored adjustments; never writes.

    The card identity travels with the selection, so a next-time note can only surface for
    the exact card it was bound to -- two similar dish names are never stitched together.
    """

    if day_root is None:
        return []
    try:
        from components.phone import home_hearth_view as _hhv_cards
    except Exception:
        try:
            import home_hearth_view as _hhv_cards  # type: ignore[no-redef]
        except Exception:
            return []
    try:
        rec_state, err = _hhv_cards.read_recipes_state(day_root)
    except Exception:
        return []
    if err is not None or not isinstance(rec_state, Mapping):
        return []
    cards: list[dict[str, Any]] = []
    for row in rec_state.get("recipes") or []:
        if not isinstance(row, Mapping):
            continue
        title = str(row.get("title_cn") or row.get("title") or "").strip()[:MAX_ITEM_CHARS]
        if not title:
            continue
        if veg_default and any(t in title for t in _llm_planner.VEG_FORBIDDEN_MEAT_TERMS):
            continue
        recipe_id = str(row.get("recipe_id") or "").strip()
        if not recipe_id:
            continue
        cards.append({
            "recipe_id": recipe_id,
            "title": title,
            "author_side": str(row.get("author_side") or ""),
            "adjustment": _recipe_adjustment_projection(row.get("adjustment"),
                                                        recipe_id=recipe_id),
        })
    return cards[:12]


# ---------------------------------------------------------------------------------------------
# Circadian Ring Math & Phase Resolution
# ---------------------------------------------------------------------------------------------


def _wake_min(indexed_day: int, rhythm: Mapping[str, str]) -> int:
    if int(indexed_day) >= 6:
        return _hm_to_minutes(rhythm["weekend_wake_hm"])
    return _hm_to_minutes(rhythm["wake_hm"])


def _in_arc(now_min: int, start_min: int, end_min: int) -> bool:
    s = start_min % 1440
    e = end_min % 1440
    if s < e:
        return s <= now_min < e
    if s > e:
        return now_min >= s or now_min < e
    return False


def _phase(
    kind: str,
    label_cn: str,
    detail_cn: str,
    *,
    primitive: str,
    title_cn: str = "",
    location_id: str,
    location_cn: str,
    room_zone: Optional[str],
    away_from_home: bool = False,
    at_campus: bool = False,
    course_title: Optional[str] = None,
    quiet_sleep: bool = False,
    hand_busy_private: bool = False,
    source: str = "rhythm",
    started_min: int,
    ends_min: int,
    now_min: int,
    obligation_id: str = "",
    pay_cents: int = 0,
    job_kind: str = "",
    effect: Optional[Mapping[str, Any]] = None,
    dish_cn: str = "",
) -> dict[str, Any]:
    duration = ends_min - started_min
    if duration <= 0:
        duration += 24 * 60
    elapsed = now_min - started_min
    if elapsed < 0:
        elapsed += 24 * 60
    elapsed = max(0, min(duration, elapsed))
    remaining = max(0, duration - elapsed)
    progress = int(round(100.0 * elapsed / duration)) if duration > 0 else 100
    eff_title = (title_cn or label_cn or "日常").strip()
    busy = primitive in ("sleeping", "napping", "engaged_away", "focused_home", "washing")
    out: dict[str, Any] = {
        "primitive": primitive,
        "kind": kind,
        "title_cn": eff_title,
        "label_cn": label_cn,
        "detail_cn": detail_cn,
        "location_id": location_id,
        "location_cn": location_cn,
        "room_zone": None if away_from_home else room_zone,
        "away_from_home": bool(away_from_home),
        "at_campus": bool(at_campus),
        "course_title": course_title,
        "quiet_sleep": bool(quiet_sleep),
        "hand_busy_private": bool(hand_busy_private),
        "busy": bool(busy),
        "source": source,
        "started_hm": _minutes_to_hm(started_min),
        "ends_hm": _minutes_to_hm(ends_min),
        "remaining_minutes": int(remaining),
        "progress_pct": int(max(0, min(100, progress))),
    }
    if obligation_id:
        out["obligation_id"] = str(obligation_id)[:48]
    if pay_cents > 0:
        out["pay_cents"] = int(pay_cents)
    if job_kind:
        out["job_kind"] = str(job_kind)[:48]
    if isinstance(effect, Mapping) and str(effect.get("verb") or "").strip():
        out["effect"] = copy.deepcopy(dict(effect))
    if dish_cn:
        out["dish_cn"] = str(dish_cn).strip()[:24]
    return out


def _open_activity_id(override: Mapping[str, Any]) -> str:
    if override.get("action") != "start_activity":
        return ""
    stored_id = override.get("activity_id")
    if isinstance(stored_id, str) and stored_id:
        return stored_id
    return f"legacy_activity_{_tx.payload_fingerprint(override)}"


def _override_phase(override: Mapping[str, Any], now_dt: datetime) -> Optional[dict[str, Any]]:
    ends_at = override.get("ends_at")
    end_dt = _parse_iso_strict(ends_at)
    if end_dt is None or end_dt <= now_dt:
        return None
    started_at = override.get("started_at")
    start_dt = _parse_iso_strict(started_at) or now_dt
    if end_dt <= start_dt:
        return None
    duration_min = max(1, int(round((end_dt - start_dt).total_seconds() / 60.0)))
    elapsed_min = max(0, min(duration_min, int(round((now_dt - start_dt).total_seconds() / 60.0))))
    start_min = start_dt.hour * 60 + start_dt.minute
    kind = str(override.get("kind") or "free_living")
    prim = str(override.get("primitive") or "")
    if prim not in PRIMITIVES:
        prim = _kind_to_primitive(kind, bool(override.get("away_from_home") or override.get("at_campus")))
    away = bool(override.get("away_from_home")) if "away_from_home" in override else (
        bool(override.get("at_campus")) or prim in _AWAY_PRIMITIVES or kind in _AWAY_LEGACY_KINDS
    )
    quiet_sleep = bool(override.get("quiet_sleep")) or prim in ("sleeping", "napping")
    hand_busy = bool(override.get("hand_busy_private")) or kind == "evening_shower"
    zone = override.get("room_zone")
    if away:
        zone = None
    elif not zone:
        zone = _default_zone_for_primitive(prim, kind)
    eff = override.get("effect")
    phase = _phase(
        kind,
        str(override.get("label_cn") or override.get("title_cn") or "自由生活"),
        str(override.get("detail_cn") or ""),
        primitive=prim,
        title_cn=str(override.get("title_cn") or override.get("label_cn") or ""),
        location_id=str(override.get("location_id") or ("away_place" if away else "home_room")),
        location_cn=str(override.get("location_cn") or ("外面" if away else "房间")),
        room_zone=zone,
        away_from_home=away,
        at_campus=bool(override.get("at_campus")),
        course_title=override.get("course_title"),
        quiet_sleep=quiet_sleep,
        hand_busy_private=hand_busy,
        source=str(override.get("source") or "live_override"),
        started_min=start_min,
        ends_min=start_min + duration_min,
        now_min=start_min + elapsed_min,
        effect=eff if isinstance(eff, Mapping) else None,
        dish_cn=str(override.get("dish_cn") or ""),
    )
    activity_id = _open_activity_id(override)
    if activity_id:
        phase["activity_id"] = activity_id
    return phase


def _kind_to_primitive(kind: str, away: bool) -> str:
    if kind == "sleeping":
        return "sleeping"
    if kind == "afternoon_nap":
        return "napping"
    if kind in ("morning_wash", "evening_wash", "evening_shower"):
        return "washing"
    if kind == "cooking_prep":
        return "meal_prep"
    if kind == "eating":
        return "eating"
    if kind in ("studying", "focused_home"):
        return "focused_home"
    if kind in ("errand_outing", "casual_away"):
        return "casual_away"
    if kind in ("in_class", "library_study", "club_activity", "engaged_away"):
        return "engaged_away"
    return "casual_away" if away else "free_home"


def _default_zone_for_primitive(prim: str, kind: str = "") -> Optional[str]:
    if prim in ("sleeping", "napping"):
        return "bed"
    if prim == "focused_home":
        return "desk"
    if prim in ("meal_prep", "eating"):
        return "kitchen"
    if prim == "washing":
        return "entry"
    if prim in _AWAY_PRIMITIVES:
        return None
    return "sofa"


def _biological_windows(
    weekday: int,
    rhythm: Mapping[str, str],
) -> dict[str, Any]:
    """Derive circadian biological slots relative to sleep/wake anchor on the 24h ring."""

    wake = _wake_min(weekday, rhythm)
    tomorrow_wake = _wake_min((weekday % 7) + 1, rhythm)
    sleep_start = _hm_to_minutes(rhythm["sleep_hm"])
    night_shift_sleep = sleep_start < wake and sleep_start >= 5 * 60
    awake_span = (sleep_start - wake) % 1440
    if awake_span <= 0:
        awake_span = 16 * 60

    wash_wake = (wake, (wake + 25) % 1440)
    m1_start = (wake + 25) % 1440
    m1_end = (wake + 50) % 1440

    if not night_shift_sleep and 4 * 60 <= wake <= 11 * 60:
        meal_slots = (
            ("breakfast", "早饭", m1_start, m1_end),
            ("lunch", "午饭", 12 * 60, 12 * 60 + 40),
            ("dinner", "晚饭", 18 * 60 + 10, 18 * 60 + 50),
        )
        prep_window = (17 * 60 + 50, 18 * 60 + 10)
        shower_start = 22 * 60
        if sleep_start >= 20 * 60:
            shower_start = min(22 * 60, sleep_start - 45)
        elif sleep_start < 5 * 60:
            shower_start = 22 * 60
        shower_window = (shower_start % 1440, (shower_start + 30) % 1440)
        ew_start = (shower_start + 30) % 1440
        ew_end = sleep_start if (20 * 60 <= sleep_start) else 0
        if sleep_start >= 20 * 60 and sleep_start <= ew_start:
            ew_start = max(wake, sleep_start - 20)
            ew_end = sleep_start
        evening_wash_window = (ew_start, ew_end)
    else:
        # Circadian floating mode (e.g. night-shift 17:00 wake -> 09:00 daytime sleep).
        m2_start = (wake + int(awake_span * 0.45)) % 1440
        m3_start = (wake + int(awake_span * 0.75)) % 1440
        meal_slots = (
            ("breakfast", "醒后简餐", m1_start, m1_end),
            ("lunch", "中段正餐", m2_start, (m2_start + 40) % 1440),
            ("dinner", "收班热食", m3_start, (m3_start + 40) % 1440),
        )
        prep_window = ((m3_start - 20) % 1440, m3_start)
        shower_window = ((sleep_start - 60) % 1440, (sleep_start - 30) % 1440)
        evening_wash_window = ((sleep_start - 30) % 1440, sleep_start)

    return {
        "wake": wake,
        "tomorrow_wake": tomorrow_wake,
        "sleep_start": sleep_start,
        "night_shift_sleep": night_shift_sleep,
        "post_midnight_bedtime": sleep_start < wake and not night_shift_sleep,
        "awake_span": awake_span,
        "wash_wake": wash_wake,
        "meal_slots": meal_slots,
        "prep_window": prep_window,
        "shower_window": shower_window,
        "evening_wash_window": evening_wash_window,
    }


def _block_segments_for_day(
    block: Mapping[str, Any],
    *,
    is_spillover: bool = False,
) -> Optional[tuple[int, int, Mapping[str, Any]]]:
    s_min = _hm_to_minutes(str(block["start_hm"]))
    e_min = _hm_to_minutes(str(block["end_hm"]))
    if e_min > s_min:
        return None if is_spillover else (s_min, e_min, block)
    # Cross-midnight block (start > end, e.g. 21:00 -> 06:00).
    if is_spillover:
        return (0, e_min, block) if e_min > 0 else None
    return (s_min, 24 * 60, block)


def _today_effective_segments(
    state: Mapping[str, Any],
    *,
    weekday: int,
    local_date: str,
    pack_blocks: list[dict[str, Any]],
    commitment_blocks: list[dict[str, Any]],
    sick_leave_rest: bool,
    runtime_blocks: Optional[list[dict[str, Any]]] = None,
    prev_pack_blocks: Optional[list[dict[str, Any]]] = None,
) -> list[tuple[int, int, dict[str, Any]]]:
    """Collect concrete today [start_min, end_min) segments across custom/override/pack/commitments."""

    prev_weekday = ((weekday - 2) % 7) + 1
    try:
        prev_local_date = (datetime.strptime(local_date, "%Y-%m-%d").date() - timedelta(days=1)).isoformat()
    except ValueError:
        prev_local_date = ""
    overrides = state.get("date_overrides") if isinstance(state.get("date_overrides"), Mapping) else {}
    today_ov = overrides.get(local_date) if isinstance(overrides.get(local_date), Mapping) else None
    prev_ov = (
        overrides.get(prev_local_date)
        if prev_local_date and isinstance(overrides.get(prev_local_date), Mapping)
        else None
    )

    if today_ov is not None:
        if today_ov.get("mode") == "day_off":
            today_custom: list[dict[str, Any]] = []
        else:
            today_custom = list(today_ov.get("blocks") or [])
    else:
        sched = state.get("weekly_schedule") or {}
        today_custom = list(sched.get(str(weekday)) or [])

    if prev_ov is not None:
        if prev_ov.get("mode") == "day_off":
            prev_custom: list[dict[str, Any]] = []
            effective_prev_pack_blocks: list[dict[str, Any]] = []
        else:
            prev_custom = list(prev_ov.get("blocks") or [])
            effective_prev_pack_blocks = list(prev_pack_blocks or [])
    else:
        sched_map = state.get("weekly_schedule") or {}
        prev_custom = list(sched_map.get(str(prev_weekday)) or [])
        effective_prev_pack_blocks = list(prev_pack_blocks or [])

    raw_candidates: list[tuple[int, int, dict[str, Any]]] = []
    # 1. Previous day cross-midnight spillovers (00:00..end_hm)
    if today_ov is None or today_ov.get("mode") != "day_off":
        for blk in prev_custom:
            seg = _block_segments_for_day(blk, is_spillover=True)
            if seg is not None:
                raw_candidates.append((seg[0], seg[1], dict(seg[2])))
        for blk in effective_prev_pack_blocks:
            seg = _block_segments_for_day(blk, is_spillover=True)
            if seg is not None:
                raw_candidates.append((seg[0], seg[1], dict(seg[2])))
    # 2. Today's custom/override blocks
    for blk in today_custom:
        seg = _block_segments_for_day(blk, is_spillover=False)
        if seg is not None:
            raw_candidates.append((seg[0], seg[1], dict(seg[2])))
    # 3. Character pack obligations (only when pack explicitly declared clock slots)
    if today_ov is None or today_ov.get("mode") != "day_off":
        for blk in pack_blocks:
            seg = _block_segments_for_day(blk, is_spillover=False)
            if seg is not None:
                raw_candidates.append((seg[0], seg[1], dict(seg[2])))
    # 4. World commitments
    for blk in commitment_blocks:
        seg = _block_segments_for_day(blk, is_spillover=False)
        if seg is not None:
            raw_candidates.append((seg[0], seg[1], dict(seg[2])))

    # 4.5 Ch.39 runtime obligations/deadlines/busy windows. Explicit date
    # overrides, weekly schedule, pack blocks and world commitments always win
    # on overlap; runtime rows only fill gaps the static schedule never covered.
    if runtime_blocks and (today_ov is None or today_ov.get("mode") != "day_off"):
        for blk in runtime_blocks:
            seg = _block_segments_for_day(blk, is_spillover=False)
            if seg is None:
                continue
            s0, e0, b0 = seg
            if any(s0 < e1 and s1 < e0 for s1, e1, _ in raw_candidates):
                continue
            raw_candidates.append((s0, e0, b0))

    # Sick leave rest keeps home blocks but exempts away shifts/classes cleanly.
    if sick_leave_rest:
        raw_candidates = [
            seg for seg in raw_candidates if not bool(seg[2].get("away_from_home"))
        ]

    # 5. Today's accepted LLM day plan flexible blocks & safe skips on optional blocks
    llm_plan = state.get("llm_day_plan")
    if isinstance(llm_plan, Mapping) and str(llm_plan.get("local_date") or "") == local_date:
        skip_set = {
            str(item).strip()
            for item in (llm_plan.get("skip_blocks") or [])
            if str(item).strip()
        }
        if skip_set:
            raw_candidates = [
                (s0, e0, b0)
                for s0, e0, b0 in raw_candidates
                if bool(b0.get("pay_cents") or b0.get("obligation_id") or b0.get("verified_work"))
                or (
                    str(b0.get("title_cn") or "").strip() not in skip_set
                    and str(b0.get("title") or "").strip() not in skip_set
                    and str(b0.get("kind") or "").strip() not in skip_set
                )
            ]
        for raw_blk in llm_plan.get("blocks") or []:
            blk = _normalize_block_item(raw_blk, default_source="llm_plan")
            if blk is None:
                continue
            seg = _block_segments_for_day(blk, is_spillover=False)
            if seg is None:
                continue
            s0, e0, b0 = seg
            if any(s0 < e1 and s1 < e0 for s1, e1, _ in raw_candidates):
                continue
            raw_candidates.append((s0, e0, b0))

    raw_candidates.sort(key=lambda item: (item[0], item[1]))
    return raw_candidates


def _select_phase(
    now_dt: datetime,
    *,
    weekday: int,
    rhythm: Mapping[str, str],
    segments: list[tuple[int, int, dict[str, Any]]],
    override: Optional[Mapping[str, Any]],
    free_mood_cn: str = "",
    idle_mood_seed: str = "",
    skip_blocks: Optional[set[str]] = None,
) -> dict[str, Any]:
    now_min = now_dt.hour * 60 + now_dt.minute
    if isinstance(override, Mapping):
        active = _override_phase(override, now_dt)
        if active is not None:
            return active

    bio = _biological_windows(weekday, rhythm)
    wake = bio["wake"]
    tomorrow_wake = bio["tomorrow_wake"]
    sleep_start = bio["sleep_start"]
    night_shift_sleep = bio["night_shift_sleep"]
    post_midnight = bio["post_midnight_bedtime"]

    # 1. Circadian sleep arc (supports night sleep, post-midnight sleep & daytime night-shift sleep)
    if sleep_start < wake:
        if sleep_start <= now_min < wake:
            lbl = "白天补觉" if night_shift_sleep else "睡觉中"
            det = "白天关灯补觉，房间安静" if night_shift_sleep else "夜里熟睡，房间安静"
            return _phase(
                "sleeping",
                lbl,
                det,
                primitive="sleeping",
                title_cn=lbl,
                location_id="home_bed",
                location_cn="卧室",
                room_zone="bed",
                quiet_sleep=True,
                started_min=sleep_start,
                ends_min=wake,
                now_min=now_min,
            )
    elif now_min >= sleep_start or now_min < wake:
        if now_min >= sleep_start:
            started, ends = sleep_start, sleep_start + ((24 * 60 - sleep_start) + tomorrow_wake)
        else:
            started, ends = sleep_start - 24 * 60, wake
        return _phase(
            "sleeping",
            "睡觉中",
            "夜里熟睡，房间安静",
            primitive="sleeping",
            title_cn="睡觉中",
            location_id="home_bed",
            location_cn="卧室",
            room_zone="bed",
            quiet_sleep=True,
            started_min=started,
            ends_min=ends,
            now_min=now_min,
        )

    # 2. Scheduled custom/pack/commitment/LLM blocks always beat generic wash/nap/meal defaults
    for s_min, e_min, blk in segments:
        if s_min <= now_min < e_min:
            prim = str(blk.get("primitive") or "engaged_away")
            kind = str(blk.get("kind") or prim)
            away = bool(blk.get("away_from_home"))
            loc_cn = str(blk.get("location_cn") or ("外面" if away else "房间"))
            title_cn = str(blk.get("title_cn") or blk.get("title") or "忙碌中")
            detail_cn = str(blk.get("detail_cn") or f"在{loc_cn}{title_cn}")
            loc_id = (
                {
                    "in_class": "campus_classroom",
                    "library_study": "campus_library",
                    "club_activity": "campus_club",
                    "errand_outing": "town_errand",
                }.get(kind, "away_place")
                if away
                else f"home_{blk.get('room_zone') or 'desk'}"
            )
            return _phase(
                kind,
                str(blk.get("label_cn") or title_cn),
                detail_cn,
                primitive=prim,
                title_cn=title_cn,
                location_id=loc_id,
                location_cn=loc_cn,
                room_zone=None if away else (blk.get("room_zone") or "desk"),
                away_from_home=away,
                at_campus=bool(blk.get("at_campus")),
                course_title=blk.get("course_title"),
                quiet_sleep=(prim == "napping"),
                source=str(blk.get("source") or "custom_schedule"),
                started_min=s_min,
                ends_min=e_min,
                now_min=now_min,
                obligation_id=str(blk.get("obligation_id") or ""),
                pay_cents=int(blk.get("pay_cents") or 0),
                job_kind=str(blk.get("job_kind") or ""),
                effect=blk.get("effect") if isinstance(blk.get("effect"), Mapping) else None,
            )

    # 3. Wake wash
    ww_s, ww_e = bio["wash_wake"]
    if _in_arc(now_min, ww_s, ww_e):
        return _phase(
            "morning_wash",
            "醒后洗漱" if night_shift_sleep else "晨间洗漱",
            "醒来洗漱，慢慢清醒过来",
            primitive="washing",
            title_cn="醒后洗漱" if night_shift_sleep else "晨间洗漱",
            location_id="home_bathroom",
            location_cn="洗手间",
            room_zone="entry",
            started_min=ww_s,
            ends_min=ww_s + 25,
            now_min=now_min,
        )

    # 4. Meals
    _skips = set(skip_blocks or ())
    for _sk, m_lbl, ms, me in bio["meal_slots"]:
        if _sk in _skips or f"{_sk}_meal" in _skips:
            continue
        if _in_arc(now_min, ms, me):
            return _phase(
                "eating",
                m_lbl,
                f"在房间吃{m_lbl}",
                primitive="eating",
                title_cn=m_lbl,
                location_id="home_kitchen",
                location_cn="餐厨",
                room_zone="kitchen",
                started_min=ms,
                ends_min=ms + _arc_len(ms, me),
                now_min=now_min,
            )

    # 5. Cooking prep right before dinner
    ps, pe = bio["prep_window"]
    if "dinner" not in _skips and "dinner_meal" not in _skips and _in_arc(now_min, ps, pe):
        return _phase(
            "cooking_prep",
            "准备餐食",
            "在厨房热饭准备吃食",
            primitive="meal_prep",
            title_cn="准备餐食",
            location_id="home_kitchen",
            location_cn="厨房",
            room_zone="kitchen",
            started_min=ps,
            ends_min=ps + 20,
            now_min=now_min,
        )

    # 6. Shower & pre-sleep wash
    sh_s, sh_e = bio["shower_window"]
    if "evening_shower" not in _skips and _in_arc(now_min, sh_s, sh_e):
        return _phase(
            "evening_shower",
            "洗热水澡",
            "在洗手间洗澡放松，暂时没拿手机",
            primitive="washing",
            title_cn="洗热水澡",
            location_id="home_bathroom",
            location_cn="洗手间",
            room_zone="entry",
            hand_busy_private=True,
            started_min=sh_s,
            ends_min=sh_s + 30,
            now_min=now_min,
        )

    ew_s, ew_e = bio["evening_wash_window"]
    if ew_s != ew_e and _in_arc(now_min, ew_s, ew_e):
        return _phase(
            "evening_wash",
            "睡前洗漱",
            "收拾一下、洗漱准备休息",
            primitive="washing",
            title_cn="睡前洗漱",
            location_id="home_bathroom",
            location_cn="洗手间",
            room_zone="entry",
            started_min=ew_s,
            ends_min=ew_s + _arc_len(ew_s, ew_e),
            now_min=now_min,
        )

    # 7. Free living (deterministic bounds up to next block/bio edge — 0 churn)
    boundaries: list[tuple[int, int]] = []
    for s_m, e_m, _ in segments:
        boundaries.append((s_m, e_m))
    boundaries.append((ww_s, (ww_s + 25) % 1440))
    for _sk, _ml, ms, me in bio["meal_slots"]:
        if _sk not in _skips and f"{_sk}_meal" not in _skips:
            boundaries.append((ms, me))
    if "dinner" not in _skips and "dinner_meal" not in _skips:
        boundaries.append((ps, pe))
    if "evening_shower" not in _skips:
        boundaries.append((sh_s, sh_e))
    if ew_s != ew_e:
        boundaries.append((ew_s, ew_e))

    day_blocks = _flatten_day_intervals(boundaries)
    floor_min = wake if (sleep_start >= wake and now_min >= wake) or night_shift_sleep else 0
    if sleep_start < wake:
        ceil_min = sleep_start if now_min < sleep_start else 24 * 60
    else:
        ceil_min = sleep_start if not post_midnight else 24 * 60
    if night_shift_sleep and now_min >= wake:
        floor_min = wake
        ceil_min = 24 * 60
    gap_start = max([floor_min] + [be for bs, be in day_blocks if be <= now_min and bs < ceil_min])
    gap_end = min([ceil_min] + [bs for bs, _be in day_blocks if bs > now_min])
    if gap_end <= gap_start:
        gap_start = now_min
        gap_end = min(ceil_min if ceil_min > now_min else 24 * 60, now_min + 60)
        if gap_end <= gap_start:
            gap_end = now_min + 60

    mood_detail = free_mood_cn.strip() or idle_mood_seed.strip() or "在屋里自在待着，按自己的节奏慢下来"
    return _phase(
        "free_living",
        "自在生活",
        mood_detail,
        primitive="free_home",
        title_cn="自在生活",
        location_id="home_room",
        location_cn="屋里",
        room_zone="sofa",
        started_min=gap_start,
        ends_min=gap_end,
        now_min=now_min,
    )


def _arc_len(s: int, e: int) -> int:
    val = (e - s) % 1440
    return val if val > 0 else 1440


def _flatten_day_intervals(intervals: list[tuple[int, int]]) -> list[tuple[int, int]]:
    flat: list[tuple[int, int]] = []
    for s, e in intervals:
        s_m, e_m = s % 1440, e % 1440
        if s_m == e_m:
            continue
        if e_m > s_m:
            flat.append((s_m, e_m))
        else:
            flat.append((s_m, 1440))
            if e_m > 0:
                flat.append((0, e_m))
    return flat


def _compute_free_gaps(
    weekday: int,
    rhythm: Mapping[str, str],
    segments: list[tuple[int, int, dict[str, Any]]],
    now_min: int = 0,
) -> list[dict[str, str]]:
    """Compute remaining open free-time gaps [start_hm, end_hm] for optional LLM planning."""

    bio = _biological_windows(weekday, rhythm)
    wake = bio["wake"]
    sleep_start = bio["sleep_start"]
    occupied: list[tuple[int, int]] = [(s, e) for s, e, _ in segments]
    occupied.append(bio["wash_wake"])
    for _sk, _ml, ms, me in bio["meal_slots"]:
        occupied.append((ms, me))
    occupied.append(bio["prep_window"])
    occupied.append(bio["shower_window"])
    if bio["evening_wash_window"][0] != bio["evening_wash_window"][1]:
        occupied.append(bio["evening_wash_window"])
    if sleep_start > wake:
        occupied.append((sleep_start, 1440))
        occupied.append((0, wake))
    else:
        occupied.append((sleep_start, wake))

    flat = sorted(_flatten_day_intervals(occupied))
    merged: list[list[int]] = []
    for s, e in flat:
        if not merged or s > merged[-1][1]:
            merged.append([s, e])
        else:
            merged[-1][1] = max(merged[-1][1], e)

    gaps: list[dict[str, str]] = []
    cursor = max(0, min(1440, now_min))
    for bs, be in merged:
        if be <= cursor:
            continue
        if bs > cursor and (bs - cursor) >= 30:
            gaps.append({"start_hm": _minutes_to_hm(cursor), "end_hm": _minutes_to_hm(bs)})
        cursor = max(cursor, be)
    if 1440 - cursor >= 30:
        gaps.append({"start_hm": _minutes_to_hm(cursor), "end_hm": "23:59"})
    return gaps[:6]


def _day_index(now_dt: datetime) -> int:
    return (now_dt.date() - _EPOCH.date()).days


def _pick_dish_for_slot(
    slot_key: str,
    now_dt: datetime,
    *,
    llm_meals: Optional[Mapping[str, Any]] = None,
    recipes_pool: tuple[str, ...] = (),
    dislikes: tuple[str, ...] = (),
) -> tuple[str, str]:
    """Select an honest vegetarian/dislike-safe dish from LLM plan -> saved recipes -> built-in pool."""

    def _is_disliked(text: str) -> bool:
        folded = text.casefold()
        return any(d.casefold() in folded for d in dislikes if d)

    if isinstance(llm_meals, Mapping) and isinstance(llm_meals.get(slot_key), Mapping):
        entry = llm_meals[slot_key]
        d = str(entry.get("dish_cn") or "").strip()[:MAX_ITEM_CHARS]
        f = str(entry.get("flavor_note_cn") or "顺口家常").strip()[:MAX_NOTE_CHARS]
        if d and not _is_disliked(d):
            return d, f

    index = _day_index(now_dt)
    if recipes_pool and slot_key in ("lunch", "dinner"):
        safe_rec = [r for r in recipes_pool if not _is_disliked(r)]
        if safe_rec:
            idx = (index + (1 if slot_key == "dinner" else 0)) % len(safe_rec)
            return safe_rec[idx], "自己常做的家常味"

    pool = _VEG_BREAKFASTS if slot_key == "breakfast" else (_VEG_LUNCHES if slot_key == "lunch" else _VEG_DINNERS)
    safe_pool = [(d, f) for d, f in pool if not _is_disliked(d)] or list(pool)
    offset = 1 if slot_key == "dinner" else 0
    return safe_pool[(index + offset) % len(safe_pool)]


def _choose_dish_with_card(
    slot_key: str,
    now_dt: datetime,
    *,
    llm_meals: Optional[Mapping[str, Any]] = None,
    recipe_cards: Sequence[Mapping[str, Any]] = (),
    dislikes: Sequence[str] = (),
) -> tuple[str, str, Optional[dict[str, Any]], str]:
    """Pick today's dish *with* the exact card it came from.

    An LLM-proposed dish name is never mapped back to a card by title -- only a selection
    from the saved cards carries ``recipe_id``.  That keeps a note bound to one card from
    leaking onto a similarly named dish.
    """

    def _is_disliked(text: str) -> bool:
        folded = text.casefold()
        return any(d.casefold() in folded for d in dislikes if d)

    if isinstance(llm_meals, Mapping) and isinstance(llm_meals.get(slot_key), Mapping):
        entry = llm_meals[slot_key]
        dish = str(entry.get("dish_cn") or "").strip()[:MAX_ITEM_CHARS]
        flavor = str(entry.get("flavor_note_cn") or "顺口家常").strip()[:MAX_NOTE_CHARS]
        if dish and not _is_disliked(dish):
            return dish, flavor, None, "llm_plan"

    index = _day_index(now_dt)
    if recipe_cards and slot_key in ("lunch", "dinner"):
        safe_cards = [dict(card) for card in recipe_cards
                      if str(card.get("title") or "").strip()
                      and not _is_disliked(str(card.get("title") or ""))]
        if safe_cards:
            offset = 1 if slot_key == "dinner" else 0
            card = safe_cards[(index + offset) % len(safe_cards)]
            return str(card["title"]), "自己常做的家常味", card, "saved_recipe"

    pool = _VEG_BREAKFASTS if slot_key == "breakfast" else (_VEG_LUNCHES if slot_key == "lunch" else _VEG_DINNERS)
    safe_pool = [(d, f) for d, f in pool if not _is_disliked(d)] or list(pool)
    offset = 1 if slot_key == "dinner" else 0
    dish, flavor = safe_pool[(index + offset) % len(safe_pool)]
    return dish, flavor, None, "built_in_pool"


def _slot_of_label(label_cn: str) -> str:
    return _MEAL_LABEL_TO_SLOT.get(" ".join(str(label_cn or "").split()), "")


def _slot_by_bio(now_min: int, bio: Mapping[str, Any]) -> str:
    for sk, _lbl, ms, me in bio.get("meal_slots") or ():
        if _in_arc(now_min, ms, me):
            return sk
    if now_min < 11 * 60:
        return "breakfast"
    if now_min < 17 * 60:
        return "lunch"
    return "dinner"


def _active_dish(
    active: Mapping[str, Any],
    now_dt: datetime,
    *,
    bio: Mapping[str, Any],
    llm_meals: Optional[Mapping[str, Any]],
    recipes_pool: tuple[str, ...],
    dislikes: tuple[str, ...],
    recipe_cards: Sequence[Mapping[str, Any]] = (),
) -> tuple[str, str, Optional[dict[str, Any]], str]:
    if str(active.get("dish_cn") or "").strip():
        # An explicit activity names its own dish; it carries no saved-card identity.
        return (str(active["dish_cn"]).strip()[:24],
                str(active.get("flavor_note_cn") or "顺口暖胃"), None, "active_override")
    kind = str(active.get("kind") or "")
    prim = str(active.get("primitive") or "")
    if kind == "cooking_prep" or prim == "meal_prep":
        if recipe_cards:
            return _choose_dish_with_card(
                "dinner", now_dt, llm_meals=llm_meals, recipe_cards=recipe_cards,
                dislikes=dislikes,
            )
        dish, flavor = _pick_dish_for_slot(
            "dinner", now_dt, llm_meals=llm_meals, recipes_pool=recipes_pool, dislikes=dislikes
        )
        return dish, flavor, None, "built_in_pool"
    if kind != "eating" and prim != "eating":
        return "", "", None, ""
    now_min = now_dt.hour * 60 + now_dt.minute
    slot_key = _slot_of_label(str(active.get("label_cn") or "")) or _slot_by_bio(now_min, bio)
    if recipe_cards:
        return _choose_dish_with_card(
            slot_key, now_dt, llm_meals=llm_meals, recipe_cards=recipe_cards,
            dislikes=dislikes,
        )
    dish, flavor = _pick_dish_for_slot(
        slot_key, now_dt, llm_meals=llm_meals, recipes_pool=recipes_pool, dislikes=dislikes
    )
    return dish, flavor, None, "built_in_pool"


# ---------------------------------------------------------------------------------------------
# Deterministic zero-write enrichment (food accent / weather / outfit / meals / journal)
# ---------------------------------------------------------------------------------------------


def _find_food_flavor(node: Any) -> Optional[dict[str, str]]:
    queue: list[Any] = [node]
    while queue:
        current = queue.pop(0)
        if isinstance(current, Mapping):
            stock = current.get("stock_remaining")
            if isinstance(stock, int) and not isinstance(stock, bool) and stock <= 0:
                continue
            note = (
                current.get("aroma_cn")
                or current.get("taste_note_cn")
                or current.get("flavor_note_cn")
            )
            if isinstance(note, str) and note.strip():
                item = (
                    current.get("item_name_cn")
                    or current.get("name_cn")
                    or current.get("title_cn")
                    or current.get("name")
                    or ""
                )
                return {
                    "item_cn": str(item).strip()[:MAX_ITEM_CHARS],
                    "flavor_note_cn": str(note).strip()[:MAX_NOTE_CHARS],
                }
            for key, value in current.items():
                if key in ("operations", "rejected_candidates"):
                    continue
                queue.append(value)
        elif isinstance(current, (list, tuple)):
            queue.extend(current)
    return None


def _scan_world_food_accent(day_root: Optional[Path]) -> Optional[dict[str, str]]:
    if day_root is None:
        return None
    world_dir = Path(day_root) / "world"
    try:
        if world_dir.is_symlink() or not world_dir.is_dir():
            return None
        candidates = sorted(p for p in world_dir.glob("*.json") if _is_regular_file(p))
    except OSError:
        return None
    for path in candidates[:16]:
        if not any(keyword in path.name.lower() for keyword in _WORLD_FOOD_KEYWORDS):
            continue
        if path.name == "dynamic_content_catalog.json":
            try:
                from components.world.scripts import world_content_catalog as _wcc
            except ImportError:
                _wcc = None  # type: ignore[assignment]
            if _wcc is not None:
                snap = _wcc.read_dynamic_catalog_zero_write(day_root, include_out_of_stock=False)
                if snap.get("barrier_fail_closed"):
                    continue
                found = _find_food_flavor(snap.get("items") or [])
                if found is not None:
                    return found
                continue
        doc = _read_json_readonly(path)
        if doc is None:
            continue
        found = _find_food_flavor(doc)
        if found is not None:
            return found
    return None


def _read_instance_weather(day_root: Optional[Path]) -> Optional[dict[str, Any]]:
    if day_root is None:
        return None
    base = Path(day_root)
    for directory in (base / "world", base / "one-day" / "world-home"):
        try:
            if not directory.is_dir():
                continue
            candidates = sorted(p for p in directory.glob("*.json") if _is_regular_file(p))
        except OSError:
            continue
        for path in candidates[:16]:
            doc = _read_json_readonly(path)
            if doc is None:
                continue
            has_w = any(k in doc for k in ("weather_cn", "weather", "season_cn", "season"))
            has_s = any(
                k in doc
                for k in ("temperature", "temperature_band_cn", "temp_band", "outfit_cn", "umbrella_needed")
            )
            hint = any(kw in path.name.lower() for kw in _WORLD_WEATHER_KEYWORDS)
            if has_w and (has_s or hint):
                return doc
    return None


def _seasonal_weather(month: int) -> dict[str, Any]:
    if month in (3, 4, 5):
        return {
            "weather_cn": "和暖多云",
            "temperature_band_cn": "12-20 度 温和",
            "outfit_cn": "薄针织开衫配长裤",
            "carry_items_cn": ["钥匙", "水杯"],
            "umbrella_needed": False,
        }
    if month in (6, 7, 8):
        return {
            "weather_cn": "炎热晴朗",
            "temperature_band_cn": "26-34 度 炎热",
            "outfit_cn": "短袖衬衫配轻薄长裤",
            "carry_items_cn": ["钥匙", "水杯"],
            "umbrella_needed": False,
        }
    if month in (9, 10, 11):
        return {
            "weather_cn": "微凉晴朗",
            "temperature_band_cn": "8-15 度 微凉",
            "outfit_cn": "米色针织开衫配长裤",
            "carry_items_cn": ["钥匙", "保温杯"],
            "umbrella_needed": False,
        }
    return {
        "weather_cn": "清冷干爽",
        "temperature_band_cn": "2-9 度 清冷",
        "outfit_cn": "厚呢大衣配围巾",
        "carry_items_cn": ["钥匙", "保温杯", "围巾"],
        "umbrella_needed": False,
    }


def _clean_carry_items(value: Any) -> list[str]:
    if not isinstance(value, (list, tuple)):
        return []
    items: list[str] = []
    for raw in value:
        if isinstance(raw, str):
            cleaned = " ".join(_strip_so(raw.replace("\r", " ").replace("\n", " ")).split())
            if cleaned and cleaned not in items:
                items.append(cleaned[:MAX_ITEM_CHARS])
    return items[:6]


def _build_weather_outfit(
    day_root: Optional[Path],
    now_dt: datetime,
    *,
    accessories: list[str],
    llm_carry_hint: str = "",
) -> dict[str, Any]:
    seasonal = _seasonal_weather(int(now_dt.month))
    doc = _read_instance_weather(day_root)

    if doc is None or not str(
        doc.get("weather_cn") or doc.get("weather") or doc.get("season_cn") or doc.get("season") or ""
    ).strip():
        out = dict(seasonal, source="default_seasonal")
        carry = list(seasonal["carry_items_cn"])
    else:
        weather_cn = str(
            doc.get("weather_cn") or doc.get("weather") or doc.get("season_cn") or doc.get("season") or ""
        ).strip()
        band_cn = str(
            doc.get("temperature_band_cn") or doc.get("temp_band") or doc.get("temperature") or ""
        ).strip() or seasonal["temperature_band_cn"]
        outfit_cn = str(doc.get("outfit_cn") or "").strip() or seasonal["outfit_cn"]
        carry = _clean_carry_items(doc.get("carry_items_cn")) or list(seasonal["carry_items_cn"])
        umbrella = bool(doc.get("umbrella_needed")) or bool(doc.get("rainy")) or ("雨" in weather_cn)
        if umbrella and _UMBRELLA_ITEM_CN not in carry:
            carry.append(_UMBRELLA_ITEM_CN)
        out = {
            "weather_cn": weather_cn[:40],
            "temperature_band_cn": band_cn[:40],
            "outfit_cn": outfit_cn[:60],
            "carry_items_cn": carry,
            "umbrella_needed": umbrella,
            "source": "instance_weather",
        }

    for extra_item in list(accessories) + ([llm_carry_hint] if llm_carry_hint else []):
        cleaned = _strip_so(str(extra_item)).strip()[:MAX_ITEM_CHARS]
        if cleaned and cleaned not in carry and len(carry) < 6:
            carry.append(cleaned)
    out["carry_items_cn"] = carry
    # 天气只给「宜穿 / 可带」的建议；真正穿了什么、手边有什么由
    # somatic 外衣 owner 与真实携带凭据各自负责。这里显式标清楚，
    # 免得下游把天气建议读成已经穿上或已经带上。
    out["outfit_basis"] = "weather_suggestion"
    out["carry_items_basis"] = "suggested_carry"
    out["umbrella_basis"] = "weather_reminder"
    out["advisory_only"] = True
    out["wearing_claim"] = False
    out["carry_claim"] = False
    return out


def _today_meals(
    state: Mapping[str, Any],
    now_dt: datetime,
    *,
    bio: Mapping[str, Any],
    active: Mapping[str, Any],
    day_root: Optional[Path],
    llm_meals: Optional[Mapping[str, Any]],
    recipes_pool: tuple[str, ...],
    dislikes: tuple[str, ...],
    recipe_cards: Sequence[Mapping[str, Any]] = (),
) -> list[dict[str, Any]]:
    now_min = now_dt.hour * 60 + now_dt.minute
    local_date = now_dt.date().isoformat()
    active_slot = ""
    if str(active.get("primitive") or "") == "eating" or str(active.get("kind") or "") == "eating":
        active_slot = _slot_of_label(str(active.get("label_cn") or "")) or _slot_by_bio(now_min, bio)

    meals: list[dict[str, Any]] = []
    for slot_key, label_cn, start, end in bio.get("meal_slots") or ():
        if recipe_cards:
            dish_cn, flavor_cn, card, recipe_source = _choose_dish_with_card(
                slot_key, now_dt, llm_meals=llm_meals, recipe_cards=recipe_cards,
                dislikes=dislikes,
            )
        else:
            dish_cn, flavor_cn = _pick_dish_for_slot(
                slot_key, now_dt, llm_meals=llm_meals, recipes_pool=recipes_pool, dislikes=dislikes
            )
            card, recipe_source = None, "built_in_pool"
        if active_slot == slot_key:
            status = "active"
        elif _in_arc(now_min, start, end):
            status = "active"
        elif end > start and now_min >= end:
            status = "done"
        elif end < start and not _in_arc(now_min, bio["sleep_start"], start):
            status = "done" if bio["night_shift_sleep"] and (now_min >= end and now_min < bio["sleep_start"]) else "upcoming"
        else:
            status = "upcoming"
        adjustment = card.get("adjustment") if isinstance(card, Mapping) else None
        meals.append(
            {
                "slot": slot_key,
                "label_cn": label_cn,
                "dish_cn": dish_cn,
                "flavor_note_cn": flavor_cn,
                "status": status,
                "time_hm": _minutes_to_hm(start),
                "recipe_id": str(card.get("recipe_id")) if isinstance(card, Mapping) else None,
                "recipe_source": recipe_source,
                "next_time_adjustment": adjustment,
                "adjustment_is_guidance": True,
            }
        )

    treats = state.get("treats")
    recent_treats = [
        treat
        for treat in (treats if isinstance(treats, list) else [])
        if isinstance(treat, Mapping) and str(treat.get("recorded_at") or "").startswith(local_date)
    ][-3:]
    for treat in recent_treats:
        item_cn = str(treat.get("item_name_cn") or "").strip()[:MAX_ITEM_CHARS]
        meals.append(
            {
                "slot": "treat",
                "label_cn": "点心",
                "dish_cn": item_cn,
                "flavor_note_cn": str(treat.get("note_cn") or "").strip()[:MAX_NOTE_CHARS],
                "status": "done",
                "time_hm": str(treat.get("recorded_at") or "")[11:16] or now_dt.strftime("%H:%M"),
            }
        )

    accent = _scan_world_food_accent(day_root)
    if accent is not None:
        meals.append(
            {
                "slot": "treat",
                "label_cn": "街角小食",
                "dish_cn": accent.get("item_cn", ""),
                "flavor_note_cn": accent.get("flavor_note_cn", ""),
                "status": "upcoming",
                "time_hm": "15:30",
            }
        )
    return meals


def _build_recipe_prep_block(
    *,
    active: Mapping[str, Any],
    dish_cn: str,
    card: Optional[Mapping[str, Any]],
    source: str,
) -> dict[str, Any]:
    """One read-only surface: what she is preparing now and the note tied to *that* card.

    A note appears only while a real preparation/eating phase selects the exact card it was
    bound to.  It is guidance: nothing is debited from the pantry, nothing is claimed cooked
    or tasted, and another card (even a similarly named one) never receives it.
    """

    primitive = str(active.get("primitive") or "")
    kind = str(active.get("kind") or "")
    preparing = primitive in ("meal_prep", "eating") or kind in ("cooking_prep", "eating")
    adjustment = card.get("adjustment") if isinstance(card, Mapping) else None
    if not preparing:
        reason_code = "NOT_PREPARING"
    elif not isinstance(card, Mapping):
        reason_code = "NO_BOUND_RECIPE"
    elif not isinstance(adjustment, Mapping):
        reason_code = "NO_ADJUSTMENT"
    else:
        reason_code = None
    return {
        "schema": "life.v09.recipe_prep.v1",
        "read_only": True,
        "preparing": bool(preparing),
        "primitive": primitive or None,
        "dish_cn": dish_cn or None,
        "recipe_id": str(card.get("recipe_id")) if isinstance(card, Mapping) else None,
        "source": source or None,
        "next_time_adjustment": adjustment if (preparing and isinstance(adjustment, Mapping))
        else None,
        "reason_code": reason_code,
        "applies_only_to_bound_recipe": True,
        "ingredients_debited": False,
        "cooked_claimed": False,
        "tasted_claimed": False,
        "auto_generated": False,
        "cooking_count_is_not_preference": True,
        "note": "只在本人下一次真正准备/做这份被绑定的菜谱时带出本人写下的上次调整；"
                "调整只是提示，不扣食材、不代替真实下厨、不声称做过或尝过。",
    }


def _build_daily_journal(state: Mapping[str, Any], now_dt: datetime) -> list[dict[str, str]]:
    local_date = now_dt.date().isoformat()
    entries = [dict(row) for row in _journal_receipts(state, local_date)]

    for treat in (state.get("treats") or []):
        if not isinstance(treat, Mapping):
            continue
        recorded_at = str(treat.get("recorded_at") or "")
        if not recorded_at.startswith(local_date):
            continue
        item_cn = str(treat.get("item_name_cn") or "").strip()
        note_cn = str(treat.get("note_cn") or "").strip()
        entries.append(
            {
                "time_hm": recorded_at[11:16] or now_dt.strftime("%H:%M"),
                "receipt_ref": f"treat:{recorded_at}:{item_cn}:{note_cn}",
                "kind": "treat",
                "primitive": "eating",
                "title_cn": "收到点心",
                "detail_cn": item_cn + (f"，{note_cn}" if note_cn else ""),
            }
        )

    for note in (state.get("partner_notes") or []):
        if not isinstance(note, Mapping):
            continue
        recorded_at = str(note.get("recorded_at") or "")
        if not recorded_at.startswith(local_date):
            continue
        nk = str(note.get("kind") or "note")
        time_hm = recorded_at[11:16]
        entries.append(
            {
                "time_hm": time_hm,
                "receipt_ref": f"note:{nk}:{recorded_at}:{note.get('note_cn', '')}",
                "kind": nk,
                "primitive": "free_home",
                "title_cn": _JOURNAL_TITLES.get(nk, "留言"),
                "detail_cn": str(note.get("note_cn") or "").strip(),
            }
        )

    by_receipt = {}
    for entry in entries:
        by_receipt.setdefault(entry["receipt_ref"], entry)
    return sorted(by_receipt.values(), key=lambda row: str(row.get("time_hm") or ""))[-20:]


_RHYTHM_STUDY_KINDS: frozenset[str] = frozenset({"studying", "library_study"})
_RHYTHM_MEAL_KINDS: frozenset[str] = frozenset({"eating", "meal"})


def _journal_receipts(state: Mapping[str, Any], date: str) -> list[Mapping[str, Any]]:
    rows = (state.get("journal_history") or {}).get(date, [])
    return [
        row for row in rows if isinstance(row, Mapping)
        and str(row.get("receipt_ref") or "").startswith(("activity_finish:", "note:", "treat:"))
    ]


def _journal_activity_titles(state: Mapping[str, Any], date: str) -> list[str]:
    return [
        str(row["title_cn"]) for row in _journal_receipts(state, date)
        if row.get("kind") == "activity_finish" and row.get("title_cn")
    ]


def _summarize_previous_day(state: Mapping[str, Any], previous_date: str) -> str:
    entries = _journal_receipts(state, previous_date)
    titles = [str(row["title_cn"]) for row in entries if row.get("title_cn")]
    return f"{previous_date}：" + "、".join(titles[-3:]) if titles else ""


def _is_next_calendar_day(prev_date: str, cur_date: str) -> bool:
    if not (_DATE_RE.match(prev_date) and _DATE_RE.match(cur_date)):
        return False
    try:
        d_prev = datetime.strptime(prev_date, "%Y-%m-%d").date()
        d_cur = datetime.strptime(cur_date, "%Y-%m-%d").date()
    except ValueError:
        return False
    return (d_cur - d_prev).days == 1


def _is_partner_note_active_for_date(note: Mapping[str, Any], local_date: str) -> bool:
    active_date = str(note.get("active_date") or "").strip()
    if active_date:
        return active_date == local_date
    recorded_at = str(note.get("recorded_at") or "")
    if recorded_at.startswith(local_date):
        return True
    if not bool(note.get("carried_over")) and "明天" in str(note.get("note_cn") or ""):
        rec_date = recorded_at[:10]
        if _is_next_calendar_day(rec_date, local_date):
            return True
    return False


def _maybe_rollover_journal(state: dict[str, Any], now_dt: datetime) -> bool:
    counters = state.get("day_counters")
    if not isinstance(counters, Mapping):
        return False
    prev_date = str(counters.get("local_date") or "")
    today = now_dt.date().isoformat()
    if not prev_date or prev_date == today:
        return False
    state["yesterday_journal_summary"] = (
        _summarize_previous_day(state, prev_date) if _is_next_calendar_day(prev_date, today) else ""
    )
    is_adjacent_tomorrow = _is_next_calendar_day(prev_date, today)
    raw_notes = state.get("partner_notes")
    if isinstance(raw_notes, list):
        for note in raw_notes:
            if not isinstance(note, dict):
                continue
            if bool(note.get("carried_over")):
                continue
            rec_at = str(note.get("recorded_at") or "")
            if rec_at.startswith(prev_date) and "明天" in str(note.get("note_cn") or ""):
                note["carried_over"] = True
                note["carried_from_date"] = prev_date
                if is_adjacent_tomorrow:
                    note["active_date"] = today

    if str(state.get("workbench_touched_date") or "") != today:
        state["workbench_touched_date"] = ""
        state["touched_refs"] = []
    return True


def _record_journal_history(state: dict[str, Any], projection: Mapping[str, Any], now_dt: datetime) -> None:
    history = state.get("journal_history")
    if not isinstance(history, dict):
        history = {}
        state["journal_history"] = history
    local_date = str(projection.get("local_date") or now_dt.date().isoformat())
    entries = projection.get("daily_journal")
    verified = _journal_receipts(state, local_date)
    legacy = [row for row in history.get(local_date, []) if isinstance(row, Mapping) and row not in verified]
    history[local_date] = legacy + (copy.deepcopy(entries) if isinstance(entries, list) else [])
    for stale in sorted(history)[:-7]:
        history.pop(stale, None)


def _overlaps_intervals(s_min: int, e_min: int, busy_ranges: list[tuple[int, int]]) -> bool:
    for as0, ae0 in _flatten_day_intervals([(s_min, e_min)]):
        for bs0, be0 in busy_ranges:
            if as0 < be0 and bs0 < ae0:
                return True
    return False


def _build_timeline(
    now_dt: datetime,
    *,
    weekday: int,
    rhythm: Mapping[str, str],
    bio: Mapping[str, Any],
    segments: list[tuple[int, int, dict[str, Any]]],
    active_kind: str,
    active_started_hm: str,
) -> list[dict[str, Any]]:
    now_min = now_dt.hour * 60 + now_dt.minute
    wake = bio["wake"]
    sleep_start = bio["sleep_start"]
    tomorrow_wake = bio["tomorrow_wake"]
    busy_ranges = [(s, e) for s, e, _ in segments]

    raw: list[dict[str, Any]] = []
    for s_m, e_m, blk in segments:
        prim = str(blk.get("primitive") or "engaged_away")
        raw.append(
            {
                "primitive": prim,
                "kind": str(blk.get("kind") or prim),
                "title_cn": str(blk.get("title_cn") or blk.get("title") or "安排"),
                "label_cn": str(blk.get("label_cn") or blk.get("title") or "安排"),
                "detail_cn": str(blk.get("detail_cn") or ""),
                "start_hm": _minutes_to_hm(s_m),
                "end_hm": _minutes_to_hm(e_m),
                "location_cn": str(blk.get("location_cn") or "外面"),
                "course_title": blk.get("course_title"),
                "away_from_home": bool(blk.get("away_from_home")),
                "source": str(blk.get("source") or "custom_schedule"),
            }
        )

    def _add_bio_if_free(item: dict[str, Any], s_m: int, e_m: int) -> None:
        if not _overlaps_intervals(s_m, e_m, busy_ranges):
            raw.append(item)

    ww_s, ww_e = bio["wash_wake"]
    _add_bio_if_free(
        {
            "primitive": "washing",
            "kind": "morning_wash",
            "title_cn": "醒后洗漱" if bio["night_shift_sleep"] else "晨间洗漱",
            "label_cn": "醒后洗漱" if bio["night_shift_sleep"] else "晨间洗漱",
            "start_hm": _minutes_to_hm(ww_s),
            "end_hm": _minutes_to_hm(ww_e),
            "location_cn": "洗手间",
            "away_from_home": False,
            "source": "rhythm",
        },
        ww_s,
        ww_e,
    )

    for _sk, m_lbl, ms, me in bio["meal_slots"]:
        _add_bio_if_free(
            {
                "primitive": "eating",
                "kind": "eating",
                "title_cn": m_lbl,
                "label_cn": m_lbl,
                "start_hm": _minutes_to_hm(ms),
                "end_hm": _minutes_to_hm(me),
                "location_cn": "餐厨",
                "away_from_home": False,
                "source": "rhythm",
            },
            ms,
            me,
        )

    ps, pe = bio["prep_window"]
    _add_bio_if_free(
        {
            "primitive": "meal_prep",
            "kind": "cooking_prep",
            "title_cn": "准备餐食",
            "label_cn": "准备餐食",
            "start_hm": _minutes_to_hm(ps),
            "end_hm": _minutes_to_hm(pe),
            "location_cn": "厨房",
            "away_from_home": False,
            "source": "rhythm",
        },
        ps,
        pe,
    )

    sh_s, sh_e = bio["shower_window"]
    _add_bio_if_free(
        {
            "primitive": "washing",
            "kind": "evening_shower",
            "title_cn": "洗热水澡",
            "label_cn": "洗热水澡",
            "start_hm": _minutes_to_hm(sh_s),
            "end_hm": _minutes_to_hm(sh_e),
            "location_cn": "洗手间",
            "away_from_home": False,
            "source": "rhythm",
        },
        sh_s,
        sh_e,
    )

    ew_s, ew_e = bio["evening_wash_window"]
    if ew_s != ew_e:
        _add_bio_if_free(
            {
                "primitive": "washing",
                "kind": "evening_wash",
                "title_cn": "睡前洗漱",
                "label_cn": "睡前洗漱",
                "start_hm": _minutes_to_hm(ew_s),
                "end_hm": _minutes_to_hm(ew_e),
                "location_cn": "洗手间",
                "away_from_home": False,
                "source": "rhythm",
            },
            ew_s,
            ew_e,
        )

    sleep_end = wake if sleep_start < wake else tomorrow_wake
    raw.append(
        {
            "primitive": "sleeping",
            "kind": "sleeping",
            "title_cn": "白天补觉" if bio["night_shift_sleep"] else "睡觉",
            "label_cn": "白天补觉" if bio["night_shift_sleep"] else "睡觉",
            "start_hm": _minutes_to_hm(sleep_start),
            "end_hm": _minutes_to_hm(sleep_end),
            "location_cn": "卧室",
            "away_from_home": False,
            "source": "rhythm",
        }
    )

    raw.sort(key=lambda item: _hm_to_minutes(str(item["start_hm"])))
    timeline: list[dict[str, Any]] = []
    for slot in raw:
        s_m = _hm_to_minutes(str(slot["start_hm"]))
        e_m = _hm_to_minutes(str(slot["end_hm"]))
        if slot["kind"] == active_kind and str(slot["start_hm"]) == active_started_hm:
            status = "active"
        elif e_m > s_m:
            if e_m <= now_min:
                status = "done"
            elif s_m <= now_min < e_m:
                status = "active"
            else:
                status = "upcoming"
        else:
            status = "active" if (now_min >= s_m or now_min < e_m) else "upcoming"
        entry = dict(slot)
        entry["status"] = status
        timeline.append(entry)
    return timeline


def _next_activity(
    now_dt: datetime,
    *,
    timeline: list[Mapping[str, Any]],
    weekday: int,
    rhythm: Mapping[str, str],
) -> dict[str, Any]:
    now_min = now_dt.hour * 60 + now_dt.minute
    for slot in timeline:
        if str(slot.get("status") or "") != "upcoming":
            continue
        start_min = _hm_to_minutes(str(slot.get("start_hm") or "00:00"))
        if start_min <= now_min:
            continue
        kind = str(slot.get("kind") or "")
        return {
            "primitive": str(slot.get("primitive") or _kind_to_primitive(kind, bool(slot.get("away_from_home")))),
            "kind": kind,
            "title_cn": str(slot.get("title_cn") or slot.get("label_cn") or ""),
            "label_cn": str(slot.get("label_cn") or ""),
            "location_cn": str(slot.get("location_cn") or ""),
            "start_hm": str(slot.get("start_hm") or ""),
            "end_hm": str(slot.get("end_hm") or ""),
            "minutes_until": max(1, start_min - now_min),
            "course_title": slot.get("course_title"),
            "away_from_home": bool(slot.get("away_from_home")),
            "is_tomorrow": False,
        }

    today_wake = _wake_min(weekday, rhythm)
    sleep_start = _hm_to_minutes(rhythm["sleep_hm"])
    tomorrow_wake = _wake_min((int(weekday) % 7) + 1, rhythm)
    active_kind = ""
    for slot in timeline:
        if str(slot.get("status") or "") == "active":
            active_kind = str(slot.get("kind") or "")
            break

    if active_kind == "sleeping" and now_min < today_wake:
        wake_min = today_wake
        is_tomorrow = False
        minutes_until = today_wake - now_min
    elif sleep_start < tomorrow_wake and now_min >= today_wake and now_min >= sleep_start:
        return {
            "primitive": "sleeping",
            "kind": "sleeping",
            "title_cn": "睡觉",
            "label_cn": "睡觉",
            "location_cn": "卧室",
            "start_hm": _minutes_to_hm(sleep_start),
            "end_hm": _minutes_to_hm(tomorrow_wake),
            "minutes_until": max(1, (24 * 60 - now_min) + sleep_start),
            "course_title": None,
            "away_from_home": False,
            "is_tomorrow": True,
        }
    else:
        wake_min = tomorrow_wake
        is_tomorrow = True
        minutes_until = (24 * 60 - now_min) + wake_min

    return {
        "primitive": "washing",
        "kind": "morning_wash",
        "title_cn": "醒后洗漱",
        "label_cn": "醒后洗漱",
        "location_cn": "洗手间",
        "start_hm": _minutes_to_hm(wake_min),
        "end_hm": _minutes_to_hm(wake_min + 25),
        "minutes_until": max(1, int(minutes_until)),
        "course_title": None,
        "away_from_home": False,
        "is_tomorrow": is_tomorrow,
    }


def _build_rhythm_habits(
    state: Mapping[str, Any],
    now_dt: datetime,
    *,
    state_exists: bool,
) -> dict[str, Any]:
    empty = {
        "recorded_days": 0,
        "study_streak_days": 0,
        "active_streak_days": 0,
        "late_sleeper": False,
        "favorite_treat_cn": "",
        "meals_regular_cn": "",
    }
    if not state_exists:
        return empty

    history = state.get("journal_history")
    if not isinstance(history, Mapping):
        history = {}

    def _entries_for(day_iso: str) -> list[Mapping[str, Any]]:
        return _journal_receipts(state, day_iso)

    def _has_active_focus(day_iso: str) -> bool:
        for e in _entries_for(day_iso):
            if str(e.get("kind") or "") in _RHYTHM_STUDY_KINDS or str(e.get("primitive") or "") in (
                "engaged_away",
                "focused_home",
            ):
                return True
        return False

    history_dates = sorted(str(k) for k in history if _entries_for(str(k)))[-7:]
    recorded_days = len(history_dates)
    today = now_dt.date()
    today_iso = today.isoformat()
    start_offset = 0 if _has_active_focus(today_iso) else 1
    streak = 0
    for offset in range(start_offset, start_offset + 7):
        if not _has_active_focus((today - timedelta(days=offset)).isoformat()):
            break
        streak += 1

    meals_regular_cn = ""
    now_min = now_dt.hour * 60 + now_dt.minute
    today_meals_done = sum(1 for e in _entries_for(today_iso) if str(e.get("kind") or "") in _RHYTHM_MEAL_KINDS)
    meal_days = list(history_dates)
    if today_iso in meal_days and now_min < 18 * 60 + 50 and today_meals_done < 3 and len(meal_days) >= 3:
        meal_days = [d for d in meal_days if d != today_iso]
    if len(meal_days) >= 2:
        total_meals = sum(
            1 for d in meal_days for e in _entries_for(d) if str(e.get("kind") or "") in _RHYTHM_MEAL_KINDS
        )
        if (total_meals / float(len(meal_days))) >= 2.5:
            meals_regular_cn = "三餐规律"

    rhythm = state.get("sleep_rhythm")
    sleep_hm = rhythm.get("sleep_hm") if isinstance(rhythm, Mapping) else None
    if not isinstance(sleep_hm, str) or not _HM_RE.match(sleep_hm):
        sleep_hm = DEFAULT_SLEEP_RHYTHM["sleep_hm"]
    sleep_min = _hm_to_minutes(sleep_hm)
    late_sleeper = (23 * 60 + 30 <= sleep_min) or (sleep_min < 5 * 60)

    favorite_treat_cn = ""
    treat_counts: dict[str, int] = {}
    treat_last_idx: dict[str, int] = {}
    for idx, t in enumerate(state.get("treats") or []):
        if not isinstance(t, Mapping):
            continue
        name = str(t.get("item_name_cn") or "").strip()
        if not name:
            continue
        treat_counts[name] = treat_counts.get(name, 0) + 1
        treat_last_idx[name] = idx
    if treat_counts:
        top_name, top_cnt = max(
            treat_counts.items(), key=lambda it: (it[1], treat_last_idx.get(it[0], -1), it[0])
        )
        if top_cnt >= 2:
            favorite_treat_cn = top_name

    return {
        "recorded_days": int(recorded_days),
        "study_streak_days": int(min(streak, 7)),
        "active_streak_days": int(min(streak, 7)),
        "late_sleeper": bool(late_sleeper),
        "favorite_treat_cn": favorite_treat_cn,
        "meals_regular_cn": meals_regular_cn,
    }


def _fullness(meals_today: int, treats_today: int, active_kind: str) -> tuple[str, str]:
    if active_kind == "eating":
        return "eating", "正在吃"
    effective = min(3, meals_today + (1 if treats_today > 0 else 0))
    if effective <= 0:
        return "hungry", "有点饿"
    if effective == 1:
        return "light", "半饱"
    if effective == 2:
        return "comfortable", "饱腹适中"
    return "full", "很饱"


def _sleepiness(active_kind: str, now_min: int, wake_min: int, sleep_min: int) -> tuple[str, str]:
    if active_kind in ("sleeping", "afternoon_nap"):
        return "asleep", "熟睡"
    since_wake = (now_min - wake_min) % 1440
    until_sleep = (sleep_min - now_min) % 1440
    if active_kind in ("morning_wash",) or since_wake <= 40:
        return "fresh", "刚醒"
    if active_kind == "evening_wash" or until_sleep <= 90 or until_sleep == 1440:
        return "sleepy", "困了"
    return "awake", "清醒"


_NOTE_EXTRA_KEYS = ("remind_umbrella", "tuck_blanket", "duration_minutes", "carried_over", "carried_from_date")


def _note_extra_fields(entry: Mapping[str, Any]) -> dict[str, Any]:
    extra = entry.get("extra") if isinstance(entry.get("extra"), Mapping) else {}
    lifted: dict[str, Any] = {}
    for key in _NOTE_EXTRA_KEYS:
        if key in entry:
            lifted[key] = entry[key]
        elif key in extra:
            lifted[key] = extra[key]
    return lifted


def _recent_partner_notes(state: Mapping[str, Any], local_date: str) -> list[dict[str, Any]]:
    notes: list[dict[str, Any]] = []
    for treat in (state.get("treats") or [])[-MAX_RECENT_NOTES:]:
        if not isinstance(treat, Mapping):
            continue
        recorded_at = str(treat.get("recorded_at") or "")
        if recorded_at and not recorded_at.startswith(local_date):
            continue
        item = {
            "kind": "treat",
            "text_cn": str(treat.get("item_name_cn") or ""),
            "note_cn": str(treat.get("note_cn") or ""),
            "meal_slot": str(treat.get("meal_slot") or ""),
            "recorded_at": recorded_at,
        }
        item.update(_note_extra_fields(treat))
        notes.append(item)
    for note in (state.get("partner_notes") or [])[-MAX_RECENT_NOTES * 2:]:
        if not isinstance(note, Mapping):
            continue
        if not _is_partner_note_active_for_date(note, local_date):
            continue
        recorded_at = str(note.get("recorded_at") or "")
        item = {
            "kind": str(note.get("kind") or "note"),
            "text_cn": str(note.get("note_cn") or ""),
            "note_cn": "",
            "meal_slot": "",
            "recorded_at": recorded_at,
        }
        item.update(_note_extra_fields(note))
        if not recorded_at.startswith(local_date) and "明天" in item["text_cn"]:
            item["carried_over"] = True
            item.setdefault("carried_from_date", recorded_at[:10])
        notes.append(item)
    notes.sort(key=lambda it: it.get("recorded_at") or "")
    return notes[-MAX_RECENT_NOTES:]


_IDLE_MOOD_POOL: tuple[str, ...] = (
    "在屋里自在待着，按自己的节奏慢下来",
    "手边清静下来了，先顺着性子晃一晃",
    "不急着赶什么进度，安安静静待在屋里",
    "给自己留了一小段空白，想干嘛就干嘛",
)


def _deterministic_idle_mood(pack_id: str, persona_core: str, local_date: str) -> str:
    seed = f"{pack_id}|{persona_core}|{local_date}".encode("utf-8")
    digest = hashlib.sha256(seed).digest()
    return _IDLE_MOOD_POOL[digest[0] % len(_IDLE_MOOD_POOL)]


def _find_body_runtime_path(day_root: Path) -> Optional[Path]:
    for cand in (
        day_root / "one-day" / "world-home" / "data" / "body" / "runtime.json",
        day_root / "world-home" / "data" / "body" / "runtime.json",
        day_root / "data" / "body" / "runtime.json",
    ):
        try:
            if cand.is_file() and not cand.is_symlink():
                return cand
        except OSError:
            continue
    return None


def _band_level(val: float) -> str:
    if val >= 0.65:
        return "high"
    if val >= 0.35:
        return "med"
    return "low"


def _read_body_bands_zero_write(day_root: Optional[Path]) -> dict[str, str]:
    if day_root is None:
        return {"fatigue": "low", "hunger": "low", "thirst": "low"}
    rt_path = _find_body_runtime_path(day_root)
    if rt_path is None:
        return {"fatigue": "low", "hunger": "low", "thirst": "low"}
    doc = _read_json_readonly(rt_path)
    if not isinstance(doc, Mapping):
        return {"fatigue": "low", "hunger": "low", "thirst": "low"}
    som = doc.get("somatic") if isinstance(doc.get("somatic"), Mapping) else {}
    ln = doc.get("lived_needs") if isinstance(doc.get("lived_needs"), Mapping) else {}
    levels = ln.get("levels") if isinstance(ln.get("levels"), Mapping) else {}
    try:
        fat = float(som.get("fatigue") or 0.0)
    except (TypeError, ValueError):
        fat = 0.0
    try:
        hun = float(levels.get("hunger") or 0.0)
    except (TypeError, ValueError):
        hun = 0.0
    try:
        thi = float(levels.get("thirst") or 0.0)
    except (TypeError, ValueError):
        thi = 0.0
    return {
        "fatigue": _band_level(fat),
        "hunger": _band_level(hun),
        "thirst": _band_level(thi),
    }


def _read_budget_tight_zero_write(day_root: Optional[Path]) -> bool:
    if day_root is None:
        return False
    eco_path = day_root / "phone" / "v03_ecology.json"
    if not _is_regular_file(eco_path):
        return False
    doc = _read_json_readonly(eco_path)
    if not isinstance(doc, Mapping):
        return False
    eco = doc.get("economy") if isinstance(doc.get("economy"), Mapping) else doc
    if bool(eco.get("wallet_tight")) or str(eco.get("wallet_band") or "").lower() == "tight":
        return True
    bal = eco.get("available_balance_cents")
    floor = eco.get("living_floor_cents")
    if isinstance(bal, int) and isinstance(floor, int):
        return bal <= floor + 800
    try:
        from components.phone import v03_ecology_view as _eco_view
        e_code, e_body = _eco_view.read_v03_ecology_view(day_root, has_subject_capability=True)
        if e_code == 200 and isinstance(e_body, Mapping):
            e_data = e_body.get("data") if isinstance(e_body.get("data"), Mapping) else {}
            e_eco = e_data.get("economy") if isinstance(e_data.get("economy"), Mapping) else {}
            d_bal = e_eco.get("available_balance_cents")
            d_floor = e_eco.get("living_floor_cents")
            if isinstance(d_bal, int) and isinstance(d_floor, int):
                return d_bal <= d_floor + 800
    except Exception:
        pass
    return False


def _read_town_atmosphere_cues_zero_write(
    day_root: Optional[Path],
    now_iso: str,
) -> list[str]:
    if day_root is None:
        return []
    rlf_mod, barrier = _load_forget_barrier_zero_write(day_root)
    if bool(barrier.get("fail_closed")):
        return []
    lt_path = day_root / "world" / "v05_living_town.json"
    if not _is_regular_file(lt_path):
        return []
    town_doc: Optional[Mapping[str, Any]] = None
    snap_loaded = False
    try:
        from components.world.scripts import v05_living_town_engine as _lt_mod
        snap = _lt_mod.read_living_town_snapshot(day_root, now_iso=now_iso)
        if isinstance(snap, Mapping):
            if bool(snap.get("barrier_fail_closed")):
                return []
            town_doc = dict(snap)
            snap_loaded = True
    except Exception:
        town_doc = None
    raw_doc = _read_json_readonly(lt_path)
    if town_doc is None and isinstance(raw_doc, Mapping):
        town_doc = raw_doc
    if not isinstance(town_doc, Mapping):
        return []

    cues: list[str] = []
    def _push(msg: str) -> None:
        clean = _strip_so(" ".join(str(msg or "").split())).strip()[:64]
        if clean and clean not in cues:
            cues.append(clean)

    spec = town_doc.get("rare_spectacle")
    if isinstance(spec, Mapping) and str(spec.get("title_cn") or "").strip():
        if not _is_forget_blocked_safe(rlf_mod, spec, barrier):
            _push(f"今日奇景：{str(spec.get('title_cn')).strip()}")

    pp = town_doc.get("partner_presence")
    if isinstance(pp, Mapping):
        p_st = str(pp.get("status") or "").strip()
        p_loc = str(pp.get("location_name_cn") or pp.get("location_id") or "").strip()
        if p_st in ("walking_together", "in_town") and p_loc:
            _push(f"伴侣在{p_loc}")

    kit = town_doc.get("alley_kitten")
    if isinstance(kit, Mapping) and int(kit.get("feeding_count") or 0) > 0:
        k_name = str(kit.get("nickname") or kit.get("stage_label_cn") or "巷口小猫").strip()
        if not _is_forget_blocked_safe(rlf_mod, kit, barrier):
            _push(f"巷口小猫：{k_name}")

    bookbox = town_doc.get("drifting_bookbox")
    if not snap_loaded and not isinstance(bookbox, list) and isinstance(raw_doc, Mapping):
        bookbox = raw_doc.get("drifting_bookbox")
    if isinstance(bookbox, list):
        for bk in reversed(bookbox):
            if not isinstance(bk, Mapping):
                continue
            if _is_forget_blocked_safe(rlf_mod, bk, barrier):
                continue
            b_title = str(bk.get("book_title") or bk.get("book_title_cn") or bk.get("title_cn") or "").strip()
            note_txt = ""
            for ent in reversed(bk.get("margin_notes") or bk.get("notes") or []):
                if isinstance(ent, Mapping):
                    note_txt = str(ent.get("note_cn") or ent.get("text") or ent.get("note") or "").strip()
                elif isinstance(ent, str):
                    note_txt = ent.strip()
                if note_txt:
                    break
            if b_title and note_txt:
                _push(f"漂流书箱《{b_title[:16]}》：{note_txt[:36]}")
                break

    scent_map = town_doc.get("sound_scent_map")
    if not snap_loaded and not isinstance(scent_map, list) and isinstance(raw_doc, Mapping):
        scent_map = raw_doc.get("sound_scent_map")
    if isinstance(scent_map, list):
        for spot in scent_map[:3]:
            if not isinstance(spot, Mapping):
                continue
            s_name = str(spot.get("name_cn") or "").strip()
            sc = str(spot.get("scent_cn") or "").strip()
            sd = str(spot.get("sound_cn") or "").strip()
            part = "，".join(x for x in (sc, sd) if x)
            if part:
                _push(f"街气：{s_name + '·' if s_name else ''}{part[:40]}")
                break
    # --- neighbor non-coin favors from town doc ---
    try:
        lt_fav_path = day_root / "world" / "v05_living_town.json"
        if _is_regular_file(lt_fav_path):
            lt_fav_doc = _read_json_readonly(lt_fav_path)
            if isinstance(lt_fav_doc, Mapping):
                regs_fav = lt_fav_doc.get("regulars") or lt_fav_doc.get("acquaintances") or {}
                if isinstance(regs_fav, Mapping):
                    for _rf_id, rf_doc in list(regs_fav.items())[:6]:
                        if not isinstance(rf_doc, Mapping):
                            continue
                        if _is_forget_blocked_safe(rlf_mod, _rf_id, barrier) or _is_forget_blocked_safe(rlf_mod, rf_doc, barrier):
                            continue
                        rf_name = _strip_so(str(rf_doc.get("name_cn") or _rf_id)).strip()[:12]
                        rf_favs = rf_doc.get("favor_logs") or rf_doc.get("favors") or []
                        if isinstance(rf_favs, list) and rf_favs:
                            last_fav = rf_favs[-1]
                            fav_txt = ""
                            if isinstance(last_fav, Mapping):
                                fav_txt = _strip_so(str(last_fav.get("note_cn") or last_fav.get("description_cn") or "")).strip()[:36]
                            elif isinstance(last_fav, str):
                                fav_txt = _strip_so(last_fav).strip()[:36]
                            if fav_txt and rf_name:
                                _push(f"街坊{rf_name}：{fav_txt}")
                                if len(cues) >= 6:
                                    break
    except Exception:
        pass
    return cues[:6]


def _read_neighborhood_social_cues_zero_write(day_root: Optional[Path]) -> list[str]:
    if day_root is None:
        return []
    rlf_mod, barrier = _load_forget_barrier_zero_write(day_root)
    if bool(barrier.get("fail_closed")):
        return []
    nb_path = day_root / "world" / "v04_neighborhood_state.json"
    if not _is_regular_file(nb_path):
        return []
    doc = _read_json_readonly(nb_path)
    if not isinstance(doc, Mapping):
        return []

    cues: list[str] = []
    def _push(msg: str) -> None:
        clean = _strip_so(" ".join(str(msg or "").split())).strip()[:64]
        if clean and clean not in cues:
            cues.append(clean)

    pub = doc.get("public_life") if isinstance(doc.get("public_life"), Mapping) else {}
    cafe_raw = pub.get("cafe_resident") if isinstance(pub.get("cafe_resident"), Mapping) else pub.get("cafe_resident_life")
    cafe = cafe_raw if isinstance(cafe_raw, Mapping) else {}
    if cafe:
        coasters = cafe.get("coaster_notes") or []
        if isinstance(coasters, list) and coasters and isinstance(coasters[-1], Mapping):
            c_txt = str(coasters[-1].get("note_cn") or "").strip()
            if c_txt:
                _push(f"街角咖啡馆杯垫留话：{c_txt[:36]}")
        elif str(cafe.get("resident_name") or "").strip():
            _push(f"咖啡馆熟人{str(cafe.get('resident_name')).strip()}在店里")

    bookstore = pub.get("bookstore") if isinstance(pub.get("bookstore"), Mapping) else {}
    shop = bookstore.get("shopkeeper_life") if isinstance(bookstore.get("shopkeeper_life"), Mapping) else {}
    if shop:
        t_cn = str(shop.get("current_task_cn") or "").strip()
        if t_cn:
            _push(f"旧书店店主：{t_cn[:36]}")
        rumors = shop.get("heard_rumors") or []
        if isinstance(rumors, list) and rumors and isinstance(rumors[-1], Mapping):
            r_txt = str(rumors[-1].get("claim_cn") or rumors[-1].get("summary") or "").strip()
            if r_txt:
                _push(f"书店耳闻：{r_txt[:36]}")

    for nb_key in ("public_notices", "bulletin_board", "notices"):
        raw_n = pub.get(nb_key) if isinstance(pub.get(nb_key), list) else doc.get(nb_key)
        if isinstance(raw_n, list) and raw_n:
            last_n = raw_n[-1]
            if isinstance(last_n, Mapping):
                n_txt = str(last_n.get("text_cn") or last_n.get("notice_cn") or last_n.get("title_cn") or "").strip()
                if n_txt:
                    _push(f"街区公告：{n_txt[:36]}")
                    break
    # --- secondhand hearsay from neighborhood (provenance-tagged) ---
    try:
        lt_path_ns = day_root / "world" / "v05_living_town.json"
        if _is_regular_file(lt_path_ns):
            lt_doc_ns = _read_json_readonly(lt_path_ns)
            if isinstance(lt_doc_ns, Mapping):
                hearsay_list = lt_doc_ns.get("hearsay_notes") or lt_doc_ns.get("chalkboard_hearsay") or []
                if isinstance(hearsay_list, list):
                    for hs in hearsay_list[:4]:
                        if not isinstance(hs, Mapping):
                            continue
                        hs_src = str(hs.get("hearsay_source_cn") or hs.get("source_cn") or "街坊").strip()[:12]
                        hs_txt = str(hs.get("text_cn") or hs.get("claim_cn") or "").strip()[:36]
                        if hs_txt:
                            _push(f"听说{hs_src}说：{hs_txt}")
                            if len(cues) >= 4:
                                break
    except Exception:
        pass
    return cues[:4]


def _read_active_inquiries_zero_write(
    day_root: Optional[Path],
    now_iso: str,
) -> list[dict[str, Any]]:
    """Zero-write reader: active bounded inquiries (OPEN/INVESTIGATING), <= 3."""
    if day_root is None:
        return []
    try:
        from components.life.scripts import v02_agency_depth_engine as _v02_inq
        proj = _v02_inq.project_v02_agency_depth(
            day_root, has_subject_capability=True, now_iso=now_iso,
        )
    except Exception:
        return []
    if not isinstance(proj, Mapping):
        return []
    result: list[dict[str, Any]] = []
    for inq in proj.get("inquiries") or []:
        if not isinstance(inq, Mapping):
            continue
        status = str(inq.get("status") or "").upper()
        if status not in ("OPEN", "INVESTIGATING"):
            continue
        result.append({
            "inquiry_id": str(inq.get("inquiry_id") or "")[:64],
            "question": str(inq.get("question") or "")[:120],
            "status": status,
            "evidence_count": len(inq.get("evidence_notes") or []),
            "next_evidence_needed": str(inq.get("next_evidence_needed") or "")[:120],
        })
        if len(result) >= 3:
            break
    return result


def _read_satiation_domains_zero_write(
    day_root: Optional[Path],
    now_iso: str,
) -> list[str]:
    """Zero-write reader: domains currently saturated (score >= 0.70 or saturated), <= 5.

    Long-term SUPPORTED preferences are never touched; only short-term satiation
    score is inspected after 16h half-life decay.
    """
    if day_root is None:
        return []
    try:
        from components.life.scripts import v02_agency_depth_engine as _v02_sat
        proj = _v02_sat.project_v02_agency_depth(
            day_root, has_subject_capability=True, now_iso=now_iso,
        )
    except Exception:
        return []
    if not isinstance(proj, Mapping):
        return []
    result: list[str] = []
    for pref in proj.get("preferences") or []:
        if not isinstance(pref, Mapping):
            continue
        is_sat = bool(pref.get("saturated"))
        raw_score = 0.0
        try:
            raw_score = float(pref.get("satiation_score") or 0.0)
        except (TypeError, ValueError):
            pass
        if not (is_sat or raw_score >= 0.70):
            continue
        domain = str(pref.get("domain") or "").strip()
        if domain and domain not in result:
            result.append(domain)
        if len(result) >= 5:
            break
    return result


def _read_second_order_rules_zero_write(
    day_root: Optional[Path],
    now_iso: str,
) -> list[dict[str, Any]]:
    """Zero-write reader: active second-order gentle rules (trial/endorsed/proposed/active, not released), <= 4."""
    if day_root is None:
        return []
    try:
        from components.life.scripts import v02_agency_depth_engine as _v02_rul
        proj = _v02_rul.project_v02_agency_depth(
            day_root, has_subject_capability=True, now_iso=now_iso,
        )
    except Exception:
        return []
    if not isinstance(proj, Mapping):
        return []
    _ACTIVE = {"trial", "trialing", "endorsed", "proposed", "active"}
    result: list[dict[str, Any]] = []
    for rl in proj.get("second_order_rules") or []:
        if not isinstance(rl, Mapping):
            continue
        status = str(rl.get("status") or "").strip().lower()
        if status not in _ACTIVE:
            continue
        if str(rl.get("released") or "").strip().lower() in ("true", "1", "yes"):
            continue
        if bool(rl.get("released")):
            continue
        result.append({
            "rule_id": str(rl.get("rule_id") or "")[:64],
            "title_cn": str(rl.get("title_cn") or rl.get("rule_title") or "")[:60],
            "trigger_window": str(rl.get("trigger_window") or "")[:60],
            "status": status,
        })
        if len(result) >= 4:
            break
    return result


def _read_dynamic_catalog_cues_zero_write(
    day_root: Optional[Path],
    now_iso: str,
) -> dict[str, Any]:
    empty: dict[str, Any] = {"items": [], "events": [], "closed_venues": []}
    if day_root is None:
        return empty
    items_out: list[dict[str, Any]] = []
    events_out: list[dict[str, Any]] = []
    closed_venues: list[dict[str, Any]] = []
    events_by_id_full: dict[str, Mapping[str, Any]] = {}
    raw_snap_events: list[Mapping[str, Any]] = []
    # --- dynamic catalog items & full event metadata ---
    try:
        from components.world.scripts import world_content_catalog as _wcc_cue
        snap = _wcc_cue.read_dynamic_catalog_zero_write(day_root, include_out_of_stock=False, now_iso=now_iso)
        if snap.get("barrier_fail_closed"):
            return empty
        if isinstance(snap.get("events_by_id"), Mapping):
            for _ek_id, _ev_doc in snap["events_by_id"].items():
                if isinstance(_ev_doc, Mapping):
                    events_by_id_full[str(_ek_id)] = _ev_doc
        for _ev_row in (snap.get("events") or []):
            if isinstance(_ev_row, Mapping):
                raw_snap_events.append(_ev_row)
                _eid_r = str(_ev_row.get("event_id") or "").strip()
                if _eid_r and _eid_r not in events_by_id_full:
                    events_by_id_full[_eid_r] = _ev_row
        for it in (snap.get("items") or []):
            if not isinstance(it, Mapping):
                continue
            if int(it.get("stock_remaining") or it.get("stock") or 0) <= 0:
                continue
            _cat_id_val = str(it.get("item_id") or it.get("catalog_item_id") or "")[:64]
            _cat_name_val = _strip_so(str(it.get("name_cn") or it.get("title_cn") or "")).strip()[:48]
            _raw_ing = it.get("ingredients_cn")
            _ing_clean = (
                [_strip_so(str(x)).strip()[:16] for x in _raw_ing if isinstance(x, str) and x.strip()][:6]
                if isinstance(_raw_ing, Sequence) and not isinstance(_raw_ing, (str, bytes))
                else []
            )
            _raw_swaps = it.get("keeper_swap_item_refs")
            _swap_refs = (
                [str(r).strip()[:64] for r in _raw_swaps if isinstance(r, str) and r.strip()][:4]
                if isinstance(_raw_swaps, Sequence) and not isinstance(_raw_swaps, (str, bytes))
                else []
            )
            items_out.append({
                "item_id": _cat_id_val,
                "catalog_item_id": _cat_id_val,
                "name_cn": _cat_name_val,
                "item_title": _cat_name_val[:32],
                "store_id": str(it.get("store_id") or "")[:48],
                "price_jpy": int(it.get("price_jpy") or it.get("price") or it.get("price_cents") or 0),
                "template_id": str(it.get("template_id") or "")[:64],
                "stock_remaining": int(it.get("stock_remaining") or it.get("stock") or 0),
                "keeper_reserved": bool(it.get("keeper_reserved")),
                "keeper_regular_id": str(it.get("keeper_regular_id") or "")[:48],
                "keeper_swap_item_refs": _swap_refs,
                "aroma_cn": _strip_so(str(it.get("aroma_cn") or "")).strip()[:32],
                "taste_note_cn": _strip_so(str(it.get("taste_note_cn") or it.get("flavor_cn") or "")).strip()[:48],
                "sweetness_cn": _strip_so(str(it.get("sweetness_cn") or "")).strip()[:24],
                "warmth_cn": _strip_so(str(it.get("warmth_cn") or "")).strip()[:24],
                "ingredients_cn": _ing_clean,
                "has_reusable_container": bool(it.get("reusable_container_spec")),
            })
            if len(items_out) >= 6:
                break
    except Exception:
        pass
    # --- dynamic events + early_closing ---
    _today_date = str(now_iso or "")[:10]
    seen_event_ids: set[str] = set()

    def _collect_event_row(ev: Mapping[str, Any]) -> None:
        _eid = str(ev.get("event_id") or "").strip()[:64]
        full_ev = events_by_id_full.get(_eid) if _eid else None
        ek = str(ev.get("event_kind") or ev.get("template_id") or (full_ev.get("template_id") if isinstance(full_ev, Mapping) else "") or "").strip()
        if ek == "early_closing":
            _ev_date = str(ev.get("date_iso") or (full_ev.get("date_iso") if isinstance(full_ev, Mapping) else "") or "")[:10]
            if _ev_date and _today_date and _ev_date != _today_date:
                return
            _cf_hhmm = str(
                ev.get("closed_from_hhmm")
                or (full_ev.get("closed_from_hhmm") if isinstance(full_ev, Mapping) else "")
                or ev.get("start_at")
                or ""
            ).strip()[:5]
            _cf_min = _hm_to_minutes(_cf_hhmm) if _HM_RE.match(_cf_hhmm) else None
            _vid = str(ev.get("venue_id") or (full_ev.get("venue_id") if isinstance(full_ev, Mapping) else "") or "")[:48]
            if not any(c.get("venue_id") == _vid and c.get("closed_from_hhmm") == _cf_hhmm for c in closed_venues):
                closed_venues.append({
                    "venue_id": _vid,
                    "place_id": _vid,
                    "closed_from_hhmm": _cf_hhmm,
                    "close_start_min": _cf_min if _cf_min is not None else 0,
                    "close_end_min": 24 * 60 if _cf_min is not None else 0,
                    "early_closing": True,
                    "reason_notice_cn": _strip_so(str(ev.get("reason_notice_cn") or ev.get("title_cn") or "")).strip()[:48],
                })
            return
        if not _eid or _eid in seen_event_ids or len(events_out) >= 4:
            return
        seen_event_ids.add(_eid)
        src_full: Mapping[str, Any] = full_ev if isinstance(full_ev, Mapping) else ev
        raw_swaps_ev = src_full.get("swap_titles") if src_full.get("swap_titles") is not None else ev.get("swap_titles")
        swap_titles_clean = (
            [_strip_so(str(t)).strip()[:48] for t in raw_swaps_ev if isinstance(t, str) and t.strip()][:6]
            if isinstance(raw_swaps_ev, Sequence) and not isinstance(raw_swaps_ev, (str, bytes))
            else []
        )
        raw_sample = src_full.get("sample_stock") if src_full.get("sample_stock") is not None else ev.get("sample_stock")
        sample_stock_val = _safe_int(raw_sample, 0) if raw_sample is not None else 0
        raw_ws = src_full.get("weather_sensitive") if "weather_sensitive" in src_full else ev.get("weather_sensitive", False)
        _vid_ev = str(ev.get("venue_id") or src_full.get("venue_id") or "")[:48]
        events_out.append({
            "event_id": _eid,
            "event_kind": ek[:32],
            "template_id": str(src_full.get("template_id") or ek)[:32],
            "title_cn": _strip_so(str(ev.get("title_cn") or src_full.get("title_cn") or "")).strip()[:48],
            "venue_id": _vid_ev,
            "place_id": str(ev.get("place_id") or _vid_ev)[:48],
            "start_at": str(ev.get("start_at") or src_full.get("start_at") or "")[:32],
            "end_at": str(ev.get("end_at") or src_full.get("end_at") or "")[:32],
            "sample_stock": sample_stock_val,
            "featured_catalog_item_id": str(src_full.get("featured_catalog_item_id") or ev.get("featured_catalog_item_id") or "")[:64],
            "swap_titles": swap_titles_clean,
            "weather_sensitive": bool(raw_ws),
        })

    try:
        from components.life.scripts import v02_v03_daily_loop_bridge as _br_cue
        opp = _br_cue.read_dynamic_shop_and_event_opportunities_zero_write(day_root, now_iso=now_iso)
        if isinstance(opp, Mapping) and not opp.get("barrier_fail_closed"):
            for ev in (opp.get("events") or []):
                if isinstance(ev, Mapping):
                    _collect_event_row(ev)
    except Exception:
        pass
    for ev_raw in raw_snap_events:
        _collect_event_row(ev_raw)
    return {"items": items_out, "events": events_out, "closed_venues": closed_venues}


_KNOWN_THIRD_SPACES: tuple[str, ...] = (
    "coin_laundromat", "hillside_overlook", "river_pier", "blank_grove",
)


def _read_third_space_cues_zero_write(
    day_root: Optional[Path],
    now_iso: str,
) -> list[dict[str, Any]]:
    if day_root is None:
        return []
    rlf_mod, barrier = _load_forget_barrier_zero_write(day_root)
    if bool(barrier.get("fail_closed")):
        return []
    result: list[dict[str, Any]] = []
    # Try the engine helper first (may not exist yet)
    try:
        from components.world.scripts import v05_living_town_engine as _lt_3sp
        if hasattr(_lt_3sp, "read_third_spaces_and_acquaintances_zero_write"):
            snap_3sp = _lt_3sp.read_third_spaces_and_acquaintances_zero_write(day_root, now_iso=now_iso)
            if isinstance(snap_3sp, Mapping):
                if bool(snap_3sp.get("barrier_fail_closed")):
                    return []
                ts_map = snap_3sp.get("third_spaces") or {}
                if isinstance(ts_map, Mapping):
                    for sp_id in _KNOWN_THIRD_SPACES:
                        sp = ts_map.get(sp_id)
                        if not isinstance(sp, Mapping):
                            continue
                        result.append({
                            "spot_id": sp_id,
                            "name_cn": _strip_so(str(sp.get("name_cn") or sp_id)).strip()[:24],
                            "open_now": bool(sp.get("open_now", True)),
                            "visit_count": int(sp.get("visit_count") or sp.get("total_visits") or 0),
                            "last_visit_date": str(sp.get("last_visit_date") or "")[:10],
                        })
                        if len(result) >= 4:
                            break
                return result
    except Exception:
        pass
    # Fallback: read raw v05_living_town.json (guarded by barrier)
    lt_path_3 = day_root / "world" / "v05_living_town.json"
    if not _is_regular_file(lt_path_3):
        return []
    try:
        raw_lt = _read_json_readonly(lt_path_3)
        if not isinstance(raw_lt, Mapping):
            return []
        ts_raw = raw_lt.get("third_spaces") or {}
        if isinstance(ts_raw, Mapping):
            for sp_id in _KNOWN_THIRD_SPACES:
                sp = ts_raw.get(sp_id)
                if not isinstance(sp, Mapping):
                    continue
                if _is_forget_blocked_safe(rlf_mod, sp_id, barrier) or _is_forget_blocked_safe(rlf_mod, sp, barrier):
                    continue
                traces = sp.get("visit_traces") or sp.get("traces") or []
                v_count = len(traces) if isinstance(traces, list) else int(sp.get("visit_count") or 0)
                last_dt = ""
                if isinstance(traces, list) and traces:
                    last_entry = traces[-1] if isinstance(traces[-1], Mapping) else {}
                    last_dt = str(last_entry.get("date") or last_entry.get("visited_at") or "")[:10]
                result.append({
                    "spot_id": sp_id,
                    "name_cn": _strip_so(str(sp.get("name_cn") or sp_id)).strip()[:24],
                    "open_now": True,
                    "visit_count": v_count,
                    "last_visit_date": last_dt,
                })
                if len(result) >= 4:
                    break
    except Exception:
        pass
    return result


def _read_acquaintance_cues_zero_write(
    day_root: Optional[Path],
    now_iso: str,
) -> list[str]:
    if day_root is None:
        return []
    rlf_mod, barrier = _load_forget_barrier_zero_write(day_root)
    if bool(barrier.get("fail_closed")):
        return []
    cues_acq: list[str] = []
    # Try engine helper first
    try:
        from components.world.scripts import v05_living_town_engine as _lt_acq
        if hasattr(_lt_acq, "read_third_spaces_and_acquaintances_zero_write"):
            snap_acq = _lt_acq.read_third_spaces_and_acquaintances_zero_write(day_root, now_iso=now_iso)
            if isinstance(snap_acq, Mapping):
                if bool(snap_acq.get("barrier_fail_closed")):
                    return []
                acqs = snap_acq.get("acquaintances") or []
                if isinstance(acqs, list):
                    for a in acqs:
                        if not isinstance(a, Mapping):
                            continue
                        name = _strip_so(str(a.get("name_cn") or "")).strip()[:12]
                        band = str(a.get("familiarity_band") or "").strip()[:12]
                        hints = a.get("privilege_hints_cn") or []
                        if isinstance(hints, list):
                            for h in hints[:2]:
                                h_txt = _strip_so(str(h)).strip()[:48]
                                if h_txt and name:
                                    cues_acq.append(f"{name}({band})：{h_txt}" if band else f"{name}：{h_txt}")
                                    if len(cues_acq) >= 4:
                                        break
                        if len(cues_acq) >= 4:
                            break
                return cues_acq
    except Exception:
        pass
    # Fallback: read raw v05_living_town.json (guarded by barrier)
    lt_path_a = day_root / "world" / "v05_living_town.json"
    if not _is_regular_file(lt_path_a):
        return []
    try:
        raw_lt_a = _read_json_readonly(lt_path_a)
        if not isinstance(raw_lt_a, Mapping):
            return []
        regs = raw_lt_a.get("regulars") or raw_lt_a.get("acquaintances") or {}
        if isinstance(regs, Mapping):
            for _r_id, r_doc in list(regs.items())[:8]:
                if not isinstance(r_doc, Mapping):
                    continue
                if _is_forget_blocked_safe(rlf_mod, _r_id, barrier) or _is_forget_blocked_safe(rlf_mod, r_doc, barrier):
                    continue
                r_name = _strip_so(str(r_doc.get("name_cn") or _r_id)).strip()[:12]
                fav_logs = r_doc.get("favor_logs") or r_doc.get("favors") or []
                if isinstance(fav_logs, list):
                    for fav in fav_logs[-2:]:
                        f_note = ""
                        if isinstance(fav, Mapping):
                            f_note = _strip_so(str(fav.get("note_cn") or fav.get("description_cn") or "")).strip()[:48]
                        elif isinstance(fav, str):
                            f_note = _strip_so(fav).strip()[:48]
                        if f_note and r_name:
                            cues_acq.append(f"{r_name}：{f_note}")
                            if len(cues_acq) >= 4:
                                break
                if len(cues_acq) >= 4:
                    break
        elif isinstance(regs, list):
            for r_doc in regs[:8]:
                if not isinstance(r_doc, Mapping):
                    continue
                r_name = _strip_so(str(r_doc.get("name_cn") or "")).strip()[:12]
                fav_logs = r_doc.get("favor_logs") or r_doc.get("favors") or []
                if isinstance(fav_logs, list):
                    for fav in fav_logs[-2:]:
                        f_note = ""
                        if isinstance(fav, Mapping):
                            f_note = _strip_so(str(fav.get("note_cn") or fav.get("description_cn") or "")).strip()[:48]
                        elif isinstance(fav, str):
                            f_note = _strip_so(fav).strip()[:48]
                        if f_note and r_name:
                            cues_acq.append(f"{r_name}：{f_note}")
                            if len(cues_acq) >= 4:
                                break
                if len(cues_acq) >= 4:
                    break
    except Exception:
        pass
    return cues_acq[:4]


def _read_craft_and_hobby_cues_zero_write(day_root: Optional[Path]) -> list[str]:
    if day_root is None:
        return []
    cues: list[str] = []
    def _push(msg: str) -> None:
        clean = _strip_so(" ".join(str(msg or "").split())).strip()[:64]
        if clean and clean not in cues:
            cues.append(clean)

    hc_path = day_root / "world" / "v05_home_craft.json"
    if _is_regular_file(hc_path):
        hc_doc = _read_json_readonly(hc_path)
        if isinstance(hc_doc, Mapping):
            mc = hc_doc.get("moving_carton")
            if isinstance(mc, Mapping) and isinstance(mc.get("cartons"), list):
                for carton in mc["cartons"]:
                    if isinstance(carton, Mapping) and str(carton.get("status") or "").upper() == "UNPACKING":
                        _push(f"玄关纸箱待拆：{str(carton.get('origin_town_cn') or '搬家旧物')[:18]}")
                        break
            ha = hc_doc.get("home_arrangement")
            if isinstance(ha, Mapping) and isinstance(ha.get("proposals"), list):
                for prop in ha["proposals"]:
                    if isinstance(prop, Mapping) and str(prop.get("status") or "").upper() == "OPEN":
                        _push(f"屋里摆放待定：{str(prop.get('object_name_cn') or '屋里物件')[:18]}")
                        break
            items: list[Any] = []
            for ck in ("projects", "works", "drafts", "items"):
                seq = hc_doc.get(ck)
                if isinstance(seq, list):
                    items.extend(seq)
                elif isinstance(seq, Mapping):
                    items.extend(seq.values())
            if isinstance(hc_doc.get("active_work"), Mapping):
                items.append(hc_doc["active_work"])
            for cw in items:
                if not isinstance(cw, Mapping):
                    continue
                st = str(cw.get("status") or cw.get("state") or "in_progress").strip().lower()
                if st in ("in_progress", "active", "drafting", "paused", "open"):
                    title = str(cw.get("title_cn") or cw.get("title") or cw.get("name_cn") or "手头手作").strip()
                    nxt = str(cw.get("next_step_cn") or cw.get("summary_cn") or "").strip()
                    _push(f"手作《{title[:16]}》" + (f"（{nxt[:24]}）" if nxt else ""))

    nb_path = day_root / "world" / "v04_neighborhood_state.json"
    if _is_regular_file(nb_path):
        nb_doc = _read_json_readonly(nb_path)
        if isinstance(nb_doc, Mapping):
            nb_craft = _extract_v04_unfinished_craft_title(nb_doc)
            if nb_craft:
                _push(f"街区手作待续：《{nb_craft}》")

    wb_path = day_root / "life" / "workbench_state.json"
    if _is_regular_file(wb_path):
        wb_doc = _read_json_readonly(wb_path)
        if isinstance(wb_doc, Mapping):
            for proj in wb_doc.get("projects") or []:
                if not isinstance(proj, Mapping):
                    continue
                if str(proj.get("status") or "").strip().lower() == "active":
                    p_name = str(proj.get("purpose_cn") or proj.get("title_cn") or "").strip()
                    n_step = str(proj.get("next_step_cn") or "").strip()
                    if p_name:
                        _push(f"桌面计划：{p_name[:20]}" + (f" -> {n_step[:20]}" if n_step else ""))
    return cues[:4]


def _read_open_desires_summary_zero_write(
    day_root: Optional[Path],
    *,
    now_iso: str = "",
) -> list[dict[str, Any]]:
    """Zero-write, symlink-safe, Forget-Barrier fail_closed reader for active desires."""
    if day_root is None:
        return []
    spark_path = day_root / "life" / "v05_inner_spark.json"
    if not _is_regular_file(spark_path):
        return []
    rlf_mod, barrier = _load_forget_barrier_zero_write(day_root)
    if bool(barrier.get("fail_closed")):
        return []
    try:
        from components.life.scripts import v05_dreams_desires_foreshadow as _v05_spark_rd
    except Exception:
        try:
            import v05_dreams_desires_foreshadow as _v05_spark_rd  # type: ignore[no-redef]
        except Exception:
            return []
    try:
        proj = _v05_spark_rd.project_v05_inner_spark_state(
            day_root, has_subject_capability=True, now_iso=now_iso or None,
        )
    except Exception:
        return []
    if not isinstance(proj, Mapping):
        return []
    desires_block = proj.get("desires")
    if not isinstance(desires_block, Mapping):
        return []
    items = desires_block.get("items")
    if not isinstance(items, list):
        return []
    result: list[dict[str, Any]] = []
    for raw_item in items:
        if not isinstance(raw_item, Mapping):
            continue
        if str(raw_item.get("status") or "active") != "active":
            continue
        if _is_forget_blocked_safe(
            rlf_mod,
            barrier,
            raw_item,
            (
                raw_item.get("desire_id"),
                raw_item.get("text"),
                raw_item.get("world_anchor"),
            ),
        ):
            continue
        result.append({
            "desire_id": str(raw_item.get("desire_id") or ""),
            "layer": str(raw_item.get("layer") or ""),
            "category": str(raw_item.get("category") or ""),
            "text": str(raw_item.get("text") or "")[:60],
            "friction_count": int(raw_item.get("friction_count") or 0),
            "world_anchor": str(raw_item.get("world_anchor") or ""),
        })
    return result[:8]


_W61_OUTDOOR_DESIRE_SPOTS: frozenset[str] = frozenset(
    {"blank_grove", "hillside_overlook", "river_pier", "plaza"}
)
_W61_OUTDOOR_KEEPERS: frozenset[str] = frozenset({"feeder_su", "keeper_he"})


def _build_world_director_desire_snapshot_zero_write(
    day_root: Optional[Path],
    *,
    now_iso: str = "",
) -> Optional[dict[str, Any]]:
    """Return a public/partner-safe active desire_snapshot dict ONLY when life/v06_desire_mainline.json exists."""
    if day_root is None:
        return None
    resolved_root = _resolve_day_root(day_root)
    if _has_symlink_in_rel_path(day_root, "life", "v06_desire_mainline.json", _resolved_root=resolved_root):
        return None
    ml_path = resolved_root / "life" / "v06_desire_mainline.json"
    if not _is_regular_file(ml_path):
        return None
    _rlf_mod, barrier = _load_forget_barrier_fail_closed_zero_write(resolved_root)
    if bool(barrier.get("fail_closed")):
        return None
    try:
        from components.life.scripts import v06_desire_mainline_engine as _ml_snap_mod
    except Exception:
        try:
            import v06_desire_mainline_engine as _ml_snap_mod  # type: ignore[no-redef]
        except Exception:
            return None
    try:
        proj = _ml_snap_mod.project_desire_mainline_zero_write(
            resolved_root,
            has_subject_capability=False,
            now_iso=now_iso or None,
            barrier=barrier,
        )
    except Exception:
        return None
    if not isinstance(proj, Mapping) or not bool(proj.get("active")):
        return None
    if str(proj.get("status") or "").strip().lower() == "culminated":
        return None
    cur_s = proj.get("current_season")
    if not isinstance(cur_s, Mapping):
        return None
    if bool(cur_s.get("season_completed", False)) or str(cur_s.get("status") or "").strip().lower() == "culminated":
        return None
    act_key = str(cur_s.get("current_act") or "")
    k_link = cur_s.get("keeper_link") if isinstance(cur_s.get("keeper_link"), Mapping) else {}
    t_ledger = cur_s.get("temptation_ledger") if isinstance(cur_s.get("temptation_ledger"), Mapping) else {}
    terr = cur_s.get("territory") if isinstance(cur_s.get("territory"), Mapping) else {}
    t_mode = str(terr.get("territory_mode") or "private_nook").strip().lower()
    c_shared = bool(terr.get("corner_shared", False))
    hide_private_nook = t_mode == "private_nook" and not c_shared
    cur_s_copy = copy.deepcopy(dict(cur_s))
    if hide_private_nook and isinstance(cur_s_copy.get("territory"), dict):
        cur_s_copy["territory"]["secret_spot_id"] = None
        cur_s_copy["territory"]["private_corner_secret_cn"] = None
        cur_s_copy["territory"]["invited_peek_note_cn"] = None
        cur_s_copy["territory"]["shared_territory_note_cn"] = None
    return {
        "active": True,
        "season_index": max(1, _safe_int(cur_s.get("season_index") or proj.get("season_index"), 1)),
        "active_act": act_key or None,
        "desire_id": str(cur_s.get("season_id") or "")[:64],
        "keeper_regular_id": str(k_link.get("keeper_id") or "")[:48],
        "temptation_active": act_key in ("act_1_spark_and_temptation", "act_3_bottleneck_and_crumpled_drafts"),
        "temptation_item_cn": _strip_so(str(t_ledger.get("default_temptation_item_cn") or "")).strip()[:32],
        "secret_grove_active": (act_key == "act_4_secret_exploration_and_territory") and (not hide_private_nook),
        "culmination_ready": act_key == "act_5_culmination_and_new_season",
        "plaza_spot_id": "blank_grove" if hide_private_nook else (str(terr.get("secret_spot_id") or "blank_grove")[:48] or "blank_grove"),
        "current_season": cur_s_copy,
    }


def _read_desire_mainline_routine_cues_zero_write(
    day_root: Optional[Path],
    *,
    now_iso: str = "",
    include_subject_guidance: bool = True,
) -> dict[str, Any]:
    """Zero-write, symlink-safe, Forget-Barrier fail_closed reader for active v06 desire mainline stage."""
    if day_root is None:
        return {}
    resolved_root = _resolve_day_root(day_root)
    if _has_symlink_in_rel_path(day_root, "life", "v06_desire_mainline.json", _resolved_root=resolved_root):
        return {}
    ml_path = resolved_root / "life" / "v06_desire_mainline.json"
    if not _is_regular_file(ml_path):
        return {}
    _rlf_mod, barrier = _load_forget_barrier_fail_closed_zero_write(resolved_root)
    if bool(barrier.get("fail_closed")):
        return {}
    try:
        from components.life.scripts import v06_desire_mainline_engine as _ml_rd
    except Exception:
        try:
            import v06_desire_mainline_engine as _ml_rd  # type: ignore[no-redef]
        except Exception:
            return {}
    try:
        proj = _ml_rd.project_desire_mainline_zero_write(
            resolved_root,
            has_subject_capability=bool(include_subject_guidance),
            now_iso=now_iso or None,
            barrier=barrier,
        )
    except Exception:
        return {}
    if not isinstance(proj, Mapping) or not bool(proj.get("active")):
        return {}
    if str(proj.get("status") or "").strip().lower() == "culminated":
        return {}
    season = proj.get("current_season")
    if not isinstance(season, Mapping):
        return {}
    if bool(season.get("season_completed", False)) or str(season.get("status") or "").strip().lower() == "culminated":
        return {}

    calm_quiet = False
    weather_veto = False
    try:
        from components.world.scripts import v05_world_director as _wd_ml
        cg_fn = getattr(_wd_ml, "is_calm_gate_quiet_or_cooldown_zero_write", None)
        if callable(cg_fn):
            calm_quiet = bool(cg_fn(resolved_root, now_iso=now_iso or None))
    except Exception:
        calm_quiet = False
    w_raw = _read_instance_weather(resolved_root)
    w_txt = str((w_raw or {}).get("weather") or (w_raw or {}).get("weather_cn") or "").strip().lower()
    if any(tok in w_txt for tok in ("rain", "storm", "shower", "drizzle", "fog", "mist", "gale", "雨", "雾", "暴")):
        weather_veto = True

    act_key = str(season.get("current_act") or "act_1_spark_and_temptation")
    act_labels = getattr(_ml_rd, "ACT_LABELS_CN", {})
    act_lbl = _strip_so(str(act_labels.get(act_key) or act_key)).strip()[:32]
    t_ledger = season.get("temptation_ledger") if isinstance(season.get("temptation_ledger"), Mapping) else {}
    k_link = season.get("keeper_link") if isinstance(season.get("keeper_link"), Mapping) else {}
    b_neck = season.get("bottleneck_state") if isinstance(season.get("bottleneck_state"), Mapping) else {}
    terr = season.get("territory") if isinstance(season.get("territory"), Mapping) else {}
    twist = season.get("eleventh_hour_twist") if isinstance(season.get("eleventh_hour_twist"), Mapping) else {}

    saved_jpy = max(0, _safe_int(t_ledger.get("saved_reserve_jpy"), 0))
    target_jpy = max(0, _safe_int(t_ledger.get("target_reserve_jpy"), 0))
    credit_jpy = max(0, _safe_int(t_ledger.get("sponsor_credit_jpy"), 0))
    crumpled_n = max(0, _safe_int(b_neck.get("crumpled_draft_count"), 0))
    rec_stage = _strip_so(str(b_neck.get("recovery_stage") or "clear")).strip()[:24]
    keeper_id = _strip_so(str(k_link.get("keeper_id") or "")).strip()[:48]
    keeper_name = _strip_so(str(k_link.get("keeper_name_cn") or "")).strip()[:24]
    t_mode = _strip_so(str(terr.get("territory_mode") or "private_nook")).strip()[:24]
    c_shared = bool(terr.get("corner_shared", False))
    hide_private_nook = (not bool(include_subject_guidance)) and (t_mode == "private_nook" and not c_shared)
    spot_id = "" if hide_private_nook else _strip_so(str(terr.get("secret_spot_id") or "blank_grove")).strip()[:48]
    twist_on = bool(twist.get("triggered", False))
    twist_done = bool(twist.get("resolved", False))

    if act_key == "act_1_spark_and_temptation":
        guidance = "护住心愿罐攒钱进度，稳步起手第一阶段草稿" if credit_jpy == 0 else "有伴侣茶点补给额度，可轻松兼顾手头起稿"
    elif act_key == "act_2_keeper_obsession_and_rivalry":
        guidance = f"找{keeper_name or '店主'}切磋手艺与交换心头好线索"
    elif act_key == "act_3_bottleneck_and_crumpled_drafts":
        guidance = "瓶颈期先放下废稿泡茶缓神，留足喘息再动笔" if (crumpled_n >= 2 or rec_stage in ("stuck", "breathing_space")) else "顺着回暖手感微调草稿细部"
    elif act_key == "act_4_secret_exploration_and_territory":
        if hide_private_nook:
            guidance = "在专属角落安静打磨，保留独处边界"
        else:
            guidance = "在屋里手作角落安静打磨" if weather_veto else "去秘密林地角落采风或在专属角落静心打磨"
    else:
        guidance = "沉心化解收官前的临门波折" if (twist_on and not twist_done) else "筹备第五幕圆满收束与纪念留物"

    return {
        "active": True,
        "season_index": max(1, _safe_int(season.get("season_index") or proj.get("season_index"), 1)),
        "theme_id": _strip_so(str(season.get("theme_id") or "")).strip()[:48],
        "title_cn": _strip_so(str(season.get("title_cn") or "")).strip()[:40],
        "current_act": act_key[:48],
        "act_label_cn": act_lbl,
        "saved_reserve_jpy": saved_jpy,
        "target_reserve_jpy": target_jpy,
        "sponsor_credit_jpy": credit_jpy,
        "temptation_item_cn": _strip_so(str(t_ledger.get("default_temptation_item_cn") or "")).strip()[:36],
        "keeper_id": keeper_id,
        "keeper_name_cn": keeper_name,
        "keeper_progress_steps": max(0, _safe_int(k_link.get("progress_steps"), 0)),
        "crumpled_draft_count": crumpled_n,
        "recovery_stage": rec_stage,
        "territory_mode": t_mode,
        "corner_shared": c_shared,
        "private_nook_redacted": hide_private_nook,
        "secret_spot_id": spot_id,
        "twist_active": twist_on,
        "twist_resolved": twist_done,
        "calm_gate_quiet": calm_quiet,
        "weather_veto_active": weather_veto,
        "stage_guidance_cn": guidance[:96],
    }


def _read_morning_dream_echo_zero_write(
    day_root: Optional[Path],
    *,
    local_date: str = "",
    local_hhmm: str = "",
    now_iso: str = "",
    has_subject_capability: bool = True,
) -> Optional[dict[str, Any]]:
    """Zero-write, symlink-safe, Forget-Barrier fail_closed reader for pre-noon morning dream echo."""
    if day_root is None:
        return None
    if local_hhmm >= "12:00":
        return None
    spark_path = day_root / "life" / "v05_inner_spark.json"
    if not _is_regular_file(spark_path):
        return None
    rlf_mod, barrier = _load_forget_barrier_zero_write(day_root)
    if bool(barrier.get("fail_closed")):
        return None
    try:
        from components.life.scripts import v05_dreams_desires_foreshadow as _v05_dream_rd
    except Exception:
        try:
            import v05_dreams_desires_foreshadow as _v05_dream_rd  # type: ignore[no-redef]
        except Exception:
            return None
    try:
        proj = _v05_dream_rd.project_v05_inner_spark_state(
            day_root,
            has_subject_capability=bool(has_subject_capability),
            now_iso=now_iso or None,
        )
    except Exception:
        return None
    if not isinstance(proj, Mapping):
        return None
    sw = proj.get("sleep_wake_state")
    if not isinstance(sw, Mapping):
        return None
    md = sw.get("morning_dream")
    if not isinstance(md, Mapping):
        return None
    if str(md.get("status") or "") == "faded_by_noon":
        return None
    if _is_forget_blocked_safe(rlf_mod, barrier, md, (md.get("dream_id"),)):
        return None
    fragment = str(md.get("fragment_cn") or "").strip()
    shared = bool(md.get("shared_with_partner", False))
    if not has_subject_capability and not shared:
        return None
    mood_tag = ""
    if fragment:
        for tok in ("安静", "淡", "轻", "暖", "凉", "风", "雨", "模糊"):
            if tok in fragment:
                mood_tag = tok
                break
        if not mood_tag:
            mood_tag = "淡淡"
    echo_cn = fragment[:36] if fragment else ""
    if not has_subject_capability:
        echo_cn = ""
    return {
        "mood_tag_cn": mood_tag,
        "echo_cn": echo_cn,
        "shared": shared,
    }


def _read_chalkboard_and_surplus_cues_zero_write(
    day_root: Optional[Path],
    *,
    weather_str: str = "",
    local_hhmm: str = "",
    now_iso: str = "",
) -> dict[str, Any]:
    """Zero-write, symlink-safe, Forget-Barrier fail_closed reader for chalkboard and surplus cues."""
    if day_root is None:
        return {}
    town_path = day_root / "world" / "v05_living_town.json"
    if not _is_regular_file(town_path):
        return {}
    rlf_mod, barrier = _load_forget_barrier_zero_write(day_root)
    if bool(barrier.get("fail_closed")):
        return {}
    try:
        from components.world.scripts import v05_living_town_engine as _lt_cue_rd
    except Exception:
        try:
            import v05_living_town_engine as _lt_cue_rd  # type: ignore[no-redef]
        except Exception:
            return {}
    try:
        snap = _lt_cue_rd.read_living_town_snapshot(day_root, now_iso=now_iso or None)
    except Exception:
        return {}
    if not isinstance(snap, Mapping):
        return {}
    cf = snap.get("chalkboard_and_favors")
    if not isinstance(cf, Mapping):
        return {}
    chalkboard_raw = cf.get("chalkboard") if isinstance(cf.get("chalkboard"), Mapping) else cf
    crossed_out = str(chalkboard_raw.get("crossed_out_cn") or chalkboard_raw.get("crossed_out") or "").strip()[:48]
    keeper_notices: list[str] = []
    for notice in chalkboard_raw.get("keeper_reserved_notices") or chalkboard_raw.get("notices") or []:
        if isinstance(notice, str) and notice.strip():
            clean_n = _strip_so(notice.strip())[:36]
            if clean_n and not _is_forget_blocked_safe(rlf_mod, barrier, clean_n, ()):
                keeper_notices.append(clean_n)
    keeper_notices = keeper_notices[:3]
    rainy_bag = False
    w_lower = weather_str.lower() if weather_str else ""
    if local_hhmm >= "19:30" and ("rain" in w_lower or "rainy" in w_lower):
        rainy_bag = True
    cue_parts: list[str] = []
    if crossed_out:
        cue_parts.append(crossed_out)
    if rainy_bag:
        cue_parts.append("雨夜半价余粮袋可取")
    for kn in keeper_notices:
        cue_parts.append(kn)
    cue_cn = "；".join(cue_parts)[:80] if cue_parts else ""
    return {
        "chalkboard_crossed_out": crossed_out,
        "rainy_half_price_bag_available": rainy_bag,
        "keeper_reserved_notices": keeper_notices,
        "cue_cn": cue_cn,
    }


def _read_economy_snapshot_zero_write(
    day_root: Optional[Path],
    now_iso: str,
) -> dict[str, Any]:
    if day_root is None:
        return {}
    eco_path = day_root / "phone" / "v03_ecology.json"

    bal: Optional[int] = None
    floor: int = 3000
    tight: bool = _read_budget_tight_zero_write(day_root)
    goals_raw: list[Mapping[str, Any]] = []

    try:
        from components.phone import v03_ecology_view as _eco_view
        e_code, e_body = _eco_view.read_v03_ecology_view(
            day_root, has_subject_capability=False, now_iso=now_iso
        )
        if e_code == 200 and isinstance(e_body, Mapping):
            e_data = e_body.get("data") if isinstance(e_body.get("data"), Mapping) else {}
            e_eco = e_data.get("economy") if isinstance(e_data.get("economy"), Mapping) else {}
            if isinstance(e_eco.get("available_balance_cents"), int):
                bal = int(e_eco["available_balance_cents"])
            if isinstance(e_eco.get("living_floor_cents"), int):
                floor = int(e_eco["living_floor_cents"])
            if bool(e_eco.get("wallet_tight")) or str(e_eco.get("wallet_band") or "").lower() == "tight":
                tight = True
            for g in e_eco.get("savings_goals") or []:
                if isinstance(g, Mapping):
                    goals_raw.append(g)
    except Exception:
        pass

    if bal is None and _is_regular_file(eco_path):
        raw_eco = _read_json_readonly(eco_path)
        if isinstance(raw_eco, Mapping):
            sub_eco = raw_eco.get("economy") if isinstance(raw_eco.get("economy"), Mapping) else raw_eco
            if isinstance(sub_eco.get("available_balance_cents"), int):
                bal = int(sub_eco["available_balance_cents"])
            if isinstance(sub_eco.get("living_floor_cents"), int):
                floor = int(sub_eco["living_floor_cents"])

    if bal is None:
        return {}
    bal_clean = max(0, int(bal))
    floor_clean = max(0, int(floor))
    discretionary = max(0, bal_clean - floor_clean)
    goals: list[dict[str, Any]] = []
    for g in goals_raw:
        if len(goals) >= 2:
            break
        if str(g.get("state") or "").upper() == "OWNED":
            continue
        if g.get("shared_with_partner") is False:
            continue
        g_title = _strip_so(str(g.get("item_title") or "")).strip()[:28]
        if not g_title:
            continue
        tgt_c = max(0, _safe_int(g.get("target_cents"), 0))
        saved_c = max(0, _safe_int(g.get("allocated_cents") or g.get("saved_cents"), 0))
        short_c = max(0, tgt_c - discretionary)
        goals.append(
            {
                "goal_id": str(g.get("goal_id") or "")[:64],
                "item_title": g_title,
                "target_cents": tgt_c,
                "saved_cents": saved_c,
                "shortfall_cents": short_c,
                "ready_to_buy": (tgt_c > 0 and discretionary >= tgt_c),
            }
        )
    return {
        "available_balance_cents": bal_clean,
        "living_floor_cents": floor_clean,
        "discretionary_cents": discretionary,
        "budget_tight": bool(tight),
        "savings_goals": goals,
    }


_DAILY_GIG_CATALOG: tuple[dict[str, Any], ...] = (
    {
        "slug": "proofreading_townlet",
        "job_kind": "proofreading_shift",
        "title_cn": "镇刊清样文字校对",
        "venue_cn": "书桌",
        "primitive": "focused_home",
        "away_from_home": False,
        "open_hm": "00:00",
        "close_hm": "23:59",
        "duration_min": 65,
        "pay_cents": 1600,
    },
    {
        "slug": "bookstore_sorting_art",
        "job_kind": "bookstore_sorting",
        "title_cn": "旧书店整理画册书架",
        "venue_cn": "街角旧书店",
        "primitive": "engaged_away",
        "away_from_home": True,
        "open_hm": "10:00",
        "close_hm": "19:00",
        "duration_min": 75,
        "pay_cents": 1500,
    },
    {
        "slug": "town_column_draft",
        "job_kind": "manuscript_fee",
        "title_cn": "街区风物小报撰短稿",
        "venue_cn": "书桌",
        "primitive": "focused_home",
        "away_from_home": False,
        "open_hm": "00:00",
        "close_hm": "23:59",
        "duration_min": 75,
        "pay_cents": 2400,
    },
    {
        "slug": "market_card_sketch",
        "job_kind": "illustration_commission",
        "title_cn": "集市摊位手绘指示卡",
        "venue_cn": "书桌",
        "primitive": "focused_home",
        "away_from_home": False,
        "open_hm": "08:00",
        "close_hm": "22:00",
        "duration_min": 90,
        "pay_cents": 2800,
    },
)


def read_daily_gig_board_zero_write(
    day_root: Optional[Path | str],
    now_dt: Optional[datetime] = None,
    *,
    state: Optional[Mapping[str, Any]] = None,
) -> list[dict[str, Any]]:
    """Deterministically derive 2-3 town odd-job gigs for today (100% zero-write)."""

    if now_dt is None:
        now_dt = datetime.now(BJT)
    local_date = now_dt.date().isoformat()
    resolved = _resolve_day_root(day_root) if day_root is not None else None
    weekday = int(now_dt.isoweekday())
    pack_id = "default"
    if resolved is not None:
        try:
            pack_id = str(_read_character_context_zero_write(resolved, weekday).get("pack_id") or "default")
        except Exception:
            pack_id = "default"

    claimed_today: set[str] = set()
    if isinstance(state, Mapping) and str(state.get("gigs_claimed_date") or "") == local_date:
        claimed_today = {str(x).strip() for x in (state.get("gigs_claimed_today") or []) if str(x).strip()}

    ill_phase, ill_flag = _read_illness_phase_zero_write(resolved) if resolved is not None else ("healthy", False)
    sick_block_away = bool(ill_flag or ill_phase in _SICK_LEAVE_REST_PHASES)
    fatigue_high = (
        str((_read_body_bands_zero_write(resolved) if resolved is not None else {}).get("fatigue") or "").lower()
        == "high"
    )

    digest = hashlib.sha256(f"{pack_id}|{local_date}".encode("utf-8")).digest()
    first_idx = digest[0] % len(_DAILY_GIG_CATALOG)
    second_idx = (first_idx + 1 + (digest[1] % (len(_DAILY_GIG_CATALOG) - 1))) % len(_DAILY_GIG_CATALOG)
    picks = [_DAILY_GIG_CATALOG[first_idx], _DAILY_GIG_CATALOG[second_idx]]
    if all(bool(item["away_from_home"]) for item in picks):
        picks.append(_DAILY_GIG_CATALOG[0])

    gigs: list[dict[str, Any]] = []
    date_tok = local_date.replace("-", "")
    for row in picks:
        gig_id = f"gig_{date_tok}_{row['slug']}"
        if gig_id in claimed_today:
            continue
        if bool(row["away_from_home"]) and (sick_block_away or fatigue_high):
            continue
        gigs.append(
            {
                "gig_id": gig_id,
                "job_kind": row["job_kind"],
                "title_cn": row["title_cn"],
                "venue_cn": row["venue_cn"],
                "primitive": row["primitive"],
                "away_from_home": bool(row["away_from_home"]),
                "open_hm": row["open_hm"],
                "close_hm": row["close_hm"],
                "duration_min": int(row["duration_min"]),
                "pay_cents": int(row["pay_cents"]),
            }
        )

    if resolved is not None and not sick_block_away and not fatigue_high:
        nb_path = resolved / "world" / "v04_neighborhood_state.json"
        if _is_regular_file(nb_path):
            nb_doc = _read_json_readonly(nb_path)
            if isinstance(nb_doc, Mapping):
                pub = nb_doc.get("public_life") if isinstance(nb_doc.get("public_life"), Mapping) else {}
                cafe = (
                    pub.get("cafe_resident")
                    if isinstance(pub.get("cafe_resident"), Mapping)
                    else pub.get("cafe_resident_life")
                )
                if isinstance(cafe, Mapping):
                    for err_item in reversed(cafe.get("shared_errand_board") or []):
                        if not isinstance(err_item, Mapping):
                            continue
                        err_note = _strip_so(str(err_item.get("note_cn") or "")).strip()[:24]
                        err_id = str(err_item.get("errand_id") or "").strip()[:24]
                        if err_note and err_id:
                            nb_gig_id = f"gig_{date_tok}_{err_id}"[:48]
                            if nb_gig_id not in claimed_today:
                                gigs.append(
                                    {
                                        "gig_id": nb_gig_id,
                                        "job_kind": "bookstore_sorting",
                                        "title_cn": f"咖啡馆搭把手：{err_note[:16]}",
                                        "venue_cn": "街角咖啡馆",
                                        "primitive": "casual_away",
                                        "away_from_home": True,
                                        "open_hm": "09:00",
                                        "close_hm": "20:00",
                                        "duration_min": 60,
                                        "pay_cents": 1400,
                                    }
                                )
                            break
    return gigs[:4]


def _has_symlink_in_rel_path(
    day_root: Path,
    *rel_parts: str,
    _resolved_root: Optional[Path] = None,
) -> bool:
    """Return True if raw root, resolved root, or any segment along rel_parts is a symlink."""
    try:
        raw_root = Path(day_root)
        if raw_root.is_symlink():
            return True
        resolved_root = _resolved_root if _resolved_root is not None else _resolve_day_root(raw_root)
        if resolved_root.is_symlink():
            return True
        bases = (raw_root,) if raw_root == resolved_root else (raw_root, resolved_root)
        for base in bases:
            cur = base
            for part in rel_parts:
                cur = cur / part
                if cur.is_symlink():
                    return True
    except OSError:
        return True
    return False


def _load_forget_barrier_fail_closed_zero_write(day_root: Path) -> tuple[Optional[Any], dict[str, Any]]:
    """Zero-write Unified Forget Barrier loader that strictly fails closed on any error."""
    try:
        from components.life.scripts import v02_representation_lease_forget as _rlf
    except Exception:
        try:
            import v02_representation_lease_forget as _rlf  # type: ignore[no-redef]
        except Exception:
            return None, {
                "fail_closed": True,
                "barrier_active": True,
                "integrity_code": "BARRIER_MODULE_MISSING",
            }
    try:
        barrier = _rlf.load_unified_forget_barrier_readonly(day_root)
        if not isinstance(barrier, Mapping):
            return _rlf, {
                "fail_closed": True,
                "barrier_active": True,
                "integrity_code": "INVALID_BARRIER",
            }
        return _rlf, dict(barrier)
    except Exception:
        return _rlf, {
            "fail_closed": True,
            "barrier_active": True,
            "integrity_code": "BARRIER_LOAD_ERROR",
        }


def _read_world_director_cues_zero_write(
    day_root: Optional[Path],
    *,
    now_iso: str = "",
    state: Optional[Mapping[str, Any]] = None,
    local_date: str = "",
    _barrier_pair: Optional[tuple[Optional[Any], Mapping[str, Any]]] = None,
    _resolved_root: Optional[Path] = None,
) -> dict[str, Any]:
    """Zero-write, symlink-safe, Forget-Barrier fail_closed reader for WorldDirector cues."""

    def _fail_closed_shell(reason: str) -> dict[str, Any]:
        return {
            "available": False,
            "state_exists": False,
            "barrier_fail_closed": True,
            "reason_code": reason,
            "smoke_knob": "offline_zero",
            "chalkboard_line": "",
            "chalkboard_display_cn": "",
            "chalkboard_crossed_out": "",
            "rain_smudged": False,
            "open_thread": "",
            "ferry_and_lamps": {},
            "regular_walk": {},
            "is_quiet_day": False,
            "weather_veto_active": False,
            "weather": "clear",
            "zero_write": True,
            "llm_calls": 0,
        }

    if day_root is None:
        return {
            "available": False,
            "state_exists": False,
            "barrier_fail_closed": False,
            "smoke_knob": "offline_zero",
            "chalkboard_line": "",
            "chalkboard_display_cn": "",
            "chalkboard_crossed_out": "",
            "rain_smudged": False,
            "open_thread": "",
            "ferry_and_lamps": {},
            "regular_walk": {},
            "is_quiet_day": False,
            "weather_veto_active": False,
            "weather": "clear",
            "zero_write": True,
            "llm_calls": 0,
        }

    resolved_root = _resolved_root if _resolved_root is not None else _resolve_day_root(day_root)
    if _has_symlink_in_rel_path(day_root, "world", "v05_world_director.json", _resolved_root=resolved_root) or _has_symlink_in_rel_path(
        day_root, "world", "v05_living_town.json", _resolved_root=resolved_root
    ):
        return _fail_closed_shell("UNSAFE_SYMLINK")

    if _barrier_pair is not None:
        rlf_mod, barrier = _barrier_pair
    else:
        rlf_mod, barrier = _load_forget_barrier_fail_closed_zero_write(resolved_root)
    if bool(barrier.get("fail_closed")):
        return _fail_closed_shell(str(barrier.get("integrity_code") or "FORGET_BARRIER_FAIL_CLOSED"))

    wd_file = resolved_root / "world" / "v05_world_director.json"
    lt_file = resolved_root / "world" / "v05_living_town.json"
    ml_file = resolved_root / "life" / "v06_desire_mainline.json"
    wd_exists = _is_regular_file(wd_file)
    lt_exists = _is_regular_file(lt_file)
    ml_exists = _is_regular_file(ml_file)
    desire_snap_wd = (
        _build_world_director_desire_snapshot_zero_write(resolved_root, now_iso=now_iso)
        if ml_exists
        else None
    )

    wd_snap: Mapping[str, Any] = {}
    try:
        from components.world.scripts import v05_world_director as _wd_mod
    except Exception:
        try:
            import v05_world_director as _wd_mod  # type: ignore[no-redef]
        except Exception:
            _wd_mod = None  # type: ignore[assignment]
    if _wd_mod is not None:
        if wd_exists or lt_exists or desire_snap_wd is not None:
            try:
                res_wd = _wd_mod.read_daily_world_sheet_zero_write(
                    resolved_root,
                    now_iso=now_iso or None,
                    desire_snapshot=desire_snap_wd,
                )
                if isinstance(res_wd, Mapping):
                    wd_snap = res_wd
            except Exception:
                wd_snap = {}
        else:
            eff_date = local_date or _parse_now(now_iso or None).date().isoformat()
            wd_snap = {
                "state_exists": False,
                "smoke_knob": "offline_zero",
                "barrier_fail_closed": False,
                "calm_gate": {"is_quiet_day": False},
                "weather_veto": {"active": False},
                "daily_sheet": {
                    "local_date": eff_date,
                    "weather": "clear",
                    "chalkboard_lines": [str(getattr(_wd_mod, "DEFAULT_CHALK_FALLBACK_CN", "今日海带豆腐汤 · 220"))],
                    "planned_errands": [],
                },
            }
    if bool(wd_snap.get("barrier_fail_closed")):
        return _fail_closed_shell(str(wd_snap.get("reason_code") or "FORGET_BARRIER_FAIL_CLOSED"))

    lt_snap: Mapping[str, Any] = {}
    if lt_exists or wd_exists:
        try:
            from components.world.scripts import v05_living_town_engine as _lt_mod
        except Exception:
            try:
                import v05_living_town_engine as _lt_mod  # type: ignore[no-redef]
            except Exception:
                _lt_mod = None  # type: ignore[assignment]
        if _lt_mod is not None:
            try:
                res_lt = _lt_mod.read_living_town_snapshot(resolved_root, now_iso=now_iso or None)
                if isinstance(res_lt, Mapping):
                    lt_snap = res_lt
            except Exception:
                lt_snap = {}
    if bool(lt_snap.get("barrier_fail_closed")):
        return _fail_closed_shell(str(lt_snap.get("reason_code") or "FORGET_BARRIER_FAIL_CLOSED"))

    smoke_knob = str(wd_snap.get("smoke_knob") or "offline_zero").strip().lower()
    if smoke_knob not in ("offline_zero", "light_ink", "local_small_model"):
        smoke_knob = "offline_zero"

    sheet = wd_snap.get("daily_sheet") if isinstance(wd_snap.get("daily_sheet"), Mapping) else {}
    calm_gate = wd_snap.get("calm_gate") if isinstance(wd_snap.get("calm_gate"), Mapping) else {}
    weather_veto = wd_snap.get("weather_veto") if isinstance(wd_snap.get("weather_veto"), Mapping) else {}
    weather = str(sheet.get("weather") or ((lt_snap.get("world_context") or {}).get("weather") if isinstance(lt_snap.get("world_context"), Mapping) else "") or "clear").strip().lower()

    # Deterministic iron chalkboard line (or accepted piggyback when smoke_knob != offline_zero).
    chalkboard_line = ""
    if isinstance(state, Mapping) and smoke_knob in ("light_ink", "local_small_model"):
        lp = state.get("llm_day_plan")
        if isinstance(lp, Mapping) and (not local_date or str(lp.get("local_date") or "") == local_date):
            pb = lp.get("chalkboard_piggyback") if isinstance(lp.get("chalkboard_piggyback"), Mapping) else {}
            if bool(pb.get("accepted")):
                cand_pb = _strip_so(str(pb.get("text_cn") or lp.get("chalkboard_line") or "")).strip()[:28]
                if cand_pb and not _is_forget_blocked_safe(rlf_mod, barrier, cand_pb, ()):
                    chalkboard_line = cand_pb

    if not chalkboard_line:
        raw_lines = sheet.get("chalkboard_lines") if isinstance(sheet.get("chalkboard_lines"), list) else []
        for ln in raw_lines:
            cand = _strip_so(str(ln or "")).strip()[:36]
            if cand and not _is_forget_blocked_safe(rlf_mod, barrier, cand, ()):
                chalkboard_line = cand
                break

    cf = lt_snap.get("chalkboard_and_favors") if isinstance(lt_snap.get("chalkboard_and_favors"), Mapping) else {}
    if not chalkboard_line:
        diner_sp = _strip_so(str(cf.get("diner_special") or "")).strip()[:28]
        if diner_sp and not _is_forget_blocked_safe(rlf_mod, barrier, diner_sp, ()):
            chalkboard_line = diner_sp

    chalk_display = chalkboard_line
    rain_smudged = False
    if chalkboard_line and _wd_mod is not None:
        try:
            sieved = _wd_mod.sieve_chalk_text(chalkboard_line, weather=weather, fallback_cn=chalkboard_line)
            chalk_display = str(sieved.get("display_smudged_cn") or chalkboard_line)
            rain_smudged = bool(sieved.get("rain_smudged"))
        except Exception:
            pass

    chalk_crossed = _strip_so(
        str(lt_snap.get("chalkboard_crossed_out") or cf.get("chalkboard_crossed_out") or "")
    ).strip()[:48]
    if chalk_crossed and _is_forget_blocked_safe(rlf_mod, barrier, chalk_crossed, ("chalkboard_crossed_out",)):
        chalk_crossed = ""

    # Open thread: prefer regular open_thread -> planned errand -> lived echo fuel (all barrier-filtered).
    open_thread = ""
    raw_regs = lt_snap.get("regulars")
    reg_iter: list[Mapping[str, Any]] = []
    if isinstance(raw_regs, Mapping):
        reg_iter = [v for v in raw_regs.values() if isinstance(v, Mapping)]
    elif isinstance(raw_regs, list):
        reg_iter = [v for v in raw_regs if isinstance(v, Mapping)]
    for reg in reg_iter:
        raw_ot = reg.get("open_thread")
        if isinstance(raw_ot, str) and raw_ot.strip():
            cand_ot = _strip_so(raw_ot.strip())[:64]
            if cand_ot and not _is_forget_blocked_safe(rlf_mod, barrier, reg, (reg.get("regular_id"), cand_ot)):
                open_thread = cand_ot
                break
    if not open_thread:
        errands = sheet.get("planned_errands") if isinstance(sheet.get("planned_errands"), list) else []
        for er in errands:
            if not isinstance(er, Mapping):
                continue
            cand_er = _strip_so(str(er.get("title_cn") or er.get("summary_cn") or "")).strip()[:64]
            if cand_er and not _is_forget_blocked_safe(rlf_mod, barrier, er, (er.get("errand_id"), cand_er)):
                open_thread = cand_er
                break
    if not open_thread:
        echo_fuel = wd_snap.get("lived_echo_fuel") if isinstance(wd_snap.get("lived_echo_fuel"), Mapping) else {}
        for ec in echo_fuel.get("all_echoes") or []:
            if not isinstance(ec, Mapping):
                continue
            cand_ec = _strip_so(str(ec.get("echo_line_cn") or "")).strip()[:64]
            if cand_ec and not _is_forget_blocked_safe(rlf_mod, barrier, ec, (ec.get("source_id"), cand_ec)):
                open_thread = cand_ec
                break

    # Ferry & dusk sodium lamps summary
    ferry_and_lamps_out: dict[str, Any] = {}
    fl_raw = lt_snap.get("ferry_and_lamps") if isinstance(lt_snap.get("ferry_and_lamps"), Mapping) else {}
    if fl_raw:
        ft = fl_raw.get("ferry_timetable") if isinstance(fl_raw.get("ferry_timetable"), Mapping) else {}
        zones = fl_raw.get("zones") if isinstance(fl_raw.get("zones"), Mapping) else {}
        low_alley = zones.get("low_alley") if isinstance(zones.get("low_alley"), Mapping) else {}
        flick = fl_raw.get("flickering_alley_tail_lamp") if isinstance(fl_raw.get("flickering_alley_tail_lamp"), Mapping) else {}
        status_note = _strip_so(str(ft.get("status_note_cn") or "")).strip()[:72]
        if status_note and _is_forget_blocked_safe(rlf_mod, barrier, status_note, ()):
            status_note = ""
        ferry_and_lamps_out = {
            "schedule_minutes": list(ft.get("schedule_minutes") or [0, 30]),
            "service_window": str(ft.get("service_window") or "06:00-18:30"),
            "boarding_now": bool(ft.get("boarding_now")),
            "prep_whistle_active": bool(ft.get("prep_whistle_active")),
            "missed_boat": bool(ft.get("missed_boat")),
            "next_departure_minutes": ft.get("next_departure_minutes"),
            "last_ferry_three_whistles": bool(ft.get("last_ferry_three_whistles")),
            "status_note_cn": status_note,
            "total_lit_ratio": float(fl_raw.get("total_lit_ratio") or 0.0),
            "low_alley_state": str(low_alley.get("state") or "off"),
            "flickering_now": bool(flick.get("flickering_now")),
        }

    # Regular cross-spot movements / walk summary
    regular_walk_out: dict[str, Any] = {}
    rm_raw = lt_snap.get("regular_movements") if isinstance(lt_snap.get("regular_movements"), Mapping) else {}
    if rm_raw:
        active_errands_clean: list[dict[str, Any]] = []
        for ae in rm_raw.get("active_errands") or []:
            if not isinstance(ae, Mapping):
                continue
            if _is_forget_blocked_safe(rlf_mod, barrier, ae, (ae.get("regular_id"), ae.get("name_cn"))):
                continue
            active_errands_clean.append(
                {
                    "regular_id": str(ae.get("regular_id") or "")[:32],
                    "name_cn": _strip_so(str(ae.get("name_cn") or "")).strip()[:24],
                    "phase": str(ae.get("phase") or "")[:24],
                    "current_node": str(ae.get("current_node") or "")[:32],
                    "wooden_sign_cn": _strip_so(str(ae.get("wooden_sign_cn") or "")).strip()[:64],
                }
            )
        by_reg = rm_raw.get("by_regular") if isinstance(rm_raw.get("by_regular"), Mapping) else {}
        primary_reg: Optional[Mapping[str, Any]] = None
        if active_errands_clean:
            primary_reg = active_errands_clean[0]
        else:
            for rid, rinfo in by_reg.items():
                if isinstance(rinfo, Mapping) and not _is_forget_blocked_safe(rlf_mod, barrier, rinfo, (rid,)):
                    primary_reg = rinfo
                    break
        summary_walk = ""
        if active_errands_clean:
            a0 = active_errands_clean[0]
            summary_walk = f"{a0['name_cn']}外出办事({a0['current_node']})"
            if a0["wooden_sign_cn"]:
                summary_walk = f"{summary_walk}：{a0['wooden_sign_cn'][:32]}"
        elif isinstance(primary_reg, Mapping):
            nm = _strip_so(str(primary_reg.get("name_cn") or "")).strip()[:20]
            nd = str(primary_reg.get("current_node") or "shop")[:24]
            if nm:
                summary_walk = f"{nm}正在店里({nd})"
        regular_walk_out = {
            "in_transit": bool(active_errands_clean),
            "active_count": len(active_errands_clean),
            "active_errands": active_errands_clean[:3],
            "shop_openings_count": len(rm_raw.get("shop_openings") or {}) if isinstance(rm_raw.get("shop_openings"), Mapping) else 0,
            "summary_cn": summary_walk[:72],
        }

    return {
        "available": bool(chalkboard_line or ferry_and_lamps_out or regular_walk_out or wd_snap.get("state_exists")),
        "state_exists": bool(wd_snap.get("state_exists")),
        "barrier_fail_closed": False,
        "smoke_knob": smoke_knob,
        "chalkboard_line": chalkboard_line,
        "chalkboard_display_cn": chalk_display,
        "chalkboard_crossed_out": chalk_crossed,
        "rain_smudged": rain_smudged,
        "open_thread": open_thread,
        "ferry_and_lamps": ferry_and_lamps_out,
        "regular_walk": regular_walk_out,
        "is_quiet_day": bool(calm_gate.get("is_quiet_day")),
        "weather_veto_active": bool(weather_veto.get("active")),
        "weather": weather,
        "zero_write": True,
        "llm_calls": 0,
    }


def _read_town_livelihood_summary_zero_write(
    day_root: Optional[Path],
    *,
    now_iso: str = "",
    _barrier_pair: Optional[tuple[Optional[Any], Mapping[str, Any]]] = None,
    _resolved_root: Optional[Path] = None,
) -> dict[str, Any]:
    """Zero-write, symlink-safe, Forget-Barrier fail_closed reader for Ch.129 gentle livelihoods."""

    def _empty_livelihood(*, fail_closed: bool = False, reason: str = "") -> dict[str, Any]:
        out: dict[str, Any] = {
            "available": False,
            "state_exists": False,
            "barrier_fail_closed": bool(fail_closed),
            "deadline_pressure": False,
            "missed_day_penalty": 0,
            "coin_reward_for_courtesies": 0,
            "royalty_count": 0,
            "royalty_total_cents": 0,
            "latest_royalty_cn": "",
            "consignment_count": 0,
            "consignment_sold_count": 0,
            "consignment_total_cents": 0,
            "latest_consignment_cn": "",
            "trade_in_count": 0,
            "trade_in_reshelf_ready_count": 0,
            "trade_in_total_cents": 0,
            "latest_trade_in_cn": "",
            "active_courtesies_count": 0,
            "active_courtesies": [],
            "total_gentle_earned_cents": 0,
            "pills_cn": [],
            "summary_cn": "",
            "zero_write": True,
            "llm_calls": 0,
        }
        if reason:
            out["reason_code"] = reason
        return out

    if day_root is None:
        return _empty_livelihood()
    resolved_root = _resolved_root if _resolved_root is not None else _resolve_day_root(day_root)
    if _has_symlink_in_rel_path(day_root, "world", "v05_town_livelihood.json", _resolved_root=resolved_root):
        return _empty_livelihood(fail_closed=True, reason="UNSAFE_SYMLINK")

    if _barrier_pair is not None:
        _rlf_mod, barrier = _barrier_pair
    else:
        _rlf_mod, barrier = _load_forget_barrier_fail_closed_zero_write(resolved_root)
    if bool(barrier.get("fail_closed")):
        return _empty_livelihood(
            fail_closed=True,
            reason=str(barrier.get("integrity_code") or "FORGET_BARRIER_FAIL_CLOSED"),
        )

    if not _is_regular_file(resolved_root / "world" / "v05_town_livelihood.json"):
        return _empty_livelihood()

    try:
        from components.world.scripts import v05_town_livelihood as _tl_mod
    except Exception:
        try:
            import v05_town_livelihood as _tl_mod  # type: ignore[no-redef]
        except Exception:
            return _empty_livelihood()

    try:
        snap = _tl_mod.read_town_livelihood_zero_write(resolved_root, now_iso=now_iso or None)
    except Exception:
        return _empty_livelihood()

    if not isinstance(snap, Mapping):
        return _empty_livelihood()
    if bool(snap.get("barrier_fail_closed")):
        return _empty_livelihood(
            fail_closed=True,
            reason=str(snap.get("reason_code") or "FORGET_BARRIER_FAIL_CLOSED"),
        )

    royalties = [r for r in (snap.get("royalty_payouts") or []) if isinstance(r, Mapping)]
    consignments = [c for c in (snap.get("consignments") or []) if isinstance(c, Mapping)]
    trade_ins = [t for t in (snap.get("trade_ins") or []) if isinstance(t, Mapping)]
    courtesies = [k for k in (snap.get("town_courtesies") or []) if isinstance(k, Mapping)]

    active_courtesies: list[dict[str, Any]] = []
    for krow in courtesies:
        eff_st = str(krow.get("effective_status") or krow.get("status") or "")
        rem_u = _safe_int(krow.get("remaining_uses"), 0)
        if eff_st == "active" and rem_u > 0:
            active_courtesies.append(
                {
                    "courtesy_id": str(krow.get("courtesy_id") or "")[:48],
                    "courtesy_kind": str(krow.get("courtesy_kind") or "")[:40],
                    "label_cn": _strip_so(str(krow.get("label_cn") or krow.get("item_title_cn") or krow.get("courtesy_kind") or "")).strip()[:32],
                    "coin_reward": 0,
                }
            )

    summary = snap.get("summary") if isinstance(snap.get("summary"), Mapping) else {}
    royalty_total = _safe_int(summary.get("royalty_total_cents"), 0)
    consign_total = _safe_int(summary.get("consignment_total_cents"), 0)
    trade_total = _safe_int(summary.get("trade_in_total_cents"), 0)
    total_earned = _safe_int(summary.get("total_gentle_earned_cents"), royalty_total + consign_total + trade_total)

    pills_cn: list[str] = []
    latest_royalty_cn = ""
    if royalties:
        r_last = royalties[-1]
        r_title = _strip_so(str(r_last.get("booklet_title_cn") or r_last.get("booklet_id") or "手稿小册")).strip()[:20]
        latest_royalty_cn = f"稿费信封：{r_title}"
        pills_cn.append("稿费信封")

    consign_sold_count = sum(
        1 for c in consignments if str(c.get("status") or "").lower() == "sold" or _safe_int(c.get("amount_cents"), 0) > 0
    )
    latest_consignment_cn = ""
    if consignments:
        c_last = consignments[-1]
        c_title = _strip_so(str(c_last.get("title_cn") or c_last.get("greeting_cn") or "明信片")).strip()[:18]
        latest_consignment_cn = f"书店寄卖木盒：{c_title}"
        pills_cn.append("书店寄卖木盒")

    reshelf_ready_count = sum(1 for t in trade_ins if bool(t.get("reshelf_ready")))
    latest_trade_in_cn = ""
    if trade_ins:
        t_last = trade_ins[-1]
        t_title = _strip_so(str(t_last.get("title_cn") or t_last.get("item_id") or "旧物")).strip()[:18]
        latest_trade_in_cn = f"旧物置换回音：{t_title}"
        pills_cn.append("旧物置换回音")

    summary_parts = [p for p in (latest_royalty_cn, latest_consignment_cn, latest_trade_in_cn) if p]
    if not summary_parts and active_courtesies:
        summary_parts.append(f"街坊心意：{active_courtesies[0]['label_cn']}")

    state_exists = bool(snap.get("state_exists"))
    return {
        "available": bool(state_exists and (royalties or consignments or trade_ins or active_courtesies)),
        "state_exists": state_exists,
        "barrier_fail_closed": False,
        "deadline_pressure": False,
        "missed_day_penalty": 0,
        "coin_reward_for_courtesies": 0,
        "royalty_count": len(royalties),
        "royalty_total_cents": royalty_total,
        "latest_royalty_cn": latest_royalty_cn,
        "consignment_count": len(consignments),
        "consignment_sold_count": consign_sold_count,
        "consignment_total_cents": consign_total,
        "latest_consignment_cn": latest_consignment_cn,
        "trade_in_count": len(trade_ins),
        "trade_in_reshelf_ready_count": reshelf_ready_count,
        "trade_in_total_cents": trade_total,
        "latest_trade_in_cn": latest_trade_in_cn,
        "active_courtesies_count": len(active_courtesies),
        "active_courtesies": active_courtesies[:4],
        "total_gentle_earned_cents": total_earned,
        "pills_cn": pills_cn,
        "summary_cn": "；".join(summary_parts)[:80],
        "zero_write": True,
        "llm_calls": 0,
    }


def _read_moving_carton_unpack_cue_zero_write(
    day_root: Optional[Path],
    *,
    now_dt: datetime,
    _barrier_pair: Optional[tuple[Optional[Any], Mapping[str, Any]]] = None,
    _resolved_root: Optional[Path] = None,
) -> dict[str, Any]:
    """Zero-write, symlink-safe, Forget-Barrier fail_closed reader for Days 1-2 post-relocation moving carton cue."""

    def _empty_carton(*, fail_closed: bool = False, reason: str = "") -> dict[str, Any]:
        out: dict[str, Any] = {
            "active": False,
            "barrier_fail_closed": bool(fail_closed),
            "relocation_day": None,
            "in_days_1_2_window": False,
            "unpacked_remaining": 0,
            "origin_town_cn": "",
            "next_item_cn": "",
            "carton_id": "",
            "cue_cn": "",
            "zero_write": True,
            "llm_calls": 0,
        }
        if reason:
            out["reason_code"] = reason
        return out

    if day_root is None:
        return _empty_carton()
    resolved_root = _resolved_root if _resolved_root is not None else _resolve_day_root(day_root)
    if _has_symlink_in_rel_path(day_root, "world", "v05_home_craft.json", _resolved_root=resolved_root) or _has_symlink_in_rel_path(
        day_root, "life", "move_history.json", _resolved_root=resolved_root
    ):
        return _empty_carton(fail_closed=True, reason="UNSAFE_SYMLINK")

    if _barrier_pair is not None:
        rlf_mod, barrier = _barrier_pair
    else:
        rlf_mod, barrier = _load_forget_barrier_fail_closed_zero_write(resolved_root)
    if bool(barrier.get("fail_closed")):
        return _empty_carton(
            fail_closed=True,
            reason=str(barrier.get("integrity_code") or "FORGET_BARRIER_FAIL_CLOSED"),
        )

    hc_path = resolved_root / "world" / "v05_home_craft.json"
    if not _is_regular_file(hc_path):
        return _empty_carton()

    hc_snap: Optional[Mapping[str, Any]] = None
    try:
        from components.world.scripts import v05_home_craft_engine as _hc_mod
        hc_snap = _hc_mod.read_home_craft_snapshot(resolved_root, now_iso=now_dt.replace(microsecond=0).isoformat())
    except Exception:
        hc_snap = _read_json_readonly(hc_path)

    if not isinstance(hc_snap, Mapping):
        return _empty_carton()
    if bool(hc_snap.get("barrier_fail_closed")) or bool(hc_snap.get("forget_barrier_fail_closed")):
        return _empty_carton(fail_closed=True, reason="FORGET_BARRIER_FAIL_CLOSED")

    mc = hc_snap.get("moving_carton") if isinstance(hc_snap.get("moving_carton"), Mapping) else {}
    cartons = mc.get("cartons") if isinstance(mc.get("cartons"), list) else []
    if not cartons:
        return _empty_carton()

    # Optional fallback relocation timestamp from life/move_history.json
    move_hist_dt: Optional[datetime] = None
    mh_path = resolved_root / "life" / "move_history.json"
    if _is_regular_file(mh_path):
        mh_doc = _read_json_readonly(mh_path)
        if isinstance(mh_doc, Mapping):
            snaps = mh_doc.get("former_town_snapshots") or mh_doc.get("moves") or []
            if isinstance(snaps, list) and snaps:
                last_mv = snaps[-1]
                if isinstance(last_mv, Mapping):
                    for k_ts in ("relocated_at", "archived_at", "moved_at", "created_at"):
                        parsed_mv = _parse_iso_strict(last_mv.get(k_ts))
                        if parsed_mv is not None:
                            move_hist_dt = parsed_mv
                            break

    unpacked_remaining = 0
    origin_town_cn = ""
    next_item_cn = ""
    carton_id = ""
    ref_move_dt: Optional[datetime] = None

    for carton in cartons:
        if not isinstance(carton, Mapping):
            continue
        if _is_forget_blocked_safe(rlf_mod, barrier, carton, (carton.get("carton_id"), carton.get("origin_town_cn"))):
            continue
        if str(carton.get("status") or "").strip().upper() == "ALL_SETTLED":
            continue
        c_items = carton.get("items") if isinstance(carton.get("items"), list) else []
        for it in c_items:
            if not isinstance(it, Mapping) or bool(it.get("unpacked")):
                continue
            if _is_forget_blocked_safe(rlf_mod, barrier, it, (it.get("item_id"), it.get("label_cn"))):
                continue
            unpacked_remaining += 1
            if not next_item_cn:
                next_item_cn = _strip_so(str(it.get("label_cn") or "")).strip()[:20]
        if unpacked_remaining > 0 and not carton_id:
            carton_id = str(carton.get("carton_id") or "")[:48]
            origin_town_cn = _strip_so(str(carton.get("origin_town_cn") or "")).strip()[:20]
            for k_ts in ("relocated_at", "arrived_at", "packed_at", "created_at"):
                parsed_c = _parse_iso_strict(carton.get(k_ts))
                if parsed_c is not None:
                    ref_move_dt = parsed_c
                    break

    if unpacked_remaining <= 0:
        return _empty_carton()

    eff_dt = ref_move_dt or move_hist_dt
    if eff_dt is not None:
        delta_days = (now_dt.date() - eff_dt.date()).days
        relocation_day = delta_days + 1 if delta_days >= 0 else 0
        in_window = 0 <= delta_days <= 1
    else:
        relocation_day = 1
        in_window = True

    active = bool(unpacked_remaining > 0 and in_window)
    cue_cn = ""
    if active:
        item_tail = f"（如{next_item_cn}）" if next_item_cn else ""
        cue_cn = f"搬来第{relocation_day}天，玄关纸箱还有{unpacked_remaining}件旧物待拆{item_tail}"[:64]

    return {
        "active": active,
        "barrier_fail_closed": False,
        "relocation_day": relocation_day,
        "in_days_1_2_window": in_window,
        "unpacked_remaining": unpacked_remaining,
        "origin_town_cn": origin_town_cn,
        "next_item_cn": next_item_cn,
        "carton_id": carton_id,
        "cue_cn": cue_cn,
        "zero_write": True,
        "llm_calls": 0,
    }


def _read_ch111_ch112_cues_zero_write(
    day_root: Optional[Path],
    *,
    now_iso: str = "",
    _barrier_pair: Optional[tuple[Optional[Any], Mapping[str, Any]]] = None,
    _resolved_root: Optional[Path] = None,
) -> dict[str, Any]:
    """Zero-write, symlink-safe, Forget-Barrier fail_closed reader for Ch.111 matter & Ch.112 lunar/pulse/pitfall cues."""

    def _empty_cues(*, fail_closed: bool = False, reason: str = "") -> dict[str, Any]:
        out: dict[str, Any] = {
            "available": False,
            "barrier_fail_closed": bool(fail_closed),
            "ch111_matter_reactions": [],
            "lunar_and_conch": {},
            "daily_distant_pulse": {},
            "pitfall_map_notes": [],
            "weekly_evidence_chain": {},
            "summary_cues_cn": [],
            "zero_write": True,
            "llm_calls": 0,
        }
        if reason:
            out["reason_code"] = reason
        return out

    if day_root is None:
        return _empty_cues()

    resolved_root = _resolved_root if _resolved_root is not None else _resolve_day_root(day_root)
    for rel in (
        ("world", "v08_matter_space.json"),
        ("world", "v05_home_craft.json"),
        ("world", "v04_neighborhood_state.json"),
    ):
        if _has_symlink_in_rel_path(day_root, *rel, _resolved_root=resolved_root):
            return _empty_cues(fail_closed=True, reason="UNSAFE_SYMLINK")

    if _barrier_pair is not None:
        rlf_mod, barrier = _barrier_pair
    else:
        rlf_mod, barrier = _load_forget_barrier_fail_closed_zero_write(resolved_root)
    if bool(barrier.get("fail_closed")):
        return _empty_cues(
            fail_closed=True,
            reason=str(barrier.get("integrity_code") or "FORGET_BARRIER_FAIL_CLOSED"),
        )

    reactions: list[dict[str, Any]] = []
    matter_path = resolved_root / "world" / "v08_matter_space.json"
    if _is_regular_file(matter_path):
        raw_matter_doc = _read_json_readonly(matter_path)
        raw_matter_map = (
            raw_matter_doc.get("matter_objects")
            if isinstance(raw_matter_doc, Mapping) and isinstance(raw_matter_doc.get("matter_objects"), Mapping)
            else {}
        )
        try:
            from components.world.scripts import v08_universal_matter as _matter_mod
            m_view = _matter_mod.read_matter_space_view(
                resolved_root, actor_side="partner", now_iso=now_iso or None
            )
        except Exception:
            m_view = None
        if isinstance(m_view, Mapping):
            raw_objs = m_view.get("objects")
            obj_list: list[Mapping[str, Any]] = []
            if isinstance(raw_objs, Mapping):
                obj_list = [v for v in raw_objs.values() if isinstance(v, Mapping)]
            elif isinstance(raw_objs, list):
                obj_list = [v for v in raw_objs if isinstance(v, Mapping)]
            by_id = {str(o.get("object_id") or ""): o for o in obj_list if o.get("object_id")}

            for obj in obj_list:
                oid = str(obj.get("object_id") or "")
                lbl = _strip_so(str(obj.get("label_cn") or obj.get("label") or oid or "物件")).strip()[:20]
                if _is_forget_blocked_safe(rlf_mod, barrier, obj, (oid, lbl)):
                    continue
                if str(obj.get("note_legibility") or "") == "smudged":
                    kind_r = "mug_mini_iron_smudge" if bool(obj.get("heat_smudged")) else "condensation_smudged"
                    reactions.append(
                        {
                            "reaction_kind": kind_r,
                            "object_id": oid,
                            "label_cn": lbl,
                            "cue_cn": f"{lbl}上的字迹被水汽晕花了一些",
                        }
                    )
                if bool(obj.get("paper_like")) and str(obj.get("posture_tag") or "") == "neat":
                    reactions.append(
                        {
                            "reaction_kind": "mug_mini_iron",
                            "object_id": oid,
                            "label_cn": lbl,
                            "cue_cn": f"折纸{lbl}被热杯底压得平整舒展",
                        }
                    )
                raw_obj = raw_matter_map.get(oid) if isinstance(raw_matter_map.get(oid), Mapping) else {}
                if obj.get("last_breeze_flip_at") or raw_obj.get("last_breeze_flip_at"):
                    rm = obj.get("reading_mark") if isinstance(obj.get("reading_mark"), Mapping) else {}
                    pg = rm.get("page")
                    pg_txt = f"到第{pg}页" if isinstance(pg, int) and not isinstance(pg, bool) else ""
                    reactions.append(
                        {
                            "reaction_kind": "breeze_page_flipped",
                            "object_id": oid,
                            "label_cn": lbl,
                            "cue_cn": f"窗边穿堂风把《{lbl}》吹翻{pg_txt}",
                        }
                    )
                if (
                    bool(obj.get("paper_like"))
                    and str(obj.get("posture_tag") or "") == "folded"
                    and str(obj.get("moisture") or "") == "wet"
                    and obj.get("parent_id")
                ):
                    par = by_id.get(str(obj.get("parent_id")))
                    if isinstance(par, Mapping) and str(par.get("moisture") or "") == "dry":
                        p_lbl = _strip_so(str(par.get("label_cn") or par.get("label") or "鞋包")).strip()[:16]
                        reactions.append(
                            {
                                "reaction_kind": "flyer_dehumidifier",
                                "object_id": oid,
                                "label_cn": lbl,
                                "cue_cn": f"塞在{p_lbl}里的纸团吸潮变湿，里头已经干爽",
                            }
                        )
                if len(reactions) >= 6:
                    break

    lunar_out: dict[str, Any] = {}
    pulse_out: dict[str, Any] = {}
    pitfall_out: list[dict[str, Any]] = []
    weekly_out: dict[str, Any] = {}
    hc_exists = _is_regular_file(resolved_root / "world" / "v05_home_craft.json")
    nb_exists = _is_regular_file(resolved_root / "world" / "v04_neighborhood_state.json")
    hc_snap: Optional[Mapping[str, Any]] = None
    if hc_exists or nb_exists:
        try:
            from components.world.scripts import v05_home_craft_engine as _hc_mod
            hc_snap = _hc_mod.read_home_craft_snapshot(resolved_root, now_iso=now_iso or None)
        except Exception:
            hc_snap = None
    else:
        try:
            from components.world.scripts import v05_home_craft_engine as _hc_mod
            lp_fast = _hc_mod.compute_true_lunar_phase_zero_write(now_iso or None)
            dp_fast = _hc_mod.compute_theme_distant_pulse_zero_write(now_iso or None)
            hc_snap = {"lunar_pulse": lp_fast, "distant_pulse": dp_fast, "pitfall_map_notes": [], "weekly_evidence_chain": {}}
        except Exception:
            hc_snap = None

    if isinstance(hc_snap, Mapping):
        if bool(hc_snap.get("barrier_fail_closed")) or bool(hc_snap.get("forget_barrier_fail_closed")):
            return _empty_cues(fail_closed=True, reason="FORGET_BARRIER_FAIL_CLOSED")

        lp = hc_snap.get("lunar_pulse") if isinstance(hc_snap.get("lunar_pulse"), Mapping) else {}
        if lp:
            lunar_out = {
                "phase_label_cn": _strip_so(str(lp.get("phase_label_cn") or "")).strip()[:16],
                "is_full_moon": bool(lp.get("is_full_moon")),
                "floor_moonbeam_visible": bool(lp.get("floor_moonbeam_visible")),
                "floor_moonbeam_hint_cn": _strip_so(str(lp.get("floor_moonbeam_hint_cn") or "")).strip()[:48],
                "low_tide_white_conch_available": bool(lp.get("low_tide_white_conch_available")),
                "shore_hint_cn": _strip_so(str(lp.get("shore_hint_cn") or "")).strip()[:48],
            }

        dp = hc_snap.get("distant_pulse") if isinstance(hc_snap.get("distant_pulse"), Mapping) else {}
        if dp:
            pulse_out = {
                "active": bool(dp.get("active")),
                "theme": str(dp.get("theme") or "")[:24],
                "pulse_id": str(dp.get("pulse_id") or "")[:36],
                "target_hhmm": str(dp.get("target_hhmm") or "")[:8],
                "audible": bool(dp.get("audible")),
                "teacup_concentric_ripple": bool(dp.get("teacup_concentric_ripple")),
                "scene_note_cn": _strip_so(str(dp.get("scene_note_cn") or "")).strip()[:48],
            }

        for pn in (hc_snap.get("pitfall_map_notes") or [])[-4:]:
            if not isinstance(pn, Mapping):
                continue
            if _is_forget_blocked_safe(rlf_mod, barrier, pn, (pn.get("note_id"), pn.get("place_id"), pn.get("note_cn"))):
                continue
            pitfall_out.append(
                {
                    "note_id": str(pn.get("note_id") or "")[:36],
                    "place_id": str(pn.get("place_id") or "")[:36],
                    "note_cn": _strip_so(str(pn.get("note_cn") or "")).strip()[:64],
                    "color_mode": str(pn.get("color_mode") or "")[:24],
                    "color_label_cn": _strip_so(str(pn.get("color_label_cn") or "")).strip()[:20],
                    "sketch_icon": str(pn.get("sketch_icon") or "")[:20],
                }
            )

        wec = hc_snap.get("weekly_evidence_chain") if isinstance(hc_snap.get("weekly_evidence_chain"), Mapping) else {}
        if wec and not bool(wec.get("fail_closed")):
            stops = [s for s in (wec.get("stops") or []) if isinstance(s, Mapping)]
            active_stop = next((s for s in stops if bool(s.get("active_now"))), None)
            active_clue = ""
            if isinstance(active_stop, Mapping):
                cand_cl = _strip_so(str(active_stop.get("clue_cn") or "")).strip()[:72]
                if cand_cl and not _is_forget_blocked_safe(rlf_mod, barrier, active_stop, (active_stop.get("place_id"), cand_cl)):
                    active_clue = cand_cl
            weekly_out = {
                "week_key": str(wec.get("week_key") or "")[:16],
                "stop_count": len(stops),
                "active_stop_place_id": wec.get("active_stop_place_id"),
                "active_clue_cn": active_clue,
            }

    summary_cues: list[str] = []
    for r in reactions[:2]:
        if r.get("cue_cn"):
            summary_cues.append(str(r["cue_cn"]))
    if lunar_out.get("floor_moonbeam_visible") and lunar_out.get("floor_moonbeam_hint_cn"):
        summary_cues.append(str(lunar_out["floor_moonbeam_hint_cn"]))
    elif lunar_out.get("low_tide_white_conch_available") and lunar_out.get("shore_hint_cn"):
        summary_cues.append(str(lunar_out["shore_hint_cn"]))
    if pulse_out.get("active") and pulse_out.get("scene_note_cn"):
        summary_cues.append(str(pulse_out["scene_note_cn"]))
    if pitfall_out:
        summary_cues.append(f"手绘踩坑笔记：{pitfall_out[-1]['note_cn']}")

    return {
        "available": bool(reactions or lunar_out or pulse_out or pitfall_out or weekly_out),
        "barrier_fail_closed": False,
        "ch111_matter_reactions": reactions,
        "lunar_and_conch": lunar_out,
        "daily_distant_pulse": pulse_out,
        "pitfall_map_notes": pitfall_out,
        "weekly_evidence_chain": weekly_out,
        "summary_cues_cn": summary_cues[:4],
        "zero_write": True,
        "llm_calls": 0,
    }


def _read_partner_reality_sendoff_zero_write(
    day_root: Optional[Path],
    *,
    now_iso: str = "",
    _barrier_pair: Optional[tuple[Optional[Any], Mapping[str, Any]]] = None,
    _resolved_root: Optional[Path] = None,
) -> dict[str, Any]:
    """Zero-write, symlink-safe, Forget-Barrier fail_closed reader for Ch.96 reality send-off calm state."""

    def _inactive(*, fail_closed: bool = False, reason: str = "") -> dict[str, Any]:
        out: dict[str, Any] = {
            "active": False,
            "state": "inactive",
            "category": "",
            "matched_cue_cn": "",
            "cue_label_cn": "",
            "calm_note_cn": "",
            "excerpt_cn": "",
            "guilt_score": 0,
            "zero_guilt": True,
            "countdown_active": False,
            "nagging_enabled": False,
            "absence_penalty": 0,
            "recorded_at": "",
            "barrier_fail_closed": bool(fail_closed),
            "zero_write": True,
            "llm_calls": 0,
        }
        if reason:
            out["reason_code"] = reason
        return out

    if day_root is None:
        return _inactive()
    resolved_root = _resolved_root if _resolved_root is not None else _resolve_day_root(day_root)
    if _has_symlink_in_rel_path(day_root, "memory", "v09_chat_turn_extractor_state.json", _resolved_root=resolved_root):
        return _inactive(fail_closed=True, reason="UNSAFE_SYMLINK")

    if _barrier_pair is not None:
        _rlf_mod, barrier = _barrier_pair
    else:
        _rlf_mod, barrier = _load_forget_barrier_fail_closed_zero_write(resolved_root)
    if bool(barrier.get("fail_closed")):
        return _inactive(
            fail_closed=True,
            reason=str(barrier.get("integrity_code") or "FORGET_BARRIER_FAIL_CLOSED"),
        )

    if not _is_regular_file(resolved_root / "memory" / "v09_chat_turn_extractor_state.json"):
        return _inactive()

    try:
        from components.life.scripts import v09_chat_turn_extractor as _ext_mod
    except Exception:
        try:
            import v09_chat_turn_extractor as _ext_mod  # type: ignore[no-redef]
        except Exception:
            return _inactive()

    try:
        res = _ext_mod.read_partner_reality_sendoff_zero_write(resolved_root, now_iso=now_iso or None)
        if isinstance(res, Mapping):
            return dict(res)
    except Exception:
        pass
    return _inactive()


def plan_morning_world_director_zero_llm(
    day_root: Path | str,
    now_iso: Optional[str] = None,
    *,
    weather: Optional[str] = None,
    weather_changed: bool = False,
) -> Optional[dict[str, Any]]:
    """Beat-1/Morning deterministic WorldDirector hook (`llm_calls == 0`, symlink-safe, idempotent per day)."""
    if day_root is None:
        return None
    raw_root = Path(str(day_root)).expanduser()
    if _has_symlink_in_rel_path(raw_root, "world", "v05_world_director.json"):
        return None
    resolved_root = _resolve_day_root(raw_root)
    now_dt = _parse_now(now_iso)
    eff_iso = now_dt.replace(microsecond=0).isoformat()
    local_date = now_dt.date().isoformat()

    try:
        from components.world.scripts import v05_world_director as _wd_mod
    except Exception:
        try:
            import v05_world_director as _wd_mod  # type: ignore[no-redef]
        except Exception:
            return None

    target = _wd_mod.director_state_path(resolved_root)
    if _is_regular_file(target):
        existing = _read_json_readonly(target)
        if isinstance(existing, Mapping):
            ds = existing.get("daily_sheet") if isinstance(existing.get("daily_sheet"), Mapping) else {}
            stored_date = str(ds.get("local_date") or "").strip()
            stored_w = str(ds.get("weather") or "").strip().lower()
            req_w = str(weather or "").strip().lower().replace(" ", "_")
            if stored_date == local_date and (not weather_changed or not req_w or stored_w == req_w):
                return None

    try:
        snap = _wd_mod.plan_daily_world_sheet_zero_llm(
            resolved_root,
            now_iso=eff_iso,
            weather=weather,
            weather_changed=bool(weather_changed),
        )
    except Exception:
        return None
    return dict(snap) if isinstance(snap, Mapping) else None


def _load_forget_barrier_zero_write(day_root: Path) -> tuple[Optional[Any], Mapping[str, Any]]:
    try:
        from components.life.scripts import v02_representation_lease_forget as _rlf
    except Exception:
        try:
            import v02_representation_lease_forget as _rlf  # type: ignore[no-redef]
        except Exception:
            return None, {}
    try:
        barrier = _rlf.load_unified_forget_barrier_readonly(day_root)
        return _rlf, (barrier if isinstance(barrier, Mapping) else {})
    except Exception:
        return _rlf, {}


def _is_forget_blocked_safe(rlf_mod: Optional[Any], barrier: Mapping[str, Any], entity: Any, extra_ids: tuple[Any, ...] = ()) -> bool:
    if bool(barrier.get("fail_closed")):
        return True
    if rlf_mod is None or not barrier:
        return False
    check_fn = getattr(rlf_mod, "is_entity_forget_blocked", None)
    if not callable(check_fn):
        return False
    try:
        if check_fn(entity, barrier):
            return True
        for raw_id in extra_ids:
            if isinstance(raw_id, str) and raw_id.strip() and check_fn(raw_id.strip(), barrier):
                return True
    except Exception:
        return False
    return False


def _iter_commitment_records(raw_cms: Any) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    if isinstance(raw_cms, Mapping):
        for cid in sorted(str(k) for k in raw_cms.keys()):
            val = raw_cms.get(cid)
            if isinstance(val, Mapping):
                rec = dict(val)
                rec.setdefault("commitment_id", cid)
                rows.append(rec)
    elif isinstance(raw_cms, list):
        for val in raw_cms:
            if isinstance(val, Mapping):
                rows.append(dict(val))
    return rows


def _extract_v04_unfinished_craft_title(nb_doc: Mapping[str, Any]) -> str:
    cb = nb_doc.get("craft_bench")
    if not isinstance(cb, Mapping):
        return ""
    box = cb.get("card_organizer_box") if isinstance(cb.get("card_organizer_box"), Mapping) else cb
    if isinstance(box, Mapping):
        b_step = str(box.get("step") or "").strip().lower()
        is_full_v04_schema = str(nb_doc.get("schema") or "") == "world.v04.neighborhood_living.v1"
        started_prepared = (
            b_step == "prepared"
            and (
                not is_full_v04_schema
                or box.get("updated_at") is not None
                or _safe_int(box.get("dividers_cut"), 0) > 0
                or _safe_int(cb.get("consumed_in_box_units"), 0) > 0
            )
        )
        if b_step in ("divider_cut", "trial_fitted", "in_progress", "active") or started_prepared:
            return str(box.get("name") or box.get("title_cn") or "卡片收纳盒").strip()[:18]
    raw_cards = cb.get("cards")
    card_iter = (
        raw_cards.values()
        if isinstance(raw_cards, Mapping)
        else (raw_cards if isinstance(raw_cards, list) else ())
    )
    for card in card_iter:
        if not isinstance(card, Mapping):
            continue
        if _safe_int(card.get("inscribed_revision"), 0) == 0 and str(card.get("draft_text") or "").strip():
            return str(card.get("title") or "手裁纸卡").strip()[:18]
    return ""


def read_active_prop_affordances_zero_write(
    day_root: Optional[Path],
    now_dt: datetime,
    *,
    limit: int = 6,
    state: Optional[Mapping[str, Any]] = None,
    has_subject_capability: bool = True,
) -> list[dict[str, Any]]:
    """Scan existing Layer 3 niche state files strictly zero-write for salient quiet props."""

    max_items = max(0, int(limit))
    if day_root is None or max_items == 0:
        return []

    resolved_root = _resolve_day_root(day_root)
    raw_root = Path(day_root)
    search_roots = (resolved_root,) if resolved_root == raw_root else (resolved_root, raw_root)
    local_date = now_dt.date().isoformat()

    dl_state: Mapping[str, Any] = {}
    if isinstance(state, Mapping):
        dl_state = state
    else:
        st_path = resolved_root.joinpath(*STATE_REL_PATH)
        loaded_st = _read_json_readonly(st_path)
        if isinstance(loaded_st, Mapping):
            dl_state = loaded_st

    touched_today: set[str] = set()
    if str(dl_state.get("workbench_touched_date") or "") == local_date:
        raw_t = dl_state.get("touched_refs")
        if isinstance(raw_t, list):
            touched_today = {str(x).strip() for x in raw_t if isinstance(x, str) and x.strip()}

    rlf_mod, barrier = _load_forget_barrier_zero_write(resolved_root)

    props: list[dict[str, Any]] = []
    seen_refs: set[str] = set()

    def _add(
        prop_ref: str,
        kind: str,
        summary_cn: str,
        *,
        meta: Optional[Mapping[str, Any]] = None,
    ) -> None:
        if len(props) >= max_items or prop_ref in seen_refs:
            return
        cleaned = _sanitize_text(summary_cn, field=f"prop.{prop_ref}", max_len=60, required=False)
        if not cleaned:
            return
        seen_refs.add(prop_ref)
        entry: dict[str, Any] = {"prop_ref": prop_ref, "kind": kind, "summary_cn": cleaned}
        if isinstance(meta, Mapping) and meta:
            entry["meta"] = copy.deepcopy(dict(meta))
        props.append(entry)

    # 1. Damp/hanging garment in somatic comfort
    for base in search_roots:
        som_path = base / "phone" / "somatic_comfort.json"
        if _is_regular_file(som_path):
            som = _read_json_readonly(som_path)
            if isinstance(som, Mapping):
                garment = som.get("garment") if isinstance(som.get("garment"), Mapping) else {}
                dryness = str(garment.get("dryness") or "").lower()
                g_state = str(garment.get("state") or "").lower()
                if dryness in ("wet", "damp") or g_state == "hang":
                    glbl = str(garment.get("label") or garment.get("garment_id") or "外衣")[:16]
                    _add("somatic:garment", "garment", f"玄关挂着微潮{glbl}待风干")
            break

    # 2. Prodrome / acute_illness / convalescence (+ legacy acute / convalescent)
    ill_phase, _ill_flag = _read_illness_phase_zero_write(day_root)
    if ill_phase in _ILLNESS_PROP_LABELS:
        _add("ecology:illness", "health", _ILLNESS_PROP_LABELS[ill_phase])

    # 3. Arrived / active-window world commitment (canonical npc_commitments_state.json first, legacy fallback)
    if not bool(barrier.get("fail_closed")):
        cm_found_file = False
        for rel in (
            ("world", "npc_commitments_state.json"),
            ("world", "v09_world_commitments.json"),
            ("world", "v09_commitments.json"),
        ):
            for base in search_roots:
                cm_path = base.joinpath(*rel)
                if not _is_regular_file(cm_path):
                    continue
                cm_found_file = True
                cm_doc = _read_json_readonly(cm_path)
                if isinstance(cm_doc, Mapping):
                    for cm in _iter_commitment_records(cm_doc.get("commitments")):
                        if _is_forget_blocked_safe(
                            rlf_mod,
                            barrier,
                            cm,
                            (
                                cm.get("commitment_id"),
                                cm.get("npc_id"),
                                cm.get("venue_id"),
                                cm.get("source_ref"),
                                cm.get("item_id"),
                            ),
                        ):
                            continue
                        st = str(cm.get("state") or cm.get("status") or "").strip().upper()
                        if st in ("ARRIVED_HOLDING", "ACTIVE_WINDOW"):
                            title = str(cm.get("title_cn") or cm.get("item_title_cn") or "店里留意")[:20]
                            _add("world:commitment", "commitment", f"待办留意：{title}")
                            break
                break
            if cm_found_file:
                break

    # 4. Kitchen ready cooked dish
    for base in search_roots:
        soc_path = base / "phone" / "v03_embodied_social.json"
        if _is_regular_file(soc_path):
            soc_doc = _read_json_readonly(soc_path)
            if isinstance(soc_doc, Mapping):
                kitchen = soc_doc.get("kitchen") if isinstance(soc_doc.get("kitchen"), Mapping) else {}
                for dish in kitchen.get("cooked_dishes") or []:
                    if not isinstance(dish, Mapping):
                        continue
                    if bool(dish.get("spoiled")) or str(dish.get("status") or "") in ("empty", "discarded"):
                        continue
                    try:
                        rem = int(dish.get("portions_remaining") or 0)
                    except (TypeError, ValueError):
                        rem = 0
                    if rem > 0:
                        d_title = str(dish.get("title") or "热菜热饮")[:18]
                        _add("kitchen:dish", "kitchen", f"厨房留着{d_title}")
                        break
            break

    # 5. Active pending favor in emotional tension (Ch.44 asking_domain/asking_partner + legacy fallback)
    for base in search_roots:
        et_path = base / "phone" / "emotional_tension.json"
        if _is_regular_file(et_path):
            et_doc = _read_json_readonly(et_path)
            if isinstance(et_doc, Mapping):
                ask_dom = et_doc.get("asking_domain") if isinstance(et_doc.get("asking_domain"), Mapping) else {}
                ask_prt = et_doc.get("asking_partner") if isinstance(et_doc.get("asking_partner"), Mapping) else {}
                open_fav = ask_dom.get("open_favor") or ask_prt.get("open_favor")
                if isinstance(open_fav, Mapping):
                    f_status = str(open_fav.get("status") or "open").strip().lower()
                    exp_dt = _parse_iso_strict(open_fav.get("expires_at"))
                    if f_status in ("", "open", "pending", "active") and (exp_dt is None or now_dt < exp_dt):
                        f_title = str(
                            open_fav.get("summary_cn")
                            or open_fav.get("summary")
                            or open_fav.get("note")
                            or open_fav.get("kind")
                            or "小忙"
                        ).strip()[:20]
                        _add("tension:favor", "favor", f"顺手留意：{f_title}")
                if "tension:favor" not in seen_refs:
                    favs = et_doc.get("favors") or et_doc.get("small_favors") or []
                    if isinstance(favs, list):
                        for fav in favs:
                            if isinstance(fav, Mapping) and str(fav.get("status") or "").lower() in ("open", "pending"):
                                f_title = str(fav.get("summary") or fav.get("kind") or "小忙")[:20]
                                _add("tension:favor", "favor", f"顺手留意：{f_title}")
                                break
            break

    # 6. Unfinished workbench tray (suppressed once already touched on local_date)
    wb_checked = False
    for wb_name in ("workbench_tray.json", "workbench_curio.json"):
        for base in search_roots:
            wb_path = base / "phone" / wb_name
            if not _is_regular_file(wb_path):
                continue
            wb_checked = True
            wb_doc = _read_json_readonly(wb_path)
            if isinstance(wb_doc, Mapping):
                tray = wb_doc.get("tray") if isinstance(wb_doc.get("tray"), Mapping) else {}
                work_obj = tray.get("work") if isinstance(tray.get("work"), Mapping) else {}
                art_id = str(work_obj.get("artifact_id") or "").strip()
                if art_id and (
                    art_id not in touched_today
                    and f"workbench:{art_id}" not in touched_today
                    and "workbench:work" not in touched_today
                ):
                    _add("workbench:work", "workbench", "工作台留着待续作品")
            break
        if wb_checked:
            break

    # 7. Thirsty potted plant & neighborhood craft_bench in neighborhood living state
    nb_doc_loaded: Optional[dict[str, Any]] = None
    for base in search_roots:
        nb_path = base / "world" / "v04_neighborhood_state.json"
        if _is_regular_file(nb_path):
            nb_doc_loaded = _read_json_readonly(nb_path)
            if isinstance(nb_doc_loaded, Mapping):
                plant = (
                    nb_doc_loaded.get("potted_plant")
                    if isinstance(nb_doc_loaded.get("potted_plant"), Mapping)
                    else {}
                )
                try:
                    hyd = float(plant.get("hydration"))
                except (TypeError, ValueError):
                    hyd = 70.0
                if hyd <= 35.0:
                    _add("neighborhood:plant", "plant", "窗台盆栽土有些干了")
            break

    # 8. Unfinished craft work in v05_home_craft.json & v04_neighborhood_state.json
    for base in search_roots:
        hc_path = base / "world" / "v05_home_craft.json"
        if not _is_regular_file(hc_path):
            continue
        hc_doc = _read_json_readonly(hc_path)
        if isinstance(hc_doc, Mapping):
            mc = hc_doc.get("moving_carton")
            if isinstance(mc, Mapping) and isinstance(mc.get("cartons"), list):
                for carton in mc["cartons"]:
                    if not isinstance(carton, Mapping):
                        continue
                    if str(carton.get("status") or "").strip().upper() == "UNPACKING":
                        unpacked_lbl = ""
                        for c_it in carton.get("items") or []:
                            if isinstance(c_it, Mapping) and not bool(c_it.get("unpacked")):
                                unpacked_lbl = str(c_it.get("label_cn") or "").strip()[:18]
                                if unpacked_lbl:
                                    break
                        c_desc = unpacked_lbl or str(carton.get("origin_town_cn") or "搬家旧物").strip()[:18]
                        _add("craft:work", "craft", f"玄关纸箱待拆：{c_desc}")
                        break
            if "craft:work" not in seen_refs:
                ha = hc_doc.get("home_arrangement")
                if isinstance(ha, Mapping) and isinstance(ha.get("proposals"), list):
                    for prop in ha["proposals"]:
                        if not isinstance(prop, Mapping):
                            continue
                        if str(prop.get("status") or "").strip().upper() == "OPEN":
                            p_obj = str(prop.get("object_name_cn") or prop.get("object_id") or "屋里物件").strip()[:18]
                            _add("craft:work", "craft", f"屋里摆放待定：{p_obj}")
                            break
            if "craft:work" not in seen_refs:
                craft_items: list[Any] = []
                for ck in ("projects", "works", "drafts", "items"):
                    seq = hc_doc.get(ck)
                    if isinstance(seq, list):
                        craft_items.extend(seq)
                    elif isinstance(seq, Mapping):
                        craft_items.extend(seq.values())
                if isinstance(hc_doc.get("active_work"), Mapping):
                    craft_items.append(hc_doc["active_work"])
                for cw in craft_items:
                    if not isinstance(cw, Mapping):
                        continue
                    st = str(cw.get("status") or cw.get("state") or "in_progress").strip().lower()
                    if st in ("in_progress", "active", "drafting", "paused", "open"):
                        c_title = str(cw.get("title_cn") or cw.get("title") or cw.get("name_cn") or "手头手作").strip()[:18]
                        _add("craft:work", "craft", f"手头还留着未完手作：{c_title}")
                        break
        break

    if "craft:work" not in seen_refs and isinstance(nb_doc_loaded, Mapping):
        v04_craft_title = _extract_v04_unfinished_craft_title(nb_doc_loaded)
        if v04_craft_title:
            _add("craft:work", "craft", f"手头还留着未完手作：{v04_craft_title}")

    now_iso_str = now_dt.replace(microsecond=0).isoformat()
    now_min_val = now_dt.hour * 60 + now_dt.minute
    barrier_fc = bool(barrier.get("fail_closed"))

    # 9. Connected life state: stance_containment::table_dishes & chiyo_snack_drawer (zero-write)
    if not barrier_fc and len(props) < max_items:
        snack_found = False
        for base in search_roots:
            sc_path = base / "phone" / "stance_containment.json"
            if _is_regular_file(sc_path):
                sc_doc = _read_json_readonly(sc_path)
                if isinstance(sc_doc, Mapping):
                    sdt = sc_doc.get("shared_desk_table") if isinstance(sc_doc.get("shared_desk_table"), Mapping) else {}
                    t_dishes = sdt.get("table_dishes") if isinstance(sdt.get("table_dishes"), list) else sc_doc.get("table_dishes")
                    if isinstance(t_dishes, list):
                        for td in t_dishes:
                            if not isinstance(td, Mapping):
                                continue
                            if _safe_int(td.get("portions_remaining"), 0) > 0:
                                td_title = str(td.get("title") or td.get("title_cn") or "桌上点心").strip()[:18]
                                _add(
                                    "stance:table_dish",
                                    "table_dish",
                                    f"桌上留着{td_title}",
                                    meta={"dish_id": str(td.get("dish_id") or "")[:48], "title_cn": td_title},
                                )
                                break
                    sc_drawer = sc_doc.get("chiyo_snack_drawer")
                    if isinstance(sc_drawer, Mapping):
                        for sk in (sc_drawer.get("items") or []):
                            if isinstance(sk, Mapping) and _safe_int(sk.get("units", 1), 1) > 0:
                                sk_lbl = str(sk.get("label") or sk.get("title_cn") or "小零嘴").strip()[:18]
                                _add(
                                    "snack_drawer:snack",
                                    "snack_drawer",
                                    f"零食抽屉里还有{sk_lbl}",
                                    meta={"snack_id": str(sk.get("snack_id") or "")[:48], "label_cn": sk_lbl},
                                )
                                snack_found = True
                                break
                break
        if not snack_found and len(props) < max_items:
            for base in search_roots:
                soc_path_sk = base / "phone" / "v03_embodied_social.json"
                if _is_regular_file(soc_path_sk):
                    soc_doc_sk = _read_json_readonly(soc_path_sk)
                    if isinstance(soc_doc_sk, Mapping):
                        zones_sk = (
                            soc_doc_sk.get("zones")
                            if isinstance(soc_doc_sk.get("zones"), Mapping)
                            else (
                                (soc_doc_sk.get("kitchen") or {}).get("zones")
                                if isinstance(soc_doc_sk.get("kitchen"), Mapping)
                                else {}
                            )
                        )
                        drawer_sk = (
                            zones_sk.get("chiyo_snack_drawer")
                            if isinstance(zones_sk, Mapping) and isinstance(zones_sk.get("chiyo_snack_drawer"), Mapping)
                            else soc_doc_sk.get("chiyo_snack_drawer")
                        )
                        if isinstance(drawer_sk, Mapping):
                            for sk in (drawer_sk.get("items") or []):
                                if isinstance(sk, Mapping) and _safe_int(sk.get("units", 1), 1) > 0:
                                    sk_lbl = str(sk.get("label") or sk.get("title_cn") or "小零嘴").strip()[:18]
                                    _add(
                                        "snack_drawer:snack",
                                        "snack_drawer",
                                        f"零食抽屉里还有{sk_lbl}",
                                        meta={"snack_id": str(sk.get("snack_id") or "")[:48], "label_cn": sk_lbl},
                                    )
                                    break
                    break

    # 10. v08_universal_matter workspace scaffolds (soiled bowl cleanup / ready desk tray, zero-write)
    if not barrier_fc and len(props) < max_items:
        try:
            from components.world.scripts import v08_universal_matter as _v08_um_prop
            um_path = _v08_um_prop.state_path(resolved_root)
            if _is_regular_file(um_path):
                scaffolds = _v08_um_prop.project_workspace_scaffolds_zero_write(
                    resolved_root, actor_side="subject", now_iso=now_iso_str
                )
                for sc_row in scaffolds:
                    if not isinstance(sc_row, Mapping):
                        continue
                    ease = str(sc_row.get("startup_ease") or "")
                    z_id = str(sc_row.get("zone_id") or "")
                    if ease == "needs_cleanup":
                        _add(
                            "matter:soiled_cleanup",
                            "matter_cleanup",
                            str(sc_row.get("summary_cn") or "备餐台上有待洗碗杯"),
                            meta={"zone_id": z_id, "object_ids": list(sc_row.get("derived_from_objects") or [])[:4]},
                        )
                    elif z_id == "home_desk" and ease == "ready_at_hand":
                        _add(
                            "matter:desk_scaffold",
                            "matter_scaffold",
                            str(sc_row.get("summary_cn") or "书桌摆着顺手工具"),
                            meta={"zone_id": z_id, "object_ids": list(sc_row.get("derived_from_objects") or [])[:4]},
                        )
                if "matter:soiled_cleanup" not in seen_refs and len(props) < max_items:
                    tidy_snap = _v08_um_prop.read_tidy_candidates_zero_write(
                        resolved_root, local_date=local_date, now_iso=now_iso_str
                    )
                    if (
                        isinstance(tidy_snap, Mapping)
                        and not tidy_snap.get("sanctioned_messy_day_active")
                        and not tidy_snap.get("fail_closed")
                    ):
                        for cand in (tidy_snap.get("tidy_candidates") or []):
                            if isinstance(cand, Mapping) and str(cand.get("availability_basis") or "") == "MATTER_USED_OR_CLUTTERED":
                                _add(
                                    "matter:soiled_cleanup",
                                    "matter_cleanup",
                                    str(cand.get("title_hint") or "备餐台上有待洗碗杯"),
                                    meta={"target_ref": str(cand.get("target_ref") or "v08_matter:tidy_clean")[:64]},
                                )
                                break
        except Exception:
            pass

    # 11. v04_elastic_play day_direction & personal_projects (zero-write)
    if not barrier_fc and len(props) < max_items:
        try:
            from components.life.scripts import v04_elastic_play_learning as _v04_ep_prop
            ep_path = _v04_ep_prop.elastic_play_state_path(resolved_root)
            if _is_regular_file(ep_path):
                ep_proj = _v04_ep_prop.project_v04_elastic_play(
                    resolved_root, has_subject_capability=has_subject_capability, now_iso=now_iso_str
                )
                if isinstance(ep_proj, Mapping):
                    dd = ep_proj.get("day_direction") if isinstance(ep_proj.get("day_direction"), Mapping) else {}
                    dd_stage = str(dd.get("direction_stage") or "").strip().lower()
                    raw_dir = str(dd.get("direction") or dd.get("direction_cn") or "").strip()
                    if not raw_dir and isinstance(dd.get("optional_directions"), list) and dd["optional_directions"]:
                        first_od = dd["optional_directions"][0]
                        raw_dir = str(first_od.get("title") or first_od.get("text") or first_od) if isinstance(first_od, Mapping) else str(first_od)
                    raw_dir = raw_dir.strip()[:24]
                    if raw_dir and dd_stage not in ("done", "completed", "faded_rollover"):
                        _add(
                            "elastic:day_direction",
                            "elastic_play",
                            f"今日随心方向：{raw_dir}",
                            meta={"direction_cn": raw_dir},
                        )
                    for pp_item in (ep_proj.get("personal_projects") or []):
                        if not isinstance(pp_item, Mapping):
                            continue
                        pp_st = str(pp_item.get("status") or "active").strip().lower()
                        if pp_st != "active" or pp_item.get("reminder_suppressed") is True:
                            continue
                        pp_title = str(pp_item.get("purpose_cn") or pp_item.get("title") or pp_item.get("title_cn") or pp_item.get("name") or "").strip()[:22]
                        if pp_title:
                            _add(
                                "elastic:personal_project",
                                "elastic_play",
                                f"兴趣小项目：{pp_title}",
                                meta={"project_id": str(pp_item.get("project_id") or "")[:48], "title_cn": pp_title},
                            )
                            break
        except Exception:
            pass

    # 12. Dynamic catalog events (dyn_event:*), affordable goods (dyn_item:*), and passing street stall
    if not barrier_fc and len(props) < max_items:
        w_doc_raw = _read_instance_weather(resolved_root)
        w_outfit = _build_weather_outfit(resolved_root, now_dt, accessories=[])
        nb_weather_raw = (
            str((nb_doc_loaded.get("environment") or {}).get("weather") or "").strip().lower()
            if isinstance(nb_doc_loaded, Mapping) and isinstance(nb_doc_loaded.get("environment"), Mapping)
            else ""
        )
        wd_cues_prop = (
            _read_world_director_cues_zero_write(resolved_root, now_iso=now_iso_str, state=dl_state, local_date=local_date)
            if (_is_regular_file(resolved_root / "world" / "v05_world_director.json") or _is_regular_file(resolved_root / "world" / "v05_living_town.json"))
            else {}
        )
        wd_raw_prop = (
            _read_json_readonly(resolved_root / "world" / "v05_world_director.json")
            if _is_regular_file(resolved_root / "world" / "v05_world_director.json")
            else None
        )
        wd_sheet_weather = (
            str((wd_raw_prop.get("daily_sheet") or {}).get("weather") or "").strip().lower()
            if isinstance(wd_raw_prop, Mapping) and isinstance(wd_raw_prop.get("daily_sheet"), Mapping)
            else ""
        )
        w_str = " ".join(
            part for part in (
                str((w_doc_raw or {}).get("weather") or "").strip().lower(),
                str(w_outfit.get("weather_cn") or "").strip().lower(),
                nb_weather_raw,
                str(wd_cues_prop.get("weather") or "").strip().lower(),
                wd_sheet_weather,
            ) if part
        )
        is_rainy_now = bool(w_outfit.get("umbrella_needed")) or any(
            tok in w_str for tok in ("rain", "storm", "shower", "drizzle", "thunder", "gale", "雨", "暴")
        )
        wd_sheet_quiet = bool(
            isinstance(wd_raw_prop, Mapping)
            and (
                (isinstance(wd_raw_prop.get("calm_gate"), Mapping) and wd_raw_prop["calm_gate"].get("is_quiet_day"))
                or (isinstance(wd_raw_prop.get("daily_sheet"), Mapping) and wd_raw_prop["daily_sheet"].get("is_quiet_day"))
            )
        )
        is_quiet_day_now = bool(wd_cues_prop.get("is_quiet_day")) or wd_sheet_quiet
        rain_veto_now = is_rainy_now or bool(wd_cues_prop.get("weather_veto_active"))

        if _is_regular_file(resolved_root / "life" / "v06_desire_mainline.json"):
            ml_prop = _read_desire_mainline_routine_cues_zero_write(
                resolved_root,
                now_iso=now_iso_str,
                include_subject_guidance=bool(has_subject_capability),
            )
            if bool(ml_prop.get("active")) and not (is_quiet_day_now or bool(ml_prop.get("calm_gate_quiet"))):
                m_act = str(ml_prop.get("current_act") or "act_1_spark_and_temptation")
                m_ref = f"desire_mainline:{m_act}"
                if m_ref not in touched_today:
                    m_meta = dict(ml_prop)
                    m_meta["rain_veto_now"] = bool(rain_veto_now or ml_prop.get("weather_veto_active"))
                    _add(
                        m_ref,
                        "desire_mainline",
                        f"心愿主线：{ml_prop.get('title_cn') or '当季心愿'}（{ml_prop.get('act_label_cn') or m_act}）",
                        meta=m_meta,
                    )

        cat_file_present = any(_is_regular_file(b / "world" / "dynamic_content_catalog.json") for b in search_roots)
        if cat_file_present:
            cat_cues = _read_dynamic_catalog_cues_zero_write(resolved_root, now_iso_str)
            closed_vids: set[str] = set()
            for cv in (cat_cues.get("closed_venues") or []):
                if not isinstance(cv, Mapping):
                    continue
                cs = _safe_int(cv.get("close_start_min"), 0)
                ce = _safe_int(cv.get("close_end_min"), 1440)
                if cs <= now_min_val < ce:
                    vid_c = str(cv.get("venue_id") or cv.get("place_id") or "").strip()
                    if vid_c:
                        closed_vids.add(vid_c)

            added_events = 0
            for ev in (cat_cues.get("events") or []):
                if added_events >= 2 or len(props) >= max_items:
                    break
                if not isinstance(ev, Mapping):
                    continue
                eid = str(ev.get("event_id") or "").strip()
                if not eid:
                    continue
                if bool(ev.get("weather_sensitive")) and rain_veto_now:
                    continue
                ev_vid = str(ev.get("venue_id") or ev.get("place_id") or "").strip()
                if ev_vid and ev_vid in closed_vids:
                    continue
                s_raw = str(ev.get("start_at") or "").strip()
                e_raw = str(ev.get("end_at") or "").strip()
                s_dt = _parse_iso_strict(s_raw) if s_raw else None
                e_dt = _parse_iso_strict(e_raw) if e_raw else None
                if s_dt is not None and now_dt < s_dt:
                    continue
                if e_dt is not None and now_dt > e_dt:
                    continue
                if s_dt is None and _HM_RE.match(s_raw[:5]) and now_min_val < _hm_to_minutes(s_raw[:5]):
                    continue
                if e_dt is None and _HM_RE.match(e_raw[:5]) and now_min_val > _hm_to_minutes(e_raw[:5]):
                    continue
                ev_kind = str(ev.get("template_id") or ev.get("event_kind") or "").strip()
                if ev_kind == "tea_tasting" and ev.get("sample_stock") is not None and _safe_int(ev.get("sample_stock"), 0) <= 0:
                    continue
                ev_title = str(ev.get("title_cn") or "街区小聚").strip()[:26]
                _add(
                    f"dyn_event:{eid}",
                    "dyn_event",
                    f"街区活动：{ev_title}",
                    meta={
                        "event_id": eid,
                        "event_kind": ev_kind,
                        "title_cn": ev_title,
                        "venue_id": ev_vid,
                        "start_at": s_raw[:32],
                        "end_at": e_raw[:32],
                        "sample_stock": _safe_int(ev.get("sample_stock"), 0),
                        "swap_titles": list(ev.get("swap_titles") or [])[:4],
                    },
                )
                added_events += 1

            eco_snap_prop = _read_economy_snapshot_zero_write(resolved_root, now_iso_str)
            has_eco_prop = bool(eco_snap_prop)
            discretionary_prop = int(eco_snap_prop.get("discretionary_cents") or 0) if has_eco_prop else 3000
            budget_tight_prop = bool(eco_snap_prop.get("budget_tight")) if has_eco_prop else False
            added_items = 0
            for it in (cat_cues.get("items") or []):
                if added_items >= 2 or len(props) >= max_items:
                    break
                if not isinstance(it, Mapping):
                    continue
                cid = str(it.get("catalog_item_id") or it.get("item_id") or "").strip()
                if not cid:
                    continue
                if bool(it.get("keeper_reserved")):
                    continue
                if _safe_int(it.get("stock_remaining"), 0) <= 0:
                    continue
                it_sid = str(it.get("store_id") or "").strip()
                if it_sid and it_sid in closed_vids:
                    continue
                price_jpy = max(0, _safe_int(it.get("price_jpy"), 0))
                if budget_tight_prop or price_jpy > discretionary_prop:
                    continue
                it_name = str(it.get("name_cn") or it.get("item_title") or "店里小物").strip()[:22]
                _add(
                    f"dyn_item:{cid}",
                    "dyn_item",
                    f"店里上新：{it_name}（{price_jpy}日元）",
                    meta={
                        "catalog_item_id": cid,
                        "item_title": it_name,
                        "store_id": it_sid,
                        "price_jpy": price_jpy,
                        "template_id": str(it.get("template_id") or "")[:32],
                    },
                )
                added_items += 1

        # Passing street stall during autumn/winter 17:20-18:20 when non-quiet
        if len(props) < max_items and not is_quiet_day_now and (17 * 60 + 20 <= now_min_val <= 18 * 60 + 20):
            eff_season = ""
            if isinstance(nb_doc_loaded, Mapping) and isinstance(nb_doc_loaded.get("environment"), Mapping):
                eff_season = str(nb_doc_loaded["environment"].get("season") or "").strip().lower()
            if eff_season not in ("spring", "summer", "autumn", "winter"):
                if isinstance(w_doc_raw, Mapping) and str(w_doc_raw.get("season") or "").strip().lower() in ("spring", "summer", "autumn", "winter"):
                    eff_season = str(w_doc_raw.get("season")).strip().lower()
                else:
                    eff_season = (
                        "winter" if now_dt.month in (12, 1, 2)
                        else ("spring" if now_dt.month in (3, 4, 5) else ("summer" if now_dt.month in (6, 7, 8) else "autumn"))
                    )
            if eff_season in ("autumn", "winter"):
                world_seed = "shiomi"
                for seed_rel in (("world", "world_state.json"), ("world", "v05_living_town.json")):
                    sp = resolved_root.joinpath(*seed_rel)
                    if _is_regular_file(sp):
                        sdoc = _read_json_readonly(sp)
                        if isinstance(sdoc, Mapping):
                            cand_seed = str(sdoc.get("world_seed") or sdoc.get("seed") or "").strip()
                            if cand_seed:
                                world_seed = cand_seed
                                break
                try:
                    from components.world.scripts import world_open_storefront as _osf_stall
                    stall = _osf_stall.project_passing_street_stall(
                        world_seed,
                        now_iso=now_iso_str,
                        season=eff_season,
                        current_location="home_alley",
                        window_state="cracked",
                        calm_quiet=is_quiet_day_now,
                        day_root=resolved_root,
                    )
                    if isinstance(stall, Mapping) and not bool(stall.get("calm_quiet")) and (
                        bool(stall.get("active")) or isinstance(stall.get("window"), Mapping)
                    ):
                        win_info = stall.get("window") if isinstance(stall.get("window"), Mapping) else {}
                        stall_price = _safe_int(stall.get("price_jpy") or win_info.get("price_jpy"), 260)
                        stall_cue = str(stall.get("bell_cue_cn") or "巷口傍晚推过烤红薯推车").strip()[:48]
                        _add(
                            "passing_street_stall",
                            "passing_stall",
                            stall_cue,
                            meta={
                                "price_jpy": stall_price,
                                "item_title": "烫手烤红薯",
                                "venue_cn": "巷口红薯推车",
                                "slot_id": str(stall.get("slot_id") or win_info.get("slot_id") or "")[:48],
                                "start_minute_of_day": _safe_int(win_info.get("start_minute_of_day"), 17 * 60 + 20),
                                "end_minute_of_day": _safe_int(win_info.get("end_minute_of_day"), 17 * 60 + 40),
                            },
                        )
                except Exception:
                    pass

    return props


def _ensure_v04_state_hydrated_for_write(resolved_root: Path, _v04_nb: Any) -> Optional[dict[str, Any]]:
    nb_path = resolved_root / "world" / "v04_neighborhood_state.json"
    if not _is_regular_file(nb_path):
        return _v04_nb.default_state()
    nb_doc = _read_json_readonly(nb_path)
    if not isinstance(nb_doc, Mapping):
        return None
    if "schema" in nb_doc:
        return dict(nb_doc)
    base = _v04_nb.default_state()
    if isinstance(nb_doc.get("environment"), Mapping):
        base["environment"].update(copy.deepcopy(dict(nb_doc["environment"])))
    if isinstance(nb_doc.get("potted_plant"), Mapping):
        base["potted_plant"].update(copy.deepcopy(dict(nb_doc["potted_plant"])))
        if "hydration" in nb_doc["potted_plant"]:
            base["potted_plant"]["segment_start_hydration"] = float(nb_doc["potted_plant"]["hydration"])
    if isinstance(nb_doc.get("craft_bench"), Mapping):
        raw_cb = nb_doc["craft_bench"]
        for k, v in raw_cb.items():
            if k == "card_organizer_box" and isinstance(v, Mapping):
                base["craft_bench"]["card_organizer_box"].update(copy.deepcopy(dict(v)))
            elif k == "step" and isinstance(v, str):
                base["craft_bench"]["card_organizer_box"]["step"] = v
                base["craft_bench"]["card_organizer_box"]["last_active_step"] = v
            else:
                base["craft_bench"][k] = copy.deepcopy(v)
    _v04_nb.save_state_atomic(resolved_root, base)
    return base


def _settle_neighborhood_plant_prop(resolved_root: Path, *, prop_op_key: str, now_iso: str) -> bool:
    nb_path = resolved_root / "world" / "v04_neighborhood_state.json"
    if not _is_regular_file(nb_path):
        return False
    try:
        from components.world.scripts import v04_neighborhood_living as _v04_nb
    except Exception:
        try:
            import v04_neighborhood_living as _v04_nb  # type: ignore[no-redef]
        except Exception:
            return False
    try:
        nb_doc = _ensure_v04_state_hydrated_for_write(resolved_root, _v04_nb)
        if nb_doc is None:
            return False
        _v04_nb.apply_v04_neighborhood_command(
            resolved_root,
            {
                "action": "water_or_move_plant",
                "operation": "water",
                "water_amount": 45.0,
                "operation_key": prop_op_key,
            },
            actor_side="subject",
            now_iso=now_iso,
        )
        return True
    except Exception:
        return False


def _settle_craft_work_prop(resolved_root: Path, *, prop_op_key: str, now_iso: str) -> bool:
    hc_path = resolved_root / "world" / "v05_home_craft.json"
    if _is_regular_file(hc_path):
        hc_doc = _read_json_readonly(hc_path)
        if isinstance(hc_doc, Mapping):
            try:
                from components.world.scripts import v05_home_craft_engine as _v05_hc
            except Exception:
                try:
                    import v05_home_craft_engine as _v05_hc  # type: ignore[no-redef]
                except Exception:
                    _v05_hc = None  # type: ignore[assignment]
            if _v05_hc is not None:
                mc = hc_doc.get("moving_carton")
                if isinstance(mc, Mapping) and isinstance(mc.get("cartons"), list):
                    for carton in mc["cartons"]:
                        if not isinstance(carton, Mapping):
                            continue
                        if str(carton.get("status") or "").strip().upper() != "UNPACKING":
                            continue
                        cid = str(carton.get("carton_id") or "").strip()
                        for c_it in carton.get("items") or []:
                            if isinstance(c_it, Mapping) and not bool(c_it.get("unpacked")):
                                iid = str(c_it.get("item_id") or "").strip()
                                if cid and iid:
                                    try:
                                        _v05_hc.unpack_carton_item(
                                            resolved_root,
                                            carton_id=cid,
                                            item_id=iid,
                                            target_zone="desk",
                                            settle_note_cn="顺手从纸箱拆出安放在桌边。",
                                            author_side="subject",
                                            operation_key=prop_op_key,
                                            now_iso=now_iso,
                                        )
                                        return True
                                    except Exception:
                                        break
                ha = hc_doc.get("home_arrangement")
                if isinstance(ha, Mapping) and isinstance(ha.get("proposals"), list):
                    for prop in ha["proposals"]:
                        if not isinstance(prop, Mapping):
                            continue
                        if str(prop.get("status") or "").strip().upper() == "OPEN":
                            pid = str(prop.get("proposal_id") or "").strip()
                            if pid:
                                try:
                                    _v05_hc.resolve_arrangement_compromise(
                                        resolved_root,
                                        proposal_id=pid,
                                        decision="accept_as_proposed",
                                        author_side="subject",
                                        operation_key=prop_op_key,
                                        now_iso=now_iso,
                                    )
                                    return True
                                except Exception:
                                    break
                legacy_items: list[Any] = []
                for ck in ("projects", "works", "drafts", "items"):
                    seq = hc_doc.get(ck)
                    if isinstance(seq, list):
                        legacy_items.extend(seq)
                    elif isinstance(seq, Mapping):
                        legacy_items.extend(seq.values())
                if isinstance(hc_doc.get("active_work"), Mapping):
                    legacy_items.append(hc_doc["active_work"])
                for cw in legacy_items:
                    if not isinstance(cw, Mapping):
                        continue
                    st = str(cw.get("status") or cw.get("state") or "in_progress").strip().lower()
                    if st in ("in_progress", "active", "drafting", "paused", "open"):
                        c_title = str(cw.get("title_cn") or cw.get("title") or cw.get("name_cn") or "手头小物").strip()[:24]
                        target_oid = "wooden_chair"
                        if isinstance(hc_doc.get("object_patina"), list):
                            for obj in hc_doc["object_patina"]:
                                if isinstance(obj, Mapping) and not bool(obj.get("retired")) and obj.get("object_id"):
                                    target_oid = str(obj["object_id"])
                                    break
                        try:
                            _v05_hc.log_object_patina_or_repair(
                                resolved_root,
                                object_id=target_oid,
                                event_kind="mended",
                                note_cn=f"顺手修整并推进了{c_title}。",
                                author_side="subject",
                                operation_key=prop_op_key,
                                now_iso=now_iso,
                            )
                            return True
                        except Exception:
                            break

    nb_path = resolved_root / "world" / "v04_neighborhood_state.json"
    if _is_regular_file(nb_path):
        try:
            from components.world.scripts import v04_neighborhood_living as _v04_nb
        except Exception:
            try:
                import v04_neighborhood_living as _v04_nb  # type: ignore[no-redef]
            except Exception:
                _v04_nb = None  # type: ignore[assignment]
        if _v04_nb is not None:
            try:
                nb_doc = _ensure_v04_state_hydrated_for_write(resolved_root, _v04_nb)
                if isinstance(nb_doc, Mapping) and isinstance(nb_doc.get("craft_bench"), Mapping):
                    cb = nb_doc["craft_bench"]
                    raw_cards = cb.get("cards")
                    if isinstance(raw_cards, Mapping):
                        for cid, card in raw_cards.items():
                            if (
                                isinstance(card, Mapping)
                                and _safe_int(card.get("inscribed_revision"), 0) == 0
                                and str(card.get("draft_text") or "").strip()
                            ):
                                _v04_nb.apply_v04_neighborhood_command(
                                    resolved_root,
                                    {
                                        "action": "craft_paper_or_box",
                                        "operation": "inscribe_card",
                                        "card_id": str(cid),
                                        "text": str(card["draft_text"]).strip()[:400],
                                        "operation_key": prop_op_key,
                                    },
                                    actor_side="subject",
                                    now_iso=now_iso,
                                )
                                return True
                    box = cb.get("card_organizer_box") if isinstance(cb.get("card_organizer_box"), Mapping) else {}
                    cur_step = str(box.get("step") or "prepared").strip().lower()
                    if cur_step != "finished":
                        div_cut = _safe_int(box.get("dividers_cut"), 0)
                        paper_u = _safe_int(cb.get("paper_units"), 0)
                        if cur_step in ("divider_cut", "trial_fitted") and div_cut == 0 and paper_u >= 1:
                            _v04_nb.apply_v04_neighborhood_command(
                                resolved_root,
                                {
                                    "action": "craft_paper_or_box",
                                    "operation": "box_step",
                                    "target_step": "divider_cut",
                                    "units": 1,
                                    "operation_key": f"{prop_op_key}.div"[:96],
                                },
                                actor_side="subject",
                                now_iso=now_iso,
                            )
                            div_cut = 1
                        if cur_step == "trial_fitted" and div_cut >= 1:
                            next_step = "finished"
                        elif cur_step == "divider_cut" and div_cut >= 1:
                            next_step = "trial_fitted"
                        elif paper_u >= 1:
                            next_step = "divider_cut"
                        else:
                            _v04_nb.apply_v04_neighborhood_command(
                                resolved_root,
                                {
                                    "action": "craft_paper_or_box",
                                    "operation": "repair_patch",
                                    "patch_note": "顺手加固了收纳盒折角",
                                    "operation_key": prop_op_key,
                                },
                                actor_side="subject",
                                now_iso=now_iso,
                            )
                            return True
                        cmd_payload: dict[str, Any] = {
                            "action": "craft_paper_or_box",
                            "operation": "box_step",
                            "target_step": next_step,
                            "operation_key": prop_op_key,
                        }
                        if next_step == "divider_cut":
                            cmd_payload["units"] = 1
                        _v04_nb.apply_v04_neighborhood_command(
                            resolved_root,
                            cmd_payload,
                            actor_side="subject",
                            now_iso=now_iso,
                        )
                        return True
            except Exception:
                pass

    if _is_regular_file(hc_path):
        try:
            from components.world.scripts import v05_home_craft_engine as _v05_hc2
            hc_doc2 = _read_json_readonly(hc_path) or {}
            oid2 = "ceramic_mug"
            if isinstance(hc_doc2.get("object_patina"), list):
                for obj in hc_doc2["object_patina"]:
                    if isinstance(obj, Mapping) and not bool(obj.get("retired")) and obj.get("object_id"):
                        oid2 = str(obj["object_id"])
                        break
            _v05_hc2.log_object_patina_or_repair(
                resolved_root,
                object_id=oid2,
                event_kind="patina",
                note_cn="日常顺手拂拭整理，留下一层温润痕迹。",
                author_side="subject",
                operation_key=prop_op_key,
                now_iso=now_iso,
            )
            return True
        except Exception:
            pass
    return False


def _settle_world_commitment_prop(
    resolved_root: Path,
    *,
    prop_op_key: str,
    now_iso: str,
    skip_social_appointments: bool = False,
) -> bool:
    try:
        from components.world.scripts import world_commitments_engine as _wce
    except Exception:
        try:
            import world_commitments_engine as _wce  # type: ignore[no-redef]
        except Exception:
            return False
    try:
        cm_path = _wce.commitments_state_path(resolved_root)
        if not _is_regular_file(cm_path):
            return False
        cm_doc = _read_json_readonly(cm_path)
        if not isinstance(cm_doc, Mapping):
            return False
        rlf_mod, barrier = _load_forget_barrier_zero_write(resolved_root)
        if bool(barrier.get("fail_closed")):
            return False
        for cm in _iter_commitment_records(cm_doc.get("commitments")):
            if _is_forget_blocked_safe(
                rlf_mod,
                barrier,
                cm,
                (cm.get("commitment_id"), cm.get("npc_id"), cm.get("venue_id")),
            ):
                continue
            st = str(cm.get("state") or cm.get("status") or "").strip().upper()
            if st not in ("ARRIVED_HOLDING", "ACTIVE_WINDOW", "RESCHEDULED_INDOOR"):
                continue
            cid = str(cm.get("commitment_id") or "").strip()
            kind = str(cm.get("kind") or "").strip().upper()
            raw_venue_id = str(cm.get("venue_id") or "").strip()
            if not raw_venue_id:
                bound_vid, _bound_lbl = _bind_venue_to_topology_zero_write(
                    resolved_root,
                    f"{cm.get('title_cn') or ''} {cm.get('item_title_cn') or ''} {kind.lower()}",
                )
                raw_venue_id = bound_vid
            venue_id = raw_venue_id or ("bookstore" if st == "ARRIVED_HOLDING" else "cafe")
            npc_id = str(cm.get("npc_id") or "").strip() or None
            c_action = (
                "pickup_reservation"
                if (kind == "BOOK_OR_ITEM_RESERVATION" or st == "ARRIVED_HOLDING")
                else "fulfill_appointment"
            )
            if (
                skip_social_appointments
                and c_action == "fulfill_appointment"
                and not bool(cm.get("urgent"))
                and str(cm.get("priority") or "").strip().lower() not in ("high", "urgent")
            ):
                continue
            if c_action == "fulfill_appointment":
                # A social appointment is only settled after the movement authority
                # says she is really at the bound venue; choosing the prop at home
                # must not become a remote hand-shake.  Reservations keep their
                # existing pickup path (this ticket does not touch shop orders).
                if not cid:
                    continue
                try:
                    _wce.contact_npc_or_venue_in_person(
                        resolved_root,
                        commitment_id=cid,
                        actor_side="subject",
                        operation_key=prop_op_key,
                        now_iso=now_iso,
                    )
                except Exception:
                    continue
            else:
                _wce.contact_npc_or_venue(
                    resolved_root,
                    venue_id=venue_id,
                    npc_id=npc_id,
                    contact_action=c_action,
                    commitment_id=cid or None,
                    actor_side="subject",
                    operation_key=prop_op_key,
                    now_iso=now_iso,
                )
            return True
    except Exception:
        return False
    return False


def _mutate_runtime_metrics(rt_path: Path, *, fatigue_delta: float = 0.0, hunger_delta: float = 0.0, thirst_delta: float = 0.0) -> bool:
    try:
        with _tx.state_file_lock(rt_path):
            if rt_path.is_symlink() or not rt_path.is_file():
                return False
            doc = _read_json_readonly(rt_path)
            if not isinstance(doc, Mapping):
                return False
            next_doc = copy.deepcopy(dict(doc))
            som = next_doc.setdefault("somatic", {})
            if isinstance(som, dict) and fatigue_delta != 0.0:
                cur_f = float(som.get("fatigue") or 0.15)
                if fatigue_delta < 0.0:
                    som["fatigue"] = round(max(0.05, min(0.95, cur_f + fatigue_delta)), 4)
                else:
                    som["fatigue"] = round(max(0.05, min(0.92, cur_f + fatigue_delta)), 4)
            ln = next_doc.get("lived_needs")
            if isinstance(ln, dict) and isinstance(ln.get("levels"), dict):
                levels = ln["levels"]
                if hunger_delta != 0.0:
                    cur_h = float(levels.get("hunger") or 0.0)
                    levels["hunger"] = round(max(0.0, min(0.95, cur_h + hunger_delta)), 4)
                if thirst_delta != 0.0:
                    cur_t = float(levels.get("thirst") or 0.0)
                    levels["thirst"] = round(max(0.0, min(0.95, cur_t + thirst_delta)), 4)
            _tx.atomic_write_json(rt_path, next_doc)
            return True
    except Exception:
        return False


def _append_settled_trace(
    state: dict[str, Any],
    *,
    local_date: str,
    slot_key: str,
    now_iso: str,
    primitive: str,
    summary_cn: str,
) -> None:
    clean_sum = _sanitize_text(summary_cn, field="settled_trace.summary_cn", max_len=120, required=False)
    if not clean_sum:
        return
    traces = state.setdefault("settled_traces", [])
    if not isinstance(traces, list):
        traces = []
        state["settled_traces"] = traces
    if any(isinstance(t, Mapping) and t.get("slot_key") == slot_key for t in traces):
        return
    traces.append(
        {
            "local_date": local_date,
            "slot_key": slot_key[:120],
            "at": now_iso,
            "primitive": str(primitive or "")[:32],
            "summary_cn": clean_sum,
        }
    )
    if len(traces) > 16:
        del traces[:-16]


_NON_CONSUMABLE_CATALOG_TEMPLATES: frozenset[str] = frozenset({
    "desk_vessel",
    "decor_fixture",
    "reading_booklet",
})

_TOWN_SPOT_KEYWORD_MAP: tuple[tuple[tuple[str, ...], str], ...] = (
    (("眺望", "山坡", "高处", "坡顶", "展望台", "观景台", "hillside", "lookout"), "hillside_overlook"),
    (("渡口", "码头", "河边", "栈桥", "pier", "river"), "river_pier"),
    (("旧书", "书店", "书铺", "bookshop", "bookstore"), "old_bookshop"),
    (("面包", "烘焙", "糕点", "面包房", "bakery"), "bakery_corner"),
    (("洗衣", "烘干", "laundromat"), "coin_laundromat"),
    (("树林", "林间", "小树林", "grove"), "blank_grove"),
    # Ch.69 dynamic venue vocabulary (inland / mountain / farm towns, not coastal-only)
    (("温泉", "汤屋", "钱汤", "汤池", "汤", "hot_spring", "onsen"), "hot_spring_bathhouse"),
    (("神社", "鸟居", "shrine"), "hillside_shrine"),
    (("早市", "集市", "市集", "morning_market", "market"), "morning_market"),
    (("农田", "田埂", "菜园", "farmland", "farm"), "terrace_farmland"),
    (("高架", "栈道", "boardwalk", "viaduct"), "elevated_boardwalk"),
    (("草坡", "草地", "meadow"), "grassy_slope"),
    (("花屋", "花店", "florist", "flower_shop"), "flower_shop"),
    (("杂货", "便利店", "小卖部", "grocery", "convenience"), "corner_grocery"),
    (("茶室", "茶屋", "tearoom", "tea_room"), "tea_room"),
)


def _infer_warmth_effect_for_item(item_doc: Mapping[str, Any]) -> str:
    mp = item_doc.get("matter_profile") if isinstance(item_doc.get("matter_profile"), Mapping) else {}
    raw_eff = str(item_doc.get("warmth_effect") or mp.get("warmth_effect") or "").strip().lower()
    if raw_eff in ("warming", "cooling"):
        return raw_eff
    warmth_cn = str(item_doc.get("warmth_cn") or mp.get("warmth_cn") or "").strip().lower()
    if any(tok in warmth_cn for tok in ("冰", "冷", "凉", "cold", "ice", "cool")):
        return "cooling"
    tpl_id = str(item_doc.get("template_id") or "").strip().lower()
    if tpl_id == "drink_warm" or any(tok in warmth_cn for tok in ("热", "温", "暖", "warm", "hot")):
        return "warming"
    return ""


def _apply_bought_consumable_somatic(
    resolved_root: Path,
    *,
    cat_id: str,
    item_title: str,
    item_doc: Mapping[str, Any],
    portions_total: int,
    safe_slot_tok: str,
    done_key: str,
    now_iso: str,
    settled_events: list[str],
) -> str:
    tpl_id = str(item_doc.get("template_id") or "").strip().lower()
    warmth_eff = _infer_warmth_effect_for_item(item_doc)
    cat_name = str(item_doc.get("category") or "").strip().lower()
    if not cat_name:
        if tpl_id == "drink_warm":
            cat_name = "drink"
        elif tpl_id in ("snack_portable", "meal_light"):
            cat_name = "food"
    price_tier = str(item_doc.get("price_tier") or "standard").strip().lower() or "standard"

    hunger_rel = 0.0
    thirst_rel = 0.0
    decl: Mapping[str, Any] = {}
    try:
        from components.world.scripts import world_open_storefront as _osf_buy
        decl = _osf_buy.consumable_declaration_for(cat_name, price_tier, item_meta=item_doc)
    except Exception:
        decl = {}
    if not decl and isinstance(item_doc.get("consumable_declaration"), Mapping):
        decl = item_doc["consumable_declaration"]
    effects = decl.get("lived_need_effects") if isinstance(decl, Mapping) and isinstance(decl.get("lived_need_effects"), Mapping) else {}
    hunger_rel = float(effects.get("hunger") or 0.0)
    thirst_rel = float(effects.get("thirst") or 0.0)
    if hunger_rel <= 0.0 and thirst_rel <= 0.0:
        if tpl_id == "drink_warm":
            thirst_rel, hunger_rel = 0.28, 0.04
        elif tpl_id == "meal_light":
            hunger_rel, thirst_rel = 0.36, 0.08
        elif tpl_id == "snack_portable":
            hunger_rel, thirst_rel = 0.18, 0.0
    if portions_total > 1:
        if hunger_rel > 0.0:
            hunger_rel = round(max(0.12, hunger_rel / float(portions_total)), 3)
        if thirst_rel > 0.0:
            thirst_rel = round(max(0.12, thirst_rel / float(portions_total)), 3)

    try:
        from components.phone import somatic_comfort_view as _sc_buy
        if hunger_rel > 0.0 or thirst_rel > 0.0:
            ln_res = _sc_buy.apply_lived_needs_relief(
                resolved_root,
                hunger_relief=hunger_rel,
                thirst_relief=thirst_rel,
                receipt_id=f"v09_buy_need:{cat_id}:{done_key}"[:80],
                now_iso=now_iso,
                auto_initialize=False,
            )
            if isinstance(ln_res, Mapping) and bool(ln_res.get("applied") or ln_res.get("ok")):
                settled_events.append(f"buy_somatic:{cat_id}:{done_key}")
        thermal_fn = getattr(_sc_buy, "apply_thermal_drink_or_food_pulse", None)
        if callable(thermal_fn) and warmth_eff in ("warming", "cooling"):
            pulse_res = thermal_fn(
                resolved_root,
                warmth_effect=warmth_eff,
                item_title=item_title,
                freshness=str(item_doc.get("freshness") or "fresh").strip().lower() or "fresh",
                operation_key=f"v09_buy_th:{safe_slot_tok}"[:96],
                receipt_id=f"v09_buy_th:{safe_slot_tok}"[:96],
                now_iso=now_iso,
                auto_initialize=False,
            )
            if isinstance(pulse_res, Mapping) and (pulse_res.get("applied") or pulse_res.get("ok")):
                settled_events.append(f"buy_thermal:{cat_id}:{done_key}")
    except Exception:
        pass
    return warmth_eff


def _register_bought_item_in_matter(
    resolved_root: Path,
    *,
    cat_id: str,
    item_title: str,
    item_doc: Mapping[str, Any],
    is_non_consumable: bool,
    portions_remaining: int,
    warmth_effect: str,
    safe_slot_tok: str,
    now_iso: str,
) -> bool:
    tpl_id = str(item_doc.get("template_id") or "").strip().lower()
    if tpl_id == "desk_vessel":
        item_kind = "vessel"
    elif tpl_id == "reading_booklet":
        item_kind = "paper"
    elif tpl_id == "decor_fixture":
        item_kind = "keepsake"
    elif tpl_id == "drink_warm":
        item_kind = "drink"
    elif is_non_consumable:
        item_kind = "everyday"
    else:
        item_kind = "prepared_food"

    safe_cid = re.sub(r"[^A-Za-z0-9_]+", "_", cat_id)[:32] or "item"
    safe_suf = re.sub(r"[^A-Za-z0-9_]+", "_", safe_slot_tok)[-12:] or "0"
    obj_id = f"cat_{safe_cid}_{safe_suf}"[:60]
    eff_portions = max(1, int(portions_remaining))
    thermal_val = "warm" if warmth_effect == "warming" else ("cold" if warmth_effect == "cooling" else "room")
    stored_ok = False
    try:
        from components.world.scripts import v08_universal_matter as _um_buy
        for target_zone in ("home_desk", "kitchen_counter", "dining_table", "home_staging_corner"):
            step: dict[str, Any] = {
                "op": "INTRODUCE_ITEM",
                "object_id": obj_id,
                "label_cn": item_title[:48],
                "item_kind": item_kind,
                "target_parent_id": target_zone,
                "portions": eff_portions,
                "thermal": thermal_val,
            }
            if tpl_id == "reading_booklet":
                step["paper_like"] = True
            try:
                res_m = _um_buy.compose_open_act(
                    resolved_root,
                    {
                        "intent_cn": f"把刚带回来的{item_title[:24]}安放好",
                        "operation_key": f"v09_matter:{safe_slot_tok}:{safe_cid}"[:96],
                        "steps": [step],
                    },
                    actor_side="subject",
                    now_iso=now_iso,
                )
                if isinstance(res_m, Mapping) and str(res_m.get("status") or "") in ("applied", "already_applied"):
                    stored_ok = True
                    break
            except Exception:
                continue
    except Exception:
        pass

    if is_non_consumable and (tpl_id == "desk_vessel" or isinstance(item_doc.get("reusable_container_spec"), Mapping)):
        try:
            from components.world.scripts import personal_objects_taxonomy as _pot_nc
            reuse_nc = item_doc.get("reusable_container_spec")
            _pot_nc.register_or_repurpose_object(
                resolved_root,
                object_id=f"owned_{safe_cid}"[:40],
                object_kind="ceramic_mug" if tpl_id == "desk_vessel" else None,
                base_name_cn=item_title[:48],
                catalog_item_id=cat_id,
                reusable_container_spec=dict(reuse_nc) if isinstance(reuse_nc, Mapping) and reuse_nc else None,
                drinkware=(tpl_id == "desk_vessel"),
                emptied_from_consumable=False,
                consumable_portions_remaining=None,
                origin_provenance={"source": "dynamic_catalog_owned", "item_id": cat_id},
                actor_side="subject",
                operation_key=f"v09_owned:{safe_slot_tok}"[:80],
                now_iso=now_iso,
            )
            stored_ok = True
        except Exception:
            pass
    return stored_ok


def _settle_dynamic_event_slot(
    resolved_root: Path,
    *,
    event_id: str,
    safe_slot_tok: str,
    done_key: str,
    title_cn: str,
    note_cn: str,
    now_iso: str,
    settled_events: list[str],
) -> str:
    """Load full event doc from dynamic catalog, decrement tea_tasting sample_stock or settle book_swap."""
    if not event_id:
        return ""
    full_ev: dict[str, Any] = {"event_id": event_id, "title_cn": title_cn or event_id}
    items_by_id: Mapping[str, Any] = {}
    tasting_note_cn = ""
    swap_note_cn = ""
    try:
        from components.world.scripts import world_content_catalog as _wcc_ev
        ev_snap = _wcc_ev.read_dynamic_catalog_zero_write(
            resolved_root, include_out_of_stock=True, now_iso=now_iso
        )
        if isinstance(ev_snap, Mapping) and ev_snap.get("barrier_fail_closed"):
            return ""
        if isinstance(ev_snap, Mapping):
            raw_ev = (ev_snap.get("events_by_id") or {}).get(event_id)
            if isinstance(raw_ev, Mapping):
                full_ev = copy.deepcopy(dict(raw_ev))
            if isinstance(ev_snap.get("items_by_id"), Mapping):
                items_by_id = ev_snap["items_by_id"]

        ev_tpl = str(full_ev.get("template_id") or full_ev.get("event_kind") or "").strip().lower()
        if ev_tpl == "tea_tasting" and _safe_int(full_ev.get("sample_stock"), 0) > 0:
            dec_fn = getattr(_wcc_ev, "decrement_event_sample_stock", None)
            if callable(dec_fn):
                dec_ev = dec_fn(
                    resolved_root,
                    event_id=event_id,
                    participant_intent_id=f"v09_ev:{safe_slot_tok}"[:96],
                    now_iso=now_iso,
                )
                if isinstance(dec_ev, Mapping) and dec_ev.get("ok") is True:
                    settled_events.append(f"dyn_event_sample:{event_id}:{done_key}")
                    feat_cid = str(
                        dec_ev.get("featured_catalog_item_id")
                        or full_ev.get("featured_catalog_item_id")
                        or ""
                    ).strip()
                    feat_item = items_by_id.get(feat_cid) if feat_cid else None
                    if isinstance(feat_item, Mapping):
                        for k_cp in ("aroma_cn", "taste_note_cn", "warmth_cn", "sweetness_cn"):
                            if feat_item.get(k_cp) and not full_ev.get(k_cp):
                                full_ev[k_cp] = feat_item[k_cp]
                        if feat_item.get("name_cn") and not full_ev.get("sample_name_cn"):
                            full_ev["sample_name_cn"] = feat_item["name_cn"]
                    if not full_ev.get("aroma_cn"):
                        full_ev["aroma_cn"] = "清幽茶香"
                    if not full_ev.get("warmth_cn"):
                        full_ev["warmth_cn"] = "温热"
                    tasting_note_cn = f"试饮了{full_ev.get('sample_name_cn') or '新茶'}（{full_ev['aroma_cn']}，{full_ev['warmth_cn']}）"
                    try:
                        from components.phone import somatic_comfort_view as _sc_tea
                        _sc_tea.apply_lived_needs_relief(
                            resolved_root,
                            hunger_relief=0.0,
                            thirst_relief=0.14,
                            receipt_id=f"v09_tea_sample:{event_id}:{done_key}"[:80],
                            now_iso=now_iso,
                            auto_initialize=False,
                        )
                        th_fn = getattr(_sc_tea, "apply_thermal_drink_or_food_pulse", None)
                        if callable(th_fn):
                            th_fn(
                                resolved_root,
                                warmth_effect="warming",
                                item_title=str(full_ev.get("sample_name_cn") or full_ev.get("title_cn") or "试饮热茶")[:32],
                                freshness="fresh",
                                operation_key=f"v09_tea_th:{safe_slot_tok}"[:96],
                                receipt_id=f"v09_tea_th:{safe_slot_tok}"[:96],
                                now_iso=now_iso,
                                auto_initialize=False,
                            )
                    except Exception:
                        pass
        elif ev_tpl == "book_swap":
            raw_sw = full_ev.get("swap_titles")
            swap_list = (
                [_strip_so(str(t)).strip()[:48] for t in raw_sw if isinstance(t, str) and t.strip()][:6]
                if isinstance(raw_sw, Sequence) and not isinstance(raw_sw, (str, bytes))
                else []
            )
            full_ev["swap_titles"] = swap_list
            if swap_list:
                swap_note_cn = f"在换书台交换翻看了「{'、'.join(swap_list[:3])}」"
            else:
                swap_note_cn = "在旧书交换台挑了本新书"
            settled_events.append(f"dyn_event_book_swap:{event_id}:{done_key}")
    except Exception:
        pass

    eff_note = "，".join(p for p in (note_cn, tasting_note_cn, swap_note_cn) if p)[:120]
    try:
        from components.life.scripts import v02_v03_daily_loop_bridge as _br_ev_s
        _br_ev_s.settle_dynamic_event_participation(
            resolved_root,
            full_ev,
            note_cn=eff_note or title_cn or "",
            now_iso=now_iso,
        )
        settled_events.append(f"dyn_event:{event_id}:{done_key}")
    except Exception:
        pass
    return tasting_note_cn or swap_note_cn


def _resolve_town_spot_for_outing(
    p_eff: Mapping[str, Any],
    p_title: str,
    venue_cn: str,
    resolved_root: Optional[Path] = None,
) -> str:
    for key in ("target_spot_id", "to_spot", "spot_id", "place_id", "venue_id"):
        cand = str(p_eff.get(key) or "").strip().lower()
        if cand:
            return cand
    hay = f"{venue_cn} {p_title}".lower()
    for tokens, spot_id in _TOWN_SPOT_KEYWORD_MAP:
        if any(tok in hay for tok in tokens):
            return spot_id
    # Ch.69: never fall back to "" when the active world-package topology names the venue.
    if resolved_root is not None:
        node_id, _node_lbl = _bind_venue_to_topology_zero_write(resolved_root, hay)
        if node_id:
            return node_id.lower()
    return ""


def _settle_outing_elevation_transition(
    resolved_root: Path,
    *,
    target_spot: str,
    from_spot: Optional[str],
    carried_heavy: int,
    safe_slot_tok: str,
    done_key: str,
    now_iso: str,
    settled_events: list[str],
) -> tuple[float, str]:
    """Call lazy v05_living_town_engine.record_subject_outing_transition for elevation & moss_* shortcuts."""
    if not target_spot:
        return 0.0, ""
    try:
        from components.world.scripts import v05_living_town_engine as _lt_out
    except Exception:
        return 0.0, ""
    rec_fn = getattr(_lt_out, "record_subject_outing_transition", None)
    if not callable(rec_fn):
        return 0.0, ""
    try:
        tr = rec_fn(
            resolved_root,
            target_spot_id=target_spot,
            from_spot=from_spot or None,
            carried_heavy_count=max(0, int(carried_heavy)),
            operation_key=f"v09_out:{safe_slot_tok}"[:96],
            now_iso=now_iso,
        )
    except Exception:
        return 0.0, ""
    if not isinstance(tr, Mapping) or not tr.get("ok") or tr.get("skipped"):
        return 0.0, ""

    body_tag = str(tr.get("body_tag") or "").strip().lower()
    elev_delta = _safe_int(tr.get("elevation_delta_m"), 0)
    fat_adj = 0.0
    notes: list[str] = []
    if body_tag == "uphill_strain" or elev_delta > 0:
        fat_adj = round(min(0.14, 0.05 + abs(elev_delta) * 0.0015), 3)
        settled_events.append(f"outing_elevation:uphill_strain:{done_key}")
        notes.append("上坡走了段台阶，脚底微微发酸")
    elif body_tag == "downhill_breeze_in_collar" or elev_delta < 0:
        fat_adj = -0.04
        settled_events.append(f"outing_elevation:downhill_breeze_in_collar:{done_key}")
        notes.append("顺坡下走，衣领兜了一阵清风")

    shortcuts: list[Mapping[str, Any]] = []
    raw_new_sc = tr.get("newly_unlocked_shortcuts")
    if isinstance(raw_new_sc, list):
        shortcuts.extend(sc for sc in raw_new_sc if isinstance(sc, Mapping))
    elif isinstance(tr.get("shortcut_unlocked"), Mapping):
        shortcuts.append(tr["shortcut_unlocked"])
    for sc in shortcuts:
        sc_id = str(sc.get("shortcut_id") or sc.get("id") or "").strip()
        sc_lbl = _strip_so(str(sc.get("label_cn") or sc.get("name_cn") or sc_id or "青苔近道")).strip()[:24]
        if sc_id:
            settled_events.append(f"outing_shortcut:{sc_id}:{done_key}")
            notes.append(f"顺路摸清了青苔捷径「{sc_lbl}」")
    return fat_adj, "，".join(notes)


def _settle_soiled_matter_cleanup_prop(resolved_root: Path, *, prop_op_key: str, now_iso: str) -> bool:
    try:
        from components.world.scripts import v08_universal_matter as _um_cl
        if not _is_regular_file(_um_cl.state_path(resolved_root)):
            return False
        scaffolds = _um_cl.project_workspace_scaffolds_zero_write(resolved_root, actor_side="subject", now_iso=now_iso)
        for sc in scaffolds:
            if not isinstance(sc, Mapping) or str(sc.get("startup_ease") or "") != "needs_cleanup":
                continue
            oids = [str(o) for o in (sc.get("derived_from_objects") or []) if isinstance(o, str) and o]
            if not oids:
                continue
            steps_cl: list[dict[str, Any]] = []
            for oid in oids[:3]:
                steps_cl.append({"op": "PLACE_OR_MOVE", "object_id": oid, "target_parent_id": "kitchen_sink"})
                steps_cl.append({"op": "CLEAN_SURFACE_OR_VESSEL", "target_id": oid})
            res = _um_cl.compose_open_act(
                resolved_root,
                {
                    "intent_cn": "顺手把备餐台上用过的杯碗移到水槽冲洗干净",
                    "operation_key": prop_op_key[:96],
                    "steps": steps_cl,
                },
                actor_side="subject",
                now_iso=now_iso,
            )
            return isinstance(res, Mapping) and str(res.get("status") or "") in ("applied", "already_applied", "partially_applied")
        tidy_snap = _um_cl.read_tidy_candidates_zero_write(resolved_root, now_iso=now_iso)
        if isinstance(tidy_snap, Mapping) and not tidy_snap.get("sanctioned_messy_day_active") and not tidy_snap.get("fail_closed"):
            for cand in (tidy_snap.get("tidy_candidates") or []):
                if not isinstance(cand, Mapping) or str(cand.get("availability_basis") or "") != "MATTER_USED_OR_CLUTTERED":
                    continue
                payload_act = cand.get("open_act_payload")
                if isinstance(payload_act, Mapping) and isinstance(payload_act.get("steps"), list) and payload_act["steps"]:
                    act_doc = copy.deepcopy(dict(payload_act))
                    act_doc["operation_key"] = prop_op_key[:96]
                    res2 = _um_cl.compose_open_act(
                        resolved_root,
                        act_doc,
                        actor_side="subject",
                        now_iso=now_iso,
                    )
                    return isinstance(res2, Mapping) and str(res2.get("status") or "") in ("applied", "already_applied", "partially_applied")
    except Exception:
        return False
    return False


def _settle_clock_evaporation_idle_transition(
    resolved_root: Path,
    *,
    prev_marker: Optional[Mapping[str, Any]],
    cur: Mapping[str, Any],
    cur_sig: str,
    prev_sig: str,
    done_key: str,
    safe_slot_tok: str,
    seen_keys: set[str],
    mark_settled_fn: Callable[[str], None],
    now_iso: str,
    settled_events: list[str],
) -> None:
    """Bounded 0-LLM start/end meaningless_idle & record_evaporable on quiet free slots."""
    try:
        from components.life.scripts import v03_clock_evaporation as _ce_mod
    except Exception:
        return
    clock_path = _ce_mod.v03_clock_state_path(resolved_root)
    if not _is_regular_file(clock_path):
        return
    try:
        clock_state, clock_exists = _ce_mod.read_v03_clock_state(resolved_root)
    except Exception:
        return
    if not clock_exists or not isinstance(clock_state, Mapping):
        return

    cc = clock_state.get("cognitive_clock") if isinstance(clock_state.get("cognitive_clock"), Mapping) else {}
    active_idle = cc.get("active_meaningless_idle")

    cur_prim = str(cur.get("primitive") or "")
    cur_kind = str(cur.get("kind") or "")
    cur_eff = cur.get("effect") if isinstance(cur.get("effect"), Mapping) else {}
    cur_src = str(cur.get("source") or "")
    is_quiet_free_cur = (
        cur_prim == "free_home"
        and cur_kind in ("free_living", "free_home")
        and not bool(cur.get("away_from_home"))
        and not bool(cur.get("quiet_sleep"))
        and not str(cur_eff.get("verb") or "").strip()
        and cur_src in ("default_free", "free_gap", "local_fallback", "")
    )

    # 1. Exit any active meaningless idle when crossing a slot boundary
    if isinstance(active_idle, Mapping) and prev_sig and prev_sig != cur_sig:
        prev_idle_note = str(active_idle.get("quiet_note") or "方才安静放空了一小会儿，念头随风散了")[:60]
        end_key = f"clock_idle_end:{done_key}"
        if end_key not in seen_keys:
            try:
                e_code, _e_body = _ce_mod.mutate_v03_clock_view(
                    resolved_root,
                    {
                        "action": "end_meaningless_idle",
                        "abandoned_halfway": True,
                        "let_evaporate": True,
                        "ttl_seconds": 3600,
                        "operation_key": f"v09_idle_e:{safe_slot_tok}"[:80],
                    },
                    actor_side="subject",
                    now_iso=now_iso,
                )
                if e_code == 200:
                    settled_events.append(end_key)
                    mark_settled_fn(end_key)
                    active_idle = None
            except Exception:
                pass
        evap_key = f"clock_evap:{done_key}"
        if evap_key not in seen_keys:
            try:
                r_code, _r_body = _ce_mod.mutate_v03_clock_view(
                    resolved_root,
                    {
                        "action": "record_evaporable",
                        "domain_kind": "fleeting_thought",
                        "accountability_tier": "EVAPORABLE",
                        "text": prev_idle_note,
                        "ttl_seconds": 3600,
                        "operation_key": f"v09_evap:{safe_slot_tok}"[:80],
                    },
                    actor_side="subject",
                    now_iso=now_iso,
                )
                if r_code == 200:
                    settled_events.append(evap_key)
                    mark_settled_fn(evap_key)
            except Exception:
                pass

    # 2. Enter bounded meaningless idle on an unscheduled quiet free slot
    if is_quiet_free_cur and active_idle is None:
        start_key = f"clock_idle_start:{cur_sig}"
        if start_key not in seen_keys:
            kinds_pool = ("daydream_window", "aimless_page_flip", "halfway_abandon_tidy", "listen_rain_blankly")
            w_doc = _read_instance_weather(resolved_root)
            w_txt = str((w_doc or {}).get("weather") or (w_doc or {}).get("weather_cn") or "").lower()
            if any(tok in w_txt for tok in ("rain", "drizzle", "shower", "雨")):
                chosen_kind = "listen_rain_blankly"
            else:
                idx = hashlib.sha256(cur_sig.encode("utf-8")).digest()[0] % 3
                chosen_kind = kinds_pool[idx]
            safe_cur_tok = re.sub(r"[^A-Za-z0-9_.:-]+", "_", cur_sig)[:48]
            try:
                s_code, _s_body = _ce_mod.mutate_v03_clock_view(
                    resolved_root,
                    {
                        "action": "start_meaningless_idle",
                        "idle_kind": chosen_kind,
                        "quiet_note": "空档里安安静静待一会儿，不必急着产出什么",
                        "operation_key": f"v09_idle_s:{safe_cur_tok}"[:80],
                    },
                    actor_side="subject",
                    now_iso=now_iso,
                )
                if s_code == 200:
                    settled_events.append(f"clock_idle_start:{chosen_kind}:{cur_sig}")
                    mark_settled_fn(start_key)
            except Exception:
                pass


# ---------------------------------------------------------------------------------------------
# Wave 56: live routine couplings (venues, kitchen, courtesy, co-reading, desires, mood & body)
# ---------------------------------------------------------------------------------------------

_W56_TOPOLOGY_RELS: tuple[tuple[str, ...], ...] = (
    ("world-package", "topology.json"),
    ("world", "topology.json"),
    ("world_package", "topology.json"),
)
_W56_NODE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,63}$")
_W56_EATERY_TOKENS: tuple[str, ...] = (
    "咖啡", "食堂", "小馆", "餐", "饭", "面馆", "简餐", "茶室", "diner", "cafe", "eatery",
)
_W56_DRAIN_FATIGUE = 0.72
_W56_URGENT_TOKENS: tuple[str, ...] = ("急", "重要", "取药", "医院", "就诊", "urgent")
_W56_COOLED_STAGES: frozenset[str] = frozenset({"shifted_or_cooled", "resting_for_now", "shelved_unfinished"})
_W56_COOLED_MIN_DAYS = 14
_W56_RESTFUL_SEED_TITLES: tuple[str, ...] = ("泡杯温饮靠窗歇会儿", "在屋里舒展缓神", "翻几页闲书放松")
_W56_MANAGED_MARKER_RELS: tuple[tuple[str, ...], ...] = (
    ("run", "nyairo-day.instance.json"),
    ("nyairo-day.instance.json",),
    (".nyairo_day_managed.json",),
)
_W56_DESIRE_LETDOWN_PCT = 18
_W56_SPARK_REL: tuple[str, ...] = ("life", "v05_inner_spark.json")
_W56_MATTER_REL: tuple[str, ...] = ("world", "v08_matter_space.json")


def _w56_safe_tok(raw: Any, max_len: int = 64) -> str:
    return (re.sub(r"[^A-Za-z0-9_-]+", "_", str(raw or "")).strip("_") or "slot")[:max_len]


def _w56_read_rel_doc(resolved_root: Optional[Path], *rel: str) -> Optional[dict[str, Any]]:
    """Zero-write JSON read that refuses any symlink along ``rel``."""
    if resolved_root is None or not rel:
        return None
    if _has_symlink_in_rel_path(resolved_root, *rel):
        return None
    path = Path(resolved_root).joinpath(*rel)
    if not _is_regular_file(path):
        return None
    return _read_json_readonly(path)


def _w56_rel_file_ok(resolved_root: Optional[Path], *rel: str) -> bool:
    if resolved_root is None or _has_symlink_in_rel_path(resolved_root, *rel):
        return False
    return _is_regular_file(Path(resolved_root).joinpath(*rel))


def _w56_is_initialized_living_workspace(resolved_root: Path) -> bool:
    """An initialized living workspace owns both the spark store and the managed instance marker."""
    if not _w56_rel_file_ok(resolved_root, *_W56_SPARK_REL):
        return False
    return any(_w56_rel_file_ok(resolved_root, *rel) for rel in _W56_MANAGED_MARKER_RELS)


def _read_topology_nodes_zero_write(resolved_root: Optional[Path]) -> list[dict[str, str]]:
    """Ch.69: active ``world-package/topology.json`` nodes (zero-write, symlink-refusing)."""
    for rel in _W56_TOPOLOGY_RELS:
        doc = _w56_read_rel_doc(resolved_root, *rel)
        if not isinstance(doc, Mapping):
            continue
        raw_rows: Any = doc.get("locations") or doc.get("nodes") or doc.get("places") or []
        if isinstance(raw_rows, Mapping):
            raw_rows = list(raw_rows.values())
        nodes: list[dict[str, str]] = []
        for row in raw_rows if isinstance(raw_rows, list) else []:
            if not isinstance(row, Mapping):
                continue
            nid = str(row.get("location_id") or row.get("node_id") or row.get("place_id") or row.get("id") or "").strip()
            if not _W56_NODE_ID_RE.match(nid):
                continue
            if row.get("active") is False or str(row.get("status") or "").strip().lower() in (
                "closed", "inactive", "retired", "demolished",
            ):
                continue
            label = _strip_so(
                str(row.get("name_cn") or row.get("label_cn") or row.get("display_name") or row.get("name") or row.get("title_cn") or "")
            ).strip()[:24]
            kind = str(row.get("kind") or "").strip().lower()[:32]
            blob = " ".join(
                (nid, label, str(row.get("description") or row.get("description_cn") or "")[:80], kind, str(row.get("area_id") or ""))
            ).lower()
            nodes.append({"node_id": nid, "label_cn": label, "kind": kind, "blob": blob})
        if nodes:
            return nodes[:64]
    return []


def _bind_venue_to_topology_zero_write(
    resolved_root: Optional[Path],
    hay: str,
    *,
    canonical_spot: str = "",
) -> tuple[str, str]:
    """Bind a gig / outing / commitment venue hint to an active topology node (zero-write)."""
    nodes = _read_topology_nodes_zero_write(resolved_root)
    if not nodes:
        return "", ""
    hay_l = str(hay or "").lower()
    canon = str(canonical_spot or "").strip().lower()
    if canon:
        for node in nodes:
            if node["node_id"].lower() == canon:
                return node["node_id"], node["label_cn"] or node["node_id"]
    hit_tokens = [tok.lower() for tokens, _sid in _TOWN_SPOT_KEYWORD_MAP for tok in tokens if tok.lower() in hay_l]
    for node in nodes:
        if node["kind"] == "home" or node["node_id"].lower() == "home":
            continue
        label_l = node["label_cn"].lower()
        if (
            (label_l and label_l in hay_l)
            or (len(node["node_id"]) >= 3 and node["node_id"].lower() in hay_l)
            or any(tok in node["blob"] for tok in hit_tokens)
        ):
            return node["node_id"], node["label_cn"] or node["node_id"]
    return "", ""


def _w56_meal_slot_for(start_hm: str) -> str:
    try:
        hour = int(str(start_hm or "")[:2])
    except ValueError:
        return "dinner"
    if hour < 10:
        return "breakfast"
    if hour < 14:
        return "lunch"
    if hour < 17:
        return "tea"
    if hour < 21:
        return "dinner"
    return "late_snack"


def _promote_improvised_dish_to_home_recipes(resolved_root: Path, dish_cn: str, *, now_iso: str) -> bool:
    """Ch.99: promote a dish improvised >= 2 times into the shared home recipe cards."""
    if any(t in dish_cn for t in getattr(_llm_planner, "VEG_FORBIDDEN_MEAT_TERMS", ())):
        return False
    try:
        from components.phone import home_hearth_view as _hhv_w56
    except Exception:
        return False
    try:
        rpath = _hhv_w56.recipes_path(resolved_root)
    except Exception:
        return False
    phone_dir = rpath.parent
    if _has_symlink_in_rel_path(resolved_root, phone_dir.name, rpath.name):
        return False
    _rlf_rc, barrier_rc = _load_forget_barrier_fail_closed_zero_write(resolved_root)
    if bool(barrier_rc.get("fail_closed")):
        return False
    try:
        rec_state, err = _hhv_w56.read_recipes_state(resolved_root)
        if err is not None and rpath.exists():
            return False
        new_state, changed, card, reason = _hhv_w56.upsert_recipe(
            rec_state,
            recipe_id=None,
            title=dish_cn,
            memo="冰箱余料即兴做过两回，味道稳了，记成家常菜",
            author_side="her",
            now_iso=now_iso,
        )
        if reason is not None or not changed or card is None:
            return False
        _hhv_w56.write_recipes_state(resolved_root, new_state)
        return True
    except Exception:
        return False


def _settle_live_home_meal_improvisation(
    resolved_root: Path,
    state: dict[str, Any],
    *,
    p_start: str,
    safe_slot_tok: str,
    done_key: str,
    now_iso: str,
    settled_events: list[str],
) -> str:
    """Ch.98/99: improvise a plant-based home meal from pantry leftovers when matter space exists."""
    if not _w56_rel_file_ok(resolved_root, *_W56_MATTER_REL):
        return ""
    try:
        from components.world.scripts import v08_universal_matter as _um_meal
    except Exception:
        return ""
    _recipes_unused, dislikes = _read_recipes_and_dislikes_zero_write(resolved_root, veg_default=True)
    meal_slot = _w56_meal_slot_for(p_start)
    if meal_slot not in tuple(getattr(_um_meal, "VALID_MEAL_SLOTS", ()) or (meal_slot,)):
        meal_slot = "dinner"
    try:
        res = _um_meal.improvise_home_meal_from_pantry(
            resolved_root,
            meal_slot=meal_slot,
            prefer_leftovers=True,
            dislikes=tuple(dislikes),
            actor_side="subject",
            operation_key=f"v09_meal_improv:{safe_slot_tok}"[:120],
            now_iso=now_iso,
        )
    except Exception:
        return ""
    if (
        not isinstance(res, Mapping)
        or not res.get("ok")
        or str(res.get("status") or "") != "applied"
        or res.get("idempotent_replay")
    ):
        return ""
    dish_cn = _strip_so(str(res.get("dish_name_cn") or res.get("dish_label_cn") or "")).strip()[:24]
    if not dish_cn:
        return ""
    settled_events.append(f"meal_improvised:{done_key}")
    counts = state.get("improvised_dish_counts")
    if not isinstance(counts, dict):
        counts = {}
    counts[dish_cn] = _safe_int(counts.get(dish_cn), 0) + 1
    if len(counts) > 24:
        for stale_key in sorted(counts, key=lambda k: (counts[k], k))[: len(counts) - 24]:
            if stale_key != dish_cn:
                counts.pop(stale_key, None)
    state["improvised_dish_counts"] = counts
    promoted_list = [str(x) for x in (state.get("promoted_home_recipes") or []) if isinstance(x, str)]
    promoted = False
    if counts[dish_cn] >= 2 and dish_cn not in promoted_list:
        if _promote_improvised_dish_to_home_recipes(resolved_root, dish_cn, now_iso=now_iso):
            promoted = True
            promoted_list.append(dish_cn)
            state["promoted_home_recipes"] = promoted_list[-12:]
            settled_events.append(f"home_recipe_promoted:{done_key}")
    note = f"翻了翻冰箱余料，现做了一份{dish_cn}"
    return f"{note}，顺手记进了家常菜谱" if promoted else note


def _settle_return_home_stale_discovery(
    resolved_root: Path,
    state: dict[str, Any],
    *,
    local_date: str,
    return_key: str,
    now_iso: str,
    settled_events: list[str],
) -> str:
    """Ch.98: on returning home, notice objects moved while away (non-omniscient), then re-observe."""
    rlf_mod, barrier = _load_forget_barrier_fail_closed_zero_write(resolved_root)
    if bool(barrier.get("fail_closed")):
        return ""
    stale_rows: list[tuple[str, str]] = []
    matter_doc = _w56_read_rel_doc(resolved_root, *_W56_MATTER_REL)
    objs = matter_doc.get("matter_objects") if isinstance(matter_doc, Mapping) else None
    if isinstance(objs, Mapping):
        for oid, row in sorted(objs.items()):
            if not isinstance(row, Mapping) or row.get("impression_stale") is not True:
                continue
            if _is_forget_blocked_safe(rlf_mod, barrier, row, (oid,)):
                continue
            lbl = _strip_so(str(row.get("label_cn") or row.get("name_cn") or "")).strip()[:16]
            if lbl:
                stale_rows.append((str(oid), lbl))
    craft_labels: list[str] = []
    hc_doc = _w56_read_rel_doc(resolved_root, "world", "v05_home_craft.json")
    if isinstance(hc_doc, Mapping):
        for key in ("object_patina", "home_objects"):
            for row in hc_doc.get(key) or []:
                if isinstance(row, Mapping) and row.get("impression_stale") is True and not _is_forget_blocked_safe(
                    rlf_mod, barrier, row, (row.get("object_id"),)
                ):
                    lbl = _strip_so(str(row.get("label_cn") or row.get("name_cn") or "")).strip()[:16]
                    if lbl:
                        craft_labels.append(lbl)
    labels = [lbl for _oid, lbl in stale_rows[:2]] + craft_labels[: max(0, 2 - len(stale_rows[:2]))]
    if not labels:
        return ""
    if stale_rows:
        try:
            from components.world.scripts import v08_universal_matter as _um_stale
            for oid, _lbl in stale_rows[:2]:
                try:
                    _um_stale.apply_matter_action(
                        resolved_root,
                        {"action": "OBSERVE_OBJECT", "object_id": oid},
                        actor_side="subject",
                        operation_key=f"v09_stale_ack:{_w56_safe_tok(return_key, 48)}:{oid}"[:120],
                        now_iso=now_iso,
                    )
                    settled_events.append(f"stale_acknowledged:{oid}")
                except Exception:
                    continue
        except Exception:
            pass
    trace_cn = f"回到家，留意到「{'、'.join(labels)}」好像不在原来的位置，看来出门时被挪过"
    _append_settled_trace(
        state,
        local_date=local_date,
        slot_key=f"stale:{return_key}",
        now_iso=now_iso,
        primitive="free_home",
        summary_cn=trace_cn,
    )
    settled_events.append(f"stale_discovery:{return_key}")
    return trace_cn


def _is_real_rainy_weather(resolved_root: Optional[Path], now_dt: datetime) -> bool:
    """Real (instance/neighborhood) rain only -- a seasonal default never counts as rain."""
    if resolved_root is None:
        return False
    try:
        outfit = _build_weather_outfit(resolved_root, now_dt, accessories=[])
        if str(outfit.get("source") or "") == "instance_weather" and bool(outfit.get("umbrella_needed")):
            return True
    except Exception:
        pass
    nb_doc = _w56_read_rel_doc(resolved_root, "world", "v04_neighborhood_state.json")
    env = nb_doc.get("environment") if isinstance(nb_doc, Mapping) and isinstance(nb_doc.get("environment"), Mapping) else {}
    w_txt = str(env.get("weather") or "").strip().lower()
    return any(tok in w_txt for tok in ("rain", "storm", "shower", "drizzle", "雨"))


def _settle_rainy_ginger_soup_courtesy(
    resolved_root: Path,
    *,
    now_dt: datetime,
    now_iso: str,
    venue_hay: str,
    meal_key: str,
    rt_path: Optional[Path],
    settled_events: list[str],
) -> str:
    """Ch.129: auto-redeem an active ``rainy_ginger_soup_bonus`` on a real rainy eatery meal (coin 0)."""
    if not any(tok in venue_hay.lower() for tok in _W56_EATERY_TOKENS):
        return ""
    lv_doc = _w56_read_rel_doc(resolved_root, "world", "v05_town_livelihood.json")
    if not isinstance(lv_doc, Mapping) or not _is_real_rainy_weather(resolved_root, now_dt):
        return ""
    rlf_mod, barrier = _load_forget_barrier_fail_closed_zero_write(resolved_root)
    if bool(barrier.get("fail_closed")):
        return ""
    target: Optional[Mapping[str, Any]] = None
    for row in lv_doc.get("town_courtesies") or []:
        if not isinstance(row, Mapping) or str(row.get("courtesy_kind") or "") != "rainy_ginger_soup_bonus":
            continue
        if str(row.get("status") or "active").strip().lower() != "active" or _safe_int(row.get("remaining_uses"), 0) <= 0:
            continue
        if _is_forget_blocked_safe(rlf_mod, barrier, row, (row.get("courtesy_id"), row.get("regular_id"))):
            continue
        target = row
        break
    if target is None:
        return ""
    try:
        from components.world.scripts import v05_town_livelihood as _tl_w56
        res = _tl_w56.grant_or_redeem_town_courtesy(
            resolved_root,
            op="redeem",
            courtesy_kind="rainy_ginger_soup_bonus",
            target_id=str(target.get("courtesy_id") or target.get("target_id") or ""),
            operation_key=f"v09_ginger_{_w56_safe_tok(meal_key, 80)}"[:96],
            now_iso=now_iso,
        )
    except Exception:
        return ""
    if not isinstance(res, Mapping) or not res.get("ok") or _safe_int(res.get("coin_reward"), 0) != 0:
        return ""
    if rt_path is not None and not res.get("idempotent_replay"):
        _mutate_runtime_metrics(rt_path, fatigue_delta=-0.04, thirst_delta=-0.06)
    settled_events.append(f"ginger_soup_courtesy:{meal_key}")
    return "雨天的简餐多了一碗驱寒热姜汤，身子暖了些"


def _w56_runtime_fatigue_zero_write(rt_path: Optional[Path]) -> Optional[float]:
    if rt_path is None or not _is_regular_file(rt_path):
        return None
    doc = _read_json_readonly(rt_path)
    som = doc.get("somatic") if isinstance(doc, Mapping) and isinstance(doc.get("somatic"), Mapping) else {}
    try:
        return float(som.get("fatigue"))
    except (TypeError, ValueError):
        return None


def _read_low_mood_spell_zero_write(resolved_root: Optional[Path], now_dt: datetime) -> dict[str, Any]:
    """Dynamic ``in_low_mood_spell`` via ``derive_weekly_low_mood_window`` (zero-write)."""
    doc = _w56_read_rel_doc(resolved_root, "phone", "emotional_tension.json")
    if not isinstance(doc, Mapping):
        return {}
    seed = str(doc.get("instance_seed") or "").strip()
    if not seed:
        return {}
    try:
        from components.phone import emotional_tension_view as _etv_lm
        win = _etv_lm.derive_weekly_low_mood_window(seed, now_dt)
        if not isinstance(win, Mapping):
            return {}
        s_dt = win.get("_start_dt")
        e_dt = win.get("_end_dt")
        if not isinstance(s_dt, datetime) or not isinstance(e_dt, datetime) or e_dt <= s_dt:
            return {}
        lm_dom = doc.get("low_mood_domain") if isinstance(doc.get("low_mood_domain"), Mapping) else {}
        key = str(win.get("window_key") or "")
        in_spell = bool(s_dt <= now_dt < e_dt) and str(lm_dom.get("self_lifted_window_key") or "") != key
        frac = max(0.0, min(1.0, (now_dt - s_dt).total_seconds() / max(1.0, (e_dt - s_dt).total_seconds())))
    except Exception:
        return {}
    return {"in_low_mood_spell": in_spell, "elapsed_fraction": round(frac, 3), "window_key": key}


def _maybe_lift_low_mood_by_self(
    resolved_root: Path,
    state: dict[str, Any],
    *,
    now_dt: datetime,
    now_iso: str,
    done_key: str,
    settled_events: list[str],
) -> bool:
    """Lift a dynamic low-mood spell by oneself once >= 50% of the window elapsed after rest."""
    lm = _read_low_mood_spell_zero_write(resolved_root, now_dt)
    if not lm.get("in_low_mood_spell") or float(lm.get("elapsed_fraction") or 0.0) < 0.5:
        return False
    wkey = str(lm.get("window_key") or "")
    if not wkey or str(state.get("low_mood_self_lifted_key") or "") == wkey:
        return False
    try:
        from components.phone import emotional_tension_view as _etv_lift
        lift_fn = getattr(_etv_lift, "lift_low_mood_by_self", None)
        if callable(lift_fn):
            lift_fn(resolved_root, now_iso=now_iso)
        else:
            _etv_lift.apply_emotional_tension_action(
                resolved_root,
                {"action": "lift_low_mood_by_self", "operation_key": f"v09_lift_{_w56_safe_tok(wkey, 32)}"},
                now=now_iso,
                subject_view=True,
            )
    except Exception:
        return False
    state["low_mood_self_lifted_key"] = wkey
    settled_events.append(f"low_mood_self_lifted:{wkey}:{done_key}")
    return True


def _maybe_decline_draining_npc_commitment(
    resolved_root: Path,
    *,
    rt_path: Optional[Path],
    now_dt: datetime,
    now_iso: str,
    op_tok: str,
) -> str:
    """Ch.43: politely record ``declined_draining`` on a casual non-urgent NPC commitment when drained."""
    soc_doc = _w56_read_rel_doc(resolved_root, "phone", "v03_embodied_social.json")
    eco = soc_doc.get("npc_ecology") if isinstance(soc_doc, Mapping) and isinstance(soc_doc.get("npc_ecology"), Mapping) else {}
    cms = eco.get("commitments") if isinstance(eco.get("commitments"), list) else []
    if not cms:
        return ""
    fatigue = _w56_runtime_fatigue_zero_write(rt_path)
    drained = (fatigue is not None and fatigue >= _W56_DRAIN_FATIGUE) or bool(
        _read_low_mood_spell_zero_write(resolved_root, now_dt).get("in_low_mood_spell")
    )
    if not drained:
        return ""
    rlf_mod, barrier = _load_forget_barrier_fail_closed_zero_write(resolved_root)
    if bool(barrier.get("fail_closed")):
        return ""
    for cm in cms:
        if not isinstance(cm, Mapping):
            continue
        if str(cm.get("status") or "").strip().lower() not in ("scheduled", "proposed", "accepted", "open"):
            continue
        if bool(cm.get("urgent")) or str(cm.get("priority") or "").strip().lower() in ("high", "urgent"):
            continue
        purpose = str(cm.get("purpose") or "")
        if any(tok in purpose.lower() for tok in _W56_URGENT_TOKENS):
            continue
        e_dt = _parse_iso_strict(cm.get("window_end_iso"))
        s_dt = _parse_iso_strict(cm.get("window_start_iso"))
        if e_dt is not None and e_dt < now_dt:
            continue
        if s_dt is not None and s_dt > now_dt + timedelta(hours=12):
            continue
        cid = str(cm.get("commitment_id") or "").strip()
        if not cid or _is_forget_blocked_safe(rlf_mod, barrier, cm, (cid, cm.get("npc_id"))):
            continue
        try:
            from components.phone import v03_embodied_social_view as _esv_dd
            d_code, _d_body = _esv_dd.mutate_v03_embodied_social_view(
                resolved_root,
                {
                    "action": "resolve_npc_commitment",
                    "commitment_id": cid,
                    "outcome": "declined_draining",
                    "note": "今天有些累，先礼貌地婉拒了，改天精神好些再约。",
                    "operation_key": f"v09_decline_{_w56_safe_tok(op_tok, 60)}"[:80],
                },
                actor_side="subject",
                now_iso=now_iso,
            )
        except Exception:
            return ""
        return cid if d_code == 200 else ""
    return ""


def _w56_read_spark_desires_zero_write(resolved_root: Path) -> list[dict[str, Any]]:
    doc = _w56_read_rel_doc(resolved_root, *_W56_SPARK_REL)
    if not isinstance(doc, Mapping):
        return []
    rlf_mod, barrier = _load_forget_barrier_fail_closed_zero_write(resolved_root)
    if bool(barrier.get("fail_closed")):
        return []
    out: list[dict[str, Any]] = []
    for row in doc.get("desires") or []:
        if not isinstance(row, Mapping) or str(row.get("status") or "") != "active":
            continue
        if _is_forget_blocked_safe(rlf_mod, barrier, row, (row.get("desire_id"),)):
            continue
        out.append(dict(row))
    return out


def _w56_find_matching_desire(resolved_root: Path, item_title: str, cat_id: str) -> Optional[dict[str, Any]]:
    title = str(item_title or "").strip()
    for row in _w56_read_spark_desires_zero_write(resolved_root):
        anchor = str(row.get("world_anchor") or "")
        text = str(row.get("text") or "")
        if (cat_id and cat_id in anchor) or (title and len(title) >= 2 and (title in text or title in anchor)):
            return row
    return None


def _settle_buy_desire_coupling(
    resolved_root: Path,
    *,
    outcome: str,
    item_title: str,
    cat_id: str,
    price_cents: int,
    p_eff: Mapping[str, Any],
    p_date: str,
    done_key: str,
    now_iso: str,
    settled_events: list[str],
) -> str:
    """Ch.130 window-shopping itch / friction bump and purchase satisfaction (zero-LLM)."""
    if not outcome or not _w56_rel_file_ok(resolved_root, *_W56_SPARK_REL):
        return ""
    try:
        from components.life.scripts import v05_dreams_desires_foreshadow as _v05_buy
    except Exception:
        return ""
    matched = _w56_find_matching_desire(resolved_root, item_title, cat_id)
    if outcome == "bought":
        if matched is None:
            eco = _read_economy_snapshot_zero_write(resolved_root, now_iso)
            disc = _safe_int(eco.get("discretionary_cents"), 0) if isinstance(eco, Mapping) and eco else 0
            if disc > 0 and price_cents > disc:
                settled_events.append(f"desire_guilty_indulgence:{done_key}")
                return "略超了这阵子的零花，心里有点小小的放纵感"
            return ""
        did = str(matched.get("desire_id") or "")
        pct = int(hashlib.sha256(f"{did}:{p_date}".encode("utf-8")).hexdigest()[:4], 16) % 100
        sat = "mild_letdown" if pct < _W56_DESIRE_LETDOWN_PCT else "proud_display"
        note = (
            "真拿到手反而有点平淡，比想象中普通些" if sat == "mild_letdown" else "终于带回家了，摆在显眼处多看了几眼"
        )
        try:
            sat_fn = getattr(_v05_buy, "resolve_desire_satisfaction", None)
            if callable(sat_fn):
                sat_fn(resolved_root, desire_id=did, satisfaction=sat, now_iso=now_iso)
            else:
                _v05_buy.resolve_subject_desire(
                    resolved_root, desire_id=did, status="fulfilled", resolution_note=f"{sat}:{note}"[:80], now_iso=now_iso,
                )
        except Exception:
            return ""
        settled_events.append(f"desire_satisfaction:{sat}:{done_key}")
        return note
    reason = {"keeper_reserved": "sour_grapes", "budget": "save_harder"}.get(outcome, "")
    if not reason:
        return ""
    try:
        if matched is not None:
            _v05_buy.record_desire_friction(
                resolved_root, desire_id=str(matched.get("desire_id") or ""), friction_reason=reason, now_iso=now_iso,
            )
        elif _w56_is_initialized_living_workspace(resolved_root) or bool(p_eff.get("desire_flow")):
            _v05_buy.record_subject_desire(
                resolved_root,
                layer="mid_itch",
                text=f"橱窗里看到的「{item_title[:16]}」一直挂在心上",
                origin="world_spark",
                category="cozy_comfort",
                world_anchor=f"window_shop:{cat_id or _w56_safe_tok(item_title, 24)}"[:64],
                friction_count=1,
                estimated_cost_jpy=max(0, int(price_cents)),
                requires_outing=True,
                now_iso=now_iso,
            )
        else:
            return ""
    except Exception:
        return ""
    settled_events.append(f"window_shopping_itch:{reason}:{done_key}")
    return {
        "sour_grapes": "心想反正也不是非要不可，说服自己算了",
        "save_harder": "默默记下，打算再攒一攒",
    }[reason]


def _maybe_tick_daily_desire_emergence(
    resolved_root: Path,
    state: dict[str, Any],
    *,
    local_date: str,
    boundary: bool,
    now_iso: str,
    settled_events: list[str],
) -> None:
    """Ch.130: once per day/evening boundary, zero-LLM lifecycle tick + autonomous emergence."""
    if not boundary or str(state.get("desire_emerge_date") or "") == local_date:
        return
    if not _w56_is_initialized_living_workspace(resolved_root):
        return
    try:
        from components.world.scripts import v05_world_director as _wd_cg
        cg_fn = getattr(_wd_cg, "is_calm_gate_quiet_or_cooldown_zero_write", None)
        calm_quiet = bool(cg_fn(resolved_root, now_iso=now_iso)) if callable(cg_fn) else False
    except Exception:
        calm_quiet = False
    try:
        from components.life.scripts import v05_dreams_desires_foreshadow as _v05_em
        _v05_em.tick_desire_lifecycle(resolved_root, now_iso=now_iso)
        if not calm_quiet:
            _v05_em.emerge_autonomous_desires(resolved_root, now_iso=now_iso)
    except Exception:
        return
    state["desire_emerge_date"] = local_date
    settled_events.append(f"desire_emergence:{local_date}:{'calm' if calm_quiet else 'open'}")


def _read_composable_discomfort_zero_write(resolved_root: Optional[Path], now_iso: str) -> bool:
    """Ch.51: active discomfort / chill / migraine / fatigue from the composable body pack."""
    if not _w56_rel_file_ok(resolved_root, "body", "v08_composable_body_pack.json"):
        return False
    try:
        from components.world.scripts import v08_composable_body as _cb_bias
        reader = getattr(_cb_bias, "project_composable_body_zero_write", None) or _cb_bias.read_composable_body_zero_write
        view = reader(resolved_root, has_subject_capability=True, now_iso=now_iso)
    except Exception:
        return False
    if not isinstance(view, Mapping):
        return False
    if view.get("active_optional_hints_cn") or str(view.get("general_discomfort_hint_cn") or "").strip():
        return True
    feeling = str(view.get("current_feeling_cn") or "")
    return any(tok in feeling for tok in ("不适", "酸", "痛", "寒", "冷", "胀", "乏", "疲"))


def _read_matter_corner_habits_zero_write(resolved_root: Optional[Path]) -> dict[str, Any]:
    """Ch.24/25: habitual corner/slot, corner nicknames & ceramic mug pen occupancy (zero-write)."""
    doc = _w56_read_rel_doc(resolved_root, *_W56_MATTER_REL)
    if not isinstance(doc, Mapping):
        return {}
    out: dict[str, Any] = {}
    nick_src = doc.get("zone_nicknames") if isinstance(doc.get("zone_nicknames"), Mapping) else doc.get("corner_nicknames")
    if isinstance(nick_src, Mapping):
        for zid in ("home_desk", "window_sill", "window_side"):
            nrow = nick_src.get(zid)
            nick = nrow.get("nickname_cn") if isinstance(nrow, Mapping) else nrow
            nick_s = _strip_so(str(nick or "")).strip()[:16]
            if nick_s:
                out.setdefault("desk_nickname_cn" if zid == "home_desk" else "window_nickname_cn", nick_s)
    objs = doc.get("matter_objects") if isinstance(doc.get("matter_objects"), Mapping) else {}
    for oid, row in sorted(objs.items()):
        if isinstance(row, Mapping) and bool(row.get("is_habitual_slot")) and row.get("preferred_home_slot"):
            out.setdefault("habitual_zone", str(row.get("preferred_home_slot"))[:32])
    for oid, row in sorted(objs.items()):
        if not isinstance(row, Mapping) or str(row.get("item_kind") or "") != "vessel":
            continue
        lbl = str(row.get("label_cn") or "")
        if "杯" not in lbl and "mug" not in str(oid).lower() and "cup" not in str(oid).lower():
            continue
        holds_pen = any(
            isinstance(c, Mapping)
            and str(c.get("parent_id") or "") == str(oid)
            and (str(c.get("item_kind") or "") == "tool" or "笔" in str(c.get("label_cn") or ""))
            for c in objs.values()
        )
        if holds_pen:
            out["mug_pen_holder_cn"] = _strip_so(lbl).strip()[:12] or "瓷杯"
            break
    return out


def _w56_walk_rows(node: Any, depth: int = 0) -> list[Mapping[str, Any]]:
    if depth > 5:
        return []
    rows: list[Mapping[str, Any]] = []
    if isinstance(node, Mapping):
        rows.append(node)
        for val in node.values():
            if isinstance(val, (Mapping, list)):
                rows.extend(_w56_walk_rows(val, depth + 1))
    elif isinstance(node, list):
        for val in node[:96]:
            if isinstance(val, (Mapping, list)):
                rows.extend(_w56_walk_rows(val, depth + 1))
    return rows[:512]


def _read_compromise_middle_hints_zero_write(resolved_root: Optional[Path]) -> list[str]:
    """Ch.103: active ``COMPROMISE_MIDDLE`` resolutions as middle-ground venue/activity hints."""
    hints: list[str] = []
    for rel in (("life", "v09_true_stance_state.json"), ("life", "v09_true_stance.json")):
        doc = _w56_read_rel_doc(resolved_root, *rel)
        if not isinstance(doc, Mapping):
            continue
        rlf_mod, barrier = _load_forget_barrier_fail_closed_zero_write(Path(resolved_root))  # type: ignore[arg-type]
        if bool(barrier.get("fail_closed")):
            return []
        for row in _w56_walk_rows(doc):
            if str(row.get("resolution_mode") or "").upper() != "COMPROMISE_MIDDLE":
                continue
            if str(row.get("status") or "active").strip().lower() in ("archived", "retired", "forgotten", "withdrawn"):
                continue
            if _is_forget_blocked_safe(rlf_mod, barrier, row, (row.get("stance_id"), row.get("record_id"))):
                continue
            adopted = str(row.get("adopted_action_choice_id") or "")
            cands: list[Any] = []
            for opt in row.get("options") or row.get("choices") or []:
                if isinstance(opt, Mapping) and adopted and adopted == str(
                    opt.get("option_id") or opt.get("choice_id") or opt.get("id") or ""
                ):
                    cands.append(opt.get("label_cn") or opt.get("title_cn") or opt.get("text_cn"))
            cands.extend((row.get("resolution_note_cn"), row.get("compromise_label_cn")))
            for cand in cands:
                txt = _strip_so(str(cand or "")).strip()[:40]
                if txt and txt not in hints:
                    hints.append(txt)
        if hints:
            break
    return hints[:4]


def _read_cooled_interest_tokens_zero_write(resolved_root: Optional[Path], now_dt: datetime) -> list[str]:
    """Ch.31: multi-week ``shifted_or_cooled`` / ``resting_for_now`` interest domains (zero-write)."""
    tokens: list[str] = []
    for rel in (
        ("state", "v02_personality_drift_state.json"),
        ("state", "v02_personality_drift_recheck.json"),
        ("phone", "v03_embodied_social.json"),
    ):
        doc = _w56_read_rel_doc(resolved_root, *rel)
        if not isinstance(doc, Mapping):
            continue
        for row in _w56_walk_rows(doc):
            axes = row.get("axes") if isinstance(row.get("axes"), Mapping) else {}
            stage_vals = {
                str(row.get(k) or "").strip().lower() for k in ("stage", "enjoyment", "interest_state", "status", "state")
            } | {str(axes.get("enjoyment") or "").strip().lower()}
            if not (stage_vals & _W56_COOLED_STAGES):
                continue
            since_dt = _parse_iso_strict(
                row.get("stage_since") or row.get("since") or row.get("cooled_at") or row.get("updated_at") or row.get("changed_at")
            )
            if since_dt is not None:
                try:
                    if (now_dt - since_dt).total_seconds() < _W56_COOLED_MIN_DAYS * 86400:
                        continue
                except Exception:
                    continue
            for key in ("domain_cn", "label_cn", "title_cn", "hobby_cn", "style_cn", "topic_cn", "name_cn", "domain", "topic"):
                txt = _strip_so(str(row.get(key) or "")).strip()[:12]
                if len(txt) >= 2:
                    if txt not in tokens:
                        tokens.append(txt)
                    break
    return tokens[:8]


def _read_routine_bias_zero_write(
    day_root: Optional[Path],
    now_dt: datetime,
    *,
    runtime_blocks: Sequence[Mapping[str, Any]] = (),
    has_subject_capability: bool = True,
) -> dict[str, Any]:
    """Aggregate Wave 56 slot-pick couplings; 100% zero-write, empty dict when nothing applies."""
    if day_root is None:
        return {}
    try:
        resolved_root = _resolve_day_root(day_root)
    except Exception:
        return {}
    now_iso = now_dt.replace(microsecond=0).isoformat()
    bias: dict[str, Any] = {}
    lm = _read_low_mood_spell_zero_write(resolved_root, now_dt)
    if lm.get("in_low_mood_spell"):
        bias["in_low_mood_spell"] = True
    if _read_composable_discomfort_zero_write(resolved_root, now_iso):
        bias["body_discomfort"] = True
    if bias.get("in_low_mood_spell") or bias.get("body_discomfort"):
        bias["prefer_rest_tea"] = True
    corner = _read_matter_corner_habits_zero_write(resolved_root)
    if corner:
        bias.update(corner)
    hints = _read_compromise_middle_hints_zero_write(resolved_root)
    if hints:
        bias["compromise_hints"] = hints
    cooled = _read_cooled_interest_tokens_zero_write(resolved_root, now_dt)
    if cooled:
        bias["cooled_tokens"] = cooled
    fixed: list[tuple[int, int]] = []
    for blk in runtime_blocks or ():
        if not isinstance(blk, Mapping):
            continue
        tag = " ".join(
            str(blk.get(k) or "") for k in ("schedule_kind", "obligation_kind", "kind", "flexibility", "source")
        ).upper()
        if "FIXED" not in tag:
            continue
        s_hm, e_hm = str(blk.get("start_hm") or ""), str(blk.get("end_hm") or "")
        if _HM_RE.match(s_hm) and _HM_RE.match(e_hm) and _hm_to_minutes(e_hm) > _hm_to_minutes(s_hm):
            fixed.append((_hm_to_minutes(s_hm), _hm_to_minutes(e_hm)))
    if fixed:
        bias["fixed_windows"] = fixed[:8]
    if _is_regular_file(resolved_root / "life" / "v06_desire_mainline.json"):
        ml_b = _read_desire_mainline_routine_cues_zero_write(
            resolved_root,
            now_iso=now_iso,
            include_subject_guidance=bool(has_subject_capability),
        )
        if bool(ml_b.get("active")):
            bias["desire_mainline_act"] = str(ml_b.get("current_act") or "")
            if str(ml_b.get("current_act") or "") == "act_3_bottleneck_and_crumpled_drafts" and (
                int(ml_b.get("crumpled_draft_count") or 0) >= 2
                or str(ml_b.get("recovery_stage") or "") in ("stuck", "breathing_space")
            ):
                bias["desire_bottleneck_rest"] = True
                bias["prefer_rest_tea"] = True
    return bias


def _w56_bigrams(text: str) -> set[str]:
    clean = re.sub(r"[\s，。、「」《》（）()·:：,.!?！？]+", "", str(text or ""))
    return {clean[i:i + 2] for i in range(max(0, len(clean) - 1))}


def _w56_template_matches(tpl: Mapping[str, Any], needles: Sequence[str], *, min_overlap: int = 1) -> bool:
    hay = f"{tpl.get('title_cn') or ''}{tpl.get('detail_cn') or ''}{tpl.get('location_cn') or ''}"
    hay_bi = _w56_bigrams(hay)
    for needle in needles:
        n = str(needle or "").strip()
        if not n:
            continue
        if n in hay or len(_w56_bigrams(n) & hay_bi) >= min_overlap:
            return True
    return False


def _interrupted_slot(marker: Optional[Mapping[str, Any]], now_dt: datetime) -> bool:
    if marker is None:
        return False
    ticked = _parse_iso_strict(marker.get("ticked_at"))
    return (bool(marker.get("interrupted")) or ticked is None or ticked > now_dt
            or _dwell.evaluate_host_gap(ticked, now_dt) is not None)


def _same_observed_slot(marker: Mapping[str, Any], projection: Mapping[str, Any]) -> bool:
    active = projection["current_activity"]
    return (marker.get("local_date") == projection["local_date"]
            and marker.get("kind") == active["kind"]
            and marker.get("started_hm") == active["started_hm"])


def _is_midnight_continuation_slot(
    prev_marker: Optional[Mapping[str, Any]],
    cur: Mapping[str, Any],
    local_date: str,
) -> bool:
    if not isinstance(prev_marker, Mapping) or not isinstance(cur, Mapping):
        return False
    p_date = str(prev_marker.get("local_date") or local_date)
    p_kind = str(prev_marker.get("kind") or "")
    p_prim = str(prev_marker.get("primitive") or "")
    cur_started = str(cur.get("started_hm") or "")
    cur_oid = str(cur.get("obligation_id") or "").strip()
    p_oid_raw = str(prev_marker.get("obligation_id") or "").strip()
    p_title_raw = str(prev_marker.get("title_cn") or "").strip()
    cur_title_raw = str(cur.get("title_cn") or "").strip()
    return (
        cur_started == "00:00"
        and p_date != local_date
        and str(cur.get("primitive") or "") == p_prim
        and (
            (bool(p_oid_raw) and p_oid_raw == cur_oid)
            or (
                bool(p_title_raw)
                and p_title_raw == cur_title_raw
                and p_kind == str(cur.get("kind") or "")
            )
        )
    )


def settle_slot_transition_effects(
    resolved_root: Path,
    state: dict[str, Any],
    prev_marker: Optional[Mapping[str, Any]],
    projection: Mapping[str, Any],
    now_dt: datetime,
) -> dict[str, Any]:
    """Idempotently settle physical body metabolism, verified shift pay, traces, and queue readiness."""

    settled_events: list[str] = []
    memory_events: list[dict[str, Any]] = []
    should_release_autonomy = False
    now_iso = now_dt.replace(microsecond=0).isoformat()
    local_date = str(projection.get("local_date") or now_dt.date().isoformat())
    cur = projection.get("current_activity")
    if not isinstance(cur, Mapping) or _interrupted_slot(prev_marker, now_dt):
        return {"settled_events": settled_events, "should_release_autonomy": False, "memory_events": memory_events}

    settled_keys = state.setdefault("settled_slot_keys", [])
    if not isinstance(settled_keys, list):
        settled_keys = []
        state["settled_slot_keys"] = settled_keys
    seen_keys = set(str(k) for k in settled_keys)
    rt_path = _find_body_runtime_path(resolved_root)

    def _mark_settled(key: str) -> None:
        if key not in seen_keys:
            seen_keys.add(key)
            settled_keys.append(key[:120])
            if len(settled_keys) > 64:
                del settled_keys[:-64]

    # 1. Settle completed previous slot when moving across a boundary
    cur_sig = f"{local_date}:{cur.get('kind') or ''}:{cur.get('started_hm') or ''}"
    if isinstance(prev_marker, Mapping):
        p_date = str(prev_marker.get("local_date") or local_date)
        p_kind = str(prev_marker.get("kind") or "")
        p_prim = str(prev_marker.get("primitive") or "")
        p_start = str(prev_marker.get("started_hm") or "")
        prev_sig = f"{p_date}:{p_kind}:{p_start}"
        done_key = f"done:{prev_sig}"
        is_midnight_continuation = _is_midnight_continuation_slot(prev_marker, cur, local_date)
        expected_end = _parse_iso_strict(prev_marker.get("ends_at"))
        if (not is_midnight_continuation and prev_sig != cur_sig and p_prim and done_key not in seen_keys
                and (expected_end is None or now_dt >= expected_end)):
            p_title = str(prev_marker.get("title_cn") or p_kind or p_prim).strip()[:32]
            p_eff = prev_marker.get("effect") if isinstance(prev_marker.get("effect"), Mapping) else {}
            p_verb = str(p_eff.get("verb") or "").upper()
            safe_slot_tok = re.sub(r"[^A-Za-z0-9_.:-]+", "_", f"{p_date}:{p_kind}:{p_start}")[:48]
            fat_d = 0.0
            hun_d = 0.0
            thi_d = 0.0
            trace_cn = ""
            arc_salience: Optional[float] = None

            if p_prim == "sleeping" or p_kind == "sleeping":
                fat_d = -0.28
                trace_cn = "睡醒后缓过来了"
            elif p_prim == "napping" or p_kind == "afternoon_nap" or p_verb == "REST_RECOVER":
                fat_d = -0.22 if str(p_eff.get("depth") or "") == "deep" else -0.12
                trace_cn = f"歇了会儿：{p_title}" if p_title not in ("午休", "自在生活") else "午间小憩缓神"
            elif p_verb == "EARN_SHIFT" and str(p_eff.get("gig_id") or "").strip():
                fat_d, thi_d = 0.13, 0.10
                gig_id = str(p_eff.get("gig_id") or "").strip()[:48]
                max_gigs = int(getattr(_llm_planner, "MAX_GIGS_PER_DAY", 1))
                if str(state.get("gigs_claimed_date") or "") != p_date:
                    state["gigs_claimed_date"] = p_date
                    state["gigs_claimed_today"] = []
                claimed_list = list(state.get("gigs_claimed_today") or [])
                if gig_id in claimed_list or len(claimed_list) >= max_gigs:
                    trace_cn = f"忙完了手头的「{p_title}」"
                else:
                    gig_pay = max(500, min(5000, _safe_int(p_eff.get("pay_cents"), 1200)))
                    raw_jk = str(p_eff.get("job_kind") or "proofreading_shift").strip()
                    paid_ok = False
                    try:
                        from components.phone import v03_ecology_view as _eco_gig
                        from components.world.scripts import v03_economy_illness_bridge as _eco_bridge
                        valid_jk = (
                            raw_jk
                            if raw_jk in getattr(_eco_bridge, "INDEPENDENT_JOB_KINDS", ())
                            else "proofreading_shift"
                        )
                        g_code, _g_body = _eco_gig.mutate_v03_ecology_view(
                            resolved_root,
                            {
                                "action": "complete_independent_work",
                                "job_kind": valid_jk,
                                "amount_cents": gig_pay,
                                "title": p_title or "小镇零工",
                                "work_ref": f"gig:{p_date}:{gig_id}"[:64],
                                "operation_key": f"v09_gig:{p_date}:{gig_id}"[:96],
                            },
                            actor_side="subject",
                            now_iso=now_iso,
                        )
                        if g_code == 200:
                            paid_ok = True
                            claimed_list.append(gig_id)
                            state["gigs_claimed_today"] = claimed_list[:4]
                            settled_events.append(f"gig_pay:{gig_id}:{done_key}")
                            arc_salience = 0.54
                    except Exception:
                        pass
                    trace_cn = f"忙完了「{p_title}」，拿到了这趟零工工钱" if paid_ok else f"去做了「{p_title}」"
                # --- W56 Ch.69: bind the gig venue against the active topology when not declared ---
                gig_venue_cn = _strip_so(str(p_eff.get("venue_cn") or "")).strip()[:20]
                if not gig_venue_cn:
                    _gig_node, gig_venue_cn = _bind_venue_to_topology_zero_write(
                        resolved_root,
                        f"{p_title} {p_eff.get('job_kind') or ''}",
                        canonical_spot=str(p_eff.get("venue_id") or p_eff.get("spot_id") or ""),
                    )
                if gig_venue_cn and gig_venue_cn not in trace_cn:
                    trace_cn = f"{trace_cn}（在{gig_venue_cn}）"[:110]
            elif p_prim == "engaged_away" or p_kind in ("in_class", "library_study", "club_activity"):
                fat_d, hun_d, thi_d = 0.12, 0.10, 0.12
                trace_cn = f"刚忙完「{p_title}」"
            elif p_verb == "BUY_SMALL_ITEM":
                fat_d, thi_d = 0.04, 0.05
                item_title = _strip_so(str(p_eff.get("item_title") or p_title or "日常小物")).strip()[:28] or "日常小物"
                venue_cn = _strip_so(str(p_eff.get("venue_cn") or "街角小店")).strip()[:24] or "街角小店"
                buy_goal_id = str(p_eff.get("goal_id") or "").strip()[:64]
                max_cap = 50000 if buy_goal_id else 5000
                unlock_via = str(p_eff.get("unlock_via") or "cash").strip().lower() or "cash"
                swap_item_ref = str(p_eff.get("swap_item_ref") or "").strip()[:96]
                trace_cn = f"逛了「{venue_cn}」，看了看「{item_title}」"

                cat_id = str(p_eff.get("catalog_item_id") or "").strip()[:64]
                matched_item_doc: Optional[Mapping[str, Any]] = None
                _wcc_buy_mod: Any = None
                buy_blocked = False
                val_res: Mapping[str, Any] = {}
                w56_buy_outcome = ""
                w56_price_paid = 0

                # Step 1: Pre-check dynamic catalog purchase (ITEM_SPOILED / KEEPER_SELF_RESERVED / out-of-stock / barrier)
                def _is_spoiled_doc(doc: Optional[Mapping[str, Any]]) -> bool:
                    if not isinstance(doc, Mapping):
                        return False
                    if doc.get("spoiled") is True:
                        return True
                    if str(doc.get("freshness") or "").strip().lower() == "spoiled":
                        return True
                    mp_sub = doc.get("matter_profile")
                    if isinstance(mp_sub, Mapping):
                        if mp_sub.get("spoiled") is True:
                            return True
                        if str(mp_sub.get("freshness") or "").strip().lower() == "spoiled":
                            return True
                    return False

                if _is_spoiled_doc(p_eff):
                    buy_blocked = True
                    trace_cn = f"在「{venue_cn}」看了看「{item_title}」，发现已经不新鲜了，先没买"
                    settled_events.append(f"buy_skipped:item_spoiled:{cat_id or 'inline'}:{done_key}")

                if cat_id and not buy_blocked:
                    try:
                        from components.world.scripts import world_content_catalog as _wcc_buy
                        _wcc_buy_mod = _wcc_buy
                        cat_snap = _wcc_buy.read_dynamic_catalog_zero_write(
                            resolved_root,
                            include_out_of_stock=True,
                            include_keeper_keepsakes=True,
                            now_iso=now_iso,
                        )
                        if cat_snap.get("barrier_fail_closed"):
                            buy_blocked = True
                            trace_cn = f"在「{venue_cn}」逛了一圈，先没买东西"
                            settled_events.append(f"buy_skipped:barrier:{cat_id}:{done_key}")
                        else:
                            cand_doc = (cat_snap.get("items_by_id") or {}).get(cat_id)
                            if isinstance(cand_doc, Mapping):
                                matched_item_doc = cand_doc
                            else:
                                for _ci in (cat_snap.get("items") or []):
                                    if isinstance(_ci, Mapping) and str(_ci.get("item_id") or _ci.get("catalog_item_id") or "") == cat_id:
                                        matched_item_doc = _ci
                                        break
                            val_target: Any = matched_item_doc if matched_item_doc is not None else cat_id
                            val_res = _wcc_buy.validate_catalog_purchase(
                                val_target,
                                day_root=resolved_root,
                                unlock_via=unlock_via,
                                swap_item_ref=swap_item_ref,
                                quantity=1,
                            )
                            val_rc = str(val_res.get("reason_code") or "")
                            if (
                                _is_spoiled_doc(matched_item_doc)
                                or val_rc
                                in (
                                    "ITEM_SPOILED",
                                    "KEEPER_SELF_RESERVED",
                                    "ITEM_OUT_OF_STOCK",
                                    "FORGET_BARRIER_BLOCKED",
                                    "UNSAFE_SYMLINK",
                                )
                                or (matched_item_doc is not None and not bool(val_res.get("allowed")))
                            ):
                                buy_blocked = True
                                if val_rc == "ITEM_SPOILED" or _is_spoiled_doc(matched_item_doc):
                                    trace_cn = f"在「{venue_cn}」看了看「{item_title}」，发现已经不新鲜了，先没买"
                                    settled_events.append(f"buy_skipped:item_spoiled:{cat_id}:{done_key}")
                                elif val_rc == "KEEPER_SELF_RESERVED":
                                    w56_buy_outcome = "keeper_reserved"
                                    trace_cn = f"在「{venue_cn}」看了看「{item_title}」，店主自留暂不出售，先收手了"
                                    settled_events.append(f"buy_skipped:keeper_reserved:{cat_id}:{done_key}")
                                elif val_rc == "ITEM_OUT_OF_STOCK":
                                    trace_cn = f"在「{venue_cn}」想买「{item_title}」，可惜已经售罄了"
                                    settled_events.append(f"buy_skipped:out_of_stock:{cat_id}:{done_key}")
                                else:
                                    trace_cn = f"在「{venue_cn}」看了看「{item_title}」，这次没买成"
                                    settled_events.append(f"buy_skipped:{val_rc.lower() or 'blocked'}:{cat_id}:{done_key}")
                    except Exception:
                        pass

                if not buy_blocked:
                    raw_eff_price = p_eff.get("price_cents")
                    item_catalog_price = (
                        _safe_int(matched_item_doc.get("price") or matched_item_doc.get("price_jpy"), 0)
                        if isinstance(matched_item_doc, Mapping)
                        else 0
                    )
                    if unlock_via in ("item_swap", "close_regular_courtesy") and bool(val_res.get("allowed")) and _safe_int(val_res.get("price_paid_jpy"), 0) == 0:
                        price_cents = 0
                    elif raw_eff_price is not None:
                        price_cents = max(1, min(max_cap, _safe_int(raw_eff_price, item_catalog_price or 1200)))
                    elif item_catalog_price > 0:
                        price_cents = max(1, min(max_cap, item_catalog_price))
                    else:
                        price_cents = 1200

                    # Step 2: Spend FIRST via v03_ecology_view (commit_spend=True) BEFORE any stock decrement
                    spend_ok = False
                    if price_cents == 0:
                        spend_ok = True
                    else:
                        try:
                            from components.phone import v03_ecology_view as _eco_view_buy
                        except ImportError:
                            _eco_view_buy = None  # type: ignore[assignment]
                        if _eco_view_buy is None:
                            # Genuine absence fallback only when economy module is unavailable
                            spend_ok = True
                        else:
                            try:
                                buy_payload: dict[str, Any] = {
                                    "action": "deliberate_purchase",
                                    "item_title": item_title,
                                    "price_cents": price_cents,
                                    "verdict": "afford_independently",
                                    "commit_spend": True,
                                    "shared_with_partner": True,
                                    "operation_key": f"v09_buy:{safe_slot_tok}"[:80],
                                }
                                if buy_goal_id and re.match(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$", buy_goal_id):
                                    buy_payload["goal_id"] = buy_goal_id
                                b_code, _b_body = _eco_view_buy.mutate_v03_ecology_view(
                                    resolved_root,
                                    buy_payload,
                                    actor_side="subject",
                                    now_iso=now_iso,
                                )
                                if b_code == 200:
                                    spend_ok = True
                                else:
                                    w56_buy_outcome = "budget"
                                    trace_cn = f"在「{venue_cn}」看了看「{item_title}」，掂量预算先放回去了"
                                    settled_events.append(f"buy_skipped:budget:{done_key}")
                            except Exception:
                                spend_ok = False
                                w56_buy_outcome = "budget"
                                trace_cn = f"在「{venue_cn}」看了看「{item_title}」，掂量预算先放回去了"

                    # Step 3: ONLY if spend succeeded -> decrement dynamic stock and verify dec_res["ok"] is True
                    if spend_ok:
                        dec_ok = True
                        if cat_id and matched_item_doc is not None and _wcc_buy_mod is not None:
                            dec_ok = False
                            try:
                                dec_res = _wcc_buy_mod.decrement_dynamic_item_stock(
                                    resolved_root,
                                    catalog_item_id=cat_id,
                                    purchase_intent_id=f"v09_cat:{safe_slot_tok}"[:96],
                                    quantity=1,
                                    unlock_via=unlock_via,
                                    swap_item_ref=swap_item_ref,
                                    now_iso=now_iso,
                                )
                                if isinstance(dec_res, Mapping) and dec_res.get("ok") is True:
                                    dec_ok = True
                                    settled_events.append(f"dyn_item:{cat_id}:{done_key}")
                                else:
                                    settled_events.append(f"buy_skipped:stock_dec_failed:{cat_id}:{done_key}")
                                    trace_cn = f"在「{venue_cn}」想买「{item_title}」，结账时货架已空"
                            except Exception:
                                dec_ok = False

                        if dec_ok:
                            settled_events.append(f"buy:{done_key}")
                            w56_buy_outcome = "bought"
                            w56_price_paid = int(price_cents)
                            jpy_str = f"{int(price_cents)}日元"
                            arc_done = (
                                _complete_arc_by_goal_purchase(
                                    state,
                                    goal_id=buy_goal_id,
                                    item_title=item_title,
                                    local_date=p_date,
                                    now_iso=now_iso,
                                )
                                if buy_goal_id
                                else None
                            )
                            if arc_done:
                                settled_events.append(f"arc_goal_complete:{arc_done['arc_id']}:{done_key}")
                                arc_salience = 0.75
                                trace_cn = f"攒够圆梦，把「{item_title}」抱回家了（花了{jpy_str}）"
                            elif price_cents == 0:
                                trace_cn = f"和店主换到了「{item_title}」（0日元）"
                            else:
                                trace_cn = f"顺手买了「{item_title}」（花了{jpy_str}）"

                            # Step 4: Apply somatic relief, thermal pulse, consumption memory & matter/portions preservation
                            if cat_id and matched_item_doc is not None:
                                tpl_id = str(matched_item_doc.get("template_id") or "").strip().lower()
                                mp_doc = (
                                    matched_item_doc.get("matter_profile")
                                    if isinstance(matched_item_doc.get("matter_profile"), Mapping)
                                    else {}
                                )
                                is_non_consumable = (
                                    tpl_id in _NON_CONSUMABLE_CATALOG_TEMPLATES
                                    or matched_item_doc.get("consumable") is False
                                )
                                portions_total = max(
                                    1,
                                    _safe_int(matched_item_doc.get("portions") or mp_doc.get("portions"), 1),
                                )
                                if is_non_consumable:
                                    if _register_bought_item_in_matter(
                                        resolved_root,
                                        cat_id=cat_id,
                                        item_title=item_title,
                                        item_doc=matched_item_doc,
                                        is_non_consumable=True,
                                        portions_remaining=1,
                                        warmth_effect="",
                                        safe_slot_tok=safe_slot_tok,
                                        now_iso=now_iso,
                                    ):
                                        settled_events.append(f"matter_item:{cat_id}:{done_key}")
                                else:
                                    warmth_eff = _apply_bought_consumable_somatic(
                                        resolved_root,
                                        cat_id=cat_id,
                                        item_title=item_title,
                                        item_doc=matched_item_doc,
                                        portions_total=portions_total,
                                        safe_slot_tok=safe_slot_tok,
                                        done_key=done_key,
                                        now_iso=now_iso,
                                        settled_events=settled_events,
                                    )
                                    consume_doc = copy.deepcopy(dict(matched_item_doc))
                                    for _sf_k in ("aroma_cn", "taste_note_cn", "sweetness_cn", "warmth_cn", "ingredients_cn"):
                                        if not consume_doc.get(_sf_k) and mp_doc.get(_sf_k):
                                            consume_doc[_sf_k] = copy.deepcopy(mp_doc[_sf_k])
                                    try:
                                        from components.life.scripts import v02_v03_daily_loop_bridge as _br_buy
                                        _br_buy.settle_dynamic_item_consumption(
                                            resolved_root, consume_doc, now_iso=now_iso,
                                        )
                                    except Exception:
                                        pass
                                    portions_remaining = max(0, portions_total - 1)
                                    if portions_remaining > 0:
                                        if _register_bought_item_in_matter(
                                            resolved_root,
                                            cat_id=cat_id,
                                            item_title=item_title,
                                            item_doc=matched_item_doc,
                                            is_non_consumable=False,
                                            portions_remaining=portions_remaining,
                                            warmth_effect=warmth_eff,
                                            safe_slot_tok=safe_slot_tok,
                                            now_iso=now_iso,
                                        ):
                                            settled_events.append(f"matter_portions:{cat_id}:{portions_remaining}:{done_key}")
                                    else:
                                        reuse_spec = matched_item_doc.get("reusable_container_spec")
                                        if isinstance(reuse_spec, Mapping) and reuse_spec:
                                            try:
                                                from components.world.scripts import personal_objects_taxonomy as _pot_buy
                                                _pot_buy.register_or_repurpose_object(
                                                    resolved_root,
                                                    object_id=f"reused_{cat_id}"[:40],
                                                    catalog_item_id=cat_id,
                                                    reusable_container_spec=dict(reuse_spec),
                                                    emptied_from_consumable=True,
                                                    consumable_portions_remaining=0,
                                                    origin_provenance={"source": "dynamic_catalog_consume", "item_id": cat_id},
                                                    actor_side="subject",
                                                    operation_key=f"v09_tin:{safe_slot_tok}"[:80],
                                                    now_iso=now_iso,
                                                )
                                                settled_events.append(f"tin_repurpose:{cat_id}:{done_key}")
                                            except Exception:
                                                pass
                # --- W56 Ch.130: window-shopping itch / friction bump & purchase satisfaction ---
                if w56_buy_outcome:
                    w56_desire_note = _settle_buy_desire_coupling(
                        resolved_root,
                        outcome=w56_buy_outcome,
                        item_title=item_title,
                        cat_id=cat_id,
                        price_cents=w56_price_paid or _safe_int(p_eff.get("price_cents"), 0),
                        p_eff=p_eff,
                        p_date=p_date,
                        done_key=done_key,
                        now_iso=now_iso,
                        settled_events=settled_events,
                    )
                    if w56_desire_note:
                        trace_cn = f"{trace_cn}，{w56_desire_note}"[:118]
            elif p_verb == "SOCIAL_INTERACT":
                fat_d, thi_d = 0.03, 0.04
                target_cn = _strip_so(str(p_eff.get("target_cn") or "街坊熟人")).strip()[:24] or "街坊熟人"
                venue_soc = _strip_so(str(p_eff.get("venue_cn") or p_title or "")).strip()[:24]
                note_cn = _strip_so(str(p_eff.get("note_cn") or p_title)).strip()[:48]
                trace_cn = f"和{target_cn}聊了会儿：{note_cn}" if note_cn else f"和{target_cn}打了个照面"
                # --- dynamic event participation (full doc + tea_tasting sample_stock + book_swap titles) ---
                soc_event_id = str(p_eff.get("event_id") or "").strip()[:64]
                if soc_event_id:
                    ev_extra_cn = _settle_dynamic_event_slot(
                        resolved_root,
                        event_id=soc_event_id,
                        safe_slot_tok=safe_slot_tok,
                        done_key=done_key,
                        title_cn=p_title or note_cn or "",
                        note_cn=note_cn or "",
                        now_iso=now_iso,
                        settled_events=settled_events,
                    )
                    if ev_extra_cn:
                        trace_cn = f"{trace_cn}，{ev_extra_cn}"[:110]
                # --- third space visit ---
                soc_spot_id = str(p_eff.get("spot_id") or "").strip()[:48]
                if soc_spot_id:
                    try:
                        from components.world.scripts import v05_living_town_engine as _lt_soc_sp
                        _lt_soc_sp.visit_third_space(
                            resolved_root,
                            spot_id=soc_spot_id,
                            visitor_side="subject",
                            now_iso=now_iso,
                        )
                        settled_events.append(f"third_space:{soc_spot_id}:{done_key}")
                    except Exception:
                        pass
                # --- acquaintance interaction ---
                soc_regular_id = str(p_eff.get("regular_id") or "").strip()[:48]
                if soc_regular_id:
                    try:
                        from components.world.scripts import v05_living_town_engine as _lt_soc_fav
                        _lt_soc_fav.log_neighbor_favor(
                            resolved_root,
                            regular_id=soc_regular_id,
                            favor_kind="social_chat",
                            note_cn=note_cn or p_title or "碰面聊了几句",
                            actor_side="subject",
                            now_iso=now_iso,
                        )
                        settled_events.append(f"acquaintance:{soc_regular_id}:{done_key}")
                    except Exception:
                        pass
                is_cafe_chat = any(tok in (venue_soc + target_cn) for tok in ("咖啡", "佐伯", "吧台"))
                if is_cafe_chat and _is_regular_file(resolved_root / "world" / "v04_neighborhood_state.json"):
                    try:
                        from components.world.scripts import v04_neighborhood_living as _v04_soc
                        _v04_soc.apply_v04_neighborhood_command(
                            resolved_root,
                            {
                                "action": "interact_cafe_resident",
                                "operation": "leave_cafe_coaster_note",
                                "coaster_note": note_cn or p_title or "路过打个招呼",
                                "operation_key": f"v09_social:{safe_slot_tok}"[:80],
                            },
                            actor_side="subject",
                            now_iso=now_iso,
                        )
                        settled_events.append(f"social:{done_key}")
                    except Exception:
                        pass
            elif p_verb == "SELF_CARE_RECOVER":
                fat_d, hun_d, thi_d = -0.16, -0.04, -0.14
                care_cn = _strip_so(str(p_eff.get("care_cn") or p_title or "温和休养")).strip()[:32] or "温和休养"
                trace_cn = f"照料了下自己：{care_cn}"
                ill_p, _ = _read_illness_phase_zero_write(resolved_root)
                if _is_regular_file(resolved_root / "phone" / "v03_ecology.json") and ill_p in _ILLNESS_SHOCK_PHASES:
                    try:
                        from components.phone import v03_ecology_view as _eco_care
                        c_code, _c_body = _eco_care.mutate_v03_ecology_view(
                            resolved_root,
                            {
                                "action": "advance_illness_recovery",
                                "target_now_iso": now_iso,
                                "rest_mode": "rest",
                                "operation_key": f"v09_care:{safe_slot_tok}"[:80],
                            },
                            actor_side="subject",
                            now_iso=now_iso,
                        )
                        if c_code == 200:
                            settled_events.append(f"care:{done_key}")
                    except Exception:
                        pass
            elif p_verb == "ADVANCE_ARC":
                fat_d, thi_d = 0.05, 0.05
                req_arc_id = str(p_eff.get("arc_id") or "").strip()
                req_arc_title = _strip_so(str(p_eff.get("arc_title_cn") or "")).strip()[:32]
                req_step_note = _strip_so(str(p_eff.get("step_note_cn") or p_title or "")).strip()[:64]
                req_complete = bool(p_eff.get("complete_step", True))
                arc_res = _advance_life_arc_in_state(
                    state,
                    arc_id=req_arc_id,
                    arc_title_cn=req_arc_title,
                    step_note_cn=req_step_note or p_title,
                    complete_step=req_complete,
                    local_date=p_date,
                    now_iso=now_iso,
                    resolved_root=resolved_root,
                )
                if arc_res and arc_res.get("completed_arc"):
                    trace_cn = f"主线收官「{arc_res['title_cn']}」：{req_step_note or p_title}"
                    settled_events.append(f"arc_complete:{arc_res['arc_id']}:{done_key}")
                    arc_salience = 0.68
                elif arc_res:
                    trace_cn = (
                        f"推进主线「{arc_res['title_cn']}」"
                        f"({arc_res['done_steps']}/{arc_res['total_steps']})：{req_step_note or p_title}"
                    )
                    settled_events.append(f"arc_step:{arc_res['arc_id']}:{done_key}")
                    arc_salience = 0.56
                else:
                    trace_cn = f"推进了手头计划「{p_title}」"
            elif p_verb == "USE_PROP":
                prop_label = str(
                    p_eff.get("target_cn") or p_eff.get("prop_ref") or p_eff.get("note_cn") or p_title
                ).strip()[:20]
                p_prop_ref = str(p_eff.get("prop_ref") or "").strip()
                safe_ref_tok = re.sub(r"[^A-Za-z0-9_.:-]+", "_", p_prop_ref or "prop")[:32]
                prop_op_key = f"v09_prop:{safe_slot_tok}:{safe_ref_tok}"[:96]
                if p_prop_ref == "kitchen:dish":
                    soc_prop_path = resolved_root / "phone" / "v03_embodied_social.json"
                    if _is_regular_file(soc_prop_path):
                        try:
                            from components.phone import v03_embodied_social_view as _esv_prop
                            sp_c, sp_b = _esv_prop.read_v03_embodied_social_view(
                                resolved_root, has_subject_capability=True, now_iso=now_iso
                            )
                            if sp_c == 200 and isinstance(sp_b, Mapping):
                                kp = (sp_b.get("data") or {}).get("kitchen") or sp_b.get("kitchen") or {}
                                for d_item in kp.get("cooked_dishes") or []:
                                    if (
                                        isinstance(d_item, Mapping)
                                        and not bool(d_item.get("spoiled"))
                                        and int(d_item.get("portions_remaining") or 0) > 0
                                    ):
                                        _esv_prop.mutate_v03_embodied_social_view(
                                            resolved_root,
                                            {
                                                "action": "consume_dish",
                                                "dish_id": str(d_item["dish_id"]),
                                                "operation_key": prop_op_key[:80],
                                            },
                                            actor_side="subject",
                                            now_iso=now_iso,
                                        )
                                        settled_events.append(f"prop_kitchen:{done_key}")
                                        break
                        except Exception:
                            pass
                    if rt_path is not None:
                        try:
                            from components.phone import somatic_comfort_view as _sc_prop
                            _sc_prop.apply_lived_needs_relief(
                                resolved_root,
                                hunger_relief=0.18,
                                thirst_relief=0.18,
                                receipt_id=f"v09_prop_need:{done_key}"[:80],
                                now_iso=now_iso,
                                auto_initialize=False,
                            )
                            settled_events.append(f"prop_somatic:{done_key}")
                        except Exception:
                            pass
                elif p_prop_ref == "somatic:garment":
                    som_prop_path = resolved_root / "phone" / "somatic_comfort.json"
                    if _is_regular_file(som_prop_path):
                        som_doc = _read_json_readonly(som_prop_path)
                        g_blk = som_doc.get("garment") if isinstance(som_doc, Mapping) and isinstance(som_doc.get("garment"), Mapping) else {}
                        if str(g_blk.get("dryness") or "").lower() in ("wet", "damp") and str(g_blk.get("state") or "").lower() != "hang":
                            try:
                                from components.phone import somatic_comfort_view as _sc_prop
                                _sc_prop.mutate_somatic_comfort_view(
                                    resolved_root,
                                    {
                                        "action": "hang_outerwear",
                                        "garment_id": str(g_blk.get("garment_id") or "daily_coat"),
                                        "hang_position": "entryway_rack",
                                    },
                                    actor_side="subject",
                                    now_iso=now_iso,
                                )
                                settled_events.append(f"prop_garment:{done_key}")
                            except Exception:
                                pass
                elif p_prop_ref == "neighborhood:plant":
                    if _settle_neighborhood_plant_prop(resolved_root, prop_op_key=prop_op_key, now_iso=now_iso):
                        settled_events.append(f"prop_plant:{done_key}")
                elif p_prop_ref == "craft:work":
                    if _settle_craft_work_prop(resolved_root, prop_op_key=prop_op_key, now_iso=now_iso):
                        settled_events.append(f"prop_craft:{done_key}")
                elif p_prop_ref == "world:commitment":
                    # --- W56 Ch.43: drained -> politely decline a casual NPC commitment first ---
                    w56_declined_cid = _maybe_decline_draining_npc_commitment(
                        resolved_root,
                        rt_path=rt_path,
                        now_dt=now_dt,
                        now_iso=now_iso,
                        op_tok=safe_slot_tok,
                    )
                    if w56_declined_cid:
                        settled_events.append(f"npc_declined_draining:{w56_declined_cid}:{done_key}")
                        trace_cn = "今天有些累，礼貌地推掉了一个闲聊的约，改天精神好些再去"
                    if _settle_world_commitment_prop(
                        resolved_root,
                        prop_op_key=prop_op_key,
                        now_iso=now_iso,
                        skip_social_appointments=bool(w56_declined_cid),
                    ):
                        settled_events.append(f"prop_commitment:{done_key}")
                elif p_prop_ref == "matter:soiled_cleanup":
                    if _settle_soiled_matter_cleanup_prop(resolved_root, prop_op_key=prop_op_key, now_iso=now_iso):
                        settled_events.append(f"prop_matter_cleanup:{done_key}")
            elif p_prim == "focused_home" or p_kind == "studying":
                if p_verb == "EXERT_FOCUS" and str(p_eff.get("load") or "") == "high":
                    fat_d, hun_d, thi_d = 0.14, 0.06, 0.10
                elif p_verb == "EXERT_FOCUS" and str(p_eff.get("load") or "") == "low":
                    fat_d, thi_d = 0.04, 0.05
                else:
                    fat_d, thi_d = 0.08, 0.08
                trace_cn = f"屋里忙完了「{p_title}」"
            elif p_prim == "casual_away" or p_kind == "errand_outing" or p_verb == "VISIT_PLACE":
                fat_d, thi_d = 0.05, 0.06
                trace_cn = f"外头逛了趟「{p_title}」"
                # --- dynamic event participation for VISIT_PLACE (full doc + tea_tasting + book_swap) ---
                vp_event_id = str(p_eff.get("event_id") or "").strip()[:64]
                if vp_event_id:
                    vp_ev_extra = _settle_dynamic_event_slot(
                        resolved_root,
                        event_id=vp_event_id,
                        safe_slot_tok=safe_slot_tok,
                        done_key=done_key,
                        title_cn=p_title or "",
                        note_cn=_strip_so(str(p_eff.get("note_cn") or "")).strip()[:48],
                        now_iso=now_iso,
                        settled_events=settled_events,
                    )
                    if vp_ev_extra:
                        trace_cn = f"{trace_cn}，{vp_ev_extra}"[:110]
                # --- elevation outing transition & moss_* shortcut unlock ---
                vp_venue_cn = _strip_so(str(p_eff.get("venue_cn") or "")).strip()[:28]
                vp_target_spot = _resolve_town_spot_for_outing(p_eff, p_title, vp_venue_cn, resolved_root)
                if vp_target_spot:
                    elev_fat_adj, elev_note_cn = _settle_outing_elevation_transition(
                        resolved_root,
                        target_spot=vp_target_spot,
                        from_spot=str(p_eff.get("from_spot") or "").strip().lower() or None,
                        carried_heavy=_safe_int(p_eff.get("carried_heavy_count"), 0),
                        safe_slot_tok=safe_slot_tok,
                        done_key=done_key,
                        now_iso=now_iso,
                        settled_events=settled_events,
                    )
                    fat_d = round(fat_d + elev_fat_adj, 4)
                    if elev_note_cn:
                        trace_cn = f"{trace_cn}（{elev_note_cn}）"[:118]
                # --- third space visit for VISIT_PLACE ---
                vp_spot_id = str(p_eff.get("spot_id") or "").strip()[:48]
                if vp_spot_id:
                    try:
                        from components.world.scripts import v05_living_town_engine as _lt_vp_sp
                        _lt_vp_sp.visit_third_space(
                            resolved_root,
                            spot_id=vp_spot_id,
                            visitor_side="subject",
                            now_iso=now_iso,
                        )
                        settled_events.append(f"third_space:{vp_spot_id}:{done_key}")
                    except Exception:
                        pass
                # --- acquaintance interaction for VISIT_PLACE ---
                vp_regular_id = str(p_eff.get("regular_id") or "").strip()[:48]
                if vp_regular_id:
                    try:
                        from components.world.scripts import v05_living_town_engine as _lt_vp_fav
                        _lt_vp_fav.log_neighbor_favor(
                            resolved_root,
                            regular_id=vp_regular_id,
                            favor_kind="visit_encounter",
                            note_cn=_strip_so(str(p_eff.get("note_cn") or p_title or "路过碰面")).strip()[:48],
                            actor_side="subject",
                            now_iso=now_iso,
                        )
                        settled_events.append(f"acquaintance:{vp_regular_id}:{done_key}")
                    except Exception:
                        pass
            elif p_prim == "free_home" and p_title not in ("", "自在生活", "午休"):
                fat_d, thi_d = 0.02, 0.02
                trace_cn = f"在屋里做了会儿「{p_title}」"

            # --- W56 Ch.98/99: live home meal improvisation from pantry leftovers ---
            w56_prev_away = bool(prev_marker.get("away_from_home")) or p_prim in ("engaged_away", "casual_away")
            if (
                p_prim in ("meal_prep", "eating")
                and not w56_prev_away
                and str(p_eff.get("source") or p_eff.get("mode") or "") != "buy"
            ):
                w56_meal_note = _settle_live_home_meal_improvisation(
                    resolved_root,
                    state,
                    p_start=p_start,
                    safe_slot_tok=safe_slot_tok,
                    done_key=done_key,
                    now_iso=now_iso,
                    settled_events=settled_events,
                )
                if w56_meal_note:
                    trace_cn = f"{trace_cn}，{w56_meal_note}"[:118] if trace_cn else w56_meal_note

            # --- W56: lift a dynamic low-mood spell by oneself after a restorative activity ---
            if not w56_prev_away and p_prim != "sleeping" and (
                p_prim == "napping"
                or p_verb in ("REST_RECOVER", "SELF_CARE_RECOVER")
                or (p_verb == "USE_PROP" and fat_d < 0.0)
            ):
                _maybe_lift_low_mood_by_self(
                    resolved_root,
                    state,
                    now_dt=now_dt,
                    now_iso=now_iso,
                    done_key=done_key,
                    settled_events=settled_events,
                )

            if rt_path is not None and (fat_d != 0.0 or hun_d != 0.0 or thi_d != 0.0):
                if _mutate_runtime_metrics(rt_path, fatigue_delta=fat_d, hunger_delta=hun_d, thirst_delta=thi_d):
                    settled_events.append(f"body:{done_key}")

            # Verified shift pay ONLY when the settled block carries real positive pay_cents from an obligation
            pay_cents = _safe_int(prev_marker.get("pay_cents"), 0)
            p_oid = str(prev_marker.get("obligation_id") or "").strip()
            is_gig_block = bool(str(p_eff.get("gig_id") or "").strip())
            if pay_cents > 0 and p_prim in ("engaged_away", "focused_home") and not is_gig_block:
                try:
                    from components.phone import v03_ecology_view as _eco_view
                    from components.world.scripts import v03_economy_illness_bridge as _eco_bridge
                    raw_jk = str(prev_marker.get("job_kind") or "").strip()
                    valid_jk = (
                        raw_jk
                        if raw_jk in getattr(_eco_bridge, "INDEPENDENT_JOB_KINDS", ())
                        else "proofreading_shift"
                    )
                    w_code, _w_body = _eco_view.mutate_v03_ecology_view(
                        resolved_root,
                        {
                            "action": "complete_independent_work",
                            "job_kind": valid_jk,
                            "amount_cents": min(50_000, int(pay_cents)),
                            "title": p_title or "排班工作",
                            "work_ref": (p_oid or f"shift_{p_date}_{p_start}")[:64],
                            "operation_key": f"v09_shift:{p_date}:{p_oid or p_kind}:{p_start}"[:96],
                        },
                        actor_side="subject",
                        now_iso=now_iso,
                    )
                    if w_code == 200:
                        settled_events.append(f"pay:{done_key}")
                except Exception:
                    pass

            if trace_cn and p_prim != "focused_home" and p_verb != "ADVANCE_ARC":
                _append_settled_trace(
                    state,
                    local_date=p_date,
                    slot_key=done_key,
                    now_iso=now_iso,
                    primitive=p_prim,
                    summary_cn=trace_cn,
                )
                settled_events.append(f"trace:{done_key}")
                if (
                    p_prim in ("engaged_away", "focused_home", "casual_away")
                    or p_verb in (
                        "USE_PROP",
                        "VISIT_PLACE",
                        "BUY_SMALL_ITEM",
                        "SOCIAL_INTERACT",
                        "SELF_CARE_RECOVER",
                        "ADVANCE_ARC",
                        "EARN_SHIFT",
                    )
                    or (p_prim == "free_home" and p_title not in ("", "自在生活", "午休"))
                ):
                    src_refs: dict[str, str] = {
                        "slot_key": done_key,
                        "trace_cn": trace_cn,
                    }
                    if p_oid:
                        src_refs["obligation_id"] = p_oid
                    if p_title:
                        src_refs["title_cn"] = p_title
                    if p_verb == "USE_PROP" and str(p_eff.get("prop_ref") or "").strip():
                        src_refs["prop_ref"] = str(p_eff.get("prop_ref") or "").strip()[:48]
                    if p_verb == "ADVANCE_ARC" and str(p_eff.get("arc_id") or "").strip():
                        src_refs["arc_id"] = str(p_eff.get("arc_id") or "").strip()[:48]
                    if p_verb == "EARN_SHIFT" and str(p_eff.get("gig_id") or "").strip():
                        src_refs["gig_id"] = str(p_eff.get("gig_id") or "").strip()[:48]
                    salience_val = (
                        arc_salience
                        if arc_salience is not None
                        else (0.50 if (pay_cents > 0 or p_verb in ("USE_PROP", "VISIT_PLACE", "EARN_SHIFT")) else 0.44)
                    )
                    memory_events.append({
                        "episode_key": f"v09_dl:{done_key}"[:120],
                        "domain": "v09_daily_living",
                        "topic": p_title or p_prim,
                        "exact_detail": trace_cn,
                        "gist_summary": trace_cn,
                        "occurred_at": now_iso,
                        "emotional_salience": salience_val,
                        "source_refs": src_refs,
                    })

            # --- W34: bounded inquiry evidence (requires REAL concrete evidence, never auto-epiphany) ---
            _inq_id = str(p_eff.get("inquiry_id") or "").strip()[:64]
            _inq_evidence = str(
                p_eff.get("clue_note_cn") or p_eff.get("evidence_note_cn") or ""
            ).strip()[:200]
            if _inq_id and _inq_evidence and f"inquiry_evidence:{_inq_id}:{done_key}" not in seen_keys:
                try:
                    from components.life.scripts import v02_agency_depth_engine as _v02_inq_ev
                    _v02_inq_ev.record_inquiry_evidence(
                        resolved_root,
                        inquiry_id=_inq_id,
                        note=_inq_evidence,
                        source_ref=f"v09:{done_key}"[:80],
                        operation_key=f"v09_inq:{safe_slot_tok}"[:80],
                        now_iso=now_iso,
                    )
                    settled_events.append(f"inquiry_evidence:{_inq_id}:{done_key}")
                except Exception:
                    pass

            # --- W34: daily high-frequency satiation tracking (CONSUME_MEAL / BUY_SMALL_ITEM / USE_PROP) ---
            _sat_label = ""
            _sat_domain = ""
            if p_verb == "CONSUME_MEAL":
                _sat_label = str(
                    p_eff.get("dish_cn") or p_eff.get("item_title") or ""
                ).strip()[:48]
                _sat_domain = "meal"
            elif p_verb in ("BUY_SMALL_ITEM", "USE_PROP"):
                _sat_label = str(
                    p_eff.get("item_title") or p_eff.get("target_cn")
                    or p_eff.get("prop_ref") or ""
                ).strip()[:48]
                _sat_domain = str(p_eff.get("domain_key") or "daily_item").strip()[:48]
            if _sat_label and _sat_domain:
                try:
                    from components.life.scripts import v02_agency_depth_engine as _v02_sat_ev
                    _v02_sat_ev.apply_agency_depth_mutation(
                        resolved_root,
                        {
                            "action": "record_exposure_satiation",
                            "domain": _sat_domain,
                            "title": _sat_label,
                            "operation_key": f"v09_sat:{safe_slot_tok}"[:80],
                        },
                        actor_side="subject",
                        now_iso=now_iso,
                    )
                    settled_events.append(f"satiation:{_sat_domain}:{done_key}")
                except Exception:
                    pass

            # --- W34: second-order rule compliance / gentle breach ---
            _so_rule_id = str(p_eff.get("second_order_rule_id") or prev_marker.get("second_order_rule_id") or "").strip()[:64]
            _so_broken = bool(p_eff.get("rule_broken") or prev_marker.get("rule_broken"))
            _so_complied = bool(p_eff.get("rule_complied") or prev_marker.get("rule_complied"))
            if _so_rule_id and (_so_broken or _so_complied):
                try:
                    from components.life.scripts import v02_agency_depth_engine as _v02_so_ev
                    _so_effect = "COMPLIED" if _so_complied else "DEFERRED"
                    _so_reason = str(p_eff.get("rule_reason_cn") or "").strip()[:120]
                    _v02_so_ev.record_second_order_enforcement(
                        resolved_root,
                        rule_id=_so_rule_id,
                        rule_title=str(p_eff.get("rule_title") or p_title or "").strip()[:80] or _so_rule_id,
                        candidate_ref=f"v09:{done_key}"[:80],
                        candidate_title=p_title or p_prim or "daily_slot",
                        effect=_so_effect,
                        reason_cn=_so_reason,
                        now_iso=now_iso,
                    )
                    settled_events.append(f"so_rule:{_so_rule_id}:{done_key}")
                except Exception:
                    pass

            _mark_settled(done_key)

        prev_away = bool(prev_marker.get("away_from_home")) or p_prim in ("engaged_away", "casual_away")
        prev_sleep = bool(prev_marker.get("quiet_sleep")) or p_prim in ("sleeping", "napping")
        cur_away = bool(cur.get("away_from_home")) or str(cur.get("primitive") or "") in ("engaged_away", "casual_away")
        cur_sleep = bool(cur.get("quiet_sleep")) or str(cur.get("primitive") or "") in ("sleeping", "napping")
        if (prev_away or prev_sleep) and not cur_away and not cur_sleep:
            should_release_autonomy = True
        # --- W56 Ch.98: gentle non-omniscient discovery of objects moved while TA was out ---
        w56_return_key = f"home_return:{prev_sig}"
        if prev_away and not cur_away and not cur_sleep and w56_return_key not in seen_keys:
            _settle_return_home_stale_discovery(
                resolved_root,
                state,
                local_date=local_date,
                return_key=w56_return_key,
                now_iso=now_iso,
                settled_events=settled_events,
            )
            _mark_settled(w56_return_key)

    # 2. Settle entering meal / CONSUME_MEAL
    cur_prim = str(cur.get("primitive") or "")
    cur_kind = str(cur.get("kind") or "")
    cur_eff = cur.get("effect") if isinstance(cur.get("effect"), Mapping) else {}
    is_meal_entry = (
        cur_prim == "eating"
        or cur_kind == "eating"
        or str(cur_eff.get("verb") or "").upper() == "CONSUME_MEAL"
    )
    if is_meal_entry:
        meal_key = f"eat:{cur_sig}"
        if meal_key not in seen_keys:
            if rt_path is not None:
                try:
                    from components.phone import somatic_comfort_view as _sc_view
                    _sc_view.apply_lived_needs_relief(
                        resolved_root,
                        hunger_relief=0.38,
                        thirst_relief=0.15,
                        receipt_id=f"v09_meal:{meal_key}"[:80],
                        now_iso=now_iso,
                        auto_initialize=False,
                    )
                    settled_events.append(f"meal_somatic:{meal_key}")
                except Exception:
                    pass
            soc_path = resolved_root / "phone" / "v03_embodied_social.json"
            if (
                not bool(cur.get("away_from_home"))
                and str(cur_eff.get("source") or cur_eff.get("mode") or "") != "buy"
                and _is_regular_file(soc_path)
            ):
                try:
                    from components.phone import v03_embodied_social_view as _esv
                    s_code, s_body = _esv.read_v03_embodied_social_view(
                        resolved_root, has_subject_capability=True, now_iso=now_iso
                    )
                    if s_code == 200 and isinstance(s_body, Mapping):
                        k_data = (s_body.get("data") or {}).get("kitchen") or s_body.get("kitchen") or {}
                        for dish in k_data.get("cooked_dishes") or []:
                            if (
                                isinstance(dish, Mapping)
                                and bool(dish.get("edible_now"))
                                and not bool(dish.get("spoiled"))
                                and int(dish.get("portions_remaining") or 0) > 0
                            ):
                                _esv.mutate_v03_embodied_social_view(
                                    resolved_root,
                                    {
                                        "action": "consume_dish",
                                        "dish_id": str(dish["dish_id"]),
                                        "operation_key": f"v09_eat_{meal_key}"[:80],
                                    },
                                    actor_side="subject",
                                    now_iso=now_iso,
                                )
                                settled_events.append(f"meal_kitchen:{meal_key}")
                                break
                except Exception:
                    pass
            dish_label = str(cur.get("dish_cn") or cur_eff.get("dish_cn") or cur.get("title_cn") or "热餐").strip()[:24]
            meal_summary_cn = f"吃了{dish_label}"
            # --- W56 Ch.129: rainy eatery meal auto-redeems an active ginger-soup courtesy (coin 0) ---
            if bool(cur.get("away_from_home")) or str(cur_eff.get("source") or cur_eff.get("mode") or "") == "buy":
                ginger_note = _settle_rainy_ginger_soup_courtesy(
                    resolved_root,
                    now_dt=now_dt,
                    now_iso=now_iso,
                    venue_hay=" ".join(
                        str(x or "")
                        for x in (
                            cur.get("location_cn"),
                            cur.get("title_cn"),
                            cur_eff.get("venue_cn"),
                            cur_eff.get("venue_id"),
                        )
                    ),
                    meal_key=meal_key,
                    rt_path=rt_path,
                    settled_events=settled_events,
                )
                if ginger_note:
                    meal_summary_cn = f"{meal_summary_cn}，{ginger_note}"
            _append_settled_trace(
                state,
                local_date=local_date,
                slot_key=meal_key,
                now_iso=now_iso,
                primitive=cur_prim or "eating",
                summary_cn=meal_summary_cn,
            )
            _mark_settled(meal_key)

    # 3. Bounded 0-LLM v03_clock_evaporation meaningless idle & evaporable fragment lifecycle
    _prev_sig_idle = (
        f"{str(prev_marker.get('local_date') or local_date)}:{str(prev_marker.get('kind') or '')}:{str(prev_marker.get('started_hm') or '')}"
        if isinstance(prev_marker, Mapping)
        else ""
    )
    _done_key_idle = f"done:{_prev_sig_idle}" if _prev_sig_idle else f"enter:{cur_sig}"
    _safe_tok_idle = re.sub(r"[^A-Za-z0-9_.:-]+", "_", _prev_sig_idle or cur_sig)[:48]
    _settle_clock_evaporation_idle_transition(
        resolved_root,
        prev_marker=prev_marker,
        cur=cur,
        cur_sig=cur_sig,
        prev_sig=_prev_sig_idle,
        done_key=_done_key_idle,
        safe_slot_tok=_safe_tok_idle,
        seen_keys=seen_keys,
        mark_settled_fn=_mark_settled,
        now_iso=now_iso,
        settled_events=settled_events,
    )

    # 4. W56 Ch.130: once per day/evening boundary zero-LLM desire lifecycle + emergence
    _w56_boundary = str(cur.get("started_hm") or "") >= "18:00" or (
        isinstance(prev_marker, Mapping) and str(prev_marker.get("local_date") or local_date) != local_date
    )
    _maybe_tick_daily_desire_emergence(
        resolved_root,
        state,
        local_date=local_date,
        boundary=_w56_boundary,
        now_iso=now_iso,
        settled_events=settled_events,
    )

    return {
        "settled_events": settled_events,
        "should_release_autonomy": should_release_autonomy,
        "memory_events": memory_events,
    }


# ---------------------------------------------------------------------------------------------
# Main Projection
# ---------------------------------------------------------------------------------------------


_LOCAL_FALLBACK_HOME_SEEDS: tuple[tuple[str, str, str, str], ...] = (
    ("泡杯温饮靠窗歇会儿", "泡一杯温水靠在窗边看会儿外头天色", "窗边", "window"),
    ("随手理一理桌面角落", "不赶时间，顺手把桌面零散小物件摆整齐", "书桌边", "desk"),
    ("翻几页闲书放松", "靠在沙发上随手翻几页手边读物", "沙发边", "sofa"),
    ("在屋里舒展缓神", "起身活动一下肩背，顺着自己的步调慢下来", "屋里", "sofa"),
    ("擦拭杯盏归置茶具", "把常用的杯子冲净擦干放回原处", "厨房", "kitchen"),
)


def _prop_to_fallback_template(
    prop: Mapping[str, Any],
    *,
    sick_leave: bool,
) -> Optional[dict[str, Any]]:
    pref = str(prop.get("prop_ref") or "").strip()
    if pref == "neighborhood:plant":
        return {
            "primitive": "free_home",
            "title_cn": "给窗台盆栽浇水透气",
            "detail_cn": "顺手看看窗台盆栽土色，浇一点清水",
            "location_cn": "窗台边",
            "room_zone": "window",
            "away_from_home": False,
            "effect": {"verb": "USE_PROP", "prop_ref": "neighborhood:plant", "target_cn": "窗台盆栽"},
        }
    if pref == "craft:work":
        return {
            "primitive": "free_home",
            "title_cn": "顺手理一理手头物件",
            "detail_cn": "在屋里安静把搁着的手作物件推进一角",
            "location_cn": "书桌边",
            "room_zone": "desk",
            "away_from_home": False,
            "effect": {"verb": "USE_PROP", "prop_ref": "craft:work", "target_cn": "手头手作"},
        }
    if pref == "world:commitment" and not sick_leave:
        return {
            "primitive": "casual_away",
            "title_cn": "顺路去处理店里待办",
            "detail_cn": "趁空档出门把记挂的待办留意办妥",
            "location_cn": "街角附近",
            "room_zone": None,
            "away_from_home": True,
            "effect": {"verb": "USE_PROP", "prop_ref": "world:commitment", "target_cn": "店里待办"},
        }
    if pref == "somatic:garment":
        return {
            "primitive": "free_home",
            "title_cn": "把微潮外衣挂开通风",
            "detail_cn": "顺手把玄关外衣抖平挂好晾干",
            "location_cn": "玄关",
            "room_zone": "entry",
            "away_from_home": False,
            "effect": {"verb": "USE_PROP", "prop_ref": "somatic:garment", "target_cn": "外衣"},
        }
    if pref == "kitchen:dish":
        return {
            "primitive": "free_home",
            "title_cn": "温一碗厨房现成吃食",
            "detail_cn": "把厨房留着的热食温一温慢用",
            "location_cn": "厨房",
            "room_zone": "kitchen",
            "away_from_home": False,
            "effect": {"verb": "USE_PROP", "prop_ref": "kitchen:dish", "target_cn": "厨房热食"},
        }
    if pref == "workbench:work":
        return {
            "primitive": "free_home",
            "title_cn": "在桌面随手推进一点旧活",
            "detail_cn": "不赶进度，顺手理几笔桌面留着的事",
            "location_cn": "书桌边",
            "room_zone": "desk",
            "away_from_home": False,
            "effect": {"verb": "USE_PROP", "prop_ref": "workbench:work", "target_cn": "桌面待续"},
        }
    if pref == "ecology:illness":
        return {
            "primitive": "free_home",
            "title_cn": "温水裹毯安静养神",
            "detail_cn": "放慢动作喝口温水，在屋里安静歇息",
            "location_cn": "卧室床边",
            "room_zone": "bed",
            "away_from_home": False,
            "effect": {"verb": "REST_RECOVER", "depth": "light"},
        }
    meta = prop.get("meta") if isinstance(prop.get("meta"), Mapping) else {}
    if pref.startswith("dyn_item:") and not sick_leave:
        cid = str(meta.get("catalog_item_id") or pref.split(":", 1)[1]).strip()[:64]
        it_title = _strip_so(str(meta.get("item_title") or "店里上新小物")).strip()[:20] or "店里上新小物"
        it_price = max(1, _safe_int(meta.get("price_jpy"), 360))
        it_store = str(meta.get("store_id") or "街角小店").strip()[:24]
        return {
            "primitive": "casual_away",
            "title_cn": f"顺路去买{it_title}"[:28],
            "detail_cn": f"出门去店里挑一件{it_title}（约{it_price}日元）",
            "location_cn": it_store or "街角小店",
            "room_zone": None,
            "away_from_home": True,
            "effect": {
                "verb": "BUY_SMALL_ITEM",
                "catalog_item_id": cid,
                "item_title": it_title,
                "venue_cn": it_store or "街角小店",
                "price_cents": it_price,
            },
        }
    if pref.startswith("dyn_event:") and not sick_leave:
        eid = str(meta.get("event_id") or pref.split(":", 1)[1]).strip()[:64]
        ev_title = _strip_so(str(meta.get("title_cn") or "街区小聚")).strip()[:22] or "街区小聚"
        ev_vid = str(meta.get("venue_id") or "街区小店").strip()[:24]
        ev_kind = str(meta.get("event_kind") or "").strip().lower()
        verb_ev = "SOCIAL_INTERACT" if ev_kind in ("tea_tasting", "book_swap") else "VISIT_PLACE"
        eff_ev: dict[str, Any] = {
            "verb": verb_ev,
            "event_id": eid,
            "venue_cn": ev_vid or "街区小店",
            "note_cn": ev_title,
        }
        if verb_ev == "SOCIAL_INTERACT":
            eff_ev["target_cn"] = "街坊店主"
        tpl_ev: dict[str, Any] = {
            "primitive": "casual_away",
            "title_cn": f"去参加{ev_title}"[:28],
            "detail_cn": f"趁活动开着去{ev_title}转转",
            "location_cn": ev_vid or "街区小店",
            "room_zone": None,
            "away_from_home": True,
            "effect": eff_ev,
        }
        s_dt = _parse_iso_strict(meta.get("start_at"))
        e_dt = _parse_iso_strict(meta.get("end_at"))
        if s_dt is not None and e_dt is not None:
            tpl_ev["preferred_start_min"] = s_dt.hour * 60 + s_dt.minute
            tpl_ev["preferred_end_min"] = e_dt.hour * 60 + e_dt.minute
        return tpl_ev
    if pref == "passing_street_stall" and not sick_leave:
        stall_p = max(1, _safe_int(meta.get("price_jpy"), 260))
        s_min = _safe_int(meta.get("start_minute_of_day"), 17 * 60 + 20)
        e_min = max(s_min + 20, _safe_int(meta.get("end_minute_of_day"), 17 * 60 + 45))
        return {
            "primitive": "casual_away",
            "title_cn": "去巷口买烫手烤红薯",
            "detail_cn": f"听见傍晚巷口铃声，下楼买个热烤红薯（{stall_p}日元）",
            "location_cn": "巷口红薯推车",
            "room_zone": None,
            "away_from_home": True,
            "preferred_start_min": s_min,
            "preferred_end_min": min(18 * 60 + 20, e_min),
            "effect": {
                "verb": "BUY_SMALL_ITEM",
                "item_title": "烫手烤红薯",
                "venue_cn": "巷口红薯推车",
                "price_cents": stall_p,
            },
        }
    if pref == "matter:soiled_cleanup":
        return {
            "primitive": "free_home",
            "title_cn": "顺手冲洗备餐台杯碗",
            "detail_cn": "把用过的杯碗冲干净沥干，台面清爽些",
            "location_cn": "厨房",
            "room_zone": "kitchen",
            "away_from_home": False,
            "effect": {"verb": "USE_PROP", "prop_ref": "matter:soiled_cleanup", "target_cn": "备餐台杯碗"},
        }
    if pref == "matter:desk_scaffold":
        return {
            "primitive": "free_home",
            "title_cn": "趁书桌顺手接着写画",
            "detail_cn": "桌上工具正摆开，顺势接着忙一小会儿",
            "location_cn": "书桌边",
            "room_zone": "desk",
            "away_from_home": False,
            "effect": {"verb": "USE_PROP", "prop_ref": "matter:desk_scaffold", "target_cn": "书桌工具"},
        }
    if pref == "stance:table_dish":
        t_lbl = _strip_so(str(meta.get("title_cn") or "桌上点心")).strip()[:16] or "桌上点心"
        return {
            "primitive": "free_home",
            "title_cn": f"慢用桌上留着的{t_lbl}"[:26],
            "detail_cn": f"坐到桌边尝一点留着的{t_lbl}",
            "location_cn": "餐桌边",
            "room_zone": "kitchen",
            "away_from_home": False,
            "effect": {"verb": "USE_PROP", "prop_ref": "stance:table_dish", "target_cn": t_lbl},
        }
    if pref == "snack_drawer:snack":
        s_lbl = _strip_so(str(meta.get("label_cn") or "小零嘴")).strip()[:16] or "小零嘴"
        return {
            "primitive": "free_home",
            "title_cn": f"从零食抽屉摸点{s_lbl}"[:26],
            "detail_cn": f"拉开抽屉拿一点{s_lbl}解解馋",
            "location_cn": "书桌边",
            "room_zone": "desk",
            "away_from_home": False,
            "effect": {"verb": "USE_PROP", "prop_ref": "snack_drawer:snack", "target_cn": s_lbl},
        }
    if pref in ("elastic:day_direction", "elastic:personal_project"):
        e_lbl = _strip_so(str(meta.get("direction_cn") or meta.get("title_cn") or "手头兴致")).strip()[:18] or "手头兴致"
        return {
            "primitive": "free_home",
            "title_cn": f"按今日兴致做会儿{e_lbl}"[:28],
            "detail_cn": f"留一点时间想想{e_lbl}；是否动笔由当时决定，写出的版本另行保存",
            "location_cn": "书桌边",
            "room_zone": "desk",
            "away_from_home": False,
            "effect": {"verb": "USE_PROP", "prop_ref": pref, "target_cn": e_lbl},
        }
    if pref.startswith("desire_mainline:"):
        m_act = str(meta.get("current_act") or pref.split(":", 1)[1]).strip()
        m_title = _strip_so(str(meta.get("title_cn") or "当季心愿")).strip()[:16] or "当季心愿"
        rain_veto = bool(meta.get("rain_veto_now") or meta.get("weather_veto_active"))
        if m_act == "act_1_spark_and_temptation":
            cred = _safe_int(meta.get("sponsor_credit_jpy"), 0)
            t_item = _strip_so(str(meta.get("temptation_item_cn") or "植物系茶点")).strip()[:14] or "植物系茶点"
            if cred > 0 and not sick_leave and not rain_veto:
                return {
                    "primitive": "casual_away",
                    "title_cn": f"顺路兑现茶点补给带回{t_item}"[:28],
                    "detail_cn": f"用伴侣留下的补给顺路捎上{t_item}，心愿罐预算稳稳不动",
                    "location_cn": "街角面包铺",
                    "room_zone": None,
                    "away_from_home": True,
                    "effect": {"verb": "USE_PROP", "prop_ref": pref, "target_cn": t_item},
                }
            return {
                "primitive": "focused_home",
                "title_cn": f"护住心愿罐起手打磨{m_title}"[:28],
                "detail_cn": f"收住街角零嘴念头，在桌边安心推进{m_title}初稿",
                "location_cn": "书桌边",
                "room_zone": "desk",
                "away_from_home": False,
                "effect": {"verb": "EXERT_FOCUS", "prop_ref": pref, "target_cn": m_title},
            }
        if m_act == "act_2_keeper_obsession_and_rivalry":
            k_id = _strip_so(str(meta.get("keeper_id") or "")).strip()[:48]
            k_name = _strip_so(str(meta.get("keeper_name_cn") or "街坊店主")).strip()[:12] or "街坊店主"
            k_outdoor = k_id in _W61_OUTDOOR_KEEPERS
            if not sick_leave and not (k_outdoor and rain_veto):
                eff_act2: dict[str, Any] = {
                    "verb": "SOCIAL_INTERACT",
                    "target_cn": k_name,
                    "venue_cn": k_name,
                    "note_cn": f"切磋{m_title}关键手艺",
                }
                if k_id:
                    eff_act2["regular_id"] = k_id
                return {
                    "primitive": "casual_away",
                    "title_cn": f"找{k_name}切磋手艺细节"[:28],
                    "detail_cn": f"带着半成品去和{k_name}讨教{m_title}的讲究",
                    "location_cn": k_name,
                    "room_zone": None,
                    "away_from_home": True,
                    "effect": eff_act2,
                }
            return {
                "primitive": "focused_home",
                "title_cn": f"准备与{k_name}切磋的试样"[:28],
                "detail_cn": f"在书桌边把准备给{k_name}过目的试样仔细收整好",
                "location_cn": "书桌边",
                "room_zone": "desk",
                "away_from_home": False,
                "effect": {"verb": "EXERT_FOCUS", "prop_ref": pref, "target_cn": m_title},
            }
        if m_act == "act_3_bottleneck_and_crumpled_drafts":
            c_cnt = _safe_int(meta.get("crumpled_draft_count"), 0)
            r_st = str(meta.get("recovery_stage") or "stuck")
            if c_cnt >= 2 or r_st in ("stuck", "breathing_space") or sick_leave:
                return {
                    "primitive": "free_home",
                    "title_cn": "搁下废稿泡杯热茶缓神",
                    "detail_cn": "把揉皱的草稿暂搁一旁，泡杯温热草木茶靠窗透气",
                    "location_cn": "窗边",
                    "room_zone": "window",
                    "away_from_home": False,
                    "effect": {"verb": "REST_RECOVER", "depth": "light"},
                }
            return {
                "primitive": "focused_home",
                "title_cn": f"顺着新思路重理{m_title}"[:28],
                "detail_cn": f"趁心气回稳，慢手修整{m_title}卡住的细部",
                "location_cn": "书桌边",
                "room_zone": "desk",
                "away_from_home": False,
                "effect": {"verb": "EXERT_FOCUS", "prop_ref": pref, "target_cn": m_title},
            }
        if m_act == "act_4_secret_exploration_and_territory":
            if bool(meta.get("private_nook_redacted")):
                return {
                    "primitive": "focused_home",
                    "title_cn": f"在专属角落打磨{m_title}"[:28],
                    "detail_cn": f"守在屋里顺手的手作角落安静推进{m_title}",
                    "location_cn": "书桌边",
                    "room_zone": "desk",
                    "away_from_home": False,
                    "effect": {"verb": "EXERT_FOCUS", "prop_ref": pref, "target_cn": m_title},
                }
            sp_id = _strip_so(str(meta.get("secret_spot_id") or "blank_grove")).strip()[:48]
            sp_outdoor = sp_id in _W61_OUTDOOR_DESIRE_SPOTS
            if not sick_leave and sp_outdoor and not rain_veto:
                return {
                    "primitive": "casual_away",
                    "title_cn": "去秘密林地角落寻访灵感",
                    "detail_cn": f"趁天色清朗去老树林地角落收集{m_title}的细节素材",
                    "location_cn": "老树空坪",
                    "room_zone": None,
                    "away_from_home": True,
                    "effect": {"verb": "VISIT_PLACE", "spot_id": sp_id, "venue_cn": "老树空坪"},
                }
            return {
                "primitive": "focused_home",
                "title_cn": f"在专属角落打磨{m_title}"[:28],
                "detail_cn": f"守在屋里顺手的手作角落安静推进{m_title}",
                "location_cn": "书桌边",
                "room_zone": "desk",
                "away_from_home": False,
                "effect": {"verb": "EXERT_FOCUS", "prop_ref": pref, "target_cn": m_title},
            }
        # Act 5 culmination & eleventh-hour twist
        twist_on = bool(meta.get("twist_active")) and not bool(meta.get("twist_resolved"))
        if twist_on or sick_leave or rain_veto:
            return {
                "primitive": "focused_home",
                "title_cn": f"沉心收束{m_title}临门波折"[:28],
                "detail_cn": f"在书桌暖灯下耐心调校{m_title}收官前的最后一处细节",
                "location_cn": "书桌边",
                "room_zone": "desk",
                "away_from_home": False,
                "effect": {"verb": "EXERT_FOCUS", "prop_ref": pref, "target_cn": m_title},
            }
        sp5 = (
            "blank_grove"
            if bool(meta.get("private_nook_redacted"))
            else (_strip_so(str(meta.get("secret_spot_id") or "blank_grove")).strip()[:48] or "blank_grove")
        )
        return {
            "primitive": "casual_away",
            "title_cn": f"筹备{m_title}圆满收官展示"[:28],
            "detail_cn": f"捧着收官成型的{m_title}去空坪茶席与街坊分享留念",
            "location_cn": "老树空坪",
            "room_zone": None,
            "away_from_home": True,
            "effect": {"verb": "VISIT_PLACE", "spot_id": sp5, "venue_cn": "老树空坪"},
        }
    return None


def _weave_local_fallback_segments(
    segments: list[tuple[int, int, dict[str, Any]]],
    *,
    weekday: int,
    rhythm: Mapping[str, str],
    local_date: str,
    display_name: str,
    prop_affordances: Sequence[Mapping[str, Any]],
    sick_leave: bool,
    routine_bias: Optional[Mapping[str, Any]] = None,
) -> list[tuple[int, int, dict[str, Any]]]:
    """Deterministically weave 1-2 gentle persona-agnostic elastic slots into open gaps (0 writes).

    ``routine_bias`` (Wave 56, zero-write) gently re-orders candidates: rest/warm-drink first in a
    low-mood spell or body discomfort, middle-ground ``COMPROMISE_MIDDLE`` picks forward, cooled
    interests back, FIXED tension windows kept clear, and habitual corner wording on desk/tea slots.
    """

    bias = routine_bias if isinstance(routine_bias, Mapping) else {}
    full_gaps = _compute_free_gaps(weekday, rhythm, segments, now_min=0)
    if not full_gaps:
        return segments

    seed_bytes = hashlib.sha256(f"{local_date}|{display_name}".encode("utf-8")).digest()
    jitter_min = (seed_bytes[0] % 3) * 10  # 0, 10, or 20 min deterministic offset

    slot_windows: list[tuple[int, int]] = []
    for gap in full_gaps:
        gs = _hm_to_minutes(str(gap.get("start_hm") or "00:00"))
        ge = 1440 if str(gap.get("end_hm") or "") == "23:59" else _hm_to_minutes(str(gap.get("end_hm") or "00:00"))
        if ge <= gs or ge <= 14 * 60:
            continue
        anchor = max(gs + 20, 14 * 60 + jitter_min) if gs < 14 * 60 else (gs + 20 + jitter_min)
        end_m = anchor + 40
        if end_m + 15 <= ge:
            if not slot_windows or anchor - slot_windows[-1][1] >= 120:
                slot_windows.append((anchor, end_m))
        if len(slot_windows) >= 2:
            break

    if not slot_windows:
        for gap in full_gaps:
            gs = _hm_to_minutes(str(gap.get("start_hm") or "00:00"))
            ge = 1440 if str(gap.get("end_hm") or "") == "23:59" else _hm_to_minutes(str(gap.get("end_hm") or "00:00"))
            if ge - gs >= 120:
                anchor = gs + 35
                slot_windows.append((anchor, anchor + 40))
                break

    fixed_windows = [
        (int(fw[0]), int(fw[1]))
        for fw in (bias.get("fixed_windows") or [])
        if isinstance(fw, (list, tuple)) and len(fw) == 2
    ]
    if fixed_windows:
        slot_windows = [
            (ws, we) for ws, we in slot_windows if not any(ws < fe and fs < we for fs, fe in fixed_windows)
        ]

    if not slot_windows:
        return segments

    templates: list[dict[str, Any]] = []
    seen_titles: set[str] = set()
    for prop in prop_affordances:
        tpl = _prop_to_fallback_template(prop, sick_leave=sick_leave)
        if tpl is not None and tpl["title_cn"] not in seen_titles:
            seen_titles.add(tpl["title_cn"])
            templates.append(tpl)
        if not bias and len(templates) >= len(slot_windows):
            break

    prefer_rest = bool(bias.get("prefer_rest_tea"))
    cooled_tokens = [str(t) for t in (bias.get("cooled_tokens") or []) if str(t).strip()]
    compromise_hints = [str(t) for t in (bias.get("compromise_hints") or []) if str(t).strip()]
    if bias and templates:
        if prefer_rest:
            templates = [t for t in templates if not bool(t.get("away_from_home"))]
        if compromise_hints:
            templates.sort(key=lambda t: 0 if _w56_template_matches(t, compromise_hints, min_overlap=2) else 1)
        if cooled_tokens:
            templates.sort(key=lambda t: 1 if _w56_template_matches(t, cooled_tokens) else 0)
        if bias.get("desire_mainline_act"):
            templates.sort(
                key=lambda t: 0
                if str((t.get("effect") or {}).get("prop_ref") or "").startswith("desire_mainline:")
                or (bias.get("desire_bottleneck_rest") and str((t.get("effect") or {}).get("verb") or "") == "REST_RECOVER")
                else 1
            )
        templates = templates[: len(slot_windows)]
        seen_titles = {t["title_cn"] for t in templates}

    seed_pool: list[tuple[str, str, str, str]] = list(_LOCAL_FALLBACK_HOME_SEEDS)
    pool_len = len(seed_pool)
    base_idx = seed_bytes[1] % pool_len
    if bias:
        rotated = [seed_pool[(base_idx + i) % pool_len] for i in range(pool_len)]
        if prefer_rest:
            rotated.sort(key=lambda s: 0 if s[0] in _W56_RESTFUL_SEED_TITLES else 1)
        if cooled_tokens:
            kept = [
                s for s in rotated
                if not _w56_template_matches({"title_cn": s[0], "detail_cn": s[1]}, cooled_tokens)
            ]
            rotated = kept or rotated
        seed_pool = rotated
        pool_len = len(seed_pool)
        base_idx = 0
    step = 0
    target_count = min(len(slot_windows), max(1, len(templates) if templates else (2 if len(slot_windows) >= 2 and seed_bytes[2] % 2 == 0 else 1)))
    while len(templates) < target_count and step < pool_len:
        t_cn, d_cn, loc_cn, zone = seed_pool[(base_idx + step) % pool_len]
        step += 1
        if t_cn in seen_titles:
            continue
        seen_titles.add(t_cn)
        templates.append(
            {
                "primitive": "free_home",
                "title_cn": t_cn,
                "detail_cn": d_cn,
                "location_cn": loc_cn,
                "room_zone": zone,
                "away_from_home": False,
            }
        )

    if bias:
        desk_nick = _strip_so(str(bias.get("desk_nickname_cn") or "")).strip()[:16]
        window_nick = _strip_so(str(bias.get("window_nickname_cn") or "")).strip()[:16]
        mug_lbl = _strip_so(str(bias.get("mug_pen_holder_cn") or "")).strip()[:12]
        for tpl in templates:
            zone_t = str(tpl.get("room_zone") or "")
            if zone_t == "desk" and desk_nick:
                tpl["location_cn"] = desk_nick
            elif zone_t == "window" and window_nick:
                tpl["location_cn"] = window_nick
            if tpl.get("title_cn") == _W56_RESTFUL_SEED_TITLES[0]:
                if mug_lbl:
                    tpl["detail_cn"] = f"{mug_lbl}插着笔当了笔筒，另取一只杯子泡杯温饮靠窗歇会儿"
                elif prefer_rest:
                    tpl["detail_cn"] = "泡一杯热饮捂在手心，靠在窗边慢慢歇会儿"

    out_segments = list(segments)
    for (ws, we), tpl in zip(slot_windows, templates):
        eff_ws, eff_we = ws, we
        pref_s = tpl.get("preferred_start_min")
        pref_e = tpl.get("preferred_end_min")
        if isinstance(pref_s, int) and isinstance(pref_e, int) and pref_e > pref_s:
            dur_pref = max(20, min(45, pref_e - pref_s))
            cand_s, cand_e = pref_s, min(pref_e, pref_s + dur_pref)
            if cand_e - cand_s >= 20 and not any(cand_s < e1 and s1 < cand_e for s1, e1, _ in out_segments):
                for gap in full_gaps:
                    gs = _hm_to_minutes(str(gap.get("start_hm") or "00:00"))
                    ge = 1440 if str(gap.get("end_hm") or "") == "23:59" else _hm_to_minutes(str(gap.get("end_hm") or "00:00"))
                    if gs <= cand_s and cand_e <= ge:
                        eff_ws, eff_we = cand_s, cand_e
                        break
        if any(eff_ws < e1 and s1 < eff_we for s1, e1, _ in out_segments):
            continue
        raw_blk: dict[str, Any] = {
            "primitive": tpl["primitive"],
            "kind": tpl["primitive"],
            "source": "local_fallback",
            "title_cn": tpl["title_cn"],
            "label_cn": tpl["title_cn"],
            "detail_cn": tpl["detail_cn"],
            "location_cn": tpl["location_cn"],
            "room_zone": tpl["room_zone"],
            "away_from_home": bool(tpl["away_from_home"]),
            "start_hm": _minutes_to_hm(eff_ws),
            "end_hm": _minutes_to_hm(eff_we),
        }
        if isinstance(tpl.get("effect"), Mapping):
            raw_blk["effect"] = copy.deepcopy(dict(tpl["effect"]))
        norm_blk = _normalize_block_item(raw_blk, default_source="local_fallback")
        if norm_blk is not None:
            out_segments.append((eff_ws, eff_we, norm_blk))

    out_segments.sort(key=lambda item: (item[0], item[1]))
    return out_segments


def _project(
    state: Mapping[str, Any],
    now_dt: datetime,
    *,
    state_exists: bool,
    day_root: Optional[Path] = None,
    _raw_day_root: Optional[Path] = None,
    _allow_local_fallback: bool = True,
    _include_world_extensions: bool = True,
    has_subject_capability: bool = False,
) -> dict[str, Any]:
    weekday = int(now_dt.isoweekday())
    local_date = now_dt.date().isoformat()
    now_min = now_dt.hour * 60 + now_dt.minute
    rhythm = dict(state.get("sleep_rhythm") or DEFAULT_SLEEP_RHYTHM)
    sched = copy.deepcopy(state.get("weekly_schedule") or state.get("weekly_timetable") or DEFAULT_WEEKLY_SCHEDULE)
    llm_ctl = _normalize_llm_control(state.get("llm_control"))

    char_ctx = _read_character_context_zero_write(day_root, weekday)
    sick_leave = _read_sick_leave_zero_write(day_root)
    commitments = _read_world_commitment_blocks_zero_write(day_root, now_dt)
    runtime_blocks = _read_emotional_tension_obligations_zero_write(day_root, now_dt)
    veg_default = bool(llm_ctl.get("veg_friendly_default", True))
    recipes, dislikes = _read_recipes_and_dislikes_zero_write(
        day_root, veg_default=veg_default
    )
    recipe_cards = _read_recipe_cards_zero_write(day_root, veg_default=veg_default)
    prop_affordances = read_active_prop_affordances_zero_write(
        day_root,
        now_dt,
        limit=6,
        state=state,
        has_subject_capability=bool(has_subject_capability),
    )

    llm_plan = state.get("llm_day_plan")
    llm_for_today = isinstance(llm_plan, Mapping) and str(llm_plan.get("local_date") or "") == local_date
    llm_has_blocks = bool(llm_for_today and (llm_plan.get("blocks") or []))
    llm_meals = llm_plan.get("meals") if llm_for_today and isinstance(llm_plan.get("meals"), Mapping) else None
    llm_free_mood = str(llm_plan.get("free_mood_cn") or "") if llm_for_today else ""
    llm_carry_hint = str(llm_plan.get("carry_hint_cn") or "") if llm_for_today else ""
    idle_mood_seed = _deterministic_idle_mood(char_ctx["pack_id"], char_ctx["persona_core"], local_date)
    llm_skip_set = (
        {str(x).strip() for x in (llm_plan.get("skip_blocks") or []) if str(x).strip()}
        if llm_for_today
        else set()
    )

    segments = _today_effective_segments(
        state,
        weekday=weekday,
        local_date=local_date,
        pack_blocks=char_ctx["pack_blocks"],
        commitment_blocks=commitments,
        sick_leave_rest=sick_leave,
        runtime_blocks=runtime_blocks,
        prev_pack_blocks=char_ctx.get("prev_pack_blocks"),
    )
    overrides_map = state.get("date_overrides") if isinstance(state.get("date_overrides"), Mapping) else {}
    today_ov = overrides_map.get(local_date) if isinstance(overrides_map.get(local_date), Mapping) else None
    if (
        state_exists
        and _allow_local_fallback
        and not llm_has_blocks
        and not (today_ov is not None and today_ov.get("mode") == "day_off")
    ):
        segments = _weave_local_fallback_segments(
            segments,
            weekday=weekday,
            rhythm=rhythm,
            local_date=local_date,
            display_name=str(char_ctx.get("display_name") or ""),
            prop_affordances=prop_affordances,
            sick_leave=sick_leave,
            routine_bias=_read_routine_bias_zero_write(
                day_root,
                now_dt,
                runtime_blocks=runtime_blocks,
                has_subject_capability=bool(has_subject_capability),
            ),
        )

    override = state.get("active_override")
    if not isinstance(override, Mapping):
        override = None

    active = _select_phase(
        now_dt,
        weekday=weekday,
        rhythm=rhythm,
        segments=segments,
        override=override,
        free_mood_cn=llm_free_mood,
        idle_mood_seed=idle_mood_seed,
        skip_blocks=llm_skip_set,
    )
    bio = _biological_windows(weekday, rhythm)

    counters = state.get("day_counters")
    if not isinstance(counters, Mapping) or str(counters.get("local_date") or "") != local_date:
        counters = {}

    timeline = _build_timeline(
        now_dt,
        weekday=weekday,
        rhythm=rhythm,
        bio=bio,
        segments=segments,
        active_kind=active["kind"],
        active_started_hm=str(active["started_hm"]),
    )

    daily_journal = _build_daily_journal(state, now_dt)
    completed = [row for row in _journal_receipts(state, local_date) if row.get("kind") == "activity_finish"]
    blocks_done = sum(row.get("primitive") in ("engaged_away", "casual_away", "focused_home")
                      for row in completed)
    manual_meal_slots = {slot for slot in counters.get("meal_slots_done", []) if slot}
    blocks_total = sum(
        1
        for slot in timeline
        if str(slot.get("primitive") or "") in ("engaged_away", "casual_away", "focused_home")
    )
    class_keys = set(counters.get("class_keys_done") or [])
    meals_today = min(3, len(manual_meal_slots))
    study_done_today = _safe_int(counters.get("study_done_today"), 0)
    blocks_done_today = blocks_done
    classes_done_today = len(class_keys)
    treats_today = sum(
        1
        for t in (state.get("treats") or [])
        if isinstance(t, Mapping) and str(t.get("recorded_at") or "").startswith(local_date)
    )

    fullness_band, fullness_cn = _fullness(meals_today, treats_today, active["kind"])
    sleepiness_band, sleepiness_cn = _sleepiness(
        active["kind"], now_min, bio["wake"], bio["sleep_start"]
    )

    dish_cn, flavor_note_cn, active_card, active_recipe_source = _active_dish(
        active,
        now_dt,
        bio=bio,
        llm_meals=llm_meals,
        recipes_pool=tuple(recipes),
        dislikes=tuple(dislikes),
        recipe_cards=recipe_cards,
    )
    active["dish_cn"] = dish_cn
    active["flavor_note_cn"] = flavor_note_cn
    active_recipe_id = (
        str(active_card.get("recipe_id")) if isinstance(active_card, Mapping) else None
    )
    active["recipe_id"] = active_recipe_id
    active["recipe_source"] = active_recipe_source
    recipe_prep = _build_recipe_prep_block(
        active=active,
        dish_cn=dish_cn,
        card=active_card,
        source=active_recipe_source,
    )

    llm_status_view = _llm_planner.get_llm_config_status_zero_write()
    llm_control_proj = dict(llm_ctl)
    llm_control_proj["configured"] = bool(llm_status_view.get("configured"))
    llm_control_proj["model_available"] = str(llm_status_view.get("model_name") or "")

    today_traces = _journal_activity_titles(state, local_date)
    yesterday = (now_dt.date() - timedelta(days=1)).isoformat()

    obs_iso = now_dt.replace(microsecond=0).isoformat()
    if _include_world_extensions:
        raw_ext_root = _raw_day_root if _raw_day_root is not None else day_root
        ext_root_is_symlink = False
        if raw_ext_root is not None:
            try:
                ext_root_is_symlink = Path(raw_ext_root).is_symlink()
            except OSError:
                ext_root_is_symlink = True
        ext_resolved = (
            _resolve_day_root(day_root)
            if (day_root is not None and not ext_root_is_symlink)
            else None
        )
        shared_bp: Optional[tuple[Optional[Any], Mapping[str, Any]]] = (
            _load_forget_barrier_fail_closed_zero_write(ext_resolved)
            if ext_resolved is not None
            else None
        )
        world_director_cues = _read_world_director_cues_zero_write(
            raw_ext_root,
            now_iso=obs_iso,
            state=state,
            local_date=local_date,
            _barrier_pair=shared_bp,
            _resolved_root=ext_resolved,
        )
        town_livelihood_summary = _read_town_livelihood_summary_zero_write(
            raw_ext_root,
            now_iso=obs_iso,
            _barrier_pair=shared_bp,
            _resolved_root=ext_resolved,
        )
        moving_carton_unpack_cue = _read_moving_carton_unpack_cue_zero_write(
            raw_ext_root,
            now_dt=now_dt,
            _barrier_pair=shared_bp,
            _resolved_root=ext_resolved,
        )
        ch111_ch112_cues = _read_ch111_ch112_cues_zero_write(
            raw_ext_root,
            now_iso=obs_iso,
            _barrier_pair=shared_bp,
            _resolved_root=ext_resolved,
        )
        partner_reality_sendoff = _read_partner_reality_sendoff_zero_write(
            raw_ext_root,
            now_iso=obs_iso,
            _barrier_pair=shared_bp,
            _resolved_root=ext_resolved,
        )
        partner_reality_busy_cue = (
            str(partner_reality_sendoff.get("cue_label_cn") or "")
            if bool(partner_reality_sendoff.get("active"))
            else ""
        )
    else:
        world_director_cues = {}
        town_livelihood_summary = {}
        moving_carton_unpack_cue = {}
        ch111_ch112_cues = {}
        partner_reality_sendoff = {}
        partner_reality_busy_cue = ""

    return {
        "state_exists": bool(state_exists),
        "observed_at": obs_iso,
        "local_date": local_date,
        "local_hhmm": now_dt.strftime("%H:%M"),
        "weekday": weekday,
        "weekday_cn": WEEKDAY_CN[weekday],
        "sick_leave_rest": bool(sick_leave),
        "current_activity": active,
        "vitals": {
            "fullness_band": fullness_band,
            "fullness_cn": fullness_cn,
            "sleepiness_band": sleepiness_band,
            "sleepiness_cn": sleepiness_cn,
            "meals_today": int(meals_today),
            "blocks_done_today": int(blocks_done_today),
            "blocks_total_today": int(blocks_total),
            "classes_done_today": int(classes_done_today),
            "study_done_today": int(study_done_today),
            "meals_count": len(bio["meal_slots"]),
            "treats_today": int(treats_today),
        },
        "timeline_slots": timeline,
        "next_activity": _next_activity(now_dt, timeline=timeline, weekday=weekday, rhythm=rhythm),
        "rhythm_habits": _build_rhythm_habits(state, now_dt, state_exists=bool(state_exists)),
        "weekly_schedule": sched,
        "weekly_timetable": copy.deepcopy(sched),
        "date_overrides": copy.deepcopy(state.get("date_overrides") or {}),
        "sleep_rhythm": dict(rhythm),
        "partner_notes": _recent_partner_notes(state, local_date),
        "today_meals": _today_meals(
            state,
            now_dt,
            bio=bio,
            active=active,
            day_root=day_root,
            llm_meals=llm_meals,
            recipes_pool=tuple(recipes),
            dislikes=tuple(dislikes),
            recipe_cards=recipe_cards,
        ),
        "recipe_prep": recipe_prep,
        "weather_outfit": _build_weather_outfit(
            day_root, now_dt, accessories=char_ctx["accessories"], llm_carry_hint=llm_carry_hint
        ),
        "daily_journal": daily_journal,
        "yesterday_journal_summary": _summarize_previous_day(state, yesterday),
        "active_prop_affordances": prop_affordances,
        "today_settled_summary": {
            "local_date": local_date,
            "count": len(today_traces),
            "traces": today_traces[-6:],
        },
        "yesterday_traces": _journal_activity_titles(state, yesterday)[-6:],
        "llm_control": llm_control_proj,
        "llm_day_plan": copy.deepcopy(dict(llm_plan)) if llm_for_today else {},
        "life_arcs": _project_life_arcs_summary(state),
        "morning_dream_echo": _read_morning_dream_echo_zero_write(
            day_root,
            local_date=local_date,
            local_hhmm=now_dt.strftime("%H:%M"),
            now_iso=obs_iso,
            has_subject_capability=False,
        ),
        "town_chalkboard_notice": (
            _read_chalkboard_and_surplus_cues_zero_write(
                day_root,
                weather_str=str(
                    (state.get("weather_outfit") or {}).get("weather_cn")
                    or ""
                ),
                local_hhmm=now_dt.strftime("%H:%M"),
                now_iso=obs_iso,
            ).get("cue_cn") or ""
        ),
        "world_director_cues": world_director_cues,
        "desire_mainline_cues": (
            _read_desire_mainline_routine_cues_zero_write(
                raw_ext_root,
                now_iso=obs_iso,
                include_subject_guidance=False,
            )
            if _include_world_extensions
            else {}
        ),
        "town_livelihood_summary": town_livelihood_summary,
        "moving_carton_unpack_cue": moving_carton_unpack_cue,
        "ch111_ch112_cues": ch111_ch112_cues,
        "partner_reality_sendoff": partner_reality_sendoff,
        "partner_reality_busy_cue": partner_reality_busy_cue,
        "available_gigs": read_daily_gig_board_zero_write(day_root, now_dt, state=state),
        "gigs_done_today": (
            len(state.get("gigs_claimed_today") or [])
            if str(state.get("gigs_claimed_date") or "") == local_date
            else 0
        ),
    }


def read_daily_living_projection(
    day_root: Path | str,
    *,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Return a complete 24h projection without ever writing (0 dirs, 0 files, 0 locks, llm_calls=0)."""

    now_dt = _parse_now(now_iso)
    raw_root = Path(str(day_root)).expanduser()
    try:
        if raw_root.is_symlink():
            raise DailyLivingError(
                503,
                "UNSAFE_SYMLINK",
                f"Refusing symlinked daily-living path: {raw_root.name}",
            )
    except OSError as exc:
        raise DailyLivingError(
            503, "STATE_UNREADABLE", f"Cannot inspect day_root: {type(exc).__name__}"
        ) from exc
    resolved_root = _resolve_day_root(raw_root)
    state_path = resolved_root.joinpath(*STATE_REL_PATH)
    _assert_safe_state_path(raw_root, state_path)
    if _has_symlink_in_rel_path(raw_root, *STATE_REL_PATH, _resolved_root=resolved_root):
        raise DailyLivingError(
            503,
            "UNSAFE_SYMLINK",
            "Refusing symlinked daily-living path",
        )
    if not _is_regular_file(state_path):
        return _project(
            _default_state(now_dt),
            now_dt,
            state_exists=False,
            day_root=resolved_root,
            _raw_day_root=raw_root,
        )
    doc = _read_json_readonly(state_path)
    if doc is None:
        raise DailyLivingError(503, "STATE_UNREADABLE", "daily living state is unreadable")
    state = _normalize_state(doc, now_dt)
    return _project(
        state,
        now_dt,
        state_exists=True,
        day_root=resolved_root,
        _raw_day_root=raw_root,
    )


# ---------------------------------------------------------------------------------------------
# Mutations & LLM Director Integration
# ---------------------------------------------------------------------------------------------


def _load_state_for_write(now_dt: datetime) -> dict[str, Any]:
    return _default_state(now_dt)


def _normalize_meal_slot(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    cleaned = " ".join(value.split()).lower()
    mapping = {
        "breakfast": "breakfast",
        "morning": "breakfast",
        "早饭": "breakfast",
        "早餐": "breakfast",
        "lunch": "lunch",
        "noon": "lunch",
        "午饭": "lunch",
        "午餐": "lunch",
        "dinner": "dinner",
        "evening": "dinner",
        "晚饭": "dinner",
        "晚餐": "dinner",
        "meal": "meal",
        "吃饭": "meal",
    }
    return mapping.get(cleaned, cleaned[:16])


def _append_partner_note(
    state: dict[str, Any],
    *,
    kind: str,
    note_cn: str,
    now_dt: datetime,
    extra: Optional[Mapping[str, Any]] = None,
) -> None:
    note = {
        "kind": kind,
        "note_cn": note_cn,
        "recorded_at": now_dt.replace(microsecond=0).isoformat(),
    }
    if extra:
        note.update(dict(extra))
    notes = state.setdefault("partner_notes", [])
    if not isinstance(notes, list):
        notes = []
        state["partner_notes"] = notes
    notes.append(note)
    del notes[:-MAX_RECENT_NOTES * 4]


def _current_counters(state: dict[str, Any], now_dt: datetime) -> dict[str, Any]:
    local_date = now_dt.date().isoformat()
    counters = state.get("day_counters")
    if not isinstance(counters, dict) or str(counters.get("local_date") or "") != local_date:
        counters = {
            "local_date": local_date,
            "meals_today": 0,
            "blocks_done_today": 0,
            "classes_done_today": 0,
            "study_done_today": 0,
            "treats_today": 0,
        }
        state["day_counters"] = counters
    return counters


def _sync_counters_from_projection(
    state: dict[str, Any], now_dt: datetime, projection: Mapping[str, Any]
) -> dict[str, Any]:
    counters = _current_counters(state, now_dt)
    vitals = projection.get("vitals") if isinstance(projection.get("vitals"), Mapping) else {}
    counters["meals_today"] = _safe_int(vitals.get("meals_today"), 0)
    counters["blocks_done_today"] = _safe_int(vitals.get("blocks_done_today"), 0)
    counters["classes_done_today"] = _safe_int(vitals.get("classes_done_today"), 0)
    counters["study_done_today"] = _safe_int(vitals.get("study_done_today"), 0)
    counters["treats_today"] = _safe_int(vitals.get("treats_today"), 0)
    return counters


def _clear_override(state: dict[str, Any]) -> Optional[dict[str, Any]]:
    prev = state.get("active_override")
    state["active_override"] = None
    return dict(prev) if isinstance(prev, Mapping) else None


def _make_override(
    state: dict[str, Any],
    now_dt: datetime,
    *,
    action: str,
    kind: str,
    label_cn: str,
    detail_cn: str,
    location_id: str,
    location_cn: str,
    duration_minutes: int,
    primitive: str = "",
    title_cn: str = "",
    room_zone: Optional[str] = None,
    away_from_home: Optional[bool] = None,
    at_campus: bool = False,
    course_title: Optional[str] = None,
    quiet_sleep: bool = False,
    hand_busy_private: bool = False,
    source: str = "live_override",
    ends_at_dt: Optional[datetime] = None,
    effect: Optional[Mapping[str, Any]] = None,
    dish_cn: str = "",
) -> dict[str, Any]:
    ends_dt = ends_at_dt or (now_dt + timedelta(minutes=int(duration_minutes)))
    away = bool(away_from_home) if away_from_home is not None else (
        bool(at_campus) or kind in _AWAY_LEGACY_KINDS
    )
    eff_prim = primitive if primitive in PRIMITIVES else _kind_to_primitive(kind, away)
    eff_zone = None if away else (room_zone or _default_zone_for_primitive(eff_prim, kind))
    override = {
        "action": action,
        "primitive": eff_prim,
        "kind": kind,
        "title_cn": title_cn or label_cn,
        "label_cn": label_cn,
        "detail_cn": detail_cn,
        "location_id": location_id,
        "location_cn": location_cn,
        "room_zone": eff_zone,
        "away_from_home": away,
        "at_campus": bool(at_campus),
        "course_title": course_title,
        "quiet_sleep": bool(quiet_sleep) or eff_prim in ("sleeping", "napping"),
        "hand_busy_private": bool(hand_busy_private) or kind == "evening_shower",
        "source": source,
        "effect": dict(effect) if isinstance(effect, Mapping) else None,
        "dish_cn": str(dish_cn or ""),
        "started_at": now_dt.replace(microsecond=0).isoformat(),
        "ends_at": ends_dt.replace(microsecond=0).isoformat(),
    }
    state["active_override"] = override
    return override


def _normalize_weekday_int(raw_weekday: Any) -> int:
    if isinstance(raw_weekday, (bool, float)):
        raise DailyLivingError(400, "INVALID_FIELDS", "weekday must be an integer 1..7")
    if isinstance(raw_weekday, str):
        stripped = raw_weekday.strip()
        for idx, label in WEEKDAY_CN.items():
            if stripped == label:
                return idx
        raw_weekday = stripped
    try:
        weekday = int(raw_weekday)
    except (TypeError, ValueError):
        raise DailyLivingError(400, "INVALID_FIELDS", "weekday must be an integer 1..7")
    if not 1 <= weekday <= 7:
        raise DailyLivingError(400, "INVALID_FIELDS", "weekday must be between 1 and 7")
    return weekday


def _validate_and_clean_block(
    item: Any,
    *,
    is_legacy_timetable: bool = False,
) -> dict[str, Any]:
    if not isinstance(item, Mapping):
        raise DailyLivingError(400, "INVALID_FIELDS", "schedule item must be a JSON object")
    title = _sanitize_text(
        item.get("title_cn") or item.get("title") or item.get("label_cn") or item.get("course_title_cn"),
        field="block.title",
        max_len=MAX_TIMETABLE_TITLE,
    )
    start_hm = _validate_hm(item.get("start_hm") or item.get("start_hhmm"), "block.start_hm")
    end_hm = _validate_hm(item.get("end_hm") or item.get("end_hhmm"), "block.end_hm")
    dur = _block_duration_min(start_hm, end_hm)
    if dur <= 0 or dur > _MAX_SCHEDULE_SPAN_MINUTES:
        raise DailyLivingError(
            400, "INVALID_TIME_RANGE", "block duration must be between 1 minute and 16 hours"
        )
    raw_prim = str(item.get("primitive") or "").strip()
    raw_kind = str(item.get("kind") or "").strip()
    if raw_prim and raw_prim not in BLOCK_PRIMITIVES:
        raise DailyLivingError(400, "INVALID_FIELDS", f"unsupported block primitive: {raw_prim}")

    default_away = True
    if raw_prim in ("focused_home", "free_home", "napping"):
        default_away = False
    elif not raw_prim and raw_kind in ("studying", "afternoon_nap", "free_living"):
        default_away = False
    elif "away_from_home" in item:
        default_away = bool(item.get("away_from_home"))

    if raw_prim:
        prim = raw_prim
    elif raw_kind == "studying":
        prim = "focused_home"
    elif raw_kind == "afternoon_nap":
        prim = "napping"
    elif raw_kind == "free_living":
        prim = "free_home"
    elif raw_kind == "errand_outing":
        prim = "casual_away"
    else:
        prim = "engaged_away" if default_away else "focused_home"
    away = bool(item.get("away_from_home")) if "away_from_home" in item else (prim in _AWAY_PRIMITIVES)
    default_loc = "外面" if away else "书桌"
    loc = _sanitize_text(
        item.get("location_cn") or item.get("place_cn") or default_loc,
        field="block.location_cn",
        max_len=MAX_TIMETABLE_TITLE,
        required=False,
    ) or default_loc
    detail = _sanitize_text(
        item.get("detail_cn"), field="block.detail_cn", max_len=MAX_NOTE_CHARS, required=False
    )
    legacy_kind = (
        raw_kind
        if raw_kind
        in (
            "in_class",
            "studying",
            "library_study",
            "club_activity",
            "errand_outing",
            "afternoon_nap",
        )
        else ("in_class" if is_legacy_timetable and away and not raw_prim else prim)
    )
    norm = _normalize_block_item(
        {
            "title_cn": title,
            "label_cn": item.get("label_cn") or title,
            "detail_cn": detail,
            "primitive": prim,
            "kind": legacy_kind,
            "start_hm": start_hm,
            "end_hm": end_hm,
            "location_cn": loc,
            "room_zone": item.get("room_zone"),
            "away_from_home": away,
            "at_campus": bool(item.get("at_campus")) or legacy_kind in ("in_class", "library_study", "club_activity"),
            "course_title": title if legacy_kind == "in_class" else item.get("course_title"),
            "source": "custom_schedule",
        }
    )
    if norm is None:  # pragma: no cover
        raise DailyLivingError(400, "INVALID_FIELDS", "invalid schedule block")
    return norm


def _apply_schedule_update(
    state: dict[str, Any],
    payload: Mapping[str, Any],
    *,
    action: str,
) -> dict[str, Any]:
    weekday = _normalize_weekday_int(payload.get("weekday"))
    is_legacy = action == "update_timetable"
    sched = state.setdefault("weekly_schedule", copy.deepcopy(DEFAULT_WEEKLY_SCHEDULE))
    if not isinstance(sched, dict):
        sched = copy.deepcopy(DEFAULT_WEEKLY_SCHEDULE)
        state["weekly_schedule"] = sched
    key = str(weekday)
    raw_op = payload.get("op")
    max_limit = MAX_COURSES_PER_DAY if is_legacy else MAX_BLOCKS_PER_DAY

    raw_items = payload.get("blocks") if isinstance(payload.get("blocks"), list) else payload.get("courses")
    if isinstance(raw_items, list) and raw_op in (None, "", "replace_day"):
        if len(raw_items) > max_limit:
            raise DailyLivingError(400, "TIMETABLE_LIMIT", f"at most {max_limit} blocks per day")
        cleaned = [_validate_and_clean_block(it, is_legacy_timetable=is_legacy) for it in raw_items]
        cleaned.sort(key=lambda c: _hm_to_minutes(str(c["start_hm"])))
        sched[key] = cleaned
        state["weekly_timetable"] = copy.deepcopy(sched)
        return {
            "action": action,
            "weekday": weekday,
            "op": "replace_day",
            "blocks": cleaned,
            "courses": cleaned,
        }

    if raw_op not in ("add", "remove", "replace"):
        raise DailyLivingError(400, "INVALID_FIELDS", "op must be add, remove, replace, or replace_day")

    existing = [
        b
        for b in (
            _normalize_block_item(it, default_source="custom_schedule")
            for it in (sched.get(key) or [])
        )
        if b is not None
    ]
    raw_single = payload.get("block") if isinstance(payload.get("block"), Mapping) else payload.get("course")
    if not isinstance(raw_single, Mapping):
        raise DailyLivingError(400, "INVALID_FIELDS", "block/course must be a JSON object")

    title = _sanitize_text(
        raw_single.get("title_cn") or raw_single.get("title") or raw_single.get("label_cn"),
        field="block.title",
        max_len=MAX_TIMETABLE_TITLE,
    )
    if raw_op == "remove":
        kept = [b for b in existing if str(b.get("title")) != title]
        if len(kept) == len(existing):
            raise DailyLivingError(404, "COURSE_NOT_FOUND", f"schedule block not found: {title}")
        sched[key] = kept
        state["weekly_timetable"] = copy.deepcopy(sched)
        return {"action": action, "weekday": weekday, "op": "remove", "blocks": kept, "courses": kept}

    new_blk = _validate_and_clean_block(raw_single, is_legacy_timetable=is_legacy)
    if raw_op == "add":
        if len(existing) >= max_limit:
            raise DailyLivingError(400, "TIMETABLE_LIMIT", f"at most {max_limit} blocks per day")
        existing.append(new_blk)
    else:
        replaced = False
        for idx, cur in enumerate(existing):
            if str(cur.get("title")) == title:
                existing[idx] = new_blk
                replaced = True
                break
        if not replaced:
            raise DailyLivingError(404, "COURSE_NOT_FOUND", f"schedule block not found: {title}")

    existing.sort(key=lambda c: _hm_to_minutes(str(c["start_hm"])))
    sched[key] = existing
    state["weekly_timetable"] = copy.deepcopy(sched)
    return {"action": action, "weekday": weekday, "op": raw_op, "blocks": existing, "courses": existing}


def _apply_date_override(state: dict[str, Any], payload: Mapping[str, Any]) -> dict[str, Any]:
    raw_date = str(payload.get("local_date") or "").strip()
    if not _DATE_RE.match(raw_date):
        raise DailyLivingError(400, "INVALID_FIELDS", "local_date must be YYYY-MM-DD")
    try:
        datetime.strptime(raw_date, "%Y-%m-%d")
    except ValueError:
        raise DailyLivingError(400, "INVALID_FIELDS", "invalid calendar date")

    mode = str(payload.get("mode") or "replace").strip()
    overrides = state.setdefault("date_overrides", {})
    if not isinstance(overrides, dict):
        overrides = {}
        state["date_overrides"] = overrides

    if mode == "clear":
        overrides.pop(raw_date, None)
        return {"action": "upsert_date_override", "local_date": raw_date, "mode": "clear"}
    if mode == "day_off":
        overrides[raw_date] = {"mode": "day_off", "blocks": []}
    elif mode == "replace":
        raw_blocks = payload.get("blocks")
        if not isinstance(raw_blocks, list):
            raise DailyLivingError(400, "INVALID_FIELDS", "blocks list required for replace override")
        if len(raw_blocks) > MAX_BLOCKS_PER_DAY:
            raise DailyLivingError(400, "TIMETABLE_LIMIT", f"at most {MAX_BLOCKS_PER_DAY} blocks")
        cleaned = [_validate_and_clean_block(b, is_legacy_timetable=False) for b in raw_blocks]
        cleaned.sort(key=lambda b: _hm_to_minutes(str(b["start_hm"])))
        overrides[raw_date] = {"mode": "replace", "blocks": cleaned}
    else:
        raise DailyLivingError(400, "INVALID_FIELDS", "mode must be replace, day_off, or clear")

    for stale in sorted(overrides)[:-MAX_DATE_OVERRIDES]:
        overrides.pop(stale, None)
    return {"action": "upsert_date_override", "local_date": raw_date, "override": overrides[raw_date]}


def _apply_partner_action(
    state: dict[str, Any],
    action: str,
    payload: Mapping[str, Any],
    now_dt: datetime,
) -> dict[str, Any]:
    counters = _current_counters(state, now_dt)

    if action == "bring_meal_treat":
        raw_item = (
            payload.get("item_name_cn")
            or payload.get("treat_cn")
            or payload.get("meal_cn")
            or payload.get("treat_label_cn")
        )
        item_name = _sanitize_text(raw_item, field="item_name_cn", max_len=MAX_ITEM_CHARS)
        note_cn = _sanitize_text(payload.get("note_cn"), field="note_cn", max_len=MAX_NOTE_CHARS, required=False)
        meal_slot_clean = _normalize_meal_slot(payload.get("meal_slot"))
        treat = {
            "item_name_cn": item_name,
            "note_cn": note_cn,
            "meal_slot": meal_slot_clean,
            "recorded_at": now_dt.replace(microsecond=0).isoformat(),
        }
        treats = state.setdefault("treats", [])
        if not isinstance(treats, list):
            treats = []
            state["treats"] = treats
        treats.append(treat)
        del treats[:-MAX_RECENT_NOTES * 4]
        counters["treats_today"] = int(counters.get("treats_today") or 0) + 1
        return {"action": action, "treat": dict(treat)}

    if action == "leave_sleep_note":
        note_cn = _sanitize_text(payload.get("note_cn"), field="note_cn", max_len=MAX_NOTE_CHARS)
        tuck = bool(payload.get("tuck_blanket"))
        _append_partner_note(state, kind="sleep_note", note_cn=note_cn, now_dt=now_dt, extra={"tuck_blanket": tuck})
        return {"action": action, "note_cn": note_cn, "tuck_blanket": tuck}

    if action in ("leave_return_note", "leave_after_class_note"):
        note_cn = _sanitize_text(payload.get("note_cn"), field="note_cn", max_len=MAX_NOTE_CHARS)
        store_kind = "after_class_note" if action == "leave_after_class_note" else "return_note"
        _append_partner_note(state, kind=store_kind, note_cn=note_cn, now_dt=now_dt)
        return {"action": action, "note_cn": note_cn}

    if action == "leave_outing_note":
        note_cn = _sanitize_text(payload.get("note_cn"), field="note_cn", max_len=MAX_NOTE_CHARS)
        remind_umbrella = bool(payload.get("remind_umbrella"))
        _append_partner_note(
            state, kind="outing_note", note_cn=note_cn, now_dt=now_dt, extra={"remind_umbrella": remind_umbrella}
        )
        return {"action": action, "note_cn": note_cn, "remind_umbrella": remind_umbrella}

    if action in ("quiet_company", "quiet_study_company"):
        note_cn = _sanitize_text(
            payload.get("note_cn"), field="note_cn", max_len=MAX_NOTE_CHARS, required=False
        ) or "安静在旁边陪一会儿"
        duration_minutes: Optional[int] = None
        if "duration_minutes" in payload and payload.get("duration_minutes") is not None:
            raw_dur = payload.get("duration_minutes")
            if isinstance(raw_dur, bool) or not isinstance(raw_dur, int):
                raise DailyLivingError(400, "INVALID_FIELDS", "duration_minutes must be an integer 5..180")
            duration_minutes = max(5, min(180, int(raw_dur)))
        extra = {"duration_minutes": duration_minutes} if duration_minutes is not None else None
        _append_partner_note(state, kind="study_company", note_cn=note_cn, now_dt=now_dt, extra=extra)
        result: dict[str, Any] = {"action": action, "note_cn": note_cn}
        if duration_minutes is not None:
            result["duration_minutes"] = duration_minutes
        return result

    if action == "update_sleep_rhythm":
        rhythm = state.setdefault("sleep_rhythm", dict(DEFAULT_SLEEP_RHYTHM))
        if not isinstance(rhythm, dict):
            rhythm = dict(DEFAULT_SLEEP_RHYTHM)
            state["sleep_rhythm"] = rhythm
        updated: dict[str, str] = {}
        for key, alias in (
            ("wake_hm", "wake_hhmm"),
            ("sleep_hm", "sleep_hhmm"),
            ("weekend_wake_hm", "weekend_wake_hhmm"),
        ):
            if key in payload or alias in payload:
                raw_hm = payload.get(key) if key in payload else payload.get(alias)
                rhythm[key] = _validate_hm(raw_hm, key)
                updated[key] = rhythm[key]
        if not updated:
            raise DailyLivingError(400, "INVALID_FIELDS", "at least one rhythm field is required")
        if _hm_to_minutes(rhythm["wake_hm"]) == _hm_to_minutes(rhythm["sleep_hm"]) or _hm_to_minutes(
            rhythm["weekend_wake_hm"]
        ) == _hm_to_minutes(rhythm["sleep_hm"]):
            raise DailyLivingError(400, "INVALID_TIME_RANGE", "wake_hm and sleep_hm must differ")
        return {"action": action, "sleep_rhythm": dict(rhythm)}

    if action in ("update_schedule", "update_timetable"):
        return _apply_schedule_update(state, payload, action=action)

    if action == "upsert_date_override":
        return _apply_date_override(state, payload)

    if action == "update_llm_control":
        ctl = _normalize_llm_control(state.get("llm_control"))
        changed = False
        for key in ("enabled", "auto_daily_plan", "veg_friendly_default"):
            if key in payload and payload.get(key) is not None:
                if not isinstance(payload.get(key), bool):
                    raise DailyLivingError(400, "INVALID_FIELDS", f"{key} must be a boolean")
                ctl[key] = bool(payload.get(key))
                changed = True
        if "cooldown_minutes" in payload and payload.get("cooldown_minutes") is not None:
            raw_cd = payload.get("cooldown_minutes")
            if isinstance(raw_cd, bool) or not isinstance(raw_cd, int):
                raise DailyLivingError(400, "INVALID_FIELDS", "cooldown_minutes must be an integer")
            ctl["cooldown_minutes"] = max(15, min(720, int(raw_cd)))
            changed = True
        if not changed:
            raise DailyLivingError(400, "INVALID_FIELDS", "at least one llm_control field is required")
        state["llm_control"] = ctl
        return {"action": action, "llm_control": dict(ctl)}

    raise DailyLivingError(400, "UNKNOWN_ACTION", f"Unsupported partner action: {action}")


def _apply_subject_action(
    state: dict[str, Any],
    action: str,
    payload: Mapping[str, Any],
    now_dt: datetime,
) -> dict[str, Any]:
    counters = _current_counters(state, now_dt)
    rhythm = state.get("sleep_rhythm") or DEFAULT_SLEEP_RHYTHM
    weekday = int(now_dt.isoweekday())
    bio = _biological_windows(weekday, rhythm)

    if action == "start_activity":
        prim = str(payload.get("primitive") or "").strip()
        if prim not in PRIMITIVES:
            raise DailyLivingError(400, "INVALID_FIELDS", f"unsupported primitive: {prim!r}")
        title = _sanitize_text(payload.get("title_cn") or payload.get("label_cn"), field="title_cn", max_len=MAX_TIMETABLE_TITLE)
        away = bool(payload.get("away_from_home")) if "away_from_home" in payload else (prim in _AWAY_PRIMITIVES)
        default_loc = "外面" if away else "房间"
        loc = _sanitize_text(payload.get("location_cn") or default_loc, field="location_cn", max_len=MAX_TIMETABLE_TITLE, required=False) or default_loc
        detail = _sanitize_text(payload.get("detail_cn"), field="detail_cn", max_len=MAX_NOTE_CHARS, required=False) or f"在{loc}{title}"
        dur = max(15, min(360, _safe_int(payload.get("duration_minutes"), 60)))
        zone = None if away else (str(payload.get("room_zone") or "").strip() or _default_zone_for_primitive(prim))
        ov = _make_override(
            state,
            now_dt,
            action=action,
            kind=prim,
            primitive=prim,
            title_cn=title,
            label_cn=title,
            detail_cn=detail,
            location_id="away_place" if away else f"home_{zone or 'room'}",
            location_cn=loc,
            room_zone=zone,
            away_from_home=away,
            duration_minutes=dur,
            quiet_sleep=(prim in ("sleeping", "napping")),
            hand_busy_private=(prim == "washing"),
        )
        ov["activity_id"] = f"activity_{_safe_int(state.get('revision'), 0) + 1}"
        return {"action": action, "active_override": ov}

    if action == "finish_activity":
        activity_id = payload.get("activity_id")
        if not isinstance(activity_id, str) or not activity_id or len(activity_id) > 96:
            raise DailyLivingError(400, "ACTIVITY_ID_REQUIRED", "请先读取当前作息，确认要结束的活动并提交其 activity_id。")
        active = state.get("active_override")
        if not isinstance(active, Mapping) or _open_activity_id(active) != activity_id:
            raise DailyLivingError(409, "ACTIVITY_CHANGED", "这项活动已切换或结束，请重新读取作息确认。")
        started = _parse_iso_strict(active.get("started_at"))
        ends = _parse_iso_strict(active.get("ends_at"))
        title = str(active.get("title_cn") or "").strip()
        if not title or started is None or ends is None or not started <= now_dt < ends:
            raise DailyLivingError(409, "ACTIVITY_CHANGED", "这项活动已切换或结束，请重新读取作息确认。")

        _clear_override(state)
        primitive = str(active.get("primitive") or "")
        rows = state.setdefault("journal_history", {}).setdefault(now_dt.date().isoformat(), [])
        rows.append({
            "receipt_ref": f"activity_finish:{activity_id}",
            "time_hm": now_dt.strftime("%H:%M"),
            "kind": "activity_finish",
            "primitive": primitive,
            "title_cn": f"完成「{title}」",
            "detail_cn": "",
        })
        return {"action": action, "finished": primitive, "activity_id": activity_id}

    if action == "skip_block":
        _clear_override(state)
        local_date = now_dt.date().isoformat()
        overrides = state.setdefault("date_overrides", {})
        if isinstance(overrides, dict):
            title = _sanitize_text(payload.get("title_cn"), field="title_cn", max_len=MAX_TIMETABLE_TITLE, required=False)
            sched = (state.get("weekly_schedule") or {}).get(str(weekday)) or []
            if title:
                kept = [b for b in sched if str(b.get("title_cn") or b.get("title")) != title]
                overrides[local_date] = {"mode": "replace" if kept else "day_off", "blocks": kept}
            else:
                overrides[local_date] = {"mode": "day_off", "blocks": []}
        return {"action": action, "skipped_date": local_date}

    if action == "start_meal":
        raw_slot = _normalize_meal_slot(payload.get("meal_slot"))
        now_min = now_dt.hour * 60 + now_dt.minute
        resolved_slot = raw_slot or ""
        if not resolved_slot:
            for sk, _slbl, start, end in bio["meal_slots"]:
                if _in_arc(now_min, (start - 30) % 1440, (end + 30) % 1440):
                    resolved_slot = sk
                    break
        meal_slot = raw_slot or resolved_slot or "meal"
        label = {"breakfast": "早饭", "lunch": "午饭", "dinner": "晚饭"}.get(meal_slot, "吃饭")
        ov = _make_override(
            state,
            now_dt,
            action=action,
            kind="eating",
            primitive="eating",
            title_cn=label,
            label_cn=label,
            detail_cn="在房间吃饭" if label == "吃饭" else f"在房间吃{label}",
            location_id="home_room",
            location_cn="房间",
            room_zone="kitchen",
            duration_minutes=40,
        )
        slots_done = [str(s) for s in (counters.get("meal_slots_done") or []) if isinstance(s, str) and s]
        tok = resolved_slot if resolved_slot in ("breakfast", "lunch", "dinner") else f"adhoc_{len(slots_done) + 1}"
        if tok not in slots_done and len(slots_done) < 8:
            slots_done.append(tok)
        counters["meal_slots_done"] = slots_done
        return {"action": action, "active_override": ov}

    if action == "finish_meal":
        _clear_override(state)
        counters["meals_today"] = max(1, _safe_int(counters.get("meals_today"), 0))
        return {"action": action, "finished": "eating"}

    if action == "start_sleep":
        now_min = now_dt.hour * 60 + now_dt.minute
        today_wake = _wake_min(weekday, rhythm)
        tomorrow_wake = _wake_min((weekday % 7) + 1, rhythm)
        delta = (24 * 60 - now_min) + tomorrow_wake if now_min >= today_wake else (today_wake - now_min)
        if delta <= 0:
            delta += 24 * 60
        ov = _make_override(
            state,
            now_dt,
            action=action,
            kind="sleeping",
            primitive="sleeping",
            title_cn="睡觉中",
            label_cn="睡觉中",
            detail_cn="夜里熟睡，房间安静",
            location_id="home_bed",
            location_cn="卧室",
            room_zone="bed",
            duration_minutes=delta,
            quiet_sleep=True,
        )
        return {"action": action, "active_override": ov}

    if action == "wake_up":
        _clear_override(state)
        return {"action": action, "woke_up": True}

    if action == "attend_class":
        courses = list((state.get("weekly_schedule") or {}).get(str(weekday)) or [])
        requested = payload.get("course_title")
        course_title = (
            _sanitize_text(requested, field="course_title", max_len=MAX_TIMETABLE_TITLE, required=False)
            if requested is not None
            else ""
        )
        matched: Optional[Mapping[str, Any]] = None
        now_min = now_dt.hour * 60 + now_dt.minute
        for course in courses:
            c_title = str(course.get("title") or "")
            if course_title and c_title != course_title:
                continue
            if course_title or _in_arc(now_min, _hm_to_minutes(str(course["start_hm"])), _hm_to_minutes(str(course["end_hm"]))):
                matched = course
                break
        if matched is None:
            if course_title:
                raise DailyLivingError(404, "COURSE_NOT_FOUND", f"course not found: {course_title}")
            ov = _make_override(
                state,
                now_dt,
                action=action,
                kind="in_class",
                primitive="engaged_away",
                title_cn="上课中",
                label_cn="上课中",
                detail_cn="在教学楼上临时课程",
                location_id="campus_classroom",
                location_cn="教学楼教室",
                duration_minutes=95,
                away_from_home=True,
                at_campus=True,
            )
        else:
            em = _hm_to_minutes(str(matched["end_hm"]))
            end_dt = now_dt.replace(hour=em // 60, minute=em % 60, second=0, microsecond=0)
            if end_dt <= now_dt:
                end_dt = now_dt + timedelta(minutes=95)
            ov = _make_override(
                state,
                now_dt,
                action=action,
                kind="in_class",
                primitive="engaged_away",
                title_cn=str(matched["title"]),
                label_cn="上课中",
                detail_cn=f"在{matched.get('location_cn') or '教室'}上《{matched['title']}》",
                location_id="campus_classroom",
                location_cn=str(matched.get("location_cn") or "教学楼教室"),
                duration_minutes=95,
                away_from_home=True,
                at_campus=True,
                course_title=str(matched["title"]),
                ends_at_dt=end_dt,
            )
        keys_done = [str(s) for s in (counters.get("class_keys_done") or []) if isinstance(s, str) and s]
        tok = str(matched["start_hm"]) if matched is not None else (
            f"adhoc:{course_title}" if course_title else f"adhoc:{now_dt.strftime('%H:%M')}"
        )
        if tok not in keys_done and len(keys_done) < 16:
            keys_done.append(tok)
        counters["class_keys_done"] = keys_done
        return {"action": action, "active_override": ov}

    if action == "start_study":
        ov = _make_override(
            state,
            now_dt,
            action=action,
            kind="studying",
            primitive="focused_home",
            title_cn="自习",
            label_cn="自习",
            detail_cn="在书桌前安静自习",
            location_id="home_desk",
            location_cn="书桌",
            room_zone="desk",
            duration_minutes=90,
        )
        return {"action": action, "active_override": ov}

    if action == "finish_study":
        _clear_override(state)
        counters["study_done_today"] = int(counters.get("study_done_today") or 0) + 1
        return {"action": action, "study_done_today": counters["study_done_today"]}

    if action == "take_nap":
        ov = _make_override(
            state,
            now_dt,
            action=action,
            kind="afternoon_nap",
            primitive="napping",
            title_cn="午休",
            label_cn="午休",
            detail_cn="午后小睡一会儿",
            location_id="home_bed",
            location_cn="卧室",
            room_zone="bed",
            duration_minutes=40,
            quiet_sleep=True,
        )
        return {"action": action, "active_override": ov}

    if action == "go_to_library":
        ov = _make_override(
            state,
            now_dt,
            action=action,
            kind="library_study",
            primitive="engaged_away",
            title_cn="图书馆自习",
            label_cn="图书馆自习",
            detail_cn="在图书馆三楼安静自习",
            location_id="campus_library",
            location_cn="图书馆三楼",
            duration_minutes=90,
            away_from_home=True,
            at_campus=True,
        )
        return {"action": action, "active_override": ov}

    if action == "attend_club":
        ov = _make_override(
            state,
            now_dt,
            action=action,
            kind="club_activity",
            primitive="engaged_away",
            title_cn="社团活动",
            label_cn="社团活动",
            detail_cn="在画室社团工坊参加社团活动",
            location_id="campus_club",
            location_cn="画室社团工坊",
            duration_minutes=95,
            away_from_home=True,
            at_campus=True,
        )
        return {"action": action, "active_override": ov}

    if action == "go_errand_outing":
        ov = _make_override(
            state,
            now_dt,
            action=action,
            kind="errand_outing",
            primitive="casual_away",
            title_cn="出门采购",
            label_cn="出门采购",
            detail_cn="去街角便利店与书街采购",
            location_id="town_errand",
            location_cn="街角便利店与书街",
            duration_minutes=60,
            away_from_home=True,
            at_campus=False,
        )
        return {"action": action, "active_override": ov}

    if action == "prepare_meal":
        ov = _make_override(
            state,
            now_dt,
            action=action,
            kind="cooking_prep",
            primitive="meal_prep",
            title_cn="准备晚饭",
            label_cn="准备晚饭",
            detail_cn="在厨房准备晚饭",
            location_id="home_kitchen",
            location_cn="厨房",
            room_zone="kitchen",
            duration_minutes=25,
            away_from_home=False,
        )
        return {"action": action, "active_override": ov}

    if action == "take_shower":
        ov = _make_override(
            state,
            now_dt,
            action=action,
            kind="evening_shower",
            primitive="washing",
            title_cn="晚间洗澡",
            label_cn="晚间洗澡",
            detail_cn="在洗手间洗澡放松",
            location_id="home_bathroom",
            location_cn="洗手间",
            room_zone="entry",
            duration_minutes=30,
            away_from_home=False,
            hand_busy_private=True,
        )
        return {"action": action, "active_override": ov}

    raise DailyLivingError(400, "UNKNOWN_ACTION", f"Unsupported subject action: {action}")


def _collect_recent_multiday_recalls_zero_write(
    resolved_root: Path,
    work_state: Mapping[str, Any],
    *,
    local_date: str,
    now_iso: str,
) -> list[str]:
    rlf_mod, barrier = _load_forget_barrier_zero_write(resolved_root)
    if bool(barrier.get("fail_closed")):
        return []

    combined: list[str] = []
    seen_norms: set[str] = set()

    def _push_recall(raw_txt: str, *, core_norm: str = "") -> None:
        if len(combined) >= 4:
            return
        cleaned = " ".join(_strip_so(str(raw_txt or "").replace("\r", " ").replace("\n", " ")).split())[:60]
        if not cleaned:
            return
        norm_full = cleaned.casefold()
        norm_core = (core_norm or cleaned).strip().casefold()
        if norm_full in seen_norms or (norm_core and norm_core in seen_norms):
            return
        seen_norms.add(norm_full)
        if norm_core:
            seen_norms.add(norm_core)
        combined.append(cleaned)

    try:
        from components.life.scripts import lived_memory_sink as _lms
    except Exception:
        try:
            import lived_memory_sink as _lms  # type: ignore[no-redef]
        except Exception:
            _lms = None  # type: ignore[assignment]

    reader_fn = getattr(_lms, "read_recent_multiday_living_recalls_zero_write", None) if _lms is not None else None
    if callable(reader_fn):
        try:
            raw_rows = reader_fn(
                resolved_root,
                exclude_date=local_date,
                include_private=False,
                max_items=4,
                now_iso=now_iso,
            )
        except Exception:
            raw_rows = []
        if isinstance(raw_rows, Sequence) and not isinstance(raw_rows, (str, bytes)):
            for row in raw_rows:
                if isinstance(row, Mapping):
                    s_txt = str(row.get("summary") or row.get("gist_summary") or row.get("topic") or "").strip()
                    d_txt = str(row.get("exact_date") or str(row.get("occurred_at") or "")[:10]).strip()
                    if not s_txt:
                        continue
                    formatted = f"{d_txt} {s_txt}".strip() if (d_txt and d_txt not in s_txt) else s_txt
                    _push_recall(formatted, core_norm=s_txt)
                elif isinstance(row, str):
                    _push_recall(row)

    previous_date = (datetime.fromisoformat(local_date).date() - timedelta(days=1)).isoformat()
    for yt in _journal_activity_titles(work_state, previous_date)[-4:]:
        if not isinstance(yt, str) or not yt.strip():
            continue
        if _is_forget_blocked_safe(rlf_mod, barrier, {"summary": yt}, (yt,)):
            continue
        _push_recall(yt, core_norm=yt)

    return combined[:4]


def _build_safe_llm_context(
    state: Mapping[str, Any],
    now_dt: datetime,
    resolved_root: Path,
) -> dict[str, Any]:
    work_state = copy.deepcopy(dict(state))
    _maybe_rollover_journal(work_state, now_dt)

    weekday = int(now_dt.isoweekday())
    local_date = now_dt.date().isoformat()
    now_iso = now_dt.replace(microsecond=0).isoformat()
    now_min = now_dt.hour * 60 + now_dt.minute
    rhythm = dict(work_state.get("sleep_rhythm") or DEFAULT_SLEEP_RHYTHM)
    llm_ctl = _normalize_llm_control(work_state.get("llm_control"))

    char_ctx = _read_character_context_zero_write(resolved_root, weekday)
    sick_leave = _read_sick_leave_zero_write(resolved_root)
    commitments = _read_world_commitment_blocks_zero_write(resolved_root, now_dt)
    runtime_blocks = _read_emotional_tension_obligations_zero_write(resolved_root, now_dt)
    recipes, dislikes = _read_recipes_and_dislikes_zero_write(
        resolved_root, veg_default=bool(llm_ctl.get("veg_friendly_default", True))
    )

    state_no_llm = dict(work_state)
    state_no_llm["llm_day_plan"] = {}
    fixed_segments = _today_effective_segments(
        state_no_llm,
        weekday=weekday,
        local_date=local_date,
        pack_blocks=char_ctx["pack_blocks"],
        prev_pack_blocks=char_ctx.get("prev_pack_blocks"),
        commitment_blocks=commitments,
        sick_leave_rest=sick_leave,
        runtime_blocks=runtime_blocks,
    )
    free_gaps = _compute_free_gaps(weekday, rhythm, fixed_segments, now_min=now_min)
    proj = _project(
        work_state,
        now_dt,
        state_exists=True,
        day_root=resolved_root,
        _allow_local_fallback=False,
    )
    weather = proj.get("weather_outfit") or {}

    fixed_summary = [
        {
            "title_cn": str(b.get("title_cn") or b.get("title") or ""),
            "location_cn": str(b.get("location_cn") or ""),
            "primitive": str(b.get("primitive") or "engaged_away"),
            "start_hm": _minutes_to_hm(s_m),
            "end_hm": _minutes_to_hm(e_m),
            "obligation_id": str(b.get("obligation_id") or ""),
            "pay_cents": _safe_int(b.get("pay_cents"), 0),
            "feeling": str(b.get("feeling") or "NEUTRAL"),
            "verified_work": bool(
                b.get("pay_cents") or b.get("obligation_id") or b.get("verified_work")
            ),
        }
        for s_m, e_m, b in fixed_segments
    ]
    recent_treats = [
        str(t.get("item_name_cn") or "")
        for t in (work_state.get("treats") or [])[-2:]
        if isinstance(t, Mapping) and str(t.get("recorded_at") or "").startswith(local_date)
    ]
    partner_notes_proj = proj.get("partner_notes") or []
    partner_schedule_notes: list[str] = []
    for pn in partner_notes_proj:
        if not isinstance(pn, Mapping):
            continue
        txt = " ".join(_strip_so(str(pn.get("text_cn") or pn.get("note_cn") or "")).split())[:60]
        if txt and txt not in partner_schedule_notes:
            partner_schedule_notes.append(txt)
        if len(partner_schedule_notes) >= 3:
            break

    raw_ctx: dict[str, Any] = {
        "local_date": local_date,
        "local_hhmm": now_dt.strftime("%H:%M"),
        "weekday": weekday,
        "weekday_cn": WEEKDAY_CN[weekday],
        "display_name": char_ctx["display_name"],
        "pronouns": char_ctx["pronouns"],
        "life_stage": char_ctx["life_stage"],
        "persona_core": char_ctx["persona_core"],
        "persona_conversation_cn": str(char_ctx.get("persona_conversation_cn") or "")[:80],
        "season": "winter" if now_dt.month in (12, 1, 2) else ("spring" if now_dt.month in (3, 4, 5) else ("summer" if now_dt.month in (6, 7, 8) else "autumn")),
        "weather_cn": str(weather.get("weather_cn") or ""),
        "temperature_band_cn": str(weather.get("temperature_band_cn") or ""),
        "umbrella_needed": bool(weather.get("umbrella_needed")),
        "sleep_rhythm": dict(rhythm),
        "fixed_blocks": fixed_summary[:8],
        "world_commitments": [str(c.get("title_cn") or "") for c in commitments][:4],
        "recent_yesterday_summary": str(proj.get("yesterday_journal_summary") or "")[:120],
        "recent_multiday_recalls": _collect_recent_multiday_recalls_zero_write(
            resolved_root, work_state, local_date=local_date, now_iso=now_iso
        ),
        "recent_plan_titles": [
            str(b.get("title_cn") or "")
            for b in ((work_state.get("llm_day_plan") or {}).get("blocks") or [])
            if isinstance(b, Mapping)
        ][:8],
        "available_recipes": recipes[:8],
        "disliked_foods": dislikes[:8],
        "veg_friendly_default": bool(llm_ctl.get("veg_friendly_default", True)),
        "current_activity": {
            "primitive": str(proj["current_activity"].get("primitive") or ""),
            "title_cn": str(proj["current_activity"].get("title_cn") or ""),
            "location_cn": str(proj["current_activity"].get("location_cn") or ""),
            "started_hm": str(proj["current_activity"].get("started_hm") or ""),
            "ends_hm": str(proj["current_activity"].get("ends_hm") or ""),
        },
        "free_gaps": free_gaps,
        "partner_recent_notes_count": len(partner_notes_proj),
        "partner_schedule_notes": partner_schedule_notes,
        "recent_treat_cn": recent_treats[-1] if recent_treats else "",
        "body_bands": _read_body_bands_zero_write(resolved_root),
        "budget_tight": _read_budget_tight_zero_write(resolved_root),
        "temper_cn": str(char_ctx.get("temper_cn") or ""),
        "active_prop_affordances": read_active_prop_affordances_zero_write(
            resolved_root,
            now_dt,
            state=work_state,
            has_subject_capability=True,
        ),
        "recent_settled_traces": list(
            ((proj.get("today_settled_summary") or {}).get("traces") or [])
            if isinstance(proj.get("today_settled_summary"), Mapping)
            else []
        )[-3:],
        "town_atmosphere_cues": _read_town_atmosphere_cues_zero_write(resolved_root, now_iso),
        "neighborhood_social_cues": _read_neighborhood_social_cues_zero_write(resolved_root),
        "dynamic_catalog_snapshot": _read_dynamic_catalog_cues_zero_write(resolved_root, now_iso),
        "third_space_availability": _read_third_space_cues_zero_write(resolved_root, now_iso),
        "acquaintance_cues": _read_acquaintance_cues_zero_write(resolved_root, now_iso),
        "craft_and_hobby_cues": _read_craft_and_hobby_cues_zero_write(resolved_root),
        "open_desires_summary": _read_open_desires_summary_zero_write(resolved_root, now_iso=now_iso),
        "desire_mainline_summary": _read_desire_mainline_routine_cues_zero_write(
            resolved_root,
            now_iso=now_iso,
            include_subject_guidance=True,
        ),
        "morning_dream_echo": _read_morning_dream_echo_zero_write(
            resolved_root,
            local_date=local_date,
            local_hhmm=now_dt.strftime("%H:%M"),
            now_iso=now_iso,
            has_subject_capability=True,
        ),
        "chalkboard_and_surplus_cues": _read_chalkboard_and_surplus_cues_zero_write(
            resolved_root,
            weather_str=str(weather.get("weather_cn") or ""),
            local_hhmm=now_dt.strftime("%H:%M"),
            now_iso=now_iso,
        ),
        "smoke_knob": str(
            (proj.get("world_director_cues") or {}).get("smoke_knob") or "offline_zero"
        ),
        "world_director_cues": {
            "smoke_knob": str((proj.get("world_director_cues") or {}).get("smoke_knob") or "offline_zero"),
            "chalkboard_line": str((proj.get("world_director_cues") or {}).get("chalkboard_line") or "")[:40],
            "open_thread": str((proj.get("world_director_cues") or {}).get("open_thread") or "")[:80],
            "weather": str((proj.get("world_director_cues") or {}).get("weather") or "clear")[:24],
            "is_quiet_day": bool((proj.get("world_director_cues") or {}).get("is_quiet_day")),
            "weather_veto_active": bool((proj.get("world_director_cues") or {}).get("weather_veto_active")),
            "ferry_note_cn": str(((proj.get("world_director_cues") or {}).get("ferry_and_lamps") or {}).get("status_note_cn") or "")[:64],
            "regular_walk_cn": str(((proj.get("world_director_cues") or {}).get("regular_walk") or {}).get("summary_cn") or "")[:64],
        },
        "economy_snapshot": _read_economy_snapshot_zero_write(resolved_root, now_iso),
        "illness_phase": _read_illness_phase_zero_write(resolved_root)[0],
        "active_life_arcs": _project_life_arcs_summary(work_state)["active"],
        "recent_completed_arcs": _project_life_arcs_summary(work_state)["completed"][-4:],
        "available_gigs": read_daily_gig_board_zero_write(resolved_root, now_dt, state=work_state),
        "gigs_done_today": (
            len(work_state.get("gigs_claimed_today") or [])
            if str(work_state.get("gigs_claimed_date") or "") == local_date
            else 0
        ),
        "active_inquiries_summary": _read_active_inquiries_zero_write(resolved_root, now_iso),
        "satiation_domains": _read_satiation_domains_zero_write(resolved_root, now_iso),
        "second_order_rules_active": _read_second_order_rules_zero_write(resolved_root, now_iso),
    }
    allowed_keys = getattr(_llm_planner, "SAFE_DAILY_LIVING_LLM_CONTEXT_KEYS", None)
    if isinstance(allowed_keys, (set, frozenset)):
        return {k: v for k, v in raw_ctx.items() if k in allowed_keys}
    return raw_ctx


def _settle_desire_updates_from_plan(
    desire_updates: Any,
    *,
    resolved_root: Optional[Path],
    local_date: str,
    now_iso: str,
) -> None:
    """Settle desire spawn/resolve/friction from LLM plan result (W38, Ch.130)."""
    if resolved_root is None or not isinstance(desire_updates, Mapping):
        return
    try:
        from components.life.scripts import v05_dreams_desires_foreshadow as _v05_du
    except Exception:
        try:
            import v05_dreams_desires_foreshadow as _v05_du  # type: ignore[no-redef]
        except Exception:
            return
    # --- spawn ---
    for sp in desire_updates.get("spawn") or []:
        if not isinstance(sp, Mapping):
            continue
        try:
            _v05_du.record_subject_desire(
                resolved_root,
                layer=str(sp.get("layer") or "micro_craving"),
                text=str(sp.get("title_cn") or sp.get("text") or "")[:120],
                category=str(sp.get("category") or "daily_comfort"),
                world_anchor=str(sp.get("world_anchor") or "")[:60] or None,
                shared=True,
                origin="self_emerged",
                now_iso=now_iso,
                actor_side="subject",
            )
        except Exception:
            pass
    # --- resolve ---
    for rv in desire_updates.get("resolve") or []:
        if not isinstance(rv, Mapping):
            continue
        did = str(rv.get("desire_id") or "").strip()
        if not did:
            continue
        outcome = str(rv.get("outcome") or "fulfilled").strip()
        note_cn = str(rv.get("note_cn") or "").strip()[:120]
        mapped_status = outcome
        if outcome == "mild_letdown":
            mapped_status = "fulfilled"
            if not note_cn:
                note_cn = "跟想象中稍微有点不一样，但也算试过了"
        elif outcome == "fulfilled":
            det = int(hashlib.sha256(f"{local_date}:{did}".encode()).hexdigest()[:4], 16) % 100
            if det < 18:
                if not note_cn:
                    note_cn = "跟想象中稍微有点不一样，但也算试过了"
            mapped_status = "fulfilled"
        elif outcome not in ("faded", "conflicted"):
            mapped_status = "fulfilled"
        try:
            _v05_du.resolve_subject_desire(
                resolved_root,
                desire_id=did,
                status=mapped_status,
                resolution_note=note_cn or None,
                now_iso=now_iso,
                actor_side="subject",
            )
        except Exception:
            pass
    # --- friction ---
    for fr in desire_updates.get("friction") or []:
        if not isinstance(fr, Mapping):
            continue
        did = str(fr.get("desire_id") or "").strip()
        if not did:
            continue
        reason_cn = str(fr.get("reason_cn") or "").strip()[:64]
        try:
            fr_res = _v05_du.record_desire_friction(
                resolved_root,
                desire_id=did,
                friction_reason=reason_cn or None,
                now_iso=now_iso,
            )
            if isinstance(fr_res, Mapping) and int(fr_res.get("friction_count") or 0) >= 3:
                try:
                    _v05_du.resolve_subject_desire(
                        resolved_root,
                        desire_id=did,
                        status="faded",
                        resolution_note="算啦，不惦记这个了",
                        now_iso=now_iso,
                        actor_side="subject",
                    )
                except Exception:
                    pass
        except Exception:
            pass


def _check_llm_call_limits(llm_ctl: Mapping[str, Any], now_dt: datetime, *, is_auto: bool) -> None:
    local_date = now_dt.date().isoformat()
    calls_today = _safe_int(llm_ctl.get("calls_today"), 0) if str(llm_ctl.get("calls_date") or "") == local_date else 0
    if calls_today >= _llm_planner.MAX_LLM_DAILY_LIVING_CALLS_PER_DAY:
        raise DailyLivingError(
            429,
            "LLM_DAILY_CAP_REACHED",
            "今天已经调整过几次生活节奏，先顺着这样过吧",
        )
    last_dt = _parse_iso_strict(llm_ctl.get("last_call_at"))
    if last_dt is not None:
        elapsed_sec = (now_dt - last_dt).total_seconds()
        cd_sec = (
            _safe_int(llm_ctl.get("cooldown_minutes"), _llm_planner.DEFAULT_LLM_COOLDOWN_MINUTES) * 60
            if is_auto
            else _llm_planner.MIN_MANUAL_LLM_COOLDOWN_SECONDS
        )
        if 0 <= elapsed_sec < cd_sec:
            raise DailyLivingError(
                429,
                "LLM_COOLDOWN_ACTIVE",
                "刚刚才聊过今天的安排，过一会儿再重新理一次",
            )


def _commit_llm_plan_result(
    state: dict[str, Any],
    *,
    action: str,
    res: Mapping[str, Any],
    now_dt: datetime,
    resolved_root: Optional[Path] = None,
) -> dict[str, Any]:
    local_date = now_dt.date().isoformat()
    iso_stamp = now_dt.replace(microsecond=0).isoformat()
    ctl = _normalize_llm_control(state.get("llm_control"))
    if str(ctl.get("calls_date") or "") != local_date:
        ctl["calls_today"] = 0
        ctl["calls_date"] = local_date
    llm_calls_delta = int(res.get("llm_calls") or 0)
    ctl["calls_today"] = int(ctl.get("calls_today") or 0) + llm_calls_delta
    if llm_calls_delta > 0:
        ctl["last_call_at"] = iso_stamp

    if not res.get("ok"):
        ctl["last_error_cn"] = _strip_so(str(res.get("detail_cn") or "模型未返回有效结果"))[:120]
        state["llm_control"] = ctl
        return {"action": action, "llm_calls": int(res.get("llm_calls") or 0), "ok": False}

    ctl["last_error_cn"] = ""
    ctl["last_model"] = str(res.get("model") or "")[:64]

    if action == "llm_plan_today":
        plan = dict(res.get("plan") or {})
        thought = str(plan.get("thought_cn") or "顺着今天的节奏慢慢过").strip()[:80]
        plan_blocks = copy.deepcopy(list(plan.get("blocks") or []))
        _apply_llm_arc_spawns(
            state,
            plan_blocks,
            plan.get("arc_updates"),
            local_date=local_date,
            resolved_root=resolved_root,
            now_iso=iso_stamp,
        )
        # --- W38: settle desire_updates from LLM plan (spawn/resolve/friction) ---
        _settle_desire_updates_from_plan(
            plan.get("desire_updates"),
            resolved_root=resolved_root,
            local_date=local_date,
            now_iso=iso_stamp,
        )
        chalk_pb = (
            dict(plan.get("chalkboard_piggyback"))
            if isinstance(plan.get("chalkboard_piggyback"), Mapping)
            else (
                dict(res.get("chalkboard_piggyback"))
                if isinstance(res.get("chalkboard_piggyback"), Mapping)
                else {}
            )
        )
        chalk_line = str(plan.get("chalkboard_line") or chalk_pb.get("text_cn") or "").strip()[:36]
        state["llm_day_plan"] = {
            "local_date": local_date,
            "generated_at": iso_stamp,
            "model": ctl["last_model"],
            "blocks": plan_blocks,
            "skip_blocks": list(plan.get("skip_blocks") or []),
            "meals": dict(plan.get("meals") or {}),
            "free_mood_cn": str(plan.get("free_mood_cn") or ""),
            "carry_hint_cn": str(plan.get("carry_hint_cn") or ""),
            "thought_cn": thought,
            "chalkboard_line": chalk_line,
            "chalkboard_piggyback": chalk_pb,
        }
        ctl["last_plan_date"] = local_date
        ctl["last_decision_cn"] = thought
        state["llm_control"] = ctl
        return {
            "action": action,
            "llm_calls": int(res.get("llm_calls") or 1),
            "llm_day_plan": copy.deepcopy(state["llm_day_plan"]),
            "life_arcs": _project_life_arcs_summary(state),
            "llm_control": dict(ctl),
        }

    # llm_replan_now
    decision = str(res.get("decision") or "keep")
    thought = str(res.get("thought_cn") or ("顺着此刻的节奏继续" if decision == "keep" else "临时换一件小事做")).strip()[:80]
    ctl["last_decision_cn"] = thought
    state["llm_control"] = ctl
    ov = res.get("override")
    applied_override = None
    if decision == "shift" and isinstance(ov, Mapping):
        prim = str(ov.get("primitive") or "free_home")
        away = bool(ov.get("away_from_home"))
        eff_doc = ov.get("effect") if isinstance(ov.get("effect"), Mapping) else None
        dish_hint = str((eff_doc or {}).get("dish_cn") or "").strip()[:24] if eff_doc else ""
        applied_override = _make_override(
            state,
            now_dt,
            action=action,
            kind=prim,
            primitive=prim,
            title_cn=str(ov.get("title_cn") or "心血来潮"),
            label_cn=str(ov.get("label_cn") or ov.get("title_cn") or "心血来潮"),
            detail_cn=str(ov.get("detail_cn") or ""),
            location_id="away_place" if away else f"home_{ov.get('room_zone') or 'room'}",
            location_cn=str(ov.get("location_cn") or ("外面" if away else "屋里")),
            room_zone=ov.get("room_zone"),
            away_from_home=away,
            duration_minutes=_safe_int(ov.get("duration_minutes"), 45),
            quiet_sleep=bool(ov.get("quiet_sleep")),
            hand_busy_private=bool(ov.get("hand_busy_private")),
            source="llm_plan",
            effect=eff_doc,
            dish_cn=dish_hint,
        )
    return {
        "action": action,
        "decision": decision,
        "thought_cn": thought,
        "active_override": applied_override,
        "llm_calls": int(res.get("llm_calls") or 1),
        "llm_control": dict(ctl),
    }


def apply_daily_living_action(
    day_root: Path | str,
    payload: Any,
    *,
    actor_side: str = "partner",
    now_iso: Optional[str] = None,
    llm_proposal_fn: Optional[Callable[[dict[str, Any]], dict[str, Any]]] = None,
    env: Optional[Mapping[str, str]] = None,
) -> dict[str, Any]:
    """Apply one guarded action and atomically persist the state (locked RMW)."""

    side = str(actor_side or "partner").strip().lower()
    if side not in ("partner", "subject"):
        raise DailyLivingError(403, "FORBIDDEN_ACTOR_SIDE", f"Unsupported actor_side: {actor_side!r}")

    if not isinstance(payload, Mapping) or not payload:
        raise DailyLivingError(400, "INVALID_FIELDS", "payload must be a non-empty JSON object")

    for key in payload:
        if not isinstance(key, str) or not key.strip() or key != key.strip():
            raise DailyLivingError(400, "INVALID_FIELDS", "blank or padded key forbidden")

    smuggled = sorted(
        key for key in payload if isinstance(key, str) and key.strip().lower() in SMUGGLED_ACTOR_KEYS
    )
    if smuggled:
        raise DailyLivingError(400, "SMUGGLED_ACTOR_FIELD", f"Client may not supply {', '.join(smuggled)}")

    action = payload.get("action")
    if not isinstance(action, str) or not action.strip():
        raise DailyLivingError(400, "INVALID_FIELDS", "action is required")
    action = action.strip()

    if action not in ALL_ALLOWED_ACTIONS:
        raise DailyLivingError(400, "UNKNOWN_ACTION", f"Unsupported action: {action}")

    if action in SUBJECT_ONLY_ACTIONS and side != "subject":
        raise DailyLivingError(403, "FORBIDDEN_ACTOR_SIDE", f"{action} is subject-only; actor_side={side!r} refused")

    op_key = ""
    op_payload_hash = ""
    if "operation_key" in payload and payload.get("operation_key") is not None:
        raw_op_key = payload.get("operation_key")
        if (
            not isinstance(raw_op_key, str)
            or not raw_op_key.strip()
            or len(raw_op_key.strip()) > MAX_OPERATION_KEY_CHARS
        ):
            raise DailyLivingError(
                400, "INVALID_FIELDS", f"operation_key must be a non-empty string <= {MAX_OPERATION_KEY_CHARS} chars"
            )
        op_key = raw_op_key.strip()
        op_payload_hash = _tx.payload_fingerprint(
            {"actor_side": side, "payload": {k: v for k, v in payload.items() if k != "operation_key"}}
        )

    now_dt = _parse_now(now_iso)
    state_path = daily_living_state_path(day_root)
    resolved_root = state_path.parent.parent
    _assert_safe_state_path(day_root, state_path)

    # LLM director actions release the file lock across network/model generation so live GET/ticks stay responsive.
    llm_res: Optional[dict[str, Any]] = None
    if action in ("llm_plan_today", "llm_replan_now"):
        with _tx.state_file_lock(state_path):
            _assert_safe_state_path(day_root, state_path)
            existing = _read_json_readonly(state_path)
            if existing is None:
                if state_path.exists():
                    raise DailyLivingError(503, "STATE_UNREADABLE", "Daily-living state is unreadable; refusing overwrite")
                snap_state = _load_state_for_write(now_dt)
            else:
                snap_state = _normalize_state(existing, now_dt)
            if op_key:
                op_st, cached = _tx.reconcile_evicted_or_active_op(
                    resolved_root, snap_state, op_key, dict_key="recent_op_receipts", payload_hash=op_payload_hash
                )
                if op_st == "conflict":
                    raise DailyLivingError(409, "OPERATION_KEY_CONFLICT", f"operation_key {op_key!r} reused")
                if op_st in ("hit_full", "hit_evicted") and isinstance(cached, Mapping):
                    replay = copy.deepcopy(dict(cached))
                    replay["idempotent_replay"] = True
                    replay["zero_write"] = True
                    replay["llm_calls"] = 0
                    replay["daily_living"] = _project(snap_state, now_dt, state_exists=True, day_root=resolved_root)
                    return replay
            _check_llm_call_limits(snap_state["llm_control"], now_dt, is_auto=False)
            safe_ctx = _build_safe_llm_context(snap_state, now_dt, resolved_root)

        if action == "llm_plan_today":
            llm_res = _llm_planner.plan_today_with_llm(
                resolved_root, safe_ctx, now_iso=now_dt.replace(microsecond=0).isoformat(), llm_proposal_fn=llm_proposal_fn, env=env
            )
        else:
            llm_res = _llm_planner.replan_moment_with_llm(
                resolved_root, safe_ctx, now_iso=now_dt.replace(microsecond=0).isoformat(), llm_proposal_fn=llm_proposal_fn, env=env
            )

    with _tx.state_file_lock(state_path):
        _assert_safe_state_path(day_root, state_path)
        existing = _read_json_readonly(state_path)
        if existing is None:
            if state_path.exists():
                raise DailyLivingError(503, "STATE_UNREADABLE", "Daily-living state is unreadable; refusing overwrite")
            state = _load_state_for_write(now_dt)
        else:
            state = _normalize_state(existing, now_dt)

        _maybe_rollover_journal(state, now_dt)

        if op_key:
            op_status, cached = _tx.reconcile_evicted_or_active_op(
                resolved_root, state, op_key, dict_key="recent_op_receipts", payload_hash=op_payload_hash
            )
            if op_status == "conflict":
                raise DailyLivingError(
                    409, "OPERATION_KEY_CONFLICT", f"operation_key {op_key!r} reused with different actor or payload"
                )
            if op_status in ("hit_full", "hit_evicted") and isinstance(cached, Mapping):
                if (
                    not cached.get("payload_hash")
                    and (
                        (cached.get("actor_side") and cached.get("actor_side") != side)
                        or (cached.get("action") and cached.get("action") != action)
                    )
                ):
                    raise DailyLivingError(
                        409, "OPERATION_KEY_CONFLICT", f"operation_key {op_key!r} reused with different actor or action"
                    )
                replay = copy.deepcopy(dict(cached))
                replay["idempotent_replay"] = True
                replay["zero_write"] = True
                replay["llm_calls"] = 0
                replay.setdefault("action", action)
                replay.setdefault("actor_side", side)
                replay["daily_living"] = _project(state, now_dt, state_exists=True, day_root=resolved_root)
                return replay

        llm_calls_made = 0
        if llm_res is not None:
            result = _commit_llm_plan_result(state, action=action, res=llm_res, now_dt=now_dt, resolved_root=resolved_root)
            llm_calls_made = int(llm_res.get("llm_calls") or 0)
            if not llm_res.get("ok"):
                state["schema"] = SCHEMA
                state["revision"] = _safe_int(state.get("revision"), 0) + 1
                state["updated_at"] = now_dt.replace(microsecond=0).isoformat()
                _tx.atomic_write_json(state_path, state)
                reason_code = str(llm_res.get("reason_code") or "LLM_GENERATION_FAILED")
                status_code = 503 if reason_code == "LLM_UNCONFIGURED" else (429 if "BUDGET" in reason_code or "LIMIT" in reason_code else 502)
                raise DailyLivingError(status_code, reason_code, str(llm_res.get("detail_cn") or reason_code))
        elif action in SUBJECT_ONLY_ACTIONS:
            result = _apply_subject_action(state, action, payload, now_dt)
        else:
            result = _apply_partner_action(state, action, payload, now_dt)

        projection = _project(
            state,
            now_dt,
            state_exists=True,
            day_root=resolved_root,
            _include_world_extensions=False,
        )
        _sync_counters_from_projection(state, now_dt, projection)
        _record_journal_history(state, projection, now_dt)

        state["schema"] = SCHEMA
        state["revision"] = _safe_int(state.get("revision"), 0) + 1
        state["updated_at"] = now_dt.replace(microsecond=0).isoformat()

        receipt = {
            "schema": SCHEMA,
            "action": action,
            "actor_side": side,
            "revision": state["revision"],
            "recorded_at": state["updated_at"],
            "zero_write": False,
            "llm_calls": llm_calls_made,
        }
        receipt.update(result)
        if op_key:
            _tx.stamp_receipt(
                state,
                op_key,
                receipt,
                revision=state["revision"],
                dict_key="recent_op_receipts",
                payload_hash=op_payload_hash,
                committed_at=state["updated_at"],
            )
            _tx.trim_receipts_by_op_seq(state, dict_key="recent_op_receipts", max_keep=MAX_OP_RECEIPTS)

        _tx.atomic_write_json(state_path, state)

    return receipt


# ---------------------------------------------------------------------------------------------
# O(1) Zero-Write Heartbeat & Optional Daily LLM Auto-Director
# ---------------------------------------------------------------------------------------------


def check_daily_living_tick_needed_zero_write(
    day_root: Path | str,
    now_iso: Optional[str],
) -> bool:
    state_path = daily_living_state_path(day_root)
    if not _is_regular_file(state_path):
        return False
    doc = _read_json_readonly(state_path)
    if doc is None:
        return False
    now_dt = _parse_now(now_iso)
    state = _normalize_state(doc, now_dt)
    projection = _project(
        state,
        now_dt,
        state_exists=True,
        day_root=state_path.parent.parent,
        _include_world_extensions=False,
    )
    marker = state.get("last_tick_marker")
    if not isinstance(marker, Mapping):
        return True
    if state.get("pending_memory_events"):
        return True
    if not _same_observed_slot(marker, projection):
        return True
    ticked = _parse_iso_strict(marker.get("ticked_at"))
    # The host polls every minute. Keep occasional proof of attendance in long slots.
    return ticked is None or (now_dt - ticked).total_seconds() >= _dwell.HOST_GAP_MIN_SECONDS // 2


def _compute_planned_wake_iso(
    now_dt: datetime,
    active: Mapping[str, Any],
    rhythm: Mapping[str, str],
) -> str:
    ends_hm = str(active.get("ends_hm") or rhythm.get("wake_hm") or "07:30").strip()
    if _HM_RE.match(ends_hm):
        hh, mm = (int(x) for x in ends_hm.split(":", 1))
        cand = now_dt.replace(hour=hh, minute=mm, second=0, microsecond=0)
        if cand <= now_dt:
            cand = cand + timedelta(days=1)
        return cand.isoformat()
    return (now_dt + timedelta(hours=8)).replace(microsecond=0).isoformat()


def _settle_sleep_wake_transitions(
    resolved_root: Path,
    *,
    prev_prim: str,
    cur_prim: str,
    active: Mapping[str, Any],
    local_date: str,
    rhythm: Mapping[str, str],
    now_dt: datetime,
    settled_events: list[str],
) -> None:
    """0-LLM sleep-onset & wake-onset cross-module hooks (safe no-op when files/packs absent)."""
    now_stamp = now_dt.replace(microsecond=0).isoformat()

    # 1. Sleep-onset: entering "sleeping"
    if prev_prim != "sleeping" and cur_prim == "sleeping":
        sleep_sid = f"v09_sleep_{local_date}_{str(active.get('started_hm') or '2315').replace(':', '')}"[:64]
        planned_wake = _compute_planned_wake_iso(now_dt, active, rhythm)
        try:
            from components.world.scripts import v08_composable_body as _cb_slp
            bind_res = _cb_slp.auto_bind_world_sleep_if_enabled(
                resolved_root,
                sleep_activity_id=sleep_sid,
                started_at_iso=now_stamp,
                planned_wake_iso=planned_wake,
            )
            if isinstance(bind_res, Mapping) and bind_res.get("bound"):
                settled_events.append(f"sleep_body_bind:{sleep_sid}")
        except Exception:
            pass

        ai_path = resolved_root / "phone" / "adult_intimacy.json"
        if _is_regular_file(ai_path):
            ai_doc = _read_json_readonly(ai_path)
            if isinstance(ai_doc, Mapping):
                permits = ai_doc.get("permits") if isinstance(ai_doc.get("permits"), Mapping) else {}
                active_pid = str(permits.get("active_permit_id") or "").strip()
                records = permits.get("records") if isinstance(permits.get("records"), Mapping) else {}
                active_rec = records.get(active_pid) if active_pid else None
                has_active_permit = (
                    isinstance(active_rec, Mapping)
                    and str(active_rec.get("state") or "").upper() == "ACTIVE"
                ) or any(
                    isinstance(r, Mapping) and str(r.get("state") or "").upper() == "ACTIVE"
                    for r in records.values()
                )
                if has_active_permit:
                    try:
                        from components.phone import adult_intimacy_view as _ai_slp
                        _ai_slp.apply_adult_intimacy_action(
                            resolved_root,
                            {
                                "action": "update_body_context",
                                "awake": False,
                                "impairment": "sleeping",
                                "execution_id": f"v09_slp_safe:{local_date}:{str(active.get('started_hm') or 'slp')}"[:96],
                            },
                            now=now_stamp,
                            subject_view=True,
                        )
                        settled_events.append(f"sleep_intimacy_host_safety:{active_pid or local_date}")
                    except Exception:
                        pass

    # 2. Wake-onset: leaving "sleeping" -> non-"sleeping"
    elif prev_prim == "sleeping" and cur_prim != "sleeping":
        et_path = resolved_root / "phone" / "emotional_tension.json"
        if _is_regular_file(et_path):
            try:
                from components.phone import emotional_tension_view as _et_wk
                _et_wk.apply_emotional_tension_action(
                    resolved_root,
                    {
                        "action": "complete_sleep",
                        "operation_key": f"v09_wake:{local_date}:{str(active.get('started_hm') or 'wake')}"[:96],
                    },
                    now=now_stamp,
                    subject_view=True,
                )
                settled_events.append(f"wake_emotional_tension:{local_date}")
            except Exception:
                pass

        try:
            from components.world.scripts import v08_composable_body as _cb_wk
            cb_path = _cb_wk.state_path(resolved_root)
            if _is_regular_file(cb_path):
                cb_state = _cb_wk.read_composable_body_zero_write(
                    resolved_root,
                    has_subject_capability=True,
                    now_iso=now_stamp,
                )
                noct_pack = (cb_state.get("packs") or {}).get("nocturnal_emission") if isinstance(cb_state, Mapping) else None
                if isinstance(noct_pack, Mapping) and bool(noct_pack.get("enabled")):
                    acts = noct_pack.get("sleep_activities")
                    pending_sids: list[str] = []
                    if isinstance(acts, Mapping):
                        for sid, ledger in acts.items():
                            if isinstance(ledger, Mapping) and not bool(ledger.get("settled")):
                                pending_sids.append(str(sid))
                    elif isinstance(acts, list):
                        for ledger in acts:
                            if isinstance(ledger, Mapping) and not bool(ledger.get("settled")):
                                sid_val = str(ledger.get("sleep_activity_id") or "").strip()
                                if sid_val:
                                    pending_sids.append(sid_val)
                    for sid in pending_sids:
                        _cb_wk.settle_sleep_wake(
                            resolved_root,
                            {
                                "sleep_activity_id": sid,
                                "woke_at_iso": now_stamp,
                                "operation_key": f"v09_wake_cb:{sid}"[:96],
                            },
                            actor_side="subject",
                            now_iso=now_stamp,
                        )
                        settled_events.append(f"wake_body_settle:{sid}")
        except Exception:
            pass

        ai_path_wk = resolved_root / "phone" / "adult_intimacy.json"
        if _is_regular_file(ai_path_wk):
            try:
                from components.phone import adult_intimacy_view as _ai_wk
                _ai_wk.apply_adult_intimacy_action(
                    resolved_root,
                    {
                        "action": "update_body_context",
                        "sleep_completed": True,
                        "awake": True,
                        "execution_id": f"v09_wake_ai:{local_date}:{str(active.get('started_hm') or 'wake')}"[:96],
                    },
                    now=now_stamp,
                    subject_view=True,
                )
                settled_events.append(f"wake_intimacy_sleep_epoch:{local_date}")
            except Exception:
                pass


def _merge_pending_memory_events(
    state: dict[str, Any],
    new_events: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    queue = list(state.get("pending_memory_events") or [])
    seen = {
        str(item.get("episode_key") or "").strip()
        for item in queue
        if isinstance(item, Mapping) and str(item.get("episode_key") or "").strip()
    }
    for ev in new_events:
        if not isinstance(ev, Mapping):
            continue
        ep_key = str(ev.get("episode_key") or "").strip()[:160]
        if not ep_key or ep_key in seen:
            continue
        seen.add(ep_key)
        ev_copy = copy.deepcopy(dict(ev))
        ev_copy["episode_key"] = ep_key
        queue.append(ev_copy)
    state["pending_memory_events"] = queue
    return list(state["pending_memory_events"])


def _deliver_pending_memory_events(
    resolved_root: Path,
    pending_events: list[dict[str, Any]],
    *,
    now_stamp: str,
    settled_events: list[str],
) -> tuple[set[str], list[dict[str, str]]]:
    confirmed_keys: set[str] = set()
    failures: list[dict[str, str]] = []
    if not pending_events:
        return confirmed_keys, failures
    try:
        from components.life.scripts import lived_memory_sink as _mem_sink
    except Exception as exc:
        for ev in pending_events:
            ep_key = str(ev.get("episode_key") or "").strip()
            if ep_key:
                failures.append({"episode_key": ep_key, "reason": f"IMPORT_ERROR:{type(exc).__name__}"})
        return confirmed_keys, failures

    for ev in pending_events:
        ep_key = str(ev.get("episode_key") or "").strip()
        if not ep_key:
            continue
        try:
            m_res = _mem_sink.record_lived_episode_to_canonical_memory(
                resolved_root,
                ev,
                now_iso=now_stamp,
            )
        except Exception as exc:
            failures.append({"episode_key": ep_key, "reason": f"EXCEPTION:{type(exc).__name__}"})
            continue
        if isinstance(m_res, Mapping) and (m_res.get("recorded") or m_res.get("deduped")):
            mid = str(m_res.get("memory_id") or ep_key)
            settled_events.append(f"memory:{mid}")
            confirmed_keys.add(ep_key)
        elif isinstance(m_res, Mapping) and m_res.get("blocked") and str(m_res.get("reason") or "") == "FORGET_BARRIER_BLOCKED":
            settled_events.append(f"memory_blocked:{ep_key}")
            confirmed_keys.add(ep_key)
        elif isinstance(m_res, Mapping) and str(m_res.get("reason") or "") == "EPISODE_KEY_REQUIRED":
            confirmed_keys.add(ep_key)
        else:
            reason = str(m_res.get("reason") or "MEMORY_WRITE_NOT_RECORDED") if isinstance(m_res, Mapping) else "INVALID_SINK_RESULT"
            failures.append({"episode_key": ep_key, "reason": reason})
    return confirmed_keys, failures


def tick_daily_living_routine(
    day_root: Path | str,
    now_iso: Optional[str],
    *,
    release_autonomy: bool = True,
    host_gap_detected: bool = False,
) -> Optional[dict[str, Any]]:
    """Advance the heartbeat only when the day/slot changed; ``None`` means 0 writes, ``llm_calls == 0``."""

    if not check_daily_living_tick_needed_zero_write(day_root, now_iso):
        return None

    now_dt = _parse_now(now_iso)
    state_path = daily_living_state_path(day_root)
    resolved_root = state_path.parent.parent
    _assert_safe_state_path(day_root, state_path)

    with _tx.state_file_lock(state_path):
        _assert_safe_state_path(day_root, state_path)
        existing = _read_json_readonly(state_path)
        if existing is None:
            return None
        state = _normalize_state(existing, now_dt)
        _maybe_rollover_journal(state, now_dt)
        prev_marker = (
            dict(state.get("last_tick_marker"))
            if isinstance(state.get("last_tick_marker"), Mapping)
            else None
        )
        projection = _project(
            state,
            now_dt,
            state_exists=True,
            day_root=resolved_root,
            _include_world_extensions=False,
        )
        local_date = projection["local_date"]
        active = projection["current_activity"]

        interrupted = bool(host_gap_detected) or _interrupted_slot(prev_marker, now_dt)
        if prev_marker is not None and interrupted:
            prev_marker["interrupted"] = True

        pending_before = list(state.get("pending_memory_events") or [])
        same_slot = prev_marker is not None and _same_observed_slot(prev_marker, projection)
        attendance_written = False
        slot_transitioned = False

        if same_slot:
            assert prev_marker is not None
            ticked_dt = _parse_iso_strict(prev_marker.get("ticked_at"))
            needs_attendance_refresh = (
                ticked_dt is None
                or (now_dt - ticked_dt).total_seconds() >= _dwell.HOST_GAP_MIN_SECONDS // 2
                or (interrupted and not bool(state.get("last_tick_marker", {}).get("interrupted")))
            )
            if not pending_before:
                # A mid-slot resume can refresh attendance, but cannot complete the lost interval.
                prev_marker["ticked_at"] = now_dt.replace(microsecond=0).isoformat()
                prev_marker["interrupted"] = interrupted
                state["last_tick_marker"] = prev_marker
                _tx.atomic_write_json(state_path, state)
                return None
            if needs_attendance_refresh:
                prev_marker["ticked_at"] = now_dt.replace(microsecond=0).isoformat()
                prev_marker["interrupted"] = interrupted
                state["last_tick_marker"] = prev_marker
                _tx.atomic_write_json(state_path, state)
                attendance_written = True
            settle_res: dict[str, Any] = {
                "settled_events": [],
                "should_release_autonomy": False,
                "memory_events": [],
            }
            pending_to_deliver = pending_before
            rhythm_snapshot = dict(state.get("sleep_rhythm") or DEFAULT_SLEEP_RHYTHM)
            latest_revision = _safe_int(state.get("revision"), 0)
        else:
            slot_transitioned = True
            settle_res = settle_slot_transition_effects(
                resolved_root,
                state,
                prev_marker,
                projection,
                now_dt,
            )

            projection["daily_journal"] = _build_daily_journal(state, now_dt)
            _sync_counters_from_projection(state, now_dt, projection)
            _record_journal_history(state, projection, now_dt)

            override = state.get("active_override")
            if isinstance(override, Mapping):
                end_dt = _parse_iso_strict(override.get("ends_at"))
                if end_dt is None or end_dt <= now_dt:
                    state["active_override"] = None

            is_midnight_cont = _is_midnight_continuation_slot(prev_marker, active, local_date)
            marker_doc: dict[str, Any] = {
                "local_date": local_date,
                "kind": active["kind"],
                "primitive": active["primitive"],
                "started_hm": active["started_hm"],
                "title_cn": str(active.get("title_cn") or active.get("label_cn") or "")[:36],
                "away_from_home": bool(active.get("away_from_home")),
                "quiet_sleep": bool(active.get("quiet_sleep")),
                "ticked_at": now_dt.replace(microsecond=0).isoformat(),
                "ends_at": (now_dt + timedelta(minutes=active["remaining_minutes"])).isoformat(timespec="minutes"),
            }
            if is_midnight_cont and interrupted:
                marker_doc["interrupted"] = True
                if isinstance(prev_marker, Mapping):
                    origin_hm = str(
                        prev_marker.get("origin_started_hm") or prev_marker.get("started_hm") or ""
                    ).strip()[:8]
                    if origin_hm:
                        marker_doc["origin_started_hm"] = origin_hm
                    marker_doc["interrupted_at"] = str(
                        prev_marker.get("interrupted_at") or now_dt.replace(microsecond=0).isoformat()
                    )[:40]
            if active.get("obligation_id"):
                marker_doc["obligation_id"] = str(active["obligation_id"])[:48]
            if _safe_int(active.get("pay_cents"), 0) > 0:
                marker_doc["pay_cents"] = _safe_int(active.get("pay_cents"), 0)
            if active.get("job_kind"):
                marker_doc["job_kind"] = str(active["job_kind"])[:48]
            if isinstance(active.get("effect"), Mapping):
                marker_doc["effect"] = copy.deepcopy(dict(active["effect"]))

            pending_to_deliver = _merge_pending_memory_events(
                state,
                list(settle_res.get("memory_events") or []),
            )
            state["last_tick_marker"] = marker_doc
            state["revision"] = _safe_int(state.get("revision"), 0) + 1
            state["updated_at"] = now_dt.replace(microsecond=0).isoformat()
            _tx.atomic_write_json(state_path, state)
            latest_revision = state["revision"]
            rhythm_snapshot = dict(state.get("sleep_rhythm") or DEFAULT_SLEEP_RHYTHM)

    if slot_transitioned:
        # 0-LLM sleep-onset & wake-onset cross-module transitions
        _settle_sleep_wake_transitions(
            resolved_root,
            prev_prim=(str(active.get("primitive") or "") if interrupted
                       else str((prev_marker or {}).get("primitive") or "")),
            cur_prim=str(active.get("primitive") or ""),
            active=active,
            local_date=local_date,
            rhythm=rhythm_snapshot,
            now_dt=now_dt,
            settled_events=settle_res["settled_events"],
        )

        # Beat-1/Morning deterministic WorldDirector daily sheet refresh (llm_calls == 0).
        wd_plan_res = plan_morning_world_director_zero_llm(
            resolved_root,
            now_iso=now_dt.replace(microsecond=0).isoformat(),
        )
        if isinstance(wd_plan_res, Mapping) and wd_plan_res.get("ok"):
            settle_res["settled_events"].append("world_director:planned")

        if release_autonomy and settle_res.get("should_release_autonomy"):
            try:
                from components.phone import autonomy_rhythm_view as _aut_view
                _aut_view.tick_autonomy_rhythm_readiness(
                    resolved_root,
                    now_iso=now_dt.replace(microsecond=0).isoformat(),
                )
                settle_res["settled_events"].append("autonomy:released")
            except Exception:
                pass

    now_stamp = now_dt.replace(microsecond=0).isoformat()
    confirmed_keys, memory_failures = _deliver_pending_memory_events(
        resolved_root,
        pending_to_deliver,
        now_stamp=now_stamp,
        settled_events=settle_res["settled_events"],
    )
    outbox_updated = False
    remaining_pending_count = len(pending_to_deliver) - len(confirmed_keys)
    if confirmed_keys:
        with _tx.state_file_lock(state_path):
            latest_doc = _read_json_readonly(state_path)
            if isinstance(latest_doc, Mapping):
                latest_state = _normalize_state(latest_doc, now_dt)
                latest_state["pending_memory_events"] = [
                    ev
                    for ev in (latest_state.get("pending_memory_events") or [])
                    if isinstance(ev, Mapping) and str(ev.get("episode_key") or "").strip() not in confirmed_keys
                ]
                latest_state["revision"] = _safe_int(latest_state.get("revision"), 0) + 1
                latest_state["updated_at"] = now_stamp
                _tx.atomic_write_json(state_path, latest_state)
                latest_revision = latest_state["revision"]
                remaining_pending_count = len(latest_state["pending_memory_events"])
                outbox_updated = True

    disk_written = slot_transitioned or attendance_written or outbox_updated
    out_res: dict[str, Any] = {
        "schema": SCHEMA,
        "local_date": local_date,
        "primitive": active["primitive"],
        "kind": active["kind"],
        "started_hm": active["started_hm"],
        "label_cn": active["label_cn"],
        "settled_events": list(settle_res.get("settled_events") or []),
        "pending_memory_count": max(0, int(remaining_pending_count)),
        "memory_delivery_ok": len(memory_failures) == 0,
        "updated": slot_transitioned or outbox_updated,
        "disk_written": disk_written,
        "revision": latest_revision,
        "llm_calls": 0,
    }
    if memory_failures:
        out_res["memory_delivery_failures"] = memory_failures
    return out_res


def maybe_auto_plan_today_with_llm(
    day_root: Path | str,
    now_iso: Optional[str],
    *,
    llm_proposal_fn: Optional[Callable[[dict[str, Any]], dict[str, Any]]] = None,
    env: Optional[Mapping[str, str]] = None,
) -> Optional[dict[str, Any]]:
    """Zero-write fast-path check; runs daily LLM planning once per day ONLY when explicitly enabled."""

    state_path = daily_living_state_path(day_root)
    if not _is_regular_file(state_path):
        return None
    doc = _read_json_readonly(state_path)
    if doc is None:
        return None
    now_dt = _parse_now(now_iso)
    state = _normalize_state(doc, now_dt)
    ctl = state["llm_control"]
    if not ctl.get("enabled") or not ctl.get("auto_daily_plan"):
        return None

    local_date = now_dt.date().isoformat()
    if str(ctl.get("last_plan_date") or "") == local_date:
        return None
    calls_today = _safe_int(ctl.get("calls_today"), 0) if str(ctl.get("calls_date") or "") == local_date else 0
    if calls_today >= _llm_planner.MAX_LLM_DAILY_LIVING_CALLS_PER_DAY:
        return None
    last_dt = _parse_iso_strict(ctl.get("last_call_at"))
    if last_dt is not None:
        cd_sec = _safe_int(ctl.get("cooldown_minutes"), _llm_planner.DEFAULT_LLM_COOLDOWN_MINUTES) * 60
        if 0 <= (now_dt - last_dt).total_seconds() < cd_sec:
            return None

    if llm_proposal_fn is None and not _llm_planner.get_llm_config_status_zero_write(env).get("configured"):
        return None

    resolved_root = state_path.parent.parent
    safe_ctx = _build_safe_llm_context(state, now_dt, resolved_root)
    res = _llm_planner.plan_today_with_llm(
        resolved_root, safe_ctx, now_iso=now_dt.replace(microsecond=0).isoformat(), llm_proposal_fn=llm_proposal_fn, env=env
    )

    with _tx.state_file_lock(state_path):
        existing = _read_json_readonly(state_path)
        if existing is None:
            return None
        cur_state = _normalize_state(existing, now_dt)
        _maybe_rollover_journal(cur_state, now_dt)
        receipt_body = _commit_llm_plan_result(cur_state, action="llm_plan_today", res=res, now_dt=now_dt, resolved_root=resolved_root)
        cur_proj = _project(cur_state, now_dt, state_exists=True, day_root=resolved_root)
        _record_journal_history(cur_state, cur_proj, now_dt)
        cur_state["revision"] = _safe_int(cur_state.get("revision"), 0) + 1
        cur_state["updated_at"] = now_dt.replace(microsecond=0).isoformat()
        _tx.atomic_write_json(state_path, cur_state)

    return receipt_body


def maybe_replan_on_shock_with_llm(
    day_root: Path | str,
    now_iso: Optional[str],
    *,
    shock_kind: str,
    shock_detail_cn: str = "",
    llm_proposal_fn: Optional[Callable[[dict[str, Any]], dict[str, Any]]] = None,
    env: Optional[Mapping[str, str]] = None,
) -> Optional[dict[str, Any]]:
    """Zero-write fast-path; trigger a bounded LLM replan ONLY when an actionable shock occurs."""

    state_path = daily_living_state_path(day_root)
    if not _is_regular_file(state_path):
        return None
    doc = _read_json_readonly(state_path)
    if doc is None:
        return None
    now_dt = _parse_now(now_iso)
    state = _normalize_state(doc, now_dt)
    ctl = state["llm_control"]
    if not ctl.get("enabled") or not ctl.get("auto_daily_plan"):
        return None

    local_date = now_dt.date().isoformat()
    calls_today = _safe_int(ctl.get("calls_today"), 0) if str(ctl.get("calls_date") or "") == local_date else 0
    if calls_today >= _llm_planner.MAX_LLM_DAILY_LIVING_CALLS_PER_DAY:
        return None
    last_dt = _parse_iso_strict(ctl.get("last_call_at"))
    if last_dt is not None:
        cd_sec = _safe_int(ctl.get("cooldown_minutes"), _llm_planner.DEFAULT_LLM_COOLDOWN_MINUTES) * 60
        if 0 <= (now_dt - last_dt).total_seconds() < cd_sec:
            return None

    if llm_proposal_fn is None and not _llm_planner.get_llm_config_status_zero_write(env).get("configured"):
        return None

    resolved_root = state_path.parent.parent
    proj = _project(state, now_dt, state_exists=True, day_root=resolved_root)
    cur = proj.get("current_activity") if isinstance(proj.get("current_activity"), Mapping) else {}
    cur_prim = str(cur.get("primitive") or "")
    cur_kind = str(cur.get("kind") or "")
    nxt = proj.get("next_activity") if isinstance(proj.get("next_activity"), Mapping) else {}
    nxt_prim = str(nxt.get("primitive") or "")
    nxt_kind = str(nxt.get("kind") or "")
    nxt_mins = _safe_int(nxt.get("minutes_until"), 9999)

    sk = str(shock_kind or "").strip().lower()
    actionable = False
    if sk == "weather_rain":
        # Never disturb verified away shifts (`engaged_away`); only react to casual outings now or within 90m.
        if cur_prim != "engaged_away":
            cur_casual = cur_prim == "casual_away" or cur_kind == "errand_outing"
            nxt_casual = (nxt_prim == "casual_away" or nxt_kind == "errand_outing") and 0 <= nxt_mins <= 90
            actionable = cur_casual or nxt_casual
    elif sk == "acute_illness":
        if cur_prim not in ("sleeping", "napping"):
            ill_phase, _ill_flag = _read_illness_phase_zero_write(resolved_root)
            if ill_phase in _ILLNESS_SHOCK_PHASES:
                actionable = True
    elif sk == "partner_treat":
        if cur_prim == "free_home" and _safe_int((proj.get("vitals") or {}).get("treats_today"), 0) > 0:
            actionable = True

    if not actionable:
        return None

    safe_ctx = _build_safe_llm_context(state, now_dt, resolved_root)
    if shock_detail_cn:
        traces = list(safe_ctx.get("recent_settled_traces") or [])
        traces.append(_strip_so(str(shock_detail_cn))[:36])
        safe_ctx["recent_settled_traces"] = traces[-4:]
    res = _llm_planner.replan_moment_with_llm(
        resolved_root,
        safe_ctx,
        now_iso=now_dt.replace(microsecond=0).isoformat(),
        llm_proposal_fn=llm_proposal_fn,
        env=env,
    )

    with _tx.state_file_lock(state_path):
        existing = _read_json_readonly(state_path)
        if existing is None:
            return None
        cur_state = _normalize_state(existing, now_dt)
        _maybe_rollover_journal(cur_state, now_dt)
        receipt_body = _commit_llm_plan_result(cur_state, action="llm_replan_now", res=res, now_dt=now_dt, resolved_root=resolved_root)
        cur_proj = _project(cur_state, now_dt, state_exists=True, day_root=resolved_root)
        _record_journal_history(cur_state, cur_proj, now_dt)
        cur_state["revision"] = _safe_int(cur_state.get("revision"), 0) + 1
        cur_state["updated_at"] = now_dt.replace(microsecond=0).isoformat()
        _tx.atomic_write_json(state_path, cur_state)

    if isinstance(receipt_body, dict):
        receipt_body["shock_kind"] = sk
    return receipt_body


__all__ = [
    "ALL_ALLOWED_ACTIONS",
    "ALLOWED_ROOM_ZONES",
    "BLOCK_PRIMITIVES",
    "DEFAULT_SLEEP_RHYTHM",
    "DEFAULT_WEEKLY_SCHEDULE",
    "DEFAULT_WEEKLY_TIMETABLE",
    "DailyLivingError",
    "MAX_BLOCKS_PER_DAY",
    "MAX_COURSES_PER_DAY",
    "PARTNER_ALLOWED_ACTIONS",
    "PRIMITIVES",
    "SCHEMA",
    "STATE_REL_PATH",
    "SUBJECT_ONLY_ACTIONS",
    "apply_daily_living_action",
    "check_daily_living_tick_needed_zero_write",
    "daily_living_state_path",
    "maybe_auto_plan_today_with_llm",
    "maybe_replan_on_shock_with_llm",
    "plan_morning_world_director_zero_llm",
    "read_active_prop_affordances_zero_write",
    "read_daily_gig_board_zero_write",
    "read_daily_living_projection",
    "settle_slot_transition_effects",
    "tick_daily_living_routine",
]
