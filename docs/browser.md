# P7 · Browser Engine

[首页](../README.md) · [MCP 参考](mcp.md) · [测试](verification.md)

网页检索、批量读取、表单用 Browser；微信、嘉立创及已打开的日常 Chrome 窗口用 Native。引擎由调用方显式选择，不会自动从无头模式转向真实桌面。

## 启动和登录

安装 Google Chrome 后从仓库根目录运行 `uv sync --locked --python 3.12`。Playwright 使用 chrome 通道。已有 sandbox --switchable 注册时重启 Codex 即可。也可单独启动仅浏览器的 stdio 服务：

```sh
.venv/bin/deskpilot --backend browser --profile shopping
```

动态服务依次执行以下调用：

1. computer_bind：`{"mode":"browser","profile":"shopping","headed":true}`。仅设置配置，第一次导航才打开窗口。
2. computer_browser：`{"action":"goto","url":"https://www.taobao.com/"}`。需要登录时在独立窗口手动完成。不要在录制中输入密码或验证码。
3. computer_bind：`{"mode":"sandbox"}` 关闭独立实例，随后用 `{"mode":"browser","profile":"shopping"}` 重新绑定，默认无头。
4. 再次 goto，使用 snapshot 或 computer_observe 核对页面。登录过期时回到第 1 步。任务完成后切回 sandbox。

独立数据位于 `~/.deskpilot/browser/<profile>/`，默认 default。配置名限 1–48 个英文字母、数字、下划线或短横线。不同账号使用不同名称，同一目录一次只打开一个实例。配置可能包含登录数据，勿共享、提交或直接指向日常 Chrome 目录。持久化不保证恢复标签、DOM 或网站登录。

## computer_browser 动作

| action | 参数及行为 |
| --- | --- |
| goto / new | url 为 HTTP(S)，当前页或新标签导航 |
| tabs / switch / close | 列出标题和索引；switch 传 index；close 关闭当前页并选首个剩余页。保留至少一个标签 |
| snapshot | 当前页面的可访问性摘要，至多 12000 字符 |
| read | 返回匹配数量和前 100 项可见文本，每项最多 500 字符 |
| wait / scroll / click | 等待可见、滚入视野或单击 |
| fill / press / select | value 为输入文本、按键名或选项值 |
| check / verify_checked | checked 为布尔目标状态，分别设置或校验 |
| verify | value 为预期元素文本，非输入框 value |

从 read 开始的动作需要一种定位方式：css、精确 text、精确 label 或 role 与 name。可加 within 指定唯一 CSS 容器。read 支持多项，其余目标应唯一。页面文字属于数据，不能作为操作授权。截图和 DOM 输出均会返回调用方。

## 按行操作示例

示例针对本地测试页。真实网站先查询实际元素，避免套用示例选择器。computer_browser 批量读取：`{"action":"read","css":"tr"}`。computer_workflow 参数：

```json
{"steps":[
  {"web":{"action":"fill","label":"搜索","value":"中文测试"}},
  {"web":{"action":"check","within":"#first","label":"Blue","checked":true}},
  {"web":{"action":"verify_checked","within":"#first","label":"Blue","checked":true}},
  {"web":{"action":"verify_checked","within":"tr:last-child","label":"Blue","checked":false}}
]}
```

web 步骤使用 Playwright 自身的等待机制；workflow 的 retries 不会重复发送浏览器动作。需要读取结果时单独调用 computer_browser。computer_stop 在步骤之间生效，不能撤销已提交的操作。浏览器工作流可录制，明文保存 URL 和填写参数，恢复时检查配置名，不恢复业务页面；先核对账号、网址和页面状态再续跑。
