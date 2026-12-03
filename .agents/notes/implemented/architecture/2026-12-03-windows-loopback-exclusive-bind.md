# Windows 回环监听独占绑定（2026-12-03）

## Problem

手机/Day 入口在启动时通过 `reuse_address=True` 透传到 `PhoneHTTPServer`。原项目在 POSIX
上使用该选项便于停止后尽快在同一端口重启；Windows 上同名选项含义不同，允许后绑定的 socket
绑定一个仍在监听的同端口，并可能分裂/抢走流量。原生 Windows 的无 WSL 客体上街区持续访问异常，
不能直接归因为这一项，但这个共享绑定语义是明确可修的差异。

## Decision

`components/phone/server.py::PhoneHTTPServer.server_bind` 在
`os.name == "nt"`、`allow_lan` 为 False 且 `server_address` 是回环地址
（`ipaddress.ip_address(...).is_loopback`）时：

1. 把 `allow_reuse_address` 置回 `False`，阻止 `TCPServer.server_bind` 设置 `SO_REUSEADDR`；
2. 显式 `setsockopt(SOL_SOCKET, SO_REUSEADDR, 0)`；
3. 若解释器暴露 `socket.SO_EXCLUSIVEADDRUSE`，在 bind 前设为 `1`；缺失时保持复用关闭
   （比共享绑定安全），记一条 `phone.loopback_exclusive_unavailable` 警告，不声称已独占。

之后调用原 `super().server_bind()`，复用现有 bind 路径。`allow_lan=True` 的显式 LAN 绑定
即使选择回环地址（`lan_bind_host="127.0.0.1"`）也不进入该分支，调用方原有的
`reuse_address`/socket 选项原样保留；POSIX 同理。Day 和普通 `phone serve` 共用这一个入口。

## Alternatives considered

1. **只在 Day 入口改为 `reuse_address=False`**。最强理由：改动最小，普通手机服务默认本来就
   不复用。否决原因：任务要求和同一 phone 入口一致；Windows 上任何一次显式 `reuse_address=True`
   都会重现共享绑定，入口处改只能覆盖一条调用链。
2. **不用 `SO_EXCLUSIVEADDRUSE`，仅关掉 `SO_REUSEADDR`**。最强理由：避免 Windows 上
   独占可能带来的重启等待。否决原因：普通 bind 虽然不会抢占活监听者，但无法把“端口被占用”
   变成确定的绑定期失败，且任务明确要求独占；实测同一端口在干净关闭后可立即重启（见下）。
3. **常量缺失时回退到 `SO_REUSEADDR=1`**。最强理由：保证旧解释器可启动。否决原因：那正是
   要避免的 Windows 共享语义；回退为复用关闭更保守，并在日志里如实说明没有独占保护。

## Consequences

- 新增 `tests/test_phone_loopback_exclusive_bind.py`（4 条，仅 Windows）：真实
  `PhoneHTTPServer` 在临时端口上 `SO_EXCLUSIVEADDRUSE=1`、`GET /api/phone/state` 200、
  第二个普通监听者 bind 被 `WSAEADDRINUSE(10048)` 拒绝、干净关闭后同端口重启并再次 200。
  本机 `py -3.13 -X utf8 -m unittest tests.test_phone_loopback_exclusive_bind -v` 全绿。
- 真实 Day 冒烟（仓库源码 + 本机 venv，独立临时根/端口 4430）：`start` → `RUNNING`，
  `GET /api/phone/state` 200；`stop` 后端口可 bind；同端口 `start` 再次 `RUNNING` 且 200；
  再 `stop` 后端口释放。未出现独占导致的正常重启回归。
- POSIX 路径未执行；代码只在 `os.name == "nt"` 且地址为回环时生效，Linux/macOS 参数不变。
- 显式 LAN 绑定仍沿用原参数：`allow_lan=True` 即使把 `lan_bind_host` 设成回环地址，也不会被
  独占分支接管，`reuse_address=True` 及其 `SO_REUSEADDR` 保持旧行为。`test_phone_loopback_exclusive_bind.py`
  新增一条窄测试覆盖该情形（`allow_reuse_address` 仍为 True、`SO_REUSEADDR=1`、
  `SO_EXCLUSIVEADDRUSE=0`）；Windows 上该文件复跑通过。
