"""第五批机器人测试：微信 6 + Telegram 5 + 飞书 3 + 通用 2。

只覆盖各模块的核心指令与关键边界，保证「能跑通、有结果、不写死日期」。
"""
import hashlib
import json
import os
import tempfile
import unittest
from datetime import date, timedelta

import bootstrap  # noqa: F401
from core.bus import MessageBus
from core.db import Database

from bots.core.help_center import CoreHelpCenter
from bots.core.omni_search import CoreOmniSearch
from bots.feishu.feishu_asset_ledger import FeishuAssetLedger
from bots.feishu.feishu_contract_guard import FeishuContractGuard
from bots.feishu.feishu_oncall_roster import FeishuOncallRoster
from bots.telegram.tg_form_collector import TgFormCollector
from bots.telegram.tg_keyword_radar import TgKeywordRadar
from bots.telegram.tg_link_toolbox import TgLinkToolbox
from bots.telegram.tg_media_indexer import TgMediaIndexer
from bots.telegram.tg_release_watch import TgReleaseWatch
from bots.wechat.wx_budget_guard import WxBudgetGuard
from bots.wechat.wx_habit_coach import WxHabitCoach
from bots.wechat.wx_quick_ledger import WxQuickLedger
from bots.wechat.wx_recipe_book import WxRecipeBook
from bots.wechat.wx_shopping_list import WxShoppingList
from bots.wechat.wx_social_crm import WxSocialCrm
from bots.wechat.wx_subscription_keeper import WxSubscriptionKeeper
from bots.wechat.wx_vehicle_keeper import WxVehicleKeeper

ALL = (
    WxHabitCoach, WxBudgetGuard, WxSubscriptionKeeper, WxVehicleKeeper, WxShoppingList, WxRecipeBook,
    TgLinkToolbox, TgKeywordRadar, TgReleaseWatch, TgMediaIndexer, TgFormCollector,
    FeishuContractGuard, FeishuAssetLedger, FeishuOncallRoster,
    CoreHelpCenter, CoreOmniSearch, WxQuickLedger, WxSocialCrm,
)


class World:
    def __init__(self):
        self.db = Database(":memory:")
        self.bus = MessageBus(self.db)
        for cls in ALL:
            self.bus.register(cls(self.db, self.bus))

    def send(self, bot_id, text, user="测试用户"):
        return self.bus.send_simulated(bot_id, text, user_name=user)[0].text


class Base(unittest.TestCase):
    def setUp(self):
        self.w = World()

    def tearDown(self):
        self.w.db.close()

    def text(self, bot, msg, user="测试用户"):
        return self.w.send(bot, msg, user=user)

    def out(self, bot, msg, user="测试用户"):
        """取回复对象本身（可能是卡片）。"""
        return self.w.bus.send_simulated(bot, msg, user_name=user)[0]

    def flat(self, bot, msg, user="测试用户"):
        """把回复统一成可断言的文本：卡片序列化为 JSON，文本原样返回。"""
        o = self.out(bot, msg, user=user)
        if o.kind == "card" and o.card:
            return json.dumps(o.card, ensure_ascii=False)
        return o.text


class TestHabitCoach(Base):
    def test_create_checkin_and_streak(self):
        out = self.text("wx-habit-coach", "习惯 早起")
        self.assertIn("已创建习惯", out)
        out = self.text("wx-habit-coach", "打卡 早起")
        self.assertIn("打卡成功", out)
        self.assertIn("连续 1 天", out)
        # 同一天重复打卡不重复计数
        again = self.text("wx-habit-coach", "打卡 早起")
        self.assertIn("已经打过卡", again)
        rows = self.w.db.find_records("wx-habit-coach", "habit")
        self.assertEqual(len(rows[0]["data"]["checkins"]), 1)

    def test_weekly_target_and_report(self):
        self.text("wx-habit-coach", "习惯 跑步 每周3次")
        rows = self.w.db.find_records("wx-habit-coach", "habit")
        self.assertEqual(rows[0]["data"]["target"], 3)
        out = self.text("wx-habit-coach", "周报")
        self.assertIn("习惯周报", out)
        self.assertIn("0/3", out)


class TestBudgetGuard(Base):
    def test_budget_uses_ledger_data(self):
        self.text("wx-quick-ledger", "记一笔 午餐 28元")
        self.text("wx-quick-ledger", "记一笔 打车 35元")
        self.text("wx-budget-guard", "预算 总 3000")
        out = self.text("wx-budget-guard", "预算")
        self.assertIn("预算执行", out)
        self.assertIn("3,000", out)
        # 已花 = 28 + 35
        self.assertIn("63", out)

    def test_over_budget_warning(self):
        self.text("wx-quick-ledger", "记一笔 午餐 100元")
        self.text("wx-budget-guard", "预算 餐饮 50")
        out = self.text("wx-budget-guard", "预算")
        self.assertIn("超支", out)


class TestSubscriptionKeeper(Base):
    def test_annual_cost(self):
        soon = (date.today() + timedelta(days=5)).strftime("%m-%d")
        self.text("wx-subscription-keeper", f"订阅 Netflix 68/月 到期{soon}")
        self.text("wx-subscription-keeper", f"订阅 云盘 120/年 到期{(date.today() + timedelta(days=200)).isoformat()}")
        out = self.text("wx-subscription-keeper", "订阅支出")
        # 年化 = 68*12 + 120
        self.assertIn("936", out)
        due = self.text("wx-subscription-keeper", "即将到期 7")
        self.assertIn("Netflix", due)

    def test_cancel_excludes_from_cost(self):
        self.text("wx-subscription-keeper", "订阅 音乐 10/月")
        self.text("wx-subscription-keeper", "退订 音乐")
        out = self.text("wx-subscription-keeper", "订阅支出")
        self.assertIn("还没有在用订阅", out)


class TestVehicleKeeper(Base):
    def test_expiry_and_cycle_rollover(self):
        due = (date.today() + timedelta(days=10)).isoformat()
        out = self.text("wx-vehicle-keeper", f"车辆 保养 到期 {due} 周期12月")
        self.assertIn("已添加", out)
        self.assertIn("10 天", out)
        done = self.text("wx-vehicle-keeper", "完成 保养")
        self.assertIn("下次到期", done)
        # 完成后到期日应往后推一年左右
        rows = self.w.db.find_records("wx-vehicle-keeper", "expiry")
        new_due = date.fromisoformat(rows[0]["data"]["due"])
        self.assertGreater(new_due, date.fromisoformat(due) + timedelta(days=300))

    def test_certificate_kind(self):
        self.text("wx-vehicle-keeper", "证件 驾照 到期 2028-06-15")
        out = self.text("wx-vehicle-keeper", "证件列表")
        self.assertIn("驾照", out)
        veh = self.text("wx-vehicle-keeper", "车辆列表")
        self.assertIn("还没有车辆记录", veh)


class TestShoppingList(Base):
    def test_add_check_and_clear(self):
        self.text("wx-shopping-list", "清单 买菜")
        out = self.text("wx-shopping-list", "加 买菜 西红柿 2斤")
        self.assertIn("西红柿 2斤", out)
        self.text("wx-shopping-list", "加 买菜 鸡蛋")
        view = self.text("wx-shopping-list", "清单 买菜")
        self.assertIn("待买 2", view)
        self.text("wx-shopping-list", "买 西红柿")
        view2 = self.text("wx-shopping-list", "清单 买菜")
        self.assertIn("待买 1", view2)
        self.text("wx-shopping-list", "清空 买菜")
        view3 = self.text("wx-shopping-list", "清单 买菜")
        self.assertIn("待买 1", view3)
        self.assertNotIn("✅ 西红柿", view3)

    def test_same_item_not_duplicated(self):
        self.text("wx-shopping-list", "清单 买菜")
        self.text("wx-shopping-list", "加 买菜 牛奶")
        out = self.text("wx-shopping-list", "加 买菜 牛奶")
        self.assertIn("已经在", out)


class TestRecipeBook(Base):
    def test_create_search_and_cook(self):
        out = self.text("wx-recipe-book", "菜谱 番茄炒蛋 食材=番茄,鸡蛋 步骤=打蛋;炒蛋;下番茄")
        self.assertIn("已收录菜谱", out)
        detail = self.text("wx-recipe-book", "菜谱 番茄")
        self.assertIn("打蛋", detail)
        self.text("wx-recipe-book", "做了 番茄炒蛋")
        rows = self.w.db.find_records("wx-recipe-book", "recipe")
        self.assertEqual(rows[0]["data"]["times"], 1)

    def test_random_recommend(self):
        self.text("wx-recipe-book", "菜谱 青椒肉丝 食材=青椒,肉丝 步骤=腌肉;炒肉")
        out = self.text("wx-recipe-book", "今天吃什么")
        self.assertIn("今天吃", out)


class TestLinkToolbox(Base):
    def test_clean_tracking_params(self):
        out = self.text("tg-link-toolbox",
                        "清洗 https://example.com/a?id=3&utm_source=x&utm_medium=y&fbclid=z")
        self.assertIn("去掉 3 个参数", out)
        self.assertIn("https://example.com/a?id=3", out)

    def test_extract_and_shortlink(self):
        out = self.text("tg-link-toolbox", "提取 https://a.com/x 和 https://b.com/y")
        self.assertIn("提取到 2 个链接", out)
        short = self.text("tg-link-toolbox", "短链 https://example.com/very/long")
        code = hashlib.sha1(b"https://example.com/very/long").hexdigest()[:6]
        self.assertIn(code, short)
        back = self.text("tg-link-toolbox", f"展开 {code}")
        self.assertIn("https://example.com/very/long", back)


class TestKeywordRadar(Base):
    def test_scan_excludes_own_keyword_records(self):
        self.w.db.add_record("tg-omni-collector", "resource", {}, raw_text="漏洞扫描工具推荐")
        self.text("tg-keyword-radar", "关键词 加 漏洞")
        out = self.text("tg-keyword-radar", "雷达")
        self.assertIn("命中 1 条", out)
        # 不应命中雷达自己的关键词记录
        self.assertNotIn("[tg-keyword-radar]", out)

    def test_delete_keyword(self):
        self.text("tg-keyword-radar", "关键词 加 域名")
        out = self.text("tg-keyword-radar", "关键词 删 域名")
        self.assertIn("已取消", out)
        self.assertIn("还没有关键词", self.text("tg-keyword-radar", "关键词 列表"))


class TestReleaseWatch(Base):
    def test_check_then_stable(self):
        self.text("tg-release-watch", "监控 add sqlite/sqlite")
        first = self.text("tg-release-watch", "检查更新")
        self.assertIn("新版本", first)
        second = self.text("tg-release-watch", "检查更新")
        self.assertIn("都是最新的", second)

    def test_add_requires_owner_repo(self):
        out = self.text("tg-release-watch", "监控 add badformat")
        self.assertIn("owner/repo", out)


class TestMediaIndexer(Base):
    def test_index_stats_and_duplicates(self):
        with tempfile.TemporaryDirectory() as td:
            with open(os.path.join(td, "a.jpg"), "wb") as f:
                f.write(b"x" * 1000)
            with open(os.path.join(td, "b.jpg"), "wb") as f:
                f.write(b"x" * 1000)
            with open(os.path.join(td, "c.mp4"), "wb") as f:
                f.write(b"y" * 5000)
            out = self.text("tg-media-indexer", "索引 " + td)
            self.assertIn("3 个文件", out)
            stats = self.text("tg-media-indexer", "索引统计")
            self.assertIn("图片", stats)
            self.assertIn("视频", stats)
            dup = self.text("tg-media-indexer", "重复文件")
            self.assertIn("1 组重复", dup)
            big = self.text("tg-media-indexer", "大文件 1")
            self.assertIn("c.mp4", big)

    def test_missing_dir(self):
        out = self.text("tg-media-indexer", "索引 ./no-such-dir-xyz")
        self.assertIn("目录不存在", out)


class TestFormCollector(Base):
    def test_signup_limit_and_cancel(self):
        self.text("tg-form-collector", "发起 周五聚餐 限2人", user="张三")
        out = self.text("tg-form-collector", "报名 周五聚餐", user="张三")
        self.assertIn("1/2", out)
        self.text("tg-form-collector", "报名 周五聚餐", user="李四")
        full = self.text("tg-form-collector", "报名 周五聚餐", user="王五")
        self.assertIn("名额已满", full)
        cancel = self.text("tg-form-collector", "取消报名 周五聚餐", user="李四")
        self.assertIn("已取消", cancel)
        roster = self.text("tg-form-collector", "名单 周五聚餐", user="张三")
        self.assertIn("张三", roster)
        self.assertNotIn("李四", roster)

    def test_duplicate_signup(self):
        self.text("tg-form-collector", "发起 球局", user="张三")
        self.text("tg-form-collector", "报名 球局", user="张三")
        out = self.text("tg-form-collector", "报名 球局", user="张三")
        self.assertIn("已经报名过", out)


class TestContractGuard(Base):
    def test_create_inspect_and_renew(self):
        soon = (date.today() + timedelta(days=20)).isoformat()
        out = self.text("feishu-contract-guard",
                        f"录入合同 名称=运维服务 对方=XX科技 金额=60000 到期={soon} 负责人=张三")
        self.assertIn("已录入合同", out)
        self.assertIn("30天内到期", out)
        rows = self.text("feishu-contract-guard", "合同巡检")
        self.assertIn("【30天内到期】", rows)
        renew = self.text("feishu-contract-guard", "续签 1")
        self.assertIn("已续签", renew)

    def test_missing_due_rejected(self):
        out = self.text("feishu-contract-guard", "录入合同 名称=无日期合同")
        self.assertIn("缺少到期日期", out)

    def test_value_with_spaces(self):
        due = (date.today() + timedelta(days=100)).isoformat()
        self.text("feishu-contract-guard", f"录入合同 名称=年度 框架 协议 到期={due}")
        out = self.flat("feishu-contract-guard", "合同列表")
        self.assertIn("年度 框架 协议", out)


class TestAssetLedger(Base):
    def test_lifecycle(self):
        self.text("feishu-asset-ledger", "录入设备 编号=NB-001 名称=MacBook Pro 类型=笔记本 保修=2026-12-10")
        lend = self.text("feishu-asset-ledger", "领用 NB-001 张三")
        self.assertIn("张三", lend)
        listing = self.flat("feishu-asset-ledger", "设备列表")
        self.assertIn("使用中", listing)
        back = self.text("feishu-asset-ledger", "归还 NB-001")
        self.assertIn("已归还入库", back)
        scrap = self.text("feishu-asset-ledger", "报废 NB-001")
        self.assertIn("已标记报废", scrap)

    def test_duplicate_code(self):
        self.text("feishu-asset-ledger", "录入设备 编号=X-1 名称=测试机")
        out = self.text("feishu-asset-ledger", "录入设备 编号=X-1 名称=另一台")
        self.assertIn("已存在", out)


class TestOncallRoster(Base):
    def test_weekly_rotation_and_swap(self):
        out = self.text("feishu-oncall-roster", "排班 张三,李四,王五")
        self.assertIn("张三", out)
        today = self.text("feishu-oncall-roster", "今日值班")
        self.assertIn("本周值班：张三", today)
        nxt = self.text("feishu-oncall-roster", "下周值班")
        self.assertIn("李四", nxt)
        table = self.flat("feishu-oncall-roster", "排班表")
        self.assertIn("王五", table)
        swap = self.text("feishu-oncall-roster", "换班 张三 李四")
        self.assertIn("李四 → 张三", swap)


class TestMentionStrip(unittest.TestCase):
    """群聊 @ 提及必须先剥离，否则指令匹配会整片失效。"""

    def test_strip_various_platforms(self):
        from core.utils import strip_mention

        self.assertEqual(strip_mention("@_user_1 帮助"), "帮助")
        self.assertEqual(strip_mention("@_user_12 /status"), "/status")
        self.assertEqual(strip_mention("@my_ops_bot 记一笔 午餐 28元"), "记一笔 午餐 28元")
        self.assertEqual(strip_mention("帮助"), "帮助")
        self.assertEqual(strip_mention(""), "")
        # 中间出现的 @ 不应被删（比如邮箱）
        self.assertIn("dev@example.com", strip_mention("查账号 dev@example.com"))


class TestHelpCenterAndSearch(Base):
    def test_help_overview_lists_all(self):
        out = self.text("core-help-center", "帮助")
        self.assertIn("能力总览", out)
        for name in ("习惯打卡教练", "报名接龙", "合同到期管家"):
            self.assertIn(name, out)

    def test_help_by_bot_id(self):
        out = self.text("core-help-center", "帮助 wx-habit-coach")
        self.assertIn("习惯 早起", out)

    def test_global_search(self):
        self.w.db.add_record("wx-social-crm", "friend", {"name": "张三"}, raw_text="张三 生日05-20")
        out = self.text("core-omni-search", "搜 张三")
        self.assertIn("好友关系管家", out)
        restricted = self.text("core-omni-search", "搜 张三 bot=wx-social-crm")
        self.assertIn("张三", restricted)
        empty = self.text("core-omni-search", "搜 张三 bot=wx-quick-ledger")
        self.assertIn("没有找到", empty)


if __name__ == "__main__":
    unittest.main()
