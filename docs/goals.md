# P8 目标与证据

[首页](../README.md) · [MCP 参考](mcp.md) · [工作流](workflows.md) · [验收脚本](../scripts/check_goals.py)

`computer_workflow` 的 completed 表示指令已完成。需要逐项证明业务要求时使用 `computer_goal`。所有目标节点由外部规划器提供；执行器按依赖拓扑顺序串行处理，对同一目标不并发写。

## 模拟器验收

在空白 sandbox 中向 computer_goal 提交：

```json
{"action":"submit","requirements":["draft"],"resource":"demo","nodes":[
  {"id":"focus","step":{"line":"click 100 100"}},
  {"id":"edit","after":["focus"],"step":{"line":"type \"ok\""}},
  {"id":"check","after":["edit"],"step":{"expect":"ok"},"proves":"draft"}
]}
```

提交成功后，把返回的 `id` 作为后续调用的 `run_id`。以下每行是一次独立调用：

| 目的 | computer_goal 参数 |
| --- | --- |
| 执行 | `{"action":"run","run_id":"<id>"}` |
| 查询状态 | `{"action":"status","run_id":"<id>"}` |
| 查看首批证据 | `{"action":"evidence","run_id":"<id>","offset":0}` |

证据每次返回最多 25 条，`proof` 将要求映射到对应事件的 revision。示例中应看到 `status=verified`，并能在事件中找到 draft 对应的 asserted 记录。验收只证明声明的断言在读取时成立，不等于网页已保存或后台已提交。

每个要求必须对应一条验收，且依赖所有写入。网页用 verify、verify_checked、verify_value，Native 用 check 或 title。每轮预算以步骤尝试计，不是 Token 账单。

## 中断与复核

恢复前先查 status 和 evidence。若状态为 `needs_input`，核对当前窗口、页面及业务对象；若为 `budget_exhausted`，先检查剩余工作和已发生的写入，避免用新任务绕过预算。

SQLite 账本 ~/.deskpilot/runs/ledger.sqlite3 记录计划、明文参数、观察结果、耗时与状态；避免录入账号凭据、付款或隐私信息。不要将其提交到仓库。旧 JSON 录制文件独立保留。桌面或浏览器配置及 resource 名以本机文件锁互斥，仅覆盖目标接口；不同配置操作同一业务对象要填同一 resource。浏览器检查 URL 摘要和配置名，无法证明登录身份，恢复前核对当前页面和账号。

- failed：可 resume 重读，已完成的写步骤跳过；replan 提交完整 nodes，最多三次替换，保留已完成写操作及验收标准，不重置预算。
- uncertain：停止。人工查证后用 reconcile、decision=applied 或 not_applied、note 记录依据，再 resume。只有确定没发生时才能选 not_applied。此接口记录调用者判断，不是独立认证。
- computer_stop 在步骤边界生效。使用 status 检查意外退出；恢复不保证跨系统恰好一次。对可能产生副作用的操作不要用新 ID 重复提交。

## 并发与选配能力

computer_route 接收 intent，例如 public_read、signed_in、desktop；仅建议工具，不自动跨账号。computer_batch 可传 {"jobs":[{"url":"https://example.com/","query":{"action":"read","css":"h1"}}],"parallel":2}。最多 20 项、1–4 个并发独立 Chrome 上下文。只用于可信公开页面，不复用登录配置。上下文不是虚拟机，访问页面仍可能运行网站脚本。

可选 shadow=true 需由本机管理员将 DESKPILOT_SHADOW_PORT 指到独立的本机 Obscura CDP 实例。仅用于对照，结果仍取 Chrome，超时、失败和差异单独报告。默认关闭。worker 参数选取 ~/.deskpilot/workers.json 中由用户预先指定的命令数组，例如 {"local":["/absolute/path/to/deskpilot","--backend","browser"]}；仅转发只读批次。受信任的 stdio 启动器可以对接已配置的隔离环境，本版没有自动部署 VM。

computer_advice 默认交给外部 Agent；可选 ~/.deskpilot/models.json 为按顺序尝试的本地模型列表。只传脱敏摘要，不直接执行模型输出。按角色和能力筛选，至多尝试两个匹配项：

```json
[{"url":"http://127.0.0.1:11434/v1/chat/completions","model":"qwen2.5:7b","roles":["assessor","extractor","planner","recovery"],"capabilities":["zh"]}]
```

示例：{"role":"assessor","summary":"目标120行，返回100行","capabilities":["zh"]}。模型切换仅针对该建议接口。不会替换 Codex 宿主模型。
