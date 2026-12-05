# Agent Note: 长实例路径的本地 socket

Status: implemented

## Problem

嵌套实例目录使 Supply 的 Unix socket 路径超过系统长度限制，正常 init 等待后报超时。World 的 gateway/control 有相同限制。修改 TMPDIR 不能修复实例目录派生的 socket 路径。

## Decision

正常长度继续使用实例自己的 run 目录。超过 103 个文件系统编码字节时，socket 使用 `/tmp/nyairo-<euid>/<实例 run 绝对路径摘要>/`。两层目录均须为当前用户所有的真实目录且权限恰为 0700，否则拒绝。目录可在临时文件过期后按相同实例身份重建。Supply 保留每次运行的 generation，超长自定义 generation 使用摘要文件名。父子进程和实例文件使用同一个有效 socket 路径。

World 的 socket_dir_override 只改变 gateway/control 的地址，authority lease 继续使用原实例 run 目录，保持旧版本与新版本的单写者锁一致。日常入口的 stale Supply 清理同时覆盖实例目录与已验证的短目录，沿用 PID、活监听、文件类型保护。

既有 `2026-10-17-v04-phone-api-local-owner.md` 与本决定部分重叠，仍约束 generation 隔离和 World socket 的 rename 保留。本修复只扩展路径选择，服务数据与历史 socket 的生命周期沿用现有行为。历史检索未发现独立的长路径方案。

## Alternatives considered

- 缩短用户的实例路径最容易操作，但普通嵌套目录仍会再次失败，不能作为 init/start 的修复。
- 在共享 `/tmp` 直接按实例摘要创建 socket，路径更短，但缺少私有目录保护，预创建与连接可被其他用户干扰。
- 整体移动 World run 目录能少改几行，但会改变 authority lease 的位置，允许运行旧地址的进程绕过新地址的单写者锁，因此只移动 socket。

## Consequences

`tests/test_phone_long_socket_paths.py` 的四项定向用例在 Ubuntu WSL 通过，包含长实例的真实 prepare、两次 Supply owner 启动与连接、World owner 启动与 gateway 就绪，以及目录隔离、权限、过期重建和安全清理。临时目录若被系统清理，旧 socket 文件随之消失，持久实例数据保留在原目录。
