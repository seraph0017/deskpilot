# 工作流实战与断点恢复

[首页](../README.md) · [工具参考](mcp.md) · [执行逻辑](../src/deskpilot/flows.py) · [保存逻辑](../src/deskpilot/routines.py)

## 选择执行方式

| 需求 | 工具 | 状态保存在何处 |
| --- | --- | --- |
| 单次指令序列 | computer_workflow | 当前调用，直接返回 observations |
| 录制、复用或恢复已有模板 | computer_routine | 本机 JSON 文件 |
| 有依赖、验收、重规划或写入复核的任务 | [computer_goal](goals.md) | SQLite 按 run_id 独立记录 |

旧模板不会自动转换成目标任务。以下录制和断点说明仅适用于 computer_routine。

## 先运行一个模拟任务

在空白 sandbox 调用 `computer_workflow`：

```json
{"steps":[{"line":"click 120 90"},{"line":"type \"你好\""},{"expect":"你好"}],"delay":0,"retries":3}
```

每步只有一个操作。一次 1–64 步；delay 为启动前等待秒数（0–86400），单个 wait 为 0–60 秒，retries 为 0–10，结果不匹配时每 200 毫秒复查一次。定位异常可能直接中断。等待期间要保持进程和请求存活。普通 workflow 本身不创建持久断点。

| 操作 | 使用条件 |
| --- | --- |
| `web` | Browser 专用，参数见[浏览器引擎](browser.md) |
| `line` | 单条命令，语法由后端决定 |
| `wait` | 暂停若干秒 |
| `expect` | 模拟编辑器全文精确匹配 |
| `title` | 原生控件按 id 和 equals 核对标题 |
| `click` | 原生重新查找唯一目标并点击 |
| `check` | 原生重新定位并检查布尔 selected |

## 网页任务如何选择步骤

Browser 用 [web 步骤](browser.md)按 DOM 定位，Native 用下方的辅助功能控件查找。两者不能在同一个工作流中混用。P8 会把 `read`、`extract`、`snapshot` 和 `tabs` 的结果放入 `observations`。每项的 `step` 是从 1 开始的步骤号，`data` 是原始结果。

- `verification=incomplete`：检查截断、缺失字段、加载状态或未确认的空列表，再决定是否补读。
- `verification=unchecked`：未检测到上述不完整信号，不代表目标已验证。需要逐项验收时改用 [computer_goal](goals.md)。

## Native 示例：两行商品都有 Blue 时

[Chrome 测试页](../scripts/check_p6.py)有 74046 和 74047 两行。先用 computer_context 确认窗口及标签，用 computer_elements 查询型号，再用 computer_tree 查看 ancestors，确认对应 AXRow。以下参数用于 computer_find：

```json
{"anchor":"74046","title":"Blue","role":"AXCheckBox"}
```

默认查找锚点最近的 AXRow 或 AXListItem。同一行的重复锚点合并；多行有相同型号时停止。页面使用 AXGroup 时，可先检查层级，再指定 scope。若已选中，直接核对其他条件；若为 null，先查看画面。确认未选中后可运行：

```json
{"steps":[
  {"check":{"anchor":"74046","title":"Blue","role":"AXCheckBox","selected":false}},
  {"click":{"anchor":"74046","title":"Blue","role":"AXCheckBox"}},
  {"check":{"anchor":"74046","title":"Blue","role":"AXCheckBox","selected":true}},
  {"check":{"anchor":"74047","title":"Blue","role":"AXCheckBox","selected":false}}
]}
```

每步按当前控件树重新定位。点击前后仍可能发生页面变化，校验失败时重新观察。加购、删除等任务应另外核对商品型号、规格及数量，避免把点击回执当作业务结果。

## 录制、检查和复用

向 `computer_routine` 依次传入以下参数：

1. `{"action":"start"}` 开始记录当前会话后续的 computer_act、computer_browser 与 computer_workflow，期间禁止切换后端。录制会执行动作。
2. 执行需要保留的步骤；用 `{"action":"finish","name":"demo-01"}` 保存，或 `{"action":"cancel"}` 放弃记录。取消不会撤销已执行动作。
3. `{"action":"list"}` 查看名称；`{"action":"inspect","name":"demo-01"}` 核对 steps、scope、next、pending。
4. 重新运行前检查当前页面。`{"action":"run","name":"demo-01"}` 从头执行；中断的任务用 `{"action":"resume","name":"demo-01"}` 从下一步继续。

也可直接 save，保存时不执行：

```json
{"action":"save","name":"demo-02","steps":[{"line":"click 120 90"},{"line":"type \"测试\""},{"expect":"测试"}]}
```

名称使用 1–60 个字母、数字、下划线或短横线，可含中文。重复名称会报错。录制保存步骤，不保留整次请求的 delay 和 retries。临时 `#@` 编号不适合回放，优先使用语义选择器。文件位于 `~/.deskpilot/routines/`，含明文输入，避免录制隐私数据。

## 中断后如何判断

- next 表示已完成步数。先 inspect，再核对当前应用、窗口、标签和业务结果。原生任务要求重新绑定同一进程实例；仅启动同名应用不足以恢复。浏览器任务按配置名核对，恢复前另行检查账号、当前标签和页面状态。模拟器重启后文本也会清空。
- pending 为 true 表示写入结果不确定，run 和 resume 都会停止。先人工核对结果，再按剩余动作另存新任务。
- pending 为 false 且上一次校验失败时，resume 从校验步骤开始。已完成任务的 resume 不重复写入；run 可从头执行。

## 真实网页与延迟加载

多窗口场景先用 computer_context 核对窗口和当前标签。购物车等长列表可能只加载可见区域；沿列表滚动并按商品与规格去重，核对页面标注的总数和实际读取的条目数是否采用相同口径。两者不一致时标明仅覆盖部分条目。操作前重新定位目标行，操作后同时核对该行状态与总数，结束时切回 sandbox。
