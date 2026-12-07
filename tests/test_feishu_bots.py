"""飞书模块测试：Bitable 引擎字段校验 / 域名预警流转 / 卡片回调 / 加密脱敏 / 周报统计。"""
import json
import unittest
from datetime import date, timedelta

import bootstrap  # noqa: F401
from core.bus import MessageBus
from core.crypto import CryptoBox
from core.db import Database

from bots.feishu.bitable import BitableEngine, BitableError
from bots.feishu.cards import CardBuilder
from bots.feishu.feishu_bitable_reporter import FeishuBitableReporter
from bots.feishu.feishu_domain_guard import (
    DOMAIN_FIELDS,
    DOMAIN_TABLE,
    STATUS_EXPIRED,
    STATUS_OK,
    STATUS_RENEWED,
    STATUS_URGENT,
    STATUS_WARN,
    FeishuDomainGuard,
    compute_status,
)
from bots.feishu.feishu_vault_sync import VAULT_FIELDS, VAULT_TABLE, FeishuVaultSync

MASTER_KEY = "feishu-test-master-key"


class FeishuWorld:
    def __init__(self):
        self.db = Database(":memory:")
        self.bus = MessageBus(self.db)
        self.guard = self.bus.register(FeishuDomainGuard(self.db, self.bus, {"master_key": MASTER_KEY}))
        self.vault = self.bus.register(FeishuVaultSync(self.db, self.bus, {"master_key": MASTER_KEY}))
        self.reporter = self.bus.register(FeishuBitableReporter(self.db, self.bus))

    def send(self, bot_id, text, user="测试用户"):
        return self.bus.send_simulated(bot_id, text, user_name=user)


class TestBitableEngine(unittest.TestCase):
    def setUp(self):
        self.db = Database(":memory:")
        self.engine = BitableEngine(self.db)
        self.engine.create_table("测试表", [
            {"key": "名称", "type": "text", "required": True},
            {"key": "状态", "type": "select", "options": ["A", "B"]},
            {"key": "日期", "type": "date"},
            {"key": "数量", "type": "number"},
            {"key": "邮箱", "type": "email"},
            {"key": "链接", "type": "url"},
            {"key": "标签", "type": "multiSelect", "options": ["x", "y"]},
            {"key": "开关", "type": "checkbox"},
        ])

    def test_create_table_idempotent(self):
        self.engine.create_table("测试表", [{"key": "名称", "type": "text"}])
        self.assertEqual(len(self.engine.field_keys("测试表")), 8)  # 不覆盖
        self.engine.create_table("测试表", [{"key": "名称", "type": "text"}], force=True)
        self.assertEqual(self.engine.field_keys("测试表"), ["名称"])

    def test_field_validation(self):
        with self.assertRaises(BitableError):
            self.engine.add_record("测试表", {"状态": "不存在选项"})       # select 越界
        with self.assertRaises(BitableError):
            self.engine.add_record("测试表", {"日期": "2026/01/01"})       # 日期格式
        with self.assertRaises(BitableError):
            self.engine.add_record("测试表", {"日期": "2026-02-30"})       # 不存在日期
        with self.assertRaises(BitableError):
            self.engine.add_record("测试表", {"数量": "abc"})              # 数字
        with self.assertRaises(BitableError):
            self.engine.add_record("测试表", {"邮箱": "not-an-email"})     # 邮箱
        with self.assertRaises(BitableError):
            self.engine.add_record("测试表", {"链接": "ftp://x"})          # URL
        with self.assertRaises(BitableError):
            self.engine.add_record("测试表", {"标签": "z"})                # 多选越界
        with self.assertRaises(BitableError):
            self.engine.add_record("测试表", {"状态": "A"})                # 缺必填
        with self.assertRaises(BitableError):
            self.engine.add_record("测试表", {"名称": "x", "未知字段": 1})  # 未知字段
        rid = self.engine.add_record("测试表", {
            "名称": "ok", "状态": "A", "日期": "2026-01-01", "数量": "12.5",
            "邮箱": "a@b.com", "链接": "https://x.y", "标签": ["x", "y"], "开关": True,
        })
        rec = self.engine.get_record("测试表", rid)
        self.assertEqual(rec["fields"]["数量"], 12.5)
        self.assertTrue(rec["fields"]["开关"])
        self.assertEqual(rec["fields"]["标签"], ["x", "y"])

    def test_update_delete_find(self):
        rid = self.engine.add_record("测试表", {"名称": "原名称", "状态": "A"})
        self.engine.update_record("测试表", rid, {"状态": "B"})
        self.assertEqual(self.engine.get_record("测试表", rid)["fields"]["状态"], "B")
        self.assertEqual(len(self.engine.find_records("测试表", field="状态", equals="B")), 1)
        self.assertEqual(len(self.engine.find_records("测试表", keyword="原名")), 1)
        self.assertTrue(self.engine.delete_record("测试表", rid))
        self.assertFalse(self.engine.delete_record("测试表", rid))

    def test_standard_field_specs(self):
        """任务书规定的两张表字段映射完整性。"""
        keys = [f["key"] for f in DOMAIN_FIELDS]
        for k in ["域名", "注册商", "DNS托管", "到期日期", "剩余天数", "预警状态", "自动续费", "续费价格", "用途与备注", "最后巡检时间"]:
            self.assertIn(k, keys)
        vkeys = [f["key"] for f in VAULT_FIELDS]
        for k in ["平台/服务名称", "账号/用户名", "绑定邮箱", "分类标签", "登录地址", "2FA/验证方式", "加密凭证/密码提示", "安全状态", "最近修改时间", "备注"]:
            self.assertIn(k, vkeys)
        reg_opts = next(f["options"] for f in DOMAIN_FIELDS if f["key"] == "注册商")
        for opt in ["阿里云", "腾讯云", "Cloudflare", "Namecheap"]:
            self.assertIn(opt, reg_opts)
        status_opts = next(f["options"] for f in DOMAIN_FIELDS if f["key"] == "预警状态")
        self.assertEqual(status_opts, ["正常", "30天内临期", "7天内紧急", "已过期", "已续费待确认"])


class TestDomainGuard(unittest.TestCase):
    def setUp(self):
        self.w = FeishuWorld()
        self.today = date.today()

    def _add(self, domain, delta_days, registrar="阿里云", price=65):
        due = (self.today + timedelta(days=delta_days)).isoformat()
        return self.w.send("feishu-domain-guard",
                           f"录入域名 域名={domain} 注册商={registrar} 到期日期={due} 续费价格={price} 自动续费=开启 用途与备注=测试")

    def test_compute_status_boundaries(self):
        self.assertEqual(compute_status(-1), STATUS_EXPIRED)
        self.assertEqual(compute_status(0), STATUS_URGENT)
        self.assertEqual(compute_status(7), STATUS_URGENT)
        self.assertEqual(compute_status(8), STATUS_WARN)
        self.assertEqual(compute_status(30), STATUS_WARN)
        self.assertEqual(compute_status(31), STATUS_OK)
        self.assertEqual(compute_status(None), STATUS_OK)

    def test_add_and_auto_status(self):
        self._add("normal.com", 40)
        self._add("warn.com", 20)
        self._add("urgent.com", 5)
        self._add("expired.com", -3)
        rows = self.w.guard.bitable.list_records(DOMAIN_TABLE)
        by_domain = {r["fields"]["域名"]: r["fields"]["预警状态"] for r in rows}
        self.assertEqual(by_domain["normal.com"], STATUS_OK)
        self.assertEqual(by_domain["warn.com"], STATUS_WARN)
        self.assertEqual(by_domain["urgent.com"], STATUS_URGENT)
        self.assertEqual(by_domain["expired.com"], STATUS_EXPIRED)
        # 剩余天数与巡检时间已写入
        rec = next(r for r in rows if r["fields"]["域名"] == "warn.com")
        self.assertEqual(rec["fields"]["剩余天数"], 20)
        self.assertEqual(rec["fields"]["最后巡检时间"], self.today.isoformat())

    def test_renew_card_callback_flow(self):
        reply = self._add("renew.me", 3)
        card = reply[0].card
        self.assertIsNotNone(card)
        btn = card["elements"][-2]["actions"][0]  # action 元素
        self.assertEqual(btn["value"]["action"], "domain_mark_renewed")
        rid = btn["value"]["record_id"]

        # 模拟点击「标记已续费」卡片按钮
        outs = self.w.bus.card_callback("feishu-domain-guard", btn["value"])
        text = "\n".join(o.text for o in outs)
        self.assertIn("已标记续费", text)
        f = self.w.guard.bitable.get_record(DOMAIN_TABLE, rid)["fields"]
        self.assertEqual(f["预警状态"], STATUS_RENEWED)
        self.assertEqual(f["到期日期"], (self.today + timedelta(days=3 + 365)).isoformat())
        # 续费周期 12 个月：顺延后的剩余天数应明显大于 7
        self.assertGreater(f["剩余天数"], 300)

        # 已续费待确认状态在巡检中不被覆盖
        self.w.guard.inspect_all()
        f2 = self.w.guard.bitable.get_record(DOMAIN_TABLE, rid)["fields"]
        self.assertEqual(f2["预警状态"], STATUS_RENEWED)

        # 确认续费 -> 正常
        self.w.send("feishu-domain-guard", f"确认续费 {rid}")
        f3 = self.w.guard.bitable.get_record(DOMAIN_TABLE, rid)["fields"]
        self.assertEqual(f3["预警状态"], STATUS_OK)

    def test_inspect_push_cards(self):
        self._add("a.com", 2)
        self._add("b.com", 60)
        outs = self.w.bus.run_scheduled("feishu-domain-guard")
        texts = [o.text or "" for o in outs]
        cards = [o.card for o in outs if o.card]
        self.assertTrue(any("巡检完成" in t for t in texts))
        self.assertEqual(len(cards), 1)  # 只有临期的 a.com 推卡片
        self.assertIn("a.com", cards[0]["header"]["title"]["content"])

    def test_search_and_invalid_input(self):
        self._add("searchable.com", 100)
        out = self.w.send("feishu-domain-guard", "域名 searchable")[0].text
        self.assertIn("searchable.com", out)
        out2 = self.w.send("feishu-domain-guard", "录入域名 域名=bad.com 注册商=不存在注册商")[0].text
        self.assertIn("录入失败", out2)
        out3 = self.w.send("feishu-domain-guard", "录入域名 到期日期=2027-01-01")[0].text
        self.assertIn("录入失败", out3)  # 缺必填域名


class TestVaultSync(unittest.TestCase):
    def setUp(self):
        self.w = FeishuWorld()
        self.crypto = CryptoBox(MASTER_KEY)

    def _add(self, **kw):
        default = "平台=GitHub 账号=octocat_dev 邮箱=octo@example.com 分类=开发运维 地址=https://github.com/login 2FA=验证器App(TOTP) 密码=P@ssw0rd!23 备注=主开发号"
        arg = " ".join(f"{k}={v}" for k, v in kw.items()) or default
        return self.w.send("feishu-vault-sync", f"录入账号 {arg}")

    def test_add_encrypted_no_plaintext_leak(self):
        reply = self._add()
        text = reply[0].text + str(reply[0].card)
        self.assertIn("已录入", text)
        self.assertNotIn("P@ssw0rd!23", text)          # 回复不回显明文
        recs = self.w.vault.bitable.list_records(VAULT_TABLE)
        stored = recs[0]["fields"]["加密凭证/密码提示"]
        self.assertTrue(CryptoBox.is_encrypted(stored))  # 库中为密文
        self.assertEqual(self.crypto.decrypt(stored), "P@ssw0rd!23")
        # 审计日志不落明文
        audit_blob = json.dumps(self.w.db.list_audit(100), ensure_ascii=False)
        self.assertNotIn("P@ssw0rd!23", audit_blob)

    def test_auto_security_status_no_2fa(self):
        self._add()
        self._add(**{"平台": "OldForum", "账号": "legacy", "2FA": "未开启", "密码": "abc123"})
        rows = self.w.vault.bitable.list_records(VAULT_TABLE)
        statuses = {r["fields"]["平台/服务名称"]: r["fields"]["安全状态"] for r in rows}
        self.assertEqual(statuses["GitHub"], "正常")
        self.assertEqual(statuses["OldForum"], "待补全2FA")
        # 查询输出带 2FA 提示
        out = self.w.send("feishu-vault-sync", "查账号 OldForum")[0].text
        self.assertIn("待补全2FA", out)
        self.assertIn("⚠️", out)

    def test_query_masked(self):
        self._add()
        out = self.w.send("feishu-vault-sync", "查账号 octo")[0].text
        self.assertIn("GitHub", out)
        self.assertNotIn("octocat_dev", out)      # 账号脱敏
        self.assertNotIn("octo@example.com", out) # 邮箱脱敏
        self.assertIn("已加密", out)
        self.assertIn("*", out)

    def test_verify_credential_no_plaintext(self):
        self._add()
        ok = self.w.send("feishu-vault-sync", "凭证校验 1 P@ssw0rd!23")[0].text
        self.assertIn("校验通过", ok)
        bad = self.w.send("feishu-vault-sync", "凭证校验 1 wrong-pass")[0].text
        self.assertIn("校验失败", bad)
        audit_blob = json.dumps(self.w.db.list_audit(100), ensure_ascii=False)
        self.assertNotIn("P@ssw0rd!23", audit_blob)

    def test_update_reencrypt_and_status_marks(self):
        self._add()
        upd = self.w.send("feishu-vault-sync", "更新账号 1 密码=NewPass456! 账号=octo_v2")[0]
        blob = upd.text + str(upd.card)
        self.assertNotIn("NewPass456!", blob)
        stored = self.w.vault.bitable.get_record(VAULT_TABLE, 1)["fields"]["加密凭证/密码提示"]
        self.assertEqual(self.crypto.decrypt(stored), "NewPass456!")
        self.w.send("feishu-vault-sync", "标记改密 1")
        self.assertEqual(self.w.vault.bitable.get_record(VAULT_TABLE, 1)["fields"]["安全状态"], "建议改密")
        self.w.send("feishu-vault-sync", "标记停用 1")
        self.assertEqual(self.w.vault.bitable.get_record(VAULT_TABLE, 1)["fields"]["安全状态"], "已停用")

    def test_validation_and_list(self):
        out = self.w.send("feishu-vault-sync", "录入账号 平台=X 分类=不存在的分类")[0].text
        self.assertIn("录入失败", out)
        self._add()
        outs = self.w.send("feishu-vault-sync", "账号列表 开发运维")
        self.assertEqual(outs[0].kind, "card", "账号列表应返回卡片")
        blob = json.dumps(outs[0].card, ensure_ascii=False)
        self.assertIn("GitHub", blob)
        # 列表卡片应带列头与脱敏账号
        self.assertIn("平台", blob)
        self.assertIn("2FA", blob)


class TestBitableReporter(unittest.TestCase):
    def setUp(self):
        self.w = FeishuWorld()
        self.today = date.today()

    def _seed(self):
        def due(days):
            return (self.today + timedelta(days=days)).isoformat()
        g = self.w.guard.bitable
        g.add_record(DOMAIN_TABLE, {"域名": "exp.com", "注册商": "阿里云", "到期日期": due(-10), "续费价格": 100, "预警状态": STATUS_EXPIRED})
        g.add_record(DOMAIN_TABLE, {"域名": "urg.com", "注册商": "腾讯云", "到期日期": due(5), "续费价格": 50, "预警状态": STATUS_URGENT})
        g.add_record(DOMAIN_TABLE, {"域名": "warn.com", "注册商": "Cloudflare", "到期日期": due(25), "续费价格": 80, "预警状态": STATUS_WARN})
        g.add_record(DOMAIN_TABLE, {"域名": "ok.com", "注册商": "阿里云", "到期日期": due(200), "续费价格": 65, "预警状态": STATUS_OK})
        v = self.w.vault.bitable
        v.add_record(VAULT_TABLE, {"平台/服务名称": "GitHub", "分类标签": "开发运维", "2FA/验证方式": "验证器App(TOTP)", "安全状态": "正常"})
        v.add_record(VAULT_TABLE, {"平台/服务名称": "OldForum", "分类标签": "社交邮箱", "2FA/验证方式": "未开启", "安全状态": "待补全2FA"})
        v.add_record(VAULT_TABLE, {"平台/服务名称": "VPS", "分类标签": "云服务", "2FA/验证方式": "验证器App(TOTP)", "安全状态": "建议改密"})

    def test_report_stats(self):
        self._seed()
        s = self.w.reporter.collect_stats()
        d = s["domains"]
        self.assertEqual(d["total"], 4)
        self.assertEqual(d["status_count"]["已过期"], 1)
        self.assertEqual(d["status_count"]["7天内紧急"], 1)
        self.assertEqual(d["status_count"]["30天内临期"], 1)
        # 年度续费预估：exp(已过期,100) + urg(50) + warn(80) + ok(200天内,65) = 295
        self.assertEqual(d["annual_cost"], 295)
        self.assertEqual(d["registrar_count"]["阿里云"], 2)
        a = s["accounts"]
        self.assertEqual(a["total"], 3)
        self.assertEqual(a["sec_count"]["待补全2FA"], 1)
        self.assertEqual(a["sec_count"]["建议改密"], 1)
        self.assertEqual(len(a["no2fa"]), 1)
        self.assertIn("OldForum", a["no2fa"][0])

    def test_report_card_structure(self):
        self._seed()
        outs = self.w.bus.run_scheduled("feishu-bitable-reporter")
        card = outs[0].card
        self.assertEqual(card["schema"], "2.0")
        self.assertIn("巡检周报", card["header"]["title"]["content"])
        blob = json.dumps(card, ensure_ascii=False)
        self.assertIn("年度续费预估", blob)
        self.assertIn("未开启 2FA", blob)
        self.assertIn("295", blob)
        # 新结构：分栏指标 + markdown 表格 + 折叠明细
        tags = [e.get("tag") for e in card["elements"]]
        self.assertIn("column_set", tags)
        self.assertIn("collapsible_panel", tags)
        self.assertTrue(any("| 状态 | 数量 |" in (e.get("content") or "") for e in card["elements"]))
        # 卡片按钮可触发回调刷新
        actions = [e for e in card["elements"] if e.get("tag") == "action"]
        self.assertTrue(actions)
        outs2 = self.w.bus.card_callback("feishu-bitable-reporter", actions[0]["actions"][0]["value"])
        self.assertTrue(outs2[0].card)

    def test_text_summary(self):
        self._seed()
        out = self.w.send("feishu-bitable-reporter", "表格统计")[0].text
        self.assertIn("年度续费预估", out)


class TestCardBuilder(unittest.TestCase):
    def test_builder(self):
        cb = CardBuilder("标题", "red").kv_line("A", 1).markdown("正文").button("点我", {"action": "x"}).note("脚注")
        card = cb.build()
        self.assertEqual(card["header"]["template"], "red")
        self.assertEqual(len(card["elements"]), 4)  # 2 markdown + action + note
        self.assertEqual(card["elements"][-2]["actions"][0]["value"]["action"], "x")


if __name__ == "__main__":
    unittest.main()
