"""飞书真实通道：用官方 SDK（lark-oapi）接入飞书。

之前项目里**没有任何**真实通道代码，FEISHU_MODE=openapi 只是改了个配置值，
飞书后台配长连接时飞书来连你的机器，而你的机器上没有任何东西在监听 ——
所以后台一直显示「连接失败」。

本模块补上这一环，用官方 SDK 实现：

- **WS 长连接**（lark_oapi.channel.FeishuChannel）
  飞书主动连你，不需要公网 IP / Nginx / HTTPS 证书，最省事。
  飞书后台「事件与回调 → 订阅方式」选「使用长连接接收事件」即可。

- **消息收发**：收到消息 → 走 allbot 路由层 → 用 SDK 发回
  文本走 text，卡片走 interactive（schema 2.0），与本地仿真产出的结构一致。

- **卡片回调**：用户在飞书里点卡片按钮 → 触发 cardAction 事件 → 路由处理

设计取舍
--------
1. **SDK 缺失要优雅降级**：lark-oapi 是第三方依赖，没装时不能让整个项目起不来。
   导入失败时通道状态标为「未安装 SDK」，仿真模式照常工作。
2. **长连接在独立线程跑**：SDK 的 client.start() 是阻塞的（内部跑 asyncio 事件循环），
   放后台线程，主进程照常提供 HTTP 控制台。
3. **凭证错误要看得见**：连不上时把飞书返回的原始错误记下来，
   通过 /api/feishu/connection 暴露给控制台，不要只写进日志了事。
"""
import json
import threading
import time

# ---------------------------------------------------------------- SDK 可用性
SDK_AVAILABLE = True
SDK_ERROR = ""
try:
    from lark_oapi.channel import FeishuChannel
except Exception as _e:  # noqa: BLE001 - SDK 未安装或版本不兼容
    SDK_AVAILABLE = False
    SDK_ERROR = f"{type(_e).__name__}: {_e}"
    FeishuChannel = None


class FeishuChannelState:
    """通道运行状态（供控制台展示）。"""

    def __init__(self):
        self.started = False
        self.connected = False
        self.error = ""
        self.last_event_at = None
        self.received = 0
        self.sent = 0
        self.bot_name = ""
        self.bot_open_id = ""
        self.log: list[dict] = []

    def note(self, level: str, message: str) -> None:
        self.log.append({"ts": time.strftime("%H:%M:%S"), "level": level, "message": message})
        # 只保留最近 50 条
        if len(self.log) > 50:
            self.log = self.log[-50:]

    def to_dict(self) -> dict:
        return {
            "sdk_available": SDK_AVAILABLE,
            "sdk_error": SDK_ERROR,
            "started": self.started,
            "connected": self.connected,
            "error": self.error,
            "received": self.received,
            "sent": self.sent,
            "bot_name": self.bot_name,
            "last_event_at": self.last_event_at,
            "log": self.log[-12:],
        }


# ---------------------------------------------------------------- 凭证检测
def check_credentials(app_id: str, app_secret: str) -> dict:
    """用官方 SDK 实际调一次飞书 API，验证凭证是否有效。

    不靠猜：直接调 tenant_access_token 接口，飞书返回什么就如实报什么。
    这样用户能分清是「密钥错了」「应用没开机器人」还是「网络不通」。
    """
    result = {
        "ok": False,
        "level": "warn",
        "text": "",
        "detail": "",
        "bot_name": "",
        "code": None,
    }
    if not SDK_AVAILABLE:
        result["level"] = "warn"
        result["text"] = "未安装官方 SDK lark-oapi，无法检测连通性"
        result["detail"] = SDK_ERROR
        return result
    if not app_id or not app_secret:
        result["text"] = "App ID 或 App Secret 未填写"
        return result

    try:
        import lark_oapi as lark
        from lark_oapi.core.token.create_self_tenant_token_request import (
            CreateSelfTenantTokenRequest)
        from lark_oapi.core.token.create_token_request_body import (
            CreateTokenRequestBody)

        client = lark.Client.builder() \
            .app_id(app_id) \
            .app_secret(app_secret) \
            .build()

        # 调官方接口换取 tenant_access_token（自建应用走 internal 端点）。
        # 凭证错时返回 code != 0 并带 msg，不会抛异常——把原始错误带出来。
        body = CreateTokenRequestBody.builder() \
            .app_id(app_id) \
            .app_secret(app_secret) \
            .build()
        req = CreateSelfTenantTokenRequest.builder() \
            .request_body(body) \
            .build()
        resp = client.request(req)

        code = getattr(resp, "code", None)
        msg = getattr(resp, "msg", "")
        # 令牌在 raw.content 里（BaseResponse 不解析业务字段）
        token = ""
        try:
            raw_content = getattr(getattr(resp, "raw", None), "content", b"") or b"{}"
            payload = json.loads(raw_content.decode("utf-8"))
            token = payload.get("tenant_access_token") or ""
            if code is None:
                code = payload.get("code")
            if not msg:
                msg = payload.get("msg") or ""
        except Exception:  # noqa: BLE001 - 解析失败不影响主流程判断
            pass

        if code != 0 or not token:
            result["code"] = code
            result["level"] = "error"
            result["detail"] = f"[{code}] {msg}"
            result["text"] = _explain_error(code, msg)
            return result

        result["code"] = 0
        result["ok"] = True
        result["level"] = "ok"
        result["text"] = "凭证有效，已成功连接飞书"
        return result
    except Exception as _e:  # noqa: BLE001 - 把飞书的原始错误带出来
        result["level"] = "error"
        result["text"] = f"连接失败：{type(_e).__name__}"
        result["detail"] = str(_e)
        # 常见原因提示（飞书错误码对照）
        detail = str(_e)
        if "99991663" in detail:
            result["text"] = "App ID 无效——请核对飞书后台「凭证与基础信息」里的 App ID"
        elif "99991668" in detail or "99991672" in detail:
            result["text"] = "App Secret 无效——请核对飞书后台的 App Secret"
        elif "timeout" in detail.lower() or "connect" in detail.lower():
            result["text"] = "无法连接飞书服务器——请检查网络或代理设置"
        else:
            result["text"] = "连接失败——请核对 App ID / App Secret 是否与飞书后台一致"
        return result


def _explain_error(code, msg: str) -> str:
    """把飞书错误码翻译成人话。"""
    text = str(msg or "")
    if code == 99991663 or "app id" in text.lower():
        return "App ID 无效——请核对飞书后台「凭证与基础信息」里的 App ID"
    if code in (99991664, 99991668, 99991672) or "secret" in text.lower():
        return "App Secret 无效——请核对飞书后台的 App Secret"
    if code == 99991661:
        return "应用未开启机器人能力——请到飞书后台「应用能力 → 机器人」启用"
    if code == 99991668:
        return "App Secret 无效"
    return f"飞书返回错误 [{code}]：{text or '无描述'}"


# ---------------------------------------------------------------- 消息转换
def _parse_content(raw_content: str) -> tuple[str, str]:
    """把飞书消息 content JSON 解析成 (消息类型, 文本)。

    飞书的 content 是 JSON 字符串：
        {"text": "你好"}          文本
        {"title": "...", ...}     富文本 post
    """
    try:
        data = json.loads(raw_content or "{}")
    except (json.JSONDecodeError, TypeError):
        return "text", (raw_content or "").strip()
    if not isinstance(data, dict):
        return "text", str(data)

    if "text" in data:
        return "text", str(data.get("text") or "")

    # post 富文本：把 title 和正文里的 text 拼起来
    if "title" in data or "content" in data:
        parts = []
        if data.get("title"):
            parts.append(str(data["title"]))
        for line in (data.get("content") or []):
            if isinstance(line, dict):
                parts.append(str(line.get("text") or ""))
            else:
                parts.append(str(line))
        return "post", "\n".join(p for p in parts if p).strip()

    return "text", ""


def _card_to_interactive(card: dict) -> dict:
    """把本地卡片的 schema 2.0 结构转成飞书 interactive 消息体。

    本地仿真产出的结构：
        {"schema": "2.0", "header": {...}, "elements": [...]}
    飞书要的：
        {"config": {...}, "header": {...}, "elements": [...]}
    基本一致，只需补 config。
    """
    out = dict(card or {})
    out.setdefault("config", {"wide_screen_mode": True})
    out.pop("schema", None)
    return out


# ---------------------------------------------------------------- 通道
class FeishuRealChannel:
    """飞书真实通道（WS 长连接）。

    用法：
        ch = FeishuRealChannel(app_id, app_secret, allbot_getter)
        ch.start()
        ...
        ch.stop()
    """

    def __init__(self, app_id: str, app_secret: str, allbot_getter, state: FeishuChannelState | None = None):
        self.app_id = app_id
        self.app_secret = app_secret
        self.allbot_getter = allbot_getter   # callable -> AllBot 实例
        self.state = state or FeishuChannelState()
        self._thread: threading.Thread | None = None
        self._channel = None
        self._stop = threading.Event()

    # ------------------------------------------------------------ 生命周期
    def start(self) -> bool:
        """启动长连接（后台线程）。返回是否成功启动。"""
        if not SDK_AVAILABLE:
            self.state.error = f"未安装官方 SDK lark-oapi：{SDK_ERROR}"
            self.state.note("error", self.state.error)
            return False
        if not self.app_id or not self.app_secret:
            self.state.error = "App ID 或 App Secret 未配置"
            self.state.note("warn", self.state.error)
            return False
        if self._thread and self._thread.is_alive():
            return True

        self._thread = threading.Thread(target=self._run, name="feishu-channel", daemon=True)
        self._thread.start()
        return True

    def stop(self) -> None:
        self._stop.set()
        try:
            if self._channel is not None:
                self._channel.stop()
        except Exception:  # noqa: BLE001 - 停止失败无需上抛
            pass

    # ------------------------------------------------------------ 内部
    def _run(self) -> None:
        try:
            self._channel = FeishuChannel(
                app_id=self.app_id,
                app_secret=self.app_secret,
            )
        except Exception as e:  # noqa: BLE001
            self.state.error = f"创建通道失败：{type(e).__name__}: {e}"
            self.state.note("error", self.state.error)
            return

        self.state.started = True
        self.state.note("info", "正在建立飞书长连接…")

        try:
            self._channel.on("message", self._on_message)
            self._channel.on("card_action", self._on_card_action)
            self._channel.on("reconnected", self._on_reconnected)
            self._channel.on("reconnecting", self._on_reconnecting)
            self._channel.on("error", self._on_error)
        except Exception as e:  # noqa: BLE001
            self.state.error = f"注册事件处理失败：{e}"
            self.state.note("error", self.state.error)
            return

        try:
            # client.start() 是阻塞的（内部跑 asyncio 事件循环）。
            # is_ready() 只有在 start() 完全初始化后才为 True，
            # 所以状态轮询必须与 start() 并行，不能排在它前面。
            watcher = threading.Thread(target=self._watch_ready, name="feishu-ready", daemon=True)
            watcher.start()
            self._channel.start()   # 阻塞
            self.state.connected = False
            if not self._stop.is_set():
                self.state.error = "长连接已断开"
                self.state.note("warn", self.state.error)
        except Exception as e:  # noqa: BLE001
            self.state.connected = False
            self.state.error = f"长连接失败：{type(e).__name__}: {e}"
            self.state.note("error", self.state.error)

    def _watch_ready(self) -> None:
        """监测长连接是否真的建立，同步到 state.connected。

        注意两点：
        1. 不能用 `is_ready()` 判断。SDK 的 `start()` 里 `self._ws_client.start()`
           是阻塞的（内部跑 asyncio 事件循环，永不返回），而 `_mark_ready()` 在
           `start()` **返回之后**才调用 —— 所以 `is_ready()` 永远是 False，
           尽管 WebSocket 早已连上。
        2. SDK 里 `bot_identity` / `ws_client` / `is_ready` 都是 **property**，
           不是方法，调用会报 TypeError。

        改用两个真实信号：
        1. `bot_identity` 能拿到 → 已连上飞书并完成身份认证
        2. WS 客户端内部 `_conn` 非空 → WebSocket 握手成功
        """
        import time as _time

        for _ in range(120):
            if self._stop.is_set():
                return
            try:
                ident = self._channel.bot_identity
                ws = self._channel.ws_client
                conn = getattr(ws, "_conn", None) if ws is not None else None
            except Exception:  # noqa: BLE001 - 还没就绪属正常
                ident, conn = None, None
            if ident is not None and conn is not None:
                self.state.bot_name = getattr(ident, "name", "") or ""
                self.state.bot_open_id = getattr(ident, "open_id", "") or ""
                self.state.connected = True
                self.state.error = ""
                self.state.note("ok", f"长连接已建立（机器人：{self.state.bot_name or '未命名'}）")
                return
            _time.sleep(0.5)

    def _on_reconnected(self, *_args) -> None:
        self.state.connected = True
        self.state.error = ""
        self.state.note("ok", "长连接已恢复")

    def _on_reconnecting(self, *_args) -> None:
        self.state.connected = False
        self.state.note("warn", "长连接中断，正在重连…")

    def _on_error(self, *args) -> None:
        msg = str(args[0]) if args else "未知错误"
        self.state.error = msg
        self.state.note("error", msg)

    # ------------------------------------------------------------ 消息处理
    def _on_message(self, msg) -> None:
        """收到消息 -> 走 allbot 路由 -> 发回回复。"""
        self.state.received += 1
        self.state.last_event_at = time.strftime("%H:%M:%S")
        try:
            text = getattr(msg, "content_text", "") or ""
            if not text.strip():
                return
            # 群里 @机器人 时剥离提及
            text = _strip_mentions(text)

            chat_id = ""
            conv = getattr(msg, "conversation", None)
            if conv is not None:
                chat_id = getattr(conv, "chat_id", "") or ""
            user_name = "用户"
            sender = getattr(msg, "sender", None)
            if sender is not None:
                user_name = getattr(sender, "name", "") or user_name

            self.state.note("info", f"收到消息：{text[:40]}")

            allbot = self.allbot_getter()
            if allbot is None:
                return
            replies = allbot.handle(text, user_name=user_name, chat_id=chat_id)
            for r in replies:
                self._send_reply(chat_id, r, reply_to=getattr(msg, "id", None))
        except Exception as e:  # noqa: BLE001 - 单条消息失败不应中断长连接
            self.state.note("error", f"处理消息出错：{type(e).__name__}: {e}")

    def _on_card_action(self, data) -> None:
        """卡片按钮点击。"""
        try:
            value = {}
            action = getattr(data, "action", None)
            if action is not None:
                # SDK 给的是 action 对象，value 在 action 里
                raw = getattr(action, "value", None)
                if raw:
                    try:
                        value = json.loads(raw) if isinstance(raw, str) else dict(raw)
                    except (json.JSONDecodeError, TypeError, ValueError):
                        value = {}
                if not value:
                    # 没有 value 时用 action 的其他字段兜底
                    value = {"action": getattr(action, "value", None) or getattr(action, "tag", "")}
            chat_id = ""
            ctx = getattr(data, "context", None)
            if ctx is not None:
                chat_id = getattr(ctx, "open_message_id", "") or getattr(ctx, "open_chat_id", "") or ""
            user_name = "用户"
            ev = getattr(data, "operator", None)
            if ev is not None:
                user_name = getattr(ev, "name", "") or user_name

            action_name = value.get("action", "")
            if not action_name:
                return
            self.state.note("info", f"卡片回调：{action_name}")

            allbot = self.allbot_getter()
            if allbot is None:
                return
            # 找到负责该动作的模块并执行
            bus = allbot.bus
            for bot in bus.bots.values():
                if getattr(bot, "platform", "") != "feishu":
                    continue
                if not hasattr(bot, "handle_callback"):
                    continue
                replies = bot.handle_callback(value, user_name=user_name)
                if replies:
                    for r in replies:
                        self._send_reply(chat_id, r)
                    return
        except Exception as e:  # noqa: BLE001
            self.state.note("error", f"卡片回调出错：{type(e).__name__}: {e}")

    # ------------------------------------------------------------ 发送
    def _send_reply(self, chat_id: str, reply, reply_to: str | None = None) -> None:
        """把本地 Outbound 转成飞书消息发出。"""
        if not chat_id or self._channel is None:
            return
        try:
            from lark_oapi.channel import OutboundCard, OutboundText

            payload = _reply_to_payload(reply)
            if payload is None:
                return

            if payload["card"]:
                msg = OutboundCard(card=payload["card"])
            else:
                msg = OutboundText(text=payload["text"])

            result = self._send_async(msg, chat_id, reply_to)
            if result:
                self.state.sent += 1
        except Exception as e:  # noqa: BLE001
            self.state.note("error", f"发送失败：{type(e).__name__}: {e}")

    def _send_async(self, msg, chat_id: str, reply_to: str | None):
        """在 SDK 的事件循环里执行发送。"""
        import asyncio

        sender = self._channel.sender
        loop = _get_loop()

        async def _do():
            kwargs = {"receive_id": chat_id, "receive_id_type": "chat_id"}
            if reply_to:
                kwargs["reply_to"] = reply_to
            return await sender.send(msg, **kwargs)

        try:
            fut = asyncio.run_coroutine_threadsafe(_do(), loop)
            return fut.result(timeout=30)
        except Exception as e:  # noqa: BLE001
            self.state.note("error", f"发送异常：{type(e).__name__}: {e}")
            return None


_LOOP = None


def _get_loop():
    """拿到 SDK 内部跑的那个 asyncio 事件循环。"""
    global _LOOP
    if _LOOP is None:
        from lark_oapi.ws import client as ws_client_mod
        _LOOP = getattr(ws_client_mod, "loop", None)
    return _LOOP


def _reply_to_payload(reply) -> dict | None:
    """本地 Outbound -> 飞书消息载荷。"""
    kind = getattr(reply, "kind", "text")
    text = getattr(reply, "text", "") or ""
    card = getattr(reply, "card", None)

    if kind == "card" and card:
        return {"text": text or "", "card": _card_to_interactive(card)}
    if text.strip():
        return {"text": text, "card": None}
    return None


def _strip_mentions(text: str) -> str:
    """剥离群聊里的 @机器人 提及。"""
    import re

    s = (text or "").strip()
    s = re.sub(r"@_user_\d+", "", s)
    s = re.sub(r"@[^\s@]{1,32}", "", s)
    return s.strip()
