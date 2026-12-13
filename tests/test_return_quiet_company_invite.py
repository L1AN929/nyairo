#!/usr/bin/env python3
"""回家后的普通安静邀请：提议 ≠ 接受，只有真实的家中接受才算重新同处。

接续 0.2《千代的生活设计》安静陪伴与 0.3 第 27 篇同一生活片段：

* 出门前就在书桌边安静并行，旧 ``quiet_parallel`` 会话不需要退出；
* 角色真实出门、到店、再真实回家（走 v0.4 journey owner 命令）；
* 回家后可以由任一方重新提出「坐过来一起安静待会儿」；
* 另一方必须用现有的 ``respond_copresence accept`` 真正接受，普通共处视图才认出
  新的同处确认，且 **会话开始时间不重写**（不要求先退出）；
* 只有提议、没答复、被拒绝都不能在回家时伪造确认；
* 旅途中线上接受是真实的线上同意，但到家不会自动填成家中同意，线上联系保留；
* 接受事实由 owner 在 ``respond_copresence accept`` 的 now 写入，客户端自报的
  ``accepted_at`` 等字段会被拒绝；已有角色/伴侣角色检查保持不变。

Run (WSL)::

    PYTHONDONTWRITEBYTECODE=1 /root/nya-venv/bin/python -B -m unittest \\
        tests.test_return_quiet_company_invite -v
"""

from __future__ import annotations

import hashlib
import os
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
for _entry in (
    ROOT,
    ROOT / "components",
    ROOT / "components" / "world" / "scripts",
    ROOT / "components" / "life" / "scripts",
    ROOT / "components" / "phone",
):
    if str(_entry) not in sys.path:
        sys.path.insert(0, str(_entry))

from components.life.scripts import v03_copresence_unifier as unifier  # noqa: E402
from components.phone import stance_containment_view as phone_sc  # noqa: E402
from components.world.scripts import v04_neighborhood_living as owner  # noqa: E402

T_SIT = "2026-12-09T09:00:00+08:00"
T_STORE = "2026-12-09T10:30:00+08:00"
T_RETURN_DEPART = "2026-12-09T10:31:00+08:00"
T_HOME = "2026-12-09T11:30:00+08:00"
T_PROPOSE = "2026-12-09T11:45:00+08:00"
T_ACCEPT = "2026-12-09T11:47:00+08:00"
T_READ = "2026-12-09T11:48:00+08:00"
T_DECLINE = "2026-12-09T11:49:00+08:00"
T_NO_ANSWER = "2026-12-09T12:30:00+08:00"

BOOKSTORE_ID = "bookstore"
DECLARED_MINUTES = 300  # 09:00 + 300m = 14:00, all home reads stay inside the bracket

_POSIX_ONLY = unittest.skipIf(
    os.name == "nt", "v0.4 journey commands need POSIX file locks; run under WSL"
)


def _snapshot(root: Path) -> dict[str, tuple[int, str]]:
    snap: dict[str, tuple[int, str]] = {}
    if not root.exists():
        return snap
    for path in sorted(root.rglob("*")):
        rel = str(path.relative_to(root)).replace("\\", "/")
        if path.is_file() and not path.is_symlink():
            snap[rel] = (
                int(path.stat().st_size),
                hashlib.sha256(path.read_bytes()).hexdigest(),
            )
        else:
            snap[rel] = (0, "dir")
    return snap


class _Base(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="nya-return-invite-")
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / "day"
        self.root.mkdir(parents=True, exist_ok=True)

    # -- real participant operations --------------------------------------
    def sit_quietly(self, now_iso: str = T_SIT) -> dict[str, Any]:
        result = phone_sc.apply_stance_containment_action(
            self.root,
            {
                "action": "switch_copresence_mode",
                "mode": "quiet_parallel",
                "declared_minutes": DECLARED_MINUTES,
            },
            now=now_iso,
            subject_view=True,
        )
        self.assertEqual(
            result["shared_desk_table"]["copresence"]["mode"], "quiet_parallel"
        )
        return result

    def propose(
        self,
        now_iso: str,
        *,
        subject_view: bool = False,
        actor: str | None = None,
        target_mode: str = "quiet_parallel",
        declared_minutes: int = DECLARED_MINUTES,
    ) -> dict[str, Any]:
        """Partner (default) re-invites to quiet company; this is not an accept."""
        payload: dict[str, Any] = {
            "action": "propose_copresence",
            "target_mode": target_mode,
            "declared_minutes": declared_minutes,
        }
        if actor is not None:
            payload["actor"] = actor
        return phone_sc.apply_stance_containment_action(
            self.root, payload, now=now_iso, subject_view=subject_view
        )

    def respond(
        self,
        now_iso: str,
        decision: str,
        *,
        subject_view: bool = True,
        actor: str | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "action": "respond_copresence",
            "decision": decision,
        }
        if actor is not None:
            payload["actor"] = actor
        return phone_sc.apply_stance_containment_action(
            self.root, payload, now=now_iso, subject_view=subject_view
        )

    def journey(self, payload: dict[str, Any], now_iso: str) -> dict[str, Any]:
        status, result, _proj = owner.apply_v04_neighborhood_command(
            self.root, payload, actor_side="subject", now_iso=now_iso
        )
        self.assertEqual(status, "applied")
        return result

    def depart(self, target: str, now_iso: str) -> dict[str, Any]:
        result = self.journey(
            {"action": "start_journey", "target_place": target}, now_iso
        )
        self.assertEqual(result["state"], "in_transit")
        return result

    def arrive(self, now_iso: str) -> dict[str, Any]:
        result = self.journey(
            {"action": "advance_or_turnback_journey", "operation": "advance"},
            now_iso,
        )
        self.assertEqual(result["state"], "arrived")
        return result

    # -- read surfaces -----------------------------------------------------
    def user_view(self, now_iso: str) -> dict[str, Any]:
        return phone_sc.read_stance_containment(
            self.root, now=now_iso, subject_view=False
        )

    def copresence(self, now_iso: str) -> dict[str, Any]:
        return self.user_view(now_iso)["shared_desk_table"]["copresence"]

    def unified(self, now_iso: str) -> dict[str, Any]:
        return unifier.read_unified_copresence_readonly(self.root, now_iso=now_iso)

    def journey_state(self) -> dict[str, Any]:
        state, _exists = owner.load_state_readonly(self.root)
        return dict(state["journey"])

    def go_out_and_come_home(self) -> None:
        """Real trip: depart, arrive at bookstore, depart home, arrive home."""
        self.depart(BOOKSTORE_ID, T_SIT)
        self.arrive(T_STORE)
        self.depart("home", T_RETURN_DEPART)
        self.arrive(T_HOME)


# ===========================================================================
# 1. Home again: proposal alone / no answer / decline never confirm
# ===========================================================================


@_POSIX_ONLY
class ReturnHomeInviteTests(_Base):
    def setUp(self) -> None:
        super().setUp()
        self.sit_quietly(T_SIT)
        self.go_out_and_come_home()
        # The old bracket is deliberately *not* exited: the task is to recover
        # the same ordinary co-presence through a fresh invitation.
        cp = self.copresence(T_HOME)
        self.assertEqual(cp["mode"], "quiet_parallel")
        self.assertTrue(cp["active"])
        self.assertEqual(cp["started_at"], T_SIT)
        self.assertEqual(cp["copresence_locale"], "reunion_unconfirmed")
        self.assertFalse(cp["reunion_confirmed"])
        journey = self.journey_state()
        self.assertEqual(journey["current_place_id"], "home")
        self.assertIsNotNone(journey["arrived_at"])

    def test_01_proposal_alone_is_not_a_confirmation(self) -> None:
        result = self.propose(T_PROPOSE)
        self.assertEqual(
            result["shared_desk_table"]["copresence"]["pending_proposal"]["proposer"],
            "partner",
        )

        before = _snapshot(self.root)
        cp = self.copresence(T_READ)
        after = _snapshot(self.root)
        self.assertEqual(before, after, "共处读视图必须零写")

        self.assertIsNotNone(cp["pending_proposal"])
        self.assertEqual(cp["copresence_locale"], "reunion_unconfirmed")
        self.assertFalse(cp["physical_copresence"])
        self.assertFalse(cp["in_room"])
        self.assertFalse(cp["reunion_confirmed"])
        self.assertIsNone(cp["accepted_at"])
        self.assertIsNone(cp["accepted_locale"])
        self.assertIn("新的确认", cp["status_line"])

        unified = self.unified(T_READ)
        self.assertEqual(unified["copresence_locale"], "reunion_unconfirmed")
        self.assertFalse(unified["reunion_confirmed"])

    def test_02_no_answer_never_confirms(self) -> None:
        self.propose(T_PROPOSE)
        cp = self.copresence(T_NO_ANSWER)
        self.assertEqual(cp["copresence_locale"], "reunion_unconfirmed")
        self.assertFalse(cp["reunion_confirmed"])
        self.assertIsNone(cp["accepted_at"])

    def test_03_decline_never_confirms(self) -> None:
        self.propose(T_PROPOSE)
        result = self.respond(T_DECLINE, "decline", subject_view=True)
        cp = result["shared_desk_table"]["copresence"]
        self.assertIsNone(cp["pending_proposal"])
        self.assertEqual(cp["copresence_locale"], "reunion_unconfirmed")
        self.assertFalse(cp["reunion_confirmed"])
        self.assertIsNone(cp["accepted_at"])

        read_back = self.copresence(T_READ)
        self.assertEqual(read_back["copresence_locale"], "reunion_unconfirmed")
        self.assertFalse(read_back["reunion_confirmed"])

    def test_04_self_countersign_is_still_forbidden(self) -> None:
        self.propose(T_PROPOSE, subject_view=False)  # proposer: partner
        with self.assertRaises(phone_sc.StanceContainmentConflictError) as ctx:
            self.respond(T_ACCEPT, "accept", subject_view=False)  # partner self-accept
        self.assertEqual(ctx.exception.reason_code, "SELF_COUNTERSIGN_FORBIDDEN")
        cp = self.copresence(T_READ)
        self.assertEqual(cp["copresence_locale"], "reunion_unconfirmed")
        self.assertFalse(cp["reunion_confirmed"])
        self.assertIsNone(cp["accepted_at"])

    def test_05_client_cannot_self_report_an_acceptance(self) -> None:
        for payload in (
            {
                "action": "propose_copresence",
                "target_mode": "quiet_parallel",
                "accepted_at": T_ACCEPT,
            },
            {
                "action": "respond_copresence",
                "decision": "accept",
                "accepted_at": T_ACCEPT,
            },
        ):
            with self.assertRaises(phone_sc.StanceContainmentValidationError) as ctx:
                phone_sc.apply_stance_containment_action(
                    self.root, payload, now=T_ACCEPT, subject_view=True
                )
            self.assertIn("UNKNOWN_FIELD", ctx.exception.reason_code)


# ===========================================================================
# 2. Real home acceptance through the existing respond_copresence accept
# ===========================================================================


@_POSIX_ONLY
class HomeAcceptanceTests(_Base):
    def setUp(self) -> None:
        super().setUp()
        self.sit_quietly(T_SIT)
        self.go_out_and_come_home()
        self.old = self.copresence(T_HOME)
        self.assertEqual(self.old["copresence_locale"], "reunion_unconfirmed")
        self.assertFalse(self.old["reunion_confirmed"])

    def test_06_home_accept_reconfirms_without_rewriting_started_at(self) -> None:
        old_session_id = self.old["session_id"]
        old_started_at = self.old["started_at"]
        self.assertEqual(old_started_at, T_SIT)

        self.propose(T_PROPOSE, subject_view=False)  # partner invites
        accepted = self.respond(T_ACCEPT, "accept", subject_view=True)  # subject accepts
        cp_after_accept = accepted["shared_desk_table"]["copresence"]
        self.assertEqual(cp_after_accept["accepted_at"], T_ACCEPT)
        self.assertEqual(cp_after_accept["accepted_by"], "subject")
        self.assertEqual(cp_after_accept["accepted_locale"], "home_ground")

        before = _snapshot(self.root)
        cp = self.copresence(T_READ)
        after = _snapshot(self.root)
        self.assertEqual(before, after, "共处读视图必须零写")

        # Fresh same-place confirmation, old bracket kept alive, time not rewritten.
        self.assertTrue(cp["active"])
        self.assertEqual(cp["mode"], "quiet_parallel")
        self.assertEqual(cp["copresence_locale"], "at_shared_scene")
        self.assertTrue(cp["physical_copresence"])
        self.assertTrue(cp["in_room"])
        self.assertTrue(cp["reunion_confirmed"])
        self.assertIn("书桌前安静并行陪伴", cp["status_line"])
        self.assertEqual(cp["started_at"], old_started_at)
        self.assertEqual(cp["session_id"], old_session_id)
        self.assertEqual(cp["accepted_at"], T_ACCEPT)
        self.assertEqual(cp["accepted_locale"], "home_ground")
        self.assertIsNone(cp["pending_proposal"])

        unified = self.unified(T_READ)
        self.assertEqual(unified["copresence_locale"], "at_shared_scene")
        self.assertTrue(unified["reunion_confirmed"])
        self.assertTrue(unified["physical_copresence"])
        self.assertTrue(unified["in_room"])
        self.assertEqual(unified["reunion_confirmed_at"], T_ACCEPT)
        self.assertEqual(unified["reunion_confirmation"], "fresh_home_acceptance")
        self.assertEqual(
            unified["reunion_reason_code"], "REUNION_CONFIRMED_BY_FRESH_ACCEPT"
        )

    def test_07_reconfirmation_is_bound_to_the_current_bracket(self) -> None:
        self.propose(T_PROPOSE)
        self.respond(T_ACCEPT, "accept")
        self.assertTrue(self.copresence(T_READ)["reunion_confirmed"])

        # A real exit ends the bracket and clears the acceptance fact; a later
        # direct switch is a new bracket, not a hidden reuse of the old one.
        phone_sc.apply_stance_containment_action(
            self.root, {"action": "exit_copresence"}, now=T_READ, subject_view=True
        )
        exited = self.copresence(T_READ)
        self.assertEqual(exited["mode"], "off")
        self.assertIsNone(exited["accepted_at"])


# ===========================================================================
# 3. Online agreement during the trip is real, but never auto-home
# ===========================================================================


@_POSIX_ONLY
class RemoteAcceptanceTests(_Base):
    def setUp(self) -> None:
        super().setUp()
        self.sit_quietly(T_SIT)
        self.depart(BOOKSTORE_ID, T_SIT)
        self.arrive(T_STORE)
        # She is really at the bookstore now.
        self.assertEqual(self.journey_state()["current_place_id"], BOOKSTORE_ID)

    def test_08_online_accept_is_real_contact_but_not_home_desk(self) -> None:
        old_session_id = self.copresence(T_STORE)["session_id"]
        self.propose(T_STORE, subject_view=False)
        self.respond(T_STORE, "accept", subject_view=True)

        cp = self.copresence(T_STORE)
        self.assertTrue(cp["active"])
        self.assertEqual(cp["mode"], "quiet_parallel")
        self.assertEqual(cp["copresence_locale"], "remote_contact")
        self.assertFalse(cp["physical_copresence"])
        self.assertFalse(cp["in_room"])
        self.assertEqual(cp["session_id"], old_session_id)
        self.assertEqual(cp["started_at"], T_SIT)
        self.assertEqual(cp["accepted_at"], T_STORE)
        self.assertEqual(cp["accepted_locale"], "away")
        self.assertIn("不是同桌共处", cp["status_line"])

    def test_09_returning_home_does_not_turn_online_accept_into_home_desk(self) -> None:
        self.propose(T_STORE, subject_view=False)
        self.respond(T_STORE, "accept", subject_view=True)
        self.assertEqual(self.copresence(T_STORE)["accepted_locale"], "away")

        self.depart("home", T_RETURN_DEPART)
        self.arrive(T_HOME)
        self.assertEqual(self.journey_state()["current_place_id"], "home")

        cp = self.copresence(T_READ)
        self.assertTrue(cp["active"], "线上联系必须保留，不能被粗暴取消")
        self.assertEqual(cp["mode"], "quiet_parallel")
        self.assertEqual(cp["copresence_locale"], "reunion_unconfirmed")
        self.assertFalse(cp["physical_copresence"])
        self.assertFalse(cp["in_room"])
        self.assertFalse(cp["reunion_confirmed"])
        self.assertEqual(cp["accepted_at"], T_STORE)
        self.assertEqual(cp["accepted_locale"], "away")
        self.assertEqual(cp["started_at"], T_SIT)
        self.assertIn("新的确认", cp["status_line"])

        unified = self.unified(T_READ)
        self.assertTrue(unified["active"])
        self.assertEqual(unified["copresence_locale"], "reunion_unconfirmed")
        self.assertFalse(unified["reunion_confirmed"])

        # Only a fresh *home* acceptance after the return confirms the shared desk.
        self.propose(T_ACCEPT, subject_view=False)
        self.respond(T_ACCEPT, "accept", subject_view=True)
        after = self.copresence(T_READ)
        self.assertEqual(after["copresence_locale"], "at_shared_scene")
        self.assertTrue(after["reunion_confirmed"])
        self.assertEqual(after["accepted_locale"], "home_ground")
        self.assertEqual(after["started_at"], T_SIT)


if __name__ == "__main__":
    unittest.main(verbosity=2)
