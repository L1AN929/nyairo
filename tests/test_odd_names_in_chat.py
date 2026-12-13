#!/usr/bin/env python3
"""v0.4 Ch.53 §一/§五: naming the shared prop through ordinary chat.

The formal game action already accepts ``nickname``.  These tests cover the chat
bridge: a completed user message and the subject's actually emitted reply are the
only sources.  Silence, ordinary small talk, questions, quotes of the other
person's words and guesses never answer for anyone; the game keeps waiting.
"""

from __future__ import annotations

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
from components.life.scripts import v09_chat_turn_extractor as extractor  # noqa: E402
from components.phone import v04_elastic_play_view as ep_view  # noqa: E402
from components.world.scripts import v08_universal_matter as matter  # noqa: E402

T0 = "2026-12-10T10:00:00+08:00"
CUP_ID = "odd_names_chat_cup"
CUP_LABEL = "有缺口的青瓷杯"


class OddNamesInChatTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="v04-odd-names-chat-"))
        self.day_root = self.tmp / "day"
        (self.day_root / "phone").mkdir(parents=True)
        matter.compose_open_act(
            self.day_root,
            {
                "intent_cn": f"把{CUP_LABEL}放到dining_table",
                "steps": [
                    {
                        "op": "INTRODUCE_ITEM",
                        "object_id": CUP_ID,
                        "label_cn": CUP_LABEL,
                        "item_kind": "vessel",
                        "target_parent_id": "dining_table",
                    }
                ],
            },
            now_iso=T0,
        )

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    # -- official entry points -----------------------------------------------------
    def _start(self, *, now_iso: str = T0, actor_side: str = "partner") -> None:
        code, body = ep_view.mutate_v04_elastic_play_view(
            self.day_root,
            {
                "action": "play_temporary_game",
                "game_op": "start",
                "game_kind": "odd_naming",
                "real_prop_object_id": CUP_ID,
                "rule_summary": "轮流给眼前这只杯子取外号",
            },
            actor_side=actor_side,
            now_iso=now_iso,
        )
        self.assertEqual(code, 200, body)
        self.assertTrue(body["data"]["temporary_game"]["active"])

    def _chat(
        self,
        user_text: str,
        assistant_text: str = "",
        *,
        turn_id: str,
        now_iso: str,
        message_id: str | None = None,
    ) -> dict:
        return extractor.run_post_turn_extraction(
            self.day_root,
            user_text,
            assistant_text,
            turn_id=turn_id,
            message_id=message_id or turn_id,
            conversation_id="conv-odd-names",
            source_ref="test:odd-names-chat",
            now_iso=now_iso,
        )

    def _subject_tool_turn(self, nickname: str, *, now_iso: str) -> dict:
        code, body = ep_view.mutate_v04_elastic_play_view(
            self.day_root,
            {
                "action": "play_temporary_game",
                "game_op": "play_turn",
                "nickname": nickname,
            },
            actor_side="subject",
            now_iso=now_iso,
        )
        self.assertEqual(code, 200, body)
        return body["data"]

    def _game(self, *, subject: bool = False, now_iso: str | None = "2026-12-10T10:09:00+08:00") -> dict:
        code, body = ep_view.read_v04_elastic_play_view(
            self.day_root, has_subject_capability=subject, now_iso=now_iso
        )
        self.assertEqual(code, 200)
        return body["data"]["temporary_game"]

    def _world_object(self) -> dict:
        view = matter.read_matter_space_view(self.day_root, actor_side="partner")
        for row in view.get("objects") or []:
            if row.get("object_id") == CUP_ID:
                return row
        self.fail("the real cup should still exist")

    # -- 1. both people name the real prop in their own ordinary messages ----------
    def test_chat_names_submit_in_turn_and_never_add_a_third(self) -> None:
        self._start()

        # The partner (user) plainly names it in a real chat message.
        first = self._chat(
            "这杯子我给它取名叫缺口月亮。",
            "好，这个暂时的名字我记住了。",
            turn_id="t1",
            now_iso="2026-12-10T10:01:00+08:00",
        )
        self.assertEqual(first["llm_calls"], 0)
        game = self._game()
        self.assertEqual(game["nicknames"], ["缺口月亮"])
        self.assertEqual(game["next_actor"], "subject")
        self.assertEqual(game["turns"][-1]["actor"], "partner")
        self.assertEqual(game["turns"][-1]["nickname"], "缺口月亮")

        # The subject's own emitted reply is the second real message.
        second = self._chat(
            "该你啦。",
            "那我叫它「白胖船长」吧。",
            turn_id="t2",
            now_iso="2026-12-10T10:02:00+08:00",
        )
        self.assertEqual(second["llm_calls"], 0)
        game = self._game(subject=True)
        self.assertEqual(game["nicknames"], ["缺口月亮", "白胖船长"])
        self.assertIs(game["round_complete"], True)
        self.assertEqual(game["next_actor"], "")
        self.assertEqual([row["actor"] for row in game["turns"]], ["partner", "subject"])
        self.assertEqual(
            [row["nickname"] for row in game["turns"]], ["缺口月亮", "白胖船长"]
        )

        # A third naming line cannot become a third name.
        self._chat(
            "我再叫它多余的第三个名字。",
            "这一局已经满两个名字了。",
            turn_id="t3",
            now_iso="2026-12-10T10:03:00+08:00",
        )
        game = self._game()
        self.assertEqual(game["nicknames"], ["缺口月亮", "白胖船长"])
        self.assertEqual(len(game["turns"]), 2)

        # Stop returns to normal chat; the real object was never renamed.
        self._chat(
            "不玩了，回到正常聊天。",
            "好，杯子还是那只杯子。",
            turn_id="t4",
            now_iso="2026-12-10T10:04:00+08:00",
        )
        self.assertIs(self._game()["active"], False)
        normal = self._chat(
            "今天天气不错。", "嗯，窗边有点晒。",
            turn_id="t5", now_iso="2026-12-10T10:05:00+08:00",
        )
        self.assertEqual(normal["llm_calls"], 0)
        self.assertEqual(self._game()["nicknames"], ["缺口月亮", "白胖船长"])
        row = self._world_object()
        self.assertEqual(row["label_cn"], CUP_LABEL)
        self.assertEqual(row["parent_id"], "dining_table")

    # -- 2. silence / small talk / quotes / questions / guesses keep waiting -------
    def test_silence_quotes_questions_and_guesses_do_not_answer(self) -> None:
        self._start()
        for turn_id, user_text, assistant_text in (
            ("s1", "这杯子花纹挺有意思。", "是啊，边上有个缺口。"),
            ("s2", "你刚才说它叫白胖船长吧？", "我还没说呢。"),
            ("s3", "你会叫它小星星吗？", "我还没想好。"),
            ("s4", "它是不是该有个名字了？", "嗯，我在想。"),
            ("s5", "白胖船长这个名字不错。", "那是你刚才随口说的。"),
        ):
            self._chat(
                user_text,
                assistant_text,
                turn_id=turn_id,
                now_iso=f"2026-12-10T10:0{turn_id[-1]}:00+08:00",
            )
        game = self._game()
        self.assertEqual(game["nicknames"], [])
        self.assertEqual(game["turns"], [])
        self.assertEqual(game["next_actor"], "")

        # A plain short answer with the prop as topic is enough.
        self._chat(
            "那就叫「缺口月亮」吧。",
            "好呀。",
            turn_id="s6",
            now_iso="2026-12-10T10:06:00+08:00",
        )
        game = self._game()
        self.assertEqual(game["nicknames"], ["缺口月亮"])
        self.assertEqual(game["next_actor"], "subject")

        # It is the subject's turn: the partner cannot take it by typing a name,
        # and the subject's non-answer is left waiting, not filled in.
        self._chat(
            "那我叫它胖头鱼。",
            "别急，我再想想。",
            turn_id="s7",
            now_iso="2026-12-10T10:07:00+08:00",
        )
        game = self._game()
        self.assertEqual(game["nicknames"], ["缺口月亮"])
        self.assertEqual(game["next_actor"], "subject")

        # The subject finally names it in its own emitted reply.
        self._chat(
            "慢慢想。",
            "好，那就叫它「白胖船长」吧。",
            turn_id="s8",
            now_iso="2026-12-10T10:08:00+08:00",
        )
        game = self._game()
        self.assertEqual(game["nicknames"], ["缺口月亮", "白胖船长"])
        self.assertIs(game["round_complete"], True)
        self.assertEqual(len(game["turns"]), 2)

    # -- 3. replay and repeated naming stay bounded --------------------------------
    def test_duplicate_replay_and_repeated_name_do_not_add_turns(self) -> None:
        self._start()
        first = self._chat(
            "我给它取名叫缺口月亮。",
            "好。",
            turn_id="d1",
            now_iso="2026-12-10T10:01:00+08:00",
        )
        self.assertEqual(first["status"], "applied")

        replay = self._chat(
            "我给它取名叫缺口月亮。",
            "好。",
            turn_id="d1",
            now_iso="2026-12-10T10:01:00+08:00",
        )
        self.assertEqual(replay["status"], "duplicate")
        # Same words delivered again under a different message id add nothing.
        self._chat(
            "我给它取名叫缺口月亮。",
            "好。",
            turn_id="d1b",
            message_id="d1b",
            now_iso="2026-12-10T10:02:00+08:00",
        )
        game = self._game()
        self.assertEqual(game["nicknames"], ["缺口月亮"])
        self.assertEqual(len(game["turns"]), 1)

        self._chat(
            "该你了。",
            "那我叫它「白胖船长」。",
            turn_id="d2",
            now_iso="2026-12-10T10:03:00+08:00",
        )
        replay2 = self._chat(
            "该你了。",
            "那我叫它「白胖船长」。",
            turn_id="d2",
            now_iso="2026-12-10T10:03:00+08:00",
        )
        self.assertEqual(replay2["status"], "duplicate")
        self._chat(
            "再说一次，就叫它白胖船长。",
            "这局已经有两个名字了。",
            turn_id="d3",
            now_iso="2026-12-10T10:04:00+08:00",
        )
        game = self._game()
        self.assertEqual(game["nicknames"], ["缺口月亮", "白胖船长"])
        self.assertEqual(len(game["turns"]), 2)

    # -- 4. a lawful subject tool action and chat share the same single round ------
    def test_subject_tool_action_and_chat_share_one_round(self) -> None:
        self._start()
        self._chat(
            "我给它取名叫缺口月亮。",
            "好。",
            turn_id="x1",
            now_iso="2026-12-10T10:01:00+08:00",
        )
        # The subject submits her own turn through the official game action.
        self._subject_tool_turn("白胖船长", now_iso="2026-12-10T10:02:00+08:00")
        game = self._game()
        self.assertEqual(game["nicknames"], ["缺口月亮", "白胖船长"])
        self.assertIs(game["round_complete"], True)

        # Chat that repeats the same name afterwards adds no third turn.
        self._chat(
            "那就叫它白胖船长吧。",
            "嗯，就是它。",
            turn_id="x2",
            now_iso="2026-12-10T10:03:00+08:00",
        )
        game = self._game()
        self.assertEqual(game["nicknames"], ["缺口月亮", "白胖船长"])
        self.assertEqual(len(game["turns"]), 2)

    def test_subject_tool_action_can_go_first_then_chat_answers(self) -> None:
        self._start()
        # With no expected speaker yet, the subject may open the round herself.
        self._subject_tool_turn("白胖船长", now_iso="2026-12-10T10:01:00+08:00")
        self.assertEqual(self._game()["next_actor"], "partner")

        self._chat(
            "轮到我啦，那我叫它「缺口月亮」。",
            "好，一人一个。",
            turn_id="y1",
            now_iso="2026-12-10T10:02:00+08:00",
        )
        game = self._game(subject=True)
        self.assertEqual(game["nicknames"], ["白胖船长", "缺口月亮"])
        self.assertIs(game["round_complete"], True)
        self.assertEqual([row["actor"] for row in game["turns"]], ["subject", "partner"])

    # -- 5. stop and timeout restore ordinary chat without inventing a name --------
    def test_stop_and_expiry_restore_normal_chat(self) -> None:
        self._start()
        self._chat(
            "我给它取名叫缺口月亮。",
            "好。",
            turn_id="z1",
            now_iso="2026-12-10T10:01:00+08:00",
        )
        self._chat(
            "不玩了。",
            "好，回到平常聊天。",
            turn_id="z2",
            now_iso="2026-12-10T10:02:00+08:00",
        )
        self.assertIs(self._game()["active"], False)
        # A naming-looking line after the game stopped never touches the old round.
        self._chat(
            "我叫它第三个名字。",
            "我们刚才已经收起来了。",
            turn_id="z3",
            now_iso="2026-12-10T10:03:00+08:00",
        )
        game = self._game()
        self.assertEqual(game["nicknames"], ["缺口月亮"])
        self.assertEqual(len(game["turns"]), 1)

        # A fresh game that naturally times out also never gets an invented answer.
        self._start(now_iso="2026-12-10T10:10:00+08:00")
        self._chat(
            "我给它取名叫白胖船长。",
            "好。",
            turn_id="z4",
            now_iso="2026-12-10T10:11:00+08:00",
        )
        self.assertEqual(self._game()["nicknames"], ["白胖船长"])
        expired = self._chat(
            "那我叫它缺口月亮。",
            "这局已经过去太久了。",
            turn_id="z5",
            now_iso="2026-12-10T10:30:00+08:00",
        )
        self.assertEqual(expired["llm_calls"], 0)
        game = self._game(now_iso="2026-12-10T10:30:00+08:00")
        self.assertIs(game["active"], False)
        self.assertEqual(game["nicknames"], ["白胖船长"])
        self.assertEqual(len(game["turns"]), 1)
        # Ordinary chat still settles normally afterwards.
        normal = self._chat(
            "那我们聊点别的。", "好啊。",
            turn_id="z6", now_iso="2026-12-10T10:31:00+08:00",
        )
        self.assertEqual(normal["llm_calls"], 0)
        row = self._world_object()
        self.assertEqual(row["label_cn"], CUP_LABEL)
        self.assertEqual(row["parent_id"], "dining_table")

    # -- 6. the detector is conservative, not a hardcoded word list ----------------
    def test_detector_reads_two_different_spoken_names(self) -> None:
        self.assertEqual(
            extractor.detect_odd_naming_nickname(
                "我给它取名叫缺口月亮。", prop_label=CUP_LABEL, existing_nicknames=[]
            ),
            "缺口月亮",
        )
        self.assertEqual(
            extractor.detect_odd_naming_nickname(
                "那我叫它「海边的小灯塔」吧。",
                prop_label=CUP_LABEL,
                existing_nicknames=("缺口月亮",),
            ),
            "海边的小灯塔",
        )
        # Not a naming statement.
        for text in (
            "它看起来像个白胖船长。",
            "你刚才说它叫白胖船长吧？",
            "你会叫它小星星吗？",
            "如果叫它月亮会怎样？",
            "白胖船长这个名字不错。",
        ):
            self.assertEqual(
                extractor.detect_odd_naming_nickname(text, prop_label=CUP_LABEL),
                "",
                text,
            )
        # A different object is not the shared prop.
        self.assertEqual(
            extractor.detect_odd_naming_nickname("我给猫取名叫缺口月亮。", prop_label=CUP_LABEL),
            "",
        )
        # Repeating an already taken name is not a new name.
        self.assertEqual(
            extractor.detect_odd_naming_nickname(
                "我叫它缺口月亮。", prop_label=CUP_LABEL, existing_nicknames=("缺口月亮",)
            ),
            "",
        )
        # The captured words come from the message, never from a fixed template.
        self.assertEqual(
            extractor.detect_odd_naming_nickname(
                "我给它起名叫做蓝色小怪兽。", prop_label=CUP_LABEL
            ),
            "蓝色小怪兽",
        )


if __name__ == "__main__":
    unittest.main()
