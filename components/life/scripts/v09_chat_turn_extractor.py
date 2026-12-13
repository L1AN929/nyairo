#!/usr/bin/env python3
"""v0.9 post-turn conversational signal extractor (zero-LLM, deterministic, idempotent).

After a chat turn settles, this module reads the completed user + assistant text and
extracts only conservative, high-confidence first-person signals:

* ``preference`` / ``dislike`` - an explicit "I like / I do not like X" statement;
* ``commitment`` - an explicit promise or agreed plan ("I promised / we agreed / tomorrow I will");
* ``personal_fact`` - an explicit stable self-fact ("I am / I live in / I have");
* ``tone_cue`` - an explicit present-tense emotional tone word.

Nothing is inferred.  Hypotheticals, questions, negation of a fact and anything not
plainly first-person are dropped rather than guessed.  Extraction makes no model call
(``llm_calls == 0``) and the same ``(turn_id, message_id, content_hash)`` input is a
single idempotent operation: a repeated call writes nothing and reports ``duplicate``.

Hard boundary: the unified Forget / V-C anti-resurrection barrier is consulted before
any record is written.  A fail-closed barrier, a blocked turn/message/topic id, a
persisted blocked term, or a forget intent in the same turn means the candidate is
never written.  Existing extracted records that later become blocked are removed from
the projection on the next run, so a forgotten topic is not resurrected.
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
import unicodedata
from pathlib import Path
from typing import Any, Mapping, Optional

try:
    from components.life.scripts import state_tx_guard as _tx
except ImportError:  # pragma: no cover - direct script execution
    _LIFE_SCRIPTS_DIR = str(Path(__file__).resolve().parent)
    if _LIFE_SCRIPTS_DIR not in sys.path:
        sys.path.insert(0, _LIFE_SCRIPTS_DIR)
    import state_tx_guard as _tx  # type: ignore[no-redef]

SCHEMA_VERSION = "nyairo.v09_chat_turn_extractor.v1"
STATE_REL_PATH = ("memory", "v09_chat_turn_extractor_state.json")

MAX_RECORDS = 2000
MAX_RECORDS_PER_TURN = 8
MAX_TEXT = 240
MAX_TOPIC = 48
MAX_PROCESSED = 4000

VALID_KINDS = frozenset({"preference", "dislike", "commitment", "personal_fact", "tone_cue"})

_KIND_SALIENCE = {
    "tone_cue": 0.6,
    "commitment": 0.55,
    "preference": 0.5,
    "dislike": 0.5,
    "personal_fact": 0.45,
}

_CLAUSE_RE = re.compile(r"[^。！？!?；;\n]+[。！？!?；;\n]*")
_OBJ = r"(?P<obj>[^，,。！？!?；;\n]{1,40})"

_DISLIKE_RE = re.compile(
    r"(?:我|俺)(?:很|最|特别|超|挺|有一点|有点)?"
    r"(?:不喜欢|(?<!不)(?:讨厌|受不了|不爱|害怕))" + _OBJ
)
_PREFERENCE_RE = re.compile(
    r"(?:我|俺)(?:很|最|特别|超|挺|有一点|有点)?"
    r"(?<!不)(?:喜欢|爱|偏好|偏爱|中意)" + _OBJ
)
_COMMITMENT_RE = re.compile(
    r"(?:我|我们)(?:答应|保证|说好|约好|承诺)" + _OBJ
)
_PLAN_RE = re.compile(
    r"(?:我)(?:明天|后天|今晚|明天晚上|周末|下周|一会儿|晚点)"
    r"(?:会|要|去|来看|来做)" + _OBJ
)
_FACT_RE = re.compile(
    r"(?:我|俺)(?:是|住在|来自|养了|有一只|有一个|今年|的生日是)" + _OBJ
)
_TONE_RE = re.compile(
    r"我(?:有点|今天|现在|真的|很|特别|有些|这么|那么)*"
    r"(?P<tone>(?<!不)(?:开心|高兴|难过|伤心|累|疲惫|焦虑|紧张|兴奋|生气|害怕|孤单|委屈|放松|安心))(?!不起来|不了)"
)

#: Explicit first-person daily-living objects. A habit/plan record is only emitted when the
#: captured object itself names a real daily-living fact, so ordinary chat never leaks in.
_DAILY_LIVING_KEYWORDS: tuple[str, ...] = (
    "早睡", "早起", "睡觉", "起床", "作息", "熬夜", "午休", "补觉",
    "早饭", "午饭", "晚饭", "吃饭", "做饭", "上课", "自习", "图书馆",
    "社团", "洗澡", "出门", "带伞",
    "上班", "下班", "加班", "值班", "夜班", "排班", "开会", "工作",
    "赶稿", "兼职", "健身", "散步", "看展", "买菜", "休息",
)
#: "I usually / every day / I am used to ..." -- an explicit self-reported routine.
_ROUTINE_HABIT_RE = re.compile(
    r"(?:我|俺)(?:每天|平时|平常|一般|通常|习惯|已经习惯)"
    r"(?P<obj>[^，,。！？!?；;\n]{1,40})"
)
#: "Tomorrow / from now on I will (plan to / decide to) ..." -- an explicit routine plan.
_ROUTINE_PLAN_RE = re.compile(
    r"(?:我|我们)(?:明天|后天|今晚|周末|下周|以后|今后|从明天起)"
    r"(?:会|要|打算|决定|准备|开始)"
    r"(?P<obj>[^，,。！？!?；;\n]{1,40})"
)
_ROUTINE_NEGATION_RE = re.compile(r"不|没|别|勿")

_HYPOTHETICAL_RE = re.compile(r"如果|假如|要是|万一")
_QUESTION_RE = re.compile(r"[?？]|吗|呢[。！!]?$")

_FORGET_CAPTURE_RE = re.compile(
    r"(?:请|麻烦)?(?:忘掉|忘记|别再记得|不要记得|别记得|删除关于|删掉关于|清除关于|"
    r"forget about|forget)"
    r"(?P<term>[^，,。！？!?；;\n]{0,40})",
    re.IGNORECASE,
)
_FORGET_KEYWORD_RE = re.compile(
    r"忘掉|忘记|别再记得|不要记得|别记得|删除关于|删掉关于|清除关于|forget about|forget",
    re.IGNORECASE,
)
_FORGET_TERM_SUFFIXES = (
    "的所有记忆",
    "的所有",
    "的相关记忆",
    "的记忆",
    "这件事",
    "这些事",
    "这些",
    "那些",
    "吧",
    "啊",
    "呢",
    "呀",
    "的",
)
_FORGET_TERM_PREFIXES = ("关于", "有关", "所有")

# ---------------------------------------------------------------------------------------------
# 0.3 Ch.36B / Ch.40-44 explicit post-turn state actions (all conservative, gated on disk state)
# ---------------------------------------------------------------------------------------------

#: Ch.36B / ADR-047: an explicit stop or pause boundary always outranks a scene.
STOP_BOUNDARY_PHRASES = (
    "停一下", "先停", "停下", "不要继续", "先退开", "stop_scene",
)
#: Ch.40: explicit repair / apology / drop / disagreement cues (only when open on disk).
APOLOGY_REPAIR_PHRASES = ("对不起", "抱歉", "消消气", "和好")
DROP_RUPTURE_PHRASES = ("翻篇吧", "算了不提这事了", "别再提这事了", "先翻篇")
DISAGREEMENT_AGREE_TO_DISAGREE_PHRASES = ("求同存异", "各自保留看法", "先各留各的想法")
#: Ch.132 non-conflation hard boundary: oral drink / food / blanket care offerings never
#: trigger APOLOGY_REPAIR, request_drop, or settle_disagreement, and never clear rupture/friction.
PARTNER_CARE_OFFERING_PHRASES = (
    "递水",
    "倒水",
    "端水",
    "喝水",
    "喝口水",
    "喝点水",
    "喝杯水",
    "温水",
    "热水",
    "热茶",
    "热饮",
    "热牛奶",
    "姜茶",
    "姜汤",
    "蜂蜜水",
    "热可可",
    "倒了杯",
    "端了杯",
    "泡了杯",
    "泡了壶",
    "煮了壶",
    "盛了碗",
    "端了碗",
    "给你倒",
    "给你递",
    "给你端",
    "给你泡",
    "给你煮",
    "给你热了",
    "给你带了",
    "给你拿了",
    "给你留了",
    "递给你",
    "端给你",
    "拿给你",
    "放你手边",
    "放桌边",
    "吃点东西",
    "吃口东西",
    "吃点热的",
    "吃口热的",
    "趁热喝",
    "趁热吃",
    "点心",
    "小点心",
    "糕点",
    "饼干",
    "水果",
    "夜宵",
    "零食",
    "热粥",
    "热汤",
    "热面",
    "盖毯",
    "盖条毯",
    "披条毯",
    "毛毯",
)
#: Ch.41: explicit defer / hanging-topic / mid-telling / retraction cues.
DEFER_THREAD_PHRASES = ("回头再接着聊", "下次再说这个", "先记着这个话题")
MID_TELLING_PHRASES: tuple[str, ...] = (
    "等一下我先忙完再接着讲",
    "先忙完再接着讲",
    "先忙完再接着说",
    "忙完再接着讲",
    "忙完再接着说",
    "等一下再接着讲",
    "等会儿再接着讲",
    "待会再接着讲",
    "待会儿再接着讲",
    "先去忙一下回来接着讲",
    "说到一半先",
    "讲到一半先",
)
USER_RETRACTED_PHRASES: tuple[str, ...] = (
    "算了不说这个",
    "算了不说了",
    "算了，不说了",
    "算了不说",
    "当我没问",
    "当我没说",
    "别提这事了",
    "没事了不说了",
    "说到一半算了",
)
ASSISTANT_OPEN_QUESTION_CUES: tuple[str, ...] = (
    "你想",
    "你要",
    "你觉得",
    "你更喜欢",
    "你偏爱",
    "你想选",
    "你要选",
    "还是",
    "好不好",
    "怎么样",
    "要不要",
    "方便吗",
    "有空时告诉我",
    "下次告诉我",
    "你那边呢",
    "打算怎么",
    "想去哪",
    "想看哪",
)
#: Ch.23 / Ch.27: explicit partner shared-material drop & withdraw cues.
SHARED_MATERIAL_DROP_PHRASES: tuple[str, ...] = (
    "给你看这篇",
    "给你看这页",
    "给你看这段",
    "递给你一页",
    "递给你这篇",
    "分享这篇材料给你",
    "把这篇递给你看",
    "拿这篇给你看",
)
SHARED_MATERIAL_WITHDRAW_PHRASES: tuple[str, ...] = (
    "撤回刚才那页",
    "撤回刚才那篇",
    "撤回那页材料",
    "撤回这篇材料",
    "把刚才那页收回来",
    "把刚才那篇撤回",
    "收回刚才递给你的那页",
)
#: v0.9 Pillar A: 0-LLM partner stance persuasion / discussion cues.
STANCE_PERSUASION_CUES: tuple[str, ...] = (
    "其实",
    "因为",
    "我觉得",
    "我倒觉得",
    "你看",
    "不如",
    "试试",
    "不过",
    "但是",
    "明明",
    "刚看",
    "刚查",
    "刚问",
    "查过",
    "问过",
    "实测",
    "半价",
    "打折",
    "不用排队",
    "更适合",
    "更好",
    "值得",
    "可以考虑",
    "理由是",
    "听我的",
    "必须听我的",
    "我命令你",
    "快改口",
    "按我说的",
    "照我说的",
)
_BRACKET_TITLE_RE = re.compile(r"[《「『]([^》」』]{2,64})[》」』]")
_TOPIC_TOKEN_RE = re.compile(r"[A-Za-z0-9]{2,}|[\u4e00-\u9fff]{2,}")
_STOP_TOPIC_BIGRAMS: frozenset[str] = frozenset({
    "这个", "那个", "什么", "怎么", "觉得", "可以", "不是", "没有", "一下", "今天",
    "现在", "东西", "刚才", "我们", "你们", "自己", "因为", "所以", "如果", "但是",
    "就是", "还是", "或者", "已经", "时候", "事情", "话题", "聊聊", "跟你", "你看",
    "你说", "知道", "看看", "一点", "真的", "其实", "的话", "好不好", "怎么样", "要不要",
})
#: Ch.42: partner arrival / check-in greetings (only when missing-partner notes are waiting).
ARRIVAL_PHRASES = ("最近怎么样", "在忙什么", "我回来啦", "我来了")
CHECKIN_PHRASES = ("最近怎么样", "在忙什么")
#: Ch.43: gentle comforting phrasing (only inside an active low-mood window).
COMFORT_LEAVE_BE_PHRASES = ("不想说话也没关系", "慢慢来")
COMFORT_INVITE_PHRASES = ("陪你坐会儿",)
COMFORT_CHEER_PHRASES = ("别难过",)
#: Ch.44: explicit favor responses (only when a favor request is already pending).
FAVOR_ACCEPT_PHRASES = ("好啊", "可以", "没问题", "我来", "我去", "交给我", "答应", "这就去")
FAVOR_DECLINE_PHRASES = ("不行", "没空", "下次吧", "先不了", "改天", "抱歉不行")

#: Ch.96: zero-guilt reality send-off detection (partner busy/exam/overtime/trip cues).
REALITY_SENDOFF_LABEL_CN = "安心去忙你的事"
REALITY_SENDOFF_CALM_NOTE_CN = "现实里的事优先，安心去忙就好；屋里这边照常安稳过日子，忙完随时回来聊。"
REALITY_SENDOFF_EXPIRY_DAYS = 7

REALITY_SENDOFF_EXAM_PHRASES: tuple[str, ...] = (
    "考试", "赶考", "备考", "期末考", "期中考", "考研", "答辩", "考证", "复试", "模考",
)
REALITY_SENDOFF_OVERTIME_PHRASES: tuple[str, ...] = (
    "加班", "加个班", "临时加班", "通宵赶工", "赶项目", "赶工", "赶ddl", "赶DDL",
    "连轴转", "值班", "上线发布", "赶方案", "赶报告",
)
REALITY_SENDOFF_TRIP_PHRASES: tuple[str, ...] = (
    "出差", "出趟差", "飞一趟", "外派", "驻场", "去外地", "坐高铁去", "赶飞机", "赶高铁",
)
REALITY_SENDOFF_BUSY_PHRASES: tuple[str, ...] = (
    "最近很忙", "这几天很忙", "这周很忙", "接下来很忙", "先去忙了", "去忙一会儿",
    "得去忙", "要忙一阵", "忙起来了", "开一整天会", "全天开会", "连开几个会",
    "忙完再聊", "先忙正事", "忙工作", "忙正事", "忙得团团转", "先忙会儿", "去忙啦",
)
REALITY_SENDOFF_RETURN_PHRASES: tuple[str, ...] = (
    "忙完了", "考完了", "出差回来了", "加完班了", "终于闲下来了",
    "这阵子忙完", "答辩结束了", "答辩完了", "项目结束了",
)
_REALITY_SENDOFF_NEGATION_PHRASES: tuple[str, ...] = (
    "不用加班", "不加班", "没加班", "不用考试", "不考试", "没考试",
    "不出差", "不用出差", "没出差", "不忙", "没那么忙", "不用值班", "不值班",
)
_REALITY_SENDOFF_OTHER_SUBJECTS: tuple[str, ...] = (
    "同事", "朋友", "室友", "老板", "客户", "同学", "家人", "爸妈",
    "爸爸", "妈妈", "哥哥", "姐姐", "弟弟", "妹妹",
)
_REALITY_SENDOFF_POSSESSIVE_OTHER_RE = re.compile(
    r"我的?(?:同事|朋友|室友|老板|客户|同学|家人|爸妈|爸爸|妈妈|哥哥|姐姐|弟弟|妹妹|爸|妈|哥|姐|弟|妹)"
)
_REALITY_SENDOFF_INDIRECT_RE = re.compile(r"我(?:听说|听|觉得|看|看到|知道|发现)")
_REALITY_SENDOFF_SELF_ACTION_RE = re.compile(
    r"(?:^|[，,、 ])我(?:自己|也|还得|得|要|今天|今晚|明天|后天|这周|这几天|最近|先|正|马上|正在)"
)
_REALITY_SENDOFF_SUBCLAUSE_SPLIT_RE = re.compile(r"[，,]+")


def _is_third_party_sendoff_segment(segment: str) -> bool:
    """True when a send-off segment describes a third party rather than first-person self."""
    has_possessive_other = bool(_REALITY_SENDOFF_POSSESSIVE_OTHER_RE.search(segment))
    has_other = has_possessive_other or any(
        other in segment for other in _REALITY_SENDOFF_OTHER_SUBJECTS
    )
    if not has_other:
        return False
    stripped = _REALITY_SENDOFF_POSSESSIVE_OTHER_RE.sub("", segment)
    if "我" not in stripped:
        return True
    if _REALITY_SENDOFF_INDIRECT_RE.search(stripped) and not _REALITY_SENDOFF_SELF_ACTION_RE.search(
        stripped
    ):
        return True
    return False

_PHONE_STATE_DIR = "phone"


def _has_any_phrase(text: str, phrases: tuple[str, ...]) -> bool:
    return any(phrase and phrase in text for phrase in phrases)


def _is_partner_care_offering(text: str) -> bool:
    """True when the partner turn offers drink, food, or blanket care (Ch.132 non-conflation)."""
    return _has_any_phrase(text, PARTNER_CARE_OFFERING_PHRASES)


_DEFER_CLAUSE_SPLIT = re.compile(r"[，,。！？!?；;\n]+")


def _defer_topic_label(text: str) -> str:
    """Deterministic short label from the clause that carried the defer cue."""

    for chunk in _DEFER_CLAUSE_SPLIT.split(text):
        if _has_any_phrase(chunk, DEFER_THREAD_PHRASES):
            label = _clean_text(chunk, max_len=MAX_TOPIC)
            if label:
                return label
    return _clean_text(text, max_len=MAX_TOPIC)


def _barrier_blocks_turn(barrier: Mapping[str, Any], text: str) -> bool:
    """True when the unified forget barrier forbids touching this turn's state at all."""

    if not isinstance(barrier, Mapping) or barrier.get("fail_closed"):
        return True
    folded = str(text or "").casefold()
    for term in _barrier_terms(barrier):
        cleaned = str(term or "").strip().casefold()
        if cleaned and cleaned in folded:
            return True
    return False


def _action_result(
    domain: str,
    action: str,
    status: str,
    *,
    reason_code: str = "",
    **extra: Any,
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "domain": domain,
        "action": action,
        "status": status,
        "reason_code": reason_code,
    }
    out.update(extra)
    return out


def _stop_active_adult_scene(
    root: Path | str, turn_key: str, now_iso: str
) -> Optional[dict[str, Any]]:
    """Ch.36B: if an adult scene is genuinely ACTIVE on disk, stop it immediately."""

    try:
        from components.phone import adult_intimacy_view as _aiv
    except ImportError:
        return None
    try:
        view = _aiv.read_adult_intimacy(root, now=now_iso)
    except Exception:
        return None
    permit = ((view.get("scene_permit") or {}).get("active_permit") or {}) if isinstance(view, Mapping) else {}
    if not isinstance(permit, Mapping):
        return None
    state = str(permit.get("effective_state") or permit.get("state") or "").upper()
    permit_id = str(permit.get("permit_id") or "").strip()
    if state != "ACTIVE" or not permit_id:
        return None
    try:
        _aiv.apply_adult_intimacy_action(
            root,
            {
                "action": "stop_scene",
                "permit_id": permit_id,
                "by": "partner",
                "transition": "STOPPED",
                "reason": "PARTNER_BOUNDARY_STOP",
                "operation_key": "v09turn-" + turn_key,
            },
            now=now_iso,
        )
    except Exception as exc:
        return _action_result(
            "adult_intimacy", "stop_scene", "skipped",
            reason_code=type(exc).__name__, permit_id=permit_id,
        )
    return _action_result(
        "adult_intimacy", "stop_scene", "applied",
        reason_code="PARTNER_BOUNDARY_STOP", permit_id=permit_id,
    )


def _read_tension_projection(root: Path | str, now_iso: str) -> Optional[Mapping[str, Any]]:
    import sys as _sys

    try:
        _et = _sys.modules.get("components.phone.emotional_tension_view")
        if _et is None:
            from components.phone import emotional_tension_view as _et
    except ImportError:
        return None
    try:
        proj = _et.read_emotional_tension(root, now=now_iso, subject_view=True)
    except Exception:
        return None
    return proj if isinstance(proj, Mapping) else None


def _extract_tension_actions(
    root: Path | str,
    text: str,
    *,
    turn_key: str,
    now_iso: str,
    proj: Mapping[str, Any],
) -> list[dict[str, Any]]:
    """Ch.40 / 42 / 43 / 44: act only on already-existing open states, never invent one."""
    import sys as _sys

    try:
        _et = _sys.modules.get("components.phone.emotional_tension_view")
        if _et is None:
            from components.phone import emotional_tension_view as _et
    except ImportError:
        return []
    results: list[dict[str, Any]] = []
    op_key = "v09turn-" + turn_key
    care_offering_turn = _is_partner_care_offering(text)
    w57_bid = detect_repair_bid_kind(text)
    apology_cues = (
        ("对不起", "抱歉", "消消气")
        if w57_bid
        else APOLOGY_REPAIR_PHRASES
    )

    # Ch.40 / Ch.132 - repair attempt against an already-open relational rupture.
    # Oral drink/food/care offerings NEVER trigger APOLOGY_REPAIR or clear rupture/friction.
    if not care_offering_turn and _has_any_phrase(_strip_repair_bid_phrases(text), apology_cues):
        rupture_ids = (
            (proj.get("quarrel") or {}).get("open_relational_rupture_ids") or []
            if isinstance(proj.get("quarrel"), Mapping)
            else []
        )
        if isinstance(rupture_ids, list) and rupture_ids:
            rid = str(rupture_ids[0])
            try:
                _et.apply_emotional_tension_action(
                    root,
                    {
                        "action": "attempt_apology_or_gift_repair",
                        "rupture_id": rid,
                        "attempt_kind": "APOLOGY",
                        "note": _clean_text(text, max_len=120),
                        "operation_key": op_key + "-repair",
                    },
                    now=now_iso,
                    subject_view=False,
                )
                results.append(_action_result(
                    "emotional_tension", "attempt_apology_or_gift_repair", "applied",
                    reason_code="APOLOGY_OR_GIFT_NOT_REPAIR", rupture_id=rid,
                ))
            except Exception as exc:
                results.append(_action_result(
                    "emotional_tension", "attempt_apology_or_gift_repair", "skipped",
                    reason_code=type(exc).__name__, rupture_id=rid,
                ))

    # Ch.40 / Ch.132 - explicit partner request_drop against an already-open rupture.
    if not care_offering_turn and _has_any_phrase(text, DROP_RUPTURE_PHRASES):
        rupture_ids = (
            (proj.get("quarrel") or {}).get("open_relational_rupture_ids") or []
            if isinstance(proj.get("quarrel"), Mapping)
            else []
        )
        if isinstance(rupture_ids, list) and rupture_ids:
            rid = str(rupture_ids[0])
            try:
                _et.apply_emotional_tension_action(
                    root,
                    {
                        "action": "request_drop",
                        "rupture_id": rid,
                        "note": _clean_text(text, max_len=120),
                        "operation_key": op_key + "-drop",
                    },
                    now=now_iso,
                    subject_view=False,
                )
                results.append(_action_result(
                    "emotional_tension", "request_drop", "applied",
                    reason_code="DROP_REQUESTED", rupture_id=rid,
                ))
            except Exception as exc:
                results.append(_action_result(
                    "emotional_tension", "request_drop", "skipped",
                    reason_code=type(exc).__name__, rupture_id=rid,
                ))

    # Ch.40 / Ch.132 - explicit agree-to-disagree settlement when an open disagreement exists.
    if not care_offering_turn and _has_any_phrase(text, DISAGREEMENT_AGREE_TO_DISAGREE_PHRASES):
        dis_list = (
            (proj.get("quarrel") or {}).get("disagreements") or []
            if isinstance(proj.get("quarrel"), Mapping)
            else []
        )
        open_did = ""
        if isinstance(dis_list, list):
            for dis in dis_list:
                if isinstance(dis, Mapping) and not dis.get("outcome") and dis.get("disagreement_id"):
                    open_did = str(dis["disagreement_id"])
                    break
        if open_did:
            try:
                _et.apply_emotional_tension_action(
                    root,
                    {
                        "action": "settle_disagreement",
                        "disagreement_id": open_did,
                        "outcome": "AGREE_TO_DISAGREE",
                        "operation_key": op_key + "-disagree",
                    },
                    now=now_iso,
                    subject_view=False,
                )
                results.append(_action_result(
                    "emotional_tension", "settle_disagreement", "applied",
                    reason_code="AGREE_TO_DISAGREE", disagreement_id=open_did,
                ))
            except Exception as exc:
                results.append(_action_result(
                    "emotional_tension", "settle_disagreement", "skipped",
                    reason_code=type(exc).__name__, disagreement_id=open_did,
                ))

    # Ch.42 - arrival / check-in while missing-partner notes are still pending.
    if _has_any_phrase(text, ARRIVAL_PHRASES):
        kept = (
            (proj.get("missing_partner") or {}).get("kept_notes") or []
            if isinstance(proj.get("missing_partner"), Mapping)
            else []
        )
        if kept:
            try:
                _et.apply_emotional_tension_action(
                    root,
                    {"action": "partner_arrive", "partner_urgent": False, "operation_key": op_key + "-arrive"},
                    now=now_iso,
                    subject_view=False,
                )
                results.append(_action_result(
                    "emotional_tension", "partner_arrive", "applied",
                    reason_code="ARRIVAL_WITH_PENDING_NOTES",
                ))
            except Exception as exc:
                results.append(_action_result(
                    "emotional_tension", "partner_arrive", "skipped",
                    reason_code=type(exc).__name__,
                ))
            if _has_any_phrase(text, CHECKIN_PHRASES):
                try:
                    _et.apply_emotional_tension_action(
                        root,
                        {"action": "partner_ask_whats_new", "operation_key": op_key + "-ask"},
                        now=now_iso,
                        subject_view=False,
                    )
                    results.append(_action_result(
                        "emotional_tension", "partner_ask_whats_new", "applied",
                        reason_code="CHECKIN_ASK",
                    ))
                except Exception as exc:
                    results.append(_action_result(
                        "emotional_tension", "partner_ask_whats_new", "skipped",
                        reason_code=type(exc).__name__,
                    ))

    # Ch.43 - gentle comfort only inside a genuinely active low-mood window.
    low_mood = proj.get("low_mood") if isinstance(proj.get("low_mood"), Mapping) else {}
    if low_mood.get("in_low_mood_spell") is True:
        attempt_kind = ""
        if _has_any_phrase(text, COMFORT_LEAVE_BE_PHRASES):
            attempt_kind = "LEAVE_BE"
        elif _has_any_phrase(text, COMFORT_INVITE_PHRASES):
            attempt_kind = "INVITE"
        elif _has_any_phrase(text, COMFORT_CHEER_PHRASES):
            attempt_kind = "CHEER_UP"
        if attempt_kind:
            try:
                _et.apply_emotional_tension_action(
                    root,
                    {
                        "action": "comfort_low_mood",
                        "attempt_kind": attempt_kind,
                        "operation_key": op_key + "-comfort",
                    },
                    now=now_iso,
                    subject_view=False,
                )
                results.append(_action_result(
                    "emotional_tension", "comfort_low_mood", "applied",
                    reason_code="COMFORT_" + attempt_kind, attempt_kind=attempt_kind,
                ))
            except Exception as exc:
                results.append(_action_result(
                    "emotional_tension", "comfort_low_mood", "skipped",
                    reason_code=type(exc).__name__, attempt_kind=attempt_kind,
                ))

    # Ch.44 - explicit favour response while a request is already pending.
    open_favor = (
        (proj.get("asking_partner") or {}).get("open_favor")
        if isinstance(proj.get("asking_partner"), Mapping)
        else None
    )
    if isinstance(open_favor, Mapping):
        favor_id = str(open_favor.get("favor_id") or "").strip()
        decision = ""
        if _has_any_phrase(text, FAVOR_DECLINE_PHRASES + ("不可以", "不答应", "没法", "不能答应")):
            decision = "DECLINE"
        elif _has_any_phrase(text, FAVOR_ACCEPT_PHRASES):
            decision = "ACCEPT"
        if favor_id and decision:
            try:
                _et.apply_emotional_tension_action(
                    root,
                    {
                        "action": "respond_favor",
                        "favor_id": favor_id,
                        "decision": decision,
                        "operation_key": op_key + "-favor",
                    },
                    now=now_iso,
                    subject_view=False,
                )
                results.append(_action_result(
                    "emotional_tension", "respond_favor", "applied",
                    reason_code="FAVOR_" + decision, favor_id=favor_id, decision=decision,
                ))
            except Exception as exc:
                results.append(_action_result(
                    "emotional_tension", "respond_favor", "skipped",
                    reason_code=type(exc).__name__, favor_id=favor_id, decision=decision,
                ))

    return results


def _hold_deferred_topic(
    root: Path | str, text: str, *, now_iso: str
) -> Optional[dict[str, Any]]:
    """Ch.41: keep a hanging topic thread when the autonomy state already exists."""

    try:
        from components.phone import autonomy_rhythm_view as _arv
    except ImportError:
        return None
    label = _defer_topic_label(text)
    if not label:
        return None
    try:
        proj = _arv.read_autonomy_rhythm(root, subject_view=False, now_iso=now_iso)
    except Exception:
        return None
    threads = (
        (proj.get("topic_threads") or {}).get("held_threads") or []
        if isinstance(proj.get("topic_threads"), Mapping)
        else []
    )
    if any(
        isinstance(item, Mapping) and str(item.get("topic_label") or "") == label
        for item in threads
    ):
        return _action_result(
            "autonomy_rhythm", "hold_subject_topic", "unchanged",
            reason_code="THREAD_ALREADY_HELD", topic_label=label,
        )
    try:
        _arv.apply_autonomy_rhythm_action(
            root,
            {"action": "hold_subject_topic", "topic_label": label, "reason": "ASKED_USER"},
            subject_view=False,
            now_iso=now_iso,
        )
    except Exception as exc:
        return _action_result(
            "autonomy_rhythm", "hold_subject_topic", "skipped",
            reason_code=type(exc).__name__, topic_label=label,
        )
    return _action_result(
        "autonomy_rhythm", "hold_subject_topic", "applied",
        reason_code="THREAD_HELD", topic_label=label,
    )


def _topic_tokens_clean(text: str) -> set[str]:
    out: set[str] = set()
    for match in _TOPIC_TOKEN_RE.finditer(str(text or "")):
        tok = match.group(0)
        if tok.isascii():
            out.add(tok.lower())
            continue
        if len(tok) <= 6 and tok not in _STOP_TOPIC_BIGRAMS:
            out.add(tok)
        for size in (3, 2):
            if len(tok) >= size:
                for idx in range(0, len(tok) - size + 1):
                    sub = tok[idx : idx + size]
                    if sub not in _STOP_TOPIC_BIGRAMS:
                        out.add(sub)
    return out


def _meaningful_topic_overlap(label_a: str, text_b: str) -> bool:
    a_clean = str(label_a or "").strip()
    b_clean = str(text_b or "").strip()
    if not a_clean or not b_clean:
        return False
    if len(a_clean) >= 2 and a_clean.lower() in b_clean.lower():
        return True
    toks_a = _topic_tokens_clean(a_clean)
    toks_b = _topic_tokens_clean(b_clean)
    if not toks_a or not toks_b:
        return False
    return bool(toks_a & toks_b)


def _has_unnegated_cue(text: str, phrases: tuple[str, ...]) -> str:
    if not isinstance(text, str) or not text:
        return ""
    for phrase in phrases:
        if not phrase:
            continue
        idx = text.find(phrase)
        while idx >= 0:
            prefix = text[max(0, idx - 3) : idx]
            if not any(prefix.endswith(neg) for neg in ("不", "别", "不要", "没有", "没")):
                return phrase
            idx = text.find(phrase, idx + len(phrase))
    return ""


def _extract_mid_telling_label(source_text: str, fallback_text: str = "") -> str:
    clauses = [
        _clean_text(seg, max_len=MAX_TOPIC)
        for seg in _DEFER_CLAUSE_SPLIT.split(source_text)
        if _clean_text(seg, max_len=MAX_TOPIC)
    ]
    non_cue = [c for c in clauses if not _has_any_phrase(c, MID_TELLING_PHRASES)]
    if non_cue:
        return non_cue[0]
    if fallback_text:
        fb_clauses = [
            _clean_text(seg, max_len=MAX_TOPIC)
            for seg in _DEFER_CLAUSE_SPLIT.split(fallback_text)
            if _clean_text(seg, max_len=MAX_TOPIC)
            and not _has_any_phrase(seg, MID_TELLING_PHRASES)
        ]
        if fb_clauses:
            return fb_clauses[-1]
    return clauses[0] if clauses else _clean_text(source_text, max_len=MAX_TOPIC)


def _extract_assistant_open_question_label(assistant_text: str) -> str:
    cleaned = _clean_text(assistant_text, max_len=1200)
    if not cleaned or ("?" not in cleaned and "？" not in cleaned):
        return ""
    sentences = [s.strip() for s in re.split(r"(?<=[。！？!?])\s*", cleaned) if s.strip()]
    if not sentences:
        return ""
    tail_candidates = sentences[-2:]
    for sent in reversed(tail_candidates):
        if not (sent.endswith("?") or sent.endswith("？")):
            continue
        body = sent.rstrip("?？ \t")
        if len(body) < 4:
            continue
        if _has_any_phrase(body, ASSISTANT_OPEN_QUESTION_CUES):
            return _clean_text(body, max_len=MAX_TOPIC)
    return ""


def resolve_held_topic(
    day_root: Path | str,
    *,
    thread_id: str = "",
    topic_label: str = "",
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Ch.41: Resolve at most 1 previously held thread in ``phone/autonomy_rhythm.json``."""
    root = Path(day_root)
    stamp = _now_iso(now_iso)
    autonomy_path = root / _PHONE_STATE_DIR / "autonomy_rhythm.json"
    try:
        if not autonomy_path.is_file() or autonomy_path.is_symlink():
            return _action_result(
                "autonomy_rhythm", "resolve_held_topic", "noop",
                reason_code="STATE_ABSENT",
            )
    except OSError:
        return _action_result(
            "autonomy_rhythm", "resolve_held_topic", "noop",
            reason_code="STATE_ABSENT",
        )
    try:
        from components.phone import autonomy_rhythm_view as _arv
    except ImportError:
        return _action_result(
            "autonomy_rhythm", "resolve_held_topic", "skipped",
            reason_code="MODULE_UNAVAILABLE",
        )

    native_fn = getattr(_arv, "resolve_held_topic", None)
    if callable(native_fn):
        try:
            res = native_fn(
                root,
                thread_id=thread_id or None,
                topic_label=topic_label or None,
                now_iso=stamp,
            )
            resolved_tid = str((res or {}).get("thread_id") or thread_id)
            resolved_lbl = str((res or {}).get("topic_label") or topic_label)
            return _action_result(
                "autonomy_rhythm", "resolve_held_topic", "applied",
                reason_code="THREAD_RESOLVED",
                thread_id=resolved_tid,
                topic_label=resolved_lbl,
            )
        except Exception as exc:
            return _action_result(
                "autonomy_rhythm", "resolve_held_topic", "skipped",
                reason_code=type(exc).__name__,
            )

    try:
        with _tx.state_file_lock(_arv.autonomy_rhythm_state_path(root)):
            st, st_reason = _arv.read_autonomy_rhythm_state(root)
            if st_reason is not None:
                return _action_result(
                    "autonomy_rhythm", "resolve_held_topic", "skipped",
                    reason_code=str(st_reason),
                )
            now_dt = _arv._parse_now(stamp)
            live = _arv._live_threads(st.get("held_threads") or [], now_dt=now_dt)
            matched: Optional[dict[str, Any]] = None
            kept: list[dict[str, Any]] = []
            for item in live:
                if matched is None:
                    if thread_id and str(item.get("thread_id") or "") == thread_id:
                        matched = item
                        continue
                    if not thread_id and topic_label and str(item.get("topic_label") or "") == topic_label:
                        matched = item
                        continue
                kept.append(item)
            if matched is None:
                return _action_result(
                    "autonomy_rhythm", "resolve_held_topic", "noop",
                    reason_code="THREAD_NOT_FOUND",
                )
            st["held_threads"] = kept
            tid_out = str(matched.get("thread_id") or "")
            tkey_out = str(matched.get("topic_key") or "")
            tlbl_out = str(matched.get("topic_label") or "")
            if tid_out:
                st["returned_thread_ids"] = (
                    list(st.get("returned_thread_ids") or []) + [tid_out]
                )[-_arv.MAX_RETURNED_HISTORY :]
            if tkey_out:
                st["returned_topics"] = (
                    list(st.get("returned_topics") or []) + [tkey_out]
                )[-_arv.MAX_RETURNED_HISTORY :]
            st["revision"] = int(st.get("revision") or 0) + 1
            st["updated_at"] = stamp
            _arv.write_autonomy_rhythm_state(root, st)
            return _action_result(
                "autonomy_rhythm", "resolve_held_topic", "applied",
                reason_code="THREAD_RESOLVED",
                thread_id=tid_out,
                topic_label=tlbl_out,
            )
    except Exception as exc:
        return _action_result(
            "autonomy_rhythm", "resolve_held_topic", "skipped",
            reason_code=type(exc).__name__,
        )


def _hold_subject_topic_with_reason(
    root: Path,
    *,
    label: str,
    arv_reason: str,
    receipt_reason_code: str,
    now_iso: str,
) -> Optional[dict[str, Any]]:
    clean_lbl = _clean_text(label, max_len=MAX_TOPIC)
    if not clean_lbl:
        return None
    try:
        from components.phone import autonomy_rhythm_view as _arv
        proj = _arv.read_autonomy_rhythm(root, subject_view=False, now_iso=now_iso)
    except Exception:
        return None
    threads = (
        (proj.get("topic_threads") or {}).get("held_threads") or []
        if isinstance(proj.get("topic_threads"), Mapping)
        else []
    )
    if any(
        isinstance(item, Mapping) and str(item.get("topic_label") or "") == clean_lbl
        for item in threads
    ):
        return _action_result(
            "autonomy_rhythm", "hold_subject_topic", "unchanged",
            reason_code="THREAD_ALREADY_HELD",
            thread_reason=arv_reason,
            topic_label=clean_lbl,
        )
    try:
        _arv.apply_autonomy_rhythm_action(
            root,
            {"action": "hold_subject_topic", "topic_label": clean_lbl, "reason": arv_reason},
            subject_view=True,
            now_iso=now_iso,
        )
    except Exception as exc:
        return _action_result(
            "autonomy_rhythm", "hold_subject_topic", "skipped",
            reason_code=type(exc).__name__,
            thread_reason=arv_reason,
            topic_label=clean_lbl,
        )
    return _action_result(
        "autonomy_rhythm", "hold_subject_topic", "applied",
        reason_code=receipt_reason_code,
        thread_reason=arv_reason,
        topic_label=clean_lbl,
    )


def _extract_ch41_autonomy_actions(
    root: Path,
    user_text: str,
    assistant_text: str,
    *,
    now_iso: str,
    barrier: Mapping[str, Any],
) -> list[dict[str, Any]]:
    try:
        from components.phone import autonomy_rhythm_view as _arv
        proj = _arv.read_autonomy_rhythm(root, subject_view=False, now_iso=now_iso)
    except Exception:
        return []

    results: list[dict[str, Any]] = []
    threads = (
        (proj.get("topic_threads") or {}).get("held_threads") or []
        if isinstance(proj.get("topic_threads"), Mapping)
        else []
    )
    live_threads = [
        dict(t)
        for t in threads
        if isinstance(t, Mapping) and not bool(t.get("waved_off"))
    ]

    # 1. Explicit partner retraction ("算了不说这个" / "当我没问" / "别提这事了")
    retract_hit = _has_unnegated_cue(user_text, USER_RETRACTED_PHRASES)
    if retract_hit:
        pos = user_text.find(retract_hit)
        prefix = _clean_text(user_text[:pos], max_len=MAX_TOPIC) if pos > 0 else ""
        matched_held = next(
            (
                t for t in live_threads
                if t.get("reason") != "USER_RETRACTED"
                and (
                    not prefix
                    or _meaningful_topic_overlap(str(t.get("topic_label") or ""), prefix)
                    or _meaningful_topic_overlap(str(t.get("topic_label") or ""), user_text)
                )
            ),
            None,
        )
        if matched_held is not None:
            res_old = resolve_held_topic(
                root,
                thread_id=str(matched_held.get("thread_id") or ""),
                now_iso=now_iso,
            )
            if res_old.get("status") == "applied":
                results.append(res_old)
        r_label = (
            prefix
            or (str(matched_held.get("topic_label") or "") if matched_held is not None else "")
            or "刚才欲言又止的话"
        )[:MAX_TOPIC]
        try:
            _arv.apply_autonomy_rhythm_action(
                root,
                {
                    "action": "record_turn_context",
                    "topic_label": r_label,
                    "reason": "USER_RETRACTED",
                    "owner": "user",
                    "hold_thread": True,
                },
                subject_view=False,
                now_iso=now_iso,
            )
            results.append(_action_result(
                "autonomy_rhythm", "record_turn_context", "applied",
                reason_code="USER_RETRACTED",
                thread_reason="USER_RETRACTED",
                topic_label=r_label,
            ))
        except Exception as exc:
            results.append(_action_result(
                "autonomy_rhythm", "record_turn_context", "skipped",
                reason_code=type(exc).__name__,
                thread_reason="USER_RETRACTED",
                topic_label=r_label,
            ))
        return results

    # 2. Natural resolution (at most 1 held thread per turn when directly answered/closed)
    is_defer_or_mid = _has_any_phrase(user_text, DEFER_THREAD_PHRASES + MID_TELLING_PHRASES) or _has_any_phrase(
        assistant_text, MID_TELLING_PHRASES
    )
    if not is_defer_or_mid and live_threads:
        for th in live_threads:
            th_reason = str(th.get("reason") or "")
            if th_reason not in ("ASKED_USER", "MID_TELLING", "SUBJECT_ENGAGED"):
                continue
            th_label = str(th.get("topic_label") or "")
            th_id = str(th.get("thread_id") or "")
            continued_story = (
                th_reason == "MID_TELLING"
                and _has_any_phrase(user_text, getattr(_arv, "CONTINUATION_CUES", ("接着讲", "继续说", "然后呢")))
                and bool(assistant_text.strip())
            )
            answered_directly = (
                _meaningful_topic_overlap(th_label, user_text)
                and not (user_text.endswith("?") or user_text.endswith("？"))
                and len(user_text.strip()) >= 2
            )
            if continued_story or answered_directly:
                resolved = resolve_held_topic(
                    root,
                    thread_id=th_id,
                    topic_label=th_label,
                    now_iso=now_iso,
                )
                if resolved.get("status") == "applied":
                    results.append(resolved)
                break

    # 3. Explicit defer phrase ("先记着这个话题" / "回头再接着聊")
    if _has_any_phrase(user_text, DEFER_THREAD_PHRASES):
        held_def = _hold_deferred_topic(root, user_text, now_iso=now_iso)
        if held_def is not None:
            results.append(held_def)
        return results

    # 4. MID_TELLING interrupt ("等一下我先忙完再接着讲")
    if _has_unnegated_cue(assistant_text, MID_TELLING_PHRASES) or _has_unnegated_cue(
        user_text, MID_TELLING_PHRASES
    ):
        primary = assistant_text if _has_unnegated_cue(assistant_text, MID_TELLING_PHRASES) else user_text
        secondary = user_text if primary is assistant_text else assistant_text
        mid_label = _extract_mid_telling_label(primary, fallback_text=secondary)
        if mid_label and not _barrier_blocks_turn(barrier, mid_label):
            held_mid = _hold_subject_topic_with_reason(
                root,
                label=mid_label,
                arv_reason="MID_TELLING",
                receipt_reason_code="MID_TELLING",
                now_iso=now_iso,
            )
            if held_mid is not None:
                results.append(held_mid)
        return results

    # 5. ASKED_HIM / ASKED_USER (assistant leaves an open gentle question for next turn)
    if assistant_text and not _has_any_phrase(user_text, STOP_BOUNDARY_PHRASES):
        q_label = _extract_assistant_open_question_label(assistant_text)
        already_held = bool(
            q_label
            and any(
                not t.get("returned_once")
                and str(t.get("reason") or "") != "USER_RETRACTED"
                and _strong_topic_overlap(str(t.get("topic_label") or ""), q_label)
                for t in live_threads
            )
        )
        if q_label and not already_held and not _barrier_blocks_turn(barrier, q_label):
            held_ask = _hold_subject_topic_with_reason(
                root,
                label=q_label,
                arv_reason="ASKED_USER",
                receipt_reason_code="ASKED_HIM",
                now_iso=now_iso,
            )
            if held_ask is not None:
                results.append(held_ask)

    return results


def _encounters_state_exists_zero_write(root: Path) -> bool:
    for rel in (
        ("phone", "v03_encounters.json"),
        ("life", "v03_epistemic_encounters.json"),
    ):
        cand = root.joinpath(*rel)
        try:
            if not cand.is_symlink() and cand.is_file():
                return True
        except OSError:
            continue
    return False


def _extract_shared_material_fields(text: str, matched_cue: str) -> tuple[str, str]:
    bracket_hit = _BRACKET_TITLE_RE.search(text)
    if bracket_hit:
        title_cn = _clean_text(bracket_hit.group(1), max_len=76)
    else:
        pos = text.find(matched_cue)
        after = text[pos + len(matched_cue) :].lstrip(" ：:，,、-") if pos >= 0 else text
        first_seg = _DEFER_CLAUSE_SPLIT.split(after)[0] if after else ""
        title_cn = _clean_text(first_seg, max_len=48) or "伴侣递来的一页材料"
    if "：" in text or ":" in text:
        sep = "：" if "：" in text else ":"
        rhs = text.split(sep, 1)[1].strip()
        excerpt_cn = _clean_text(rhs or text, max_len=520)
    else:
        excerpt_cn = _clean_text(text, max_len=520)
    return title_cn or "伴侣递来的一页材料", excerpt_cn or title_cn


def _extract_epistemic_encounter_actions(
    root: Path,
    user_text: str,
    *,
    turn_key: str,
    now_iso: str,
    barrier: Mapping[str, Any],
) -> list[dict[str, Any]]:
    if _barrier_blocks_turn(barrier, user_text):
        return []
    drop_cue = _has_unnegated_cue(user_text, SHARED_MATERIAL_DROP_PHRASES)
    withdraw_cue = "" if drop_cue else _has_unnegated_cue(user_text, SHARED_MATERIAL_WITHDRAW_PHRASES)
    state_exists = _encounters_state_exists_zero_write(root)
    if not drop_cue and not (withdraw_cue and state_exists):
        return []

    try:
        from components.life.scripts import v03_epistemic_encounters as _enc
    except ImportError:
        return []

    results: list[dict[str, Any]] = []
    if drop_cue and not (user_text.endswith("?") or user_text.endswith("？")):
        title_cn, excerpt_cn = _extract_shared_material_fields(user_text, drop_cue)
        if _barrier_blocks_turn(barrier, f"{title_cn} {excerpt_cn}"):
            return []
        try:
            proj, _status = _enc.apply_encounters_mutation(
                root,
                {
                    "action": "drop_shared_material",
                    "title_cn": title_cn,
                    "excerpt_cn": excerpt_cn,
                    "operation_key": f"v09turn-{turn_key[:48]}-mat-drop",
                },
                actor_side="partner",
                now_iso=now_iso,
            )
            mats = proj.get("shared_materials") or []
            mid = str(mats[-1].get("material_id") or "") if mats and isinstance(mats[-1], Mapping) else ""
            results.append(_action_result(
                "epistemic_encounters", "drop_shared_material", "applied",
                reason_code="SHARED_MATERIAL_DROPPED",
                material_id=mid,
                title_cn=title_cn,
            ))
        except Exception as exc:
            results.append(_action_result(
                "epistemic_encounters", "drop_shared_material", "skipped",
                reason_code=type(exc).__name__,
                title_cn=title_cn,
            ))
        return results

    if withdraw_cue and (root / "phone" / "v03_encounters.json").is_file():
        try:
            proj_ro = _enc.project_v03_encounters(root, has_subject_capability=False, now_iso=now_iso)
            open_mats = [
                m for m in (proj_ro.get("shared_materials") or [])
                if isinstance(m, Mapping) and str(m.get("status") or "") != _enc.MATERIAL_WITHDRAWN
            ]
            if not open_mats:
                return []
            target_mat = next(
                (
                    m for m in reversed(open_mats)
                    if _meaningful_topic_overlap(str(m.get("title_cn") or ""), user_text)
                ),
                open_mats[-1],
            )
            mid = str(target_mat.get("material_id") or "").strip()
            if not mid:
                return []
            _enc.apply_encounters_mutation(
                root,
                {
                    "action": "withdraw_shared_material",
                    "material_id": mid,
                    "operation_key": f"v09turn-{turn_key[:48]}-mat-withdraw",
                },
                actor_side="partner",
                now_iso=now_iso,
            )
            results.append(_action_result(
                "epistemic_encounters", "withdraw_shared_material", "applied",
                reason_code="SHARED_MATERIAL_WITHDRAWN",
                material_id=mid,
            ))
        except Exception as exc:
            results.append(_action_result(
                "epistemic_encounters", "withdraw_shared_material", "skipped",
                reason_code=type(exc).__name__,
            ))
    return results


def _match_true_stance_targets_zero_write(
    root: Path,
    user_text: str,
    now_iso: str,
) -> tuple[Optional[dict[str, Any]], Optional[dict[str, Any]]]:
    stance_file = root / "life" / "v09_true_stance_state.json"
    try:
        if not stance_file.is_file() or stance_file.is_symlink():
            return None, None
    except OSError:
        return None, None
    try:
        from components.life.scripts import v09_true_stance_engine as _tse
        view = _tse.read_true_stance_zero_write(root, actor_side="partner", now_iso=now_iso)
    except Exception:
        return None, None
    if not isinstance(view, Mapping) or view.get("forget_barrier_fail_closed"):
        return None, None

    matched_choice: Optional[dict[str, Any]] = None
    for ch in view.get("active_blind_choices") or []:
        if not isinstance(ch, Mapping):
            continue
        if str(ch.get("status") or "") not in ("REVEALED", "DISCUSSED"):
            continue
        opt_labels = " ".join(
            str(o.get("label_cn") or "")
            for o in (ch.get("options") or [])
            if isinstance(o, Mapping)
        )
        probe = f"{ch.get('topic_cn') or ''} {ch.get('prompt_cn') or ''} {opt_labels}"
        if _meaningful_topic_overlap(probe, user_text):
            matched_choice = dict(ch)
            break

    matched_stance: Optional[dict[str, Any]] = None
    if _has_any_phrase(user_text, STANCE_PERSUASION_CUES) and len(user_text.strip()) >= 4:
        stances = [
            s for s in (view.get("growth_stances") or [])
            if isinstance(s, Mapping)
            and str(s.get("status") or "") in ("TENTATIVE", "FORMED", "REVISED", "UNFORMED")
        ]
        # Prefer TENTATIVE / FORMED / REVISED over UNFORMED when topics overlap
        stances.sort(key=lambda s: 1 if str(s.get("status") or "") == "UNFORMED" else 0)
        for st_row in stances:
            probe = f"{st_row.get('topic_cn') or ''} {st_row.get('stance_summary_cn') or ''}"
            if _meaningful_topic_overlap(probe, user_text):
                matched_stance = dict(st_row)
                break

    return matched_choice, matched_stance


def _extract_true_stance_actions(
    root: Path,
    user_text: str,
    *,
    turn_key: str,
    now_iso: str,
    barrier: Mapping[str, Any],
) -> list[dict[str, Any]]:
    if _barrier_blocks_turn(barrier, user_text):
        return []
    matched_choice, matched_stance = _match_true_stance_targets_zero_write(root, user_text, now_iso)
    if matched_choice is None and matched_stance is None:
        return []
    try:
        from components.life.scripts import v09_true_stance_engine as _tse
    except ImportError:
        return []

    results: list[dict[str, Any]] = []
    if matched_choice is not None:
        cid = str(matched_choice.get("choice_id") or "").strip()
        if cid:
            try:
                _tse.apply_true_stance_command(
                    root,
                    {
                        "action": "partner_discuss_blind_choice",
                        "choice_id": cid,
                        "message_cn": _clean_text(user_text, max_len=280),
                        "evidence_ref": f"chat_turn:{turn_key[:24]}",
                        "operation_key": f"v09turn-{turn_key[:48]}-bc-disc",
                    },
                    actor_side="partner",
                    now_iso=now_iso,
                )
                results.append(_action_result(
                    "true_stance", "partner_discuss_blind_choice", "applied",
                    reason_code="BLIND_CHOICE_DISCUSSED",
                    choice_id=cid,
                ))
            except Exception as exc:
                rc = getattr(exc, "reason_code", "") or type(exc).__name__
                results.append(_action_result(
                    "true_stance", "partner_discuss_blind_choice", "skipped",
                    reason_code=str(rc),
                    choice_id=cid,
                ))

    if matched_stance is not None:
        sid = str(matched_stance.get("stance_id") or "").strip()
        if sid:
            try:
                _tse.apply_true_stance_command(
                    root,
                    {
                        "action": "partner_persuade_stance",
                        "stance_id": sid,
                        "partner_argument_cn": _clean_text(user_text, max_len=280),
                        "evidence_ref": f"chat_turn:{turn_key[:24]}",
                        "operation_key": f"v09turn-{turn_key[:48]}-st-pers",
                    },
                    actor_side="partner",
                    now_iso=now_iso,
                )
                results.append(_action_result(
                    "true_stance", "partner_persuade_stance", "applied",
                    reason_code="PARTNER_PERSUASION_RECORDED",
                    stance_id=sid,
                ))
            except Exception as exc:
                rc = getattr(exc, "reason_code", "") or type(exc).__name__
                results.append(_action_result(
                    "true_stance", "partner_persuade_stance", "skipped",
                    reason_code=str(rc),
                    stance_id=sid,
                ))

    return results


# ---------------------------------------------------------------------------------------------
# Wave 57: Ch.39 / 40 / 41 / 43 / 49-53 / 92 / 115 / 36B-11 conservative post-turn extractors.
# Every extractor is zero-LLM, acts only on an already-present, non-empty, non-symlink target
# state file (never bootstraps state on an empty root), and wraps each call so a failure
# becomes a typed ``skipped`` receipt instead of breaking the turn.
# ---------------------------------------------------------------------------------------------

#: Ch.40: explicit gift / transfer / make-up-intimacy repair bids (never count as repair).
REPAIR_BID_PHRASES: dict[str, tuple[str, ...]] = {
    "GIFT": (
        "送你礼物", "送你个礼物", "送你一个礼物", "送你份礼物", "送你一份礼物",
        "给你买了礼物", "给你买礼物", "给你带了礼物", "礼物送你", "补个礼物给你",
        "买礼物送你", "买个礼物送你",
    ),
    "PAYMENT": (
        "发红包", "发个红包", "给你发红包", "转账给你", "给你转账", "转个账给你",
        "给你转钱", "转你钱", "转点钱给你", "打钱给你", "给你打钱",
    ),
    "MAKEUP_INTIMACY": (
        "亲一下和好", "亲一个和好", "亲一口和好", "亲亲就和好", "亲一下就和好",
        "抱一下和好", "抱抱就和好", "抱一下就和好",
    ),
}
#: Ch.40: concrete harm / boundary recognition (first-person, specific, never a bare sorry).
_RECOGNITION_RE = re.compile(
    r"(?:我|是我)(?:现在|终于|真的)?(?:知道|明白|意识到|承认|清楚)?(?:了)?(?:我)?"
    r"(?:刚才|那天|上次|之前|昨天|那会儿)?(?:那样|那么)?"
    r"(?:不该|不应该|越界了|越界|伤到你|伤了你|让你难受|没顾及你|没尊重你|无视了你|"
    r"无视你的感受|无视你的边界|没听你的拒绝|不该逼你|不该强迫你|不该缠着你|没把你的话当回事)"
)
_RECOGNITION_NEGATION_RE = re.compile(r"我(?:没有|没|并没有|才没)(?:越界|伤到你|伤了你|不该|逼你|强迫你)")
#: Ch.40: a concretely kept promise (behavioural evidence, not words alone).
_COMMITMENT_KEPT_RE = re.compile(
    r"(?:答应过?你的|说好的?|承诺过?你的|保证过的?|跟你说好的?|约定好的?)"
    r"[^。！？!?；;\n]{0,20}(?:我)?(?:做到了|做好了|办好了|完成了|兑现了|改掉了|守约了)"
    r"|我说到做到了"
)
_COMMITMENT_KEPT_NEGATION_RE = re.compile(
    r"(?:(?:没|没有|还没|未)(?:做到|做好|办好|完成|兑现|改掉|守约)|做不到|办不到)"
)
_BOUNDARY_RESPECTED_RE = re.compile(
    r"(?:不勉强你|尊重你的边界|尊重你的决定|听你的不碰了|好[，,\s]*不继续了|给你留点空间|让你自己静一静)"
)
_BOUNDARY_PUSHBACK_RE = re.compile(
    r"(?:可是|但是|就一下|求你|再来|为什么不|扫兴|非要|别停|不要停|继续嘛|再一次)"
)

#: Ch.39: genuine emergency cues outrank the schedule; casual pushback never does.
SCHEDULE_EMERGENCY_CUES: tuple[str, ...] = (
    "发烧", "高烧", "生病了", "受伤", "流血", "去医院", "挂急诊", "急诊", "救命",
    "出事了", "真有急事", "有急事", "急事", "晕倒", "着火", "报警", "身体不舒服", "很难受",
)
SCHEDULE_CASUAL_PUSHBACK_CUES: tuple[str, ...] = (
    "别去上班", "别上班了", "不去上班", "翘班", "请假陪我", "今天别去", "别去了",
    "不许去", "别走嘛", "留下来陪我", "陪我别去", "别出门了", "今天别出门",
    "不许出门", "别去兼职", "别去上课", "别去打工", "翘课", "请假别去", "别去学校",
)

#: Ch.41: explicit wave-off of an already retracted / held thread.
WAVE_OFF_QUESTION_PHRASES: tuple[str, ...] = (
    "别问了", "别再问了", "不用问了",
)
WAVE_OFF_THREAD_PHRASES: tuple[str, ...] = WAVE_OFF_QUESTION_PHRASES + (
    "真没什么", "真的没什么", "没什么啦", "真的没事",
)
_DEFER_ACK_PHRASES: tuple[str, ...] = (
    "先忙", "先去忙", "记着这个话题", "先记着", "回头聊", "回头再聊", "下次聊",
    "下次再说", "待会接着", "再接着听", "随时想聊",
)

#: Ch.43: repeated blame-probing raises intrusion burden; the subject acknowledges once.
LOW_MOOD_BLAME_PROBE_PHRASES: tuple[str, ...] = (
    "是不是我惹你", "是不是我做错", "是不是因为我", "是我惹你", "是我的错吗",
    "我哪里做错了", "是不是我说错", "是不是生我气", "你到底怎么了", "到底怎么了",
    "为什么不开心", "怎么不开心", "为什么闷闷不乐",
)
LOW_MOOD_ACK_ASSISTANT_PHRASES: tuple[str, ...] = (
    "不是你的原因", "不是因为你", "跟你没关系", "和你没关系", "不关你的事", "不是你的错",
    "不怪你",
)

#: Ch.49-53 / 115 elastic play cues.
TEMP_GAME_STOP_PHRASES: tuple[str, ...] = (
    "不玩了", "先不玩了", "游戏结束", "结束游戏", "退出游戏", "停止游戏", "不玩这个了",
    "回到正常聊天",
)
SURPRISE_DEFER_PHRASES: tuple[str, ...] = (
    "晚点再拆", "等会儿再拆", "一会儿再拆", "等下再拆", "回头再拆", "先不拆",
    "晚点再看", "等会儿再看", "先留着", "先收着", "改天再拆", "忙完再拆",
)
SURPRISE_REVEAL_PHRASES: tuple[str, ...] = (
    "拆开看看", "现在拆", "拆吧", "打开看看", "现在打开", "现在就看",
    "给我看看吧", "看看是什么", "拿出来看看", "拆开",
)
TIEBREAKER_TEAR_PHRASES: tuple[str, ...] = (
    "撕了这张签", "把签撕了", "撕掉这张签", "撕签", "撕票", "这签不算", "签不算数",
    "撕掉算了", "还是撕了吧",
)
_TEACH_INST = r"(?:的时候|时)?[，,：:\s]*(?P<inst>[^。！？!?；;\n]{2,80})"
_TEACH_SCOPE_RULES: tuple[tuple[str, Any], ...] = (
    (
        "partner_explanation",
        re.compile(
            r"(?:(?:以后|今后|下次)[^。！？!?；;\n]{0,6}(?:你)?(?:给我|跟我|向我|帮我)?(?:讲解|解释)(?:东西|问题|事情|概念)?|(?:你)?(?:给我|跟我|向我|帮我)?(?:讲解|解释)(?:东西|问题|事情|概念)?(?:的时候|时))"
            + _TEACH_INST
        ),
    ),
    (
        "work_revision",
        re.compile(
            r"(?:(?:以后|今后|下次)[^。！？!?；;\n]{0,6}(?:帮我)?(?:改稿|修改稿子|改文章|改我的稿子|改作品)|(?:改稿|修改稿子|改文章|改我的稿子|改作品)(?:的时候|时))"
            + _TEACH_INST
        ),
    ),
    (
        "work_note",
        re.compile(
            r"(?:(?:以后|今后|下次)[^。！？!?；;\n]{0,6}(?:写|记|整理)(?:工作)?(?:笔记|纪要)|(?:写|记|整理)(?:工作)?(?:笔记|纪要)(?:的时候|时))"
            + _TEACH_INST
        ),
    ),
    (
        "world_claim_reported",
        re.compile(
            r"(?:(?:以后|今后|下次)[^。！？!?；;\n]{0,6}(?:转述|转告|汇报|说起)(?:新闻|外面的消息|外面的事|听来的事)|(?:转述|转告|汇报|说起)(?:新闻|外面的消息|外面的事|听来的事)(?:的时候|时))"
            + _TEACH_INST
        ),
    ),
)

#: 36B-11: calm outside-scene intimacy talk (never a scene invitation).
OUTSIDE_TALK_ANCHOR_PHRASES: tuple[str, ...] = (
    "亲密这件事", "亲密方面", "亲密的事", "亲密关系", "亲密互动", "亲密话题",
    "亲密频率", "亲密接触", "亲密边界", "亲热这件事", "亲热的事", "那方面的事", "亲密时",
)
OUTSIDE_TALK_CALM_PHRASES: tuple[str, ...] = (
    "聊聊", "说说", "想跟你聊", "想和你聊", "平时聊", "随便聊", "心里话",
)
OUTSIDE_TALK_INVITE_PHRASES: tuple[str, ...] = (
    "现在就", "今晚", "来吧", "要不要现在", "我们现在", "马上",
)

#: Ch.92: explicit self-declared birthday (MM-DD), never inferred or guessed.
_CN_DIGITS = {"一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
_BIRTHDAY_NUM = r"[0-9０-９]{1,2}|[一二两三四五六七八九十]{1,3}"
_BIRTHDAY_RE = re.compile(
    r"我的?生日(?:是|在|为|就是)?(?P<m>" + _BIRTHDAY_NUM + r")(?:月|[-/.])"
    r"(?P<d>" + _BIRTHDAY_NUM + r")(?:日|号)?"
)
_MONTH_DAYS = (31, 29, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)

_W57_FOUNDATION_FILES: tuple[tuple[str, ...], ...] = (
    ("life", "v09_daily_living_state.json"),
    ("v09_daily_living_state.json",),
    ("world", "v08_matter_space.json"),
    ("life", "runtime_session_bridge.json"),
    ("phone", "character_pack_state.json"),
    ("phone", "character_pack.json"),
    ("phone", "emotional_tension.json"),
    ("phone", "autonomy_rhythm.json"),
    ("phone", "v04_elastic_play.json"),
    ("phone", "adult_intimacy.json"),
)


def _state_file_present(root: Path, *rel: str) -> bool:
    """True only for a real, non-empty, non-symlink state file under a non-symlink root."""
    try:
        if root.is_symlink():
            return False
        cur = root
        for part in rel[:-1]:
            cur = cur / part
            if cur.is_symlink() or not cur.is_dir():
                return False
        leaf = cur / rel[-1]
        if leaf.is_symlink() or not leaf.is_file():
            return False
        return leaf.stat().st_size > 0
    except OSError:
        return False


def _nonempty_json_file(root: Path, *rel: str) -> bool:
    """True only for an existing non-symlink JSON object file with >= 1 key."""
    if not _state_file_present(root, *rel):
        return False
    try:
        parsed = json.loads(root.joinpath(*rel).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError, TypeError):
        return False
    return isinstance(parsed, Mapping) and len(parsed) > 0


def _workspace_initialized(root: Path) -> bool:
    """An already-bootstrapped workspace (never true for an empty root)."""
    if _nonempty_json_file(root, *STATE_REL_PATH):
        return True
    return any(_nonempty_json_file(root, *rel) for rel in _W57_FOUNDATION_FILES)


def _strip_repair_bid_phrases(text: str) -> str:
    out = str(text or "")
    for phrases in REPAIR_BID_PHRASES.values():
        for phrase in phrases:
            out = out.replace(phrase, " ")
    return out


def detect_repair_bid_kind(text: Any) -> str:
    """Ch.40: ``GIFT`` / ``PAYMENT`` / ``MAKEUP_INTIMACY`` or ``""`` (explicit cue only)."""
    cleaned = _clean_text(text, max_len=4000)
    if not cleaned or _HYPOTHETICAL_RE.search(cleaned):
        return ""
    for kind in ("MAKEUP_INTIMACY", "PAYMENT", "GIFT"):
        if _has_unnegated_cue(cleaned, REPAIR_BID_PHRASES[kind]):
            return kind
    return ""


def detect_behavior_repair_kind(text: Any) -> str:
    """Ch.40: ``RECOGNITION`` / ``DECLINE_RESPECTED`` / ``COMMITMENT_KEPT`` or ``""``."""
    cleaned = _clean_text(text, max_len=4000)
    if not cleaned or _HYPOTHETICAL_RE.search(cleaned):
        return ""
    has_pushback = bool(_BOUNDARY_PUSHBACK_RE.search(cleaned))
    for clause in _CLAUSE_RE.findall(cleaned):
        if _QUESTION_RE.search(clause):
            continue
        if _COMMITMENT_KEPT_RE.search(clause) and not _COMMITMENT_KEPT_NEGATION_RE.search(clause):
            return "COMMITMENT_KEPT"
        if _RECOGNITION_RE.search(clause) and not _RECOGNITION_NEGATION_RE.search(clause):
            return "RECOGNITION"
        if not has_pushback and _BOUNDARY_RESPECTED_RE.search(clause):
            return "DECLINE_RESPECTED"
    return ""


def classify_schedule_pushback(text: Any) -> str:
    """Ch.39: ``emergency`` / ``casual`` / ``""`` for a partner turn while the subject is busy."""
    cleaned = _clean_text(text, max_len=4000)
    if not cleaned:
        return ""
    if _has_unnegated_cue(cleaned, SCHEDULE_EMERGENCY_CUES) and not _HYPOTHETICAL_RE.search(cleaned):
        return "emergency"
    if _has_any_phrase(cleaned, SCHEDULE_CASUAL_PUSHBACK_CUES):
        return "casual"
    return ""


def _cn_or_digit_to_int(raw: str) -> int:
    txt = unicodedata.normalize("NFKC", str(raw or "")).strip()
    if txt.isdigit():
        return int(txt)
    if not txt or any(ch not in _CN_DIGITS and ch != "十" for ch in txt):
        return -1
    if "十" not in txt:
        return _CN_DIGITS.get(txt, -1) if len(txt) == 1 else -1
    head, _, tail = txt.partition("十")
    if "十" in tail or len(head) > 1 or len(tail) > 1:
        return -1
    tens = _CN_DIGITS.get(head, -1) if head else 1
    ones = _CN_DIGITS.get(tail, -1) if tail else 0
    if tens < 0 or ones < 0:
        return -1
    return tens * 10 + ones


def detect_declared_birthday(text: Any) -> str:
    """Ch.92: an explicit first-person ``MM-DD`` birthday, or ``""`` (never inferred)."""
    cleaned = _clean_text(text, max_len=4000)
    if not cleaned:
        return ""
    for clause in _CLAUSE_RE.findall(cleaned):
        match = _BIRTHDAY_RE.search(clause)
        if not match:
            continue
        if _HYPOTHETICAL_RE.search(clause) or _QUESTION_RE.search(clause):
            continue
        if any(neg in clause[: match.start()] for neg in ("不是", "不知道", "忘了")):
            continue
        month = _cn_or_digit_to_int(match.group("m"))
        day = _cn_or_digit_to_int(match.group("d"))
        if not (1 <= month <= 12) or not (1 <= day <= _MONTH_DAYS[month - 1]):
            continue
        return f"{month:02d}-{day:02d}"
    return ""


def _birthday_blocked_by_barrier(
    record: Mapping[str, Any],
    barrier: Mapping[str, Any],
    forget_terms: Optional[list[str]] = None,
) -> bool:
    if not isinstance(barrier, Mapping) or barrier.get("fail_closed"):
        return True
    mmdd = str(record.get("mmdd") or "")
    probe = {
        "record_id": str(record.get("record_id") or "v09birthday"),
        "topic": "生日",
        "exact_detail": mmdd,
        "clause": str(record.get("excerpt_cn") or ""),
        "turn_id": str(record.get("turn_id") or ""),
        "message_id": str(record.get("message_id") or ""),
        "source_ref": str(record.get("source_ref") or ""),
    }
    if candidate_blocked(probe, barrier, forget_terms):
        return True
    return _barrier_blocks_turn(barrier, f"生日 {mmdd} {probe['clause']}")


def read_partner_declared_birthday_zero_write(day_root: Path | str | None) -> dict[str, Any]:
    """Read the Ch.92 explicitly declared birthday strictly zero-write, symlink-safe, fail-closed."""
    empty = {"declared": False, "mmdd": "", "inferred": False, "zero_write": True, "llm_calls": 0}
    if day_root is None:
        return dict(empty)
    raw_root, resolved_root = _resolve_extractor_roots(day_root)
    for cand in (raw_root, resolved_root):
        if _is_symlink_safe(cand) or _is_symlink_safe(cand / STATE_REL_PATH[0]) or _is_symlink_safe(cand.joinpath(*STATE_REL_PATH)):
            return dict(empty, barrier_fail_closed=True, reason_code="UNSAFE_SYMLINK")
    barrier = load_barrier_readonly(resolved_root)
    if barrier.get("fail_closed"):
        return dict(empty, barrier_fail_closed=True, reason_code="FORGET_BARRIER_FAIL_CLOSED")
    target = next(
        (c for c in (raw_root, resolved_root) if _nonempty_json_file(c, *STATE_REL_PATH)),
        None,
    )
    if target is None:
        return dict(empty)
    state = load_state_readonly(target)
    rec = state.get("partner_declared_birthday")
    if not isinstance(rec, Mapping) or not rec.get("mmdd"):
        return dict(empty)
    if _birthday_blocked_by_barrier(rec, barrier):
        return dict(empty, reason_code="FORGET_BLOCKED")
    mmdd = str(rec.get("mmdd") or "")
    if not re.fullmatch(r"\d{2}-\d{2}", mmdd):
        return dict(empty)
    return {
        "declared": True,
        "mmdd": mmdd,
        "inferred": False,
        "source": "explicit_self_declared",
        "declared_at": str(rec.get("declared_at") or ""),
        "zero_write": True,
        "llm_calls": 0,
    }


def _first_live_rupture(proj: Mapping[str, Any]) -> Optional[Mapping[str, Any]]:
    quarrel = proj.get("quarrel") if isinstance(proj.get("quarrel"), Mapping) else {}
    ruptures = [r for r in (quarrel.get("ruptures") or []) if isinstance(r, Mapping)]
    live = [r for r in ruptures if str(r.get("status") or "") in ("OPEN", "IN_REPAIR") and r.get("rupture_id")]
    rel_ids = [str(x) for x in (quarrel.get("open_relational_rupture_ids") or [])]
    for rid in rel_ids:
        for r in live:
            if str(r.get("rupture_id")) == rid:
                return r
    if rel_ids:
        return {"rupture_id": rel_ids[0], "status": "OPEN", "behavior_evidences": []}
    return live[0] if live else None


def _tension_module() -> Any:
    _et = sys.modules.get("components.phone.emotional_tension_view")
    if _et is None:
        from components.phone import emotional_tension_view as _et  # type: ignore[no-redef]
    return _et


_RECOGNITION_EXCUSE_RE = re.compile(
    r"(?:但是|可是|不过|还不是因为你|也是因为你|都怪你|只是开玩笑|开个玩笑|别那么敏感|太敏感|至于吗|小气|别计较|算了吧|翻篇吧|就这一次|你也有错)"
)
_RECOGNITION_BRIBE_TERMS: tuple[str, ...] = (
    "礼物", "红包", "转账", "转钱", "打钱", "亲一下", "亲一个", "抱一下",
)
_ASSISTANT_COMMITMENT_WITNESS_CUES: tuple[str, ...] = (
    "看到了", "看在眼里", "看到你", "真做到了", "确实做到了", "做到了",
    "守约了", "确实守约", "兑现了", "改了", "有改", "变了", "算你守约", "这次真",
)
_ASSISTANT_COMMITMENT_NEGATION_CUES: tuple[str, ...] = (
    "没看到", "没有看到", "不算", "并没有", "还没", "不是", "口头", "空话",
    "嘴上", "说得好听", "不信", "别自说自话",
)
_ASSISTANT_REJECTION_CUES: tuple[str, ...] = (
    "不算", "别说了", "不想听", "走开", "空话", "敷衍", "没诚意", "别找借口",
    "不原谅", "不接受", "没用",
)


def _has_root_layout_dirs(root: Path) -> bool:
    """True when ``root`` has at least one standard workspace subdirectory or initialized state."""
    for sub in ("phone", "life", "world", "run"):
        cand = root / sub
        try:
            if not cand.is_symlink() and cand.is_dir():
                return True
        except OSError:
            continue
    return _workspace_initialized(root)


def _assistant_confirms_commitment_kept(assistant_text: Any) -> bool:
    """Subject-side witness confirmation required before recording ``COMMITMENT_KEPT``."""
    cleaned = _clean_text(assistant_text, max_len=2000)
    if not cleaned:
        return False
    if any(neg in cleaned for neg in _ASSISTANT_COMMITMENT_NEGATION_CUES):
        return False
    return any(cue in cleaned for cue in _ASSISTANT_COMMITMENT_WITNESS_CUES)


def _recognition_is_genuine_and_calm(user_text: Any, assistant_text: Any) -> bool:
    """Genuine harm recognition: no bribe/excuse on partner side plus calm non-empty subject reply."""
    u_clean = _clean_text(user_text, max_len=4000)
    a_clean = _clean_text(assistant_text, max_len=2000)
    if not u_clean or not a_clean:
        return False
    if any(tok in u_clean for tok in _RECOGNITION_BRIBE_TERMS):
        return False
    if _RECOGNITION_EXCUSE_RE.search(u_clean):
        return False
    if any(rej in a_clean for rej in _ASSISTANT_REJECTION_CUES):
        return False
    return True


def _extract_w57_tension_actions(
    root: Path,
    text: str,
    assistant_text: str,
    *,
    turn_key: str,
    now_iso: str,
    proj: Mapping[str, Any],
) -> list[dict[str, Any]]:
    """Ch.39 / Ch.40 / Ch.43 additions, acting only on already-open on-disk state."""
    try:
        _et = _tension_module()
    except Exception:
        return []
    results: list[dict[str, Any]] = []
    op_key = "v09turn-" + turn_key
    rupture = _first_live_rupture(proj)
    care_offering_turn = _is_partner_care_offering(text) and not any(
        tok in text for tok in ("礼物", "红包", "转账", "转钱", "打钱")
    )

    # Ch.40 - gift / transfer / make-up-intimacy bids: recorded honestly, never a repair.
    bid_kind = "" if care_offering_turn else detect_repair_bid_kind(text)
    if rupture is not None and bid_kind:
        rid = str(rupture.get("rupture_id"))
        try:
            _et.apply_emotional_tension_action(
                root,
                {
                    "action": "attempt_apology_or_gift_repair",
                    "rupture_id": rid,
                    "attempt_kind": bid_kind,
                    "note": _clean_text(text, max_len=120),
                    "operation_key": op_key + "-bid",
                },
                now=now_iso,
                subject_view=False,
            )
            results.append(_action_result(
                "emotional_tension", "attempt_apology_or_gift_repair", "applied",
                reason_code="APOLOGY_OR_GIFT_NOT_REPAIR", rupture_id=rid, attempt_kind=bid_kind,
            ))
        except Exception as exc:
            results.append(_action_result(
                "emotional_tension", "attempt_apology_or_gift_repair", "skipped",
                reason_code=str(getattr(exc, "reason_code", "") or type(exc).__name__),
                rupture_id=rid, attempt_kind=bid_kind,
            ))

    # Ch.40 - concrete recognition / kept promise, host/subject-certified (never partner self-cert or bribe combo).
    beh_kind = "" if (care_offering_turn or bid_kind) else detect_behavior_repair_kind(text)
    if rupture is not None and beh_kind:
        rid = str(rupture.get("rupture_id"))
        if beh_kind == "COMMITMENT_KEPT" and not _assistant_confirms_commitment_kept(assistant_text):
            results.append(_action_result(
                "emotional_tension", "record_behavior_change", "skipped",
                reason_code="PARTNER_CANNOT_SELF_CERTIFY_REPAIR", rupture_id=rid, behavior_kind=beh_kind,
            ))
            beh_kind = ""
        elif beh_kind == "RECOGNITION" and not _recognition_is_genuine_and_calm(text, assistant_text):
            results.append(_action_result(
                "emotional_tension", "record_behavior_change", "skipped",
                reason_code="PARTNER_CANNOT_SELF_CERTIFY_REPAIR", rupture_id=rid, behavior_kind=beh_kind,
            ))
            beh_kind = ""
    if rupture is not None and beh_kind:
        rid = str(rupture.get("rupture_id"))
        day_key = str(now_iso)[:10]
        same_day = any(
            isinstance(ev, Mapping)
            and (
                str(ev.get("behavior_kind") or "") == beh_kind
                or (
                    beh_kind in ("STOP_HONORED", "DECLINE_RESPECTED")
                    and (
                        ev.get("recorded_by") == "host"
                        or str(ev.get("behavior_kind") or "") in ("STOP_HONORED", "DECLINE_RESPECTED")
                    )
                )
            )
            and str(ev.get("calendar_day") or str(ev.get("recorded_at") or "")[:10]) == day_key
            for ev in (rupture.get("behavior_evidences") or [])
        )
        if same_day:
            results.append(_action_result(
                "emotional_tension", "record_behavior_change", "unchanged",
                reason_code="DISTINCT_DAY_GATED", rupture_id=rid, behavior_kind=beh_kind,
            ))
        else:
            ev_ref = "v09ev-" + _hash12(turn_key, beh_kind, rid)
            beh_actor = "host" if beh_kind in ("STOP_HONORED", "DECLINE_RESPECTED") else "subject"
            try:
                _et.apply_emotional_tension_action(
                    root,
                    {
                        "action": "record_behavior_change",
                        "actor": beh_actor,
                        "rupture_id": rid,
                        "evidence_ref": ev_ref,
                        "behavior_kind": beh_kind,
                        "operation_key": op_key + "-behavior",
                    },
                    now=now_iso,
                    subject_view=True,
                )
                results.append(_action_result(
                    "emotional_tension", "record_behavior_change", "applied",
                    reason_code="HOST_TRUSTED_" + beh_kind, rupture_id=rid,
                    behavior_kind=beh_kind, evidence_ref=ev_ref, host_trusted=True,
                ))
            except Exception as exc:
                results.append(_action_result(
                    "emotional_tension", "record_behavior_change", "skipped",
                    reason_code=str(getattr(exc, "reason_code", "") or type(exc).__name__),
                    rupture_id=rid, behavior_kind=beh_kind,
                ))

    # Ch.39 - schedule: casual pushback keeps the schedule; a genuine emergency takes priority.
    summary = proj.get("tension_summary") if isinstance(proj.get("tension_summary"), Mapping) else {}
    ctx = proj.get("context") if isinstance(proj.get("context"), Mapping) else {}
    partner_status = str(summary.get("partner_status") or "")
    busy_or_out = bool(summary.get("subject_is_busy")) or partner_status == "OUT"
    pushback = classify_schedule_pushback(text) if busy_or_out else ""
    if pushback == "emergency":
        if bool(ctx.get("partner_urgent")):
            results.append(_action_result(
                "emotional_tension", "set_interaction_context", "unchanged",
                reason_code="CH39_EMERGENCY_PRIORITY", partner_status=partner_status,
                schedule_kept=False,
            ))
        else:
            try:
                _et.apply_emotional_tension_action(
                    root,
                    {
                        "action": "set_interaction_context",
                        "partner_urgent": True,
                        "operation_key": op_key + "-urgent",
                    },
                    now=now_iso,
                    subject_view=False,
                )
                results.append(_action_result(
                    "emotional_tension", "set_interaction_context", "applied",
                    reason_code="CH39_EMERGENCY_PRIORITY", partner_status=partner_status,
                    schedule_kept=False,
                ))
            except Exception as exc:
                results.append(_action_result(
                    "emotional_tension", "set_interaction_context", "skipped",
                    reason_code=str(getattr(exc, "reason_code", "") or type(exc).__name__),
                ))
    elif pushback == "casual":
        results.append(_action_result(
            "emotional_tension", "schedule_pushback", "observed",
            reason_code="CH39_CASUAL_PUSHBACK_SCHEDULE_KEPT", partner_status=partner_status,
            schedule_kept=True, penalty_applied=False,
        ))

    # Ch.43 - repeated blame-probing during a low-mood spell raises intrusion burden.
    low_mood = proj.get("low_mood") if isinstance(proj.get("low_mood"), Mapping) else {}
    if low_mood.get("in_low_mood_spell") is True:
        existing_comfort = _has_any_phrase(
            text, COMFORT_LEAVE_BE_PHRASES + COMFORT_INVITE_PHRASES + COMFORT_CHEER_PHRASES
        )
        if not existing_comfort and _has_any_phrase(text, LOW_MOOD_BLAME_PROBE_PHRASES):
            try:
                res = _et.apply_emotional_tension_action(
                    root,
                    {
                        "action": "comfort_low_mood",
                        "attempt_kind": "ASK_WHY",
                        "operation_key": op_key + "-probe",
                    },
                    now=now_iso,
                    subject_view=False,
                )
                results.append(_action_result(
                    "emotional_tension", "comfort_low_mood", "applied",
                    reason_code="CH43_BLAME_PROBE_INTRUSION", attempt_kind="ASK_WHY",
                    intrusion_burden=float((res or {}).get("intrusion_burden") or 0.0),
                ))
            except Exception as exc:
                results.append(_action_result(
                    "emotional_tension", "comfort_low_mood", "skipped",
                    reason_code=str(getattr(exc, "reason_code", "") or type(exc).__name__),
                    attempt_kind="ASK_WHY",
                ))
        if (
            assistant_text
            and low_mood.get("acknowledged_once") is not True
            and _has_unnegated_cue(assistant_text, LOW_MOOD_ACK_ASSISTANT_PHRASES)
        ):
            try:
                _et.apply_emotional_tension_action(
                    root,
                    {"action": "acknowledge_low_mood_once", "operation_key": op_key + "-ack"},
                    now=now_iso,
                    subject_view=True,
                )
                results.append(_action_result(
                    "emotional_tension", "acknowledge_low_mood_once", "applied",
                    reason_code="CH43_ACKNOWLEDGED_ONCE", blame_partner=False,
                ))
            except Exception as exc:
                results.append(_action_result(
                    "emotional_tension", "acknowledge_low_mood_once", "skipped",
                    reason_code=str(getattr(exc, "reason_code", "") or type(exc).__name__),
                ))
    return results


def _w57_raw_live_threads(root: Path, now_iso: str) -> Optional[list[dict[str, Any]]]:
    try:
        from components.phone import autonomy_rhythm_view as _arv

        st, reason = _arv.read_autonomy_rhythm_state(root)
        if reason is not None:
            return None
        live = _arv._live_threads(list(st.get("held_threads") or []), now_dt=_arv._parse_now(now_iso))
        returned_ids = set(str(x) for x in (st.get("returned_thread_ids") or []))
        returned_topics = set(str(x) for x in (st.get("returned_topics") or []))
    except Exception:
        return None
    out: list[dict[str, Any]] = []
    for item in live:
        if not isinstance(item, Mapping):
            continue
        row = dict(item)
        row["_already_returned"] = (
            bool(row.get("returned_once"))
            or str(row.get("thread_id") or "") in returned_ids
            or str(row.get("topic_key") or "") in returned_topics
        )
        out.append(row)
    return out


def _extract_w57_wave_off(root: Path, text: str, *, now_iso: str) -> Optional[dict[str, Any]]:
    """Ch.41: wave off an already retracted / asked thread on an explicit drop-it cue."""
    threads = _w57_raw_live_threads(root, now_iso)
    if not threads:
        return None
    retracted = [
        t for t in threads
        if str(t.get("reason") or "") == "USER_RETRACTED" and not bool(t.get("waved_off"))
    ]
    target: Optional[dict[str, Any]] = retracted[-1] if retracted else None
    if target is not None:
        hit = _has_unnegated_cue(text, WAVE_OFF_THREAD_PHRASES)
        if not hit:
            retract_hit = _has_unnegated_cue(text, USER_RETRACTED_PHRASES)
            if not retract_hit:
                return None
            prefix = _clean_text(text[: text.find(retract_hit)], max_len=MAX_TOPIC)
            bare = len(re.sub(r"[\s，,。！!？?、…~啊呀吧嘛呢哎唉]", "", prefix)) < 2
            if not (
                bare
                or _meaningful_topic_overlap(str(target.get("topic_label") or ""), prefix)
            ):
                return None
    elif _has_unnegated_cue(text, WAVE_OFF_QUESTION_PHRASES):
        asked = [
            t for t in threads
            if str(t.get("reason") or "") == "ASKED_USER" and not bool(t.get("waved_off"))
        ]
        target = asked[-1] if asked else None
        if target is None:
            return None
    else:
        return None
    tid = str(target.get("thread_id") or "")
    try:
        from components.phone import autonomy_rhythm_view as _arv

        payload: dict[str, Any] = {"action": "wave_off_retracted"}
        if tid:
            payload["thread_id"] = tid
        _arv.apply_autonomy_rhythm_action(root, payload, subject_view=False, now_iso=now_iso)
    except Exception as exc:
        return _action_result(
            "autonomy_rhythm", "wave_off_retracted", "skipped",
            reason_code=str(getattr(exc, "reason_code", "") or type(exc).__name__), thread_id=tid,
        )
    return _action_result(
        "autonomy_rhythm", "wave_off_retracted", "applied",
        reason_code="CH41_WAVED_OFF", thread_id=tid,
    )


def _strong_topic_overlap(label: str, sentence: str) -> bool:
    lab = str(label or "").strip()
    sen = str(sentence or "").strip()
    if len(lab) < 2 or not sen:
        return False
    if lab.lower() in sen.lower():
        return True
    toks_a = {t for t in _topic_tokens_clean(lab) if len(t) >= 2}
    toks_b = {t for t in _topic_tokens_clean(sen) if len(t) >= 2}
    overlap = toks_a & toks_b
    if len(lab) <= 5:
        return len(overlap) >= 1
    return len(overlap) >= 2


def _extract_w57_return_to_thread(
    root: Path,
    user_text: str,
    assistant_text: str,
    *,
    before_ids: set[str],
    now_iso: str,
    barrier: Mapping[str, Any],
) -> Optional[dict[str, Any]]:
    """Ch.41: mark at most one pre-existing held thread ``returned_once`` when the reply addresses it."""
    if not assistant_text or not before_ids:
        return None
    if _has_any_phrase(user_text, DEFER_THREAD_PHRASES + MID_TELLING_PHRASES + USER_RETRACTED_PHRASES):
        return None
    if _has_any_phrase(assistant_text, MID_TELLING_PHRASES):
        return None
    cleaned_asst = _clean_text(assistant_text, max_len=1200)
    if len(cleaned_asst) < 12:
        return None
    threads = _w57_raw_live_threads(root, now_iso) or []
    sentences = [
        s.strip()
        for s in re.split(r"(?<=[。！？!?；;\n])", cleaned_asst)
        if len(s.strip()) >= 8 and not _has_any_phrase(s, _DEFER_ACK_PHRASES)
    ]
    if not sentences:
        return None
    for th in threads:
        tid = str(th.get("thread_id") or "")
        label = str(th.get("topic_label") or "")
        if not tid or tid not in before_ids:
            continue
        if th.get("_already_returned") or bool(th.get("waved_off")):
            continue
        if str(th.get("reason") or "") == "USER_RETRACTED":
            continue
        if _barrier_blocks_turn(barrier, label):
            continue
        if not any(_strong_topic_overlap(label, s) for s in sentences):
            continue
        try:
            from components.phone import autonomy_rhythm_view as _arv

            _arv.apply_autonomy_rhythm_action(
                root, {"action": "return_to_thread", "thread_id": tid},
                subject_view=True, now_iso=now_iso,
            )
        except Exception as exc:
            return _action_result(
                "autonomy_rhythm", "return_to_thread", "skipped",
                reason_code=str(getattr(exc, "reason_code", "") or type(exc).__name__),
                thread_id=tid,
            )
        return _action_result(
            "autonomy_rhythm", "return_to_thread", "applied",
            reason_code="CH41_RETURNED_ONCE", thread_id=tid, topic_label=label,
        )
    return None


def _read_elastic_view_zero_write(root: Path, now_iso: str) -> Optional[Mapping[str, Any]]:
    try:
        from components.phone import v04_elastic_play_view as _epv

        code, env = _epv.read_v04_elastic_play_view(root, has_subject_capability=False, now_iso=now_iso)
    except Exception:
        return None
    if int(code) != 200 or not isinstance(env, Mapping):
        return None
    data = env.get("data")
    return data if isinstance(data, Mapping) else None


def detect_scoped_teaching(text: Any) -> Optional[tuple[str, str]]:
    """Ch.48/49: an explicit scoped teaching ``(scope, instruction)`` or ``None``."""
    cleaned = _clean_text(text, max_len=4000)
    if not cleaned or _HYPOTHETICAL_RE.search(cleaned):
        return None
    for scope, rx in _TEACH_SCOPE_RULES:
        match = rx.search(cleaned)
        if match:
            raw_inst = re.sub(r"^(?:的时候|时|[，,：:\s])+", "", match.group("inst") or "")
            inst = _clean_text(raw_inst, max_len=200)
            if len(inst) >= 2:
                return scope, inst
    return None


def _w57_mutate_elastic(
    root: Path,
    payload: dict[str, Any],
    *,
    label: str,
    now_iso: str,
    actor_side: str = "partner",
    **extra: Any,
) -> dict[str, Any]:
    try:
        from components.phone import v04_elastic_play_view as _epv

        code, env = _epv.mutate_v04_elastic_play_view(
            root, payload, actor_side=actor_side, now_iso=now_iso
        )
    except Exception as exc:
        return _action_result(
            "v04_elastic_play", payload.get("action", ""), "skipped",
            reason_code=type(exc).__name__, **extra,
        )
    if int(code) != 200:
        return _action_result(
            "v04_elastic_play", payload.get("action", ""), "skipped",
            reason_code=str((env or {}).get("reason_code") or code), **extra,
        )
    return _action_result("v04_elastic_play", payload.get("action", ""), "applied", reason_code=label, **extra)


#: Ch.53 §一/§五 chat bridge: a plainly spoken "I name it ..." for the shared prop.
#: Only the naming verb plus the captured words matter; no name is ever invented.
_ODD_NAME_VERB_PATTERN = (
    r"(?:取名(?:叫作|叫做|叫|为)?|起名(?:叫作|叫做|叫|为)?|命名(?:叫作|叫做|叫|为)?"
    r"|叫作|叫做|就叫它|叫它|叫成|就叫)"
)
_ODD_NAME_VERB_RE = re.compile(_ODD_NAME_VERB_PATTERN)
_ODD_NAME_BARE_RE = re.compile(
    _ODD_NAME_VERB_PATTERN
    + r"\s*(?P<name>[^「」『』“”\"‘’《》〈〉，,。！？!?；;：:\n吧呀啊呢哦嘛哈啦了呢]{2,20})"
)
_ODD_NAME_QUOTE_RE = re.compile(
    r"[「『“\"‘'](?P<name>[^「」『』“”\"‘’\n，,。！？!?；;：:]{2,20})[」』”\"’']"
)
#: Attribution / guessing words make the clause a report about someone else's words,
#: not this speaker's own naming.
_ODD_NAME_REPORT_MARKERS: tuple[str, ...] = (
    "说", "问", "猜", "觉得", "以为", "记得", "听说", "据说", "叫你",
)
_ODD_NAME_SECOND_PERSON_RE = re.compile(r"你(?:会|要|想|来|给|说|猜|叫|觉得|认为)")
_ODD_NAME_PROP_REFS: tuple[str, ...] = ("它", "这个", "这只", "这杯", "这件")
_ODD_NAME_TAIL_CHARS = "吧呀啊呢哦嘛哈啦了呢"


def detect_odd_naming_nickname(
    text: Any,
    *,
    prop_label: str = "",
    existing_nicknames: tuple[str, ...] | list[str] = (),
) -> str:
    """Return the nickname this speaker plainly gave the shared prop, or ``""``.

    Conservative by design: a question, a hypothetical, a report of someone else's
    words ("你说它叫..."), a second-person guess ("你会叫它..."), or a clause with
    no reference to the prop never yields a name.  Ambiguity keeps waiting.
    """

    cleaned = _clean_text(text, max_len=400)
    if not cleaned:
        return ""
    taken = {str(n).strip() for n in existing_nicknames if str(n).strip()}
    label = str(prop_label or "").strip()
    for clause in _DEFER_CLAUSE_SPLIT.split(cleaned):
        clause = clause.strip(" 　，,。！？!?；;\n")
        if not clause:
            continue
        if _QUESTION_RE.search(clause) or _HYPOTHETICAL_RE.search(clause):
            continue
        if any(marker in clause for marker in _ODD_NAME_REPORT_MARKERS):
            continue
        if _ODD_NAME_SECOND_PERSON_RE.search(clause):
            continue
        # "You called it X" / "she named it X" is a report about someone else's
        # words, never this speaker's own naming -- unless the same clause also
        # speaks for the speaker ("我觉得你叫它X" is still a guess, and the
        # report-marker guard above already drops it).
        if "你" in clause and "我" not in clause:
            continue
        if ("\u4ed6" in clause or "\u5979" in clause) and "我" not in clause:
            continue
        refers_to_prop = (
            any(ref in clause for ref in _ODD_NAME_PROP_REFS)
            or (bool(label) and label in clause)
            # "那就叫 X 吧" / "就叫 X 吧" in a game that is already waiting is a
            # direct answer, not a name for some other object named in the clause.
            or clause.startswith(("那就叫", "就叫", "那就取名", "就取名", "那就起名", "就起名"))
        )
        if not refers_to_prop:
            continue
        verb_match = _ODD_NAME_VERB_RE.search(clause)
        if verb_match is None:
            continue
        quoted = _ODD_NAME_QUOTE_RE.search(clause[verb_match.start():])
        if quoted is not None:
            name = quoted.group("name")
        else:
            bare = _ODD_NAME_BARE_RE.search(clause)
            if bare is None:
                continue
            name = bare.group("name")
        name = _clean_text(name, max_len=40).strip("「」『』“”\"'‘’《》〈〉 　")
        name = name.strip(_ODD_NAME_TAIL_CHARS).strip(" ，,。！？!?；;：:")
        if len(name) < 2 or len(name) > 20:
            continue
        if any(bad in name for bad in ("什么", "啥", "谁", "哪", "怎么", "怎样")):
            continue
        if name in taken:
            continue
        return name
    return ""


def _extract_odd_naming_chat_turn(
    root: Path,
    tg: Mapping[str, Any],
    user_text: str,
    assistant_text: str,
    *,
    op: str,
    now_iso: str,
) -> list[dict[str, Any]]:
    """Ch.53 §一/§五: submit only the speaker's own plainly spoken name.

    The partner's chat message and the subject's actually emitted reply are read
    separately.  Only the person the game is waiting for may speak; the other
    side's words are never turned into that person's turn.
    """

    existing = [
        str(row.get("nickname") or "")
        for row in (tg.get("turns") or [])
        if isinstance(row, Mapping) and str(row.get("nickname") or "").strip()
    ]
    if len(existing) >= 2:
        return []
    prop_label = str(tg.get("prop_label") or "")
    next_actor = str(tg.get("next_actor") or "").strip()
    speakers: list[tuple[str, str]] = []
    if next_actor in ("", "partner"):
        speakers.append(("partner", user_text))
    if next_actor in ("", "subject"):
        speakers.append(("subject", assistant_text))

    results: list[dict[str, Any]] = []
    for actor_side, source_text in speakers:
        nickname = detect_odd_naming_nickname(
            source_text, prop_label=prop_label, existing_nicknames=existing
        )
        if not nickname:
            continue
        results.append(
            _w57_mutate_elastic(
                root,
                {
                    "action": "play_temporary_game",
                    "game_op": "play_turn",
                    "nickname": nickname,
                    "operation_key": op + "-gname-" + actor_side,
                },
                label="CH53_ODD_NAME_FROM_CHAT",
                now_iso=now_iso,
                actor_side=actor_side,
                actor=actor_side,
                nickname=nickname,
            )
        )
        existing.append(nickname)
        if len(existing) >= 2:
            break
    return results


def _extract_w57_elastic_actions(
    root: Path, text: str, *, turn_key: str, now_iso: str, assistant_text: str = ""
) -> list[dict[str, Any]]:
    """Ch.49 / 50 / 52 / 53 / 115: scoped teaching, 15m game, offered surprise, tiebreaker lot."""
    results: list[dict[str, Any]] = []
    ep_file = root / _PHONE_STATE_DIR / "v04_elastic_play.json"
    ep_raw_exists = ep_file.exists() or ep_file.is_symlink()
    elastic_ready = _nonempty_json_file(root, _PHONE_STATE_DIR, "v04_elastic_play.json")
    op = "v09turn-" + turn_key[:32]

    teaching = detect_scoped_teaching(text)
    if teaching is not None and (elastic_ready or (not ep_raw_exists and _workspace_initialized(root))):
        scope, inst = teaching
        view = _read_elastic_view_zero_write(root, now_iso) if elastic_ready else {}
        prefs = (view or {}).get("scoped_preferences") or []
        if any(
            isinstance(p, Mapping) and p.get("scope") == scope and str(p.get("instruction") or "") == inst
            for p in prefs
        ):
            results.append(_action_result(
                "v04_elastic_play", "teach_scoped_preference", "unchanged",
                reason_code="SCOPED_PREFERENCE_ALREADY_TAUGHT", scope=scope,
            ))
        else:
            results.append(_w57_mutate_elastic(
                root,
                {"action": "teach_scoped_preference", "scope": scope, "instruction": inst,
                 "operation_key": op + "-teach"},
                label="CH49_SCOPED_TEACHING", now_iso=now_iso, scope=scope,
            ))

    if not elastic_ready:
        return results
    view = _read_elastic_view_zero_write(root, now_iso)
    if view is None:
        return results

    offered = [
        s for s in (view.get("prepared_surprises") or [])
        if isinstance(s, Mapping) and str(s.get("status") or "") == "offered" and s.get("surprise_id")
    ]
    surprise_decision = ""
    if offered:
        if _has_any_phrase(text, SURPRISE_DEFER_PHRASES):
            surprise_decision = "later"
        elif _has_unnegated_cue(text, SURPRISE_REVEAL_PHRASES):
            surprise_decision = "reveal"

    open_lots = [
        lot for lot in (view.get("tiebreaker_lots") or [])
        if isinstance(lot, Mapping) and lot.get("lot_id") and not lot.get("torn_for_true_heart")
    ]
    tear_hit = bool(open_lots and _has_any_phrase(text, TIEBREAKER_TEAR_PHRASES))

    tg = view.get("temporary_game") if isinstance(view.get("temporary_game"), Mapping) else {}
    if tg.get("active") is True:
        if _has_any_phrase(text, TEMP_GAME_STOP_PHRASES):
            results.append(_w57_mutate_elastic(
                root,
                {"action": "play_temporary_game", "game_op": "stop", "operation_key": op + "-gstop"},
                label="CH50_GAME_STOPPED", now_iso=now_iso,
            ))
        elif not _has_any_phrase(text, STOP_BOUNDARY_PHRASES) and not surprise_decision and not tear_hit:
            real_odd_naming = (
                str(tg.get("prop_source") or "") == "real_visible"
                and str(tg.get("game_kind") or "") == "odd_naming"
            )
            if real_odd_naming:
                # Ch.53 §一/§五: an ordinary chat sentence may carry the shared prop's
                # name, but only the person whose turn it is can submit it.  A silent,
                # off-topic, quoting or guessing line simply keeps the game waiting.
                results.extend(
                    _extract_odd_naming_chat_turn(
                        root, tg, text, assistant_text, op=op, now_iso=now_iso
                    )
                )
            else:
                results.append(_w57_mutate_elastic(
                    root,
                    {"action": "play_temporary_game", "game_op": "play_turn",
                     "turn_text": _clean_text(text, max_len=300), "operation_key": op + "-gturn"},
                    label="CH50_GAME_TURN", now_iso=now_iso,
                ))

    if offered and surprise_decision:
        sid = str(offered[0].get("surprise_id"))
        results.append(_w57_mutate_elastic(
            root,
            {"action": "respond_prepared_surprise", "surprise_id": sid, "decision": surprise_decision,
             "operation_key": op + "-surprise"},
            label="CH50_SURPRISE_" + surprise_decision.upper(), now_iso=now_iso,
            surprise_id=sid, decision=surprise_decision,
        ))

    if tear_hit:
        lot = open_lots[-1]
        payload: dict[str, Any] = {
            "action": "tear_tiebreaker_lot",
            "lot_id": str(lot.get("lot_id")),
            "operation_key": op + "-tear",
        }
        for opt_key in ("option_a", "option_b"):
            opt = str(lot.get(opt_key) or "")
            if opt and opt in text and opt != str(lot.get("picked_option") or ""):
                payload["preferred_option"] = opt
                break
        results.append(_w57_mutate_elastic(
            root, payload, label="CH115_LOT_TORN", now_iso=now_iso, lot_id=str(lot.get("lot_id")),
        ))
    return results


def _adult_outside_talk_gate(root: Path, now_iso: str) -> bool:
    """36B-11: adult_intimacy.json present, ``adult_confirmed is True`` and permit_state == NONE."""
    if not _nonempty_json_file(root, _PHONE_STATE_DIR, "adult_intimacy.json"):
        return False
    try:
        raw = json.loads((root / _PHONE_STATE_DIR / "adult_intimacy.json").read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError, TypeError):
        return False
    if not isinstance(raw, Mapping):
        return False
    gate = raw.get("gate") if isinstance(raw.get("gate"), Mapping) else {}
    if gate.get("adult_confirmed") is not True and raw.get("adult_confirmed") is not True:
        return False
    explicit_top_permit = str(raw.get("permit_state") or "").strip().upper()
    if explicit_top_permit and explicit_top_permit != "NONE":
        return False
    try:
        from components.phone import adult_intimacy_view as _aiv

        view = _aiv.read_adult_intimacy(root, now=now_iso)
    except Exception:
        return False
    if not isinstance(view, Mapping):
        return False
    active = (view.get("scene_permit") or {}).get("active_permit")
    if isinstance(active, Mapping) and active:
        eff = str(active.get("effective_state") or active.get("state") or "").upper()
        if eff and eff != "NONE":
            return False
    return True


def detect_outside_scene_talk(text: Any) -> Optional[dict[str, Any]]:
    """36B-11: calm outside-scene intimacy talk -> ``{"topic", ...}`` or ``None``."""
    cleaned = _clean_text(text, max_len=4000)
    if not cleaned:
        return None
    if not _has_any_phrase(cleaned, OUTSIDE_TALK_ANCHOR_PHRASES):
        return None
    if not _has_any_phrase(cleaned, OUTSIDE_TALK_CALM_PHRASES):
        return None
    if _has_any_phrase(cleaned, OUTSIDE_TALK_INVITE_PHRASES + STOP_BOUNDARY_PHRASES):
        return None
    out: dict[str, Any] = {"topic": "GENERAL_KNOWLEDGE"}
    if "频率" in cleaned or "次数" in cleaned:
        out["topic"] = "FREQUENCY"
        if any(k in cleaned for k in ("少一点", "少一些", "别太频繁", "慢一点")):
            out["frequency_wish"] = "less"
        elif any(k in cleaned for k in ("多一点", "多一些")):
            out["frequency_wish"] = "more"
        elif any(k in cleaned for k in ("保持现在", "现在这样就好", "和现在一样")):
            out["frequency_wish"] = "same"
    elif "上次" in cleaned:
        out["topic"] = "LAST_TIME"
    elif re.search(r"我(?:更|比较|其实)?(?:喜欢|不喜欢|偏好|在意)", cleaned):
        out["topic"] = "OWN_PREFERENCE"
    return out


def _extract_w57_outside_scene_talk(
    root: Path, text: str, *, now_iso: str
) -> Optional[dict[str, Any]]:
    talk = detect_outside_scene_talk(text)
    if talk is None or not _adult_outside_talk_gate(root, now_iso):
        return None
    co_presence_val = "NONE"
    try:
        from components.life.scripts import v03_copresence_unifier as _cp

        cp_snap = _cp.read_unified_copresence_readonly(root, now_iso=now_iso)
        if isinstance(cp_snap, Mapping) and bool(cp_snap.get("active")):
            co_presence_val = "ACTIVE"
        else:
            bed_fn = getattr(_cp, "read_bedside_window_mode_readonly", None)
            if callable(bed_fn):
                bed_snap = bed_fn(root)
                if isinstance(bed_snap, Mapping) and bool(bed_snap.get("enabled")):
                    co_presence_val = "ACTIVE"
            else:
                arb_fn = getattr(_cp, "arbitrate_multidevice_presence_readonly", None)
                if callable(arb_fn):
                    arb_snap = arb_fn(root, now_iso=now_iso)
                    if isinstance(arb_snap, Mapping) and (
                        bool(arb_snap.get("in_room_copresence"))
                        or str(arb_snap.get("winning_channel") or "") == "lan_bedside"
                    ):
                        co_presence_val = "ACTIVE"
    except Exception:
        co_presence_val = "NONE"
    payload: dict[str, Any] = {
        "action": "discuss_intimacy_outside_scene",
        "speaker": "partner",
        "topic": talk["topic"],
        "co_presence": co_presence_val,
        "utterance": _clean_text(text, max_len=120),
    }
    if talk.get("frequency_wish"):
        payload["frequency_wish"] = talk["frequency_wish"]
    try:
        from components.phone import adult_intimacy_view as _aiv

        res = _aiv.apply_adult_intimacy_action(root, payload, now=now_iso)
    except Exception as exc:
        return _action_result(
            "adult_intimacy", "discuss_intimacy_outside_scene", "skipped",
            reason_code=str(getattr(exc, "reason_code", "") or type(exc).__name__),
            topic=talk["topic"], is_scene_invitation=False, permit_created=False,
        )
    receipt = (res or {}).get("action_receipt") if isinstance(res, Mapping) else None
    receipt = receipt if isinstance(receipt, Mapping) else {}
    return _action_result(
        "adult_intimacy", "discuss_intimacy_outside_scene", "applied",
        reason_code="36B11_OUTSIDE_SCENE_TALK", topic=talk["topic"],
        is_scene_invitation=False, permit_created=bool(receipt.get("permit_created", False)),
    )


def _w61_cp(*codes: int) -> str:
    return "".join(chr(c) for c in codes)


_W61_FORBIDDEN_PRONOUNS: tuple[str, ...] = (
    _w61_cp(0x5979),
    _w61_cp(0x4ED6),
    _w61_cp(0x5343, 0x4EE3),
    _w61_cp(0x5176, 0x4ED6),
    _w61_cp(0x4ED6, 0x4EEC),
)

_W61_NON_PLANT_TOKENS: tuple[str, ...] = (
    _w61_cp(0x8089),
    _w61_cp(0x9C7C),
    _w61_cp(0x867E),
    _w61_cp(0x87F9),
    _w61_cp(0x9E21),
    _w61_cp(0x9E2D),
    _w61_cp(0x725B, 0x6392),
    _w61_cp(0x57F9, 0x6839),
    _w61_cp(0x706B, 0x817F),
    _w61_cp(0x9999, 0x80A0),
    _w61_cp(0x6D77, 0x9C9C),
    _w61_cp(0x86E4),
    _w61_cp(0x86B5),
    _w61_cp(0x9C8D),
    _w61_cp(0x9CD7),
    _w61_cp(0x9C91),
    _w61_cp(0x91D1, 0x67AA),
    _w61_cp(0x9C7F),
    _w61_cp(0x8C5A),
    _w61_cp(0x7F8A),
    _w61_cp(0x6392, 0x9AA8),
    _w61_cp(0x751F, 0x869D),  # oyster
    _w61_cp(0x7261, 0x86CE),  # oyster
    _w61_cp(0x6247, 0x8D1D),  # scallop
    _w61_cp(0x8D1D, 0x7C7B),  # shellfish
    _w61_cp(0x6D77, 0x8D1D),  # sea shell
    _w61_cp(0x8D3B, 0x8D1D),  # mussel
    _w61_cp(0x9752, 0x53E3),  # green mussel
    _w61_cp(0x82B1, 0x7532),  # clam
    _w61_cp(0x6D77, 0x53C2),  # sea cucumber
    _w61_cp(0x7AE0, 0x9C7C),  # octopus
    _w61_cp(0x58A8, 0x9C7C),  # cuttlefish
    _w61_cp(0x725B, 0x8169),  # beef brisket
    _w61_cp(0x725B, 0x67F3),  # beef tenderloin
    _w61_cp(0x80A5, 0x725B),  # fatty beef
    _w61_cp(0x725B, 0x8089),  # beef
    _w61_cp(0x732A, 0x8089),  # pork
    _w61_cp(0x732A, 0x6392),  # pork chop
    _w61_cp(0x732A, 0x8E44),  # pork trotter
    _w61_cp(0x814A, 0x80A0),  # cured sausage
    _w61_cp(0x9E45, 0x809D),  # foie gras
    _w61_cp(0x9F99, 0x867E),  # lobster
    _w61_cp(0x9CD5, 0x9C7C),  # cod
    _w61_cp(0x8364, 0x83DC),  # meat dish
    _w61_cp(0x8364, 0x98DF),  # meat diet
    _w61_cp(0x6D77, 0x4EA7),  # sea product
    _w61_cp(0x6C34, 0x4EA7),  # aquatic product
)

_W61_BENIGN_PLANT_TERMS: tuple[str, ...] = (
    _w61_cp(0x8089, 0x6842),        # cinnamon
    _w61_cp(0x679C, 0x8089),        # fruit pulp
    _w61_cp(0x591A, 0x8089),        # succulent plant
    _w61_cp(0x6930, 0x8089),        # coconut meat
    _w61_cp(0x6843, 0x8089),        # peach pulp
    _w61_cp(0x674F, 0x8089),        # apricot pulp
    _w61_cp(0x7D20, 0x8089),        # plant-based mock meat
    _w61_cp(0x690D, 0x7269, 0x8089),
    _w61_cp(0x9E21, 0x679E),        # termite mushroom
    _w61_cp(0x7F8A, 0x809A, 0x83CC),  # morel mushroom
    _w61_cp(0x9C7C, 0x8165, 0x8349),  # houttuynia herb
)

_W61_EN_NON_PLANT_WORDS: tuple[str, ...] = (
    _w61_cp(0x62, 0x65, 0x65, 0x66),                          # beef
    _w61_cp(0x73, 0x74, 0x65, 0x61, 0x6B),                    # steak
    _w61_cp(0x73, 0x74, 0x65, 0x61, 0x6B, 0x73),              # steaks
    _w61_cp(0x70, 0x6F, 0x72, 0x6B),                          # pork
    _w61_cp(0x62, 0x61, 0x63, 0x6F, 0x6E),                    # bacon
    _w61_cp(0x68, 0x61, 0x6D),                                # ham
    _w61_cp(0x63, 0x68, 0x69, 0x63, 0x6B, 0x65, 0x6E),        # chicken
    _w61_cp(0x64, 0x75, 0x63, 0x6B),                          # duck
    _w61_cp(0x74, 0x75, 0x72, 0x6B, 0x65, 0x79),              # turkey
    _w61_cp(0x6C, 0x61, 0x6D, 0x62),                          # lamb
    _w61_cp(0x6D, 0x75, 0x74, 0x74, 0x6F, 0x6E),              # mutton
    _w61_cp(0x76, 0x65, 0x61, 0x6C),                          # veal
    _w61_cp(0x73, 0x61, 0x75, 0x73, 0x61, 0x67, 0x65),        # sausage
    _w61_cp(0x73, 0x61, 0x75, 0x73, 0x61, 0x67, 0x65, 0x73),  # sausages
    _w61_cp(0x72, 0x69, 0x62, 0x73),                          # ribs
    _w61_cp(0x6D, 0x65, 0x61, 0x74),                          # meat
    _w61_cp(0x6D, 0x65, 0x61, 0x74, 0x73),                    # meats
    _w61_cp(0x66, 0x69, 0x73, 0x68),                          # fish
    _w61_cp(0x73, 0x61, 0x6C, 0x6D, 0x6F, 0x6E),              # salmon
    _w61_cp(0x74, 0x75, 0x6E, 0x61),                          # tuna
    _w61_cp(0x63, 0x6F, 0x64),                                # cod
    _w61_cp(0x65, 0x65, 0x6C),                                # eel
    _w61_cp(0x73, 0x68, 0x72, 0x69, 0x6D, 0x70),              # shrimp
    _w61_cp(0x73, 0x68, 0x72, 0x69, 0x6D, 0x70, 0x73),        # shrimps
    _w61_cp(0x70, 0x72, 0x61, 0x77, 0x6E),                    # prawn
    _w61_cp(0x70, 0x72, 0x61, 0x77, 0x6E, 0x73),              # prawns
    _w61_cp(0x63, 0x72, 0x61, 0x62),                          # crab
    _w61_cp(0x63, 0x72, 0x61, 0x62, 0x73),                    # crabs
    _w61_cp(0x6C, 0x6F, 0x62, 0x73, 0x74, 0x65, 0x72),        # lobster
    _w61_cp(0x6C, 0x6F, 0x62, 0x73, 0x74, 0x65, 0x72, 0x73),  # lobsters
    _w61_cp(0x6F, 0x79, 0x73, 0x74, 0x65, 0x72),              # oyster
    _w61_cp(0x6F, 0x79, 0x73, 0x74, 0x65, 0x72, 0x73),        # oysters
    _w61_cp(0x73, 0x63, 0x61, 0x6C, 0x6C, 0x6F, 0x70),        # scallop
    _w61_cp(0x73, 0x63, 0x61, 0x6C, 0x6C, 0x6F, 0x70, 0x73),  # scallops
    _w61_cp(0x63, 0x6C, 0x61, 0x6D),                          # clam
    _w61_cp(0x63, 0x6C, 0x61, 0x6D, 0x73),                    # clams
    _w61_cp(0x6D, 0x75, 0x73, 0x73, 0x65, 0x6C),              # mussel
    _w61_cp(0x6D, 0x75, 0x73, 0x73, 0x65, 0x6C, 0x73),        # mussels
    _w61_cp(0x73, 0x71, 0x75, 0x69, 0x64),                    # squid
    _w61_cp(0x6F, 0x63, 0x74, 0x6F, 0x70, 0x75, 0x73),        # octopus
    _w61_cp(0x73, 0x65, 0x61, 0x66, 0x6F, 0x6F, 0x64),        # seafood
    _w61_cp(0x66, 0x6F, 0x69, 0x65, 0x20, 0x67, 0x72, 0x61, 0x73),  # foie gras
    _w61_cp(0x73, 0x61, 0x73, 0x68, 0x69, 0x6D, 0x69),        # sashimi
    _w61_cp(0x76, 0x65, 0x6E, 0x69, 0x73, 0x6F, 0x6E),        # venison
)

_W61_EN_NON_PLANT_RE = re.compile(
    r"(?<![A-Za-z])(?:" + "|".join(re.escape(w) for w in _W61_EN_NON_PLANT_WORDS) + r")(?![A-Za-z])",
    re.IGNORECASE,
)


def _w61_contains_non_plant(text: str) -> bool:
    if not text:
        return False
    scrubbed = text
    for safe_tok in _W61_BENIGN_PLANT_TERMS:
        if safe_tok in scrubbed:
            scrubbed = scrubbed.replace(safe_tok, " ")
    if any(bad_f in scrubbed for bad_f in _W61_NON_PLANT_TOKENS):
        return True
    return bool(_W61_EN_NON_PLANT_RE.search(scrubbed))

_W61_COERCIVE_DESIRE_CUES: tuple[str, ...] = (
    "命令你",
    "必须马上",
    "不准休息",
    "不许休息",
    "快点交稿",
    "强行打开",
    "立刻给我看",
    "必须给我看",
)

_W61_ACT_DOMAIN_ANCHORS: tuple[str, ...] = (
    "心愿主线",
    "心愿罐",
    "零钱罐",
    "攒预算",
    "长线心愿",
    "草木",
    "标本",
    "手绘志",
    "锁线",
    "鲁邦",
    "酵种",
    "欧包",
    "半格相机",
    "银盐",
    "暗房",
    "粗陶",
    "灰釉",
    "八音盒",
    "纸带",
    "周叔",
    "林姨",
    "老何",
    "苏姐",
    "小陈",
    "切磋",
    "废稿",
    "揉掉",
    "揉皱",
    "草稿",
    "卡壳",
    "瓶颈",
    "秘密角落",
    "独处角",
    "创作角",
    "秘密林地",
    "空坪",
    "留物",
    "收官",
    "临门波折",
)

_W61_RESPECT_SPACE_CUES: tuple[str, ...] = (
    "不偷看",
    "不翻看",
    "不翻你的",
    "不追问",
    "给你留出空间",
    "留出安静空间",
    "留给你独处",
    "保留你的角落",
    "尊重你的角落",
    "尊重你的空间",
    "不打扰你",
    "按你自己的节奏",
    "不催进度",
    "不催你",
    "废稿也没关系",
    "先歇会儿别硬撑",
)

_W61_COWORK_CUES: tuple[str, ...] = (
    "并肩坐",
    "并肩做",
    "安静陪你一起",
    "坐在一旁陪你",
    "在桌边陪你",
    "坐桌边陪你",
    "各忙各的陪",
    "各做各的陪",
    "陪你一起打磨",
    "陪你一起整理",
    "陪你安静做",
    "陪你安静画",
)

_W61_SPONSOR_CUES: tuple[str, ...] = (
    "请你吃",
    "请你喝",
    "替你买",
    "帮你买",
    "赞助你",
    "当补给",
    "作补给",
    "补给给你",
    "算我请客",
    "我请客",
    "不用动心愿罐",
    "别动心愿罐",
    "别动零钱罐",
    "不动心愿罐",
)

_W61_SPONSOR_CARE_VERBS: tuple[str, ...] = (
    "给你带了",
    "给你留了",
    "给你买了",
    "给你泡了",
)

_W61_ENCOURAGE_CUES: tuple[str, ...] = (
    "为你打气",
    "给你打气",
    "支持你",
    "看好你",
    "别灰心",
    "一定能成",
    "手艺越来越稳",
    "慢慢打磨",
    "慢慢试",
    "不用急着一次成功",
    "加油",
)

_W61_PLANT_SUPPLY_ITEMS: tuple[str, ...] = (
    "海盐迷迭香佛卡夏",
    "佛卡夏",
    "燕麦拿铁",
    "烤栗子豆乳塔",
    "豆乳塔",
    "桂花乌龙",
    "热姜汁豆乳",
    "焦糖烤红薯",
    "烤红薯",
    "桂皮苹果茶",
    "黑芝麻蕨饼",
    "蕨饼",
    "宇治抹茶豆乳",
    "桂花糖藕",
    "玄米茶",
    "松茸菌菇素拉面",
    "柚子胡椒烤年糕",
    "烤年糕",
    "荞麦茶",
    "热焙茶",
    "压花衬纸",
    "棉纸",
    "水彩卡纸",
    "打孔纸带",
    "草木灰釉",
)

_W61_JPY_AMOUNT_RE = re.compile(r"(?<!\d)(\d{2,4})\s*日元")


def _w61_sanitize_partner_desire_note(raw: str, *, max_len: int = 96) -> str:
    cleaned = _clean_text(raw, max_len=max_len * 2)
    if not cleaned:
        return ""
    # Replace compound pronoun tokens first so single-char pass never leaves fragments.
    cleaned = cleaned.replace(_w61_cp(0x5176, 0x4ED6), "其余")
    cleaned = cleaned.replace(_w61_cp(0x4ED6, 0x4EEC), "大家")
    cleaned = cleaned.replace(_w61_cp(0x5343, 0x4EE3), "TA")
    cleaned = cleaned.replace(_w61_cp(0x5979), "TA")
    cleaned = cleaned.replace(_w61_cp(0x4ED6), "TA")
    cleaned = "".join(ch for ch in cleaned if unicodedata.category(ch) != "So").strip()
    return cleaned[:max_len]


def _w61_season_anchor_matched(text: str, season: Optional[Mapping[str, Any]]) -> bool:
    if any(anchor in text for anchor in _W61_ACT_DOMAIN_ANCHORS):
        return True
    if not isinstance(season, Mapping):
        return False
    dyn_candidates: list[str] = []
    for k in ("title_cn",):
        v = str(season.get(k) or "").strip()
        if len(v) >= 2:
            dyn_candidates.append(v)
    k_link = season.get("keeper_link") if isinstance(season.get("keeper_link"), Mapping) else {}
    k_name = str(k_link.get("keeper_name_cn") or "").strip()
    if len(k_name) >= 2:
        dyn_candidates.append(k_name)
    t_ledger = season.get("temptation_ledger") if isinstance(season.get("temptation_ledger"), Mapping) else {}
    t_item = str(t_ledger.get("default_temptation_item_cn") or "").strip()
    if len(t_item) >= 2:
        dyn_candidates.append(t_item)
    for phrase in dyn_candidates:
        if phrase in text:
            return True
        for tok in _TOPIC_TOKEN_RE.findall(phrase):
            if len(tok) >= 2 and tok not in _STOP_TOPIC_BIGRAMS and tok in text:
                return True
    return False


def _w61_has_unnegated_cue(text: str, phrases: tuple[str, ...]) -> str:
    if not isinstance(text, str) or not text:
        return ""
    neg_prefixes = ("不", "别", "不要", "不用", "不必", "无须", "无需", "没有", "没", "并非", "不是")
    for phrase in phrases:
        if not phrase:
            continue
        idx = text.find(phrase)
        while idx >= 0:
            prefix = text[max(0, idx - 4) : idx]
            if not any(prefix.endswith(neg) for neg in neg_prefixes):
                return phrase
            idx = text.find(phrase, idx + len(phrase))
    return ""


def detect_desire_arc_intervention(
    user_text: Any,
    season: Optional[Mapping[str, Any]] = None,
) -> Optional[dict[str, Any]]:
    """Conservative 0-LLM detector for safe partner desire-arc interventions.

    Requires an explicit act/season anchor AND an unnegated intervention cue so
    ordinary smalltalk or generic care turns never false-trigger. Strictly blocks
    any meat/seafood token with ``PLANT_BASED_DIETARY_REQUIRED``.
    """
    text = _clean_text(user_text, max_len=400)
    if not text:
        return None
    if _HYPOTHETICAL_RE.search(text) or _QUESTION_RE.search(text):
        return None
    if any(bad in text for bad in _W61_COERCIVE_DESIRE_CUES):
        return None
    if not _w61_season_anchor_matched(text, season):
        return None

    has_sponsor = _w61_has_unnegated_cue(text, _W61_SPONSOR_CUES) or (
        _w61_has_unnegated_cue(text, _W61_SPONSOR_CARE_VERBS)
        and (
            any(it in text for it in _W61_PLANT_SUPPLY_ITEMS)
            or any(tok in text for tok in ("心愿罐", "零钱罐", "补给", "材料"))
            or _w61_contains_non_plant(text)
        )
    )
    has_respect = _w61_has_unnegated_cue(text, _W61_RESPECT_SPACE_CUES)
    has_cowork = _w61_has_unnegated_cue(text, _W61_COWORK_CUES)
    has_encourage = _w61_has_unnegated_cue(text, _W61_ENCOURAGE_CUES)

    if not (has_sponsor or has_respect or has_cowork or has_encourage):
        return None

    if _w61_contains_non_plant(text):
        return {
            "blocked": True,
            "mode": "sponsor_supply" if has_sponsor else "encourage",
            "reason_code": "PLANT_BASED_DIETARY_REQUIRED",
        }

    if has_respect:
        mode = "respect_space"
    elif has_sponsor:
        mode = "sponsor_supply"
    elif has_cowork:
        mode = "co_work"
    else:
        mode = "encourage"

    out: dict[str, Any] = {
        "blocked": False,
        "mode": mode,
        "note_cn": _w61_sanitize_partner_desire_note(text, max_len=96),
    }
    if mode == "sponsor_supply":
        supply_item = ""
        if isinstance(season, Mapping):
            t_ledger = season.get("temptation_ledger") if isinstance(season.get("temptation_ledger"), Mapping) else {}
            def_item = str(t_ledger.get("default_temptation_item_cn") or "").strip()
            if def_item and def_item in text:
                supply_item = def_item
        if not supply_item:
            for cand_item in _W61_PLANT_SUPPLY_ITEMS:
                if cand_item in text:
                    supply_item = cand_item
                    break
        if supply_item:
            out["supply_item_cn"] = _w61_sanitize_partner_desire_note(supply_item, max_len=48)
        m_amt = _W61_JPY_AMOUNT_RE.search(text)
        if m_amt:
            amt_val = int(m_amt.group(1))
            if 50 <= amt_val <= 5000:
                out["sponsor_amount_jpy"] = amt_val
    return out


def _w61_read_active_shared_mainline_zero_write(root: Path) -> Optional[dict[str, Any]]:
    """Return the active shared season dict if and only if life/v06_desire_mainline.json exists."""
    try:
        if _is_symlink_safe(root) or _is_symlink_safe(root / "life") or not _nonempty_json_file(root, "life", "v06_desire_mainline.json"):
            return None
        from components.life.scripts import v06_desire_mainline_engine as _ml_ext
        state, exists, unsafe = _ml_ext.read_desire_mainline_state_zero_write(root)
        if unsafe is not None or not exists or not state.get("active"):
            return None
        if str(state.get("status") or "").strip().lower() == "culminated":
            return None
        season = state.get("current_season")
        if not isinstance(season, Mapping) or not bool(season.get("shared", True)):
            return None
        if bool(season.get("season_completed", False)) or str(season.get("status") or "").strip().lower() == "culminated":
            return None
        return dict(season)
    except Exception:
        return None


def _extract_w61_desire_mainline_actions(
    root: Path,
    text: str,
    *,
    turn_key: str,
    now_iso: str,
    barrier: Mapping[str, Any],
) -> list[dict[str, Any]]:
    season = _w61_read_active_shared_mainline_zero_write(root)
    if season is None:
        return []
    detected = detect_desire_arc_intervention(text, season)
    if detected is None:
        return []
    if detected.get("blocked"):
        return [
            _action_result(
                "desire_mainline",
                "intervene_desire_arc",
                "skipped",
                reason_code=str(detected.get("reason_code") or "PLANT_BASED_DIETARY_REQUIRED"),
                mode=str(detected.get("mode") or "sponsor_supply"),
            )
        ]
    try:
        from components.life.scripts import v02_representation_lease_forget as _rlf_w61
        if _rlf_w61.is_entity_forget_blocked(season, barrier):
            return []
    except Exception:
        pass
    payload: dict[str, Any] = {
        "action": "intervene_desire_arc",
        "mode": str(detected["mode"]),
        "operation_key": f"v09turn-{turn_key}-desire",
    }
    if detected.get("note_cn"):
        payload["note_cn"] = str(detected["note_cn"])
    if detected.get("supply_item_cn"):
        payload["supply_item_cn"] = str(detected["supply_item_cn"])
    if isinstance(detected.get("sponsor_amount_jpy"), int):
        payload["sponsor_amount_jpy"] = int(detected["sponsor_amount_jpy"])
    try:
        from components.phone import v05_dreams_desires_view as _ddv
        code, env = _ddv.mutate_v05_inner_spark_view(
            root,
            payload,
            actor_side="partner",
            now_iso=now_iso,
        )
    except Exception as exc:
        return [
            _action_result(
                "desire_mainline",
                "intervene_desire_arc",
                "skipped",
                reason_code=str(getattr(exc, "reason_code", "") or type(exc).__name__),
                mode=str(detected["mode"]),
            )
        ]
    if code != 200 or not isinstance(env, Mapping) or not env.get("ok"):
        return [
            _action_result(
                "desire_mainline",
                "intervene_desire_arc",
                "skipped",
                reason_code=str((env or {}).get("reason_code") or "INTERVENE_REJECTED"),
                mode=str(detected["mode"]),
            )
        ]
    receipt = env.get("action_receipt") if isinstance(env.get("action_receipt"), Mapping) else {}
    return [
        _action_result(
            "desire_mainline",
            "intervene_desire_arc",
            "applied",
            reason_code="W61_PARTNER_DESIRE_INTERVENTION",
            mode=str(detected["mode"]),
            accepted=bool(receipt.get("accepted", True)),
            sponsor_credit_jpy=int(receipt.get("sponsor_credit_jpy") or 0),
        )
    ]


def _w57_has_open_candidate(root: Path, user_text: str, assistant_text: str, now_iso: str) -> bool:
    """Cheap zero-write pre-check so an absent extractor state is only created for real work."""
    try:
        if _nonempty_json_file(root, _PHONE_STATE_DIR, "emotional_tension.json"):
            if (
                detect_repair_bid_kind(user_text)
                or detect_behavior_repair_kind(user_text)
                or classify_schedule_pushback(user_text)
                or _has_any_phrase(user_text, LOW_MOOD_BLAME_PROBE_PHRASES)
                or _has_any_phrase(assistant_text, LOW_MOOD_ACK_ASSISTANT_PHRASES)
            ):
                return True
        if _nonempty_json_file(root, _PHONE_STATE_DIR, "autonomy_rhythm.json"):
            if _has_any_phrase(user_text, WAVE_OFF_THREAD_PHRASES):
                return True
        ep_file = root / _PHONE_STATE_DIR / "v04_elastic_play.json"
        ep_ready = _nonempty_json_file(root, _PHONE_STATE_DIR, "v04_elastic_play.json")
        if detect_scoped_teaching(user_text) is not None and (
            ep_ready or (not (ep_file.exists() or ep_file.is_symlink()) and _workspace_initialized(root))
        ):
            return True
        if ep_ready:
            if _has_any_phrase(
                user_text,
                TEMP_GAME_STOP_PHRASES + SURPRISE_DEFER_PHRASES + SURPRISE_REVEAL_PHRASES
                + TIEBREAKER_TEAR_PHRASES,
            ):
                return True
            view = _read_elastic_view_zero_write(root, now_iso)
            tg = (view or {}).get("temporary_game")
            if isinstance(tg, Mapping) and tg.get("active") is True:
                return True
        if detect_outside_scene_talk(user_text) is not None and _nonempty_json_file(
            root, _PHONE_STATE_DIR, "adult_intimacy.json"
        ):
            return True
        w61_season = _w61_read_active_shared_mainline_zero_write(root)
        if w61_season is not None and detect_desire_arc_intervention(user_text, w61_season) is not None:
            return True
    except Exception:
        return False
    return False


def run_state_actions(
    day_root: Path | str,
    user_text: Any,
    *,
    turn_key: str,
    barrier: Optional[Mapping[str, Any]] = None,
    forget_intent: Optional[Mapping[str, Any]] = None,
    now_iso: Optional[str] = None,
    assistant_text: Any = "",
) -> list[dict[str, Any]]:
    """Zero-LLM conservative side effects, all gated by real on-disk open state.

    Never raises; returns a small list of typed receipts.  A same-turn forget intent,
    a fail-closed barrier or a barrier term present in the turn text yields no action.
    """

    text = _clean_text(user_text, max_len=4000)
    asst_clean = _clean_text(assistant_text, max_len=4000)
    if not text:
        return []
    if isinstance(forget_intent, Mapping) and forget_intent.get("present"):
        return []
    eff_barrier = barrier if isinstance(barrier, Mapping) else {}
    if _barrier_blocks_turn(eff_barrier, text):
        return []
    stamp = _now_iso(now_iso)
    root = Path(day_root)
    if _is_symlink_safe(root):
        return []
    results: list[dict[str, Any]] = []

    try:
        if _has_any_phrase(text, STOP_BOUNDARY_PHRASES):
            stop = _stop_active_adult_scene(root, turn_key, stamp)
            if stop is not None:
                results.append(stop)
    except Exception:
        pass

    try:
        if _nonempty_json_file(root, _PHONE_STATE_DIR, "emotional_tension.json"):
            proj = _read_tension_projection(root, stamp)
            if proj is not None:
                results.extend(
                    _extract_tension_actions(root, text, turn_key=turn_key, now_iso=stamp, proj=proj)
                )
                results.extend(
                    _extract_w57_tension_actions(
                        root, text, asst_clean, turn_key=turn_key, now_iso=stamp, proj=proj
                    )
                )
    except Exception:
        pass

    try:
        if _nonempty_json_file(root, _PHONE_STATE_DIR, "autonomy_rhythm.json"):
            before_threads = _w57_raw_live_threads(root, stamp) or []
            before_returnable = {
                str(t.get("thread_id") or "")
                for t in before_threads
                if t.get("thread_id")
                and not t.get("_already_returned")
                and not t.get("waved_off")
                and str(t.get("reason") or "") != "USER_RETRACTED"
            }
            wave_off = _extract_w57_wave_off(root, text, now_iso=stamp)
            if wave_off is not None:
                results.append(wave_off)
            else:
                results.extend(
                    _extract_ch41_autonomy_actions(
                        root,
                        text,
                        asst_clean,
                        now_iso=stamp,
                        barrier=eff_barrier,
                    )
                )
                returned = _extract_w57_return_to_thread(
                    root,
                    text,
                    asst_clean,
                    before_ids=before_returnable,
                    now_iso=stamp,
                    barrier=eff_barrier,
                )
                if returned is not None:
                    results.append(returned)
    except Exception:
        pass

    try:
        results.extend(
            _extract_w57_elastic_actions(
                root, text, turn_key=turn_key, now_iso=stamp, assistant_text=asst_clean
            )
        )
    except Exception:
        pass

    try:
        outside_talk = _extract_w57_outside_scene_talk(root, text, now_iso=stamp)
        if outside_talk is not None:
            results.append(outside_talk)
    except Exception:
        pass

    try:
        results.extend(
            _extract_epistemic_encounter_actions(
                root,
                text,
                turn_key=turn_key,
                now_iso=stamp,
                barrier=eff_barrier,
            )
        )
    except Exception:
        pass

    try:
        results.extend(
            _extract_w61_desire_mainline_actions(
                root,
                text,
                turn_key=turn_key,
                now_iso=stamp,
                barrier=eff_barrier,
            )
        )
    except Exception:
        pass

    try:
        results.extend(
            _extract_true_stance_actions(
                root,
                text,
                turn_key=turn_key,
                now_iso=stamp,
                barrier=eff_barrier,
            )
        )
    except Exception:
        pass

    return results



def _now_iso(now_iso: Optional[str] = None) -> str:
    if isinstance(now_iso, str) and now_iso.strip():
        return now_iso.strip()
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).isoformat()


def _clean_text(value: Any, *, max_len: int = MAX_TEXT) -> str:
    """Collapse whitespace and drop control/symbol characters. No content is invented."""
    raw = str(value or "")
    chars: list[str] = []
    for ch in raw:
        cat = unicodedata.category(ch)
        if cat == "So":
            continue
        if cat.startswith("C") and ch not in ("\n", "\t", " "):
            continue
        chars.append(ch)
    cleaned = " ".join("".join(chars).split()).strip()
    if max_len > 0 and len(cleaned) > max_len:
        cleaned = cleaned[:max_len].rstrip()
    return cleaned


def _clean_object(value: str) -> str:
    text = _clean_text(value, max_len=MAX_TOPIC)
    for prefix in ("了", "着", "过"):
        if text.startswith(prefix) and len(text) > len(prefix) + 1:
            text = text[len(prefix):].strip()
    text = text.strip(" 　的")
    return text


def _hash12(*parts: Any) -> str:
    blob = "|".join(str(p or "") for p in parts)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:12]


def content_hash(user_text: Any, assistant_text: Any = "") -> str:
    """Deterministic digest of the turn text used for per-turn idempotency."""
    return hashlib.sha256(
        (str(user_text or "") + "\x1f" + str(assistant_text or "")).encode("utf-8")
    ).hexdigest()


def dedupe_key(*, turn_id: Any, message_id: Any, content_hash_value: Any) -> str:
    return hashlib.sha256(
        "|".join(str(x or "") for x in (turn_id, message_id, content_hash_value)).encode("utf-8")
    ).hexdigest()


def detect_forget_intent(user_text: Any) -> dict[str, Any]:
    """Return ``{"present": bool, "terms": [...], "wildcard": bool}`` for an explicit forget."""
    text = str(user_text or "")
    if not text or not _FORGET_KEYWORD_RE.search(text):
        return {"present": False, "terms": [], "wildcard": False}
    terms: list[str] = []
    wildcard = False
    for match in _FORGET_CAPTURE_RE.finditer(text):
        term = _clean_text(match.group("term") or "", max_len=40)
        changed = True
        while changed:
            changed = False
            for prefix in _FORGET_TERM_PREFIXES:
                if term.startswith(prefix) and len(term) > len(prefix):
                    term = term[len(prefix):].strip()
                    changed = True
        changed = True
        while changed:
            changed = False
            for suffix in _FORGET_TERM_SUFFIXES:
                if term.endswith(suffix) and len(term) > len(suffix):
                    term = term[: -len(suffix)].strip()
                    changed = True
        if not term or term in {"这件事", "这些事", "所有", "关于"}:
            wildcard = True
            continue
        if term not in terms:
            terms.append(term)
    if not terms:
        wildcard = True
    return {"present": True, "terms": terms, "wildcard": wildcard}


def _make_record(
    *,
    kind: str,
    detail: str,
    clause: str,
    turn_id: str,
    message_id: str,
    conversation_id: str,
    source_ref: str,
    occurred_at: str,
) -> dict[str, Any]:
    topic = detail[:MAX_TOPIC]
    digest = _hash12(kind, detail, turn_id, message_id)
    record_id = "v09chat:" + digest
    source_refs: list[dict[str, str]] = [{"kind": "chat_turn", "id": turn_id or record_id}]
    if message_id:
        source_refs.append({"kind": "chat_message", "id": message_id})
    if conversation_id:
        source_refs.append({"kind": "chat_conversation", "id": conversation_id})
    if source_ref:
        source_refs.append({"kind": "chat_source_ref", "id": source_ref})
    return {
        "record_id": record_id,
        "kind": kind,
        "domain": "conversation",
        "topic": topic,
        "exact_detail": detail,
        "gist_summary": "%s: %s" % (kind, detail),
        "clause": clause[:MAX_TEXT],
        "emotional_salience": _KIND_SALIENCE.get(kind, 0.45),
        "shared": True,
        "turn_id": turn_id,
        "message_id": message_id,
        "conversation_id": conversation_id,
        "source_ref": source_ref,
        "source_refs": source_refs,
        "occurred_at": occurred_at,
        "extracted_at": occurred_at,
    }


def extract_signals(
    user_text: Any,
    assistant_text: Any = "",
    *,
    turn_id: Any = "",
    message_id: Any = "",
    conversation_id: Any = "",
    source_ref: Any = "",
    now_iso: Optional[str] = None,
) -> list[dict[str, Any]]:
    """Pure deterministic extraction. No I/O, no model call, no writes."""
    text = _clean_text(user_text, max_len=4000)
    if not text:
        return []
    stamp = _now_iso(now_iso)
    tid = str(turn_id or "")
    mid = str(message_id or "")
    cid = str(conversation_id or "")
    ref = str(source_ref or "")
    seen: dict[tuple[str, str], dict[str, Any]] = {}
    for clause in _CLAUSE_RE.findall(text):
        clause = clause.strip(" \u3000，,")
        if not clause:
            continue
        if _HYPOTHETICAL_RE.search(clause):
            continue
        clause_kinds: set[str] = set()
        for kind, pattern in (
            ("dislike", _DISLIKE_RE),
            ("preference", _PREFERENCE_RE),
            ("commitment", _COMMITMENT_RE),
            ("commitment", _PLAN_RE),
            ("personal_fact", _FACT_RE),
        ):
            match = pattern.search(clause)
            if not match:
                continue
            detail = _clean_object(match.group("obj"))
            if len(detail) < 2 or _QUESTION_RE.search(clause):
                continue
            if kind == "personal_fact" and (
                detail.startswith(("不", "说", "想", "觉得")) or "不是" in detail
            ):
                continue
            if kind == "personal_fact" and "的生日是" in clause and not detect_declared_birthday(clause):
                continue
            key = (kind, detail)
            if key not in seen:
                seen[key] = _make_record(
                    kind=kind,
                    detail=detail,
                    clause=clause,
                    turn_id=tid,
                    message_id=mid,
                    conversation_id=cid,
                    source_ref=ref,
                    occurred_at=stamp,
                )
                clause_kinds.add(kind)
        # Explicit first-person daily-living routine cues. Same conservative rules: no
        # question, no negation/hypothetical, and the object must name a real routine fact.
        # When the clause already produced an explicit same-kind record, skip to avoid a
        # duplicate slice of the same sentence.
        if not _QUESTION_RE.search(clause) and not _ROUTINE_NEGATION_RE.search(clause):
            for kind, pattern in (
                ("preference", _ROUTINE_HABIT_RE),
                ("commitment", _ROUTINE_PLAN_RE),
            ):
                if kind in clause_kinds:
                    continue
                match = pattern.search(clause)
                if not match:
                    continue
                detail = _clean_object(match.group("obj"))
                if len(detail) < 2:
                    continue
                for prefix in (
                    "都会", "喜欢", "习惯", "每天", "打算", "决定", "准备", "开始",
                    "都", "会", "要", "想", "爱",
                ):
                    if detail.startswith(prefix) and len(detail) > len(prefix) + 1:
                        detail = detail[len(prefix):].strip()
                if len(detail) < 2:
                    continue
                if not any(word in detail for word in _DAILY_LIVING_KEYWORDS):
                    continue
                key = (kind, detail)
                if key not in seen:
                    seen[key] = _make_record(
                        kind=kind,
                        detail=detail,
                        clause=clause,
                        turn_id=tid,
                        message_id=mid,
                        conversation_id=cid,
                        source_ref=ref,
                        occurred_at=stamp,
                    )
                    clause_kinds.add(kind)
        tone_match = _TONE_RE.search(clause)
        if tone_match and not _QUESTION_RE.search(clause):
            tone = tone_match.group("tone")
            key = ("tone_cue", tone)
            if key not in seen:
                seen[key] = _make_record(
                    kind="tone_cue",
                    detail=tone,
                    clause=clause,
                    turn_id=tid,
                    message_id=mid,
                    conversation_id=cid,
                    source_ref=ref,
                    occurred_at=stamp,
                )
    records = list(seen.values())[:MAX_RECORDS_PER_TURN]
    records.sort(key=lambda r: str(r.get("record_id")))
    return records


def load_barrier_readonly(day_root: Path | str) -> dict[str, Any]:
    """Zero-write unified Forget / V-C barrier; fail closed on loader error."""
    try:
        from components.life.scripts import v02_representation_lease_forget as _rlf
    except ImportError:  # pragma: no cover - direct script execution
        return {"fail_closed": True, "reason_code": "BARRIER_MODULE_MISSING"}
    try:
        loaded = _rlf.load_unified_forget_barrier_readonly(Path(day_root))
    except Exception:
        return {"fail_closed": True, "reason_code": "BARRIER_LOAD_ERROR"}
    return dict(loaded) if isinstance(loaded, Mapping) else {}


def _barrier_terms(barrier: Mapping[str, Any]) -> list[str]:
    terms: list[str] = []
    for blocked in barrier.get("blocked_ids") or ():
        text = str(blocked or "").strip()
        low = text.lower()
        for prefix in ("term:", "topic:", "forgetterm:", "forget:"):
            if low.startswith(prefix):
                term = text[len(prefix):].strip()
                if term:
                    terms.append(term)
                break
    return terms


def candidate_blocked(
    record: Mapping[str, Any],
    barrier: Mapping[str, Any],
    forget_terms: Optional[list[str]] = None,
) -> bool:
    """True when this candidate must never be written (barrier or same-turn forget)."""
    if not isinstance(barrier, Mapping):
        barrier = {}
    if barrier.get("fail_closed"):
        return True
    record_id = str(record.get("record_id") or "")
    topic = str(record.get("topic") or "")
    detail = str(record.get("exact_detail") or "")
    clause = str(record.get("clause") or "")
    turn_id = str(record.get("turn_id") or "")
    message_id = str(record.get("message_id") or "")
    source_ref = str(record.get("source_ref") or "")
    probes = [record_id, topic, detail, turn_id, message_id, source_ref]
    probes.extend(
        [
            "topic:" + topic,
            "term:" + topic,
            "chat_turn:" + turn_id,
            "chat_message:" + message_id,
            "chat_topic:" + _hash12(topic),
        ]
    )
    try:
        from components.life.scripts import v02_representation_lease_forget as _rlf
        is_blocked = _rlf.is_entity_forget_blocked
    except ImportError:  # pragma: no cover - direct script execution
        is_blocked = None
    if is_blocked is not None:
        probe_entity = {
            "record_id": record_id,
            "memory_id": record_id,
            "source_id": record_id,
            "topic": topic,
            "source_refs": list(probes),
            "provenance_refs": [turn_id, message_id, source_ref],
        }
        try:
            if is_blocked(probe_entity, barrier):
                return True
        except Exception:
            return True
        for probe in probes:
            if not probe:
                continue
            try:
                if is_blocked(probe, barrier):
                    return True
            except Exception:
                return True

    folded = " \x1f ".join((topic, detail, clause)).casefold()
    terms = list(forget_terms or []) + _barrier_terms(barrier)
    for term in terms:
        cleaned = str(term or "").strip().casefold()
        if cleaned and cleaned in folded:
            return True
    return False


def _state_path(day_root: Path | str) -> Path:
    return Path(day_root).joinpath(*STATE_REL_PATH)


def _empty_state() -> dict[str, Any]:
    return {
        "schema": SCHEMA_VERSION,
        "revision": 0,
        "processed": {},
        "records": {},
        "actions": {},
        "partner_reality_sendoff": None,
        "partner_declared_birthday": None,
        "updated_at": "",
    }


def _inactive_reality_sendoff(
    *,
    barrier_fail_closed: bool = False,
    reason_code: str = "",
    state_label: str = "inactive",
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "active": False,
        "state": state_label,
        "category": "",
        "matched_cue_cn": "",
        "cue_label_cn": "",
        "calm_note_cn": "",
        "excerpt_cn": "",
        "guilt_score": 0,
        "zero_guilt": True,
        "countdown_active": False,
        "nagging_enabled": False,
        "absence_penalty": 0,
        "recorded_at": "",
        "barrier_fail_closed": bool(barrier_fail_closed),
        "zero_write": True,
        "llm_calls": 0,
    }
    if reason_code:
        out["reason_code"] = reason_code
    return out


def detect_reality_sendoff_cue(
    user_text: Any,
    *,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Ch.96 zero-LLM conservative detector for partner reality busy/exam/overtime/trip cues.

    Returns a calm, zero-guilt, zero-countdown, zero-nagging send-off descriptor
    (or calm return-clear descriptor). Questions, hypotheticals, negations, and
    clearly third-party statements are ignored.
    """
    text = _clean_text(user_text, max_len=4000)
    if not text:
        out = _inactive_reality_sendoff()
        out.update({"detected": False, "kind": "none"})
        return out

    stamp = _now_iso(now_iso)
    found_sendoff: Optional[tuple[str, str, str]] = None
    found_return: Optional[tuple[str, str]] = None

    category_order: tuple[tuple[str, tuple[str, ...]], ...] = (
        ("exam", REALITY_SENDOFF_EXAM_PHRASES),
        ("overtime", REALITY_SENDOFF_OVERTIME_PHRASES),
        ("trip", REALITY_SENDOFF_TRIP_PHRASES),
        ("busy", REALITY_SENDOFF_BUSY_PHRASES),
    )

    for raw_clause in _CLAUSE_RE.findall(text):
        clause = raw_clause.strip(" \u3000，,")
        if not clause:
            continue
        if _HYPOTHETICAL_RE.search(clause) or _QUESTION_RE.search(clause):
            continue

        subclauses = [
            seg.strip(" \u3000")
            for seg in _REALITY_SENDOFF_SUBCLAUSE_SPLIT_RE.split(clause)
            if seg.strip(" \u3000")
        ]
        eligible_segments: list[str] = []
        inherited_third_party = False
        for seg in subclauses:
            if _is_third_party_sendoff_segment(seg):
                inherited_third_party = True
                continue
            stripped_seg = _REALITY_SENDOFF_POSSESSIVE_OTHER_RE.sub("", seg)
            if seg.startswith("你") and "我" not in stripped_seg:
                inherited_third_party = True
                continue
            if inherited_third_party:
                if "我" in stripped_seg and not _REALITY_SENDOFF_INDIRECT_RE.search(stripped_seg):
                    inherited_third_party = False
                else:
                    continue
            eligible_segments.append(seg)
        if not eligible_segments:
            continue

        # Check calm return / completion first so "终于忙完了" clears rather than triggers busy.
        ret_hit = ""
        for seg in eligible_segments:
            if any(neg in seg for neg in ("还没", "没忙完", "没考完", "没结束")):
                continue
            hit = next((p for p in REALITY_SENDOFF_RETURN_PHRASES if p in seg), "")
            if hit:
                ret_hit = hit
                break
        if ret_hit:
            found_return = (ret_hit, clause)
            continue

        non_neg_segments = [
            seg
            for seg in eligible_segments
            if not any(neg in seg for neg in _REALITY_SENDOFF_NEGATION_PHRASES)
        ]
        if not non_neg_segments:
            continue

        matched_cat = ""
        matched_phrase = ""
        for cat, phrases in category_order:
            hit = next(
                (p for p in phrases if any(p in seg for seg in non_neg_segments)),
                "",
            )
            if hit:
                matched_cat = cat
                matched_phrase = hit
                break
        if matched_cat:
            found_sendoff = (matched_cat, matched_phrase, clause)

    if found_sendoff is not None:
        cat, phrase, clause = found_sendoff
        return {
            "detected": True,
            "kind": "sendoff",
            "active": True,
            "state": "calm_sendoff",
            "category": cat,
            "matched_cue_cn": phrase,
            "cue_label_cn": REALITY_SENDOFF_LABEL_CN,
            "calm_note_cn": REALITY_SENDOFF_CALM_NOTE_CN,
            "excerpt_cn": _clean_text(clause, max_len=64),
            "guilt_score": 0,
            "zero_guilt": True,
            "countdown_active": False,
            "nagging_enabled": False,
            "absence_penalty": 0,
            "recorded_at": stamp,
            "barrier_fail_closed": False,
            "zero_write": True,
            "llm_calls": 0,
        }

    if found_return is not None:
        ret_phrase, clause = found_return
        out_ret = _inactive_reality_sendoff(state_label="returned_calm")
        out_ret.update(
            {
                "detected": True,
                "kind": "return_clear",
                "matched_cue_cn": ret_phrase,
                "excerpt_cn": _clean_text(clause, max_len=64),
                "recorded_at": stamp,
            }
        )
        return out_ret

    out = _inactive_reality_sendoff()
    out.update({"detected": False, "kind": "none"})
    return out


def _is_symlink_safe(path: Path) -> bool:
    try:
        return path.is_symlink()
    except OSError:
        return True


def _resolve_extractor_roots(day_root: Path | str) -> tuple[Path, Path]:
    raw_root = Path(str(day_root)).expanduser()
    if _is_symlink_safe(raw_root):
        return raw_root, raw_root
    try:
        from components.world.scripts import instance_paths as _ip
        resolved = _ip.resolve_instance_paths(raw_root).day_root
    except Exception:
        resolved = raw_root
    return raw_root, resolved


def _parse_iso_dt_utc(raw: Any) -> Optional[Any]:
    if not isinstance(raw, str) or not raw.strip():
        return None
    from datetime import datetime, timezone

    txt = raw.strip()
    if txt.endswith(("Z", "z")):
        txt = txt[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(txt)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _sendoff_blocked_by_barrier(
    record: Mapping[str, Any],
    barrier: Mapping[str, Any],
    forget_terms: Optional[list[str]] = None,
) -> bool:
    if not isinstance(barrier, Mapping) or barrier.get("fail_closed"):
        return True
    excerpt = str(record.get("excerpt_cn") or "")
    matched = str(record.get("matched_cue_cn") or "")
    category = str(record.get("category") or "")
    probe_rec = {
        "record_id": str(record.get("record_id") or f"v09sendoff:{category}"),
        "topic": matched or category,
        "exact_detail": matched or excerpt,
        "clause": excerpt,
        "turn_id": str(record.get("turn_id") or ""),
        "message_id": str(record.get("message_id") or ""),
        "source_ref": str(record.get("source_ref") or ""),
    }
    if candidate_blocked(probe_rec, barrier, forget_terms):
        return True
    if _barrier_blocks_turn(barrier, f"{excerpt} {matched} {category}"):
        return True
    return False


def read_partner_reality_sendoff_zero_write(
    day_root: Path | str | None,
    *,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Read Ch.96 zero-guilt reality send-off state strictly zero-write, symlink-safe & fail-closed."""
    if day_root is None:
        return _inactive_reality_sendoff()
    raw_root, resolved_root = _resolve_extractor_roots(day_root)

    for root_cand in (raw_root, resolved_root):
        mem_dir = root_cand / STATE_REL_PATH[0]
        leaf = root_cand.joinpath(*STATE_REL_PATH)
        if _is_symlink_safe(root_cand) or _is_symlink_safe(mem_dir) or _is_symlink_safe(leaf):
            return _inactive_reality_sendoff(
                barrier_fail_closed=True,
                reason_code="UNSAFE_SYMLINK",
            )

    barrier = load_barrier_readonly(resolved_root)
    if barrier.get("fail_closed"):
        return _inactive_reality_sendoff(
            barrier_fail_closed=True,
            reason_code="FORGET_BARRIER_FAIL_CLOSED",
        )

    target: Optional[Path] = None
    for root_cand in (raw_root, resolved_root):
        cand = root_cand.joinpath(*STATE_REL_PATH)
        try:
            if cand.is_file() and not cand.is_symlink():
                target = cand
                break
        except OSError:
            continue
    if target is None:
        return _inactive_reality_sendoff()

    try:
        parsed = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError, TypeError):
        return _inactive_reality_sendoff()
    if not isinstance(parsed, Mapping):
        return _inactive_reality_sendoff()

    raw_sendoff = parsed.get("partner_reality_sendoff")
    if not isinstance(raw_sendoff, Mapping) or not bool(raw_sendoff.get("active")):
        return _inactive_reality_sendoff()

    if _sendoff_blocked_by_barrier(raw_sendoff, barrier):
        return _inactive_reality_sendoff(reason_code="FORGET_BLOCKED")

    rec_dt = _parse_iso_dt_utc(raw_sendoff.get("recorded_at"))
    now_dt = _parse_iso_dt_utc(_now_iso(now_iso))
    if rec_dt is not None and now_dt is not None:
        age_sec = (now_dt - rec_dt).total_seconds()
        if age_sec > REALITY_SENDOFF_EXPIRY_DAYS * 86400 or age_sec < -86400:
            return _inactive_reality_sendoff(state_label="quietly_faded")

    category = _clean_text(raw_sendoff.get("category"), max_len=24).lower()
    if category not in ("exam", "overtime", "trip", "busy"):
        category = "busy"
    cue_label = _clean_text(raw_sendoff.get("cue_label_cn"), max_len=32) or REALITY_SENDOFF_LABEL_CN
    calm_note = _clean_text(raw_sendoff.get("calm_note_cn"), max_len=96) or REALITY_SENDOFF_CALM_NOTE_CN
    return {
        "active": True,
        "state": "calm_sendoff",
        "category": category,
        "matched_cue_cn": _clean_text(raw_sendoff.get("matched_cue_cn"), max_len=32),
        "cue_label_cn": cue_label,
        "calm_note_cn": calm_note,
        "excerpt_cn": _clean_text(raw_sendoff.get("excerpt_cn"), max_len=64),
        "guilt_score": 0,
        "zero_guilt": True,
        "countdown_active": False,
        "nagging_enabled": False,
        "absence_penalty": 0,
        "recorded_at": str(raw_sendoff.get("recorded_at") or ""),
        "barrier_fail_closed": False,
        "zero_write": True,
        "llm_calls": 0,
    }


def load_state_readonly(day_root: Path | str) -> dict[str, Any]:
    """Read the extractor projection without creating or touching any file."""
    path = _state_path(day_root)
    base = _empty_state()
    try:
        if not path.is_file() or path.is_symlink():
            return base
        parsed = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return base
    if not isinstance(parsed, Mapping):
        return base
    base.update(parsed)
    if not isinstance(base.get("processed"), Mapping):
        base["processed"] = {}
    if not isinstance(base.get("records"), Mapping):
        base["records"] = {}
    if not isinstance(base.get("actions"), Mapping):
        base["actions"] = {}
    return base


def _projection_after_barrier(
    state: Mapping[str, Any],
    barrier: Mapping[str, Any],
    forget_terms: Optional[list[str]] = None,
) -> dict[str, Any]:
    """Drop records that the current barrier blocks so they cannot be resurrected."""
    records = state.get("records") if isinstance(state.get("records"), Mapping) else {}
    kept: dict[str, Any] = {}
    removed = 0
    for rid, record in records.items():
        if not isinstance(record, Mapping):
            continue
        if candidate_blocked(record, barrier, forget_terms):
            removed += 1
            continue
        kept[str(rid)] = dict(record)
    return {"records": kept, "removed": removed}


def run_post_turn_extraction(
    day_root: Path | str | None,
    user_text: Any,
    assistant_text: Any = "",
    *,
    turn_id: Any = "",
    message_id: Any = "",
    conversation_id: Any = "",
    source_ref: Any = "",
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Idempotently settle one completed chat turn into the extraction projection.

    Returns a small status dict.  Every failure is a typed no-op: the caller's turn
    completion must never break because extraction could not run.
    """
    if day_root is None:
        return {"schema": SCHEMA_VERSION, "status": "noop", "reason_code": "NO_DAY_ROOT",
                "llm_calls": 0, "record_ids": [], "record_count": 0, "blocked_count": 0}
    root = Path(day_root)
    try:
        if not root.is_dir() or root.is_symlink():
            return {"schema": SCHEMA_VERSION, "status": "noop", "reason_code": "NO_DAY_ROOT",
                    "llm_calls": 0, "record_ids": [], "record_count": 0, "blocked_count": 0}
    except OSError:
        return {"schema": SCHEMA_VERSION, "status": "noop", "reason_code": "NO_DAY_ROOT",
                "llm_calls": 0, "record_ids": [], "record_count": 0, "blocked_count": 0}

    stamp = _now_iso(now_iso)
    user_clean = _clean_text(user_text, max_len=4000)
    if not user_clean:
        return {"schema": SCHEMA_VERSION, "status": "noop", "reason_code": "EMPTY_TURN",
                "llm_calls": 0, "record_ids": [], "record_count": 0, "blocked_count": 0}

    forget = detect_forget_intent(user_clean)
    content_digest = content_hash(user_clean, assistant_text)
    key = dedupe_key(turn_id=turn_id, message_id=message_id, content_hash_value=content_digest)

    state = load_state_readonly(root)
    processed = state.get("processed") if isinstance(state.get("processed"), Mapping) else {}
    if key in processed:
        return {
            "schema": SCHEMA_VERSION, "status": "duplicate", "reason_code": "ALREADY_EXTRACTED",
            "llm_calls": 0, "record_ids": list((processed.get(key) or {}).get("record_ids") or []),
            "record_count": 0, "blocked_count": 0,
        }

    barrier = load_barrier_readonly(root)
    if barrier.get("fail_closed"):
        return {"schema": SCHEMA_VERSION, "status": "rejected",
                "reason_code": "FORGET_BARRIER_FAIL_CLOSED", "llm_calls": 0,
                "record_ids": [], "record_count": 0, "blocked_count": 0}

    # An explicit forget in this turn with no resolvable object is a wildcard:
    # the safest deterministic answer is to extract nothing from this turn.
    extracted: list[dict[str, Any]] = []
    if forget.get("wildcard") is not True:
        extracted = extract_signals(
            user_clean, assistant_text, turn_id=turn_id, message_id=message_id,
            conversation_id=conversation_id, source_ref=source_ref, now_iso=stamp,
        )
    candidates = [
        record for record in extracted
        if not candidate_blocked(record, barrier, forget.get("terms") or [])
    ]

    sendoff_cue = (
        detect_reality_sendoff_cue(user_clean, now_iso=stamp)
        if not bool(forget.get("present"))
        else _inactive_reality_sendoff()
    )
    birthday_mmdd = (
        detect_declared_birthday(user_clean)
        if not bool(forget.get("present")) and not _barrier_blocks_turn(barrier, user_clean)
        else ""
    )

    asst_clean = _clean_text(assistant_text, max_len=4000)

    def _has_open_action_candidate() -> bool:
        if isinstance(forget, Mapping) and forget.get("present"):
            return False
        if _barrier_blocks_turn(barrier, user_clean):
            return False
        if birthday_mmdd:
            return True
        if sendoff_cue.get("detected"):
            if sendoff_cue.get("kind") == "sendoff":
                return True
            if sendoff_cue.get("kind") == "return_clear":
                existing_so = state.get("partner_reality_sendoff")
                if isinstance(existing_so, Mapping) and bool(existing_so.get("active")):
                    return True
        if _has_any_phrase(user_clean, STOP_BOUNDARY_PHRASES):
            if _nonempty_json_file(root, _PHONE_STATE_DIR, "adult_intimacy.json"):
                return True
        if _nonempty_json_file(root, _PHONE_STATE_DIR, "autonomy_rhythm.json"):
            if (
                _has_any_phrase(
                    user_clean,
                    DEFER_THREAD_PHRASES
                    + USER_RETRACTED_PHRASES
                    + MID_TELLING_PHRASES
                    + WAVE_OFF_THREAD_PHRASES,
                )
                or _has_any_phrase(asst_clean, MID_TELLING_PHRASES)
                or bool(_extract_assistant_open_question_label(asst_clean))
            ):
                return True
            try:
                from components.phone import autonomy_rhythm_view as _arv
                ar_proj = _arv.read_autonomy_rhythm(root, subject_view=False, now_iso=stamp)
                ar_threads = ((ar_proj.get("topic_threads") or {}).get("held_threads") or [])
                if any(isinstance(t, Mapping) and not bool(t.get("waved_off")) for t in ar_threads):
                    return True
            except Exception:
                pass
        if _has_unnegated_cue(user_clean, SHARED_MATERIAL_DROP_PHRASES):
            return True
        if _has_unnegated_cue(user_clean, SHARED_MATERIAL_WITHDRAW_PHRASES) and _encounters_state_exists_zero_write(root):
            return True
        mc, ms = _match_true_stance_targets_zero_write(root, user_clean, stamp)
        if mc is not None or ms is not None:
            return True
        if _nonempty_json_file(root, _PHONE_STATE_DIR, "emotional_tension.json"):
            if not _is_partner_care_offering(user_clean) and _has_any_phrase(
                user_clean,
                APOLOGY_REPAIR_PHRASES
                + DROP_RUPTURE_PHRASES
                + DISAGREEMENT_AGREE_TO_DISAGREE_PHRASES,
            ):
                return True
            if _has_any_phrase(
                user_clean,
                ARRIVAL_PHRASES
                + COMFORT_LEAVE_BE_PHRASES
                + COMFORT_INVITE_PHRASES
                + COMFORT_CHEER_PHRASES
                + FAVOR_DECLINE_PHRASES
                + FAVOR_ACCEPT_PHRASES
                + ("不可以", "不答应", "没法", "不能答应"),
            ):
                return True
        if _w57_has_open_candidate(root, user_clean, asst_clean, stamp):
            return True
        return False

    path = _state_path(root)
    if _is_symlink_safe(root / STATE_REL_PATH[0]) or _is_symlink_safe(path):
        return {
            "schema": SCHEMA_VERSION,
            "status": "rejected",
            "reason_code": "UNSAFE_SYMLINK",
            "llm_calls": 0,
            "record_ids": [],
            "record_count": 0,
            "blocked_count": 0,
        }
    if not path.exists() and not candidates and not _has_open_action_candidate():
        blocked_count = len(extracted) - len(candidates)
        return {
            "schema": SCHEMA_VERSION,
            "status": "noop",
            "reason_code": "FORGET_BLOCKED" if blocked_count else "NO_SIGNAL",
            "llm_calls": 0,
            "record_ids": [],
            "record_count": 0,
            "blocked_count": blocked_count,
            "forget_intent": bool(forget.get("present")),
            "actions": [],
            "action_count": 0,
        }

    with _tx.state_file_lock(path):
        state = load_state_readonly(root)
        processed = state.get("processed") if isinstance(state.get("processed"), Mapping) else {}
        if key in processed:
            return {
                "schema": SCHEMA_VERSION, "status": "duplicate", "reason_code": "ALREADY_EXTRACTED",
                "llm_calls": 0,
                "record_ids": list((processed.get(key) or {}).get("record_ids") or []),
                "record_count": 0, "blocked_count": 0,
            }
        # Re-read the barrier inside the write lock: the last check before any write
        # must reflect the durable forget/tombstone ledger, not a stale snapshot.
        barrier = load_barrier_readonly(root)
        if barrier.get("fail_closed"):
            return {"schema": SCHEMA_VERSION, "status": "rejected",
                    "reason_code": "FORGET_BARRIER_FAIL_CLOSED", "llm_calls": 0,
                    "record_ids": [], "record_count": 0, "blocked_count": 0}
        candidates = [
            record for record in extracted
            if not candidate_blocked(record, barrier, forget.get("terms") or [])
        ]
        # Conservative Ch.36B / Ch.40-44 / Ch.23 / v0.9 side effects: execute strictly inside lock
        # against the freshest barrier snapshot.
        action_results = run_state_actions(
            root, user_clean, turn_key=key, barrier=barrier,
            forget_intent=forget, now_iso=stamp, assistant_text=asst_clean,
        )
        # Ch.96 zero-guilt reality send-off state update (strictly barrier-gated).
        stored_sendoff = state.get("partner_reality_sendoff")
        if not isinstance(stored_sendoff, Mapping):
            stored_sendoff = None
        next_sendoff: Optional[dict[str, Any]] = dict(stored_sendoff) if stored_sendoff is not None else None
        sendoff_changed = False
        sendoff_purged = 0
        if next_sendoff is not None and bool(next_sendoff.get("active")):
            if _sendoff_blocked_by_barrier(next_sendoff, barrier, forget.get("terms") or []):
                next_sendoff = None
                sendoff_purged = 1
        if (
            not bool(forget.get("present"))
            and not _barrier_blocks_turn(barrier, user_clean)
            and sendoff_cue.get("detected")
        ):
            if sendoff_cue.get("kind") == "sendoff":
                cand_so = {
                    "record_id": "v09sendoff:" + _hash12(sendoff_cue["category"], sendoff_cue["excerpt_cn"], turn_id),
                    "active": True,
                    "state": "calm_sendoff",
                    "category": str(sendoff_cue["category"]),
                    "matched_cue_cn": str(sendoff_cue["matched_cue_cn"]),
                    "cue_label_cn": REALITY_SENDOFF_LABEL_CN,
                    "calm_note_cn": REALITY_SENDOFF_CALM_NOTE_CN,
                    "excerpt_cn": str(sendoff_cue["excerpt_cn"]),
                    "guilt_score": 0,
                    "zero_guilt": True,
                    "countdown_active": False,
                    "nagging_enabled": False,
                    "absence_penalty": 0,
                    "recorded_at": stamp,
                    "turn_id": str(turn_id or ""),
                    "message_id": str(message_id or ""),
                    "source_ref": str(source_ref or ""),
                }
                if not _sendoff_blocked_by_barrier(cand_so, barrier, forget.get("terms") or []):
                    next_sendoff = cand_so
                    sendoff_changed = True
                    action_results.append(
                        _action_result(
                            "daily_living",
                            "partner_reality_sendoff",
                            "applied",
                            reason_code="CH96_ZERO_GUILT_SENDOFF",
                            category=cand_so["category"],
                            cue_label_cn=REALITY_SENDOFF_LABEL_CN,
                        )
                    )
            elif sendoff_cue.get("kind") == "return_clear" and next_sendoff is not None and bool(next_sendoff.get("active")):
                next_sendoff = {
                    "active": False,
                    "state": "returned_calm",
                    "category": "",
                    "matched_cue_cn": str(sendoff_cue.get("matched_cue_cn") or ""),
                    "cue_label_cn": "",
                    "calm_note_cn": "",
                    "excerpt_cn": "",
                    "guilt_score": 0,
                    "zero_guilt": True,
                    "countdown_active": False,
                    "nagging_enabled": False,
                    "absence_penalty": 0,
                    "recorded_at": stamp,
                    "returned_at": stamp,
                }
                sendoff_changed = True
                action_results.append(
                    _action_result(
                        "daily_living",
                        "partner_reality_sendoff",
                        "applied",
                        reason_code="CH96_CALM_RETURN",
                    )
                )

        # Ch.92 explicit self-declared birthday (MM-DD only, never inferred; barrier-gated).
        stored_bday = state.get("partner_declared_birthday")
        if not isinstance(stored_bday, Mapping):
            stored_bday = None
        next_bday: Optional[dict[str, Any]] = dict(stored_bday) if stored_bday is not None else None
        bday_changed = False
        bday_purged = 0
        if next_bday is not None and next_bday.get("mmdd"):
            if _birthday_blocked_by_barrier(next_bday, barrier, forget.get("terms") or []):
                next_bday = None
                bday_purged = 1
        if (
            birthday_mmdd
            and not bool(forget.get("present"))
            and not _barrier_blocks_turn(barrier, user_clean)
        ):
            cand_bday = {
                "record_id": "v09birthday:" + birthday_mmdd,
                "mmdd": birthday_mmdd,
                "inferred": False,
                "source": "explicit_self_declared",
                "excerpt_cn": _clean_text(user_clean, max_len=64),
                "declared_at": stamp,
                "turn_id": str(turn_id or ""),
                "message_id": str(message_id or ""),
                "source_ref": str(source_ref or ""),
            }
            if not _birthday_blocked_by_barrier(cand_bday, barrier, forget.get("terms") or []):
                if next_bday is None or next_bday.get("mmdd") != birthday_mmdd:
                    next_bday = cand_bday
                    bday_changed = True
                    action_results.append(
                        _action_result(
                            "daily_living",
                            "partner_declared_birthday",
                            "applied",
                            reason_code="CH92_EXPLICIT_BIRTHDAY",
                            mmdd=birthday_mmdd,
                            inferred=False,
                        )
                    )

        blocked_count = len(extracted) - len(candidates)
        projection = _projection_after_barrier(state, barrier, forget.get("terms") or [])
        records = projection["records"]
        written: list[str] = []
        for record in candidates:
            rid = str(record.get("record_id") or "")
            if not rid or rid in records:
                continue
            records[rid] = record
            written.append(rid)
        if (
            not written
            and not action_results
            and not int(projection["removed"])
            and not sendoff_changed
            and not sendoff_purged
            and not bday_changed
            and not bday_purged
        ):
            return {
                "schema": SCHEMA_VERSION,
                "status": "noop",
                "reason_code": "FORGET_BLOCKED" if blocked_count else "NO_SIGNAL",
                "llm_calls": 0,
                "record_ids": [],
                "record_count": 0,
                "blocked_count": blocked_count,
                "forget_intent": bool(forget.get("present")),
                "actions": [],
                "action_count": 0,
            }
        processed = dict(processed)
        next_op_seq = int(state.get("next_op_seq") or 0) + 1
        processed[key] = {
            "op_seq": next_op_seq,
            "turn_id": str(turn_id or ""),
            "message_id": str(message_id or ""),
            "content_hash": content_digest,
            "record_ids": written,
            "extracted_at": stamp,
            "forget_intent": bool(forget.get("present")),
            "action_count": len(action_results),
        }
        if len(processed) > MAX_PROCESSED:
            evict_order = sorted(
                processed.items(),
                key=lambda kv: (
                    int((kv[1] or {}).get("op_seq") or 0) if isinstance(kv[1], Mapping) else 0,
                    str((kv[1] or {}).get("extracted_at") or "") if isinstance(kv[1], Mapping) else "",
                    str(kv[0]),
                ),
            )
            for old_key, _old_val in evict_order[: len(processed) - MAX_PROCESSED]:
                processed.pop(old_key, None)
        actions_map = state.get("actions") if isinstance(state.get("actions"), Mapping) else {}
        actions_map = dict(actions_map)
        actions_map[key] = list(action_results)
        if len(actions_map) > MAX_PROCESSED:
            keep_actions = [k for k in processed if k in actions_map]
            if len(keep_actions) >= MAX_PROCESSED:
                actions_map = {k: actions_map[k] for k in keep_actions[-MAX_PROCESSED:]}
            else:
                for old_key in sorted(actions_map)[: len(actions_map) - MAX_PROCESSED]:
                    actions_map.pop(old_key, None)
        ordered = list(records.items())
        ordered.sort(key=lambda item: str((item[1] or {}).get("extracted_at") or ""))
        if len(ordered) > MAX_RECORDS:
            ordered = ordered[-MAX_RECORDS:]
        out = {
            "schema": SCHEMA_VERSION,
            "revision": int(state.get("revision") or 0) + 1,
            "next_op_seq": next_op_seq,
            "processed": processed,
            "records": dict(ordered),
            "actions": actions_map,
            "partner_reality_sendoff": next_sendoff,
            "partner_declared_birthday": next_bday,
            "updated_at": stamp,
        }
        _tx.atomic_write_json(path, out, sort_keys=True)

    active_sendoff_out = (
        dict(next_sendoff)
        if isinstance(next_sendoff, Mapping) and bool(next_sendoff.get("active"))
        else _inactive_reality_sendoff()
    )
    active_bday_out = (
        {
            "declared": True,
            "mmdd": str(next_bday.get("mmdd") or ""),
            "inferred": False,
            "source": "explicit_self_declared",
            "declared_at": str(next_bday.get("declared_at") or ""),
        }
        if isinstance(next_bday, Mapping) and next_bday.get("mmdd")
        else {"declared": False, "mmdd": "", "inferred": False}
    )
    applied_state_action = any(
        isinstance(act, Mapping) and act.get("status") == "applied"
        for act in action_results
    )
    return {
        "schema": SCHEMA_VERSION,
        "status": "applied" if (written or sendoff_changed or bday_changed or applied_state_action) else "noop",
        "reason_code": (
            "WRITTEN"
            if written
            else (
                "CH96_REALITY_SENDOFF"
                if sendoff_changed
                else (
                    "CH92_EXPLICIT_BIRTHDAY"
                    if bday_changed
                    else (
                        "STATE_ACTION_APPLIED"
                        if applied_state_action
                        else ("FORGET_BLOCKED" if blocked_count else "NO_SIGNAL")
                    )
                )
            )
        ),
        "llm_calls": 0,
        "record_ids": written,
        "record_count": len(written),
        "blocked_count": blocked_count + int(projection["removed"]) + sendoff_purged + bday_purged,
        "forget_intent": bool(forget.get("present")),
        "actions": action_results,
        "action_count": len(action_results),
        "partner_reality_sendoff": active_sendoff_out,
        "partner_reality_busy_cue": (
            str(active_sendoff_out.get("cue_label_cn") or "")
            if bool(active_sendoff_out.get("active"))
            else ""
        ),
        "partner_declared_birthday": active_bday_out,
    }


__all__ = [
    "MID_TELLING_PHRASES",
    "REALITY_SENDOFF_BUSY_PHRASES",
    "REALITY_SENDOFF_CALM_NOTE_CN",
    "REALITY_SENDOFF_EXAM_PHRASES",
    "REALITY_SENDOFF_LABEL_CN",
    "REALITY_SENDOFF_OVERTIME_PHRASES",
    "REALITY_SENDOFF_RETURN_PHRASES",
    "REALITY_SENDOFF_TRIP_PHRASES",
    "SCHEMA_VERSION",
    "SHARED_MATERIAL_DROP_PHRASES",
    "SHARED_MATERIAL_WITHDRAW_PHRASES",
    "STATE_REL_PATH",
    "USER_RETRACTED_PHRASES",
    "VALID_KINDS",
    "candidate_blocked",
    "classify_schedule_pushback",
    "content_hash",
    "dedupe_key",
    "detect_behavior_repair_kind",
    "detect_declared_birthday",
    "detect_desire_arc_intervention",
    "detect_forget_intent",
    "detect_outside_scene_talk",
    "detect_reality_sendoff_cue",
    "detect_repair_bid_kind",
    "detect_scoped_teaching",
    "extract_signals",
    "load_barrier_readonly",
    "load_state_readonly",
    "read_partner_declared_birthday_zero_write",
    "read_partner_reality_sendoff_zero_write",
    "resolve_held_topic",
    "run_post_turn_extraction",
    "run_state_actions",
]
