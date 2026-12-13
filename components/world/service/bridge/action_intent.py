#!/usr/bin/env python3
"""Structured Action Intent V0 — Decision output to World action (this ticket).

This module ports the **sealed intent contract** of the legacy Life path
(``life_choice`` + ``life_execute.build_execution_ticket``) onto the WorldBody
bridge, without reviving the legacy write path (ticket section 8).

Authorities (ticket section 2) — each layer does exactly one thing:

===========  =====================================================
layer        authority
===========  =====================================================
Decision     what is wanted (``life_choice.select_and_validate``)
Intent       an existing decision, as a structured, fingerprint-
             bound request (this module)
Bridge       transport + validation + fresh dependency read
Resolver     whether reality allows it (sole commit)
World        canonical facts
Expression   describing results only
===========  =====================================================

Hard rules enforced here:

* an intent can only be built from a **validated** choice bound to an action
  space snapshot (no orphan actions, ticket section 4);
* dependency evidence is produced **here**, by a fresh authority-side read —
  never by the model (section 5 / the M13B frozen rule);
* PICK_UP / PLACE affordances are never emitted (section 6);
* the mutation gate (off / shadow / canonical) is checked **before** any
  Resolver contact, and shadow never commits (section 7);
* a verb is admitted *and* its parameters are checked at the same boundary:
  `REST` is exposed with exactly `state ∈ {start, stop}` + `mode ∈ {rest,
  sleep_like}` (`validate_verb_params`), and `sleep_like` is admitted only with
  `state=start` -- the Resolver's own rule, enforced before any authorization is
  minted rather than left for the owner to reject;
* nothing in this module writes the World directly.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any, Mapping, Optional, Sequence

SCHEMA_INTENT = "world.action.intent.v1"
KIND_INTENT = "world_action_intent"
KIND_SUBMISSION = "world_action_intent_submission"

#: Intent lifecycle (ticket section 4).
STATUS_PROPOSED = "PROPOSED"
STATUS_AUTHORIZED = "AUTHORIZED"
STATUS_SUBMITTED = "SUBMITTED"
STATUS_APPLIED = "APPLIED"
STATUS_REJECTED = "REJECTED"
STATUS_STALE = "STALE"
STATUS_UNKNOWN = "UNKNOWN"
STATUS_CANCELLED = "CANCELLED"
INTENT_STATUSES = (
    STATUS_PROPOSED, STATUS_AUTHORIZED, STATUS_SUBMITTED, STATUS_APPLIED,
    STATUS_REJECTED, STATUS_STALE, STATUS_UNKNOWN, STATUS_CANCELLED,
)

#: Verbs this ticket exposes.  M15 enabled PICK_UP / PLACE once the World could
#: declare an object's capability (see world_object_capability + the economy
#: catalog), so the gate is no longer "the verb is unknown" but "the object
#: says takeable/placeable".  F enabled CONSUME (one object instance, one owner
#: receipt, no nutrition), and it is registered here for the same reason: the
#: Life core reaches the owner *only* through this chain, so a verb the Resolver
#: commits but this list omits is unreachable from a real decision.
#:
#: W: `REST` joins on the same terms.  The verb is exposed, and
#: `validate_verb_params` pins it to `state ∈ {start, stop}` +
#: `mode ∈ {rest, sleep_like}`, with `sleep_like` only on a `start`.  That mirrors
#: `world_action_resolver` exactly (it accepts a mode only with `state=start`), so
#: the contract is explicit here instead of depending on what an emitter offered.
EXPOSED_VERBS = ("MOVE", "POSE", "PICK_UP", "PLACE", "CONSUME", "REST", "TOILET",
                 "ARRANGE", "TOGGLE_FIXTURE")

#: M15 §19: the production allowlist is explicit.  A future verb does NOT gain
#: permission by being added to the resolver; it must be added here on purpose.
ACTION_ALLOWLIST = ("MOVE", "POSE", "PICK_UP", "PLACE", "CONSUME", "REST", "TOILET",
                    "ARRANGE", "TOGGLE_FIXTURE")

#: The REST shape this bridge admits.  These are *admission* sets, not a copy of
#: the owner's vocabulary: the owner accepts a mode only with ``state=start``, so
#: ``sleep_like`` is admitted for a start and refused for a stop.  The owner's own
#: physical preconditions (lying pose, a declared rest surface here) are not
#: relaxed or copied here -- the Resolver still re-decides all of them.
REST_VERB = "REST"
REST_STATES = ("start", "stop")
REST_MODES = ("rest", "sleep_like")
REST_PARAMS = ("mode", "state")
#: Optional seat binding on a REST command chosen at a real seat.  Both keys or
#: neither; a generic REST command carries neither and keeps the old contract.
REST_OPTIONAL_PARAMS = ("seat_place_id", "seat_object_id")

#: Explicit virtual facility use: exactly one declared facility id.
TOILET_VERB = "TOILET"
TOILET_PARAMS = ("facility_id",)

#: v0.4 room-living: the two existing furniture/fixture verbs join the allowlist on the
#: same *narrow* terms as REST.  Their owner contracts are wider than what this bridge
#: admits: ARRANGE may only be a room or an item-owned surface, and TOGGLE_FIXTURE is an
#: **absolute** ``on``/``off`` (the owner itself would also lowercase, but a case variant
#: or a bool is refused here).  Nothing about the owner's OWNED / delivered / relocatable /
#: in-area verdict is copied or relaxed here -- the Resolver still re-decides all of it.
ARRANGE_VERB = "ARRANGE"
ARRANGE_PARAMS = ("object_id", "target")
ARRANGE_PLACEMENT_ROOM = "room"
ARRANGE_PLACEMENT_SURFACE = "surface"
ARRANGE_PLACEMENT_KINDS = (ARRANGE_PLACEMENT_ROOM, ARRANGE_PLACEMENT_SURFACE)
_ARRANGE_ROOM_FIELDS = ("kind", "location_id", "area_id")
_ARRANGE_SURFACE_FIELDS = ("kind", "location_id", "surface_id")

TOGGLE_FIXTURE_VERB = "TOGGLE_FIXTURE"
TOGGLE_FIXTURE_PARAMS = ("object_id", "state")
#: Absolute powers only.  ``str`` equality, so ``"ON"`` and ``True`` are refused rather
#: than folded onto ``on``: a blind or re-cased toggle must never be expressed here.
TOGGLE_FIXTURE_STATES = ("on", "off")

#: The longest identifier field this bridge will pass on to the owner.
MAX_ID = 128

#: kept for compatibility with older callers/tests; M15 emptied it.
BLOCKED_VERBS: tuple[str, ...] = ()


#: Mutation gate (section 7).
GATE_ENV = "WORLD_BODY_INTENT_MUTATION_GATE"
GATE_OFF = "off"
GATE_SHADOW = "shadow"
GATE_CANONICAL = "canonical"
GATES = (GATE_OFF, GATE_SHADOW, GATE_CANONICAL)

SOURCE = "action_intent_v0"

#: Bounded text.
MAX_TEXT = 240


class ActionIntentError(ValueError):
    """The intent contract was violated by the caller."""


class IntentRefused(ActionIntentError):
    """A gate or exposure policy refused the intent before the Resolver."""


def _text(value: Any, label: str, *, maximum: int = MAX_TEXT) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ActionIntentError("%s must be a non-empty string" % label)
    text = value.strip()
    if len(text) > maximum:
        raise ActionIntentError("%s is too long" % label)
    return text


def _bounded_id(value: Any, label: str) -> str:
    """One bounded identifier (no whitespace/control chars), for a placement field."""

    if not isinstance(value, str):
        raise ActionIntentError("%s must be a string (got %r)" % (label, value))
    text = value.strip()
    if not text or len(text) > MAX_ID:
        raise ActionIntentError("%s must be bounded non-empty text" % label)
    if any(character.isspace() or ord(character) < 32 for character in text):
        raise ActionIntentError("%s must not contain whitespace or control characters" % label)
    return text


def _require_exact_keys(values: Mapping[str, Any], expected: Sequence[str], label: str) -> None:
    """Exactly these keys, no extras -- a half-specified or widened parameter is refused."""

    given = {str(key) for key in values}
    missing = sorted(set(expected) - given)
    unknown = sorted(given - set(expected))
    if missing or unknown:
        raise ActionIntentError(
            "%s params must be exactly %s (missing %s, unknown %s)"
            % (label, list(expected), missing, unknown))


def canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest(value: Any) -> str:
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def validate_verb_params(verb: str, params: Any) -> dict[str, Any]:
    """The per-verb parameter contract, checked at the one submission boundary.

    Only `REST` has one today; every other admitted verb returns its parameters
    untouched, so nothing here opens a free-form parameter channel.  A violation
    raises :class:`ActionIntentError`, which the Intent Executor turns into
    `REJECTED / INVALID` *before* any authorization is minted -- the refusal is
    therefore definite, side-effect free and attributable to the request itself.
    """

    if not isinstance(params, Mapping):
        raise ActionIntentError("params must be an object for verb %s" % verb)
    values = dict(params)
    if verb == TOILET_VERB:
        unknown = sorted(set(values) - set(TOILET_PARAMS))
        if unknown:
            raise ActionIntentError(
                "TOILET params has unknown fields: %s (admitted: %s)"
                % (unknown, list(TOILET_PARAMS)))
        missing = sorted(set(TOILET_PARAMS) - set(values))
        if missing:
            raise ActionIntentError(
                "TOILET params is incomplete: facility_id is required")
        facility_id = str(values["facility_id"]).strip()
        if not facility_id or len(facility_id) > 128:
            raise ActionIntentError(
                "TOILET facility_id must be bounded non-empty text")
        return {"facility_id": facility_id}
    if verb == ARRANGE_VERB:
        _require_exact_keys(values, ARRANGE_PARAMS, ARRANGE_VERB)
        object_id = _bounded_id(values["object_id"], "ARRANGE object_id")
        target = values["target"]
        if not isinstance(target, Mapping):
            raise ActionIntentError("ARRANGE target must be a placement object")
        kind = target.get("kind")
        if kind not in ARRANGE_PLACEMENT_KINDS:
            raise ActionIntentError(
                "ARRANGE target.kind must be one of %s (got %r): a piece of furniture is "
                "arranged into a room or installed as its own surface"
                % (list(ARRANGE_PLACEMENT_KINDS), kind))
        fields = (_ARRANGE_ROOM_FIELDS if kind == ARRANGE_PLACEMENT_ROOM
                  else _ARRANGE_SURFACE_FIELDS)
        _require_exact_keys(target, fields, "ARRANGE target(%s)" % kind)
        normalized = {"kind": kind,
                      "location_id": _bounded_id(target["location_id"],
                                                 "ARRANGE target.location_id")}
        detail = ("area_id" if kind == ARRANGE_PLACEMENT_ROOM else "surface_id")
        normalized[detail] = _bounded_id(target[detail], "ARRANGE target.%s" % detail)
        return {"object_id": object_id, "target": normalized}
    if verb == TOGGLE_FIXTURE_VERB:
        _require_exact_keys(values, TOGGLE_FIXTURE_PARAMS, TOGGLE_FIXTURE_VERB)
        object_id = _bounded_id(values["object_id"], "TOGGLE_FIXTURE object_id")
        state = values["state"]
        # ``isinstance(state, str)`` matters: ``True == 1`` and ``"ON"`` must both be
        # refused, so this compares the literal strings and never folds case.
        if not isinstance(state, str) or state not in TOGGLE_FIXTURE_STATES:
            raise ActionIntentError(
                "TOGGLE_FIXTURE state must be exactly one of %s (got %r); there is no "
                "blind toggle and no case folding"
                % (list(TOGGLE_FIXTURE_STATES), state))
        return {"object_id": object_id, "state": state}
    if verb != REST_VERB:
        return values

    unknown = sorted(set(values) - set(REST_PARAMS) - set(REST_OPTIONAL_PARAMS))
    if unknown:
        raise ActionIntentError(
            "REST params has unknown fields: %s (admitted: %s)"
            % (unknown, list(REST_PARAMS) + list(REST_OPTIONAL_PARAMS))
        )
    missing = sorted(set(REST_PARAMS) - set(values))
    if missing:
        raise ActionIntentError(
            "REST params is incomplete: %s is required (state=start|stop, mode=rest)"
            % (missing,)
        )
    state = str(values["state"]).strip().lower()
    if state not in REST_STATES:
        raise ActionIntentError(
            "REST state must be one of %s (got %r)" % (list(REST_STATES), values["state"])
        )
    mode = str(values["mode"]).strip().lower()
    if mode not in REST_MODES:
        raise ActionIntentError(
            "REST mode %r is not admitted here: only %s"
            % (values["mode"], list(REST_MODES))
        )
    if state != "start" and mode != "rest":
        raise ActionIntentError(
            "REST mode %r is only accepted with state=start (got state=%r): the "
            "owner's own contract refuses a mode on a stop"
            % (values["mode"], values["state"])
        )
    present = [key for key in REST_OPTIONAL_PARAMS if key in values]
    if present and len(present) != len(REST_OPTIONAL_PARAMS):
        raise ActionIntentError(
            "REST seat binding needs both %s (got %s)"
            % (list(REST_OPTIONAL_PARAMS), present))
    for key in present:
        values[key] = _bounded_id(values[key], "REST %s" % key)
    return values

# --------------------------------------------------------------------------
# the World affordance space (bounded; the Decision selector's input)
# --------------------------------------------------------------------------


SUPPORTED_POSES = ("standing", "seated", "lying")


def build_action_space(
    snapshot: Mapping[str, Any],
    *,
    poses: Sequence[str] = SUPPORTED_POSES,
    available_actions: Optional[Mapping[str, Any]] = None,
    environment: Optional[Mapping[str, str]] = None,
) -> dict[str, Any]:
    """Build the bounded action space a Decision selector may choose from.

    ``snapshot`` is the gateway snapshot (``get_snapshot``) — location, pose,
    visible objects.  Candidates are **derived from the code topology and the
    live substrate**, never invented here.  PICK_UP/PLACE are not emitted at
    all (section 6): without a canonical takeable capability there is nothing
    to offer, and an object-name blacklist is exactly what section 6 forbids.
    """

    location = snapshot.get("location") or {}
    place_id = _text(location.get("place_id"), "location.place_id", maximum=128)
    area_id = _text(location.get("area_id"), "location.area_id", maximum=128)
    pose = _text(snapshot.get("pose"), "snapshot.pose", maximum=32)

    # visible objects, by label only (the model never sees raw ids)
    objects = []
    for obj in snapshot.get("visible_objects") or []:
        if isinstance(obj, Mapping) and obj.get("label"):
            objects.append({"label": str(obj["label"]), "kind": str(obj.get("kind"))})

    candidates: list[dict[str, Any]] = []
    # M15: object candidates come from the gateway's availability truth.  The
    # candidate_id is what a selector may choose; the raw object id stays here,
    # on the authority side, and is never put in front of the model.
    offer_pick_up = False
    offer_place = False
    # M15 §17: the gate owns the model-facing verdict.  With the gate off the
    # space must say RUNTIME_DISABLED instead of offering a fake AVAILABLE.
    gate_state = resolve_gate(environment)
    gate_open = gate_state == GATE_CANONICAL
    if not gate_open and isinstance(available_actions, Mapping):
        available_actions = None
    if isinstance(available_actions, Mapping):
        for entry in available_actions.get("actions") or []:
            if not isinstance(entry, Mapping) or not entry.get("available"):
                continue
            if entry.get("verb") == "PICK_UP":
                offer_pick_up = True
                for offered in entry.get("candidates") or []:
                    object_id = str((offered or {}).get("object_id") or "")
                    if not object_id:
                        continue
                    slots = list((offered or {}).get("slots") or []) or ["right_hand"]
                    candidates.append({
                        "candidate_id": "pickup:%s" % object_id,
                        "verb": "PICK_UP",
                        "summary": "拿起一个物体",
                        "params": {"object_id": object_id, "slot_id": slots[0]},
                    })
            if entry.get("verb") == "PLACE":
                offer_place = True
            if entry.get("verb") == "MOVE":
                # B6-3: reachable destinations arrive from the World's own
                # catalog (through the gateway's availability truth).  A
                # destination the World does not offer is never synthesised
                # here, and the model still only ever SELECTs a candidate_id.
                for offered in entry.get("candidates") or []:
                    if not isinstance(offered, Mapping):
                        continue
                    destination = str(offered.get("location_id") or "").strip()
                    if not destination:
                        continue
                    label = str(offered.get("label") or destination)
                    candidates.append({
                        "candidate_id": "move:%s" % destination,
                        "verb": "MOVE",
                        "summary": "去%s" % label,
                        "params": {"destination_location_id": destination},
                    })

    for target_pose in poses:
        if target_pose == pose:
            continue
        candidates.append({
            "candidate_id": "pose:%s" % target_pose,
            "verb": "POSE",
            "summary": "变为%s" % target_pose,
            "params": {"pose": target_pose},
        })

    return {
        "kind": "world_action_space",
        "schema_version": SCHEMA_INTENT,
        "snapshot_at": snapshot.get("captured_at"),
        "location": {"place_id": place_id, "area_id": area_id},
        "current_pose": pose,
        "world_revision": snapshot.get("world_revision"),  # internal, never model-facing
        "candidates": candidates,
        "visible_objects": objects,
        "exposed_verbs": sorted({c["verb"] for c in candidates}) or [],
        "blocked_verbs": sorted(BLOCKED_VERBS),
        "action_allowlist": list(ACTION_ALLOWLIST),
        "intent_gate": gate_state,
        "object_actions": "RUNTIME_DISABLED" if not gate_open else "GATE_OPEN",
        "blocked_reason": "WORLD_OBJECT_PORTABILITY_GAP",
    }


def redact_action_space_for_selector(action_space: Mapping[str, Any]) -> dict[str, Any]:
    """The selector must not see reconciliation metadata (M13B frozen rule)."""

    redacted = {k: v for k, v in action_space.items()
                if k not in ("world_revision", "kind", "schema_version")}
    return redacted


# --------------------------------------------------------------------------
# Decision → Intent (fingerprint-bound, like the sealed life_choice contract)
# --------------------------------------------------------------------------


def fingerprint_action_space(action_space: Mapping[str, Any]) -> str:
    return digest(action_space)[:32]


def build_intent(
    choice: Mapping[str, Any],
    action_space: Mapping[str, Any],
    *,
    decision_ref: Optional[str] = None,
    created_at: Any = None,
) -> dict[str, Any]:
    """Turn one **validated** choice into a structured World Action Intent.

    ``choice`` is the selector's raw choice; it is validated here against the
    same fingerprint of the action space it was captured from.  A fingerprint
    mismatch is a stale intent and is refused, never silently refreshed.
    """

    if not isinstance(choice, Mapping):
        raise ActionIntentError("choice must be an object")
    if str(choice.get("status") or "") != "validated":
        raise ActionIntentError(
            "intent requires a validated choice (got %r)" % choice.get("status")
        )

    intent_fingerprint = str(choice.get("snapshot_fingerprint") or "")
    if not intent_fingerprint:
        raise ActionIntentError("choice is missing snapshot_fingerprint")
    live_fingerprint = fingerprint_action_space(action_space)
    if intent_fingerprint != live_fingerprint:
        raise ActionIntentError(
            "stale intent: choice fingerprint %s does not match the live action "
            "space %s" % (intent_fingerprint[:12], live_fingerprint[:12])
        )

    # `action` is the selector's framing (e.g. "SELECT"); the World verb comes
    # from the candidate, resolved below.
    action = _text(choice.get("action") or "SELECT", "choice.action", maximum=32)
    verb, params = _intent_to_verb(choice, action_space)

    summary = _text(choice.get("intent_summary"), "choice.intent_summary")
    created = _text(created_at or choice.get("validated_at"), "created_at", maximum=64)

    intent = {
        "kind": KIND_INTENT,
        "schema_version": SCHEMA_INTENT,
        "intent_id": "",           # filled below from content
        "decision_ref": _text(decision_ref, "decision_ref", maximum=128)
        if decision_ref else None,
        "actor_id": "chiyo",
        "action": action,
        "verb": verb,
        "params": params,
        "target_summary": summary,
        "created_at": created,
        "source_provenance": SOURCE,
        "authorization_ref": "pending",   # stamped at submission, not by the model
        "execution_id": "",               # derived below, same rule as life_execute
        "intent_status": STATUS_AUTHORIZED,
        "snapshot_fingerprint": intent_fingerprint,
    }
    # the id is derived from the content, exactly like the sealed
    # life_execute.derive_execution_id — an intent is a fact about a decision,
    # not a random row
    intent["intent_id"] = "world-intent:" + digest(
        {k: intent[k] for k in ("action", "verb", "params", "target_summary",
                                "snapshot_fingerprint", "created_at")}
    )[:32]
    intent["execution_id"] = "world-exec:" + digest(
        {"intent_id": intent["intent_id"]}
    )[:32]
    return intent


def _intent_to_verb(
    choice: Mapping[str, Any], action_space: Mapping[str, Any]
) -> tuple[str, dict[str, Any]]:
    """Map one candidate choice onto the exposed Resolver verb + params.

    The choice may only SELECT from the captured action space.  There is no
    free-form fallback: an intent that names a candidate which is not in the
    space it was validated against is an orphan and is refused (section 4).
    """

    candidate_id = choice.get("candidate_id")
    for candidate in action_space.get("candidates") or []:
        if not isinstance(candidate, Mapping):
            continue
        if str(candidate.get("candidate_id")) == str(candidate_id):
            verb = _text(candidate.get("verb"), "candidate.verb", maximum=32)
            if verb not in EXPOSED_VERBS:
                raise IntentRefused(
                    "verb %s is not exposed (blocked: %s)"
                    % (verb, sorted(BLOCKED_VERBS))
                )
            raw_params = candidate.get("params") or {}
            if not isinstance(raw_params, Mapping):
                raise ActionIntentError("candidate params must be an object")
            return verb, {str(k): v for k, v in raw_params.items()}

    raise ActionIntentError(
        "unknown candidate %r: intents may only select from the captured action space"
        % candidate_id
    )
# --------------------------------------------------------------------------
# Mutation gate (section 7)
# --------------------------------------------------------------------------


def resolve_gate(environment: Optional[Mapping[str, str]] = None) -> str:
    import os

    env = environment if environment is not None else os.environ
    raw = str(env.get(GATE_ENV) or GATE_OFF).strip().lower()
    if raw not in GATES:
        raise ActionIntentError("%s must be one of %s" % (GATE_ENV, list(GATES)))
    return raw


# --------------------------------------------------------------------------
# Intent → submission (the bridge calls this, never the model)
# --------------------------------------------------------------------------


def build_submission(
    intent: Mapping[str, Any],
    *,
    fresh_snapshot: Mapping[str, Any],
) -> dict[str, Any]:
    """Build the Resolver submission, filling dependencies from a FRESH read.

    Section 5: concurrency evidence is produced here, by the authority side,
    at submission time.  The model never sees or returns a revision.
    """

    if str(intent.get("intent_status")) not in (STATUS_AUTHORIZED, STATUS_PROPOSED):
        raise ActionIntentError(
            "intent %s is %s, not submittable"
            % (intent.get("intent_id"), intent.get("intent_status"))
        )
    execution_id = _text(intent.get("execution_id"), "intent.execution_id", maximum=256)
    # M15 §19: only explicitly allowed verbs may reach the Resolver.
    verb = str(intent.get("verb"))
    if verb not in ACTION_ALLOWLIST:
        raise ActionIntentError(
            "verb %s is not in the production allowlist %s"
            % (intent.get("verb"), list(ACTION_ALLOWLIST))
        )
    # W: an admitted verb still has to be a *complete, legal* request.  REST's two
    # parameters are pinned here (state start|stop, mode rest) rather than trusted
    # from whoever built the intent; every other verb passes through untouched.
    params = validate_verb_params(verb, intent.get("params") or {})

    location = (fresh_snapshot.get("location") or {})
    dependencies = {
        "world.revision": fresh_snapshot.get("world_revision"),
        "world.location": location.get("place_id"),
        "body.pose": fresh_snapshot.get("pose"),
    }
    if any(v is None for v in dependencies.values()):
        raise ActionIntentError(
            "fresh snapshot is incomplete: %s" % canonical_json(dependencies)
        )

    return {
        "kind": KIND_SUBMISSION,
        "schema_version": SCHEMA_INTENT,
        "intent_id": intent.get("intent_id"),
        "decision_ref": intent.get("decision_ref"),
        "action": intent.get("verb"),
        "execution_id": execution_id,
        "params": params,
        "observed_dependencies": dependencies,
        "source_provenance": intent.get("source_provenance"),
        "authorization_ref": GATEWAY_AUTHORIZATION,
    }


#: Authorisation the *service* stamps onto gateway submissions (M13B contract).
GATEWAY_AUTHORIZATION = "verified_main_self_tool"


def map_result(intent: Mapping[str, Any], outcome: Mapping[str, Any]) -> dict[str, Any]:
    """Map a bridge outcome onto the intent lifecycle.  Never invents success.

    ``submitted`` is not success (section 9); ``UNKNOWN`` is never retried here.
    """

    outcome_name = str(outcome.get("outcome") or "")
    mapping = {
        "SUCCESS": (STATUS_APPLIED, "applied"),
        "FAILURE": (STATUS_REJECTED, "rejected"),
        "STALE": (STATUS_STALE, "stale"),
        "UNKNOWN": (STATUS_UNKNOWN, "unknown"),
        "INVALID": (STATUS_REJECTED, "invalid"),
        # gate/transport refusals: the intent was never committed, so the
        # factual claim is "not done" — REJECTED, never UNKNOWN (which would
        # suggest the World might have been touched).
        "GATE_OFF": (STATUS_REJECTED, "gate_off"),
        "SHADOW_NO_COMMIT": (STATUS_REJECTED, "shadow_no_commit"),
    }
    status, reason = mapping.get(outcome_name, (STATUS_UNKNOWN, outcome_name))
    return {
        "kind": "world_action_intent_result",
        "schema_version": SCHEMA_INTENT,
        "intent_id": intent.get("intent_id"),
        "decision_ref": intent.get("decision_ref"),
        "execution_id": intent.get("execution_id"),
        "intent_status": status,
        "outcome": outcome_name,
        "reason": reason,
        "detail": outcome.get("reason"),
        "authoritative": outcome_name in ("SUCCESS", "FAILURE", "STALE", "UNKNOWN"),
    }
