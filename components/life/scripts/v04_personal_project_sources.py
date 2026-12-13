"""Personal-project pages reference the existing owner; never cache its body.

Three real sources can stand behind one project page:

* a work version owned by the Supply/work owner (``{'artifact_id','version_id'}``);
* one of her own text sound cards owned by ``phone/sensory_cards.json``
  (``{'card_id'}``).  A sound card is text-only: ``medium=text_sound_card`` and
  ``has_audio_recording=False`` -- nothing was ever recorded;
* one on-site note already persisted on her own saved walk route
  (``{'route_id','observation_id','journey_seq','stop_index','place_id'}``).  The
  reference binds the exact trip and stop; the text itself stays owned by
  ``phone/routes_market.json``.

Every kind stores the reference only.  Every read re-asks the owner, so a card
that was withdrawn (``shared=False``), a deleted card, or a route/observation that
was removed never leaks through an old project page: the page degrades to
``source_available=False`` with an empty excerpt instead of reviving a copy.  A
walk note is subject-private route data: the partner view never resolves it, even
when the project page itself is shared.
"""
from collections.abc import Mapping
import copy

WORK_KEYS = frozenset({'artifact_id', 'version_id'})
SOUND_CARD_KEYS = frozenset({'card_id'})
WALK_OBSERVATION_KEYS = frozenset({
    'route_id', 'observation_id', 'journey_seq', 'stop_index', 'place_id',
})


class WorkPageUnavailable(ValueError):
    pass


def clean_reference(value):
    if not isinstance(value, Mapping) or set(value) != WORK_KEYS:
        raise WorkPageUnavailable('INVALID_WORK_VERSION')
    if any(not isinstance(v, str) or not v or v != v.strip() or len(v) > 160 for v in value.values()):
        raise WorkPageUnavailable('INVALID_WORK_VERSION')
    return dict(value)


def clean_sound_card_reference(value):
    if not isinstance(value, Mapping) or set(value) != SOUND_CARD_KEYS:
        raise WorkPageUnavailable('INVALID_SOUND_CARD_REF')
    if any(not isinstance(v, str) or not v or v != v.strip() or len(v) > 80 for v in value.values()):
        raise WorkPageUnavailable('INVALID_SOUND_CARD_REF')
    return dict(value)


def clean_walk_observation_reference(value):
    """One persisted route note, named by route + trip + stop + observation id."""

    if not isinstance(value, Mapping) or set(value) != WALK_OBSERVATION_KEYS:
        raise WorkPageUnavailable('INVALID_WALK_OBSERVATION_REF')
    for key in ('route_id', 'observation_id', 'place_id'):
        text = value[key]
        if (not isinstance(text, str) or not text or text != text.strip()
                or len(text) > 160):
            raise WorkPageUnavailable('INVALID_WALK_OBSERVATION_REF')
    for key in ('journey_seq', 'stop_index'):
        number = value[key]
        if isinstance(number, bool) or not isinstance(number, int) or number < 0:
            raise WorkPageUnavailable('INVALID_WALK_OBSERVATION_REF')
    return dict(value)


def reference_kind(value):
    """``'work'`` / ``'sound_card'`` / ``'walk_observation'`` / ``None``: source owner."""

    if not isinstance(value, Mapping):
        return None
    keys = set(value)
    if keys == WORK_KEYS:
        return 'work'
    if keys == SOUND_CARD_KEYS:
        return 'sound_card'
    if keys == WALK_OBSERVATION_KEYS:
        return 'walk_observation'
    return None


def resolve(ref, resolver, *, subject, share_id=None):
    kind = reference_kind(ref)
    if kind == 'work':
        ref = clean_reference(ref)
    elif kind == 'sound_card':
        ref = clean_sound_card_reference(ref)
    elif kind == 'walk_observation':
        ref = clean_walk_observation_reference(ref)
    else:
        raise WorkPageUnavailable('INVALID_WORK_VERSION')
    try:
        answer = resolver(**ref, subject_view=subject) if resolver else None
    except Exception as exc:
        raise WorkPageUnavailable('WORK_SOURCE_UNAVAILABLE') from exc
    if (not isinstance(answer, Mapping) or answer.get('ok') is not True
            or answer.get('view') != ('subject' if subject else 'partner')
            or any(answer.get(key) != value for key, value in ref.items())
            or not isinstance(answer.get('excerpt'), str)):
        raise WorkPageUnavailable('WORK_SOURCE_UNAVAILABLE')
    if not subject:
        current_share = answer.get('share_id')
        if not isinstance(current_share, str) or not current_share or (share_id is not None and share_id != current_share):
            raise WorkPageUnavailable('WORK_SHARE_CHANGED')
    return answer


def _page_reference(entry):
    if 'work_version' in entry:
        return entry['work_version']
    if 'sound_card' in entry:
        return entry['sound_card']
    if 'walk_observation' in entry:
        return entry['walk_observation']
    return None


def project_entry(entry, resolver, *, subject):
    result = copy.deepcopy(dict(entry))
    ref = _page_reference(entry)
    if ref is None:
        return result
    try:
        if not subject and not entry.get('shared_source_id'):
            raise WorkPageUnavailable('WORK_SOURCE_UNAVAILABLE')
        source = resolve(ref, resolver, subject=subject,
                         share_id=entry.get('shared_source_id'))
    except WorkPageUnavailable:
        return {key:copy.deepcopy(entry[key]) for key in ('entry_id','entry_status','shared') if key in entry} | {
            'source_available':False, 'note_cn':'', 'source_excerpt':''}
    result.update(source_available=True, source_excerpt=source['excerpt'][:400],
                  source_version_number=source.get('version_number'))
    result.pop('shared_source_id', None)
    if 'sound_card' in entry:
        # A card page keeps the card's own honesty: heard sources, her impression,
        # and the fact that no audio was ever recorded, all re-read from the card.
        result['source_medium'] = 'text_sound_card'
        result['source_has_audio_recording'] = False
        result['source_recorded_at'] = source.get('recorded_at')
        result['source_heard_sources'] = list(source.get('heard_sources') or [])
        result['source_impression_note'] = source.get('impression_note')
        result['source_quiet_fallback'] = bool(source.get('quiet_fallback'))
    if 'walk_observation' in entry:
        # A route-note page names the real trip and stop the note came from; the
        # text itself is re-read from the route owner every time, never copied.
        result['source_kind'] = 'walk_observation'
        result['source_route_title'] = source.get('route_title')
        result['source_place_id'] = source.get('place_id')
        result['source_stop_name'] = source.get('stop_name') or source.get('place_id')
        result['source_journey_seq'] = source.get('journey_seq')
        result['source_stop_index'] = source.get('stop_index')
        result['source_note_source'] = source.get('source')
        result['source_reached_at'] = source.get('reached_at')
        result['source_recorded_at'] = source.get('recorded_at')
    return result
