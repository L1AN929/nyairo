"""Resolve experiment material through the existing delivered-work read port.

No body cache, no new source owner. A common experiment always uses the partner
disclosure, including when the subject opens it.
"""
import copy
from collections.abc import Mapping

INPUT_KEYS = frozenset({'artifact_id', 'left_version_id', 'right_version_id'})
PIN_KEYS = frozenset({'left_share_id', 'right_share_id'})


class SourceUnavailable(ValueError):
    pass


def clean_binding(value, *, stored=False):
    allowed = INPUT_KEYS | PIN_KEYS if stored else INPUT_KEYS
    if not isinstance(value, Mapping) or set(value) != allowed:
        raise SourceUnavailable('INVALID_WORK_VERSIONS')
    result = {}
    for key in allowed:
        val = value[key]
        if not isinstance(val, str) or not val.strip() or val != val.strip() or len(val) > 160:
            raise SourceUnavailable('INVALID_WORK_VERSIONS')
        result[key] = val
    if result['left_version_id'] == result['right_version_id']:
        raise SourceUnavailable('VERSIONS_NOT_DISTINCT')
    return result


def resolve_pair(binding, resolver, *, stored=False):
    refs = clean_binding(binding, stored=stored)
    if resolver is None:
        raise SourceUnavailable('WORK_SOURCE_UNAVAILABLE')
    try:
        answer = resolver(**{key: refs[key] for key in INPUT_KEYS})
    except Exception as exc:
        raise SourceUnavailable('WORK_SOURCE_UNAVAILABLE') from exc
    data = answer.get('data') if isinstance(answer, Mapping) else None
    if (not isinstance(answer, Mapping) or answer.get('ok') is not True or not isinstance(data, Mapping)
            or data.get('withheld') is not False
            or data.get('view') != 'partner_default'
            or (data.get('artifact') or {}).get('artifact_id') != refs['artifact_id']):
        raise SourceUnavailable('WORK_SOURCE_UNAVAILABLE')
    snippets = {}
    for side in ('left', 'right'):
        item = (data.get('versions') or {}).get(side) or {}
        share_id = item.get('delivered_share_id')
        if (item.get('status') != 'available' or item.get('version_id') != refs[side + '_version_id']
                or not isinstance(share_id, str) or not share_id
                or not isinstance(item.get('excerpt'), str)):
            raise SourceUnavailable('WORK_SOURCE_UNAVAILABLE')
        if stored and refs[side + '_share_id'] != share_id:
            raise SourceUnavailable('WORK_SHARE_CHANGED')
        refs[side + '_share_id'] = share_id
        snippets[side] = item['excerpt']
    return refs, snippets


def project_experiment(row, resolver=None):
    projected = copy.deepcopy(dict(row))
    if 'work_versions' not in row:
        return projected
    try:
        _, text = resolve_pair(row['work_versions'], resolver, stored=True)
    except SourceUnavailable:
        # Titles, takes and conclusions can quote the source too. Never retain
        # them in an unavailable projection, even through a nested fallback.
        return dict(experiment_id=row.get('experiment_id'), status=row.get('status'),
                    work_versions=copy.deepcopy(row['work_versions']),
                    source_available=False, title='作品对照暂不可用',
                    original_snippet='', candidate_snippet='', question='', takes=[],
                    outcome='', divergence_memo_cn='', source_kind='delivered_work_versions')
    projected.update(source_available=True, source_kind='delivered_work_versions',
                     original_snippet=text['left'], candidate_snippet=text['right'])
    return projected
