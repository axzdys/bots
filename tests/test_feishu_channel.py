"""飞书真实通道专项测试。

重点验证：
1. SDK 缺失时优雅降级 —— 不能让整个项目起不来
2. 凭证检测能区分各种失败原因 —— 用户要看到「为什么连不上」
3. 消息/卡片转换正确 —— 本地 Outbound 要能转成飞书消息
4. 通道生命周期可控 —— start/stop 不抛异常
"""
import json
import unittest

import bootstrap  # noqa: F401
from bots.feishu.feishu_channel import (FeishuChannelState, FeishuRealChannel,
                                       _card_to_interactive, _explain_error,
                                       _parse_content, _reply_to_payload,
                                       _strip_mentions, check_credentials)


class TestSdkGracefulDegradation(unittest.TestCase):
    def test_module_imports_without_sdk_error(self):
        """即使 SDK 有问题，模块本身也必须能导入。"""
        import bots.feishu.feishu_channel as m

        self.assertIn("SDK_AVAILABLE", dir(m))
        self.assertIsInstance(m.SDK_AVAILABLE, bool)

    def test_check_credentials_without_sdk(self):
        """SDK 不可用时给出明确提示，而不是抛异常。"""
        import bots.feishu.feishu_channel as m

        old = m.SDK_AVAILABLE
        try:
            m.SDK_AVAILABLE = False
            res = check_credentials("cli_x", "secret")
            self.assertFalse(res["ok"])
            self.assertIn("SDK", res["text"])
        finally:
            m.SDK_AVAILABLE = old

    def test_check_credentials_with_empty_values(self):
        """没填凭证时给出明确提示。"""
        res = check_credentials("", "")
        self.assertFalse(res["ok"])
        self.assertIn("未填写", res["text"])

    def test_channel_start_without_sdk(self):
        """SDK 不可用时 start() 返回 False，不抛异常。"""
        import bots.feishu.feishu_channel as m

        old = m.SDK_AVAILABLE
        state = FeishuChannelState()
        try:
            m.SDK_AVAILABLE = False
            ch = FeishuRealChannel("cli_x", "secret", lambda: None, state=state)
            self.assertFalse(ch.start())
            self.assertIn("SDK", state.error)
        finally:
            m.SDK_AVAILABLE = old


class TestErrorExplanation(unittest.TestCase):
    def test_explains_app_id_error(self):
        self.assertIn("App ID", _explain_error(99991663, ""))

    def test_explains_secret_error(self):
        self.assertIn("Secret", _explain_error(99991668, ""))

    def test_explains_bot_not_enabled(self):
        """应用没开机器人能力是最常见的坑之一。"""
        self.assertIn("机器人", _explain_error(99991661, ""))

    def test_falls_back_to_raw_message(self):
        out = _explain_error(12345, "some raw message")
        self.assertIn("12345", out)
        self.assertIn("some raw message", out)


class TestContentParsing(unittest.TestCase):
    def test_parse_text(self):
        kind, text = _parse_content(json.dumps({"text": "你好"}))
        self.assertEqual(kind, "text")
        self.assertEqual(text, "你好")

    def test_parse_post(self):
        kind, text = _parse_content(json.dumps({
            "title": "标题",
            "content": [{"tag": "text", "text": "第一行"}, {"tag": "text", "text": "第二行"}],
        }))
        self.assertEqual(kind, "post")
        self.assertIn("标题", text)
        self.assertIn("第一行", text)

    def test_parse_invalid_json(self):
        kind, text = _parse_content("not json")
        self.assertEqual(kind, "text")
        self.assertEqual(text, "not json")

    def test_parse_empty(self):
        kind, text = _parse_content("")
        self.assertEqual(kind, "text")
        self.assertEqual(text, "")


class TestMentionStripping(unittest.TestCase):
    def test_strip_feishu_mention(self):
        self.assertEqual(_strip_mentions("@_user_1 帮助"), "帮助")

    def test_strip_named_mention(self):
        self.assertEqual(_strip_mentions("@All-in-one-BOT /status"), "/status")

    def test_keep_plain_text(self):
        self.assertEqual(_strip_mentions("普通消息"), "普通消息")


class TestPayloadConversion(unittest.TestCase):
    def test_card_to_interactive(self):
        """本地卡片 schema 2.0 -> 飞书 interactive。"""
        card = {
            "schema": "2.0",
            "header": {"title": {"tag": "plain_text", "content": "标题"}, "template": "blue"},
            "elements": [{"tag": "markdown", "content": "内容"}],
        }
        out = _card_to_interactive(card)
        self.assertNotIn("schema", out)
        self.assertIn("config", out)
        self.assertEqual(out["header"]["title"]["content"], "标题")
        self.assertEqual(out["elements"][0]["content"], "内容")

    def test_reply_payload_text(self):
        class R:
            kind = "text"
            text = "回复内容"
            card = None
        out = _reply_to_payload(R())
        self.assertEqual(out["text"], "回复内容")
        self.assertIsNone(out["card"])

    def test_reply_payload_card(self):
        class R:
            kind = "card"
            text = ""
            card = {"schema": "2.0", "elements": []}
        out = _reply_to_payload(R())
        self.assertIsNotNone(out["card"])
        self.assertIn("config", out["card"])

    def test_reply_payload_empty(self):
        class R:
            kind = "text"
            text = "   "
            card = None
        self.assertIsNone(_reply_to_payload(R()))


class TestChannelLifecycle(unittest.TestCase):
    def test_state_defaults(self):
        state = FeishuChannelState()
        self.assertFalse(state.started)
        self.assertFalse(state.connected)
        self.assertEqual(state.received, 0)
        self.assertEqual(state.sent, 0)

    def test_state_log_capped(self):
        """日志不能无限增长。"""
        state = FeishuChannelState()
        for i in range(80):
            state.note("info", f"消息 {i}")
        self.assertLessEqual(len(state.log), 50)

    def test_start_without_credentials_returns_false(self):
        state = FeishuChannelState()
        ch = FeishuRealChannel("", "", lambda: None, state=state)
        self.assertFalse(ch.start())
        self.assertIn("未配置", state.error)

    def test_stop_is_safe(self):
        """stop() 在没启动时也不能抛异常。"""
        state = FeishuChannelState()
        ch = FeishuRealChannel("cli_x", "secret", lambda: None, state=state)
        ch.stop()   # 不应抛异常


if __name__ == "__main__":
    unittest.main()
