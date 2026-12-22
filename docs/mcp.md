# MCP 工具参考 · P8

[首页](../README.md) · [工作流](workflows.md) · [注册源码](../src/deskpilot/server.py)

服务通过 stdio 运行。先查询 `computer_info`，再决定是否需要绑定应用。下表列出每种启动配置实际注册的工具；所有配置合计有 20 个不同工具名。

| 启动参数 | 数量 | 能力 |
| --- | ---: | --- |
| `--backend sandbox` 或不传参数 | 8 | 通用工具及目标验收 |
| `--backend sandbox --switchable` | 18 | 通用、浏览器、原生查询、动态绑定；起始为模拟器 |
| `--backend native --pid 1234` | 13 | 通用、原生查询；PID 替换为实际值 |
| `--backend native --app com.google.Chrome --switchable` | 18 | 启动时按名称或 bundle ID 解析唯一进程，可切换 |
| `--backend browser --profile shopping` | 10 | 通用及浏览器；加 --switchable 为 18 |
| `--backend freefall` | 9 | 通用、Freefall 委派；独立服务 |

## 通用工具

| 工具 | 参数和行为 |
| --- | --- |
| `computer_info` | 返回 backend、simulation、switchable、pid、坐标约定及 planner。只描述本地配置。 |
| `computer_observe` | 返回 JPEG 和元数据。可传 `crop:[x,y,width,height]`，必须完全在图像内。 |
| `computer_act` | `lines` 为 1–16 条单行指令，每条最多 4096 字符。confirmed 表示后端确认，批次可能部分执行。 |
| `computer_stop` | 请求停止当前任务，工作流在步骤间响应。已发生的动作保留。 |
| `computer_voice` | `text` 为中文转录，原生点击或输入指定 `target` 控件 ID。示例：点击输入框、输入测试、点击按钮、停止。可执行命令取决于后端。 |
| `computer_workflow` | `steps`、`retries=3`、`delay=0`。返回 status、steps、observations 和 verification。completed 仅表示步骤执行完毕。 |
| `computer_routine` | `action`、可选 `name` 和 `steps`。录制、保存及续跑见[实战](workflows.md)。 |

裁剪示例：`{"crop":[100,60,400,200]}`。局部点 (20,30) 对应完整 JPEG 的 (120,90)。坐标点击始终使用完整 JPEG 像素。Browser 直接截取目标区域；其他后端由服务端裁剪完整帧。

## 浏览器

`computer_bind(mode="browser", profile="shopping", headed=false)` 切换到独立浏览器，第一次网页操作时启动。用 `computer_browser` 操作 DOM，或将 web 步骤交给工作流；此后端不执行 computer_act 和语音的桌面命令。见[参数及示例](browser.md)。

## 原生查询与动态绑定

| 工具 | 用法 |
| --- | --- |
| `computer_apps` | 列出运行中的应用名、bundle 和 PID，可在动态模式的 sandbox 中调用。 |
| `computer_bind` | 仅动态模式。浏览器用 `{"mode":"browser","profile":"demo"}`；切出浏览器会关闭该实例。`{"mode":"native","app":"Google Chrome"}` 或指定 pid，二选一。`{"mode":"sandbox"}` 重置。先结束录制和工作流。 |
| `computer_context` | 无参列窗口和标签。`window` 是当前列表的零基序号，会尝试置前并限定扫描；`tab` 用唯一标题切换。切换后再查询 selected。重新绑定解除窗口限定。 |
| `computer_elements` | `query=""` 按标题、角色或 ID 忽略大小写过滤；`offset=0`、`limit=200`，最多 1000。每次调用重新扫描。 |
| `computer_tree` | 指定 `id`，关系 `relation` 取 ancestors（默认）、children、descendants、siblings。复用上次扫描；offset 默认 0，limit 默认 50、最高 500。返回 items、total、truncated。 |
| `computer_find` | 必填精确 `title`，可加 `role`、行内锚点 `anchor`、祖先角色 `scope`。刷新后只接受唯一结果。 |

扫描最多访问 8000 个节点；截断后 find 停止。返回项含 id、parent、role、subrole、title、enabled、selected。selected 为 true、false 或 null；未知时先检查画面。`@` 开头的编号随扫描失效，翻页也会重扫。未指定窗口时，控件来自多个窗口，截图只取目标进程的首个可见普通窗口。多窗口任务先限定窗口。

## 动作

- 模拟编辑器：`move 120 90`、`click 120 90`、`type "你好"`、`press return`、`press backspace`。先聚焦，文本上限 2048 字符。
- 原生：`click #editor` 聚焦输入框或触发按钮；`set #editor "新内容"` 替换并回读；`reveal #id` 尝试滚入视野。坐标点击需先 observe，依赖 AX 命中且目标可按。控件操作后重新截图。
- 键盘和滚动：`press cmd+a`、`press pagedown`、`press pageup`、`scroll -400`。滚动范围为非零 ±1～2000。后台事件可能被应用忽略，先观察再决定下一步。

## Freefall 专用

`computer_run_task(text)` 返回 task_id；`computer_task_status(task_id)` 查询 outcome。运行中可能为 null；needs_input 要求用户补充信息，completed 和 stopped 分别表示完成与停止。按[调研说明](../research/README.md)连接。

## P8 目标与调度

动态模式注册 18 个工具，但可用操作取决于当前绑定。先用 `computer_info` 检查 backend；`computer_route` 只返回建议，并不代替 `computer_bind`。

| 工具 | 输入与行为 |
| --- | --- |
| `computer_goal` | action 为 submit、run、status、evidence、resume、reconcile 或 replan。原生、浏览器、模拟器可用。 |
| `computer_batch` | jobs 为公开页面读取任务，parallel 默认 2，最多 4；shadow 与 worker 互斥。 |
| `computer_route` | intent 取 desktop、native、signed_in、interactive、write、public_read，返回建议工具。 |
| `computer_advice` | role、脱敏 summary 和可选 capabilities；模型只提供建议。 |

[目标与证据](goals.md)：computer_goal 在 Freefall 之外注册；computer_batch 在 browser 或动态模式注册；computer_route、computer_advice 仅在动态模式注册。
