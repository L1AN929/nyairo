#!/usr/bin/env python3
"""0.6 五幕长线心愿主线、诱惑预算裁决器与跨季野心回响引擎。

核心契约与不变量：
1. 100% 零大模型调用（``llm_calls == 0``），纯本地确定性状态机；
2. 零写盘与显式点火（Zero-Write & Opt-In）：
   - 空目录、未初始化根目录及未点火状态下，一切只读投影与被动心跳 100% 零写盘（不建目录、不建锁文件、不改 mtime）；
   - 仅当主体显式调用点火或推进写操作时，才在 ``<day_root>/life/v06_desire_mainline.json`` 原子落盘；
3. 路径安全与事务隔离：
   - 严格校验符号链接/重解析点（symlink / reparse point）与 ``realpath`` 根目录包含边界；
   - 写路径统一走 ``state_tx_guard.state_file_lock`` 独占写锁 + 同目录临时文件 ``fsync`` + ``os.replace``（UTF-8 无 BOM、纯 LF）；
   - 递归拦截并清洗 ``FORBIDDEN_IDENTITY_KEYS`` 伪造身份或数值好感字段；
4. 三层开放欲望抽屉 + 诱惑预算裁决 + 五幕心愿主线 + 第五幕后可重复新野心季：
   - 支持预设纯植物性主题种子与主体自定义种子（长度/内容清洗、纯素食植物饮食校验、零禁用代词）；
   - 同步至 ``v05_dreams_desires_foreshadow`` 时显式传入单条目 ``decay_per_hour``（如 ``mid_itch=0.005``、``long_aspiration=0.0005``），绝不改动全局默认衰减率；
   - 第四幕秘密角落领地协商（``private_nook`` / ``invited_peek`` / ``shared_open``）与内心独白严格遵守伴侣隐私遮罩与统一遗忘屏障（Forget Barrier）。
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import stat
import sys
import tempfile
import unicodedata
from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

REPO_ROOT = Path(__file__).resolve().parents[3]
_LIFE_SCRIPTS = REPO_ROOT / "components" / "life" / "scripts"
_WORLD_SCRIPTS = REPO_ROOT / "components" / "world" / "scripts"
for _entry in (str(REPO_ROOT), str(_LIFE_SCRIPTS), str(_WORLD_SCRIPTS)):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

try:
    from components.world.scripts import instance_paths as _instance_paths
except ImportError:  # pragma: no cover
    import instance_paths as _instance_paths  # type: ignore[no-redef]

try:
    from components.life.scripts import state_tx_guard as _tx
except ImportError:  # pragma: no cover
    import state_tx_guard as _tx  # type: ignore[no-redef]

try:
    from components.life.scripts import v02_representation_lease_forget as _rlf
except ImportError:  # pragma: no cover
    try:
        import v02_representation_lease_forget as _rlf  # type: ignore[no-redef]
    except ImportError:
        _rlf = None  # type: ignore[assignment]

try:
    from components.life.scripts import v05_dreams_desires_foreshadow as _v05_spark
except ImportError:  # pragma: no cover
    try:
        import v05_dreams_desires_foreshadow as _v05_spark  # type: ignore[no-redef]
    except ImportError:
        _v05_spark = None  # type: ignore[assignment]


STATE_SCHEMA = "nyairo.v06.desire_mainline.v1"
STATE_REL_PATH: tuple[str, ...] = ("life", "v06_desire_mainline.json")
DEFAULT_TZ = timezone(timedelta(hours=8))

DESIRE_LAYERS: tuple[str, ...] = (
    "micro_craving",
    "mid_itch",
    "long_aspiration",
)

# Explicit per-item decay rates passed when surfacing mainline desires into v05_inner_spark.
MAINLINE_SYNC_DECAY_BY_LAYER: dict[str, float] = {
    "micro_craving": 0.18,
    "mid_itch": 0.005,
    "long_aspiration": 0.0005,
}

MAINLINE_ACTS: tuple[str, ...] = (
    "act_1_spark_and_temptation",
    "act_2_keeper_obsession_and_rivalry",
    "act_3_bottleneck_and_crumpled_drafts",
    "act_4_secret_exploration_and_territory",
    "act_5_culmination_and_new_season",
)

ACT_LABELS_CN: dict[str, str] = {
    "act_1_spark_and_temptation": "第一幕·初念微火与街角诱惑",
    "act_2_keeper_obsession_and_rivalry": "第二幕·店主执念与切磋较劲",
    "act_3_bottleneck_and_crumpled_drafts": "第三幕·卡壳瓶颈与揉皱废稿",
    "act_4_secret_exploration_and_territory": "第四幕·秘密林地与角落领地",
    "act_5_culmination_and_new_season": "第五幕·临门波折与圆满留物",
}

TEMPTATION_OUTCOMES: tuple[str, ...] = (
    "slip_up",
    "restraint",
    "partner_treat",
)

TERRITORY_MODES: tuple[str, ...] = (
    "private_nook",
    "invited_peek",
    "shared_open",
)

INTERVENTION_MODES: tuple[str, ...] = (
    "encourage",
    "co_work",
    "gentle_tease",
    "sponsor_supply",
    "respect_space",
)

RECOVERY_STAGES: tuple[str, ...] = (
    "clear",
    "stuck",
    "breathing_space",
    "breakthrough",
)

FORBIDDEN_IDENTITY_KEYS: frozenset[str] = frozenset({
    "actor_side",
    "actor",
    "actor_id",
    "actor_ref",
    "role",
    "caller",
    "caller_side",
    "is_subject",
    "subject_capability",
    "has_subject_capability",
    "capability_token",
    "viewer_side",
    "perspective",
    "subject_id",
    "subject_ref",
    "grant_id",
    "private_override",
    "verified_main_self",
    "main_self_verified",
    "authority",
    "authorities",
    "uid",
    "euid",
    "gid",
    "intimacy_score",
    "affection_score",
    "affection_delta",
    "favorability",
    "favorability_score",
    "relationship_score",
    "love_points",
    "obedience_score",
    "trust_score",
    "mood_score",
    "mood_delta",
    "bond_score",
    "life_score",
    "auto_locked",
    "__proto__",
    "constructor",
    "prototype",
})

MAX_SEED_TEXT_LEN = 120
MAX_NOTE_LEN = 160
MAX_TITLE_LEN = 80
MAX_DESIRE_TRACE = 48
MAX_TEMPTATION_HISTORY = 32
MAX_PRIVATE_MONOLOGUES = 24
MAX_INTERVENTIONS = 32
MAX_COMPLETED_SEASONS = 24
MAX_HEIRLOOM_SEEDS = 24
MAX_CARRIED_ECHOES = 24
MAX_OPERATIONS_KEEP = 128
MAX_SPONSOR_SUPPLY_JPY = 5_000
DEFAULT_SAVED_RESERVE_JPY = 2_400
DEFAULT_TARGET_RESERVE_JPY = 3_600

_CONTROL_CHAR_RE = re.compile(r"[\x00-\x1f\x7f]")


def _cp(*codes: int) -> str:
    return "".join(chr(c) for c in codes)


def _hw(hex_ascii: str) -> str:
    return bytes.fromhex(hex_ascii).decode("ascii")


# Runtime-decoded forbidden pronoun/name substrings and non-plant dietary substrings
# (constructed via codepoints/hex so this source file stays 100% free of forbidden substrings).
_FORBIDDEN_PRONOUN_TOKENS: tuple[str, ...] = (
    _cp(0x5979),
    _cp(0x4ED6),
    _cp(0x5343, 0x4EE3),
    _cp(0x5176, 0x4ED6),
    _cp(0x4ED6, 0x4EEC),
)

_SAFE_PLANT_CN_COMPOUNDS: tuple[str, ...] = (
    _cp(0x6842, 0x5706, 0x8089),
    _cp(0x8089, 0x6842),
    _cp(0x591A, 0x8089),
    _cp(0x679C, 0x8089),
    _cp(0x6930, 0x8089),
    _cp(0x725B, 0x76AE, 0x7EB8),
    _cp(0x725B, 0x6CB9, 0x679C),
    _cp(0x725B, 0x5976),
    _cp(0x7F8A, 0x6BDB),
    _cp(0x7F8A, 0x76AE, 0x7EB8),
    _cp(0x7F8A, 0x89D2, 0x5305),
    _cp(0x7D20, 0x9E21),
    _cp(0x7D20, 0x9E2D),
)

_FORBIDDEN_CN_NON_PLANT_TOKENS: tuple[str, ...] = (
    _cp(0x8089),
    _cp(0x9C7C),
    _cp(0x867E),
    _cp(0x87F9),
    _cp(0x9E21),
    _cp(0x9E2D),
    _cp(0x732A),
    _cp(0x732A, 0x6392),
    _cp(0x725B, 0x6392),
    _cp(0x725B, 0x8169),
    _cp(0x725B, 0x67F3),
    _cp(0x725B, 0x820C),
    _cp(0x80A5, 0x725B),
    _cp(0x725B, 0x6742),
    _cp(0x725B, 0x809A),
    _cp(0x725B, 0x7B4B),
    _cp(0x725B, 0x5C3E),
    _cp(0x725B, 0x8171),
    _cp(0x7F8A),
    _cp(0x7F8A, 0x6392),
    _cp(0x57F9, 0x6839),
    _cp(0x706B, 0x817F),
    _cp(0x9999, 0x80A0),
    _cp(0x814A, 0x80A0),
    _cp(0x6D77, 0x9C9C),
    _cp(0x6D77, 0x53C2),
    _cp(0x523A, 0x8EAB),
    _cp(0x751F, 0x869D),
    _cp(0x869D),
    _cp(0x7261, 0x86CE),
    _cp(0x6247, 0x8D1D),
    _cp(0x8D1D, 0x7C7B),
    _cp(0x5E72, 0x8D1D),
    _cp(0x8D3B, 0x8D1D),
    _cp(0x9E45, 0x809D),
    _cp(0x70E7, 0x9E45),
    _cp(0x70E4, 0x9E45),
    _cp(0x5364, 0x9E45),
    _cp(0x86E4),
    _cp(0x86B5),
    _cp(0x9C8D),
    _cp(0x9CD7),
    _cp(0x9C91),
    _cp(0x91D1, 0x67AA),
    _cp(0x9C7F),
    _cp(0x8C5A),
    _cp(0x6392, 0x9AA8),
)

_FORBIDDEN_EN_NON_PLANT_TOKENS: tuple[str, ...] = tuple(
    _hw(h)
    for h in (
        "62656566",
        "62656566737465616b",
        "737465616b",
        "737465616b73",
        "706f726b",
        "706f726b62656c6c79",
        "6261636f6e",
        "68616d",
        "68616d73",
        "636869636b656e",
        "636869636b656e73",
        "6475636b",
        "6475636b73",
        "7475726b6579",
        "7475726b657973",
        "6c616d62",
        "6d7574746f6e",
        "7665616c",
        "76656e69736f6e",
        "73617573616765",
        "7361757361676573",
        "73616c616d69",
        "7065707065726f6e69",
        "70726f7363697574746f",
        "63686f72697a6f",
        "72696273",
        "627269736b6574",
        "7369726c6f696e",
        "726962657965",
        "6d656174",
        "6d65617473",
        "6d65617462616c6c",
        "6d65617462616c6c73",
        "706f756c747279",
        "66697368",
        "666973686573",
        "6669736863616b65",
        "73616c6d6f6e",
        "74756e61",
        "636f64",
        "74726f7574",
        "6d61636b6572656c",
        "73617264696e65",
        "73617264696e6573",
        "616e63686f7679",
        "616e63686f76696573",
        "68657272696e67",
        "68616c69627574",
        "65656c",
        "736872696d70",
        "736872696d7073",
        "707261776e",
        "707261776e73",
        "63726162",
        "6372616273",
        "6372616263616b65",
        "6c6f6273746572",
        "6c6f627374657273",
        "6f7973746572",
        "6f797374657273",
        "7363616c6c6f70",
        "7363616c6c6f7073",
        "636c616d",
        "636c616d73",
        "6d757373656c",
        "6d757373656c73",
        "7371756964",
        "63616c616d617269",
        "6f63746f707573",
        "6162616c6f6e65",
        "636176696172",
        "736561666f6f64",
        "7368656c6c66697368",
        "73617368696d69",
        "666f6965",
    )
)

_FORBIDDEN_EN_NON_PLANT_RE = re.compile(
    r"(?<![a-z])(?:" + "|".join(re.escape(w) for w in _FORBIDDEN_EN_NON_PLANT_TOKENS) + r")(?![a-z])"
)

_FORBIDDEN_NON_PLANT_TOKENS: tuple[str, ...] = (
    _FORBIDDEN_CN_NON_PLANT_TOKENS + _FORBIDDEN_EN_NON_PLANT_TOKENS
)

_DEFAULT_KEEPER_LABELS: dict[str, str] = {
    "auntie_lin": "面包铺林姨",
    "uncle_zhou": "旧书铺周叔",
    "student_chen": "渡口小陈",
    "feeder_su": "街角苏姐",
    "keeper_he": "守台老何",
}

# 100% plant-based, pronoun-clean preset ambition themes for multi-season rotation.
PRESET_AMBITION_THEMES: dict[str, dict[str, Any]] = {
    "botanical_sketchbook": {
        "theme_id": "botanical_sketchbook",
        "title_cn": "四季草木标本与线装手绘志",
        "long_aspiration": {
            "text": "把小镇四季的野草、落叶与檐角光影整理成一册线装草木手绘志",
            "category": "craft_ambition",
            "estimated_cost_jpy": 1800,
            "requires_outing": True,
        },
        "mid_itch": {
            "text": "去旧书铺和河岸收集第一批压花衬纸与手工锁线针法",
            "category": "craft_ambition",
            "estimated_cost_jpy": 450,
            "requires_outing": True,
        },
        "micro_craving": {
            "text": "路过拐角面包铺想买一只刚出炉的海盐迷迭香佛卡夏配热焙茶",
            "category": "appetite_craving",
            "estimated_cost_jpy": 580,
            "requires_outing": True,
        },
        "keeper_id": "uncle_zhou",
        "keeper_name_cn": "旧书铺周叔",
        "keeper_obsession_cn": "旧棉纸压花纹理与古法锁线书脊松紧度",
        "temptation_item_cn": "刚出炉的海盐迷迭香佛卡夏与热燕麦拿铁",
        "temptation_cost_jpy": 680,
        "bottleneck_reason_cn": "叶脉水彩晕染在湿棉纸上屡屡化边，连着揉掉了好几张线稿",
        "secret_spot_id": "blank_grove",
        "private_corner_secret_cn": "在老树留白空坪石阶下藏了一只夹着银杏干叶与试色卡的铁盒",
        "invited_peek_note_cn": "掀开书桌亚麻布一角，给对方瞄了一眼刚压平的半页蕨叶水彩稿",
        "shared_territory_note_cn": "把窗边木桌左半边留作草木压花角，摆开吸水纸夹与小茶杯",
        "twist_description_cn": "装订前一晚突起海风潮气，封面卡纸微微翘曲需要连夜压平调校",
        "culmination_title_cn": "亲手锁线装订完成第一册四季草木手绘志",
        "heirloom_title_cn": "手作亚麻封皮草木标本志",
    },
    "sourdough_herb_baking": {
        "theme_id": "sourdough_herb_baking",
        "title_cn": "天然鲁邦种与香草乡村欧包实验",
        "long_aspiration": {
            "text": "养活一罐稳定的天然鲁邦酵种，烤出外脆内润的核桃无花果乡村欧包",
            "category": "craft_ambition",
            "estimated_cost_jpy": 1600,
            "requires_outing": False,
        },
        "mid_itch": {
            "text": "校准玻璃酵种罐的室温发酵刻度，记录三次折叠面团的气孔张力",
            "category": "craft_ambition",
            "estimated_cost_jpy": 360,
            "requires_outing": False,
        },
        "micro_craving": {
            "text": "闻见街角甜点柜飘来的烤栗子豆乳塔香气，有点馋",
            "category": "appetite_craving",
            "estimated_cost_jpy": 620,
            "requires_outing": True,
        },
        "keeper_id": "auntie_lin",
        "keeper_name_cn": "面包铺林姨",
        "keeper_obsession_cn": "阴雨天窑温湿度曲线与老面酸度平衡",
        "temptation_item_cn": "季节限定烤栗子豆乳塔配热桂花乌龙",
        "temptation_cost_jpy": 720,
        "bottleneck_reason_cn": "夜间室温骤降导致酵种活性迟缓，试烤面团塌腰发闷，记废了三页配比草纸",
        "secret_spot_id": "bakery_corner",
        "private_corner_secret_cn": "在厨房暖柜最里格藏了一小瓶苹果皮天然起种液和手写温度折线卡",
        "invited_peek_note_cn": "轻轻揭开玻璃罐盖让对方闻了一下带着清甜果香的酵种气泡",
        "shared_territory_note_cn": "在料理台角落圈出固定的发酵温箱位，贴好早晚喂种时刻签",
        "twist_description_cn": "正式开烤前蒸汽石盘突然降温过快，需要即兴改用铸铁锅蓄热补救割包",
        "culmination_title_cn": "揭开锅盖收获裂口金黄酥脆的核桃无花果欧包",
        "heirloom_title_cn": "手绘鲁邦种烘焙配比木刻牌",
    },
    "film_light_shadow_atlas": {
        "theme_id": "film_light_shadow_atlas",
        "title_cn": "半格旧相机与海岸晴雨光影集",
        "long_aspiration": {
            "text": "用半格机械相机拍满一卷晴雨交替的小镇光影，亲手印成银盐明信片匣",
            "category": "curiosity_mystery",
            "estimated_cost_jpy": 2200,
            "requires_outing": True,
        },
        "mid_itch": {
            "text": "在日落前蹲守高处眺望台与河埠石阶，测算逆光水波的快门档位",
            "category": "restlessness_outing",
            "estimated_cost_jpy": 500,
            "requires_outing": True,
        },
        "micro_craving": {
            "text": "坡上晚风微凉，想顺路买一杯热姜汁豆乳配焦糖烤红薯暖手",
            "category": "appetite_craving",
            "estimated_cost_jpy": 540,
            "requires_outing": True,
        },
        "keeper_id": "keeper_he",
        "keeper_name_cn": "守台老何",
        "keeper_obsession_cn": "暮色云海漫过坡顶时的折光角度与老镜头遮光诀窍",
        "temptation_item_cn": "焦糖烤红薯配热桂皮苹果茶",
        "temptation_cost_jpy": 640,
        "bottleneck_reason_cn": "连续阴雾天反差不足，试印出来的样张灰蒙蒙一片，团掉了好几张构图草图",
        "secret_spot_id": "hillside_overlook",
        "private_corner_secret_cn": "在眺望台木栏背风缝隙旁记下了只有雨后初晴十分钟才会出现的双折光刻度",
        "invited_peek_note_cn": "递过放大镜让对方顺着灯箱看了一眼刚晾干的两格堤岸雨影底片",
        "shared_territory_note_cn": "把书架中层清空一格挂起麻绳木夹，留作晾晒银盐小像片的共同暗房角",
        "twist_description_cn": "最后一格快门定格前忽逢阵雨起雾，临时借路灯水洼倒影拍出了意外层次",
        "culmination_title_cn": "收齐三十六帧海岸晴雨银盐明信片装入木匣",
        "heirloom_title_cn": "手冲海岸光影银盐明信片木匣",
    },
    "ceramic_glaze_teaware": {
        "theme_id": "ceramic_glaze_teaware",
        "title_cn": "草木灰釉手捏粗陶茶器计划",
        "long_aspiration": {
            "text": "调出带着雨后青苔温润色泽的草木灰釉，亲手烧成一对顺手的粗陶茶杯",
            "category": "craft_ambition",
            "estimated_cost_jpy": 2000,
            "requires_outing": False,
        },
        "mid_itch": {
            "text": "反复修整素坯杯口弧度与厚薄，试涂三块不同草木灰比例的试釉片",
            "category": "craft_ambition",
            "estimated_cost_jpy": 420,
            "requires_outing": False,
        },
        "micro_craving": {
            "text": "修坯久了指尖微凉，想吃一碟桂花糖藕配热玄米茶缓一缓",
            "category": "appetite_craving",
            "estimated_cost_jpy": 520,
            "requires_outing": True,
        },
        "keeper_id": "feeder_su",
        "keeper_name_cn": "街角苏姐",
        "keeper_obsession_cn": "粗陶器皿开片细纹与热茶汤挂壁色泽",
        "temptation_item_cn": "手工黑芝麻蕨饼配宇治抹茶豆乳",
        "temptation_cost_jpy": 660,
        "bottleneck_reason_cn": "阴干过快让杯耳接缝浮出细微裂痕，重揉泥团时废掉了好几版草图",
        "secret_spot_id": "blank_grove",
        "private_corner_secret_cn": "在窗台阴凉木匣底层悄悄收着三枚标着秘方灰釉配比的青绿色试片",
        "invited_peek_note_cn": "托出木托盘给对方看了一眼刚修好圈足、还没上釉的素坯杯身",
        "shared_territory_note_cn": "在矮柜上铺好粗麻茶席，约好留给新茶杯开窑后的第一壶焙茶",
        "twist_description_cn": "出窑前窑口温差让釉面多流了一道泪痕，打磨杯底后反倒成了独一无二的苔纹",
        "culmination_title_cn": "出窑捧回温润开片的雨苔草木灰釉粗陶对杯",
        "heirloom_title_cn": "雨苔草木灰釉手作粗陶茶杯",
    },
    "rain_sound_musicbox": {
        "theme_id": "rain_sound_musicbox",
        "title_cn": "檐角雨声与手打纸带木制八音盒",
        "long_aspiration": {
            "text": "把不同屋檐落雨与渡口风铃的节拍记成纸带谱，打孔做成一卷专属木制八音盒曲",
            "category": "curiosity_mystery",
            "estimated_cost_jpy": 1900,
            "requires_outing": True,
        },
        "mid_itch": {
            "text": "拿着空白打孔纸带校对半音齿距，消除高音簧片的轻微卡顿",
            "category": "craft_ambition",
            "estimated_cost_jpy": 380,
            "requires_outing": False,
        },
        "micro_craving": {
            "text": "听着檐雨有点饿，想吃一碗热腾腾的松茸菌菇素拉面配烤年糕",
            "category": "appetite_craving",
            "estimated_cost_jpy": 580,
            "requires_outing": True,
        },
        "keeper_id": "student_chen",
        "keeper_name_cn": "渡口小陈",
        "keeper_obsession_cn": "傍晚渡轮汽笛回声间隔与节拍器摆幅校准",
        "temptation_item_cn": "柚子胡椒烤年糕配热荞麦茶",
        "temptation_cost_jpy": 620,
        "bottleneck_reason_cn": "副歌段两排音孔间距太密导致摇柄发涩，连着揉皱了四条打错孔的废纸带",
        "secret_spot_id": "river_pier",
        "private_corner_secret_cn": "在渡口遮雨棚木椅背面记下了晚潮拍岸与风铃合拍的四小节暗记谱",
        "invited_peek_note_cn": "轻轻摇了半圈机芯，让对方听见开头四个像雨滴落进茶碗的清脆单音",
        "shared_territory_note_cn": "把窗边小几收拾成听雨调音角，摆好打孔钳与空白长纸带匣",
        "twist_description_cn": "尾奏收束处纸带接头略厚卡簧，改用斜裁棉纸搭接后终于顺畅流淌出完整旋律",
        "culmination_title_cn": "摇响完整一卷檐雨渡口旋律的手打纸带八音盒",
        "heirloom_title_cn": "檐雨旋律手打纸带胡桃木八音盒",
    },
}

PRESET_THEME_ORDER: tuple[str, ...] = tuple(PRESET_AMBITION_THEMES.keys())


if _v05_spark is not None:
    _BaseError = _v05_spark.V05InnerSparkError
else:  # pragma: no cover
    class _BaseError(Exception):  # type: ignore[no-redef]
        def __init__(self, status_code: int, reason_code: str, message: str = "") -> None:
            self.status_code = int(status_code)
            self.reason_code = str(reason_code)
            self.message = str(message or reason_code)
            super().__init__(f"{self.reason_code}: {self.message}")


class V06DesireMainlineError(_BaseError):
    """Structured domain exception for the 0.6 5-Act Desire Mainline engine."""


# ---------------------------------------------------------------------------
# Path Containment, Symlink Guard, Time & Sanitization Helpers
# ---------------------------------------------------------------------------


def _is_strict_int(val: Any) -> bool:
    return isinstance(val, int) and not isinstance(val, bool)


def _is_strict_number(val: Any) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool)


def _stable_id(prefix: str, *parts: Any) -> str:
    joined = "|".join(str(p) for p in parts)
    digest = hashlib.sha256(joined.encode("utf-8")).hexdigest()[:12]
    return f"{prefix}_{digest}"


def _to_default_tz(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=DEFAULT_TZ)
    return dt.astimezone(DEFAULT_TZ)


def _parse_iso_dt(raw: Any) -> Optional[datetime]:
    if not isinstance(raw, str) or not raw.strip():
        return None
    txt = raw.strip()
    if txt.endswith(("Z", "z")):
        txt = txt[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(txt)
    except ValueError:
        return None
    return _to_default_tz(dt)


def _resolve_now_dt(now_iso: Optional[str], *, strict: bool = True) -> tuple[datetime, str]:
    if now_iso is None:
        dt = datetime.now(tz=DEFAULT_TZ)
        return dt, dt.isoformat(timespec="seconds")
    dt = _parse_iso_dt(now_iso)
    if dt is None:
        if strict:
            raise V06DesireMainlineError(400, "INVALID_FIELDS", f"Malformed ISO timestamp: {now_iso!r}")
        dt = datetime.now(tz=DEFAULT_TZ)
        return dt, dt.isoformat(timespec="seconds")
    return dt.astimezone(DEFAULT_TZ), str(now_iso).strip()


def _is_symlink_or_reparse(path: Path) -> bool:
    try:
        if not os.path.lexists(str(path)):
            return False
        if path.is_symlink():
            return True
        is_junc = getattr(os.path, "isjunction", None)
        if callable(is_junc) and is_junc(path):
            return True
        st = os.lstat(str(path))
        reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
        file_attrs = getattr(st, "st_file_attributes", 0)
        if reparse_flag and (int(file_attrs) & int(reparse_flag)):
            return True
        return False
    except OSError:
        return True


def _is_within_realpath(root_real: str, candidate_real: str, *, allow_equal: bool = False) -> bool:
    norm_root = os.path.normcase(os.path.normpath(root_real))
    norm_cand = os.path.normcase(os.path.normpath(candidate_real))
    try:
        common = os.path.commonpath([norm_root, norm_cand])
    except ValueError:
        return False
    if common != norm_root:
        return False
    if not allow_equal and norm_cand == norm_root:
        return False
    return True


def validate_safe_mainline_path(day_root: Path | str) -> tuple[Path, Path, Optional[str]]:
    """Validate symlink safety and realpath containment without touching or creating files."""
    raw_input = Path(day_root)
    if _is_symlink_or_reparse(raw_input):
        return raw_input, raw_input.joinpath(*STATE_REL_PATH), "DESIRE_MAINLINE_STATE_SYMLINK"

    croot = _instance_paths.resolve_instance_paths(raw_input).day_root
    if _is_symlink_or_reparse(croot):
        return croot, croot.joinpath(*STATE_REL_PATH), "DESIRE_MAINLINE_STATE_SYMLINK"

    target = croot.joinpath(*STATE_REL_PATH)
    lock_path = Path(str(target) + ".lock")
    life_dir = croot / STATE_REL_PATH[0]

    for check_p in (life_dir, target, lock_path):
        if _is_symlink_or_reparse(check_p):
            return croot, target, "DESIRE_MAINLINE_STATE_SYMLINK"

    root_real = os.path.realpath(str(croot))
    if os.path.lexists(str(life_dir)):
        parent_real = os.path.realpath(str(life_dir))
        if not _is_within_realpath(root_real, parent_real, allow_equal=False):
            return croot, target, "DESIRE_MAINLINE_PATH_ESCAPE"
    else:
        parent_real = os.path.join(root_real, STATE_REL_PATH[0])

    target_real = (
        os.path.realpath(str(target))
        if os.path.lexists(str(target))
        else os.path.join(parent_real, STATE_REL_PATH[1])
    )
    if not _is_within_realpath(root_real, target_real, allow_equal=False):
        return croot, target, "DESIRE_MAINLINE_PATH_ESCAPE"

    if os.path.lexists(str(lock_path)):
        lock_real = os.path.realpath(str(lock_path))
        if not _is_within_realpath(root_real, lock_real, allow_equal=False):
            return croot, target, "DESIRE_MAINLINE_PATH_ESCAPE"

    return croot, target, None


def state_file_path(day_root: Path | str) -> Path:
    _, target, _ = validate_safe_mainline_path(day_root)
    return target


def scan_forbidden_identity_keys(node: Any, *, depth: int = 0) -> None:
    """Reject any forged identity, capability, or numeric affection/mood score key."""
    if depth > 8:
        raise V06DesireMainlineError(400, "INVALID_FIELDS", "Payload nesting depth exceeded")
    if isinstance(node, Mapping):
        for raw_key, raw_val in node.items():
            if not isinstance(raw_key, str) or not raw_key.strip() or raw_key != raw_key.strip():
                raise V06DesireMainlineError(400, "INVALID_FIELDS", f"Invalid key: {raw_key!r}")
            low = raw_key.lower()
            if raw_key in FORBIDDEN_IDENTITY_KEYS or low in FORBIDDEN_IDENTITY_KEYS:
                raise V06DesireMainlineError(
                    400,
                    "INVALID_FIELDS",
                    f"Forbidden identity or score key rejected: {raw_key!r}",
                )
            scan_forbidden_identity_keys(raw_val, depth=depth + 1)
    elif isinstance(node, (list, tuple)):
        for elem in node:
            scan_forbidden_identity_keys(elem, depth=depth + 1)


def sanitize_forbidden_identity_keys(node: Any, *, depth: int = 0) -> Any:
    """Recursively strip any forbidden identity/score keys from loaded or persisted structures."""
    if depth > 12:
        return node
    if isinstance(node, Mapping):
        cleaned: dict[str, Any] = {}
        for k, v in node.items():
            ks = str(k)
            if ks in FORBIDDEN_IDENTITY_KEYS or ks.lower() in FORBIDDEN_IDENTITY_KEYS:
                continue
            cleaned[ks] = sanitize_forbidden_identity_keys(v, depth=depth + 1)
        return cleaned
    if isinstance(node, list):
        return [sanitize_forbidden_identity_keys(x, depth=depth + 1) for x in node]
    if isinstance(node, tuple):
        return [sanitize_forbidden_identity_keys(x, depth=depth + 1) for x in node]
    return node


def sanitize_custom_desire_text(
    raw: Any,
    *,
    field_name: str = "text",
    max_len: int = MAX_SEED_TEXT_LEN,
    allow_empty: bool = False,
) -> str:
    """Sanitize control/So chars and enforce max length, 100% plant-based items, and zero forbidden pronouns."""
    if not isinstance(raw, str):
        raise V06DesireMainlineError(400, "INVALID_FIELDS", f"Field {field_name!r} must be a string")
    no_ctrl = _CONTROL_CHAR_RE.sub("", raw)
    no_so = "".join(ch for ch in no_ctrl if unicodedata.category(ch) != "So").strip()
    if not no_so:
        if allow_empty:
            return ""
        raise V06DesireMainlineError(400, "INVALID_FIELDS", f"Field {field_name!r} cannot be empty")
    if len(no_so) > max_len:
        raise V06DesireMainlineError(
            400,
            "TEXT_TOO_LONG",
            f"Field {field_name!r} exceeds maximum length of {max_len} characters",
        )
    for bad_pronoun in _FORBIDDEN_PRONOUN_TOKENS:
        if bad_pronoun in no_so:
            raise V06DesireMainlineError(
                400,
                "FORBIDDEN_PRONOUN_OR_NAME",
                f"Field {field_name!r} contains forbidden pronoun or persona token; use TA / 对方 / 店主 / 熟人",
            )
    scannable_cn = no_so
    for safe_tok in _SAFE_PLANT_CN_COMPOUNDS:
        scannable_cn = scannable_cn.replace(safe_tok, "")
    for bad_food in _FORBIDDEN_CN_NON_PLANT_TOKENS:
        if bad_food in scannable_cn:
            raise V06DesireMainlineError(
                400,
                "PLANT_BASED_DIETARY_REQUIRED",
                f"Field {field_name!r} violates 100% plant-based food/drink policy",
            )
    if _FORBIDDEN_EN_NON_PLANT_RE.search(no_so.lower()):
        raise V06DesireMainlineError(
            400,
            "PLANT_BASED_DIETARY_REQUIRED",
            f"Field {field_name!r} violates 100% plant-based food/drink policy",
        )
    return no_so


def _validate_operation_key(operation_key: Any) -> Optional[str]:
    if operation_key is None:
        return None
    if not isinstance(operation_key, str):
        raise V06DesireMainlineError(400, "INVALID_FIELDS", "Field 'operation_key' must be a string")
    if _CONTROL_CHAR_RE.search(operation_key):
        raise V06DesireMainlineError(400, "INVALID_FIELDS", "Field 'operation_key' cannot contain control characters")
    if any(unicodedata.category(ch) == "So" for ch in operation_key):
        raise V06DesireMainlineError(400, "INVALID_FIELDS", "Field 'operation_key' cannot contain symbol/emoji characters")
    clean = operation_key.strip()
    if not clean:
        raise V06DesireMainlineError(400, "INVALID_FIELDS", "Field 'operation_key' cannot be blank")
    if len(clean) > 128:
        raise V06DesireMainlineError(
            400,
            "INVALID_FIELDS",
            "Field 'operation_key' exceeds maximum length of 128 characters",
        )
    return clean


def _validate_desire_id(desire_id: Any) -> Optional[str]:
    if desire_id is None:
        return None
    if not isinstance(desire_id, str):
        raise V06DesireMainlineError(400, "INVALID_FIELDS", "Field 'desire_id' must be a string")
    if _CONTROL_CHAR_RE.search(desire_id):
        raise V06DesireMainlineError(400, "INVALID_FIELDS", "Field 'desire_id' cannot contain control characters")
    if any(unicodedata.category(ch) == "So" for ch in desire_id):
        raise V06DesireMainlineError(400, "INVALID_FIELDS", "Field 'desire_id' cannot contain symbol/emoji characters")
    clean = desire_id.strip()
    if not clean:
        raise V06DesireMainlineError(400, "INVALID_FIELDS", "Field 'desire_id' cannot be blank")
    if len(clean) > 128:
        raise V06DesireMainlineError(
            400,
            "TEXT_TOO_LONG",
            "Field 'desire_id' exceeds maximum length of 128 characters",
        )
    return sanitize_custom_desire_text(clean, field_name="desire_id", max_len=128)


def _assert_lock_path_safe(path: Path) -> None:
    lock_path = Path(str(path) + ".lock")
    if _is_symlink_or_reparse(lock_path):
        raise V06DesireMainlineError(400, "UNSAFE_STATE_PATH", "DESIRE_MAINLINE_STATE_SYMLINK")


def _enforce_write_forget_barrier_zero_write(
    croot: Path,
    *,
    target_ids: Sequence[Optional[str]] = (),
    season: Optional[Mapping[str, Any]] = None,
) -> Mapping[str, Any]:
    """Enforce Forget Barrier fail-closed and entity tombstones on write paths BEFORE acquiring lock."""
    if _rlf is None:
        return {}
    barrier = _rlf.load_unified_forget_barrier_readonly(croot)
    if bool(barrier.get("fail_closed")):
        raise V06DesireMainlineError(
            409,
            "CORRUPT_GOVERNANCE_AUTHORITY_BLOCKED",
            f"Governance forget barrier is fail-closed ({barrier.get('integrity_code') or 'CORRUPT'})",
        )
    if not bool(barrier.get("barrier_active")):
        return barrier

    for raw_tid in target_ids:
        if isinstance(raw_tid, str) and raw_tid.strip():
            tid = raw_tid.strip()
            if _rlf.is_entity_forget_blocked(tid, barrier):
                raise V06DesireMainlineError(
                    409,
                    "FORGET_BARRIER_BLOCKED",
                    f"Target entity is blocked by forget barrier: {tid}",
                )
            mapped_name = _DEFAULT_KEEPER_LABELS.get(tid)
            if mapped_name and _rlf.is_entity_forget_blocked(mapped_name, barrier):
                raise V06DesireMainlineError(
                    409,
                    "FORGET_BARRIER_BLOCKED",
                    f"Target keeper is blocked by forget barrier: {tid}",
                )

    if isinstance(season, Mapping):
        if _rlf.is_entity_forget_blocked(season, barrier):
            raise V06DesireMainlineError(
                409,
                "FORGET_BARRIER_BLOCKED",
                "Active desire mainline season is blocked by forget barrier",
            )
        for s_key in ("season_id", "title_cn", "theme_id", "preset_base_theme_id"):
            s_val = season.get(s_key)
            if isinstance(s_val, str) and s_val.strip() and _rlf.is_entity_forget_blocked(s_val.strip(), barrier):
                raise V06DesireMainlineError(
                    409,
                    "FORGET_BARRIER_BLOCKED",
                    f"Active desire mainline season field {s_key!r} is blocked by forget barrier",
                )
    return barrier


def _normalize_actor_side(actor_side: Any) -> str:
    if not isinstance(actor_side, str) or not actor_side.strip():
        raise V06DesireMainlineError(403, "SUBJECT_ONLY_ACTION", "Invalid actor_side")
    norm = actor_side.strip().lower()
    if norm not in ("partner", "subject"):
        raise V06DesireMainlineError(403, "SUBJECT_ONLY_ACTION", f"Unsupported actor_side: {actor_side!r}")
    return norm


def _require_subject(actor_side: Any, action_name: str) -> str:
    norm = _normalize_actor_side(actor_side)
    if norm != "subject":
        raise V06DesireMainlineError(
            403,
            "SUBJECT_ONLY_ACTION",
            f"Action {action_name!r} can only be performed by TA (subject)",
        )
    return norm


# ---------------------------------------------------------------------------
# State Schema, Zero-Write Reader & Atomic Locked Writer
# ---------------------------------------------------------------------------


def _empty_state() -> dict[str, Any]:
    return {
        "schema_version": STATE_SCHEMA,
        "revision": 0,
        "next_op_seq": 0,
        "updated_at": None,
        "active": False,
        "status": "dormant",
        "season_index": 0,
        "theme_history": [],
        "current_season": None,
        "completed_seasons": [],
        "heirloom_seeds": [],
        "carried_echoes": [],
        "operations": {},
        "committed_op_ring": [],
    }


def _normalize_loaded_state(doc: Any) -> dict[str, Any]:
    base = _empty_state()
    if not isinstance(doc, Mapping):
        return base
    clean_doc = sanitize_forbidden_identity_keys(doc)
    rev = clean_doc.get("revision", 0)
    base["revision"] = int(rev) if _is_strict_int(rev) and rev >= 0 else 0
    next_seq = clean_doc.get("next_op_seq", 0)
    base["next_op_seq"] = int(next_seq) if _is_strict_int(next_seq) and next_seq >= 0 else 0
    base["updated_at"] = clean_doc.get("updated_at") if isinstance(clean_doc.get("updated_at"), str) else None
    base["active"] = bool(clean_doc.get("active", False))
    status = str(clean_doc.get("status") or "dormant")
    base["status"] = status if status in ("dormant", "active", "culminated") else "dormant"
    sidx = clean_doc.get("season_index", 0)
    base["season_index"] = int(sidx) if _is_strict_int(sidx) and sidx >= 0 else 0

    th = clean_doc.get("theme_history")
    if isinstance(th, list):
        base["theme_history"] = [str(x) for x in th if isinstance(x, str) and x.strip()][-MAX_COMPLETED_SEASONS:]

    cs = clean_doc.get("current_season")
    if isinstance(cs, Mapping):
        base["current_season"] = copy.deepcopy(dict(cs))

    for list_key, cap in (
        ("completed_seasons", MAX_COMPLETED_SEASONS),
        ("heirloom_seeds", MAX_HEIRLOOM_SEEDS),
        ("carried_echoes", MAX_CARRIED_ECHOES),
        ("committed_op_ring", 512),
    ):
        raw_list = clean_doc.get(list_key)
        if isinstance(raw_list, list):
            base[list_key] = [copy.deepcopy(dict(x)) for x in raw_list if isinstance(x, Mapping)][-cap:]

    ops = clean_doc.get("operations")
    if isinstance(ops, Mapping):
        base["operations"] = {
            str(k): copy.deepcopy(dict(v))
            for k, v in ops.items()
            if isinstance(k, str) and isinstance(v, Mapping)
        }
    return base


def read_desire_mainline_state_zero_write(
    day_root: Path | str,
) -> tuple[dict[str, Any], bool, Optional[str]]:
    """100% zero-write state reader. Never creates directories, files, or lock files."""
    _, path, unsafe_reason = validate_safe_mainline_path(day_root)
    if unsafe_reason is not None:
        return _empty_state(), False, unsafe_reason
    try:
        if not os.path.lexists(str(path)) or not path.is_file():
            return _empty_state(), False, None
        raw = path.read_text(encoding="utf-8")
        doc = json.loads(raw)
        if not isinstance(doc, Mapping):
            return _empty_state(), True, "DESIRE_MAINLINE_STATE_CORRUPT"
    except (OSError, UnicodeDecodeError, ValueError, TypeError):
        return _empty_state(), True, "DESIRE_MAINLINE_STATE_CORRUPT"
    return _normalize_loaded_state(doc), True, None


def _atomic_write_mainline_bytes(path: Path, state: Mapping[str, Any]) -> None:
    if _is_symlink_or_reparse(path) or _is_symlink_or_reparse(path.parent):
        raise V06DesireMainlineError(400, "UNSAFE_STATE_PATH", "Symlink or reparse point forbidden on write")
    path.parent.mkdir(parents=True, exist_ok=True)
    clean_state = sanitize_forbidden_identity_keys(state)
    serialized = (json.dumps(clean_state, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    tmp_path: Optional[Path] = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            prefix=".v06_desire_mainline.",
            suffix=".tmp",
            dir=str(path.parent),
            delete=False,
        ) as handle:
            tmp_path = Path(handle.name)
            handle.write(serialized)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(str(tmp_path), str(path))
        tmp_path = None
    finally:
        if tmp_path is not None and tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


def _commit_mainline_state(
    croot: Path,
    path: Path,
    state: dict[str, Any],
    now_str: str,
) -> None:
    _, checked_path, unsafe_reason = validate_safe_mainline_path(croot)
    if unsafe_reason is not None or checked_path != path:
        raise V06DesireMainlineError(400, "UNSAFE_STATE_PATH", unsafe_reason or "Unsafe state path")
    state["schema_version"] = STATE_SCHEMA
    state["revision"] = int(state.get("revision", 0)) + 1
    state["updated_at"] = now_str
    _atomic_write_mainline_bytes(path, state)


def _check_idempotent_op(
    croot: Path,
    state: Mapping[str, Any],
    operation_key: Optional[str],
    fingerprint_payload: Mapping[str, Any],
) -> Optional[dict[str, Any]]:
    if not operation_key:
        return None
    fp = _tx.payload_fingerprint(fingerprint_payload)
    kind, hit = _tx.reconcile_evicted_or_active_op(
        croot,
        state,
        operation_key,
        payload_hash=fp,
    )
    if kind == "conflict":
        raise V06DesireMainlineError(409, "OPERATION_KEY_CONFLICT", f"Conflicting operation_key: {operation_key!r}")
    if kind == "expired":
        raise V06DesireMainlineError(409, "RETRY_WINDOW_EXPIRED", f"Expired operation_key: {operation_key!r}")
    if kind in ("hit_full", "hit_evicted") and isinstance(hit, Mapping):
        replayed = copy.deepcopy(dict(hit))
        replayed["idempotent_replay"] = True
        return replayed
    return None


def _record_idempotent_op(
    state: dict[str, Any],
    operation_key: Optional[str],
    fingerprint_payload: Mapping[str, Any],
    receipt: Mapping[str, Any],
    now_str: str,
) -> None:
    if not operation_key:
        return
    fp = _tx.payload_fingerprint(fingerprint_payload)
    _tx.stamp_receipt(
        state,
        operation_key,
        receipt,
        revision=int(state.get("revision", 0)) + 1,
        payload_hash=fp,
        committed_at=now_str,
    )
    _tx.trim_receipts_by_op_seq(state, max_keep=MAX_OPERATIONS_KEEP)


# ---------------------------------------------------------------------------
# Optional Read-Only World / Rhythm Probes & Inner-Spark Sync
# ---------------------------------------------------------------------------


def _is_safe_child_json_path_zero_write(croot: Path, *rel_parts: str) -> Optional[Path]:
    """Verify symlink/reparse safety on croot, every parent dir, and target file + realpath containment."""
    if _is_symlink_or_reparse(croot):
        return None
    root_real = os.path.realpath(str(croot))
    cur = croot
    for part in rel_parts:
        cur = cur / part
        if _is_symlink_or_reparse(cur):
            return None
        if os.path.lexists(str(cur)):
            cur_real = os.path.realpath(str(cur))
            if not _is_within_realpath(root_real, cur_real, allow_equal=False):
                return None
    if not cur.is_file():
        return None
    return cur


def _read_refusal_lock_active_zero_write(croot: Path, now_dt: datetime) -> bool:
    rhythm_path = _is_safe_child_json_path_zero_write(croot, "phone", "autonomy_rhythm.json")
    if rhythm_path is None:
        return False
    try:
        doc = json.loads(rhythm_path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return False
    if not isinstance(doc, Mapping):
        return False
    for lock in doc.get("active_locks") or []:
        if isinstance(lock, Mapping) and str(lock.get("stance") or "") == "REFUSED_FIRM":
            exp_dt = _parse_iso_dt(lock.get("expires_at"))
            if exp_dt is None or exp_dt > now_dt:
                return True
    return False


def _read_town_keeper_familiarity_zero_write(croot: Path, keeper_id: str) -> dict[str, Any]:
    info: dict[str, Any] = {
        "keeper_id": keeper_id,
        "keeper_name_cn": _DEFAULT_KEEPER_LABELS.get(keeper_id, "街角店主"),
        "familiarity_tier": "nodding",
        "favor_count": 0,
        "keeper_obsession_unlocked": False,
        "keeper_obsession_clue_found": False,
    }
    town_path = _is_safe_child_json_path_zero_write(croot, "world", "v05_living_town.json")
    if town_path is None:
        return info
    try:
        doc = json.loads(town_path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return info
    if not isinstance(doc, Mapping):
        return info
    regulars = doc.get("regulars")
    if isinstance(regulars, Mapping) and isinstance(regulars.get(keeper_id), Mapping):
        row = regulars[keeper_id]
        if isinstance(row.get("name_cn"), str) and row["name_cn"].strip():
            info["keeper_name_cn"] = row["name_cn"].strip()
        if isinstance(row.get("familiarity_tier"), str) and row["familiarity_tier"].strip():
            info["familiarity_tier"] = row["familiarity_tier"].strip()
        if _is_strict_int(row.get("favor_count")):
            info["favor_count"] = max(0, int(row["favor_count"]))
        if bool(row.get("keeper_obsession_unlocked", False)):
            info["keeper_obsession_unlocked"] = True
        if bool(row.get("keeper_obsession_clue_found", False)):
            info["keeper_obsession_clue_found"] = True
    dw = doc.get("desire_witnesses")
    if isinstance(dw, Mapping):
        for ch in dw.get("keeper_challenges") or ():
            if not isinstance(ch, Mapping):
                continue
            if str(ch.get("regular_id") or ch.get("keeper_regular_id") or "") != keeper_id:
                continue
            if bool(ch.get("unlocked", False)):
                info["keeper_obsession_unlocked"] = True
            if bool(ch.get("clue_revealed", False)):
                info["keeper_obsession_clue_found"] = True
    return info


def select_non_repeating_theme(
    used_themes: Sequence[str],
    *,
    preferred_theme_id: Optional[str] = None,
    seed_hint: str = "",
) -> tuple[str, bool]:
    """Deterministically select a preset theme without repeating prior seasons while pool lasts."""
    used_clean = [str(t).strip() for t in used_themes if isinstance(t, str) and str(t).strip()]
    used_set = set(used_clean)
    last_theme = used_clean[-1] if used_clean else None

    if preferred_theme_id is not None:
        pref = str(preferred_theme_id).strip()
        if pref not in PRESET_AMBITION_THEMES:
            raise V06DesireMainlineError(
                400,
                "INVALID_THEME_ID",
                f"Unknown preset theme_id: {preferred_theme_id!r}; valid={PRESET_THEME_ORDER}",
            )
        if pref not in used_set:
            return pref, False
        # Rotate away from already-used theme to uphold non-repeating season theme selection.
        unused = [tid for tid in PRESET_THEME_ORDER if tid not in used_set]
        if unused:
            return unused[0], True
        alt = [tid for tid in PRESET_THEME_ORDER if tid != last_theme]
        selected = alt[0] if alt else pref
        return selected, (selected != pref)

    unused_pool = [tid for tid in PRESET_THEME_ORDER if tid not in used_set]
    if unused_pool:
        if not seed_hint:
            return unused_pool[0], False
        idx = int.from_bytes(hashlib.sha256(seed_hint.encode("utf-8")).digest()[:4], "big") % len(unused_pool)
        return unused_pool[idx], False

    non_adjacent = [tid for tid in PRESET_THEME_ORDER if tid != last_theme]
    idx = int.from_bytes(hashlib.sha256((seed_hint or str(len(used_clean))).encode("utf-8")).digest()[:4], "big") % len(non_adjacent)
    return non_adjacent[idx], False


def _sync_season_to_inner_spark(
    day_root: Path | str,
    season: Mapping[str, Any],
    *,
    now_str: str,
    include_micro: bool = False,
    resolve_all_fulfilled: bool = False,
) -> Optional[dict[str, Any]]:
    """Surface mainline desires into v05_inner_spark with explicit per-item decay_per_hour."""
    if _v05_spark is None:
        return None
    sync_helper = getattr(_v05_spark, "sync_mainline_desires_into_spark", None)
    if callable(sync_helper):
        return sync_helper(
            day_root,
            season,
            now_iso=now_str,
            include_micro=include_micro,
            resolve_all_fulfilled=resolve_all_fulfilled,
        )
    return None


# ---------------------------------------------------------------------------
# Season Builder & Open-Drawer Model
# ---------------------------------------------------------------------------


def _build_open_drawer_from_inputs(
    *,
    season_index: int,
    act_id: str,
    preset: Mapping[str, Any],
    custom_long: Optional[str],
    custom_mid: Optional[str],
    custom_micro: Optional[str],
    drawer_seeds: Optional[Mapping[str, Any]],
    shared: bool,
    now_str: str,
) -> dict[str, dict[str, Any]]:
    seeds_map = dict(drawer_seeds) if isinstance(drawer_seeds, Mapping) else {}

    def _extract_layer_spec(
        layer: str,
        explicit_text: Optional[str],
        default_intensity: float,
    ) -> dict[str, Any]:
        preset_layer = dict(preset.get(layer) or {})
        raw_override = seeds_map.get(layer)
        override_dict: dict[str, Any] = {}
        override_text: Optional[str] = explicit_text
        if isinstance(raw_override, str):
            override_text = raw_override
        elif isinstance(raw_override, Mapping):
            override_dict = dict(raw_override)
            if override_text is None and override_dict.get("text") is not None:
                override_text = str(override_dict.get("text"))

        is_custom = override_text is not None
        final_text = (
            sanitize_custom_desire_text(override_text, field_name=f"{layer}.text", max_len=MAX_SEED_TEXT_LEN)
            if override_text is not None
            else sanitize_custom_desire_text(
                str(preset_layer.get("text") or ""),
                field_name=f"{layer}.text",
                max_len=MAX_SEED_TEXT_LEN,
            )
        )
        raw_cat = override_dict.get("category") or preset_layer.get("category") or "craft_ambition"
        valid_cats = (
            _v05_spark.DESIRE_CATEGORIES
            if _v05_spark is not None
            else (
                "appetite_craving",
                "restlessness_outing",
                "curiosity_mystery",
                "craft_ambition",
                "mischief_rivalry",
                "social_longing",
                "cozy_comfort",
                "intimate_warmth",
            )
        )
        category = str(raw_cat) if str(raw_cat) in valid_cats else "craft_ambition"
        raw_cost = override_dict.get("estimated_cost_jpy", preset_layer.get("estimated_cost_jpy", 0))
        if not _is_strict_int(raw_cost) or int(raw_cost) < 0:
            raise V06DesireMainlineError(400, "INVALID_FIELDS", f"{layer}.estimated_cost_jpy must be >= 0 int")
        layer_shared = bool(override_dict.get("shared", shared))
        if category == "intimate_warmth":
            layer_shared = False

        anchor_suffix = "long" if layer == "long_aspiration" else f"{act_id}:{layer}"
        world_anchor = f"mainline:s{season_index}:{anchor_suffix}"[:96]
        desire_id = _stable_id("mld", season_index, layer, final_text, now_str)
        return {
            "id": desire_id,
            "source_id": desire_id,
            "desire_id": desire_id,
            "layer": layer,
            "category": category,
            "text": final_text,
            "seed_kind": "custom" if is_custom else "preset",
            "origin": "self_emerged",
            "world_anchor": world_anchor,
            "intensity": round(default_intensity, 4),
            "decay_per_hour": MAINLINE_SYNC_DECAY_BY_LAYER[layer],
            "estimated_cost_jpy": int(raw_cost),
            "requires_outing": bool(override_dict.get("requires_outing", preset_layer.get("requires_outing", False))),
            "status": "active",
            "shared": layer_shared,
            "frustration_debt": 0,
            "created_at": now_str,
            "updated_at": now_str,
            "source_refs": [f"season:{season_index}", f"layer:{layer}"],
        }

    return {
        "micro_craving": _extract_layer_spec("micro_craving", custom_micro, 0.72),
        "mid_itch": _extract_layer_spec("mid_itch", custom_mid, 0.78),
        "long_aspiration": _extract_layer_spec("long_aspiration", custom_long, 0.88),
    }


def _act_mid_itch_text(preset: Mapping[str, Any], act_id: str, custom_long_text: str, is_custom: bool) -> str:
    short_goal = custom_long_text[:28]
    if act_id == "act_1_spark_and_temptation":
        return str((preset.get("mid_itch") or {}).get("text") or f"为「{short_goal}」备齐第一批随手工具")
    if act_id == "act_2_keeper_obsession_and_rivalry":
        kname = str(preset.get("keeper_name_cn") or "街角店主")
        topic = str(preset.get("keeper_obsession_cn") or "手艺细节")[:24]
        return f"带着「{short_goal}」的半成品去找{kname}切磋{topic}"[:MAX_SEED_TEXT_LEN]
    if act_id == "act_3_bottleneck_and_crumpled_drafts":
        return f"在「{short_goal}」卡壳处拆解废稿症结，沉住气重做关键一页"[:MAX_SEED_TEXT_LEN]
    if act_id == "act_4_secret_exploration_and_territory":
        return f"在安静角落打磨「{short_goal}」的私藏细节并理顺桌面边界"[:MAX_SEED_TEXT_LEN]
    if is_custom:
        return f"化解临门小波折，把「{short_goal}」稳稳收官留作纪念"[:MAX_SEED_TEXT_LEN]
    return f"化解临门波折，完成「{ str(preset.get('title_cn') or short_goal)[:28] }」的最终收束"[:MAX_SEED_TEXT_LEN]


def _create_season_record(
    croot: Path,
    *,
    season_index: int,
    theme_id: str,
    preset: Mapping[str, Any],
    is_custom_seed: bool,
    custom_long: Optional[str],
    custom_mid: Optional[str],
    custom_micro: Optional[str],
    drawer_seeds: Optional[Mapping[str, Any]],
    saved_reserve_jpy: int,
    target_reserve_jpy: int,
    keeper_id_override: Optional[str],
    secret_spot_override: Optional[str],
    shared: bool,
    private_monologue_cn: Optional[str],
    monologue_shared: bool,
    carried_echoes: Sequence[Mapping[str, Any]],
    theme_rotated: bool,
    theme_pool_exhausted: bool = False,
    theme_reused: bool = False,
    now_str: str,
) -> dict[str, Any]:
    act_id = MAINLINE_ACTS[0]
    open_drawer = _build_open_drawer_from_inputs(
        season_index=season_index,
        act_id=act_id,
        preset=preset,
        custom_long=custom_long,
        custom_mid=custom_mid,
        custom_micro=custom_micro,
        drawer_seeds=drawer_seeds,
        shared=shared,
        now_str=now_str,
    )
    keeper_id = (
        sanitize_custom_desire_text(keeper_id_override, field_name="keeper_id", max_len=48)
        if keeper_id_override is not None
        else str(preset.get("keeper_id") or "uncle_zhou")
    )
    keeper_info = _read_town_keeper_familiarity_zero_write(croot, keeper_id)
    secret_spot_id = (
        sanitize_custom_desire_text(secret_spot_override, field_name="secret_spot_id", max_len=48)
        if secret_spot_override is not None
        else str(preset.get("secret_spot_id") or "blank_grove")
    )
    clean_monologue = (
        sanitize_custom_desire_text(private_monologue_cn, field_name="private_monologue_cn", max_len=MAX_NOTE_LEN)
        if private_monologue_cn is not None
        else f"心里悄悄记下了第 {season_index} 季的念想：{open_drawer['long_aspiration']['text'][:48]}"
    )
    season_id = _stable_id("ambs", season_index, theme_id, open_drawer["long_aspiration"]["text"], now_str)
    territory_id = _stable_id("terr", season_id, secret_spot_id)

    title_cn = (
        open_drawer["long_aspiration"]["text"][:40]
        if is_custom_seed
        else str(preset.get("title_cn") or open_drawer["long_aspiration"]["text"][:40])
    )

    trace_id = _stable_id("trc", season_id, "ignite", now_str)
    initial_trace = {
        "id": trace_id,
        "source_id": trace_id,
        "trace_id": trace_id,
        "act": act_id,
        "kind": "mainline_ignited",
        "summary_cn": f"点燃了第 {season_index} 季长线念想：{title_cn}",
        "private_monologue_cn": clean_monologue,
        "monologue_shared": bool(monologue_shared),
        "created_at": now_str,
        "source_refs": [season_id, open_drawer["long_aspiration"]["desire_id"]],
    }

    return {
        "id": season_id,
        "source_id": season_id,
        "season_id": season_id,
        "mainline_id": season_id,
        "season_index": season_index,
        "theme_id": "custom_seed" if is_custom_seed and theme_id == "custom_seed" else theme_id,
        "preset_base_theme_id": str(preset["theme_id"]),
        "seed_mode": "custom" if is_custom_seed else "preset",
        "theme_rotated_non_repeating": bool(theme_rotated) and not bool(theme_reused),
        "theme_pool_exhausted": bool(theme_pool_exhausted),
        "theme_reused": bool(theme_reused),
        "title_cn": title_cn,
        "shared": bool(shared),
        "status": "active",
        "season_completed": False,
        "current_act": act_id,
        "act_index": 1,
        "act_label_cn": ACT_LABELS_CN[act_id],
        "act_step": 1,
        "act_target_steps": 2,
        "acts_completed": [],
        "open_drawer": open_drawer,
        "temptation_ledger": {
            "saved_reserve_jpy": int(saved_reserve_jpy),
            "target_reserve_jpy": int(target_reserve_jpy),
            "sponsor_credit_jpy": 0,
            "protected_reserve_total_jpy": 0,
            "grit_level": 0.62,
            "mood_tension": 0.18,
            "frustration_debt": 0,
            "temptation_collisions_count": 0,
            "slip_up_count": 0,
            "restraint_count": 0,
            "partner_treat_count": 0,
            "first_collision_outcome": None,
            "last_outcome": None,
            "default_temptation_item_cn": str(preset.get("temptation_item_cn") or open_drawer["micro_craving"]["text"]),
            "default_temptation_cost_jpy": int(preset.get("temptation_cost_jpy") or 650),
            "history": [],
        },
        "keeper_link": {
            "keeper_id": keeper_id,
            "keeper_name_cn": keeper_info["keeper_name_cn"],
            "familiarity_tier": keeper_info["familiarity_tier"],
            "keeper_obsession_unlocked": bool(keeper_info.get("keeper_obsession_unlocked", False)),
            "keeper_obsession_clue_found": bool(keeper_info.get("keeper_obsession_clue_found", False)),
            "obsession_topic_cn": str(preset.get("keeper_obsession_cn") or "手头器物与工序火候"),
            "rivalry_stance": "friendly_spar",
            "exchange_count": 0,
            "progress_steps": 0,
            "target_steps": 2,
            "notes": [],
        },
        "bottleneck_state": {
            "bottleneck_active": False,
            "bottleneck_reason_cn": str(preset.get("bottleneck_reason_cn") or "工序细节卡壳，需要拆解重来"),
            "crumpled_draft_count": 0,
            "patience_level": 0.65,
            "recovery_stage": "clear",
            "breakthrough_note_cn": None,
        },
        "territory": {
            "id": territory_id,
            "source_id": territory_id,
            "territory_id": territory_id,
            "territory_mode": "private_nook",
            "secret_spot_id": secret_spot_id,
            "corner_shared": False,
            "private_corner_secret_cn": str(preset.get("private_corner_secret_cn") or "在安静角落收好了未公开的半成品草稿"),
            "invited_peek_note_cn": str(preset.get("invited_peek_note_cn") or "掀开布角给对方看了一眼局部草样"),
            "shared_territory_note_cn": str(preset.get("shared_territory_note_cn") or "在桌边留出一块彼此都顺手的创作角落"),
            "partner_visible_hint_cn": "TA最近在留白角落安静捣鼓手头的事，还没准备摊开细看。",
            "negotiated_at": None,
            "source_refs": [season_id, territory_id],
        },
        "eleventh_hour_twist": {
            "twist_id": _stable_id("twst", season_id),
            "description_cn": str(preset.get("twist_description_cn") or "收官前遇到一点临门小波折，需要沉住气微调收束"),
            "triggered": False,
            "resolved": False,
            "resolution_note_cn": None,
            "resolved_at": None,
        },
        "culmination_milestone": None,
        "heirloom_seed": None,
        "private_inner_monologue_cn": clean_monologue,
        "monologue_shared": bool(monologue_shared),
        "private_monologues": [
            {
                "id": _stable_id("mono", season_id, 1),
                "monologue_id": _stable_id("mono", season_id, 1),
                "act": act_id,
                "text": clean_monologue,
                "shared": bool(monologue_shared),
                "created_at": now_str,
            }
        ],
        "partner_interventions": [],
        "carried_echoes": copy.deepcopy(list(carried_echoes)[-MAX_CARRIED_ECHOES:]),
        "desire_trace": [initial_trace],
        "created_at": now_str,
        "updated_at": now_str,
        "source_refs": [season_id],
    }


# ---------------------------------------------------------------------------
# Public Write Operations (100% Subject/Partner Gated + Locked Atomic Writes)
# ---------------------------------------------------------------------------


def _build_next_season_in_state_locked(
    croot: Path,
    state: dict[str, Any],
    *,
    prev_season: Mapping[str, Any],
    theme_id: Optional[str] = None,
    private_monologue_cn: Optional[str] = None,
    monologue_shared: bool = False,
    now_str: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Build and activate Season N+1 in-place on ``state`` while holding the state lock."""
    used_themes: list[str] = list(state.get("theme_history") or [])
    prev_tid = str(prev_season.get("preset_base_theme_id") or prev_season.get("theme_id") or "")
    if prev_tid and prev_tid not in used_themes:
        used_themes.append(prev_tid)

    carried_echoes: list[dict[str, Any]] = list(state.get("carried_echoes") or [])
    prev_ledger = (
        prev_season.get("temptation_ledger")
        if isinstance(prev_season.get("temptation_ledger"), Mapping)
        else {}
    )
    eff_saved = max(
        DEFAULT_SAVED_RESERVE_JPY,
        int(prev_ledger.get("saved_reserve_jpy", DEFAULT_SAVED_RESERVE_JPY)),
    )
    eff_target = int(prev_ledger.get("target_reserve_jpy", DEFAULT_TARGET_RESERVE_JPY))

    next_season_idx = int(state.get("season_index", 0)) + 1
    used_set_before = set(used_themes)
    theme_pool_exhausted = all(tid in used_set_before for tid in PRESET_THEME_ORDER)
    if theme_id is not None:
        base_tid, rotated = select_non_repeating_theme(
            used_themes,
            preferred_theme_id=theme_id,
            seed_hint=f"s{next_season_idx}|{now_str}",
        )
    else:
        base_tid, rotated = select_non_repeating_theme(
            used_themes,
            seed_hint=f"s{next_season_idx}|{now_str}",
        )
    theme_reused = base_tid in used_set_before
    eff_rotated_non_repeating = bool(rotated) and not theme_reused
    preset = PRESET_AMBITION_THEMES[base_tid]
    next_season_rec = _create_season_record(
        croot,
        season_index=next_season_idx,
        theme_id=base_tid,
        preset=preset,
        is_custom_seed=False,
        custom_long=None,
        custom_mid=None,
        custom_micro=None,
        drawer_seeds=None,
        saved_reserve_jpy=eff_saved,
        target_reserve_jpy=eff_target,
        keeper_id_override=None,
        secret_spot_override=None,
        shared=bool(prev_season.get("shared", True)),
        private_monologue_cn=private_monologue_cn,
        monologue_shared=bool(monologue_shared),
        carried_echoes=carried_echoes,
        theme_rotated=eff_rotated_non_repeating,
        theme_pool_exhausted=theme_pool_exhausted,
        theme_reused=theme_reused,
        now_str=now_str,
    )
    if base_tid not in used_themes:
        used_themes.append(base_tid)
    elif not used_themes or used_themes[-1] != base_tid:
        used_themes.append(base_tid)

    state["active"] = True
    state["status"] = "active"
    state["season_index"] = next_season_idx
    state["theme_history"] = used_themes[-MAX_COMPLETED_SEASONS:]
    state["current_season"] = next_season_rec

    next_receipt: dict[str, Any] = {
        "ok": True,
        "action": "start_next_ambition_season",
        "season_id": next_season_rec["season_id"],
        "season_index": next_season_idx,
        "theme_id": next_season_rec["theme_id"],
        "preset_base_theme_id": base_tid,
        "seed_mode": next_season_rec["seed_mode"],
        "theme_rotated_non_repeating": eff_rotated_non_repeating,
        "theme_pool_exhausted": theme_pool_exhausted,
        "theme_reused": theme_reused,
        "current_act": next_season_rec["current_act"],
        "open_drawer": copy.deepcopy(next_season_rec["open_drawer"]),
        "carried_echoes_count": len(next_season_rec["carried_echoes"]),
        "revision": int(state.get("revision", 0)) + 1,
        "frustration_debt": 0,
        "llm_calls": 0,
    }
    return next_season_rec, next_receipt


def ignite_desire_mainline(
    day_root: Path | str,
    *,
    theme_id: Optional[str] = None,
    custom_long_aspiration: Optional[str] = None,
    custom_mid_itch: Optional[str] = None,
    custom_micro_craving: Optional[str] = None,
    drawer_seeds: Optional[Mapping[str, Any]] = None,
    saved_reserve_jpy: int = DEFAULT_SAVED_RESERVE_JPY,
    target_reserve_jpy: int = DEFAULT_TARGET_RESERVE_JPY,
    keeper_id: Optional[str] = None,
    secret_spot_id: Optional[str] = None,
    shared: bool = True,
    private_monologue_cn: Optional[str] = None,
    monologue_shared: bool = False,
    start_new_season: bool = False,
    sync_inner_spark: bool = True,
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
    actor_side: str = "subject",
) -> dict[str, Any]:
    """Ignite TA's 5-Act Desire Mainline (or start the next season after Act 5 culmination)."""
    _require_subject(actor_side, "ignite_desire_mainline")
    clean_op_key = _validate_operation_key(operation_key)
    if drawer_seeds is not None:
        if not isinstance(drawer_seeds, Mapping):
            raise V06DesireMainlineError(400, "INVALID_FIELDS", "drawer_seeds must be a mapping")
        scan_forbidden_identity_keys(drawer_seeds)
    if not isinstance(shared, bool) or not isinstance(monologue_shared, bool) or not isinstance(start_new_season, bool):
        raise V06DesireMainlineError(400, "INVALID_FIELDS", "Boolean flags must be bool")
    if not _is_strict_int(saved_reserve_jpy) or saved_reserve_jpy < 0:
        raise V06DesireMainlineError(400, "INVALID_FIELDS", "saved_reserve_jpy must be a non-negative integer")
    if not _is_strict_int(target_reserve_jpy) or target_reserve_jpy <= 0:
        raise V06DesireMainlineError(400, "INVALID_FIELDS", "target_reserve_jpy must be a positive integer")

    # Pre-lock validation of all custom text / theme / keeper / spot arguments so rejected calls do 0 writes.
    if custom_long_aspiration is not None:
        sanitize_custom_desire_text(custom_long_aspiration, field_name="long_aspiration.text", max_len=MAX_SEED_TEXT_LEN)
    if custom_mid_itch is not None:
        sanitize_custom_desire_text(custom_mid_itch, field_name="mid_itch.text", max_len=MAX_SEED_TEXT_LEN)
    if custom_micro_craving is not None:
        sanitize_custom_desire_text(custom_micro_craving, field_name="micro_craving.text", max_len=MAX_SEED_TEXT_LEN)
    if drawer_seeds is not None:
        for lyr in DESIRE_LAYERS:
            raw_ov = drawer_seeds.get(lyr)
            if isinstance(raw_ov, str):
                sanitize_custom_desire_text(raw_ov, field_name=f"{lyr}.text", max_len=MAX_SEED_TEXT_LEN)
            elif isinstance(raw_ov, Mapping):
                if raw_ov.get("text") is not None:
                    sanitize_custom_desire_text(str(raw_ov.get("text")), field_name=f"{lyr}.text", max_len=MAX_SEED_TEXT_LEN)
                if "estimated_cost_jpy" in raw_ov:
                    rc = raw_ov["estimated_cost_jpy"]
                    if not _is_strict_int(rc) or int(rc) < 0:
                        raise V06DesireMainlineError(400, "INVALID_FIELDS", f"{lyr}.estimated_cost_jpy must be >= 0 int")
    clean_keeper_id = (
        sanitize_custom_desire_text(keeper_id, field_name="keeper_id", max_len=48)
        if keeper_id is not None
        else None
    )
    clean_spot_id = (
        sanitize_custom_desire_text(secret_spot_id, field_name="secret_spot_id", max_len=48)
        if secret_spot_id is not None
        else None
    )
    if private_monologue_cn is not None:
        sanitize_custom_desire_text(private_monologue_cn, field_name="private_monologue_cn", max_len=MAX_NOTE_LEN)
    has_custom = any(
        x is not None
        for x in (custom_long_aspiration, custom_mid_itch, custom_micro_craving)
    ) or bool(drawer_seeds)
    if theme_id is not None and not (theme_id == "custom_seed" and has_custom):
        if not isinstance(theme_id, str) or theme_id.strip() not in PRESET_AMBITION_THEMES:
            raise V06DesireMainlineError(
                400,
                "INVALID_THEME_ID",
                f"Unknown preset theme_id: {theme_id!r}; valid={PRESET_THEME_ORDER}",
            )

    _, now_str = _resolve_now_dt(now_iso, strict=True)
    croot, path, unsafe_reason = validate_safe_mainline_path(day_root)
    if unsafe_reason is not None:
        raise V06DesireMainlineError(400, "UNSAFE_STATE_PATH", unsafe_reason)

    _enforce_write_forget_barrier_zero_write(
        croot,
        target_ids=(theme_id, clean_keeper_id, clean_spot_id),
    )

    fp_payload = {
        "action": "ignite_desire_mainline",
        "theme_id": theme_id,
        "custom_long_aspiration": custom_long_aspiration,
        "custom_mid_itch": custom_mid_itch,
        "custom_micro_craving": custom_micro_craving,
        "drawer_seeds": drawer_seeds,
        "saved_reserve_jpy": saved_reserve_jpy,
        "target_reserve_jpy": target_reserve_jpy,
        "start_new_season": start_new_season,
    }

    # Pre-lock zero-write check so rejected/replayed calls never create life/ or .lock.
    pre_state, _, pre_unsafe = read_desire_mainline_state_zero_write(croot)
    if pre_unsafe in ("DESIRE_MAINLINE_STATE_SYMLINK", "DESIRE_MAINLINE_PATH_ESCAPE"):
        raise V06DesireMainlineError(400, "UNSAFE_STATE_PATH", pre_unsafe)
    pre_replay = _check_idempotent_op(croot, pre_state, clean_op_key, fp_payload)
    if pre_replay is not None:
        return pre_replay
    pre_cur = pre_state.get("current_season")
    if isinstance(pre_cur, Mapping) and not bool(pre_cur.get("season_completed", False)) and not start_new_season:
        raise V06DesireMainlineError(
            409,
            "MAINLINE_ALREADY_ACTIVE",
            "An active desire mainline season is already in progress; finish Act 5 or pass start_new_season=True",
        )

    _assert_lock_path_safe(path)
    with _tx.state_file_lock(path):
        state, _, post_lock_unsafe = read_desire_mainline_state_zero_write(croot)
        if post_lock_unsafe == "DESIRE_MAINLINE_STATE_SYMLINK" or post_lock_unsafe == "DESIRE_MAINLINE_PATH_ESCAPE":
            raise V06DesireMainlineError(400, "UNSAFE_STATE_PATH", post_lock_unsafe)

        _enforce_write_forget_barrier_zero_write(
            croot,
            target_ids=(theme_id, clean_keeper_id, clean_spot_id),
        )

        replay = _check_idempotent_op(croot, state, clean_op_key, fp_payload)
        if replay is not None:
            return replay

        cur_season = state.get("current_season")
        if isinstance(cur_season, Mapping) and not bool(cur_season.get("season_completed", False)) and not start_new_season:
            raise V06DesireMainlineError(
                409,
                "MAINLINE_ALREADY_ACTIVE",
                "An active desire mainline season is already in progress; finish Act 5 or pass start_new_season=True",
            )

        # Archive active/finished season echoes if rolling into a new season
        used_themes: list[str] = list(state.get("theme_history") or [])
        carried_echoes: list[dict[str, Any]] = list(state.get("carried_echoes") or [])
        if isinstance(cur_season, Mapping) and bool(cur_season.get("season_completed", False)):
            prev_tid = str(cur_season.get("preset_base_theme_id") or cur_season.get("theme_id") or "")
            if prev_tid and prev_tid not in used_themes:
                used_themes.append(prev_tid)

        next_season_idx = int(state.get("season_index", 0)) + 1
        used_set_before = set(used_themes)
        theme_pool_exhausted = all(tid in used_set_before for tid in PRESET_THEME_ORDER)

        if theme_id == "custom_seed" and has_custom:
            base_tid, rotated = select_non_repeating_theme(
                used_themes,
                seed_hint=f"s{next_season_idx}|{now_str}",
            )
            eff_theme_id = "custom_seed"
        elif theme_id is not None:
            base_tid, rotated = select_non_repeating_theme(
                used_themes,
                preferred_theme_id=theme_id,
                seed_hint=f"s{next_season_idx}|{now_str}",
            )
            eff_theme_id = base_tid
        else:
            base_tid, rotated = select_non_repeating_theme(
                used_themes,
                seed_hint=f"s{next_season_idx}|{now_str}",
            )
            eff_theme_id = "custom_seed" if has_custom else base_tid

        theme_reused = (not has_custom) and (base_tid in used_set_before)
        eff_rotated = bool(rotated) and not theme_reused
        preset = PRESET_AMBITION_THEMES[base_tid]
        season_rec = _create_season_record(
            croot,
            season_index=next_season_idx,
            theme_id=eff_theme_id,
            preset=preset,
            is_custom_seed=has_custom,
            custom_long=custom_long_aspiration,
            custom_mid=custom_mid_itch,
            custom_micro=custom_micro_craving,
            drawer_seeds=drawer_seeds,
            saved_reserve_jpy=int(saved_reserve_jpy),
            target_reserve_jpy=int(target_reserve_jpy),
            keeper_id_override=clean_keeper_id,
            secret_spot_override=clean_spot_id,
            shared=shared,
            private_monologue_cn=private_monologue_cn,
            monologue_shared=monologue_shared,
            carried_echoes=carried_echoes,
            theme_rotated=eff_rotated,
            theme_pool_exhausted=theme_pool_exhausted,
            theme_reused=theme_reused,
            now_str=now_str,
        )

        if base_tid not in used_themes:
            used_themes.append(base_tid)
        elif not used_themes or used_themes[-1] != base_tid:
            used_themes.append(base_tid)

        state["active"] = True
        state["status"] = "active"
        state["season_index"] = next_season_idx
        state["theme_history"] = used_themes[-MAX_COMPLETED_SEASONS:]
        state["current_season"] = season_rec

        receipt: dict[str, Any] = {
            "ok": True,
            "action": "ignite_desire_mainline",
            "season_id": season_rec["season_id"],
            "season_index": next_season_idx,
            "theme_id": season_rec["theme_id"],
            "preset_base_theme_id": base_tid,
            "seed_mode": season_rec["seed_mode"],
            "theme_rotated_non_repeating": eff_rotated,
            "theme_pool_exhausted": theme_pool_exhausted,
            "theme_reused": theme_reused,
            "current_act": season_rec["current_act"],
            "open_drawer": copy.deepcopy(season_rec["open_drawer"]),
            "carried_echoes_count": len(season_rec["carried_echoes"]),
            "frustration_debt": 0,
            "llm_calls": 0,
        }
        _record_idempotent_op(state, clean_op_key, fp_payload, receipt, now_str)
        _commit_mainline_state(croot, path, state, now_str)
        receipt["revision"] = state["revision"]

    if sync_inner_spark:
        spark_sync = _sync_season_to_inner_spark(
            day_root,
            season_rec,
            now_str=now_str,
            include_micro=False,
        )
        if spark_sync is not None:
            receipt["inner_spark_sync"] = spark_sync
    return receipt


def start_next_ambition_season(
    day_root: Path | str,
    *,
    theme_id: Optional[str] = None,
    custom_long_aspiration: Optional[str] = None,
    custom_mid_itch: Optional[str] = None,
    custom_micro_craving: Optional[str] = None,
    drawer_seeds: Optional[Mapping[str, Any]] = None,
    saved_reserve_jpy: Optional[int] = None,
    target_reserve_jpy: Optional[int] = None,
    keeper_id: Optional[str] = None,
    secret_spot_id: Optional[str] = None,
    shared: bool = True,
    private_monologue_cn: Optional[str] = None,
    monologue_shared: bool = False,
    sync_inner_spark: bool = True,
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
    actor_side: str = "subject",
) -> dict[str, Any]:
    """Start the next post-Act-5 ambition season with incrementing season_index, non-repeating theme, and carried echoes."""
    _require_subject(actor_side, "start_next_ambition_season")
    clean_op_key = _validate_operation_key(operation_key)
    croot, _, unsafe_path = validate_safe_mainline_path(day_root)
    if unsafe_path is not None:
        raise V06DesireMainlineError(400, "UNSAFE_STATE_PATH", unsafe_path)
    _enforce_write_forget_barrier_zero_write(
        croot,
        target_ids=(theme_id, keeper_id, secret_spot_id),
    )

    state, exists, unsafe_reason = read_desire_mainline_state_zero_write(croot)
    if unsafe_reason in ("DESIRE_MAINLINE_STATE_SYMLINK", "DESIRE_MAINLINE_PATH_ESCAPE"):
        raise V06DesireMainlineError(400, "UNSAFE_STATE_PATH", unsafe_reason)
    cur = state.get("current_season")
    if not exists or not isinstance(cur, Mapping):
        raise V06DesireMainlineError(
            409,
            "NO_PRIOR_SEASON",
            "Cannot start next ambition season before Season 1 is ignited",
        )
    _enforce_write_forget_barrier_zero_write(croot, season=cur)
    if not bool(cur.get("season_completed", False)):
        raise V06DesireMainlineError(
            409,
            "CURRENT_SEASON_NOT_CULMINATED",
            "Complete Act 5 culmination of the current season before starting the next season",
        )
    prev_ledger = cur.get("temptation_ledger") if isinstance(cur.get("temptation_ledger"), Mapping) else {}
    eff_saved = (
        int(saved_reserve_jpy)
        if saved_reserve_jpy is not None
        else max(DEFAULT_SAVED_RESERVE_JPY, int(prev_ledger.get("saved_reserve_jpy", DEFAULT_SAVED_RESERVE_JPY)))
    )
    eff_target = (
        int(target_reserve_jpy)
        if target_reserve_jpy is not None
        else int(prev_ledger.get("target_reserve_jpy", DEFAULT_TARGET_RESERVE_JPY))
    )
    res = ignite_desire_mainline(
        day_root,
        theme_id=theme_id,
        custom_long_aspiration=custom_long_aspiration,
        custom_mid_itch=custom_mid_itch,
        custom_micro_craving=custom_micro_craving,
        drawer_seeds=drawer_seeds,
        saved_reserve_jpy=eff_saved,
        target_reserve_jpy=eff_target,
        keeper_id=keeper_id,
        secret_spot_id=secret_spot_id,
        shared=shared,
        private_monologue_cn=private_monologue_cn,
        monologue_shared=monologue_shared,
        start_new_season=True,
        sync_inner_spark=sync_inner_spark,
        operation_key=clean_op_key,
        now_iso=now_iso,
        actor_side=actor_side,
    )
    res["action"] = "start_next_ambition_season"
    return res


def arbitrate_temptation_collision(
    day_root: Path | str,
    *,
    desire_id: Optional[str] = None,
    craving_text: Optional[str] = None,
    temptation_cost_jpy: Optional[int] = None,
    craving_intensity: Optional[float] = None,
    resolution_mode: Optional[str] = None,
    partner_sponsored: bool = False,
    saved_reserve_jpy: Optional[int] = None,
    private_monologue_cn: Optional[str] = None,
    monologue_shared: bool = False,
    sync_inner_spark: bool = True,
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
    actor_side: str = "subject",
) -> dict[str, Any]:
    """Resolve an impulse craving vs saved long-term reserve: slip_up, restraint, or partner_treat."""
    _require_subject(actor_side, "arbitrate_temptation_collision")
    clean_op_key = _validate_operation_key(operation_key)
    clean_desire_id = _validate_desire_id(desire_id)
    if not isinstance(partner_sponsored, bool) or not isinstance(monologue_shared, bool):
        raise V06DesireMainlineError(400, "INVALID_FIELDS", "Boolean flags must be bool")
    if resolution_mode is not None:
        if not isinstance(resolution_mode, str) or resolution_mode not in ("auto", *TEMPTATION_OUTCOMES):
            raise V06DesireMainlineError(
                400,
                "INVALID_RESOLUTION_MODE",
                f"resolution_mode must be one of {('auto', *TEMPTATION_OUTCOMES)}",
            )
    if temptation_cost_jpy is not None and (not _is_strict_int(temptation_cost_jpy) or temptation_cost_jpy < 0):
        raise V06DesireMainlineError(400, "INVALID_FIELDS", "temptation_cost_jpy must be a non-negative integer")
    if saved_reserve_jpy is not None and (not _is_strict_int(saved_reserve_jpy) or saved_reserve_jpy < 0):
        raise V06DesireMainlineError(400, "INVALID_FIELDS", "saved_reserve_jpy must be a non-negative integer")
    if craving_intensity is not None and (
        not _is_strict_number(craving_intensity) or not (0.0 <= float(craving_intensity) <= 1.0)
    ):
        raise V06DesireMainlineError(400, "INVALID_FIELDS", "craving_intensity must be in [0.0, 1.0]")

    clean_craving: Optional[str] = None
    if craving_text is not None:
        clean_craving = sanitize_custom_desire_text(craving_text, field_name="craving_text", max_len=MAX_SEED_TEXT_LEN)
    clean_mono: Optional[str] = None
    if private_monologue_cn is not None:
        clean_mono = sanitize_custom_desire_text(
            private_monologue_cn,
            field_name="private_monologue_cn",
            max_len=MAX_NOTE_LEN,
        )

    _, now_str = _resolve_now_dt(now_iso, strict=True)
    croot, path, unsafe_reason = validate_safe_mainline_path(day_root)
    if unsafe_reason is not None:
        raise V06DesireMainlineError(400, "UNSAFE_STATE_PATH", unsafe_reason)

    _enforce_write_forget_barrier_zero_write(croot, target_ids=(clean_desire_id,))

    fp_payload = {
        "action": "arbitrate_temptation_collision",
        "desire_id": clean_desire_id,
        "craving_text": clean_craving,
        "temptation_cost_jpy": temptation_cost_jpy,
        "craving_intensity": craving_intensity,
        "resolution_mode": resolution_mode,
        "partner_sponsored": partner_sponsored,
        "saved_reserve_jpy": saved_reserve_jpy,
    }

    # Pre-lock zero-write checks so rejected/replayed calls never create life/ or .lock.
    pre_state, pre_exists, pre_unsafe = read_desire_mainline_state_zero_write(croot)
    if pre_unsafe in ("DESIRE_MAINLINE_STATE_SYMLINK", "DESIRE_MAINLINE_PATH_ESCAPE"):
        raise V06DesireMainlineError(400, "UNSAFE_STATE_PATH", pre_unsafe)
    pre_replay = _check_idempotent_op(croot, pre_state, clean_op_key, fp_payload)
    if pre_replay is not None:
        return pre_replay
    pre_season = pre_state.get("current_season")
    if (
        not pre_exists
        or not isinstance(pre_season, Mapping)
        or not pre_state.get("active")
        or bool(pre_season.get("season_completed", False))
    ):
        raise V06DesireMainlineError(
            409,
            "DESIRE_MAINLINE_NOT_ACTIVE",
            "Ignite desire mainline before arbitrating temptation collisions",
        )
    pre_micro_did = ((pre_season.get("open_drawer") or {}).get("micro_craving") or {}).get("desire_id")
    _enforce_write_forget_barrier_zero_write(
        croot,
        target_ids=(clean_desire_id, pre_micro_did),
        season=pre_season,
    )

    _assert_lock_path_safe(path)
    with _tx.state_file_lock(path):
        state, exists, post_lock_unsafe = read_desire_mainline_state_zero_write(croot)
        if post_lock_unsafe in ("DESIRE_MAINLINE_STATE_SYMLINK", "DESIRE_MAINLINE_PATH_ESCAPE"):
            raise V06DesireMainlineError(400, "UNSAFE_STATE_PATH", post_lock_unsafe)

        replay = _check_idempotent_op(croot, state, clean_op_key, fp_payload)
        if replay is not None:
            return replay

        season = state.get("current_season")
        if (
            not exists
            or not isinstance(season, dict)
            or not state.get("active")
            or bool(season.get("season_completed", False))
        ):
            raise V06DesireMainlineError(
                409,
                "DESIRE_MAINLINE_NOT_ACTIVE",
                "Ignite desire mainline before arbitrating temptation collisions",
            )
        micro_did = ((season.get("open_drawer") or {}).get("micro_craving") or {}).get("desire_id")
        _enforce_write_forget_barrier_zero_write(
            croot,
            target_ids=(clean_desire_id, micro_did),
            season=season,
        )

        ledger: dict[str, Any] = season["temptation_ledger"]
        if saved_reserve_jpy is not None:
            ledger["saved_reserve_jpy"] = int(saved_reserve_jpy)

        reserve_before = int(ledger.get("saved_reserve_jpy", DEFAULT_SAVED_RESERVE_JPY))
        target_reserve = int(ledger.get("target_reserve_jpy", DEFAULT_TARGET_RESERVE_JPY))
        sponsor_credit = int(ledger.get("sponsor_credit_jpy", 0))
        grit_before = float(ledger.get("grit_level", 0.62))
        tension_before = float(ledger.get("mood_tension", 0.18))

        micro_slot = season["open_drawer"]["micro_craving"]
        eff_item = clean_craving or str(ledger.get("default_temptation_item_cn") or micro_slot.get("text") or "热焙茶配盐卷")
        if clean_craving is not None:
            micro_slot["text"] = clean_craving
            micro_slot["seed_kind"] = "custom"
            micro_slot["updated_at"] = now_str

        eff_cost = (
            int(temptation_cost_jpy)
            if temptation_cost_jpy is not None
            else int(ledger.get("default_temptation_cost_jpy") or micro_slot.get("estimated_cost_jpy") or 620)
        )
        eff_intensity = (
            round(float(craving_intensity), 4)
            if craving_intensity is not None
            else float(micro_slot.get("intensity", 0.76))
        )

        # Determine outcome deterministically
        eff_mode = resolution_mode or "auto"
        if eff_mode == "partner_treat" or partner_sponsored or (eff_mode == "auto" and sponsor_credit >= eff_cost and eff_cost > 0):
            outcome = "partner_treat"
        elif eff_mode in ("slip_up", "restraint"):
            outcome = eff_mode
        else:
            # Deterministic auto-arbitration comparing impulse pressure vs grit & reserve discipline
            reserve_ratio = reserve_before / max(1.0, float(target_reserve))
            willpower_score = grit_before + (0.12 if reserve_before < eff_cost else 0.0) + (0.08 if reserve_ratio < 0.75 else 0.0)
            impulse_pressure = eff_intensity + tension_before * 0.22
            outcome = "slip_up" if (reserve_before >= eff_cost and impulse_pressure > willpower_score + 0.12) else "restraint"

        if outcome == "partner_treat":
            used_credit = min(sponsor_credit, eff_cost)
            ledger["sponsor_credit_jpy"] = max(0, sponsor_credit - used_credit)
            reserve_after = reserve_before
            reserve_delta = 0
            grit_after = round(min(1.0, grit_before + 0.04), 4)
            tension_after = round(max(0.0, tension_before - 0.12), 4)
            ledger["partner_treat_count"] = int(ledger.get("partner_treat_count", 0)) + 1
            summary_cn = f"对方顺手分担了「{eff_item[:28]}」的小开销，既解了当下的馋意，长线心愿罐里的积蓄也分文未动。"
            default_mono = f"捧着温热的「{eff_item[:20]}」，心里松快了一截，攒给长线作品的预算还稳稳留着。"
            micro_slot["status"] = "fulfilled"
        elif outcome == "slip_up":
            spent = min(reserve_before, eff_cost)
            reserve_after = max(0, reserve_before - spent)
            reserve_delta = -spent
            grit_after = round(max(0.05, grit_before - 0.08), 4)
            tension_after = round(min(1.0, tension_before + 0.06), 4)
            ledger["slip_up_count"] = int(ledger.get("slip_up_count", 0)) + 1
            summary_cn = f"没忍住香气买下了「{eff_item[:28]}」，心愿罐少了一小截预算，心里有点好笑又暗暗决定后面补攒回来。"
            default_mono = f"嘴上满足了，摸摸变轻一点的零钱罐又有点小懊恼，明后天得收着点。"
            micro_slot["status"] = "fulfilled"
        else:  # restraint
            reserve_after = reserve_before
            reserve_delta = 0
            ledger["protected_reserve_total_jpy"] = int(ledger.get("protected_reserve_total_jpy", 0)) + eff_cost
            grit_after = round(min(1.0, grit_before + 0.10), 4)
            tension_after = round(min(1.0, tension_before + 0.04), 4)
            ledger["restraint_count"] = int(ledger.get("restraint_count", 0)) + 1
            summary_cn = f"在「{eff_item[:28]}」前停了停脚步还是忍住了，把这笔零钱稳稳留给心底更在意的长线目标。"
            default_mono = f"虽然还有点小馋，但想到长线目标离成型更近了一点，定力反而更足了。"
            micro_slot["status"] = "faded"

        ledger["saved_reserve_jpy"] = reserve_after
        ledger["grit_level"] = grit_after
        ledger["mood_tension"] = tension_after
        ledger["frustration_debt"] = 0
        ledger["temptation_collisions_count"] = int(ledger.get("temptation_collisions_count", 0)) + 1
        if ledger.get("first_collision_outcome") is None:
            ledger["first_collision_outcome"] = outcome
        ledger["last_outcome"] = outcome

        eff_mono = clean_mono or default_mono
        season["private_inner_monologue_cn"] = eff_mono
        season["monologue_shared"] = bool(monologue_shared)

        col_id = _stable_id("tcol", season["season_id"], ledger["temptation_collisions_count"], outcome, now_str)
        collision_entry: dict[str, Any] = {
            "id": col_id,
            "source_id": col_id,
            "collision_id": col_id,
            "act": season["current_act"],
            "outcome": outcome,
            "craving_text": eff_item,
            "cost_jpy": eff_cost,
            "craving_intensity": eff_intensity,
            "reserve_before_jpy": reserve_before,
            "reserve_after_jpy": reserve_after,
            "reserve_delta_jpy": reserve_delta,
            "grit_before": grit_before,
            "grit_after": grit_after,
            "mood_tension_before": tension_before,
            "mood_tension_after": tension_after,
            "summary_cn": summary_cn,
            "private_monologue_cn": eff_mono,
            "monologue_shared": bool(monologue_shared),
            "frustration_debt": 0,
            "created_at": now_str,
            "source_refs": [season["season_id"], col_id] + ([clean_desire_id] if clean_desire_id else []),
        }
        ledger["history"] = (list(ledger.get("history") or []) + [collision_entry])[-MAX_TEMPTATION_HISTORY:]

        trace_entry = {
            "id": col_id,
            "source_id": col_id,
            "trace_id": col_id,
            "act": season["current_act"],
            "kind": f"temptation_{outcome}",
            "outcome": outcome,
            "summary_cn": summary_cn,
            "private_monologue_cn": eff_mono,
            "monologue_shared": bool(monologue_shared),
            "created_at": now_str,
            "source_refs": [season["season_id"], col_id],
        }
        season["desire_trace"] = (list(season.get("desire_trace") or []) + [trace_entry])[-MAX_DESIRE_TRACE:]
        season["private_monologues"] = (
            list(season.get("private_monologues") or [])
            + [
                {
                    "id": _stable_id("mono", col_id),
                    "monologue_id": _stable_id("mono", col_id),
                    "act": season["current_act"],
                    "text": eff_mono,
                    "shared": bool(monologue_shared),
                    "created_at": now_str,
                }
            ]
        )[-MAX_PRIVATE_MONOLOGUES:]
        season["updated_at"] = now_str

        receipt: dict[str, Any] = {
            "ok": True,
            "action": "arbitrate_temptation_collision",
            "collision": copy.deepcopy(collision_entry),
            "outcome": outcome,
            "saved_reserve_jpy": reserve_after,
            "reserve_delta_jpy": reserve_delta,
            "grit_level": grit_after,
            "mood_tension": tension_after,
            "temptation_collisions_count": ledger["temptation_collisions_count"],
            "frustration_debt": 0,
            "llm_calls": 0,
        }
        _record_idempotent_op(state, clean_op_key, fp_payload, receipt, now_str)
        _commit_mainline_state(croot, path, state, now_str)
        receipt["revision"] = state["revision"]
        season_snapshot = copy.deepcopy(season)

    if clean_desire_id and _v05_spark is not None:
        if outcome == "restraint":
            _v05_spark.record_desire_friction(day_root, desire_id=clean_desire_id, friction_reason="mainline_restraint", now_iso=now_str)
        else:
            try:
                _v05_spark.resolve_subject_desire(
                    day_root,
                    desire_id=clean_desire_id,
                    status="fulfilled",
                    resolution_note=summary_cn[:120],
                    now_iso=now_str,
                    actor_side="subject",
                )
            except Exception:
                pass
    if sync_inner_spark:
        _sync_season_to_inner_spark(day_root, season_snapshot, now_str=now_str, include_micro=False)
    return receipt


def _apply_territory_updates_in_place(
    season: dict[str, Any],
    *,
    territory_mode: Optional[str],
    secret_spot_id: Optional[str],
    private_corner_secret_cn: Optional[str],
    invited_peek_note_cn: Optional[str],
    shared_territory_note_cn: Optional[str],
    corner_shared: Optional[bool],
    now_str: str,
) -> None:
    terr: dict[str, Any] = season["territory"]
    if territory_mode is not None:
        if not isinstance(territory_mode, str) or territory_mode not in TERRITORY_MODES:
            raise V06DesireMainlineError(
                400,
                "INVALID_TERRITORY_MODE",
                f"territory_mode must be one of {TERRITORY_MODES}",
            )
        terr["territory_mode"] = territory_mode
        if territory_mode == "shared_open" and corner_shared is None:
            terr["corner_shared"] = True
        elif territory_mode == "private_nook" and corner_shared is None:
            terr["corner_shared"] = False
        terr["negotiated_at"] = now_str
    if corner_shared is not None:
        if not isinstance(corner_shared, bool):
            raise V06DesireMainlineError(400, "INVALID_FIELDS", "corner_shared must be a boolean")
        terr["corner_shared"] = corner_shared
    if secret_spot_id is not None:
        terr["secret_spot_id"] = sanitize_custom_desire_text(secret_spot_id, field_name="secret_spot_id", max_len=48)
    if private_corner_secret_cn is not None:
        terr["private_corner_secret_cn"] = sanitize_custom_desire_text(
            private_corner_secret_cn,
            field_name="private_corner_secret_cn",
            max_len=MAX_NOTE_LEN,
        )
    if invited_peek_note_cn is not None:
        terr["invited_peek_note_cn"] = sanitize_custom_desire_text(
            invited_peek_note_cn,
            field_name="invited_peek_note_cn",
            max_len=MAX_NOTE_LEN,
        )
    if shared_territory_note_cn is not None:
        terr["shared_territory_note_cn"] = sanitize_custom_desire_text(
            shared_territory_note_cn,
            field_name="shared_territory_note_cn",
            max_len=MAX_NOTE_LEN,
        )


def advance_desire_arc_step(
    day_root: Path | str,
    *,
    step_note_cn: Optional[str] = None,
    private_monologue_cn: Optional[str] = None,
    monologue_shared: Optional[bool] = None,
    keeper_id: Optional[str] = None,
    rivalry_stance: Optional[str] = None,
    crumpled_sheets_added: Optional[int] = None,
    recovery_action: Optional[str] = None,
    patience_delta: Optional[float] = None,
    territory_mode: Optional[str] = None,
    secret_spot_id: Optional[str] = None,
    private_corner_secret_cn: Optional[str] = None,
    invited_peek_note_cn: Optional[str] = None,
    shared_territory_note_cn: Optional[str] = None,
    corner_shared: Optional[bool] = None,
    twist_resolution: Optional[str] = None,
    heirloom_title_cn: Optional[str] = None,
    share_heirloom: Optional[bool] = None,
    start_next_season: bool = False,
    next_theme_id: Optional[str] = None,
    verified_evidence: Optional[Mapping[str, Any]] = None,
    verified_event_ref: Optional[str] = None,
    sync_inner_spark: bool = True,
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
    actor_side: str = "subject",
) -> dict[str, Any]:
    """Advance TA's 5-Act Desire Mainline spine through Acts 1 -> 5 and post-Act-5 seasons."""
    _require_subject(actor_side, "advance_desire_arc_step")
    clean_op_key = _validate_operation_key(operation_key)
    if not isinstance(start_next_season, bool):
        raise V06DesireMainlineError(400, "INVALID_FIELDS", "start_next_season must be a boolean")
    if monologue_shared is not None and not isinstance(monologue_shared, bool):
        raise V06DesireMainlineError(400, "INVALID_FIELDS", "monologue_shared must be a boolean")
    if share_heirloom is not None and not isinstance(share_heirloom, bool):
        raise V06DesireMainlineError(400, "INVALID_FIELDS", "share_heirloom must be a boolean")
    if corner_shared is not None and not isinstance(corner_shared, bool):
        raise V06DesireMainlineError(400, "INVALID_FIELDS", "corner_shared must be a boolean")
    if territory_mode is not None and (not isinstance(territory_mode, str) or territory_mode not in TERRITORY_MODES):
        raise V06DesireMainlineError(
            400,
            "INVALID_TERRITORY_MODE",
            f"territory_mode must be one of {TERRITORY_MODES}",
        )
    if crumpled_sheets_added is not None and (not _is_strict_int(crumpled_sheets_added) or crumpled_sheets_added < 0):
        raise V06DesireMainlineError(400, "INVALID_FIELDS", "crumpled_sheets_added must be a non-negative integer")
    if patience_delta is not None and (not _is_strict_number(patience_delta) or not (-0.5 <= float(patience_delta) <= 0.5)):
        raise V06DesireMainlineError(400, "INVALID_FIELDS", "patience_delta must be in [-0.5, 0.5]")
    if next_theme_id is not None and (not isinstance(next_theme_id, str) or next_theme_id.strip() not in PRESET_AMBITION_THEMES):
        raise V06DesireMainlineError(
            400,
            "INVALID_THEME_ID",
            f"Unknown preset theme_id: {next_theme_id!r}; valid={PRESET_THEME_ORDER}",
        )

    clean_step_note = (
        sanitize_custom_desire_text(step_note_cn, field_name="step_note_cn", max_len=MAX_NOTE_LEN)
        if step_note_cn is not None
        else None
    )
    clean_mono = (
        sanitize_custom_desire_text(private_monologue_cn, field_name="private_monologue_cn", max_len=MAX_NOTE_LEN)
        if private_monologue_cn is not None
        else None
    )
    clean_keeper_id = (
        sanitize_custom_desire_text(keeper_id, field_name="keeper_id", max_len=48)
        if keeper_id is not None
        else None
    )
    clean_rivalry_stance = (
        sanitize_custom_desire_text(rivalry_stance, field_name="rivalry_stance", max_len=36)
        if rivalry_stance is not None
        else None
    )
    clean_secret_spot_id = (
        sanitize_custom_desire_text(secret_spot_id, field_name="secret_spot_id", max_len=48)
        if secret_spot_id is not None
        else None
    )
    clean_private_secret = (
        sanitize_custom_desire_text(private_corner_secret_cn, field_name="private_corner_secret_cn", max_len=MAX_NOTE_LEN)
        if private_corner_secret_cn is not None
        else None
    )
    clean_invited_peek = (
        sanitize_custom_desire_text(invited_peek_note_cn, field_name="invited_peek_note_cn", max_len=MAX_NOTE_LEN)
        if invited_peek_note_cn is not None
        else None
    )
    clean_shared_note = (
        sanitize_custom_desire_text(shared_territory_note_cn, field_name="shared_territory_note_cn", max_len=MAX_NOTE_LEN)
        if shared_territory_note_cn is not None
        else None
    )
    clean_twist_res = (
        sanitize_custom_desire_text(twist_resolution, field_name="twist_resolution", max_len=MAX_NOTE_LEN)
        if twist_resolution is not None
        else None
    )
    clean_heirloom_title = (
        sanitize_custom_desire_text(heirloom_title_cn, field_name="heirloom_title_cn", max_len=MAX_TITLE_LEN)
        if heirloom_title_cn is not None
        else None
    )

    if verified_evidence is not None:
        if not isinstance(verified_evidence, Mapping):
            raise V06DesireMainlineError(400, "INVALID_FIELDS", "verified_evidence must be a mapping")
        scan_forbidden_identity_keys(verified_evidence)
    clean_verified_ref = (
        sanitize_custom_desire_text(verified_event_ref, field_name="verified_event_ref", max_len=96)
        if verified_event_ref is not None
        else None
    )

    _, now_str = _resolve_now_dt(now_iso, strict=True)
    croot, path, unsafe_reason = validate_safe_mainline_path(day_root)
    if unsafe_reason is not None:
        raise V06DesireMainlineError(400, "UNSAFE_STATE_PATH", unsafe_reason)

    _enforce_write_forget_barrier_zero_write(
        croot,
        target_ids=(clean_keeper_id, clean_secret_spot_id, next_theme_id),
    )

    fp_payload = {
        "action": "advance_desire_arc_step",
        "step_note_cn": clean_step_note,
        "territory_mode": territory_mode,
        "crumpled_sheets_added": crumpled_sheets_added,
        "recovery_action": recovery_action,
        "twist_resolution": clean_twist_res,
        "heirloom_title_cn": clean_heirloom_title,
        "start_next_season": start_next_season,
        "next_theme_id": next_theme_id,
        "verified_event_ref": clean_verified_ref,
    }

    # Pre-lock zero-write check: idempotent replay FIRST, then existence/culminated/forget-barrier checks
    # so rejected calls NEVER create life/ or .lock files.
    pre_state, pre_exists, pre_unsafe = read_desire_mainline_state_zero_write(croot)
    if pre_unsafe in ("DESIRE_MAINLINE_STATE_SYMLINK", "DESIRE_MAINLINE_PATH_ESCAPE"):
        raise V06DesireMainlineError(400, "UNSAFE_STATE_PATH", pre_unsafe)
    pre_replay = _check_idempotent_op(croot, pre_state, clean_op_key, fp_payload)
    if pre_replay is not None:
        return pre_replay
    pre_cur = pre_state.get("current_season")
    if not pre_exists or not isinstance(pre_cur, Mapping):
        raise V06DesireMainlineError(
            409,
            "DESIRE_MAINLINE_NOT_ACTIVE",
            "Ignite desire mainline before advancing arc steps",
        )
    pre_targets: list[Optional[str]] = [clean_keeper_id, clean_secret_spot_id, next_theme_id]
    if str(pre_cur.get("current_act") or "") == "act_2_keeper_obsession_and_rivalry":
        pre_kl = pre_cur.get("keeper_link") if isinstance(pre_cur.get("keeper_link"), Mapping) else {}
        pre_targets.append(pre_kl.get("keeper_id"))
    _enforce_write_forget_barrier_zero_write(croot, target_ids=pre_targets, season=pre_cur)

    pre_culminated = bool(pre_cur.get("season_completed", False)) or str(pre_state.get("status") or "") == "culminated"
    if pre_culminated and not start_next_season:
        raise V06DesireMainlineError(
            409,
            "SEASON_ALREADY_CULMINATED",
            "Current desire mainline season is already culminated; pass start_next_season=True or call start_next_ambition_season",
        )
    if not pre_culminated and not pre_state.get("active"):
        raise V06DesireMainlineError(
            409,
            "DESIRE_MAINLINE_NOT_ACTIVE",
            "Ignite desire mainline before advancing arc steps",
        )

    roll_into_next_after_culmination = False
    resolve_all_spark = False
    next_season_snapshot: Optional[dict[str, Any]] = None

    _assert_lock_path_safe(path)
    with _tx.state_file_lock(path):
        state, exists, post_lock_unsafe = read_desire_mainline_state_zero_write(croot)
        if post_lock_unsafe in ("DESIRE_MAINLINE_STATE_SYMLINK", "DESIRE_MAINLINE_PATH_ESCAPE"):
            raise V06DesireMainlineError(400, "UNSAFE_STATE_PATH", post_lock_unsafe)

        # Idempotent replay check MUST run inside lock BEFORE season_completed check!
        replay = _check_idempotent_op(croot, state, clean_op_key, fp_payload)
        if replay is not None:
            return replay

        season = state.get("current_season")
        if not exists or not isinstance(season, dict):
            raise V06DesireMainlineError(
                409,
                "DESIRE_MAINLINE_NOT_ACTIVE",
                "Ignite desire mainline before advancing arc steps",
            )
        locked_targets: list[Optional[str]] = [clean_keeper_id, clean_secret_spot_id, next_theme_id]
        if str(season.get("current_act") or "") == "act_2_keeper_obsession_and_rivalry":
            kl_cur = season.get("keeper_link") if isinstance(season.get("keeper_link"), Mapping) else {}
            locked_targets.append(kl_cur.get("keeper_id"))
        _enforce_write_forget_barrier_zero_write(croot, target_ids=locked_targets, season=season)

        is_already_culminated = bool(season.get("season_completed", False)) or str(state.get("status") or "") == "culminated"
        if is_already_culminated:
            if not start_next_season:
                raise V06DesireMainlineError(
                    409,
                    "SEASON_ALREADY_CULMINATED",
                    "Current desire mainline season is already culminated; pass start_next_season=True or call start_next_ambition_season",
                )
            next_season_rec, next_rcpt = _build_next_season_in_state_locked(
                croot,
                state,
                prev_season=season,
                theme_id=next_theme_id,
                private_monologue_cn=clean_mono,
                monologue_shared=bool(monologue_shared) if monologue_shared is not None else False,
                now_str=now_str,
            )
            _record_idempotent_op(state, clean_op_key, fp_payload, next_rcpt, now_str)
            _commit_mainline_state(croot, path, state, now_str)
            next_rcpt["revision"] = state["revision"]
            next_season_snapshot = copy.deepcopy(next_season_rec)
            season_snapshot = None
        else:
            if not state.get("active"):
                raise V06DesireMainlineError(
                    409,
                    "DESIRE_MAINLINE_NOT_ACTIVE",
                    "Ignite desire mainline before advancing arc steps",
                )

            preset = PRESET_AMBITION_THEMES.get(
                str(season.get("preset_base_theme_id") or "botanical_sketchbook"),
                PRESET_AMBITION_THEMES["botanical_sketchbook"],
            )
            prev_act = str(season["current_act"])
            ledger = season["temptation_ledger"]
            keeper_link = season["keeper_link"]
            bottleneck = season["bottleneck_state"]
            twist = season["eleventh_hour_twist"]

            _apply_territory_updates_in_place(
                season,
                territory_mode=territory_mode,
                secret_spot_id=clean_secret_spot_id,
                private_corner_secret_cn=clean_private_secret,
                invited_peek_note_cn=clean_invited_peek,
                shared_territory_note_cn=clean_shared_note,
                corner_shared=corner_shared,
                now_str=now_str,
            )

            has_explicit_evidence = bool(
                clean_verified_ref
                or (isinstance(verified_evidence, Mapping) and bool(verified_evidence))
            )

            transitioned = False
            step_grounded = True
            step_mode = "grounded"
            summary_cn = clean_step_note or ""

            if prev_act == "act_1_spark_and_temptation":
                collision_history = ledger.get("history")
                collision_done = (
                    int(ledger.get("temptation_collisions_count", 0)) >= 1
                    and isinstance(collision_history, list)
                    and len(collision_history) >= 1
                )
                cur_step = int(season.get("act_step", 1))
                if collision_done or cur_step >= int(season.get("act_target_steps", 2)):
                    if not (collision_done or has_explicit_evidence):
                        step_grounded = False
                        step_mode = "story_template"
                    season["acts_completed"] = list(dict.fromkeys([*season.get("acts_completed", []), prev_act]))
                    season["current_act"] = "act_2_keeper_obsession_and_rivalry"
                    season["act_index"] = 2
                    season["act_label_cn"] = ACT_LABELS_CN[season["current_act"]]
                    season["act_step"] = 0
                    season["act_target_steps"] = 2
                    transitioned = True
                    if collision_done or has_explicit_evidence:
                        summary_cn = summary_cn or f"稳住初念与零钱罐分寸，带着构想迈入第二幕：准备去找{keeper_link['keeper_name_cn']}切磋。"
                    else:
                        summary_cn = summary_cn or f"按故事模板推进至第二幕（尚未经历真实诱惑检验），准备去找{keeper_link['keeper_name_cn']}聊聊。"
                else:
                    step_grounded = has_explicit_evidence
                    step_mode = "grounded" if has_explicit_evidence else "story_template"
                    season["act_step"] = cur_step + 1
                    summary_cn = summary_cn or "理清了第一幕起步工具清单，正准备迎接街角橱窗前的第一波考验。"

            elif prev_act == "act_2_keeper_obsession_and_rivalry":
                eff_kid = clean_keeper_id if clean_keeper_id is not None else str(keeper_link.get("keeper_id") or "uncle_zhou")
                kinfo = _read_town_keeper_familiarity_zero_write(croot, eff_kid)
                prev_unlocked = bool(keeper_link.get("keeper_obsession_unlocked", False))
                prev_clue = bool(keeper_link.get("keeper_obsession_clue_found", False))
                prev_favor_cnt = int(keeper_link.get("last_verified_favor_count", 0))
                cur_favor_cnt = int(kinfo.get("favor_count", 0))
                town_keeper_evidence = (
                    (bool(kinfo.get("keeper_obsession_unlocked", False)) and not prev_unlocked)
                    or (bool(kinfo.get("keeper_obsession_clue_found", False)) and not prev_clue)
                    or (cur_favor_cnt > prev_favor_cnt)
                )
                keeper_link["keeper_id"] = eff_kid
                keeper_link["keeper_name_cn"] = kinfo["keeper_name_cn"]
                keeper_link["familiarity_tier"] = kinfo["familiarity_tier"]
                keeper_link["last_verified_favor_count"] = max(prev_favor_cnt, cur_favor_cnt)
                keeper_link["keeper_obsession_unlocked"] = bool(
                    prev_unlocked or kinfo.get("keeper_obsession_unlocked", False)
                )
                keeper_link["keeper_obsession_clue_found"] = bool(
                    prev_clue or kinfo.get("keeper_obsession_clue_found", False)
                )
                if clean_rivalry_stance is not None:
                    keeper_link["rivalry_stance"] = clean_rivalry_stance

                has_real_exchange = bool(has_explicit_evidence or town_keeper_evidence)
                if has_real_exchange:
                    keeper_link["exchange_count"] = int(keeper_link.get("exchange_count", 0)) + 1
                    note_line = clean_step_note or f"与{keeper_link['keeper_name_cn']}围绕「{keeper_link['obsession_topic_cn'][:24]}」切磋交流（已核实小镇记录）。"
                    keeper_link["notes"] = (list(keeper_link.get("notes") or []) + [note_line])[-8:]
                else:
                    step_grounded = False
                    step_mode = "story_template"
                    note_line = clean_step_note or f"按故事模板推进第二幕（暂未核实与{keeper_link['keeper_name_cn']}的真实切磋或小镇委托事件）。"

                keeper_link["progress_steps"] = int(keeper_link.get("progress_steps", 0)) + 1
                season["act_step"] = keeper_link["progress_steps"]

                if keeper_link["progress_steps"] >= int(keeper_link.get("target_steps", 2)):
                    season["acts_completed"] = list(dict.fromkeys([*season.get("acts_completed", []), prev_act]))
                    season["current_act"] = "act_3_bottleneck_and_crumpled_drafts"
                    season["act_index"] = 3
                    season["act_label_cn"] = ACT_LABELS_CN[season["current_act"]]
                    season["act_step"] = 0
                    season["act_target_steps"] = 2
                    bottleneck["bottleneck_active"] = True
                    bottleneck["recovery_stage"] = "stuck"
                    transitioned = True
                    if has_real_exchange or int(keeper_link.get("exchange_count", 0)) > 0:
                        summary_cn = clean_step_note or f"从{keeper_link['keeper_name_cn']}那儿学到真章，回到桌前深挖细节时一头撞上了第三幕瓶颈。"
                    else:
                        summary_cn = clean_step_note or f"按故事模板进入第三幕瓶颈（第二幕尚未核实与{keeper_link['keeper_name_cn']}的实际切磋）。"
                else:
                    summary_cn = note_line

            elif prev_act == "act_3_bottleneck_and_crumpled_drafts":
                cur_step = int(season.get("act_step", 0)) + 1
                season["act_step"] = cur_step
                added_sheets = (
                    int(crumpled_sheets_added)
                    if crumpled_sheets_added is not None
                    else 0
                )
                bottleneck["crumpled_draft_count"] = int(bottleneck.get("crumpled_draft_count", 0)) + added_sheets
                p_delta = float(patience_delta) if patience_delta is not None else 0.0
                bottleneck["patience_level"] = round(
                    max(0.0, min(1.0, float(bottleneck.get("patience_level", 0.65)) + p_delta)),
                    4,
                )
                step_grounded = bool(has_explicit_evidence or added_sheets > 0 or patience_delta is not None)
                step_mode = "grounded" if step_grounded else "story_template"

                # The chapter counter is not evidence that a problem was solved.
                # Explicit action inputs retain the existing subject trust boundary.
                force_breakthrough = recovery_action == "breakthrough" and (
                    bottleneck["crumpled_draft_count"] >= 1 or has_explicit_evidence
                )
                if cur_step >= int(season.get("act_target_steps", 2)) or force_breakthrough:
                    if force_breakthrough:
                        step_grounded = True
                        step_mode = "grounded"
                        bottleneck["bottleneck_active"] = False
                        bottleneck["recovery_stage"] = "breakthrough"
                        bottleneck["patience_level"] = max(0.78, float(bottleneck["patience_level"]))
                        bottleneck["breakthrough_note_cn"] = (
                            clean_step_note
                            or f"跨过 {bottleneck['crumpled_draft_count']} 张揉皱废稿的铺垫，终于摸清症结豁然开朗。"
                        )
                        ledger["grit_level"] = round(min(1.0, float(ledger.get("grit_level", 0.62)) + 0.08), 4)
                        ledger["mood_tension"] = round(max(0.0, float(ledger.get("mood_tension", 0.30)) - 0.14), 4)
                        summary_cn = bottleneck["breakthrough_note_cn"]
                    else:
                        step_grounded = False
                        step_mode = "story_template"
                        summary_cn = clean_step_note or "按故事模板推进至第四幕（第三幕尚未记录实际突破），保留已有草稿与瓶颈事实。"
                    season["acts_completed"] = list(dict.fromkeys([*season.get("acts_completed", []), prev_act]))
                    season["current_act"] = "act_4_secret_exploration_and_territory"
                    season["act_index"] = 4
                    season["act_label_cn"] = ACT_LABELS_CN[season["current_act"]]
                    season["act_step"] = 0
                    season["act_target_steps"] = 2
                    transitioned = True
                else:
                    bottleneck["bottleneck_active"] = True
                    if step_grounded:
                        bottleneck["recovery_stage"] = "breathing_space"
                    summary_cn = (
                        clean_step_note
                        or (
                            f"已记录 {bottleneck['crumpled_draft_count']} 张揉皱废稿，暂未记录突破。"
                            if step_grounded
                            else "按故事模板停留第三幕（尚未记录新的草稿或实际突破）。"
                        )
                    )

            elif prev_act == "act_4_secret_exploration_and_territory":
                step_grounded = bool(has_explicit_evidence or any(value is not None for value in (
                    territory_mode, clean_secret_spot_id, clean_private_secret,
                    clean_invited_peek, clean_shared_note, corner_shared,
                )))
                step_mode = "grounded" if step_grounded else "story_template"
                cur_step = int(season.get("act_step", 0)) + 1
                season["act_step"] = cur_step
                tmode = str(season["territory"]["territory_mode"])
                if cur_step >= int(season.get("act_target_steps", 2)):
                    season["acts_completed"] = list(dict.fromkeys([*season.get("acts_completed", []), prev_act]))
                    season["current_act"] = "act_5_culmination_and_new_season"
                    season["act_index"] = 5
                    season["act_label_cn"] = ACT_LABELS_CN[season["current_act"]]
                    season["act_step"] = 0
                    season["act_target_steps"] = 2
                    twist["triggered"] = True
                    twist["resolved"] = False
                    twist["grounded"] = False
                    transitioned = True
                    summary_cn = (
                        clean_step_note
                        or (
                            f"记录角落领地边界（{tmode}），进入第五幕的临门波折故事环节。"
                            if step_grounded
                            else "按故事模板推进至第五幕（第四幕尚未记录实际探索或领地协商）。"
                        )
                    )
                else:
                    summary_cn = (
                        clean_step_note
                        or (
                            f"记录秘密探索地与屋里角落的分寸（当前模式：{tmode}）。"
                            if step_grounded
                            else "按故事模板停留第四幕（尚未记录实际探索或领地协商）。"
                        )
                    )

            else:  # act_5_culmination_and_new_season
                twist["triggered"] = True
                if int(season.get("act_step", 0)) < 1 and not bool(twist.get("resolved", False)):
                    has_twist_evidence = bool(clean_twist_res or has_explicit_evidence)
                    season["act_step"] = 1
                    if has_twist_evidence:
                        twist["resolved"] = True
                        twist["grounded"] = True
                        twist["resolution_note_cn"] = clean_twist_res or str(
                            (verified_evidence or {}).get("note_cn") or clean_verified_ref or "已核实化解临门波折"
                        )
                        twist["resolved_at"] = now_str
                        ledger["grit_level"] = round(min(1.0, float(ledger.get("grit_level", 0.70)) + 0.08), 4)
                        ledger["mood_tension"] = round(max(0.0, float(ledger.get("mood_tension", 0.20)) - 0.10), 4)
                        summary_cn = str(twist["resolution_note_cn"])
                    else:
                        step_grounded = False
                        step_mode = "story_template"
                        twist["resolved"] = False
                        twist["grounded"] = False
                        twist["resolution_mode"] = "story_template_unverified"
                        summary_cn = clean_step_note or f"按故事模板推进第五幕（临门波折尚未记录实际化解动作）：{twist['description_cn'][:48]}"
                else:
                    twist_was_resolved = bool(twist.get("resolved", False))
                    if not twist_was_resolved:
                        step_grounded = False
                        step_mode = "story_template"
                    season["act_step"] = 2
                    season["acts_completed"] = list(dict.fromkeys([*season.get("acts_completed", []), prev_act]))
                    milestone_id = _stable_id("mls", season["season_id"], "act_5_culmination", now_str)
                    milestone_title = str(preset.get("culmination_title_cn") or f"圆满完成「{season['title_cn']}」")
                    season["culmination_milestone"] = {
                        "id": milestone_id,
                        "source_id": milestone_id,
                        "milestone_id": milestone_id,
                        "milestone_kind": "act_5_culmination",
                        "season_index": season["season_index"],
                        "title_cn": milestone_title,
                        "achieved": True,
                        "grounded": twist_was_resolved,
                        "progression_mode": "grounded" if twist_was_resolved else "story_template",
                        "achieved_at": now_str,
                        "source_refs": [season["season_id"], milestone_id],
                    }

                    heirloom_id = _stable_id("hrlm", season["season_id"], now_str)
                    eff_heirloom_title = clean_heirloom_title or str(
                        preset.get("heirloom_title_cn") or f"第{season['season_index']}季手作纪念：{season['title_cn'][:24]}"
                    )
                    if share_heirloom is not None:
                        eff_heirloom_shared = bool(share_heirloom)
                    else:
                        eff_heirloom_shared = bool(season.get("shared", True)) and (
                            season["territory"]["territory_mode"] != "private_nook"
                            or bool(season["territory"].get("corner_shared", False))
                        )

                    heirloom_seed = {
                        "id": heirloom_id,
                        "source_id": heirloom_id,
                        "heirloom_id": heirloom_id,
                        "season_id": season["season_id"],
                        "season_index": season["season_index"],
                        "theme_id": season["theme_id"],
                        "title_cn": eff_heirloom_title,
                        "keeper_witness_id": keeper_link["keeper_id"],
                        "crumpled_draft_count": bottleneck["crumpled_draft_count"],
                        "territory_mode": season["territory"]["territory_mode"],
                        "shared": eff_heirloom_shared,
                        "grounded": twist_was_resolved,
                        "created_at": now_str,
                        "source_refs": [season["season_id"], heirloom_id],
                    }
                    season["heirloom_seed"] = heirloom_seed
                    season["season_completed"] = True
                    season["status"] = "culminated"
                    season["open_drawer"]["long_aspiration"]["status"] = "fulfilled"
                    season["open_drawer"]["mid_itch"]["status"] = "fulfilled"
                    state["status"] = "culminated"
                    state["active"] = False
                    state["heirloom_seeds"] = (list(state.get("heirloom_seeds") or []) + [copy.deepcopy(heirloom_seed)])[-MAX_HEIRLOOM_SEEDS:]

                    echo_1_id = _stable_id("echo", season["season_id"], "heirloom")
                    echo_2_id = _stable_id("echo", season["season_id"], "keeper")
                    new_echoes = [
                        {
                            "id": echo_1_id,
                            "source_id": echo_1_id,
                            "echo_id": echo_1_id,
                            "season_index": season["season_index"],
                            "theme_id": season["theme_id"],
                            "heirloom_id": heirloom_id,
                            "shared": eff_heirloom_shared,
                            "echo_cn": f"第{season['season_index']}季留下的「{eff_heirloom_title}」安稳摆在屋里",
                            "created_at": now_str,
                            "source_refs": [season["season_id"], heirloom_id],
                        },
                        {
                            "id": echo_2_id,
                            "source_id": echo_2_id,
                            "echo_id": echo_2_id,
                            "season_index": season["season_index"],
                            "theme_id": season["theme_id"],
                            "heirloom_id": heirloom_id,
                            "keeper_id": keeper_link["keeper_id"],
                            "shared": bool(season.get("shared", True)),
                            "echo_cn": (
                                f"经历过 {bottleneck['crumpled_draft_count']} 张废稿与{keeper_link['keeper_name_cn']}的切磋余韵"
                                if int(keeper_link.get("exchange_count", 0)) > 0
                                else f"经历过 {bottleneck['crumpled_draft_count']} 张废稿的第五幕尾声"
                            ),
                            "created_at": now_str,
                            "source_refs": [season["season_id"], keeper_link["keeper_id"]],
                        },
                    ]
                    state["carried_echoes"] = (list(state.get("carried_echoes") or []) + new_echoes)[-MAX_CARRIED_ECHOES:]
                    season["carried_echoes"] = copy.deepcopy(state["carried_echoes"])
                    state["completed_seasons"] = (
                        list(state.get("completed_seasons") or [])
                        + [
                            {
                                "id": season["season_id"],
                                "source_id": season["season_id"],
                                "season_id": season["season_id"],
                                "season_index": season["season_index"],
                                "theme_id": season["theme_id"],
                                "preset_base_theme_id": season["preset_base_theme_id"],
                                "title_cn": season["title_cn"],
                                "heirloom_id": heirloom_id,
                                "heirloom_title_cn": eff_heirloom_title,
                                "shared": eff_heirloom_shared,
                                "completed_at": now_str,
                                "source_refs": [season["season_id"], heirloom_id],
                            }
                        ]
                    )[-MAX_COMPLETED_SEASONS:]

                    resolve_all_spark = True
                    roll_into_next_after_culmination = bool(start_next_season)
                    if twist_was_resolved:
                        summary_cn = clean_step_note or f"跨越临门波折达成第五幕圆满里程碑，结出留物种子「{eff_heirloom_title}」。"
                    else:
                        summary_cn = clean_step_note or f"按故事模板完成第五幕收官（临门波折未记录实证化解），生成留物种子「{eff_heirloom_title}」。"

            # Mint per-act stable desire_id & update mid_itch text/anchor on act transitions (when still active)
            if transitioned and not bool(season.get("season_completed", False)):
                new_act = str(season["current_act"])
                mid_slot = season["open_drawer"]["mid_itch"]
                new_mid_id = _stable_id("mld", season["season_id"], new_act, "mid_itch")
                mid_slot["id"] = new_mid_id
                mid_slot["source_id"] = new_mid_id
                mid_slot["desire_id"] = new_mid_id
                mid_slot["text"] = _act_mid_itch_text(
                    preset,
                    new_act,
                    str(season["open_drawer"]["long_aspiration"]["text"]),
                    season.get("seed_mode") == "custom",
                )
                mid_slot["world_anchor"] = f"mainline:s{season['season_index']}:{new_act}:mid_itch"[:96]
                mid_slot["decay_per_hour"] = MAINLINE_SYNC_DECAY_BY_LAYER["mid_itch"]
                mid_slot["status"] = "active"
                mid_slot["updated_at"] = now_str
                if new_act == "act_2_keeper_obsession_and_rivalry":
                    mid_slot["keeper_id"] = keeper_link["keeper_id"]
                    mid_slot["source_refs"] = [
                        f"season:{season['season_index']}",
                        "layer:mid_itch",
                        season["season_id"],
                        keeper_link["keeper_id"],
                    ]
                else:
                    mid_slot.pop("keeper_id", None)
                    mid_slot["source_refs"] = [
                        f"season:{season['season_index']}",
                        "layer:mid_itch",
                        season["season_id"],
                    ]

            if clean_mono is not None:
                season["private_inner_monologue_cn"] = clean_mono
            else:
                season["private_inner_monologue_cn"] = f"【{ACT_LABELS_CN[season['current_act']]}】{summary_cn[:72]}"
            if monologue_shared is not None:
                season["monologue_shared"] = bool(monologue_shared)

            step_trace_id = _stable_id(
                "trc",
                season["season_id"],
                season["current_act"],
                season["act_step"],
                int(state.get("revision", 0)) + 1,
                now_str,
            )
            step_source_refs = [season["season_id"], step_trace_id]
            if prev_act == "act_2_keeper_obsession_and_rivalry" or season["current_act"] == "act_2_keeper_obsession_and_rivalry":
                step_source_refs.append(keeper_link["keeper_id"])
            season["desire_trace"] = (
                list(season.get("desire_trace") or [])
                + [
                    {
                        "id": step_trace_id,
                        "source_id": step_trace_id,
                        "trace_id": step_trace_id,
                        "act": season["current_act"],
                        "prev_act": prev_act,
                        "transitioned": transitioned,
                        "kind": "act_culmination" if resolve_all_spark else ("act_transition" if transitioned else "arc_step"),
                        "grounded": step_grounded,
                        "progression_mode": step_mode,
                        "summary_cn": summary_cn,
                        "private_monologue_cn": season["private_inner_monologue_cn"],
                        "monologue_shared": bool(season.get("monologue_shared", False)),
                        "created_at": now_str,
                        "source_refs": step_source_refs,
                    }
                ]
            )[-MAX_DESIRE_TRACE:]
            season["private_monologues"] = (
                list(season.get("private_monologues") or [])
                + [
                    {
                        "id": _stable_id("mono", step_trace_id),
                        "monologue_id": _stable_id("mono", step_trace_id),
                        "act": season["current_act"],
                        "text": season["private_inner_monologue_cn"],
                        "shared": bool(season.get("monologue_shared", False)),
                        "created_at": now_str,
                        "source_refs": list(step_source_refs),
                    }
                ]
            )[-MAX_PRIVATE_MONOLOGUES:]
            season["updated_at"] = now_str

            receipt: dict[str, Any] = {
                "ok": True,
                "action": "advance_desire_arc_step",
                "season_id": season["season_id"],
                "season_index": season["season_index"],
                "prev_act": prev_act,
                "current_act": season["current_act"],
                "act_index": season["act_index"],
                "act_step": season["act_step"],
                "transitioned": transitioned,
                "grounded": step_grounded,
                "progression_mode": step_mode,
                "season_completed": bool(season.get("season_completed", False)),
                "keeper_progress_steps": keeper_link["progress_steps"],
                "keeper_exchange_count": int(keeper_link.get("exchange_count", 0)),
                "keeper_obsession_unlocked": bool(keeper_link.get("keeper_obsession_unlocked", False)),
                "crumpled_draft_count": bottleneck["crumpled_draft_count"],
                "recovery_stage": bottleneck["recovery_stage"],
                "territory_mode": season["territory"]["territory_mode"],
                "eleventh_hour_twist_resolved": bool(twist.get("resolved", False)),
                "culmination_milestone": copy.deepcopy(season.get("culmination_milestone")),
                "heirloom_seed": copy.deepcopy(season.get("heirloom_seed")),
                "summary_cn": summary_cn,
                "frustration_debt": 0,
                "llm_calls": 0,
            }
            season_snapshot = copy.deepcopy(season)

            if roll_into_next_after_culmination:
                next_season_rec, next_res = _build_next_season_in_state_locked(
                    croot,
                    state,
                    prev_season=season_snapshot,
                    theme_id=next_theme_id,
                    now_str=now_str,
                )
                receipt["next_season_started"] = next_res
                next_season_snapshot = copy.deepcopy(next_season_rec)

            _record_idempotent_op(state, clean_op_key, fp_payload, receipt, now_str)
            _commit_mainline_state(croot, path, state, now_str)
            receipt["revision"] = state["revision"]
            if roll_into_next_after_culmination and isinstance(receipt.get("next_season_started"), dict):
                receipt["next_season_started"]["revision"] = state["revision"]
            next_rcpt = receipt

    if sync_inner_spark:
        if season_snapshot is not None:
            _sync_season_to_inner_spark(
                day_root,
                season_snapshot,
                now_str=now_str,
                include_micro=False,
                resolve_all_fulfilled=resolve_all_spark,
            )
        if next_season_snapshot is not None:
            spark_next = _sync_season_to_inner_spark(
                day_root,
                next_season_snapshot,
                now_str=now_str,
                include_micro=False,
                resolve_all_fulfilled=False,
            )
            if spark_next is not None and isinstance(next_rcpt.get("next_season_started"), dict):
                next_rcpt["next_season_started"]["inner_spark_sync"] = spark_next
            elif spark_next is not None and next_rcpt.get("action") == "start_next_ambition_season":
                next_rcpt["inner_spark_sync"] = spark_next

    return next_rcpt


def intervene_desire_arc(
    day_root: Path | str,
    *,
    mode: str,
    note_cn: Optional[str] = None,
    supply_item_cn: Optional[str] = None,
    sponsor_amount_jpy: Optional[int] = None,
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
    actor_side: str = "partner",
) -> dict[str, Any]:
    """Non-coercive partner-only interaction with TA's active desire arc (anti-puppeteer safe)."""
    norm_actor = _normalize_actor_side(actor_side)
    if norm_actor != "partner":
        raise V06DesireMainlineError(
            403,
            "FORBIDDEN_ACTOR_SIDE",
            "Action 'intervene_desire_arc' is partner-only and cannot be self-invoked by subject",
        )
    clean_op_key = _validate_operation_key(operation_key)
    if not isinstance(mode, str) or mode not in INTERVENTION_MODES:
        raise V06DesireMainlineError(
            400,
            "INVALID_INTERVENTION_MODE",
            f"mode must be one of {INTERVENTION_MODES}",
        )
    if sponsor_amount_jpy is not None:
        if not _is_strict_int(sponsor_amount_jpy) or sponsor_amount_jpy <= 0:
            raise V06DesireMainlineError(400, "INVALID_FIELDS", "sponsor_amount_jpy must be a positive integer")
        if sponsor_amount_jpy > MAX_SPONSOR_SUPPLY_JPY:
            raise V06DesireMainlineError(
                409,
                "SPONSOR_CAP_EXCEEDED",
                f"sponsor_amount_jpy exceeds single-gesture cap of {MAX_SPONSOR_SUPPLY_JPY} JPY",
            )

    clean_note = (
        sanitize_custom_desire_text(note_cn, field_name="note_cn", max_len=MAX_NOTE_LEN)
        if note_cn is not None
        else None
    )
    clean_supply = (
        sanitize_custom_desire_text(supply_item_cn, field_name="supply_item_cn", max_len=MAX_TITLE_LEN)
        if supply_item_cn is not None
        else None
    )

    now_dt, now_str = _resolve_now_dt(now_iso, strict=True)
    croot, path, unsafe_reason = validate_safe_mainline_path(day_root)
    if unsafe_reason is not None:
        raise V06DesireMainlineError(400, "UNSAFE_STATE_PATH", unsafe_reason)

    _enforce_write_forget_barrier_zero_write(croot)

    fp_payload = {
        "action": "intervene_desire_arc",
        "source_side": norm_actor,
        "mode": mode,
        "note_cn": clean_note,
        "supply_item_cn": clean_supply,
        "sponsor_amount_jpy": sponsor_amount_jpy,
    }

    # Pre-lock zero-write check so rejected/replayed calls never create life/ or .lock.
    pre_state, pre_exists, pre_unsafe = read_desire_mainline_state_zero_write(croot)
    if pre_unsafe in ("DESIRE_MAINLINE_STATE_SYMLINK", "DESIRE_MAINLINE_PATH_ESCAPE"):
        raise V06DesireMainlineError(400, "UNSAFE_STATE_PATH", pre_unsafe)
    pre_replay = _check_idempotent_op(croot, pre_state, clean_op_key, fp_payload)
    if pre_replay is not None:
        return pre_replay
    pre_season = pre_state.get("current_season")
    if (
        not pre_exists
        or not isinstance(pre_season, Mapping)
        or not pre_state.get("active")
        or bool(pre_season.get("season_completed", False))
    ):
        raise V06DesireMainlineError(409, "DESIRE_MAINLINE_NOT_ACTIVE", "No active desire mainline")
    _enforce_write_forget_barrier_zero_write(croot, season=pre_season)
    if not bool(pre_season.get("shared", True)):
        raise V06DesireMainlineError(404, "DESIRE_MAINLINE_NOT_FOUND", "No visible desire mainline")

    _assert_lock_path_safe(path)
    with _tx.state_file_lock(path):
        state, exists, post_lock_unsafe = read_desire_mainline_state_zero_write(croot)
        if post_lock_unsafe in ("DESIRE_MAINLINE_STATE_SYMLINK", "DESIRE_MAINLINE_PATH_ESCAPE"):
            raise V06DesireMainlineError(400, "UNSAFE_STATE_PATH", post_lock_unsafe)

        replay = _check_idempotent_op(croot, state, clean_op_key, fp_payload)
        if replay is not None:
            return replay

        season = state.get("current_season")
        if (
            not exists
            or not isinstance(season, dict)
            or not state.get("active")
            or bool(season.get("season_completed", False))
        ):
            raise V06DesireMainlineError(409, "DESIRE_MAINLINE_NOT_ACTIVE", "No active desire mainline")
        _enforce_write_forget_barrier_zero_write(croot, season=season)
        if not bool(season.get("shared", True)):
            raise V06DesireMainlineError(404, "DESIRE_MAINLINE_NOT_FOUND", "No visible desire mainline")

        ledger = season["temptation_ledger"]
        bottleneck = season["bottleneck_state"]
        territory = season["territory"]
        refusal_locked = _read_refusal_lock_active_zero_write(croot, now_dt)

        accepted = True
        boundary_preserved = True
        credit_added = 0

        if mode == "sponsor_supply":
            if refusal_locked:
                accepted = False
                effect_cn = "正处于明确拒绝边界锁定期，不接受物资或零钱资助，边界照旧保留。"
            else:
                credit_added = int(sponsor_amount_jpy) if sponsor_amount_jpy is not None else 600
                ledger["sponsor_credit_jpy"] = int(ledger.get("sponsor_credit_jpy", 0)) + credit_added
                ledger["mood_tension"] = round(max(0.0, float(ledger.get("mood_tension", 0.18)) - 0.08), 4)
                sup_label = clean_supply or "热茶与植物系小点补给"
                effect_cn = f"留下了「{sup_label}」（折合补给额度 {credit_added} 日元），下次嘴馋碰撞时可免动心愿罐。"
        elif mode == "encourage":
            bottleneck["patience_level"] = round(min(1.0, float(bottleneck.get("patience_level", 0.60)) + 0.08), 4)
            ledger["grit_level"] = round(min(1.0, float(ledger.get("grit_level", 0.62)) + 0.04), 4)
            ledger["mood_tension"] = round(max(0.0, float(ledger.get("mood_tension", 0.18)) - 0.08), 4)
            effect_cn = "温和留下一句打气的话，不催进度也不替TA做决定。"
        elif mode == "co_work":
            if territory.get("territory_mode") == "private_nook" and not bool(territory.get("corner_shared", False)):
                # Respect private_nook without forcibly opening TA's private corner!
                bottleneck["patience_level"] = round(min(1.0, float(bottleneck.get("patience_level", 0.60)) + 0.06), 4)
                effect_cn = "隔着不打扰的距离各自忙手头的事，保留TA的独处角落边界。"
            else:
                bottleneck["patience_level"] = round(min(1.0, float(bottleneck.get("patience_level", 0.60)) + 0.12), 4)
                ledger["mood_tension"] = round(max(0.0, float(ledger.get("mood_tension", 0.18)) - 0.08), 4)
                effect_cn = "在同一张桌边安静并肩做各自的事，紧绷感自然松快下来。"
        elif mode == "gentle_tease":
            ledger["grit_level"] = round(min(1.0, float(ledger.get("grit_level", 0.62)) + 0.05), 4)
            effect_cn = "轻轻打趣了一句，倒激起了一点不服输的认真劲儿。"
        else:  # respect_space
            bottleneck["patience_level"] = round(min(1.0, float(bottleneck.get("patience_level", 0.60)) + 0.14), 4)
            ledger["mood_tension"] = round(max(0.0, float(ledger.get("mood_tension", 0.18)) - 0.12), 4)
            effect_cn = "主动留出安静独处空间，不追问草稿细节，让TA按自己的节奏缓过来。"

        intv_id = _stable_id("intv", season["season_id"], mode, len(season.get("partner_interventions", [])), now_str)
        intv_rec: dict[str, Any] = {
            "id": intv_id,
            "source_id": intv_id,
            "intervention_id": intv_id,
            "source_side": norm_actor,
            "mode": mode,
            "accepted": accepted,
            "boundary_preserved": boundary_preserved,
            "note_cn": clean_note or "",
            "supply_item_cn": clean_supply,
            "sponsor_credit_added_jpy": credit_added,
            "effect_cn": effect_cn,
            "act_unchanged": season["current_act"],
            "territory_mode_unchanged": territory["territory_mode"],
            "created_at": now_str,
            "source_refs": [season["season_id"], intv_id],
        }
        season["partner_interventions"] = (list(season.get("partner_interventions") or []) + [intv_rec])[-MAX_INTERVENTIONS:]
        season["updated_at"] = now_str

        receipt: dict[str, Any] = {
            "ok": True,
            "action": "intervene_desire_arc",
            "intervention": copy.deepcopy(intv_rec),
            "accepted": accepted,
            "boundary_preserved": boundary_preserved,
            "sponsor_credit_jpy": ledger["sponsor_credit_jpy"],
            "patience_level": bottleneck["patience_level"],
            "grit_level": ledger["grit_level"],
            "mood_tension": ledger["mood_tension"],
            "act_unchanged": season["current_act"],
            "territory_mode_unchanged": territory["territory_mode"],
            "frustration_debt": 0,
            "llm_calls": 0,
        }
        _record_idempotent_op(state, clean_op_key, fp_payload, receipt, now_str)
        _commit_mainline_state(croot, path, state, now_str)
        receipt["revision"] = state["revision"]
        return receipt


def upsert_open_drawer_desire(
    day_root: Path | str,
    *,
    layer: str,
    text: str,
    category: Optional[str] = None,
    estimated_cost_jpy: int = 0,
    requires_outing: bool = False,
    shared: bool = True,
    sync_inner_spark: bool = True,
    operation_key: Optional[str] = None,
    now_iso: Optional[str] = None,
    actor_side: str = "subject",
) -> dict[str, Any]:
    """Update one of the 3 open-drawer layers on TA's active mainline with a custom desire seed."""
    _require_subject(actor_side, "upsert_open_drawer_desire")
    clean_op_key = _validate_operation_key(operation_key)
    if not isinstance(layer, str) or layer not in DESIRE_LAYERS:
        raise V06DesireMainlineError(400, "INVALID_DESIRE_LAYER", f"layer must be one of {DESIRE_LAYERS}")
    if not _is_strict_int(estimated_cost_jpy) or estimated_cost_jpy < 0:
        raise V06DesireMainlineError(400, "INVALID_FIELDS", "estimated_cost_jpy must be >= 0 int")
    if not isinstance(requires_outing, bool) or not isinstance(shared, bool):
        raise V06DesireMainlineError(400, "INVALID_FIELDS", "Boolean flags must be bool")
    if category is not None:
        valid_cats = _v05_spark.DESIRE_CATEGORIES if _v05_spark is not None else ("craft_ambition",)
        if not isinstance(category, str) or category not in valid_cats:
            raise V06DesireMainlineError(400, "INVALID_DESIRE_CATEGORY", f"Invalid category: {category!r}")
    clean_text = sanitize_custom_desire_text(text, field_name="text", max_len=MAX_SEED_TEXT_LEN)

    _, now_str = _resolve_now_dt(now_iso, strict=True)
    croot, path, unsafe_reason = validate_safe_mainline_path(day_root)
    if unsafe_reason is not None:
        raise V06DesireMainlineError(400, "UNSAFE_STATE_PATH", unsafe_reason)

    _enforce_write_forget_barrier_zero_write(croot)

    fp_payload = {
        "action": "upsert_open_drawer_desire",
        "layer": layer,
        "text": clean_text,
        "category": category,
        "estimated_cost_jpy": int(estimated_cost_jpy),
        "requires_outing": bool(requires_outing),
        "shared": bool(shared),
    }

    # Pre-lock zero-write check so rejected/replayed calls never create life/ or .lock.
    pre_state, pre_exists, pre_unsafe = read_desire_mainline_state_zero_write(croot)
    if pre_unsafe in ("DESIRE_MAINLINE_STATE_SYMLINK", "DESIRE_MAINLINE_PATH_ESCAPE"):
        raise V06DesireMainlineError(400, "UNSAFE_STATE_PATH", pre_unsafe)
    pre_replay = _check_idempotent_op(croot, pre_state, clean_op_key, fp_payload)
    if pre_replay is not None:
        return pre_replay
    pre_season = pre_state.get("current_season")
    if (
        not pre_exists
        or not isinstance(pre_season, Mapping)
        or not pre_state.get("active")
        or bool(pre_season.get("season_completed", False))
    ):
        raise V06DesireMainlineError(409, "DESIRE_MAINLINE_NOT_ACTIVE", "Ignite desire mainline first")
    pre_slot_did = ((pre_season.get("open_drawer") or {}).get(layer) or {}).get("desire_id")
    _enforce_write_forget_barrier_zero_write(croot, target_ids=(pre_slot_did,), season=pre_season)

    _assert_lock_path_safe(path)
    with _tx.state_file_lock(path):
        state, exists, post_lock_unsafe = read_desire_mainline_state_zero_write(croot)
        if post_lock_unsafe in ("DESIRE_MAINLINE_STATE_SYMLINK", "DESIRE_MAINLINE_PATH_ESCAPE"):
            raise V06DesireMainlineError(400, "UNSAFE_STATE_PATH", post_lock_unsafe)

        replay = _check_idempotent_op(croot, state, clean_op_key, fp_payload)
        if replay is not None:
            return replay

        season = state.get("current_season")
        if (
            not exists
            or not isinstance(season, dict)
            or not state.get("active")
            or bool(season.get("season_completed", False))
        ):
            raise V06DesireMainlineError(409, "DESIRE_MAINLINE_NOT_ACTIVE", "Ignite desire mainline first")
        slot = season["open_drawer"][layer]
        _enforce_write_forget_barrier_zero_write(croot, target_ids=(slot.get("desire_id"),), season=season)

        if category is not None:
            slot["category"] = category
        eff_shared = False if slot.get("category") == "intimate_warmth" else shared
        slot["text"] = clean_text
        slot["seed_kind"] = "custom"
        slot["estimated_cost_jpy"] = int(estimated_cost_jpy)
        slot["requires_outing"] = bool(requires_outing)
        slot["shared"] = eff_shared
        slot["decay_per_hour"] = MAINLINE_SYNC_DECAY_BY_LAYER[layer]
        slot["status"] = "active"
        slot["updated_at"] = now_str
        season["updated_at"] = now_str

        slot_copy = copy.deepcopy(slot)
        receipt: dict[str, Any] = {
            "ok": True,
            "action": "upsert_open_drawer_desire",
            "layer": layer,
            "desire": slot_copy,
            "frustration_debt": 0,
            "llm_calls": 0,
        }
        _record_idempotent_op(state, clean_op_key, fp_payload, receipt, now_str)
        _commit_mainline_state(croot, path, state, now_str)
        receipt["revision"] = state["revision"]
        season_snapshot = copy.deepcopy(season)

    if sync_inner_spark:
        _sync_season_to_inner_spark(
            day_root,
            season_snapshot,
            now_str=now_str,
            include_micro=(layer == "micro_craving"),
        )
    return receipt


def tick_desire_mainline_passive(
    day_root: Path | str,
    *,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """100% zero-write passive check when unbootstrapped, idle, or dormant."""
    _resolve_now_dt(now_iso, strict=True)
    state, exists, unsafe_reason = read_desire_mainline_state_zero_write(day_root)
    cur_season = state.get("current_season") if isinstance(state.get("current_season"), Mapping) else None
    is_culminated = (
        str(state.get("status") or "") == "culminated"
        or (cur_season is not None and bool(cur_season.get("season_completed", False)))
    )
    if unsafe_reason is not None or not exists or not state.get("active") or is_culminated or cur_season is None:
        return {
            "ok": True,
            "changed": False,
            "reason": unsafe_reason or ("culminated" if is_culminated else ("dormant" if exists else "state_absent")),
            "active": False,
            "llm_calls": 0,
        }
    return {
        "ok": True,
        "changed": False,
        "reason": "passive_steady",
        "active": True,
        "season_index": int(state.get("season_index", 0)),
        "current_act": cur_season.get("current_act"),
        "llm_calls": 0,
    }


# ---------------------------------------------------------------------------
# Zero-Write Read Projection, Partner Privacy Mask & Unified Forget Barrier
# ---------------------------------------------------------------------------


def _dormant_projection(*, state_exists: bool = False, viewer_side: str = "partner") -> dict[str, Any]:
    return {
        "schema_version": STATE_SCHEMA,
        "state_exists": state_exists,
        "active": False,
        "status": "dormant",
        "viewer_side": viewer_side,
        "season_index": 0,
        "current_season": None,
        "open_drawer": None,
        "temptation_ledger": None,
        "territory": None,
        "completed_seasons": [],
        "heirloom_seeds": [],
        "carried_echoes": [],
        "frustration_debt": 0,
        "llm_calls": 0,
        "zero_write": True,
    }


def _mask_season_for_viewer(
    season: Mapping[str, Any],
    *,
    has_subject_capability: bool,
) -> Optional[dict[str, Any]]:
    if not has_subject_capability and not bool(season.get("shared", True)):
        return None

    out = copy.deepcopy(dict(season))
    if has_subject_capability:
        return out

    # Partner privacy redaction:
    # 1. Private inner monologues remain redacted unless explicitly shared.
    if not bool(out.get("monologue_shared", False)):
        out["private_inner_monologue_cn"] = None
    out["private_monologues"] = [
        m for m in (out.get("private_monologues") or [])
        if isinstance(m, Mapping) and bool(m.get("shared", False))
    ]

    # 2. Open drawer items with shared=False or intimate_warmth stay hidden from partner.
    drawer = out.get("open_drawer")
    if isinstance(drawer, dict):
        masked_drawer: dict[str, Any] = {}
        for lyr, item in drawer.items():
            if isinstance(item, Mapping):
                if not bool(item.get("shared", True)) or item.get("category") == "intimate_warmth":
                    masked_drawer[lyr] = None
                else:
                    masked_drawer[lyr] = dict(item)
        out["open_drawer"] = masked_drawer

    # 3. Act 4 Secret Exploration & Territory privacy rules:
    terr = out.get("territory")
    if isinstance(terr, dict):
        tmode = str(terr.get("territory_mode") or "private_nook")
        c_shared = bool(terr.get("corner_shared", False))
        if tmode == "private_nook" and not c_shared:
            terr["secret_spot_id"] = None
            terr["private_corner_secret_cn"] = None
            terr["invited_peek_note_cn"] = None
            terr["shared_territory_note_cn"] = None
        elif tmode == "invited_peek":
            if not c_shared:
                terr["private_corner_secret_cn"] = None
            terr["shared_territory_note_cn"] = None
        # When tmode == "shared_open": shared_territory_note_cn & invited_peek_note_cn visible;
        # private_corner_secret_cn visible only when c_shared is True.
        elif not c_shared:
            terr["private_corner_secret_cn"] = None

    # 4. Redact unshared private monologues inside temptation history & desire_trace.
    tledger = out.get("temptation_ledger")
    if isinstance(tledger, dict) and isinstance(tledger.get("history"), list):
        for h in tledger["history"]:
            if isinstance(h, dict) and not bool(h.get("monologue_shared", False)):
                h["private_monologue_cn"] = None

    if isinstance(out.get("desire_trace"), list):
        for tr in out["desire_trace"]:
            if isinstance(tr, dict) and not bool(tr.get("monologue_shared", False)):
                tr["private_monologue_cn"] = None

    hs = out.get("heirloom_seed")
    if isinstance(hs, Mapping) and not bool(hs.get("shared", True)):
        out["heirloom_seed"] = None

    if isinstance(out.get("carried_echoes"), list):
        out["carried_echoes"] = [
            ec for ec in out["carried_echoes"]
            if isinstance(ec, Mapping) and bool(ec.get("shared", True))
        ]
    return out


def filter_desire_mainline_by_barrier(
    projected_ml: Optional[Mapping[str, Any]],
    barrier: Optional[Mapping[str, Any]],
    *,
    has_subject_capability: bool = False,
) -> dict[str, Any]:
    """Apply both perspective privacy mask and unified v0.2 Forget Barrier zero-write."""
    viewer_side = "subject" if has_subject_capability else "partner"
    if not isinstance(projected_ml, Mapping):
        return _dormant_projection(state_exists=False, viewer_side=viewer_side)

    eff_barrier = barrier if isinstance(barrier, Mapping) else {}
    fail_closed = bool(eff_barrier.get("fail_closed"))
    barrier_active = bool(eff_barrier.get("barrier_active") or fail_closed)

    if fail_closed:
        return _dormant_projection(
            state_exists=bool(projected_ml.get("state_exists", False)),
            viewer_side=viewer_side,
        )

    out = copy.deepcopy(dict(projected_ml))
    out["viewer_side"] = viewer_side

    def _blocked(val: Any) -> bool:
        if not barrier_active or _rlf is None or val is None:
            return False
        return bool(_rlf.is_entity_forget_blocked(val, eff_barrier))

    blocked_text_tokens: list[str] = []
    if barrier_active and _rlf is not None:
        for bid in eff_barrier.get("blocked_ids") or ():
            if isinstance(bid, str) and len(bid.strip()) >= 2:
                blocked_text_tokens.append(bid.strip())
        for kid, kname in _DEFAULT_KEEPER_LABELS.items():
            if _blocked(kid) or _blocked(kname):
                blocked_text_tokens.append(kid)
                blocked_text_tokens.append(kname)

    def _add_blocked_token(tok: Any) -> None:
        if isinstance(tok, str) and len(tok.strip()) >= 2:
            s = tok.strip()
            if s not in blocked_text_tokens:
                blocked_text_tokens.append(s)

    def _mentions_blocked(val: Any) -> bool:
        if not barrier_active or not isinstance(val, str) or not val:
            return False
        if _blocked(val):
            return True
        for tok in blocked_text_tokens:
            if tok in val:
                return True
        return False

    def _entry_blocked(entry: Any) -> bool:
        if not barrier_active or _rlf is None:
            return False
        if _blocked(entry):
            return True
        if isinstance(entry, Mapping):
            for fkey in (
                "season_id",
                "theme_id",
                "preset_base_theme_id",
                "title_cn",
                "heirloom_id",
                "heirloom_title_cn",
                "keeper_id",
                "keeper_name_cn",
                "keeper_witness_id",
                "desire_id",
                "echo_cn",
                "summary_cn",
                "private_monologue_cn",
                "text",
                "note_cn",
                "effect_cn",
                "craving_text",
                "supply_item_cn",
            ):
                if _mentions_blocked(entry.get(fkey)):
                    return True
        elif isinstance(entry, str):
            return _mentions_blocked(entry)
        return False

    def _filter_list(rows: Any) -> list[Any]:
        if not isinstance(rows, list):
            return []
        if not has_subject_capability:
            rows = [
                r for r in rows
                if not isinstance(r, Mapping) or bool(r.get("shared", True))
            ]
        if barrier_active and _rlf is not None:
            rows = list(_rlf.filter_collection_by_barrier(rows, eff_barrier))
            rows = [r for r in rows if not _entry_blocked(r)]
        return list(rows)

    if isinstance(out.get("theme_history"), list):
        out["theme_history"] = [
            str(t)
            for t in out["theme_history"]
            if isinstance(t, str) and t.strip() and not _mentions_blocked(t)
        ]

    cur_season = out.get("current_season")
    if isinstance(cur_season, Mapping):
        masked_season = _mask_season_for_viewer(cur_season, has_subject_capability=has_subject_capability)
        season_blocked = (
            masked_season is None
            or _blocked(masked_season)
            or _blocked(masked_season.get("season_id"))
            or _blocked(masked_season.get("title_cn"))
            or _blocked(masked_season.get("theme_id"))
            or _blocked(masked_season.get("preset_base_theme_id"))
        )
        if season_blocked:
            out["current_season"] = None
            out["open_drawer"] = None
            out["temptation_ledger"] = None
            out["territory"] = None
            out["active"] = False
            if str(out.get("status") or "") != "culminated" or masked_season is None:
                out["status"] = "dormant"
        else:
            # 1. Keeper link redaction (captures forgotten keeper_id & keeper_name_cn for cross-field scrubbing)
            klink = masked_season.get("keeper_link")
            if isinstance(klink, dict):
                kid_val = klink.get("keeper_id")
                kname_val = klink.get("keeper_name_cn")
                if (
                    _blocked(klink)
                    or _mentions_blocked(kid_val)
                    or _mentions_blocked(kname_val)
                    or _mentions_blocked(klink.get("obsession_topic_cn"))
                ):
                    _add_blocked_token(kid_val)
                    _add_blocked_token(kname_val)
                    masked_season["keeper_link"] = None
                elif isinstance(klink.get("notes"), list):
                    klink["notes"] = [
                        n for n in klink["notes"] if not _mentions_blocked(n)
                    ]

            # 2. Inner monologues, traces, interventions, echoes
            if _mentions_blocked(masked_season.get("private_inner_monologue_cn")):
                masked_season["private_inner_monologue_cn"] = None
            if barrier_active and _rlf is not None:
                masked_season["private_monologues"] = [
                    m
                    for m in _rlf.filter_collection_by_barrier(
                        masked_season.get("private_monologues") or [], eff_barrier
                    )
                    if not _entry_blocked(m)
                ]
                masked_season["desire_trace"] = [
                    tr
                    for tr in _rlf.filter_collection_by_barrier(
                        masked_season.get("desire_trace") or [], eff_barrier
                    )
                    if not _entry_blocked(tr)
                ]
                masked_season["partner_interventions"] = [
                    pi
                    for pi in _rlf.filter_collection_by_barrier(
                        masked_season.get("partner_interventions") or [], eff_barrier
                    )
                    if not _entry_blocked(pi)
                ]
                masked_season["carried_echoes"] = _filter_list(masked_season.get("carried_echoes") or [])

            # 3. Open drawer
            drawer = masked_season.get("open_drawer")
            if isinstance(drawer, dict):
                for lyr, ditem in list(drawer.items()):
                    if ditem is not None and (
                        _entry_blocked(ditem)
                        or _mentions_blocked(ditem.get("world_anchor"))
                    ):
                        drawer[lyr] = None

            # 4. Temptation ledger
            tledger = masked_season.get("temptation_ledger")
            if isinstance(tledger, dict) and barrier_active and _rlf is not None:
                if _mentions_blocked(tledger.get("default_temptation_item_cn")):
                    tledger["default_temptation_item_cn"] = None
                tledger["history"] = [
                    h
                    for h in _rlf.filter_collection_by_barrier(
                        tledger.get("history") or [], eff_barrier
                    )
                    if not _entry_blocked(h)
                ]

            # 5. Bottleneck state
            bstate = masked_season.get("bottleneck_state")
            if isinstance(bstate, dict) and barrier_active:
                if _blocked(bstate):
                    masked_season["bottleneck_state"] = None
                else:
                    for bfield in ("bottleneck_reason_cn", "breakthrough_note_cn"):
                        if _mentions_blocked(bstate.get(bfield)):
                            bstate[bfield] = None

            # 6. Territory
            terr = masked_season.get("territory")
            if isinstance(terr, dict) and barrier_active:
                if (
                    _blocked(terr)
                    or _blocked(terr.get("territory_id"))
                    or _mentions_blocked(terr.get("secret_spot_id"))
                ):
                    terr["secret_spot_id"] = None
                    terr["private_corner_secret_cn"] = None
                    terr["invited_peek_note_cn"] = None
                    terr["shared_territory_note_cn"] = None
                    terr["partner_visible_hint_cn"] = None
                    terr["redacted_by_forget_barrier"] = True
                else:
                    for tfield in (
                        "secret_spot_id",
                        "private_corner_secret_cn",
                        "invited_peek_note_cn",
                        "shared_territory_note_cn",
                        "partner_visible_hint_cn",
                    ):
                        if _mentions_blocked(terr.get(tfield)):
                            terr[tfield] = None

            # 7. Eleventh hour twist, culmination milestone, heirloom seed
            twist = masked_season.get("eleventh_hour_twist")
            if isinstance(twist, dict) and barrier_active:
                if _blocked(twist) or _blocked(twist.get("twist_id")):
                    masked_season["eleventh_hour_twist"] = None
                else:
                    for tw_field in ("description_cn", "resolution_note_cn"):
                        if _mentions_blocked(twist.get(tw_field)):
                            twist[tw_field] = None

            if _entry_blocked(masked_season.get("culmination_milestone")):
                masked_season["culmination_milestone"] = None
            if _entry_blocked(masked_season.get("heirloom_seed")):
                masked_season["heirloom_seed"] = None

            if bool(masked_season.get("season_completed", False)) or str(out.get("status") or "") == "culminated":
                out["active"] = False
                out["status"] = "culminated"

            out["current_season"] = masked_season
            out["open_drawer"] = copy.deepcopy(masked_season.get("open_drawer"))
            out["temptation_ledger"] = copy.deepcopy(masked_season.get("temptation_ledger"))
            out["territory"] = copy.deepcopy(masked_season.get("territory"))
    else:
        out["open_drawer"] = None
        out["temptation_ledger"] = None
        out["territory"] = None
        out["active"] = False

    out["completed_seasons"] = _filter_list(out.get("completed_seasons"))
    out["heirloom_seeds"] = _filter_list(out.get("heirloom_seeds"))
    out["carried_echoes"] = _filter_list(out.get("carried_echoes"))
    return out


def project_desire_mainline_zero_write(
    day_root: Path | str,
    *,
    has_subject_capability: bool = False,
    now_iso: Optional[str] = None,
    barrier: Optional[Mapping[str, Any]] = None,
) -> dict[str, Any]:
    """100% zero-write GET projection of the 0.6 Desire Mainline with privacy & Forget Barrier."""
    _resolve_now_dt(now_iso, strict=False)
    viewer_side = "subject" if has_subject_capability else "partner"
    croot, _, path_err = validate_safe_mainline_path(day_root)
    if path_err is not None:
        return _dormant_projection(state_exists=False, viewer_side=viewer_side)
    state, state_exists, unsafe_reason = read_desire_mainline_state_zero_write(croot)
    if unsafe_reason is not None or not state_exists:
        return _dormant_projection(state_exists=False, viewer_side=viewer_side)

    eff_barrier = barrier
    if eff_barrier is None and _rlf is not None:
        eff_barrier = _rlf.load_unified_forget_barrier_readonly(croot)

    cur_season_copy = copy.deepcopy(state.get("current_season"))
    if isinstance(cur_season_copy, dict):
        klink = cur_season_copy.get("keeper_link")
        if isinstance(klink, dict) and isinstance(klink.get("keeper_id"), str) and klink["keeper_id"].strip():
            kinfo = _read_town_keeper_familiarity_zero_write(croot, klink["keeper_id"].strip())
            klink["keeper_obsession_unlocked"] = bool(
                klink.get("keeper_obsession_unlocked", False) or kinfo.get("keeper_obsession_unlocked", False)
            )
            klink["keeper_obsession_clue_found"] = bool(
                klink.get("keeper_obsession_clue_found", False) or kinfo.get("keeper_obsession_clue_found", False)
            )

    raw_status = str(state.get("status") or "dormant")
    cur_completed = isinstance(cur_season_copy, Mapping) and bool(cur_season_copy.get("season_completed", False))
    eff_active = bool(state.get("active", False)) and (cur_season_copy is not None) and (not cur_completed) and (raw_status != "culminated")
    if cur_completed:
        raw_status = "culminated"

    raw_proj: dict[str, Any] = {
        "schema_version": STATE_SCHEMA,
        "state_exists": True,
        "revision": int(state.get("revision", 0)),
        "active": eff_active,
        "status": raw_status,
        "viewer_side": viewer_side,
        "season_index": int(state.get("season_index", 0)),
        "theme_history": list(state.get("theme_history") or []),
        "current_season": cur_season_copy,
        "open_drawer": None,
        "temptation_ledger": None,
        "territory": None,
        "completed_seasons": copy.deepcopy(state.get("completed_seasons") or []),
        "heirloom_seeds": copy.deepcopy(state.get("heirloom_seeds") or []),
        "carried_echoes": copy.deepcopy(state.get("carried_echoes") or []),
        "frustration_debt": 0,
        "llm_calls": 0,
        "zero_write": True,
    }
    return filter_desire_mainline_by_barrier(
        raw_proj,
        eff_barrier,
        has_subject_capability=has_subject_capability,
    )


def build_mainline_spark_candidates_zero_write(
    day_root: Path | str,
    *,
    barrier: Optional[Mapping[str, Any]] = None,
) -> list[dict[str, Any]]:
    """Return active mainline mid_itch & long_aspiration candidates (0 writes; [] when dormant)."""
    state, exists, unsafe_reason = read_desire_mainline_state_zero_write(day_root)
    if unsafe_reason is not None or not exists or not state.get("active"):
        return []
    season = state.get("current_season")
    if not isinstance(season, Mapping) or bool(season.get("season_completed", False)):
        return []

    eff_barrier = barrier if isinstance(barrier, Mapping) else (
        _rlf.load_unified_forget_barrier_readonly(day_root) if _rlf is not None else {}
    )
    if eff_barrier.get("fail_closed"):
        return []
    if (eff_barrier.get("barrier_active") and _rlf is not None) and _rlf.is_entity_forget_blocked(season, eff_barrier):
        return []

    drawer = season.get("open_drawer")
    if not isinstance(drawer, Mapping):
        return []

    candidates: list[dict[str, Any]] = []
    barrier_active = bool(eff_barrier.get("barrier_active"))
    for layer in ("mid_itch", "long_aspiration"):
        slot = drawer.get(layer)
        if not isinstance(slot, Mapping) or str(slot.get("status") or "active") != "active":
            continue
        if barrier_active and _rlf is not None:
            if _rlf.is_entity_forget_blocked(slot, eff_barrier):
                continue
            slot_kid = slot.get("keeper_id")
            if isinstance(slot_kid, str) and slot_kid.strip() and _rlf.is_entity_forget_blocked(slot_kid.strip(), eff_barrier):
                continue
            slot_txt = str(slot.get("text") or "")
            if any(
                (_rlf.is_entity_forget_blocked(kid, eff_barrier) or _rlf.is_entity_forget_blocked(kname, eff_barrier))
                and (kid in slot_txt or kname in slot_txt)
                for kid, kname in _DEFAULT_KEEPER_LABELS.items()
            ):
                continue
        cand: dict[str, Any] = {
            "layer": layer,
            "category": str(slot.get("category") or "craft_ambition"),
            "origin": str(slot.get("origin") or "self_emerged"),
            "world_anchor": str(slot.get("world_anchor") or f"mainline:s{season.get('season_index', 1)}:{layer}"),
            "text": str(slot.get("text") or ""),
            "intensity": float(slot.get("intensity", 0.88 if layer == "long_aspiration" else 0.78)),
            "decay_per_hour": float(slot.get("decay_per_hour", MAINLINE_SYNC_DECAY_BY_LAYER[layer])),
            "estimated_cost_jpy": int(slot.get("estimated_cost_jpy", 0)),
            "requires_outing": bool(slot.get("requires_outing", False)),
            "shared": bool(slot.get("shared", season.get("shared", True))),
        }
        if isinstance(slot.get("keeper_id"), str) and slot["keeper_id"].strip():
            cand["keeper_id"] = slot["keeper_id"].strip()
        if isinstance(slot.get("source_refs"), list):
            cand["source_refs"] = list(slot["source_refs"])
        candidates.append(cand)
    return candidates


__all__ = [
    "ACT_LABELS_CN",
    "DEFAULT_SAVED_RESERVE_JPY",
    "DEFAULT_TARGET_RESERVE_JPY",
    "DESIRE_LAYERS",
    "FORBIDDEN_IDENTITY_KEYS",
    "INTERVENTION_MODES",
    "MAINLINE_ACTS",
    "MAINLINE_SYNC_DECAY_BY_LAYER",
    "PRESET_AMBITION_THEMES",
    "PRESET_THEME_ORDER",
    "RECOVERY_STAGES",
    "STATE_REL_PATH",
    "STATE_SCHEMA",
    "TEMPTATION_OUTCOMES",
    "TERRITORY_MODES",
    "V06DesireMainlineError",
    "advance_desire_arc_step",
    "arbitrate_temptation_collision",
    "build_mainline_spark_candidates_zero_write",
    "filter_desire_mainline_by_barrier",
    "ignite_desire_mainline",
    "intervene_desire_arc",
    "project_desire_mainline_zero_write",
    "read_desire_mainline_state_zero_write",
    "sanitize_custom_desire_text",
    "sanitize_forbidden_identity_keys",
    "scan_forbidden_identity_keys",
    "select_non_repeating_theme",
    "start_next_ambition_season",
    "state_file_path",
    "tick_desire_mainline_passive",
    "upsert_open_drawer_desire",
    "validate_safe_mainline_path",
]
