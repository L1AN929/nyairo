"""Bounded remaining steps inside the existing matter transaction, never a job runner."""
import copy
from collections.abc import Mapping

MAX_CHECKPOINTS = 16

# These primitives commit to a different owner before matter is saved. Until
# that handoff has durable recovery, a retained local plan must not include them.
EXTERNAL_COMMIT_OPS = frozenset({
    'BORROW_NEIGHBORHOOD_ITEM', 'RETURN_BORROWED_ITEM', 'DELIVER_CARD_TO_PUBLIC_BOARD',
    'RECEIVE_BOOKSHOP_OFFCUT',
})


def has_external_commit(steps):
    return any(isinstance(step, Mapping) and str(step.get('op') or '').upper().strip() in EXTERNAL_COMMIT_OPS
               for step in steps)


def reserve_slot(state):
    rows = state.setdefault('open_act_checkpoints', {})
    for key in list(rows):
        if len(rows) < MAX_CHECKPOINTS:
            break
        if rows[key].get('status') in ('completed', 'abandoned'):
            del rows[key]
    return len(rows) < MAX_CHECKPOINTS


def referenced_objects(steps):
    result = set()
    def visit(value):
        if isinstance(value, Mapping):
            for key, item in value.items():
                if key.endswith('_id') and isinstance(item, str):
                    result.add(item)
                elif key.endswith('_ids') and isinstance(item, list):
                    result.update(v for v in item if isinstance(v, str))
                elif isinstance(item, (Mapping, list)):
                    visit(item)
        elif isinstance(value, list):
            for item in value: visit(item)
    visit(steps)
    return sorted(result)


def save_prefix(state, *, checkpoint_id, previous, steps, applied, intent, options, shared, when):
    row = dict(previous or {})
    done = int(row.get('steps_completed', 0)) + applied
    row.update(continuation_id=checkpoint_id, intent_cn=intent,
        steps_total=row.get('steps_total',len(steps)), steps_completed=done,
        remaining_steps=copy.deepcopy(steps[applied:]),
        status='paused' if applied < len(steps) else 'completed',
        continuation_revision=int(row.get('continuation_revision',0))+1,
        shared=bool(shared), options=copy.deepcopy(options),
        object_refs=sorted(set(row.get('object_refs',[])) | set(referenced_objects(steps))),
        created_at=row.get('created_at',when), updated_at=when)
    state.setdefault('open_act_checkpoints',{})[checkpoint_id] = row
    return row


def project(state, *, root, subject, is_private_ref):
    from components.life.scripts import v02_representation_lease_forget as rlf
    try:
        barrier = rlf.load_unified_forget_barrier_readonly(root)
    except Exception:
        return []
    if barrier.get('fail_closed'):
        return []
    result = []
    for raw in (state.get('open_act_checkpoints') or {}).values():
        if not isinstance(raw, Mapping): continue
        if any(rlf.is_entity_forget_blocked(ref, barrier)
               for ref in [raw.get('continuation_id', ''), *raw.get('object_refs', [])]):
            continue
        if not subject and (raw.get('shared') is not True or any(is_private_ref(ref) for ref in raw.get('object_refs',[]))):
            continue
        row = {key:copy.deepcopy(raw.get(key)) for key in (
            'continuation_id','intent_cn','steps_total','steps_completed',
            'status','continuation_revision','shared','created_at','updated_at')}
        row['remaining_count'] = len(raw.get('remaining_steps') or [])
        if subject:
            row['remaining_steps'] = copy.deepcopy(raw.get('remaining_steps') or [])
        result.append(row)
    return result[-MAX_CHECKPOINTS:]
