#!/usr/bin/env python3
"""v0.8 universal matter substrate and open multi-step act composer.

One physical vocabulary for *everything* real in the instance's space, so a new
life scene never needs a bespoke verb or a bespoke state machine:

* **Single physical ownership** -- every object has exactly one ``parent_id`` and
  containers derive ``children_ids`` live from that field.  There is no second
  count to drift.
* **Universal physical state** -- thermal / cook / moisture / cleanliness /
  freshness / portions / paper-likeness / lent-from / visibility.  Time-based
  fields settle against a real clock and age objectively even when nobody looks.
* **Role mind-space is separated from physics** -- ``subject_last_seen_parent``
  and ``impression_stale`` describe what the subject *thinks* it knows; a partner
  moving something never teleports knowledge into the subject's head.
* **Open primitives** composed by :func:`compose_open_act`:
  ``PLACE_OR_MOVE`` / ``INTRODUCE_ITEM`` / ``TRANSFORM_CREATE`` /
  ``CONSUME_PORTION`` / ``CLEAN_SURFACE_OR_VESSEL`` / ``DISCARD_ITEM`` /
  ``OBSERVE_OBJECT`` / ``SPLIT_MATERIAL`` / ``ASSEMBLE_OR_DETACH_PART`` /
  ``CHECK_PART_FIT`` / ``TRANSCRIBE_TO_PAPER`` / ``PATCH_OR_REPAIR`` /
  ``BORROW_NEIGHBORHOOD_ITEM`` /
  ``RETURN_BORROWED_ITEM`` / ``DELIVER_CARD_TO_PUBLIC_BOARD``.  The last three are
  the v0.4 Ch.42 cross-ring handoff (shared shelf / bookstore / public board); the
  borrowed thing is one real home object with an honest ``loan_meta``, never a
  second copy.  ``TRANSFORM_CREATE`` is
  deliberately recipe-free: any real unspoiled sources may become any
  caller-named output.  The four craft primitives add general conservation laws
  (integer ``material_units`` are never invented or destroyed by a split/fit),
  reversible assembly (a fitted part keeps its identity and detaches cleanly),
  frozen transcription (a paper snapshot never follows a later draft) and honest
  visible repair (one consumed patch unit leaves a real ``wear_state``).

Everything here is deterministic (``llm_calls == 0``), zero-network, and uses
only the standard library plus read-only calls into the shipped
``v08_open_affordance`` module (reachable-object discovery, the illness gate).
No existing module is modified.

State file: ``<root>/world/v08_matter_space.json``.  Every read helper is 100%
zero-write (no directory, no file, no mtime change); every write is one atomic
replace of that file.  The state file only appears after the first real write
operation -- reading the default space never creates it.
"""

from __future__ import annotations

import copy
import functools
import hashlib
import importlib
import json
import os
import sys
import tempfile
import zlib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

try:  # ``components/life/scripts`` is on sys.path in tests and the life service
    from state_tx_guard import (  # type: ignore[import-not-found]
        replace_after_transient_reader,
        reconcile_evicted_or_active_op,
        stamp_receipt,
        state_file_lock,
        trim_receipts_by_op_seq,
    )
except ImportError:  # pragma: no cover - world service bootstrap
    _LIFE_SCRIPTS = Path(__file__).resolve().parents[2] / "life" / "scripts"
    if str(_LIFE_SCRIPTS) not in sys.path:
        sys.path.insert(0, str(_LIFE_SCRIPTS))
    from state_tx_guard import (  # type: ignore[import-not-found,no-redef]
        replace_after_transient_reader,
        reconcile_evicted_or_active_op,
        stamp_receipt,
        state_file_lock,
        trim_receipts_by_op_seq,
    )

try:
    from components.world.scripts import v08_general_object_use as _general_use
    from components.world.scripts import v08_object_resources as _object_resources
    from components.world.scripts import v08_object_timers as _object_timers
    from components.world.scripts import v08_open_act_checkpoints as _act_checkpoints
except ImportError:  # pragma: no cover - flat world/scripts import path
    import v08_general_object_use as _general_use  # type: ignore[no-redef]
    import v08_object_resources as _object_resources
    import v08_object_timers as _object_timers
    import v08_open_act_checkpoints as _act_checkpoints

SCHEMA_VERSION = "world.v08.universal_matter.v1"
VIEW_SCHEMA = "nyairo.v08.matter_space.v1"
STATE_DIRNAME = "world"
STATE_FILENAME = "v08_matter_space.json"
MAX_RECENT_ACTS = 24
MAX_OPERATION_RECEIPTS = 200

#: Sentinel parent used in the subject's believed projection for an object whose
#: believed spot is genuinely unknown (never seen, or a reach-miss cleared it).
SUBJECT_UNKNOWN_PARENT = "__subject_unknown__"
#: Believed spot marker written after a subject reach-miss until she searches.
SUBJECT_MISSING_SPOT = "missing"

#: The appearance of an object as the subject last saw it.  A partner move keeps
#: this frozen so the subject's projection is byte-identical to the world where
#: nothing moved, until she actually observes or reaches the believed spot.
_SUBJECT_SNAPSHOT_FIELDS: tuple[str, ...] = (
    "parent_id",
    "thermal",
    "cook_state",
    "moisture",
    "cleanliness",
    "freshness",
    "portions_left",
    "portions_total",
    "paper_like",
    "inscribed_text_cn",
    "requires_cooking",
    "lent_by",
    "loan_meta",
    "material_units",
    "assembly_role",
    "fit_size_class",
    "accepts_insert_size_classes",
    "fit_attempted_host_id",
    "assembled_into_id",
    "fit_status",
    "transcribed_source",
    "wear_state",
    "patch_note_cn",
    "visibility",
    "proposed_use",
    "shelf_life_hours",
    "consumed",
    "discarded",
    # Carrier-bound relational posture is part of what the subject last saw:
    # a hidden partner move must not rewrite her believed drape/tuck/page mark.
    "placement_relation",
    "posture_tag",
    "anchor_page",
    "subject_association",
    "held_by",
    "open_state",
    # Ch.21 §3: a just-poured drink's cooling deadline and an honest page mark
    # are part of what the subject last saw; a hidden partner move must not
    # silently rewrite either of them.
    "scalding_until_iso",
    "scalding_wait_minutes",
    "reading_mark",
    "heat_smudged",
    "water_smudged",
    "plate_lid_covered",
    "ring_dry_center_ratio",
    "use_profile",
    "use_state",
)

#: Primitives where the subject's own body must physically reach a named object.
#: ``OBSERVE_OBJECT`` is deliberately absent: looking is how she searches.
#: ``PACK_FOR_OUTING`` only guards the carrier here; every packed item is reached
#: one by one inside the primitive so a single unreachable item cannot abort an
#: otherwise honest partial pack.
_REACH_OBJECT_FIELDS: dict[str, tuple[str, ...]] = {
    "PLACE_OR_MOVE": ("object_id",),
    "MOVE_OBJECT": ("object_id",),
    "PLACE_INSIDE": ("object_id",),
    "ATTACH_NOTE": ("object_id",),
    "TAKE_OBJECT": ("object_id",),
    "ARRANGE_OBJECTS": ("member_ids",),
    "TRANSFORM_CREATE": ("source_object_ids",),
    "CONSUME_PORTION": ("object_id",),
    "CLEAN_SURFACE_OR_VESSEL": ("target_id", "helper_object_id"),
    "DISCARD_ITEM": ("object_id",),
    "SPLIT_MATERIAL": ("object_id",),
    "ASSEMBLE_OR_DETACH_PART": ("host_object_id", "part_object_id"),
    "CHECK_PART_FIT": ("part_object_id", "host_object_id"),
    "TRANSCRIBE_TO_PAPER": ("object_id",),
    "PATCH_OR_REPAIR": ("object_id",),
    "RETURN_BORROWED_ITEM": ("object_id",),
    "DELIVER_CARD_TO_PUBLIC_BOARD": ("object_id",),
    "PACK_FOR_OUTING": ("carrier_id",),
    "COVER_WITH_PLATE_LID": ("object_id",),
    "USE_OBJECT": ("object_id",),
    "TRANSFER_RESOURCE": ("object_id", "source_object_id"),
    # Reading a written slip is a real look at that physical object: she must be
    # where it really is, and no shut lid may stand between them.  A note taken
    # away before she looks is never read from a stale cue.
    "READ_INSCRIBED_NOTE": ("object_id",),
}

OPEN_PRIMITIVES: tuple[str, ...] = (
    "PLACE_OR_MOVE",
    "MOVE_OBJECT",
    "PLACE_INSIDE",
    "ATTACH_NOTE",
    "TAKE_OBJECT",
    "ARRANGE_OBJECTS",
    "NOTE_ASSOCIATION",
    "NAME_PERSONAL_CORNER",
    "INTRODUCE_ITEM",
    "TRANSFORM_CREATE",
    "CONSUME_PORTION",
    "CLEAN_SURFACE_OR_VESSEL",
    "DISCARD_ITEM",
    "OBSERVE_OBJECT",
    "SPLIT_MATERIAL",
    "ASSEMBLE_OR_DETACH_PART",
    "CHECK_PART_FIT",
    "TRANSCRIBE_TO_PAPER",
    "PATCH_OR_REPAIR",
    "BORROW_NEIGHBORHOOD_ITEM",
    "RETURN_BORROWED_ITEM",
    "DELIVER_CARD_TO_PUBLIC_BOARD",
    "RECEIVE_BOOKSHOP_OFFCUT",
    "PACK_FOR_OUTING",
    "COVER_WITH_PLATE_LID",
    "USE_OBJECT",
    "TRANSFER_RESOURCE",
    "READ_INSCRIBED_NOTE",
)

#: Bounded relational posture for matter that sits *on* or *in* a carrier.
#: ``on`` / ``inside`` are the plain defaults; the carrier-bound relations below
#: are invalidated the moment the object is picked up or moved away.
PLACEMENT_RELATIONS: tuple[str, ...] = (
    "on",
    "inside",
    "draped_on",
    "tucked_in",
    "leaning_on",
    "attached_to",
)
#: A short human-readable posture.  ``folded`` / ``neat`` are intrinsic traces
#: that survive a move; the rest describe how the object sits on a carrier and
#: are cleared when that carrier binding breaks.
POSTURE_TAGS: tuple[str, ...] = (
    "",
    "neat",
    "casual_drape",
    "folded",
    "half_showing",
    "upright",
    "tilted",
)
CARRIER_BOUND_RELATIONS: frozenset[str] = frozenset({
    "draped_on",
    "leaning_on",
    "tucked_in",
    "attached_to",
})
CARRIER_BOUND_POSTURES: frozenset[str] = frozenset({
    "casual_drape",
    "half_showing",
    "tilted",
    "upright",
})
#: Postures that belong to the object itself and therefore survive a move.
INTRINSIC_POSTURES: frozenset[str] = frozenset({"folded", "neat"})
#: Tokens that make a carrier page-like or pocketable for ``tucked_in``.
_POCKETABLE_TOKENS: tuple[str, ...] = (
    "book", "notebook", "folder", "journal", "envelope", "pocket", "page",
    "booklet", "diary", "书", "册", "页", "信封", "口袋", "文件夹", "本子", "簿",
)
_OPEN_STATES: tuple[str, ...] = ("open", "closed")
ARRANGEMENT_PATTERNS: tuple[str, ...] = ("row", "arc", "stack", "cluster")
MAX_ARRANGEMENTS = 200
MAX_ASSOCIATION_CHARS = 80
#: A just-poured drink is honest-physics hot: it needs a short real cooldown
#: before it can be drunk.  Optional and default-off, so every legacy act stays
#: byte-identical; the deadline is a real clock instant, never a hidden timer.
MAX_SCALDING_MINUTES = 15
DEFAULT_BOIL_SCALDING_MINUTES = 5
#: A corner nickname is the subject's own private vocabulary for a real place.
MAX_NICKNAME_CHARS = 24
#: A bookmark is a bounded page position; re-reading a few pages back never
#: upgrades comprehension -- ``understood`` stays False until proven otherwise.
MAX_BOOKMARK_PAGE = 100000
MAX_REVISIT_OFFSET = 1000

#: Named places a corner nickname may attach to even before matter occupies
#: them.  Naming a corner never invents a physics zone; it is pure vocabulary.
KNOWN_CORNER_PLACES: dict[str, str] = {
    "window_side": "窗边",
    "window_sill": "窗台",
    "porch_eaves": "门廊檐下",
    "porch": "门廊",
    "entry_door": "门口",
    "open_yard": "院子",
    "yard": "小院",
    "yard_bench": "院里的长凳边",
    "balcony": "阳台",
}

#: Deterministic presets for a portable outing carrier.  A preset is plain data:
#: it is materialised on the first real ``PACK_FOR_OUTING`` reference and then
#: behaves exactly like any authored container -- no bag-specific branch exists
#: anywhere else in the engine or the phone projection.
OUTING_CARRIER_DEFAULTS: dict[str, dict[str, Any]] = {
    "canvas_bag": {
        "name_cn": "帆布挎包",
        "kind": "bag",
        "item_kind": "everyday",
        "zone_id": "entry_door",
        "container_capacity": 6,
        "portability": "portable",
        "surface_support": False,
    },
}
#: Authored carrier kinds that pack like a container even when the row only
#: declares ``kind``.  Capacity is still read honestly from the row/profile.
_PORTABLE_CARRIER_KINDS: frozenset[str] = frozenset({
    "bag", "basket", "tray", "box", "vase", "satchel", "pouch", "sack",
    "case", "pack", "container", "bottle", "jar", "cup", "bowl",
})
#: Bounded walk of the real/believed ``parent_id`` chain.
MAX_CARRIER_CHAIN_DEPTH = 6


#: How an object participates in reversible assembly.  ``host_frame`` accepts
#: fitted inserts, ``insert_part`` is meant to be fitted into a host, and
#: ``none`` is plain standalone matter.
ASSEMBLY_ROLES: tuple[str, ...] = ("none", "host_frame", "insert_part")
#: Whether an insert currently sits in a host (``fitted``), is honestly too big
#: for it (``oversized_unfitted``) or is not part of any assembly (``none``).
FIT_STATUSES: tuple[str, ...] = ("none", "fitted", "oversized_unfitted")
#: The whole of the world pack's declared size vocabulary.  This is a coarse
#: category, not a physical measurement engine: a part is compared by category
#: against what a host explicitly says it accepts.
SIZE_CLASSES: tuple[str, ...] = ("small", "medium", "large")
_SIZE_CLASS_ORDER: dict[str, int] = {name: index for index, name in enumerate(SIZE_CLASSES)}
#: The finite vocabulary of what an honest measuring tool can check.  A tool
#: only compares declarations the world already carries; it never invents a
#: size for an undeclared piece.  ``fit_size_class`` is the category comparison
#: the assembly path already uses.
MEASURE_KINDS: tuple[str, ...] = ("fit_size_class",)
#: Honest visible wear: untouched, a loose edge, or a real past repair.
WEAR_STATES: tuple[str, ...] = ("intact", "loose_edge", "patched")

ITEM_KINDS: tuple[str, ...] = (
    "ingredient",
    "prepared_food",
    "drink",
    "vessel",
    "tool",
    "paper",
    "keepsake",
    "everyday",
)
THERMAL_STATES: tuple[str, ...] = ("frozen", "cold", "cool", "room", "warm", "hot")
COOK_STATES: tuple[str, ...] = ("none", "raw", "cooked")
MOISTURE_STATES: tuple[str, ...] = ("dry", "damp", "wet")
CLEANLINESS_STATES: tuple[str, ...] = ("clean", "used", "soiled")
FRESHNESS_STATES: tuple[str, ...] = ("fresh", "aging", "spoiled", "non_perishable")
AMBIENT_ZONES: tuple[str, ...] = ("room", "cold", "heating")
VISIBILITIES: tuple[str, ...] = ("shared", "private")

#: Custom-world catalogues read zero-write from the instance root.  These mirror
#: the shipped open-affordance readers; malformed or absent files are ignored.
#: Desktop/daemon instances store the active package under the HYPHEN path
#: ``<root>/world-package/`` together with an optional sibling ``scene.json``.
CUSTOM_WORLD_PACKAGE_FILES: tuple[tuple[str, ...], ...] = (
    ("world-package", "objects.json"),
    ("world", "package", "objects.json"),
    ("world_package", "objects.json"),
    ("world", "objects.json"),
)
CUSTOM_EDITOR_WORLD_FILES: tuple[tuple[str, ...], ...] = (
    ("world-package", "editor_package.json"),
    ("world-package", "world-package.v3.json"),
    ("world", "editor_package.json"),
    ("world_editor", "package.json"),
    ("world", "world-package.v3.json"),
    ("world", "nyairo-world.json"),
    ("world", "edited_world.json"),
    ("phone", "edited_world.json"),
    ("world", "scene.json"),
)

_CUSTOM_HOME_SCOPES = frozenset({
    "home", "bedroom", "living_room", "living-room", "livingroom",
    "study", "kitchen", "courtyard", "house", "apartment",
})
_CUSTOM_HOME_NAME_TOKENS = ("家", "卧室", "客厅", "书房", "厨房", "院子", "小屋", "居所")

_CUSTOM_KIND_ITEM_KINDS = {
    "book": "paper", "notebook": "paper", "paper": "paper", "document": "paper",
    "journal": "paper", "flyer": "paper", "letter": "paper",
    "keepsake": "keepsake", "memento": "keepsake", "charm": "keepsake",
    "souvenir": "keepsake",
    "ingredient": "ingredient", "fruit": "ingredient", "vegetable": "ingredient",
    "food": "ingredient", "grain": "ingredient", "\u006d\u0065\u0061\u0074": "ingredient",
    "drink": "drink", "beverage": "drink", "tea": "drink", "coffee": "drink",
    "dish": "prepared_food", "meal": "prepared_food", "prepared_food": "prepared_food",
    "tool": "tool", "knife": "tool", "pen": "tool", "brush": "tool",
    "utensil": "tool",
    "cup": "vessel", "bowl": "vessel", "bottle": "vessel", "jar": "vessel",
    "vessel": "vessel", "container": "vessel",
}
_CUSTOM_NAME_ITEM_KINDS: tuple[tuple[str, str], ...] = (
    ("笔记", "paper"), ("书", "paper"), ("纸", "paper"), ("册", "paper"), ("信", "paper"),
    ("茶", "drink"), ("咖啡", "drink"), ("果汁", "drink"), ("饮", "drink"),
    ("果", "ingredient"), ("菜", "ingredient"), ("米", "ingredient"),
    ("面", "ingredient"), ("\u8089", "ingredient"), ("蛋", "ingredient"),
    ("杯", "vessel"), ("碗", "vessel"), ("瓶", "vessel"), ("罐", "vessel"),
    ("壶", "vessel"), ("盒", "vessel"),
    ("笔", "tool"), ("刀", "tool"), ("剪", "tool"), ("勺", "tool"),
    ("挂件", "keepsake"), ("纪念", "keepsake"),
)
_CUSTOM_CONTAINER_KINDS = frozenset({
    "table", "desk", "cabinet", "shelf", "rack", "fridge", "box", "basket",
    "crate", "drawer", "wardrobe",
})
_CUSTOM_COLD_KINDS = frozenset({"fridge", "refrigerator", "cooler", "freezer", "icebox"})
_CUSTOM_HEAT_KINDS = frozenset({"stove", "oven", "heater", "cooktop", "grill", "furnace", "campfire"})
_CUSTOM_WATER_KINDS = frozenset({"sink", "tap", "faucet", "well", "fountain", "water", "shower"})
_CUSTOM_COLD_TOKENS = ("冰箱", "冷柜", "冰柜", "冷藏", "降温", "冷却")
_CUSTOM_HEAT_TOKENS = ("灶", "炉", "烤箱", "加热", "火")
_CUSTOM_WATER_TOKENS = ("水槽", "水龙头", "水池", "水源", "井", "淋浴", "喷泉")

LOCAL_TZ = timezone(timedelta(hours=8))

#: Minimum minutes a hot/warm item needs to reach room temperature in a room zone.
_ROOM_COOL_MINUTES = 30.0
#: Minimum minutes a cold item needs to warm back to room temperature.
_ROOM_WARM_MINUTES = 45.0
#: Minimum minutes a room/warm/hot item needs before a cold zone makes it cold.
_FRIDGE_CHILL_MINUTES = 20.0
#: Minimum minutes for wet/damp to dry in a room zone.
_DRY_MINUTES = 120.0
#: A cold zone slows perishable aging to this fraction of room-rate exposure.
_FRIDGE_FRESHNESS_RATE = 1.0 / 6.0
#: Aging starts at this fraction of shelf life.
_AGING_RATIO = 0.75
#: Default shelf life for a freshly cooked hot dish when the caller gave none.
_DEFAULT_COOKED_SHELF_LIFE_HOURS = 24.0
#: Eat/drink counts as one portion unless stated otherwise.
_DEFAULT_PORTIONS = 1
#: A composed dish yields this many portions unless stated otherwise.
_DEFAULT_OUTPUT_PORTIONS = 2

_ERROR_STATUS: dict[str, int] = {
    "INVALID_FIELDS": 400,
    "INVALID_TARGET": 400,
    "FORBIDDEN_ACTOR_SIDE": 403,
    "OBJECT_NOT_FOUND": 404,
    "CLIENT_IDENTITY_REFUSED": 409,
    "CAPACITY_FULL": 409,
    "INVALID_CONTAINMENT": 409,
    "SURFACE_SOILED": 409,
    "VESSEL_OCCUPIED": 409,
    "VESSEL_OCCUPIED_OR_SOILED": 409,
    "CONTAINER_NOT_EMPTY": 409,
    "CUP_OCCUPIED_BY_STATIONERY": 409,
    "ITEM_SPOILED": 409,
    "ITEM_RAW_NEEDS_HEAT": 409,
    "INSUFFICIENT_PORTIONS": 409,
    # A just-poured drink is genuinely too hot to swallow; wait, do not fake it.
    "DRINK_SCALDING_WAIT": 409,
    "ILLNESS_GATE_BLOCKED": 409,
    "OBJECT_NOT_AT_EXPECTED_SPOT": 409,
    "RETRY_WINDOW_EXPIRED": 409,
    "REVISION_CONFLICT": 409,
    "OPERATION_KEY_CONFLICT": 409,
    # v0.4 Ch.42 cross-ring loan handoff
    "NOT_A_LOAN_ITEM": 409,
    "LOAN_EXTENSION_UNSUPPORTED": 409,
    "CARD_NOT_INSCRIBED": 409,
    "CAPABILITY_NOT_SUPPORTED": 409,
    "CAPABILITY_AMBIGUOUS": 409,
    "NO_READABLE_CONTENT": 409,
    "END_OF_READABLE": 409,
    "INVALID_MODE": 409,
    "COOLDOWN_ACTIVE": 409,
    "RESOURCE_EXHAUSTED": 409,
    "NEIGHBORHOOD_UNAVAILABLE": 503,
}

_FORBIDDEN_IDENTITY_KEYS = frozenset(
    {"uid", "author_side", "by", "actor", "subject", "owner", "euid", "gid", "authority"}
)


class V08MatterError(ValueError):
    """A named refusal with the HTTP status the phone surface maps it to."""

    def __init__(self, reason_code: str, message: str = "", *, status_code: Optional[int] = None) -> None:
        self.reason_code = str(reason_code)
        self.message = str(message or self.reason_code)
        self.status_code = (
            int(status_code) if status_code is not None else _ERROR_STATUS.get(self.reason_code, 400)
        )
        super().__init__(self.message)


# ---------------------------------------------------------------------------
# Time helpers
# ---------------------------------------------------------------------------


def _now() -> datetime:
    return datetime.now(tz=LOCAL_TZ)


def _parse_iso(value: Any) -> Optional[datetime]:
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=LOCAL_TZ)
    return dt


def _format_iso(dt: datetime) -> str:
    return dt.astimezone(LOCAL_TZ).isoformat(timespec="seconds")


def _resolve_now(now_iso: Optional[str]) -> tuple[datetime, str]:
    dt = _parse_iso(now_iso) if now_iso is not None else None
    if dt is None:
        dt = _now()
    return dt, _format_iso(dt)


def _minutes_since(value: Any, now_dt: datetime) -> float:
    dt = _parse_iso(value)
    if dt is None:
        return 0.0
    return max(0.0, (now_dt - dt).total_seconds() / 60.0)


def _hours_since(value: Any, now_dt: datetime) -> float:
    dt = _parse_iso(value)
    if dt is None:
        return 0.0
    return max(0.0, (now_dt - dt).total_seconds() / 3600.0)


# ---------------------------------------------------------------------------
# Validation helpers
# ---------------------------------------------------------------------------


def _text(value: Any, *, min_len: int, max_len: int, field: str) -> str:
    if not isinstance(value, str):
        raise V08MatterError("INVALID_FIELDS", f"{field} must be a string")
    text = value.strip()
    if len(text) < min_len:
        raise V08MatterError("INVALID_FIELDS", f"{field} is too short")
    if len(text) > max_len:
        raise V08MatterError("INVALID_FIELDS", f"{field} exceeds {max_len} characters")
    return text


def _optional_text(value: Any, *, max_len: int, field: str) -> Optional[str]:
    if value is None:
        return None
    if not isinstance(value, str):
        raise V08MatterError("INVALID_FIELDS", f"{field} must be a string")
    text = value.strip()
    if not text:
        return None
    if len(text) > max_len:
        raise V08MatterError("INVALID_FIELDS", f"{field} exceeds {max_len} characters")
    return text


def _strict_bool(value: Any, *, field: str) -> bool:
    if isinstance(value, bool):
        return value
    raise V08MatterError("INVALID_FIELDS", f"{field} must be a JSON boolean")


def _choice(value: Any, choices: Sequence[str], *, field: str, default: Optional[str] = None) -> str:
    if value is None:
        if default is None:
            raise V08MatterError("INVALID_FIELDS", f"{field} is required")
        return default
    if not isinstance(value, str):
        raise V08MatterError("INVALID_FIELDS", f"{field} must be a string")
    text = value.strip()
    if text not in choices:
        raise V08MatterError("INVALID_FIELDS", f"{field} must be one of {list(choices)}")
    return text


def _int_field(
    value: Any,
    *,
    field: str,
    default: Optional[int] = None,
    minimum: int = 0,
    maximum: int = 999,
) -> int:
    if value is None:
        if default is None:
            raise V08MatterError("INVALID_FIELDS", f"{field} is required")
        return int(default)
    if isinstance(value, bool) or not isinstance(value, int):
        raise V08MatterError("INVALID_FIELDS", f"{field} must be an integer")
    if not (minimum <= value <= maximum):
        raise V08MatterError("INVALID_FIELDS", f"{field} must be {minimum}..{maximum}")
    return int(value)


def _shelf_life(value: Any, *, field: str = "shelf_life_hours") -> Optional[float]:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise V08MatterError("INVALID_FIELDS", f"{field} must be a number or null")
    hours = float(value)
    if hours <= 0:
        return None
    if hours > 24 * 365 * 5:
        raise V08MatterError("INVALID_FIELDS", f"{field} is unreasonably long")
    return hours


def _scalding_minutes(step: Mapping[str, Any]) -> int:
    """Optional "just poured, too hot to drink" cooldown in whole minutes.

    ``scalding_minutes`` (1..15) wins when given; ``boil_scalding=True`` is the
    plain-language shorthand for the five-minute default.  No parameter means
    ``0``, so every pre-existing introduce/transform act is byte-identical.
    """

    if step.get("scalding_minutes") is not None:
        return _int_field(
            step.get("scalding_minutes"),
            field="scalding_minutes",
            minimum=1,
            maximum=MAX_SCALDING_MINUTES,
        )
    if step.get("boil_scalding") is not None:
        if _strict_bool(step.get("boil_scalding"), field="boil_scalding"):
            return DEFAULT_BOIL_SCALDING_MINUTES
    return 0


def _mark_scalding(obj: dict[str, Any], minutes: int, now_dt: datetime) -> None:
    """Stamp a real cooling deadline; ``minutes <= 0`` is a no-op."""

    if minutes <= 0:
        return
    obj["scalding_until_iso"] = _format_iso(now_dt + timedelta(minutes=minutes))
    obj["scalding_wait_minutes"] = int(minutes)


def _scalding_remaining_minutes(obj: Mapping[str, Any], now_dt: datetime) -> int:
    """Whole minutes still to wait, rounded up; ``0`` once the clock passes."""

    deadline = _parse_iso(obj.get("scalding_until_iso"))
    if deadline is None or deadline <= now_dt:
        return 0
    seconds = (deadline - now_dt).total_seconds()
    whole = int(seconds // 60)
    return max(1, whole + (1 if seconds % 60 else 0))


def _require_not_scalding(
    edible: Mapping[str, Any],
    host: Optional[Mapping[str, Any]],
    *,
    now_dt: datetime,
) -> None:
    """A just-poured drink waits for its real deadline; never faked away."""

    candidates: list[Mapping[str, Any]] = [edible]
    if isinstance(host, Mapping):
        candidates.append(host)
    for candidate in candidates:
        remaining = _scalding_remaining_minutes(candidate, now_dt)
        if remaining > 0:
            raise V08MatterError(
                "DRINK_SCALDING_WAIT",
                f"刚泡好还烫嘴，先搁手边晾几分钟（还要等 {remaining} 分钟）",
                status_code=409,
            )


def _reading_mark_from_step(
    step: Mapping[str, Any],
    *,
    now_text: str,
) -> Optional[dict[str, Any]]:
    """An honest page mark: a position, never a claim of comprehension."""

    bookmark_page: Optional[int] = None
    if step.get("bookmark_page") is not None:
        bookmark_page = _int_field(
            step.get("bookmark_page"),
            field="bookmark_page",
            minimum=1,
            maximum=MAX_BOOKMARK_PAGE,
        )
    revisit_offset = 0
    if step.get("revisit_offset") is not None:
        revisit_offset = _int_field(
            step.get("revisit_offset"),
            field="revisit_offset",
            minimum=-MAX_REVISIT_OFFSET,
            maximum=MAX_REVISIT_OFFSET,
        )
        if bookmark_page is None:
            raise V08MatterError("INVALID_FIELDS", "revisit_offset needs bookmark_page")
    if bookmark_page is None:
        return None
    return {
        "bookmark_page": int(bookmark_page),
        "revisit_offset": int(revisit_offset),
        # Flipping two pages back and forth is not reading deeper.
        "understood": False,
        "at": now_text,
    }


def _require_mapping(payload: Any) -> dict[str, Any]:
    if not isinstance(payload, Mapping) or not payload:
        raise V08MatterError("INVALID_FIELDS", "payload must be a non-empty object")
    for key in payload:
        if not isinstance(key, str) or not key.strip() or key != key.strip():
            raise V08MatterError("INVALID_FIELDS", "blank or padded key forbidden")
    return dict(payload)


def _assert_no_identity_keys(payload: Mapping[str, Any]) -> None:
    found = sorted(set(payload) & _FORBIDDEN_IDENTITY_KEYS)
    if found:
        raise V08MatterError(
            "CLIENT_IDENTITY_REFUSED",
            "identity keys are never accepted from the client: " + ", ".join(found),
        )


# ---------------------------------------------------------------------------
# Default physical space
# ---------------------------------------------------------------------------


def _zone_row(
    zone_id: str,
    label_cn: str,
    *,
    ambient_zone: str,
    water_source: bool,
    capacity_slots: int,
    visibility: str = "shared",
) -> dict[str, Any]:
    return {
        "zone_id": zone_id,
        "label_cn": label_cn,
        "ambient_zone": ambient_zone,
        "water_source": water_source,
        "capacity_slots": capacity_slots,
        "visibility": visibility,
        "surface_cleanliness": "clean",
    }


def _default_zones() -> dict[str, dict[str, Any]]:
    rows = [
        _zone_row("home_desk", "书桌台面", ambient_zone="room", water_source=False, capacity_slots=4),
        _zone_row("home_staging_corner", "顺手暂放角", ambient_zone="room", water_source=False, capacity_slots=4),
        _zone_row("home_fridge", "共享冰箱", ambient_zone="cold", water_source=False, capacity_slots=6),
        _zone_row("home_fridge_door", "冰箱门磁贴墙", ambient_zone="room", water_source=False, capacity_slots=6),
        _zone_row("kitchen_counter", "备餐台", ambient_zone="room", water_source=False, capacity_slots=3),
        _zone_row("kitchen_stove", "灶台热源", ambient_zone="heating", water_source=False, capacity_slots=2),
        _zone_row("dining_table", "餐桌台面", ambient_zone="room", water_source=False, capacity_slots=3),
        _zone_row("kitchen_sink", "厨房水槽", ambient_zone="room", water_source=True, capacity_slots=4),
        _zone_row("subject_private_drawer", "私人小抽屉", ambient_zone="room", water_source=False, capacity_slots=3, visibility="private"),
    ]
    return {row["zone_id"]: row for row in rows}


def _normalize_size_classes(value: Any) -> list[str]:
    """Keep only the world pack's declared size categories, in canonical order."""

    if isinstance(value, str) or not isinstance(value, Sequence):
        return []
    seen: set[str] = set()
    out: list[str] = []
    for entry in value:
        name = str(entry or "").strip().lower()
        if name in SIZE_CLASSES and name not in seen:
            seen.add(name)
            out.append(name)
    return sorted(out, key=lambda name: _SIZE_CLASS_ORDER[name])


def _declared_size_fields(source: Mapping[str, Any]) -> tuple[Optional[str], list[str]]:
    """Read a step's finite size declarations, rejecting unknown categories."""

    size_class: Optional[str] = None
    if source.get("fit_size_class") is not None:
        size_class = _choice(source.get("fit_size_class"), SIZE_CLASSES, field="fit_size_class")
    accepted: list[str] = []
    raw_accepts = source.get("accepts_insert_size_classes")
    if raw_accepts is not None:
        if isinstance(raw_accepts, str) or not isinstance(raw_accepts, Sequence):
            raise V08MatterError(
                "INVALID_FIELDS", "accepts_insert_size_classes must be a list of size classes"
            )
        for entry in raw_accepts:
            name = str(entry or "").strip().lower()
            if name not in SIZE_CLASSES:
                raise V08MatterError(
                    "INVALID_FIELDS", "accepts_insert_size_classes contains an unknown size class"
                )
            if name not in accepted:
                accepted.append(name)
        accepted = sorted(accepted, key=lambda name: _SIZE_CLASS_ORDER[name])
    return size_class, accepted


def _normalize_measure_kinds(value: Any) -> list[str]:
    """Keep only the world pack's declared measuring kinds, in canonical order."""

    if value is None:
        return []
    if isinstance(value, str):
        raw = [value]
    elif isinstance(value, Sequence) and not isinstance(value, (bytes, bytearray)):
        raw = list(value)
    else:
        return []
    out: list[str] = []
    for entry in raw:
        name = str(entry or "").strip().lower()
        if name in MEASURE_KINDS and name not in out:
            out.append(name)
    return out


def _declared_measure_fields(source: Mapping[str, Any]) -> list[str]:
    """Read a step's measuring declarations, rejecting unknown kinds."""

    raw = source.get("measure_kinds")
    if raw is None:
        return []
    if isinstance(raw, str) or not isinstance(raw, Sequence):
        raise V08MatterError(
            "INVALID_FIELDS", "measure_kinds must be a list of measuring kinds"
        )
    out: list[str] = []
    for entry in raw:
        name = str(entry or "").strip().lower()
        if name not in MEASURE_KINDS:
            raise V08MatterError(
                "INVALID_FIELDS", "measure_kinds contains an unknown measuring kind"
            )
        if name not in out:
            out.append(name)
    return out


def _declared_insert_fit(host: Mapping[str, Any], part: Mapping[str, Any]) -> Optional[bool]:
    """Return the pack's verdict for a fully declared pair, else ``None``.

    ``None`` means "not enough declarations": the caller keeps the old explicit
    ``part_fits`` semantics instead of inventing a measurement.
    """

    part_class = str(part.get("fit_size_class") or "").strip().lower()
    accepted = host.get("accepts_insert_size_classes")
    if part_class not in SIZE_CLASSES or not isinstance(accepted, Sequence) or isinstance(accepted, str):
        return None
    accepted_classes = {str(name).strip().lower() for name in accepted}
    if not accepted_classes:
        return None
    return part_class in accepted_classes


def _object_row(
    object_id: str,
    label_cn: str,
    *,
    item_kind: str,
    parent_id: str,
    capacity_slots: int = 0,
    paper_like: bool = False,
    visibility: str = "shared",
    material_units: int = 1,
    assembly_role: str = "none",
    fit_size_class: Optional[str] = None,
    accepts_insert_size_classes: Sequence[str] = (),
    measure_kinds: Sequence[str] = (),
) -> dict[str, Any]:
    role = str(assembly_role or "none").strip().lower()
    units = int(material_units)
    size_class = str(fit_size_class or "").strip().lower()
    accepted = _normalize_size_classes(accepts_insert_size_classes)
    return {
        "object_id": object_id,
        "label_cn": label_cn,
        "item_kind": item_kind,
        "parent_id": parent_id,
        "capacity_slots": int(capacity_slots),
        "material_units": max(1, min(24, units)),
        "assembly_role": role if role in ASSEMBLY_ROLES else "none",
        "fit_size_class": size_class if size_class in SIZE_CLASSES else None,
        "accepts_insert_size_classes": accepted,
        # What this real thing can honestly check, never a general "smart tool".
        "measure_kinds": _normalize_measure_kinds(measure_kinds),
        "fit_attempted_host_id": None,
        "assembled_into_id": None,
        "fit_status": "none",
        "transcribed_source": None,
        "wear_state": "intact",
        "patch_note_cn": None,
        "thermal": "room",
        "cook_state": "none",
        "moisture": "dry",
        "cleanliness": "clean",
        "freshness": "non_perishable",
        "portions_left": None,
        "portions_total": None,
        "paper_like": bool(paper_like),
        "inscribed_text_cn": None,
        "requires_cooking": False,
        "lent_by": None,
        "visibility": visibility,
        "subject_last_seen_parent": parent_id,
        "subject_last_seen_snapshot": None,
        "impression_stale": False,
        "not_at_believed_spot": False,
        "last_miss_parent": None,
        # A sealed carrier keeps its hidden body private from the subject until she
        # legitimately opens/unseals it; the partner God-view still sees it.
        "sealed": False,
        "unsealed_for_subject": False,
        "last_observed_at": None,
        "state_clock_iso": None,
        "last_thermal_at": None,
        "last_moisture_at": None,
        "freshness_anchor_at": None,
        "freshness_settled_at": None,
        "effective_exposure_hours": 0.0,
        "shelf_life_hours": None,
        "proposed_use": None,
        # Ch.21 §3: "just poured, too hot to drink" and an honest page mark.
        # Both default off; a legacy row reads them as absent.
        "scalding_until_iso": None,
        "scalding_wait_minutes": 0,
        "reading_mark": None,
        # Carrier-bound relational posture (Layer 2).  ``on`` / ``inside`` are
        # plain placement; ``posture_tag`` is a short observable description.
        "placement_relation": "on",
        "posture_tag": "",
        "anchor_page": None,
        # Layer 3: an attributed, strictly non-escalating personal association.
        # It never rewrites physics, capabilities or completion ledgers.
        "subject_association": None,
        "held_by": None,
        "open_state": None,
        "from_open_affordance": False,
        "consumed": False,
        "discarded": False,
        # Ch.16: a familiar spot is only ever earned by real, repeated subject
        # contact in the same zone -- never pre-scripted and never invented.
        "familiar_spot_zone_id": None,
        "familiar_spot_hits": 0,
        "familiar_spot_anchor_zone": None,
        "consecutive_returns": 0,
        "preferred_home_slot": None,
        "is_habitual_slot": False,
    }


def _default_objects() -> dict[str, dict[str, Any]]:
    rows = [
        _object_row("ceramic_cup_01", "白瓷杯", item_kind="vessel", parent_id="home_desk", capacity_slots=2),
        _object_row("soup_bowl_01", "深口瓷碗", item_kind="vessel", parent_id="kitchen_counter", capacity_slots=2),
        _object_row("pen_01", "常用勾线笔", item_kind="tool", parent_id="home_desk"),
        _object_row("pen_02", "水彩画笔", item_kind="tool", parent_id="home_desk"),
        _object_row("sketch_sheet_01", "未收起的参考画纸", item_kind="paper", parent_id="home_desk", paper_like=True),
    ]
    return {row["object_id"]: row for row in rows}


def _default_state() -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "revision": 0,
        # A subject-only cursor: hidden partner changes never bump it, so they can
        # never leak through a global version/updated_at difference.
        "subject_view_revision": 0,
        "next_op_seq": 0,
        "committed_op_ring": [],
        "evicted_up_to_revision": 0,
        "created_at": None,
        "updated_at": None,
        "zones": _default_zones(),
        "matter_objects": _default_objects(),
        # Live-projected group arrangements; never a stored "still intact" lie.
        "arrangements": {},
        # The subject's own corner vocabulary.  An old archive without this key
        # reads as an empty mapping and never gains it on a read.
        "zone_nicknames": {},
        "recent_acts": [],
        "operations": {},
        "discards": [],
        "pending_body_reliefs": [],
        "open_act_checkpoints": {},
    }


# ---------------------------------------------------------------------------
# State persistence (reads are 100% zero-write)
# ---------------------------------------------------------------------------


def state_path(root: Path | str) -> Path:
    return Path(root) / STATE_DIRNAME / STATE_FILENAME


def _write_locked(func):
    """Serialize a whole mutating entry point under the shared state lock."""

    @functools.wraps(func)
    def wrapper(root: Path | str, *args, **kwargs):
        with state_file_lock(state_path(root)):
            return func(root, *args, **kwargs)

    return wrapper


def _read_state_zero_write(root: Path | str, *, parsed_snapshot: Optional[Mapping[str, Any]] = None) -> dict[str, Any]:
    """Parse the state file without creating anything.  Missing/corrupt reads as defaults."""

    path = state_path(root)
    state = _default_state()
    parsed = parsed_snapshot
    if parsed is None:
        try:
            if not path.is_file() or path.is_symlink():
                return state
            parsed = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError):
            return state
    if not isinstance(parsed, Mapping):
        return state

    for key in (
        "schema_version",
        "revision",
        "subject_view_revision",
        "next_op_seq",
        "evicted_up_to_revision",
        "created_at",
        "updated_at",
    ):
        if key in parsed:
            state[key] = copy.deepcopy(parsed[key])
    if isinstance(parsed.get("committed_op_ring"), list):
        state["committed_op_ring"] = copy.deepcopy(parsed["committed_op_ring"])

    if isinstance(parsed.get("zones"), Mapping):
        state["zones"] = {}
        for zid, zrow in parsed["zones"].items():
            if isinstance(zrow, Mapping) and str(zid).strip():
                row = copy.deepcopy(dict(zrow))
                row.setdefault("zone_id", str(zid))
                state["zones"][str(zid)] = row
    # Zones are structural anchors that are never deleted; re-seed any missing.
    for zid, zrow in _default_zones().items():
        state["zones"].setdefault(zid, zrow)

    raw_objects = parsed.get("matter_objects")
    if not isinstance(raw_objects, Mapping):
        # Tolerant alias: a hand-authored or older fixture may key the same rows
        # as ``objects`` (a mapping keyed by id or a list of rows).  This keeps
        # zero-code container injection working without a second state shape.
        raw_objects = parsed.get("objects") if isinstance(parsed.get("objects"), (Mapping, list)) else None
    if isinstance(raw_objects, Mapping):
        state["matter_objects"] = {}
        for oid, orow in raw_objects.items():
            if isinstance(orow, Mapping) and str(oid).strip():
                row = copy.deepcopy(dict(orow))
                row.setdefault("object_id", str(oid))
                state["matter_objects"][str(oid)] = row
    elif isinstance(raw_objects, list):
        state["matter_objects"] = {}
        for orow in raw_objects:
            if not isinstance(orow, Mapping):
                continue
            oid = str(orow.get("object_id") or "").strip()
            if oid:
                state["matter_objects"][oid] = copy.deepcopy(dict(orow))

    objects_map = state.get("matter_objects")
    if isinstance(objects_map, dict):
        for oid, orow in objects_map.items():
            if not isinstance(orow, dict):
                continue
            # A row authored by a fixture has no separate belief history yet; it
            # is where it is.  This is the same assumption partner_bring_item
            # already makes for a genuinely visible addition.
            orow.setdefault("subject_last_seen_parent", orow.get("parent_id"))
            # ``placement_relation`` is deliberately left absent when a fixture
            # omits it: the projection then derives the honest default from the
            # real carrier (inside a container, on a surface/zone).
            orow.setdefault("posture_tag", "")
            orow.setdefault("anchor_page", None)
            orow.setdefault("subject_association", None)
            orow.setdefault("held_by", None)
            orow.setdefault("open_state", None)
            # Ch.21 fields are absent from older archives; absent means off.
            orow.setdefault("scalding_until_iso", None)
            orow.setdefault("scalding_wait_minutes", 0)
            orow.setdefault("reading_mark", None)
            orow.setdefault("consecutive_returns", 0)
            orow.setdefault("preferred_home_slot", None)
            orow.setdefault("is_habitual_slot", False)
            orow.setdefault("object_id", str(oid))

    raw_arrangements = parsed.get("arrangements")
    if isinstance(raw_arrangements, Mapping):
        state["arrangements"] = {}
        for aid, arow in raw_arrangements.items():
            if isinstance(arow, Mapping) and str(aid).strip():
                row = copy.deepcopy(dict(arow))
                row.setdefault("arrangement_id", str(aid))
                state["arrangements"][str(aid)] = row

    # Corner nicknames are pure vocabulary: a missing key on an old archive reads
    # as ``{}`` and is never written back just because someone looked.
    raw_nicknames = parsed.get("zone_nicknames")
    state["zone_nicknames"] = {}
    if isinstance(raw_nicknames, Mapping):
        for zid, nrow in raw_nicknames.items():
            if not isinstance(nrow, Mapping) or not str(zid).strip():
                continue
            text = str(nrow.get("nickname_cn") or "").strip()
            if not text:
                continue
            row = copy.deepcopy(dict(nrow))
            row["zone_id"] = str(zid)
            row["nickname_cn"] = text[:MAX_NICKNAME_CHARS]
            row["shared_with_partner"] = bool(nrow.get("shared_with_partner"))
            state["zone_nicknames"][str(zid)] = row

    if isinstance(parsed.get("recent_acts"), list):
        state["recent_acts"] = copy.deepcopy(parsed["recent_acts"])
    if isinstance(parsed.get("open_act_checkpoints"), Mapping):
        state["open_act_checkpoints"] = copy.deepcopy(dict(parsed["open_act_checkpoints"]))
    if isinstance(parsed.get("operations"), Mapping):
        state["operations"] = copy.deepcopy(dict(parsed["operations"]))
    if isinstance(parsed.get("discards"), list):
        state["discards"] = copy.deepcopy(parsed["discards"])
    if isinstance(parsed.get("corkboard_wall"), Mapping):
        state["corkboard_wall"] = copy.deepcopy(dict(parsed["corkboard_wall"]))
    if isinstance(parsed.get("dietary_preferences"), Mapping):
        state["dietary_preferences"] = copy.deepcopy(dict(parsed["dietary_preferences"]))
    if isinstance(parsed.get("fabric_snapshot"), Mapping):
        state["fabric_snapshot"] = copy.deepcopy(dict(parsed["fabric_snapshot"]))
    if isinstance(parsed.get("fridge_duplicate_collision"), Mapping):
        state["fridge_duplicate_collision"] = copy.deepcopy(dict(parsed["fridge_duplicate_collision"]))
    if isinstance(parsed.get("fridge_duplicate_collisions"), list):
        state["fridge_duplicate_collisions"] = [
            copy.deepcopy(dict(row))
            for row in parsed["fridge_duplicate_collisions"][-8:]
            if isinstance(row, Mapping)
        ]
    if isinstance(parsed.get("micro_renovations"), Mapping):
        state["micro_renovations"] = {
            str(rk): copy.deepcopy(dict(rv))
            for rk, rv in parsed["micro_renovations"].items()
            if isinstance(rk, str) and rk.strip() and isinstance(rv, Mapping)
        }
    if isinstance(parsed.get("pending_body_reliefs"), list):
        state["pending_body_reliefs"] = [
            copy.deepcopy(dict(row))
            for row in parsed["pending_body_reliefs"][-64:]
            if isinstance(row, Mapping) and str(row.get("receipt_id") or "").strip()
        ]
    _align_shared_loan_metadata_zero_write(root, state)
    return state


def _align_shared_loan_metadata_zero_write(root: Path | str, state: dict[str, Any]) -> None:
    """The lender owns dates; custody metadata is a read-through, not a second clock.

    No cross-owner write or reverse lock acquisition is needed after an answer.
    Old snapshots without a negotiated request keep their historical metadata.
    """

    has_shared_loan = any(
        _is_active(obj)
        and isinstance(obj.get("loan_meta"), dict)
        and obj["loan_meta"].get("source_ring") == "shared_shelf"
        for obj in (state.get("matter_objects") or {}).values()
    )
    if not has_shared_loan:
        return
    module = _neighborhood()
    if not module or not module.state_file_path(root).is_file():
        return
    try:
        neighborhood, _exists = module.load_state_readonly(root)
    except Exception as exc:
        if getattr(exc, "reason_code", None) is not None:
            raise V08MatterError(str(exc.reason_code), str(exc.detail), status_code=int(exc.http_status)) from exc
        raise
    shelf = neighborhood["public_life"]["shared_shelf"]["items"]
    for obj in state["matter_objects"].values():
        meta = obj.get("loan_meta")
        if not isinstance(meta, dict) or meta.get("source_ring") != "shared_shelf" or not _is_active(obj):
            continue
        item = shelf.get(str(meta.get("neighborhood_item_id") or ""))
        if not isinstance(item, Mapping) or item.get("status") != "borrowed" or item.get("holder") != "subject":
            continue
        if meta.get("loan_id") is not None and meta["loan_id"] != item.get("loan_id"):
            continue
        request = item.get("extension_request")
        if not isinstance(request, Mapping) or request.get("loan_id") != item.get("loan_id"):
            continue
        meta["due_at"] = item.get("due_at")
        meta["extension_count"] = int(item.get("extension_count") or 0)
        meta["extension_status"] = request.get("state")
        meta["affection_score_coupled"] = False


def _atomic_write_state(root: Path | str, state: Mapping[str, Any]) -> None:
    path = state_path(root)
    if path.exists() and path.is_symlink():
        raise V08MatterError("INVALID_TARGET", "state file is a symlink")
    parent = path.parent
    if parent.exists() and parent.is_symlink():
        raise V08MatterError("INVALID_TARGET", "state directory is a symlink")
    parent.mkdir(parents=True, exist_ok=True)
    doc = copy.deepcopy(dict(state))
    _trim_collections(doc)
    encoded = (json.dumps(doc, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
    fd, tmp_name = tempfile.mkstemp(prefix=".v08_matter_", suffix=".tmp", dir=str(parent))
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(encoded)
        try:
            os.chmod(tmp_name, 0o600)
        except OSError:
            pass
        replace_after_transient_reader(tmp_name, str(path))
    finally:
        try:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
        except OSError:
            pass


def _trim_collections(state: dict[str, Any]) -> None:
    acts = state.get("recent_acts")
    if isinstance(acts, list) and len(acts) > MAX_RECENT_ACTS:
        state["recent_acts"] = acts[-MAX_RECENT_ACTS:]
    # Eviction is strictly by submission order (``op_seq``), never by the
    # alphabetical key order that ``sort_keys=True`` would produce.  Evicted rows
    # stay replayable through ``committed_op_ring`` / the operations journal.
    if isinstance(state.get("operations"), dict):
        trim_receipts_by_op_seq(
            state, dict_key="operations", max_keep=MAX_OPERATION_RECEIPTS
        )
    discards = state.get("discards")
    if isinstance(discards, list) and len(discards) > MAX_OPERATION_RECEIPTS:
        state["discards"] = discards[-MAX_OPERATION_RECEIPTS:]
    arrangements = state.get("arrangements")
    if isinstance(arrangements, dict) and len(arrangements) > MAX_ARRANGEMENTS:
        # Insertion order is the honest creation order; drop oldest surplus only.
        for aid in list(arrangements)[: len(arrangements) - MAX_ARRANGEMENTS]:
            arrangements.pop(aid, None)


def _bump(state: dict[str, Any], now_text: str) -> None:
    state["schema_version"] = SCHEMA_VERSION
    state["revision"] = int(state.get("revision") or 0) + 1
    state["updated_at"] = now_text
    if not state.get("created_at"):
        state["created_at"] = now_text


def _bump_subject_view(state: dict[str, Any]) -> None:
    """Advance the subject's own cursor -- hidden partner changes never do."""

    state["subject_view_revision"] = int(state.get("subject_view_revision") or 0) + 1


# ---------------------------------------------------------------------------
# Operation-key idempotency
# ---------------------------------------------------------------------------


def _core_fields(payload: Mapping[str, Any]) -> dict[str, Any]:
    return {
        key: value
        for key, value in payload.items()
        if key not in ("operation_key", "fingerprint")
    }


def _fingerprint(action: str, actor_side: str, core: Mapping[str, Any]) -> str:
    encoded = json.dumps(
        {"action": action, "actor_side": actor_side, "core": core},
        ensure_ascii=False,
        sort_keys=True,
        default=str,
    )
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _check_replay(
    state: Mapping[str, Any],
    *,
    operation_key: Optional[str],
    fingerprint: str,
    root: Optional[Path | str] = None,
    expected_revision: Optional[int] = None,
) -> Optional[dict[str, Any]]:
    """Classify a retry across the live receipts, the evicted ring and the journal."""

    if not operation_key:
        return None
    outcome, row = reconcile_evicted_or_active_op(
        root,
        state,
        operation_key,
        dict_key="operations",
        expected_revision=expected_revision,
        payload_hash=fingerprint,
    )
    if outcome == "conflict":
        raise V08MatterError(
            "OPERATION_KEY_CONFLICT",
            "the same operation_key was used for a different action",
        )
    if outcome == "expired":
        raise V08MatterError(
            "RETRY_WINDOW_EXPIRED",
            "this retry is older than the committed retention window",
        )
    if outcome not in ("hit_full", "hit_evicted") or not isinstance(row, Mapping):
        return None

    # Legacy receipts written before the guard carry a raw ``fingerprint`` field.
    legacy_fingerprint = str(row.get("fingerprint") or "")
    if legacy_fingerprint and legacy_fingerprint != fingerprint:
        raise V08MatterError(
            "OPERATION_KEY_CONFLICT",
            "the same operation_key was used for a different action",
        )

    receipt = row.get("receipt")
    if isinstance(receipt, Mapping):
        out = copy.deepcopy(dict(receipt))
        out["already_applied"] = True
        return out
    out = {
        "status": str(row.get("status") or "applied"),
        "already_applied": True,
        "operation_key": operation_key,
        "revision": row.get("revision"),
        "reconciled_from": str(row.get("reconciled_from") or "committed_op_ring"),
    }
    return out


def _store_operation(
    state: dict[str, Any],
    *,
    operation_key: Optional[str],
    fingerprint: str,
    receipt: Mapping[str, Any],
    committed_at: str = "",
) -> None:
    if not operation_key:
        return
    row = {
        "fingerprint": fingerprint,
        "receipt": copy.deepcopy(dict(receipt)),
        "status": str(receipt.get("status") or "applied"),
        "ok": str(receipt.get("status") or "applied") in ("applied", "already_applied"),
    }
    # ``stamp_receipt`` owns the monotonic ``op_seq`` so eviction is submission
    # ordered and a replay can be reconciled long after the row is trimmed.
    stamp_receipt(
        state,
        str(operation_key),
        row,
        revision=int(state.get("revision") or 0),
        dict_key="operations",
        payload_hash=fingerprint,
        committed_at=committed_at,
    )


# ---------------------------------------------------------------------------
# Subject mind-space: believed snapshot, pre-miss projection, sealing
# ---------------------------------------------------------------------------


def _capture_subject_snapshot(obj: Mapping[str, Any]) -> dict[str, Any]:
    """A lightweight immutable record of the object as the subject last saw it."""

    snapshot: dict[str, Any] = {}
    for key in _SUBJECT_SNAPSHOT_FIELDS:
        if key in obj:
            snapshot[key] = copy.deepcopy(obj.get(key))
    return snapshot


def _apply_subject_snapshot(row: dict[str, Any], snapshot: Mapping[str, Any]) -> None:
    for key in _SUBJECT_SNAPSHOT_FIELDS:
        if key in snapshot:
            row[key] = copy.deepcopy(snapshot[key])


def _refresh_subject_belief(live: dict[str, Any]) -> None:
    """The subject has just legitimately seen this object where it really is."""

    live["subject_last_seen_parent"] = live.get("parent_id")
    live["subject_last_seen_snapshot"] = _capture_subject_snapshot(live)
    live.pop("subject_unobserved_use_state", None)
    live.pop("subject_search_miss_at", None)
    live["impression_stale"] = False
    live["not_at_believed_spot"] = False
    live["last_miss_parent"] = None


def _record_subject_reach_miss(
    state: dict[str, Any], object_id: str, believed_parent: Any
) -> tuple[str, str]:
    """Freeze a safe miss: believed spot cleared, receipts clean, no real parent."""

    live = state.get("matter_objects", {}).get(object_id)
    if not isinstance(live, dict):
        return "原来的地方", "东西"
    believed_zone = _zone(state, believed_parent)
    if believed_zone is not None:
        spot = str(believed_zone.get("label_cn") or "原来的地方")
    else:
        container = _object(state, believed_parent)
        spot = str((container or {}).get("label_cn") or "原来的地方")
    label = _public_label(live)
    live["impression_stale"] = False
    live["not_at_believed_spot"] = True
    live["last_miss_parent"] = believed_parent
    # Clear the believed spot: she no longer asserts it is anywhere in particular.
    # (Legacy state may still carry ``SUBJECT_MISSING_SPOT``; the guard accepts it.)
    # Only *that* spot is negated: her frozen last impression of the thing itself
    # stays as the memory it always was -- an empty spot says nothing about a
    # thing having moved, been taken, or been given a new home.
    live["subject_last_seen_parent"] = ""
    return spot, label


def _is_sealed_from_subject(obj: Mapping[str, Any]) -> bool:
    """A sealed carrier hides its body/contents until the subject opens it."""

    if not bool(obj.get("sealed")):
        return False
    return not bool(obj.get("unsealed_for_subject") or obj.get("shared_with_subject"))


def _object_is_hidden_from_subject(
    objects: Mapping[str, Any], object_id: str, *, _depth: int = 0
) -> bool:
    """True when any real ancestor container is sealed/unopened to the subject."""

    if _depth > 8:
        return False
    obj = objects.get(object_id)
    if not isinstance(obj, Mapping):
        return False
    if _is_sealed_from_subject(obj):
        return True
    parent_id = str(obj.get("parent_id") or "")
    if not parent_id or parent_id not in objects:
        return False
    return _object_is_hidden_from_subject(objects, parent_id, _depth=_depth + 1)


#: Resting *on* a closed lid is not resting inside it: these postures stay in
#: plain sight even when the carrier itself is shut.
_OPEN_SIDED_RELATIONS: frozenset[str] = frozenset({
    "on", "draped_on", "leaning_on", "attached_to",
})


def _object_obscured_by_container(
    objects: Mapping[str, Any], object_id: str, *, _depth: int = 0
) -> bool:
    """True when a shut (or not-yet-opened) container puts the thing out of sight.

    This is the ordinary *lid* fact, one step weaker than a seal: a closed drawer,
    a lidded tin, a shut pencil box, an unopened bag.  The thing is still really
    where it is -- only her eye and her hand are stopped at the lid until she
    really opens it.  Only real ancestors count, so a book's own closed cover
    never hides the book itself.
    """

    if _depth > 8:
        return False
    obj = objects.get(object_id)
    if not isinstance(obj, Mapping):
        return False
    if str(obj.get("placement_relation") or "") in _OPEN_SIDED_RELATIONS:
        return False
    if (
        str(obj.get("placement_relation") or "") == "tucked_in"
        and str(obj.get("posture_tag") or "") == "half_showing"
    ):
        parent_id = str(obj.get("parent_id") or "")
        parent = objects.get(parent_id) if parent_id else None
        if isinstance(parent, Mapping) and not _is_sealed_from_subject(parent):
            return _object_obscured_by_container(objects, parent_id, _depth=_depth + 1)
    parent_id = str(obj.get("parent_id") or "")
    parent = objects.get(parent_id) if parent_id else None
    if not isinstance(parent, Mapping):
        return False
    if _is_sealed_from_subject(parent) or _object_open_state(parent) != "open":
        return True
    return _object_obscured_by_container(objects, parent_id, _depth=_depth + 1)


def _subject_holds_or_carries(
    objects: Mapping[str, Any], object_id: str, *, max_depth: int = MAX_CARRIER_CHAIN_DEPTH
) -> bool:
    """True when the thing itself, or any carrier holding it, is in her hand.

    A thing physically in her hand (or in a container she is carrying) travels
    with her, so it is never "somewhere else" no matter which place she is
    standing in.  Pure read of real ``held_by``/``parent_id`` rows; never
    invents a carried state.
    """

    cur = str(object_id or "")
    seen: set[str] = set()
    for _ in range(max(1, int(max_depth))):
        if not cur or cur in seen:
            return False
        seen.add(cur)
        obj = objects.get(cur)
        if not isinstance(obj, Mapping):
            return False
        if str(obj.get("held_by") or "") == "subject":
            return True
        cur = str(obj.get("parent_id") or "")
    return False


def _subject_presence_gate(
    state: Mapping[str, Any], root: Path | str, object_id: str
) -> Optional[str]:
    """Whether the thing is out of her physical reach right now, and why.

    Returns ``"not_here"`` when she is genuinely elsewhere (or mid-walk) and the
    thing is not travelling with her, ``"not_visible"`` when a shut/sealed
    container stands between them, or ``None`` when she can reach it.  Never
    names the real parent, the container or the other place.
    """

    objects = state.get("matter_objects") or {}
    presence = _subject_presence_zero_write(root)
    with_her = False
    if presence["known"]:
        loc = _derive_effective_location_readonly(
            object_id,
            objects,
            zones_by_id=state.get("zones") or {},
            perspective="actual",
            journey_doc=_read_neighborhood_journey_zero_write(root),
        )
        with_her = bool(loc.get("carried_on_journey")) or _subject_holds_or_carries(
            objects, object_id
        )
        if not with_her:
            if presence["in_transit"]:
                return "not_here"
            if str(loc.get("effective_place_id") or "home") != str(
                presence.get("place_id") or "home"
            ):
                return "not_here"
    if _object_is_hidden_from_subject(objects, object_id):
        return "not_visible"
    if _object_obscured_by_container(objects, object_id):
        return "not_visible"
    return None


def _subject_perception_block(
    state: Mapping[str, Any], root: Path | str, object_id: str
) -> Optional[str]:
    """Why *now* she cannot see or touch this object, or ``None`` when she can.

    Two real facts, both already owned elsewhere: the distance between where she
    actually is and where the thing actually is (a thing in her hand or in a
    carrier she is carrying is always with her), and a container between her eye
    and the thing (sealed / not opened / closed).  Never returns the real parent,
    the container or the other place -- only the bare fact that it is not here in
    front of her.
    """

    return _subject_presence_gate(state, root, object_id)


def _subject_believed_state(state: Mapping[str, Any], *, now_dt: Optional[datetime] = None) -> dict[str, Any]:
    """Rebuild the space as the subject believes it, with zero pre-miss truth.

    Every stale object is projected back to ``subject_last_seen_parent`` using its
    frozen snapshot; an unseen or miss-cleared object is parked at a sentinel
    parent so it is neither listed nor counted.  Sealed bodies and sealed
    containers' hidden contents are withheld.  The returned state is a deep
    copy -- callers may settle/project it freely.
    """

    believed = copy.deepcopy(dict(state))
    objects = believed.get("matter_objects")
    if not isinstance(objects, dict):
        return believed

    for object_id, obj in list(objects.items()):
        if not isinstance(obj, dict) or not _is_active(obj):
            continue
        if _object_is_hidden_from_subject(objects, str(object_id)) and not _is_sealed_from_subject(obj):
            # A hidden child of a sealed container: not part of the subject's world.
            obj["parent_id"] = SUBJECT_UNKNOWN_PARENT
            obj["_subject_hidden"] = True
            continue

        believed_parent = obj.get("subject_last_seen_parent")
        if bool(obj.get("impression_stale")):
            if believed_parent and str(believed_parent) != SUBJECT_MISSING_SPOT:
                obj["parent_id"] = believed_parent
                snapshot = obj.get("subject_last_seen_snapshot")
                if isinstance(snapshot, Mapping):
                    _apply_subject_snapshot(obj, snapshot)
                obj["impression_stale"] = False
            else:
                # Never legitimately seen, or the believed spot already missed.
                obj["parent_id"] = SUBJECT_UNKNOWN_PARENT
                obj["_subject_hidden"] = True
        elif bool(obj.get("not_at_believed_spot")):
            obj["parent_id"] = SUBJECT_UNKNOWN_PARENT
            obj["_subject_hidden"] = True
        elif not believed_parent and not (
            obj.get("returned_out") or obj.get("delivered_to_board")
        ):
            # New partner matter the subject has not encountered yet.
            obj["parent_id"] = SUBJECT_UNKNOWN_PARENT
            obj["_subject_hidden"] = True

        if _is_sealed_from_subject(obj):
            obj["inscribed_text_cn"] = None
        # A mode/page change does not imply a location miss. Keep only the old
        # use state until an actual observation, independently of physical moves.
        prior_use = obj.get("subject_unobserved_use_state")
        if isinstance(prior_use, Mapping):
            obj["use_state"] = copy.deepcopy(dict(prior_use))
        if now_dt is not None:
            _object_timers.settle_object_timers(obj, now_dt)

    return believed


# ---------------------------------------------------------------------------
# Containment, capacity and physical helpers
# ---------------------------------------------------------------------------


def _is_active(obj: Mapping[str, Any]) -> bool:
    # A consumed, discarded or returned-out object is no longer physically here.
    return not obj.get("consumed") and not obj.get("discarded") and not obj.get("returned_out")


def _active_objects(state: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    objects = state.get("matter_objects")
    if not isinstance(objects, Mapping):
        return {}
    return {str(oid): dict(obj) for oid, obj in objects.items() if isinstance(obj, Mapping) and _is_active(obj)}


def _children_of(state: Mapping[str, Any], parent_id: Any) -> list[str]:
    pid = str(parent_id or "")
    objects = state.get("matter_objects")
    if not isinstance(objects, Mapping):
        return []
    out = []
    for oid, obj in objects.items():
        if not isinstance(obj, Mapping) or not _is_active(obj):
            continue
        if str(obj.get("parent_id") or "") == pid:
            out.append(str(oid))
    return sorted(out)


def _assembled_parts_of(state: Mapping[str, Any], host_id: Any) -> list[str]:
    """Active insert parts whose ``assembled_into_id`` points at this host."""

    hid = str(host_id or "")
    if not hid:
        return []
    objects = state.get("matter_objects")
    if not isinstance(objects, Mapping):
        return []
    out = []
    for oid, obj in objects.items():
        if not isinstance(obj, Mapping) or not _is_active(obj):
            continue
        if str(obj.get("assembled_into_id") or "") == hid:
            out.append(str(oid))
    return sorted(out)


def _object(state: Mapping[str, Any], object_id: Any) -> Optional[dict[str, Any]]:
    objects = state.get("matter_objects")
    if not isinstance(objects, Mapping):
        return None
    obj = objects.get(str(object_id or ""))
    return dict(obj) if isinstance(obj, Mapping) else None


def _zone(state: Mapping[str, Any], zone_id: Any) -> Optional[dict[str, Any]]:
    zones = state.get("zones")
    if not isinstance(zones, Mapping):
        return None
    row = zones.get(str(zone_id or ""))
    return dict(row) if isinstance(row, Mapping) else None


def _ambient_for(state: Mapping[str, Any], obj: Mapping[str, Any]) -> str:
    parent_id = obj.get("parent_id")
    for _ in range(8):
        if not parent_id:
            break
        zone = _zone(state, parent_id)
        if zone is not None:
            return str(zone.get("ambient_zone") or "room")
        parent = _object(state, parent_id)
        if parent is None or not _is_active(parent):
            break
        parent_id = parent.get("parent_id")
    return "room"


def _surface_cleanliness(state: Mapping[str, Any], parent_id: Any) -> Optional[str]:
    zone = _zone(state, parent_id)
    if zone is not None:
        return str(zone.get("surface_cleanliness") or "clean")
    return None


def _zone_has_water(state: Mapping[str, Any], zone_id: Any) -> bool:
    zone = _zone(state, zone_id)
    return zone is not None and bool(zone.get("water_source"))


def _target_capacity(state: Mapping[str, Any], target_id: Any) -> Optional[int]:
    zone = _zone(state, target_id)
    if zone is not None:
        return int(zone.get("capacity_slots") or 0)
    obj = _object(state, target_id)
    if obj is not None:
        return int(obj.get("capacity_slots") or 0)
    return None


def _validate_target_exists(
    state: Mapping[str, Any],
    target_id: Any,
    *,
    root: Optional[Path | str] = None,
) -> str:
    tid = str(target_id or "").strip()
    if not tid:
        raise V08MatterError("INVALID_FIELDS", "target_parent_id is required")
    if _zone(state, tid) is None and _object(state, tid) is None and root is not None:
        # A shared custom zone is real before the first write; materialise it
        # now so the step lands in the authored place rather than a 404.
        _materialize_custom_zone(state, root, tid)
    if _zone(state, tid) is None and _object(state, tid) is None:
        raise V08MatterError("INVALID_TARGET", f"unknown target: {tid}")
    return tid


def _validate_capacity(state: Mapping[str, Any], target_id: str, *, moving_id: Optional[str] = None) -> None:
    capacity = _target_capacity(state, target_id)
    if capacity is None:
        raise V08MatterError("INVALID_TARGET", f"unknown target: {target_id}")
    if _zone(state, target_id) is None and capacity <= 0:
        raise V08MatterError("INVALID_CONTAINMENT", "that object cannot hold another object")
    children = [cid for cid in _children_of(state, target_id) if cid != moving_id]
    if len(children) >= capacity:
        if target_id == _STAGING_CORNER_ID:
            raise V08MatterError(
                "CAPACITY_FULL",
                "桌角暂放盘已放满 4 件小物，先挪开一件就能搁下",
            )
        raise V08MatterError("CAPACITY_FULL", f"target has no free slot: {target_id}")


def _validate_placement(
    state: Mapping[str, Any],
    obj: Mapping[str, Any],
    target_id: str,
    *,
    carrier_relation: Optional[str] = None,
) -> None:
    moving_id = str(obj.get("object_id") or "")
    if moving_id and moving_id == target_id:
        raise V08MatterError("INVALID_CONTAINMENT", "an object cannot contain itself")
    target_zone = _zone(state, target_id)
    target_object = _object(state, target_id)
    if target_zone is None and target_object is None:
        raise V08MatterError("INVALID_TARGET", f"unknown target: {target_id}")
    if target_object is not None:
        exterior_relations = ("draped_on", "leaning_on", "attached_to")
        moving_capacity = int(obj.get("capacity_slots") or 0)
        target_capacity_slots = int(target_object.get("capacity_slots") or 0)
        if (
            moving_capacity > 0
            and target_capacity_slots > 0
            and carrier_relation not in exterior_relations
        ):
            # Only real container *nesting* is forbidden.  A container may be
            # leant/draped/attached on the outside of another carrier without
            # consuming an interior slot.
            raise V08MatterError("INVALID_CONTAINMENT", "containers may not nest inside containers")
        if target_capacity_slots <= 0:
            # A capacity-0 carrier is furniture/surface: something may sit
            # plainly on it or be leant/draped/attached on its *outside* --
            # that uses no interior slot and is not container nesting.
            # A page marker tucked between pages also takes no interior slot,
            # and ``_validate_carrier_relation`` still proves the target really
            # has pages/pocket/container before that is allowed.  Inside
            # placement still needs a real container/pocket.
            if carrier_relation in exterior_relations or carrier_relation in ("on", "tucked_in"):
                return
            raise V08MatterError("INVALID_CONTAINMENT", "target cannot contain another object")
    if target_zone is not None and target_zone.get("surface_cleanliness") == "soiled" and obj.get("paper_like"):
        raise V08MatterError("SURFACE_SOILED", "the surface is soiled; paper would be ruined")
    if target_object is not None and carrier_relation in ("draped_on", "leaning_on", "attached_to"):
        # Resting on the outside never consumes the carrier's interior slot.
        return
    _validate_capacity(state, target_id, moving_id=moving_id or None)


def _object_open_state(obj: Mapping[str, Any]) -> str:
    """The carrier's real open/closed state; ``sealed`` counts as closed."""

    profile = obj.get("matter_profile") if isinstance(obj.get("matter_profile"), Mapping) else {}
    raw = obj.get("open_state")
    if raw is None and isinstance(profile, Mapping):
        raw = profile.get("open_state")
    state = str(raw or "open").strip().lower()
    if state not in _OPEN_STATES:
        state = "open"
    if bool(obj.get("sealed")) and not bool(obj.get("unsealed_for_subject")):
        return "closed"
    return state


def _carrier_capabilities(obj: Mapping[str, Any]) -> dict[str, bool]:
    """Bounded derived capabilities from plain fields + an authored profile."""

    profile = obj.get("matter_profile") if isinstance(obj.get("matter_profile"), Mapping) else {}
    capacity = int(obj.get("capacity_slots") or profile.get("capacity_slots") or 0)
    caps = {
        "container": capacity > 0 or str(obj.get("item_kind") or "") == "vessel",
        "pocketable": False,
        # A declarative readable capability is the generic "this thing has
        # pages" fact; it is never inferred from a title or goods name.
        "readable": _general_use.declares_readable_capability(obj),
        "surface": True,
    }
    for source in (obj, profile):
        if not isinstance(source, Mapping):
            continue
        if source.get("container") is True or source.get("is_container") is True:
            caps["container"] = True
        for key in ("readable", "book", "notebook", "pages", "page_count"):
            value = source.get(key)
            if value is True or (isinstance(value, int) and not isinstance(value, bool) and value > 0):
                caps["readable"] = True
        for key in ("pocket", "pocketable", "folder", "envelope"):
            value = source.get(key)
            if value is True or (isinstance(value, int) and not isinstance(value, bool) and value > 0):
                caps["pocketable"] = True
        raw_tags = source.get("tags") or source.get("traits") or source.get("capabilities")
        if isinstance(raw_tags, str):
            raw_tags = [raw_tags]
        if isinstance(raw_tags, (list, tuple)):
            tokens = {str(tag).strip().lower() for tag in raw_tags}
            if tokens & {"container", "vessel"}:
                caps["container"] = True
            if tokens & {"pocket", "pocketable", "folder", "envelope", "page"}:
                caps["pocketable"] = True
            if tokens & {"book", "readable", "notebook", "pages"}:
                caps["readable"] = True
    haystack = " ".join(
        str(value)
        for value in (
            obj.get("object_id"),
            obj.get("label_cn"),
            obj.get("kind"),
            obj.get("item_kind"),
            profile.get("kind") if isinstance(profile, Mapping) else None,
            " ".join(str(v) for v in profile.values()) if isinstance(profile, Mapping) else None,
        )
        if value is not None
    ).lower()
    if any(token in haystack for token in _POCKETABLE_TOKENS):
        caps["pocketable"] = True
    return caps


def _object_portability(obj: Mapping[str, Any]) -> str:
    """``fixed`` only when the object (or its profile) declares it; else portable."""

    profile = obj.get("matter_profile") if isinstance(obj.get("matter_profile"), Mapping) else {}
    raw = obj.get("portability")
    if raw is None and isinstance(profile, Mapping):
        raw = profile.get("portability")
    return str(raw or "portable").strip().lower() or "portable"


def _object_container_capacity(obj: Mapping[str, Any]) -> int:
    """Honest interior capacity declared on the row or its matter profile."""

    profile = obj.get("matter_profile") if isinstance(obj.get("matter_profile"), Mapping) else {}
    for source in (obj, profile):
        if not isinstance(source, Mapping):
            continue
        for key in ("container_capacity", "capacity_slots"):
            value = source.get(key)
            if isinstance(value, int) and not isinstance(value, bool) and value > 0:
                return int(value)
    return 0


def _object_is_portable_carrier(obj: Mapping[str, Any]) -> bool:
    """Can this real object be carried out with things inside it?

    Any authored container qualifies -- capacity on the row/profile, a real
    container capability, or a plain carrier ``kind``.  Only an explicitly
    ``fixed`` fixture (a built-in shelf, a cabinet) is refused.
    """

    if _object_portability(obj) == "fixed":
        return False
    if _object_container_capacity(obj) > 0:
        return True
    if _carrier_capabilities(obj)["container"]:
        return True
    profile = obj.get("matter_profile") if isinstance(obj.get("matter_profile"), Mapping) else {}
    kind = str(obj.get("kind") or profile.get("kind") or "").strip().lower()
    return kind in _PORTABLE_CARRIER_KINDS


def _carrier_object_row(
    carrier_id: str,
    preset: Mapping[str, Any],
    *,
    parent_id: str,
) -> dict[str, Any]:
    """Materialise one preset carrier as ordinary matter data."""

    capacity = int(preset.get("container_capacity") or 0)
    row = _object_row(
        str(carrier_id),
        str(preset.get("name_cn") or carrier_id),
        item_kind=str(preset.get("item_kind") or "everyday"),
        parent_id=str(parent_id),
        capacity_slots=capacity,
        visibility="shared",
    )
    kind = str(preset.get("kind") or "")
    portability = str(preset.get("portability") or "portable")
    surface_support = bool(preset.get("surface_support", False))
    if kind:
        row["kind"] = kind
    row["portability"] = portability
    row["surface_support"] = surface_support
    row["matter_profile"] = {
        "kind": kind or "bag",
        "container": capacity > 0,
        "capacity_slots": capacity,
        "container_capacity": capacity,
        "open_state": "open",
        "portability": portability,
        "surface_support": surface_support,
    }
    return row


def _ensure_carrier_zone(state: dict[str, Any], zone_id: Any) -> str:
    """The place a newly materialised carrier lives; a missing zone is authored."""

    zid = str(zone_id or "").strip() or "entry_door"
    if _zone(state, zid) is not None or _object(state, zid) is not None:
        return zid
    label = "门口" if zid == "entry_door" else zid
    state.setdefault("zones", {})[zid] = _zone_row(
        zid, label, ambient_zone="room", water_source=False, capacity_slots=2
    )
    return zid


def _read_neighborhood_journey_zero_write(root: Path | str) -> Optional[dict[str, Any]]:
    """The real journey record, read strictly zero-write (never created)."""

    path = Path(root) / "world" / "v04_neighborhood_state.json"
    doc = _read_json_zero_write(path)
    if not isinstance(doc, Mapping):
        return None
    journey = doc.get("journey")
    return dict(journey) if isinstance(journey, Mapping) else None


#: Where each real lender's hand-over physically happens (v0.4 Ch.39 §三 出行 /
#: Ch.42 §三 借还).  A shelf item lives at the street corner; a book lives in the
#: bookshop.  Borrowing is a hand-over at that spot, never a remote delivery.
_LOAN_HANDOVER_PLACES: dict[str, str] = {
    "shared_shelf": "street_corner",
    "bookstore": "bookstore",
}
#: Where a real return can be handed back.  A closed bookshop still takes the
#: book at its porch return box (Ch.42 §三), so the doorstep counts for books.
_LOAN_RETURN_PLACES: dict[str, frozenset[str]] = {
    "shared_shelf": frozenset({"street_corner"}),
    "bookstore": frozenset({"bookstore", "porch"}),
}
#: Zones that physically sit inside the flat.  Acting on them from the street or
#: mid-walk would be a teleport, so a home-bound act needs her to be home.
_HOME_ZONE_IDS: frozenset[str] = frozenset({
    "home_desk", "home_staging_corner", "home_fridge", "home_fridge_door",
    "kitchen_counter", "kitchen_stove", "dining_table", "kitchen_sink",
    "subject_private_drawer", "window_side", "window_sill", "home_rack",
})

#: How long one honest look that came up empty keeps the same search out of her
#: daily candidates.  Not finding something is a real ending: she may let it be
#: for a while and pick it up later instead of being handed it every round.
SUBJECT_SEARCH_BACKOFF_MINUTES = 120


def _subject_search_is_resting(obj: Mapping[str, Any], now_dt: datetime) -> bool:
    """True while a look that already failed is still fresh enough to leave be."""

    last = _parse_iso(obj.get("subject_search_miss_at"))
    if last is None:
        return False
    return now_dt < (last + timedelta(minutes=SUBJECT_SEARCH_BACKOFF_MINUTES))


def _subject_presence_zero_write(root: Path | str) -> dict[str, Any]:
    """Where the subject really is right now, read zero-write from the journey.

    ``known`` stays False on an instance that never ran the v0.4 neighborhood, so
    a pure matter world is never blocked by a place it does not have.  ``place_id``
    is ``None`` while she is genuinely walking between places -- mid-transit is a
    real state, not a place, and nothing at either end may be touched from it.
    """

    journey = _read_neighborhood_journey_zero_write(root)
    if journey is None:
        return {"known": False, "in_transit": False, "place_id": None, "state": None}
    state_label = str(journey.get("state") or "").strip().lower()
    place_raw = str(journey.get("current_place_id") or "").strip()
    if state_label in ("in_transit", "paused_at_node") and not place_raw:
        return {"known": True, "in_transit": True, "place_id": None, "state": state_label}
    place_id = place_raw or "home"
    return {"known": True, "in_transit": False, "place_id": place_id, "state": state_label}


#: A borrowed thing only lends a hand with cutting when it really can cut: a
#: ruler's steel edge, a blade, a pair of scissors.  A pack of spring clips is a
#: perfectly good borrowed tool and a perfectly useless knife, so it never turns
#: into one just because it happens to be on loan.
_CUTTING_TOOL_TOKENS: tuple[str, ...] = (
    "刀", "剪", "尺", "裁", "刃", "锯",
    "knife", "scissor", "cutter", "ruler", "blade", "shears", "saw",
)


def _object_cuts_paper(obj: Mapping[str, Any]) -> bool:
    """Does this real object plausibly serve as a cutting edge?"""

    haystack = _object_haystack(obj).lower()
    return any(token in haystack for token in _CUTTING_TOOL_TOKENS)


def _believed_parent_of(obj: Mapping[str, Any]) -> str:
    """The carrier the subject may act on -- never the God-view real parent."""

    if bool(obj.get("not_at_believed_spot")):
        return ""
    believed = obj.get("subject_last_seen_parent")
    if bool(obj.get("impression_stale")):
        if believed in (None, "", SUBJECT_MISSING_SPOT, SUBJECT_UNKNOWN_PARENT):
            return ""
        return str(believed)
    if believed not in (None, "", SUBJECT_MISSING_SPOT, SUBJECT_UNKNOWN_PARENT):
        return str(believed)
    return str(obj.get("parent_id") or "")


def _ancestor_object_ids(
    objects_map: Mapping[str, Any],
    start_id: Any,
    *,
    max_depth: int = MAX_CARRIER_CHAIN_DEPTH,
) -> list[str]:
    """Nearest-first real object ancestors, bounded and cycle-safe."""

    out: list[str] = []
    cur = str(start_id or "")
    seen = {cur}
    for _ in range(max_depth):
        obj = objects_map.get(cur)
        if not isinstance(obj, Mapping):
            break
        parent = str(obj.get("parent_id") or "")
        if not parent or parent not in objects_map or parent in seen:
            break
        out.append(parent)
        seen.add(parent)
        cur = parent
    return out


def _derive_effective_location_readonly(
    obj_id: str,
    objects_map: Mapping[str, Any],
    *,
    zones_by_id: Mapping[str, Any],
    perspective: str,
    journey_doc: Optional[Mapping[str, Any]] = None,
    max_depth: int = MAX_CARRIER_CHAIN_DEPTH,
) -> dict[str, Any]:
    """Derive a live effective zone/place along the carrier chain; never writes.

    The child rows are never rewritten when a parent carrier moves: this walks
    the (real, or for ``perspective == "subject"`` the believed) ``parent_id``
    chain on every projection instead.  A stale or miss-cleared belief stops the
    walk, so a hidden partner move can never be inferred from a derived zone.
    """

    objects = objects_map if isinstance(objects_map, Mapping) else {}
    zones = zones_by_id if isinstance(zones_by_id, Mapping) else {}
    oid = str(obj_id or "")
    believed = str(perspective or "") == "subject"

    chain: list[str] = []
    effective_zone_id: Optional[str] = None
    cur = oid
    seen = {oid}
    for _ in range(max(1, int(max_depth))):
        obj = objects.get(cur)
        if not isinstance(obj, Mapping):
            break
        parent = _believed_parent_of(obj) if believed else str(obj.get("parent_id") or "")
        if not parent:
            break
        if parent in zones:
            effective_zone_id = parent
            break
        if parent in objects:
            if parent in seen:
                break
            chain.append(parent)
            seen.add(parent)
            cur = parent
            continue
        # An authored anchor the caller did not hand in is still the real root.
        effective_zone_id = parent
        break

    carried_ids: list[str] = []
    journey = journey_doc if isinstance(journey_doc, Mapping) else None
    if journey is not None:
        raw_carried = journey.get("carried_item_ids")
        if isinstance(raw_carried, (list, tuple)):
            carried_ids = [str(item) for item in raw_carried if str(item or "").strip()]
    # The v0.4 journey records the *lender* item id on borrow (e.g. ``paper_ruler``),
    # while the home mirror is ``nb_<ring>_<item>``.  Additive only: a borrowed
    # mirror also counts as carried when its lender id is on the journey, so the
    # two id spaces line up without touching the v0.4 ledger.
    carried_lookup = list(([oid] + chain))
    self_obj = objects.get(oid)
    if isinstance(self_obj, Mapping):
        self_meta = self_obj.get("loan_meta")
        if isinstance(self_meta, Mapping):
            nb_id = str(self_meta.get("neighborhood_item_id") or "")
            if nb_id:
                carried_lookup.append(nb_id)
    carried_on_journey = bool(carried_ids) and any(
        candidate in carried_ids for candidate in carried_lookup
    )
    if carried_on_journey and journey is not None:
        journey_state = str(journey.get("state") or "")
        if journey_state == "in_transit":
            effective_place_id = "in_transit"
        else:
            effective_place_id = str(journey.get("current_place_id") or "home") or "home"
    else:
        effective_place_id = "home"

    return {
        "object_id": oid,
        "effective_zone_id": effective_zone_id,
        "effective_place_id": effective_place_id,
        "carrier_chain": chain,
        "carried_on_journey": bool(carried_on_journey),
        "root_carrier_id": chain[-1] if chain else oid,
    }


def _default_placement_relation(state: Mapping[str, Any], target_id: str) -> str:
    target_object = _object(state, target_id)
    if target_object is not None and int(target_object.get("capacity_slots") or 0) > 0:
        return "inside"
    return "on"


def _validate_carrier_relation(
    state: Mapping[str, Any],
    target_id: str,
    relation: str,
    anchor_page: Optional[int],
) -> None:
    """Carrier laws for one real relation; never invents a capability."""

    if anchor_page is not None and relation != "tucked_in":
        raise V08MatterError("INVALID_FIELDS", "anchor_page is only meaningful for tucked_in")
    target_object = _object(state, target_id)
    if target_object is None:
        # A zone has a real surface/slot capacity; every relation is legal there.
        return
    caps = _carrier_capabilities(target_object)
    if relation == "inside":
        if not caps["container"]:
            raise V08MatterError("INVALID_CONTAINMENT", "that carrier has no container capacity")
        if _object_open_state(target_object) == "closed":
            raise V08MatterError("INVALID_CONTAINMENT", "open that carrier before placing something inside")
    elif relation == "tucked_in":
        if not (caps["container"] or caps["pocketable"] or caps["readable"]):
            raise V08MatterError("INVALID_CONTAINMENT", "that carrier has no pages or pocket to tuck into")
        if _object_open_state(target_object) == "closed":
            raise V08MatterError("INVALID_CONTAINMENT", "open that carrier before tucking something in")
    elif relation in ("draped_on", "leaning_on", "attached_to"):
        if _object_open_state(target_object) == "closed" and relation == "leaning_on":
            raise V08MatterError("INVALID_CONTAINMENT", "cannot lean on a closed carrier")
        if bool(target_object.get("sealed")) and not bool(target_object.get("unsealed_for_subject")):
            raise V08MatterError("INVALID_CONTAINMENT", "that carrier is sealed")


def _intrinsic_posture(posture: Any) -> str:
    value = str(posture or "")
    return value if value in INTRINSIC_POSTURES else ""


def _clear_carrier_binding(obj: dict[str, Any], *, relation: str = "") -> None:
    """Break a carrier-bound relation while preserving intrinsic traces."""

    obj["placement_relation"] = relation
    obj["anchor_page"] = None
    if str(obj.get("posture_tag") or "") in CARRIER_BOUND_POSTURES:
        obj["posture_tag"] = ""


def _break_arrangements_for_member(
    state: dict[str, Any],
    member_id: str,
    *,
    now_text: str,
    reason: str,
    actor_side: str,
) -> list[str]:
    """Stamp an honest break on every arrangement this member belonged to."""

    broken: list[str] = []
    arrangements = state.get("arrangements")
    if not isinstance(arrangements, dict):
        return broken
    for aid, record in arrangements.items():
        if not isinstance(record, dict):
            continue
        members = record.get("member_ids")
        if not isinstance(members, list) or member_id not in [str(m) for m in members]:
            continue
        if record.get("broken_at"):
            continue
        record["broken_at"] = now_text
        record["invalidated_reason"] = reason
        record["invalidated_by"] = actor_side
        broken.append(str(aid))
    return broken


def _new_object_id(prefix: str, *parts: Any) -> str:
    digest = hashlib.sha256(
        ("|".join(str(part) for part in parts)).encode("utf-8")
    ).hexdigest()[:12]
    return f"{prefix}_{digest}"


# ---------------------------------------------------------------------------
# Time-based physics (settle in place; projection settles a deep copy)
# ---------------------------------------------------------------------------


def _anchor_object_clocks_if_needed(
    state: Mapping[str, Any],
    obj: dict[str, Any],
    *,
    now_text: str,
    old_ambient: Optional[str] = None,
) -> None:
    """Anchor thermal/freshness clocks when matter is first seen or moved.

    A freshly materialised custom object carries no clock anchors.  With
    ``last_thermal_at`` left ``None``, ``_settle_object`` computes zero elapsed
    minutes forever and the item never chills; a perishable with no freshness
    anchor never starts its exposure clock at all.  Re-anchoring on an ambient
    change also stops time spent in the old zone being credited to the new one.
    """

    new_ambient = _ambient_for(state, obj)
    if obj.get("last_thermal_at") is None or (
        old_ambient is not None and old_ambient != new_ambient
    ):
        obj["last_thermal_at"] = now_text
        obj["state_clock_iso"] = now_text

    shelf_life = obj.get("shelf_life_hours")
    if (
        isinstance(shelf_life, (int, float))
        and not isinstance(shelf_life, bool)
        and float(shelf_life) > 0
    ):
        if not obj.get("freshness_anchor_at"):
            obj["freshness_anchor_at"] = now_text
        if not obj.get("freshness_settled_at"):
            obj["freshness_settled_at"] = now_text
        if str(obj.get("freshness") or "non_perishable") == "non_perishable":
            obj["freshness"] = "fresh"


def _read_microzone_env_zero_write(
    root: Path | str,
    now_text: str,
) -> Optional[dict[str, Any]]:
    """Lazy, failure-tolerant read of the real micro-zone conditions.

    Returns ``None`` when the optional ecology module is unavailable or errors,
    so every legacy behaviour stays byte-identical when it is unused.
    """

    try:
        from components.world.scripts import v08_microzone_ecology as microzone
    except Exception:  # noqa: BLE001 - flat path or a partially loaded package
        try:
            import v08_microzone_ecology as microzone  # type: ignore[no-redef]
        except Exception:  # noqa: BLE001 - absent module means no coupling
            return None
    try:
        env = microzone.resolve_local_conditions_zero_write(root, now_iso=now_text)
    except Exception:  # noqa: BLE001 - a broken optional state is simply absent
        return None
    return dict(env) if isinstance(env, Mapping) else None


def _zone_id_for(state: Mapping[str, Any], obj: Mapping[str, Any]) -> Optional[str]:
    """The zone a (possibly nested) object physically sits in."""

    parent_id = obj.get("parent_id")
    for _ in range(8):
        if not parent_id:
            return None
        pid = str(parent_id)
        if _zone(state, pid) is not None:
            return pid
        parent = _object(state, pid)
        if parent is None or not _is_active(parent):
            return None
        parent_id = parent.get("parent_id")
    return None


def _object_lights(state: Mapping[str, Any], root: Path | str, now_text: str,
                   *, actor_side: str) -> dict[str, str]:
    from components.world.scripts import v08_microzone_ecology as microzone
    from components.world.scripts.v08_object_lighting import lighting_at_objects

    objects = {oid: obj for oid, obj in _active_objects(state).items()
               if not obj.get("_subject_hidden")
               and not (actor_side == "partner" and _is_private_object(state, obj))}
    ambient = microzone.read_ambient_lights_zero_write(root, now_iso=now_text)
    zone_lights = {}
    for zid, zone in (state.get("zones") or {}).items():
        spot = _ZONE_TO_MICROZONE_SPOT.get(zid)
        # Existing indoor surfaces share room ambient light; unrecognised outdoor
        # locations stay unknown, never gain light from an object name.
        if spot is None and zone.get("ambient_zone") == "room":
            spot = "desk_inner"
        zone_lights[zid] = ambient.get(spot, "unknown")
    return lighting_at_objects(objects, state.get("zones") or {}, zone_lights)


def _note_familiar_contact(
    state: Mapping[str, Any],
    obj: Any,
    *,
    zone_id: Optional[str] = None,
) -> None:
    """Track organic subject use at one zone; two real contacts anchor the spot.

    This is deliberately act-driven only.  A partner silently moving an object
    never calls into here, so an unfamiliar item cannot conjure an expectation.
    """

    if not isinstance(obj, dict):
        return
    zone = str(zone_id or _zone_id_for(state, obj) or "").strip()
    if not zone:
        return
    raw_hits = obj.get("familiar_spot_hits")
    hits = raw_hits if isinstance(raw_hits, int) and not isinstance(raw_hits, bool) and raw_hits >= 0 else 0
    if str(obj.get("familiar_spot_zone_id") or "") == zone:
        hits += 1
    else:
        obj["familiar_spot_zone_id"] = zone
        hits = 1
    obj["familiar_spot_hits"] = hits
    if hits >= 2:
        obj["familiar_spot_anchor_zone"] = zone

    # v0.5 Step 3: habitual slot forms after >= 3 consecutive returns without
    # any artificial affection points.
    raw_consec = obj.get("consecutive_returns")
    consec = raw_consec if isinstance(raw_consec, int) and not isinstance(raw_consec, bool) and raw_consec >= 0 else 0
    if str(obj.get("preferred_home_slot") or "") == zone:
        consec += 1
    else:
        obj["preferred_home_slot"] = zone
        consec = 1
    obj["consecutive_returns"] = consec
    obj["is_habitual_slot"] = consec >= 3


# ---------------------------------------------------------------------------
# Ch.111 emergent zero-LLM matter reaction helpers (pure in-memory physics)
# ---------------------------------------------------------------------------

_HOT_COLD_CLASH_MINUTES = 15.0
_BREEZE_PAGE_FLIP_MINUTES = 5.0
_MINI_IRON_MINUTES = 10.0
_DEHUMIDIFIER_MINUTES = 90.0

_CLOTH_FABRIC_TOKENS: tuple[str, ...] = (
    "cloth", "fabric", "towel", "scarf", "cotton", "linen", "felt",
    "knit", "fleece", "rag", "handkerchief", "cozy", "textile", "yarn", "blanket",
    "wool", "布", "织物", "毛巾", "围巾", "手帕", "毛衣", "绒", "棉", "麻",
    "毛线", "针织", "毡", "毯", "方巾", "丝巾", "茶壶套", "保温套",
)
_GLASS_TRANSPARENT_TOKENS: tuple[str, ...] = ("glass", "transparent", "玻璃", "透明")
_GLASS_JAR_TOKENS: tuple[str, ...] = ("jar", "lantern", "罐")
_OPAQUE_VESSEL_TOKENS: tuple[str, ...] = (
    "ceramic", "porcelain", "clay", "pottery", "metal", "tin", "iron",
    "aluminum", "aluminium", "steel", "wood", "wooden", "paper", "opaque",
    "瓷", "陶", "铁", "铝", "锡", "钢", "木", "纸", "不透明", "易拉罐",
)
_CANDLE_TOKENS: tuple[str, ...] = ("candle", "蜡烛", "烛")
_EXTERIOR_PLACEMENT_RELATIONS: frozenset[str] = frozenset({
    "draped_on", "leaning_on", "attached_to",
})
_BREEZE_FLIP_ZONES: frozenset[str] = frozenset({
    "window_side", "window_sill", "home_desk",
})
_ZONE_TO_MICROZONE_SPOT: dict[str, str] = {
    "window_side": "window_side",
    "window_sill": "window_side",
    "porch_eaves": "porch_eaves",
    "porch": "porch_eaves",
    "balcony": "porch_eaves",
    "open_yard": "open_yard",
    "yard": "open_yard",
    "yard_line": "open_yard",
    "yard_bench": "open_yard",
    "home_desk": "desk_inner",
    "desk_inner": "desk_inner",
    "entry_door": "entryway",
    "home_entrance": "entryway",
    "entryway": "entryway",
}


def _object_haystack(obj: Mapping[str, Any]) -> str:
    profile = obj.get("matter_profile") if isinstance(obj.get("matter_profile"), Mapping) else {}
    parts: list[str] = []
    for value in (
        obj.get("object_id"),
        obj.get("label_cn"),
        obj.get("kind"),
        profile.get("material") if isinstance(profile, Mapping) else None,
        profile.get("kind") if isinstance(profile, Mapping) else None,
    ):
        if value is not None:
            parts.append(str(value))
    if isinstance(profile, Mapping):
        for seq_key in ("tags", "traits"):
            raw = profile.get(seq_key)
            if isinstance(raw, str):
                parts.append(raw)
            elif isinstance(raw, (list, tuple)):
                parts.extend(str(item) for item in raw if item is not None)
    return " ".join(parts).lower()


def _is_interior_child(obj: Mapping[str, Any]) -> bool:
    if not _is_active(obj) or obj.get("held_by"):
        return False
    return str(obj.get("placement_relation") or "") not in _EXTERIOR_PLACEMENT_RELATIONS


def _is_cloth_fabric_part(part: Mapping[str, Any]) -> bool:
    if not _is_active(part):
        return False
    if str(part.get("fit_status") or "") != "fitted":
        return False
    if str(part.get("moisture") or "dry") != "dry":
        return False
    if bool(part.get("paper_like")) or str(part.get("item_kind") or "") == "paper":
        return False
    haystack = _object_haystack(part)
    return any(tok in haystack for tok in _CLOTH_FABRIC_TOKENS)


def _vessel_has_dry_cloth_cozy(state: Mapping[str, Any], vessel: Mapping[str, Any]) -> bool:
    if not _is_active(vessel) or str(vessel.get("item_kind") or "") != "vessel":
        return False
    vid = str(vessel.get("object_id") or "")
    if not vid:
        return False
    for part_id in _assembled_parts_of(state, vid):
        part = _object(state, part_id)
        if part is not None and _is_cloth_fabric_part(part):
            return True
    return False


def _is_clean_glass_jar_vessel(obj: Optional[Mapping[str, Any]]) -> bool:
    if not isinstance(obj, Mapping) or not _is_active(obj):
        return False
    if str(obj.get("item_kind") or "") != "vessel":
        return False
    if str(obj.get("cleanliness") or "clean") != "clean":
        return False
    profile = obj.get("matter_profile") if isinstance(obj.get("matter_profile"), Mapping) else {}
    if isinstance(profile, Mapping) and profile.get("transparent") is True:
        return True
    haystack = _object_haystack(obj)
    if any(tok in haystack for tok in _GLASS_TRANSPARENT_TOKENS):
        return True
    if any(tok in haystack for tok in _OPAQUE_VESSEL_TOKENS):
        return False
    return any(tok in haystack for tok in _GLASS_JAR_TOKENS)


def _is_lit_candle(obj: Mapping[str, Any]) -> bool:
    if str(obj.get("thermal") or "room") not in ("hot", "warm"):
        return False
    haystack = _object_haystack(obj)
    return any(tok in haystack for tok in _CANDLE_TOKENS)


def _zone_draft_state(
    env: Optional[Mapping[str, Any]],
    zone_id: Optional[str],
) -> str:
    if not isinstance(env, Mapping):
        return "calm"
    zid = str(zone_id or "")
    spots = env.get("spots")
    if isinstance(spots, Sequence) and not isinstance(spots, (str, bytes)):
        spot_id = _ZONE_TO_MICROZONE_SPOT.get(zid)
        if spot_id:
            for row in spots:
                if isinstance(row, Mapping) and str(row.get("spot_id") or "") == spot_id:
                    draft = str(row.get("draft_state") or "").strip()
                    if draft:
                        return draft
        for row in spots:
            if isinstance(row, Mapping) and str(row.get("spot_id") or "") == "desk_inner":
                draft = str(row.get("draft_state") or "").strip()
                if draft:
                    return draft
    direct = str(env.get("draft_state") or "").strip()
    if direct:
        return direct
    weather = str(env.get("weather") or "")
    window_state = str(env.get("window_state") or "")
    airflow = str(env.get("airflow") or "")
    if zid in ("window_side", "window_sill"):
        if weather == "rain" and window_state in ("open", "ajar"):
            return "rain_splash"
        if window_state in ("open", "ajar"):
            return "breeze"
    if zid in ("open_yard", "yard", "yard_line", "yard_bench"):
        if weather in ("drizzle", "rain"):
            return "rain_splash"
        if airflow == "strong":
            return "breeze"
    if zid in ("porch_eaves", "porch", "balcony") and airflow == "strong":
        return "breeze"
    return "calm"


def _clock_elapsed_minutes(
    obj: Mapping[str, Any],
    now_dt: datetime,
    primary_keys: tuple[str, ...],
    fallback_keys: tuple[str, ...] = ("state_clock_iso",),
) -> float:
    vals = [
        _minutes_since(obj.get(key), now_dt)
        for key in primary_keys
        if _parse_iso(obj.get(key)) is not None
    ]
    if vals:
        return min(vals)
    for key in fallback_keys:
        if _parse_iso(obj.get(key)) is not None:
            return _minutes_since(obj.get(key), now_dt)
    return 0.0


def _arrangement_is_live(state: Mapping[str, Any], record: Mapping[str, Any]) -> bool:
    if record.get("broken_at"):
        return False
    zone_id = str(record.get("zone_or_carrier_id") or "")
    members = [str(item) for item in (record.get("member_ids") or []) if str(item)]
    if len(members) < 2:
        return False
    objects = state.get("matter_objects")
    if not isinstance(objects, Mapping):
        return False
    for member_id in members:
        member = objects.get(member_id)
        if not isinstance(member, Mapping) or not _is_active(member):
            return False
        if member.get("held_by"):
            return False
        if str(member.get("parent_id") or "") != zone_id:
            return False
    return True


_WATER_RING_LABEL_TOKENS: tuple[str, ...] = (
    "水渍",
    "茶渍",
    "水环",
    "茶环",
    "杯印",
    "水圈",
    "茶圈",
    "water_ring",
    "tea_ring",
    "cup_ring",
)

_FRIDGE_CARTON_FLAVOR_TOKENS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("soy_milk", ("豆乳", "豆奶", "soy_milk", "soymilk", "soy milk")),
    ("oat_milk", ("燕麦奶", "燕麦乳", "oat_milk", "oatmilk", "oat milk")),
    ("almond_milk", ("杏仁奶", "杏仁乳", "almond_milk", "almondmilk")),
    ("coconut_milk", ("椰奶", "椰乳", "coconut_milk", "coconutmilk")),
    ("plant_milk", ("植物奶", "plant_milk", "plantmilk", "plant milk")),
    ("fresh_milk", ("鲜奶", "\u725b\u5976", "fresh_milk", "milk_carton", "milk")),
)


def _is_tabletop_water_ring(state: Mapping[str, Any], obj: Mapping[str, Any]) -> bool:
    del state
    if bool(obj.get("is_water_ring")) or obj.get("ring_dry_center_ratio") is not None:
        return True
    corpus = f"{str(obj.get('object_id') or '')} {str(obj.get('label_cn') or '')}".lower()
    return any(tok in corpus for tok in _WATER_RING_LABEL_TOKENS)


def _effective_dry_minutes(obj: Mapping[str, Any], *, sheltered_slow_drying: bool = False) -> float:
    raw = obj.get("ring_dry_minutes")
    if isinstance(raw, (int, float)) and not isinstance(raw, bool) and float(raw) > 0:
        base = float(raw)
    else:
        base = _DRY_MINUTES
    return base * (2.0 if sheltered_slow_drying else 1.0)


def _current_ring_dry_center_ratio(obj: Mapping[str, Any]) -> float:
    raw = obj.get("ring_dry_center_ratio")
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        val = float(raw)
        if 0.0 <= val <= 1.0:
            return round(val, 4)
        return round(max(0.0, min(1.0, val)), 4)
    return 1.0 if str(obj.get("moisture") or "dry") == "dry" else 0.0


def _has_plate_lid_cover(state: Mapping[str, Any], obj: Mapping[str, Any]) -> bool:
    if bool(obj.get("plate_lid_covered")):
        return True
    direct_parent = _object(state, obj.get("parent_id"))
    if (
        direct_parent is not None
        and _is_interior_child(obj)
        and bool(direct_parent.get("plate_lid_covered"))
    ):
        return True
    return False


def _classify_fridge_milk_carton_flavor(obj: Mapping[str, Any]) -> Optional[str]:
    corpus = f"{str(obj.get('object_id') or '')} {str(obj.get('label_cn') or '')}".lower()
    for flavor, tokens in _FRIDGE_CARTON_FLAVOR_TOKENS:
        if any(tok in corpus for tok in tokens):
            return flavor
    return None


def _is_unopened_carton(obj: Mapping[str, Any]) -> bool:
    if not _is_active(obj):
        return False
    open_st = str(obj.get("open_state") or "closed").strip().lower()
    if open_st == "open":
        return False
    p_total = obj.get("portions_total")
    p_left = obj.get("portions_left")
    if (
        isinstance(p_total, int)
        and not isinstance(p_total, bool)
        and isinstance(p_left, int)
        and not isinstance(p_left, bool)
        and p_left < p_total
    ):
        return False
    return True


def _detect_and_record_fridge_duplicate_collision(
    state: dict[str, Any],
    incoming_obj: Mapping[str, Any],
    target_id: str,
    *,
    now_text: str,
) -> Optional[dict[str, Any]]:
    """Ch.114: Detect duplicate unopened milk/soy/oat carton in home_fridge; keep both honest bottles."""
    if str(target_id or "") != "home_fridge":
        return None
    flavor = _classify_fridge_milk_carton_flavor(incoming_obj)
    if flavor is None or not _is_unopened_carton(incoming_obj):
        return None

    incoming_id = str(incoming_obj.get("object_id") or "")
    objects = state.get("matter_objects")
    if not isinstance(objects, Mapping):
        return None

    matches: list[Mapping[str, Any]] = []
    for oid in sorted(objects):
        if oid == incoming_id:
            continue
        other = objects[oid]
        if not isinstance(other, Mapping) or not _is_active(other):
            continue
        if str(other.get("parent_id") or "") != "home_fridge":
            continue
        if _classify_fridge_milk_carton_flavor(other) == flavor and _is_unopened_carton(other):
            matches.append(other)

    if not matches:
        return None

    existing = matches[0]
    existing_id = str(existing.get("object_id") or "")
    existing_label = str(existing.get("label_cn") or existing_id)
    new_label = str(incoming_obj.get("label_cn") or incoming_id)
    collision = {
        "detected": True,
        "zone_id": "home_fridge",
        "flavor": flavor,
        "existing_object_id": existing_id,
        "existing_label_cn": existing_label,
        "new_object_id": incoming_id,
        "new_label_cn": new_label,
        "unopened_count": len(matches) + 1,
        "both_kept": True,
        "cue_cn": f"冰箱门后原来还有一盒没拆的{existing_label}，这下两盒排在一起了。",
        "at": now_text,
    }
    state["fridge_duplicate_collision"] = copy.deepcopy(collision)
    history = state.get("fridge_duplicate_collisions")
    if not isinstance(history, list):
        history = []
    history.append(copy.deepcopy(collision))
    state["fridge_duplicate_collisions"] = history[-8:]
    return collision


def _effective_cool_minutes(
    state: Mapping[str, Any],
    obj: Mapping[str, Any],
    *,
    env: Optional[Mapping[str, Any]] = None,
    zone_id: Optional[str] = None,
) -> float:
    cool_minutes = _ROOM_COOL_MINUTES
    window_state = str((env or {}).get("window_state") or "")
    if env is not None:
        if window_state == "open":
            cool_minutes = _ROOM_COOL_MINUTES * 0.6
        elif window_state == "ajar" and zone_id in ("window_side", "window_sill"):
            cool_minutes = _ROOM_COOL_MINUTES * 0.6
    direct_parent = _object(state, obj.get("parent_id"))
    has_cloth_cozy = _vessel_has_dry_cloth_cozy(state, obj) or (
        direct_parent is not None
        and _is_interior_child(obj)
        and _vessel_has_dry_cloth_cozy(state, direct_parent)
    )
    if has_cloth_cozy:
        cool_minutes *= 2.0
    if _has_plate_lid_cover(state, obj):
        cool_minutes *= 2.0
    return cool_minutes


def _settle_object(
    state: Mapping[str, Any],
    obj: dict[str, Any],
    now_dt: datetime,
    now_text: str,
    *,
    env_context: Optional[Mapping[str, Any]] = None,
) -> dict[str, Any]:
    """Advance one object's physical clocks.  Returns change flags."""

    flags = {
        "dirty": False,
        "cooled": False,
        "chilled": False,
        "spoiled": False,
        "dried": False,
        "rain_dampened": False,
    }
    ambient = _ambient_for(state, obj)
    zone_id = _zone_id_for(state, obj)
    env = env_context if isinstance(env_context, Mapping) else None
    weather = str((env or {}).get("weather") or "")
    window_state = str((env or {}).get("window_state") or "")
    draft_state = _zone_draft_state(env, zone_id)

    direct_parent = _object(state, obj.get("parent_id"))
    in_clean_glass_jar = _is_interior_child(obj) and _is_clean_glass_jar_vessel(direct_parent)

    # Rain only wets genuinely exposed matter; porch eaves and clean glass jars stay sheltered.
    outdoor_rain = zone_id in ("open_yard", "yard", "yard_line", "yard_bench") and weather in (
        "drizzle",
        "rain",
    )
    sill_rain = (
        zone_id in ("window_side", "window_sill", "home_desk")
        and weather == "rain"
        and window_state == "open"
        and bool(obj.get("paper_like"))
    )
    if in_clean_glass_jar:
        outdoor_rain = False
        sill_rain = False
    rain_exposed = outdoor_rain or sill_rain
    sheltered_slow_drying = zone_id in ("porch_eaves", "porch") and weather in ("drizzle", "rain")

    # -- temperature ------------------------------------------------------
    thermal = str(obj.get("thermal") or "room")
    elapsed = _minutes_since(obj.get("last_thermal_at"), now_dt)
    cool_minutes = _effective_cool_minutes(state, obj, env=env, zone_id=zone_id)
    is_lit_candle = _is_lit_candle(obj)
    new_thermal = thermal
    if ambient == "cold":
        if thermal in ("room", "warm", "hot", "cool") and elapsed >= _FRIDGE_CHILL_MINUTES:
            new_thermal = "cold"
            flags["chilled"] = True
    elif ambient == "room":
        if is_lit_candle and in_clean_glass_jar:
            # A clean transparent glass jar shields the candle flame from wind and rain splash.
            pass
        elif is_lit_candle and (
            rain_exposed or draft_state in ("breeze", "chilly_draft", "rain_splash")
        ):
            new_thermal = "room"
            flags["cooled"] = True
        elif thermal in ("hot", "warm") and elapsed >= cool_minutes:
            new_thermal = "room"
            flags["cooled"] = True
        elif thermal == "cold" and elapsed >= _ROOM_WARM_MINUTES:
            new_thermal = "room"
            flags["cooled"] = True
    if new_thermal != thermal:
        obj["thermal"] = new_thermal
        obj["last_thermal_at"] = now_text
        obj["state_clock_iso"] = now_text
        flags["dirty"] = True

    # -- moisture ---------------------------------------------------------
    moisture = str(obj.get("moisture") or "dry")
    is_water_ring = _is_tabletop_water_ring(state, obj)
    if ambient == "room" and moisture in ("wet", "damp") and not rain_exposed:
        dry_minutes = _effective_dry_minutes(obj, sheltered_slow_drying=sheltered_slow_drying)
        elapsed_moisture = _minutes_since(obj.get("last_moisture_at"), now_dt)
        if elapsed_moisture >= dry_minutes:
            obj["moisture"] = "dry"
            obj["last_moisture_at"] = now_text
            obj["state_clock_iso"] = now_text
            if is_water_ring:
                obj["ring_dry_center_ratio"] = 1.0
            flags["dried"] = True
            flags["dirty"] = True
        elif is_water_ring:
            prev_ratio = _current_ring_dry_center_ratio(obj)
            next_ratio = round(
                min(1.0, max(prev_ratio, elapsed_moisture / max(1.0, dry_minutes))),
                4,
            )
            if next_ratio != prev_ratio or "ring_dry_center_ratio" not in obj:
                obj["ring_dry_center_ratio"] = next_ratio
                flags["dirty"] = True
    elif is_water_ring and moisture == "dry":
        if obj.get("ring_dry_center_ratio") != 1.0:
            obj["ring_dry_center_ratio"] = 1.0
            flags["dirty"] = True

    # -- rain wetting (real weather, not a narrative effect) --------------
    if outdoor_rain:
        current = str(obj.get("moisture") or "dry")
        if weather == "rain" and current != "wet":
            obj["moisture"] = "wet"
            obj["last_moisture_at"] = now_text
            obj["state_clock_iso"] = now_text
            flags["rain_dampened"] = True
            flags["dirty"] = True
        elif weather == "drizzle" and current == "dry":
            obj["moisture"] = "damp"
            obj["last_moisture_at"] = now_text
            obj["state_clock_iso"] = now_text
            flags["rain_dampened"] = True
            flags["dirty"] = True
    elif sill_rain and str(obj.get("moisture") or "dry") == "dry":
        obj["moisture"] = "damp"
        obj["last_moisture_at"] = now_text
        obj["state_clock_iso"] = now_text
        flags["rain_dampened"] = True
        flags["dirty"] = True

    # -- freshness --------------------------------------------------------
    shelf_life = obj.get("shelf_life_hours")
    if not isinstance(shelf_life, (int, float)) or float(shelf_life) <= 0:
        if obj.get("freshness") != "non_perishable":
            obj["freshness"] = "non_perishable"
            flags["dirty"] = True
        return flags

    rate = _FRIDGE_FRESHNESS_RATE if ambient == "cold" else 1.0
    settled_at = obj.get("freshness_settled_at") or obj.get("freshness_anchor_at")
    delta_hours = _hours_since(settled_at, now_dt) if settled_at else 0.0
    try:
        exposure = float(obj.get("effective_exposure_hours") or 0.0)
    except (TypeError, ValueError):
        exposure = 0.0
    if delta_hours > 0.0:
        exposure += delta_hours * rate
        obj["effective_exposure_hours"] = round(exposure, 6)
        obj["freshness_settled_at"] = now_text
        flags["dirty"] = True
    ratio = exposure / float(shelf_life)
    new_freshness = "fresh"
    if ratio >= 1.0:
        new_freshness = "spoiled"
    elif ratio >= _AGING_RATIO:
        new_freshness = "aging"
    old_freshness = str(obj.get("freshness") or "fresh")
    if new_freshness != old_freshness:
        obj["freshness"] = new_freshness
        obj["state_clock_iso"] = now_text
        if new_freshness == "spoiled":
            flags["spoiled"] = True
        flags["dirty"] = True
    return flags


def _vessel_was_hot_for_stack(
    state: Mapping[str, Any],
    vessel: Mapping[str, Any],
    stack_created_dt: datetime,
    pre_hot_deadlines: Optional[Mapping[str, datetime]] = None,
) -> bool:
    vid = str(vessel.get("object_id") or "")
    candidates: list[tuple[str, Mapping[str, Any]]] = [(vid, vessel)]
    objects = state.get("matter_objects")
    if isinstance(objects, Mapping) and vid:
        for cid in _children_of(state, vid):
            child = objects.get(cid)
            if isinstance(child, Mapping) and _is_interior_child(child):
                candidates.append((cid, child))
    for oid, item in candidates:
        if str(item.get("thermal") or "room") == "hot":
            return True
        if pre_hot_deadlines and oid in pre_hot_deadlines:
            deadline = pre_hot_deadlines[oid]
            if (deadline - stack_created_dt).total_seconds() / 60.0 >= _MINI_IRON_MINUTES:
                return True
    return False


def _settle_cross_object_reactions(
    state: dict[str, Any],
    now_dt: datetime,
    now_text: str,
    env_context: Optional[Mapping[str, Any]] = None,
    *,
    _pre_hot_deadlines: Optional[Mapping[str, datetime]] = None,
) -> dict[str, int]:
    """Ch.111 zero-LLM cross-object physics in memory (never mutates belief snapshots)."""

    counts = {
        "settled_items": 0,
        "cooled": 0,
        "dried": 0,
    }
    objects = state.get("matter_objects")
    if not isinstance(objects, dict):
        return counts
    env = env_context if isinstance(env_context, Mapping) else None

    # Group active direct interior children by active container object (capacity_slots > 0).
    children_by_container: dict[str, list[dict[str, Any]]] = {}
    for oid in sorted(objects):
        obj = objects[oid]
        if not isinstance(obj, dict) or not _is_interior_child(obj):
            continue
        pid = str(obj.get("parent_id") or "")
        if not pid:
            continue
        container = objects.get(pid)
        if (
            isinstance(container, dict)
            and _is_active(container)
            and int(container.get("capacity_slots") or 0) > 0
        ):
            children_by_container.setdefault(pid, []).append(obj)

    # 3) Hot/Cold same-container clash & condensation smudge (>= 15m).
    for container_id in sorted(children_by_container):
        children = children_by_container[container_id]
        hot_ready = [
            child
            for child in children
            if str(child.get("thermal") or "room") == "hot"
            and _clock_elapsed_minutes(child, now_dt, ("placed_at", "last_thermal_at"))
            >= _HOT_COLD_CLASH_MINUTES
        ]
        cold_ready = [
            child
            for child in children
            if str(child.get("thermal") or "room") in ("cold", "frozen")
            and _clock_elapsed_minutes(child, now_dt, ("placed_at", "last_thermal_at"))
            >= _HOT_COLD_CLASH_MINUTES
        ]
        if hot_ready and cold_ready:
            for item in hot_ready:
                item["thermal"] = "warm"
                item["last_thermal_at"] = now_text
                item["state_clock_iso"] = now_text
                counts["settled_items"] += 1
                counts["cooled"] += 1
            for item in cold_ready:
                item["thermal"] = "cool"
                item["last_thermal_at"] = now_text
                if str(item.get("moisture") or "dry") != "wet":
                    item["moisture"] = "damp"
                item["last_moisture_at"] = now_text
                item["state_clock_iso"] = now_text
                counts["settled_items"] += 1
                counts["cooled"] += 1
            for sib in children:
                if bool(sib.get("paper_like")) and str(sib.get("moisture") or "dry") == "dry":
                    sib["moisture"] = "damp"
                    sib["last_moisture_at"] = now_text
                    sib["state_clock_iso"] = now_text
                    counts["settled_items"] += 1

    # Precompute live stack paperweight membership & latest broken stack timestamps.
    stacked_members: set[str] = set()
    latest_broken_stack_at: dict[str, datetime] = {}
    arrangements = state.get("arrangements")
    live_stacks: list[dict[str, Any]] = []
    if isinstance(arrangements, Mapping):
        for aid in sorted(arrangements):
            record = arrangements[aid]
            if not isinstance(record, Mapping):
                continue
            if str(record.get("pattern") or "") != "stack":
                continue
            members = [str(item) for item in (record.get("member_ids") or []) if str(item)]
            if _arrangement_is_live(state, record):
                live_stacks.append(dict(record))
                stacked_members.update(members)
            else:
                broken_dt = _parse_iso(record.get("broken_at"))
                if broken_dt is not None:
                    for mid in members:
                        prev = latest_broken_stack_at.get(mid)
                        if prev is None or broken_dt > prev:
                            latest_broken_stack_at[mid] = broken_dt

    # 4) Window breeze page flip (>= 5m, +3..+8 pages) & universal stack paperweight.
    window_state = str((env or {}).get("window_state") or "")
    for oid in sorted(objects):
        obj = objects[oid]
        if not isinstance(obj, dict) or not _is_active(obj) or obj.get("held_by"):
            continue
        parent_obj = _object(state, obj.get("parent_id"))
        if parent_obj is not None and int(parent_obj.get("capacity_slots") or 0) > 0:
            continue
        zone_id = _zone_id_for(state, obj)
        if zone_id not in _BREEZE_FLIP_ZONES:
            continue
        draft_state = _zone_draft_state(env, zone_id)
        if window_state != "open" and draft_state not in ("breeze", "chilly_draft"):
            continue
        if _object_open_state(obj) != "open":
            continue
        mark = obj.get("reading_mark")
        if not isinstance(mark, dict):
            continue
        raw_page = mark.get("page")
        if isinstance(raw_page, bool) or not isinstance(raw_page, int):
            raw_page = mark.get("bookmark_page")
        if isinstance(raw_page, bool) or not isinstance(raw_page, int):
            continue
        has_bookmark = any(
            isinstance(objects.get(cid), Mapping)
            and _is_active(objects[cid])
            and not objects[cid].get("held_by")
            and str(objects[cid].get("placement_relation") or "") == "tucked_in"
            for cid in _children_of(state, oid)
        )
        if has_bookmark or oid in stacked_members:
            continue
        anchor_dts: list[datetime] = []
        for raw_ts in (obj.get("last_breeze_flip_at"), obj.get("placed_at"), mark.get("at")):
            parsed = _parse_iso(raw_ts)
            if parsed is not None:
                anchor_dts.append(parsed)
        broken_dt = latest_broken_stack_at.get(oid)
        if broken_dt is not None:
            anchor_dts.append(broken_dt)
        if not anchor_dts:
            fallback_dt = _parse_iso(obj.get("state_clock_iso"))
            if fallback_dt is not None:
                anchor_dts.append(fallback_dt)
        if not anchor_dts:
            continue
        latest_anchor = max(anchor_dts)
        elapsed = max(0.0, (now_dt - latest_anchor).total_seconds() / 60.0)
        if elapsed < _BREEZE_PAGE_FLIP_MINUTES:
            continue
        crc = zlib.crc32(f"{oid}|{now_text}|{raw_page}".encode("utf-8")) & 0xFFFFFFFF
        shift = 3 + (crc % 6)
        new_page = min(MAX_BOOKMARK_PAGE, raw_page + shift)
        new_mark = copy.deepcopy(dict(mark))
        new_mark["page"] = new_page
        if "bookmark_page" in new_mark:
            new_mark["bookmark_page"] = new_page
        new_mark["understood"] = False
        obj["reading_mark"] = new_mark
        obj["last_breeze_flip_at"] = now_text
        obj["state_clock_iso"] = now_text
        counts["settled_items"] += 1

    # 5) Hot clean mug mini-iron (>= 10m) on active stack arrangements.
    for record in live_stacks:
        created_dt = _parse_iso(record.get("created_at"))
        if created_dt is None:
            continue
        if _minutes_since(record.get("created_at"), now_dt) < _MINI_IRON_MINUTES:
            continue
        member_ids = [str(item) for item in (record.get("member_ids") or []) if str(item)]
        members = [objects[mid] for mid in member_ids if isinstance(objects.get(mid), dict)]
        hot_vessels = [
            item
            for item in members
            if str(item.get("item_kind") or "") == "vessel"
            and _vessel_was_hot_for_stack(
                state, item, created_dt, pre_hot_deadlines=_pre_hot_deadlines
            )
        ]
        papers = [item for item in members if bool(item.get("paper_like"))]
        if not hot_vessels or not papers:
            continue
        any_soiled_mug = any(str(v.get("cleanliness") or "clean") == "soiled" for v in hot_vessels)
        any_clean_mug = any(str(v.get("cleanliness") or "clean") == "clean" for v in hot_vessels)
        for paper in papers:
            paper_moisture = str(paper.get("moisture") or "dry")
            if any_soiled_mug:
                if str(paper.get("cleanliness") or "clean") != "soiled":
                    paper["cleanliness"] = "soiled"
                    paper["state_clock_iso"] = now_text
                    counts["settled_items"] += 1
            elif paper_moisture in ("wet", "damp"):
                if not bool(paper.get("heat_smudged")):
                    paper["heat_smudged"] = True
                    paper["state_clock_iso"] = now_text
                    counts["settled_items"] += 1
            elif any_clean_mug and paper_moisture == "dry" and str(paper.get("posture_tag") or "") == "folded":
                paper["posture_tag"] = "neat"
                paper["state_clock_iso"] = now_text
                counts["settled_items"] += 1

    # 6) Crumpled flyer shoe/bag dehumidifier (>= 90m, moisture conserved across pair).
    for container_id in sorted(children_by_container):
        container = objects.get(container_id)
        if not isinstance(container, dict) or not _is_active(container):
            continue
        if str(container.get("moisture") or "dry") not in ("wet", "damp"):
            continue
        if _parse_iso(container.get("last_moisture_at")) is not None:
            if _minutes_since(container.get("last_moisture_at"), now_dt) < _DEHUMIDIFIER_MINUTES:
                continue
        for child in children_by_container[container_id]:
            if not bool(child.get("paper_like")):
                continue
            if str(child.get("posture_tag") or "") != "folded":
                continue
            if str(child.get("moisture") or "dry") != "dry":
                continue
            if _clock_elapsed_minutes(child, now_dt, ("placed_at", "last_moisture_at")) < _DEHUMIDIFIER_MINUTES:
                continue
            container["moisture"] = "dry"
            container["last_moisture_at"] = now_text
            container["state_clock_iso"] = now_text
            child["moisture"] = "wet"
            child["last_moisture_at"] = now_text
            child["state_clock_iso"] = now_text
            counts["settled_items"] += 2
            counts["dried"] += 1
            break

    return counts


def _settle_state(
    state: dict[str, Any],
    now_dt: datetime,
    now_text: str,
    *,
    env_context: Optional[Mapping[str, Any]] = None,
) -> dict[str, int]:
    counts = {
        "settled_items": 0,
        "cooled": 0,
        "chilled": 0,
        "spoiled": 0,
        "dried": 0,
        "rain_dampened": 0,
    }
    objects = state.get("matter_objects")
    if not isinstance(objects, Mapping):
        return counts
    env = env_context if isinstance(env_context, Mapping) else None
    pre_hot_deadlines: dict[str, datetime] = {}
    for oid, obj in objects.items():
        if not isinstance(obj, dict) or not _is_active(obj):
            continue
        if str(obj.get("thermal") or "room") == "hot" and _ambient_for(state, obj) == "room":
            hot_dt = _parse_iso(obj.get("last_thermal_at"))
            if hot_dt is not None:
                cool_min = _effective_cool_minutes(
                    state, obj, env=env, zone_id=_zone_id_for(state, obj)
                )
                pre_hot_deadlines[str(oid)] = hot_dt + timedelta(minutes=cool_min)
    for oid in sorted(objects):
        obj = objects[oid]
        if not isinstance(obj, dict) or not _is_active(obj):
            continue
        timed_change = _object_timers.settle_object_timers(obj, now_dt)
        flags = _settle_object(state, obj, now_dt, now_text, env_context=env_context)
        if flags["dirty"] or timed_change:
            counts["settled_items"] += 1
        if flags["cooled"]:
            counts["cooled"] += 1
        if flags["chilled"]:
            counts["chilled"] += 1
        if flags["spoiled"]:
            counts["spoiled"] += 1
        if flags["dried"]:
            counts["dried"] += 1
        if flags["rain_dampened"]:
            counts["rain_dampened"] += 1
    cross = _settle_cross_object_reactions(
        state,
        now_dt,
        now_text,
        env_context=env_context,
        _pre_hot_deadlines=pre_hot_deadlines,
    )
    counts["settled_items"] += cross["settled_items"]
    counts["cooled"] += cross["cooled"]
    counts["dried"] += cross["dried"]
    return counts


def _project_state(
    state: Mapping[str, Any],
    now_dt: datetime,
    now_text: str,
    *,
    root: Optional[Path | str] = None,
    env_context: Optional[Mapping[str, Any]] = None,
) -> dict[str, Any]:
    """A deep copy with physics projected forward in memory (never written)."""

    if env_context is None and root is not None:
        env_context = _read_microzone_env_zero_write(root, now_text)
    projected = copy.deepcopy(dict(state))
    _settle_state(projected, now_dt, now_text, env_context=env_context)
    return projected


# ---------------------------------------------------------------------------
# Derived role (never a rename command; always a live description)
# ---------------------------------------------------------------------------


def _public_label(obj: Mapping[str, Any]) -> str:
    return str(obj.get("label_cn") or obj.get("object_id") or "物件")


def _proposed_suffix(obj: Mapping[str, Any]) -> str:
    proposal = obj.get("proposed_use")
    if not isinstance(proposal, Mapping):
        return ""
    text = str(proposal.get("proposed_use_cn") or "").strip()
    if not text:
        return ""
    status = str(proposal.get("status") or "proposed")
    if status == "adopted":
        return f"；已采纳用法：{text}"
    if status == "declined":
        return f"；已婉拒用法：{text}"
    return f"；伴侣建议：{text}（待决定）"


def _portion_suffix(obj: Mapping[str, Any]) -> str:
    portions = obj.get("portions_left")
    if isinstance(portions, int) and portions > 0:
        return f"（剩 {portions} 份）"
    return ""


def _inscription_text(obj: Mapping[str, Any]) -> Optional[str]:
    """The live inscription on a paper-like item, if any (never a rename)."""

    value = obj.get("inscribed_text_cn")
    if not isinstance(value, str):
        return None
    text = value.strip()
    return text or None


def note_legibility(obj: Mapping[str, Any]) -> Optional[str]:
    """Derive objective legibility from live moisture and heat/water-smudge physics.

    An inscription on a paper-like item that is currently damp/wet or permanently
    heat/water-smudged reads as ``"smudged"``; once plain wet paper air-dries back to
    ``"dry"`` (without ``heat_smudged`` or ``water_smudged``) the inscription reads as
    ``"clear"`` again.  No inscription always returns ``None``.
    """

    if not _inscription_text(obj):
        return None
    if bool(obj.get("paper_like")) and (
        bool(obj.get("heat_smudged"))
        or bool(obj.get("water_smudged"))
        or str(obj.get("moisture") or "dry") in ("wet", "damp")
    ):
        return "smudged"
    return "clear"


def _inscription_suffix(obj: Mapping[str, Any], *, visible: bool = True) -> str:
    """A short, bounded hint that the item carries a written note.

    ``visible=False`` is the character's unread view: the paper physically has
    writing, but the words on it are not yet hers to know.  The hint says only
    that much -- never a snippet that would read the note for her.
    """

    text = _inscription_text(obj)
    if not text:
        return ""
    if not visible:
        return "（上面有字，还没细看）"
    snippet = text if len(text) <= 24 else text[:23] + "…"
    if note_legibility(obj) == "smudged":
        return f"（上面隐约写着：{snippet}）"
    return f"（写着：{snippet}）"


def _inscription_digest(text: str) -> int:
    """A cheap fingerprint of the exact words currently on the paper.

    Only a fingerprint is stored next to the read fact -- the note itself stays
    the one and only copy of its words, never a second stored transcription.
    """

    return zlib.crc32(text.encode("utf-8")) & 0xFFFFFFFF


def note_read_state(obj: Mapping[str, Any]) -> Optional[str]:
    """What the subject has really done with this written slip, from live facts.

    ``None`` when the object carries no inscription.  ``"unread"`` means no real
    look happened yet; ``"looked_unreadable"`` means she looked while the ink was
    smudged and did not get the whole message; ``"read"`` means she looked at a
    clear slip and the words she saw are still the words on it.  Having read it
    once is a fact, not a daily check-in: there is no streak or counter.
    """

    text = _inscription_text(obj)
    if not text:
        return None
    digest = _inscription_digest(text)
    read_at = obj.get("subject_note_read_at")
    read_digest = obj.get("subject_note_read_digest")
    if (
        isinstance(read_at, str)
        and read_at
        and isinstance(read_digest, int)
        and read_digest == digest
    ):
        return "read"
    looked_at = obj.get("subject_note_looked_at")
    looked_digest = obj.get("subject_note_looked_digest")
    if isinstance(looked_at, str) and looked_at:
        # A look at these very words that did not finish; a look at other words
        # (the slip was rewritten) says nothing about the new text.
        if looked_digest is None or (
            isinstance(looked_digest, int) and looked_digest == digest
        ):
            return "looked_unreadable"
    return "unread"


def _faint_inscription_text(text: str) -> str:
    """What remains faintly recognizable on damp, smudged paper (bounded)."""

    return text if len(text) <= 24 else text[:23] + "…"


def _craft_role_decoration(state: Mapping[str, Any], obj: Mapping[str, Any]) -> tuple[str, str]:
    """A natural prefix/suffix describing craft/assembly/wear state (or nothing)."""

    prefix = ""
    suffix = ""
    wear = str(obj.get("wear_state") or "intact")
    if wear == "patched":
        prefix = "补过的"
        note = obj.get("patch_note_cn")
        if isinstance(note, str) and note.strip():
            suffix += f"（{note.strip()}）"
    elif wear == "loose_edge":
        prefix = "边缘有点翘的"

    fit_status = str(obj.get("fit_status") or "none")
    if fit_status == "oversized_unfitted":
        suffix += "（偏大，还装不进去）"

    parts = _assembled_parts_of(state, obj.get("object_id"))
    if parts:
        names: list[str] = []
        for pid in parts[:3]:
            part = _object(state, pid)
            if part is not None:
                names.append(_public_label(part))
        if names:
            suffix += f"（装着{'、'.join(names)}等配件）"
    return prefix, suffix


def derived_role_cn(
    state: Mapping[str, Any], obj: Mapping[str, Any], *, inscription_visible: bool = True
) -> str:
    """Derive a human-visible role from live state alone."""

    base = _base_role_cn(state, obj, inscription_visible=inscription_visible)
    prefix, suffix = _craft_role_decoration(state, obj)
    return prefix + base + suffix


def _base_role_cn(
    state: Mapping[str, Any], obj: Mapping[str, Any], *, inscription_visible: bool = True
) -> str:

    kind = str(obj.get("item_kind") or "everyday")
    suffix = _proposed_suffix(obj)

    # v0.4 Ch.42: a borrowed thing is described by what it really is -- not mine,
    # return it when done -- never a debt or a hidden score.
    loan = obj.get("loan_meta")
    if isinstance(loan, Mapping) and str(loan.get("loan_status") or "") == "borrowed":
        return "借来的物件 · 用完需归还" + suffix

    if kind == "vessel":
        children = [
            _object(state, cid) for cid in _children_of(state, obj.get("object_id"))
        ]
        children = [child for child in children if child is not None]
        non_food = [
            child for child in children
            if str(child.get("item_kind")) not in ("prepared_food", "drink", "ingredient")
        ]
        food = [
            child for child in children
            if str(child.get("item_kind")) in ("prepared_food", "drink")
        ]
        if non_food:
            names = "、".join(_public_label(child) for child in non_food[:3])
            return f"临时装着{names}（盛饮前需先腾空）{suffix}"
        if food:
            names = "、".join(_public_label(child) for child in food[:3])
            return f"正盛着{names}{suffix}"
        if str(obj.get("cleanliness") or "clean") != "clean":
            return f"用过待洗的容器{suffix}"
        return f"空置可用的容器{suffix}"

    if kind in ("ingredient", "prepared_food", "drink"):
        if str(obj.get("freshness") or "") == "spoiled":
            return "已变质（不可食用）" + suffix
        thermal = str(obj.get("thermal") or "room")
        cook_state = str(obj.get("cook_state") or "none")
        portions = _portion_suffix(obj)
        aging = str(obj.get("freshness") or "") == "aging"
        if kind == "ingredient":
            if cook_state == "raw":
                base = "等待下锅的生鲜食材"
            else:
                base = "处理过的食材"
        elif kind == "drink":
            if thermal == "hot":
                base = "热饮"
            elif thermal == "cold":
                base = "冰饮"
            else:
                base = "饮品"
        else:
            if cook_state == "raw":
                base = "还需加热的生食"
            elif thermal == "hot":
                base = "热乎刚做好的成品"
            elif thermal in ("cold", "cool"):
                base = "放凉了的成品"
            else:
                base = "做好的成品"
        if aging:
            base = "不太新鲜的" + base
        return base + portions + suffix

    if kind == "paper":
        inscription = _inscription_suffix(obj, visible=inscription_visible)
        if inscription:
            if note_legibility(obj) == "smudged":
                return "沾水晕开的纸片" + inscription + suffix
            return "写着字的纸页" + inscription + suffix
        if str(obj.get("moisture") or "") in ("wet", "damp"):
            return "受潮的纸页" + suffix
        return "可铺开的纸页" + suffix
    if kind == "tool":
        return "可用的工具" + suffix
    if kind == "keepsake":
        return "留下的纪念小物" + _inscription_suffix(obj, visible=inscription_visible) + suffix
    return "日常小物" + _inscription_suffix(obj, visible=inscription_visible) + suffix


# ---------------------------------------------------------------------------
# Read-only bridge to shipped affordances
# ---------------------------------------------------------------------------


_AFFORDANCE_MODULE: Any = None


def _affordance() -> Any:
    global _AFFORDANCE_MODULE
    if _AFFORDANCE_MODULE is not None:
        return _AFFORDANCE_MODULE
    for name in ("components.world.scripts.v08_open_affordance", "v08_open_affordance"):
        try:
            _AFFORDANCE_MODULE = importlib.import_module(name)
            return _AFFORDANCE_MODULE
        except Exception:  # noqa: BLE001 - shipping module may not be importable here
            continue
    _AFFORDANCE_MODULE = False
    return False


def _blocks_strenuous_outing(root: Path | str) -> bool:
    module = _affordance()
    if module:
        try:
            return bool(module._blocks_strenuous_outing(root))
        except Exception:  # noqa: BLE001 - fall through to the local zero-write read
            pass
    try:
        path = Path(root) / "phone" / "v03_ecology.json"
        if not path.is_file() or path.is_symlink():
            return False
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return False
    if not isinstance(doc, Mapping):
        return False
    for key in ("illness", "capability_envelope"):
        block = doc.get(key)
        if isinstance(block, Mapping) and isinstance(block.get("blocks_strenuous_outing"), bool):
            return bool(block["blocks_strenuous_outing"])
    if isinstance(doc.get("blocks_strenuous_outing"), bool):
        return bool(doc["blocks_strenuous_outing"])
    illness = doc.get("illness") if isinstance(doc.get("illness"), Mapping) else {}
    phase = str(illness.get("phase") or doc.get("phase") or "").strip().lower()
    return phase in ("acute", "acute_illness")


def _discover_open_objects(root: Path | str) -> list[dict[str, Any]]:
    module = _affordance()
    if not module:
        return []
    try:
        rows = module.discover_reachable_objects(root)
    except Exception:  # noqa: BLE001 - a broken catalogue is simply absent
        return []
    return [dict(row) for row in rows if isinstance(row, Mapping)]


_NEIGHBORHOOD_MODULE: Any = None


def _neighborhood() -> Any:
    """Lazily import the shipped v0.4 neighborhood engine (shared shelf/bookstore).

    The import is deferred so this module stays importable on its own and a host
    that has not shipped the neighborhood layer simply gets a named refusal.
    """

    global _NEIGHBORHOOD_MODULE
    if _NEIGHBORHOOD_MODULE is not None:
        return _NEIGHBORHOOD_MODULE
    for name in ("components.world.scripts.v04_neighborhood_living", "v04_neighborhood_living"):
        try:
            _NEIGHBORHOOD_MODULE = importlib.import_module(name)
            return _NEIGHBORHOOD_MODULE
        except Exception:  # noqa: BLE001 - neighborhood layer may be absent here
            continue
    _NEIGHBORHOOD_MODULE = False
    return False


def _apply_neighborhood_command(root: Path | str, payload: dict[str, Any], *, now_text: str) -> dict[str, Any]:
    """Delegate one cross-ring command to v0.4, mapping its refusal honestly.

    The neighborhood engine owns the shelf / bookstore ledger; this layer only
    materialises the single home object that mirrors the real loan.  A domain
    refusal keeps its exact reason code and HTTP status.
    """

    module = _neighborhood()
    if not module:
        raise V08MatterError("NEIGHBORHOOD_UNAVAILABLE", "the neighborhood ledger is unavailable")
    try:
        _status, result, projected = module.apply_v04_neighborhood_command(
            root, payload, actor_side="subject", now_iso=now_text
        )
    except Exception as exc:  # noqa: BLE001 - only v0.4 domain errors are mapped
        reason = getattr(exc, "reason_code", None)
        http_status = getattr(exc, "http_status", None)
        if reason is not None and http_status is not None:
            raise V08MatterError(
                str(reason), str(getattr(exc, "detail", "") or reason), status_code=int(http_status)
            ) from exc
        raise
    return {"status_label": _status, "result": result, "projected": projected}


# ---------------------------------------------------------------------------
# Custom WorldGen / World-Editor matter (read-only discovery)
# ---------------------------------------------------------------------------


def _read_json_zero_write(path: Path) -> Optional[dict[str, Any]]:
    """Parse an existing JSON file without creating or touching anything."""

    try:
        if not path.is_file() or path.is_symlink():
            return None
        parsed = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return None
    return dict(parsed) if isinstance(parsed, Mapping) else None


def _catalogue_rows(doc: Mapping[str, Any], key: str) -> list[Mapping[str, Any]]:
    rows = doc.get(key)
    if isinstance(rows, Mapping):
        rows = list(rows.values())
    if not isinstance(rows, Sequence) or isinstance(rows, (str, bytes, bytearray)):
        return []
    return [row for row in rows if isinstance(row, Mapping)]


def _custom_location_scope(value: Any) -> str:
    return str(value or "").strip().lower().replace("\\", "/").split("/")[0]


def _custom_is_home_location(value: Any) -> bool:
    scope = _custom_location_scope(value)
    return bool(scope) and scope in _CUSTOM_HOME_SCOPES


def _custom_looks_like_home_name(value: Any) -> bool:
    text = str(value or "")
    return any(token in text for token in _CUSTOM_HOME_NAME_TOKENS)


def _custom_locations_match(candidate: Any, current: Any) -> bool:
    left = str(candidate or "").strip().lower().replace("\\", "/").rstrip("/")
    right = str(current or "").strip().lower().replace("\\", "/").rstrip("/")
    if not left or not right:
        return False
    if left == right:
        return True
    if left.startswith(right + "/") or right.startswith(left + "/"):
        return True
    return _custom_is_home_location(left) and _custom_is_home_location(right)


def _custom_world_object_matches_location(object_location: Any, current: Any) -> bool:
    location = str(object_location or "").strip()
    if not location:
        return _custom_is_home_location(current)
    if _custom_locations_match(location, current):
        return True
    return _custom_is_home_location(current) and _custom_is_home_location(location)


def _custom_room_map(doc: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    rooms: dict[str, Mapping[str, Any]] = {}
    for room in _catalogue_rows(doc, "rooms"):
        room_id = str(room.get("id") or room.get("room_id") or "").strip()
        if room_id:
            rooms[room_id] = room
    return rooms


def _custom_editor_room_matches(
    room_id: Any,
    rooms: Mapping[str, Mapping[str, Any]],
    current: Any,
) -> bool:
    rid = str(room_id or "").strip()
    if not rooms:
        # An objects-only editor save is one single space.
        if not rid:
            return _custom_is_home_location(current)
        return _custom_locations_match(rid, current)
    if _custom_locations_match(rid, current):
        return True
    if not _custom_is_home_location(current):
        return False
    home_rooms = [
        known_id
        for known_id, room in rooms.items()
        if _custom_is_home_location(known_id) or _custom_looks_like_home_name(room.get("name"))
    ]
    if home_rooms:
        return rid in home_rooms
    return len(rooms) == 1


def _custom_current_location(root: Path | str) -> str:
    module = _affordance()
    if module:
        try:
            found = str(module.current_location_id(root) or "").strip()
            if found:
                return found
        except Exception:  # noqa: BLE001 - fall back to home
            pass
    return "home"


def _custom_object_traits(obj: Mapping[str, Any]) -> list[str]:
    explicit = obj.get("affordance_traits")
    if not isinstance(explicit, Sequence) or isinstance(explicit, (str, bytes, bytearray)):
        explicit = obj.get("traits")
    if isinstance(explicit, Sequence) and not isinstance(explicit, (str, bytes, bytearray)):
        traits = [str(trait).strip() for trait in explicit if isinstance(trait, str) and trait.strip()]
        if traits:
            return traits
    kind = str(obj.get("kind") or obj.get("type") or "").strip().lower()
    name = str(obj.get("name") or obj.get("label") or "")
    traits = []
    if kind in _CUSTOM_CONTAINER_KINDS or any(token in name for token in ("桌", "架", "柜", "篮", "箱")):
        traits.append("container")
    if kind in _CUSTOM_KIND_ITEM_KINDS and _CUSTOM_KIND_ITEM_KINDS[kind] == "paper":
        traits.append("inscribable")
    if obj.get("portable") is True:
        traits.append("movable")
    return traits or ["usable"]


def _custom_infer_item_kind(kind: Any, name: Any, traits: Sequence[str]) -> str:
    kind_text = str(kind or "").strip().lower()
    if kind_text in _CUSTOM_KIND_ITEM_KINDS:
        return _CUSTOM_KIND_ITEM_KINDS[kind_text]
    name_text = str(name or "")
    for token, item_kind in _CUSTOM_NAME_ITEM_KINDS:
        if token in name_text:
            return item_kind
    if "container" in traits:
        return "vessel"
    return "everyday"


def _custom_infer_ambient(kind: Any, name: Any) -> str:
    kind_text = str(kind or "").strip().lower()
    name_text = str(name or "")
    if kind_text in _CUSTOM_COLD_KINDS or any(token in name_text for token in _CUSTOM_COLD_TOKENS):
        return "cold"
    if kind_text in _CUSTOM_HEAT_KINDS or any(token in name_text for token in _CUSTOM_HEAT_TOKENS):
        return "heating"
    return "room"


def _custom_infer_water(kind: Any, name: Any) -> bool:
    kind_text = str(kind or "").strip().lower()
    name_text = str(name or "")
    return kind_text in _CUSTOM_WATER_KINDS or any(token in name_text for token in _CUSTOM_WATER_TOKENS)


def _normalize_custom_matter_profile(value: Any) -> dict[str, Any]:
    """Defensively keep only the fields the matter substrate understands."""

    if not isinstance(value, Mapping):
        return {}
    out: dict[str, Any] = {}
    item_kind = str(value.get("item_kind") or "").strip().lower()
    if item_kind in ITEM_KINDS:
        out["item_kind"] = item_kind
    capacity = value.get("capacity_slots")
    if isinstance(capacity, int) and not isinstance(capacity, bool) and 0 <= capacity <= 24:
        out["capacity_slots"] = int(capacity)
    for key in ("paper_like", "water_source", "portable"):
        if isinstance(value.get(key), bool):
            out[key] = value[key]
    # An authored object may declare that it legitimately belongs inside a
    # container (a filter, a lid, any legal accessory).  Without this it is
    # treated like any other solid occupying the interior.
    if isinstance(value.get("container_compatible"), bool):
        out["container_compatible"] = value["container_compatible"]
    shelf_life = value.get("shelf_life_hours")
    if isinstance(shelf_life, (int, float)) and not isinstance(shelf_life, bool) and float(shelf_life) > 0:
        out["shelf_life_hours"] = float(shelf_life)
    portions = value.get("portions")
    if isinstance(portions, int) and not isinstance(portions, bool) and 1 <= portions <= 99:
        out["portions"] = int(portions)
    ambient = str(value.get("ambient_zone") or "").strip().lower()
    if ambient in AMBIENT_ZONES:
        out["ambient_zone"] = ambient
    units = value.get("material_units")
    if isinstance(units, int) and not isinstance(units, bool) and 1 <= units <= 24:
        out["material_units"] = int(units)
    role = str(value.get("assembly_role") or "").strip().lower()
    if role in ASSEMBLY_ROLES:
        out["assembly_role"] = role
    size_class = str(value.get("fit_size_class") or "").strip().lower()
    if size_class in SIZE_CLASSES:
        out["fit_size_class"] = size_class
    # A host may declare, in the same finite vocabulary, which insert categories
    # it accepts.  Absent or empty means the old explicit-only semantics.
    accepted = _normalize_size_classes(value.get("accepts_insert_size_classes"))
    if accepted:
        out["accepts_insert_size_classes"] = accepted
    return out


def _custom_world_row(
    object_id: str,
    obj: Mapping[str, Any],
    *,
    source: str,
    location_id: str,
    placement: Optional[Mapping[str, Any]] = None,
) -> dict[str, Any]:
    name = str(obj.get("name") or obj.get("label") or object_id).strip()[:40] or object_id[:40]
    kind = str(obj.get("kind") or obj.get("type") or "").strip().lower()
    traits = _custom_object_traits(obj)
    raw_profile = obj.get("matter_profile")
    has_matter_profile = isinstance(raw_profile, Mapping) and bool(raw_profile)
    profile = _normalize_custom_matter_profile(raw_profile)
    if not profile.get("item_kind"):
        profile["item_kind"] = _custom_infer_item_kind(kind, name, traits)
    ambient = str(profile.get("ambient_zone") or _custom_infer_ambient(kind, name)).strip().lower()
    profile["ambient_zone"] = ambient if ambient in AMBIENT_ZONES else "room"
    if "water_source" not in profile:
        profile["water_source"] = _custom_infer_water(kind, name)
    if "capacity_slots" not in profile:
        raw_capacity = obj.get("capacity_slots", obj.get("capacity"))
        if isinstance(raw_capacity, int) and not isinstance(raw_capacity, bool) and raw_capacity >= 0:
            profile["capacity_slots"] = min(24, int(raw_capacity))
        elif placement is not None:
            # The WorldGen scene.json placement is a fallback only: an explicit
            # objects.json capacity (or matter_profile) already won above.
            raw_capacity = placement.get("capacity")
            if isinstance(raw_capacity, int) and not isinstance(raw_capacity, bool) and raw_capacity >= 0:
                profile["capacity_slots"] = min(24, int(raw_capacity))
    explicit_portable: Optional[bool] = profile.get("portable")
    if explicit_portable is None and isinstance(obj.get("portable"), bool):
        explicit_portable = bool(obj.get("portable"))
    if explicit_portable is None and placement is not None and isinstance(placement.get("portable"), bool):
        explicit_portable = bool(placement.get("portable"))
    if "fit_size_class" not in profile:
        raw_size = obj.get("fit_size_class")
        size_class = str(raw_size or "").strip().lower()
        if size_class in SIZE_CLASSES:
            profile["fit_size_class"] = size_class
    if "accepts_insert_size_classes" not in profile:
        accepted = _normalize_size_classes(obj.get("accepts_insert_size_classes"))
        if accepted:
            profile["accepts_insert_size_classes"] = accepted
    item_kind = str(profile.get("item_kind") or "everyday")
    capacity = int(profile.get("capacity_slots") or 0)
    handheld_vessel = (
        item_kind == "vessel" and capacity <= 4 and kind not in _CUSTOM_CONTAINER_KINDS
    )
    is_zone = bool(
        explicit_portable is False
        or profile["ambient_zone"] in ("cold", "heating")
        or profile.get("water_source") is True
        or (capacity > 0 and not handheld_vessel)
    )
    raw_use_profile = obj.get("use_profile")
    if raw_use_profile is None and isinstance(raw_profile, Mapping):
        raw_use_profile = raw_profile.get("use_profile")
    out_row: dict[str, Any] = {
        "object_id": object_id,
        "label_cn": name,
        "kind": kind,
        "traits": traits,
        "source": source,
        "location_id": location_id,
        "matter_profile": profile,
        "has_matter_profile": has_matter_profile,
        "portable": explicit_portable is not False,
        "is_zone": is_zone,
    }
    if raw_use_profile is not None:
        out_row["use_profile"] = copy.deepcopy(raw_use_profile)
    raw_parent = str(obj.get("parent_id") or "").strip()
    if raw_parent and not raw_parent.lower().startswith("subject_private"):
        out_row["preferred_parent_id"] = raw_parent
    return out_row


def _custom_world_rows(root: Path | str) -> list[dict[str, Any]]:
    """Every custom object authored for the current place; 100% zero-write."""

    base = Path(root)
    current = _custom_current_location(base)
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()

    for rel in CUSTOM_WORLD_PACKAGE_FILES:
        pkg_obj_path = base.joinpath(*rel)
        doc = _read_json_zero_write(pkg_obj_path)
        if not doc:
            continue
        # WorldGen writes an optional sibling scene.json next to objects.json;
        # its per-object placement carries portable/capacity when the catalogue
        # row itself does not.  Zero-write: a missing sibling is simply absent.
        scene_doc = _read_json_zero_write(pkg_obj_path.parent / "scene.json")
        placements = (
            scene_doc.get("placements")
            if isinstance(scene_doc, Mapping) and isinstance(scene_doc.get("placements"), Mapping)
            else None
        )
        for obj in _catalogue_rows(doc, "objects"):
            object_id = str(obj.get("object_id") or obj.get("id") or "").strip()
            if not object_id or object_id in seen:
                continue
            location = str(obj.get("location_id") or obj.get("room_id") or "").strip()
            if not _custom_world_object_matches_location(location, current):
                continue
            seen.add(object_id)
            placement = placements.get(object_id) if placements is not None else None
            rows.append(_custom_world_row(
                object_id,
                obj,
                source="world_package",
                location_id=location,
                placement=placement if isinstance(placement, Mapping) else None,
            ))

    for rel in CUSTOM_EDITOR_WORLD_FILES:
        doc = _read_json_zero_write(base.joinpath(*rel))
        if not doc or not isinstance(doc.get("objects"), (list, Mapping)):
            continue
        rooms = _custom_room_map(doc)
        for obj in _catalogue_rows(doc, "objects"):
            object_id = str(obj.get("id") or obj.get("object_id") or "").strip()
            if not object_id or object_id in seen:
                continue
            room_id = str(obj.get("room_id") or obj.get("location_id") or "").strip()
            if not _custom_editor_room_matches(room_id, rooms, current):
                continue
            seen.add(object_id)
            rows.append(_custom_world_row(object_id, obj, source="world_editor", location_id=room_id))
    return rows


def _custom_zone_from_row(row: Mapping[str, Any]) -> dict[str, Any]:
    profile = row.get("matter_profile") if isinstance(row.get("matter_profile"), Mapping) else {}
    zone_id = str(row.get("object_id") or "")
    ambient = str(profile.get("ambient_zone") or "room").strip().lower()
    if ambient not in AMBIENT_ZONES:
        ambient = "room"
    capacity = profile.get("capacity_slots")
    if not isinstance(capacity, int) or isinstance(capacity, bool) or capacity <= 0:
        capacity = 4
    return {
        "zone_id": zone_id,
        "label_cn": str(row.get("label_cn") or zone_id)[:40],
        "ambient_zone": ambient,
        "water_source": bool(profile.get("water_source")),
        "capacity_slots": max(1, min(24, int(capacity))),
        "visibility": "shared",
        "surface_cleanliness": "clean",
        "from_custom_world": True,
    }


def _object_from_custom_world(
    row: Mapping[str, Any],
    *,
    parent_id: str = "home_staging_corner",
) -> dict[str, Any]:
    profile = row.get("matter_profile") if isinstance(row.get("matter_profile"), Mapping) else {}
    object_id = str(row.get("object_id") or "")
    pref_parent = str(row.get("preferred_parent_id") or "").strip()
    effective_parent = pref_parent if pref_parent in _default_zones() and pref_parent != "subject_private_drawer" else parent_id
    item_kind = str(profile.get("item_kind") or "everyday")
    if item_kind not in ITEM_KINDS:
        item_kind = "everyday"
    capacity = profile.get("capacity_slots")
    if not isinstance(capacity, int) or isinstance(capacity, bool) or capacity < 0:
        capacity = 0
    paper_like = bool(profile.get("paper_like")) or item_kind == "paper"
    obj = _object_row(
        object_id,
        str(row.get("label_cn") or object_id)[:60],
        item_kind=item_kind,
        parent_id=effective_parent,
        capacity_slots=min(24, int(capacity)),
        paper_like=paper_like,
        material_units=int(profile.get("material_units") or 1),
        assembly_role=str(profile.get("assembly_role") or "none"),
        fit_size_class=profile.get("fit_size_class"),
        accepts_insert_size_classes=profile.get("accepts_insert_size_classes") or (),
    )
    obj["from_custom_world"] = True
    if profile.get("container_compatible") is True:
        obj["container_compatible"] = True
    shelf_life = profile.get("shelf_life_hours")
    if isinstance(shelf_life, (int, float)) and not isinstance(shelf_life, bool) and float(shelf_life) > 0:
        obj["shelf_life_hours"] = float(shelf_life)
        obj["freshness"] = "fresh"
    elif item_kind in ("ingredient", "prepared_food", "drink"):
        obj["freshness"] = "fresh" if item_kind != "drink" else "non_perishable"
    portions = profile.get("portions")
    if isinstance(portions, int) and not isinstance(portions, bool) and portions >= 1:
        obj["portions_total"] = min(99, int(portions))
        obj["portions_left"] = min(99, int(portions))
    raw_use_profile = row.get("use_profile") if row.get("use_profile") is not None else profile.get("use_profile")
    if raw_use_profile is not None:
        try:
            normalized_up = _general_use.normalize_use_profile(raw_use_profile)
            obj["use_profile"] = normalized_up
            obj["use_state"] = _general_use.initial_use_state(normalized_up)
            if obj.get("portions_left") is None and any(
                c.get("kind") == "consume" for c in normalized_up.get("capabilities") or ()
            ):
                obj["portions_total"] = 1
                obj["portions_left"] = 1
        except _general_use.GeneralUseValidationError:
            pass
    return obj


def _discover_custom_world(root: Path | str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Return (custom zones, custom portable object rows) for the current place."""

    zones: list[dict[str, Any]] = []
    objects: list[dict[str, Any]] = []
    try:
        rows = _custom_world_rows(root)
    except Exception:  # noqa: BLE001 - a broken catalogue is simply absent
        return zones, objects
    for row in rows:
        if row.get("is_zone"):
            zones.append(_custom_zone_from_row(row))
        if not row.get("is_zone") or row.get("use_profile"):
            # Facilities already have a structural surface projection. An
            # authored use rule also needs the existing operational object,
            # otherwise the legacy affordance fallback silently loses it.
            objects.append(row)
    return zones, objects


def _materialize_custom_zone(
    state: dict[str, Any],
    root: Path | str,
    zone_id: Any,
) -> Optional[dict[str, Any]]:
    """Bring one discovered shared custom zone into the working state on write."""

    tid = str(zone_id or "").strip()
    if not tid:
        return None
    existing = _zone(state, tid)
    if existing is not None:
        return existing
    zones, _ = _discover_custom_world(root)
    for zone in zones:
        if str(zone.get("zone_id") or "") != tid:
            continue
        target = state.setdefault("zones", {})
        target[tid] = dict(zone)
        return dict(zone)
    return None


def _object_from_affordance(row: Mapping[str, Any], *, parent_id: str = "home_staging_corner") -> dict[str, Any]:
    traits = [str(trait) for trait in (row.get("traits") or [])]
    if "container" in traits:
        item_kind = "vessel"
        capacity = 2
    elif "usable" in traits:
        item_kind = "tool"
        capacity = 0
    else:
        item_kind = "everyday"
        capacity = 0
    object_id = str(row.get("object_id") or "").strip()
    obj = _object_row(
        object_id,
        str(row.get("label_cn") or object_id or "物件")[:60],
        item_kind=item_kind,
        parent_id=parent_id,
        capacity_slots=capacity,
    )
    obj["from_open_affordance"] = True
    return obj


def _extras_for_view(state: Mapping[str, Any], root: Path | str) -> list[dict[str, Any]]:
    known_zones = set(state.get("zones") or {})
    known_objects = set(state.get("matter_objects") or {})
    extras: list[dict[str, Any]] = []
    seen: set[str] = set()
    _, custom_objects = _discover_custom_world(root)
    # An authored matter_profile is richer than the generic affordance read of
    # the same catalogue row, so it wins exactly as it does in _ensure_object.
    profiled_ids = {
        str(row.get("object_id") or "").strip()
        for row in custom_objects
        if row.get("has_matter_profile") or row.get("use_profile")
    }
    for row in _discover_open_objects(root):
        oid = str(row.get("object_id") or "").strip()
        if not oid or oid in known_zones or oid in known_objects or oid in seen:
            continue
        if oid in profiled_ids:
            continue
        seen.add(oid)
        extras.append(_object_from_affordance(row))
    for row in custom_objects:
        oid = str(row.get("object_id") or "").strip()
        if not oid or (oid in known_zones and not row.get("use_profile")) or oid in known_objects or oid in seen:
            continue
        seen.add(oid)
        extras.append(_object_from_custom_world(row))
    return extras


def _ensure_object(
    state: dict[str, Any],
    root: Path | str,
    object_id: Any,
    *,
    actor_side: str,
    now_text: Optional[str] = None,
) -> dict[str, Any]:
    """Return a real object; materialise an external one on first real reference."""

    oid = str(object_id or "").strip()
    if not oid:
        raise V08MatterError("INVALID_FIELDS", "object_id is required")
    existing = _object(state, oid)
    if existing is not None:
        return existing
    if actor_side != "subject":
        raise V08MatterError("OBJECT_NOT_FOUND", f"unknown object: {oid}")

    # A custom matter_profile is richer than the generic affordance traits, so
    # it wins when one is authored.  Otherwise the shipped catalogue keeps its
    # existing materialisation (and its legacy ``from_open_affordance`` flag).
    custom_row: Optional[dict[str, Any]] = None
    for row in _discover_custom_world(root)[1]:
        if str(row.get("object_id") or "").strip() == oid:
            custom_row = row
            break
    if custom_row is not None and (custom_row.get("has_matter_profile") or custom_row.get("use_profile")):
        obj = _object_from_custom_world(custom_row)
        state.setdefault("matter_objects", {})[oid] = obj
        if now_text is not None:
            _anchor_object_clocks_if_needed(state, obj, now_text=now_text)
        return dict(obj)

    for row in _discover_open_objects(root):
        if str(row.get("object_id") or "").strip() != oid:
            continue
        obj = _object_from_affordance(row)
        objects = state.setdefault("matter_objects", {})
        objects[oid] = obj
        if now_text is not None:
            _anchor_object_clocks_if_needed(state, obj, now_text=now_text)
        return dict(obj)
    if custom_row is not None:
        obj = _object_from_custom_world(custom_row)
        state.setdefault("matter_objects", {})[oid] = obj
        if now_text is not None:
            _anchor_object_clocks_if_needed(state, obj, now_text=now_text)
        return dict(obj)
    raise V08MatterError("OBJECT_NOT_FOUND", f"unknown object: {oid}")


# ---------------------------------------------------------------------------
# Living-needs relief hints (read-only; never creates a profile)
# ---------------------------------------------------------------------------


def _lived_need_relief_hints(root: Path | str, item_kind: str) -> dict[str, Any]:
    """Return a friendly hint only when the instance already opted into needs.

    No profile file is ever created.  A profile that is absent, disabled or
    malformed simply yields no hint and no side effect.
    """

    candidates = (
        Path(root) / "state" / "lived_needs_profile.json",
        Path(root) / "body" / "lived_needs_profile.json",
        Path(root) / "lived_needs_profile.json",
    )
    profile: Optional[dict[str, Any]] = None
    for path in candidates:
        try:
            if not path.is_file() or path.is_symlink():
                continue
            parsed = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError):
            continue
        if isinstance(parsed, Mapping):
            profile = dict(parsed)
            break
    if not profile or profile.get("enabled") is not True:
        return {}

    need = "thirst" if item_kind == "drink" else "hunger" if item_kind in ("prepared_food", "ingredient") else None
    if need is None:
        return {}
    # A gentle, bounded hint; the Body owner remains the only writer of levels.
    return {need: 0.15}


# ---------------------------------------------------------------------------
# Projection helpers
# ---------------------------------------------------------------------------


def _projected_placement_relation(state: Mapping[str, Any], obj: Mapping[str, Any]) -> str:
    relation = str(obj.get("placement_relation") or "")
    if relation in PLACEMENT_RELATIONS:
        return relation
    if obj.get("held_by"):
        return ""
    return _default_placement_relation(state, str(obj.get("parent_id") or ""))


def _projected_anchor_page(obj: Mapping[str, Any]) -> Optional[int]:
    """A page mark is a bounded position, never a grant to the page's text."""

    if str(obj.get("placement_relation") or "") != "tucked_in":
        return None
    value = obj.get("anchor_page")
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    if not (1 <= value <= 2000):
        return None
    return value


def _visible_children_ids(
    state: Mapping[str, Any],
    parent_id: str,
    *,
    actor_side: str = "subject",
) -> list[str]:
    children = _children_of(state, parent_id)
    if actor_side != "partner":
        return children
    objs = state.get("matter_objects") or {}
    out: list[str] = []
    for cid in children:
        cobj = objs.get(cid)
        if not isinstance(cobj, Mapping):
            continue
        if cobj.get("_subject_hidden") or _is_private_object(state, cobj):
            continue
        out.append(cid)
    return out


def _visible_assembled_parts_of(
    state: Mapping[str, Any],
    host_id: str,
    *,
    actor_side: str = "subject",
) -> list[str]:
    parts = _assembled_parts_of(state, host_id)
    if actor_side != "partner":
        return parts
    objs = state.get("matter_objects") or {}
    out: list[str] = []
    for pid in parts:
        pobj = objs.get(pid)
        if not isinstance(pobj, Mapping):
            continue
        if pobj.get("_subject_hidden") or _is_private_object(state, pobj):
            continue
        out.append(pid)
    return out


def _object_projection(
    state: Mapping[str, Any],
    obj: Mapping[str, Any],
    *,
    subject_view: bool = False,
    journey_doc: Optional[Mapping[str, Any]] = None,
    now_dt: Optional[datetime] = None,
    withhold_unread_inscription: bool = False,
) -> dict[str, Any]:
    object_id = str(obj.get("object_id") or "")
    actor_side = "subject" if subject_view else "partner"
    # The words on a slip are not the subject's knowledge until she really read
    # them.  When the engine can tell where she is, an unread inscription is a
    # physical fact ("the paper has writing") but not readable content: the
    # projection still shows the paper, the legibility and the honest read state,
    # while the characters themselves stay off her ordinary surfaces.  The
    # partner/author projection and the local editor/admin read keep the words.
    note_state = note_read_state(obj)
    inscription_visible = not (
        subject_view
        and withhold_unread_inscription
        and note_state != "read"
    )
    children = _visible_children_ids(state, object_id, actor_side=actor_side)
    association = obj.get("subject_association")
    reading_mark = obj.get("reading_mark")
    scalding_remaining = (
        _scalding_remaining_minutes(obj, now_dt) if now_dt is not None else 0
    )
    objects_map = state.get("matter_objects")
    if not isinstance(objects_map, Mapping):
        objects_map = {}
    if object_id not in objects_map:
        objects_map = {**objects_map, object_id: obj}
    location = _derive_effective_location_readonly(
        object_id,
        objects_map,
        zones_by_id=state.get("zones") if isinstance(state.get("zones"), Mapping) else {},
        perspective="subject" if subject_view else "partner",
        journey_doc=journey_doc,
    )
    row = {
        "object_id": object_id,
        "label_cn": obj.get("label_cn"),
        "item_kind": obj.get("item_kind"),
        "parent_id": obj.get("parent_id"),
        "capacity_slots": int(obj.get("capacity_slots") or 0),
        "occupancy": len(children),
        "children_ids": children,
        "thermal": obj.get("thermal"),
        "cook_state": obj.get("cook_state"),
        "moisture": obj.get("moisture"),
        "cleanliness": obj.get("cleanliness"),
        "freshness": obj.get("freshness"),
        "portions_left": obj.get("portions_left"),
        "portions_total": obj.get("portions_total"),
        "paper_like": bool(obj.get("paper_like")),
        "inscribed_text_cn": _inscription_text(obj) if inscription_visible else None,
        "note_legibility": note_legibility(obj),
        # Whether *she* has really looked and read it: an honest fact beside the
        # paper's own words, never a replacement for them.  Admin/author views
        # keep the inscription itself exactly as before.
        "note_read_state": note_state,
        "subject_note_read_at": obj.get("subject_note_read_at"),
        "subject_note_looked_at": obj.get("subject_note_looked_at"),
        "requires_cooking": bool(obj.get("requires_cooking")),
        "lent_by": obj.get("lent_by"),
        # v0.4 Ch.42: a borrowed neighborhood item keeps its honest loan record on
        # the very same home object; there is never a second copy.
        "loan_meta": copy.deepcopy(obj.get("loan_meta")),
        "delivered_to_board": obj.get("delivered_to_board"),
        "material_units": max(1, int(obj.get("material_units") or 1)),
        "assembly_role": obj.get("assembly_role") or "none",
        "assembled_into_id": obj.get("assembled_into_id"),
        "assembled_parts_ids": _visible_assembled_parts_of(state, object_id, actor_side=actor_side),
        "fit_status": obj.get("fit_status") or "none",
        "fit_size_class": obj.get("fit_size_class"),
        "accepts_insert_size_classes": list(obj.get("accepts_insert_size_classes") or []),
        "fit_attempted_host_id": obj.get("fit_attempted_host_id"),
        "transcribed_source": copy.deepcopy(obj.get("transcribed_source")),
        "wear_state": obj.get("wear_state") or "intact",
        "patch_note_cn": obj.get("patch_note_cn"),
        "visibility": obj.get("visibility") or "shared",
        "derived_role_cn": derived_role_cn(
            state, obj, inscription_visible=inscription_visible
        ),
        "subject_last_seen_parent": obj.get("subject_last_seen_parent"),
        "impression_stale": bool(obj.get("impression_stale")),
        "last_observed_at": obj.get("last_observed_at"),
        "shelf_life_hours": obj.get("shelf_life_hours"),
        "proposed_use": copy.deepcopy(obj.get("proposed_use")),
        # Layer 2: how it sits on/in a carrier, and whether it is in hand.
        "placement_relation": _projected_placement_relation(state, obj),
        "posture_tag": str(obj.get("posture_tag") or ""),
        "anchor_page": _projected_anchor_page(obj),
        "held_by": obj.get("held_by"),
        "open_state": _object_open_state(obj),
        # Ch.39 §二/§六: carrier-chain location is derived live on every read.
        # Child rows keep one real ``parent_id``; moving the carrier never
        # rewrites them, and a subject projection only walks what she believes.
        "effective_zone_id": location["effective_zone_id"],
        "effective_place_id": location["effective_place_id"],
        "carrier_chain": list(location["carrier_chain"]),
        "carried_on_journey": bool(location["carried_on_journey"]),
        # Layer 3: an attributed personal association, never objective fact.
        "subject_association": (
            copy.deepcopy(dict(association)) if isinstance(association, Mapping) else None
        ),
        # Ch.21 §3: "just poured, still too hot" is objective physics with a
        # real deadline; the page mark is a position, never a claim of mastery.
        "scalding_until_iso": obj.get("scalding_until_iso"),
        "scalding_wait_minutes": int(obj.get("scalding_wait_minutes") or 0),
        "scalding": scalding_remaining > 0,
        "scalding_remaining_minutes": scalding_remaining,
        "reading_mark": (
            copy.deepcopy(dict(reading_mark)) if isinstance(reading_mark, Mapping) else None
        ),
        "consecutive_returns": int(obj.get("consecutive_returns") or 0),
        "preferred_home_slot": obj.get("preferred_home_slot"),
        "is_habitual_slot": bool(
            obj.get("is_habitual_slot") or int(obj.get("consecutive_returns") or 0) >= 3
        ),
        "active": _is_active(obj),
    }
    for opt_key in (
        "provenance_tag",
        "provenance_cn",
        "tucked_note_cn",
        "empty_box_occupied_by_cat",
        "unpacked",
        "heat_smudged",
        "water_smudged",
        "plate_lid_covered",
        "is_water_ring",
        "ring_dry_center_ratio",
        "ring_dry_minutes",
        "gift_meta",
    ):
        if opt_key in obj:
            row[opt_key] = copy.deepcopy(obj[opt_key])
    if _has_plate_lid_cover(state, obj):
        row["plate_lid_covered"] = True
        row["cooling_rate_multiplier"] = 0.5
    elif "plate_lid_covered" in obj:
        row["plate_lid_covered"] = bool(obj.get("plate_lid_covered"))
        row["cooling_rate_multiplier"] = 1.0
    if _is_tabletop_water_ring(state, obj) and "ring_dry_center_ratio" not in row:
        row["ring_dry_center_ratio"] = _current_ring_dry_center_ratio(obj)
    if subject_view:
        # The subject never learns that a partner moved something until she
        # actually reaches/inspects it.  The stale flag is a God-view fact.
        row.pop("impression_stale", None)
        row["not_at_believed_spot"] = bool(obj.get("not_at_believed_spot"))
    if obj.get("from_open_affordance"):
        row["from_open_affordance"] = True
    up_proj, us_proj = _general_use.project_use_profile_and_state(obj, now_dt=now_dt)
    if up_proj is not None:
        row["use_profile"] = up_proj
        row["use_state"] = us_proj
    return row


def _zone_projection(
    state: Mapping[str, Any],
    zone: Mapping[str, Any],
    *,
    actor_side: str = "subject",
) -> dict[str, Any]:
    zone_id = str(zone.get("zone_id") or "")
    children = _visible_children_ids(state, zone_id, actor_side=actor_side)
    return {
        "zone_id": zone_id,
        "label_cn": zone.get("label_cn"),
        "ambient_zone": zone.get("ambient_zone"),
        "water_source": bool(zone.get("water_source")),
        "capacity_slots": int(zone.get("capacity_slots") or 0),
        "occupancy": len(children),
        "children_ids": children,
        "visibility": zone.get("visibility") or "shared",
        "surface_cleanliness": zone.get("surface_cleanliness") or "clean",
    }


def _is_private_object(state: Mapping[str, Any], obj: Mapping[str, Any]) -> bool:
    if obj.get("private") is True or obj.get("unshared") is True:
        return True
    if str(obj.get("visibility") or "shared").strip().lower() == "private":
        return True
    objs = state.get("matter_objects") if isinstance(state.get("matter_objects"), Mapping) else {}
    cur = obj.get("parent_id") or obj.get("zone_id") or obj.get("location")
    seen: set[str] = set()
    oid = str(obj.get("object_id") or "")
    if oid:
        seen.add(oid)
    for _ in range(24):
        if not cur:
            break
        cur_id = str(cur)
        if cur_id in seen:
            break
        seen.add(cur_id)
        zone = _zone(state, cur_id)
        if zone is not None:
            return _is_private_zone(zone)
        pobj = objs.get(cur_id)
        if not isinstance(pobj, Mapping):
            break
        if pobj.get("private") is True or pobj.get("unshared") is True:
            return True
        if str(pobj.get("visibility") or "shared").strip().lower() == "private":
            return True
        cur = pobj.get("parent_id") or pobj.get("zone_id") or pobj.get("location")
    return False


def _is_private_zone(zone: Mapping[str, Any]) -> bool:
    return str(zone.get("visibility") or "shared") == "private"


# ---------------------------------------------------------------------------
# Public read view (100% zero-write)
# ---------------------------------------------------------------------------


#: Item kinds / markers that count as real craft or writing matter at hand.
def _is_craft_ready(obj: Mapping[str, Any]) -> bool:
    kind = str(obj.get("item_kind") or "")
    if kind in ("tool", "paper"):
        return True
    if bool(obj.get("paper_like")):
        return True
    if str(obj.get("assembly_role") or "none") != "none":
        return True
    if str(obj.get("fit_status") or "none") != "none":
        return True
    if kind == "material" and int(obj.get("material_units") or 0) >= 1:
        return True
    return False


_STOW_ZONE_HINTS: tuple[str, ...] = ("抽屉", "柜", "收纳", "箱", "staging", "drawer", "cabinet")


def _is_stow_zone(zone_id: str, zone: Optional[Mapping[str, Any]]) -> bool:
    if str(zone_id or "") in ("home_staging_corner", "subject_private_drawer"):
        return True
    haystack = f"{zone_id} {str((zone or {}).get('label_cn') or '')}".lower()
    return any(hint in haystack for hint in _STOW_ZONE_HINTS)


def _absence_epistemics_rows_zero_write(
    root: Path | str,
    *,
    observed_zone_ids: Optional[Sequence[str]] = None,
    occluded_zone_ids: Optional[Sequence[str]] = None,
    actor_side: str = "subject",
    now_iso: Optional[str] = None,
    _state_override: Optional[Mapping[str, Any]] = None,
) -> list[dict[str, Any]]:
    """Every anchored-but-absent familiar object plus what the subject can know.

    A spot only becomes an expectation after the object has genuinely lived in
    that same zone at least twice (``familiar_spot_anchor_zone``).  An occluded
    or simply non-observed expected zone yields ``unknown_unobserved`` -- never a
    fabricated "it is gone" story.
    """

    if actor_side not in ("subject", "partner"):
        raise V08MatterError("FORBIDDEN_ACTOR_SIDE", f"unknown actor_side: {actor_side!r}")

    now_dt, now_text = _resolve_now(now_iso)
    if _state_override is not None:
        state = dict(_state_override)
    else:
        state = _project_state(_read_state_zero_write(root), now_dt, now_text, root=root)
    observed = set(str(z) for z in observed_zone_ids) if observed_zone_ids is not None else None
    occluded = set(str(z) for z in occluded_zone_ids) if occluded_zone_ids is not None else set()

    rows: list[dict[str, Any]] = []
    for oid in sorted(state.get("matter_objects") or {}):
        obj = state["matter_objects"][oid]
        if not isinstance(obj, Mapping) or not _is_active(obj):
            continue
        if obj.get("_subject_hidden"):
            continue
        if actor_side == "partner" and _is_private_object(state, obj):
            continue
        anchor = str(obj.get("familiar_spot_anchor_zone") or "").strip()
        if not anchor:
            continue  # never lived there twice: no expectation to notice
        current_zone = _zone_id_for(state, obj)
        if current_zone is not None and str(current_zone) == anchor:
            continue  # right where it is normally kept: nothing to notice

        zone = _zone(state, anchor)
        zone_label = str((zone or {}).get("label_cn") or "原来的地方")
        label = _public_label(obj)
        if anchor in occluded or (observed is not None and anchor not in observed):
            epistemic = "unknown_unobserved"
            cue_cn: Optional[str] = None
        else:
            epistemic = "witnessed_empty"
            cue_cn = f"平时搁在{zone_label}的「{label}」这会儿空着"
        rows.append({
            "object_id": oid,
            "label_cn": label,
            "expected_zone_id": anchor,
            "zone_label_cn": zone_label,
            "epistemic_state": epistemic,
            "cue_cn": cue_cn,
            "zero_blame": True,
        })
    return rows


def inspect_absence_epistemics_zero_write(
    root: Path | str,
    *,
    observed_zone_ids: Optional[Sequence[str]] = None,
    occluded_zone_ids: Optional[Sequence[str]] = None,
    actor_side: str = "subject",
    now_iso: Optional[str] = None,
) -> list[dict[str, Any]]:
    """Pure helper: the epistemic state of every familiar absence (zero-write)."""

    return _absence_epistemics_rows_zero_write(
        root,
        observed_zone_ids=observed_zone_ids,
        occluded_zone_ids=occluded_zone_ids,
        actor_side=actor_side,
        now_iso=now_iso,
    )


def project_familiar_absence_cues_zero_write(
    root: Path | str,
    *,
    observed_zone_ids: Optional[Sequence[str]] = None,
    occluded_zone_ids: Optional[Sequence[str]] = None,
    actor_side: str = "subject",
    now_iso: Optional[str] = None,
    _state_override: Optional[Mapping[str, Any]] = None,
) -> list[dict[str, Any]]:
    """Calm, blame-free only-witnessed-empty cues; occluded spots stay unknown.

    Reads are 100% zero-write.  Partner projections never see private matter.
    ``_state_override`` lets a caller reuse an already-projected (and, for the
    subject, already-believed) state so an absence cue can never be derived from
    the hidden ground truth a subject has not witnessed yet.
    """

    rows = _absence_epistemics_rows_zero_write(
        root,
        observed_zone_ids=observed_zone_ids,
        occluded_zone_ids=occluded_zone_ids,
        actor_side=actor_side,
        now_iso=now_iso,
        _state_override=_state_override,
    )
    return [row for row in rows if row.get("epistemic_state") == "witnessed_empty"]


def project_workspace_scaffolds_zero_write(
    root: Path | str,
    *,
    actor_side: str = "subject",
    now_iso: Optional[str] = None,
    _state_override: Optional[Mapping[str, Any]] = None,
) -> list[dict[str, Any]]:
    """Purely derived "how easy it is to pick the thread back up" cues.

    No hidden phase score, no streak counter, no fake progress.  Every row is a
    live reading of what is actually sitting on an open surface; stowing things
    away lowers the ease and laying them back out raises it again.
    """

    if actor_side not in ("subject", "partner"):
        raise V08MatterError("FORBIDDEN_ACTOR_SIDE", f"unknown actor_side: {actor_side!r}")

    now_dt, now_text = _resolve_now(now_iso)
    if _state_override is not None:
        state = dict(_state_override)
    else:
        state = _project_state(_read_state_zero_write(root), now_dt, now_text, root=root)

    def visible(obj: Mapping[str, Any]) -> bool:
        if obj.get("_subject_hidden"):
            return False
        return not (actor_side == "partner" and _is_private_object(state, obj))

    def zone_for(zone_id: str) -> Optional[Mapping[str, Any]]:
        zone = _zone(state, zone_id)
        if zone is None:
            return None
        if actor_side == "partner" and _is_private_zone(zone):
            return None
        return zone

    def children(zone_id: str) -> list[Mapping[str, Any]]:
        out: list[Mapping[str, Any]] = []
        for oid in _children_of(state, zone_id):
            obj = state["matter_objects"].get(oid)
            if isinstance(obj, Mapping) and visible(obj):
                out.append(obj)
        return out

    def any_stowed(predicate) -> bool:
        """Is a matching item tucked into a staging corner / drawer / cabinet?"""

        for zid, zone in (state.get("zones") or {}).items():
            if str(zid) == "home_desk" or str(zid) == "kitchen_counter":
                continue
            if actor_side == "partner" and _is_private_zone(zone):
                continue
            if not _is_stow_zone(str(zid), zone):
                continue
            for oid in _children_of(state, str(zid)):
                obj = state["matter_objects"].get(oid)
                if isinstance(obj, Mapping) and visible(obj) and predicate(obj):
                    return True
        return False

    def row(zone_id: str, zone: Mapping[str, Any], domain: str, ease: str, summary: str, ids: list[str]) -> dict[str, Any]:
        return {
            "zone_id": zone_id,
            "zone_label_cn": zone.get("label_cn"),
            "ready_domain": domain,
            "startup_ease": ease,
            "summary_cn": summary,
            "derived_from_objects": ids,
            "zero_write": True,
        }

    scaffolds: list[dict[str, Any]] = []

    # 1) The writing / craft desk.
    desk = zone_for("home_desk")
    if desk is not None:
        desk_children = children("home_desk")
        desk_ready = [o for o in desk_children if _is_craft_ready(o)]
        cap = int(desk.get("capacity_slots") or 0)
        free = max(0, cap - len(desk_children if actor_side == "partner" else _children_of(state, "home_desk")))
        if desk_ready:
            scaffolds.append(row(
                "home_desk", desk, "craft_or_writing", "ready_at_hand",
                "书桌上有摆开的工具/纸张，接着动手或写画很顺手",
                [str(o.get("object_id")) for o in desk_ready],
            ))
        elif any_stowed(_is_craft_ready):
            scaffolds.append(row(
                "home_desk", desk, "craft_or_writing", "stowed_away",
                "桌边家伙什儿已经收进去了，重新摊开要多费一道手",
                [],
            ))
        elif cap > 0 and free == 0:
            scaffolds.append(row(
                "home_desk", desk, "craft_or_writing", "crowded_surface",
                "书桌上东西堆满了，腾不出地方接着动手",
                [],
            ))

    # 2) The kitchen counter: a clean cup, ready ingredients, or a dirty bowl.
    counter = zone_for("kitchen_counter")
    if counter is not None:
        kids = children("kitchen_counter")
        clean_vessels = [
            o for o in kids
            if str(o.get("item_kind")) == "vessel" and str(o.get("cleanliness") or "clean") == "clean"
        ]
        ready_food = [
            o for o in kids
            if str(o.get("item_kind")) in ("ingredient", "drink")
            and str(o.get("freshness") or "") != "spoiled"
        ]
        soiled_vessels = [
            o for o in kids
            if str(o.get("item_kind")) == "vessel"
            and str(o.get("cleanliness") or "clean") in ("used", "soiled")
        ]
        ready_ids = [str(o.get("object_id")) for o in clean_vessels + ready_food]
        if ready_ids:
            scaffolds.append(row(
                "kitchen_counter", counter, "warm_tea_or_cooking", "ready_at_hand",
                "备餐台上有干净的杯碗和食材，烧水或做点热的很顺手",
                ready_ids,
            ))
        elif soiled_vessels:
            scaffolds.append(row(
                "kitchen_counter", counter, "warm_tea_or_cooking", "needs_cleanup",
                "备餐台上的杯碗还没洗，得先刷干净才好用",
                [str(o.get("object_id")) for o in soiled_vessels],
            ))
        elif any_stowed(
            lambda o: str(o.get("item_kind")) in ("vessel", "ingredient", "drink")
        ):
            scaffolds.append(row(
                "kitchen_counter", counter, "warm_tea_or_cooking", "stowed_away",
                "备餐的家伙什儿都收起来了，要用得先去拿",
                [],
            ))

    return scaffolds


def _project_active_arrangements(
    state: Mapping[str, Any],
    *,
    actor_side: str,
    subject_view: bool,
) -> list[dict[str, Any]]:
    """Live projection: an arrangement is real only while every member is real.

    Nothing here trusts a stored "still intact" boolean.  A subject projection
    evaluates members against the state she is authorised to believe (no hidden
    partner move leaks pre-miss); a break she herself caused is honoured
    immediately so putting the clip back cannot silently resurrect the line.
    """

    arrangements = state.get("arrangements")
    if not isinstance(arrangements, Mapping):
        return []
    objects = state.get("matter_objects") or {}
    out: list[dict[str, Any]] = []
    for aid in sorted(arrangements):
        record = arrangements[aid]
        if not isinstance(record, Mapping):
            continue
        if record.get("broken_at"):
            invalidated_by = str(record.get("invalidated_by") or "")
            if not subject_view or invalidated_by == "subject":
                continue
        zone_id = str(record.get("zone_or_carrier_id") or "")
        members = [str(item) for item in (record.get("member_ids") or []) if str(item)]
        if len(members) < 2:
            continue
        zone = _zone(state, zone_id)
        carrier = _object(state, zone_id)
        if actor_side == "partner":
            if zone is not None and _is_private_zone(zone):
                continue
            if carrier is not None and _is_private_object(state, carrier):
                continue
        intact = True
        for member_id in members:
            member = objects.get(member_id)
            if not isinstance(member, Mapping) or not _is_active(member):
                intact = False
                break
            if member.get("_subject_hidden"):
                intact = False
                break
            if member.get("held_by"):
                intact = False
                break
            if actor_side == "partner" and _is_private_object(state, member):
                intact = False
                break
            if str(member.get("parent_id") or "") != zone_id:
                intact = False
                break
        if not intact:
            continue
        association = record.get("subject_association")
        out.append({
            "arrangement_id": str(record.get("arrangement_id") or aid),
            "zone_or_carrier_id": zone_id,
            "member_ids": members,
            "pattern": str(record.get("pattern") or ""),
            "created_by": record.get("created_by"),
            "created_at": record.get("created_at"),
            "subject_association": (
                copy.deepcopy(dict(association)) if isinstance(association, Mapping) else None
            ),
        })
    return out


def _project_zone_nicknames(
    state: Mapping[str, Any], *, actor_side: str
) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """Live nickname projection: an unshared name is wholly absent for a partner.

    There is no ``hidden_count`` and no placeholder row -- the partner view is
    byte-identical to a world where the private name was never coined, so no
    shared understanding can be assumed before it is explicitly shared.
    """

    raw = state.get("zone_nicknames")
    rows: list[dict[str, Any]] = []
    by_zone: dict[str, str] = {}
    if not isinstance(raw, Mapping):
        return rows, by_zone
    for zid in sorted(raw):
        entry = raw[zid]
        if not isinstance(entry, Mapping):
            continue
        text = str(entry.get("nickname_cn") or "").strip()
        if not text:
            continue
        shared = bool(entry.get("shared_with_partner"))
        if actor_side != "subject" and not shared:
            continue
        name = text[:MAX_NICKNAME_CHARS]
        rows.append({
            "zone_id": str(zid),
            "nickname_cn": name,
            "shared_with_partner": shared,
        })
        by_zone[str(zid)] = name
    return rows, by_zone


_STAGING_CORNER_ID = "home_staging_corner"


def _project_staging_corner(state: Mapping[str, Any], *, actor_side: str) -> dict[str, Any]:
    """Ch.25: the "顺手暂放角" as a calm, zero-write projection.

    Never a guilt score and never a debt: landing something here is simply
    "put it down for now".  Private matter is invisible to the partner, so the
    partner's slot count and labels must not include it (no side channel).
    """

    zone = _zone(state, _STAGING_CORNER_ID) or {}
    capacity_slots = 4
    item_ids: list[str] = []
    item_labels_cn: list[str] = []
    for oid in sorted(state.get("matter_objects") or {}):
        obj = state["matter_objects"][oid]
        if not isinstance(obj, Mapping) or not _is_active(obj):
            continue
        if obj.get("_subject_hidden"):
            continue
        if str(obj.get("parent_id") or "") != _STAGING_CORNER_ID:
            continue
        if actor_side == "partner" and _is_private_object(state, obj):
            continue
        item_ids.append(oid)
        item_labels_cn.append(_public_label(obj))
    occupied_slots = len(item_ids)
    is_full = occupied_slots >= capacity_slots
    if is_full:
        note_cn = "暂放角已经放满，先挪开一件再放新东西"
        full_hint_cn = "桌角暂放盘已放满 4 件小物，先挪开一件就能搁下"
    elif occupied_slots > 0:
        note_cn = "暂时放这儿，先不用急着归位"
        full_hint_cn = ""
    else:
        note_cn = ""
        full_hint_cn = ""
    return {
        "zone_id": _STAGING_CORNER_ID,
        "label_cn": str(zone.get("label_cn") or "顺手暂放角"),
        "capacity_slots": capacity_slots,
        "occupied_slots": occupied_slots,
        "free_slots": max(0, capacity_slots - occupied_slots),
        "item_ids": item_ids,
        "item_labels_cn": item_labels_cn,
        "is_full": is_full,
        "enters_todo": False,
        "clutter_penalty": 0,
        "obligation_debt": 0,
        "messy_guilt": False,
        "note_cn": note_cn,
        "full_hint_cn": full_hint_cn,
    }


def read_object_provenance_zero_write(
    root: Path | str,
    object_id: Any,
    *,
    actor_side: str = "partner",
) -> dict[str, Any]:
    """Read one world object's physical existence and visibility with zero writes.

    Distinguishes ``source_missing``, ``source_corrupt``, and ``source_symlink_refused``
    without falling back to default state, and withholds private details when
    ``actor_side == "partner"`` and the object is private or hidden in a private zone.
    """

    if actor_side not in ("subject", "partner"):
        raise V08MatterError("FORBIDDEN_ACTOR_SIDE", f"unknown actor_side: {actor_side!r}")

    clean_oid = str(object_id or "").strip()
    if not clean_oid:
        return {
            "source_state": "invalid_object_id",
            "exists": False,
            "active": False,
            "visible": False,
            "visible_to_partner": False,
            "object_id": "",
        }

    raw_root = Path(root)
    path = state_path(raw_root)
    try:
        if raw_root.is_symlink() or path.parent.is_symlink() or path.is_symlink():
            return {
                "source_state": "source_symlink_refused",
                "exists": False,
                "active": False,
                "visible": False,
                "visible_to_partner": False,
                "object_id": clean_oid,
            }
    except OSError:
        return {
            "source_state": "source_corrupt",
            "exists": False,
            "active": False,
            "visible": False,
            "visible_to_partner": False,
            "object_id": clean_oid,
        }

    if not path.exists():
        return {
            "source_state": "source_missing",
            "exists": False,
            "active": False,
            "visible": False,
            "visible_to_partner": False,
            "object_id": clean_oid,
        }
    if not path.is_file():
        return {
            "source_state": "source_corrupt",
            "exists": False,
            "active": False,
            "visible": False,
            "visible_to_partner": False,
            "object_id": clean_oid,
        }
    try:
        raw_text = path.read_text(encoding="utf-8")
        parsed = json.loads(raw_text)
    except (OSError, UnicodeDecodeError, ValueError, TypeError):
        return {
            "source_state": "source_corrupt",
            "exists": False,
            "active": False,
            "visible": False,
            "visible_to_partner": False,
            "object_id": clean_oid,
        }
    if not isinstance(parsed, Mapping):
        return {
            "source_state": "source_corrupt",
            "exists": False,
            "active": False,
            "visible": False,
            "visible_to_partner": False,
            "object_id": clean_oid,
        }

    raw_objects = parsed.get("matter_objects")
    if raw_objects is None:
        raw_objects = parsed.get("objects")
    if raw_objects is None:
        objects_map: dict[str, Mapping[str, Any]] = {}
    elif isinstance(raw_objects, Mapping):
        objects_map = {
            str(k): v
            for k, v in raw_objects.items()
            if isinstance(k, str) and k.strip() and isinstance(v, Mapping)
        }
    elif isinstance(raw_objects, list):
        objects_map = {
            str(v.get("object_id")): v
            for v in raw_objects
            if isinstance(v, Mapping) and isinstance(v.get("object_id"), str) and str(v.get("object_id")).strip()
        }
    else:
        return {
            "source_state": "source_corrupt",
            "exists": False,
            "active": False,
            "visible": False,
            "visible_to_partner": False,
            "object_id": clean_oid,
        }

    zones_map: dict[str, dict[str, Any]] = _default_zones()
    if isinstance(parsed.get("zones"), Mapping):
        for zid, zrow in parsed["zones"].items():
            if isinstance(zrow, Mapping) and str(zid).strip():
                zcopy = copy.deepcopy(dict(zrow))
                zcopy.setdefault("zone_id", str(zid))
                zones_map[str(zid)] = zcopy
    custom_zones, _ = _discover_custom_world(raw_root)
    for zrow in custom_zones or []:
        if isinstance(zrow, Mapping) and zrow.get("zone_id"):
            zones_map.setdefault(str(zrow["zone_id"]), copy.deepcopy(dict(zrow)))

    normalized_state = {"zones": zones_map, "matter_objects": objects_map}
    obj = objects_map.get(clean_oid)
    if obj is None:
        return {
            "source_state": "ok",
            "exists": False,
            "active": False,
            "visible": False,
            "visible_to_partner": False,
            "object_id": clean_oid,
        }

    active = _is_active(obj)
    is_priv_to_partner = _is_private_object(normalized_state, obj)
    visible_to_partner = bool(active and not is_priv_to_partner)
    hidden_from_subject = _object_is_hidden_from_subject(objects_map, clean_oid)
    visible_to_caller = visible_to_partner if actor_side == "partner" else bool(active and not hidden_from_subject)

    if not active or not visible_to_caller:
        return {
            "source_state": "ok",
            "exists": True,
            "active": bool(active),
            "consumed": bool(obj.get("consumed")),
            "discarded": bool(obj.get("discarded")),
            "returned_out": bool(obj.get("returned_out")),
            "visible": False,
            "visible_to_partner": visible_to_partner,
            "object_id": clean_oid,
            "label_cn": None,
            "item_kind": None,
            "paper_like": False,
            "inscribed_text_cn": None,
            "current_zone_id": None,
            "current_zone_cn": None,
            "parent_id": None,
            "wear_state": None,
            "lent_by": obj.get("lent_by"),
        }

    journey_doc = _read_neighborhood_journey_zero_write(raw_root)
    location = _derive_effective_location_readonly(
        clean_oid,
        objects_map,
        zones_by_id=zones_map,
        perspective="subject" if actor_side == "subject" else "partner",
        journey_doc=journey_doc,
    )
    eff_zone_id = location.get("effective_zone_id")
    zone_row = zones_map.get(str(eff_zone_id or "")) if eff_zone_id else None
    zone_label = str(zone_row.get("label_cn") or "") if isinstance(zone_row, Mapping) else ""
    return {
        "source_state": "ok",
        "exists": True,
        "active": True,
        "consumed": False,
        "discarded": False,
        "returned_out": False,
        "visible": True,
        "visible_to_partner": visible_to_partner,
        "object_id": clean_oid,
        "label_cn": str(obj.get("label_cn") or ""),
        "item_kind": str(obj.get("item_kind") or ""),
        "paper_like": bool(obj.get("paper_like")),
        "inscribed_text_cn": _inscription_text(obj),
        "current_zone_id": eff_zone_id,
        "current_zone_cn": zone_label or None,
        "parent_id": obj.get("parent_id"),
        "wear_state": str(obj.get("wear_state") or "intact"),
        "lent_by": obj.get("lent_by"),
    }


def read_builder_object_zero_write(root: Path | str, object_id: str, *, now_iso: Optional[str] = None) -> dict[str, Any]:
    """Local editor/admin only: actual and believed projections from one snapshot.

    This read deliberately includes private matter. It is never a phone/tool or
    character context port. Missing/corrupt archives are not replaced by defaults.
    """
    path = state_path(root)
    if Path(root).is_symlink() or path.parent.is_symlink() or path.is_symlink():
        raise V08MatterError("SOURCE_UNAVAILABLE", "生活存档路径不可用")
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeError) as exc:
        raise V08MatterError("SOURCE_UNAVAILABLE", "生活存档缺失或无法读取；不会用默认状态代替") from exc
    if not isinstance(raw, Mapping) or not isinstance(raw.get("matter_objects", raw.get("objects")), (Mapping, list)):
        raise V08MatterError("SOURCE_UNAVAILABLE", "生活存档格式不可读")
    now_dt, now_text = _resolve_now(now_iso)
    recorded = _read_state_zero_write(root, parsed_snapshot=raw)
    state = _project_state(recorded, now_dt, now_text, root=root)
    oid = str(object_id)
    actual = (state.get("matter_objects") or {}).get(oid)
    if actual is None:
        raise V08MatterError("NOT_FOUND", "生活存档里没有这件物品的独立记录；它可能尚未使用，或只是场景设施")
    if not _is_active(actual):
        raise V08MatterError("OBJECT_INACTIVE", "这件物品已消耗、丢弃或归还，不能继续显示旧状态")
    journey = _read_neighborhood_journey_zero_write(root)
    actual_row = _object_projection(state, actual, journey_doc=journey, now_dt=now_dt)
    believed = _subject_believed_state(state, now_dt=now_dt)
    known = (believed.get("matter_objects") or {}).get(oid)
    character = None
    if known is not None and not known.get("_subject_hidden"):
        # The "character" row is what she believes, not the author's copy.  When
        # the day has a real journey, unread written words stay off it; the
        # actual/raw rows above remain the author/admin view.
        character = _object_projection(
            believed, known, subject_view=True, journey_doc=journey, now_dt=now_dt,
            withhold_unread_inscription=journey is not None,
        )
    zones = state.get("zones") or {}
    for row in (actual_row, character):
        if row is not None:
            zone = zones.get(str(row.get("effective_zone_id") or "")) or {}
            row["zone_label_cn"] = zone.get("label_cn")
    raw_obj = (recorded.get("matter_objects") or {}).get(oid) or {}
    return {"actual": actual_row, "character": character, "raw_object": raw_obj,
            "history": {"operations": raw.get("operations", {}), "recent_acts": raw.get("recent_acts", [])},
            "zone": zones.get(str(actual_row.get("effective_zone_id") or "")) or {}, "at": now_text}


def read_matter_use_context_zero_write(root: Path | str, *, now_iso: Optional[str] = None) -> dict[str, Any]:
    """Four recently used capabilities, as the subject knows them, for decisions.

    Reuse the room's belief/timer and capability projections. This is current
    state, not a new experience ledger or proof of understanding a read page.
    Never include page/inscription text, hidden partner changes or new objects.
    """
    out: dict[str, Any] = {"status": "unavailable", "basis": "subject_known_state",
                          "not_for_sharing": True, "items": []}
    path = state_path(root)
    if path.is_symlink():
        return out
    if not path.is_file():
        out["status"] = "absent"
        return out
    try:
        parsed = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(parsed, Mapping):
            return out
        from components.life.scripts import v02_representation_lease_forget as rlf
        barrier = rlf.load_unified_forget_barrier_readonly(root)
        if barrier.get("fail_closed"):
            return out
        now_dt, now_text = _resolve_now(now_iso)
        state = _subject_believed_state(_project_state(
            _read_state_zero_write(root, parsed_snapshot=parsed), now_dt, now_text, root=root), now_dt=now_dt)
        rows: list[dict[str, Any]] = []
        for oid, obj in (state.get("matter_objects") or {}).items():
            if (not _is_active(obj) or obj.get("_subject_hidden")
                    or rlf.is_entity_forget_blocked(oid, barrier)):
                continue
            profile, use = _general_use.project_use_profile_and_state(obj, now_dt=now_dt)
            if not profile or not use:
                continue
            for cap in profile.get("capabilities") or ():
                if "subject" not in cap.get("allowed_actors", ["subject"]):
                    continue
                cid = str(cap.get("capability_id") or "")
                st = (use.get("by_capability") or {}).get(cid) or {}
                if not st.get("use_count"):
                    continue
                kind = cap.get("kind")
                facts: dict[str, Any] = {"use_count": st["use_count"]}
                if kind == "readable":
                    facts.update(current_page=st["current_page"], total_pages=st["total_pages"],
                                 at_last_page=st["current_page"] >= st["total_pages"] > 0)
                elif kind == "device":
                    for key in ("current_mode", "resource_left", "cooldown_active", "cooldown_until_iso",
                                "timer_status", "mode_deadline_at", "timer_next_mode",
                                "last_auto_transition_at", "last_auto_transition_to"):
                        if key in st:
                            facts[key] = st[key]
                elif kind == "consume":
                    facts["portions_left"] = obj.get("portions_left")
                rows.append({"object_id": str(oid)[:64], "label": str(obj.get("label_cn") or oid)[:40],
                             "capability_id": cid[:64], "kind": kind,
                             "private": _is_private_object(state, obj),
                             "known_use_at": str(st.get("last_read_at") or st.get("last_used_at") or "")[:40],
                             "state": facts})
        rows.sort(key=lambda row: (row["known_use_at"], row["object_id"], row["capability_id"]), reverse=True)
        out.update(status="available", items=rows[:4], omitted_count=max(0, len(rows) - 4))
    except (OSError, ValueError, TypeError, KeyError):
        # A failed read supplies no invented state and no old cached result.
        pass
    return out


def read_open_act_targets_zero_write(root: Path | str, *, now_iso: str) -> dict[str, Any]:
    """Return only currently observable, usable targets for a subject draft."""
    if not _state_file_exists(root):
        return {}
    presence = _subject_presence_zero_write(root)
    if presence["known"] and (presence["in_transit"] or presence.get("place_id") != "home"):
        return {}
    now_dt, now_text = _resolve_now(now_iso)
    state = _project_state(_read_state_zero_write(root), now_dt, now_text, root=root)
    zones = [
        {"zone_id": zone_id, "label_cn": zone.get("label_cn"), "visibility": zone.get("visibility")}
        for zone_id, zone in state["zones"].items() if not _is_private_zone(zone)
    ]
    objects = []
    for object_id, obj in _active_objects(state).items():
        if (obj.get("impression_stale") or obj.get("not_at_believed_spot")
                or obj.get("subject_last_seen_parent") != obj.get("parent_id")
                or _is_private_object(state, obj) or _is_sealed_from_subject(obj)
                or _subject_perception_block(state, root, object_id)):
            continue
        capabilities = (obj.get("use_profile") or {}).get("capabilities", [])
        if capabilities and not any("subject" in cap.get("allowed_actors", ["subject"]) for cap in capabilities):
            continue
        objects.append({
            "object_id": object_id, "label_cn": obj.get("label_cn"),
            "parent_id": obj.get("parent_id"), "visibility": obj.get("visibility"),
        })
    return {"zones": zones, "objects": objects}


def read_matter_space_view(
    root: Path | str,
    *,
    actor_side: str = "subject",
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Describe the real space.  Subject sees all; partner never sees private matter.

    The read is 100% zero-write: no directory, no file and no mtime is touched.
    """

    if actor_side not in ("subject", "partner"):
        raise V08MatterError("FORBIDDEN_ACTOR_SIDE", f"unknown actor_side: {actor_side!r}")

    now_dt, now_text = _resolve_now(now_iso)
    live_state = _project_state(_read_state_zero_write(root), now_dt, now_text, root=root)
    subject_view = actor_side == "subject"
    # Ch.39 §六: the real journey record is read strictly zero-write and only
    # used to derive where a carried carrier currently is.
    journey_doc = _read_neighborhood_journey_zero_write(root)
    # A pure matter instance that never ran a v0.4 journey has no "away" and no
    # real look to distinguish: keep its historical projection.  Once the engine
    # knows where she is, unread words are withheld from her own surfaces.
    withhold_unread_inscription = bool(subject_view and journey_doc is not None)
    state = _subject_believed_state(live_state, now_dt=now_dt) if subject_view else live_state

    nickname_rows, nickname_by_zone = _project_zone_nicknames(state, actor_side=actor_side)

    zones_out: list[dict[str, Any]] = []
    for zid in sorted(state.get("zones") or {}):
        zone = state["zones"][zid]
        if actor_side == "partner" and _is_private_zone(zone):
            continue
        zone_row = _zone_projection(state, zone, actor_side=actor_side)
        nickname = nickname_by_zone.get(str(zid))
        if nickname:
            zone_row["nickname_cn"] = nickname
        zones_out.append(zone_row)

    # Custom WorldGen / World-Editor zones exist in the real space before their
    # first write; overlay them in memory only (never materialise on a read).
    known_zone_ids = set(state.get("zones") or {})
    custom_zones, _ = _discover_custom_world(root)
    for zone in sorted(custom_zones, key=lambda row: str(row.get("zone_id") or "")):
        zid = str(zone.get("zone_id") or "")
        if not zid or zid in known_zone_ids:
            continue
        if actor_side == "partner" and _is_private_zone(zone):
            continue
        zone_row = _zone_projection(state, zone, actor_side=actor_side)
        nickname = nickname_by_zone.get(str(zid))
        if nickname:
            zone_row["nickname_cn"] = nickname
        zones_out.append(zone_row)

    objects_out: list[dict[str, Any]] = []
    for oid in sorted(state.get("matter_objects") or {}):
        obj = state["matter_objects"][oid]
        if not _is_active(obj):
            continue
        if obj.get("_subject_hidden"):
            continue
        if actor_side == "partner" and _is_private_object(state, obj):
            continue
        objects_out.append(
            _object_projection(
                state, obj, subject_view=subject_view, journey_doc=journey_doc, now_dt=now_dt,
                withhold_unread_inscription=withhold_unread_inscription,
            )
        )
    for extra in _extras_for_view(state, root):
        if extra.get("_subject_hidden"):
            continue
        if actor_side == "partner" and _is_private_object(state, extra):
            continue
        objects_out.append(
            _object_projection(
                state, extra, subject_view=subject_view, journey_doc=journey_doc, now_dt=now_dt,
                withhold_unread_inscription=withhold_unread_inscription,
            )
        )

    lights = _object_lights(state, root, now_text, actor_side=actor_side)
    for row in objects_out:
        if row.get("use_profile"):
            row["local_light"] = lights.get(str(row.get("object_id")), "unknown")

    recent_acts = copy.deepcopy(state.get("recent_acts") or [])
    if actor_side == "partner":
        recent_acts = []
    elif subject_view:
        # A partner-only act must not hint through the subject's recent list.
        recent_acts = [row for row in recent_acts if row.get("actor_side") != "partner"]

    return {
        "schema": VIEW_SCHEMA,
        "actor_side": actor_side,
        "generated_at": now_text,
        "revision": int(
            live_state.get("subject_view_revision" if subject_view else "revision") or 0
        ),
        "subject_view_revision": int(live_state.get("subject_view_revision") or 0),
        "zones": zones_out,
        "objects": objects_out,
        # Ch.16 §3 #13: the subject's own corner vocabulary, already filtered.
        "zone_nicknames": nickname_rows,
        # Live-projected: a single picked-up/moved member drops the whole line.
        "active_arrangements": _project_active_arrangements(
            state, actor_side=actor_side, subject_view=subject_view
        ),
        "recent_acts": recent_acts,
        "open_act_continuations": _act_checkpoints.project(
            live_state, root=root, subject=subject_view,
            is_private_ref=lambda ref: _is_private_zone(_zone(live_state, ref) or {}) or (
                _object(live_state, ref) is not None and _is_private_object(live_state, _object(live_state, ref)))),
        # Ch.16: an absent familiar thing only becomes a calm "空着" cue when
        # that spot is genuinely witnessed empty; occluded spots stay unknown.
        "familiar_absence_cues": project_familiar_absence_cues_zero_write(
            root, actor_side=actor_side, now_iso=now_text, _state_override=state
        ),
        # Ch.16: live, physically derived startup ease -- never a hidden score.
        "workspace_scaffolds": project_workspace_scaffolds_zero_write(
            root, actor_side=actor_side, now_iso=now_text, _state_override=state
        ),
        # Ch.25: the light landing corner -- slots only, never guilt or debt.
        "staging_corner": _project_staging_corner(state, actor_side=actor_side),
        "fabric_snapshot": (
            copy.deepcopy(dict(live_state["fabric_snapshot"]))
            if isinstance(live_state.get("fabric_snapshot"), Mapping)
            else None
        ),
        "fridge_duplicate_collision": (
            copy.deepcopy(dict(live_state["fridge_duplicate_collision"]))
            if isinstance(live_state.get("fridge_duplicate_collision"), Mapping)
            else None
        ),
        "fridge_duplicate_collisions": (
            copy.deepcopy(list(live_state["fridge_duplicate_collisions"]))
            if isinstance(live_state.get("fridge_duplicate_collisions"), list)
            else []
        ),
        "pending_body_relief_count": (
            len(live_state.get("pending_body_reliefs") or [])
            if actor_side == "subject"
            else 0
        ),
        "llm_calls": 0,
    }


# ---------------------------------------------------------------------------
# Primitive implementations (mutate the working state; return a step receipt)
# ---------------------------------------------------------------------------


def _carry_assembled_parts(
    state: dict[str, Any],
    host_id: str,
    target_id: str,
    *,
    now_text: str,
    mark_stale: bool,
) -> list[str]:
    """Move every fitted insert with its host, honestly occupying the new place."""

    carried: list[str] = []
    for part_id in _assembled_parts_of(state, host_id):
        live = state["matter_objects"].get(part_id)
        if not isinstance(live, dict):
            continue
        old_ambient = _ambient_for(state, live)
        if mark_stale:
            # A partner moved the host: freeze what the subject last saw, then
            # let the real object slip away underneath that belief.
            if live.get("subject_last_seen_parent") and not live.get("impression_stale"):
                live["subject_last_seen_snapshot"] = _capture_subject_snapshot(live)
            live["parent_id"] = target_id
            live["impression_stale"] = True
        else:
            live["parent_id"] = target_id
            _refresh_subject_belief(live)
        _anchor_object_clocks_if_needed(state, live, now_text=now_text, old_ambient=old_ambient)
        carried.append(part_id)
    return carried


def _apply_place_or_move(
    state: dict[str, Any],
    root: Path | str,
    step: Mapping[str, Any],
    *,
    now_text: str,
    default_relation: Optional[str] = None,
    op: str = "PLACE_OR_MOVE",
) -> dict[str, Any]:
    obj = _ensure_object(state, root, step.get("object_id"), actor_side="subject", now_text=now_text)
    target_id = _validate_target_exists(state, step.get("target_parent_id"), root=root)
    object_id = str(obj["object_id"])
    live = state["matter_objects"][object_id]
    old_parent = str(live.get("parent_id") or "")
    moved = old_parent != target_id

    explicit_relation = step.get("placement_relation")
    if explicit_relation is not None:
        relation = _choice(explicit_relation, PLACEMENT_RELATIONS, field="placement_relation")
    elif moved:
        relation = default_relation or _default_placement_relation(state, target_id)
    else:
        # Re-settling something in the same spot never reinterprets its posture.
        relation = str(live.get("placement_relation") or "") or _default_placement_relation(state, target_id)

    posture_given = step.get("posture_tag") is not None
    if posture_given:
        posture = _choice(step.get("posture_tag"), POSTURE_TAGS, field="posture_tag")
    else:
        posture = str(live.get("posture_tag") or "")
        if relation not in CARRIER_BOUND_RELATIONS:
            posture = _intrinsic_posture(posture)
        elif moved and str(live.get("placement_relation") or "") != relation:
            posture = _intrinsic_posture(posture)

    anchor_page: Optional[int] = None
    if relation == "tucked_in":
        if step.get("anchor_page") is not None:
            anchor_page = _int_field(
                step["anchor_page"], field="anchor_page", minimum=1, maximum=2000
            )
        elif not moved and str(live.get("placement_relation") or "") == "tucked_in":
            raw_anchor = live.get("anchor_page")
            if isinstance(raw_anchor, int) and not isinstance(raw_anchor, bool):
                anchor_page = raw_anchor
    elif step.get("anchor_page") is not None:
        raise V08MatterError("INVALID_FIELDS", "anchor_page is only meaningful for tucked_in")

    if relation not in CARRIER_BOUND_RELATIONS and not posture_given:
        posture = _intrinsic_posture(posture)

    target_live = _object(state, target_id)
    if relation == "tucked_in" and isinstance(target_live, Mapping):
        # A page marker only goes into a carrier that is still really here:
        # a returned loan or a book shut inside a closed container cannot be
        # reached by its ledger id.
        if not _is_active(target_live):
            raise V08MatterError("OBJECT_NOT_FOUND", f"unknown target: {target_id}")
        if _object_obscured_by_container(state.get("matter_objects") or {}, target_id):
            raise V08MatterError(
                "INVALID_CONTAINMENT",
                "那本书收在关着的地方，先打开再夹页。",
            )
        if anchor_page is None:
            # "Tuck it where I already am": the page she has really reached.
            # A book that was never opened has no acquired page, so nothing is
            # invented and the marker simply carries no page number.
            anchor_page = _general_use.readable_page_position(target_live)

    _validate_placement(state, obj, target_id, carrier_relation=relation)
    _validate_carrier_relation(state, target_id, relation, anchor_page)
    old_ambient = _ambient_for(state, obj)

    old_posture = str(live.get("posture_tag") or "")
    live["parent_id"] = target_id
    live["held_by"] = None
    live["placement_relation"] = relation
    live["posture_tag"] = posture
    live["anchor_page"] = anchor_page
    if moved or live.get("placed_at") is None or (posture_given and posture != old_posture):
        live["placed_at"] = now_text
    if step.get("open_state") is not None:
        live["open_state"] = _choice(step.get("open_state"), _OPEN_STATES, field="open_state")
    if step.get("plate_lid_covered") is not None:
        live["plate_lid_covered"] = _strict_bool(
            step.get("plate_lid_covered"), field="plate_lid_covered"
        )
    _refresh_subject_belief(live)
    _note_familiar_contact(state, live, zone_id=_zone_id_for(state, live))
    _anchor_object_clocks_if_needed(state, live, now_text=now_text, old_ambient=old_ambient)
    broken = _break_arrangements_for_member(
        state, object_id, now_text=now_text, reason="MEMBER_MOVED", actor_side="subject"
    ) if moved else []
    carried = _carry_assembled_parts(state, object_id, target_id, now_text=now_text, mark_stale=False)
    fridge_collision = (
        _detect_and_record_fridge_duplicate_collision(
            state, live, target_id, now_text=now_text
        )
        if moved
        else None
    )
    step_out: dict[str, Any] = {
        "op": op,
        "status": "applied",
        "object_id": obj["object_id"],
        "target_parent_id": target_id,
        "placement_relation": relation,
        "posture_tag": posture,
        "anchor_page": anchor_page,
        "broken_arrangement_ids": broken,
        "carried_part_ids": carried,
    }
    if fridge_collision is not None:
        step_out["fridge_duplicate_collision"] = copy.deepcopy(fridge_collision)
    return step_out


def _apply_take_object(
    state: dict[str, Any],
    root: Path | str,
    step: Mapping[str, Any],
    *,
    now_text: str,
) -> dict[str, Any]:
    """Pick an object up: the carrier binding breaks, intrinsic traces stay."""

    obj = _ensure_object(state, root, step.get("object_id"), actor_side="subject", now_text=now_text)
    object_id = str(obj["object_id"])
    live = state["matter_objects"].get(object_id)
    if not isinstance(live, dict) or not _is_active(live):
        raise V08MatterError("OBJECT_NOT_FOUND", f"unknown object: {object_id}")
    holder = str(live.get("held_by") or "")
    if holder and holder != "subject":
        raise V08MatterError("INVALID_FIELDS", "that object is held by someone else")
    previous_relation = str(live.get("placement_relation") or "")
    live["held_by"] = "subject"
    _clear_carrier_binding(live, relation="")
    _refresh_subject_belief(live)
    broken = _break_arrangements_for_member(
        state, object_id, now_text=now_text, reason="MEMBER_TAKEN", actor_side="subject"
    )
    return {
        "op": "TAKE_OBJECT",
        "status": "applied",
        "object_id": object_id,
        "held_by": "subject",
        "previous_placement_relation": previous_relation,
        "placement_relation": "",
        "posture_tag": str(live.get("posture_tag") or ""),
        "anchor_page": None,
        "broken_arrangement_ids": broken,
    }


def _apply_arrange_objects(
    state: dict[str, Any],
    root: Path | str,
    step: Mapping[str, Any],
    *,
    now_text: str,
    actor_side: str = "subject",
) -> dict[str, Any]:
    """Record one intentional group arrangement; validity is projected live."""

    target_id = _validate_target_exists(state, step.get("zone_or_carrier_id"), root=root)
    raw_members = step.get("member_ids")
    if not isinstance(raw_members, (list, tuple)):
        raise V08MatterError("INVALID_FIELDS", "member_ids must be a list of object ids")
    member_ids: list[str] = []
    for raw in raw_members:
        member = str(raw or "").strip()
        if not member:
            raise V08MatterError("INVALID_FIELDS", "member_ids must not contain blanks")
        if member in member_ids:
            raise V08MatterError("INVALID_FIELDS", "member_ids must be unique")
        member_ids.append(member)
    if not (2 <= len(member_ids) <= 8):
        raise V08MatterError("INVALID_FIELDS", "member_ids must contain 2..8 objects")
    pattern = _choice(step.get("pattern"), ARRANGEMENT_PATTERNS, field="pattern")
    for member_id in member_ids:
        live = state["matter_objects"].get(member_id)
        if not isinstance(live, dict) or not _is_active(live):
            raise V08MatterError("OBJECT_NOT_FOUND", f"unknown object: {member_id}")
        if live.get("held_by"):
            raise V08MatterError("INVALID_FIELDS", f"object is held, not placed: {member_id}")
        if str(live.get("parent_id") or "") != target_id:
            raise V08MatterError(
                "INVALID_TARGET",
                "every member must already sit directly at the arrangement spot",
            )
    arrangement_id = _optional_text(step.get("arrangement_id"), max_len=64, field="arrangement_id")
    if arrangement_id is None:
        arrangement_id = _new_object_id("arr", target_id, pattern, *member_ids, now_text)
    initial_association: Optional[dict[str, Any]] = None
    raw_assoc = step.get("subject_association")
    raw_assoc_text = None
    if isinstance(raw_assoc, Mapping):
        raw_assoc_text = raw_assoc.get("text")
    elif raw_assoc is None:
        raw_assoc_text = step.get("association_text")
    if raw_assoc_text is not None:
        initial_association = {
            "by": actor_side,
            "text": _text(raw_assoc_text, min_len=1, max_len=MAX_ASSOCIATION_CHARS, field="text"),
            "at": now_text,
        }
    record = {
        "arrangement_id": arrangement_id,
        "zone_or_carrier_id": target_id,
        "member_ids": member_ids,
        "pattern": pattern,
        "created_by": actor_side,
        "created_at": now_text,
        "subject_association": initial_association,
        "broken_at": None,
        "invalidated_reason": None,
        "invalidated_by": None,
    }
    existing = state.setdefault("arrangements", {}).get(arrangement_id)
    if initial_association is None and isinstance(existing, Mapping) and isinstance(existing.get("subject_association"), Mapping):
        record["subject_association"] = copy.deepcopy(dict(existing["subject_association"]))
    state["arrangements"][arrangement_id] = record
    return {
        "op": "ARRANGE_OBJECTS",
        "status": "applied",
        "arrangement_id": arrangement_id,
        "zone_or_carrier_id": target_id,
        "member_ids": member_ids,
        "pattern": pattern,
    }


def _apply_note_association(
    state: dict[str, Any],
    root: Path | str,
    step: Mapping[str, Any],
    *,
    now_text: str,
    actor_side: str = "subject",
) -> dict[str, Any]:
    """Store one attributed personal association.  Physics is never touched."""

    target_id = _optional_text(step.get("target_id"), max_len=64, field="target_id")
    if target_id is None:
        raise V08MatterError("INVALID_FIELDS", "target_id is required")
    raw_text = step.get("text")
    if raw_text is None:
        raw_text = step.get("association_text")
    text = _text(raw_text, min_len=1, max_len=MAX_ASSOCIATION_CHARS, field="text")
    # Ch.16 §3 #14: a bookmark is a position, not a claim of understanding.
    reading_mark = _reading_mark_from_step(step, now_text=now_text)
    association = {"by": actor_side, "text": text, "at": now_text}

    arrangements = state.get("arrangements")
    if isinstance(arrangements, dict) and target_id in arrangements and _object(state, target_id) is None:
        record = arrangements[target_id]
        if not isinstance(record, dict):
            raise V08MatterError("OBJECT_NOT_FOUND", f"unknown target: {target_id}")
        record["subject_association"] = association
        if reading_mark is not None:
            record["reading_mark"] = reading_mark
        return {
            "op": "NOTE_ASSOCIATION",
            "status": "applied",
            "target_id": target_id,
            "target_type": "arrangement",
            "subject_association": copy.deepcopy(association),
            "reading_mark": copy.deepcopy(reading_mark),
        }

    obj = _ensure_object(state, root, target_id, actor_side="subject", now_text=now_text)
    object_id = str(obj["object_id"])
    live = state["matter_objects"].get(object_id)
    if not isinstance(live, dict) or not _is_active(live):
        raise V08MatterError("OBJECT_NOT_FOUND", f"unknown target: {target_id}")
    live["subject_association"] = association
    if reading_mark is not None:
        # ``understood`` is firmly False: flipping back two pages is not proof
        # that the chapter landed, and nothing here may upgrade comprehension.
        live["reading_mark"] = reading_mark
    return {
        "op": "NOTE_ASSOCIATION",
        "status": "applied",
        "target_id": object_id,
        "target_type": "object",
        "subject_association": copy.deepcopy(association),
        "reading_mark": copy.deepcopy(live.get("reading_mark")),
    }


def _apply_introduce_item(
    state: dict[str, Any],
    root: Path | str,
    step: Mapping[str, Any],
    *,
    now_text: str,
    now_dt: datetime,
    default_visibility: Optional[str],
) -> dict[str, Any]:
    label = _text(step.get("label_cn"), min_len=1, max_len=60, field="label_cn")
    item_kind = _choice(step.get("item_kind"), ITEM_KINDS, field="item_kind")
    target_id = _validate_target_exists(state, step.get("target_parent_id"), root=root)
    target_zone = _zone(state, target_id)

    visibility = default_visibility or "shared"
    if step.get("visibility") is not None:
        visibility = _choice(step.get("visibility"), VISIBILITIES, field="visibility")
    if target_zone is not None and _is_private_zone(target_zone):
        visibility = "private"
    elif _is_private_object(state, _object(state, target_id) or {}):
        visibility = "private"

    capacity = _int_field(step.get("capacity_slots"), field="capacity_slots", default=0, minimum=0, maximum=12)
    paper_like = _strict_bool(step.get("paper_like"), field="paper_like") if step.get("paper_like") is not None else False
    raw_inscription = step.get("inscribed_text_cn")
    inscription = _optional_text(raw_inscription, max_len=120, field="inscribed_text_cn")
    if raw_inscription is not None and inscription is None:
        raise V08MatterError("INVALID_FIELDS", "inscribed_text_cn must not be blank")
    if inscription is not None and not (paper_like or item_kind in ("paper", "keepsake")):
        raise V08MatterError(
            "INVALID_FIELDS",
            "inscribed_text_cn is only allowed on paper or keepsake items",
        )
    shelf_life = _shelf_life(step.get("shelf_life_hours"))
    portions = step.get("portions")
    portions_total = None
    portions_left = None
    if portions is not None:
        portions_total = _int_field(portions, field="portions", default=_DEFAULT_PORTIONS, minimum=1, maximum=99)
        portions_left = portions_total
    material_units = _int_field(
        step.get("material_units"), field="material_units", default=1, minimum=1, maximum=24
    )
    assembly_role = _choice(
        step.get("assembly_role"), ASSEMBLY_ROLES, field="assembly_role", default="none"
    )
    fit_size_class, accepts_insert_size_classes = _declared_size_fields(step)
    measure_kinds = _declared_measure_fields(step)

    object_id = _optional_text(step.get("object_id"), max_len=64, field="object_id")
    if object_id is None:
        object_id = _new_object_id("intro", label, item_kind, now_text, state.get("revision"), len(state.get("matter_objects") or {}))
    if _object(state, object_id) is not None:
        raise V08MatterError("INVALID_FIELDS", f"object already exists: {object_id}")

    obj = _object_row(
        object_id,
        label,
        item_kind=item_kind,
        parent_id=target_id,
        capacity_slots=capacity,
        paper_like=paper_like,
        visibility=visibility,
        material_units=material_units,
        assembly_role=assembly_role,
        fit_size_class=fit_size_class,
        accepts_insert_size_classes=accepts_insert_size_classes,
        measure_kinds=measure_kinds,
    )
    obj["inscribed_text_cn"] = inscription
    if inscription is not None:
        # She is the one introducing this written paper, so its words are hers
        # already; this is authorship, not a partner slip she has yet to read.
        _digest = _inscription_digest(inscription)
        obj["subject_note_read_at"] = now_text
        obj["subject_note_read_digest"] = _digest
        obj["subject_note_looked_at"] = now_text
        obj["subject_note_looked_digest"] = _digest
    obj["thermal"] = _choice(step.get("thermal"), THERMAL_STATES, field="thermal", default="room")
    obj["cook_state"] = _choice(step.get("cook_state"), COOK_STATES, field="cook_state", default="none")
    if step.get("moisture") is not None:
        obj["moisture"] = _choice(step.get("moisture"), MOISTURE_STATES, field="moisture")
    if step.get("cleanliness") is not None:
        obj["cleanliness"] = _choice(step.get("cleanliness"), CLEANLINESS_STATES, field="cleanliness")
    if step.get("open_state") is not None:
        obj["open_state"] = _choice(step.get("open_state"), _OPEN_STATES, field="open_state")
    if step.get("requires_cooking") is not None:
        obj["requires_cooking"] = _strict_bool(step.get("requires_cooking"), field="requires_cooking")
    if step.get("plate_lid_covered") is not None:
        obj["plate_lid_covered"] = _strict_bool(
            step.get("plate_lid_covered"), field="plate_lid_covered"
        )
    if step.get("is_water_ring") is not None:
        obj["is_water_ring"] = _strict_bool(step.get("is_water_ring"), field="is_water_ring")
    if step.get("ring_dry_minutes") is not None:
        raw_rdm = step.get("ring_dry_minutes")
        if isinstance(raw_rdm, bool) or not isinstance(raw_rdm, (int, float)) or float(raw_rdm) <= 0 or float(raw_rdm) > 720:
            raise V08MatterError("INVALID_FIELDS", "ring_dry_minutes must be a positive number <= 720")
        obj["ring_dry_minutes"] = float(raw_rdm)
    if _is_tabletop_water_ring(state, obj):
        obj["ring_dry_center_ratio"] = 0.0 if str(obj.get("moisture") or "dry") in ("wet", "damp") else 1.0
    obj["portions_total"] = portions_total
    obj["portions_left"] = portions_left
    if step.get("use_profile") is not None:
        try:
            normalized_up = _general_use.normalize_use_profile(step.get("use_profile"))
        except _general_use.GeneralUseValidationError as exc:
            raise V08MatterError(exc.reason_code, exc.message) from exc
        obj["use_profile"] = normalized_up
        obj["use_state"] = _general_use.initial_use_state(normalized_up)
        if obj["portions_left"] is None and any(
            c.get("kind") == "consume" for c in normalized_up.get("capabilities") or ()
        ):
            obj["portions_total"] = 1
            obj["portions_left"] = 1
    obj["placed_at"] = now_text
    obj["last_thermal_at"] = now_text
    obj["last_moisture_at"] = now_text
    obj["state_clock_iso"] = now_text
    if shelf_life is not None:
        obj["shelf_life_hours"] = shelf_life
        obj["freshness"] = "fresh"
        obj["freshness_anchor_at"] = now_text
        obj["freshness_settled_at"] = now_text
        obj["effective_exposure_hours"] = 0.0
    elif item_kind in ("ingredient", "prepared_food", "drink"):
        obj["freshness"] = "fresh" if item_kind != "drink" else "non_perishable"
    else:
        obj["freshness"] = "non_perishable"

    if step.get("placement_relation") is not None:
        relation = _choice(step.get("placement_relation"), PLACEMENT_RELATIONS, field="placement_relation")
    else:
        relation = _default_placement_relation(state, target_id)
    anchor_page: Optional[int] = None
    if step.get("anchor_page") is not None:
        if relation != "tucked_in":
            raise V08MatterError("INVALID_FIELDS", "anchor_page is only meaningful for tucked_in")
        anchor_page = _int_field(step["anchor_page"], field="anchor_page", minimum=1, maximum=2000)
    posture = (
        _choice(step.get("posture_tag"), POSTURE_TAGS, field="posture_tag")
        if step.get("posture_tag") is not None
        else ""
    )
    _validate_placement(state, obj, target_id, carrier_relation=relation)
    _validate_carrier_relation(state, target_id, relation, anchor_page)
    obj["placement_relation"] = relation
    obj["posture_tag"] = posture
    obj["anchor_page"] = anchor_page
    scalding = _scalding_minutes(step)
    if scalding > 0:
        if item_kind not in ("drink", "prepared_food", "ingredient"):
            raise V08MatterError(
                "INVALID_FIELDS", "scalding_minutes only applies to food or drink"
            )
        _mark_scalding(obj, scalding, now_dt)
    state["matter_objects"][object_id] = obj
    fridge_collision = _detect_and_record_fridge_duplicate_collision(
        state, obj, target_id, now_text=now_text
    )
    step_out: dict[str, Any] = {
        "op": "INTRODUCE_ITEM",
        "status": "applied",
        "object_id": object_id,
        "label_cn": label,
        "target_parent_id": target_id,
        "scalding_until_iso": obj.get("scalding_until_iso"),
        "scalding_wait_minutes": int(obj.get("scalding_wait_minutes") or 0),
    }
    if fridge_collision is not None:
        step_out["fridge_duplicate_collision"] = copy.deepcopy(fridge_collision)
    if "plate_lid_covered" in obj:
        step_out["plate_lid_covered"] = bool(obj["plate_lid_covered"])
    if "ring_dry_center_ratio" in obj:
        step_out["ring_dry_center_ratio"] = obj["ring_dry_center_ratio"]
    return step_out


def _corner_place_label(
    state: Mapping[str, Any], root: Path | str, zone_id: str
) -> Optional[str]:
    """The human name of a real place a nickname may attach to, or ``None``.

    A nickname is vocabulary, not physics: this never materialises a zone.  It
    accepts a live matter zone, a discovered custom-world zone, or one of the
    bounded shipped ambient places (a windowsill, the porch eaves).
    """

    zone = _zone(state, zone_id)
    if zone is not None:
        return str(zone.get("label_cn") or zone_id)
    zones, _ = _discover_custom_world(root)
    for zone_row in zones:
        if str(zone_row.get("zone_id") or "") == zone_id:
            return str(zone_row.get("label_cn") or zone_id)
    return KNOWN_CORNER_PLACES.get(zone_id)


def _apply_name_personal_corner(
    state: dict[str, Any],
    root: Path | str,
    step: Mapping[str, Any],
    *,
    now_text: str,
) -> dict[str, Any]:
    """Name (or clear) the subject's own corner vocabulary for one real place."""

    zone_id = _optional_text(step.get("zone_id"), max_len=64, field="zone_id")
    if zone_id is None:
        raise V08MatterError("INVALID_FIELDS", "zone_id is required")
    place_label = _corner_place_label(state, root, zone_id)
    if place_label is None:
        raise V08MatterError("INVALID_TARGET", f"unknown corner: {zone_id}")

    nicknames = state.get("zone_nicknames")
    if not isinstance(nicknames, dict):
        nicknames = {}
        state["zone_nicknames"] = nicknames

    clear = (
        _strict_bool(step.get("clear"), field="clear")
        if step.get("clear") is not None
        else False
    )
    if clear:
        existed = nicknames.pop(zone_id, None) is not None
        return {
            "op": "NAME_PERSONAL_CORNER",
            "status": "applied",
            "zone_id": zone_id,
            "zone_label_cn": place_label,
            "cleared": True,
            "had_nickname": existed,
        }

    nickname = _text(
        step.get("nickname_cn"), min_len=1, max_len=MAX_NICKNAME_CHARS, field="nickname_cn"
    )
    shared = (
        _strict_bool(step.get("shared_with_partner"), field="shared_with_partner")
        if step.get("shared_with_partner") is not None
        else False
    )
    previous = nicknames.get(zone_id)
    nicknames[zone_id] = {
        "zone_id": zone_id,
        "nickname_cn": nickname,
        "shared_with_partner": shared,
        "named_by": "subject",
        "created_at": (
            str(previous.get("created_at"))
            if isinstance(previous, Mapping) and previous.get("created_at")
            else now_text
        ),
        "updated_at": now_text,
    }
    return {
        "op": "NAME_PERSONAL_CORNER",
        "status": "applied",
        "zone_id": zone_id,
        "zone_label_cn": place_label,
        "nickname_cn": nickname,
        "shared_with_partner": shared,
        "cleared": False,
    }


def _apply_pack_for_outing(
    state: dict[str, Any],
    root: Path | str,
    step: Mapping[str, Any],
    *,
    now_text: str,
    actor_side: str = "subject",
) -> dict[str, Any]:
    """Pack reachable items into a portable carrier; partial reality is kept.

    One unreachable, missing or over-capacity item never rolls back the items
    that already went in.  A subject reach-miss is recorded in her belief only;
    the real spot a partner hid something is never named in the receipt.
    """

    carrier_id = _optional_text(step.get("carrier_id"), max_len=64, field="carrier_id") or "canvas_bag"
    raw_zone = _optional_text(step.get("zone_id"), max_len=64, field="zone_id")

    raw_items = step.get("item_ids")
    if not isinstance(raw_items, (list, tuple)) or not raw_items:
        raise V08MatterError("INVALID_FIELDS", "item_ids must be a non-empty list of object ids")
    item_ids: list[str] = []
    for raw in raw_items:
        item_id = str(raw or "").strip()
        if not item_id:
            raise V08MatterError("INVALID_FIELDS", "item_ids must not contain blanks")
        if item_id not in item_ids:
            item_ids.append(item_id)
    if carrier_id in item_ids:
        raise V08MatterError("INVALID_CONTAINMENT", "a carrier cannot be packed into itself")

    auto_create = True
    if step.get("auto_create_carrier") is not None:
        auto_create = _strict_bool(step.get("auto_create_carrier"), field="auto_create_carrier")

    expected_zones: dict[str, str] = {}
    raw_expected = step.get("expected_item_zones")
    if raw_expected is not None:
        if not isinstance(raw_expected, Mapping):
            raise V08MatterError("INVALID_FIELDS", "expected_item_zones must be an object")
        for key, value in raw_expected.items():
            if not isinstance(key, str) or not key.strip():
                raise V08MatterError("INVALID_FIELDS", "expected_item_zones keys must be object ids")
            expected_zones[key.strip()] = str(value or "").strip()

    carrier = _object(state, carrier_id)
    carrier_created = False
    if carrier is None:
        if not auto_create:
            raise V08MatterError("OBJECT_NOT_FOUND", f"unknown carrier: {carrier_id}")
        preset = OUTING_CARRIER_DEFAULTS.get(carrier_id)
        if preset is None or actor_side != "subject":
            raise V08MatterError("OBJECT_NOT_FOUND", f"unknown carrier: {carrier_id}")
        zone_id = _ensure_carrier_zone(state, raw_zone or preset.get("zone_id") or "entry_door")
        if zone_id == carrier_id:
            zone_id = _ensure_carrier_zone(state, "entry_door")
        row = _carrier_object_row(carrier_id, preset, parent_id=zone_id)
        state.setdefault("matter_objects", {})[carrier_id] = row
        _anchor_object_clocks_if_needed(state, row, now_text=now_text)
        carrier = dict(row)
        carrier_created = True
    else:
        if actor_side == "partner" and _is_private_object(state, carrier):
            raise V08MatterError("OBJECT_NOT_FOUND", "no such carrier is visible")
        if bool(carrier.get("sealed")) and not bool(carrier.get("unsealed_for_subject")):
            raise V08MatterError("INVALID_CONTAINMENT", "先把这只容器打开再往里装")
        if not _object_is_portable_carrier(carrier):
            raise V08MatterError(
                "INVALID_CONTAINMENT",
                "这件东西不能随身带走，换一个能拎的容器",
            )

    capacity = _target_capacity(state, carrier_id)
    if capacity is None:
        capacity = 0

    objects_map = state.get("matter_objects") or {}
    unpacked: list[dict[str, Any]] = []
    packed: list[str] = []

    for item_id in item_ids:
        live = state.get("matter_objects", {}).get(item_id)
        if not isinstance(live, dict) or not _is_active(live):
            unpacked.append({
                "object_id": item_id,
                "reason_code": "OBJECT_NOT_FOUND",
                "reason_cn": "这件东西现在拿不到，没装进去",
            })
            continue
        if item_id in _ancestor_object_ids(objects_map, carrier_id):
            unpacked.append({
                "object_id": item_id,
                "reason_code": "INVALID_CONTAINMENT",
                "reason_cn": "装不进去，会绕成一层套一层",
            })
            continue

        believed = live.get("subject_last_seen_parent")
        if actor_side == "subject":
            if bool(live.get("not_at_believed_spot")) or str(believed) == SUBJECT_MISSING_SPOT:
                unpacked.append({
                    "object_id": item_id,
                    "reason_code": "OBJECT_NOT_AT_EXPECTED_SPOT",
                    "reason_cn": "不在原来以为的位置，伸手没摸到",
                })
                continue
            if bool(live.get("impression_stale")) and believed:
                _record_subject_reach_miss(state, item_id, believed)
                unpacked.append({
                    "object_id": item_id,
                    "reason_code": "OBJECT_NOT_AT_EXPECTED_SPOT",
                    "reason_cn": "不在原来以为的位置，伸手没摸到",
                })
                continue
            if _object_is_hidden_from_subject(objects_map, item_id):
                if believed:
                    _record_subject_reach_miss(state, item_id, believed)
                unpacked.append({
                    "object_id": item_id,
                    "reason_code": "OBJECT_NOT_AT_EXPECTED_SPOT",
                    "reason_cn": "隔着一层还没打开，摸不到",
                })
                continue
            expected_zone = expected_zones.get(item_id)
            if expected_zone:
                probe = dict(live)
                probe["parent_id"] = believed or live.get("parent_id")
                believed_zone = _zone_id_for(state, probe)
                if believed_zone and believed_zone != expected_zone:
                    _record_subject_reach_miss(state, item_id, believed)
                    unpacked.append({
                        "object_id": item_id,
                        "reason_code": "OBJECT_NOT_AT_EXPECTED_SPOT",
                        "reason_cn": "不在说好的位置，伸手没摸到",
                    })
                    continue
        else:
            expected_zone = expected_zones.get(item_id)
            if expected_zone and _zone_id_for(state, live) != expected_zone:
                unpacked.append({
                    "object_id": item_id,
                    "reason_code": "INVALID_TARGET",
                    "reason_cn": "不在约定的位置，没有装进去",
                })
                continue

        if str(live.get("parent_id") or "") != carrier_id:
            try:
                _validate_capacity(state, carrier_id, moving_id=item_id)
            except V08MatterError as error:
                unpacked.append({
                    "object_id": item_id,
                    "reason_code": error.reason_code,
                    "reason_cn": "包里已经装满了，这件先留在外面",
                })
                continue

        old_parent = str(live.get("parent_id") or "")
        old_ambient = _ambient_for(state, live)
        live["parent_id"] = carrier_id
        live["held_by"] = None
        if old_parent != carrier_id or live.get("placed_at") is None:
            live["placed_at"] = now_text
        # Extrinsic carrier-bound postures (drape/tuck/lean) do not survive the
        # pack; intrinsic traces (folded / neat) are kept.
        _clear_carrier_binding(live, relation="inside")
        if actor_side == "subject":
            _refresh_subject_belief(live)
        else:
            if live.get("subject_last_seen_parent") and not live.get("impression_stale"):
                live["subject_last_seen_snapshot"] = _capture_subject_snapshot(live)
            live["impression_stale"] = True
        if old_parent and old_parent != carrier_id:
            _break_arrangements_for_member(
                state, item_id, now_text=now_text, reason="MEMBER_MOVED", actor_side=actor_side
            )
        _anchor_object_clocks_if_needed(state, live, now_text=now_text, old_ambient=old_ambient)
        packed.append(item_id)

    if packed:
        carrier_live = state.get("matter_objects", {}).get(carrier_id)
        if isinstance(carrier_live, dict):
            _note_familiar_contact(state, carrier_live, zone_id=_zone_id_for(state, carrier_live))

    if not unpacked:
        status = "packed"
    elif packed:
        status = "partially_packed"
    else:
        status = "nothing_packed"

    location = _derive_effective_location_readonly(
        carrier_id,
        state.get("matter_objects") or {},
        zones_by_id=state.get("zones") or {},
        perspective=actor_side,
        journey_doc=_read_neighborhood_journey_zero_write(root),
    )
    return {
        "op": "PACK_FOR_OUTING",
        "status": status,
        "carrier_id": carrier_id,
        "carrier_created": carrier_created,
        "packed_item_ids": packed,
        "unpacked_items": unpacked,
        "carrier_effective_zone_id": location["effective_zone_id"],
        "carrier_effective_place_id": location["effective_place_id"],
        "carrier_chain": location["carrier_chain"],
        "carried_on_journey": location["carried_on_journey"],
    }


def _transform_is_heated(state: Mapping[str, Any], medium_id: Optional[str], target_vessel_id: Optional[str]) -> bool:
    if medium_id:
        medium_zone = _zone(state, medium_id)
        if medium_zone is not None and medium_zone.get("ambient_zone") == "heating":
            return True
        medium_obj = _object(state, medium_id)
        if medium_obj is not None and _ambient_for(state, medium_obj) == "heating":
            return True
    if target_vessel_id:
        vessel = _object(state, target_vessel_id)
        if vessel is not None and _ambient_for(state, vessel) == "heating":
            return True
    return False


def _apply_transform_create(
    state: dict[str, Any],
    root: Path | str,
    step: Mapping[str, Any],
    *,
    now_text: str,
    now_dt: datetime,
) -> dict[str, Any]:
    raw_sources = step.get("source_object_ids")
    if not isinstance(raw_sources, Sequence) or isinstance(raw_sources, (str, bytes)):
        raise V08MatterError("INVALID_FIELDS", "source_object_ids must be a list")
    if not (1 <= len(raw_sources) <= 4):
        raise V08MatterError("INVALID_FIELDS", "source_object_ids must have 1..4 entries")

    output_label = _text(step.get("output_label_cn"), min_len=1, max_len=60, field="output_label_cn")
    output_kind = _choice(
        step.get("output_kind"), ("prepared_food", "drink", "everyday"),
        field="output_kind", default="prepared_food",
    )
    output_portions = _int_field(
        step.get("output_portions"), field="output_portions",
        default=_DEFAULT_OUTPUT_PORTIONS, minimum=1, maximum=12,
    )
    # Validate the optional scalding cooldown before consuming any source so a
    # malformed request can never leave half-mutated state behind.
    scalding = _scalding_minutes(step)
    if scalding > 0 and output_kind not in ("drink", "prepared_food"):
        raise V08MatterError(
            "INVALID_FIELDS", "scalding_minutes only applies to food or drink"
        )
    target_vessel_id = _optional_text(step.get("target_vessel_id"), max_len=64, field="target_vessel_id")
    medium_id = _optional_text(step.get("medium_object_id"), max_len=64, field="medium_object_id")
    if medium_id:
        # A custom stove is a discovered zone until this first real use.
        _materialize_custom_zone(state, root, medium_id)

    # Resolve every source first: a missing ingredient is a hard refusal, never
    # an invented object.
    sources: list[dict[str, Any]] = []
    for raw in raw_sources:
        sources.append(_ensure_object(state, root, raw, actor_side="subject", now_text=now_text))
    for source in sources:
        # A source taken away (consumed / discarded) or with nothing left is a
        # hard refusal: the act never quietly reaches for a different ingredient.
        if not _is_active(source):
            raise V08MatterError(
                "OBJECT_NOT_FOUND", f"a source is no longer here: {_public_label(source)}"
            )
        portions_left = source.get("portions_left")
        if isinstance(portions_left, int) and portions_left <= 0:
            raise V08MatterError(
                "INSUFFICIENT_PORTIONS", f"a source has no portion left: {_public_label(source)}"
            )
        if str(source.get("freshness") or "") == "spoiled":
            raise V08MatterError("ITEM_SPOILED", f"a source has spoiled: {_public_label(source)}")

    # A court vessel must be clean and empty.
    if target_vessel_id:
        vessel = _ensure_object(state, root, target_vessel_id, actor_side="subject", now_text=now_text)
        if str(vessel.get("item_kind")) != "vessel" and int(vessel.get("capacity_slots") or 0) <= 0:
            raise V08MatterError("INVALID_TARGET", "target_vessel_id is not a vessel")
        if str(vessel.get("cleanliness") or "clean") != "clean":
            raise V08MatterError("VESSEL_OCCUPIED_OR_SOILED", "the vessel is not clean")
        if _children_of(state, vessel.get("object_id")):
            raise V08MatterError("VESSEL_OCCUPIED_OR_SOILED", "the vessel already holds something")

    heated = _transform_is_heated(state, medium_id, target_vessel_id)
    shelf_life = _shelf_life(step.get("shelf_life_hours"))
    if heated and shelf_life is None and output_kind != "everyday":
        shelf_life = _DEFAULT_COOKED_SHELF_LIFE_HOURS

    # Consume one portion of every source.
    consumed_sources: list[str] = []
    for source in sources:
        source_id = str(source.get("object_id"))
        live = state["matter_objects"].get(source_id)
        if not isinstance(live, dict):
            raise V08MatterError("OBJECT_NOT_FOUND", f"unknown object: {source_id}")
        _note_familiar_contact(state, live, zone_id=_zone_id_for(state, live))
        portions_left = live.get("portions_left")
        if not isinstance(portions_left, int):
            portions_left = 1
        portions_left -= 1
        if portions_left <= 0:
            live["portions_left"] = 0
            live["consumed"] = True
            live["parent_id"] = None
            consumed_sources.append(source_id)
        else:
            live["portions_left"] = portions_left

    # Where the product lands.
    output_parent_id = target_vessel_id
    if output_parent_id is None:
        for source in sources:
            parent_id = source.get("parent_id")
            if _zone(state, parent_id) is not None:
                output_parent_id = str(parent_id)
                break
    if output_parent_id is None and medium_id:
        medium_zone = _zone(state, medium_id)
        if medium_zone is not None:
            output_parent_id = medium_id
        else:
            medium_obj = _object(state, medium_id)
            if medium_obj is not None:
                parent_id = medium_obj.get("parent_id")
                if _zone(state, parent_id) is not None:
                    output_parent_id = str(parent_id)
    if output_parent_id is None:
        output_parent_id = "kitchen_counter"

    output_id = _new_object_id("made", output_label, now_text, state.get("revision"), output_parent_id)
    output = _object_row(
        output_id,
        output_label,
        item_kind=output_kind if output_kind in ITEM_KINDS else "prepared_food",
        parent_id=output_parent_id,
        capacity_slots=0,
    )
    output["portions_total"] = output_portions
    output["portions_left"] = output_portions
    output["placed_at"] = now_text
    output["last_thermal_at"] = now_text
    output["last_moisture_at"] = now_text
    output["state_clock_iso"] = now_text
    if heated and output_kind != "everyday":
        output["cook_state"] = "cooked"
        output["thermal"] = "hot"
        output["freshness"] = "fresh"
    else:
        raw_source = any(str(source.get("cook_state")) == "raw" for source in sources)
        output["cook_state"] = "raw" if raw_source and output_kind != "everyday" else "none"
        output["thermal"] = "room"
        output["freshness"] = "fresh" if output_kind != "everyday" else "non_perishable"
    if shelf_life is not None:
        output["shelf_life_hours"] = shelf_life
        output["freshness_anchor_at"] = now_text
        output["freshness_settled_at"] = now_text
        output["effective_exposure_hours"] = 0.0
    if _zone(state, output_parent_id) is not None and _is_private_zone(_zone(state, output_parent_id) or {}):
        output["visibility"] = "private"
    if step.get("plate_lid_covered") is not None:
        output["plate_lid_covered"] = _strict_bool(
            step.get("plate_lid_covered"), field="plate_lid_covered"
        )
    _mark_scalding(output, scalding, now_dt)
    # The finished product keeps its real origin; "tasted"/"eaten" is never
    # inferred here -- only the source identities are recorded.
    output["made_from_object_ids"] = [str(source.get("object_id")) for source in sources]

    _validate_capacity(state, output_parent_id)
    output["placement_relation"] = _default_placement_relation(state, output_parent_id)
    state["matter_objects"][output_id] = output
    _note_familiar_contact(state, output, zone_id=_zone_id_for(state, output))
    return {
        "op": "TRANSFORM_CREATE",
        "status": "applied",
        "source_object_ids": [str(source.get("object_id")) for source in sources],
        "consumed_source_ids": consumed_sources,
        "output_object_id": output_id,
        "output_label_cn": output_label,
        "output_kind": output["item_kind"],
        "cook_state": output["cook_state"],
        "thermal": output["thermal"],
        "freshness": output["freshness"],
        "portions_left": output["portions_left"],
        "parent_id": output_parent_id,
        "heated": heated,
        "scalding_until_iso": output.get("scalding_until_iso"),
        "scalding_wait_minutes": int(output.get("scalding_wait_minutes") or 0),
    }


def _content_report(
    state: Mapping[str, Any],
    container_id: Any,
    *,
    objects: Optional[Mapping[str, Any]] = None,
) -> dict[str, Any]:
    """What really sits inside one container, judged by declared facts only.

    ``objects`` lets a caller pass an already-authorized (private-filtered) view
    so a partner-facing cue can never name matter it must not see.
    """

    if isinstance(objects, Mapping):
        rows: Mapping[str, Any] = objects
    else:
        live = state.get("matter_objects")
        rows = live if isinstance(live, Mapping) else {}
    return _general_use.container_content_report(rows, str(container_id or ""))


def _content_use_block(state: Mapping[str, Any], obj: Mapping[str, Any]) -> Optional[dict[str, Any]]:
    """Generic occupancy judgement for one vessel/edible row (never by name)."""

    objects = state.get("matter_objects")
    if not isinstance(objects, Mapping):
        objects = {}
    return _general_use.content_use_block(objects, obj)


def _content_takeout_steps(
    state: Mapping[str, Any],
    vessel: Mapping[str, Any],
    content_ids: Sequence[str],
    *,
    root: Optional[Path | str] = None,
) -> Optional[list[dict[str, Any]]]:
    """Real steps that take content out of a container onto a surface with room.

    Returns ``None`` when no real surface can honestly receive it -- offering a
    wash that would silently drop things is exactly what must not happen.
    """

    ids = [str(cid) for cid in content_ids if str(cid)]
    if not ids:
        return []
    # Taking things out means laying them down right here; while she is away
    # that is not a real option, so no cue is offered instead of a bogus move.
    if root is not None:
        presence = _subject_presence_zero_write(root)
        if presence["known"] and (
            presence["in_transit"] or presence.get("place_id") != "home"
        ):
            return None
    candidates: list[str] = []
    here = _zone_id_for(state, dict(vessel))
    if here:
        candidates.append(here)
    for zone_id in ("home_staging_corner", "dining_table", "kitchen_counter", "home_desk"):
        if zone_id not in candidates:
            candidates.append(zone_id)
    for zone_id in candidates:
        zone = _zone(state, zone_id)
        if zone is None:
            continue
        free = int(zone.get("capacity_slots") or 0) - len(_children_of(state, zone_id))
        if free >= len(ids):
            return [
                {"op": "PLACE_OR_MOVE", "object_id": cid, "target_parent_id": zone_id}
                for cid in ids
            ]
    return None


def _occupied_vessel_candidate(
    state: Mapping[str, Any],
    objects: Mapping[str, Any],
    *,
    root: Optional[Path | str] = None,
) -> Optional[dict[str, Any]]:
    """One honest cue when a container's own use is really impeded by content.

    Only fires when something she could otherwise take in is still inside
    (declared edible content) and incompatible solids are in the way.  A cup
    merely being used as a pen holder while nothing is blocked stays quiet --
    that arrangement is hers, not a chore.
    """

    for vessel_id in sorted(objects):
        vessel = objects.get(vessel_id)
        if not isinstance(vessel, Mapping) or str(vessel.get("item_kind") or "") != "vessel":
            continue
        report = _content_report(state, vessel_id, objects=objects)
        if not report["blocked"] or not report["edible_ids"]:
            continue
        steps = _content_takeout_steps(state, vessel, report["incompatible_ids"], root=root)
        if not steps or len(steps) > 3:
            continue
        labels = "、".join(report["incompatible_labels"][:3])
        vessel_label = str(vessel.get("label_cn") or "容器")
        inside = "、".join(report["edible_labels"][:2])
        return {
            "target_ref": f"v08_matter:free_vessel:{vessel_id}",
            "title_hint": f"「{vessel_label}」里还插着{labels}，先把它们拿出来就能喝到里面的{inside}"[:120],
            "availability_basis": "MATTER_VESSEL_CONTENT_OCCUPIED",
            "open_act_payload": {
                "intent_cn": f"把{labels}从{vessel_label}里拿出来，先搁在旁边"[:120],
                "steps": steps,
            },
        }
    return None


def _resolve_edible(state: Mapping[str, Any], obj: Mapping[str, Any]) -> tuple[dict[str, Any], Optional[dict[str, Any]]]:
    """Return (edible object, host vessel or None).

    A vessel is never itself eaten: it delegates to an edible child.  An empty
    vessel, or one holding tools/paper, is a refusal.  Real occupancy comes
    first: incompatible solids inside a drinking vessel (or around the drink
    itself) key the refusal even when an edible child exists.
    """

    block = _content_use_block(state, obj)
    if block is not None:
        labels = "、".join(block.get("blocking_labels") or []) or "别的小物"
        raise V08MatterError(
            "VESSEL_OCCUPIED_OR_SOILED",
            f"这里面还占着「{labels}」，得先把它们拿出来才能喝",
        )

    if str(obj.get("item_kind")) == "vessel":
        children = [_object(state, cid) for cid in _children_of(state, obj.get("object_id"))]
        edible = [
            child for child in children
            if child is not None and str(child.get("item_kind")) in ("prepared_food", "drink", "ingredient")
        ]
        if not edible:
            raise V08MatterError(
                "VESSEL_OCCUPIED_OR_SOILED",
                "the vessel holds nothing edible (or holds something else)",
            )
        child = edible[0]
        return child, obj
    return obj, None


def _somatic_comfort_module() -> Optional[Any]:
    try:
        from components.phone import somatic_comfort_view as _sc
        return _sc
    except Exception:
        try:
            import somatic_comfort_view as _sc  # type: ignore[no-redef]
            return _sc
        except Exception:
            return None


def _flush_pending_body_reliefs_locked(
    state: dict[str, Any],
    root: Path | str,
    *,
    now_text: str,
) -> dict[str, Any]:
    """Idempotently flush queued consume reliefs to the Body owner.

    Leaves entries queued on transient failures so a retry or a new process can
    recover without double-deducting portions or double-relieving Body needs.
    """
    pending = state.get("pending_body_reliefs")
    if not isinstance(pending, list) or not pending:
        return {"status": "none", "flushed": [], "remaining": 0, "errors": []}

    sc_mod = _somatic_comfort_module()
    if sc_mod is None:
        return {
            "status": "pending_retry",
            "flushed": [],
            "remaining": len(pending),
            "errors": [{"reason_code": "BODY_OWNER_UNAVAILABLE"}],
        }

    snap = sc_mod.read_lived_needs_snapshot(root)
    snap_status = str(snap.get("status") or "unconfigured")
    if snap_status == "unconfigured":
        state["pending_body_reliefs"] = []
        return {"status": "not_enabled", "flushed": [], "remaining": 0, "errors": []}
    if snap_status == "corrupt":
        return {
            "status": "pending_retry",
            "flushed": [],
            "remaining": len(pending),
            "errors": [{"reason_code": "LIVED_NEEDS_CORRUPT"}],
        }

    kept: list[dict[str, Any]] = []
    flushed: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    for raw_entry in pending:
        if not isinstance(raw_entry, Mapping):
            continue
        entry = dict(raw_entry)
        rid = str(entry.get("receipt_id") or "").strip()
        if not rid:
            continue
        try:
            res = sc_mod.apply_lived_needs_relief(
                root,
                hunger_relief=float(entry.get("hunger_relief") or 0.0),
                thirst_relief=float(entry.get("thirst_relief") or 0.0),
                toilet_relief=float(entry.get("toilet_relief") or 0.0),
                receipt_id=rid,
                now_iso=str(entry.get("occurred_at") or now_text),
                auto_initialize=False,
            )
        except Exception as exc:  # noqa: BLE001 - keep queued for retry
            kept.append(entry)
            errors.append({"receipt_id": rid, "error": str(exc)[:120]})
            continue

        if isinstance(res, Mapping) and (bool(res.get("applied")) or bool(res.get("replayed"))):
            flushed.append({
                "receipt_id": rid,
                "replayed": bool(res.get("replayed")),
                "after_levels": copy.deepcopy(res.get("after_levels")),
                "after_bands": copy.deepcopy(res.get("after_bands")),
            })
        elif isinstance(res, Mapping) and str(res.get("reason_code") or "") == "LIVED_NEEDS_NOT_ENABLED":
            flushed.append({"receipt_id": rid, "skipped_disabled": True})
        else:
            kept.append(entry)
            errors.append({
                "receipt_id": rid,
                "reason_code": str((res or {}).get("reason_code") or "BODY_SYNC_FAILED"),
            })

    state["pending_body_reliefs"] = kept[-64:]
    if kept:
        return {"status": "pending_retry", "flushed": flushed, "remaining": len(kept), "errors": errors}
    if any(not f.get("skipped_disabled") for f in flushed):
        return {"status": "synced", "flushed": flushed, "remaining": 0, "errors": []}
    return {"status": "not_enabled", "flushed": flushed, "remaining": 0, "errors": []}


def _apply_consume_portion(
    state: dict[str, Any],
    root: Path | str,
    step: Mapping[str, Any],
    *,
    now_text: str,
    now_dt: datetime,
    step_index: int = 0,
    act_seq: int = 0,
    pending_reliefs_out: Optional[list[dict[str, Any]]] = None,
) -> dict[str, Any]:
    obj = _ensure_object(state, root, step.get("object_id"), actor_side="subject", now_text=now_text)
    edible, host = _resolve_edible(state, obj)
    # The lower-level intake primitive must not bypass configured prerequisites.
    for cap in (edible.get("use_profile") or {}).get("capabilities", ()):
        if cap.get("kind") == "consume":
            try:
                _general_use.require_capability_conditions(edible, cap)
            except _general_use.GeneralUseValidationError as exc:
                raise V08MatterError(exc.reason_code, exc.message, status_code=exc.status_code) from exc
    if str(edible.get("item_kind")) not in ("prepared_food", "drink", "ingredient"):
        raise V08MatterError("INVALID_TARGET", "that object is not edible")
    if str(edible.get("freshness") or "") == "spoiled":
        raise V08MatterError("ITEM_SPOILED", "the food has spoiled and must not be eaten")
    if str(edible.get("cook_state") or "none") == "raw" and (
        str(edible.get("item_kind")) == "prepared_food" or bool(edible.get("requires_cooking"))
    ):
        raise V08MatterError("ITEM_RAW_NEEDS_HEAT", "the food is raw and still needs heat")
    # A just-poured drink is really too hot right now; the deadline is part of
    # the object's physics, so a clock advance releases it with no extra state.
    _require_not_scalding(edible, host, now_dt=now_dt)

    portions = _int_field(step.get("portions"), field="portions", default=_DEFAULT_PORTIONS, minimum=1, maximum=12)
    edible_id = str(edible.get("object_id"))
    live = state["matter_objects"].get(edible_id)
    if not isinstance(live, dict):
        raise V08MatterError("OBJECT_NOT_FOUND", f"unknown object: {edible_id}")
    _note_familiar_contact(state, live, zone_id=_zone_id_for(state, live))
    portions_left = live.get("portions_left")
    if not isinstance(portions_left, int):
        portions_left = 1
    if portions_left < portions:
        raise V08MatterError("INSUFFICIENT_PORTIONS", "not enough portions left")
    portions_left -= portions

    need_effects, warmth_effect = _general_use.resolve_consume_need_effects(live, portions=portions)
    body_receipt_id = f"v08_consume:{act_seq}:{edible_id}:{step_index}"[:96]
    receipt: dict[str, Any] = {
        "op": "CONSUME_PORTION",
        "status": "applied",
        "object_id": edible_id,
        "label_cn": edible.get("label_cn"),
        "portions_consumed": portions,
        "portions_left": max(0, portions_left),
        "counted_as_intake": True,
        "body_receipt_id": body_receipt_id,
    }
    if need_effects:
        receipt["need_effects"] = dict(need_effects)
    if warmth_effect:
        receipt["warmth_effect"] = warmth_effect

    if portions_left <= 0:
        live["portions_left"] = 0
        live["consumed"] = True
        live["parent_id"] = None
        if host is not None:
            host_live = state["matter_objects"].get(str(host.get("object_id")))
            if isinstance(host_live, dict):
                host_live["cleanliness"] = "used"
                host_live["state_clock_iso"] = now_text
        receipt["consumed_fully"] = True
        receipt["host_vessel_marked_used"] = bool(host is not None)
    else:
        live["portions_left"] = portions_left
        receipt["consumed_fully"] = False

    if need_effects and pending_reliefs_out is not None:
        pending_reliefs_out.append({
            "receipt_id": body_receipt_id,
            "object_id": edible_id,
            "hunger_relief": float(need_effects.get("hunger") or 0.0),
            "thirst_relief": float(need_effects.get("thirst") or 0.0),
            "toilet_relief": float(need_effects.get("toilet") or 0.0),
            "occurred_at": now_text,
            "step_index": int(step_index),
        })

    hints = _lived_need_relief_hints(root, str(edible.get("item_kind")))
    if need_effects and hints:
        receipt["lived_need_relief_hints"] = dict(need_effects)
    elif hints:
        receipt["lived_need_relief_hints"] = hints
    return receipt


def _tucked_page_markers(state: Mapping[str, Any], book_id: str) -> list[dict[str, Any]]:
    """Every physical page marker really tucked between this carrier's pages.

    A marker is an active, unheld child in ``tucked_in`` posture with a real
    integer ``anchor_page``.  Nothing is inferred from a label or a goods name:
    the row's own tucked posture *is* the physical fact.
    """

    markers: list[dict[str, Any]] = []
    for cid in _children_of(state, book_id):
        child = _object(state, cid)
        if not isinstance(child, Mapping) or child.get("held_by"):
            continue
        if str(child.get("placement_relation") or "") != "tucked_in":
            continue
        page = child.get("anchor_page")
        if isinstance(page, bool) or not isinstance(page, int) or page < 1:
            continue
        markers.append({
            "object_id": cid,
            "anchor_page": int(page),
            "label_cn": child.get("label_cn"),
        })
    return markers


def _page_marker_for_reading(
    markers: Sequence[Mapping[str, Any]], current_page: Optional[int]
) -> Optional[dict[str, Any]]:
    """The marker that belongs to her reading place, chosen deterministically.

    A marker exactly at the breakpoint is "her place"; otherwise the nearest
    one behind it; when she has not read past any marker, the earliest one.
    This only chooses which physical marker to report -- it never flips a page.
    """

    if not markers:
        return None
    page = int(current_page) if isinstance(current_page, int) else None
    if page is not None:
        at_place = [m for m in markers if int(m["anchor_page"]) == page]
        if at_place:
            return dict(sorted(at_place, key=lambda m: str(m["object_id"]))[0])
        behind = [m for m in markers if int(m["anchor_page"]) < page]
        if behind:
            return dict(max(behind, key=lambda m: (int(m["anchor_page"]), str(m["object_id"]))))
    return dict(min(markers, key=lambda m: (int(m["anchor_page"]), str(m["object_id"]))))


def _step_opens_readable_capability(obj: Mapping[str, Any], step: Mapping[str, Any]) -> bool:
    """Whether this step will use a declared readable capability."""

    profile = obj.get("use_profile")
    if not isinstance(profile, Mapping):
        return False
    caps = [c for c in (profile.get("capabilities") or []) if isinstance(c, Mapping)]
    req = step.get("capability_id")
    if req is not None:
        return any(
            str(c.get("capability_id")) == str(req)
            and str(c.get("kind") or "").lower() == "readable"
            for c in caps
        )
    return len(caps) == 1 and str(caps[0].get("kind") or "").lower() == "readable"


def _apply_use_object(
    state: dict[str, Any],
    root: Path | str,
    step: Mapping[str, Any],
    *,
    now_text: str,
    now_dt: datetime,
    step_index: int = 0,
    act_seq: int = 0,
    pending_reliefs_out: Optional[list[dict[str, Any]]] = None,
) -> dict[str, Any]:
    obj = _ensure_object(state, root, step.get("object_id"), actor_side="subject", now_text=now_text)
    oid = str(obj.get("object_id") or "")
    live = state["matter_objects"].get(oid)
    if not isinstance(live, dict):
        raise V08MatterError("OBJECT_NOT_FOUND", f"unknown object: {oid}")
    # A returned, consumed or discarded row is no longer physically here.  The
    # real hand-over that ended a loan cannot be undone by paging the same id.
    if not _is_active(live):
        raise V08MatterError("OBJECT_NOT_FOUND", f"unknown object: {oid}")
    # An older save may hold a borrowed bookstore book from before the readable
    # binding existed.  Bind it lazily from the same real book row on first use;
    # the shared-shelf path binds nothing.
    borrowed_book_read = False
    loan = live.get("loan_meta")
    if isinstance(loan, Mapping) and str(loan.get("source_ring") or "") == "bookstore":
        borrowed_book_read = True
        if not isinstance(live.get("use_profile"), Mapping):
            profile = _borrowed_book_use_profile(
                root, "bookstore", str(loan.get("neighborhood_item_id") or "")
            )
            if profile is not None:
                live["use_profile"] = copy.deepcopy(profile)
                _general_use.ensure_use_state(live)
    markers = _tucked_page_markers(state, oid)
    current_page = _general_use.readable_page_position(live)
    page_marker = _page_marker_for_reading(markers, current_page)
    plain_open = step.get("page") is None and step.get("step_pages") is None
    use_step: Mapping[str, Any] = step
    if (
        page_marker is not None
        and current_page is not None
        and int(page_marker["anchor_page"]) == int(current_page)
        and plain_open
        and _step_opens_readable_capability(live, step)
    ):
        # Re-opening a book whose marker sits exactly at the breakpoint returns
        # to that page instead of advancing past it.  A marker ahead of the
        # breakpoint is never followed: pages she has not read are not turned
        # for her.
        use_step = dict(step)
        use_step["page"] = int(current_page)
    try:
        res = _general_use.apply_use_object(
            live,
            use_step,
            actor_side="subject",
            now_dt=now_dt,
            now_text=now_text,
            reading_light=_object_lights(state, root, now_text, actor_side="subject").get(oid),
            consume_executor=lambda: _apply_consume_portion(
                state,
                root,
                step,
                now_text=now_text,
                now_dt=now_dt,
                step_index=step_index,
                act_seq=act_seq,
                pending_reliefs_out=pending_reliefs_out,
            ),
        )
    except _general_use.GeneralUseValidationError as exc:
        raise V08MatterError(exc.reason_code, exc.message, status_code=exc.status_code) from exc
    if res.get("capability_kind") == "readable" and page_marker is not None:
        # The physical marker and the reading breakpoint are separate facts:
        # report where the marker really sits, even when it is not the page
        # just read.  Nothing here grants the marker page's text.
        res["bookmark_page"] = int(page_marker["anchor_page"])
        res["bookmark_object_id"] = str(page_marker["object_id"])
        if page_marker.get("label_cn"):
            res["bookmark_label_cn"] = str(page_marker["label_cn"])
    if borrowed_book_read and res.get("capability_kind") == "readable":
        # The real source is one trial excerpt page, never the full book: name
        # the scope so no receipt can be read as "finished the whole book".
        res["reading_scope"] = "sample_excerpt"
        res["full_text_available"] = False
        res["book_complete_claimed"] = False
    _note_familiar_contact(state, live, zone_id=_zone_id_for(state, live))
    _refresh_subject_belief(live)
    return res


def _apply_transfer_resource(state: dict[str, Any], root: Path | str, payload: Mapping[str, Any], *, actor_side: str, now_text: str) -> dict[str, Any]:
    if _general_use._FORBIDDEN_CALLER_RESULT_KEYS & set(payload):
        raise V08MatterError("INVALID_FIELDS", "caller cannot override resource results")
    ids = [_text(payload.get(key), min_len=1, max_len=96, field=key) for key in ("source_object_id", "object_id")]
    objects = []
    for oid in ids:
        if actor_side == "subject":
            _ensure_object(state, root, oid, actor_side=actor_side, now_text=now_text)
        else:
            if _object(state, oid) is None:
                for extra in _extras_for_view(state, root):
                    if str(extra.get("object_id")) == oid and not _is_private_object(state, extra):
                        state.setdefault("matter_objects", {})[oid] = copy.deepcopy(extra)
                        break
            _partner_private_or_missing(state, oid)
        obj = state["matter_objects"].get(oid)
        if not isinstance(obj, dict) or not _is_active(obj):
            raise V08MatterError("OBJECT_NOT_FOUND", "no such usable object")
        for ancestor in _ancestor_object_ids(state["matter_objects"], oid):
            if _object_open_state(state["matter_objects"][ancestor]) != "open":
                raise V08MatterError("RESOURCE_CONTAINER_CLOSED", "请先取出物品或打开容器。")
        objects.append(obj)
    source, target = objects
    if not source.get("parent_id") or source.get("parent_id") != target.get("parent_id"):
        raise V08MatterError("RESOURCE_NOT_COLOCATED", "请先把来源和目标放在同一处。")
    # Freeze only knowledge, not location; failures below never save this copy.
    if actor_side == "partner":
        for obj in objects:
            if obj.get("subject_last_seen_parent") and "subject_unobserved_use_state" not in obj:
                seen = obj.get("subject_last_seen_snapshot") if obj.get("impression_stale") else obj
                obj["subject_unobserved_use_state"] = copy.deepcopy((seen or {}).get("use_state") or {})
    try:
        result = _object_resources.transfer(source, target, payload, actor_side=actor_side)
    except _general_use.GeneralUseValidationError as exc:
        raise V08MatterError(exc.reason_code, exc.message, status_code=exc.status_code) from exc
    if actor_side == "subject":
        for obj in objects:
            _refresh_subject_belief(obj)
    return result


def _apply_clean(
    state: dict[str, Any],
    root: Path | str,
    step: Mapping[str, Any],
    *,
    now_text: str,
) -> dict[str, Any]:
    target_id = str(step.get("target_id") or "").strip()
    if not target_id:
        raise V08MatterError("INVALID_FIELDS", "target_id is required")
    helper_id = _optional_text(step.get("helper_object_id"), max_len=64, field="helper_object_id")
    if helper_id:
        _materialize_custom_zone(state, root, helper_id)

    zone = _zone(state, target_id)
    if zone is None and _object(state, target_id) is None:
        zone = _materialize_custom_zone(state, root, target_id)
    if zone is not None:
        live_zone = state["zones"].get(target_id)
        if not isinstance(live_zone, dict):
            raise V08MatterError("INVALID_TARGET", f"unknown target: {target_id}")
        live_zone["surface_cleanliness"] = "clean"
        return {
            "op": "CLEAN_SURFACE_OR_VESSEL",
            "status": "applied",
            "target_id": target_id,
            "target_kind": "zone",
            "surface_cleanliness": "clean",
        }

    obj = _object(state, target_id)
    if obj is None:
        raise V08MatterError("INVALID_TARGET", f"unknown target: {target_id}")
    inner_ids = _children_of(state, target_id)
    if inner_ids:
        inner = [_object(state, cid) for cid in inner_ids]
        labels = "、".join(
            str((row or {}).get("label_cn") or "").strip() for row in inner if row
        )
        raise V08MatterError(
            "CONTAINER_NOT_EMPTY",
            f"里面还放着「{labels}」，得先拿出来再洗" if labels else "empty the container before washing it",
        )

    is_vessel = str(obj.get("item_kind")) == "vessel" or int(obj.get("capacity_slots") or 0) > 0
    _known_cup_ids = frozenset({"ceramic_mug", "ceramic_cup_01", "pen_cup", "desk_cup", "travel_mug"})
    if is_vessel or target_id in _known_cup_ids:
        _scv = None
        try:
            from components.phone import somatic_comfort_view as _scv  # type: ignore[import-not-found]
        except Exception:
            try:
                import somatic_comfort_view as _scv  # type: ignore[import-not-found,no-redef]
            except Exception:
                _scv = None
        if _scv is not None and _scv.is_cup_occupied_by_stationery(
            root, target_id, include_matter_space=False
        ):
            raise V08MatterError(
                "CUP_OCCUPIED_BY_STATIONERY",
                "杯子里还插着画笔或小物，得先腾出来才能洗杯子",
            )
    if is_vessel:
        at_sink = (
            str(obj.get("parent_id") or "") == "kitchen_sink"
            or helper_id == "kitchen_sink"
            or _zone_has_water(state, obj.get("parent_id"))
            or _zone_has_water(state, helper_id)
        )
        if not at_sink:
            raise V08MatterError(
                "INVALID_TARGET",
                "a vessel must be taken to the kitchen_sink (or washed with helper_object_id=kitchen_sink)",
            )
    live = state["matter_objects"].get(target_id)
    if not isinstance(live, dict):
        raise V08MatterError("INVALID_TARGET", f"unknown target: {target_id}")
    live["cleanliness"] = "clean"
    live["moisture"] = "wet"
    live["last_moisture_at"] = now_text
    live["state_clock_iso"] = now_text
    return {
        "op": "CLEAN_SURFACE_OR_VESSEL",
        "status": "applied",
        "target_id": target_id,
        "target_kind": "object",
        "cleanliness": "clean",
        "moisture": "wet",
    }


def _apply_discard(
    state: dict[str, Any],
    root: Path | str,
    step: Mapping[str, Any],
    *,
    now_text: str,
) -> dict[str, Any]:
    obj = _ensure_object(state, root, step.get("object_id"), actor_side="subject", now_text=now_text)
    object_id = str(obj.get("object_id"))
    if _children_of(state, object_id):
        raise V08MatterError("CONTAINER_NOT_EMPTY", "empty the container before discarding it")
    if _assembled_parts_of(state, object_id):
        raise V08MatterError("CONTAINER_NOT_EMPTY", "detach the fitted parts before discarding the host")
    reason = _optional_text(step.get("reason_cn"), max_len=120, field="reason_cn") or "不再需要"
    live = state["matter_objects"].get(object_id)
    if not isinstance(live, dict):
        raise V08MatterError("OBJECT_NOT_FOUND", f"unknown object: {object_id}")
    live["discarded"] = True
    live["consumed"] = False
    live["parent_id"] = None
    record = {
        "object_id": object_id,
        "label_cn": obj.get("label_cn"),
        "reason_cn": reason,
        "counted_as_intake": False,
        "at": now_text,
    }
    discards = state.get("discards")
    if not isinstance(discards, list):
        discards = []
    discards.append(record)
    state["discards"] = discards
    return {
        "op": "DISCARD_ITEM",
        "status": "applied",
        "object_id": object_id,
        "counted_as_intake": False,
        "reason_cn": reason,
    }


def _apply_observe(
    state: dict[str, Any],
    root: Path | str,
    step: Mapping[str, Any],
    *,
    now_text: str,
) -> dict[str, Any]:
    """Look at something: the one honest way a moved thing is found again.

    Looking is not a query against the world file.  She has to be where the thing
    really is, and nothing shut may stand between them; only then does what she
    sees replace what she believed.  A look that comes up empty is recorded as
    exactly that -- an empty look, not knowledge -- and never names the real
    parent, the container it is shut inside, or the other place it is at.
    """

    obj = _ensure_object(state, root, step.get("object_id"), actor_side="subject", now_text=now_text)
    object_id = str(obj.get("object_id"))
    live = state["matter_objects"].get(object_id)
    if not isinstance(live, dict):
        raise V08MatterError("OBJECT_NOT_FOUND", f"unknown object: {object_id}")
    block = _subject_perception_block(state, root, object_id)
    if block is not None:
        label = _public_label(live)
        if block == "not_here":
            # She is not standing where the thing is, so she has not searched
            # that spot at all.  Record no miss and leave her belief untouched:
            # a stale stretch of road is not "I looked there and it was gone".
            raise V08MatterError(
                "OBJECT_NOT_AT_EXPECTED_SPOT",
                f"你人不在那儿，隔着一段路，看不见「{label}」",
            )
        live["subject_search_miss_at"] = now_text
        raise V08MatterError(
            "OBJECT_NOT_AT_EXPECTED_SPOT",
            f"你四下看了看，眼前没有「{label}」的影子",
        )
    previous_seen = live.get("subject_last_seen_parent")
    observed_parent = live.get("parent_id")
    moved = str(previous_seen) != str(observed_parent)
    _refresh_subject_belief(live)
    live["last_observed_at"] = now_text
    _note_familiar_contact(state, live, zone_id=_zone_id_for(state, live))
    return {
        "op": "OBSERVE_OBJECT",
        "status": "applied",
        "object_id": object_id,
        "moved_since_last_seen": moved,
        "previous_seen_parent": previous_seen,
        "observed_parent": observed_parent,
    }


def _apply_read_inscribed_note(
    state: dict[str, Any],
    root: Path | str,
    step: Mapping[str, Any],
    *,
    now_text: str,
) -> dict[str, Any]:
    """Read whatever is really written on the slip in front of her.

    The reach guard has already refused a slip that is elsewhere or shut away,
    so by here she is genuinely looking at it.  A clear slip yields its real
    words word-for-word; a damp, smudged one yields only the faint part still
    visible -- never the whole message on her behalf.  Nothing is auto-replied,
    thanked or accepted: the words are the partner's, and any next act is hers.
    """

    obj = _ensure_object(state, root, step.get("object_id"), actor_side="subject", now_text=now_text)
    object_id = str(obj.get("object_id"))
    live = state["matter_objects"].get(object_id)
    if not isinstance(live, dict) or not _is_active(live):
        raise V08MatterError("OBJECT_NOT_FOUND", f"unknown object: {object_id}")
    text = _inscription_text(live)
    if not text:
        raise V08MatterError("NO_READABLE_CONTENT", "这张纸上没有能读的字")

    legibility = note_legibility(live) or "clear"
    previous_state = note_read_state(live)
    # A real look happened, whether or not the ink was clear enough to finish.
    # The look is tied to these exact words: if the slip is later rewritten,
    # the new words are not something she has seen.
    live["subject_note_looked_at"] = now_text
    live["subject_note_looked_legibility"] = legibility
    live["subject_note_looked_digest"] = _inscription_digest(text)
    if legibility == "clear":
        live["subject_note_read_at"] = now_text
        live["subject_note_read_digest"] = _inscription_digest(text)
        visible_text: Optional[str] = text
        read_complete = True
        note_cn = "纸上的字看清楚了。"
    else:
        # Only what is actually still recognizable is claimed.  The full message
        # is not known to her and is not stored on her behalf.
        visible_text = _faint_inscription_text(text)
        read_complete = False
        note_cn = "纸上沾了水，字迹晕开，只隐约认得出一点。"

    # Looking at it is a real sighting of the slip wherever it really is.
    live["last_observed_at"] = now_text
    _refresh_subject_belief(live)
    _note_familiar_contact(state, live, zone_id=_zone_id_for(state, live))
    return {
        "op": "READ_INSCRIBED_NOTE",
        "status": "applied",
        "object_id": object_id,
        "legibility": legibility,
        # ``text_cn`` is the complete written message, and only a clear slip
        # earns it.  ``visible_text_cn`` is exactly what her eye could make out.
        "text_cn": text if read_complete else None,
        "visible_text_cn": visible_text,
        "read_complete": read_complete,
        "first_read": read_complete and previous_state != "read",
        "note_read_state": note_read_state(live),
        "note_cn": note_cn,
        "at": now_text,
    }


def _apply_split_material(
    state: dict[str, Any],
    root: Path | str,
    step: Mapping[str, Any],
    *,
    now_text: str,
) -> dict[str, Any]:
    """Split integer material units off a source without inventing any unit."""

    source = _ensure_object(state, root, step.get("object_id"), actor_side="subject", now_text=now_text)
    source_id = str(source.get("object_id"))
    if not _is_active(source):
        raise V08MatterError("OBJECT_NOT_FOUND", f"unknown object: {source_id}")
    live = state["matter_objects"].get(source_id)
    if not isinstance(live, dict):
        raise V08MatterError("OBJECT_NOT_FOUND", f"unknown object: {source_id}")

    source_units = int(live.get("material_units") or 1)
    take_units = _int_field(step.get("take_units"), field="take_units", minimum=1, maximum=24)
    if source_units < 2:
        raise V08MatterError("INVALID_TARGET", "the source has no spare material to split")
    if take_units >= source_units:
        raise V08MatterError(
            "INVALID_FIELDS",
            "take_units must be smaller than the source's remaining material",
        )

    # Cutting paper on the home desk needs her to be home.  Mid-walk or standing
    # at the street corner, the flat is not reachable, so this is a named
    # refusal and not a silent success (v0.4 Ch.39 §三).
    presence = _subject_presence_zero_write(root)
    if presence["known"] and (
        presence["in_transit"] or presence["place_id"] != "home"
    ):
        here = _derive_effective_location_readonly(
            source_id,
            state.get("matter_objects") or {},
            zones_by_id=state.get("zones") or {},
            perspective="actual",
        )
        if str(here.get("effective_zone_id") or "") in _HOME_ZONE_IDS:
            raise V08MatterError(
                "SUBJECT_NOT_PRESENT",
                "人不在家，家里桌上这叠料现在够不着",
                status_code=409,
            )

    # Optional at-hand tool: a split may be *done with* something already in the
    # same spot (a borrowed cutter, a ruler).  It is strictly opt-in -- the plain
    # split keeps working with no tool -- and it never invents wear or a debt.
    # The tool must genuinely be here beside the material, else a named refusal.
    helper_id = _optional_text(step.get("helper_object_id"), max_len=64, field="helper_object_id")
    helper_label_cn: Optional[str] = None
    if helper_id:
        helper = _object(state, helper_id)
        if helper is None or not _is_active(helper):
            raise V08MatterError("TOOL_NOT_AT_HAND", "the tool is not here", status_code=409)
        if str(helper.get("item_kind")) != "tool":
            raise V08MatterError(
                "TOOL_NOT_AT_HAND", "only a tool can be used to cut material", status_code=409
            )
        if str(helper.get("parent_id") or "") != str(live.get("parent_id") or ""):
            raise V08MatterError(
                "TOOL_NOT_AT_HAND", "the tool must be right beside the material", status_code=409
            )
        helper_loan = helper.get("loan_meta")
        if (
            isinstance(helper_loan, Mapping)
            and str(helper_loan.get("loan_status") or "") == "borrowed"
            and not _object_cuts_paper(helper)
        ):
            raise V08MatterError(
                "TOOL_NOT_AT_HAND",
                "这件借来的东西裁不了纸：它本来的用处不是这个",
                status_code=409,
            )
        label_val = helper.get("label_cn")
        helper_label_cn = str(label_val) if isinstance(label_val, str) and label_val.strip() else helper_id

    output_label = _text(step.get("output_label_cn"), min_len=1, max_len=60, field="output_label_cn")
    raw_target = step.get("target_parent_id")
    target_id = _validate_target_exists(
        state,
        raw_target if raw_target is not None else live.get("parent_id"),
        root=root,
    )
    if step.get("item_kind") is not None:
        item_kind = _choice(step.get("item_kind"), ITEM_KINDS, field="item_kind")
    else:
        item_kind = str(live.get("item_kind") or "everyday")
        if item_kind not in ITEM_KINDS:
            item_kind = "everyday"
    if step.get("paper_like") is not None:
        paper_like = _strict_bool(step.get("paper_like"), field="paper_like")
    else:
        paper_like = bool(live.get("paper_like")) or item_kind == "paper"
    assembly_role = _choice(
        step.get("assembly_role"), ASSEMBLY_ROLES, field="assembly_role", default="none"
    )
    fit_size_class, accepts_insert_size_classes = _declared_size_fields(step)

    output_id = _optional_text(step.get("output_object_id"), max_len=64, field="output_object_id")
    if output_id is None:
        output_id = _new_object_id(
            "split", source_id, now_text, state.get("revision"), take_units, output_label
        )
    if _object(state, output_id) is not None:
        raise V08MatterError("INVALID_FIELDS", f"object already exists: {output_id}")

    output = _object_row(
        output_id,
        output_label,
        item_kind=item_kind,
        parent_id=target_id,
        paper_like=paper_like,
        material_units=take_units,
        assembly_role=assembly_role,
        fit_size_class=fit_size_class,
        accepts_insert_size_classes=accepts_insert_size_classes,
    )
    if _is_private_object(state, live) or _is_private_zone(_zone(state, target_id) or {}):
        output["visibility"] = "private"
    if helper_id:
        # The real result lands on the cut piece: which tool actually shaped it.
        output["cut_with_id"] = helper_id
        output["cut_with_label_cn"] = helper_label_cn

    _validate_placement(state, output, target_id)
    output["placement_relation"] = _default_placement_relation(state, target_id)
    output["placed_at"] = now_text
    output["last_thermal_at"] = now_text
    output["last_moisture_at"] = now_text
    output["state_clock_iso"] = now_text
    _note_familiar_contact(state, live, zone_id=_zone_id_for(state, live))
    live["material_units"] = source_units - take_units
    state["matter_objects"][output_id] = output
    _note_familiar_contact(state, output, zone_id=_zone_id_for(state, output))
    return {
        "op": "SPLIT_MATERIAL",
        "status": "applied",
        "source_object_id": source_id,
        "source_units_before": source_units,
        "source_units_after": source_units - take_units,
        "output_object_id": output_id,
        "output_material_units": take_units,
        "parent_id": target_id,
        "label_cn": output_label,
        "conserved_total_units": source_units,
        **({"helper_object_id": helper_id, "cut_with_label_cn": helper_label_cn} if helper_id else {}),
    }


def _apply_assemble_or_detach_part(
    state: dict[str, Any],
    root: Path | str,
    step: Mapping[str, Any],
    *,
    now_text: str,
) -> dict[str, Any]:
    """Reversibly fit a part into a host, or honestly record that it did not fit."""

    mode = _choice(step.get("mode"), ("assemble", "detach"), field="mode")
    host = _ensure_object(state, root, step.get("host_object_id"), actor_side="subject", now_text=now_text)
    part = _ensure_object(state, root, step.get("part_object_id"), actor_side="subject", now_text=now_text)
    host_id = str(host.get("object_id"))
    part_id = str(part.get("object_id"))
    if host_id == part_id:
        raise V08MatterError("INVALID_TARGET", "an object cannot assemble into itself")
    if not _is_active(host) or not _is_active(part):
        raise V08MatterError("OBJECT_NOT_FOUND", "both objects must be active to assemble")
    if _is_private_object(state, host) != _is_private_object(state, part):
        # A private part inside a shared host (or vice versa) would leak across
        # the privacy boundary on the partner door.
        raise V08MatterError("INVALID_TARGET", "private and shared matter do not assemble together")

    host_live = state["matter_objects"].get(host_id)
    part_live = state["matter_objects"].get(part_id)
    if not isinstance(host_live, dict) or not isinstance(part_live, dict):
        raise V08MatterError("OBJECT_NOT_FOUND", "unknown object")

    def _move_part_beside_host() -> None:
        target_parent = host_live.get("parent_id")
        if part_live.get("parent_id") != target_parent and (
            _zone(state, target_parent) is not None or _object(state, target_parent) is not None
        ):
            _validate_capacity(state, str(target_parent), moving_id=part_id)
        if part_live.get("parent_id") != target_parent:
            part_live["placed_at"] = now_text
        part_live["parent_id"] = target_parent

    if mode == "assemble":
        requested_fits: Optional[bool] = None
        if step.get("part_fits") is not None:
            requested_fits = _strict_bool(step.get("part_fits"), field="part_fits")
        # A pair that both declare size categories is decided by the world pack's
        # finite rules, never by the caller's say-so.  Only an undeclared pair
        # keeps the old explicit flag (default True) semantics.
        declared_fits = _declared_insert_fit(host_live, part_live)
        if declared_fits is None:
            part_fits = True if requested_fits is None else requested_fits
            fit_source = "explicit"
        else:
            part_fits = declared_fits
            fit_source = "declared"
        fit_meta = {
            "fit_source": fit_source,
            "requested_part_fits": requested_fits,
            "fit_size_class": part_live.get("fit_size_class"),
            "accepts_insert_size_classes": list(host_live.get("accepts_insert_size_classes") or []),
            "fit_attempted_host_id": host_id,
        }
        part_live["fit_attempted_host_id"] = host_id
        current_host = str(part_live.get("assembled_into_id") or "")
        if current_host and current_host != host_id and str(part_live.get("fit_status") or "") == "fitted":
            raise V08MatterError(
                "INVALID_TARGET", "the part is already fitted into another host; detach it first"
            )

        _move_part_beside_host()
        if not part_fits:
            part_live["assembled_into_id"] = None
            part_live["fit_status"] = "oversized_unfitted"
            part_live["wear_state"] = part_live.get("wear_state") or "intact"
            part_live["subject_last_seen_parent"] = part_live.get("parent_id")
            return {
                "op": "ASSEMBLE_OR_DETACH_PART",
                "status": "applied",
                "mode": "assemble",
                "host_object_id": host_id,
                "part_object_id": part_id,
                "fitted": False,
                "fit_status": "oversized_unfitted",
                "parent_id": part_live.get("parent_id"),
                **fit_meta,
            }
        part_live["assembled_into_id"] = host_id
        part_live["fit_status"] = "fitted"
        part_live["subject_last_seen_parent"] = part_live.get("parent_id")
        return {
            "op": "ASSEMBLE_OR_DETACH_PART",
            "status": "applied",
            "mode": "assemble",
            "host_object_id": host_id,
            "part_object_id": part_id,
            "fitted": True,
            "fit_status": "fitted",
            "parent_id": part_live.get("parent_id"),
            **fit_meta,
        }

    if str(part_live.get("assembled_into_id") or "") != host_id:
        raise V08MatterError("INVALID_TARGET", "that part is not fitted into this host")
    part_live["assembled_into_id"] = None
    part_live["fit_status"] = "none"
    return {
        "op": "ASSEMBLE_OR_DETACH_PART",
        "status": "applied",
        "mode": "detach",
        "host_object_id": host_id,
        "part_object_id": part_id,
        "fitted": False,
        "fit_status": "none",
        "parent_id": part_live.get("parent_id"),
    }


def _apply_check_part_fit(
    state: dict[str, Any],
    root: Path | str,
    step: Mapping[str, Any],
    *,
    now_text: str,
) -> dict[str, Any]:
    """Compare one declared part with one declared host using a real tool.

    This is a check, not an assembly: it reads the pair's own finite size
    declarations and reports the pack's verdict.  It never trims the part,
    consumes the tool, fits anything or invents a size for an undeclared piece.
    """

    part = _ensure_object(state, root, step.get("part_object_id"), actor_side="subject", now_text=now_text)
    host = _ensure_object(state, root, step.get("host_object_id"), actor_side="subject", now_text=now_text)
    helper = _ensure_object(state, root, step.get("helper_object_id"), actor_side="subject", now_text=now_text)
    part_id = str(part.get("object_id"))
    host_id = str(host.get("object_id"))
    helper_id = str(helper.get("object_id"))
    if part_id == host_id:
        raise V08MatterError("INVALID_TARGET", "an object cannot be measured against itself")
    for row, oid in ((part, part_id), (host, host_id), (helper, helper_id)):
        if not _is_active(row):
            raise V08MatterError("OBJECT_NOT_FOUND", f"unknown object: {oid}")
    part_live = state["matter_objects"].get(part_id)
    host_live = state["matter_objects"].get(host_id)
    helper_live = state["matter_objects"].get(helper_id)
    if not all(isinstance(row, dict) for row in (part_live, host_live, helper_live)):
        raise V08MatterError("OBJECT_NOT_FOUND", "unknown object")

    # The tool must honestly declare that it checks this kind of thing.  Its
    # name, loan id or owner never matters here -- only what it can do.
    if "fit_size_class" not in _normalize_measure_kinds(helper_live.get("measure_kinds")):
        raise V08MatterError(
            "TOOL_NOT_AT_HAND",
            "手边这件东西不是量具，量不了尺寸类别",
            status_code=409,
        )
    # She has to be able to touch the tool, the half-finished piece and the
    # intended host at the same real spot.  A tool left elsewhere does not
    # measure for her, and a returned tool is no longer active at all.
    part_parent = str(part_live.get("parent_id") or "")
    helper_parent = str(helper_live.get("parent_id") or "")
    host_parent = str(host_live.get("parent_id") or "")
    if not (part_parent == helper_parent == host_parent):
        raise V08MatterError(
            "TOOL_NOT_AT_HAND",
            "量具、半成品和要对照的盒子不在同一处，够不到",
            status_code=409,
        )
    if _is_private_object(state, part_live) != _is_private_object(state, host_live):
        raise V08MatterError("INVALID_TARGET", "private and shared matter do not compare here")

    part_class = str(part_live.get("fit_size_class") or "").strip().lower()
    accepted = list(host_live.get("accepts_insert_size_classes") or [])
    declared_fit = _declared_insert_fit(host_live, part_live)
    base = {
        "op": "CHECK_PART_FIT",
        "status": "applied",
        "part_object_id": part_id,
        "host_object_id": host_id,
        "helper_object_id": helper_id,
        "helper_label_cn": _public_label(helper_live),
        "part_size_class": part_class or None,
        "host_accepts_insert_size_classes": accepted,
    }
    if declared_fit is None:
        # The ruler can confirm the declarations are incomplete, but it may not
        # manufacture a size the world never gave this pair.
        return {
            **base,
            "measured": False,
            "fit_source": "undeclared",
            "declared_fit": None,
            "note_cn": "两边没有齐全的尺寸声明，量具只能确认这一点，不能替你判合不合",
        }
    return {
        **base,
        "measured": True,
        "fit_source": "declared",
        "declared_fit": bool(declared_fit),
        "note_cn": (
            "按两边已有的尺寸声明对照，这块配件放得进这只盒子"
            if declared_fit
            else "按两边已有的尺寸声明对照，这块配件偏大，放不进这只盒子"
        ),
    }


def _apply_transcribe_to_paper(
    state: dict[str, Any],
    root: Path | str,
    step: Mapping[str, Any],
    *,
    now_text: str,
    work_source_resolver=None,
) -> dict[str, Any]:
    """Freeze one artifact snapshot onto real paper; the source may keep moving."""

    obj = _ensure_object(state, root, step.get("object_id"), actor_side="subject", now_text=now_text)
    object_id = str(obj.get("object_id"))
    if not _is_active(obj):
        raise V08MatterError("OBJECT_NOT_FOUND", f"unknown object: {object_id}")
    if not (bool(obj.get("paper_like")) or str(obj.get("item_kind")) in ("paper", "keepsake")):
        raise V08MatterError("INVALID_TARGET", "only paper or keepsake can hold a transcription")

    artifact_id = _text(step.get("artifact_id"), min_len=1, max_len=80, field="artifact_id")
    version_id = _text(step.get("version_id"), min_len=1, max_len=64, field="version_id")
    try:
        source = work_source_resolver(artifact_id=artifact_id, version_id=version_id, subject_view=True) if work_source_resolver else None
    except Exception as exc:
        raise V08MatterError("WORK_SOURCE_UNAVAILABLE", "作品来源暂不可用，纸面未改动") from exc
    if (not isinstance(source, Mapping) or source.get("ok") is not True or source.get("view") != "subject"
            or source.get("artifact_id") != artifact_id or source.get("version_id") != version_id
            or not isinstance(source.get("excerpt"), str) or not source["excerpt"].strip()):
        raise V08MatterError("WORK_SOURCE_UNAVAILABLE", "无法核实这份作品版本，纸面未改动")
    requested = step.get("snapshot_excerpt_cn")
    excerpt = _text(requested if requested is not None else source["excerpt"][:120], min_len=1, max_len=120, field="snapshot_excerpt_cn")
    if excerpt not in source["excerpt"]:
        raise V08MatterError("WORK_EXCERPT_MISMATCH", "这段文字不在该版本可用的正文摘要里，不能作为原文誊写")

    live = state["matter_objects"].get(object_id)
    if not isinstance(live, dict):
        raise V08MatterError("OBJECT_NOT_FOUND", f"unknown object: {object_id}")
    live["inscribed_text_cn"] = excerpt
    # She copied this excerpt onto the paper herself: the words are hers to
    # know, not an unseen partner slip.
    _digest = _inscription_digest(excerpt)
    live["subject_note_read_at"] = now_text
    live["subject_note_read_digest"] = _digest
    live["subject_note_looked_at"] = now_text
    live["subject_note_looked_digest"] = _digest
    live["transcribed_source"] = {
        "artifact_id": artifact_id,
        "version_id": version_id,
        "snapshot_excerpt_cn": excerpt,
        "transcribed_at": now_text,
        "source_verified": True,
        "source_version_number": source.get("version_number"),
    }
    _note_familiar_contact(state, live, zone_id=_zone_id_for(state, live))
    return {
        "op": "TRANSCRIBE_TO_PAPER",
        "status": "applied",
        "object_id": object_id,
        "artifact_id": artifact_id,
        "version_id": version_id,
        "snapshot_excerpt_cn": excerpt,
        "transcribed_at": now_text,
        "source_verified": True,
        "source_version_number": source.get("version_number"),
    }


def _apply_patch_or_repair(
    state: dict[str, Any],
    root: Path | str,
    step: Mapping[str, Any],
    *,
    now_text: str,
) -> dict[str, Any]:
    """Repair or label matter, honestly consuming one unit of real patch material."""

    obj = _ensure_object(state, root, step.get("object_id"), actor_side="subject", now_text=now_text)
    object_id = str(obj.get("object_id"))
    if not _is_active(obj):
        raise V08MatterError("OBJECT_NOT_FOUND", f"unknown object: {object_id}")
    note = _text(step.get("patch_note_cn"), min_len=1, max_len=100, field="patch_note_cn")
    if step.get("fixes_fit") is not None:
        fixes_fit = _strict_bool(step.get("fixes_fit"), field="fixes_fit")
    else:
        fixes_fit = False

    patch_material_id = _optional_text(
        step.get("patch_material_id"), max_len=64, field="patch_material_id"
    )
    patch_units_before: Optional[int] = None
    patch_units_after: Optional[int] = None
    patch_consumed = False
    if patch_material_id is not None:
        if patch_material_id == object_id:
            raise V08MatterError("INVALID_TARGET", "an object cannot patch itself")
        _ensure_object(state, root, patch_material_id, actor_side="subject", now_text=now_text)
        mat_live = state["matter_objects"].get(patch_material_id)
        if not isinstance(mat_live, dict) or not _is_active(mat_live):
            raise V08MatterError("OBJECT_NOT_FOUND", "the patch material is not available")
        patch_units_before = int(mat_live.get("material_units") or 1)
        if patch_units_before < 1:
            raise V08MatterError("INVALID_TARGET", "the patch material has no units left")
        if patch_units_before > 1:
            mat_live["material_units"] = patch_units_before - 1
            patch_units_after = patch_units_before - 1
        else:
            mat_live["material_units"] = 0
            mat_live["consumed"] = True
            mat_live["parent_id"] = None
            patch_units_after = 0
            patch_consumed = True

    live = state["matter_objects"].get(object_id)
    if not isinstance(live, dict):
        raise V08MatterError("OBJECT_NOT_FOUND", f"unknown object: {object_id}")
    live["wear_state"] = "patched"
    live["patch_note_cn"] = note
    _note_familiar_contact(state, live, zone_id=_zone_id_for(state, live))
    reset_fit = False
    trimmed_fit = False
    fit_size_before = live.get("fit_size_class")
    fit_size_after = fit_size_before
    if fixes_fit:
        if fit_size_before in SIZE_CLASSES:
            # Declared pair: only a real adaptation that actually consumes a patch
            # unit may shrink the category.  A bare note cannot talk the part into
            # fitting, so the next honest try still reads the declaration.
            material_was_used = (
                patch_material_id is not None
                and patch_units_before is not None
                and patch_units_after is not None
                and patch_units_after < patch_units_before
            )
            if material_was_used:
                order_index = _SIZE_CLASS_ORDER[fit_size_before]
                if order_index > 0:
                    fit_size_after = SIZE_CLASSES[order_index - 1]
                    live["fit_size_class"] = fit_size_after
                    trimmed_fit = True
                if str(live.get("fit_status") or "none") == "oversized_unfitted":
                    live["fit_status"] = "none"
                    reset_fit = True
        elif str(live.get("fit_status") or "none") == "oversized_unfitted":
            # Legacy rows carry no declared category; keep the old explicit reset.
            live["fit_status"] = "none"
            reset_fit = True
    return {
        "op": "PATCH_OR_REPAIR",
        "status": "applied",
        "object_id": object_id,
        "patch_material_id": patch_material_id,
        "patch_units_before": patch_units_before,
        "patch_units_after": patch_units_after,
        "patch_material_consumed": patch_consumed,
        "wear_state": "patched",
        "patch_note_cn": note,
        "fit_status": live.get("fit_status") or "none",
        "fit_reset": reset_fit,
        "fit_size_class_before": fit_size_before,
        "fit_size_class_after": fit_size_after,
        "fit_trimmed": trimmed_fit,
    }


# ---------------------------------------------------------------------------
# v0.4 Ch.42 cross-ring handoff: shared shelf / bookstore / public board
# ---------------------------------------------------------------------------

_LOAN_SOURCE_RINGS: tuple[str, ...] = ("shared_shelf", "bookstore")
_PUBLIC_BOARDS: tuple[str, ...] = ("public_notice_board", "bookstore_display_board")


def _neighborhood_op_key(prefix: str, *parts: Any) -> str:
    digest = hashlib.sha256(
        ("|".join(str(part) for part in parts)).encode("utf-8")
    ).hexdigest()[:16]
    return f"v08_{prefix}_{digest}"


def _v04_public_life(projected: Any) -> Mapping[str, Any]:
    """Read ``public_life`` from either a flattened core or a full v0.4 projection."""

    if not isinstance(projected, Mapping):
        return {}
    direct = projected.get("public_life")
    if isinstance(direct, Mapping):
        return direct
    data = projected.get("data")
    if isinstance(data, Mapping):
        nested = data.get("public_life")
        if isinstance(nested, Mapping):
            return nested
    return {}


def _neighborhood_item_label(projected: Any, source_ring: str, item_id: str) -> str:
    """The item's honest real name, read only from the v0.4 projection."""

    public_life = _v04_public_life(projected)
    if source_ring == "shared_shelf":
        shelf = public_life.get("shared_shelf")
        shelf = shelf if isinstance(shelf, Mapping) else {}
        by_id = shelf.get("items_by_id")
        by_id = by_id if isinstance(by_id, Mapping) else {}
        row = by_id.get(item_id)
        row = row if isinstance(row, Mapping) else {}
        label = row.get("name") or row.get("label")
        return str(label).strip() if isinstance(label, str) and label.strip() else item_id
    bookstore = public_life.get("bookstore")
    bookstore = bookstore if isinstance(bookstore, Mapping) else {}
    by_id = bookstore.get("books_by_id")
    by_id = by_id if isinstance(by_id, Mapping) else {}
    row = by_id.get(item_id)
    row = row if isinstance(row, Mapping) else {}
    title = row.get("title")
    return str(title).strip() if isinstance(title, str) and title.strip() else item_id


def _neighborhood_item_measure_kinds(
    projected: Any, source_ring: str, item_id: str
) -> list[str]:
    """What the lender's own row declares this real tool can measure.

    Read only from the v0.4 projection (the same authorized row that names the
    item); a shared-shelf tool with no such declaration stays a plain tool.
    """

    if source_ring != "shared_shelf":
        return []
    public_life = _v04_public_life(projected)
    shelf = public_life.get("shared_shelf")
    shelf = shelf if isinstance(shelf, Mapping) else {}
    by_id = shelf.get("items_by_id")
    by_id = by_id if isinstance(by_id, Mapping) else {}
    row = by_id.get(item_id)
    row = row if isinstance(row, Mapping) else {}
    return _normalize_measure_kinds(row.get("measure_kinds"))


def _lender_meta(source_ring: str) -> tuple[str, str, str]:
    if source_ring == "shared_shelf":
        return ("街角共享架", "shared_shelf", "community_shared_shelf")
    return ("街角旧书店", "bookstore_return_box", "bookstore")


def _borrowed_book_use_profile(
    root: Path | str, source_ring: str, item_id: str
) -> Optional[dict[str, Any]]:
    """Bind the real bookstore book row's readable source to its borrowed copy.

    The generic readable capability is shaped entirely from what the v0.4 book
    row already carries: its title (bibliographic identity) and the one real
    ``sample_excerpt``.  No title-by-title branch exists here -- any bookstore
    row with an excerpt gets the same capability -- and a row without one stays
    honestly unreadable instead of growing a fabricated page.
    """

    if source_ring != "bookstore":
        return None
    module = _neighborhood()
    reader = getattr(module, "read_book_reading_source_readonly", None) if module else None
    if not callable(reader):
        return None
    try:
        source = reader(root, item_id)
    except Exception:  # noqa: BLE001 - an unreadable source simply binds nothing
        return None
    if not isinstance(source, Mapping):
        return None
    pages = source.get("pages")
    if not isinstance(pages, Sequence) or isinstance(pages, (str, bytes)) or not pages:
        return None
    title = str(source.get("title") or item_id).strip() or item_id
    return {
        "capabilities": [
            {
                "capability_id": str(source.get("capability_id") or "read_book_sample"),
                "kind": "readable",
                "label_cn": f"读《{title}》的试读节选",
                "allowed_actors": ["subject"],
                "pages": [str(page) for page in pages],
                "default_step_pages": 1,
            }
        ]
    }


def loan_handover_presence_zero_write(
    root: Path | str, *, source_ring: str = "shared_shelf"
) -> dict[str, Any]:
    """Where she really is, plus whether a loan may change hands right now.

    Read strictly zero-write and shared by every entry point that can borrow or
    return a public item (the phone surface, the daily chain, a composed act):
    they all read the same journey record instead of each inventing a location.
    ``known`` stays False on an instance that never ran the neighborhood layer,
    so such a root is never blocked by a place it does not own.
    """

    ring = _choice(source_ring, _LOAN_SOURCE_RINGS, field="source_ring")
    presence = _subject_presence_zero_write(root)
    return {
        "known": bool(presence.get("known")),
        "in_transit": bool(presence.get("in_transit")),
        "place_id": presence.get("place_id"),
        "state": presence.get("state"),
        "handover_place_id": _LOAN_HANDOVER_PLACES[ring],
        "return_place_ids": sorted(_LOAN_RETURN_PLACES[ring]),
    }


def read_loan_mirror_zero_write(
    root: Path | str,
    *,
    item_id: str,
    source_ring: str = "shared_shelf",
    live_only: bool = True,
) -> Optional[dict[str, Any]]:
    """The home mirror of a lender item, read strictly zero-write.

    ``live_only`` skips a mirror that has already left custody (so a borrow sees
    "nothing here"), while a return also wants the finished row -- that row is the
    receipt of a loan that was already handed back, and a retry of the same
    operation must find it instead of falling through to a stale ledger close.
    A legacy loan made before the custody mirror existed simply has no row here;
    callers must treat that as "old save", never as "she has nothing borrowed".
    """

    ring = _choice(source_ring, _LOAN_SOURCE_RINGS, field="source_ring")
    text = _optional_text(item_id, max_len=64, field="item_id")
    if text is None:
        return None
    state = _read_state_zero_write(root)
    if not isinstance(state, Mapping):
        return None
    obj = (state.get("matter_objects") or {}).get(f"nb_{ring}_{text}")
    if not isinstance(obj, Mapping):
        return None
    active = _is_active(obj)
    if live_only and not active:
        return None
    meta = obj.get("loan_meta")
    return {
        "object_id": str(obj.get("object_id") or ""),
        "parent_id": obj.get("parent_id"),
        "active": active,
        "returned_out": bool(obj.get("returned_out")),
        "loan_meta": dict(meta) if isinstance(meta, Mapping) else {},
    }


#: Authored carrier kinds whose real job is being carried out on an outing, as
#: opposed to a vessel that merely holds things: a cup is a container, but nobody
#: carries the paper home in a teacup.  This is a *classification* of real rows,
#: never a hard-coded single bag -- any authored bag/basket qualifies.
_BAG_LIKE_CARRIER_KINDS: frozenset[str] = frozenset({
    "bag", "basket", "satchel", "pouch", "sack", "case", "pack", "tote",
    "handbag", "shoulder_bag", "carry_bag",
})
#: Fallback vocabulary for a row with no ``kind``: read its id/label for the same
#: idea, so an authored 「藤编提篮」counts while a 「白瓷杯」never does.
_BAG_LIKE_TOKENS: tuple[str, ...] = (
    "包", "篮", "袋", "挎", "囊", "背篓",
    "bag", "basket", "satchel", "pouch", "tote", "sack", "pack",
)


def _object_carrier_kind(obj: Mapping[str, Any]) -> str:
    profile = obj.get("matter_profile") if isinstance(obj.get("matter_profile"), Mapping) else {}
    for source in (obj, profile):
        if not isinstance(source, Mapping):
            continue
        raw = source.get("kind")
        if isinstance(raw, str) and raw.strip():
            return raw.strip().lower()
    return ""


def _object_is_bag_like_carrier(obj: Mapping[str, Any]) -> bool:
    """Is this a container whose honest job is being carried out (not a cup)?

    Pure classification of an object the world already holds -- it never invents
    a bag.  Any authored bag/basket qualifies; a drinking vessel does not.
    """
    kind = _object_carrier_kind(obj)
    if kind in _BAG_LIKE_CARRIER_KINDS:
        return True
    if str(obj.get("object_id") or "") in OUTING_CARRIER_DEFAULTS:
        return True
    haystack = " ".join(
        str(value) for value in (obj.get("object_id"), obj.get("label_cn"), kind) if value
    ).lower()
    return any(token in haystack for token in _BAG_LIKE_TOKENS)


def _carried_portable_carriers_with_subject(
    state: Mapping[str, Any],
    root: Path | str,
    place_id: Optional[str],
    *,
    bag_like_only: bool = False,
) -> list[str]:
    """Portable containers she is really carrying, standing at ``place_id`` now.

    A container still sitting at home -- or anywhere else -- is *not* carried, so
    it never shows up here; using it would teleport a distant bag onto her hand.
    """

    objects = state.get("matter_objects") if isinstance(state.get("matter_objects"), Mapping) else {}
    zones = state.get("zones") if isinstance(state.get("zones"), Mapping) else {}
    journey_doc = _read_neighborhood_journey_zero_write(root)
    place = str(place_id or "")
    out: list[str] = []
    for oid, obj in objects.items():
        if not isinstance(obj, Mapping) or not _is_active(obj):
            continue
        if not _object_is_portable_carrier(obj):
            continue
        if bag_like_only and not _object_is_bag_like_carrier(obj):
            continue
        loc = _derive_effective_location_readonly(
            str(oid), objects, zones_by_id=zones, perspective="actual", journey_doc=journey_doc
        )
        if not bool(loc.get("carried_on_journey")):
            continue
        if str(loc.get("effective_place_id") or "") != place:
            continue
        out.append(str(oid))
    return sorted(out)


def _apply_borrow_neighborhood_item(
    state: dict[str, Any],
    root: Path | str,
    step: Mapping[str, Any],
    *,
    now_text: str,
) -> dict[str, Any]:
    """Borrow one real item; exactly one home object mirrors the loan (no copy)."""

    source_ring = _choice(step.get("source_ring"), _LOAN_SOURCE_RINGS, field="source_ring")
    item_id = _text(
        step.get("neighborhood_item_id"), min_len=1, max_len=64, field="neighborhood_item_id"
    )
    loan_hours = _int_field(
        step.get("loan_hours"), field="loan_hours", default=48, minimum=1, maximum=336
    )
    loan_days = _int_field(
        step.get("loan_days"), field="loan_days", default=7, minimum=1, maximum=30
    )
    # A loan is a hand-over at the real lender: she must already be standing
    # there (v0.4 Ch.39 §三 出行).  Anywhere else -- and mid-walk especially --
    # is a named refusal, so nothing is ever delivered home by magic.
    presence = _subject_presence_zero_write(root)
    lender_place = _LOAN_HANDOVER_PLACES[source_ring]
    lender_label, return_target, lent_by = _lender_meta(source_ring)
    if presence["known"] and (
        presence["in_transit"] or presence["place_id"] != lender_place
    ):
        raise V08MatterError(
            "NOT_AT_LENDER",
            f"先走到{lender_label}再谈借用：借来的东西得当场交到手上",
            status_code=409,
        )

    # What she borrows comes to her hand, and it goes into a portable container
    # **only if she actually carried one out** (v0.4 Ch.39 §六 出门准备).  Nothing
    # is materialised here: a bag left at home is not a bag in her hand, so
    # "didn't bring a bag" and "brought a bag" are honestly different states.
    #   * a container genuinely with her is used, whichever one it is;
    #   * with none, she simply holds the thing (the existing empty-hand carry);
    #   * naming a container that is not with her is a named refusal -- go back and
    #     fetch it -- and the lender's record stays untouched.
    object_id = _optional_text(step.get("object_id"), max_len=64, field="object_id")
    if object_id is None:
        object_id = f"nb_{source_ring}_{item_id}"

    # Strict zero duplication: the same lender item may be in home custody once.
    for existing_id, existing_obj in (state.get("matter_objects") or {}).items():
        if not isinstance(existing_obj, Mapping) or not _is_active(existing_obj):
            continue
        meta = existing_obj.get("loan_meta")
        if not isinstance(meta, Mapping):
            continue
        if (
            str(meta.get("source_ring") or "") == source_ring
            and str(meta.get("neighborhood_item_id") or "") == item_id
            and str(meta.get("loan_status") or "") == "borrowed"
        ):
            raise V08MatterError(
                "INVALID_TARGET", "this item is already in home custody", status_code=409
            )

    prior = state.get("matter_objects", {}).get(object_id)
    if isinstance(prior, Mapping) and _is_active(prior):
        raise V08MatterError("INVALID_FIELDS", f"object already exists: {object_id}")

    requested_parent = _optional_text(
        step.get("target_parent_id"), max_len=64, field="target_parent_id"
    )
    carried_request = (
        _optional_text(step.get("carry_carrier_id"), max_len=64, field="carry_carrier_id")
        or requested_parent
    )
    carried_now = _carried_portable_carriers_with_subject(
        state, root, lender_place, bag_like_only=False
    )
    container_id: Optional[str] = None
    if carried_request:
        explicit_obj = _object(state, carried_request)
        if carried_request in carried_now:
            container_id = carried_request
        elif (
            isinstance(explicit_obj, Mapping)
            and _is_active(explicit_obj)
            and _object_is_portable_carrier(explicit_obj)
        ):
            # It exists, it is a real carrier -- but it is not with her.  Refuse
            # rather than teleport a bag she left at home.
            raise V08MatterError(
                "CARRIER_NOT_WITH_SUBJECT",
                "那只随身容器没带在身上：先回去拿，或者空手拿着走",
                status_code=409,
            )
        elif isinstance(explicit_obj, Mapping) and _is_active(explicit_obj):
            raise V08MatterError(
                "INVALID_TARGET", "这件东西装不了随身物件，换一个能拎的容器", status_code=409
            )
        # A named carrier that does not exist yet is simply not there: hold it.
    else:
        carried_bags = _carried_portable_carriers_with_subject(
            state, root, lender_place, bag_like_only=True
        )
        if carried_bags:
            container_id = carried_bags[0]

    if container_id is not None:
        carrier_capacity = _target_capacity(state, container_id)
        if carrier_capacity is not None and len(_children_of(state, container_id)) >= int(carrier_capacity):
            raise V08MatterError(
                "CAPACITY_FULL", f"{container_id} 已经装满了，先腾出一点地方", status_code=409
            )
    # ``container_id is None`` means carried in hand: a real state, not a default
    # bag.  The mirror is anchored at the hand-over spot (where she picked it up)
    # so the subject still perceives it; ``carried_on_journey`` -- driven by her
    # real carry list -- is what makes it "with her" from then on.
    carrier_id = container_id
    carrier_created = False
    in_hand = container_id is None
    target_id = container_id if container_id is not None else lender_place

    op_key = _neighborhood_op_key("borrow", source_ring, item_id, target_id or "hand", now_text)
    if source_ring == "shared_shelf":
        command: dict[str, Any] = {
            "action": "shared_shelf_loan",
            "item_id": item_id,
            "operation": "borrow",
            "loan_hours": loan_hours,
            "operation_key": op_key,
        }
    else:
        command = {
            "action": "bookstore_service",
            "service": "borrow_book",
            "book_id": item_id,
            "loan_days": loan_days,
            "operation_key": op_key,
        }
    if carrier_id is not None:
        command["carrier_item_id"] = carrier_id
    # A caller that gates on the lender ledger's own revision (the phone surface
    # offers ``expected_revision`` on every command) hands the check down to the
    # engine that owns that revision, so the compare-and-set stays atomic instead
    # of becoming a read here and a write there.
    if step.get("v04_expected_revision") is not None:
        command["expected_revision"] = _int_field(
            step.get("v04_expected_revision"), field="v04_expected_revision", minimum=0
        )
    outcome = _apply_neighborhood_command(root, command, now_text=now_text)
    result = outcome["result"]
    label = _neighborhood_item_label(outcome["projected"], source_ring, item_id)
    measure_kinds = _neighborhood_item_measure_kinds(outcome["projected"], source_ring, item_id)
    due_at = result.get("due_at")

    target_zone = _zone(state, target_id)
    target_obj = _object(state, target_id)
    visibility = "shared"
    if target_zone is not None and _is_private_zone(target_zone):
        visibility = "private"
    elif _is_private_object(state, target_obj or {}):
        visibility = "private"

    is_book = source_ring == "bookstore"
    loan_meta = {
        "source_ring": source_ring,
        "neighborhood_item_id": item_id,
        "loan_id": result.get("loan_id"),
        "lender_label_cn": lender_label,
        "return_target_id": return_target,
        "due_at": due_at,
        "loan_status": "borrowed",
        "ownership_preserved": True,
        "shopkeeper_received": False,
        "affection_score_coupled": False,
    }
    # The physical copy she carries home reads through the book row's own
    # authorized source.  A shared-shelf tool binds nothing here.
    read_profile = _borrowed_book_use_profile(root, source_ring, item_id)

    objects = state.setdefault("matter_objects", {})
    parent_for_row = target_id if target_id is not None else ""
    if isinstance(prior, dict):
        live = prior
        live.update({
            "label_cn": label,
            "item_kind": "paper" if is_book else "tool",
            "paper_like": is_book,
            "capacity_slots": 0,
            "material_units": 1,
            "parent_id": target_id,
            "held_by": "subject" if in_hand else None,
            "visibility": visibility,
            "lent_by": lent_by,
            "returned_out": False,
            "consumed": False,
            "discarded": False,
            "delivered_to_board": None,
            "loan_meta": copy.deepcopy(loan_meta),
            "measure_kinds": list(measure_kinds),
            "subject_last_seen_parent": target_id,
            "impression_stale": False,
        })
    else:
        live = _object_row(
            object_id,
            label,
            item_kind="paper" if is_book else "tool",
            parent_id=parent_for_row,
            paper_like=is_book,
            visibility=visibility,
            material_units=1,
            measure_kinds=measure_kinds,
        )
        live["parent_id"] = target_id
        live["held_by"] = "subject" if in_hand else None
        live["subject_last_seen_parent"] = target_id
        live["lent_by"] = lent_by
        live["loan_meta"] = copy.deepcopy(loan_meta)
        live["returned_out"] = False
        objects[object_id] = live
    if read_profile is not None:
        # Re-binding keeps any real reading position already on this same copy;
        # ``ensure_use_state`` only fills missing capability state.
        live["use_profile"] = copy.deepcopy(read_profile)
        _general_use.ensure_use_state(live)
    _anchor_object_clocks_if_needed(state, live, now_text=now_text)
    return {
        "op": "BORROW_NEIGHBORHOOD_ITEM",
        "status": "applied",
        "object_id": object_id,
        "label_cn": label,
        "item_kind": live.get("item_kind"),
        "paper_like": bool(live.get("paper_like")),
        "target_parent_id": target_id,
        "carried_via": carrier_id,
        "carried_in": "hand" if in_hand else "container",
        "carrier_created": carrier_created,
        "handover_place_id": lender_place,
        "subject_place_id": presence.get("place_id"),
        "source_ring": source_ring,
        "neighborhood_item_id": item_id,
        "due_at": due_at,
        "loan_meta": copy.deepcopy(loan_meta),
        "reading_available": read_profile is not None,
        "affection_score_coupled": False,
    }


def _apply_receive_bookshop_offcut(
    state: dict[str, Any],
    root: Path | str,
    step: Mapping[str, Any],
    *,
    now_text: str,
) -> dict[str, Any]:
    """Take one free offcut from the open bookshop counter, in person.

    This is not a loan and not a purchase: the v0.4 counter ledger owns the
    finite stock and the in-person hand-over, and exactly one real home object
    mirrors the sheet she actually received.  Closed shop, a body that is not at
    the counter, no remaining stock, or a second ask the same day are named
    refusals with no object and no invented conversation.
    """

    material_id = _optional_text(step.get("material_id"), max_len=64, field="material_id")
    presence = _subject_presence_zero_write(root)
    if presence.get("known") and (
        presence.get("in_transit") or presence.get("place_id") != "bookstore"
    ):
        raise V08MatterError(
            "NOT_AT_COUNTER",
            "先走到营业中的旧书店柜台再问：柜台边的裁余纸只能当面拿",
            status_code=409,
        )

    requested_parent = _optional_text(
        step.get("target_parent_id"), max_len=64, field="target_parent_id"
    )
    carried_request = (
        _optional_text(step.get("carry_carrier_id"), max_len=64, field="carry_carrier_id")
        or requested_parent
    )
    container_id: Optional[str] = None
    if carried_request:
        explicit_obj = _object(state, carried_request)
        if carried_request in _carried_portable_carriers_with_subject(
            state, root, "bookstore", bag_like_only=False
        ):
            container_id = carried_request
        elif (
            isinstance(explicit_obj, Mapping)
            and _is_active(explicit_obj)
            and _object_is_portable_carrier(explicit_obj)
        ):
            raise V08MatterError(
                "CARRIER_NOT_WITH_SUBJECT",
                "那只随身容器没带在身上：先回去拿，或者空手拿着走",
                status_code=409,
            )
        elif isinstance(explicit_obj, Mapping) and _is_active(explicit_obj):
            raise V08MatterError(
                "INVALID_TARGET", "这件东西装不了随身纸片，换一个能拎的容器", status_code=409
            )
    else:
        carried_bags = _carried_portable_carriers_with_subject(
            state, root, "bookstore", bag_like_only=True
        )
        if carried_bags:
            container_id = carried_bags[0]

    if container_id is not None:
        carrier_capacity = _target_capacity(state, container_id)
        if carrier_capacity is not None and len(_children_of(state, container_id)) >= int(carrier_capacity):
            raise V08MatterError(
                "CAPACITY_FULL", f"{container_id} 已经装满了，先腾出一点地方", status_code=409
            )

    target_id = container_id if container_id is not None else "bookstore"
    now_dt = _parse_iso(now_text) or _now()
    local_day = now_dt.astimezone(LOCAL_TZ).date().isoformat()
    op_key = _neighborhood_op_key(
        "offcut", material_id or "declared", target_id or "hand", local_day
    )
    command: dict[str, Any] = {
        "action": "bookstore_service",
        "service": "take_counter_offcut",
        "operation_key": op_key,
    }
    if material_id:
        command["material_id"] = material_id
    if container_id is not None:
        command["carrier_item_id"] = container_id
    if step.get("v04_expected_revision") is not None:
        command["expected_revision"] = _int_field(
            step.get("v04_expected_revision"), field="v04_expected_revision", minimum=0
        )
    outcome = _apply_neighborhood_command(root, command, now_text=now_text)
    result = outcome["result"]
    instance_id = str(result.get("instance_id") or "").strip()
    if not instance_id:
        raise V08MatterError(
            "NEIGHBORHOOD_UNAVAILABLE", "旧书店柜台没有给出可核实的纸片回执"
        )
    label = str(result.get("label_cn") or "裁余的边角纸")[:60]
    prior = _object(state, instance_id)
    if isinstance(prior, Mapping):
        # A retry of the same day's hand-over must reconcile to that one real
        # sheet; it must never conjure a second copy or a second free unit.
        return {
            "op": "RECEIVE_BOOKSHOP_OFFCUT",
            "status": "already_applied",
            "object_id": instance_id,
            "label_cn": label,
            "item_kind": prior.get("item_kind"),
            "paper_like": bool(prior.get("paper_like")),
            "material_units": int(prior.get("material_units") or 1),
            "target_parent_id": prior.get("parent_id"),
            "handover_place_id": "bookstore",
            "handed_to": result.get("handed_to"),
            "handed_by": result.get("handed_by"),
            "remaining_units": int(result.get("remaining_units") or 0),
            "payment_required": False,
            "price_jpy": 0,
            "is_loan": False,
            "due_at": None,
            "relationship_changed": False,
            "debt_created": False,
            "no_new_object": True,
        }

    obj = _object_row(
        instance_id,
        label,
        item_kind="paper",
        parent_id=target_id,
        paper_like=True,
        material_units=1,
    )
    obj["held_by"] = "subject" if container_id is None else None
    obj["subject_last_seen_parent"] = target_id
    # This is a gift, not a loan: no return clock, no wallet, no relationship
    # score.  Keep the source facts on the very same row for honest provenance.
    obj["gift_meta"] = {
        "source_ring": "bookstore",
        "source_place_id": "bookstore",
        "material_id": str(result.get("material_id") or ""),
        "instance_id": instance_id,
        "given_by": str(result.get("handed_by") or ""),
        "given_to": str(result.get("handed_to") or "subject"),
        "given_at": now_text,
        "handover_place_id": "bookstore",
        "handover_kind": "in_person_at_public_counter",
        "payment_required": False,
        "price_jpy": 0,
        "is_loan": False,
        "due_at": None,
        "relationship_changed": False,
        "debt_created": False,
    }
    obj["placed_at"] = now_text
    obj["last_thermal_at"] = now_text
    obj["last_moisture_at"] = now_text
    obj["state_clock_iso"] = now_text
    state["matter_objects"][instance_id] = obj
    _anchor_object_clocks_if_needed(state, obj, now_text=now_text)
    return {
        "op": "RECEIVE_BOOKSHOP_OFFCUT",
        "status": "applied",
        "object_id": instance_id,
        "label_cn": label,
        "item_kind": "paper",
        "paper_like": True,
        "material_units": 1,
        "target_parent_id": target_id,
        "carried_in": "hand" if container_id is None else "container",
        "carried_via": container_id,
        "handover_place_id": "bookstore",
        "handed_to": result.get("handed_to"),
        "handed_by": result.get("handed_by"),
        "remaining_units": int(result.get("remaining_units") or 0),
        "payment_required": False,
        "price_jpy": 0,
        "is_loan": False,
        "due_at": None,
        "relationship_changed": False,
        "debt_created": False,
        "no_new_object": False,
        "gift_meta": copy.deepcopy(obj["gift_meta"]),
    }


def _materialize_return_box_zone(
    state: dict[str, Any], box_spec: Mapping[str, Any]
) -> dict[str, Any]:
    """Ensure the declared return handoff box exists as a shared container zone."""
    box_id = str(box_spec.get("box_id") or "").strip()
    zones = state.setdefault("zones", {})
    existing = zones.get(box_id)
    cap = int(box_spec.get("capacity_slots") if box_spec.get("capacity_slots") is not None else 4)
    if isinstance(existing, dict):
        existing["capacity_slots"] = cap
        existing["from_custom_world"] = True
        existing["return_handoff"] = copy.deepcopy(dict(box_spec))
        return existing
    row = _zone_row(
        box_id,
        str(box_spec.get("label_cn") or box_id)[:40],
        ambient_zone="room",
        water_source=False,
        capacity_slots=cap,
        visibility="shared",
    )
    row["from_custom_world"] = True
    row["return_handoff"] = copy.deepcopy(dict(box_spec))
    zones[box_id] = row
    return row


def _box_occupied_ids(
    state: Mapping[str, Any], root: Path | str, box_id: str
) -> list[str]:
    """Current physical + unmirrored pending occupants of ``box_id``."""
    ids = list(_children_of(state, box_id))
    seen_item_ids: set[str] = set()
    objs = state.get("matter_objects") if isinstance(state.get("matter_objects"), Mapping) else {}
    for oid in ids:
        row = objs.get(oid) if isinstance(objs, Mapping) else None
        meta = row.get("loan_meta") if isinstance(row, Mapping) and isinstance(row.get("loan_meta"), Mapping) else {}
        if meta.get("neighborhood_item_id"):
            seen_item_ids.add(str(meta["neighborhood_item_id"]))

    v04_path = Path(root) / "world" / "v04_neighborhood_state.json"
    v04_doc = _read_json_zero_write(v04_path)
    if isinstance(v04_doc, Mapping):
        pl = v04_doc.get("public_life") if isinstance(v04_doc.get("public_life"), Mapping) else {}
        books = ((pl.get("bookstore") or {}).get("books")) if isinstance(pl.get("bookstore"), Mapping) else {}
        shelf = ((pl.get("shared_shelf") or {}).get("items")) if isinstance(pl.get("shared_shelf"), Mapping) else {}
        for ring, coll in (("bookstore", books), ("shared_shelf", shelf)):
            if not isinstance(coll, Mapping):
                continue
            for item_id, row in coll.items():
                if not isinstance(row, Mapping) or str(row.get("status") or "") != "return_box_pending":
                    continue
                assigned = str(row.get("return_box_id") or row.get("holder") or "").strip()
                if assigned == box_id and str(item_id) not in seen_item_ids:
                    ids.append(f"nb_{ring}_{item_id}")
    return ids


def _carried_or_present_for_return(
    state: Mapping[str, Any],
    root: Path | str,
    object_id: str,
    live: Mapping[str, Any],
    presence: Mapping[str, Any],
    allowed_places: Sequence[str],
) -> bool:
    if not presence.get("known"):
        return True
    location = _derive_effective_location_readonly(
        object_id,
        state.get("matter_objects") or {},
        zones_by_id=state.get("zones") or {},
        perspective="actual",
        journey_doc=_read_neighborhood_journey_zero_write(root),
    )
    if location.get("carried_on_journey"):
        return True
    eff_place = str(location.get("effective_place_id") or "").strip()
    if (
        not live.get("returned_out")
        and live.get("held_by") == "subject"
        and eff_place in allowed_places
        and presence.get("place_id") in allowed_places
    ):
        return True
    return False


def _apply_return_borrowed_item(
    state: dict[str, Any],
    root: Path | str,
    step: Mapping[str, Any],
    *,
    now_text: str,
) -> dict[str, Any]:
    """Return one borrowed real item directly or into a declared return handoff box."""

    object_id = _text(step.get("object_id"), min_len=1, max_len=64, field="object_id")
    exp_v08 = (
        _int_field(step.get("expected_v08_revision"), field="expected_v08_revision", minimum=0)
        if step.get("expected_v08_revision") is not None
        else None
    )
    if exp_v08 is not None and int(state.get("revision") or 0) != exp_v08:
        raise V08MatterError(
            "STALE_RETURN_OBSERVATION",
            "观察之后世界物件状态已发生变化，先前生成的投递已过期",
            status_code=409,
        )
    exp_res_avail = (
        _strict_bool(step.get("expected_resident_available"), field="expected_resident_available")
        if step.get("expected_resident_available") is not None
        else None
    )

    obj = _object(state, object_id)
    if obj is None:
        raise V08MatterError("OBJECT_NOT_FOUND", f"unknown object: {object_id}")
    meta = obj.get("loan_meta")
    if not _is_active(obj):
        if isinstance(meta, Mapping):
            raise V08MatterError("NOT_A_LOAN_ITEM", "this borrowed item is not currently active", status_code=409)
        raise V08MatterError("OBJECT_NOT_FOUND", f"unknown object: {object_id}")
    if not isinstance(meta, Mapping) or str(meta.get("loan_status") or "") != "borrowed":
        raise V08MatterError("NOT_A_LOAN_ITEM", "this object is not a borrowed item", status_code=409)
    source_ring = str(meta.get("source_ring") or "")
    if source_ring not in _LOAN_SOURCE_RINGS:
        raise V08MatterError("NOT_A_LOAN_ITEM", "unknown lender for this borrowed item", status_code=409)
    if _children_of(state, object_id) or _assembled_parts_of(state, object_id):
        raise V08MatterError("CONTAINER_NOT_EMPTY", "empty the borrowed thing before returning it")

    via_return_box = (
        _strict_bool(step.get("via_return_box"), field="via_return_box")
        if step.get("via_return_box") is not None
        else False
    )
    return_box_id = _optional_text(step.get("return_box_id"), max_len=64, field="return_box_id")
    return_location = _optional_text(step.get("return_location"), max_len=48, field="return_location")
    nb_id = str(meta.get("neighborhood_item_id") or "")

    nb_mod = _neighborhood()
    boxes = (
        nb_mod.read_return_handoff_boxes_zero_write(root)
        if nb_mod is not None and callable(getattr(nb_mod, "read_return_handoff_boxes_zero_write", None))
        else []
    )
    if return_location is not None:
        valid_locs = {"porch", "bookstore"} | {
            p for b in boxes for p in (b.get("reachable_places") or ())
        }
        if return_location not in valid_locs:
            raise V08MatterError("INVALID_FIELDS", "return_location must be a known return place")

    presence = _subject_presence_zero_write(root)
    avail_info = (
        nb_mod.recipient_availability_zero_write(root, source_ring=source_ring, now_iso=now_text)
        if nb_mod is not None and callable(getattr(nb_mod, "recipient_availability_zero_write", None))
        else {"available_now": True}
    )
    resident_available_now = bool(avail_info.get("available_now"))
    if exp_res_avail is not None and exp_res_avail != resident_available_now:
        raise V08MatterError(
            "STALE_RETURN_OBSERVATION",
            "居民营业或接待状态已变化，投递前请重新确认当前状态",
            status_code=409,
        )

    target_box: Optional[dict[str, Any]] = None
    if return_box_id is not None:
        target_box = next((b for b in boxes if b["box_id"] == return_box_id), None)
        if target_box is None:
            raise V08MatterError(
                "RETURN_BOX_NOT_FOUND",
                f"未找到世界配置中声明的归还箱：{return_box_id}",
                status_code=404,
            )
    elif boxes and (via_return_box or return_location == "porch" or (source_ring == "bookstore" and not resident_available_now)):
        accepting = [b for b in boxes if nb_mod._box_accepts_loan(b, source_ring=source_ring)]
        cur_p = str(presence.get("place_id") or "").strip()
        if presence.get("known") and not presence.get("in_transit") and cur_p:
            at_here_match = [b for b in accepting if cur_p in (b.get("reachable_places") or ())]
            if at_here_match:
                target_box = at_here_match[0]
            elif via_return_box:
                at_here_any = [b for b in boxes if cur_p in (b.get("reachable_places") or ())]
                if at_here_any and not accepting:
                    target_box = at_here_any[0]
        if target_box is None and accepting:
            target_box = accepting[0]
        elif target_box is None and via_return_box and boxes:
            target_box = boxes[0]

    if target_box is not None:
        if not nb_mod._box_accepts_loan(target_box, source_ring=source_ring):
            raise V08MatterError(
                "WRONG_RETURN_RECIPIENT",
                f"「{target_box['label_cn']}」不是该借出方的接收交接点",
                status_code=409,
            )
        if return_box_id is not None and bool(target_box.get("after_hours_only", True)) and resident_available_now:
            raise V08MatterError(
                "RESIDENT_CURRENTLY_AVAILABLE",
                "居民当前在场营业，请直接柜台归还而非投入打烊归还箱",
                status_code=409,
            )
        if (not resident_available_now) and (not bool(target_box.get("accessible_when_closed", True))):
            raise V08MatterError(
                "UNREACHABLE_RETURN_BOX",
                f"「{target_box['label_cn']}」打烊期间不可到达",
                status_code=409,
            )
        allowed_places = tuple(target_box.get("reachable_places") or ())
        if presence["known"] and (
            presence["in_transit"] or presence["place_id"] not in allowed_places
        ):
            raise V08MatterError(
                "UNREACHABLE_RETURN_BOX",
                f"你此刻不在「{target_box['label_cn']}」附近，够不到归还箱",
                status_code=409,
            )
        if not _carried_or_present_for_return(state, root, object_id, obj, presence, allowed_places):
            raise V08MatterError(
                "NOT_CARRIED",
                "这件借来的东西还在家里，先随身带上再来归还",
                status_code=409,
            )
        occ_ids = _box_occupied_ids(state, root, target_box["box_id"])
        cap = int(target_box["capacity_slots"])
        if len(occ_ids) >= cap:
            raise V08MatterError(
                "CAPACITY_FULL",
                f"「{target_box['label_cn']}」已经装满了（{len(occ_ids)}/{cap}）",
                status_code=409,
            )
        effective_box_mode = True
        eff_ret_loc = str(target_box.get("v04_place_id") or return_location or "bookstore")
    else:
        effective_box_mode = False
        return_places = _LOAN_RETURN_PLACES[source_ring]
        if presence["known"] and (
            presence["in_transit"] or presence["place_id"] not in return_places
        ):
            raise V08MatterError(
                "NOT_AT_LENDER",
                "先走到能交还的地方：途中不能把借来的东西提前放回架上",
                status_code=409,
            )
        if presence["known"] and not _carried_or_present_for_return(
            state, root, object_id, obj, presence, tuple(return_places)
        ):
            raise V08MatterError(
                "NOT_CARRIED",
                "这件借来的东西还在家里，先随身带上再出门归还",
                status_code=409,
            )
        eff_ret_loc = return_location or ("bookstore" if source_ring == "bookstore" else "street_corner")

    op_key = _neighborhood_op_key(
        "return",
        source_ring,
        nb_id,
        object_id,
        bool(via_return_box or effective_box_mode),
        target_box["box_id"] if target_box is not None else eff_ret_loc,
        now_text,
    )
    if source_ring == "shared_shelf":
        command: dict[str, Any] = {
            "action": "shared_shelf_loan",
            "item_id": nb_id,
            "operation": "return",
            "operation_key": op_key,
        }
        if target_box is not None:
            command["via_return_box"] = True
            command["return_box_id"] = target_box["box_id"]
    else:
        command = {
            "action": "bookstore_service",
            "service": "return_book",
            "book_id": nb_id,
            "via_return_box": bool(via_return_box or effective_box_mode),
            "return_location": eff_ret_loc,
            "operation_key": op_key,
        }
        if target_box is not None:
            command["return_box_id"] = target_box["box_id"]
    if step.get("v04_expected_revision") is not None:
        command["expected_revision"] = _int_field(
            step.get("v04_expected_revision"), field="v04_expected_revision", minimum=0
        )
    outcome = _apply_neighborhood_command(root, command, now_text=now_text)
    result = outcome["result"]

    receipt_kind = result.get("return_receipt_kind")
    pending = str(receipt_kind or "") == "return_box_pending"
    shopkeeper_received = bool(result.get("shopkeeper_received", False))
    if pending or via_return_box or effective_box_mode or return_location == "porch":
        shopkeeper_received = False
    loan_status = "return_box_pending" if pending else "returned_received"

    live = state["matter_objects"].get(object_id)
    if not isinstance(live, dict):
        raise V08MatterError("OBJECT_NOT_FOUND", f"unknown object: {object_id}")
    updated_meta = copy.deepcopy(dict(meta))
    updated_meta.update({
        "loan_status": loan_status,
        "shopkeeper_received": shopkeeper_received,
        "return_receipt_kind": receipt_kind,
        "returned_at": now_text,
        "returned_via_return_box": bool(via_return_box or effective_box_mode),
        "return_location": eff_ret_loc if source_ring == "bookstore" or effective_box_mode else None,
        "return_box_id": target_box["box_id"] if (target_box is not None and pending) else None,
        "recipient_id": target_box.get("recipient_id") if target_box is not None else None,
    })
    live["loan_meta"] = updated_meta

    if pending and target_box is not None:
        # Place the genuine borrowed object physically inside the declared box zone
        # so capacity and custody remain single-authority facts until resident intake.
        _materialize_return_box_zone(state, target_box)
        box_id = str(target_box["box_id"])
        live["returned_out"] = False
        live["parent_id"] = box_id
        live["held_by"] = None
        live["subject_last_seen_parent"] = box_id
        live["impression_stale"] = False
        live["state_clock_iso"] = now_text
        occ_after = len(_children_of(state, box_id))
        return {
            "op": "RETURN_BORROWED_ITEM",
            "status": "applied",
            "object_id": object_id,
            "source_ring": source_ring,
            "neighborhood_item_id": nb_id,
            "loan_status": loan_status,
            "return_receipt_kind": receipt_kind,
            "shopkeeper_received": False,
            "via_return_box": True,
            "return_box_id": box_id,
            "parent_id": box_id,
            "returned_out": False,
            "capacity_slots": int(target_box["capacity_slots"]),
            "box_occupancy_after": occ_after,
            "handover_place_id": presence.get("place_id") or eff_ret_loc,
            "affection_score_coupled": False,
        }

    live["returned_out"] = True
    live["parent_id"] = None
    live["held_by"] = None
    live["subject_last_seen_parent"] = None
    live["impression_stale"] = False
    return {
        "op": "RETURN_BORROWED_ITEM",
        "status": "applied",
        "object_id": object_id,
        "source_ring": source_ring,
        "neighborhood_item_id": nb_id,
        "loan_status": loan_status,
        "return_receipt_kind": receipt_kind,
        "shopkeeper_received": shopkeeper_received,
        "via_return_box": bool(via_return_box),
        "returned_out": True,
        "handover_place_id": presence.get("place_id"),
        "affection_score_coupled": False,
    }


@_write_locked
def process_return_handoff_boxes(
    root: Path | str,
    *,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Resident intake of eligible ``return_box_pending`` objects when available/open.

    Idempotent across ticks & restarts: only pending items whose recipient is
    currently available settle once across both owners, freeing their box slots
    without duplicating or losing the physical object.
    """
    now_dt, now_text = _resolve_now(now_iso)
    nb_mod = _neighborhood()
    if nb_mod is None:
        return {
            "ok": True,
            "changed": False,
            "received_count": 0,
            "received": [],
            "observed_at": now_text,
            "llm_calls": 0,
        }
    if not _state_file_exists(root):
        v04_res = nb_mod.process_pending_return_boxes_v04(root, now_iso=now_text)
        rec = list(v04_res.get("received") or [])
        return {
            "ok": True,
            "changed": bool(rec),
            "received_count": len(rec),
            "received": rec,
            "observed_at": now_text,
            "llm_calls": 0,
        }

    state = _load_for_write(root)
    boxes_by_id = {b["box_id"]: b for b in nb_mod.read_return_handoff_boxes_zero_write(root)}
    objects = state.get("matter_objects") if isinstance(state.get("matter_objects"), dict) else {}

    eligible: list[tuple[str, dict[str, Any], str, str, str, str]] = []
    for oid in sorted(objects):
        obj = objects[oid]
        if not isinstance(obj, dict) or obj.get("discarded") or obj.get("consumed"):
            continue
        if obj.get("returned_out"):
            continue
        meta = obj.get("loan_meta")
        if not isinstance(meta, Mapping) or str(meta.get("loan_status") or "") != "return_box_pending":
            continue
        source_ring = str(meta.get("source_ring") or "").strip()
        nb_id = str(meta.get("neighborhood_item_id") or "").strip()
        if not source_ring or not nb_id:
            continue
        box_id = str(meta.get("return_box_id") or obj.get("parent_id") or "").strip()
        box_spec = boxes_by_id.get(box_id) or {}
        rec_id = str(meta.get("recipient_id") or box_spec.get("recipient_id") or "").strip()
        avail = nb_mod.recipient_availability_zero_write(
            root, source_ring=source_ring, recipient_id=rec_id, now_iso=now_text
        )
        if not avail.get("available_now"):
            continue
        returned_at = str(meta.get("returned_at") or "")
        eligible.append((oid, obj, source_ring, nb_id, box_id, returned_at))

    # Also let unmirrored v04-only pending rows settle cleanly if any exist.
    v04_res = nb_mod.process_pending_return_boxes_v04(
        root,
        target_items=[(item[2], item[3]) for item in eligible] if eligible else None,
        operation_key=(
            _neighborhood_op_key(
                "box_intake",
                *[(i[0], i[4], i[5]) for i in eligible],
            )
            if eligible
            else None
        ),
        now_iso=now_text,
    )
    v04_settled_pairs: set[tuple[str, str]] = set()
    for row in v04_res.get("received") or ():
        if isinstance(row, Mapping):
            v04_settled_pairs.add((str(row.get("source_ring") or ""), str(row.get("item_id") or "")))
    for row in v04_res.get("already_received") or ():
        if isinstance(row, Mapping):
            v04_settled_pairs.add((str(row.get("source_ring") or ""), str(row.get("item_id") or "")))

    settled_objects: list[dict[str, Any]] = []
    for oid, obj, source_ring, nb_id, box_id, _ret_at in eligible:
        if (source_ring, nb_id) not in v04_settled_pairs:
            continue
        obj["returned_out"] = True
        obj["parent_id"] = None
        obj["held_by"] = None
        obj["subject_last_seen_parent"] = None
        obj["impression_stale"] = False
        obj["state_clock_iso"] = now_text
        updated_meta = copy.deepcopy(dict(obj.get("loan_meta") or {}))
        receipt_kind = "shopkeeper_received" if source_ring == "bookstore" else "resident_received"
        updated_meta.update({
            "loan_status": "returned_received",
            "shopkeeper_received": True,
            "return_receipt_kind": receipt_kind,
            "received_at": now_text,
            "received_from_return_box_id": box_id or None,
        })
        obj["loan_meta"] = updated_meta
        settled_objects.append({
            "object_id": oid,
            "source_ring": source_ring,
            "item_id": nb_id,
            "return_box_id": box_id or None,
            "loan_status": "returned_received",
            "shopkeeper_received": True,
            "received_at": now_text,
        })

    if settled_objects:
        _commit(root, state, now_text)
        return {
            "ok": True,
            "changed": True,
            "received_count": len(settled_objects),
            "received": settled_objects,
            "revision": int(state.get("revision") or 0),
            "observed_at": now_text,
            "llm_calls": 0,
        }

    unmirrored = list(v04_res.get("received") or [])
    return {
        "ok": True,
        "changed": bool(unmirrored),
        "received_count": len(unmirrored),
        "received": unmirrored,
        "revision": int(state.get("revision") or 0),
        "observed_at": now_text,
        "llm_calls": 0,
    }


def _apply_deliver_card_to_public_board(
    state: dict[str, Any],
    root: Path | str,
    step: Mapping[str, Any],
    *,
    now_text: str,
) -> dict[str, Any]:
    """Deliver one real physical card to a public board; no private draft is read."""

    object_id = _text(step.get("object_id"), min_len=1, max_len=64, field="object_id")
    target_board = _choice(
        step.get("target_board"), _PUBLIC_BOARDS, field="target_board", default="public_notice_board"
    )
    obj = _object(state, object_id)
    if obj is None or not _is_active(obj):
        raise V08MatterError("OBJECT_NOT_FOUND", f"unknown object: {object_id}")
    if not (bool(obj.get("paper_like")) or str(obj.get("item_kind")) in ("paper", "keepsake")):
        raise V08MatterError("INVALID_TARGET", "only a real paper card can go on a public board")

    # Read ONLY the physical card text: a frozen transcription snapshot if present,
    # else the inscription actually written on the card.  Never a private draft file.
    source = obj.get("transcribed_source")
    source = source if isinstance(source, Mapping) else {}
    excerpt = source.get("snapshot_excerpt_cn")
    if not isinstance(excerpt, str) or not excerpt.strip():
        excerpt = obj.get("inscribed_text_cn")
    if not isinstance(excerpt, str) or not excerpt.strip():
        raise V08MatterError(
            "CARD_NOT_INSCRIBED", "the card carries no written text to display", status_code=409
        )
    excerpt = excerpt.strip()
    version_id = source.get("version_id")
    label = _public_label(obj)
    body = excerpt
    if isinstance(version_id, str) and version_id.strip():
        body = f"{excerpt}\n\n（草稿版本 {version_id.strip()}）"

    op_key = _neighborhood_op_key("deliver_card", object_id, target_board, now_text)
    command = {
        "action": "post_public_notice",
        "title": label[:100],
        "body": body[:600],
        "operation_key": op_key,
    }
    outcome = _apply_neighborhood_command(root, command, now_text=now_text)
    result = outcome["result"]

    live = state["matter_objects"].get(object_id)
    if not isinstance(live, dict):
        raise V08MatterError("OBJECT_NOT_FOUND", f"unknown object: {object_id}")
    live["returned_out"] = True
    live["parent_id"] = None
    live["subject_last_seen_parent"] = None
    live["impression_stale"] = False
    live["delivered_to_board"] = target_board
    return {
        "op": "DELIVER_CARD_TO_PUBLIC_BOARD",
        "status": "applied",
        "object_id": object_id,
        "target_board": target_board,
        "notice_id": result.get("notice_id"),
        "snapshot_excerpt_cn": excerpt,
        "version_id": version_id if isinstance(version_id, str) else None,
        "private_draft_exposed": False,
        "returned_out": True,
        "affection_score_coupled": False,
    }


@_write_locked
def request_loan_extension(
    root: Path | str,
    payload: Mapping[str, Any],
    *,
    actor_side: str = "subject",
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Ask the existing lender owner; a request does not move the due date or custody."""

    if actor_side != "subject":
        raise V08MatterError("FORBIDDEN_ACTOR_SIDE", "loan extension is the subject's own act")
    body = _require_mapping(payload)
    _assert_no_identity_keys(body)
    object_id = _text(body.get("object_id"), min_len=1, max_len=64, field="object_id")
    extra_hours = _int_field(
        body.get("extra_hours"), field="extra_hours", default=24, minimum=1, maximum=168
    )
    note_cn = _optional_text(body.get("note_cn"), max_len=200, field="note_cn")

    now_dt, now_text = _resolve_now(now_iso)
    del now_dt
    state = _load_for_write(root)
    obj = _object(state, object_id)
    if obj is None or not _is_active(obj):
        raise V08MatterError("OBJECT_NOT_FOUND", f"unknown object: {object_id}")
    meta = obj.get("loan_meta")
    if not isinstance(meta, Mapping) or str(meta.get("loan_status") or "") != "borrowed":
        raise V08MatterError("NOT_A_LOAN_ITEM", "this object is not a borrowed item", status_code=409)
    source_ring = str(meta.get("source_ring") or "")
    if source_ring != "shared_shelf":
        raise V08MatterError(
            "LOAN_EXTENSION_UNSUPPORTED",
            "only a shared-shelf loan can be extended here",
            status_code=409,
        )
    nb_id = str(meta.get("neighborhood_item_id") or "")
    op_key = _neighborhood_op_key("extend", nb_id, object_id, extra_hours, now_text)
    command = {
        "action": "shared_shelf_loan",
        "item_id": nb_id,
        "operation": "request_extension",
        "extra_hours": extra_hours,
        "operation_key": op_key,
    }
    if note_cn:
        command["reason"] = note_cn
    if meta.get("loan_id"):
        command["loan_id"] = meta["loan_id"]
    outcome = _apply_neighborhood_command(root, command, now_text=now_text)
    result = outcome["result"]

    # Nothing physical happened.  Both read surfaces derive dates/status from
    # that same lender row; do not commit a second request or matter revision.
    return {
        "status": outcome["status_label"],
        "action": "request_loan_extension",
        "object_id": object_id,
        "source_ring": source_ring,
        "request_id": result.get("request_id"),
        "due_at": result.get("due_at"),
        "extension_count": int(result.get("extension_count") or 0),
        "extension_status": result.get("extension_status"),
        "affection_score_coupled": False,
        "llm_calls": 0,
    }


def _reach_object_ids(step: Mapping[str, Any]) -> list[str]:
    """Object ids the subject's step physically needs to touch.

    Looking (``OBSERVE_OBJECT``) is intentionally absent: searching a place is how
    she discovers where something actually went.
    """

    op = str(step.get("op") or "").strip().upper()
    fields = _REACH_OBJECT_FIELDS.get(op)
    if not fields:
        return []
    ids: list[str] = []
    for field_name in fields:
        value = step.get(field_name)
        if isinstance(value, (list, tuple)):
            ids.extend(str(item) for item in value if item)
        elif value:
            ids.append(str(value))
    return ids


def _subject_reach_guard(state: dict[str, Any], root: Path | str, step: Mapping[str, Any]) -> None:
    """A reach only finds matter that is still where the subject believes it is.

    Raises a 409 ``OBJECT_NOT_AT_EXPECTED_SPOT`` that names *only* the believed
    spot (or the bare fact that she is not there).  The real ``parent_id`` never
    enters the reason, message or receipt.
    """

    op = str(step.get("op") or "").strip().upper()
    for object_id in _reach_object_ids(step):
        live = state.get("matter_objects", {}).get(object_id)
        if not isinstance(live, dict) or not _is_active(live):
            continue
        # Distance first: standing in the bookshop cannot reach the flat, and a
        # thing she is not even near was never actually searched.  This is a
        # plain refusal with no belief change -- not a witnessable miss.
        # ``SPLIT_MATERIAL`` keeps its own, more specific presence refusal so
        # its existing receipt ("she is not home") is unchanged.
        if op != "SPLIT_MATERIAL":
            block = _subject_presence_gate(state, root, object_id)
            if block == "not_here":
                label = _public_label(live)
                raise V08MatterError(
                    "OBJECT_NOT_AT_EXPECTED_SPOT",
                    f"你人不在那儿，隔着一段路，够不着「{label}」",
                )
        believed = live.get("subject_last_seen_parent")
        if bool(live.get("not_at_believed_spot")) or str(believed) == SUBJECT_MISSING_SPOT:
            label = _public_label(live)
            raise V08MatterError(
                "OBJECT_NOT_AT_EXPECTED_SPOT",
                f"你伸手去拿「{label}」，可那里没有它——不在你以为的位置",
            )
        if bool(live.get("impression_stale")) and believed:
            spot, label = _record_subject_reach_miss(state, object_id, believed)
            raise V08MatterError(
                "OBJECT_NOT_AT_EXPECTED_SPOT",
                f"你伸手去拿「{label}」，{spot}那里没有它——不在你以为的位置",
            )
        if _object_is_hidden_from_subject(state.get("matter_objects") or {}, object_id):
            label = _public_label(live)
            raise V08MatterError(
                "OBJECT_NOT_AT_EXPECTED_SPOT",
                f"你伸手去拿「{label}」，可那里没有它——不在你以为的位置",
            )
        # A shut lid is a physical stop, not knowledge: the thing can be right
        # there inside it and her hand still will not pass through.  Opening it is
        # her own real action, and only after that does reaching work again.
        if _object_obscured_by_container(state.get("matter_objects") or {}, object_id):
            label = _public_label(live)
            raise V08MatterError(
                "OBJECT_NOT_AT_EXPECTED_SPOT",
                f"你伸手去拿「{label}」，可那里没有它——不在你以为的位置",
            )


def _apply_cover_with_plate_lid(
    state: dict[str, Any],
    root: Path | str,
    step: Mapping[str, Any],
    *,
    now_text: str,
) -> dict[str, Any]:
    """Ch.114: Invert a plate lid over a hot/warm soup/bowl to halve its cooling rate."""
    obj = _ensure_object(state, root, step.get("object_id"), actor_side="subject", now_text=now_text)
    object_id = str(obj["object_id"])
    live = state["matter_objects"][object_id]
    if step.get("plate_lid_covered") is not None:
        covered = _strict_bool(step.get("plate_lid_covered"), field="plate_lid_covered")
    elif step.get("covered") is not None:
        covered = _strict_bool(step.get("covered"), field="covered")
    else:
        covered = True

    lid_object_id = _optional_text(step.get("lid_object_id"), max_len=64, field="lid_object_id")
    if lid_object_id is not None:
        lid_obj = _ensure_object(state, root, lid_object_id, actor_side="subject", now_text=now_text)
        if str(lid_obj.get("object_id") or "") == object_id:
            raise V08MatterError("INVALID_TARGET", "lid_object_id must differ from object_id")

    live["plate_lid_covered"] = covered
    if lid_object_id is not None:
        live["plate_lid_object_id"] = lid_object_id if covered else None
    elif not covered:
        live.pop("plate_lid_object_id", None)
    live["state_clock_iso"] = now_text
    _refresh_subject_belief(live)
    eff_cool = _effective_cool_minutes(state, live, env=None, zone_id=_zone_id_for(state, live))
    return {
        "op": "COVER_WITH_PLATE_LID",
        "status": "applied",
        "object_id": object_id,
        "plate_lid_covered": covered,
        "lid_object_id": lid_object_id if covered else None,
        "cooling_rate_multiplier": 0.5 if covered else 1.0,
        "effective_cool_minutes": eff_cool,
    }


def _apply_primitive(
    state: dict[str, Any],
    root: Path | str,
    step: Mapping[str, Any],
    *,
    now_text: str,
    now_dt: datetime,
    default_visibility: Optional[str],
    step_index: int = 0,
    act_seq: int = 0,
    pending_reliefs_out: Optional[list[dict[str, Any]]] = None,
    work_source_resolver=None,
) -> dict[str, Any]:
    if not isinstance(step, Mapping):
        raise V08MatterError("INVALID_FIELDS", "each step must be an object")
    _assert_no_identity_keys(step)
    op = str(step.get("op") or "").strip().upper()
    if op not in OPEN_PRIMITIVES:
        raise V08MatterError("INVALID_FIELDS", "op must be one of the open primitives")
    if op == "PLACE_OR_MOVE":
        return _apply_place_or_move(state, root, step, now_text=now_text)
    if op == "MOVE_OBJECT":
        return _apply_place_or_move(state, root, step, now_text=now_text, op="MOVE_OBJECT")
    if op == "PLACE_INSIDE":
        return _apply_place_or_move(
            state, root, step, now_text=now_text, default_relation="inside", op="PLACE_INSIDE"
        )
    if op == "ATTACH_NOTE":
        return _apply_place_or_move(
            state, root, step, now_text=now_text, default_relation="attached_to", op="ATTACH_NOTE"
        )
    if op == "TAKE_OBJECT":
        return _apply_take_object(state, root, step, now_text=now_text)
    if op == "ARRANGE_OBJECTS":
        return _apply_arrange_objects(state, root, step, now_text=now_text)
    if op == "NOTE_ASSOCIATION":
        return _apply_note_association(state, root, step, now_text=now_text)
    if op == "NAME_PERSONAL_CORNER":
        return _apply_name_personal_corner(state, root, step, now_text=now_text)
    if op == "INTRODUCE_ITEM":
        return _apply_introduce_item(
            state, root, step, now_text=now_text, now_dt=now_dt,
            default_visibility=default_visibility,
        )
    if op == "TRANSFORM_CREATE":
        return _apply_transform_create(state, root, step, now_text=now_text, now_dt=now_dt)
    if op == "CONSUME_PORTION":
        return _apply_consume_portion(
            state,
            root,
            step,
            now_text=now_text,
            now_dt=now_dt,
            step_index=step_index,
            act_seq=act_seq,
            pending_reliefs_out=pending_reliefs_out,
        )
    if op == "USE_OBJECT":
        return _apply_use_object(
            state,
            root,
            step,
            now_text=now_text,
            now_dt=now_dt,
            step_index=step_index,
            act_seq=act_seq,
            pending_reliefs_out=pending_reliefs_out,
        )
    if op == "TRANSFER_RESOURCE":
        return _apply_transfer_resource(state, root, step, actor_side="subject", now_text=now_text)
    if op == "CLEAN_SURFACE_OR_VESSEL":
        return _apply_clean(state, root, step, now_text=now_text)
    if op == "DISCARD_ITEM":
        return _apply_discard(state, root, step, now_text=now_text)
    if op == "SPLIT_MATERIAL":
        return _apply_split_material(state, root, step, now_text=now_text)
    if op == "ASSEMBLE_OR_DETACH_PART":
        return _apply_assemble_or_detach_part(state, root, step, now_text=now_text)
    if op == "CHECK_PART_FIT":
        return _apply_check_part_fit(state, root, step, now_text=now_text)
    if op == "TRANSCRIBE_TO_PAPER":
        return _apply_transcribe_to_paper(state, root, step, now_text=now_text, work_source_resolver=work_source_resolver)
    if op == "PATCH_OR_REPAIR":
        return _apply_patch_or_repair(state, root, step, now_text=now_text)
    if op == "BORROW_NEIGHBORHOOD_ITEM":
        return _apply_borrow_neighborhood_item(state, root, step, now_text=now_text)
    if op == "RETURN_BORROWED_ITEM":
        return _apply_return_borrowed_item(state, root, step, now_text=now_text)
    if op == "DELIVER_CARD_TO_PUBLIC_BOARD":
        return _apply_deliver_card_to_public_board(state, root, step, now_text=now_text)
    if op == "RECEIVE_BOOKSHOP_OFFCUT":
        return _apply_receive_bookshop_offcut(state, root, step, now_text=now_text)
    if op == "PACK_FOR_OUTING":
        return _apply_pack_for_outing(state, root, step, now_text=now_text)
    if op == "COVER_WITH_PLATE_LID":
        return _apply_cover_with_plate_lid(state, root, step, now_text=now_text)
    if op == "READ_INSCRIBED_NOTE":
        return _apply_read_inscribed_note(state, root, step, now_text=now_text)
    return _apply_observe(state, root, step, now_text=now_text)


# ---------------------------------------------------------------------------
# Open multi-step composer
# ---------------------------------------------------------------------------


def compose_open_act(
    root: Path | str,
    payload: Mapping[str, Any],
    *,
    actor_side: str = "subject",
    now_iso: Optional[str] = None,
    work_source_resolver=None,
) -> dict[str, Any]:
    """Compose 1..6 open primitives into one honest multi-step act.

    The whole read->validate->mutate->bump->receipt->write transaction runs under
    one exclusive state lock, so two writers can never interleave a stale read
    with a fresh commit.
    """

    with state_file_lock(state_path(root)):
        return _compose_open_act_locked(
            root, payload, actor_side=actor_side, now_iso=now_iso, work_source_resolver=work_source_resolver
        )


def _compose_open_act_locked(
    root: Path | str,
    payload: Mapping[str, Any],
    *,
    actor_side: str = "subject",
    now_iso: Optional[str] = None,
    work_source_resolver=None,
    _continuation=None,
    _operation_fingerprint=None,
) -> dict[str, Any]:
    """Compose 1..6 open primitives into one honest multi-step act.

    On a later blocked step the already-landed prefix is kept and the receipt is
    ``partially_applied`` -- the full set is never faked.
    """

    if actor_side != "subject":
        raise V08MatterError("FORBIDDEN_ACTOR_SIDE", "open acts are the subject's own actions")
    body = _require_mapping(payload)
    _assert_no_identity_keys(body)

    intent = _text(body.get("intent_cn"), min_len=1, max_len=120, field="intent_cn")
    raw_steps = body.get("steps")
    if not isinstance(raw_steps, Sequence) or isinstance(raw_steps, (str, bytes)):
        raise V08MatterError("INVALID_FIELDS", "steps must be a list")
    steps = list(raw_steps)
    if not (1 <= len(steps) <= 6):
        raise V08MatterError("INVALID_FIELDS", "steps must have 1..6 entries")

    # Optional surface fields may be given once on the act and inherited by the
    # steps that understand them, so a phone-shaped flat payload and a nested
    # step payload express the same act.
    placement_defaults: dict[str, Any] = {
        key: body.get(key)
        for key in ("placement_relation", "posture_tag", "anchor_page")
        if body.get(key) is not None
    }
    if "anchor_page" in placement_defaults and "placement_relation" not in placement_defaults:
        placement_defaults["placement_relation"] = "tucked_in"
    arrangement_defaults: dict[str, Any] = {
        key: body.get(key)
        for key in ("arrangement_id", "zone_or_carrier_id", "member_ids", "pattern")
        if body.get(key) is not None
    }
    association_defaults: dict[str, Any] = {
        key: body.get(key)
        for key in ("target_id", "text", "association_text")
        if body.get(key) is not None
    }
    if placement_defaults or arrangement_defaults or association_defaults:
        decorated: list[Any] = []
        for entry in steps:
            if not isinstance(entry, Mapping):
                decorated.append(entry)
                continue
            op = str(entry.get("op") or "").strip().upper()
            if op in (
                "PLACE_OR_MOVE", "MOVE_OBJECT", "PLACE_INSIDE", "ATTACH_NOTE",
                "INTRODUCE_ITEM",
            ):
                inherited = placement_defaults
            elif op == "ARRANGE_OBJECTS":
                inherited = arrangement_defaults
            elif op == "NOTE_ASSOCIATION":
                inherited = association_defaults
            else:
                inherited = {}
            if not inherited:
                decorated.append(entry)
                continue
            merged = dict(entry)
            for key, value in inherited.items():
                merged.setdefault(key, value)
            decorated.append(merged)
        steps = decorated

    stop_after: Optional[int] = None
    if body.get("stop_after_step") is not None:
        stop_after = _int_field(
            body.get("stop_after_step"), field="stop_after_step",
            minimum=1, maximum=len(steps),
        )
    if body.get("allow_partial") is not None:
        allow_partial = _strict_bool(body.get("allow_partial"), field="allow_partial")
    else:
        allow_partial = len(steps) >= 2

    default_visibility: Optional[str] = None
    if body.get("visibility") is not None:
        default_visibility = _choice(body.get("visibility"), VISIBILITIES, field="visibility")

    soils_surface_id = _optional_text(body.get("soils_surface_id"), max_len=64, field="soils_surface_id")
    strenuous = _strict_bool(body.get("strenuous_outing"), field="strenuous_outing") if body.get("strenuous_outing") is not None else False
    operation_key = _optional_text(body.get("operation_key"), max_len=120, field="operation_key")
    expected_revision: Optional[int] = None
    if body.get("expected_revision") is not None:
        expected_revision = _int_field(
            body.get("expected_revision"), field="expected_revision", minimum=0
        )

    keep_remaining = _strict_bool(body["keep_remaining"], field="keep_remaining") if "keep_remaining" in body else False
    share_progress = _strict_bool(body["share_progress"], field="share_progress") if "share_progress" in body else False
    if keep_remaining and (not operation_key or not allow_partial):
        raise V08MatterError("CONTINUATION_REQUIRES_PARTIAL_KEY", "Saving remaining steps needs an operation key and partial execution")
    if share_progress and not keep_remaining:
        raise V08MatterError("INVALID_FIELDS", "share_progress requires keep_remaining")
    if (keep_remaining or _continuation is not None) and _act_checkpoints.has_external_commit(steps):
        raise V08MatterError("CONTINUATION_EXTERNAL_COMMIT_UNSUPPORTED",
                            "Keep borrowing, returns and public-board delivery outside a retained local action")
    now_dt, now_text = _resolve_now(now_iso)
    fingerprint = _operation_fingerprint or _fingerprint("compose_open_act", actor_side, _core_fields(body))

    state = _read_state_zero_write(root)
    replay = _check_replay(
        state,
        operation_key=operation_key,
        fingerprint=fingerprint,
        root=root,
        expected_revision=expected_revision,
    )
    if replay is not None:
        if state.get("pending_body_reliefs"):
            flush_info = _flush_pending_body_reliefs_locked(state, root, now_text=now_text)
            if flush_info.get("flushed"):
                flushed_ids = {f.get("receipt_id") for f in flush_info["flushed"]}
                if isinstance(replay.get("step_results"), list):
                    for sr in replay["step_results"]:
                        if isinstance(sr, dict) and sr.get("body_receipt_id") in flushed_ids:
                            sr["body_relief_status"] = (
                                "not_enabled" if flush_info["status"] == "not_enabled" else "synced"
                            )
                replay["body_sync_status"] = flush_info["status"]
                replay["body_sync_pending_count"] = flush_info["remaining"]
                replay["fully_settled"] = flush_info["remaining"] == 0
                if flush_info["flushed"]:
                    replay["body_sync_flushed"] = copy.deepcopy(flush_info["flushed"])
                if operation_key and isinstance(state.get("operations"), dict) and operation_key in state["operations"]:
                    op_row = state["operations"][operation_key]
                    if isinstance(op_row, dict) and isinstance(op_row.get("receipt"), dict):
                        op_row["receipt"] = copy.deepcopy(replay)
                _atomic_write_state(root, state)
        return replay

    if expected_revision is not None:
        current_rev = int(state.get("revision") or 0)
        if expected_revision != current_rev:
            raise V08MatterError(
                "REVISION_CONFLICT",
                f"expected revision {expected_revision}, current is {current_rev}",
            )

    if keep_remaining and _continuation is None and not _act_checkpoints.reserve_slot(state):
        raise V08MatterError("CONTINUATION_CAPACITY_FULL", "Finish or set aside a retained action before saving another")

    if strenuous and _blocks_strenuous_outing(root):
        raise V08MatterError(
            "ILLNESS_GATE_BLOCKED",
            "the body is unwell; a strenuous outing act is not allowed right now",
        )

    if soils_surface_id is not None and _zone(state, soils_surface_id) is None:
        if _materialize_custom_zone(state, root, soils_surface_id) is None:
            raise V08MatterError("INVALID_TARGET", f"unknown surface: {soils_surface_id}")

    # Bring the whole space forward before composing new facts on top.
    _settle_state(state, now_dt, now_text, env_context=_read_microzone_env_zero_write(root, now_text))

    # A per-act sequence, not "next_op_seq OR revision": ``stamp_receipt`` owns
    # ``next_op_seq`` and a previous act leaves it behind while ``revision``
    # moves on, so the plain fallback could hand two separate meals (or two
    # separate portions of one meal) the same ``body_receipt_id``.  The Body
    # owner dedupes relief by that id, so the second portion would be eaten
    # without its hunger relief.  Take the monotonic high-water mark instead.
    act_seq = max(
        int(state.get("next_op_seq") or 0),
        int(state.get("revision") or 0),
    ) + 1
    pending_reliefs_new: list[dict[str, Any]] = []
    limit = stop_after if stop_after is not None else len(steps)
    step_results: list[dict[str, Any]] = []
    failed: Optional[dict[str, Any]] = None
    applied = 0
    for index in range(limit):
        step = steps[index]
        try:
            _subject_reach_guard(state, root, step)
            result = _apply_primitive(
                state, root, step,
                now_text=now_text, now_dt=now_dt, default_visibility=default_visibility,
                step_index=index, act_seq=act_seq, pending_reliefs_out=pending_reliefs_new,
                work_source_resolver=work_source_resolver,
            )
        except V08MatterError as error:
            if error.reason_code == "OBJECT_NOT_AT_EXPECTED_SPOT" and applied == 0:
                # The miss itself is a real, subject-witnessed fact: persist it
                # so the next read stops presenting the object at the old spot.
                # No receipt/recent_act is written for a blind grab.
                _bump(state, now_text)
                _atomic_write_state(root, state)
            if not allow_partial or applied == 0:
                raise
            failed = {
                "step_index": index,
                "op": str(step.get("op") if isinstance(step, Mapping) else ""),
                "reason_code": error.reason_code,
                "message": error.message,
                "status_code": error.status_code,
            }
            break
        step_results.append(result)
        applied += 1

    status = "applied"
    stop_reason: Optional[str] = None
    if failed is not None:
        status = "partially_applied"
        stop_reason = failed["reason_code"]
    elif stop_after is not None and stop_after < len(steps):
        status = "partially_applied"
        stop_reason = "STOP_AFTER_STEP"

    soiled = False
    if applied > 0 and soils_surface_id is not None:
        live_zone = state["zones"].get(soils_surface_id)
        if isinstance(live_zone, dict):
            live_zone["surface_cleanliness"] = "soiled"
            soiled = True

    latest_fridge_collision: Optional[dict[str, Any]] = None
    for sr in step_results:
        if isinstance(sr, Mapping) and isinstance(sr.get("fridge_duplicate_collision"), Mapping):
            latest_fridge_collision = copy.deepcopy(dict(sr["fridge_duplicate_collision"]))

    if pending_reliefs_new:
        existing_pending = state.setdefault("pending_body_reliefs", [])
        if isinstance(existing_pending, list):
            existing_pending.extend(pending_reliefs_new)
            state["pending_body_reliefs"] = existing_pending[-64:]

    receipt: dict[str, Any] = {
        "status": status,
        "action": "compose_open_act",
        "intent_cn": intent,
        "steps_total": len(steps),
        "steps_applied": applied,
        "step_results": step_results,
        "failed_step": failed,
        "stop_reason": stop_reason,
        "stop_after_step": stop_after,
        "soiled_surface_id": soils_surface_id if soiled else None,
        "at": now_text,
        "llm_calls": 0,
        "already_applied": False,
        "body_sync_status": "pending_retry" if pending_reliefs_new else "none",
        "fully_settled": not bool(pending_reliefs_new),
    }
    if latest_fridge_collision is not None:
        receipt["fridge_duplicate_collision"] = latest_fridge_collision

    touches_private = False
    for step_item in steps[:limit]:
        if not isinstance(step_item, Mapping):
            continue
        for key in ("object_id", "target_id", "host_object_id", "part_object_id", "carrier_id"):
            ref_id = str(step_item.get(key) or "").strip()
            if not ref_id:
                continue
            ref_obj = _object(state, ref_id)
            if ref_obj is not None and _is_private_object(state, ref_obj):
                touches_private = True
                break
        if touches_private:
            break
        tp_id = str(step_item.get("target_parent_id") or "").strip()
        if tp_id == "subject_private_drawer" or (
            tp_id and _is_private_zone(_zone(state, tp_id) or {})
        ):
            touches_private = True
            break
        for src_id in step_item.get("source_object_ids") or ():
            src_obj = _object(state, str(src_id or "").strip())
            if src_obj is not None and _is_private_object(state, src_obj):
                touches_private = True
                break
        if touches_private:
            break

    act_visibility = "private" if (default_visibility == "private" or touches_private) else (default_visibility or "shared")
    history = state.get("recent_acts")
    if not isinstance(history, list):
        history = []
    history.append({
        "intent_cn": intent,
        "status": status,
        "steps_applied": applied,
        "steps_total": len(steps),
        "actor_side": actor_side,
        "visibility": act_visibility,
        "at": now_text,
    })
    state["recent_acts"] = history[-MAX_RECENT_ACTS:]

    if _continuation is not None or (keep_remaining and status == "partially_applied"):
        previous = _continuation
        cid = previous["continuation_id"] if previous else "act_" + hashlib.sha256(("open-act-checkpoint:" + operation_key).encode("utf-8")).hexdigest()[:24]
        options = {key: copy.deepcopy(body[key]) for key in ("visibility", "soils_surface_id", "strenuous_outing") if key in body}
        row = _act_checkpoints.save_prefix(state, checkpoint_id=cid, previous=previous,
            steps=steps, applied=applied, intent=intent, options=options,
            shared=(previous["shared"] if previous else share_progress) and act_visibility != "private", when=now_text)
        receipt.update(continuation_id=cid, continuation_revision=row["continuation_revision"],
                       continuation_status=row["status"], remaining_count=len(row["remaining_steps"]))
        if previous:
            receipt["action"] = "resume_open_act"

    # If nothing actually landed, do not create a state file on disk.
    if applied > 0 or _state_file_exists(root):
        _bump(state, now_text)
        if applied > 0:
            _bump_subject_view(state)
        receipt["revision"] = int(state.get("revision") or 0)
        _store_operation(
            state,
            operation_key=operation_key,
            fingerprint=fingerprint,
            receipt=receipt,
            committed_at=now_text,
        )
        _atomic_write_state(root, state)
        if state.get("pending_body_reliefs"):
            flush_info = _flush_pending_body_reliefs_locked(state, root, now_text=now_text)
            receipt["body_sync_status"] = flush_info["status"]
            receipt["body_sync_pending_count"] = flush_info["remaining"]
            receipt["fully_settled"] = flush_info["remaining"] == 0
            if flush_info.get("errors"):
                receipt["body_sync_errors"] = copy.deepcopy(flush_info["errors"])
            if flush_info.get("flushed"):
                receipt["body_sync_flushed"] = copy.deepcopy(flush_info["flushed"])
            for sr in step_results:
                if isinstance(sr, dict) and sr.get("body_receipt_id"):
                    sr["body_relief_status"] = (
                        "pending_retry"
                        if flush_info["remaining"] > 0
                        else ("not_enabled" if flush_info["status"] == "not_enabled" else "synced")
                    )
            if operation_key and isinstance(state.get("operations"), dict) and operation_key in state["operations"]:
                op_row = state["operations"][operation_key]
                if isinstance(op_row, dict) and isinstance(op_row.get("receipt"), dict):
                    op_row["receipt"] = copy.deepcopy(receipt)
            _atomic_write_state(root, state)
    return receipt


def read_open_act_continuations_zero_write(root, *, actor_side="subject"):
    """Read only retained plans, without loading unrelated room projections."""
    if actor_side not in ("subject", "partner"):
        raise V08MatterError("FORBIDDEN_ACTOR_SIDE", "Unknown viewpoint")
    state = _read_state_zero_write(root)
    return _act_checkpoints.project(state, root=root, subject=actor_side == "subject",
        is_private_ref=lambda ref: _is_private_zone(_zone(state, ref) or {}) or (
            _object(state, ref) is not None and _is_private_object(state, _object(state, ref))))


def _continuation_use_probe(state, root, step, now_dt, now_text):
    """Use the real capability validator on detached data; never call physical ports."""
    obj = (state.get("matter_objects") or {}).get(step.get("object_id"))
    if not isinstance(obj, Mapping):
        return "OBJECT_NOT_FOUND"
    try:
        cap = _general_use._select_capability(obj, step, actor_side="subject")
        if cap["kind"] == "consume":
            # Body/portions remain the physical owner's job, not a simulated meal.
            _general_use.require_capability_conditions(obj, cap)
        else:
            _general_use.apply_use_object(copy.deepcopy(dict(obj)), step, actor_side="subject",
                now_dt=now_dt, now_text=now_text,
                reading_light=_object_lights(state, root, now_text, actor_side="subject").get(step.get("object_id")))
        return None
    except _general_use.GeneralUseValidationError as exc:
        return exc.reason_code


def _continuation_preparation(state, root, step, reason, now_dt, now_text):
    """One optional declared mode change, validated with the existing executor.

    Only known modes/light sources are considered. No objects are moved, created,
    unsealed, replenished or used during this read. Dependencies are a bounded DAG.
    """
    objects = state.get("matter_objects") or {}
    oid = step.get("object_id")
    obj = objects.get(oid) or {}
    from components.life.scripts import v02_representation_lease_forget as rlf
    barrier = rlf.load_unified_forget_barrier_readonly(root)
    if barrier.get("fail_closed"):
        return None
    proposals = []
    if reason == "USE_CONDITION_UNMET":
        caps = {c["capability_id"]: c for c in (obj.get("use_profile") or {}).get("capabilities", [])}
        target = _general_use._select_capability(obj, step, actor_side="subject")
        def dependencies(cap, seen):
            if cap["capability_id"] in seen:
                return
            seen = seen | {cap["capability_id"]}
            states = (obj.get("use_state") or {}).get("by_capability") or {}
            for cond in cap.get("requires_modes") or ():
                dep = caps.get(cond["capability_id"])
                if not dep or "subject" not in (dep.get("allowed_actors") or ["subject"]):
                    continue
                current = (states.get(dep["capability_id"]) or {}).get("current_mode") or dep.get("initial_mode")
                if current in cond["modes"]:
                    continue
                if not _general_use.capability_availability(obj, dep)["available"]:
                    dependencies(dep, seen)
                else:
                    proposals.extend(dict(op="USE_OBJECT", object_id=oid,
                        capability_id=dep["capability_id"], mode=mode) for mode in cond["modes"])
        dependencies(target, set())
    elif reason in {"READING_LIGHT_UNAVAILABLE", "READING_GLARE"}:
        for source_id, source in sorted(objects.items()):
            if not _is_active(source) or source.get("_subject_hidden"):
                continue
            for cap in (source.get("use_profile") or {}).get("capabilities") or ():
                if cap.get("kind") != "device" or not cap.get("mode_light"):
                    continue
                proposals.extend(dict(op="USE_OBJECT", object_id=source_id,
                    capability_id=cap["capability_id"], mode=mode)
                    for mode in cap.get("modes", []) if cap["mode_light"].get(mode, "off") != "glare")
    for proposed in proposals:
        if rlf.is_entity_forget_blocked(proposed["object_id"], barrier):
            continue
        scratch = copy.deepcopy(state)
        device = scratch["matter_objects"][proposed["object_id"]]
        try:
            result = _general_use.apply_use_object(device, proposed, actor_side="subject",
                now_dt=now_dt, now_text=now_text)
        except _general_use.GeneralUseValidationError:
            continue
        if result.get("current_mode") == result.get("previous_mode"):
            continue
        if reason.startswith("READING_") and _continuation_use_probe(scratch, root, step, now_dt, now_text):
            continue
        return proposed
    return None


def scan_open_act_continuations_zero_write(root, *, now_iso=None):
    """One optional subject choice, pointing to the original checkpoint only.

    A known location miss must be resolved by observation before re-offering.
    Never inspect hidden true placement to repair the subject's knowledge.
    Transcription needs an explicit work-source port, absent in the daily bridge.
    """
    now_dt, now_text = _resolve_now(now_iso)
    state = _subject_believed_state(_read_state_zero_write(root), now_dt=now_dt)
    for row in read_open_act_continuations_zero_write(root):
        steps = row.get("remaining_steps") or []
        if row.get("status") != "paused" or not steps:
            continue
        if _act_checkpoints.has_external_commit(steps) or any(
            step.get("op") == "TRANSCRIBE_TO_PAPER" for step in steps
        ):
            continue
        if any(
            not isinstance(state.get("matter_objects", {}).get(oid), Mapping)
            or not _is_active(state["matter_objects"][oid])
            or state["matter_objects"][oid].get("_subject_hidden")
            for oid in _reach_object_ids(steps[0])
        ):
            continue
        intent = " ".join(str(row.get("intent_cn") or "未完的事情").split())[:48]
        progress = f"已做{int(row.get('steps_completed') or 0)}步，剩{len(steps)}步"
        if steps[0].get("op") == "USE_OBJECT":
            reason = _continuation_use_probe(state, root, steps[0], now_dt, now_text)
            if reason:
                preparation = _continuation_preparation(state, root, steps[0], reason, now_dt, now_text)
                if preparation:
                    device_label = str(state["matter_objects"][preparation["object_id"]].get("label_cn") or "手边设备")[:32]
                    condition = {"READING_LIGHT_UNAVAILABLE": "光线不足", "READING_GLARE": "光线刺眼",
                                 "USE_CONDITION_UNMET": "使用条件未满足"}.get(reason, "条件受阻")
                    return [{
                        "target_ref": "v08_matter:prepare:" + row["continuation_id"],
                        "title_hint": "继续之前，可以先调整「" + str(state["matter_objects"][preparation["object_id"]].get("label_cn") or "手边设备") + "」到「" + preparation["mode"] + "」",
                        "availability_basis": "MATTER_RETAINED_USE_PREPARATION",
                        "bounded_description": (f"先把「{device_label}」调到「{preparation['mode'][:24]}」；"
                            f"为继续「{intent}」（{progress}）；当前{condition}，调整后再检查能否继续")[:160],
                        "open_act_payload": {"intent_cn": "为手头未完的事情调整使用条件",
                            "steps": [preparation], "visibility": "private",
                            "expected_revision": int(state.get("revision") or 0)},
                    }]
                continue
        return [{
            "target_ref": "v08_matter:resume:" + row["continuation_id"],
            "title_hint": "可以接着做：" + str(row.get("intent_cn") or "未完的事情"),
            "availability_basis": "MATTER_RETAINED_STEPS_FRESH_CHECK_REQUIRED",
            "bounded_description": f"可以接着做「{intent}」（{progress}）；从断点继续，执行时重查条件"[:160],
            "open_act_payload": {
                "continuation_id": row["continuation_id"],
                "expected_continuation_revision": row["continuation_revision"],
            },
        }]
    return []


def resume_open_act(root, payload, *, actor_side="subject", now_iso=None, work_source_resolver=None):
    return _change_open_act_continuation(root, payload, actor_side=actor_side, now_iso=now_iso, resume=True, work_source_resolver=work_source_resolver)


def abandon_open_act(root, payload, *, actor_side="subject", now_iso=None):
    return _change_open_act_continuation(root, payload, actor_side=actor_side, now_iso=now_iso, resume=False)


def _change_open_act_continuation(root, payload, *, actor_side, now_iso, resume, work_source_resolver=None):
    if actor_side != "subject":
        raise V08MatterError("FORBIDDEN_ACTOR_SIDE", "Only the subject can continue or set aside its own action")
    body = _require_mapping(payload)
    _assert_no_identity_keys(body)
    allowed = {"action", "continuation_id", "expected_continuation_revision", "operation_key", "intent_fingerprint", "stop_after_step"}
    if set(body) - allowed or (not resume and "stop_after_step" in body):
        raise V08MatterError("INVALID_FIELDS", "Unknown continuation fields")
    cid = _text(body.get("continuation_id"), min_len=1, max_len=100, field="continuation_id")
    expected = _int_field(body.get("expected_continuation_revision"), field="expected_continuation_revision", minimum=1)
    key = _text(body.get("operation_key"), min_len=1, max_len=120, field="operation_key")
    action = "resume_open_act" if resume else "abandon_open_act"
    fingerprint = _fingerprint(action, actor_side, _core_fields(body))
    _, now_text = _resolve_now(now_iso)
    with state_file_lock(state_path(root)):
        state = _read_state_zero_write(root)
        replay = _check_replay(state,operation_key=key,fingerprint=fingerprint,root=root)
        if replay is not None:
            if resume and state.get("pending_body_reliefs"):
                info = _flush_pending_body_reliefs_locked(state, root, now_text=now_text)
                replay.update(body_sync_status=info["status"], body_sync_pending_count=info["remaining"],
                              fully_settled=info["remaining"] == 0)
                _atomic_write_state(root, state)
            return replay
        row = (state.get("open_act_checkpoints") or {}).get(cid)
        if not isinstance(row, Mapping):
            raise V08MatterError("CONTINUATION_NOT_FOUND", "This retained action is no longer available")
        if row.get("continuation_revision") != expected:
            raise V08MatterError("CONTINUATION_REVISION_CONFLICT", "The retained action has changed")
        if row.get("status") != "paused":
            raise V08MatterError("CONTINUATION_CLOSED", "This action is already finished or set aside")
        if resume:
            # A retained plan must not resurrect an explicitly forgotten object.
            from components.life.scripts import v02_representation_lease_forget as rlf
            barrier = rlf.load_unified_forget_barrier_readonly(root)
            if barrier.get("fail_closed") or any(rlf.is_entity_forget_blocked(ref, barrier)
                    for ref in [cid, *row.get("object_refs", [])]):
                raise V08MatterError("FORGET_BARRIER_BLOCKED", "A referenced part of this action is unavailable")
            next_body = dict(row.get("options") or {}, intent_cn=row["intent_cn"],
                steps=copy.deepcopy(row["remaining_steps"]), operation_key=key, allow_partial=True)
            if "stop_after_step" in body:
                next_body["stop_after_step"] = body["stop_after_step"]
            return _compose_open_act_locked(root, next_body, actor_side=actor_side, now_iso=now_iso,
                _continuation=copy.deepcopy(row), _operation_fingerprint=fingerprint, work_source_resolver=work_source_resolver)
        row.update(status="abandoned",continuation_revision=expected+1,updated_at=now_text)
        row["remaining_steps"] = []
        _bump(state,now_text)
        _bump_subject_view(state)
        receipt = dict(status="applied",action=action,continuation_id=cid,
            continuation_revision=expected+1,continuation_status="abandoned",revision=state["revision"],
            already_applied=False,physical_changes=False,llm_calls=0)
        _store_operation(state,operation_key=key,fingerprint=fingerprint,receipt=receipt,committed_at=now_text)
        _atomic_write_state(root,state)
        return receipt


def _state_file_exists(root: Path | str) -> bool:
    path = state_path(root)
    try:
        return path.is_file() and not path.is_symlink()
    except OSError:
        return False


# ---------------------------------------------------------------------------
# Partner-facing acts (privacy is enforced before anything is read)
# ---------------------------------------------------------------------------


def _partner_private_or_missing(
    state: Mapping[str, Any],
    object_id: Any,
    *,
    target_id: Any = None,
    root: Optional[Path | str] = None,
) -> None:
    oid = str(object_id or "").strip()
    obj = _object(state, oid)
    if obj is None:
        raise V08MatterError("OBJECT_NOT_FOUND", "no such object is visible")
    if _is_private_object(state, obj):
        raise V08MatterError("OBJECT_NOT_FOUND", "no such object is visible")
    if target_id is not None:
        tid = str(target_id or "").strip()
        target_zone = _zone(state, tid)
        if target_zone is None and root is not None:
            # Shared custom zones are legal destinations for either side.
            target_zone = _materialize_custom_zone(state, root, tid)
        if target_zone is not None:
            if _is_private_zone(target_zone):
                raise V08MatterError("OBJECT_NOT_FOUND", "no such place is visible")
            return
        target_obj = _object(state, tid)
        if target_obj is None or _is_private_object(state, target_obj):
            raise V08MatterError("OBJECT_NOT_FOUND", "no such place is visible")


def _load_for_write(root: Path | str) -> dict[str, Any]:
    return _read_state_zero_write(root)


def _commit(root: Path | str, state: dict[str, Any], now_text: str) -> None:
    _bump(state, now_text)
    _atomic_write_state(root, state)


@_write_locked
def partner_bring_item(
    root: Path | str,
    payload: Mapping[str, Any],
    *,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """A partner may add a real item to a shared place; private matter is invisible."""

    body = _require_mapping(payload)
    _assert_no_identity_keys(body)
    now_dt, now_text = _resolve_now(now_iso)
    del now_dt

    label = _text(body.get("label_cn"), min_len=1, max_len=60, field="label_cn")
    item_kind = _choice(body.get("item_kind"), ITEM_KINDS, field="item_kind")
    target_id = str(body.get("target_parent_id") or "").strip()

    state = _load_for_write(root)
    if _zone(state, target_id) is None:
        _materialize_custom_zone(state, root, target_id)
    if _zone(state, target_id) is None:
        raise V08MatterError("OBJECT_NOT_FOUND", "no such place is visible")
    if _is_private_zone(_zone(state, target_id) or {}):
        raise V08MatterError("OBJECT_NOT_FOUND", "no such place is visible")

    visibility = "private" if body.get("visibility") is not None and _choice(body.get("visibility"), VISIBILITIES, field="visibility") == "private" else "shared"
    if visibility == "private":
        # A partner cannot mint private matter into a shared place.
        raise V08MatterError("OBJECT_NOT_FOUND", "no such place is visible")

    paper_like = _strict_bool(body.get("paper_like"), field="paper_like") if body.get("paper_like") is not None else False
    raw_inscription = body.get("inscribed_text_cn")
    inscription = _optional_text(raw_inscription, max_len=120, field="inscribed_text_cn")
    if raw_inscription is not None and inscription is None:
        raise V08MatterError("INVALID_FIELDS", "inscribed_text_cn must not be blank")
    if inscription is not None and not (paper_like or item_kind in ("paper", "keepsake")):
        raise V08MatterError(
            "INVALID_FIELDS",
            "inscribed_text_cn is only allowed on paper or keepsake items",
        )
    shelf_life = _shelf_life(body.get("shelf_life_hours"))
    sections = body.get("portions")
    portions_total = None
    portions_left = None
    if sections is not None:
        portions_total = _int_field(sections, field="portions", default=_DEFAULT_PORTIONS, minimum=1, maximum=99)
        portions_left = portions_total
    material_units = _int_field(
        body.get("material_units"), field="material_units", default=1, minimum=1, maximum=24
    )
    assembly_role = _choice(
        body.get("assembly_role"), ASSEMBLY_ROLES, field="assembly_role", default="none"
    )

    object_id = _optional_text(body.get("object_id"), max_len=64, field="object_id")
    if object_id is None:
        object_id = _new_object_id("lent", label, item_kind, now_text, len(state.get("matter_objects") or {}))
    if _object(state, object_id) is not None:
        raise V08MatterError("INVALID_FIELDS", f"object already exists: {object_id}")

    obj = _object_row(
        object_id, label, item_kind=item_kind, parent_id=target_id, paper_like=paper_like,
        material_units=material_units, assembly_role=assembly_role,
    )
    obj["inscribed_text_cn"] = inscription
    obj["thermal"] = _choice(body.get("thermal"), THERMAL_STATES, field="thermal", default="room")
    obj["cook_state"] = _choice(body.get("cook_state"), COOK_STATES, field="cook_state", default="none")
    obj["portions_total"] = portions_total
    obj["portions_left"] = portions_left
    obj["placed_at"] = now_text
    obj["last_thermal_at"] = now_text
    obj["last_moisture_at"] = now_text
    obj["state_clock_iso"] = now_text
    if shelf_life is not None:
        obj["shelf_life_hours"] = shelf_life
        obj["freshness"] = "fresh"
        obj["freshness_anchor_at"] = now_text
        obj["freshness_settled_at"] = now_text
        obj["effective_exposure_hours"] = 0.0
    elif item_kind in ("ingredient", "prepared_food"):
        obj["freshness"] = "fresh"
    else:
        obj["freshness"] = "non_perishable"
    if body.get("requires_cooking") is not None:
        obj["requires_cooking"] = _strict_bool(body.get("requires_cooking"), field="requires_cooking")
    if body.get("lent_to_subject") is not None and _strict_bool(body.get("lent_to_subject"), field="lent_to_subject"):
        obj["lent_by"] = "partner"
    # Bringing something into a shared place is a real, visible addition: the
    # subject sees it where it was put.  Only a *move* of matter she already had
    # an impression of (``partner_move_shared_object``) creates a stale belief.
    if body.get("open_state") is not None:
        obj["open_state"] = _choice(body.get("open_state"), _OPEN_STATES, field="open_state")
    if body.get("plate_lid_covered") is not None:
        obj["plate_lid_covered"] = _strict_bool(
            body.get("plate_lid_covered"), field="plate_lid_covered"
        )
    if body.get("use_profile") is not None:
        try:
            normalized_up = _general_use.normalize_use_profile(body.get("use_profile"))
        except _general_use.GeneralUseValidationError as exc:
            raise V08MatterError(exc.reason_code, exc.message, status_code=exc.status_code) from exc
        obj["use_profile"] = normalized_up
        obj["use_state"] = _general_use.initial_use_state(normalized_up)
        if obj["portions_left"] is None and any(
            c.get("kind") == "consume" for c in normalized_up.get("capabilities") or ()
        ):
            obj["portions_total"] = 1
            obj["portions_left"] = 1
    obj["placement_relation"] = _default_placement_relation(state, target_id)
    # Bringing something into a shared place is a real, visible addition: the
    # subject sees it where it was put.  Only a *move* of matter she already had
    # an impression of (``partner_move_shared_object``) creates a stale belief.
    # The paper's presence is shared; its written words still wait for her real
    # look, so no read fact is minted here.
    obj["subject_last_seen_parent"] = target_id
    obj["subject_last_seen_snapshot"] = _capture_subject_snapshot(obj)
    obj["impression_stale"] = False

    _validate_placement(state, obj, target_id)
    state["matter_objects"][object_id] = obj
    fridge_collision = _detect_and_record_fridge_duplicate_collision(
        state, obj, target_id, now_text=now_text
    )
    _commit(root, state, now_text)
    out: dict[str, Any] = {
        "status": "applied",
        "action": "partner_bring_item",
        "object_id": object_id,
        "label_cn": label,
        "target_parent_id": target_id,
        "at": now_text,
        "llm_calls": 0,
    }
    if fridge_collision is not None:
        out["fridge_duplicate_collision"] = copy.deepcopy(fridge_collision)
    return out


@_write_locked
def partner_use_shared_object(
    root: Path | str,
    payload: Mapping[str, Any],
    *,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Partner uses a shared object capability explicitly allowing ``partner``."""
    body = _require_mapping(payload)
    _assert_no_identity_keys(body)
    now_dt, now_text = _resolve_now(now_iso)

    object_id = _text(body.get("object_id"), min_len=1, max_len=64, field="object_id")
    operation_key = _optional_text(body.get("operation_key"), max_len=120, field="operation_key")
    expected_revision: Optional[int] = None
    if body.get("expected_revision") is not None:
        expected_revision = _int_field(
            body.get("expected_revision"), field="expected_revision", minimum=0
        )

    fingerprint = _fingerprint("partner_use_shared_object", "partner", _core_fields(body))
    state = _load_for_write(root)
    replay = _check_replay(
        state,
        operation_key=operation_key,
        fingerprint=fingerprint,
        root=root,
        expected_revision=expected_revision,
    )
    if replay is not None:
        return replay
    if expected_revision is not None:
        current_rev = int(state.get("revision") or 0)
        if expected_revision != current_rev:
            raise V08MatterError(
                "REVISION_CONFLICT",
                f"expected revision {expected_revision}, current is {current_rev}",
            )

    if _object(state, object_id) is None:
        for extra in _extras_for_view(state, root):
            if str(extra.get("object_id") or "") == object_id and not _is_private_object(state, extra):
                state.setdefault("matter_objects", {})[object_id] = copy.deepcopy(extra)
                _anchor_object_clocks_if_needed(state, state["matter_objects"][object_id], now_text=now_text)
                break
    _partner_private_or_missing(state, object_id)
    live = state["matter_objects"].get(object_id)
    if not isinstance(live, dict) or not _is_active(live):
        raise V08MatterError("OBJECT_NOT_FOUND", "no such object is visible")
    if _is_private_object(state, live):
        raise V08MatterError("OBJECT_NOT_FOUND", "no such object is visible")

    _settle_state(state, now_dt, now_text, env_context=_read_microzone_env_zero_write(root, now_text))
    if live.get("subject_last_seen_parent") and "subject_unobserved_use_state" not in live:
        seen = live.get("subject_last_seen_snapshot") if live.get("impression_stale") else live
        live["subject_unobserved_use_state"] = copy.deepcopy((seen or {}).get("use_state") or {})
    try:
        step_res = _general_use.apply_use_object(
            live,
            body,
            actor_side="partner",
            now_dt=now_dt,
            now_text=now_text,
            reading_light=_object_lights(state, root, now_text, actor_side="partner").get(object_id),
        )
    except _general_use.GeneralUseValidationError as exc:
        raise V08MatterError(exc.reason_code, exc.message, status_code=exc.status_code) from exc

    _bump(state, now_text)
    out = dict(step_res)
    out["action"] = "partner_use_shared_object"
    out["actor_side"] = "partner"
    out["revision"] = int(state.get("revision") or 0)
    out["already_applied"] = False
    out["llm_calls"] = 0
    _store_operation(
        state,
        operation_key=operation_key,
        fingerprint=fingerprint,
        receipt=out,
        committed_at=now_text,
    )
    _atomic_write_state(root, state)
    return out


@_write_locked
def partner_transfer_resource(root: Path | str, payload: Mapping[str, Any], *, now_iso: Optional[str] = None) -> dict[str, Any]:
    body = _require_mapping(payload)
    _assert_no_identity_keys(body)
    _, now_text = _resolve_now(now_iso)
    key = _optional_text(body.get("operation_key"), max_len=120, field="operation_key")
    expected = None if body.get("expected_revision") is None else _int_field(body["expected_revision"], field="expected_revision", minimum=0)
    fingerprint = _fingerprint("partner_transfer_resource", "partner", _core_fields(body))
    state = _load_for_write(root)
    replay = _check_replay(state, operation_key=key, fingerprint=fingerprint, root=root, expected_revision=expected)
    if replay is not None:
        return replay
    if expected is not None and expected != int(state.get("revision") or 0):
        raise V08MatterError("REVISION_CONFLICT", "物件状态刚刚有变化，请刷新后再试。")
    result = _apply_transfer_resource(state, root, body, actor_side="partner", now_text=now_text)
    _bump(state, now_text)
    result.update(action="partner_transfer_resource", actor_side="partner", revision=int(state.get("revision") or 0), already_applied=False, llm_calls=0, at=now_text)
    _store_operation(state, operation_key=key, fingerprint=fingerprint, receipt=result, committed_at=now_text)
    _atomic_write_state(root, state)
    return result


@_write_locked
def flush_pending_body_reliefs(
    root: Path | str,
    *,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Explicit recovery/retry entry point for queued consume->Body reliefs."""
    if not _state_file_exists(root):
        return {"status": "none", "flushed": [], "remaining": 0, "errors": [], "llm_calls": 0}
    _, now_text = _resolve_now(now_iso)
    state = _read_state_zero_write(root)
    if not state.get("pending_body_reliefs"):
        return {"status": "none", "flushed": [], "remaining": 0, "errors": [], "llm_calls": 0}
    info = _flush_pending_body_reliefs_locked(state, root, now_text=now_text)
    if info.get("flushed"):
        flushed_ids = {f.get("receipt_id") for f in info["flushed"]}
        ops = state.get("operations")
        if isinstance(ops, dict):
            for op_row in ops.values():
                if not isinstance(op_row, dict) or not isinstance(op_row.get("receipt"), dict):
                    continue
                rec = op_row["receipt"]
                srs = rec.get("step_results")
                matched = False
                if isinstance(srs, list):
                    for sr in srs:
                        if isinstance(sr, dict) and sr.get("body_receipt_id") in flushed_ids:
                            sr["body_relief_status"] = (
                                "not_enabled" if info["status"] == "not_enabled" else "synced"
                            )
                            matched = True
                if matched:
                    rec["body_sync_status"] = info["status"]
                    rec["body_sync_pending_count"] = info["remaining"]
                    rec["fully_settled"] = info["remaining"] == 0
        _atomic_write_state(root, state)
    out = dict(info)
    out["llm_calls"] = 0
    return out


@_write_locked
def partner_move_shared_object(
    root: Path | str,
    payload: Mapping[str, Any],
    *,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """A partner may move shared matter; the subject's knowledge does not follow."""

    body = _require_mapping(payload)
    _assert_no_identity_keys(body)
    _, now_text = _resolve_now(now_iso)

    object_id = str(body.get("object_id") or "").strip()
    target_id = str(body.get("target_parent_id") or "").strip()

    state = _load_for_write(root)
    _partner_private_or_missing(state, object_id, target_id=target_id, root=root)
    obj = _object(state, object_id)
    if obj is None:  # defensive; _partner_private_or_missing already refused
        raise V08MatterError("OBJECT_NOT_FOUND", "no such object is visible")

    _validate_target_exists(state, target_id, root=root)
    _validate_placement(state, obj, target_id)
    using_at = _optional_text(
        body.get("subject_using_at") if body.get("subject_using_at") is not None else obj.get("currently_in_use_at"),
        max_len=80,
        field="subject_using_at",
    )
    if using_at and target_id != using_at and not bool(body.get("force_apply")):
        compromise = negotiate_shared_lamp_move(
            requested_zone=target_id,
            subject_using_lamp_at=using_at,
        )
        return {
            "status": "counter_compromise",
            "action": "partner_move_shared_object",
            "object_id": object_id,
            "requested_zone": target_id,
            "outcome": compromise["outcome"],
            "suggested_zone": compromise["suggested_zone"],
            "reply_cn": compromise["reply_cn"],
            "at": now_text,
            "llm_calls": 0,
        }
    old_ambient = _ambient_for(state, obj)
    live = state["matter_objects"][object_id]
    moved = str(live.get("parent_id") or "") != target_id
    if live.get("subject_last_seen_parent") and not live.get("impression_stale"):
        # Freeze the subject's last genuine sighting before reality moves away.
        live["subject_last_seen_snapshot"] = _capture_subject_snapshot(live)
    live["parent_id"] = target_id
    # Deliberately keep subject_last_seen_parent unchanged and mark it stale.
    live["impression_stale"] = True
    if moved:
        live["placed_at"] = now_text
        # A carrier-bound drape/tuck/lean does not survive leaving its carrier;
        # intrinsic traces (folded/neat) do.  The subject's frozen snapshot keeps
        # her believing the old drape until she really looks.
        _clear_carrier_binding(live, relation="")
        live["placement_relation"] = _default_placement_relation(state, target_id)
        _break_arrangements_for_member(
            state, object_id, now_text=now_text, reason="MEMBER_MOVED", actor_side="partner"
        )
    _anchor_object_clocks_if_needed(state, live, now_text=now_text, old_ambient=old_ambient)
    _carry_assembled_parts(state, object_id, target_id, now_text=now_text, mark_stale=True)
    fridge_collision = (
        _detect_and_record_fridge_duplicate_collision(
            state, live, target_id, now_text=now_text
        )
        if moved
        else None
    )

    _commit(root, state, now_text)
    out: dict[str, Any] = {
        "status": "applied",
        "action": "partner_move_shared_object",
        "object_id": object_id,
        "target_parent_id": target_id,
        "impression_stale": True,
        "at": now_text,
        "llm_calls": 0,
    }
    if fridge_collision is not None:
        out["fridge_duplicate_collision"] = copy.deepcopy(fridge_collision)
    return out


@_write_locked
def partner_propose_object_use(
    root: Path | str,
    payload: Mapping[str, Any],
    *,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Propose a new use for shared matter; the subject decides later."""

    body = _require_mapping(payload)
    _assert_no_identity_keys(body)
    _, now_text = _resolve_now(now_iso)

    object_id = str(body.get("object_id") or "").strip()
    proposed_use = _text(body.get("proposed_use_cn"), min_len=1, max_len=80, field="proposed_use_cn")

    state = _load_for_write(root)
    _partner_private_or_missing(state, object_id)
    obj = _object(state, object_id)
    if obj is None:
        raise V08MatterError("OBJECT_NOT_FOUND", "no such object is visible")

    live = state["matter_objects"][object_id]
    live["proposed_use"] = {
        "proposed_use_cn": proposed_use,
        "status": "proposed",
        "proposed_by": "partner",
        "at": now_text,
    }
    _commit(root, state, now_text)
    return {
        "status": "applied",
        "action": "partner_propose_object_use",
        "object_id": object_id,
        "proposed_use_cn": proposed_use,
        "proposal_status": "proposed",
        "at": now_text,
        "llm_calls": 0,
    }


@_write_locked
def respond_proposed_use(
    root: Path | str,
    payload: Mapping[str, Any],
    *,
    actor_side: str = "subject",
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Subject adopts or declines a proposed use."""

    if actor_side != "subject":
        raise V08MatterError("FORBIDDEN_ACTOR_SIDE", "only the subject decides on a proposal")
    body = _require_mapping(payload)
    _assert_no_identity_keys(body)
    _, now_text = _resolve_now(now_iso)

    object_id = str(body.get("object_id") or "").strip()
    decision = _choice(body.get("decision"), ("adopt", "decline"), field="decision")

    state = _load_for_write(root)
    obj = _object(state, object_id)
    if obj is None:
        raise V08MatterError("OBJECT_NOT_FOUND", f"unknown object: {object_id}")
    proposal = obj.get("proposed_use")
    if not isinstance(proposal, Mapping) or str(proposal.get("status")) != "proposed":
        raise V08MatterError("INVALID_TARGET", "there is no pending proposal on that object")

    status = "adopted" if decision == "adopt" else "declined"
    live = state["matter_objects"][object_id]
    updated = dict(proposal)
    updated["status"] = status
    updated["decided_at"] = now_text
    updated["decided_by"] = "subject"
    live["proposed_use"] = updated
    _commit(root, state, now_text)
    return {
        "status": "applied",
        "action": "respond_proposed_use",
        "object_id": object_id,
        "decision": decision,
        "proposal_status": status,
        "at": now_text,
        "llm_calls": 0,
    }


@_write_locked
def name_personal_corner(
    root: Path | str,
    payload: Mapping[str, Any],
    *,
    actor_side: str = "subject",
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """The subject names a real corner in her own words (Ch.16 §3 #13).

    This is her private vocabulary, so a partner door is a named 403 rather than
    a silent no-op.  ``shared_with_partner`` is an explicit, separate decision.
    """

    if actor_side != "subject":
        raise V08MatterError(
            "FORBIDDEN_ACTOR_SIDE", "a personal corner name is the subject's own act"
        )
    body = _require_mapping(payload)
    _assert_no_identity_keys(body)
    _, now_text = _resolve_now(now_iso)

    state = _load_for_write(root)
    result = _apply_name_personal_corner(state, root, body, now_text=now_text)
    result = dict(result)
    result["action"] = "name_personal_corner"
    result["at"] = now_text
    result["llm_calls"] = 0
    _commit(root, state, now_text)
    return result


# ---------------------------------------------------------------------------
# Clock hook: settle physical state
# ---------------------------------------------------------------------------


def settle_matter_physics(root: Path | str, now_iso: Optional[str] = None) -> dict[str, int]:
    """Advance real physical clocks.  A missing state file is 100% zero-write.

    With no matter on disk there is nothing to rain-dampen, so the legacy
    five-key zero shape is returned unchanged; once a real state exists every
    settle receipt also carries ``rain_dampened`` (0 unless real rain fell).
    """

    zero = {"settled_items": 0, "cooled": 0, "chilled": 0, "spoiled": 0, "dried": 0}
    # Zero-write fast path: never take the lock (and never create ``.lock``) when
    # there is no state file at all.
    if not _state_file_exists(root):
        return zero

    with state_file_lock(state_path(root)):
        if not _state_file_exists(root):
            return zero
        now_dt, now_text = _resolve_now(now_iso)
        state = _read_state_zero_write(root)
        counts = _settle_state(
            state, now_dt, now_text, env_context=_read_microzone_env_zero_write(root, now_text)
        )
        if counts["settled_items"] > 0:
            _bump(state, now_text)
            _atomic_write_state(root, state)
        return counts


# ---------------------------------------------------------------------------
# Zero-write opportunity scan for the daily loop bridge
# ---------------------------------------------------------------------------


def _perishable(obj: Mapping[str, Any]) -> bool:
    shelf = obj.get("shelf_life_hours")
    return isinstance(shelf, (int, float)) and float(shelf) > 0 and str(obj.get("freshness") or "") in ("fresh", "aging")


def _zone_has_space(state: Mapping[str, Any], zone_id: str) -> bool:
    zone = _zone(state, zone_id)
    if zone is None:
        return False
    return len(_children_of(state, zone_id)) < int(zone.get("capacity_slots") or 0)


def _subject_can_cook_here(
    state: Mapping[str, Any], root: Path | str, source_ids: Sequence[str]
) -> bool:
    """Whether tonight's cooking is a real act at a stove she can actually reach.

    A fridge and a hob belong to the place they sit in.  Once she has left the
    flat -- or is still walking between places -- those ingredients are no more
    a local meal than a shop's counter is.  This is the same universal presence
    fact the reach/look gates already use, applied to the daily cooking cue so
    the candidate list never advertises a distant kitchen.  The condition is
    physical reach (the heat source is here and the sources are here or carried
    with her), not a zone's name, so a genuinely local stove still qualifies.
    A pure matter instance that never ran a v0.4 journey has no place to compare
    and keeps the old behaviour exactly.
    """

    presence = _subject_presence_zero_write(root)
    if not presence["known"]:
        return True
    if _subject_presence_gate(state, root, "kitchen_stove") == "not_here":
        return False
    return all(
        _subject_presence_gate(state, root, object_id) != "not_here"
        for object_id in source_ids
    )


def _read_sanctioned_messy_day_zero_write(
    root: Path | str,
    *,
    local_date: Optional[str] = None,
) -> dict[str, Any]:
    """Zero-write read of somatic_comfort.json for sanctioned messy day status.

    Checks symlink + Unified Forget Barrier fail_closed.
    """
    rpath = Path(root).expanduser()
    comfort_path = rpath / "phone" / "somatic_comfort.json"

    # symlink check (fail closed on root, phone dir, and comfort file)
    try:
        if rpath.is_symlink():
            return {"sanctioned_messy_day_active": False, "reason": "SYMLINK_BLOCKED"}
        if comfort_path.parent.is_symlink():
            return {"sanctioned_messy_day_active": False, "reason": "DIR_SYMLINK_BLOCKED"}
        if comfort_path.is_symlink():
            return {"sanctioned_messy_day_active": False, "reason": "SYMLINK_BLOCKED"}
    except OSError:
        return {"sanctioned_messy_day_active": False, "reason": "SYMLINK_BLOCKED"}

    # Unified Forget Barrier fail_closed (zero-write; any load error or active barrier fails closed)
    try:
        from components.life.scripts import v02_representation_lease_forget as _rlf
    except Exception:
        try:
            import v02_representation_lease_forget as _rlf  # type: ignore[no-redef]
        except Exception:
            return {"sanctioned_messy_day_active": False, "reason": "FORGET_BARRIER_CLOSED"}
    try:
        barrier = _rlf.load_unified_forget_barrier_readonly(rpath)
    except Exception:
        return {"sanctioned_messy_day_active": False, "reason": "FORGET_BARRIER_CLOSED"}
    if not isinstance(barrier, Mapping) or barrier.get("fail_closed") or barrier.get("barrier_active"):
        return {"sanctioned_messy_day_active": False, "reason": "FORGET_BARRIER_CLOSED"}

    doc = _read_json_zero_write(comfort_path)
    if doc is None:
        return {"sanctioned_messy_day_active": False, "reason": "NO_STATE"}

    stored_date = doc.get("sanctioned_messy_date")
    if stored_date is None or stored_date != local_date:
        return {
            "sanctioned_messy_day_active": False,
            "sanctioned_messy_date": stored_date,
        }

    return {
        "sanctioned_messy_day_active": True,
        "sanctioned_messy_date": stored_date,
        "sanctioned_messy_note_cn": doc.get("sanctioned_messy_note_cn"),
        "bedside_low_table_ready": bool(doc.get("bedside_low_table_ready")),
        "nagging_suppressed": True,
    }


def read_tidy_candidates_zero_write(
    day_root: Path | str,
    *,
    local_date: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Zero-write tidy candidate projection with sanctioned messy day suppression.

    When sanctioned_messy_date == local_date, all MATTER_USED_OR_CLUTTERED
    tidy candidates are suppressed and nagging_suppressed=True is returned.
    """
    rpath = Path(day_root).expanduser()
    now_dt, now_text = _resolve_now(now_iso)
    effective_date = local_date or now_dt.astimezone(LOCAL_TZ).strftime("%Y-%m-%d")

    messy_info = _read_sanctioned_messy_day_zero_write(rpath, local_date=effective_date)
    messy_active = bool(messy_info.get("sanctioned_messy_day_active"))

    if messy_active:
        return {
            "sanctioned_messy_day_active": True,
            "bedside_low_table_ready": messy_info.get("bedside_low_table_ready", True),
            "nagging_suppressed": True,
            "tidy_candidates": [],
            "local_date": effective_date,
        }

    if messy_info.get("reason") in ("SYMLINK_BLOCKED", "DIR_SYMLINK_BLOCKED", "FORGET_BARRIER_CLOSED"):
        return {
            "sanctioned_messy_day_active": False,
            "bedside_low_table_ready": False,
            "nagging_suppressed": False,
            "tidy_candidates": [],
            "local_date": effective_date,
            "reason": messy_info["reason"],
            "fail_closed": True,
        }

    raw_candidates = scan_matter_opportunities_zero_write(
        rpath, actor_side="subject", now_iso=now_iso,
    )
    return {
        "sanctioned_messy_day_active": False,
        "bedside_low_table_ready": False,
        "nagging_suppressed": False,
        "tidy_candidates": raw_candidates,
        "local_date": effective_date,
    }


def _read_body_needs_for_scan_zero_write(
    root: Path | str,
) -> tuple[Optional[dict[str, float]], Optional[float]]:
    """Zero-write read of current lived_needs levels and somatic warmth."""
    sc_mod = _somatic_comfort_module()
    if sc_mod is None:
        return None, None
    try:
        snap = sc_mod.read_lived_needs_snapshot(root)
    except Exception:  # noqa: BLE001
        return None, None
    if not isinstance(snap, Mapping):
        return None, None
    if str(snap.get("status") or "") not in ("available", "profile_ready"):
        return None, None
    raw_levels = snap.get("levels")
    if not isinstance(raw_levels, Mapping):
        return None, None
    levels: dict[str, float] = {}
    for k, v in raw_levels.items():
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            levels[str(k)] = float(v)
    warmth: Optional[float] = None
    src_path = snap.get("source_path")
    if isinstance(src_path, str) and src_path:
        try:
            sp = Path(src_path)
            if sp.is_file() and not sp.is_symlink():
                doc = json.loads(sp.read_text(encoding="utf-8"))
                som = doc.get("somatic") if isinstance(doc, Mapping) else None
                if isinstance(som, Mapping):
                    w = som.get("warmth")
                    if isinstance(w, (int, float)) and not isinstance(w, bool):
                        warmth = float(w)
        except Exception:  # noqa: BLE001
            pass
    return levels, warmth


def _is_object_scalding(
    state: Mapping[str, Any],
    obj: Mapping[str, Any],
    now_dt: datetime,
) -> bool:
    if _scalding_remaining_minutes(obj, now_dt) > 0:
        return True
    pid = str(obj.get("parent_id") or "").strip()
    if pid:
        host = _object(state, pid)
        if host is not None and _scalding_remaining_minutes(host, now_dt) > 0:
            return True
    return False


def _has_consume_use_profile(obj: Mapping[str, Any]) -> bool:
    up = obj.get("use_profile")
    if not isinstance(up, Mapping):
        return False
    for cap in up.get("capabilities") or ():
        if isinstance(cap, Mapping) and str(cap.get("kind") or "").lower() == "consume":
            return True
    return False


def _bookshop_offcut_need_zero_write(objects: Mapping[str, Any]) -> bool:
    """Is there a real paper use waiting that has no paper at home to serve it?

    The concrete need the counter can honestly answer is a declared insert that
    really came out oversized with no paper-like patch material anywhere at
    home.  A home that already has suitable paper has no need for a freebie, so
    the counter offer simply does not exist.
    """

    def _at_home(obj: Mapping[str, Any]) -> bool:
        parent_id = str(obj.get("parent_id") or "")
        if parent_id in _HOME_ZONE_IDS:
            return True
        parent = objects.get(parent_id)
        return isinstance(parent, Mapping) and str(parent.get("parent_id") or "") in _HOME_ZONE_IDS

    part_ids = [
        str(oid)
        for oid, obj in objects.items()
        if isinstance(obj, Mapping)
        and _is_active(obj)
        and str(obj.get("fit_status") or "") == "oversized_unfitted"
        and _at_home(obj)
    ]
    if not part_ids:
        return False
    for part_id in part_ids:
        part_parent = str((objects.get(part_id) or {}).get("parent_id") or "")
        # Match the existing craft refit rule exactly: a patch must be paper that
        # sits in the same spot as the oversized part.  Paper elsewhere does not
        # answer this particular need.
        has_patch = any(
            oid != part_id
            and isinstance(obj, Mapping)
            and _is_active(obj)
            and (bool(obj.get("paper_like")) or str(obj.get("item_kind")) == "paper")
            and not obj.get("inscribed_text_cn")
            and not obj.get("transcribed_source")
            and int(obj.get("material_units") or 1) >= 1
            and str(obj.get("parent_id") or "") == part_parent
            for oid, obj in objects.items()
        )
        if not has_patch:
            return True
    return False


def _bookshop_offcut_candidate(
    root: Path | str,
    state: Mapping[str, Any],
    objects: Mapping[str, Any],
    *,
    now_text: str,
) -> Optional[dict[str, Any]]:
    """One optional in-person ask for a free counter offcut, only when needed.

    The v0.4 counter ledger owns stock, opening hours and the one-per-day rule;
    this only reads its projection.  No stock, a closed shop, or a body not at
    the counter contributes nothing at all.
    """

    presence = _subject_presence_zero_write(root)
    if not presence.get("known") or presence.get("in_transit") or presence.get("place_id") != "bookstore":
        return None
    module = _neighborhood()
    if not module:
        return None
    try:
        projected = module.project_v04_neighborhood(
            root, has_subject_capability=True, now_iso=now_text
        )
    except Exception:  # noqa: BLE001 - an unreadable world offers no free item
        return None
    public_life = _v04_public_life(projected)
    bookstore = public_life.get("bookstore")
    bookstore = bookstore if isinstance(bookstore, Mapping) else {}
    if not bool(bookstore.get("is_open_now")):
        return None
    rows = bookstore.get("counter_giveaways")
    if not isinstance(rows, Sequence) or isinstance(rows, (str, bytes)):
        return None
    available = [
        row for row in rows
        if isinstance(row, Mapping)
        and bool(row.get("available_now"))
        and str(row.get("material_id") or "").strip()
    ]
    if not available:
        return None
    if not _bookshop_offcut_need_zero_write(objects):
        return None
    row = available[0]
    material_id = str(row.get("material_id") or "").strip()
    label = str(row.get("label_cn") or "裁余纸").strip()
    return {
        "target_ref": f"v08_matter:bookshop_offcut:{material_id}",
        "title_hint": f"柜台上有一叠可赠的{label}，需要的话可以问一声"[:120],
        "availability_basis": "BOOKSHOP_COUNTER_OFFCUT_AVAILABLE",
        "open_act_payload": {
            "intent_cn": f"在旧书店柜台问一声，拿一张{label}回家备用",
            "steps": [{
                "op": "RECEIVE_BOOKSHOP_OFFCUT",
                "material_id": material_id,
            }],
        },
    }


def _unread_inscribed_note_candidate(
    state: Mapping[str, Any],
    root: Path | str,
    objects: Mapping[str, Any],
) -> Optional[dict[str, Any]]:
    """One calm cue for a written slip really in sight and not yet read.

    The cue never contains the words: choosing it *is* the look.  A slip that is
    elsewhere, carried away or behind a shut lid yields nothing, using the same
    presence fact that guards a real reach -- so a stale cue cannot hand over a
    message she could not actually see.
    """

    for oid in sorted(objects):
        obj = objects[oid]
        if not isinstance(obj, Mapping) or not _is_active(obj):
            continue
        if not _inscription_text(obj):
            continue
        if str(obj.get("item_kind") or "") not in ("paper", "keepsake") and not bool(
            obj.get("paper_like")
        ):
            continue
        if note_read_state(obj) != "unread":
            continue
        if _subject_presence_gate(state, root, oid) is not None:
            continue
        label = _public_label(obj)
        return {
            "target_ref": f"v08_matter:read_note:{oid}",
            "title_hint": f"手边的「{label}」上写着字，可以拿起来看看"[:120],
            "availability_basis": "MATTER_UNREAD_INSCRIBED_NOTE",
            "open_act_payload": {
                "intent_cn": "拿起那张写着字的纸，看看上面写了什么",
                "steps": [{"op": "READ_INSCRIBED_NOTE", "object_id": oid}],
            },
        }
    return None


#: One stow and one take-out per ordinary round is enough.  This is a small
#: everyday choice, not an exhaustive planner, and the daily menu already bounds
#: how many matter candidates the bridge keeps.
MAX_CONTAINER_STORAGE_CHOICES = 2


def _is_stowable_object(obj: Mapping[str, Any]) -> bool:
    """An ordinary object that can physically go into a configured container.

    The owner forbids real container nesting (``_validate_placement``), so
    anything with an interior capacity -- or a declared vessel/container
    capability -- is not a stow target.  A fixed fixture is not carried, and an
    assembled part belongs to its host rather than being silently detached by a
    stow.
    """

    if not _is_active(obj):
        return False
    if str(obj.get("assembled_into_id") or ""):
        return False
    if _object_portability(obj) == "fixed":
        return False
    if int(obj.get("capacity_slots") or 0) > 0:
        return False
    if _object_container_capacity(obj) > 0:
        return False
    if str(obj.get("item_kind") or "") == "vessel":
        return False
    if obj.get("held_by") not in (None, "", "subject"):
        return False
    capabilities = (obj.get("use_profile") or {}).get("capabilities") or []
    if capabilities and not any(
        "subject" in (cap.get("allowed_actors") or ["subject"])
        for cap in capabilities
        if isinstance(cap, Mapping)
    ):
        return False
    return True


def scan_container_storage_opportunities_zero_write(
    root: Path | str,
    *,
    actor_side: str = "subject",
    now_iso: Optional[str] = None,
) -> list[dict[str, Any]]:
    """Owner-derived stow / take-out choices from real parent and capacity facts.

    Two ordinary choices at most:

    * **stow** -- a reachable container whose live direct-child count still leaves
      a free interior slot, plus one reachable ordinary object that is not itself
      a container and is not already inside it.  A full container is never
      offered; a closed/sealed carrier is not a valid ``inside`` target either.
    * **retrieve** -- one real interior child of a reachable container, laid down
      on a reachable surface the owner's own takeout helper says has room.

    Both ride the ordinary ``v08_matter:*`` open-act path and execute as
    ``PLACE_OR_MOVE``.  Occupancy is read from the owner's actual live
    ``parent_id``/children rows, never from a second counter.  The scan is 100%
    zero-write.
    """

    if actor_side not in ("subject", "partner"):
        raise V08MatterError("FORBIDDEN_ACTOR_SIDE", f"unknown actor_side: {actor_side!r}")
    # Storing something is the subject's own ordinary hand act; a partner God-view
    # does not get a second storage route here.
    if actor_side != "subject":
        return []
    if not _state_file_exists(root):
        return []

    now_dt, now_text = _resolve_now(now_iso)
    live_state = _project_state(_read_state_zero_write(root), now_dt, now_text, root=root)
    believed = _subject_believed_state(live_state, now_dt=now_dt)

    # Only materialised owner rows take part.  A read-time overlay (bundled
    # anchors, an authored object not yet referred to) is not a persisted
    # ``parent_id`` fact, so counting children across it would be a second,
    # drifting source of occupancy.  Such an object becomes an ordinary row the
    # first time it is really handled; this scan then sees it like any other.
    space_objects: dict[str, Mapping[str, Any]] = _active_objects(live_state)
    visible_objects: dict[str, Mapping[str, Any]] = {
        oid: obj for oid, obj in _active_objects(believed).items()
        if not obj.get("_subject_hidden")
    }
    if not space_objects or not visible_objects:
        return []

    def reachable(object_id: str) -> bool:
        if not object_id:
            return False
        return _subject_presence_gate(believed, root, object_id) is None

    def actual_children(parent_id: str) -> list[str]:
        pid = str(parent_id or "")
        return sorted(
            oid for oid, obj in space_objects.items()
            if _is_active(obj) and str(obj.get("parent_id") or "") == pid
        )

    def visible_children(parent_id: str) -> list[str]:
        pid = str(parent_id or "")
        return sorted(
            oid for oid, obj in visible_objects.items()
            if _is_active(obj) and str(obj.get("parent_id") or "") == pid
        )

    def free_slots(container_id: str) -> int:
        container = space_objects.get(container_id) or {}
        capacity = int(container.get("capacity_slots") or 0)
        if capacity <= 0:
            return 0
        return max(0, capacity - len(actual_children(container_id)))

    out: list[dict[str, Any]] = []

    # --- one honest stow -------------------------------------------------
    for container_id in sorted(space_objects):
        container = space_objects.get(container_id) or {}
        if int(container.get("capacity_slots") or 0) <= 0:
            continue
        if free_slots(container_id) <= 0:
            # Really full: no dormant choice is offered.
            continue
        if not reachable(container_id):
            continue
        # An ``inside`` placement needs a carrier that is really open.
        if _object_open_state(container) != "open":
            continue
        container_label = _public_label(container)
        for object_id in sorted(visible_objects):
            if object_id == container_id:
                continue
            obj = visible_objects.get(object_id) or {}
            if not _is_stowable_object(obj):
                continue
            if str(obj.get("parent_id") or "") == container_id:
                continue
            if not reachable(object_id):
                continue
            object_label = _public_label(obj)
            out.append({
                "target_ref": f"v08_matter:put_in:{container_id}:{object_id}",
                "title_hint": f"把「{object_label}」收进「{container_label}」"[:120],
                "availability_basis": "MATTER_CONTAINER_HAS_ROOM",
                "open_act_payload": {
                    "intent_cn": f"把{object_label}收进{container_label}"[:120],
                    "steps": [{
                        "op": "PLACE_OR_MOVE",
                        "object_id": object_id,
                        "target_parent_id": container_id,
                    }],
                },
            })
            break
        if out:
            break

    # --- one honest retrieve --------------------------------------------
    for container_id in sorted(space_objects):
        container = space_objects.get(container_id) or {}
        if int(container.get("capacity_slots") or 0) <= 0:
            continue
        if not reachable(container_id):
            continue
        interior = [
            cid for cid in visible_children(container_id)
            if _is_interior_child(visible_objects.get(cid) or {})
        ]
        if not interior:
            continue
        child_id = interior[0]
        if not reachable(child_id):
            continue
        steps = _content_takeout_steps(believed, container, [child_id], root=root)
        if not steps:
            # No reachable surface has room -- offering a doomed move would lie.
            continue
        child_label = _public_label(visible_objects.get(child_id) or {})
        container_label = _public_label(container)
        out.append({
            "target_ref": f"v08_matter:take_out:{container_id}:{child_id}",
            "title_hint": f"把「{child_label}」从「{container_label}」里拿出来"[:120],
            "availability_basis": "MATTER_CONTAINER_HAS_CONTENTS",
            "open_act_payload": {
                "intent_cn": f"把{child_label}从{container_label}里拿出来"[:120],
                "steps": steps,
            },
        })
        break

    return out[:MAX_CONTAINER_STORAGE_CHOICES]


def scan_matter_opportunities_zero_write(
    root: Path | str,
    *,
    actor_side: str = "subject",
    now_iso: Optional[str] = None,
) -> list[dict[str, Any]]:
    """Bounded, physics-derived candidates.  Never writes.

    Normally at most two; a real two-way cooking choice may take a third slot
    so both declared raw ingredients remain separately selectable.
    """

    if actor_side not in ("subject", "partner"):
        raise V08MatterError("FORBIDDEN_ACTOR_SIDE", f"unknown actor_side: {actor_side!r}")
    if not _state_file_exists(root):
        return []
    now_dt, now_text = _resolve_now(now_iso)

    # --- sanctioned messy day check: suppress tidy candidates entirely ---
    _messy_info = _read_sanctioned_messy_day_zero_write(root, local_date=now_dt.astimezone(LOCAL_TZ).strftime("%Y-%m-%d"))
    _messy_active = bool(_messy_info.get("sanctioned_messy_day_active"))

    live_state = _project_state(_read_state_zero_write(root), now_dt, now_text, root=root)
    state = live_state
    if actor_side == "subject":
        # Never hand the subject an oracle: candidates come from the space as
        # she believes it, so a partner's hidden move cannot surface here.
        state = _subject_believed_state(live_state, now_dt=now_dt)
    objects = {
        oid: obj for oid, obj in _active_objects(state).items()
        if not obj.get("_subject_hidden")
        and not (actor_side == "partner" and _is_private_object(state, obj))
    }

    candidates: list[dict[str, Any]] = []

    # 0) A borrowed thing: either an after-hours return-box dropoff when the
    #    resident is unavailable and a declared, reachable, non-full box sits
    #    right where she stands, or a calm due-soon direct return.
    nb_mod = _neighborhood()
    boxes = (
        nb_mod.read_return_handoff_boxes_zero_write(root)
        if nb_mod is not None and callable(getattr(nb_mod, "read_return_handoff_boxes_zero_write", None))
        else []
    )
    v04_rev = 0
    if nb_mod is not None and callable(getattr(nb_mod, "load_state_readonly", None)):
        try:
            _v04_st, _ = nb_mod.load_state_readonly(root)
            v04_rev = int(_v04_st.get("revision") or 0)
        except Exception:  # noqa: BLE001
            v04_rev = 0
    v08_rev = int(live_state.get("revision") or 0)

    for oid in sorted(objects):
        obj = objects[oid]
        loan = obj.get("loan_meta")
        if not isinstance(loan, Mapping) or str(loan.get("loan_status") or "") != "borrowed":
            continue
        ring = str(loan.get("source_ring") or "")
        presence = _subject_presence_zero_write(root)
        label = _public_label(obj)
        if presence["known"] and presence["in_transit"]:
            continue

        cur_place = str(presence.get("place_id") or "").strip()
        avail_info = (
            nb_mod.recipient_availability_zero_write(root, source_ring=ring, now_iso=now_text)
            if nb_mod is not None and callable(getattr(nb_mod, "recipient_availability_zero_write", None))
            else {"available_now": True}
        )
        res_open_now = bool(avail_info.get("available_now"))
        reachable_boxes = [
            b
            for b in boxes
            if nb_mod._box_accepts_loan(b, source_ring=ring)
            and (not presence["known"] or cur_place in (b.get("reachable_places") or ()))
            and (res_open_now or bool(b.get("accessible_when_closed", True)))
            and ((not res_open_now) or not bool(b.get("after_hours_only", True)))
            and len(_box_occupied_ids(live_state, root, b["box_id"])) < int(b["capacity_slots"])
        ]
        carried_ok = (not presence["known"]) or _carried_or_present_for_return(
            live_state, root, oid, obj, presence, tuple(p for b in reachable_boxes for p in (b.get("reachable_places") or ())) or tuple(_LOAN_RETURN_PLACES.get(ring, ()))
        )

        if (not res_open_now) and reachable_boxes and carried_ok:
            chosen_box = reachable_boxes[0]
            candidates.append({
                "target_ref": f"v08_matter:return_loan:{oid}",
                "title_hint": f"把借来的「{label}」放进{chosen_box['label_cn']}（待接收）",
                "availability_basis": "AFTER_HOURS_RETURN_BOX_DROPOFF",
                "return_box_id": chosen_box["box_id"],
                "expected_v04_revision": v04_rev,
                "expected_v08_revision": v08_rev,
                "expected_resident_available": False,
                "open_act_payload": {
                    "intent_cn": f"居民未在场，把借来的「{label}」放入{chosen_box['label_cn']}",
                    "steps": [{
                        "op": "RETURN_BORROWED_ITEM",
                        "object_id": oid,
                        "via_return_box": True,
                        "return_box_id": chosen_box["box_id"],
                        "return_location": str(chosen_box.get("v04_place_id") or cur_place or "bookstore"),
                        "v04_expected_revision": v04_rev,
                        "expected_v08_revision": v08_rev,
                        "expected_resident_available": False,
                    }],
                },
            })
            break

        due_dt = _parse_iso(loan.get("due_at"))
        if due_dt is None:
            continue
        if (due_dt - now_dt).total_seconds() > 12 * 3600:
            continue
        if presence["known"] and (
            presence.get("place_id") not in _LOAN_RETURN_PLACES.get(ring, frozenset())
        ):
            continue
        if not carried_ok:
            continue
        if (not res_open_now) and boxes and not reachable_boxes:
            continue
        candidates.append({
            "target_ref": f"v08_matter:return_loan:{oid}",
            "title_hint": f"顺手把借来的「{label}」拿去还",
            "availability_basis": "MATTER_LOAN_DUE_SOON",
            "open_act_payload": {
                "intent_cn": "把借到期的物件还回原处",
                "steps": [{"op": "RETURN_BORROWED_ITEM", "object_id": oid}],
            },
        })
        break

    # 0a) A free offcut the open bookshop counter is really giving away.  It is
    #     offered only while she stands at that counter and a real paper need
    #     waits at home; taking it needs no order, no payment and creates no
    #     debt.  One per material per day is enforced by the v0.4 ledger, so the
    #     old option cannot be milked for a second sheet.
    if actor_side == "subject" and len(candidates) < 2:
        offcut_cue = _bookshop_offcut_candidate(root, state, objects, now_text=now_text)
        if offcut_cue is not None:
            candidates.append(offcut_cue)

    # 0b) A partner's written slip, really in sight and not yet read.  Being
    #     home does not read it for her: this is only the offered look, and it
    #     carries no words.  After she reads it (or looked at a smudged one) the
    #     cue rests -- no daily check-in, no streak.
    if actor_side == "subject":
        note_cue = _unread_inscribed_note_candidate(state, root, objects)
        if note_cue is not None:
            candidates.append(note_cue)

    # 1) Used/cluttered/soiled shared surfaces.
    tidy_zones = ("dining_table", "home_desk", "kitchen_counter")
    used_vessel_ids: list[str] = []
    cluttered_zone: Optional[str] = None
    soiled_zone: Optional[str] = None
    for zone_id in tidy_zones:
        zone = _zone(state, zone_id)
        if zone is None:
            continue
        if zone.get("surface_cleanliness") == "soiled":
            soiled_zone = soiled_zone or zone_id
        if not _zone_has_space(state, zone_id):
            cluttered_zone = cluttered_zone or zone_id
        for child_id in _children_of(state, zone_id):
            child = objects.get(child_id)
            if child is not None and str(child.get("item_kind")) == "vessel" and str(child.get("cleanliness")) == "used":
                used_vessel_ids.append(child_id)
    if soiled_zone or cluttered_zone or used_vessel_ids:
        # Sanctioned messy day: suppress all MATTER_USED_OR_CLUTTERED candidates
        if not _messy_active:
            steps: list[dict[str, Any]] = []
            wash_vessel_id: Optional[str] = None
            wash_steps: list[dict[str, Any]] = []
            for vessel_id in used_vessel_ids:
                vessel_row = objects.get(vessel_id) or {}
                report = _content_report(state, vessel_id, objects=objects)
                if report["blocked"]:
                    # Washing must never quietly drop what is inside: the honest
                    # route takes it out for real first, or it is not offered.
                    takeout = _content_takeout_steps(
                        state, vessel_row, report["incompatible_ids"], root=root
                    )
                    if not takeout or len(takeout) > 3:
                        continue
                else:
                    takeout = []
                wash_vessel_id = vessel_id
                wash_steps = list(takeout) + [
                    {"op": "PLACE_OR_MOVE", "object_id": vessel_id, "target_parent_id": "kitchen_sink"},
                    {"op": "CLEAN_SURFACE_OR_VESSEL", "target_id": vessel_id},
                ]
                break
            steps.extend(wash_steps)
            if soiled_zone:
                steps.append({"op": "CLEAN_SURFACE_OR_VESSEL", "target_id": soiled_zone})
            # Nothing honest can land (e.g. an occupied vessel with nowhere to
            # put its contents down and no other helper) -> stay quiet.
            if steps or soiled_zone or cluttered_zone:
                candidates.append({
                    "target_ref": "v08_matter:tidy_clean",
                    "title_hint": "先收拾或洗一下手边用过的桌面/器皿",
                    "availability_basis": "MATTER_USED_OR_CLUTTERED",
                    "open_act_payload": {
                        "intent_cn": (
                            "把容器里的东西先拿出来，再冲洗一下"
                            if wash_vessel_id and len(wash_steps) > 2
                            else "随手收拾一下用过的桌面和器皿"
                        ),
                        "steps": steps or [{"op": "CLEAN_SURFACE_OR_VESSEL", "target_id": soiled_zone or cluttered_zone or "home_desk"}],
                    },
                })

    # 1b) A container reused for something else: its declared edible content is
    #     still inside, but incompatible solids occupy the interior, so her own
    #     ordinary use is really blocked.  Offer the honest way out -- take them
    #     out for real -- rather than a doctored swap.  A container that is only
    #     being *stored in* (nothing blocked) stays quiet: no chore, no nagging.
    if len(candidates) < 2 and not _messy_active:
        freed = _occupied_vessel_candidate(state, objects, root=root)
        if freed is not None:
            candidates.append(freed)

    # 2) Food trajectory: fridge, cooking, or eating what is already made.
    body_needs, body_warmth = _read_body_needs_for_scan_zero_write(root)
    if len(candidates) < 2:
        room_perishables = [
            oid for oid, obj in objects.items()
            if _perishable(obj) and _ambient_for(state, obj) == "room" and str(obj.get("item_kind")) in ("ingredient", "prepared_food", "drink")
        ]
        cooked_ready = [
            oid for oid, obj in objects.items()
            if str(obj.get("item_kind")) == "prepared_food"
            and not _has_consume_use_profile(obj)
            and isinstance(obj.get("portions_left"), int) and obj.get("portions_left") > 0
            and str(obj.get("freshness")) != "spoiled"
            and not _is_object_scalding(state, obj, now_dt)
            and (
                body_needs is None
                or float(body_needs.get("hunger") or 0.0) >= _general_use.CONSUME_NEED_MIN_LEVEL
            )
        ]
        # Only *declared* raw ingredients are cookable.  A raw-looking everyday
        # object (or one with no portion left) is not silently promoted to food.
        raw_ingredients = sorted(
            oid for oid, obj in objects.items()
            if str(obj.get("item_kind")) == "ingredient"
            and str(obj.get("cook_state")) == "raw"
            and not (
                isinstance(obj.get("portions_left"), int)
                and int(obj.get("portions_left")) <= 0
            )
        )
        stove_free = _zone_has_space(state, "kitchen_stove")
        if room_perishables and _zone_has_space(state, "home_fridge"):
            target = room_perishables[0]
            candidates.append({
                "target_ref": f"v08_matter:chill:{target}",
                "title_hint": "把室温下的易腐食材先收进冰箱",
                "availability_basis": "MATTER_PERISHABLE_AT_ROOM",
                "open_act_payload": {
                    "intent_cn": "把易坏的食材收进冰箱",
                    "steps": [{"op": "PLACE_OR_MOVE", "object_id": target, "target_parent_id": "home_fridge"}],
                },
            })
        elif raw_ingredients and stove_free and _subject_can_cook_here(
            state, root, raw_ingredients
        ):
            # One executable choice per declared raw ingredient, bounded to two
            # (never one model call per item).  A single ingredient keeps the
            # legacy ``v08_matter:cook`` ref; two or more get identity-bound
            # refs so an ordinary daily selection can name exactly one and
            # leave the other real ingredient untouched.
            if len(raw_ingredients) == 1:
                cook_choices = [("v08_matter:cook", raw_ingredients[0])]
            else:
                cook_choices = [
                    (f"v08_matter:cook:{oid}", oid)
                    for oid in raw_ingredients[:2]
                ]
            for cook_ref, source in cook_choices:
                source_label = _public_label(objects.get(source) or {})
                candidates.append({
                    "target_ref": cook_ref,
                    "title_hint": (
                        "手边有生鲜原料、灶台也空着，可以搭一顿热餐"
                        if len(raw_ingredients) == 1
                        else f"手边的「{source_label}」是生鲜、灶台空着，可以用它做今晚这一顿"
                    )[:120],
                    "availability_basis": "MATTER_RAW_AND_STOVE_FREE",
                    "open_act_payload": {
                        "intent_cn": (
                            "用现有原料做一份热食"
                            if len(raw_ingredients) == 1
                            else f"用「{source_label}」做一份热食"
                        ),
                        "steps": [{
                            "op": "TRANSFORM_CREATE",
                            "source_object_ids": [source],
                            "output_label_cn": "现做的一份热食",
                            "medium_object_id": "kitchen_stove",
                        }],
                    },
                })
        elif cooked_ready:
            target = cooked_ready[0]
            candidates.append({
                "target_ref": f"v08_matter:eat:{target}",
                "title_hint": "有做好的成品，可以吃一份",
                "availability_basis": "MATTER_COOKED_FOOD_READY",
                "open_act_payload": {
                    "intent_cn": "趁热吃一份做好的食物",
                    "steps": [{"op": "CONSUME_PORTION", "object_id": target}],
                },
            })

    # 3) Lost track of something.  For the subject this is only ever offered
    #    *after* a real reach-miss already told her an item is no longer at the
    #    spot she believed -- never off a partner's hidden move she has not
    #    witnessed (``_subject_believed_state`` keeps those objects hidden and
    #    withholds ``impression_stale``).  The partner God-view may surface real
    #    stale movement directly.
    if len(candidates) < 2:
        if actor_side == "subject":
            live_objects = live_state.get("matter_objects") or {}
            lost_candidates = sorted(
                oid for oid, obj in live_objects.items()
                if isinstance(obj, Mapping)
                and _is_active(obj)
                and bool(obj.get("not_at_believed_spot"))
                # Never hint at an item sealed inside a carrier she has not opened.
                and not _object_is_hidden_from_subject(live_objects, oid)
                # An honest look that already came up empty is allowed to rest;
                # re-offering the same search every round would be nagging.
                and not _subject_search_is_resting(obj, now_dt)
            )
        else:
            lost_candidates = sorted(
                oid for oid, obj in objects.items() if bool(obj.get("impression_stale"))
            )
        if lost_candidates:
            target = lost_candidates[0]
            candidates.append({
                "target_ref": f"v08_matter:observe:{target}",
                "title_hint": "那件东西不在记得的地方了，去四下看看它现在在哪",
                "availability_basis": "MATTER_UNSEEN_MOVE",
                "open_act_payload": {
                    "intent_cn": "四下看看那件不在原处的小物现在在哪",
                    "steps": [{"op": "OBSERVE_OBJECT", "object_id": target}],
                },
            })

    # 4) Craft in progress: an oversized insert waiting on the desk, or stock
    #    that can be honestly split.  At most one craft hint, only when there is
    #    still room, so the objective tidy/food/observe order is unchanged.
    if len(candidates) < 2:
        oversized = sorted(
            oid for oid, obj in objects.items()
            if str(obj.get("fit_status") or "") == "oversized_unfitted"
            and str(obj.get("parent_id") or "") == "home_desk"
        )
        if oversized:
            part_id = oversized[0]
            part = objects.get(part_id) or {}
            part_class = str(part.get("fit_size_class") or "").strip().lower()
            attempted_host = str(part.get("fit_attempted_host_id") or "")
            part_parent = str(part.get("parent_id") or "")
            steps: list[dict[str, Any]] = []
            title_hint = "桌上有个偏大装不进去的配件，可以修整一下再试装"
            if part_class in SIZE_CLASSES:
                # A declared pair may continue only in one of two real ways:
                # move to a host whose declaration accepts this category, or
                # trim the edge with a real patch unit before trying again.
                compatible_hosts = sorted(
                    oid for oid, obj in objects.items()
                    if oid != part_id
                    and _is_active(obj)
                    and str(obj.get("parent_id") or "") == part_parent
                    and part_class in {
                        str(name).strip().lower()
                        for name in (obj.get("accepts_insert_size_classes") or [])
                    }
                )
                if compatible_hosts:
                    steps.append({
                        "op": "ASSEMBLE_OR_DETACH_PART", "mode": "assemble",
                        "host_object_id": compatible_hosts[0], "part_object_id": part_id,
                    })
                    title_hint = "桌上这个配件还有一只声明能容纳它的盒子，可以换到那只再试装"
                else:
                    patch_candidates = sorted(
                        oid for oid, obj in objects.items()
                        if oid not in (part_id, attempted_host)
                        and _is_active(obj)
                        and str(obj.get("parent_id") or "") == part_parent
                        and (bool(obj.get("paper_like")) or str(obj.get("item_kind")) == "paper")
                        # Never propose cutting up something she already wrote on.
                        and not obj.get("inscribed_text_cn")
                        and not obj.get("transcribed_source")
                        and int(obj.get("material_units") or 1) >= 1
                    )
                    if patch_candidates and attempted_host and _is_active(objects.get(attempted_host) or {}):
                        steps.extend([
                            {
                                "op": "PATCH_OR_REPAIR",
                                "object_id": part_id,
                                "patch_material_id": patch_candidates[0],
                                "patch_note_cn": "修整一下边缘，重新试着装进去",
                                "fixes_fit": True,
                            },
                            {
                                "op": "ASSEMBLE_OR_DETACH_PART", "mode": "assemble",
                                "host_object_id": attempted_host, "part_object_id": part_id,
                            },
                        ])
                # A real measuring tool at hand beside the half-finished piece
                # offers an honest check first: it compares the pair's own
                # declarations without trimming or fitting anything.  With no
                # such tool this candidate simply does not exist and the plain
                # refit path below is unchanged.
                measuring_tools = sorted(
                    oid for oid, obj in objects.items()
                    if oid not in (part_id, attempted_host)
                    and _is_active(obj)
                    and str(obj.get("parent_id") or "") == part_parent
                    and "fit_size_class" in _normalize_measure_kinds(obj.get("measure_kinds"))
                )
                if (
                    measuring_tools
                    and attempted_host
                    and _is_active(objects.get(attempted_host) or {})
                    and str((objects.get(attempted_host) or {}).get("parent_id") or "") == part_parent
                ):
                    tool_id = measuring_tools[0]
                    tool_label = _public_label(objects.get(tool_id) or {})
                    candidates.append({
                        "target_ref": f"v08_matter:craft_measure:{part_id}",
                        "title_hint": (
                            f"桌上那块还没装进去的配件，可以借手边的「{tool_label}」对一下尺寸"
                        ),
                        "availability_basis": "MATTER_PART_SIZE_CHECKABLE",
                        "open_act_payload": {
                            "intent_cn": "用借来的量具对照这块配件和盒子的尺寸类别",
                            "steps": [{
                                "op": "CHECK_PART_FIT",
                                "part_object_id": part_id,
                                "host_object_id": attempted_host,
                                "helper_object_id": tool_id,
                            }],
                        },
                    })
                # No real change is available: leave the half-finished piece
                # resting instead of nagging her to repeat a trial that cannot fit.
                if steps:
                    candidates.append({
                        "target_ref": f"v08_matter:craft_refit:{part_id}",
                        "title_hint": title_hint,
                        "availability_basis": "MATTER_PART_OVERSIZED_UNFITTED",
                        "open_act_payload": {
                            "intent_cn": "接着摆弄桌上那个还没装好的配件",
                            "steps": steps,
                        },
                    })
            else:
                # An undeclared legacy pair keeps the original explicit hint.
                steps.append({
                    "op": "PATCH_OR_REPAIR",
                    "object_id": part_id,
                    "patch_note_cn": "修整一下边缘，重新试着装进去",
                    "fixes_fit": True,
                })
                candidates.append({
                    "target_ref": f"v08_matter:craft_refit:{part_id}",
                    "title_hint": title_hint,
                    "availability_basis": "MATTER_PART_OVERSIZED_UNFITTED",
                    "open_act_payload": {
                        "intent_cn": "把偏大的配件修整一下，准备重新装上",
                        "steps": steps,
                    },
                })
        else:
            # 4a. A borrowed tool at hand beside splittable material: cut WITH it, so
            #     the thing she carried home actually does one honest job before it
            #     goes back.  This is purely additive and strictly gated on a real
            #     active borrowed tool in the same spot as the stock -- with no such
            #     tool the plain split below stays byte-identical to before.  The
            #     tool's own name comes from its real ``label_cn``, never hard-coded.
            stock_like = {
                oid: obj for oid, obj in objects.items()
                if (bool(obj.get("paper_like")) or str(obj.get("item_kind")) == "paper")
                and int(obj.get("material_units") or 1) >= 2
            }
            borrowed_tool_pairs: list[tuple[str, str, bool]] = []
            if stock_like:
                tools_by_parent: dict[str, list[str]] = {}
                bagged_tools: list[str] = []
                for t_oid, t_obj in objects.items():
                    if str(t_obj.get("item_kind")) != "tool":
                        continue
                    loan = t_obj.get("loan_meta")
                    if not isinstance(loan, Mapping) or str(loan.get("loan_status") or "") != "borrowed":
                        continue
                    # A borrowed thing is only a cutting helper if it can really
                    # cut; spring clips stay spring clips.
                    if not _object_cuts_paper(t_obj):
                        continue
                    t_parent = str(t_obj.get("parent_id") or "")
                    tools_by_parent.setdefault(t_parent, []).append(t_oid)
                    # Still stowed in the bag she carried home -- or held in hand
                    # because she had no carrier: either way an honest extra step
                    # lays it on the desk first, so the cut stays physical.
                    parent_row = objects.get(t_parent)
                    if (
                        isinstance(parent_row, Mapping) and _object_is_portable_carrier(parent_row)
                    ) or bool(t_obj.get("held_by")):
                        bagged_tools.append(t_oid)
                for s_id in sorted(stock_like):
                    s_parent = str(stock_like[s_id].get("parent_id") or "")
                    for t_id in sorted(tools_by_parent.get(s_parent, [])):
                        borrowed_tool_pairs.append((s_id, t_id, False))
                if not borrowed_tool_pairs:
                    presence = _subject_presence_zero_write(root)
                    at_home = (not presence["known"]) or (
                        not presence["in_transit"] and presence.get("place_id") == "home"
                    )
                    if at_home and _zone_has_space(state, "home_desk"):
                        for s_id in sorted(stock_like):
                            if str(stock_like[s_id].get("parent_id") or "") != "home_desk":
                                continue
                            for t_id in sorted(bagged_tools):
                                borrowed_tool_pairs.append((s_id, t_id, True))
            if borrowed_tool_pairs:
                stock_id, tool_id, unpack_first = borrowed_tool_pairs[0]
                tool_label = _public_label(objects.get(tool_id) or {})
                steps: list[dict[str, Any]] = []
                if unpack_first:
                    steps.append({
                        "op": "PLACE_OR_MOVE",
                        "object_id": tool_id,
                        "target_parent_id": str(stock_like[stock_id].get("parent_id") or "home_desk"),
                    })
                steps.append({
                    "op": "SPLIT_MATERIAL",
                    "object_id": stock_id,
                    "take_units": 1,
                    "output_label_cn": "裁下的一小块纸料",
                    "helper_object_id": tool_id,
                })
                candidates.append({
                    "target_ref": f"v08_matter:craft_with_tool:{stock_id}:{tool_id}",
                    "title_hint": (
                        f"把借来的「{tool_label}」从包里拿出来，就着桌上的纸料裁一小块"
                        if unpack_first
                        else f"手边的纸料可以借「{tool_label}」裁下一小块"
                    )[:120],
                    "availability_basis": "MATTER_STOCK_AND_BORROWED_TOOL",
                    "open_act_payload": {
                        "intent_cn": (
                            f"把借来的{tool_label}放到桌上，从纸料上裁下一小块"
                            if unpack_first
                            else f"用借来的{tool_label}从纸料上裁下一小块"
                        ),
                        "steps": steps,
                    },
                })
            else:
                splittable = sorted(
                    oid for oid, obj in objects.items()
                    if str(obj.get("parent_id") or "") == "home_desk"
                    and (bool(obj.get("paper_like")) or str(obj.get("item_kind")) == "paper")
                    and int(obj.get("material_units") or 1) >= 2
                )
                if splittable:
                    stock_id = splittable[0]
                    candidates.append({
                        "target_ref": f"v08_matter:craft_split:{stock_id}",
                        "title_hint": "桌上有整块的纸料，可以裁下一小块备用",
                        "availability_basis": "MATTER_STOCK_SPLITTABLE",
                        "open_act_payload": {
                            "intent_cn": "从整块纸料上裁下一小块",
                            "steps": [{
                                "op": "SPLIT_MATERIAL",
                                "object_id": stock_id,
                                "take_units": 1,
                                "output_label_cn": "裁下的一小块纸料",
                            }],
                        },
                    })

    # 5) Generic declarative use_profile opportunities (consume / readable / device).
    #    Strictly bounded to objects already known in ``state`` (believed space for subject;
    #    never unmaterialized world-package entries), respects real Body needs for consume,
    #    and attaches ``expected_revision`` for pre-execution re-validation.
    if len(candidates) < 2:
        current_rev = int(live_state.get("revision") or 0)
        lights = _object_lights(state, root, now_text, actor_side=actor_side)
        use_objects = {oid: {**obj, "_reading_light": lights.get(oid, "unknown")}
                       for oid, obj in objects.items()}
        seen_use_oids: set[str] = set()
        for existing_cand in candidates:
            tref = str(existing_cand.get("target_ref") or "")
            if tref.startswith("v08_matter:eat:") or tref.startswith("v08_matter:chill:"):
                seen_use_oids.add(tref.split(":", 2)[2])
        use_opps = _general_use.discover_use_profile_opportunities(
            use_objects,
            actor_side=actor_side,
            now_dt=now_dt,
            body_needs=body_needs,
            body_warmth=body_warmth,
            is_scalding_fn=lambda o: _is_object_scalding(state, o, now_dt),
            max_items=2,
        )
        subject_presence_known = (
            bool(_subject_presence_zero_write(root).get("known"))
            if actor_side == "subject"
            else False
        )
        for opp in use_opps:
            if len(candidates) >= 2:
                break
            oid = str(opp.get("object_id") or "")
            if oid in seen_use_oids:
                continue
            # A drink is only an ordinary choice while the real thing is within
            # reach: the glass on the flat's counter is not a local drink once
            # she is at the bookshop or still walking.  Same presence fact the
            # reach/observe gates already enforce, so the cue never advertises a
            # beverage she cannot actually touch (and a pure matter instance that
            # never travelled keeps its old behaviour unchanged).
            if (
                actor_side == "subject"
                and subject_presence_known
                and str(opp.get("capability_kind") or "") == "consume"
                and _subject_presence_gate(state, root, oid) is not None
            ):
                continue
            seen_use_oids.add(oid)
            act_payload = copy.deepcopy(dict(opp.get("open_act_payload") or {}))
            act_payload["expected_revision"] = current_rev
            candidates.append({
                "target_ref": str(opp["target_ref"]),
                "title_hint": str(opp["title_hint"]),
                "availability_basis": str(opp["availability_basis"]),
                "open_act_payload": act_payload,
            })

    # A genuine two-way cooking choice earns one extra slot so both real
    # ingredients stay selectable next to an ordinary chore cue; every other
    # round keeps the legacy two-candidate budget.
    if any(str(c.get("target_ref") or "").startswith("v08_matter:cook:") for c in candidates):
        return candidates[:3]
    return candidates[:2]


# ---------------------------------------------------------------------------
# Zero-write co-placement preview (v3.0 Ch.27 §四.1 -- 共同试摆：先看占用格位与物理影响)
# ---------------------------------------------------------------------------


def _preview_resolve_custom_zone(root: Path | str, zone_id: str) -> Optional[dict[str, Any]]:
    """Look up one custom WorldGen/World-Editor zone in memory only."""

    try:
        zones, _ = _discover_custom_world(root)
    except Exception:  # noqa: BLE001 - a broken catalogue is simply absent
        return None
    for zone in zones:
        if str(zone.get("zone_id") or "") == zone_id:
            return dict(zone)
    return None


def preview_placement_zero_write(
    root: Path | str,
    payload: Mapping[str, Any],
    *,
    actor_side: str = "subject",
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Preview a co-placement: occupied slots and real physical effects.

    100% zero-write: it never creates ``<root>/world`` or the state file, never
    mutates an existing file and never touches a mtime.  It answers *where the
    item would go, whether it fits, and what the live surface would do to it*
    so both sides can look before anyone commits a real write.
    """

    if actor_side not in ("subject", "partner"):
        raise V08MatterError("FORBIDDEN_ACTOR_SIDE", f"unknown actor_side: {actor_side!r}")

    body = _require_mapping(payload)
    _assert_no_identity_keys(body)

    now_dt, now_text = _resolve_now(now_iso)
    # A projected deep copy settles physics in memory; nothing is written back.
    state = _project_state(_read_state_zero_write(root), now_dt, now_text, root=root)
    if actor_side == "subject":
        # Preview strictly against the subject's believed space.  A hidden
        # partner move or a sealed carrier must never answer as an oracle.
        state = _subject_believed_state(state)

    target_id = str(body.get("target_parent_id") or "").strip()
    if not target_id:
        raise V08MatterError("INVALID_FIELDS", "target_parent_id is required")

    target_zone = _zone(state, target_id)
    target_obj = _object(state, target_id)
    if target_zone is None and target_obj is None:
        # Custom zones are real before their first write; resolve in memory only.
        custom_zone = _preview_resolve_custom_zone(root, target_id)
        if custom_zone is not None:
            target_zone = custom_zone

    # Strict partner privacy: private/unseen places are a plain 404.
    if actor_side == "partner":
        if target_zone is not None and (
            _is_private_zone(target_zone) or str(target_id) == "subject_private_drawer"
        ):
            raise V08MatterError("OBJECT_NOT_FOUND", "no such place is visible")
        if target_obj is not None and _is_private_object(state, target_obj):
            raise V08MatterError("OBJECT_NOT_FOUND", "no such place is visible")
    elif target_obj is not None and target_obj.get("_subject_hidden"):
        raise V08MatterError("OBJECT_NOT_FOUND", "no such place is visible")

    if target_zone is None and target_obj is None:
        if actor_side == "partner":
            raise V08MatterError("OBJECT_NOT_FOUND", "no such place is visible")
        raise V08MatterError("INVALID_TARGET", f"unknown target: {target_id}")

    # Resolve the incoming item: an existing object, or a candidate new one.
    object_id = _optional_text(body.get("object_id"), max_len=64, field="object_id")
    incoming: Optional[dict[str, Any]] = None
    is_existing = False
    if object_id is not None:
        if actor_side == "partner":
            existing = _object(state, object_id)
            if (
                existing is None
                or not _is_active(existing)
                or _is_private_object(state, existing)
            ):
                raise V08MatterError("OBJECT_NOT_FOUND", "no such object is visible")
            incoming = dict(existing)
        else:
            # Materialises a custom/open object into the in-memory copy only.
            incoming = _ensure_object(
                state, root, object_id, actor_side="subject", now_text=now_text
            )
            if incoming.get("_subject_hidden"):
                raise V08MatterError("OBJECT_NOT_FOUND", "no such object is visible")
        is_existing = True

    if incoming is not None:
        item_kind = str(incoming.get("item_kind") or "everyday")
        paper_like = bool(incoming.get("paper_like")) or item_kind == "paper"
    else:
        item_kind = _choice(body.get("item_kind"), ITEM_KINDS, field="item_kind", default="everyday")
        if body.get("paper_like") is not None:
            paper_like = _strict_bool(body.get("paper_like"), field="paper_like")
        else:
            paper_like = item_kind == "paper"
        label = _optional_text(body.get("label_cn"), max_len=60, field="label_cn")
        shelf_life = _shelf_life(body.get("shelf_life_hours"))
        moisture: Optional[str] = None
        if body.get("moisture") is not None:
            moisture = _choice(body.get("moisture"), MOISTURE_STATES, field="moisture")
        incoming = _object_row(
            "__preview_candidate__",
            label or "预览物件",
            item_kind=item_kind,
            parent_id=None,
            paper_like=paper_like,
        )
        if shelf_life is not None:
            incoming["shelf_life_hours"] = shelf_life
        if moisture is not None:
            incoming["moisture"] = moisture

    # Capacity and occupancy of the real target.
    if target_zone is not None:
        capacity_slots = int(target_zone.get("capacity_slots") or 0)
        target_label_cn = str(target_zone.get("label_cn") or target_id)
        target_ambient = str(target_zone.get("ambient_zone") or "room")
    else:
        live_target = target_obj or {}
        capacity_slots = int(live_target.get("capacity_slots") or 0)
        target_label_cn = str(live_target.get("label_cn") or target_id)
        target_ambient = _ambient_for(state, live_target)
    target_is_container = capacity_slots > 0

    slots_used_before = len(_children_of(state, target_id))
    slots_free_before = max(0, capacity_slots - slots_used_before)

    # Already inside the target?  Then it keeps its current slot rather than
    # consuming a new one (and is never refused for "fullness").
    already_inside = bool(
        is_existing
        and object_id is not None
        and str((incoming or {}).get("parent_id") or "") == target_id
    )

    can_place = True
    blocking_reason_cn = ""
    if is_existing and object_id is not None and object_id == target_id:
        can_place = False
        blocking_reason_cn = "一个物件没法放进它自己里面"
    elif not target_is_container:
        can_place = False
        blocking_reason_cn = "这个位置不是能放东西的容器"
    elif not already_inside and slots_used_before >= capacity_slots:
        can_place = False
        need = slots_used_before - capacity_slots + 1
        blocking_reason_cn = (
            f"这里只能放 {capacity_slots} 样，现在已经满了，得先腾出 {need} 个空位"
        )

    if already_inside:
        slots_after = slots_used_before
    else:
        slots_after = slots_used_before + (1 if can_place else 0)

    # Deterministic physical-effect predictions from live target & item state.
    effects: list[str] = []

    def _add_effect(text: str) -> None:
        if text not in effects:
            effects.append(text)

    if target_ambient == "cold":
        _add_effect("放进冷藏区：大约 20 分钟会变凉，易坏的东西保鲜时长拉长到常温的 6 倍")
    elif target_ambient == "heating":
        _add_effect("放在热源上：可以用于加热或烹煮熟食，小心别把怕烫或纸质的东西久留这里")

    water_source = False
    target_wet = False
    target_cleanliness = "clean"
    if target_zone is not None:
        water_source = bool(target_zone.get("water_source"))
        target_cleanliness = str(target_zone.get("surface_cleanliness") or "clean")
    elif target_obj is not None:
        water_source = _zone_has_water(state, target_obj.get("parent_id"))
        target_wet = str(target_obj.get("moisture") or "dry") in ("damp", "wet")
        target_cleanliness = str(target_obj.get("cleanliness") or "clean")

    if (water_source or target_wet) and (paper_like or item_kind == "paper"):
        _add_effect("靠近水源与水汽：纸质表面或字迹容易被水汽洇开")

    if (
        target_obj is not None
        and str(target_obj.get("item_kind") or "") == "vessel"
        and item_kind in ("tool", "everyday", "paper", "keepsake")
    ):
        _add_effect("装进容器之后：下次要用这只容器喝水前得先把东西挪出来")

    if target_cleanliness == "soiled" and item_kind in ("ingredient", "prepared_food", "drink"):
        _add_effect("台面或容器现在还脏着，直接放上去不太顺手，建议先清理一下")

    return {
        "ok": True,
        "schema": VIEW_SCHEMA,
        "mutated_state": False,
        "can_place": can_place,
        "target_parent_id": target_id,
        "target_label_cn": target_label_cn,
        "target_ambient_zone": target_ambient,
        "capacity_slots": capacity_slots,
        "slots_used_before": slots_used_before,
        "slots_after": slots_after,
        "blocking_reason_cn": blocking_reason_cn,
        "predicted_effects_cn": effects,
        "llm_calls": 0,
    }


# ---------------------------------------------------------------------------
# v0.5 Step 3: Tide curios, habitual slot, entrance cartons, diet, scent,
# reversible corkboard wall & shared-object gentle compromise
# ---------------------------------------------------------------------------

_CURIO_REEF_COLORS: tuple[str, ...] = (
    "浅青色磨砂海玻璃",
    "琥珀棕圆润海玻璃",
    "雾白色半透海玻璃",
)
_CURIO_BOOK_NOTES: tuple[str, ...] = (
    "扉页夹着半张褪色的海港电车旧票根",
    "第 19 页页边留着前人淡淡的铅笔字：‘雨后暗部留白更好看’",
    "封底贴着一张手绘的镇西林间抄近路小便签",
)
_MEAT_DIET_KEYWORDS: tuple[str, ...] = (
    "\u8089",
    "\u732a",
    "\u725b",
    "\u9e21",
    "\u9e2d",
    "\u7f8a",
    "\u9c7c",
    "\u867e",
    "\u87f9",
    "\u8d1d",
    "\u706b\u817f",
    "\u57f9\u6839",
    "\u9999\u80a0",
    "\u6392\u9aa8",
    "\u70b8\u732a\u6392",
    "\u8089\u677e",
    "\u6d77\u9c9c",
)


def _curio_hash_mod(seed_text: str, mod: int) -> int:
    digest = hashlib.sha256(seed_text.encode("utf-8")).hexdigest()
    return int(digest[:12], 16) % mod


def is_coastal_low_tide_open(world_theme: str, day_index: int, hour: int) -> bool:
    """Two-hour rotating low-tide reef access window on coastal towns only."""

    if str(world_theme or "").strip() != "coastal_town":
        return False
    peak_hour = 16 + (int(day_index) % 3)
    return peak_hour <= int(hour) < (peak_hour + 2)


def preview_secondhand_or_reef_curio(
    world_seed: str,
    day_index: int,
    source_kind: str,
) -> dict[str, Any]:
    """Deterministically derive a unique provenance-tagged curio (0 disk writes)."""

    kind = str(source_kind or "").strip().lower()
    if kind not in ("reef", "bookstore", "secondhand"):
        raise V08MatterError(
            "INVALID_FIELDS",
            "source_kind must be one of ('reef', 'bookstore', 'secondhand')",
        )
    seed = str(world_seed or "shiomi").strip() or "shiomi"
    day = int(day_index)
    idx = _curio_hash_mod(f"{seed}:{kind}:{day}", 3)
    seed_tag = hashlib.sha256(seed.encode("utf-8")).hexdigest()[:6]
    if kind == "reef":
        return {
            "object_id": f"curio_reef_{day}_{idx}_{seed_tag}",
            "label_cn": _CURIO_REEF_COLORS[idx],
            "item_kind": "keepsake",
            "paper_like": False,
            "provenance_tag": "退潮防波堤旧石阶海玻璃",
            "provenance_cn": f"第 {day} 天傍晚退潮时在防波堤旧石阶下捡到的海玻璃",
            "tucked_note_cn": "",
            "source_kind": "reef",
            "day_index": day,
            "paperweight_capable": True,
            "llm_calls": 0,
        }
    return {
        "object_id": f"curio_book_{day}_{idx}_{seed_tag}",
        "label_cn": "旧书店木箱淘来的二手画集",
        "item_kind": "paper",
        "paper_like": True,
        "provenance_tag": "旧书店木箱夹旧票根画集",
        "provenance_cn": f"第 {day} 天淘自街角旧书店角落木箱，夹着旧票根的二手画集",
        "tucked_note_cn": _CURIO_BOOK_NOTES[idx],
        "source_kind": "bookstore",
        "day_index": day,
        "paperweight_capable": False,
        "llm_calls": 0,
    }


@_write_locked
def collect_secondhand_or_reef_curio(
    day_root: Path | str,
    *,
    world_seed: str,
    day_index: int,
    source_kind: str,
    operation_key: str,
    target_parent_id: str = "home_staging_corner",
    world_theme: Optional[str] = None,
    hour: Optional[int] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Durably collect one unique provenance-tagged reef glass or bookstore curio."""

    op_key = _text(operation_key, min_len=1, max_len=120, field="operation_key")
    spec = preview_secondhand_or_reef_curio(world_seed, day_index, source_kind)
    if spec["source_kind"] == "reef" and world_theme is not None and hour is not None:
        if not is_coastal_low_tide_open(world_theme, day_index, hour):
            raise V08MatterError(
                "LOW_TIDE_WINDOW_CLOSED",
                "coastal low-tide reef steps are currently submerged",
                status_code=409,
            )

    now_dt, now_text = _resolve_now(now_iso)
    fingerprint = _fingerprint(
        "collect_secondhand_or_reef_curio",
        "subject",
        {
            "world_seed": str(world_seed),
            "day_index": int(day_index),
            "source_kind": spec["source_kind"],
            "target_parent_id": str(target_parent_id),
        },
    )
    state = _read_state_zero_write(day_root)
    replay = _check_replay(
        state,
        operation_key=op_key,
        fingerprint=fingerprint,
        root=day_root,
        expected_revision=None,
    )
    if replay is not None:
        return replay

    oid = spec["object_id"]
    if oid in (state.get("matter_objects") or {}):
        raise V08MatterError(
            "CURIO_ALREADY_COLLECTED",
            f"unique curio {oid!r} has already been collected",
            status_code=409,
        )

    target_id = _validate_target_exists(state, target_parent_id, root=day_root)
    _validate_capacity(state, target_id)

    row = _object_row(
        oid,
        spec["label_cn"],
        item_kind=spec["item_kind"],
        parent_id=target_id,
        paper_like=bool(spec["paper_like"]),
    )
    row["provenance_tag"] = spec["provenance_tag"]
    row["provenance_cn"] = spec["provenance_cn"]
    row["tucked_note_cn"] = spec["tucked_note_cn"]
    row["curio_source_kind"] = spec["source_kind"]
    row["curio_day_index"] = int(day_index)
    row["paperweight_capable"] = bool(spec["paperweight_capable"])
    _refresh_subject_belief(row)
    _anchor_object_clocks_if_needed(state, row, now_text=now_text)
    state["matter_objects"][oid] = row

    receipt: dict[str, Any] = {
        "status": "applied",
        "action": "collect_secondhand_or_reef_curio",
        "object_id": oid,
        "label_cn": spec["label_cn"],
        "provenance_tag": spec["provenance_tag"],
        "provenance_cn": spec["provenance_cn"],
        "tucked_note_cn": spec["tucked_note_cn"],
        "target_parent_id": target_id,
        "item": _object_projection(state, row, subject_view=True, now_dt=now_dt),
        "already_applied": False,
        "at": now_text,
        "llm_calls": 0,
    }
    _bump(state, now_text)
    _bump_subject_view(state)
    _store_operation(
        state,
        operation_key=op_key,
        fingerprint=fingerprint,
        receipt=receipt,
        committed_at=now_text,
    )
    _atomic_write_state(day_root, state)
    return receipt


def is_habitual_slot_zero_write(root: Path | str, object_id: str) -> bool:
    """Pure zero-write check for whether ``object_id`` has earned a habitual slot."""

    state = _read_state_zero_write(root)
    obj = _object(state, object_id)
    if obj is None:
        return False
    return bool(obj.get("is_habitual_slot") or int(obj.get("consecutive_returns") or 0) >= 3)


def _ensure_home_entrance_zone(state: dict[str, Any]) -> str:
    zones = state.setdefault("zones", {})
    if "home_entrance" not in zones:
        zones["home_entrance"] = _zone_row(
            "home_entrance",
            "玄关",
            ambient_zone="room",
            water_source=False,
            capacity_slots=6,
        )
    return "home_entrance"


@_write_locked
def unpack_parcel_at_entrance(
    day_root: Path | str,
    parcel_id: Optional[str] = None,
    *,
    order_id: Optional[str] = None,
    item_label_cn: str = "网购包裹物件",
    item_kind: str = "everyday",
    target_parent_id: str = "home_entrance",
    cat_present: bool = True,
    delivered_to_entrance: bool = True,
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Unpack an arrived entryway parcel; optionally let a cat claim the empty carton."""

    resolved_id = _text(parcel_id or order_id, min_len=1, max_len=80, field="parcel_id")
    if not delivered_to_entrance:
        raise V08MatterError(
            "PARCEL_STILL_IN_TRANSIT",
            f"parcel {resolved_id!r} has not arrived at entrance yet",
            status_code=409,
        )
    clean_label = _text(item_label_cn, min_len=1, max_len=80, field="item_label_cn")
    clean_kind = _choice(item_kind, ITEM_KINDS, field="item_kind", default="everyday")
    op_key = _optional_text(operation_key, max_len=120, field="operation_key")
    now_dt, now_text = _resolve_now(now_iso)

    state = _read_state_zero_write(day_root)
    fingerprint = _fingerprint(
        "unpack_parcel_at_entrance",
        "subject",
        {
            "parcel_id": resolved_id,
            "item_label_cn": clean_label,
            "item_kind": clean_kind,
            "target_parent_id": str(target_parent_id),
            "cat_present": bool(cat_present),
        },
    )
    replay = _check_replay(
        state,
        operation_key=op_key,
        fingerprint=fingerprint,
        root=day_root,
        expected_revision=None,
    )
    if replay is not None:
        return replay

    entrance_zone = _ensure_home_entrance_zone(state)
    resolved_target = str(target_parent_id or entrance_zone).strip() or entrance_zone
    if resolved_target != entrance_zone:
        resolved_target = _validate_target_exists(state, resolved_target, root=day_root)

    carton_id = f"parcel_box_{resolved_id}"
    inner_id = f"parcel_item_{resolved_id}"

    existing_carton = state["matter_objects"].get(carton_id)
    if isinstance(existing_carton, Mapping) and existing_carton.get("unpacked"):
        raise V08MatterError(
            "PARCEL_ALREADY_UNPACKED",
            f"parcel {resolved_id!r} was already unpacked",
            status_code=409,
        )

    carton_row = _object_row(
        carton_id,
        f"{clean_label}空纸箱",
        item_kind="vessel",
        parent_id=entrance_zone,
        capacity_slots=2,
    )
    carton_row["unpacked"] = True
    carton_row["empty_box_occupied_by_cat"] = bool(cat_present)
    carton_row["provenance_tag"] = "玄关拆箱空纸箱"
    carton_row["provenance_cn"] = f"拆开 {clean_label} 包裹留下的空纸箱"
    _refresh_subject_belief(carton_row)
    _anchor_object_clocks_if_needed(state, carton_row, now_text=now_text)
    state["matter_objects"][carton_id] = carton_row

    inner_row = _object_row(
        inner_id,
        clean_label,
        item_kind=clean_kind,
        parent_id=resolved_target,
    )
    inner_row["unpacked_from_parcel_id"] = resolved_id
    inner_row["provenance_tag"] = "玄关隔日包裹"
    inner_row["provenance_cn"] = f"从玄关包裹 {resolved_id} 拆出的物件"
    _refresh_subject_belief(inner_row)
    _anchor_object_clocks_if_needed(state, inner_row, now_text=now_text)
    state["matter_objects"][inner_id] = inner_row

    receipt: dict[str, Any] = {
        "status": "applied",
        "action": "unpack_parcel_at_entrance",
        "parcel_id": resolved_id,
        "carton_object_id": carton_id,
        "unpacked_object_id": inner_id,
        "unpacked": True,
        "cat_present": bool(cat_present),
        "empty_box_occupied_by_cat": bool(cat_present),
        "carton": _object_projection(state, carton_row, subject_view=True, now_dt=now_dt),
        "item": _object_projection(state, inner_row, subject_view=True, now_dt=now_dt),
        "already_applied": False,
        "at": now_text,
        "llm_calls": 0,
    }
    _bump(state, now_text)
    _bump_subject_view(state)
    _store_operation(
        state,
        operation_key=op_key,
        fingerprint=fingerprint,
        receipt=receipt,
        committed_at=now_text,
    )
    _atomic_write_state(day_root, state)
    return receipt


def filter_meal_candidates_by_dietary_boundary(
    candidates: Sequence[Mapping[str, Any]],
    *,
    dietary_preferences: Optional[Mapping[str, Any]] = None,
    no_meat_eggs_only: bool = False,
    avoid_ingredients: Optional[Sequence[str]] = None,
) -> list[dict[str, Any]]:
    """Filter meal candidates silently by dietary preferences without preachy text."""

    prefs = dietary_preferences if isinstance(dietary_preferences, Mapping) else {}
    restrict_meat = bool(
        no_meat_eggs_only
        or prefs.get("no_meat_eggs_only")
        or prefs.get("no_meat")
        or prefs.get("avoid_meat")
    )
    avoid_terms: list[str] = []
    for raw_source in (avoid_ingredients, prefs.get("avoid_ingredients")):
        if isinstance(raw_source, Sequence) and not isinstance(raw_source, (str, bytes)):
            for entry in raw_source:
                text = str(entry or "").strip().lower()
                if text and text not in avoid_terms:
                    avoid_terms.append(text)

    kept: list[dict[str, Any]] = []
    for item in candidates:
        if not isinstance(item, Mapping):
            continue
        name = str(item.get("name_cn") or item.get("label_cn") or item.get("name") or "")
        ingredients_raw = item.get("ingredients")
        tags_raw = item.get("tags")
        corpus_parts = [name]
        for seq in (ingredients_raw, tags_raw):
            if isinstance(seq, Sequence) and not isinstance(seq, (str, bytes)):
                corpus_parts.extend(str(x or "") for x in seq)
        corpus = " ".join(corpus_parts).lower()

        explicit_meat = item.get("contains_meat")
        if restrict_meat:
            if explicit_meat is True:
                continue
            if explicit_meat is None and any(tok in corpus for tok in _MEAT_DIET_KEYWORDS):
                continue
        if avoid_terms and any(term in corpus for term in avoid_terms):
            continue
        kept.append(copy.deepcopy(dict(item)))
    return kept


def choose_evening_food(
    candidates: Sequence[Mapping[str, Any]],
    *,
    no_meat_eggs_only: bool = False,
    dietary_preferences: Optional[Mapping[str, Any]] = None,
) -> list[str]:
    """Return surviving meal names after silent dietary boundary filtering."""

    filtered = filter_meal_candidates_by_dietary_boundary(
        candidates,
        dietary_preferences=dietary_preferences,
        no_meat_eggs_only=no_meat_eggs_only,
    )
    return [
        str(row.get("name_cn") or row.get("label_cn") or row.get("name") or "")
        for row in filtered
    ]


def get_dietary_preferences_zero_write(root: Path | str) -> dict[str, Any]:
    """Pure zero-write read of persisted dietary boundaries."""

    state = _read_state_zero_write(root)
    raw = state.get("dietary_preferences")
    return copy.deepcopy(dict(raw)) if isinstance(raw, Mapping) else {}


@_write_locked
def set_dietary_preferences(
    day_root: Path | str,
    preferences: Mapping[str, Any],
    *,
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Persist dietary boundary preferences safely without moralizing."""

    prefs = _require_mapping(preferences)
    _assert_no_identity_keys(prefs)
    cleaned: dict[str, Any] = {
        "no_meat_eggs_only": bool(prefs.get("no_meat_eggs_only")),
        "avoid_ingredients": [
            str(x).strip()[:40]
            for x in (prefs.get("avoid_ingredients") or [])
            if isinstance(x, str) and x.strip()
        ][:32],
    }
    op_key = _optional_text(operation_key, max_len=120, field="operation_key")
    _, now_text = _resolve_now(now_iso)
    state = _read_state_zero_write(day_root)
    fingerprint = _fingerprint("set_dietary_preferences", "subject", cleaned)
    replay = _check_replay(
        state,
        operation_key=op_key,
        fingerprint=fingerprint,
        root=day_root,
        expected_revision=None,
    )
    if replay is not None:
        return replay

    state["dietary_preferences"] = cleaned
    receipt: dict[str, Any] = {
        "status": "applied",
        "action": "set_dietary_preferences",
        "dietary_preferences": copy.deepcopy(cleaned),
        "already_applied": False,
        "at": now_text,
        "llm_calls": 0,
    }
    _bump(state, now_text)
    _bump_subject_view(state)
    _store_operation(
        state,
        operation_key=op_key,
        fingerprint=fingerprint,
        receipt=receipt,
        committed_at=now_text,
    )
    _atomic_write_state(day_root, state)
    return receipt


def perceive_neighbor_signal(
    *,
    raw_actor_name: str = "",
    sound_desc_cn: str = "",
    scent_desc_cn: str = "",
    insulation_level: int = 1,
    just_entered_place: bool = True,
    hop_distance: int = 1,
    strip_leaked_name: bool = False,
) -> dict[str, Any]:
    """1-hop sound/scent wall leakage guard (no omniscient actor name leaks)."""

    if not just_entered_place or int(hop_distance) > 1:
        return {"sound_cn": "", "scent_cn": "", "leaked_actor": "", "llm_calls": 0}

    level = int(insulation_level)
    sound_raw = str(sound_desc_cn or "")
    scent_raw = str(scent_desc_cn or "")

    sound_out = ""
    if level == 0:
        sound_out = sound_raw
    elif level in (1, 2):
        sound_out = f"隔着门窗隐约传来：{sound_raw}" if sound_raw else ""

    scent_out = scent_raw if level <= 1 else ""
    actor_name = str(raw_actor_name or "").strip()
    if actor_name and (actor_name in sound_out or actor_name in scent_out):
        if strip_leaked_name:
            sound_out = sound_out.replace(actor_name, "门外有人")
            scent_out = scent_out.replace(actor_name, "门外")
        else:
            raise V08MatterError(
                "ACTOR_IDENTITY_LEAK_THROUGH_WALL",
                "unseen actor name cannot leak across closed/cracked walls",
                status_code=400,
            )
    return {"sound_cn": sound_out, "scent_cn": scent_out, "leaked_actor": "", "llm_calls": 0}


@dataclass
class CorkboardWall:
    """Reversible corkboard wall capped at 6 pins, returning evicted cards to album."""

    max_pins: int = 6
    pinned_cards: list[str] = field(default_factory=list)
    album_returned: list[str] = field(default_factory=list)

    def pin_card(self, card_id: str) -> dict[str, Any]:
        cid = str(card_id or "").strip()
        if not cid:
            raise V08MatterError("INVALID_FIELDS", "card_id must be non-empty")
        if cid in self.pinned_cards:
            return {
                "pinned": list(self.pinned_cards),
                "returned_to_album": list(self.album_returned),
                "llm_calls": 0,
            }
        while len(self.pinned_cards) >= max(1, int(self.max_pins)):
            evicted = self.pinned_cards.pop(0)
            if evicted not in self.album_returned:
                self.album_returned.append(evicted)
        self.pinned_cards.append(cid)
        return {
            "pinned": list(self.pinned_cards),
            "returned_to_album": list(self.album_returned),
            "llm_calls": 0,
        }

    def unpin_card(self, card_id: str) -> dict[str, Any]:
        cid = str(card_id or "").strip()
        if cid in self.pinned_cards:
            self.pinned_cards.remove(cid)
            if cid not in self.album_returned:
                self.album_returned.append(cid)
        return {
            "pinned": list(self.pinned_cards),
            "returned_to_album": list(self.album_returned),
            "llm_calls": 0,
        }


def read_corkboard_wall_zero_write(root: Path | str) -> dict[str, Any]:
    """Pure zero-write snapshot of the room's reversible corkboard wall."""

    state = _read_state_zero_write(root)
    raw = state.get("corkboard_wall")
    if not isinstance(raw, Mapping):
        return {
            "max_pins": 6,
            "pinned_cards": [],
            "album_returned": [],
            "llm_calls": 0,
        }
    return {
        "max_pins": int(raw.get("max_pins") or 6),
        "pinned_cards": [str(x) for x in (raw.get("pinned_cards") or [])],
        "album_returned": [str(x) for x in (raw.get("album_returned") or [])],
        "llm_calls": 0,
    }


@_write_locked
def pin_corkboard_card(
    day_root: Path | str,
    card_id: str,
    *,
    max_pins: int = 6,
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Pin one card onto the corkboard wall; oldest pin returns harmlessly to album."""

    cid = _text(card_id, min_len=1, max_len=120, field="card_id")
    cap = _int_field(max_pins, field="max_pins", minimum=1, maximum=12)
    op_key = _optional_text(operation_key, max_len=120, field="operation_key")
    _, now_text = _resolve_now(now_iso)

    state = _read_state_zero_write(day_root)
    fingerprint = _fingerprint("pin_corkboard_card", "subject", {"card_id": cid, "max_pins": cap})
    replay = _check_replay(
        state,
        operation_key=op_key,
        fingerprint=fingerprint,
        root=day_root,
        expected_revision=None,
    )
    if replay is not None:
        return replay

    raw_board = state.get("corkboard_wall") if isinstance(state.get("corkboard_wall"), Mapping) else {}
    board = CorkboardWall(
        max_pins=cap,
        pinned_cards=[str(x) for x in (raw_board.get("pinned_cards") or [])],
        album_returned=[str(x) for x in (raw_board.get("album_returned") or [])],
    )
    res = board.pin_card(cid)
    state["corkboard_wall"] = {
        "max_pins": board.max_pins,
        "pinned_cards": list(board.pinned_cards),
        "album_returned": list(board.album_returned),
    }
    receipt: dict[str, Any] = {
        "status": "applied",
        "action": "pin_corkboard_card",
        "card_id": cid,
        "max_pins": board.max_pins,
        "pinned": res["pinned"],
        "returned_to_album": res["returned_to_album"],
        "already_applied": False,
        "at": now_text,
        "llm_calls": 0,
    }
    _bump(state, now_text)
    _bump_subject_view(state)
    _store_operation(
        state,
        operation_key=op_key,
        fingerprint=fingerprint,
        receipt=receipt,
        committed_at=now_text,
    )
    _atomic_write_state(day_root, state)
    return receipt


@_write_locked
def unpin_corkboard_card(
    day_root: Path | str,
    card_id: str,
    *,
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Unpin one card from the corkboard wall and return it to album cleanly."""

    cid = _text(card_id, min_len=1, max_len=120, field="card_id")
    op_key = _optional_text(operation_key, max_len=120, field="operation_key")
    _, now_text = _resolve_now(now_iso)

    state = _read_state_zero_write(day_root)
    fingerprint = _fingerprint("unpin_corkboard_card", "subject", {"card_id": cid})
    replay = _check_replay(
        state,
        operation_key=op_key,
        fingerprint=fingerprint,
        root=day_root,
        expected_revision=None,
    )
    if replay is not None:
        return replay

    raw_board = state.get("corkboard_wall") if isinstance(state.get("corkboard_wall"), Mapping) else {}
    board = CorkboardWall(
        max_pins=int(raw_board.get("max_pins") or 6),
        pinned_cards=[str(x) for x in (raw_board.get("pinned_cards") or [])],
        album_returned=[str(x) for x in (raw_board.get("album_returned") or [])],
    )
    res = board.unpin_card(cid)
    state["corkboard_wall"] = {
        "max_pins": board.max_pins,
        "pinned_cards": list(board.pinned_cards),
        "album_returned": list(board.album_returned),
    }
    receipt: dict[str, Any] = {
        "status": "applied",
        "action": "unpin_corkboard_card",
        "card_id": cid,
        "pinned": res["pinned"],
        "returned_to_album": res["returned_to_album"],
        "already_applied": False,
        "at": now_text,
        "llm_calls": 0,
    }
    _bump(state, now_text)
    _bump_subject_view(state)
    _store_operation(
        state,
        operation_key=op_key,
        fingerprint=fingerprint,
        receipt=receipt,
        committed_at=now_text,
    )
    _atomic_write_state(day_root, state)
    return receipt


def negotiate_shared_lamp_move(
    *,
    requested_zone: str,
    subject_using_lamp_at: Optional[str] = None,
) -> dict[str, Any]:
    """Offer a middle-ground spot instead of a blunt 409 when lamp is currently in use."""

    req = str(requested_zone or "").strip()
    using = str(subject_using_lamp_at or "").strip() if subject_using_lamp_at else ""
    if using and req != using:
        return {
            "outcome": "COUNTER_COMPROMISE",
            "suggested_zone": f"between_{using}_and_{req}",
            "reply_cn": "这会儿书桌这边还借着它的光呢，要不先摆在两处中间？两边都能照着。",
            "llm_calls": 0,
        }
    return {
        "outcome": "APPLIED",
        "suggested_zone": req,
        "reply_cn": "好呀，挪过去摆稳了。",
        "llm_calls": 0,
    }


_FABRIC_OPEN_WINDOWS: frozenset[str] = frozenset({"open", "cracked", "wide", "ajar"})
_FABRIC_RAIN_WEATHERS: frozenset[str] = frozenset({
    "rain",
    "heavy_rain",
    "storm",
    "shower",
    "thunder_blackout",
})
_FABRIC_DESKTOP_ZONES: frozenset[str] = frozenset({
    "home_desk",
    "window_side",
    "window_sill",
    "zone_window",
    "desk_inner",
    "study_desk",
    "home_staging_corner",
})
_PROTECTED_CONTAINER_TOKENS: tuple[str, ...] = (
    "drawer",
    "cabinet",
    "jar",
    "bottle",
    "tin",
    "box",
    "envelope",
    "sleeve",
    "抽屉",
    "柜",
    "罐",
    "瓶",
    "铁盒",
    "纸箱",
    "信封",
)


def _is_protected_from_window_rain(state: Mapping[str, Any], obj: Mapping[str, Any]) -> bool:
    """Return True when an item sits inside a closed drawer, jar, sleeve, or sheltered container."""

    zone_id = _zone_id_for(state, obj)
    if not zone_id or zone_id not in _FABRIC_DESKTOP_ZONES:
        return True
    zone_row = _zone(state, zone_id)
    zone_hay = f"{zone_id} {str((zone_row or {}).get('label_cn') or '')}".lower()
    if any(tok in zone_hay for tok in ("drawer", "cabinet", "fridge", "抽屉", "柜", "冰箱")):
        return True

    objects = state.get("matter_objects")
    if not isinstance(objects, Mapping):
        return False
    oid = str(obj.get("object_id") or "")
    for anc_id in _ancestor_object_ids(objects, oid):
        anc = objects.get(anc_id)
        if not isinstance(anc, Mapping) or not _is_active(anc):
            continue
        if _object_open_state(anc) == "closed" or bool(anc.get("sheltered")):
            return True
        if _is_clean_glass_jar_vessel(anc):
            return True
        anc_hay = _object_haystack(anc)
        if any(tok in anc_hay for tok in _PROTECTED_CONTAINER_TOKENS):
            return True
    return False


def _has_active_outdoor_travel_zero_write(
    root: Path,
    journey_doc: Optional[Mapping[str, Any]],
) -> bool:
    """Pure zero-write check for whether an active outdoor travel or stroll is underway."""

    if isinstance(journey_doc, Mapping):
        j_state = str(journey_doc.get("state") or journey_doc.get("status") or "").strip().lower()
        j_place = str(
            journey_doc.get("current_place_id") or journey_doc.get("destination_location_id") or ""
        ).strip().lower()
        if j_state in ("in_transit", "in_progress", "walking", "out", "active", "strolling"):
            return True
        if j_place and j_place != "home":
            return True

    for rel in (
        ("data", "world", "world_travel_delivery.json"),
        ("one-day", "world-home", "data", "world", "world_travel_delivery.json"),
    ):
        td_doc = _read_json_zero_write(root.joinpath(*rel))
        if isinstance(td_doc, Mapping):
            for tr in td_doc.get("travels") or ():
                if isinstance(tr, Mapping) and str(tr.get("status") or "").upper() == "IN_PROGRESS":
                    return True

    for rel in (
        ("data", "world", "world_companionship_stroll.json"),
        ("one-day", "world-home", "data", "world", "world_companionship_stroll.json"),
        ("world", "world_companionship_stroll.json"),
    ):
        st_doc = _read_json_zero_write(root.joinpath(*rel))
        if isinstance(st_doc, Mapping) and isinstance(st_doc.get("active"), Mapping):
            mode = str(st_doc["active"].get("mode") or "").strip().upper()
            if mode in ("WALKING_TOGETHER", "LOOP_STROLL", "WAITING_OUTSIDE", "WAITING_UNDER_EAVES"):
                return True
    return False


def apply_fabric_ripple_to_matter_state(
    day_root: Path | str,
    *,
    sunbeam_zone: Optional[str] = "",
    nightlight_auto_on: bool = False,
    window_state: str = "",
    weather: str = "clear",
    minutes: int = 15,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Apply zero-LLM unified fabric microclimate ripples onto durable v0.8 matter state.

    Invariants:
    - ``llm_calls == 0``
    - Strict symlink & Unified Forget Barrier ``fail_closed`` guard (zero-write on block)
    - 100% zero-write when ``world/v08_matter_space.json`` does not exist
    """

    rpath = Path(day_root).expanduser()
    norm_sunbeam = str(sunbeam_zone).strip() if isinstance(sunbeam_zone, str) and sunbeam_zone.strip() else None
    norm_nightlight = bool(nightlight_auto_on)
    norm_win = str(window_state or "").strip().lower()
    norm_weather = str(weather or "clear").strip().lower() or "clear"

    try:
        if rpath.is_symlink():
            return {
                "ok": False,
                "status": "fail_closed",
                "reason": "SYMLINK_BLOCKED",
                "fail_closed": True,
                "sunbeam_zone": norm_sunbeam,
                "nightlight_auto_on": norm_nightlight,
                "window_state": norm_win,
                "weather": norm_weather,
                "changed_objects": [],
                "fabric_snapshot": None,
                "llm_calls": 0,
            }
        world_dir = rpath / STATE_DIRNAME
        spath = state_path(rpath)
        if (world_dir.exists() and world_dir.is_symlink()) or spath.is_symlink():
            return {
                "ok": False,
                "status": "fail_closed",
                "reason": "SYMLINK_BLOCKED",
                "fail_closed": True,
                "sunbeam_zone": norm_sunbeam,
                "nightlight_auto_on": norm_nightlight,
                "window_state": norm_win,
                "weather": norm_weather,
                "changed_objects": [],
                "fabric_snapshot": None,
                "llm_calls": 0,
            }
    except OSError:
        return {
            "ok": False,
            "status": "fail_closed",
            "reason": "SYMLINK_BLOCKED",
            "fail_closed": True,
            "sunbeam_zone": norm_sunbeam,
            "nightlight_auto_on": norm_nightlight,
            "window_state": norm_win,
            "weather": norm_weather,
            "changed_objects": [],
            "fabric_snapshot": None,
            "llm_calls": 0,
        }

    try:
        from components.life.scripts import v02_representation_lease_forget as _rlf
    except Exception:
        try:
            import v02_representation_lease_forget as _rlf  # type: ignore[no-redef]
        except Exception:
            _rlf = None  # type: ignore[assignment]
    if _rlf is None:
        return {
            "ok": False,
            "status": "fail_closed",
            "reason": "FORGET_BARRIER_CLOSED",
            "fail_closed": True,
            "sunbeam_zone": norm_sunbeam,
            "nightlight_auto_on": norm_nightlight,
            "window_state": norm_win,
            "weather": norm_weather,
            "changed_objects": [],
            "fabric_snapshot": None,
            "llm_calls": 0,
        }
    try:
        barrier = _rlf.load_unified_forget_barrier_readonly(rpath)
    except Exception:
        barrier = {"fail_closed": True}
    if not isinstance(barrier, Mapping) or barrier.get("fail_closed"):
        return {
            "ok": False,
            "status": "fail_closed",
            "reason": "FORGET_BARRIER_CLOSED",
            "fail_closed": True,
            "sunbeam_zone": norm_sunbeam,
            "nightlight_auto_on": norm_nightlight,
            "window_state": norm_win,
            "weather": norm_weather,
            "changed_objects": [],
            "fabric_snapshot": None,
            "llm_calls": 0,
        }

    # Uninitialized matter root MUST stay 100% zero-write (never acquire .lock).
    if not _state_file_exists(rpath):
        return {
            "ok": True,
            "status": "skipped_absent",
            "sunbeam_zone": norm_sunbeam,
            "nightlight_auto_on": norm_nightlight,
            "window_state": norm_win,
            "weather": norm_weather,
            "changed_objects": [],
            "fabric_snapshot": None,
            "llm_calls": 0,
        }

    eff_minutes = max(0, int(minutes))
    with state_file_lock(state_path(rpath)):
        if not _state_file_exists(rpath):
            return {
                "ok": True,
                "status": "skipped_absent",
                "sunbeam_zone": norm_sunbeam,
                "nightlight_auto_on": norm_nightlight,
                "window_state": norm_win,
                "weather": norm_weather,
                "changed_objects": [],
                "fabric_snapshot": None,
                "llm_calls": 0,
            }

        now_dt, now_text = _resolve_now(now_iso)
        if not norm_win:
            env = _read_microzone_env_zero_write(rpath, now_text)
            if isinstance(env, Mapping) and env.get("window_state"):
                norm_win = str(env["window_state"]).strip().lower()

        state = _read_state_zero_write(rpath)
        objects = state.get("matter_objects")
        zones = state.get("zones") if isinstance(state.get("zones"), Mapping) else {}
        journey_doc = _read_neighborhood_journey_zero_write(rpath)
        outdoor_travel_active = _has_active_outdoor_travel_zero_write(rpath, journey_doc)
        rain_splash_active = (
            eff_minutes > 0
            and norm_win in _FABRIC_OPEN_WINDOWS
            and norm_weather in _FABRIC_RAIN_WEATHERS
        )
        cold_outdoor_weather = norm_weather in (
            "breezy_cool",
            "snow",
            "rain",
            "heavy_rain",
            "storm",
            "shower",
            "thunder_blackout",
            "drizzle",
        )

        changed_objects: list[str] = []
        if isinstance(objects, dict) and eff_minutes > 0:
            has_explicit_carried_list = bool(
                isinstance(journey_doc, Mapping)
                and isinstance(journey_doc.get("carried_item_ids"), (list, tuple))
                and len(journey_doc.get("carried_item_ids") or ()) > 0
            )
            for oid in sorted(objects):
                obj = objects[oid]
                if not isinstance(obj, dict) or not _is_active(obj):
                    continue
                if _rlf.is_entity_forget_blocked(obj, barrier) or _rlf.is_entity_forget_blocked(oid, barrier):
                    continue

                obj_changed = False

                # 1) Open/cracked window + heavy/rainy weather smudges unprotected desktop open paper.
                is_paper = bool(obj.get("paper_like")) or str(obj.get("item_kind") or "") == "paper"
                if (
                    rain_splash_active
                    and is_paper
                    and _object_open_state(obj) == "open"
                    and not _is_protected_from_window_rain(state, obj)
                ):
                    target_moisture = "wet" if norm_weather in ("heavy_rain", "storm") else "damp"
                    cur_moisture = str(obj.get("moisture") or "dry")
                    if cur_moisture == "dry" or (cur_moisture == "damp" and target_moisture == "wet"):
                        obj["moisture"] = target_moisture
                        obj["last_moisture_at"] = now_text
                        obj["state_clock_iso"] = now_text
                        obj_changed = True
                    if not bool(obj.get("water_smudged")):
                        obj["water_smudged"] = True
                        obj["state_clock_iso"] = now_text
                        obj_changed = True

                # 2) Accelerate cooling for items carried outdoors on active travel (journey).
                if outdoor_travel_active:
                    loc = _derive_effective_location_readonly(
                        oid,
                        objects,
                        zones_by_id=zones,
                        perspective="partner",
                        journey_doc=journey_doc,
                    )
                    anc_carried = any(
                        bool((objects.get(anc_id) or {}).get("carried_on_journey"))
                        for anc_id in loc["carrier_chain"]
                    )
                    fallback_carrier = (
                        not has_explicit_carried_list
                        and (
                            obj.get("held_by") in ("subject", "partner")
                            or loc["root_carrier_id"] in OUTING_CARRIER_DEFAULTS
                        )
                    )
                    is_carried_outdoors = bool(
                        loc["carried_on_journey"]
                        or obj.get("carried_on_journey")
                        or anc_carried
                        or fallback_carrier
                    )
                    if is_carried_outdoors:
                        cur_thermal = str(obj.get("thermal") or "room")
                        if cur_thermal in ("hot", "warm"):
                            direct_parent = _object(state, obj.get("parent_id"))
                            profile = (
                                obj.get("matter_profile")
                                if isinstance(obj.get("matter_profile"), Mapping)
                                else {}
                            )
                            insulated = bool(
                                obj.get("pocket_insulated")
                                or profile.get("pocket_insulated")
                                or _vessel_has_dry_cloth_cozy(state, obj)
                                or (
                                    direct_parent is not None
                                    and _is_interior_child(obj)
                                    and _vessel_has_dry_cloth_cozy(state, direct_parent)
                                )
                            )
                            outdoor_cool_min = 12.0 if cold_outdoor_weather else 15.0
                            if insulated:
                                outdoor_cool_min *= 2.0
                            elapsed_t = max(
                                float(eff_minutes),
                                _minutes_since(obj.get("last_thermal_at"), now_dt),
                            )
                            new_thermal = cur_thermal
                            if elapsed_t >= outdoor_cool_min:
                                new_thermal = "room"
                            elif cur_thermal == "hot" and elapsed_t >= (outdoor_cool_min * 0.5):
                                new_thermal = "warm"
                            if new_thermal != cur_thermal:
                                obj["thermal"] = new_thermal
                                obj["last_thermal_at"] = now_text
                                obj["state_clock_iso"] = now_text
                                if new_thermal == "room":
                                    obj["scalding_until_iso"] = None
                                    obj["scalding_wait_minutes"] = 0
                                obj_changed = True

                if obj_changed:
                    changed_objects.append(oid)

        snapshot_doc: dict[str, Any] = {
            "sunbeam_zone": norm_sunbeam,
            "nightlight_auto_on": norm_nightlight,
            "updated_at": now_text,
        }
        prev_snap = state.get("fabric_snapshot") if isinstance(state.get("fabric_snapshot"), Mapping) else None
        if changed_objects or prev_snap != snapshot_doc:
            state["fabric_snapshot"] = copy.deepcopy(snapshot_doc)
            _bump(state, now_text)
            _atomic_write_state(rpath, state)

        return {
            "ok": True,
            "status": "applied",
            "sunbeam_zone": norm_sunbeam,
            "nightlight_auto_on": norm_nightlight,
            "window_state": norm_win,
            "weather": norm_weather,
            "changed_objects": changed_objects,
            "fabric_snapshot": snapshot_doc,
            "llm_calls": 0,
        }


def cover_with_plate_lid(
    root: Path | str,
    payload: Optional[Mapping[str, Any]] = None,
    *,
    object_id: Optional[str] = None,
    covered: Optional[bool] = None,
    lid_object_id: Optional[str] = None,
    actor_side: str = "subject",
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Ch.114: Cover or uncover a soup/bowl with an inverted plate lid (50% slower cooling rate).

    Enforces symlink guard and Unified Forget Barrier fail_closed before acquiring lock.
    """
    if actor_side not in ("subject", "partner"):
        raise V08MatterError("FORBIDDEN_ACTOR_SIDE", f"unknown actor_side: {actor_side!r}")

    rpath = Path(root).expanduser()
    try:
        spath = state_path(rpath)
        if rpath.is_symlink() or (spath.parent.exists() and spath.parent.is_symlink()) or spath.is_symlink():
            raise V08MatterError("INVALID_TARGET", "state root or file must not be a symlink", status_code=400)
    except OSError:
        raise V08MatterError("INVALID_TARGET", "symlink check failed on state path", status_code=400)

    try:
        from components.life.scripts import v02_representation_lease_forget as _rlf
    except Exception:
        try:
            import v02_representation_lease_forget as _rlf  # type: ignore[no-redef]
        except Exception:
            _rlf = None  # type: ignore[assignment]
    if _rlf is None:
        raise V08MatterError("FORGET_BARRIER_CLOSED", "forget barrier unavailable", status_code=423)
    try:
        barrier = _rlf.load_unified_forget_barrier_readonly(rpath)
    except Exception:
        barrier = {"fail_closed": True}
    if not isinstance(barrier, Mapping) or barrier.get("fail_closed"):
        raise V08MatterError(
            "FORGET_BARRIER_CLOSED",
            "Unified Forget Barrier is fail-closed",
            status_code=423,
        )

    body: dict[str, Any] = {}
    if payload is not None:
        body = _require_mapping(payload)
        _assert_no_identity_keys(body)

    eff_oid = object_id if object_id is not None else body.get("object_id")
    oid_clean = _text(eff_oid, min_len=1, max_len=64, field="object_id")
    raw_cov = covered
    if raw_cov is None:
        raw_cov = body.get("plate_lid_covered") if body.get("plate_lid_covered") is not None else body.get("covered")
    eff_covered = True if raw_cov is None else _strict_bool(raw_cov, field="plate_lid_covered")
    eff_lid = _optional_text(
        lid_object_id if lid_object_id is not None else body.get("lid_object_id"),
        max_len=64,
        field="lid_object_id",
    )
    eff_op_key = _optional_text(
        operation_key if operation_key is not None else body.get("operation_key"),
        max_len=120,
        field="operation_key",
    )

    now_dt, now_text = _resolve_now(now_iso)
    fingerprint = _fingerprint(
        "cover_with_plate_lid",
        actor_side,
        {"object_id": oid_clean, "plate_lid_covered": eff_covered, "lid_object_id": eff_lid},
    )

    with state_file_lock(state_path(rpath)):
        state = _load_for_write(rpath)
        replay = _check_replay(
            state,
            operation_key=eff_op_key,
            fingerprint=fingerprint,
            root=rpath,
        )
        if replay is not None:
            return replay

        _settle_state(state, now_dt, now_text, env_context=_read_microzone_env_zero_write(rpath, now_text))

        if actor_side == "partner":
            _partner_private_or_missing(state, oid_clean, root=rpath)
            if eff_lid is not None:
                _partner_private_or_missing(state, eff_lid, root=rpath)
            live = state["matter_objects"].get(oid_clean)
            if not isinstance(live, dict) or not _is_active(live):
                raise V08MatterError("OBJECT_NOT_FOUND", "no such object is visible")
            if eff_lid is not None and eff_lid == oid_clean:
                raise V08MatterError("INVALID_TARGET", "lid_object_id must differ from object_id")
            if live.get("subject_last_seen_parent") and not live.get("impression_stale"):
                live["subject_last_seen_snapshot"] = _capture_subject_snapshot(live)
            live["plate_lid_covered"] = eff_covered
            if eff_lid is not None:
                live["plate_lid_object_id"] = eff_lid if eff_covered else None
            elif not eff_covered:
                live.pop("plate_lid_object_id", None)
            live["state_clock_iso"] = now_text
            live["impression_stale"] = True
            eff_cool = _effective_cool_minutes(state, live, env=None, zone_id=_zone_id_for(state, live))
            step_res = {
                "object_id": oid_clean,
                "plate_lid_covered": eff_covered,
                "lid_object_id": eff_lid if eff_covered else None,
                "cooling_rate_multiplier": 0.5 if eff_covered else 1.0,
                "effective_cool_minutes": eff_cool,
            }
        else:
            step_res = _apply_cover_with_plate_lid(
                state,
                rpath,
                {
                    "op": "COVER_WITH_PLATE_LID",
                    "object_id": oid_clean,
                    "plate_lid_covered": eff_covered,
                    "lid_object_id": eff_lid,
                },
                now_text=now_text,
            )

        receipt = {
            "ok": True,
            "status": "applied",
            "action": "cover_with_plate_lid",
            "object_id": oid_clean,
            "plate_lid_covered": bool(step_res["plate_lid_covered"]),
            "lid_object_id": step_res.get("lid_object_id"),
            "cooling_rate_multiplier": float(step_res["cooling_rate_multiplier"]),
            "effective_cool_minutes": float(step_res["effective_cool_minutes"]),
            "at": now_text,
            "already_applied": False,
            "llm_calls": 0,
        }
        _bump(state, now_text)
        if actor_side == "subject":
            _bump_subject_view(state)
        _store_operation(
            state,
            operation_key=eff_op_key,
            fingerprint=fingerprint,
            receipt=receipt,
            committed_at=now_text,
        )
        _atomic_write_state(rpath, state)
        return receipt


# ---------------------------------------------------------------------------
# Wave 55: Ch.99 Open Kitchen Improvisation & Warm-Pot Sharing +
#          Ch.98 Reversible Micro-Renovations & Room Optics/Acoustics
# ---------------------------------------------------------------------------

VALID_MEAL_SLOTS: tuple[str, ...] = (
    "breakfast",
    "brunch",
    "lunch",
    "tea",
    "dinner",
    "supper",
    "late_snack",
)

MICRO_RENOVATION_SPECS: dict[str, dict[str, Any]] = {
    "window_double_shelf": {
        "renovation_kind": "window_double_shelf",
        "label_cn": "窗台双层小木架",
        "host_zone": "window_sill",
        "host_zone_label_cn": "窗台沿",
        "added_capacity_slots": 3,
        "fixture_capacity_slots": 3,
        "sub_zones": {
            "upper_sun": {
                "label_cn": "窗台木架上层向阳格",
                "light_exposure": "sun",
                "capacity_slots": 2,
            },
            "lower_shade": {
                "label_cn": "窗台木架下层背阴格",
                "light_exposure": "shade",
                "capacity_slots": 2,
            },
        },
        "optical_role": "none",
    },
    "door_five_hooks": {
        "renovation_kind": "door_five_hooks",
        "label_cn": "门后五联木挂钩",
        "host_zone": "home_entrance",
        "host_zone_label_cn": "玄关",
        "added_capacity_slots": 5,
        "fixture_capacity_slots": 5,
        "sub_zones": {},
        "optical_role": "none",
    },
    "under_desk_file_basket": {
        "renovation_kind": "under_desk_file_basket",
        "label_cn": "桌下藤编文件筐",
        "host_zone": "home_desk",
        "host_zone_label_cn": "书桌台面",
        "added_capacity_slots": 4,
        "fixture_capacity_slots": 4,
        "sub_zones": {},
        "optical_role": "none",
    },
    "soft_partition_curtain": {
        "renovation_kind": "soft_partition_curtain",
        "label_cn": "书桌与床铺间的棉麻软隔帘",
        "host_zone": "bedside",
        "host_zone_label_cn": "床头角",
        "added_capacity_slots": 0,
        "fixture_capacity_slots": 0,
        "sub_zones": {},
        "optical_role": "bedside_glare_shield",
    },
    "warm_string_lights": {
        "renovation_kind": "warm_string_lights",
        "label_cn": "墙边暖白小串灯",
        "host_zone": "window_sill",
        "host_zone_label_cn": "窗台沿",
        "added_capacity_slots": 0,
        "fixture_capacity_slots": 0,
        "sub_zones": {},
        "optical_role": "warm_ambient_glow",
    },
}

_DISLIKE_TOKEN_ALIASES: dict[str, tuple[str, ...]] = {
    "cilantro": ("cilantro", "coriander", "香菜", "芫荽"),
    "coriander": ("cilantro", "coriander", "香菜", "芫荽"),
    "香菜": ("cilantro", "coriander", "香菜", "芫荽"),
    "scallion": ("scallion", "green_onion", "spring_onion", "葱", "小葱", "香葱", "大葱"),
    "green_onion": ("scallion", "green_onion", "spring_onion", "葱", "小葱", "香葱", "大葱"),
    "葱": ("scallion", "green_onion", "spring_onion", "葱", "小葱", "香葱", "大葱"),
    "garlic": ("garlic", "蒜", "大蒜"),
    "蒜": ("garlic", "蒜", "大蒜"),
    "ginger": ("ginger", "姜", "生姜", "老姜"),
    "姜": ("ginger", "姜", "生姜", "老姜"),
    "celery": ("celery", "芹菜", "西芹", "香芹"),
    "芹菜": ("celery", "芹菜", "西芹", "香芹"),
    "chili": ("chili", "pepper_hot", "辣", "辣椒", "小米辣"),
    "辣": ("chili", "pepper_hot", "辣", "辣椒", "小米辣"),
    "辣椒": ("chili", "pepper_hot", "辣", "辣椒", "小米辣"),
    "bitter_melon": ("bitter_melon", "苦瓜"),
    "苦瓜": ("bitter_melon", "苦瓜"),
}

_KITCHEN_FRIDGE_ZONES: frozenset[str] = frozenset({"fridge_main", "home_fridge"})
_KITCHEN_PANTRY_ZONES: frozenset[str] = frozenset({
    "pantry",
    "kitchen_pantry",
    "storage_cabinet",
    "kitchen_counter",
})
_KITCHEN_SOURCE_ZONES: frozenset[str] = _KITCHEN_FRIDGE_ZONES | _KITCHEN_PANTRY_ZONES

_STAPLE_TOKENS: tuple[str, ...] = (
    "米", "饭", "面", "乌冬", "挂面", "拉面", "米粉", "粉丝", "年糕",
    "吐司", "面包", "馒头", "燕麦", "麦片", "土豆", "马铃薯", "红薯",
    "南瓜", "玉米", "芋头", "rice", "noodle", "udon", "pasta", "bread",
    "oat", "potato", "sweet_potato", "pumpkin", "corn", "staple", "grain",
)
_VEG_SOY_FUNGI_TOKENS: tuple[str, ...] = (
    "豆腐", "豆干", "腐竹", "千张", "豆皮", "毛豆", "豆芽", "纳豆",
    "香菇", "平菇", "金针菇", "杏鲍菇", "木耳", "菌", "菇",
    "番茄", "西红柿", "青菜", "白菜", "小白菜", "菠菜", "生菜", "油菜",
    "包菜", "卷心菜", "西兰花", "花菜", "黄瓜", "白萝卜", "胡萝卜", "萝卜",
    "茄子", "青椒", "甜椒", "芦笋", "莲藕", "春笋", "冬笋", "笋", "海带",
    "紫菜", "裙带菜", "菜", "tofu", "soy", "bean", "mushroom", "fungi",
    "tomato", "cabbage", "spinach", "greens", "radish", "carrot", "veg",
)
_SEASONING_TOKENS: tuple[str, ...] = (
    "葱", "小葱", "香葱", "姜", "生姜", "蒜", "盐", "海盐", "酱油", "生抽",
    "味噌", "大酱", "豆瓣", "香油", "麻油", "橄榄油", "醋", "米醋", "陈醋",
    "胡椒", "黑胡椒", "白胡椒", "花椒", "八角", "咖喱", "辣椒", "紫苏",
    "罗勒", "迷迭香", "薄荷", "百里香", "香料", "调料", "高汤昆布",
    "scallion", "onion", "ginger", "garlic", "salt", "soy_sauce", "miso",
    "vinegar", "sesame_oil", "oil", "pepper", "curry", "herb", "spice",
    "seasoning", "condiment", "aromatic",
)
_AROMATIC_SCALLION_TOKENS: tuple[str, ...] = (
    "葱", "小葱", "香葱", "大葱", "scallion", "green_onion", "spring_onion",
)
_AROMATIC_ANY_TOKENS: tuple[str, ...] = (
    "葱", "小葱", "香葱", "大葱", "姜", "生姜", "蒜", "紫苏", "罗勒",
    "迷迭香", "香菜", "scallion", "green_onion", "ginger", "garlic", "herb",
)


def _check_matter_symlink_and_barrier(
    day_root: Path | str,
) -> tuple[Path, Optional[dict[str, Any]], Optional[Mapping[str, Any]]]:
    """Validate symlink chain and Unified Forget Barrier without touching disk."""
    rpath = Path(day_root).expanduser()
    try:
        if rpath.is_symlink():
            return rpath, {
                "ok": False,
                "status": "fail_closed",
                "reason": "SYMLINK_BLOCKED",
                "reason_code": "SYMLINK_BLOCKED",
                "fail_closed": True,
                "llm_calls": 0,
            }, None
        world_dir = rpath / STATE_DIRNAME
        spath = state_path(rpath)
        if (world_dir.exists() and world_dir.is_symlink()) or spath.is_symlink():
            return rpath, {
                "ok": False,
                "status": "fail_closed",
                "reason": "SYMLINK_BLOCKED",
                "reason_code": "SYMLINK_BLOCKED",
                "fail_closed": True,
                "llm_calls": 0,
            }, None
    except OSError:
        return rpath, {
            "ok": False,
            "status": "fail_closed",
            "reason": "SYMLINK_BLOCKED",
            "reason_code": "SYMLINK_BLOCKED",
            "fail_closed": True,
            "llm_calls": 0,
        }, None

    try:
        from components.life.scripts import v02_representation_lease_forget as _rlf_mod
    except Exception:
        try:
            import v02_representation_lease_forget as _rlf_mod  # type: ignore[no-redef]
        except Exception:
            _rlf_mod = None  # type: ignore[assignment]
    if _rlf_mod is None:
        return rpath, {
            "ok": False,
            "status": "fail_closed",
            "reason": "FORGET_BARRIER_CLOSED",
            "reason_code": "FORGET_BARRIER_CLOSED",
            "fail_closed": True,
            "llm_calls": 0,
        }, None
    try:
        barrier = _rlf_mod.load_unified_forget_barrier_readonly(rpath)
    except Exception:
        barrier = {"fail_closed": True}
    if not isinstance(barrier, Mapping) or barrier.get("fail_closed"):
        return rpath, {
            "ok": False,
            "status": "fail_closed",
            "reason": "FORGET_BARRIER_CLOSED",
            "reason_code": "FORGET_BARRIER_CLOSED",
            "fail_closed": True,
            "llm_calls": 0,
        }, None
    return rpath, None, barrier


def _is_barrier_entity_blocked(entity: Any, oid: str, barrier: Mapping[str, Any]) -> bool:
    try:
        from components.life.scripts import v02_representation_lease_forget as _rlf_mod
    except Exception:
        try:
            import v02_representation_lease_forget as _rlf_mod  # type: ignore[no-redef]
        except Exception:
            return False
    return bool(
        _rlf_mod.is_entity_forget_blocked(entity, barrier)
        or (oid and _rlf_mod.is_entity_forget_blocked(oid, barrier))
    )


def _expand_dislike_terms(
    dislikes: Any,
    state: Mapping[str, Any],
    root: Path,
) -> list[str]:
    terms: list[str] = []

    def _add(raw_val: Any) -> None:
        txt = str(raw_val or "").strip().lower()
        if not txt:
            return
        if txt not in terms:
            terms.append(txt)
        for alias in _DISLIKE_TOKEN_ALIASES.get(txt, ()):
            al = alias.lower()
            if al not in terms:
                terms.append(al)

    if isinstance(dislikes, str):
        _add(dislikes)
    elif isinstance(dislikes, Sequence) and not isinstance(dislikes, (bytes, bytearray)):
        for item in dislikes:
            _add(item)

    prefs = state.get("dietary_preferences")
    if isinstance(prefs, Mapping):
        for item in prefs.get("avoid_ingredients") or ():
            _add(item)

    diet_doc = _read_json_zero_write(root / "phone" / "dietary_rules.json")
    if isinstance(diet_doc, Mapping):
        for k in ("avoid", "avoid_ingredients", "dislikes"):
            seq = diet_doc.get(k)
            if isinstance(seq, Sequence) and not isinstance(seq, (str, bytes)):
                for item in seq:
                    _add(item)
    return terms


def _classify_pantry_bucket(obj: Mapping[str, Any]) -> Optional[str]:
    explicit = str(obj.get("food_bucket") or obj.get("bucket") or "").strip().lower()
    if explicit in ("staple", "grain", "carb"):
        return "staple"
    if explicit in ("veg", "soy", "fungi", "veg_soy_fungi", "vegetable"):
        return "veg_soy_fungi"
    if explicit in ("seasoning", "condiment", "aromatic", "spice"):
        return "seasoning"

    kind = str(obj.get("item_kind") or "").strip().lower()
    if kind in ("vessel", "paper", "keepsake", "tool", "drink"):
        return None
    corpus = " ".join(
        str(obj.get(k) or "")
        for k in ("object_id", "label_cn", "name_cn", "name", "category")
    ).lower()
    tags = obj.get("tags")
    if isinstance(tags, Sequence) and not isinstance(tags, (str, bytes)):
        corpus += " " + " ".join(str(x or "").lower() for x in tags)

    if bool(obj.get("is_seasoning")) or any(tok in corpus for tok in _SEASONING_TOKENS):
        return "seasoning"
    if kind == "prepared_food":
        return "leftover_dish"
    if any(tok in corpus for tok in _STAPLE_TOKENS):
        return "staple"
    if any(tok in corpus for tok in _VEG_SOY_FUNGI_TOKENS):
        return "veg_soy_fungi"
    if kind == "ingredient":
        return "veg_soy_fungi"
    return None


def _short_food_label(obj: Mapping[str, Any]) -> str:
    raw = str(obj.get("label_cn") or obj.get("name_cn") or obj.get("name") or obj.get("object_id") or "家常菜").strip()
    for prefix in ("半颗", "半把", "半块", "半碗", "昨晚剩的", "剩的", "微蔫的", "快蔫的", "新鲜的", "新鲜", "一小把", "一盒", "一袋", "一瓶"):
        if raw.startswith(prefix) and len(raw) > len(prefix):
            raw = raw[len(prefix):].strip()
    return raw[:14] or "时蔬"


def _decrement_ingredient_unit(live: dict[str, Any]) -> bool:
    """Decrement portions_left / portions / remaining_uses by 1; return True if fully depleted."""
    p_left: Optional[int] = None
    for key in ("portions_left", "portions", "remaining_uses"):
        val = live.get(key)
        if isinstance(val, int) and not isinstance(val, bool):
            p_left = val
            break
    if p_left is None:
        p_left = 1
    new_left = max(0, p_left - 1)
    if "portions_left" in live or p_left is not None:
        live["portions_left"] = new_left
    if "portions" in live and isinstance(live.get("portions"), int):
        live["portions"] = new_left
    if "remaining_uses" in live and isinstance(live.get("remaining_uses"), int):
        live["remaining_uses"] = new_left
    if new_left <= 0:
        live["consumed"] = True
        live["parent_id"] = None
        return True
    return False


def improvise_home_meal_from_pantry(
    day_root: Path | str,
    *,
    meal_slot: str = "dinner",
    prefer_leftovers: bool = True,
    dislikes: Sequence[str] = (),
    actor_side: str = "subject",
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Ch.99: Improvise a plant-based 2-portion home meal from fridge leftovers & pantry.

    Invariants:
    - ``llm_calls == 0``
    - Strict symlink & Unified Forget Barrier ``fail_closed`` guard (zero-write)
    - Returns ``status="skipped_absent"`` zero-write when ``world/v08_matter_space.json`` is absent
    - Prioritizes non-spoiled leftovers / near-aging (``aging`` / ``wilted``) items in ``fridge_main``
    - Combines 1..4 plant-based items across ``staple + veg/soy/fungi + seasoning + cook_method``
    - Produces honest missing-condiment variant names (e.g. ``清淡无葱版...``) respecting ``dislikes``
    - Places 2-portion warm/hot dish on ``hearth_table`` (1 consumed, ``portions=1`` warm for partner)
      and places a soiled bowl in ``kitchen_sink``.
    """
    norm_actor = "subject" if str(actor_side or "subject").strip().lower() == "her" else str(actor_side or "subject").strip().lower()
    if norm_actor not in ("subject", "partner"):
        raise V08MatterError("FORBIDDEN_ACTOR_SIDE", f"unknown actor_side: {actor_side!r}")
    norm_slot = _text(meal_slot, min_len=1, max_len=24, field="meal_slot").lower()
    pref_leftovers = _strict_bool(prefer_leftovers, field="prefer_leftovers")
    eff_op_key = _optional_text(operation_key, max_len=120, field="operation_key")

    rpath, fail_doc, barrier = _check_matter_symlink_and_barrier(day_root)
    if fail_doc is not None or barrier is None:
        out_fc = dict(fail_doc or {"ok": False, "status": "fail_closed", "fail_closed": True, "llm_calls": 0})
        out_fc["action"] = "improvise_home_meal_from_pantry"
        out_fc["meal_slot"] = norm_slot
        out_fc["zero_write"] = True
        return out_fc

    if not _state_file_exists(rpath):
        return {
            "ok": True,
            "status": "skipped_absent",
            "action": "improvise_home_meal_from_pantry",
            "meal_slot": norm_slot,
            "dish_object_id": None,
            "dish_name_cn": "",
            "used_ingredient_ids": [],
            "zero_write": True,
            "llm_calls": 0,
        }

    raw_dislike_list = (
        [dislikes]
        if isinstance(dislikes, str)
        else [str(x).strip() for x in dislikes if str(x or "").strip()]
    )
    fingerprint = _fingerprint(
        "improvise_home_meal_from_pantry",
        norm_actor,
        {
            "meal_slot": norm_slot,
            "prefer_leftovers": pref_leftovers,
            "dislikes": sorted(raw_dislike_list),
        },
    )

    with state_file_lock(state_path(rpath)):
        if not _state_file_exists(rpath):
            return {
                "ok": True,
                "status": "skipped_absent",
                "action": "improvise_home_meal_from_pantry",
                "meal_slot": norm_slot,
                "dish_object_id": None,
                "dish_name_cn": "",
                "used_ingredient_ids": [],
                "llm_calls": 0,
            }

        now_dt, now_text = _resolve_now(now_iso)
        state = _read_state_zero_write(rpath)
        replay = _check_replay(
            state,
            operation_key=eff_op_key,
            fingerprint=fingerprint,
            root=rpath,
        )
        if replay is not None:
            rep_out = dict(replay)
            rep_out["idempotent_replay"] = True
            return rep_out

        # Snapshot pre-settle freshness so fixture-authored 'aging'/'wilted'/'spoiled'
        # without shelf_life_hours is never erased by _settle_state.
        pre_freshness: dict[str, str] = {}
        raw_objs_pre = state.get("matter_objects")
        if isinstance(raw_objs_pre, Mapping):
            for oid, orow in raw_objs_pre.items():
                if isinstance(orow, Mapping):
                    fval = str(orow.get("freshness") or "").strip().lower()
                    if fval in ("aging", "wilted", "spoiled"):
                        pre_freshness[str(oid)] = fval

        _settle_state(state, now_dt, now_text, env_context=_read_microzone_env_zero_write(rpath, now_text))
        objects = state.setdefault("matter_objects", {})
        for oid, saved_f in pre_freshness.items():
            live_o = objects.get(oid)
            if isinstance(live_o, dict):
                cur_f = str(live_o.get("freshness") or "")
                if saved_f == "spoiled" or cur_f == "non_perishable":
                    live_o["freshness"] = saved_f

        dislike_terms = _expand_dislike_terms(raw_dislike_list, state, rpath)
        skipped_disliked_ids: list[str] = []
        skipped_spoiled_ids: list[str] = []

        leftover_dishes: list[tuple[str, dict[str, Any]]] = []
        aging_fridge_items: list[tuple[str, dict[str, Any], str]] = []
        bucket_pools: dict[str, list[tuple[str, dict[str, Any]]]] = {
            "staple": [],
            "veg_soy_fungi": [],
            "seasoning": [],
        }

        for oid in sorted(objects):
            obj = objects[oid]
            if not isinstance(obj, dict) or not _is_active(obj):
                continue
            if _is_private_object(state, obj) or _is_barrier_entity_blocked(obj, oid, barrier):
                continue
            parent_id = str(obj.get("parent_id") or "")
            eff_zone = str(_zone_id_for(state, obj) or parent_id)
            in_fridge = (
                parent_id in _KITCHEN_FRIDGE_ZONES
                or eff_zone in _KITCHEN_FRIDGE_ZONES
                or _ambient_for(state, obj) == "cold"
            )
            in_pantry = (
                parent_id in _KITCHEN_PANTRY_ZONES
                or eff_zone in _KITCHEN_PANTRY_ZONES
            )
            if not (in_fridge or in_pantry):
                continue

            freshness_now = str(obj.get("freshness") or "fresh").strip().lower()
            cond_now = str(obj.get("condition") or "").strip().lower()
            if freshness_now == "spoiled" or cond_now == "spoiled":
                skipped_spoiled_ids.append(oid)
                continue

            p_avail = obj.get("portions_left")
            if p_avail is None:
                p_avail = obj.get("portions", obj.get("remaining_uses"))
            if isinstance(p_avail, int) and not isinstance(p_avail, bool) and p_avail <= 0:
                continue

            corpus_parts = [
                oid,
                str(obj.get("label_cn") or ""),
                str(obj.get("name_cn") or ""),
                str(obj.get("name") or ""),
            ]
            for seq_k in ("ingredients", "tags"):
                seq_v = obj.get(seq_k)
                if isinstance(seq_v, Sequence) and not isinstance(seq_v, (str, bytes)):
                    corpus_parts.extend(str(x or "") for x in seq_v)
            corpus = " ".join(corpus_parts).lower()

            if obj.get("contains_meat") is True or any(mk in corpus for mk in _MEAT_DIET_KEYWORDS):
                continue
            if dislike_terms and any(dt in corpus for dt in dislike_terms):
                skipped_disliked_ids.append(oid)
                continue

            bucket = _classify_pantry_bucket(obj)
            if bucket is None:
                continue

            is_near_aging = freshness_now in ("aging", "wilted") or cond_now in ("aging", "wilted")
            is_leftover = (
                bucket == "leftover_dish"
                or bool(obj.get("is_leftover"))
                or "剩" in str(obj.get("label_cn") or "")
            )

            if in_fridge and is_leftover:
                leftover_dishes.append((oid, obj))
            elif in_fridge and is_near_aging and bucket in bucket_pools:
                # Prioritize explicit fridge_main items ahead of home_fridge
                aging_fridge_items.append((oid, obj, bucket))
                bucket_pools[bucket].insert(0, (oid, obj))
            elif bucket in bucket_pools:
                bucket_pools[bucket].append((oid, obj))

        # Sort fridge_main ahead of fallback zones inside aging_fridge_items & leftover_dishes
        leftover_dishes.sort(key=lambda pair: (0 if str(pair[1].get("parent_id") or "") == "fridge_main" else 1, pair[0]))
        aging_fridge_items.sort(key=lambda tup: (0 if str(tup[1].get("parent_id") or "") == "fridge_main" else 1, tup[0]))

        chosen: list[tuple[str, dict[str, Any], str]] = []
        chosen_ids: set[str] = set()
        used_leftovers = False

        if pref_leftovers and leftover_dishes:
            loid, lobj = leftover_dishes[0]
            chosen.append((loid, lobj, "leftover_dish"))
            chosen_ids.add(loid)
            used_leftovers = True
            # Optionally pair with one non-disliked seasoning or near-aging veg if available
            for aoid, aobj, abkt in aging_fridge_items:
                if len(chosen) >= 2:
                    break
                if aoid not in chosen_ids and abkt != "seasoning":
                    chosen.append((aoid, aobj, abkt))
                    chosen_ids.add(aoid)
            if bucket_pools["seasoning"] and len(chosen) < 3:
                soid, sobj = bucket_pools["seasoning"][0]
                if soid not in chosen_ids:
                    chosen.append((soid, sobj, "seasoning"))
                    chosen_ids.add(soid)
        else:
            if pref_leftovers and aging_fridge_items:
                for aoid, aobj, abkt in aging_fridge_items:
                    if len(chosen) >= 2:
                        break
                    if aoid not in chosen_ids:
                        chosen.append((aoid, aobj, abkt))
                        chosen_ids.add(aoid)
                        used_leftovers = True

            for target_bkt in ("staple", "veg_soy_fungi", "seasoning"):
                if len(chosen) >= 4:
                    break
                has_bkt = any(b == target_bkt for _, _, b in chosen)
                if has_bkt and target_bkt != "veg_soy_fungi":
                    continue
                for cand_id, cand_obj in bucket_pools[target_bkt]:
                    if cand_id not in chosen_ids:
                        chosen.append((cand_id, cand_obj, target_bkt))
                        chosen_ids.add(cand_id)
                        break

            # If we still have < 2 items and extra veg/soy/fungi exist, add one more up to 4
            if len(chosen) < 4:
                for cand_id, cand_obj in bucket_pools["veg_soy_fungi"]:
                    if cand_id not in chosen_ids:
                        chosen.append((cand_id, cand_obj, "veg_soy_fungi"))
                        chosen_ids.add(cand_id)
                        break

            if not chosen and leftover_dishes:
                loid, lobj = leftover_dishes[0]
                chosen.append((loid, lobj, "leftover_dish"))
                chosen_ids.add(loid)
                used_leftovers = True

        if not chosen:
            return {
                "ok": False,
                "status": "pantry_empty",
                "reason_code": "NO_USABLE_INGREDIENTS",
                "action": "improvise_home_meal_from_pantry",
                "meal_slot": norm_slot,
                "skipped_disliked_ids": skipped_disliked_ids,
                "skipped_spoiled_ids": skipped_spoiled_ids,
                "llm_calls": 0,
            }

        chosen = chosen[:4]
        buckets_used = []
        for _, _, bkt in chosen:
            if bkt not in buckets_used:
                buckets_used.append(bkt)

        chosen_corpus = " ".join(
            f"{oid} {str(o.get('label_cn') or '')} {str(o.get('name_cn') or '')}"
            for oid, o, _ in chosen
        ).lower()
        has_seasoning_bucket = any(b == "seasoning" for _, _, b in chosen)
        has_scallion = any(tok in chosen_corpus for tok in _AROMATIC_SCALLION_TOKENS)
        has_any_aromatic = any(tok in chosen_corpus for tok in _AROMATIC_ANY_TOKENS)

        missing_condiments: list[str] = []
        if not has_scallion:
            missing_condiments.append("葱")
        if not has_seasoning_bucket:
            missing_condiments.append("基础调味")
        missing_condiment_variant = bool(not has_seasoning_bucket or not has_any_aromatic)

        # Determine cook_method & dish core name from chosen items
        staple_items = [o for _, o, b in chosen if b == "staple"]
        veg_items = [o for _, o, b in chosen if b == "veg_soy_fungi"]
        leftover_objs = [o for _, o, b in chosen if b == "leftover_dish"]

        if leftover_objs:
            cook_method = "gentle_reheat"
            cook_label_cn = "温锅热透"
            base_name = _short_food_label(leftover_objs[0])
            if veg_items:
                core_dish_cn = f"{_short_food_label(veg_items[0])}烩{base_name}"
            else:
                core_dish_cn = f"回锅热{base_name}"
        elif staple_items:
            st_lbl = _short_food_label(staple_items[0])
            veg_lbl = "双蔬" if len(veg_items) >= 2 else (_short_food_label(veg_items[0]) if veg_items else "时蔬")
            if len(veg_items) >= 2:
                veg_lbl = f"{_short_food_label(veg_items[0])}{_short_food_label(veg_items[1])}"
            if any(k in st_lbl for k in ("面", "乌冬", "粉", "粉丝")):
                cook_method = "simmer_broth"
                cook_label_cn = "清汤慢煮"
                core_dish_cn = f"{veg_lbl}热汤{st_lbl}"
            elif any(k in st_lbl for k in ("米", "饭", "燕麦", "麦片")):
                cook_method = "warm_pot_braise"
                cook_label_cn = "暖锅焖煮"
                core_dish_cn = f"{veg_lbl}焖{st_lbl}"
            else:
                cook_method = "pan_sear_stew"
                cook_label_cn = "温锅慢炖"
                core_dish_cn = f"{veg_lbl}配{st_lbl}"
        else:
            labels = [_short_food_label(o) for _, o, b in chosen if b != "seasoning"]
            if not labels:
                labels = [_short_food_label(chosen[0][1])]
            joined_veg = "".join(labels[:2])
            if norm_slot in ("breakfast", "late_snack"):
                cook_method = "simmer_broth"
                cook_label_cn = "小锅慢煮"
                core_dish_cn = f"{joined_veg}暖汤"
            else:
                cook_method = "home_stir_stew"
                cook_label_cn = "家常慢炖"
                core_dish_cn = f"{joined_veg}暖锅煲"

        if missing_condiment_variant:
            dish_name_cn = f"清淡无葱版{core_dish_cn}"
        elif has_scallion:
            dish_name_cn = f"葱香家常{core_dish_cn}"
        else:
            dish_name_cn = f"家常温润{core_dish_cn}"
        dish_name_cn = dish_name_cn[:56]

        consumed_ids: list[str] = []
        depleted_ids: list[str] = []
        for cid, cobj, _ in chosen:
            consumed_ids.append(cid)
            if _decrement_ingredient_unit(cobj):
                depleted_ids.append(cid)
            else:
                cobj["state_clock_iso"] = now_text
                if norm_actor == "subject":
                    _refresh_subject_belief(cobj)
                else:
                    cobj["impression_stale"] = True

        # Ensure hearth_table and kitchen_sink zones exist and have room
        zones = state.setdefault("zones", {})
        if "hearth_table" not in zones:
            zones["hearth_table"] = _zone_row(
                "hearth_table",
                "餐桌暖灯旁",
                ambient_zone="room",
                water_source=False,
                capacity_slots=6,
            )
        else:
            cur_ht_used = len(_children_of(state, "hearth_table"))
            if int(zones["hearth_table"].get("capacity_slots") or 0) <= cur_ht_used:
                zones["hearth_table"]["capacity_slots"] = cur_ht_used + 2

        if "kitchen_sink" not in zones:
            zones["kitchen_sink"] = _zone_row(
                "kitchen_sink",
                "厨房水槽",
                ambient_zone="room",
                water_source=True,
                capacity_slots=6,
            )
        else:
            cur_sink_used = len(_children_of(state, "kitchen_sink"))
            if int(zones["kitchen_sink"].get("capacity_slots") or 0) <= cur_sink_used:
                zones["kitchen_sink"]["capacity_slots"] = cur_sink_used + 2

        rev_next = int(state.get("revision") or 0) + 1
        dish_id = _new_object_id("meal", norm_slot, dish_name_cn, now_text, rev_next)
        reserved_for = "partner" if norm_actor == "subject" else "subject"
        dish_row = _object_row(
            dish_id,
            dish_name_cn,
            item_kind="prepared_food",
            parent_id="hearth_table",
            capacity_slots=0,
        )
        dish_row["cook_state"] = "cooked"
        dish_row["thermal"] = "warm"
        dish_row["freshness"] = "fresh"
        dish_row["shelf_life_hours"] = _DEFAULT_COOKED_SHELF_LIFE_HOURS
        dish_row["freshness_anchor_at"] = now_text
        dish_row["freshness_settled_at"] = now_text
        dish_row["effective_exposure_hours"] = 0.0
        dish_row["portions_total"] = 2
        dish_row["portions_left"] = 1
        dish_row["portions"] = 1
        dish_row["plate_lid_covered"] = True
        dish_row["kept_warm_for"] = reserved_for
        dish_row["meal_slot"] = norm_slot
        dish_row["cook_method"] = cook_method
        dish_row["missing_condiment_variant"] = missing_condiment_variant
        dish_row["placed_at"] = now_text
        dish_row["last_thermal_at"] = now_text
        dish_row["last_moisture_at"] = now_text
        dish_row["state_clock_iso"] = now_text
        _refresh_subject_belief(dish_row)
        objects[dish_id] = dish_row

        bowl_id = _new_object_id("soiled_bowl", norm_slot, now_text, rev_next)
        bowl_row = _object_row(
            bowl_id,
            f"吃完{dish_name_cn[:12]}待洗的瓷碗",
            item_kind="vessel",
            parent_id="kitchen_sink",
            capacity_slots=1,
        )
        bowl_row["cleanliness"] = "soiled"
        bowl_row["moisture"] = "damp"
        bowl_row["placed_at"] = now_text
        bowl_row["last_thermal_at"] = now_text
        bowl_row["last_moisture_at"] = now_text
        bowl_row["state_clock_iso"] = now_text
        _refresh_subject_belief(bowl_row)
        objects[bowl_id] = bowl_row

        receipt: dict[str, Any] = {
            "ok": True,
            "status": "applied",
            "action": "improvise_home_meal_from_pantry",
            "idempotent_replay": False,
            "already_applied": False,
            "meal_slot": norm_slot,
            "actor_side": norm_actor,
            "dish_object_id": dish_id,
            "dish_name_cn": dish_name_cn,
            "dish_label_cn": dish_name_cn,
            "target_zone": "hearth_table",
            "thermal": "warm",
            "portions_cooked": 2,
            "portions_consumed": 1,
            "portions_remaining": 1,
            "portions": 1,
            "kept_warm_for": reserved_for,
            "used_leftovers": used_leftovers,
            "used_ingredient_ids": consumed_ids,
            "depleted_ingredient_ids": depleted_ids,
            "buckets_used": buckets_used,
            "cook_method": cook_method,
            "cook_method_label_cn": cook_label_cn,
            "missing_condiment_variant": missing_condiment_variant,
            "missing_condiments": missing_condiments,
            "skipped_disliked_ids": skipped_disliked_ids,
            "skipped_spoiled_ids": skipped_spoiled_ids,
            "soiled_bowl_object_id": bowl_id,
            "sink_zone": "kitchen_sink",
            "at": now_text,
            "llm_calls": 0,
        }
        _bump(state, now_text)
        if norm_actor == "subject":
            _bump_subject_view(state)
        _store_operation(
            state,
            operation_key=eff_op_key,
            fingerprint=fingerprint,
            receipt=receipt,
            committed_at=now_text,
        )
        _atomic_write_state(rpath, state)
        return receipt


def read_installed_micro_renovations_zero_write(day_root: Path | str) -> dict[str, Any]:
    """Pure zero-write inspection of installed Ch.98 reversible micro-renovations."""
    rpath, fail_doc, barrier = _check_matter_symlink_and_barrier(day_root)
    if fail_doc is not None or barrier is None:
        return {
            "ok": False,
            "fail_closed": True,
            "installed_kinds": [],
            "renovations": {},
            "soft_partition_curtain": False,
            "warm_string_lights": False,
            "window_double_shelf": False,
            "llm_calls": 0,
            "zero_write": True,
        }
    if not _state_file_exists(rpath):
        return {
            "ok": True,
            "fail_closed": False,
            "installed_kinds": [],
            "renovations": {},
            "soft_partition_curtain": False,
            "warm_string_lights": False,
            "window_double_shelf": False,
            "llm_calls": 0,
            "zero_write": True,
        }
    state = _read_state_zero_write(rpath)
    raw_renos = state.get("micro_renovations") if isinstance(state.get("micro_renovations"), Mapping) else {}
    installed: dict[str, dict[str, Any]] = {}
    for rk, rdoc in sorted(raw_renos.items()):
        if rk not in MICRO_RENOVATION_SPECS or not isinstance(rdoc, Mapping):
            continue
        if not bool(rdoc.get("installed", True)):
            continue
        if _is_barrier_entity_blocked(rdoc, rk, barrier):
            continue
        installed[rk] = copy.deepcopy(dict(rdoc))

    # Also detect fixture objects if authored directly in matter_objects
    objs = state.get("matter_objects")
    if isinstance(objs, Mapping):
        for rk in MICRO_RENOVATION_SPECS:
            if rk in installed:
                continue
            cand_obj = objs.get(rk) or objs.get(f"reno_{rk}")
            if isinstance(cand_obj, Mapping) and _is_active(cand_obj) and not _is_barrier_entity_blocked(cand_obj, rk, barrier):
                installed[rk] = {
                    "renovation_kind": rk,
                    "installed": True,
                    "object_id": str(cand_obj.get("object_id") or rk),
                    "label_cn": str(cand_obj.get("label_cn") or MICRO_RENOVATION_SPECS[rk]["label_cn"]),
                }

    kinds_sorted = sorted(installed.keys())
    return {
        "ok": True,
        "fail_closed": False,
        "installed_kinds": kinds_sorted,
        "renovations": installed,
        "soft_partition_curtain": "soft_partition_curtain" in installed,
        "warm_string_lights": "warm_string_lights" in installed,
        "window_double_shelf": "window_double_shelf" in installed,
        "llm_calls": 0,
        "zero_write": True,
    }


def _ensure_relocation_zone(state: dict[str, Any], zone_id: str, label_cn: str, min_free: int = 2) -> str:
    zones = state.setdefault("zones", {})
    if zone_id not in zones:
        zones[zone_id] = _zone_row(
            zone_id,
            label_cn,
            ambient_zone="room",
            water_source=False,
            capacity_slots=max(8, min_free + 4),
        )
    else:
        used = len(_children_of(state, zone_id))
        cap = int(zones[zone_id].get("capacity_slots") or 0)
        if cap < used + min_free:
            zones[zone_id]["capacity_slots"] = used + min_free + 2
    return zone_id


def install_or_remove_micro_renovation(
    day_root: Path | str,
    *,
    renovation_kind: str,
    op: str = "install",
    actor_side: str = "partner",
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Ch.98: Install or 100%-reversibly remove a room micro-renovation fixture.

    Supported ``renovation_kind``:
    - ``window_double_shelf`` (+3 capacity with ``upper_sun`` / ``lower_shade``)
    - ``door_five_hooks``
    - ``under_desk_file_basket``
    - ``soft_partition_curtain`` (shields ``bedside`` from ``desk`` lamp glare at night)
    - ``warm_string_lights`` (adds soft warm ambient glow at dusk/night)

    On ``op="remove"``, safely relocates any child items to ``desk_surface`` / ``storage_cabinet``.
    """
    norm_actor = "subject" if str(actor_side or "partner").strip().lower() == "her" else str(actor_side or "partner").strip().lower()
    if norm_actor not in ("subject", "partner"):
        raise V08MatterError("FORBIDDEN_ACTOR_SIDE", f"unknown actor_side: {actor_side!r}")
    norm_kind = _choice(renovation_kind, tuple(MICRO_RENOVATION_SPECS.keys()), field="renovation_kind")
    norm_op = _choice(str(op or "install").strip().lower(), ("install", "remove"), field="op")
    eff_op_key = _optional_text(operation_key, max_len=120, field="operation_key")

    rpath = Path(day_root).expanduser()
    try:
        spath = state_path(rpath)
        if rpath.is_symlink() or (spath.parent.exists() and spath.parent.is_symlink()) or spath.is_symlink():
            raise V08MatterError("INVALID_TARGET", "state root or file must not be a symlink", status_code=400)
    except OSError:
        raise V08MatterError("INVALID_TARGET", "symlink check failed on state path", status_code=400)

    _, fail_doc, _barrier = _check_matter_symlink_and_barrier(rpath)
    if fail_doc is not None:
        reason_c = str(fail_doc.get("reason_code") or "FORGET_BARRIER_CLOSED")
        st_c = 400 if reason_c == "SYMLINK_BLOCKED" else 423
        raise V08MatterError(reason_c, f"micro-renovation blocked: {reason_c}", status_code=st_c)

    if norm_op == "remove" and not _state_file_exists(rpath):
        return {
            "ok": True,
            "status": "noop_not_installed",
            "action": "install_or_remove_micro_renovation",
            "renovation_kind": norm_kind,
            "op": "remove",
            "installed": False,
            "relocated_items": [],
            "llm_calls": 0,
        }

    spec = MICRO_RENOVATION_SPECS[norm_kind]
    fingerprint = _fingerprint(
        "install_or_remove_micro_renovation",
        norm_actor,
        {"renovation_kind": norm_kind, "op": norm_op},
    )

    with state_file_lock(state_path(rpath)):
        now_dt, now_text = _resolve_now(now_iso)
        state = _load_for_write(rpath)
        replay = _check_replay(
            state,
            operation_key=eff_op_key,
            fingerprint=fingerprint,
            root=rpath,
        )
        if replay is not None:
            rep_out = dict(replay)
            rep_out["idempotent_replay"] = True
            return rep_out

        _settle_state(state, now_dt, now_text, env_context=_read_microzone_env_zero_write(rpath, now_text))
        zones = state.setdefault("zones", {})
        objects = state.setdefault("matter_objects", {})
        renos = state.setdefault("micro_renovations", {})
        host_zone = str(spec["host_zone"])
        added_cap = int(spec["added_capacity_slots"])
        fixture_cap = int(spec["fixture_capacity_slots"])
        sub_zones_spec: Mapping[str, Any] = spec["sub_zones"]

        if host_zone not in zones:
            zones[host_zone] = _zone_row(
                host_zone,
                str(spec["host_zone_label_cn"]),
                ambient_zone="room",
                water_source=False,
                capacity_slots=4,
            )

        existing_reno = renos.get(norm_kind) if isinstance(renos.get(norm_kind), Mapping) else None
        currently_installed = bool(existing_reno and existing_reno.get("installed")) or (
            isinstance(objects.get(norm_kind), Mapping) and _is_active(objects[norm_kind])
        )

        if norm_op == "install":
            if not currently_installed:
                base_host_cap = int(zones[host_zone].get("capacity_slots") or 4)
                zones[host_zone]["capacity_slots"] = base_host_cap + added_cap
                for sz_id, sz_meta in sub_zones_spec.items():
                    zones[sz_id] = {
                        **_zone_row(
                            sz_id,
                            str(sz_meta["label_cn"]),
                            ambient_zone="room",
                            water_source=False,
                            capacity_slots=int(sz_meta["capacity_slots"]),
                        ),
                        "light_exposure": str(sz_meta["light_exposure"]),
                        "renovation_owner": norm_kind,
                    }

                # Ensure host_zone can hold the fixture row itself without displacing existing items
                cur_children = [cid for cid in _children_of(state, host_zone) if cid != norm_kind]
                if int(zones[host_zone]["capacity_slots"]) <= len(cur_children):
                    zones[host_zone]["capacity_slots"] = len(cur_children) + max(1, added_cap)

                frow = _object_row(
                    norm_kind,
                    str(spec["label_cn"]),
                    item_kind="vessel" if fixture_cap > 0 else "everyday",
                    parent_id=host_zone,
                    capacity_slots=fixture_cap,
                )
                frow["is_micro_renovation"] = True
                frow["renovation_kind"] = norm_kind
                frow["reversible"] = True
                frow["optical_role"] = str(spec["optical_role"])
                frow["placed_at"] = now_text
                frow["last_thermal_at"] = now_text
                frow["last_moisture_at"] = now_text
                frow["state_clock_iso"] = now_text
                if sub_zones_spec:
                    frow["tiers"] = {
                        sz_id: {
                            "slot_id": sz_id,
                            "label_cn": str(sz_meta["label_cn"]),
                            "light_exposure": str(sz_meta["light_exposure"]),
                            "capacity_slots": int(sz_meta["capacity_slots"]),
                        }
                        for sz_id, sz_meta in sub_zones_spec.items()
                    }
                    frow["sub_zones"] = sorted(sub_zones_spec.keys())
                _refresh_subject_belief(frow)
                objects[norm_kind] = frow

                renos[norm_kind] = {
                    "renovation_kind": norm_kind,
                    "object_id": norm_kind,
                    "label_cn": str(spec["label_cn"]),
                    "host_zone": host_zone,
                    "base_host_capacity_slots": base_host_cap,
                    "added_capacity_slots": added_cap,
                    "fixture_capacity_slots": fixture_cap,
                    "sub_zones": sorted(sub_zones_spec.keys()),
                    "optical_role": str(spec["optical_role"]),
                    "installed": True,
                    "installed_by": norm_actor,
                    "installed_at": now_text,
                }
            reno_doc = copy.deepcopy(dict(renos[norm_kind]))
            receipt = {
                "ok": True,
                "status": "applied",
                "action": "install_or_remove_micro_renovation",
                "idempotent_replay": False,
                "already_applied": False,
                "renovation_kind": norm_kind,
                "op": "install",
                "installed": True,
                "object_id": norm_kind,
                "host_zone": host_zone,
                "host_zone_capacity_slots": int(zones[host_zone].get("capacity_slots") or 0),
                "added_capacity_slots": added_cap,
                "sub_zones": sorted(sub_zones_spec.keys()),
                "renovation": reno_doc,
                "relocated_items": [],
                "at": now_text,
                "llm_calls": 0,
            }
        else:
            relocated_items: list[dict[str, str]] = []
            carrier_ids_to_vacate = {norm_kind, f"reno_{norm_kind}"} | set(sub_zones_spec.keys())
            children_to_move: list[str] = []
            for oid in sorted(objects):
                if oid in (norm_kind, f"reno_{norm_kind}"):
                    continue
                obj = objects[oid]
                if not isinstance(obj, dict) or not _is_active(obj):
                    continue
                if str(obj.get("parent_id") or "") in carrier_ids_to_vacate:
                    children_to_move.append(oid)

            base_cap = (
                int(existing_reno["base_host_capacity_slots"])
                if isinstance(existing_reno, Mapping) and isinstance(existing_reno.get("base_host_capacity_slots"), int)
                else max(1, int(zones[host_zone].get("capacity_slots") or 4) - added_cap)
            )
            zones[host_zone]["capacity_slots"] = base_cap
            for sz_id in sub_zones_spec:
                zones.pop(sz_id, None)
            objects.pop(norm_kind, None)
            objects.pop(f"reno_{norm_kind}", None)
            renos.pop(norm_kind, None)

            # Also relocate overflow items in host_zone if capacity shrunk below current child count
            remaining_host_children = _children_of(state, host_zone)
            if len(remaining_host_children) > base_cap:
                for extra_oid in remaining_host_children[base_cap:]:
                    if extra_oid not in children_to_move:
                        children_to_move.append(extra_oid)

            if children_to_move:
                _ensure_relocation_zone(state, "desk_surface", "书桌台面", min_free=0)
                _ensure_relocation_zone(state, "storage_cabinet", "收纳木柜", min_free=len(children_to_move))
                # Cap desk_surface to a realistic 4 slots so overflow spills cleanly into storage_cabinet
                desk_cap = int(zones["desk_surface"].get("capacity_slots") or 4)
                for idx_c, cid in enumerate(children_to_move):
                    cobj = objects.get(cid)
                    if not isinstance(cobj, dict):
                        continue
                    desk_used = len(_children_of(state, "desk_surface"))
                    prefer_cabinet = str(cobj.get("item_kind") or "") in ("ingredient", "vessel") and idx_c >= 1
                    if not prefer_cabinet and desk_used < desk_cap:
                        dest_zone = "desk_surface"
                    else:
                        dest_zone = _ensure_relocation_zone(state, "storage_cabinet", "收纳木柜", min_free=1)
                    old_parent = str(cobj.get("parent_id") or "")
                    cobj["parent_id"] = dest_zone
                    cobj["placed_at"] = now_text
                    _clear_carrier_binding(cobj, relation="on")
                    if norm_actor == "subject":
                        _refresh_subject_belief(cobj)
                    else:
                        if cobj.get("subject_last_seen_parent") and not cobj.get("impression_stale"):
                            cobj["subject_last_seen_snapshot"] = _capture_subject_snapshot(cobj)
                        cobj["impression_stale"] = True
                    relocated_items.append({
                        "object_id": cid,
                        "from_parent_id": old_parent,
                        "to_zone": dest_zone,
                    })

            receipt = {
                "ok": True,
                "status": "applied",
                "action": "install_or_remove_micro_renovation",
                "idempotent_replay": False,
                "already_applied": False,
                "renovation_kind": norm_kind,
                "op": "remove",
                "installed": False,
                "host_zone": host_zone,
                "host_zone_capacity_slots": int(zones[host_zone].get("capacity_slots") or 0),
                "relocated_items": relocated_items,
                "at": now_text,
                "llm_calls": 0,
            }

        _bump(state, now_text)
        if norm_actor == "subject":
            _bump_subject_view(state)
        _store_operation(
            state,
            operation_key=eff_op_key,
            fingerprint=fingerprint,
            receipt=receipt,
            committed_at=now_text,
        )
        _atomic_write_state(rpath, state)
        return receipt


def project_room_optics_acoustics(
    day_root: Path | str,
    *,
    now_iso: Optional[str] = None,
    lamp_on: Optional[bool] = None,
    indoor_lux: Optional[float] = None,
    outdoor_lux: Optional[float] = None,
) -> dict[str, Any]:
    """Ch.98 + Ch.116: Zero-write room optics & acoustics factoring reversible micro-renovations."""
    try:
        from components.world.scripts import v05_home_craft_engine as _hc_mod
    except Exception:
        import v05_home_craft_engine as _hc_mod  # type: ignore[no-redef]
    return _hc_mod.project_room_micro_optics_and_acoustics_zero_write(
        day_root,
        now_iso=now_iso,
        lamp_on=lamp_on,
        indoor_lux=indoor_lux,
        outdoor_lux=outdoor_lux,
    )


def apply_matter_action(
    day_root: Path | str,
    payload: Optional[Mapping[str, Any]] = None,
    *,
    action: Optional[str] = None,
    actor_side: str = "subject",
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
    work_source_resolver=None,
    **kwargs: Any,
) -> dict[str, Any]:
    """Unified public dispatcher for single-step open primitives and Wave 55 matter actions."""
    merged: dict[str, Any] = {}
    if isinstance(payload, Mapping):
        merged.update(dict(payload))
    if kwargs:
        merged.update(kwargs)
    raw_act = action or merged.get("action") or merged.get("op")
    act_str = _text(raw_act, min_len=1, max_len=64, field="action")
    act_low = act_str.lower()
    act_up = act_str.upper()
    eff_op_key = operation_key if operation_key is not None else merged.get("operation_key")
    eff_now = now_iso if now_iso is not None else merged.get("now_iso")

    if act_low in ("install_or_remove_micro_renovation", "micro_renovation"):
        return install_or_remove_micro_renovation(
            day_root,
            renovation_kind=merged.get("renovation_kind"),
            op=str(merged.get("op") if merged.get("op") not in (None, act_str) else (merged.get("mode") or "install")),
            actor_side=actor_side,
            operation_key=eff_op_key,
            now_iso=eff_now,
        )
    if act_low == "improvise_home_meal_from_pantry":
        return improvise_home_meal_from_pantry(
            day_root,
            meal_slot=str(merged.get("meal_slot") or "dinner"),
            prefer_leftovers=bool(merged.get("prefer_leftovers", True)),
            dislikes=merged.get("dislikes") or (),
            actor_side=actor_side,
            operation_key=eff_op_key,
            now_iso=eff_now,
        )
    if act_low == "cover_with_plate_lid":
        return cover_with_plate_lid(
            day_root,
            object_id=merged.get("object_id"),
            covered=merged.get("covered", merged.get("plate_lid_covered")),
            lid_object_id=merged.get("lid_object_id"),
            actor_side=actor_side,
            operation_key=eff_op_key,
            now_iso=eff_now,
        )
    if act_up in OPEN_PRIMITIVES:
        step_body = {
            k: v
            for k, v in merged.items()
            if k not in ("action", "intent_cn", "operation_key", "now_iso", "expected_revision")
            and k not in _FORBIDDEN_IDENTITY_KEYS
        }
        step_body["op"] = act_up
        act_payload: dict[str, Any] = {
            "intent_cn": str(merged.get("intent_cn") or f"执行物质动作 {act_up}"),
            "steps": [step_body],
        }
        if eff_op_key is not None:
            act_payload["operation_key"] = eff_op_key
        if merged.get("expected_revision") is not None:
            act_payload["expected_revision"] = merged["expected_revision"]
        return compose_open_act(
            day_root,
            act_payload,
            actor_side="subject" if str(actor_side).strip().lower() in ("subject", "her") else str(actor_side),
            now_iso=eff_now,
            work_source_resolver=work_source_resolver,
        )
    raise V08MatterError("INVALID_FIELDS", f"unsupported matter action: {act_str!r}")


__all__ = [
    "AMBIENT_ZONES",
    "ASSEMBLY_ROLES",
    "CLEANLINESS_STATES",
    "CorkboardWall",
    "FIT_STATUSES",
    "WEAR_STATES",
    "COOK_STATES",
    "FRESHNESS_STATES",
    "ITEM_KINDS",
    "MAX_OPERATION_RECEIPTS",
    "MAX_RECENT_ACTS",
    "MAX_CARRIER_CHAIN_DEPTH",
    "MAX_SCALDING_MINUTES",
    "MAX_NICKNAME_CHARS",
    "MICRO_RENOVATION_SPECS",
    "MOISTURE_STATES",
    "OPEN_PRIMITIVES",
    "OUTING_CARRIER_DEFAULTS",
    "SCHEMA_VERSION",
    "STATE_DIRNAME",
    "STATE_FILENAME",
    "SUBJECT_SEARCH_BACKOFF_MINUTES",
    "THERMAL_STATES",
    "VALID_MEAL_SLOTS",
    "V08MatterError",
    "VIEW_SCHEMA",
    "VISIBILITIES",
    "apply_fabric_ripple_to_matter_state",
    "apply_matter_action",
    "choose_evening_food",
    "collect_secondhand_or_reef_curio",
    "compose_open_act",
    "cover_with_plate_lid",
    "derived_role_cn",
    "filter_meal_candidates_by_dietary_boundary",
    "flush_pending_body_reliefs",
    "get_dietary_preferences_zero_write",
    "improvise_home_meal_from_pantry",
    "inspect_absence_epistemics_zero_write",
    "install_or_remove_micro_renovation",
    "is_coastal_low_tide_open",
    "is_habitual_slot_zero_write",
    "loan_handover_presence_zero_write",
    "name_personal_corner",
    "negotiate_shared_lamp_move",
    "note_legibility",
    "note_read_state",
    "partner_bring_item",
    "partner_move_shared_object",
    "partner_propose_object_use",
    "partner_use_shared_object",
    "perceive_neighbor_signal",
    "pin_corkboard_card",
    "preview_placement_zero_write",
    "preview_secondhand_or_reef_curio",
    "process_return_handoff_boxes",
    "project_familiar_absence_cues_zero_write",
    "project_room_optics_acoustics",
    "project_workspace_scaffolds_zero_write",
    "read_corkboard_wall_zero_write",
    "read_installed_micro_renovations_zero_write",
    "read_loan_mirror_zero_write",
    "read_matter_space_view",
    "read_matter_use_context_zero_write",
    "read_object_provenance_zero_write",
    "request_loan_extension",
    "respond_proposed_use",
    "scan_container_storage_opportunities_zero_write",
    "scan_matter_opportunities_zero_write",
    "read_tidy_candidates_zero_write",
    "set_dietary_preferences",
    "settle_matter_physics",
    "state_path",
    "unpack_parcel_at_entrance",
    "unpin_corkboard_card",
]
