"""feishu-domain-guard：《域名资产表》管家 —— 字段映射、临期预警、续费卡片回调。

标准字段（单选 options 与规范见 DOMAIN_FIELDS）：
域名(text*) 注册商(select) DNS托管(select) 到期日期(date*) 剩余天数(number)
预警状态(select) 自动续费(select) 续费价格(number) 用途与备注(text) 最后巡检时间(date)

预警逻辑：按剩余天数阈值（默认 30/7/<0）自动流转预警状态并刷新最后巡检时间；
临期/紧急/已过期生成交互卡片，「标记已续费」回调顺延续期周期内的到期日期。
"""
from datetime import date, timedelta

from core.bus import BaseBot
from core.config import env_int
from core.utils import add_months, days_until, now_iso, truncate

from .bitable import BitableEngine, BitableError
from .cards import CardBuilder, header_template_for_status, toast

DOMAIN_TABLE = "域名资产表"

DOMAIN_FIELDS = [
    {"key": "域名", "type": "text", "required": True},
    {"key": "注册商", "type": "select", "options": ["阿里云", "腾讯云", "Cloudflare", "Namecheap", "GoDaddy", "其他"]},
    {"key": "DNS托管", "type": "select", "options": ["阿里云DNS", "腾讯云DNSPod", "Cloudflare DNS", "自建", "其他"]},
    {"key": "到期日期", "type": "date", "required": True},
    {"key": "剩余天数", "type": "number"},
    {"key": "预警状态", "type": "select", "options": ["正常", "30天内临期", "7天内紧急", "已过期", "已续费待确认"]},
    {"key": "自动续费", "type": "select", "options": ["开启", "关闭"]},
    {"key": "续费价格", "type": "number"},
    {"key": "用途与备注", "type": "text"},
    {"key": "最后巡检时间", "type": "date"},
]

STATUS_EXPIRED = "已过期"
STATUS_URGENT = "7天内紧急"
STATUS_WARN = "30天内临期"
STATUS_OK = "正常"
STATUS_RENEWED = "已续费待确认"


def compute_status(days: int | None, auto_renew_days: int = 0) -> str:
    """按剩余天数计算预警状态（days=None 表示未知）。"""
    if days is None:
        return STATUS_OK
    if days < 0:
        return STATUS_EXPIRED
    if days <= 7:
        return STATUS_URGENT
    if days <= 30:
        return STATUS_WARN
    return STATUS_OK


class FeishuDomainGuard(BaseBot):
    bot_id = "feishu-domain-guard"
    name = "域名资产表管家"
    platform = "feishu"
    description = "域名台账录入/巡检/临期预警卡片/续费回调"
    help_text = (
        "🛡️ 域名管家指令：\n"
        "· 录入域名 域名=example.com 注册商=阿里云 到期日期=2027-01-15 续费价格=65 自动续费=开启 用途与备注=官网\n"
        "· 巡检                立即巡检全部域名（重算剩余天数与预警状态）\n"
        "· 域名列表            全部域名台账\n"
        "· 域名 <关键词>       按域名/注册商/用途检索\n"
        "· 标记续费 <id>       标记已续费（预警状态→已续费待确认并顺延到期日期）\n"
        "· 确认续费 <id>       确认续费完成（→正常）"
    )

    def __init__(self, db, bus=None, cfg: dict | None = None, bitable=None):
        super().__init__(db, bus, cfg)
        # bitable 可注入：simulate 用本地引擎，openapi 用真实多维表格引擎。
        # 两者接口完全一致，机器人代码不感知差异。
        self.bitable = bitable if bitable is not None else BitableEngine(db)
        self.bitable.create_table(DOMAIN_TABLE, DOMAIN_FIELDS)
        self.warn_days = int(self.cfg.get("warn_days", env_int("FEISHU_DOMAIN_WARN_DAYS", 30)))
        self.urgent_days = int(self.cfg.get("urgent_days", env_int("FEISHU_DOMAIN_URGENT_DAYS", 7)))
        self.renew_months = int(self.cfg.get("renew_months", env_int("FEISHU_DOMAIN_RENEW_MONTHS", 12)))

    # ------------------------------------------------------------ 录入
    def _parse_kv_pairs(self, text: str) -> dict:
        """解析 域名=example.com 注册商=阿里云 ... 形式的参数（支持中文键）。"""
        import re

        pairs = {}
        for m in re.finditer(r"([^\s=]+)=([^\s]*)", text):
            pairs[m.group(1)] = m.group(2)
        return pairs

    def handle(self, msg):
        text = (msg.text or "").strip()
        low = text.lower()
        if low in ("/help", "帮助", "/start"):
            return [self.reply_text(self.help_text)]
        if text.startswith("录入域名") or text.startswith("添加域名"):
            return [self._cmd_add(text[4:].strip())]
        if text.startswith("巡检") or low.startswith("/inspect"):
            return [self._cmd_inspect_push()]
        if text.startswith("域名列表"):
            return [self.reply_card(self._list_card())]
        if text.startswith("域名 "):
            return [self.reply_text(self._cmd_search(text[3:].strip()))]
        if text.startswith("标记续费"):
            return self._mark_renewed_by_query(text[4:].strip())
        if text.startswith("确认续费"):
            return [self._confirm_renewed(text[4:].strip())]
        return [self.reply_text("未识别指令。\n" + self.help_text)]

    def _cmd_add(self, arg: str):
        pairs = self._parse_kv_pairs(arg)
        if not pairs:
            return self.reply_text("用法：录入域名 域名=example.com 注册商=阿里云 到期日期=2027-01-15 续费价格=65")
        try:
            rid = self.bitable.add_record(DOMAIN_TABLE, pairs)
        except BitableError as e:
            return self.reply_text(f"❌ 录入失败：{e}")
        # 录入即巡检该条，计算预警状态
        self._inspect_record(rid)
        rec = self.bitable.get_record(DOMAIN_TABLE, rid)
        return self.reply_card(self._record_card(rec, with_action=True), text=f"✅ 域名已录入 #{rid}")

    # ------------------------------------------------------------ 巡检
    def _inspect_record(self, record_id: int, today: date | None = None) -> dict:
        today = today or date.today()
        rec = self.bitable.get_record(DOMAIN_TABLE, record_id)
        if not rec:
            return {}
        f = rec["fields"]
        due = f.get("到期日期")
        days = days_until(due, today) if due else None
        status = compute_status(days)
        patch = {"剩余天数": days, "最后巡检时间": today.isoformat()}
        # 已续费待确认 状态保持，直到确认续费
        if f.get("预警状态") != STATUS_RENEWED:
            patch["预警状态"] = status
        self.bitable.update_record(DOMAIN_TABLE, record_id, patch)
        return {"id": record_id, "domain": f.get("域名"), "days": days, "status": patch.get("预警状态", f.get("预警状态"))}

    def inspect_all(self, today: date | None = None) -> list[dict]:
        today = today or date.today()
        results = []
        for rec in self.bitable.list_records(DOMAIN_TABLE):
            results.append(self._inspect_record(rec["id"], today))
        return [r for r in results if r]

    def _cmd_inspect_push(self):
        results = self.inspect_all()
        alerts = [r for r in results if r["status"] in (STATUS_WARN, STATUS_URGENT, STATUS_EXPIRED)]
        outs = [self.reply_text(f"🧭 巡检完成：{len(results)} 个域名，其中临期/异常 {len(alerts)} 个。")]
        for r in sorted(alerts, key=lambda x: (x["days"] is None, x["days"])):
            rec = self.bitable.get_record(DOMAIN_TABLE, r["id"])
            outs.append(self.reply_card(self._record_card(rec, with_action=True)))
        if not alerts:
            outs.append(self.reply_text("✅ 全部域名状态正常，无临期预警。"))
        return outs

    def scheduled(self, now=None) -> list:
        """每日定时巡检并推送预警卡片。"""
        return self._cmd_inspect_push()

    def scheduled_jobs(self) -> list[dict]:
        return [{"id": "domain_daily_inspect", "desc": "每日域名临期巡检并推送预警卡片"}]

    # ------------------------------------------------------------ 续费
    def _mark_renewed_by_query(self, query: str) -> list:
        rec = self._resolve(query)
        if not rec:
            return [self.reply_text(f"未找到域名记录：{query}")]
        return self._do_mark_renewed(rec["id"])

    def _do_mark_renewed(self, record_id: int, user_name: str = "用户") -> list:
        today = date.today()
        rec = self.bitable.get_record(DOMAIN_TABLE, record_id)
        if not rec:
            return [self.reply_text(f"记录不存在：#{record_id}")]
        old_due = rec["fields"].get("到期日期")
        try:
            new_due = add_months(date.fromisoformat(old_due), self.renew_months) if old_due else None
        except ValueError:
            new_due = None
        patch = {"预警状态": STATUS_RENEWED, "最后巡检时间": today.isoformat()}
        if new_due:
            patch["到期日期"] = new_due.isoformat()
            patch["剩余天数"] = days_until(new_due, today)
        self.bitable.update_record(DOMAIN_TABLE, record_id, patch)
        self.db.audit(user_name, self.bot_id, "domain_mark_renewed", f"#{record_id} {old_due}→{patch.get('到期日期')}")
        rec2 = self.bitable.get_record(DOMAIN_TABLE, record_id)
        card = self._record_card(rec2, with_action=False)
        msg = f"✅ 已标记续费：{rec2['fields']['域名']} 到期日期 {old_due} → {patch.get('到期日期', '-')}（+{self.renew_months} 个月），当前状态：已续费待确认"
        return [self.reply_card(card, text=msg), self.reply_text(toast("已标记续费并顺延到期日期", "success")["content"])]

    def _confirm_renewed(self, query: str):
        rec = self._resolve(query)
        if not rec:
            return self.reply_text(f"未找到域名记录：{query}")
        self.bitable.update_record(DOMAIN_TABLE, rec["id"], {"预警状态": STATUS_OK})
        return self.reply_text(f"✅ {rec['fields']['域名']} 续费确认完成，预警状态 → 正常")

    def _resolve(self, query: str) -> dict | None:
        if query.isdigit():
            rec = self.bitable.get_record(DOMAIN_TABLE, int(query))
            if rec:
                return rec
        rows = self.bitable.find_records(DOMAIN_TABLE, keyword=query)
        return rows[0] if rows else None

    # ------------------------------------------------------------ 查询
    def _cmd_search(self, kw: str) -> str:
        rows = self.bitable.find_records(DOMAIN_TABLE, keyword=kw)
        if not rows:
            return f"未找到与「{kw}」相关的域名。"
        lines = [f"🔍 检索到 {len(rows)} 条："]
        for r in rows:
            f = r["fields"]
            lines.append(
                f"  #{r['id']} {f.get('域名')} [{f.get('预警状态')}] 到期 {f.get('到期日期')}（{self._days_str(f.get('剩余天数'))}）注册商 {f.get('注册商', '-')}"
            )
        return "\n".join(lines)

    def _list_card(self) -> dict:
        rows = self.bitable.list_records(DOMAIN_TABLE)
        if not rows:
            cb = CardBuilder("🌐 域名资产台账", "grey")
            cb.markdown("还没有录入域名。")
            cb.markdown("用「录入域名 域名=example.com 注册商=阿里云 到期日期=2027-01-15」添加。")
            return cb.build()
        status_seq = {"已过期": 0, "7天内紧急": 1, "30天内临期": 2, "已续费待确认": 3, "正常": 4}
        rows.sort(key=lambda x: status_seq.get(x["fields"].get("预警状态"), 5))
        urgent = [r for r in rows if r["fields"].get("预警状态") in
                  (STATUS_EXPIRED, STATUS_URGENT, STATUS_WARN)]
        renewed = [r for r in rows if r["fields"].get("预警状态") == STATUS_RENEWED]
        expired = [r for r in rows if r["fields"].get("预警状态") == STATUS_EXPIRED]
        annual = sum(float(r["fields"].get("续费价格") or 0) for r in rows)
        tpl = "red" if expired else ("orange" if urgent else "green")

        cb = CardBuilder(f"🌐 域名资产台账 · {len(rows)} 个", tpl)
        cb.fields([
            ("到期需处理", f"**{len(urgent)}** 个"),
            ("年度续费", f"**¥{annual:,.0f}**"),
        ], columns=2)
        cb.divider()

        icon_of = {STATUS_EXPIRED: "🔴", STATUS_URGENT: "🔴", STATUS_WARN: "🟠",
                   STATUS_RENEWED: "🟡", STATUS_OK: "🟢"}
        show = rows[:12]
        cb.table(
            ["域名", "状态", "到期日", "剩余"],
            [[f"{icon_of.get(f.get('预警状态'), '·')} {f.get('域名', '-')}",
              f.get("预警状态", "-"),
              f.get("到期日期", "-"),
              self._days_short(f.get("剩余天数"))]
             for f in (r["fields"] for r in show)],
            aligns=["left", "left", "left", "right"],
        )
        if len(rows) > len(show):
            cb.markdown(f"*（表格仅列前 {len(show)} 个，共 {len(rows)} 个）*")

        if urgent:
            cb.collapsible(
                f"⚠️ 需要处理（{len(urgent)} 个）",
                [f"- {r['fields'].get('域名')} ｜ {r['fields'].get('预警状态')} ｜ "
                 f"{self._days_str(r['fields'].get('剩余天数'))}"
                 for r in urgent],
            )
        if renewed:
            cb.collapsible(
                f"🟡 已续费待确认（{len(renewed)} 个）",
                [f"- {r['fields'].get('域名')} → {r['fields'].get('到期日期')}" for r in renewed],
            )

        cb.button("🔍 立即巡检", {"action": "domain_inspect_all"}, "primary")
        cb.note("巡检会重算剩余天数与预警状态；临期域名会自动推送提醒卡片")
        return cb.build()

    # ------------------------------------------------------------ 卡片
    def _record_card(self, rec: dict, with_action: bool = True) -> dict:
        f = rec["fields"]
        status = f.get("预警状态", STATUS_OK)
        cb = CardBuilder(f"🌐 {f.get('域名')}", header_template_for_status(status))
        cb.fields([
            ("预警状态", f"**{status}**"),
            ("到期日期", f"{f.get('到期日期')}"),
            ("剩余天数", self._days_str(f.get("剩余天数"))),
            ("注册商", f.get("注册商", "-")),
            ("DNS 托管", f.get("DNS托管", "-")),
            ("自动续费", f.get("自动续费", "-")),
        ], columns=2)
        if f.get("续费价格") is not None:
            cb.kv_line("续费价格", f"¥{f.get('续费价格')}")
        if f.get("用途与备注"):
            cb.divider()
            cb.markdown(f"**备注**\n{truncate(str(f['用途与备注']), 50)}")
        if with_action:
            cb.button("✅ 标记已续费", {"action": "domain_mark_renewed", "record_id": rec["id"]}, "primary")
        cb.note(f"记录 #{rec['id']} ｜ 最后巡检 {f.get('最后巡检时间', '-')}")
        return cb.build()

    def _domain_card(self, record_id: int) -> dict:
        rec = self.bitable.get_record(DOMAIN_TABLE, record_id)
        return self._record_card(rec, with_action=True)

    @staticmethod
    def _days_str(days) -> str:
        if days is None:
            return "未知"
        days = int(round(float(days)))
        if days < 0:
            return f"已过期 {-days} 天"
        if days == 0:
            return "今天到期"
        return f"剩余 {days} 天"

    @staticmethod
    def _days_short(days) -> str:
        """表格里用的紧凑写法。"""
        if days is None:
            return "-"
        days = int(round(float(days)))
        if days < 0:
            return f"过期 {-days} 天"
        if days == 0:
            return "今天"
        return f"{days} 天"

    # ------------------------------------------------------------ 卡片回调
    def handle_callback(self, cb: dict, user_name: str = "用户") -> list:
        action = cb.get("action")
        if action == "domain_mark_renewed":
            rid = self.bitable.parse_id(cb.get("record_id"))
            if not rid:
                return [self.reply_text("回调缺少域名记录 ID")]
            outs = self._do_mark_renewed(rid, user_name)
            return outs
        if action == "domain_inspect_all":
            return self._cmd_inspect_push()
        return [self.reply_text(f"未知卡片动作：{action}")]
