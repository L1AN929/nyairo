# 原生 Windows 日常 Life 运行时的两处平台守卫（2026-12-02）

## Problem

把 v0.9.2 的日常实例放到原生 Windows（非 WSL）用同一套 `components/native`
运行时跑 `live_day.run_segment` 时，路径在真正进入 AG-1 决策之前就死在两个 POSIX 假设上：

1. `life_runtime_production.resolve_state_root` 用 `st_mode & 0o777 == 0o700` 拒绝状态根。
   原生 Windows 对**每个**目录都合成 `0o777`，`os.chmod` 只切换只读位，不存在 POSIX
   权限位，于是合法的原生状态根 100% 被 `ProductionRootRejected` 挡回。第一版兼容守卫
   直接跳过这条检查，但那样会接受任何自定义状态根，包括对其他用户可读可写的目录，
   不是 `0o700` 在原生 Windows 上的等价证明。
2. `activity_continuity._fsync_dir` 直接 `os.open(dir, O_RDONLY)`。原生 Windows 不能以
   `os.open` 打开目录（`PermissionError`），异常向上冒成 `DECISION_FAILED`，凡是需要落
   盘一次 canonical 状态的活动都在这里失败。第一版为了兼容把 `OSError` 整体吞掉，
   连 POSIX 的持久化失败也一起掩盖了。
3. `scripts/nyairo_day.py run-day` 与 `import` 共用一条 `os.name != "posix"` 的先决拒绝，
   原生 Windows 即使显式给出 `--live-model`、实例和两个边界也进不了已验证的
   `live_day.run_segment` 链路。

两处都不是业务语义问题，是同一份运行时在 Windows 上缺的兼容守卫；不修则“原生 Windows
日常时间线”无法从产品入口跑通。

## Decision

只做最小平台守卫，POSIX 行为逐字保持不变：

- `resolve_state_root`：`os.name == "nt"` 时用实际 NTFS DACL 作为 `0o700` 的等价证明，
  不再跳过检查。新增 `components/life/scripts/win_private_dir.py`，复用
  `win_owner_pipe.py` 同款 pywin32 SID 取证（`GetNamedSecurityInfo` + `ACL.GetAce`），
  只读安全描述符：所有者必须是当前用户、SYSTEM 或 Administrators；有效 allow ACE 的
  trustee 只能是当前用户、SYSTEM、Administrators 或 OWNER RIGHTS；跳过
  `INHERIT_ONLY`，继承但实际生效的跨用户条目仍然拒绝；NULL DACL 或读不到安全描述符
  一律失败关闭。新建目录用 `mkdir(mode=0o700)`（Python 3.13 在 Windows 上落成只有
  SYSTEM/Administrators/OWNER RIGHTS 的 protected DACL）；**已有目录只读不写**，被拒时
  不重写任何 ACL。POSIX 仍执行原 `0o700` 精确校验（抽成纯函数 `_posix_mode_is_private`
  便于在任意主机上负控）。
- `_fsync_dir`：只把 `os.name == "nt"` 分支变成无操作；POSIX 恢复原来的
  `os.open`/`os.fsync`，错误照旧向调用方传播。
- `scripts/nyairo_day.py`：只放宽 `cmd_run_day` 的平台先决到 `("posix", "nt")`；显式
  `--live-model`、实例校验、两个 runtime bounds、switch、模型配置和请求上限全部保留。
  `import` 与 `init` 仍保持 POSIX-only。

不新增依赖、不改任何状态格式或对外协议；Windows 分支只在 `os.name == "nt"` 时加载
pywin32，POSIX 不引入该依赖。

## Alternatives considered

- **在调用方把 Windows 状态根 chmod 成 0o700**：最强的理由是“让现有精确校验原样通过，
  不改校验逻辑”。否决：Windows 上 `st_mode` 仍合成 `0o777`，chmod 只改只读位，校验永远
  不会通过；这是平台事实，不是权限配置问题。
- **`os.name == "nt"` 时直接跳过 `0o700` 校验**（第一版守卫）：最强理由是“权限位在
  Windows 无意义，跳过最简单，也不碰任何 ACL”。否决：跳过等于把“自定义状态根”变成
  “任意目录都行”，跨用户可读可写的根也会被接受；`0o700` 的语义是“只有本人可进”，
  原生 Windows 的等价事实是 DACL，而不是没有检查。
- **把 `0o700` 校验整体删掉**：最强理由是“POSIX 位与 Windows ACL 根本无法统一”。否决：
  POSIX 上这是真实的防误用边界，删掉会放松 Linux/WSL 的安全约束，超出兼容范围。
- **在 Windows 上把已有目录的 ACL 重写成私有**：最强理由是“自动修好最省用户操作”。
  否决：`resolve_state_root` 是只读校验入口，静默改已有目录的安全描述符会掩盖原有
  跨用户暴露，也可能破坏用户刻意配置的访问；已有目录只报告拒绝。
- **`_fsync_dir` 继续用 `OSError` 整体兜底**：最强理由是“一个分支覆盖所有平台差异”。
  否决：它连 POSIX 的持久化失败也吞掉，改变了原有错误语义；只对原生 Windows 分支
  无操作，POSIX 错误照旧上抛。

## Consequences

- 原生 Windows 上 `run_segment` 能越过这两个早期失败点，实际产出 canonical 活动状态；
  手机端 `/api/phone/today` 与 `/today/timeline` 能读到该活动与工作版本。POSIX 路径的
  拒绝与 fsync 语义未变。
- 原生 Windows 上显式 `nyairo_day.py run-day --live-model` 现在进入同一条
  `live_day.run_segment` 链路；`import`/`init` 仍 POSIX-only。
- `resolve_state_root` 现在对新建根生成 protected DACL，对已有根只做 DACL 取证；
  跨用户、NULL DACL、不可读描述符均拒绝且不修改目标。
- 仍存在的原生 Windows 缺口（均**未**在本笔记改动范围内，事实记录）：
  - `components/phone/demo.py` 的 `_reclaim_previous_generation` 用 `/proc/<pid>` 和
    `os.geteuid()` 证明旧子进程归属，原生 Windows 上两者都不存在，因此 `phone.py serve`
    在留下上一代 marker 后重启会以 `PREVIOUS_CHILD_OWNERSHIP_UNVERIFIED` 拒绝；本次烟测
    由 fixture 侧在启动 serve 前按 marker 记录、核对命令行含本实例根后停止旧子进程。
  - 决策适配器在候选较多、总 prompt 逼近 12000 字符时，`prior_experiences` 是裁剪阶梯的
    第一级，会被结构性丢弃后再发模型；这是通用产品行为，不是 Windows 缺口。
  - 内容写入器（`autonomous_life_assembly` 的 `ModelContinuationWriter`）当前未接
    `experience_provider`；旧记忆经 `REVIEW_FROM_EXPERIENCE` 工作项路径进入写入器 prompt。
  - `world_action_authorization._save` 的 `os.replace` 在原生 Windows 上若目标正被并发
    只读打开可能 `WinError 5`；读路径不持锁，属竞态，未改。
  - `nyairo_day.py` 的 `import` / `init` 子命令仍带 `os.name != "posix"` 拒绝；原生
    Windows 的旧档入口是 `adopt`（无平台守卫）与现在的 `run-day --live-model`。
