#!/usr/bin/env python3
"""她的晨间便签：睡前给自己留一句，翌日的普通入口里接着做、暂不做或划掉。

0.2《千代的生活设计》「床头的一句便签」与 0.4 第 45/49 篇的睡后重新进入。这里证明的
不是伙伴写给她的一张纸，而是她**给自己明天**留的一条私人备忘；权威只有一个：
``life_future_items.FutureItems``（``life_future_items.json``）。它是一条普通的私人
数字便签——一条有时间、有标题、可取消/改期的「以后」事项——不是真实的床头纸，也不是
伴侣的纸条，本用例不会造出任何纸面物件。

整条链只走仓库里已经存在的正式入口：

* 睡前写：``PhoneService.desk_tomorrow_write``（``POST /api/phone/desk/tomorrow`` 背后的
  同一个方法），带 ``propose`` 只是把她的标题和到期时刻交给既有 ``FutureItems``；
* 翌日重入：``collect_v02_v03_loop_candidates`` 的普通候选
  （``follow_tomorrow_note``），不选就不是执行，选中才按既有结算关闭；
* 划掉/改天：同一个 ``desk_tomorrow_write`` 的 ``cancel`` / ``reschedule``。

断电重开只意味着同一份磁盘存档被重新读：同一意图再写不会多一条，重复收集不会多一次，
同一 Decision 重放命中后果账本。没有提醒推送、计数器或「你昨天答应我」这种补写。

Run:
    python -B -m unittest tests.test_her_own_morning_note -v
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for _entry in (
    str(ROOT),
    str(ROOT / "components"),
    str(ROOT / "components" / "life" / "scripts"),
    str(ROOT / "components" / "world" / "scripts"),
    str(ROOT / "components" / "phone"),
    str(ROOT / "tests"),
):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

import life_future_items as lfi  # noqa: E402
import v02_v03_daily_loop_bridge as bridge  # noqa: E402
from components.phone import desk_presence_view as desk  # noqa: E402
from components.phone import service as phone_service  # noqa: E402

#: 睡前写、翌日到期、晨间重入各一个业务时刻；全部注入，不读墙钟。
BEDTIME = "2026-11-15T22:40:00+08:00"
MORNING = "2026-11-16T07:40:00+08:00"
DUE = "2026-11-16T07:30:00+08:00"
LATER_DUE = "2026-11-18T07:30:00+08:00"
LATER_MORNING = "2026-11-18T07:40:00+08:00"
NOTE_TITLE = "明早给窗台的薄荷换水，再把没写完的信写完"


class _DeskEntry(phone_service.PhoneService):
    """The existing tomorrow-note write method, pointed at an isolated role root.

    The production state root normally comes from the phone's nested Life instance; here the
    fixture is a bare temp role directory, so only that resolution is pinned.  The write itself
    is the real ``desk_tomorrow_write`` the phone server calls after CSRF + local capability.
    """

    def __init__(self, root: Path) -> None:
        super().__init__(
            {
                "root": str(root),
                "subject": "subject:her-own-morning-note",
                "world_home": str(root / "world"),
                "supply_socket": "unused",
                "private_items_artifact_id": "artifact:unused",
                "artifact_grant_id": "grant:unused",
                "workspace_id": "workspace:unused",
            }
        )
        self._role_root = Path(root)

    def _today_state_root(self):  # noqa: D401 - the one fixture seam
        return self._role_root

    # -- thin assertions so a failure shows the real envelope --------------------------
    def propose(self, title: str, *, due_at: str) -> dict:
        result = self.desk_tomorrow_write(action="propose", title=title, due_at=due_at)
        self._ok(result, "propose")
        return result

    def cancel(self, item_ref: str, *, reason: str) -> dict:
        result = self.desk_tomorrow_write(action="cancel", item_ref=item_ref, reason=reason)
        self._ok(result, "cancel")
        return result

    def reschedule(self, item_ref: str, *, due_at: str) -> dict:
        result = self.desk_tomorrow_write(action="reschedule", item_ref=item_ref, due_at=due_at)
        self._ok(result, "reschedule")
        return result

    def _ok(self, result: dict, action: str) -> None:
        if result.get("status") not in (phone_service.STATUS_OK, phone_service.STATUS_ALREADY):
            raise AssertionError(
                "%s refused: %s" % (action, json.dumps(result, ensure_ascii=False)[:600])
            )


class HerOwnMorningNoteTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="her-own-morning-note-")
        self.root = Path(self._tmp.name)
        (self.root / "phone").mkdir()
        self.desk = _DeskEntry(self.root)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    # -- helpers ---------------------------------------------------------------------
    def store(self) -> lfi.FutureItems:
        return lfi.FutureItems(self.root)

    def note_candidates(self, now_iso: str) -> list[dict]:
        collected = bridge.collect_v02_v03_loop_candidates(self.root, now_iso=now_iso)
        return [
            dict(desc)
            for desc in (collected.get("descriptors") or {}).values()
            if isinstance(desc, dict)
            and str(desc.get("source_ref") or "").startswith("fitem:")
        ]

    def settle(self, now_iso: str, decision_id: str) -> tuple[dict, dict]:
        collected = bridge.collect_v02_v03_loop_candidates(self.root, now_iso=now_iso)
        refs = [
            str(desc.get("source_ref"))
            for desc in (collected.get("descriptors") or {}).values()
            if isinstance(desc, dict)
            and str(desc.get("source_ref") or "").startswith("fitem:")
        ]
        self.assertEqual(len(refs), 1, refs)
        event = bridge.v02_v03_round_event_for_selected_candidate(
            collected, refs[0], decision_id=decision_id
        )
        self.assertIsInstance(event, dict)
        settled = bridge.settle_v02_v03_round_consequences(
            self.root, event, now_iso=now_iso
        )
        return event, settled

    # -- 1. bedtime: she leaves one private digital memo, no paper ------------------
    def test_bedtime_note_is_her_own_private_digital_memo(self) -> None:
        proposed = self.desk.propose(NOTE_TITLE, due_at=DUE)
        item_ref = proposed["data"]["item_ref"]
        self.assertTrue(proposed["data"]["created"])

        # One authority: the same life_future_items.json the desk/cycle already use.
        # There is no second desk note store and no physical paper object.
        self.assertTrue((self.root / lfi.STATE_FILENAME).is_file())
        self.assertFalse((self.root / "phone" / "desk_tomorrow_note.json").exists())
        self.assertFalse((self.root / "world" / "v08_matter_space.json").exists())
        item = self.store().get(item_ref)
        self.assertEqual(item.status, "OPEN")
        self.assertEqual(item.title, NOTE_TITLE)

        # It is private by default, and only her own view returns the words.  This is an
        # ordinary private digital memo, not a bedside paper the partner can walk up and read.
        row = item.to_dict()
        partner_row = desk.tomorrow_row(row, with_title=False)
        self.assertTrue(partner_row["title_withheld"])
        self.assertNotIn("title", partner_row)
        subject_row = desk.tomorrow_row(row, with_title=True)
        self.assertFalse(subject_row["title_withheld"])
        self.assertEqual(subject_row["title"], NOTE_TITLE)
        self.assertTrue(subject_row["private_text_included"])

        # Power loss and reopen is just re-reading the same disk: writing the same intent
        # again creates nothing new, and one fresh store still sees exactly one memo.
        replay = self.desk.propose(NOTE_TITLE, due_at=DUE)
        self.assertFalse(replay["data"]["created"])
        self.assertEqual(replay["data"]["item_ref"], item_ref)
        self.assertEqual(len(self.store().items()), 1)

        # The night she writes it, the ordinary entry already carries the same single
        # scheduled offer -- it is not a push, and it executes nothing by itself.
        night = self.note_candidates(BEDTIME)
        self.assertEqual(len(night), 1, night)
        self.assertEqual(night[0]["action_family"], "follow_tomorrow_note")
        self.assertFalse(night[0]["due_now"])
        still_open = self.store().get(item_ref)
        self.assertEqual(still_open.status, "OPEN")
        self.assertEqual(still_open.times_considered, 0)
        self.assertEqual(still_open.revision, 1)

    # -- 2. morning: leave it, then carry it on --------------------------------------
    def test_morning_reentry_can_wait_or_be_carried_on(self) -> None:
        item_ref = self.desk.propose(NOTE_TITLE, due_at=DUE)["data"]["item_ref"]

        morning = self.note_candidates(MORNING)
        self.assertEqual(len(morning), 1, morning)
        self.assertTrue(morning[0]["due_now"])

        # Not choosing it is not a debt: the same offer simply remains, and nothing was
        # written or counted as a miss.
        again = self.note_candidates(MORNING)
        self.assertEqual(len(again), 1, again)
        waiting = self.store().get(item_ref)
        self.assertEqual(waiting.status, "OPEN")
        self.assertEqual(waiting.times_considered, 0)
        self.assertEqual(waiting.revision, 1)

        # Carrying on is one real choice through the existing ordinary entry; the note
        # closes as followed up, and a replay is the same consequence, not a second one.
        event, settled = self.settle(MORNING, "morning-carry-on")
        self.assertEqual(settled["status"], "APPLIED", settled)
        self.assertIn("life_future_items", settled["slices_updated"])
        self.assertEqual(settled.get("llm_calls", 0), 0)
        self.assertEqual(self.store().get(item_ref).status, "DONE")
        self.assertEqual(self.note_candidates(MORNING), [])

        replay = bridge.settle_v02_v03_round_consequences(
            self.root, event, now_iso=MORNING
        )
        self.assertTrue(replay.get("already_applied"), replay)
        self.assertEqual(self.store().get(item_ref).status, "DONE")

    # -- 3. no note tonight, no "you promised me yesterday" tomorrow -----------------
    def test_no_note_tonight_means_no_morning_promise(self) -> None:
        self.assertEqual(self.note_candidates(MORNING), [])
        self.assertEqual(self.store().items(), [])
        # Nothing was invented to fill the morning: no item, no candidate, no paper.
        self.assertFalse((self.root / "phone" / "desk_tomorrow_note.json").exists())
        self.assertFalse((self.root / "world" / "v08_matter_space.json").exists())

    # -- 4. a changed day: cross it out instead of replaying it ----------------------
    def test_changed_day_crosses_the_note_out_instead_of_replaying_it(self) -> None:
        item_ref = self.desk.propose("下午去河边", due_at=DUE)["data"]["item_ref"]

        morning = self.note_candidates(MORNING)
        self.assertEqual(len(morning), 1, morning)
        # Merely being offered runs nothing: the note is still open and no Activity,
        # meal or paper appears from the words.
        self.assertEqual(self.store().get(item_ref).status, "OPEN")
        self.assertFalse((self.root / "world" / "v08_matter_space.json").exists())

        # Capture the offer she had this morning, then change the day.
        captured = bridge.collect_v02_v03_loop_candidates(self.root, now_iso=MORNING)
        stale_event = bridge.v02_v03_round_event_for_selected_candidate(
            captured, item_ref, decision_id="stale-after-cancel"
        )
        self.assertIsInstance(stale_event, dict)

        # The afternoon plan changed, so she crosses the note out; it is cancelled,
        # not completed and not replayed by the old offer.
        self.desk.cancel(item_ref, reason="邀约取消了")
        self.assertEqual(self.store().get(item_ref).status, "CANCELLED")
        self.assertEqual(self.note_candidates(MORNING), [])

        # A stale captured offer cannot resurrect, force or complete the old note.
        stale = bridge.settle_v02_v03_round_consequences(
            self.root, stale_event, now_iso=MORNING
        )
        self.assertEqual(stale.get("status"), "APPLIED", stale)
        self.assertEqual(stale.get("llm_calls", 0), 0)
        self.assertEqual(self.store().get(item_ref).status, "CANCELLED")
        self.assertEqual(self.note_candidates(MORNING), [])
        self.assertFalse((self.root / "world" / "v08_matter_space.json").exists())

    # -- 5. not now can be a real reschedule, keeping it without completing ----------
    def test_not_now_moves_the_note_without_completing_it(self) -> None:
        item_ref = self.desk.propose(NOTE_TITLE, due_at=DUE)["data"]["item_ref"]
        self.desk.reschedule(item_ref, due_at=LATER_DUE)
        self.assertEqual(self.store().get(item_ref).status, "OPEN")
        # Not offered on the changed morning; the same note is offered again when its
        # own new morning arrives.  Nothing was completed on her behalf.
        self.assertEqual(self.note_candidates(MORNING), [])
        later = self.note_candidates(LATER_MORNING)
        self.assertEqual(len(later), 1, later)
        self.assertTrue(later[0]["due_now"])
        self.assertEqual(self.store().get(item_ref).status, "OPEN")


if __name__ == "__main__":
    unittest.main()
