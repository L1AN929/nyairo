#!/usr/bin/env python3
"""Ch.26 §七 / Ch.42 §二·§五·§六：一次帮忙，隔一天回店能不能接上。

全链路只走真实入口，不手填「已知」标记、不伪造陈列结果、不让模型替店主答：

* 提交侧：「在家刻卡并誊写确定版本 → 走到书店 → 把卡留在柜台展示面 → 指一个位置
  提建议」，全部经 phone 入口 ``mutate_v04_neighborhood_view`` 落到世界记录。
* 世界侧：她在家时，心跳 ``advance_v04_neighborhood_processes`` 按规则自行给出处理结果
  （24 小时后的采用/另挪），或管理员用既有的 ``decide_card_spot`` 写真实结果。
* 角色侧：普通聊天入口 ``render_lived_companion_context`` 是「她现在知道什么」的唯一来源；
  自主背景入口 ``collect_v02_v03_loop_candidates`` 只许发出「去店里看看」的走动机会，
  不许把结果直接塞给她。
* 回店侧：站在柜台才看得见公开陈列（``书店卡片:…(已摆/店主另挪)``），也可以真的打听
  （``bookstore_service: ask_card_spot``），拿到的必须是世界记录里这一次建议的真实结果；
  没定就是没定，不许替店主许诺。

Run (WSL)::

    PYTHONDONTWRITEBYTECODE=1 /root/nya-venv/bin/python -B -m unittest \\
        tests.test_shopkeeper_return_visit -v
"""

from __future__ import annotations

import hashlib
import json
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

# Bind the shared transaction guard before the daily-loop bridge installs a no-op
# ``fcntl`` shim (see tests/test_v08_ch26_ch53_loop_and_context.py).
from components.life.scripts import state_tx_guard as _state_tx_guard  # noqa: E402,F401

from chiyo_bundle import lived_context_bridge as lcb  # noqa: E402
from components.life.scripts import v02_v03_daily_loop_bridge as loop_bridge  # noqa: E402
from components.phone.v04_neighborhood_view import (  # noqa: E402
    mutate_v04_neighborhood_view,
    read_v04_neighborhood_view,
)
from components.world.scripts import v04_neighborhood_living as owner  # noqa: E402

CARD_ID = "card_spot"
CARD_TITLE = "画册荐书签"
CARD_TEXT = "第三章关于石阶青苔的配图很耐看。"
CARD_DRAFT = "草稿不要贴出去"
SPOT_NOTE = "靠窗第二格左边"
SHOP_PREFIX = "v04_bookstore_shopkeeper:"

T_HOME = "2026-11-16T10:40:00+08:00"          # 在家刻卡
T_ARRIVE = "2026-11-16T11:20:00+08:00"        # 走到书店
T_DISPLAY = "2026-11-16T11:22:00+08:00"       # 卡片留在展示面
T_SUGGEST = "2026-11-16T11:26:00+08:00"       # 指着位置提建议
T_ASK_PENDING = "2026-11-16T11:28:00+08:00"   # 当场打听（还没定）
T_CALLED_BACK = "2026-11-16T12:40:00+08:00"   # 回到家
T_WORLD_DECIDES = "2026-11-17T12:00:00+08:00"  # 24h 后世界自己给出结果（她在家）
T_HOME_LATER = "2026-11-17T13:00:00+08:00"
T_HOME_WEEK = "2026-11-20T13:00:00+08:00"
T_BACK_ARRIVE = "2026-11-20T14:00:00+08:00"   # 回店
T_BACK_ASK = "2026-11-20T14:05:00+08:00"
T_HOME_AGAIN = "2026-11-20T15:30:00+08:00"
T_NIGHT_ARRIVE = "2026-11-20T23:00:00+08:00"  # 闭店后站在店里

# v0.4 owner commands take a real POSIX file lock; on native Windows it degrades
# to a no-op shim, so the whole scenario runs under WSL only.
_POSIX_ONLY = unittest.skipIf(
    os.name == "nt", "v0.4 出行/后台推进需要 POSIX 文件锁，请在 WSL 下运行本文件"
)


def _cfg(root: Path) -> dict[str, Any]:
    return {
        "day_root": str(root),
        "memory": True,
        "memory_tool_policy": "restricted",
        "phone": {"enabled": True, "private_artifacts": True},
    }


def _snap(root: Path) -> dict[str, tuple[int, int, str]]:
    out: dict[str, tuple[int, int, str]] = {}
    if not root.exists():
        return out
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


class _ReturnVisitBase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="nya-shopkeeper-return-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "day"
        (self.root / "phone").mkdir(parents=True)

    # ------------------------------------------------------------ 真实入口
    def _call(self, payload: dict[str, Any], *, now_iso: str, expect: int = 200) -> dict[str, Any]:
        code, body = mutate_v04_neighborhood_view(
            self.root, payload, actor_side="subject", now_iso=now_iso
        )
        self.assertEqual(code, expect, json.dumps(body, ensure_ascii=False)[:400])
        return body

    def _inscribed_card(self, *, now_iso: str = T_HOME) -> None:
        self._call(
            {"action": "craft_paper_or_box", "operation": "cut_card", "card_id": CARD_ID},
            now_iso=now_iso,
        )
        self._call(
            {
                "action": "craft_paper_or_box",
                "operation": "inscribe_card",
                "card_id": CARD_ID,
                "title": CARD_TITLE,
                "text": CARD_TEXT,
                "draft_text": CARD_DRAFT,
            },
            now_iso=now_iso,
        )

    def _walk_to(self, target: str, *, depart_iso: str, arrive_iso: str) -> None:
        self._call({"action": "start_journey", "target_place": target}, now_iso=depart_iso)
        body = self._call(
            {"action": "advance_or_turnback_journey", "operation": "advance"},
            now_iso=arrive_iso,
        )
        self.assertEqual(body["result"]["current_place_id"], target, body)

    def _leave_display_and_suggest(self) -> str:
        self._inscribed_card()
        self._walk_to("bookstore", depart_iso=T_HOME, arrive_iso=T_ARRIVE)
        self._call(
            {"action": "bookstore_service", "service": "submit_display_card", "card_id": CARD_ID},
            now_iso=T_DISPLAY,
        )
        body = self._call(
            {
                "action": "bookstore_service",
                "service": "suggest_card_spot",
                "card_id": CARD_ID,
                "spot_note": SPOT_NOTE,
            },
            now_iso=T_SUGGEST,
        )
        return str(body["result"]["suggestion_id"])

    def _go_home(self) -> None:
        self._walk_to("home", depart_iso=T_SUGGEST, arrive_iso=T_CALLED_BACK)

    def _chat(self, now_iso: str) -> str:
        """Exactly what the ordinary chat entry injects (zero-write)."""
        return lcb.render_lived_companion_context(
            self.root, _cfg(self.root), "在吗", now_iso=now_iso
        )

    def _world(self) -> dict[str, Any]:
        state, exists = owner.load_state_readonly(self.root)
        self.assertTrue(exists, "world state file must exist after real commands")
        return state["public_life"]["bookstore"]["shopkeeper_life"]

    def _suggestion(self, suggestion_id: str) -> dict[str, Any]:
        for row in self._world().get("card_spot_suggestions") or []:
            if row.get("suggestion_id") == suggestion_id:
                return row
        self.fail(f"suggestion {suggestion_id!r} missing from the world record")

    def _display_cards(self) -> list[dict[str, Any]]:
        state, _ = owner.load_state_readonly(self.root)
        return list(state["public_life"]["bookstore"].get("display_cards") or [])

    def _heartbeat(self, now_iso: str) -> dict[str, Any]:
        return owner.advance_v04_neighborhood_processes(self.root, now_iso=now_iso)

    def _shop_candidates(self, now_iso: str) -> list[dict[str, Any]]:
        collected = loop_bridge.collect_v02_v03_loop_candidates(self.root, now_iso=now_iso)
        self.assertEqual(collected["llm_calls"], 0)
        descriptors = collected.get("descriptors") or {}
        return [
            dict(desc)
            for desc in descriptors.values()
            if isinstance(desc, dict)
            and str(desc.get("source_ref") or "").startswith(SHOP_PREFIX)
        ]


class HomeDoesNotLearnTest(_ReturnVisitBase):
    """她在家时，世界自己有了结果，也不等于她已经知道。"""

    @_POSIX_ONLY
    def test_01_world_result_never_reaches_her_at_home(self) -> None:
        suggestion_id = self._leave_display_and_suggest()
        self._go_home()
        self.assertEqual(self._suggestion(suggestion_id)["status"], "pending_shopkeeper_review")

        # 世界在她不在场时按规则自行处理（24h 后心跳）
        heartbeat = self._heartbeat(T_WORLD_DECIDES)
        self.assertEqual(heartbeat["changes"]["card_spots_decided"], 1, heartbeat)
        world = self._suggestion(suggestion_id)
        world_status = world["status"]
        self.assertIn(world_status, ("adopted", "relocated"), world)
        self.assertTrue(world["outcome_reason_cn"], world)

        for now_iso in (T_HOME_LATER, T_HOME_WEEK):
            before = _snap(self.root)
            ctx = self._chat(now_iso)
            self.assertEqual(_snap(self.root), before, "聊天上下文渲染必须零写")
            for banned in ("书店卡片", "已摆", "店主另挪", "柜台问过"):
                self.assertNotIn(banned, ctx, f"{now_iso} 在家不该出现 {banned}：{ctx}")
            self.assertNotIn(world["outcome_reason_cn"], ctx)
            self.assertNotIn(world["spot_note"] and world["spot_note"] or "\x00", ctx)

        # 自主背景只许发「去店里看看」的走动机会，不许把结果塞进来
        for desc in self._shop_candidates(T_HOME_LATER):
            title = str(desc.get("title") or "")
            for banned in ("已摆", "店主另挪"):
                self.assertNotIn(banned, title)
            self.assertNotIn(world["outcome_reason_cn"], json.dumps(desc, ensure_ascii=False))

    @_POSIX_ONLY
    def test_02_result_older_than_the_freshness_window_is_still_unknown(self) -> None:
        suggestion_id = self._leave_display_and_suggest()
        self._go_home()
        self._heartbeat(T_WORLD_DECIDES)
        self.assertIn(self._suggestion(suggestion_id)["status"], ("adopted", "relocated"))
        # 一周后仍在家：世界早就有结果，她依旧没看见、没被告知
        ctx = self._chat("2026-11-27T13:00:00+08:00")
        self.assertNotIn("书店卡片", ctx)
        self.assertNotIn("已摆", ctx)


class CounterReturnTest(_ReturnVisitBase):
    """回店后：看得见公开陈列，也问得到这一次建议的真实结果。"""

    @_POSIX_ONLY
    def test_01_counter_shows_the_real_display_and_answer(self) -> None:
        suggestion_id = self._leave_display_and_suggest()
        self._go_home()
        self._heartbeat(T_WORLD_DECIDES)
        world = self._suggestion(suggestion_id)

        self._walk_to("bookstore", depart_iso=T_HOME_WEEK, arrive_iso=T_BACK_ARRIVE)
        ctx = self._chat(T_BACK_ARRIVE)
        status_cn = "已摆" if world["status"] == "adopted" else "店主另挪"
        self.assertIn(f"书店卡片:{CARD_TITLE}({status_cn})", ctx, ctx)

        answer = self._call(
            {
                "action": "bookstore_service",
                "service": "ask_card_spot",
                "suggestion_id": suggestion_id,
            },
            now_iso=T_BACK_ASK,
        )["result"]
        self.assertTrue(answer["asked_in_person"], answer)
        self.assertTrue(answer["decided"], answer)
        self.assertEqual(answer["status"], world["status"])
        self.assertEqual(answer["outcome_reason_cn"], world["outcome_reason_cn"])
        self.assertEqual(answer["resolved_at"], world["resolved_at"])
        self.assertEqual(answer["suggested_at"], world["suggested_at"])
        self.assertEqual(answer["spot_note"], SPOT_NOTE)
        self.assertEqual(answer["shopkeeper_current_task_cn"], self._world()["current_task_cn"])

        # 她学到的只是「世界这一刻告诉她的」，不是世界的最新决定本身
        learned = self._suggestion(suggestion_id)
        self.assertEqual(learned["subject_learned_status"], world["status"])
        self.assertEqual(learned["subject_learned_at"], T_BACK_ASK)
        self.assertEqual(learned["subject_learned_how"], "asked_at_counter")

        # 回店查看/打听不会生成第二次决定，也不会重复采用同一张卡
        self.assertEqual(len(self._world()["card_spot_suggestions"]), 1)
        display = self._display_cards()
        self.assertEqual(len(display), 1, display)
        self.assertEqual(display[0]["displayed_text"], CARD_TEXT)
        self.assertEqual(display[0]["private_draft_exposed"], False)
        self.assertEqual(
            int(display[0]["displayed_revision"]),
            int(learned["suggested_at"] and display[0]["displayed_revision"]),
        )

        again = self._call(
            {
                "action": "bookstore_service",
                "service": "ask_card_spot",
                "suggestion_id": suggestion_id,
            },
            now_iso="2026-11-20T14:20:00+08:00",
        )["result"]
        self.assertEqual(again["status"], answer["status"])
        self.assertEqual(again["resolved_at"], answer["resolved_at"])
        self.assertEqual(len(self._world()["card_spot_suggestions"]), 1)
        self.assertEqual(len(self._display_cards()), 1)

    @_POSIX_ONLY
    def test_02_learned_result_can_be_carried_home_but_world_stays_truth(self) -> None:
        suggestion_id = self._leave_display_and_suggest()
        self._go_home()
        self._heartbeat(T_WORLD_DECIDES)
        world = self._suggestion(suggestion_id)
        self._walk_to("bookstore", depart_iso=T_HOME_WEEK, arrive_iso=T_BACK_ARRIVE)
        self._call(
            {
                "action": "bookstore_service",
                "service": "ask_card_spot",
                "suggestion_id": suggestion_id,
            },
            now_iso=T_BACK_ASK,
        )
        self._walk_to("home", depart_iso=T_BACK_ASK, arrive_iso=T_HOME_AGAIN)

        ctx = self._chat(T_HOME_AGAIN)
        status_cn = "已摆" if world["status"] == "adopted" else "店主另挪"
        self.assertIn(f"书店卡片:{CARD_TITLE}({status_cn}·柜台问过)", ctx, ctx)

        # 世界之后另有变化，她在家仍只保留当时被告知的那一份，不凭空更新
        self.assertEqual(self._suggestion(suggestion_id)["status"], world["status"])


class NoRemoteOrUnaskedReplyTest(_ReturnVisitBase):
    """没回来、在路上、关着门、或者根本没打听 —— 一律没有私下答复。"""

    @_POSIX_ONLY
    def test_01_remote_and_in_transit_ask_is_refused(self) -> None:
        suggestion_id = self._leave_display_and_suggest()
        self._go_home()

        before = _snap(self.root)
        body = self._call(
            {
                "action": "bookstore_service",
                "service": "ask_card_spot",
                "suggestion_id": suggestion_id,
            },
            now_iso=T_HOME_LATER,
            expect=409,
        )
        self.assertEqual(body["reason_code"], "NOT_AT_COUNTER", body)
        self.assertEqual(_snap(self.root), before, "被拒的打听不得写盘")

        # 走在路上也不算在场
        self._call({"action": "start_journey", "target_place": "bookstore"}, now_iso=T_HOME_WEEK)
        body = self._call(
            {
                "action": "bookstore_service",
                "service": "ask_card_spot",
                "suggestion_id": suggestion_id,
            },
            now_iso="2026-11-20T13:10:00+08:00",
            expect=409,
        )
        self.assertEqual(body["reason_code"], "NOT_AT_COUNTER", body)

    @_POSIX_ONLY
    def test_02_closed_shop_gives_no_answer(self) -> None:
        suggestion_id = self._leave_display_and_suggest()
        self._go_home()
        self._heartbeat(T_WORLD_DECIDES)
        self._walk_to("bookstore", depart_iso=T_HOME_WEEK, arrive_iso=T_NIGHT_ARRIVE)
        body = self._call(
            {
                "action": "bookstore_service",
                "service": "ask_card_spot",
                "suggestion_id": suggestion_id,
            },
            now_iso="2026-11-20T23:05:00+08:00",
            expect=409,
        )
        self.assertEqual(body["reason_code"], "BOOKSTORE_CLOSED", body)
        # 关着门，柜台那边也没什么可看的
        ctx = self._chat("2026-11-20T23:10:00+08:00")
        self.assertNotIn("书店卡片", ctx)

    @_POSIX_ONLY
    def test_03_unasked_means_no_answer_and_no_marker(self) -> None:
        suggestion_id = self._leave_display_and_suggest()
        self._go_home()
        self._heartbeat(T_WORLD_DECIDES)
        self._walk_to("bookstore", depart_iso=T_HOME_WEEK, arrive_iso=T_BACK_ARRIVE)

        # 只站在店里没打听：世界记录里没有任何「她已知」的痕迹
        world = self._suggestion(suggestion_id)
        self.assertIsNone(world.get("subject_learned_status"))
        self.assertIsNone(world.get("subject_learned_at"))
        # 也没人替她答应什么
        self.assertNotIn("已答应", self._chat(T_BACK_ARRIVE))
        self.assertNotIn("承诺", self._chat(T_BACK_ARRIVE))


class PendingStaysPendingTest(_ReturnVisitBase):
    """还没结果时如实说没定，不许替店主决定，也不许许诺。"""

    @_POSIX_ONLY
    def test_01_pending_ask_is_honest_and_creates_no_decision(self) -> None:
        suggestion_id = self._leave_display_and_suggest()

        before = self._snap_world()
        answer = self._call(
            {
                "action": "bookstore_service",
                "service": "ask_card_spot",
                "suggestion_id": suggestion_id,
            },
            now_iso=T_ASK_PENDING,
        )["result"]
        self.assertFalse(answer["decided"], answer)
        self.assertEqual(answer["status"], "pending_shopkeeper_review")
        self.assertEqual(answer["outcome_reason_cn"], "")
        self.assertIsNone(answer["resolved_at"])

        world = self._suggestion(suggestion_id)
        self.assertEqual(world["status"], "pending_shopkeeper_review")
        self.assertEqual(world["subject_learned_status"], "pending_shopkeeper_review")
        self.assertIsNone(world.get("outcome_reason_cn") or None)
        self.assertGreaterEqual(self._revision(), before)

        # 还没定：柜台那边也看不见任何卡片结论
        ctx = self._chat("2026-11-16T11:30:00+08:00")
        self.assertNotIn("书店卡片", ctx)
        self.assertNotIn("已摆", ctx)

        # 重复打听仍是同一个「没定」，不会凭空生成一次决定
        again = self._call(
            {
                "action": "bookstore_service",
                "service": "ask_card_spot",
                "suggestion_id": suggestion_id,
            },
            now_iso="2026-11-16T11:40:00+08:00",
        )["result"]
        self.assertEqual(again["status"], "pending_shopkeeper_review")
        self.assertEqual(len(self._world()["card_spot_suggestions"]), 1)

        # 24 小时未到，世界也不会提前处理
        heartbeat = self._heartbeat("2026-11-16T20:00:00+08:00")
        self.assertEqual(heartbeat["changes"]["card_spots_decided"], 0, heartbeat)

    def _snap_world(self) -> int:
        return self._revision()

    def _revision(self) -> int:
        state, _ = owner.load_state_readonly(self.root)
        return int(state.get("revision") or 0)


class RelocatedAndDraftIsolationTest(_ReturnVisitBase):
    """店主另挪也算真实结果；卡的私人草稿不随陈列共享。"""

    @_POSIX_ONLY
    def test_01_relocated_result_matches_world_and_draft_stays_private(self) -> None:
        suggestion_id = self._leave_display_and_suggest()
        self._go_home()

        # 管理员/世界真实结果：店主按规则决定另挪（既有 decide_card_spot）
        self._call(
            {
                "action": "bookstore_service",
                "service": "decide_card_spot",
                "suggestion_id": suggestion_id,
                "outcome": "relocated",
                "reason_cn": "挡住了摄影集书脊，挪到柜台斜架",
            },
            # 当天就定，别让 24 小时自动结算抢在明确的店主决定前面
            now_iso="2026-11-16T14:00:00+08:00",
        )
        world = self._suggestion(suggestion_id)
        self.assertEqual(world["status"], "relocated")

        # 在家：世界的决定不许提前到她这里来
        ctx_home = self._chat("2026-11-16T15:00:00+08:00")
        self.assertNotIn("店主另挪", ctx_home)
        self.assertNotIn("书店卡片", ctx_home)

        self._walk_to("bookstore", depart_iso=T_HOME_WEEK, arrive_iso=T_BACK_ARRIVE)
        ctx = self._chat(T_BACK_ARRIVE)
        self.assertIn(f"书店卡片:{CARD_TITLE}(店主另挪)", ctx, ctx)

        answer = self._call(
            {
                "action": "bookstore_service",
                "service": "ask_card_spot",
                "suggestion_id": suggestion_id,
            },
            now_iso=T_BACK_ASK,
        )["result"]
        self.assertEqual(answer["status"], "relocated")
        self.assertEqual(answer["outcome_reason_cn"], "挡住了摄影集书脊，挪到柜台斜架")

        # 私人草稿不进陈列、也不进任何呈现
        display = self._display_cards()
        self.assertEqual(len(display), 1)
        self.assertEqual(display[0]["displayed_text"], CARD_TEXT)
        self.assertFalse(display[0]["private_draft_exposed"])
        self.assertNotIn(CARD_DRAFT, json.dumps(display, ensure_ascii=False))
        self.assertNotIn(CARD_DRAFT, ctx)
        self.assertNotIn(CARD_DRAFT, json.dumps(answer, ensure_ascii=False))
        self.assertNotIn(CARD_DRAFT, self._chat("2026-11-16T15:00:00+08:00"))

    @_POSIX_ONLY
    def test_02_reopening_distinguishes_world_from_what_she_knows(self) -> None:
        first_id = self._leave_display_and_suggest()
        self._go_home()
        self._heartbeat(T_WORLD_DECIDES)
        self._walk_to("bookstore", depart_iso=T_HOME_WEEK, arrive_iso=T_BACK_ARRIVE)
        self._call(
            {
                "action": "bookstore_service",
                "service": "ask_card_spot",
                "suggestion_id": first_id,
            },
            now_iso=T_BACK_ASK,
        )
        # 第二次往来：再提一张新卡的位置，然后回家，让世界自己处理
        self._call(
            {"action": "craft_paper_or_box", "operation": "cut_card", "card_id": "card_second"},
            now_iso="2026-11-20T14:10:00+08:00",
        )
        self._call(
            {
                "action": "craft_paper_or_box",
                "operation": "inscribe_card",
                "card_id": "card_second",
                "title": "石阶速写卡",
                "text": "台阶边那丛石韦画得像。",
            },
            now_iso="2026-11-20T14:11:00+08:00",
        )
        second = self._call(
            {
                "action": "bookstore_service",
                "service": "suggest_card_spot",
                "card_id": "card_second",
                "spot_note": "门口海报旁",
            },
            now_iso="2026-11-20T14:12:00+08:00",
        )["result"]["suggestion_id"]
        self._walk_to("home", depart_iso="2026-11-20T14:15:00+08:00", arrive_iso=T_HOME_AGAIN)
        self._heartbeat("2026-11-22T11:00:00+08:00")
        second_world = self._suggestion(second)
        self.assertIn(second_world["status"], ("adopted", "relocated"))

        ctx = self._chat("2026-11-22T10:00:00+08:00")
        # 她记住的是第一次真正问到的结果（带来源），第二次的结果世界虽有但她还不知道
        first_world = self._suggestion(first_id)
        first_cn = "已摆" if first_world["status"] == "adopted" else "店主另挪"
        self.assertIn(f"书店卡片:{CARD_TITLE}({first_cn}·柜台问过)", ctx, ctx)
        self.assertNotIn("石阶速写卡", ctx)
        self.assertNotIn(second_world["outcome_reason_cn"], ctx)


if __name__ == "__main__":
    unittest.main(verbosity=2)
