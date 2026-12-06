# Chrome Click MCP

给 MCP 客户端补上「能点、能打字」这一只手的最小 HTTP 服务。

## 为什么会有这个

Chrome 开了远程调试（CDP）之后，读页面、截图、跑 JS 都有了。但「点一下」一直很别扭：

- `element.click()` 在 React / Vue 这类站点上经常不生效——框架建了合成事件，你触发的是 DOM 节点，不是用户那一下。
- 页面里自己写的 `onclick` 可能带一堆判断，`click()` 绕过去就漏了。

所以这个服务把「点」落成**真实鼠标事件**：`mouseMoved → mousePressed → mouseReleased`，带坐标。浏览器收到的和真人点的一模一样。

## 工具

| 名字 | 作用 |
|---|---|
| `chrome_click` | 按 CSS 选择器点击，真实鼠标事件，自动滚到视口中央 |
| `chrome_type` | 往输入框逐字符发键盘事件，可选回车提交 |
| `chrome_tabs` | 列出标签页 id / 标题 / 地址，用来挑 `page_id` |

## 为什么打字要逐字符

`Input.insertText` 只改 DOM，不触发 `beforeinput` / `input`。受控组件（React 的 `value` + `onChange`）读不到内容，点提交时会把输入当空的。

`chrome_type` 是逐字符发 `Input.dispatchKeyEvent`（`type: "char"`），每字符间隔 12ms。慢，但框架认。

---

# 环境说明（先读这段）

下面的命令**分为 cmd 和 PowerShell 两种写法，不能混用**。

| | cmd | PowerShell |
|---|---|---|
| 设环境变量 | `set VAR=value` | `$env:VAR="value"` |
| 取系统路径 | `%LOCALAPPDATA%` | `$env:LOCALAPPDATA` |
| 路径带空格要加引号 | `"C:\a b\x.exe"` | `& "C:\a b\x.exe"` |

判断自己在哪个终端：提示符是 `C:\>` 是 cmd；是 `PS C:\>` 是 PowerShell。

**最容易踩的坑**：`%LOCALAPPDATA%` 在 PowerShell 里不是变量，会被当成字面量，然后报「意外的标记」。

---

# 安装

## 1. 装依赖

**cmd：**
```
pip install websocket-client
```

**PowerShell：**
```powershell
pip install websocket-client
```

国内网络连不上 pypi.org 时用镜像：

**cmd：**
```
pip install websocket-client -i https://pypi.tuna.tsinghua.edu.cn/simple --trusted-host pypi.tuna.tsinghua.edu.cn
```

**PowerShell：**
```powershell
pip install websocket-client -i https://pypi.tuna.tsinghua.edu.cn/simple --trusted-host pypi.tuna.tsinghua.edu.cn
```

## 2. 启动带调试端口的 Chrome

Chrome 136 以后，**默认数据目录不能再开调试端口**，必须给一个独立目录。

**cmd（一条命令，不需要另开窗口）：**
```
"%ProgramFiles%\Google\Chrome\Application\chrome.exe" --user-data-dir="%LOCALAPPDATA%\chrome-click-profile" --remote-debugging-port=9223 about:blank
```

**PowerShell（一条命令，注意开头的 `&`）：**
```powershell
& "$env:ProgramFiles\Google\Chrome\Application\chrome.exe" --user-data-dir="$env:LOCALAPPDATA\chrome-click-profile" --remote-debugging-port=9223 about:blank
```

会弹出一个新的空白 Chrome 窗口。**这个窗口之后不要关。**

## 3. 起服务

⚠️ **必须单独开一个终端窗口**，并且一直开着。关掉终端，服务就停了。

**cmd：**
```
set CHROME_CDP_PORT=9223
set CHROME_CLICK_HOST=127.0.0.1
set CHROME_CLICK_PORT=9225
python chrome_click_mcp.py
```

**PowerShell：**
```powershell
$env:CHROME_CDP_PORT="9223"
$env:CHROME_CLICK_HOST="127.0.0.1"
$env:CHROME_CLICK_PORT="9225"
python chrome_click_mcp.py
```

看到这行就算起来了：

```
Chrome Click MCP listening on 127.0.0.1:9225
```

## 4. 接到 MCP 客户端

```
http://127.0.0.1:9225/
```

HTTP MCP，不是 SSE。

---

# 让手机或其他设备连上

`127.0.0.1` 只有本机能连。要跨设备，把 `CHROME_CLICK_HOST` 改成一个别人能到达的地址：

- **局域网**：`ipconfig` 查 IPv4，改成 `192.168.x.x`，两台设备连同一个 WiFi
- **Tailscale**：`tailscale ip -4`，改成 `100.x.x.x`（注意这条命令在 cmd 和 PowerShell 里都能跑）

改完**必须重启服务**才生效。启动日志里会显示实际绑定的地址，核对一遍再连。

## 安全

**这个服务没有认证。**

- 绑 `127.0.0.1`：只有本机能连。
- 绑局域网/Tailscale 地址：那个网里任何人都能控制这个浏览器。
- 它继承 Chrome 的全部登录态。想清楚再开。

---

## 常见报错

| 现象 | 原因 |
|---|---|
| `意外的标记 "--user-data-dir"` | 在 PowerShell 里用了 `%LOCALAPPDATA%` |
| `SSL: UNEXPECTED_EOF_WHILE_READING` | pypi.org 被墙，换清华镜像 |
| `listening on 127.0.0.1` 但别的设备连不上 | HOST 没改，或改了没重启 |
| `No such file or directory: chrome_click_mcp.py` | 在当前目录找不到文件，先 `dir` 确认 |

## 许可

MIT。
