# Chrome Click MCP

给 MCP 客户端补上「能点、能打字」这一只手的最小 HTTP 服务。

## 为什么会有这个

Chrome 开了远程调试（CDP）之后，读页面、截图、跑 JS 都有了。但「点一下」一直很别扭：

- `element.click()` 在 React / Vue 这类站点上经常不生效——架构建了合成事件，你触发的是 DOM 节点，不是用户那一下。
- 页面里自己写的 `onclick` 里可能带一堆判断，`click()` 绕过去就漏了。

所以这个服务把「点」落成**真实鼠标事件**：`mouseMoved → mousePressed → mouseReleased`，带坐标。浏览器收到的和真人点的一模一样。

## 工具

| 名字 | 作用 |
|---|---|
| `chrome_click` | 按 CSS 选择器点击，真实鼠标事件，自动滚到视口中央 |
| `chrome_type` | 往输入框逐字符发键盘事件，可选回车提交 |
| `chrome_tabs` | 列出标签页 id / 标题 / 地址，用来挑 `page_id` |

## 为什么打字要逐字符

`Input.insertText` 只改 DOM，不触发 `beforeinput` / `input` 事件。受控组件（React 的 `value` + `onChange`）读不到内容，点提交时会把输入当成空的。

`chrome_type` 是逐字符发 `Input.dispatchKeyEvent`（`type: "char"`），每字符间隔 12ms。慢，但框架认。

## 跑起来

```bash
# 1. 启动带调试端口的 Chrome（端口随你）
chrome.exe --remote-debugging-port=9223

# 2. 装依赖
pip install websocket-client

# 3. 起服务
set CHROME_CDP_PORT=9223
set CHROME_CLICK_HOST=127.0.0.1
set CHROME_CLICK_PORT=9225
python chrome_click_mcp.py
```

然后把这个地址加进 MCP 客户端：

```
http://127.0.0.1:9225
```

它是 HTTP MCP，不是 SSE。

## 环境变量

| 变量 | 默认 | 说明 |
|---|---|---|
| `CHROME_CDP_PORT` | `9223` | Chrome 调试端口 |
| `CHROME_CLICK_HOST` | `127.0.0.1` | 本服务绑定地址 |
| `CHROME_CLICK_PORT` | `9225` | 本服务端口 |

## 安全

**这个服务没有认证。**

- 绑 `127.0.0.1`：只有本机能连。
- 要跨设备：绑 Tailscale 地址（`100.x.x.x`），别绑 `0.0.0.0`。
- 它继承 Chrome 的全部登录态。想清楚再开。

## 许可

MIT。
