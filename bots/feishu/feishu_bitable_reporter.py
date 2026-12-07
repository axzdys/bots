"""feishu-bitable-reporter：多维表格台账巡检与周报统计官。

扫描《域名资产表》与《账号资产表》：
- 临期/已过期域名数量、年度续费金额预估、注册商分布
- 账号分类分布、未开启 2FA / 建议改密账号数量
生成结构化汇总卡片推送。
"""
import json
from datetime import date, timedelta

from core.bus import BaseBot
from core.utils import days_until, fmt_money

from .bitable import BitableEngine
from .cards import CardBuilder
from .feishu_domain_guard import DOMAIN_TABLE, STATUS_EXPIRED, STATUS_URGENT, STATUS_WARN
from .feishu_vault_sync import VAULT_TABLE


class FeishuBitableReporter(BaseBot):
    bot_id = "feishu-bitable-reporter"
    name = "多维表格周报统计官"
    platform = "feishu"
    description = "域名+账号台账巡检汇总，结构化周报卡片"
    help_text = (
        "📊 周报统计官：\n"
        "· 巡检周报            生成台账汇总卡片\n"
        "· 表格统计            纯文本统计摘要\n"
        "（每日定时巡检由调度器触发：bitable_weekly_report）"
    )

    def __init__(self, db, bus=None, cfg: dict | None = None, bitable=None):
        super().__init__(db, bus, cfg)
        # bitable 可注入：simulate 用本地引擎，openapi 用真实多维表格引擎。
        # 两者接口完全一致，机器人代码不感知差异。
        self.bitable = bitable if bitable is not None else BitableEngine(db)

    def handle(self, msg):
        text = (msg.text or "").strip()
        low = text.lower()
        if low in ("/help", "帮助", "/start"):
            return [self.reply_text(self.help_text)]
        if text.startswith("巡检周报") or low.startswith("/report"):
            return [self.reply_card(self.build_report_card())]
        if text.startswith("表格统计") or low.startswith("/stats"):
            return [self.reply_text(self.build_text_summary())]
        return [self.reply_text("未识别指令。\n" + self.help_text)]

    # ------------------------------------------------------------ 统计
    def collect_stats(self, today: date | None = None) -> dict:
        today = today or date.today()
        horizon = today + timedelta(days=365)

        domains = self.bitable.list_records(DOMAIN_TABLE)
        status_count = {"正常": 0, "30天内临期": 0, "7天内紧急": 0, "已过期": 0, "已续费待确认": 0}
        registrar_count: dict = {}
        annual_cost = 0.0
        for r in domains:
            f = r["fields"]
            st = f.get("预警状态")
            if st in status_count:
                status_count[st] += 1
            reg = f.get("注册商") or "未知"
            registrar_count[reg] = registrar_count.get(reg, 0) + 1
            # 年度续费金额预估：未来 12 个月内到期域名的续费价格求和
            due = f.get("到期日期")
            price = f.get("续费价格") or 0
            if due:
                try:
                    d = date.fromisoformat(str(due)[:10])
                    if today <= d <= horizon:
                        annual_cost += float(price or 0)
                except ValueError:
                    pass
        # 不足 12 个月到期的按周期折算到一年（粗略预估口径）
        for r in domains:
            f = r["fields"]
            due, price = f.get("到期日期"), f.get("续费价格")
            if not due or not price:
                continue
            try:
                d = date.fromisoformat(str(due)[:10])
            except ValueError:
                continue
            if d < today:
                annual_cost += float(price)  # 已过期域名按立即续费计

        accounts = self.bitable.list_records(VAULT_TABLE)
        category_count: dict = {}
        sec_count = {"正常": 0, "建议改密": 0, "待补全2FA": 0, "已停用": 0}
        no2fa = []
        for r in accounts:
            f = r["fields"]
            cat = f.get("分类标签") or "其他"
            category_count[cat] = category_count.get(cat, 0) + 1
            st = f.get("安全状态")
            if st in sec_count:
                sec_count[st] += 1
            if f.get("2FA/验证方式") == "未开启":
                no2fa.append(f"{f.get('平台/服务名称')}(#{r['id']})")
        return {
            "today": today.isoformat(),
            "domains": {
                "total": len(domains),
                "status_count": status_count,
                "registrar_count": registrar_count,
                "annual_cost": round(annual_cost, 2),
                "attention": [
                    {"id": r["id"], "domain": r["fields"].get("域名"), "status": r["fields"].get("预警状态"),
                     # 用到期日实时计算，避免表里存的「剩余天数」是上次巡检时的旧快照
                     "days": (days_until(r["fields"]["到期日期"], today)
                              if r["fields"].get("到期日期") else None),
                     "due": r["fields"].get("到期日期")}
                    for r in domains if r["fields"].get("预警状态") in (STATUS_WARN, STATUS_URGENT, STATUS_EXPIRED)
                ],
            },
            "accounts": {
                "total": len(accounts),
                "category_count": category_count,
                "sec_count": sec_count,
                "no2fa": no2fa,
            },
        }

    # ------------------------------------------------------------ 输出
    def build_report_card(self) -> dict:
        s = self.collect_stats()
        d, a = s["domains"], s["accounts"]
        risk = d["status_count"]["已过期"] + d["status_count"]["7天内紧急"]
        account_risk = a["sec_count"]["建议改密"] + a["sec_count"]["待补全2FA"]
        tpl = "red" if risk else ("orange" if (d["status_count"]["30天内临期"] or account_risk) else "blue")

        cb = CardBuilder(f"📋 多维表格巡检周报 · {s['today']}", tpl)
        cb.fields([
            ("域名总数", f"**{d['total']}** 个"),
            ("其中高风险", f"**{risk}** 个"),
            ("账号总数", f"**{a['total']}** 个"),
            ("其中待处理", f"**{account_risk}** 个"),
        ], columns=2)
        cb.fields([
            ("年度续费预估", f"**¥{fmt_money(d['annual_cost'])}**"),
            ("未开启 2FA", f"**{len(a['no2fa'])}** 个"),
        ], columns=2)
        cb.divider()

        cb.markdown("**🌐 域名状态分布**")
        cb.table(
            ["状态", "数量"],
            [["🔴 已过期", d["status_count"]["已过期"]],
             ["🔴 7 天内紧急", d["status_count"]["7天内紧急"]],
             ["🟠 30 天内临期", d["status_count"]["30天内临期"]],
             ["🟡 已续费待确认", d["status_count"]["已续费待确认"]],
             ["🟢 正常", d["status_count"]["正常"]]],
            aligns=["left", "right"],
        )
        reg_str = "、".join(f"{k}×{v}" for k, v in sorted(d["registrar_count"].items(), key=lambda x: -x[1]))
        if reg_str:
            cb.kv_line("注册商分布", reg_str)

        cb.markdown("**🔐 账号安全分布**")
        cb.table(
            ["状态", "数量"],
            [["正常", a["sec_count"]["正常"]],
             ["建议改密", a["sec_count"]["建议改密"]],
             ["待补全 2FA", a["sec_count"]["待补全2FA"]],
             ["已停用", a["sec_count"]["已停用"]]],
            aligns=["left", "right"],
        )
        cat_str = "、".join(f"{k}×{v}" for k, v in sorted(a["category_count"].items(), key=lambda x: -x[1]))
        if cat_str:
            cb.kv_line("分类分布", cat_str)

        if d["attention"]:
            cb.collapsible(
                f"⚠️ 临期/过期域名（{len(d['attention'])}）",
                [f"- {it['domain']}：{it['status']}，到期 {it['due']}，{self._days_text(it['days'])}"
                 for it in d["attention"]],
            )
        if a["no2fa"]:
            cb.collapsible(
                f"⚠️ 未开启 2FA 的账号（{len(a['no2fa'])}）",
                [f"- {x}" for x in a["no2fa"]],
            )

        cb.button("🔄 重新巡检生成", {"action": "report_refresh"}, "primary")
        cb.note("统计口径：年度续费预估 = 未来 12 个月内到期域名的续费价格之和（已过期按立即续费计）")
        return cb.build()

    @staticmethod
    def _days_text(days) -> str:
        if days is None:
            return "剩余天数未知"
        days = int(days)
        if days < 0:
            return f"已过期 {-days} 天"
        return "今天到期" if days == 0 else f"剩余 {days} 天"

    def build_text_summary(self) -> str:
        s = self.collect_stats()
        d, a = s["domains"], s["accounts"]
        lines = [
            f"📊 台账统计（{s['today']}）",
            f"域名：共 {d['total']}｜已过期 {d['status_count']['已过期']}｜紧急 {d['status_count']['7天内紧急']}｜临期 {d['status_count']['30天内临期']}｜正常 {d['status_count']['正常']}",
            f"年度续费预估：¥{fmt_money(d['annual_cost'])}",
            f"账号：共 {a['total']}｜建议改密 {a['sec_count']['建议改密']}｜待补全2FA {a['sec_count']['待补全2FA']}",
        ]
        return "\n".join(lines)

    # ------------------------------------------------------------ 定时任务 / 回调
    def scheduled_jobs(self) -> list[dict]:
        return [{"id": "bitable_weekly_report", "desc": "每周一台账巡检周报卡片推送"}]

    def scheduled(self, now=None) -> list:
        return [self.reply_card(self.build_report_card())]

    def handle_callback(self, cb: dict, user_name: str = "用户") -> list:
        if cb.get("action") == "report_refresh":
            return [self.reply_card(self.build_report_card())]
        return [self.reply_text(f"未知卡片动作：{cb.get('action')}")]

    # 控制台序列化辅助
    def stats_json(self) -> str:
        return json.dumps(self.collect_stats(), ensure_ascii=False)
