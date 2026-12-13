#!/usr/bin/env python3
"""v0.4 work-revisit · 正常续改的写作请求里，真的带着从 owner 读回的旧版正文。

测什么（证据分级）
------------------
* owner 是真的：复用 ``tests/test_v04_work_revisit_history.py`` 的 ``SupplyOwner``（真实
  ``LifeSupplyService`` + AF_UNIX + 同一 canonical db）。本文件只新建两版以上的作品，不重投旧夹具。
* 摘要是真的：``PrivateProjectService.continuation_excerpt()`` 通过 ``read_version`` 读到**上一版**
  正文，带上 ``version_id`` / ``version_number`` / 存库 hash；源被 tombstone 后它**不给正文**。
* 写作请求是真的：摘要装进 context 交给真实 ``ModelContinuationWriter.next_content``，由它自己的
  ``complete(system_prompt=…, user_prompt=…)`` 发出去；测试用只记录请求的 client 抓住那份
  ``user_prompt``，断言 sentinel 出现在**实际请求体**里，而不是断言一个 helper 的返回值。
  client 是替身（合法：本段禁止产品 completion），writer/prompt/合并/限额全是产品代码。

不做的事：不建候选、不走 AG1/AG2、不发模型、不写 Activity、不删任何东西；夹具根建在短 root 下并保留。
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
for entry in (str(ROOT), str(ROOT / "components"),
              str(ROOT / "components" / "life" / "scripts"),
              str(ROOT / "components" / "supply"),
              str(Path(__file__).resolve().parent)):
    if entry not in sys.path:
        sys.path.insert(0, entry)

import life_artifact_port as lap  # noqa: E402
import artifact_continuation_source as acs  # noqa: E402
import model_continuation_writer as mcw  # noqa: E402
import private_project_service as pps  # noqa: E402
import test_v04_work_revisit_history as base  # noqa: E402

SENTINEL_EARLIER = "EARLIER-VERSION-SENTINEL"
V1 = "第一版：%s 这一句只在旧版里。" % SENTINEL_EARLIER
V2 = "第二版：head 里的正文，没有那个标记。"
V3_HEAD = "第三版：现在的最新正文，也没有那个标记。"

posix_only = unittest.skipIf(os.name == "nt", "needs POSIX AF_UNIX (run under WSL/Linux)")


class RecordingClient:
    """A transport stand-in that keeps every request the real writer actually sent."""

    def __init__(self, reply: str) -> None:
        self.reply = reply
        self.requests: list[dict[str, Any]] = []

    def complete(self, *, system_prompt: str, user_prompt: str, timeout_s: float = 0.0,
                 max_output_tokens: int = 0):
        self.requests.append({"system_prompt": system_prompt, "user_prompt": user_prompt})

        class _Result:
            text = self.reply

        return _Result()


class _OwnerFixture(unittest.TestCase):
    """Real Supply owner, real port, real project service, one small work of hers.

    Shared by the automatic earlier-version test and the deliberate older-version test below: both
    are about the same real chain (owner -> port -> project service -> writer request), and neither
    runs a model, creates a candidate, or writes an Activity.
    """

    def setUp(self) -> None:
        self.root = (Path(os.environ.get("NYAIRO_WORK_REVISIT_ROOT")
                          or os.environ.get("PI_SCRATCH_DIR") or "/tmp")
                     / ("wr-writer-%d-%d" % (os.getpid(), time.time_ns())))
        self.root.mkdir(parents=True, exist_ok=False)
        self.owner = base.SupplyOwner(self.root)
        self.addCleanup(self.owner.stop)
        self.workspace_id = self._provision_workspace()
        self.grant_id = self._issue_artifact_grant()
        self.port = lap.LifeArtifactPort(str(self.owner.socket_path), base.SUBJECT)
        self.work_id = self._seed_two_versions()
        self.service = pps.PrivateProjectService(self.port, self.workspace_id, self.grant_id)

    # -- owner plumbing (operator ops) ---------------------------------------------------
    def _issue(self, capability: str, scope: str, target: str, authority_scope: str,
               use_mode: str, operation_id: str) -> str:
        answer = self.owner.call({"op": "issue_grant", "grant": {
            "subject": base.SUBJECT, "capability": capability, "scope": scope, "target": target,
            "authority_scope": authority_scope, "use_mode": use_mode,
            "operation_id": operation_id}})
        self.assertEqual(answer.get("status"), "ALLOW", answer)
        return str(answer["grant_id"])

    def _provision_workspace(self) -> str:
        grant = self._issue("PROVISION_PERSONAL_WORKSPACE", "workspace:personal",
                            "workspace:%s" % base.SUBJECT, "life-supply.workspace.v1",
                            "ONE_SHOT", "issue:workspace:%s" % base.SUBJECT)
        answer = self.owner.call({"op": "provision_workspace", "grant_id": grant,
                                  "operation_key": "wr-writer:workspace:%s" % base.SUBJECT,
                                  "workspace": {"subject_id": base.SUBJECT}})
        self.assertEqual(answer.get("status"), "OK", answer)
        return str(answer["workspace"]["workspace_id"])

    def _issue_artifact_grant(self) -> str:
        return self._issue("COMMIT_MANAGED_ARTIFACT", "artifact:personal",
                           "workspace:%s" % self.workspace_id, "life-supply.artifact.v1",
                           "REUSABLE", "issue:artifact:writer")

    def _seed_two_versions(self) -> str:
        outcome = self.port.create_artifact(
            workspace_id=self.workspace_id, title="两版的手记", content=V1,
            grant_id=self.grant_id,
            operation_key=lap.operation_key_for("wr-writer", "v1", base.SUBJECT))
        self.assertTrue(outcome.applied, outcome)
        artifact_id = str(outcome.artifact_id)
        head = self.port.read_head(artifact_id) or {}
        second = self.port.commit_version(
            artifact_id=artifact_id, expected_head=str(head["version_id"]), content=V2,
            grant_id=self.grant_id,
            operation_key=lap.operation_key_for("wr-writer", "v2", base.SUBJECT))
        self.assertTrue(second.applied, second)
        return artifact_id


@posix_only
class WriterCarriesEarlierVersionTest(_OwnerFixture):
    """The automatic half: the version behind the head reaches the real request."""

    # -- the one thing the automatic half is about ---------------------------------------
    def test_earlier_version_excerpt_reaches_the_actual_writer_request(self) -> None:
        excerpt = self.service.continuation_excerpt(self.work_id, max_chars=200)
        self.assertTrue(excerpt.get("ok"), excerpt)
        self.assertIn(SENTINEL_EARLIER, excerpt["excerpt"])
        self.assertEqual(excerpt["version_number"], 1)
        self.assertTrue(excerpt["version_id"])

        point = self.port.resume_point(self.work_id)
        self.assertNotIn(SENTINEL_EARLIER, point.content or "",
                         "the head must not contain the old sentence: the writer gets it only "
                         "through the pinned excerpt")
        client = RecordingClient('{"kind":"append_paragraph","text":"新加的一句。"}')
        writer = mcw.ModelContinuationWriter(client)
        written = writer.next_content(
            point, observed_at="2026-10-28T12:00:00+08:00",
            context={"earlier_versions": [excerpt]})
        self.assertTrue(written)

        self.assertEqual(len(client.requests), 1)
        request = json.loads(client.requests[0]["user_prompt"])
        self.assertIn("earlier_versions", request)
        self.assertEqual(request["earlier_versions"][0]["version_number"], 1)
        self.assertIn(SENTINEL_EARLIER, request["earlier_versions"][0]["excerpt"])
        # Real request body, not a context dict: the sentinel is inside the JSON the transport got.
        self.assertIn(SENTINEL_EARLIER, client.requests[0]["user_prompt"])
        # The head is still the head: the current text in the same request is the new version.
        self.assertIn(V2, request["tail_of_current_text"])
        self.assertNotIn(SENTINEL_EARLIER, request["tail_of_current_text"])

    def test_a_blocked_source_sends_no_old_text_to_the_writer(self) -> None:
        derived = self.service.create_derived_project(
            title="派生的一件", content="派生正文，没有标记。", source_artifact_id=self.work_id,
            source_version_id=str((self.port.read_head(self.work_id) or {})["version_id"]),
            purpose="adapt", operation_key="wr-writer:derive:1")
        self.assertTrue(derived.get("ok"), derived)
        derived_id = str(derived["artifact_id"])
        head = self.port.read_head(derived_id) or {}
        self.port.commit_version(
            artifact_id=derived_id, expected_head=str(head["version_id"]),
            content="派生第二版。", grant_id=self.grant_id,
            operation_key="wr-writer:derive:commit")
        revision = int((self.port.read_artifact(self.work_id)["artifact"])["revision"])
        answer = self.owner.call({"op": "tombstone", "grant_id": self.grant_id,
                                  "operation_key": "wr-writer:tomb:%s" % revision,
                                  "artifact": {"subject_id": base.SUBJECT,
                                               "artifact_id": self.work_id,
                                               "expected_revision": revision}})
        self.assertEqual(answer.get("status"), "OK", answer)

        excerpt = self.service.continuation_excerpt(derived_id)
        # Withholding is reported, not disguised: no body is handed out and the reason names the
        # blocked source.  ``ok`` here means "the owner was asked and answered", not "text found".
        self.assertIsNone(excerpt.get("excerpt"))
        self.assertTrue(excerpt.get("content_withheld"), excerpt)
        self.assertEqual(excerpt.get("reason_code"), "SOURCE_NOT_READABLE")

        point = self.port.resume_point(derived_id)
        client = RecordingClient('{"kind":"append_paragraph","text":"不该出现旧版。"}')
        writer = mcw.ModelContinuationWriter(client)
        context = {} if excerpt.get("excerpt") is None else {"earlier_versions": [excerpt]}
        writer.next_content(point, observed_at="2026-10-28T12:00:00+08:00", context=context)
        self.assertNotIn(SENTINEL_EARLIER, client.requests[0]["user_prompt"])


@posix_only
class SelectedOlderVersionTest(_OwnerFixture):
    """v0.4 everyday work: the version she picked *on purpose*, not just the one behind the head.

    With v1/v2/v3 on the same work the automatic context is v2, while the deliberate choice is v1.
    The sentinel exists in v1 only, so "the request really carried the version she chose" is
    decidable from the request body, and a v2 decoy cannot pass for the answer.
    """

    def _commit_third(self) -> str:
        head = self.port.read_head(self.work_id) or {}
        outcome = self.port.commit_version(
            artifact_id=self.work_id, expected_head=str(head["version_id"]), content=V3_HEAD,
            grant_id=self.grant_id,
            operation_key=lap.operation_key_for("wr-writer", "v3", base.SUBJECT))
        self.assertTrue(outcome.applied, outcome)
        return str((self.port.read_head(self.work_id) or {})["version_id"])

    def _v1(self) -> str:
        page = self.port.list_versions(self.work_id, limit=10)
        first = [row for row in page["entries"] if int(row["version_number"]) == 1]
        self.assertEqual(len(first), 1, page)
        return str(first[0]["version_id"])

    def _other_artifact_version(self) -> tuple[str, str]:
        outcome = self.port.create_artifact(
            workspace_id=self.workspace_id, title="另一件作品", content="另一件作品的正文。",
            grant_id=self.grant_id,
            operation_key=lap.operation_key_for("wr-writer", "other-v1", base.SUBJECT))
        self.assertTrue(outcome.applied, outcome)
        other_id = str(outcome.artifact_id)
        head = self.port.read_head(other_id) or {}
        return other_id, str((self.port.read_head(other_id) or {})["version_id"])

    def test_the_picked_old_version_reaches_the_request_and_the_adjacent_one_does_not(self) -> None:
        head_v3 = self._commit_third()
        v1_id = self._v1()
        self.assertNotEqual(v1_id, head_v3)

        selected = self.service.selected_version_excerpt(self.work_id, v1_id, max_chars=200)
        self.assertTrue(selected.get("ok"), selected)
        self.assertEqual(selected["artifact_id"], self.work_id)
        self.assertEqual(selected["version_id"], v1_id)
        self.assertEqual(int(selected["version_number"]), 1)
        self.assertIn(SENTINEL_EARLIER, selected["excerpt"])
        self.assertEqual(selected["head_version_id"], head_v3)

        # The automatic half is a *different* version and holds no sentinel: if the writer were
        # handed the adjacent version instead of the chosen one, the assertion below would fail.
        earlier = self.service.continuation_excerpt(self.work_id, max_chars=200)
        self.assertTrue(earlier.get("ok"), earlier)
        self.assertEqual(int(earlier["version_number"]), 2)
        self.assertNotIn(SENTINEL_EARLIER, earlier["excerpt"] or "")

        point = self.port.resume_point(self.work_id)
        self.assertIn(V3_HEAD, point.content or "")
        client = RecordingClient('{"kind":"append_paragraph","text":"接着写。"}')
        writer = mcw.ModelContinuationWriter(client)
        writer.next_content(point, observed_at="2026-12-12T09:00:00+08:00",
                            context={"earlier_versions": [earlier], "selected_version": selected})

        self.assertEqual(len(client.requests), 1)
        request = json.loads(client.requests[0]["user_prompt"])
        chosen = request["selected_version"]
        self.assertEqual(chosen["artifact_id"], self.work_id)
        self.assertEqual(chosen["version_id"], v1_id)
        self.assertEqual(int(chosen["version_number"]), 1)
        self.assertIn(SENTINEL_EARLIER, chosen["excerpt"])
        # The automatic half coexists, is still the other version, and still holds no sentinel.
        self.assertEqual(len(request["earlier_versions"]), 1)
        self.assertEqual(int(request["earlier_versions"][0]["version_number"]), 2)
        self.assertNotIn(SENTINEL_EARLIER, request["earlier_versions"][0]["excerpt"])
        # The current text is still the head: the choice is context for continuing it, not a rollback.
        self.assertIn(V3_HEAD, request["tail_of_current_text"])
        self.assertNotIn(SENTINEL_EARLIER, request["tail_of_current_text"])
        # In the body the transport actually received, the old sentence appears exactly once.
        self.assertEqual(client.requests[0]["user_prompt"].count(SENTINEL_EARLIER), 1)

    def test_a_forged_or_nonsense_version_identity_is_withheld_and_writes_nothing(self) -> None:
        head_v3 = self._commit_third()
        other_artifact, other_version = self._other_artifact_version()
        versions_before = int(self.port.list_versions(self.work_id, limit=50)["total_versions"])

        # Another artifact's version, asked for through *this* work's name: the owner refuses and
        # no body is handed out.
        forged = self.service.selected_version_excerpt(self.work_id, other_version)
        self.assertFalse(forged.get("ok"), forged)
        self.assertEqual(forged.get("reason_code"), pps.REASON_VERSION_NOT_IN_ARTIFACT)
        self.assertIsNone(forged.get("excerpt"))
        self.assertNotIn("content", forged)

        # The head is not history: "the current text" is the writer's own job, not a chosen source.
        head_choice = self.service.selected_version_excerpt(self.work_id, head_v3)
        self.assertFalse(head_choice.get("ok"), head_choice)
        self.assertEqual(head_choice.get("reason_code"), pps.REASON_SELECTED_VERSION_IS_HEAD)
        self.assertIsNone(head_choice.get("excerpt"))

        # A refused answer never becomes a writer key: the request carries no old text at all.
        point = self.port.resume_point(self.work_id)
        client = RecordingClient('{"kind":"append_paragraph","text":"照常写。"}')
        for answer in (forged, head_choice):
            context = ({"selected_version": answer} if answer.get("excerpt") is not None else {})
            mcw.ModelContinuationWriter(client).next_content(
                point, observed_at="2026-12-12T09:00:00+08:00", context=context)
        self.assertEqual(len(client.requests), 2)
        for sent in client.requests:
            self.assertNotIn("selected_version", json.loads(sent["user_prompt"]))
            self.assertNotIn(SENTINEL_EARLIER, sent["user_prompt"])

        # Reading (and refusing) creates no version and moves no head on any artifact.
        self.assertEqual(int(self.port.list_versions(self.work_id, limit=50)["total_versions"]),
                         versions_before)
        self.assertEqual(str((self.port.read_head(self.work_id) or {})["version_id"]), head_v3)
        self.assertEqual(str((self.port.read_head(other_artifact) or {})["version_id"]),
                         other_version)


WORK_ID = "artifact:" + "a" * 32
WORKSPACE = "workspace:wr-writer"
GRANT = "grant:wr-writer"


def _point() -> lap.ArtifactResumePoint:
    return lap.ArtifactResumePoint(
        artifact_id=WORK_ID, title="两版的手记", head_version_id="artifact-version:head",
        version_number=2, content=V2, lifecycle="ACTIVE", revision=3)


class _FakeEarlierService:
    """A project-service stand-in: returns the answer it was given, records each read."""

    def __init__(self, answer: Any) -> None:
        self.answer = answer
        self.calls: list[tuple[str, int]] = []

    def continuation_excerpt(self, artifact_id: str, *, max_chars: int = 600) -> Any:
        self.calls.append((artifact_id, max_chars))
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


SELECTED_VERSION_ID = "artifact-version:older"
SELECTED_VERSION_REF = "artifactversion:%s" % SELECTED_VERSION_ID


class _FakeSelectedService(_FakeEarlierService):
    """Same stand-in, plus the deliberate-read method the cycle calls for a chosen version."""

    def __init__(self, answer: Any) -> None:
        super().__init__({"ok": True, "excerpt": None, "reason_code": "NO_EARLIER_VERSION"})
        self.selected_answer = answer
        self.selected_calls: list[tuple[str, str]] = []

    def selected_version_excerpt(self, artifact_id: str, version_id: str, *,
                                 max_chars: int = 600) -> Any:
        self.selected_calls.append((artifact_id, version_id))
        if isinstance(self.selected_answer, Exception):
            raise self.selected_answer
        return self.selected_answer


class _FakeRevisitSource:
    """The artifact source's own record of the older version it offered, and nothing else."""

    source_kind = acs.SOURCE_PERSONAL_OPPORTUNITY
    revisit_candidate_id = staticmethod(acs.ArtifactContinuationSource.revisit_candidate_id)

    def __init__(self, artifact_id: str = WORK_ID, version_id: str = SELECTED_VERSION_ID,
                 head_version_id: str = "artifact-version:head",
                 head_version_number: int = 3, version_number: int = 1) -> None:
        self.last_revisit_items = {
            self.revisit_candidate_id(artifact_id, version_id): {
                "artifact_id": artifact_id,
                "version_id": version_id,
                "version_number": version_number,
                "source_ref": "artifact:%s" % artifact_id,
                "version_ref": "artifactversion:%s" % version_id,
                "head_version_id": head_version_id,
                "head_version_number": head_version_number,
            }
        }

    def candidate(self, **overrides: Any) -> dict[str, Any]:
        """The committed-candidate payload AG-1/AG-2 would have stored for the chosen offer."""
        entry = next(iter(self.last_revisit_items.values()))
        payload = {
            "candidate_id": next(iter(self.last_revisit_items)),
            "candidate_kind": "CONSIDER_PERSONAL_OPPORTUNITY",
            "source_kind": acs.SOURCE_PERSONAL_OPPORTUNITY,
            "source_ref": entry["source_ref"],
            "target_refs": [entry["source_ref"], entry["version_ref"]],
        }
        payload.update(overrides)
        return payload


@posix_only
class CycleEarlierVersionWiringTest(unittest.TestCase):
    """The cycle is the missing link: it must put the owner-read excerpt into the real request.

    No owner and no model: the cycle is built with a stand-in port and an injected project
    service, while the writer/prompt/request body remain the product code.  The cycle itself is
    imported here rather than at module scope: it pulls in ``fcntl``-based modules, so this class
    lives under the same POSIX gate as the owner-backed tests above.
    """

    def _cycle(self, client: RecordingClient, *, workspace_id: Any = WORKSPACE,
               grant_id: Any = GRANT) -> Any:
        import autonomous_life_cycle as alc
        root = Path(tempfile.mkdtemp(prefix="earlier-cycle-"))
        self.addCleanup(shutil.rmtree, str(root), True)
        return alc.AutonomousLifeCycle(
            SimpleNamespace(state_root=root), enabled=True, env={},
            artifact_port=object(), workspace_id=workspace_id, artifact_grant_id=grant_id,
            writer=mcw.ModelContinuationWriter(client))

    def test_really_sent_request_carries_the_earlier_version(self) -> None:
        client = RecordingClient('{"kind":"append_paragraph","text":"新加的一句。"}')
        cycle = self._cycle(client)
        service = _FakeEarlierService({
            "ok": True, "excerpt": V1, "version_id": "artifact-version:old",
            "version_number": 1, "reason_code": "OK"})
        cycle._earlier_project_service = service

        written = cycle._next_content(_point(), observed_at="2026-10-28T12:00:00+08:00")
        self.assertTrue(written)
        # Exactly one bounded read, for this work, at the documented cap.
        self.assertEqual(service.calls, [(WORK_ID, 600)])

        self.assertEqual(len(client.requests), 1)
        request = json.loads(client.requests[0]["user_prompt"])
        self.assertEqual(len(request["earlier_versions"]), 1)
        self.assertEqual(request["earlier_versions"][0]["version_number"], 1)
        self.assertEqual(request["earlier_versions"][0]["version_id"], "artifact-version:old")
        # The sentinel is in the JSON the transport actually received, not merely in a dict.
        self.assertIn(SENTINEL_EARLIER, client.requests[0]["user_prompt"])
        self.assertNotIn(SENTINEL_EARLIER, request["tail_of_current_text"])

    def test_no_key_when_the_service_fails_withholds_or_is_unwired(self) -> None:
        cases = {
            "not_ok": {"ok": False, "excerpt": V1, "version_number": 1},
            "no_excerpt": {"ok": True, "excerpt": None, "version_number": 1},
            "blank_excerpt": {"ok": True, "excerpt": "   ", "version_number": 1},
            "exception": RuntimeError("owner unavailable"),
        }
        for label, answer in cases.items():
            with self.subTest(label):
                client = RecordingClient('{"kind":"append_paragraph","text":"照常写。"}')
                cycle = self._cycle(client)
                cycle._earlier_project_service = _FakeEarlierService(answer)
                written = cycle._next_content(_point(), observed_at="2026-10-28T12:00:00+08:00")
                self.assertTrue(written, "a failed earlier read must not fail the writing step")
                request = json.loads(client.requests[0]["user_prompt"])
                self.assertNotIn("earlier_versions", request)
                self.assertNotIn(SENTINEL_EARLIER, client.requests[0]["user_prompt"])

        # Unwired workspace: no read at all, no key, writing still happens.
        client = RecordingClient('{"kind":"append_paragraph","text":"没有工作区也照写。"}')
        cycle = self._cycle(client, workspace_id=None)
        service = _FakeEarlierService({"ok": True, "excerpt": V1, "version_number": 1})
        cycle._earlier_project_service = service
        cycle._next_content(_point(), observed_at="2026-10-28T12:00:00+08:00")
        self.assertEqual(service.calls, [])
        self.assertNotIn("earlier_versions", json.loads(client.requests[0]["user_prompt"]))

    def test_the_project_service_is_built_once_and_reused(self) -> None:
        client = RecordingClient('{"kind":"append_paragraph","text":"写两次。"}')
        cycle = self._cycle(client)
        built: list[tuple[str, str]] = []

        class _Service:
            def __init__(self, port: Any, workspace_id: str, grant_id: str) -> None:
                built.append((workspace_id, grant_id))

            def continuation_excerpt(self, artifact_id: str, *, max_chars: int = 600) -> dict:
                return {"ok": True, "excerpt": "旧版一句。", "version_id": "v1",
                        "version_number": 1}

        with mock.patch.object(pps, "PrivateProjectService", _Service):
            cycle._next_content(_point(), observed_at="2026-10-28T12:00:00+08:00")
            cycle._next_content(_point(), observed_at="2026-10-28T12:00:00+08:00")
        self.assertEqual(built, [(WORKSPACE, GRANT)])
        self.assertEqual(len(client.requests), 2)


@posix_only
class CycleSelectedVersionWiringTest(unittest.TestCase):
    """The cycle must bind the *committed choice* to the source's own record, then send it once.

    No owner and no model: the source's collection-time record and the candidate store are
    stand-ins, the project service is injected, and the writer / prompt / request body are the
    product code.  What is under test is the binding and the fail-closed behaviour -- a candidate
    that merely *mentions* a version ref is not a choice, and a refused read never reaches the
    request.
    """

    def _cycle(self, client: RecordingClient, candidate: Any, *, workspace_id: Any = WORKSPACE,
               grant_id: Any = GRANT) -> Any:
        import autonomous_life_cycle as alc
        root = Path(tempfile.mkdtemp(prefix="selected-cycle-"))
        self.addCleanup(shutil.rmtree, str(root), True)
        runtime = SimpleNamespace(
            state_root=root,
            candidate_read=SimpleNamespace(
                get_candidate=lambda _ref: (dict(candidate) if candidate else None)))
        return alc.AutonomousLifeCycle(
            runtime, enabled=True, env={}, artifact_port=object(), workspace_id=workspace_id,
            artifact_grant_id=grant_id, writer=mcw.ModelContinuationWriter(client))

    @staticmethod
    def _record(ref: Any) -> Any:
        return SimpleNamespace(selected_candidate_ref=ref)

    def test_the_committed_choice_is_bound_and_sent_once(self) -> None:
        client = RecordingClient('{"kind":"append_paragraph","text":"接着写。"}')
        source = _FakeRevisitSource()
        candidate = source.candidate()
        cycle = self._cycle(client, candidate)
        cycle.artifact_source = source

        selection = cycle._selected_revisit_selection(self._record(candidate["candidate_id"]))
        self.assertEqual(selection["artifact_id"], WORK_ID)
        self.assertEqual(selection["version_id"], SELECTED_VERSION_ID)
        self.assertEqual(int(selection["version_number"]), 1)
        cycle._round_revisit_selection = selection

        service = _FakeSelectedService({
            "ok": True, "artifact_id": WORK_ID, "version_id": SELECTED_VERSION_ID,
            "version_number": 1, "head_version_id": "artifact-version:head",
            "head_version_number": 3, "excerpt": V1})
        cycle._earlier_project_service = service

        written = cycle._next_content(_point(), observed_at="2026-12-12T09:00:00+08:00")
        self.assertTrue(written)
        # Exactly one read, of exactly the version that was chosen -- not "some old version".
        self.assertEqual(service.selected_calls, [(WORK_ID, SELECTED_VERSION_ID)])

        self.assertEqual(len(client.requests), 1)
        request = json.loads(client.requests[0]["user_prompt"])
        chosen = request["selected_version"]
        self.assertEqual(chosen["artifact_id"], WORK_ID)
        self.assertEqual(chosen["version_id"], SELECTED_VERSION_ID)
        self.assertEqual(int(chosen["version_number"]), 1)
        self.assertIn(SENTINEL_EARLIER, chosen["excerpt"])
        self.assertIn(SENTINEL_EARLIER, client.requests[0]["user_prompt"])
        self.assertNotIn(SENTINEL_EARLIER, request["tail_of_current_text"])
        # The choice is spent by the request it was made for.
        self.assertIsNone(cycle._round_revisit_selection)

    def test_a_mention_of_a_version_is_not_a_choice(self) -> None:
        source = _FakeRevisitSource()
        good = source.candidate()
        cases = {
            # A candidate id the source never recorded (the ordinary continuation candidate also
            # names a version ref -- the head -- and must never be read as "a chosen old version").
            "unknown_candidate": (good, {"candidate_id": "cand:not-from-this-source"}),
            "other_artifact": (good, {"source_ref": "artifact:artifact:%s" % ("b" * 32)}),
            "no_version_ref": (good, {"target_refs": ["artifact:%s" % WORK_ID]}),
            "other_source_kind": (good, {"source_kind": "CURRENT_ACTIVITY"}),
        }
        for label, (base_payload, overrides) in cases.items():
            with self.subTest(label):
                candidate = dict(base_payload, **overrides)
                cycle = self._cycle(RecordingClient('{"kind":"append_paragraph","text":"照写。"}'),
                                    candidate)
                cycle.artifact_source = source
                self.assertIsNone(
                    cycle._selected_revisit_selection(self._record(candidate["candidate_id"])))

    def test_a_refused_or_foreign_selection_sends_no_old_text(self) -> None:
        selection = {"artifact_id": WORK_ID, "version_id": SELECTED_VERSION_ID,
                     "version_number": 1}
        cases = {
            "not_ok": {"ok": False, "version_id": SELECTED_VERSION_ID, "excerpt": V1},
            "head_instead": {"ok": False, "reason_code": "SELECTED_VERSION_IS_HEAD",
                             "version_id": SELECTED_VERSION_ID},
            "no_excerpt": {"ok": True, "artifact_id": WORK_ID,
                           "version_id": SELECTED_VERSION_ID, "excerpt": None},
            "blank_excerpt": {"ok": True, "artifact_id": WORK_ID,
                              "version_id": SELECTED_VERSION_ID, "excerpt": "   "},
            # The owner answered about a *different* version than the one chosen.
            "other_version": {"ok": True, "artifact_id": WORK_ID,
                              "version_id": "artifact-version:someone-else", "excerpt": V1},
            "exception": RuntimeError("owner unavailable"),
        }
        for label, answer in cases.items():
            with self.subTest(label):
                client = RecordingClient('{"kind":"append_paragraph","text":"照常写。"}')
                cycle = self._cycle(client, None)
                cycle._earlier_project_service = _FakeSelectedService(answer)
                cycle._round_revisit_selection = dict(selection)
                written = cycle._next_content(_point(), observed_at="2026-12-12T09:00:00+08:00")
                self.assertTrue(written, "a failed selected-version read must not fail the write")
                self.assertNotIn("selected_version",
                                 json.loads(client.requests[0]["user_prompt"]))
                self.assertNotIn(SENTINEL_EARLIER, client.requests[0]["user_prompt"])

        # A selection that names another work is not used for this one, and is not even read.
        client = RecordingClient('{"kind":"append_paragraph","text":"不是这件。"}')
        cycle = self._cycle(client, None)
        service = _FakeSelectedService({"ok": True, "artifact_id": "artifact:%s" % ("b" * 32),
                                        "version_id": SELECTED_VERSION_ID, "excerpt": V1})
        cycle._earlier_project_service = service
        cycle._round_revisit_selection = dict(selection, artifact_id="artifact:%s" % ("b" * 32))
        cycle._next_content(_point(), observed_at="2026-12-12T09:00:00+08:00")
        self.assertEqual(service.selected_calls, [])
        self.assertNotIn("selected_version", json.loads(client.requests[0]["user_prompt"]))

        # Unwired workspace: the choice cannot be honoured, so nothing is read and nothing is sent.
        client = RecordingClient('{"kind":"append_paragraph","text":"没有工作区也照写。"}')
        cycle = self._cycle(client, None, workspace_id=None)
        service = _FakeSelectedService({"ok": True, "artifact_id": WORK_ID,
                                        "version_id": SELECTED_VERSION_ID, "excerpt": V1})
        cycle._earlier_project_service = service
        cycle._round_revisit_selection = dict(selection)
        cycle._next_content(_point(), observed_at="2026-12-12T09:00:00+08:00")
        self.assertEqual(service.selected_calls, [])
        self.assertNotIn("selected_version", json.loads(client.requests[0]["user_prompt"]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
