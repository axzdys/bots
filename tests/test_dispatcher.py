"""路由层与 allbot 入口专项测试。

覆盖三类容易回归的行为：
1. 路由匹配    —— 消息是否落到正确的模块（含有歧义关键词的 guard 判定）
2. 聚合返回    —— /status 这类多模块指令是否合并成一条消息 + 一张键盘
3. 开关与归属  —— 模块关闭后不参与路由；配了独立 token 后自动脱离 allbot
"""
import os
import unittest

import bootstrap  # noqa: F401
from core.bus import MessageBus
from core.db import Database
from core.dispatcher import Dispatcher
from core.identity import AllBot, ModuleRegistry
from runtime_context import build_runtime


class RouteWorld(unittest.TestCase):
    """构造一套隔离的运行时（内存库 + 空环境变量）。"""

    def setUp(self):
        # 隔离环境：清掉可能影响开关判定的变量
        self._saved = {}
        for k in list(os.environ):
            if k.startswith("BOT_ENABLED_") or k.startswith("BOT_TOKEN_"):
                self._saved[k] = os.environ.pop(k)
        self.rt = build_runtime(db_path=":memory:")

    def tearDown(self):
        for k, v in self._saved.items():
            os.environ[k] = v
        self.rt.db.close()


class TestRouting(RouteWorld):
    def test_telegram_routes(self):
        """Telegram 常见指令应落到对应模块。"""
        d = self.rt.dispatcher
        cases = [
            ("心跳 web-01", "tg-infra-watch"),
            ("订阅 https://x.com/feed", "tg-rss-monitor"),
            ("监控 add a/b", "tg-release-watch"),
            ("清洗 https://a.com/?utm_source=x", "tg-link-toolbox"),
            ("报名 周五聚餐", "tg-form-collector"),
            ("雷达", "tg-keyword-radar"),
            ("索引统计", "tg-media-indexer"),
        ]
        for text, expect in cases:
            r = d.route("telegram", text)
            self.assertIn(expect, r.bot_ids, f"{text!r} 路由到了 {r.bot_ids}")

    def test_wechat_routes(self):
        d = self.rt.dispatcher
        cases = [
            ("记一笔 午餐 28元", "wx-quick-ledger"),
            ("预算 总 3000", "wx-budget-guard"),
            ("好友列表", "wx-social-crm"),
            ("习惯 早起", "wx-habit-coach"),
            ("订阅 Netflix 68/月", "wx-subscription-keeper"),
            ("菜谱列表", "wx-recipe-book"),
            ("车辆列表", "wx-vehicle-keeper"),
        ]
        for text, expect in cases:
            r = d.route("wechat", text)
            self.assertIn(expect, r.bot_ids, f"{text!r} 路由到了 {r.bot_ids}")

    def test_feishu_routes(self):
        d = self.rt.dispatcher
        cases = [
            ("域名列表", "feishu-domain-guard"),
            ("合同列表", "feishu-contract-guard"),
            ("设备列表", "feishu-asset-ledger"),
            ("排班表", "feishu-oncall-roster"),
            ("账号列表", "feishu-vault-sync"),
            ("巡检周报", "feishu-bitable-reporter"),
        ]
        for text, expect in cases:
            r = d.route("feishu", text)
            self.assertIn(expect, r.bot_ids, f"{text!r} 路由到了 {r.bot_ids}")

    def test_platform_isolation(self):
        """Telegram 的消息不能路由到微信模块，反之亦然。"""
        d = self.rt.dispatcher
        r = d.route("telegram", "记一笔 午餐 28元")
        for bid in r.bot_ids:
            self.assertNotIn(bid, ("wx-quick-ledger", "wx-social-crm"))
        r2 = d.route("wechat", "心跳 web-01")
        for bid in r2.bot_ids:
            self.assertNotIn(bid, ("tg-infra-watch",))

    def test_ambiguous_keywords_use_guard(self):
        """有歧义的关键词靠 guard 区分，而不是简单抢。"""
        d = self.rt.dispatcher
        # 「提醒」：好友生日提醒 vs 生活提醒
        r1 = d.route("wechat", "提醒 好友 张三 生日")
        self.assertIn("wx-social-crm", r1.bot_ids)
        r2 = d.route("wechat", "提醒 每天 健身")
        self.assertIn("wx-life-cron", r2.bot_ids)
        # 「打卡」：习惯教练 vs 生活提醒
        r3 = d.route("wechat", "打卡 早起")
        self.assertIn("wx-habit-coach", r3.bot_ids)
        # 「清单」：购物清单（wx-shopping-list）
        r4 = d.route("wechat", "清单 买菜")
        self.assertIn("wx-shopping-list", r4.bot_ids)

    def test_status_merges_two_modules(self):
        """/status 原本两个模块都认，聚合后应同时命中。"""
        r = self.rt.dispatcher.route("telegram", "/status")
        self.assertEqual(r.mode, "merge")
        self.assertIn("tg-restricted-relay", r.bot_ids)
        self.assertIn("tg-infra-watch", r.bot_ids)

    def test_merge_produces_single_message(self):
        """聚合后应是一条消息 + 一张合并键盘，而不是两条独立回复。"""
        replies = self.rt.dispatcher.dispatch("telegram", "/status")
        self.assertEqual(len(replies), 1, "聚合后应只有一条回复")
        rep = replies[0]
        self.assertIn("转发队列状态", rep.text)
        self.assertIn("merged_from", rep.meta)
        # 两个模块各有一个按钮，合并后应在一张键盘里
        if rep.keyboard:
            rows = rep.keyboard["inline_keyboard"]
            self.assertGreaterEqual(len(rows), 2)

    def test_mention_prefix_is_stripped(self):
        """@ 提及前缀不能让路由失配。"""
        d = self.rt.dispatcher
        r = d.route("telegram", "@my_allbot /status")
        self.assertIn("tg-restricted-relay", r.bot_ids)

    def test_fallback_when_no_match(self):
        """都不匹配时走兜底模块，并标记 matched=False。"""
        r = self.rt.dispatcher.route("telegram", "咕噜咕噜咕噜")
        self.assertFalse(r.matched)
        self.assertTrue(r.bot_ids, "兜底应给出默认模块")

    def test_dispatch_returns_text(self):
        replies = self.rt.dispatcher.dispatch("telegram", "心跳 web-01")
        self.assertTrue(replies)
        self.assertIn("心跳", replies[0].text)

    def test_merge_excludes_modules_that_cannot_handle(self):
        """聚合时要筛掉不认这条消息的模块。

        中文「状态」只有基础设施哨兵认（转发器认的是「队列状态」），
        若不筛掉，聚合回复里会混入「未识别指令」。
        """
        d = self.rt.dispatcher
        r = d.route("telegram", "状态")
        # 转发器不认纯「状态」，应被筛掉
        self.assertIn("tg-infra-watch", r.bot_ids)
        self.assertNotIn("tg-restricted-relay", r.bot_ids)

    def test_merge_reply_has_no_unrecognized_text(self):
        """聚合后的回复里不应出现「未识别指令」。"""
        for text in ("状态", "/status", "队列状态"):
            replies = self.rt.dispatcher.dispatch("telegram", text)
            blob = "\n".join(r.text or "" for r in replies)
            self.assertNotIn("未识别指令", blob, f"{text!r} 的聚合回复混入了未识别")

    def test_handles_declaration_is_used(self):
        """模块声明的 handles_ 决定聚合时的参与与否。"""
        bot = self.rt.bus.bots["tg-restricted-relay"]
        self.assertTrue(hasattr(bot, "handles_"))
        self.assertIn("/status", bot.handles_)
        self.assertNotIn("心跳", bot.handles_)

    def test_merge_keeps_source_modules_in_meta(self):
        """聚合后要保留来源模块信息，供前端展示与回调定位。"""
        replies = self.rt.dispatcher.dispatch("telegram", "/status")
        self.assertTrue(replies)
        meta = replies[0].meta
        self.assertTrue(meta.get("merged"))
        self.assertIn("bot_ids", meta)
        self.assertIn("tg-restricted-relay", meta["bot_ids"])

    def test_single_reply_keeps_source_bot_id(self):
        """非聚合时 meta 要带来源 bot_id。"""
        replies = self.rt.dispatcher.dispatch("telegram", "心跳 web-01")
        self.assertEqual(replies[0].meta.get("bot_id"), "tg-infra-watch")

    def test_module_error_does_not_break_dispatch(self):
        """单个模块抛异常不应让整个入口失败。"""
        d = self.rt.dispatcher

        class Boom:
            bot_id = "tg-infra-watch"
            name = "会炸的模块"
            platform = "telegram"

            def handle(self, msg):
                raise RuntimeError("boom")

        original = d.bus.bots["tg-infra-watch"]
        d.bus.bots["tg-infra-watch"] = Boom()
        try:
            replies = d.dispatch("telegram", "心跳 x")
            self.assertTrue(replies)
            self.assertIn("处理出错", replies[0].text)
        finally:
            d.bus.bots["tg-infra-watch"] = original


class TestModuleRegistry(RouteWorld):
    def test_all_enabled_by_default(self):
        reg = ModuleRegistry(["wx-quick-ledger", "tg-omni-collector"])
        self.assertTrue(reg.is_enabled("wx-quick-ledger"))
        self.assertTrue(reg.in_allbot("wx-quick-ledger"))

    def test_disabled_module_excluded_from_allbot(self):
        os.environ["BOT_ENABLED_WX_QUICK_LEDGER"] = "0"
        reg = ModuleRegistry(["wx-quick-ledger"])
        self.assertFalse(reg.is_enabled("wx-quick-ledger"))
        self.assertFalse(reg.in_allbot("wx-quick-ledger"))
        self.assertEqual(reg.allbot_members("wechat"), [])

    def test_standalone_token_detaches_from_allbot(self):
        """配了独立 token 的模块必须脱离 allbot，否则会收到重复回复。"""
        os.environ["BOT_TOKEN_FEISHU_VAULT_SYNC"] = "cli_独立token"
        reg = ModuleRegistry(["feishu-vault-sync"])
        self.assertTrue(reg.is_standalone("feishu-vault-sync"))
        self.assertFalse(reg.in_allbot("feishu-vault-sync"))
        self.assertEqual(reg.standalone_members("feishu"), ["feishu-vault-sync"])

    def test_disabled_module_not_routed(self):
        """关闭的模块不参与路由，但控制台仍能单独测。"""
        os.environ["BOT_ENABLED_TG_OMNI_COLLECTOR"] = "0"
        rt = build_runtime(db_path=":memory:")
        try:
            r = rt.dispatcher.route("telegram", "收藏 https://x.com/a")
            self.assertNotIn("tg-omni-collector", r.bot_ids)
            # 但直接调模块仍然可用
            rep = rt.bus.send_simulated("tg-omni-collector", "收藏 https://x.com/a")
            self.assertIn("已收藏", rep[0].text)
        finally:
            rt.db.close()

    def test_registry_groups_by_platform(self):
        reg = ModuleRegistry(["wx-a", "wx-b", "tg-c", "feishu-d"])
        self.assertEqual(len(reg.allbot_members("wechat")), 2)
        self.assertEqual(len(reg.allbot_members("telegram")), 1)
        self.assertEqual(len(reg.allbot_members("feishu")), 1)


class TestAllBot(RouteWorld):
    def test_allbot_per_platform(self):
        """每个平台一个 allbot 入口。"""
        self.assertEqual(set(self.rt.allbots.keys()), {"telegram", "wechat", "feishu"})

    def test_allbot_dispatch(self):
        ab = self.rt.allbots["telegram"]
        replies = ab.handle("心跳 web-01")
        self.assertTrue(replies)
        self.assertIn("心跳", replies[0].text)

    def test_allbot_help_lists_members(self):
        ab = self.rt.allbots["wechat"]
        text = ab.help_text()
        self.assertIn("全能助手", text)
        # 应列出至少几个模块名
        self.assertIn("快速记账本", text)

    def test_allbot_uses_router_not_direct(self):
        """allbot 必须经过路由层，而不是直接调用某个模块。

        飞书模块返回的是卡片（不是纯文本），所以要同时看 text 与 card。
        """
        ab = self.rt.allbots["feishu"]
        replies = ab.handle("域名列表")
        self.assertTrue(replies)
        rep = replies[0]
        blob = (rep.text or "") + (rep.card and str(rep.card) or "")
        self.assertIn("域名", blob)
        # 聚合入口必须标记来源模块
        self.assertEqual(rep.meta.get("bot_id"), "feishu-domain-guard")

    def test_reply_carries_source_module(self):
        """每条回复都要带来源 bot_id，前端据此显示来源与处理回调。"""
        replies = self.rt.allbots["telegram"].handle("心跳 web-01")
        self.assertTrue(replies)
        self.assertEqual(replies[0].meta.get("bot_id"), "tg-infra-watch")

    def test_unknown_input_gets_fallback(self):
        """看不懂的话应得到引导性回复，而不是报错。"""
        ab = self.rt.allbots["telegram"]
        replies = ab.handle("咕噜咕噜")
        self.assertTrue(replies)
        self.assertTrue(replies[0].text)


if __name__ == "__main__":
    unittest.main()
