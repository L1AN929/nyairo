#!/usr/bin/env python3
"""v0.4 Ch.44 isolated try-living sandbox, builder provenance and lived-safe merge.

Three deterministic, zero-network, zero-LLM (``llm_calls == 0``) tools for the
world editor's loopback server:

* :func:`run_isolated_trial_hour` -- run one honest 1-hour "try living" hour
  against an *isolated* ``tempfile.TemporaryDirectory``.  It writes a minimal
  sandbox (the validated v3 package, neighbourhood weather, micro-zone window)
  then drives the shipped ``v08_universal_matter`` / ``v08_microzone_ecology``
  physics.  Nothing under the real lived instance directory is read or touched.
* :func:`explain_matter_provenance_for_builder` -- the builder (admin) view of
  an object's real physical provenance, kept strictly separate from the small
  physical surface the character naturally perceives.
* :func:`merge_package_preserving_lived_matter` -- non-destructive diff merge of
  a newly authored editor package over a lived instance, refusing to delete a
  room/zone/object that still holds lived matter.

Standard library plus existing repo modules only.  Reads are zero-write; the
only write in this module is an explicit ``dry_run=False`` merge write.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
from collections.abc import Mapping
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

from model import WorldError, validate_package

# The matter/ecology modules live in ``components/world/scripts``; make the repo
# root importable no matter which working directory launched the editor.
_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

LOCAL_TZ = timezone(timedelta(hours=8))
TRIAL_DAY = datetime(2026, 11, 16, tzinfo=LOCAL_TZ)

WEATHER_CHOICES: tuple[str, ...] = ("clear", "drizzle", "rain")
WINDOW_STATES: tuple[str, ...] = ("closed", "ajar", "open")
SEASON_CHOICES: tuple[str, ...] = ("spring", "summer", "autumn", "winter")

_WEATHER_CN = {"clear": "晴天", "drizzle": "下着小雨", "rain": "在下雨"}
_SEASON_CN = {"spring": "春天", "summer": "夏天", "autumn": "秋天", "winter": "冬天"}
_WINDOW_CN = {"closed": "关着", "ajar": "半开着", "open": "敞开着"}
_LIGHT_CN = {
    "comfortable": "光线舒适",
    "glare": "光线有些刺眼",
    "dim": "光线偏暗",
    "soft_lamp": "台灯打出柔和的光",
}
_DRAFT_CN = {
    "calm": "空气很安静",
    "breeze": "有一点微风",
    "chilly_draft": "有股凉风",
    "rain_splash": "有雨点潲进来",
}
_MOISTURE_CN = {"dry": "干爽", "damp": "有点发潮", "wet": "已经湿了"}
_LEGIBILITY_CN = {"clear": "字迹清楚", "smudged": "字迹晕开了"}

_COMPARISON_SCOPE_CN = (
    "两份方案使用相同天气、窗态、季节和时刻，各自在临时副本中推进一小时。"
    "本次比较实际发现的物件、可放东西的位置及其物质属性，还有试住纸片和局部环境结果；"
    "声明用途另按界面所列固定顺序有界试用，未覆盖项单独列出；"
    "画布坐标、配色和装饰布局不直接改变这套规则的光线与气流。"
    "没有测到差异不代表所有生活体验相同，也不代表角色已自主生活一小时。"
)


# ---------------------------------------------------------------------------
# Lazy repo-module access
# ---------------------------------------------------------------------------


def _matter() -> Any:
    from components.world.scripts import v08_universal_matter

    return v08_universal_matter


def _microzone() -> Any:
    from components.world.scripts import v08_microzone_ecology

    return v08_microzone_ecology


def _read_json_zero_write(path: Path) -> Optional[dict[str, Any]]:
    """Parse an existing JSON file without creating or touching anything."""

    try:
        if not path.is_file() or path.is_symlink():
            return None
        parsed = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return None
    return dict(parsed) if isinstance(parsed, Mapping) else None


def _as_world_error(exc: Exception) -> WorldError:
    """Map a v08 domain refusal to the editor's WorldError contract."""

    code = str(getattr(exc, "reason_code", "") or "MATTER_REFUSED")
    status = int(getattr(exc, "status_code", 0) or 422)
    return WorldError(str(exc), code, status)


# ---------------------------------------------------------------------------
# Input normalisation
# ---------------------------------------------------------------------------


def _norm_weather(value: Any) -> str:
    if value is None:
        return "clear"
    if not isinstance(value, str) or value.strip() not in WEATHER_CHOICES:
        raise WorldError(
            "试住天气需要是 clear、drizzle 或 rain。", "INVALID_WEATHER", 422
        )
    return value.strip()


def _norm_window(value: Any) -> str:
    if value is None:
        return "closed"
    if not isinstance(value, str) or value.strip() not in WINDOW_STATES:
        raise WorldError(
            "窗户状态需要是 closed、ajar 或 open。", "INVALID_WINDOW_STATE", 422
        )
    return value.strip()


def _norm_season(value: Any) -> str:
    if value is None:
        return "autumn"
    if not isinstance(value, str) or value.strip() not in SEASON_CHOICES:
        raise WorldError(
            "试住季节需要是 spring、summer、autumn 或 winter。", "INVALID_SEASON", 422
        )
    return value.strip()


def _norm_hour(value: Any) -> int:
    if value is None:
        return 14
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 23:
        raise WorldError("试住时刻需要是 0–23 的整数。", "INVALID_HOUR", 422)
    return int(value)


def _norm_note(value: Any) -> str:
    if value is None:
        return "窗边晾着一张刚抄完的卡片"
    if not isinstance(value, str) or not value.strip():
        raise WorldError("试住卡片文字需要是非空文字。", "INVALID_NOTE", 422)
    return value.strip()[:120]


# ---------------------------------------------------------------------------
# Isolated sandbox
# ---------------------------------------------------------------------------


def _seed_sandbox(
    root: Path,
    package: Mapping[str, Any],
    *,
    weather: str,
    window_state: str,
    season: str,
    matter: Any,
) -> None:
    """Write the minimal isolated sandbox; never touches any real instance."""

    package_dir = root / "world-package"
    package_dir.mkdir(parents=True, exist_ok=True)
    (package_dir / "editor_package.json").write_text(
        json.dumps(package, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    world_dir = root / "world"
    world_dir.mkdir(parents=True, exist_ok=True)
    (world_dir / "v04_neighborhood_state.json").write_text(
        json.dumps(
            {"environment": {"weather": weather, "airflow": "medium", "season": season}},
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    (world_dir / "v08_microzone_state.json").write_text(
        json.dumps({"window_state": window_state}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    # A clean sandbox space: default zones, no matter, and a slightly wider desk
    # so the trial card can rest there without evicting anyone's things.
    (world_dir / "v08_matter_space.json").write_text(
        json.dumps(
            {
                "schema_version": matter.SCHEMA_VERSION,
                "revision": 0,
                "zones": {
                    "home_desk": {
                        "zone_id": "home_desk",
                        "label_cn": "书桌台面",
                        "ambient_zone": "room",
                        "water_source": False,
                        "capacity_slots": 8,
                        "visibility": "shared",
                        "surface_cleanliness": "clean",
                    }
                },
                "matter_objects": {},
                "recent_acts": [],
                "operations": {},
                "discards": [],
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )


def _pick_trial_zone(view: Mapping[str, Any]) -> str:
    """Prefer the desk we know; fall back to an authored desk-like zone."""

    zones = [z for z in (view.get("zones") or []) if isinstance(z, Mapping)]
    zone_ids = {str(z.get("zone_id") or "") for z in zones}
    if "home_desk" in zone_ids:
        return "home_desk"
    for zone in zones:
        zone_id = str(zone.get("zone_id") or "")
        label = str(zone.get("label_cn") or "")
        if not zone_id:
            continue
        if "桌" in label or "desk" in zone_id.lower() or "table" in zone_id.lower():
            return zone_id
    return sorted(zone_ids - {""})[0] if len(zone_ids) > 1 else "home_desk"


def _zone_label(view: Mapping[str, Any], zone_id: str) -> str:
    for zone in view.get("zones") or []:
        if isinstance(zone, Mapping) and str(zone.get("zone_id") or "") == zone_id:
            return str(zone.get("label_cn") or zone_id)
    return zone_id


def _spot_observation(spot: Mapping[str, Any]) -> str:
    light = _LIGHT_CN.get(str(spot.get("light_quality") or ""), "光线平常")
    draft = _DRAFT_CN.get(str(spot.get("draft_state") or ""), "空气安静")
    return f"{light}，{draft}"


def _normalize_trial_use_plan(plan):
    if plan is None:
        return None
    if not isinstance(plan, list) or not 1 <= len(plan) <= 12:
        raise WorldError("试用安排需要1至12步。")
    clean, previous = [], 0
    for row in plan:
        if not isinstance(row, Mapping) or set(row) - {"object_id", "capability_id", "at_minute", "mode", "page", "portions"}:
            raise WorldError("试用步骤包含不支持的字段。")
        minute = row.get("at_minute")
        if isinstance(minute, bool) or not isinstance(minute, int) or not previous <= minute <= 59:
            raise WorldError("试用分钟必须为0至59的整数，并按先后顺序排列。")
        previous = minute
        for key in ("object_id", "capability_id"):
            if not isinstance(row.get(key), str) or not 1 <= len(row[key]) <= 64:
                raise WorldError("请选择试用物件和用途。")
        if sum(k in row for k in ("mode", "page", "portions")) != 1:
            raise WorldError("每一步只填写一种用途的模式、页码或份数。")
        if "mode" in row and (not isinstance(row["mode"], str) or not 1 <= len(row["mode"]) <= 40):
            raise WorldError("请选择有效的设备模式。")
        for key, limit in (("page", 48), ("portions", 12)):
            if key in row and (isinstance(row[key], bool) or not isinstance(row[key], int) or not 1 <= row[key] <= limit):
                raise WorldError("试用页码或份数超出支持范围。")
        clean.append(dict(row))
    return clean


def _probe_declared_uses(root, package, matter, now_text, use_plan=None):
    """Bounded scripted smoke in the same temporary world, never user state."""
    visible = {str(o.get("object_id")) for o in matter.read_matter_space_view(root, now_iso=now_text).get("objects", [])}
    declared = [(obj, cap) for obj in package.get("objects", [])
                for cap in (obj.get("use_profile") or {}).get("capabilities", [])]
    # Enable the selected device modes before attempting dependent reading.
    declared.sort(key=lambda pair: (0 if pair[1]["kind"] == "device" else 1, pair[0]["id"], pair[1]["capability_id"]))
    scheduled = []
    if use_plan is not None:
        for planned in use_plan:
            obj = next((o for o in package["objects"] if o["id"] == planned["object_id"]), {"id": planned["object_id"], "name": "原安排的物件（此方案已移除）"})
            cap = next((c for c in (obj.get("use_profile") or {}).get("capabilities", []) if c["capability_id"] == planned["capability_id"]), {"capability_id": planned["capability_id"], "kind": "missing", "label_cn": "原安排的用途"})
            scheduled.append((obj, cap, planned))
    else:
        scheduled = [(obj, cap, None) for obj, cap in declared]
    rows, skipped = [], []
    for obj, cap, planned in scheduled:
        row = {"probe_id": "plan:" + str(len(rows)) if planned is not None else obj["id"] + ":" + cap["capability_id"], "object_id": obj["id"], "capability_id": cap["capability_id"],
               "label_cn": obj["name"] + " · " + (cap.get("label_cn") or {"device":"切换模式","readable":"阅读","consume":"取用"}[cap["kind"]])}
        if planned is None and (obj["id"] not in visible or len(rows) >= 12):
            row["skip_reason_cn"] = "不在试住起点可见范围" if obj["id"] not in visible else "达到本次12步试用上限"
            skipped.append(row); continue
        step = {"op": "USE_OBJECT", "object_id": obj["id"], "capability_id": cap["capability_id"]}
        action_time = now_text
        if planned is not None:
            row["at_minute"] = planned["at_minute"]
            step.update({k: planned[k] for k in ("mode", "page", "portions") if k in planned})
            action_time = (datetime.fromisoformat(now_text) + timedelta(minutes=planned["at_minute"])).isoformat()
            matter.settle_matter_physics(root, now_iso=action_time)
        elif cap["kind"] == "device": step["mode"] = cap["modes"][-1]
        elif cap["kind"] == "readable": step["page"] = 1
        try:
            receipt = matter.compose_open_act(root, {"intent_cn": "隔离检查这项声明用途", "steps": [step],
                                                    "operation_key": "trial-use-" + str(len(rows))}, now_iso=action_time)
            effect = receipt["step_results"][0]
            row["outcome_cn"] = "已执行"
            for key in ("current_mode", "resource_left", "resource_cost_applied", "current_page", "page_content_cn", "portions_left"):
                if key in effect: row[key] = effect[key]
        except matter.V08MatterError as exc:
            row["outcome_cn"] = "条件未满足"
            row["reason_code"] = exc.reason_code
            row["reason_cn"] = {
                "RESOURCE_EXHAUSTED":"剩余资源不足", "INSUFFICIENT_RESOURCE":"剩余资源不足",
                "REQUIRED_MODE_NOT_ACTIVE":"尚未切到要求的模式", "READING_LIGHT_INSUFFICIENT":"当前光线不足",
                "COOLDOWN_ACTIVE":"还在冷却等待中", "FORBIDDEN_ACTOR_SIDE":"未允许 TA 使用这项用途",
                "NO_READABLE_CONTENT":"没有实际可读正文", "OBJECT_NOT_AT_EXPECTED_SPOT":"物品不在预期位置",
                "USE_CONDITION_UNMET":"当前设备模式不符合使用条件", "READING_GLARE":"当前光线刺眼，不适合阅读",
                "READING_LIGHT_UNAVAILABLE":"当前光线不足或不可确认",
            }.get(exc.reason_code, "当前状态不允许执行；请核对声明条件、资源和实际正文")
        rows.append(row)
    return {"rows": rows, "skipped": skipped, "configured_count": len(scheduled),
            "scope_note_cn": ("按你安排的分钟和顺序尝试用途，等待时结算原物理规则；两份方案使用相同安排，拒绝后继续下一步。" if use_plan is not None else "固定试用：在起点可见物件中，先把设备切到最后一个声明模式，再读第一页或取用一份；最多12步。") + "结果是这组操作的实际后果，不代表自主选择、内容理解或穷举了所有模式。"}


def _attach_use_end_states(use_trials, view):
    """Read the already settled owner projection; never replay a use to check it."""
    objects = {o["object_id"]: o for o in view.get("objects", [])}
    for row in use_trials["rows"]:
        obj = objects.get(row["object_id"])
        if obj is None:
            row["end_state_cn"] = "结束时不可见或已不可用"
            continue
        cid = row["capability_id"]
        state = (obj.get("use_state") or {}).get("by_capability", {}).get(cid)
        cap = next((c for c in (obj.get("use_profile") or {}).get("capabilities", []) if c["capability_id"] == cid), None)
        if not isinstance(state, Mapping) or cap is None:
            row["end_state_cn"] = "结束时未取得这项用途的状态"
            continue
        row["end_state_cn"] = "已读取结束状态"
        for key in ("current_mode", "resource_left", "current_page", "cooldown_active"):
            if key in state:
                row["end_" + key] = state[key]
        if "portions_left" in obj:
            row["end_portions_left"] = obj["portions_left"]
        if "timer_status" in state:
            row["end_timer_cn"] = ({"running": "仍在计时", "due": "到时待结算", "unknown": "起始时间不可确认"}
                                    .get(state["timer_status"], "已按定时切换" if state.get("last_auto_transition_at") else "未运行定时"))
        if isinstance(cap.get("availability"), Mapping):
            row["end_condition_cn"] = "模式前提满足" if cap["availability"].get("available") is True else "模式前提未满足"


def _run_trial_once(
    package: Mapping[str, Any],
    *,
    weather: str,
    window_state: str,
    season: str,
    hour: int,
    seed_note_cn: str,
    use_plan=None,
) -> dict[str, Any]:
    matter = _matter()
    micro = _microzone()

    start_dt = TRIAL_DAY.replace(hour=hour)
    end_dt = start_dt + timedelta(hours=1)
    start_text = start_dt.isoformat()
    end_text = end_dt.isoformat()

    with tempfile.TemporaryDirectory(prefix="v08_ch44_trial_") as tmp:
        root = Path(tmp)
        _seed_sandbox(
            root,
            package,
            weather=weather,
            window_state=window_state,
            season=season,
            matter=matter,
        )

        initial_view = matter.read_matter_space_view(root, now_iso=start_text)
        zone_id = _pick_trial_zone(initial_view)

        try:
            receipt = matter.compose_open_act(
                root,
                {
                    "intent_cn": "把一张刚抄完的卡片先放在桌上",
                    "steps": [
                        {
                            "op": "INTRODUCE_ITEM",
                            "label_cn": "试住纸片",
                            "item_kind": "paper",
                            "target_parent_id": zone_id,
                            "paper_like": True,
                            "inscribed_text_cn": seed_note_cn,
                        }
                    ],
                    "operation_key": f"ch44-trial-{weather}-{window_state}-{hour:02d}",
                },
                now_iso=start_text,
            )
            card_id = str(receipt["step_results"][0]["object_id"])
        except Exception as exc:  # noqa: BLE001 - map a named domain refusal
            if getattr(exc, "reason_code", None):
                raise _as_world_error(exc) from exc
            raise

        use_trials = _probe_declared_uses(root, package, matter, start_text, use_plan)
        settle_counts = matter.settle_matter_physics(root, now_iso=end_text)
        view = matter.read_matter_space_view(root, now_iso=end_text)
        _attach_use_end_states(use_trials, view)
        conditions = micro.resolve_local_conditions_zero_write(root, now_iso=end_text)

    objects = [o for o in (view.get("objects") or []) if isinstance(o, Mapping)]
    zones = [z for z in (view.get("zones") or []) if isinstance(z, Mapping)]
    note_row = next((o for o in objects if str(o.get("object_id") or "") == card_id), {})
    moisture = str(note_row.get("moisture") or "dry")
    legibility = note_row.get("note_legibility") or "clear"

    raw_hint = conditions.get("seasonal_hint_cn")
    seasonal_hint_cn = (
        str(raw_hint).strip()
        if isinstance(raw_hint, str) and raw_hint.strip()
        else None
    )
    season_note_cn = seasonal_hint_cn or (
        f"眼下是{_SEASON_CN[season]}，屋里屋外都按这个季节的温度和风来算"
    )

    spots = {
        str(s.get("spot_id") or ""): s
        for s in (conditions.get("spots") or [])
        if isinstance(s, Mapping)
    }
    window_spot = spots.get("window_side") or {}
    room_spot = spots.get("desk_inner") or {}

    discovered_zones = [
        {
            "zone_id": str(z.get("zone_id") or ""),
            "label_cn": z.get("label_cn"),
            "capacity_slots": int(z.get("capacity_slots") or 0),
            "occupancy": int(z.get("occupancy") or 0),
            "ambient_zone": z.get("ambient_zone"),
            "water_source": z.get("water_source"),
            "surface_cleanliness": z.get("surface_cleanliness"),
        }
        for z in zones
    ]
    discovered_objects = [
        {
            "object_id": str(o.get("object_id") or ""),
            "label_cn": o.get("label_cn"),
            "item_kind": o.get("item_kind"),
            "material_units": int(o.get("material_units") or 1),
            "assembly_role": o.get("assembly_role") or "none",
            **{
                field: o[field]
                for field in (
                    "parent_id", "capacity_slots", "paper_like", "moisture",
                    "thermal", "freshness", "note_legibility", "portions_left",
                )
                if field in o
            },
        }
        for o in objects
    ]

    trial_steps_cn = [
        f"在{hour:02d}点，把一张写着「{seed_note_cn}」的纸片放到{_zone_label(view, zone_id)}上。",
        f"窗外{_WEATHER_CN[weather]}，窗户{_WINDOW_CN[window_state]}；窗边{_spot_observation(window_spot)}。{season_note_cn}。",
        f"过了一个小时，纸片摸起来{_MOISTURE_CN.get(moisture, moisture)}，{_LEGIBILITY_CN.get(legibility, legibility)}。",
        f"这次隔离试住里一共看到 {len(discovered_zones)} 处可放东西的台面和 {len(discovered_objects)} 件物件。",
        "全程都在临时沙箱里进行，真实的生活状态没有被改动。",
    ]

    return {
        "hour": hour,
        "weather": weather,
        "window_state": window_state,
        "season": season,
        "seasonal_hint_cn": seasonal_hint_cn,
        "trial_zone_id": zone_id,
        "trial_card_object_id": card_id,
        "paper_note_state": {
            "object_id": card_id,
            "moisture": moisture,
            "note_legibility": legibility,
        },
        "microzone_summary": {
            "hour": hour,
            "weather": weather,
            "window_state": window_state,
            "season": season,
            "seasonal_hint_cn": season_note_cn,
            "window_side": {
                "light_quality": window_spot.get("light_quality"),
                "draft_state": window_spot.get("draft_state"),
                "observation_cn": _spot_observation(window_spot),
            },
            "room_side": {
                "spot_id": "desk_inner",
                "light_quality": room_spot.get("light_quality"),
                "draft_state": room_spot.get("draft_state"),
                "observation_cn": _spot_observation(room_spot),
            },
        },
        "discovered_zones": discovered_zones,
        "discovered_objects": discovered_objects,
        "use_trials": use_trials,
        "settle_counts": dict(settle_counts),
        "trial_steps_cn": trial_steps_cn,
    }


def _entity_diff(
    before: list[dict[str, Any]],
    after: list[dict[str, Any]],
    *,
    id_field: str,
    fields: tuple[str, ...],
) -> dict[str, Any]:
    """Compare observed state by stable identity, not display text or list order."""

    old = {row[id_field]: row for row in before}
    new = {row[id_field]: row for row in after}
    changed = []
    for entity_id in sorted(old.keys() & new.keys()):
        changes = [
            {"field": field, "before": old[entity_id].get(field), "after": new[entity_id].get(field)}
            for field in fields
            if old[entity_id].get(field) != new[entity_id].get(field)
        ]
        if changes:
            changed.append({
                "id": entity_id,
                "label_cn": new[entity_id].get("label_cn") or entity_id,
                "changes": changes,
            })
    return {
        "added": [new[key] for key in sorted(new.keys() - old.keys())],
        "removed": [old[key] for key in sorted(old.keys() - new.keys())],
        "changed": changed,
    }


def _ab_diff(base: Mapping[str, Any], compare: Mapping[str, Any]) -> dict[str, Any]:
    base_light = (base["microzone_summary"]["window_side"] or {}).get("light_quality")
    compare_light = (compare["microzone_summary"]["window_side"] or {}).get("light_quality")
    base_draft = (base["microzone_summary"]["window_side"] or {}).get("draft_state")
    compare_draft = (compare["microzone_summary"]["window_side"] or {}).get("draft_state")
    light_changed = bool(base_light != compare_light or base_draft != compare_draft)

    zone_delta = len(compare["discovered_zones"]) - len(base["discovered_zones"])
    object_delta = len(compare["discovered_objects"]) - len(base["discovered_objects"])
    legibility_changed = base["paper_note_state"]["note_legibility"] != compare["paper_note_state"]["note_legibility"]
    moisture_changed = base["paper_note_state"]["moisture"] != compare["paper_note_state"]["moisture"]
    zones = _entity_diff(
        base["discovered_zones"], compare["discovered_zones"], id_field="zone_id",
        fields=("capacity_slots", "occupancy", "ambient_zone", "water_source", "surface_cleanliness"),
    )
    objects = _entity_diff(
        base["discovered_objects"], compare["discovered_objects"], id_field="object_id",
        fields=(
            "item_kind", "material_units", "assembly_role", "parent_id", "capacity_slots",
            "paper_like", "moisture", "thermal", "freshness", "note_legibility", "portions_left",
        ),
    )
    uses = _entity_diff(base.get("use_trials", {}).get("rows", []), compare.get("use_trials", {}).get("rows", []),
        id_field="probe_id", fields=("outcome_cn", "reason_cn", "current_mode", "resource_left", "resource_cost_applied", "current_page", "page_content_cn", "portions_left",
            "end_state_cn", "end_current_mode", "end_resource_left", "end_current_page", "end_portions_left", "end_cooldown_active", "end_timer_cn", "end_condition_cn"))
    has_changes = bool(
        light_changed or legibility_changed or moisture_changed
        or any(zones.values()) or any(objects.values()) or any(uses.values())
    )

    zone_word = "多" if zone_delta >= 0 else "少"
    object_word = "多" if object_delta >= 0 else "少"
    diff_summary_cn = (
        f"对比世界比原世界{zone_word}了 {abs(zone_delta)} 处台面、"
        f"{object_word}了 {abs(object_delta)} 件物件；"
        + ("窗边光线或风感不一样；" if light_changed else "窗边光线和风感一样；")
        + ("纸片字迹的清晰程度不同。" if legibility_changed else "纸片字迹的清晰程度相同。")
    )
    if zones["changed"] or objects["changed"]:
        diff_summary_cn += f"另有 {len(zones['changed'])} 处台面、{len(objects['changed'])} 件物件的可观察属性改变。"
    if not has_changes:
        diff_summary_cn = "本次试住范围内，两份方案没有可观察的结果差异。"
    elif any(uses.values()):
        diff_summary_cn += "声明用途的试用结果也有变化，详见两侧的实际执行与拒绝。"
    return {
        "light_changed": light_changed,
        "zone_count_delta": zone_delta,
        "object_count_delta": object_delta,
        "legibility_changed": legibility_changed,
        "moisture_changed": moisture_changed,
        "has_observable_changes": has_changes,
        "zones": zones,
        "objects": objects,
        "uses": uses,
        "diff_summary_cn": diff_summary_cn,
    }


def _build_three_line_trial_summary(
    validated: Mapping[str, Any],
    base: Mapping[str, Any],
) -> tuple[str, list[str]]:
    """Build deterministic 3-line plain-Chinese trial summary (Ch.105 §四)."""
    rooms = [r for r in (validated.get("rooms") or []) if isinstance(r, Mapping)]
    conns = [c for c in (validated.get("connections") or []) if isinstance(c, Mapping)]
    objs = [o for o in (validated.get("objects") or []) if isinstance(o, Mapping)]
    room_names = {str(r.get("id") or ""): str(r.get("name") or r.get("id") or "") for r in rooms}
    start_id = str((validated.get("initial") or {}).get("room_id") or (rooms[0].get("id") if rooms else ""))
    start_name = room_names.get(start_id, start_id or "起点")

    adj: dict[str, set[str]] = {rid: set() for rid in room_names}
    for conn in conns:
        a = str(conn.get("from") or "")
        b = str(conn.get("to") or "")
        if a in adj and b in adj:
            adj[a].add(b)
            adj[b].add(a)
    visited: set[str] = {start_id} if start_id in adj else set()
    queue = list(visited)
    while queue:
        cur = queue.pop(0)
        for nxt in sorted(adj.get(cur, ())):
            if nxt not in visited:
                visited.add(nxt)
                queue.append(nxt)
    unreachable = [room_names.get(rid, rid) for rid in room_names if rid not in visited]
    if not rooms or not unreachable:
        line1 = f"通路检查：从「{start_name}」出发可顺畅到达全部 {len(rooms)} 处地点，往返未见断路。"
    else:
        line1 = f"通路检查：「{'、'.join(unreachable)}」暂未连上道路，保存前记得补接小径。"

    micro = base.get("microzone_summary") if isinstance(base.get("microzone_summary"), Mapping) else {}
    win_side = micro.get("window_side") if isinstance(micro.get("window_side"), Mapping) else {}
    rm_side = micro.get("room_side") if isinstance(micro.get("room_side"), Mapping) else {}
    win_obs = str(win_side.get("observation_cn") or "").strip()
    rm_obs = str(rm_side.get("observation_cn") or "").strip()
    if win_obs and rm_obs:
        obs_text = f"窗边{win_obs}，室内{rm_obs}。"
    elif win_obs:
        obs_text = f"窗边{win_obs}。"
    elif rm_obs:
        obs_text = f"室内{rm_obs}。"
    else:
        obs_text = str(micro.get("observation_cn") or "窗边光线与室内通风正常。").strip()
    if len(objs) == 0:
        line2 = f"物件落位：当前草稿暂未摆入物件；{obs_text}"
    else:
        sample_names = "、".join(str(o.get("name") or o.get("id") or "") for o in objs[:3])
        if len(objs) > 3:
            sample_names += f"等 {len(objs)} 件"
        line2 = f"物件落位：屋内共 {len(objs)} 件物件（{sample_names}）已就位；{obs_text}"

    timed = []
    open24 = 0
    for r in rooms:
        hrs = r.get("hours")
        if isinstance(hrs, Mapping) and hrs.get("open") is not None and hrs.get("close") is not None:
            timed.append((int(hrs["open"]), int(hrs["close"]), str(r.get("name") or r.get("id") or "")))
        else:
            open24 += 1
    if timed:
        min_open = min(t[0] for t in timed)
        max_close = max(t[1] for t in timed)
        line3 = f"作息错峰：{len(timed)} 处铺子在 {min_open:02d}:00-{max_close:02d}:00 错峰营业，其余 {open24} 处全天亮灯可达。"
    else:
        line3 = f"作息错峰：当前 {len(rooms)} 处地点全天开放，暂无闭店撞车时段。"

    lines = [line1, line2, line3]
    return "\n".join(lines), lines


def run_isolated_trial_hour(
    package: Any,
    *,
    weather: Any = "clear",
    window_state: Any = "closed",
    season: Any = "autumn",
    hour: Any = 14,
    compare_package: Any = None,
    seed_note_cn: Any = "窗边晾着一张刚抄完的卡片",
    use_plan: Any = None,
) -> dict[str, Any]:
    """Run one honest isolated try-living hour and (optionally) an A/B diff."""

    validated, _warnings = validate_package(package)
    # Reject an invalid pair before running either side.  Both are still isolated,
    # but a failed comparison must not leave the user with a one-sided success.
    compare_validated = validate_package(compare_package)[0] if compare_package is not None else None
    weather_text = _norm_weather(weather)
    window_text = _norm_window(window_state)
    season_text = _norm_season(season)
    hour_int = _norm_hour(hour)
    note_text = _norm_note(seed_note_cn)
    planned_uses = _normalize_trial_use_plan(use_plan)

    base = _run_trial_once(
        validated,
        weather=weather_text,
        window_state=window_text,
        season=season_text,
        hour=hour_int,
        seed_note_cn=note_text,
        use_plan=planned_uses,
    )

    ab_diff = None
    comparison = None
    if compare_validated is not None:
        compare = _run_trial_once(
            compare_validated,
            weather=weather_text,
            window_state=window_text,
            season=season_text,
            hour=hour_int,
            seed_note_cn=note_text,
            use_plan=planned_uses,
        )
        ab_diff = _ab_diff(base, compare)
        baseline_summary, baseline_lines = _build_three_line_trial_summary(validated, base)
        candidate_summary, candidate_lines = _build_three_line_trial_summary(compare_validated, compare)
        comparison = {
            "baseline": {
                **base,
                "three_line_summary_cn": baseline_summary,
                "three_line_summary_lines_cn": baseline_lines,
            },
            "candidate": {
                **compare,
                "three_line_summary_cn": candidate_summary,
                "three_line_summary_lines_cn": candidate_lines,
            },
            "diff": ab_diff,
            "conditions": {
                "weather": weather_text,
                "window_state": window_text,
                "season": season_text,
                "hour": hour_int,
                "duration_minutes": 60,
            },
            "scope_note_cn": _COMPARISON_SCOPE_CN,
        }

    three_line_summary_cn, three_line_lines = _build_three_line_trial_summary(validated, base)
    result = dict(base)
    result.update(
        {
            "status": "trial_ok",
            "ab_diff": ab_diff,
            "three_line_summary_cn": three_line_summary_cn,
            "three_line_summary_lines_cn": three_line_lines,
            "isolated_sandbox": True,
            "real_lived_state_touched": False,
            "llm_calls": 0,
        }
    )
    if comparison is not None:
        result["comparison"] = comparison
    return result


# ---------------------------------------------------------------------------
# Builder provenance vs character surface view (Ch.44 §五)
# ---------------------------------------------------------------------------


def _zone_of_raw(state: Mapping[str, Any], obj: Mapping[str, Any]) -> Optional[str]:
    zones = state.get("zones") if isinstance(state.get("zones"), Mapping) else {}
    objects = state.get("matter_objects") if isinstance(state.get("matter_objects"), Mapping) else {}
    parent = obj.get("parent_id")
    for _ in range(8):
        if not parent:
            return None
        pid = str(parent)
        if isinstance(zones.get(pid), Mapping):
            return pid
        nxt = objects.get(pid)
        if not isinstance(nxt, Mapping):
            return None
        parent = nxt.get("parent_id")
    return None


def _recent_mentions(
    state: Mapping[str, Any],
    object_id: str,
    label_cn: Optional[str],
) -> list[dict[str, Any]]:
    mentions: list[dict[str, Any]] = []
    operations = state.get("operations")
    if isinstance(operations, Mapping):
        for key, entry in operations.items():
            receipt = entry.get("receipt") if isinstance(entry, Mapping) else None
            if not isinstance(receipt, Mapping):
                continue
            steps = [s for s in (receipt.get("step_results") or []) if isinstance(s, Mapping)]
            if receipt.get("object_id"):
                steps.append(receipt)
            hit = any(
                object_id
                in {
                    str(step.get("object_id") or ""),
                    str(step.get("target_parent_id") or ""),
                    str(step.get("target_id") or ""),
                }
                for step in steps
            )
            if not hit:
                continue
            mentions.append(
                {
                    "source": "operation_receipt",
                    "operation_key": str(key),
                    "at": receipt.get("at"),
                    "intent_cn": receipt.get("intent_cn"),
                    "ops": [str(step.get("op") or step.get("action") or "") for step in steps],
                    "status": receipt.get("status"),
                }
            )

    acts = [a for a in (state.get("recent_acts") or []) if isinstance(a, Mapping)]
    if label_cn:
        for act in acts:
            intent = str(act.get("intent_cn") or "")
            if label_cn and label_cn in intent:
                mentions.append({"source": "name_mention_only", "at": act.get("at"), "intent_cn": intent})

    mentions.sort(key=lambda row: str(row.get("at") or ""))
    return mentions[-6:]


def explain_matter_provenance_for_builder(
    instance_root: Path | str,
    object_id: str,
) -> dict[str, Any]:
    """Explain where an object really is for the builder; keep the character small.

    Every read is zero-write.  The character surface view carries only what the
    character physically perceives -- builder/admin provenance never leaks in.
    """

    oid = str(object_id or "").strip()
    if not oid:
        raise WorldError("需要提供物件 ID（object_id）。", "INVALID_OBJECT_ID", 422)

    root = Path(instance_root)
    matter = _matter()
    micro = _microzone()
    now_text = datetime.now(tz=LOCAL_TZ).isoformat(timespec="seconds")

    try:
        snapshot = matter.read_builder_object_zero_write(root, oid, now_iso=now_text)
    except matter.V08MatterError as exc:
        raise WorldError(str(exc), exc.reason_code, 404 if exc.reason_code == "NOT_FOUND" else 409) from exc
    row = snapshot["actual"]
    known = snapshot["character"]
    raw_obj = snapshot["raw_object"]
    raw_state = snapshot["history"]

    conditions = micro.resolve_local_conditions_zero_write(root, now_iso=now_text)
    neighborhood = _read_json_zero_write(root / "world" / "v04_neighborhood_state.json") or {}
    env = neighborhood.get("environment") if isinstance(neighborhood.get("environment"), Mapping) else {}
    weather = str(env.get("weather") or conditions.get("weather") or "clear")

    zone_id = row.get("effective_zone_id")
    zone_label = row.get("zone_label_cn")
    factors: list[str] = []
    if weather in ("drizzle", "rain"):
        factors.append(f"外面{_WEATHER_CN[weather]}")
    window_state = str(conditions.get("window_state") or "closed")
    if window_state in ("ajar", "open") and bool(row.get("paper_like")):
        factors.append(f"窗户{_WINDOW_CN[window_state]}，潮气容易进来")
    ambient = str(snapshot["zone"].get("ambient_zone") or "room")
    if ambient == "cold":
        factors.append("当前放在冷藏区里")
    elif ambient == "heating":
        factors.append("当前靠近加热热源")

    mentions = _recent_mentions(raw_state, oid, row.get("label_cn"))
    seen_parent = raw_obj.get("subject_last_seen_parent")
    impression_stale = bool(row.get("impression_stale") or raw_obj.get("impression_stale"))
    moved = seen_parent is not None and str(seen_parent) != str(row.get("parent_id") or "")

    if (impression_stale or moved) and not mentions:
        missing_note = (
            "物件现在的位置和主体上次看到的位置不一样；中间这段挪动没有留下操作记录，"
            "所以这里不编造它怎么到这里的故事。"
        )
    elif not mentions:
        missing_note = "这个物件还没有留下任何操作记录（可能一开始就在那里）；没有记录就不补写来历。"
    else:
        missing_note = None

    builder = {
        "object_id": oid,
        "label_cn": row.get("label_cn"),
        "item_kind": row.get("item_kind"),
        "inscribed_text_cn": row.get("inscribed_text_cn"),
        "note_legibility": row.get("note_legibility"),
        "parent_zone_id": zone_id,
        "parent_zone_label_cn": zone_label,
        "moisture": row.get("moisture"),
        "thermal": row.get("thermal"),
        "freshness": row.get("freshness"),
        "last_thermal_at": raw_obj.get("last_thermal_at"),
        "last_moisture_at": raw_obj.get("last_moisture_at"),
        "subject_last_seen_parent": seen_parent,
        "impression_stale": impression_stale,
        "weather": weather,
        "airflow": conditions.get("airflow"),
        "window_state": window_state,
        "weather_factors_cn": factors,
        "recent_acts_mentioning_object": mentions,
        "missing_history_note_cn": missing_note,
    }

    character = ({key: known.get(key) for key in (
        "label_cn", "parent_id", "moisture", "thermal", "note_legibility", "derived_role_cn"
    )} if known is not None else None)

    return {
        "status": "ok",
        "object_id": oid,
        "builder_provenance": builder,
        "character_surface_view": character,
        "character_zone_label_cn": known.get("zone_label_cn") if known else None,
        "observed_at": snapshot["at"],
        "scope_note_cn": "当前条件不等于已证实的变化原因；保存的操作记录也不是完整生活历史。查询不会让 TA 获知新位置。",
        "zero_write": True,
        "llm_calls": 0,
    }


# ---------------------------------------------------------------------------
# Non-destructive lived-safe merge (Ch.44 §六/§八)
# ---------------------------------------------------------------------------


def _lived_active(obj: Mapping[str, Any]) -> bool:
    return not obj.get("consumed") and not obj.get("discarded") and not obj.get("returned_out")


def _modification_reasons(obj: Mapping[str, Any]) -> list[str]:
    reasons: list[str] = []
    if int(obj.get("material_units") or 1) != 1:
        reasons.append("已被拆分或改动过份数")
    if isinstance(obj.get("inscribed_text_cn"), str) and obj.get("inscribed_text_cn", "").strip():
        reasons.append("带着写下的字迹")
    if obj.get("loan_meta") is not None or obj.get("lent_by") is not None:
        reasons.append("涉及借还记录")
    if isinstance(obj.get("patch_note_cn"), str) and obj["patch_note_cn"].strip():
        reasons.append("有过修补记录")
    if str(obj.get("wear_state") or "intact") != "intact":
        reasons.append("有可见的磨损")
    if obj.get("assembled_into_id") or str(obj.get("fit_status") or "none") != "none":
        reasons.append("参与了装配")
    if obj.get("portions_left") is not None or obj.get("portions_total") is not None:
        reasons.append("被动过份数")
    if obj.get("transcribed_source") is not None:
        reasons.append("抄写过源文本")
    if obj.get("proposed_use") is not None:
        reasons.append("有过用法商议")
    return reasons


def _ancestor_ids(state: Mapping[str, Any], obj: Mapping[str, Any]) -> set[str]:
    objects = state.get("matter_objects") if isinstance(state.get("matter_objects"), Mapping) else {}
    out: set[str] = set()
    parent = obj.get("parent_id")
    for _ in range(12):
        if not parent:
            break
        pid = str(parent)
        if not pid or pid in out:
            break
        out.add(pid)
        parent_obj = objects.get(pid) if isinstance(objects, Mapping) else None
        parent = parent_obj.get("parent_id") if isinstance(parent_obj, Mapping) else None
    return out


def _atomic_write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    encoded = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
    fd, tmp_name = tempfile.mkstemp(prefix=".editor_package_", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(encoded)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, str(path))
    finally:
        try:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
        except OSError:
            pass


def merge_package_preserving_lived_matter(
    instance_root: Path | str,
    new_editor_package: Any,
    *,
    dry_run: bool = True,
) -> dict[str, Any]:
    """Diff-merge a newly authored package while preserving lived matter intact."""

    if not isinstance(dry_run, bool):
        raise WorldError("dry_run 需要是布尔值（true/false）。", "INVALID_DRY_RUN", 422)

    new_pkg, _ = validate_package(new_editor_package)

    root = Path(instance_root)
    matter = _matter()
    existing_raw = _read_json_zero_write(root / "world-package" / "editor_package.json")
    existing_pkg: Optional[Mapping[str, Any]] = None
    if existing_raw is not None:
        try:
            existing_pkg, _ = validate_package(existing_raw)
        except WorldError as exc:
            raise WorldError(
                f"现有编辑器世界包无法解析：{exc}", "INVALID_EXISTING_PACKAGE", 422
            ) from exc

    existing_rooms = {str(r.get("id") or "") for r in (existing_pkg or {}).get("rooms", [])}
    existing_objects = {str(o.get("id") or "") for o in (existing_pkg or {}).get("objects", [])}
    new_rooms = {str(r.get("id") or "") for r in new_pkg.get("rooms", [])}
    new_objects = {str(o.get("id") or "") for o in new_pkg.get("objects", [])}

    removed_rooms = sorted(existing_rooms - new_rooms)
    removed_objects = sorted(existing_objects - new_objects)
    removed_ids = set(removed_rooms) | set(removed_objects)
    added_rooms = sorted(new_rooms - existing_rooms)
    added_objects = sorted(new_objects - existing_objects)

    lived_raw = _read_json_zero_write(matter.state_path(root)) or {}
    lived_objects = lived_raw.get("matter_objects") if isinstance(lived_raw.get("matter_objects"), Mapping) else {}
    active_count = 0
    blocking: list[dict[str, Any]] = []
    for oid in sorted(lived_objects):
        obj = lived_objects[oid]
        if not isinstance(obj, Mapping) or not _lived_active(obj):
            continue
        active_count += 1
        reasons = _modification_reasons(obj)
        if oid in removed_ids:
            blocking.append(
                {
                    "kind": "removed_lived_object",
                    "object_id": str(oid),
                    "label_cn": obj.get("label_cn"),
                    "removed_id": str(oid),
                    "modification_reasons_cn": reasons,
                }
            )
            continue
        hit = sorted(_ancestor_ids(lived_raw, obj) & removed_ids)
        if hit:
            blocking.append(
                {
                    "kind": "object_on_removed_zone",
                    "object_id": str(oid),
                    "label_cn": obj.get("label_cn"),
                    "removed_id": hit[0],
                    "modification_reasons_cn": reasons,
                }
            )

    if blocking:
        return {
            "ok": False,
            "code": "ZONE_REFERENCED_BY_LIVED_MATTER",
            "blocking_refs": blocking,
            "removed_rooms": removed_rooms,
            "removed_objects": removed_objects,
            "lived_state_preserved": True,
            "dry_run": dry_run,
            "summary_cn": (
                f"新世界包要删掉 {len(removed_rooms)} 处区域、{len(removed_objects)} 件物件，"
                f"但其中仍有 {len(blocking)} 件生活物件在用；先把东西收走再删，"
                "生活状态一点没动。"
            ),
            "llm_calls": 0,
        }

    written = None
    if not dry_run:
        target = root / "world-package" / "editor_package.json"
        _atomic_write_json(target, new_pkg)
        written = str(target)

    return {
        "ok": True,
        "code": "MERGED",
        "dry_run": dry_run,
        "added_rooms": added_rooms,
        "added_objects": added_objects,
        "removed_rooms": removed_rooms,
        "removed_objects": removed_objects,
        "preserved_lived_objects_count": active_count,
        "lived_state_preserved": True,
        "written": written,
        "summary_cn": (
            f"新增区域 {len(added_rooms)} 处、新增物件 {len(added_objects)} 件；"
            f"原有 {active_count} 件生活物件的物理状态、字迹和份数原样保留。"
        ),
        "llm_calls": 0,
    }


__all__ = [
    "SEASON_CHOICES",
    "WEATHER_CHOICES",
    "WINDOW_STATES",
    "explain_matter_provenance_for_builder",
    "merge_package_preserving_lived_matter",
    "run_isolated_trial_hour",
]
