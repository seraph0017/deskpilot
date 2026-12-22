# Freefall 调研与接入

[DeskPilot 首页](../README.md) · [参考源码](freefall/README.md) · [MIT 许可](freefall/LICENSE) · [原始基准](freefall/BENCHMARKS.md)

目录 `research/freefall/` 保存 Git 版本 `67d3757` 的[上游快照](https://github.com/walidboulanouar/freefall/tree/67d3757)。上游安装、模型与基准说明仅适用于参考项目。DeskPilot 的 Sandbox、Native 和 Browser 均可独立运行。Freefall 是可选的委派后端，不需要为 P8 目标验收安装它。

| 研究对象 | 结论 |
| --- | --- |
| [语音和会话](freefall/src/freefall/server/session.py) | 转录后处理停止词、快捷命令及规划。原项目能识别中文停止词，DeskPilot 另有中文指令解析。 |
| [规划循环](freefall/src/freefall/brain/loop.py) | 观察、规划、派发与核对。DeskPilot 默认由 Codex 规划，也可委派给 Freefall。 |
| [原生执行](freefall/app/Sources/FreefallClient/Executor.swift) | Background 优先 AX，必要时进程事件；Drive 操作系统指针。 |
| [控制协议](freefall/src/freefall/server/__init__.py) | Unix socket 单行 JSON，返回 value、error 或 offline。 |

## 可选接入

Freefall 使用 `computer_run_task` 和 `computer_task_status`，不注册 `computer_goal`。如需本地 SQLite 证据账本，请选择 [目标运行时](../docs/goals.md) 支持的后端。

先按上游说明启动 Brain 并连接一个客户端，首次选择 Dry-run。然后在 DeskPilot 仓库根目录注册独立服务：

```sh
codex mcp add deskpilot-desktop -- "$(pwd -P)/.venv/bin/deskpilot" --backend freefall
```

[适配器](../src/deskpilot/backends.py) 读取当前用户私有目录 `~/.freefall/control-8765.sock`。服务启动参数 `--port` 指定套接字编号。连接断开时报告错误。此模式跟随 App 的执行模式，Drive 由 App 授权；委派任务可能将截图和应用文本交给已配置的模型。优先使用单应用共享。卸载注册：`codex mcp remove deskpilot-desktop`。

## 协议自检

```sh
PYTHONPATH=src:research/freefall/src uv run --no-project --python 3.12 --with 'mcp==1.30.0' --with pillow --with 'websockets==15.0.1' --with msgpack --with mss python scripts/check_freefall.py
```

[自检脚本](../scripts/check_freefall.py) 使用原始 Hub、Session 与合成画面验证观察、任务状态及断连。真实桌面权限、语音识别和第三方应用兼容性需要单独实测。
