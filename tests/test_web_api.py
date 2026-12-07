"""Web 控制台 API 集成测试：真实 HTTP 服务 + urllib 访问。

覆盖：静态页 / 机器人仿真收发 / 导出包预览 / 队列全流程（入队-处理-暂停-
重试-断点恢复）/ 多维表格 CRUD 与脱敏 / 巡检卡片回调 / 调度器触发。
"""
import json
import os
import threading
import unittest
import urllib.request
from datetime import date, timedelta
from urllib.error import HTTPError

import bootstrap  # noqa: F401
from console_loader import load_console_server_module
from core.utils import add_months

_console = load_console_server_module()
create_server = _console.create_server


class APIClient:
    def __init__(self, base):
        self.base = base

    def req(self, method, path, body=None):
        from urllib.parse import quote

        safe = "/?&=%"
        quoted = quote(path, safe=safe)
        data = json.dumps(body).encode("utf-8") if body is not None else None
        r = urllib.request.Request(self.base + quoted, data=data, method=method,
                                   headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(r, timeout=10) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def get(self, path):
        return self.req("GET", path)

    def post(self, path, body=None):
        return self.req("POST", path, body or {})

    def put(self, path, body=None):
        return self.req("PUT", path, body or {})

    def delete(self, path, body=None):
        return self.req("DELETE", path, body or {})


class TestWebAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import os
        import tempfile

        cls._tmp = tempfile.TemporaryDirectory()
        db_path = os.path.join(cls._tmp.name, "console.db")
        cls.app, cls.server = create_server(
            db_path=db_path, fresh=True, port=0,
            # 配置写入临时 .env：跑测试绝不能改到用户真实配置
            env_file=os.path.join(cls._tmp.name, ".env"),
        )
        cls.port = cls.app.port
        cls.client = APIClient(f"http://127.0.0.1:{cls.port}")
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.app.rt.db.close()
        cls._tmp.cleanup()

    # ------------------------------------------------ 基础
    def test_static_index(self):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/", timeout=5) as resp:
            body = resp.read().decode("utf-8")
            self.assertIn("统一机器人套件", body)
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/app.js", timeout=5) as resp:
            self.assertIn("appendReplies", resp.read().decode("utf-8"))

    def test_bots_list_all_registered(self):
        data = self.client.get("/api/bots")
        ids = {b["bot_id"] for b in data["bots"]}
        # 不写死总数：扩容时保持通过，但必须无重复、且核心机器人都在
        self.assertGreaterEqual(len(data["bots"]), 30)
        self.assertEqual(len(ids), len(data["bots"]))
        for expected in ["wx-work-copilot", "wx-social-crm", "wx-group-radar", "wx-quick-ledger",
                         "wx-file-secretary", "wx-life-cron",
                         "tg-restricted-relay", "tg-omni-collector", "tg-deep-search",
                         "tg-rss-monitor", "tg-infra-watch",
                         "feishu-domain-guard", "feishu-vault-sync", "feishu-bitable-reporter"]:
            self.assertIn(expected, ids)

    def test_message_send_and_reply(self):
        res = self.client.post("/api/message", {"bot_id": "wx-work-copilot", "text": "待办列表"})
        self.assertTrue(res["replies"])
        res2 = self.client.post("/api/message", {"bot_id": "feishu-domain-guard", "text": "域名列表"})
        self.assertTrue(res2["replies"])
        with self.assertRaises(HTTPError) as ctx:
            self.client.post("/api/message", {"bot_id": "no-such-bot", "text": "hi"})
        self.assertEqual(ctx.exception.code, 400)

    # ------------------------------------------------ 导出包 + 队列全链路
    def test_export_preview(self):
        stats = self.client.get("/api/export/preview")
        self.assertEqual(stats["parsed"], 13)
        self.assertEqual(stats["missing_count"], 3)
        self.assertTrue(stats["messages"])
        stats2 = self.client.get("/api/export/preview?expr=" + "type=photo")
        self.assertEqual(stats2["selected"], 3)

    def test_relay_full_flow(self):
        """入队 -> 处理（模拟失败+限流）-> 重试 -> 断点恢复 -> 暂停恢复 全链路。"""
        self.client.post("/api/queue/clear", {})
        enq = self.client.post("/api/queue/enqueue", {"expr": ""})
        self.assertEqual(enq["enqueued"], 13)

        q = self.client.get("/api/queue")
        self.assertEqual(q["stats"]["pending"], 13)

        # 注入 100% 失败 + max_retries=1 跑 5 条：4 条失败 + 1 条缺失媒体跳过
        self.client.post("/api/queue/set_sim", {"relay_sim_fail_rate": 100})
        self.client.post("/api/queue/set_interval", {"interval": 0})
        self.app.rt.relay_queue.max_retries = 1
        run1 = self.client.post("/api/queue/run", {"n": 5})
        self.assertEqual(run1["summary"]["processed"], 5)
        q2 = self.client.get("/api/queue")
        self.assertEqual(q2["stats"]["failed"], 4)
        self.assertEqual(q2["stats"]["skipped"], 1)
        self.assertEqual(q2["stats"]["pending"], 8)

        # 手动重试失败任务（恢复发送能力后应全部成功）
        retry = self.client.post("/api/queue/retry_failed", {})
        self.assertEqual(retry["recovered"], 4)
        self.client.post("/api/queue/set_sim", {"relay_sim_fail_rate": 0, "relay_sim_flood_rate": 0})
        run2 = self.client.post("/api/queue/run", {"n": 20})
        self.assertEqual(run2["summary"]["sent"], 10)
        self.assertEqual(run2["summary"]["skipped"], 2)
        qf = self.client.get("/api/queue")
        self.assertEqual(qf["stats"]["done"], 10)
        self.assertEqual(qf["stats"]["skipped"], 3)

        # 断点续传：新入队 3 条，claim 一条制造中断，recover 后继续发完
        self.client.post("/api/queue/clear", {})
        self.client.post("/api/queue/enqueue", {"expr": "type=photo"})
        self.app.rt.relay_queue.claim()
        qm = self.client.get("/api/queue")
        self.assertEqual(qm["stats"]["processing"], 1)
        rec = self.client.post("/api/queue/recover", {})
        self.assertEqual(rec["recovered"], 1)
        run3 = self.client.post("/api/queue/run", {"n": 10})
        self.assertEqual(run3["summary"]["sent"], 3)

        # 暂停恢复
        self.client.post("/api/queue/clear", {})
        self.client.post("/api/queue/enqueue", {"expr": "type=video"})
        self.client.post("/api/queue/pause", {})
        rp = self.client.post("/api/queue/run", {"n": 10})
        self.assertTrue(rp["summary"]["paused"])
        self.client.post("/api/queue/resume", {})
        rr = self.client.post("/api/queue/run", {"n": 10})
        self.assertEqual(rr["summary"]["sent"], 1)
        self.assertEqual(rr["summary"]["skipped"], 1)  # video_2 缺失
        self.app.rt.relay_queue.max_retries = 3  # 还原

    # ------------------------------------------------ 多维表格
    def test_domain_table_crud_and_inspect(self):
        rows = self.client.get("/api/table/%s/records" % "域名资产表")
        self.assertGreaterEqual(rows["count"], 4)  # 演示数据
        fields = {f["key"] for f in rows["fields"]}
        self.assertIn("预警状态", fields)
        statuses = {r["fields"]["域名"]: r["fields"]["预警状态"] for r in rows["records"]}
        self.assertIn("已过期", statuses.values())
        self.assertIn("7天内紧急", statuses.values())
        self.assertIn("30天内临期", statuses.values())
        self.assertIn("正常", statuses.values())

        # 新增（触发自动巡检）；用相对日期，避免测试随时间腐蚀
        due_soon = (date.today() + timedelta(days=20)).isoformat()
        add = self.client.post("/api/table/%s" % "域名资产表", {"fields": {
            "域名": "api-test.com", "注册商": "阿里云", "到期日期": due_soon, "续费价格": 60}})
        self.assertTrue(add["ok"])
        rows2 = self.client.get("/api/table/%s/records" % "域名资产表")
        rec = next(r for r in rows2["records"] if r["fields"]["域名"] == "api-test.com")
        self.assertEqual(rec["fields"]["预警状态"], "30天内临期")  # 20 天后到期
        self.assertIsNotNone(rec["fields"]["剩余天数"])

        # 更新到期日期 -> 重新巡检
        due_far = (date.today() + timedelta(days=180)).isoformat()
        self.client.put("/api/table/%s/records/%d" % ("域名资产表", rec["id"]), {"fields": {"到期日期": due_far}})
        rows3 = self.client.get("/api/table/%s/records" % "域名资产表")
        rec3 = next(r for r in rows3["records"] if r["fields"]["域名"] == "api-test.com")
        self.assertEqual(rec3["fields"]["预警状态"], "正常")

        # 巡检卡片
        insp = self.client.post("/api/domain/inspect", {})
        self.assertTrue(insp["replies"])

        # 卡片回调：标记已续费（到期日期顺延 12 个月）
        cb = self.client.post("/api/card/callback", {
            "bot_id": "feishu-domain-guard",
            "value": {"action": "domain_mark_renewed", "record_id": rec3["id"]}})
        self.assertTrue(cb["replies"])
        rows4 = self.client.get("/api/table/%s/records" % "域名资产表")
        rec4 = next(r for r in rows4["records"] if r["fields"]["域名"] == "api-test.com")
        self.assertEqual(rec4["fields"]["预警状态"], "已续费待确认")
        self.assertEqual(rec4["fields"]["到期日期"], add_months(date.fromisoformat(due_far), 12).isoformat())
        self.assertGreater(rec4["fields"]["剩余天数"], 300)

        # 删除
        dele = self.client.delete("/api/table/%s/records/%d" % ("域名资产表", rec4["id"]))
        self.assertTrue(dele["ok"])

    def test_vault_table_masked_and_encrypted(self):
        rows = self.client.get("/api/table/%s/records" % "账号资产表")
        self.assertGreaterEqual(rows["count"], 4)
        blob = json.dumps(rows, ensure_ascii=False)
        # API 输出绝不含明文密码
        self.assertNotIn("Gh#2026!secure", blob)
        self.assertNotIn("legacy-pass-001", blob)
        rec = next(r for r in rows["records"] if r["fields"]["平台/服务名称"] == "GitHub")
        self.assertEqual(rec["fields"]["加密凭证/密码提示"], "******")
        self.assertNotEqual(rec["fields"]["账号/用户名"], "octocat_dev")  # 账号已脱敏
        old = next(r for r in rows["records"] if r["fields"]["平台/服务名称"] == "老论坛账号")
        self.assertEqual(old["fields"]["安全状态"], "待补全2FA")

        # 控制台新增账号：密码应被加密且不出现在任何回复里
        add = self.client.post("/api/table/%s" % "账号资产表", {"fields": {
            "平台/服务名称": "TestBank", "账号/用户名": "tester01", "分类标签": "购物/生活",
            "2FA/验证方式": "未开启", "加密凭证/密码提示": "BankPass!999", "备注": "测试录入"}})
        self.assertTrue(add["ok"])
        reply_blob = json.dumps(add, ensure_ascii=False)
        self.assertNotIn("BankPass!999", reply_blob)
        rows2 = self.client.get("/api/table/%s/records?q=TestBank" % "账号资产表")
        rec2 = next(r for r in rows2["records"] if r["fields"]["平台/服务名称"] == "TestBank")
        self.assertEqual(rec2["fields"]["安全状态"], "待补全2FA")
        self.assertEqual(rec2["fields"]["加密凭证/密码提示"], "******")

        # 更新密码：加密落库
        self.client.put("/api/table/%s/records/%d" % ("账号资产表", rec2["id"]),
                        {"fields": {"加密凭证/密码提示": "NewBank#77"}})
        raw = self.app.rt.bitable.get_record("账号资产表", rec2["id"])
        self.assertTrue(raw["fields"]["加密凭证/密码提示"].startswith("ENC:v1:"))
        audit_blob = json.dumps(self.client.get("/api/audit"), ensure_ascii=False)
        self.assertNotIn("NewBank#77", audit_blob)
        self.assertNotIn("BankPass!999", audit_blob)

        # 清理
        self.client.delete("/api/table/%s/records/%d" % ("账号资产表", rec2["id"]))

    def test_vault_select_validation_error(self):
        with self.assertRaises(HTTPError) as ctx:
            self.client.post("/api/table/%s" % "域名资产表", {"fields": {"域名": "x.com", "注册商": "不存在的注册商", "到期日期": "2027-01-01"}})
        self.assertEqual(ctx.exception.code, 400)

    # ------------------------------------------------ 调度器 / 审计 / 记录
    def test_scheduler_run(self):
        jobs = self.client.get("/api/scheduler")
        ids = {j["id"] for j in jobs["jobs"]}
        self.assertIn("rss_fetch", ids)
        self.assertIn("bitable_weekly_report", ids)
        res = self.client.post("/api/scheduler/run", {"job_id": "bitable_weekly_report"})
        self.assertTrue(res["replies"])
        self.assertTrue(res["replies"][0]["card"])

    def test_audit_and_records(self):
        audit = self.client.get("/api/audit")
        self.assertTrue(audit["audit"])
        blob = json.dumps(audit, ensure_ascii=False)
        self.assertNotIn("Gh#2026!secure", blob)
        recs = self.client.get("/api/records?bot=tg-omni-collector")
        self.assertTrue(recs["records"])
        # FTS 检索「域名」（收集器资源里含该关键词）
        recs2 = self.client.get("/api/records?bot=tg-omni-collector&q=%E5%9F%9F%E5%90%8D")
        self.assertTrue(recs2["records"])
        self.assertTrue(any("域名" in json.dumps(r["data"], ensure_ascii=False) for r in recs2["records"]))

    def test_rss_fetch_via_bot_message(self):
        res = self.client.post("/api/message", {"bot_id": "tg-rss-monitor", "text": "抓取"})
        text = res["replies"][0]["text"]
        self.assertTrue("新增" in text or "无新条目" in text)

    # ------------------------------------------------ 配置模板
    def test_config_form_and_save(self):
        """可视化配置中心：表单读取、大白话校验、保存写入 .env、即时生效。"""
        import os as _os

        form = self.client.get("/api/config/form")
        self.assertTrue(form["groups"])
        # 每个字段都有中文名 + 大白话说明 + 示例
        all_fields = [f for g in form["groups"] for f in g["fields"]]
        self.assertGreaterEqual(len(all_fields), 25)
        for f in all_fields:
            self.assertTrue(f["label"], f["key"])
            self.assertTrue(f["desc"], f["key"])
            self.assertTrue(f.get("example"), f["key"])
        keys = {f["key"] for f in all_fields}
        self.assertIn("ENCRYPTION_MASTER_KEY", keys)
        self.assertIn("TG_FORWARD_INTERVAL_SEC", keys)
        # 模式横幅：默认全 simulate → ok
        self.assertEqual(form["mode"]["level"], "ok")
        self.assertIn("本地模拟", form["mode"]["text"])
        # 密码型字段不回传明文
        master = next(f for f in all_fields if f["key"] == "ENCRYPTION_MASTER_KEY")
        self.assertEqual(master["current"], "")

        # 校验失败：数字字段填非数字
        res = self.client.post("/api/config/save", {"values": {"TG_FORWARD_INTERVAL_SEC": "很快"}})
        self.assertFalse(res["ok"])
        self.assertTrue(res["errors"])
        self.assertIn("需要填写数字", res["errors"][0])
        # 越界校验
        res2 = self.client.post("/api/config/save", {"values": {"TG_FORWARD_INTERVAL_SEC": "500"}})
        self.assertFalse(res2["ok"])

        # 正常保存：写 .env + 即时生效
        env_path = self.app.ENV_FILE
        existed_before = env_path.exists()
        res3 = self.client.post("/api/config/save", {"values": {
            "TG_FORWARD_INTERVAL_SEC": "2.5",
            "FEISHU_DOMAIN_WARN_DAYS": "45",
            "TELEGRAM_MODE": "botapi",       # restart 键
        }})
        self.assertTrue(res3["ok"])
        self.assertTrue(env_path.exists())
        env_text = env_path.read_text(encoding="utf-8")
        self.assertIn("TG_FORWARD_INTERVAL_SEC=2.5", env_text)
        self.assertIn("FEISHU_DOMAIN_WARN_DAYS=45", env_text)
        self.assertIn("TELEGRAM_MODE=botapi", env_text)
        # 即时生效：队列间隔与阈值
        self.assertEqual(self.app.rt.relay_queue.interval_sec, 2.5)
        self.assertEqual(self.app.rt.bots["feishu-domain-guard"].warn_days, 45)
        # restart 键被识别
        self.assertIn("TELEGRAM_MODE", res3["need_restart"])
        # 非重启键即时生效
        self.assertIn("TG_FORWARD_INTERVAL_SEC", res3["applied_live"])
        # 保存后模式横幅变警告（选了 botapi 但没有 Token）
        self.assertEqual(res3["mode"]["level"], "warn")
        self.assertIn("Token", res3["mode"]["text"])

        if not existed_before:
            env_path.unlink()  # 测试环境清理
        # 还原运行时与环境变量（测试服务用临时 .env，这里清掉进程内残留）
        self.app.rt.relay_queue.interval_sec = 0
        self.app.rt.bots["feishu-domain-guard"].warn_days = 30
        for k in ("TELEGRAM_MODE", "TG_FORWARD_INTERVAL_SEC", "FEISHU_DOMAIN_WARN_DAYS"):
            os.environ.pop(k, None)

    def test_config_reveal_only_sensitive(self):
        """密钥回显：只在用户点「显示」时按需返回明文，且非密钥类一律拒绝。"""
        token = "123456789:AAF-test-token-value"
        res = self.client.post("/api/config/save", {"values": {"TELEGRAM_BOT_TOKEN": token}})
        self.assertTrue(res["ok"])

        got = self.client.get("/api/config/reveal?key=TELEGRAM_BOT_TOKEN")
        self.assertTrue(got["ok"])
        self.assertEqual(got["value"], token)
        self.assertTrue(got["is_set"])

        # 普通字段不需要也不允许走这里
        with self.assertRaises(HTTPError) as ctx:
            self.client.get("/api/config/reveal?key=DB_PATH")
        self.assertEqual(ctx.exception.code, 400)
        # 未知键
        with self.assertRaises(HTTPError) as ctx2:
            self.client.get("/api/config/reveal?key=NO_SUCH_KEY")
        self.assertEqual(ctx2.exception.code, 400)

        # 审计留痕，但绝不记录明文
        audit = self.client.get("/api/audit?limit=30")
        reveals = [a for a in audit["audit"] if a["action"] == "config_reveal"]
        self.assertTrue(reveals)
        self.assertNotIn(token, json.dumps(reveals, ensure_ascii=False))
        os.environ.pop("TELEGRAM_BOT_TOKEN", None)

    def test_ping_boot_id(self):
        """重启判定依赖 generation（进程内重建）/ boot_id（换进程）的变化。"""
        p = self.client.get("/api/ping")
        self.assertTrue(p["ok"])
        self.assertTrue(p["boot_id"])
        self.assertIn("generation", p)
        self.assertEqual(p["boot_id"], self.client.get("/api/ping")["boot_id"])

    def test_every_bot_has_actions(self):
        """每个机器人都要有按钮化动作，否则对话页的操作面板是空的。"""
        bots = self.client.get("/api/bots")["bots"]
        missing = [b["bot_id"] for b in bots if not b.get("actions")]
        self.assertEqual(missing, [], "缺少操作面板定义")

    def test_action_templates_match_fields(self):
        """动作模板里的 {占位符} 必须与 fields 一一对应，否则拼出来的指令会残缺。"""
        import re

        bots = self.client.get("/api/bots")["bots"]
        problems = []
        for b in bots:
            for a in b.get("actions") or []:
                keys = {f["key"] for f in a.get("fields") or []}
                holders = set(re.findall(r"\{(\w+)\}", a.get("template", "")))
                if holders != keys:
                    problems.append(f"{b['bot_id']}/{a['label']}: 模板{holders} 字段{keys}")
                if not a.get("label") or not a.get("template"):
                    problems.append(f"{b['bot_id']}: 动作缺少 label/template")
        self.assertEqual(problems, [])

    def test_config_save_invalid_select(self):
        res = self.client.post("/api/config/save", {"values": {"FEISHU_MODE": "不存在的模式"}})
        self.assertFalse(res["ok"])
        self.assertIn("只能选择", res["errors"][0])

    def test_overview_stats(self):
        s = self.client.get("/api/overview/stats")
        self.assertGreaterEqual(len(s["bots"]), 30)
        self.assertIn("queue", s)
        self.assertIn("域名资产表", s["tables"])
        self.assertGreater(s["tables"]["域名资产表"], 0)
        self.assertGreater(s["audit_total"], 0)
        self.assertIn("mode", s)
        self.assertTrue(s["mode"]["text"])

    def test_config_template_and_effective(self):
        tpl = self.client.get("/api/config/template")
        self.assertTrue(tpl["sections"])
        self.assertTrue(tpl["raw"].startswith("#"))
        keys = [it["key"] for sec in tpl["sections"] for it in sec["items"]]
        for expected in ["ENCRYPTION_MASTER_KEY", "TG_FORWARD_INTERVAL_SEC",
                         "FEISHU_DOMAIN_RENEW_MONTHS", "WEB_CONSOLE_PORT"]:
            self.assertIn(expected, keys)
        # 分区标题解析
        titles = {sec["title"] for sec in tpl["sections"]}
        self.assertIn("核心安全", titles)
        self.assertIn("飞书接入", titles)
        # 每个条目带注释说明
        master = next(it for sec in tpl["sections"] for it in sec["items"] if it["key"] == "ENCRYPTION_MASTER_KEY")
        self.assertIn("主密钥", master["desc"])

        eff = self.client.get("/api/config/effective")
        eff_map = {it["key"]: it for it in eff["items"]}
        self.assertFalse(eff_map["TELEGRAM_BOT_TOKEN"]["set"])
        self.assertIsNone(eff_map["TELEGRAM_BOT_TOKEN"]["effective"])

        # 敏感键遮蔽：进程内设置环境变量后应显示掩码
        old = os.environ.get("TELEGRAM_BOT_TOKEN")
        os.environ["TELEGRAM_BOT_TOKEN"] = "123456:ABC-secret-token"
        try:
            eff2 = self.client.get("/api/config/effective")
            it = next(x for x in eff2["items"] if x["key"] == "TELEGRAM_BOT_TOKEN")
            self.assertTrue(it["set"])
            self.assertEqual(it["effective"], "123****")
            self.assertNotIn("ABC-secret", it["effective"])
        finally:
            if old is None:
                os.environ.pop("TELEGRAM_BOT_TOKEN", None)
            else:
                os.environ["TELEGRAM_BOT_TOKEN"] = old


if __name__ == "__main__":
    unittest.main()
