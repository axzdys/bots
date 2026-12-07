"""平台适配专项测试：Telegram 内联键盘 / 命令解析、微信口语化识别。

这两块是最容易回归的地方：
- Telegram 的 /cmd@botname 群聊形式一改就会全盘失配
- 微信口语化解析涉及大量中文歧义（动词剥离、金额识别、时间切分），
  历史上出过「二十八」被算成 100、「买菜」被切成「菜」这类 bug
"""
import unittest

import bootstrap  # noqa: F401
from bots.telegram.tg_ui import (InlineKeyboard, commands_menu, decode_callback,
                                 encode_callback, escape_markdown, split_message,
                                 strip_command)
from bots.wechat.wx_ui import (Segmenter, cn_number, extract_expense, extract_reminder,
                               normalize_query, parse_money)
from core.bus import MessageBus
from core.db import Database
from bots.telegram.tg_form_collector import TgFormCollector
from bots.telegram.tg_restricted_relay import TgRestrictedRelay
from bots.wechat.wx_quick_ledger import WxQuickLedger
from bots.wechat.wx_life_cron import WxLifeCron


# ================================================================ Telegram
class TestTelegramUi(unittest.TestCase):
    def test_markdown_v2_escape(self):
        """MarkdownV2 未转义会导致整条消息 400，这是接真实通道最常见的坑。"""
        self.assertEqual(escape_markdown("a_b"), r"a\_b")
        self.assertEqual(escape_markdown("x*y"), r"x\*y")
        self.assertEqual(escape_markdown("[l]"), r"\[l\]")
        self.assertEqual(escape_markdown("纯中文"), "纯中文")

    def test_split_message_respects_limit(self):
        """Telegram 单条消息上限 4096，超长必须拆。"""
        text = "行\n" * 3000
        parts = split_message(text)
        self.assertGreater(len(parts), 1)
        for p in parts:
            self.assertLessEqual(len(p), 4096)

    def test_split_message_short_untouched(self):
        self.assertEqual(split_message("短消息"), ["短消息"])

    def test_callback_roundtrip(self):
        """callback_data 编解码必须可逆。"""
        raw = encode_callback("signup", "12", "张三")
        action, args = decode_callback(raw)
        self.assertEqual(action, "signup")
        self.assertEqual(args, ["12", "张三"])

    def test_callback_length_limit(self):
        """Telegram 限制 callback_data ≤ 64 字节，超长要降级。"""
        raw = encode_callback("x", "a" * 200)
        self.assertLessEqual(len(raw.encode("utf-8")), 64)
        self.assertTrue(raw.startswith("x:"))

    def test_strip_command_botname(self):
        """群聊里 /status@my_bot 是标准形式，必须能剥掉 @ 后缀。"""
        self.assertEqual(strip_command("/status@my_bot"), ("/status", ""))
        self.assertEqual(strip_command("/s 关键词"), ("/s", "关键词"))
        self.assertEqual(strip_command("普通文本"), ("", "普通文本"))

    def test_commands_menu_filters_invalid(self):
        """非法命令名要丢弃，而不是静默删字符变成怪名字。"""
        out = commands_menu([("help", "帮助"), ("bad cmd!", "非法"), ("status", "状态")])
        names = [c["command"] for c in out]
        self.assertIn("help", names)
        self.assertIn("status", names)
        self.assertNotIn("badcmd", names)
        for c in out:
            self.assertRegex(c["command"], r"^[a-z0-9_]+$")

    def test_inline_keyboard_structure(self):
        kb = InlineKeyboard()
        kb.row("查看", {"action": "list"}, "详情", {"action": "detail", "id": 3})
        kb.button("删除", {"action": "del", "id": 9}, style="danger")
        kb.button("外链", url="https://example.com")
        mk = kb.build()
        self.assertIn("inline_keyboard", mk)
        rows = mk["inline_keyboard"]
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0][0]["text"], "查看")
        self.assertEqual(rows[0][1]["callback_data"], "detail:3")
        self.assertEqual(rows[1][0]["style"], "danger")
        self.assertEqual(rows[2][0]["url"], "https://example.com")

    def test_inline_keyboard_row_style_kwarg(self):
        kb = InlineKeyboard()
        kb.row("确认", {"action": "ok"}, style="success")
        self.assertEqual(kb.build()["inline_keyboard"][0][0]["style"], "success")


class TestTelegramBots(unittest.TestCase):
    def setUp(self):
        self.db = Database(":memory:")
        self.bus = MessageBus(self.db)
        self.bus.register(TgRestrictedRelay(self.db, self.bus, {
            "interval_sec": 0, "max_retries": 3, "backoff_base": 0}))
        self.bus.register(TgFormCollector(self.db, self.bus))

    def tearDown(self):
        self.db.close()

    def send(self, bot, text, user="测试用户"):
        return self.bus.send_simulated(bot, text, user_name=user)

    def test_status_returns_keyboard(self):
        """队列状态要带内联键盘，这是 Telegram 原生交互的核心。"""
        r = self.send("tg-restricted-relay", "/status")[0]
        self.assertEqual(r.kind, "keyboard")
        self.assertIn("inline_keyboard", r.keyboard)

    def test_group_command_with_botname(self):
        """群里发的 /status@bot 必须命中，不能落到「未识别」。"""
        r = self.send("tg-restricted-relay", "/status@my_relay_bot")[0]
        self.assertEqual(r.kind, "keyboard")
        self.assertNotIn("未识别", r.text)

    def test_help_with_botname(self):
        r = self.send("tg-restricted-relay", "/help@my_relay_bot")[0]
        self.assertNotIn("未识别", r.text)

    def test_at_mention_stripped(self):
        """@ 提及前缀必须剥离（strip_mention 此前是死代码）。"""
        r = self.send("tg-restricted-relay", "@my_relay_bot /status")[0]
        self.assertEqual(r.kind, "keyboard")
        self.assertNotIn("未识别", r.text)

    def test_keyboard_callback_signup(self):
        """点「报名」按钮应真正写入报名记录。"""
        self.send("tg-form-collector", "发起 周五聚餐 限2人", user="张三")
        ev = self.db.find_records("tg-form-collector", "event", limit=1)[0]
        out = self.bus.telegram_callback("tg-form-collector", f"signup:{ev['id']}", user_name="张三")
        self.assertTrue(any("报名成功" in (o.text or "") for o in out))
        signups = self.db.find_records("tg-form-collector", "signup", limit=10)
        self.assertEqual(len(signups), 1)
        self.assertEqual(signups[0]["data"]["user"], "张三")

    def test_keyboard_callback_duplicate_signup(self):
        """重复报名要给出明确提示，而不是静默重复写入。"""
        self.send("tg-form-collector", "发起 球局 限2人", user="张三")
        ev = self.db.find_records("tg-form-collector", "event", limit=1)[0]
        self.bus.telegram_callback("tg-form-collector", f"signup:{ev['id']}", user_name="张三")
        out = self.bus.telegram_callback("tg-form-collector", f"signup:{ev['id']}", user_name="张三")
        self.assertTrue(any("已经报名过" in (o.text or "") for o in out))
        self.assertEqual(len(self.db.find_records("tg-form-collector", "signup", limit=10)), 1)

    def test_keyboard_callback_roster(self):
        self.send("tg-form-collector", "发起 聚餐 限3人", user="张三")
        ev = self.db.find_records("tg-form-collector", "event", limit=1)[0]
        self.bus.telegram_callback("tg-form-collector", f"signup:{ev['id']}", user_name="张三")
        out = self.bus.telegram_callback("tg-form-collector", f"roster:{ev['id']}", user_name="张三")
        self.assertTrue(any("张三" in (o.text or "") for o in out))

    def test_commands_declared(self):
        """每个 TG 机器人都要声明命令菜单，供 setMyCommands 使用。"""
        for bot in (TgRestrictedRelay, TgFormCollector):
            cmds = bot.set_my_commands()
            self.assertTrue(cmds, f"{bot.bot_id} 未声明命令")
            for c in cmds:
                self.assertRegex(c["command"], r"^[a-z0-9_]+$")
                self.assertGreaterEqual(len(c["description"]), 3)


# ================================================================ 微信
class TestWechatUi(unittest.TestCase):
    def test_cn_number(self):
        """中文数字必须从左往右解析（历史上「二十八」被算成 100）。"""
        self.assertEqual(cn_number("二十八"), 28)
        self.assertEqual(cn_number("三十五"), 35)
        self.assertEqual(cn_number("十五"), 15)
        self.assertEqual(cn_number("一百二十"), 120)
        self.assertEqual(cn_number("两千"), 2000)
        self.assertEqual(cn_number("九十九"), 99)
        self.assertEqual(cn_number("一百零二"), 102)
        # 口语规则：末位补十位
        self.assertEqual(cn_number("一百二"), 120)

    def test_parse_money_units(self):
        self.assertEqual(parse_money("午饭28")[1], 28)
        self.assertEqual(parse_money("午饭 28.5")[1], 28.5)
        self.assertEqual(parse_money("打车三十五块")[1], 35)
        self.assertIsNone(parse_money("没有数字")[1])

    def test_extract_expense_spoken(self):
        self.assertEqual(extract_expense("午饭28"), ("午饭", 28.0))
        self.assertEqual(extract_expense("打车花了35"), ("打车", 35.0))
        self.assertEqual(extract_expense("午饭 二十八"), ("午饭", 28.0))

    def test_extract_expense_not_confused(self):
        """查询句与收入句不能被当成消费。"""
        self.assertIsNone(extract_expense("帮我看一下本月账单"))
        self.assertIsNone(extract_expense("工资12000"))
        self.assertIsNone(extract_expense("今天天气不错"))
        self.assertIsNone(extract_expense("午饭"))
        self.assertIsNone(extract_expense("28"))

    def test_compound_word_not_split(self):
        """「买菜」不能被拆成「菜」（分类会错）。"""
        item, amount = extract_expense("买菜12.5")
        self.assertEqual(amount, 12.5)
        self.assertEqual(item, "买菜")

    def test_extract_reminder(self):
        self.assertEqual(extract_reminder("提醒我明天下午三点交房租"), ("明天下午", "三点交房租"))
        self.assertEqual(extract_reminder("别忘了周五还信用卡"), ("周五", "还信用卡"))
        self.assertEqual(extract_reminder("明天下午三点提醒我交房租"), ("明天下午三点", "交房租"))
        self.assertIsNone(extract_reminder("提醒"))

    def test_normalize_query(self):
        """礼貌壳要连着动词一起剥，否则「查一下」剥不掉「查」。"""
        self.assertEqual(normalize_query("帮我查一下好友列表"), "好友列表")
        self.assertEqual(normalize_query("请问帮我看看域名列表"), "域名列表")
        self.assertEqual(normalize_query("帮我看一下本月账单"), "本月账单")

    def test_segmenter_folds_long_list(self):
        """微信气泡超一屏要折叠，不然没法看。"""
        seg = Segmenter(max_lines=5, max_chars=1000)
        lines = [f"第{i}行" for i in range(20)]
        out = seg.fold(lines)
        self.assertLessEqual(len(out), 6)
        self.assertTrue(out[-1].startswith("… 还有"))

    def test_segmenter_keeps_short_list(self):
        seg = Segmenter()
        lines = ["短列表"]
        self.assertEqual(seg.fold(lines), lines)


class TestWechatBots(unittest.TestCase):
    def setUp(self):
        self.db = Database(":memory:")
        self.bus = MessageBus(self.db)
        self.bus.register(WxQuickLedger(self.db, self.bus))
        self.bus.register(WxLifeCron(self.db, self.bus))

    def tearDown(self):
        self.db.close()

    def send(self, bot, text, user="爸爸"):
        return self.bus.send_simulated(bot, text, user_name=user)[0].text

    def test_spoken_expense_recorded(self):
        """「午饭28」应直接记成一笔账。"""
        out = self.send("wx-quick-ledger", "午饭28")
        self.assertIn("已记账", out)
        self.assertIn("午饭", out)
        rows = self.db.find_records("wx-quick-ledger", "expense", limit=5)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["data"]["amount"], 28)

    def test_spoken_income_recorded(self):
        out = self.send("wx-quick-ledger", "工资12000")
        self.assertIn("已记收入", out)
        self.assertIn("工资", out)
        rows = self.db.find_records("wx-quick-ledger", "income", limit=5)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["data"]["amount"], 12000)

    def test_polite_query_not_treated_as_expense(self):
        """「帮我看一下本月账单」是查询，不能记一笔账。"""
        out = self.send("wx-quick-ledger", "帮我看一下本月账单")
        self.assertIn("账单", out)
        self.assertNotIn("已记账", out)
        self.assertEqual(len(self.db.find_records("wx-quick-ledger", "expense", limit=5)), 0)

    def test_spoken_reminder_created(self):
        out = self.send("wx-life-cron", "别忘了周五还信用卡")
        self.assertIn("已创建提醒", out)
        self.assertIn("还信用卡", out)
        rows = self.db.find_records("wx-life-cron", "reminder", limit=5)
        self.assertEqual(len(rows), 1)

    def test_spoken_reminder_title_has_no_pronoun(self):
        """标题不能带上「我」这种主语碎片。"""
        self.send("wx-life-cron", "提醒我明天下午三点交房租")
        rows = self.db.find_records("wx-life-cron", "reminder", limit=5)
        self.assertTrue(rows)
        title = rows[0]["data"]["title"]
        self.assertNotIn("我", title)
        self.assertIn("交房租", title)


if __name__ == "__main__":
    unittest.main()
