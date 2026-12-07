"""微信 6 机器人核心逻辑测试。"""
import os
import tempfile
import unittest
from datetime import date, timedelta

import bootstrap  # noqa: F401
from core.bus import MessageBus
from core.db import Database

from bots.wechat.wx_file_secretary import WxFileSecretary, categorize
from bots.wechat.wx_group_radar import build_digest, parse_chat_lines
from bots.wechat.wx_life_cron import WxLifeCron
from bots.wechat.wx_quick_ledger import WxQuickLedger
from bots.wechat.wx_social_crm import WxSocialCrm, next_birthday
from bots.wechat.wx_work_copilot import WxWorkCopilot


class WxWorld:
    def __init__(self):
        self.db = Database(":memory:")
        self.bus = MessageBus(self.db)
        self.copilot = self.bus.register(WxWorkCopilot(self.db, self.bus))
        self.crm = self.bus.register(WxSocialCrm(self.db, self.bus))
        self.radar = self.bus.register(WxGroupRadar := __import__("bots.wechat.wx_group_radar", fromlist=["WxGroupRadar"]).WxGroupRadar(self.db, self.bus))
        self.ledger = self.bus.register(WxQuickLedger(self.db, self.bus))
        self.files = self.bus.register(WxFileSecretary(self.db, self.bus))
        self.cron = self.bus.register(WxLifeCron(self.db, self.bus))

    def send(self, bot_id, text, user="测试用户"):
        return self.bus.send_simulated(bot_id, text, user_name=user)


class TestWorkCopilot(unittest.TestCase):
    def setUp(self):
        self.w = WxWorld()
        self.today = date.today()

    def test_extract_todos(self):
        chat = (
            "产品经理: 新版注册页 P0 紧急，明天必须上线\n"
            "小王: 收到\n"
            "产品经理: 另外 12月25日 前要完成年度复盘报告\n"
            "老板娘: 哈哈哈\n"
            "运营: 周五前回复用户反馈汇总\n"
            "小王: 好的没问题\n"
        )
        reply = self.w.send("wx-work-copilot", chat)[0].text
        self.assertIn("已提取 3 条待办", reply)
        rows = self.w.db.find_records("wx-work-copilot", "todo")
        texts = {r["data"]["text"] for r in rows}
        self.assertEqual(len(texts), 3)
        # 水贴未被提取
        self.assertFalse(any("收到" == t for t in texts))
        self.assertFalse(any("哈哈哈" in t for t in texts))
        # 截止时间与优先级
        due_map = {r["data"]["text"]: (r["data"]["due"], r["data"]["priority"]) for r in rows}
        new_reg = next(t for t in due_map if "注册页" in t)
        self.assertEqual(due_map[new_reg][1], "P0")
        self.assertEqual(due_map[new_reg][0], (self.today + timedelta(days=1)).isoformat())
        report = next(t for t in due_map if "复盘" in t)
        # 「12月25日」解析为今年；若已过则顺延到明年（与 parse_cn_date 规则一致）
        expect = date(self.today.year, 12, 25)
        if expect < self.today:
            expect = date(self.today.year + 1, 12, 25)
        self.assertEqual(due_map[report][0], expect.isoformat())

    def test_list_done_cancel_and_brief(self):
        chat = "紧急：今晚 8 点前提交周报\n记得预约下周三的会议室"
        self.w.send("wx-work-copilot", chat)
        lst = self.w.send("wx-work-copilot", "待办列表")[0].text
        self.assertIn("周报", lst)
        ids = [r["id"] for r in self.w.db.find_records("wx-work-copilot", "todo")]
        done = self.w.send("wx-work-copilot", f"完成 {ids[0]}")[0].text
        self.assertIn("已完成", done)
        cancel = self.w.send("wx-work-copilot", f"取消 {ids[1]}")[0].text
        self.assertIn("已取消", cancel)
        # 逾期简报：把周报的 due 改成昨天
        past = (self.today - timedelta(days=1)).isoformat()
        self.w.db.update_record(ids[0], {"due": past, "status": "open", "done_at": None})
        # 恢复一条 open 的今日待办
        self.w.db.update_record(ids[0], {"due": past})
        morning = self.w.send("wx-work-copilot", "简报 早")[0].text
        self.assertIn("早间工作简报", morning)
        self.assertIn("逾期（1）", morning)


class TestSocialCrm(unittest.TestCase):
    def setUp(self):
        self.w = WxWorld()
        self.today = date.today()

    def test_friend_profile_birthday(self):
        self.w.send("wx-social-crm", "好友添加 张三 生日12-01 喜好=咖啡,摄影 备注=大学室友")
        prof = self.w.send("wx-social-crm", "好友 张三")[0].text
        self.assertIn("张三", prof)
        self.assertIn("12-01", prof)
        self.assertIn("咖啡、摄影", prof)
        self.assertIn("大学室友", prof)
        # 距生日天数：用相对日期验证算法，不写死「今天」
        mmdd = (self.today + timedelta(days=3)).strftime("%m-%d")
        d, n = next_birthday(mmdd, self.today)
        self.assertEqual(n, 3)
        self.assertEqual((d - self.today).days, n)
        # 已过去的生日应自动滚到明年
        past_mmdd = (self.today - timedelta(days=2)).strftime("%m-%d")
        _, n_next = next_birthday(past_mmdd, self.today)
        self.assertGreater(n_next, 300)

    def test_borrow_return_overdue(self):
        self.w.send("wx-social-crm", "好友添加 张三 喜好=阅读")
        self.w.send("wx-social-crm", "好友添加 李四 喜好=跑步")
        self.w.send("wx-social-crm", "借出 张三 《深入理解计算机系统》 期限30天")
        prof = self.w.send("wx-social-crm", "好友 张三")[0].text
        self.assertIn("外借中", prof)
        self.w.send("wx-social-crm", "归还 张三 深入理解计算机系统")
        prof2 = self.w.send("wx-social-crm", "好友 张三")[0].text
        self.assertIn("已还", prof2)
        # 逾期场景：借出后回拨 due
        self.w.send("wx-social-crm", "借出 李四 《算法导论》 期限1天")
        rows = [r for r in self.w.crm._borrows() if r["data"]["friend"] == "李四"]
        past = (self.today - timedelta(days=3)).isoformat()
        self.w.db.update_record(rows[0]["id"], {"due": past})
        rem = self.w.send("wx-social-crm", "提醒")[0].text
        self.assertIn("算法导论", rem)
        self.assertIn("到期未还", rem)

    def test_memo_and_birthday_reminder(self):
        # 生日 10 天后、备忘 3 天后：均在提醒窗口内（生日 ≤14 天 / 备忘 ≤7 天）
        soon_birthday = (self.today + timedelta(days=10)).strftime("%m-%d")
        self.w.send("wx-social-crm", f"好友添加 王五 生日{soon_birthday} 喜好=骑行")
        self.w.send("wx-social-crm", "备忘 约饭 王五 3天后")
        rem = self.w.send("wx-social-crm", "提醒")[0].text
        self.assertIn("王五 的生日还有", rem)
        self.assertIn("约饭", rem)
        lst = self.w.send("wx-social-crm", "好友列表")[0].text
        self.assertIn("王五", lst)


class TestGroupRadar(unittest.TestCase):
    CHAT = (
        "张三: 域名续费的问题定下来了，统一走阿里云，明天提交工单\n"
        "李四: 收到\n"
        "张三: 另外监控告警接入了新面板 https://grafana.example.com/d/abc\n"
        "王五: 哈哈哈哈\n"
        "李四: 服务器磁盘快满了，本周五前清理 /var/log 日志\n"
        "王五: ok\n"
        "赵六: 域名SSL证书什么时候更新？谁负责跟进？\n"
        "张三: 我来跟进SSL证书，下周三前搞定\n"
        "王五: 👍👍\n"
    )

    def test_parse_and_water_filter(self):
        msgs = parse_chat_lines(self.CHAT)
        self.assertEqual(len(msgs), 9)
        digest = build_digest(msgs)
        self.assertEqual(digest["total"], 9)
        self.assertEqual(digest["water"], 4)  # 收到/哈哈哈/ok/👍👍
        self.assertEqual(digest["valid"], 5)

    def test_digest_content(self):
        reply = self.w_send_radar()
        self.assertIn("过滤水贴 4 条", reply)
        self.assertIn("核心话题", reply)
        self.assertIn("域名", reply)
        self.assertIn("共享链接", reply)
        self.assertIn("grafana.example.com", reply)
        self.assertIn("待回复", reply)
        self.assertIn("SSL", reply)
        # 摘要入库可检索
        hist = self.w.send("wx-group-radar", "摘要历史")[0].text
        self.assertIn("群聊摘要", hist)
        found = self.w.send("wx-group-radar", "摘要 SSL")[0].text
        self.assertIn("命中", found)

    def w_send_radar(self):
        return self.w.send("wx-group-radar", self.CHAT)[0].text

    def setUp(self):
        self.w = WxWorld()


class TestQuickLedger(unittest.TestCase):
    def setUp(self):
        self.w = WxWorld()

    def test_expense_income_auto_category(self):
        r1 = self.w.send("wx-quick-ledger", "记一笔 午餐 28元 加班餐")[0].text
        self.assertIn("已记账 #1", r1)
        self.assertIn("餐饮", r1)
        r2 = self.w.send("wx-quick-ledger", "打车 35元")[0].text
        self.assertIn("交通", r2)
        r3 = self.w.send("wx-quick-ledger", "收入 工资 12000")[0].text
        self.assertIn("已记收入", r3)
        rec = next(r for r in self.w.ledger._records("expense") if r["data"]["item"] == "午餐")
        self.assertEqual(rec["data"]["category"], "餐饮")
        rec2 = next(r for r in self.w.ledger._records("expense") if r["data"]["item"] == "打车")
        self.assertEqual(rec2["data"]["category"], "交通")

    def test_aa_and_balance(self):
        r1 = self.w.send("wx-quick-ledger", "AA 聚餐 200 4人")[0].text
        self.assertIn("人均 ¥50", r1)
        r = self.w.send("wx-quick-ledger", "AA 午餐 100 张三 李四")[0].text
        self.assertIn("人均 ¥33.33", r)
        # 往来张三：只有明确参与者的 AA 计入（午餐 33.33；聚餐按人数未具名不计）
        bal = self.w.send("wx-quick-ledger", "往来 张三")[0].text
        self.assertIn("应付：¥33.33", bal)
        # 汇总视图含未具名 4 人餐的应收
        summary = self.w.send("wx-quick-ledger", "往来")[0].text
        self.assertIn("AA 往来汇总", summary)
        self.assertIn("李四", summary)

    def test_bill_and_report(self):
        self.w.send("wx-quick-ledger", "记一笔 午餐 28")
        self.w.send("wx-quick-ledger", "记一笔 地铁 4")
        self.w.send("wx-quick-ledger", "收入 红包 66")
        bill = self.w.send("wx-quick-ledger", "账单")[0].text
        self.assertIn("支出 2 笔 ¥32", bill)
        self.assertIn("收入 1 笔 ¥66", bill)
        report = self.w.send("wx-quick-ledger", "报表")[0].text
        self.assertIn("月度报表", report)
        self.assertIn("餐饮", report)
        self.assertIn("交通", report)
        self.assertIn("结余 ¥34", report)


class TestFileSecretary(unittest.TestCase):
    def setUp(self):
        self.w = WxWorld()

    def test_categorize(self):
        self.assertEqual(categorize("a.pdf"), "文档")
        self.assertEqual(categorize("b.JPG"), "图片")
        self.assertEqual(categorize("c.mp4"), "音视频")
        self.assertEqual(categorize("d.zip"), "压缩包")
        self.assertEqual(categorize("e.py"), "代码")
        self.assertEqual(categorize("f.xyz"), "其他")

    def test_archive_preview_and_index(self):
        out = self.w.send("wx-file-secretary", "归档 D:/docs/年度报告 v2 final.docx 项目=年度总结")[0].text
        self.assertIn("归档方案预览", out)
        today = date.today().strftime("%Y%m%d")
        self.assertIn(f"{today}_文档_年度总结_年度报告_v2_final.docx", out)
        found = self.w.send("wx-file-secretary", "检索 年度报告")[0].text
        self.assertIn("检索到 1 个文件", found)
        self.assertIn("文档", found)

    def test_archive_execute_real_move(self):
        with tempfile.TemporaryDirectory() as td:
            self.w.files.archive_root = os.path.join(td, "archive")
            src = os.path.join(td, "report final.pdf")
            with open(src, "wb") as f:
                f.write(b"%PDF fake")
            out = self.w.send("wx-file-secretary", f"归档执行 {src}")[0].text
            self.assertIn("已归档移动", out)
            today = date.today().strftime("%Y%m%d")
            dest = os.path.join(td, "archive", "文档", f"{today}_文档_report_final.pdf")
            self.assertTrue(os.path.exists(dest))
            self.assertFalse(os.path.exists(src))
            lst = self.w.send("wx-file-secretary", "文件列表")[0].text
            self.assertIn("已移动", lst)


class TestLifeCron(unittest.TestCase):
    def setUp(self):
        self.w = WxWorld()
        self.today = date.today()

    def test_create_reminders(self):
        r1 = self.w.send("wx-life-cron", "提醒 每天 健身打卡")[0].text
        self.assertIn("每天", r1)
        r2 = self.w.send("wx-life-cron", "提醒 每月1号 交房租")[0].text
        self.assertIn("每月1号", r2)
        r3 = self.w.send("wx-life-cron", "提醒 每周二 写周报")[0].text
        self.assertIn("每周", r3)
        r4 = self.w.send("wx-life-cron", f"提醒 {date(2026,12,25).isoformat()} 体检")[0].text
        self.assertIn("一次性", r4)
        bad = self.w.send("wx-life-cron", "提醒 胡乱表达式xyz 提醒")[0].text
        self.assertIn("未能识别", bad)

    def test_checkin_streak_and_next(self):
        self.w.send("wx-life-cron", "提醒 每天 喝水打卡")
        out = self.w.send("wx-life-cron", "打卡 喝水打卡")[0].text
        self.assertIn("打卡成功", out)
        self.assertIn("下次", out)
        # 连续两天打卡
        rec = self.w.cron._find("喝水打卡")
        self.w.db.update_record(rec["id"], {"last_done": (self.today - timedelta(days=1)).isoformat()})
        out2 = self.w.send("wx-life-cron", "打卡 喝水打卡")[0].text
        self.assertIn("连续 2 天", out2)

    def test_once_postpone_and_list(self):
        self.w.send("wx-life-cron", f"提醒 {(self.today + timedelta(days=2)).isoformat()} 汽车保养")
        lst = self.w.send("wx-life-cron", "清单")[0].text
        self.assertIn("汽车保养", lst)
        rec = self.w.cron._find("汽车保养")
        post = self.w.send("wx-life-cron", f"顺延 {rec['id']} 5天")[0].text
        self.assertIn("+5 天", post)
        rec2 = self.w.cron._find("汽车保养")
        self.assertEqual(rec2["data"]["due"], (self.today + timedelta(days=7)).isoformat())

    def test_scheduled_digest_overdue(self):
        self.w.send("wx-life-cron", f"提醒 {(self.today - timedelta(days=1)).isoformat()} 缴电费")
        outs = self.w.cron.scheduled()
        self.assertIn("缴电费", outs[0].text)
        self.assertIn("逾期", outs[0].text)


if __name__ == "__main__":
    unittest.main()
