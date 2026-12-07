"""feishu-contract-guard：《合同台账》管家。

标准字段（见 CONTRACT_FIELDS）：
合同名称(text*) 对方单位(text) 合同类型(select) 金额(number) 到期日期(date*)
剩余天数(number) 状态(select) 负责人(text) 备注(text) 最后巡检时间(date)

预警逻辑与《域名资产表》一致：<0 已过期、≤7 紧急、≤30 临期、否则正常。
「续签」按默认周期（12 个月）顺延到期日并把状态置为「已续签待确认」。
"""
import re
from datetime import date

from core.bus import BaseBot
from core.utils import add_months, days_until, fmt_money, now_iso, truncate

from .bitable import BitableEngine, BitableError
from .cards import CardBuilder, header_template_for_status

CONTRACT_TABLE = "合同台账"

CONTRACT_FIELDS = [
    {"key": "合同名称", "type": "text", "required": True},
    {"key": "对方单位", "type": "text"},
    {"key": "合同类型", "type": "select", "options": ["服务", "采购", "租赁", "劳务", "框架", "其他"]},
    {"key": "金额", "type": "number"},
    {"key": "到期日期", "type": "date", "required": True},
    {"key": "剩余天数", "type": "number"},
    {"key": "状态", "type": "select", "options": ["正常", "30天内到期", "7天内紧急", "已过期", "已续签待确认"]},
    {"key": "负责人", "type": "text"},
    {"key": "备注", "type": "text"},
    {"key": "最后巡检时间", "type": "date"},
]

STATUS_EXPIRED = "已过期"
STATUS_URGENT = "7天内紧急"
STATUS_WARN = "30天内到期"
STATUS_OK = "正常"
STATUS_RENEWED = "已续签待确认"


def compute_status(days: int | None) -> str:
    if days is None:
        return STATUS_OK
    if days < 0:
        return STATUS_EXPIRED
    if days <= 7:
        return STATUS_URGENT
    if days <= 30:
        return STATUS_WARN
    return STATUS_OK


def parse_pairs(arg: str) -> dict:
    """解析 `名称=X 对方=Y` 形式的键值对。

    值可以包含空格（一直取到下一个 `key=` 之前），也支持用双引号包裹。
    """
    out = {}
    for m in re.finditer(r'(\w+)=("([^"]*)"|.+?)(?=\s+\w+=|$)', arg):
        key = m.group(1)
        val = (m.group(3) if m.group(3) is not None else m.group(2)).strip()
        out[key] = val
    if "名称" not in out and "合同名称" not in out:
        first = arg.split()[0] if arg.split() else ""
        if first and "=" not in first:
            out["名称"] = first
    return out


class FeishuContractGuard(BaseBot):
    bot_id = "feishu-contract-guard"
    name = "合同到期管家"
    platform = "feishu"
    description = "合同台账录入、到期巡检、续签登记与临期预警"
    help_text = (
        "📑 合同到期管家：\n"
        "· 录入合同 名称=年度运维服务 对方=XX科技 类型=服务 金额=60000 到期=2027-03-31 负责人=张三\n"
        "· 合同列表                     全部合同与状态\n"
        "· 合同巡检                     重新计算剩余天数与状态\n"
        "· 合同 <关键词>                按名称/对方/负责人搜索\n"
        "· 续签 <id> [月数]             顺延到期日（默认 12 个月）"
    )

    def __init__(self, db, bus=None, cfg: dict | None = None, bitable=None):
        super().__init__(db, bus, cfg)
        # bitable 可注入：simulate 用本地引擎，openapi 用真实多维表格引擎。
        # 两者接口完全一致，机器人代码不感知差异。
        self.bitable = bitable if bitable is not None else BitableEngine(db)
        self.bitable.create_table(CONTRACT_TABLE, CONTRACT_FIELDS)

    def handle(self, msg):
        text = (msg.text or "").strip()
        low = text.lower()
        if low in ("/help", "帮助", "/start"):
            return [self.reply_text(self.help_text)]
        if text.startswith("合同列表") or low in ("/contracts",):
            return [self.reply_card(self._list_card(), text="合同台账")]
        if text.startswith("合同巡检") or low in ("/contracts/check",):
            return [self.reply_text(self._inspect_all())]
        if text.startswith("录入合同"):
            return [self._add(text[4:].strip())]
        if text.startswith("续签"):
            return [self._renew(text[2:].strip())]
        if text.startswith("合同 "):
            return [self.reply_text(self._search(text[3:].strip()))]
        return [self.reply_text("未识别指令。\n" + self.help_text)]

    # ------------------------------------------------------------ 录入
    def _add(self, arg: str):
        pairs = parse_pairs(arg)
        name = pairs.pop("名称", None) or pairs.pop("合同名称", None)
        if not name:
            return self.reply_text("用法：录入合同 名称=年度运维服务 到期=2027-03-31")
        due = pairs.pop("到期", None) or pairs.pop("到期日期", None)
        if not due:
            return self.reply_text("缺少到期日期：录入合同 名称=XX 到期=2027-03-31")
        fields = {
            "合同名称": name,
            "对方单位": pairs.pop("对方", ""),
            "合同类型": pairs.pop("类型", "其他"),
            "金额": pairs.pop("金额", None),
            "到期日期": due[:10],
            "负责人": pairs.pop("负责人", ""),
            "备注": pairs.pop("备注", ""),
        }
        fields = {k: v for k, v in fields.items() if v is not None}
        try:
            rid = self.bitable.add_record(CONTRACT_TABLE, fields)
        except BitableError as e:
            return self.reply_text(f"录入失败：{e}")
        self._inspect(rid)
        rec = self.bitable.get_record(CONTRACT_TABLE, rid)
        f = rec["fields"]
        left = int(f.get("剩余天数") or 0)
        money = f"｜¥{fmt_money(f['金额'])}" if f.get("金额") else ""
        return self.reply_text(
            f"📑 已录入合同 #{rid}：{name}（{f.get('合同类型')}{money}｜到期 {f['到期日期']}｜"
            f"剩余 {left} 天｜{f['状态']}）"
        )

    # ------------------------------------------------------------ 巡检
    def _inspect(self, record_id: int) -> dict | None:
        rec = self.bitable.get_record(CONTRACT_TABLE, record_id)
        if not rec:
            return None
        f = rec["fields"]
        due = f.get("到期日期")
        if not due:
            return rec
        left = days_until(due)
        patch = {"剩余天数": left, "状态": compute_status(left), "最后巡检时间": now_iso()[:10]}
        self.bitable.update_record(CONTRACT_TABLE, record_id, patch)
        return self.bitable.get_record(CONTRACT_TABLE, record_id)

    def _inspect_all(self) -> str:
        rows = self.bitable.list_records(CONTRACT_TABLE, limit=1000)
        if not rows:
            return "合同台账还是空的。发「录入合同 名称=XX 到期=2027-03-31」开始。"
        buckets = {"已过期": [], "7天内紧急": [], "30天内到期": [], "正常": [], "已续签待确认": []}
        for r in rows:
            rec = self._inspect(r["id"]) or r
            f = rec["fields"]
            buckets.setdefault(f.get("状态", "正常"), []).append(f)
        lines = [f"📑 合同巡检完成（{len(rows)} 份）"]
        for status in ("已过期", "7天内紧急", "30天内到期"):
            items = buckets.get(status) or []
            if not items:
                continue
            lines.append(f"\n【{status}】{len(items)} 份")
            for f in items:
                who = f"｜负责人 {f['负责人']}" if f.get("负责人") else ""
                lines.append(f"  · {truncate(f['合同名称'], 20)}（{f['到期日期']}，剩 {int(f['剩余天数'])} 天{who}）")
        ok = len(buckets.get("正常") or [])
        renewed = len(buckets.get("已续签待确认") or [])
        lines.append(f"\n正常 {ok} 份" + (f"｜已续签待确认 {renewed} 份" if renewed else ""))
        return "\n".join(lines)

    # ------------------------------------------------------------ 续签
    def _renew(self, arg: str):
        parts = arg.split()
        if not parts:
            return self.reply_text("用法：续签 <id> [月数]")
        key = parts[0]
        months = 12
        if len(parts) > 1 and parts[1].isdigit():
            months = int(parts[1])
        rec = None
        if key.isdigit():
            rec = self.bitable.get_record(CONTRACT_TABLE, int(key))
        if not rec:
            hits = self.bitable.find_records(CONTRACT_TABLE, keyword=key)
            rec = hits[0] if hits else None
        if not rec:
            return self.reply_text(f"没有找到合同「{key}」。")
        f = rec["fields"]
        old_due = f.get("到期日期")
        base = date.fromisoformat(old_due) if old_due else date.today()
        if base < date.today():
            base = date.today()  # 已过期很久的合同从今天起算
        new_due = add_months(base, months)
        self.bitable.update_record(CONTRACT_TABLE, rec["id"], {
            "到期日期": new_due.isoformat(), "状态": STATUS_RENEWED,
            "剩余天数": days_until(new_due), "最后巡检时间": now_iso()[:10],
        })
        return self.reply_text(
            f"✅ 已续签：{f['合同名称']}\n"
            f"   {old_due} → {new_due.isoformat()}（+{months} 个月，剩 {days_until(new_due)} 天）"
        )

    # ------------------------------------------------------------ 查询
    def _list_card(self, only_urgent: bool = False) -> dict:
        rows = self.bitable.list_records(CONTRACT_TABLE, limit=1000)
        if only_urgent:
            rows = [r for r in rows if r["fields"].get("状态") in
                    (STATUS_EXPIRED, STATUS_URGENT, STATUS_WARN)]
        if not rows:
            cb = CardBuilder("📑 合同台账", "green" if only_urgent else "grey")
            cb.markdown("没有需要处理的合同。" if only_urgent else "还没有合同记录。")
            if not only_urgent:
                cb.markdown("用「录入合同 名称=年度运维 到期=2027-03-31」添加。")
            return cb.build()
        rows.sort(key=lambda r: r["fields"].get("到期日期") or "9999")
        urgent = [r for r in rows if r["fields"].get("状态") in
                  (STATUS_EXPIRED, STATUS_URGENT, STATUS_WARN)]
        expired = [r for r in rows if r["fields"].get("状态") == STATUS_EXPIRED]
        total = sum(float(r["fields"].get("金额") or 0) for r in rows)
        tpl = "red" if expired else ("orange" if urgent else "green")

        cb = CardBuilder(f"📑 合同台账 · {len(rows)} 份", tpl)
        cb.fields([
            ("到期需处理", f"**{len(urgent)}** 份"),
            ("合同总额", f"**¥{total:,.0f}**"),
        ], columns=2)
        cb.divider()

        icon_of = {STATUS_EXPIRED: "🔴", STATUS_URGENT: "🔴", STATUS_WARN: "🟠",
                   STATUS_RENEWED: "🟡", STATUS_OK: "🟢"}
        show = rows[:12]
        cb.table(
            ["合同", "对方", "到期", "状态"],
            [[f"{icon_of.get(f.get('状态'), '·')} {truncate(f.get('合同名称', '-'), 16)}",
              truncate(f.get("对方单位", "-") or "-", 12),
              f.get("到期日期", "-"),
              f.get("状态", "-")]
             for f in (r["fields"] for r in show)],
            aligns=["left", "left", "left", "left"],
        )
        if len(rows) > len(show):
            cb.markdown(f"*（表格仅列前 {len(show)} 份，共 {len(rows)} 份）*")

        if urgent:
            cb.collapsible(
                f"⚠️ 需要处理（{len(urgent)} 份）",
                [f"- {r['fields'].get('合同名称')} ｜ {r['fields'].get('状态')} ｜ "
                 f"{r['fields'].get('到期日期')} ｜ 负责人 {r['fields'].get('负责人') or '-'}"
                 for r in urgent],
            )
        cb.button("🔍 合同巡检", {"action": "contract_inspect"}, "primary")
        if urgent:
            cb.button("⚠️ 只看需处理", {"action": "contract_filter_urgent"}, "default")
        cb.note("巡检会重算剩余天数与状态；续签请在合同详情里操作")
        return cb.build()

    def _detail_card(self, rec: dict) -> dict:
        f = rec["fields"]
        status = f.get("状态", STATUS_OK)
        cb = CardBuilder(f"📑 {f.get('合同名称')}", header_template_for_status(status))
        cb.fields([
            ("状态", f"**{status}**"),
            ("到期日期", f.get("到期日期", "-")),
            ("剩余天数", f"{int(f['剩余天数'])} 天" if f.get("剩余天数") is not None else "-"),
            ("合同类型", f.get("合同类型", "-")),
            ("金额", f"¥{fmt_money(f['金额'])}" if f.get("金额") is not None else "-"),
            ("负责人", f.get("负责人") or "-"),
        ], columns=2)
        if f.get("对方单位"):
            cb.kv_line("对方单位", f["对方单位"])
        if f.get("备注"):
            cb.divider()
            cb.markdown(f"**备注**\n{truncate(str(f['备注']), 60)}")
        cb.buttons([
            ("✅ 续签 12 个月", {"action": "contract_renew", "record_id": rec["id"], "months": 12}, "primary"),
            ("续签 6 个月", {"action": "contract_renew", "record_id": rec["id"], "months": 6}, "default"),
        ])
        cb.note(f"记录 #{rec['id']} ｜ 最后巡检 {f.get('最后巡检时间', '-')}")
        return cb.build()

    # ------------------------------------------------------------ 卡片回调
    def handle_callback(self, cb: dict, user_name: str = "用户") -> list:
        action = cb.get("action")
        if action == "contract_inspect":
            return [self.reply_card(self._list_card(), text="合同巡检")]
        if action == "contract_filter_urgent":
            return [self.reply_card(self._list_card(only_urgent=True), text="只看需处理")]
        if action == "contract_renew":
            rid = self.bitable.parse_id(cb.get("record_id"))
            if not rid:
                return [self.reply_text("回调缺少合同 ID")]
            months = int(cb.get("months") or 12)
            rec = self.bitable.get_record(CONTRACT_TABLE, rid)
            if not rec:
                return [self.reply_text(f"合同 #{rid} 不存在")]
            self._renew(f"{rid} {months}")
            rec2 = self.bitable.get_record(CONTRACT_TABLE, rid)
            self.db.audit(user_name, self.bot_id, "contract_renew", f"#{rid} 顺延 {months} 个月")
            return [self.reply_card(self._detail_card(rec2), text=f"已续签 {months} 个月")]
        return [self.reply_text(f"未知卡片动作：{action}")]

    def _list(self) -> str:
        rows = self.bitable.list_records(CONTRACT_TABLE, limit=1000)
        if not rows:
            return "合同台账还是空的。"
        rows.sort(key=lambda r: r["fields"].get("到期日期") or "9999")
        lines = [f"📑 合同台账（{len(rows)} 份）"]
        for r in rows:
            f = r["fields"]
            tag = {"已过期": "🔴", "7天内紧急": "🟠", "30天内到期": "🟡"}.get(f.get("状态"), "·")
            money = f" ¥{fmt_money(f['金额'])}" if f.get("金额") else ""
            lines.append(f"  {tag} #{r['id']} {truncate(f['合同名称'], 18)} → {f.get('到期日期', '-')}{money}")
        return "\n".join(lines)

    def _search(self, kw: str) -> str:
        if not kw:
            return self._list()
        hits = self.bitable.find_records(CONTRACT_TABLE, keyword=kw)
        if not hits:
            return f"没有匹配「{kw}」的合同。"
        lines = [f"📑 匹配「{kw}」的合同（{len(hits)}）："]
        for r in hits[:15]:
            f = r["fields"]
            lines.append(f"  #{r['id']} {f['合同名称']}｜{f.get('对方单位', '-')}｜到期 {f.get('到期日期')}｜{f.get('状态')}")
        return "\n".join(lines)

    def scheduled_jobs(self) -> list[dict]:
        return [{"id": "feishu_contract_weekly", "desc": "每周一 09:00 合同到期巡检"}]

    def scheduled(self, now=None) -> list:
        if not self.bitable.list_records(CONTRACT_TABLE, limit=1):
            return []
        text = self._inspect_all()
        if "【" in text:  # 有临期/过期分组才推送
            return [self.reply_text(text)]
        return [self.reply_text("📑 本周合同巡检：没有 30 天内到期的合同。")]
