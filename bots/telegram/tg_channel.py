"""Telegram 真实通道：长轮询接收消息，Bot API 发送回复。

为什么用**长轮询**而不是 Webhook
--------------------------------
Telegram 提供两种收消息方式：

| 方式 | 要求 | 延迟 |
|---|---|---|
| Webhook | **公网 IP + 有效 HTTPS 证书**，且端口只能是 443/80/88/8443 | 实时 |
| 长轮询 | 只要能出网 | 1~2 秒 |

本项目是跑在个人电脑/内网服务器的控制台，没有公网入口，也不该为此申请域名和
证书。所以选长轮询：**不需要入网、不需要备案、不需要证书**。

代价有两条，必须知晓：
1. 延迟 1~2 秒（对机器人交互可接受）
2. **同一 token 只能有一个消费者**。多开会报 409 Conflict，
   Webhook 与长轮询也不能同时用（互相顶掉）。这是部署时最常见的坑。

为什么不引入 requests / httpx
------------------------------
Telegram Bot API 就是 HTTPS + JSON，标准库 urllib 完全够用。
本项目是零第三方依赖的，为一个 POST 引入 HTTP 库不值得。
（飞书不同：它要处理 WebSocket 长连接和签名，用官方 SDK 才划算。）

发送策略：**默认纯文本，不设 parse_mode**
------------------------------------------------
机器人输出里有大量 `* _ [ ] ( )` 等字符，一旦启用 MarkdownV2 又漏转义，
整条消息会 400 报 "can't parse entities" —— 这是接 TG 最高频的线上故障。
所以默认不发解析模式，宁可少点粗体，也不要消息发不出去。
需要粗体时由上层显式指定 parse_mode（本通道预留了参数）。
"""
from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.request

from .tg_ui import MAX_MESSAGE_LEN, split_message

# Bot API 根地址。token 直接拼在路径里（Telegram 的约定，不是我们偷懒）
#
# 为什么允许自定义：国内多数网络直连 api.telegram.org 不通（DNS 污染/连接重置）。
# 此时只能走两种路：
#   1. 本机/服务器配代理（HTTPS_PROXY 环境变量，urllib 会自动用）
#   2. 用自建的反向代理（TELEGRAM_API_BASE=https://tg.example.com）
#
# ⚠️ 用第三方公共反代等于把 bot token 交给对方 —— 对方可以冒充你的机器人、
#    读取全部消息。要么自建，要么别用。代码里不提供也不推荐任何公共中转。
DEFAULT_API_BASE = "https://api.telegram.org"

# 长轮询的 getUpdates 超时（秒）。Telegram 会挂住这么久等待新消息。
# HTTP 超时必须比它大，否则每次都在正常等待中被我们自己掐断。
POLL_TIMEOUT = 25
HTTP_TIMEOUT = POLL_TIMEOUT + 15

# 空文本但有按钮时用来占位的字符（TG 不允许空消息）
_EMPTY_PLACEHOLDER = "　"


# --------------------------------------------------------------------------- #
# 状态
# --------------------------------------------------------------------------- #

class TgChannelState:
    """通道运行状态（供控制台展示）。"""

    def __init__(self):
        self.started = False
        self.connected = False
        self.polling = False
        self.error = ""
        self.bot_name = ""
        self.bot_username = ""
        self.received = 0
        self.sent = 0
        self.offset = 0
        self.last_event_at = None
        self.log: list[dict] = []

    def note(self, level: str, message: str) -> None:
        self.log.append({"ts": time.strftime("%H:%M:%S"), "level": level, "message": message})
        if len(self.log) > 50:
            self.log = self.log[-50:]

    def to_dict(self) -> dict:
        return {
            "started": self.started,
            "connected": self.connected,
            "polling": self.polling,
            "error": self.error,
            "bot_name": self.bot_name,
            "bot_username": self.bot_username,
            "received": self.received,
            "sent": self.sent,
            "offset": self.offset,
            "last_event_at": self.last_event_at,
            "log": self.log[-12:],
        }


# --------------------------------------------------------------------------- #
# Bot API 调用
# --------------------------------------------------------------------------- #

def api_call(token: str, method: str, payload: dict | None = None,
             timeout: float = HTTP_TIMEOUT, api_base: str | None = None) -> dict:
    """调一次 Bot API。

    api_base 可指向自建反向代理；不给就用官方地址。

    返回值统一为 {"ok": bool, ...}：
        成功  {"ok": True, "result": <原样>}
        失败  {"ok": False, "code": HTTP 码, "description": 描述, "retry_after": n}
    不抛异常 —— 调用方在轮询循环里，异常会打断整个循环。
    """
    if not token:
        return {"ok": False, "code": 0, "description": "缺少 bot token"}

    base = (api_base or DEFAULT_API_BASE).rstrip("/")
    url = f"{base}/bot{token}/{method}"
    data = json.dumps(payload or {}).encode("utf-8")
    req = urllib.request.Request(
        url, data=data, method="POST",
        headers={"Content-Type": "application/json; charset=utf-8"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = json.loads(resp.read().decode("utf-8", errors="replace"))
            if body.get("ok"):
                return {"ok": True, "result": body.get("result")}
            return {
                "ok": False, "code": body.get("error_code", 0),
                "description": body.get("description", ""),
                "retry_after": ((body.get("parameters") or {}).get("retry_after")),
            }
    except urllib.error.HTTPError as e:
        # Telegram 的业务错误也走 HTTP 4xx，body 里带 description
        detail = ""
        retry_after = None
        try:
            raw = e.read().decode("utf-8", errors="replace")
            parsed = json.loads(raw)
            detail = parsed.get("description", "") or raw[:200]
            retry_after = (parsed.get("parameters") or {}).get("retry_after")
        except Exception:  # noqa: BLE001 - body 不是 JSON 时不用纠结
            detail = str(e.reason)
        return {"ok": False, "code": e.code, "description": detail, "retry_after": retry_after}
    except urllib.error.URLError as e:
        return {"ok": False, "code": 0, "description": f"网络错误：{e.reason}"}
    except TimeoutError:
        # 长轮询等到超时是正常情况，不是故障
        return {"ok": False, "code": 0, "description": "timeout", "timeout": True}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "code": 0, "description": f"{type(e).__name__}: {e}"}


def check_token(token: str, api_base: str | None = None) -> dict:
    """用 getMe 验证 token 是否有效，并把机器人身份带出来。

    这是最轻的验证方式（不需要发消息、不需要任何权限），
    能把「token 抄错」「token 被 revoke」「网络不通」区分开。
    """
    result = {"ok": False, "level": "warn", "text": "", "bot_name": "", "bot_username": ""}
    if not token:
        result["text"] = "未配置 bot token"
        result["detail"] = "在 .env 里填 TELEGRAM_ALLBOT_TOKEN 或 TELEGRAM_BOT_TOKEN"
        return result

    r = api_call(token, "getMe", timeout=15, api_base=api_base)
    if r.get("ok"):
        me = r.get("result") or {}
        result.update(
            ok=True, level="ok",
            text=f"凭证有效，机器人 @{me.get('username', '')} 在线",
            bot_name=me.get("first_name", ""),
            bot_username=me.get("username", ""),
        )
        return result

    code = r.get("code")
    desc = r.get("description", "")
    result["code"] = code
    result["detail"] = desc
    if code == 401:
        result["text"] = "Token 无效——请核对 BotFather 给的 token，或被 revoke 过需要重新生成"
    elif code == 404:
        result["text"] = "Token 格式不对——Telegram token 形如 123456789:AAH..."
    elif "timeout" in desc.lower() or "网络" in desc:
        result["text"] = "无法连接 Telegram——检查网络或代理（国内直连 api.telegram.org 常被墙）"
    else:
        result["text"] = f"验证失败：{desc or '未知原因'}"
    return result


# --------------------------------------------------------------------------- #
# 通道
# --------------------------------------------------------------------------- #

class TgRealChannel:
    """Telegram 真实通道。

    一条通道 = 一个 bot token = 一个机器人身份（allbot 或某个独立模块）。
    启动后在后台线程里长轮询，把收到的消息交给 allbot 路由，再把回复发回去。
    """

    def __init__(self, token: str, allbot_getter, state: TgChannelState | None = None,
                 upload_commands: bool = True, api_base: str | None = None):
        self.token = token or ""
        self.allbot_getter = allbot_getter
        self.state = state or TgChannelState()
        self.upload_commands = upload_commands
        self.api_base = (api_base or DEFAULT_API_BASE).rstrip("/")
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()

    def _call(self, method: str, payload: dict | None = None, timeout: float = HTTP_TIMEOUT) -> dict:
        """本通道的 api_call 快捷方式，统一带上自定义 api_base。"""
        return api_call(self.token, method, payload, timeout=timeout, api_base=self.api_base)

    # ------------------------------------------------------------ 生命周期
    def start(self) -> bool:
        """启动后台轮询线程。立即返回，不阻塞调用方。"""
        if not self.token:
            self.state.error = "未配置 Telegram bot token"
            self.state.note("warn", self.state.error)
            return False
        if self._thread is not None and self._thread.is_alive():
            return True
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="tg-channel", daemon=True)
        self._thread.start()
        return True

    def stop(self) -> None:
        self._stop.set()
        t = self._thread
        if t is not None:
            t.join(timeout=POLL_TIMEOUT + 5)
        self.state.polling = False
        self.state.connected = False
        self.state.started = False

    # ------------------------------------------------------------ 主循环
    def _run(self) -> None:
        self.state.started = True
        self.state.note("info", "正在验证 Telegram token…")

        me = self._call("getMe", timeout=15)
        if me.get("ok"):
            info = me.get("result") or {}
            self.state.bot_name = info.get("first_name", "") or ""
            self.state.bot_username = info.get("username", "") or ""
            self.state.connected = True
            self.state.error = ""
            self.state.note("ok", f"已连接 Telegram：@{self.state.bot_username}")
        else:
            self.state.error = f"getMe 失败：{me.get('description', '')}"
            self.state.note("error", self.state.error)
            self.state.started = False
            return

        if self.upload_commands:
            self._upload_commands()

        self.state.polling = True
        backoff = 1.0

        while not self._stop.is_set():
            # 兜底：api_call 内部已捕获绝大多数异常，但万一有未预期的
            # （序列化、编码、第三方库 bug），不能让线程静默死掉 ——
            # 线程一死机器人就不响应，且界面上什么都看不到。
            try:
                r = self._call(
                    "getUpdates",
                    {"offset": self.state.offset, "timeout": POLL_TIMEOUT,
                     "allowed_updates": ["message", "callback_query"]},
                    timeout=HTTP_TIMEOUT,
                )
            except Exception as e:  # noqa: BLE001
                self.state.note("error", f"轮询异常：{type(e).__name__}: {e}")
                self._sleep(backoff)
                backoff = min(backoff * 2, 30.0)
                continue

            # 长轮询超时 = 没有新消息，属正常
            if r.get("timeout"):
                backoff = 1.0
                continue

            if not r.get("ok"):
                code = r.get("code")
                desc = r.get("description", "")

                if code == 409:
                    # 同一个 token 有另一个消费者（多开了进程 / 还挂着 webhook）
                    self.state.error = (
                        "409 冲突：该 token 已被另一个消费者占用。"
                        "请确认没有重复启动，且 BotFather 里未设置 webhook。"
                    )
                    self.state.note("error", self.state.error)
                    self.state.polling = False
                    return

                if code == 429:
                    wait = r.get("retry_after") or 3
                    self.state.note("warn", f"被限流，{wait} 秒后重试")
                    self._sleep(wait)
                    continue

                if code == 401:
                    self.state.error = "Token 已失效（401），请重新生成"
                    self.state.note("error", self.state.error)
                    self.state.polling = False
                    return

                self.state.note("warn", f"轮询出错：{desc or code}，{backoff:.0f} 秒后重试")
                self._sleep(backoff)
                backoff = min(backoff * 2, 30.0)
                continue

            backoff = 1.0
            updates = r.get("result") or []
            for u in updates:
                if self._stop.is_set():
                    break
                try:
                    self._on_update(u)
                except Exception as e:  # noqa: BLE001 - 单条消息失败不能拖垮轮询
                    self.state.note("error", f"处理更新出错：{type(e).__name__}: {e}")
                # 关键：确认收到。不推进 offset 会导致同一条消息被反复处理。
                uid = u.get("update_id")
                if isinstance(uid, int):
                    self.state.offset = uid + 1

        self.state.polling = False
        self.state.connected = False
        if not self._stop.is_set():
            self.state.note("warn", "轮询已停止")

    def _sleep(self, seconds: float) -> None:
        """可被 stop() 打断的睡眠。"""
        self._stop.wait(max(0.1, float(seconds)))

    # ------------------------------------------------------------ 命令菜单
    def _upload_commands(self) -> None:
        """把 allbot 成员的命令合并后上传到 setMyCommands。

        合并而不是删除：用户输入 `/` 时看到的是**全部可用命令**。
        冲突命令（多个模块同名）只保留第一个，避免菜单里出现重复项。
        """
        allbot = self.allbot_getter()
        if allbot is None:
            return
        seen: set[str] = set()
        merged: list[dict] = []
        for bot_id in allbot.registry.allbot_members(allbot.platform):
            bot = allbot.bus.bots.get(bot_id)
            if bot is None or not hasattr(bot, "set_my_commands"):
                continue
            try:
                entries = bot.set_my_commands()
            except Exception:  # noqa: BLE001
                continue
            for e in entries or []:
                name = e.get("command", "")
                if not name or name in seen:
                    continue
                seen.add(name)
                merged.append(e)
            if len(merged) >= 100:   # Telegram 上限
                break
        if not merged:
            return
        r = self._call("setMyCommands", {"commands": merged})
        if r.get("ok"):
            self.state.note("ok", f"已上传命令菜单（{len(merged)} 条）")
        else:
            self.state.note("warn", f"命令菜单上传失败：{r.get('description', '')}")

    # ------------------------------------------------------------ 收消息
    def _on_update(self, update: dict) -> None:
        if "callback_query" in update:
            self._on_callback(update["callback_query"])
            return
        msg = update.get("message") or update.get("edited_message")
        if msg:
            self._on_message(msg)

    def _on_message(self, msg: dict) -> None:
        text = msg.get("text") or ""
        if not text:
            # 图片/文件等暂不支持，明确告知而不是沉默
            chat_id = (msg.get("chat") or {}).get("id")
            if chat_id:
                self._send_text(chat_id, "目前只支持文字消息。输入 /help 查看可用命令。")
            return

        chat_id = (msg.get("chat") or {}).get("id")
        from_user = msg.get("from") or {}
        user_name = (from_user.get("first_name") or from_user.get("username")
                     or str(from_user.get("id", "用户")))

        allbot = self.allbot_getter()
        if allbot is None:
            self._send_text(chat_id, "机器人尚未就绪，请稍后再试。")
            return

        self.state.received += 1
        self.state.last_event_at = time.strftime("%Y-%m-%d %H:%M:%S")

        replies = allbot.handle(text, user_name=user_name, chat_id=str(chat_id))
        for r in replies or []:
            self._send_outbound(chat_id, r, reply_to=msg.get("message_id"))

    def _on_callback(self, cb: dict) -> None:
        """内联键盘点击。

        `answerCallbackQuery` 是**必答**的：不调用的话客户端按钮会一直转圈，
        用户以为卡死了。即便业务处理失败，也要先把 loading 关掉。
        """
        cb_id = cb.get("id")
        data = cb.get("data") or ""
        msg = cb.get("message") or {}
        chat_id = (msg.get("chat") or {}).get("id")
        from_user = cb.get("from") or {}
        user_name = (from_user.get("first_name") or from_user.get("username")
                     or str(from_user.get("id", "用户")))

        allbot = self.allbot_getter()
        replies = []
        if allbot is not None and data:
            # 找负责该动作的 TG 模块：谁认这个 action 就听谁的。
            # 与飞书卡片回调保持同一条策略，避免两平台行为不一致。
            from .tg_ui import decode_callback

            action, _args = decode_callback(data)
            for bot_id in allbot.registry.allbot_members("telegram"):
                bot = allbot.bus.bots.get(bot_id)
                if bot is None or not hasattr(bot, "handle_callback"):
                    continue
                value = {"action": action}
                decoded = decode_callback(data)
                if len(decoded[1]) > 0:
                    value["args"] = decoded[1]
                try:
                    out = bot.handle_callback(value, user_name=user_name)
                except Exception as e:  # noqa: BLE001
                    self.state.note("error", f"回调执行出错（{bot_id}）：{e}")
                    continue
                if out:
                    replies = out
                    allbot.bus.db.audit(user_name, bot_id, "tg_callback", f"{action}")
                    break

        # 先应答，再发结果
        self._call("answerCallbackQuery", {"callback_query_id": cb_id, "text": ""},
                 timeout=10)

        self.state.received += 1
        self.state.last_event_at = time.strftime("%Y-%m-%d %H:%M:%S")
        for r in replies or []:
            self._send_outbound(chat_id, r, reply_to=None)

    # ------------------------------------------------------------ 发消息
    def _send_outbound(self, chat_id, reply, reply_to=None) -> None:
        if not chat_id:
            return
        text = getattr(reply, "text", "") or ""
        keyboard = getattr(reply, "keyboard", None)
        card = getattr(reply, "card", None)

        # 飞书卡片在 TG 上无法渲染，降级为纯文本（TG 模块本身不产卡片，兜底而已）
        if not text and card:
            text = (card.get("header") or {}).get("title") or json.dumps(card, ensure_ascii=False)[:200]

        if not text and not keyboard:
            return

        # 超长分段：只有最后一段挂键盘，否则每个分片都带一份按钮
        chunks = split_message(text or "", MAX_MESSAGE_LEN) if text else [_EMPTY_PLACEHOLDER]
        for i, chunk in enumerate(chunks):
            is_last = i == len(chunks) - 1
            self._send_text(chat_id, chunk,
                            reply_markup=keyboard if (is_last and keyboard) else None,
                            reply_to=reply_to if i == 0 else None)

    def _send_text(self, chat_id, text: str, reply_markup: dict | None = None,
                   reply_to=None) -> bool:
        payload = {"chat_id": chat_id, "text": text or _EMPTY_PLACEHOLDER,
                   "disable_web_page_preview": True}
        if reply_markup:
            payload["reply_markup"] = reply_markup
        if reply_to:
            payload["reply_to_message_id"] = reply_to

        r = self._call("sendMessage", payload)
        if r.get("ok"):
            self.state.sent += 1
            return True

        code = r.get("code")
        desc = r.get("description", "")
        if code == 429:
            wait = r.get("retry_after") or 3
            self._sleep(wait)
            retry = self._call("sendMessage", payload)
            if retry.get("ok"):
                self.state.sent += 1
                return True
            desc = retry.get("description", desc)

        if code == 403:
            self.state.note("warn", f"发送失败 403：机器人被该会话屏蔽或已退出（{desc}）")
        else:
            self.state.note("error", f"发送失败：{desc or code}")
        return False


def check_network(api_base: str | None = None) -> dict:
    """快速判断能否连通 Telegram（给诊断页用）。

    国内直连 api.telegram.org 常被阻断，这是接 TG 最常见的环境问题。
    这里只探一个轻量端点，不做完整验证。
    """
    result = {"ok": False, "text": ""}
    base = (api_base or DEFAULT_API_BASE).rstrip("/")
    try:
        req = urllib.request.Request(base, method="GET")
        with urllib.request.urlopen(req, timeout=8) as resp:
            result.update(ok=True, text=f"可连通（HTTP {resp.status}）")
    except urllib.error.HTTPError as e:
        # 能拿到 HTTP 错误码说明网络是通的（只是路径不对）
        result.update(ok=True, text=f"可连通（HTTP {e.code}）")
    except urllib.error.URLError as e:
        # 把具体原因带出来：DNS 污染、连接重置、代理 502 是不同的处理方式
        result["text"] = (f"无法连通（{e.reason}）。国内直连 api.telegram.org 常被阻断，"
                          f"需要配代理或自建反代")
    except Exception as e:  # noqa: BLE001
        result["text"] = f"无法连通（{type(e).__name__}: {e}）"
    return result
