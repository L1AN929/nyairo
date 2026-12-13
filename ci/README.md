# CI 配置说明

`.github/workflows/ci.yml` 在推送到 main、master 或 release/1.1.1、提交拉取请求或手动触发时运行选定的核心回归。完整 Hermes 测试模板保留在 `ci/templates/`。实际执行结果见对应提交的 GitHub Actions 记录。

- Linux `ubuntu-latest`（Python 3.13）下 `uv sync --frozen --project vendor/hermes --extra dev --extra messaging --extra web`；
- 核心用户路径与缺陷回归测试：`tests/test_r1_r2_memory_and_hooks.py`、`tests/test_r1_r2_life_budget_migration.py`、`tests/test_desire_mainline_grounded_progress.py`、`tests/test_v11_trust_and_injection.py`、`tests/test_context_safety.py`、`tests/test_v09_memory_recall_and_loop_fixes.py`、`tests/test_v08_storefront_and_manifest_hygiene.py`、`tests/test_bootstrap_installer.py`、`tests/test_f154_final_gaps.py`、`tests/test_forget_generation_barrier.py`、`components/native/src/tests/test_m3.py` 及 `scripts/verify_manifest.py` 与 `bash -n scripts/bootstrap.sh`。

诚实边界：上述 CI 针对 Ubuntu runner 上的合成目录与离线回归；**干净无 WSL 的 Windows 虚拟机冷安装**与**真实付费模型连续 24 小时以上挂机长测**不在此工作流中伪造执行，仍需按 `TESTING.md` 与 `docs/` 单独在对应环境验证。
