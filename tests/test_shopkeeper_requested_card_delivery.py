#!/usr/bin/env python3
"""居民提出需求后的作品版本交付与采用（真实 owner 链，不手造结果）。

链路四段都在既有入口上：

* 需求：世界包 ``objects.json`` 的 ``resident_requests``（数据驱动，不按居民/物品写分支）。
* 回答：真实 ``mutate_v04_neighborhood_view`` 的 ``bookstore_service``；只有 ``accept``
  会在既有承诺 owner（``world_commitments_engine``）里形成 ``REQUESTED_WORK_DELIVERY``。
  ``idea_only`` / ``decline`` 都只是一次回答，不形成承诺。
* 交付：同一请求下交一个固定版本引用（``artifact_id`` + ``version_id``），世界只存引用，
  不存正文；重试同一个版本是幂等重放，重复交付会被拒。
* 决定/采用：店主（partner）决定 ``adopt`` / ``hold`` / ``reject``；只有 ``adopt`` 才把
  精确版本引用加进既有书店陈列（``display_cards``），并结清承诺。

Run (WSL)::

    PYTHONDONTWRITEBYTECODE=1 /root/nya-venv/bin/python -B -m unittest -v \\
        tests.test_shopkeeper_requested_card_delivery
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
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

# Bind the shared transaction guard before the daily-loop bridge installs its shim.
from components.life.scripts import state_tx_guard as _state_tx_guard  # noqa: E402,F401

from components.life.scripts import v02_v03_daily_loop_bridge as loop_bridge  # noqa: E402
from components.phone.v04_neighborhood_view import (  # noqa: E402
    mutate_v04_neighborhood_view,
    read_v04_neighborhood_view,
)
from components.world.scripts import v04_neighborhood_living as owner  # noqa: E402
from components.world.scripts import world_commitments_engine as commitments  # noqa: E402

WORLD_PACKAGE = ROOT / "examples" / "worlds" / "daily_neighborhood_v1"

REQ_A = "request_autumn_card"
REQ_B = "request_bell_leaflet"
TITLE_A = "秋天街口的说明卡"
TITLE_B = "给巷口铃铛摊的短说明"
ARTIFACT_A = "artifact:" + "a" * 32
VERSION_A1 = "version:" + "1" * 32
VERSION_A2 = "version:" + "2" * 32
ARTIFACT_B = "artifact:" + "b" * 32
VERSION_B1 = "version:" + "b" * 32
PRIVATE_BODY = "这是只属于她的草稿正文，绝不能进世界。"

T_HOME = "2026-12-11T10:30:00+08:00"
T_ARRIVE = "2026-12-11T11:20:00+08:00"
T_ANSWER = "2026-12-11T11:24:00+08:00"
T_DELIVER = "2026-12-11T11:30:00+08:00"
T_DECIDE = "2026-12-11T11:40:00+08:00"
T_LATER = "2026-12-12T13:00:00+08:00"  # 交付后超过 24h

# v0.4 owner commands take a real POSIX file lock; run under WSL.
_POSIX_ONLY = unittest.skipIf(
    os.name == "nt", "v0.4 书店命令需要 POSIX 文件锁，请在 WSL 下运行本文件"
)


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


def _request_row(
    request_id: str,
    title: str,
    *,
    resident_id: str = "nukui_shinichi",
    resident_name: str = "温井慎一",
) -> dict[str, Any]:
    return {
        "request_id": request_id,
        "resident_id": resident_id,
        "resident_name_cn": resident_name,
        "title_cn": title,
        "spec_cn": "一张说明卡，写清楚眼前的样子；摆在柜台展示面上，别太长。",
        "kind": "description_card",
        "spot_hint_cn": "柜台展示面",
        "created_at": "2026-12-01T10:00:00+08:00",
    }


class _RequestBase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="nya-requested-work-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "day"
        (self.root / "phone").mkdir(parents=True)
        shutil.copytree(WORLD_PACKAGE, self.root / "world-package")
        self.set_requests([_request_row(REQ_A, TITLE_A)])

    # ------------------------------------------------------------ 世界包
    def set_requests(self, rows: list[dict[str, Any]]) -> None:
        path = self.root / "world-package" / "objects.json"
        doc = json.loads(path.read_text(encoding="utf-8"))
        doc["resident_requests"] = rows
        path.write_text(
            json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )

    # ------------------------------------------------------------ 真实入口
    def _call(
        self,
        payload: dict[str, Any],
        *,
        now_iso: str,
        expect: int = 200,
        actor_side: str = "subject",
    ) -> dict[str, Any]:
        code, body = mutate_v04_neighborhood_view(
            self.root, payload, actor_side=actor_side, now_iso=now_iso
        )
        self.assertEqual(code, expect, json.dumps(body, ensure_ascii=False)[:600])
        return body

    def _walk_to_bookstore(self) -> None:
        self._call(
            {"action": "start_journey", "target_place": "bookstore"}, now_iso=T_HOME
        )
        body = self._call(
            {"action": "advance_or_turnback_journey", "operation": "advance"},
            now_iso=T_ARRIVE,
        )
        self.assertEqual(body["result"]["current_place_id"], "bookstore", body)

    def _respond(
        self,
        response: str,
        *,
        request_id: str = REQ_A,
        now_iso: str = T_ANSWER,
        expect: int = 200,
    ) -> dict[str, Any]:
        return self._call(
            {
                "action": "bookstore_service",
                "service": "respond_to_resident_request",
                "request_id": request_id,
                "response": response,
            },
            now_iso=now_iso,
            expect=expect,
        )

    def _deliver(
        self,
        *,
        request_id: str = REQ_A,
        artifact_id: str = ARTIFACT_A,
        version_id: str = VERSION_A1,
        version_number: int | None = 1,
        now_iso: str = T_DELIVER,
        expect: int = 200,
        extra: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "action": "bookstore_service",
            "service": "deliver_requested_work",
            "request_id": request_id,
            "artifact_id": artifact_id,
            "version_id": version_id,
        }
        if version_number is not None:
            payload["version_number"] = version_number
        if extra:
            payload.update(extra)
        return self._call(payload, now_iso=now_iso, expect=expect)

    def _decide(
        self,
        decision: str,
        *,
        request_id: str = REQ_A,
        delivery_id: str | None = None,
        now_iso: str = T_DECIDE,
        expect: int = 200,
        actor_side: str = "partner",
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "action": "bookstore_service",
            "service": "decide_requested_delivery",
            "request_id": request_id,
            "decision": decision,
        }
        if delivery_id is not None:
            payload["delivery_id"] = delivery_id
        return self._call(
            payload, now_iso=now_iso, expect=expect, actor_side=actor_side
        )

    # ------------------------------------------------------------ 世界记录
    def _state(self) -> dict[str, Any]:
        state, exists = owner.load_state_readonly(self.root)
        self.assertTrue(exists)
        return state

    def _request(self, request_id: str = REQ_A) -> dict[str, Any]:
        row = self._state()["public_life"]["bookstore"]["resident_requests"].get(request_id)
        self.assertIsNotNone(row, request_id)
        return row

    def _display_cards(self) -> list[dict[str, Any]]:
        return list(self._state()["public_life"]["bookstore"].get("display_cards") or [])

    def _requested_display(self, request_id: str = REQ_A) -> list[dict[str, Any]]:
        return [
            row
            for row in self._display_cards()
            if isinstance(row, dict)
            and row.get("display_kind") == "requested_work"
            and row.get("request_id") == request_id
        ]

    def _commitments(self) -> list[dict[str, Any]]:
        projected = commitments.read_world_commitments_zero_write(
            self.root, actor_side="partner", now_iso=T_DECIDE
        )
        return [
            row
            for row in projected.get("commitments") or []
            if row.get("kind") == "REQUESTED_WORK_DELIVERY"
        ]

    def _advance(self, now_iso: str) -> dict[str, Any]:
        return owner.advance_v04_neighborhood_processes(self.root, now_iso=now_iso)


class DataDrivenRequestOnlyTest(_RequestBase):
    """需求来自世界包；仅阅读不写盘，也不替任何人形成承诺。"""

    @_POSIX_ONLY
    def test_01_zero_write_projection_and_second_request_reuses_config(self) -> None:
        self.set_requests(
            [_request_row(REQ_A, TITLE_A), _request_row(REQ_B, TITLE_B)]
        )
        before = _snap(self.root)
        rows = owner.read_resident_requests_zero_write(self.root, now_iso=T_HOME)
        self.assertEqual(_snap(self.root), before, "读取请求必须零写")
        by_id = {row["request_id"]: row for row in rows}
        self.assertEqual(sorted(by_id), sorted([REQ_A, REQ_B]))
        for rid, title in ((REQ_A, TITLE_A), (REQ_B, TITLE_B)):
            self.assertEqual(by_id[rid]["status"], "open")
            self.assertEqual(by_id[rid]["title_cn"], title)
            self.assertEqual(by_id[rid]["private_text_copied"], False)
        # 配置里没有正文键，投影也不会凭空造一个。
        for row in rows:
            for key in ("content", "text", "body", "draft_text"):
                self.assertNotIn(key, row)

    @_POSIX_ONLY
    def test_02_invalid_config_rows_are_skipped_not_guessed(self) -> None:
        self.set_requests(
            [
                _request_row(REQ_A, TITLE_A),
                {"request_id": "bad id with spaces", "title_cn": "坏行"},
                {"request_id": REQ_B},  # 缺 title_cn
            ]
        )
        rows = owner.read_resident_requests_zero_write(self.root, now_iso=T_HOME)
        self.assertEqual([row["request_id"] for row in rows], [REQ_A])


class ExplicitAnswerTest(_RequestBase):
    """回答只能在柜台当面做；只有明确接受形成承诺。"""

    @_POSIX_ONLY
    def test_03_answer_needs_open_counter_and_accept_is_the_only_commitment(self) -> None:
        # 在家：既不能答，也不写下任何世界事实（命令锁可能建目录，但没有状态文件）。
        body = self._respond("accept", expect=409)
        self.assertEqual(body.get("reason_code"), "NOT_AT_COUNTER", body)
        self.assertFalse(
            (self.root / "world" / "v04_neighborhood_state.json").exists(),
            "被拒的回答不写世界状态",
        )
        self.assertFalse(
            (self.root / "world" / "npc_commitments_state.json").exists(),
            "被拒的回答不形成承诺",
        )

        self._walk_to_bookstore()

        # 只说想法：真实回答，但承诺 owner 里什么都没有。
        self._respond("idea_only")
        self.assertEqual(self._request()["status"], "idea_offered")
        self.assertEqual(self._commitments(), [])

        # 明确接受：形成一条 REQUESTED_WORK_DELIVERY（ACCEPTED）。
        self._respond("accept")
        row = self._request()
        self.assertEqual(row["status"], "accepted")
        self.assertEqual(row["response_kind"], "accept")
        self.assertTrue(row.get("commitment_id"))
        rows = self._commitments()
        self.assertEqual(len(rows), 1, rows)
        self.assertEqual(rows[0]["state"], "ACCEPTED")
        self.assertEqual(rows[0]["source_ref"], REQ_A)
        self.assertEqual(rows[0]["item_id"], REQ_A)

        # 同一个回答重放：不产生第二条承诺。
        replay = self._respond("accept", now_iso="2026-12-11T11:25:00+08:00")
        self.assertTrue(replay["result"]["replay"])
        self.assertEqual(len(self._commitments()), 1)
        self.assertEqual(len(self._request()["deliveries"]), 0)

        # 已经接受后改口拒绝：这是另一种回答，按名拒绝，世界不变。
        body = self._respond("decline", expect=409)
        self.assertEqual(body.get("reason_code"), "ALREADY_RESPONDED", body)
        self.assertEqual(self._request()["status"], "accepted")

    @_POSIX_ONLY
    def test_04_decline_is_a_real_answer_and_closes_nothing(self) -> None:
        self.set_requests([_request_row(REQ_B, TITLE_B)])
        self._walk_to_bookstore()
        self._respond("decline", request_id=REQ_B)
        self.assertEqual(self._request(REQ_B)["status"], "declined")
        self.assertEqual(self._commitments(), [])
        # 拒绝后再想接受：必须先有一次新的明确回答，不能静默翻案。
        body = self._respond("accept", request_id=REQ_B, expect=409)
        self.assertEqual(body.get("reason_code"), "ALREADY_RESPONDED", body)
        self.assertEqual(self._commitments(), [])


class DeliveryAndDecisionTest(_RequestBase):
    """交付只存固定版本引用；采纳才发布精确引用，暂存/拒绝都不上陈列。"""

    def _accepted(self) -> None:
        self._walk_to_bookstore()
        self._respond("accept")

    @_POSIX_ONLY
    def test_05_delivery_refuses_body_and_keeps_only_exact_ref(self) -> None:
        self._accepted()

        body = self._deliver(
            expect=400, extra={"content": PRIVATE_BODY, "draft_text": PRIVATE_BODY}
        )
        self.assertEqual(body.get("reason_code"), "INVALID_FIELDS", body)
        self.assertEqual(self._request()["deliveries"], [], "被拒的交付不落任何东西")

        self._deliver()
        row = self._request()
        self.assertEqual(row["status"], "delivered")
        self.assertEqual(len(row["deliveries"]), 1)
        delivery = row["deliveries"][0]
        self.assertEqual(delivery["artifact_id"], ARTIFACT_A)
        self.assertEqual(delivery["version_id"], VERSION_A1)
        self.assertEqual(delivery["version_number"], 1)
        self.assertEqual(delivery["status"], "pending_resident_review")
        self.assertEqual(delivery["private_text_copied"], False)
        for key in ("content", "text", "body", "draft_text", "inscribed_text"):
            self.assertNotIn(key, delivery)
        self.assertNotIn(PRIVATE_BODY, json.dumps(self._state(), ensure_ascii=False))

        # 同一个版本重试：幂等重放，不新增第二份。
        replay = self._deliver(now_iso="2026-12-11T11:31:00+08:00")
        self.assertTrue(replay["result"]["replay"])
        self.assertEqual(len(self._request()["deliveries"]), 1)

        # 已经交了一版、还没被决定时，不能再交第二版。
        body = self._deliver(
            version_id=VERSION_A2, version_number=2, expect=409,
            now_iso="2026-12-11T11:32:00+08:00",
        )
        self.assertEqual(body.get("reason_code"), "REQUEST_NOT_ACCEPTED", body)

    @_POSIX_ONLY
    def test_06_only_accept_publishes_exact_ref_and_closes_commitment(self) -> None:
        self._accepted()
        self._deliver()

        # 交付的人不能替店主做决定。
        body = self._decide("adopt", expect=403, actor_side="subject")
        self.assertEqual(body.get("reason_code"), "FORBIDDEN_ACTOR_SIDE", body)

        decided = self._decide("adopt")
        self.assertEqual(decided["result"]["decision"], "adopt")
        self.assertEqual(decided["result"]["status"], "adopted")
        self.assertTrue(decided["result"]["display_ref_published"])
        self.assertEqual(
            decided["result"]["adopted_version_ref"]["version_id"], VERSION_A1
        )

        row = self._request()
        self.assertEqual(row["status"], "adopted")
        self.assertTrue(row["adopted_delivery_id"])
        display = self._requested_display()
        self.assertEqual(len(display), 1, display)
        entry = display[0]
        self.assertEqual(entry["artifact_id"], ARTIFACT_A)
        self.assertEqual(entry["version_id"], VERSION_A1)
        self.assertEqual(entry["version_number"], 1)
        self.assertEqual(entry["request_id"], REQ_A)
        self.assertIsNone(entry["displayed_text"])
        self.assertFalse(entry["private_text_copied"])
        self.assertNotIn(PRIVATE_BODY, json.dumps(entry, ensure_ascii=False))

        rows = self._commitments()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["state"], "FULFILLED")
        self.assertEqual(rows[0]["resident_outcome"], "adopted")

        # 重放同一个决定：幂等，不复制陈列。
        again = self._decide("adopt", now_iso="2026-12-11T11:41:00+08:00")
        self.assertTrue(again["result"]["replay"])
        self.assertEqual(len(self._requested_display()), 1)
        self.assertEqual(len(self._commitments()), 1)

        # 已是最终采纳，再改成拒绝：按名拒绝。
        body = self._decide("reject", expect=409)
        self.assertEqual(body.get("reason_code"), "DELIVERY_ALREADY_DECIDED", body)
        self.assertEqual(len(self._requested_display()), 1)

    @_POSIX_ONLY
    def test_07_hold_keeps_commitment_open_and_off_display_then_adopt(self) -> None:
        self._accepted()
        self._deliver()

        held = self._decide("hold")
        self.assertEqual(held["result"]["status"], "held")
        self.assertFalse(held["result"]["display_ref_published"])
        self.assertEqual(self._requested_display(), [])
        self.assertEqual(self._request()["status"], "held")
        rows = self._commitments()
        self.assertEqual(rows[0]["state"], "ACCEPTED", "暂存不是结清")

        adopted = self._decide("adopt", now_iso="2026-12-11T11:45:00+08:00")
        self.assertEqual(adopted["result"]["status"], "adopted")
        self.assertEqual(len(self._requested_display()), 1)
        self.assertEqual(self._commitments()[0]["state"], "FULFILLED")

    @_POSIX_ONLY
    def test_08_second_request_reuses_the_same_path(self) -> None:
        self.set_requests([_request_row(REQ_A, TITLE_A), _request_row(REQ_B, TITLE_B)])
        self._walk_to_bookstore()

        # 第一个请求：接受 → 交付 → 采纳。
        self._respond("accept", request_id=REQ_A)
        self._deliver()
        self._decide("adopt")

        # 第二个请求：同一套服务，不新开任何入口。
        self._respond("accept", request_id=REQ_B, now_iso="2026-12-11T11:50:00+08:00")
        self._deliver(
            request_id=REQ_B,
            artifact_id=ARTIFACT_B,
            version_id=VERSION_B1,
            version_number=3,
            now_iso="2026-12-11T11:55:00+08:00",
        )
        self._decide(
            "adopt",
            request_id=REQ_B,
            now_iso="2026-12-11T12:00:00+08:00",
        )

        displays = [
            row
            for row in self._display_cards()
            if isinstance(row, dict) and row.get("display_kind") == "requested_work"
        ]
        self.assertEqual(len(displays), 2, displays)
        by_request = {row["request_id"]: row for row in displays}
        self.assertEqual(by_request[REQ_A]["version_id"], VERSION_A1)
        self.assertEqual(by_request[REQ_B]["version_id"], VERSION_B1)
        self.assertEqual(by_request[REQ_B]["version_number"], 3)
        self.assertEqual({row["state"] for row in self._commitments()}, {"FULFILLED"})

    @_POSIX_ONLY
    def test_09_time_passing_never_decides_for_the_resident(self) -> None:
        self._accepted()
        self._deliver()

        # 跨过原来的 24 小时窗口：时间流逝、重启、读盘都不替居民做决定。
        self._advance(T_LATER)
        row = self._request()
        self.assertEqual(row["status"], "delivered", row)
        delivery = row["deliveries"][0]
        self.assertEqual(delivery["status"], "pending_resident_review")
        self.assertIsNone(delivery.get("decision"))
        self.assertEqual(delivery["artifact_id"], ARTIFACT_A)
        self.assertEqual(delivery["version_id"], VERSION_A1)
        self.assertEqual(self._requested_display(), [], "没有 adopt 就不上陈列")
        self.assertEqual(self._commitments()[0]["state"], "ACCEPTED", "时间经过不结清承诺")
        self.assertNotIn(PRIVATE_BODY, json.dumps(self._state(), ensure_ascii=False))

        # 只有明确的 adopt 才发布这一版精确引用并结清承诺。
        adopted = self._decide("adopt", now_iso=T_LATER)
        self.assertEqual(adopted["result"]["status"], "adopted")
        self.assertEqual(
            adopted["result"]["adopted_version_ref"]["version_id"], VERSION_A1
        )
        display = self._requested_display()
        self.assertEqual(len(display), 1, display)
        self.assertEqual(display[0]["artifact_id"], ARTIFACT_A)
        self.assertEqual(display[0]["version_id"], VERSION_A1)
        self.assertEqual(self._commitments()[0]["state"], "FULFILLED")
        self.assertNotIn(PRIVATE_BODY, json.dumps(self._state(), ensure_ascii=False))


class PhoneSurfaceAndDailyChoiceTest(_RequestBase):
    """手机街区能看见并操作；日常候选把明确回答摆在她面前，不替她答。"""

    def _accepted(self) -> None:
        self._walk_to_bookstore()
        self._respond("accept")

    @_POSIX_ONLY
    def test_10_phone_view_projects_refs_and_gates_writes(self) -> None:
        self._accepted()
        self._deliver()

        code, body = read_v04_neighborhood_view(
            self.root, has_subject_capability=True, now_iso=T_DELIVER
        )
        self.assertEqual(code, 200, body)
        rows = body["data"]["public_life"]["bookstore"]["resident_requests"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["request_id"], REQ_A)
        self.assertEqual(rows[0]["status"], "delivered")
        self.assertEqual(rows[0]["deliveries"][0]["version_id"], VERSION_A1)
        self.assertFalse(rows[0]["private_text_copied"])
        self.assertNotIn(PRIVATE_BODY, json.dumps(rows, ensure_ascii=False))

        # 交付载荷允许固定版本引用，但仍然按动作白名单拒绝正文键。
        code, body = mutate_v04_neighborhood_view(
            self.root,
            {
                "action": "bookstore_service",
                "service": "deliver_requested_work",
                "request_id": REQ_A,
                "artifact_id": ARTIFACT_A,
                "version_id": VERSION_A1,
                "content": PRIVATE_BODY,
            },
            actor_side="subject",
            now_iso=T_DELIVER,
        )
        self.assertEqual(code, 400, body)
        self.assertEqual(body["reason_code"], "INVALID_FIELDS")

        # artifact_id 的豁免只给交付；普通书架动作仍然拒绝。
        code, body = mutate_v04_neighborhood_view(
            self.root,
            {
                "action": "bookstore_service",
                "service": "browse_book",
                "book_id": "book_botanical_plates",
                "artifact_id": ARTIFACT_A,
            },
            actor_side="subject",
            now_iso=T_DELIVER,
        )
        self.assertEqual(code, 400, body)
        self.assertEqual(body["reason_code"], "INVALID_FIELDS")

        # 店主视角可以决定，但她本人不能替店主决定。
        code, body = mutate_v04_neighborhood_view(
            self.root,
            {
                "action": "bookstore_service",
                "service": "decide_requested_delivery",
                "request_id": REQ_A,
                "decision": "adopt",
            },
            actor_side="subject",
            now_iso=T_DECIDE,
        )
        self.assertEqual(code, 403, body)
        code, body = mutate_v04_neighborhood_view(
            self.root,
            {
                "action": "bookstore_service",
                "service": "decide_requested_delivery",
                "request_id": REQ_A,
                "decision": "adopt",
            },
            actor_side="partner",
            now_iso=T_DECIDE,
        )
        self.assertEqual(code, 200, body)
        self.assertEqual(body["result"]["status"], "adopted")
        self.assertEqual(body["result"]["adopted_version_ref"]["version_id"], VERSION_A1)

    def _write_tray(self) -> None:
        tray = {
            "schema_version": 1,
            "revision": 1,
            "updated_at": T_ANSWER,
            "tray": {
                "images": [],
                "materials": [],
                "work": {
                    "artifact_id": ARTIFACT_A,
                    "baseline_version_id": VERSION_A1,
                    "baseline_version_number": 1,
                    "added_at": T_ANSWER,
                },
                "note": "写了一半的秋天说明卡",
            },
        }
        (self.root / "phone" / "workbench_tray.json").write_text(
            json.dumps(tray, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )

    @staticmethod
    def _descs(collected: dict[str, Any], family: str) -> list[dict[str, Any]]:
        return [
            dict(desc)
            for desc in (collected.get("descriptors") or {}).values()
            if isinstance(desc, dict) and desc.get("action_family") == family
        ]

    @_POSIX_ONLY
    def test_11_counter_offers_explicit_answers_and_delivery_from_real_tray(self) -> None:
        self._walk_to_bookstore()

        before = _snap(self.root)
        collected = loop_bridge.collect_v02_v03_loop_candidates(
            self.root, now_iso=T_ANSWER
        )
        self.assertEqual(_snap(self.root), before, "候选采集必须零写")
        answers = self._descs(collected, "respond_to_resident_request")
        self.assertEqual(
            sorted(desc["v04_payload"]["response"] for desc in answers),
            ["accept", "decline", "idea_only"],
        )
        for desc in answers:
            self.assertEqual(desc["v04_payload"]["request_id"], REQ_A)
            self.assertFalse(desc["requires_outing"])
            self.assertNotIn("已答应", desc["title"])
            self.assertNotIn("已经接", desc["title"])

        # 选中的是「明确接受」那一条：走真实结算才形成承诺。
        accept_desc = next(
            desc for desc in answers if desc["v04_payload"]["response"] == "accept"
        )
        event = loop_bridge.v02_v03_round_event_for_selected_candidate(
            collected, accept_desc["source_ref"], now_iso=T_ANSWER
        )
        self.assertIsNotNone(event)
        settled = loop_bridge.settle_v02_v03_round_consequences(
            self.root, event, now_iso=T_ANSWER
        )
        self.assertTrue(settled.get("ok"), settled)
        self.assertEqual(self._request()["status"], "accepted")
        self.assertEqual(len(self._commitments()), 1)

        # 接受后、工作台有真实 head 版本：出现一条把这一版交给柜台的机会。
        self._write_tray()
        collected2 = loop_bridge.collect_v02_v03_loop_candidates(
            self.root, now_iso=T_DELIVER
        )
        deliveries = self._descs(collected2, "deliver_requested_work")
        self.assertEqual(len(deliveries), 1, deliveries)
        payload = deliveries[0]["v04_payload"]
        self.assertEqual(payload["artifact_id"], ARTIFACT_A)
        self.assertEqual(payload["version_id"], VERSION_A1)
        self.assertEqual(payload["version_number"], 1)

        event2 = loop_bridge.v02_v03_round_event_for_selected_candidate(
            collected2, deliveries[0]["source_ref"], now_iso=T_DELIVER
        )
        settled2 = loop_bridge.settle_v02_v03_round_consequences(
            self.root, event2, now_iso=T_DELIVER
        )
        self.assertTrue(settled2.get("ok"), settled2)
        self.assertEqual(self._request()["status"], "delivered")
        self.assertEqual(
            self._request()["deliveries"][0]["version_id"], VERSION_A1
        )

    @_POSIX_ONLY
    def test_12_away_from_counter_only_offers_a_walk_to_hear_it(self) -> None:
        # 世界先存在（和真实的一天一样）；人在家，请求还开着。
        self._call({"action": "set_local_weather", "weather": "clear"}, now_iso=T_HOME)
        collected = loop_bridge.collect_v02_v03_loop_candidates(
            self.root, now_iso=T_HOME
        )
        self.assertEqual(self._descs(collected, "respond_to_resident_request"), [])
        visits = self._descs(collected, "visit_resident_request")
        self.assertEqual(len(visits), 1, visits)
        self.assertTrue(visits[0]["requires_outing"])
        self.assertEqual(self._commitments(), [])

    @_POSIX_ONLY
    def test_13_closed_shop_offers_no_answer(self) -> None:
        self.set_requests([_request_row(REQ_A, TITLE_A)])
        # 20:00 已经闭店：即使站在书店，也没有回答/交付的机会。
        self._call(
            {"action": "start_journey", "target_place": "bookstore"},
            now_iso="2026-12-11T19:30:00+08:00",
        )
        self._call(
            {"action": "advance_or_turnback_journey", "operation": "advance"},
            now_iso="2026-12-11T19:50:00+08:00",
        )
        collected = loop_bridge.collect_v02_v03_loop_candidates(
            self.root, now_iso="2026-12-11T20:00:00+08:00"
        )
        self.assertEqual(self._descs(collected, "respond_to_resident_request"), [])
        self.assertEqual(self._descs(collected, "deliver_requested_work"), [])
        self.assertEqual(self._descs(collected, "visit_resident_request"), [])


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
