# DeskPilot

DeskPilot 让 Codex 通过本地 MCP 服务调用 Native 操作 macOS 桌面软件，或通过 Playwright 在独立 Chrome 中按 DOM 定位、填表与核对结果。当前里程碑 **P8**，Python 包版本 **0.1.0**。文档更新：2026-12-22。

| 目标 | 入口 |
| --- | --- |
| 目标验收、断点复核与并发读取 | [目标运行时](docs/goals.md) |
| 无头 Chrome、登录与 DOM 工作流 | [浏览器引擎](docs/browser.md) |
| 从零运行，验证 Codex 接入 | 下方快速开始 |
| 查参数、控件状态和窗口绑定 | [MCP 工具参考](docs/mcp.md) |
| 按商品行定位、录制与断点续跑 | [工作流实战](docs/workflows.md) |
| 参与开发、提交变更 | [贡献指南](AGENTS.md) |
| 测试、目录结构和常见错误 | [开发与验收](docs/verification.md) |
| 了解历史与可选执行后端 | [P0–P8 交付记录](docs/plans/2026-12-19-p5.md) · [Freefall 调研](research/README.md) |

## 快速开始

项目仓库：[seraph0017/deskpilot](https://github.com/seraph0017/deskpilot) · [报告问题](https://github.com/seraph0017/deskpilot/issues)

在 macOS 上准备 Git、uv 和 Codex CLI。使用 Browser 时还需安装 Google Chrome。项目声明 Python ≥3.11，以下命令使用 3.12。首次安装先克隆项目：

```sh
git clone https://github.com/seraph0017/deskpilot.git
cd deskpilot
```

在仓库根目录安装依赖并注册 MCP。启动时使用模拟桌面；启用 `--switchable` 后，调用方可以显式绑定真实应用。

```sh
uv sync --locked --python 3.12
codex mcp add deskpilot -- "$(pwd -P)/.venv/bin/deskpilot" --backend sandbox --switchable
codex mcp get deskpilot
.venv/bin/python scripts/check_codex.py
```

已注册相同参数时，直接运行后两条命令。验证脚本读取注册配置，启动一个独立 MCP 进程，在模拟编辑器输入中文并核对截图。重启 Codex 或新开会话加载工具。可以这样测试：

> 使用 DeskPilot，先确认当前是 sandbox，再点击 (120,90)，输入“你好，DeskPilot”，观察并核对文字。只操作模拟器。

默认模拟器为 640×360，编辑区是 (24,64) 到 (616,320)。退出服务或重新绑定 sandbox 会清空编辑器。`--switchable` 允许调用者显式绑定真实应用。只做模拟时删除该参数；此时专门验证动态配置的 check_codex.py 会报告参数不匹配。

## P8：从执行步骤到验收目标

第一次体验可以在空白模拟器里运行[三步草稿示例](docs/goals.md#模拟器验收)。它依次聚焦、输入、核对全文，不需要浏览器、模型密钥或桌面权限。

- 执行一次操作用 `computer_workflow`。返回 `completed` 表示步骤跑完；读取结果缺失或截断时检查 `verification` 和 `observations`。
- 需要证明目标达成时，用 [computer_goal](docs/goals.md) 提交依赖、要求和断言。只有全部要求通过核验才返回 `verified`。写入回执不确定时先复核，不自动重放。
- [结构化读取](docs/browser.md)支持字段选择、分页及空态判断。公开页面可用 `computer_batch` 并发读取。Chrome 是结果来源，Obscura 只做可选对照。
- `computer_route` 提供引擎选择建议，`computer_advice` 可接本地模型。两者都不自动切换账号或执行模型输出。

已有 P7 用户可以直接看[升级步骤](#更新已有安装)。无需部署虚拟机、Obscura 或本地模型即可使用目标验收。

## 选用浏览器还是桌面？

| 任务 | 入口 | 使用的环境 |
| --- | --- | --- |
| 网页检索、表单、批量提取 | Browser · `computer_browser` | 独立 Chrome 配置，默认无头 |
| 操作已打开的 Chrome、微信或嘉立创 | Native · `computer_elements` 和 `computer_act` | 当前桌面进程，依赖 macOS 辅助功能 |
| 试跑指令和工作流 | Sandbox | 进程内模拟编辑器 |

### 用 Browser 做第一次验证

先运行本地测试，无需登录网站：

```sh
.venv/bin/python scripts/check_browser.py
```

测试使用本地页面与临时配置，验证表单、标签、截图和跨进程状态保留。也可在动态模式下对 Codex 说：

> 使用 DeskPilot 的 browser 后端和 demo 配置，无头打开 https://example.com/，读取 h1 标题，结束后切回 sandbox。

Browser 不继承日常 Chrome 的登录状态。使用独立账号前，请阅读[首次登录与配置隔离](docs/browser.md)。

### 用 Native 连接已有应用

先给实际运行服务的宿主授予辅助功能和屏幕录制权限。用 `computer_apps` 查询应用，再按唯一名称或 PID 绑定。第一次建议只读：

> 使用 DeskPilot 列出 Chrome 进程。存在多个实例时先让我选择。绑定后列出窗口和标签页，查询标题含“74046”的控件，再切回 sandbox。

后台操作按进程投递；切换窗口可能改变焦点。确认操作效果时读取当前控件或截图，尤其是快捷键、滚动和涉及数量变化的动作。截图和控件文字会返回 MCP 调用方。移除注册使用 `codex mcp remove deskpilot`。

## 中文语音

`computer_voice` 接收已转录的文字。直接处理音频请安装 ffmpeg、whisper-cli，准备多语言 Whisper 模型：

```sh
.venv/bin/python -m deskpilot.voice --model /path/to/ggml-small.bin --audio speech.wav
```

用 `--mic` 替代 `--audio speech.wav` 录制约 4 秒，需要麦克风授权。默认预览；加 `--execute` 后在独立模拟器执行，同时给出 `--pid` 和 `--target` 可指定原生控件。CLI 与已有 MCP 会话独立。已测试中文合成语音；真人口音和环境噪声需现场验证。

## 更新已有安装

在工作区干净的 main 分支执行：

```sh
git pull --ff-only origin main
uv sync --locked --python 3.12
.venv/bin/python -m unittest discover -s tests -v
```

从 P6 或 P7 升级时，已有的 `--backend sandbox --switchable` 注册可以沿用。重启 Codex 后运行 `.venv/bin/python scripts/check_codex.py`，应发现 18 个工具，包括 `computer_browser`。仓库路径变更时，请重新注册 MCP，因为启动命令使用绝对路径。

## 来源与许可

DeskPilot 从 [Freefall](https://github.com/walidboulanouar/freefall) 演进而来，保留原始 Git 历史。上游参考代码位于 [research/freefall](research/freefall/)，其版权及许可见 [Freefall MIT LICENSE](research/freefall/LICENSE)。使用 DeskPilot 请从本页的快速开始进入。
