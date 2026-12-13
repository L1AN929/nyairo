# 更新 nyairo 和配套 Hermes

Windows 原生桌面端用户可在应用内「设置 → 更新」检查并一键下载更新（只替换 `%LOCALAPPDATA%\Programs\nyairo` 下的客户端文件，不动 WSL 2 内的 `~/.nyairo-rc1` 与 `~/.nyairo-day` 个人数据）。Linux 与 Windows WSL 2 命令行用户可使用统一更新入口 `nyairo update`，整包更新 nyairo 及随包适配的内置 Hermes，不会单独拉取上游未适配的开发分支。

Windows 桌面端从官网读取 `latest.json` 和 `latest.json.sig`，使用内置 Ed25519 公钥验证清单，并在私有暂存目录核对大小与 SHA-256；Linux / WSL 端 `nyairo update` 与 `install.sh` 同样先核对 `.sha256.sig` Ed25519 发布签名再下载压缩包。

## 当前稳定版本 v1.1.2

`v1.1.2` 正式收拢「街区日常与活动接续」体验，并修复了 `v1.1.1` 预发布测试中暴露的 72 小时日常连续性、街区店主卡片交付、旅行箱迁移后读取和物件遮挡一致性等问题。Windows 桌面安装器为 `nyairo-1.1.2-setup.exe`，Linux / WSL 后端发行包为 `nyairo-v1.1.2.zip`（附 `.sha256` 与 `.sha256.sig`）。详细更新内容以官网更新说明及本版 GitHub Release 为准。

升级前先退出聊天、消息网关和附加服务：Windows 桌面端用户请使用「本地完整快照备份（`.tar.gz`）」或备份 WSL 内的实际 `chat_profile`（默认 `~/.nyairo-rc1`）与 `day_root`（默认 `~/.nyairo-day`）目录；命令行用户备份原有 `~/.nyairo` 个人目录。注意 `.nyairo-suitcase.zip` 旅行箱仅含脱敏选择性切片与 `SOUL.md`，不包含完整聊天数据库与 Native M0 原始记忆库，不能替代完整快照备份。已登记的 Linux / WSL 用户可运行下面的命令：

```bash
~/.local/bin/nyairo update
```

Windows 用户可在应用内「设置 → 更新」直接检查并升级，也可从 [nyairo.com](https://nyairo.com/) 或 [GitHub Releases v1.1.2](https://github.com/L1AN929/nyairo/releases/download/v1.1.2/nyairo-1.1.2-setup.exe) 下载 `nyairo-1.1.2-setup.exe` 覆盖安装，核对公布的 `.sha256` 校验文件，确认运行程序目录指向已升级后端、个人存档目录仍指向原存档。后端需要手动迁移时，沿用下方迁移流程并将 `NEW` 和 ZIP 文件名设为 `v1.1.2`。

### 历史发行说明 · v1.1.0 与 v1.1.1（预发布）

`v1.1.1` 预发布与 `v1.1.0` 的可信度修复与日常互动记录均保留在各自发行说明中；历史版本的标签与附件保持原样。

默认 `candidate` 频道包含公开候选版与稳定版。希望只跟随稳定发行时，运行 `nyairo update --channel stable`。`v1.0.2`、`v1.0.1`、`v1.0.0`、`v0.9.2` 及更早版本的标签、ZIP、安装器和历史说明继续保留。

## 历史升级说明 · v0.9.2

`v0.9.2` 是历史 GitHub prerelease 公开测试版（不是正式稳定版）。默认频道 `candidate` 会选到最新公开测试版；`--channel stable` 会跳过预发布版本。历史版本（`v0.9.1`、`v0.9.0`、`v0.8.0`、`v0.7.0`、`v0.6.0`、`v0.5.1`、`v0.4.0`、`v0.3.0`、`v0.2.0-rc3`）标签、ZIP 与安装包保持原样归档；如需固定安装某一历史版本，可使用 `~/.local/bin/nyairo update --version v0.8.0`。

升级前请先按下面「更新过程中会保留什么」一节备份实际个人数据目录（命令行用户为 `~/.nyairo`；Windows 桌面端默认分为 `~/.nyairo-rc1` 与 `~/.nyairo-day`，注意桌面端内置 `.tar.gz` 快照排除 `.env`/`config.yaml` 等凭据，跨机恢复后需重填密钥，而 `.nyairo-suitcase.zip` 仅含脱敏选择性切片与 `SOUL.md`、不含完整聊天库与 Native M0 记忆库，不能替代完整快照），升级完成后确认聊天、人设与长期记忆正常可用。

### Windows 桌面端从 v0.9.0 升到 v0.9.2

v0.9.0 自带的更新器无法识别 `v0.9.2` 这种版本号。请在桌面端打开「设置 → 环境与诊断 → 展开高级 WSL 路径与端口配置」，记下运行程序目录和个人存档目录。完全退出旧桌面端，关闭该 WSL 实例的 nyairo 网关和附加服务，再安装 v0.9.2 Windows 客户端。

从 [v0.9.2 发行页](https://github.com/L1AN929/nyairo/releases/tag/v0.9.2)下载后端 ZIP 和同名 `.sha256` 文件。在对应的 WSL 发行版里进入下载目录，校验 ZIP 后，将它解压到一个尚不存在的程序目录。下方以默认路径为例，请按实际路径填写。

```bash
OLD="$HOME/nyairo-v051"
NEW="$HOME/.local/share/nyairo/releases/v0.9.2"
export HERMES_HOME="$HOME/.nyairo-rc1"
sha256sum -c nyairo-v0.9.2.zip.sha256 &&
  mkdir -p "$(dirname "$NEW")" && mkdir -- "$NEW" &&
  python3 -m zipfile -e nyairo-v0.9.2.zip "$NEW" &&
  python3 -B "$NEW/scripts/verify_manifest.py" --root "$NEW" &&
  bash "$NEW/scripts/update.sh" --migrate-from "$OLD"
```

更新成功后，重新打开桌面端。新客户端会为匹配的 WSL 实例选中已迁移的程序目录，继续使用原个人存档。若手动指定过程序路径或使用自定义的更新状态目录，请在桌面设置中核对运行程序目录，必要时改为 `NEW`，并保留原个人存档目录。确认原会话和设置可读后，保留更新器报告中的备份位置。

从 v0.9.1 升级时，已登记的 WSL 用户可在停止服务后运行 `~/.local/bin/nyairo update --version v0.9.2`。桌面端仍需安装 v0.9.2 Windows 客户端。

## 已经装好 rc6：以后只输入这一条

先退出聊天，停止自己的消息网关和正在运行的 World、Supply 等附加服务。在平时使用 nyairo 的 **Ubuntu / Linux 终端**里输入：

```bash
~/.local/bin/nyairo update
```

统一入口已经记住首次登记的个人目录。引导安装默认是 `$HOME/.nyairo`；手动教程使用 `$HOME/.chiyo-v1`。账号、模型、人设、聊天和记忆继续使用原来的数据，不需要重新创建。要明确选择另一套个人数据时，先运行 `export HERMES_HOME="你的个人目录完整路径"`。

默认检查当前最新的公开体验候选。可以用 `~/.local/bin/nyairo update --channel stable` 只选择稳定版。

成功时会显示“已更新到……”、配套 Hermes 版本和备份位置。没有新版本时，只显示当前与可用版本。之后用 `~/.local/bin/nyairo` 开始聊天，或用 `~/.local/bin/nyairo gateway run` 启动机器人。

只想看看有没有更新，可以输入：

```bash
~/.local/bin/nyairo update --check
```

若 `nyairo` 已在你的命令搜索路径里，后续也可以直接写 `nyairo update`。

## 现在还在使用 rc5：接入一次，以后就方便了

rc5 没有这个入口。先退出聊天并停止自己的服务，确认原来的个人目录还在。不要重跑创建个人设置的脚本。

下面以旧程序在 `$HOME/apps/chiyo-v0.1`、个人数据在 `$HOME/.chiyo-v1` 为例。在 **Ubuntu / Linux 终端**输入：

```bash
export HERMES_HOME="$HOME/.chiyo-v1"
git clone --branch v0.1.0-rc6 --depth 1 https://github.com/L1AN929/nyairo.git "$HOME/apps/nyairo-rc6"
cd "$HOME/apps/nyairo-rc6"
bash scripts/update.sh --migrate-from "$HOME/apps/chiyo-v0.1"
```

新目录必须尚不存在。最后一条命令会检查两份程序、安装新依赖、备份个人目录、更新标准插件副本并切换入口。原来的程序目录保留，可用于回退。ZIP 用户也可以把 **Release 附件中的** `nyairo-v0.1.0-rc6.zip` 校验后解压到新目录，再执行同一条迁移命令。

如果用旧的引导安装器装过 rc5，个人目录改用 `$HOME/.nyairo`，旧程序路径改用 `$HOME/.local/share/nyairo/releases/v0.1.0-rc5`。迁移时明确使用这两个实际路径，别再创建第二份个人设置。

旧源码必须能通过其发行清单校验；测试缓存和自己的源码修改都会使严格校验拒绝迁移。不要为了通过校验删除个人数据。有源码修改时先保留自己的整个程序目录，再使用手动升级方式核对改动。

rc4 和更早版本还涉及隐私授权调整，没有自动迁移承诺，请先按 [隐私修复说明](docs/audits/PRIVACY_REVIEW.md) 升级到 rc5，或使用手动升级方式。macOS 与原生 Windows 尚未完成统一更新验证，继续按原来的手动方式操作。

## 更新过程中会保留什么

- 新版放到独立目录，依赖安装和离线插件检查成功后才切换。Git 下载与 ZIP 下载的用户以后使用同一个更新入口。
- 切换前备份当前个人目录，以及这个账号下已登记、带有标准 nyairo 插件的 Hermes 命名个人目录。备份包括 `SOUL.md`、配置、密钥、聊天数据库、记忆与账本，保存在只有当前账号可访问的更新目录中。
- 默认 `~/.hermes` 归档不会递归复制它下面独立管理的 `profiles/` 集合；已选中的命名个人目录会分别进入自己的归档，未选中的档案不会被复制。
- 更新只替换标准的 `plugins/chiyo` 副本，不重建个人设置，不改写人设，不重置账号绑定或权限。其他插件不更新。这个插件若有自己的修改，会拒绝覆盖。
- 检测到程序还在运行，会提示先停止；不会猜测并停止机器上其他人的服务。通过统一入口启动的程序还会持有运行锁，避免切换时又启动聊天。
- 下载损坏、清单不完整、依赖失败或数据格式不兼容，会停止更新。插件切换失败会恢复旧副本；断电等中断会留下记录，恢复前统一入口拒绝启动。

World / Supply 独立服务目录、个人目录里链接到外部的文件，以及自定义的外部数据根，不包含在这份备份中。它们的程序和数据也不会被这条命令替换；请按各自章节停机、单独备份和升级。这条命令不负责安装后台服务或自动重启它们。

备份会占用空间；旧程序、已下载的候选目录和备份不会自动删除。确认新版工作正常后，再自行整理不需要的旧版本。

## 出问题时退回上一版

先停止新程序和自己的附加服务，再输入：

```bash
~/.local/bin/nyairo update --rollback
```

它会退回上一版程序和相应的标准插件，**保留现在的数据**。升级后新增的聊天不会被旧备份覆盖。若以后某个版本改变了数据格式，更新器会拒绝直接回退，并要求按该版本的专门迁移说明处理。

若提示上次更新中断，先输入：

```bash
~/.local/bin/nyairo update --recover
```

这条只恢复中断的插件切换，不下载新版、不恢复旧聊天数据库。

需要指定一个已发布且带有完整附件的版本时，使用 `~/.local/bin/nyairo update --version v0.1.0-rc6`。

## 已经设置了开机启动

只进入新目录，不会改变原来的后台服务。接入统一入口后，把自己服务里的 `ExecStart` 改为固定入口，例如：

```ini
Environment=HERMES_HOME=/home/你的账号/.chiyo-v1
ExecStart=/home/你的账号/.local/bin/nyairo gateway run
```

把“你的账号”换成实际账号，保留自己原来的服务用户和其他设置。`WorkingDirectory` 使用一个一直存在的目录，例如 `/home/你的账号`；删除旧的、指向某个版本源码目录的 `PYTHONPATH` 设置，统一入口会设置正确路径。

修改完成后，按你的服务是用户服务还是系统服务运行相应的 `systemctl daemon-reload` 或 `sudo systemctl daemon-reload`。每次更新前停止这项服务，更新成功后再启动同一项服务。独立 World / Supply 服务仍使用自己的固定路径。

## Hermes 为什么不能另外更新

rc6 的内置 Hermes 仍是 **0.21.0**，固定提交 `67807e64a66044db9e0a641d98c68a35c1760589`，加上 nyairo 的接线与修复。这里修好的是整包更新机制，并没有把新版 Hermes 的兼容性当成已经完成。

已检查上游公开标签 `v2026.9.24`（Hermes 0.21.5）的源码差异。旧有补丁中有多处冲突、部分测试文件被移除，因此这个版本尚未进入 nyairo 发行。对它的检查是源码比较，不是运行验收。

直接运行内置 `hermes update` 时，rc6 会提示使用整包更新入口并留下拒绝记录，不再按上游安装方式覆盖宿主。普通的独立 Hermes 安装仍使用上游原有更新方式。

今后适配新版 Hermes 时，需要在隔离副本重做补丁、检查真实插件与命令、个人权限、Memory / Life / World / Supply、普通账号安装和升级，再发布新的 nyairo 版本。**你更新 nyairo 时，就会一起收到那一版配套 Hermes，不需要自己替换宿主。**

下载的 SHA256 和清单用于检查传输和内容完整性；更新器信任这个 GitHub 仓库的发行者，它们不是独立的发布签名。
