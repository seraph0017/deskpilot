# 开发与验收

[首页](../README.md) · [MCP 参考](mcp.md) · [工作流](workflows.md)

## 代码入口

| 文件 | 职责 |
| --- | --- |
| [server.py](../src/deskpilot/server.py) | stdio 服务、参数、工具注册和裁剪 |
| [backends.py](../src/deskpilot/backends.py) | 进程内编辑器与 Freefall 本地协议 |
| [native.py](../src/deskpilot/native.py) | 进程绑定、控件树、窗口、截图与输入 |
| [flows.py](../src/deskpilot/flows.py) | 中文指令、转录、步骤调度和断言 |
| [routines.py](../src/deskpilot/routines.py) | 录制、文件锁、进度和待确认写入 |
| [voice.py](../src/deskpilot/voice.py) | 单次语音命令 |
| [Fixture.swift](../native/Fixture.swift) | 独立 macOS 测试窗口 |

## 复现顺序

在仓库根目录完成[安装和注册](../README.md)后运行：

```sh
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python scripts/check_codex.py
```

前者覆盖模拟器、协议、选择器、裁剪、状态与断点。后者读取本机 deskpilot 注册，要求使用当前仓库可执行文件及 `--backend sandbox --switchable`，再验证模拟输入和 JPEG。

以下步骤需要图形会话及相应系统权限。先构建专用测试窗口，再逐个运行：

```sh
swiftc native/Fixture.swift -o .venv/bin/DeskPilotFixture
.venv/bin/python scripts/check_native.py
.venv/bin/python scripts/check_p5.py
```

check_native 检查后台写入、按钮回读和截图，输出 `.venv/fixture.jpg`。check_p5 检查动态绑定、截图坐标点击、过滤查询、前台保持和切回模拟器。

Chrome 验收使用独立临时配置和本地 HTML，会启动浏览器窗口。需安装位于 /Applications 的 Google Chrome。

```sh
.venv/bin/python scripts/check_chrome.py
.venv/bin/python scripts/check_p6.py
```

check_chrome 检查 Cmd+A、reveal、页面滚动和目标位置。后台投递曾出现未生效，需看实际回读。check_p6 通过 MCP 验证双标签切换、行关系及同名规格隔离。可选 Freefall Hub 测试见[调研说明](../research/README.md)。

## 故障定位

| 现象 | 检查 |
| --- | --- |
| 只有 7 个工具 | 纯 sandbox 正常；需要绑定时检查注册参数并重启旧进程 |
| 应用名重复 | computer_apps 确认正确 PID 后绑定 |
| 找到控件但无法再次使用编号 | 扫描后临时编号过期；重新 find，避免直接使用上一次的编号 |
| 表格匹配为零或多行 | 核对窗口、标题、角色和实际祖先；扫描截断时缩小窗口范围 |
| 截图失败 | 检查录屏权限、可见目标窗口及当前主窗口；Quartz 空图时会尝试单窗口 screencapture |
| 校验失败或结果不明 | 重新观察，检查 pending 和当前业务状态，避免重复操作 |

2026-12-19 P6 验收范围：14 项自动化测试、原生专用测试窗、临时 Chrome 双标签和双行示例。真实购物网站、跨多个窗口并发、真人麦克风和应用重启后的恢复不在这组验收内。
