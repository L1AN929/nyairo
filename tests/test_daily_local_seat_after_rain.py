#!/usr/bin/env python3
"""Ch.41 §一/§二：雨停以后回去看——露天椅面还是湿的，门廊/室内先能干。

本文件补的是上一单留下的那条真缺口：世界自己的天气记录只存"当前档位 + 它何时被写入"，
于是"雨一变成晴，露天表面就判干"。这一单在世界自己的天气写入处（``set_local_weather``
与自主天气脉冲）补了一条最小锚点 ``environment.surface_soak``：这场雨什么时候写进来、
什么时候停、属于哪个世界。**读取侧一律不写**——不在她读椅子、打开界面、刷新时采样，
也不给老存档追写一段并不存在的雨史。

三层各证一段（同一份根、同一个世界，不混另一个存档）：

1. ``LocalSurfaceWorldTruthTest``（无 socket，真世界包 + 真 v0.4 命令入口）：座面世界真相。
   * 没天气记录、老存档没有退雨锚点 → 不出声，绝不假称湿或干；
   * 下着雨时：露天那张湿、室内那几张干（同一天下雨不改变屋里）；
   * **真正的转换点**：雨停那一刻之后 1 分钟仍是湿的，隔一阵变潮，按世界自己的干燥规则
     过完那段有界时间才变干；重复设置晴天、反复只读都不重置计时，再次下雨是一场新雨；
   * 离得远、换过作者世界（绑定对不上）都不泄漏这条事实。
2. ``DailyRoundSeatSurfaceTest``（真实 Life runtime + 真实 World 服务 + 注入时钟）：这一轮
   **真的**走到公园，现场那句话进入她能看到场景块；四条停留机会一条不少、``target`` 一个字
   不改；坐下仍走既有的 ``stay:`` 与 ``STAY_AT_OBSERVED_PLACE``，结算由 owner 自己的记录给出；
   雨停之后同一张椅子不是立刻判干。
"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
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

import local_surface_observation as lso  # noqa: E402
import v04_neighborhood_living as engine  # noqa: E402
from components.phone import v04_neighborhood_view as v04view  # noqa: E402

WORLD_PACKAGE = ROOT / "examples" / "worlds" / "daily_neighborhood_v1"

#: 同一份世界上的真实时刻：上午晴天、中午下雨、傍晚雨停、之后一路干过去。
CLEAR_MORNING = "2026-11-20T09:00:00+09:00"
RAIN_NOON = "2026-11-20T12:00:00+09:00"
RAIN_LATER = "2026-11-20T12:40:00+09:00"
#: 真正的转换点：世界自己的命令把「雨」换成「晴」的那一刻。
RAIN_STOPPED = "2026-11-20T18:05:00+09:00"
JUST_AFTER_STOP = "2026-11-20T18:06:00+09:00"      # 停了 1 分钟
STILL_DRIPPING = "2026-11-20T18:40:00+09:00"       # 停了 35 分钟
TURNS_DAMP = "2026-11-20T20:30:00+09:00"           # 停了 145 分钟
DRIED_OUT = "2026-11-20T22:00:00+09:00"            # 停了 235 分钟


def _set_weather(root: Path, weather: str, *, now_iso: str, op_key: str,
                 airflow: str = "medium") -> dict:
    """通过真实的 v0.4 命令入口（subject 侧、字段白名单、幂等键）改本地天气。"""

    status, envelope = v04view.mutate_v04_neighborhood_view(
        root,
        {"action": "set_local_weather", "weather": weather, "airflow": airflow,
         "operation_key": op_key},
        actor_side="subject", now_iso=now_iso)
    if status != 200 or not isinstance(envelope, dict):
        raise AssertionError("set_local_weather refused: %r %r" % (status, envelope))
    return envelope


def _seats(projected: dict) -> dict:
    return {str(item["object_id"]): item for item in (projected.get("seats") or [])}


def _state_path(root: Path) -> Path:
    return root / "world" / "v04_neighborhood_state.json"


def _soak_on_disk(root: Path) -> dict:
    doc = json.loads(_state_path(root).read_text(encoding="utf-8"))
    return dict(doc["environment"].get("surface_soak") or {})


class LocalSurfaceWorldTruthTest(unittest.TestCase):
    """世界真相：同一份世界包 + 同一份 v0.4 天气记录，一个地点一张座面地算。"""

    def setUp(self) -> None:
        self._dir = Path(tempfile.mkdtemp(prefix="lso-truth-"))
        self.addCleanup(shutil.rmtree, str(self._dir), True)
        shutil.copytree(WORLD_PACKAGE, self._dir / "world-package")
        self.root = self._dir
        self.assertEqual(lso.package_dir_for_zero_write(self.root), self._dir / "world-package")

    def _bench(self, now_iso: str, place: str = "park") -> dict:
        return _seats(lso.seat_surfaces_for_place(self.root, place, now_iso=now_iso))["bench_park"]

    # -- 1. 没有依据：不出声 ----------------------------------------------------

    def test_a_world_without_a_weather_record_makes_no_claim(self):
        env = lso.read_environment_zero_write(self.root)
        self.assertIs(env["available"], False, env)
        self.assertEqual(env["reason_code"], "WEATHER_STATE_MISSING", env)

        # 家具本身仍然是从包里读出来的真实一张（不是我们替它编的存在），但档位是 unknown：
        projected = lso.seat_surfaces_for_place(self.root, "park", now_iso=RAIN_LATER)
        bench = _seats(projected)["bench_park"]
        self.assertEqual(bench["exposure"], "open_air", bench)
        self.assertEqual(bench["surface_band"], "unknown", bench)
        self.assertIsNone(bench["basis"]["weather"], bench)
        # 这一轮不会有人把"看不清"塞进她的现场：旧调用保持安静。
        self.assertIsNone(lso.perceived_seat_surfaces(
            self.root, current_location="park", now_iso=RAIN_LATER))

    # -- 2. 下着雨：露天的湿、屋檐下与室内的干 ----------------------------------

    def test_only_the_seat_under_open_sky_gets_wet_in_the_same_rain(self):
        _set_weather(self.root, "rain", now_iso=RAIN_NOON, op_key="lso-rain-noon")

        park = _seats(lso.seat_surfaces_for_place(self.root, "park", now_iso=RAIN_LATER))
        self.assertEqual(list(park), ["bench_park"], park)
        bench = park["bench_park"]
        self.assertEqual(bench["exposure"], "open_air", bench)
        self.assertEqual(bench["surface_band"], "wet", bench)
        self.assertIn("湿", bench["observable_note_cn"])
        # 那句话里的时长是真算出来的：世界自己的记录说这场雨 12:00 就写进去了。
        self.assertEqual(bench["basis"]["weather"], "rain", bench)
        self.assertEqual(bench["basis"]["weather_since"], RAIN_NOON, bench)
        self.assertEqual(bench["basis"]["wet_for_minutes"], 40, bench)
        self.assertIn("world/v04_neighborhood_state.json#environment",
                      bench["basis"]["weather_source"])
        # 她就在这儿：这条事实才附得上。
        self.assertIsNotNone(lso.perceived_seat_surfaces(
            self.root, current_location="park", now_iso=RAIN_LATER))

        # 同一场雨、同一个时刻：屋里的椅子不会跟着湿。
        cafe = _seats(lso.seat_surfaces_for_place(self.root, "cafe", now_iso=RAIN_LATER))
        self.assertTrue(cafe, "cafe 自己的家具应当被读到")
        for object_id, seat in cafe.items():
            self.assertEqual(seat["exposure"], "indoor", seat)
            self.assertEqual(seat["surface_band"], "dry", seat)
            self.assertIn("干", seat["observable_note_cn"])
            # v0.4 六分片把 cafe 映射成露天街角——那只是参考事实，不参与判档。
            self.assertEqual(seat["basis"]["v04_slice_shelter"], "open_air", seat)

        # 没声明"可以坐下"的地点不会凭空长出一张座面。
        self.assertEqual(lso.seat_surfaces_for_place(
            self.root, "reading_point", now_iso=RAIN_LATER)["seats"], [])
        self.assertEqual(lso.seat_surfaces_for_place(
            self.root, "street_front", now_iso=RAIN_LATER)["seats"], [])

    # -- 3. 离得远：世界知道 ≠ 她知道 -------------------------------------------

    def test_away_from_the_place_she_learns_nothing_about_that_seat(self):
        _set_weather(self.root, "rain", now_iso=RAIN_NOON, op_key="lso-rain-noon")
        bench_id = _seats(lso.seat_surfaces_for_place(
            self.root, "park", now_iso=RAIN_LATER))["bench_park"]["object_id"]
        for elsewhere in ("home", "street_front", "street_corner", "", "not_in_this_world"):
            projected = lso.perceived_seat_surfaces(
                self.root, current_location=elsewhere, now_iso=RAIN_LATER)
            self.assertIsNone(projected, "站在 %r 时不该凭空知道公园那张长椅的干湿" % elsewhere)
        # 站在别的地点，她看见的只能是**那个地点自己的**表面，绝不夹带公园那张。
        seen_elsewhere = lso.perceived_seat_surfaces(
            self.root, current_location="cafe", now_iso=RAIN_LATER)
        self.assertEqual(seen_elsewhere["location_id"], "cafe", seen_elsewhere)
        self.assertNotIn(bench_id, _seats(seen_elsewhere), seen_elsewhere)
        # 世界真相本身当然还在——差别正是"谁在场"。
        self.assertEqual(
            _seats(lso.seat_surfaces_for_place(self.root, "park", now_iso=RAIN_LATER))
            [bench_id]["surface_band"], "wet")

    # -- 4. 真正的转换点：雨停之后，露天椅面不是立刻判干 ------------------------

    def test_after_the_rain_stops_the_open_seat_stays_wet_for_a_bounded_stretch(self):
        _set_weather(self.root, "rain", now_iso=RAIN_NOON, op_key="lso-rain-noon")
        self.assertEqual(self._bench(RAIN_LATER)["surface_band"], "wet")

        # 变化源：真实的 set_local_weather 命令把雨换成晴——这就是那条转换点。
        _set_weather(self.root, "clear", now_iso=RAIN_STOPPED, op_key="lso-rain-stops")
        soak = _soak_on_disk(self.root)
        self.assertEqual(soak.get("ended_at"), RAIN_STOPPED, soak)
        self.assertEqual(soak.get("soaked_at"), RAIN_NOON, soak)
        self.assertEqual(soak.get("spell_weather"), "rain", soak)
        self.assertEqual(soak.get("world"), engine.resolve_world_binding_id_zero_write(self.root),
                         soak)

        # 1 分钟之后：天晴了，但椅面还湿着——这不是"变晴"能抹掉的。
        just_after = self._bench(JUST_AFTER_STOP)
        self.assertEqual(just_after["surface_band"], "wet", just_after)
        self.assertEqual(just_after["basis"]["residual_lane"], "residual", just_after)
        self.assertEqual(just_after["basis"]["minutes_since_rain_end"], 1, just_after)
        self.assertEqual(just_after["basis"]["rain_end_anchor"]["ended_at"], RAIN_STOPPED,
                         just_after)
        self.assertEqual(just_after["basis"]["rain_end_anchor_source"],
                         "environment.surface_soak", just_after)
        self.assertIn("湿", just_after["observable_note_cn"])
        # 干燥用的完全是世界自己的规则：露天+晴 28%/小时（中气流），淋透 100% 到 5% 是 204 分钟。
        self.assertEqual(just_after["basis"]["drying_rate_per_hour"], -28.0, just_after)
        self.assertEqual(just_after["basis"]["drying_minutes_to_dry"], 204, just_after)

        # 35 分钟：还是湿的（淋透的水没那么快走）。
        self.assertEqual(self._bench(STILL_DRIPPING)["surface_band"], "wet")
        # 145 分钟：湿转潮——不是干的。
        damp = self._bench(TURNS_DAMP)
        self.assertEqual(damp["surface_band"], "damp", damp)
        self.assertIn("潮", damp["observable_note_cn"])
        # 235 分钟：世界规则说到这儿才干。
        dried = self._bench(DRIED_OUT)
        self.assertEqual(dried["surface_band"], "dry", dried)
        self.assertIn("干", dried["observable_note_cn"])
        self.assertEqual(dried["basis"]["minutes_since_rain_end"], 235, dried)
        # 干是"停了 235 分钟之后干的"，不是"天晴了所以干"。
        self.assertEqual(dried["basis"]["rain_end_anchor"]["ended_at"], RAIN_STOPPED, dried)

    # -- 5. 重复写晴天、反复只读，都不重置计时 ----------------------------------

    def test_repeated_clear_writes_and_reads_do_not_restart_the_clock(self):
        _set_weather(self.root, "rain", now_iso=RAIN_NOON, op_key="lso-rain-noon")
        _set_weather(self.root, "clear", now_iso=RAIN_STOPPED, op_key="lso-rain-stops")
        before = _state_path(self.root).read_bytes()

        # 只读：读几次都不许写盘，更不许"提前干"。
        for moment in (JUST_AFTER_STOP, "2026-11-20T18:20:00+09:00",
                       "2026-11-20T19:00:00+09:00"):
            lso.perceived_seat_surfaces(self.root, current_location="park", now_iso=moment)
            self._bench(moment)
        self.assertEqual(_state_path(self.root).read_bytes(), before,
                         "只读不许改世界状态：不在她读椅子时采样/写历史")

        # 再写一次晴天（真实的幂等命令）：这是又一次成功的环境写入，但不是一场新雨。
        _set_weather(self.root, "clear", now_iso="2026-11-20T20:00:00+09:00",
                     op_key="lso-clear-again")
        self.assertEqual(_soak_on_disk(self.root).get("ended_at"), RAIN_STOPPED,
                         "晴天重复写不能把退雨时刻往后推")
        # 计时没有被重置：20:30 仍然是潮，而不是"刚停所以湿"。
        self.assertEqual(self._bench(TURNS_DAMP)["surface_band"], "damp")
        self.assertEqual(self._bench(DRIED_OUT)["surface_band"], "dry")

        # 中间那次晴转晴的写入也没有伪造一段新的雨史：起点仍然是这场雨自己的起点。
        self.assertEqual(_soak_on_disk(self.root).get("soaked_at"), RAIN_NOON)

    # -- 6. 老存档、异世界：不猜 -------------------------------------------------

    def test_a_legacy_save_without_the_anchor_makes_no_claim_either_way(self):
        _set_weather(self.root, "rain", now_iso=RAIN_NOON, op_key="lso-rain-noon")
        _set_weather(self.root, "clear", now_iso=RAIN_STOPPED, op_key="lso-rain-stops")
        # 模拟一份这单之前写的存档：天气是晴，但没有退雨锚点。
        doc = json.loads(_state_path(self.root).read_text(encoding="utf-8"))
        doc["environment"].pop("surface_soak", None)
        _state_path(self.root).write_text(
            json.dumps(doc, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8")

        legacy = self._bench(JUST_AFTER_STOP)
        self.assertEqual(legacy["surface_band"], "unknown", legacy)
        self.assertEqual(legacy["basis"]["residual_reason_code"], "RAIN_END_RECORD_MISSING",
                         legacy)
        self.assertIsNone(legacy["basis"]["rain_end_anchor"], legacy)
        # 没有依据就不出声：绝不假称湿，也不假称干。
        self.assertIsNone(lso.perceived_seat_surfaces(
            self.root, current_location="park", now_iso=JUST_AFTER_STOP))

        # 但"此刻正在下雨"本来就是真实记录，老存档照样算得出来。
        doc["environment"]["weather"] = "rain"
        doc["environment"]["updated_at"] = "2026-11-21T07:00:00+09:00"
        _state_path(self.root).write_text(
            json.dumps(doc, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8")
        raining = self._bench("2026-11-21T07:20:00+09:00")
        self.assertEqual(raining["surface_band"], "wet", raining)

        # 老存档第一次遇到真实退雨：从那一刻起才有锚点（不追写臆想的历史）。
        _set_weather(self.root, "clear", now_iso="2026-11-21T08:00:00+09:00",
                     op_key="lso-legacy-stop")
        after = self._bench("2026-11-21T08:02:00+09:00")
        self.assertEqual(after["surface_band"], "wet", after)
        self.assertEqual(after["basis"]["rain_end_anchor"]["ended_at"],
                         "2026-11-21T08:00:00+09:00", after)
        self.assertEqual(after["basis"]["rain_end_anchor"]["soaked_at"],
                         "2026-11-21T07:00:00+09:00", after)

    def test_another_author_world_in_the_same_root_is_not_this_worlds_rain(self):
        _set_weather(self.root, "rain", now_iso=RAIN_NOON, op_key="lso-rain-noon")
        _set_weather(self.root, "clear", now_iso=RAIN_STOPPED, op_key="lso-rain-stops")
        self.assertEqual(self._bench(JUST_AFTER_STOP)["surface_band"], "wet")

        # 同一个数据根被指向了另一个作者世界：那份天气记录不属于这个世界的椅子。
        world_state = self.root / "data" / "world" / "world_state.json"
        world_state.parent.mkdir(parents=True, exist_ok=True)
        world_state.write_text(json.dumps({"world_id": "another_author_world", "revision": 1,
                                           "current_place_id": "park"}), encoding="utf-8")
        self.addCleanup(lambda: world_state.unlink(missing_ok=True))

        foreign = self._bench(JUST_AFTER_STOP)
        self.assertEqual(foreign["surface_band"], "unknown", foreign)
        self.assertEqual(foreign["basis"]["residual_reason_code"], "WORLD_BINDING_MISMATCH",
                         foreign)
        self.assertIsNone(lso.perceived_seat_surfaces(
            self.root, current_location="park", now_iso=JUST_AFTER_STOP))
        # 绑定回来又是同一份世界：那条事实照旧。
        world_state.unlink()
        self.assertEqual(self._bench(JUST_AFTER_STOP)["surface_band"], "wet")

    # -- 7. 再次下雨：真实新条件接续，不是旧锚点续命 ----------------------------

    def test_a_second_real_rain_starts_a_new_spell(self):
        _set_weather(self.root, "rain", now_iso=RAIN_NOON, op_key="lso-rain-noon")
        _set_weather(self.root, "clear", now_iso=RAIN_STOPPED, op_key="lso-rain-stops")
        self.assertEqual(self._bench(DRIED_OUT)["surface_band"], "dry")

        # 夜里又下起来：这是一场新的雨，锚点从此归它。
        _set_weather(self.root, "rain", now_iso="2026-11-20T23:00:00+09:00",
                     op_key="lso-rain-again")
        soak = _soak_on_disk(self.root)
        self.assertIsNone(soak.get("ended_at"), soak)
        self.assertEqual(soak.get("soaked_at"), "2026-11-20T23:00:00+09:00", soak)
        raining = self._bench("2026-11-20T23:30:00+09:00")
        self.assertEqual(raining["surface_band"], "wet", raining)
        self.assertEqual(raining["basis"]["wet_for_minutes"], 30, raining)

        # 这场雨再停：新的退雨时刻，从这一刻重新算残余湿滞。
        _set_weather(self.root, "clear", now_iso="2026-11-21T00:10:00+09:00",
                     op_key="lso-rain-stops-again")
        soak = _soak_on_disk(self.root)
        self.assertEqual(soak.get("ended_at"), "2026-11-21T00:10:00+09:00", soak)
        self.assertEqual(soak.get("soaked_at"), "2026-11-20T23:00:00+09:00", soak)
        fresh = self._bench("2026-11-21T00:15:00+09:00")
        self.assertEqual(fresh["surface_band"], "wet", fresh)
        self.assertEqual(fresh["basis"]["minutes_since_rain_end"], 5, fresh)

    # -- 8. 毛毛雨：停下之后是潮，不是湿透 --------------------------------------

    def test_a_drizzle_leaves_dampness_not_a_soaked_seat(self):
        _set_weather(self.root, "drizzle", now_iso=RAIN_NOON, op_key="lso-drizzle")
        raining = self._bench(RAIN_LATER)
        self.assertEqual(raining["surface_band"], "damp", raining)
        _set_weather(self.root, "clear", now_iso=RAIN_STOPPED, op_key="lso-drizzle-stops")
        after = self._bench(JUST_AFTER_STOP)
        self.assertEqual(after["surface_band"], "damp", after)
        self.assertEqual(_soak_on_disk(self.root).get("spell_weather"), "drizzle")
        # 潮这档按同一条规则也会走完：约 75 分钟后是干的。
        self.assertEqual(self._bench("2026-11-20T19:30:00+09:00")["surface_band"], "dry")


def _posix_only():
    from test_one_day_life import posix_only
    return posix_only


@_posix_only()
class DailyRoundSeatSurfaceTest(unittest.TestCase):
    """真实日常入口：同一实例、同一注入时钟、真 World 服务上的那一段。"""

    def setUp(self) -> None:
        import test_world_neighborhood_life as nb

        self.fixture = nb.NeighborhoodFixture()
        self.addCleanup(self.fixture.close)

    def _to_park(self) -> None:
        field = self.fixture
        field.travel("street_front")
        field.travel("street_corner")
        field.travel("park")
        self.assertEqual(field.current_place(), "park")

    # -- 现场看得见 + 选择一条不少 ---------------------------------------------

    def test_the_rainy_park_round_shows_the_seat_and_keeps_every_choice(self):
        field = self.fixture
        _set_weather(field.instance, "rain", now_iso=field.clock.iso(), op_key="lso-rain-round")

        # 出门：每一段都真的走，位置由 owner 自己确认。
        field.travel("street_front")
        self.assertIsNone(field.provider.last_local_surface,
                          "在门前街上不该带着公园那条停留点的事实")
        field.travel("street_corner")
        field.travel("park")
        self.assertEqual(field.current_place(), "park")

        surface = field.provider.last_local_surface
        self.assertIsInstance(surface, dict, surface)
        self.assertEqual(surface["location_id"], "park", surface)
        self.assertEqual(len(surface["seats"]), 1, surface)
        bench = surface["seats"][0]
        self.assertEqual(bench["exposure"], "open_air", bench)
        self.assertEqual(bench["surface_band"], "wet", bench)
        self.assertIn("湿", bench["observable_note_cn"])

        # 这句话真的进了她这一轮能看见的场景块（同一次观察，没有第二次读取）。
        context = field.provider.daily_life_context(limit=8)
        self.assertEqual(context["surface"]["place_id"], "park", context.get("surface"))
        self.assertEqual(context["surface"]["seats"][0]["surface_band"], "wet")
        self.assertEqual(context["surface"]["seats"][0]["object_id"], bench["object_id"])
        import life_live_context_view as llcv
        prompt_block = llcv.bound_for_prompt(llcv.read_live_context(field.provider, limit=8))
        self.assertEqual(prompt_block["surface"]["seats"][0]["surface_band"], "wet",
                         prompt_block.get("surface"))

        # 选择一条不少：坐下、看看周围、走一走、看路人，外加能离开的那一步。
        views = [dict(item) for item in (field.provider.last_opportunity_view or [])]
        stays = [item for item in views if str(item.get("target_ref") or "").startswith("stay:")]
        self.assertEqual(sorted(str(item["target_ref"]) for item in stays),
                         sorted(["stay:park:SIT:300", "stay:park:LOOK_AROUND:180",
                                 "stay:park:WALK:240", "stay:park:PEOPLE_WATCH:180"]), stays)
        self.assertTrue(any(str(item.get("target_ref") or "").startswith("place:")
                            for item in views), "离开公园那一步也应当仍然可选")
        # 每条停留都带着现场那句话，但 target/机会 id 一个字没改（不强制、不禁坐）。
        for item in stays:
            self.assertIn("湿", str(item.get("reason_hint_cn") or ""), item)
            self.assertEqual(item["location_id"], "park", item)
            local = item.get("local_surface")
            self.assertIsInstance(local, dict, item)
            self.assertEqual(local["seats"][0]["surface_band"], "wet", item)
        # 现场那句话只描述，不是指令：没有"别坐/应该坐"。
        for item in stays:
            hint = str(item.get("reason_hint_cn") or "")
            for word in ("别坐", "不要坐", "应该坐", "必须"):
                self.assertNotIn(word, hint)

    # -- 雨停之后走同样一条路：椅面还湿，四步照旧 ------------------------------

    def test_after_the_rain_stops_the_same_seat_is_not_dry_yet_and_choices_survive(self):
        field = self.fixture
        _set_weather(field.instance, "rain", now_iso=field.clock.iso(), op_key="lso-rain-sit")
        self._to_park()

        started = field.start_stay("lso:park:stay")
        info = dict(started["stay"])
        self.assertEqual(info.get("phase"), "START", info)
        self.assertEqual(int(info.get("planned_seconds") or 0), 300, info)
        self.assertEqual(info.get("place"), "park", info)
        self.assertEqual(info.get("affordance"), "SIT", info)
        # 停留是 Life 自己的内部 checkpoint，不是 World 的 SIT 动词，也不发奖励。
        self.assertEqual(field.activity(started["activity"]).get("status"), "ACTIVE")

        ended = field.finish_stay(started)
        stay = dict(ended.get("stay") or {})
        self.assertEqual(stay.get("phase"), "END", stay)
        self.assertEqual(ended.get("progress_state"), "COMPLETION_ELIGIBLE", ended)
        self.assertGreaterEqual(int(stay.get("elapsed_seconds") or 0), 300, stay)
        self.assertEqual(field.activity(started["activity"]).get("status"), "COMPLETED")

        # 同一地点、同一个下午：世界自己的天气记录换成晴——这是**真正的转换点**。
        _set_weather(field.instance, "clear", now_iso=field.clock.iso(), op_key="lso-clear-sit")
        field.clock.advance(60, because="lso:clear:1min")
        field.provider()
        just_after = field.provider.last_local_surface
        self.assertIsInstance(just_after, dict, just_after)
        # 天晴了，椅面还湿着：不是"变晴 = 已干透"。
        self.assertIn(just_after["seats"][0]["surface_band"], ("wet", "damp"), just_after)
        self.assertEqual(just_after["seats"][0]["exposure"], "open_air", just_after)
        self.assertEqual(just_after["seats"][0]["basis"]["minutes_since_rain_end"], 1,
                         just_after)
        hint = [str(item.get("reason_hint_cn") or "")
                for item in (field.provider.last_opportunity_view or [])
                if str(item.get("target_ref") or "").startswith("stay:")]
        self.assertTrue(hint and all("湿" in text or "潮" in text for text in hint), hint)

        # 隔一阵再看：世界规则时间跑完，同一张椅子才变干；四步仍然一条不少。
        field.clock.advance(4 * 3600, because="lso:clear:drying")
        field.provider()
        later = field.provider.last_local_surface
        self.assertIsInstance(later, dict, later)
        self.assertEqual(later["seats"][0]["surface_band"], "dry", later)
        self.assertEqual(later["seats"][0]["exposure"], "open_air", later)
        offers = [str(item.get("target_ref") or "")
                  for item in (field.provider.last_opportunity_view or [])
                  if str(item.get("target_ref") or "").startswith("stay:")]
        self.assertEqual(sorted(offers),
                         sorted(["stay:park:SIT:300", "stay:park:LOOK_AROUND:180",
                                 "stay:park:WALK:240", "stay:park:PEOPLE_WATCH:180"]), offers)
        print("LSO park=%s planned=%s elapsed=%s band_after_stop=%s band_dried=%s"
              % (info.get("place"), info.get("planned_seconds"),
                 stay.get("elapsed_seconds"), just_after["seats"][0]["surface_band"],
                 later["seats"][0]["surface_band"]))


if __name__ == "__main__":
    unittest.main()
