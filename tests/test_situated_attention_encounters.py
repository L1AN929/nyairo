#!/usr/bin/env python3
"""Ch.23 §一：关切也改变「同一处、同一组真实可见物上先注意到什么」。

覆盖：
* ``_scene_readable_cues`` 只读复用 ``attention_view_projector.build_attention_view``；
  房间状态文件不存在时返回空——绝不用 ``default_attention_stance_containment_state()``
  的默认书桌场景冒充此刻的房间；
* 同一处（``bookshelf`` / ``study_room``）两个有效物件，在两条真实关切入口
  （``sketch_day_direction`` 与 ``plant_future_question``）下各自排到第一位，
  顺序真的变了，不是永久固定头几个；
* 映射到 ``living_room`` 的跨房间物件、关着抽屉里的物件，在任何关切下都不出现；
* 未翻阅的伴侣材料只有标题/主题参与匹配（``surface_only``），翻开之后正文才参与
  （``body_read``）；只有封面的材料面同样只算 ``surface_only``；
* 顺序不等于已读：两次不同关切跑完，``revision`` / ``seen_pages`` / ``opened_pages``
  不变，root 下文件快照（size/mtime/sha256）完全一致，``llm_calls == 0``；
* 普通入口可达：``read_v03_encounters_view`` 主体视角的 ``attention_cues`` 与引擎
  投影一致，伴侣视角没有这个键。

Run (WSL):
``PYTHONDONTWRITEBYTECODE=1 python -B -m unittest tests.test_situated_attention_encounters -v``
"""

from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any, Sequence

ROOT = Path(__file__).resolve().parents[1]
for _entry in (
    str(ROOT),
    str(ROOT / "components"),
    str(ROOT / "components" / "life" / "scripts"),
    str(ROOT / "tests"),
    str(ROOT / "scripts"),
):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

from components.life.scripts import life_attention_stance_containment as stance_owner  # noqa: E402
from components.life.scripts import v03_epistemic_encounters as enc_engine  # noqa: E402
from components.life.scripts import v08_emergent_echoes as echoes_engine  # noqa: E402
from components.phone import v03_encounters_view as enc_view  # noqa: E402

T0 = "2026-11-16T09:00:00+08:00"
T1 = "2026-11-16T10:00:00+08:00"
T2 = "2026-11-16T11:00:00+08:00"

#: 同一处（书架 / 书房）的两个有效物件。
WINDOW_FRAME_ITEM = "window_frame_sample"
NIGHT_PRINT_ITEM = "night_scene_print"
#: 必须永远不出现的两个物件：跨房间 / 关着的抽屉内部。
OUT_OF_ROOM_ITEM = "sofa_night_sketch"
CLOSED_DRAWER_ITEM = "drawer_joinery_note"
#: 只有封面的材料面（Supply 侧真实挂载）。
SUPPLY_SCOPE_REF = "supply:riverbank_atlas"


def _snapshot(root: Path) -> dict[str, tuple[int, int, str]]:
    snap: dict[str, tuple[int, int, str]] = {}
    if not root.exists():
        return snap
    for path in sorted(root.rglob("*")):
        rel = str(path.relative_to(root)).replace("\\", "/")
        stat = path.lstat()
        if path.is_file() and not path.is_symlink():
            snap[rel] = (
                int(stat.st_size),
                int(stat.st_mtime_ns),
                hashlib.sha256(path.read_bytes()).hexdigest(),
            )
        else:
            snap[rel] = (0, int(stat.st_mtime_ns), "dir")
    return snap


def _containment_state_doc() -> dict[str, Any]:
    """真实落到 ``life/attention_stance_containment.json`` 的房间状态。"""

    return {
        "schema": stance_owner.ATTENTION_STANCE_CONTAINMENT_SCHEMA,
        "schema_version": stance_owner.STATE_SCHEMA_VERSION,
        "revision": 3,
        "updated_at": T0,
        "origin_writer": "owner",
        "stance_domain": {
            "stances": [],
            "source_registry": {},
            "withdrawn_sources": {},
            "active_stance_ids": [],
            "obtained_pages_by_scope": {},
        },
        "containment_domain": {
            "subject_place_id": "bookshelf",
            "subject_room_id": "study_room",
            "subject_present": True,
            "hand_slots": {"left_hand": None, "right_hand": None},
            "containers": [
                {
                    "container_id": "bookshelf_drawer",
                    "label": "书架抽屉",
                    "place_id": "bookshelf",
                    "room_id": "study_room",
                    "parent_container_id": None,
                    "capacity": 2,
                    "accepted_classes": ["small_item", "stationery"],
                    "open_state": "closed",
                    "contents_visibility": "closed",
                    "portable": False,
                    "drinkware": False,
                    "subject_last_seen_place": "bookshelf",
                    "subject_last_seen_at": None,
                    "not_at_last_seen_place": False,
                    "private_impression_note": None,
                }
            ],
            "items": [
                {
                    # 同一处，物 1：窗框方向的实物样板。
                    "item_id": WINDOW_FRAME_ITEM,
                    "label": "窗框木料样板",
                    "item_class": "small_item",
                    "owner": "subject",
                    "placement_kind": "surface",
                    "place_id": "bookshelf",
                    "parent_container_id": None,
                    "held_in_hand": None,
                    "subject_last_seen_place": "bookshelf",
                    "subject_last_seen_at": None,
                    "not_at_last_seen_place": False,
                    "private_impression_note": None,
                },
                {
                    # 同一处，物 2：夜景方向的样片。
                    "item_id": NIGHT_PRINT_ITEM,
                    "label": "夜景样片",
                    "item_class": "small_item",
                    "owner": "subject",
                    "placement_kind": "surface",
                    "place_id": "bookshelf",
                    "parent_container_id": None,
                    "held_in_hand": None,
                    "subject_last_seen_place": "bookshelf",
                    "subject_last_seen_at": None,
                    "not_at_last_seen_place": False,
                    "private_impression_note": None,
                },
                {
                    # 另一间房（sofa_side -> living_room）：标题命中也必须看不见。
                    "item_id": OUT_OF_ROOM_ITEM,
                    "label": "夜景速写草稿",
                    "item_class": "small_item",
                    "owner": "subject",
                    "placement_kind": "surface",
                    "place_id": "sofa_side",
                    "parent_container_id": None,
                    "held_in_hand": None,
                    "subject_last_seen_place": "sofa_side",
                    "subject_last_seen_at": None,
                    "not_at_last_seen_place": False,
                    "private_impression_note": None,
                },
                {
                    # 关着的抽屉内部：标题命中也必须看不见。
                    "item_id": CLOSED_DRAWER_ITEM,
                    "label": "窗框榫卯笔记",
                    "item_class": "stationery",
                    "owner": "subject",
                    "placement_kind": "container",
                    "place_id": "bookshelf",
                    "parent_container_id": "bookshelf_drawer",
                    "held_in_hand": None,
                    "subject_last_seen_place": "bookshelf",
                    "subject_last_seen_at": None,
                    "not_at_last_seen_place": False,
                    "private_impression_note": None,
                },
            ],
            "cohabitation": {"suggestions": [], "loans": {}, "lamp_preview": None},
        },
        "operation_receipts": [],
    }


def _window_frame_direction() -> dict[str, Any]:
    return {
        "action": "sketch_day_direction",
        "horizon_note_cn": "想把窗框木料的接缝打磨到能上蜡",
        "next_decision_boundary_cn": "打磨完再决定要不要换一块木料",
        "bound_ref": "work:window_frame",
        "visibility": "private",
    }


def _night_light_question() -> dict[str, Any]:
    return {
        "action": "plant_future_question",
        "question_cn": "夜景样片里的灯色是不是太新了",
        "anchor_kind": "topic",
        "anchor_ref": "topic:night_light",
        "keywords": ["夜景"],
    }


def _inlay_question() -> dict[str, Any]:
    return {
        "action": "plant_future_question",
        "question_cn": "螺钿反光在夜里怎么留住",
        "anchor_kind": "topic",
        "anchor_ref": "topic:inlay_glow",
        "keywords": ["螺钿"],
    }


def _old_town_question() -> dict[str, Any]:
    return {
        "action": "plant_future_question",
        "question_cn": "旧城散步该先走哪条巷子",
        "anchor_kind": "topic",
        "anchor_ref": "topic:old_town_walk",
        "keywords": ["旧城"],
    }


def _riverbank_question() -> dict[str, Any]:
    return {
        "action": "plant_future_question",
        "question_cn": "河岸测绘该怎么标水位",
        "anchor_kind": "topic",
        "anchor_ref": "topic:riverbank",
        "keywords": ["河岸"],
    }


class SituatedAttentionLensTest(unittest.TestCase):
    """真实 root 布局 + 真实写入口，不碰任何真实实例。"""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="v03-situated-")
        self.base = Path(self._tmp.name)
        self._roots: list[Path] = []

    def tearDown(self) -> None:
        self._tmp.cleanup()

    # -- fixtures -------------------------------------------------------------

    def _build_root(
        self,
        name: str,
        *,
        layout: bool = True,
        supply_titles: Sequence[str] = (),
        concerns: Sequence[dict[str, Any]] = (),
    ) -> Path:
        root = self.base / name
        for sub in ("life", "supply", "phone"):
            (root / sub).mkdir(parents=True, exist_ok=True)
        if layout:
            stance_owner.write_attention_stance_containment_state(root, _containment_state_doc())
        if supply_titles:
            (root / "supply" / "reading_materials.json").write_text(
                json.dumps(
                    {
                        "materials": [
                            {
                                "scope_ref": SUPPLY_SCOPE_REF,
                                "title": title,
                                "source_revision": "v1",
                            }
                            for title in supply_titles
                        ]
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
        # 透镜必须有落盘的遇见状态才会工作；这条本身不参与任何关切匹配。
        enc_engine.apply_encounters_mutation(
            root,
            {
                "action": "record_first_glance",
                "target_ref": "reading:tide_sketch",
                "target_title_cn": "潮位速写小样",
                "seen_pages": [1],
                "total_pages": 4,
                "current_impression_cn": "颜色偏灰，等干透再看",
            },
            actor_side="subject",
            now_iso=T0,
        )
        for payload in concerns:
            echoes_engine.apply_emergent_echoes_mutation(
                root, payload, actor_side="subject", now_iso=T1
            )
        self._roots.append(root)
        return root

    def _cues(self, root: Path) -> list[dict[str, Any]]:
        return enc_engine.project_concern_driven_attention_zero_write(root)

    def _drop_partner_material(self, root: Path) -> str:
        projection, _status = enc_engine.apply_encounters_mutation(
            root,
            {
                "action": "drop_shared_material",
                "title_cn": "旧城散步笔记",
                "excerpt_cn": "内页反复比较螺钿反光与路灯的关系",
                "topic_tag": "散步",
                "page_count": 3,
            },
            actor_side="partner",
            now_iso=T0,
        )
        return projection["shared_materials"][0]["material_id"]

    # -- 1. 同一处、同一组物件，关切一换顺序就换 -------------------------------

    def test_01_same_place_flips_with_the_real_concern(self) -> None:
        frame_root = self._build_root("frame", concerns=[_window_frame_direction()])
        night_root = self._build_root("night", concerns=[_night_light_question()])

        frame_cues = self._cues(frame_root)
        night_cues = self._cues(night_root)
        self.assertTrue(frame_cues, "窗框方向必须能在书架上排到东西")
        self.assertTrue(night_cues, "夜景问题必须能在书架上排到东西")

        self.assertEqual([cue["ref"] for cue in frame_cues], [WINDOW_FRAME_ITEM])
        self.assertEqual([cue["ref"] for cue in night_cues], [NIGHT_PRINT_ITEM])
        self.assertNotEqual(
            [cue["ref"] for cue in frame_cues],
            [cue["ref"] for cue in night_cues],
            "同一处、同一组物件，不同关切必须排到不同线索",
        )

        top = frame_cues[0]
        self.assertEqual(top["source_kind"], "visible_cue")
        self.assertEqual(top["title_cn"], "窗框木料样板")
        self.assertEqual(top["observed_scope"], "visible_now")
        self.assertEqual(top["cue_kind"], "visible_item")
        self.assertEqual(top["place_id"], "bookshelf")
        self.assertGreater(top["overlap_score"], 0)

        night_top = night_cues[0]
        self.assertEqual(night_top["source_kind"], "visible_cue")
        self.assertEqual(night_top["title_cn"], "夜景样片")
        self.assertEqual(night_top["cue_kind"], "visible_item")

    # -- 2. 跨房间 / 关着的抽屉永远不进候选 ------------------------------------

    def test_02_out_of_room_and_closed_drawer_never_surface(self) -> None:
        frame_root = self._build_root("gate-frame", concerns=[_window_frame_direction()])
        night_root = self._build_root("gate-night", concerns=[_night_light_question()])

        # 先证明两个物件真的在状态里（所以「不出现」是闸门，不是没摆上）。
        state, reason, exists = stance_owner.read_attention_stance_containment_state(frame_root)
        self.assertIsNone(reason)
        self.assertTrue(exists)
        by_id = {row["item_id"]: row for row in state["containment_domain"]["items"]}
        self.assertIn("夜景", by_id[OUT_OF_ROOM_ITEM]["label"])
        self.assertIn("窗框", by_id[CLOSED_DRAWER_ITEM]["label"])
        self.assertEqual(by_id[CLOSED_DRAWER_ITEM]["parent_container_id"], "bookshelf_drawer")

        for root in (frame_root, night_root):
            refs = [cue["ref"] for cue in self._cues(root)]
            self.assertNotIn(OUT_OF_ROOM_ITEM, refs)
            self.assertNotIn(CLOSED_DRAWER_ITEM, refs)

    # -- 3. 未翻阅的材料只有标题/主题参与匹配 ---------------------------------

    def test_03_unopened_material_is_surface_only_until_really_opened(self) -> None:
        # 只有正文里才有「螺钿」：封着的时候不许匹配。
        sealed_root = self._build_root("sealed", concerns=[_inlay_question()])
        sealed_material_id = self._drop_partner_material(sealed_root)
        sealed_refs = [cue["ref"] for cue in self._cues(sealed_root)]
        self.assertNotIn(sealed_material_id, sealed_refs)

        # 标题可读：标题命中的那一条必须标成 surface_only，且不带 opened_pages。
        titled_root = self._build_root("titled", concerns=[_old_town_question()])
        material_id = self._drop_partner_material(titled_root)
        titled_cues = {cue["ref"]: cue for cue in self._cues(titled_root)}
        self.assertIn(material_id, titled_cues)
        self.assertEqual(titled_cues[material_id]["source_kind"], "shared_material")
        self.assertEqual(titled_cues[material_id]["observed_scope"], "surface_only")
        self.assertNotIn("opened_pages", titled_cues[material_id])

        # 真的翻开一页之后，正文才允许参与匹配，并标成 body_read。
        enc_engine.apply_encounters_mutation(
            titled_root,
            {
                "action": "open_or_use_shared_material",
                "material_id": material_id,
                "mode": "open_partial",
                "opened_pages": [1],
            },
            actor_side="subject",
            now_iso=T2,
        )
        echoes_engine.apply_emergent_echoes_mutation(
            titled_root, _inlay_question(), actor_side="subject", now_iso=T2
        )
        opened_cues = {cue["ref"]: cue for cue in self._cues(titled_root)}
        self.assertIn(material_id, opened_cues)
        self.assertEqual(opened_cues[material_id]["observed_scope"], "body_read")
        self.assertEqual(opened_cues[material_id]["opened_pages"], [1])

    # -- 4. 只有封面的材料面也只算 surface_only -------------------------------

    def test_04_material_face_is_surface_only(self) -> None:
        root = self._build_root(
            "surface",
            supply_titles=["河岸测绘本"],
            concerns=[_riverbank_question()],
        )
        cues = {cue["ref"]: cue for cue in self._cues(root)}
        self.assertIn(SUPPLY_SCOPE_REF, cues)
        cue = cues[SUPPLY_SCOPE_REF]
        self.assertEqual(cue["source_kind"], "visible_cue")
        self.assertEqual(cue["cue_kind"], "reading_material_surface")
        self.assertEqual(cue["observed_scope"], "surface_only")

    # -- 5. 顺序不等于已读，零写盘零模型 --------------------------------------

    def test_05_ordering_never_becomes_reading(self) -> None:
        frame_root = self._build_root("zw-frame", concerns=[_window_frame_direction()])
        night_root = self._build_root("zw-night", concerns=[_night_light_question()])

        for root in (frame_root, night_root):
            state_path = root / "phone" / "v03_encounters.json"
            before_snapshot = _snapshot(root)
            before_state = json.loads(state_path.read_text(encoding="utf-8"))

            cues = self._cues(root)
            projected = enc_engine.project_v03_encounters(
                root, has_subject_capability=True, now_iso=T0
            )

            after_snapshot = _snapshot(root)
            after_state = json.loads(state_path.read_text(encoding="utf-8"))

            self.assertTrue(cues)
            self.assertEqual(before_snapshot, after_snapshot, "透镜必须零写盘、零 mtime 触碰")
            self.assertEqual(before_state["revision"], after_state["revision"])
            self.assertEqual(
                [row["seen_pages"] for row in before_state["encounters"]],
                [row["seen_pages"] for row in after_state["encounters"]],
            )
            self.assertEqual(
                [row["opened_pages"] for row in before_state["shared_materials"]],
                [row["opened_pages"] for row in after_state["shared_materials"]],
            )
            encounter = projected["encounters"][0]
            self.assertEqual(encounter["seen_pages"], [1])
            self.assertTrue(encounter["unseen_pages_withheld"])
            self.assertEqual(projected["llm_calls"], 0)

    # -- 6. 文件不存在时不许伪造默认书桌场景 ----------------------------------

    def test_06_missing_stance_file_never_fakes_the_default_desk(self) -> None:
        root = self._build_root("no-stance", layout=False, concerns=[_window_frame_direction()])
        self.assertFalse((root / "life" / "attention_stance_containment.json").exists())
        self.assertEqual(self._cues(root), [])

    # -- 7. 普通入口可达 ------------------------------------------------------

    def test_07_phone_read_entry_matches_engine(self) -> None:
        root = self._build_root("phone-view", concerns=[_window_frame_direction()])

        code, body = enc_view.read_v03_encounters_view(
            root, has_subject_capability=True, now_iso=T0
        )
        self.assertEqual(code, 200)
        engine_cues = enc_engine.project_v03_encounters(
            root, has_subject_capability=True, now_iso=T0
        )["attention_cues"]
        self.assertTrue(engine_cues)
        self.assertEqual(body["data"]["attention_cues"], engine_cues)
        self.assertEqual(body["data"]["attention_cues"][0]["ref"], WINDOW_FRAME_ITEM)

        partner_code, partner_body = enc_view.read_v03_encounters_view(
            root, has_subject_capability=False, now_iso=T0
        )
        self.assertEqual(partner_code, 200)
        self.assertNotIn("attention_cues", partner_body["data"])


if __name__ == "__main__":
    unittest.main()
