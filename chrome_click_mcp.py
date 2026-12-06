#!/usr/bin/env python3
"""
Chrome Click MCP —— 最小点击/输入服务
=========================================

用途：给 AI 补上「能点、能打字」这一只手。
它单独跑一个 HTTP MCP 服务（默认 9225），连的还是同一个 Chrome（CDP 9223）。
**完全不改动原 chrome_mcp_bridge.py**，出问题删掉这一个文件即可。

提供的工具：
  chrome_click  —— 按 CSS 选择器点击页面元素（真鼠标事件，不是 el.click()）
  chrome_type   —— 往输入框填字，可选择是否回车提交
  chrome_tabs   —— 列出当前所有标签页，方便挑 page_id

启动：
  set CHROME_CDP_PORT=9223
  set CHROME_CLICK_HOST=127.0.0.1
  set CHROME_CLICK_PORT=9225
  .venv\\Scripts\\python.exe chrome_click_mcp.py

安全提醒：
  这个服务没有认证。绑 127.0.0.1 只有本机能用；
  要让手机连，绑 Tailscale 地址（CHROME_CLICK_HOST=100.x.x.x），别绑 0.0.0.0。
"""

import http.server
import json
import logging
import os
import socketserver
import threading
import time
import urllib.request

try:
    import websocket
except ImportError:
    raise SystemExit("缺 websocket-client，先跑：pip install websocket-client")

CDP_HOST = "127.0.0.1"
CDP_PORT = int(os.environ.get("CHROME_CDP_PORT", "9223"))
BRIDGE_HOST = os.environ.get("CHROME_CLICK_HOST", "127.0.0.1")
BRIDGE_PORT = int(os.environ.get("CHROME_CLICK_PORT", "9225"))

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
log = logging.getLogger("chrome-click-mcp")


# ---------------------------------------------------------------- CDP 客户端
class CDP:
    def __init__(self, ws_url):
        self.ws = websocket.create_connection(ws_url, timeout=15)
        self._id = 0
        self._lock = threading.Lock()

    def send(self, method, params=None):
        with self._lock:
            self._id += 1
            mid = self._id
            self.ws.send(json.dumps({"id": mid, "method": method, "params": params or {}}))
            while True:
                raw = self.ws.recv()
                if not raw:
                    raise RuntimeError("CDP 连接被关闭")
                resp = json.loads(raw)
                if resp.get("id") == mid:
                    if "error" in resp:
                        raise RuntimeError("CDP error: %s" % (resp["error"],))
                    return resp.get("result", {})

    def eval(self, expr, await_promise=False):
        return self.send("Runtime.evaluate", {
            "expression": expr,
            "returnByValue": True,
            "awaitPromise": await_promise,
        })

    def close(self):
        try:
            self.ws.close()
        except Exception:
            pass


def list_tabs():
    resp = urllib.request.urlopen("http://%s:%d/json" % (CDP_HOST, CDP_PORT), timeout=5)
    data = json.loads(resp.read())
    out = []
    for t in data:
        if t.get("type") == "page":
            out.append({
                "id": t.get("id"),
                "title": (t.get("title") or "")[:80],
                "url": (t.get("url") or "")[:160],
            })
    return out


def open_cdp(page_id=None):
    tabs = list_tabs()
    if not tabs:
        raise RuntimeError("没有可用的网页标签页")
    target = None
    if page_id:
        for t in tabs:
            if t["id"] == page_id:
                target = t
                break
        if target is None:
            raise RuntimeError("找不到 page_id=%s 的标签页" % page_id)
    else:
        target = tabs[0]
    return CDP(target_id_ws(target["id"])), target


def target_id_ws(tab_id):
    """从 /json/list 拿 webSocketDebuggerUrl"""
    resp = urllib.request.urlopen("http://%s:%d/json" % (CDP_HOST, CDP_PORT), timeout=5)
    for t in json.loads(resp.read()):
        if t.get("id") == tab_id:
            return t["webSocketDebuggerUrl"]
    raise RuntimeError("拿不到调试地址")


# ---------------------------------------------------------------- 点击
FIND_JS = """
(function(selector, index) {
    var els = document.querySelectorAll(selector);
    if (!els.length) return {ok:false, error:"没找到匹配的元素", count:0};
    if (index >= els.length) return {ok:false, error:"index 超出范围", count:els.length};
    var el = els[index];
    try { el.scrollIntoView({block:"center", inline:"center"}); } catch(e) {}
    var r = el.getBoundingClientRect();
    var x = r.left + r.width / 2;
    var y = r.top + r.height / 2;
    var txt = (el.innerText || el.getAttribute("aria-label") || "").trim().slice(0, 80);
    return {ok:true, count:els.length, x:x, y:y, text:txt, tag:el.tagName,
            w:Math.round(r.width), h:Math.round(r.height)};
})
"""


def do_click(selector, index=0, page_id=None):
    cdp, tab = open_cdp(page_id)
    try:
        expr = FIND_JS + "(%s, %d)" % (json.dumps(selector, ensure_ascii=False), index)
        res = cdp.eval(expr)
        val = res.get("result", {}).get("value", {}) or {}
        if not val.get("ok"):
            return {"ok": False, "error": val.get("error", "未知错误"), "matched": val.get("count", 0)}
        x, y = val["x"], val["y"]
        cdp.send("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": x, "y": y})
        time.sleep(0.06)
        cdp.send("Input.dispatchMouseEvent", {
            "type": "mousePressed", "x": x, "y": y, "button": "left", "clickCount": 1})
        time.sleep(0.06)
        cdp.send("Input.dispatchMouseEvent", {
            "type": "mouseReleased", "x": x, "y": y, "button": "left", "clickCount": 1})
        return {
            "ok": True,
            "clicked_text": val.get("text"),
            "tag": val.get("tag"),
            "matched": val.get("count"),
            "at": [round(x, 1), round(y, 1)],
            "page_title": tab.get("title"),
        }
    finally:
        cdp.close()


# ---------------------------------------------------------------- 输入
FOCUS_JS = """
(function(selector) {
    var el = document.querySelector(selector);
    if (!el) return {ok:false, error:"没找到输入框"};
    try { el.scrollIntoView({block:"center"}); } catch(e) {}
    el.focus();
    return {ok:true, tag:el.tagName,
            placeholder:(el.getAttribute("placeholder")||"").slice(0,60),
            readonly: !!el.readOnly};
})
"""


def do_type(selector, text, submit=False, page_id=None):
    cdp, tab = open_cdp(page_id)
    try:
        expr = FOCUS_JS + "(%s)" % json.dumps(selector, ensure_ascii=False)
        res = cdp.eval(expr)
        val = res.get("result", {}).get("value", {}) or {}
        if not val.get("ok"):
            return {"ok": False, "error": val.get("error", "未知错误")}
        # 逐字符发送真实键盘事件。
        # 原来的 Input.insertText 只改 DOM，不触发 React 的 beforeinput/input，
        # 框架读不到内容，点提交时会把输入当空内容处理。
        for ch in text:
            cdp.send("Input.dispatchKeyEvent", {
                "type": "char",
                "text": ch,
                "unmodifiedText": ch,
            })
            time.sleep(0.012)
        time.sleep(0.2)
        if submit:
            for kind in ("keyDown", "keyUp"):
                cdp.send("Input.dispatchKeyEvent", {
                    "type": kind, "key": "Enter", "code": "Enter",
                    "windowsVirtualKeyCode": 13, "nativeVirtualKeyCode": 13,
                })
                time.sleep(0.05)
        return {
            "ok": True,
            "typed_chars": len(text),
            "submitted": bool(submit),
            "target_tag": val.get("tag"),
            "placeholder": val.get("placeholder"),
            "page_title": tab.get("title"),
        }
    finally:
        cdp.close()


# ---------------------------------------------------------------- 工具定义
TOOLS = [
    {
        "name": "chrome_click",
        "description": "按 CSS 选择器点击页面元素。使用真实鼠标事件（mousedown/mouseup），不是 el.click()，对 React 站点也能触发。会自动把元素滚到视口中央再点。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "selector": {"type": "string", "description": "CSS 选择器，例如 button.like-wrapper 或 .note-detail h1"},
                "index": {"type": "integer", "minimum": 0, "default": 0,
                          "description": "匹配到多个元素时点第几个，从 0 开始"},
                "page_id": {"type": "string", "description": "可选，指定标签页；不填则用第一个"},
            },
            "required": ["selector"],
            "additionalProperties": False,
        },
    },
    {
        "name": "chrome_type",
        "description": "往输入框填字。先聚焦，再用 insertText 写入（支持中文），可选回车提交。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "selector": {"type": "string", "description": "CSS 选择器，例如 textarea#content-textarea"},
                "text": {"type": "string", "description": "要输入的文字"},
                "submit": {"type": "boolean", "default": False,
                           "description": "是否在输入后按回车"},
                "page_id": {"type": "string", "description": "可选，指定标签页"},
            },
            "required": ["selector", "text"],
            "additionalProperties": False,
        },
    },
    {
        "name": "chrome_tabs",
        "description": "列出当前所有标签页的 id、标题和地址，用来挑 page_id。",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
]


# ---------------------------------------------------------------- MCP 服务
class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def _json(self, data, status=200):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self._json({"error": "use POST"}, 405)

    def do_POST(self):
        try:
            n = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(n)) if n else {}
        except Exception as e:
            self._json({"jsonrpc": "2.0", "error": {"code": -32700, "message": str(e)}}, 400)
            return

        method = body.get("method", "")
        rid = body.get("id", 0)

        if method == "initialize":
            self._json({"jsonrpc": "2.0", "id": rid, "result": {
                "protocolVersion": "2025-06-18",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "ChromeClickMCP", "version": "1.0.0"},
            }})
            return

        if method == "notifications/initialized":
            self._json({"jsonrpc": "2.0", "id": rid, "result": {}})
            return

        if method == "tools/list":
            self._json({"jsonrpc": "2.0", "id": rid, "result": {"tools": TOOLS}})
            return

        if method == "tools/call":
            params = body.get("params", {}) or {}
            name = params.get("name", "")
            args = params.get("arguments", {}) or {}
            try:
                if name == "chrome_click":
                    out = do_click(args.get("selector", ""), int(args.get("index", 0)), args.get("page_id"))
                elif name == "chrome_type":
                    out = do_type(args.get("selector", ""), args.get("text", ""),
                                  bool(args.get("submit", False)), args.get("page_id"))
                elif name == "chrome_tabs":
                    out = {"ok": True, "tabs": list_tabs()}
                else:
                    out = {"ok": False, "error": "未知工具: %s" % name}
            except Exception as e:
                log.exception("tool failed")
                out = {"ok": False, "error": "%s: %s" % (type(e).__name__, e)}
            self._json({"jsonrpc": "2.0", "id": rid, "result": {
                "content": [{"type": "text", "text": json.dumps(out, ensure_ascii=False)}],
            }})
            return

        self._json({"jsonrpc": "2.0", "id": rid,
                    "error": {"code": -32601, "message": "unknown method: %s" % method}})


class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


def main():
    if BRIDGE_HOST not in ("127.0.0.1", "localhost"):
        log.warning("绑定在非回环地址且无认证；请用 Tailscale ACL / 防火墙限制来源。")
    try:
        tabs = list_tabs()
        log.info("CDP OK，当前 %d 个标签页", len(tabs))
        for t in tabs[:5]:
            log.info("  - %s | %s", t["title"][:40], t["id"][:12])
    except Exception as e:
        log.warning("连不上 CDP（%s:%d）：%s", CDP_HOST, CDP_PORT, e)

    srv = Server((BRIDGE_HOST, BRIDGE_PORT), Handler)
    log.info("Chrome Click MCP listening on %s:%d", BRIDGE_HOST, BRIDGE_PORT)
    log.info("工具: chrome_click / chrome_type / chrome_tabs")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        log.info("bye")
        srv.shutdown()


if __name__ == "__main__":
    main()
