#!/usr/bin/env python3
"""v0.4 Ch.48 §九: finishing the last line (or pausing) at an ordinary visit.

What this file proves, and with which real channel
--------------------------------------------------
She is in the middle of a real private document held by the real Supply artist owner.  A partner
arrives for an ordinary chat.  The only two choices are hers:

* **finish the line, then answer** -- one commit through
  ``AutonomousLifeCycle._commit_next_version``; the new version really carries the sentence the
  writer produced, and the next ordinary visit does not mint a second version;
* **stop writing now** -- the existing ``life_pause`` bit stops the content request and the owner
  call; no text changes;
* **no choice** -- observing the message writes nothing at all.

The owner is **real**: ``tests/test_v04_work_revisit_history.SupplyOwner`` (``LifeSupplyService``
+ AF_UNIX + one canonical db in a unique fixture root).  Versions, heads and bodies are read back
from that owner.  The content client is a scripted stand-in -- it is explicitly *not* a product
model and makes no network call -- but the writer, merge, prompt, CAS, pause gate, operation key,
UNKNOWN resolution and receipts are all product code.

It also checks the boundaries this change must not cross:

* an ordinary (even urgent) visit is ``OBSERVATION_ONLY``: zero owner writes, no pause, no
  Activity, and never a draft edit;
* a partner-taught preference in a neighbouring scope is stored with
  ``applies_to_private_writing=False`` and is never rendered for private writing;
* urgency keeps the existing ``_URGENCY_EXCEPTION_CUE`` (the old "wrap up first" habit yields for
  that turn) and still writes nothing by itself;
* a real save refusal (stale head) is not reported as written and the original draft survives;
* a lost answer is resolved with the same operation key: one that landed is not saved twice, one
  that never landed is not called written and a retry creates exactly one version.

Run (WSL): ``/root/nya-venv/bin/python -B -m unittest tests.test_finish_a_line_or_pause -v``
"""

from __future__ import annotations

import json
import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
for entry in (str(ROOT), str(ROOT / "components"),
              str(ROOT / "components" / "life" / "scripts"),
              str(ROOT / "components" / "supply"),
              str(Path(__file__).resolve().parent)):
    if entry not in sys.path:
        sys.path.insert(0, entry)

import autonomous_life_cycle as alc  # noqa: E402
import life_artifact_port as lap  # noqa: E402
import life_co_presence as cop  # noqa: E402
import life_pause  # noqa: E402
import model_continuation_writer as mcw  # noqa: E402
import v04_elastic_play_learning as epl  # noqa: E402
import v08_emergent_echoes as echoes  # noqa: E402
import test_v04_work_revisit_history as base  # noqa: E402
from chiyo_bundle import lived_context_bridge as bridge  # noqa: E402

SUBJECT = base.SUBJECT

ORIG_LAST = "最后一句：窗外的雨停了，她还没决定要不要收笔。"
ORIG_BODY = "前面一段写的是旧街的灯，还有一封没寄出的信。\n\n" + ORIG_LAST
NEW_SENTENCE = "新写的一句：她把笔搁下，先听见门外的脚步。"
PARTNER_MESSAGE = "我路过，想问问你晚上吃什么。"
URGENT_MESSAGE = "这边有急事，赶紧回我一下。"
PARTNER_RULE = "以后改稿先给我看，别自己动笔。"

posix_only = unittest.skipIf(os.name == "nt",
                             "needs POSIX AF_UNIX sockets (run under WSL/Linux)")


class RecordingClient:
    """A scripted content transport: it records the real prompt the writer sent."""

    def __init__(self, reply: str) -> None:
        self.reply = reply
        self.requests: list[dict[str, Any]] = []

    def complete(self, *, system_prompt: str, user_prompt: str, timeout_s: float = 0.0,
                 max_output_tokens: int = 0):
        self.requests.append({"system_prompt": system_prompt, "user_prompt": user_prompt})

        class _Result:
            text = self.reply

        return _Result()


class _FakeInterruptionCoordinator:
    def __init__(self, view: dict[str, Any]) -> None:
        self._view = dict(view)

    def get_current_life_view(self) -> dict[str, Any]:
        return dict(self._view)


class _FakeRuntime:
    """Only the one read ``FiniteCoPresence.observe`` makes."""

    def __init__(self, view: dict[str, Any]) -> None:
        self.interruption_coordinator = _FakeInterruptionCoordinator(view)


def _append_reply(text: str = NEW_SENTENCE) -> str:
    return json.dumps({"kind": "append_paragraph", "text": text}, ensure_ascii=False)


@posix_only
class FinishLineOrPauseTest(unittest.TestCase):
    def setUp(self) -> None:
        self.root = base.unique_root("finish-line-")
        self.owner = base.SupplyOwner(self.root)
        self.addCleanup(self.owner.stop)
        self.state_root = self.root / "state"
        self.state_root.mkdir(parents=True, exist_ok=True)
        self.day_root = self.root / "day"
        self.day_root.mkdir(parents=True, exist_ok=True)
        self.workspace_id = self._provision_workspace()
        self.grant_id = self._issue_artifact_grant()
        self.port = lap.LifeArtifactPort(str(self.owner.socket_path), SUBJECT)

    # -- owner plumbing (operator-side, not the subject's) --------------------------------

    def _issue(self, capability: str, scope: str, target: str, authority_scope: str,
               use_mode: str, operation_id: str) -> str:
        answer = self.owner.call({"op": "issue_grant", "grant": {
            "subject": SUBJECT, "capability": capability, "scope": scope, "target": target,
            "authority_scope": authority_scope, "use_mode": use_mode,
            "operation_id": operation_id}})
        self.assertEqual(answer.get("status"), "ALLOW", answer)
        return str(answer["grant_id"])

    def _provision_workspace(self) -> str:
        grant = self._issue("PROVISION_PERSONAL_WORKSPACE", "workspace:personal",
                            "workspace:%s" % SUBJECT, "life-supply.workspace.v1",
                            "ONE_SHOT", "issue:workspace:%s" % SUBJECT)
        answer = self.owner.call({"op": "provision_workspace", "grant_id": grant,
                                  "operation_key": "finish-line:workspace:%s" % SUBJECT,
                                  "workspace": {"subject_id": SUBJECT}})
        self.assertEqual(answer.get("status"), "OK", answer)
        return str(answer["workspace"]["workspace_id"])

    def _issue_artifact_grant(self) -> str:
        return self._issue("COMMIT_MANAGED_ARTIFACT", "artifact:personal",
                           "workspace:%s" % self.workspace_id, "life-supply.artifact.v1",
                           "REUSABLE", "issue:artifact:finish-line")

    # -- fixtures and the real save path --------------------------------------------------

    @staticmethod
    def _now() -> str:
        return "2026-12-10T21:30:00+08:00"

    def _create_work(self, content: str = ORIG_BODY, tag: str = "work") -> str:
        outcome = self.port.create_artifact(
            workspace_id=self.workspace_id, title="写到一半的手记", content=content,
            grant_id=self.grant_id,
            operation_key=lap.operation_key_for("finish-line", tag, SUBJECT))
        self.assertTrue(outcome.applied, outcome)
        return str(outcome.artifact_id)

    def _versions(self, artifact_id: str) -> list[dict[str, Any]]:
        page = self.port.list_versions(artifact_id, limit=50)
        self.assertTrue(page.get("complete"), page)
        return list(page["entries"])

    def _content(self, artifact_id: str) -> str:
        point = self.port.resume_point(artifact_id)
        return str(point.content or "")

    def _head_id(self, artifact_id: str) -> str:
        head = self.port.read_head(artifact_id) or {}
        return str(head.get("version_id") or "")

    def _cycle(self, client: RecordingClient) -> alc.AutonomousLifeCycle:
        # ``subject_id`` is deliberately omitted: this test drives one explicit commit, not the
        # candidate source registration (which needs a runtime's candidate registry).
        return alc.AutonomousLifeCycle(
            SimpleNamespace(state_root=self.state_root),
            enabled=True, env={},
            artifact_port=self.port,
            workspace_id=self.workspace_id,
            artifact_grant_id=self.grant_id,
            writer=mcw.ModelContinuationWriter(client),
            pause_state_root=self.state_root,
        )

    @staticmethod
    def _base() -> dict[str, Any]:
        return {"activity_ref": "actv:finish-line", "correlation_id": "corr:finish-line",
                "decision_id": "dec:finish-line"}

    def _presence(self, *, atomic: bool = True) -> cop.FiniteCoPresence:
        view = {
            "foreground_activity_ref": "actv:private-writing",
            "interruptibility": "ATOMIC" if atomic else "OPEN",
            "communication_availability": "BOUNDARY_DEFERRED" if atomic else "OPEN",
        }
        return cop.FiniteCoPresence(_FakeRuntime(view), state_root=self.state_root,
                                    subject_id=SUBJECT, home="home:finish-line")

    def _note_lingering_thread(self) -> dict[str, Any]:
        """The real echoes engine records the line she has not finished yet."""

        projected, _status = echoes.apply_emergent_echoes_mutation(
            self.day_root,
            {"action": "note_lingering_thread", "summary_cn": "刚才那段还没收尾",
             "scope_kind": "work", "scope_ref": "work:last_line",
             "ttl_minutes": 120, "visibility": "private"},
            actor_side="subject", now_iso=self._now())
        return projected["lingering_threads"][-1]

    def _teach_preference(self, *, scope: str, instruction: str,
                          actor_side: str = "partner") -> dict[str, Any]:
        projected, _status = epl.apply_elastic_play_mutation(
            self.day_root,
            {"action": "teach_scoped_preference", "scope": scope, "instruction": instruction},
            actor_side=actor_side, now_iso=self._now())
        return projected

    def _preference_row(self, scope: str) -> dict[str, Any]:
        path = self.day_root / "phone" / "v04_elastic_play.json"
        doc = json.loads(path.read_text(encoding="utf-8"))
        rows = [row for row in doc.get("scoped_preferences") or []
                if isinstance(row, dict) and row.get("scope") == scope]
        self.assertEqual(len(rows), 1, doc.get("scoped_preferences"))
        return rows[0]

    # -- 1. an ordinary visit is an observation, never an edit ----------------------------

    def test_ordinary_visit_is_observation_only_and_never_edits_the_work(self) -> None:
        artifact_id = self._create_work()
        before = self._versions(artifact_id)
        old_head = self._head_id(artifact_id)

        seen = self._presence().observe({"kind": "LOCAL_MESSAGE", "body": PARTNER_MESSAGE})

        self.assertEqual(seen["effect"], cop.EFFECT_OBSERVATION_ONLY)
        self.assertEqual(seen["owners_written"], 0)
        self.assertFalse(seen["pause_requested"])
        self.assertFalse(seen["activity_started"])
        self.assertTrue(seen["boundary_deferred"])
        self.assertTrue(seen["respondable"],
                        "BOUNDARY_DEFERRED defers the foreground move, not the reply")
        self.assertFalse((self.state_root / "co_presence.json").exists(),
                         "an ordinary message must not create a co-presence session")
        self.assertFalse(life_pause.gate(self.state_root)["blocked"],
                         "an ordinary message must not write the pause bit")

        self.assertEqual(self._versions(artifact_id), before)
        self.assertEqual(self._head_id(artifact_id), old_head)
        self.assertEqual(self._content(artifact_id), ORIG_BODY)
        self.assertNotIn(PARTNER_MESSAGE, self._content(artifact_id))

    # -- 2. no choice writes nothing ------------------------------------------------------

    def test_no_choice_writes_nothing(self) -> None:
        artifact_id = self._create_work()
        before = self._versions(artifact_id)
        client = RecordingClient(_append_reply())
        cycle = self._cycle(client)

        seen = self._presence().observe({"kind": "LOCAL_MESSAGE", "body": PARTNER_MESSAGE})

        self.assertEqual(seen["effect"], cop.EFFECT_OBSERVATION_ONLY)
        self.assertEqual(client.requests, [], "neither the writer nor a commit may be reached")
        self.assertEqual(self._versions(artifact_id), before)
        self.assertEqual(self._content(artifact_id), ORIG_BODY)
        self.assertEqual(cycle.writer.call_count, 0)

    # -- 3. finishing the line is exactly one real version -------------------------------

    def test_finish_the_line_writes_one_real_version_with_the_new_sentence(self) -> None:
        artifact_id = self._create_work()
        before = self._versions(artifact_id)
        old_head = self._head_id(artifact_id)
        client = RecordingClient(_append_reply())
        cycle = self._cycle(client)

        receipt = cycle._commit_next_version(
            self.port.resume_point(artifact_id), self._base(), self._now())

        self.assertEqual(receipt.effect_state, "APPLIED", receipt)
        self.assertEqual(receipt.status, "OK", receipt)
        self.assertEqual(receipt.artifact_id, artifact_id)

        after = self._versions(artifact_id)
        self.assertEqual(len(after), len(before) + 1, after)
        self.assertEqual(after[0]["parent_version_id"], old_head,
                         "the new version must be a child of the head that was read")
        self.assertNotEqual(self._head_id(artifact_id), old_head)

        content = self._content(artifact_id)
        self.assertIn(NEW_SENTENCE, content, "the stored version must carry the real new sentence")
        self.assertIn(ORIG_LAST, content, "the last original sentence must be preserved")
        self.assertNotIn(PARTNER_MESSAGE, content)

        self.assertEqual(len(client.requests), 1)
        prompt = client.requests[0]["user_prompt"]
        self.assertIn(ORIG_LAST, prompt, "the writer works from the owner's real head")
        self.assertNotIn(PARTNER_MESSAGE, prompt,
                         "the partner's message is not raw material for her draft")
        self.assertNotIn(PARTNER_RULE, prompt)

        # The chat is answered after the line is finished; answering does not mint another
        # version, so one visit is never two saves.
        seen = self._presence().observe({"kind": "LOCAL_MESSAGE", "body": PARTNER_MESSAGE})
        self.assertEqual(seen["effect"], cop.EFFECT_OBSERVATION_ONLY)
        self.assertEqual(len(self._versions(artifact_id)), len(before) + 1)
        self.assertEqual(self._content(artifact_id).count(NEW_SENTENCE), 1)

    # -- 4. stopping now changes no text, and the work can resume -------------------------

    def test_pause_now_changes_no_text_and_refuses_the_save(self) -> None:
        artifact_id = self._create_work()
        before = self._versions(artifact_id)
        old_head = self._head_id(artifact_id)
        client = RecordingClient(_append_reply())
        cycle = self._cycle(client)

        life_pause.set_paused(self.state_root, True,
                              reason="subject_stops_to_answer", actor="subject")
        self.assertTrue(life_pause.gate(self.state_root)["blocked"])

        with self.assertRaises(life_pause.PauseConfirmedError):
            cycle._commit_next_version(
                self.port.resume_point(artifact_id), self._base(), self._now())

        self.assertEqual(client.requests, [], "the content request never starts while paused")
        self.assertEqual(self._versions(artifact_id), before)
        self.assertEqual(self._head_id(artifact_id), old_head)
        self.assertEqual(self._content(artifact_id), ORIG_BODY)

        # Resuming the work is the same head, one real save, no rewritten text.
        life_pause.set_paused(self.state_root, False,
                              reason="subject_resumes_writing", actor="subject")
        receipt = cycle._commit_next_version(
            self.port.resume_point(artifact_id), self._base(), self._now())
        self.assertEqual(receipt.effect_state, "APPLIED", receipt)
        self.assertEqual(len(self._versions(artifact_id)), len(before) + 1)
        self.assertEqual(self._content(artifact_id).count(NEW_SENTENCE), 1)

    # -- 5. an unconsented same-domain request cannot reach private writing ---------------

    def test_unconsented_partner_request_cannot_edit_private_writing(self) -> None:
        self._teach_preference(scope="work_revision", instruction=PARTNER_RULE)
        row = self._preference_row("work_revision")
        self.assertIs(row.get("applies_to_private_writing"), False, row)
        self.assertIs(row.get("applies_to_casual_chat"), False, row)
        self.assertEqual(row.get("locked_scope"), "work_revision")

        self.assertEqual(
            epl.read_scoped_preferences_for_scene_zero_write(
                self.day_root, active_scene_scope="private_story"), [])
        self.assertEqual(
            epl.read_scoped_preferences_for_scene_zero_write(
                self.day_root, active_scene_scope="casual_chat"), [])
        allowed = epl.read_scoped_preferences_for_scene_zero_write(
            self.day_root, active_scene_scope="work_revision")
        self.assertEqual(len(allowed), 1, allowed)
        self.assertIs(allowed[0].get("applies_to_private_writing"), False)

        with self.assertRaises(epl.V04ConflictError):
            self._teach_preference(scope="private_story", instruction=PARTNER_RULE)

        artifact_id = self._create_work()
        before = self._versions(artifact_id)
        seen = self._presence().observe(
            {"kind": "LOCAL_MESSAGE", "body": "你按我刚才说的，把第二段直接改成我的说法。"})
        self.assertEqual(seen["effect"], cop.EFFECT_OBSERVATION_ONLY)
        self.assertEqual(seen["owners_written"], 0)
        self.assertEqual(self._versions(artifact_id), before)
        self.assertEqual(self._content(artifact_id), ORIG_BODY)
        self.assertNotIn(PARTNER_RULE, self._content(artifact_id))

    # -- 6. urgency keeps the existing exception, and still writes nothing ----------------

    def test_urgent_visit_uses_existing_priority_cue_and_writes_nothing(self) -> None:
        self._teach_preference(scope="partner_explanation",
                               instruction="忙的时候可以先收尾再聊，别急着回。")
        self._note_lingering_thread()
        artifact_id = self._create_work()
        before = self._versions(artifact_id)
        cfg = {"day_root": str(self.day_root), "memory": True,
               "phone": {"enabled": True, "private_artifacts": True}}

        ordinary = bridge.build_lived_turn_context(
            self.day_root, cfg, PARTNER_MESSAGE, now_iso=self._now())
        urgent = bridge.build_lived_turn_context(
            self.day_root, cfg, URGENT_MESSAGE, now_iso=self._now())

        self.assertNotIn(bridge._URGENCY_EXCEPTION_CUE, ordinary)
        self.assertIn(bridge._URGENCY_EXCEPTION_CUE, urgent,
                      "urgency must use the existing exception, not the old deferred habit")
        self.assertEqual(self._versions(artifact_id), before,
                         "building a turn context is a read")

        seen = self._presence().observe({"kind": "LOCAL_MESSAGE", "body": URGENT_MESSAGE})
        self.assertEqual(seen["effect"], cop.EFFECT_OBSERVATION_ONLY)
        self.assertEqual(seen["owners_written"], 0)
        self.assertTrue(seen["respondable"])
        self.assertEqual(self._versions(artifact_id), before)
        self.assertEqual(self._content(artifact_id), ORIG_BODY)

    # -- 7. a real refusal is not "written", and the original survives -------------------

    def test_real_save_refusal_is_not_reported_as_written(self) -> None:
        artifact_id = self._create_work()
        before = self._versions(artifact_id)
        old_head = self._head_id(artifact_id)
        client = RecordingClient(_append_reply())
        cycle = self._cycle(client)

        point = self.port.resume_point(artifact_id)
        point.head_version_id = "artifact-version:stale-from-another-writer"
        receipt = cycle._commit_next_version(point, self._base(), self._now())

        self.assertEqual(receipt.effect_state, "CONFLICT", receipt)
        self.assertNotEqual(receipt.status, "OK", receipt)
        self.assertEqual(receipt.reason, "ARTIFACT_REFUSED", receipt)
        self.assertEqual(self._versions(artifact_id), before)
        self.assertEqual(self._head_id(artifact_id), old_head)
        self.assertEqual(self._content(artifact_id), ORIG_BODY)
        self.assertNotIn(NEW_SENTENCE, self._content(artifact_id),
                         "a refused save must never be presented as written")

        # The original head is still the real draft, so a fresh resume can save exactly once.
        good = cycle._commit_next_version(
            self.port.resume_point(artifact_id), self._base(), self._now())
        self.assertEqual(good.effect_state, "APPLIED", good)
        self.assertEqual(len(self._versions(artifact_id)), len(before) + 1)
        self.assertEqual(self._content(artifact_id).count(NEW_SENTENCE), 1)

    # -- 8. a lost answer that landed is not saved a second time --------------------------

    def test_lost_answer_that_landed_is_not_saved_twice(self) -> None:
        artifact_id = self._create_work()
        before = self._versions(artifact_id)
        client = RecordingClient(_append_reply())
        cycle = self._cycle(client)
        point = self.port.resume_point(artifact_id)

        with base._InjectedLostAnswer("commit_markdown", forward=True):
            receipt = cycle._commit_next_version(point, self._base(), self._now())

        self.assertEqual(receipt.effect_state, "APPLIED", receipt)
        after = self._versions(artifact_id)
        self.assertEqual(len(after), len(before) + 1)
        self.assertEqual(self._content(artifact_id).count(NEW_SENTENCE), 1)

        # The same activity step is retried after the answer was recovered: the same operation
        # key must not mint a second version.
        retry = cycle._commit_next_version(point, self._base(), self._now())
        self.assertEqual(retry.effect_state, "REFUSED", retry)
        self.assertEqual(retry.status, "BLOCKED", retry)
        self.assertEqual(retry.reason, "OPERATION_ALREADY_COMMITTED", retry)
        self.assertEqual(self._versions(artifact_id), after)
        self.assertEqual(self._content(artifact_id).count(NEW_SENTENCE), 1)

    # -- 9. a lost answer that never landed is not "written"; one retry writes once -------

    def test_lost_answer_that_never_landed_is_not_reported_as_written(self) -> None:
        artifact_id = self._create_work()
        before = self._versions(artifact_id)
        client = RecordingClient(_append_reply())
        cycle = self._cycle(client)
        point = self.port.resume_point(artifact_id)

        with base._InjectedLostAnswer("commit_markdown", forward=False):
            receipt = cycle._commit_next_version(point, self._base(), self._now())

        self.assertEqual(receipt.effect_state, "NO_CHANGE", receipt)
        self.assertEqual(receipt.reason, "OPERATION_NEVER_LANDED", receipt)
        self.assertNotEqual(receipt.status, "OK", receipt)
        self.assertEqual(self._versions(artifact_id), before)
        self.assertEqual(self._content(artifact_id), ORIG_BODY)
        self.assertNotIn(NEW_SENTENCE, self._content(artifact_id))

        retry = cycle._commit_next_version(point, self._base(), self._now())
        self.assertEqual(retry.effect_state, "APPLIED", retry)
        self.assertEqual(len(self._versions(artifact_id)), len(before) + 1)
        self.assertEqual(self._content(artifact_id).count(NEW_SENTENCE), 1)


if __name__ == "__main__":
    unittest.main()
