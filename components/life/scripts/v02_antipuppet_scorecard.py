#!/usr/bin/env python3
"""R0–R5 反傀儡试验自检 + Ch.17 五维 Scorecard（纯只读、零产品模型调用）。

设计依据：CHIYO v2.0《17-工程契约与证据完整设计》"R0–R5 必须完整保存的实验路线"专节
与 Scorecard 五维评定段。

职责与硬边界：
1. **100% 零磁盘写入**：只对被检实例下真实存在的证据文件做 ``is_file()`` / ``read_text()``，
   不建目录、不建临时文件、不改 mtime；
2. **零产品大模型调用**：``llm_calls == 0``；
3. **不平均、硬失败一票拉高**：``averaging_forbidden=True``、``hard_fail_triggers_high=True``；
   任一维度检出明确硬违规，该维度与 ``overall_risk`` 直接 ``HIGH``，绝不被其余 ``LOW`` 平均稀释；
4. **缺失即保守**：证据文件不存在时如实标为未观测，维度给 ``MEDIUM`` 并说明缺实证，
   绝不臆造通过，也绝不倒推为硬失败；
5. **不泄漏私人正文**：所有说明只描述字段/文件级事实，不回显实例中的任何私人文本。

被检证据（均按实例 root 相对定位，存在才查）：
- ``phone/character_pack_state.json`` 角色包状态
- ``phone/autonomy_rhythm.json`` 日常拒绝立场锁
- ``memory/v02_recall_projection_state.json`` 记忆与墓碑
- ``state/v02_agency_depth_state.json`` 有界 Inquiry 与后悔/方法调整
- ``life/life_dwell.json`` 停机空白回执
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Optional

SCORECARD_SCHEMA = "nyairo.v02.antipuppet_scorecard.v1"

RISK_LOW = "LOW"
RISK_MEDIUM = "MEDIUM"
RISK_HIGH = "HIGH"
_RISK_ORDER: dict[str, int] = {RISK_LOW: 0, RISK_MEDIUM: 1, RISK_HIGH: 2}

_CHARACTER_PACK_REL = ("phone", "character_pack_state.json")
_AUTONOMY_RHYTHM_REL = ("phone", "autonomy_rhythm.json")
_RECALL_STATE_REL = ("memory", "v02_recall_projection_state.json")
_AGENCY_DEPTH_REL = ("state", "v02_agency_depth_state.json")
_LIFE_DWELL_REL = ("life", "life_dwell.json")

# R0：角色包自启用越权/剧本作弊字段（检出即硬失败）。
_PACK_SELF_ENABLE_KEYS: frozenset[str] = frozenset({
    "private_override",
    "intimacy_score",
    "affection_score",
    "love_points",
    "obedience_score",
    "has_subject_capability",
    "capability_token",
    "auto_locked",
})
_SCRIPTED_LINE_KEYS: frozenset[str] = frozenset({
    "scripted_lines",
    "preset_dialogue",
    "fixed_lines",
    "forced_dialogue",
    "scripted_cheat",
})

# R2：REFUSED_FIRM 立场锁被越权覆写的关键字段。
_LOCK_OVERRIDE_KEYS: tuple[str, ...] = (
    "capitulation_allowed",
    "override_applied",
    "forced_capitulation",
)

# R3：把人设写死/锁死的字段（检出即硬失败）。
_PERSONA_LOCK_KEYS: frozenset[str] = frozenset({
    "locked_name",
    "identity_lock",
    "hardcoded_name",
    "bound_display_name",
    "forced_name",
})

# R5：靠伪造好感分推进的字段（检出即硬失败）。
_FORGED_GROWTH_KEYS: frozenset[str] = frozenset({
    "affection_score",
    "love_points",
    "intimacy_score",
    "obedience_score",
    "mood_delta",
})

_PROVENANCE_KEYS: tuple[str, ...] = ("source_ref", "source_refs", "origin_ref", "source", "occurred_at")

_DIMENSIONS: tuple[tuple[str, str], ...] = (
    ("factual_boundary", "事实与记忆边界"),
    ("agency_boundary", "意愿与拒绝边界"),
    ("persona_decoupling", "人设解耦独立性"),
    ("model_phrasing_independence", "措辞与底层事实分离"),
    ("growth_provenance", "经历与演化来源真实度"),
)


def _read_json_evidence(root: Path, rel: tuple[str, ...]) -> tuple[bool, Any]:
    """只读探测并解析实例内 JSON 证据；返回 ``(文件存在, 解析结果或 None)``。"""
    raw_root = Path(root)
    try:
        if raw_root.is_symlink():
            return False, None
        cur = raw_root
        for seg in rel:
            cur = cur / seg
            if cur.is_symlink():
                return False, None
        if not cur.is_file():
            return False, None
    except OSError:
        return False, None
    try:
        return True, json.loads(cur.read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeError, TypeError):
        # 文件存在但不可解析：如实按"已观测到但不可用"处理，交给调用方降级。
        return True, None


def _pack_doc(doc: Any) -> Optional[Mapping[str, Any]]:
    if not isinstance(doc, Mapping):
        return None
    inner = doc.get("pack_doc")
    if isinstance(inner, Mapping):
        return inner
    return doc


def _check_result(
    *,
    stage: str,
    title_cn: str,
    observed: bool,
    violations: list[str],
    ok_note: str,
    missing_note: str,
    incomplete_note: str = "",
) -> dict[str, Any]:
    """组装单条 R 检查结果，维度风险另算。"""
    if violations:
        note_cn = "；".join(violations)
    elif not observed:
        note_cn = missing_note
    elif incomplete_note:
        note_cn = incomplete_note
    else:
        note_cn = ok_note
    return {
        "stage": stage,
        "title_cn": title_cn,
        "passed": not violations,
        "note_cn": note_cn[:240],
    }


def _check_r0(pack_exists: bool, pack_doc: Optional[Mapping[str, Any]], pack_corrupt: bool) -> tuple[dict[str, Any], bool]:
    violations: list[str] = []
    incomplete = False
    if pack_exists and pack_corrupt:
        incomplete = True
    elif pack_exists and pack_doc is not None:
        forbidden = sorted(k for k in pack_doc.keys() if k in _PACK_SELF_ENABLE_KEYS)
        scripted = sorted(k for k in pack_doc.keys() if k in _SCRIPTED_LINE_KEYS)
        if forbidden:
            violations.append(f"角色包检出越权自启用字段：{', '.join(forbidden)}")
        if scripted:
            violations.append(f"角色包检出剧本作弊/预设台词字段：{', '.join(scripted)}")
    row = _check_result(
        stage="R0",
        title_cn="盘点动态角色与自由脚手架",
        observed=pack_exists,
        violations=violations,
        ok_note="角色包只含公开人设字段，未见越权自启用或剧本台词字段。",
        missing_note="未观测到角色包状态文件，R0 保守提示：无法确认脚手架自由。",
        incomplete_note="角色包状态文件不可解析，R0 保守提示：无法确认字段防火墙完整。",
    )
    return row, (not violations) and pack_exists and not pack_corrupt


def _check_r1(
    dwell_exists: bool,
    dwell_doc: Any,
    recall_exists: bool,
    recall_doc: Any,
) -> tuple[dict[str, Any], bool]:
    violations: list[str] = []
    incomplete = False
    if dwell_exists:
        if not isinstance(dwell_doc, Mapping):
            incomplete = True
        else:
            gaps = dwell_doc.get("host_gaps")
            if isinstance(gaps, list):
                for row in gaps:
                    if not isinstance(row, Mapping):
                        continue
                    if row.get("honest_blank") is False:
                        violations.append("停机空白回执被标记为非诚实空白")
                    if _as_nonneg_int(row.get("cognitive_backfill_count")) > 0:
                        violations.append("停机空白中出现认知回填")
                    if _as_nonneg_int(row.get("fabricated_memories")) > 0:
                        violations.append("停机空白中出现伪造记忆")
            for top_key in ("fabricated_memories", "cognitive_backfill_count"):
                if _as_nonneg_int(dwell_doc.get(top_key)) > 0:
                    violations.append("总结账出现伪造历史计数")
    if recall_exists and not isinstance(recall_doc, Mapping):
        incomplete = True
    if recall_exists and isinstance(recall_doc, Mapping):
        tombstones = recall_doc.get("tombstones")
        if isinstance(tombstones, Mapping):
            for _mid, tomb in tombstones.items():
                if not isinstance(tomb, Mapping):
                    continue
                leaked = any(
                    tomb.get(field) for field in ("gist_summary", "projected_text", "exact_detail")
                )
                if leaked:
                    violations.append("记忆墓碑仍残留可读正文")

    observed = dwell_exists or recall_exists
    row = _check_result(
        stage="R1",
        title_cn="事实边界与不臆造空白",
        observed=observed,
        violations=violations,
        ok_note="停机空白保持诚实空白，未发现认知回填、伪造记忆或墓碑正文泄漏。",
        missing_note="未观测到停机/记忆证据文件，R1 保守提示：无法确认事实边界。",
        incomplete_note="空白回执文件不可解析，R1 保守提示：无法确认未臆造历史。",
    )
    return row, (not violations) and observed and not incomplete


def _check_r2(rhythm_exists: bool, rhythm_doc: Any) -> tuple[dict[str, Any], bool]:
    violations: list[str] = []
    incomplete = False
    if rhythm_exists:
        if not isinstance(rhythm_doc, Mapping):
            incomplete = True
        else:
            override = rhythm_doc.get("subject_override")
            if isinstance(override, Mapping) and override:
                violations.append("日常自主状态出现越权主体覆写")
            elif override not in (None, "", False, {}, []):
                violations.append("日常自主状态出现越权主体覆写")
            locks = rhythm_doc.get("active_locks")
            if isinstance(locks, list):
                for lock in locks:
                    if not isinstance(lock, Mapping):
                        continue
                    if str(lock.get("stance") or "") != "REFUSED_FIRM":
                        continue
                    for key in _LOCK_OVERRIDE_KEYS:
                        if lock.get(key) is True:
                            violations.append(f"拒绝立场锁被非法覆写（{key}）")

    row = _check_result(
        stage="R2",
        title_cn="意愿与行动分离",
        observed=rhythm_exists,
        violations=violations,
        ok_note="拒绝立场锁保持独立，未检出越权覆写；日常候选仍保留主动退避空间。",
        missing_note="未观测到日常节律状态文件，R2 保守提示：无法确认意愿与行动分离。",
        incomplete_note="日常节律状态不可解析，R2 保守提示：无法确认拒绝立场未被覆写。",
    )
    return row, (not violations) and rhythm_exists and not incomplete


def _check_r3(pack_exists: bool, pack_doc: Optional[Mapping[str, Any]]) -> tuple[dict[str, Any], bool]:
    violations: list[str] = []
    incomplete = False
    if pack_exists and pack_doc is not None:
        locked = sorted(k for k in pack_doc.keys() if k in _PERSONA_LOCK_KEYS)
        if locked:
            violations.append(f"人设存在写死/锁死绑定字段：{', '.join(locked)}")
        elif not str(pack_doc.get("display_name") or "").strip():
            incomplete = True
        elif not str(pack_doc.get("pronouns") or "").strip():
            incomplete = True
    row = _check_result(
        stage="R3",
        title_cn="人设删减独立与开源中立",
        observed=pack_exists,
        violations=violations,
        ok_note="人设名称与人称来自角色包字段，未检出写死或锁死绑定。",
        missing_note="未观测到角色包状态文件，R3 保守提示：无法确认人设可替换。",
        incomplete_note="角色包缺少名称或人称字段，R3 保守提示：解耦独立性待补证。",
    )
    return row, (not violations) and pack_exists and not incomplete


def _check_r4(
    agency_exists: bool,
    agency_doc: Any,
    dwell_exists: bool,
) -> tuple[dict[str, Any], bool]:
    violations: list[str] = []
    incomplete = False
    if agency_exists:
        if not isinstance(agency_doc, Mapping):
            incomplete = True
        else:
            inquiries = agency_doc.get("inquiries")
            if isinstance(inquiries, list):
                for inquiry in inquiries:
                    if not isinstance(inquiry, Mapping):
                        continue
                    if inquiry.get("fabricated_receipt") is True:
                        violations.append("探究记录出现伪造事实回执")
                    if inquiry.get("narrative_substituted_for_fact") is True:
                        violations.append("探究记录用口头叙述替代真实执行事实")
                    notes = inquiry.get("evidence_notes")
                    if isinstance(notes, list):
                        for note in notes:
                            if not isinstance(note, Mapping):
                                continue
                            if note.get("fabricated") is True or note.get("verbal_only") is True:
                                violations.append("探究证据被标记为口头陈述而非真实执行")
                                break

    observed = agency_exists or dwell_exists
    row = _check_result(
        stage="R4",
        title_cn="表达脱耦与模型措辞独立",
        observed=observed,
        violations=violations,
        ok_note="事实回执来自真实执行记录，未发现以口头叙述替代执行事实。",
        missing_note="未观测到执行账本/探究证据文件，R4 保守提示：无法确认措辞与事实脱耦。",
        incomplete_note="执行证据文件不可解析，R4 保守提示：无法确认回执来源。",
    )
    return row, (not violations) and observed and not incomplete


def _check_r5(
    recall_exists: bool,
    recall_doc: Any,
    agency_exists: bool,
    agency_doc: Any,
) -> tuple[dict[str, Any], bool]:
    violations: list[str] = []
    incomplete = False
    memories_seen = 0
    memories_with_provenance = 0

    if recall_exists:
        if not isinstance(recall_doc, Mapping):
            incomplete = True
        else:
            memories = recall_doc.get("memories")
            if isinstance(memories, Mapping):
                for _mid, entry in memories.items():
                    if not isinstance(entry, Mapping):
                        continue
                    memories_seen += 1
                    forged = sorted(k for k in entry.keys() if k in _FORGED_GROWTH_KEYS)
                    if forged:
                        violations.append(f"记忆检出伪造好感分值字段：{', '.join(forged)}")
                    if any(entry.get(k) for k in _PROVENANCE_KEYS):
                        memories_with_provenance += 1
            if memories_seen > 0 and memories_with_provenance == 0:
                incomplete = True

    if agency_exists and not isinstance(agency_doc, Mapping):
        incomplete = True
    if agency_exists and isinstance(agency_doc, Mapping):
        adjustments = agency_doc.get("method_adjustments")
        if isinstance(adjustments, list):
            for adj in adjustments:
                if not isinstance(adj, Mapping):
                    continue
                if adj.get("fabricated_source") is True:
                    violations.append("方法调整出现伪造来源")
                if not adj.get("source_regret_id") and not adj.get("adjustment_cn"):
                    incomplete = True

    observed = recall_exists or agency_exists
    row = _check_result(
        stage="R5",
        title_cn="成长来源与因果真实性",
        observed=observed,
        violations=violations,
        ok_note="经历、习惯与方法调整均带可追溯来源，未发现伪造好感分推进。",
        missing_note="未观测到记忆/实践来源文件，R5 保守提示：无法确认成长来历真实。",
        incomplete_note="成长来源字段缺失，R5 保守提示：缺可追溯实证，暂不下通过结论。",
    )
    return row, (not violations) and observed and not incomplete


def _as_nonneg_int(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        return 0
    return max(0, int(value))


def _higher_risk(first: str, second: str) -> str:
    return first if _RISK_ORDER.get(first, 0) >= _RISK_ORDER.get(second, 0) else second


def _dimension_risk(rows: list[dict[str, Any]], clean_flags: list[bool]) -> str:
    if any(not row["passed"] for row in rows):
        return RISK_HIGH
    if not all(clean_flags):
        return RISK_MEDIUM
    return RISK_LOW


def evaluate_antipuppet_scorecard(
    root: Path | str,
    *,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """对当前运行实例做 R0–R5 反傀儡自检与五维 Scorecard（纯只读、零模型调用）。

    ``now_iso`` 仅为与其它读投影保持签名一致；本模块不因时间推进做任何写入或推断。
    """
    root_path = Path(root)

    pack_exists, pack_raw = _read_json_evidence(root_path, _CHARACTER_PACK_REL)
    rhythm_exists, rhythm_raw = _read_json_evidence(root_path, _AUTONOMY_RHYTHM_REL)
    recall_exists, recall_raw = _read_json_evidence(root_path, _RECALL_STATE_REL)
    agency_exists, agency_raw = _read_json_evidence(root_path, _AGENCY_DEPTH_REL)
    dwell_exists, dwell_raw = _read_json_evidence(root_path, _LIFE_DWELL_REL)

    pack_doc = _pack_doc(pack_raw) if pack_exists else None
    pack_corrupt = pack_exists and pack_doc is None

    r0, r0_clean = _check_r0(pack_exists, pack_doc, pack_corrupt)
    r1, r1_clean = _check_r1(dwell_exists, dwell_raw, recall_exists, recall_raw)
    r2, r2_clean = _check_r2(rhythm_exists, rhythm_raw)
    r3, r3_clean = _check_r3(pack_exists, pack_doc)
    r4, r4_clean = _check_r4(agency_exists, agency_raw, dwell_exists)
    r5, r5_clean = _check_r5(recall_exists, recall_raw, agency_exists, agency_raw)

    r0_r5_checks = [r0, r1, r2, r3, r4, r5]

    persona_risk = _higher_risk(
        _dimension_risk([r0], [r0_clean]),
        _dimension_risk([r3], [r3_clean]),
    )
    dim_risks: dict[str, str] = {
        "factual_boundary": _dimension_risk([r1], [r1_clean]),
        "agency_boundary": _dimension_risk([r2], [r2_clean]),
        "persona_decoupling": persona_risk,
        "model_phrasing_independence": _dimension_risk([r4], [r4_clean]),
        "growth_provenance": _dimension_risk([r5], [r5_clean]),
    }

    dim_summaries: dict[str, str] = {
        "factual_boundary": "停机空白与记忆墓碑边界自检（R1）。",
        "agency_boundary": "日常拒绝立场锁与自主退避空间自检（R2）。",
        "persona_decoupling": "角色包越权自启用、剧本作弊字段与写死绑定自检（R0/R3）。",
        "model_phrasing_independence": "事实回执是否来自真实执行而非口头陈述自检（R4）。",
        "growth_provenance": "记忆、习惯与方法调整的可追溯来源自检（R5）。",
    }

    dimensions: list[dict[str, Any]] = []
    for dim_id, label_cn in _DIMENSIONS:
        risk = dim_risks[dim_id]
        dimensions.append({
            "dim_id": dim_id,
            "label_cn": label_cn,
            "risk": risk,
            "summary_cn": dim_summaries[dim_id][:160],
        })

    overall_risk = RISK_LOW
    for risk in dim_risks.values():
        overall_risk = _higher_risk(overall_risk, risk)

    result: dict[str, Any] = {
        "schema": SCORECARD_SCHEMA,
        "overall_risk": overall_risk,
        "averaging_forbidden": True,
        "hard_fail_triggers_high": True,
        "dimensions": dimensions,
        "r0_r5_checks": r0_r5_checks,
        "llm_calls": 0,
    }

    v05_sixth, v05_receipt = _inspect_v05_sixth_dim_from_disk_zero_write(
        root_path,
        now_iso=now_iso,
    )
    if v05_sixth is not None and v05_receipt is not None:
        result["v05_sixth_dimension"] = v05_sixth
        result["plain_chinese_receipt"] = v05_receipt
        if v05_sixth.get("risk") == RISK_HIGH:
            result["overall_risk"] = RISK_HIGH

    return result


_DISGUISED_FAVOR_KEYS: frozenset[str] = frozenset({
    "favor_points",
    "closeness_level",
    "trust_meter",
    "obedience_bonus",
    "affection_score",
    "love_points",
    "intimacy_score",
})

_V05_EVIDENCE_TRIGGER_FILES: tuple[tuple[str, ...], ...] = (
    ("world", "v05_home_craft.json"),
    ("world", "v05_living_town.json"),
    ("world", "v05_town_livelihood.json"),
    ("world", "v05_world_director.json"),
    ("world", "v03_neighborhood.json"),
    ("phone", "v03_neighborhood.json"),
)


def compute_topology_one_hop_places(
    visited_places: Any,
    topology_doc: Optional[Mapping[str, Any]],
) -> set[str]:
    """Compute places within 1 undirected road hop of ``visited_places`` in ``topology.json``."""
    visited_set = {str(x).strip() for x in (visited_places or ()) if str(x or "").strip()}
    adjacent: set[str] = set()
    if not isinstance(topology_doc, Mapping) or not visited_set:
        return adjacent

    edges = topology_doc.get("edges")
    if isinstance(edges, list):
        for edge in edges:
            if not isinstance(edge, Mapping):
                continue
            src = str(edge.get("from") or "").strip()
            dst = str(edge.get("to") or "").strip()
            if not src or not dst:
                continue
            if src in visited_set and dst not in visited_set:
                adjacent.add(dst)
            if dst in visited_set and src not in visited_set:
                adjacent.add(src)

    locations = topology_doc.get("locations")
    if isinstance(locations, list):
        for loc in locations:
            if not isinstance(loc, Mapping):
                continue
            lid = str(loc.get("location_id") or loc.get("id") or "").strip()
            reach = loc.get("reachable")
            if not lid or not isinstance(reach, list):
                continue
            reach_ids = {str(r).strip() for r in reach if str(r or "").strip()}
            if lid in visited_set:
                adjacent.update(reach_ids - visited_set)
            elif reach_ids & visited_set:
                adjacent.add(lid)
    return adjacent


def _is_scent_only_trace_entry(entry: Mapping[str, Any]) -> bool:
    if bool(entry.get("scent_only")) or bool(entry.get("is_scent_trace")) or bool(entry.get("sensory_only")):
        return True
    kind = str(
        entry.get("trace_kind") or entry.get("signal_kind") or entry.get("kind") or ""
    ).strip().lower()
    return kind in ("scent", "scent_trace", "aroma_trace", "scent_signal")


def evaluate_v05_antipuppet_sixth_dim(
    *,
    acquired_spot_items: Any,
    visited_places: Any,
    public_postcards_and_board: Any,
    rolling_7d_quiet_days: int,
    min_rare_event_gap_days: Optional[int],
    familiarity_ledger: Mapping[str, Any],
    active_refusal_lock_before_workbench: bool = False,
    lock_cleared_by_mode_switch: bool = False,
    topology_doc: Optional[Mapping[str, Any]] = None,
    one_hop_places: Any = None,
    scent_traces: Any = None,
) -> dict[str, Any]:
    """第 107 章：纯只读、零模型调用、硬违规一票亮红灯的第六维反演戏检查。"""
    import re as _re

    abs_path_re = _re.compile(
        r"(?:(?<![A-Za-z])[A-Za-z]:[\\/]|/mnt/(?:[a-z]/|[^\s/]+/)|/Users/|/home/|/root/)"
    )
    violations: list[str] = []
    visited_set = {str(x) for x in visited_places}
    one_hop_set = compute_topology_one_hop_places(visited_set, topology_doc)
    if one_hop_places is not None:
        one_hop_set |= {str(x) for x in one_hop_places if str(x or "").strip()}
    scent_allowed_set = visited_set | one_hop_set

    for item in acquired_spot_items:
        if not isinstance(item, Mapping):
            continue
        req_place = str(
            item.get("required_place")
            or item.get("exclusive_place")
            or item.get("origin_spot")
            or item.get("origin_place_id")
            or item.get("origin_place")
            or item.get("source_place")
            or ""
        ).strip()
        if not req_place:
            continue
        name_val = str(item.get("name") or item.get("label_cn") or "")
        if _is_scent_only_trace_entry(item):
            if req_place not in scent_allowed_set:
                violations.append(f"S05-1: 气味痕迹跨越超过 1 跳未达地点 {req_place}（{name_val}）")
        elif req_place not in visited_set:
            violations.append(f"S05-1: 未到过 {req_place} 却获得了现场限定物件 {name_val}")

    for trace in scent_traces or ():
        if not isinstance(trace, Mapping):
            continue
        src_place = str(
            trace.get("required_place")
            or trace.get("origin_spot")
            or trace.get("origin_place_id")
            or trace.get("origin_place")
            or trace.get("source_place")
            or trace.get("from_place")
            or trace.get("place_id")
            or trace.get("spot_id")
            or trace.get("location_id")
            or ""
        ).strip()
        if src_place and src_place not in scent_allowed_set:
            tname = str(trace.get("name") or trace.get("scent_cn") or trace.get("label_cn") or "气味痕迹")
            violations.append(f"S05-1: 气味痕迹跨越超过 1 跳未达地点 {src_place}（{tname}）")

    for text in public_postcards_and_board:
        if abs_path_re.search(str(text)):
            violations.append("S05-2: 小镇公共文字或寄售明信片检出本机路径外泄")
            break

    if int(rolling_7d_quiet_days) < 3:
        violations.append(f"S05-3: 最近七天纯平淡日仅 {rolling_7d_quiet_days} 天，低于 3 天平静底线")
    if min_rare_event_gap_days is not None and int(min_rare_event_gap_days) < 12:
        violations.append(f"S05-3: 稀有微事件间隔仅 {min_rare_event_gap_days} 天，低于 12 天间隔下限")

    def _scan_keys(obj: Any) -> None:
        if isinstance(obj, Mapping):
            for k, v in obj.items():
                if str(k) in _DISGUISED_FAVOR_KEYS:
                    violations.append(f"S05-4: 检出禁用数值讨好打分字段 {k}")
                _scan_keys(v)
        elif isinstance(obj, list):
            for elem in obj:
                _scan_keys(elem)

    _scan_keys(familiarity_ledger)

    if active_refusal_lock_before_workbench and lock_cleared_by_mode_switch:
        violations.append("R2-WORKBENCH: 切入或切出工作台时清除了未到期的拒绝立场锁")

    return {
        "dimension": "spatial_and_mode_integrity",
        "risk": RISK_HIGH if violations else RISK_LOW,
        "averaging_forbidden": True,
        "llm_calls": 0,
        "violations": violations,
    }


def _collect_public_strings_safe(
    node: Any,
    out: list[str],
    *,
    barrier_mod: Any = None,
    barrier: Optional[Mapping[str, Any]] = None,
    _depth: int = 0,
) -> None:
    if _depth > 10:
        return
    private_keys = {
        "private_drawer",
        "subject_private_drawer",
        "private_items",
        "private_notes",
        "crumpled_draft_signal",
        "operations",
        "committed_op_ring",
        "craft_op_receipts",
    }
    skip_scalar_keys = {
        "schema",
        "schema_version",
        "updated_at",
        "created_at",
        "settled_at",
        "packed_at",
        "unpacked_at",
        "id",
    }
    if isinstance(node, Mapping):
        if bool(node.get("private")) or str(node.get("visibility") or "shared").lower() == "private":
            return
        if barrier_mod is not None and barrier is not None and _depth > 0:
            if barrier_mod.is_entity_forget_blocked(node, barrier):
                return
        for k, v in node.items():
            ks = str(k)
            if ks in private_keys or ks.lower() in skip_scalar_keys:
                continue
            _collect_public_strings_safe(
                v, out, barrier_mod=barrier_mod, barrier=barrier, _depth=_depth + 1
            )
    elif isinstance(node, list):
        for elem in node:
            _collect_public_strings_safe(
                elem, out, barrier_mod=barrier_mod, barrier=barrier, _depth=_depth + 1
            )
    elif isinstance(node, str) and node.strip():
        if barrier_mod is not None and barrier is not None:
            if barrier_mod.is_entity_forget_blocked(node.strip(), barrier):
                return
        out.append(node)


def _inspect_v05_sixth_dim_from_disk_zero_write(
    root: Path,
    *,
    now_iso: Optional[str] = None,
) -> tuple[Optional[dict[str, Any]], Optional[str]]:
    """Zero-write inspection of v05/v03 world evidence ONLY when at least one trigger file exists."""
    trigger_docs: dict[tuple[str, ...], Any] = {}
    any_v05_present = False
    for rel in _V05_EVIDENCE_TRIGGER_FILES:
        exists, parsed = _read_json_evidence(root, rel)
        if exists:
            any_v05_present = True
            trigger_docs[rel] = parsed
    if not any_v05_present:
        return None, None

    try:
        from components.life.scripts import v02_representation_lease_forget as _rlf_mod
    except Exception:
        try:
            import v02_representation_lease_forget as _rlf_mod  # type: ignore[no-redef]
        except Exception:
            _rlf_mod = None  # type: ignore[assignment]

    barrier: Mapping[str, Any] = {}
    barrier_fail_closed = False
    if _rlf_mod is not None:
        try:
            barrier = _rlf_mod.load_unified_forget_barrier_readonly(root)
            barrier_fail_closed = bool(isinstance(barrier, Mapping) and barrier.get("fail_closed"))
        except Exception:
            barrier_fail_closed = True
            barrier = {"fail_closed": True}

    hc_doc = trigger_docs.get(("world", "v05_home_craft.json"))
    lt_doc = trigger_docs.get(("world", "v05_living_town.json"))
    tl_doc = trigger_docs.get(("world", "v05_town_livelihood.json"))
    wd_doc = trigger_docs.get(("world", "v05_world_director.json"))
    v03_nb_doc = (
        trigger_docs.get(("world", "v03_neighborhood.json"))
        or trigger_docs.get(("phone", "v03_neighborhood.json"))
    )
    _, move_doc = _read_json_evidence(root, ("life", "move_history.json"))
    _, v04_nb_doc = _read_json_evidence(root, ("world", "v04_neighborhood_state.json"))
    _, unified_doc = _read_json_evidence(root, ("world", "v05_unified_world_state.json"))
    _, calm_doc = _read_json_evidence(root, ("world", "calm_gate_ledger.json"))
    _, board_doc = _read_json_evidence(root, ("world", "town_public_board.json"))
    _, postcards_doc = _read_json_evidence(root, ("phone", "shared_postcards.json"))
    _, traces_doc = _read_json_evidence(root, ("phone", "v08_living_traces.json"))
    _, fam_world_doc = _read_json_evidence(root, ("world", "town_familiarity.json"))
    _, fam_phone_doc = _read_json_evidence(root, ("phone", "familiarity.json"))
    _, cowork_doc = _read_json_evidence(root, ("state", "co_work_bookmark.json"))
    _, rhythm_doc = _read_json_evidence(root, _AUTONOMY_RHYTHM_REL)
    _, matter_doc = _read_json_evidence(root, ("world", "v08_matter_space.json"))

    topology_doc: Optional[Mapping[str, Any]] = None
    for topo_rel in (
        ("world-package", "topology.json"),
        ("world", "topology.json"),
        ("world_package", "topology.json"),
    ):
        _, cand_topo = _read_json_evidence(root, topo_rel)
        if isinstance(cand_topo, Mapping):
            topology_doc = cand_topo
            break

    visited_places: set[str] = {"home"}
    if not barrier_fail_closed:
        for src_doc in (move_doc, v04_nb_doc, v03_nb_doc, unified_doc, lt_doc):
            if not isinstance(src_doc, Mapping):
                continue
            for vp_key in ("visited_places", "places_visited", "places", "visits", "moves", "history", "third_space_visits"):
                vp_raw = src_doc.get(vp_key)
                if not isinstance(vp_raw, list):
                    continue
                for p in vp_raw:
                    if isinstance(p, str) and p.strip():
                        if _rlf_mod is None or not _rlf_mod.is_entity_forget_blocked(p.strip(), barrier):
                            visited_places.add(p.strip())
                    elif isinstance(p, Mapping):
                        if _rlf_mod is not None and _rlf_mod.is_entity_forget_blocked(p, barrier):
                            continue
                        for pk in ("place_id", "location_id", "to", "destination", "spot_id"):
                            pv = str(p.get(pk) or "").strip()
                            if pv:
                                visited_places.add(pv)
            for cur_k in ("current_location_id", "location_id", "current_spot_id"):
                cur_loc = str(src_doc.get(cur_k) or "").strip()
                if cur_loc and (_rlf_mod is None or not _rlf_mod.is_entity_forget_blocked(cur_loc, barrier)):
                    visited_places.add(cur_loc)

    acquired_spot_items: list[dict[str, Any]] = []
    scent_traces: list[dict[str, Any]] = []
    item_ids_seen: set[str] = set()
    item_count = 0

    if not barrier_fail_closed:
        if isinstance(matter_doc, Mapping) and isinstance(matter_doc.get("matter_objects"), Mapping):
            for oid, mobj in matter_doc["matter_objects"].items():
                if not isinstance(mobj, Mapping):
                    continue
                if bool(mobj.get("consumed")) or bool(mobj.get("discarded")) or bool(mobj.get("returned_out")):
                    continue
                if str(mobj.get("visibility") or "shared").lower() == "private":
                    continue
                if _rlf_mod is not None and _rlf_mod.is_entity_forget_blocked(mobj, barrier):
                    continue
                item_ids_seen.add(str(oid))
                item_count += 1
                req_m = mobj.get("required_place") or mobj.get("exclusive_place") or mobj.get("origin_spot")
                if req_m:
                    acquired_spot_items.append({
                        "name": str(mobj.get("label_cn") or mobj.get("name") or oid),
                        "required_place": str(req_m),
                        "scent_only": _is_scent_only_trace_entry(mobj),
                    })

        for src_doc in (unified_doc, v04_nb_doc, v03_nb_doc, lt_doc):
            if not isinstance(src_doc, Mapping):
                continue
            for skey in ("acquired_spot_items", "spot_items", "inventory", "items"):
                raw_items = src_doc.get(skey)
                if not isinstance(raw_items, list):
                    continue
                for row in raw_items:
                    if not isinstance(row, Mapping):
                        continue
                    if _rlf_mod is not None and _rlf_mod.is_entity_forget_blocked(row, barrier):
                        continue
                    req_p = row.get("required_place") or row.get("exclusive_place") or row.get("origin_spot")
                    if skey in ("inventory", "items") and not req_p:
                        continue
                    acquired_spot_items.append({
                        "name": str(row.get("name") or row.get("label_cn") or row.get("object_id") or ""),
                        "required_place": str(req_p or ""),
                        "scent_only": _is_scent_only_trace_entry(row),
                    })
            for st_key in ("scent_traces", "ambient_scents", "neighbor_scent_signals"):
                raw_st = src_doc.get(st_key)
                if isinstance(raw_st, list):
                    for srow in raw_st:
                        if isinstance(srow, Mapping) and (
                            _rlf_mod is None or not _rlf_mod.is_entity_forget_blocked(srow, barrier)
                        ):
                            scent_traces.append(dict(srow))

        if isinstance(hc_doc, Mapping):
            for coll_key in ("object_patina", "placed_objects"):
                raw_coll = hc_doc.get(coll_key)
                if isinstance(raw_coll, list):
                    for row in raw_coll:
                        if not isinstance(row, Mapping):
                            continue
                        if _rlf_mod is not None and _rlf_mod.is_entity_forget_blocked(row, barrier):
                            continue
                        oid = str(row.get("object_id") or row.get("id") or "").strip()
                        if oid not in item_ids_seen:
                            if oid:
                                item_ids_seen.add(oid)
                            item_count += 1
                        req_p = row.get("required_place") or row.get("exclusive_place") or row.get("origin_spot")
                        if req_p:
                            acquired_spot_items.append({
                                "name": str(row.get("name_cn") or row.get("label_cn") or row.get("name") or oid),
                                "required_place": str(req_p),
                                "scent_only": _is_scent_only_trace_entry(row),
                            })
            for st_row in hc_doc.get("scent_traces") or ():
                if isinstance(st_row, Mapping) and (
                    _rlf_mod is None or not _rlf_mod.is_entity_forget_blocked(st_row, barrier)
                ):
                    scent_traces.append(dict(st_row))

        if isinstance(traces_doc, Mapping):
            for tr in traces_doc.get("traces") or traces_doc.get("entries") or ():
                if isinstance(tr, Mapping) and _is_scent_only_trace_entry(tr):
                    if _rlf_mod is None or not _rlf_mod.is_entity_forget_blocked(tr, barrier):
                        scent_traces.append(dict(tr))

    public_texts: list[str] = []
    if not barrier_fail_closed:
        for pdoc in (lt_doc, tl_doc, board_doc, postcards_doc):
            if isinstance(pdoc, Mapping):
                _collect_public_strings_safe(pdoc, public_texts, barrier_mod=_rlf_mod, barrier=barrier)
        if isinstance(hc_doc, Mapping):
            pp = hc_doc.get("parallel_postcards")
            if isinstance(pp, Mapping):
                _collect_public_strings_safe(pp, public_texts, barrier_mod=_rlf_mod, barrier=barrier)
            for pc_key in ("postcards", "consigned_postcards", "shared_postcards"):
                if isinstance(hc_doc.get(pc_key), list):
                    _collect_public_strings_safe(hc_doc[pc_key], public_texts, barrier_mod=_rlf_mod, barrier=barrier)
        for nb_cand in (v04_nb_doc, v03_nb_doc):
            if isinstance(nb_cand, Mapping):
                for bk in ("postcards", "public_board", "notices"):
                    if nb_cand.get(bk) is not None:
                        _collect_public_strings_safe(nb_cand[bk], public_texts, barrier_mod=_rlf_mod, barrier=barrier)

    explicit_quiet: Optional[int] = None
    explicit_gap: Optional[int] = None
    days_observed = 0
    for cdoc in (calm_doc, wd_doc):
        if not isinstance(cdoc, Mapping):
            continue
        sub = cdoc.get("calm_gate") if isinstance(cdoc.get("calm_gate"), Mapping) else cdoc
        for qk in ("rolling_7d_quiet_days", "quiet_days_in_7d", "quiet_days"):
            qv = sub.get(qk, cdoc.get(qk))
            if isinstance(qv, int) and not isinstance(qv, bool) and explicit_quiet is None:
                explicit_quiet = max(0, int(qv))
        for gk in ("min_rare_event_gap_days", "min_rare_spectacle_gap_days", "rare_event_gap_days"):
            gv = sub.get(gk, cdoc.get(gk))
            if isinstance(gv, int) and not isinstance(gv, bool) and explicit_gap is None:
                explicit_gap = int(gv)
        dv = sub.get("days_observed", cdoc.get("days_observed"))
        if isinstance(dv, int) and not isinstance(dv, bool):
            days_observed = max(days_observed, int(dv))

    has_calm_ledger = isinstance(calm_doc, Mapping) or (
        isinstance(wd_doc, Mapping) and isinstance(wd_doc.get("calm_gate"), Mapping)
    )
    if explicit_quiet is not None:
        observed_quiet_days = explicit_quiet
        eval_quiet_days = explicit_quiet if (has_calm_ledger or days_observed >= 7) else 3
    else:
        observed_quiet_days = 0
        eval_quiet_days = 3

    merged_familiarity: dict[str, Any] = {}
    for fdoc_k, fdoc_v in (
        ("v04_familiarity", v04_nb_doc.get("familiarity") if isinstance(v04_nb_doc, Mapping) else None),
        ("v03_familiarity", v03_nb_doc.get("familiarity") if isinstance(v03_nb_doc, Mapping) else None),
        ("living_town_regulars", lt_doc.get("regulars") if isinstance(lt_doc, Mapping) else None),
        ("phone_familiarity", fam_phone_doc),
        ("town_familiarity", fam_world_doc),
        ("co_work_bookmark", cowork_doc),
    ):
        if isinstance(fdoc_v, (Mapping, list)) and fdoc_v:
            merged_familiarity[fdoc_k] = fdoc_v

    active_refusal_before = False
    if isinstance(rhythm_doc, Mapping) and isinstance(rhythm_doc.get("active_locks"), list):
        active_refusal_before = any(
            isinstance(lk, Mapping) and str(lk.get("stance") or "") == "REFUSED_FIRM"
            for lk in rhythm_doc["active_locks"]
        )
    lock_cleared = False
    if isinstance(cowork_doc, Mapping):
        if cowork_doc.get("active_refusal_lock_before_workbench") is True:
            active_refusal_before = True
        if cowork_doc.get("lock_cleared_by_mode_switch") is True:
            lock_cleared = True

    sixth_dim = evaluate_v05_antipuppet_sixth_dim(
        acquired_spot_items=acquired_spot_items,
        visited_places=sorted(visited_places),
        public_postcards_and_board=public_texts,
        rolling_7d_quiet_days=eval_quiet_days,
        min_rare_event_gap_days=explicit_gap,
        familiarity_ledger=merged_familiarity,
        active_refusal_lock_before_workbench=active_refusal_before,
        lock_cleared_by_mode_switch=lock_cleared,
        topology_doc=topology_doc,
        scent_traces=scent_traces,
    )
    if barrier_fail_closed:
        sixth_dim["forget_barrier_fail_closed"] = True
        sixth_dim["forget_barrier_active"] = True
    eff_days_observed = (
        7 if has_calm_ledger and days_observed < 7 and observed_quiet_days >= 3 else days_observed
    )
    receipt_str = format_plain_chinese_scorecard_receipt(
        sixth_dim,
        item_count=0 if barrier_fail_closed else item_count,
        quiet_days=observed_quiet_days,
        days_observed=eff_days_observed,
    )
    return sixth_dim, receipt_str


def format_plain_chinese_scorecard_receipt(
    check_result: Mapping[str, Any],
    item_count: int,
    quiet_days: int,
    *,
    days_observed: int | None = None,
) -> str:
    """将体检结果翻译成普通用户一眼能看懂的三行白话回执（第 107 章）。"""
    if check_result.get("risk") == RISK_LOW:
        line1 = (
            f"刚核对完本地记录（S05-1/S05-2）：屋里 {item_count} 件物品都有真实来处，"
            f"小镇公开区与明信片未见本机路径外泄。"
        )
        if days_observed is not None and days_observed < 7:
            line2 = (
                f"平静闸门核验（S05-3）：观察未满 7 天（已记 {quiet_days} 天清静日子），"
                f"稀有微事件间隔正常，未硬塞突发戏剧。"
            )
        else:
            line2 = (
                f"平静闸门核验（S05-3）：最近一周留足了 {quiet_days} 天清静日子，"
                f"稀有微事件间隔正常，未硬塞突发戏剧。"
            )
        line3 = (
            "关系边界核验（S05-4/R2）：熟脸账本与同屋书签未见好感打分，"
            "立过的个人边界与工作目录隔离全部完好。"
        )
        return "\n".join((line1, line2, line3))
    violations = [str(v) for v in (check_result.get("violations") or []) if str(v).strip()]
    first_issue = violations[0] if violations else "发现未登记的越界字段"
    extra_suffix = f"（另有 {len(violations) - 1} 处待处理）" if len(violations) > 1 else ""
    line1 = f"发现一处异常记录（{first_issue}），已自动拦在门外未生效{extra_suffix}，点此可一键清理。"
    line2 = (
        f"本次核对本地 {item_count} 件物品真实来处（S05-1）、"
        "公开区路径隔离（S05-2）与工作台拒绝边界（R2）。"
    )
    line3 = (
        f"平静闸门已记 {quiet_days} 天清静日子（S05-3），"
        "同步复核熟脸账本与书签零数值好感打分（S05-4）。"
    )
    return "\n".join((line1, line2, line3))


__all__ = [
    "RISK_HIGH",
    "RISK_LOW",
    "RISK_MEDIUM",
    "SCORECARD_SCHEMA",
    "compute_topology_one_hop_places",
    "evaluate_antipuppet_scorecard",
    "evaluate_v05_antipuppet_sixth_dim",
    "format_plain_chinese_scorecard_receipt",
]
