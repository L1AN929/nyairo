#!/usr/bin/env python3
"""HTTP 视图与动作闸门封装：``/api/phone/v03/ecology``（v3.0 经济独立 / 生病自愈 / 现实桥梁）。

职责边界：
1. ``read_v03_ecology_view``：
   - 100% 零磁盘写入（零新建目录、零临时文件、零 mtime 变动）；
   - 按 ``has_subject_capability`` 严格区分 ``"her_private"`` 与 ``"partner_default"`` 视角，
     伴侣默认视角自动脱敏未共享攒钱目标、私密权衡草稿与内部备注。
2. ``mutate_v03_ecology_view``：
   - 逐 ``action`` 严格执行允许字段白名单，任何多余未知字段、伪造身份字段或空白外籍字段一律返回
     ``(400, {"ok": False, ..., "reason_code": "INVALID_FIELDS"})``；
   - 严格隔离 ``actor_side``：``"partner"`` 允许 ``offer_stipend``、``withdraw_stipend``、
     ``offer_sick_care``、``push_external_fact``、``ack_outbound_read``、``configure_outbound_quota``，
     越权调用主体专属动作一律返回 ``(403, {"ok": False, ..., "reason_code": "FORBIDDEN_ACTOR_SIDE"})``。
"""

from __future__ import annotations

import copy
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Optional

REPO_ROOT = Path(__file__).resolve().parents[2]
_WORLD_SCRIPTS = REPO_ROOT / "components" / "world" / "scripts"
_LIFE_SCRIPTS = REPO_ROOT / "components" / "life" / "scripts"
for _entry in (str(REPO_ROOT), str(_WORLD_SCRIPTS), str(_LIFE_SCRIPTS)):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

from components.life.scripts import v02_representation_lease_forget as _rlf
from components.world.scripts import v03_economy_illness_bridge as bridge
from components.world.scripts import v03_reality_gateway as reality_gateway
from components.world.scripts import v05_town_livelihood as town_livelihood

V03_ECOLOGY_SCHEMA = "phone.v03.ecology.v1"

COMMON_COMMAND_FIELDS: frozenset[str] = frozenset({
    "action",
    "operation_key",
    "intent_fingerprint",
    "expected_revision",
})

ACTION_ALLOWED_FIELDS: dict[str, frozenset[str]] = {
    # Module A: Economy & Independent Consumption (Ch. 04 + ADR-039)
    "complete_independent_work": COMMON_COMMAND_FIELDS | frozenset({
        "job_kind",
        "work_ref",
        "amount_cents",
        "title",
        "hours_spent",
        "private_note",
    }),
    "configure_living_floor": COMMON_COMMAND_FIELDS | frozenset({
        "living_floor_cents",
    }),
    "set_savings_goal": COMMON_COMMAND_FIELDS | frozenset({
        "goal_id",
        "item_title",
        "target_cents",
        "allocated_cents",
        "category",
        "shared_with_partner",
        "private_note",
        "gave_up_item",
        "saved_cents",
    }),
    "deliberate_purchase": COMMON_COMMAND_FIELDS | frozenset({
        "item_title",
        "price_cents",
        "verdict",
        "goal_id",
        "commit_spend",
        "shared_with_partner",
        "private_note",
    }),
    "offer_stipend": COMMON_COMMAND_FIELDS | frozenset({
        "amount_cents",
        "note",
        "context_tag",
    }),
    "withdraw_stipend": COMMON_COMMAND_FIELDS | frozenset({
        "escrow_id",
        "stipend_id",
    }),
    "decide_stipend": COMMON_COMMAND_FIELDS | frozenset({
        "escrow_id",
        "decision",
        "reason_note",
        "private_note",
    }),
    "spend_from_stipend": COMMON_COMMAND_FIELDS | frozenset({
        "item_title",
        "amount_cents",
        "note",
        "shared_with_partner",
    }),
    "offer_item_gift": COMMON_COMMAND_FIELDS | frozenset({
        "item_label_cn",
        "item_kind",
        "estimated_jpy",
        "target_zone_id",
        "note",
        "context_tag",
    }),
    "withdraw_item_gift": COMMON_COMMAND_FIELDS | frozenset({
        "gift_id",
    }),
    "decide_item_gift": COMMON_COMMAND_FIELDS | frozenset({
        "gift_id",
        "decision",
        "note",
        "private_note",
    }),
    # Module B: Embodied Strain & Multi-Day Illness Self-Healing (Ch. 05 + ADR-041)
    "record_strain_or_rest": COMMON_COMMAND_FIELDS | frozenset({
        "event_kind",
        "intensity",
        "duration_hours",
        "unchanged_damp_clothes",
        "private_note",
    }),
    "advance_illness_recovery": COMMON_COMMAND_FIELDS | frozenset({
        "target_now_iso",
        "rest_mode",
    }),
    "offer_sick_care": COMMON_COMMAND_FIELDS | frozenset({
        "care_kind",
        "note",
    }),
    # Module C: Reality Bridge ExternalClaim & Outbound Gate (Ch. 09-11 + ADR-043)
    "push_external_fact": COMMON_COMMAND_FIELDS | frozenset({
        "category",
        "source",
        "summary",
        "raw_quote",
        "observed_at",
        "valid_until",
        "truth",
        "provenance",
        "payload_ref",
    }),
    "configure_outbound_quota": COMMON_COMMAND_FIELDS | frozenset({
        "daily_proactive_quota",
        "daily_proactive_cap",
        "weekly_proactive_cap",
        "monthly_letter_cap",
        "daily_max_messages",
        "daily_max",
        "daily_limit",
        "desktop_note_weekly_cap",
        "min_outbound_interval_hours",
        "quiet_start_hhmm",
        "quiet_end_hhmm",
        "quiet_hours_start",
        "quiet_hours_end",
        "backoff_streak_limit",
        "enabled_channels",
    }),
    "send_contextual_reply": COMMON_COMMAND_FIELDS | frozenset({
        "reply_kind",
        "channel",
        "text",
        "conversation_ref",
        "reminder_ref",
    }),
    "attempt_proactive_outbound": COMMON_COMMAND_FIELDS | frozenset({
        "channel",
        "text",
        "reason_kind",
        "recipient_ref",
        "simulated_transport_outcome",
        "privacy_class",
        "provenance_refs",
        "private_note",
    }),
    "reconcile_outbound": COMMON_COMMAND_FIELDS | frozenset({
        "outbound_id",
        "target_operation_key",
        "resolution",
    }),
    "ack_outbound_read": COMMON_COMMAND_FIELDS | frozenset({
        "outbound_id",
        "record_id",
        "note_id",
        "id",
    }),
    "withdraw_expired_outbound": COMMON_COMMAND_FIELDS,
    # Module D: Sandboxed Reality Gateway (Ch.09-11 live weather, RSS, calendar brief)
    "configure_reality_gateway": COMMON_COMMAND_FIELDS | frozenset({
        "enabled",
        "weather_city",
        "rss_feeds",
        "rss_cooldown_minutes",
    }),
    "sync_live_weather": COMMON_COMMAND_FIELDS | frozenset({
        "weather_city",
        "allow_once",
    }),
    "sync_rss_feed": COMMON_COMMAND_FIELDS | frozenset({
        "feed_id",
        "feed_url",
        "url",
        "label_cn",
        "force",
        "allow_once",
    }),
    "push_calendar_brief": COMMON_COMMAND_FIELDS | frozenset({
        "items",
    }),
    # Module E: Ch.129 Three Gentle Livelihoods & Four Non-Coin Town Courtesies
    "settle_booklet_royalty": COMMON_COMMAND_FIELDS | frozenset({
        "booklet_id",
        "version_count",
        "booklet_title_cn",
        "title_cn",
    }),
    "consign_or_collect_bookstore_card": COMMON_COMMAND_FIELDS | frozenset({
        "op",
        "card_id",
        "title_cn",
        "greeting_cn",
        "weather",
    }),
    "trade_in_idle_item": COMMON_COMMAND_FIELDS | frozenset({
        "item_id",
        "title_cn",
        "original_price_cents",
    }),
    "grant_or_redeem_town_courtesy": COMMON_COMMAND_FIELDS | frozenset({
        "op",
        "courtesy_kind",
        "regular_id",
        "item_title_cn",
        "target_id",
        "courtesy_id",
    }),
}

PARTNER_ALLOWED_ACTIONS: frozenset[str] = frozenset({
    "offer_stipend",
    "withdraw_stipend",
    "offer_item_gift",
    "withdraw_item_gift",
    "offer_sick_care",
    "push_external_fact",
    "ack_outbound_read",
    "configure_outbound_quota",
    "configure_reality_gateway",
    "sync_live_weather",
    "sync_rss_feed",
    "push_calendar_brief",
    "grant_or_redeem_town_courtesy",
})

SUBJECT_ALLOWED_ACTIONS: frozenset[str] = frozenset({
    "complete_independent_work",
    "configure_living_floor",
    "set_savings_goal",
    "deliberate_purchase",
    "decide_stipend",
    "spend_from_stipend",
    "decide_item_gift",
    "record_strain_or_rest",
    "advance_illness_recovery",
    "push_external_fact",
    "configure_outbound_quota",
    "send_contextual_reply",
    "attempt_proactive_outbound",
    "reconcile_outbound",
    "withdraw_expired_outbound",
    "settle_booklet_royalty",
    "consign_or_collect_bookstore_card",
    "trade_in_idle_item",
    "grant_or_redeem_town_courtesy",
})


def _error_response(
    status_code: int,
    reason_code: str,
    *,
    details: Optional[Mapping[str, Any]] = None,
) -> tuple[int, dict[str, Any]]:
    body: dict[str, Any] = {
        "ok": False,
        "status": "rejected",
        "command_status": "REJECTED",
        "schema": V03_ECOLOGY_SCHEMA,
        "reason_code": str(reason_code),
        "llm_calls": 0,
    }
    if details:
        body.update(dict(details))
    return int(status_code), body


def _apply_forget_barrier(
    envelope: Mapping[str, Any],
    barrier: Mapping[str, Any],
) -> dict[str, Any]:
    """Filter economy, illness, and reality-bridge collections through the zero-write forget barrier."""
    out = copy.deepcopy(dict(envelope))
    data = out.get("data")
    if not isinstance(data, dict):
        return out
    fail_closed = bool(barrier.get("fail_closed"))

    eco = data.get("economy")
    if isinstance(eco, dict):
        for eco_list in (
            "savings_goals",
            "budget_deliberations",
            "partner_stipend_escrow",
            "item_gift_escrow",
            "ledger_entries",
        ):
            if isinstance(eco.get(eco_list), list):
                eco[eco_list] = _rlf.filter_collection_by_barrier(eco[eco_list], barrier)
        if isinstance(eco.get("item_gift_escrow"), list) and "item_gift_escrow_pending_count" in eco:
            eco["item_gift_escrow_pending_count"] = sum(
                1
                for item in eco["item_gift_escrow"]
                if isinstance(item, Mapping)
                and str(item.get("status") or "").strip().lower() in ("offered", "pending")
            )

    ill = data.get("illness")
    if isinstance(ill, dict):
        for ill_list in ("strain_events", "archived_episodes", "recovery_supports", "care_logs"):
            if isinstance(ill.get(ill_list), list):
                ill[ill_list] = _rlf.filter_collection_by_barrier(ill[ill_list], barrier)
        ep_id = ill.get("episode_id")
        if fail_closed or (isinstance(ep_id, str) and ep_id.strip() and _rlf.is_entity_forget_blocked(ill, barrier)):
            ill["episode_id"] = None
            ill["episode_origin"] = None
            ill["episode_opened_at"] = None
            if isinstance(ill.get("strain_events"), list):
                ill["strain_events"] = []
            if isinstance(ill.get("archived_episodes"), list):
                ill["archived_episodes"] = []

    rb = data.get("reality_bridge")
    if isinstance(rb, dict):
        for rb_list in ("external_claims", "slow_letters"):
            if isinstance(rb.get(rb_list), list):
                rb[rb_list] = _rlf.filter_collection_by_barrier(rb[rb_list], barrier)
        og = rb.get("outbound_gate")
        if isinstance(og, dict):
            for og_list in ("outbound_records", "contextual_replies"):
                if isinstance(og.get(og_list), list):
                    og[og_list] = _rlf.filter_collection_by_barrier(og[og_list], barrier)

    tl = data.get("town_livelihood")
    if isinstance(tl, dict):
        for tl_list in ("royalty_payouts", "consignments", "trade_ins", "town_courtesies"):
            if isinstance(tl.get(tl_list), list):
                tl[tl_list] = _rlf.filter_collection_by_barrier(tl[tl_list], barrier)
        if fail_closed:
            tl["barrier_fail_closed"] = True
        if isinstance(tl.get("summary"), dict):
            r_sum = sum(
                int(x.get("amount_cents") or 0)
                for x in (tl.get("royalty_payouts") or [])
                if isinstance(x, Mapping)
            )
            c_sum = sum(
                int(x.get("amount_cents") or 0)
                for x in (tl.get("consignments") or [])
                if isinstance(x, Mapping)
            )
            t_sum = sum(
                int(x.get("amount_cents") or 0)
                for x in (tl.get("trade_ins") or [])
                if isinstance(x, Mapping)
            )
            k_cnt = sum(
                1
                for x in (tl.get("town_courtesies") or [])
                if isinstance(x, Mapping)
                and str(x.get("effective_status") or x.get("status") or "") == "active"
                and int(x.get("remaining_uses") or 0) > 0
            )
            tl["summary"] = {
                "royalty_total_cents": r_sum,
                "consignment_total_cents": c_sum,
                "trade_in_total_cents": t_sum,
                "total_gentle_earned_cents": r_sum + c_sum + t_sum,
                "active_courtesies_count": k_cnt,
            }

    return out


def read_v03_ecology_view(
    day_root: Path,
    *,
    has_subject_capability: bool = False,
    now_iso: str | None = None,
) -> tuple[int, dict[str, Any]]:
    """Read v0.3/v3.0 ecology projection with 100% zero disk writes and unified forget barrier enforcement."""
    try:
        barrier = _rlf.load_unified_forget_barrier_readonly(day_root)
        envelope = _apply_forget_barrier(
            bridge.project_v03_ecology(
                Path(day_root),
                has_subject_capability=bool(has_subject_capability),
                now_iso=now_iso,
            ),
            barrier,
        )
        if isinstance(envelope.get("data"), dict):
            envelope["data"]["reality_gateway"] = reality_gateway.project_reality_gateway_zero_write(Path(day_root))
        return 200, envelope
    except bridge.V03EcologyError as exc:
        return _error_response(exc.status_code, exc.reason_code, details=exc.details)


def mutate_v03_ecology_view(
    day_root: Path,
    payload: Mapping[str, Any],
    *,
    actor_side: str,
    now_iso: str | None = None,
) -> tuple[int, dict[str, Any]]:
    """Validate strict field whitelist & actor_side RBAC, then apply one ecology command."""
    if not isinstance(payload, Mapping):
        return _error_response(400, "INVALID_FIELDS", details={"invalid_fields": ["<root>"]})

    # 1. Detect blank/non-string field names immediately
    bad_key_names = [str(k) for k in payload.keys() if not isinstance(k, str) or not k.strip()]
    if bad_key_names:
        return _error_response(400, "INVALID_FIELDS", details={"invalid_fields": bad_key_names})

    raw_action = payload.get("action")
    if not isinstance(raw_action, str) or not raw_action.strip():
        return _error_response(400, "INVALID_ACTION")
    action = raw_action.strip()

    if action not in ACTION_ALLOWED_FIELDS:
        return _error_response(400, "INVALID_ACTION", details={"action": action})

    # 2. Strict per-action field whitelist (extra unknown fields, mood_delta, or empty foreign/optional strings -> 400 INVALID_FIELDS)
    allowed_keys = ACTION_ALLOWED_FIELDS[action]
    invalid_fields: list[str] = []
    mood_smuggle = False
    for key, val in payload.items():
        if key.strip().lower() in bridge.FORBIDDEN_MOOD_KEYS:
            mood_smuggle = True
        if key not in allowed_keys:
            invalid_fields.append(key)
            continue
        if key == "enabled_channels" and isinstance(val, list):
            continue
        if action == "configure_reality_gateway":
            if key == "rss_feeds" and isinstance(val, list):
                continue
            if key == "weather_city" and isinstance(val, str):
                continue
        if action == "push_calendar_brief" and key == "items" and isinstance(val, list):
            continue
        if val is None or (isinstance(val, str) and not val.strip()) or val in ([], {}):
            invalid_fields.append(key)

    if invalid_fields:
        extra_meta: dict[str, Any] = {"invalid_fields": sorted(set(invalid_fields))}
        if mood_smuggle:
            extra_meta["mood_delta_forbidden"] = True
        return _error_response(400, "INVALID_FIELDS", details=extra_meta)

    # 3. Strict actor_side authorization gate (403 FORBIDDEN_ACTOR_SIDE)
    if not isinstance(actor_side, str):
        return _error_response(403, "FORBIDDEN_ACTOR_SIDE")
    norm_actor = actor_side.strip().lower()
    if norm_actor == "partner":
        if action not in PARTNER_ALLOWED_ACTIONS:
            return _error_response(
                403,
                "FORBIDDEN_ACTOR_SIDE",
                details={"actor_side": "partner", "action": action},
            )
    elif norm_actor in {"subject", "her"}:
        if action not in SUBJECT_ALLOWED_ACTIONS:
            return _error_response(
                403,
                "FORBIDDEN_ACTOR_SIDE",
                details={"actor_side": norm_actor, "action": action},
            )
        norm_actor = "subject"
    else:
        return _error_response(
            403,
            "FORBIDDEN_ACTOR_SIDE",
            details={"actor_side": actor_side, "action": action},
        )

    # 4. Dispatch into domain engine
    if action in {"configure_reality_gateway", "sync_live_weather", "sync_rss_feed", "push_calendar_brief"}:
        try:
            if action == "configure_reality_gateway":
                gw_state = reality_gateway.configure_reality_gateway(Path(day_root), payload, now_iso=now_iso)
            elif action == "sync_live_weather":
                gw_state = reality_gateway.sync_live_weather(Path(day_root), payload, now_iso=now_iso)
            elif action == "sync_rss_feed":
                gw_state = reality_gateway.sync_rss_feed(Path(day_root), payload, now_iso=now_iso)
            else:
                gw_state = reality_gateway.push_calendar_brief(Path(day_root), payload, now_iso=now_iso)
            _, view_env = read_v03_ecology_view(
                Path(day_root),
                has_subject_capability=(norm_actor == "subject"),
                now_iso=now_iso,
            )
            if isinstance(view_env.get("data"), dict):
                view_env["data"]["reality_gateway"] = gw_state
            view_env["action"] = action
            view_env["command_status"] = "APPLIED"
            return 200, view_env
        except reality_gateway.RealityGatewayError as exc:
            return _error_response(exc.status_code, exc.reason_code, details=exc.details)
        except bridge.V03EcologyError as exc:
            return _error_response(exc.status_code, exc.reason_code, details=exc.details)

    if action in {
        "settle_booklet_royalty",
        "consign_or_collect_bookstore_card",
        "trade_in_idle_item",
        "grant_or_redeem_town_courtesy",
    }:
        try:
            root_p = Path(day_root)
            pre_eco_state, pre_eco_reason = bridge.read_stored_ecology_zero_write(root_p)
            if pre_eco_reason == "V03_ECOLOGY_STATE_SYMLINK":
                return _error_response(403, "SYMLINK_PATH_FORBIDDEN")
            if pre_eco_reason is not None:
                return _error_response(409, pre_eco_reason)
            if payload.get("expected_revision") is not None:
                raw_exp_rev = payload.get("expected_revision")
                if isinstance(raw_exp_rev, bool) or not isinstance(raw_exp_rev, int) or raw_exp_rev < 0:
                    return _error_response(400, "INVALID_INT:expected_revision")
                cur_eco_rev = int(pre_eco_state.get("revision") or 0)
                if raw_exp_rev != cur_eco_rev:
                    return _error_response(
                        409,
                        "REVISION_CONFLICT",
                        details={"expected_revision": raw_exp_rev, "actual_revision": cur_eco_rev},
                    )

            op_key_val = str(payload["operation_key"]) if payload.get("operation_key") is not None else None
            fp_val = str(payload["intent_fingerprint"]) if payload.get("intent_fingerprint") is not None else None

            if action == "settle_booklet_royalty":
                liv_res = town_livelihood.settle_finished_booklet_royalty(
                    root_p,
                    booklet_id=payload.get("booklet_id"),  # type: ignore[arg-type]
                    version_count=payload.get("version_count"),  # type: ignore[arg-type]
                    booklet_title_cn=str(payload.get("booklet_title_cn") or payload.get("title_cn") or ""),
                    operation_key=op_key_val,
                    intent_fingerprint=fp_val,
                    now_iso=now_iso,
                )
                amt = int(liv_res.get("amount_cents") or 0)
                credit_res = None
                if amt > 0:
                    credit_res = bridge.credit_town_livelihood_cents(
                        root_p,
                        source_kind="booklet_royalty",
                        ref_id=str(liv_res.get("booklet_id") or payload.get("booklet_id")),
                        amount_cents=amt,
                        title_cn=str(liv_res.get("booklet_title_cn") or payload.get("booklet_id") or "稿酬"),
                        operation_key=op_key_val,
                        now_iso=now_iso,
                    )
            elif action == "consign_or_collect_bookstore_card":
                liv_res = town_livelihood.consign_or_collect_bookstore_card(
                    root_p,
                    op=payload.get("op"),  # type: ignore[arg-type]
                    card_id=payload.get("card_id"),  # type: ignore[arg-type]
                    title_cn=str(payload.get("title_cn") or payload.get("greeting_cn") or ""),
                    weather=str(payload.get("weather") or "clear"),
                    operation_key=op_key_val,
                    intent_fingerprint=fp_val,
                    now_iso=now_iso,
                )
                amt = int(liv_res.get("amount_cents") or 0)
                credit_res = None
                if amt > 0:
                    credit_res = bridge.credit_town_livelihood_cents(
                        root_p,
                        source_kind="bookstore_consignment",
                        ref_id=str(liv_res.get("card_id") or payload.get("card_id")),
                        amount_cents=amt,
                        title_cn=str(liv_res.get("title_cn") or payload.get("card_id") or "书店寄卖"),
                        operation_key=op_key_val,
                        now_iso=now_iso,
                    )
            elif action == "trade_in_idle_item":
                liv_res = town_livelihood.trade_in_idle_item(
                    root_p,
                    item_id=payload.get("item_id"),  # type: ignore[arg-type]
                    title_cn=payload.get("title_cn"),  # type: ignore[arg-type]
                    original_price_cents=payload.get("original_price_cents"),  # type: ignore[arg-type]
                    operation_key=op_key_val,
                    intent_fingerprint=fp_val,
                    now_iso=now_iso,
                )
                amt = int(liv_res.get("amount_cents") or 0)
                credit_res = None
                if amt > 0:
                    credit_res = bridge.credit_town_livelihood_cents(
                        root_p,
                        source_kind="idle_item_trade_in",
                        ref_id=str(liv_res.get("item_id") or payload.get("item_id")),
                        amount_cents=amt,
                        title_cn=str(liv_res.get("title_cn") or payload.get("item_id") or "旧物回流"),
                        operation_key=op_key_val,
                        now_iso=now_iso,
                    )
            else:
                liv_res = town_livelihood.grant_or_redeem_town_courtesy(
                    root_p,
                    op=payload.get("op"),  # type: ignore[arg-type]
                    courtesy_kind=str(payload.get("courtesy_kind") or ""),
                    regular_id=str(payload.get("regular_id") or ""),
                    item_title_cn=str(payload.get("item_title_cn") or ""),
                    target_id=str(payload.get("target_id") or payload.get("courtesy_id") or ""),
                    operation_key=op_key_val,
                    intent_fingerprint=fp_val,
                    now_iso=now_iso,
                )
                credit_res = None

            is_dup = bool(liv_res.get("idempotent_replay"))
            cmd_status = "DUPLICATE" if is_dup else "APPLIED"
            receipt_out: dict[str, Any] = copy.deepcopy(dict(liv_res))
            receipt_out["action"] = action
            receipt_out["actor_side"] = norm_actor
            receipt_out["outcome"] = cmd_status
            if isinstance(credit_res, Mapping):
                receipt_out["credited_cents"] = int(credit_res.get("credited_cents") or 0)
                receipt_out["settlement_transaction_id"] = credit_res.get("settlement_transaction_id")
                receipt_out["wallet_cents"] = int(credit_res.get("wallet_cents") or 0)
            else:
                receipt_out["credited_cents"] = 0

            _, view_env = read_v03_ecology_view(
                root_p,
                has_subject_capability=(norm_actor == "subject"),
                now_iso=now_iso,
            )
            view_env["read_only"] = False
            view_env["action"] = action
            view_env["command_status"] = cmd_status
            view_env["receipt"] = receipt_out
            return 200, view_env
        except town_livelihood.TownLivelihoodError as exc:
            return _error_response(exc.status_code, exc.reason_code, details=exc.details)
        except bridge.V03EcologyError as exc:
            return _error_response(exc.status_code, exc.reason_code, details=exc.details)

    try:
        result = bridge.apply_v03_ecology_command(
            Path(day_root),
            payload,
            actor_side=norm_actor,
            now_iso=now_iso,
        )
        if isinstance(result.get("data"), dict):
            result["data"]["reality_gateway"] = reality_gateway.project_reality_gateway_zero_write(Path(day_root))
        return 200, result
    except bridge.V03EcologyError as exc:
        return _error_response(exc.status_code, exc.reason_code, details=exc.details)


__all__ = [
    "ACTION_ALLOWED_FIELDS",
    "PARTNER_ALLOWED_ACTIONS",
    "SUBJECT_ALLOWED_ACTIONS",
    "V03_ECOLOGY_SCHEMA",
    "mutate_v03_ecology_view",
    "read_v03_ecology_view",
]
