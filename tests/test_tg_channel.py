"""Telegram 真实通道的专项测试。

不连真实 Telegram —— 所有网络调用都 patch 掉。这里锁的是「协议行为」：
offset 必须推进、回调必须应答、409 必须停、超长必须分段。

这些点一旦回归，线上表现是「同一条消息回两遍」「按钮一直转圈」
「多开就死」「长消息被截断」，都是用户能直接看到的故障。
"""
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from bots.telegram.tg_channel import (  # noqa: E402
    DEFAULT_API_BASE,
    TgChannelState,
    TgRealChannel,
    api_call,
    check_token,
)
from core.bus import Outbound  # noqa: E402

PATCH_TARGET = "bots.telegram.tg_channel.api_call"


# --------------------------------------------------------------------------- #
# 假对象：模拟 allbot 与总线
# --------------------------------------------------------------------------- #

class _FakeDb:
    def audit(self, *args, **kwargs):
        return None


class _FakeBot:
    bot_id = "fake-bot"

    def __init__(self, reply_text="已处理"):
        self._reply = reply_text
        self.calls: list[dict] = []

    def handle_callback(self, value, user_name="用户"):
        self.calls.append(value)
        return [Outbound(kind="text", text=self._reply)]


class _FakeRegistry:
    def allbot_members(self, platform):
        return ["fake-bot"]


class _FakeBus:
    def __init__(self, bot):
        self.bots = {"fake-bot": bot}
        self.db = _FakeDb()


class _FakeAllbot:
    platform = "telegram"

    def __init__(self, bot=None, reply="echo"):
        self.bot = bot or _FakeBot()
        self.bus = _FakeBus(self.bot)
        self.registry = _FakeRegistry()
        self._reply = reply
        self.handled: list[dict] = []

    def handle(self, text, user_name="用户", chat_id="allbot", attachments=None):
        self.handled.append({"text": text, "user_name": user_name, "chat_id": chat_id})
        return [Outbound(kind="text", text=f"{self._reply}:{text}")]


def _methods(mock) -> list[str]:
    """从 api_call 的 mock 调用记录里取出被调用的方法名。"""
    out = []
    for c in mock.call_args_list:
        # _call 内部签名：api_call(token, method, payload, timeout=..., api_base=...)
        if len(c.args) >= 2:
            out.append(c.args[1])
        elif "method" in c.kwargs:
            out.append(c.kwargs["method"])
    return out


def _payloads_for(mock, method: str) -> list[dict]:
    out = []
    for c in mock.call_args_list:
        if len(c.args) >= 2 and c.args[1] == method:
            out.append(c.args[2] if len(c.args) > 2 else {})
    return out


class TestApiCall(unittest.TestCase):
    """底层 HTTP 封装。"""

    def test_empty_token_returns_error_without_network(self):
        r = api_call("", "getMe")
        self.assertFalse(r["ok"])
        self.assertIn("token", r["description"])

    def test_custom_api_base_used(self):
        """自建反代必须生效，否则国内环境没有出路。"""
        with patch("urllib.request.urlopen") as m:
            m.side_effect = OSError("boom")
            api_call("123:abc", "getMe", api_base="https://tg.example.com/")
            url = m.call_args.args[0].full_url
            self.assertTrue(url.startswith("https://tg.example.com/bot123:abc/getMe"), url)

    def test_default_api_base_used(self):
        with patch("urllib.request.urlopen") as m:
            m.side_effect = OSError("boom")
            api_call("123:abc", "getMe")
            url = m.call_args.args[0].full_url
            self.assertTrue(url.startswith(DEFAULT_API_BASE), url)


class TestCheckToken(unittest.TestCase):
    """凭证检测：要把「网络不通」和「token 无效」分开说。"""

    def test_missing_token(self):
        r = check_token("")
        self.assertFalse(r["ok"])
        self.assertIn("未配置", r["text"])

    def test_ok(self):
        with patch(PATCH_TARGET, return_value={"ok": True, "result": {
                "first_name": "MyBot", "username": "my_bot"}}):
            r = check_token("123:abc")
        self.assertTrue(r["ok"])
        self.assertEqual(r["bot_name"], "MyBot")
        self.assertIn("my_bot", r["text"])

    def test_invalid_token_401(self):
        with patch(PATCH_TARGET, return_value={"ok": False, "code": 401,
                                               "description": "Unauthorized"}):
            r = check_token("123:bad")
        self.assertFalse(r["ok"])
        self.assertIn("Token 无效", r["text"])


class TestChannelState(unittest.TestCase):
    def test_to_dict_has_expected_keys(self):
        d = TgChannelState().to_dict()
        for k in ("started", "connected", "polling", "received", "sent",
                  "offset", "log", "bot_username"):
            self.assertIn(k, d)

    def test_log_is_capped(self):
        st = TgChannelState()
        for i in range(80):
            st.note("info", f"m{i}")
        self.assertEqual(len(st.log), 50)


class TestStartStop(unittest.TestCase):
    def test_start_without_token_fails_gracefully(self):
        st = TgChannelState()
        ch = TgRealChannel("", lambda: None, st)
        self.assertFalse(ch.start())
        self.assertIn("token", st.error)

    def test_start_with_token_spawns_thread(self):
        st = TgChannelState()
        ch = TgRealChannel("123:abc", lambda: None, st)
        with patch(PATCH_TARGET, return_value={"ok": False, "code": 401,
                                               "description": "Unauthorized"}):
            ok = ch.start()
            self.assertTrue(ok)
            if ch._thread:
                ch._thread.join(timeout=5)
        self.assertFalse(ch._thread.is_alive())


class TestMessageFlow(unittest.TestCase):
    """收消息 → 交给 allbot → 发出回复。"""

    def _channel(self, allbot):
        st = TgChannelState()
        return TgRealChannel("123:abc", lambda: allbot, st, upload_commands=False), st

    def test_text_message_dispatched(self):
        allbot = _FakeAllbot()
        ch, st = self._channel(allbot)
        with patch(PATCH_TARGET, return_value={"ok": True, "result": {}}) as m:
            ch._on_message({
                "message_id": 7,
                "chat": {"id": 555},
                "from": {"id": 9, "first_name": "张三"},
                "text": "午饭28",
            })
        self.assertEqual(len(allbot.handled), 1)
        self.assertEqual(allbot.handled[0]["text"], "午饭28")
        self.assertEqual(allbot.handled[0]["chat_id"], "555")
        self.assertIn("sendMessage", _methods(m))
        self.assertEqual(st.received, 1)
        self.assertEqual(st.sent, 1)

    def test_non_text_message_replies_hint(self):
        allbot = _FakeAllbot()
        ch, _ = self._channel(allbot)
        with patch(PATCH_TARGET, return_value={"ok": True, "result": {}}) as m:
            ch._on_message({"chat": {"id": 1}, "photo": [{}]})
        # 不支持的类型要明确告知，而不是沉默
        self.assertEqual(len(allbot.handled), 0)
        self.assertIn("sendMessage", _methods(m))

    def test_reply_includes_inline_keyboard_on_last_chunk(self):
        allbot = _FakeAllbot()
        ch, _ = self._channel(allbot)
        kb = {"inline_keyboard": [[{"text": "报名", "callback_data": "signup:1"}]]}
        with patch(PATCH_TARGET, return_value={"ok": True, "result": {}}) as m:
            ch._send_outbound(1, Outbound(kind="keyboard", text="活动", keyboard=kb))
        payloads = _payloads_for(m, "sendMessage")
        self.assertEqual(len(payloads), 1)
        self.assertEqual(payloads[0]["reply_markup"], kb)

    def test_long_text_is_split(self):
        allbot = _FakeAllbot()
        ch, _ = self._channel(allbot)
        text = "行\n" * 3000          # 明显超过 4096
        with patch(PATCH_TARGET, return_value={"ok": True, "result": {}}) as m:
            ch._send_outbound(1, Outbound(kind="text", text=text))
        payloads = _payloads_for(m, "sendMessage")
        self.assertGreater(len(payloads), 1)
        for p in payloads:
            self.assertLessEqual(len(p["text"]), 4096)


class TestCallbackFlow(unittest.TestCase):
    """内联键盘点击。"""

    def _channel(self, allbot):
        st = TgChannelState()
        return TgRealChannel("123:abc", lambda: allbot, st, upload_commands=False)

    def test_callback_answered_and_dispatched(self):
        bot = _FakeBot(reply_text="报名成功")
        allbot = _FakeAllbot(bot=bot)
        ch = self._channel(allbot)
        with patch(PATCH_TARGET, return_value={"ok": True, "result": {}}) as m:
            ch._on_callback({
                "id": "cb-1",
                "data": "signup:3",
                "message": {"chat": {"id": 77}, "message_id": 8},
                "from": {"id": 1, "first_name": "李四"},
            })
        methods = _methods(m)
        # 必须应答，否则客户端按钮一直转圈
        self.assertIn("answerCallbackQuery", methods)
        self.assertIn("sendMessage", methods)
        # 动作用 decode 后交给模块
        self.assertEqual(bot.calls[0]["action"], "signup")
        self.assertEqual(bot.calls[0]["args"], ["3"])

    def test_callback_without_handler_still_answers(self):
        """没人认这个动作时也要先关掉 loading。"""
        allbot = _FakeAllbot(bot=_FakeBot(reply_text=""))
        ch = self._channel(allbot)
        with patch(PATCH_TARGET, return_value={"ok": True, "result": {}}) as m:
            ch._on_callback({"id": "cb-2", "data": "nobody:1",
                             "message": {"chat": {"id": 1}}, "from": {}})
        self.assertIn("answerCallbackQuery", _methods(m))


class TestPollingBranches(unittest.TestCase):
    """轮询循环的异常分支：这些都是部署时的真实故障。"""

    def _channel(self):
        st = TgChannelState()
        return TgRealChannel("123:abc", lambda: None, st, upload_commands=False), st

    def test_409_conflict_stops_and_explains(self):
        ch, st = self._channel()
        side = [
            {"ok": True, "result": {"first_name": "B", "username": "b"}},   # getMe
            {"ok": False, "code": 409, "description": "Conflict"},          # getUpdates
        ]
        with patch(PATCH_TARGET, side_effect=side):
            ch._run()
        self.assertIn("409", st.error)
        self.assertFalse(st.polling)

    def test_401_stops(self):
        ch, st = self._channel()
        side = [
            {"ok": True, "result": {"first_name": "B", "username": "b"}},
            {"ok": False, "code": 401, "description": "Unauthorized"},
        ]
        with patch(PATCH_TARGET, side_effect=side):
            ch._run()
        self.assertIn("401", st.error)
        self.assertFalse(st.polling)

    def test_getme_failure_stops_early(self):
        ch, st = self._channel()
        with patch(PATCH_TARGET, return_value={"ok": False, "code": 401,
                                               "description": "Unauthorized"}):
            ch._run()
        self.assertIn("getMe", st.error)
        self.assertFalse(st.started)

    def test_offset_advances(self):
        """不推进 offset 会导致同一条消息被反复处理。"""
        ch, st = self._channel()
        ch.allbot_getter = lambda: _FakeAllbot()

        def fake(token, method, payload=None, timeout=0, api_base=None):
            if method == "getMe":
                return {"ok": True, "result": {"first_name": "B", "username": "b"}}
            if method == "getUpdates":
                if not (payload or {}).get("offset"):
                    return {"ok": True, "result": [
                        {"update_id": 100, "message": {"chat": {"id": 1}, "text": "hi", "from": {}}},
                        {"update_id": 101, "message": {"chat": {"id": 1}, "text": "yo", "from": {}}},
                    ]}
                # 第二轮：确认 offset 已推进，然后收工
                ch._stop.set()
                return {"ok": True, "result": []}
            return {"ok": True, "result": {}}

        with patch(PATCH_TARGET, side_effect=fake):
            ch._run()
        self.assertEqual(st.offset, 102)

    def test_unexpected_exception_does_not_kill_thread(self):
        """轮询里的未预期异常必须被吃掉并退避，线程不能静默死掉。

        线程一死机器人就不响应，而界面上完全看不到原因 —— 这是最难排查的故障。
        """
        ch, st = self._channel()
        ch.allbot_getter = lambda: _FakeAllbot()
        calls = {"n": 0}

        def fake(token, method, payload=None, timeout=0, api_base=None):
            if method == "getMe":
                return {"ok": True, "result": {"first_name": "B", "username": "b"}}
            calls["n"] += 1
            if calls["n"] == 1:
                raise RuntimeError("模拟未预期异常")
            ch._stop.set()
            return {"ok": True, "result": []}

        with patch(PATCH_TARGET, side_effect=fake), \
                patch.object(ch, "_sleep", lambda s: None):
            ch._run()
        self.assertGreaterEqual(calls["n"], 2)      # 异常后仍在继续轮询
        self.assertTrue(any("轮询异常" in e["message"] for e in st.log))

    def test_timeout_is_not_an_error(self):
        ch, st = self._channel()
        seq = [
            {"ok": True, "result": {"first_name": "B", "username": "b"}},
            {"ok": False, "description": "timeout", "timeout": True},
        ]
        with patch(PATCH_TARGET, side_effect=seq):
            ch._stop.set()
            ch._run()
        self.assertEqual(st.error, "")   # 等不到消息不算故障


if __name__ == "__main__":
    unittest.main(verbosity=2)
