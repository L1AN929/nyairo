"""Minimal regression for the native Windows launcher (scripts/windows_runtime.py).

Covers only what the launcher owns: doctor reports, gateway command/environment
construction, fail-closed startup paths, and the per-profile single-writer lock.
It does not start a real gateway; that smoke lives in the task report.

Run with: python -X utf8 -m unittest discover -s tests -p test_windows_runtime.py
"""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "windows_runtime.py"


def load_module():
    spec = importlib.util.spec_from_file_location("windows_runtime", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


mod = load_module()


def make_synthetic_root(base: Path, *, with_launcher=True) -> Path:
    root = base / "backend"
    hermes = root / "vendor" / "hermes"
    hermes.mkdir(parents=True)
    (hermes / "pyproject.toml").write_text("[project]\nname='hermes'\n", encoding="utf-8")
    if with_launcher:
        venv = hermes / ".venv"
        if os.name == "nt":
            launcher = venv / "Scripts" / "hermes.exe"
        else:
            launcher = venv / "bin" / "hermes"
        launcher.parent.mkdir(parents=True)
        launcher.write_text("", encoding="utf-8")
    return root


def make_profile(base: Path, *, port=8642) -> Path:
    profile = base / "profile"
    (profile / "chiyo").mkdir(parents=True)
    (profile / "plugins" / "chiyo").mkdir(parents=True)
    (profile / "chiyo" / "config.json").write_text(
        json.dumps({"gateway_bindings": {"api_server": ["agent:main:api_server:dm:local-owner"]}}),
        encoding="utf-8",
    )
    (profile / "config.yaml").write_text(
        "context:\n"
        "  engine: chiyo\n"
        "gateway:\n"
        "  api_server:\n"
        "    enabled: true\n"
        "    host: 127.0.0.1\n"
        f"    port: {port}\n",
        encoding="utf-8",
    )
    (profile / ".env").write_text("API_SERVER_KEY=" + "k" * 32 + "\n", encoding="utf-8")
    return profile


class LauncherTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)

    def run_launcher(self, *args):
        return subprocess.run(
            [sys.executable, "-X", "utf8", str(SCRIPT), *args],
            capture_output=True,
            text=True,
            timeout=120,
        )

    def test_help_exits_zero(self):
        result = self.run_launcher("--help")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("doctor", result.stdout)
        self.assertIn("gateway", result.stdout)

    def test_doctor_accepts_complete_layout(self):
        root = make_synthetic_root(self.base)
        profile = make_profile(self.base, port=8642)
        proc = self.run_launcher(
            "doctor", "--root", str(root), "--profile", str(profile), "--python", sys.executable
        )
        self.assertEqual(proc.stdout and json.loads(proc.stdout)["ok"], True, proc.stdout or proc.stderr)
        self.assertEqual(proc.returncode, 0)
        report = json.loads(proc.stdout)
        self.assertEqual(report["gateway"]["port"], 8642)
        self.assertTrue(report["profile_outside_root"])
        self.assertEqual(report["errors"], [])

    def test_doctor_fails_when_interpreter_missing(self):
        root = make_synthetic_root(self.base)
        profile = make_profile(self.base)
        missing = self.base / "no-such-python.exe"
        proc = self.run_launcher(
            "doctor", "--root", str(root), "--profile", str(profile), "--python", str(missing)
        )
        self.assertEqual(proc.returncode, 1)
        report = json.loads(proc.stdout)
        self.assertFalse(report["ok"])
        self.assertTrue(any(c["name"] == "interpreter" and not c["ok"] for c in report["checks"]))

    def test_doctor_rejects_incomplete_profile(self):
        root = make_synthetic_root(self.base)
        empty = self.base / "empty-profile"
        empty.mkdir()
        proc = self.run_launcher(
            "doctor", "--root", str(root), "--profile", str(empty), "--python", sys.executable
        )
        self.assertEqual(proc.returncode, 1)
        report = json.loads(proc.stdout)
        failed = {c["name"] for c in report["checks"] if not c["ok"]}
        self.assertIn("gateway_api_server", failed)
        self.assertIn("profile_chiyo_config", failed)

    def test_gateway_refuses_unprepared_profile(self):
        root = make_synthetic_root(self.base)
        missing = self.base / "missing-profile"
        proc = self.run_launcher("gateway", "--root", str(root), "--profile", str(missing))
        self.assertEqual(proc.returncode, 4, proc.stderr)
        self.assertEqual(json.loads(proc.stderr.strip().splitlines()[-1])["ok"], False)

    def test_gateway_environment_preserves_port_and_key(self):
        root = self.base / "backend"
        profile = self.base / "profile"
        env = mod.gateway_environment(
            root,
            profile,
            {
                "PATH": os.environ.get("PATH", ""),
                "PYTHONPATH": "elsewhere",
                "API_SERVER_PORT": "9999",
                "API_SERVER_KEY": "keep-me",
                "NO_PROXY": "corp.example",
            },
        )
        self.assertEqual(env["HERMES_HOME"], str(profile))
        self.assertIn(str(root), env["PYTHONPATH"].split(os.pathsep))
        self.assertIn("elsewhere", env["PYTHONPATH"].split(os.pathsep))
        self.assertEqual(env["API_SERVER_PORT"], "9999")
        self.assertEqual(env["API_SERVER_KEY"], "keep-me")
        self.assertIn("127.0.0.1", env["NO_PROXY"].split(","))
        self.assertIn("corp.example", env["NO_PROXY"].split(","))

    def test_gateway_command_appends_extra_args(self):
        root = make_synthetic_root(self.base)
        cmd = mod.gateway_command(root, ["--verbose"])
        self.assertIsNotNone(cmd)
        self.assertEqual(cmd[-3:], ["gateway", "run", "--verbose"])

    def test_profile_lock_is_single_writer(self):
        profile = self.base / "profile"
        profile.mkdir()
        first = mod.ProfileLock(profile)
        second = mod.ProfileLock(profile)
        self.assertTrue(first.acquire())
        try:
            self.assertFalse(second.acquire())
        finally:
            first.release()
        self.assertTrue(second.acquire())
        second.release()

    def test_mini_yaml_fallback_reads_gateway_block(self):
        text = (
            "context:\n  engine: chiyo\n"
            "gateway:\n  api_server:\n    enabled: true\n    host: 127.0.0.1\n    port: 8650\n"
        )
        api = mod._mini_yaml_gateway(text)
        self.assertEqual(api["enabled"], "true")
        self.assertEqual(api["host"], "127.0.0.1")
        self.assertEqual(api["port"], "8650")


if __name__ == "__main__":
    unittest.main()
