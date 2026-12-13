#!/usr/bin/env python3
"""v0.4 Ch.48 §九 / Ch.49 §五: an ordinary visit inside the real resident Decision loop.

What the existing ``test_finish_a_line_or_pause`` could not show
-----------------------------------------------------------------
That file calls ``AutonomousLifeCycle._commit_next_version`` and ``life_pause.set_paused``
directly: it proves the two branches of the *mechanisms*, but the "choice" is made by the test
itself.  This file drives the **real resident entry** instead:

* a real instance (real Supply owner over AF_UNIX, real ``assemble_autonomous_life``);
* one real writing Activity started by a formal START Decision;
* an ordinary visit submitted through the real ``LocalContactInbox`` (the same transport the
  phone's ``POST /api/contact/events`` uses);
* ``assembly.runner_tick`` -- the serial resident step: contact pass first, then the Decision
  window -- so the visit is observed exactly as production observes it, and the round that
  follows sees ``contact.observed_this_tick`` even though the transport row is already handled;
* a scripted **selector** that reads the candidates and ``legal_decisions`` actually offered in
  that round and picks one of them.  It does not call a writer, a commit or a pause helper.

What is proven
--------------
1. ``finish the line``: the selector picks CONTINUE from the round's own legal set; the real
   ``ModelContinuationWriter`` + owner CAS add exactly one version carrying the new sentence;
   the visit's words never enter the writer prompt or the draft; the local reply is archived
   on the arrival and is explicitly *not* delivered.
2. ``stop now``: the selector picks PAUSE from the round's own legal set, names the park
   condition the round really offered and gives a later time.  The Activity is PAUSED, no text
   changes.  Later, a fresh Decision (after the condition opens) RESUMEs the same Activity and
   a normal CONTINUE really adds the later sentence.
3. ``no choice``: the selector answers NO_ACTION; no owner version is written, the visit is
   not turned into a draft, and nothing is reported as sent.  The same tick's contact pass still
   observes the arrival (OBSERVATION_ONLY) -- that is transport bookkeeping, not an edit.
4. ``real urgency``: the existing ``_URGENCY_EXCEPTION_CUE`` still fires, and the visit still
   writes nothing by itself.

The only stand-ins are the Decision/Writer/local-reply transports: they are scripted, offline,
and say so.  No real model, no network, no external delivery, no real user profile; fixture
roots live under ``/tmp`` and are kept for inspection.

Run (WSL): ``/root/nya-venv/bin/python -B -m unittest tests.test_real_visit_during_writing -v``
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Mapping, Optional

ROOT = Path(__file__).resolve().parents[1]
for entry in (str(ROOT), str(ROOT / "scripts"), str(ROOT / "tests"),
              str(ROOT / "components"), str(ROOT / "components" / "life" / "scripts"),
              str(ROOT / "components" / "supply"),
              str(ROOT / "components" / "world" / "scripts")):
    if entry not in sys.path:
        sys.path.insert(0, entry)

POSIX_ONLY = unittest.skipUnless(
    os.name == "posix", "real Supply socket needs POSIX (WSL/Linux)")

import test_paused_work_resume_chain as base  # noqa: E402

PARTNER_MESSAGE = "我路过，想问问你晚上吃什么。"
URGENT_MESSAGE = "这边有急事，赶紧回我一下。"
NEW_SENTENCE = "新写的一句：她把笔搁下，先听见门外的脚步。"
LATER_SENTENCE = "后来回来补的一句：雨声停了，她把最后一行写完了。"
LOCAL_REPLY = "我在写一句，马上回你。"

#: AG-1's STARTABLE candidate kinds (the same list the other chain fixtures use).
STARTABLE_KINDS = frozenset({
    "RESPOND_USER_REQUEST", "CONSIDER_WORLD_OPPORTUNITY", "FULFILL_COMMITMENT",
    "PURSUE_GOAL_STEP", "CONSIDER_PERSONAL_OPPORTUNITY",
})


def _safe_candidate(row: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "candidate_id": row.get("candidate_id"),
        "candidate_kind": row.get("candidate_kind"),
        "source_kind": row.get("source_kind"),
        "activity_ref": row.get("activity_ref"),
        "target_refs": [str(ref) for ref in (row.get("target_refs") or [])][:6],
        "legal_decisions": [str(word) for word in (row.get("legal_decisions") or [])],
    }


class VisitDecisionTransport:
    """The controlled selector: it only picks from what this round really offered.

    ``policy`` names the *intent*, never a candidate id.  Every answer is built by reading the
    payload's ``candidates[].legal_decisions`` and ``situation_context`` (the same values the
    production prompt carries), so a test cannot silently choose a verb or a candidate the
    round did not offer.
    """

    backend = "scripted-visit-decision"
    provider = "scripted"
    model = "scripted"
    send_split_capable = False

    def __init__(self) -> None:
        self.policy = "none"
        self.calls = 0
        self.last_payload: dict[str, Any] = {}
        self.last_offered: dict[str, Any] = {}

    @staticmethod
    def _legal(row: Mapping[str, Any]) -> list[str]:
        return [str(word) for word in (row.get("legal_decisions") or [])]

    @staticmethod
    def _refs(row: Mapping[str, Any]) -> list[str]:
        return [str(ref) for ref in (row.get("target_refs") or [])]

    @staticmethod
    def _is_closeout(row: Mapping[str, Any]) -> bool:
        return any(ref.startswith("closeout:") for ref in VisitDecisionTransport._refs(row))

    def _answer(self, decision: str, row: Optional[Mapping[str, Any]] = None,
                *, reason: list[str], rationale: str,
                extra: Optional[Mapping[str, Any]] = None) -> dict[str, Any]:
        raw: dict[str, Any] = {
            "decision": decision,
            "selected_candidate_id": (row.get("candidate_id") if row else None),
            "reason_codes": reason,
            "short_rationale": rationale[:200],
            "deferred_candidate_ids": [],
        }
        if extra:
            raw.update(dict(extra))
        return raw

    def _select(self, payload: Mapping[str, Any], policy: str) -> dict[str, Any]:
        candidates = [dict(row) for row in (payload.get("candidates") or [])
                      if isinstance(row, Mapping)]
        situation = payload.get("situation_context") or {}
        contact = situation.get("contact") or {}
        pause = situation.get("pause_condition") or {}
        park = situation.get("park") or {}
        allowed = [str(code) for code in (payload.get("allowed_reason_codes") or [])]
        reason = allowed[:1] or ["NO_ACTION_CHOSEN"]

        def with_legal(word: str) -> list[dict[str, Any]]:
            return [row for row in candidates if word in self._legal(row)]

        if policy == "start":
            rows = [row for row in with_legal("START")
                    if row.get("candidate_kind") in STARTABLE_KINDS
                    and not self._is_closeout(row)]
            if len(rows) == 1:
                return self._answer("START", rows[0], reason=reason,
                                    rationale="script: start the writing")
        if policy == "finish":
            rows = [row for row in with_legal("CONTINUE")
                    if str(row.get("candidate_kind") or "") == "CONTINUE_CURRENT"]
            if len(rows) == 1:
                return self._answer("CONTINUE", rows[0], reason=reason,
                                    rationale="script: finish the current line first")
        if policy == "stop":
            rows = [row for row in with_legal("PAUSE")
                    if str(row.get("candidate_kind") or "") == "CONTINUE_CURRENT"]
            # A resumable "stop now" must name the park condition the round really offered and
            # must carry the later time the same Decision names.
            if (len(rows) == 1 and pause.get("available") and pause.get("condition_ref")):
                return self._answer(
                    "PAUSE", rows[0], reason=reason,
                    rationale="script: set the line down to answer, come back later",
                    extra={
                        "reevaluation_hint_ref": str(pause["condition_ref"]),
                        "later_item": {"title": "回来把这句收完", "in_minutes": 5,
                                       "park_current": True},
                    })
        if policy == "resume":
            rows = with_legal("RESUME")
            if len(rows) == 1:
                return self._answer("RESUME", rows[0], reason=reason,
                                    rationale="script: come back to the work")
        if policy == "continue":
            rows = with_legal("CONTINUE")
            if len(rows) == 1:
                return self._answer("CONTINUE", rows[0], reason=reason,
                                    rationale="script: go on with the work")
        # No intent, or the round did not offer what it needs: an honest no-op, never an
        # invented verb/candidate.  The test asserts the offer in each branch.
        return self._answer("NO_ACTION", None, reason=reason,
                            rationale="script: nothing chosen")

    def complete(self, *, system_prompt: str, user_prompt: str, timeout_s: float = 0.0,
                 max_output_tokens: int = 0):
        from agency_model_client import ModelCallResult

        self.calls += 1
        try:
            payload = json.loads(user_prompt)
        except ValueError:
            payload = {}
        self.last_payload = dict(payload)
        situation = payload.get("situation_context") or {}
        self.last_offered = {
            "policy": self.policy,
            "candidates": [_safe_candidate(row) for row in (payload.get("candidates") or [])
                           if isinstance(row, Mapping)],
            "contact": dict(situation.get("contact") or {}),
            "park": dict(situation.get("park") or {}),
            "pause_condition": dict(situation.get("pause_condition") or {}),
            "legal_decision_enums": [str(word) for word in
                                     (payload.get("legal_decision_enums") or [])],
        }
        raw = self._select(payload, self.policy)
        return ModelCallResult(purpose="agency_cognition", provider="scripted",
                               model="scripted", text=json.dumps(raw, ensure_ascii=False),
                               latency_ms=1)


class WriterTransport:
    """The scripted content answer; the real ModelContinuationWriter still decides the edit."""

    backend = "scripted-visit-writer"
    provider = "scripted"
    model = "scripted"
    send_split_capable = False

    def __init__(self) -> None:
        self.text = NEW_SENTENCE
        self.calls = 0
        self.last_user_prompt = ""

    def complete(self, *, system_prompt: str, user_prompt: str, timeout_s: float = 0.0,
                 max_output_tokens: int = 0):
        from agency_model_client import ModelCallResult

        self.calls += 1
        self.last_user_prompt = str(user_prompt)
        payload = {"kind": "append_paragraph", "text": self.text,
                   "self_note": "scripted stand-in; not a product model"}
        return ModelCallResult(purpose="artifact_edit", provider="scripted",
                               model="scripted", text=json.dumps(payload, ensure_ascii=False),
                               latency_ms=1)


class LocalReplyTransport:
    """The bounded local-expression stand-in; nothing leaves the machine."""

    backend = "scripted-visit-reply"
    provider = "scripted"
    model = "scripted"
    send_split_capable = False

    def __init__(self, text: str = LOCAL_REPLY) -> None:
        self.text = text
        self.calls = 0
        self.last_user_prompt = ""

    def complete(self, *, system_prompt: str, user_prompt: str, timeout_s: float = 0.0,
                 max_output_tokens: int = 0):
        from agency_model_client import ModelCallResult

        self.calls += 1
        self.last_user_prompt = str(user_prompt)
        return ModelCallResult(purpose="local_reply", provider="scripted",
                               model="scripted", text=self.text, latency_ms=1)


def open_chain(root: Path | str, tag: str) -> SimpleNamespace:
    """The same isolated assembly the paused/resume chain uses, plus the local-reply client."""

    import autonomous_life_assembly as assembly
    import one_day_life as odl
    import life_artifact_port as lap
    import life_integration_ag2 as ag2
    import life_runtime_production as lrp
    import managed_artifact_action_adapter as maaa
    from agency_cognition_adapter import ProductionAgencyCognitionAdapter
    from agency_model_client import AgencyModelClient
    from model_continuation_writer import ModelContinuationWriter

    root = Path(root)
    services = base._start_services(root / "supply")
    runtime = None
    try:
        instance = root / "instance"
        data = odl.read_instance(instance)
        env = odl.instance_environment(instance)
        state_root = odl.life_state_root(instance)
        env.update({
            "NYAIRO_LIFE_SUPPLY_SOCKET": str(services.supply_path),
            "NYAIRO_LIFE_SUBJECT": str(data["subject_id"]),
            "NYAIRO_LIFE_WORKSPACE_ID": str(data["workspace_id"]),
            "NYAIRO_ARTIFACT_GRANT": str(data["artifact_grant_id"]),
        })
        decision_transport = VisitDecisionTransport()
        decision_client = AgencyModelClient(
            config={"provider": "scripted", "model": "scripted"},
            transport=decision_transport, purpose="agency_cognition",
            timeout_s=20.0, max_output_tokens=2048)
        cognition = ProductionAgencyCognitionAdapter(
            client=decision_client, model_id="stub:real-visit-during-writing",
            model_version="real-visit-during-writing-v1",
            timeout_s=20.0, max_output_tokens=2048)
        writer_transport = WriterTransport()
        writer_client = AgencyModelClient(
            config={"provider": "scripted", "model": "scripted"},
            transport=writer_transport, purpose="artifact_edit",
            timeout_s=20.0, max_output_tokens=2048)
        writer = ModelContinuationWriter(writer_client, max_new_chars=300, timeout_s=20.0,
                                         max_output_tokens=2048)
        reply_transport = LocalReplyTransport()
        reply_client = AgencyModelClient(
            config={"provider": "scripted", "model": "scripted"},
            transport=reply_transport, purpose="local_reply",
            timeout_s=20.0, max_output_tokens=260)
        port = lap.LifeArtifactPort(str(services.supply_path), data["subject_id"])
        adapter = maaa.SupplyManagedArtifactActionAdapter(
            port, grant_id=data["artifact_grant_id"], workspace_id=data["workspace_id"])
        switches = ag2.LifeRuntimeKillSwitches(
            life_runtime_enabled=True, agency_enabled=True, action_execution_enabled=True,
            proactive_enabled=False)
        runtime = lrp.build_production_life_runtime(
            state_root, kill_switches=switches, cognition_adapter=cognition,
            install_root=instance / "life", artifact_action_adapter=adapter)
        clock_holder = {"minutes": 0}

        def _fixture_clock():
            return base.moment(int(clock_holder["minutes"]))

        assembled = assembly.assemble_autonomous_life(
            runtime, environment=env, state_root=state_root, writer=writer, enabled=True,
            local_reply_client=reply_client, clock=_fixture_clock)
        if assembled["state"] != assembly.READY:
            raise AssertionError("assembly not READY: %r" % (assembled.get("reason"),))
        return SimpleNamespace(
            root=root, tag=tag, services=services, runtime=runtime,
            cycle=assembled["cycle"], runner=assembled["runner"],
            assembled=assembled, decision_transport=decision_transport,
            cognition=cognition, writer_transport=writer_transport, writer=writer,
            reply_transport=reply_transport, data=data, env=env, port=port,
            state_root=state_root, services_stopped=False, clock_holder=clock_holder)
    except BaseException:
        if runtime is not None:
            try:
                runtime.close()
            except Exception:
                pass
        try:
            base._stop_services(services)
        except Exception:
            pass
        raise


def resident_tick(chain: SimpleNamespace, minutes: int) -> dict[str, Any]:
    """One real serial resident step at the fixture clock's ``minutes``."""

    import autonomous_life_assembly as assembly

    chain.clock_holder["minutes"] = int(minutes)
    return dict(assembly.runner_tick(chain.assembled, act=True) or {})


def _lift(row: Mapping[str, Any]) -> dict[str, Any]:
    """One wake row with its ``extra`` facts lifted, exactly as ``safe_wake`` reads it."""

    out = dict(row)
    extra = row.get("extra")
    if isinstance(extra, Mapping):
        out.update(dict(extra))
    return out


def wake_rows(tick: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Every real Decision this tick ran: the feed-triggered wakes and the check window.

    ``runner_tick`` polls the feeds *before* the due gate.  A resume eligibility the same
    tick's upkeep just opened is therefore handled by an event wake, and the due gate then
    correctly reports NOT_DUE.  Both are the formal round; the test must read whichever ran.
    """

    rows = [_lift(rec) for rec in (tick.get("events") or []) if isinstance(rec, Mapping)]
    due = tick.get("due")
    if isinstance(due, Mapping):
        rows.append(_lift(due))
    return rows


def decided(tick: Mapping[str, Any], decision: str) -> dict[str, Any]:
    for row in wake_rows(tick):
        if str(row.get("decision") or "") == decision:
            return row
    return {}


def submit_visit(chain: SimpleNamespace, body: str, *, key: str) -> dict[str, Any]:
    answer = dict(chain.cycle.contact_inbox.submit({
        "event_kind": "LOCAL_MESSAGE",
        "body": body,
        "source_ref": "visit:test",
        "conversation_ref": "conv:visit:test",
        "message_ref": "msg:%s" % key,
        "occurred_at": base.stamp(0),
        "operation_key": key,
    }) or {})
    if not answer.get("ok"):
        raise AssertionError("the real inbox refused the visit: %r" % (answer,))
    return answer


def contact_row(tick: Mapping[str, Any]) -> dict[str, Any]:
    processed = list((tick.get("contacts") or {}).get("processed") or [])
    rows = [dict(row) for row in processed
            if str(row.get("kind") or "") == "LOCAL_MESSAGE"]
    if len(rows) != 1:
        raise AssertionError("expected exactly one processed ordinary visit: %r" % (processed,))
    return rows[0]


def start_work(chain: SimpleNamespace) -> str:
    chain.decision_transport.policy = "start"
    chain.writer_transport.text = base.START_TEXT
    tick = resident_tick(chain, 0)
    due = decided(tick, "START")
    if not due:
        raise AssertionError("the formal START did not happen: %r" % (tick,))
    activity_ref = str(due.get("activity_ref") or "")
    if not activity_ref:
        raise AssertionError("START created no Activity: %r" % (due,))
    return activity_ref


@POSIX_ONLY
class RealVisitDuringWritingTest(unittest.TestCase):
    def setUp(self) -> None:
        import g1_real_adoption as g1

        self._guard_cm = g1._offline_network_guard(tempfile.gettempdir())
        self._guard_cm.__enter__()
        self.addCleanup(self._guard_cm.__exit__, None, None, None)
        self.selfcheck = g1._offline_guard_selfcheck()

    def _assert_guard(self, row: Mapping[str, Any], *, where: str) -> None:
        for key in ("inet_refused", "inet6_refused", "dns_refused", "connect_refused"):
            self.assertTrue(bool(row.get(key)), "%s guard %s" % (where, key))
        self.assertTrue(bool(row.get("unix_ok")), "%s guard unix_ok" % where)

    def _new_chain(self, tag: str) -> SimpleNamespace:
        root = Path(tempfile.mkdtemp(prefix="nyairo-real-visit-%s-" % tag, dir="/tmp"))
        base.prepare_fixture(root)
        chain = open_chain(root, tag)
        self.addCleanup(base.close_chain, chain)
        return chain

    def _assert_choice_was_offered(self, due: Mapping[str, Any],
                                   offered: Mapping[str, Any], verb: str) -> None:
        """The wake's chosen candidate is one the round really offered with that verb legal."""

        selected = str(due.get("selected_candidate_ref") or "")
        rows = [row for row in (offered.get("candidates") or [])
                if str(row.get("candidate_id") or "") == selected]
        self.assertEqual(len(rows), 1, offered)
        self.assertIn(verb, rows[0].get("legal_decisions") or [], rows[0])

    # -- 1. finish the line: the selector picks CONTINUE from the round's own offer ---------
    def test_finish_the_line_through_the_formal_resident_round(self) -> None:
        self._assert_guard(self.selfcheck, where="parent")
        chain = self._new_chain("finish")
        artifact_id = str(chain.data["artifact_id"])
        activity_ref = start_work(chain)
        before_versions = base.owner_versions(chain, artifact_id)
        before_head = base.owner_head(chain, artifact_id)
        start_content = chain.port.resume_point(artifact_id).content or ""
        self.assertIn(base.START_TEXT, start_content)
        writer_calls_after_start = int(chain.writer_transport.calls)

        visit = submit_visit(chain, PARTNER_MESSAGE, key="visit:finish:1")
        event_ref = str((visit.get("data") or {}).get("event", {}).get("event_ref")
                        or visit.get("event_ref") or "")
        chain.decision_transport.policy = "finish"
        chain.writer_transport.text = NEW_SENTENCE
        tick = resident_tick(chain, base.STEP)
        due = decided(tick, "CONTINUE")

        # The visit really entered the Decision situation this tick: the transport row is
        # handled by the contact pass, but the round still sees it as an observed visit.
        offered = dict(chain.decision_transport.last_offered)
        self.assertEqual(int((offered.get("contact") or {}).get("observed_this_tick") or 0), 1,
                         offered)
        self.assertEqual(int((offered.get("contact") or {}).get("pending") or 0), 0, offered)
        self.assertNotIn(PARTNER_MESSAGE,
                         json.dumps(chain.decision_transport.last_payload, ensure_ascii=False),
                         "the visit's words may never become decision material")

        # The controlled selector's verb came from the candidate's own legal decisions.
        self._assert_choice_was_offered(due, offered, "CONTINUE")
        self.assertEqual(str(due.get("decision") or ""), "CONTINUE", due)
        self.assertEqual(str(due.get("outcome") or ""), "ACTED", due)
        self.assertEqual(str(due.get("activity_ref") or ""), activity_ref, due)

        # Exactly one real owner version, carrying her new sentence on top of the start text.
        self.assertEqual(base.owner_versions(chain, artifact_id), before_versions + 1)
        content = chain.port.resume_point(artifact_id).content or ""
        self.assertIn(NEW_SENTENCE, content)
        self.assertIn(base.START_TEXT, content)
        self.assertNotIn(PARTNER_MESSAGE, content)
        self.assertNotEqual(base.owner_head(chain, artifact_id), before_head)

        # The writer ran exactly once more, from the owner's text, never from the visit.
        self.assertEqual(int(chain.writer_transport.calls), writer_calls_after_start + 1)
        self.assertNotIn(PARTNER_MESSAGE, chain.writer_transport.last_user_prompt)
        self.assertNotIn(PARTNER_MESSAGE, json.dumps(
            chain.decision_transport.last_offered, ensure_ascii=False))

        # The visit itself was observed only: no pause, no Activity, no delivery.
        row = contact_row(tick)
        self.assertEqual(str(row.get("effect") or ""), "OBSERVATION_ONLY", row)
        self.assertFalse(bool(row.get("pause_requested")), row)
        self.assertFalse(bool(row.get("activity_started")), row)
        self.assertFalse(bool(row.get("delivered_to_user")), row)
        self.assertTrue(bool(row.get("no_pause")), row)
        self.assertTrue(bool(row.get("no_activity")), row)
        self.assertTrue(bool((row.get("response") or {}).get("archived")), row)

        reply = dict(chain.cycle.social_contacts.read_reply(event_ref, include_text=True) or {})
        self.assertTrue(bool((reply.get("data") or {}).get("reply", {}).get("reply_present")),
                        reply)
        self.assertFalse(bool(reply.get("delivered_to_user")), reply)
        self.assertFalse(bool(reply.get("external_channel_sent")), reply)
        self.assertEqual(str(((reply.get("data") or {}).get("reply") or {}).get("text") or ""),
                         LOCAL_REPLY)
        self.assertNotIn(LOCAL_REPLY, content)

    # -- 2. stop now: the selector picks PAUSE from the round's own offer, later RESUME -----
    def test_stop_now_then_continue_later_through_formal_decisions(self) -> None:
        self._assert_guard(self.selfcheck, where="parent")
        chain = self._new_chain("stop")
        artifact_id = str(chain.data["artifact_id"])
        activity_ref = start_work(chain)
        before_versions = base.owner_versions(chain, artifact_id)
        before_content = chain.port.resume_point(artifact_id).content or ""

        submit_visit(chain, PARTNER_MESSAGE, key="visit:stop:1")
        chain.decision_transport.policy = "stop"
        tick = resident_tick(chain, base.STEP)
        due = decided(tick, "PAUSE")
        offered = dict(chain.decision_transport.last_offered)

        self.assertEqual(int((offered.get("contact") or {}).get("observed_this_tick") or 0), 1,
                         offered)
        self._assert_choice_was_offered(due, offered, "PAUSE")
        self.assertTrue(bool((offered.get("pause_condition") or {}).get("available")), offered)
        self.assertEqual(str(due.get("decision") or ""), "PAUSE", due)
        self.assertEqual(str(due.get("outcome") or ""), "PAUSED", due)

        paused = base.activity(chain, activity_ref)
        self.assertEqual(str(paused.get("status") or ""), "PAUSED", paused)
        self.assertFalse(base.foreground(chain) or "")
        self.assertIs(paused.get("foreground_released"), True, paused)
        # No text changed, and a real condition was bound to the later time she named.
        self.assertEqual(base.owner_versions(chain, artifact_id), before_versions)
        self.assertEqual(chain.port.resume_point(artifact_id).content or "", before_content)
        rows = list(base.conditions(chain).values())
        self.assertEqual(len(rows), 1, rows)
        condition = dict(rows[0])
        self.assertEqual(str(condition.get("status") or ""), "PENDING", condition)
        self.assertEqual(str(condition.get("condition_kind") or ""), "TIME_AT_OR_AFTER")
        self.assertEqual(list(base.eligibilities(chain).values()), [])

        # The visit was still observed, never used to rewrite the draft or to pause/start.
        row = contact_row(tick)
        self.assertEqual(str(row.get("effect") or ""), "OBSERVATION_ONLY", row)
        self.assertFalse(bool(row.get("pause_requested")), row)
        self.assertFalse(bool(row.get("activity_started")), row)
        self.assertFalse(bool(row.get("delivered_to_user")), row)

        # Later: the owner's own upkeep opens the eligibility; a fresh Decision RESUMEs the same
        # Activity, and a normal CONTINUE really writes the later sentence.
        maintained = base.maintain(chain, base.STEP + 10)
        self.assertFalse(bool(maintained.get("auto_resumed")), maintained)
        open_rows = base.open_eligibilities(chain)
        self.assertEqual(len(open_rows), 1, open_rows)
        self.assertEqual(str(open_rows[0].get("activity_id") or ""), activity_ref, open_rows[0])

        chain.decision_transport.policy = "resume"
        resume_tick = resident_tick(chain, base.STEP * 2)
        resumed = decided(resume_tick, "RESUME")
        self.assertTrue(resumed, resume_tick)
        self._assert_choice_was_offered(resumed, chain.decision_transport.last_offered, "RESUME")
        self.assertEqual(str(resumed.get("activity_ref") or ""), activity_ref, resumed)
        self.assertEqual(str(base.activity(chain, activity_ref).get("status") or ""), "ACTIVE")

        chain.decision_transport.policy = "continue"
        chain.writer_transport.text = LATER_SENTENCE
        versions_before_continue = base.owner_versions(chain, artifact_id)
        continue_tick = resident_tick(chain, base.STEP * 3)
        continued = decided(continue_tick, "CONTINUE")
        self.assertTrue(continued, continue_tick)
        self._assert_choice_was_offered(continued, chain.decision_transport.last_offered,
                                        "CONTINUE")
        self.assertEqual(str(continued.get("outcome") or ""), "ACTED", continued)
        after = chain.port.resume_point(artifact_id).content or ""
        self.assertIn(LATER_SENTENCE, after)
        self.assertGreater(base.owner_versions(chain, artifact_id), versions_before_continue)
        self.assertNotIn(PARTNER_MESSAGE, after)

    # -- 3. no choice: neither the draft nor a sent message is fabricated ------------------
    def test_no_choice_writes_nothing_and_claims_nothing_sent(self) -> None:
        self._assert_guard(self.selfcheck, where="parent")
        chain = self._new_chain("none")
        artifact_id = str(chain.data["artifact_id"])
        start_work(chain)
        before_versions = base.owner_versions(chain, artifact_id)
        before_content = chain.port.resume_point(artifact_id).content or ""
        writer_calls_before = int(chain.writer_transport.calls)

        submit_visit(chain, PARTNER_MESSAGE, key="visit:none:1")
        chain.decision_transport.policy = "none"
        tick = resident_tick(chain, base.STEP)
        due = decided(tick, "NO_ACTION")
        offered = dict(chain.decision_transport.last_offered)

        self.assertEqual(int((offered.get("contact") or {}).get("observed_this_tick") or 0), 1,
                         offered)
        self.assertIn("NO_ACTION", offered.get("legal_decision_enums") or [], offered)
        self.assertTrue(due, tick)
        self.assertEqual(int(chain.writer_transport.calls), writer_calls_before,
                         "NO_ACTION must not reach the writer")
        self.assertEqual(base.owner_versions(chain, artifact_id), before_versions)
        self.assertEqual(chain.port.resume_point(artifact_id).content or "", before_content)

        row = contact_row(tick)
        self.assertEqual(str(row.get("effect") or ""), "OBSERVATION_ONLY", row)
        self.assertFalse(bool(row.get("pause_requested")), row)
        self.assertFalse(bool(row.get("activity_started")), row)
        self.assertFalse(bool(row.get("delivered_to_user")), row)
        self.assertTrue(bool(row.get("no_pause")), row)
        self.assertTrue(bool(row.get("no_activity")), row)
        # A local reply may be archived by the contact pass; it is still not a delivery and it
        # is not her draft.
        response = dict(row.get("response") or {})
        self.assertFalse(bool(response.get("delivered_to_user")), response)
        self.assertFalse(bool(response.get("external_channel_sent")), response)
        reply_text = str(response.get("text") or "")
        if reply_text:
            self.assertNotIn(reply_text,
                             chain.port.resume_point(artifact_id).content or "")

    # -- 4. real urgency keeps the existing cue and writes nothing by itself ---------------
    def test_urgent_visit_keeps_the_existing_cue_and_writes_nothing(self) -> None:
        import chiyo_bundle.lived_context_bridge as bridge
        import v08_emergent_echoes as echoes

        self._assert_guard(self.selfcheck, where="parent")
        chain = self._new_chain("urgent")
        artifact_id = str(chain.data["artifact_id"])
        start_work(chain)
        before_versions = base.owner_versions(chain, artifact_id)
        before_content = chain.port.resume_point(artifact_id).content or ""

        # The cue only fires when there is a live line to override: give the real echoes store
        # one unfinished thread (the same fixture call the existing urgency test uses).
        echoes.apply_emergent_echoes_mutation(
            chain.state_root,
            {"action": "note_lingering_thread", "summary_cn": "刚才那段还没收尾",
             "scope_kind": "work", "scope_ref": "work:last_line",
             "ttl_minutes": 120, "visibility": "private"},
            actor_side="subject", now_iso=base.stamp(0))
        cfg = {"day_root": str(chain.state_root), "memory": True,
               "phone": {"enabled": True, "private_artifacts": True}}
        ordinary = bridge.build_lived_turn_context(
            chain.state_root, cfg, PARTNER_MESSAGE, now_iso=base.stamp(0))
        urgent = bridge.build_lived_turn_context(
            chain.state_root, cfg, URGENT_MESSAGE, now_iso=base.stamp(0))
        self.assertNotIn(bridge._URGENCY_EXCEPTION_CUE, ordinary)
        self.assertIn(bridge._URGENCY_EXCEPTION_CUE, urgent,
                      "urgency must keep the existing exception cue")

        submit_visit(chain, URGENT_MESSAGE, key="visit:urgent:1")
        chain.decision_transport.policy = "none"
        tick = resident_tick(chain, base.STEP)
        due = decided(tick, "NO_ACTION")
        self.assertTrue(due, tick)
        self.assertEqual(base.owner_versions(chain, artifact_id), before_versions)
        self.assertEqual(chain.port.resume_point(artifact_id).content or "", before_content)
        row = contact_row(tick)
        self.assertEqual(str(row.get("effect") or ""), "OBSERVATION_ONLY", row)
        self.assertFalse(bool(row.get("pause_requested")), row)
        self.assertFalse(bool(row.get("activity_started")), row)
        self.assertFalse(bool(row.get("delivered_to_user")), row)


if __name__ == "__main__":
    unittest.main(verbosity=2)
