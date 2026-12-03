# Windows 原生候选恢复中断的依赖准备

## Problem

首次启动的依赖同步会先创建 `.venv/Scripts/python.exe`。下载中断后解释器仍然存在，旧的准备判断会进入建档步骤。无 WSL 的 Windows 测试客体复现了这个情况，解释器可以运行，实际导入 PyYAML 时报 `ModuleNotFoundError`。

## Decision

内置后端的启动器将依赖完成标记纳入准备条件，并在需要准备时调用 `bootstrap_windows.ps1 -EnsureDeps`。Bootstrap 使用既有 `uv sync --frozen` 和同一组 extras，在同步成功后写入 `.venv/.nyairo-deps-complete`。显式传入 `-SkipDeps` 时沿用跳过依赖的语义。

## Alternatives considered

每次启动都同步可以更早发现环境缺件，也会把依赖工具带入每次日常启动。用一次同步的完成状态识别首次准备，可以沿用候选版的启动入口和已完成的工作。

## Consequences

中断后再次启动会继续准备同一环境，依赖缓存和已有档案可以复用。Windows 离线夹具覆盖了旧流程的失败、固定依赖同步、完成标记和正常启动时跳过重复同步。
