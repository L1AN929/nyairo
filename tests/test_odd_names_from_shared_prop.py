#!/usr/bin/env python3
"""v0.4 Ch.53 §一/§五: odd names for a really visible shared prop.

The game is the existing ``play_temporary_game``.  These tests only cover what
was missing: the prop's source must be a real object both people can see right
now, the two names must be submitted by the two people in turn, and a saved
keepsake keeps only what really happened.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for _p in (str(ROOT), str(ROOT / "components" / "life" / "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from components.life.scripts import v04_elastic_play_learning as ep_engine  # noqa: E402
from components.phone import v04_elastic_play_view as ep_view  # noqa: E402
from components.world.scripts import v08_universal_matter as matter  # noqa: E402

T0 = "2026-12-10T10:00:00+08:00"
CUP_ID = "odd_names_cup"
CUP_LABEL = "有缺口的青瓷杯"


def _snap(root: Path) -> dict[str, tuple[int, int, str]]:
    out: dict[str, tuple[int, int, str]] = {}
    for path in sorted(root.rglob("*")):
        rel = str(path.relative_to(root)).replace("\\", "/")
        stat = path.lstat()
        if path.is_file() and not path.is_symlink():
            out[rel] = (
                int(stat.st_size),
                int(stat.st_mtime_ns),
                hashlib.sha256(path.read_bytes()).hexdigest(),
            )
        else:
            out[rel] = (0, int(stat.st_mtime_ns), "dir")
    return out


class OddNamesFromSharedPropTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="v04-odd-names-"))
        self.day_root = self.tmp / "day"
        (self.day_root / "phone").mkdir(parents=True)

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    # -- official world entry points ------------------------------------------------
    def _introduce(
        self,
        *,
        object_id: str = CUP_ID,
        label: str = CUP_LABEL,
        target: str = "dining_table",
        visibility: str | None = None,
    ) -> None:
        step: dict[str, object] = {
            "op": "INTRODUCE_ITEM",
            "object_id": object_id,
            "label_cn": label,
            "item_kind": "vessel",
            "target_parent_id": target,
        }
        if visibility is not None:
            step["visibility"] = visibility
        matter.compose_open_act(
            self.day_root,
            {"intent_cn": f"把{label}放到{target}", "steps": [step]},
            now_iso=T0,
        )

    def _move(self, object_id: str, target: str, *, now_iso: str) -> None:
        matter.compose_open_act(
            self.day_root,
            {
                "intent_cn": "把杯子挪到厨房台面",
                "steps": [
                    {
                        "op": "MOVE_OBJECT",
                        "object_id": object_id,
                        "target_parent_id": target,
                    }
                ],
            },
            now_iso=now_iso,
        )

    def _mutate(self, payload: dict, *, actor_side: str, now_iso: str | None = None):
        return ep_view.mutate_v04_elastic_play_view(
            self.day_root, payload, actor_side=actor_side, now_iso=now_iso
        )

    def _read(self, *, subject: bool = False, now_iso: str = "2026-12-10T10:05:00+08:00"):
        code, body = ep_view.read_v04_elastic_play_view(
            self.day_root, has_subject_capability=subject, now_iso=now_iso
        )
        self.assertEqual(code, 200)
        return body["data"]

    def _world_object(self, object_id: str = CUP_ID) -> dict:
        view = matter.read_matter_space_view(self.day_root, actor_side="partner")
        for row in view.get("objects") or []:
            if row.get("object_id") == object_id:
                return row
        self.fail(f"{object_id} should still exist in the real space")

    # -- 1. real visible prop, real alternating turns -------------------------------
    def test_real_visible_prop_two_names_take_turns_and_keep_only_played(self) -> None:
        self._introduce()
        code, body = self._mutate(
            {
                "action": "play_temporary_game",
                "game_op": "start",
                "game_kind": "odd_naming",
                "real_prop_object_id": CUP_ID,
                "rule_summary": "轮流给眼前这只杯子取外号",
            },
            actor_side="partner",
            now_iso=T0,
        )
        self.assertEqual(code, 200, body)
        tg = body["data"]["temporary_game"]
        self.assertTrue(tg["active"])
        self.assertEqual(tg["prop_source"], "real_visible")
        self.assertEqual(tg["prop_label"], CUP_LABEL)
        self.assertEqual(tg["real_prop_object_id"], CUP_ID)
        self.assertEqual(tg["next_actor"], "")
        self.assertEqual(body["data"]["llm_calls"], 0)
        detail = tg["prop_source_detail"]
        self.assertIs(detail["is_real_prop"], True)
        self.assertIs(detail["currently_visible"], True)
        self.assertIs(detail["not_renamed"], True)
        self.assertEqual(detail["label_cn"], CUP_LABEL)

        # Partner really gives the first name through the ordinary game action.
        code, body = self._mutate(
            {
                "action": "play_temporary_game",
                "game_op": "play_turn",
                "nickname": "白胖船长",
            },
            actor_side="partner",
            now_iso="2026-12-10T10:01:00+08:00",
        )
        self.assertEqual(code, 200, body)
        tg = body["data"]["temporary_game"]
        self.assertEqual(tg["nicknames"], ["白胖船长"])
        self.assertEqual(tg["next_actor"], "subject")
        self.assertEqual(tg["turns"][-1]["actor"], "partner")
        self.assertEqual(tg["turns"][-1]["nickname"], "白胖船长")

        # Re-reading after a short pause waits for the subject; nobody answers
        # for them.  Both existing entry points see the same waiting state.
        for subject_view in (False, True):
            data = self._read(subject=subject_view)
            self.assertEqual(data["temporary_game"]["active"], True)
            self.assertEqual(data["temporary_game"]["next_actor"], "subject")
            self.assertEqual(data["temporary_game"]["nicknames"], ["白胖船长"])
            self.assertEqual(data["llm_calls"], 0)

        # The partner cannot submit the subject's turn.
        code, resp = self._mutate(
            {
                "action": "play_temporary_game",
                "game_op": "play_turn",
                "nickname": "偷跑的名字",
            },
            actor_side="partner",
            now_iso="2026-12-10T10:02:00+08:00",
        )
        self.assertEqual(code, 409)
        self.assertEqual(resp["reason_code"], "NOT_YOUR_TURN")

        # A repeated name is not a second name.
        code, resp = self._mutate(
            {
                "action": "play_temporary_game",
                "game_op": "play_turn",
                "nickname": "白胖船长",
            },
            actor_side="subject",
            now_iso="2026-12-10T10:03:00+08:00",
        )
        self.assertEqual(code, 409)
        self.assertEqual(resp["reason_code"], "NICKNAME_MUST_DIFFER")

        # The subject gives a genuinely different second name.
        code, body = self._mutate(
            {
                "action": "play_temporary_game",
                "game_op": "play_turn",
                "nickname": "缺口的月亮",
            },
            actor_side="subject",
            now_iso="2026-12-10T10:04:00+08:00",
        )
        self.assertEqual(code, 200, body)
        tg = body["data"]["temporary_game"]
        self.assertEqual(tg["nicknames"], ["白胖船长", "缺口的月亮"])
        self.assertIs(tg["round_complete"], True)
        self.assertEqual(tg["next_actor"], "")
        self.assertEqual(tg["turns"][-1]["actor"], "subject")

        # One round is two names; stop or save instead of a third.
        code, resp = self._mutate(
            {
                "action": "play_temporary_game",
                "game_op": "play_turn",
                "nickname": "多余的名字",
            },
            actor_side="partner",
            now_iso="2026-12-10T10:05:00+08:00",
        )
        self.assertEqual(code, 409)
        self.assertEqual(resp["reason_code"], "ROUND_COMPLETE")

        # Saving keeps only the two really submitted names and their source.
        code, body = self._mutate(
            {
                "action": "play_temporary_game",
                "game_op": "save_keepsake",
                "keepsake_title": "青瓷杯的两个外号",
            },
            actor_side="partner",
            now_iso="2026-12-10T10:06:00+08:00",
        )
        self.assertEqual(code, 200, body)
        keepsake = body["data"]["temporary_game"]["keepsakes"][0]
        self.assertEqual(keepsake["nicknames"], ["白胖船长", "缺口的月亮"])
        self.assertEqual(keepsake["turn_count"], 2)
        self.assertEqual(keepsake["prop_source"], "real_visible")
        self.assertEqual(keepsake["real_prop"]["label_cn"], CUP_LABEL)
        self.assertIs(keepsake["real_prop"]["is_real_prop"], True)
        self.assertIs(keepsake["real_prop"]["currently_visible"], True)
        self.assertIs(keepsake["is_historical_game_record"], True)

        code, body = self._mutate(
            {"action": "play_temporary_game", "game_op": "stop"},
            actor_side="subject",
            now_iso="2026-12-10T10:07:00+08:00",
        )
        self.assertEqual(code, 200, body)
        self.assertIs(body["data"]["temporary_game"]["active"], False)

        # The real object was never renamed, moved, re-used or re-permissioned.
        row = self._world_object()
        self.assertEqual(row["label_cn"], CUP_LABEL)
        self.assertEqual(row["parent_id"], "dining_table")

        # Whole projection stays zero-write.
        before = _snap(self.tmp)
        self._read(subject=True)
        self._read(subject=False)
        ep_engine.project_v04_elastic_play(self.day_root, has_subject_capability=False)
        self.assertEqual(before, _snap(self.tmp))

    # -- 2. only a really shared object may claim to be real ------------------------
    def test_missing_or_private_prop_cannot_start_as_real(self) -> None:
        code, resp = self._mutate(
            {
                "action": "play_temporary_game",
                "game_op": "start",
                "game_kind": "odd_naming",
                "real_prop_object_id": "no_such_cup",
            },
            actor_side="partner",
            now_iso=T0,
        )
        self.assertEqual(code, 409)
        self.assertEqual(resp["reason_code"], "PROP_NOT_VISIBLE")

        self._introduce(object_id="private_cup", label="只属于她的杯子", visibility="private")
        for actor in ("partner", "subject"):
            code, resp = self._mutate(
                {
                    "action": "play_temporary_game",
                    "game_op": "start",
                    "game_kind": "odd_naming",
                    "real_prop_object_id": "private_cup",
                },
                actor_side=actor,
                now_iso=T0,
            )
            self.assertEqual(code, 409, actor)
            self.assertEqual(resp["reason_code"], "PROP_NOT_VISIBLE")

        # An arbitrary label alone stays explicitly fictional -- it never
        # pretends to be the object on the desk.
        code, body = self._mutate(
            {
                "action": "play_temporary_game",
                "game_op": "start",
                "game_kind": "odd_naming",
                "prop_label": "桌上的金杯",
            },
            actor_side="partner",
            now_iso=T0,
        )
        self.assertEqual(code, 200, body)
        tg = body["data"]["temporary_game"]
        self.assertEqual(tg["prop_source"], "explicit_fiction")
        self.assertIs(tg["prop_source_detail"]["is_real_prop"], False)
        self.assertEqual(tg["real_prop_object_id"], "")

    # -- 3. moved prop is not surfaced at its new place ----------------------------
    def test_moved_prop_is_reported_as_not_currently_visible(self) -> None:
        self._introduce()
        code, _ = self._mutate(
            {
                "action": "play_temporary_game",
                "game_op": "start",
                "game_kind": "odd_naming",
                "real_prop_object_id": CUP_ID,
            },
            actor_side="partner",
            now_iso=T0,
        )
        self.assertEqual(code, 200)
        self._mutate(
            {
                "action": "play_temporary_game",
                "game_op": "play_turn",
                "nickname": "白胖船长",
            },
            actor_side="partner",
            now_iso="2026-12-10T10:01:00+08:00",
        )

        # The real object is officially moved to another place.
        self._move(CUP_ID, "kitchen_counter", now_iso="2026-12-10T10:02:00+08:00")

        data = self._read(subject=False)
        detail = data["temporary_game"]["prop_source_detail"]
        self.assertIs(detail["currently_visible"], False)
        self.assertIs(detail["moved_since_start"], True)
        self.assertEqual(detail["label_cn"], CUP_LABEL)
        self.assertNotIn("zone_id", detail)
        self.assertTrue(detail["note_cn"])
        self.assertNotIn("kitchen_counter", json.dumps(detail, ensure_ascii=False))
        # Only the one real submitted name remains; the reading does not answer.
        self.assertEqual(data["temporary_game"]["nicknames"], ["白胖船长"])
        self.assertEqual(data["temporary_game"]["next_actor"], "subject")

        # A kept record stays a historical game, not a claim about where it is now.
        code, body = self._mutate(
            {
                "action": "play_temporary_game",
                "game_op": "save_keepsake",
                "keepsake_title": "缺口的月亮那局",
            },
            actor_side="subject",
            now_iso="2026-12-10T10:03:00+08:00",
        )
        self.assertEqual(code, 200, body)
        kept = body["data"]["temporary_game"]["keepsakes"][0]
        self.assertIs(kept["real_prop"]["currently_visible"], False)
        self.assertIs(kept["is_historical_game_record"], True)
        self.assertNotIn("zone_id", kept["real_prop"])
        self.assertNotIn("kitchen_counter", json.dumps(kept, ensure_ascii=False))

        # The move did not rename the object.
        row = self._world_object()
        self.assertEqual(row["label_cn"], CUP_LABEL)

    # -- 4. an interruption never answers for the waiting person -------------------
    def test_short_pause_keeps_waiting_and_expiry_does_not_answer(self) -> None:
        self._introduce()
        self._mutate(
            {
                "action": "play_temporary_game",
                "game_op": "start",
                "game_kind": "odd_naming",
                "real_prop_object_id": CUP_ID,
            },
            actor_side="partner",
            now_iso=T0,
        )
        self._mutate(
            {
                "action": "play_temporary_game",
                "game_op": "play_turn",
                "nickname": "白胖船长",
            },
            actor_side="partner",
            now_iso="2026-12-10T10:01:00+08:00",
        )
        # Five minutes later the session is still open and still waits for her.
        data = self._read(subject=True)
        self.assertIs(data["temporary_game"]["active"], True)
        self.assertEqual(data["temporary_game"]["next_actor"], "subject")
        self.assertEqual(data["temporary_game"]["nicknames"], ["白胖船长"])

        # A long gap expires the temporary rule set; it does not invent a turn.
        tick = ep_engine.tick_v04_elastic_play_maintenance(
            self.day_root, now_iso="2026-12-10T10:20:00+08:00"
        )
        self.assertEqual(tick["status"], "advanced")
        self.assertIn("expire_game", tick["steps"])
        self.assertEqual(tick["llm_calls"], 0)
        data = self._read(subject=True, now_iso="2026-12-10T10:20:00+08:00")
        self.assertIs(data["temporary_game"]["active"], False)
        self.assertEqual(data["temporary_game"]["next_actor"], "")
        self.assertEqual(data["temporary_game"]["nicknames"], ["白胖船长"])
        self.assertEqual(len(data["temporary_game"]["turns"]), 1)


if __name__ == "__main__":
    unittest.main()
