"""Owner-scoped logical forgetting, projected onto recall and conversation context.

M0 remains append-only. Every control refers to existing evidence, and corrections
require another direct user event. The ledger is re-read per request; a damaged or
missing configured ledger excludes all historical context instead of reviving it.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Optional

from memory_authority import (MemoryDeletionAuthority, authority_min_seq_from_env,
                              resolve_authority_path, source_key)


def readonly(path: Path) -> sqlite3.Connection:
    resolved = path.resolve()
    query = '?mode=ro' if Path(f'{resolved}-wal').exists() else '?mode=ro&immutable=1'
    c = sqlite3.connect(resolved.as_uri() + query, uri=True, timeout=2)
    c.row_factory = sqlite3.Row
    return c


@dataclass
class MemoryProjection:
    blocked_events: set[str] = field(default_factory=set)
    blocked_turns: set[str] = field(default_factory=set)
    #: Typed source refs from the retained authority: exact-match, not event ids.
    blocked_source_refs: set[str] = field(default_factory=set)
    replacements: dict[str, Any] = field(default_factory=dict)
    corrected_events: dict[str, str] = field(default_factory=dict)
    healthy: bool = True
    controls: int = 0
    history_after: str | None = None
    #: Why a fail-closed projection is unhealthy (``MEMORY_AUTHORITY_UNAVAILABLE`` names the
    #: retained deletion authority rather than blaming the control ledger).
    reason: str | None = None
    detail: str | None = None
    authority_configured: bool = False
    authority_operations: int = 0
    authority_seq: int = 0

    def recalls(self, objects: Any) -> tuple[list[Any], list[str]]:
        if not self.healthy:
            return [], []
        allowed = []
        corrections = []
        for obj in objects or ():
            ids = {str(x) for x in getattr(obj, 'source_event_ids', ())}
            if self.controls and not ids:
                continue
            turn_id = str(getattr(obj, 'turn_id', '') or '')
            if turn_id and turn_id in self.blocked_turns:
                continue
            denied = ids & self.blocked_events
            if denied:
                for event_id in sorted(denied):
                    replacement = self.replacements.get(event_id)
                    if replacement and replacement['event_id'] not in self.blocked_events:
                        corrections.append(replacement['content'])
                continue
            rewritten = ids & self.corrected_events.keys()
            if rewritten:
                corrections.extend(self.corrected_events[event_id] for event_id in sorted(rewritten))
                continue
            allowed.append(obj)
        return allowed, list(dict.fromkeys(corrections))

    def active_corrections(self) -> list[str]:
        if not self.healthy:return []
        return list(dict.fromkeys(text for event_id,text in self.corrected_events.items()
            if event_id not in self.blocked_events))[-10:]

    def history(self, records: list[dict]) -> list[dict]:
        if not self.healthy:
            return []
        kept = []
        cutoff = datetime.fromisoformat(self.history_after) if self.history_after else None
        for r in records:
            if str(r.get('turn_id', '')) in self.blocked_turns:
                continue
            if cutoff:
                try:
                    timestamp = datetime.fromisoformat(str(r['timestamp']).replace('Z', '+00:00'))
                    if timestamp <= cutoff:
                        continue
                except (ValueError, KeyError, TypeError):
                    continue
            kept.append(r)
        return kept


class MemoryControlLedger:
    def __init__(self, path: Path | str, evidence: Path | str, *, owner: str, conversation: str,
                 authority: str | Path | None = None,
                 authority_min_seq: Optional[int] = None):
        if not owner or not conversation:
            raise ValueError('explicit owner and evidence conversation are required')
        self.path, self.evidence = Path(path), Path(evidence)
        self.owner, self.conversation = str(owner), str(conversation)
        # An instance that was bound with a retained authority carries its fourth environment
        # name into every ledger this process builds; an unconfigured (older) instance resolves
        # to ``None`` and keeps its previous behaviour -- it is never adopted automatically.
        if authority is None:
            self.authority: Optional[Path] = resolve_authority_path(self.path)
            self.authority_min_seq = (authority_min_seq if authority_min_seq is not None
                                      else authority_min_seq_from_env())
        elif str(authority) == '':
            self.authority = None
            self.authority_min_seq = None
        else:
            self.authority = Path(authority)
            # No floor handed in beside an explicit path means currentness is unproven; the
            # projection blocks rather than assuming the copy is current.
            self.authority_min_seq = authority_min_seq

    def _authority(self) -> Optional[MemoryDeletionAuthority]:
        if self.authority is None:
            return None
        return MemoryDeletionAuthority(self.authority, owner=self.owner,
                                       conversation=self.conversation,
                                       minimum_seq=self.authority_min_seq)

    def initialize(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        c = sqlite3.connect(self.path)
        try:
            c.executescript('''
              CREATE TABLE IF NOT EXISTS memory_controls(
                operation_id TEXT PRIMARY KEY, owner TEXT NOT NULL,
                conversation TEXT NOT NULL, kind TEXT NOT NULL CHECK(kind IN ('DELETE','CORRECT')),
                target_event TEXT NOT NULL, replacement_event TEXT,
                fingerprint TEXT NOT NULL, created_at TEXT NOT NULL);
              CREATE TRIGGER IF NOT EXISTS controls_no_update BEFORE UPDATE ON memory_controls
              BEGIN SELECT RAISE(ABORT,'memory controls are append-only'); END;
              CREATE TRIGGER IF NOT EXISTS controls_no_delete BEFORE DELETE ON memory_controls
              BEGIN SELECT RAISE(ABORT,'memory controls are append-only'); END;
              CREATE TABLE IF NOT EXISTS memory_erasures(
                operation_id TEXT PRIMARY KEY, owner TEXT NOT NULL,
                conversation TEXT NOT NULL, event_ids_json TEXT NOT NULL,
                barrier_seq INTEGER NOT NULL, fingerprint TEXT NOT NULL,
                result_json TEXT NOT NULL, created_at TEXT NOT NULL);
            ''')
            c.commit()
        finally:
            c.close()
        os.chmod(self.path, 0o600)

    def stamp_recovery_incarnation(self, *, authority_seq: int, authority_digest: str,
                                   generation: str, kind: str = 'controls',
                                   stamped_at: Optional[str] = None) -> str:
        """Stamp *this* control ledger as the incarnation the recovery sweep read.

        The controls half is what says which M0 bodies were forgotten; a backup restored onto the
        same path carries the pre-deletion rows.  The generation lives in the ledger itself and is
        not touched by ordinary ``apply``/``erase`` writes.
        """
        if not str(generation or ''):
            raise ValueError('an incarnation needs a generation')
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.path)
        try:
            connection.execute(
                'CREATE TABLE IF NOT EXISTS recovery_incarnation ('
                'kind TEXT PRIMARY KEY, generation TEXT NOT NULL, owner TEXT NOT NULL, '
                'conversation TEXT NOT NULL, authority_seq INTEGER NOT NULL, '
                'authority_digest TEXT NOT NULL, stamped_at TEXT NOT NULL)')
            connection.execute(
                'INSERT INTO recovery_incarnation'
                '(kind,generation,owner,conversation,authority_seq,authority_digest,stamped_at)'
                ' VALUES(?,?,?,?,?,?,?)'
                ' ON CONFLICT(kind) DO UPDATE SET generation=excluded.generation,'
                ' owner=excluded.owner, conversation=excluded.conversation,'
                ' authority_seq=excluded.authority_seq,'
                ' authority_digest=excluded.authority_digest, stamped_at=excluded.stamped_at',
                (str(kind), str(generation), self.owner, self.conversation,
                 int(authority_seq), str(authority_digest or ''),
                 str(stamped_at or datetime.now(timezone.utc).isoformat())))
            connection.commit()
        finally:
            connection.close()
        os.chmod(self.path, 0o600)
        return str(generation)

    def _event(self, c: sqlite3.Connection, event_id: str) -> dict:
        row = c.execute('SELECT * FROM evidence_events WHERE event_id=? AND conversation_id=?',
                        (event_id, self.conversation)).fetchone()
        if row is None:
            raise ValueError('evidence absent or outside owner conversation')
        return dict(row)

    def apply(self, *, operation_id: str, kind: str, target: str,
              replacement: str | None = None, actor: str) -> str:
        if actor != self.owner:
            raise PermissionError('memory control owner mismatch')
        if kind not in ('DELETE', 'CORRECT') or not operation_id or not target:
            raise ValueError('invalid memory control')
        if kind == 'DELETE' and replacement is not None:
            raise ValueError('deletion cannot carry a replacement')
        if kind == 'CORRECT' and (not replacement or replacement == target):
            raise ValueError('a distinct direct user correction event is required')
        c = readonly(self.evidence)
        try:
            target_event = self._event(c, target)
            if replacement:
                event = self._event(c, replacement)
                if event['speaker'] != 'user' or event['source_origin'] != 'USER_VISIBLE_INPUT':
                    raise ValueError('correction must come from direct user input')
            blocked_ids = sorted({str(row[0]) for row in c.execute(
                'SELECT event_id FROM evidence_events WHERE conversation_id=? AND turn_id=?',
                (self.conversation, target_event['turn_id'])).fetchall()})
        finally:
            c.close()
        fingerprint = hashlib.sha256(json.dumps([self.owner, self.conversation, kind,
                                      target, replacement], separators=(',', ':')).encode()).hexdigest()
        # Authority first: a deletion that cannot be durably recorded outside the rollback-able
        # control ledger is not reported as successful, and no control row is written for it.
        authority = self._authority()
        if kind == 'DELETE' and authority is not None:
            authority.commit(operation_id=operation_id, target_event=target,
                             turn_id=str(target_event['turn_id']),
                             blocked_event_ids=blocked_ids, fingerprint=fingerprint)
        c = sqlite3.connect(self.path, timeout=3)
        try:
            c.execute('BEGIN IMMEDIATE')
            old = c.execute('SELECT fingerprint FROM memory_controls WHERE operation_id=?',
                            (operation_id,)).fetchone()
            if old:
                if old[0] != fingerprint:
                    raise ValueError('operation identity collision')
                return 'DUPLICATE'
            c.execute('INSERT INTO memory_controls VALUES(?,?,?,?,?,?,?,?)',
                      (operation_id, self.owner, self.conversation, kind, target, replacement,
                       fingerprint, datetime.now(timezone.utc).isoformat()))
            c.commit()
            return 'APPLIED'
        finally:
            c.close()

    # -- governed payload erasure (F-154) -------------------------------------------------

    def _ensure_erasure_table(self) -> None:
        connection = sqlite3.connect(self.path, timeout=3)
        try:
            connection.execute(
                "CREATE TABLE IF NOT EXISTS memory_erasures("
                "operation_id TEXT PRIMARY KEY, owner TEXT NOT NULL, conversation TEXT NOT NULL,"
                "event_ids_json TEXT NOT NULL, barrier_seq INTEGER NOT NULL,"
                "fingerprint TEXT NOT NULL, result_json TEXT NOT NULL, created_at TEXT NOT NULL)")
            connection.commit()
        finally:
            connection.close()

    def erase(self, *, operation_id: str, event_ids: list[str], actor: str,
              grant: Any) -> dict[str, Any]:
        """Physically clear this owner's M0 bodies, bound to one committed decision.

        The caller cannot assert the barrier: it must hand in the owner-issued
        :class:`~memory_authority.ErasureGrant`.  This ledger re-proves it against the retained
        authority (healthy, current, exact seq + digest + case) and verifies every requested
        event is inside that decision's closure.  A sibling's events under the same owner and
        the same sequence are refused.  There is no ``operator=true`` shortcut and no default
        barrier.  Scope is re-verified against the evidence file, so a caller cannot erase
        another owner's conversation by passing ids.
        """

        if actor != self.owner:
            raise PermissionError('memory erase owner mismatch')
        if not operation_id:
            raise ValueError('an explicit operation id is required')
        wanted = sorted({str(item) for item in (event_ids or []) if str(item)})
        if not wanted:
            raise ValueError('no event scope')
        if grant is None:
            raise PermissionError('a committed erasure grant is required')
        authority = self._authority()
        if authority is None:
            raise PermissionError('this binding has no retained deletion authority')
        if str(getattr(grant, 'owner', '')) != self.owner \
                or str(getattr(grant, 'conversation', '')) != self.conversation:
            raise PermissionError('the erasure grant belongs to another owner/conversation')
        if not grant.covers(wanted):
            raise PermissionError('the requested events are outside the committed decision')
        authority.verify_grant(grant)
        fingerprint = hashlib.sha256(json.dumps(
            [self.owner, self.conversation, wanted, int(grant.barrier_seq),
             str(grant.barrier_digest), str(grant.case_id)],
            separators=(',', ':')).encode()).hexdigest()
        self._ensure_erasure_table()
        connection = sqlite3.connect(self.path, timeout=3)
        try:
            connection.execute('BEGIN IMMEDIATE')
            old = connection.execute(
                'SELECT fingerprint,result_json FROM memory_erasures WHERE operation_id=?',
                (operation_id,)).fetchone()
            if old is not None:
                if str(old[0]) != fingerprint:
                    raise ValueError('operation identity collision')
                connection.rollback()
                return json.loads(old[1])
            evidence = readonly(self.evidence)
            try:
                for event_id in wanted:
                    row = evidence.execute(
                        'SELECT event_id FROM evidence_events WHERE event_id=? '
                        'AND conversation_id=? AND memory_owner=?',
                        (event_id, self.conversation, self.owner)).fetchone()
                    if row is None:
                        raise ValueError('evidence absent or outside owner conversation')
            finally:
                evidence.close()
            from app.evidence import EvidenceStore
            erased = EvidenceStore(self.evidence).erase_payload(wanted, grant=grant,
                                                               operation_key=operation_id)
            if erased.get('status') not in ('APPLIED', 'NO_CHANGE'):
                raise RuntimeError('M0 payload erasure failed: %s'
                                   % (erased.get('detail') or erased.get('status')))
            result = {'status': erased['status'], 'erased': int(erased.get('erased') or 0),
                      'event_ids': wanted, 'barrier_seq': int(grant.barrier_seq),
                      'case_id': str(grant.case_id),
                      'compaction': erased.get('compaction')}
            connection.execute(
                'INSERT INTO memory_erasures(operation_id,owner,conversation,event_ids_json,'
                'barrier_seq,fingerprint,result_json,created_at) VALUES(?,?,?,?,?,?,?,?)',
                (operation_id, self.owner, self.conversation, json.dumps(wanted),
                 int(grant.barrier_seq), fingerprint, json.dumps(result),
                 datetime.now(timezone.utc).isoformat()))
            connection.commit()
            return result
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def command(self, text: str, source_ref: str) -> str:
        parts = text.split(maxsplit=3)
        if parts == ['/memory', 'list']:
            projection = self.projection()
            if not projection.healthy:
                raise ValueError(projection.reason or 'control ledger unavailable')
            c = readonly(self.evidence)
            try:
                rows = c.execute('SELECT event_id,content,source_refs_json FROM evidence_events '
                    'WHERE conversation_id=? AND speaker=? AND source_origin=? '
                    'ORDER BY rowid DESC LIMIT 100',
                    (self.conversation, 'user', 'USER_VISIBLE_INPUT')).fetchall()
            finally:
                c.close()

            def blocked_by_source(row: sqlite3.Row) -> bool:
                """A typed source the authority blocks, matched as ``(kind, namespace, ref)``.

                A bare ref id is not enough: the same opaque id in another kind or namespace is
                a different source and must stay visible.  Unparseable provenance is withheld
                too: a listing that cannot prove where a row came from must not show it.
                """

                try:
                    items = json.loads(row['source_refs_json'] or '[]')
                except ValueError:
                    return True
                blocked = set(projection.blocked_sources)
                if not blocked:
                    return False
                return any(source_key(item) in blocked
                           for item in items if isinstance(item, dict))

            visible = [r for r in rows if r['event_id'] not in projection.blocked_events
                       and not blocked_by_source(r)
                       and not r['content'].startswith('/memory ')]
            return '\n\n'.join(str(r['event_id']) + '\n' + r['content'][:120] for r in visible[:10]) or '目前没有可列出的记忆。'
        if len(parts) < 3 or parts[1] not in ('delete', 'correct') or (parts[1] == 'correct' and len(parts) != 4):
            return '先用 /memory list 查看记忆ID；删除用 /memory delete 记忆ID；纠正用 /memory correct 记忆ID 正确内容。'
        c = readonly(self.evidence)
        try:
            row = c.execute('SELECT event_id FROM evidence_events WHERE conversation_id=? '
                            'AND primary_source_ref_id=? AND speaker=? AND source_origin=?',
                            (self.conversation, source_ref, 'user', 'USER_VISIBLE_INPUT')).fetchone()
            if row is None:
                raise ValueError('current direct user evidence unavailable')
            event_id = str(row[0])
        finally:
            c.close()
        self.apply(operation_id='user-control:' + event_id, kind=parts[1].upper(),
                   target=parts[2], replacement=event_id if parts[1] == 'correct' else None,
                   actor=self.owner)
        return '已停止使用这条记忆。' if parts[1] == 'delete' else '已停止使用旧记忆，后续以你的纠正为准。'

    def projection(self) -> MemoryProjection:
        out = MemoryProjection()
        authority = self._authority()
        authority_projection = None
        if authority is not None:
            out.authority_configured = True
            try:
                authority_projection = authority.projection()
            except Exception as exc:  # a probe failure is also "cannot prove"
                return MemoryProjection(
                    healthy=False, reason='MEMORY_AUTHORITY_UNAVAILABLE',
                    authority_configured=True,
                    detail='%s: %s' % (type(exc).__name__, exc))
            if not authority_projection.healthy:
                result = MemoryProjection(
                    healthy=False,
                    reason=authority_projection.reason or 'MEMORY_AUTHORITY_UNAVAILABLE',
                    authority_configured=True)
                result.authority_operations = authority_projection.operations
                result.authority_seq = authority_projection.seq
                return result
        try:
            c = readonly(self.path)
            try:
                if c.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
                    raise ValueError('memory controls integrity failure')
                rows = c.execute('SELECT * FROM memory_controls WHERE owner=? AND conversation=? '
                                 'ORDER BY rowid', (self.owner, self.conversation)).fetchall()
            finally:
                c.close()
            e = readonly(self.evidence)
            try:
                replacement_to_root: dict[str, str] = {}
                active_by_root: dict[str, dict[str, Any]] = {}
                root_siblings: dict[str, set[str]] = {}
                for row in rows:
                    target_id = str(row['target_event'])
                    event = self._event(e, target_id)
                    siblings = e.execute('SELECT event_id,turn_id FROM evidence_events '
                                         'WHERE conversation_id=? AND turn_id=?',
                                         (self.conversation, event['turn_id'])).fetchall()
                    sib_ids = {str(s['event_id']) for s in siblings}
                    out.blocked_events.update(sib_ids)
                    out.blocked_turns.add(str(event['turn_id']))
                    out.controls += 1
                    root = replacement_to_root.get(target_id, target_id)
                    chain_sibs = root_siblings.setdefault(root, set())
                    chain_sibs.update(sib_ids)
                    if row['kind'] == 'CORRECT':
                        replacement = self._event(e, row['replacement_event'])
                        command = replacement['content'].split(maxsplit=3)
                        if len(command) == 4 and command[:2] == ['/memory', 'correct'] and command[2] == row['target_event']:
                            replacement['content'] = command[3]
                        old_rep = active_by_root.get(root)
                        if old_rep is not None and str(old_rep['event_id']) != str(replacement['event_id']):
                            old_rep_id = str(old_rep['event_id'])
                            out.blocked_events.add(old_rep_id)
                            chain_sibs.add(old_rep_id)
                        replacement_to_root[str(replacement['event_id'])] = root
                        active_by_root.pop(root, None)
                        active_by_root[root] = replacement
                    else:
                        old_rep = active_by_root.pop(root, None)
                        if old_rep is not None:
                            old_rep_id = str(old_rep['event_id'])
                            out.blocked_events.add(old_rep_id)
                            chain_sibs.add(old_rep_id)
                # Retained deletions are merged after the control rows: they survive an older
                # control file and cover their whole turn even if the evidence file was restored.
                epochs = [rows[-1]['created_at']] if rows else []
                if authority_projection is not None:
                    out.authority_operations = authority_projection.operations
                    out.authority_seq = authority_projection.seq
                    out.blocked_events.update(authority_projection.blocked_events)
                    out.blocked_turns.update(authority_projection.blocked_turns)
                    out.blocked_source_refs.update(
                        str(item) for item in authority_projection.blocked_source_refs)
                    if authority_projection.latest_created_at:
                        epochs.append(authority_projection.latest_created_at)
                for root, replacement in active_by_root.items():
                    rep_id = str(replacement['event_id'])
                    rep_turn = str(replacement.get('turn_id') or '')
                    chain_sibs = root_siblings.get(root, set())
                    if rep_id in out.blocked_events or (rep_turn and rep_turn in out.blocked_turns):
                        continue
                    if authority_projection is not None and root in authority_projection.blocked_events:
                        out.blocked_events.add(rep_id)
                        continue
                    out.corrected_events[rep_id] = replacement['content']
                    for sid in chain_sibs:
                        out.replacements[sid] = replacement
                # Historical output may repeat a forgotten fact. Once a control exists,
                # project from a fresh conversation epoch; raw stored records stay intact.
                out.history_after = max(epochs) if epochs else None
                if out.history_after:
                    # Assistant history is not independent user authority and may repeat a
                    # forgotten fact across turns. Exclude older self-history as a whole.
                    prior = e.execute('SELECT event_id,content,speaker FROM evidence_events '
                        'WHERE conversation_id=? AND created_at<=?',
                        (self.conversation, out.history_after)).fetchall()
                    out.blocked_events.update(str(r['event_id']) for r in prior if r['speaker'] == 'chiyo'
                        or (r['content'].startswith('/memory ') and r['event_id'] not in out.corrected_events))
            finally:
                e.close()
            return out
        except (OSError, sqlite3.Error, ValueError, KeyError):
            return MemoryProjection(healthy=False, reason='MEMORY_CONTROLS_UNHEALTHY',
                                    authority_configured=authority is not None)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--ledger', required=True); p.add_argument('--evidence', required=True)
    p.add_argument('--owner', required=True); p.add_argument('--conversation', required=True)
    p.add_argument('--operation-id', required=True); p.add_argument('--kind', choices=['DELETE','CORRECT'], required=True)
    p.add_argument('--target', required=True); p.add_argument('--replacement')
    a = p.parse_args()
    ledger = MemoryControlLedger(a.ledger, a.evidence, owner=a.owner, conversation=a.conversation)
    print(json.dumps({'status': ledger.apply(operation_id=a.operation_id, kind=a.kind,
                       target=a.target, replacement=a.replacement, actor=a.owner)}))


if __name__ == '__main__':
    main()
