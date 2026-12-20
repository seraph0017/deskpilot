# DeskPilot

DeskPilot 让 Codex 通过本地 MCP 服务观察 macOS 窗口、定位控件、执行动作并核对结果。当前里程碑 **P6**，Python 包版本 **0.1.0**。文档更新：2026-12-20。

| 目标 | 入口 |
| --- | --- |
| 从零运行，验证 Codex 接入 | 下方快速开始 |
| 查参数、控件状态和窗口绑定 | [MCP 工具参考](docs/mcp.md) |
| 按商品行定位、录制与断点续跑 | [工作流实战](docs/workflows.md) |
| 测试、目录结构和常见错误 | [开发与验收](docs/verification.md) |
| 了解历史与可选执行后端 | [P5 计划与交付](docs/plans/2026-12-19-p5.md) · [Freefall 调研](research/README.md) |

## 快速开始

项目仓库：[seraph0017/deskpilot](https://github.com/seraph0017/deskpilot) · [报告问题](https://github.com/seraph0017/deskpilot/issues)

在 macOS 上准备 Git、uv 和 Codex CLI。项目声明 Python ≥3.11，以下命令使用 3.12。首次安装先克隆项目：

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

## 连接真实应用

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

重启 Codex 以加载更新。仓库路径变更时，请重新注册 MCP，因为启动命令使用绝对路径。

## 来源与许可

DeskPilot 从 [Freefall](https://github.com/walidboulanouar/freefall) 演进而来，保留原始 Git 历史。上游参考代码位于 [research/freefall](research/freefall/)，其版权及许可见 [Freefall MIT LICENSE](research/freefall/LICENSE)。使用 DeskPilot 请从本页的快速开始进入。
