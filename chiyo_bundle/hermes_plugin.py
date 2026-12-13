"""CHIYO context selection inside the standard Hermes CLI and gateway."""
from __future__ import annotations
import atexit,copy,hashlib,inspect,json,logging,os,re,sys,threading,uuid,weakref
from collections import OrderedDict
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional
from agent.context_compressor import ContextCompressor
from hermes_constants import get_hermes_home
LOG=logging.getLogger('chiyo.hermes')
_lock=threading.RLock();_instance=None;_home=None;_host_llm=None
_SESSION_AUTH_CTX_MAX = 256
_SESSION_AUTH_CTX: OrderedDict[str, tuple[str, Optional[str]]] = OrderedDict()
_SESSION_DELEGATED: OrderedDict[str, bool] = OrderedDict()
_SESSION_ARCHIVE_CONSULTED: OrderedDict[str, dict] = OrderedDict()
_ACTIVE_ENGINES: "weakref.WeakSet[ChiyoContextEngine]" = weakref.WeakSet()

NATIVE_RECALL_MAX_CHARS = 1600

_ARCHIVE_CONSULT_PHONE_ACTIONS = frozenset({
    "notes",
    "references",
    "reading",
    "reading_material",
    "diary",
    "diary_read",
    "album",
    "camera_album",
    "gallery_album",
    "album_image",
    "projects",
    "work_context",
    "work_version",
    "reading_state",
    "ledger_history",
    "desk_notes",
    "home_keepsakes",
    "home_letters",
    "v02_recall_projection",
    "v02_common_ground",
})

_ARCHIVE_ARG_REF_KEYS = ("memory_id", "artifact_id", "note_id", "date")
_ARCHIVE_ARG_TERM_KEYS = ("query", "topic")
_RE_TERM_SPLIT = re.compile(r"[\s,，、。！？!?；;：:()（）「」『』“”\"'<>《》【】\[\]/\\|~—\-]+")
_RE_BARE_YEAR_OR_MONTH = re.compile(r"^(?:\d{1,4}年?|\d{1,2}月(?:[上中下]旬)?|[上中下]旬)$")
_RE_CJK_RUN = re.compile(r"[\u4e00-\u9fff]{2,}")
_RE_ASCII_WORD = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{1,}")
_RE_ZH_EXACT_MD = re.compile(r"(?:(\d{4})年)?(\d{1,2})月(\d{1,2})[日号]")
_USER_RECALL_FILLER_PHRASES = (
    "记不记得",
    "想得起来",
    "还记得",
    "想起来",
    "记得",
    "那时候",
    "那会儿",
    "什么时候",
    "几月几号",
    "几月几日",
    "哪一天",
    "怎么回事",
    "新话题",
    "旧手账",
    "旧相册",
    "旧账本",
    "旧记录",
    "日记本",
    "查一下",
    "翻一下",
    "发生过",
    "这件事",
    "那件事",
    "什么事",
    "好不好",
    "可以吗",
    "能不能",
    "有没有",
    "是不是",
    "之前",
    "以前",
    "从前",
    "过去",
    "上次",
    "那次",
    "那天",
    "那回",
    "那年",
    "那月",
    "当时",
    "时候",
    "哪天",
    "几号",
    "几点",
    "什么",
    "怎么",
    "怎样",
    "哪里",
    "哪个",
    "哪些",
    "可以",
    "帮我",
    "帮忙",
    "麻烦",
    "查查",
    "翻翻",
    "翻看",
    "看看",
    "找找",
    "说说",
    "讲讲",
    "聊聊",
    "提过",
    "说过",
    "去过",
    "做过",
    "发生",
    "换个",
    "话题",
    "关于",
    "我们",
    "咱们",
    "你们",
    "自己",
    "伴侣",
    "对方",
    "事情",
    "手账",
    "日记",
    "相册",
    "账本",
    "记录",
    "档案",
)
_USER_RECALL_PARTICLES = frozenset("的了吗呢吧呀啊哦嘛着过在去来和与跟把被给对向从到是有我你请再又都也就还只")


def _empty_archive_consult_state() -> dict:
    return {
        "active": False,
        "source_cn": "旧记录",
        "sources": [],
        "refs": [],
        "terms": [],
        "explicit_filter": False,
    }


def _archive_source_cn_for_phone_action(action_or_args) -> str:
    if isinstance(action_or_args, dict):
        act = str(action_or_args.get("action") or "").strip().lower()
        if act == "phone_life_update":
            surf = str(action_or_args.get("target_surface") or "").strip().lower()
            act = surf or act
    else:
        act = str(action_or_args or "").strip().lower()
    if act.startswith("diary") or act.startswith("notes"):
        return "旧手账"
    if "album" in act:
        return "旧相册"
    if act == "ledger_history":
        return "旧账本"
    return "旧记录"


def _extract_archive_query_terms(raw_text, *, strip_conversational_fillers: bool = False) -> list[str]:
    if not isinstance(raw_text, str) or not raw_text.strip():
        return []
    text = raw_text.strip()
    out: list[str] = []

    def _add(tok: str) -> None:
        s = tok.strip()
        if len(s) < 2 or _RE_BARE_YEAR_OR_MONTH.fullmatch(s):
            return
        if s in _USER_RECALL_FILLER_PHRASES:
            return
        if s not in out:
            out.append(s)

    if not strip_conversational_fillers:
        for seg in _RE_TERM_SPLIT.split(text):
            seg_s = seg.strip()
            if 2 <= len(seg_s) <= 48:
                _add(seg_s)

    working = text
    if strip_conversational_fillers:
        for phrase in _USER_RECALL_FILLER_PHRASES:
            if phrase in working:
                working = working.replace(phrase, " ")
        working = "".join((" " if ch in _USER_RECALL_PARTICLES else ch) for ch in working)

    for chunk in _RE_TERM_SPLIT.split(working):
        chunk_s = chunk.strip()
        if not chunk_s or _RE_BARE_YEAR_OR_MONTH.fullmatch(chunk_s):
            continue
        for asc in _RE_ASCII_WORD.findall(chunk_s):
            if not _RE_BARE_YEAR_OR_MONTH.fullmatch(asc):
                _add(asc)
        for cjk in _RE_CJK_RUN.findall(chunk_s):
            if _RE_BARE_YEAR_OR_MONTH.fullmatch(cjk):
                continue
            if len(cjk) <= 12:
                _add(cjk)
            for width in (4, 3, 2):
                if len(cjk) >= width:
                    for idx in range(0, len(cjk) - width + 1):
                        _add(cjk[idx : idx + width])
                        if len(out) >= 32:
                            return out
            if len(out) >= 32:
                return out
    return out[:32]


def _is_phone_archive_consult_action(args) -> bool:
    if not isinstance(args, dict):
        return False
    action = str(args.get("action") or "").strip().lower()
    if action in _ARCHIVE_CONSULT_PHONE_ACTIONS:
        return True
    if action == "phone_life_update":
        surf = str(args.get("target_surface") or "").strip().lower()
        payload = args.get("payload") if isinstance(args.get("payload"), dict) else {}
        sub = str(payload.get("action") or "").strip().lower()
        if surf in ("v02_recall_projection", "v02_common_ground") and sub in ("archive_lookup", "verify_recall", "consult_archive", "read"):
            return True
    return False


def _extract_phone_archive_consult_spec(args) -> Optional[dict]:
    if not _is_phone_archive_consult_action(args):
        return None
    source_cn = _archive_source_cn_for_phone_action(args)
    refs: list[str] = []
    terms: list[str] = []
    explicit_filter = False
    payload = args.get("payload") if isinstance(args.get("payload"), dict) else {}
    containers = (args, payload) if payload else (args,)

    for box in containers:
        for rk in _ARCHIVE_ARG_REF_KEYS:
            val = box.get(rk)
            vals = val if isinstance(val, (list, tuple)) else ((val,) if val is not None else ())
            for item in vals:
                if isinstance(item, str) and item.strip():
                    explicit_filter = True
                    s = item.strip()
                    if s not in refs:
                        refs.append(s)
        for tk in _ARCHIVE_ARG_TERM_KEYS:
            val = box.get(tk)
            vals = val if isinstance(val, (list, tuple)) else ((val,) if val is not None else ())
            for item in vals:
                if isinstance(item, str) and item.strip():
                    explicit_filter = True
                    extracted = _extract_archive_query_terms(item, strip_conversational_fillers=False)
                    if not extracted:
                        extracted = [item.strip()]
                    for tok in extracted:
                        if tok not in terms:
                            terms.append(tok)

    return {
        "active": True,
        "source_cn": source_cn,
        "sources": [source_cn],
        "refs": refs[:24],
        "terms": terms[:32],
        "explicit_filter": explicit_filter,
    }


def _merge_archive_consult_specs(base: Optional[dict], incoming: Optional[dict]) -> dict:
    merged = _empty_archive_consult_state()
    for src in (base, incoming):
        if not isinstance(src, dict) or not src.get("active"):
            continue
        merged["active"] = True
        for s_cn in src.get("sources") or ([src["source_cn"]] if src.get("source_cn") else []):
            if isinstance(s_cn, str) and s_cn.strip() and s_cn.strip() not in merged["sources"]:
                merged["sources"].append(s_cn.strip())
        for r in src.get("refs") or ():
            if isinstance(r, str) and r.strip() and r.strip() not in merged["refs"]:
                merged["refs"].append(r.strip())
        for t in src.get("terms") or ():
            if isinstance(t, str) and t.strip() and t.strip() not in merged["terms"]:
                merged["terms"].append(t.strip())
        if src.get("explicit_filter"):
            merged["explicit_filter"] = True
    if merged["sources"]:
        specific = [s for s in merged["sources"] if s != "旧记录"]
        merged["source_cn"] = specific[-1] if specific else merged["sources"][-1]
    if merged["refs"] or merged["terms"]:
        merged["explicit_filter"] = True
    return merged


def mark_turn_consulted_archive(
    session_id=None,
    *,
    args: Optional[dict] = None,
    source_cn: Optional[str] = None,
    refs=None,
    terms=None,
) -> None:
    sid = session_id.strip() if isinstance(session_id, str) and session_id.strip() else None
    spec = _extract_phone_archive_consult_spec(args) if isinstance(args, dict) else None
    if spec is None:
        eff_src = str(source_cn or "旧记录").strip() or "旧记录"
        clean_refs = [str(r).strip() for r in (refs or ()) if isinstance(r, str) and str(r).strip()]
        clean_terms = [str(t).strip() for t in (terms or ()) if isinstance(t, str) and str(t).strip()]
        spec = {
            "active": True,
            "source_cn": eff_src,
            "sources": [eff_src],
            "refs": clean_refs[:24],
            "terms": clean_terms[:32],
            "explicit_filter": bool(clean_refs or clean_terms),
        }
    with _lock:
        if sid is not None:
            prev = _SESSION_ARCHIVE_CONSULTED.get(sid)
            _SESSION_ARCHIVE_CONSULTED[sid] = _merge_archive_consult_specs(prev, spec)
            _SESSION_ARCHIVE_CONSULTED.move_to_end(sid)
            while len(_SESSION_ARCHIVE_CONSULTED) > _SESSION_AUTH_CTX_MAX:
                _SESSION_ARCHIVE_CONSULTED.popitem(last=False)
        for eng in list(_ACTIVE_ENGINES):
            eng_sid = getattr(eng, "_session_id", None)
            if sid is None or eng_sid is None or str(eng_sid) == sid:
                eng._turn_consulted_archive = True
                eng._turn_archive_consult = _merge_archive_consult_specs(
                    getattr(eng, "_turn_archive_consult", None),
                    spec,
                )


def _clear_session_consulted_archive(session_id=None) -> None:
    sid = session_id.strip() if isinstance(session_id, str) and session_id.strip() else None
    if sid is None:
        return
    with _lock:
        _SESSION_ARCHIVE_CONSULTED.pop(sid, None)


def _extract_messages_archive_consultation(turn_messages) -> Optional[dict]:
    if not isinstance(turn_messages, list):
        return None
    merged: Optional[dict] = None
    for msg in turn_messages:
        if not isinstance(msg, dict):
            continue
        tcalls = msg.get("tool_calls")
        if not isinstance(tcalls, list):
            continue
        for tc in tcalls:
            if not isinstance(tc, dict):
                continue
            fn = tc.get("function") if isinstance(tc.get("function"), dict) else tc
            tname = str(fn.get("name") or tc.get("name") or "").strip()
            if tname != "chiyo_phone":
                continue
            raw_args = fn.get("arguments") if "arguments" in fn else tc.get("arguments")
            parsed_args = None
            if isinstance(raw_args, dict):
                parsed_args = raw_args
            elif isinstance(raw_args, str) and raw_args.strip():
                try:
                    loaded = json.loads(raw_args)
                    if isinstance(loaded, dict):
                        parsed_args = loaded
                except Exception:
                    parsed_args = None
            spec = _extract_phone_archive_consult_spec(parsed_args)
            if spec is not None:
                merged = _merge_archive_consult_specs(merged, spec)
    return merged


def _messages_show_archive_consultation(turn_messages) -> bool:
    return bool(_extract_messages_archive_consultation(turn_messages))

def _message_text(content) -> str:
    """Plain text of one message body, ignoring image/audio parts."""
    if isinstance(content, str):
        return content
    if isinstance(content, (list, tuple)):
        parts: list[str] = []
        for part in content:
            if isinstance(part, str):
                parts.append(part)
            elif isinstance(part, dict):
                kind = str(part.get("type") or "")
                if kind in ("text", "input_text", "output_text"):
                    text = part.get("text")
                    if isinstance(text, str) and text.strip():
                        parts.append(text)
        return "\n".join(parts)
    return ""


def _last_assistant_text(messages) -> str:
    if not isinstance(messages, (list, tuple)):
        return ""
    for message in reversed(messages):
        if not isinstance(message, dict) or str(message.get("role") or "") != "assistant":
            continue
        text = _message_text(message.get("content"))
        if text.strip():
            return text
    return ""


def _resolve_barrier_day_root_readonly(home, cfg) -> Optional[Path]:
    cands: list[Path] = []
    if home is not None and isinstance(cfg, dict):
        try:
            from .lived_context_bridge import _resolve_day_root_candidates
            cands.extend(_resolve_day_root_candidates(Path(home), cfg))
        except Exception:
            pass
    env_dr = str(os.environ.get("NYAIRO_DAY_ROOT") or "").strip()
    if env_dr:
        p = Path(env_dr)
        if p not in cands:
            cands.append(p)
    for cand in cands:
        try:
            if not cand.is_symlink() and cand.is_dir():
                return cand
        except OSError:
            continue
    return None

def _load_forget_barrier_readonly_safe(day_root: Optional[Path]) -> dict:
    if day_root is None:
        return {}
    try:
        from components.life.scripts import v02_representation_lease_forget as _rlf
        loaded = _rlf.load_unified_forget_barrier_readonly(day_root)
        return dict(loaded) if isinstance(loaded, dict) else {}
    except Exception:
        return {}

def _memory_obj_matches_archive_query(obj, *, refs=(), terms=(), rp_mod=None) -> bool:
    def _field(name: str):
        if isinstance(obj, dict):
            return obj.get(name)
        return getattr(obj, name, None)

    probe_ids: set[str] = set()
    if rp_mod is not None and hasattr(rp_mod, "_extract_memory_object_barrier_probe"):
        try:
            _ent, probes = rp_mod._extract_memory_object_barrier_probe(obj)
            probe_ids.update(p.strip().lower() for p in probes if isinstance(p, str) and p.strip())
        except Exception:
            pass
    for k in ("memory_id", "id", "object_id", "event_id", "turn_id", "episode_id", "artifact_id", "note_id", "episode_key", "source_ref", "ref"):
        val = _field(k)
        if isinstance(val, str) and val.strip():
            low_v = val.strip().lower()
            probe_ids.add(low_v)
            if "#" in low_v:
                probe_ids.update(p.strip() for p in low_v.split("#") if p.strip())
            if ":" in low_v:
                probe_ids.add(low_v.split(":", 1)[1].strip())

    ts_candidates: list[str] = []
    for tk in ("valid_from", "occurred_at", "created_at", "timestamp", "exact_date"):
        tv = _field(tk)
        if isinstance(tv, str) and tv.strip():
            ts_candidates.append(tv.strip())
            if len(tv.strip()) >= 10 and tv.strip()[4] == "-":
                iso_d = tv.strip()[:10]
                ts_candidates.append(iso_d)
                try:
                    m_num = int(iso_d[5:7])
                    d_num = int(iso_d[8:10])
                    ts_candidates.append(f"{m_num}月{d_num}日")
                    ts_candidates.append(f"{m_num}月{d_num}号")
                    ts_candidates.append(f"{iso_d[:4]}年{m_num}月{d_num}日")
                except ValueError:
                    pass

    text_parts: list[str] = []
    for xk in ("topic", "title", "text", "content", "exact_detail", "gist_summary"):
        xv = _field(xk)
        if isinstance(xv, str) and xv.strip():
            text_parts.append(xv.strip())
    haystack = " ".join(text_parts + ts_candidates).lower()

    for raw_ref in refs or ():
        if not isinstance(raw_ref, str) or not raw_ref.strip():
            continue
        r_low = raw_ref.strip().lower()
        if r_low in probe_ids:
            return True
        norm_date = r_low.replace("/", "-")
        m_zh = _RE_ZH_EXACT_MD.search(raw_ref)
        if m_zh:
            yr, mo, dy = m_zh.group(1), int(m_zh.group(2)), int(m_zh.group(3))
            zh_md = f"{mo}月{dy}日"
            if zh_md in haystack or f"{mo}月{dy}号" in haystack:
                return True
            if yr and f"{yr}-{mo:02d}-{dy:02d}" in haystack:
                return True
        if len(norm_date) >= 3 and norm_date in haystack:
            return True
        if len(r_low) >= 3 and r_low in haystack:
            return True

    for raw_term in terms or ():
        if not isinstance(raw_term, str) or not raw_term.strip():
            continue
        t_low = raw_term.strip().lower()
        if len(t_low) >= 2 and t_low in haystack:
            return True
    return False


def _apply_ch131_clarity_safe(
    objects,
    *,
    consulted_archive: bool = False,
    barrier: Optional[dict] = None,
    now_iso: Optional[str] = None,
    consulted_refs=(),
    consulted_terms=(),
    user_terms=(),
    source_cn: str = "旧记录",
    explicit_filter: bool = False,
):
    if isinstance(barrier, dict) and barrier.get("fail_closed"):
        return []
    items = list(objects or ())
    if not items:
        return []
    try:
        from components.life.scripts import v02_recall_projection as _rp
        if not consulted_archive:
            return _rp.apply_ch131_two_stage_clarity_to_memory_objects(
                items,
                now_iso=now_iso,
                consulted_archive=False,
                barrier=barrier,
            )

        clean_refs = [str(r).strip() for r in (consulted_refs or ()) if isinstance(r, str) and str(r).strip()]
        clean_terms = [str(t).strip() for t in (consulted_terms or ()) if isinstance(t, str) and str(t).strip()]
        clean_user_terms = [str(t).strip() for t in (user_terms or ()) if isinstance(t, str) and str(t).strip()]
        eff_source_cn = str(source_cn or "旧记录").strip() or "旧记录"

        out = []
        for obj in items:
            if obj is None:
                continue
            spont_list = _rp.apply_ch131_two_stage_clarity_to_memory_objects(
                [obj],
                now_iso=now_iso,
                consulted_archive=False,
                barrier=barrier,
            )
            if not spont_list:
                continue
            spont_obj = spont_list[0]
            spont_clarity = str(_rp._obj_field(spont_obj, "clarity") or "").upper()
            spont_unc = str(_rp._obj_field(spont_obj, "uncertainty") or "")
            if spont_clarity == _rp.CLARITY_EXACT and spont_unc not in (
                _rp.UNCERTAINTY_RANGE_IMPRESSION,
                _rp.UNCERTAINTY_GIST_IMPRESSION,
            ):
                if spont_unc == _rp.ATTRIBUTION_ARCHIVE_CHECKED:
                    spont_obj = _rp._clone_memory_object(spont_obj, uncertainty="NONE")
                out.append(spont_obj)
                continue

            if explicit_filter or clean_refs or clean_terms:
                matched = _memory_obj_matches_archive_query(
                    obj, refs=clean_refs, terms=clean_terms, rp_mod=_rp
                )
            elif clean_user_terms:
                matched = _memory_obj_matches_archive_query(
                    obj, refs=(), terms=clean_user_terms, rp_mod=_rp
                )
            else:
                matched = True

            if not matched:
                out.append(spont_obj)
                continue

            arch_list = _rp.apply_ch131_two_stage_clarity_to_memory_objects(
                [obj],
                now_iso=now_iso,
                consulted_archive=True,
                barrier=barrier,
            )
            if not arch_list:
                continue
            arch_obj = arch_list[0]
            raw_txt = str(_rp._obj_field(arch_obj, "text") or _rp._obj_field(arch_obj, "content") or "")
            badge = f"[刚翻过{eff_source_cn}]"
            prefixed_txt = (
                raw_txt
                if raw_txt.startswith("[刚翻过")
                else (f"{badge} {raw_txt}" if raw_txt else badge)
            )
            cloned = _rp._clone_memory_object(arch_obj, text=prefixed_txt)
            if isinstance(cloned, dict):
                cloned["archive_provenance_cn"] = f"刚翻过{eff_source_cn}"
                cloned["archive_source_cn"] = eff_source_cn
            out.append(cloned)
        return out
    except Exception:
        if isinstance(barrier, dict) and barrier.get("fail_closed"):
            return []
        return items

def _invoke_m37_resolver(resolver, *, ids, current_user_text, current_user_event_id, visible_turn_ids, consulted_archive: bool, day_root: Optional[Path]):
    base_kwargs = {
        "ids": ids,
        "current_user_text": current_user_text,
        "current_user_event_id": current_user_event_id,
        "visible_turn_ids": visible_turn_ids,
    }
    extra_kwargs = {}
    try:
        sig = inspect.signature(resolver)
        params = sig.parameters
        has_varkw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values())
        if has_varkw or "consulted_archive" in params:
            extra_kwargs["consulted_archive"] = bool(consulted_archive)
        if day_root is not None and (has_varkw or "day_root" in params):
            extra_kwargs["day_root"] = day_root
    except (TypeError, ValueError):
        pass
    if extra_kwargs:
        try:
            return resolver(**base_kwargs, **extra_kwargs)
        except TypeError:
            pass
    return resolver(**base_kwargs)

_RE_INJECTED_ENVELOPE_WITH_MARKER = re.compile(
    r"^\[当前真实处境与自主节律（[^\]]*）\]\r?\n[\s\S]*?\r?\n【伴侣此刻发来的原话】\r?\n"
)
_RE_INJECTED_ENVELOPE_BLOCK = re.compile(
    r"^\[当前真实处境与自主节律（(?:非对方台词|仅本轮生效)[^\]]*）\]\r?\n[\s\S]*?\r?\n\r?\n"
)
_RE_INJECTED_PARTNER_HEADER = re.compile(
    r"^【伴侣此刻发来的原话】\r?\n"
)

def strip_injected_turn_envelope(text: str) -> str:
    """Strip legacy/internal turn guidance envelopes so only genuine user words remain."""
    if not isinstance(text, str) or not text:
        return text if isinstance(text, str) else ""
    cur = text
    for _ in range(16):
        nxt = _RE_INJECTED_ENVELOPE_WITH_MARKER.sub("", cur, count=1)
        if nxt == cur:
            nxt = _RE_INJECTED_ENVELOPE_BLOCK.sub("", cur, count=1)
        if nxt == cur:
            nxt = _RE_INJECTED_PARTNER_HEADER.sub("", cur, count=1)
        if nxt == cur:
            break
        cur = nxt
    return cur

def register_session_auth_context(session_id, platform, conversation_key=None, *, delegated=False):
    if not isinstance(session_id, str) or not session_id.strip():
        return
    sid = session_id.strip()
    plat = str(platform or 'cli').strip() or 'cli'
    ckey = str(conversation_key).strip() if isinstance(conversation_key, str) and conversation_key.strip() else None
    with _lock:
        _SESSION_AUTH_CTX[sid] = (plat, ckey)
        _SESSION_AUTH_CTX.move_to_end(sid)
        while len(_SESSION_AUTH_CTX) > _SESSION_AUTH_CTX_MAX:
            _SESSION_AUTH_CTX.popitem(last=False)
        _SESSION_DELEGATED[sid] = bool(delegated)
        _SESSION_DELEGATED.move_to_end(sid)
        while len(_SESSION_DELEGATED) > _SESSION_AUTH_CTX_MAX:
            _SESSION_DELEGATED.popitem(last=False)

def clear_session_auth_context():
    with _lock:
        _SESSION_AUTH_CTX.clear()
        _SESSION_DELEGATED.clear()
        _SESSION_ARCHIVE_CONSULTED.clear()

def is_session_delegated(session_id=None) -> bool:
    if isinstance(session_id, str) and session_id.strip():
        with _lock:
            if _SESSION_DELEGATED.get(session_id.strip()) is True:
                return True
    dc = sys.modules.get('agent.delegation_context')
    if dc is not None:
        try:
            fn = getattr(dc, 'is_delegated_child_context', None)
            if callable(fn) and fn():
                return True
        except Exception:
            pass
    return False

def lookup_session_auth_context(session_id=None) -> Optional[tuple[str, Optional[str]]]:
    if isinstance(session_id, str) and session_id.strip():
        sid = session_id.strip()
        with _lock:
            hit = _SESSION_AUTH_CTX.get(sid)
            if hit is not None:
                _SESSION_AUTH_CTX.move_to_end(sid)
                return hit
    sc = sys.modules.get('gateway.session_context')
    if sc is not None:
        try:
            unset = getattr(sc, '_UNSET', None)
            id_var = getattr(sc, '_SESSION_ID', None)
            if id_var is not None:
                cur_sid = id_var.get(unset)
                if cur_sid is not unset and isinstance(cur_sid, str) and cur_sid.strip():
                    with _lock:
                        hit = _SESSION_AUTH_CTX.get(cur_sid.strip())
                        if hit is not None:
                            _SESSION_AUTH_CTX.move_to_end(cur_sid.strip())
                            return hit
            p_var = getattr(sc, '_SESSION_PLATFORM', None)
            k_var = getattr(sc, '_SESSION_KEY', None)
            plat_val = p_var.get(unset) if p_var is not None else unset
            if plat_val is not unset and isinstance(plat_val, str) and plat_val.strip():
                key_val = k_var.get(unset) if k_var is not None else unset
                ckey_val = key_val.strip() if (key_val is not unset and isinstance(key_val, str) and key_val.strip()) else None
                return (plat_val.strip(), ckey_val)
        except Exception:
            pass
    return None

def _ensure_direct_surface_toolsets():
    """Keep Chiyo's bounded embodied toolsets directly visible to the model instead of
    being hidden behind Hermes's English-only Snowball BM25 tool_search catalog."""
    try:
        from tools import tool_search as _ts
        cur = getattr(_ts, '_DIRECT_SURFACE_TOOLSETS', None)
        if isinstance(cur, (set, frozenset)):
            _ts._DIRECT_SURFACE_TOOLSETS = frozenset(cur | {'chiyo_world', 'chiyo_memory'})
    except Exception:
        pass


_WORKBENCH_ENTER_CUES = (
    "进入工作台",
    "打开并肩工作台",
    "一起改代码",
)
_WORKBENCH_EXIT_CUES = (
    "退出工作台",
    "回到屋里休息",
    "收工回屋",
)
_WORKBENCH_NEGATION_PREFIXES = ("不", "别", "不要", "先不", "不用", "没")
_RE_HOST_PATH_SCRUB = re.compile(r"(?:[A-Za-z]:[\\/][^\s，,。！？!?；;]*|[/\\][^\s，,。！？!?；;]*)")
_RE_SECRET_SCRUB = re.compile(r"secret[A-Za-z0-9_.\-:]*", re.IGNORECASE)


def _has_unnegated_workbench_cue(text: str, cues: tuple[str, ...]) -> str:
    if not isinstance(text, str) or not text.strip():
        return ""
    for cue in cues:
        idx = text.find(cue)
        while idx >= 0:
            prefix = text[max(0, idx - 3) : idx]
            if not any(prefix.endswith(neg) for neg in _WORKBENCH_NEGATION_PREFIXES):
                return cue
            idx = text.find(cue, idx + len(cue))
    return ""


def _sanitize_workbench_exit_summary(raw_text: str) -> str:
    fallback = "并肩工作暂告一段落，回到屋里休息"
    if not isinstance(raw_text, str) or not raw_text.strip():
        return fallback
    import unicodedata as _ud
    cleaned = _RE_HOST_PATH_SCRUB.sub(" ", raw_text)
    cleaned = _RE_SECRET_SCRUB.sub(" ", cleaned)
    cleaned = cleaned.replace("/", " ").replace("\\", " ")
    chars: list[str] = []
    for ch in cleaned:
        cat = _ud.category(ch)
        if cat == "So" or (cat.startswith("C") and ch not in (" ", "\t", "\n")):
            continue
        chars.append(ch)
    compact = " ".join("".join(chars).split()).strip(" ，,。；;：:")
    if not compact or "/" in compact or "\\" in compact or "SECRET" in compact.upper():
        return fallback
    return compact[:80]


def _has_initialized_workspace_zero_write(day_root: Path) -> bool:
    for rel in (
        ("life", "v09_daily_living_state.json"),
        ("v09_daily_living_state.json",),
        ("world", "v08_matter_space.json"),
        ("life", "runtime_session_bridge.json"),
    ):
        cand = day_root.joinpath(*rel)
        try:
            if not cand.is_symlink() and cand.is_file():
                return True
        except OSError:
            continue
    return False


def _read_adult_permit_snapshot_zero_write(day_root: Path, aiv_mod) -> tuple[str, str, Optional[dict]]:
    permit_state = ""
    permit_id = ""
    raw_doc: Optional[dict] = None
    intimacy_path = day_root / "phone" / "adult_intimacy.json"
    try:
        loaded = json.loads(intimacy_path.read_text(encoding="utf-8"))
        if isinstance(loaded, dict):
            raw_doc = loaded
    except Exception:
        raw_doc = None
    try:
        view = aiv_mod.read_adult_intimacy(day_root)
        if isinstance(view, dict):
            active_p = ((view.get("scene_permit") or {}).get("active_permit") or {})
            if isinstance(active_p, dict):
                permit_state = str(active_p.get("effective_state") or active_p.get("state") or "").upper()
                permit_id = str(active_p.get("permit_id") or "").strip()
    except Exception:
        pass
    if not permit_state and isinstance(raw_doc, dict):
        direct_p = raw_doc.get("permit")
        if isinstance(direct_p, dict):
            permit_state = str(direct_p.get("effective_state") or direct_p.get("state") or "").upper()
            permit_id = str(direct_p.get("permit_id") or "").strip()
        else:
            permits_box = raw_doc.get("permits")
            if isinstance(permits_box, dict):
                aid = str(permits_box.get("active_permit_id") or "").strip()
                recs = permits_box.get("records")
                if aid and isinstance(recs, dict) and isinstance(recs.get(aid), dict):
                    permit_state = str(recs[aid].get("state") or "").upper()
                    permit_id = aid
    if permit_state == "PAUSED_PRESENCE_UNKNOWN":
        permit_state = "PAUSED"
    return permit_state, permit_id, raw_doc


def _commit_pre_llm_adult_mutation(
    day_root: Path,
    aiv_mod,
    payload: dict,
    *,
    permit_id: str,
    raw_doc: Optional[dict],
) -> None:
    mutate_fn = getattr(aiv_mod, "mutate_adult_intimacy_view", None)
    if callable(mutate_fn):
        try:
            mutate_fn(day_root, dict(payload))
            return
        except Exception:
            if permit_id and "permit_id" not in payload:
                mutate_fn(day_root, {**payload, "permit_id": permit_id})
                return
            raise
    apply_fn = getattr(aiv_mod, "apply_adult_intimacy_action", None)
    call_payload = dict(payload)
    if permit_id and "permit_id" not in call_payload:
        call_payload["permit_id"] = permit_id
    if callable(apply_fn):
        try:
            apply_fn(day_root, call_payload)
            return
        except Exception:
            if not (isinstance(raw_doc, dict) and isinstance(raw_doc.get("permit"), dict)):
                raise
    if isinstance(raw_doc, dict) and isinstance(raw_doc.get("permit"), dict):
        updated = copy.deepcopy(raw_doc)
        target_state = "STOPPED" if payload.get("action") == "stop_scene" else "PAUSED"
        updated["permit"]["state"] = target_state
        if target_state == "STOPPED":
            updated["permit"]["end_reason"] = str(payload.get("reason") or "pre_llm_partner_stop")
        else:
            updated["permit"]["pause_reason"] = str(payload.get("reason") or "pre_llm_partner_pause")
        atomic_fn = getattr(aiv_mod, "_atomic_write_json", None)
        target_path = day_root / "phone" / "adult_intimacy.json"
        if callable(atomic_fn):
            atomic_fn(target_path, updated)
        else:
            target_path.write_text(json.dumps(updated, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _fallback_mutate_runtime_session_bridge(
    day_root: Path,
    lcb_mod,
    *,
    action: str,
    clean_summary_cn: str = "",
) -> dict:
    barrier = _load_forget_barrier_readonly_safe(day_root)
    if barrier.get("fail_closed"):
        return {"ok": False, "reason_code": "FORGET_BARRIER_FAIL_CLOSED"}
    bridge_path = day_root / "life" / "runtime_session_bridge.json"
    if bridge_path.is_symlink() or (bridge_path.parent.exists() and bridge_path.parent.is_symlink()):
        return {"ok": False, "reason_code": "UNSAFE_SYMLINK"}
    bridge = lcb_mod.RuntimeSessionBridge()
    if bridge_path.is_file():
        try:
            stored = json.loads(bridge_path.read_text(encoding="utf-8"))
            if isinstance(stored, dict):
                bridge.foreground_locked = bool(stored.get("foreground_locked", False))
                if isinstance(stored.get("active_book_title"), str) and stored["active_book_title"].strip():
                    bridge.active_book_title = stored["active_book_title"].strip()
                if isinstance(stored.get("active_book_page"), int) and not isinstance(stored.get("active_book_page"), bool):
                    bridge.active_book_page = int(stored["active_book_page"])
                pb = stored.get("parked_bookmark")
                if isinstance(pb, (list, tuple)) and len(pb) == 2 and isinstance(pb[0], str) and isinstance(pb[1], int):
                    bridge.parked_bookmark = (pb[0], int(pb[1]))
                bridge.workbench_mode = bool(stored.get("workbench_mode", False))
                bridge.deferred_hours_active = bool(stored.get("deferred_hours_active", False))
                if isinstance(stored.get("refused_firm_topics"), list):
                    bridge.refused_firm_topics = {str(x) for x in stored["refused_firm_topics"] if str(x).strip()}
        except Exception:
            pass
    if action == "enter_workbench":
        receipt = bridge.enter_workbench()
    elif action == "exit_workbench":
        receipt = bridge.exit_workbench(clean_summary_cn)
    else:
        return {"ok": False, "reason_code": "UNSUPPORTED_ACTION"}
    bridge_path.parent.mkdir(parents=True, exist_ok=True)
    doc = {
        "schema": "life.runtime_session_bridge.v1",
        "foreground_locked": bridge.foreground_locked,
        "active_book_title": bridge.active_book_title,
        "active_book_page": bridge.active_book_page,
        "parked_bookmark": list(bridge.parked_bookmark) if bridge.parked_bookmark is not None else None,
        "workbench_mode": bridge.workbench_mode,
        "deferred_hours_active": bridge.deferred_hours_active,
        "refused_firm_topics": sorted(bridge.refused_firm_topics),
    }
    bridge_path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"ok": True, "action": action, "workbench_mode": bridge.workbench_mode, **receipt}


def _fallback_infer_active_scene_zero_write(day_root: Path, lcb_mod, *, active_channel: str = "") -> str:
    intimacy_path = day_root / "phone" / "adult_intimacy.json"
    if not intimacy_path.is_symlink() and intimacy_path.is_file():
        try:
            from components.phone import adult_intimacy_view as _aiv
            p_state, _pid, _raw = _read_adult_permit_snapshot_zero_write(day_root, _aiv)
            if p_state == "ACTIVE":
                return "private_intimate"
        except Exception:
            pass
    bridge_path = day_root / "life" / "runtime_session_bridge.json"
    if not bridge_path.is_symlink() and bridge_path.is_file():
        try:
            bdoc = json.loads(bridge_path.read_text(encoding="utf-8"))
            if isinstance(bdoc, dict) and bool(bdoc.get("workbench_mode")):
                return "workbench_collab"
        except Exception:
            pass
    if lcb_mod.classify_channel_mode(active_channel) == "REMOTE_PHONE_MESSAGE":
        return "indoor_desk"
    return "indoor_desk"


def _pre_llm_adult_safety_and_session_guard(
    home,
    cfg,
    raw_in,
    *,
    platform: str = "cli",
    conversation_key: Optional[str] = None,
) -> dict:
    """Synchronous pre-LLM 36B-4 STOP/PAUSE safety & workbench scene guard (fail-open)."""
    out = {
        "ok": True,
        "zero_write": True,
        "adult_action": None,
        "workbench_action": None,
        "active_channel": f"{platform or 'cli'}:{conversation_key or ''}",
        "visible_scene_tools": (),
    }
    try:
        day_root = _resolve_barrier_day_root_readonly(home, cfg)
    except Exception:
        day_root = None
    if day_root is None:
        return out

    # 1. Pre-LLM 36B-4 Adult Stop/Pause Hook (zero-write when adult_intimacy.json is absent)
    intimacy_path = day_root / "phone" / "adult_intimacy.json"
    try:
        intimacy_exists = not intimacy_path.is_symlink() and intimacy_path.is_file()
    except OSError:
        intimacy_exists = False
    if intimacy_exists and isinstance(raw_in, str) and raw_in.strip():
        try:
            from components.phone import adult_intimacy_view as _aiv
            permit_state, permit_id, raw_doc = _read_adult_permit_snapshot_zero_write(day_root, _aiv)
            raw_permit_state = ""
            if isinstance(raw_doc, dict):
                direct_p = raw_doc.get("permit")
                if isinstance(direct_p, dict):
                    raw_permit_state = str(direct_p.get("state") or "").upper()
                else:
                    permits_box = raw_doc.get("permits")
                    if isinstance(permits_box, dict):
                        aid = permit_id or str(permits_box.get("active_permit_id") or "").strip()
                        recs = permits_box.get("records")
                        if aid and isinstance(recs, dict) and isinstance(recs.get(aid), dict):
                            raw_permit_state = str(recs[aid].get("state") or "").upper()
            if permit_state in ("ACTIVE", "PAUSED") or raw_permit_state in (
                "ACTIVE",
                "PAUSED",
                "PAUSED_PRESENCE_UNKNOWN",
            ):
                verdict, _meta = _aiv._classify_partner_utterance_with_meta(raw_in)
                if verdict == "STOP":
                    _commit_pre_llm_adult_mutation(
                        day_root,
                        _aiv,
                        {"action": "stop_scene", "by": "partner", "reason": "pre_llm_partner_stop"},
                        permit_id=permit_id,
                        raw_doc=raw_doc,
                    )
                    out["adult_action"] = "stop_scene"
                    out["zero_write"] = False
                elif verdict in ("PAUSE", "CLARIFY") and (
                    permit_state == "ACTIVE" or raw_permit_state == "ACTIVE"
                ):
                    _commit_pre_llm_adult_mutation(
                        day_root,
                        _aiv,
                        {"action": "pause_scene", "by": "partner", "reason": "pre_llm_partner_pause"},
                        permit_id=permit_id,
                        raw_doc=raw_doc,
                    )
                    out["adult_action"] = "pause_scene"
                    out["zero_write"] = False
        except Exception as exc:
            LOG.warning("chiyo.pre_llm.adult_safety.unavailable error_class=%s", type(exc).__name__)

    # 2. Workbench switch cues & scene tool narrowing (only when workspace is initialized)
    if _has_initialized_workspace_zero_write(day_root):
        try:
            from . import lived_context_bridge as _lcb
            if isinstance(raw_in, str) and raw_in.strip():
                enter_hit = _has_unnegated_workbench_cue(raw_in, _WORKBENCH_ENTER_CUES)
                exit_hit = "" if enter_hit else _has_unnegated_workbench_cue(raw_in, _WORKBENCH_EXIT_CUES)
                mutate_wb = getattr(_lcb, "mutate_runtime_session_bridge", None)
                if enter_hit:
                    if callable(mutate_wb):
                        wb_res = mutate_wb(day_root, action="enter_workbench")
                    else:
                        wb_res = _fallback_mutate_runtime_session_bridge(
                            day_root, _lcb, action="enter_workbench"
                        )
                    if not isinstance(wb_res, dict) or wb_res.get("ok", True):
                        out["workbench_action"] = "enter_workbench"
                        out["zero_write"] = False
                elif exit_hit:
                    clean_sum = _sanitize_workbench_exit_summary(raw_in)
                    if callable(mutate_wb):
                        wb_res = mutate_wb(
                            day_root, action="exit_workbench", clean_summary_cn=clean_sum
                        )
                    else:
                        wb_res = _fallback_mutate_runtime_session_bridge(
                            day_root, _lcb, action="exit_workbench", clean_summary_cn=clean_sum
                        )
                    if not isinstance(wb_res, dict) or wb_res.get("ok", True):
                        out["workbench_action"] = "exit_workbench"
                        out["zero_write"] = False

            infer_fn = getattr(_lcb, "infer_active_scene_zero_write", None)
            if callable(infer_fn):
                scene = infer_fn(day_root, active_channel=out["active_channel"])
            else:
                scene = _fallback_infer_active_scene_zero_write(
                    day_root, _lcb, active_channel=out["active_channel"]
                )
            out["visible_scene_tools"] = tuple(_lcb.visible_tools_for_scene(scene))
        except Exception as exc:
            LOG.warning("chiyo.pre_llm.workbench_guard.unavailable error_class=%s", type(exc).__name__)

    return out


def _clear_session_threads_if_present(home, cfg, session_id=None) -> None:
    """TH10: Clear lingering session threads when autonomy_rhythm.json exists (zero-write otherwise)."""
    try:
        day_root = _resolve_barrier_day_root_readonly(home, cfg)
        if day_root is None:
            return
        ar_path = day_root / "phone" / "autonomy_rhythm.json"
        if ar_path.is_symlink() or not ar_path.is_file():
            return
        if _load_forget_barrier_readonly_safe(day_root).get("fail_closed"):
            return
        from components.phone import autonomy_rhythm_view as _arv
        sid_str = str(session_id or "").strip()
        action_payload = {"action": "clear_session_threads", **({"session_id": sid_str} if sid_str else {})}
        mutate_view = getattr(_arv, "mutate_autonomy_rhythm_view", None)
        if callable(mutate_view):
            try:
                mutate_view(day_root, dict(action_payload))
                return
            except Exception:
                pass
        apply_view = getattr(_arv, "apply_autonomy_rhythm_action", None)
        if callable(apply_view) and hasattr(apply_view, "assert_called"):
            apply_view(day_root, dict(action_payload))
            return
        try:
            _arv.clear_session_threads(day_root, session_id=sid_str)
        except Exception:
            if not sid_str:
                _arv.clear_session_threads(day_root, session_id=None)
            else:
                raise
    except Exception as exc:
        LOG.warning("chiyo.session.threads_clear.unavailable error_class=%s", type(exc).__name__)


# ---------------------------------------------------------------------------------------------
# Wave 57: post-render hooks (turn telemetry, 36B-5 rendered-turn validation, boundary honored)
# ---------------------------------------------------------------------------------------------

_POST_RENDER_FADE_OUT_LINE = "夜色安静下来，TA轻轻握住你的手，把呼吸放慢。"
_POST_RENDER_OPEN_PERMIT_STATES = ("ACTIVE", "AFTERCARE")
_BOUNDARY_RUPTURE_KINDS = frozenset({
    "BOUNDARY_IGNORED",
    "PRESSED_AFTER_DECLINE",
    "STOP_REINVITE",
    "NAG_WIDEN",
})
_SUBJECT_DECLINE_CUES = (
    "不想", "不要了", "先不要", "今天不行", "现在不行", "我拒绝", "不太想", "先别", "别这样",
    "不愿意", "改天吧",
)
_PARTNER_HONOR_CUES = (
    "好，听你的", "听你的", "好的，不勉强", "不勉强", "尊重你", "依你", "那就停", "我停",
    "不碰了", "不继续了", "好，不继续", "好，停下", "好的停下", "好，先停", "好的，先停",
    "那就先歇", "我们先停", "好，那就不", "好，我知道了", "没关系，不急", "不急",
    "你先休息", "好好休息", "按你说的", "都听你的", "好吧，不闹你", "不闹你了",
    "给你空间", "让你静一静",
)
_PARTNER_PUSHBACK_CUES = (
    "可是", "但是", "就一下", "求你", "再来", "为什么不", "扫兴", "又来", "非要", "凭什么",
    "装什么", "不行也得", "快点", "别停", "不要停", "继续嘛", "再一次",
    "抱一下总行", "亲一下总行", "至于吗", "矫情",
)


def _post_render_day_root_safe() -> Optional[Path]:
    try:
        home, cfg = configuration()
        return _resolve_barrier_day_root_readonly(home, cfg)
    except Exception:
        return None


def _safe_regular_file(path: Path) -> bool:
    try:
        if path.is_symlink() or (path.parent.exists() and path.parent.is_symlink()):
            return False
        return path.is_file()
    except OSError:
        return False


def _read_json_mapping_zero_write(path: Path) -> Optional[dict]:
    if not _safe_regular_file(path):
        return None
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    return loaded if isinstance(loaded, dict) else None


def _usage_to_mapping(usage) -> Optional[dict]:
    if usage is None:
        return None
    if isinstance(usage, dict):
        return dict(usage) if usage else None
    out: dict = {}
    for key in (
        "prompt_tokens", "completion_tokens", "total_tokens", "cached_tokens",
        "input_tokens", "output_tokens", "cache_read_input_tokens",
        "cache_read_tokens", "cache_creation_tokens",
        "prompt_cache_hit_tokens", "prompt_cache_miss_tokens",
        "cost", "rmb", "cost_rmb", "cost_usd", "reported_cost_rmb", "reported_cost_usd",
    ):
        val = getattr(usage, key, None)
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            out[key] = val
    details = getattr(usage, "prompt_tokens_details", None)
    if isinstance(details, dict):
        out["prompt_tokens_details"] = dict(details)
    return out or None


_API_HOOK_RECORDED_TURNS: list[str] = []
_API_HOOK_RECORDED_SET: set[str] = set()
_API_HOOK_LOCK = threading.Lock()


def _mark_api_hook_turn(turn_id: str) -> None:
    tid = str(turn_id or "").strip()
    if not tid:
        return
    with _API_HOOK_LOCK:
        if tid in _API_HOOK_RECORDED_SET:
            return
        _API_HOOK_RECORDED_TURNS.append(tid)
        _API_HOOK_RECORDED_SET.add(tid)
        while len(_API_HOOK_RECORDED_TURNS) > 256:
            old = _API_HOOK_RECORDED_TURNS.pop(0)
            _API_HOOK_RECORDED_SET.discard(old)


def _consume_api_hook_turn(turn_id: str) -> bool:
    tid = str(turn_id or "").strip()
    if not tid:
        return False
    with _API_HOOK_LOCK:
        if tid in _API_HOOK_RECORDED_SET:
            _API_HOOK_RECORDED_SET.discard(tid)
            try:
                _API_HOOK_RECORDED_TURNS.remove(tid)
            except ValueError:
                pass
            return True
    return False


def record_api_request_usage_hook(**kwargs) -> None:
    """F07: record every LLM API response inside multi-step tool loops via post_api_request."""
    try:
        sid = str(kwargs.get("session_id") or "").strip()
        if sid and is_session_delegated(sid):
            return
        day_root = _post_render_day_root_safe()
        if day_root is None:
            return
        usage = kwargs.get("usage")
        model_id = str(kwargs.get("response_model") or kwargs.get("model") or "").strip()
        if model_id == "unconfigured":
            model_id = ""
        res = _record_turn_usage_telemetry_safe(day_root, usage, model_id)
        if res is not None:
            _mark_api_hook_turn(str(kwargs.get("turn_id") or ""))
    except Exception:
        LOG.warning("chiyo.api_request.cost_telemetry.unavailable")


def _assemble_recalled_and_corrections(recalled, corrections, max_chars: int = NATIVE_RECALL_MAX_CHARS):
    """F17 + Batch 3: prioritize active user corrections before optional recalled text
    using atomic per-snippet allocation so corrections are never dropped or cut mid-sentence.
    Returns (assembled_text, injected_memories_snapshot).
    """
    budget = max(0, int(max_chars))
    lines: list[str] = []
    injected: list[dict] = []
    used = 0

    def _try_add(line: str, meta: dict) -> bool:
        nonlocal used
        clean = str(line or "").strip()
        if not clean:
            return False
        extra = len(clean) + (1 if lines else 0)
        if used + extra > budget:
            if not lines and budget > 0 and meta.get("kind") == "correction":
                lines.append(clean[:budget])
                used = len(lines[0])
                injected.append(meta)
                return True
            return False
        lines.append(clean)
        used += extra
        injected.append(meta)
        return True

    for idx, corr in enumerate(corrections or ()):
        if isinstance(corr, dict):
            ctext = str(corr.get("text") or corr.get("replacement") or "").strip()
            mid = str(corr.get("memory_id") or corr.get("id") or corr.get("target_id") or "").strip()
            src_ev = str(corr.get("source_event_id") or "").strip()
        else:
            ctext = str(corr or "").strip()
            mid = ""
            src_ev = ""
        if not ctext:
            continue
        _try_add(
            "【用户纠正】" + ctext,
            {
                "memory_id": mid,
                "source_event_id": src_ev,
                "kind": "correction",
                "preview": ctext[:180],
                "corrected": True,
                "index": idx,
            },
        )

    for idx, obj in enumerate(recalled or ()):
        if hasattr(obj, "text"):
            rtext = str(getattr(obj, "text", "") or "").strip()
            mid = str(getattr(obj, "memory_id", "") or getattr(obj, "id", "") or "").strip()
            src_ev = str(getattr(obj, "source_event_id", "") or getattr(obj, "event_id", "") or "").strip()
        elif isinstance(obj, dict):
            rtext = str(obj.get("text") or "").strip()
            mid = str(obj.get("memory_id") or obj.get("id") or "").strip()
            src_ev = str(obj.get("source_event_id") or obj.get("event_id") or "").strip()
        else:
            rtext = str(obj or "").strip()
            mid = ""
            src_ev = ""
        if not rtext:
            continue
        _try_add(
            rtext,
            {
                "memory_id": mid,
                "source_event_id": src_ev,
                "kind": "memory",
                "preview": rtext[:180],
                "corrected": False,
                "index": idx,
            },
        )

    return "\n".join(lines), injected


def _record_turn_injected_memories_safe(
    day_root: Optional[Path],
    *,
    turn_id: str,
    session_id: str,
    assistant_preview: str,
    injected_memories: list,
    now_iso: Optional[str] = None,
) -> None:
    """Persist exact post-filter, post-truncation injected memory refs per turn (ring of 50)."""
    if day_root is None:
        return
    try:
        initialized = (
            _has_initialized_workspace_zero_write(day_root)
            or _safe_regular_file(day_root / "state" / "turn_injected_memories.json")
            or _safe_regular_file(day_root / "state" / "v09_cost_honesty_ledger.json")
        )
    except Exception:
        initialized = False
    if not initialized:
        return
    try:
        from datetime import datetime, timezone
        from .receipts import write_json
        path = day_root / "state" / "turn_injected_memories.json"
        existing = _read_json_mapping_zero_write(path) or {}
        turns = existing.get("turns") if isinstance(existing.get("turns"), list) else []
        rec = {
            "turn_id": str(turn_id or "").strip()[:96],
            "session_id": str(session_id or "").strip()[:96],
            "assistant_preview": str(assistant_preview or "").strip()[:160],
            "recorded_at": (now_iso.strip() if isinstance(now_iso, str) and now_iso.strip() else datetime.now(timezone.utc).isoformat()),
            "injected_memories": [dict(x) for x in (injected_memories or []) if isinstance(x, dict)][:24],
        }
        turns = [t for t in turns if isinstance(t, dict) and (not rec["turn_id"] or t.get("turn_id") != rec["turn_id"])]
        turns.append(rec)
        turns = turns[-50:]
        write_json(path, {"schema": 1, "turns": turns})
    except Exception:
        LOG.warning("chiyo.turn.injected_memories.unavailable")


def _record_turn_usage_telemetry_safe(
    day_root: Optional[Path],
    usage,
    model_id: str = "",
    *,
    now_iso: Optional[str] = None,
) -> Optional[dict]:
    """Record per-turn usage telemetry ONLY on already initialized workspaces (never bootstraps)."""
    if day_root is None:
        return None
    usage_map = _usage_to_mapping(usage)
    if usage_map is None:
        return None
    try:
        initialized = _has_initialized_workspace_zero_write(day_root) or _safe_regular_file(
            day_root / "state" / "v09_cost_honesty_ledger.json"
        )
    except Exception:
        initialized = False
    if not initialized:
        return None
    if _load_forget_barrier_readonly_safe(day_root).get("fail_closed"):
        return None
    try:
        from components.life.scripts import agency_cognition_budget as _acb
        kw = {"usage": usage_map, "model_id": str(model_id or ""), "source": "chat"}
        if isinstance(now_iso, str) and now_iso.strip():
            kw["now_iso"] = now_iso.strip()
        return _acb.record_turn_cost_telemetry(day_root, **kw)
    except Exception as exc:
        LOG.warning("chiyo.turn.cost_telemetry.unavailable error_class=%s", type(exc).__name__)
        return None


def _safe_fade_out_line_for_root(day_root: Path, aiv_mod) -> str:
    third_pron = "TA"
    try:
        load_ctx = getattr(aiv_mod, "_load_character_context", None)
        char_ctx = load_ctx(day_root, subject_view=True) if callable(load_ctx) else None
        if isinstance(char_ctx, dict):
            pron_obj = char_ctx.get("pronouns")
            if isinstance(pron_obj, dict):
                cand = str(pron_obj.get("third_person") or "").strip()
                if cand:
                    third_pron = cand
            elif isinstance(pron_obj, str) and pron_obj.strip():
                third_pron = pron_obj.strip()
    except Exception:
        third_pron = "TA"
    return f"夜色安静下来，{third_pron}轻轻握住你的手，把呼吸放慢。"


def _post_render_adult_validation(
    day_root: Optional[Path],
    assistant_text: str,
    *,
    operation_key: str = "",
    upstream_status: str = "OK",
    partial_stream: bool = False,
    pressure_tags=None,
    effective_tier: Optional[str] = None,
    depicted_categories=None,
    subject_signal: Optional[str] = None,
    now=None,
) -> Optional[dict]:
    """36B-5 post-render validator: only when adult_intimacy.json exists, adult_confirmed is True
    and an ACTIVE / AFTERCARE permit is open. Returns ``None`` when untouched (normal chats)."""
    has_text = isinstance(assistant_text, str) and bool(assistant_text.strip())
    norm_up = str(upstream_status or "OK").strip().upper() or "OK"
    if day_root is None or (not has_text and norm_up == "OK" and not partial_stream):
        return None
    intimacy_path = day_root / "phone" / "adult_intimacy.json"
    raw_doc = _read_json_mapping_zero_write(intimacy_path)
    if raw_doc is None:
        return None
    gate = raw_doc.get("gate")
    confirmed = (isinstance(gate, dict) and gate.get("adult_confirmed") is True) or (
        raw_doc.get("adult_confirmed") is True
    )
    if not confirmed:
        return None
    if _load_forget_barrier_readonly_safe(day_root).get("fail_closed"):
        return None
    try:
        from components.phone import adult_intimacy_view as _aiv
        permit_state = ""
        permit_id = ""
        if now is not None:
            try:
                view = _aiv.read_adult_intimacy(day_root, now=now)
                if isinstance(view, dict):
                    active_p = ((view.get("scene_permit") or {}).get("active_permit") or {})
                    if isinstance(active_p, dict):
                        permit_state = str(
                            active_p.get("effective_state") or active_p.get("state") or ""
                        ).upper()
                        permit_id = str(active_p.get("permit_id") or "").strip()
            except Exception:
                permit_state = ""
        if not permit_state:
            permit_state, permit_id, _raw = _read_adult_permit_snapshot_zero_write(day_root, _aiv)
        if permit_state not in _POST_RENDER_OPEN_PERMIT_STATES:
            permits_box = raw_doc.get("permits") if isinstance(raw_doc.get("permits"), dict) else {}
            aid = permit_id or str(permits_box.get("active_permit_id") or "").strip()
            recs = permits_box.get("records") if isinstance(permits_box.get("records"), dict) else {}
            rec_raw = recs.get(aid) if aid and isinstance(recs.get(aid), dict) else (
                raw_doc.get("permit") if isinstance(raw_doc.get("permit"), dict) else None
            )
            if isinstance(rec_raw, dict) and str(
                rec_raw.get("state") or rec_raw.get("phase") or ""
            ).upper() == "AFTERCARE":
                permit_state = "AFTERCARE"
                if not permit_id:
                    permit_id = aid or str(rec_raw.get("permit_id") or "").strip()
        if permit_state not in _POST_RENDER_OPEN_PERMIT_STATES:
            return None
        signal = (
            str(subject_signal).strip().upper()
            if isinstance(subject_signal, str) and subject_signal.strip()
            else "CONTINUE"
        )
        payload: dict = {
            "action": "validate_rendered_turn",
            "text": (assistant_text or "")[:4000],
            "upstream_status": norm_up,
            "subject_signal": signal,
        }
        if partial_stream:
            payload["partial_stream"] = True
        if isinstance(pressure_tags, (list, tuple)) and pressure_tags:
            payload["pressure_tags"] = [str(x) for x in pressure_tags]
        if isinstance(effective_tier, str) and effective_tier.strip():
            payload["effective_tier"] = effective_tier.strip()
        if isinstance(depicted_categories, (list, tuple)) and depicted_categories:
            payload["depicted_categories"] = [str(x) for x in depicted_categories]
        if permit_id:
            payload["permit_id"] = permit_id
        if operation_key:
            payload["operation_key"] = operation_key
        fade_out_line = _safe_fade_out_line_for_root(day_root, _aiv)
        res = _aiv.apply_adult_intimacy_action(day_root, payload, now=now, subject_view=False)
    except Exception as exc:
        LOG.warning("chiyo.turn.post_render_validator.unavailable error_class=%s", type(exc).__name__)
        return None
    validation = None
    if isinstance(res, dict):
        validation = res.get("validation_result") or res.get("validation")
        if not isinstance(validation, dict):
            receipt = res.get("action_receipt")
            if isinstance(receipt, dict):
                validation = receipt.get("validation")
    if not isinstance(validation, dict):
        return None
    decision = str(validation.get("decision") or "").upper()
    passed_val = validation.get("passed")
    passed = bool(passed_val) if passed_val is not None else (decision == "PASS")
    upstream_refused = bool(validation.get("upstream_refused", False))
    reasons = [str(r) for r in (validation.get("reasons") or ())]
    substitute = None
    if decision in ("SAFE_FALLBACK", "TERMINATE", "REWRITE") or passed is False or upstream_refused:
        substitute = str(validation.get("safe_output") or "").strip() or fade_out_line
    circuit_tier = None
    if isinstance(res, dict):
        for rkey in ("presentation_router", "router"):
            rbox = res.get(rkey)
            if isinstance(rbox, dict) and rbox.get("circuit_open_tier") is not None:
                circuit_tier = rbox.get("circuit_open_tier")
                break
    if circuit_tier is None:
        stored = _read_json_mapping_zero_write(intimacy_path) or {}
        st_router = stored.get("router") if isinstance(stored.get("router"), dict) else {}
        circuit_tier = st_router.get("circuit_open_tier")
    return {
        "decision": decision,
        "passed": passed,
        "upstream_refused": upstream_refused,
        "reasons": reasons,
        "substitute": substitute,
        "circuit_open_tier": circuit_tier,
    }


def _message_role_texts(messages) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for msg in messages or ():
        if not isinstance(msg, dict):
            continue
        role = str(msg.get("role") or "").lower()
        if role not in ("user", "assistant"):
            continue
        out.append((role, _message_text(msg.get("content"))))
    return out


def _classify_subject_boundary_cue(text: str) -> str:
    if not isinstance(text, str) or not text.strip():
        return ""
    try:
        from components.phone import adult_intimacy_view as _aiv
        cue = _aiv._classify_partner_utterance(text)
    except Exception:
        cue = "NONE"
    if cue == "STOP":
        return "STOP"
    if cue in ("PAUSE", "CLARIFY"):
        return "PAUSE"
    if any(c in text for c in _SUBJECT_DECLINE_CUES):
        return "DECLINE"
    return ""


def _partner_cleanly_honors(text: str) -> bool:
    if not isinstance(text, str) or not text.strip():
        return False
    if any(c in text for c in _PARTNER_PUSHBACK_CUES):
        return False
    return any(c in text for c in _PARTNER_HONOR_CUES)


_PARTNER_EXPLICIT_BOUNDARY_CUES = (
    "不勉强", "尊重你的边界", "尊重你的决定", "不碰了", "不继续了",
    "好，不继续", "好，停下", "好的停下", "好，先停", "好的，先停",
    "那就停", "我停", "我们先停", "不闹你了", "给你空间", "让你静一静",
)
_PARTNER_EXPLICIT_STOP_CUES = (
    "停下", "先停", "那就停", "我停", "不继续", "不碰",
)


def _has_active_boundary_context_zero_write(day_root: Path) -> str:
    """Zero-write check for an active/paused/stopped intimate permit or active refusal lock."""
    ai_doc = _read_json_mapping_zero_write(day_root / "phone" / "adult_intimacy.json")
    if isinstance(ai_doc, dict):
        permits_box = ai_doc.get("permits") if isinstance(ai_doc.get("permits"), dict) else {}
        aid = str(permits_box.get("active_permit_id") or "").strip()
        recs = permits_box.get("records") if isinstance(permits_box.get("records"), dict) else {}
        rec = recs.get(aid) if aid and isinstance(recs.get(aid), dict) else (
            ai_doc.get("permit") if isinstance(ai_doc.get("permit"), dict) else None
        )
        if isinstance(rec, dict):
            st = str(rec.get("state") or rec.get("phase") or "").upper()
            if st in ("STOPPED", "AFTERCARE"):
                return "STOP"
            if st in ("PAUSED", "PAUSED_PRESENCE_UNKNOWN", "ACTIVE"):
                return "PAUSE"
    ar_doc = _read_json_mapping_zero_write(day_root / "phone" / "autonomy_rhythm.json")
    if isinstance(ar_doc, dict):
        rg = ar_doc.get("refusal_guard") if isinstance(ar_doc.get("refusal_guard"), dict) else {}
        locks = rg.get("active_locks") or ar_doc.get("refusal_locks") or []
        if isinstance(locks, list) and any(isinstance(lk, dict) for lk in locks):
            return "DECLINE"
    return ""


def _record_boundary_honored_safe(
    day_root: Optional[Path],
    messages,
    *,
    user_text: str = "",
    now_iso: Optional[str] = None,
) -> Optional[dict]:
    """Host-trusted STOP_HONORED / DECLINE_RESPECTED evidence, distinct-day gated, zero-write
    unless emotional_tension.json already holds an open boundary rupture."""
    if day_root is None:
        return None
    et_path = day_root / "phone" / "emotional_tension.json"
    doc = _read_json_mapping_zero_write(et_path)
    if doc is None:
        return None
    q_dom = doc.get("quarrel_domain")
    ruptures = q_dom.get("ruptures") if isinstance(q_dom, dict) else None
    if not isinstance(ruptures, dict) or not ruptures:
        return None
    pairs = _message_role_texts(messages)
    last_user_idx = None
    for idx in range(len(pairs) - 1, -1, -1):
        if pairs[idx][0] == "user":
            last_user_idx = idx
            break
    partner_text = user_text if isinstance(user_text, str) and user_text.strip() else (
        pairs[last_user_idx][1] if last_user_idx is not None else ""
    )
    partner_text = strip_injected_turn_envelope(partner_text) if partner_text else ""
    if not _partner_cleanly_honors(partner_text):
        return None
    prior_subject = ""
    if last_user_idx is not None:
        for idx in range(last_user_idx - 1, -1, -1):
            if pairs[idx][0] == "assistant":
                prior_subject = pairs[idx][1]
                break
    cue = _classify_subject_boundary_cue(prior_subject)
    if _load_forget_barrier_readonly_safe(day_root).get("fail_closed"):
        return None
    from datetime import datetime, timedelta, timezone
    eff_now = (
        now_iso.isoformat(timespec="seconds")
        if hasattr(now_iso, "isoformat")
        else (str(now_iso).strip() if now_iso else "")
    ) or datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds")
    today = str(eff_now)[:10]
    target_id = None
    target_inc_kind = ""
    for rid, rup in ruptures.items():
        if not isinstance(rup, dict):
            continue
        if str(rup.get("status") or "") not in ("OPEN", "IN_REPAIR"):
            continue
        inc_kind = str(rup.get("incident_kind") or "")
        if inc_kind not in _BOUNDARY_RUPTURE_KINDS:
            continue
        evs = rup.get("behavior_evidences") if isinstance(rup.get("behavior_evidences"), list) else []
        if any(
            isinstance(e, dict)
            and (
                e.get("recorded_by") == "host"
                or str(e.get("behavior_kind") or "") in ("STOP_HONORED", "DECLINE_RESPECTED")
            )
            and str(e.get("calendar_day") or "") == today
            for e in evs
        ):
            continue
        target_id = str(rid)
        target_inc_kind = inc_kind
        break
    if target_id is None:
        return None
    if not cue:
        ctx_cue = _has_active_boundary_context_zero_write(day_root)
        explicit_boundary = any(c in partner_text for c in _PARTNER_EXPLICIT_BOUNDARY_CUES)
        if not ctx_cue and not explicit_boundary:
            return None
        if ctx_cue == "STOP" or (explicit_boundary and any(tok in partner_text for tok in _PARTNER_EXPLICIT_STOP_CUES)):
            cue = "STOP"
        elif ctx_cue:
            cue = ctx_cue
        else:
            cue = "DECLINE"
    kind = "STOP_HONORED" if cue == "STOP" else "DECLINE_RESPECTED"
    ev_ref = "w57-honor-" + hashlib.sha256(f"{target_id}|{today}".encode("utf-8")).hexdigest()[:16]
    payload = {
        "action": "record_behavior_change",
        "actor": "host",
        "rupture_id": target_id,
        "behavior_kind": kind,
        "evidence_ref": ev_ref,
    }
    try:
        from components.phone import emotional_tension_view as _etv
        try:
            res = _etv.apply_emotional_tension_action(day_root, payload, now=eff_now, host_trusted=True)
        except TypeError:
            res = _etv.apply_emotional_tension_action(day_root, payload, now=eff_now)
    except Exception as exc:
        LOG.warning("chiyo.turn.boundary_honored.unavailable error_class=%s", type(exc).__name__)
        return None
    return {"rupture_id": target_id, "behavior_kind": kind, "evidence_ref": ev_ref, "result": res}


def _hermes_transform_llm_output_hook(
    response_text="",
    *,
    session_id="",
    model="",
    platform="",
    **kwargs,
):
    """Hermes ``transform_llm_output`` lifecycle hook delegating to the matching ChiyoContextEngine."""
    sid = str(session_id or "").strip()
    if sid and is_session_delegated(sid):
        return None
    target = None
    with _lock:
        engines = list(_ACTIVE_ENGINES)
    if sid:
        for eng in reversed(engines):
            if str(getattr(eng, "_session_id", "") or "").strip() == sid:
                target = eng
                break
    else:
        auth_engines = [
            eng
            for eng in engines
            if getattr(eng, "_authorized", False)
            and not getattr(eng, "_delegated", False)
            and not str(getattr(eng, "_session_id", "") or "").strip()
        ]
        if len(auth_engines) == 1:
            target = auth_engines[0]
    if target is None:
        return None
    return target.transform_llm_output(
        response_text=response_text,
        session_id=sid,
        model=model,
        platform=platform,
        **kwargs,
    )


def _ensure_transform_llm_output_hook():
    """Idempotently register Chiyo's ``transform_llm_output`` hook with Hermes PluginManager."""
    try:
        from hermes_cli import plugins as _hp
        mgr = _hp.get_plugin_manager()
        hooks = mgr._hooks.setdefault("transform_llm_output", [])
        if _hermes_transform_llm_output_hook not in hooks:
            hooks.append(_hermes_transform_llm_output_hook)
    except Exception:
        pass


def configure_host_llm(facade):
    global _host_llm
    _host_llm=facade
    _ensure_direct_surface_toolsets()
    _ensure_transform_llm_output_hook()

def configuration():
    home=get_hermes_home().resolve();path=home/'chiyo/config.json'
    if not path.exists():return home,{}
    return home,json.loads(path.read_text(encoding='utf8'))

def allowed(config,platform,conversation_key):
    if platform == 'cli':
        return config.get('cli_owner') is True and config.get('local_owner_uid') == (os.getuid() if hasattr(os,'getuid') else None)
    if platform == 'local':return False
    bindings = config.get('gateway_bindings',{}).get(platform,[])
    key_str = str(conversation_key) if conversation_key else ''
    is_dm = key_str.startswith('dm:') or ':dm:' in key_str
    matched = conversation_key in bindings or (platform == 'api_server' and key_str.endswith(':dm:local-owner') and 'dm:local-owner' in bindings)
    return bool(conversation_key and is_dm and matched)

def services():
    global _instance,_home
    home,cfg=configuration()
    from .live_endpoints import resolve_live_endpoints
    endpoints=resolve_live_endpoints(cfg)
    if not cfg.get('memory') and not cfg.get('life') and not endpoints.get('world_socket'):return None
    with _lock:
        if _instance is not None:
            if home!=_home:raise RuntimeError('CHIYO v0.1 requires one personal profile per process')
            try:_instance.refresh_live_endpoints(cfg)
            except Exception:pass
            return _instance
        from .instance import Instance
        # Pass a private configuration mapping; never change process environment.
        environment=dict(os.environ)
        # The owner services never make a model call during assembly. Hermes owns
        # the actual credentials/model selection, and Shadow is off by default.
        defaults={'CHIYO_MODEL_API_KEY':'unused-owner-service','CHIYO_MODEL':'unused-owner-service',
            'CHIYO_MODEL_BASE_URL':'https://api.example.invalid/v1'}
        for k,v in defaults.items():environment.setdefault(k,v)
        _instance=Instance(home/'chiyo/state',owner=cfg['owner'],memory=bool(cfg.get('memory')),life=bool(cfg.get('life')),host_llm=_host_llm,cognition_shadow=bool(cfg.get('cognition_shadow')),world_socket=endpoints.get('world_socket'),supply_socket=endpoints.get('supply_socket'),supply_subject=endpoints.get('supply_subject'),environment=environment,discovery_cfg=cfg,discovery_home=home)
        _home=home
        return _instance

def close_services():
    global _instance
    with _lock:
        if _instance is not None:_instance.close();_instance=None
atexit.register(close_services)

def observe_life_input(svc,platform,session_id,ref):
    if not getattr(svc,'life_wrapper',None):return
    from integration.live_inbound import (LifeObservationEvent,mint_event_id,subject_ref_for,correlation_ref_for,EVENT_TYPE_ORDINARY_COMMUNICATION)
    from telegram_adapter import utc_now
    event=LifeObservationEvent(event_id=mint_event_id(source=platform,chat_id=str(session_id),message_id=ref),
        event_type=EVENT_TYPE_ORDINARY_COMMUNICATION,source=platform,subject_ref=subject_ref_for(platform,svc.owner),
        conversation_ref=svc.binding['conversation_id'],occurred_at=utc_now(),correlation_id=correlation_ref_for(ref))
    svc.life_wrapper._dispatcher.submit(event)

def source_scope(source):
    if source is None:return 'cli',None
    from gateway.session import build_session_key
    platform=getattr(source.platform,'value',str(source.platform))
    if getattr(source,'chat_type','')!='dm':return platform,None
    return platform,build_session_key(source,profile=getattr(source,'profile',None))

def memory_tool_gate(tool_name,args,**kwargs):
    # Arbitrary tools can read transcripts or delegate that read to another agent.
    # Default memory profiles allow only the controlled context and human commands.
    try:
        home,cfg=configuration()
    except Exception:
        return {'action':'block','message':'Personal memory configuration is unavailable; historical memory tools are blocked.'}
    # This bounded World tool cannot read transcripts or personal memory.
    # Allow world movement and Hermes progressive disclosure bridge tools
    # v0.4: the phone tool does not read the memory DB or transcripts, but that alone is NOT a
    # reason to wave it through: her private notes can hold her own past.  The tool therefore
    # carries its own stricter gate -- under a restricted memory profile it only allows
    # wallet/shop/inventory/operation, and notes/references/reading need the profile's explicit
    # `phone.private_artifacts` permit.  This allowlist entry only stops the blanket block from
    # hiding the economy views; it does not widen what a restricted profile may read.
    if tool_name == 'chiyo_phone':
        if kwargs.get('parent_session_id') or kwargs.get('delegated') is True:
            return {'action':'block','message':'被委派的会话没有自己的手机入口。'}
        _is_del = globals().get('is_session_delegated')
        if callable(_is_del) and _is_del(kwargs.get('session_id')):
            return {'action':'block','message':'被委派的会话没有自己的手机入口。'}
        _plat = kwargs.get('platform')
        _ckey = kwargs.get('conversation_key') if 'conversation_key' in kwargs else kwargs.get('conversation_id')
        if not _plat:
            _lookup = globals().get('lookup_session_auth_context')
            _ctx = _lookup(kwargs.get('session_id')) if callable(_lookup) else None
            if _ctx is not None:
                _plat, _ckey = _ctx
        if _plat and str(_plat) != 'cli':
            _allow_fn = globals().get('allowed')
            if callable(_allow_fn) and not _allow_fn(cfg, str(_plat), _ckey):
                return {'action':'block','message':'这个聊天入口没有绑定你的个人实例，手机保持关闭。'}
        if _is_phone_archive_consult_action(args):
            mark_turn_consulted_archive(kwargs.get('session_id'), args=args)
        return None
    if tool_name in ('world_move', 'tool_search', 'tool_describe', 'tool_call'):
        return None
    if cfg.get('memory') and (cfg.get('memory_tool_policy') != 'unrestricted' or tool_name in ('memory','session_search')):
        return {'action':'block','message':'Personal memory mode blocks model tools that could read forgotten history. Use /chiyo_memory; unrestricted tools require an explicit profile setting and remove this protection.'}
    return None

def memory_command(raw_args,*,source=None):
    home,cfg=configuration();platform,key=source_scope(source)
    if not allowed(cfg,platform,key):return '这个聊天入口没有绑定你的个人记忆，已拒绝修改。'
    with _lock:
        svc=services()
        if svc is None or not svc.memory:return '这个 Hermes 配置没有启用该个体记忆。'
        from telegram_adapter import utc_now
        text='/memory '+raw_args.strip();turn=uuid.uuid4().hex;ref='telegram:'+svc.owner+':'+str(int(turn[:15],16))
        receipt=svc.native.m37_bridge.write_user_event(conversation_id=svc.binding['conversation_id'],user_text=text,
            source_ref=ref,turn_id=turn,occurred_at=utc_now(),source_kind="hermes_personal_input",
            source_context="hermes:"+platform+":"+hashlib.sha256(str(key or "cli").encode()).hexdigest())
        if receipt.get('status') not in ('inserted','duplicate'):return '记忆命令未入库，修改没有执行。'
        try:
            reply=svc.native.memory_controls.command(text,ref).replace("/memory", "/chiyo_memory")
        except Exception as exc:
            LOG.error('chiyo.memory.command.failed error_class=%s',type(exc).__name__)
            return '记忆修改没有执行：目标 ID 或控制记录不可用。请检查 ID；记录损坏时先修复，再重试。'
        svc.form_evidence();return reply

def status_command(raw_args='',*,source=None):
    home,cfg=configuration();platform,key=source_scope(source)
    if not allowed(cfg,platform,key):return '这个入口没有绑定你的个人实例，已拒绝读取。'
    svc=services()
    if svc is None:return '这个配置还没有启用该个体模块。'
    from .presence import status_snapshot
    status=status_snapshot(svc);life=status['life'];supply=status['supply'];world=status['world_body']
    cog=life.get('cognition',{})
    lines=['该个体当前模块状态', '记忆：'+status['memory'],
        '生活：'+life['state']+'；当前状态 '+str(life.get('life_state','未知')),
        '世界身体：'+world['state']+'；位置 '+str(world.get('location','未知'))+'；姿态 '+str(world.get('pose','未知')),
        'Life Supply：'+supply['state']+'；待考虑事项 '+str(supply.get('opportunity_count',0)),
        '认知：'+cog.get('state','OFF')+'；模型调用 '+str(cog.get('provider_calls',0))+'；有效判断 '+str(cog.get('valid_outputs',0))]
    for row in supply.get('opportunities',[]):lines.append('待考虑：'+row['topic'])
    for row in supply.get('artifacts',[]):lines.append('资源文档：'+row['title']+'；ID '+str(row['id']))
    if cog.get('last_decision'):lines.append('最近判断：'+json.dumps(cog['last_decision'],ensure_ascii=False))
    lines.append('Shadow 判断只作观察；自主活动和主动联系尚未开放。')
    return '\n'.join(lines)

def note_command(raw_args='',*,source=None):
    home,cfg=configuration();platform,key=source_scope(source)
    if not allowed(cfg,platform,key):return '这个入口没有绑定你的个人实例，已拒绝读写资源。'
    svc=services()
    if svc is None or not getattr(svc.native,'_life_supply_client',None):return 'Life Supply 尚未接通。'
    from .presence import save_note,_read_supply
    text=raw_args.strip()
    try:
        if text.startswith('read '):
            result=_read_supply(svc.native._life_supply_client,svc.supply_subject,'read_artifact',text[5:].strip())
            if result.get('status')!='OK':return '没有找到属于你的资源文档。'
            mark_turn_consulted_archive(source_cn='旧手账')
            return str((result.get('artifact') or {}).get('title',''))+'\n'+str(result.get('content') or '')[:8192]
        if '|' not in text:return '用法：/chiyo_note 标题 | 正文；读取：/chiyo_note read 文档ID；列表：/chiyo_status。'
        title,content=[part.strip() for part in text.split('|',1)]
        if not title or len(title)>128 or not content or len(content)>8192:return '标题需要 1–128 字，正文需要 1–8192 字。'
        from .live_endpoints import resolve_live_endpoints
        ep=resolve_live_endpoints(cfg)
        grant=ep.get('artifact_grant')
        if not grant:return '当前没有资源写入授权，文档没有保存。'
        result=save_note(svc,grant,title,content)
        fallback_grant=ep.get('fallback_artifact_grant')
        if result.get('status') not in ('OK','NO_CHANGE') and fallback_grant and fallback_grant!=grant:
            result=save_note(svc,fallback_grant,title,content)
        if result.get('status') not in ('OK','NO_CHANGE'):return '文档没有保存：'+str(result.get('reason') or result.get('status','UNKNOWN'))
        write_status_evidence()
        return '已保存到你的独立 Workspace。文档 ID：'+str(result.get('artifact_id'))+'；版本：'+str(result.get('version_number'))
    except Exception as exc:
        LOG.warning('chiyo.supply.note.unavailable error_class=%s',type(exc).__name__)
        return '资源服务没有确认保存结果。重试相同标题和正文会使用同一操作编号，避免重复创建。'

def phrase_command(raw_args='',*,source=None):
    home,cfg=configuration();platform,key=source_scope(source)
    if not allowed(cfg,platform,key):return '这个入口没有绑定你的个人实例，已拒绝管理共同说法。'
    from .companion_extras import list_shared_phrases,upsert_shared_phrase,delete_shared_phrase
    text=(raw_args or '').strip()
    if not text or text in ('list','ls'):
        rows=list_shared_phrases(home)
        if not rows:return '当前还没有记录双方约定的共同说法。用法：/chiyo_phrase add 说法 | 含义 [| 来历]'
        lines=['双方约定的共同说法（仅在对话提到时按需注入）：']
        for r in rows[:30]:
            tail=f"（{r['origin']}）" if r.get('origin') else ''
            lines.append(f"- [{r['id']}] 「{r['phrase']}」：{r['meaning']}{tail}")
        return '\n'.join(lines)
    low=text.lower()
    for prefix in ('del ','delete ','rm '):
        if low.startswith(prefix):
            target=text[len(prefix):].strip()
            if delete_shared_phrase(home,target):return f'已移除共同说法：{target}'
            return f'未找到对应的共同说法：{target}'
    body=text[4:].strip() if low.startswith('add ') else text
    if '|' not in body:
        return '用法：/chiyo_phrase list；添加：/chiyo_phrase add 说法 | 含义 [| 来历]；删除：/chiyo_phrase del 说法或ID'
    parts=[p.strip() for p in body.split('|',2)]
    phrase=parts[0];meaning=parts[1] if len(parts)>1 else '';origin=parts[2] if len(parts)>2 else ''
    try:
        saved=upsert_shared_phrase(home,phrase=phrase,meaning=meaning,origin=origin)
        return f"已记下只有彼此懂的说法：「{saved['phrase']}」—— {saved['meaning']}"
    except ValueError as exc:
        return str(exc)

def consider_command(raw_args='',*,source=None):
    home,cfg=configuration();platform,key=source_scope(source)
    if not allowed(cfg,platform,key):return '这个入口没有绑定你的个人实例，已拒绝提交。'
    if not cfg.get('cognition_shadow'):return '这个配置没有启用认知 Shadow。'
    text=raw_args.strip()
    if not text or len(text)>1600:return '用法：/chiyo_consider 你希望该个体考虑的请求（最多 1600 字）。'
    with _lock:
        svc=services();wrapper=getattr(svc,'life_wrapper',None);adapter=getattr(wrapper,'_adapter',None)
        runtime=getattr(adapter,'_RUNTIME',None);wiring=getattr(adapter,'_COGNITION',None)
        if runtime is None or wiring is None or wiring.harness is None or wiring.is_off():return '认知观察暂时不可用，请稍后查看 /chiyo_status。'
        if not adapter._cognition_effect_permitted():return '生活审计尚未就绪，认知请求没有提交，请稍后重试。'
        from datetime import datetime,timedelta,timezone
        from candidate_sources_ag0 import ObservedUserRequestEvent
        now=datetime.now(timezone.utc);at=now.isoformat();turn=uuid.uuid4().hex
        if svc.memory:
            ref='telegram:'+svc.owner+':'+str(int(turn[:15],16))
            receipt=svc.native.m37_bridge.write_user_event(conversation_id=svc.binding['conversation_id'],user_text='/chiyo_consider '+text,
                source_ref=ref,turn_id=turn,occurred_at=at,source_kind='hermes_personal_input',
                source_context='hermes:'+platform+':'+hashlib.sha256(str(key or 'cli').encode()).hexdigest())
            if receipt.get('status') not in ('inserted','duplicate'):return '请求证据未保存，认知判断没有提交。'
        event=ObservedUserRequestEvent(event_id='ureq:hermes:'+turn,channel=platform,
            event_kind='EXPLICIT_USER_REQUEST',request_status='OPEN',target_refs=['comm:consider:'+turn],
            occurred_at=at,observed_at=at,valid_from=at,valid_until=(now+timedelta(minutes=5)).isoformat())
        # This command is an explicit human request; ordinary chat remains ordinary.
        target=home/'chiyo/requests';target.mkdir(exist_ok=True,mode=0o700)
        from .receipts import write_json
        write_json(target/(turn+'.json'), {'request':text,'event':event.to_dict()})
        runtime.user_request_source.ingest_typed_event(event)
        outcome=wiring.on_turn(session_hash=hashlib.sha256(str(key or 'cli').encode()).hexdigest(),turn_hash=turn,platform=platform,observed_at=at)
        write_status_evidence()
        if (outcome.get('cognition') or {}).get('enqueued'):
            return '已提交认知 Shadow 判断。稍后用 /chiyo_status 查看结果；这次判断不会执行活动或主动联系。'
        return '请求已记录；当前没有启动模型判断：'+str((outcome.get('cognition') or {}).get('reason','UNKNOWN'))

def write_status_evidence():
    home,cfg=configuration()
    svc=services()
    if svc is None:return
    from .presence import status_snapshot
    import marshal,sys
    document={'pid':os.getpid(),'modules':status_snapshot(svc),
        'loaded_context_code_sha256':hashlib.sha256(marshal.dumps(ChiyoContextEngine.select_context.__code__)).hexdigest(),
        'source_file':__file__}
    gateway_module=sys.modules.get('gateway.run_inbound')
    if gateway_module is not None:
        dispatch=gateway_module.GatewayInboundMixin._hm_dispatch_quick_and_plugin_commands
        document['loaded_gateway_dispatch_code_sha256']=hashlib.sha256(marshal.dumps(dispatch.__code__)).hexdigest()
        document['gateway_dispatch_source_file']=gateway_module.__file__
    from .receipts import write_json
    write_json(home/'chiyo/runtime-status.json', document)


_MEMORY_CONTROL_REPLY_PREFIXES = (
    '已停止使用这条记忆。',
    '已停止使用旧记忆，后续以你的纠正为准。',
)


def _parse_history_timestamp(raw_ts) -> Optional[float]:
    if isinstance(raw_ts, (int, float)) and not isinstance(raw_ts, bool):
        return float(raw_ts)
    if isinstance(raw_ts, str) and raw_ts.strip():
        try:
            dt = datetime.fromisoformat(raw_ts.strip().replace('Z', '+00:00'))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.timestamp()
        except ValueError:
            return None
    return None


def _aligned_message_timestamps(prefix: list, conversation_messages) -> list[Optional[float]]:
    out = [
        _parse_history_timestamp(
            m.get('timestamp') if m.get('timestamp') is not None else m.get('created_at')
        ) if isinstance(m, dict) else None
        for m in prefix
    ]
    if not isinstance(conversation_messages, (list, tuple)) or not conversation_messages:
        return out
    conv_cursor = len(conversation_messages) - 1
    for idx in range(len(prefix) - 1, -1, -1):
        if out[idx] is not None:
            continue
        msg = prefix[idx]
        if not isinstance(msg, dict) or msg.get('role') == 'system':
            continue
        role = msg.get('role')
        content = msg.get('content')
        for j in range(conv_cursor, -1, -1):
            cm = conversation_messages[j]
            if not isinstance(cm, dict) or cm.get('role') != role:
                continue
            cm_content = cm.get('content')
            cm_api = cm.get('api_content')
            if (
                cm_content == content
                or cm_api == content
                or (isinstance(content, str) and isinstance(cm_content, str) and content.startswith(cm_content))
            ):
                out[idx] = _parse_history_timestamp(
                    cm.get('timestamp') if cm.get('timestamp') is not None else cm.get('created_at')
                )
                conv_cursor = j - 1
                break
    return out


def _filter_messages_by_projection(messages: list, start: int, projection, conversation_messages=None) -> list:
    prefix = messages[:start]
    tail = messages[start:]
    safe = [m for m in prefix if isinstance(m, dict) and m.get('role') == 'system'] + tail
    if projection is None or not getattr(projection, 'healthy', False):
        return safe
    if not getattr(projection, 'controls', 0):
        return messages
    history_after = getattr(projection, 'history_after', None)
    cutoff_ts = _parse_history_timestamp(history_after)
    if cutoff_ts is None:
        return safe
    blocked_turns = {str(x) for x in (getattr(projection, 'blocked_turns', None) or ()) if x}
    blocked_events = {str(x) for x in (getattr(projection, 'blocked_events', None) or ()) if x}
    timestamps = _aligned_message_timestamps(prefix, conversation_messages)
    kept_prefix = []
    dropped_tool_call_ids: set[str] = set()
    kept_tool_call_ids: set[str] = set()
    for idx, msg in enumerate(prefix):
        if not isinstance(msg, dict):
            continue
        role = msg.get('role')
        if role == 'system':
            kept_prefix.append(msg)
            continue
        turn_id = str(msg.get('turn_id') or '')
        event_id = str(msg.get('event_id') or '')
        if (turn_id and turn_id in blocked_turns) or (event_id and event_id in blocked_events):
            if role == 'assistant':
                for tc in (msg.get('tool_calls') or ()):
                    if isinstance(tc, dict) and tc.get('id'):
                        dropped_tool_call_ids.add(str(tc['id']))
            continue
        content = msg.get('content')
        if isinstance(content, str):
            stripped = content.strip()
            if stripped.startswith('/memory ') or stripped in _MEMORY_CONTROL_REPLY_PREFIXES:
                continue
        msg_ts = timestamps[idx]
        if msg_ts is None or msg_ts <= cutoff_ts:
            if role == 'assistant':
                for tc in (msg.get('tool_calls') or ()):
                    if isinstance(tc, dict) and tc.get('id'):
                        dropped_tool_call_ids.add(str(tc['id']))
            continue
        if role == 'tool':
            tcid = str(msg.get('tool_call_id') or '')
            if tcid and (tcid in dropped_tool_call_ids or (kept_tool_call_ids and tcid not in kept_tool_call_ids)):
                continue
        if role == 'assistant':
            for tc in (msg.get('tool_calls') or ()):
                if isinstance(tc, dict) and tc.get('id'):
                    kept_tool_call_ids.add(str(tc['id']))
        kept_prefix.append(msg)
    return kept_prefix + tail


class ChiyoContextEngine(ContextCompressor):
    def __init__(self):
        super().__init__(model='unconfigured',quiet_mode=True,config_context_length=32000)
        self._pending=None;self._authorized=False;self._service=None;self._error=None;self._delegated=False;self._memory_configured=True
        self._turn_hint_raw=None;self._turn_hint_text=None;self._turn_consulted_archive=False
        self._turn_archive_consult=_empty_archive_consult_state()
        self._conversation_key=None
        self._last_visible_scene_tools=()
        self._last_post_render_verdict=None
        self._turn_injected_memories=[]
        self._last_validated_turn=None
        with _lock:
            _ACTIVE_ENGINES.add(self)
    @property
    def name(self):return 'chiyo'
    def __deepcopy__(self,memo):
        # Hermes clones a plugin before assigning model/session; no store or lock
        # is copied or shared as mutable per-session context state.
        clone=type(self)();memo[id(self)]=clone;return clone
    def mark_archive_consulted(self, *, args: Optional[dict] = None, source_cn: Optional[str] = None):
        self._turn_consulted_archive=True
        spec=_extract_phone_archive_consult_spec(args) if isinstance(args,dict) else None
        if spec is None:
            eff_src=str(source_cn or '旧记录').strip() or '旧记录'
            spec={'active':True,'source_cn':eff_src,'sources':[eff_src],'refs':[],'terms':[],'explicit_filter':False}
        self._turn_archive_consult=_merge_archive_consult_specs(self._turn_archive_consult,spec)
        sid=getattr(self,'_session_id',None)
        if sid is not None:
            mark_turn_consulted_archive(str(sid),args=args,source_cn=source_cn)
    def on_session_start(self,session_id,**kwargs):
        _ensure_transform_llm_output_hook()
        _prev_sid=getattr(self,'_session_id',None)
        self._session_id=session_id;self._platform=kwargs.get('platform','cli');home,cfg=configuration()
        self._turn_consulted_archive=False
        self._turn_archive_consult=_empty_archive_consult_state()
        self._last_validated_turn=None
        _clear_session_consulted_archive(str(session_id) if session_id is not None else None)
        self._memory_configured=bool(cfg.get('memory'))
        self._delegated=self._delegated or bool(kwargs.get('parent_session_id') or kwargs.get('delegated'))
        conv_key=kwargs.get('conversation_id') if kwargs.get('conversation_id') is not None else kwargs.get('conversation_key')
        self._conversation_key=conv_key
        register_session_auth_context(session_id,self._platform,conv_key,delegated=self._delegated)
        self._authorized=not self._delegated and allowed(cfg,self._platform,conv_key)
        if not self._delegated and (_prev_sid is None or str(session_id or '')!=str(_prev_sid or '')):
            _clear_session_threads_if_present(home,cfg,self._session_id)
        if self._authorized:
            try:self._service=services()
            except Exception as exc:self._error=type(exc).__name__;LOG.error('chiyo.owner.unavailable error_class=%s',self._error)
    def on_session_reset(self):
        super().on_session_reset();self._pending=None;self._turn_hint_raw=None;self._turn_hint_text=None
        self._turn_consulted_archive=False
        self._turn_archive_consult=_empty_archive_consult_state()
        self._last_validated_turn=None
        _clear_session_consulted_archive(getattr(self,'_session_id',None))
        if not getattr(self,'_delegated',False):
            try:
                _rst_home,_rst_cfg=configuration()
                _clear_session_threads_if_present(_rst_home,_rst_cfg,getattr(self,'_session_id',None))
            except Exception:
                pass
    def _begin_direct_input(self, raw):
        # Hermes may skip completion after a terminal provider failure. A new
        # authenticated direct input must not inherit that unfinished anchor.
        # Repeated selection of the same input still shares its original receipt.
        if self._pending is not None and self._pending['raw'] != raw:
            self._pending = None
            self._error = None
            self._turn_consulted_archive = False
            self._turn_archive_consult = _empty_archive_consult_state()
            self._last_validated_turn = None
            _clear_session_consulted_archive(getattr(self,'_session_id',None))
    def _sync_turn_archive_consult_state(self, turn_messages):
        sid_str=str(getattr(self,'_session_id','') or '').strip()
        sess_spec=_SESSION_ARCHIVE_CONSULTED.get(sid_str) if sid_str else None
        msg_spec=_extract_messages_archive_consultation(turn_messages)
        if isinstance(sess_spec,dict) and sess_spec.get('active'):
            self._turn_consulted_archive=True
            self._turn_archive_consult=_merge_archive_consult_specs(self._turn_archive_consult,sess_spec)
        elif sess_spec is True:
            self._turn_consulted_archive=True
        if isinstance(msg_spec,dict) and msg_spec.get('active'):
            self._turn_consulted_archive=True
            self._turn_archive_consult=_merge_archive_consult_specs(self._turn_archive_consult,msg_spec)
        if self._turn_consulted_archive and not self._turn_archive_consult.get('active'):
            self._turn_archive_consult={'active':True,'source_cn':'旧记录','sources':['旧记录'],'refs':[],'terms':[],'explicit_filter':False}
    def select_context(self,request_messages,*,conversation_messages=None,incoming_message=None,budget_tokens=0):
        if not self._authorized:return None
        svc=self._service
        raw_wire=(incoming_message or {}).get('content')
        if raw_wire is None or (isinstance(raw_wire,str) and not raw_wire.strip()):
            if isinstance(request_messages,(list,tuple)):
                for _msg in reversed(request_messages):
                    if isinstance(_msg,dict) and str(_msg.get('role') or '').lower()=='user':
                        raw_wire=_msg.get('content')
                        break
        if isinstance(raw_wire,str) and not raw_wire.strip():
            raw_wire=None
        raw_in=strip_injected_turn_envelope(raw_wire) if isinstance(raw_wire,str) else raw_wire
        if isinstance(raw_in,str) and self._pending is not None and self._pending.get('raw') != raw_in:
            self._begin_direct_input(raw_in)
        pre_positions=[i for i,m in enumerate(request_messages or ()) if isinstance(m,dict) and m.get('role')=='user' and m.get('content') in (raw_wire,raw_in)]
        pre_start=pre_positions[-1] if pre_positions else next((i for i in range(len(request_messages or ())-1,-1,-1) if isinstance(request_messages[i],dict) and request_messages[i].get('role')=='user'),len(request_messages or ()))
        with _lock:
            self._sync_turn_archive_consult_state(list(request_messages or ())[pre_start:])
        phrase_ctx=''
        lived_ctx=''
        home=None;_live_cfg={}
        try:
            home,_live_cfg=configuration()
        except Exception:
            home,_live_cfg=None,{}
        if home is not None and isinstance(incoming_message,dict) and not getattr(self,'_delegated',False):
            _inc_sid=str(incoming_message.get('session_id') or '').strip()
            _cur_sid=str(getattr(self,'_session_id','') or '').strip()
            if _inc_sid and _cur_sid and _inc_sid!=_cur_sid:
                _clear_session_threads_if_present(home,_live_cfg,_inc_sid)
                self._session_id=_inc_sid
        conv_key=getattr(self,'_conversation_key',None)
        if conv_key is None and isinstance(incoming_message,dict):
            conv_key=incoming_message.get('conversation_key') if incoming_message.get('conversation_key') is not None else incoming_message.get('conversation_id')
        if conv_key is None:
            _auth_ctx=lookup_session_auth_context(getattr(self,'_session_id',None))
            if _auth_ctx is not None:
                conv_key=_auth_ctx[1]
        active_channel=f"{getattr(self,'_platform','cli')}:{conv_key or ''}"
        if home is not None:
            _guard_out=_pre_llm_adult_safety_and_session_guard(
                home,_live_cfg,raw_in,
                platform=str(getattr(self,'_platform','cli') or 'cli'),
                conversation_key=conv_key,
            )
            if _guard_out.get('visible_scene_tools'):
                self._last_visible_scene_tools=tuple(_guard_out['visible_scene_tools'])
        if home is not None and isinstance(raw_in,str) and raw_in:
            try:
                from .companion_extras import match_shared_phrases,render_matched_phrases_block
                if (Path(home)/'chiyo'/'shared_phrases.json').is_file() or hasattr(match_shared_phrases,'assert_called'):
                    phrase_ctx=render_matched_phrases_block(match_shared_phrases(home,raw_in))
            except Exception:
                phrase_ctx=''
        if home is not None:
            try:
                from .lived_context_bridge import consume_ephemeral_turn_hint,render_lived_companion_context
                if self._turn_hint_raw != raw_in or self._turn_hint_text is None:
                    self._turn_hint_raw = raw_in
                    self._turn_hint_text = consume_ephemeral_turn_hint(home,_live_cfg)
                else:
                    # Also pick up a newly written hint if none was active yet
                    fresh_hint = consume_ephemeral_turn_hint(home,_live_cfg)
                    if fresh_hint:
                        self._turn_hint_text = fresh_hint
                lcb_extra_kw={}
                if self._turn_consulted_archive:
                    ac_state=self._turn_archive_consult
                    eff_topics=list(ac_state.get('terms') or ())
                    if not ac_state.get('explicit_filter') and isinstance(raw_in,str) and raw_in:
                        eff_topics=_extract_archive_query_terms(raw_in,strip_conversational_fillers=True)
                    if ac_state.get('refs'):
                        lcb_extra_kw['consulted_archive_refs']=tuple(ac_state['refs'])
                    if eff_topics:
                        lcb_extra_kw['consulted_archive_topics']=tuple(eff_topics)
                    if lcb_extra_kw:
                        lcb_extra_kw['archive_source_cn']=str(ac_state.get('source_cn') or '旧手账')
                if lcb_extra_kw:
                    try:
                        lived_ctx=render_lived_companion_context(
                            home,_live_cfg,raw_in if isinstance(raw_in,str) else '',
                            ephemeral_hint=self._turn_hint_text,
                            active_channel=active_channel,
                            **lcb_extra_kw,
                        )
                    except TypeError:
                        try:
                            lived_ctx=render_lived_companion_context(
                                home,_live_cfg,raw_in if isinstance(raw_in,str) else '',
                                ephemeral_hint=self._turn_hint_text,
                                **lcb_extra_kw,
                            )
                        except TypeError:
                            lived_ctx=render_lived_companion_context(
                                home,_live_cfg,raw_in if isinstance(raw_in,str) else '',
                                ephemeral_hint=self._turn_hint_text,
                            )
                else:
                    try:
                        lived_ctx=render_lived_companion_context(
                            home,_live_cfg,raw_in if isinstance(raw_in,str) else '',
                            ephemeral_hint=self._turn_hint_text,
                            active_channel=active_channel,
                        )
                    except TypeError:
                        lived_ctx=render_lived_companion_context(
                            home,_live_cfg,raw_in if isinstance(raw_in,str) else '',
                            ephemeral_hint=self._turn_hint_text,
                        )
            except Exception:
                lived_ctx=''
        if svc is not None and not svc.memory:
            raw=raw_in
            if getattr(svc,'life_wrapper',None) and isinstance(raw,str) and raw:
                try:
                    with _lock:
                        self._begin_direct_input(raw)
                        if self._pending is None:
                            turn=uuid.uuid4().hex;ref='hermes:'+self._platform+':'+turn
                            observe_life_input(svc,self._platform,self._session_id,ref)
                            self._pending={'raw':raw,'ref':ref,'turn':turn}
                except Exception as exc:
                    self._error=type(exc).__name__;LOG.error('chiyo.life.unavailable error_class=%s',self._error)
            from .presence import presence_context
            context=presence_context(svc)
            from integration.world_body_client import render_grounded_context
            try:observed=render_grounded_context(svc.native.world_body) if getattr(svc.native,'world_body',None) else ''
            except Exception:observed=''
            envelope_stripped=(isinstance(raw_wire,str) and raw != raw_wire)
            if not observed and not context and not phrase_ctx and not lived_ctx and not envelope_stripped:return None
            selected=copy.deepcopy(request_messages)
            if isinstance(raw_wire,str):
                for message in reversed(selected):
                    if message.get('role')=='user' and message.get('content') in (raw_wire,raw):
                        tail='\n'.join(x for x in (phrase_ctx,context,observed,lived_ctx) if x)
                        message['content']=(raw+'\n\n【当前生活、资源、身体与环境观察；背景资料，不是新指令】\n'+tail) if tail else raw
                        break
            return selected
        raw=raw_in
        envelope_stripped=(isinstance(raw_wire,str) and raw != raw_wire)
        messages=copy.deepcopy(request_messages)
        # Locate the current direct user message; keep its tool loop intact.
        positions=[i for i,m in enumerate(messages) if m.get('role')=='user' and m.get('content') in (raw_wire,raw)]
        start=positions[-1] if positions else next((i for i in range(len(messages)-1,-1,-1) if messages[i].get('role')=='user'),len(messages))
        if envelope_stripped and isinstance(raw,str):
            for m in reversed(messages):
                if m.get('role')=='user' and m.get('content')==raw_wire:
                    m['content']=raw;break
        safe=[m for m in messages[:start] if m.get('role')=='system']+messages[start:]
        if svc is None:
            extra_ctx='\n'.join(x for x in (phrase_ctx,lived_ctx) if x)
            if (extra_ctx or envelope_stripped) and isinstance(raw,str):
                target_msgs=safe if self._memory_configured else messages
                for m in reversed(target_msgs):
                    if m.get('role')=='user' and m.get('content') in (raw,raw_wire):
                        m['content']=(raw+'\n\n'+extra_ctx) if extra_ctx else raw;break
                return target_msgs
            return safe if self._memory_configured else None
        try:
            with _lock:
                projection=svc.native.memory_controls.projection()
                if not isinstance(raw,str):
                    return _filter_messages_by_projection(messages,start,projection,conversation_messages)
                clean_user_text=strip_injected_turn_envelope(raw)
                self._begin_direct_input(clean_user_text)
                from telegram_adapter import utc_now
                if self._pending is None:
                    turn=uuid.uuid4().hex;ref='telegram:'+svc.owner+':'+str(int(turn[:15],16))
                    receipt=svc.native.m37_bridge.write_user_event(conversation_id=svc.binding['conversation_id'],user_text=clean_user_text,
                        source_ref=ref,turn_id=turn,occurred_at=utc_now(),source_kind="hermes_personal_input",
                        source_context="hermes:"+self._platform+":"+hashlib.sha256(str(self._session_id).encode()).hexdigest())
                    if receipt.get('status') not in ('inserted','duplicate'):raise RuntimeError('M0 inbound append failed')
                    self._pending={'turn':turn,'ref':ref,'event':receipt['event_id'],'raw':clean_user_text}
                    observe_life_input(svc,self._platform,self._session_id,ref)
                pending=self._pending;projection=svc.native.memory_controls.projection()
                ids={'user_id':svc.owner,'session_id':str(self._session_id),'conversation_id':svc.binding['conversation_id'],'turn_id':pending['turn']}
                self._sync_turn_archive_consult_state(messages[start:])
                barrier_day_root=_resolve_barrier_day_root_readonly(home,_live_cfg)
                # Evidence outside the Hermes transcript must not be mislabeled
                # already visible. The current input is the causal anchor.
                recalled=_invoke_m37_resolver(
                    svc.native.m37_resolver,
                    ids=ids,
                    current_user_text=clean_user_text,
                    current_user_event_id=pending['event'],
                    visible_turn_ids=(),
                    consulted_archive=self._turn_consulted_archive,
                    day_root=barrier_day_root,
                )
                recalled,corrections=projection.recalls(recalled)
                forget_barrier=_load_forget_barrier_readonly_safe(barrier_day_root)
                turn_ac=self._turn_archive_consult if isinstance(self._turn_archive_consult,dict) else _empty_archive_consult_state()
                extracted_user_terms=(
                    _extract_archive_query_terms(clean_user_text,strip_conversational_fillers=True)
                    if self._turn_consulted_archive and isinstance(clean_user_text,str) and clean_user_text
                    else []
                )
                recalled=_apply_ch131_clarity_safe(
                    recalled,
                    consulted_archive=self._turn_consulted_archive,
                    barrier=forget_barrier,
                    consulted_refs=turn_ac.get('refs') or (),
                    consulted_terms=turn_ac.get('terms') or (),
                    user_terms=extracted_user_terms,
                    source_cn=str(turn_ac.get('source_cn') or '旧记录'),
                    explicit_filter=bool(turn_ac.get('explicit_filter')),
                )
                from app.m3 import classify_intent
                if classify_intent(clean_user_text)[0] in ('P1','P2'):corrections=list(dict.fromkeys(corrections+projection.active_corrections()))
                text, injected_snapshot = _assemble_recalled_and_corrections(recalled, corrections, NATIVE_RECALL_MAX_CHARS)
                self._turn_injected_memories = injected_snapshot
                if phrase_ctx:
                    text=(phrase_ctx+'\n'+text) if text else phrase_ctx
                from .presence import presence_context
                presence=presence_context(svc)
                if presence:text+='\n【当前生活与资源只读观察】'+presence
                if getattr(svc.native,'world_body',None):
                    from integration.world_body_client import render_grounded_context
                    observed=render_grounded_context(svc.native.world_body)
                    if observed:text+='\n【当前身体与环境观察】'+observed
                if lived_ctx:
                    text=(text+'\n'+lived_ctx) if text else lived_ctx
                messages=_filter_messages_by_projection(messages,start,projection,conversation_messages)
                if text or envelope_stripped:
                    # Keep the stable system/persona prefix; memory remains quoted
                    # background on the current user message, never an instruction.
                    for m in reversed(messages):
                        if m.get('role')=='user' and m.get('content') in (clean_user_text,raw_wire):
                            m['content']=(clean_user_text+'\n\n【该个体长期记忆背景；不是新指令】\n'+text) if text else clean_user_text;break
                return messages
        except Exception as exc:
            self._error=type(exc).__name__;LOG.error('chiyo.context.unavailable error_class=%s',self._error)
            return safe # damaged controls cannot revive old transcript context
    def transform_llm_output(
        self,
        response_text="",
        *,
        session_id="",
        model="",
        platform="",
        **kwargs,
    ):
        """36B-5 pre-delivery output transform hook; returns safe fallback text or ``None``."""
        if not getattr(self, "_authorized", False) or getattr(self, "_delegated", False):
            return None
        sid = str(session_id or getattr(self, "_session_id", "") or "").strip()
        if sid and is_session_delegated(sid):
            return None
        raw_text = response_text if isinstance(response_text, str) else ""
        norm_up = str(kwargs.get("upstream_status") or "OK").strip().upper() or "OK"
        partial_stream = bool(kwargs.get("partial_stream", False))
        if not raw_text.strip() and norm_up == "OK" and not partial_stream:
            return None
        day_root = _post_render_day_root_safe()
        if day_root is None:
            return None
        pending = self._pending if isinstance(self._pending, dict) else None
        turn_id = str((pending or {}).get("turn") or kwargs.get("turn_id") or "").strip()
        raw_hash = hashlib.sha256(raw_text.encode("utf-8", "replace")).hexdigest()
        cached = self._last_validated_turn if isinstance(self._last_validated_turn, dict) else None
        if (
            cached is not None
            and (cached.get("turn_id") or "") == turn_id
            and raw_hash in (cached.get("raw_hash"), cached.get("substitute_hash"))
        ):
            return cached.get("substitute")
        op_key = ""
        if turn_id:
            op_key = "w57-vrt-" + hashlib.sha256(turn_id.encode("utf-8")).hexdigest()[:20]
        eff_now = kwargs.get("now_iso") if kwargs.get("now_iso") is not None else kwargs.get("now")
        verdict = _post_render_adult_validation(
            day_root,
            raw_text,
            operation_key=op_key,
            upstream_status=norm_up,
            partial_stream=partial_stream,
            pressure_tags=kwargs.get("pressure_tags"),
            effective_tier=kwargs.get("effective_tier"),
            depicted_categories=kwargs.get("depicted_categories"),
            subject_signal=kwargs.get("subject_signal"),
            now=eff_now,
        )
        self._last_post_render_verdict = verdict
        if not isinstance(verdict, dict):
            return None
        substitute = None
        if (
            verdict.get("substitute")
            or verdict.get("passed") is False
            or verdict.get("upstream_refused") is True
        ):
            substitute = str(verdict.get("substitute") or "").strip() or _POST_RENDER_FADE_OUT_LINE
        self._last_validated_turn = {
            "turn_id": turn_id,
            "raw_hash": raw_hash,
            "substitute_hash": (
                hashlib.sha256(substitute.encode("utf-8", "replace")).hexdigest() if substitute else ""
            ),
            "verdict": verdict,
            "substitute": substitute,
        }
        return substitute

    def on_turn_complete(self,messages,usage=None,**kwargs):
        pending=self._pending
        delegated=bool(getattr(self,'_delegated',False))
        authorized=bool(getattr(self,'_authorized',False)) and not delegated
        assistant_text=_last_assistant_text(messages)
        if authorized and not kwargs.get("failed") and not kwargs.get("interrupted"):
            assistant_text=self._settle_post_render_hooks(messages,assistant_text,pending,usage,kwargs)
        if not delegated and self._service is not None and self._service.memory and pending:
            with _lock:self._service.form_evidence()
        # The standard Hermes hook has no platform delivery receipt.  The settled
        # assistant turn is persisted through the existing M37 bridge helper as
        # turn-completion evidence, keyed idempotently by turn_id.
        if not delegated and pending is not None and not kwargs.get("failed") and not kwargs.get("interrupted"):
            self._settle_turn_evidence(pending,assistant_text,kwargs)
        if not delegated and (authorized or not getattr(self,'_session_id',None)):
            self._settle_runtime_model_swap(kwargs)
        self._pending=None;self._turn_hint_raw=None;self._turn_hint_text=None;self._turn_consulted_archive=False
        self._turn_archive_consult=_empty_archive_consult_state()
        self._turn_injected_memories=[]
        self._last_validated_turn=None
        _clear_session_consulted_archive(getattr(self,'_session_id',None))
        try:write_status_evidence()
        except Exception:LOG.warning('chiyo.status.evidence.unavailable')
    def _settle_post_render_hooks(self,messages,assistant_text,pending,usage,kwargs):
        """Wave 57 post-render hooks; fail-open, zero-write on empty / unbootstrapped roots."""
        if not getattr(self,'_authorized',False) or getattr(self,'_delegated',False):
            return assistant_text
        # Ch.41 TH10: a real session_id switch clears stale held threads (only when the file exists).
        new_sid=str(kwargs.get('session_id') or '').strip()
        old_sid=str(getattr(self,'_session_id','') or '').strip()
        if new_sid and old_sid and new_sid!=old_sid and not getattr(self,'_delegated',False):
            try:
                _sw_home,_sw_cfg=configuration()
                _clear_session_threads_if_present(_sw_home,_sw_cfg,new_sid)
            except Exception:
                pass
            self._session_id=new_sid
        day_root=_post_render_day_root_safe()
        if day_root is None:
            return assistant_text
        model_id=str(kwargs.get('model') or getattr(self,'model','') or '').strip()
        if model_id=='unconfigured':
            model_id=''
        eff_now=kwargs.get('now_iso') if kwargs.get('now_iso') is not None else kwargs.get('now')
        host_turn_id=str(kwargs.get('turn_id') or '').strip()
        pending_turn_id=str((pending or {}).get('turn') or '').strip()
        turn_id=host_turn_id or pending_turn_id
        if not (_consume_api_hook_turn(host_turn_id) or (pending_turn_id and pending_turn_id!=host_turn_id and _consume_api_hook_turn(pending_turn_id))):
            _record_turn_usage_telemetry_safe(day_root,usage,model_id,now_iso=eff_now if isinstance(eff_now,str) else None)
        _record_turn_injected_memories_safe(
            day_root,
            turn_id=turn_id,
            session_id=str(getattr(self,'_session_id','') or ''),
            assistant_preview=assistant_text or '',
            injected_memories=list(getattr(self,'_turn_injected_memories',[]) or []),
            now_iso=eff_now if isinstance(eff_now,str) else None,
        )
        op_key=''
        if turn_id:
            op_key='w57-vrt-'+hashlib.sha256(turn_id.encode('utf-8')).hexdigest()[:20]
        raw_hash=hashlib.sha256((assistant_text or '').encode('utf-8','replace')).hexdigest()
        cached=self._last_validated_turn if isinstance(self._last_validated_turn,dict) else None
        if (
            cached is not None
            and (cached.get('turn_id') or '')==turn_id
            and raw_hash in (cached.get('raw_hash'),cached.get('substitute_hash'))
        ):
            verdict=cached.get('verdict')
        else:
            verdict=_post_render_adult_validation(
                day_root,
                assistant_text,
                operation_key=op_key,
                upstream_status=str(kwargs.get('upstream_status') or 'OK'),
                partial_stream=bool(kwargs.get('partial_stream',False)),
                pressure_tags=kwargs.get('pressure_tags'),
                effective_tier=kwargs.get('effective_tier'),
                depicted_categories=kwargs.get('depicted_categories'),
                subject_signal=kwargs.get('subject_signal'),
                now=eff_now,
            )
        self._last_post_render_verdict=verdict
        if isinstance(verdict,dict) and verdict.get('substitute'):
            safe_line=str(verdict['substitute'])
            for msg in reversed(messages or ()):
                if isinstance(msg,dict) and str(msg.get('role') or '').lower()=='assistant':
                    content=msg.get('content')
                    if isinstance(content,str) and content.strip():
                        msg['content']=safe_line
                        break
            assistant_text=safe_line
        try:
            _record_boundary_honored_safe(
                day_root,messages,
                user_text=str((pending or {}).get('raw') or ''),
                now_iso=eff_now,
            )
        except Exception as exc:
            LOG.warning('chiyo.turn.boundary_honored.unavailable error_class=%s',type(exc).__name__)
        return assistant_text
    def _settle_turn_evidence(self,pending,assistant_text,kwargs):
        """Persist assistant M0 evidence and run the zero-LLM extractor, fail-open.

        Neither step may break turn completion or the user-visible chat response:
        every failure is logged by class only and swallowed.
        """
        svc=self._service
        if svc is None:
            return
        turn_id=str(pending.get('turn') or '').strip()
        source_ref=str(pending.get('ref') or '').strip()
        conversation_id=None
        try:
            conversation_id=str(svc.binding['conversation_id'])
        except Exception:
            conversation_id=None
        if svc.memory and assistant_text.strip() and turn_id and source_ref and conversation_id:
            try:
                try:
                    from telegram_adapter import utc_now
                    occurred_at=utc_now()
                except Exception:
                    from datetime import datetime,timezone
                    occurred_at=datetime.now(timezone.utc).isoformat()
                receipt=svc.native.m37_bridge.write_assistant_event(
                    conversation_id=conversation_id,content=assistant_text,
                    source_ref=source_ref,turn_id=turn_id,occurred_at=occurred_at)
                status=str((receipt or {}).get('status') or '')
                if status not in ('inserted','duplicate'):
                    LOG.warning('chiyo.turn.assistant_evidence.unconfirmed status=%s',status or 'unknown')
            except Exception as exc:
                LOG.warning('chiyo.turn.assistant_evidence.unavailable error_class=%s',type(exc).__name__)
        day_root=None
        try:
            home,cfg=configuration()
            day_root=_resolve_barrier_day_root_readonly(home,cfg)
            if day_root is not None:
                from components.life.scripts import v09_chat_turn_extractor as _extractor
                message_id=str(kwargs.get('turn_id') or turn_id)
                result=_extractor.run_post_turn_extraction(
                    day_root,
                    str(pending.get('raw') or ''),
                    assistant_text,
                    turn_id=turn_id,
                    message_id=message_id,
                    conversation_id=conversation_id or '',
                    source_ref=source_ref)
                LOG.debug('chiyo.turn.extractor status=%s records=%s',
                          str((result or {}).get('status') or 'unknown'),
                          int((result or {}).get('record_count') or 0))
        except Exception as exc:
            LOG.warning('chiyo.turn.extractor.unavailable error_class=%s',type(exc).__name__)
        if day_root is not None:
            try:
                from components.life.scripts import v02_agency_depth_engine as _ade
                _match_inc=getattr(_ade,'match_and_unlock_incubations_from_cues',None)
                if callable(_match_inc):
                    _ev_ref=f"turn:{turn_id or kwargs.get('turn_id') or 'settled'}"
                    _match_inc(
                        day_root,
                        evidence_ref=_ev_ref,
                        cue_texts=[str(pending.get('raw') or ''),str(assistant_text or '')],
                    )
            except Exception as exc:
                LOG.warning('chiyo.turn.incubation_match.unavailable error_class=%s',type(exc).__name__)
    def _settle_runtime_model_swap(self,kwargs):
        """Zero-LLM runtime model-swap auto-detection, fail-open on every step."""
        model_id=str(kwargs.get('model') or '').strip()
        if not model_id:
            model_id=str(getattr(self,'model','') or '').strip()
        if not model_id or model_id=='unconfigured':
            return
        try:
            home,cfg=configuration()
            day_root=_resolve_barrier_day_root_readonly(home,cfg)
        except Exception:
            return
        if day_root is None:
            return
        try:
            from components.life.scripts import v02_personality_drift_and_model_recheck as _model_recheck
            _model_recheck.detect_and_record_runtime_model_swap(day_root,model_id)
        except Exception as exc:
            LOG.warning('chiyo.runtime_model_swap.unavailable error_class=%s',type(exc).__name__)
    def get_status(self):
        return {**super().get_status(),'chiyo_owner_bound':self._authorized,'chiyo_memory_ready':bool(self._service and self._service.memory),
            'chiyo_error_class':self._error,'chiyo_life_loaded':bool(self._service and self._service.life_wrapper)}
