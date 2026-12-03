#!/usr/bin/env python3
"""Native Windows runtime for the vendored NyAiro Hermes backend.

This is the thin launcher the desktop shell talks to instead of WSL:

* ``doctor --profile <abs>``  -> inspect the material a native start needs and print JSON.
* ``gateway --profile <abs>`` -> run the *same* vendored ``hermes gateway run`` in the
  foreground.  The desktop's Go supervisor owns the parent process, the port health
  check and shutdown; this process only forwards termination to the real gateway.

Port and API key are deliberately NOT invented here.  The gateway reads both from the
profile it is pointed at (``config.yaml`` ``gateway.api_server`` and ``.env``
``API_SERVER_KEY``) plus any ``API_SERVER_PORT`` / ``API_SERVER_KEY`` already exported by
the desktop launcher; we inherit that environment unchanged.

Standard library only, so ``python scripts/windows_runtime.py`` works with whatever
Python the desktop finds.  Run with ``python -X utf8`` to keep Chinese paths intact.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

# The backend root is the checkout that contains this script.
ROOT = Path(__file__).resolve().parents[1]

MIN_API_KEY_LEN = 16
LOCK_NAME = ".nyairo-gateway.lock"
LOOPBACK = ("127.0.0.1", "localhost", "::1")


# --------------------------------------------------------------------------- paths


def backend_root(override: str | None = None) -> Path:
    return Path(override).expanduser().resolve() if override else ROOT


def default_python(root: Path) -> Path:
    """Vendored interpreter path: ``Scripts`` on Windows, ``bin`` elsewhere."""
    if os.name == "nt":
        return root / "vendor" / "hermes" / ".venv" / "Scripts" / "python.exe"
    return root / "vendor" / "hermes" / ".venv" / "bin" / "python"


def resolve_python(root: Path, override: str | None = None) -> Path:
    return Path(override).expanduser().resolve() if override else default_python(root)


def hermes_launcher(root: Path) -> list[str] | None:
    """Command prefix for the vendored ``hermes`` CLI, or ``None`` if absent."""
    venv = root / "vendor" / "hermes" / ".venv"
    if os.name == "nt":
        exe = venv / "Scripts" / "hermes.exe"
    else:
        exe = venv / "bin" / "hermes"
    if exe.exists():
        return [str(exe)]
    # Fall back to the module entry point; it is the same ``hermes_cli.main``.
    py = resolve_python(root)
    if py.exists():
        return [str(py), "-m", "hermes_cli.main"]
    return None


# ------------------------------------------------------------------ profile reading


def _mini_yaml_gateway(text: str) -> dict[str, Any]:
    """Fallback reader for ``gateway.api_server`` when PyYAML is unavailable.

    Only the handful of scalar keys the doctor needs; indentation based, no dependency.
    """
    out: dict[str, Any] = {}
    in_gateway = False
    in_api = False
    for raw in text.splitlines():
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        key, _, value = raw.strip().partition(":")
        value = value.strip().strip("'\"")
        if indent == 0:
            in_gateway = key == "gateway"
            in_api = False
            continue
        if not in_gateway:
            continue
        if indent <= 2:
            in_api = key == "api_server"
            continue
        if in_api and indent > 2 and value:
            out[key] = value
    return out


def read_gateway_config(profile: Path) -> tuple[dict[str, Any], str | None]:
    """Return ``(gateway_api_server_dict, error)`` for the profile's config.yaml."""
    config_yaml = profile / "config.yaml"
    if not config_yaml.is_file():
        return {}, f"missing {config_yaml}"
    try:
        text = config_yaml.read_text(encoding="utf-8")
    except OSError as exc:
        return {}, f"cannot read {config_yaml}: {exc}"
    try:
        import yaml  # type: ignore

        doc = yaml.safe_load(text) or {}
        gateway = doc.get("gateway") if isinstance(doc, dict) else None
        api = gateway.get("api_server") if isinstance(gateway, dict) else None
        return (dict(api) if isinstance(api, dict) else {}), None
    except ImportError:
        return _mini_yaml_gateway(text), None
    except Exception as exc:  # malformed YAML must not crash the doctor
        return {}, f"config.yaml not parseable: {type(exc).__name__}"


def read_env_key(profile: Path) -> tuple[bool, int]:
    """Return ``(present, length)`` for API_SERVER_KEY in the profile's .env."""
    env_file = profile / ".env"
    try:
        lines = env_file.read_text(encoding="utf-8").splitlines()
    except OSError:
        return False, 0
    for line in lines:
        if line.startswith("API_SERVER_KEY="):
            return (value := line.split("=", 1)[1].strip()) != "", len(value)
    return False, 0


def read_binding(profile: Path) -> bool:
    """True when chiyo/config.json registers at least one api_server DM session."""
    config_json = profile / "chiyo" / "config.json"
    try:
        doc = json.loads(config_json.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    bindings = doc.get("gateway_bindings") if isinstance(doc, dict) else None
    keys = bindings.get("api_server") if isinstance(bindings, dict) else None
    return isinstance(keys, list) and any(str(k).strip() for k in keys)


def interpreter_version(python: Path) -> str | None:
    if not python.is_file():
        return None
    try:
        out = subprocess.run(
            [str(python), "-c", "import sys;print('{}.{}.{}'.format(*sys.version_info))"],
            capture_output=True,
            text=True,
            timeout=20,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout.strip() if out.returncode == 0 else None


# ------------------------------------------------------------------------ doctor


def _check(checks: list[dict[str, Any]], name: str, ok: bool, detail: str = "") -> bool:
    checks.append({"name": name, "ok": bool(ok), "detail": detail})
    return bool(ok)


def doctor(root: Path, profile: Path, python: Path) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []

    hermes_dir = root / "vendor" / "hermes"
    _check(checks, "root", root.is_dir(), str(root))
    _check(checks, "vendor_hermes", (hermes_dir / "pyproject.toml").is_file(), str(hermes_dir))

    version = interpreter_version(python)
    _check(checks, "interpreter", version is not None, f"{python}" + (f" ({version})" if version else ""))

    launcher = hermes_launcher(root)
    _check(checks, "hermes_launcher", launcher is not None, " ".join(launcher) if launcher else "not found")

    profile_ok = profile.is_absolute() and profile.is_dir()
    _check(checks, "profile_dir", profile_ok, str(profile))

    chiyo_cfg = profile / "chiyo" / "config.json"
    chiyo_ok = chiyo_cfg.is_file()
    if chiyo_ok:
        try:
            json.loads(chiyo_cfg.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            chiyo_ok = False
    _check(checks, "profile_chiyo_config", chiyo_ok, str(chiyo_cfg))

    _check(checks, "profile_plugin", (profile / "plugins" / "chiyo").is_dir(), str(profile / "plugins" / "chiyo"))

    api, cfg_error = read_gateway_config(profile)
    port_raw = api.get("port")
    try:
        port = int(port_raw) if port_raw is not None else 0
    except (TypeError, ValueError):
        port = 0
    enabled = str(api.get("enabled", "")).strip().lower() in {"true", "1", "yes", "on"}
    host = str(api.get("host", "")).strip()
    _check(
        checks,
        "gateway_api_server",
        cfg_error is None and enabled and 0 < port < 65536 and bool(host),
        cfg_error or f"enabled={enabled} host={host or '?'} port={port or '?'}",
    )

    key_present, key_len = read_env_key(profile)
    _check(checks, "api_server_key", key_present and key_len >= MIN_API_KEY_LEN, f"present={key_present} length={key_len}")

    _check(checks, "gateway_binding", read_binding(profile), "chiyo gateway_bindings.api_server")

    ok = all(c["ok"] for c in checks)
    return {
        "ok": ok,
        "platform": sys.platform,
        "root": str(root),
        "profile": str(profile),
        "python": str(python),
        "python_version": version,
        "hermes_launcher": launcher,
        "gateway": {"enabled": enabled, "host": host, "port": port},
        "profile_outside_root": not _is_within(profile, root),
        "checks": checks,
        "errors": [c["detail"] for c in checks if not c["ok"]],
    }


def _is_within(path: Path, parent: Path) -> bool:
    try:
        path.resolve().relative_to(parent.resolve())
        return True
    except (ValueError, OSError):
        return False


# ----------------------------------------------------------------------- gateway


class ProfileLock:
    """Advisory single-writer lock for one profile's gateway.

    The OS releases it when the process exits, so a crashed launcher leaves no
    stale lock to clean up.  Fail closed: a second writer never starts.
    """

    def __init__(self, profile: Path):
        self.path = profile / LOCK_NAME
        self._fd: int | None = None

    def acquire(self) -> bool:
        try:
            fd = os.open(self.path, os.O_CREAT | os.O_RDWR, 0o600)
        except OSError:
            return False
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            os.close(fd)
            return False
        self._fd = fd
        return True

    def release(self) -> None:
        if self._fd is None:
            return
        try:
            if os.name == "nt":
                import msvcrt

                os.lseek(self._fd, 0, os.SEEK_SET)
                msvcrt.locking(self._fd, msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(self._fd, fcntl.LOCK_UN)
        except OSError:
            pass
        try:
            os.close(self._fd)
        finally:
            self._fd = None


def gateway_environment(root: Path, profile: Path, base: dict[str, str] | None = None) -> dict[str, str]:
    """Environment for the gateway. Existing port/key variables are preserved."""
    env = dict(base if base is not None else os.environ)
    env["HERMES_HOME"] = str(profile)
    root_str = str(root)
    existing = env.get("PYTHONPATH", "")
    parts = [p for p in existing.split(os.pathsep) if p]
    if root_str not in parts:
        parts.insert(0, root_str)
    env["PYTHONPATH"] = os.pathsep.join(parts)
    # Loopback traffic must not detour through a user proxy.
    for name in ("NO_PROXY", "no_proxy"):
        entries = [e for e in env.get(name, "").split(",") if e]
        for host in LOOPBACK:
            if host not in entries:
                entries.append(host)
        env[name] = ",".join(entries)
    return env


def gateway_command(root: Path, extra: list[str] | None = None) -> list[str] | None:
    launcher = hermes_launcher(root)
    if launcher is None:
        return None
    return [*launcher, "gateway", "run", *(extra or [])]


def run_gateway(root: Path, profile: Path, extra: list[str] | None = None) -> int:
    cmd = gateway_command(root, extra)
    if cmd is None:
        _fail("hermes launcher not found; run scripts/bootstrap_windows.ps1 first", 3)
        return 3
    if not profile.is_dir() or not (profile / "chiyo" / "config.json").is_file():
        _fail(f"profile is not prepared: {profile}", 4)
        return 4

    lock = ProfileLock(profile)
    if not lock.acquire():
        _fail(f"another gateway already owns {profile}", 2)
        return 2

    env = gateway_environment(root, profile)
    _log(f"starting {' '.join(cmd)} (HERMES_HOME={profile})")
    try:
        child = subprocess.Popen(cmd, cwd=str(root), env=env)
    except OSError as exc:
        lock.release()
        _fail(f"could not start gateway: {exc}", 5)
        return 5

    _attach_windows_job(child)
    _install_signal_forwarders(child)
    try:
        return child.wait()
    except KeyboardInterrupt:
        _terminate(child)
        return child.wait()
    finally:
        lock.release()


#: Kept alive for the process lifetime; the OS closes it on exit, which (with
#: KILL_ON_JOB_CLOSE) takes the gateway down even if the parent is force-killed.
_JOB_HANDLES: list[Any] = []


def _attach_windows_job(child: subprocess.Popen) -> None:
    """Make the gateway die with this launcher (Windows Job Object).

    Go may close us with ``Process.Kill`` rather than a signal; without a job the
    grandchild gateway would be orphaned.  No-op off Windows or if the call fails.
    """
    if os.name != "nt":
        return
    try:
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        job = kernel32.CreateJobObjectW(None, None)
        if not job:
            return

        class IO_COUNTERS(ctypes.Structure):
            _fields_ = [
                ("ReadOperationCount", ctypes.c_uint64),
                ("WriteOperationCount", ctypes.c_uint64),
                ("OtherOperationCount", ctypes.c_uint64),
                ("ReadTransferCount", ctypes.c_uint64),
                ("WriteTransferCount", ctypes.c_uint64),
                ("OtherTransferCount", ctypes.c_uint64),
            ]

        class JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
            _fields_ = [
                ("PerProcessUserTimeLimit", ctypes.c_int64),
                ("PerJobUserTimeLimit", ctypes.c_int64),
                ("LimitFlags", ctypes.c_uint32),
                ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t),
                ("ActiveProcessLimit", ctypes.c_uint32),
                ("Affinity", ctypes.c_size_t),
                ("PriorityClass", ctypes.c_uint32),
                ("SchedulingClass", ctypes.c_uint32),
            ]

        class JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
            _fields_ = [
                ("BasicLimitInformation", JOBOBJECT_BASIC_LIMIT_INFORMATION),
                ("IoInfo", IO_COUNTERS),
                ("ProcessMemoryLimit", ctypes.c_size_t),
                ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t),
                ("PeakJobMemoryUsed", ctypes.c_size_t),
            ]

        JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000
        JobObjectExtendedLimitInformation = 9
        info = JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
        info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not kernel32.SetInformationJobObject(
            job, JobObjectExtendedLimitInformation, ctypes.byref(info), ctypes.sizeof(info)
        ):
            kernel32.CloseHandle(job)
            return
        if not kernel32.AssignProcessToJobObject(job, wintypes.HANDLE(int(child._handle))):
            kernel32.CloseHandle(job)
            return
        _JOB_HANDLES.append(job)
    except Exception:
        # A failed job attach must not block startup; the desktop can still tree-kill.
        pass


def _install_signal_forwarders(child: subprocess.Popen) -> None:
    import signal

    def forward(signum, _frame):
        _terminate(child)

    for name in ("SIGTERM", "SIGINT", "SIGBREAK"):
        sig = getattr(signal, name, None)
        if sig is not None:
            try:
                signal.signal(sig, forward)
            except (OSError, ValueError):
                pass


def _terminate(child: subprocess.Popen) -> None:
    if child.poll() is not None:
        return
    try:
        child.terminate()
    except OSError:
        pass
    try:
        child.wait(timeout=15)
    except subprocess.TimeoutExpired:
        child.kill()


def _log(message: str) -> None:
    sys.stderr.write(f"[windows_runtime] {message}\n")
    sys.stderr.flush()


def _fail(message: str, code: int) -> None:
    sys.stderr.write(json.dumps({"ok": False, "error": message}, ensure_ascii=False) + "\n")
    sys.stderr.flush()


# --------------------------------------------------------------------------- cli


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Native Windows launcher/doctor for the vendored NyAiro Hermes backend.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "examples:\n"
            "  python -X utf8 scripts/windows_runtime.py doctor --profile C:\\Users\\me\\.nyairo\n"
            "  python -X utf8 scripts/windows_runtime.py gateway --profile C:\\Users\\me\\.nyairo\n"
        ),
    )
    sub = parser.add_subparsers(dest="command", required=True)

    doctor_p = sub.add_parser("doctor", help="check native runtime material; prints JSON")
    doctor_p.add_argument("--root", default="", help="backend root (default: checkout containing this script)")
    doctor_p.add_argument("--profile", required=True, help="absolute path to the personal profile")
    doctor_p.add_argument("--python", help="override the vendored interpreter path")

    gw_p = sub.add_parser("gateway", help="run the vendored Hermes gateway in the foreground")
    gw_p.add_argument("--root", default="", help="backend root (default: checkout containing this script)")
    gw_p.add_argument("--profile", required=True, help="absolute path to the personal profile")
    gw_p.add_argument("--python", help="override the vendored interpreter path")
    gw_p.add_argument("args", nargs=argparse.REMAINDER, help="extra arguments passed to `hermes gateway run`")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    root = backend_root(args.root)
    profile = Path(args.profile).expanduser()

    if args.command == "doctor":
        python = resolve_python(root, args.python)
        report = doctor(root, profile, python)
        sys.stdout.write(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
        sys.stdout.flush()
        return 0 if report["ok"] else 1

    if args.command == "gateway":
        extra = list(args.args)
        if extra and extra[0] == "--":
            extra = extra[1:]
        return run_gateway(root, profile.resolve(), extra)

    parser.error("unknown command")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
