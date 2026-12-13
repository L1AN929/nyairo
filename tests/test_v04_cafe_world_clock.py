#!/usr/bin/env python3
"""纯投影回归：咖啡店按街区当地时间排班，两种写法各按各的意思读。

背景见 ``.agents/notes/implemented/bug-fix/2026-12-09-cafe-world-clock.md``。

交进 ``project_second_resident_zero_write`` / ``interact_cafe_resident`` 的「此刻」有两种写法，
语义不同，本文件就是钉住这两条：

1. **不带偏移**（``2026-12-09T07:30:00``）＝ 街区墙钟上的 07:30。改动前（HEAD）就是这么读的，
   现在必须逐边界读回同一份结果，连 ``current_phase_started_at`` 的 ``+08:00`` 写法都不许漂。
   07:30 / 09:30 / 13:30 / 16:30 / 19:30 五个边界覆盖打烊、四个班次和营业窗口两侧。
2. **带偏移**（``Z`` / ``+09:00`` / ``+08:00``）＝ 一个绝对瞬间，换算到街区当地时钟再排班。
   于是 ``07:30+08:00``（＝``23:30Z``）必须读成 ``08:30+09:00`` 那份早间烘焙，而不是墙钟 07:30。
   调用方自己 aware 的 ``datetime(tzinfo=DEFAULT_TZ)`` 与无参时的真实时钟兜底
   ``datetime.now(DEFAULT_TZ)`` 同属这一类（绝对瞬间）：判定靠解析器给真正 naive 输入挂的
   私有等值标记，不靠 ``tzinfo is DEFAULT_TZ``，否则这两者会被误当墙钟。

第 2 条正是这条 bug 原来的病根：日常环交的是 UTC ISO，以前直接拿偏移墙钟当当地小时读。
第 1 条是修第 2 条时不许碾掉的既有语义——两者必须同时成立。

不新造读口、不起 World 服务、不常驻进程——纯投影 + 一条受控 owner 动作回执，Windows 与 WSL 都能跑。
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from collections.abc import Mapping
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
for entry in (
    str(ROOT),
    str(ROOT / "components"),
    str(ROOT / "components" / "life" / "scripts"),
    str(ROOT / "components" / "world" / "scripts"),
):
    if entry not in sys.path:
        sys.path.insert(0, entry)

import v04_neighborhood_living as nb  # noqa: E402

PUBLIC_RUMOR = {
    "rumor_id": "rumor_cafe_riverside_steps",
    "source_resident_id": "saeki_aoi",
    "source_name": "佐伯葵",
    "route_id": "riverside_steps",
    "claim_cn": "听说街角往河边的石阶傍晚风有点急",
    "heard_at": "2026-12-09T09:00:00+09:00",
    "epistemic_status": "hearsay_unverified",
    "verified_firsthand": False,
}

#: 无偏移墙钟 -> 改动前（HEAD）逐边界核对过的旧结果。
#: ``open_window`` 是 08:00-18:00，所以 07:30 与 19:30 门关着，但 19:30 仍在傍晚收尾班次里。
NAIVE_WALL_CLOCK = {
    "07:30": {
        "is_open_now": False,
        "at_counter": False,
        "current_phase": "closed_rest",
        "current_phase_started_at": "2026-12-09T05:00:00+08:00",
    },
    "09:30": {
        "is_open_now": True,
        "at_counter": True,
        "current_phase": "morning_roast",
        "current_phase_started_at": "2026-12-09T08:00:00+08:00",
    },
    "13:30": {
        "is_open_now": True,
        "at_counter": True,
        "current_phase": "counter_pour_over",
        "current_phase_started_at": "2026-12-09T11:00:00+08:00",
    },
    "16:30": {
        "is_open_now": True,
        "at_counter": False,
        "current_phase": "stepped_out_errand",
        "current_phase_started_at": "2026-12-09T14:00:00+08:00",
    },
    "19:30": {
        "is_open_now": False,
        "at_counter": True,
        "current_phase": "evening_cleanup",
        "current_phase_started_at": "2026-12-09T17:00:00+08:00",
    },
}

#: 当地（Asia/Tokyo）时刻 -> 同一瞬间的 UTC 写法。2026-12-09 是周三，咖啡屋营业日为工作日。
JST_TO_UTC = {
    "09:30": ("2026-12-09T09:30:00+09:00", "2026-12-09T00:30:00Z"),
    "15:30": ("2026-12-09T15:30:00+09:00", "2026-12-09T06:30:00Z"),
    "17:30": ("2026-12-09T17:30:00+09:00", "2026-12-09T08:30:00Z"),
    "23:30": ("2026-12-09T23:30:00+09:00", "2026-12-09T14:30:00Z"),
}

#: 当地时钟应当读到的班次（与 ``CAFE_RESIDENT_PHASES`` / 营业窗口 08:00-18:00 对应）。
EXPECTED = {
    "09:30": {"is_open_now": True, "at_counter": True, "current_phase": "morning_roast"},
    "15:30": {"is_open_now": True, "at_counter": False, "current_phase": "stepped_out_errand"},
    "17:30": {"is_open_now": True, "at_counter": True, "current_phase": "evening_cleanup"},
    "23:30": {"is_open_now": False, "at_counter": False, "current_phase": "closed_rest"},
}

VERDICT_KEYS = ("is_open_now", "at_counter", "current_phase")


class _FrozenDateTime(datetime):
    """A ``datetime`` whose ``now`` is pinned, everything else inherited unchanged.

    Used to prove the no-input / no-clock-file fallback of ``resolve_now_readonly`` — a real
    ``datetime.now(DEFAULT_TZ)`` — reads the same roster as that instant spelled as UTC, instead
    of being mis-taken for a wall-clock reading like the previous ``tzinfo is DEFAULT_TZ`` guess.
    """

    frozen: "datetime | None" = None

    @classmethod
    def now(cls, tz=None):  # noqa: D401 - mirrors datetime.now
        base = cls.frozen
        if base is None:
            raise AssertionError("frozen instant not set")
        return base.astimezone(tz) if tz is not None else base.replace(tzinfo=None)


def _seed(root: Path) -> Path:
    """A real, isolated v04 instance written once; every read below is zero-write."""

    state = nb.default_state()
    state["public_life"].setdefault("cafe_resident", {})["heard_rumors"] = [dict(PUBLIC_RUMOR)]
    path = root / "world" / "v04_neighborhood_state.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
    return root


def _verdict(root: Path, now_iso) -> dict:
    projection = nb.project_second_resident_zero_write(root, now_iso=now_iso)
    return {key: projection.get(key) for key in VERDICT_KEYS}


def _full_verdict(root: Path, now_iso: str) -> dict:
    projection = nb.project_second_resident_zero_write(root, now_iso=now_iso)
    return {key: projection.get(key) for key in VERDICT_KEYS + ("current_phase_started_at",)}


def _owner_receipt(root: Path, now_iso: str) -> tuple[str, dict, tuple]:
    """Ask the real café action for the owner's own verdict; return it with the projection."""

    status, result, projected = nb.apply_v04_neighborhood_command(
        root,
        {"action": "interact_cafe_resident", "operation": "check_neighbor_schedule"},
        actor_side="subject",
        now_iso=now_iso,
    )
    outer = projected.get("data") if isinstance(projected.get("data"), Mapping) else projected
    cafe = [
        row
        for row in (outer.get("independent_residents") or [])
        if isinstance(row, Mapping) and row.get("resident_id") == nb.CAFE_RESIDENT_ID
    ]
    projected_verdict = (
        tuple(cafe[0].get(key) for key in VERDICT_KEYS) if cafe else None
    )
    return status, result, projected_verdict


class CafeWorldClockTest(unittest.TestCase):
    def setUp(self) -> None:
        # ``enterContext`` 立刻注册清理：后面若 setUp 自己失败，临时目录也不会漏。
        self.root = _seed(Path(self.enterContext(tempfile.TemporaryDirectory(
            prefix="cafe-world-clock-"))))

    def test_naive_wall_clock_keeps_pre_change_schedule(self) -> None:
        """无偏移输入＝街区墙钟：逐边界读回改动前的结果，派生时间戳也不许漂。"""

        for label, expected in NAIVE_WALL_CLOCK.items():
            with self.subTest(naive=label):
                got = _full_verdict(self.root, "2026-12-09T%s:00" % label)
                self.assertEqual(got, expected, "naive %s must keep its pre-change verdict" % label)
                print("naive %s -> %s" % (label, got))

    def test_explicit_offset_is_an_absolute_instant(self) -> None:
        """显式偏移＝绝对瞬间：07:30+08:00（=23:30Z）与 08:30 JST 同一份班次，且不同于墙钟 07:30。"""

        plus08 = _verdict(self.root, "2026-12-09T07:30:00+08:00")
        jst = _verdict(self.root, "2026-12-09T08:30:00+09:00")
        utc = _verdict(self.root, "2026-12-08T23:30:00Z")
        naive = _verdict(self.root, "2026-12-09T07:30:00")

        self.assertEqual(plus08, jst, "07:30+08:00 is the same instant as 08:30+09:00")
        self.assertEqual(plus08, utc, "07:30+08:00 is the same instant as 23:30Z the day before")
        self.assertEqual(
            plus08,
            {"is_open_now": True, "at_counter": True, "current_phase": "morning_roast"},
            "that instant is the morning roast, on the neighborhood clock",
        )
        # 显式偏移不许被「修 naive」顺手抹成墙钟读法。
        self.assertNotEqual(plus08, naive, "an explicit +08:00 is not the naive wall clock")
        self.assertEqual(naive["current_phase"], "closed_rest")
        print("07:30+08:00=%s 08:30+09:00=%s naive 07:30=%s" % (plus08, jst, naive))

    def test_aware_datetime_with_public_tz_is_an_instant(self) -> None:
        """A caller's own ``datetime(tzinfo=DEFAULT_TZ)`` is an absolute instant, not a wall clock.

        上一版靠 ``tzinfo is DEFAULT_TZ`` 猜「这是无偏移旧输入」，会把合法 aware 的
        ``datetime(tzinfo=DEFAULT_TZ)`` 也当成墙钟。边界对照：``07:30+08:00``（=``23:30Z``）必须是
        当地 ``08:30`` 的早间烘焙，而不是墙钟 ``07:30`` 的打烊。
        """

        aware = _verdict(self.root, datetime(2026, 12, 9, 7, 30, tzinfo=nb.DEFAULT_TZ))
        plus08 = _verdict(self.root, "2026-12-09T07:30:00+08:00")
        naive = _verdict(self.root, "2026-12-09T07:30:00")

        self.assertEqual(aware, plus08, "aware datetime(DEFAULT_TZ) reads like the +08:00 string")
        self.assertEqual(
            aware,
            {"is_open_now": True, "at_counter": True, "current_phase": "morning_roast"},
        )
        self.assertNotEqual(aware, naive, "an aware DEFAULT_TZ datetime is not the naive wall clock")
        print("aware+DEFAULT_TZ 07:30 -> %s  naive 07:30 -> %s" % (aware, naive))

    def test_no_input_falls_back_to_the_real_clock_as_an_instant(self) -> None:
        """无 ``now_iso`` 且无时钟文件：``datetime.now(DEFAULT_TZ)`` 兜底是绝对瞬间，与其 UTC 同判。"""

        # 没有 fastday/fastday_clock.json：``resolve_now_readonly`` 会走真实时钟兜底。
        self.assertFalse((self.root / "fastday" / "fastday_clock.json").exists())
        _FrozenDateTime.frozen = datetime(2026, 12, 9, 15, 30, tzinfo=timezone(timedelta(hours=9)))
        try:
            with mock.patch.object(nb, "datetime", _FrozenDateTime):
                projection = nb.project_second_resident_zero_write(self.root)
        finally:
            _FrozenDateTime.frozen = None
        no_input = {key: projection.get(key) for key in VERDICT_KEYS}

        utc_twin = _verdict(self.root, "2026-12-09T06:30:00Z")       # == 15:30 JST
        local_spelling = _verdict(self.root, "2026-12-09T15:30:00+09:00")
        self.assertEqual(no_input, utc_twin, "the real clock must read like its UTC twin")
        self.assertEqual(no_input, local_spelling, "…and like its local spelling")
        self.assertEqual(no_input, EXPECTED["15:30"], "15:30 JST is the stepped-out errand")
        print("no-input clock -> %s  utc 06:30Z -> %s" % (no_input, utc_twin))

    def test_local_and_utc_spellings_read_the_same_roster(self) -> None:
        for label, (jst, utc) in JST_TO_UTC.items():
            with self.subTest(local=label):
                local = _verdict(self.root, jst)
                same_moment_utc = _verdict(self.root, utc)
                self.assertEqual(local, same_moment_utc,
                                 "%s: same instant must read the same roster" % label)
                self.assertEqual(local, EXPECTED[label],
                                 "%s: local clock roster" % label)
                print("cafe %s local=%s utc=%s" % (label, local, same_moment_utc))

    def test_cross_date_instant_uses_local_day(self) -> None:
        """UTC 落在 12-09、当地已经是 12-10 的瞬间，按当地日读成深夜打烊。"""

        utc = "2026-12-09T15:30:00Z"          # == 2026-12-10T00:30:00+09:00
        local = "2026-12-10T00:30:00+09:00"
        from_utc = _verdict(self.root, utc)
        from_local = _verdict(self.root, local)
        self.assertEqual(from_utc, from_local)
        self.assertEqual(from_utc["current_phase"], "closed_rest")
        self.assertFalse(from_utc["is_open_now"])

    def test_owner_receipt_matches_the_projection(self) -> None:
        """受控 owner 回执对照：正式咖啡店动作给的忙闲，与零写投影、与投影本体三边一致。

        动作入口内部会先把 `now_dt` 序列化成 ``observed_at`` 再重投影；这一步若把「无偏移墙钟」
        写成 ``+08:00`` 再解析回来，回执和投影就会分家。两个写法各走一遍。
        """

        for now_iso, expected in (
            ("2026-12-09T07:30:00", NAIVE_WALL_CLOCK["07:30"]),
            ("2026-12-09T07:30:00+08:00",
             {"is_open_now": True, "at_counter": True, "current_phase": "morning_roast"}),
        ):
            with self.subTest(now_iso=now_iso):
                status, result, projected_verdict = _owner_receipt(self.root, now_iso)
                self.assertEqual(status, "applied", "the café action must actually apply")
                receipt = tuple(result.get(key) for key in VERDICT_KEYS)
                expected_verdict = tuple(expected[key] for key in VERDICT_KEYS)
                self.assertEqual(receipt, expected_verdict, "owner receipt verdict")
                self.assertEqual(projected_verdict, expected_verdict,
                                 "the projection the action returns must agree with its receipt")
                self.assertEqual(receipt, tuple(_verdict(self.root, now_iso)[key]
                                                for key in VERDICT_KEYS),
                                 "receipt must agree with the zero-write projection")
                print("action %s receipt=%s projected=%s" % (now_iso, receipt, projected_verdict))

    def test_reads_stay_zero_write(self) -> None:
        path = self.root / "world" / "v04_neighborhood_state.json"
        before = path.read_text(encoding="utf-8")
        _verdict(self.root, JST_TO_UTC["15:30"][0])
        _verdict(self.root, JST_TO_UTC["15:30"][1])
        _verdict(self.root, "2026-12-09T07:30:00")
        self.assertEqual(path.read_text(encoding="utf-8"), before,
                         "projection must not write the instance")


if __name__ == "__main__":
    unittest.main()
