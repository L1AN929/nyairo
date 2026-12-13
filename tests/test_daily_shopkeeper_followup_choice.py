#!/usr/bin/env python3
"""Ch.26 §七 / Ch.42 §五·§六：柜台前的「要不要问原本那个问题」是一条真实的日常选择。

链路上四段都在真实入口上，不用测试直接写「她知道了」，也不手造候选：

* 提交侧：真实 `mutate_v04_neighborhood_view` 刻卡、誊写、走到书店、把卡留在陈列面、指位置提建议。
* 采集侧：`collect_v02_v03_loop_candidates`（零写）只在**她站在营业中的柜台前**才发
  `ask_bookstore_card_spot` 这一条可选机会；在家、在路上、闭店一律不发，且标题/出现时机
  不泄露世界现在有没有结论。
* 受控选择：脚本按 `source_ref` 选中那一条，`v02_v03_round_event_for_selected_candidate`
  组事件，`settle_v02_v03_round_consequences` 走真实结算 → 落到既有 owner `ask_card_spot`。
* 结果侧：owner 记录里的 `subject_learned_*` 才是「她当时真被告知的」；归家渲染只带这一份。

Run (WSL)::

    PYTHONDONTWRITEBYTECODE=1 /root/nya-venv/bin/python -B -m unittest \\
        tests.test_daily_shopkeeper_followup_choice -v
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
# ``fcntl`` shim (same rationale as tests/test_shopkeeper_return_visit.py).
from components.life.scripts import state_tx_guard as _state_tx_guard  # noqa: E402,F401

from chiyo_bundle import lived_context_bridge as lcb  # noqa: E402
from components.life.scripts import v02_v03_daily_loop_bridge as loop_bridge  # noqa: E402
from components.phone.v04_neighborhood_view import (  # noqa: E402
    mutate_v04_neighborhood_view,
)
from components.world.scripts import v04_neighborhood_living as owner  # noqa: E402

CARD_ID = "card_spot"
CARD_TITLE = "画册荐书签"
CARD_TEXT = "第三章关于石阶青苔的配图很耐看。"
CARD_DRAFT = "草稿不要贴出去"
SPOT_NOTE = "靠窗第二格左边"
SECOND_CARD_ID = "card_steps"
SECOND_CARD_TITLE = "石阶速写卡"
SECOND_CARD_TEXT = "台阶边那丛石韦画得像。"
SECOND_SPOT_NOTE = "门口海报旁"

ASK_FAMILY = "ask_bookstore_card_spot"
SHOP_PREFIX = "v04_bookstore_shopkeeper:"
VISIT_FAMILY = "visit_bookstore_shopkeeper"

# 候选标题里一旦出现这些词，就等于在柜台前替世界宣布了结论。
STATUS_WORDS = ("已摆", "店主另挪", "已定", "定了", "采用", "答复", "结果")

T_HOME = "2026-11-16T10:40:00+08:00"
T_ARRIVE = "2026-11-16T11:20:00+08:00"
T_DISPLAY = "2026-11-16T11:22:00+08:00"
T_SUGGEST = "2026-11-16T11:26:00+08:00"
T_AT_COUNTER = "2026-11-16T11:28:00+08:00"      # 站在柜台，还没问
T_LEAVE = "2026-11-16T11:36:00+08:00"
T_IN_TRANSIT = "2026-11-16T11:40:00+08:00"
T_HOME_AT = "2026-11-16T12:40:00+08:00"
T_WORLD_DECIDES = "2026-11-17T12:00:00+08:00"   # 24h 后世界自己给出结果（她在家）
T_HOME_NEXT_DAY = "2026-11-17T13:00:00+08:00"
T_BACK_LEAVE = "2026-11-20T13:00:00+08:00"
T_BACK_ARRIVE = "2026-11-20T14:00:00+08:00"
T_BACK_ASK = "2026-11-20T14:05:00+08:00"
T_BACK_AGAIN = "2026-11-20T14:10:00+08:00"
T_SECOND_SUGGEST = "2026-11-20T14:12:00+08:00"
T_SECOND_HOME_LEAVE = "2026-11-20T14:15:00+08:00"
T_HOME_AGAIN = "2026-11-20T15:30:00+08:00"
T_SECOND_DECIDED = "2026-11-22T11:00:00+08:00"
T_HOME_LATER = "2026-11-22T12:00:00+08:00"
T_THIRD_ARRIVE = "2026-11-22T14:00:00+08:00"
T_LONG_MISS = "2026-11-25T14:00:00+08:00"       # 一周后再回柜台

# v0.4 owner commands take a real POSIX file lock; on native Windows it degrades to
# a no-op shim, so the whole scenario runs under WSL only.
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


class _FollowupBase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="nya-shopkeeper-followup-")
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

    def _walk_to(self, target: str, *, depart_iso: str, arrive_iso: str) -> None:
        self._call({"action": "start_journey", "target_place": target}, now_iso=depart_iso)
        body = self._call(
            {"action": "advance_or_turnback_journey", "operation": "advance"},
            now_iso=arrive_iso,
        )
        self.assertEqual(body["result"]["current_place_id"], target, body)

    def _inscribe(self, card_id: str, title: str, text: str) -> None:
        self._call(
            {"action": "craft_paper_or_box", "operation": "cut_card", "card_id": card_id},
            now_iso=T_HOME,
        )
        self._call(
            {
                "action": "craft_paper_or_box",
                "operation": "inscribe_card",
                "card_id": card_id,
                "title": title,
                "text": text,
                "draft_text": CARD_DRAFT,
            },
            now_iso=T_HOME,
        )

    def _suggest(self, card_id: str, spot_note: str, *, now_iso: str) -> str:
        body = self._call(
            {
                "action": "bookstore_service",
                "service": "suggest_card_spot",
                "card_id": card_id,
                "spot_note": spot_note,
            },
            now_iso=now_iso,
        )
        return str(body["result"]["suggestion_id"])

    def _submit_and_suggest(
        self, card_id: str, spot_note: str, *, display_iso: str, suggest_iso: str
    ) -> str:
        self._call(
            {"action": "bookstore_service", "service": "submit_display_card", "card_id": card_id},
            now_iso=display_iso,
        )
        return self._suggest(card_id, spot_note, now_iso=suggest_iso)

    def _go_home(self, *, depart_iso: str, arrive_iso: str) -> None:
        self._walk_to("home", depart_iso=depart_iso, arrive_iso=arrive_iso)

    def _chat(self, now_iso: str) -> str:
        """Exactly what the ordinary chat entry injects (zero-write)."""
        return lcb.render_lived_companion_context(
            self.root, _cfg(self.root), "在吗", now_iso=now_iso
        )

    # ------------------------------------------------------------ 采集/结算
    def _collect(self, now_iso: str, *, zero_write: bool = True) -> dict[str, Any]:
        before = _snap(self.root)
        collected = loop_bridge.collect_v02_v03_loop_candidates(self.root, now_iso=now_iso)
        if zero_write:
            self.assertEqual(_snap(self.root), before, "候选采集必须零写")
        self.assertEqual(collected["llm_calls"], 0)
        return collected

    @staticmethod
    def _descs(collected: dict[str, Any], family: str) -> list[dict[str, Any]]:
        descriptors = collected.get("descriptors") or {}
        return [
            dict(desc)
            for desc in descriptors.values()
            if isinstance(desc, dict) and str(desc.get("action_family") or "") == family
        ]

    def _ask_descs(self, now_iso: str) -> list[dict[str, Any]]:
        return self._descs(self._collect(now_iso), ASK_FAMILY)

    def _shop_descs(self, now_iso: str) -> list[dict[str, Any]]:
        return [
            desc
            for desc in self._descs(self._collect(now_iso), VISIT_FAMILY)
            if str(desc.get("source_ref") or "").startswith(SHOP_PREFIX)
        ]

    def _ask_desc_for(self, now_iso: str, suggestion_id: str) -> dict[str, Any]:
        wanted = f"{SHOP_PREFIX}{suggestion_id}"
        for desc in self._ask_descs(now_iso):
            if str(desc.get("source_ref") or "") == wanted:
                return desc
        self.fail(f"柜台前没有绑定建议 {suggestion_id!r} 的可选机会")
        raise AssertionError  # pragma: no cover - fail() never returns

    def _settle(self, collected: dict[str, Any], source_ref: str, *, now_iso: str) -> dict[str, Any]:
        event = loop_bridge.v02_v03_round_event_for_selected_candidate(
            collected, source_ref, now_iso=now_iso
        )
        self.assertIsNotNone(event, "选中的候选必须能组成可执行事件")
        return loop_bridge.settle_v02_v03_round_consequences(
            self.root, event, now_iso=now_iso
        )

    # ------------------------------------------------------------ 世界记录
    def _world(self) -> dict[str, Any]:
        state, exists = owner.load_state_readonly(self.root)
        self.assertTrue(exists, "真实命令之后世界状态文件必须存在")
        return state["public_life"]["bookstore"]["shopkeeper_life"]

    def _suggestions(self) -> list[dict[str, Any]]:
        return [row for row in (self._world().get("card_spot_suggestions") or [])]

    def _suggestion(self, suggestion_id: str) -> dict[str, Any]:
        for row in self._suggestions():
            if row.get("suggestion_id") == suggestion_id:
                return row
        self.fail(f"世界记录里没有建议 {suggestion_id!r}")

    def _ask_events(self, ref_id: str) -> list[dict[str, Any]]:
        return [
            row
            for row in (self._world().get("remembered_interactions") or [])
            if isinstance(row, dict) and row.get("kind") == "ask_card_spot"
            and row.get("ref_id") == ref_id
        ]

    def _display_cards(self) -> list[dict[str, Any]]:
        state, _ = owner.load_state_readonly(self.root)
        return list(state["public_life"]["bookstore"].get("display_cards") or [])

    def _heartbeat(self, now_iso: str) -> dict[str, Any]:
        return owner.advance_v04_neighborhood_processes(self.root, now_iso=now_iso)


class CounterChoiceOnlyTest(_FollowupBase):
    """这条「要不要问」只在她本人站在营业中的柜台前才存在。"""

    def _submitted_once(self) -> str:
        self._inscribe(CARD_ID, CARD_TITLE, CARD_TEXT)
        self._walk_to("bookstore", depart_iso=T_HOME, arrive_iso=T_ARRIVE)
        return self._submit_and_suggest(
            CARD_ID, SPOT_NOTE, display_iso=T_DISPLAY, suggest_iso=T_SUGGEST
        )

    @_POSIX_ONLY
    def test_01_counter_offers_the_bound_choice_and_writes_nothing_by_itself(self) -> None:
        suggestion_id = self._submitted_once()

        descs = self._ask_descs(T_AT_COUNTER)  # collect 本身零写
        self.assertEqual(len(descs), 1, descs)
        desc = descs[0]
        # 绑的是她自己真实提交过的那条建议，不是「最近一张卡」
        self.assertEqual(desc["source_ref"], f"{SHOP_PREFIX}{suggestion_id}")
        self.assertEqual(desc["v04_action"], "bookstore_service")
        self.assertEqual(desc["v04_payload"].get("service"), "ask_card_spot")
        self.assertEqual(desc["v04_payload"].get("suggestion_id"), suggestion_id)
        self.assertFalse(desc["requires_outing"], desc)

        # 只是摆在面前的选择：世界记录里没有任何「她问过/她已知」的痕迹
        row = self._suggestion(suggestion_id)
        self.assertIsNone(row.get("subject_learned_status"))
        self.assertIsNone(row.get("subject_learned_at"))
        self.assertEqual(self._ask_events(suggestion_id), [])
        # 也没人替她问、替店主答
        ctx = self._chat(T_AT_COUNTER)
        self.assertNotIn("柜台问过", ctx)

        # 站着柜台就不再发「走过去看看」的走动机会
        self.assertEqual(self._shop_descs(T_AT_COUNTER), [])

    @_POSIX_ONLY
    def test_02_home_transit_and_closed_shop_offer_no_choice(self) -> None:
        suggestion_id = self._submitted_once()

        # 在路上
        self._call({"action": "start_journey", "target_place": "home"}, now_iso=T_LEAVE)
        self.assertEqual(self._ask_descs(T_IN_TRANSIT), [])
        home_body = self._call(
            {"action": "advance_or_turnback_journey", "operation": "advance"},
            now_iso=T_HOME_AT,
        )
        self.assertEqual(home_body["result"]["current_place_id"], "home", home_body)
        # 在家：没有任何「顺口问一句」的机会，也没有打听过的痕迹
        self.assertEqual(self._ask_descs(T_HOME_AT), [])
        ctx_home = self._chat(T_HOME_AT)
        self.assertNotIn("书店卡片", ctx_home)
        self.assertNotIn("柜台问过", ctx_home)
        self.assertEqual(self._ask_events(suggestion_id), [])
        self.assertIsNone(self._suggestion(suggestion_id).get("subject_learned_at"))

        # 远程打听：owner 直接拒绝，零写
        before = _snap(self.root)
        body = self._call(
            {
                "action": "bookstore_service",
                "service": "ask_card_spot",
                "suggestion_id": suggestion_id,
            },
            now_iso=T_HOME_AT,
            expect=409,
        )
        self.assertEqual(body["reason_code"], "NOT_AT_COUNTER", body)
        self.assertEqual(_snap(self.root), before)

    @_POSIX_ONLY
    def test_03_closed_shop_offers_no_choice_and_no_answer(self) -> None:
        suggestion_id = self._submitted_once()
        self._go_home(depart_iso=T_LEAVE, arrive_iso=T_HOME_AT)
        self._heartbeat(T_WORLD_DECIDES)
        # 闭店后站在店里：这条选择不出现，打听也拿不到答复
        self._walk_to("bookstore", depart_iso=T_BACK_LEAVE, arrive_iso="2026-11-20T23:00:00+08:00")
        self.assertEqual(self._ask_descs("2026-11-20T23:05:00+08:00"), [])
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
        self.assertIsNone(self._suggestion(suggestion_id).get("subject_learned_at"))

    @_POSIX_ONLY
    def test_04_pending_and_decided_look_identical_at_the_counter(self) -> None:
        suggestion_id = self._submitted_once()
        pending = self._ask_desc_for(T_AT_COUNTER, suggestion_id)

        self._go_home(depart_iso=T_LEAVE, arrive_iso=T_HOME_AT)
        # 在家：世界还没定 / 已经定了，家里的走动机会一字不差
        home_before = [d.get("title") for d in self._shop_descs(T_HOME_AT)]
        self._heartbeat(T_WORLD_DECIDES)
        world = self._suggestion(suggestion_id)
        self.assertIn(world["status"], ("adopted", "relocated"), world)
        home_after = [d.get("title") for d in self._shop_descs(T_HOME_NEXT_DAY)]
        self.assertEqual(home_before, home_after, "在家的候选不得因世界已定而改变")
        for title in home_before:
            for word in STATUS_WORDS:
                self.assertNotIn(word, str(title), f"在家候选泄露了 {word}：{title}")

        # 回到柜台：同样的候选、同样的标题、同样的出现时机，只是世界已经有了结论
        self._walk_to("bookstore", depart_iso=T_BACK_LEAVE, arrive_iso=T_BACK_ARRIVE)
        decided = self._ask_desc_for(T_BACK_ARRIVE, suggestion_id)
        self.assertEqual(pending["title"], decided["title"], "未定与已定在柜台前必须长得一样")
        self.assertEqual(
            pending["v04_payload"], decided["v04_payload"], "绑定参数也不得透露状态"
        )
        for word in STATUS_WORDS:
            self.assertNotIn(word, str(decided["title"]), f"柜台候选泄露了 {word}")
        self.assertNotIn(world["outcome_reason_cn"], json.dumps(decided, ensure_ascii=False))


class AskAtCounterTest(_FollowupBase):
    """真在柜台选了要问，才拿到 owner 的真实答复，并且只记住当下被告知的。"""

    def _prepare_pending(self) -> str:
        self._inscribe(CARD_ID, CARD_TITLE, CARD_TEXT)
        self._walk_to("bookstore", depart_iso=T_HOME, arrive_iso=T_ARRIVE)
        return self._submit_and_suggest(
            CARD_ID, SPOT_NOTE, display_iso=T_DISPLAY, suggest_iso=T_SUGGEST
        )

    @_POSIX_ONLY
    def test_01_chosen_ask_returns_the_real_owner_answer_and_is_remembered_at_home(self) -> None:
        suggestion_id = self._prepare_pending()
        self._ask_desc_for(T_AT_COUNTER, suggestion_id)  # 看过，但没选

        self._go_home(depart_iso=T_LEAVE, arrive_iso=T_HOME_AT)
        self._heartbeat(T_WORLD_DECIDES)
        world = self._suggestion(suggestion_id)
        self.assertIn(world["status"], ("adopted", "relocated"), world)

        self._walk_to("bookstore", depart_iso=T_BACK_LEAVE, arrive_iso=T_BACK_ARRIVE)
        collected = self._collect(T_BACK_ARRIVE)
        desc = self._ask_desc_for(T_BACK_ARRIVE, suggestion_id)
        report = self._settle(collected, desc["source_ref"], now_iso=T_BACK_ASK)
        self.assertTrue(report.get("settled"), report)
        settled = (report.get("details") or {}).get("v04_neighborhood") or {}
        self.assertEqual(settled.get("action"), "bookstore_service", report)
        result = settled.get("result") or {}
        self.assertEqual(result.get("service"), "ask_card_spot", result)
        self.assertEqual(result.get("suggestion_id"), suggestion_id)
        self.assertEqual(result.get("status"), world["status"])
        self.assertEqual(result.get("outcome_reason_cn"), world["outcome_reason_cn"])
        self.assertTrue(result.get("asked_in_person"), result)

        # world 记录里的「她已知」= 这一次柜台打听拿到的快照
        learned = self._suggestion(suggestion_id)
        self.assertEqual(learned["subject_learned_status"], world["status"])
        self.assertEqual(learned["subject_learned_at"], T_BACK_ASK)
        self.assertEqual(learned["subject_learned_how"], "asked_at_counter")
        self.assertEqual(len(self._ask_events(suggestion_id)), 1)
        # 问一次不生成第二个决定、不重复采用同一张卡
        self.assertEqual(len(self._suggestions()), 1)
        self.assertEqual(len(self._display_cards()), 1)
        self.assertFalse(self._display_cards()[0]["private_draft_exposed"])

        # 归家：只记住当时的确切答复（带来源），不是世界的最新决定
        self._go_home(depart_iso=T_BACK_AGAIN, arrive_iso=T_HOME_AGAIN)
        ctx = self._chat(T_HOME_AGAIN)
        status_cn = "已摆" if world["status"] == "adopted" else "店主另挪"
        self.assertIn(f"书店卡片:{CARD_TITLE}({status_cn}·柜台问过)", ctx, ctx)

    @_POSIX_ONLY
    def test_02_answered_choice_is_not_reoffered_and_never_self_updates(self) -> None:
        suggestion_id = self._prepare_pending()
        self._go_home(depart_iso=T_LEAVE, arrive_iso=T_HOME_AT)
        self._heartbeat(T_WORLD_DECIDES)
        self._walk_to("bookstore", depart_iso=T_BACK_LEAVE, arrive_iso=T_BACK_ARRIVE)
        collected = self._collect(T_BACK_ARRIVE)
        desc = self._ask_desc_for(T_BACK_ARRIVE, suggestion_id)
        self._settle(collected, desc["source_ref"], now_iso=T_BACK_ASK)
        learned_status = self._suggestion(suggestion_id)["subject_learned_status"]

        # 站在原地下一轮：同一件已答复的不再机械追问
        self.assertEqual(self._ask_descs(T_BACK_AGAIN), [])
        # 一周后再回柜台（没有新的实际缘由）：仍然不问，也不建倒计时
        self._go_home(depart_iso=T_BACK_AGAIN, arrive_iso=T_HOME_AGAIN)
        self._walk_to("bookstore", depart_iso="2026-11-25T13:00:00+08:00", arrive_iso=T_LONG_MISS)
        self.assertEqual(self._ask_descs(T_LONG_MISS), [])
        # 她记住的仍是当时那一份，世界没变她也不会自己加东西
        self.assertEqual(self._suggestion(suggestion_id)["subject_learned_status"], learned_status)
        self.assertEqual(len(self._ask_events(suggestion_id)), 1)

    @_POSIX_ONLY
    def test_03_a_second_card_never_answers_the_first_question(self) -> None:
        first_id = self._prepare_pending()
        self._go_home(depart_iso=T_LEAVE, arrive_iso=T_HOME_AT)
        self._heartbeat(T_WORLD_DECIDES)
        self._walk_to("bookstore", depart_iso=T_BACK_LEAVE, arrive_iso=T_BACK_ARRIVE)
        first_world = self._suggestion(first_id)

        # 第一次往来：在柜台真的问了第一张卡，带回当时的答复
        first_collected = self._collect(T_BACK_ARRIVE)
        first_desc = self._ask_desc_for(T_BACK_ARRIVE, first_id)
        first_report = self._settle(first_collected, first_desc["source_ref"], now_iso=T_BACK_ASK)
        self.assertTrue(first_report.get("settled"), first_report)
        learned_at = self._suggestion(first_id)["subject_learned_at"]
        self.assertEqual(learned_at, T_BACK_ASK)

        # 同一趟里又多提了一张卡的位置建议（还没定）
        self._inscribe(SECOND_CARD_ID, SECOND_CARD_TITLE, SECOND_CARD_TEXT)
        second_id = self._suggest(SECOND_CARD_ID, SECOND_SPOT_NOTE, now_iso=T_SECOND_SUGGEST)
        self.assertNotEqual(first_id, second_id)

        # 世界之后对「另一件建议」自己拿主意，不改变第一件的答复
        self._go_home(depart_iso=T_SECOND_HOME_LEAVE, arrive_iso=T_HOME_AGAIN)
        self._heartbeat(T_SECOND_DECIDED)
        second_world = self._suggestion(second_id)
        self.assertIn(second_world["status"], ("adopted", "relocated"), second_world)
        first_row = self._suggestion(first_id)
        self.assertEqual(first_row["status"], first_world["status"])
        self.assertEqual(first_row["subject_learned_status"], first_world["status"])
        self.assertEqual(first_row["subject_learned_at"], learned_at)

        # 在家：世界对第二件的决定不爬进她的记忆，第一件的答复也不被刷新
        ctx_home = self._chat(T_HOME_LATER)
        self.assertNotIn(SECOND_CARD_TITLE, ctx_home)
        self.assertNotIn(second_world["outcome_reason_cn"] or "\x00", ctx_home)
        first_cn = "已摆" if first_world["status"] == "adopted" else "店主另挪"
        self.assertIn(f"书店卡片:{CARD_TITLE}({first_cn}·柜台问过)", ctx_home, ctx_home)

        # 回柜台：只有第二件待问，绑定的是第二件的建议 ID，不是第一张卡
        self._walk_to("bookstore", depart_iso="2026-11-22T13:00:00+08:00", arrive_iso=T_THIRD_ARRIVE)
        descs = self._ask_descs(T_THIRD_ARRIVE)
        self.assertEqual([d["source_ref"] for d in descs], [f"{SHOP_PREFIX}{second_id}"], descs)
        collected = self._collect(T_THIRD_ARRIVE)
        report = self._settle(collected, descs[0]["source_ref"], now_iso="2026-11-22T14:05:00+08:00")
        self.assertTrue(report.get("settled"), report)
        result = ((report.get("details") or {}).get("v04_neighborhood") or {}).get("result") or {}
        self.assertEqual(result.get("suggestion_id"), second_id, result)
        self.assertEqual(result.get("status"), second_world["status"], result)

        # 第一件：答复没被第二件的结算动过
        first_after = self._suggestion(first_id)
        self.assertEqual(first_after["status"], first_world["status"])
        self.assertEqual(first_after["subject_learned_status"], first_world["status"])
        self.assertEqual(first_after["subject_learned_at"], learned_at)
        self.assertEqual(len(self._ask_events(first_id)), 1)
        second_row = self._suggestion(second_id)
        self.assertEqual(second_row["subject_learned_status"], second_world["status"])
        self.assertEqual(len(self._ask_events(second_id)), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
