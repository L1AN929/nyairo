# 2026-12-03 · Windows Day 就绪探测接住慢而正常的健康响应

## Problem

无 WSL 的 Win11 LTSC 客体上，`nyairo_day.py start` 冷首启时服务其实已经起来：
约 75 秒时 `GET /api/phone/state` 返回 HTTP 200，但客户端请求本身耗时 3.246263s。
共享的 `_port_answers()` 一律只给 1.5s，把“慢但正确”的协议响应当超时，`_wait_ready`
在 90s 总预算里反复失败，`start` 最终返回 `SERVICE_NOT_READY` 并收掉健康的子进程。
证据：`../nyairo-clean-windows/guest-owner-retry-serial.log` 中紧邻的
`UTF8_ENV_FROM_NATIVE_DESKTOP=1`、`HTTP=200 ... 3.246263`、`CLI_REASON=SERVICE_NOT_READY`。

## Decision

只给 Windows 就绪循环更长的逐次等待：新增 `WINDOWS_READY_PROBE_SECONDS = 8.0`，
`_port_answers(port, timeout=1.5)` 接受可选超时；`_wait_ready` 在 `_IS_WINDOWS` 时用
`min(8.0, 距 90s deadline 的剩余时间)`，否则保持 1.5s。探测仍是同一个真实端点
`/api/phone/state`，端口仅监听不算 ready；循环尾部 sleep 也按剩余预算截断，总时长不越界。
`_record_running` 与日常状态探测继续用默认 1.5s，POSIX 路径、协议、退出语义均不变。

## Alternatives considered

- **全局把 `_port_answers` 默认调到 8s**：会让每次状态查询/`_record_running` 在最坏情况下
  也等 8s，POSIX 与日常路径一起变慢；否决。
- **只等端口 TCP 可连接**：冷启动时端口先开、HTTP 尚未应答，会把半启动服务误判为 ready；
  实测协议响应才是判据；否决。
- **加全局启动超时或异步轮询/外部依赖**：90s 总预算已存在，问题只是单次窗口太短；
  扩写机制没有必要；否决。

## Consequences

Windows 冷首启可在 3.25s 量级的健康响应上正确判 ready，同时任何单次探测不超过 8s、
整体不超过 90s；POSIX 与日常状态探测行为逐字不变。回归用可控时钟在
`tests/test_nyairo_day_entry.py` 重现旧 1.5s 误判、验证新窗口接受 3.246263s 响应并受总预算约束。
关联 [[2026-12-03-windows-day-serve-utf8-log]]、[[2026-12-02-windows-native-day-adopt]]。
