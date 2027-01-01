<div align="center">
  <a href="https://github.com/bloomsburglich-wq/outlive">
    <img src="assets/banner.svg" alt="outlive — 让长任务活过你的终端" width="100%">
  </a>

  <p><b>让长任务活过你的终端、IDE 和 AI 会话。</b></p>

  <p>
    <a href="https://github.com/bloomsburglich-wq/outlive/actions/workflows/test.yml"><img src="https://github.com/bloomsburglich-wq/outlive/actions/workflows/test.yml/badge.svg" alt="tests"></a>
    <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-3b82f6?style=flat-square" alt="MIT license"></a>
    <img src="https://img.shields.io/badge/python-3.9%2B-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python 3.9+">
    <img src="https://img.shields.io/badge/platform-Windows%20%7C%20macOS%20%7C%20Linux-64748b?style=flat-square" alt="Windows, macOS, Linux">
    <img src="https://img.shields.io/badge/version-0.1.0-22c55e?style=flat-square" alt="v0.1.0">
  </p>

  <p>
    <a href="README.md">English</a> · <b>简体中文</b>
  </p>
</div>

> **跑了几个小时的训练，不该因为一个窗口关掉就死掉。**
> `outlive` 把任意命令放到你的控制台之外启动，用纯 JSON 文件记录状态。你可以离开、关掉终端、让 agent 宿主重启——任务还在跑，换个 shell 也照样看得见。

## ✨ 它能做什么

| | |
| :-- | :-- |
| 🚀 **一条命令脱离终端** | `outlive run NAME -- COMMAND ...`。不用装守护进程，不用写配置文件，不折腾 shell。 |
| 🛡️ **熬过常见的「杀进程」** | Windows 上由任务计划程序把任务放到控制台之外执行；macOS/Linux 起新会话。关终端、误触 `Ctrl+C`、IDE 或 agent 宿主重启，都带不走它。 |
| 👀 **状态和日志随时看** | `list`、`status`、`logs -f`、`stop`、`rm`、`clean`。状态是纯 JSON，输出写进日志，换个终端也能接着跟。 |
| 🤖 **给脚本和 agent 用** | 每个管理命令都支持 `--json`，退出码稳定，任务名唯一，全程无交互提示。 |
| 🧳 **保留运行上下文** | 启动时快照工作目录和环境变量（可用 `--no-env-inherit` 关掉）。 |
| 🪶 **小到能一口气读完** | Python 3.9+、只用标准库、没有守护进程、没有隐藏状态，MIT 许可。 |

<p align="center">
  <img src="assets/terminal.svg" alt="outlive 终端演示" width="94%">
</p>

## 🤔 为什么会有这个项目

从终端或 AI 编程 agent 里启动的长任务，往往死在很日常的地方：

- 关掉终端，或 IDE / 宿主重启，子进程跟着一起走；
- 一个误触的 `Ctrl+C` 传到整个控制台进程组；
- Windows 上没有 `nohup` / `setsid`，而 `Start-Process`、WMI、任务计划程序的存活行为各不相同；
- 某个 agent 会话启动了要跑几小时的训练或渲染，会话本身却先被重启了。

`outlive` 起源于一次真实的翻车：在 Windows 上通过 agent 会话盯着多声线模型的长时间训练，宿主重启时控制台进程组收到 `Ctrl+C`，刚加载好检查点的训练被一起带走。`outlive` 把工作挪出调用者的控制台，把状态写进文件，并留下任何其他 shell 都能追的日志。

> **项目状态：** v0.1.0——早期、有测试、刻意保持小。暂不宣称任何采用量；它只是针对一个具体且反复出现的问题做的工具。

## 🚀 安装

在 PyPI 发布之前，先从 GitHub 安装：

```bash
pip install "git+https://github.com/bloomsburglich-wq/outlive.git"
```

或者克隆后安装：

```bash
git clone https://github.com/bloomsburglich-wq/outlive.git
cd outlive
python -m pip install .
```

不安装，直接在仓库目录里跑：

```bash
python -m outlive --help
```

下面示例里的 `outlive` 都可以换成 `python -m outlive`。

## ⚡ 快速开始

```console
# 启动任务。-- 后面的全部内容就是命令和参数。
outlive run train -- python train.py --steps 100000

# 可选：指定工作目录和额外环境变量。
outlive run render --cwd D:\work\scene --env FOO=bar -- blender -b scene.blend -a

outlive list                  # NAME  STATE  PID  ELAPSED  COMMAND
outlive status train          # 给人看的状态
outlive status train --json   # 给程序看的状态
outlive logs train            # stdout/stderr 合并日志的最后 40 行
outlive logs train -n 200     # 最后 200 行
outlive logs train -f         # 持续跟随，直到任务进入终态
outlive stop train            # 停掉任务及其子进程树
outlive rm train              # 删除已完成任务的计划项、状态和日志
outlive clean                 # 清理所有已完成任务
outlive doctor                # 后端、Python、状态目录诊断
```

`outlive status train --json` 的输出示例：

```json
{
  "name": "train",
  "state": "running",
  "runner_pid": 12345,
  "child_pid": 12346,
  "log": "C:\\Users\\me\\AppData\\Local\\outlive\\jobs\\train\\job.log",
  "jobdir": "C:\\Users\\me\\AppData\\Local\\outlive\\jobs\\train",
  "task_name": "outlive-train-1a2b3c4d"
}
```

管理动作成功时，`outlive` 本身的退出码是 `0`；任务自己的退出码看 `outlive status --json` 里的 `exit_code`。任务的终态是 `succeeded`（退出码 0）、`failed`（非 0 或根本没启动起来）或 `stopped`。

## 🧰 命令参考

| 命令 | 做什么 |
| :-- | :-- |
| `outlive run NAME [--cwd DIR] [--env K=V] [--no-env-inherit] -- CMD...` | 快照上下文，脱离控制台启动 `CMD`。 |
| `outlive list [--json]` | 列出所有任务：状态、runner PID、已运行时间、命令。 |
| `outlive status NAME [--json]` | 单个任务的完整状态，包括退出码和日志路径。 |
| `outlive logs NAME [-n N] [-f]` | 查看（并可跟随）合并后的 stdout/stderr。 |
| `outlive stop NAME [--json]` | 终止任务的进程树并标记为 stopped。 |
| `outlive rm NAME` | 删除已完成任务的计划项、状态目录和日志。 |
| `outlive clean [--json]` | 清理所有已完成任务。 |
| `outlive doctor [--json]` | 显示后端、Python、状态目录及可写性诊断。 |

任务名唯一，格式为 `[A-Za-z0-9][A-Za-z0-9._-]{0,63}`。执行 `outlive rm NAME`（或 `outlive clean`）之后可以复用名字。

## ⚙️ 工作原理

```mermaid
flowchart LR
    L["你的 shell / agent"] -->|"outlive run NAME -- CMD"| C["outlive CLI"]
    C --> R["独立 runner"]
    R --> J["你的命令"]
    J --> G["job.log"]
    R --> S["status.json"]
    G --> LF["outlive logs -f"]
    S --> LS["outlive status --json"]
    R -.->|"Windows：任务计划程序"| OUT["调用者的控制台之外"]
    R -.->|"macOS / Linux：新会话"| OUT
```

每次 `outlive run` 都会创建 `<state>/jobs/<name>/`：

| 文件 | 用途 |
| :-- | :-- |
| `job.json` | 命令、工作目录、创建时间、调度器任务名 |
| `env.json` | 启动时的环境变量快照（支持的系统上权限 0600） |
| `status.json` | 由脱离后的 runner 写入：状态、runner/子进程 PID、退出码 |
| `job.log` | 合并的 stdout/stderr，加上简短的开头/结束标记 |

**runner**（`outlive/_runner.py`）是一个只依赖标准库的独立脚本：读取 `job.json` / `env.json`，记录自己的 PID，把命令的 stdio 重定向到 `job.log`，等它结束，然后写入终态和退出码。

**Windows。** `outlive` 会创建一个当前用户的任务计划项（`schtasks /create`，一次性触发器设在过去），动作是用 `pythonw.exe`（若存在）运行 runner，然后立刻 `schtasks /run`。任务由任务计划服务执行，不在你控制台的进程组里，所以关窗口、控制台里 `Ctrl+C`、调用它的宿主重启，都杀不掉它。`stop` 写停止标记、用 `taskkill /T` 终止子进程树、结束计划任务并记录 `stopped`。`rm` / `clean` 也会删掉计划项。

**macOS 与 Linux。** runner 以 `subprocess.Popen(..., start_new_session=True)` 启动——等价于 `setsid` 的行为，且不需要系统里真有 `setsid` 这个命令。`stop` 先向任务进程组发 `SIGTERM`，宽限期后再发 `SIGKILL`。

## 🗂️ 状态目录

| 平台 | 状态目录 |
| :-- | :-- |
| Windows | `%LOCALAPPDATA%\outlive` |
| macOS | `~/Library/Application Support/outlive` |
| Linux / 其它 POSIX | `$XDG_STATE_HOME/outlive` 或 `~/.local/state/outlive` |
| 任意平台（覆盖） | `OUTLIVE_HOME=/some/dir` |

## 🔒 隐私与安全说明

- **环境快照：** `env.json` 保存启动时的环境变量，可能包含密钥。它位于当前用户的状态目录中（支持的系统上带限制权限）。介意的话用 `--no-env-inherit`（需要什么再用 `--env KEY=VALUE` 传）。`rm` / `clean` 会删掉快照和日志。
- **同用户、同权限：** 任务以当前用户权限运行。保护好你的账号和状态目录。
- **没有隐藏的网络请求：** `outlive` 本身不联网；`pip install` 当然会下载包。

## 🧭 适用范围与实话

`outlive` 是专注的启动器与状态工具，不是生产级进程管理器。

- **不会自动重启：** 任务崩了或机器重启，`outlive` 会记录 `failed` / `lost`，不会重试。生产服务请用 systemd、supervisord、Windows 服务之类的方案。
- **重启后不恢复：** Windows 任务计划项是一次性的，只负责现在触发，不会开机自启。
- **日志不轮转：** 输出特别多的任务会生成很大的 `job.log`；`logs` 只读取尾部（默认最多 256 KB）用于显示。
- **停止是强制的：** 宽限期过后会杀掉子进程树；主动脱离进程树的后代进程可能需要自行清理。
- **Linux / macOS 由 CI 覆盖测试**；日常开发与使用主要在 Windows 上。

## 🗺️ 路线图

- [ ] 带退避的重试 / 重启策略
- [ ] 日志轮转
- [ ] 简单队列与并发限制
- [ ] 导出为 systemd unit 或 launchd plist
- [ ] 可选标签与 shell 补全

## 🤝 参与贡献

欢迎 issue 和 pull request。请让这个工具保持小、只用标准库、无聊但好读。

```bash
python -m unittest discover -s tests -v
```

集成测试会调用真实平台后端（Windows 上是任务计划程序，POSIX 上是新会话），用唯一名字创建短命任务，并在结束后自行清理。设置 `OUTLIVE_SKIP_INTEGRATION=1` 可只跑单元测试。

详见 [CONTRIBUTING.md](CONTRIBUTING.md)。

## 📄 许可

[MIT](LICENSE) © 2027 Outlive contributors

<div align="center">
  <sub>为那些要跑几小时的任务而生——也为那些不总能一直开着的终端而生。</sub><br><br>
  <sub><a href="README.md">English</a> · <b>简体中文</b></sub>
</div>
