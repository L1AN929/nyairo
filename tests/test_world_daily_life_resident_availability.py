#!/usr/bin/env python3
"""I-r2b：日常选择能看见街坊店主的**忙闲**（owner 自己说的，不是 Life 按钟推的）。

同一条公开线索、同一个居民候选 ref 不变，只让 World owner 自己的 availability 从
``AWAY`` 变成 ``AT_COUNTER``（店主回吧台）——这一轮就必须重新给一次决策；状态不变时，
哪怕时钟走了十分钟，也仍然是同一个情形，保持 ``QUIET``。

读口只有一个，而且是**已经存在**的那个零写投影：
``components/world/scripts/v04_neighborhood_living.py::
project_second_resident_zero_write``（候选生成本来就在同一轮调它）。本文件不新造读口、
不改 World owner / bridge，也不新增居民动作——选中的是那条既有的
``visit_cafe_resident`` / ``interact_cafe_resident``（默认 operation 是
``check_neighbor_schedule``，所以它到了 owner 之后，回执里带的就是 owner 自己此刻的
``at_counter``）。

断言口径：这里写的是**受控 selector** 读到了什么、选了什么，不是自然模型的自主行为。

绑定口径：忙闲事实只在她**真的看得见**这条公开线索、并且它就进**那一份**决策请求时才产出。这份事实
由 AG-1 在组装请求时、用这一轮真实候选快照的可见 refs 现场生成/移除（``resident_bound_facts_provider``
→ ``autonomous_life_cycle.resident_bound_facts``），不看「上一轮建出的名单」。所以：

* 线索**首次**进请求的那一轮，当轮就有忙闲（无预热轮，也不多发一轮补提示）；
* 同状态推进时钟仍 ``QUIET``，只把 owner 判成 ``AT_COUNTER`` 才重开一次；
* 它在采集集里、却被既有 16 条上限裁掉时（``ResidentAvailabilityFullCandidateSetTest``），一个居民
  事实都不进情境，忙闲变化也不再重开一次请求；从有席位到掉出席位后，**第一份真实请求**就零提示
  （``ResidentAvailabilityLeaveSeatTest``）。Life 这一侧不复制排序、过滤或前 16 的算法。

隔离边界：日常环候选集在同一轮里还有别的公开线索，它们和这条居民线索挤同一个 16 条上限，
谁被裁掉只反映候选 id 的排序（既有产品规则）。所以本文件用 ``isolate_resident_cue`` 把同一
次真实收集的候选集压到这条居民线索上——不测排序，只测忙闲变化能不能重开决策、能不能真的
走到 owner。真实满员的另一面（这条线索被裁掉）由 ``ResidentAvailabilityFullCandidateSetTest``
正面覆盖。
"""

from __future__ import annotations

import json
import sys
import unittest
from datetime import timedelta, timezone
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
from test_world_daily_life_continuous import EpisodeFixture  # noqa: E402

CAFE_CUE_PREFIX = "v04_cafe_resident:"
RESIDENT_PREFIX = "world_resident_"
AT_COUNTER_KEY = "world_resident_saeki_aoi_availability_AT_COUNTER"
AWAY_KEY = "world_resident_saeki_aoi_availability_AWAY"
WISH = "read_at:reading_point"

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


class _ResidentEpisode(EpisodeFixture):
    """一集真实 episode + 一个真实 v04 街区实例；``WITH_PUBLIC_CUE`` 决定有没有公开线索。"""

    WITH_PUBLIC_CUE = True

    def setUp(self) -> None:
        super().setUp()
        import v02_v03_daily_loop_bridge as vbridge

        # 候选侧与读取侧的日根由 cycle 自己解析；两个都指向同一个实例时才写一份状态。
        self.bridge_root = Path(self.cycle._resolve_v02_v03_day_root_for_cycle(vbridge))
        self.read_root = Path(self.cycle._resolve_cycle_day_root_zero_write())
        self.v04_paths = self._seed_v04_instance()
        # v02_v03 桥在正式 assemblage 里是接上的；这一集同样接上，才有街坊候选。
        self.cycle.enable_v02_v03_opportunities = True
        # 一集只有一个"当下"：日常环这一侧也读同一个注入时钟（它默认读系统墙钟），
        # 否则店主的忙闲会按真实时间算，和本集注入的时刻对不上。
        self.cycle._business_clock = lambda: self.clock.now
        self.visit_resident = False
        self.suppress = False

    # -- owner-side initialisation: the World package's own default state ----------------
    def _seed_v04_instance(self) -> list[Path]:
        import v04_neighborhood_living as nb

        state = nb.default_state()
        cafe = state["public_life"].setdefault("cafe_resident", {})
        cafe["heard_rumors"] = [dict(PUBLIC_RUMOR)] if self.WITH_PUBLIC_CUE else []
        payload = json.dumps(state, ensure_ascii=False)
        written: list[Path] = []
        for root in dict.fromkeys((self.bridge_root, self.read_root)):
            path = root / "world" / "v04_neighborhood_state.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(payload, encoding="utf-8")
            written.append(path)
        return written

    # -- helpers ------------------------------------------------------------------------
    def set_owner_hour(self, hour: int) -> None:
        """把注入时钟拨到"World 当地时钟小时数 = hour"的那个瞬间。

        店主的忙闲由 World 自己的投影按**街区当地时间**（Asia/Tokyo，``CAFE`` 排班入口会把
        交进来的瞬间换算到当地时钟）算；日常环交过去的是 UTC ISO，与当地小时差 9 小时。
        这里按同一个当地小时定时，再换算回注入时钟的 UTC。用到的三段：15 = 营业中、人不在吧台；
        17 = 营业中、人在吧台；23 = 已打烊。
        """

        world_local = timezone(timedelta(hours=9), "Asia/Tokyo")
        local = self.clock.now.astimezone(world_local)
        target = local.replace(hour=hour, minute=0, second=0, microsecond=0)
        self.clock.now = target.astimezone(timezone.utc)

    def owner_verdict(self) -> tuple:
        """The owner's own (is_open_now, at_counter) for the instant this episode is at."""

        import v04_neighborhood_living as nb

        projection = nb.project_second_resident_zero_write(
            self.read_root, now_iso=self.clock.iso())
        return (projection.get("is_open_now"), projection.get("at_counter"))

    def offered_refs(self) -> list[str]:
        return sorted({ref for item in self.provider() for ref in item["target_refs"]})

    def collected_cue_refs(self) -> list[str]:
        """The resident cue refs this round's own candidate set carries (the daily loop bridge)."""

        collected = self.cycle.last_v02_v03_collected or {}
        return sorted({str(ref) for candidate in (collected.get("candidates") or ())
                       for ref in (candidate.get("target_refs") or ())
                       if str(ref).startswith(CAFE_CUE_PREFIX)})

    def resident_cue_refs(self) -> list[str]:
        return self.collected_cue_refs()

    def resident_fact_keys(self, read: dict) -> list[str]:
        return sorted(str(key) for key in (read.get("fact_keys") or ())
                      if str(key).startswith(RESIDENT_PREFIX))

    def place_fact_keys(self, read: dict) -> list[str]:
        return sorted(str(key) for key in (read.get("fact_keys") or ())
                      if str(key).startswith("world_place_"))

    def isolate_resident_cue(self) -> None:
        """把日常环候选集压到"只有这条居民公开线索"，好单独看忙闲这一项。

        同一个 16 条上限下，谁被裁掉取决于候选 id 的排序（既有产品规则），拿它当断言的因变量
        只会测到排序，不是这条能力。``prepared`` 用的仍是**同一次真实收集**的结果
        （``collect_v02_v03_loop_candidates`` 的零写输出），只是把与本例无关的其它线索摘掉；
        World 移动源、地点营业事实与身体读取全部保持原样。
        """

        collected = self.cycle.last_v02_v03_collected or {}
        keep = [candidate for candidate in (collected.get("candidates") or ())
                if any(str(ref).startswith(CAFE_CUE_PREFIX)
                       for ref in (candidate.get("target_refs") or ()))]
        keep_ids = {str(candidate.get("candidate_id") or "") for candidate in keep}
        prepared = dict(collected)
        prepared["candidates"] = keep
        prepared["descriptors"] = {key: value for key, value
                                   in (collected.get("descriptors") or {}).items()
                                   if key in keep_ids}
        self.cycle._prepared_v02_v03_collected = prepared
        self.cycle.last_v02_v03_collected = prepared

    def un_isolate_resident_cue(self) -> None:
        """撤销隔离：下一轮让日常环重新收集**完整**的公开线索供给（一次合法供给变化）。

        这不是篡改事实或最终名单——它只是把供给放回真实模样，接下来的那一轮就是一次合法的
        重新决策（排序、16 上限仍由 AG-0 自己的规则决定，Life 不复制、不预留席位）。
        """

        self.cycle._prepared_v02_v03_collected = None

    def script_the_selector(self) -> None:
        """受控 selector：平时按声明的意图走；被要求安静时什么都不做；
        ``visit_resident`` 打开时，就选这一轮**已经供给**的那条居民线索。"""

        original = self.cognition._choose

        def choose(candidates, facts, here, experiences=()):
            if self.visit_resident:
                for candidate in candidates:
                    for ref in candidate.get("target_refs") or ():
                        if str(ref).startswith(CAFE_CUE_PREFIX):
                            return candidate, "START", "the owner is back at the counter"
            if self.suppress:
                return None, "", "the owner stepped out; nothing to do now"
            return original(candidates, facts, here, experiences)

        self.cognition._choose = choose


@posix_only
class ResidentAvailabilityReopenTest(_ResidentEpisode):
    """AWAY -> AT_COUNTER 是唯一变化时重开；同状态与纯时钟推进保持 QUIET。"""

    def test_first_offer_has_the_verdict_then_at_counter_reopens_and_reaches_the_owner(self):
        self.script_the_selector()
        self.cognition.goal = WISH
        self.set_owner_hour(15)  # 营业中，店主「去巷口补货，稍后回来」
        self.move("street_front", goal=WISH)
        self.isolate_resident_cue()

        cues = self.resident_cue_refs()
        self.assertEqual(len(cues), 1, self.offered_refs())

        self.assertEqual(self.owner_verdict(), (True, False), "the owner is really away here")
        self.suppress = True
        # 忙闲事实绑定的是这条线索**真的进的那一份**候选视图。所以第一轮收到她、请求里就有她时，
        # 忙闲当轮就在情境里——不需要任何“预热”轮，也没有第二次补提示。
        first = self.round("resident:first")
        read_first = self.cognition.reads[-1]
        self.assertEqual(first.get("outcome"), "NO_ACTION", first)
        self.assertIn(cues[0], read_first["offered_targets"], read_first)
        self.assertEqual(self.resident_fact_keys(read_first), [AWAY_KEY],
                         read_first["fact_keys"])
        calls = self.cognition.call_count
        print("R2b first  outcome=%s resident=%s cue=%s"
              % (first.get("outcome"), self.resident_fact_keys(read_first), cues[0]))

        # 同一 availability：推进 1 秒、再推进 10 分钟，都不该重新请求决策。
        same = self.round("resident:away:same", advance=1, because="one tick")
        self.assertEqual(same.get("outcome"), "QUIET", same)
        later = self.round("resident:away:later", advance=600, because="still stepped out")
        self.assertEqual(later.get("outcome"), "QUIET", later)
        self.assertEqual(self.cognition.call_count, calls, "identical situation stays quiet")
        self.assertEqual(self.resident_cue_refs(), cues, "the public cue ref does not move")
        places_before = self.place_fact_keys(self.cognition.reads[-1])

        # 只让 owner 自己的 availability 变成 AT_COUNTER（回到吧台），其余不变。
        self.set_owner_hour(17)
        self.assertEqual(self.owner_verdict(), (True, True), "the owner is really back")
        self.suppress = False
        self.visit_resident = True
        back = self.round("resident:back-at-counter")
        read_back = self.cognition.reads[-1]
        self.assertEqual(self.cognition.call_count, calls + 1,
                         "the owner's AT_COUNTER verdict must reopen the decision")
        self.assertEqual(self.resident_fact_keys(read_back), [AT_COUNTER_KEY],
                         read_back["fact_keys"])
        self.assertEqual(self.place_fact_keys(read_back), places_before,
                         "no place opening changed; the reopen came from the resident verdict")
        self.assertEqual(read_back["chose"], cues[0], read_back)
        self.assertIn(back.get("outcome"), {"ACTED", "IN_TRANSIT"}, back)
        print("R2b counter outcome=%s resident=%s chose=%s"
              % (back.get("outcome"), self.resident_fact_keys(read_back), read_back["chose"]))

        # 这条既有居民动作真的到了 owner：owner 自己的回执说此刻 at_counter 为真。
        settled = self._resident_owner_receipt()
        self.assertTrue(settled, "the existing visit_cafe_resident action really settled")
        self.assertEqual(settled.get("operation"), "check_neighbor_schedule", settled)
        self.assertTrue(settled.get("at_counter"), settled)
        self.assertEqual(settled.get("resident_id"), "saeki_aoi", settled)
        print("R2b owner receipt=%s" % {k: settled.get(k) for k in
                                       ("operation", "at_counter", "is_open_now")})

    def _resident_owner_receipt(self) -> dict:
        """Read the owner's own persisted receipt for the resident interaction (zero-write)."""

        receipts: list[dict] = []
        for path in self.v04_paths:
            if not path.is_file():
                continue
            state = json.loads(path.read_text(encoding="utf-8"))
            for row in (state.get("operation_receipts") or {}).values():
                if not isinstance(row, dict):
                    continue
                result = row.get("result")
                if isinstance(result, dict) and result.get("resident_id") == "saeki_aoi":
                    receipts.append(result)
        return receipts[-1] if receipts else {}


@posix_only
class ResidentAvailabilitySilenceTest(_ResidentEpisode):
    """没有公开线索：一个居民事实都不许进情境。"""

    WITH_PUBLIC_CUE = False

    def test_no_public_cue_means_no_resident_fact(self):
        self.script_the_selector()
        self.set_owner_hour(15)
        self.cognition.goal = WISH
        self.move("street_front", goal=WISH)
        self.assertEqual(self.resident_cue_refs(), [], self.offered_refs())
        self.round("resident:no-cue")
        read = self.cognition.reads[-1]
        self.assertEqual(self.resident_fact_keys(read), [], read["fact_keys"])
        print("R2b no-cue  resident=%s offered=%d"
              % (self.resident_fact_keys(read), len(read["offered_targets"])))


@posix_only
class ResidentAvailabilityClosedCafeTest(_ResidentEpisode):
    """有线索但咖啡屋已打烊：忙闲根本不该被供给，更不该泄漏。"""

    WITH_PUBLIC_CUE = True

    def test_closed_cafe_publishes_no_presence_verdict(self):
        self.script_the_selector()
        self.set_owner_hour(23)
        self.cognition.goal = WISH
        self.move("street_front", goal=WISH)
        self.assertEqual(self.owner_verdict()[0], False, "the cafe is really closed here")
        self.assertEqual(self.resident_cue_refs(), [], self.offered_refs())
        self.round("resident:closed")
        read = self.cognition.reads[-1]
        self.assertEqual(self.resident_fact_keys(read), [], read["fact_keys"])
        print("R2b closed  resident=%s" % self.resident_fact_keys(read))


@posix_only
class ResidentAvailabilityFullCandidateSetTest(_ResidentEpisode):
    """真实满员且这条线索被裁掉：忙闲既不出事实，也不因此重开一次请求（负控）。

    fixture 是真的满员：日常环这一轮收集到这条公开线索，AG-0 的既有 16 条上限把请求切到 16 项，
    而这条居民线索不在其中（受控请求里 0 个 ``v04_cafe_resident:``）。此时忙闲不是她能选的东西的
    事实——她根本没有这条线索可选——所以：

    * 一个 ``world_resident_*`` 事实都不许进情境（不泄露绑定事实）；
    * 只让 owner 自己的 availability 从 ``AWAY`` 变成 ``AT_COUNTER``，**不**许重开一次请求。

    这条是本例的正经负控：旧版按「裁剪之前的采集集」产事实，于是裁掉的线索照样让指纹翻一次。
    """

    WITH_PUBLIC_CUE = True

    def test_a_trimmed_cue_earns_no_fact_and_no_reopen(self):
        self.script_the_selector()
        self.set_owner_hour(15)
        self.cognition.goal = WISH
        self.move("street_front", goal=WISH)
        self.assertEqual(len(self.resident_cue_refs()), 1,
                         "the bridge really collected this public cue")
        self.assertEqual(self.owner_verdict(), (True, False), "the owner is really away here")
        # 这一轮只观察「她被请去考虑什么」，不让她真的动起来：下一轮要比的是同一个情形。
        self.suppress = True

        first = self.round("resident:full:away")
        read_first = self.cognition.reads[-1]
        offered = read_first["offered_targets"]
        self.assertEqual(len(self.cognition.offered[-1]), 16,
                         "the real round really fills the 16-seat cap: %s" % (offered,))
        self.assertFalse(any(ref.startswith(CAFE_CUE_PREFIX) for ref in offered),
                         "the resident cue is one of the cut ones: %s" % (offered,))
        self.assertEqual(self.resident_fact_keys(read_first), [], read_first["fact_keys"])
        self.assertEqual(self.cycle.resident_availability_facts(), {})
        parts = (first.get("reconsideration") or {}).get("parts") or {}
        #: The gate's own normalized spelling: an empty part is "", never a made-up verdict.
        self.assertEqual(parts.get("world_residents"), "", parts.get("world_residents"))
        calls = self.cognition.call_count
        print("R2b full/away offered=%d resident=%s"
              % (len(self.cognition.offered[-1]), self.resident_fact_keys(read_first)))

        # 同状态推进 1 秒照旧安静。
        same = self.round("resident:full:same", advance=1, because="one tick")
        self.assertEqual(same.get("outcome"), "QUIET", same)

        # 只让 owner 自己的 availability 变成 AT_COUNTER：看不见的线索不该让她再被唤醒一次。
        self.set_owner_hour(17)
        self.assertEqual(self.owner_verdict(), (True, True), "the owner is really back")
        back = self.round("resident:full:at-counter")
        self.assertEqual(back.get("outcome"), "QUIET", back)
        self.assertEqual(self.cognition.call_count, calls,
                         "a cue that was cut must not reopen the decision")
        self.assertEqual(self.resident_fact_keys(self.cognition.reads[-1]), [],
                         self.cognition.reads[-1]["fact_keys"])
        self.assertEqual(self.cycle.resident_availability_facts(), {})
        print("R2b full/counter outcome=%s resident=%s calls=%d"
              % (back.get("outcome"), self.resident_fact_keys(self.cognition.reads[-1]),
                 self.cognition.call_count))


@posix_only
class ResidentAvailabilityLeaveSeatTest(_ResidentEpisode):
    """从「有席位」到「不再有席位」：出局后的**第一份真实请求**就不许再带忙闲提示。

    同一实例里组合正、负两段：先给这条线索一个真实席位（隔离，让她这一轮就看见并读到 ``AWAY``），
    再放开供给、让日常环重新收集完整线索（一次合法的供给变化，排序/16 上限仍由 AG-0 决定）——
    这一轮重新决策时这条线索被 16 上限裁掉，于是它对应的忙闲事实一个都不许进这第一份真实请求。
    旧版按「上一轮建出的视图」产事实，会在这里把一条已经掉出席位的旧提示带进请求。
    """

    WITH_PUBLIC_CUE = True

    def test_a_cue_that_lost_its_seat_earns_no_hint_on_the_first_real_request(self):
        self.script_the_selector()
        self.cognition.goal = WISH
        self.set_owner_hour(15)  # 营业中，店主 AWAY
        self.move("street_front", goal=WISH)
        self.isolate_resident_cue()

        cues = self.resident_cue_refs()
        self.assertEqual(len(cues), 1, self.offered_refs())
        self.assertEqual(self.owner_verdict(), (True, False), "the owner is really away here")

        # 第一段（正）：这条线索真的有席位，第一份请求当轮就带 AWAY。
        self.suppress = True
        has_seat = self.round("resident:has-seat")
        read_seat = self.cognition.reads[-1]
        self.assertEqual(has_seat.get("outcome"), "NO_ACTION", has_seat)
        self.assertIn(cues[0], read_seat["offered_targets"], read_seat)
        self.assertEqual(self.resident_fact_keys(read_seat), [AWAY_KEY], read_seat["fact_keys"])
        calls = self.cognition.call_count
        print("R2b has-seat outcome=%s resident=%s cue=%s"
              % (has_seat.get("outcome"), self.resident_fact_keys(read_seat), cues[0]))

        # 第二段（负）：放开供给 → 一次合法重新决策；这条线索被裁掉，第一份请求零忙闲提示。
        self.suppress = False
        self.un_isolate_resident_cue()
        lost_seat = self.round("resident:lost-seat")
        read_lost = self.cognition.reads[-1]
        self.assertEqual(self.cognition.call_count, calls + 1,
                         "a real supply change reopens the decision exactly once")
        self.assertNotIn(cues[0], read_lost["offered_targets"],
                         "the cue really lost its seat in this request: %s"
                         % (read_lost["offered_targets"],))
        self.assertEqual(self.resident_fact_keys(read_lost), [], read_lost["fact_keys"])
        self.assertEqual(self.cycle.resident_availability_facts(), {})
        print("R2b lost-seat outcome=%s resident=%s offered=%d"
              % (lost_seat.get("outcome"), self.resident_fact_keys(read_lost),
                 len(read_lost["offered_targets"])))


if __name__ == "__main__":
    unittest.main()
