#!/usr/bin/env python3
"""0.3 第 23 篇 / 0.4 第 39、41 篇：听见真实的街声，然后决定去不去。

上一单 ``hear-without-seeing`` 只证明"隔墙可听、现场才可见"，世界位置是快照夹具，
也停在手机感知。这一单接一段**真的街区日常选择**：

* 用真实 ``examples/worlds/daily_neighborhood_v1`` 包、真实 ``world_ambient_events``
  投影、真实 ``world_daily_opportunities`` 可达地点，以及真实的
  ``WorldMoveOpportunityProvider`` + 真实 World gateway/计时出行；
* 作者在 v2 包里声明过 ``audible`` 的事件，才可能成为"已经存在的那条 MOVE 候选"的
  **一条有范围的理由**（``sound_reason`` / ``reason_hint_cn``），不新增候选、不评分、
  不弹窗、不强制出门；
* 未声明的 v2 事件、"邻处传来无法分辨内容的环境声"兜底、``audible: false`` 的
  纯视觉事实，都不构成具体可追的声源；
* 出发前的理由只用声明过的听觉文本；到达后重新观察，只拿到当地此刻允许的事实；
  如果事件在路上结束，走到时就是没看见，不回放，也不写成亲历。

**哪些是真实系统结果**：世界包事件投影、可达性/步行秒数、World gateway 的 MOVE/
出发/到达、World 状态里的当前位置、``observe_world`` 的本地环境事实。
**哪些是选择器和测试时钟**：``Clock`` 的注入时刻（同一个时刻给 catalog、ambient 和
Life 回合），以及测试里的确定性选择器（它只读候选和 provider 已投影的
``sound_reason``，不写世界、不直接改位置）。测试不访问用户档案、不调付费模型。

需要 POSIX（世界写锁用 fcntl）；原生 Windows 自动跳过。
"""

from __future__ import annotations

import sys
import unittest
from collections.abc import Mapping
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for entry in (str(ROOT), str(ROOT / "components"),
              str(ROOT / "components" / "life" / "scripts"),
              str(ROOT / "components" / "world" / "scripts"),
              str(ROOT / "components" / "world" / "service"),
              str(ROOT / "components" / "world" / "service" / "bridge"),
              str(ROOT / "components" / "supply"), str(ROOT / "tests")):
    if entry not in sys.path:
        sys.path.insert(0, entry)

from test_one_day_life import posix_only  # noqa: E402
from test_world_daily_life_continuous import EpisodeFixture, JST  # noqa: E402

import world_ambient_events as wae  # noqa: E402
import world_daily_opportunities as wdo  # noqa: E402
import world_runtime_data as wrd  # noqa: E402

PLACE_PREFIX = "place:"


def _local(iso: str) -> datetime:
    return datetime.fromisoformat(str(iso).replace("Z", "+00:00")).astimezone(JST)


@posix_only
class ChooseToFollowActualSoundTest(EpisodeFixture):
    """One real neighbourhood choice: hear a street sound, go or stay."""

    def setUp(self) -> None:
        super().setUp()
        # ``prepare`` ships the ambient feature off.  Turn it on for the provider's own
        # read-only environment copy; this is a feature flag, not a World write.
        self.provider.environment["CHIYO_WORLD_AMBIENT_EVENTS_ENABLED"] = "1"
        self.env = dict(self.provider.environment)
        self.assertEqual(self.current_place(), "home")

    # -- real package facts (no hand-written event) ------------------------------

    def _events_on(self, day) -> list[dict]:
        world = wrd.active_world(self.env)
        return wae.materialize_ambient_events(
            day, timezone_name=world.timezone_name, environment=self.env)

    def _reachable(self, moment: datetime) -> dict[str, int]:
        """``{place_id: walk_seconds}`` from the World's own read-only catalog."""

        catalog = wdo.location_opportunity_catalog(
            self.env, moment, hermes_home=str(self.world_home))
        self.assertEqual(catalog.get("status"), "available", catalog)
        return {
            str(item["location_id"]): int((item.get("reachability") or {}).get("walk_seconds") or 0)
            for item in catalog.get("opportunities") or []
            if item.get("location_id") and not item.get("here")
        }

    def _sound_move_at(self, moment: datetime, event: dict) -> Mapping | None:
        """Observe at ``moment`` and return the real MOVE row backed by this event, if any.

        This is the owner's own gateway action space, not the wider catalog: a sound at a
        place the owner does not currently offer to move to cannot explain a move that is
        not offered.  It reads; it never writes or moves her.
        """

        self.clock.now = moment
        self.provider.observe(occurred_at=self.clock.iso())
        target = PLACE_PREFIX + str(event.get("location_id") or "")
        for row in self.provider.last_opportunity_view or []:
            if not isinstance(row, Mapping) or row.get("target_ref") != target:
                continue
            reason = row.get("sound_reason")
            if isinstance(reason, Mapping) and reason.get("event_id") == event.get("event_id"):
                return row
        return None

    def _find_window(self, *, near_end: bool = False) -> tuple[datetime, dict, dict]:
        """A real weekday window where an audible event is really active next door.

        ``near_end`` picks a moment two seconds before the owner's own ``valid_until``,
        so the same-day walk lands *after* the event has ended -- the owner's clock, not
        the test, decides that.
        """

        base = self.clock.now.astimezone(JST)
        for offset in range(0, 60):
            day = (base + timedelta(days=offset)).date()
            if day.weekday() >= 5:
                continue
            for event in self._events_on(day):
                source = wae.followable_sound_source(event, environment=self.env)
                if not source:
                    continue
                start = _local(event["valid_from"])
                end = _local(event["valid_until"])
                if near_end:
                    moment = end - timedelta(seconds=2)
                    if moment < start:
                        continue
                    if self._sound_move_at(moment, event) is None:
                        continue
                    return moment, event, source
                moment = start + timedelta(minutes=2)
                if moment >= end:
                    moment = start
                row = self._sound_move_at(moment, event)
                if row is None:
                    continue
                walk = max(1, int(row.get("walk_seconds") or 0))
                # Leave room to arrive and to re-observe while the fact is still current.
                if moment + timedelta(seconds=2 * walk + 60) >= end:
                    continue
                return moment, event, source
        self.fail("no declared audible event the real owner offers a move to")

    def _event_of_type(self, event_type: str) -> tuple[datetime, dict]:
        """A real selected event of this type, at a reachable place, active shortly after start."""

        base = self.clock.now.astimezone(JST)
        for offset in range(0, 60):
            day = (base + timedelta(days=offset)).date()
            if day.weekday() >= 5:
                continue
            probe = datetime(day.year, day.month, day.day, 12, 0, tzinfo=JST)
            reachable = self._reachable(probe)
            for event in self._events_on(day):
                if str(event.get("event_type") or "") != event_type:
                    continue
                if str(event.get("location_id") or "") not in reachable:
                    continue
                start = _local(event["valid_from"])
                end = _local(event["valid_until"])
                moment = start + timedelta(minutes=1)
                if moment < end:
                    return moment, event
        self.fail("real package never selected %s at a reachable place" % event_type)

    # -- the decision selector (test-side, reads only the provider's own view) ---

    def _install_selector(self, *, follow_sound: bool) -> None:
        provider = self.provider

        def choose(candidates, facts, here, experiences=()):
            startable = [
                candidate for candidate in candidates
                if "START" in [str(code) for code in
                               (candidate.get("legal_decisions") or [])]
            ]
            if not follow_sound:
                for candidate in startable:
                    refs = [str(ref) for ref in (candidate.get("target_refs") or [])]
                    if any(ref.startswith("stay:") for ref in refs):
                        return candidate, "START", "hear it, and stay home by her own choice"
                return None, "", "hear it, and stay home by her own choice"
            sound_targets = {
                str(row.get("target_ref"))
                for row in (provider.last_opportunity_view or [])
                if isinstance(row, Mapping) and isinstance(row.get("sound_reason"), Mapping)
            }
            for candidate in startable:
                refs = [str(ref) for ref in (candidate.get("target_refs") or [])]
                if any(ref in sound_targets for ref in refs):
                    return candidate, "START", "go and see the place she really heard"
            return None, "", "no sound-backed move was offered"

        self.cognition._choose = choose

    # -- 1. a real sound is a reason on the existing move, not a new candidate ----

    def test_real_audible_sound_is_only_a_reason_on_the_existing_move(self):
        moment, event, source = self._find_window()
        self.clock.now = moment
        place = str(event["location_id"])
        target = PLACE_PREFIX + place

        offered = self.provider.observe(occurred_at=self.clock.iso())
        self.assertTrue(offered, "the real gateway offered no opportunity at all")
        # AG-0's own record shape stays untouched: the structured reason lives in the
        # richer view, never in the observed-opportunity contract.
        self.assertFalse(any("sound_reason" in row for row in offered if isinstance(row, Mapping)))

        view = [row for row in (self.provider.last_opportunity_view or [])
                if isinstance(row, Mapping)]
        moves = [row for row in view if row.get("target_ref") == target]
        self.assertEqual(len(moves), 1, moves)
        move = moves[0]
        reason = move.get("sound_reason")
        self.assertIsInstance(reason, Mapping, move)
        self.assertEqual(reason.get("event_id"), event.get("event_id"), reason)
        self.assertEqual(reason.get("location_id"), place, reason)
        self.assertEqual(reason.get("summary"), source["summary"], reason)
        self.assertEqual(reason.get("source"), wae.FOLLOWABLE_SOUND_SOURCE)
        self.assertFalse(reason.get("action_grant"))
        self.assertTrue(str(move.get("reason_hint_cn") or "").startswith("听见"), move)
        self.assertIn(source["summary"], str(move.get("reason_hint_cn")))

        # Exactly one candidate for that place, and no score/rank fields anywhere.
        self.assertEqual(sum(1 for row in view if row.get("target_ref") == target), 1)
        for row in view:
            self.assertNotIn("score", row)
            self.assertNotIn("rank", row)

        # The author's declared audible text is not replaced by the raw summary when the
        # two differ (e.g. street_traffic says "...的声响" only in its audible declaration).
        raw_summary = str(((event.get("payload") or {}).get("summary")) or "").strip()
        if raw_summary and raw_summary != source["summary"]:
            self.assertNotEqual(reason.get("summary"), raw_summary)

        # The model-facing context carries the same bounded reason, in words and data.
        context = self.provider.daily_life_context(limit=32)
        context_moves = [item for item in context["opportunities"]
                         if item.get("target_ref") == target]
        self.assertEqual(len(context_moves), 1, context_moves)
        self.assertEqual(context_moves[0]["sound_reason"]["event_id"], event.get("event_id"))
        self.assertIn(source["summary"], str(context_moves[0]["description"]))
        print("SOUND REASON %s -> %s" % (target, reason.get("summary")))

    # -- 2. hearing it never forces a departure --------------------------------

    def test_she_can_hear_it_and_stay_home_without_a_forced_outing(self):
        moment, event, _source = self._find_window()
        self.clock.now = moment
        self._install_selector(follow_sound=False)

        out = self.round("sound:stay-home", because="hear the street and stay")
        self.assertEqual(self.current_place(), "home", out)
        self.assertNotEqual(out.get("outcome"), "IN_TRANSIT", out)

        # The sound was nevertheless really on offer as a reason in that same round.
        view = [row for row in (self.provider.last_opportunity_view or [])
                if isinstance(row, Mapping)]
        self.assertTrue(any(isinstance(row.get("sound_reason"), Mapping) for row in view))
        print("SOUND STAY outcome=%s place=%s" % (out.get("outcome"), self.current_place()))

    # -- 3. going there is a real timed trip; arrival re-observes the place ------

    def test_following_it_arrives_and_then_reads_only_the_current_scene(self):
        moment, event, source = self._find_window()
        self.clock.now = moment
        place = str(event["location_id"])
        self._install_selector(follow_sound=True)

        self.move(place)
        self.assertEqual(self.current_place(), place)

        # A fresh observation at the arrival instant: the World's current place is real,
        # the old place is still walkable, and the scene facts are the ones allowed here.
        self.provider.observe(occurred_at=self.clock.iso())
        self.assertEqual(
            str((self.provider.last_observation.get("location") or {}).get("place_id")), place)
        context = self.provider.daily_life_context(limit=32)
        self.assertEqual(context["location"]["place_id"], place)
        self.assertEqual(context["location"]["observes"], "visible_here")
        home_moves = [row for row in (self.provider.last_opportunity_view or [])
                      if isinstance(row, Mapping) and row.get("target_ref") == "place:home"]
        self.assertEqual(len(home_moves), 1, home_moves)

        # Still inside the owner's window: the same public fact is now a local scene fact
        # (not a pre-departure guess), and the pre-departure reason did not invent sight.
        ambient = (context.get("ambient") or {}).get("events") or []
        local = [row for row in ambient if row.get("event_id") == event.get("event_id")]
        self.assertEqual(len(local), 1, ambient)
        self.assertEqual(local[0].get("location_id"), place)
        print("SOUND ARRIVED place=%s event=%s" % (place, event.get("event_id")))

    # -- 4. the event can end while she walks ----------------------------------

    def test_if_the_event_ends_before_arrival_she_sees_nothing(self):
        moment, event, source = self._find_window(near_end=True)
        self.clock.now = moment
        place = str(event["location_id"])
        target = PLACE_PREFIX + place
        self._install_selector(follow_sound=True)

        # Before leaving, the sound is genuinely still active and is the reason.
        self.provider.observe(occurred_at=self.clock.iso())
        before = [row for row in (self.provider.last_opportunity_view or [])
                  if isinstance(row, Mapping) and row.get("target_ref") == target]
        self.assertEqual(len(before), 1, before)
        self.assertIsInstance(before[0].get("sound_reason"), Mapping)
        self.assertEqual(before[0]["sound_reason"]["summary"], source["summary"])

        # The owner's own topology declares how long this hop takes.  Two seconds before
        # the event ends, that walk cannot finish before the event does.
        walk = int(before[0].get("walk_seconds") or 0)
        self.assertGreater(walk, 2)
        arrival = moment + timedelta(seconds=walk)
        self.assertGreaterEqual(arrival, _local(event["valid_until"]))

        self.move(place)
        self.assertEqual(self.current_place(), place)
        # Re-observe at the arrival instant the hop itself declares (the injected test
        # clock is moved to that instant; the World state is really at the destination).
        self.clock.now = arrival

        # Re-observation at the destination: the expired event is not replayed, not
        # promoted into a local fact, and not written as something she lived through.
        self.provider.observe(occurred_at=self.clock.iso())
        context = self.provider.daily_life_context(limit=32)
        ambient = (context.get("ambient") or {}).get("events") or []
        self.assertFalse(
            [row for row in ambient if row.get("event_id") == event.get("event_id")], ambient)
        self.assertFalse(any(
            isinstance(row.get("sound_reason"), Mapping)
            for row in (self.provider.last_opportunity_view or [])
            if isinstance(row, Mapping)))
        summary = str(((event.get("payload") or {}).get("summary")) or "").strip()
        for row in self.experience_rows():
            self.assertNotIn(summary, str(row.get("text") or ""))
        print("SOUND EXPIRED place=%s clock=%s end=%s"
              % (place, self.clock.iso(), event.get("valid_until")))

    # -- 5. undeclared / silently visual facts are not a source ----------------

    def test_undeclared_v2_fallback_is_not_a_followable_source(self):
        moment, event = self._event_of_type("street_front_sweeper")
        self.assertEqual(str(event.get("location_id")), "street_front")
        self.assertIsNone(wae.followable_sound_source(event, environment=self.env))

        self.clock.now = moment
        self.provider.observe(occurred_at=self.clock.iso())
        rows = [row for row in (self.provider.last_opportunity_view or [])
                if isinstance(row, Mapping)
                and row.get("target_ref") == PLACE_PREFIX + "street_front"]
        self.assertEqual(len(rows), 1, rows)
        self.assertNotIn("sound_reason", rows[0], rows[0])
        print("SOUND UNDECLARED event=%s no-source" % event.get("event_type"))

    def test_visual_only_ambient_is_not_a_sound_to_follow(self):
        moment, event = self._event_of_type("street_front_shadow")
        self.assertEqual(str(event.get("location_id")), "street_front")
        self.assertIsNone(wae.followable_sound_source(event, environment=self.env))

        self.clock.now = moment
        self.provider.observe(occurred_at=self.clock.iso())
        rows = [row for row in (self.provider.last_opportunity_view or [])
                if isinstance(row, Mapping)
                and row.get("target_ref") == PLACE_PREFIX + "street_front"]
        self.assertEqual(len(rows), 1, rows)
        self.assertNotIn("sound_reason", rows[0], rows[0])
        print("SOUND VISUAL-ONLY event=%s no-source" % event.get("event_type"))


if __name__ == "__main__":
    unittest.main()
