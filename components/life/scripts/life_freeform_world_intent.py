"""v0.8 free-form world intent: the one bounded place a Decision may say its own action.

What this module is -- and is not
---------------------------------
In an ordinary daily round the character may do more than pick from the menu: she may
propose, in her own words, one small physical action against what she can really see.
That proposal is *only a draft*.  This module owns the single, closed definition of the
draft's shape so that three layers agree on it, without any of them trusting the text:

* AG-1 validates the draft before a Decision may commit (``validate_intent``);
* the Life cycle rebuilds the owner payload from the committed Decision
  (``build_open_act_payload``);
* the World owner (``v08_universal_matter.compose_open_act``) still performs, refuses or
  part-reports the act exactly as it does for every other open act.

The free text is *purpose*, never fact.  It can name no owner, no key, no receipt and no
identity field: the whitelist below rejects anything outside it.  The action vocabulary is
the seven already-promised generic primitives -- no new verb, no device-specific branch,
no per-scene special case.  Every target reference must be one of the refs a caller
observed this round (``observed_refs_from_matter_view`` builds that set from the World
owner's own zero-write subject view); a target that was not observed fails closed here,
before any owner is reached.
"""
from __future__ import annotations

import copy
from typing import Any, Iterable, Mapping, Optional, Sequence

#: The one sentinel ref that identifies the free-form candidate.  It is deliberately not a
#: world object id: it names the *channel*, while every actual target is a real observed ref.
FREEFORM_CANDIDATE_REF = "v08_freeform:open_act"
FREEFORM_REF_PREFIX = "v08_freeform:"
FREEFORM_ACTION_FAMILY = "compose_open_act"
FREEFORM_CLUE_DOMAIN = "v08.freeform.world_intent"
FREEFORM_AVAILABILITY_BASIS = "V08_FREEFORM_WORLD_INTENT_AVAILABLE"

#: The seven generic micro-actions this channel may use.  These are the primitives the World
#: owner already promised for open acts; nothing else is offered or invented here.
ALLOWED_PRIMITIVES: tuple[str, ...] = (
    "PLACE_OR_MOVE",
    "INTRODUCE_ITEM",
    "TRANSFORM_CREATE",
    "CONSUME_PORTION",
    "CLEAN_SURFACE_OR_VESSEL",
    "DISCARD_ITEM",
    "OBSERVE_OBJECT",
)

MAX_INTENT_CHARS = 120
MAX_STEPS = 6
MAX_LABEL_CHARS = 60
MAX_REASON_CHARS = 120

#: Required *target* refs per primitive.  Every value here must be an observed ref.
PRIMITIVE_REQUIRED_TARGETS: dict[str, tuple[str, ...]] = {
    "PLACE_OR_MOVE": ("object_id", "target_parent_id"),
    "INTRODUCE_ITEM": ("target_parent_id",),
    "TRANSFORM_CREATE": ("source_object_ids",),
    "CONSUME_PORTION": ("object_id",),
    "CLEAN_SURFACE_OR_VESSEL": ("target_id",),
    "DISCARD_ITEM": ("object_id",),
    "OBSERVE_OBJECT": ("object_id",),
}

#: Every target field each primitive may carry.  ``source_object_ids`` is a list.
PRIMITIVE_TARGET_FIELDS: dict[str, tuple[str, ...]] = {
    "PLACE_OR_MOVE": ("object_id", "target_parent_id"),
    "INTRODUCE_ITEM": ("target_parent_id",),
    "TRANSFORM_CREATE": ("source_object_ids", "target_vessel_id", "medium_object_id"),
    "CONSUME_PORTION": ("object_id",),
    "CLEAN_SURFACE_OR_VESSEL": ("target_id", "helper_object_id"),
    "DISCARD_ITEM": ("object_id",),
    "OBSERVE_OBJECT": ("object_id",),
}

#: Non-target scalar fields each primitive may carry.  Everything else is refused, so a
#: draft cannot smuggle an authority field into a step.
PRIMITIVE_EXTRA_FIELDS: dict[str, tuple[str, ...]] = {
    "PLACE_OR_MOVE": (),
    "INTRODUCE_ITEM": ("label_cn", "item_kind"),
    "TRANSFORM_CREATE": ("output_label_cn",),
    "CONSUME_PORTION": ("portions",),
    "CLEAN_SURFACE_OR_VESSEL": (),
    "DISCARD_ITEM": ("reason_cn",),
    "OBSERVE_OBJECT": (),
}

#: Owner-side closed vocabularies mirrored *only* to refuse an obviously malformed value
#: before the owner is called.  The owner remains the authority on what is legal.
_ITEM_KINDS = (
    "ingredient",
    "prepared_food",
    "drink",
    "vessel",
    "tool",
    "paper",
    "keepsake",
    "everyday",
)

_PRIVATE_VISIBILITIES = frozenset({"private"})


class FreeformIntentError(ValueError):
    """A draft that this channel refuses before any owner is reached."""

    def __init__(self, reason_code: str, message: str = "") -> None:
        super().__init__(message or reason_code)
        self.reason_code = str(reason_code)
        self.message = str(message or reason_code)


def is_freeform_ref(ref: Any) -> bool:
    return str(ref or "").strip().startswith(FREEFORM_REF_PREFIX)


def is_freeform_candidate(candidate: Any) -> bool:
    """True when a committed candidate record names this channel (not a real target).

    A record reaches the decision gate either as the bridge's mapping or as the
    ``CandidateRecord`` dataclass; only its two identity fields are read, and
    neither shape grants anything.
    """

    if candidate is None:
        return False
    if isinstance(candidate, Mapping):
        source_ref = candidate.get("source_ref")
        target_refs = candidate.get("target_refs") or ()
    else:
        source_ref = getattr(candidate, "source_ref", None)
        target_refs = getattr(candidate, "target_refs", None) or ()
    if is_freeform_ref(source_ref):
        return True
    return any(is_freeform_ref(ref) for ref in target_refs)


# --------------------------------------------------------------------------- observed refs


def _text(value: Any, limit: int) -> str:
    return " ".join(str(value if value is not None else "").split())[:limit]


def _zone_is_private(zone: Mapping[str, Any]) -> bool:
    return str(zone.get("visibility") or "shared").strip().lower() in _PRIVATE_VISIBILITIES


def observed_refs_from_matter_view(view: Any, *, limit: int = 32) -> list[dict[str, str]]:
    """The bounded object/area refs this round may propose an action against.

    The input is the World owner's own subject view (``read_matter_space_view``), which
    already hides sealed/private partner matter and things the subject may not see.  This
    function only keeps the identity fields, drops a ref whose ancestry reaches a private
    zone or object (so private content is never surfaced), de-duplicates and caps the list.
    Nothing is derived from a model and nothing is written.
    """

    if not isinstance(view, Mapping):
        return []
    try:
        bound = max(1, int(limit))
    except (TypeError, ValueError):
        bound = 32

    zones: dict[str, Mapping[str, Any]] = {}
    for row in view.get("zones") or ():
        if not isinstance(row, Mapping):
            continue
        zid = str(row.get("zone_id") or "").strip()
        if zid:
            zones[zid] = row

    objects: dict[str, Mapping[str, Any]] = {}
    for row in view.get("objects") or ():
        if not isinstance(row, Mapping):
            continue
        oid = str(row.get("object_id") or "").strip()
        if oid:
            objects[oid] = row

    def _private_ancestry(start: str) -> bool:
        current = str(start or "").strip()
        seen: set[str] = set()
        for _ in range(24):
            if not current or current in seen:
                return True
            seen.add(current)
            zone = zones.get(current)
            if zone is not None:
                return _zone_is_private(zone)
            obj = objects.get(current)
            if obj is None:
                return True
            if str(obj.get("visibility") or "shared").strip().lower() in _PRIVATE_VISIBILITIES:
                return True
            if obj.get("private") is True or obj.get("unshared") is True:
                return True
            if bool(obj.get("_subject_hidden")):
                return True
            current = str(obj.get("parent_id") or "").strip()
        return True

    rows: list[dict[str, str]] = []
    seen_refs: set[str] = set()
    for oid in sorted(objects):
        if _private_ancestry(oid):
            continue
        label = _text(objects[oid].get("label_cn"), 80)
        rows.append({"ref": oid, "label": label, "kind": "object"})
        seen_refs.add(oid)
        if len(rows) >= bound:
            return rows
    for zid in sorted(zones):
        if zid in seen_refs or _zone_is_private(zones[zid]):
            continue
        label = _text(zones[zid].get("label_cn"), 80)
        rows.append({"ref": zid, "label": label, "kind": "area"})
        seen_refs.add(zid)
        if len(rows) >= bound:
            break
    return rows


def observed_ref_set(refs: Optional[Iterable[Any]]) -> set[str]:
    """The exact ref set a draft is checked against, accepting rows or bare refs."""

    out: set[str] = set()
    for row in refs or ():
        if isinstance(row, Mapping):
            ref = str(row.get("ref") or "").strip()
        else:
            ref = str(row or "").strip()
        if ref:
            out.add(ref)
    return out


# --------------------------------------------------------------------------- validation


def _int_field(value: Any, *, field: str, minimum: int, maximum: int) -> int:
    if isinstance(value, bool):
        raise FreeformIntentError("INVALID_INTENT_FIELD", "%s must be an integer" % field)
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise FreeformIntentError("INVALID_INTENT_FIELD", "%s must be an integer" % field)
    if number < minimum or number > maximum:
        raise FreeformIntentError(
            "INVALID_INTENT_FIELD", "%s must be in %d..%d" % (field, minimum, maximum))
    return number


def _target_ref(value: Any, *, field: str) -> str:
    if not isinstance(value, str):
        raise FreeformIntentError("INVALID_INTENT_FIELD", "%s must be a string ref" % field)
    ref = value.strip()
    if not ref or len(ref) > 96:
        raise FreeformIntentError("INVALID_INTENT_FIELD", "%s is not a bounded ref" % field)
    return ref


def _check_refs(refs: Iterable[str], observed: Optional[set[str]], field: str) -> None:
    if observed is None:
        return
    for ref in refs:
        if ref not in observed:
            raise FreeformIntentError(
                "FREEFORM_TARGET_NOT_OBSERVED",
                "%s names %r, which this round did not observe" % (field, ref),
            )


def _validate_step(step: Any, observed: Optional[set[str]]) -> dict[str, Any]:
    if not isinstance(step, Mapping):
        raise FreeformIntentError("INVALID_INTENT_STEP", "each step must be an object")
    op = str(step.get("op") or "").strip().upper()
    if op not in ALLOWED_PRIMITIVES:
        raise FreeformIntentError(
            "UNSUPPORTED_PRIMITIVE",
            "op %r is not one of the supported generic micro-actions" % (op,),
        )
    target_fields = PRIMITIVE_TARGET_FIELDS[op]
    extra_fields = PRIMITIVE_EXTRA_FIELDS[op]
    allowed = {"op", *target_fields, *extra_fields}
    unknown = set(step.keys()) - allowed
    if unknown:
        # Never echo the model's key names: only the fact that the step carried more.
        raise FreeformIntentError(
            "INVALID_INTENT_STEP", "step carries fields that are not part of %s" % op)

    out: dict[str, Any] = {"op": op}
    for field in target_fields:
        if field not in step:
            continue
        value = step.get(field)
        if field == "source_object_ids":
            if (not isinstance(value, Sequence) or isinstance(value, (str, bytes))
                    or not 1 <= len(value) <= 4):
                raise FreeformIntentError(
                    "INVALID_INTENT_FIELD", "source_object_ids must be a list of 1..4 refs")
            ids = [_target_ref(item, field=field) for item in value]
            _check_refs(ids, observed, field)
            out[field] = ids
        else:
            ref = _target_ref(value, field=field)
            _check_refs([ref], observed, field)
            out[field] = ref

    for field in PRIMITIVE_REQUIRED_TARGETS[op]:
        if field not in out:
            raise FreeformIntentError(
                "INVALID_INTENT_STEP", "%s requires %s" % (op, field))

    if op == "INTRODUCE_ITEM":
        label = _text(step.get("label_cn"), MAX_LABEL_CHARS)
        if not label:
            raise FreeformIntentError("INVALID_INTENT_FIELD", "INTRODUCE_ITEM requires label_cn")
        kind = str(step.get("item_kind") or "").strip().lower()
        if kind not in _ITEM_KINDS:
            raise FreeformIntentError(
                "INVALID_INTENT_FIELD", "item_kind is not a supported kind")
        out["label_cn"] = label
        out["item_kind"] = kind
    elif op == "TRANSFORM_CREATE":
        label = _text(step.get("output_label_cn"), MAX_LABEL_CHARS)
        if not label:
            raise FreeformIntentError(
                "INVALID_INTENT_FIELD", "TRANSFORM_CREATE requires output_label_cn")
        out["output_label_cn"] = label
    elif op == "CONSUME_PORTION" and step.get("portions") is not None:
        out["portions"] = _int_field(step.get("portions"), field="portions", minimum=1, maximum=12)
    elif op == "DISCARD_ITEM" and step.get("reason_cn") is not None:
        out["reason_cn"] = _text(step.get("reason_cn"), MAX_REASON_CHARS) or "不再需要"
    return out


def validate_intent(
    intent: Any,
    observed_refs: Optional[Iterable[Any]],
) -> dict[str, Any]:
    """Validate one draft and return its normalized mapping, or raise ``FreeformIntentError``.

    ``observed_refs`` may be rows (``{"ref", ...}``) or bare refs.  ``None`` means "shape
    only" -- used when rebuilding a committed DecisionRecord from disk, where the round's
    observed set is no longer available; the owner still refuses a target that is not real.
    """

    if not isinstance(intent, Mapping):
        raise FreeformIntentError("INVALID_INTENT", "free-form intent must be an object")
    allowed_top = {"purpose_cn", "steps"}
    unknown = set(intent.keys()) - allowed_top
    if unknown:
        raise FreeformIntentError(
            "INVALID_INTENT", "free-form intent carries fields outside purpose_cn/steps")
    purpose = _text(intent.get("purpose_cn"), MAX_INTENT_CHARS)
    if not purpose:
        raise FreeformIntentError("INVALID_INTENT", "purpose_cn is required")
    raw_steps = intent.get("steps")
    if (not isinstance(raw_steps, Sequence) or isinstance(raw_steps, (str, bytes))
            or not 1 <= len(raw_steps) <= MAX_STEPS):
        raise FreeformIntentError(
            "INVALID_INTENT", "steps must be a list of 1..%d entries" % MAX_STEPS)
    observed = observed_ref_set(observed_refs) if observed_refs is not None else None
    steps = [_validate_step(step, observed) for step in raw_steps]
    return {"purpose_cn": purpose, "steps": steps}


def build_open_act_payload(intent: Mapping[str, Any]) -> dict[str, Any]:
    """The exact owner payload for a validated draft.

    No identity, key or receipt is produced here: the caller builds the operation key from
    the committed Decision's own identity, and the World owner builds the receipt.
    """

    if not isinstance(intent, Mapping):
        raise FreeformIntentError("INVALID_INTENT", "a validated intent mapping is required")
    normalized = validate_intent(intent, None)
    return {
        "intent_cn": normalized["purpose_cn"],
        "steps": copy.deepcopy(normalized["steps"]),
    }


__all__ = [
    "ALLOWED_PRIMITIVES",
    "FREEFORM_ACTION_FAMILY",
    "FREEFORM_AVAILABILITY_BASIS",
    "FREEFORM_CANDIDATE_REF",
    "FREEFORM_CLUE_DOMAIN",
    "FREEFORM_REF_PREFIX",
    "FreeformIntentError",
    "MAX_INTENT_CHARS",
    "MAX_STEPS",
    "build_open_act_payload",
    "is_freeform_candidate",
    "is_freeform_ref",
    "observed_ref_set",
    "observed_refs_from_matter_view",
    "validate_intent",
]
