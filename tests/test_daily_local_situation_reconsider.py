#!/usr/bin/env python3
"""Ch.41 §一/§二（§43 可感知事实驱动选择、§49 有事才展开）：同一主体在同一处的连续生活。

前单已经把"她脚下那个地点的座面干湿"放进这一轮真正看得见的场景块，雨后残湿也会按世界
自己的干燥规则慢慢变干。这一单验的是**接下来那一段**：同一个地点、同一批候选、同一个人，
当只有"时间过去了"时她必须安静；只有当当场看得见的干湿档位真的换了（湿→潮→干）时才值得
按既有的 reconsideration 机制再看一眼；而那一眼仍然可以什么都不做。离场之后，远处那张椅子
变干不许把她叫回来。

本文件只补这一条：处境指纹里多一个有界部分 ``local_surface``——``<object_id>=<band>``，
来自这一轮**已经发生**的那次观察（``world_move_opportunity_source.last_local_surface``），
零额外 owner 读、零写、零模型调用；``wet_for_minutes`` / ``minutes_since_rain_end`` /
``observed_at`` 这些随时间走的数字**不进指纹**，否则每分钟都是"新处境"，静默门就没有意义。

两段（同一实例根、同一个真实世界包、同一个注入时钟、同一个受控 selector）：

1. ``SameSeatBandChangeTest``：走到公园、椅面湿 → 真的 ``NO_ACTION``；同一档位只过时间仍是
   ``QUIET``（不花一次请求）；湿→潮、潮→干各重新考虑一次，而且两次都仍然可以是
   ``NO_ACTION``（不强迫坐）；四条停留机会与"离开这里"一字未改。
2. ``AwayFromTheSeatTest``：她从公园真的走回家；路上世界真相继续走完那段干燥；到家之后
   那张椅子干了，她这一轮既看不到这条事实，也不因为它在远处变化被重新叫醒。
"""

from __future__ import annotations

import sys
import unittest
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
from test_world_daily_life_continuous import JST  # noqa: E402
from components.phone import v04_neighborhood_view as v04view  # noqa: E402

PARK_STAYS = sorted(["stay:park:SIT:300", "stay:park:LOOK_AROUND:180",
                     "stay:park:WALK:240", "stay:park:PEOPLE_WATCH:180"])


def _set_weather(root: Path, weather: str, *, now_iso: str, op_key: str,
                 airflow: str = "medium") -> None:
    """通过真实的 v0.4 命令入口改本地天气（subject 侧、字段白名单、幂等键）。"""

    status, envelope = v04view.mutate_v04_neighborhood_view(
        root,
        {"action": "set_local_weather", "weather": weather, "airflow": airflow,
         "operation_key": op_key},
        actor_side="subject", now_iso=now_iso)
    if status != 200 or not isinstance(envelope, dict):
        raise AssertionError("set_local_weather refused: %r %r" % (status, envelope))


def _bands(fixture) -> list[str]:
    """她此刻**站在那儿**看得见的档位；不在场就是空（不是"干的"）。"""

    raw = fixture.provider.last_local_surface
    if not isinstance(raw, dict):
        return []
    return [str(seat.get("surface_band") or "") for seat in raw.get("seats") or []]


def _surface_parts(round_report: dict) -> str:
    """这一轮的处境指纹里那条表面事实（空串 = 没有这条事实）。"""

    parts = dict((round_report.get("reconsideration") or {}).get("parts") or {})
    return str(parts.get("local_surface") or "")


@posix_only
class _SeatSurfaceCase(unittest.TestCase):
    """一个真实实例、一个真实 World 服务、一个注入时钟；只有选择本身是受控替身。"""

    def setUp(self) -> None:
        import test_world_neighborhood_life as nb

        self.fixture = nb.NeighborhoodFixture()
        self.addCleanup(self.fixture.close)
        self.cognition = self.fixture.cognition

    # -- 受控 selector 与出行计划（替身自己的意图，不是产品路由） -------------------

    def plan(self, hops) -> None:
        self.cognition.plan = tuple(hops)
        self.cognition.index = 0

    def calls(self) -> int:
        return int(self.cognition.call_count)

    def round(self, trigger: str, *, advance: int | None = None, because: str = "") -> dict:
        return self.fixture.round(trigger, advance=advance, because=because)

    def arrival_with_residual_wet_seat(self) -> None:
        """真实下雨 → 真实雨停（退雨锚点）→ 真的走到公园：椅面还湿着。

        整段落在当天 11:00 之后：书店、杂货店都已经开门、离 18:00 还早，所以这一小时里唯一
        在换档的只有那张椅子的干湿——不是店铺营业状态在顺手替我们"制造变化"。
        """

        local = self.fixture.clock.now.astimezone(JST)
        self.fixture.clock.now = local.replace(hour=11, minute=0, second=0, microsecond=0)
        self.plan((("go", "street_front"), ("go", "street_corner"), ("go", "park")))
        _set_weather(self.fixture.instance, "rain", now_iso=self.fixture.clock.iso(),
                     op_key="reconsider-rain")
        self.fixture.clock.advance(600, because="rain soaks the bench")
        _set_weather(self.fixture.instance, "clear", now_iso=self.fixture.clock.iso(),
                     op_key="reconsider-rain-stops")
        for place in ("street_front", "street_corner", "park"):
            self.fixture.travel(place)
        self.assertEqual(self.fixture.current_place(), "park")
        # 天晴了，椅面还湿着——这就是她当场看得见的那条事实。
        self.assertEqual(_bands(self.fixture), ["wet"])
        context = self.fixture.provider.daily_life_context(limit=8)
        self.assertEqual(context["surface"]["place_id"], "park", context.get("surface"))
        self.assertEqual(context["surface"]["seats"][0]["object_id"], "bench_park",
                         context["surface"])

    def offered_stays(self) -> list[str]:
        return sorted(str(item.get("target_ref") or "")
                      for item in (self.fixture.provider.last_opportunity_view or [])
                      if str(item.get("target_ref") or "").startswith("stay:"))


class SameSeatBandChangeTest(_SeatSurfaceCase):
    """同一个地方、同一批候选：只有看得见的干湿换了才值得再看一眼。"""

    def test_the_same_wet_bench_stays_quiet_until_its_band_really_changes(self):
        f = self.fixture
        self.arrival_with_residual_wet_seat()
        # 从这一刻起她没有任何出行计划：每一轮都是开放自主选择，允许什么都不做。
        self.plan(())
        base = self.calls()

        # -- 1) 真的 NO_ACTION：湿着的椅面没有逼她坐下 ---------------------------
        first = self.round("reconsider:park:1")
        self.assertEqual(first.get("outcome"), "NO_ACTION", first.get("outcome"))
        self.assertEqual(self.calls() - base, 1, "这一轮真的花了一次选择")
        self.assertEqual(self.cognition.reads[-1]["chose"], None)
        wet_fingerprint = (first.get("reconsideration") or {}).get("fingerprint")
        self.assertEqual(_surface_parts(first), "bench_park=wet")
        self.assertEqual(self.offered_stays(), PARK_STAYS, "四条停留机会一条不少")
        # 现场那句话只陈述，不是指令。
        for item in f.provider.last_opportunity_view or []:
            hint = str(item.get("reason_hint_cn") or "")
            if str(item.get("target_ref") or "").startswith("stay:"):
                self.assertIn("湿", hint, item)
                for word in ("别坐", "不要坐", "应该坐", "必须"):
                    self.assertNotIn(word, hint, item)

        # -- 2) 档位没变、只是时间过去了：必须安静（不花第二次请求） --------------
        quiet = self.round("reconsider:park:2", advance=30 * 60, because="still wet, more minutes")
        self.assertEqual(quiet.get("outcome"), "QUIET", quiet)
        self.assertEqual(self.calls() - base, 1, "同一档位不因分钟数不同重复叫模型")
        self.assertEqual((quiet.get("reconsideration") or {}).get("reason_code"),
                         "SAME_STATE_ALREADY_CONSIDERED", quiet.get("reconsideration"))
        self.assertEqual((quiet.get("reconsideration") or {}).get("fingerprint"),
                         wet_fingerprint, "只是时间走了，指纹不许变")
        self.assertEqual(_bands(f), ["wet"])

        # -- 3) 湿 → 潮：真的变了，按既有机制重新考虑一次；她仍然可以不做 --------
        damp = self.round("reconsider:park:3", advance=110 * 60, because="wet turns damp")
        self.assertEqual(_bands(f), ["damp"], _bands(f))
        self.assertNotEqual(damp.get("outcome"), "QUIET", damp.get("outcome"))
        self.assertEqual(self.calls() - base, 2, "档位真的换了才重新考虑")
        self.assertEqual(_surface_parts(damp), "bench_park=damp")
        self.assertEqual(self.cognition.reads[-1]["here"], "park")
        # 这一轮看见的是潮的椅面，选择仍然是"什么都不做"——不强迫坐，也不替她坐。
        self.assertEqual(damp.get("outcome"), "NO_ACTION", damp.get("outcome"))
        self.assertIsNone(self.cognition.reads[-1]["chose"])
        self.assertIn("stay:park:SIT:300", self.cognition.reads[-1]["offered_targets"])
        self.assertEqual(self.offered_stays(), PARK_STAYS)

        # -- 4) 潮 → 干：同一张椅子真的干了，再一次重新考虑；依旧不强迫 ----------
        dry = self.round("reconsider:park:4", advance=120 * 60, because="damp turns dry")
        self.assertEqual(_bands(f), ["dry"], _bands(f))
        self.assertEqual(self.calls() - base, 3, "干透了也是看得见的新事实")
        self.assertEqual(_surface_parts(dry), "bench_park=dry")
        self.assertEqual(dry.get("outcome"), "NO_ACTION", dry.get("outcome"))
        self.assertIsNone(self.cognition.reads[-1]["chose"])
        # 三个不同档位是三个不同处境，而不是"同一处境被迫重开三次"。
        fingerprints = {(first.get("reconsideration") or {}).get("fingerprint"),
                        (damp.get("reconsideration") or {}).get("fingerprint"),
                        (dry.get("reconsideration") or {}).get("fingerprint")}
        self.assertEqual(len(fingerprints), 3, fingerprints)
        print("RECONSIDER park bands=wet/damp/dry decisions=NO_ACTION x3 calls=%d"
              % (self.calls() - base))


class AwayFromTheSeatTest(_SeatSurfaceCase):
    """离场之后：远处那张椅子干了，世界知道，她既看不到也不被叫回来。"""

    def test_the_bench_drying_somewhere_else_never_reopens_a_quiet_round(self):
        f = self.fixture
        self.arrival_with_residual_wet_seat()
        self.plan(())
        base = self.calls()

        first = self.round("away:park:1")
        self.assertEqual(first.get("outcome"), "NO_ACTION", first.get("outcome"))
        self.assertEqual(_surface_parts(first), "bench_park=wet")
        self.assertEqual(self.calls() - base, 1)

        # 湿 → 潮 这一轮，她自己决定离开（真实单跳出发；替身的出行计划不是产品路由）。
        self.plan((("go", "street_corner"), ("go", "street_front")))
        f.clock.advance(150 * 60, because="wet turns damp, she leaves")
        f.travel("street_corner")
        self.assertEqual(_bands(f), [], "离开公园之后不再带着那张椅子的干湿")
        self.assertIsNone(f.provider.last_local_surface)
        f.travel("street_front")
        self.assertEqual(f.current_place(), "street_front")

        # 站在门前街：这一轮没有任何表面事实（她不在那儿，也不凭空"观察"远处）。
        self.plan(())
        away = self.round("away:street_front:1")
        self.assertEqual(away.get("outcome"), "NO_ACTION", away.get("outcome"))
        self.assertEqual(_surface_parts(away), "", away.get("reconsideration"))
        self.assertNotIn("surface", f.provider.daily_life_context(limit=8),
                         "门前街这一轮的场景块里没有公园那张椅子")
        away_calls = self.calls()
        # 此刻世界真相里的那张椅子还是潮的——她没看见，所以没人替她说"干了"。
        import local_surface_observation as lso
        self.assertEqual(
            [seat["surface_band"] for seat in lso.seat_surfaces_for_place(
                f.instance, "park", now_iso=f.clock.iso())["seats"]], ["damp"])

        # 与此同时世界真相走完那段干燥：同一张椅子在公园已经干了。世界知道 ≠ 她知道。
        # 只推进一小时：这一段里没有任何店铺的营业状态换档，唯一在动的就是远处那张椅子的干湿。
        far = self.round("away:street_front:2", advance=60 * 60, because="the bench dries far away")
        self.assertEqual(far.get("outcome"), "QUIET", far)
        self.assertEqual(self.calls(), away_calls, "远处的干燥不许把她叫回来")
        self.assertEqual((far.get("reconsideration") or {}).get("reason_code"),
                         "SAME_STATE_ALREADY_CONSIDERED", far.get("reconsideration"))
        self.assertEqual(_surface_parts(far), "")
        truth = lso.seat_surfaces_for_place(f.instance, "park", now_iso=f.clock.iso())
        self.assertEqual([seat["surface_band"] for seat in truth["seats"]], ["dry"], truth)
        self.assertIsNone(lso.perceived_seat_surfaces(
            f.instance, current_location="street_front", now_iso=f.clock.iso()),
            "站在门前街，不许凭空知道公园那张椅子")

        # 一小时后再看：同一处境仍然安静，没有时钟兜底的重开。
        later = self.round("away:street_front:3", advance=3600, because="tick")
        self.assertEqual(later.get("outcome"), "QUIET", later)
        self.assertEqual(self.calls(), away_calls)
        print("AWAY place=%s far-band=dry local_surface_parts='' quiet-rounds=2 calls=%d"
              % (f.current_place(), self.calls() - away_calls))


if __name__ == "__main__":
    unittest.main()
