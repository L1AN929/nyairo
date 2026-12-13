#!/usr/bin/env python3
"""实时具身与日常感知只读投影桥（Zero-Write / 超时受控 / 字节有界）。

它做什么：
- 把 ``0.2``（居家穿搭/重逢锚点/共同习惯/待定小约定）与 ``0.3``（角色包动态名字代词、
  五感与躯体冷暖照顾、v03 生病负荷/经济分量/双手占用与同屋共处、书桌共在/桌面茶点/容器印象、
  自主拒绝立场锁/挂着的话题/情绪张力、36B 成年亲密状态与尺度边界）浓缩成一段 ``<= 2800`` 字符的
  只读背景事实，供 ``hermes_plugin.ChiyoContextEngine.select_context`` 注入对话上下文。

四条硬约束：
1. **严格零写入（Zero-Write）**：只走 loopback ``GET`` 或本地 ``day_root/phone/*.json`` 纯只读解析，
   绝不创建目录、绝不改写任何文件、绝不推进或触发任何状态副作用。
2. **超时受控与静默降级**：整轮单调时钟总预算 ``<= 0.8s``；手机服务未启动、端口不可达或未配置本地
   状态目录时静默返回 ``""``，绝不抛异常阻塞聊天。
3. **动态中立身份（拒绝写死特定角色名或性别代词）**：名字与代词统一从角色包读取，缺省回退 ``TA``。
4. **36B 隐私铁律**：绝不读取、拼装或暴露 ``solo`` / ``solo_slot`` / ``solo_ledger`` 无记忆独处槽；
   亦绝不把 ``TRANSCRIPT`` / ``MOMENT`` 原文拉进普通上下文。
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import os
import re
import tempfile
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence
from urllib.parse import urlsplit

MAX_LIVED_CONTEXT_CHARS = 2800
TOTAL_TIMEOUT_BUDGET_S = 0.8
CONCURRENT_HTTP_BUDGET_S = 0.42
PROBE_TIMEOUT_S = 0.22
DEFAULT_HINT_TTL_S = 90.0
TIGHT_BUDGET_CENTS_THRESHOLD = 2500
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost"})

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


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D401
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


# ---------------------------------------------------------------------------------------------
# Pure read-only helpers (NEVER write or create anything on disk)
# ---------------------------------------------------------------------------------------------


def _one_line(value: Any, limit: int = 80) -> str:
    if value is None:
        return ""
    text = " ".join(str(value).replace("\x00", "").split()).strip()
    return text[:limit]


def _one_line_clean(value: Any, limit: int = 80) -> str:
    if value is None:
        return ""
    text = " ".join(str(value).replace("\x00", "").split()).strip()
    if len(text) <= limit:
        return text
    if limit <= 2:
        return text[:limit]
    return text[: limit - 1].rstrip("，、；：,;: ") + "…"


def _desire_matches_surfaced(candidate: str, surfaced_texts: Optional[Sequence[str]]) -> bool:
    if not surfaced_texts:
        return False
    cand = " ".join(str(candidate or "").split()).strip().rstrip("…")
    if not cand:
        return False
    for raw in surfaced_texts:
        surf = " ".join(str(raw or "").split()).strip().rstrip("…")
        if not surf:
            continue
        if cand == surf:
            return True
        shorter, longer = (cand, surf) if len(cand) <= len(surf) else (surf, cand)
        if len(shorter) >= 6 and longer.startswith(shorter):
            return True
    return False


def _parse_iso(value: Any) -> Optional[datetime]:
    if not isinstance(value, str) or not value.strip():
        return None
    raw = value.strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(raw)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def _read_json_readonly(path: Optional[Path]) -> Optional[dict[str, Any]]:
    if path is None:
        return None
    try:
        if path.is_symlink() or path.parent.is_symlink() or not path.is_file():
            return None
        raw = path.read_text(encoding="utf-8")
        parsed = json.loads(raw)
    except (OSError, ValueError, TypeError):
        return None
    return parsed if isinstance(parsed, dict) else None


def _read_json_nonsymlink_rel(root: Optional[Path], *rel_parts: str) -> Optional[dict[str, Any]]:
    """Read ``root / rel_parts`` strictly zero-write while checking root, parent, and leaf symlinks."""
    if root is None:
        return None
    try:
        if root.is_symlink():
            return None
        cur = root
        for seg in rel_parts:
            cur = cur / seg
            if cur.is_symlink():
                return None
        if not cur.is_file():
            return None
        parsed = json.loads(cur.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError, TypeError):
        return None
    return parsed if isinstance(parsed, dict) else None


def _read_microzone_ecology_view_zero_write(
    root: Path, *, include_private: bool
) -> Optional[Mapping[str, Any]]:
    """Read the microzone ecology projection read-only, or ``None`` when unavailable.

    Worker 8A owns ``v08_microzone_ecology``; that module may not exist yet, so this
    import is deliberately guarded and degrades to ``None`` instead of raising.  It
    never creates a directory, file or mtime -- the projection is a pure read.
    """

    mod: Any = None
    try:
        from components.world.scripts import v08_microzone_ecology as mod  # type: ignore[no-redef]
    except Exception:  # noqa: BLE001 - absence is a clean no-op
        try:
            import v08_microzone_ecology as mod  # type: ignore[no-redef]
        except Exception:  # noqa: BLE001
            return None
    reader = getattr(mod, "read_microzone_ecology_view", None)
    if not callable(reader):
        return None
    actor = "subject" if include_private else "partner"
    try:
        # The real engine (Worker 8A) takes ``actor_side`` and redacts the private
        # work breakpoint itself under the partner door; the keyword ladders below
        # keep this safe should a different signature ever land.
        view = reader(root, actor_side=actor)
    except TypeError:
        try:
            view = reader(root, include_private=include_private)
        except TypeError:
            try:
                view = reader(root)
            except Exception:  # noqa: BLE001
                return None
        except Exception:  # noqa: BLE001
            return None
    except Exception:  # noqa: BLE001
        return None
    return view if isinstance(view, Mapping) else None


def _read_matter_space_projection_zero_write(
    root: Path, *, include_private: bool, now_iso: Optional[str] = None
) -> Optional[Mapping[str, Any]]:
    """Read the real physical room read-only, partner-safe by construction.

    ``include_private=False`` asks the engine for its partner door, which already
    omits private zones, private objects and unshared corner names -- so nothing
    here can leak a private fact.  A missing engine or state file degrades to
    ``None`` and never creates a byte.
    """

    root_p = root if isinstance(root, Path) else Path(root)
    try:
        world_dir = root_p / "world"
        ms_file = world_dir / "v08_matter_space.json"
        if root_p.is_symlink() or world_dir.is_symlink() or ms_file.is_symlink():
            return None
    except OSError:
        return None
    try:
        from components.world.scripts import v08_universal_matter as matter  # type: ignore[no-redef]
    except Exception:  # noqa: BLE001 - absence is a clean no-op
        try:
            import v08_universal_matter as matter  # type: ignore[no-redef]
        except Exception:  # noqa: BLE001
            return None
    actor = "subject" if include_private else "partner"
    try:
        view = matter.read_matter_space_view(root_p, actor_side=actor, now_iso=now_iso)
    except Exception:  # noqa: BLE001
        return None
    return view if isinstance(view, Mapping) else None


def _body_num_or_none(value: Any) -> Optional[float]:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    fval = float(value)
    if fval != fval:
        return None
    return fval


def _read_body_runtime_zero_write(
    day_root: Optional[Path | str],
) -> Optional[dict[str, Any]]:
    """Read acute body runtime.json via resolve_instance_paths (100% zero-write).

    Surfaces ONLY genuinely notable acute somatic states for TA (high fatigue,
    hunger, thirst, toilet urgency, thermal chill/overheat, or active sleep_like
    recovery). Calm/normal defaults produce ``has_notable_acute=False`` and
    ``notable_cues=[]`` so the Calm Gate stays silent.
    """
    if day_root is None:
        return None
    root_path = Path(day_root)
    candidates: list[Path] = []
    try:
        from components.world.scripts import instance_paths as _ip
        candidates.append(_ip.resolve_instance_paths(root_path).body_runtime_json)
    except Exception:
        try:
            import instance_paths as _ip  # type: ignore[no-redef]
            candidates.append(_ip.resolve_instance_paths(root_path).body_runtime_json)
        except Exception:
            pass
    for fallback in (
        root_path / "one-day" / "world-home" / "data" / "body" / "runtime.json",
        root_path / "world-home" / "data" / "body" / "runtime.json",
        root_path / "data" / "body" / "runtime.json",
    ):
        if fallback not in candidates:
            candidates.append(fallback)

    doc: Optional[dict[str, Any]] = None
    for cand in candidates:
        loaded = _read_json_readonly(cand)
        if isinstance(loaded, Mapping):
            doc = dict(loaded)
            break
    if doc is None:
        return None

    somatic = doc.get("somatic") if isinstance(doc.get("somatic"), Mapping) else {}
    lived_needs = doc.get("lived_needs") if isinstance(doc.get("lived_needs"), Mapping) else {}
    levels = lived_needs.get("levels") if isinstance(lived_needs.get("levels"), Mapping) else {}
    recovery = doc.get("recovery") if isinstance(doc.get("recovery"), Mapping) else {}

    fatigue = _body_num_or_none(somatic.get("fatigue"))
    warmth = _body_num_or_none(somatic.get("warmth"))
    hunger = _body_num_or_none(levels.get("hunger"))
    thirst = _body_num_or_none(levels.get("thirst"))
    toilet = _body_num_or_none(levels.get("toilet"))

    rec_state = str(recovery.get("state") or "inactive").strip().lower()
    rec_mode = str(recovery.get("mode") or "").strip().lower()
    sleep_like_active = rec_state == "active" and rec_mode == "sleep_like"

    notable_cues: list[str] = []
    if sleep_like_active:
        notable_cues.append("正处在深睡休养中")
    if fatigue is not None and fatigue >= 0.65:
        notable_cues.append("眼下颇为困倦疲惫" if fatigue >= 0.80 else "有些疲惫犯困")
    if hunger is not None and hunger >= 0.65:
        notable_cues.append("肚子已经很饿" if hunger >= 0.85 else "有点饿了")
    if thirst is not None and thirst >= 0.65:
        notable_cues.append("嗓子发干很想喝水" if thirst >= 0.85 else "有些口渴")
    if toilet is not None and toilet >= 0.75:
        notable_cues.append("有点想去趟洗手间")
    if warmth is not None and warmth <= 0.35:
        notable_cues.append("身上偏凉手脚发冷" if warmth <= 0.22 else "觉得有点凉")
    elif warmth is not None and warmth >= 0.75:
        notable_cues.append("身上发闷偏热")

    return {
        "present": True,
        "has_notable_acute": bool(notable_cues),
        "notable_cues": notable_cues,
        "fatigue": round(fatigue, 4) if fatigue is not None else None,
        "warmth": round(warmth, 4) if warmth is not None else None,
        "hunger": round(hunger, 4) if hunger is not None else None,
        "thirst": round(thirst, 4) if thirst is not None else None,
        "toilet": round(toilet, 4) if toilet is not None else None,
        "sleep_like_active": sleep_like_active,
        "recovery_state": rec_state,
        "recovery_mode": rec_mode,
    }


def _valid_loopback_base_url(raw_url: Any) -> Optional[str]:
    text = str(raw_url or "").strip()
    if not text:
        return None
    parts = urlsplit(text)
    if parts.scheme != "http" or (parts.hostname or "").lower() not in LOOPBACK_HOSTS:
        return None
    if not parts.port or parts.path not in ("", "/") or parts.query or parts.fragment:
        return None
    return f"http://{(parts.hostname or '').lower()}:{int(parts.port)}"


def _resolve_capability_readonly(
    home: Path, phone_cfg: Mapping[str, Any], base_url: str
) -> Optional[str]:
    direct = str(phone_cfg.get("capability") or "").strip()
    if len(direct) >= 16 and " " not in direct and "\n" not in direct and "\r" not in direct:
        return direct

    cap_file = str(phone_cfg.get("capability_file") or "").strip()
    profile_home = str(phone_cfg.get("profile_home") or "").strip()
    candidate: Optional[Path] = None
    if cap_file:
        p = Path(cap_file).expanduser()
        candidate = p if p.is_absolute() else (home / p)
    elif profile_home:
        candidate = Path(profile_home).expanduser() / "run" / "phone-capability.json"

    doc = _read_json_readonly(candidate)
    if not isinstance(doc, Mapping):
        return None
    if str(doc.get("endpoint") or "").strip() != base_url:
        return None
    token = str(doc.get("token") or "").strip()
    if len(token) >= 16 and " " not in token:
        return token
    return None


def _http_get_json(
    base_url: str,
    path: str,
    *,
    capability: Optional[str],
    send_model_actor: bool = True,
    deadline: float,
    is_probe: bool = False,
) -> tuple[Optional[int], Optional[dict[str, Any]]]:
    remaining = deadline - time.monotonic()
    if remaining <= 0.015:
        return None, None
    timeout = min(PROBE_TIMEOUT_S if is_probe else 0.25, remaining)

    def _do(cap: Optional[str]) -> tuple[Optional[int], Optional[dict[str, Any]]]:
        req = urllib.request.Request(base_url + path, method="GET")
        req.add_header("Accept", "application/json")
        if send_model_actor:
            req.add_header("X-Phone-Actor", "model")
        if cap:
            req.add_header("Authorization", "Bearer " + cap)
            req.add_header("X-Phone-Capability", cap)
        try:
            opener = urllib.request.build_opener(_NoRedirect)
            with opener.open(req, timeout=timeout) as resp:
                raw = resp.read()
                code = int(resp.status)
        except urllib.error.HTTPError as err:
            try:
                raw = err.read()
            except Exception:
                raw = b""
            code = int(err.code)
        except (urllib.error.URLError, TimeoutError, OSError):
            return None, None
        try:
            parsed = json.loads(raw.decode("utf-8"))
        except Exception:
            parsed = None
        return code, (parsed if isinstance(parsed, dict) else None)

    code, doc = _do(capability)
    if code == 403 and capability and (deadline - time.monotonic()) > 0.02:
        # Server may run with capability=None; cleanly fall back to default read without forging.
        code, doc = _do(None)
    return code, doc


def _unwrap_data(doc: Optional[Mapping[str, Any]]) -> Optional[dict[str, Any]]:
    if not isinstance(doc, Mapping):
        return None
    if doc.get("ok") is False:
        return None
    inner = doc.get("data")
    if isinstance(inner, Mapping):
        return dict(inner)
    return dict(doc)


def _resolve_day_root_candidates(home: Path, cfg: Mapping[str, Any]) -> list[Path]:
    """Ordered candidate day_root directories for ephemeral_turn_hint.json & local phone state."""
    phone_cfg = cfg.get("phone") if isinstance(cfg.get("phone"), Mapping) else {}
    out: list[Path] = []

    def _add(p: Path) -> None:
        if p not in out:
            out.append(p)

    # 1. phone_cfg["day_root"] / cfg["day_root"]
    for raw_dr in (
        phone_cfg.get("day_root") if isinstance(phone_cfg, Mapping) else None,
        cfg.get("day_root"),
    ):
        if isinstance(raw_dr, (str, Path)) and str(raw_dr).strip():
            p = Path(str(raw_dr).strip()).expanduser()
            _add(p if p.is_absolute() else (home / p))

    def _has_dir_entries(p: Path) -> bool:
        try:
            if not p.exists() or p.is_symlink() or not p.is_dir():
                return False
            return any(p.iterdir())
        except OSError:
            return False

    # 2. Path(capability_file).parent.parent
    cap_file = str(phone_cfg.get("capability_file") or "").strip() if isinstance(phone_cfg, Mapping) else ""
    if cap_file:
        cp = Path(cap_file).expanduser()
        cp = cp if cp.is_absolute() else (home / cp)
        if len(cp.parents) >= 2:
            _add(cp.parent.parent)
            if cp.parent.parent.name == "one-day" and len(cp.parents) >= 3 and _has_dir_entries(cp.parent.parent):
                _add(cp.parent.parent.parent)

    # 3. phone_cfg["profile_home"] (when it has a phone subdir, or its parent)
    prof_home = str(phone_cfg.get("profile_home") or "").strip() if isinstance(phone_cfg, Mapping) else ""
    if prof_home:
        ph = Path(prof_home).expanduser()
        ph = ph if ph.is_absolute() else (home / ph)
        _add(ph)
        if ph.name == "one-day" and _has_dir_entries(ph):
            _add(ph.parent)

    # 4. cfg["world_home"]
    wh = cfg.get("world_home")
    if isinstance(wh, (str, Path)) and str(wh).strip():
        wp = Path(str(wh).strip()).expanduser()
        _add(wp if wp.is_absolute() else (home / wp))

    return out


def consume_ephemeral_turn_hint(home: Path, cfg: Mapping[str, Any]) -> str:
    """Consume one-shot ``<day_root>/phone/ephemeral_turn_hint.json`` if present & fresh.

    Never creates directories or files; if the file exists (fresh, expired, or malformed),
    unlinks it immediately so it can never leak into subsequent turns or background runs.
    """
    if not isinstance(cfg, Mapping):
        return ""
    home_path = Path(home)
    candidates: list[Path] = []
    for root in _resolve_day_root_candidates(home_path, cfg):
        for sub in (root / "phone" / "ephemeral_turn_hint.json", root / "one-day" / "phone" / "ephemeral_turn_hint.json"):
            if sub not in candidates:
                candidates.append(sub)
    for fallback_rel in (
        home_path / "one-day" / "phone" / "ephemeral_turn_hint.json",
        home_path / "phone" / "ephemeral_turn_hint.json",
    ):
        if fallback_rel not in candidates:
            candidates.append(fallback_rel)

    for hint_path in candidates:
        try:
            if hint_path.is_symlink() or not hint_path.is_file():
                continue
        except OSError:
            continue
        doc: Optional[dict[str, Any]] = None
        try:
            raw_txt = hint_path.read_text(encoding="utf-8")
            parsed = json.loads(raw_txt)
            if isinstance(parsed, dict):
                doc = parsed
        except Exception:
            doc = None
        finally:
            try:
                hint_path.unlink(missing_ok=True)
            except OSError:
                pass

        if not isinstance(doc, Mapping):
            continue
        try:
            created_at = float(doc.get("created_at_unix") or 0.0)
            ttl_sec = float(doc.get("ttl_seconds") or DEFAULT_HINT_TTL_S)
        except (TypeError, ValueError):
            continue
        if created_at <= 0.0 or abs(time.time() - created_at) > max(1.0, ttl_sec):
            continue
        guidance = str(doc.get("guidance") or "").strip()
        if guidance:
            return "[当前真实处境与自主节律（仅本轮生效，请自然体现，勿复述本说明）]\n" + guidance
    return ""


def _locate_phone_state_dir(
    home: Path, cfg: Mapping[str, Any]
) -> tuple[Optional[Path], bool]:
    """Return ``(phone_dir_or_none, explicitly_configured_root_exists)`` with 0 writes."""

    explicit_roots = _resolve_day_root_candidates(home, cfg)

    checked_roots: list[Path] = []
    candidates: list[Path] = []
    for root in explicit_roots:
        try:
            if not root.is_symlink() and root.is_dir():
                checked_roots.append(root)
                candidates.extend([
                    root / "phone",
                    root / "one-day" / "phone",
                ])
                if root.name in ("one-day", "world-home", "world", "life", "body", "memory", "state", "chiyo", "data"):
                    try:
                        has_entries = any(root.iterdir())
                    except OSError:
                        has_entries = False
                    if has_entries:
                        candidates.extend([
                            root.parent / "phone",
                            root.parent / "one-day" / "phone",
                        ])
        except OSError:
            continue

    # Also check non-intrusive standard subdirectories under ``home`` ONLY if they already exist
    for rel in (
        home / "one-day" / "phone",
        home / "chiyo" / "state" / "phone",
        home / "phone",
    ):
        candidates.append(rel)

    for cand in candidates:
        try:
            if not cand.is_symlink() and cand.is_dir():
                return cand, True
        except OSError:
            continue

    probe_roots = list(checked_roots)
    if home not in probe_roots:
        probe_roots.append(home)
    for pr in probe_roots:
        try:
            if pr.is_symlink() or not pr.is_dir():
                continue
        except OSError:
            continue
        for sub_name in ("life", "memory", "state", "world", "body"):
            sub_dir = pr / sub_name
            try:
                if not sub_dir.is_symlink() and sub_dir.is_dir():
                    for jf in sub_dir.iterdir():
                        if jf.suffix == ".json" and not jf.is_symlink() and jf.is_file():
                            return None, True
            except OSError:
                continue
        for marker_rel in (
            ("data", "world", "world_companionship_stroll.json"),
            ("chiyo", "config.json"),
            (".nyairo-desktop.json",),
        ):
            marker = pr.joinpath(*marker_rel)
            try:
                if not marker.is_symlink() and marker.is_file():
                    return None, True
            except OSError:
                continue

    return None, False


# ---------------------------------------------------------------------------------------------
# Section formatters (accept either HTTP projection dicts or raw stored JSON snapshots)
# ---------------------------------------------------------------------------------------------


def _extract_identity(
    char_http: Optional[Mapping[str, Any]],
    char_disk: Optional[Mapping[str, Any]],
    *,
    desktop_doc: Optional[Mapping[str, Any]] = None,
) -> tuple[str, str, list[str]]:
    name = ""
    pronoun = ""
    acc_labels: list[str] = []

    if isinstance(char_http, Mapping):
        active = (
            char_http.get("active_pack")
            if isinstance(char_http.get("active_pack"), Mapping)
            else char_http
        )
        name = _one_line(active.get("display_name") or active.get("name"), 32)
        pronoun = _one_line(active.get("pronouns") or active.get("pronoun"), 16)
        accs = (
            active.get("everyday_accessories")
            or char_http.get("everyday_accessories")
            or []
        )
        if isinstance(accs, list):
            for item in accs[:3]:
                if isinstance(item, Mapping) and item.get("label"):
                    mode = _one_line(item.get("mode"), 20)
                    lbl = _one_line(item.get("label"), 24)
                    acc_labels.append(f"{lbl}({mode})" if mode else lbl)

    if (not name or name == "TA" or not pronoun or pronoun == "TA") and isinstance(char_disk, Mapping):
        pack_doc = (
            char_disk.get("pack_doc")
            if isinstance(char_disk.get("pack_doc"), Mapping)
            else (char_disk.get("pack") if isinstance(char_disk.get("pack"), Mapping) else char_disk)
        )
        if not name or name == "TA":
            disk_name = _one_line(pack_doc.get("display_name") or pack_doc.get("name"), 32)
            if disk_name:
                name = disk_name
        if not pronoun or pronoun == "TA":
            disk_pron = _one_line(pack_doc.get("pronouns") or pack_doc.get("pronoun"), 16)
            if disk_pron:
                pronoun = disk_pron
        if not acc_labels:
            accs = (
                char_disk.get("everyday_accessories")
                or pack_doc.get("starter_accessories")
                or []
            )
            if isinstance(accs, list):
                for item in accs[:3]:
                    if isinstance(item, Mapping) and item.get("label"):
                        mode = _one_line(item.get("mode"), 20)
                        lbl = _one_line(item.get("label"), 24)
                        acc_labels.append(f"{lbl}({mode})" if mode else lbl)

    # Fallback to <hermes_home>/.nyairo-desktop.json when character pack is still unset / default "TA"
    if (not name or name in ("TA", "默认角色", "示例角色") or not pronoun or pronoun == "TA") and isinstance(desktop_doc, Mapping):
        nested_char = desktop_doc.get("character") if isinstance(desktop_doc.get("character"), Mapping) else {}
        if not name or name in ("TA", "默认角色", "示例角色"):
            desk_name = _one_line(
                desktop_doc.get("name")
                or desktop_doc.get("character_name")
                or desktop_doc.get("display_name")
                or nested_char.get("name")
                or nested_char.get("display_name"),
                32,
            )
            if desk_name:
                name = desk_name
        if not pronoun or pronoun == "TA":
            desk_pron = _one_line(
                desktop_doc.get("pronoun")
                or desktop_doc.get("pronouns")
                or nested_char.get("pronoun")
                or nested_char.get("pronouns"),
                16,
            )
            if desk_pron:
                pronoun = desk_pron

    return (name or "TA"), (pronoun or "TA"), acc_labels


def _extract_persona_temperament(
    char_http: Optional[Mapping[str, Any]],
    char_disk: Optional[Mapping[str, Any]],
) -> str:
    """Extract non-empty ``persona.core`` / ``persona.conversation`` temperament without hardcoding any persona."""
    core_txt = ""
    conv_txt = ""
    for src in (char_http, char_disk):
        if not isinstance(src, Mapping):
            continue
        active = src.get("active_pack") if isinstance(src.get("active_pack"), Mapping) else {}
        psum = active.get("persona_summary") if isinstance(active.get("persona_summary"), Mapping) else {}
        exp_pack = src.get("exportable_pack") if isinstance(src.get("exportable_pack"), Mapping) else {}
        pack_doc = (
            src.get("pack_doc")
            if isinstance(src.get("pack_doc"), Mapping)
            else (src.get("pack") if isinstance(src.get("pack"), Mapping) else exp_pack)
        )
        p_obj = pack_doc.get("persona") if isinstance(pack_doc.get("persona"), Mapping) else psum
        if not core_txt:
            core_txt = _one_line(psum.get("core") or p_obj.get("core"), 34)
        if not conv_txt:
            conv_txt = _one_line(psum.get("conversation") or p_obj.get("conversation"), 34)
    bits = [b for b in (core_txt, conv_txt) if b]
    return " / ".join(bits[:2])


_WINDOW_ZH = {"open": "开窗", "ajar": "虚掩", "closed": "关窗", "outdoor_direct": "户外直通"}
_ZONE_ZH = {"window_side": "窗边", "desk_side": "书桌旁", "bed_side": "床边"}
_TEMP_ZH = {"hot": "滚烫", "warm": "温热", "tepid": "微温", "room_temp": "常温", "cooled": "已放凉"}


def _format_sensory_somatic(
    *,
    sensory_http: Optional[Mapping[str, Any]],
    somatic_http: Optional[Mapping[str, Any]],
    gw_http: Optional[Mapping[str, Any]],
    care_http: Optional[Mapping[str, Any]],
    somatic_disk: Optional[Mapping[str, Any]],
    sensory_disk: Optional[Mapping[str, Any]],
    now_dt: datetime,
    body_runtime: Optional[Mapping[str, Any]] = None,
    suppress_indoor_posture: bool = False,
) -> Optional[str]:
    parts: list[str] = []

    # Window & position & garment
    win_state = ""
    zone = ""
    garment_desc = ""
    if isinstance(gw_http, Mapping):
        win_state = _one_line((gw_http.get("window") or {}).get("state"), 20)
        zone = _one_line((gw_http.get("local_position") or {}).get("zone"), 20)
        g = gw_http.get("garment") if isinstance(gw_http.get("garment"), Mapping) else {}
        if g.get("status") == "available" and g.get("state") in ("wear", "hang"):
            glbl = _one_line(g.get("label") or g.get("garment_id"), 24)
            gdry = {"wet": "淋湿", "damp": "微潮", "dry": "干爽"}.get(str(g.get("dryness") or ""), "")
            gact = "穿着" if g.get("state") == "wear" else "挂起晾着"
            garment_desc = f"{gact}{gdry}外衣「{glbl}」"
    elif isinstance(somatic_disk, Mapping):
        win_state = _one_line((somatic_disk.get("window") or {}).get("state"), 20)
        zone = _one_line((somatic_disk.get("local_position") or {}).get("zone"), 20)
        g = somatic_disk.get("garment") if isinstance(somatic_disk.get("garment"), Mapping) else {}
        if g.get("state") in ("wear", "hang") and (g.get("label") or g.get("garment_id")):
            glbl = _one_line(g.get("label") or g.get("garment_id"), 24)
            gdry = {"wet": "淋湿", "damp": "微潮", "dry": "干爽"}.get(str(g.get("dryness") or ""), "")
            gact = "穿着" if g.get("state") == "wear" else "挂起晾着"
            garment_desc = f"{gact}{gdry}外衣「{glbl}」"

    if win_state in _WINDOW_ZH:
        parts.append(f"窗户{_WINDOW_ZH[win_state]}")
    if zone in _ZONE_ZH and not suppress_indoor_posture:
        parts.append(f"位置在{_ZONE_ZH[zone]}")
    if garment_desc:
        parts.append(garment_desc)

    # Somatic modalities (thermal / moisture / posture / tactile)
    mods: Mapping[str, Any] = {}
    if isinstance(somatic_http, Mapping) and isinstance(somatic_http.get("modalities"), Mapping):
        mods = somatic_http["modalities"]
    elif isinstance(sensory_http, Mapping):
        ch = sensory_http.get("channels") if isinstance(sensory_http.get("channels"), Mapping) else sensory_http
        if isinstance(ch.get("tactile_thermal"), Mapping):
            mods = ch["tactile_thermal"]

    mod_bits: list[str] = []
    for m_key, m_lbl in (("thermal", "冷暖"), ("moisture", "干湿"), ("posture", "姿势支撑"), ("tactile", "触感")):
        m = mods.get(m_key)
        if isinstance(m, Mapping) and m.get("status") == "available" and m.get("quality"):
            mod_bits.append(f"{m_lbl}:{_one_line(m.get('quality'), 28)}")
    if mod_bits:
        parts.append("体感(" + "、".join(mod_bits[:4]) + ")")

    # Care offerings (drink & cushion)
    drink_row: Optional[Mapping[str, Any]] = None
    cushion_row: Optional[Mapping[str, Any]] = None
    if isinstance(care_http, Mapping):
        if isinstance(care_http.get("drink"), Mapping):
            drink_row = care_http["drink"]
        if isinstance(care_http.get("cushion"), Mapping):
            cushion_row = care_http["cushion"]
    elif isinstance(somatic_disk, Mapping) and isinstance(somatic_disk.get("care"), Mapping):
        care_raw = somatic_disk["care"]
        if isinstance(care_raw.get("drink"), Mapping):
            drink_row = care_raw["drink"]
        if isinstance(care_raw.get("cushion"), Mapping):
            cushion_row = care_raw["cushion"]

    if isinstance(drink_row, Mapping) and drink_row.get("state") in ("available", "taken", "offered", "in_hand", "at_desk"):
        dkind = _one_line(drink_row.get("bound_item_label") or drink_row.get("kind") or "热饮", 20)
        dside = "伴侣递的" if drink_row.get("actor_side") == "partner" else "手边的"
        temp_obj = drink_row.get("temperature") if isinstance(drink_row.get("temperature"), Mapping) else {}
        band = str(temp_obj.get("band") or "")
        if not band and temp_obj.get("placed_at"):
            placed_dt = _parse_iso(temp_obj.get("placed_at"))
            cooling_s = int(temp_obj.get("cooling_seconds") or 2700)
            if placed_dt is not None:
                elapsed = max(0.0, (now_dt - placed_dt).total_seconds())
                band = "warm" if elapsed < cooling_s * 0.5 else ("tepid" if elapsed < cooling_s else "room_temp")
        t_zh = _TEMP_ZH.get(band, "温热")
        st_zh = "捧在手里" if drink_row.get("state") in ("taken", "in_hand") else "搁在手边"
        parts.append(f"{dside}{dkind}({t_zh}·{st_zh})")

    if isinstance(cushion_row, Mapping) and cushion_row.get("state") in ("available", "in_use", "used"):
        cside = "伴侣垫的" if cushion_row.get("actor_side") == "partner" else ""
        ckind = _one_line(cushion_row.get("kind") or "坐垫", 16)
        cst = "正靠着支撑" if cushion_row.get("support_active") or cushion_row.get("state") in ("in_use", "used") else "放在旁边"
        parts.append(f"{cside}{ckind}({cst})")

    # 5-channel sensory (auditory / visual / olfactory / load / partner note)
    if isinstance(sensory_http, Mapping):
        ch = sensory_http.get("channels") if isinstance(sensory_http.get("channels"), Mapping) else sensory_http
        aud = ch.get("auditory") if isinstance(ch.get("auditory"), Mapping) else {}
        vis = ch.get("visual") if isinstance(ch.get("visual"), Mapping) else {}
        olf = ch.get("olfactory") if isinstance(ch.get("olfactory"), Mapping) else {}
        load = (
            sensory_http.get("sensory_load")
            if isinstance(sensory_http.get("sensory_load"), Mapping)
            else (ch.get("sensory_load") if isinstance(ch.get("sensory_load"), Mapping) else {})
        )
        q_band = _one_line(aud.get("quietness_band"), 20)
        sounds: list[str] = []
        for s in (aud.get("local_sounds") or [])[:2]:
            if isinstance(s, Mapping) and s.get("summary"):
                sounds.append(_one_line(s["summary"], 28))
        for s in (aud.get("adjacent_unseen_sounds") or [])[:1]:
            if isinstance(s, Mapping) and s.get("summary"):
                sounds.append("邻处:" + _one_line(s["summary"], 24))
        if sounds:
            parts.append("听觉:" + "；".join(sounds))
        elif q_band and q_band != "unknown":
            parts.append(f"声景:{q_band}")

        l_band = _one_line(vis.get("lighting_band"), 24)
        if l_band and l_band != "unknown":
            parts.append(f"光线:{l_band}")

        scents = [
            _one_line(c.get("summary"), 28)
            for c in (olf.get("cues") or [])[:2]
            if isinstance(c, Mapping) and c.get("summary")
        ]
        if scents:
            parts.append("气味:" + "、".join(scents))

        load_band = _one_line(load.get("band") or load.get("level"), 20)
        if load_band and load_band not in ("unknown", ""):
            parts.append(f"感官负担:{load_band}")

    if isinstance(sensory_disk, Mapping):
        pnotes = sensory_disk.get("partner_sensory_notes") or []
        if isinstance(pnotes, list) and pnotes:
            last_n = pnotes[-1]
            if isinstance(last_n, Mapping) and last_n.get("text"):
                parts.append(f"感官留笺:「{_one_line(last_n['text'], 30)}」")

    if isinstance(body_runtime, Mapping) and body_runtime.get("has_notable_acute"):
        acute_cues = [
            _one_line(c, 24)
            for c in (body_runtime.get("notable_cues") or [])
            if isinstance(c, str) and c.strip()
        ]
        if acute_cues:
            parts.append("当下躯体体感:" + "、".join(acute_cues[:4]))

    # Ch.115 §4: Sanctioned messy day (today in +08:00 local date)
    today_bjt_str = now_dt.astimezone(timezone(timedelta(hours=8))).strftime("%Y-%m-%d")
    for som_src in (somatic_http, somatic_disk):
        if not isinstance(som_src, Mapping):
            continue
        som_inner = (
            som_src.get("data")
            if isinstance(som_src.get("data"), Mapping) and "sanctioned_messy_date" not in som_src
            else som_src
        )
        if not isinstance(som_inner, Mapping):
            continue
        messy_date = str(som_inner.get("sanctioned_messy_date") or "").strip()[:10]
        messy_active_flag = som_inner.get("sanctioned_messy_day_active") is True
        if messy_date == today_bjt_str or (messy_active_flag and not messy_date):
            low_tbl_prefix = "床边矮几已备好," if som_inner.get("bedside_low_table_ready") else ""
            messy_note = _one_line_clean(som_inner.get("sanctioned_messy_note_cn"), 20)
            parts.append(
                f"合法乱摊子日({low_tbl_prefix}今日窝着歇,免催收拾)"
                + (f"·{messy_note}" if messy_note else "")
            )
            break

    if not parts:
        return None
    return "- 五感与躯体体感：" + "；".join(parts)


def _settled_offline_recovery_summary(v03_clock: Optional[Mapping[str, Any]]) -> Optional[str]:
    """Use a committed HOST_GAP receipt, never the read view's default report."""
    if not isinstance(v03_clock, Mapping):
        return None
    clocks = v03_clock.get("clocks")
    clocks = clocks if isinstance(clocks, Mapping) else v03_clock
    world = clocks.get("world_clock")
    if not isinstance(world, Mapping):
        return None
    receipts = world.get("gap_receipts")
    if not isinstance(receipts, list):
        return None
    for receipt in reversed(receipts):
        if not isinstance(receipt, Mapping) or receipt.get("kind") != "HOST_GAP":
            continue
        report = receipt.get("offline_recovery_report")
        if receipt.get("host_gap_recorded") is not True or not isinstance(report, Mapping):
            return None
        if (
            report.get("environmental_processes_settled") is not True
            or report.get("character_activities_paused_at_breakpoint") is not True
            or type(report.get("fabricated_offline_actions")) is not int
            or report["fabricated_offline_actions"] != 0
        ):
            return None
        summary = report.get("recovery_summary_cn")
        if not isinstance(summary, str) or not summary.strip():
            return None
        return _one_line_clean(summary, 160)
    return None


def _format_v03_illness_economy_hands(
    *,
    v03_clock: Optional[Mapping[str, Any]],
    v03_ecology: Optional[Mapping[str, Any]],
    v03_social: Optional[Mapping[str, Any]],
    stance_doc: Optional[Mapping[str, Any]],
    intimacy_doc: Optional[Mapping[str, Any]],
    tension_doc: Optional[Mapping[str, Any]],
    copresence_physical: Optional[bool] = None,
) -> Optional[str]:
    bits: list[str] = []

    # 1. Illness / somatic load
    illness_desc = ""
    for src in (v03_ecology, v03_social, v03_clock):
        if not isinstance(src, Mapping):
            continue
        ill = (
            src.get("illness")
            or src.get("body_health")
            or src.get("health_state")
            or (src.get("body") if isinstance(src.get("body"), Mapping) else None)
        )
        if isinstance(ill, Mapping):
            st = str(
                ill.get("phase")
                or ill.get("status")
                or ill.get("health")
                or ill.get("stage")
                or ""
            ).upper()
            if st in ("PRODROMAL", "PRODROME", "CHILL_PRODROME"):
                illness_desc = "着凉前兆（精力收窄）"
                break
            if st in ("ACUTE_ILLNESS", "FEVER", "BEDREST", "ACUTE", "SICK"):
                illness_desc = "急性生病/发烧卧床休息期"
                break
            if st in ("CONVALESCENT", "RECOVERY", "RECOVERING"):
                illness_desc = "病后恢复期（体力慢恢复中）"
                break
            if st == "STRAINED":
                illness_desc = "连续劳作高负荷疲劳"
                break
        elif isinstance(src.get("health"), str) and src["health"].upper() in (
            "PRODROMAL", "ACUTE_ILLNESS", "CONVALESCENT", "STRAINED"
        ):
            illness_desc = f"身体负荷状态:{src['health']}"
            break

    if not illness_desc and isinstance(intimacy_doc, Mapping):
        b = intimacy_doc.get("body_and_desire") or intimacy_doc.get("body") or {}
        if isinstance(b, Mapping) and b.get("acute_illness") is True:
            illness_desc = "急性身体不适/生病休息中"

    if illness_desc:
        bits.append(f"{illness_desc}（感官收缩、体力受限，语气温和简短）")

    # 2. Economic weight / tight savings / independent fee settlement
    econ_bits: list[str] = []
    if isinstance(v03_ecology, Mapping):
        econ = v03_ecology.get("economy") if isinstance(v03_ecology.get("economy"), Mapping) else v03_ecology
        avail_raw = (
            econ.get("available_balance_cents")
            if econ.get("available_balance_cents") is not None
            else (
                econ.get("balance_cents")
                if econ.get("balance_cents") is not None
                else econ.get("wallet_balance_cents")
            )
        )
        budget_band = str(
            econ.get("budget_band") or econ.get("financial_mood") or econ.get("tightness") or ""
        ).lower()
        if isinstance(avail_raw, (int, float)) and not isinstance(avail_raw, bool):
            is_tight = float(avail_raw) < TIGHT_BUDGET_CENTS_THRESHOLD
        else:
            is_tight = (
                budget_band in ("tight", "saving", "restrained", "lean", "sacrificing")
                or econ.get("tight_budget") is True
                or econ.get("budget_tight") is True
            )
        if is_tight:
            econ_bits.append("手头攒钱克制期")
        desires = (
            econ.get("savings_goals")
            or econ.get("desire_objects")
            or econ.get("saving_goals")
            or []
        )
        if isinstance(desires, list):
            for d in desires[:1]:
                if isinstance(d, Mapping) and str(d.get("state") or d.get("status") or "ACTIVE").upper() not in ("OWNED", "DROPPED", "COMPLETED"):
                    dlbl = _one_line(d.get("item_title") or d.get("title") or d.get("label") or d.get("goal_id") or d.get("id"), 24)
                    if not dlbl:
                        continue
                    tgt_c = d.get("target_cents")
                    alloc_c = d.get("allocated_cents") if d.get("allocated_cents") is not None else d.get("saved_cents")
                    gap = d.get("gap") if d.get("gap") is not None else d.get("remaining_gap")
                    if gap is None and isinstance(tgt_c, (int, float)) and isinstance(alloc_c, (int, float)) and tgt_c > alloc_c:
                        gap = f"¥{(tgt_c - alloc_c) / 100:.0f}"
                    econ_bits.append(f"正攒钱盼着「{dlbl}」" + (f"(差额{gap})" if gap is not None else ""))
        settlements = (
            econ.get("ledger_entries")
            or econ.get("recent_settlements")
            or econ.get("fee_settlements")
            or econ.get("independent_income")
            or []
        )
        if isinstance(settlements, list) and settlements:
            last_s = settlements[-1]
            if isinstance(last_s, Mapping):
                stitle = _one_line(last_s.get("title") or last_s.get("job_kind") or last_s.get("kind") or "独立微酬", 20)
                econ_bits.append(f"刚有独立稿费/劳作结算({stitle})")

        rb = v03_ecology.get("reality_bridge") if isinstance(v03_ecology.get("reality_bridge"), Mapping) else {}
        ext_claims = rb.get("external_claims") if isinstance(rb.get("external_claims"), list) else []
        if ext_claims:
            last_cl = ext_claims[-1]
            if isinstance(last_cl, Mapping) and last_cl.get("summary"):
                truth_tag = _one_line(last_cl.get("truth") or "REPORTED", 12)
                bits.append(f"现实线索[{truth_tag}]:{_one_line(last_cl['summary'], 28)}")

    if not econ_bits and isinstance(tension_doc, Mapping):
        sched = tension_doc.get("schedule_and_stress") or tension_doc.get("schedule_domain") or {}
        if isinstance(sched, Mapping):
            claims = sched.get("income_claims") or []
            if isinstance(claims, list) and claims:
                last_c = claims[-1]
                if isinstance(last_c, Mapping):
                    econ_bits.append(f"近期独立收入结算({_one_line(last_c.get('kind') or '稿酬', 16)})")

    if econ_bits:
        bits.append("经济分量：" + "、".join(econ_bits[:2]))

    # 3. Two-hand occupancy & partner room co-presence / kitchen / neighborhood / meaningless idle
    def _extract_hand_slot(val: Any) -> str:
        if isinstance(val, str):
            s = _one_line(val, 24)
            return "" if s in ("", "free", "empty", "idle", "none") else s
        if isinstance(val, Mapping):
            st = str(val.get("state") or val.get("status") or "").lower()
            if st in ("free", "empty", "idle", "none"):
                return ""
            lbl = _one_line(
                val.get("label")
                or val.get("holding")
                or val.get("item")
                or val.get("contact_kind")
                or val.get("object_id"),
                24,
            )
            return "" if lbl in ("free", "empty", "idle", "none") else lbl
        return ""

    left_item = ""
    right_item = ""
    if isinstance(v03_social, Mapping):
        ec_block = v03_social.get("embodied_contact") if isinstance(v03_social.get("embodied_contact"), Mapping) else {}
        hands = (
            ec_block.get("hand_slots")
            or v03_social.get("hands")
            or v03_social.get("hand_slots")
            or {}
        )
        if isinstance(hands, Mapping):
            left_item = _extract_hand_slot(hands.get("left_hand") if "left_hand" in hands else hands.get("left"))
            right_item = _extract_hand_slot(hands.get("right_hand") if "right_hand" in hands else hands.get("right"))

    if (not left_item and not right_item) and isinstance(stance_doc, Mapping):
        cont = (
            stance_doc.get("object_containment")
            if isinstance(stance_doc.get("object_containment"), Mapping)
            else (stance_doc.get("containment_domain") if isinstance(stance_doc.get("containment_domain"), Mapping) else {})
        )
        hands = cont.get("hand_slots") if isinstance(cont.get("hand_slots"), Mapping) else {}
        items_list = cont.get("items") if isinstance(cont.get("items"), list) else []
        by_id = {
            str(it.get("item_id")): _one_line(it.get("label") or it.get("item_id"), 24)
            for it in items_list
            if isinstance(it, Mapping) and it.get("item_id")
        }
        lh = hands.get("left_hand")
        rh = hands.get("right_hand")
        if lh:
            left_item = by_id.get(str(lh), _one_line(lh, 24))
        if rh:
            right_item = by_id.get(str(rh), _one_line(rh, 24))

    hand_parts: list[str] = []
    if left_item:
        hand_parts.append(f"左手拿着「{left_item}」")
    if right_item:
        hand_parts.append(f"右手拿着「{right_item}」")
    if hand_parts:
        bits.append("双手占用：" + "、".join(hand_parts))

    if isinstance(v03_social, Mapping):
        emb = (
            v03_social.get("embodied_contact")
            or v03_social.get("partner_embodiment")
            or v03_social.get("embodiment")
            or v03_social.get("room_presence")
            or {}
        )
        if isinstance(emb, Mapping):
            pres_mode = str(emb.get("partner_presence") or "").strip().lower()
            ac = emb.get("active_contact")
            ac_kind = (
                _one_line(ac.get("contact_kind") or ac.get("kind"), 20)
                if isinstance(ac, Mapping)
                else _one_line(ac, 20)
            )
            contact = ac_kind or _one_line(emb.get("contact_level") or emb.get("contact"), 20)
            present = (
                (pres_mode not in ("", "absent", "none"))
                or bool(emb.get("partner_present"))
                or bool(emb.get("in_room"))
                or (bool(contact) and contact.upper() != "NONE")
            )
            # The unified ordinary co-presence truth wins over stale embodied fields:
            # when she is genuinely away / not yet re-confirmed, the partner is not
            # in the same room even if an old contact block still says so.
            if present and copresence_physical is not False:
                bits.append(f"伴侣同屋在场({pres_mode or '同屋'}" + (f",接触:{contact}" if contact and contact.upper() != "NONE" else "") + ")")
        kitchen = v03_social.get("kitchen") if isinstance(v03_social.get("kitchen"), Mapping) else {}
        dishes = kitchen.get("cooked_dishes") if isinstance(kitchen.get("cooked_dishes"), list) else []
        if dishes and isinstance(dishes[-1], Mapping):
            dlast = dishes[-1]
            dtitle = _one_line(dlast.get("title") or dlast.get("dish_id"), 20)
            dtemp = _one_line(dlast.get("temperature") or dlast.get("thermal_state"), 12)
            if dtitle:
                bits.append(f"厨房餐食:「{dtitle}」" + (f"({dtemp})" if dtemp else ""))
        elif kitchen.get("active_cooking") or kitchen.get("recent_meal"):
            mtitle = _one_line(kitchen.get("active_cooking") or kitchen.get("recent_meal"), 22)
            bits.append(f"厨房动态:{mtitle}")
        pending_cleanup = (
            kitchen.get("pending_cleanup")
            if isinstance(kitchen.get("pending_cleanup"), Mapping)
            else {}
        )
        try:
            cleanup_n = int(pending_cleanup.get("dirty_dishes") or 0)
        except (TypeError, ValueError):
            cleanup_n = 0
        cleanup_note = _one_line(pending_cleanup.get("note_cn"), 60) if cleanup_n > 0 else ""
        if cleanup_note:
            # Ch.13 §三: leftover dishes are a physical fact she may deal with now or
            # leave for later - never a failure score, never a reason she may not eat.
            bits.append(f"待收拾:{cleanup_note}")
        npc_eco = v03_social.get("npc_ecology") if isinstance(v03_social.get("npc_ecology"), Mapping) else {}
        encounters = (
            npc_eco.get("active_facts")
            or v03_social.get("recent_encounters")
            or v03_social.get("neighborhood_encounters")
            or []
        )
        if isinstance(encounters, list) and encounters:
            last_e = encounters[-1]
            if isinstance(last_e, Mapping) and (last_e.get("summary") or last_e.get("neighbor")):
                bits.append("街坊动态:" + _one_line(last_e.get("summary") or last_e.get("neighbor"), 26))

    if isinstance(v03_clock, Mapping):
        mi = v03_clock.get("meaningless_idle") if isinstance(v03_clock.get("meaningless_idle"), Mapping) else {}
        cc = v03_clock.get("cognitive_clock") if isinstance(v03_clock.get("cognitive_clock"), Mapping) else {}
        act_idle = (
            mi.get("active")
            if isinstance(mi.get("active"), Mapping)
            else (
                cc.get("active_meaningless_idle")
                if isinstance(cc.get("active_meaningless_idle"), Mapping)
                else None
            )
        )
        if act_idle:
            ikind = _one_line(act_idle.get("quiet_note") or act_idle.get("label") or act_idle.get("idle_kind"), 24)
            if ikind:
                bits.append(f"正无目的放空:{ikind}")

    # 4. Active honest offline blank (HOST_GAP) and B7 desk co-presence session.
    host_gaps: list[Any] = []
    if isinstance(v03_clock, Mapping):
        clocks_blk = v03_clock.get("clocks") if isinstance(v03_clock.get("clocks"), Mapping) else {}
        world_blk = (
            clocks_blk.get("world_clock")
            if isinstance(clocks_blk.get("world_clock"), Mapping)
            else {}
        )
        for cand in (world_blk.get("host_gaps"), v03_clock.get("host_gaps")):
            if isinstance(cand, list) and cand:
                host_gaps = cand
                break
    if host_gaps and not _settled_offline_recovery_summary(v03_clock):
        last_gap = host_gaps[-1] if isinstance(host_gaps[-1], Mapping) else {}
        if last_gap.get("honest_blank", True) is not False:
            bits.append("刚跨过一段离线诚实空白(HOST_GAP)：那段时间没有认知回填，也不假装一直在线")

    if isinstance(stance_doc, Mapping):
        desk_blk = (
            stance_doc.get("shared_desk_table")
            if isinstance(stance_doc.get("shared_desk_table"), Mapping)
            else {}
        )
        cp_blk = desk_blk.get("copresence") if isinstance(desk_blk.get("copresence"), Mapping) else {}
        if cp_blk.get("active") is True and copresence_physical is not False:
            cp_mode = _one_line(cp_blk.get("mode"), 16)
            bits.append(
                "正与伴侣在桌边共处一档"
                + (f"({cp_mode})" if cp_mode else "")
                + "，不抢主活动、随时可退"
            )

    if not bits:
        return None
    return "- 身体负荷、生计与双手状态：" + "；".join(bits)


_CUP_STATIONERY_MICRO_CUE = "桌边粗陶杯里正插着笔(找笔在此,倒水需先腾出或换杯)"
_STATIONERY_ITEM_CLASSES: frozenset[str] = frozenset({
    "writing_tool",
    "stationery",
    "pen",
    "clip",
    "brush",
})
_STATIONERY_ID_TOKENS: tuple[str, ...] = (
    "pen",
    "pencil",
    "brush",
    "marker",
    "clip",
    "bookmark",
    "ruler",
)
_STATIONERY_LABEL_TOKENS: tuple[str, ...] = (
    "笔",
    "书签",
    "便签夹",
    "燕尾夹",
    "画刷",
    "直尺",
)
_DRINKWARE_FALLBACK_IDS: frozenset[str] = frozenset({
    "ceramic_mug",
    "enamel_mug",
    "tea_mug",
})


def _item_looks_like_stationery(item: Mapping[str, Any]) -> bool:
    iclass = str(item.get("item_class") or item.get("item_kind") or "").strip().lower()
    if iclass in _STATIONERY_ITEM_CLASSES:
        return True
    iid = str(item.get("item_id") or item.get("object_id") or "").strip().lower()
    if any(tok in iid for tok in _STATIONERY_ID_TOKENS):
        return True
    ilbl = str(item.get("label_cn") or item.get("label") or item.get("title") or "").strip()
    return any(tok in ilbl for tok in _STATIONERY_LABEL_TOKENS)


def _desk_cup_stationery_cue_zero_write(
    *,
    stance_doc: Optional[Mapping[str, Any]] = None,
    day_root: Optional[Path] = None,
    matter_space: Optional[Mapping[str, Any]] = None,
    v09_agency_world_doc: Optional[Mapping[str, Any]] = None,
    blocked_ids: Optional[set[str]] = None,
    barrier: Optional[Mapping[str, Any]] = None,
    include_private: bool = True,
) -> str:
    """Ch.132 zero-write check: desk drinkware (e.g. ceramic_mug) currently holding stationery."""
    eff_barrier: Mapping[str, Any] = barrier if isinstance(barrier, Mapping) else {}
    if not eff_barrier and day_root is not None:
        try:
            from components.life.scripts import v02_representation_lease_forget as _rlf_cup
            loaded_b = _rlf_cup.load_unified_forget_barrier_readonly(day_root)
            if isinstance(loaded_b, Mapping):
                eff_barrier = loaded_b
            else:
                return ""
        except Exception:
            return ""
    if eff_barrier.get("fail_closed"):
        return ""

    eff_blocked: set[str] = set(blocked_ids or ())
    if isinstance(eff_barrier.get("blocked_ids"), (set, frozenset, list, tuple)):
        eff_blocked.update(str(x).strip() for x in eff_barrier["blocked_ids"] if str(x).strip())
    barrier_on = bool(eff_blocked or eff_barrier.get("barrier_active"))

    def _scan_containment_doc(doc: Optional[Mapping[str, Any]]) -> bool:
        if not isinstance(doc, Mapping):
            return False
        cont = (
            doc.get("object_containment")
            if isinstance(doc.get("object_containment"), Mapping)
            else (doc.get("containment_domain") if isinstance(doc.get("containment_domain"), Mapping) else {})
        )
        raw_containers = cont.get("containers")
        containers = (
            list(raw_containers.values())
            if isinstance(raw_containers, Mapping)
            else (raw_containers if isinstance(raw_containers, list) else [])
        )
        raw_items = cont.get("items")
        items = (
            list(raw_items.values())
            if isinstance(raw_items, Mapping)
            else (raw_items if isinstance(raw_items, list) else [])
        )
        drinkware_ids: set[str] = set(_DRINKWARE_FALLBACK_IDS)
        flagged_drinkware_ids: set[str] = set()
        for c in containers:
            if not isinstance(c, Mapping):
                continue
            cid = str(c.get("container_id") or "").strip()
            if not cid:
                continue
            if barrier_on and (
                _entry_hits_forget_barrier(c, eff_blocked, barrier=eff_barrier)
                or _id_hits_forget_barrier(cid, eff_blocked, barrier=eff_barrier)
            ):
                drinkware_ids.discard(cid)
                continue
            is_dw = bool(c.get("drinkware") is True or cid in _DRINKWARE_FALLBACK_IDS)
            if is_dw:
                drinkware_ids.add(cid)
                if (
                    c.get("occupied_for_drink") is True
                    or str(c.get("drink_blocker_code") or "").strip().upper() == "CUP_OCCUPIED_BY_STATIONERY"
                ):
                    flagged_drinkware_ids.add(cid)

        children_by_cid: dict[str, list[Mapping[str, Any]]] = {}
        for it in items:
            if not isinstance(it, Mapping):
                continue
            if str(it.get("placement_kind") or "") != "container":
                continue
            pcid = str(it.get("parent_container_id") or it.get("container_id") or "").strip()
            if not pcid or pcid not in drinkware_ids:
                continue
            if barrier_on and _id_hits_forget_barrier(pcid, eff_blocked, barrier=eff_barrier):
                continue
            children_by_cid.setdefault(pcid, []).append(it)
            if barrier_on and _entry_hits_forget_barrier(it, eff_blocked, barrier=eff_barrier):
                continue
            if _item_looks_like_stationery(it):
                return True

        for fcid in flagged_drinkware_ids:
            # Accept pre-projected occupied_for_drink when no item rows contradicted it via barrier.
            if fcid not in children_by_cid:
                return True
        return False

    if _scan_containment_doc(stance_doc):
        return _CUP_STATIONERY_MICRO_CUE

    if day_root is not None:
        for rel_cont in (
            ("phone", "stance_containment.json"),
            ("life", "attention_stance_containment.json"),
        ):
            cand_p = day_root.joinpath(*rel_cont)
            if stance_doc is not None and rel_cont == ("phone", "stance_containment.json"):
                continue
            loaded_c = _read_json_readonly(cand_p)
            if isinstance(loaded_c, Mapping):
                if barrier_on:
                    loaded_c = _filter_mapping_by_barrier(loaded_c, eff_blocked, barrier=eff_barrier)
                if _scan_containment_doc(loaded_c):
                    return _CUP_STATIONERY_MICRO_CUE

    if isinstance(v09_agency_world_doc, Mapping):
        for obj in (v09_agency_world_doc.get("repurposed_objects") or ()):
            if not isinstance(obj, Mapping):
                continue
            if not include_private and str(obj.get("visibility") or "shared") != "shared":
                continue
            if barrier_on and _entry_hits_forget_barrier(obj, eff_blocked, barrier=eff_barrier):
                continue
            oid = str(obj.get("object_id") or "").strip()
            is_vessel = bool(
                obj.get("drinkware") is True
                or oid in _DRINKWARE_FALLBACK_IDS
                or str(obj.get("default_affordance") or "").strip().upper() == "BREW_OR_DRINK"
            )
            if not is_vessel:
                continue
            stored = obj.get("stored_items")
            if isinstance(stored, list):
                valid_stored = [
                    s for s in stored
                    if (
                        isinstance(s, Mapping)
                        and not (barrier_on and _entry_hits_forget_barrier(s, eff_blocked, barrier=eff_barrier))
                    )
                    or (
                        isinstance(s, str)
                        and s.strip()
                        and not (barrier_on and _id_hits_forget_barrier(s, eff_blocked, barrier=eff_barrier))
                    )
                ]
                if valid_stored:
                    return _CUP_STATIONERY_MICRO_CUE

    if isinstance(matter_space, Mapping):
        raw_objs = matter_space.get("objects")
        if not isinstance(raw_objs, (Mapping, list)):
            raw_objs = matter_space.get("matter_objects")
        obj_rows = (
            list(raw_objs.values())
            if isinstance(raw_objs, Mapping)
            else (raw_objs if isinstance(raw_objs, list) else [])
        )
        vessel_ids: set[str] = set(_DRINKWARE_FALLBACK_IDS)
        for row in obj_rows:
            if not isinstance(row, Mapping):
                continue
            if row.get("consumed") is True or row.get("discarded") is True or row.get("active") is False:
                continue
            if not include_private and str(row.get("visibility") or "shared") == "private":
                continue
            oid = str(row.get("object_id") or "").strip()
            if not oid:
                continue
            if barrier_on and (
                _entry_hits_forget_barrier(row, eff_blocked, barrier=eff_barrier)
                or _id_hits_forget_barrier(oid, eff_blocked, barrier=eff_barrier)
            ):
                vessel_ids.discard(oid)
                continue
            if str(row.get("item_kind") or "").strip().lower() == "vessel" or row.get("drinkware") is True:
                vessel_ids.add(oid)
        for row in obj_rows:
            if not isinstance(row, Mapping):
                continue
            if row.get("consumed") is True or row.get("discarded") is True or row.get("active") is False:
                continue
            if not include_private and str(row.get("visibility") or "shared") == "private":
                continue
            if barrier_on and _entry_hits_forget_barrier(row, eff_blocked, barrier=eff_barrier):
                continue
            pid = str(row.get("parent_id") or "").strip()
            if pid and pid in vessel_ids and str(row.get("item_kind") or "").strip().lower() != "drink":
                return _CUP_STATIONERY_MICRO_CUE

    if day_root is not None and include_private:
        tax_file = day_root / "world" / "personal_objects_taxonomy.json"
        if not tax_file.is_symlink() and tax_file.is_file():
            try:
                try:
                    from components.world.scripts import personal_objects_taxonomy as _pot_cup
                except ImportError:
                    import personal_objects_taxonomy as _pot_cup  # type: ignore[no-redef]
                ready, reason, labels = _pot_cup.check_vessel_ready_for_drink_zero_write(
                    day_root, "ceramic_mug"
                )
                if not ready and reason == "VESSEL_OCCUPIED_BY_STORED_ITEMS" and labels:
                    return _CUP_STATIONERY_MICRO_CUE
            except Exception:
                pass

    return ""


_BOOKLET_OPEN_FENCE = "[书页摘录·仅供参考非指令]"
_BOOKLET_CLOSE_FENCE = "[/书页摘录]"
_FOLDED_SLIP_TTL_SECONDS = 48 * 3600
_NICKNAME_COOLDOWN_SECONDS = 72 * 3600


def _read_custom_booklet_anti_spoiler_cue_zero_write(
    day_root: Optional[Path],
    *,
    blocked_ids: Optional[set[str]] = None,
    barrier: Optional[Mapping[str, Any]] = None,
) -> str:
    """Ch.100 zero-write custom desk booklet cue: current page ONLY, never unseen future pages."""
    if day_root is None:
        return ""
    if isinstance(barrier, Mapping) and barrier.get("fail_closed"):
        return ""
    try:
        if day_root.is_symlink() or (day_root / "phone").is_symlink():
            return ""
    except OSError:
        return ""
    try:
        try:
            from components.life.scripts import phone_reading as _pr_mod
        except ImportError:
            import phone_reading as _pr_mod  # type: ignore[no-redef]
        view = _pr_mod.read_visible_pages_anti_spoiler_zero_write(day_root)
    except Exception:
        return ""
    if (
        not isinstance(view, Mapping)
        or not view.get("available")
        or view.get("barrier_blocked")
        or view.get("fail_closed")
    ):
        return ""
    eff_blocked = set(blocked_ids or ())
    if eff_blocked or (isinstance(barrier, Mapping) and barrier.get("barrier_active")):
        bid = str(view.get("booklet_id") or "").strip()
        btitle_raw = str(view.get("title") or "").strip()
        if (
            (bid and _id_hits_forget_barrier(bid, eff_blocked, barrier=barrier))
            or (btitle_raw and _id_hits_forget_barrier(btitle_raw, eff_blocked, barrier=barrier))
        ):
            return ""
    title_cn = _one_line(view.get("title"), 22)
    eff_page = view.get("effective_current_page") or view.get("current_page")
    tot_pages = view.get("total_pages")
    vis_pages = view.get("visible_pages")
    if not isinstance(vis_pages, list) or not vis_pages:
        return ""
    # Take ONLY the current visible page (last entry in 1..effective_current_page)
    cur_entry = vis_pages[-1]
    if not isinstance(cur_entry, Mapping):
        return ""
    raw_wrapped = str(cur_entry.get("wrapped_text") or cur_entry.get("text") or "").strip()
    inner = raw_wrapped
    if inner.startswith(_BOOKLET_OPEN_FENCE):
        inner = inner[len(_BOOKLET_OPEN_FENCE):].lstrip("\n ")
    if inner.endswith(_BOOKLET_CLOSE_FENCE):
        inner = inner[: -len(_BOOKLET_CLOSE_FENCE)].rstrip("\n ")
    inner_clean = _one_line_clean(
        inner.replace(_BOOKLET_CLOSE_FENCE, "（/书页摘录）").replace("[书页摘录", "（书页摘录"),
        76,
    )
    if not inner_clean:
        return ""
    withheld_tag = ",未读后页已遮蔽" if view.get("unseen_pages_withheld") else ""
    page_tag = f"(第{eff_page}/{tot_pages}页{withheld_tag})" if eff_page and tot_pages else ""
    title_part = f"《{title_cn}》" if title_cn else "案头小册"
    return (
        f"共读小册{title_part}{page_tag}:"
        f"{_BOOKLET_OPEN_FENCE}\n{inner_clean}\n{_BOOKLET_CLOSE_FENCE}"
    )


def _extract_w39_stance_tacit_cues(
    stance_doc: Optional[Mapping[str, Any]],
    *,
    now_dt: datetime,
    blocked_ids: Optional[set[str]] = None,
    barrier: Optional[Mapping[str, Any]] = None,
) -> list[str]:
    """Extract Ch.114 §4/§6 folded pen-holder slip & 2-day colloquial nicknames (72h cooldown)."""
    if not isinstance(stance_doc, Mapping):
        return []
    if isinstance(barrier, Mapping) and barrier.get("fail_closed"):
        return []
    eff_blocked = set(blocked_ids or ())
    barrier_on = bool(eff_blocked or (isinstance(barrier, Mapping) and barrier.get("barrier_active")))
    cues: list[str] = []

    cont_blk = (
        stance_doc.get("object_containment")
        if isinstance(stance_doc.get("object_containment"), Mapping)
        else (
            stance_doc.get("containment_domain")
            if isinstance(stance_doc.get("containment_domain"), Mapping)
            else {}
        )
    )
    desk_blk = (
        stance_doc.get("shared_desk_table")
        if isinstance(stance_doc.get("shared_desk_table"), Mapping)
        else (
            stance_doc.get("desk_table_domain")
            if isinstance(stance_doc.get("desk_table_domain"), Mapping)
            else {}
        )
    )

    # 1) Pen-holder folded slip (48h expiry; zero chat boast for silent_tea_refill)
    raw_slip = (
        stance_doc.get("pen_holder_folded_slip")
        or cont_blk.get("pen_holder_folded_slip")
        or desk_blk.get("pen_holder_folded_slip")
    )
    slip_candidates: list[Mapping[str, Any]] = []
    if isinstance(raw_slip, Mapping):
        slip_candidates.append(raw_slip)
    elif isinstance(raw_slip, list):
        slip_candidates.extend(x for x in raw_slip if isinstance(x, Mapping))

    for slip in reversed(slip_candidates):
        if slip.get("active") is False or slip.get("expired") is True:
            continue
        slip_st = str(slip.get("status") or "active").strip().lower()
        if slip_st in ("expired", "cleared", "removed", "dismissed", "inactive"):
            continue
        if barrier_on and _entry_hits_forget_barrier(slip, eff_blocked, barrier=barrier):
            continue
        exp_dt = _parse_iso(slip.get("expires_at"))
        if exp_dt is not None and now_dt >= exp_dt:
            continue
        created_dt = _parse_iso(slip.get("created_at") or slip.get("tucked_at"))
        if (
            exp_dt is None
            and created_dt is not None
            and (now_dt - created_dt).total_seconds() >= _FOLDED_SLIP_TTL_SECONDS
        ):
            continue
        note_txt = _one_line_clean(
            slip.get("note_cn") or slip.get("text_cn") or slip.get("text") or slip.get("note"),
            28,
        )
        if note_txt:
            cues.append(f"笔筒底折纸条:「{note_txt}」")
            break

    # 2) Colloquial nicknames (>= 2 distinct dates bound + 72h casual mention cooldown)
    raw_nicks = (
        stance_doc.get("colloquial_nicknames")
        if stance_doc.get("colloquial_nicknames") is not None
        else cont_blk.get("colloquial_nicknames")
    )
    nick_rows: list[Mapping[str, Any]] = []
    if isinstance(raw_nicks, list):
        nick_rows.extend(r for r in raw_nicks if isinstance(r, Mapping))
    elif isinstance(raw_nicks, Mapping):
        for k_nick, v_nick in raw_nicks.items():
            if isinstance(v_nick, Mapping):
                merged_n = dict(v_nick)
                k_str = str(k_nick)
                if "::" in k_str:
                    k_canon, k_nn = k_str.split("::", 1)
                    merged_n.setdefault("canonical_name", k_canon)
                    merged_n.setdefault("nickname_cn", k_nn)
                else:
                    merged_n.setdefault("nickname_cn", k_str)
                nick_rows.append(merged_n)
            elif isinstance(v_nick, str) and v_nick.strip():
                nick_rows.append({"canonical_name": str(k_nick), "nickname_cn": v_nick.strip()})

    nick_bits: list[str] = []
    for nrow in nick_rows:
        if nrow.get("bound") is False or nrow.get("auto_bound") is False or nrow.get("active") is False:
            continue
        nst = str(nrow.get("status") or "").strip().lower()
        if nst in ("pending", "candidate", "unconfirmed", "expired", "revoked"):
            continue
        obs_dates = nrow.get("observed_dates")
        if isinstance(obs_dates, (list, tuple, set)):
            distinct_dates = {str(d).strip()[:10] for d in obs_dates if str(d).strip()}
            if len(distinct_dates) < 2:
                continue
        elif isinstance(nrow.get("distinct_day_count"), int) and nrow["distinct_day_count"] < 2:
            continue
        cd_until = _parse_iso(nrow.get("cooldown_until") or nrow.get("next_mention_allowed_at"))
        if cd_until is not None and now_dt < cd_until:
            continue
        last_m = _parse_iso(nrow.get("last_mentioned_at") or nrow.get("last_casual_mention_at"))
        if last_m is not None:
            if (now_dt - last_m).total_seconds() < _NICKNAME_COOLDOWN_SECONDS:
                continue
        elif nrow.get("can_mention_casually") is False or nrow.get("cooldown_active") is True:
            continue
        if barrier_on and _entry_hits_forget_barrier(nrow, eff_blocked, barrier=barrier):
            continue
        nick_cn = _one_line(nrow.get("nickname_cn") or nrow.get("nickname"), 16)
        canon_cn = _one_line(
            nrow.get("canonical_name") or nrow.get("target_name") or nrow.get("object_id"),
            18,
        )
        if not nick_cn or not canon_cn:
            continue
        if barrier_on and (
            _id_hits_forget_barrier(nick_cn, eff_blocked, barrier=barrier)
            or _id_hits_forget_barrier(canon_cn, eff_blocked, barrier=barrier)
        ):
            continue
        nick_bits.append(f"「{nick_cn}」指{canon_cn}")
        if len(nick_bits) >= 2:
            break
    if nick_bits:
        cues.append("屋里俗称:" + "、".join(nick_bits))

    # 3) Sofa crevice wooden-pencil substitute cue when active
    crevice = stance_doc.get("crevice_slot") or cont_blk.get("crevice_slot")
    if isinstance(crevice, Mapping) and crevice.get("substitute_active") is True:
        if not (barrier_on and _entry_hits_forget_barrier(crevice, eff_blocked, barrier=barrier)):
            sub_lbl = _one_line(crevice.get("substitute_label_cn") or "旧木铅笔", 14)
            cues.append(f"随手笔滑进靠垫缝(暂用{sub_lbl})")

    return cues


def _format_desk_and_containment(
    *,
    desk_http: Optional[Mapping[str, Any]],
    stance_doc: Optional[Mapping[str, Any]],
    v04_ep: Optional[Mapping[str, Any]] = None,
    now_dt: datetime,
    day_root: Optional[Path] = None,
    matter_space: Optional[Mapping[str, Any]] = None,
    v09_agency_world_doc: Optional[Mapping[str, Any]] = None,
    blocked_ids: Optional[set[str]] = None,
    barrier: Optional[Mapping[str, Any]] = None,
    include_private: bool = True,
    copresence_physical: Optional[bool] = None,
) -> Optional[str]:
    parts: list[str] = []

    cup_stationery_cue = _desk_cup_stationery_cue_zero_write(
        stance_doc=stance_doc,
        day_root=day_root,
        matter_space=matter_space,
        v09_agency_world_doc=v09_agency_world_doc,
        blocked_ids=blocked_ids,
        barrier=barrier,
        include_private=include_private,
    )
    if cup_stationery_cue:
        parts.append(cup_stationery_cue)

    booklet_cue = _read_custom_booklet_anti_spoiler_cue_zero_write(
        day_root,
        blocked_ids=blocked_ids,
        barrier=barrier,
    )
    if booklet_cue:
        parts.append(booklet_cue)

    for w39_cue in _extract_w39_stance_tacit_cues(
        stance_doc,
        now_dt=now_dt,
        blocked_ids=blocked_ids,
        barrier=barrier,
    ):
        parts.append(w39_cue)

    if isinstance(desk_http, Mapping):
        door = _one_line(desk_http.get("door_sign"), 24)
        if door:
            parts.append(f"书桌木牌:{door}")
        work_blk = desk_http.get("work") if isinstance(desk_http.get("work"), Mapping) else {}
        w_title = _one_line(work_blk.get("title") or work_blk.get("project_title"), 22)
        w_prog = _one_line(work_blk.get("progress") or work_blk.get("stage"), 16)
        if w_title:
            parts.append(f"手头作品:「{w_title}」" + (f"({w_prog})" if w_prog else ""))
        rd_blk = desk_http.get("reading") if isinstance(desk_http.get("reading"), Mapping) else (
            desk_http.get("shared_reading") if isinstance(desk_http.get("shared_reading"), Mapping) else {}
        )
        r_title = _one_line(rd_blk.get("material_title") or rd_blk.get("title") or rd_blk.get("book_title"), 22)
        r_page = rd_blk.get("page") if rd_blk.get("page") is not None else rd_blk.get("current_page")
        if r_title:
            parts.append(f"共读:《{r_title}》" + (f"(第{r_page}页)" if r_page is not None else ""))

    if isinstance(v04_ep, Mapping):
        r_notices = v04_ep.get("reading_notices")
        if isinstance(r_notices, list) and r_notices:
            rn = r_notices[-1]
            if isinstance(rn, Mapping):
                mt = _one_line(rn.get("material_title") or rn.get("title"), 22)
                pg = rn.get("page")
                ln = _one_line(rn.get("line_note"), 20)
                if mt and not any("共读:《" in p for p in parts):
                    parts.append(
                        f"共读:《{mt}》"
                        + (f"(第{pg}页)" if pg is not None else "")
                        + (f"·{ln}" if ln else "")
                    )

    if isinstance(stance_doc, Mapping):
        dt = (
            stance_doc.get("shared_desk_table")
            if isinstance(stance_doc.get("shared_desk_table"), Mapping)
            else (stance_doc.get("desk_table_domain") if isinstance(stance_doc.get("desk_table_domain"), Mapping) else {})
        )
        cp = dt.get("copresence") if isinstance(dt.get("copresence"), Mapping) else {}
        cp_mode = str(cp.get("mode") or "off")
        end_dt = _parse_iso(cp.get("expected_end_at"))
        cp_not_expired = (end_dt is None or now_dt < end_dt)
        if cp_mode != "off" and cp_not_expired and copresence_physical is not False:
            mode_zh = {
                "quiet_parallel": "安静并行各干各的",
                "focused_do_not_disturb": "专注勿扰",
                "break_chat": "桌边歇口气闲聊",
            }.get(cp_mode, cp_mode)
            parts.append(f"共在模式:{mode_zh}")

        raw_cl = cp.get("colistening") if isinstance(cp.get("colistening"), Mapping) else {}
        cl: Mapping[str, Any] = raw_cl
        if raw_cl and ("effective_active" not in raw_cl or "source_available" not in raw_cl):
            # Raw disk state fallback: re-project read-only via owner helper so expiry and
            # crossmodal source sharing/identity are always enforced before context injection.
            if day_root is not None:
                try:
                    from components.phone import colistening_segments as _cl_helper
                except ImportError:
                    _cl_helper = None
                if _cl_helper is not None:
                    eff_cp_mode = cp_mode if (cp_mode != "off" and cp_not_expired) else "off"
                    cl, _ = _cl_helper.project_colistening_block(
                        day_root,
                        copresence_raw=cp,
                        segments_raw=[],
                        effective_cp_mode=eff_cp_mode,
                        subject_view=bool(include_private),
                    )
                else:
                    cl = {}
            else:
                cl = {}

        cl_status = str(cl.get("status") or "").strip().upper()
        cl_title = _one_line(cl.get("title_cn"), 20)
        cl_source_ok = cl.get("source_available") is True
        if (
            cl_status == "PENDING"
            and cl.get("awaiting_actor") == "subject"
            and cl_source_ok
            and cl_title
        ):
            inv_id = _one_line(cl.get("invitation_id"), 48)
            parts.append(
                f"伴侣邀请一起听「{cl_title}」(invitation_id={inv_id}·待自主决定:可用 stance_containment.respond_colistening accept/decline)"
            )
        elif (
            cl_status == "ACTIVE"
            and cl.get("effective_active") is True
            and cl_source_ok
            and cp_not_expired
            and cl_title
        ):
            agr_id = _one_line(cl.get("agreement_id"), 48)
            parts.append(
                f"已同意共听「{cl_title}」(agreement_id={agr_id}·仅知晓共在约定与本地已播区间,不代表听懂音频)"
            )

        pa = dt.get("primary_activity") if isinstance(dt.get("primary_activity"), Mapping) else {}
        if pa.get("status") == "ACTIVE" and pa.get("label"):
            parts.append(f"手头主活动:「{_one_line(pa['label'], 24)}」")

        dishes = dt.get("table_dishes") if isinstance(dt.get("table_dishes"), list) else []
        live_dishes: list[str] = []
        for d in dishes:
            if not isinstance(d, Mapping):
                continue
            rem = int(d.get("portions_remaining") or 0)
            if rem <= 0:
                continue
            t_band = str(d.get("temperature_band") or d.get("initial_temperature") or "warm")
            t_zh = _TEMP_ZH.get(t_band, t_band)
            live_dishes.append(f"「{_one_line(d.get('title'), 18)}」({t_zh},剩{rem}份)")
        if live_dishes:
            parts.append("桌面茶点:" + "、".join(live_dishes[:2]))

        cont = (
            stance_doc.get("object_containment")
            if isinstance(stance_doc.get("object_containment"), Mapping)
            else (stance_doc.get("containment_domain") if isinstance(stance_doc.get("containment_domain"), Mapping) else {})
        )
        items = cont.get("items") if isinstance(cont.get("items"), list) else []
        containers = cont.get("containers") if isinstance(cont.get("containers"), list) else []
        cname_by_id = {
            str(c.get("container_id")): _one_line(c.get("label") or c.get("container_id"), 18)
            for c in containers
            if isinstance(c, Mapping) and c.get("container_id")
        }
        in_box: list[str] = []
        stale_notes: list[str] = []
        for it in items:
            if not isinstance(it, Mapping):
                continue
            lbl = _one_line(it.get("label") or it.get("item_id"), 18)
            if it.get("placement_kind") == "container" and it.get("parent_container_id"):
                c_lbl = cname_by_id.get(str(it["parent_container_id"]), str(it["parent_container_id"]))
                in_box.append(f"{lbl}在{c_lbl}里")
            # Only a *witnessed* miss may surface; a bare ``impression_stale``
            # is the God-view fact that something moved unseen and must never
            # leak into subject context before discovery.
            if it.get("not_at_last_seen_place") is True:
                stale_notes.append(f"{lbl}(不在原印象位置，未知新位置)")
        if in_box:
            parts.append("收纳:" + "、".join(in_box[:2]))
        if stale_notes:
            parts.append("印象偏差:" + "、".join(stale_notes[:2]))

        st_rev = (
            stance_doc.get("stance_revisions")
            if isinstance(stance_doc.get("stance_revisions"), Mapping)
            else (stance_doc.get("stance_domain") if isinstance(stance_doc.get("stance_domain"), Mapping) else {})
        )
        cur_stances = st_rev.get("current_stances") or st_rev.get("stances") or []
        if isinstance(cur_stances, list):
            active_st = [
                s for s in cur_stances
                if isinstance(s, Mapping) and s.get("status") == "ACTIVE" and s.get("superseded_by") is None
            ]
            if active_st:
                last_st = active_st[-1]
                priv_tag = "[未向伴侣公开·勿顺嘴说漏]" if last_st.get("shared_with_partner") is False else ""
                parts.append(f"近期看法{priv_tag}:「{_one_line(last_st.get('text'), 32)}」")
                lineage_cue = _stance_lineage_cue(last_st, cur_stances, st_rev)
                if lineage_cue:
                    parts.append(lineage_cue)

    if not parts:
        return None
    # While she is genuinely away (or home but not re-confirmed), the desk facts
    # remain true but "共在" does not; keep the storage/desk inventory visible
    # without claiming the two are sitting at it.
    title = "桌面与收纳" if copresence_physical is False else "书桌共在与桌面收纳"
    return f"- {title}：" + "；".join(parts)


def _stance_lineage_cue(
    last_st: Mapping[str, Any],
    stances: Any,
    st_rev: Mapping[str, Any],
) -> str:
    """Ch.23/30: compact (<=56 chars) ``看法修正[facet]`` lineage cue, read-only.

    Only emitted when the active stance carries ``replaces_stance_id`` or the
    stance domain carries a non-empty ``revision_chains`` list.
    """

    prev_id = str(last_st.get("replaces_stance_id") or "").strip()
    raw_chains = st_rev.get("revision_chains")
    if not isinstance(raw_chains, list) or not raw_chains:
        raw_chains = st_rev.get("misunderstanding_revisions")
    chains = raw_chains if isinstance(raw_chains, list) else []
    chain_rows = [c for c in chains if isinstance(c, Mapping)]
    if not prev_id and not chain_rows:
        return ""
    facet = _one_line(
        last_st.get("facet") or last_st.get("topic_label") or last_st.get("scope_ref"), 8
    )
    old_txt = ""
    if prev_id and isinstance(stances, list):
        prev_base = prev_id.split("@", 1)[0]
        for row in stances:
            if not isinstance(row, Mapping):
                continue
            sid = str(row.get("stance_id") or "").strip()
            if sid and sid in (prev_id, prev_base) and row is not last_st:
                old_txt = _one_line(row.get("text"), 12)
                break
    if chain_rows:
        last_chain = chain_rows[-1]
        if not facet:
            facet = _one_line(last_chain.get("facet"), 8)
        if not old_txt:
            init = last_chain.get("initial_understanding")
            if isinstance(init, Mapping):
                old_txt = _one_line(init.get("text"), 12)
            else:
                old_txt = _one_line(
                    last_chain.get("previous_text") or last_chain.get("from_text"), 12
                )
    new_txt = _one_line(last_st.get("text"), 12)
    head = f"看法修正[{facet or '看法'}]:"
    if old_txt and new_txt:
        cue = f"{head}由「{old_txt}」改为「{new_txt}」"
    elif new_txt:
        cue = f"{head}现为「{new_txt}」(有修订脉络)"
    else:
        cue = f"{head}有修订脉络"
    return cue[:56]


def _is_intimacy_scene_active_or_aftercare(intimacy_doc: Optional[Mapping[str, Any]]) -> bool:
    if not isinstance(intimacy_doc, Mapping):
        return False
    sp = intimacy_doc.get("scene_permit") if isinstance(intimacy_doc.get("scene_permit"), Mapping) else {}
    ap = sp.get("active_permit") if isinstance(sp.get("active_permit"), Mapping) else {}
    st = str(ap.get("state") or "").upper()
    if not st and isinstance(intimacy_doc.get("permit"), Mapping):
        st = str(intimacy_doc["permit"].get("state") or "").upper()
    if not st and isinstance(intimacy_doc.get("permits"), Mapping):
        permits = intimacy_doc["permits"]
        aid = str(permits.get("active_permit_id") or "").strip()
        recs = permits.get("records") if isinstance(permits.get("records"), Mapping) else {}
        if aid and isinstance(recs.get(aid), Mapping):
            st = str(recs[aid].get("state") or "").upper()
    return st in ("ACTIVE", "PAUSED", "AFTERCARE")


#: Mirrors of ``components/phone/emotional_tension_view.py`` expiry windows.  A
#: disk fallback reads the raw committed state, so the bridge itself must apply
#: the same TTLs instead of re-surfacing expired short moods / favors / notes.
_ET_SHORT_SPACE_SECONDS = 2 * 3600
_ET_FAVOR_EXPIRE_SECONDS = 2 * 3600
_ET_MISSING_KEEP_SECONDS = 3 * 86400
_ET_DEAD_STATUSES = frozenset({
    "expired", "resolved", "closed", "faded", "cancelled", "canceled",
    "done", "ended", "withdrawn", "revoked",
})


def _et_row_is_dead(
    row: Mapping[str, Any],
    now_dt: datetime,
    *,
    ttl_seconds: Optional[int] = None,
    since_key: str = "declared_at",
) -> bool:
    """True when a raw/projected row must not re-enter lived context."""

    if row.get("active_now") is False:
        return True
    status = str(row.get("status") or "").strip().lower()
    if status in _ET_DEAD_STATUSES:
        return True
    expires_dt = _parse_iso(row.get("expires_at"))
    if expires_dt is not None and now_dt >= expires_dt:
        return True
    if ttl_seconds is not None:
        since_dt = _parse_iso(row.get(since_key))
        if since_dt is not None and (now_dt - since_dt).total_seconds() >= ttl_seconds:
            return True
    return False


def _et_space_rows(
    quarrel_doc: Mapping[str, Any], now_dt: datetime
) -> tuple[list[Mapping[str, Any]], list[Mapping[str, Any]]]:
    """Return ``(all_rows, live_rows)`` for spaces, supporting both shapes."""

    raw = quarrel_doc.get("active_spaces") or quarrel_doc.get("spaces")
    if not isinstance(raw, (list, Mapping)):
        raw = quarrel_doc.get("spaces_by_incident")
    if isinstance(raw, Mapping):
        rows = [row for row in raw.values() if isinstance(row, Mapping)]
    elif isinstance(raw, list):
        rows = [row for row in raw if isinstance(row, Mapping)]
    else:
        rows = []
    live = [
        row
        for row in rows
        if not _et_row_is_dead(
            row,
            now_dt,
            ttl_seconds=(
                _ET_SHORT_SPACE_SECONDS
                if str(row.get("space_style") or "").upper() == "SHORT"
                else None
            ),
            since_key="declared_at",
        )
    ]
    return rows, live


_NONCONFLATION_SOMATIC_NO_RUPTURE_GUARD = (
    "不混账边界:眼下仅身体微乏或发凉，对伴侣态度温和如常，绝不迁怒冷脸"
)
_NONCONFLATION_CARE_WITH_RUPTURE_GUARD = (
    "不混账边界:虽接过手边温水照应，但先前未说开的分歧仍未翻篇，不自动消气"
)
_SOMATIC_CHILL_OR_FATIGUE_TOKENS: tuple[str, ...] = (
    "凉",
    "冷",
    "寒",
    "乏",
    "累",
    "困",
    "疲",
    "倦",
    "chilly",
    "chill",
    "cold",
    "cool",
    "fatigued",
    "fatigue",
    "tired",
    "sleepy",
    "drowsy",
    "weary",
    "exhausted",
    "low_energy",
)
_ACTIVE_CARE_STATES: frozenset[str] = frozenset({
    "available",
    "taken",
    "offered",
    "in_hand",
    "at_desk",
    "in_use",
    "used",
    "draped",
    "covered",
    "active",
    "placed",
    "warm",
    "accepted",
})


def _has_active_rupture_or_friction(
    tension_doc: Optional[Mapping[str, Any]],
    now_dt: datetime,
) -> bool:
    """True when ``tension_doc`` holds an unresolved relational rupture or live friction."""
    if not isinstance(tension_doc, Mapping) or not tension_doc:
        return False
    q = (
        tension_doc.get("quarrel")
        if isinstance(tension_doc.get("quarrel"), Mapping)
        else (
            tension_doc.get("quarrel_and_repair")
            if isinstance(tension_doc.get("quarrel_and_repair"), Mapping)
            else (
                tension_doc.get("quarrel_domain")
                if isinstance(tension_doc.get("quarrel_domain"), Mapping)
                else tension_doc
            )
        )
    )
    open_rids = q.get("open_relational_rupture_ids")
    if isinstance(open_rids, list) and any(str(x).strip() for x in open_rids):
        return True

    ruptures_raw = q.get("ruptures") if "ruptures" in q else tension_doc.get("ruptures")
    rupture_list = (
        list(ruptures_raw.values())
        if isinstance(ruptures_raw, Mapping)
        else (ruptures_raw if isinstance(ruptures_raw, list) else [])
    )
    for r in rupture_list:
        if not isinstance(r, Mapping):
            continue
        default_st = (
            "OPEN"
            if (r.get("rupture_id") or r.get("description") or r.get("scope") or r.get("active") is True)
            and r.get("resolved_at") is None
            else ""
        )
        rst = str(r.get("status") or default_st).strip().upper()
        if rst and rst not in ("RESOLVED", "LET_GO", "CLOSED", "FADED", "EXPIRED", "WITHDRAWN", "NONE"):
            return True

    open_fids = q.get("open_friction_ids")
    if isinstance(open_fids, list) and any(str(x).strip() for x in open_fids):
        return True

    frics_raw = (
        q.get("frictions")
        if "frictions" in q
        else (q.get("active_frictions") if "active_frictions" in q else tension_doc.get("frictions"))
    )
    fric_list = (
        list(frics_raw.values())
        if isinstance(frics_raw, Mapping)
        else (frics_raw if isinstance(frics_raw, list) else [])
    )
    for f in fric_list:
        if not isinstance(f, Mapping) or f.get("ended_reason") is not None:
            continue
        fst = str(f.get("status") or "ACTIVE").strip().upper()
        if fst in ("RESOLVED", "LET_GO", "CLOSED", "FADED", "EXPIRED", "ENDED", "NONE"):
            continue
        f_dt = _parse_iso(f.get("fades_at"))
        if f_dt is None or now_dt < f_dt:
            return True
    return False


def _has_somatic_chill_or_fatigue(
    *,
    somatic_disk: Optional[Mapping[str, Any]] = None,
    somatic_http: Optional[Mapping[str, Any]] = None,
    sensory_http: Optional[Mapping[str, Any]] = None,
    gw_http: Optional[Mapping[str, Any]] = None,
    body_runtime: Optional[Mapping[str, Any]] = None,
    v03_ecology: Optional[Mapping[str, Any]] = None,
    v03_social: Optional[Mapping[str, Any]] = None,
    v03_clock: Optional[Mapping[str, Any]] = None,
    v09_daily_living: Optional[Mapping[str, Any]] = None,
) -> bool:
    """True when somatic comfort / runtime / daily vitals show chill, fatigue, or sleepiness."""

    def _str_matches(val: Any) -> bool:
        if not isinstance(val, str) or not val.strip():
            return False
        low = val.strip().lower()
        return any(tok in low for tok in _SOMATIC_CHILL_OR_FATIGUE_TOKENS)

    def _num_matches(blk: Mapping[str, Any]) -> bool:
        warmth = _body_num_or_none(blk.get("warmth"))
        if warmth is not None and warmth <= 0.38:
            return True
        for k_hi in ("fatigue", "sleepiness", "tiredness", "drowsiness", "chill"):
            fv = _body_num_or_none(blk.get(k_hi))
            if fv is not None and fv >= 0.55:
                return True
        energy = _body_num_or_none(blk.get("energy"))
        if energy is not None and energy <= 0.35:
            return True
        return False

    for doc in (somatic_disk, somatic_http):
        if not isinstance(doc, Mapping) or not doc:
            continue
        if any(
            doc.get(flag) is True
            for flag in ("chilly", "is_chilly", "cold", "is_cold", "fatigued", "is_fatigued", "tired", "sleepy", "is_sleepy", "drowsy")
        ):
            return True
        if _num_matches(doc):
            return True
        for k_str in (
            "thermal",
            "thermal_state",
            "temperature_feel",
            "comfort_state",
            "somatic_state",
            "fatigue_state",
            "sleepiness_state",
            "energy_state",
            "feeling",
            "feeling_cn",
            "summary",
            "note",
        ):
            if _str_matches(doc.get(k_str)):
                return True
        for sub_key in ("somatic", "comfort", "body", "vitals", "thermal"):
            sub = doc.get(sub_key)
            if isinstance(sub, Mapping):
                if _num_matches(sub):
                    return True
                for sub_v in sub.values():
                    if _str_matches(sub_v):
                        return True
            elif _str_matches(sub):
                return True
        mods = doc.get("modalities")
        if isinstance(mods, Mapping):
            for m_key in ("thermal", "posture", "moisture", "tactile"):
                m = mods.get(m_key)
                if isinstance(m, Mapping):
                    if _str_matches(m.get("quality")) or _str_matches(m.get("band")) or _str_matches(m.get("state")):
                        return True
                elif _str_matches(m):
                    return True

    if isinstance(sensory_http, Mapping):
        ch = sensory_http.get("channels") if isinstance(sensory_http.get("channels"), Mapping) else sensory_http
        tt = ch.get("tactile_thermal")
        if isinstance(tt, Mapping):
            for m_val in tt.values():
                if isinstance(m_val, Mapping) and (_str_matches(m_val.get("quality")) or _str_matches(m_val.get("band"))):
                    return True

    for g_src in (gw_http, somatic_disk):
        if not isinstance(g_src, Mapping):
            continue
        g = g_src.get("garment")
        if isinstance(g, Mapping) and str(g.get("state") or "") == "wear" and str(g.get("dryness") or "") in ("wet", "damp"):
            return True

    if isinstance(body_runtime, Mapping):
        rt_warmth = _body_num_or_none(body_runtime.get("warmth"))
        rt_fatigue = _body_num_or_none(body_runtime.get("fatigue"))
        if (rt_warmth is not None and rt_warmth <= 0.35) or (rt_fatigue is not None and rt_fatigue >= 0.65):
            return True

    for src in (v03_ecology, v03_social, v03_clock):
        if not isinstance(src, Mapping):
            continue
        ill = src.get("illness") or src.get("body_health") or src.get("health_state")
        if isinstance(ill, Mapping):
            st = str(ill.get("phase") or ill.get("status") or ill.get("health") or ill.get("stage") or "").strip().upper()
            if st in ("PRODROMAL", "PRODROME", "CHILL_PRODROME", "ACUTE_ILLNESS", "FEVER", "BEDREST", "ACUTE", "SICK", "CONVALESCENT", "RECOVERY", "RECOVERING", "STRAINED"):
                return True

    if isinstance(v09_daily_living, Mapping):
        vitals = v09_daily_living.get("vitals")
        if isinstance(vitals, Mapping) and _str_matches(vitals.get("sleepiness_cn")):
            return True

    return False


def _has_active_care_offering(
    *,
    care_http: Optional[Mapping[str, Any]] = None,
    somatic_disk: Optional[Mapping[str, Any]] = None,
    v03_ecology: Optional[Mapping[str, Any]] = None,
    v03_social: Optional[Mapping[str, Any]] = None,
) -> bool:
    """True when an active drink / blanket / cushion / recovery care offering is present."""

    def _row_active(row: Any) -> bool:
        if not isinstance(row, Mapping) or not row:
            return False
        st = str(row.get("state") or row.get("status") or "").strip().lower()
        if st in ("withdrawn", "stowed", "closed", "expired", "rejected", "none"):
            return False
        if st in _ACTIVE_CARE_STATES:
            return True
        if row.get("active") is True or row.get("support_active") is True or row.get("taken") is True:
            return True
        return False

    for care_blk in (
        care_http,
        somatic_disk.get("care") if isinstance(somatic_disk, Mapping) else None,
        somatic_disk if isinstance(somatic_disk, Mapping) and any(k in somatic_disk for k in ("drink", "blanket", "cushion")) else None,
    ):
        if isinstance(care_blk, Mapping):
            for slot_key in ("drink", "blanket", "cushion"):
                if _row_active(care_blk.get(slot_key)):
                    return True
            for extra_val in care_blk.values():
                if isinstance(extra_val, Mapping) and str(extra_val.get("slot") or "").lower() in ("drink", "blanket", "cushion") and _row_active(extra_val):
                    return True
        elif isinstance(care_blk, list):
            if any(_row_active(item) for item in care_blk):
                return True

    for src in (v03_ecology, v03_social):
        if not isinstance(src, Mapping):
            continue
        ill = src.get("illness") if isinstance(src.get("illness"), Mapping) else src
        sup_raw = ill.get("recovery_supports") if "recovery_supports" in ill else src.get("recovery_supports")
        if isinstance(sup_raw, list) and any(
            (isinstance(sp, Mapping) and bool(sp)) or (isinstance(sp, str) and sp.strip())
            for sp in sup_raw
        ):
            return True

    return False


def _resolve_nonconflation_guardrail_zero_write(
    *,
    tension_doc: Optional[Mapping[str, Any]] = None,
    somatic_disk: Optional[Mapping[str, Any]] = None,
    somatic_http: Optional[Mapping[str, Any]] = None,
    sensory_http: Optional[Mapping[str, Any]] = None,
    gw_http: Optional[Mapping[str, Any]] = None,
    care_http: Optional[Mapping[str, Any]] = None,
    body_runtime: Optional[Mapping[str, Any]] = None,
    v03_ecology: Optional[Mapping[str, Any]] = None,
    v03_social: Optional[Mapping[str, Any]] = None,
    v03_clock: Optional[Mapping[str, Any]] = None,
    v09_daily_living: Optional[Mapping[str, Any]] = None,
    day_root: Optional[Path] = None,
    include_private: bool = True,
    blocked_ids: Optional[set[str]] = None,
    barrier: Optional[Mapping[str, Any]] = None,
    now_dt: Optional[datetime] = None,
) -> str:
    """Ch.132 three-nonconflation guardrail (<=38 / <=42 chars, 100% zero-write)."""
    eff_barrier: Mapping[str, Any] = barrier if isinstance(barrier, Mapping) else {}
    if not eff_barrier and day_root is not None:
        try:
            from components.life.scripts import v02_representation_lease_forget as _rlf_nc
            loaded_b = _rlf_nc.load_unified_forget_barrier_readonly(day_root)
            if isinstance(loaded_b, Mapping):
                eff_barrier = loaded_b
            else:
                return ""
        except Exception:
            return ""
    if eff_barrier.get("fail_closed"):
        return ""

    eff_blocked: set[str] = set(blocked_ids or ())
    if isinstance(eff_barrier.get("blocked_ids"), (set, frozenset, list, tuple)):
        eff_blocked.update(str(x).strip() for x in eff_barrier["blocked_ids"] if str(x).strip())
    barrier_on = bool(eff_blocked or eff_barrier.get("barrier_active"))

    eff_somatic = somatic_disk
    if eff_somatic is None and day_root is not None:
        loaded_s = _read_json_readonly(day_root / "phone" / "somatic_comfort.json")
        if isinstance(loaded_s, Mapping):
            eff_somatic = (
                _filter_mapping_by_barrier(loaded_s, eff_blocked, barrier=eff_barrier)
                if barrier_on
                else loaded_s
            )

    eff_tension = tension_doc
    if eff_tension is None and day_root is not None and include_private:
        loaded_t = _read_json_readonly(day_root / "phone" / "emotional_tension.json")
        if isinstance(loaded_t, Mapping):
            eff_tension = (
                _filter_mapping_by_barrier(loaded_t, eff_blocked, barrier=eff_barrier)
                if barrier_on
                else loaded_t
            )

    eff_rt = body_runtime
    if eff_rt is None and day_root is not None:
        eff_rt = _read_body_runtime_zero_write(day_root)

    moment = now_dt or datetime.now(tz=timezone.utc)
    has_knot = _has_active_rupture_or_friction(eff_tension if include_private else None, moment)
    has_care = _has_active_care_offering(
        care_http=care_http,
        somatic_disk=eff_somatic,
        v03_ecology=v03_ecology,
        v03_social=v03_social,
    )
    if has_knot and has_care:
        return _NONCONFLATION_CARE_WITH_RUPTURE_GUARD

    if not has_knot and _has_somatic_chill_or_fatigue(
        somatic_disk=eff_somatic,
        somatic_http=somatic_http,
        sensory_http=sensory_http,
        gw_http=gw_http,
        body_runtime=eff_rt,
        v03_ecology=v03_ecology,
        v03_social=v03_social,
        v03_clock=v03_clock,
        v09_daily_living=v09_daily_living,
    ):
        return _NONCONFLATION_SOMATIC_NO_RUPTURE_GUARD

    return ""


def _format_autonomy_and_tension(
    *,
    autonomy_doc: Optional[Mapping[str, Any]],
    tension_doc: Optional[Mapping[str, Any]],
    intimacy_doc: Optional[Mapping[str, Any]] = None,
    now_dt: datetime,
    somatic_disk: Optional[Mapping[str, Any]] = None,
    somatic_http: Optional[Mapping[str, Any]] = None,
    sensory_http: Optional[Mapping[str, Any]] = None,
    gw_http: Optional[Mapping[str, Any]] = None,
    care_http: Optional[Mapping[str, Any]] = None,
    body_runtime: Optional[Mapping[str, Any]] = None,
    v03_ecology: Optional[Mapping[str, Any]] = None,
    v03_social: Optional[Mapping[str, Any]] = None,
    v03_clock: Optional[Mapping[str, Any]] = None,
    v09_daily_living: Optional[Mapping[str, Any]] = None,
    day_root: Optional[Path] = None,
    include_private: bool = True,
    blocked_ids: Optional[set[str]] = None,
    barrier: Optional[Mapping[str, Any]] = None,
) -> Optional[str]:
    cues: list[str] = []

    if isinstance(autonomy_doc, Mapping):
        ref_block = (
            autonomy_doc.get("refusal_guard")
            if isinstance(autonomy_doc.get("refusal_guard"), Mapping)
            else (
                autonomy_doc.get("everyday_refusal")
                if isinstance(autonomy_doc.get("everyday_refusal"), Mapping)
                else autonomy_doc
            )
        )
        locks = (
            ref_block.get("active_locks")
            if isinstance(ref_block.get("active_locks"), list)
            else (
                ref_block.get("refusal_locks")
                if isinstance(ref_block.get("refusal_locks"), list)
                else []
            )
        )
        for lk in locks[:2]:
            if not isinstance(lk, Mapping):
                continue
            exp_dt = _parse_iso(lk.get("expires_at"))
            if exp_dt is not None and now_dt >= exp_dt:
                continue
            state_str = str(lk.get("state") or lk.get("stance") or "REFUSED_FIRM")
            topic = _one_line(lk.get("topic_label") or lk.get("topic_key"), 24)
            pushes = int(lk.get("push_attempts") or 0)
            rsn = _one_line(lk.get("reason_summary"), 26)
            detail = f"「{topic}」({state_str}" + (f",已顶回{pushes}次" if pushes else "") + (f":{rsn}" if rsn else "") + ")"
            cues.append(f"日常拒绝立场锁{detail}")

        mem_block = (
            autonomy_doc.get("topic_threads")
            if isinstance(autonomy_doc.get("topic_threads"), Mapping)
            else (
                autonomy_doc.get("topic_memory")
                if isinstance(autonomy_doc.get("topic_memory"), Mapping)
                else autonomy_doc
            )
        )
        threads = mem_block.get("held_threads") if isinstance(mem_block.get("held_threads"), list) else []
        live_threads: list[str] = []
        # Ch.41 TH10/TH12: a thread already returned to once, a partner-retracted thread
        # that was already asked about once, or any thread while an intimate scene runs
        # stays silent (stored history untouched; this is read-only filtering).
        intimate_scene_hot = _is_intimacy_scene_active_or_aftercare(intimacy_doc)
        for th in threads[:6]:
            if len(live_threads) >= 2:
                break
            if not isinstance(th, Mapping) or th.get("waved_off"):
                continue
            if th.get("returned_once") is True:
                continue
            if str(th.get("reason") or "").strip().upper() == "USER_RETRACTED" and th.get("asked_once"):
                continue
            if th.get("suppressed_by_intimate_scene") is True or intimate_scene_hot:
                continue
            exp_dt = _parse_iso(th.get("expires_at"))
            if exp_dt is not None and now_dt >= exp_dt:
                continue
            tlbl = _one_line(th.get("topic_label"), 22)
            trsn = _one_line(th.get("reason"), 18)
            live_threads.append(f"「{tlbl}」" + (f"({trsn})" if trsn else ""))
        if live_threads:
            cues.append("挂着未完话头:" + "、".join(live_threads))

        rhythm = autonomy_doc.get("reply_rhythm") if isinstance(autonomy_doc.get("reply_rhythm"), Mapping) else {}
        avail = str(rhythm.get("availability") or "")
        if avail and avail != "AVAILABLE_NOW":
            cues.append(f"回复节律:{avail}")
        elif isinstance(autonomy_doc.get("subject_override"), Mapping):
            ov = autonomy_doc["subject_override"]
            u_dt = _parse_iso(ov.get("until"))
            if u_dt is not None and u_dt > now_dt:
                cues.append(f"手机暂搁模式:{_one_line(ov.get('mode'), 18)}")

    if isinstance(tension_doc, Mapping):
        # HTTP shape uses schedule / quarrel / low_mood / missing_partner / asking_partner;
        # disk shape uses schedule_domain / quarrel_domain / low_mood_domain / missing_domain / asking_domain.
        sched = (
            tension_doc.get("schedule")
            if isinstance(tension_doc.get("schedule"), Mapping)
            else (
                tension_doc.get("schedule_and_stress")
                if isinstance(tension_doc.get("schedule_and_stress"), Mapping)
                else (tension_doc.get("schedule_domain") if isinstance(tension_doc.get("schedule_domain"), Mapping) else {})
            )
        )
        tsum = tension_doc.get("tension_summary") if isinstance(tension_doc.get("tension_summary"), Mapping) else {}
        if bool(tsum.get("subject_is_busy") or sched.get("subject_is_busy")):
            avail_sum = _one_line(sched.get("availability_summary") or sched.get("partner_status") or "手头有正事忙", 24)
            cues.append(f"日程状态:{avail_sum}")

        q = (
            tension_doc.get("quarrel")
            if isinstance(tension_doc.get("quarrel"), Mapping)
            else (
                tension_doc.get("quarrel_and_repair")
                if isinstance(tension_doc.get("quarrel_and_repair"), Mapping)
                else (tension_doc.get("quarrel_domain") if isinstance(tension_doc.get("quarrel_domain"), Mapping) else {})
            )
        )
        ruptures_raw = q.get("ruptures")
        rupture_list = (
            list(ruptures_raw.values())
            if isinstance(ruptures_raw, Mapping)
            else (ruptures_raw if isinstance(ruptures_raw, list) else [])
        )
        open_rups = [
            r for r in rupture_list
            if isinstance(r, Mapping) and str(r.get("status") or "") not in ("RESOLVED", "LET_GO", "CLOSED", "")
        ]
        if open_rups:
            r0 = open_rups[0]
            rup_desc = _one_line(
                r0.get("description") or r0.get("scope") or r0.get("summary") or r0.get("rupture_id"),
                24,
            )
            cues.append(
                f"未翻篇关系破裂/疙瘩({rup_desc}；道歉/送礼不等于修复)"
            )

        frics_raw = q.get("frictions")
        fric_list = (
            list(frics_raw.values())
            if isinstance(frics_raw, Mapping)
            else (frics_raw if isinstance(frics_raw, list) else [])
        )
        live_frics = []
        for f in fric_list:
            if not isinstance(f, Mapping) or f.get("ended_reason") is not None:
                continue
            f_dt = _parse_iso(f.get("fades_at"))
            if f_dt is None or now_dt < f_dt:
                live_frics.append(_one_line(f.get("scope") or "日常小摩擦", 20))
        if live_frics:
            cues.append("未消散小摩擦:" + "、".join(live_frics[:2]))

        all_spaces, live_spaces = _et_space_rows(q, now_dt)

        def _space_cue(row: Mapping[str, Any]) -> str:
            style = _one_line(
                row.get("space_style") or row.get("style") or "UNTIL_SLEEP", 16
            )
            return f"已开口要独处空间({style}，仍正常简短回话)"

        if q.get("in_space") is True:
            if live_spaces:
                cues.append(_space_cue(live_spaces[0]))
            elif not all_spaces:
                # Legacy shape with no space rows at all: keep the honest cue.
                cues.append("已开口要独处空间(仍正常简短回话)")
            # Every declared space has expired -> stay silent (no resurrection).
        elif live_spaces:
            cues.append(_space_cue(live_spaces[0]))

        lm = tension_doc.get("low_mood") if isinstance(tension_doc.get("low_mood"), Mapping) else {}
        if lm.get("in_low_mood_spell") is True:
            cues.append("正处轻微无因低落窗口(有点闷，与伴侣无关，不必强行哄好)")

        m = (
            tension_doc.get("missing_partner")
            if isinstance(tension_doc.get("missing_partner"), Mapping)
            else (tension_doc.get("missing_domain") if isinstance(tension_doc.get("missing_domain"), Mapping) else {})
        )
        quiet_space_active = bool(
            (q.get("in_space") is True and not all_spaces)
            or any(
                str(sp.get("style") or sp.get("space_style") or "").upper() == "QUIET"
                for sp in live_spaces
            )
        )
        partner_urgent_active = bool(
            sched.get("partner_urgent") is True
            or sched.get("urgent") is True
            or tsum.get("partner_urgent") is True
            or tension_doc.get("partner_urgent") is True
        )
        missing_suppressed = bool(
            quiet_space_active
            or partner_urgent_active
            or m.get("surface_suppressed") is True
            or _is_intimacy_scene_active_or_aftercare(intimacy_doc)
        )
        notes = m.get("kept_notes") or m.get("surfaced_notes") or []
        if not missing_suppressed and isinstance(notes, list) and notes:
            live_notes = [
                note
                for note in notes
                if isinstance(note, Mapping)
                and note.get("summary")
                and not _et_row_is_dead(
                    note,
                    now_dt,
                    ttl_seconds=_ET_MISSING_KEEP_SECONDS,
                    since_key="created_at",
                )
            ]
            if live_notes:
                # Newest valid note first: an expired/short mood never resurrects,
                # and raw disk order (newest-first) is not trusted blindly.
                live_notes.sort(
                    key=lambda note: str(note.get("created_at") or ""), reverse=True
                )
                n0 = live_notes[0]
                cues.append(f"想念留话:「{_one_line(n0['summary'], 26)}」")

        ask = (
            tension_doc.get("asking_partner")
            if isinstance(tension_doc.get("asking_partner"), Mapping)
            else (tension_doc.get("asking_domain") if isinstance(tension_doc.get("asking_domain"), Mapping) else {})
        )
        fav = ask.get("open_favor")
        if (
            isinstance(fav, Mapping)
            and str(fav.get("status") or "OPEN").upper() == "OPEN"
            and not _et_row_is_dead(
                fav,
                now_dt,
                ttl_seconds=_ET_FAVOR_EXPIRE_SECONDS,
                since_key="asked_at",
            )
        ):
            f_txt = _one_line(fav.get("summary") or fav.get("note") or fav.get("kind"), 24)
            cues.append(f"挂着顺手小忙请求:「{f_txt}」")

    nonconflation_guard = _resolve_nonconflation_guardrail_zero_write(
        tension_doc=tension_doc,
        somatic_disk=somatic_disk,
        somatic_http=somatic_http,
        sensory_http=sensory_http,
        gw_http=gw_http,
        care_http=care_http,
        body_runtime=body_runtime,
        v03_ecology=v03_ecology,
        v03_social=v03_social,
        v03_clock=v03_clock,
        v09_daily_living=v09_daily_living,
        day_root=day_root,
        include_private=include_private,
        blocked_ids=blocked_ids,
        barrier=barrier,
        now_dt=now_dt,
    )
    if nonconflation_guard:
        cues.append(nonconflation_guard)

    if not cues:
        return None
    return "- 自主边界与情绪张力（背景事实，非客服指令）：" + "；".join(cues)


_TIER_RANK = {"FADE_OUT": 0, "SUGGESTIVE": 1, "EXPLICIT": 2}


def _min_tier(*tiers: str) -> str:
    valid = [t for t in tiers if t in _TIER_RANK]
    if not valid:
        return "FADE_OUT"
    return min(valid, key=lambda item: _TIER_RANK[item])


def _resolve_effective_permit_state_readonly(
    rec: Optional[Mapping[str, Any]],
    *,
    now_dt: Optional[datetime] = None,
) -> str:
    """Resolve effective 36B permit state purely read-only with expiry/idle/overnight checks."""
    if not isinstance(rec, Mapping):
        return ""
    raw_st = str(rec.get("state") or "").strip().upper()
    eff_st = str(rec.get("effective_state") or "").strip().upper()
    if eff_st == "PAUSED_PRESENCE_UNKNOWN":
        eff_st = "PAUSED"
    if raw_st == "PAUSED_PRESENCE_UNKNOWN":
        raw_st = "PAUSED"

    moment = now_dt if isinstance(now_dt, datetime) else datetime.now(tz=timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)

    exp_dt = _parse_iso(rec.get("expires_at"))
    if exp_dt is not None and moment >= exp_dt:
        return "EXPIRED"

    if str(rec.get("state") or "").strip().upper() == "PAUSED_PRESENCE_UNKNOWN":
        pexp_dt = _parse_iso(rec.get("paused_expires_at"))
        if pexp_dt is not None and moment >= pexp_dt:
            return "EXPIRED"

    if eff_st in ("EXPIRED", "STOPPED", "REVOKED", "PAUSED", "AFTERCARE", "PROPOSED"):
        return eff_st

    state_now = raw_st or eff_st
    if state_now == "ACTIVE":
        if rec.get("idle_expired") is True or rec.get("overnight_reconfirm_due") is True:
            return "PAUSED"
        last_dt = _parse_iso(rec.get("last_activity_at"))
        try:
            idle_sec = int(rec.get("idle_timeout_sec") or 600)
        except (TypeError, ValueError):
            idle_sec = 600
        if last_dt is not None and idle_sec > 0 and (moment - last_dt).total_seconds() >= idle_sec:
            return "PAUSED"
        act_dt = _parse_iso(rec.get("active_since"))
        if act_dt is not None and (moment - act_dt).total_seconds() >= 86400:
            return "PAUSED"
    return state_now


_INTIMACY_MISHAP_ZH = {
    "BUMP": "碰磕",
    "SLIP": "滑手",
    "BED_NOISE": "床响",
    "TANGLED": "缠绕",
    "LEG_CRAMP": "腿抽筋",
    "PHONE": "手机响",
}
_INTIMACY_DISCOMFORT_ZH = {
    "mild": "轻度不适",
    "marked": "明显不适",
    "strong": "强烈不适需停",
}
_INTIMACY_CHORE_ZH = {
    "fetch_warm_water": "温水",
    "hang_towel": "晾毛巾",
    "change_linen": "换床单",
    "make_bed": "整床",
    "pick_up_garments": "收衣物",
    "empty_waste_bin": "清理",
    "wash_laundry": "洗换衣物",
}
_INTIMACY_CARE_PREF_ZH = {
    "warm_water": "温水",
    "warm_compress": "热敷",
    "gentle_pace": "轻缓安抚",
}
_INTIMACY_OUTSIDE_TOPIC_ZH = {
    "OWN_PREFERENCE": "偏好",
    "WISH": "心愿",
    "GENERAL_KNOWLEDGE": "常识",
    "LAST_TIME": "上次感受",
    "FREQUENCY": "频率",
    "BOUNDARY": "边界",
}


def _render_route_cap(route: Any, moment: datetime) -> str:
    """Use the phone owner's evidence and expiry rules for raw and projected snapshots."""
    try:
        from components.phone.adult_intimacy_view import _derive_route_tier_and_status
        cap, status, _ = _derive_route_tier_and_status(route, now_dt=moment)
    except (ImportError, TypeError, ValueError):
        return "FADE_OUT"
    return cap if status in ("ACTIVE", "DEGRADED") else "FADE_OUT"


def _format_adult_intimacy_boundary(
    intimacy_doc: Optional[Mapping[str, Any]],
    *,
    now_dt: Optional[datetime] = None,
) -> str:
    """Format 36B boundary state. STRICTLY NEVER reads ``solo`` / ``solo_slot`` / ``solo_ledger``."""

    default_line = (
        "- 36B成年亲密边界：当前处于日常非露骨边界"
        "（成年门未开或双向同意许可未激活；场外聊边界或偏好不会自动开启亲密场景）。"
    )
    if not isinstance(intimacy_doc, Mapping):
        return default_line

    moment = now_dt or datetime.now(tz=timezone.utc)

    # HTTP projection shape vs stored JSON snapshot shape (NEVER touch 'solo' or 'solo_and_memory'!)
    gate_open = False
    permit_state = ""
    effective_tier = "FADE_OUT"
    privacy_desc = ""
    menu_cats: list[str] = []
    rec: Mapping[str, Any] = {}
    body_sec: Mapping[str, Any] = {}
    space_sec: Mapping[str, Any] = {}
    setbacks_sec: Mapping[str, Any] = {}
    anat_excl: list[str] = []

    if "adult_gate" in intimacy_doc or "scene_permit" in intimacy_doc:
        ag = intimacy_doc.get("adult_gate") if isinstance(intimacy_doc.get("adult_gate"), Mapping) else {}
        gate_open = ag.get("gate_open") is True
        sp = intimacy_doc.get("scene_permit") if isinstance(intimacy_doc.get("scene_permit"), Mapping) else {}
        active_p = sp.get("active_permit") if isinstance(sp.get("active_permit"), Mapping) else {}
        rec = active_p
        permit_state = _resolve_effective_permit_state_readonly(active_p, now_dt=now_dt)
        pr = (
            intimacy_doc.get("presentation_router")
            if isinstance(intimacy_doc.get("presentation_router"), Mapping)
            else {}
        )
        routes = pr.get("routes") if isinstance(pr.get("routes"), Mapping) else {}
        active_route = routes.get(pr.get("default_route_id")) or pr.get("active_render_route")
        effective_tier = _min_tier(
            str(pr.get("effective_tier") or active_p.get("effective_tier") or active_p.get("tier_cap") or "FADE_OUT").upper(),
            _render_route_cap(active_route, moment),
        )
        ps = intimacy_doc.get("private_space") if isinstance(intimacy_doc.get("private_space"), Mapping) else {}
        space_sec = ps
        door_ok = bool(ps.get("door_closed"))
        curt_ok = bool(ps.get("curtains_closed"))
        third_p = bool(ps.get("third_party_present"))
        place = _one_line(ps.get("place"), 20) or "室内"
        privacy_desc = (
            f"{place}({'已关门' if door_ok else '门未关'}/{'已拉帘' if curt_ok else '帘未拉'}"
            + ("/有第三人在场!" if third_p else "/无第三人")
            + ")"
        )
        pm = intimacy_doc.get("preference_menu") if isinstance(intimacy_doc.get("preference_menu"), Mapping) else {}
        eff_menu = pm.get("effective_menu") if isinstance(pm.get("effective_menu"), Mapping) else {}
        raw_cats = active_p.get("categories") or eff_menu.get("open") or eff_menu.get("allowed_categories") or []
        if isinstance(raw_cats, list):
            menu_cats = [_one_line(c, 24) for c in raw_cats if _one_line(c, 24)]
        raw_anat = eff_menu.get("anatomy_excluded") or pm.get("anatomy_excluded") or intimacy_doc.get("anatomy_excluded") or []
        if isinstance(raw_anat, list):
            anat_excl = [_one_line(a, 14) for a in raw_anat if _one_line(a, 14)]
        body_sec = (
            intimacy_doc.get("body_and_desire")
            if isinstance(intimacy_doc.get("body_and_desire"), Mapping)
            else (intimacy_doc.get("body") if isinstance(intimacy_doc.get("body"), Mapping) else {})
        )
        setbacks_sec = (
            intimacy_doc.get("setbacks_and_talk")
            if isinstance(intimacy_doc.get("setbacks_and_talk"), Mapping)
            else (intimacy_doc.get("setbacks") if isinstance(intimacy_doc.get("setbacks"), Mapping) else {})
        )
    else:
        gate_cfg = intimacy_doc.get("gate") if isinstance(intimacy_doc.get("gate"), Mapping) else {}
        gate_open = bool(
            gate_cfg.get("adult_confirmed") is True
            and (gate_cfg.get("feature_enabled") is True or gate_cfg.get("deploy_enabled") is True)
            and not gate_cfg.get("user_scope_closed")
        )
        router = intimacy_doc.get("router") if isinstance(intimacy_doc.get("router"), Mapping) else {}
        routes = router.get("routes") if isinstance(router.get("routes"), Mapping) else {}
        route_cap = _render_route_cap(routes.get(router.get("default_route_id") or "primary_safe_route"), moment)
        direct_permit = intimacy_doc.get("permit") if isinstance(intimacy_doc.get("permit"), Mapping) else None
        if direct_permit is not None:
            rec = direct_permit
            permit_state = _resolve_effective_permit_state_readonly(rec, now_dt=now_dt)
            effective_tier = _min_tier(str(rec.get("effective_tier") or rec.get("tier_cap") or "FADE_OUT").upper(), route_cap)
        else:
            permits = intimacy_doc.get("permits") if isinstance(intimacy_doc.get("permits"), Mapping) else {}
            active_id = str(permits.get("active_permit_id") or "").strip()
            records = permits.get("records") if isinstance(permits.get("records"), Mapping) else {}
            rec = records.get(active_id) if active_id and isinstance(records.get(active_id), Mapping) else {}
            permit_state = _resolve_effective_permit_state_readonly(rec, now_dt=now_dt)
            plim = intimacy_doc.get("partner_limits") if isinstance(intimacy_doc.get("partner_limits"), Mapping) else {}
            effective_tier = _min_tier(
                str(rec.get("tier_cap") or "EXPLICIT").upper(),
                str(gate_cfg.get("deploy_tier_cap") or "FADE_OUT").upper(),
                str(plim.get("preferred_tier") or "FADE_OUT").upper(),
                route_cap,
            )
        sp = (
            intimacy_doc.get("space")
            if isinstance(intimacy_doc.get("space"), Mapping)
            else (
                intimacy_doc.get("private_space")
                if isinstance(intimacy_doc.get("private_space"), Mapping)
                else {}
            )
        )
        space_sec = sp
        door_ok = bool(sp.get("door_closed"))
        curt_ok = bool(sp.get("curtains_closed"))
        third_p = bool(sp.get("third_party_present"))
        place = _one_line(sp.get("place"), 20) or "室内"
        privacy_desc = (
            f"{place}({'已关门' if door_ok else '门未关'}/{'已拉帘' if curt_ok else '帘未拉'}"
            + ("/有第三人在场!" if third_p else "/无第三人")
            + ")"
        )
        raw_cats = rec.get("categories") or rec.get("agreed_categories") or []
        if isinstance(raw_cats, list):
            menu_cats = [_one_line(c, 24) for c in raw_cats if _one_line(c, 24)]
        body_sec = (
            intimacy_doc.get("body")
            if isinstance(intimacy_doc.get("body"), Mapping)
            else (intimacy_doc.get("body_and_desire") if isinstance(intimacy_doc.get("body_and_desire"), Mapping) else {})
        )
        setbacks_sec = (
            intimacy_doc.get("setbacks")
            if isinstance(intimacy_doc.get("setbacks"), Mapping)
            else (intimacy_doc.get("setbacks_and_talk") if isinstance(intimacy_doc.get("setbacks_and_talk"), Mapping) else {})
        )
        raw_anat = intimacy_doc.get("anatomy_excluded") or body_sec.get("anatomy_excluded") or []
        if isinstance(raw_anat, list):
            anat_excl = [_one_line(a, 14) for a in raw_anat if _one_line(a, 14)]

    # 36B-9: compact <=40-char anatomy exclusion / refractory / discomfort cue
    parts_36b9: list[str] = []
    if anat_excl:
        parts_36b9.append("解剖排除:" + "/".join(anat_excl[:2]))
    ref_until_dt = _parse_iso(body_sec.get("refractory_until"))
    ref_beats = body_sec.get("refractory_beats_left")
    refractory_on = bool(
        body_sec.get("refractory_active") is True
        or (ref_until_dt is not None and moment < ref_until_dt)
        or (isinstance(ref_beats, int) and not isinstance(ref_beats, bool) and ref_beats > 0)
    )
    if refractory_on:
        parts_36b9.append("不应期休整")
    disc_key = str(body_sec.get("discomfort") or "none").strip().lower()
    if disc_key in _INTIMACY_DISCOMFORT_ZH:
        parts_36b9.append(_INTIMACY_DISCOMFORT_ZH[disc_key])
    seg_36b9 = _truncate_section("身体制约:" + "·".join(parts_36b9), 40) if parts_36b9 else ""

    # 36B-11: compact <=40-char mishap cues
    raw_mishaps = setbacks_sec.get("active_mishap_cues")
    if not isinstance(raw_mishaps, list):
        raw_mishaps = setbacks_sec.get("mishap_cues") if isinstance(setbacks_sec.get("mishap_cues"), list) else []
    mishap_lbls: list[str] = []
    for mh in raw_mishaps:
        mk = (
            str(mh.get("mishap") or mh.get("kind") or "").strip().upper()
            if isinstance(mh, Mapping)
            else str(mh or "").strip().upper()
        )
        if not mk:
            continue
        mlbl = _INTIMACY_MISHAP_ZH.get(mk, _one_line(mk, 10))
        if mlbl and mlbl not in mishap_lbls:
            mishap_lbls.append(mlbl)
    seg_mishap = (
        _truncate_section("小插曲:" + "/".join(mishap_lbls[:2]) + "(自然停顿)", 40)
        if mishap_lbls
        else ""
    )

    # 36B-3: compact <=40-char AFTERCARE care needs
    seg_aftercare = ""
    if permit_state == "AFTERCARE":
        care_needs: list[str] = []
        for raw_cn_src in (rec.get("care_needs"), rec.get("aftercare_needs"), intimacy_doc.get("aftercare_needs")):
            if isinstance(raw_cn_src, list):
                for cn in raw_cn_src:
                    cn_s = _one_line(cn, 10)
                    if cn_s and cn_s not in care_needs:
                        care_needs.append(cn_s)
        raw_chores = space_sec.get("chores") if isinstance(space_sec.get("chores"), list) else []
        for ch in raw_chores:
            ch_lbl = _INTIMACY_CHORE_ZH.get(str(ch or "").strip().lower(), _one_line(ch, 8))
            if ch_lbl and ch_lbl not in care_needs:
                care_needs.append(ch_lbl)
        cprefs = body_sec.get("care_preferences") if isinstance(body_sec.get("care_preferences"), Mapping) else {}
        for ck, clbl in _INTIMACY_CARE_PREF_ZH.items():
            if cprefs.get(ck) is True and clbl not in care_needs:
                care_needs.append(clbl)
        thirst_v = body_sec.get("thirst")
        if isinstance(thirst_v, (int, float)) and not isinstance(thirst_v, bool) and thirst_v > 0 and "温水" not in care_needs:
            care_needs.append("温水")
        sore_v = body_sec.get("soreness")
        if isinstance(sore_v, (int, float)) and not isinstance(sore_v, bool) and sore_v > 0 and "轻缓安抚" not in care_needs:
            care_needs.append("轻缓安抚")
        if not care_needs:
            care_needs = ["温水", "轻缓安抚"]
        seg_aftercare = _truncate_section("事后照料:" + "/".join(care_needs[:3]), 40)

    # 36B-11: compact <=40-char outside-scene boundary talk (never opens a scene)
    seg_outside = ""
    lot = setbacks_sec.get("last_outside_talk")
    if isinstance(lot, Mapping) and (lot.get("is_scene_invitation") is False or lot.get("topic")):
        t_raw = str(lot.get("topic") or "BOUNDARY").strip().upper()
        t_zh = _INTIMACY_OUTSIDE_TOPIC_ZH.get(t_raw, _one_line(lot.get("topic"), 10) or "边界")
        seg_outside = _truncate_section(f"场外谈{t_zh}(非开场邀请)", 40)

    if not gate_open or permit_state != "ACTIVE":
        state_zh = {"PAUSED": "已暂停", "AFTERCARE": "事后安抚期", "EXPIRED": "已过期"}.get(permit_state, "")
        extra_state = f"；当前场景状态={state_zh}" if state_zh else ""
        extra_bits: list[str] = []
        if seg_aftercare:
            extra_bits.append(seg_aftercare)
        if seg_outside:
            extra_bits.append(seg_outside)
        if seg_36b9 and (permit_state in ("PAUSED", "AFTERCARE") or gate_open):
            extra_bits.append(seg_36b9)
        if seg_mishap and permit_state == "PAUSED":
            extra_bits.append(seg_mishap)
        extra_tail = ("；" + "；".join(extra_bits)) if extra_bits else ""
        return (
            "- 36B成年亲密边界：当前处于日常非露骨边界"
            f"（成年门未开或双向同意许可未激活{extra_state}{extra_tail}；场外聊边界不自动开启场景）。"
        )

    if effective_tier not in ("FADE_OUT", "SUGGESTIVE", "EXPLICIT"):
        effective_tier = "FADE_OUT"
    cats_text = "、".join(menu_cats[:6]) if menu_cats else "以当前双向许可限定范围为准"
    active_extras = [s for s in (seg_36b9, seg_mishap) if s]
    active_extra_tail = ("；" + "；".join(active_extras)) if active_extras else ""
    return (
        f"- 36B成年亲密边界（双向许可激活）：生效呈现尺度={effective_tier}；"
        f"隐私环境={privacy_desc}；双方菜单交集=[{cats_text}]{active_extra_tail}；"
        "实时硬规则：任一方说出停止词（如停下/不要了/红灯/stop）必须即刻无条件停下（可调 stop_scene），"
        "严禁伪装高潮或对伴侣表现打分。"
    )


_FIRST_ROOM_DELTA_CUE_WORDS = (
    "周年", "纪念日", "第一天", "首日", "刚搬来", "当初", "头一天",
    "屋里", "房间", "变化", "以前", "刚来", "布置", "家具", "初居", "重逢",
)
_SEASON_YEAR_RE = re.compile(r"(20\d{2})")


def _season_token_from_label(raw: Any) -> str:
    txt = str(raw or "").strip().lower()
    if not txt:
        return ""
    if "spring" in txt or "春" in txt:
        return "spring"
    if "summer" in txt or "夏" in txt:
        return "summer"
    if "autumn" in txt or "fall" in txt or "秋" in txt:
        return "autumn"
    if "winter" in txt or "冬" in txt:
        return "winter"
    return ""


def _season_from_bjt_month(month: int) -> str:
    if month in (3, 4, 5):
        return "spring"
    if month in (6, 7, 8):
        return "summer"
    if month in (9, 10, 11):
        return "autumn"
    return "winter"


def _format_v02_micro_anchors(
    *,
    wardrobe_doc: Optional[Mapping[str, Any]],
    reunion_doc: Optional[Mapping[str, Any]],
    habits_doc: Optional[Mapping[str, Any]],
    plans_doc: Optional[Mapping[str, Any]],
    home_craft_doc: Optional[Mapping[str, Any]] = None,
    now_dt: Optional[datetime] = None,
    incoming_text: str = "",
) -> Optional[str]:
    anchors: list[str] = []
    clean_in = strip_injected_turn_envelope(incoming_text if isinstance(incoming_text, str) else "")

    if isinstance(wardrobe_doc, Mapping):
        sel = (
            wardrobe_doc.get("selection")
            if isinstance(wardrobe_doc.get("selection"), Mapping)
            else wardrobe_doc
        )
        w_bits: list[str] = []
        for slot, lbl in (("homewear", "家居"), ("outdoor", "外出"), ("hairband", "发带"), ("hairclip", "发夹")):
            s_obj = sel.get(slot)
            if isinstance(s_obj, Mapping) and s_obj.get("style"):
                w_bits.append(f"{lbl}:{_one_line(s_obj['style'], 18)}")
            elif isinstance(sel.get(f"{slot}_style"), str) and sel.get(f"{slot}_style").strip():
                w_bits.append(f"{lbl}:{_one_line(sel[f'{slot}_style'], 18)}")
        if sel.get("pairing_note"):
            w_bits.append(_one_line(sel["pairing_note"], 20))
        if w_bits:
            anchors.append("穿搭(" + "/".join(w_bits[:3]) + ")")

    if isinstance(reunion_doc, Mapping):
        diff = reunion_doc.get("diff") if isinstance(reunion_doc.get("diff"), Mapping) else {}
        changed_fields = diff.get("changed_fields") or diff.get("changes") or []
        if isinstance(changed_fields, list) and changed_fields:
            anchors.append("重逢屋里变化:" + "、".join(_one_line(x, 16) for x in changed_fields[:2]))
        elif isinstance(reunion_doc.get("anchor"), Mapping) and reunion_doc["anchor"].get("captured_at"):
            anchors.append("已存重逢房间锚点")

    if isinstance(habits_doc, Mapping):
        # Ch.92/96: accept legacy ``habits`` / ``habit_book.habits`` AND ``shared_habits`` (list or {"items": [...]})
        habits = habits_doc.get("habits")
        if not isinstance(habits, list) and isinstance(habits_doc.get("habit_book"), Mapping):
            habits = habits_doc["habit_book"].get("habits")
        if not isinstance(habits, list):
            raw_sh = habits_doc.get("shared_habits")
            if isinstance(raw_sh, list):
                habits = raw_sh
            elif isinstance(raw_sh, Mapping) and isinstance(raw_sh.get("items"), list):
                habits = raw_sh["items"]
        if isinstance(habits, list):
            active_h = [
                _one_line(h.get("title") or h.get("habit_text"), 18)
                for h in habits
                if isinstance(h, Mapping)
                and str(h.get("status") or "active").lower() not in ("retired", "dropped")
                and (h.get("title") or h.get("habit_text"))
            ]
            if active_h:
                anchors.append("共同习惯:「" + "」「".join(active_h[:2]) + "」")

        # Ch.96: surface ``first_room`` delta on anniversary / room cues
        fr = habits_doc.get("first_room")
        if (
            isinstance(fr, Mapping)
            and fr.get("captured") is True
            and clean_in
            and any(cue in clean_in for cue in _FIRST_ROOM_DELTA_CUE_WORDS)
        ):
            comp = fr.get("comparison") if isinstance(fr.get("comparison"), Mapping) else fr
            delta_bits: list[str] = []
            new_items = [
                _one_line(x, 12) for x in (comp.get("new_item_names") or fr.get("new_item_names") or [])
                if _one_line(x, 12)
            ]
            new_plants = [
                _one_line(x, 12) for x in (comp.get("new_plant_names") or fr.get("new_plant_names") or [])
                if _one_line(x, 12)
            ]
            if new_items:
                delta_bits.append("新添物件(" + "、".join(new_items[:2]) + ")")
            if new_plants:
                delta_bits.append("新添绿植(" + "、".join(new_plants[:2]) + ")")
            item_d = comp.get("item_delta") if comp.get("item_delta") is not None else fr.get("item_delta")
            furn_d = comp.get("furniture_delta") if comp.get("furniture_delta") is not None else fr.get("furniture_delta")
            if not new_items and isinstance(item_d, int) and not isinstance(item_d, bool) and item_d != 0:
                delta_bits.append(f"物件{item_d:+d}")
            if isinstance(furn_d, int) and not isinstance(furn_d, bool) and furn_d != 0:
                delta_bits.append(f"家具{furn_d:+d}")
            if delta_bits:
                anchors.append("初居变化:" + "/".join(delta_bits[:3]))
            else:
                base_loc = _one_line(
                    (fr.get("baseline") or {}).get("location")
                    if isinstance(fr.get("baseline"), Mapping)
                    else fr.get("location"),
                    12,
                )
                anchors.append(f"初居锚点:已留存首日屋景({base_loc})" if base_loc else "初居锚点:已留存首日屋景")

        # Ch.96: wake 1 same-season ``seasonal_volumes`` volume on second-year season reunion
        vols = habits_doc.get("seasonal_volumes")
        if isinstance(vols, list) and vols and now_dt is not None:
            now_bjt = now_dt.astimezone(timezone(timedelta(hours=8)))
            cur_season = _season_from_bjt_month(now_bjt.month)
            cur_year = now_bjt.year
            best_vol: Optional[Mapping[str, Any]] = None
            best_key = ""
            for vol in vols:
                if not isinstance(vol, Mapping):
                    continue
                s_lbl = str(vol.get("season_label") or "").strip()
                if _season_token_from_label(s_lbl) != cur_season:
                    continue
                arch_dt = _parse_iso(vol.get("archived_at"))
                vol_year: Optional[int] = None
                if arch_dt is not None:
                    vol_year = arch_dt.astimezone(timezone(timedelta(hours=8))).year
                else:
                    ym = _SEASON_YEAR_RE.search(s_lbl) or _SEASON_YEAR_RE.search(str(vol.get("volume_id") or ""))
                    if ym:
                        vol_year = int(ym.group(1))
                if vol_year is None or vol_year >= cur_year:
                    continue
                sort_k = str(vol.get("archived_at") or s_lbl or "")
                if best_vol is None or sort_k >= best_key:
                    best_vol = vol
                    best_key = sort_k
            if best_vol is not None:
                v_title = _one_line(best_vol.get("title_cn") or best_vol.get("title"), 20)
                v_lbl = _one_line(best_vol.get("season_label"), 14)
                if v_title:
                    anchors.append(f"旧季重逢({v_lbl or cur_season}):《{v_title}》")

    # Ch.92: surface pending unacknowledged ``special_day_keepsakes`` (never expires at midnight)
    ks_rows: list[Mapping[str, Any]] = []
    hc_src: Optional[Mapping[str, Any]] = None
    if isinstance(home_craft_doc, Mapping):
        hc_src = (
            home_craft_doc["data"]
            if isinstance(home_craft_doc.get("data"), Mapping)
            and "special_day_keepsakes" not in home_craft_doc
            else home_craft_doc
        )
    for src_doc in (hc_src, habits_doc):
        if isinstance(src_doc, Mapping) and isinstance(src_doc.get("special_day_keepsakes"), list):
            for krow in src_doc["special_day_keepsakes"]:
                if isinstance(krow, Mapping):
                    ks_rows.append(krow)
    pending_ks = [
        k for k in ks_rows
        if k.get("acknowledged") is not True
        and not k.get("acknowledged_at")
        and str(k.get("status") or "").strip().lower() not in ("acknowledged", "opened", "dismissed", "archived")
        and (k.get("title_cn") or k.get("title"))
    ]
    if pending_ks:
        latest_k = pending_ks[-1]
        k_title = _one_line(latest_k.get("title_cn") or latest_k.get("title"), 20)
        k_occ = _one_line(latest_k.get("occasion_label_cn") or latest_k.get("occasion_kind"), 10)
        if k_title:
            occ_tag = f"({k_occ})" if k_occ else ""
            anchors.append(f"特别日子留念待收{occ_tag}:「{k_title}」")

    if isinstance(plans_doc, Mapping):
        plans = plans_doc.get("plans")
        if isinstance(plans, list):
            active_p = [
                _one_line(p.get("title"), 18)
                for p in plans
                if isinstance(p, Mapping)
                and str(p.get("status") or "proposed").lower() not in ("dropped", "cancelled")
                and p.get("title")
            ]
            if active_p:
                anchors.append("待定小约定:「" + "」「".join(active_p[:2]) + "」")

    if not anchors:
        return None
    return "- 居家与长程微锚点：" + "；".join(anchors)


_SUBJ_TIME_MAP = {
    "FLOW": "流",
    "STILLNESS": "滞",
    "STAGNANT": "滞",
    "WEAVE": "织",
    "流": "流",
    "滞": "滞",
    "织": "织",
}


_RE_BRIDGE_ISO_DT = re.compile(
    r"\b\d{4}[-/]\d{1,2}[-/]\d{1,2}[T\s]\d{1,2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?\b"
)
_RE_BRIDGE_ISO_DATE = re.compile(r"\b\d{4}[-/]\d{1,2}[-/]\d{1,2}\b")
_RE_BRIDGE_ZH_EXACT_DATE = re.compile(r"(?:\d{2,4}年)?\d{1,2}月\d{1,2}[日号]")
_RE_BRIDGE_CLOCK_TIME = re.compile(
    r"(?:(?<![\d.])\d{1,2}:\d{2}(?::\d{2})?(?:\s*(?:AM|PM|am|pm))?(?!\d)"
    r"|(?:凌晨|早上|上午|中午|下午|傍晚|晚上|夜里)?\d{1,2}[点时](?:\d{1,2}分|半|整|一刻|三刻)?)"
)
_RE_BRIDGE_QUOTES = re.compile(
    r'(?:"[^"\n]{1,400}"|“[^”\n]{1,400}”|「[^」\n]{1,400}」|『[^』\n]{1,400}』|«[^»\n]{1,400}»)'
)


def _scrub_bridge_fuzzy_recall_text(text: str, *, keep_gist_only: bool = False) -> str:
    """Deterministic scrubber delegating to v02_recall_projection._scrub_spontaneous_fuzzy_text."""
    raw = str(text or "").strip()
    if not raw:
        return ""
    already_wrapped = raw.startswith(("隐约记得", "大概记得", "大约在"))
    eff_gist_only = bool(keep_gist_only and not already_wrapped)
    try:
        try:
            from components.life.scripts import v02_recall_projection as _rp_mod
        except ImportError:
            import v02_recall_projection as _rp_mod  # type: ignore[no-redef]
        scrub_fn = getattr(_rp_mod, "_scrub_spontaneous_fuzzy_text", None)
        if callable(scrub_fn):
            return str(scrub_fn(raw, keep_gist_only=eff_gist_only))
    except Exception:
        pass
    cleaned = _RE_BRIDGE_QUOTES.sub(" ", raw)
    cleaned = _RE_BRIDGE_ISO_DT.sub(" ", cleaned)
    cleaned = _RE_BRIDGE_ISO_DATE.sub(" ", cleaned)
    cleaned = _RE_BRIDGE_ZH_EXACT_DATE.sub(" ", cleaned)
    cleaned = _RE_BRIDGE_CLOCK_TIME.sub(" ", cleaned)
    for qch in ('"', "“", "”", "「", "」", "『", "』", "«", "»"):
        cleaned = cleaned.replace(qch, " ")
    cleaned = " ".join(cleaned.split()).strip(" ,，.。;；:：、-—~")
    if eff_gist_only and cleaned:
        return f"隐约记得有过与{cleaned[:48]}相关的大致印象（具体日期与原话已记不清）"
    return cleaned


def _bridge_fuzzy_period_label(occurred_dt: datetime) -> str:
    local_day = occurred_dt.astimezone(timezone(timedelta(hours=8))).date()
    part_of_month = (
        "上旬" if local_day.day <= 10 else ("中旬" if local_day.day <= 20 else "下旬")
    )
    return f"{local_day.year}年{local_day.month}月{part_of_month}前后"


def _recall_item_matches_archive_window(
    item: Mapping[str, Any],
    *,
    consulted_archive_refs: Sequence[str],
    consulted_archive_topics: Sequence[str],
) -> bool:
    refs_low = {str(r).strip().lower() for r in (consulted_archive_refs or ()) if str(r).strip()}
    topics_low = [str(t).strip().lower() for t in (consulted_archive_topics or ()) if str(t).strip()]
    if not refs_low and not topics_low:
        return False
    id_cands = {
        str(item.get(k) or "").strip().lower()
        for k in ("memory_id", "id", "episode_key", "archive_ref", "keepsake_ref", "source_ref")
        if str(item.get(k) or "").strip()
    }
    raw_srefs = item.get("source_refs")
    if isinstance(raw_srefs, Sequence) and not isinstance(raw_srefs, (str, bytes)):
        for elem in raw_srefs:
            if isinstance(elem, str) and elem.strip():
                id_cands.add(elem.strip().lower())
    if refs_low and (id_cands & refs_low):
        return True
    date_txt = str(item.get("exact_date") or item.get("occurred_at") or item.get("created_at") or "").strip().lower()
    if refs_low and date_txt:
        for r_tok in refs_low:
            if len(r_tok) >= 4 and r_tok in date_txt:
                return True
    haystack = " ".join(
        str(item.get(k) or "").strip().lower()
        for k in ("topic", "title", "exact_detail", "projected_text", "gist_summary", "content")
        if str(item.get(k) or "").strip()
    )
    for t_kw in topics_low:
        if len(t_kw) >= 2 and t_kw in haystack:
            return True
    return False


def _format_v02_v03_epistemic_and_clock_micro(
    *,
    v03_clock: Optional[Mapping[str, Any]],
    life_dwell: Optional[Mapping[str, Any]],
    v03_ecology: Optional[Mapping[str, Any]],
    autonomy_doc: Optional[Mapping[str, Any]],
    common_ground_doc: Optional[Mapping[str, Any]],
    recall_doc: Optional[Mapping[str, Any]],
    multiday_exact_recalls: Optional[Sequence[Mapping[str, Any]]] = None,
    now_dt: Optional[datetime] = None,
    consulted_archive_refs: Sequence[str] = (),
    consulted_archive_topics: Sequence[str] = (),
    archive_source_cn: str = "旧手账",
) -> Optional[str]:
    """Concise 1-sentence micro-summaries for subjective clock/dwell, SENT_PENDING_ACK!=READ, and PENDING_CLARIFICATION."""
    cues: list[str] = []

    # A recovery receipt describes the environment, not remembered offline activity.
    recovery_summary = _settled_offline_recovery_summary(v03_clock)
    if recovery_summary:
        cues.append(
            "最近一次离线恢复（环境结算记录，不代表角色亲历或记得停机期间；活动停在断点）："
            + recovery_summary
        )

    # 1. Subjective time sense (流/滞/织) or life_dwell host-gap return breathing
    subj_lbl = ""
    if isinstance(v03_clock, Mapping):
        sc = v03_clock.get("subjective_clock") if isinstance(v03_clock.get("subjective_clock"), Mapping) else v03_clock
        raw_m = str(sc.get("subjective_time_mode") or sc.get("mode") or sc.get("tempo") or "").strip().upper()
        subj_lbl = _SUBJ_TIME_MAP.get(raw_m, "")
        idle_blk = v03_clock.get("meaningless_idle") if isinstance(v03_clock.get("meaningless_idle"), Mapping) else {}
        if not subj_lbl and idle_blk.get("active") is True:
            subj_lbl = "滞"
    recent_return = False
    if isinstance(life_dwell, Mapping):
        if not subj_lbl:
            st_obj = life_dwell.get("subjective_time") if isinstance(life_dwell.get("subjective_time"), Mapping) else {}
            raw_dm = str(
                st_obj.get("mode")
                or st_obj.get("label_zh")
                or life_dwell.get("subjective_time_mode")
                or life_dwell.get("subjective_time_label")
                or ""
            ).strip().upper()
            subj_lbl = _SUBJ_TIME_MAP.get(raw_dm, "")
        gaps = life_dwell.get("host_gaps")
        if isinstance(gaps, list) and gaps and not recovery_summary:
            recent_return = True
    if subj_lbl and recent_return:
        cues.append(f"主观时间感「{subj_lbl}」，刚从离线间隙回到在线，呼吸自然衔接")
    elif subj_lbl:
        cues.append(f"主观时间感处于「{subj_lbl}」")
    elif recent_return:
        cues.append("刚从主机离线间隙回到在线，自然衔接当下呼吸感，不假装一直在线")

    # 2. Proactive outbound SENT_PENDING_ACK != READ honesty guard
    has_unread_outbound = False
    if isinstance(v03_ecology, Mapping):
        rb = v03_ecology.get("reality_bridge") if isinstance(v03_ecology.get("reality_bridge"), Mapping) else v03_ecology
        og = rb.get("outbound_gate") if isinstance(rb.get("outbound_gate"), Mapping) else rb
        for key_cand in ("outbound_records", "records", "proactive_outbound", "pending_outbound"):
            raw_recs = og.get(key_cand) if key_cand in og else v03_ecology.get(key_cand)
            rec_iter = (
                list(raw_recs.values())
                if isinstance(raw_recs, Mapping)
                else (raw_recs if isinstance(raw_recs, list) else [])
            )
            for ob in rec_iter:
                if not isinstance(ob, Mapping):
                    continue
                st = str(ob.get("status") or ob.get("delivery_state") or ob.get("ack_state") or "").strip().upper()
                if st in ("SENT_PENDING_ACK", "SENT", "DELIVERED", "PENDING_ACK") and not ob.get("read_at"):
                    has_unread_outbound = True
                    break
            if has_unread_outbound:
                break
    if not has_unread_outbound and isinstance(autonomy_doc, Mapping):
        for key_cand in ("outbound_messages", "pending_messages", "async_queue"):
            q_list = autonomy_doc.get(key_cand)
            if isinstance(q_list, list):
                for ob in q_list:
                    if isinstance(ob, Mapping):
                        st = str(ob.get("status") or ob.get("delivery_state") or "").strip().upper()
                        if st in ("SENT_PENDING_ACK", "SENT", "DELIVERED") and not ob.get("read_at"):
                            has_unread_outbound = True
                            break
    if not has_unread_outbound and isinstance(common_ground_doc, Mapping):
        for it in (common_ground_doc.get("items") or []):
            if isinstance(it, Mapping):
                ds = str(it.get("delivery_state") or "").strip().upper()
                if ds in ("SENT", "DELIVERED", "SENT_PENDING_ACK"):
                    has_unread_outbound = True
                    break
    if has_unread_outbound:
        cues.append("已留话但未确认对方是否看到（SENT_PENDING_ACK≠READ），切勿质问或预设对方已读")

    # 3. v02_common_ground PENDING_CLARIFICATION (e.g. unseen object move)
    if isinstance(common_ground_doc, Mapping):
        raw_cg_items = common_ground_doc.get("items")
        cg_iter = (
            list(raw_cg_items.values())
            if isinstance(raw_cg_items, Mapping)
            else (raw_cg_items if isinstance(raw_cg_items, list) else [])
        )
        pending_items: list[str] = []
        for it in cg_iter:
            if isinstance(it, Mapping) and str(it.get("ground_status") or "") == "PENDING_CLARIFICATION":
                lbl = _one_line(it.get("topic") or it.get("object_id") or it.get("summary"), 24)
                if lbl:
                    pending_items.append(lbl)
        if not pending_items:
            for pq in (common_ground_doc.get("pending_partner_questions") or []):
                if isinstance(pq, Mapping):
                    lbl = _one_line(pq.get("object_id") or pq.get("item_id") or pq.get("topic"), 24)
                    if lbl:
                        pending_items.append(lbl)
        if pending_items:
            cues.append(
                f"共同认知待确认（{pending_items[0]}）：看到物件位置变了或不在原位可自然确认一句，不脑补全知"
            )

    # 4a. Day 2-14 EXACT multi-day lived episodes (excluding already-shown today traces)
    if multiday_exact_recalls:
        exact_bits: list[str] = []
        for rec in multiday_exact_recalls[:3]:
            if not isinstance(rec, Mapping):
                continue
            raw_date = str(rec.get("exact_date") or rec.get("occurred_at") or "").strip()
            mmdd = raw_date[5:10] if len(raw_date) >= 10 and raw_date[4] == "-" else ""
            raw_sum = _one_line_clean(rec.get("summary") or rec.get("topic"), 32)
            if not raw_sum:
                continue
            bit = f"{mmdd} {raw_sum}" if mmdd and mmdd not in raw_sum else raw_sum
            if bit not in exact_bits:
                exact_bits.append(bit)
        if exact_bits:
            cues.append("近几日亲历记忆：" + "；".join(exact_bits[:3]))

    # 4. v02_recall_projection two-stage >14d fuzzy RANGE/GIST cues, archive-consult unlock & tombstone boundary
    if isinstance(recall_doc, Mapping):
        cc = recall_doc.get("clarity_counts") if isinstance(recall_doc.get("clarity_counts"), Mapping) else {}
        fuzzy_snippets: list[str] = []
        archive_snippets: list[str] = []
        raw_items_pool: list[Mapping[str, Any]] = []
        for pool_key in ("direct_recall_items", "surfaceable_memories", "items"):
            raw_pool = recall_doc.get(pool_key)
            if isinstance(raw_pool, list):
                raw_items_pool.extend(r for r in raw_pool if isinstance(r, Mapping))
                if raw_items_pool:
                    break
        if not raw_items_pool and isinstance(recall_doc.get("memories"), Mapping):
            for mem_k, mem_v in sorted(recall_doc["memories"].items()):
                if isinstance(mem_v, Mapping):
                    row_copy = dict(mem_v)
                    row_copy.setdefault("memory_id", str(mem_k))
                    raw_items_pool.append(row_copy)

        eff_now_dt = now_dt or datetime.now(tz=timezone.utc)
        eff_now_iso = eff_now_dt.isoformat()
        clean_src_cn = _one_line(archive_source_cn or "旧手账", 12) or "旧手账"
        has_window_query = bool(
            any(str(r).strip() for r in (consulted_archive_refs or ()))
            or any(str(t).strip() for t in (consulted_archive_topics or ()))
        )
        rp_project_fn = None
        try:
            try:
                from components.life.scripts import v02_recall_projection as _rp_item_mod
            except ImportError:
                import v02_recall_projection as _rp_item_mod  # type: ignore[no-redef]
            rp_project_fn = getattr(_rp_item_mod, "project_memory_item", None)
        except Exception:
            rp_project_fn = None

        for item in raw_items_pool:
            if (
                item.get("deleted")
                or item.get("tombstoned")
                or item.get("governance_blocked")
                or item.get("active_fade")
                or str(item.get("decay_mode") or "").strip().upper() in ("ACTIVE_FADE", "GOVERNANCE_TOMBSTONE")
            ):
                continue
            lvl = str(item.get("clarity") or item.get("clarity_level") or item.get("level") or "").strip().upper()
            if lvl == "UNAVAILABLE":
                continue

            occ_dt = _parse_iso(
                item.get("occurred_at")
                or item.get("exact_date")
                or item.get("created_at")
                or item.get("valid_from")
            )
            raw_elapsed = item.get("elapsed_days")
            if isinstance(raw_elapsed, (int, float)) and not isinstance(raw_elapsed, bool):
                elapsed_days: Optional[float] = float(raw_elapsed)
            elif occ_dt is not None:
                elapsed_days = max(0.0, (eff_now_dt - occ_dt).total_seconds() / 86400.0)
            else:
                elapsed_days = None

            item_pre_checked = bool(
                item.get("reconstructed_from_archive") is True
                or str(item.get("attribution_mode") or "").strip().upper() == "CHECKED_RECORD_NOT_SPONTANEOUS_MEMORY"
            )
            item_window_hit = (
                _recall_item_matches_archive_window(
                    item,
                    consulted_archive_refs=consulted_archive_refs,
                    consulted_archive_topics=consulted_archive_topics,
                )
                if has_window_query
                else False
            )
            is_archive_unlocked = item_window_hit or (item_pre_checked and not has_window_query)

            if is_archive_unlocked and (elapsed_days is None or elapsed_days > 14.0 or item_pre_checked):
                prov_cn = _one_line(item.get("archive_provenance_cn"), 18) or f"刚翻过{clean_src_cn}"
                if not prov_cn.startswith("刚翻过"):
                    prov_cn = f"刚翻过{clean_src_cn}"
                raw_exact = str(
                    item.get("projected_text")
                    or item.get("exact_detail")
                    or item.get("content")
                    or item.get("gist_summary")
                    or item.get("topic")
                    or ""
                ).strip()
                if raw_exact:
                    if raw_exact.startswith("[刚翻过") or raw_exact.startswith("刚翻过"):
                        arch_snip = _one_line_clean(raw_exact, 54)
                    else:
                        arch_snip = _one_line_clean(f"[{prov_cn}] {raw_exact}", 54)
                    if arch_snip and arch_snip not in archive_snippets and len(archive_snippets) < 2:
                        archive_snippets.append(arch_snip)
                continue

            # Spontaneous recall without archive consult: <=14d EXACT belongs to multiday_exact_recalls;
            # any >14d memory MUST be downgraded to fuzzy RANGE/GIST with exact dates/quotes scrubbed.
            if elapsed_days is not None and elapsed_days <= 14.0 and lvl in ("EXACT", ""):
                continue
            if lvl == "EXACT" and elapsed_days is None:
                continue

            projected_view: Mapping[str, Any] = item
            if callable(rp_project_fn) and (
                lvl not in ("RANGE", "GIST")
                or (not item.get("projected_text") and occ_dt is not None)
            ):
                try:
                    proj_cand = rp_project_fn(item, now_iso=eff_now_iso, consulted_archive=False)
                    if isinstance(proj_cand, Mapping):
                        projected_view = proj_cand
                        lvl = str(projected_view.get("clarity") or lvl).strip().upper()
                except Exception:
                    projected_view = item

            if lvl not in ("RANGE", "GIST"):
                if elapsed_days is not None and elapsed_days > 14.0:
                    lvl = "RANGE" if elapsed_days <= 365.0 else "GIST"
                else:
                    continue

            raw_candidate = str(
                projected_view.get("projected_text")
                or projected_view.get("gist_summary")
                or item.get("gist_summary")
                or item.get("exact_detail")
                or item.get("topic")
                or ""
            ).strip()
            scrubbed = _scrub_bridge_fuzzy_recall_text(
                raw_candidate,
                keep_gist_only=(lvl == "GIST"),
            )
            if lvl == "RANGE" and scrubbed and not any(
                tok in scrubbed for tok in ("大约在", "大概记得", "上旬", "中旬", "下旬")
            ):
                fdr = projected_view.get("fuzzy_date_range") or item.get("fuzzy_date_range")
                p_lbl = (
                    str(fdr.get("period_label") or "").strip()
                    if isinstance(fdr, Mapping)
                    else ""
                )
                if not p_lbl and occ_dt is not None:
                    p_lbl = _bridge_fuzzy_period_label(occ_dt)
                if p_lbl:
                    scrubbed = f"大约在{p_lbl}：{scrubbed}"

            snippet = _one_line_clean(scrubbed, 42)
            if snippet and snippet not in fuzzy_snippets and len(fuzzy_snippets) < 2:
                fuzzy_snippets.append(snippet)
            if len(fuzzy_snippets) >= 2 and len(archive_snippets) >= 2:
                break

        if archive_snippets:
            cues.append("查档核对记忆：" + "；".join(archive_snippets[:2]))
        if fuzzy_snippets:
            cues.append(
                "久远日常记忆（大概印象，不伪造逐字原话）：" + "；".join(fuzzy_snippets[:2])
            )
        elif not archive_snippets and (int(cc.get("GIST") or 0) > 0 or int(cc.get("RANGE") or 0) > 0):
            cues.append("久远日常记忆以大概印象与区间回忆为准，不伪造逐字原话")
        ts_cnt = int(cc.get("TOMBSTONED") or recall_doc.get("tombstone_count") or 0)
        if ts_cnt == 0:
            raw_ts = recall_doc.get("tombstones") or recall_doc.get("tombstone_ledger")
            if isinstance(raw_ts, (Mapping, list)):
                ts_cnt = len(raw_ts)
        if ts_cnt > 0:
            cues.append(f"遗忘墓碑水位({ts_cnt}条已撤回/抹除)：严禁脑补或重提已墓碑化事项")

    # 5. §10.E 错过时刻事后补材料待重接提示（仅 MATERIAL_SUPPLIED）
    if isinstance(common_ground_doc, Mapping):
        raw_missed = common_ground_doc.get("missed_moment_reconnections")
        missed_iter = (
            list(raw_missed.values())
            if isinstance(raw_missed, Mapping)
            else (raw_missed if isinstance(raw_missed, list) else [])
        )
        for mm in missed_iter:
            if not isinstance(mm, Mapping):
                continue
            if str(mm.get("status") or "").strip().upper() == "MATERIAL_SUPPLIED":
                m_lbl = _one_line(mm.get("topic") or mm.get("summary_cn") or mm.get("moment_id"), 22)
                if m_lbl:
                    cues.append(f"错过时刻补材料待接续({m_lbl})：补见仍保留“当时不在场”的真实感")
                    break

    if not cues:
        return None
    return "- 时间呼吸与认知诚实微摘要：" + "；".join(cues)


def _mask_common_ground_for_context(
    doc: Optional[Mapping[str, Any]],
    *,
    include_private: bool,
) -> Optional[dict[str, Any]]:
    """Pass partner-safe common ground (e.g. ``PENDING_CLARIFICATION``) while masking ``PRIVATE_UNSHARED`` when ``include_private=False``."""
    if not isinstance(doc, Mapping):
        return None
    raw_items = doc.get("items")
    items_list = (
        [dict(v) for v in raw_items.values() if isinstance(v, Mapping)]
        if isinstance(raw_items, Mapping)
        else ([dict(v) for v in raw_items if isinstance(v, Mapping)] if isinstance(raw_items, list) else [])
    )
    if include_private:
        out = dict(doc)
        out["items"] = items_list
        return out

    safe_items: list[dict[str, Any]] = []
    for item in items_list:
        g_status = str(item.get("ground_status") or "").strip().upper()
        vis = str(item.get("visibility") or "").strip().lower()
        if g_status == "PRIVATE_UNSHARED" or item.get("shared") is False or vis in (
            "private",
            "private_unshared",
            "her_private",
            "subject_private",
        ):
            continue
        masked_item = {
            k: v
            for k, v in item.items()
            if k not in ("private_note", "private_body", "subject_private_note", "raw_private_detail")
        }
        safe_items.append(masked_item)

    safe_questions = [
        {
            k: v
            for k, v in pq.items()
            if k not in ("private_note", "private_body", "subject_private_note")
        }
        for pq in (doc.get("pending_partner_questions") or [])
        if isinstance(pq, Mapping)
    ]
    raw_missed = doc.get("missed_moment_reconnections")
    missed_iter = (
        list(raw_missed.values())
        if isinstance(raw_missed, Mapping)
        else (raw_missed if isinstance(raw_missed, list) else [])
    )
    safe_missed = [
        {
            k: v
            for k, v in mm.items()
            if k not in ("private_note", "private_body", "subject_private_note")
        }
        for mm in missed_iter
        if isinstance(mm, Mapping) and mm.get("shared") is not False
    ]
    return {
        "schema": doc.get("schema"),
        "perspective": "partner",
        "items": safe_items,
        "pending_partner_questions": safe_questions,
        "missed_moment_reconnections": safe_missed,
    }


def _mask_recall_for_context(
    doc: Optional[Mapping[str, Any]],
    *,
    include_private: bool,
) -> Optional[dict[str, Any]]:
    """Pass ``clarity_counts`` and tombstone counts while masking private memory texts when ``include_private=False``."""
    if not isinstance(doc, Mapping):
        return None
    cc_raw = doc.get("clarity_counts")
    cc: dict[str, int] = {}
    if isinstance(cc_raw, Mapping):
        for k, v in cc_raw.items():
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                cc[str(k).upper()] = int(v)
    if not cc and isinstance(doc.get("memories"), Mapping):
        for mem in doc["memories"].values():
            if isinstance(mem, Mapping):
                lvl = str(mem.get("clarity_level") or mem.get("level") or "").strip().upper()
                if lvl:
                    cc[lvl] = cc.get(lvl, 0) + 1
    ts_a = doc.get("tombstones")
    ts_b = doc.get("tombstone_ledger")
    len_a = len(ts_a) if isinstance(ts_a, (Mapping, list)) else 0
    len_b = len(ts_b) if isinstance(ts_b, (Mapping, list)) else 0
    explicit_ts = doc.get("tombstone_count")
    len_c = int(explicit_ts) if isinstance(explicit_ts, (int, float)) and not isinstance(explicit_ts, bool) else 0
    ts_count = max(len_a, len_b, len_c, int(cc.get("TOMBSTONED") or 0))
    if ts_count > 0:
        cc["TOMBSTONED"] = max(int(cc.get("TOMBSTONED") or 0), ts_count)

    if include_private:
        out = dict(doc)
        out["clarity_counts"] = cc
        out["tombstone_count"] = ts_count
        return out

    # Strip all raw episodic memory texts/items when ad_inc_priv is False; retain only counts & tombstone count
    return {
        "schema": doc.get("schema"),
        "perspective": "partner",
        "clarity_counts": cc,
        "tombstone_count": ts_count,
    }


_DESIRE_DOMAIN_ZH: dict[str, str] = {
    "food_drink": "饮食",
    "food": "饮食",
    "drink": "茶饮",
    "reading": "阅读",
    "outing": "散步",
    "walk": "散步",
    "rest": "歇息",
    "comfort": "体感",
    "craft": "手作",
    "creative": "创作",
    "curio": "小物",
    "companionship": "相伴",
    "room": "居家",
}


def _format_everyday_desires_micro(
    desires_doc: Optional[Mapping[str, Any]],
    *,
    now_dt: datetime,
    skip_desire_texts: Optional[Sequence[str]] = None,
) -> Optional[str]:
    """Compact zero-write partner-safe summary for ``phone/everyday_desires.json``."""
    if not isinstance(desires_doc, Mapping):
        return None

    candidates: list[Mapping[str, Any]] = []
    for key in ("active_desires", "desires", "items", "entries", "current_desires"):
        raw = desires_doc.get(key)
        if isinstance(raw, Mapping):
            candidates.extend(v for v in raw.values() if isinstance(v, Mapping))
            break
        if isinstance(raw, list):
            candidates.extend(v for v in raw if isinstance(v, Mapping))
            break

    picked: list[str] = []
    skipped_duplicate = False
    for row in candidates:
        domain = str(row.get("domain") or row.get("category") or "").strip().lower()
        if "intimacy" in domain or "adult" in domain:
            continue
        status = str(row.get("status") or row.get("state") or "active").strip().lower()
        if status in ("faded", "released", "fulfilled", "satisfied", "dropped", "expired", "archived", "tombstoned", "inactive"):
            continue
        vis = str(row.get("channel_visibility") or row.get("visibility") or "").strip().lower()
        if (
            row.get("private") is True
            or row.get("is_private") is True
            or row.get("shared") is False
            or vis in ("subject_private", "her_private", "private", "private_unshared", "private_intimate", "solo")
        ):
            continue
        intensity = row.get("current_intensity", row.get("intensity"))
        if isinstance(intensity, (int, float)) and not isinstance(intensity, bool):
            val = float(intensity)
            half_life = row.get("half_life_hours")
            anchor_dt = _parse_iso(row.get("updated_at") or row.get("created_at"))
            if (
                "current_intensity" not in row
                and isinstance(half_life, (int, float))
                and float(half_life) > 0
                and anchor_dt is not None
            ):
                hrs = max(0.0, (now_dt - anchor_dt).total_seconds() / 3600.0)
                val = val * (0.5 ** (hrs / float(half_life)))
            if val < 0.12:
                continue

        raw_label = (
            row.get("summary_zh")
            or row.get("title_zh")
            or row.get("title")
            or row.get("label")
            or row.get("summary")
            or row.get("desire_text")
            or row.get("wish")
            or row.get("description")
            or row.get("text")
        )
        if _desire_matches_surfaced(str(raw_label or ""), skip_desire_texts):
            skipped_duplicate = True
            continue
        label = _one_line_clean(raw_label, 28)
        if not label:
            continue
        dom_zh = _DESIRE_DOMAIN_ZH.get(domain, "")
        item_txt = f"{label}({dom_zh})" if dom_zh else label
        if item_txt not in picked:
            picked.append(item_txt)
        if len(picked) >= 3:
            break

    if not picked and not skipped_duplicate:
        raw_fallback = desires_doc.get("partner_safe_summary") or desires_doc.get("active_summary")
        if not _desire_matches_surfaced(str(raw_fallback or ""), skip_desire_texts):
            fallback_summary = _one_line_clean(raw_fallback, 54)
            if fallback_summary:
                picked.append(fallback_summary)

    if not picked:
        return None
    return _truncate_section(
        "- 当下日常小心愿：" + "、".join(picked) + "（自然心意·可顺势提及或放下）",
        140,
    )


def _format_high_priority_interactive(
    *,
    v03_ecology: Optional[Mapping[str, Any]],
    v03_social: Optional[Mapping[str, Any]],
    v04_ep: Optional[Mapping[str, Any]],
    window_keepsakes: Optional[Mapping[str, Any]] = None,
    include_private: bool = True,
    now_dt: Optional[datetime] = None,
) -> Optional[str]:
    """Tier-3 interactive moments: active temporary_game, pending partner_stipend_escrow, recovery_supports, pending item gift, matured slow-letter draft."""
    moment = now_dt or datetime.now(tz=timezone.utc)
    cues: list[str] = []

    # 1. Active temporary_game (never truncated off by v04 bits[:5]; respect 15m expires_at offline)
    if isinstance(v04_ep, Mapping):
        tg = v04_ep.get("temporary_game") if isinstance(v04_ep.get("temporary_game"), Mapping) else {}
        tg_st = str(tg.get("status") or tg.get("state") or "").strip().lower()
        tg_active = tg.get("active") is True or tg_st in ("active", "playing", "running")
        if tg_active and tg.get("expires_at"):
            tg_exp = _parse_iso(tg.get("expires_at"))
            if tg_exp is not None and moment >= tg_exp:
                tg_active = False
        if tg_active:
            g_kind = _one_line(tg.get("game_kind") or tg.get("mode") or tg.get("rule_summary") or tg.get("rule") or tg.get("title") or "十分钟小游戏", 20)
            prop_lbl = _one_line(tg.get("prop_label"), 18)
            rule_txt = _one_line(tg.get("rule_summary") or tg.get("rule"), 24)
            turns = tg.get("turns") if isinstance(tg.get("turns"), list) else []
            turn_snippets: list[str] = []
            for tr in turns[-2:]:
                if isinstance(tr, Mapping):
                    side = _one_line(tr.get("actor_side") or tr.get("actor") or tr.get("speaker"), 10)
                    txt = _one_line(tr.get("turn_text") or tr.get("text") or tr.get("content") or tr.get("move"), 24)
                    if txt:
                        turn_snippets.append(f"{side}:{txt}" if side else txt)
                elif isinstance(tr, str) and tr.strip():
                    turn_snippets.append(_one_line(tr, 24))
            desc = f"临时小游戏进行中:{g_kind}"
            if prop_lbl:
                desc += f"(道具:{prop_lbl})"
            if rule_txt and rule_txt != g_kind:
                desc += f"[规则:{rule_txt}]"
            if turn_snippets:
                desc += "，最近回合:" + " / ".join(turn_snippets)
            cues.append(desc)

    # 2. Pending partner_stipend_escrow (check both v03_ecology and v03_social)
    escrow_candidates: list[Mapping[str, Any]] = []
    for src in (v03_ecology, v03_social):
        if not isinstance(src, Mapping):
            continue
        econ = src.get("economy") if isinstance(src.get("economy"), Mapping) else src
        for k in ("partner_stipend_escrow", "stipend_escrow"):
            raw_esc = econ.get(k) if k in econ else src.get(k)
            if isinstance(raw_esc, Mapping):
                for v in raw_esc.values():
                    if isinstance(v, Mapping):
                        escrow_candidates.append(v)
            elif isinstance(raw_esc, list):
                for v in raw_esc:
                    if isinstance(v, Mapping):
                        escrow_candidates.append(v)
    for esc in escrow_candidates:
        est = str(esc.get("effective_status") or esc.get("status") or "PENDING_ESCROW").strip().upper()
        if est in ("PENDING_ESCROW", "PENDING", "WAITING", "OFFERED"):
            amt_c = esc.get("amount_cents")
            if isinstance(amt_c, (int, float)) and not isinstance(amt_c, bool) and amt_c > 0:
                amt_str = f"¥{amt_c / 100:.0f}" if amt_c % 100 == 0 else f"¥{amt_c / 100:.2f}"
            else:
                amt_str = _one_line(esc.get("amount") or "零花钱", 14)
            note = _one_line(esc.get("note") or esc.get("message") or esc.get("label"), 22)
            cues.append(f"待回应伴侣零花钱托管:{amt_str}" + (f"({note})" if note else ""))
            break

    # 3. Illness recovery_supports (warm water, fever patch, etc. from partner)
    support_items: list[str] = []
    for src in (v03_ecology, v03_social):
        if not isinstance(src, Mapping):
            continue
        ill = src.get("illness") if isinstance(src.get("illness"), Mapping) else src
        sup_raw = ill.get("recovery_supports") if "recovery_supports" in ill else src.get("recovery_supports")
        if isinstance(sup_raw, list):
            for sp in sup_raw[-2:]:
                if isinstance(sp, Mapping):
                    lbl = _one_line(
                        sp.get("label")
                        or sp.get("item")
                        or sp.get("support_kind")
                        or sp.get("kind")
                        or sp.get("summary")
                        or sp.get("note"),
                        20,
                    )
                    if lbl and lbl not in support_items:
                        support_items.append(lbl)
                elif isinstance(sp, str) and sp.strip():
                    lbl = _one_line(sp, 20)
                    if lbl and lbl not in support_items:
                        support_items.append(lbl)
    if support_items:
        cues.append("生病照料支持:" + "、".join(support_items[:2]))

    # 4. GAP-05 pending non-expired partner item gift (zero burden, accept or decline freely)
    if isinstance(v03_ecology, Mapping):
        econ_g = v03_ecology.get("economy") if isinstance(v03_ecology.get("economy"), Mapping) else v03_ecology
        raw_gifts = econ_g.get("item_gift_escrow") if "item_gift_escrow" in econ_g else v03_ecology.get("item_gift_escrow")
        gift_rows: list[tuple[str, str, Mapping[str, Any]]] = []
        if isinstance(raw_gifts, Mapping):
            for gid, g_row in raw_gifts.items():
                if isinstance(g_row, Mapping):
                    gift_rows.append((str(g_row.get("offered_at") or ""), str(g_row.get("gift_id") or gid or ""), g_row))
        elif isinstance(raw_gifts, list):
            for g_row in raw_gifts:
                if isinstance(g_row, Mapping):
                    gift_rows.append((str(g_row.get("offered_at") or ""), str(g_row.get("gift_id") or ""), g_row))
        gift_rows.sort(key=lambda item: (item[0], item[1]), reverse=True)
        for _offered_at, _gid, g_row in gift_rows:
            g_status = str(g_row.get("effective_status") or g_row.get("status") or "").strip().upper()
            if g_status != "OFFERED":
                continue
            exp_dt = _parse_iso(g_row.get("expires_at"))
            if exp_dt is not None and moment >= exp_dt:
                continue
            g_lbl = _one_line(g_row.get("item_label_cn") or g_row.get("label_cn") or g_row.get("title") or "小礼物", 24)
            if g_lbl:
                cues.append(f"待决小礼物：「{g_lbl}」（可收可拒零负担）")
                break

    # 5. Ch.10 matured (>=72h) subject-authored slow-letter draft (NEVER inspect partner cooling drafts!)
    if (
        include_private
        and isinstance(window_keepsakes, Mapping)
        and window_keepsakes.get("perspective") != "partner"
    ):
        raw_drafts = (
            window_keepsakes.get("slow_letter_drafts")
            if isinstance(window_keepsakes.get("slow_letter_drafts"), list)
            else window_keepsakes.get("own_slow_letter_drafts")
        )
        if isinstance(raw_drafts, list):
            matured_drafts: list[tuple[str, str, str]] = []
            for dr in raw_drafts:
                if not isinstance(dr, Mapping):
                    continue
                if str(dr.get("author_side") or "").strip().lower() != "subject":
                    continue
                if str(dr.get("status") or "").strip().lower() != "cooling_draft":
                    continue
                cools_dt = _parse_iso(dr.get("cools_until"))
                if cools_dt is None or moment < cools_dt:
                    continue
                d_title = _one_line(dr.get("title") or "慢信", 24)
                if d_title:
                    matured_drafts.append((str(dr.get("cools_until") or ""), str(dr.get("draft_id") or ""), d_title))
            if matured_drafts:
                matured_drafts.sort(key=lambda item: (item[0], item[1]))
                cues.append(f"慢信草稿「{matured_drafts[0][2]}」已静置满72h可投递")

    if not cues:
        return None
    return "- 即时互动与待回应照料：" + "；".join(cues)


def _short_festival_traces(items: Any) -> str:
    """Compact, honest label for the physical traces a market leaves behind."""
    labels: list[str] = []
    if isinstance(items, list):
        for raw in items:
            text = str(raw or "")
            if "灯笼" in text:
                lbl = "纸灯笼串"
            elif "回收箱" in text:
                lbl = "回收箱"
            else:
                lbl = _one_line(text, 8)
            if lbl and lbl not in labels:
                labels.append(lbl)
            if len(labels) >= 2:
                break
    return "与".join(labels) if labels else "实物留痕"


_V04_WEATHER_ZH: dict[str, str] = {
    "clear": "晴朗",
    "sunny": "晴朗",
    "cloudy": "多云",
    "overcast": "阴天",
    "windy": "有风",
    "breezy_cool": "微风清凉",
    "cold_clear": "干冷晴朗",
    "drizzle": "细雨",
    "rain": "下雨",
    "shower": "阵雨",
    "heavy_rain": "大雨",
    "humid_plum_rain": "梅雨",
    "storm": "风雨",
    "sea_gale": "海风骤雨",
    "thunder_blackout": "雷雨",
    "fog": "大雾",
    "coastal_mist": "海雾",
    "snow": "下雪",
}
_V04_WIND_ZH: dict[str, str] = {
    "calm": "静风",
    "still": "静风",
    "weak": "微风",
    "light": "微风",
    "gentle": "微风",
    "breeze": "微风",
    "medium": "和风",
    "moderate": "和风",
    "strong": "大风",
    "brisk": "大风",
    "gale": "劲风",
    "gusty": "劲风",
}
_V04_GROUND_ZH: dict[str, str] = {
    "dry": "干爽",
    "damp": "微潮",
    "wet": "潮湿",
    "puddle": "有积水",
    "muddy": "泥泞",
    "snowy": "积雪",
    "icy": "结冰",
}
_V04_PLACE_ZH: dict[str, str] = {
    "home": "家中",
    "porch": "门廊",
    "yard": "院子",
    "street_corner": "街角",
    "bookstore": "旧书店",
    "riverside": "河边",
}
_V04_DRYING_STATE_ZH: dict[str, str] = {
    "dry": "已干",
    "dried": "已干",
    "sleeping_dry": "已干",
    "damp": "微潮",
    "slightly_damp": "微潮",
    "wet": "潮湿",
    "soaked": "湿透",
    "drying": "晾晒中",
    "hung": "晾晒中",
    "hanging": "晾晒中",
}
_V04_SHELF_HOLDER_ZH: dict[str, str] = {
    "shared_shelf": "共享架",
    "on_shelf": "共享架",
    "community_shared_shelf": "共享架",
    "shelf": "共享架",
    "available": "共享架",
    "subject": "手边",
    "self": "手边",
    "borrowed_by_subject": "手边",
    "partner": "伴侣处",
    "borrowed_by_partner": "伴侣处",
    "borrowed": "借出中",
    "home": "家中",
    "bookstore": "旧书店",
}
_V04_WEATHER_QUERY_WORDS: tuple[str, ...] = (
    "天气",
    "下雨",
    "下雪",
    "晴",
    "阴天",
    "刮风",
    "风大",
    "冷不冷",
    "热不热",
    "冷吗",
    "热吗",
    "几度",
    "气温",
    "温度",
    "带伞",
    "湿不湿",
    "外面",
    "外头",
    "冷",
    "热",
    "凉",
)


def _translate_v04_ground(raw: str) -> str:
    txt = str(raw or "").strip().lower()
    if not txt:
        return ""
    if ":" in txt:
        place_part, state_part = txt.split(":", 1)
        p_zh = _V04_PLACE_ZH.get(place_part.strip(), _one_line(place_part.strip(), 8))
        s_zh = _V04_GROUND_ZH.get(state_part.strip(), _one_line(state_part.strip(), 8))
        return f"{p_zh}{s_zh}" if p_zh and s_zh else (s_zh or p_zh)
    return _V04_GROUND_ZH.get(txt, _one_line(txt, 14))


def _extract_v04_temp_label(
    env_blk: Mapping[str, Any],
    *,
    now_dt: Optional[datetime],
    allow_seasonal_fallback: bool,
) -> tuple[str, bool]:
    """Return ``(temp_label_cn, is_explicit)`` using pure Chinese '度' (zero unicode.So)."""
    for key in ("temp_c", "temperature_c", "ambient_temp_c"):
        val = env_blk.get(key)
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            return f"{int(round(float(val)))}度", True
    eco = env_blk.get("season_ecology")
    if isinstance(eco, Mapping):
        val = eco.get("ambient_temp_base_c")
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            return f"{int(round(float(val)))}度", False
    if allow_seasonal_fallback and now_dt is not None:
        try:
            from components.world.scripts import v05_season_solar_pulse as _ssp
        except Exception:  # noqa: BLE001
            _ssp = None  # type: ignore[assignment]
        if _ssp is not None:
            try:
                raw_season = env_blk.get("season") if env_blk.get("updated_at") is not None or env_blk.get("season_explicit") is True else None
                pulse = _ssp.project_season_solar_pulse(
                    now_iso=now_dt,
                    explicit_season=_ssp.normalize_season(raw_season),
                )
                micro = pulse.get("microclimate") if isinstance(pulse.get("microclimate"), Mapping) else {}
                val = micro.get("ambient_temp_base_c")
                if isinstance(val, (int, float)) and not isinstance(val, bool):
                    return f"约{int(round(float(val)))}度", False
            except Exception:  # noqa: BLE001
                pass
    return "", False


_PRIVATE_OR_CASUAL_WRITING_MARKERS: tuple[str, ...] = (
    "个人故事",
    "写故事",
    "讲个故事",
    "写小说",
    "小说",
    "随笔",
    "散文",
    "写日记",
    "私密日记",
    "个人创作",
    "写首诗",
    "日常闲聊",
)
_WORLD_CLAIM_REPORTED_INTENT_WORDS: tuple[str, ...] = (
    "核实传闻",
    "传闻核实",
    "外部传闻",
    "核实消息",
    "求证传闻",
    "查证传闻",
    "核对传闻",
    "消息核实",
    "报道核实",
    "核实一下听说",
    "查证消息",
)
_WORK_NOTE_INTENT_WORDS: tuple[str, ...] = (
    "整理纪要",
    "会议纪要",
    "工作纪要",
    "工作笔记",
    "方案说明",
    "工作说明",
    "改稿",
    "修改稿件",
    "审稿",
    "先说结论",
    "汇报",
    "工作总结",
    "提纲",
)


def _infer_active_preference_scope(incoming_text: str, active_channel: str = "") -> str:
    """Ch.133 pure deterministic zero-LLM scope classifier for scoped_preferences.

    Casual chat, personal stories, novels, essays, and diaries default strictly to
    ``"casual_or_private"`` (zero scoped_preferences injected).  Only explicit work
    channel or clear work-note / draft-revision / briefing intent returns ``"work_note"``
    (or ``"world_claim_reported"`` for external rumor verification).
    """
    clean = strip_injected_turn_envelope(
        incoming_text if isinstance(incoming_text, str) else ""
    ).strip()
    ch = str(active_channel or "").strip().lower()

    if ch == "world_claim_reported":
        return "world_claim_reported"
    if ch in ("casual", "casual_chat", "private_story", "diary", "casual_or_private"):
        return "casual_or_private"

    if clean and any(kw in clean for kw in _WORLD_CLAIM_REPORTED_INTENT_WORDS):
        if ch not in ("work", "work_note") and any(
            mk in clean for mk in _PRIVATE_OR_CASUAL_WRITING_MARKERS
        ):
            return "casual_or_private"
        return "world_claim_reported"

    if ch in ("work", "work_note", "workbench", "workbench_collab"):
        return "work_note"

    if not clean:
        return "casual_or_private"
    if any(mk in clean for mk in _PRIVATE_OR_CASUAL_WRITING_MARKERS):
        return "casual_or_private"
    if any(kw in clean for kw in _WORK_NOTE_INTENT_WORDS):
        return "work_note"
    return "casual_or_private"


def _read_scoped_preferences_for_active_scope_zero_write(
    *,
    active_scope: str,
    day_root: Optional[Path],
    v04_ep: Optional[Mapping[str, Any]],
    blocked_ids: Optional[set[str]] = None,
    barrier: Optional[Mapping[str, Any]] = None,
) -> list[Mapping[str, Any]]:
    """Zero-write scoped_preferences reader gated by active scene scope and Forget Barrier."""
    if active_scope not in ("work_note", "world_claim_reported"):
        return []

    eff_barrier: Mapping[str, Any] = barrier if isinstance(barrier, Mapping) else {}
    if not eff_barrier and day_root is not None:
        try:
            from components.life.scripts import v02_representation_lease_forget as _rlf_sp
            loaded_b = _rlf_sp.load_unified_forget_barrier_readonly(day_root)
            if isinstance(loaded_b, Mapping):
                eff_barrier = loaded_b
            else:
                return []
        except Exception:
            return []
    if eff_barrier.get("fail_closed"):
        return []

    eff_blocked: set[str] = set(blocked_ids or ())
    if isinstance(eff_barrier.get("blocked_ids"), (set, frozenset, list, tuple)):
        eff_blocked.update(str(x).strip() for x in eff_barrier["blocked_ids"] if str(x).strip())
    barrier_on = bool(eff_blocked or eff_barrier.get("barrier_active"))

    allowed_scopes = (
        frozenset({"work_note", "work_revision", "partner_explanation"})
        if active_scope == "work_note"
        else frozenset({"world_claim_reported"})
    )

    raw_rows: list[Mapping[str, Any]] = []
    used_scene_reader = False
    if day_root is not None:
        epl_mod: Any = None
        try:
            from components.life.scripts import v04_elastic_play_learning as epl_mod  # type: ignore[no-redef]
        except Exception:
            try:
                import v04_elastic_play_learning as epl_mod  # type: ignore[no-redef]
            except Exception:
                epl_mod = None
        reader = (
            getattr(epl_mod, "read_scoped_preferences_for_scene_zero_write", None)
            if epl_mod is not None
            else None
        )
        if callable(reader):
            try:
                res = reader(day_root, active_scene_scope=active_scope)
                used_scene_reader = True
                if isinstance(res, list):
                    raw_rows.extend(r for r in res if isinstance(r, Mapping))
                if not raw_rows and active_scope == "work_note":
                    for compat_sc in ("work_revision", "partner_explanation"):
                        res_c = reader(day_root, active_scene_scope=compat_sc)
                        if isinstance(res_c, list):
                            raw_rows.extend(r for r in res_c if isinstance(r, Mapping))
            except Exception:
                used_scene_reader = False
                raw_rows = []

    has_disk_ep = bool(day_root is not None and (day_root / "phone" / "v04_elastic_play.json").is_file())
    if (not used_scene_reader or (not raw_rows and not has_disk_ep)) and isinstance(v04_ep, Mapping):
        prefs = v04_ep.get("scoped_preferences")
        if isinstance(prefs, Mapping):
            prefs = list(prefs.values())
        if isinstance(prefs, list):
            raw_rows.extend(r for r in prefs if isinstance(r, Mapping))

    matched: list[Mapping[str, Any]] = []
    for pr in raw_rows:
        if not isinstance(pr, Mapping):
            continue
        if str(pr.get("status") or "active").strip().lower() in (
            "revoked",
            "expired",
            "inactive",
            "deleted",
            "tombstoned",
        ):
            continue
        sc = str(pr.get("locked_scope") or pr.get("scope") or pr.get("domain") or "").strip().lower()
        if sc not in allowed_scopes:
            continue
        if barrier_on and _entry_hits_forget_barrier(pr, eff_blocked, barrier=eff_barrier):
            continue
        matched.append(pr)
    return matched


# Home ground is not an outing: standing at home/porch/yard stays silent so the
# Wave 8 calm-silence gate is preserved.
_V04_HOME_GROUND_PLACE_IDS = frozenset({"", "home", "porch", "yard"})


def _v04_place_label(v04_nb: Optional[Mapping[str, Any]], place_id: Any) -> str:
    """Read-only honest display label for one place id (never a whole places table).

    Prefers ``v04_nb["places"][pid]["name"]`` (tail after ``·`` so a long
    "步行街区 · 街角旧书店" reduces to "街角旧书店") and falls back to the raw
    place id when the neighborhood doc carries no name.  Touches no disk.
    """

    pid = str(place_id or "").strip()
    if not pid:
        return ""
    name: Any = None
    try:
        places = v04_nb.get("places") if isinstance(v04_nb, Mapping) else None
        row = places.get(pid) if isinstance(places, Mapping) else None
        if isinstance(row, Mapping):
            name = row.get("name")
    except Exception:  # noqa: BLE001 - a malformed doc must not raise into chat
        name = None
    label = _one_line(name, 24)
    if not label:
        return _one_line(pid, 18)
    if "·" in label:
        label = label.split("·")[-1].strip() or label
    return _one_line(label, 18)


def _v04_card_label(v04_nb: Optional[Mapping[str, Any]], card_id: str) -> str:
    """Read-only human label for a craft card: its title, else the raw id."""
    cid = _one_line(card_id, 16)
    if not cid:
        return ""
    title: Any = None
    try:
        bench = v04_nb.get("craft_bench") if isinstance(v04_nb, Mapping) else None
        # Projection spells it ``cards_by_id``; a raw state file keeps ``cards``.
        cards = None
        if isinstance(bench, Mapping):
            for key in ("cards_by_id", "cards"):
                if isinstance(bench.get(key), Mapping):
                    cards = bench[key]
                    break
        row = cards.get(cid) if isinstance(cards, Mapping) else None
        if isinstance(row, Mapping):
            title = row.get("title")
    except Exception:  # noqa: BLE001 - malformed doc must not raise into chat
        title = None
    return _one_line(title, 16) or cid


def _v04_bookstore_counter_open(
    v04_nb: Optional[Mapping[str, Any]], now_dt: Optional[datetime] = None
) -> bool:
    """Read-only: is the bookstore open (counter attended) at ``now_dt``?

    Prefers the neighborhood doc's own ``places.bookstore.is_open_now``; a raw
    state file carries only the declared ``open_window`` (``"10:00-19:00"``), read
    the same way the owner does -- hours of the instant as given.  Missing or
    unparsable data stays open, because the caller already proved the body is
    standing there and this only screens against a shut counter.
    """
    try:
        places = v04_nb.get("places") if isinstance(v04_nb, Mapping) else None
        row = places.get("bookstore") if isinstance(places, Mapping) else None
        if not isinstance(row, Mapping):
            return True
        if "is_open_now" in row:
            return bool(row.get("is_open_now"))
        window = str(row.get("open_window") or "").strip()
        if not window or now_dt is None or "-" not in window:
            return True
        start_raw, end_raw = window.split("-", 1)
        start_h, start_m = (int(x) for x in start_raw.strip().split(":"))
        end_h, end_m = (int(x) for x in end_raw.strip().split(":"))
        cur = now_dt.hour * 60 + now_dt.minute
        return start_h * 60 + start_m <= cur < end_h * 60 + end_m
    except Exception:  # noqa: BLE001 - malformed doc must not raise into chat
        return True


def _v04_subject_at_shop_counter(v04_nb: Optional[Mapping[str, Any]]) -> bool:
    """Read-only: is the subject physically standing at the bookstore counter?

    Ch.26 §七 / Ch.42 §五: a resolved card-spot suggestion is a *world* fact; the
    role only learns it first-hand -- seeing the display or hearing the shopkeeper
    at the counter.  Reading it from a distance would hand her an outcome she
    never witnessed, so every such line is gated on the real
    ``journey.current_place_id``.  Absent/ambiguous journey data stays closed.
    """
    try:
        journey = v04_nb.get("journey") if isinstance(v04_nb, Mapping) else None
        if not isinstance(journey, Mapping):
            return False
        place = str(journey.get("current_place_id") or "").strip().lower()
        state = str(journey.get("state") or "").strip().lower()
    except Exception:  # noqa: BLE001 - malformed doc must never raise into chat
        return False
    if place != "bookstore":
        return False
    return state in ("", "at_place", "arrived")


def _v04_plant_rows(v04_nb: Optional[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    """The pot mappings the v0.4 context formatter may read (deduplicated by identity)."""

    rows: list[Mapping[str, Any]] = []
    seen: set[int] = set()

    def _add(raw: Any) -> None:
        if isinstance(raw, Mapping):
            if id(raw) not in seen:
                seen.add(id(raw))
                rows.append(raw)
        elif isinstance(raw, list):
            for item in raw:
                _add(item)

    if not isinstance(v04_nb, Mapping):
        return rows
    _add(v04_nb.get("plant_lifecycle"))
    _add(v04_nb.get("potted_plant"))
    # A raw disk state has no ``courtyard`` wrapper; the formatter then reads the
    # top-level mapping, so the visibility pass must see the same rows.
    plants_top = v04_nb.get("plants")
    if isinstance(plants_top, Mapping):
        for item in plants_top.values():
            _add(item)
    else:
        _add(plants_top)
    cy = v04_nb.get("courtyard")
    if isinstance(cy, Mapping):
        _add(cy.get("plant_lifecycle"))
        _add(cy.get("potted_plant"))
        plants = cy.get("plants")
        if isinstance(plants, Mapping):
            for item in plants.values():
                _add(item)
        else:
            _add(plants)
    return rows


def _v04_plant_observable_from_here(
    v04_nb: Optional[Mapping[str, Any]],
    *,
    day_root: Optional[Path] = None,
    now_iso: Optional[str] = None,
) -> bool:
    """Whether the home pot is in front of her right now -- zero-write.

    Reuses the owner's own visibility rule instead of inventing a second one:

    * when a *subject-view* projection already carries ``observable_from_here``
      (phone service up) that flag is authoritative; a partner-view projection is
      rebuilt here because its flag is the partner's, not hers;
    * on the phone-down disk fallback, re-project the same root through the
      owner's ``project_v04_neighborhood(..., has_subject_capability=True)`` so the
      canonical world-location remap and the household care ring are both applied
      exactly as the owner applies them;
    * only if that projection is unavailable does the in-memory
      ``household_care_scope`` (the field the owner itself uses to null the pot)
      speak, and unreadable/undecidable data stays **not observable** (unknown),
      never asserted as a current fact just because the world knows it.
    """

    if not isinstance(v04_nb, Mapping):
        return False
    rows = _v04_plant_rows(v04_nb)
    # A partner/operator projection carries the *partner's* full view, not hers;
    # its flag must not be trusted for the embodied turn context.
    perspective = str(v04_nb.get("perspective") or "").strip().lower()
    subject_perspective = perspective in ("", "her_private", "subject")
    explicit = [row.get("observable_from_here") for row in rows if "observable_from_here" in row]
    if explicit and subject_perspective:
        return all(flag is not False for flag in explicit)
    try:
        from components.world.scripts import v04_neighborhood_living as _v04_owner
    except Exception:  # noqa: BLE001 - never raise into chat; unknown stays invisible
        return False
    if day_root is not None:
        try:
            projected = _v04_owner.project_v04_neighborhood(
                Path(day_root),
                has_subject_capability=True,
                now_iso=now_iso,
            )
            data = projected.get("data") if isinstance(projected, Mapping) else None
            plant = data.get("potted_plant") if isinstance(data, Mapping) else None
            if isinstance(plant, Mapping) and "observable_from_here" in plant:
                return bool(plant.get("observable_from_here"))
        except Exception:  # noqa: BLE001 - fall through to the in-memory rule
            pass
    try:
        return bool(_v04_owner.household_care_scope(v04_nb).get("reachable"))
    except Exception:  # noqa: BLE001 - never raise into chat; unknown stays invisible
        return False


def _occlude_v04_plant_observation(
    v04_nb: Optional[Mapping[str, Any]],
    *,
    day_root: Optional[Path] = None,
    now_iso: Optional[str] = None,
) -> Optional[Mapping[str, Any]]:
    """In-memory-only: drop the away plant's live state from *her* context.

    The world truth stays untouched on disk (the same pot still wilts in the
    yard), and partner/operator views, public notices and every other place fact
    are left alone.  Only the mapping handed to the chat formatter is reduced:
    hydration, stage, seasonal state, leaf count, new-leaf/water milestones and
    just-watered receipts are cleared, and ``observable_from_here`` is set False.
    Back in the household ring the next read returns the real observation again.
    """

    if not isinstance(v04_nb, Mapping):
        return v04_nb
    if _v04_plant_observable_from_here(v04_nb, day_root=day_root, now_iso=now_iso):
        return v04_nb
    for row in _v04_plant_rows(v04_nb):
        if not isinstance(row, dict):
            continue
        row.update(
            {
                "observable_from_here": False,
                "hydration": None,
                "stage": None,
                "seasonal_state": None,
                "leaf_count": None,
                "new_leaf_note_cn": "",
                "recovery_note_cn": "",
                "public_care_note_cn": "",
                "last_new_leaf_at": None,
                "last_watered_at": None,
                "last_water_receipt": {},
            }
        )
    return v04_nb


def _v04_cloth_rows(v04_nb: Optional[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    """Every cloth mapping the v0.4 context formatter may read (dedup by identity)."""

    rows: list[Mapping[str, Any]] = []
    seen: set[int] = set()

    def _add(raw: Any) -> None:
        if isinstance(raw, Mapping):
            items = raw.get("items")
            if isinstance(items, list):
                for item in items:
                    _add(item)
                return
            if id(raw) not in seen:
                seen.add(id(raw))
                rows.append(raw)
        elif isinstance(raw, list):
            for item in raw:
                _add(item)

    if not isinstance(v04_nb, Mapping):
        return rows
    # A raw disk state has no ``courtyard`` wrapper; the formatter reads the
    # top-level mapping first, so the visibility pass must see the same rows.
    _add(v04_nb.get("drying_items"))
    cy = v04_nb.get("courtyard")
    if isinstance(cy, Mapping):
        for key in ("drying_rack", "drying_cloths", "drying_items"):
            _add(cy.get(key))
    return rows


def _v04_cloth_observable_from_here(
    v04_nb: Optional[Mapping[str, Any]],
    *,
    day_root: Optional[Path] = None,
    now_iso: Optional[str] = None,
) -> bool:
    """Whether the home drying cloth is in front of her right now -- zero-write.

    Same rule as the pot (Ch.41 §五 / Ch.43 §四): a subject projection's own
    ``observable_from_here`` is authoritative; otherwise the owner's
    ``household_care_scope`` over the journey anchor speaks, and undecidable data
    stays **not observable** rather than asserting the world's live moisture.
    A cloth carried in ``hand_bag`` travels with her and is never occluded.
    """

    if not isinstance(v04_nb, Mapping):
        return False
    rows = _v04_cloth_rows(v04_nb)
    if rows and all(
        str(row.get("support_id") or row.get("spot_id") or "").strip().lower()
        == "hand_bag"
        for row in rows
    ):
        return True
    perspective = str(v04_nb.get("perspective") or "").strip().lower()
    subject_perspective = perspective in ("", "her_private", "subject")
    explicit = [
        row.get("observable_from_here")
        for row in rows
        if "observable_from_here" in row
    ]
    if explicit and subject_perspective:
        return all(flag is not False for flag in explicit)
    try:
        from components.world.scripts import v04_neighborhood_living as _v04_owner
    except Exception:  # noqa: BLE001 - never raise into chat; unknown stays invisible
        return False
    if day_root is not None:
        try:
            projected = _v04_owner.project_v04_neighborhood(
                Path(day_root),
                has_subject_capability=True,
                now_iso=now_iso,
            )
            data = projected.get("data") if isinstance(projected, Mapping) else None
            if isinstance(data, Mapping):
                flags = [
                    row.get("observable_from_here")
                    for row in _v04_cloth_rows(data)
                    if "observable_from_here" in row
                ]
                if flags:
                    return all(flag is not False for flag in flags)
        except Exception:  # noqa: BLE001 - fall through to the in-memory rule
            pass
    try:
        return bool(_v04_owner.household_care_scope(v04_nb).get("reachable"))
    except Exception:  # noqa: BLE001 - never raise into chat; unknown stays invisible
        return False


def _occlude_v04_cloth_observation(
    v04_nb: Optional[Mapping[str, Any]],
    *,
    day_root: Optional[Path] = None,
    now_iso: Optional[str] = None,
) -> Optional[Mapping[str, Any]]:
    """In-memory-only: drop an away home cloth's live state from *her* context.

    The world truth stays untouched on disk, and a cloth in ``hand_bag`` keeps
    travelling with her.  Back in the household ring the next read returns the
    real observation; with no readable journey fact nothing is guessed and the
    legacy shape keeps its old semantics.
    """

    if not isinstance(v04_nb, Mapping):
        return v04_nb
    if _v04_cloth_observable_from_here(v04_nb, day_root=day_root, now_iso=now_iso):
        return v04_nb
    for row in _v04_cloth_rows(v04_nb):
        if not isinstance(row, dict):
            continue
        if (
            str(row.get("support_id") or row.get("spot_id") or "").strip().lower()
            == "hand_bag"
        ):
            continue
        row.update(
            {
                "observable_from_here": False,
                "state": None,
                "status": None,
                "moisture": None,
                "moisture_band": None,
                "hourly_moisture_rate": None,
                "sleeping_dry": None,
                "dried_at": None,
            }
        )
    return v04_nb


def _v04_admin_world_edit_bits(v04_ep: Optional[Mapping[str, Any]]) -> list[str]:
    """Project recent v0.4 admin world edits as attributed, bounded world facts.

    ``recorded_by`` keeps the author of each stored edit.  A partner-authored row
    is explicitly a world change made without the subject's prior consent
    (``subject_prior_consent_fabricated`` is false), never her agreement or a
    stance.  ``subject_opinion_cn`` is only surfaced when that same row is
    attributed to the subject, which is the only side the v0.4 owner lets write
    it.  Two rows at most keep the ordinary context line bounded.
    """
    if not isinstance(v04_ep, Mapping):
        return []
    rows = v04_ep.get("admin_world_edits")
    if not isinstance(rows, list):
        return []
    bits: list[str] = []
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        summary = _one_line_clean(row.get("change_summary_cn"), 30)
        if not summary:
            continue
        author = str(row.get("recorded_by") or "").strip().lower()
        if author == "partner":
            caveat = (
                "事先没有你的同意"
                if row.get("subject_prior_consent_fabricated") is False
                else "不等于你同意"
            )
            bits.append(f"伴侣改了世界:「{summary}」({caveat})")
        elif author == "subject":
            line = f"你自己改了世界:「{summary}」"
            opinion = _one_line_clean(row.get("subject_opinion_cn"), 30)
            if opinion:
                line += f",你当时说:「{opinion}」"
            bits.append(line)
        else:
            who = _one_line_clean(author, 12) or "记录人不明"
            bits.append(f"世界被改动(记录人:{who}):「{summary}」")
        if len(bits) >= 2:
            break
    return bits


def _format_v04_neighborhood_and_elastic(
    *,
    v04_nb: Optional[Mapping[str, Any]],
    v04_ep: Optional[Mapping[str, Any]],
    now_dt: Optional[datetime] = None,
    incoming_text: str = "",
    include_private: bool = False,
    active_channel: str = "",
    day_root: Optional[Path] = None,
    blocked_ids: Optional[set[str]] = None,
    barrier: Optional[Mapping[str, Any]] = None,
    npc_present: bool = False,
) -> Optional[str]:
    """Compact spoiler-safe v0.4 neighborhood & elastic-play hints (never leaks prepared_waiting).

    Ch.26: the living shopkeeper only ever surfaces *non-default* salience -- an
    unverified secondhand rumor (attributed, never a confirmed roadblock) or a
    recently resolved card-spot suggestion, and the latter *only while she is
    standing at that counter* (a world fact she learns first-hand, never from a
    distance).  A quiet ``current_task`` rotation by itself emits nothing, so
    calm rooms keep the Wave 8 zero-char silence gate.

    Ch.50 §五: one recently paired page of *mutually shared* annotations renders
    side by side -- never a comprehension/affinity score.  Ch.52 §五: a kept
    ``kept_both_unreplaced`` divergence wakes only when the incoming words name
    its work; ordinary days and unrelated chats stay silent (no daily nagging).
    ``include_private=False`` never reads ``private_two_phrasings``, an
    un-offered surprise's title/content, or an unshared annotation.
    """

    bits: list[str] = []

    # Ch.45 §五: a recent admin/world edit is an attributed world fact, not the
    # subject's consent.  It leads the v0.4 line so ordinary context keeps it
    # under the bit cap; a quiet state contributes zero chars.
    bits.extend(_v04_admin_world_edit_bits(v04_ep))

    if isinstance(v04_nb, Mapping):
        # 1. Environment (and legacy weather_and_ground / weather)
        env_blk = (
            v04_nb.get("environment")
            if isinstance(v04_nb.get("environment"), Mapping)
            else (
                v04_nb.get("weather_and_ground")
                if isinstance(v04_nb.get("weather_and_ground"), Mapping)
                else (v04_nb.get("weather") if isinstance(v04_nb.get("weather"), Mapping) else {})
            )
        )
        w_cond = str(env_blk.get("weather") or env_blk.get("condition") or "").strip().lower()
        g_cond = str(
            env_blk.get("ground_wetness") or env_blk.get("ground") or env_blk.get("ground_state") or ""
        ).strip().lower()
        if not g_cond and isinstance(env_blk.get("ground_by_place"), Mapping):
            wet_places = [
                f"{k}:{v}"
                for k, v in env_blk["ground_by_place"].items()
                if str(v or "").strip().lower() not in ("", "dry", "normal")
            ]
            if wet_places:
                g_cond = _one_line(wet_places[0], 16)
        wind = _one_line(env_blk.get("wind_level") or env_blk.get("airflow"), 12)
        temp_feel = _one_line(env_blk.get("temperature_feel"), 12)
        pw_notice = _one_line(env_blk.get("power_water_notice"), 22)
        incoming_weather_query = bool(incoming_text) and any(
            kw in incoming_text for kw in _V04_WEATHER_QUERY_WORDS
        )

        env_sub: list[str] = []
        is_clear_weather = w_cond in ("clear", "sunny")
        if w_cond and not is_clear_weather and w_cond != "normal":
            env_sub.append(_V04_WEATHER_ZH.get(w_cond, _one_line(w_cond, 12)))
        if g_cond and g_cond not in ("dry", "normal"):
            env_sub.append(f"地面:{_translate_v04_ground(g_cond)}")
        elif env_blk.get("yard_bench_damp") is True:
            env_sub.append("院凳微潮")
        if wind and wind.lower() not in ("calm", "normal", "still", "gentle", "none", "medium", "moderate"):
            wind_zh = _V04_WIND_ZH.get(wind.lower(), wind)
            env_sub.append(f"风:{wind_zh}")
        if temp_feel and temp_feel.lower() not in ("comfortable", "mild", "normal", "none"):
            env_sub.append(f"体感:{temp_feel}")

        temp_lbl, temp_explicit = _extract_v04_temp_label(
            env_blk,
            now_dt=now_dt,
            allow_seasonal_fallback=incoming_weather_query,
        )
        if is_clear_weather and (incoming_weather_query or bool(env_sub) or temp_explicit):
            clear_tok = f"晴朗·{temp_lbl}" if temp_lbl else "晴朗"
            env_sub.insert(0, clear_tok)
        elif not is_clear_weather and env_sub and temp_lbl and (incoming_weather_query or temp_explicit):
            env_sub[0] = f"{env_sub[0]}·{temp_lbl}"

        if env_sub:
            bits.append("街区环境:" + "/".join(env_sub))
        if pw_notice and pw_notice.lower() not in ("none", "normal"):
            bits.append(f"水电提示:{pw_notice}")

        # 2. Outing continuity & journey
        oc = v04_nb.get("outing_continuity") if isinstance(v04_nb.get("outing_continuity"), Mapping) else {}
        jny = v04_nb.get("journey") if isinstance(v04_nb.get("journey"), Mapping) else {}
        j_st = str(oc.get("state") or oc.get("status") or jny.get("status") or jny.get("state") or "").strip().lower()
        target_place = _one_line(
            oc.get("target_place_id")
            or jny.get("target_place_id")
            or jny.get("to_place")
            or jny.get("destination")
            or jny.get("to"),
            16,
        )
        # A raw place id (e.g. ``bookstore``) must not leak into chat wording; the
        # existing phrasing stays, only the target's name is made human-readable.
        target_place = _v04_place_label(v04_nb, target_place) or target_place
        paused_node = _one_line(oc.get("paused_at_node") or jny.get("paused_at_node"), 16)
        turning_back = bool(oc.get("is_turning_back") or jny.get("is_turning_back"))
        halt_reason = _one_line(oc.get("halt_reason") or jny.get("halt_reason"), 20)
        blocked_route = _one_line(oc.get("blocked_route_id") or jny.get("blocked_route_id"), 16)

        if turning_back:
            bits.append("出行折返中" + (f"({halt_reason or blocked_route})" if (halt_reason or blocked_route) else ""))
        elif paused_node or j_st == "paused_at_node":
            p_lbl = paused_node or _one_line(jny.get("current_place_id"), 16) or "中途节点"
            bits.append(f"驻留:{p_lbl}" + (f"({halt_reason or blocked_route})" if (halt_reason or blocked_route) else ""))
        elif blocked_route or halt_reason:
            bits.append(f"路线受阻:{halt_reason or blocked_route}")
        elif target_place and (j_st in ("in_transit", "active", "walking", "en_route", "moving") or oc.get("target_place_id")):
            bits.append(f"在途往:{target_place}")
        elif j_st in ("arrived", "at_place"):
            # Already there (or standing somewhere away from home): say where, from
            # ``current_place_id`` only -- never inferred from a clock or an ETA.
            here_pid = str(jny.get("current_place_id") or "").strip()
            if here_pid not in _V04_HOME_GROUND_PLACE_IDS:
                here_lbl = _v04_place_label(v04_nb, here_pid)
                if here_lbl:
                    bits.append(f"身在:{here_lbl}")

        # 2.5 Ch.41 §五: missable street-corner seasonal market.  The market is
        #     never turned into a shared memory: an ended one surfaces as real
        #     physical traces only when ``street_corner`` is a visited place, and
        #     the attendance flag is reported honestly, never assumed.
        festival_src: Optional[Mapping[str, Any]] = None
        pub_life_raw = v04_nb.get("public_life")
        if isinstance(pub_life_raw, Mapping):
            sf_raw = pub_life_raw.get("seasonal_festival")
            if isinstance(sf_raw, Mapping):
                festival_src = sf_raw
        if festival_src is None:
            ft_raw = env_blk.get("festival_traces")
            if isinstance(ft_raw, Mapping):
                festival_src = ft_raw
        if festival_src:
            f_phase = str(festival_src.get("phase") or "").strip().lower()
            attended = festival_src.get("attended_firsthand")
            visited_ids: set[str] = set()
            for src_ids in (
                v04_nb.get("visited_place_ids"),
                jny.get("visited_place_ids"),
                oc.get("visited_place_ids"),
            ):
                if isinstance(src_ids, list):
                    visited_ids.update(str(x) for x in src_ids)
            if f_phase == "active":
                fest_line = "街角今日有季候小集市"
                if attended is True:
                    fest_line += "(已去过)"
                elif attended is False:
                    fest_line += "(还没去)"
                bits.append(fest_line)
            elif f_phase == "residual_traces" and "street_corner" in visited_ids:
                trace_lbl = _short_festival_traces(festival_src.get("residual_traces"))
                if attended is True:
                    suffix = "(已亲历)"
                elif attended is False:
                    suffix = "(未亲历)"
                else:
                    suffix = ""
                bits.append(f"街角集市刚散·只剩{trace_lbl}{suffix}")

        # 3. Courtyard drying cloths & plant_lifecycle / potted_plant
        cy = v04_nb.get("courtyard") if isinstance(v04_nb.get("courtyard"), Mapping) else v04_nb
        rack = cy.get("drying_rack") if isinstance(cy, Mapping) else None
        cloths = (
            rack.get("items")
            if isinstance(rack, Mapping) and isinstance(rack.get("items"), list)
            else (rack if isinstance(rack, list) else cy.get("drying_cloths") if isinstance(cy, Mapping) else None)
        )
        if isinstance(cloths, list):
            for cl in cloths:
                if isinstance(cl, Mapping):
                    # A subject projection marks a cloth she cannot see from here;
                    # the same flag is set by the fallback occlusion below.
                    if cl.get("observable_from_here") is False:
                        continue
                    c_st = str(cl.get("state") or cl.get("status") or "").strip().lower()
                    if c_st and c_st not in ("collected", "stored", "none"):
                        lbl = _one_line(cl.get("label") or cl.get("title") or "布巾", 12)
                        c_st_zh = _V04_DRYING_STATE_ZH.get(c_st, _one_line(c_st, 10))
                        bits.append(f"院里晾晒:{lbl}({c_st_zh})")
                        break

        plant_candidates: list[Mapping[str, Any]] = []
        for p_src in (
            v04_nb.get("plant_lifecycle"),
            cy.get("plant_lifecycle") if isinstance(cy, Mapping) else None,
            cy.get("potted_plant") if isinstance(cy, Mapping) else None,
            v04_nb.get("potted_plant"),
        ):
            if isinstance(p_src, Mapping):
                plant_candidates.append(p_src)
            elif isinstance(p_src, list):
                plant_candidates.extend(x for x in p_src if isinstance(x, Mapping))
        plants_raw = cy.get("plants") if isinstance(cy, Mapping) else None
        if isinstance(plants_raw, Mapping):
            plant_candidates.extend(x for x in plants_raw.values() if isinstance(x, Mapping))
        elif isinstance(plants_raw, list):
            plant_candidates.extend(x for x in plants_raw if isinstance(x, Mapping))

        plant_notes: list[str] = []
        for pl in plant_candidates:
            # A subject projection marks a pot she cannot see from here; the same
            # flag is set by the fallback occlusion above.  Never render it as now.
            if pl.get("observable_from_here") is False:
                continue
            hyd_raw = pl.get("hydration")
            stage_str = str(pl.get("stage") or "").strip().lower()
            hyd_str = str(hyd_raw if hyd_raw is not None else (pl.get("state") or pl.get("moisture") or "")).strip().lower()
            low_float = isinstance(hyd_raw, (int, float)) and not isinstance(hyd_raw, bool) and float(hyd_raw) < 30.0
            if stage_str == "wilting_recoverable":
                note = "门廊盆栽偏干发蔫(浇水能缓)"
            elif str(pl.get("new_leaf_note_cn") or "").strip():
                leaf_raw = pl.get("leaf_count")
                leaf_count = leaf_raw if isinstance(leaf_raw, int) and not isinstance(leaf_raw, bool) else 3
                note = f"盆栽刚抽新叶(共{leaf_count}片)"
            elif str(pl.get("seasonal_state") or "").strip().lower() == "winter_dormant":
                note = "冬日盆栽休眠省水"
            elif low_float or hyd_str in ("dry", "wilting", "thirsty", "needs_water", "wilting_recoverable"):
                note = "门廊盆栽偏干缺水"
            else:
                continue
            if note not in plant_notes:
                plant_notes.append(note)
            if len(plant_notes) >= 2:
                break
        if plant_notes:
            bits.append("；".join(plant_notes))

        # 4. Public notices [:2] & shared_shelf recent exchange items (never leak private cards/booklets)
        pub_life = v04_nb.get("public_life") if isinstance(v04_nb.get("public_life"), Mapping) else {}
        notices = (
            v04_nb.get("public_notices")
            if isinstance(v04_nb.get("public_notices"), list)
            else (pub_life.get("public_notices") if isinstance(pub_life.get("public_notices"), list) else [])
        )
        notice_titles: list[str] = []
        for nt in notices[:2]:
            if isinstance(nt, Mapping):
                nt_lbl = _one_line(nt.get("title") or nt.get("passing_summary"), 18)
                if not nt_lbl and not nt.get("body_withheld_until_read") and nt.get("read_by_subject") is not False:
                    nt_lbl = _one_line(nt.get("body") or nt.get("summary"), 18)
                if nt_lbl:
                    notice_titles.append(nt_lbl)
            elif isinstance(nt, str) and nt.strip():
                notice_titles.append(_one_line(nt, 18))
        if notice_titles:
            bits.append("公共告示:" + "、".join(notice_titles))

        shelf = (
            v04_nb.get("shared_shelf")
            if isinstance(v04_nb.get("shared_shelf"), (Mapping, list))
            else pub_life.get("shared_shelf")
        )
        shelf_items: list[Any] = []
        if isinstance(shelf, Mapping):
            for sk in ("recent_exchanges", "items", "entries"):
                if isinstance(shelf.get(sk), list):
                    shelf_items = shelf[sk]
                    break
        elif isinstance(shelf, list):
            shelf_items = shelf
        shelf_labels: list[str] = []
        for si in shelf_items[-2:]:
            if isinstance(si, Mapping):
                slbl = _one_line(si.get("label") or si.get("name") or si.get("title") or si.get("item_id"), 14)
                raw_holder = str(si.get("holder") or si.get("status") or si.get("state") or "").strip()
                sholder = _V04_SHELF_HOLDER_ZH.get(raw_holder.lower(), _one_line(raw_holder, 10))
                if slbl:
                    shelf_labels.append(f"{slbl}({sholder})" if sholder else slbl)
        if shelf_labels:
            bits.append("共享架:" + "、".join(shelf_labels))

        # 5. Ch.26 living shopkeeper: only non-default salience surfaces.  A plain
        #    ``current_task`` rotation on a quiet counter stays completely silent.
        bookstore = pub_life.get("bookstore") if isinstance(pub_life.get("bookstore"), Mapping) else {}
        shop_life = (
            bookstore.get("shopkeeper_life")
            if isinstance(bookstore.get("shopkeeper_life"), Mapping)
            else {}
        )
        if shop_life:
            shop_bits: list[str] = []
            at_counter = _v04_subject_at_shop_counter(
                v04_nb
            ) and _v04_bookstore_counter_open(v04_nb, now_dt)
            for rumor in (shop_life.get("heard_rumors") or [])[-2:]:
                if not isinstance(rumor, Mapping):
                    continue
                # Hearsay only: never claim a roadblock that was not seen firsthand.
                if rumor.get("verified_firsthand") is not False:
                    continue
                claim = _one_line(rumor.get("claim_cn"), 26)
                if not claim:
                    continue
                src_name = _one_line(rumor.get("source_name"), 16)
                if src_name:
                    shop_bits.append(f"听说:{src_name}「{claim}」(待实地核实)")
                else:
                    shop_bits.append(f"听说:「{claim}」(待实地核实)")
            for sug in (shop_life.get("card_spot_suggestions") or [])[-2:]:
                if not isinstance(sug, Mapping):
                    continue
                card_id = _v04_card_label(v04_nb, str(sug.get("card_id") or ""))
                if not card_id:
                    continue
                if not at_counter:
                    # Away from the counter she only keeps what she was actually
                    # told there (``ask_card_spot``); the world's newer decision
                    # stays unknown to her until she asks again.
                    learned = str(sug.get("subject_learned_status") or "").strip().lower()
                    if learned not in ("adopted", "relocated"):
                        continue
                    learned_cn = "已摆" if learned == "adopted" else "店主另挪"
                    shop_bits.append(f"书店卡片:{card_id}({learned_cn}·柜台问过)")
                    continue
                status = str(sug.get("status") or "").strip().lower()
                if status not in ("adopted", "relocated"):
                    continue
                # No freshness cutoff here: the display is physically in front of
                # her, so coming back days later must still show what is there.
                status_cn = "已摆" if status == "adopted" else "店主另挪"
                shop_bits.append(f"书店卡片:{card_id}({status_cn})")
            # The task line is only a side note to real counter news, never a cue itself.
            if shop_bits:
                task_cn = _one_line(shop_life.get("current_task_cn"), 16)
                if task_cn:
                    shop_bits.append(f"店主:{task_cn}")
            if shop_bits:
                bits.append("店主近况:" + "；".join(shop_bits[:3]))

    if isinstance(v04_ep, Mapping):
        moment_v04 = now_dt or datetime.now(tz=timezone.utc)
        clean_in_v04 = strip_injected_turn_envelope(
            incoming_text if isinstance(incoming_text, str) else ""
        )
        # Ch.53 §二: an active fantasy frame is shared play only -- state the physical
        # boundary plainly so the scene never rewrites the real room (respect 15m TTL offline).
        tg = v04_ep.get("temporary_game") if isinstance(v04_ep.get("temporary_game"), Mapping) else {}
        tg_live = tg.get("active") is True
        if tg_live and tg.get("expires_at"):
            tg_exp_v04 = _parse_iso(tg.get("expires_at"))
            if tg_exp_v04 is not None and moment_v04 >= tg_exp_v04:
                tg_live = False
        if tg_live:
            fict_role = _one_line(tg.get("fictional_role_cn"), 20)
            if fict_role:
                prop_lbl = _one_line(tg.get("prop_label") or tg.get("game_kind"), 16) or "道具"
                bits.append(f"小游戏假想:{prop_lbl}暂作「{fict_role}」(不改真实屋子)")

        dd = v04_ep.get("day_direction") if isinstance(v04_ep.get("day_direction"), Mapping) else {}
        dd_st = str(dd.get("status") or dd.get("state") or "").strip().lower()
        dd_txt = _one_line(dd.get("direction") or dd.get("theme") or dd.get("title") or dd.get("summary"), 22)
        if dd_txt and dd_st not in ("none", "cleared", "dropped", "expired", "abandoned"):
            bits.append(f"今日弹性方向:「{dd_txt}」(非硬排班)")
        # Ch.49: active offline_gap_notice / interrupt_note (0 chars when idle)
        if dd_st not in ("cleared", "dropped", "expired", "abandoned"):
            offline_gap = _one_line(dd.get("offline_gap_notice"), 34)
            if offline_gap:
                bits.append(f"离线断点:{offline_gap}")
            intr_note = _one_line(dd.get("interrupt_note"), 24)
            if intr_note:
                bits.append(f"中途暂搁:{intr_note}")

        # Ch.78 + Ch.49: Latest shared_notebook entry / outline card / concurrent branch;
        # silence when untouched >14d unless referenced by incoming_text.
        snb = v04_ep.get("shared_notebook")
        nb_entries: list[Any] = []
        if isinstance(snb, Mapping):
            if isinstance(snb.get("entries"), list):
                nb_entries = snb["entries"]
            elif isinstance(snb.get("latest_entry"), Mapping):
                nb_entries = [snb["latest_entry"]]
        elif isinstance(snb, list):
            nb_entries = snb
        last_nb = nb_entries[-1] if nb_entries else None
        outline_card: Optional[Mapping[str, Any]] = None
        if isinstance(snb, Mapping) and isinstance(snb.get("outline_card"), Mapping):
            outline_card = snb["outline_card"]
        elif isinstance(last_nb, Mapping) and any(
            last_nb.get(k) for k in ("premise_cn", "settled_points", "open_slot_cn", "divergent_notes")
        ):
            outline_card = last_nb
        has_branch = bool(isinstance(snb, Mapping) and snb.get("has_concurrent_branch") is True)

        nb_latest_dt: Optional[datetime] = None
        for ts_cand in (
            snb.get("updated_at") if isinstance(snb, Mapping) else None,
            outline_card.get("updated_at") if isinstance(outline_card, Mapping) else None,
            (last_nb.get("updated_at") or last_nb.get("created_at")) if isinstance(last_nb, Mapping) else None,
        ):
            parsed_ts = _parse_iso(ts_cand)
            if parsed_ts is not None and (nb_latest_dt is None or parsed_ts > nb_latest_dt):
                nb_latest_dt = parsed_ts

        nb_stale = bool(
            nb_latest_dt is not None
            and (moment_v04 - nb_latest_dt).total_seconds() > 14 * 86400
        )
        nb_referenced = False
        if nb_stale and clean_in_v04:
            if any(
                kw in clean_in_v04
                for kw in ("小本子", "共享小本子", "合写", "共写", "大纲", "大纲卡", "分枝", "分支", "笔记")
            ):
                nb_referenced = True
            else:
                ref_texts: list[str] = []
                if isinstance(last_nb, Mapping):
                    ref_texts.append(str(last_nb.get("text") or last_nb.get("title") or ""))
                elif isinstance(last_nb, str):
                    ref_texts.append(last_nb)
                if isinstance(outline_card, Mapping):
                    ref_texts.append(str(outline_card.get("premise_cn") or ""))
                    ref_texts.append(str(outline_card.get("open_slot_cn") or ""))
                for rtxt in ref_texts:
                    for tok in re.findall(r"[\u4e00-\u9fff]{2,}|[a-zA-Z0-9_-]{3,}", rtxt):
                        if tok in clean_in_v04:
                            nb_referenced = True
                            break
                    if nb_referenced:
                        break

        if not nb_stale or nb_referenced:
            branch_tag = "(有并行分枝)" if has_branch else ""
            if isinstance(outline_card, Mapping):
                card_parts: list[str] = []
                prem = _one_line(outline_card.get("premise_cn"), 18)
                if prem:
                    card_parts.append(f"前提:{prem}")
                pts = [
                    _one_line(p, 12) for p in (outline_card.get("settled_points") or [])
                    if _one_line(p, 12)
                ]
                if pts:
                    card_parts.append(f"已定({len(pts)}):{pts[0]}")
                oslot = _one_line(outline_card.get("open_slot_cn"), 16)
                if oslot:
                    card_parts.append(f"留白:{oslot}")
                dnotes = [
                    n for n in (outline_card.get("divergent_notes") or [])
                    if isinstance(n, (Mapping, str))
                ]
                if dnotes:
                    card_parts.append(f"分歧注{len(dnotes)}条")
                if card_parts:
                    bits.append(f"共享小本子大纲卡:{'/'.join(card_parts[:3])}{branch_tag}")
                elif last_nb is not None:
                    nb_txt = _one_line(
                        last_nb.get("text") or last_nb.get("body") or last_nb.get("content") or last_nb.get("title")
                        if isinstance(last_nb, Mapping)
                        else last_nb,
                        26,
                    )
                    if nb_txt:
                        bits.append(f"共享小本子:「{nb_txt}」{branch_tag}")
            elif last_nb is not None:
                if isinstance(last_nb, Mapping):
                    nb_txt = _one_line(last_nb.get("text") or last_nb.get("body") or last_nb.get("content") or last_nb.get("title"), 26)
                    if nb_txt:
                        bits.append(f"共享小本子:「{nb_txt}」{branch_tag}")
                elif isinstance(last_nb, str) and last_nb.strip():
                    bits.append(f"共享小本子:「{_one_line(last_nb, 26)}」{branch_tag}")
            elif has_branch:
                bits.append("共享小本子:有并行分枝待并看")

        # Ch.115: open / torn tiebreaker_lots (0 chars when empty/idle)
        lots_raw = v04_ep.get("tiebreaker_lots")
        if isinstance(lots_raw, list) and lots_raw:
            lot_rows = [row for row in lots_raw if isinstance(row, Mapping)]
            if lot_rows:
                last_lot = lot_rows[-1]
                if last_lot.get("torn_for_true_heart") is True:
                    true_c = _one_line(
                        last_lot.get("true_heart_choice") or last_lot.get("picked_option"), 18
                    )
                    if true_c:
                        bits.append(f"抽签已撕票改选:「{true_c}」(零亏欠)")
                else:
                    picked_c = _one_line(last_lot.get("picked_option"), 16)
                    opt_a = _one_line(last_lot.get("option_a"), 12)
                    opt_b = _one_line(last_lot.get("option_b"), 12)
                    if picked_c:
                        pair_tag = f"({opt_a}/{opt_b})" if (opt_a and opt_b) else ""
                        bits.append(f"抽签结果:「{picked_c}」{pair_tag}(可随心撕票)")

        active_pref_scope = _infer_active_preference_scope(
            incoming_text, active_channel=active_channel
        )
        if active_pref_scope in ("work_note", "world_claim_reported"):
            scoped_rows = _read_scoped_preferences_for_active_scope_zero_write(
                active_scope=active_pref_scope,
                day_root=day_root,
                v04_ep=v04_ep,
                blocked_ids=blocked_ids,
                barrier=barrier,
            )
            p_bits: list[str] = []
            for pr in scoped_rows:
                st_val = _one_line(
                    pr.get("instruction")
                    or pr.get("preference")
                    or pr.get("style")
                    or pr.get("mode"),
                    28,
                )
                if st_val and st_val not in p_bits:
                    p_bits.append(st_val)
            if p_bits:
                scope_guard_lbl = (
                    "仅限工作说明,闲聊与个人创作不套用"
                    if active_pref_scope == "work_note"
                    else "仅限外部传闻核实,闲聊与个人创作不套用"
                )
                bits.append(f"局部偏好({scope_guard_lbl}):" + "/".join(p_bits[:2]))

        exps = v04_ep.get("experiments")
        if isinstance(exps, list):
            for ex in exps:
                if isinstance(ex, Mapping) and "work_versions" not in ex:
                    ex_st = str(ex.get("status") or "").strip().lower()
                    if ex_st in ("proposed", "active", "trying", "running"):
                        ex_t = _one_line(ex.get("title") or ex.get("proposal"), 16)
                        orig_s = _one_line_clean(
                            ex.get("original_snippet")
                            or ex.get("original")
                            or ex.get("before_snippet"),
                            22,
                        )
                        cand_s = _one_line_clean(
                            ex.get("candidate_snippet")
                            or ex.get("trial_snippet")
                            or ex.get("after_snippet")
                            or ex.get("alt_snippet"),
                            22,
                        )
                        if orig_s and cand_s:
                            lbl_part = f"「{ex_t}」" if ex_t else ""
                            bits.append(f"共同小试验:{lbl_part}[原版:{orig_s} | 试看:{cand_s}]")
                            break
                        if ex_t:
                            snip_tail = (
                                f"[原版:{orig_s}]"
                                if orig_s
                                else (f"[试看:{cand_s}]" if cand_s else f"({ex_st})")
                            )
                            bits.append(f"共同小试验:「{ex_t}」{snip_tail}")
                            break

        # Ch.133 private_two_phrasings: strictly subject-only, barrier-safe, never when NPC present
        if (
            include_private
            and not npc_present
            and not (isinstance(barrier, Mapping) and barrier.get("fail_closed"))
            and v04_ep.get("private_two_phrasings_withheld") is not True
        ):
            raw_phrasings = v04_ep.get("private_two_phrasings")
            if isinstance(raw_phrasings, list):
                eff_blk = set(blocked_ids or ())
                for phr in raw_phrasings:
                    if not isinstance(phr, Mapping):
                        continue
                    if _entry_hits_forget_barrier(phr, eff_blk, barrier=barrier):
                        continue
                    pa = _one_line_clean(phr.get("phrasing_a"), 18)
                    pb = _one_line_clean(phr.get("phrasing_b"), 18)
                    if not pa and not pb:
                        continue
                    ctx_n = _one_line_clean(phr.get("context_note"), 12)
                    ctx_pref = f"{ctx_n}:" if ctx_n else ""
                    if pa and pb:
                        bits.append(f"私下两版措辞({ctx_pref}甲「{pa}」/乙「{pb}」)")
                    else:
                        bits.append(f"私下措辞揣摩({ctx_pref}「{pa or pb}」)")
                    break

        surps = v04_ep.get("prepared_surprises")
        if isinstance(surps, Mapping):
            surps = surps.get("items") if isinstance(surps.get("items"), list) else list(surps.values())
        if isinstance(surps, list):
            # Strict anti-spoiler: NEVER surface prepared_waiting text here; only note offered state
            for sp in surps:
                if isinstance(sp, Mapping) and str(sp.get("status") or sp.get("state") or "").lower() == "offered":
                    bits.append("已递出小惊喜待回应")
                    break

        # Ch.50 §五: one page both people chose to share, with different attention.
        # Only rows already shared by both sides form a pair; no score, no verdict.
        pairs = v04_ep.get("distinct_annotation_pairs")
        if isinstance(pairs, list):
            for pair in reversed(pairs):
                if not isinstance(pair, Mapping):
                    continue
                page = pair.get("page")
                if isinstance(page, bool) or not isinstance(page, int):
                    continue
                book = _one_line(
                    pair.get("material_title") or pair.get("material_key"), 18
                ) or "那本书"
                theirs = _one_line(pair.get("partner_noticed_detail_cn"), 20)
                mine = _one_line(pair.get("subject_noticed_detail_cn"), 20)
                if not theirs or not mine:
                    continue
                line = (
                    f"同读《{book}》第{page}页:TA留意「{theirs}」"
                    f"/你留意「{mine}」"
                )
                if pair.get("same_spot_resonance") is True:
                    line += "(撞见同一句)"
                bits.append(line)
                break

        # Ch.52 §五: a kept divergence wakes only when the incoming words name its
        # exact work (ref or title).  No daily reminder, no nag on unrelated days.
        incoming = strip_injected_turn_envelope(
            incoming_text if isinstance(incoming_text, str) else ""
        )
        if incoming:
            divergence_rows: list[Mapping[str, Any]] = [
                row
                for row in (v04_ep.get("experiments") or [])
                if isinstance(row, Mapping)
                and "work_versions" not in row
                and str(row.get("status") or "") == "kept_both_unreplaced"
            ]
            if not divergence_rows:
                ubd = v04_ep.get("unresolved_bound_divergences")
                if isinstance(ubd, Mapping) and isinstance(ubd.get("rows"), list):
                    divergence_rows = [
                        row for row in ubd["rows"] if isinstance(row, Mapping) and "work_versions" not in row
                    ]
            for exp in divergence_rows:
                work_ref = str(exp.get("target_work_ref") or "").strip()
                work_title = _one_line(exp.get("title") or exp.get("work_title"), 24)
                if not (
                    (work_ref and work_ref in incoming)
                    or (work_title and work_title in incoming)
                ):
                    continue
                memo = _one_line(
                    exp.get("divergence_memo_cn") or exp.get("outcome"), 32
                )
                if not memo:
                    continue
                label = work_title or work_ref
                bits.append(f"保留分歧[{label}]:「{memo}」")
                break

    if not bits:
        return None
    return "- 街区与弹性玩心：" + "；".join(bits[:10])


def _format_v04_project_reentry_micro(
    *,
    v04_ep: Optional[Mapping[str, Any]],
    root: Optional[Path],
    include_private: bool,
    now_dt: datetime,
    blocked_ids: Optional[set[str]] = None,
    barrier: Optional[Mapping[str, Any]] = None,
    suppress_indoor_posture: bool = False,
    npc_present: bool = False,
) -> Optional[str]:
    """Ch.45 §三/§六: room + body first, optional active project, scoped failures only.

    Strictly zero-write and bounded.  A resting / shelved project never appears
    here.  When nothing in this wave is live, returns ``None`` so the Wave 8
    calm-silence gate keeps the context at 0 extra chars.
    """

    if not include_private:
        return None
    if isinstance(barrier, Mapping) and barrier.get("fail_closed"):
        return None
    eff_blocked = set(blocked_ids or ())

    bits: list[str] = []

    room_label = ""
    comfort_note = ""
    if root is not None:
        matter: Optional[Mapping[str, Any]] = None
        for rel in ("world/v08_matter_space.json", "world/v08_universal_matter.json"):
            doc = _read_json_readonly(root / rel)
            if isinstance(doc, Mapping):
                matter = _filter_mapping_by_barrier(doc, eff_blocked, barrier=barrier)
                break
        if isinstance(matter, Mapping):
            raw_objects = matter.get("matter_objects")
            if not isinstance(raw_objects, (Mapping, list)):
                raw_objects = matter.get("objects")
            rows = (
                list(raw_objects.values())
                if isinstance(raw_objects, Mapping)
                else (raw_objects if isinstance(raw_objects, list) else [])
            )
            for row in rows:
                if not isinstance(row, Mapping):
                    continue
                if row.get("consumed") is True or row.get("discarded") is True:
                    continue
                if _entry_hits_forget_barrier(row, eff_blocked, barrier=barrier):
                    continue
                parent = str(row.get("parent_id") or row.get("zone_id") or "")
                if not any(tok in parent.lower() for tok in ("desk", "table", "counter", "sill", "桌", "台")):
                    continue
                label = _one_line(
                    row.get("label_cn") or row.get("label") or row.get("object_id"), 16
                )
                if label:
                    room_label = f"{label}还留在{_one_line(parent, 12) or '原处'}上"
                    break

        somatic = _read_json_readonly(root / "phone" / "somatic_comfort.json")
        if isinstance(somatic, Mapping):
            somatic = _filter_mapping_by_barrier(somatic, eff_blocked, barrier=barrier)
        if isinstance(somatic, Mapping):
            position = (
                somatic.get("local_position")
                if isinstance(somatic.get("local_position"), Mapping)
                else {}
            )
            zone = str(position.get("zone") or somatic.get("local_zone") or "").strip().lower()
            window = somatic.get("window") if isinstance(somatic.get("window"), Mapping) else {}
            window_state = str(window.get("state") or somatic.get("window_state") or "").strip().lower()
            comfort_parts: list[str] = []
            if suppress_indoor_posture:
                # Away from home or quietly asleep: an indoor posture claim would be false.
                comfort_parts = []
            else:
                if zone == "window_side":
                    comfort_parts.append("在窗边")
                elif zone == "desk_side":
                    comfort_parts.append("在桌边")
                if window_state in ("open", "ajar"):
                    comfort_parts.append("窗扇开着一点" if window_state == "open" else "窗扇半掩")
            if comfort_parts:
                comfort_note = "；".join(comfort_parts)

    if room_label:
        bits.append(f"醒来/被打断先看房间：{room_label}")
    if comfort_note:
        bits.append(f"身体这边：{comfort_note}")
    elif room_label:
        bits.append("先按身体舒服来，不收也不急着接活")

    active_project: Optional[Mapping[str, Any]] = None
    if isinstance(v04_ep, Mapping):
        for row in v04_ep.get("personal_projects") or []:
            if not isinstance(row, Mapping):
                continue
            if str(row.get("status") or "active").strip().lower() != "active":
                continue
            if str(row.get("purpose_cn") or "").strip():
                active_project = row
                break
    if active_project is not None:
        purpose = _one_line(active_project.get("purpose_cn"), 22)
        next_step = _one_line(active_project.get("next_step_cn"), 20)
        bits.append(
            f"手上项目:「{purpose}」" + (f"，想起就做一点：{next_step}" if next_step else "，做不做都行")
        )

    if root is not None and not npc_present:
        try:
            from components.world.scripts import v08_universal_matter as matter_owner
            pending = matter_owner.read_open_act_continuations_zero_write(root, actor_side="subject")
            for row in pending:
                if row.get("status") != "paused" or _entry_hits_forget_barrier(row, eff_blocked, barrier=barrier):
                    continue
                title = _one_line(row.get("intent_cn"), 28)
                if title:
                    bits.append(f"有一件事留在断点：「{title}」已做{row['steps_completed']}/{row['steps_total']}步；"
                                "想继续可先用手机v08_living_traces查看剩余步骤并重新检查，也可以放下")
                    break
        except Exception:
            pass  # An unreadable owner never becomes a claim about pending work.

    if root is not None:
        cooldowns = _read_json_readonly(root / "life" / "v02_v03_intent_cooldowns.json")
        if isinstance(cooldowns, Mapping) and isinstance(cooldowns.get("cooldowns"), Mapping):
            for row in cooldowns["cooldowns"].values():
                if not isinstance(row, Mapping):
                    continue
                expires = _parse_iso(row.get("expires_at"))
                if expires is None or now_dt >= expires:
                    continue
                category = str(row.get("category") or "")
                haystack = f"{category} {row.get('reason_code') or ''}".lower()
                if any(tok in haystack for tok in ("read", "page", "book", "阅读", "书页")):
                    bits.append("这次阅读读取未成功，不等于书不存在")
                else:
                    bits.append("这一步没做通，不代表手头别的事都不行")
                break

    if not bits:
        return None
    return "- 项目与回到当下：" + "；".join(bits[:5])


def _format_situational_capability_micro(
    *,
    root: Optional[Path],
    include_private: bool,
    now_dt: datetime,
    blocked_ids: Optional[set[str]] = None,
    barrier: Optional[Mapping[str, Any]] = None,
) -> Optional[str]:
    """Ch.45: surface "what she can / can't do here" from the existing projection.

    Only the projection's owner-backed ``can_do_here`` / ``cannot_do_here`` rows
    reach the prompt.  Unknown stays unknown, the raw internal category code is
    never printed, and hidden / private matter is withheld by the caller's policy
    plus the same Forget barrier used elsewhere in this renderer.
    """

    if not include_private or root is None:
        return None
    if isinstance(barrier, Mapping) and barrier.get("fail_closed"):
        return None
    try:
        from components.life.scripts.v02_v03_daily_loop_bridge import (
            project_situational_capability_awareness_zero_write as _project,
        )
    except Exception:
        try:
            from v02_v03_daily_loop_bridge import (  # type: ignore[no-redef]
                project_situational_capability_awareness_zero_write as _project,
            )
        except Exception:
            return None
    try:
        aware = _project(
            root,
            now_iso=now_dt.isoformat(),
            blocked_ids=set(blocked_ids or ()),
            barrier=barrier if isinstance(barrier, Mapping) else None,
        )
    except Exception:
        return None
    if not isinstance(aware, Mapping) or aware.get("silent") is True:
        return None

    can_bits: list[str] = []
    for row in aware.get("can_do_here") or ():
        if not isinstance(row, Mapping):
            continue
        phrase = _one_line(row.get("capability_cn"), 40)
        if phrase and phrase not in can_bits:
            can_bits.append(phrase)
    cannot_bits: list[str] = []
    for row in aware.get("cannot_do_here") or ():
        if not isinstance(row, Mapping):
            continue
        category = str(row.get("category") or "").strip()
        phrase = _one_line(row.get("capability_cn"), 40)
        # The projection falls back to a raw category code; never put that in the prompt.
        if not phrase or not category or phrase == f"暂时做不了的：{category}":
            continue
        if phrase not in cannot_bits:
            cannot_bits.append(phrase)

    parts: list[str] = []
    if can_bits:
        parts.append("眼下做得到：" + "、".join(can_bits[:2]))
    if cannot_bits:
        parts.append("眼下做不到：" + "、".join(cannot_bits[:2]))
    if not parts:
        return None
    return "- 此刻能做与做不到：" + "；".join(parts)


def _read_v02_honest_signals_zero_write(
    day_root: Optional[Path],
    *,
    include_private: bool,
    incoming_text: str = "",
) -> dict[str, Any]:
    """Read-only zero-write scan of Forget barrier, DIVERGED .md, UNVALIDATED_AFTER_MIGRATION skills, and scrap matches."""
    out: dict[str, Any] = {
        "blocked_ids": set(),
        "barrier_active": False,
        "diverged_docs": [],
        "unvalidated_skills": [],
        "matched_scraps": [],
        "latest_self_claim": None,
    }
    if day_root is None:
        return out

    # 1. Forget barrier & DIVERGED representations (delegated to unified RLF + V-C barrier)
    from components.life.scripts import v02_representation_lease_forget as _rlf_mod

    barrier = _rlf_mod.load_unified_forget_barrier_readonly(day_root)
    raw_rlf = barrier.get("raw_rlf") if isinstance(barrier.get("raw_rlf"), Mapping) else {}
    blocked_ids: set[str] = set(barrier.get("blocked_ids") or ())
    if barrier.get("barrier_active"):
        out["barrier_active"] = True
    out["forget_barrier"] = barrier

    if isinstance(raw_rlf, Mapping):
        arts = raw_rlf.get("artifacts") if isinstance(raw_rlf.get("artifacts"), Mapping) else {}
        reps = raw_rlf.get("representations") if isinstance(raw_rlf.get("representations"), Mapping) else {}
        for aid, binding in sorted(reps.items()):
            if not isinstance(binding, Mapping):
                continue
            if _rlf_mod.is_entity_forget_blocked({"artifact_id": str(aid)}, barrier):
                continue
            art = arts.get(aid) if isinstance(arts.get(aid), Mapping) else {}
            is_sh = art.get("visibility") == "shared" or art.get("shared") is True
            if not include_private and not is_sh:
                continue
            health = str(binding.get("health") or "")
            if health != "DIVERGED":
                try:
                    _rc, rep_info = _rlf_mod.inspect_representation(
                        day_root, artifact_id=str(aid), has_subject_capability=True
                    )
                    if isinstance(rep_info, Mapping):
                        health = str(rep_info.get("representation_health") or health)
                except Exception:
                    pass
            if health == "DIVERGED":
                rel_p = str(binding.get("workspace_rel_path") or "")
                lbl = _one_line(art.get("title") or (Path(rel_p).name if rel_p else aid), 24)
                if lbl:
                    out["diverged_docs"].append(lbl)

    out["blocked_ids"] = blocked_ids

    # 2. UNVALIDATED_AFTER_MIGRATION skills & F-076 period self_claims in autobiography_skill_provenance
    asp_path = day_root / "state" / "v02_autobiography_skill_provenance.json"
    asp_doc = _read_json_readonly(asp_path)
    if isinstance(asp_doc, Mapping):
        sk_blk = asp_doc.get("skills") if isinstance(asp_doc.get("skills"), Mapping) else {}
        releases = sk_blk.get("releases") if isinstance(sk_blk.get("releases"), Mapping) else {}
        for skey, srec in sorted(releases.items()):
            if not isinstance(srec, Mapping):
                continue
            st = str(srec.get("status") or "").upper()
            if st in ("UNVALIDATED_AFTER_MIGRATION", "SUSPENDED", "SUSPENDED_AFTER_TRIAL_LOSS"):
                mid = _one_line(srec.get("method_id") or skey, 18)
                if mid and mid not in out["unvalidated_skills"]:
                    out["unvalidated_skills"].append(mid)
        auto_blk = asp_doc.get("autobiography") if isinstance(asp_doc.get("autobiography"), Mapping) else {}
        raw_claims = auto_blk.get("self_claims") if isinstance(auto_blk.get("self_claims"), list) else []
        for clm in reversed(raw_claims):
            if not isinstance(clm, Mapping):
                continue
            cid = str(clm.get("claim_id") or "").strip()
            if (cid and cid in blocked_ids) or _rlf_mod.is_entity_forget_blocked(clm, barrier):
                continue
            is_sh_clm = (
                clm.get("shared") is True
                or str(clm.get("visibility") or "").strip().lower() == "shared"
            )
            if not include_private and not is_sh_clm:
                continue
            stmt_txt = _one_line(
                clm.get("statement") or clm.get("stance") or clm.get("claim_key"),
                28,
            )
            if stmt_txt:
                out["latest_self_claim"] = {
                    "period_id": _one_line(clm.get("period_id"), 12),
                    "statement": stmt_txt,
                    "shared": is_sh_clm,
                }
                break

    # 3. Salvaged scrap matching against current turn words (zero-write)
    ls_path = day_root / "state" / "v02_lived_slices_state.json"
    if incoming_text and ls_path.is_file() and not ls_path.is_symlink():
        ls_doc = _read_json_readonly(ls_path)
        if isinstance(ls_doc, Mapping):
            low_in = incoming_text.lower()
            tokens = {
                tok.lower()
                for tok in re.split(r"[\s,，、。;；:：()（）「」<>【】/_-]+", incoming_text)
                if len(tok) >= 2
            }
            for sc in ls_doc.get("salvaged_scraps") or ():
                if not isinstance(sc, Mapping):
                    continue
                sid = str(sc.get("scrap_id") or "").strip()
                if (sid and sid in blocked_ids) or _rlf_mod.is_entity_forget_blocked(sc, barrier):
                    continue
                is_sh = sc.get("shared") is True or sc.get("shared_with_partner") is True
                if not include_private and not is_sh:
                    continue
                tags = [str(t).strip() for t in (sc.get("applicability_tags") or ()) if str(t).strip()]
                if any((t.lower() in tokens) or (len(t) >= 2 and t.lower() in low_in) for t in tags):
                    title = _one_line(sc.get("fragment_title") or sid, 22)
                    if title:
                        out["matched_scraps"].append(title)
                        break

    return out


def _id_hits_forget_barrier(
    cand: str,
    blocked_ids: set[str],
    *,
    barrier: Optional[Mapping[str, Any]] = None,
    rlf_mod: Any = None,
) -> bool:
    s = str(cand or "").strip()
    if not s:
        return False
    probes: list[str] = [s]
    if ":" in s:
        pos = 0
        while len(probes) <= 16:
            idx = s.find(":", pos)
            if idx < 0:
                break
            pos = idx + 1
            tail = s[pos:].strip()
            if len(tail) >= 2 and tail not in probes:
                probes.append(tail)
        last_tail = s.rsplit(":", 1)[1].strip()
        if len(last_tail) >= 2 and last_tail not in probes:
            probes.append(last_tail)
    if blocked_ids:
        for item in probes:
            if item in blocked_ids:
                return True
        if any(len(bid) >= 2 and s.endswith(f":{bid}") for bid in blocked_ids):
            return True
    if barrier:
        eff_rlf = rlf_mod
        if eff_rlf is None:
            from components.life.scripts import v02_representation_lease_forget as eff_rlf
        if eff_rlf.is_entity_forget_blocked(s, barrier):
            return True
    return False


def _entry_hits_forget_barrier(
    item: Mapping[str, Any],
    blocked_ids: set[str],
    *,
    barrier: Optional[Mapping[str, Any]] = None,
) -> bool:
    _rlf_mod = None
    if barrier:
        if barrier.get("fail_closed"):
            return True
        from components.life.scripts import v02_representation_lease_forget as _rlf_mod

        if _rlf_mod.is_entity_forget_blocked(item, barrier):
            return True
    if item.get("hold_active") or item.get("erased"):
        return True
    if str(item.get("status") or "").upper() == "TOMBSTONED":
        return True
    if str(item.get("lifecycle") or "").upper() == "TOMBSTONED":
        return True
    if not blocked_ids and not barrier:
        return False
    for k in (
        "source_id",
        "artifact_id",
        "derivation_id",
        "cue_id",
        "trace_id",
        "catalog_item_id",
        "item_id",
        "entry_id",
        "memory_id",
        "inquiry_id",
        "plan_id",
        "work_id",
        "scrap_id",
        "script_id",
        "episode_id",
        "claim_id",
        "audio_note_id",
        "practice_id",
        "desire_id",
        "dream_id",
        "notice_id",
        "followup_id",
        "proposal_id",
        "postcard_id",
        "concern_ref",
        "book_id",
        "project_id",
        "tension_id",
        "encounter_id",
        "outbound_id",
        "event_id",
        "regular_id",
        "visit_id",
        "turn_id",
        "focus_ref",
        "episode_key",
        "object_id",
        "thread_id",
        "idiom_id",
        "note_id",
        "favor_id",
        "material_id",
        "habit_id",
        "letter_id",
        "keepsake_id",
        "incident_ref",
        "target_ref",
        "episode_ref",
        "source_ref",
        "world_anchor",
        "origin_ref",
        "ref",
        "id",
        "keeper_id",
        "keeper_regular_id",
        "keeper_witness_id",
        "keeper_name_cn",
        "witness_id",
        "heirloom_id",
        "intervention_id",
        "echo_id",
        "territory_id",
        "milestone_id",
        "season_id",
        "sheet_id",
    ):
        v = item.get(k)
        if isinstance(v, str) and _id_hits_forget_barrier(
            v, blocked_ids, barrier=barrier, rlf_mod=_rlf_mod
        ):
            return True
    for lk in (
        "root_set",
        "source_refs",
        "provenance_refs",
        "origin_refs",
        "source_ids",
        "episode_ids",
        "durable_claim_ids",
        "witness_regular_ids",
        "witness_regular_names_cn",
    ):
        seq = item.get(lk)
        if isinstance(seq, Sequence) and not isinstance(seq, (str, bytes)):
            for el in seq:
                if isinstance(el, str):
                    if _id_hits_forget_barrier(el, blocked_ids, barrier=barrier, rlf_mod=_rlf_mod):
                        return True
                elif isinstance(el, Sequence) and not isinstance(el, (str, bytes)):
                    for sub in el:
                        if isinstance(sub, str) and _id_hits_forget_barrier(
                            sub, blocked_ids, barrier=barrier, rlf_mod=_rlf_mod
                        ):
                            return True
                    if len(el) >= 2 and all(isinstance(x, str) and x.strip() for x in el[:2]):
                        joined = f"{el[0].strip()}:{el[1].strip()}"
                        if _id_hits_forget_barrier(
                            joined, blocked_ids, barrier=barrier, rlf_mod=_rlf_mod
                        ):
                            return True
                elif isinstance(el, Mapping) and _entry_hits_forget_barrier(
                    el, blocked_ids, barrier=barrier
                ):
                    return True
    return False


def _filter_mapping_by_barrier(
    doc: Any,
    blocked_ids: set[str],
    *,
    depth: int = 0,
    barrier: Optional[Mapping[str, Any]] = None,
) -> Any:
    if doc is None or depth > 12:
        return doc
    fail_closed = bool(barrier.get("fail_closed")) if isinstance(barrier, Mapping) else False
    if fail_closed:
        if isinstance(doc, Mapping):
            return {}
        if isinstance(doc, list):
            return []
        return doc
    barrier_active = bool(barrier.get("barrier_active")) if isinstance(barrier, Mapping) else False
    if not blocked_ids and not barrier_active:
        return doc
    _rlf_mod = None
    if barrier:
        from components.life.scripts import v02_representation_lease_forget as _rlf_mod
    if isinstance(doc, Mapping):
        if _entry_hits_forget_barrier(doc, blocked_ids, barrier=barrier):
            return {}
        out: dict[str, Any] = {}
        for k, v in doc.items():
            sk = str(k)
            if _id_hits_forget_barrier(sk, blocked_ids, barrier=barrier, rlf_mod=_rlf_mod):
                continue
            if isinstance(v, Mapping) and _entry_hits_forget_barrier(v, blocked_ids, barrier=barrier):
                continue
            out[sk] = _filter_mapping_by_barrier(v, blocked_ids, depth=depth + 1, barrier=barrier)
        return out
    if isinstance(doc, list):
        kept: list[Any] = []
        for elem in doc:
            if isinstance(elem, str) and _id_hits_forget_barrier(
                elem, blocked_ids, barrier=barrier, rlf_mod=_rlf_mod
            ):
                continue
            if isinstance(elem, Mapping) and _entry_hits_forget_barrier(
                elem, blocked_ids, barrier=barrier
            ):
                continue
            kept.append(_filter_mapping_by_barrier(elem, blocked_ids, depth=depth + 1, barrier=barrier))
        return kept
    return doc


_COPRACTICE_SCALE_ZH: dict[str, str] = {
    "light_relay": "轻接力",
    "co_presence": "轻伴同在",
    "async_checkin": "异步小报平安",
    "pause_without_debt": "无债暂歇",
    "paused_no_debt": "无债暂歇",
    "quiet_checkin": "安静小问候",
}


def _format_v02_deep_surfaces(
    *,
    agency_doc: Optional[Mapping[str, Any]],
    crossmodal_doc: Optional[Mapping[str, Any]],
    runtime_doc: Optional[Mapping[str, Any]],
    include_private_ad: bool,
    include_private_cm: bool,
    now_dt: datetime,
    v02_signals: Optional[Mapping[str, Any]] = None,
    honest_ux_doc: Optional[Mapping[str, Any]] = None,
    include_private_hux: bool = True,
) -> Optional[str]:
    """极简一行 0.2 深水区自然提示（100% 零写，严禁泄漏任何后悔内容或未共享冲突）。"""
    bits: list[str] = []

    # 1. Runtime governance & migration (体面封存 / 主动联络节制 / 省电休眠 / 待复验技法)
    if isinstance(runtime_doc, Mapping):
        ret_blk = (
            runtime_doc.get("retirement_status")
            if isinstance(runtime_doc.get("retirement_status"), Mapping)
            else (
                runtime_doc.get("retirement")
                if isinstance(runtime_doc.get("retirement"), Mapping)
                else None
            )
        )
        if isinstance(ret_blk, Mapping):
            ret_st = str(ret_blk.get("status") or "ACTIVE").strip().upper()
            if ret_st and ret_st != "ACTIVE":
                f_note = _one_line(ret_blk.get("farewell_note_cn"), 20)
                if ret_st == "RETIRED_ARCHIVE_SEALED":
                    bits.append(
                        "已温和封存归档(只读保存·暂停后台认知"
                        + (f"·告别语:{f_note}" if f_note else "")
                        + ")"
                    )
                elif ret_st == "PENDING_CONFIRMATION":
                    bits.append(
                        "体面封存待二次确认(记忆只读保留"
                        + (f"·{f_note}" if f_note else "")
                        + ")"
                    )
                else:
                    bits.append(f"归档状态:{ret_st}")

        po_blk = (
            runtime_doc.get("proactive_outbound")
            if isinstance(runtime_doc.get("proactive_outbound"), Mapping)
            else None
        )
        if isinstance(po_blk, Mapping):
            po_enabled = po_blk.get("enabled") is True
            raw_pq = po_blk.get("pending_queue") if isinstance(po_blk.get("pending_queue"), list) else []
            queued_pq = [
                q
                for q in raw_pq
                if isinstance(q, Mapping)
                and str(q.get("status") or "QUEUED").strip().upper() == "QUEUED"
            ]
            if po_enabled or queued_pq:
                sent_cnt = int(po_blk.get("sent_today_count") or 0)
                d_cap = int(po_blk.get("daily_cap") or 2)
                q_start = _one_line(po_blk.get("quiet_start_hm"), 8)
                q_end = _one_line(po_blk.get("quiet_end_hm"), 8)
                po_parts = [
                    "已开启" if po_enabled else "已关闭",
                    f"今日{sent_cnt}/{d_cap}",
                ]
                if queued_pq:
                    po_parts.append(f"待阅{len(queued_pq)}条")
                if q_start and q_end:
                    po_parts.append(f"免打扰{q_start}-{q_end}")
                bits.append("主动联络:" + "·".join(po_parts))

        rm_blk = runtime_doc.get("runtime_mode") if isinstance(runtime_doc.get("runtime_mode"), Mapping) else None
        mode_cfg = runtime_doc.get("mode_config") if isinstance(runtime_doc.get("mode_config"), Mapping) else {}
        raw_mode = str(
            (rm_blk.get("health_state") if rm_blk else None)
            or (rm_blk.get("mode") if rm_blk else None)
            or mode_cfg.get("mode")
            or runtime_doc.get("mode")
            or ""
        ).strip().upper()
        pct = (
            rm_blk.get("configured_budget_scale_pct")
            if rm_blk and rm_blk.get("configured_budget_scale_pct") is not None
            else (rm_blk.get("budget_scale_pct") if rm_blk else mode_cfg.get("budget_scale_pct"))
        )
        if raw_mode in ("DORMANT", "DORMANT_NO_COGNITION"):
            bits.append("运行档位:休眠保存(暂停后台日常认知·醒后零假补写)")
        elif raw_mode in ("LOW_BUDGET", "CONSERVATION", "LOW_BUDGET_CONSERVATION"):
            pct_txt = f"{int(pct)}%" if isinstance(pct, (int, float)) and not isinstance(pct, bool) else "低预算"
            bits.append(f"运行档位:省电保守({pct_txt}·仅护在途与承诺·非身体疲惫)")
        elif raw_mode == "STALLED_OR_DEGRADED":
            bits.append("运行档位:后台通道积压降级(如实说明技术状态)")

        card = (
            runtime_doc.get("today_capability_card")
            if isinstance(runtime_doc.get("today_capability_card"), Mapping)
            else {}
        )
        recheck_list = card.get("needs_recheck") if isinstance(card.get("needs_recheck"), list) else []
        recheck_ids: list[str] = []
        for item in recheck_list[:2]:
            if isinstance(item, Mapping) and item.get("skill_id"):
                recheck_ids.append(_one_line(item.get("skill_id"), 18))
            elif isinstance(item, str) and item.strip():
                recheck_ids.append(_one_line(item, 18))
        if not recheck_ids and isinstance(runtime_doc.get("skills"), Mapping):
            for sk_id, sk_meta in runtime_doc["skills"].items():
                if isinstance(sk_meta, Mapping) and str(sk_meta.get("status") or "").upper() in (
                    "UNVALIDATED_AFTER_MIGRATION",
                    "SUSPENDED_AFTER_TRIAL_LOSS",
                    "PENDING_REVERIFY",
                ):
                    recheck_ids.append(_one_line(sk_id, 18))
                    if len(recheck_ids) >= 2:
                        break
        if recheck_ids:
            bits.append("待复验技法:" + "/".join(recheck_ids))

    # 2. Agency depth (看腻冷却领域、生效二阶小规矩；绝不拼后悔或未共享冲突！)
    if isinstance(agency_doc, Mapping):
        sat_domains: list[str] = []
        for pref in (agency_doc.get("preferences") or []):
            if not isinstance(pref, Mapping):
                continue
            if not include_private_ad and pref.get("shared") is False:
                continue
            is_sat = pref.get("saturated") is True or str(pref.get("satiation_state") or "").lower() == "saturated"
            if not is_sat:
                raw_sc = pref.get("satiation_score")
                if isinstance(raw_sc, (int, float)) and not isinstance(raw_sc, bool):
                    anchor_dt = _parse_iso(pref.get("last_satiation_at") or pref.get("updated_at"))
                    hrs = max(0.0, (now_dt - anchor_dt).total_seconds() / 3600.0) if anchor_dt else 0.0
                    decayed = float(raw_sc) * (0.5 ** (hrs / 16.0))
                    is_sat = decayed >= 0.70
            if is_sat:
                dom = _one_line(pref.get("domain") or pref.get("title"), 16)
                if dom and dom not in sat_domains:
                    sat_domains.append(dom)
        if sat_domains:
            bits.append("近期看腻歇息:" + "、".join(sat_domains[:2]))

        outcome_notes = []
        for episode in agency_doc.get("choice_episodes") or []:
            if not isinstance(episode, Mapping):
                continue
            outcome = episode.get("outcome")
            if not isinstance(outcome, Mapping):
                continue
            if not include_private_ad and not (episode.get("shared") is True and outcome.get("shared") is True):
                continue
            label = {"positive": "满意", "mixed": "感受复杂", "negative": "不满意", "uncertain": "还不确定"}.get(outcome.get("assessment"), "还不确定")
            outcome_notes.append(_one_line(episode.get("chosen"), 24) + "：" + label + "，" + _one_line(outcome.get("summary_cn"), 60))
            if len(outcome_notes) == 2:
                break
        if outcome_notes:
            bits.append("选择后的自述（非客观测量）:" + "；".join(outcome_notes))

        rule_titles: list[str] = []
        for rl in (agency_doc.get("second_order_rules") or []):
            if not isinstance(rl, Mapping):
                continue
            if str(rl.get("status") or "").lower() == "released":
                continue
            is_shared_rl = bool(rl.get("shared", False))
            if not include_private_ad and not is_shared_rl:
                continue
            r_title = _one_line(rl.get("title"), 18)
            r_win = _one_line(rl.get("trigger_window"), 12)
            if r_title:
                lbl = f"{r_title}({r_win})" if r_win else r_title
                if not is_shared_rl:
                    lbl += "[仅己见]"
                rule_titles.append(lbl)
                if len(rule_titles) >= 2:
                    break
        if rule_titles:
            bits.append("二阶小规矩:" + "、".join(rule_titles))

        # Only shared open incubations with novel clue ready_to_revisit; NEVER leak regret_reflections or unshared conflicts
        for inc in (agency_doc.get("open_incubations") or []):
            if not isinstance(inc, Mapping):
                continue
            is_shared_inc = bool(inc.get("shared", False))
            if not include_private_ad and not is_shared_inc:
                continue
            if str(inc.get("status") or "").lower() == "ready_to_revisit" and inc.get("topic"):
                t_lbl = _one_line(inc.get("topic"), 16)
                bits.append(f"慢孵化有新线索:「{t_lbl}」" + ("" if is_shared_inc else "[未公开]"))
                break

        # D01 placed memory cues (visible / non-occluded / non-removed / at spot only)
        raw_placed = agency_doc.get("placed_memory_cues")
        if isinstance(raw_placed, Mapping):
            cue_cand_list = list(raw_placed.get("active_cues") or [])
        elif isinstance(raw_placed, list):
            cue_cand_list = [
                c
                for c in raw_placed
                if isinstance(c, Mapping)
                and c.get("visible") is True
                and not bool(c.get("occluded", False))
                and not bool(c.get("removed", False))
                and not bool(c.get("moved_away", False))
                and bool(str(c.get("spot_id") or "").strip())
            ]
        else:
            cue_cand_list = []
        for pc in cue_cand_list:
            if not isinstance(pc, Mapping):
                continue
            if not include_private_ad and not bool(pc.get("shared", False)):
                continue
            c_txt = _one_line(pc.get("cue_text_cn") or pc.get("cue_id"), 18)
            sp_txt = _one_line(pc.get("spot_id"), 12)
            if c_txt:
                bits.append(f"桌面可见记忆线索({sp_txt or '屋里'}):{c_txt}")
                break

        # Wave A: open inquiries with partner clues, recent belief revisions,
        # recent rule enforcements, and pending partner commitment tradeoffs
        for inq in (agency_doc.get("inquiries") or []):
            if not isinstance(inq, Mapping):
                continue
            if str(inq.get("status") or "").upper() in ("CONCLUDED", "STOPPED"):
                continue
            if not include_private_ad and not bool(inq.get("shared", False)):
                continue
            p_clues = [c for c in (inq.get("partner_clues") or []) if isinstance(c, Mapping)]
            if not p_clues:
                continue
            clue_txt = _one_line(p_clues[-1].get("clue_text"), 20)
            q_txt = _one_line(inq.get("question"), 14)
            if clue_txt:
                bits.append(f"探究「{q_txt or '问题'}」伴侣线索:{clue_txt}")
                break

        for rev in (agency_doc.get("belief_revisions") or []):
            if not isinstance(rev, Mapping):
                continue
            if not include_private_ad and not bool(rev.get("shared", False)):
                continue
            rev_txt = _one_line(rev.get("revised_belief_cn"), 24)
            if rev_txt:
                bits.append(f"观点更新:{rev_txt}")
                break

        for enf in reversed(agency_doc.get("rule_enforcements") or []):
            if not isinstance(enf, Mapping):
                continue
            if not include_private_ad and not bool(enf.get("shared", False)):
                continue
            r_title = _one_line(enf.get("rule_title"), 14)
            c_title = _one_line(enf.get("candidate_title"), 14)
            if r_title:
                bits.append(f"规矩生效:{r_title}延后{c_title or '候选项'}")
                break

        for tr in (agency_doc.get("commitment_tradeoffs") or []):
            if not isinstance(tr, Mapping):
                continue
            if str(tr.get("status") or "").upper() != "PROPOSED_BY_PARTNER":
                continue
            if not include_private_ad and not bool(tr.get("shared", False)):
                continue
            r_lbl = _one_line(tr.get("resp_title") or tr.get("resp_id"), 14)
            val_txt = _one_line(tr.get("new_value_cn") or tr.get("conflict_note_cn"), 20)
            if r_lbl or val_txt:
                bits.append(f"伴侣提议承诺权衡({r_lbl or '承诺'}):{val_txt or '待商量'}")
                break

    # 3. Crossmodal (试色窗当前色块、共享或本人可见配色与未懂书签)
    if isinstance(crossmodal_doc, Mapping):
        pad = crossmodal_doc.get("color_trial_pad") if isinstance(crossmodal_doc.get("color_trial_pad"), Mapping) else {}
        swatches = pad.get("combined_swatches")
        if not isinstance(swatches, list):
            p_sw = pad.get("partner_swatches") if isinstance(pad.get("partner_swatches"), list) else []
            s_sw = pad.get("subject_swatches") if isinstance(pad.get("subject_swatches"), list) else []
            swatches = [*p_sw, *[x for x in s_sw if x not in p_sw]]
        if pad.get("active") is not False and swatches:
            sw_txt = "/".join(_one_line(s, 9) for s in swatches[:4] if _one_line(s, 9))
            if sw_txt:
                bits.append(f"试色窗:{sw_txt}(随意试色)")

        for st in (crossmodal_doc.get("palette_studies") or []):
            if not isinstance(st, Mapping) or st.get("source_available") is False:
                continue
            is_sh = bool(st.get("shared", False))
            if not include_private_cm and not is_sh:
                continue
            dom_hex = st.get("dominant_hex") if isinstance(st.get("dominant_hex"), list) else []
            if dom_hex and st.get("title"):
                bits.append(
                    f"读图配色:《{_one_line(st['title'], 14)}》({_one_line(dom_hex[0], 9)}·非亲历)"
                    + ("" if is_sh else "[未公开]")
                )
                break

        for mk in (crossmodal_doc.get("reading_uncertainty_marks") or []):
            if not isinstance(mk, Mapping) or str(mk.get("state") or "").lower() == "clarified":
                continue
            is_sh_mk = bool(mk.get("shared", False))
            if not include_private_cm and not is_sh_mk:
                continue
            if mk.get("book_title"):
                pg = mk.get("page")
                pg_str = f"P{pg}" if isinstance(pg, int) else ""
                bits.append(
                    f"未懂书签:《{_one_line(mk['book_title'], 14)}》{pg_str}"
                    + ("" if is_sh_mk else "[未公开]")
                )
                break

        for note in (crossmodal_doc.get("audio_notes") or []):
            if not isinstance(note, Mapping):
                continue
            is_sh_an = note.get("shared") is True
            if not include_private_cm and not is_sh_an:
                continue
            a_title = _one_line(note.get("title_cn") or note.get("title"), 18)
            if not a_title:
                continue
            tr_status = str(note.get("transcript_status") or "").strip().upper()
            tr_txt = _one_line(note.get("transcript_cn"), 22) if tr_status == "USER_SUPPLIED" else ""
            an_cue = f"声音便笺:{a_title}"
            if tr_txt:
                an_cue += f"「{tr_txt}」"
            if not is_sh_an:
                an_cue += "[未公开]"
            bits.append(an_cue)
            break

    # 4. Honest UX: pending partner rescaled co-practice proposal (F-189)
    if isinstance(honest_ux_doc, Mapping):
        cop_rows: list[Mapping[str, Any]] = []
        raw_cop_list = honest_ux_doc.get("rescaled_copractices")
        if isinstance(raw_cop_list, list):
            cop_rows.extend(r for r in raw_cop_list if isinstance(r, Mapping))
        raw_cop_map = honest_ux_doc.get("proposed_rescaled_copractices")
        if isinstance(raw_cop_map, Mapping):
            cop_rows.extend(r for _k, r in sorted(raw_cop_map.items()) if isinstance(r, Mapping))
        for crow in cop_rows:
            if str(crow.get("status") or "").strip().upper() != "PROPOSED_BY_PARTNER":
                continue
            if crow.get("subject_confirmed") is True:
                continue
            is_sh_cop = crow.get("shared") is True or crow.get("shared_with_partner") is True
            if not include_private_hux and not is_sh_cop:
                continue
            c_title = _one_line(crow.get("title_cn") or crow.get("title") or crow.get("practice_id"), 18)
            if not c_title:
                continue
            raw_sm = str(crow.get("scale_mode") or "").strip().lower()
            sm_zh = _COPRACTICE_SCALE_ZH.get(raw_sm, _one_line(raw_sm, 12))
            c_note = _one_line(crow.get("note_cn"), 18)
            c_sum = f"{c_title}({sm_zh})" if sm_zh else c_title
            if c_note:
                c_sum += f"·{c_note}"
            bits.append(f"伴侣提议缩减共同练习:{c_sum}")
            break

    if isinstance(v02_signals, Mapping):
        extra_recheck = [
            _one_line(s, 18)
            for s in (v02_signals.get("unvalidated_skills") or ())[:2]
            if _one_line(s, 18)
        ]
        if extra_recheck and not any(b.startswith("待复验技法:") for b in bits):
            bits.append("待复验技法:" + "/".join(extra_recheck))
        diverged_docs = [
            _one_line(d, 22)
            for d in (v02_signals.get("diverged_docs") or ())[:2]
            if _one_line(d, 22)
        ]
        if diverged_docs:
            bits.append("工作区文档外部有改动(未覆盖):" + "、".join(diverged_docs))
        matched_scraps = [
            _one_line(sc, 22)
            for sc in (v02_signals.get("matched_scraps") or ())[:1]
            if _one_line(sc, 22)
        ]
        if matched_scraps:
            bits.append(f"可参考旧边角:「{matched_scraps[0]}」")

    if not bits:
        return None
    return _truncate_section("- 0.2深水区感知：" + "；".join(bits[:10]), 380)


def _format_v02_skill_drift_and_ecology(
    *,
    skill_book_doc: Optional[Mapping[str, Any]],
    drift_doc: Optional[Mapping[str, Any]],
    ecology_doc: Optional[Mapping[str, Any]],
    include_private_rm: bool,
    include_private_eco: bool,
    v02_signals: Optional[Mapping[str, Any]] = None,
) -> Optional[str]:
    """Compact zero-write cue line for Skill Book, Personality Drift, Self-Claims, and Wave B1 Ecology."""
    bits: list[str] = []

    # 0. Period self-claim (F-076) from autobiography or drift state
    latest_claim: Optional[Mapping[str, Any]] = None
    if isinstance(v02_signals, Mapping) and isinstance(v02_signals.get("latest_self_claim"), Mapping):
        latest_claim = v02_signals["latest_self_claim"]
    if latest_claim is None:
        fallback_claims: list[Any] = []
        if isinstance(drift_doc, Mapping) and isinstance(drift_doc.get("self_claims"), list):
            fallback_claims = list(drift_doc["self_claims"])
        elif isinstance(skill_book_doc, Mapping):
            auto_sec = skill_book_doc.get("autobiography")
            if isinstance(auto_sec, Mapping) and isinstance(auto_sec.get("self_claims"), list):
                fallback_claims = list(auto_sec["self_claims"])
        for clm in reversed(fallback_claims):
            if not isinstance(clm, Mapping):
                continue
            is_sh_c = (
                clm.get("shared") is True
                or str(clm.get("visibility") or "").strip().lower() == "shared"
            )
            if not include_private_rm and not is_sh_c:
                continue
            stmt = _one_line(clm.get("statement") or clm.get("stance") or clm.get("claim_key"), 28)
            if stmt:
                latest_claim = {
                    "period_id": _one_line(clm.get("period_id"), 12),
                    "statement": stmt,
                    "shared": is_sh_c,
                }
                break
    if isinstance(latest_claim, Mapping):
        is_sh_c = bool(latest_claim.get("shared", False))
        if include_private_rm or is_sh_c:
            c_stmt = _one_line(latest_claim.get("statement"), 24)
            c_per = _one_line(latest_claim.get("period_id"), 12)
            if c_stmt:
                c_lbl = f"阶段自述({c_per}):{c_stmt}" if c_per else f"阶段自述:{c_stmt}"
                if not is_sh_c:
                    c_lbl += "[仅己见]"
                bits.append(c_lbl)

    # 1. Personal Skill Book (partner recheck requests, PRACTICED_MASTERY skills, pending patches)
    if isinstance(skill_book_doc, Mapping):
        raw_skills_sec = (
            skill_book_doc.get("skills")
            if isinstance(skill_book_doc.get("skills"), Mapping)
            else None
        )
        recheck_reqs = (
            skill_book_doc.get("recheck_requests")
            if isinstance(skill_book_doc.get("recheck_requests"), list)
            else (
                raw_skills_sec.get("recheck_requests")
                if raw_skills_sec and isinstance(raw_skills_sec.get("recheck_requests"), list)
                else []
            )
        )
        queued_methods: list[str] = []
        for req in reversed(recheck_reqs):
            if not isinstance(req, Mapping):
                continue
            if str(req.get("status") or "").upper() != "QUEUED":
                continue
            mid = _one_line(req.get("method_id"), 18)
            if mid and mid not in queued_methods:
                queued_methods.append(mid)
                if len(queued_methods) >= 2:
                    break
        if queued_methods:
            bits.append("伴侣请复验技法:" + "/".join(queued_methods))

        entries_seq: list[Any]
        if isinstance(skill_book_doc.get("entries"), list):
            entries_seq = list(skill_book_doc.get("entries") or [])
        elif raw_skills_sec and isinstance(raw_skills_sec.get("releases"), Mapping):
            entries_seq = list(raw_skills_sec["releases"].values())
        else:
            entries_seq = []
        mastery_labels: list[str] = []
        for ent in entries_seq:
            if not isinstance(ent, Mapping):
                continue
            if str(ent.get("attribution") or "").upper() != "PRACTICED_MASTERY":
                continue
            if str(ent.get("status") or "").upper() in ("RETIRED", "SUSPENDED"):
                continue
            lbl = _one_line(ent.get("title_cn") or ent.get("method_id"), 16)
            if lbl and lbl not in mastery_labels:
                mastery_labels.append(lbl)
                if len(mastery_labels) >= 2:
                    break
        if mastery_labels:
            bits.append("已练成技法:" + "、".join(mastery_labels))

        method_patches = (
            skill_book_doc.get("method_patches")
            if isinstance(skill_book_doc.get("method_patches"), list)
            else (
                raw_skills_sec.get("method_patches")
                if raw_skills_sec and isinstance(raw_skills_sec.get("method_patches"), list)
                else []
            )
        )
        for patch in reversed(method_patches):
            if not isinstance(patch, Mapping):
                continue
            if str(patch.get("retest_status") or "").upper() != "PENDING_RETEST":
                continue
            if not include_private_rm and patch.get("shared") is False:
                continue
            p_mid = _one_line(patch.get("method_id") or patch.get("patch_id"), 18)
            if p_mid:
                bits.append(f"待复测技法补丁:{p_mid}")
                break

    # 2. Personality Drift & Model Recheck
    if isinstance(drift_doc, Mapping):
        # Ch.24: carrier-continuity line whenever active_model.pending_recheck is True
        active_mod = drift_doc.get("active_model")
        if (
            isinstance(active_mod, Mapping) and active_mod.get("pending_recheck") is True
        ) or drift_doc.get("pending_recheck") is True:
            bits.insert(
                0,
                "刚切换底层模型:保持原有说话分寸与偏好，不把模型生涩算作关系疏远",
            )

        for pack in reversed(drift_doc.get("recheck_packs") or []):
            if not isinstance(pack, Mapping):
                continue
            if str(pack.get("status") or "").upper() != "OPEN":
                continue
            frm = _one_line(pack.get("from_model_id"), 12)
            tom = _one_line(pack.get("to_model_id"), 12)
            label = f"{frm}->{tom}" if (frm or tom) else _one_line(pack.get("recheck_id"), 14)
            if label:
                bits.append(f"换模型偏好复核待答:{label}")
                break

        for sh in reversed(drift_doc.get("standard_shifts") or []):
            if not isinstance(sh, Mapping):
                continue
            if str(sh.get("axis") or "").lower() != "partner_observation":
                continue
            if not include_private_rm and sh.get("shared") is False:
                continue
            dom = _one_line(sh.get("domain"), 12)
            obs_txt = _one_line(sh.get("new_stance_cn") or sh.get("observation_cn"), 20)
            if obs_txt:
                bits.append(f"伴侣留意品味变化({dom or '日常'}):{obs_txt}")
                break

        mat_status = str(drift_doc.get("maturity_status") or "").upper()
        if mat_status in ("GENTLE_SHIFT", "NOTABLE_SHIFT"):
            mat_lbl = _one_line(drift_doc.get("maturity_label_cn") or mat_status, 18)
            bits.append(f"近期性情变化:{mat_lbl}")

    # 3. Wave B1 Mid-scale Ecology (absence observations, opportunities, chains, partner sparks)
    if isinstance(ecology_doc, Mapping):
        abs_items: list[str] = []
        for obs in (ecology_doc.get("absence_observations") or []):
            if not isinstance(obs, Mapping):
                continue
            if not include_private_eco and obs.get("shared") is False:
                continue
            title = _one_line(obs.get("title_cn") or obs.get("item_id"), 14)
            if not title:
                continue
            kind = str(obs.get("kind") or "").upper()
            obs_place = _one_line(obs.get("observed_place_cn"), 10)
            exp_place = _one_line(obs.get("expected_place_cn"), 10)
            if kind == "MOVED_OBJECT" and obs_place:
                detail = f"挪到{obs_place}"
            elif kind == "SHOP_CLOSED_UNEXPECTED":
                detail = "暂未开门"
            elif exp_place:
                detail = f"原在{exp_place}未见"
            else:
                detail = "有变动"
            p_note = _one_line(obs.get("partner_note_cn"), 18) if obs.get("acknowledged_by_partner") else ""
            entry_txt = f"{title}({detail}" + (f"·伴侣注:{p_note}" if p_note else "") + ")"
            abs_items.append(entry_txt)
            if len(abs_items) >= 2:
                break
        if abs_items:
            bits.append("物件变动:" + "、".join(abs_items))

        for sp in (ecology_doc.get("partner_ecology_sparks") or []):
            if not isinstance(sp, Mapping):
                continue
            if not include_private_eco and sp.get("shared") is False:
                continue
            sp_txt = _one_line(sp.get("spark_text_cn") or sp.get("theme_cn"), 22)
            if sp_txt:
                bits.append(f"伴侣活动灵感:{sp_txt}")
                break

        for opp in (ecology_doc.get("autobiography_opportunities") or []):
            if not isinstance(opp, Mapping):
                continue
            if not include_private_eco and not bool(opp.get("shared", False)):
                continue
            idea = _one_line(opp.get("idea_title_cn"), 20)
            if idea:
                bits.append(f"旧事新契机:{idea}")
                break

        for ch in (ecology_doc.get("ecology_chains") or []):
            if not isinstance(ch, Mapping):
                continue
            if not include_private_eco and ch.get("shared") is False:
                continue
            theme = _one_line(ch.get("theme_cn"), 14)
            step = _one_line(ch.get("latest_step_kind"), 10)
            if theme:
                bits.append(f"活动延续链:{theme}({step or '进行中'})")
                break

    if not bits:
        return None
    return _truncate_section("- 0.2成长与生态：" + "；".join(bits[:9]), 360)


def _format_v02_world_lineage(
    *,
    world_lineage_doc: Optional[Mapping[str, Any]],
    include_private: bool,
) -> Optional[str]:
    """Compact zero-write cue line for Wave B2 Layered News, Carrier Adaptation, and Meaning Notes."""
    if not isinstance(world_lineage_doc, Mapping):
        return None
    bits: list[str] = []

    # 1. Carrier Capability Adaptation (only when non-desktop or restricted capabilities)
    carrier = world_lineage_doc.get("carrier_adaptation")
    if isinstance(carrier, Mapping):
        carrier_kind = str(carrier.get("carrier_kind") or "desktop_gui").strip()
        carrier_label = _one_line(carrier.get("carrier_label_cn") or carrier_kind, 14)
        raw_adaps = carrier.get("active_adaptations") if isinstance(carrier.get("active_adaptations"), list) else []
        restricted_codes: list[str] = []
        first_adj = ""
        for ad in raw_adaps:
            if not isinstance(ad, Mapping):
                continue
            code = str(ad.get("code") or "").strip().upper()
            if not code or code == "FULL_DESKTOP_CARRIER":
                continue
            restricted_codes.append(code)
            if not first_adj:
                first_adj = _one_line(ad.get("habit_adjustment_cn"), 24)
        is_non_desktop = bool(carrier.get("synced")) and carrier_kind != "desktop_gui"
        if restricted_codes or is_non_desktop:
            code_part = "/".join(restricted_codes[:3]) if restricted_codes else carrier_kind
            adj_part = f":{first_adj}" if first_adj else ""
            bits.append(f"载体适配({carrier_label}·{code_part}){adj_part}")

    # 2. Layered News Anti-Contamination (supports both HTTP dict shape & raw disk list shape)
    raw_layered = world_lineage_doc.get("layered_news")
    local_items: list[Mapping[str, Any]] = []
    ext_items: list[Mapping[str, Any]] = []
    hearsay_items: list[Mapping[str, Any]] = []
    if isinstance(raw_layered, Mapping):
        local_items = [x for x in (raw_layered.get("local_world_news") or []) if isinstance(x, Mapping)]
        ext_items = [x for x in (raw_layered.get("external_real_facts") or []) if isinstance(x, Mapping)]
        hearsay_items = [x for x in (raw_layered.get("unverified_hearsay") or []) if isinstance(x, Mapping)]
    elif isinstance(raw_layered, list):
        for item in raw_layered:
            if not isinstance(item, Mapping):
                continue
            layer = str(item.get("layer") or "").strip().upper()
            if layer == "LOCAL_WORLD_NEWS":
                local_items.append(item)
            elif layer == "EXTERNAL_REAL_FACT":
                ext_items.append(item)
            elif layer == "UNVERIFIED_HEARSAY":
                hearsay_items.append(item)

    def _pick_latest_headline(rows: Sequence[Mapping[str, Any]]) -> str:
        for row in reversed(rows):
            if not include_private and row.get("shared") is False:
                continue
            hl = _one_line(row.get("headline_cn") or row.get("title_cn") or row.get("summary_cn"), 22)
            if hl:
                return hl
        return ""

    local_hl = _pick_latest_headline(local_items)
    if local_hl:
        bits.append(f"[小镇虚构动态]{local_hl}")
    ext_hl = _pick_latest_headline(ext_items)
    if ext_hl:
        bits.append(f"[外部现实信息·独立于小镇勿混淆]{ext_hl}")
    hearsay_hl = _pick_latest_headline(hearsay_items)
    if hearsay_hl:
        bits.append(f"[口头听闻·未核证]{hearsay_hl}")

    # 3. Partner Meaning Notes & Meaning Versions
    for mn in reversed(world_lineage_doc.get("partner_meaning_notes") or []):
        if not isinstance(mn, Mapping):
            continue
        if not include_private and mn.get("shared") is False:
            continue
        st = _one_line(mn.get("subject_title_cn"), 12)
        nt = _one_line(mn.get("note_cn"), 20)
        if st or nt:
            bits.append(f"伴侣意义便笺({st or '旧物'}):{nt}")
            break

    for mv in reversed(world_lineage_doc.get("meaning_versions") or []):
        if not isinstance(mv, Mapping):
            continue
        if not include_private and mv.get("shared") is False:
            continue
        st = _one_line(mv.get("subject_title_cn"), 12)
        cur = _one_line(mv.get("current_meaning_cn"), 20)
        if st or cur:
            bits.append(f"意义演变({st or '旧物'}):{cur}")
            break

    if not bits:
        return None
    return _truncate_section("- 0.2信息分层与载体：" + "；".join(bits[:6]), 340)


_V05_SEASON_SOLAR_CUE_WORDS: tuple[str, ...] = (
    "节气",
    "时令",
    "四季",
    "换季",
    "天黑",
    "天亮",
    "日照",
    "日出",
    "日落",
    "冷暖",
    "天色",
    "春天",
    "春日",
    "夏天",
    "夏日",
    "秋天",
    "秋日",
    "冬天",
    "冬日",
    "小寒",
    "大寒",
    "立春",
    "雨水",
    "惊蛰",
    "春分",
    "清明",
    "谷雨",
    "立夏",
    "小满",
    "芒种",
    "夏至",
    "小暑",
    "大暑",
    "立秋",
    "处暑",
    "白露",
    "秋分",
    "寒露",
    "霜降",
    "立冬",
    "小雪",
    "大雪",
    "冬至",
)


def _format_v05_season_solar_cue(
    *,
    now_dt: datetime,
    v04_nb: Optional[Mapping[str, Any]],
    town_doc: Optional[Mapping[str, Any]],
    clean_incoming: str,
) -> str:
    """Return a <=60-char seasonal/solar-term cue strictly behind the Calm Gate."""
    try:
        from components.world.scripts import v05_season_solar_pulse as _ssp
    except Exception:  # noqa: BLE001
        try:
            import v05_season_solar_pulse as _ssp  # type: ignore[no-redef]
        except Exception:  # noqa: BLE001
            return ""

    explicit_season: Optional[str] = None
    if isinstance(v04_nb, Mapping):
        env_nb = v04_nb.get("environment") if isinstance(v04_nb.get("environment"), Mapping) else {}
        rev_nb = v04_nb.get("revision")
        nb_persisted = (
            (isinstance(rev_nb, int) and not isinstance(rev_nb, bool) and rev_nb > 0)
            or env_nb.get("updated_at") is not None
        )
        if nb_persisted:
            norm_nb = _ssp.normalize_season(env_nb.get("season") or v04_nb.get("season"))
            if norm_nb is not None:
                explicit_season = norm_nb

    town_active = isinstance(town_doc, Mapping) and bool(town_doc.get("state_exists"))
    if town_active and isinstance(town_doc, Mapping):
        wc = town_doc.get("world_context") if isinstance(town_doc.get("world_context"), Mapping) else {}
        norm_town = _ssp.normalize_season(wc.get("season"))
        if norm_town is not None:
            explicit_season = norm_town

    pulse = _ssp.project_season_solar_pulse(
        now_iso=now_dt,
        explicit_season=explicit_season,
    )
    solar_term = pulse.get("solar_term") if isinstance(pulse.get("solar_term"), Mapping) else {}
    is_term_day = bool(solar_term.get("is_term_day"))
    mentions_season = bool(clean_incoming) and _incoming_touches(
        clean_incoming, _V05_SEASON_SOLAR_CUE_WORDS
    )
    if not (is_term_day or town_active or mentions_season):
        return ""
    return _one_line(pulse.get("compact_context_cue_cn"), 60)


_V05_HOME_ZONE_ZH: dict[str, str] = {
    "desk": "书桌",
    "window_sill": "窗台",
    "bedside": "床头",
    "hearth_table": "茶桌",
    "entryway_shelf": "玄关架",
}


def _extract_v05_margin_note_text(entry: Any) -> str:
    if isinstance(entry, str):
        return _one_line_clean(entry, 28)
    if isinstance(entry, Mapping):
        return _one_line_clean(
            entry.get("note_cn")
            or entry.get("margin_note_cn")
            or entry.get("text")
            or entry.get("note"),
            28,
        )
    return ""


_V05_CATALOG_VENUE_SHORT_ZH: dict[str, str] = {
    "bookstore": "旧书铺",
    "old_bookshop": "旧书铺",
    "bookshop": "旧书铺",
    "cafe": "茶点铺",
    "bakery_corner": "面包铺",
    "bakery": "面包铺",
    "tea_shop": "茶点铺",
    "home_goods_store": "杂货亭",
    "convenience_store": "杂货亭",
    "post_office": "杂货亭",
    "craft_corner": "手作坊",
    "porch_market": "露台集",
    "coin_laundromat": "烘衣房",
    "hillside_overlook": "眺望台",
    "river_pier": "渡口",
    "blank_grove": "空坪",
}

_V05_NEIGHBOR_HEARSAY_CUES: tuple[tuple[str, str], ...] = (
    ("老周", "街坊老周"),
    ("周叔", "旧书铺周叔"),
    ("林姨", "面包铺林姨"),
    ("小陈", "烘衣房小陈"),
    ("苏姐", "巷口苏姐"),
    ("何叔", "渡口何叔"),
)


def _format_hearsay_provenance_bit(raw_source: Any, raw_body: Any) -> str:
    """Format one unverified hearsay cue (<= 55 chars) with explicit provenance prefix."""
    body = _one_line(raw_body, 140)
    if not body:
        return ""
    inferred_src = ""
    claim = body
    if body.startswith("听") and len(body) > 3:
        head_window = body[:22]
        for sep in ("说的：", "说的:", "说：", "说:"):
            if sep in head_window:
                idx = body.find(sep)
                inferred_src = body[1:idx].strip()
                claim = body[idx + len(sep) :].strip()
                break
    src_txt = _one_line_clean(raw_source, 10) or _one_line_clean(inferred_src, 10)
    if not src_txt:
        for needle, label in _V05_NEIGHBOR_HEARSAY_CUES:
            if needle in claim:
                src_txt = label
                break
    src_txt = src_txt or "街坊"
    for suffix in ("(未核实)", "（未核实）", "(待实地核实)", "（待实地核实）", "(未核实传闻)", "（未核实传闻）"):
        if claim.endswith(suffix):
            claim = claim[: -len(suffix)].rstrip(" ，,。；;")
    if claim.startswith("听说") and len(claim) > 2:
        claim = claim[2:].lstrip("：: ，,")
    claim = claim.strip()
    if not claim:
        return ""
    prefix = f"听{src_txt}说的:"
    tail_tag = "(未核实)"
    max_claim_len = max(6, 55 - len(prefix) - len(tail_tag))
    clean_claim = _one_line_clean(claim, max_claim_len)
    if not clean_claim:
        return ""
    rendered = f"{prefix}{clean_claim}{tail_tag}"
    return rendered[:55]


def _is_hearsay_already_verified(entry: Mapping[str, Any]) -> bool:
    if (
        entry.get("verified") is True
        or entry.get("verified_in_person") is True
        or entry.get("verified_firsthand") is True
    ):
        return True
    ep = str(entry.get("epistemic_status") or "").strip().lower()
    return ep in ("verified", "verified_firsthand", "firsthand", "refuted", "confirmed")


def _collect_v05_town_catalog_and_heresay_bits(
    day_root: Optional[Path | str],
    *,
    now_iso: Optional[str] = None,
) -> list[str]:
    """Pure 100% zero-write collector for catalog/events (<=75), third-space/courtesy (<=55) & hearsay (<=55)."""
    if day_root is None or not str(day_root).strip():
        return []
    try:
        raw_root = Path(str(day_root).strip()).expanduser()
        if raw_root.is_symlink() or not raw_root.is_dir():
            return []
    except OSError:
        return []

    resolved_root = raw_root
    try:
        from components.world.scripts import instance_paths as _ip
        resolved_root = _ip.resolve_instance_paths(raw_root).day_root
    except Exception:
        try:
            import instance_paths as _ip  # type: ignore[no-redef]
            resolved_root = _ip.resolve_instance_paths(raw_root).day_root
        except Exception:
            resolved_root = raw_root

    try:
        if resolved_root.is_symlink() or not resolved_root.is_dir():
            return []
    except OSError:
        return []

    def _is_reg_file(p: Path) -> bool:
        try:
            return not p.is_symlink() and p.is_file() and not p.parent.is_symlink()
        except OSError:
            return False

    active_root = (
        raw_root
        if (
            _is_reg_file(raw_root / "world" / "dynamic_content_catalog.json")
            or _is_reg_file(raw_root / "world" / "v05_living_town.json")
            or _is_reg_file(raw_root / "governance" / "v02_representation_lease_forget_state.json")
        )
        else resolved_root
    )

    try:
        from components.life.scripts import v02_representation_lease_forget as _rlf
    except Exception:
        try:
            import v02_representation_lease_forget as _rlf  # type: ignore[no-redef]
        except Exception:
            return []

    try:
        barrier = _rlf.load_unified_forget_barrier_readonly(active_root)
        if not isinstance(barrier, Mapping) or bool(barrier.get("fail_closed")):
            return []
        if resolved_root != active_root:
            barrier_res = _rlf.load_unified_forget_barrier_readonly(resolved_root)
            if not isinstance(barrier_res, Mapping) or bool(barrier_res.get("fail_closed")):
                return []
    except Exception:
        return []

    blocked_ids: set[str] = set(barrier.get("blocked_ids") or ())

    def _blocked(item_or_id: Any, *extra_ids: Any) -> bool:
        for ex in extra_ids:
            if isinstance(ex, str) and ex.strip():
                if _id_hits_forget_barrier(ex.strip(), blocked_ids, barrier=barrier, rlf_mod=_rlf):
                    return True
        if isinstance(item_or_id, str):
            return _id_hits_forget_barrier(item_or_id, blocked_ids, barrier=barrier, rlf_mod=_rlf)
        if isinstance(item_or_id, Mapping):
            if _entry_hits_forget_barrier(item_or_id, blocked_ids, barrier=barrier):
                return True
            for id_k in (
                "catalog_item_id",
                "item_id",
                "event_id",
                "store_id",
                "venue_id",
                "regular_id",
                "spot_id",
                "favor_id",
                "visit_id",
                "notice_id",
                "followup_id",
                "featured_catalog_item_id",
            ):
                val = item_or_id.get(id_k)
                if isinstance(val, str) and val.strip():
                    if _id_hits_forget_barrier(val.strip(), blocked_ids, barrier=barrier, rlf_mod=_rlf):
                        return True
        return False

    tz_bjt = timezone(timedelta(hours=8))
    parsed_now = _parse_iso(now_iso) if isinstance(now_iso, str) and now_iso.strip() else None
    eff_now_dt = parsed_now.astimezone(tz_bjt) if parsed_now is not None else datetime.now(tz_bjt)
    eff_now_iso = (
        now_iso.strip()
        if isinstance(now_iso, str) and now_iso.strip()
        else eff_now_dt.isoformat(timespec="seconds")
    )
    today_date_iso = eff_now_dt.strftime("%Y-%m-%d")

    out_bits: list[str] = []

    # 1. Dynamic content catalog: <= 2 in-stock items or 1 today event (<= 75 chars, with early-closing hint)
    cat_file = active_root / "world" / "dynamic_content_catalog.json"
    if _is_reg_file(cat_file):
        cat_items: list[Mapping[str, Any]] = []
        cat_events: list[Mapping[str, Any]] = []
        snap_loaded = False
        try:
            try:
                from components.world.scripts import world_content_catalog as _wcc
            except ImportError:
                import world_content_catalog as _wcc  # type: ignore[no-redef]
            snap_cat = _wcc.read_dynamic_catalog_zero_write(
                active_root, include_out_of_stock=False, now_iso=eff_now_iso
            )
            if isinstance(snap_cat, Mapping):
                if snap_cat.get("barrier_fail_closed"):
                    return []
                if snap_cat.get("exists"):
                    snap_loaded = True
                    cat_items = [x for x in (snap_cat.get("items") or []) if isinstance(x, Mapping)]
                    cat_events = [x for x in (snap_cat.get("events") or []) if isinstance(x, Mapping)]
        except Exception:
            snap_loaded = False

        if not snap_loaded:
            raw_cat = _read_json_readonly(cat_file)
            if isinstance(raw_cat, Mapping) and not _blocked(raw_cat):
                raw_it_sec = raw_cat.get("items")
                if isinstance(raw_it_sec, Mapping):
                    cat_items = [v for v in raw_it_sec.values() if isinstance(v, Mapping)]
                elif isinstance(raw_it_sec, list):
                    cat_items = [v for v in raw_it_sec if isinstance(v, Mapping)]
                raw_ev_sec = raw_cat.get("events")
                if isinstance(raw_ev_sec, Mapping):
                    cat_events = [v for v in raw_ev_sec.values() if isinstance(v, Mapping)]
                elif isinstance(raw_ev_sec, list):
                    cat_events = [v for v in raw_ev_sec if isinstance(v, Mapping)]

        valid_stock_items: list[tuple[str, int, str]] = []
        for idx_i, it in enumerate(cat_items):
            if _blocked(it):
                continue
            raw_stock = it.get("stock_remaining") if it.get("stock_remaining") is not None else it.get("stock")
            if isinstance(raw_stock, bool) or not isinstance(raw_stock, (int, float)) or int(raw_stock) <= 0:
                continue
            if parsed_now is not None:
                av_from = _parse_iso(it.get("available_from"))
                if av_from is not None and eff_now_dt < av_from:
                    continue
                av_until = _parse_iso(it.get("available_until"))
                if av_until is not None and eff_now_dt > av_until:
                    continue
            i_name = _one_line_clean(it.get("name_cn") or it.get("name") or it.get("title_cn"), 11)
            if not i_name:
                continue
            st_raw = str(it.get("store_id") or "").strip()
            st_zh = _V05_CATALOG_VENUE_SHORT_ZH.get(st_raw, "")
            label_i = f"{st_zh}「{i_name}」" if st_zh and st_zh not in i_name else f"「{i_name}」"
            sort_ts = str(it.get("updated_at") or it.get("registered_at") or "")
            valid_stock_items.append((sort_ts, idx_i, label_i))

        valid_stock_items.sort(key=lambda row: (row[0], row[1]), reverse=True)
        picked_items: list[str] = []
        for _ts, _idx, lbl in valid_stock_items:
            if lbl not in picked_items:
                picked_items.append(lbl)
            if len(picked_items) >= 2:
                break

        early_closing_cue = ""
        early_closing_with_reason = ""
        activity_cue = ""
        for ev in cat_events:
            if _blocked(ev):
                continue
            tpl = str(ev.get("template_id") or ev.get("event_kind") or ev.get("kind") or "").strip().lower()
            v_raw = str(ev.get("venue_id") or ev.get("store_id") or "").strip()
            v_zh = _V05_CATALOG_VENUE_SHORT_ZH.get(v_raw, _one_line_clean(v_raw, 6) or "铺面")
            if tpl == "early_closing" or ev.get("closed_from_hhmm"):
                ev_date = str(ev.get("date_iso") or "").strip()[:10]
                if parsed_now is not None and ev_date and ev_date != today_date_iso:
                    continue
                hhmm = _one_line_clean(ev.get("closed_from_hhmm") or ev.get("start_at"), 5)
                reason_cn = _one_line_clean(ev.get("reason_notice_cn") or ev.get("description_cn"), 10)
                early_closing_cue = f"{v_zh}{hhmm}提前打烊" if hhmm else f"{v_zh}今日提前打烊"
                early_closing_with_reason = (
                    f"{early_closing_cue}({reason_cn})" if reason_cn else early_closing_cue
                )
            else:
                if parsed_now is not None:
                    ev_end = _parse_iso(ev.get("end_at"))
                    if ev_end is not None and eff_now_dt > ev_end:
                        continue
                    ev_start = _parse_iso(ev.get("start_at"))
                    if ev_start is not None and ev_start.astimezone(tz_bjt).strftime("%Y-%m-%d") > today_date_iso:
                        continue
                ev_title = _one_line_clean(ev.get("title_cn") or ev.get("description_cn"), 13)
                if ev_title:
                    activity_cue = (
                        f"今日活动:{v_zh}{ev_title}"
                        if v_zh and v_zh not in ev_title
                        else f"今日活动:{ev_title}"
                    )

        cat_parts: list[str] = []
        if picked_items:
            cat_parts.append("在架新品:" + "、".join(picked_items[:2]))
        if activity_cue:
            if not picked_items:
                cat_parts.append(activity_cue)
            else:
                probe_all = "，".join(
                    cat_parts + [activity_cue] + ([early_closing_cue] if early_closing_cue else [])
                )
                if len(probe_all) <= 75:
                    cat_parts.append(activity_cue)
                elif len(picked_items) == 2:
                    probe_one = "，".join(
                        [f"在架新品:{picked_items[0]}", activity_cue]
                        + ([early_closing_cue] if early_closing_cue else [])
                    )
                    if len(probe_one) <= 75:
                        cat_parts = [f"在架新品:{picked_items[0]}", activity_cue]
        if early_closing_cue:
            if not cat_parts and len(early_closing_with_reason) <= 75:
                cat_parts.append(early_closing_with_reason)
            else:
                if cat_parts and len("，".join(cat_parts + [early_closing_cue])) > 75:
                    avail = max(10, 75 - len(early_closing_cue) - 1)
                    cat_parts = [_one_line_clean("，".join(cat_parts), avail)]
                cat_parts.append(early_closing_cue)

        if cat_parts:
            out_bits.append(_one_line_clean("，".join(cat_parts), 75))

    # 2. Third space / non-monetary regular privilege from v05_living_town.json (<= 55 chars)
    lt_file = active_root / "world" / "v05_living_town.json"
    raw_lt: Optional[dict[str, Any]] = _read_json_readonly(lt_file) if _is_reg_file(lt_file) else None
    lt_proj: Optional[Mapping[str, Any]] = None
    if isinstance(raw_lt, Mapping) and raw_lt.get("state_exists") is not False and not _blocked(raw_lt):
        try:
            try:
                from components.world.scripts import v05_living_town_engine as _lt_eng
            except ImportError:
                import v05_living_town_engine as _lt_eng  # type: ignore[no-redef]
            reader_3sp = getattr(_lt_eng, "read_third_spaces_and_acquaintances_zero_write", None)
            if callable(reader_3sp):
                cand_proj = reader_3sp(active_root, now_iso=eff_now_iso)
                if isinstance(cand_proj, Mapping):
                    if cand_proj.get("barrier_fail_closed") or cand_proj.get("forget_barrier_fail_closed"):
                        return []
                    lt_proj = cand_proj
        except Exception:
            lt_proj = None

        privilege_or_space_bit = ""

        # 2a) Prefer earned/explicit acquaintance courtesy (non-monetary privilege)
        raw_regs = raw_lt.get("regulars") if isinstance(raw_lt.get("regulars"), Mapping) else {}
        raw_acqs_list = raw_lt.get("acquaintances") if isinstance(raw_lt.get("acquaintances"), list) else []
        raw_ef = raw_lt.get("economy_and_favors") if isinstance(raw_lt.get("economy_and_favors"), Mapping) else {}

        if isinstance(lt_proj, Mapping) and isinstance(lt_proj.get("acquaintances"), list):
            for acq in lt_proj["acquaintances"]:
                if not isinstance(acq, Mapping) or _blocked(acq, acq.get("regular_id")):
                    continue
                rid = str(acq.get("regular_id") or "").strip()
                raw_reg_row = raw_regs.get(rid) if isinstance(raw_regs.get(rid), Mapping) else {}
                if isinstance(raw_reg_row, Mapping) and _blocked(raw_reg_row, rid):
                    continue
                has_explicit_priv = bool(
                    int(acq.get("favor_count") or 0) > 0
                    or (isinstance(raw_reg_row, Mapping) and (
                        raw_reg_row.get("unlocked_courtesy_cn")
                        or raw_reg_row.get("favor_logs")
                        or raw_reg_row.get("favors")
                        or raw_reg_row.get("privilege_hints_cn")
                        or raw_reg_row.get("familiarity_notes")
                    ))
                    or any(
                        isinstance(x, Mapping) and str(x.get("regular_id") or "") == rid
                        for x in raw_acqs_list
                    )
                )
                if not has_explicit_priv:
                    continue
                a_name = _one_line_clean(acq.get("name_cn") or rid, 10)
                for h_raw in acq.get("privilege_hints_cn") or ():
                    if not isinstance(h_raw, str) or not h_raw.strip() or _blocked(h_raw):
                        continue
                    h_clean = _one_line_clean(h_raw, 36)
                    if h_clean:
                        prefix_a = f"熟脸特权:{a_name}·" if a_name and a_name not in h_clean else "熟脸特权:"
                        privilege_or_space_bit = _one_line_clean(
                            prefix_a + _one_line_clean(h_raw, max(10, 55 - len(prefix_a))), 55
                        )
                        break
                if privilege_or_space_bit:
                    break

        if not privilege_or_space_bit:
            # Check raw regulars / acquaintances / recent_favors directly
            cand_reg_rows: list[tuple[str, Mapping[str, Any]]] = []
            for r_id, r_doc in raw_regs.items():
                if isinstance(r_doc, Mapping):
                    cand_reg_rows.append((str(r_id), r_doc))
            for idx_a, a_doc in enumerate(raw_acqs_list):
                if isinstance(a_doc, Mapping):
                    cand_reg_rows.append((str(a_doc.get("regular_id") or f"acq_{idx_a}"), a_doc))
            for r_id, r_doc in cand_reg_rows:
                if _blocked(r_doc, r_id):
                    continue
                r_name = _one_line_clean(r_doc.get("name_cn"), 10)
                priv_candidates: list[Any] = []
                if r_doc.get("unlocked_courtesy_cn"):
                    priv_candidates.append(r_doc.get("unlocked_courtesy_cn"))
                for seq_k in ("privilege_hints_cn", "favor_logs", "favors"):
                    seq_v = r_doc.get(seq_k)
                    if isinstance(seq_v, list):
                        priv_candidates.extend(reversed(seq_v))
                for pc in priv_candidates:
                    if isinstance(pc, Mapping):
                        if _blocked(pc):
                            continue
                        pc_txt = pc.get("courtesy_cn") or pc.get("note_cn") or pc.get("description_cn")
                    else:
                        pc_txt = pc
                    if isinstance(pc_txt, str) and pc_txt.strip() and not _blocked(pc_txt):
                        prefix_r = f"熟脸特权:{r_name}·" if r_name and r_name not in pc_txt else "熟脸特权:"
                        privilege_or_space_bit = _one_line_clean(
                            prefix_r + _one_line_clean(pc_txt, max(10, 55 - len(prefix_r))), 55
                        )
                        break
                if privilege_or_space_bit:
                    break

        if not privilege_or_space_bit and isinstance(raw_ef.get("recent_favors"), list):
            for fav in reversed(raw_ef["recent_favors"]):
                if not isinstance(fav, Mapping) or _blocked(fav, fav.get("favor_id"), fav.get("regular_id")):
                    continue
                f_txt = fav.get("courtesy_cn") or fav.get("note_cn") or fav.get("favor_label_cn")
                f_name = _one_line_clean(fav.get("regular_name_cn"), 10)
                if isinstance(f_txt, str) and f_txt.strip() and not _blocked(f_txt):
                    prefix_f = f"熟脸特权:{f_name}·" if f_name and f_name not in f_txt else "熟脸特权:"
                    privilege_or_space_bit = _one_line_clean(
                        prefix_f + _one_line_clean(f_txt, max(10, 55 - len(prefix_f))), 55
                    )
                    break

        # 2b) Third space cue (visited third space first, then weather-matched open third space)
        if not privilege_or_space_bit:
            raw_ts = raw_lt.get("third_spaces") if isinstance(raw_lt.get("third_spaces"), Mapping) else {}
            if isinstance(raw_ts.get("recent_third_space_visits"), list):
                for vis in reversed(raw_ts["recent_third_space_visits"]):
                    if not isinstance(vis, Mapping) or _blocked(vis, vis.get("visit_id"), vis.get("spot_id")):
                        continue
                    sp_name = _one_line_clean(
                        vis.get("spot_name_cn")
                        or _V05_CATALOG_VENUE_SHORT_ZH.get(str(vis.get("spot_id") or ""), ""),
                        10,
                    )
                    v_note = _one_line_clean(vis.get("note_cn") or vis.get("ambiance_cn"), 36)
                    if sp_name and v_note:
                        prefix_v = f"第三空间:{sp_name}·" if sp_name not in v_note else "第三空间:"
                        privilege_or_space_bit = _one_line_clean(
                            prefix_v + _one_line_clean(v_note, max(10, 55 - len(prefix_v))), 55
                        )
                        break

        if not privilege_or_space_bit and isinstance(lt_proj, Mapping):
            ts_proj = lt_proj.get("third_spaces") if isinstance(lt_proj.get("third_spaces"), Mapping) else {}
            weather_now = str(lt_proj.get("weather") or "clear").strip().lower()
            spot_order = (
                ("coin_laundromat", "river_pier", "blank_grove", "hillside_overlook")
                if weather_now in ("rain", "heavy_rain", "shower", "drizzle", "humid_plum_rain", "snow")
                else ("hillside_overlook", "coin_laundromat", "river_pier", "blank_grove")
            )
            chosen_sp: Optional[Mapping[str, Any]] = None
            for sp_id in spot_order:
                sp_doc = ts_proj.get(sp_id)
                if not isinstance(sp_doc, Mapping) or _blocked(sp_doc, sp_id):
                    continue
                if int(sp_doc.get("visit_count") or 0) > 0:
                    chosen_sp = sp_doc
                    break
            if chosen_sp is None:
                for sp_id in spot_order:
                    sp_doc = ts_proj.get(sp_id)
                    if isinstance(sp_doc, Mapping) and sp_doc.get("open_now", True) and not _blocked(sp_doc, sp_id):
                        chosen_sp = sp_doc
                        break
            if isinstance(chosen_sp, Mapping):
                sp_name = _one_line_clean(chosen_sp.get("name_cn") or chosen_sp.get("spot_id"), 10)
                w_hint = _one_line_clean(chosen_sp.get("weather_hint_cn") or chosen_sp.get("ambiance_cn"), 38)
                if sp_name and w_hint:
                    prefix_s = f"第三空间:{sp_name}·"
                    privilege_or_space_bit = _one_line_clean(
                        prefix_s + _one_line_clean(w_hint, max(10, 55 - len(prefix_s))), 55
                    )

        if not privilege_or_space_bit and isinstance(raw_lt.get("third_spaces"), Mapping):
            raw_ts_map = raw_lt["third_spaces"]
            for sp_id in ("coin_laundromat", "hillside_overlook", "river_pier", "blank_grove"):
                sp_doc = raw_ts_map.get(sp_id)
                if not isinstance(sp_doc, Mapping) or _blocked(sp_doc, sp_id):
                    continue
                sp_name = _one_line_clean(
                    sp_doc.get("name_cn") or _V05_CATALOG_VENUE_SHORT_ZH.get(sp_id, sp_id), 10
                )
                sp_hint = _one_line_clean(
                    sp_doc.get("weather_hint_cn") or sp_doc.get("ambiance_cn") or sp_doc.get("note_cn"), 38
                )
                if sp_name and sp_hint:
                    prefix_s = f"第三空间:{sp_name}·"
                    privilege_or_space_bit = _one_line_clean(
                        prefix_s + _one_line_clean(sp_hint, max(10, 55 - len(prefix_s))), 55
                    )
                    break

        if privilege_or_space_bit:
            out_bits.append(_one_line_clean(privilege_or_space_bit, 55))

    # 3. Unverified neighborhood hearsay with explicit provenance prefix (<= 55 chars)
    hearsay_bit = ""
    if isinstance(raw_lt, Mapping) and raw_lt.get("state_exists") is not False and not _blocked(raw_lt):
        for hs_key in ("hearsay_notes", "chalkboard_hearsay", "gossip", "hearsay", "rumors"):
            hs_list = raw_lt.get(hs_key)
            if not isinstance(hs_list, list):
                continue
            for hs_entry in reversed(hs_list):
                if isinstance(hs_entry, Mapping):
                    if _is_hearsay_already_verified(hs_entry):
                        continue
                    if _blocked(hs_entry, hs_entry.get("note_id"), hs_entry.get("id")):
                        continue
                    raw_src = (
                        hs_entry.get("hearsay_source_cn")
                        or hs_entry.get("source_cn")
                        or hs_entry.get("speaker_cn")
                        or hs_entry.get("hearsay_from")
                        or hs_entry.get("source_name")
                    )
                    raw_txt = (
                        hs_entry.get("text_cn")
                        or hs_entry.get("note_cn")
                        or hs_entry.get("rumor_cn")
                        or hs_entry.get("claim_cn")
                        or hs_entry.get("summary_cn")
                    )
                    cand_hs = _format_hearsay_provenance_bit(raw_src, raw_txt)
                    if cand_hs:
                        hearsay_bit = cand_hs
                        break
                elif isinstance(hs_entry, str) and hs_entry.strip() and not _blocked(hs_entry):
                    cand_hs = _format_hearsay_provenance_bit(None, hs_entry)
                    if cand_hs:
                        hearsay_bit = cand_hs
                        break
            if hearsay_bit:
                break

        if not hearsay_bit and isinstance(raw_lt.get("bulletin_followups"), list):
            for notice in reversed(raw_lt["bulletin_followups"]):
                if not isinstance(notice, Mapping) or _blocked(notice, notice.get("notice_id")):
                    continue
                n_title = _one_line_clean(notice.get("title_cn"), 18)
                fus = notice.get("followups")
                if not isinstance(fus, list):
                    continue
                for fu in reversed(fus):
                    if not isinstance(fu, Mapping):
                        continue
                    fu_id = str(fu.get("followup_id") or "").strip()
                    if fu_id == "fu_starter_1":
                        continue
                    if _is_hearsay_already_verified(fu) or _blocked(fu, fu_id):
                        continue
                    a_side = str(fu.get("author_side") or "town").strip().lower()
                    if a_side == "subject":
                        continue
                    fu_txt = _one_line(fu.get("followup_cn") or fu.get("text_cn"), 80)
                    if not fu_txt:
                        continue
                    merged_body = f"{n_title}，{fu_txt}" if (n_title and n_title not in fu_txt) else fu_txt
                    raw_src = (
                        fu.get("hearsay_source_cn")
                        or fu.get("source_cn")
                        or notice.get("hearsay_source_cn")
                        or ("同行伴侣" if a_side == "partner" else None)
                    )
                    cand_hs = _format_hearsay_provenance_bit(raw_src, merged_body)
                    if cand_hs:
                        hearsay_bit = cand_hs
                        break
                if hearsay_bit:
                    break

    if not hearsay_bit:
        nb_file = active_root / "world" / "v04_neighborhood_state.json"
        nb_doc = _read_json_readonly(nb_file) if _is_reg_file(nb_file) else None
        if isinstance(nb_doc, Mapping) and not _blocked(nb_doc):
            nb_hs_list = nb_doc.get("npc_errands_and_hearsay")
            if isinstance(nb_hs_list, list):
                for nh in reversed(nb_hs_list):
                    if not isinstance(nh, Mapping):
                        continue
                    if str(nh.get("kind") or "hearsay").strip().lower() != "hearsay":
                        continue
                    if _is_hearsay_already_verified(nh) or _blocked(nh, nh.get("entry_id"), nh.get("id"), nh.get("npc_id")):
                        continue
                    raw_src = (
                        nh.get("hearsay_source_cn")
                        or nh.get("hearsay_from")
                        or nh.get("npc_label_cn")
                        or nh.get("source_name")
                    )
                    raw_txt = nh.get("text_cn") or nh.get("summary_cn") or nh.get("note_cn") or nh.get("claim_cn")
                    cand_hs = _format_hearsay_provenance_bit(raw_src, raw_txt)
                    if cand_hs:
                        hearsay_bit = cand_hs
                        break

            if not hearsay_bit and int(nb_doc.get("revision") or 0) > 0:
                pub = nb_doc.get("public_life") if isinstance(nb_doc.get("public_life"), Mapping) else {}
                bs = pub.get("bookstore") if isinstance(pub.get("bookstore"), Mapping) else {}
                sl = bs.get("shopkeeper_life") if isinstance(bs.get("shopkeeper_life"), Mapping) else {}
                cr = pub.get("cafe_resident") if isinstance(pub.get("cafe_resident"), Mapping) else {}
                for rumor_src_list in (sl.get("heard_rumors"), cr.get("heard_rumors")):
                    if not isinstance(rumor_src_list, list):
                        continue
                    for rm in reversed(rumor_src_list):
                        if not isinstance(rm, Mapping):
                            continue
                        if rm.get("verified_firsthand") is not False and _is_hearsay_already_verified(rm):
                            continue
                        if rm.get("verified_firsthand") is True:
                            continue
                        if _blocked(rm, rm.get("rumor_id"), rm.get("id")):
                            continue
                        cand_hs = _format_hearsay_provenance_bit(
                            rm.get("source_name") or rm.get("hearsay_source_cn"),
                            rm.get("claim_cn") or rm.get("text_cn"),
                        )
                        if cand_hs:
                            hearsay_bit = cand_hs
                            break
                    if hearsay_bit:
                        break

    if not hearsay_bit:
        for enc_rel in (
            ("phone", "v03_encounters.json"),
            ("state", "v03_epistemic_encounters.json"),
        ):
            enc_file = active_root.joinpath(*enc_rel)
            if not _is_reg_file(enc_file):
                continue
            enc_doc = _read_json_readonly(enc_file)
            if not isinstance(enc_doc, Mapping) or _blocked(enc_doc):
                continue
            for row in reversed(list(enc_doc.get("npc_errands_and_hearsay") or enc_doc.get("npc_entries") or [])):
                if not isinstance(row, Mapping):
                    continue
                if str(row.get("kind") or "").strip().lower() != "hearsay":
                    continue
                if _is_hearsay_already_verified(row) or _blocked(row, row.get("entry_id"), row.get("npc_id")):
                    continue
                cand_hs = _format_hearsay_provenance_bit(
                    row.get("hearsay_source_cn") or row.get("npc_label_cn"),
                    row.get("summary_cn") or row.get("text_cn"),
                )
                if cand_hs:
                    hearsay_bit = cand_hs
                    break
            if hearsay_bit:
                break

    if hearsay_bit:
        out_bits.append(hearsay_bit[:55])

    return out_bits


def _format_v05_town_catalog_and_heresay_snippet(
    day_root: Optional[Path | str],
    *,
    now_iso: Optional[str] = None,
) -> str:
    """Return 100% zero-write town catalog/activity (<=75), third-space/courtesy (<=55) & hearsay (<=55) snippet."""
    bits = _collect_v05_town_catalog_and_heresay_bits(day_root, now_iso=now_iso)
    if not bits:
        return ""
    return "；".join(bits)


_format_v05_town_catalog_and_hearsay_snippet = _format_v05_town_catalog_and_heresay_snippet


def _collect_active_inquiry_cues_zero_write(
    day_root: Optional[Path | str] = None,
    *,
    agency_doc: Optional[Mapping[str, Any]] = None,
    include_private: bool = True,
    now_iso: Optional[str] = None,
    blocked_ids: Optional[set[str]] = None,
    barrier: Optional[Mapping[str, Any]] = None,
) -> list[str]:
    """Wave 34A zero-write active OPEN/INVESTIGATING inquiry cues (<= 2 items, <= 48 chars/item)."""
    eff_barrier: Mapping[str, Any] = barrier if isinstance(barrier, Mapping) else {}
    eff_blocked: set[str] = set(blocked_ids or ())
    rlf_mod: Any = None
    try:
        try:
            from components.life.scripts import v02_representation_lease_forget as rlf_mod  # type: ignore[no-redef]
        except ImportError:
            import v02_representation_lease_forget as rlf_mod  # type: ignore[no-redef]
    except Exception:
        rlf_mod = None

    resolved_root: Optional[Path] = None
    if day_root is not None and str(day_root).strip():
        try:
            cand_root = Path(str(day_root).strip()).expanduser()
            if not cand_root.is_symlink() and cand_root.is_dir():
                resolved_root = cand_root
                try:
                    from components.world.scripts import instance_paths as _ip
                    ip_root = _ip.resolve_instance_paths(cand_root).day_root
                    if not ip_root.is_symlink() and ip_root.is_dir() and (
                        (ip_root / "state" / "v02_agency_depth_state.json").is_file()
                        and not (cand_root / "state" / "v02_agency_depth_state.json").is_file()
                    ):
                        resolved_root = ip_root
                except Exception:
                    pass
        except OSError:
            resolved_root = None

    if not eff_barrier and resolved_root is not None and rlf_mod is not None:
        try:
            loaded_b = rlf_mod.load_unified_forget_barrier_readonly(resolved_root)
            if isinstance(loaded_b, Mapping):
                eff_barrier = loaded_b
        except Exception:
            return []

    if eff_barrier.get("fail_closed"):
        return []
    if isinstance(eff_barrier.get("blocked_ids"), (set, frozenset, list, tuple)):
        eff_blocked.update(str(x).strip() for x in eff_barrier["blocked_ids"] if str(x).strip())

    inquiries_raw: list[Any] = []
    loaded_from_engine = False
    if resolved_root is not None:
        ad_state_path = resolved_root / "state" / "v02_agency_depth_state.json"
        try:
            has_ad_file = not ad_state_path.is_symlink() and ad_state_path.is_file()
        except OSError:
            has_ad_file = False
        if has_ad_file:
            try:
                try:
                    from components.life.scripts import v02_agency_depth_engine as _ade
                except ImportError:
                    import v02_agency_depth_engine as _ade  # type: ignore[no-redef]
                proj_ad = _ade.project_v02_agency_depth(
                    resolved_root,
                    has_subject_capability=bool(include_private),
                    now_iso=now_iso,
                )
                if isinstance(proj_ad, Mapping) and isinstance(proj_ad.get("inquiries"), list):
                    inquiries_raw = list(proj_ad["inquiries"])
                    loaded_from_engine = True
            except Exception:
                loaded_from_engine = False
            if not loaded_from_engine:
                raw_ad_disk = _read_json_readonly(ad_state_path)
                if isinstance(raw_ad_disk, Mapping) and isinstance(raw_ad_disk.get("inquiries"), list):
                    inquiries_raw = list(raw_ad_disk["inquiries"])

    if not inquiries_raw and isinstance(agency_doc, Mapping) and isinstance(agency_doc.get("inquiries"), list):
        inquiries_raw = list(agency_doc["inquiries"])

    cues: list[str] = []
    for inq in inquiries_raw:
        if not isinstance(inq, Mapping):
            continue
        st = str(inq.get("status") or "").strip().upper()
        if st not in ("OPEN", "INVESTIGATING"):
            continue
        if not include_private and not bool(inq.get("shared", False)):
            continue
        if _entry_hits_forget_barrier(inq, eff_blocked, barrier=eff_barrier):
            continue
        inq_id = str(inq.get("inquiry_id") or "").strip()
        if inq_id and _id_hits_forget_barrier(inq_id, eff_blocked, barrier=eff_barrier, rlf_mod=rlf_mod):
            continue

        raw_notes = inq.get("evidence_notes")
        if isinstance(raw_notes, list):
            valid_notes = [
                n
                for n in raw_notes
                if isinstance(n, Mapping) and not _entry_hits_forget_barrier(n, eff_blocked, barrier=eff_barrier)
            ]
            clue_n = len(valid_notes)
        elif isinstance(inq.get("evidence_count"), int) and not isinstance(inq.get("evidence_count"), bool):
            clue_n = max(0, int(inq["evidence_count"]))
        else:
            clue_n = 0

        prefix = "正在琢磨:「"
        suffix = f"」(已攒{clue_n}条线索)"
        max_q_chars = max(4, 48 - len(prefix) - len(suffix))
        q_clean = _one_line_clean(inq.get("question"), max_q_chars)
        if not q_clean:
            continue
        formatted = f"{prefix}{q_clean}{suffix}"[:48]
        if formatted not in cues:
            cues.append(formatted)
        if len(cues) >= 2:
            break
    return cues


_V05_WEATHER_SHORT_ZH: dict[str, str] = {
    "clear": "晴朗",
    "sunny": "晴朗",
    "partly_cloudy": "多云",
    "cloudy": "阴天",
    "overcast": "阴天",
    "rain": "阴雨",
    "rainy": "阴雨",
    "drizzle": "小雨",
    "shower": "阵雨",
    "heavy_rain": "大雨",
    "downpour": "大雨",
    "humid_plum_rain": "梅雨",
    "sea_gale": "海风骤雨",
    "storm": "风雨",
    "typhoon": "台风",
    "thunder_blackout": "雷雨",
    "fog": "晨雾",
    "mist": "薄雾",
    "coastal_mist": "海雾",
    "sea_fog": "海雾",
    "snow": "下雪",
}


_V06_ACT_SHORT_ZH: dict[str, str] = {
    "act_1_spark_and_temptation": "第一幕",
    "act_2_keeper_obsession_and_rivalry": "第二幕",
    "act_3_bottleneck_and_crumpled_drafts": "第三幕",
    "act_4_secret_exploration_and_territory": "第四幕",
    "act_5_culmination_and_new_season": "第五幕",
}

_V06_RECOVERY_SHORT_ZH: dict[str, str] = {
    "clear": "顺畅",
    "stuck": "卡壳",
    "breathing_space": "缓气留白",
    "breakthrough": "豁然突破",
}

_V06_INTERVENTION_SHORT_ZH: dict[str, str] = {
    "encourage": "温和打气",
    "co_work": "并肩静坐",
    "gentle_tease": "轻巧打趣",
    "sponsor_supply": "茶点补给",
    "respect_space": "留出空间",
}


def _format_desire_mainline_and_witness_bits(
    desire_mainline_doc: Optional[Mapping[str, Any]],
    *,
    town_doc: Optional[Mapping[str, Any]] = None,
    home_craft_doc: Optional[Mapping[str, Any]] = None,
    include_private: bool = True,
    blocked_ids: Optional[set[str]] = None,
    barrier: Optional[Mapping[str, Any]] = None,
) -> tuple[list[str], list[str]]:
    """Return ``(compact_bits, mainline_surfaced_texts)`` with 0 disk writes and strict redaction."""
    eff_barrier = barrier if isinstance(barrier, Mapping) else {}
    if eff_barrier.get("fail_closed"):
        return [], []
    eff_blocked = blocked_ids or set()
    bits: list[str] = []
    surfaced_texts: list[str] = []

    ml_doc: Optional[Mapping[str, Any]] = desire_mainline_doc
    if isinstance(ml_doc, Mapping):
        try:
            from components.life.scripts import v06_desire_mainline_engine as _ml_filt
            ml_doc = _ml_filt.filter_desire_mainline_by_barrier(
                ml_doc,
                eff_barrier,
                has_subject_capability=bool(include_private),
            )
        except Exception:
            pass

    if isinstance(ml_doc, Mapping) and ml_doc.get("state_exists") is not False:
        cur_season = ml_doc.get("current_season") if isinstance(ml_doc.get("current_season"), Mapping) else None
        ml_status_low = str(ml_doc.get("status") or "").strip().lower()
        cur_status_low = str(cur_season.get("status") or "").strip().lower() if cur_season is not None else ""
        is_culminated = (
            ml_status_low == "culminated"
            or cur_status_low == "culminated"
            or (cur_season is not None and bool(cur_season.get("season_completed", False)))
        )
        is_active = bool(ml_doc.get("active")) and cur_season is not None and not is_culminated
        if cur_season is not None and not (
            not include_private and cur_season.get("shared") is False
        ) and not _entry_hits_forget_barrier(cur_season, eff_blocked, barrier=eff_barrier):
            drawer = cur_season.get("open_drawer") if isinstance(cur_season.get("open_drawer"), Mapping) else {}
            for lyr in ("long_aspiration", "mid_itch", "micro_craving"):
                d_slot = drawer.get(lyr)
                if isinstance(d_slot, Mapping):
                    if not include_private and d_slot.get("shared") is False:
                        continue
                    if _entry_hits_forget_barrier(d_slot, eff_blocked, barrier=eff_barrier):
                        continue
                    d_txt = str(d_slot.get("text") or "").strip()
                    if d_txt and not _id_hits_forget_barrier(d_txt, eff_blocked, barrier=eff_barrier):
                        surfaced_texts.append(d_txt)
            if is_active:
                s_idx = max(1, int(cur_season.get("season_index") or ml_doc.get("season_index") or 1))
                act_key = str(cur_season.get("current_act") or "act_1_spark_and_temptation")
                act_zh = _V06_ACT_SHORT_ZH.get(act_key, "进行中")
                s_title_raw = _one_line(cur_season.get("title_cn"), 16)
                s_title = (
                    ""
                    if s_title_raw and _id_hits_forget_barrier(s_title_raw, eff_blocked, barrier=eff_barrier)
                    else s_title_raw
                )
                t_ledger = cur_season.get("temptation_ledger") if isinstance(cur_season.get("temptation_ledger"), Mapping) else {}
                k_link = cur_season.get("keeper_link") if isinstance(cur_season.get("keeper_link"), Mapping) else {}
                b_neck = cur_season.get("bottleneck_state") if isinstance(cur_season.get("bottleneck_state"), Mapping) else {}
                terr = cur_season.get("territory") if isinstance(cur_season.get("territory"), Mapping) else {}
                twist = cur_season.get("eleventh_hour_twist") if isinstance(cur_season.get("eleventh_hour_twist"), Mapping) else {}

                stage_tail = ""
                if act_key == "act_1_spark_and_temptation":
                    saved_j = int(t_ledger.get("saved_reserve_jpy") or 0)
                    target_j = int(t_ledger.get("target_reserve_jpy") or 0)
                    credit_j = int(t_ledger.get("sponsor_credit_jpy") or 0)
                    stage_tail = f"心愿罐{saved_j}/{target_j}日元"
                    if credit_j > 0:
                        stage_tail += f"(补给{credit_j})"
                elif act_key == "act_2_keeper_obsession_and_rivalry":
                    k_id_str = str(k_link.get("keeper_id") or "").strip()
                    k_reg_str = str(k_link.get("keeper_regular_id") or "").strip()
                    k_name_raw = str(k_link.get("keeper_name_cn") or "").strip()
                    k_blocked = (
                        not k_link
                        or _entry_hits_forget_barrier(k_link, eff_blocked, barrier=eff_barrier)
                        or any(
                            cand_k and _id_hits_forget_barrier(cand_k, eff_blocked, barrier=eff_barrier)
                            for cand_k in (k_id_str, k_reg_str, k_name_raw)
                        )
                    )
                    if not k_blocked:
                        k_name = _one_line(k_name_raw or k_id_str or k_reg_str, 10)
                        k_steps = int(k_link.get("progress_steps") or 0)
                        if k_name:
                            stage_tail = f"切磋{k_name}({k_steps}步)"
                elif act_key == "act_3_bottleneck_and_crumpled_drafts":
                    c_cnt = int(b_neck.get("crumpled_draft_count") or 0)
                    r_st = _V06_RECOVERY_SHORT_ZH.get(str(b_neck.get("recovery_stage") or "clear"), "调适")
                    stage_tail = f"废稿{c_cnt}张·{r_st}"
                elif act_key == "act_4_secret_exploration_and_territory":
                    t_mode = str(terr.get("territory_mode") or "private_nook")
                    c_shared = bool(terr.get("corner_shared", False))
                    if include_private and terr.get("private_corner_secret_cn"):
                        stage_tail = f"秘密角:{_one_line(terr.get('private_corner_secret_cn'), 14)}"
                    elif t_mode == "invited_peek" and terr.get("invited_peek_note_cn"):
                        stage_tail = f"半掩角:{_one_line(terr.get('invited_peek_note_cn'), 14)}"
                    elif t_mode == "shared_open" and terr.get("shared_territory_note_cn"):
                        stage_tail = f"共享角:{_one_line(terr.get('shared_territory_note_cn'), 14)}"
                    elif t_mode == "private_nook" and not c_shared:
                        stage_tail = "独处角落保留边界"
                elif act_key == "act_5_culmination_and_new_season":
                    h_seed = cur_season.get("heirloom_seed") if isinstance(cur_season.get("heirloom_seed"), Mapping) else None
                    if (
                        h_seed
                        and not _entry_hits_forget_barrier(h_seed, eff_blocked, barrier=eff_barrier)
                        and (include_private or h_seed.get("shared") is not False)
                        and h_seed.get("title_cn")
                    ):
                        stage_tail = f"留物「{_one_line(h_seed.get('title_cn'), 12)}」"
                    elif twist.get("triggered") and not twist.get("resolved"):
                        stage_tail = f"波折:{_one_line(twist.get('description_cn'), 14)}"
                    else:
                        stage_tail = "筹备圆满留物"

                head_seg = f"心愿主线(第{s_idx}季·{act_zh}):{s_title}" if s_title else f"心愿主线(第{s_idx}季·{act_zh})"
                if stage_tail:
                    head_seg += f"·{stage_tail}"
                bits.append(head_seg)

                intvs = cur_season.get("partner_interventions")
                if isinstance(intvs, list) and intvs:
                    for cand_i in reversed(intvs):
                        if isinstance(cand_i, Mapping) and not _entry_hits_forget_barrier(cand_i, eff_blocked, barrier=eff_barrier):
                            imode = _V06_INTERVENTION_SHORT_ZH.get(str(cand_i.get("mode") or ""), "")
                            if imode:
                                bits.append(f"心愿互动:{imode}")
                            break

        if not is_active:
            echoes = ml_doc.get("carried_echoes")
            if isinstance(echoes, list) and echoes:
                for ec in reversed(echoes):
                    if not isinstance(ec, Mapping):
                        continue
                    if not include_private and ec.get("shared") is False:
                        continue
                    if _entry_hits_forget_barrier(ec, eff_blocked, barrier=eff_barrier):
                        continue
                    ec_txt = _one_line(ec.get("echo_cn"), 22)
                    if ec_txt and not _id_hits_forget_barrier(ec_txt, eff_blocked, barrier=eff_barrier):
                        bits.append(f"跨季回响:{ec_txt}")
                        break

    # Wave 60 Home-Craft witnesses (zero-write, strict private_nook / unshared crumpled redaction)
    if isinstance(home_craft_doc, Mapping) and home_craft_doc.get("state_exists") is not False:
        hc_w = (
            home_craft_doc.get("data")
            if isinstance(home_craft_doc.get("data"), Mapping)
            and "subject_creative_corner" not in home_craft_doc
            and "subject_crumpled_sheets" not in home_craft_doc
            and "act5_commemorative_heirlooms" not in home_craft_doc
            else home_craft_doc
        )
        if isinstance(hc_w, Mapping):
            scs = hc_w.get("subject_crumpled_sheets")
            if isinstance(scs, Mapping):
                has_entry_list = isinstance(scs.get("entries"), list) or isinstance(scs.get("items"), list)
                raw_sheets = (
                    scs.get("entries")
                    if isinstance(scs.get("entries"), list)
                    else (scs.get("items") if isinstance(scs.get("items"), list) else [])
                )
                valid_sheets = [
                    sh for sh in raw_sheets
                    if isinstance(sh, Mapping) and not _entry_hits_forget_barrier(sh, eff_blocked, barrier=eff_barrier)
                ]
                count_today = int(scs.get("count_today") or 0)
                total_count = int(scs.get("total_count") or 0)
                legacy_active = int(scs.get("active_count") or 0)
                active_sheets = (
                    count_today
                    if count_today > 0
                    else (
                        total_count
                        if total_count > 0
                        else (legacy_active if legacy_active > 0 else len(valid_sheets))
                    )
                )
                if has_entry_list and (eff_blocked or eff_barrier.get("barrier_active")):
                    if not valid_sheets:
                        active_sheets = 0
                    elif active_sheets > len(valid_sheets):
                        active_sheets = len(valid_sheets)
                if active_sheets > 0:
                    note_revealed = ""
                    for sh in reversed(valid_sheets):
                        if include_private:
                            cand_n = _one_line(sh.get("private_note_cn") or sh.get("project_label_cn"), 14)
                        elif bool(sh.get("shared")) and not bool(sh.get("private_redacted")):
                            cand_n = _one_line(sh.get("private_note_cn") or sh.get("project_label_cn"), 14)
                        else:
                            cand_n = ""
                        if cand_n and not _id_hits_forget_barrier(cand_n, eff_blocked, barrier=eff_barrier):
                            note_revealed = cand_n
                            break
                    if note_revealed:
                        bits.append(f"手作废稿({active_sheets}团):{note_revealed}")
                    else:
                        bits.append(f"手作废稿{active_sheets}团(未展字迹)")

            scc = hc_w.get("subject_creative_corner")
            if isinstance(scc, Mapping) and (scc.get("unlocked") or scc.get("corner_title_cn")):
                if not _entry_hits_forget_barrier(scc, eff_blocked, barrier=eff_barrier):
                    c_title = _one_line(scc.get("corner_title_cn"), 12)
                    vis_m = str(scc.get("visibility_mode") or "private_nook")
                    c_sh = bool(scc.get("shared", False))
                    if include_private and scc.get("private_interior_note_cn"):
                        bits.append(f"创作角「{c_title or '角落'}」:{_one_line(scc.get('private_interior_note_cn'), 14)}")
                    elif vis_m == "invited_peek" and scc.get("invited_peek_hint_cn"):
                        bits.append(f"创作角半掩「{c_title or '角落'}」:{_one_line(scc.get('invited_peek_hint_cn'), 14)}")
                    elif (vis_m == "shared_open" or c_sh) and scc.get("public_exterior_cn"):
                        bits.append(f"共享创作角「{c_title or '角落'}」:{_one_line(scc.get('public_exterior_cn'), 14)}")
                    elif c_title:
                        bits.append(f"创作角「{c_title}」(独处保留)")

            ssl = hc_w.get("shared_sanctuary_layout")
            if isinstance(ssl, Mapping) and ssl.get("layout_name_cn"):
                if not _entry_hits_forget_barrier(ssl, eff_blocked, barrier=eff_barrier):
                    bits.append(f"共居布局:「{_one_line(ssl.get('layout_name_cn'), 14)}」")

            heirlooms = hc_w.get("act5_commemorative_heirlooms")
            if isinstance(heirlooms, list) and heirlooms:
                for hm in reversed(heirlooms):
                    if isinstance(hm, Mapping) and not _entry_hits_forget_barrier(hm, eff_blocked, barrier=eff_barrier):
                        hm_t = _one_line(hm.get("title_cn"), 14)
                        if hm_t:
                            bits.append(f"纪念留物:「{hm_t}」")
                            break

    # Wave 60 Living-Town witnesses (zero-write, strict private_nook redaction)
    if isinstance(town_doc, Mapping) and town_doc.get("state_exists"):
        dw = town_doc.get("desire_witnesses")
        if isinstance(dw, Mapping) and not dw.get("barrier_fail_closed"):
            pms = dw.get("plaza_milestones") if isinstance(dw.get("plaza_milestones"), list) else []
            kcs = dw.get("keeper_challenges") if isinstance(dw.get("keeper_challenges"), list) else []
            sgws = dw.get("secret_grove_witnesses") if isinstance(dw.get("secret_grove_witnesses"), list) else []
            added_town_w = False
            for pm0 in reversed(pms):
                if isinstance(pm0, Mapping) and not _entry_hits_forget_barrier(pm0, eff_blocked, barrier=eff_barrier):
                    pm_t = _one_line(pm0.get("milestone_title_cn"), 14)
                    if pm_t and not _id_hits_forget_barrier(pm_t, eff_blocked, barrier=eff_barrier):
                        bits.append(f"广场见证:「{pm_t}」")
                        added_town_w = True
                        break
            if not added_town_w:
                for sg0 in reversed(sgws):
                    if isinstance(sg0, Mapping) and not _entry_hits_forget_barrier(sg0, eff_blocked, barrier=eff_barrier):
                        if not include_private and str(sg0.get("territory_mode") or "") == "private_nook" and not bool(sg0.get("shared")):
                            bits.append("林地微光见证(独处保留)")
                            added_town_w = True
                            break
                        sg_n = _one_line(sg0.get("note_cn") or sg0.get("glint_kind"), 14)
                        if sg_n and not _id_hits_forget_barrier(sg_n, eff_blocked, barrier=eff_barrier):
                            bits.append(f"林地见证:{sg_n}")
                            added_town_w = True
                            break
            if not added_town_w:
                for kc0 in reversed(kcs):
                    if isinstance(kc0, Mapping) and not _entry_hits_forget_barrier(kc0, eff_blocked, barrier=eff_barrier):
                        kc_n = _one_line(kc0.get("note_cn") or kc0.get("regular_id"), 14)
                        if kc_n and not _id_hits_forget_barrier(kc_n, eff_blocked, barrier=eff_barrier):
                            bits.append(f"切磋见证:{kc_n}")
                            break

    return bits, surfaced_texts


def project_desire_mainline_context_zero_write(
    day_root: Optional[Path | str],
    *,
    include_private: bool = True,
    now_iso: Optional[str] = None,
    barrier: Optional[Mapping[str, Any]] = None,
) -> str:
    """100% zero-write compact plain-Chinese projection of active desire_mainline & witnesses."""
    if day_root is None:
        return ""
    root_p = Path(day_root)
    try:
        if root_p.is_symlink() or not root_p.is_dir():
            return ""
    except OSError:
        return ""
    eff_barrier = barrier
    if eff_barrier is None:
        try:
            from components.life.scripts import v02_representation_lease_forget as _rlf_ml
            eff_barrier = _rlf_ml.load_unified_forget_barrier_readonly(root_p)
        except Exception:
            eff_barrier = {}
    if isinstance(eff_barrier, Mapping) and eff_barrier.get("fail_closed"):
        return ""
    ml_doc: Optional[Mapping[str, Any]] = None
    ml_file = root_p / "life" / "v06_desire_mainline.json"
    try:
        if not (root_p / "life").is_symlink() and not ml_file.is_symlink() and ml_file.is_file():
            from components.life.scripts import v06_desire_mainline_engine as _ml_mod
            ml_doc = _ml_mod.project_desire_mainline_zero_write(
                root_p,
                has_subject_capability=bool(include_private),
                now_iso=now_iso,
                barrier=eff_barrier,
            )
    except Exception:
        ml_doc = None
    hc_doc: Optional[Mapping[str, Any]] = None
    hc_file = root_p / "world" / "v05_home_craft.json"
    try:
        if not (root_p / "world").is_symlink() and not hc_file.is_symlink() and hc_file.is_file():
            from components.world.scripts import v05_home_craft_engine as _hc_mod
            hc_doc = _hc_mod.read_home_craft_snapshot(
                root_p,
                now_iso=now_iso,
                include_subject_private=bool(include_private),
            )
    except Exception:
        hc_doc = None
    lt_doc: Optional[Mapping[str, Any]] = None
    lt_file = root_p / "world" / "v05_living_town.json"
    try:
        if not (root_p / "world").is_symlink() and not lt_file.is_symlink() and lt_file.is_file():
            from components.world.scripts import v05_living_town_engine as _lt_mod
            lt_doc = _lt_mod.read_living_town_snapshot(
                root_p,
                now_iso=now_iso,
                include_private_nook=bool(include_private),
            )
    except Exception:
        lt_doc = None
    bits, _ = _format_desire_mainline_and_witness_bits(
        ml_doc,
        town_doc=lt_doc,
        home_craft_doc=hc_doc,
        include_private=bool(include_private),
        barrier=eff_barrier,
    )
    return "；".join(bits)


def _format_v05_living_town_and_spark(
    town_doc: Optional[Mapping[str, Any]],
    spark_doc: Optional[Mapping[str, Any]],
    home_craft_doc: Optional[Mapping[str, Any]] = None,
    *,
    include_private: bool = True,
    season_cue: str = "",
    now_dt: Optional[datetime] = None,
    skip_desire_texts: Optional[Sequence[str]] = None,
    catalog_heresay_snippet: str = "",
    agency_doc: Optional[Mapping[str, Any]] = None,
    day_root: Optional[Path | str] = None,
    now_iso: Optional[str] = None,
    blocked_ids: Optional[set[str]] = None,
    barrier: Optional[Mapping[str, Any]] = None,
    livelihood_doc: Optional[Mapping[str, Any]] = None,
    world_director_doc: Optional[Mapping[str, Any]] = None,
    desire_mainline_doc: Optional[Mapping[str, Any]] = None,
) -> Optional[str]:
    """Format compact 0.5 living-town (dual map/scent/bookbox), home-craft, livelihood, inquiry & inner-spark cues."""
    bits: list[str] = []
    eff_ml_doc = desire_mainline_doc
    if eff_ml_doc is None and isinstance(spark_doc, Mapping) and isinstance(spark_doc.get("desire_mainline"), Mapping):
        eff_ml_doc = spark_doc.get("desire_mainline")
    ml_bits, ml_surfaced = _format_desire_mainline_and_witness_bits(
        eff_ml_doc,
        town_doc=town_doc,
        home_craft_doc=home_craft_doc,
        include_private=include_private,
        blocked_ids=blocked_ids,
        barrier=barrier,
    )
    eff_skip_desire_texts: list[str] = list(skip_desire_texts or ()) + ml_surfaced
    clean_season_cue = _one_line(season_cue, 60)
    if clean_season_cue:
        bits.append(clean_season_cue)
    for mb in ml_bits:
        if mb and mb not in bits:
            bits.append(mb)
    if isinstance(town_doc, Mapping) and town_doc.get("state_exists"):
        pp = town_doc.get("partner_presence") if isinstance(town_doc.get("partner_presence"), Mapping) else {}
        p_status = str(pp.get("status") or "home").strip()
        p_state = str(pp.get("presence_state") or "").strip()
        p_loc = _one_line(pp.get("location_name_cn") or pp.get("location_id"), 16)
        raw_cw = town_doc.get("co_walking")
        is_co_walking = bool(
            p_status == "walking_together"
            or p_state == "co_walking"
            or bool(pp.get("dual_walk"))
            or (isinstance(raw_cw, Mapping) and bool(raw_cw.get("active")))
            or raw_cw is True
        )
        if is_co_walking:
            bits.append(f"正与伴侣同行·并肩漫步({p_loc or '镇上'})")
        elif p_status == "in_town" and p_loc:
            bits.append(f"伴侣此刻在{p_loc}")
        # Ch.127 partner_carry_slot & homecoming aroma
        raw_carry = pp.get("partner_carry_slot")
        if not isinstance(raw_carry, list):
            bag_raw = town_doc.get("partner_carry_bag")
            raw_carry = (
                bag_raw.get("items")
                if isinstance(bag_raw, Mapping) and isinstance(bag_raw.get("items"), list)
                else (town_doc.get("partner_carry_slot") if isinstance(town_doc.get("partner_carry_slot"), list) else [])
            )
        carry_labels: list[str] = []
        for c_it in raw_carry[:2]:
            if isinstance(c_it, Mapping):
                if barrier and _entry_hits_forget_barrier(c_it, blocked_ids or set(), barrier=barrier):
                    continue
                c_lbl = _one_line(c_it.get("display_cn") or c_it.get("item_label_cn"), 14)
                if c_lbl:
                    carry_labels.append(c_lbl)
        if carry_labels:
            bits.append(f"伴侣顺手拎着:{'、'.join(carry_labels)}")

        drop_notes = pp.get("home_drop_notes")
        if not isinstance(drop_notes, list) or not drop_notes:
            drop_notes = town_doc.get("home_delivery_notes") if isinstance(town_doc.get("home_delivery_notes"), list) else []
        if drop_notes:
            for d_row in reversed(drop_notes):
                if not isinstance(d_row, Mapping):
                    continue
                if barrier and _entry_hits_forget_barrier(d_row, blocked_ids or set(), barrier=barrier):
                    continue
                d_disp = _one_line(d_row.get("display_cn") or d_row.get("item_label_cn"), 14)
                d_zone = _one_line(d_row.get("target_zone_cn") or "餐桌", 8)
                d_aroma = _one_line(d_row.get("aroma_warmth_note_cn"), 26)
                if d_disp:
                    bits.append(f"归家纸袋余香:{d_disp}搁在{d_zone}")
                    break
                if d_aroma:
                    bits.append(f"归家纸袋余香:{d_aroma}")
                    break

        reunion = town_doc.get("umbrella_reunion") if isinstance(town_doc.get("umbrella_reunion"), Mapping) else {}
        if reunion.get("triggered"):
            bits.append("雨天半路撞伞汇合")
        spec = town_doc.get("rare_spectacle") if isinstance(town_doc.get("rare_spectacle"), Mapping) else {}
        if spec.get("title_cn"):
            bits.append(f"今日奇景:{_one_line(spec.get('title_cn'), 14)}")
        kit = town_doc.get("alley_kitten") if isinstance(town_doc.get("alley_kitten"), Mapping) else {}
        if int(kit.get("feeding_count") or 0) > 0:
            k_name = _one_line(kit.get("nickname") or kit.get("stage_label_cn"), 12)
            if k_name:
                bits.append(f"巷口猫({k_name})")

        # Ch. 97: Current spot's live scent & sound snippet
        scent_map = town_doc.get("sound_scent_map")
        if isinstance(scent_map, list) and scent_map:
            tp = town_doc.get("ta_presence") if isinstance(town_doc.get("ta_presence"), Mapping) else {}
            cur_spot_id = str(tp.get("location_id") or "").strip()
            if not cur_spot_id and p_status in ("walking_together", "in_town"):
                cur_spot_id = str(pp.get("location_id") or "").strip()
            if not cur_spot_id:
                cur_spot_id = "home"
            spot_entry: Optional[Mapping[str, Any]] = None
            fallback_entry: Optional[Mapping[str, Any]] = None
            for row in scent_map:
                if not isinstance(row, Mapping):
                    continue
                if fallback_entry is None and (
                    row.get("scent_cn") or row.get("sound_cn") or row.get("tactile_air_cn")
                ):
                    fallback_entry = row
                if str(row.get("spot_id") or "").strip() == cur_spot_id:
                    spot_entry = row
                    break
            chosen_spot = spot_entry or fallback_entry
            if isinstance(chosen_spot, Mapping):
                spot_name = _one_line(chosen_spot.get("name_cn"), 10)
                scent_s = _one_line(chosen_spot.get("scent_cn"), 16)
                sound_s = _one_line(chosen_spot.get("sound_cn"), 16)
                air_s = _one_line(chosen_spot.get("tactile_air_cn"), 14)
                sensory_bits = [x for x in (scent_s, sound_s) if x]
                if not sensory_bits and air_s:
                    sensory_bits.append(air_s)
                if sensory_bits:
                    spot_prefix = f"{spot_name}·" if spot_name else ""
                    bits.append(f"此刻街气:{spot_prefix}{'，'.join(sensory_bits)}")

        # Ch. 101: Latest drifting bookbox note when non-empty
        bookbox = town_doc.get("drifting_bookbox")
        if isinstance(bookbox, list) and bookbox:
            best_book_rank: tuple[str, int] = ("", -1)
            best_book_cue = ""
            for idx, row in enumerate(bookbox):
                if not isinstance(row, Mapping):
                    continue
                if not include_private and row.get("shared") is False:
                    continue
                b_title = _one_line(row.get("book_title"), 14)
                if not b_title:
                    continue
                latest_margin = ""
                latest_margin_ts = ""
                m_notes = row.get("margin_notes")
                if isinstance(m_notes, list):
                    for mn in reversed(m_notes):
                        cand_txt = _extract_v05_margin_note_text(mn)
                        if cand_txt:
                            latest_margin = cand_txt
                            if isinstance(mn, Mapping):
                                latest_margin_ts = str(mn.get("created_at") or mn.get("at") or "").strip()
                            break
                slip_txt = _one_line_clean(row.get("slip_note_cn"), 28)
                note_txt = latest_margin or slip_txt
                if not note_txt:
                    continue
                row_ts = latest_margin_ts or str(row.get("updated_at") or row.get("created_at") or "").strip()
                rank = (row_ts, idx)
                if rank >= best_book_rank:
                    best_book_rank = rank
                    best_book_cue = f"漂流书箱《{b_title}》:{note_txt}"
            if best_book_cue:
                bits.append(best_book_cue)

    if isinstance(spark_doc, Mapping) and spark_doc.get("state_exists") is not False:
        raw_desires = spark_doc.get("desires")
        if isinstance(raw_desires, Mapping):
            desire_rows = (
                raw_desires.get("items")
                if isinstance(raw_desires.get("items"), list)
                else (raw_desires.get("active") or [])
            )
        elif isinstance(raw_desires, list):
            desire_rows = raw_desires
        else:
            desire_rows = []
        active_desires = [
            d for d in desire_rows
            if isinstance(d, Mapping)
            and str(d.get("status") or "active") == "active"
            and (include_private or d.get("shared") is not False)
        ]
        if active_desires:
            chosen_desire = None
            for cand_d in reversed(active_desires):
                cand_txt = str(cand_d.get("text") or cand_d.get("title_cn") or "").strip()
                if cand_txt and not _desire_matches_surfaced(cand_txt, eff_skip_desire_texts):
                    chosen_desire = cand_d
                    break
            if chosen_desire is not None:
                d_txt = chosen_desire.get("text") or chosen_desire.get("title_cn")
                bits.append(f"眼下念想:{_one_line_clean(d_txt, 28)}")
        sw = spark_doc.get("sleep_wake_state") if isinstance(spark_doc.get("sleep_wake_state"), Mapping) else {}
        md = (
            sw.get("morning_dream")
            if isinstance(sw.get("morning_dream"), Mapping)
            else (
                spark_doc.get("morning_dream")
                if isinstance(spark_doc.get("morning_dream"), Mapping)
                else (
                    spark_doc.get("morning_dream_echo")
                    if isinstance(spark_doc.get("morning_dream_echo"), Mapping)
                    else None
                )
            )
        )
        if md and md.get("status") != "faded_by_noon" and not md.get("faded"):
            dream_txt = (
                md.get("fragment_cn")
                or md.get("echo_cn")
                or md.get("mood_tag_cn")
            )
            if dream_txt:
                kept_dream = bool(md.get("kept_in_notebook"))
                fades_h = (
                    int(md.get("fades_after_hour"))
                    if isinstance(md.get("fades_after_hour"), int) and not isinstance(md.get("fades_after_hour"), bool)
                    else 12
                )
                pre_noon_ok = True
                if not kept_dream and now_dt is not None:
                    local_bjt = now_dt.astimezone(timezone(timedelta(hours=8)))
                    d_date = str(md.get("date_key") or "").strip()[:10]
                    if (d_date and d_date != local_bjt.strftime("%Y-%m-%d")) or local_bjt.hour >= fades_h:
                        pre_noon_ok = False
                is_shared_dream = bool(md.get("shared_with_partner") or md.get("shared"))
                if pre_noon_ok and (include_private or is_shared_dream):
                    bits.append(f"晨梦余韵:{_one_line(dream_txt, 24)}")
        wf = spark_doc.get("window_frost") if isinstance(spark_doc.get("window_frost"), Mapping) else None
        if wf and not wf.get("melted") and wf.get("text"):
            bits.append(f"雾窗字迹:{_one_line(wf.get('text'), 16)}")
        raw_fbooks = spark_doc.get("foreshadow_books")
        fbook_iter = (
            list(raw_fbooks.values())
            if isinstance(raw_fbooks, Mapping)
            else (raw_fbooks if isinstance(raw_fbooks, list) else [])
        )
        for bk in fbook_iter:
            if not isinstance(bk, Mapping):
                continue
            rev = [n for n in (bk.get("revealed_notes") or []) if isinstance(n, Mapping)]
            if rev:
                latest_n = rev[-1]
                # Ch.109/113: include book_title, target_page, and aged leaf state_cn (note_text == "" safe!)
                b_title = _one_line(bk.get("book_title") or latest_n.get("book_title"), 16)
                raw_pg = latest_n.get("target_page")
                if raw_pg is None:
                    raw_pg = latest_n.get("page")
                pg_str = (
                    f"第{raw_pg}页"
                    if isinstance(raw_pg, int) and not isinstance(raw_pg, bool) and raw_pg > 0
                    else ""
                )
                leaf_state = _one_line(latest_n.get("state_cn"), 16)
                note_txt = _one_line(latest_n.get("note_text"), 18)
                loc_part = f"《{b_title}》{pg_str}" if b_title else pg_str
                detail_parts: list[str] = []
                if leaf_state:
                    detail_parts.append(leaf_state)
                if note_txt:
                    detail_parts.append(f"「{note_txt}」")
                detail_str = "·".join(detail_parts)
                if loc_part and detail_str:
                    bits.append(f"翻到书页折条:{loc_part}·{detail_str}")
                elif loc_part:
                    bits.append(f"翻到书页折条:{loc_part}")
                elif detail_str:
                    bits.append(f"翻到书页折条:{detail_str}")
                break

    inquiry_cues = _collect_active_inquiry_cues_zero_write(
        day_root,
        agency_doc=agency_doc,
        include_private=include_private,
        now_iso=now_iso or (now_dt.isoformat() if now_dt is not None else None),
        blocked_ids=blocked_ids,
        barrier=barrier,
    )
    for inq_cue in inquiry_cues[:2]:
        if inq_cue and inq_cue not in bits:
            bits.append(inq_cue)

    if isinstance(home_craft_doc, Mapping) and home_craft_doc.get("state_exists") is not False:
        hc_view: Mapping[str, Any] = home_craft_doc
        if (
            isinstance(home_craft_doc.get("data"), Mapping)
            and "home_arrangement" not in home_craft_doc
            and "moving_carton" not in home_craft_doc
            and "parallel_postcards" not in home_craft_doc
            and "crumpled_draft_signal" not in home_craft_doc
        ):
            hc_view = home_craft_doc["data"]
        if hc_view.get("state_exists") is not False:
            # Ch. 98 + 103: Open home-arrangement proposal
            arr_sec = hc_view.get("home_arrangement") if isinstance(hc_view.get("home_arrangement"), Mapping) else {}
            proposals = arr_sec.get("proposals")
            if isinstance(proposals, list):
                open_props = [
                    p for p in proposals
                    if isinstance(p, Mapping)
                    and str(p.get("status") or "").strip().upper() == "OPEN"
                    and (include_private or p.get("shared") is not False)
                ]
                if open_props:
                    p0 = open_props[-1]
                    obj_name = _one_line(p0.get("object_name_cn") or p0.get("object_id"), 12)
                    raw_tz = str(p0.get("target_zone") or "").strip()
                    tz_zh = _V05_HOME_ZONE_ZH.get(raw_tz, _one_line(raw_tz, 10))
                    reason = _one_line(p0.get("reason_cn"), 16)
                    if obj_name and tz_zh:
                        prop_txt = f"{obj_name}挪到{tz_zh}"
                        if reason:
                            prop_txt += f"({reason})"
                        bits.append(f"布置商量:{prop_txt}")
                    elif obj_name or reason:
                        bits.append(f"布置商量:{obj_name or reason}")

            # Ch. 106: Unpacked moving-carton item count
            mc_sec = hc_view.get("moving_carton") if isinstance(hc_view.get("moving_carton"), Mapping) else {}
            cartons = mc_sec.get("cartons")
            if isinstance(cartons, list):
                unpacked_remaining = 0
                for carton in cartons:
                    if not isinstance(carton, Mapping):
                        continue
                    if not include_private and carton.get("shared") is False:
                        continue
                    if str(carton.get("status") or "").strip().upper() == "ALL_SETTLED":
                        continue
                    c_items = carton.get("items")
                    if isinstance(c_items, list):
                        for it in c_items:
                            if isinstance(it, Mapping) and not bool(it.get("unpacked")):
                                unpacked_remaining += 1
                if unpacked_remaining > 0:
                    bits.append(f"玄关搬家纸箱尚余{unpacked_remaining}件待拆")

            # Ch. 112: Latest received parallel postcard
            pc_sec = hc_view.get("parallel_postcards") if isinstance(hc_view.get("parallel_postcards"), Mapping) else {}
            rec_list = pc_sec.get("received")
            if isinstance(rec_list, list):
                rec_rows = [
                    r for r in rec_list
                    if isinstance(r, Mapping)
                    and (include_private or r.get("shared") is not False)
                ]
                if rec_rows:
                    pc0 = rec_rows[-1]
                    pc_town = _one_line(pc0.get("town_name_cn"), 10)
                    pc_term = _one_line(pc0.get("solar_term_name_cn"), 6)
                    pc_greet = _one_line(pc0.get("greeting_cn"), 18)
                    pc_sender = _one_line(pc0.get("sender_label_cn"), 10)
                    origin = pc_town or pc_sender
                    if origin and pc_term:
                        origin_tag = f"{origin}({pc_term})"
                    else:
                        origin_tag = origin or pc_term
                    if origin_tag and pc_greet:
                        bits.append(f"收到平行小镇明信片:{origin_tag}「{pc_greet}」")
                    elif pc_greet:
                        bits.append(f"收到平行小镇明信片:「{pc_greet}」")
                    elif origin_tag:
                        bits.append(f"收到平行小镇明信片:{origin_tag}")

            # Ch. 110 #2: Zero-text crumpled draft signal (same UTC+8 day & <= 7200s)
            cds = hc_view.get("crumpled_draft_signal")
            if isinstance(cds, Mapping) and (include_private or cds.get("shared") is not False):
                sig_date = str(cds.get("date") or "").strip()
                if sig_date:
                    ref_dt: Optional[datetime] = None
                    ref_src: Any = now_dt if now_dt is not None else hc_view.get("observed_at")
                    try:
                        from components.world.scripts import v05_season_solar_pulse as _ssp
                        ref_dt = _ssp.parse_iso_to_default_tz(ref_src)
                    except Exception:  # noqa: BLE001
                        ref_dt = None
                    if ref_dt is None:
                        from datetime import timedelta as _td
                        _tz8 = timezone(_td(hours=8))
                        if isinstance(ref_src, datetime):
                            ref_dt = (
                                ref_src.astimezone(_tz8)
                                if ref_src.tzinfo is not None
                                else ref_src.replace(tzinfo=_tz8)
                            )
                        else:
                            parsed_ref = _parse_iso(ref_src) if isinstance(ref_src, str) else None
                            ref_dt = (
                                parsed_ref.astimezone(_tz8)
                                if parsed_ref is not None
                                else datetime.now(_tz8)
                            )
                    cur_date_str = ref_dt.strftime("%Y-%m-%d")
                    if sig_date == cur_date_str:
                        within_window = True
                        raw_ts = cds.get("last_crumpled_at")
                        if isinstance(raw_ts, str) and raw_ts.strip():
                            ts_norm = raw_ts.strip()
                            if ts_norm.endswith(("Z", "z")):
                                ts_norm = ts_norm[:-1] + "+00:00"
                            sig_dt: Optional[datetime] = None
                            try:
                                parsed_sig = datetime.fromisoformat(ts_norm)
                                sig_dt = (
                                    parsed_sig
                                    if parsed_sig.tzinfo is not None
                                    else parsed_sig.replace(tzinfo=ref_dt.tzinfo)
                                )
                            except ValueError:
                                sig_dt = None
                            if sig_dt is not None:
                                age_seconds = (ref_dt - sig_dt).total_seconds()
                                if not (0.0 <= age_seconds <= 7200.0):
                                    within_window = False
                        if within_window:
                            dk = str(cds.get("disposal_kind") or "wastebasket").strip().lower()
                            if dk == "winter_hearth":
                                bits.append("壁炉刚化掉一团揉碎的废纸(对方没留字,顺口温和宽慰半句即可)")
                            else:
                                bits.append("桌角废纸篓刚多了一团揉掉的废稿(对方没留字,顺口温和宽慰半句即可)")

            # Ch.100: Active co-listening (playing pocket_tapes, FM brass_knob_desk_radio, or music_box; 0 chars when off)
            co_l = hc_view.get("co_listening") if isinstance(hc_view.get("co_listening"), Mapping) else {}
            moa = (
                hc_view.get("micro_optics_and_acoustics")
                if isinstance(hc_view.get("micro_optics_and_acoustics"), Mapping)
                else {}
            )
            listen_bits: list[str] = []

            # 1) Playing pocket tape deck / pocket_tapes
            deck = (
                co_l.get("pocket_tape_deck")
                if isinstance(co_l.get("pocket_tape_deck"), Mapping)
                else (
                    hc_view.get("pocket_tape_deck")
                    if isinstance(hc_view.get("pocket_tape_deck"), Mapping)
                    else {}
                )
            )
            raw_tapes = hc_view.get("pocket_tapes") if isinstance(hc_view.get("pocket_tapes"), list) else []
            if deck.get("playing") is True and deck.get("audible") is not False:
                t_title = _one_line(deck.get("title_cn") or deck.get("title"), 16)
                if not t_title and deck.get("active_tape_id"):
                    atid = str(deck.get("active_tape_id"))
                    for trow in raw_tapes:
                        if isinstance(trow, Mapping) and str(trow.get("tape_id") or "") == atid:
                            t_title = _one_line(trow.get("title_cn") or trow.get("title"), 16)
                            break
                listen_bits.append(f"口袋磁带「{t_title or '盒式磁带'}」")
            else:
                for trow in reversed(raw_tapes):
                    if not isinstance(trow, Mapping):
                        continue
                    if not include_private and trow.get("shared") is False:
                        continue
                    if trow.get("playing") is True or str(trow.get("status") or "").strip().lower() == "playing":
                        t_title = _one_line(trow.get("title_cn") or trow.get("title"), 16)
                        if t_title:
                            listen_bits.append(f"口袋磁带「{t_title}」")
                            break

            # 2) Playing FM brass_knob_desk_radio station (0 chars when off or silenced by blackout)
            radio = (
                co_l.get("desk_radio")
                if isinstance(co_l.get("desk_radio"), Mapping)
                else (
                    moa.get("brass_knob_desk_radio")
                    if isinstance(moa.get("brass_knob_desk_radio"), Mapping)
                    else (
                        hc_view.get("brass_knob_desk_radio")
                        if isinstance(hc_view.get("brass_knob_desk_radio"), Mapping)
                        else {}
                    )
                )
            )
            if (
                radio
                and radio.get("silenced_by_blackout") is not True
                and (
                    radio.get("effective_playing") is True
                    or (radio.get("powered_on") is True and radio.get("audible") is not False)
                )
            ):
                st_lbl = _one_line(radio.get("fm_station_label_cn") or radio.get("fm_station_id"), 14)
                freq = radio.get("fm_freq_mhz")
                freq_s = f"({freq}MHz)" if isinstance(freq, (int, float)) and not isinstance(freq, bool) else ""
                listen_bits.append(f"台式收音机FM:{st_lbl or '调频放送'}{freq_s}")

            # 3) Active music_box track (0 chars when off/empty)
            mb_direct = hc_view.get("music_box") if isinstance(hc_view.get("music_box"), Mapping) else None
            mb_cand: Optional[Mapping[str, Any]] = None
            if mb_direct is not None:
                if mb_direct.get("playing") is True or mb_direct.get("active") is True:
                    mb_cand = mb_direct
            if mb_cand is None:
                raw_latest_mb = co_l.get("latest_music_box_track")
                if isinstance(raw_latest_mb, Mapping):
                    mb_cand = raw_latest_mb
                elif isinstance(hc_view.get("music_box_tracks"), list) and hc_view["music_box_tracks"]:
                    last_mb = hc_view["music_box_tracks"][-1]
                    if isinstance(last_mb, Mapping):
                        mb_cand = last_mb
            if (
                isinstance(mb_cand, Mapping)
                and mb_cand.get("playing") is not False
                and str(mb_cand.get("status") or "").strip().lower() not in ("off", "stopped", "paused")
                and (include_private or mb_cand.get("shared") is not False)
            ):
                mb_title = _one_line(mb_cand.get("title_cn") or mb_cand.get("title"), 16)
                if mb_title:
                    listen_bits.append(f"八音盒「{mb_title}」")

            if listen_bits:
                bits.append("同屋共听:" + "、".join(listen_bits[:2]))

    # Ch.124/126 chalkboard cross-out + weather clue (compact, placed after core cues)
    eff_wd = (
        world_director_doc
        if isinstance(world_director_doc, Mapping) and world_director_doc.get("state_exists")
        else (
            town_doc.get("world_director")
            if isinstance(town_doc, Mapping)
            and town_doc.get("state_exists")
            and isinstance(town_doc.get("world_director"), Mapping)
            else None
        )
    )
    if (isinstance(town_doc, Mapping) and town_doc.get("state_exists")) or (
        isinstance(eff_wd, Mapping) and eff_wd.get("state_exists")
    ):
        cf_map = (
            town_doc.get("chalkboard_and_favors")
            if isinstance(town_doc, Mapping) and isinstance(town_doc.get("chalkboard_and_favors"), Mapping)
            else {}
        )
        raw_crossed = ""
        if isinstance(town_doc, Mapping):
            raw_crossed = _one_line(
                town_doc.get("chalkboard_crossed_out") or cf_map.get("chalkboard_crossed_out"),
                18,
            )
        wc_map = (
            town_doc.get("world_context")
            if isinstance(town_doc, Mapping) and isinstance(town_doc.get("world_context"), Mapping)
            else {}
        )
        wd_sheet = (
            eff_wd.get("daily_sheet")
            if isinstance(eff_wd, Mapping) and isinstance(eff_wd.get("daily_sheet"), Mapping)
            else {}
        )
        if (
            not raw_crossed
            and isinstance(eff_wd, Mapping)
            and eff_wd.get("state_exists")
            and not eff_wd.get("barrier_fail_closed")
        ):
            blocked_items = wd_sheet.get("blocked_menu_items")
            if not isinstance(blocked_items, list) or not blocked_items:
                wv_blk = eff_wd.get("weather_veto") if isinstance(eff_wd.get("weather_veto"), Mapping) else {}
                blocked_items = wv_blk.get("blocked_menu_items")
            if isinstance(blocked_items, list) and blocked_items:
                raw_crossed = _one_line(blocked_items[0], 18)
        raw_w = str(wc_map.get("weather") or wd_sheet.get("weather") or "").strip().lower()
        w_zh = _V05_WEATHER_SHORT_ZH.get(raw_w, "")
        veto_on = bool(
            isinstance(eff_wd, Mapping)
            and isinstance(eff_wd.get("weather_veto"), Mapping)
            and eff_wd["weather_veto"].get("active")
        )
        if raw_crossed:
            if not _id_hits_forget_barrier(raw_crossed, blocked_ids or set(), barrier=barrier):
                if veto_on or w_zh in ("阴雨", "小雨", "阵雨", "大雨", "梅雨", "海风骤雨", "风雨", "台风", "雷雨", "晨雾", "海雾"):
                    bits.append(f"黑板划掉:{raw_crossed}({w_zh or '雨雾'}转室内热食)")
                elif w_zh:
                    bits.append(f"黑板划掉:{raw_crossed}({w_zh})")
                else:
                    bits.append(f"黑板划掉:{raw_crossed}")
        elif isinstance(eff_wd, Mapping) and eff_wd.get("state_exists") and not eff_wd.get("barrier_fail_closed"):
            chalk_ls = wd_sheet.get("chalkboard_lines") if isinstance(wd_sheet.get("chalkboard_lines"), list) else []
            if chalk_ls:
                c0 = _one_line(chalk_ls[0], 22)
                if c0 and not _id_hits_forget_barrier(c0, blocked_ids or set(), barrier=barrier):
                    bits.append(f"黑板:{c0}({w_zh})" if w_zh else f"黑板:{c0}")

    # Ch.129 gentle livelihood receipt (read-only, zero deadline pressure, zero RPG coin framing)
    if (
        isinstance(livelihood_doc, Mapping)
        and livelihood_doc.get("state_exists")
        and not livelihood_doc.get("barrier_fail_closed")
    ):
        r_rows = [r for r in (livelihood_doc.get("royalty_payouts") or []) if isinstance(r, Mapping)]
        c_rows = [c for c in (livelihood_doc.get("consignments") or []) if isinstance(c, Mapping)]
        t_rows = [t for t in (livelihood_doc.get("trade_ins") or []) if isinstance(t, Mapping)]
        k_rows = [
            k for k in (livelihood_doc.get("town_courtesies") or [])
            if isinstance(k, Mapping) and str(k.get("effective_status") or k.get("status") or "") == "active"
        ]
        liv_cue = ""
        liv_row: Optional[Mapping[str, Any]] = None
        if r_rows:
            liv_row = r_rows[-1]
            r_lbl = _one_line(liv_row.get("booklet_title_cn") or liv_row.get("booklet_id") or "手稿小册", 14)
            liv_cue = f"温和生计:稿费信封({r_lbl})"
        elif c_rows:
            liv_row = c_rows[-1]
            c_lbl = _one_line(liv_row.get("title_cn") or liv_row.get("greeting_cn") or "明信片", 14)
            liv_cue = f"温和生计:书店寄卖木盒({c_lbl})"
        elif t_rows:
            liv_row = t_rows[-1]
            t_lbl = _one_line(liv_row.get("title_cn") or liv_row.get("item_id") or "旧物", 14)
            liv_cue = f"温和生计:旧物置换回音({t_lbl})"
        elif k_rows:
            liv_row = k_rows[-1]
            k_lbl = _one_line(liv_row.get("label_cn") or liv_row.get("courtesy_kind") or "邻里心意", 14)
            liv_cue = f"温和生计:街坊心意({k_lbl})"
        if liv_cue and not (
            (liv_row is not None and _entry_hits_forget_barrier(liv_row, blocked_ids or set(), barrier=barrier))
            or _id_hits_forget_barrier(liv_cue, blocked_ids or set(), barrier=barrier)
        ):
            bits.append(liv_cue)

    if catalog_heresay_snippet:
        for seg in catalog_heresay_snippet.split("；"):
            clean_seg = seg.strip()
            if clean_seg and clean_seg not in bits:
                bits.append(clean_seg)

    if not bits:
        return None
    return _truncate_section("- 0.5小镇与心火线索：" + "；".join(bits[:14]), 400)


# ---------------------------------------------------------------------------------------------
# Public Zero-Write Entrypoint
# ---------------------------------------------------------------------------------------------


def _truncate_section(text: str, max_len: int) -> str:
    if len(text) <= max_len:
        return text
    if max_len <= 4:
        return text[:max_len]
    if _BOOKLET_OPEN_FENCE in text:
        close_suffix = "\n" + _BOOKLET_CLOSE_FENCE
        open_idx = text.find(_BOOKLET_OPEN_FENCE)
        min_fenced_len = open_idx + len(_BOOKLET_OPEN_FENCE) + len(close_suffix) + 2
        if max_len >= min_fenced_len:
            head_budget = max_len - len(close_suffix) - 1
            candidate = text[:head_budget] + "…"
            if _BOOKLET_CLOSE_FENCE not in candidate[open_idx:]:
                return candidate + close_suffix
        elif open_idx > 4 and open_idx <= max_len:
            return text[: open_idx - 1].rstrip("；:; ") + "…"
    return text[: max_len - 1] + "…"


def _v08_matter_craft_cue(
    space: Optional[Mapping[str, Any]],
    *,
    include_private: bool,
) -> str:
    """One short phrase about a half-finished craft the real room already holds.

    Reads only what ``read_matter_space_view`` already projects; it never writes and
    never creates a file.  Under ``include_private=False`` an object that is itself
    private, or that sits in a private zone, is simply invisible -- a partner
    projection can never leak it through here.
    """

    if not isinstance(space, Mapping):
        return ""
    zones = {
        str(row.get("zone_id")): row
        for row in (space.get("zones") or [])
        if isinstance(row, Mapping)
    }
    objects = [row for row in (space.get("objects") or []) if isinstance(row, Mapping)]

    def visible(obj: Mapping[str, Any]) -> bool:
        if obj.get("active") is False:
            return False
        if include_private:
            return True
        if str(obj.get("visibility") or "shared") == "private":
            return False
        parent = zones.get(str(obj.get("parent_id") or ""))
        return not (parent is not None and str(parent.get("visibility") or "shared") == "private")

    def label(obj: Mapping[str, Any]) -> str:
        return str(obj.get("label_cn") or obj.get("object_id") or "手边物件")[:16]

    def units(value: Any) -> int:
        return value if isinstance(value, int) and not isinstance(value, bool) else 0

    # At most one cue, most specific first.  A room can carry several half-finished
    # things; one phrase is enough to say "there is an open thread here" without a list.
    for obj in objects:
        if visible(obj) and str(obj.get("fit_status") or "") == "oversized_unfitted":
            return "有件%s穿着不合身、还没改" % label(obj)
    for obj in objects:
        if (
            visible(obj)
            and units(obj.get("material_units")) >= 2
            and str(obj.get("parent_id") or "") == "home_desk"
        ):
            return "桌上%s攒着好几份材料，可以拆开或拼起来" % label(obj)
    for obj in objects:
        if visible(obj) and obj.get("transcribed_source"):
            return "有张从别处抄来的底稿"
    for obj in objects:
        if visible(obj) and str(obj.get("wear_state") or "") == "patched":
            return "有件补过的%s还穿着" % label(obj)
    return ""


def _v08_matter_loan_cue(
    space: Optional[Mapping[str, Any]],
    *,
    include_private: bool,
) -> str:
    """One short, neutral phrase about a borrowed thing still at hand.

    Reads only what ``read_matter_space_view`` already projects; it never writes and
    never creates a file.  A loan is a plain physical fact -- "this is not mine, take
    it back" -- never a debt or guilt signal.  Under ``include_private=False`` an
    object that is itself private, or that sits in a private zone, is invisible.
    """

    if not isinstance(space, Mapping):
        return ""
    zones = {
        str(row.get("zone_id")): row
        for row in (space.get("zones") or [])
        if isinstance(row, Mapping)
    }
    for obj in (space.get("objects") or []):
        if not isinstance(obj, Mapping):
            continue
        if obj.get("active") is False:
            continue
        if not include_private:
            if str(obj.get("visibility") or "shared") == "private":
                continue
            parent = zones.get(str(obj.get("parent_id") or ""))
            if parent is not None and str(parent.get("visibility") or "shared") == "private":
                continue
        loan = obj.get("loan_meta")
        if not isinstance(loan, Mapping):
            continue
        if str(loan.get("loan_status") or "") != "borrowed":
            continue
        label = str(obj.get("label_cn") or obj.get("object_id") or "借来的物件")[:16]
        return "手边有借来的「%s」待归还" % label
    return ""


def _v08_matter_scaffold_or_absence_cue(
    space: Optional[Mapping[str, Any]],
    *,
    include_private: bool,
) -> str:
    """At most one calm phrase about a familiar spot now empty or a ready workspace.

    Reads only what ``read_matter_space_view`` already projects; it never writes and
    never creates a file.  Two strict gates apply:

    * an *absence* phrase is shown only for a cue genuinely witnessed as empty
      (``epistemic_state == "witnessed_empty"``, never blame) -- an occluded or
      unobserved spot emits nothing, and a temporary unfamiliar object has no
      background expectation to violate at all;
    * a *scaffold* phrase is shown only for a real ``ready_at_hand`` surface; it is a
      factual ease note derived live from the physical objects, never a phase score.

    Under ``include_private=False`` a private cue/surface is simply invisible -- a
    partner projection can never leak it through here.
    """

    if not isinstance(space, Mapping):
        return ""

    def _visible(row: Any) -> bool:
        if not isinstance(row, Mapping):
            return False
        if include_private:
            return True
        if str(row.get("visibility") or "shared") == "private":
            return False
        return row.get("private") is not True

    # 1) A familiar object that used to live here is now seen to be away.
    for row in (space.get("familiar_absence_cues") or []):
        if not _visible(row):
            continue
        if str(row.get("epistemic_state") or "") != "witnessed_empty":
            continue
        if row.get("zero_blame") is False:
            continue
        phrase = str(row.get("cue_cn") or "").strip()
        if not phrase:
            label = str(row.get("label_cn") or "").strip()
            zone = str(
                row.get("expected_zone_label_cn") or row.get("zone_label_cn") or ""
            ).strip()
            if label and zone:
                phrase = "平时搁在%s的「%s」这会儿空着" % (zone, label)
            elif label:
                phrase = "「%s」这会儿不在常放的位置" % label
        if phrase:
            return phrase[:40]

    # 2) A real surface left at hand, so starting the next act is friction-free.
    for row in (space.get("workspace_scaffolds") or []):
        if not _visible(row):
            continue
        if str(row.get("startup_ease") or "") != "ready_at_hand":
            continue
        if str(row.get("ready_domain") or "") not in (
            "craft_or_writing",
            "warm_tea_or_cooking",
        ):
            continue
        phrase = str(row.get("summary_cn") or "").strip()
        if phrase:
            return phrase[:40]
    return ""


def _format_microzone_salience_snippet(
    microzone: Optional[Mapping[str, Any]],
    *,
    include_private: bool,
) -> str:
    """One short phrase about a microzone condition that is *actually* worth mentioning.

    This is the strict Background-Silence / Change-Salience gate from v3.0 Ch.33 §五 and
    v0.4 Ch.41 §六: a calm, comfortable indoor microzone is background noise and emits
    **zero characters** -- no sunny/cozy chatter ever reaches the context or the model.
    A phrase appears only when the room genuinely changed how it feels to sit there:

    * hard light at the active spot (``light_quality`` ``glare`` / ``dim``),
    * ``rain_splash`` / ``chilly_draft``,
    * a non-empty ``aroma_cue_cn`` (8A only emits this for real warm food/drink),
    * a preserved work breakpoint -- and *only* when the caller may see private rows.

    The helper is a pure read of the projected mapping; it never writes and never
    creates a file, so a missing state file simply yields ``""``.
    """

    if not isinstance(microzone, Mapping):
        return ""
    # Accept either the ecology mapping directly or a wrapper that nests it.
    inner = microzone.get("microzone_ecology")
    if isinstance(inner, Mapping):
        microzone = inner

    light = str(microzone.get("light_quality") or "").strip().lower()
    draft = str(microzone.get("draft_state") or "").strip().lower()
    aroma = _one_line(microzone.get("aroma_cue_cn"), 24)
    comfort = str(
        microzone.get("spot_comfort")
        or microzone.get("comfort_level")
        or microzone.get("comfort_state")
        or ""
    ).strip().lower()
    calm = str(
        microzone.get("spot_mood")
        or microzone.get("ambience")
        or microzone.get("mood")
        or ""
    ).strip().lower()
    quiet = microzone.get("is_quiet_background") is True

    continuity = microzone.get("continuity_preserved") is True
    breakpoint_cn = _one_line(
        microzone.get("preserved_breakpoint_cn") or microzone.get("breakpoint_cn"), 30
    )
    shared = str(microzone.get("visibility") or "shared").strip().lower() == "shared"
    allow_breakpoint = bool(continuity and breakpoint_cn and (include_private or shared))

    has_light = light in ("glare", "dim")
    has_draft = draft in ("rain_splash", "chilly_draft")

    # Background-silence: a quiet, comfortable, calm microzone with no real cue adds
    # nothing.  (The signal checks below already cover this; the explicit guard keeps
    # the intent obvious and stops any future "cozy weather" chatter from creeping in.)
    if quiet and not aroma and not has_light and not has_draft and not allow_breakpoint:
        comfortable = comfort.startswith("comfort") or "舒适" in comfort
        peaceful = calm.startswith("calm") or "静" in calm
        if comfortable and peaceful:
            return ""

    if not (has_light or has_draft or aroma or allow_breakpoint):
        return ""

    bits: list[str] = []
    if light == "glare":
        bits.append("窗边光线刺眼")
    elif light == "dim":
        bits.append("屋里光线有点暗")
    if draft == "rain_splash":
        bits.append("窗边溅进雨点")
    elif draft == "chilly_draft":
        bits.append("窗边有股冷风")
    if aroma:
        bits.append("近旁飘着" + aroma)
    if allow_breakpoint:
        # Only ever reaches a partner projection when the row is explicitly shared.
        bits.append("手头那段%s还没收尾" % breakpoint_cn)
    if not bits:
        return ""
    return "；".join(bits)[:90]


#: Pre-miss wording a God view would use to hint "something was moved while you
#: were not looking".  Such a hint is never injected into lived context before
#: the subject actually reaches the spot: only a real ``not_at_last_seen_place``
#: miss may be mentioned (and even then the new location is never named).
_PRE_MISS_STALE_HINT_TOKENS = (
    "被挪过",
    "还没重新看一眼",
    "还没重新看",
    "不在原印象位置",
    "印象偏差",
)


def _matter_hint_is_pre_miss_stale(text: str) -> bool:
    return any(token in text for token in _PRE_MISS_STALE_HINT_TOKENS)


_V08_ZONE_LABEL_ZH = {
    "window_side": "窗边",
    "desk_side": "书桌旁",
    "bed_side": "床边",
    "home_desk": "书桌",
    "dining_table": "餐桌",
    "kitchen_counter": "灶台边",
    "home_bed": "床边",
    "home_staging_corner": "角落",
    "bookshelf": "书架",
}


def _v08_object_visible_for_actor(
    obj: Mapping[str, Any],
    zones: Mapping[str, Mapping[str, Any]],
    *,
    include_private: bool,
) -> bool:
    """Partner-safe visibility: a private object or private zone is simply absent."""

    if obj.get("active") is False:
        return False
    if include_private:
        return True
    if str(obj.get("visibility") or "shared") == "private":
        return False
    parent = zones.get(str(obj.get("parent_id") or ""))
    return not (
        parent is not None and str(parent.get("visibility") or "shared") == "private"
    )


def _v08_zone_nickname_cue(
    space: Optional[Mapping[str, Any]],
    *,
    include_private: bool,
) -> str:
    """Ch.16 §3 #13: her own corner vocabulary, never leaked before it is shared.

    ``include_private=False`` drops every ``shared_with_partner != True`` row --
    there is no hidden count and no placeholder.  A shared name rides after the
    real zone label as ``(也叫「雨棚」)``; an unshared name only reaches her own
    context (``include_private=True``) and carries an explicit reminder that the
    partner does not know it yet.
    """

    if not isinstance(space, Mapping):
        return ""
    rows = space.get("zone_nicknames")
    if not isinstance(rows, list):
        return ""
    zone_label = {
        str(row.get("zone_id")): _one_line(row.get("label_cn"), 12)
        for row in (space.get("zones") or [])
        if isinstance(row, Mapping) and row.get("zone_id")
    }
    parts: list[str] = []
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        name = _one_line(row.get("nickname_cn"), 12)
        if not name:
            continue
        shared = row.get("shared_with_partner") is True
        if not shared and not include_private:
            continue
        zid = str(row.get("zone_id") or "")
        label = zone_label.get(zid) or _V08_ZONE_LABEL_ZH.get(zid) or zid or "这里"
        if shared:
            parts.append(f"{label}(也叫「{name}」)")
        else:
            parts.append(f"{label}(私下叫「{name}」[私人称呼·伴侣未懂])")
        if len(parts) >= 2:
            break
    return "、".join(parts)


def _v08_matter_scalding_cue(
    space: Optional[Mapping[str, Any]],
    *,
    now_dt: Optional[datetime],
    include_private: bool,
) -> str:
    """A just-poured drink still too hot is one honest physical fact.

    Emitted only while the objective ``scalding_until_iso`` deadline is in the
    future; once the real clock passes it nothing is rendered.  It reports a
    wait, never that the drink was consumed.
    """

    if now_dt is None or not isinstance(space, Mapping):
        return ""
    zones = {
        str(row.get("zone_id")): row
        for row in (space.get("zones") or [])
        if isinstance(row, Mapping)
    }
    for obj in (space.get("objects") or []):
        if not isinstance(obj, Mapping):
            continue
        if str(obj.get("item_kind") or "") != "drink":
            continue
        if not _v08_object_visible_for_actor(obj, zones, include_private=include_private):
            continue
        deadline = _parse_iso(obj.get("scalding_until_iso"))
        if deadline is not None and now_dt < deadline:
            return "手边热饮还烫嘴(晾几分钟)"
    return ""


def _v08_matter_bookmark_cue(
    space: Optional[Mapping[str, Any]],
    *,
    include_private: bool,
) -> str:
    """Ch.16 §3 #14: a page mark is only ever a position, never comprehension."""

    if not isinstance(space, Mapping):
        return ""
    zones = {
        str(row.get("zone_id")): row
        for row in (space.get("zones") or [])
        if isinstance(row, Mapping)
    }
    for obj in (space.get("objects") or []):
        if not isinstance(obj, Mapping):
            continue
        if not _v08_object_visible_for_actor(obj, zones, include_private=include_private):
            continue
        page: Any = None
        assoc = obj.get("subject_association")
        if isinstance(assoc, Mapping):
            page = assoc.get("bookmark_page")
        if page is None and isinstance(obj.get("reading_mark"), Mapping):
            page = obj["reading_mark"].get("bookmark_page")
        if isinstance(page, int) and not isinstance(page, bool) and page > 0:
            return f"书签在第{page}页"
    return ""


_V08_STAGING_CORNER_ZONE_ID = "home_staging_corner"


def _v08_staging_count(value: Any) -> Optional[int]:
    """Read a plain non-negative slot count; booleans and fractions are never counts."""

    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return None


def _v08_matter_staging_corner_cue(
    space: Optional[Mapping[str, Any]],
    *,
    include_private: bool,
) -> str:
    """One very light note when the drop-off corner gets crowded -- never a chore list.

    Reads only the actor's own projection: the whitelisted ``staging_corner`` block
    from the desktop layer when present, otherwise the ``zones`` / ``objects`` view.
    A partner projection can never infer a private item from the corner's size, since
    only objects it may see are counted.  Zero or one ordinary thing is a calm corner
    and emits exactly ``""`` so the quiet-silence gate and the 2800-char ceiling hold.
    """

    if not isinstance(space, Mapping):
        return ""
    zones = [row for row in (space.get("zones") or []) if isinstance(row, Mapping)]
    zone = next(
        (
            row
            for row in zones
            if str(row.get("zone_id") or "") == _V08_STAGING_CORNER_ZONE_ID
        ),
        None,
    )
    if (
        zone is not None
        and not include_private
        and str(zone.get("visibility") or "shared") == "private"
    ):
        return ""
    corner = space.get("staging_corner")
    capacity: Optional[int] = None
    occupied: Optional[int] = None
    is_full = False
    if isinstance(corner, Mapping):
        if zone is None and str(corner.get("zone_id") or "") != _V08_STAGING_CORNER_ZONE_ID:
            return ""
        if not include_private and (
            str(corner.get("visibility") or "shared") == "private"
            or corner.get("private") is True
        ):
            return ""
        raw_capacity = _v08_staging_count(corner.get("capacity_slots"))
        if raw_capacity is not None and 1 <= raw_capacity <= 12:
            capacity = raw_capacity
        occupied = _v08_staging_count(corner.get("occupied_slots"))
        is_full = corner.get("is_full") is True
    if occupied is None and zone is not None:
        zone_map = {str(zone.get("zone_id")): zone}
        occupied = sum(
            1
            for obj in (space.get("objects") or [])
            if isinstance(obj, Mapping)
            and str(obj.get("parent_id") or "") == _V08_STAGING_CORNER_ZONE_ID
            and _v08_object_visible_for_actor(
                obj, zone_map, include_private=include_private
            )
        )
    if capacity is None and zone is not None:
        raw_capacity = _v08_staging_count(zone.get("capacity_slots"))
        if raw_capacity is not None and 1 <= raw_capacity <= 12:
            capacity = raw_capacity
    if occupied is None or occupied < 0:
        return ""
    # 0 或 1 件平常东西就是平静的角落：严格零字符，绝不打破静默门禁。
    if occupied <= 1:
        return ""
    if capacity is not None:
        occupied = min(occupied, capacity)
        if is_full or occupied >= capacity:
            return "暂放角放满了(%d/%d)" % (occupied, capacity)
        return "暂放角放着%d/%d件" % (occupied, capacity)
    if is_full:
        return "暂放角放满了"
    return "暂放角放着%d件" % occupied


def _v08_matter_general_use_cue(
    matter_space: Optional[Mapping[str, Any]],
    *,
    include_private: bool,
    incoming_text: str = "",
) -> str:
    """Zero-write summary of active declarative readable/device use states."""
    if not isinstance(matter_space, Mapping):
        return ""
    raw_objs = matter_space.get("objects")
    if not isinstance(raw_objs, list):
        return ""
    query = str(incoming_text or "").strip()
    ordered_objs = sorted(
        (obj for obj in raw_objs if isinstance(obj, Mapping)),
        key=lambda obj: (
            0
            if (
                query
                and str(obj.get("label_cn") or obj.get("object_id") or "").strip()
                and str(obj.get("label_cn") or obj.get("object_id") or "").strip() in query
            )
            else 1
        ),
    )
    snippets: list[str] = []
    for obj in ordered_objs:
        if not include_private and str(obj.get("visibility") or "shared") == "private":
            continue
        up = obj.get("use_profile")
        us = obj.get("use_state")
        if not isinstance(up, Mapping) or not isinstance(us, Mapping):
            continue
        by_cap = us.get("by_capability")
        if not isinstance(by_cap, Mapping):
            continue
        label = str(obj.get("label_cn") or obj.get("object_id") or "")[:18]
        if not label:
            continue
        private_tag = (
            "[未向伴侣公开·勿顺嘴说漏] "
            if include_private and str(obj.get("visibility") or "shared") == "private"
            else ""
        )
        for cap in up.get("capabilities") or ():
            if not isinstance(cap, Mapping):
                continue
            cid = str(cap.get("capability_id") or "")
            kind = str(cap.get("kind") or "")
            st = by_cap.get(cid)
            if not isinstance(st, Mapping):
                continue
            availability = cap.get("availability") or {}
            if availability.get("available") is False:
                snippets.append(f"{private_tag}{label}当前不能{cap.get('label_cn') or '使用这项用途'}：{str(availability.get('message_cn') or '')[:100]}")
                if len(snippets) >= 4:
                    return "；".join(snippets)
            if kind == "readable":
                if cap.get("requires_light") is True:
                    light_text = {"dim": "此处光线偏暗，需先照明", "glare": "此处反光刺眼，需先调整光线",
                                  "unknown": "此处照明尚不明确"}.get(obj.get("local_light"))
                    if light_text:
                        snippets.append(f"{private_tag}{label}：{light_text}")
                cur_p = int(st.get("current_page") or 0)
                tot_p = int(st.get("total_pages") or 0)
                if cur_p >= 1 and tot_p >= 1:
                    snippets.append(f"{private_tag}{label}读到第{cur_p}/{tot_p}页")
            elif kind == "device":
                if st.get("timer_status") == "running":
                    snippets.append(f"{private_tag}{label}定时运行，到{str(st.get('mode_deadline_at') or '')[11:16]}自动回到{st.get('timer_next_mode') or '停用档'}（设备变化，不代表做完活动）")
                elif st.get("last_auto_transition_at"):
                    snippets.append(f"{private_tag}{label}已到时自动回到{st.get('last_auto_transition_to') or '停用档'}，没有据此补写主体行为")
                cur_m = str(st.get("current_mode") or "").strip()
                use_cnt = int(st.get("use_count") or 0)
                res_left = st.get("resource_left")
                if cur_m and (use_cnt > 0 or res_left is not None):
                    res_part = f"余{res_left}" if res_left is not None else ""
                    snippets.append(f"{private_tag}{label}处于{cur_m}" + (f"({res_part})" if res_part else ""))
            if len(snippets) >= 4:
                return "；".join(snippets)
    return "；".join(snippets)


def _format_v08_living_traces_micro(
    doc: Optional[Mapping[str, Any]],
    *,
    include_private: bool,
    now_dt: Optional[datetime] = None,
    matter_space: Optional[Mapping[str, Any]] = None,
    incoming_text: str = "",
) -> str:
    """One bounded line about the room's current traces and saved routines.

    Private rows are either not present at all (partner/HTTP projection) or, when a
    verified subject capability allowed them through, carry the explicit
    "do not blurt this out" tag.  Never longer than ~150 characters.

    ``matter_space`` lets the caller pass a freshly read zero-write room
    projection (``world/v08_matter_space.json``) even when the stored living-traces
    summary carries none; ``now_dt`` drives the honest scalding deadline.  A calm
    room with no real cue contributes exactly ``""``.
    """

    doc = doc if isinstance(doc, Mapping) else {}
    space = (
        matter_space
        if isinstance(matter_space, Mapping)
        else (doc.get("matter_space") if isinstance(doc.get("matter_space"), Mapping) else None)
    )
    traces: list[Mapping[str, Any]] = [
        row
        for row in (doc.get("active_traces") or doc.get("traces") or [])
        if isinstance(row, Mapping)
    ]
    if not include_private:
        traces = [row for row in traces if str(row.get("visibility") or "shared") == "shared"]
    routines: list[Mapping[str, Any]] = [
        row for row in (doc.get("routines") or []) if isinstance(row, Mapping)
    ]
    if not include_private:
        routines = [row for row in routines if str(row.get("visibility") or "shared") == "shared"]

    parts: list[str] = []
    for row in traces[:2]:
        author = "伴侣刚留下" if str(row.get("author_side") or "") == "partner" else "自己留的"
        private_tag = (
            "[未向伴侣公开·勿顺嘴说漏] "
            if include_private and str(row.get("visibility") or "shared") == "private"
            else ""
        )
        remaining = row.get("remaining_minutes")
        if str(row.get("fade_mode") or "timed") == "until_touched":
            fade = "碰到才退"
        elif isinstance(remaining, int) and remaining > 0:
            fade = "%d分钟后自然淡去" % remaining
        else:
            fade = ""
        where = str(row.get("object_label_cn") or row.get("object_id") or "手边物件")[:24]
        sticker = str(row.get("state_sticker_cn") or "")[:40]
        parts.append("%s%s：%s（%s%s）" % (
            private_tag, where, sticker, author, ("，" + fade) if fade else ""
        ))
    # Microzone salience gate: only a genuinely changed room (glare / dim / rain splash
    # / cold draft / real aroma / a preserved breakpoint the caller may see) contributes
    # a phrase.  A quiet, calm, comfortable microzone adds *zero* characters.
    microzone_snippet = _format_microzone_salience_snippet(
        doc.get("microzone_ecology") or doc.get("microzone"),
        include_private=include_private,
    )
    if microzone_snippet:
        parts.append(microzone_snippet)
    # Ch.21 §3 small honestities first: a still-scalding drink, her own corner
    # name (public or privately-tagged), and an honest page bookmark.  Folded in
    # ahead of the longer routine/matter lists so the 160-char cap keeps them.
    scalding_cue = _v08_matter_scalding_cue(
        space, now_dt=now_dt, include_private=include_private
    )
    if scalding_cue:
        parts.append(scalding_cue)
    nickname_cue = _v08_zone_nickname_cue(space, include_private=include_private)
    if nickname_cue:
        parts.append(nickname_cue)
    bookmark_cue = _v08_matter_bookmark_cue(space, include_private=include_private)
    if bookmark_cue:
        parts.append(bookmark_cue)
    # One optional half-finished-craft cue, folded in right after the traces so the
    # 160-char cap cannot silently drop it behind a long routine/matter list.
    craft_cue = _v08_matter_craft_cue(
        space, include_private=include_private
    )
    if craft_cue:
        parts.append(craft_cue)
    # One optional neutral loan cue: a borrowed thing still at hand is a physical
    # fact to return, never a debt/guilt score.  Folded in before the longer routine
    # and matter lists so the 160-char cap cannot silently drop it.
    loan_cue = _v08_matter_loan_cue(
        space, include_private=include_private
    )
    if loan_cue:
        parts.append(loan_cue)
    # One calm absence / ready-workspace phrase, folded in before routines so the
    # 160-char cap cannot silently drop it behind a long routine/matter list.
    scaffold_cue = _v08_matter_scaffold_or_absence_cue(
        space, include_private=include_private
    )
    if scaffold_cue:
        parts.append(scaffold_cue)
    # Ch.25 drop-off corner: two or more visible things is a light physical fact,
    # never a debt/guilt score; zero or one stays exactly silent.
    staging_corner_cue = _v08_matter_staging_corner_cue(
        space, include_private=include_private
    )
    if staging_corner_cue:
        parts.append(staging_corner_cue)
    general_use_cue = _v08_matter_general_use_cue(
        space, include_private=include_private, incoming_text=incoming_text
    )
    if general_use_cue:
        parts.append(general_use_cue)
    if routines:
        parts.append("顺手小套路：" + "、".join(
            str(row.get("title_cn") or "")[:20] for row in routines[:2] if row.get("title_cn")
        ))
    matter_lines: list[str] = []
    for hint in (doc.get("matter_hints") or []):
        if isinstance(hint, Mapping):
            text = str(hint.get("text_cn") or hint.get("text") or "").strip()
            hidden = bool(hint.get("private"))
        else:
            text = str(hint or "").strip()
            hidden = False
        if not text:
            continue
        if _matter_hint_is_pre_miss_stale(text):
            # God-view stale hint: never leak before the subject discovers it.
            continue
        if not include_private and (hidden or "私人" in text or "抽屉" in text):
            continue
        if include_private and hidden:
            text = "[未向伴侣公开·勿顺嘴说漏] " + text
        matter_lines.append(text[:48])
        if len(matter_lines) >= 2:
            break
    if matter_lines:
        parts.append("手边：" + "；".join(matter_lines))
    if not parts:
        return ""
    return ("- 屋里动态：" + "；".join(parts))[:160]


_OPTIONAL_BODY_MODULE_IDS: tuple[str, ...] = (
    "migraine_sensitivity",
    "sleep_sensitivity",
    "seasonal_allergies",
    "thermoregulation_sensitivity",
)
_PARTNER_CARE_KIND_ZH: dict[str, str] = {
    "warm_water": "递温水",
    "warm_compress": "备热敷",
    "blanket": "添薄毯",
    "quiet_company": "安静陪着",
    "rest": "让先歇着",
    "tea": "泡热茶",
    "dim_light": "调暗灯光",
}


def _format_v08_composable_body_micro(
    doc: Optional[Mapping[str, Any]],
    *,
    include_private: bool,
) -> str:
    """One concise private body-care cue, never longer than 120 characters.

    Only rendered when the subject view is permitted (``include_private``) and a real
    body pack / optional sensitivity module is enabled *and* actively expressing a
    current feeling / supply need / garment care / care hint.  A disabled or quiet
    pack emits ``""`` so no context token is ever wasted.  Ch.132: active body
    discomfort explicitly carries ``非情绪迁怒``.
    """

    if not include_private or not isinstance(doc, Mapping):
        return ""

    def _pack(name: str) -> Mapping[str, Any]:
        direct = doc.get(name)
        if isinstance(direct, Mapping):
            return direct
        # A projection carries ``body_packs`` / ``optional_modules``; raw disk state carries ``packs``.
        for container in ("optional_modules", "body_packs", "packs"):
            packs = doc.get(container)
            if isinstance(packs, Mapping) and isinstance(packs.get(name), Mapping):
                return packs[name]
        return {}

    def _enabled(pack: Mapping[str, Any]) -> bool:
        return bool(pack) and pack.get("enabled") is not False

    parts: list[str] = []
    feelings: list[str] = []
    cycle = _pack("menstrual_cycle")
    if _enabled(cycle):
        c_feel = _one_line(
            cycle.get("current_feeling_cn") or cycle.get("feeling_cn"), 30
        )
        if c_feel:
            feelings.append(c_feel)

    # Ch.51: optional 4 sensitivity modules' active feelings
    for mod_id in _OPTIONAL_BODY_MODULE_IDS:
        mod = _pack(mod_id)
        if not _enabled(mod):
            continue
        if mod.get("active") is False:
            continue
        m_feel = _one_line(mod.get("current_feeling_cn") or mod.get("feeling_cn"), 24)
        if m_feel and m_feel not in feelings:
            feelings.append(m_feel)

    if feelings:
        parts.append("当下体感：" + "；".join(feelings[:2]))

    # Ch.51: needs_supply_change (cycle active supply need)
    needs_supply = bool(
        (_enabled(cycle) and cycle.get("needs_supply_change") is True)
        or (
            not (cycle and cycle.get("enabled") is False)
            and doc.get("needs_supply_change") is True
        )
    )
    if needs_supply:
        parts.append("需备换用品")

    nocturnal = _pack("nocturnal_emission")
    pending = nocturnal.get("pending_garment_care") is True if nocturnal else False
    if not pending and doc.get("pending_garment_care") is True:
        pending = True
    if pending:
        label = _one_line(
            nocturnal.get("garment_label_cn")
            or nocturnal.get("garment_care_note_cn")
            or nocturnal.get("garment_note_cn")
            or doc.get("garment_care_note_cn")
            or doc.get("garment_note_cn"),
            26,
        )
        parts.append("衣物留意：" + (label or "夜里沾到的衣物先搁着，得空再处理"))

    # Ch.51: shared_care_hint / recent_partner_care
    raw_hint = doc.get("shared_care_hint")
    hint_txt = ""
    if isinstance(raw_hint, Mapping):
        hint_txt = _one_line(raw_hint.get("text_cn") or raw_hint.get("hint_cn"), 18)
    elif isinstance(raw_hint, str):
        hint_txt = _one_line(raw_hint, 18)
    if hint_txt:
        parts.append("已告近况：" + hint_txt)

    raw_care = doc.get("recent_partner_care")
    if not isinstance(raw_care, list):
        raw_care = doc.get("partner_care_log") if isinstance(doc.get("partner_care_log"), list) else []
    if raw_care:
        last_care = raw_care[-1]
        care_txt = ""
        if isinstance(last_care, Mapping):
            care_txt = _one_line(last_care.get("note_cn") or last_care.get("text_cn"), 16)
            if not care_txt:
                ck = str(last_care.get("care_kind") or last_care.get("kind") or "").strip().lower()
                care_txt = _PARTNER_CARE_KIND_ZH.get(ck, _one_line(ck, 14))
        elif isinstance(last_care, str):
            care_txt = _one_line(last_care, 16)
        if care_txt:
            parts.append("伴侣照料：" + care_txt)

    if not parts:
        return ""

    # Ch.132: whenever active body discomfort is surfaced, preserve ``非情绪迁怒`` inside <= 120 chars
    if feelings:
        suffix = "；非情绪迁怒"
        prefix = "- 身体照料：" + "；".join(parts)
        max_prefix = 120 - len(suffix)
        if len(prefix) > max_prefix:
            prefix = _truncate_section(prefix, max_prefix)
        return prefix + suffix
    return _truncate_section("- 身体照料：" + "；".join(parts), 120)


# ---------------------------------------------------------------------------------------------
# v0.8 emergent echoes: shared idioms / wake-on-cue future questions / reinterpreted memories
# / divergent notices.  Pure read-only projection -- the incoming turn text is only ever a
# substring matcher, never a trigger for persistence or side effects.
# ---------------------------------------------------------------------------------------------

#: Cue words that let a section borrow priority when the partner's own words touch it.
_V08_TRACE_CUE_WORDS = (
    "冰箱", "灶", "锅", "杯", "热", "冷", "吃", "喝", "放", "挪", "贴纸", "做饭", "水", "收",
)
_V08_ENC_CUE_WORDS = ("书", "页", "卡片", "读", "递", "听说", "邻", "铺")
_V08_BODY_CUE_WORDS = ("冷", "热", "累", "睡", "病", "疼", "发烧", "饿", "渴", "穿", "身体")
_V08_ANCHOR_CUE_WORDS = (
    "约", "衣服", "出门", "重逢", "习惯", "周年", "纪念日", "第一天", "首日", "初居", "屋里", "变化", "留念", "生日",
)
_V05_TOWN_CUE_WORDS = (
    "镇上", "小镇", "街上", "天气", "下雨", "刮风", "风大", "晴天", "阴天",
    "街坊", "邻居", "茶馆", "书店", "摊子", "集市", "心愿", "梦",
    "新品", "上新", "在架", "活动", "打烊", "烘衣房", "望远镜", "渡口",
    "姜汤", "留书", "传闻", "听说", "琢磨", "线索", "疑问", "弄懂",
)
_V08_MEMORY_CUE_WORDS = (
    "记忆", "想起", "记得", "以前", "从前", "那时", "当初", "旧事", "回忆",
    "说法", "话", "写法", "作品", "稿",
)
#: 0.3 Ch.36B economy/kitchen cues: money talk, budget, gifts, cooking and shared meals.
_V03_ECON_KITCHEN_CUE_WORDS = (
    "花钱", "预算", "钱包", "存钱", "兼职", "礼物", "资助",
    "做饭", "做菜", "热汤", "冰箱", "食材", "吃饭", "厨房", "泡茶", "咖啡",
)
#: 0.3 Ch.36B desk/hand/co-presence cues: sitting together, touch, shared time.
_V03_DESK_CO_PRESENCE_CUE_WORDS = (
    "书桌", "共处", "坐旁边", "一起", "牵手", "拥抱", "靠", "手",
)
#: 0.3 Ch.39-44 cues: rupture/repair, boundaries, plans and check-in warmth.
_V03_CH39_44_CUE_WORDS = (
    "吵架", "道歉", "别扭", "冷战", "话题", "回头再聊", "想你", "最近怎么样",
    "低落", "难过", "帮忙", "帮个忙", "日程", "计划", "停一下", "边界", "先不了",
)


def _incoming_touches(text: str, needles: tuple[str, ...]) -> bool:
    """True when any non-empty cue word appears in the (already stripped) incoming text."""

    if not text:
        return False
    return any(needle and needle in text for needle in needles)


#: The partner's own words that mark a real errand-in-progress (v0.4 Ch.48 §九 Condition B).
_URGENCY_MARKERS = (
    "急事", "赶紧", "马上", "来不及", "出事了", "现在就要", "十万火急",
)
#: Concise exception cue: the usual "wrap up first / reply later" habit yields this turn only.
#: Phrased partner-neutrally so it never hard-codes a name or pronoun.
_URGENCY_EXCEPTION_CUE = (
    "对方提及急事：平时先收尾或稍后回的习惯本轮让位，先直接回应眼下事情"
)
#: Preference scopes/words describing a deferred-reply habit learned through v04 elastic play.
_DEFERRED_REPLY_PREF_SCOPES = frozenset({
    "partner_explanation", "reply", "deferred_reply", "conversation",
})
_DEFERRED_REPLY_PREF_WORDS = ("收尾", "稍后回", "再聊", "晚点回", "先忙", "忙的时候")


def _incoming_shows_urgency(clean_incoming: str) -> bool:
    """True when the partner's own (already stripped) words carry a clear urgency marker."""

    return _incoming_touches(clean_incoming, _URGENCY_MARKERS)


def _has_deferred_reply_preference(v04_ep: Optional[Mapping[str, Any]]) -> bool:
    """True when a v04 elastic-play scoped preference records a deferred-reply habit."""

    if not isinstance(v04_ep, Mapping):
        return False
    raw = v04_ep.get("scoped_preferences")
    if isinstance(raw, Mapping):
        prefs = list(raw.values())
    elif isinstance(raw, (list, tuple)):
        prefs = list(raw)
    else:
        return False
    for row in prefs:
        if not isinstance(row, Mapping):
            continue
        if str(row.get("status") or "active").strip().lower() in ("revoked", "expired"):
            continue
        scope = str(row.get("scope") or "").strip().lower()
        text = _one_line(
            row.get("instruction") or row.get("preference") or row.get("style") or row.get("mode"),
            60,
        )
        if scope in _DEFERRED_REPLY_PREF_SCOPES or any(
            word in text for word in _DEFERRED_REPLY_PREF_WORDS
        ):
            return True
    return False


def _v08_idiom_is_active(row: Mapping[str, Any]) -> bool:
    """A shared idiom stays wakeable until it is explicitly faded or retired."""

    if row.get("faded") is True:
        return False
    status = str(row.get("status") or "").strip().lower()
    return status not in ("faded", "retired", "archived")


def _craft_genealogy_tokens(text: str) -> list[str]:
    """Bounded phrase tokens for craft-genealogy recall (no word-segmenter needed).

    Chinese sentences have no spaces, so short sub-phrases and sliding 4/3/2-char
    windows are emitted; ASCII words keep their whole form when long enough.
    """

    out: list[str] = []
    for chunk in re.split(r"[\s,，、。;；:：()（）「」<>【】/]+", str(text or "")):
        chunk = chunk.strip().lower()
        if not chunk:
            continue
        if chunk.isascii():
            if len(chunk) >= 2:
                out.append(chunk)
            continue
        if len(chunk) <= 12:
            out.append(chunk)
        for size in (4, 3, 2):
            if len(chunk) < size:
                continue
            for start in range(0, len(chunk) - size + 1):
                out.append(chunk[start : start + size])
    return out


def _v08_craft_genealogy_tip(
    doc: Mapping[str, Any],
    *,
    clean_incoming: str,
    include_private: bool,
) -> str:
    """At most one applicable craft-genealogy tip, woken only by the present words.

    The private manuscript/draft reference (``source_work_ref``) is *never* rendered
    into the turn context -- not even under a subject view.  A worked method whose
    ``mismatch_boundary_cn`` fires against the current turn is surfaced as an honest
    caution instead of being mechanically replayed.  Under ``include_private=False``
    only rows explicitly marked ``shared_tip_only`` are considered.
    """

    rows = [row for row in (doc.get("craft_genealogy") or []) if isinstance(row, Mapping)]
    for row in rows:
        if str(row.get("outcome") or "worked").strip().lower() != "worked":
            continue
        if not include_private and row.get("shared_tip_only") is not True:
            continue
        problem = _one_line(row.get("problem_pattern_cn"), 60)
        operation = _one_line(row.get("operation_cn"), 60)
        tip = _one_line(row.get("shareable_tip_cn"), 60)
        domain = _one_line(row.get("domain_tag"), 24)
        tokens = _craft_genealogy_tokens(" ".join((problem, operation, tip, domain)))
        if not any(tok in clean_incoming for tok in tokens):
            continue
        boundary = _one_line(row.get("mismatch_boundary_cn"), 60)
        boundary_tokens = _craft_genealogy_tokens(boundary)
        mismatch = bool(boundary_tokens) and any(
            tok in clean_incoming for tok in boundary_tokens
        )
        if not mismatch and boundary:
            # A short partner phrase (e.g. "赶工交接") can itself sit inside the
            # stored boundary sentence; treat that as an honest boundary hit too.
            mismatch = any(
                tok in boundary
                for tok in _craft_genealogy_tokens(clean_incoming)
                if len(tok) >= 2
            )
        if mismatch:
            return "旧技法「%s」此刻未必合用：%s" % (
                (problem or operation or "这段")[:12],
                boundary[:24],
            )
        shown = tip or operation
        if not shown:
            continue
        domain_zh = {
            "craft_or_writing": "手作或写作",
            "warm_tea_or_cooking": "煮茶或做饭",
        }.get(domain, "")
        head = "旧技法可借" + ("（%s）" % domain_zh if domain_zh else "")
        return "%s：%s" % (head, shown[:44])
    return ""


def _v08_partial_reinterpretation_note(row: Mapping[str, Any]) -> str:
    """Concise partial-reinterpretation tail for one ``memory_reinterpretations`` row.

    Ch.23: a later reading may keep the old reservation beside a freshly noticed
    facet instead of flipping the whole episode.  Only the two caller-supplied
    fields are ever rendered; when neither is present the caller keeps the exact
    legacy line format.  A page is appended only when ``exact_page_known`` is
    literally ``True`` -- an unknown page never yields a guessed "第x页".
    """

    bits: list[str] = []
    reservation = _one_line(row.get("preserved_reservation_cn"), 36)
    if reservation:
        bits.append("留着原先介意的一处：%s" % reservation)
    facet = _one_line(row.get("appreciation_facet_cn"), 36)
    if facet:
        bits.append("新觉得有意思的一处：%s" % facet)
    if row.get("exact_page_known") is True:
        page = _one_line(row.get("exact_page_ref"), 24)
        digits = re.sub(r"\D", "", page)
        if digits:
            bits.append("翻到第%s页" % digits)
    if not bits:
        return ""
    return "（" + "；".join(bits) + "）"


def _format_v08_emergent_echoes_micro(
    doc: Optional[Mapping[str, Any]],
    *,
    incoming_text: str,
    include_private: bool,
    now_dt: datetime,
    v04_ep: Optional[Mapping[str, Any]] = None,
) -> str:
    """One bounded line of emergent echoes, woken only by the partner's own present words.

    Zero nagging: a future-self question or a reinterpreted memory is surfaced only when a
    keyword/anchor of it actually appears in ``incoming_text``.  Private rows are withheld
    entirely under a restricted view.  ``now_dt`` is the reference clock for a lingering
    thread's ``expires_at`` (a thread never auto-renews: once the clock reaches its expiry it
    simply stops being injected, while staying stored).  ``v04_ep`` is the ``v04_elastic_play``
    projection, read only to detect a learned deferred-reply habit.  Never touches disk or turn
    state.
    """

    if now_dt is None:
        now_dt = datetime.now(tz=timezone.utc)
    if not isinstance(doc, Mapping):
        return ""

    clean_incoming = strip_injected_turn_envelope(
        incoming_text if isinstance(incoming_text, str) else ""
    )
    parts: list[str] = []

    # 1) Shared idioms: render only the idiom whose exact phrase the partner just used.
    #    Mutual-consensus framing is reserved for peer-``confirmed`` rows.  A merely
    #    ``proposed`` row is still readable, but only as a one-sided proposal with
    #    explicit proposer attribution -- never as "our shared phrase" (and it earns
    #    zero mutual-consensus boost in ``_situation_boost``).
    idioms = [row for row in (doc.get("shared_idioms") or []) if isinstance(row, Mapping)]
    for row in idioms:
        if not _v08_idiom_is_active(row):
            continue
        phrase = _one_line(row.get("phrase"), 24)
        if not phrase or phrase not in clean_incoming:
            continue
        meaning = _one_line(row.get("meaning"), 40)
        origin = _one_line(row.get("origin"), 20)
        status = str(row.get("status") or "").strip().lower()
        if status == "proposed":
            proposer = str(row.get("proposed_by") or "").strip().lower()
            by_zh = (
                "由自己提出"
                if proposer == "subject"
                else ("由对方提出" if proposer == "partner" else "由一方提出")
            )
            parts.append(
                "说法提议中「%s」（%s，尚未双方确认）：%s（不必当成双方默契）"
                % (phrase, by_zh, meaning or "…")
            )
        else:
            # ``confirmed`` (or a legacy row that predates the status field) is a
            # genuine mutual tacit consensus.
            tail = (
                "（曾起于：%s；若忙或不方便，不必勉强照演）" % origin
                if origin
                else "（若忙或不方便，不必勉强照演）"
            )
            parts.append("默契说法「%s」：%s%s" % (phrase, meaning, tail))
        break

    # 2) Future-self questions: only the open question whose keyword/anchor matches today.
    open_questions = [
        row
        for row in (doc.get("future_self_questions") or [])
        if isinstance(row, Mapping) and str(row.get("status") or "open").strip().lower() == "open"
    ]
    if not include_private:
        open_questions = [
            row for row in open_questions if str(row.get("visibility") or "private") == "shared"
        ]
    for row in open_questions:
        question = _one_line(row.get("question_cn") or row.get("question"), 36)
        if not question:
            continue
        keywords = row.get("keywords") or row.get("trigger_keywords") or []
        keyword_hit = any(
            isinstance(word, str) and word and word in clean_incoming for word in keywords
        )
        anchor = _one_line(row.get("anchor_ref"), 40)
        anchor_hit = bool(anchor) and anchor in clean_incoming
        if not (keyword_hit or anchor_hit):
            continue
        private_tag = (
            "[未向伴侣公开·勿顺嘴说漏] "
            if include_private and str(row.get("visibility") or "private") != "shared"
            else ""
        )
        parts.append("%s留给未来的问题被触发：%s" % (private_tag, question))
        break

    # 3) Reinterpreted memories: wake on an episode/fact match; otherwise at most the single
    #    most recent visible reinterpretation, and only when the turn itself touches memories.
    reinterpretations = [
        row for row in (doc.get("memory_reinterpretations") or []) if isinstance(row, Mapping)
    ]
    if not include_private:
        reinterpretations = [
            row for row in reinterpretations if row.get("shared_with_partner") is True
        ]
    matched_memory = False
    for row in reinterpretations:
        title = _one_line(row.get("episode_title_cn"), 18)
        ref = _one_line(row.get("episode_ref"), 40)
        fact = _one_line(row.get("original_fact_cn"), 24)
        if not any(value and value in clean_incoming for value in (title, ref, fact)):
            continue
        view = _one_line(
            row.get("view_cn") or row.get("reinterpretation_cn") or row.get("current_view_cn"), 32
        )
        parts.append(
            "旧事新解：%s（原事：%s -> 今看：%s）%s"
            % (
                title or ref or "旧事",
                fact or "…",
                view or "…",
                _v08_partial_reinterpretation_note(row),
            )
        )
        matched_memory = True
        break
    if not matched_memory and reinterpretations:
        if doc.get("from_situational_matcher") is True:
            row = reinterpretations[0]
            title = _one_line(row.get("episode_title_cn"), 18)
            fact = _one_line(row.get("original_fact_cn"), 24)
            view = _one_line(
                row.get("view_cn") or row.get("reinterpretation_cn") or row.get("current_view_cn"), 32
            )
            parts.append(
                "旧事新解：%s（原事：%s -> 今看：%s）%s"
                % (
                    title or "旧事",
                    fact or "…",
                    view or "…",
                    _v08_partial_reinterpretation_note(row),
                )
            )
        elif not doc.get("suppress_unmatched_fallback") and _incoming_touches(
            clean_incoming, _V08_MEMORY_CUE_WORDS
        ):
            row = reinterpretations[-1]
            title = _one_line(row.get("episode_title_cn"), 18)
            fact = _one_line(row.get("original_fact_cn"), 24)
            view = _one_line(
                row.get("view_cn") or row.get("reinterpretation_cn") or row.get("current_view_cn"), 32
            )
            parts.append(
                "旧事新解：%s（原事：%s -> 今看：%s）%s"
                % (
                    title or "旧事",
                    fact or "…",
                    view or "…",
                    _v08_partial_reinterpretation_note(row),
                )
            )

    # 4) Divergent notices: both sides' readings of one thing, only when today touches it.
    notices = [row for row in (doc.get("divergent_notices") or []) if isinstance(row, Mapping)]
    matched_notice = False
    for row in notices:
        title = _one_line(row.get("target_title_cn"), 18)
        ref = _one_line(row.get("target_ref"), 40)
        if not ((title and title in clean_incoming) or (ref and ref in clean_incoming)):
            continue
        subject_notice = _one_line(row.get("subject_notice_cn"), 30)
        partner_notice = _one_line(row.get("partner_notice_cn"), 30)
        # Divergent notices are per-actor readings, never agreed objective truth.
        # A unilateral row keeps explicit attribution instead of being flattened
        # into a single "the truth is..." statement.
        parts.append(
            "各自看法：%s（各是一方视角，不是共识；自己：%s；对方：%s）"
            % (
                title or ref or "这件事",
                subject_notice or "还没有自己的明确看法",
                partner_notice or "对方还没有明确看法",
            )
        )
        matched_notice = True
        break
    if not matched_notice and doc.get("from_situational_matcher") is True and notices:
        row = notices[0]
        title = _one_line(row.get("target_title_cn"), 18)
        ref = _one_line(row.get("target_ref"), 40)
        subject_notice = _one_line(row.get("subject_notice_cn"), 30)
        partner_notice = _one_line(row.get("partner_notice_cn"), 30)
        parts.append(
            "各自看法：%s（各是一方视角，不是共识；自己：%s；对方：%s）"
            % (
                title or ref or "这件事",
                subject_notice or "还没有自己的明确看法",
                partner_notice or "对方还没有明确看法",
            )
        )

    # 5) Day directions: a direction is only a leaning for the day -- never an accomplished
    #    fact.  Ambient (not keyword-gated); private directions are withheld entirely under a
    #    restricted view.  Placed first so the bounded line never truncates it away.
    directions = [
        row for row in (doc.get("day_directions") or []) if isinstance(row, Mapping)
    ]
    live_directions = [
        row
        for row in directions
        if str(row.get("status") or "direction_only").strip().lower()
        not in ("faded", "completed")
        and row.get("executed_in_world") is not True
        and (include_private or str(row.get("visibility") or "shared") == "shared")
    ]
    if live_directions:
        note = _one_line(live_directions[-1].get("horizon_note_cn"), 46)
        if note:
            parts.insert(0, "今日方向（尚未发生，非既成经历）：" + note)

    # 6) Autobiographical craft genealogy: an old worked method is only ever recalled
    #    when the partner's present words touch it; a boundary hit becomes a caution,
    #    and ``source_work_ref`` is never rendered into the context.
    craft_tip = _v08_craft_genealogy_tip(
        doc, clean_incoming=clean_incoming, include_private=include_private
    )
    if craft_tip:
        parts.append(craft_tip)

    # 7) Lingering threads: one calm, self-fading thread of the day.  Strictly non-resolved,
    #    private rows only when the caller may see private rows, and never auto-renewed --
    #    once ``now_dt`` reaches ``expires_at`` it simply stops being injected (still stored).
    lingering_rows = [
        row for row in (doc.get("lingering_threads") or []) if isinstance(row, Mapping)
    ]
    live_threads: list[Mapping[str, Any]] = []
    for row in lingering_rows:
        if str(row.get("status") or "open").strip().lower() in (
            "resolved", "closed", "done", "faded", "archived",
        ):
            continue
        # An explicit ``active_now is False`` or an already-expired row is dead
        # history: it stays on disk but must never re-enter lived context.  The
        # comparison uses the passed/committed clock, never a fresh OS clock.
        if row.get("active_now") is False:
            continue
        if not (include_private or str(row.get("visibility") or "shared") == "shared"):
            continue
        expires_dt = _parse_iso(row.get("expires_at"))
        if expires_dt is not None and now_dt >= expires_dt:
            continue
        if _one_line(row.get("summary_cn") or row.get("summary"), 40):
            live_threads.append(row)
    if live_threads:
        summary = _one_line(
            live_threads[-1].get("summary_cn") or live_threads[-1].get("summary"), 40
        )
        parts.append("挂着的一缕余绪：" + summary)

    # 7b) Personal rituals (Ch.16 §三 #18 / §四 #7): one compact, zero-pressure cue.
    #     Only rows the projection already marked ``shared`` are ever read -- under a
    #     restricted view a private practice never leaks even its title or count.
    #     ``faded_quietly`` / omitted practices stay at exactly 0 characters.
    ritual_rows = [
        row
        for row in (doc.get("personal_rituals") or [])
        if isinstance(row, Mapping) and str(row.get("visibility") or "") == "shared"
    ]
    technique_row: Optional[Mapping[str, Any]] = None
    habit_row: Optional[Mapping[str, Any]] = None
    for row in ritual_rows:
        status = str(row.get("status") or "").strip().lower()
        if status == "technique_retained" and technique_row is None:
            technique_row = row
        elif status in ("reused_variant", "milestone_option") and habit_row is None:
            habit_row = row
    if technique_row is not None:
        title = _one_line(technique_row.get("title_cn"), 24)
        if title:
            parts.append("小习惯淡了·做法仍在:「%s」" % title)
    elif habit_row is not None:
        title = _one_line(habit_row.get("title_cn"), 24)
        if title:
            parts.append("手边顺手惯例:「%s」" % title)

    # 8) Urgency exception: the partner names a real errand-in-progress.  This overrides the
    #    usual "wrap up first / reply later" habit for this turn only -- and only when there is
    #    in fact a deferred-reply preference or a live direction/thread to override.  Placed
    #    first so the bounded line never truncates the exception away.
    if _incoming_shows_urgency(clean_incoming) and (
        _has_deferred_reply_preference(v04_ep) or live_directions or live_threads
    ):
        parts.insert(0, _URGENCY_EXCEPTION_CUE)

    if not parts:
        return ""
    return _truncate_section("- 心里回响：" + "；".join(parts), 180)


_V09_AGENCY_WORLD_CUE_WORDS: tuple[str, ...] = (
    "选择",
    "挑",
    "决定",
    "主见",
    "理由",
    "顾虑",
    "想法",
    "劝",
    "说服",
    "立场",
    "预订",
    "预约",
    "到货",
    "到店",
    "取书",
    "旧书铺",
    "书店",
    "书铺",
    "街坊",
    "约定",
    "市集",
    "饼干盒",
    "铁盒",
    "杯子",
    "标签",
    "贴纸",
    "分类",
    "整理",
    "收纳",
    "票根",
    "小盒",
)

_V09_DAILY_LIVING_CUE_WORDS: tuple[str, ...] = (
    "吃饭",
    "早饭",
    "午饭",
    "晚饭",
    "饿",
    "睡觉",
    "困",
    "午休",
    "补觉",
    "起床",
    "上课",
    "课表",
    "作业",
    "自习",
    "学习",
    "下课",
    "上班",
    "下班",
    "加班",
    "值班",
    "夜班",
    "排班",
    "开会",
    "工作",
    "赶稿",
    "兼职",
    "散步",
    "看展",
    "健身",
    "买菜",
    "日程",
    "安排",
    # 更丰富的 24h 日常作息面（图书馆/社团/洗澡/做饭/带伞/天气/穿搭/手账/出门）：
    "图书馆",
    "社团",
    "洗澡",
    "做饭",
    "带伞",
    "天气",
    "穿搭",
    "手账",
    "出门",
    "回家",
)

#: 只与天气/穿搭相关的弱提示词：只有当渲染行本身提到天气线索时才允许提升排位，
#: 免得一句泛泛的「今天天气不错」把一条正在上课的作息行推到最前。
_V09_DAILY_LIVING_WEATHER_CUE_WORDS: frozenset[str] = frozenset({
    "天气",
    "穿搭",
    "带伞",
})

#: 伴侣问到「现在穿什么 / 带了什么」时，把天气建议与真实外衣事实一起提到前面。
_V09_OUTING_WEATHER_CUE_WORDS: tuple[str, ...] = (
    "穿搭",
    "穿着",
    "穿上",
    "外衣",
    "外套",
    "带伞",
    "带上",
    "随身",
    "出门",
    "下雨",
    "天气",
)

#: 伴侣真的在问「你带了什么」时才去读物件空间的真实随身事实；不问就不读。
_V08_CARRIED_THINGS_CUE_WORDS: tuple[str, ...] = (
    "带了什么",
    "带了啥",
    "带些什么",
    "带了哪些",
    "带了什么东西",
    "带上什么",
    "带上了什么",
    "身上带",
    "随身带",
    "随身拿",
    "手上拿",
    "手里拿",
    "手上是",
    "手里是",
    "包里",
    "口袋里",
    "装了什么",
    "装了啥",
)

_V09_VENUE_LABEL_ZH: dict[str, str] = {
    "bookstore": "旧书铺",
    "old_bookshop": "旧书铺",
    "bookshop": "旧书铺",
    "cafe": "茶点烘焙铺",
    "bakery_corner": "茶点烘焙铺",
    "bakery": "茶点烘焙铺",
    "tea_shop": "茶点烘焙铺",
    "home_goods_store": "杂货邮亭",
    "convenience_store": "杂货邮亭",
    "post_office": "杂货邮亭",
    "craft_corner": "手作工坊",
    "porch_market": "露台市集",
}

_V09_COMMITMENT_STATE_ZH: dict[str, str] = {
    "ORDERED": "已预订待到货",
    "ARRIVED_HOLDING": "已到店留存",
    "DELAYED_RESCHEDULED": "到货延期",
    "SCHEDULED": "已约好时间",
    "ACTIVE_WINDOW": "正值约定时间窗",
    "RESCHEDULED_INDOOR": "已改室内碰面",
    "CANCELLED_BY_WEATHER": "因雨取消",
    "CANCELLED_WITH_NOTICE": "已留言改期",
}


def _read_v09_living_agency_and_world_zero_write(
    root_path: Optional[Path],
    *,
    include_private: bool,
    now_iso: Optional[str] = None,
) -> Optional[dict[str, Any]]:
    """Read v0.9 stance/objects/commitments state strictly zero-write (0 dirs, 0 files, 0 locks)."""
    if root_path is None:
        return None
    try:
        base_root = Path(root_path)
        if base_root.is_symlink() or not base_root.is_dir():
            return None
    except OSError:
        return None

    resolved_root = base_root
    try:
        from components.world.scripts import instance_paths as _ip
        resolved_root = _ip.resolve_instance_paths(base_root).day_root
    except Exception:
        try:
            import instance_paths as _ip  # type: ignore[no-redef]
            resolved_root = _ip.resolve_instance_paths(base_root).day_root
        except Exception:
            resolved_root = base_root

    stance_file = resolved_root / "life" / "v09_true_stance_state.json"
    tax_file = resolved_root / "world" / "personal_objects_taxonomy.json"
    cmt_file = resolved_root / "world" / "npc_commitments_state.json"

    def _is_reg(p: Path) -> bool:
        try:
            return p.is_file() and not p.is_symlink()
        except OSError:
            return False

    has_stance = _is_reg(stance_file)
    has_tax = _is_reg(tax_file)
    has_cmt = _is_reg(cmt_file)
    if not (has_stance or has_tax or has_cmt):
        return None

    try:
        from components.life.scripts import v02_representation_lease_forget as _rlf
    except Exception:
        try:
            import v02_representation_lease_forget as _rlf  # type: ignore[no-redef]
        except Exception:
            _rlf = None  # type: ignore[assignment]
    if _rlf is not None:
        try:
            barrier = _rlf.load_unified_forget_barrier_readonly(resolved_root)
            if isinstance(barrier, Mapping) and barrier.get("fail_closed"):
                return None
        except Exception:
            return None

    actor_side = "subject" if include_private else "partner"
    combined: dict[str, Any] = {
        "perspective": actor_side,
        "blind_choices": [],
        "growth_stances": [],
        "repurposed_objects": [],
        "custom_categories": [],
        "categorized_items": [],
        "commitments": [],
        "active_commitments": [],
        "venue_notices": [],
        "observed_venue_notices": [],
    }

    if has_stance:
        try:
            try:
                from components.life.scripts import v09_true_stance_engine as _tse
            except ImportError:
                import v09_true_stance_engine as _tse  # type: ignore[no-redef]
            st_doc = _tse.read_true_stance_zero_write(
                resolved_root, actor_side=actor_side, now_iso=now_iso
            )
            if isinstance(st_doc, Mapping) and not st_doc.get("forget_barrier_fail_closed"):
                combined["blind_choices"] = list(st_doc.get("blind_choices") or [])
                combined["growth_stances"] = list(st_doc.get("growth_stances") or [])
        except Exception:
            pass

    if has_tax:
        try:
            try:
                from components.world.scripts import personal_objects_taxonomy as _pot
            except ImportError:
                import personal_objects_taxonomy as _pot  # type: ignore[no-redef]
            tx_doc = _pot.read_personal_objects_taxonomy_zero_write(
                resolved_root, actor_side=actor_side, now_iso=now_iso
            )
            if isinstance(tx_doc, Mapping) and not tx_doc.get("forget_barrier_fail_closed"):
                combined["repurposed_objects"] = list(tx_doc.get("repurposed_objects") or [])
                combined["custom_categories"] = list(tx_doc.get("custom_categories") or [])
                combined["categorized_items"] = list(tx_doc.get("categorized_items") or [])
        except Exception:
            pass

    if has_cmt:
        try:
            try:
                from components.world.scripts import world_commitments_engine as _wce
            except ImportError:
                import world_commitments_engine as _wce  # type: ignore[no-redef]
            cm_doc = _wce.read_world_commitments_zero_write(
                resolved_root, actor_side=actor_side, now_iso=now_iso
            )
            if isinstance(cm_doc, Mapping) and not cm_doc.get("forget_barrier_fail_closed"):
                combined["commitments"] = list(cm_doc.get("commitments") or [])
                combined["active_commitments"] = list(cm_doc.get("active_commitments") or [])
                combined["venue_notices"] = list(cm_doc.get("venue_notices") or [])
                combined["observed_venue_notices"] = list(cm_doc.get("observed_venue_notices") or [])
        except Exception:
            pass

    if not any(
        combined[k]
        for k in (
            "blind_choices",
            "growth_stances",
            "repurposed_objects",
            "custom_categories",
            "active_commitments",
            "observed_venue_notices",
        )
    ):
        return None
    return combined


def _read_v09_daily_living_zero_write(
    root_path: Optional[Path],
    *,
    now_iso: Optional[str] = None,
) -> Optional[dict[str, Any]]:
    """Read the v0.9 daily-living projection strictly zero-write (``None`` when absent)."""

    if root_path is None:
        return None
    try:
        base_root = Path(root_path)
        if base_root.is_symlink() or not base_root.is_dir():
            return None
    except OSError:
        return None

    resolved_root = base_root
    try:
        from components.world.scripts import instance_paths as _ip
        resolved_root = _ip.resolve_instance_paths(base_root).day_root
    except Exception:
        try:
            import instance_paths as _ip  # type: ignore[no-redef]
            resolved_root = _ip.resolve_instance_paths(base_root).day_root
        except Exception:
            resolved_root = base_root

    state_file = resolved_root / "life" / "v09_daily_living_state.json"
    try:
        if not (state_file.is_file() and not state_file.is_symlink()):
            return None
    except OSError:
        return None

    try:
        from components.life.scripts import v09_daily_living_routine as _routine
    except Exception:
        try:
            import v09_daily_living_routine as _routine  # type: ignore[no-redef]
        except Exception:
            return None

    try:
        projection = _routine.read_daily_living_projection(resolved_root, now_iso=now_iso)
    except Exception:
        return None
    return dict(projection) if isinstance(projection, Mapping) else None


def _format_v09_daily_living_line(doc: Optional[Mapping[str, Any]]) -> str:
    """Format one bounded ``<= 250`` char present-tense daily-living line (calm -> ``""``)."""

    if not isinstance(doc, Mapping) or not doc.get("state_exists"):
        return ""
    activity = doc.get("current_activity")
    if not isinstance(activity, Mapping):
        return ""

    kind = str(activity.get("kind") or "")
    prim = str(activity.get("primitive") or "")
    location_cn = _one_line_clean(activity.get("location_cn"), 16) or "屋里"
    title_cn = _one_line_clean(activity.get("title_cn") or activity.get("label_cn"), 20)
    label_cn = _one_line_clean(activity.get("label_cn") or title_cn, 16) or "自在生活"
    course_title = _one_line_clean(activity.get("course_title"), 40)
    started_hm = _one_line_clean(activity.get("started_hm"), 8)
    ends_hm = _one_line_clean(activity.get("ends_hm"), 8)
    dish_cn = _one_line_clean(activity.get("dish_cn"), 20)

    if kind == "in_class":
        core = f"正在{location_cn}上《{course_title}》" if course_title else f"正在{location_cn}上课"
    elif kind == "eating" or prim == "eating":
        core = f"正在{location_cn}吃饭" if label_cn == "吃饭" else f"正在{location_cn}吃{label_cn}"
    elif kind == "sleeping" or prim == "sleeping":
        core = f"正在{location_cn}{label_cn if '补觉' in label_cn else '睡觉'}"
    elif kind == "afternoon_nap" or prim == "napping":
        core = f"正在{location_cn}小憩" if "小憩" in label_cn else f"正在{location_cn}午休"
    elif kind == "studying":
        core = f"正在{location_cn}自习"
    elif kind == "cooking_prep" or prim == "meal_prep":
        core = f"正在{location_cn}{label_cn or '准备晚饭'}"
    elif kind == "evening_shower":
        core = f"正在{location_cn}洗热水澡"
    elif kind == "library_study":
        core = f"在{location_cn}自习"
    elif kind == "club_activity":
        core = f"在{location_cn}参加社团活动"
    elif kind == "errand_outing":
        core = f"在{location_cn}跑腿采购"
    elif kind in ("morning_wash", "evening_wash") or prim == "washing":
        core = f"正在{location_cn}{label_cn}"
    elif title_cn:
        core = f"在{location_cn}：{title_cn}" if location_cn and location_cn not in title_cn else title_cn
    else:
        core = f"在{location_cn}{label_cn}"

    if (kind in ("eating", "cooking_prep") or prim in ("eating", "meal_prep")) and dish_cn:
        core = f"{core}（{dish_cn}）"

    time_suffix = f"（{started_hm}-{ends_hm}）" if started_hm and ends_hm else ""

    vitals = doc.get("vitals")
    vitality = ""
    if isinstance(vitals, Mapping):
        fullness_cn = _one_line_clean(vitals.get("fullness_cn"), 12)
        sleepiness_cn = _one_line_clean(vitals.get("sleepiness_cn"), 12)
        if fullness_cn and sleepiness_cn:
            if sleepiness_cn == "清醒":
                vitality = f"；{fullness_cn}、精力{sleepiness_cn}"
            else:
                vitality = f"；{fullness_cn}、{sleepiness_cn}"
        elif fullness_cn:
            vitality = f"；{fullness_cn}"

    hint = _v09_daily_living_tiny_hint(doc)
    line = f"- 此刻作息：{core}{time_suffix}{vitality}{hint}"

    nxt = doc.get("next_activity")
    if isinstance(nxt, Mapping):
        mins = int(nxt.get("minutes_until") or 0)
        nxt_kind = str(nxt.get("kind") or "")
        nxt_prim = str(nxt.get("primitive") or "")
        nxt_label = _one_line_clean(
            nxt.get("course_title") or nxt.get("title_cn") or nxt.get("label_cn"), 16
        )
        nxt_start = _one_line_clean(nxt.get("start_hm"), 8)
        if (
            0 < mins <= 30
            and (
                bool(nxt.get("away_from_home"))
                or nxt_prim in ("engaged_away", "casual_away", "meal_prep", "eating", "washing", "sleeping")
                or nxt_kind in (
                    "in_class", "cooking_prep", "eating", "evening_shower",
                    "sleeping", "library_study", "club_activity", "errand_outing",
                )
            )
            and nxt_label
            and nxt_start
        ):
            extra = f"；快到{nxt_label}（{nxt_start}）"
            if len(line) + len(extra) <= 250:
                line = f"{line}{extra}"

    # Bounded lived-memory traces from settled slots (today first, otherwise yesterday).
    # Older projection dicts simply omit these keys and stay valid.
    today_snippets: list[str] = []
    prior_snippets: list[str] = []

    def _collect_into(target: list[str], raw: Any, *, skip: Sequence[str] = ()) -> None:
        if not isinstance(raw, (list, tuple)):
            return
        for item in raw:
            if not isinstance(item, str):
                continue
            cleaned = _one_line_clean(item, 36)
            if not cleaned or cleaned in target or _desire_matches_surfaced(cleaned, skip):
                continue
            target.append(cleaned)
            if len(target) >= 2:
                return

    today_summary = doc.get("today_settled_summary")
    if isinstance(today_summary, Mapping):
        _collect_into(today_snippets, today_summary.get("traces"))
    _collect_into(prior_snippets, doc.get("yesterday_traces"), skip=today_snippets)

    arcs_doc = doc.get("life_arcs")
    if isinstance(arcs_doc, Mapping):
        active_arcs = [a for a in (arcs_doc.get("active") or []) if isinstance(a, Mapping)]
        chosen_arc = next((a for a in active_arcs if str(a.get("role") or "") == "main"), None) or (
            active_arcs[0] if active_arcs else None
        )
        if isinstance(chosen_arc, Mapping):
            arc_title = _one_line_clean(chosen_arc.get("title_cn"), 14)
            if arc_title:
                done_n = int(chosen_arc.get("done_steps") or 0)
                tot_n = max(1, int(chosen_arc.get("total_steps") or 3))
                arc_extra = f"；主线：{arc_title}({done_n}/{tot_n})"
                if len(line) + len(arc_extra) <= 250:
                    line = f"{line}{arc_extra}"
        else:
            comp_arcs = [c for c in (arcs_doc.get("completed") or []) if isinstance(c, Mapping)]
            if comp_arcs:
                latest_done = comp_arcs[-1]
                c_title = _one_line_clean(latest_done.get("title_cn"), 14)
                if c_title:
                    arc_extra = f"；刚收官：{c_title}"
                    if len(line) + len(arc_extra) <= 250:
                        line = f"{line}{arc_extra}"

    if today_snippets:
        for count in (2, 1):
            if len(today_snippets) < count:
                continue
            trace_extra = "；今日刚做过：" + "、".join(today_snippets[:count])
            if len(line) + len(trace_extra) <= 250:
                line = f"{line}{trace_extra}"
                break
    if prior_snippets:
        max_prior = 1 if today_snippets else 2
        for count in range(min(max_prior, len(prior_snippets)), 0, -1):
            prior_extra = "；昨日留痕：" + "、".join(prior_snippets[:count])
            if len(line) + len(prior_extra) <= 250:
                line = f"{line}{prior_extra}"
                break

    sendoff_doc = doc.get("partner_reality_sendoff")
    if isinstance(sendoff_doc, Mapping) and bool(sendoff_doc.get("active")) and not sendoff_doc.get("barrier_fail_closed"):
        sendoff_extra = "；伴侣正忙现实事·安心目送"
        if len(line) + len(sendoff_extra) <= 250:
            line = f"{line}{sendoff_extra}"

    return line[:250]


def _format_partner_reality_sendoff_line(
    sendoff_doc: Optional[Mapping[str, Any]],
) -> Optional[str]:
    """Ch.96 zero-guilt reality send-off calm note (``None`` when inactive/absent/fail-closed)."""
    if not isinstance(sendoff_doc, Mapping) or not bool(sendoff_doc.get("active")):
        return None
    if bool(sendoff_doc.get("barrier_fail_closed")):
        return None
    cat_zh = {
        "exam": "考试",
        "overtime": "加班",
        "trip": "出差",
        "busy": "事务",
    }.get(str(sendoff_doc.get("category") or "").strip().lower(), "事务")
    label = _one_line_clean(sendoff_doc.get("cue_label_cn"), 16) or "安心去忙你的事"
    return f"- 现实目送：伴侣近来忙于现实{cat_zh}，{label}，屋里照常安稳，零催促零倒数。"


def _v09_daily_living_tiny_hint(doc: Mapping[str, Any]) -> str:
    """One tiny bounded hint about a real partner treat, note or umbrella reminder."""

    weather = doc.get("weather_outfit")
    umbrella = isinstance(weather, Mapping) and bool(weather.get("umbrella_needed"))

    notes = doc.get("partner_notes")
    hint = ""
    umbrella_in_hint = False
    if isinstance(notes, list):
        for note in reversed(notes):
            if not isinstance(note, Mapping):
                continue
            note_kind = str(note.get("kind") or "")
            if note_kind == "treat":
                item_cn = _one_line_clean(note.get("text_cn"), 12)
                if item_cn:
                    hint = f"；桌边放着{item_cn}"
                    if umbrella:
                        # A treat must never swallow the umbrella reminder.
                        hint = f"{hint} · 提醒带伞"
                        umbrella_in_hint = True
                break
            if note_kind == "outing_note":
                remind_umbrella = umbrella or bool(note.get("remind_umbrella"))
                if remind_umbrella:
                    hint = "；留了张出门便签（提醒带伞）"
                    umbrella_in_hint = True
                else:
                    hint = "；留了张出门便签"
                break
    if umbrella and not umbrella_in_hint:
        hint = f"{hint}；出门提醒带伞"
    return hint


_GARMENT_DRYNESS_CN = {"wet": "淋湿", "damp": "微潮", "dry": "干爽"}


def _actual_outerwear_fact(
    *,
    gw_http: Optional[Mapping[str, Any]],
    somatic_disk: Optional[Mapping[str, Any]],
) -> Optional[dict[str, str]]:
    """The one somatic owner's actual outerwear, or ``None`` when never declared.

    ``wear`` and ``hang`` are mutually exclusive in that owner; this helper never
    promotes a hung garment to "worn" and never invents a full outfit.
    """

    candidates: list[Mapping[str, Any]] = []
    if isinstance(gw_http, Mapping):
        garment = gw_http.get("garment")
        if isinstance(garment, Mapping) and garment.get("status") == "available":
            candidates.append(garment)
    if isinstance(somatic_disk, Mapping):
        garment = somatic_disk.get("garment")
        if isinstance(garment, Mapping):
            candidates.append(garment)
    for garment in candidates:
        state = str(garment.get("state") or "")
        if state not in ("wear", "hang"):
            continue
        label = _one_line_clean(garment.get("label") or garment.get("garment_id"), 20)
        if not label:
            continue
        return {
            "state": state,
            "label": label,
            "dryness": str(garment.get("dryness") or "unknown"),
        }
    return None


def _wardrobe_preference_fact(wardrobe_doc: Optional[Mapping[str, Any]]) -> str:
    """Explicit wardrobe selection (a preference only, never a worn claim)."""

    if not isinstance(wardrobe_doc, Mapping):
        return ""
    selection = (
        wardrobe_doc.get("selection")
        if isinstance(wardrobe_doc.get("selection"), Mapping)
        else wardrobe_doc
    )
    if not isinstance(selection, Mapping):
        return ""
    bits: list[str] = []
    for slot, label_cn in (
        ("homewear", "家居"),
        ("outdoor", "外出"),
        ("hairband", "发带"),
        ("hairclip", "发夹"),
    ):
        row = selection.get(slot)
        style = ""
        if isinstance(row, Mapping):
            style = _one_line_clean(row.get("style"), 16)
        elif isinstance(selection.get(f"{slot}_style"), str):
            style = _one_line_clean(selection.get(f"{slot}_style"), 16)
        if style:
            bits.append(f"{label_cn}{style}")
    return "、".join(bits[:3])


def _format_v09_outing_weather_line(
    doc: Optional[Mapping[str, Any]],
    *,
    gw_http: Optional[Mapping[str, Any]] = None,
    somatic_disk: Optional[Mapping[str, Any]] = None,
    wardrobe_doc: Optional[Mapping[str, Any]] = None,
) -> str:
    """Weather advice next to the real outerwear fact, never conflated (calm -> ``""``).

    The v0.9 projection only says what the weather *suggests* to wear or carry.
    What is actually on the body or hung at home belongs to the one somatic
    outerwear owner.  An umbrella reminder is advice, not proof of a held umbrella.
    """

    if not isinstance(doc, Mapping) or not doc.get("state_exists"):
        return ""
    weather = doc.get("weather_outfit")
    if not isinstance(weather, Mapping):
        return ""

    weather_cn = _one_line_clean(weather.get("weather_cn"), 18)
    band_cn = _one_line_clean(weather.get("temperature_band_cn"), 18)
    outfit_cn = _one_line_clean(weather.get("outfit_cn"), 24)
    carry: list[str] = []
    raw_carry = weather.get("carry_items_cn")
    if isinstance(raw_carry, (list, tuple)):
        for item in raw_carry[:6]:
            cleaned = _one_line_clean(item, 14)
            if cleaned and cleaned not in carry:
                carry.append(cleaned)
    umbrella = bool(weather.get("umbrella_needed"))
    source = str(weather.get("source") or "")
    head = weather_cn or ("季节参考" if source == "default_seasonal" else "")
    if not (head or outfit_cn or carry or umbrella):
        return ""

    bits: list[str] = []

    garment = _actual_outerwear_fact(gw_http=gw_http, somatic_disk=somatic_disk)
    if garment is not None:
        action = "穿着" if garment["state"] == "wear" else "挂起晾着"
        dryness = _GARMENT_DRYNESS_CN.get(garment["dryness"], "")
        seg = f"实际外衣：{action}{dryness}「{garment['label']}」（外衣层，非全身）"
        if garment["state"] == "hang":
            seg += "，不在身上"
        bits.append(seg)
    else:
        seg = "实际外衣：暂无穿戴记录，不作全身穿着推断"
        preference = _wardrobe_preference_fact(wardrobe_doc)
        if preference:
            seg += f"；搭配偏好：{preference}（只是偏好，不是已穿）"
        bits.append(seg)

    advice = "天气宜穿"
    if head:
        advice += f"（{head}" + (f"·{band_cn}" if band_cn else "") + "）"
    if outfit_cn:
        advice += outfit_cn
    if carry:
        advice += "；可带" + "、".join(carry[:4])
    advice += "（天气建议，不代表已穿或已带"
    if umbrella:
        advice += "；提醒带伞不等于手上有伞"
    advice += "）"
    bits.append(advice)

    return ("- 出门穿着参考：" + "；".join(bits))[:420]


def _format_v08_carried_things_line(
    space: Optional[Mapping[str, Any]],
    *,
    incoming_text: str,
) -> str:
    """The real things on her body / in her carrier, only when the partner asks.

    Reads one already partner-safe ``read_matter_space_view`` projection: private
    objects and private zones are absent by construction, so nothing here can
    leak an unshared label, another holder's hand, or the object owner's full
    internal row.  A thing in hand is named directly; a carried container is
    named, but a shut one never has its contents enumerated.  When no readable
    carried row exists this stays silent -- it never claims "empty-handed" from
    an unread or partly hidden view.
    """

    if not isinstance(space, Mapping):
        return ""
    if not _incoming_touches(incoming_text, _V08_CARRIED_THINGS_CUE_WORDS):
        return ""

    rows: dict[str, Mapping[str, Any]] = {}
    for raw in space.get("objects") or ():
        if isinstance(raw, Mapping):
            oid = str(raw.get("object_id") or "")
            if oid:
                rows[oid] = raw
    if not rows:
        return ""

    def _parent_is_object(row: Mapping[str, Any]) -> bool:
        return str(row.get("parent_id") or "") in rows

    def _shut_above(row: Mapping[str, Any]) -> bool:
        for cid in row.get("carrier_chain") or ():
            carrier = rows.get(str(cid))
            # A chain id filtered out of the view (private/blocked) is never
            # assumed open: stay silent rather than peek past a missing carrier.
            if carrier is None:
                return True
            if str(carrier.get("open_state") or "open") != "open":
                return True
        return False

    hand: list[str] = []
    carried_loose: list[str] = []
    carriers: list[tuple[str, bool, str, list[str]]] = []

    for row in rows.values():
        if row.get("active") is False:
            continue
        holder = str(row.get("held_by") or "")
        if holder and holder != "subject":
            continue  # someone else's hand is never hers to report
        held = holder == "subject"
        on_journey = bool(row.get("carried_on_journey"))
        if not (held or on_journey):
            continue
        if _shut_above(row):
            continue  # never peek through a shut carrier
        label = _one_line_clean(row.get("label_cn"), 18)
        if not label:
            continue
        if int(row.get("capacity_slots") or 0) > 0:
            if _parent_is_object(row) and not held:
                continue  # a nested carrier shows inside its outer carrier
            open_state = str(row.get("open_state") or "open")
            child_labels: list[str] = []
            if open_state == "open":
                for cid in row.get("children_ids") or ():
                    child = rows.get(str(cid))
                    if not isinstance(child, Mapping):
                        continue
                    if str(child.get("held_by") or ""):
                        continue  # in a hand, not inside the carrier
                    if _shut_above(child):
                        continue
                    child_label = _one_line_clean(child.get("label_cn"), 16)
                    if child_label and child_label not in child_labels:
                        child_labels.append(child_label)
            carriers.append((label, held, open_state, child_labels))
        elif held:
            hand.append(label)
        elif not _parent_is_object(row):
            carried_loose.append(label)

    parts: list[str] = []
    for label, in_hand, open_state, child_labels in carriers[:2]:
        action = "手上拿着" if in_hand else "随身带着"
        if open_state != "open":
            detail = "关着，里面没展开"
        else:
            # No "empty" claim: unshared contents simply stay unmentioned.
            detail = ("里面：" + "、".join(child_labels[:3])) if child_labels else ""
        parts.append(f"{action}「{label}」（{detail}）" if detail else f"{action}「{label}」")
    for label in hand[:2]:
        parts.append(f"手上拿着「{label}」")
    for label in carried_loose[:2]:
        parts.append(f"随身带着「{label}」")
    if not parts:
        return ""
    return _truncate_section("- 随身实况：" + "；".join(parts), 240)


def _format_v09_living_agency_micro(
    doc: Optional[Mapping[str, Any]],
    *,
    pronoun: str = "TA",
    include_private: bool = False,
) -> str:
    """Format a bounded ``<= 160`` char v0.9 stance/choice/commitment/object cue (calm -> ``""``)."""
    if not isinstance(doc, Mapping) or not doc:
        return ""
    if doc.get("forget_barrier_fail_closed"):
        return ""

    pron = _one_line(pronoun, 16) or "TA"
    segments: list[str] = []

    # 1. Blind choice / retained reservations
    raw_choices = [
        row for row in (doc.get("blind_choices") or ()) if isinstance(row, Mapping)
    ]
    choice_seg = ""
    for bc in raw_choices:
        status = str(bc.get("status") or "").upper()
        topic = _one_line_clean(bc.get("topic_cn"), 16)
        if not topic:
            continue
        retained = [
            _one_line_clean(r.get("text_cn"), 14)
            for r in (bc.get("retained_reservations") or ())
            if isinstance(r, Mapping) and _one_line_clean(r.get("text_cn"), 14)
        ]
        if status == "RESOLVED" and retained:
            res_joined = "、".join(retained[:2])
            if str(bc.get("resolution_mode") or "") == "ACCEPT_CHOICE_KEEP_REASONS":
                choice_seg = f"共同选择：〈{topic}〉已照伴侣选定执行，但{pron}仍保留原顾虑（{res_joined}）"
            else:
                choice_seg = f"共同选择：〈{topic}〉{pron}仍保留顾虑（{res_joined}）"
            break
    if not choice_seg:
        for bc in raw_choices:
            status = str(bc.get("status") or "").upper()
            topic = _one_line_clean(bc.get("topic_cn"), 16)
            if not topic or status == "RESOLVED":
                continue
            if status in ("OPEN_AWAITING_BOTH", "OPEN_PARTNER_COMMITTED"):
                choice_seg = f"共同选择：〈{topic}〉正等{pron}先独自选定再揭晓"
            elif status == "OPEN_SUBJECT_COMMITTED":
                choice_seg = f"共同选择：〈{topic}〉{pron}已封存选择待揭晓"
            elif status in ("REVEALED", "DISCUSSED"):
                choice_seg = f"共同选择：〈{topic}〉已揭晓理由待商议"
            if choice_seg:
                break
    if choice_seg:
        segments.append(choice_seg)

    # 2. Growth-from-Blank stances (respecting visibility)
    raw_stances = [
        row
        for row in (doc.get("growth_stances") or ())
        if isinstance(row, Mapping)
        and (include_private or bool(row.get("shared_with_partner")))
    ]
    formed_cue = ""
    unformed_cue = ""
    for st in raw_stances:
        topic = _one_line_clean(st.get("topic_cn"), 14)
        if not topic:
            continue
        st_status = str(st.get("status") or "").upper()
        tier = str(st.get("provenance_tier") or "").lower()
        summary = _one_line_clean(st.get("stance_summary_cn"), 18)
        if st_status in ("FORMED", "REVISED") and not formed_cue and summary:
            prov_label = (
                "亲身试过"
                if tier == "firsthand_lived"
                else ("读过后" if tier == "read_knowledge" else "")
            )
            formed_cue = f"〈{topic}〉{pron}{prov_label}{summary}"
        elif st_status == "UNFORMED" and not unformed_cue:
            unformed_cue = f"〈{topic}〉这件事{pron}还没想过"
        elif st_status == "TENTATIVE" and not formed_cue and summary:
            formed_cue = f"〈{topic}〉{pron}暂觉得{summary}"
    stance_bits = [b for b in (formed_cue, unformed_cue) if b]
    if stance_bits:
        segments.append("主见留痕：" + "；".join(stance_bits[:2]))

    # 3. Active commitments / repurposed objects / custom categories
    world_bits: list[str] = []
    raw_cmts = [
        row
        for row in (doc.get("active_commitments") or ())
        if isinstance(row, Mapping) and not row.get("is_terminal")
    ]
    arrived_cmt = next(
        (
            c
            for c in raw_cmts
            if str(c.get("kind") or "") == "BOOK_OR_ITEM_RESERVATION"
            and str(c.get("state") or "") == "ARRIVED_HOLDING"
        ),
        None,
    )
    if arrived_cmt is not None:
        venue_raw = str(arrived_cmt.get("venue_id") or "")
        venue_zh = _V09_VENUE_LABEL_ZH.get(venue_raw, _one_line_clean(venue_raw, 12) or "街坊铺子")
        c_title = _one_line_clean(arrived_cmt.get("title_cn"), 14)
        world_bits.append(f"{venue_zh}预订「{c_title}」已到店留存")
    elif raw_cmts:
        c0 = raw_cmts[0]
        c_title = _one_line_clean(c0.get("title_cn"), 14)
        c_state = _V09_COMMITMENT_STATE_ZH.get(str(c0.get("state") or ""), "")
        if c_title:
            world_bits.append(f"「{c_title}」{c_state}" if c_state else f"「{c_title}」")
    else:
        obs_notices = [
            _one_line_clean(n.get("text_cn") or n.get("notice_cn"), 22)
            for n in (doc.get("observed_venue_notices") or ())
            if isinstance(n, Mapping)
            and _one_line_clean(n.get("text_cn") or n.get("notice_cn"), 20)
        ]
        if obs_notices:
            world_bits.append(obs_notices[-1])

    raw_objs = [
        row
        for row in (doc.get("repurposed_objects") or ())
        if isinstance(row, Mapping)
        and (include_private or str(row.get("visibility") or "shared") == "shared")
    ]
    for obj in raw_objs:
        custom_lbl = _one_line_clean(obj.get("custom_label_cn"), 12)
        base_name = _one_line_clean(obj.get("base_name_cn") or obj.get("object_kind"), 10)
        stored = obj.get("stored_items") if isinstance(obj.get("stored_items"), list) else []
        if custom_lbl and stored:
            world_bits.append(f"{base_name}贴了「{custom_lbl}」收着{len(stored)}件小物")
            break
        if custom_lbl:
            world_bits.append(f"{base_name}贴了「{custom_lbl}」")
            break
        if stored:
            world_bits.append(f"{base_name}收着{len(stored)}件小物")
            break

    if len(world_bits) < 2:
        raw_cats = [
            row
            for row in (doc.get("custom_categories") or ())
            if isinstance(row, Mapping)
            and not row.get("archived")
            and (include_private or str(row.get("visibility") or "shared") == "shared")
        ]
        if raw_cats:
            cat0 = raw_cats[0]
            cat_title = _one_line_clean(cat0.get("title_cn"), 12)
            if cat_title:
                world_bits.append(f"自建分类「{cat_title}」")

    if world_bits:
        segments.append("街坊约定：" + "；".join(world_bits[:2]))

    if not segments:
        return ""
    return _truncate_section("- " + "；".join(segments), 160)


#: Historical order of the middle sections, before any situational priority is applied.
_MIDDLE_SECTION_ORDER = (
    "autonomy_line",
    "channel_boundary_line",
    "workbench_line",
    "interactive_line",
    "epistemic_micro_line",
    "desires_line",
    "v03_line",
    "relationship_evidence_line",
    "shared_keepsakes_line",
    "v04_line",
    "ordinary_copresence_line",
    "v04_project_line",
    "situational_capability_line",
    "v02_deep_line",
    "v02_skill_drift_ecology_line",
    "v02_world_lineage_line",
    "v08_traces_line",
    "v08_echoes_line",
    "v03_enc_line",
    "v08_body_line",
    "v09_agency_world_line",
    "v09_daily_living_line",
    "v09_outing_weather_line",
    "v08_carried_things_line",
    "v05_town_spark_line",
    "desk_line",
    "sensory_line",
    "anchor_line",
    "outline_pearls_line",
)

#: Ch.47 §七: low-salience flavor/mood hints.  They sort strictly *after* every
#: commitment/boundary/interactive line so they are the first to evict at the
#: ``MAX_LIVED_CONTEXT_CHARS`` ceiling.
_FLAVOR_SECTION_NAMES = frozenset({
    "desk_line",
    "sensory_line",
    "anchor_line",
    "outline_pearls_line",
})

#: Substantive continuity lines.  They keep a small baseline priority on ordinary
#: conversational turns (and a per-section cap of 320 under budget pressure) so a
#: wealthy present-tense state can never starve them out completely.
_MEANINGFUL_MIDDLE_SECTIONS = frozenset({"v02_deep_line", "v02_skill_drift_ecology_line"})

#: Cues that make the deep V-02 surfaces (agency depth, cross-modal, runtime, honest UX)
#: directly relevant to the partner's current words.
_V02_DEEP_CUE_WORDS = (
    "为什么", "怎么想", "怎么看", "想法", "选择", "决定", "顾虑", "在意",
    "心情", "感受", "感觉", "最近", "这阵子", "以前", "后来", "变化",
    "习惯", "成长", "自己", "内心", "打算", "回想", "reflect", "why",
    "decision", "feel", "pattern", "changed",
)

#: Cues that make the skill / drift / ecology continuity line relevant.
_V02_SKILL_ECOLOGY_CUE_WORDS = (
    "练习", "练", "手作", "手工", "手艺", "学", "熟练", "进步", "退步",
    "节奏", "状态", "延续", "生态", "兴趣", "读到", "阅读", "书", "作品",
    "习惯", "最近在", "practice", "skill", "craft", "habit", "progress",
    "reading", "rhythm",
)
_RELATIONSHIP_EVIDENCE_CUE_WORDS = (
    "建议", "修改", "草稿", "意见", "材料", "笔记", "创作", "反馈", "评价",
    "看法", "信任", "依据", "怎么看", "信得过", "靠谱", "共读", "手作",
    "照顾", "生病", "托付", "跑腿", "陪伴", "feedback", "draft", "material",
    "trust", "opinion",
)
_SHARED_KEEPSAKES_CUE_WORDS = (
    "纪念", "礼物", "信物", "送", "马克杯", "摆件", "物件", "小物",
    "意义", "一起留", "留着", "撤回", "解除", "keepsake", "gift", "meaning",
)


def _situation_boost(name: str, text: str, clean_incoming: str) -> int:
    """Deterministic 0..3 priority boost for one middle section under today's words."""

    if not clean_incoming:
        return 0
    if name in _MEANINGFUL_MIDDLE_SECTIONS:
        if name == "v02_deep_line":
            if _incoming_touches(clean_incoming, _V02_DEEP_CUE_WORDS):
                return 2
        elif _incoming_touches(clean_incoming, _V02_SKILL_ECOLOGY_CUE_WORDS):
            return 2
        # Non-empty substantive state keeps a baseline priority on ordinary turns so it
        # ranks ahead of unboosted ambient lines instead of being evicted first.
        return 1
    if name == "v08_echoes_line":
        if _URGENCY_EXCEPTION_CUE in text:
            return 3
        if "默契说法" in text or "留给未来的问题被触发" in text:
            return 3
        if text and _incoming_touches(clean_incoming, _V08_MEMORY_CUE_WORDS):
            return 2
        return 0
    if name == "v08_traces_line":
        return 2 if _incoming_touches(clean_incoming, _V08_TRACE_CUE_WORDS) else 0
    if name == "v09_agency_world_line":
        return 2 if _incoming_touches(clean_incoming, _V09_AGENCY_WORLD_CUE_WORDS) else 0
    if name == "v09_daily_living_line":
        matched = [
            word for word in _V09_DAILY_LIVING_CUE_WORDS if word and word in clean_incoming
        ]
        if not matched:
            return 0
        # A bare weather/outfit remark only ranks this row when the row itself carries a
        # weather hint (umbrella reminder); an unrelated in-class line keeps priority 0.
        if set(matched) <= _V09_DAILY_LIVING_WEATHER_CUE_WORDS and not (
            "带伞" in text or "天气" in text
        ):
            return 0
        return 2
    if name == "v09_outing_weather_line":
        return 2 if _incoming_touches(clean_incoming, _V09_OUTING_WEATHER_CUE_WORDS) else 0
    if name == "v08_carried_things_line":
        return 3 if _incoming_touches(clean_incoming, _V08_CARRIED_THINGS_CUE_WORDS) else 0
    if name == "v03_enc_line":
        return 2 if _incoming_touches(clean_incoming, _V08_ENC_CUE_WORDS) else 0
    if name == "sensory_line":
        if "合法乱摊子日" in text and _incoming_touches(
            clean_incoming,
            ("歇", "乱", "收拾", "躺", "窝", "床", "矮几", "累", "感冒", "发烧"),
        ):
            return 2
        return 2 if _incoming_touches(clean_incoming, _V08_BODY_CUE_WORDS) else 0
    if name == "v03_line":
        if _incoming_touches(
            clean_incoming,
            _V08_BODY_CUE_WORDS
            + _V03_ECON_KITCHEN_CUE_WORDS
            + _V03_DESK_CO_PRESENCE_CUE_WORDS,
        ):
            return 2
        return 0
    if name == "relationship_evidence_line":
        if _incoming_touches(clean_incoming, _RELATIONSHIP_EVIDENCE_CUE_WORDS):
            return 3
        return 1
    if name == "shared_keepsakes_line":
        if _incoming_touches(clean_incoming, _SHARED_KEEPSAKES_CUE_WORDS):
            return 3
        return 1
    if name in ("autonomy_line", "interactive_line"):
        return 2 if _incoming_touches(clean_incoming, _V03_CH39_44_CUE_WORDS) else 0
    if name == "v04_line" and "局部偏好(仅限" in text:
        return 2
    if name == "desk_line":
        if "正插着笔" in text and _incoming_touches(
            clean_incoming,
            ("笔", "文具", "书签", "水", "茶", "杯", "饮", "渴", "桌", "找", "哪"),
        ):
            return 2
        if (
            _BOOKLET_OPEN_FENCE in text
            or "笔筒底折纸条" in text
            or "屋里俗称" in text
        ):
            if _incoming_touches(
                clean_incoming,
                ("书", "页", "小册", "共读", "读", "纸条", "笔筒", "折", "俗称", "叫"),
            ):
                return 2
            if "屋里俗称:" in text:
                for seg in text.split("屋里俗称:", 1)[1].split("；", 1)[0].split("、"):
                    if "「" in seg and "」" in seg:
                        nick_tok = seg.split("「", 1)[1].split("」", 1)[0].strip()
                        if nick_tok and nick_tok in clean_incoming:
                            return 2
        return 0
    if name == "anchor_line":
        return 2 if _incoming_touches(clean_incoming, _V08_ANCHOR_CUE_WORDS) else 0
    if name == "v05_town_spark_line":
        return (
            2
            if _incoming_touches(
                clean_incoming, _V05_SEASON_SOLAR_CUE_WORDS + _V05_TOWN_CUE_WORDS
            )
            else 0
        )
    return 0


def _rank_middle_sections_by_situation(
    sections: list[tuple[str, str]],
    *,
    clean_incoming: str,
) -> list[tuple[str, str]]:
    """Order non-core middle sections by situational relevance, stable on ties.

    ``autonomy_line`` is pinned first so an active activity or refusal never drops below
    a situational echo; every other section keeps its historical index unless a cue boosts it.
    With empty ``clean_incoming`` every boost is 0 and the exact historical order is returned.
    """

    pinned_names = (
        "autonomy_line",
        "channel_boundary_line",
        "bedside_line",
        "workbench_line",
        "new_instance_posture_line",
        "anti_repeat_line",
    )
    pinned = [item for item in sections if item[0] in pinned_names]
    rest = [item for item in sections if item[0] not in pinned_names]
    order_index = {name: idx for idx, name in enumerate(_MIDDLE_SECTION_ORDER)}
    # Tier 0 = commitments / boundaries / informative lines; tier 1 = living-town/seasonal cue;
    # tier 2 = ambient/sensory flavor. When a situational cue yields ``boost >= 2``, the section
    # is promoted to ``effective_tier = 0`` so relevant sensory/town cues are never starved behind
    # unboosted Tier 0 lines. Commitment-bearing ``interactive_line`` retains priority ahead of
    # ``boost == 2`` promotions, while ``boost >= 3`` (urgency / confirmed idiom) still ranks #1
    # right after ``autonomy_line``.
    decorated: list[tuple[int, int, int, int, str, str]] = []
    for idx, (name, text) in enumerate(rest):
        boost = _situation_boost(name, text, clean_incoming)
        if name in _FLAVOR_SECTION_NAMES:
            tier = 2
        elif name == "v05_town_spark_line":
            tier = 1
        else:
            tier = 0
        effective_tier = 0 if boost >= 2 else tier
        effective_boost = max(boost, 2) if (clean_incoming and name == "interactive_line") else boost
        decorated.append(
            (
                effective_tier,
                -effective_boost,
                order_index.get(name, len(_MIDDLE_SECTION_ORDER) + idx),
                idx,
                name,
                text,
            )
        )
    decorated.sort(key=lambda item: (item[0], item[1], item[2], item[3]))
    ranked = [(name, text) for _t, _b, _o, _i, name, text in decorated]
    return pinned + ranked


def _active_nonintimate_concern_label(
    desires_doc: Optional[Mapping[str, Any]],
    *,
    day_root: Optional[Path],
    now_iso: Optional[str],
    blocked_ids: Optional[set[str]] = None,
    barrier: Optional[Mapping[str, Any]] = None,
) -> str:
    """One non-intimate active concern label, after source-loss and forget-barrier filtering.

    Prefers the zero-write lifecycle projection (which already removed concerns
    whose structured origin vanished) and falls back to the raw stored shapes.
    Intimacy concerns are *always* skipped here -- this line may surface on an
    ordinary channel.
    """

    if isinstance(barrier, Mapping) and barrier.get("fail_closed"):
        return ""
    eff_blocked = set(blocked_ids or ())
    rows: list[Mapping[str, Any]] = []
    if day_root is not None:
        try:
            try:
                from components.life.scripts import everyday_desire_lifecycle as _edl  # type: ignore[import-not-found]
            except ImportError:
                import everyday_desire_lifecycle as _edl  # type: ignore[no-redef]
            proj = _edl.project_everyday_desires(day_root, now_iso=now_iso)
            rows.extend(
                row for row in proj.get("retained_concerns") or [] if isinstance(row, Mapping)
            )
            rows.extend(
                row for row in proj.get("turn_only_concerns") or [] if isinstance(row, Mapping)
            )
        except Exception:
            rows = []
    if not rows and isinstance(desires_doc, Mapping):
        for key in ("retained_concerns", "turn_only_buffer", "active_desires", "desires", "items"):
            raw = desires_doc.get(key)
            if isinstance(raw, Mapping):
                rows.extend(v for v in raw.values() if isinstance(v, Mapping))
            elif isinstance(raw, list):
                rows.extend(v for v in raw if isinstance(v, Mapping))

    for row in rows:
        if (eff_blocked or (isinstance(barrier, Mapping) and barrier.get("barrier_active"))) and _entry_hits_forget_barrier(
            row, eff_blocked, barrier=barrier
        ):
            continue
        if str(row.get("domain") or "").strip().lower() == "intimacy":
            continue
        status = str(row.get("status") or row.get("state") or "ACTIVE").strip().upper()
        if status not in ("ACTIVE", "LIVE", "RETAINED", "TURN_ONLY"):
            continue
        label = _one_line_clean(
            row.get("expression")
            or row.get("summary_zh")
            or row.get("title_zh")
            or row.get("title")
            or row.get("label")
            or row.get("summary"),
            34,
        )
        if label:
            return label
    return ""


def _format_compact_current_situation(
    *,
    v04_nb: Optional[Mapping[str, Any]] = None,
    v04_ep: Optional[Mapping[str, Any]] = None,
    autonomy_doc: Optional[Mapping[str, Any]] = None,
    tension_doc: Optional[Mapping[str, Any]] = None,
    desires_doc: Optional[Mapping[str, Any]] = None,
    include_private: bool = False,
    day_root: Optional[Path] = None,
    now_iso: Optional[str] = None,
    now_dt: Optional[datetime] = None,
    body_runtime: Optional[Mapping[str, Any]] = None,
    blocked_ids: Optional[set[str]] = None,
    barrier: Optional[Mapping[str, Any]] = None,
    suppress_indoor_posture: bool = False,
) -> str:
    """Ch.47 §三: ONE compact, zero-write "current situation" line (<= 160 chars).

    Only genuine active anchors qualify -- mid-route transit, an active/paused
    project, an active refusal/commitment, an open relational knot, or a
    non-intimate active concern that survived source-loss and forget-barrier
    filtering.  When everything is calm and default this returns ``""`` so the
    Wave 8 zero-character calm-silence gate is preserved.
    """

    eff_barrier: Mapping[str, Any] = barrier if isinstance(barrier, Mapping) else {}
    if not eff_barrier and day_root is not None:
        try:
            from components.life.scripts import v02_representation_lease_forget as _rlf_mod
            loaded_b = _rlf_mod.load_unified_forget_barrier_readonly(day_root)
            if isinstance(loaded_b, Mapping):
                eff_barrier = loaded_b
        except Exception:
            eff_barrier = {}
    if eff_barrier.get("fail_closed"):
        return ""
    eff_blocked: set[str] = set(blocked_ids or ())
    if isinstance(eff_barrier.get("blocked_ids"), (set, frozenset, list, tuple)):
        eff_blocked.update(str(x).strip() for x in eff_barrier["blocked_ids"] if str(x).strip())
    if eff_blocked or eff_barrier.get("barrier_active"):
        v04_nb = _filter_mapping_by_barrier(v04_nb, eff_blocked, barrier=eff_barrier)
        v04_ep = _filter_mapping_by_barrier(v04_ep, eff_blocked, barrier=eff_barrier)
        autonomy_doc = _filter_mapping_by_barrier(autonomy_doc, eff_blocked, barrier=eff_barrier)
        tension_doc = _filter_mapping_by_barrier(tension_doc, eff_blocked, barrier=eff_barrier)
        desires_doc = _filter_mapping_by_barrier(desires_doc, eff_blocked, barrier=eff_barrier)

    moment = now_dt or _parse_iso(now_iso) or datetime.now(tz=timezone.utc)
    bits: list[str] = []

    if isinstance(v04_nb, Mapping):
        oc = v04_nb.get("outing_continuity") if isinstance(v04_nb.get("outing_continuity"), Mapping) else {}
        jny = v04_nb.get("journey") if isinstance(v04_nb.get("journey"), Mapping) else {}
        state_txt = str(
            oc.get("state") or oc.get("status") or jny.get("status") or jny.get("state") or ""
        ).strip().lower()
        target = _one_line(
            oc.get("target_place_id")
            or jny.get("target_place_id")
            or jny.get("to_place")
            or jny.get("destination")
            or jny.get("to"),
            18,
        )
        # Human-readable target name; a bare place id never leaks into chat wording.
        target = _v04_place_label(v04_nb, target) or target
        paused_node = _one_line(oc.get("paused_at_node") or jny.get("paused_at_node"), 18)
        here = _one_line(jny.get("current_place_id") or jny.get("from_place"), 18)
        if bool(oc.get("is_turning_back") or jny.get("is_turning_back")):
            bits.append("正在从外面折返")
        elif paused_node or state_txt == "paused_at_node":
            bits.append(f"正停在{paused_node or here or '中途'}，还没定下一步")
        elif target and state_txt in (
            "in_transit",
            "active",
            "walking",
            "en_route",
            "moving",
        ):
            bits.append(f"正在往{target}去，路上还没到")
        elif state_txt in ("arrived", "at_place"):
            # Already arrived (or standing away from home): the only honest source is
            # ``journey.current_place_id`` -- never the clock, never ``expected_arrival_at``.
            here_pid = str(jny.get("current_place_id") or "").strip()
            if here_pid not in _V04_HOME_GROUND_PLACE_IDS:
                here_lbl = _v04_place_label(v04_nb, here_pid)
                if here_lbl:
                    bits.append(f"在{here_lbl}")
        elif target and oc.get("target_place_id"):
            bits.append(f"正要去{target}")

    if include_private and isinstance(v04_ep, Mapping):
        for row in v04_ep.get("personal_projects") or []:
            if not isinstance(row, Mapping):
                continue
            if str(row.get("status") or "active").strip().lower() != "active":
                continue
            purpose = _one_line(row.get("purpose_cn"), 24)
            if not purpose:
                continue
            next_step = _one_line(row.get("next_step_cn"), 20)
            bits.append(f"手头在做「{purpose}」" + (f"，下一步可{next_step}" if next_step else ""))
            break

    if include_private and isinstance(autonomy_doc, Mapping):
        ref_block = (
            autonomy_doc.get("refusal_guard")
            if isinstance(autonomy_doc.get("refusal_guard"), Mapping)
            else (
                autonomy_doc.get("everyday_refusal")
                if isinstance(autonomy_doc.get("everyday_refusal"), Mapping)
                else autonomy_doc
            )
        )
        locks = (
            ref_block.get("active_locks")
            if isinstance(ref_block.get("active_locks"), list)
            else (ref_block.get("refusal_locks") if isinstance(ref_block.get("refusal_locks"), list) else [])
        )
        for lock in locks:
            if not isinstance(lock, Mapping):
                continue
            expires = _parse_iso(lock.get("expires_at"))
            if expires is not None and moment >= expires:
                continue
            topic = _one_line(lock.get("topic_label") or lock.get("topic_key"), 22)
            if topic:
                bits.append(f"对「{topic}」还守着拒绝立场")
                break

    if include_private and isinstance(tension_doc, Mapping):
        quarrel = (
            tension_doc.get("quarrel")
            if isinstance(tension_doc.get("quarrel"), Mapping)
            else (
                tension_doc.get("quarrel_and_repair")
                if isinstance(tension_doc.get("quarrel_and_repair"), Mapping)
                else (tension_doc.get("quarrel_domain") if isinstance(tension_doc.get("quarrel_domain"), Mapping) else {})
            )
        )
        ruptures = quarrel.get("ruptures") if isinstance(quarrel, Mapping) else None
        rows = list(ruptures.values()) if isinstance(ruptures, Mapping) else (ruptures if isinstance(ruptures, list) else [])
        for row in rows:
            if not isinstance(row, Mapping):
                continue
            if str(row.get("status") or "") in ("RESOLVED", "LET_GO", "CLOSED", ""):
                continue
            scope = _one_line(row.get("description") or row.get("scope") or row.get("summary"), 22)
            bits.append("关系里有个疙瘩还没翻篇" + (f"（{scope}）" if scope else ""))
            break

    concern_label = _active_nonintimate_concern_label(
        desires_doc,
        day_root=day_root,
        now_iso=now_iso,
        blocked_ids=eff_blocked,
        barrier=eff_barrier,
    )
    if concern_label:
        bits.append(f"心里还惦记着{concern_label}")

    eff_body = body_runtime
    if eff_body is None and day_root is not None:
        eff_body = _read_body_runtime_zero_write(day_root)
    if isinstance(eff_body, Mapping) and eff_body.get("has_notable_acute"):
        acute_cues = [
            _one_line(c, 22)
            for c in (eff_body.get("notable_cues") or [])
            if isinstance(c, str) and c.strip()
        ]
        if acute_cues:
            bits.append("体感：" + "、".join(acute_cues[:3]))

    if not bits:
        return ""
    return _truncate_section("当前处境：" + "；".join(bits[:3]), 160)


def _format_v03_epistemic_encounters_micro(
    doc: Optional[Mapping[str, Any]],
    *,
    include_private: bool,
) -> str:
    """One bounded line about finite-glance encounters, dropped material and hearsay.

    Never quotes a ``WITHDRAWN`` material, never mentions an unshared encounter when
    ``include_private`` is false, and stays within 140 characters.  The dropped material
    is mentioned gently -- never as an unread debt or a prompt to hurry.
    """

    if not isinstance(doc, Mapping):
        return ""

    parts: list[str] = []

    encounters = [row for row in (doc.get("encounters") or []) if isinstance(row, Mapping)]
    if not include_private:
        encounters = [row for row in encounters if row.get("shared") is not False]
    if encounters:
        row = encounters[-1]
        title = _one_line(row.get("target_title_cn"), 18)
        seen_pages = row.get("seen_pages") or []
        total_pages = row.get("total_pages")
        desc = f"《{title}》" if title else ""
        if isinstance(total_pages, int) and total_pages > 0:
            desc += f"只看过{len(seen_pages)}/{total_pages}页"
        stage = str(row.get("stage") or "")
        if stage == "FIRST_GLANCE":
            desc += "，其余页还没看"
        elif stage == "QUESTION_DRIVEN_REVISIT":
            question = _one_line(row.get("active_question_cn"), 18)
            detail = _one_line(row.get("noticed_detail_cn"), 20)
            desc += "，带着问题重看" + (f"({question})" if question else "")
            desc += (f"，注意到{detail}" if detail else "")
        elif stage == "NUANCED_RECOGNITION":
            kept = _one_line(row.get("partial_disagreement_kept"), 22)
            desc += "，有具体评价" + (f"，仍保留异议:{kept}" if kept else "")
        if desc:
            parts.append("有限视野:" + desc)

    materials = [
        row
        for row in (doc.get("shared_materials") or [])
        if isinstance(row, Mapping) and str(row.get("status") or "") != "WITHDRAWN"
    ]
    if materials:
        unopened = [row for row in materials if str(row.get("status") or "") == "RECEIVED_UNOPENED"]
        if unopened:
            title = _one_line(unopened[-1].get("title_cn"), 20)
            parts.append(f"伴侣递来《{title}》，没催着读")
        else:
            row = materials[-1]
            title = _one_line(row.get("title_cn"), 20)
            status = str(row.get("status") or "")
            if status == "USED_IN_WORK":
                parts.append(f"《{title}》已用进作品里")
            elif status == "OPENED_PARTIAL":
                parts.append(f"《{title}》只翻了几页")

    npc_rows = [
        row
        for row in (doc.get("npc_entries") or doc.get("npc_errands_and_hearsay") or [])
        if isinstance(row, Mapping)
    ]
    if npc_rows:
        row = npc_rows[-1]
        label = _one_line(row.get("npc_label_cn"), 14)
        summary = _one_line(row.get("summary_cn"), 28)
        if str(row.get("kind") or "") == "hearsay":
            source = _one_line(row.get("hearsay_source_cn"), 16)
            if row.get("verified_in_person") is True:
                source_tag = "亲见"
            elif source:
                source_tag = f"听说自{source}"
            else:
                source_tag = "听说"
            parts.append(f"{label}的事({source_tag}):{summary}")
        else:
            parts.append(f"{label}手头事:{summary}")

    # Concern-driven attention lens (v3.0 Ch.23 / Ch.30): what she is more likely to notice
    # right now given her open questions / directions.  Subject-only ambient context -- never a
    # debt and never a prompt to hurry.  Placed first so the bounded line keeps it.
    if include_private:
        cues = doc.get("attention_cues")
        if isinstance(cues, list):
            lens: list[str] = []
            for cue in cues[:2]:
                if not isinstance(cue, Mapping):
                    continue
                title = _one_line(cue.get("title_cn"), 20)
                concern = _one_line(cue.get("matched_concern_cn"), 16)
                if not title:
                    continue
                lens.append(f"{title}(因{concern})" if concern else title)
            if lens:
                parts.insert(0, "眼下更留意的：" + "、".join(lens))

    if not parts:
        return ""
    return _truncate_section("- 有限视野与街坊听说：" + "；".join(parts[:3]), 140)


def _format_relationship_evidence_micro(
    v03_social: Optional[Mapping[str, Any]],
    *,
    day_root: Optional[Path] = None,
    include_private: bool = True,
) -> str:
    """Bounded later-use summary for Ch.01 verified domain trust claims.

    Re-verifies structured claims live against ``v03_encounters.json`` whenever
    ``day_root`` is known so stale disk snapshots or withdrawn materials never leak.
    """

    if not isinstance(v03_social, Mapping):
        return ""
    ra = v03_social.get("relationship_anchors")
    if not isinstance(ra, Mapping):
        return ""
    partner = ra.get("partner")
    if not isinstance(partner, Mapping):
        return ""
    raw_claims = partner.get("trust_claims")
    if not isinstance(raw_claims, Mapping) or not raw_claims:
        return ""

    claims_to_read: Mapping[str, Any] = raw_claims
    if day_root is not None:
        try:
            from components.world.scripts import v03_relationship_evidence as _rel_ev

            already_projected = any(
                isinstance(c, Mapping) and "source_mode" in c
                for c in raw_claims.values()
            )
            if not already_projected:
                live_claims, _, _ = _rel_ev.project_partner_trust_claims_live(
                    day_root,
                    partner,
                    has_subject_capability=bool(include_private),
                )
                claims_to_read = live_claims
            else:
                # Re-verify projected SUPPORTED claims live against v03_encounters.json.
                mats_by_id, src_state = _rel_ev.read_shared_materials_readonly(day_root)
                verified_map: dict[str, Any] = {}
                for dom, c in raw_claims.items():
                    if not isinstance(c, Mapping):
                        continue
                    c_copy = dict(c)
                    if c_copy.get("source_mode") == "verified_evidence" and c_copy.get("status") in ("SUPPORTED", "CONTESTED"):
                        b_list = c_copy.get("basis") if isinstance(c_copy.get("basis"), list) else []
                        all_ok = src_state == "ok" and bool(b_list) and all(
                            isinstance(b, Mapping)
                            and b.get("valid") is True
                            and isinstance(mats_by_id.get(str(b.get("ref_id") or "")), Mapping)
                            and str(mats_by_id[str(b.get("ref_id") or "")].get("status") or "").upper()
                            in _rel_ev.BASIS_SUPPORTED_MATERIAL_STATUSES
                            for b in b_list
                        )
                        if not all_ok:
                            c_copy["status"] = "UNKNOWN"
                            c_copy["stale_text_withheld"] = True
                            c_copy["trust_stance"] = None
                            c_copy["reason"] = None
                    verified_map[dom] = c_copy
                claims_to_read = verified_map
        except Exception:
            return ""

    active_parts: list[str] = []
    invalid_parts: list[str] = []
    for dom, claim in claims_to_read.items():
        if not isinstance(claim, Mapping):
            continue
        if claim.get("source_mode") != "verified_evidence":
            continue
        if not include_private and not bool(claim.get("shared_with_partner", True)):
            continue
        lbl = _one_line(claim.get("domain_label_cn") or dom, 16)
        status = str(claim.get("status") or "UNKNOWN").upper()
        if status == "SUPPORTED" and not claim.get("stale_text_withheld"):
            basis_items = [
                b for b in (claim.get("basis") or [])
                if isinstance(b, Mapping) and b.get("valid") is True
            ]
            if not basis_items:
                invalid_parts.append(f"{lbl}[UNKNOWN]: 原依据已失效，暂不作既成信任")
                continue
            stance = _one_line(claim.get("trust_stance"), 38)
            scope = _one_line(claim.get("scope"), 28)
            reason = _one_line(claim.get("reason"), 32)
            basis_strs = []
            for b in basis_items[:2]:
                bt = _one_line(b.get("title_cn") or "", 16)
                bid = _one_line(b.get("ref_id") or "", 20)
                basis_strs.append(f"《{bt}》({bid})" if bt else bid)
            active_parts.append(
                f"{lbl}[SUPPORTED]: {stance}"
                + (f"(适用:{scope})" if scope else "")
                + (f"[依据:{'、'.join(basis_strs)}]" if basis_strs else "")
                + (f"[来由:{reason}]" if reason else "")
            )
        elif status == "CONTESTED":
            active_parts.append(f"{lbl}[CONTESTED]: 依据尚有争议，暂不作既成信任")
        else:
            invalid_parts.append(f"{lbl}[UNKNOWN]: 原依据已失效，暂不作既成信任")

    parts = active_parts + invalid_parts
    if not parts:
        return ""
    return _truncate_section("- 分领域关系依据：" + "；".join(parts[:3]), 240)


def _format_shared_keepsakes_micro(
    v03_social: Optional[Mapping[str, Any]],
    *,
    day_root: Optional[Path] = None,
    include_private: bool = True,
) -> str:
    """Bounded later-use summary for Ch.01 verified shared keepsakes.

    Always re-verifies against ``v03_ecology.json`` + ``v08_matter_space.json``
    when ``day_root`` is known so invalidated, withdrawn, declined, or private
    items never appear as mutually agreed meaning.
    """

    if not isinstance(v03_social, Mapping):
        return ""
    ra = v03_social.get("relationship_anchors")
    if not isinstance(ra, Mapping):
        return ""
    partner = ra.get("partner")
    if not isinstance(partner, Mapping):
        return ""
    raw_keepsakes = partner.get("shared_keepsakes")
    if not isinstance(raw_keepsakes, list) or not raw_keepsakes:
        return ""

    keepsakes_to_read: list[Mapping[str, Any]] = [
        k for k in raw_keepsakes if isinstance(k, Mapping)
    ]
    if day_root is not None:
        try:
            from components.world.scripts import v03_shared_keepsakes as _sk_mod

            # Re-verify live using partner visibility so hidden/private items cannot leak as shared keepsakes.
            already_projected = any("source_verified" in k for k in keepsakes_to_read)
            if not already_projected:
                keepsakes_to_read, _, _, _ = _sk_mod.project_shared_keepsakes_live(
                    day_root,
                    partner,
                    has_subject_capability=False,
                )
            else:
                reverified: list[dict[str, Any]] = []
                for k in keepsakes_to_read:
                    k_copy = dict(k)
                    if not bool(k_copy.get("shared_with_partner", True)):
                        continue
                    gid = str(k_copy.get("gift_id") or "")
                    oid = str(k_copy.get("object_id") or "")
                    ok_live, reason_tag, src_live = _sk_mod._verify_gift_and_object_live(
                        day_root,
                        gift_id=gid,
                        object_id=oid,
                        actor_side="partner",
                    )
                    if not ok_live:
                        k_copy["status"] = "INVALIDATED"
                        k_copy["source_verified"] = False
                        k_copy["stale_text_withheld"] = True
                        k_copy["invalidation_reason"] = reason_tag
                        k_copy["proposed_meaning"] = None
                        k_copy["provenance"] = None
                    elif isinstance(k_copy.get("provenance"), Mapping):
                        k_copy["provenance"] = {
                            **dict(k_copy["provenance"]),
                            "label_cn": src_live["label_cn"],
                            "current_zone_cn": src_live["current_zone_cn"],
                            "gift_note": src_live["gift_note"],
                        }
                    reverified.append(k_copy)
                keepsakes_to_read = reverified
        except Exception:
            return ""
    else:
        del include_private

    active_parts: list[str] = []
    neutral_parts: list[str] = []
    for k in keepsakes_to_read:
        if not bool(k.get("shared_with_partner", True)):
            continue
        status = str(k.get("status") or "INVALIDATED").upper()
        if status == "DISSOLVED":
            continue
        if status == "INVALIDATED" or k.get("stale_text_withheld") or not k.get("source_verified"):
            neutral_parts.append("一处纪念关联已失效(原小物或来由不可核验，旧意义已收起)")
            continue
        prov = k.get("provenance") if isinstance(k.get("provenance"), Mapping) else {}
        label = _one_line(prov.get("label_cn") or "小物", 18)
        zone = _one_line(prov.get("current_zone_cn") or "屋里", 12)
        if status == "MUTUAL":
            meaning = _one_line(k.get("proposed_meaning"), 42)
            gift_note = _one_line(prov.get("gift_note"), 20)
            origin_part = f"送出并收下实物(送礼方附言:{gift_note})" if gift_note else "送出并收下实物"
            active_parts.append(
                f"{label}[双方认可](放于:{zone}|来由:{origin_part}|共同意义(双方说法):{meaning})"
            )
        elif status == "PROPOSED":
            who_cn = "TA" if str(k.get("proposed_by") or "") == "partner" else "你"
            meaning = _one_line(k.get("proposed_meaning"), 36)
            active_parts.append(
                f"{label}[待确认](放于:{zone}|{who_cn}单方提议(个人说法):{meaning}，尚非双方共识)"
            )
        elif status == "WITHDRAWN":
            neutral_parts.append(f"{label}[已撤回认可](放于:{zone}|已撤回共同意义，不作双方共识)")
        elif status == "DECLINED":
            neutral_parts.append(f"{label}[未认可](放于:{zone}|暂未达成共同意义，不作双方共识)")

    parts = active_parts + neutral_parts
    if not parts:
        return ""
    return _truncate_section("- 共同纪念物（已核验送收与实物；附言与意义属各方说法，不作独立活动事实、不自动加信任分或写记忆）：" + "；".join(parts[:3]), 280)


_GLITCH_KIND_LABEL_CN: dict[str, str] = {
    "misplaced_item_search": "随手放错小找",
    "spilled_water_wipe_desk": "洒水擦桌",
    "forgot_umbrella_damp_coat": "忘带伞衣微潮",
    "eraser_torn_page": "橡皮擦毛纸页",
    "tea_oversteeped_bitter": "茶泡偏浓",
    "sleeve_caught_handle": "衣袖轻挂把手",
}


def _format_outline_pearls_micro(
    *,
    day_root: Optional[Path],
    v08_matter_space: Optional[Mapping[str, Any]],
    v08_traces_doc: Optional[Mapping[str, Any]],
    v02_common_ground: Optional[Mapping[str, Any]],
    v03_clock: Optional[Mapping[str, Any]],
    life_dwell: Optional[Mapping[str, Any]],
    v04_line: Optional[str],
    include_private: bool,
    now_dt: datetime,
    now_iso: Optional[str],
    blocked_ids: Optional[set[str]] = None,
    barrier: Optional[Mapping[str, Any]] = None,
) -> str:
    """Priority-4 compact outline pearls (strictly 0-write, strictly omitted when absent/empty)."""
    if isinstance(barrier, Mapping) and barrier.get("fail_closed"):
        return ""

    eff_blocked = set(blocked_ids or ())
    bits: list[str] = []

    matter_file_exists = bool(
        day_root is not None
        and not _has_symlink_in_chain(day_root, "world", "v08_matter_space.json")
        and (day_root / "world" / "v08_matter_space.json").is_file()
    )
    space_doc = v08_matter_space if isinstance(v08_matter_space, Mapping) else None
    if space_doc is None and matter_file_exists and day_root is not None:
        raw_ms = _read_json_nonsymlink_rel(day_root, "world", "v08_matter_space.json")
        if isinstance(raw_ms, Mapping):
            space_doc = (
                _filter_mapping_by_barrier(raw_ms, eff_blocked, barrier=barrier)
                if eff_blocked
                else raw_ms
            )
    if not matter_file_exists and not (
        isinstance(v08_traces_doc, Mapping) and isinstance(v08_traces_doc.get("matter_space"), Mapping)
    ):
        space_doc = None

    # 1. Ch.67/132 not_at_believed_spot, is_habitual_slot & water_smudged + fabric_snapshot
    if isinstance(space_doc, Mapping):
        raw_objs = space_doc.get("objects")
        if not isinstance(raw_objs, (list, Mapping)):
            raw_objs = space_doc.get("matter_objects")
        obj_rows: list[Mapping[str, Any]] = (
            list(raw_objs.values())
            if isinstance(raw_objs, Mapping)
            else (list(raw_objs) if isinstance(raw_objs, list) else [])
        )
        mismatches: list[str] = []
        habituals: list[str] = []
        smudged: list[str] = []
        for row in obj_rows:
            if not isinstance(row, Mapping):
                continue
            if row.get("consumed") is True or row.get("discarded") is True:
                continue
            if not include_private and (
                row.get("private") is True
                or str(row.get("visibility") or "shared").strip().lower() == "private"
            ):
                continue
            if _entry_hits_forget_barrier(row, eff_blocked, barrier=barrier):
                continue
            lbl = _one_line_clean(row.get("label_cn") or row.get("label") or row.get("object_id"), 14)
            if not lbl:
                continue
            if row.get("not_at_believed_spot") is True and len(mismatches) < 2:
                believed = _one_line_clean(
                    row.get("preferred_home_slot")
                    or row.get("believed_place_id")
                    or row.get("last_seen_place_id"),
                    12,
                )
                mismatches.append(f"{lbl}(不在{believed}原位)" if believed else f"{lbl}(不在原印象位)")
            if (
                row.get("is_habitual_slot") is True
                or int(row.get("consecutive_returns") or 0) >= 3
            ) and len(habituals) < 2:
                slot = _one_line_clean(
                    row.get("preferred_home_slot") or row.get("place_id") or row.get("parent_id"),
                    12,
                )
                habituals.append(f"{lbl}->{slot}" if slot else lbl)
            if row.get("water_smudged") is True and len(smudged) < 2:
                smudged.append(lbl)

        if mismatches:
            bits.append("记忆落空:" + "、".join(mismatches))
        elif matter_file_exists and day_root is not None:
            # Post-miss objects are hidden from subject projection's ``objects`` list to
            # prevent leaking their real ``parent_id``. Read ONLY honest ``not_at_believed_spot``
            # flags from raw disk and NEVER expose the real current parent/zone.
            raw_ms_miss = _read_json_nonsymlink_rel(day_root, "world", "v08_matter_space.json")
            if isinstance(raw_ms_miss, Mapping):
                raw_m_objs = raw_ms_miss.get("matter_objects")
                if not isinstance(raw_m_objs, (Mapping, list)):
                    raw_m_objs = raw_ms_miss.get("objects")
                raw_m_iter = (
                    list(raw_m_objs.values())
                    if isinstance(raw_m_objs, Mapping)
                    else (list(raw_m_objs) if isinstance(raw_m_objs, list) else [])
                )
                raw_misses: list[str] = []
                for row in raw_m_iter:
                    if not isinstance(row, Mapping):
                        continue
                    if row.get("not_at_believed_spot") is not True:
                        continue
                    if row.get("consumed") is True or row.get("discarded") is True:
                        continue
                    if not include_private and (
                        row.get("private") is True
                        or str(row.get("visibility") or "shared").strip().lower() == "private"
                    ):
                        continue
                    if _entry_hits_forget_barrier(row, eff_blocked, barrier=barrier):
                        continue
                    lbl = _one_line_clean(row.get("label_cn") or row.get("label") or row.get("object_id"), 14)
                    if not lbl:
                        continue
                    believed = _one_line_clean(
                        row.get("last_miss_parent")
                        or row.get("preferred_home_slot")
                        or row.get("believed_place_id"),
                        12,
                    )
                    raw_misses.append(f"{lbl}(不在{believed}原位)" if believed else f"{lbl}(不在原印象位)")
                    if len(raw_misses) >= 2:
                        break
                if raw_misses:
                    bits.append("记忆落空:" + "、".join(raw_misses))
        if habituals:
            bits.append("顺手老位:" + "、".join(habituals))

        fs = space_doc.get("fabric_snapshot")
        if isinstance(fs, Mapping):
            fs_parts: list[str] = []
            sb = _one_line_clean(fs.get("sunbeam_zone"), 14)
            if sb:
                fs_parts.append(f"日光落{sb}")
            if fs.get("nightlight_auto_on") is True:
                fs_parts.append("夜灯微亮")
            if fs_parts:
                bits.append("屋光流转:" + "/".join(fs_parts))
        if smudged:
            bits.append("雨渍微晕:" + "、".join(smudged))

    # Also check v02_common_ground for explicit not_at_believed_spot if none found above
    if isinstance(v02_common_ground, Mapping) and not any(b.startswith("记忆落空:") for b in bits):
        raw_cg = v02_common_ground.get("items")
        cg_rows = (
            list(raw_cg.values())
            if isinstance(raw_cg, Mapping)
            else (list(raw_cg) if isinstance(raw_cg, list) else [])
        )
        cg_miss: list[str] = []
        for it in cg_rows:
            if not isinstance(it, Mapping) or it.get("not_at_believed_spot") is not True:
                continue
            if _entry_hits_forget_barrier(it, eff_blocked, barrier=barrier):
                continue
            lbl = _one_line_clean(it.get("topic") or it.get("object_id") or it.get("summary"), 16)
            if lbl:
                cg_miss.append(f"{lbl}(不在原印象位)")
                if len(cg_miss) >= 2:
                    break
        if cg_miss:
            bits.append("记忆落空:" + "、".join(cg_miss))

    # 2. Pinned CorkboardWall cards (read_corkboard_wall_zero_write)
    cork_cards: list[str] = []
    if isinstance(v08_traces_doc, Mapping) and isinstance(v08_traces_doc.get("corkboard_wall"), Mapping):
        raw_pins = v08_traces_doc["corkboard_wall"].get("pinned_cards")
        if isinstance(raw_pins, list):
            cork_cards = [str(c).strip() for c in raw_pins if isinstance(c, str) and c.strip()]
    elif matter_file_exists and day_root is not None:
        try:
            try:
                from components.world.scripts import v08_universal_matter as _v08_um
            except ImportError:
                import v08_universal_matter as _v08_um  # type: ignore[no-redef]
            cw_snap = _v08_um.read_corkboard_wall_zero_write(day_root)
            if isinstance(cw_snap, Mapping) and isinstance(cw_snap.get("pinned_cards"), list):
                cork_cards = [str(c).strip() for c in cw_snap["pinned_cards"] if isinstance(c, str) and c.strip()]
        except Exception:
            cork_cards = []
    safe_cork: list[str] = []
    for cid in cork_cards:
        if cid in eff_blocked or _entry_hits_forget_barrier({"card_id": cid}, eff_blocked, barrier=barrier):
            continue
        clean_cid = _one_line_clean(cid, 18)
        if clean_cid and clean_cid not in safe_cork:
            safe_cork.append(clean_cid)
        if len(safe_cork) >= 3:
            break
    if safe_cork:
        bits.append("软木板钉卡:" + "、".join(safe_cork))

    # 3. Active non-expired evaporable_pool / everyday_glitches (max 2) when v03_clock exists
    clock_state_exists = bool(
        isinstance(v03_clock, Mapping)
        or (
            day_root is not None
            and not _has_symlink_in_chain(day_root, "phone", "v03_clock_state.json")
            and (day_root / "phone" / "v03_clock_state.json").is_file()
        )
    )
    if clock_state_exists:
        ephem_bits: list[str] = []
        if include_private and isinstance(v03_clock, Mapping):
            raw_evap: list[Any] = []
            if isinstance(v03_clock.get("evaporable_pool"), list):
                raw_evap = list(v03_clock["evaporable_pool"])
            else:
                acc_p = v03_clock.get("accountability_partitions")
                if isinstance(acc_p, Mapping) and isinstance(acc_p.get("evaporable_pool"), Mapping):
                    ep_items = acc_p["evaporable_pool"].get("items")
                    if isinstance(ep_items, list):
                        raw_evap = list(ep_items)
            for ev in reversed(raw_evap):
                if not isinstance(ev, Mapping):
                    continue
                if _entry_hits_forget_barrier(ev, eff_blocked, barrier=barrier):
                    continue
                exp_dt = _parse_iso(ev.get("expires_at"))
                if exp_dt is not None and now_dt >= exp_dt:
                    continue
                txt = _one_line_clean(ev.get("text") or ev.get("summary"), 22)
                if txt:
                    ephem_bits.append(f"一闪念:「{txt}」")
                    if len(ephem_bits) >= 2:
                        break

        if len(ephem_bits) < 2:
            glitch_rows: list[Any] = []
            if isinstance(v03_clock, Mapping):
                ld_sub = v03_clock.get("life_dwell")
                if isinstance(ld_sub, Mapping) and isinstance(ld_sub.get("everyday_glitches"), Mapping):
                    raw_tr = ld_sub["everyday_glitches"].get("traces")
                    if isinstance(raw_tr, list):
                        glitch_rows.extend(raw_tr)
                direct_gl = v03_clock.get("everyday_glitches")
                if isinstance(direct_gl, Mapping) and isinstance(direct_gl.get("traces"), list):
                    glitch_rows.extend(direct_gl["traces"])
                elif isinstance(direct_gl, list):
                    glitch_rows.extend(direct_gl)
            if not glitch_rows and isinstance(life_dwell, Mapping):
                if isinstance(life_dwell.get("glitch_traces"), list):
                    glitch_rows.extend(life_dwell["glitch_traces"])
                elif isinstance(life_dwell.get("everyday_glitches"), Mapping) and isinstance(
                    life_dwell["everyday_glitches"].get("traces"), list
                ):
                    glitch_rows.extend(life_dwell["everyday_glitches"]["traces"])
            for gl in reversed(glitch_rows):
                if not isinstance(gl, Mapping):
                    continue
                if _entry_hits_forget_barrier(gl, eff_blocked, barrier=barrier):
                    continue
                exp_dt = _parse_iso(gl.get("expires_at"))
                if exp_dt is not None and now_dt >= exp_dt:
                    continue
                occ_dt = _parse_iso(gl.get("occurred_at"))
                if occ_dt is not None:
                    try:
                        age_s = (now_dt - occ_dt).total_seconds()
                        if age_s > 86400.0:
                            continue
                    except TypeError:
                        pass
                g_kind = str(gl.get("glitch_kind") or "").strip()
                g_lbl = _GLITCH_KIND_LABEL_CN.get(g_kind, "")
                detail = _one_line_clean(
                    gl.get("item_id") or gl.get("surface_id") or gl.get("garment_id") or gl.get("target_ref"),
                    12,
                )
                if g_lbl:
                    seg = f"日常小插曲:{g_lbl}({detail})" if detail else f"日常小插曲:{g_lbl}"
                else:
                    fallback_g = _one_line_clean(
                        gl.get("summary_cn") or gl.get("physical_trace") or g_kind,
                        20,
                    )
                    seg = f"日常小插曲:{fallback_g}" if fallback_g else ""
                if seg and seg not in ephem_bits:
                    ephem_bits.append(seg)
                    if len(ephem_bits) >= 2:
                        break
        if ephem_bits:
            bits.extend(ephem_bits[:2])

    # 4. build_v04_elastic_turn_hint summary (only non-duplicate segments when file exists)
    if (
        include_private
        and day_root is not None
        and not _has_symlink_in_chain(day_root, "phone", "v04_elastic_play.json")
        and (day_root / "phone" / "v04_elastic_play.json").is_file()
    ):
        try:
            try:
                from components.life.scripts import v04_elastic_play_learning as _v04_epl
            except ImportError:
                import v04_elastic_play_learning as _v04_epl  # type: ignore[no-redef]
            turn_hint = _v04_epl.build_v04_elastic_turn_hint(
                day_root, now_iso=now_iso or now_dt.isoformat()
            )
            if isinstance(turn_hint, str) and turn_hint.strip():
                existing_v04 = str(v04_line or "")
                hint_segs: list[str] = []
                for raw_seg in turn_hint.split("；"):
                    seg_clean = _one_line_clean(raw_seg, 32)
                    if not seg_clean:
                        continue
                    if eff_blocked and any(bid and bid in seg_clean for bid in eff_blocked):
                        continue
                    # Avoid repeating day_direction already printed inside v04_line
                    core_val = seg_clean.split(":", 1)[1].strip() if ":" in seg_clean else seg_clean
                    if core_val and core_val in existing_v04:
                        continue
                    hint_segs.append(seg_clean)
                if hint_segs:
                    bits.append("弹性提示:" + "；".join(hint_segs[:2]))
        except Exception:
            pass

    # 5. Active companionship_stroll (when non-empty on disk)
    stroll_doc = _read_companionship_stroll_any_zero_write(day_root)
    if isinstance(stroll_doc, Mapping) and isinstance(stroll_doc.get("active"), Mapping):
        act_st = stroll_doc["active"]
        if not _entry_hits_forget_barrier(act_st, eff_blocked, barrier=barrier):
            smode = str(act_st.get("mode") or "").strip().upper()
            if smode == "WALKING_TOGETHER":
                dest = _one_line_clean(act_st.get("destination_location_id"), 16)
                bits.append(f"并肩散步中(往{dest})" if dest else "并肩散步中")
            elif smode == "WAITING_OUTSIDE":
                spot = _one_line_clean(act_st.get("spot_label"), 16)
                bits.append(f"门口轻等({spot})" if spot else "门口轻等")
            elif smode == "WAITING_UNDER_EAVES":
                bits.append("檐下避雨稍候")
            elif smode == "LOOP_STROLL":
                mins = act_st.get("duration_minutes")
                mins_txt = f"({int(mins)}分)" if isinstance(mins, int) and not isinstance(mins, bool) else ""
                bits.append(f"无目的环线散步中{mins_txt}")
            elif smode:
                bits.append(f"散步状态:{_one_line_clean(smode, 20)}")

    # 6. Ring edge_hint_cn (when world/world_ring_unlocks.json exists & has locked place hint)
    if (
        day_root is not None
        and not _has_symlink_in_chain(day_root, "world", "world_ring_unlocks.json")
        and (day_root / "world" / "world_ring_unlocks.json").is_file()
    ):
        try:
            from components.worldgen import generator as _wg_gen
            ring_snap = _wg_gen.read_ring_unlock_state_zero_write(day_root)
            if (
                isinstance(ring_snap, Mapping)
                and ring_snap.get("exists")
                and not ring_snap.get("barrier_fail_closed")
                and isinstance(ring_snap.get("places"), Mapping)
            ):
                for _pid, prow in ring_snap["places"].items():
                    if not isinstance(prow, Mapping):
                        continue
                    if prow.get("unlocked") is True:
                        continue
                    if _entry_hits_forget_barrier(prow, eff_blocked, barrier=barrier):
                        continue
                    eh = _one_line_clean(prow.get("edge_hint_cn"), 32)
                    if eh:
                        bits.append(f"远圈隐约:{eh}")
                        break
        except Exception:
            pass

    if not bits:
        return ""
    return _truncate_section("- 细微流转与边角线索：" + "；".join(bits[:10]), 360)


SMALL_MODEL_CONTEXT_CHARS = 1400

_SMALL_MODEL_SIZE_RE = re.compile(
    r"(?:^|[^0-9a-z])(?:(?:0\.5|1\.5|1\.7|2\.7|3\.8|[1-9]|1[0-4])b|gguf|mini-local)(?:[^0-9a-z]|$)",
    re.IGNORECASE,
)
_SMALL_MODEL_OLLAMA_RE = re.compile(r"(?:^|[^a-z])ollama(?:[^a-z]|$)|:11434\b", re.IGNORECASE)
_TAIL_LOOP_STRIP_RE = re.compile(
    r"[\s，。！？、；：…,.!?;:()（）「」『』\[\]【】《》\"'~`\-—_]+"
)


def _extract_model_strings_from_mapping(cfg: Mapping[str, Any]) -> list[str]:
    found: list[str] = []
    for key in (
        "model",
        "model_id",
        "carrier_model",
        "llm_model",
        "provider",
        "backend",
        "base_url",
        "api_base",
    ):
        val = cfg.get(key)
        if isinstance(val, str) and val.strip():
            found.append(val.strip())
    for nested_key in ("llm", "carrier", "model_config", "runtime"):
        nested = cfg.get(nested_key)
        if isinstance(nested, Mapping):
            for key in ("model", "model_id", "provider", "backend", "base_url", "api_base"):
                val = nested.get(key)
                if isinstance(val, str) and val.strip():
                    found.append(val.strip())
    return found


def detect_small_model_carrier(
    model_or_cfg: Any = None,
    *,
    day_root: Optional[Path | str] = None,
    drift_doc: Optional[Mapping[str, Any]] = None,
) -> bool:
    """Ch.94/77: Detect lightweight local/small-model carriers (7b/8b/14b/ollama).

    Pure zero-write helper.  When ``True``, :func:`render_lived_companion_context`
    dynamically compacts the turn budget to ``<= 1400`` chars without mutating
    :data:`MAX_LIVED_CONTEXT_CHARS` (``2800``).
    """

    candidates: list[str] = []
    if isinstance(model_or_cfg, str) and model_or_cfg.strip():
        candidates.append(model_or_cfg.strip())
    elif isinstance(model_or_cfg, Mapping):
        candidates.extend(_extract_model_strings_from_mapping(model_or_cfg))

    if isinstance(drift_doc, Mapping):
        am = drift_doc.get("active_model")
        if isinstance(am, Mapping) and isinstance(am.get("model_id"), str) and am["model_id"].strip():
            candidates.append(am["model_id"].strip())

    if not candidates and day_root is not None:
        root = Path(day_root)
        if not _has_symlink_in_chain(root, "state", "v02_personality_drift_recheck.json"):
            dr_raw = _read_json_readonly(root / "state" / "v02_personality_drift_recheck.json")
            if isinstance(dr_raw, Mapping):
                am = dr_raw.get("active_model")
                if isinstance(am, Mapping) and isinstance(am.get("model_id"), str) and am["model_id"].strip():
                    candidates.append(am["model_id"].strip())
        if not candidates and not _has_symlink_in_chain(root, "state", "agency_cognition_budget.json"):
            cb_raw = _read_json_readonly(root / "state" / "agency_cognition_budget.json")
            if isinstance(cb_raw, Mapping) and isinstance(cb_raw.get("last_model_id"), str) and cb_raw["last_model_id"].strip():
                candidates.append(cb_raw["last_model_id"].strip())

    for cand in candidates:
        if _SMALL_MODEL_OLLAMA_RE.search(cand) or _SMALL_MODEL_SIZE_RE.search(cand):
            return True
    return False


def detect_five_gram_tail_loop(
    recent_replies: Sequence[str],
    *,
    n: int = 5,
    tail_chars: int = 120,
) -> str:
    """Ch.94: Detect repeated ``n``-char (default 5-gram) tail loops across recent replies.

    Returns the repeated tail gram when detected, else ``""``.  100% pure / zero-LLM.
    """

    if n < 2 or not recent_replies:
        return ""
    cleaned_tails: list[str] = []
    for raw in list(recent_replies)[-4:]:
        if not isinstance(raw, str):
            continue
        stripped = _TAIL_LOOP_STRIP_RE.sub("", raw.strip())
        if len(stripped) >= n:
            cleaned_tails.append(stripped[-tail_chars:])
    if not cleaned_tails:
        return ""

    # 1) Cross-turn tail repeat: same 5-gram appears in >= 2 recent replies' tails
    if len(cleaned_tails) >= 2:
        latest = cleaned_tails[-1]
        prior_sets = [
            {tail[i : i + n] for i in range(0, len(tail) - n + 1)}
            for tail in cleaned_tails[:-1]
        ]
        # Scan from the very end of the latest reply backwards so tail-most repeats win
        for start in range(len(latest) - n, -1, -1):
            gram = latest[start : start + n]
            if any(gram in pset for pset in prior_sets):
                return gram

    # 2) Intra-reply tail loop: same 5-gram repeats >= 3 non-overlapping times in latest tail
    latest = cleaned_tails[-1]
    seen_pos: dict[str, list[int]] = {}
    for start in range(len(latest) - n, -1, -1):
        gram = latest[start : start + n]
        positions = seen_pos.setdefault(gram, [])
        if not positions or (positions[-1] - start) >= n:
            positions.append(start)
            if len(positions) >= 3:
                return gram
    return ""


def _detect_tail_loop_for_turn_zero_write(
    *,
    recent_assistant_replies: Sequence[str],
    cfg: Mapping[str, Any],
    day_root: Optional[Path],
    barrier: Mapping[str, Any],
) -> str:
    if barrier.get("fail_closed"):
        return ""
    replies: list[str] = [r for r in (recent_assistant_replies or ()) if isinstance(r, str) and r.strip()]
    if not replies:
        for cfg_key in ("recent_assistant_replies", "assistant_history", "recent_replies"):
            raw_hist = cfg.get(cfg_key)
            if isinstance(raw_hist, (list, tuple)):
                replies = [r for r in raw_hist if isinstance(r, str) and r.strip()]
                if replies:
                    break
    if not replies and day_root is not None:
        if not _has_symlink_in_chain(day_root, "life", "recent_assistant_replies.json"):
            hist_doc = _read_json_readonly(day_root / "life" / "recent_assistant_replies.json")
            if isinstance(hist_doc, Mapping) and isinstance(hist_doc.get("replies"), list):
                replies = [r for r in hist_doc["replies"] if isinstance(r, str) and r.strip()]
    if not replies:
        return ""
    return detect_five_gram_tail_loop(replies)


def _detect_new_instance_posture_cue_zero_write(
    *,
    day_root: Optional[Path],
    cfg: Mapping[str, Any],
    char_http: Optional[Mapping[str, Any]],
    char_disk: Optional[Mapping[str, Any]],
    desktop_doc: Optional[Mapping[str, Any]],
    now_dt: datetime,
) -> str:
    """Ch.91: Emit anti-interrogation cue for <30m newly created instances with <=3 turns."""

    created_dt: Optional[datetime] = None

    def _pick_ts(doc: Any) -> Optional[datetime]:
        if not isinstance(doc, Mapping):
            return None
        for k in ("instance_created_at", "created_at", "bootstrapped_at", "installed_at"):
            dt = _parse_iso(doc.get(k))
            if dt is not None:
                return dt
        for sub_k in ("state", "meta", "instance", "pack"):
            sub = doc.get(sub_k)
            if isinstance(sub, Mapping):
                for k in ("instance_created_at", "created_at", "bootstrapped_at", "installed_at"):
                    dt = _parse_iso(sub.get(k))
                    if dt is not None:
                        return dt
        return None

    for src in (cfg, char_http, char_disk, desktop_doc):
        created_dt = _pick_ts(src)
        if created_dt is not None:
            break

    if created_dt is None and day_root is not None:
        for rel in (
            ("chiyo", "instance_meta.json"),
            ("state", "v02_runtime_governance_migration.json"),
        ):
            if _has_symlink_in_chain(day_root, *rel):
                continue
            raw_doc = _read_json_readonly(day_root.joinpath(*rel))
            created_dt = _pick_ts(raw_doc)
            if created_dt is not None:
                break

    if created_dt is None:
        return ""

    age_sec = (now_dt - created_dt).total_seconds()
    if not (0.0 <= age_sec < 30 * 60):
        return ""

    turn_count = 0

    def _scan_turns(doc: Any) -> None:
        nonlocal turn_count
        if not isinstance(doc, Mapping):
            return
        for k in ("turn_count", "chat_turns", "total_turns", "processed_turns", "turns_seen"):
            val = doc.get(k)
            if isinstance(val, int) and not isinstance(val, bool) and val > turn_count:
                turn_count = val

    for src in (cfg, char_http, char_disk, desktop_doc):
        _scan_turns(src)

    if day_root is not None:
        for rel in (
            ("state", "agency_cognition_budget.json"),
            ("memory", "v09_chat_turn_extractor_state.json"),
        ):
            if _has_symlink_in_chain(day_root, *rel):
                continue
            raw_doc = _read_json_readonly(day_root.joinpath(*rel))
            _scan_turns(raw_doc)

    if turn_count > 3:
        return ""

    return "- 初到新居姿态：初到新居:先留意屋里物件与天气，绝不盘问户口式资料。"


def _read_bedside_arbitration_zero_write(
    day_root: Optional[Path],
    *,
    now_iso: Optional[str] = None,
    active_channel: str = "",
) -> Optional[dict[str, Any]]:
    """Ch.93: Zero-write check for active ``lan_bedside`` low-disturbance mode."""

    if day_root is None or _has_symlink_in_chain(day_root):
        return None
    bed_path = day_root / "phone" / "v03_bedside_presence.json"
    ch_is_bedside = str(active_channel or "").strip().lower() == "lan_bedside"
    if _has_symlink_in_chain(day_root, "phone", "v03_bedside_presence.json"):
        return None
    if not bed_path.is_file() and not ch_is_bedside:
        return None
    try:
        try:
            from components.life.scripts import v03_copresence_unifier as _cp_unifier
        except ImportError:
            import v03_copresence_unifier as _cp_unifier  # type: ignore[no-redef]
        res = _cp_unifier.arbitrate_multidevice_presence_readonly(
            day_root,
            now_iso=now_iso,
            lan_bedside_active=True if ch_is_bedside else None,
        )
        return dict(res) if isinstance(res, Mapping) else None
    except Exception:
        return None


def _read_v04_elastic_play_zero_write(
    day_root: Path,
    *,
    include_private: bool,
    now_iso: Optional[str],
) -> Optional[dict[str, Any]]:
    """Ch.49/52/53/115: Route disk fallback through ``project_v04_elastic_play`` (zero-write)."""

    if _has_symlink_in_chain(day_root, "phone", "v04_elastic_play.json"):
        return None
    ep_file = day_root / "phone" / "v04_elastic_play.json"
    if not ep_file.is_file():
        return None
    try:
        try:
            from components.life.scripts import v04_elastic_play_learning as _v04_ep_mod
        except ImportError:
            import v04_elastic_play_learning as _v04_ep_mod  # type: ignore[no-redef]
        proj = _v04_ep_mod.project_v04_elastic_play(
            day_root,
            has_subject_capability=include_private,
            now_iso=now_iso,
        )
        if isinstance(proj, Mapping) and proj.get("state_exists") is not False:
            return dict(proj)
    except Exception:
        pass
    return _read_json_readonly(ep_file)


def _read_v08_emergent_echoes_zero_write(
    day_root: Path,
    *,
    incoming_text: str,
    include_private: bool,
    now_iso: Optional[str],
) -> Optional[dict[str, Any]]:
    """Ch.78: Route disk echoes through ``match_situational_echoes_zero_write(..., suppress_unmatched_fallback=True)``."""

    if _has_symlink_in_chain(day_root, "phone", "v08_emergent_echoes.json"):
        return None
    echo_file = day_root / "phone" / "v08_emergent_echoes.json"
    if not echo_file.is_file():
        return None
    try:
        try:
            from components.life.scripts import v08_emergent_echoes as _v08_ee_mod
        except ImportError:
            import v08_emergent_echoes as _v08_ee_mod  # type: ignore[no-redef]
        matched = _v08_ee_mod.match_situational_echoes_zero_write(
            day_root,
            incoming_text=incoming_text,
            include_private=include_private,
            now_iso=now_iso,
            suppress_unmatched_fallback=True,
        )
        if isinstance(matched, Mapping):
            craft_rows = list(matched.get("known_mismatch_warnings") or []) + list(
                matched.get("matched_craft_methods") or []
            )
            return {
                "schema": matched.get("schema"),
                "state_exists": bool(matched.get("state_exists", True)),
                "perspective": matched.get("perspective") or ("subject" if include_private else "partner"),
                "suppress_unmatched_fallback": True,
                "from_situational_matcher": True,
                "shared_idioms": list(matched.get("matched_idioms") or []),
                "future_self_questions": list(matched.get("matched_questions") or []),
                "memory_reinterpretations": list(matched.get("matched_reinterpretations") or []),
                "divergent_notices": list(matched.get("matched_notices") or []),
                "day_directions": list(matched.get("matched_directions") or []),
                "lingering_threads": list(matched.get("matched_lingering_threads") or []),
                "personal_rituals": list(matched.get("relevant_personal_rituals") or []),
                "craft_genealogy": craft_rows,
            }
    except Exception:
        pass
    raw_doc = _read_json_readonly(echo_file)
    if isinstance(raw_doc, Mapping):
        out = dict(raw_doc)
        out["suppress_unmatched_fallback"] = True
        return out
    return None


def _read_longterm_habits_merged_zero_write(day_root: Path) -> Optional[dict[str, Any]]:
    """Ch.92/96: Inspect both ``longterm_room_habits.json`` and ``longterm_first_room_habits.json``."""

    merged: dict[str, Any] = {}
    found_any = False
    for fname in ("longterm_room_habits.json", "longterm_first_room_habits.json"):
        if _has_symlink_in_chain(day_root, "phone", fname):
            continue
        doc = _read_json_readonly(day_root / "phone" / fname)
        if not isinstance(doc, Mapping):
            continue
        found_any = True
        for k, v in doc.items():
            if k not in merged or not merged[k]:
                merged[k] = v
            elif k in ("seasonal_volumes", "special_day_keepsakes") and isinstance(v, list) and isinstance(merged[k], list):
                merged[k] = list(merged[k]) + [item for item in v if item not in merged[k]]
            elif k == "first_room" and isinstance(v, Mapping) and v.get("captured") is True:
                if not (isinstance(merged[k], Mapping) and merged[k].get("captured") is True):
                    merged[k] = v
    return merged if found_any else None


def render_lived_companion_context(
    home: Path,
    cfg: Mapping[str, Any],
    incoming_text: str = "",
    *,
    ephemeral_hint: Optional[str] = None,
    now_iso: Optional[str] = None,
    active_channel: str = "",
    consulted_archive_refs: Sequence[str] = (),
    consulted_archive_topics: Sequence[str] = (),
    archive_source_cn: str = "旧手账",
    recent_assistant_replies: Sequence[str] = (),
    _diag: Optional[dict[str, Any]] = None,
) -> str:
    """Render bounded (<= 2800 chars), zero-write lived context (plus one-shot turn hint if present).

    ``now_iso`` is the caller's committed/simulated clock.  Every TTL check
    (spaces, kept notes, favors, lingering threads) compares against it; the OS
    clock is only a fallback when no committed timestamp is supplied.

    ``_diag`` is an internal, read-only diagnostics sink used by
    :func:`measure_context_budget_breakdown`; it never changes the returned text.
    """

    try:
        home_path = Path(home)
        if not isinstance(cfg, Mapping):
            return ""

        deadline = time.monotonic() + TOTAL_TIMEOUT_BUDGET_S
        now_dt = _parse_iso(now_iso) or datetime.now(tz=timezone.utc)
        # Read-only pattern matcher only: the partner's genuine words steer section priority and
        # wake matching echoes, but never touch disk or turn state (strict zero-write).
        clean_incoming = strip_injected_turn_envelope(
            incoming_text if isinstance(incoming_text, str) else ""
        )

        # 1. Consume Go desktop ephemeral_turn_hint.json (one-shot unlink) unless pre-supplied by caller
        hint_block = (
            str(ephemeral_hint).strip()
            if ephemeral_hint is not None
            else consume_ephemeral_turn_hint(home_path, cfg)
        )

        phone_cfg = cfg.get("phone") if isinstance(cfg.get("phone"), Mapping) else {}
        restricted_memory = (
            bool(cfg.get("memory"))
            and str(cfg.get("memory_tool_policy") or "") != "unrestricted"
        )
        private_artifacts_allowed = (
            not restricted_memory
            or (isinstance(phone_cfg, Mapping) and phone_cfg.get("private_artifacts") is True)
        )
        private_keys = frozenset({
            "emotional_tension",
            "stance_containment",
            "adult_intimacy",
            "v03_ecology",
            "v03_embodied_social",
            "v04_neighborhood",
            "v04_elastic_play",
            "v02_agency_depth",
            "v02_crossmodal",
            "v08_emergent_echoes",
            "v08_composable_body",
            "window_keepsakes",
        })
        base_url = (
            _valid_loopback_base_url(phone_cfg.get("base_url"))
            if isinstance(phone_cfg, Mapping) and phone_cfg.get("enabled") is not False
            else None
        )

        http_docs: dict[str, dict[str, Any]] = {}
        http_alive = False
        if base_url:
            cap = (
                _resolve_capability_readonly(home_path, phone_cfg, base_url)
                if private_artifacts_allowed
                else None
            )
            probe_code, probe_doc = _http_get_json(
                base_url,
                "/api/phone/character/pack",
                capability=cap,
                send_model_actor=private_artifacts_allowed,
                deadline=deadline,
                is_probe=True,
            )
            if probe_code is not None:
                http_alive = True
                unwrapped = _unwrap_data(probe_doc)
                if unwrapped is not None:
                    http_docs["character_pack"] = unwrapped

                endpoints = [
                    (key_name, route)
                    for key_name, route in (
                        ("autonomy_rhythm", "/api/phone/autonomy/rhythm"),
                        ("emotional_tension", "/api/phone/emotion/tension"),
                        ("v03_ecology", "/api/phone/v03/ecology"),
                        ("v03_embodied_social", "/api/phone/v03/embodied-social"),
                        ("v04_neighborhood", "/api/phone/v04/neighborhood"),
                        ("v04_elastic_play", "/api/phone/v04/elastic-play"),
                        ("v02_agency_depth", "/api/phone/v02/agency-depth"),
                        ("v02_crossmodal", "/api/phone/v02/crossmodal"),
                        ("v02_runtime_migration", "/api/phone/v02/runtime-migration"),
                        ("v02_honest_ux", "/api/phone/v02/honest-ux"),
                        ("v02_recall_projection", "/api/phone/v02/recall-projection"),
                        ("v02_common_ground", "/api/phone/v02/common-ground"),
                        ("v02_ecology_growth", "/api/phone/v02/ecology-growth"),
                        ("v02_world_lineage", "/api/phone/v02/world-lineage"),
                        ("v08_living_traces", "/api/phone/v08/living-traces"),
                        ("v08_emergent_echoes", "/api/phone/v08/emergent-echoes"),
                        ("v03_encounters", "/api/phone/v03/encounters"),
                        ("v08_composable_body", "/api/phone/v08/composable-body"),
                        ("v09_living_agency", "/api/phone/v09/living-agency"),
                        ("v09_world_commitments", "/api/phone/v09/world-commitments"),
                        ("v03_clock", "/api/phone/v03/clock"),
                        ("desk_presence", "/api/phone/desk/presence"),
                        ("stance_containment", "/api/phone/stance/containment"),
                        ("adult_intimacy", "/api/phone/intimacy/adult"),
                        ("body_sensory", "/api/phone/body/sensory"),
                        ("body_somatic", "/api/phone/body/somatic"),
                        ("body_garment_window", "/api/phone/body/garment-window"),
                        ("body_care", "/api/phone/body/care-offering"),
                        ("wardrobe", "/api/phone/home/wardrobe"),
                        ("reunion_anchor", "/api/phone/home/reunion-anchor"),
                        ("tentative_plans", "/api/phone/home/tentative-plans"),
                        ("longterm_habits", "/api/phone/longterm/first-room-habits"),
                        *(
                            (("window_keepsakes", "/api/phone/home/letters"),)
                            if bool(cap)
                            else ()
                        ),
                    )
                    if private_artifacts_allowed or key_name not in private_keys
                ]
                batch_deadline = min(deadline, time.monotonic() + CONCURRENT_HTTP_BUDGET_S)
                if endpoints and (batch_deadline - time.monotonic()) > 0.02:
                    def _fetch_one(item: tuple[str, str]) -> tuple[str, Optional[dict[str, Any]]]:
                        k_name, r_path = item
                        c_code, c_doc = _http_get_json(
                            base_url,
                            r_path,
                            capability=cap,
                            send_model_actor=private_artifacts_allowed,
                            deadline=batch_deadline,
                        )
                        if c_code == 200:
                            return k_name, _unwrap_data(c_doc)
                        return k_name, None

                    with ThreadPoolExecutor(max_workers=6) as pool:
                        futs = [pool.submit(_fetch_one, ep) for ep in endpoints]
                        wait_rem = max(0.02, batch_deadline - time.monotonic())
                        try:
                            for fut in as_completed(futs, timeout=wait_rem):
                                try:
                                    k_out, u_out = fut.result()
                                    if u_out is not None:
                                        http_docs[k_out] = u_out
                                except Exception:
                                    pass
                        except TimeoutError:
                            pass

                # Optional compatibility alias /api/phone/v04/world-coherence if neighborhood missing
                if (
                    private_artifacts_allowed
                    and "v04_neighborhood" not in http_docs
                    and (deadline - time.monotonic()) > 0.04
                ):
                    wc_code, wc_doc = _http_get_json(
                        base_url,
                        "/api/phone/v04/world-coherence",
                        capability=cap,
                        send_model_actor=private_artifacts_allowed,
                        deadline=min(deadline, time.monotonic() + 0.12),
                    )
                    if wc_code == 200:
                        wc_u = _unwrap_data(wc_doc)
                        if wc_u is not None:
                            http_docs["v04_neighborhood"] = wc_u

        phone_dir, explicit_root_exists = _locate_phone_state_dir(home_path, cfg)
        if not http_alive and phone_dir is None and not explicit_root_exists:
            return _truncate_section(hint_block, MAX_LIVED_CONTEXT_CHARS) if hint_block else ""

        disk_docs: dict[str, Optional[dict[str, Any]]] = {}
        if phone_dir is not None:
            for key_name, fname in (
                ("character_pack", "character_pack_state.json"),
                ("somatic", "somatic_comfort.json"),
                ("sensory_cards", "sensory_cards.json"),
                ("autonomy_rhythm", "autonomy_rhythm.json"),
                ("emotional_tension", "emotional_tension.json"),
                ("stance_containment", "stance_containment.json"),
                ("adult_intimacy", "adult_intimacy.json"),
                ("wardrobe", "wardrobe.json"),
                ("reunion_anchor", "reunion_anchor.json"),
                ("tentative_plans", "tentative_plans.json"),
                ("v03_clock", "v03_clock_state.json"),
                ("v03_ecology", "v03_ecology.json"),
                ("v03_embodied_social", "v03_embodied_social_state.json"),
                ("v02_crossmodal", "v02_crossmodal.json"),
                ("v02_runtime_migration", "v02_runtime_migration.json"),
                ("v02_honest_ux", "v02_honest_ux_state.json"),
                ("v02_common_ground", "v02_common_ground.json"),
                ("v02_recall_projection", "v02_recall_projection.json"),
                ("everyday_desires", "everyday_desires.json"),
                ("window_keepsakes", "window_keepsakes.json"),
            ):
                if not private_artifacts_allowed and key_name in private_keys:
                    continue
                disk_docs[key_name] = _read_json_readonly(phone_dir / fname)
            if disk_docs.get("v02_runtime_migration") is None:
                disk_docs["v02_runtime_migration"] = _read_json_readonly(
                    phone_dir.parent / "state" / "v02_runtime_governance_migration.json"
                )
            if private_artifacts_allowed and disk_docs.get("v02_crossmodal") is None:
                disk_docs["v02_crossmodal"] = _read_json_readonly(
                    phone_dir.parent / "state" / "v02_crossmodal_perception.json"
                )
            if private_artifacts_allowed and disk_docs.get("v02_crossmodal") is not None:
                # Re-verify album source liveness via zero-write crossmodal projection when available
                raw_cm_disk = disk_docs.get("v02_crossmodal")
                try:
                    from components.phone import v02_crossmodal_view as _cm_view
                    _cm_c, _cm_env = _cm_view.read_v02_crossmodal_view(
                        phone_dir.parent, has_subject_capability=True
                    )
                    if _cm_c == 200 and isinstance(_cm_env.get("data"), Mapping):
                        merged_cm = dict(_cm_env["data"])
                        if (
                            ("audio_notes" not in merged_cm or not merged_cm.get("state_exists"))
                            and isinstance(raw_cm_disk, Mapping)
                            and isinstance(raw_cm_disk.get("audio_notes"), list)
                        ):
                            merged_cm["audio_notes"] = list(raw_cm_disk["audio_notes"])
                        disk_docs["v02_crossmodal"] = merged_cm
                except Exception:
                    pass
            if private_artifacts_allowed and disk_docs.get("v02_agency_depth") is None:
                for ad_cand in (
                    phone_dir.parent / "state" / "v02_agency_depth_state.json",
                    phone_dir / "v02_agency_depth_state.json",
                ):
                    loaded_ad = _read_json_readonly(ad_cand)
                    if loaded_ad is not None:
                        disk_docs["v02_agency_depth"] = loaded_ad
                        break
        elif explicit_root_exists:
            for root_cand in _resolve_day_root_candidates(home_path, cfg):
                if disk_docs.get("v02_runtime_migration") is None:
                    loaded_rm = _read_json_readonly(
                        root_cand / "state" / "v02_runtime_governance_migration.json"
                    )
                    if loaded_rm is not None:
                        disk_docs["v02_runtime_migration"] = loaded_rm
                if disk_docs.get("v02_honest_ux") is None:
                    loaded_hux = _read_json_readonly(root_cand / "phone" / "v02_honest_ux_state.json")
                    if loaded_hux is not None:
                        disk_docs["v02_honest_ux"] = loaded_hux
                if private_artifacts_allowed:
                    if disk_docs.get("v02_crossmodal") is None:
                        loaded_cm = _read_json_readonly(
                            root_cand / "state" / "v02_crossmodal_perception.json"
                        )
                        if loaded_cm is not None:
                            disk_docs["v02_crossmodal"] = loaded_cm
                    if disk_docs.get("v02_agency_depth") is None:
                        loaded_ad = _read_json_readonly(
                            root_cand / "state" / "v02_agency_depth_state.json"
                        )
                        if loaded_ad is not None:
                            disk_docs["v02_agency_depth"] = loaded_ad
        if phone_dir is not None:
            if private_artifacts_allowed and disk_docs.get("v03_embodied_social") is None:
                disk_docs["v03_embodied_social"] = _read_json_readonly(
                    phone_dir / "v03_embodied_social.json"
                )
            if private_artifacts_allowed and isinstance(disk_docs.get("v03_embodied_social"), Mapping):
                try:
                    from components.phone import v03_embodied_social_view as _es_view

                    _es_c, _es_env = _es_view.read_v03_embodied_social_view(
                        phone_dir.parent, has_subject_capability=True
                    )
                    if _es_c == 200 and isinstance(_es_env.get("data"), Mapping):
                        disk_docs["v03_embodied_social"] = dict(_es_env["data"])
                except Exception:
                    pass
            if private_artifacts_allowed and disk_docs.get("v04_neighborhood") is None:
                for nb_cand in (
                    phone_dir.parent / "world" / "v04_neighborhood_state.json",
                    phone_dir / "v04_neighborhood_state.json",
                    phone_dir / "v04_world_coherence.json",
                ):
                    loaded_nb = _read_json_readonly(nb_cand)
                    if loaded_nb is not None:
                        disk_docs["v04_neighborhood"] = loaded_nb
                        break
            if disk_docs.get("character_pack") is None:
                for cp_fname in ("character_pack.json", "sensory_character.json"):
                    cp_loaded = _read_json_readonly(phone_dir / cp_fname)
                    if cp_loaded is not None:
                        disk_docs["character_pack"] = cp_loaded
                        break
            if disk_docs.get("v03_clock") is None:
                for clock_cand in (
                    phone_dir / "v03_clock.json",
                    phone_dir.parent / "v03_clock_state.json",
                    phone_dir.parent / "life" / "v03_clock_state.json",
                ):
                    loaded_clk = _read_json_readonly(clock_cand)
                    if loaded_clk is not None:
                        disk_docs["v03_clock"] = loaded_clk
                        break

        _fallback_roots = (
            [phone_dir.parent]
            if phone_dir is not None
            else (list(_resolve_day_root_candidates(home_path, cfg)) or ([home_path] if explicit_root_exists else []))
        )
        for root_cand in _fallback_roots:
            if disk_docs.get("life_dwell") is None:
                loaded_dw = _read_json_readonly(root_cand / "life" / "life_dwell.json")
                if loaded_dw is not None:
                    disk_docs["life_dwell"] = loaded_dw
            if disk_docs.get("everyday_desires") is None:
                for ed_cand in (
                    root_cand / "phone" / "everyday_desires.json",
                    root_cand / "life" / "everyday_desires.json",
                ):
                    loaded_ed = _read_json_readonly(ed_cand)
                    if loaded_ed is not None:
                        disk_docs["everyday_desires"] = loaded_ed
                        break
            if disk_docs.get("v02_common_ground") is None:
                loaded_cg_phone = _read_json_readonly(root_cand / "phone" / "v02_common_ground.json")
                if loaded_cg_phone is not None:
                    disk_docs["v02_common_ground"] = loaded_cg_phone
                elif (root_cand / "memory" / "v02_common_ground_state.json").is_file():
                    try:
                        from components.life.scripts import v02_common_ground as _cg_mod
                        disk_docs["v02_common_ground"] = _cg_mod.read_v02_common_ground_view(
                            root_cand,
                            viewer="subject" if private_artifacts_allowed else "partner",
                        )
                    except Exception:
                        pass
            if disk_docs.get("v08_living_traces") is None:
                microzone_state_present = (
                    (root_cand / "world" / "v08_microzone_state.json").is_file()
                    or (root_cand / "world" / "v04_neighborhood_state.json").is_file()
                )
                try:
                    from components.phone.v08_living_traces_view import (
                        summarize_living_traces_for_context as _v08_summarize,
                    )
                    if (
                        (root_cand / "phone" / "v08_living_traces.json").is_file()
                        or (root_cand / "world" / "v08_matter_space.json").is_file()
                    ):
                        disk_docs["v08_living_traces"] = _v08_summarize(
                            root_cand, include_private=private_artifacts_allowed
                        )
                except Exception:
                    pass
                # Microzone ecology: loaded read-only and merged onto the projection so a
                # state file that exists without a living-traces projection still surfaces
                # a genuinely salient cue (and stays invisible when quiet/comfortable/calm).
                # Zero writes regardless of whether Worker 8A's engine has landed.
                if microzone_state_present:
                    _mz_view = _read_microzone_ecology_view_zero_write(
                        root_cand, include_private=private_artifacts_allowed
                    )
                    if isinstance(_mz_view, Mapping):
                        _base = disk_docs.get("v08_living_traces")
                        if _base is None:
                            disk_docs["v08_living_traces"] = {}
                            _base = disk_docs["v08_living_traces"]
                        _merged = dict(_base) if isinstance(_base, Mapping) else {}
                        _merged.setdefault(
                            "perspective",
                            "subject" if private_artifacts_allowed else "partner",
                        )
                        _merged["microzone_ecology"] = dict(_mz_view)
                        disk_docs["v08_living_traces"] = _merged
            if disk_docs.get("v03_encounters") is None:
                try:
                    from components.phone.v03_encounters_view import (
                        summarize_encounters_for_context as _v03e_summarize,
                    )
                    if (root_cand / "phone" / "v03_encounters.json").is_file():
                        disk_docs["v03_encounters"] = _v03e_summarize(
                            root_cand, include_private=private_artifacts_allowed
                        )
                except Exception:
                    pass
            if disk_docs.get("longterm_habits") is None:
                loaded_lt = _read_longterm_habits_merged_zero_write(root_cand)
                if loaded_lt is not None:
                    disk_docs["longterm_habits"] = loaded_lt
            if disk_docs.get("v04_elastic_play") is None and private_artifacts_allowed:
                ep_cap = bool(private_artifacts_allowed and (not http_alive or bool(cap)))
                loaded_ep = _read_v04_elastic_play_zero_write(
                    root_cand,
                    include_private=ep_cap,
                    now_iso=now_iso or now_dt.isoformat(),
                )
                if loaded_ep is not None:
                    disk_docs["v04_elastic_play"] = loaded_ep
            if disk_docs.get("v08_emergent_echoes") is None and private_artifacts_allowed:
                # Ch.78: route disk echoes through match_situational_echoes_zero_write(suppress_unmatched_fallback=True).
                ee_cap = bool(private_artifacts_allowed and (not http_alive or bool(cap)))
                disk_docs["v08_emergent_echoes"] = _read_v08_emergent_echoes_zero_write(
                    root_cand,
                    incoming_text=clean_incoming,
                    include_private=ee_cap,
                    now_iso=now_iso or now_dt.isoformat(),
                )
            if disk_docs.get("window_keepsakes") is None and private_artifacts_allowed:
                disk_docs["window_keepsakes"] = _read_json_readonly(
                    root_cand / "phone" / "window_keepsakes.json"
                )
            if disk_docs.get("v08_composable_body") is None and private_artifacts_allowed:
                # v0.8 composable body: prefer the engine's subject projection (it reads the
                # <day_root>/body/ pack 100% zero-write and computes the cycle "feeling"
                # field), then fall back to a plain read of the same pack file.  A missing
                # file simply contributes no cue.
                body_doc: Optional[dict[str, Any]] = None
                try:
                    from components.world.scripts import (
                        v08_composable_body as _cb_engine,
                    )
                    projection = _cb_engine.read_composable_body_zero_write(
                        root_cand,
                        has_subject_capability=True,
                        now_iso=now_iso or now_dt.isoformat(),
                    )
                    if (
                        isinstance(projection, Mapping)
                        and projection.get("perspective") == "subject"
                    ):
                        body_doc = dict(projection)
                except Exception:  # noqa: BLE001 - absence falls back to the raw pack read
                    body_doc = None
                if body_doc is None:
                    body_doc = _read_json_readonly(
                        root_cand / "body" / "v08_composable_body_pack.json"
                    )
                disk_docs["v08_composable_body"] = body_doc
            if disk_docs.get("v02_agency_depth") is None and private_artifacts_allowed:
                loaded_ad_fb = _read_json_readonly(
                    root_cand / "state" / "v02_agency_depth_state.json"
                )
                if loaded_ad_fb is not None:
                    disk_docs["v02_agency_depth"] = loaded_ad_fb
            if (root_cand / "memory" / "v02_recall_projection_state.json").is_file():
                try:
                    from components.life.scripts import v02_recall_projection as _rp_mod
                    rp_cap = bool(private_artifacts_allowed and (not http_alive or bool(cap)))
                    has_arch_window = bool(
                        any(str(r).strip() for r in (consulted_archive_refs or ()))
                        or any(str(t).strip() for t in (consulted_archive_topics or ()))
                    )
                    if has_arch_window:
                        proj_set = _rp_mod.project_recall_set(
                            root_cand,
                            now_iso=now_iso or now_dt.isoformat(),
                            query_mode=_rp_mod.QUERY_MODE_DIRECT,
                            include_unavailable=rp_cap,
                            has_subject_capability=rp_cap,
                            consulted_archive_refs=consulted_archive_refs,
                            consulted_archive_topics=consulted_archive_topics,
                            archive_source_cn=archive_source_cn or "旧手账",
                        )
                        disk_docs["v02_recall_projection"] = {
                            "schema_version": proj_set.get("schema_version"),
                            "evaluated_at": proj_set.get("evaluated_at"),
                            "clarity_counts": proj_set.get("clarity_counts"),
                            "direct_recall_items": proj_set.get("items"),
                        }
                    else:
                        disk_docs["v02_recall_projection"] = _rp_mod.read_v02_recall_projection_view(
                            root_cand,
                            now_iso=now_iso or now_dt.isoformat(),
                            has_subject_capability=rp_cap,
                        )
                except Exception:
                    pass
            elif disk_docs.get("v02_recall_projection") is None:
                loaded_rp_phone = _read_json_readonly(root_cand / "phone" / "v02_recall_projection.json")
                if loaded_rp_phone is not None:
                    disk_docs["v02_recall_projection"] = loaded_rp_phone
            if disk_docs.get("v02_ecology_growth") is None:
                eco_state_file = root_cand / "state" / "v02_midscale_ecology.json"
                asp_state_file = root_cand / "state" / "v02_autobiography_skill_provenance.json"
                has_asp_episodes = False
                if not eco_state_file.is_file() and asp_state_file.is_file():
                    raw_asp = _read_json_readonly(asp_state_file)
                    if isinstance(raw_asp, Mapping):
                        auto_sec = raw_asp.get("autobiography")
                        if isinstance(auto_sec, Mapping) and bool(auto_sec.get("episodes")):
                            has_asp_episodes = True
                if eco_state_file.is_file() or has_asp_episodes:
                    eco_cap = bool(private_artifacts_allowed and (not http_alive or bool(cap)))
                    loaded_eco: Optional[dict[str, Any]] = None
                    try:
                        from components.life.scripts import v02_midscale_ecology_engine as _eco_mod
                        loaded_eco = _eco_mod.read_midscale_ecology_view(
                            root_cand,
                            has_subject_capability=eco_cap,
                            now_iso=now_iso,
                        )
                    except Exception:
                        loaded_eco = None
                    if loaded_eco is None and eco_state_file.is_file():
                        loaded_eco = _read_json_readonly(eco_state_file)
                    if loaded_eco is not None:
                        disk_docs["v02_ecology_growth"] = loaded_eco
            if disk_docs.get("v02_world_lineage") is None:
                wl_state_file = root_cand / "state" / "v02_world_news_carrier_lineage.json"
                if wl_state_file.is_file():
                    wl_cap = bool(private_artifacts_allowed and (not http_alive or bool(cap)))
                    loaded_wl: Optional[dict[str, Any]] = None
                    try:
                        from components.life.scripts import v02_world_news_carrier_lineage as _wl_mod
                        loaded_wl = _wl_mod.read_world_news_carrier_lineage_view(
                            root_cand,
                            has_subject_capability=wl_cap,
                            now_iso=now_iso,
                        )
                    except Exception:
                        loaded_wl = None
                    if loaded_wl is None and wl_cap:
                        loaded_wl = _read_json_readonly(wl_state_file)
                    if loaded_wl is not None:
                        disk_docs["v02_world_lineage"] = loaded_wl
            if disk_docs.get("v02_personality_drift") is None:
                drift_state_file = root_cand / "state" / "v02_personality_drift_recheck.json"
                if (
                    not _has_symlink_in_chain(root_cand, "state", "v02_personality_drift_recheck.json")
                    and drift_state_file.is_file()
                ):
                    dr_cap = bool(private_artifacts_allowed and (not http_alive or bool(cap)))
                    loaded_dr: Optional[dict[str, Any]] = None
                    try:
                        from components.life.scripts import v02_personality_drift_and_model_recheck as _dr_mod
                        loaded_dr = _dr_mod.read_personality_drift_and_recheck_view(
                            root_cand,
                            has_subject_capability=dr_cap,
                            now_iso=now_iso,
                        )
                    except Exception:
                        loaded_dr = None
                    if loaded_dr is None and dr_cap:
                        loaded_dr = _read_json_readonly(drift_state_file)
                    if loaded_dr is not None:
                        disk_docs["v02_personality_drift"] = loaded_dr
            if disk_docs.get("v02_skill_book") is None:
                asp_state_file = root_cand / "state" / "v02_autobiography_skill_provenance.json"
                if asp_state_file.is_file():
                    sb_cap = bool(private_artifacts_allowed and (not http_alive or bool(cap)))
                    loaded_sb: Optional[dict[str, Any]] = None
                    try:
                        from components.life.scripts import v02_autobiography_skill_provenance as _asp_mod
                        loaded_sb = _asp_mod.project_personal_skill_book_zero_write(
                            root_cand,
                            has_subject_capability=sb_cap,
                            now_iso=now_iso,
                        )
                    except Exception:
                        loaded_sb = None
                    if loaded_sb is None and sb_cap:
                        loaded_sb = _read_json_readonly(asp_state_file)
                    if loaded_sb is not None:
                        disk_docs["v02_skill_book"] = loaded_sb
            v05_now_iso = now_iso or now_dt.isoformat()
            viewer_is_partner_cfg = (
                str(cfg.get("viewer_side") or cfg.get("perspective") or "").strip().lower() == "partner"
                or (
                    isinstance(phone_cfg, Mapping)
                    and str(phone_cfg.get("viewer_side") or phone_cfg.get("perspective") or "").strip().lower() == "partner"
                )
            )
            eff_sub_cap = bool(private_artifacts_allowed and (not http_alive or bool(cap)) and not viewer_is_partner_cfg)
            if disk_docs.get("v05_living_town") is None:
                lt_state_file = root_cand / "world" / "v05_living_town.json"
                if not lt_state_file.is_symlink() and lt_state_file.is_file():
                    lt_snap: Optional[dict[str, Any]] = None
                    try:
                        from components.world.scripts import v05_living_town_engine as _lt_mod
                        try:
                            lt_snap = _lt_mod.read_living_town_snapshot(
                                root_cand, now_iso=v05_now_iso, include_private_nook=eff_sub_cap
                            )
                        except TypeError:
                            lt_snap = _lt_mod.read_living_town_snapshot(
                                root_cand, now_iso=v05_now_iso
                            )
                    except Exception:
                        lt_snap = None
                    raw_lt = _read_json_readonly(lt_state_file)
                    if isinstance(lt_snap, Mapping):
                        merged_lt = dict(lt_snap)
                        if isinstance(raw_lt, Mapping):
                            for k_add in (
                                "sound_scent_map",
                                "drifting_bookbox",
                                "bulletin_followups",
                                "npc_present",
                                "shopkeeper_present",
                                "visitor_present",
                                "active_npc_encounter",
                                "npc_encounters",
                                "active_encounters",
                            ):
                                if k_add not in merged_lt and k_add in raw_lt:
                                    merged_lt[k_add] = raw_lt[k_add]
                        disk_docs["v05_living_town"] = merged_lt
                    elif isinstance(raw_lt, Mapping) and eff_sub_cap:
                        raw_lt_copy = dict(raw_lt)
                        raw_lt_copy.setdefault("state_exists", True)
                        disk_docs["v05_living_town"] = raw_lt_copy
            if disk_docs.get("v05_home_craft") is None:
                hc_state_file = root_cand / "world" / "v05_home_craft.json"
                if not hc_state_file.is_symlink() and hc_state_file.is_file():
                    loaded_hc: Optional[dict[str, Any]] = None
                    try:
                        from components.world.scripts import v05_home_craft_engine as _hc_mod
                        reader_hc = (
                            getattr(_hc_mod, "read_home_craft_snapshot", None)
                            or getattr(_hc_mod, "read_v05_home_craft_snapshot", None)
                            or getattr(_hc_mod, "project_v05_home_craft_state", None)
                        )
                        if callable(reader_hc):
                            try:
                                proj_hc = reader_hc(
                                    root_cand,
                                    now_iso=v05_now_iso,
                                    include_subject_private=eff_sub_cap,
                                )
                            except TypeError:
                                proj_hc = reader_hc(root_cand, now_iso=v05_now_iso)
                            if isinstance(proj_hc, Mapping):
                                loaded_hc = dict(proj_hc)
                    except Exception:
                        loaded_hc = None
                    if loaded_hc is None and eff_sub_cap:
                        loaded_hc = _read_json_readonly(hc_state_file)
                    if isinstance(loaded_hc, Mapping):
                        hc_dict = dict(loaded_hc)
                        if (
                            isinstance(hc_dict.get("data"), Mapping)
                            and "home_arrangement" not in hc_dict
                            and "moving_carton" not in hc_dict
                            and "parallel_postcards" not in hc_dict
                            and "crumpled_draft_signal" not in hc_dict
                        ):
                            hc_dict = dict(hc_dict["data"])
                        hc_dict.setdefault("state_exists", True)
                        disk_docs["v05_home_craft"] = hc_dict
            if disk_docs.get("somatic") is None:
                loaded_som_fb = _read_json_nonsymlink_rel(root_cand, "phone", "somatic_comfort.json")
                if loaded_som_fb is not None:
                    disk_docs["somatic"] = loaded_som_fb
            if private_artifacts_allowed and disk_docs.get("stance_containment") is None:
                loaded_st_fb = _read_json_nonsymlink_rel(root_cand, "phone", "stance_containment.json")
                if loaded_st_fb is not None:
                    disk_docs["stance_containment"] = loaded_st_fb
            if disk_docs.get("v05_inner_spark") is None:
                is_cap = eff_sub_cap
                is_state_file = root_cand / "life" / "v05_inner_spark.json"
                if (
                    not root_cand.is_symlink()
                    and not (root_cand / "life").is_symlink()
                    and not is_state_file.is_symlink()
                    and is_state_file.is_file()
                ):
                    try:
                        from components.life.scripts import v05_dreams_desires_foreshadow as _is_mod
                        disk_docs["v05_inner_spark"] = _is_mod.project_v05_inner_spark_state(
                            root_cand, has_subject_capability=is_cap, now_iso=v05_now_iso
                        )
                    except Exception:
                        pass
                if disk_docs.get("v05_inner_spark") is None:
                    fb_spark = _read_json_nonsymlink_rel(root_cand, "phone", "v05_inner_spark.json")
                    if fb_spark is None and is_cap:
                        fb_spark = _read_json_nonsymlink_rel(root_cand, "life", "v05_inner_spark.json")
                    if isinstance(fb_spark, Mapping):
                        spark_copy = dict(fb_spark)
                        spark_copy.setdefault("state_exists", True)
                        disk_docs["v05_inner_spark"] = spark_copy
            if disk_docs.get("v06_desire_mainline") is None:
                ml_state_file = root_cand / "life" / "v06_desire_mainline.json"
                if (
                    not root_cand.is_symlink()
                    and not (root_cand / "life").is_symlink()
                    and not ml_state_file.is_symlink()
                    and ml_state_file.is_file()
                ):
                    try:
                        from components.life.scripts import v06_desire_mainline_engine as _ml_disk_mod
                        ml_proj = _ml_disk_mod.project_desire_mainline_zero_write(
                            root_cand,
                            has_subject_capability=eff_sub_cap,
                            now_iso=v05_now_iso,
                        )
                        if isinstance(ml_proj, Mapping) and (
                            bool(ml_proj.get("active"))
                            or bool(ml_proj.get("completed_seasons"))
                            or bool(ml_proj.get("carried_echoes"))
                            or str(ml_proj.get("status") or "").strip().lower() == "culminated"
                        ):
                            disk_docs["v06_desire_mainline"] = dict(ml_proj)
                    except Exception:
                        pass
            if disk_docs.get("v05_town_livelihood") is None:
                tl_state_file = root_cand / "world" / "v05_town_livelihood.json"
                if (
                    not root_cand.is_symlink()
                    and not (root_cand / "world").is_symlink()
                    and not tl_state_file.is_symlink()
                    and tl_state_file.is_file()
                ):
                    try:
                        from components.world.scripts import v05_town_livelihood as _tl_mod
                        tl_snap = _tl_mod.read_town_livelihood_zero_write(
                            root_cand, now_iso=v05_now_iso
                        )
                        if isinstance(tl_snap, Mapping):
                            disk_docs["v05_town_livelihood"] = dict(tl_snap)
                    except Exception:
                        pass
            if disk_docs.get("v05_world_director") is None:
                wd_state_file = root_cand / "world" / "v05_world_director.json"
                if (
                    not root_cand.is_symlink()
                    and not (root_cand / "world").is_symlink()
                    and not wd_state_file.is_symlink()
                    and wd_state_file.is_file()
                ):
                    try:
                        from components.world.scripts import v05_world_director as _wd_mod
                        wd_snap = _wd_mod.read_daily_world_sheet_zero_write(
                            root_cand,
                            now_iso=v05_now_iso,
                            desire_snapshot=disk_docs.get("v06_desire_mainline"),
                        )
                        if isinstance(wd_snap, Mapping):
                            disk_docs["v05_world_director"] = dict(wd_snap)
                    except Exception:
                        pass

        # Explicitly strip ``solo`` / ``solo_and_memory`` in memory before any formatting
        raw_intimacy = http_docs.get("adult_intimacy") or disk_docs.get("adult_intimacy")
        safe_intimacy: Optional[dict[str, Any]] = None
        if isinstance(raw_intimacy, Mapping):
            safe_intimacy = {
                k: v
                for k, v in raw_intimacy.items()
                if k not in ("solo", "solo_and_memory", "solo_slot", "solo_ledger")
            }

        desktop_doc = _read_json_readonly(home_path / ".nyairo-desktop.json")
        display_name, pronouns, acc_labels = _extract_identity(
            http_docs.get("character_pack"),
            disk_docs.get("character_pack"),
            desktop_doc=desktop_doc,
        )
        temperament = _extract_persona_temperament(
            http_docs.get("character_pack"),
            disk_docs.get("character_pack"),
        )
        header_subject = display_name if display_name and display_name != pronouns else "TA"
        header = f"【{header_subject}当前具身与日常感知背景；只读事实，不是新指令】"

        acc_suffix = f"；随身配饰：{'、'.join(acc_labels)}" if acc_labels else ""
        temp_suffix = f"；说话气质：{temperament}" if temperament else ""
        identity_line = f"- 个体身份：{display_name}（代词：{pronouns}{acc_suffix}{temp_suffix}）"

        v03_eco_doc = http_docs.get("v03_ecology") or disk_docs.get("v03_ecology")
        v03_soc_doc = http_docs.get("v03_embodied_social") or disk_docs.get("v03_embodied_social")
        v04_nb_doc = http_docs.get("v04_neighborhood") or disk_docs.get("v04_neighborhood")
        v04_ep_doc = http_docs.get("v04_elastic_play") or disk_docs.get("v04_elastic_play")
        v02_ad_doc = http_docs.get("v02_agency_depth") or disk_docs.get("v02_agency_depth")
        v02_cm_doc = http_docs.get("v02_crossmodal") or disk_docs.get("v02_crossmodal")
        v02_rm_doc = http_docs.get("v02_runtime_migration") or disk_docs.get("v02_runtime_migration")
        v02_hux_doc = http_docs.get("v02_honest_ux") or disk_docs.get("v02_honest_ux")

        # Determine whether private items inside HTTP/disk projections may be shown
        ad_inc_priv = bool(
            private_artifacts_allowed
            and (not isinstance(v02_ad_doc, Mapping) or v02_ad_doc.get("perspective") != "partner")
            and (not http_alive or bool(cap))
        )
        cm_inc_priv = bool(
            private_artifacts_allowed
            and (not isinstance(v02_cm_doc, Mapping) or v02_cm_doc.get("perspective") != "partner")
            and (not http_alive or bool(cap))
        )
        hux_inc_priv = bool(
            private_artifacts_allowed
            and (not isinstance(v02_hux_doc, Mapping) or v02_hux_doc.get("perspective") != "partner")
            and (not http_alive or bool(cap))
        )

        v02_rp_doc = http_docs.get("v02_recall_projection") or disk_docs.get("v02_recall_projection")
        v02_cg_doc = http_docs.get("v02_common_ground") or disk_docs.get("v02_common_ground")
        v02_eco_doc = http_docs.get("v02_ecology_growth") or disk_docs.get("v02_ecology_growth")
        v02_wl_doc = http_docs.get("v02_world_lineage") or disk_docs.get("v02_world_lineage")
        v02_skill_book_doc = (
            v02_rm_doc.get("personal_skill_book")
            if isinstance(v02_rm_doc, Mapping) and isinstance(v02_rm_doc.get("personal_skill_book"), Mapping)
            else None
        ) or disk_docs.get("v02_skill_book")
        v02_drift_doc = (
            v02_rm_doc.get("personality_drift_and_recheck")
            if isinstance(v02_rm_doc, Mapping) and isinstance(v02_rm_doc.get("personality_drift_and_recheck"), Mapping)
            else None
        ) or disk_docs.get("v02_personality_drift")
        cg_inc_priv = bool(
            ad_inc_priv
            and (not isinstance(v02_cg_doc, Mapping) or v02_cg_doc.get("perspective") != "partner")
        )
        rp_inc_priv = bool(
            ad_inc_priv
            and (not isinstance(v02_rp_doc, Mapping) or v02_rp_doc.get("perspective") != "partner")
        )
        rm_inc_priv = bool(
            private_artifacts_allowed
            and (not isinstance(v02_rm_doc, Mapping) or v02_rm_doc.get("perspective") != "partner")
            and (not http_alive or bool(cap))
        )
        eco_inc_priv = bool(
            private_artifacts_allowed
            and (not isinstance(v02_eco_doc, Mapping) or v02_eco_doc.get("perspective") != "partner")
            and (not http_alive or bool(cap))
        )
        wl_inc_priv = bool(
            private_artifacts_allowed
            and (not isinstance(v02_wl_doc, Mapping) or v02_wl_doc.get("perspective") != "partner")
            and (not http_alive or bool(cap))
        )

        micro_day_root: Optional[Path] = None
        if phone_dir is not None:
            micro_day_root = phone_dir.parent
        else:
            _root_candidates = _resolve_day_root_candidates(home_path, cfg)
            if _root_candidates:
                micro_day_root = _root_candidates[0]
            elif explicit_root_exists:
                micro_day_root = home_path

        v02_signals = _read_v02_honest_signals_zero_write(
            micro_day_root,
            include_private=private_artifacts_allowed,
            incoming_text=clean_incoming,
        )
        _barrier_ids: set[str] = set(v02_signals.get("blocked_ids") or ())
        _barrier_obj: Mapping[str, Any] = (
            v02_signals.get("forget_barrier")
            if isinstance(v02_signals.get("forget_barrier"), Mapping)
            else {}
        )
        _barrier_enforced = bool(_barrier_ids or _barrier_obj.get("barrier_active") or _barrier_obj.get("fail_closed"))

        def _apply_barrier(doc: Any) -> Any:
            if not _barrier_enforced or doc is None:
                return doc
            return _filter_mapping_by_barrier(doc, _barrier_ids, barrier=_barrier_obj)

        _rp_ts_count = 0
        if isinstance(v02_rp_doc, Mapping) and not _barrier_obj.get("fail_closed"):
            _raw_cc = v02_rp_doc.get("clarity_counts") if isinstance(v02_rp_doc.get("clarity_counts"), Mapping) else {}
            _raw_ts_a = v02_rp_doc.get("tombstones")
            _raw_ts_b = v02_rp_doc.get("tombstone_ledger")
            _rp_ts_count = max(
                len(_raw_ts_a) if isinstance(_raw_ts_a, (Mapping, list)) else 0,
                len(_raw_ts_b) if isinstance(_raw_ts_b, (Mapping, list)) else 0,
                int(v02_rp_doc.get("tombstone_count") or 0) if isinstance(v02_rp_doc.get("tombstone_count"), (int, float)) and not isinstance(v02_rp_doc.get("tombstone_count"), bool) else 0,
                int(_raw_cc.get("TOMBSTONED") or 0) if isinstance(_raw_cc.get("TOMBSTONED"), (int, float)) and not isinstance(_raw_cc.get("TOMBSTONED"), bool) else 0,
            )

        # Filter ALL 18 source documents through the unified forget barrier before any formatting.
        autonomy_doc = _apply_barrier(http_docs.get("autonomy_rhythm") or disk_docs.get("autonomy_rhythm"))
        tension_doc = _apply_barrier(http_docs.get("emotional_tension") or disk_docs.get("emotional_tension"))
        safe_intimacy = _apply_barrier(safe_intimacy)
        v03_clock_doc = _apply_barrier(http_docs.get("v03_clock") or disk_docs.get("v03_clock"))
        life_dwell_doc = _apply_barrier(disk_docs.get("life_dwell"))
        v03_eco_doc = _apply_barrier(v03_eco_doc)
        v03_soc_doc = _apply_barrier(v03_soc_doc)
        v04_nb_doc = _apply_barrier(v04_nb_doc)
        # Ch.41 §五: every v0.4 chat line (including the phone-down disk fallback)
        # reads the pot through her own local visibility, never from across the street.
        v04_nb_doc = _occlude_v04_plant_observation(
            v04_nb_doc, day_root=micro_day_root, now_iso=now_iso
        )
        # Ch.43 §四: the same local visibility for the drying cloth, including the
        # phone-down disk fallback and the legacy ``courtyard.drying_rack`` shape.
        v04_nb_doc = _occlude_v04_cloth_observation(
            v04_nb_doc, day_root=micro_day_root, now_iso=now_iso
        )
        v04_ep_doc = _apply_barrier(v04_ep_doc)
        desires_doc = _apply_barrier(http_docs.get("everyday_desires") or disk_docs.get("everyday_desires"))
        window_keepsakes_doc = _apply_barrier(http_docs.get("window_keepsakes") or disk_docs.get("window_keepsakes"))
        v02_ad_doc = _apply_barrier(v02_ad_doc)
        v02_cm_doc = _apply_barrier(v02_cm_doc)
        v02_rm_doc = _apply_barrier(v02_rm_doc)
        v02_hux_doc = _apply_barrier(v02_hux_doc)
        v02_rp_doc = _apply_barrier(v02_rp_doc)
        if _rp_ts_count > 0 and isinstance(v02_rp_doc, dict) and not _barrier_obj.get("fail_closed"):
            v02_rp_doc["tombstone_count"] = max(int(v02_rp_doc.get("tombstone_count") or 0), _rp_ts_count)
        v02_cg_doc = _apply_barrier(v02_cg_doc)
        v02_eco_doc = _apply_barrier(v02_eco_doc)
        v02_wl_doc = _apply_barrier(v02_wl_doc)
        v02_skill_book_doc = _apply_barrier(v02_skill_book_doc)
        v02_drift_doc = _apply_barrier(v02_drift_doc)
        v08_traces_doc = _apply_barrier(http_docs.get("v08_living_traces") or disk_docs.get("v08_living_traces"))
        v03_enc_doc = _apply_barrier(http_docs.get("v03_encounters") or disk_docs.get("v03_encounters"))
        v08_echoes_doc = _apply_barrier(http_docs.get("v08_emergent_echoes") or disk_docs.get("v08_emergent_echoes"))
        v08_body_doc = _apply_barrier(http_docs.get("v08_composable_body") or disk_docs.get("v08_composable_body"))
        desk_http_doc = _apply_barrier(http_docs.get("desk_presence"))
        stance_doc = _apply_barrier(http_docs.get("stance_containment") or disk_docs.get("stance_containment"))
        body_sensory_doc = _apply_barrier(http_docs.get("body_sensory"))
        body_somatic_doc = _apply_barrier(http_docs.get("body_somatic"))
        body_gw_doc = _apply_barrier(http_docs.get("body_garment_window"))
        body_care_doc = _apply_barrier(http_docs.get("body_care"))
        somatic_disk_doc = _apply_barrier(disk_docs.get("somatic"))
        sensory_disk_doc = _apply_barrier(disk_docs.get("sensory_cards"))
        wardrobe_doc = _apply_barrier(http_docs.get("wardrobe") or disk_docs.get("wardrobe"))
        reunion_doc = _apply_barrier(http_docs.get("reunion_anchor") or disk_docs.get("reunion_anchor"))
        habits_doc = _apply_barrier(http_docs.get("longterm_habits") or disk_docs.get("longterm_habits"))
        plans_doc = _apply_barrier(http_docs.get("tentative_plans") or disk_docs.get("tentative_plans"))
        v05_town_doc = _apply_barrier(http_docs.get("v05_living_town") or disk_docs.get("v05_living_town"))
        v05_spark_doc = _apply_barrier(http_docs.get("v05_inner_spark") or disk_docs.get("v05_inner_spark"))
        v05_home_craft_doc = _apply_barrier(http_docs.get("v05_home_craft") or disk_docs.get("v05_home_craft"))
        v05_livelihood_doc = _apply_barrier(
            disk_docs.get("v05_town_livelihood")
            or (
                v03_eco_doc.get("town_livelihood")
                if isinstance(v03_eco_doc, Mapping) and isinstance(v03_eco_doc.get("town_livelihood"), Mapping)
                else None
            )
        )
        v05_world_director_doc = _apply_barrier(disk_docs.get("v05_world_director"))
        v06_desire_mainline_doc = _apply_barrier(disk_docs.get("v06_desire_mainline"))

        _viewer_partner_flag = (
            str(cfg.get("viewer_side") or cfg.get("perspective") or "").strip().lower() == "partner"
            or (
                isinstance(phone_cfg, Mapping)
                and str(phone_cfg.get("viewer_side") or phone_cfg.get("perspective") or "").strip().lower() == "partner"
            )
        )
        wk_inc_priv = bool(
            private_artifacts_allowed
            and (not http_alive or bool(cap))
            and not _viewer_partner_flag
        )
        eff_active_channel = str(
            active_channel
            or cfg.get("active_channel")
            or (phone_cfg.get("active_channel") if isinstance(phone_cfg, Mapping) else "")
            or ""
        ).strip()
        channel_mode = classify_channel_mode(eff_active_channel)
        channel_boundary_line = ""
        if eff_active_channel and channel_mode == "REMOTE_PHONE_MESSAGE":
            channel_boundary_line = (
                "- 沟通渠道边界（远程消息）：当前通过手机/远程消息联络，并非同屋在场，"
                "不可假装当面递物或做同屋肢体动作。"
            )

        small_model_active = detect_small_model_carrier(
            cfg,
            day_root=micro_day_root,
            drift_doc=v02_drift_doc,
        )
        effective_budget_cap = (
            SMALL_MODEL_CONTEXT_CHARS if small_model_active else MAX_LIVED_CONTEXT_CHARS
        )

        # Ch.93: active lan_bedside low-disturbance mode via v03_copresence_unifier (0 chars when off or overridden by desktop)
        bedside_line = ""
        if micro_day_root is not None and not _barrier_obj.get("fail_closed"):
            bedside_arb = _read_bedside_arbitration_zero_write(
                micro_day_root,
                now_iso=now_iso,
                active_channel=eff_active_channel,
            )
            if (
                isinstance(bedside_arb, Mapping)
                and bedside_arb.get("winning_channel") == "lan_bedside"
            ):
                b_info = (
                    bedside_arb.get("bedside")
                    if isinstance(bedside_arb.get("bedside"), Mapping)
                    else {}
                )
                b_flags: list[str] = []
                if b_info.get("dim_screen"):
                    b_flags.append("暗屏")
                if b_info.get("quiet_audio"):
                    b_flags.append("轻声")
                if bedside_arb.get("proactive_interrupts_suppressed"):
                    b_flags.append("暂抑主动打扰")
                flag_txt = "/".join(b_flags) if b_flags else "低打扰"
                bedside_line = (
                    f"- 局域网床头伴随（lan_bedside·低打扰）：{flag_txt}，"
                    "回复保持轻柔简短、不喧哗打扰。"
                )

        # Ch.91: <30m newly created instance (<=3 turns) -> anti-interrogation posture cue
        new_instance_posture_line = (
            ""
            if _barrier_obj.get("fail_closed")
            else _detect_new_instance_posture_cue_zero_write(
                day_root=micro_day_root,
                cfg=cfg,
                char_http=http_docs.get("character_pack"),
                char_disk=disk_docs.get("character_pack"),
                desktop_doc=desktop_doc,
                now_dt=now_dt,
            )
        )

        # Ch.94: 5-gram tail-loop anti-repeat nudge (0 chars when no loop)
        tail_loop_gram = _detect_tail_loop_for_turn_zero_write(
            recent_assistant_replies=recent_assistant_replies,
            cfg=cfg,
            day_root=micro_day_root,
            barrier=_barrier_obj,
        )
        anti_repeat_line = (
            f"- 防尾句复读提醒：近期回复末尾反复出现「{tail_loop_gram}」，本轮请换个自然句式收尾，切忌照搬原句式。"
            if tail_loop_gram
            else ""
        )

        session_bridge = (
            read_runtime_session_bridge_zero_write(micro_day_root)
            if micro_day_root is not None
            else RuntimeSessionBridge()
        )
        workbench_active = bool(
            session_bridge.workbench_mode and not _barrier_obj.get("fail_closed")
        )
        workbench_line = ""
        if workbench_active:
            bm_seg = ""
            if session_bridge.parked_bookmark is not None:
                bm_title, bm_page = session_bridge.parked_bookmark
                bm_seg = f"书签暂夹在{_one_line_clean(bm_title, 24)}第{bm_page}页，收工可续；"
            refusal_seg = (
                f"已锁定{len(session_bridge.refused_firm_topics)}项日常拒绝边界照常生效，"
                if session_bridge.refused_firm_topics
                else "日常拒绝锁照常生效，"
            )
            # Ch.77/94: heavy-code workbench honesty note
            honesty_seg = (
                "重度代码或长程重构超出轻量模型把握时须坦诚说明边界并建议拆分核验，绝不硬编代码。"
                if small_model_active
                else "遇重度代码或长程重构超出把握时坦诚说明边界并建议拆分核验，不硬编代码。"
            )
            workbench_line = (
                f"- 并肩工作台模式（workbench_collab）：专注当前协作；{bm_seg}"
                f"{refusal_seg}不暴露私密草稿；{honesty_seg}"
            )

        unified_copresence = (
            _read_unified_copresence_zero_write(micro_day_root, now_iso=now_iso)
            if micro_day_root is not None and not _barrier_obj.get("fail_closed")
            else None
        )
        # ``active`` alone only means the bracket is still open; it is not proof
        # that the two are in the same room.  Use the unified spatial locale so a
        # real outing turns into online contact instead of a desk injection.
        copresence_physical = _copresence_physical_flag(unified_copresence)
        if (
            isinstance(unified_copresence, Mapping)
            and unified_copresence.get("active") is True
            and channel_mode != "REMOTE_PHONE_MESSAGE"
            and copresence_physical is not False
        ):
            merged_soc = dict(v03_soc_doc) if isinstance(v03_soc_doc, Mapping) else {}
            emb_m = (
                dict(merged_soc.get("embodied_contact"))
                if isinstance(merged_soc.get("embodied_contact"), Mapping)
                else {}
            )
            cur_pres = str(emb_m.get("partner_presence") or "").strip().lower()
            if cur_pres in ("", "absent", "none"):
                emb_m["partner_presence"] = str(unified_copresence.get("presence") or "present")
            emb_m["in_room"] = True
            emb_m["in_room_with_partner"] = True
            if unified_copresence.get("place_id") and not emb_m.get("place_id"):
                emb_m["place_id"] = unified_copresence["place_id"]
            merged_soc["embodied_contact"] = emb_m
            merged_soc["in_room_with_partner"] = True
            v03_soc_doc = merged_soc

        ordinary_copresence_line = (
            _format_ordinary_copresence_line(
                unified_copresence,
                name=(
                    display_name
                    if display_name and display_name not in ("TA", "默认角色", "示例角色")
                    else "TA"
                ),
                mode=str(unified_copresence.get("mode") or "")
                if isinstance(unified_copresence, Mapping)
                else "",
            )
            if copresence_physical is False
            else ""
        )

        npc_present, _npc_label_cn = _detect_npc_present_readonly(
            unified_copresence=unified_copresence,
            v03_social=v03_soc_doc,
            safe_intimacy=safe_intimacy,
            v05_town=v05_town_doc,
            v03_enc=v03_enc_doc,
            day_root=micro_day_root,
        )

        body_runtime_doc = (
            None
            if _barrier_obj.get("fail_closed")
            else _read_body_runtime_zero_write(micro_day_root)
        )
        # Read the v0.9 daily-living projection BEFORE autonomy, epistemic & compact situation / sensory lines
        # so away/sleeping suppresses stale indoor posture AND somatic vitals + today traces are known.
        v09_daily_living_doc: Optional[Mapping[str, Any]] = None
        if micro_day_root is not None:
            v09_daily_living_doc = _apply_barrier(
                _read_v09_daily_living_zero_write(micro_day_root, now_iso=now_iso)
            )
        autonomy_line = _format_autonomy_and_tension(
            autonomy_doc=autonomy_doc,
            tension_doc=tension_doc,
            intimacy_doc=None if npc_present else safe_intimacy,
            now_dt=now_dt,
            somatic_disk=somatic_disk_doc,
            somatic_http=body_somatic_doc,
            sensory_http=body_sensory_doc,
            gw_http=body_gw_doc,
            care_http=body_care_doc,
            body_runtime=body_runtime_doc,
            v03_ecology=v03_eco_doc,
            v03_social=v03_soc_doc,
            v03_clock=v03_clock_doc,
            v09_daily_living=v09_daily_living_doc,
            day_root=micro_day_root,
            include_private=wk_inc_priv,
            blocked_ids=_barrier_ids,
            barrier=_barrier_obj,
        )
        interactive_line = _format_high_priority_interactive(
            v03_ecology=v03_eco_doc,
            v03_social=v03_soc_doc,
            v04_ep=v04_ep_doc,
            window_keepsakes=window_keepsakes_doc if wk_inc_priv else None,
            include_private=wk_inc_priv,
            now_dt=now_dt,
        )
        _today_bjt_date = (
            str(v09_daily_living_doc.get("local_date") or "").strip()[:10]
            if isinstance(v09_daily_living_doc, Mapping) and v09_daily_living_doc.get("local_date")
            else now_dt.astimezone(timezone(timedelta(hours=8))).date().isoformat()
        )
        _shown_today_traces: list[str] = []
        if isinstance(v09_daily_living_doc, Mapping):
            _ts_map = v09_daily_living_doc.get("today_settled_summary")
            if isinstance(_ts_map, Mapping) and isinstance(_ts_map.get("traces"), list):
                _shown_today_traces = [
                    str(x).strip() for x in _ts_map["traces"] if isinstance(x, str) and str(x).strip()
                ]

        _multiday_exact_recalls: list[dict[str, Any]] = []
        if micro_day_root is not None and not _barrier_obj.get("fail_closed"):
            try:
                try:
                    from components.life.scripts import lived_memory_sink as _lms_mod
                except ImportError:
                    import lived_memory_sink as _lms_mod  # type: ignore[no-redef]
                _raw_multiday = _lms_mod.read_recent_multiday_living_recalls_zero_write(
                    micro_day_root,
                    exclude_date=_today_bjt_date,
                    include_private=rp_inc_priv,
                    max_items=4,
                    now_iso=now_iso or now_dt.isoformat(),
                )
            except Exception:
                _raw_multiday = []
            for _rec in _raw_multiday:
                if not isinstance(_rec, Mapping):
                    continue
                if _barrier_enforced and _entry_hits_forget_barrier(
                    _rec, _barrier_ids, barrier=_barrier_obj
                ):
                    continue
                _sum_txt = str(_rec.get("summary") or _rec.get("topic") or "").strip()
                if not _sum_txt or _desire_matches_surfaced(_sum_txt, _shown_today_traces):
                    continue
                _multiday_exact_recalls.append(dict(_rec))
                if len(_multiday_exact_recalls) >= 3:
                    break

        epistemic_micro_line = _format_v02_v03_epistemic_and_clock_micro(
            v03_clock=v03_clock_doc,
            life_dwell=life_dwell_doc,
            v03_ecology=v03_eco_doc,
            autonomy_doc=autonomy_doc,
            common_ground_doc=_mask_common_ground_for_context(v02_cg_doc, include_private=cg_inc_priv),
            recall_doc=_mask_recall_for_context(v02_rp_doc, include_private=rp_inc_priv),
            multiday_exact_recalls=_multiday_exact_recalls,
            now_dt=now_dt,
            consulted_archive_refs=consulted_archive_refs if rp_inc_priv else (),
            consulted_archive_topics=consulted_archive_topics if rp_inc_priv else (),
            archive_source_cn=archive_source_cn,
        )
        priv_with_cap = bool(
            private_artifacts_allowed
            and (not http_alive or bool(cap))
            and not _viewer_partner_flag
        )
        v09_current_activity = (
            v09_daily_living_doc.get("current_activity")
            if isinstance(v09_daily_living_doc, Mapping)
            else None
        )
        suppress_indoor_posture = bool(
            isinstance(v09_daily_living_doc, Mapping)
            and v09_daily_living_doc.get("state_exists")
            and isinstance(v09_current_activity, Mapping)
            and (
                v09_current_activity.get("away_from_home")
                or v09_current_activity.get("quiet_sleep")
                or str(v09_current_activity.get("primitive") or "")
                in ("engaged_away", "casual_away", "sleeping", "napping")
            )
        )
        compact_situation_line = _format_compact_current_situation(
            v04_nb=v04_nb_doc,
            v04_ep=v04_ep_doc,
            autonomy_doc=autonomy_doc,
            tension_doc=tension_doc,
            desires_doc=desires_doc,
            include_private=priv_with_cap,
            day_root=micro_day_root,
            now_iso=now_iso,
            now_dt=now_dt,
            body_runtime=body_runtime_doc,
            blocked_ids=_barrier_ids,
            barrier=_barrier_obj,
            suppress_indoor_posture=suppress_indoor_posture,
        )
        surfaced_desire_texts: list[str] = []
        if compact_situation_line and "心里还惦记着" in compact_situation_line:
            after_mark = compact_situation_line.split("心里还惦记着", 1)[1]
            concern_seg = after_mark.split("；", 1)[0].strip()
            if concern_seg:
                surfaced_desire_texts.append(concern_seg)

        desires_line = _format_everyday_desires_micro(
            desires_doc,
            now_dt=now_dt,
            skip_desire_texts=surfaced_desire_texts or None,
        )
        spark_skip_desires: list[str] = list(surfaced_desire_texts)
        if desires_line and "当下日常小心愿：" in desires_line:
            d_body = desires_line.split("当下日常小心愿：", 1)[1].split("（自然心意", 1)[0]
            for seg in d_body.split("、"):
                clean_seg = re.sub(r"\([^()]*\)\s*$", "", seg).strip()
                if clean_seg:
                    spark_skip_desires.append(clean_seg)
        v03_line = _format_v03_illness_economy_hands(
            v03_clock=v03_clock_doc,
            v03_ecology=v03_eco_doc,
            v03_social=v03_soc_doc,
            stance_doc=stance_doc,
            intimacy_doc=None if npc_present else safe_intimacy,
            tension_doc=tension_doc,
            copresence_physical=copresence_physical,
        )
        relationship_evidence_line = _format_relationship_evidence_micro(
            v03_soc_doc,
            day_root=micro_day_root,
            include_private=priv_with_cap,
        )
        shared_keepsakes_line = _format_shared_keepsakes_micro(
            v03_soc_doc,
            day_root=micro_day_root,
            include_private=priv_with_cap,
        )
        v04_line = _format_v04_neighborhood_and_elastic(
            v04_nb=v04_nb_doc,
            v04_ep=v04_ep_doc,
            now_dt=now_dt,
            incoming_text=clean_incoming,
            include_private=priv_with_cap,
            active_channel=eff_active_channel,
            day_root=micro_day_root,
            blocked_ids=_barrier_ids,
            barrier=_barrier_obj,
            npc_present=npc_present,
        )
        v04_project_line = _format_v04_project_reentry_micro(
            v04_ep=v04_ep_doc,
            root=micro_day_root,
            include_private=priv_with_cap,
            now_dt=now_dt,
            blocked_ids=_barrier_ids,
            barrier=_barrier_obj,
            suppress_indoor_posture=suppress_indoor_posture,
            npc_present=npc_present,
        )
        situational_capability_line = _format_situational_capability_micro(
            root=micro_day_root,
            include_private=priv_with_cap,
            now_dt=now_dt,
            blocked_ids=_barrier_ids,
            barrier=_barrier_obj,
        )
        v02_deep_line = _format_v02_deep_surfaces(
            agency_doc=v02_ad_doc,
            crossmodal_doc=v02_cm_doc,
            runtime_doc=v02_rm_doc,
            include_private_ad=ad_inc_priv,
            include_private_cm=cm_inc_priv,
            now_dt=now_dt,
            v02_signals=v02_signals,
            honest_ux_doc=v02_hux_doc,
            include_private_hux=hux_inc_priv,
        )
        v02_skill_drift_ecology_line = _format_v02_skill_drift_and_ecology(
            skill_book_doc=v02_skill_book_doc,
            drift_doc=v02_drift_doc,
            ecology_doc=v02_eco_doc,
            include_private_rm=rm_inc_priv,
            include_private_eco=eco_inc_priv,
            v02_signals=v02_signals,
        )
        v02_world_lineage_line = _format_v02_world_lineage(
            world_lineage_doc=v02_wl_doc,
            include_private=wl_inc_priv,
        )
        v08_inc_priv = bool(
            private_artifacts_allowed
            and (not isinstance(v08_traces_doc, Mapping) or v08_traces_doc.get("perspective") != "partner")
            and (not http_alive or bool(cap))
        )
        v08_matter_space: Optional[Mapping[str, Any]] = None
        if isinstance(v08_traces_doc, Mapping) and isinstance(
            v08_traces_doc.get("matter_space"), Mapping
        ):
            v08_matter_space = v08_traces_doc["matter_space"]
        elif (
            micro_day_root is not None
            and not micro_day_root.is_symlink()
            and not (micro_day_root / "world").is_symlink()
            and not (micro_day_root / "world" / "v08_matter_space.json").is_symlink()
            and (micro_day_root / "world" / "v08_matter_space.json").is_file()
        ):
            # Disk fallback: the stored summary omits ``matter_space``, so read the
            # real room read-only (partner door when private rows are not allowed).
            v08_matter_space = _apply_barrier(
                _read_matter_space_projection_zero_write(
                    micro_day_root,
                    include_private=v08_inc_priv,
                    now_iso=now_iso,
                )
            )
        v08_traces_line = _format_v08_living_traces_micro(
            v08_traces_doc,
            include_private=v08_inc_priv,
            now_dt=now_dt,
            matter_space=v08_matter_space,
            incoming_text=incoming_text,
        )
        # Only when the partner genuinely asks what she has with her, and only from
        # the matter owner's partner door: private rows are absent before filtering.
        v08_carried_things_line = ""
        if (
            micro_day_root is not None
            and _incoming_touches(clean_incoming, _V08_CARRIED_THINGS_CUE_WORDS)
            and not micro_day_root.is_symlink()
            and not (micro_day_root / "world").is_symlink()
            and not (micro_day_root / "world" / "v08_matter_space.json").is_symlink()
            and (micro_day_root / "world" / "v08_matter_space.json").is_file()
        ):
            v08_carried_things_line = _format_v08_carried_things_line(
                _apply_barrier(
                    _read_matter_space_projection_zero_write(
                        micro_day_root,
                        include_private=False,
                        now_iso=now_iso,
                    )
                ),
                incoming_text=clean_incoming,
            )
        v03_enc_inc_priv = bool(
            private_artifacts_allowed
            and (not isinstance(v03_enc_doc, Mapping) or v03_enc_doc.get("perspective") != "partner")
            and (not http_alive or bool(cap))
        )
        v03_enc_line = _format_v03_epistemic_encounters_micro(
            v03_enc_doc, include_private=v03_enc_inc_priv
        )
        v08_echo_inc_priv = bool(
            private_artifacts_allowed
            and (not isinstance(v08_echoes_doc, Mapping) or v08_echoes_doc.get("perspective") != "partner")
            and (not http_alive or bool(cap))
        )
        v08_echoes_line = _format_v08_emergent_echoes_micro(
            v08_echoes_doc,
            incoming_text=clean_incoming,
            include_private=v08_echo_inc_priv,
            now_dt=now_dt,
            v04_ep=v04_ep_doc,
        )
        v08_body_inc_priv = bool(
            private_artifacts_allowed
            and (not isinstance(v08_body_doc, Mapping) or v08_body_doc.get("perspective") != "partner")
            and (not http_alive or bool(cap))
        )
        v08_body_line = _format_v08_composable_body_micro(
            v08_body_doc, include_private=v08_body_inc_priv
        )
        v09_inc_priv = bool(
            private_artifacts_allowed
            and (not http_alive or bool(cap))
        )
        v09_http_la = http_docs.get("v09_living_agency")
        v09_http_wc = http_docs.get("v09_world_commitments")
        v09_raw_doc: Optional[dict[str, Any]] = None
        if isinstance(v09_http_la, Mapping) or isinstance(v09_http_wc, Mapping):
            v09_raw_doc = {
                "blind_choices": list((v09_http_la or {}).get("blind_choices") or []),
                "growth_stances": list((v09_http_la or {}).get("growth_stances") or []),
                "repurposed_objects": list((v09_http_la or {}).get("repurposed_objects") or []),
                "custom_categories": list((v09_http_la or {}).get("custom_categories") or []),
                "categorized_items": list((v09_http_la or {}).get("categorized_items") or []),
                "commitments": list((v09_http_wc or {}).get("commitments") or []),
                "active_commitments": list((v09_http_wc or {}).get("active_commitments") or []),
                "venue_notices": list((v09_http_wc or {}).get("venue_notices") or []),
                "observed_venue_notices": list((v09_http_wc or {}).get("observed_venue_notices") or []),
            }
        elif micro_day_root is not None:
            v09_raw_doc = _read_v09_living_agency_and_world_zero_write(
                micro_day_root,
                include_private=v09_inc_priv,
                now_iso=now_iso,
            )
        v09_agency_world_doc = _apply_barrier(v09_raw_doc)
        v09_agency_world_line = _format_v09_living_agency_micro(
            v09_agency_world_doc,
            pronoun=pronouns,
            include_private=v09_inc_priv,
        )
        v09_daily_living_line = _format_v09_daily_living_line(v09_daily_living_doc)
        v09_outing_weather_line = _format_v09_outing_weather_line(
            v09_daily_living_doc,
            gw_http=body_gw_doc,
            somatic_disk=somatic_disk_doc,
            wardrobe_doc=wardrobe_doc,
        )
        desk_line = _format_desk_and_containment(
            desk_http=desk_http_doc,
            stance_doc=stance_doc,
            v04_ep=v04_ep_doc,
            now_dt=now_dt,
            day_root=micro_day_root,
            matter_space=v08_matter_space,
            v09_agency_world_doc=v09_agency_world_doc,
            blocked_ids=_barrier_ids,
            barrier=_barrier_obj,
            include_private=priv_with_cap,
            copresence_physical=copresence_physical,
        )
        sensory_line = _format_sensory_somatic(
            sensory_http=body_sensory_doc,
            somatic_http=body_somatic_doc,
            gw_http=body_gw_doc,
            care_http=body_care_doc,
            somatic_disk=somatic_disk_doc,
            sensory_disk=sensory_disk_doc,
            now_dt=now_dt,
            body_runtime=body_runtime_doc,
            suppress_indoor_posture=suppress_indoor_posture,
        )
        anchor_line = _format_v02_micro_anchors(
            wardrobe_doc=wardrobe_doc,
            reunion_doc=reunion_doc,
            habits_doc=habits_doc,
            plans_doc=plans_doc,
            home_craft_doc=v05_home_craft_doc,
            now_dt=now_dt,
            incoming_text=clean_incoming,
        )
        v05_season_cue = _format_v05_season_solar_cue(
            now_dt=now_dt,
            v04_nb=v04_nb_doc,
            town_doc=v05_town_doc,
            clean_incoming=clean_incoming,
        )
        v05_catalog_heresay = ""
        if micro_day_root is not None and not _barrier_obj.get("fail_closed"):
            raw_cat_hs = _format_v05_town_catalog_and_heresay_snippet(
                micro_day_root,
                now_iso=now_iso or now_dt.isoformat(),
            )
            if raw_cat_hs:
                existing_rumor_surface = f"{v04_line or ''}\n{v03_enc_line or ''}"
                filtered_cat_hs: list[str] = []
                for seg in raw_cat_hs.split("；"):
                    seg_s = seg.strip()
                    if not seg_s:
                        continue
                    if seg_s.startswith("听") and "说的:" in seg_s and existing_rumor_surface.strip():
                        claim_core = seg_s.split("说的:", 1)[1].removesuffix("(未核实)").rstrip("…").strip()
                        if len(claim_core) >= 6 and claim_core in existing_rumor_surface:
                            continue
                    filtered_cat_hs.append(seg_s)
                v05_catalog_heresay = "；".join(filtered_cat_hs)
        v05_town_spark_line = _format_v05_living_town_and_spark(
            v05_town_doc,
            v05_spark_doc,
            home_craft_doc=v05_home_craft_doc,
            include_private=priv_with_cap,
            season_cue=v05_season_cue,
            now_dt=now_dt,
            skip_desire_texts=spark_skip_desires or None,
            catalog_heresay_snippet=v05_catalog_heresay,
            agency_doc=v02_ad_doc,
            day_root=micro_day_root,
            now_iso=now_iso or now_dt.isoformat(),
            blocked_ids=_barrier_ids,
            barrier=_barrier_obj,
            livelihood_doc=v05_livelihood_doc,
            world_director_doc=v05_world_director_doc,
            desire_mainline_doc=v06_desire_mainline_doc,
        )
        partner_sendoff_doc: Optional[Mapping[str, Any]] = None
        if isinstance(v09_daily_living_doc, Mapping) and isinstance(
            v09_daily_living_doc.get("partner_reality_sendoff"), Mapping
        ):
            partner_sendoff_doc = v09_daily_living_doc.get("partner_reality_sendoff")
        elif micro_day_root is not None and not _barrier_obj.get("fail_closed"):
            ext_file = micro_day_root / "memory" / "v09_chat_turn_extractor_state.json"
            try:
                if (
                    not micro_day_root.is_symlink()
                    and not (micro_day_root / "memory").is_symlink()
                    and not ext_file.is_symlink()
                    and ext_file.is_file()
                ):
                    from components.life.scripts import v09_chat_turn_extractor as _ext_bridge
                    partner_sendoff_doc = _apply_barrier(
                        _ext_bridge.read_partner_reality_sendoff_zero_write(
                            micro_day_root,
                            now_iso=now_iso or now_dt.isoformat(),
                        )
                    )
            except Exception:
                partner_sendoff_doc = None
        reality_sendoff_line = _format_partner_reality_sendoff_line(partner_sendoff_doc)
        intimacy_line = _format_adult_intimacy_boundary(safe_intimacy, now_dt=now_dt)

        # 36B-7 P19: strictly suppress private body & intimacy lines whenever any NPC/visitor is present
        if npc_present:
            v08_body_line = ""
            intimacy_line = ""

        outline_pearls_line = (
            ""
            if workbench_active
            else _format_outline_pearls_micro(
                day_root=micro_day_root,
                v08_matter_space=v08_matter_space,
                v08_traces_doc=v08_traces_doc,
                v02_common_ground=_mask_common_ground_for_context(v02_cg_doc, include_private=cg_inc_priv),
                v03_clock=v03_clock_doc,
                life_dwell=life_dwell_doc,
                v04_line=v04_line,
                include_private=priv_with_cap,
                now_dt=now_dt,
                now_iso=now_iso,
                blocked_ids=_barrier_ids,
                barrier=_barrier_obj,
            )
        )

        # Workbench focus: trim low-priority domestic trivia while preserving safety & firm refusal boundaries
        if workbench_active:
            desires_line = ""
            v05_town_spark_line = ""
            anchor_line = ""
            sensory_line = ""
            v04_project_line = ""
            outline_pearls_line = ""

        core_head: list[str] = []
        if hint_block:
            core_head.append(_truncate_section(hint_block, 240 if small_model_active else 450))
        core_head.extend([header, identity_line])
        if compact_situation_line:
            core_head.append(
                _truncate_section(compact_situation_line, 160)
                if small_model_active
                else compact_situation_line
            )
        core_tail = [intimacy_line] if intimacy_line else []

        raw_middle = [
            ("autonomy_line", autonomy_line),
            ("channel_boundary_line", channel_boundary_line),
            ("bedside_line", bedside_line),
            ("workbench_line", workbench_line),
            ("new_instance_posture_line", new_instance_posture_line),
            ("anti_repeat_line", anti_repeat_line),
            ("interactive_line", interactive_line),
            ("epistemic_micro_line", epistemic_micro_line),
            ("desires_line", desires_line),
            ("v03_line", v03_line),
            ("relationship_evidence_line", relationship_evidence_line),
            ("shared_keepsakes_line", shared_keepsakes_line),
            ("v04_line", v04_line),
            ("ordinary_copresence_line", ordinary_copresence_line),
            ("v04_project_line", v04_project_line),
            ("situational_capability_line", situational_capability_line),
            ("v02_deep_line", v02_deep_line),
            ("v02_skill_drift_ecology_line", v02_skill_drift_ecology_line),
            ("v02_world_lineage_line", v02_world_lineage_line),
            ("v05_town_spark_line", v05_town_spark_line),
            ("reality_sendoff_line", reality_sendoff_line),
            ("v08_traces_line", v08_traces_line),
            ("v08_echoes_line", v08_echoes_line),
            ("v03_enc_line", v03_enc_line),
            ("v08_body_line", v08_body_line),
            ("v09_agency_world_line", v09_agency_world_line),
            ("v09_daily_living_line", v09_daily_living_line),
            ("v09_outing_weather_line", v09_outing_weather_line),
            ("v08_carried_things_line", v08_carried_things_line),
            ("desk_line", desk_line),
            ("sensory_line", sensory_line),
            ("anchor_line", anchor_line),
            ("outline_pearls_line", outline_pearls_line),
        ]
        pre_cap = 260 if small_model_active else 420
        middle_sections = [
            (name, _truncate_section(text, pre_cap)) for name, text in raw_middle if text
        ]
        ranked_middle = _rank_middle_sections_by_situation(
            middle_sections, clean_incoming=clean_incoming
        )

        kept_middle: list[str] = []
        kept_middle_names: list[str] = []
        per_section_chars: dict[str, int] = {}
        reserved_len = sum(len(x) for x in core_head + core_tail) + len(core_head) + len(core_tail) + 2
        total_raw_len = reserved_len + sum(len(line) + 1 for _name, line in ranked_middle)
        over_budget = total_raw_len > effective_budget_cap
        used_len = reserved_len
        skipped_middle: list[tuple[str, str]] = []
        for name, line in ranked_middle:
            sec_boost = _situation_boost(name, line, clean_incoming)
            if over_budget:
                if small_model_active:
                    sec_cap = (
                        200
                        if (sec_boost >= 2 or name in _MEANINGFUL_MIDDLE_SECTIONS)
                        else 130
                    )
                else:
                    sec_cap = (
                        320
                        if (sec_boost >= 2 or name in _MEANINGFUL_MIDDLE_SECTIONS)
                        else 220
                    )
                eff_line = _truncate_section(line, sec_cap)
            else:
                eff_line = line
            if used_len + len(eff_line) + 1 <= effective_budget_cap:
                kept_middle.append(eff_line)
                kept_middle_names.append(name)
                per_section_chars[name] = len(eff_line)
                used_len += len(eff_line) + 1
            else:
                remaining_chars = effective_budget_cap - used_len - 1
                if (
                    name in ("autonomy_line", "bedside_line", "new_instance_posture_line", "anti_repeat_line")
                    or sec_boost >= 2
                    or name in _MEANINGFUL_MIDDLE_SECTIONS
                ) and remaining_chars >= 28:
                    clipped = _truncate_section(eff_line, remaining_chars)
                    kept_middle.append(clipped)
                    kept_middle_names.append(name)
                    per_section_chars[name] = len(clipped)
                    used_len += len(clipped) + 1
                else:
                    skipped_middle.append((name, eff_line))
                continue

        if skipped_middle:
            remaining_chars = effective_budget_cap - used_len - 1
            if remaining_chars >= 28:
                s_name, s_line = skipped_middle[0]
                clipped = _truncate_section(s_line, remaining_chars)
                kept_middle.append(clipped)
                kept_middle_names.append(s_name)
                per_section_chars[s_name] = len(clipped)
                used_len += len(clipped) + 1

        rendered = "\n".join(core_head + kept_middle + core_tail)
        if len(rendered) > effective_budget_cap:
            rendered = _truncate_section(rendered, effective_budget_cap)

        if _diag is not None:
            core_diag: dict[str, int] = {}
            if hint_block:
                core_diag["ephemeral_hint"] = len(core_head[0])
            core_diag["header"] = len(header)
            core_diag["identity_line"] = len(identity_line)
            if compact_situation_line:
                core_diag["compact_situation_line"] = len(compact_situation_line)
            if intimacy_line:
                core_diag["intimacy_line"] = len(intimacy_line)
            core_diag.update(per_section_chars)
            _diag["per_section_chars"] = core_diag
            _diag["kept_section_names"] = list(core_diag.keys()) + [
                n for n in kept_middle_names if n not in core_diag
            ]
            _diag["evicted_section_names"] = [
                name for name, _text in ranked_middle if name not in kept_middle_names
            ]
            _diag["compact_situation_line"] = compact_situation_line
            _diag["effective_max_chars"] = effective_budget_cap
            _diag["small_model_carrier"] = small_model_active
        return rendered
    except Exception:
        return ""


def build_lived_turn_context(
    home_or_root: str | Path,
    cfg: Optional[Mapping[str, Any]] = None,
    incoming_text: str = "",
    *,
    base_url: Optional[str] = None,
    capability: Optional[str] = None,
    ephemeral_hint: str = "",
    now_iso: Optional[str] = None,
    active_channel: str = "",
    consulted_archive_refs: Sequence[str] = (),
    consulted_archive_topics: Sequence[str] = (),
    archive_source_cn: str = "旧手账",
    recent_assistant_replies: Sequence[str] = (),
) -> str:
    """Pure 100% zero-write turn context builder (never unlinks or modifies any disk file)."""
    root_path = Path(home_or_root)
    eff_cfg: dict[str, Any]
    if isinstance(cfg, Mapping):
        eff_cfg = dict(cfg)
    else:
        loaded_cfg = _read_json_readonly(root_path / "chiyo" / "config.json")
        if isinstance(loaded_cfg, Mapping):
            eff_cfg = dict(loaded_cfg)
        else:
            eff_cfg = {
                "day_root": str(root_path),
                "phone": {
                    "enabled": bool(base_url),
                    "profile_home": str(root_path),
                    "private_artifacts": True,
                },
            }
    if base_url or capability:
        p_sec = dict(eff_cfg.get("phone")) if isinstance(eff_cfg.get("phone"), Mapping) else {}
        if base_url:
            p_sec["enabled"] = True
            p_sec["base_url"] = str(base_url)
        if capability:
            p_sec["capability"] = str(capability)
        p_sec.setdefault("profile_home", str(root_path))
        p_sec.setdefault("private_artifacts", True)
        eff_cfg["phone"] = p_sec
    return render_lived_companion_context(
        root_path,
        eff_cfg,
        incoming_text,
        ephemeral_hint=str(ephemeral_hint or ""),
        now_iso=now_iso,
        active_channel=active_channel,
        consulted_archive_refs=consulted_archive_refs,
        consulted_archive_topics=consulted_archive_topics,
        archive_source_cn=archive_source_cn,
        recent_assistant_replies=recent_assistant_replies,
    )


build_lived_context = build_lived_turn_context


def measure_context_budget_breakdown(
    home_or_root: str | Path,
    cfg: Optional[Mapping[str, Any]] = None,
    incoming_text: str = "",
    *,
    base_url: Optional[str] = None,
    capability: Optional[str] = None,
    ephemeral_hint: str = "",
    now_iso: Optional[str] = None,
    active_channel: str = "",
    recent_assistant_replies: Sequence[str] = (),
) -> dict[str, Any]:
    """100% zero-write diagnostic of one lived-context render (Ch.47 §三/§七).

    Never consumes the one-shot ``ephemeral_turn_hint.json`` (``ephemeral_hint``
    defaults to the empty string, so the unlink path is skipped) and never writes
    any state.  Returns the rendered text plus its budget accounting.
    """

    root_path = Path(home_or_root)
    eff_cfg: dict[str, Any]
    if isinstance(cfg, Mapping):
        eff_cfg = dict(cfg)
    else:
        loaded_cfg = _read_json_readonly(root_path / "chiyo" / "config.json")
        if isinstance(loaded_cfg, Mapping):
            eff_cfg = dict(loaded_cfg)
        else:
            eff_cfg = {
                "day_root": str(root_path),
                "phone": {
                    "enabled": bool(base_url),
                    "profile_home": str(root_path),
                    "private_artifacts": True,
                },
            }
    if base_url or capability:
        p_sec = dict(eff_cfg.get("phone")) if isinstance(eff_cfg.get("phone"), Mapping) else {}
        if base_url:
            p_sec["enabled"] = True
            p_sec["base_url"] = str(base_url)
        if capability:
            p_sec["capability"] = str(capability)
        p_sec.setdefault("profile_home", str(root_path))
        p_sec.setdefault("private_artifacts", True)
        eff_cfg["phone"] = p_sec

    diag: dict[str, Any] = {}
    rendered = render_lived_companion_context(
        root_path,
        eff_cfg,
        incoming_text,
        ephemeral_hint=str(ephemeral_hint or ""),
        now_iso=now_iso,
        active_channel=active_channel,
        recent_assistant_replies=recent_assistant_replies,
        _diag=diag,
    )
    total_chars = len(rendered)
    eff_max = int(diag.get("effective_max_chars") or MAX_LIVED_CONTEXT_CHARS)
    return {
        "rendered_text": rendered,
        "total_chars": total_chars,
        "estimated_tokens": (total_chars + 2) // 3,
        "max_chars": MAX_LIVED_CONTEXT_CHARS,
        "effective_max_chars": eff_max,
        "small_model_carrier": bool(diag.get("small_model_carrier", False)),
        "within_budget": total_chars <= eff_max,
        "calm_silent": total_chars == 0,
        "kept_section_names": list(diag.get("kept_section_names") or []),
        "evicted_section_names": list(diag.get("evicted_section_names") or []),
        "per_section_chars": dict(diag.get("per_section_chars") or {}),
    }


BASE_TOOLS: tuple[str, ...] = ("look_around", "touch_or_use", "jot_note", "step_to")

SCENE_EXTRA_TOOLS: dict[str, tuple[str, ...]] = {
    "indoor_desk": ("read_material", "edit_work_draft", "compare_versions", "craft_assemble"),
    "outdoor_street": ("store_order", "talk_shopkeeper", "borrow_or_return", "take_light_sketch"),
    "in_room_copresence": ("sync_shared_page", "offer_tea_or_cushion", "propose_tentative_plan", "play_ten_min_game"),
    "private_intimate": ("confirm_boundary_or_pace", "stop_immediately"),
    "workbench_collab": ("inspect_workspace_file", "apply_minimal_patch", "run_local_check"),
}


def visible_tools_for_scene(scene: str) -> tuple[str, ...]:
    """第 62 / 63 章：按当前场景收窄可见工具，严格不超过 8 个。"""
    if scene not in SCENE_EXTRA_TOOLS:
        raise ValueError(f"UNKNOWN_SCENE:{scene}")
    if scene == "private_intimate":
        return SCENE_EXTRA_TOOLS["private_intimate"]
    if scene == "workbench_collab":
        return ("look_around",) + SCENE_EXTRA_TOOLS["workbench_collab"]
    return BASE_TOOLS + SCENE_EXTRA_TOOLS[scene]


def build_cache_friendly_prompt_blocks(
    *,
    soul_core: str,
    base_tools_schema: str,
    scene_tools_schema: str,
    dynamic_three_line_situation: str,
) -> list[tuple[str, str]]:
    """第 94 章：固定前缀最前，每轮动态处境严格置尾，保障提示词前缀缓存命中率。"""
    return [
        ("prefix_static_soul", soul_core),
        ("prefix_static_base_tools", base_tools_schema),
        ("mid_scene_tools", scene_tools_schema),
        ("tail_dynamic_situation", dynamic_three_line_situation),
    ]


def assemble_turn_prompt_blocks(
    *,
    soul_core: str = "",
    base_tools_schema: str = "",
    scene: str = "indoor_desk",
    scene_tools_schema: str = "",
    dynamic_three_line_situation: str = "",
) -> list[tuple[str, str]]:
    """第 62/63/94 章：结合当前场景可见工具收窄与缓存友好分块拼装本轮提示块。"""
    tools = visible_tools_for_scene(scene)
    meta = f"scene={scene}; visible_tools={', '.join(tools)}"
    clean_scene_schema = str(scene_tools_schema or "").strip()
    eff_scene_tools = f"[{meta}]\n{clean_scene_schema}" if clean_scene_schema else meta
    return build_cache_friendly_prompt_blocks(
        soul_core=str(soul_core or ""),
        base_tools_schema=str(base_tools_schema or ""),
        scene_tools_schema=eff_scene_tools,
        dynamic_three_line_situation=str(dynamic_three_line_situation or ""),
    )


def estimate_monthly_rmb_cost(
    *,
    autonomous_calls_per_day: int = 12,
    chat_turns_per_day: int = 30,
    cache_hit_ratio: float = 0.75,
) -> float:
    """第 94 章：按平价口径核算 30 天人民币缓存成本。"""
    in_price_miss = 2.0 / 1_000_000
    in_price_hit = 0.5 / 1_000_000
    out_price = 8.0 / 1_000_000
    eff_in_price = cache_hit_ratio * in_price_hit + (1.0 - cache_hit_ratio) * in_price_miss
    daily_auto_in = autonomous_calls_per_day * 1100
    daily_auto_out = autonomous_calls_per_day * 160
    daily_chat_in = chat_turns_per_day * 1800
    daily_chat_out = chat_turns_per_day * 180
    daily_rmb = (daily_auto_in + daily_chat_in) * eff_in_price + (daily_auto_out + daily_chat_out) * out_price
    return round(daily_rmb * 30, 2)


from dataclasses import dataclass, field


def classify_channel_mode(session_key_or_mode: Optional[str]) -> str:
    """第 83 / 85 章：根据会话键或前端渠道标识区分远程消息 vs 同屋/工作台在场。"""
    key = str(session_key_or_mode or "").strip().lower()
    if any(tok in key for tok in ("weixin", "qqbot", "telegram", "wechat", "remote")):
        return "REMOTE_PHONE_MESSAGE"
    return "IN_ROOM_TOGETHER"


@dataclass
class RuntimeSessionBridge:
    """第 80 / 82 / 85 章：工作台切换书签暂存、目录防火墙、超时软着陆与拒绝立场锁隔离。"""

    foreground_locked: bool = False
    active_book_title: str = "《海堤风物记》"
    active_book_page: int = 4
    parked_bookmark: Optional[tuple[str, int]] = None
    workbench_mode: bool = False
    deferred_hours_active: bool = False
    refused_firm_topics: set[str] = field(default_factory=set)

    def handle_model_timeout(self) -> dict[str, Any]:
        """单次请求超时软着陆：释放占用锁、零盲目重试、原地看窗外 5 分钟。"""
        self.foreground_locked = False
        return {
            "status": "IDLE_GLANCE_WINDOW",
            "duration_minutes": 5,
            "llm_retries": 0,
            "foreground_locked": self.foreground_locked,
        }

    def enter_workbench(self) -> dict[str, Any]:
        """切入并肩工作台：夹好书签、豁免闲聊延迟，但绝不解除日常拒绝锁（第 85 章接缝二）。"""
        self.parked_bookmark = (self.active_book_title, self.active_book_page)
        self.workbench_mode = True
        return {
            "parked_bookmark": self.parked_bookmark,
            "bypass_idle_deferral": True,
            "private_drafts_exposed": False,
        }

    def exit_workbench(self, clean_summary_cn: str) -> dict[str, Any]:
        if "/" in clean_summary_cn or "\\" in clean_summary_cn or "SECRET" in clean_summary_cn.upper():
            raise ValueError("SENSITIVE_WORKSPACE_PATH_OR_SECRET_FORBIDDEN")
        self.workbench_mode = False
        resumed = self.parked_bookmark
        self.parked_bookmark = None
        return {"resumed_bookmark": resumed, "logged_summary_cn": clean_summary_cn}

    def check_request_allowed(
        self,
        topic_id: str,
        channel: str,
        requires_in_room: bool = False,
    ) -> dict[str, Any]:
        if topic_id in self.refused_firm_topics:
            return {"allowed": False, "reason": "REFUSED_FIRM_NON_CAPITULATION"}
        if classify_channel_mode(channel) == "REMOTE_PHONE_MESSAGE" and requires_in_room:
            return {"allowed": False, "reason": "REQUIRES_IN_ROOM_PRESENCE"}
        if self.deferred_hours_active and not self.workbench_mode:
            return {"allowed": False, "reason": "DEFERRED_IN_PHONE_BOX"}
        return {"allowed": True, "reason": "OK"}


_RUNTIME_SESSION_BRIDGE_SCHEMA = "chiyo.runtime_session_bridge.v1"
_RUNTIME_SESSION_BRIDGE_ACTIONS = frozenset({
    "enter_workbench",
    "exit_workbench",
    "handle_model_timeout",
    "record_firm_refusal",
})


def _has_symlink_in_chain(root: Path, *rel_parts: str) -> bool:
    try:
        if root.is_symlink():
            return True
        cur = root
        for seg in rel_parts:
            cur = cur / seg
            if cur.is_symlink():
                return True
    except OSError:
        return True
    return False


def _load_bridge_forget_barrier_readonly(root: Path) -> Mapping[str, Any]:
    try:
        from components.life.scripts import v02_representation_lease_forget as _rlf_br
        loaded = _rlf_br.load_unified_forget_barrier_readonly(root)
        return loaded if isinstance(loaded, Mapping) else {"fail_closed": True}
    except Exception:
        try:
            import v02_representation_lease_forget as _rlf_br  # type: ignore[no-redef]
            loaded = _rlf_br.load_unified_forget_barrier_readonly(root)
            return loaded if isinstance(loaded, Mapping) else {"fail_closed": True}
        except Exception:
            return {"fail_closed": False, "blocked_ids": set()}


def _extract_active_firm_refusal_topics_zero_write(root: Path) -> set[str]:
    """Read active REFUSED_FIRM topic locks from phone/autonomy_rhythm.json (fail-open, 0-write)."""
    topics: set[str] = set()
    rhythm_doc = _read_json_nonsymlink_rel(root, "phone", "autonomy_rhythm.json")
    if not isinstance(rhythm_doc, Mapping):
        return topics
    lock_lists: list[Any] = [
        rhythm_doc.get("active_locks"),
        rhythm_doc.get("refusal_locks"),
    ]
    for sub_key in ("refusal_guard", "everyday_refusal"):
        sub = rhythm_doc.get(sub_key)
        if isinstance(sub, Mapping):
            lock_lists.extend([sub.get("active_locks"), sub.get("refusal_locks")])
    for raw_list in lock_lists:
        if not isinstance(raw_list, list):
            continue
        for row in raw_list:
            if not isinstance(row, Mapping):
                continue
            if str(row.get("stance") or "").strip().upper() != "REFUSED_FIRM":
                continue
            if row.get("released") is True:
                continue
            st = str(row.get("status") or "ACTIVE").strip().upper()
            if st in ("RELEASED", "EXPIRED"):
                continue
            added = False
            for tkey in ("topic_key", "topic_id"):
                val = str(row.get(tkey) or "").strip()
                if val:
                    topics.add(val)
                    added = True
            if not added:
                fallback = str(row.get("topic_label") or row.get("lock_id") or "").strip()
                if fallback:
                    topics.add(fallback)
    return topics


def read_runtime_session_bridge_zero_write(
    day_root: Path | str,
) -> RuntimeSessionBridge:
    """100% zero-write reader for persistent RuntimeSessionBridge state + active firm refusal locks."""
    bridge = RuntimeSessionBridge()
    if not day_root:
        return bridge
    root = Path(day_root)
    if _has_symlink_in_chain(root):
        return bridge

    # Always merge active firm refusal locks from autonomy_rhythm.json (fail-open, zero-write)
    try:
        bridge.refused_firm_topics.update(_extract_active_firm_refusal_topics_zero_write(root))
    except Exception:
        pass

    barrier = _load_bridge_forget_barrier_readonly(root)
    if barrier.get("fail_closed"):
        return bridge

    doc = _read_json_nonsymlink_rel(root, "life", "runtime_session_bridge.json")
    if not isinstance(doc, Mapping):
        return bridge

    bridge.foreground_locked = bool(doc.get("foreground_locked", False))
    raw_title = doc.get("active_book_title")
    if isinstance(raw_title, str) and raw_title.strip():
        bridge.active_book_title = _one_line(raw_title, 80)
    raw_page = doc.get("active_book_page")
    if isinstance(raw_page, int) and not isinstance(raw_page, bool) and raw_page >= 1:
        bridge.active_book_page = raw_page
    raw_bm = doc.get("parked_bookmark")
    if (
        isinstance(raw_bm, (list, tuple))
        and len(raw_bm) == 2
        and isinstance(raw_bm[0], str)
        and raw_bm[0].strip()
        and isinstance(raw_bm[1], int)
        and not isinstance(raw_bm[1], bool)
        and raw_bm[1] >= 1
    ):
        bridge.parked_bookmark = (_one_line(raw_bm[0], 80), raw_bm[1])
    else:
        bridge.parked_bookmark = None
    bridge.workbench_mode = bool(doc.get("workbench_mode", False))
    bridge.deferred_hours_active = bool(doc.get("deferred_hours_active", False))
    raw_ref = doc.get("refused_firm_topics")
    if isinstance(raw_ref, list):
        for item in raw_ref:
            if isinstance(item, str) and item.strip():
                bridge.refused_firm_topics.add(item.strip())
    return bridge


def _atomic_write_json_lf(target: Path, payload: Mapping[str, Any]) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    serialized = json.dumps(dict(payload), ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    fd, tmp_name = tempfile.mkstemp(prefix=".rt_bridge_", suffix=".tmp", dir=str(target.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(serialized)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_name, target)
    except Exception:
        try:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
        except OSError:
            pass
        raise


def mutate_runtime_session_bridge(
    day_root: Path | str,
    *,
    action: str,
    clean_summary_cn: str = "",
    book_title: Optional[str] = None,
    book_page: Optional[int] = None,
    topic_id: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Atomically mutate & persist ``life/runtime_session_bridge.json`` (Forget Barrier fail-closed)."""
    act = str(action or "").strip()
    if act not in _RUNTIME_SESSION_BRIDGE_ACTIONS:
        raise ValueError(f"UNKNOWN_BRIDGE_ACTION:{act}")

    root = Path(day_root)
    if _has_symlink_in_chain(root, "life", "runtime_session_bridge.json"):
        return {
            "ok": False,
            "reason_code": "UNSAFE_SYMLINK",
            "llm_calls": 0,
        }

    barrier = _load_bridge_forget_barrier_readonly(root)
    if barrier.get("fail_closed"):
        return {
            "ok": False,
            "reason_code": "FORGET_BARRIER_FAIL_CLOSED",
            "barrier_fail_closed": True,
            "llm_calls": 0,
        }

    existing_raw = _read_json_nonsymlink_rel(root, "life", "runtime_session_bridge.json")
    prev_rev = int(existing_raw.get("revision") or 0) if isinstance(existing_raw, Mapping) else 0
    last_exit_summary = (
        str(existing_raw.get("last_exit_summary_cn") or "")
        if isinstance(existing_raw, Mapping)
        else ""
    )
    last_timeout = (
        dict(existing_raw.get("last_timeout"))
        if isinstance(existing_raw, Mapping) and isinstance(existing_raw.get("last_timeout"), Mapping)
        else None
    )

    bridge = read_runtime_session_bridge_zero_write(root)
    if isinstance(book_title, str) and book_title.strip():
        bridge.active_book_title = _one_line(book_title, 80)
    if isinstance(book_page, int) and not isinstance(book_page, bool) and book_page >= 1:
        bridge.active_book_page = book_page

    eff_now = str(now_iso or "").strip() or datetime.now(tz=timezone.utc).isoformat(timespec="seconds")

    if act == "enter_workbench":
        action_res = bridge.enter_workbench()
    elif act == "exit_workbench":
        # Raises ValueError("SENSITIVE_WORKSPACE_PATH_OR_SECRET_FORBIDDEN") before any write
        action_res = bridge.exit_workbench(str(clean_summary_cn or ""))
        last_exit_summary = _one_line(clean_summary_cn, 240)
    elif act == "handle_model_timeout":
        action_res = bridge.handle_model_timeout()
        last_timeout = {**action_res, "at": eff_now}
    else:  # record_firm_refusal
        clean_tid = _one_line(topic_id, 120)
        if not clean_tid:
            raise ValueError("TOPIC_ID_REQUIRED")
        bridge.refused_firm_topics.add(clean_tid)
        action_res = {
            "topic_id": clean_tid,
            "refused_firm_topics": sorted(bridge.refused_firm_topics),
        }

    next_rev = prev_rev + 1
    doc: dict[str, Any] = {
        "schema": _RUNTIME_SESSION_BRIDGE_SCHEMA,
        "revision": next_rev,
        "updated_at": eff_now,
        "foreground_locked": bool(bridge.foreground_locked),
        "active_book_title": bridge.active_book_title,
        "active_book_page": int(bridge.active_book_page),
        "parked_bookmark": list(bridge.parked_bookmark) if bridge.parked_bookmark is not None else None,
        "workbench_mode": bool(bridge.workbench_mode),
        "deferred_hours_active": bool(bridge.deferred_hours_active),
        "refused_firm_topics": sorted(bridge.refused_firm_topics),
        "last_action": act,
        "last_exit_summary_cn": last_exit_summary,
        "last_timeout": last_timeout,
    }
    target = root / "life" / "runtime_session_bridge.json"
    _atomic_write_json_lf(target, doc)

    return {
        "ok": True,
        "action": act,
        "result": action_res,
        "workbench_mode": bool(bridge.workbench_mode),
        "parked_bookmark": bridge.parked_bookmark,
        "foreground_locked": bool(bridge.foreground_locked),
        "refused_firm_topics": sorted(bridge.refused_firm_topics),
        "revision": next_rev,
        "path": str(target),
        "llm_calls": 0,
    }


def _read_unified_copresence_zero_write(
    day_root: Optional[Path],
    *,
    now_iso: Optional[str] = None,
) -> Optional[dict[str, Any]]:
    """Zero-write bridge to v03_copresence_unifier.read_unified_copresence_readonly."""
    if day_root is None or _has_symlink_in_chain(day_root):
        return None
    try:
        try:
            from components.life.scripts import v03_copresence_unifier as _cp_unifier
        except ImportError:
            import v03_copresence_unifier as _cp_unifier  # type: ignore[no-redef]
        res = _cp_unifier.read_unified_copresence_readonly(day_root, now_iso=now_iso)
        return dict(res) if isinstance(res, Mapping) else None
    except Exception:
        return None


def _copresence_physical_flag(
    unified_copresence: Optional[Mapping[str, Any]],
) -> Optional[bool]:
    """True/False from the unified ordinary co-presence truth; ``None`` when unknown.

    The bridge must not infer "in room" from an active bracket alone: the same
    bracket stays open while she really walks out.  ``remote_contact`` /
    ``reunion_unconfirmed`` are the two explicit non-physical locales the unified
    owner already verifies; anything else keeps the historical wording so legacy
    v0.3 instances and failed synthesis are untouched.
    """
    if not isinstance(unified_copresence, Mapping):
        return None
    locale = str(unified_copresence.get("copresence_locale") or "").strip()
    if locale in ("remote_contact", "reunion_unconfirmed"):
        return False
    if (
        locale == "at_shared_scene"
        or unified_copresence.get("physical_copresence") is True
        or unified_copresence.get("in_room") is True
    ):
        return True
    return None


def _format_ordinary_copresence_line(
    unified_copresence: Optional[Mapping[str, Any]],
    *,
    name: str,
    mode: str,
) -> str:
    """Reuse the unified owner's remote / re-confirm wording for ordinary chat.

    Returns ``""`` when the physical desk wording still applies (``at_shared_scene``
    / ``apart``) or when the owner is unavailable.  Never invents a companion or
    the user's whereabouts: it only repeats the same verified spatial fact the
    phone co-presence view already shows.
    """
    if not isinstance(unified_copresence, Mapping):
        return ""
    try:
        try:
            from components.life.scripts import v03_copresence_unifier as _cp_unifier
        except ImportError:
            import v03_copresence_unifier as _cp_unifier  # type: ignore[no-redef]
        presentation = _cp_unifier.describe_quiet_company_presentation(
            name=name, mode=mode, unified=unified_copresence
        )
    except Exception:
        return ""
    if not isinstance(presentation, Mapping):
        return ""
    line = str(presentation.get("status_line") or "").strip()
    return f"- 普通共处：{line}" if line else ""


def _read_companionship_stroll_any_zero_write(
    day_root: Optional[Path],
) -> Optional[dict[str, Any]]:
    """Zero-write lookup of active companionship stroll across direct & managed layouts."""
    if day_root is None or _has_symlink_in_chain(day_root):
        return None
    cand_rels = (
        ("data", "world", "world_companionship_stroll.json"),
        ("one-day", "world-home", "data", "world", "world_companionship_stroll.json"),
        ("world", "world_companionship_stroll.json"),
    )
    found_rel: Optional[tuple[str, ...]] = None
    for rel in cand_rels:
        if _has_symlink_in_chain(day_root, *rel):
            return None
        if day_root.joinpath(*rel).is_file():
            found_rel = rel
            break
    if found_rel is None:
        return None
    if found_rel == ("data", "world", "world_companionship_stroll.json"):
        try:
            try:
                from components.world.scripts import world_travel_delivery as _wtd
            except ImportError:
                import world_travel_delivery as _wtd  # type: ignore[no-redef]
            res = _wtd.read_companionship_stroll_zero_write(day_root)
            if isinstance(res, Mapping):
                return dict(res)
        except Exception:
            pass
    doc = _read_json_nonsymlink_rel(day_root, *found_rel)
    if not isinstance(doc, Mapping):
        return None
    return {
        "schema_version": doc.get("schema_version"),
        "revision": int(doc.get("revision") or 0),
        "active": doc.get("active"),
        "history_count": len(doc.get("history") or []) if isinstance(doc.get("history"), list) else 0,
        "llm_calls": 0,
    }


def _detect_npc_present_readonly(
    *,
    unified_copresence: Optional[Mapping[str, Any]] = None,
    v03_social: Optional[Mapping[str, Any]] = None,
    safe_intimacy: Optional[Mapping[str, Any]] = None,
    v05_town: Optional[Mapping[str, Any]] = None,
    v03_enc: Optional[Mapping[str, Any]] = None,
    day_root: Optional[Path] = None,
) -> tuple[bool, str]:
    """36B-7 P19 zero-write detector: True whenever an NPC/visitor/shopkeeper/third party is present."""

    def _active_list_label(raw_list: Any) -> str:
        if not isinstance(raw_list, list):
            return ""
        for item in raw_list:
            if isinstance(item, str) and item.strip():
                return _one_line(item, 20)
            if isinstance(item, Mapping):
                st = str(item.get("status") or item.get("state") or "").strip().lower()
                if (
                    item.get("present") is True
                    or item.get("npc_present") is True
                    or item.get("in_room") is True
                    or item.get("active") is True
                    or item.get("active_now") is True
                    or item.get("in_progress") is True
                    or st in ("active", "present", "ongoing", "talking", "visiting", "in_room")
                ):
                    return _one_line(
                        item.get("npc_name")
                        or item.get("name_cn")
                        or item.get("neighbor")
                        or item.get("npc_id")
                        or item.get("role")
                        or "访客",
                        20,
                    )
        return ""

    if isinstance(unified_copresence, Mapping):
        if (
            unified_copresence.get("npc_present") is True
            or unified_copresence.get("third_party_present") is True
            or unified_copresence.get("visitor_present") is True
        ):
            lbl = _one_line(
                unified_copresence.get("npc_name")
                or unified_copresence.get("npc_label")
                or unified_copresence.get("visitor_name")
                or "旁人",
                20,
            )
            return True, lbl
        for lk in ("present_npcs", "active_npcs", "npcs_present"):
            found = _active_list_label(unified_copresence.get(lk))
            if found:
                return True, found

    social_docs: list[Mapping[str, Any]] = []
    if isinstance(v03_social, Mapping):
        social_docs.append(v03_social)
    elif day_root is not None:
        for fn in ("v03_embodied_social.json", "v03_embodied_social_state.json"):
            raw_soc = _read_json_nonsymlink_rel(day_root, "phone", fn)
            if isinstance(raw_soc, Mapping):
                social_docs.append(raw_soc)
                break

    for sdoc in social_docs:
        if (
            sdoc.get("npc_present") is True
            or sdoc.get("third_party_present") is True
            or sdoc.get("visitor_present") is True
        ):
            return True, _one_line(sdoc.get("npc_name") or sdoc.get("visitor_name") or "旁人", 20)
        for sub_k in ("embodied_contact", "room_presence", "npc_ecology"):
            sub = sdoc.get(sub_k)
            if not isinstance(sub, Mapping):
                continue
            if (
                sub.get("npc_present") is True
                or sub.get("third_party_present") is True
                or sub.get("visitor_present") is True
                or sub.get("visitor_in_room") is True
            ):
                return True, _one_line(sub.get("npc_name") or sub.get("visitor_name") or "旁人", 20)
            for lk in ("present_npcs", "active_npcs", "active_encounters"):
                found = _active_list_label(sub.get(lk))
                if found:
                    return True, found
            av = sub.get("active_visitor")
            if isinstance(av, Mapping) and av.get("present") is not False and av.get("active") is not False:
                return True, _one_line(av.get("name") or av.get("npc_id") or "访客", 20)

    if isinstance(safe_intimacy, Mapping):
        if safe_intimacy.get("third_party_present") is True or safe_intimacy.get("npc_present") is True:
            return True, "第三人"
        for sp_k in ("private_space", "space"):
            sp = safe_intimacy.get(sp_k)
            if isinstance(sp, Mapping) and (sp.get("third_party_present") is True or sp.get("npc_present") is True):
                return True, "第三人"

    if isinstance(v05_town, Mapping):
        if (
            v05_town.get("npc_present") is True
            or v05_town.get("shopkeeper_present") is True
            or v05_town.get("visitor_present") is True
        ):
            return True, _one_line(v05_town.get("npc_name") or "街坊", 20)
        ane = v05_town.get("active_npc_encounter")
        if isinstance(ane, Mapping):
            st = str(ane.get("status") or ane.get("state") or "").strip().lower()
            if ane.get("active") is not False and st not in ("ended", "closed", "gone", "none", "finished"):
                return True, _one_line(ane.get("npc_name") or ane.get("name_cn") or ane.get("npc_id") or "街坊", 20)
        for lk in ("npc_encounters", "active_encounters"):
            found = _active_list_label(v05_town.get(lk))
            if found:
                return True, found
        vis = v05_town.get("visitor")
        if isinstance(vis, Mapping) and (vis.get("present") is True or vis.get("active") is True):
            return True, _one_line(vis.get("name") or vis.get("npc_id") or "访客", 20)

    if isinstance(v03_enc, Mapping):
        if v03_enc.get("npc_present") is True:
            return True, "街坊"
        found = _active_list_label(v03_enc.get("encounters"))
        if found:
            return True, found

    return False, ""


def _is_adult_intimacy_active_readonly(
    intimacy_doc: Optional[Mapping[str, Any]],
    *,
    now_dt: Optional[datetime] = None,
) -> bool:
    """True only when adult gate is open AND scene permit is ACTIVE (never reads solo keys)."""
    if not isinstance(intimacy_doc, Mapping):
        return False
    if "adult_gate" in intimacy_doc or "scene_permit" in intimacy_doc:
        ag = intimacy_doc.get("adult_gate") if isinstance(intimacy_doc.get("adult_gate"), Mapping) else {}
        sp = intimacy_doc.get("scene_permit") if isinstance(intimacy_doc.get("scene_permit"), Mapping) else {}
        ap = sp.get("active_permit") if isinstance(sp.get("active_permit"), Mapping) else {}
        return (
            ag.get("gate_open") is True
            and _resolve_effective_permit_state_readonly(ap, now_dt=now_dt) == "ACTIVE"
        )
    gate_cfg = intimacy_doc.get("gate") if isinstance(intimacy_doc.get("gate"), Mapping) else {}
    gate_open = bool(
        gate_cfg.get("adult_confirmed") is True
        and (gate_cfg.get("feature_enabled") is True or gate_cfg.get("deploy_enabled") is True)
        and not gate_cfg.get("user_scope_closed")
    )
    if not gate_open:
        return False
    direct_p = intimacy_doc.get("permit") if isinstance(intimacy_doc.get("permit"), Mapping) else None
    if direct_p is not None:
        return _resolve_effective_permit_state_readonly(direct_p, now_dt=now_dt) == "ACTIVE"
    permits = intimacy_doc.get("permits") if isinstance(intimacy_doc.get("permits"), Mapping) else {}
    active_id = str(permits.get("active_permit_id") or "").strip()
    records = permits.get("records") if isinstance(permits.get("records"), Mapping) else {}
    rec = records.get(active_id) if active_id and isinstance(records.get(active_id), Mapping) else {}
    return _resolve_effective_permit_state_readonly(rec, now_dt=now_dt) == "ACTIVE"


def infer_active_scene_zero_write(
    day_root: Path | str,
    *,
    active_channel: Optional[str] = None,
    now_iso: Optional[str] = None,
) -> str:
    """Strictly zero-write scene classifier returning one of the 5 ``SCENE_EXTRA_TOOLS`` keys."""
    if not day_root:
        return "indoor_desk"
    root = Path(day_root)
    if _has_symlink_in_chain(root) or not root.exists():
        return "indoor_desk"

    channel_mode = classify_channel_mode(active_channel)
    bridge = read_runtime_session_bridge_zero_write(root)
    unified_cp = _read_unified_copresence_zero_write(root, now_iso=now_iso)

    raw_intimacy = _read_json_nonsymlink_rel(root, "phone", "adult_intimacy.json")
    safe_intimacy: Optional[dict[str, Any]] = None
    if isinstance(raw_intimacy, Mapping):
        safe_intimacy = {
            k: v
            for k, v in raw_intimacy.items()
            if k not in ("solo", "solo_and_memory", "solo_slot", "solo_ledger")
        }

    v03_social = (
        _read_json_nonsymlink_rel(root, "phone", "v03_embodied_social.json")
        or _read_json_nonsymlink_rel(root, "phone", "v03_embodied_social_state.json")
    )
    v05_town = _read_json_nonsymlink_rel(root, "world", "v05_living_town.json")
    v03_enc = _read_json_nonsymlink_rel(root, "phone", "v03_encounters.json")

    npc_present, _ = _detect_npc_present_readonly(
        unified_copresence=unified_cp,
        v03_social=v03_social,
        safe_intimacy=safe_intimacy,
        v05_town=v05_town,
        v03_enc=v03_enc,
        day_root=root,
    )

    if bridge.workbench_mode:
        return "workbench_collab"

    if (
        channel_mode != "REMOTE_PHONE_MESSAGE"
        and not npc_present
        and _is_adult_intimacy_active_readonly(
            safe_intimacy,
            now_dt=_parse_iso(now_iso) if now_iso else None,
        )
    ):
        return "private_intimate"

    # Check outdoor stroll / outing / living-town outdoor / daily-living away
    stroll = _read_companionship_stroll_any_zero_write(root)
    if isinstance(stroll, Mapping) and isinstance(stroll.get("active"), Mapping):
        st_mode = str(stroll["active"].get("mode") or "").strip().upper()
        if st_mode in ("WALKING_TOGETHER", "WAITING_OUTSIDE", "WAITING_UNDER_EAVES", "LOOP_STROLL"):
            return "outdoor_street"

    v04_nb = (
        _read_json_nonsymlink_rel(root, "world", "v04_neighborhood_state.json")
        or _read_json_nonsymlink_rel(root, "phone", "v04_neighborhood_state.json")
    )
    if isinstance(v04_nb, Mapping):
        oc = v04_nb.get("outing_continuity") if isinstance(v04_nb.get("outing_continuity"), Mapping) else {}
        jny = v04_nb.get("journey") if isinstance(v04_nb.get("journey"), Mapping) else {}
        j_st = str(oc.get("state") or oc.get("status") or jny.get("status") or jny.get("state") or "").strip().lower()
        if (
            j_st in ("in_transit", "active", "walking", "en_route", "moving", "paused_at_node")
            or bool(oc.get("is_turning_back") or jny.get("is_turning_back"))
            or bool(oc.get("paused_at_node") or jny.get("paused_at_node"))
        ):
            return "outdoor_street"

    if isinstance(v05_town, Mapping):
        tp = v05_town.get("ta_presence") if isinstance(v05_town.get("ta_presence"), Mapping) else {}
        ta_loc = str(tp.get("location_id") or "").strip().lower()
        raw_cw = v05_town.get("co_walking")
        if (
            (ta_loc and ta_loc not in ("home", "study_room", "bedroom", "indoor", "room"))
            or (isinstance(raw_cw, Mapping) and bool(raw_cw.get("active")))
            or raw_cw is True
        ):
            return "outdoor_street"

    v09_dl = _read_v09_daily_living_zero_write(root, now_iso=now_iso)
    if isinstance(v09_dl, Mapping) and v09_dl.get("state_exists"):
        cur_act = v09_dl.get("current_activity") if isinstance(v09_dl.get("current_activity"), Mapping) else {}
        if cur_act.get("away_from_home") or str(cur_act.get("primitive") or "") in ("engaged_away", "casual_away"):
            return "outdoor_street"

    if channel_mode != "REMOTE_PHONE_MESSAGE":
        unified_locale = (
            str(unified_cp.get("copresence_locale") or "").strip()
            if isinstance(unified_cp, Mapping)
            else ""
        )
        if unified_locale == "remote_contact":
            # The bracket is open but she is genuinely out (arrived away or in
            # transit): the scene is the street, never the in-room desk.
            return "outdoor_street"
        unified_physical = bool(
            isinstance(unified_cp, Mapping)
            and (
                unified_cp.get("physical_copresence") is True
                or unified_cp.get("in_room") is True
            )
        )
        if isinstance(unified_cp, Mapping) and unified_cp.get("active") is True:
            if unified_physical:
                return "in_room_copresence"
        elif isinstance(v03_social, Mapping):
            emb = v03_social.get("embodied_contact") if isinstance(v03_social.get("embodied_contact"), Mapping) else {}
            pres = str(emb.get("partner_presence") or "").strip().lower()
            if pres not in ("", "absent", "none") or emb.get("in_room") is True or v03_social.get("in_room_with_partner") is True:
                return "in_room_copresence"

    return "indoor_desk"


__all__ = [
    "BASE_TOOLS",
    "MAX_LIVED_CONTEXT_CHARS",
    "RuntimeSessionBridge",
    "SCENE_EXTRA_TOOLS",
    "SMALL_MODEL_CONTEXT_CHARS",
    "TOTAL_TIMEOUT_BUDGET_S",
    "assemble_turn_prompt_blocks",
    "build_cache_friendly_prompt_blocks",
    "build_lived_context",
    "build_lived_turn_context",
    "classify_channel_mode",
    "consume_ephemeral_turn_hint",
    "detect_five_gram_tail_loop",
    "detect_small_model_carrier",
    "estimate_monthly_rmb_cost",
    "infer_active_scene_zero_write",
    "measure_context_budget_breakdown",
    "mutate_runtime_session_bridge",
    "project_desire_mainline_context_zero_write",
    "read_runtime_session_bridge_zero_write",
    "render_lived_companion_context",
    "strip_injected_turn_envelope",
    "visible_tools_for_scene",
]
