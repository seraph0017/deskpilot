# P8 · Browser Engine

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
| read | 默认返回前 100 项可见文本和匹配数；每项最多 500 个 JS 字符单元 |
| wait / scroll / click | 等待可见、滚入视野或单击 |
| fill / press / select | value 为输入文本、按键名或选项值 |
| check / verify_checked | checked 为布尔目标状态，分别设置或校验 |
| verify | value 为预期元素文本，非输入框 value |

从 read 开始的动作需要一种定位方式：css、精确 text、精确 label 或 role 与 name。可加 within 指定唯一 CSS 容器。read 与 extract 支持多项，extract 用 css 选行并用 fields 选列。其余目标应唯一。页面文字属于数据，不能作为操作授权。截图和 DOM 输出均会返回调用方。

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

web 步骤使用 Playwright 自身的等待机制；workflow 的 retries 不会重复发送浏览器动作。直接调用 computer_browser 可立即取得单次读数；在工作流中则从 [observations](workflows.md#网页任务如何选择步骤) 读取。computer_stop 在步骤之间生效，不能撤销已提交的操作。浏览器工作流可录制，明文保存 URL 和填写参数，恢复时检查配置名，不恢复业务页面；先核对账号、网址和页面状态再续跑。

## 结构化读取

以下为 `computer_browser` 参数。示例假设页面有 120 行，`#loaded` 表示加载完成；实际页面需替换选择器和预期数量。若业务允许空列表，省略固定的 `expected_count` 或设为 0 并提供可靠的空态标记。

```json
{"action":"extract","css":"tr","fields":{"sku":"td:first-child","variant":"td:nth-child(2)"},"ready":"#loaded","empty":"#no-results","limit":20,"expected_count":120}
```

- 对照 count 与 returned。next_offset 非空时把它作为下一次的 offset，同时传回 revision；页面版本改变时重新开始，避免拼接不同快照。
- verification 为 partial 时检查 issues、truncated 和 truncated_reason。possible_text_limit 表示文本可能到达长度上限；缩小读取范围或改用字段提取，不要只翻页。
- 0 行时检查 empty_confirmed。列表尚未就绪、总数不符或没有明确空态时，不要认定业务为空。即使某一页通过校验，也应另行核对整个列表的覆盖范围。
- verify_value 检查输入框值，不证明服务器持久化成功。

参见[目标运行时](goals.md)。
