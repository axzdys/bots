"""wx-quick-ledger：消费/收入/AA 自然语言记账、分类统计、往来账单与月度报表。"""
import re
from datetime import date

from core.utils import parse_amount, truncate
from .wx_base import WxBot
from .wx_ui import extract_expense

CATEGORY_MAP = [
    ("餐饮", ["午餐", "晚餐", "早餐", "午饭", "晚饭", "饭", "餐", "外卖", "奶茶", "咖啡", "火锅", "烧烤", "夜宵", "宵夜", "面", "粉", "饮料"]),
    ("交通", ["打车", "地铁", "公交", "加油", "停车", "过路", "机票", "火车", "高铁", "滴滴", "骑车"]),
    ("购物", ["淘宝", "京东", "拼多多", "买", "衣服", "鞋", "超市", "日用"]),
    ("娱乐", ["电影", "游戏", "演出", "ktv", "旅游", "门票", "健身", "剧本杀"]),
    ("居住", ["房租", "水电", "燃气", "物业", "宽带", "网费"]),
    ("医疗", ["医院", "药", "挂号", "体检", "看病"]),
    ("教育", ["书", "课程", "学费", "培训", "考试"]),
    ("通讯", ["话费", "流量", "会员", "充值"]),
]


def guess_category(item: str) -> str:
    low = (item or "").lower()
    for cat, kws in CATEGORY_MAP:
        if any(k in low for k in kws):
            return cat
    return "其他"


class WxQuickLedger(WxBot):
    bot_id = "wx-quick-ledger"
    name = "快速记账本"
    description = "自然语言记账 / AA 分账 / 分类统计 / 月度报表"
    help_text = (
        "💰 快速记账：\n"
        "· 记一笔 午餐 28元 [备注]   或直接发「午餐 28」\n"
        "· 收入 工资 12000\n"
        "· AA 聚餐 200 4人           或「AA 午餐 100 张三 李四 王五 我」\n"
        "· 账单 [月份]               当月/指定月收支流水\n"
        "· 往来 [好友名]             AA 往来账单\n"
        "· 报表 [月份]               分类汇总报表"
    )

    def handle(self, msg):
        raw = (msg.text or "").strip()
        text = self.parse_spoken(raw)
        low = raw.lower()

        if low in ("/help", "帮助", "/start"):
            return [self.reply_text(self.help_text)]
        # 「本月账单」「上月报表」——归一化后时间词在前面，指令词在后面
        if text.endswith("账单"):
            return [self.reply_text(self._bill(text[:-2].strip()))]
        if text.endswith("报表"):
            return [self.reply_text(self._report(text[:-2].strip()))]
        if text.startswith("记一笔"):
            return [self._expense(text[3:].strip(), msg)]
        if text.startswith("收入"):
            return [self._income(text[2:].strip(), msg)]
        if text.startswith("AA") or text.startswith("aa"):
            return [self._aa(text[2:].strip(), msg)]
        if text.startswith("账单"):
            return [self.reply_text(self._bill(text[2:].strip()))]
        if text.startswith("往来"):
            return [self.reply_text(self._balance(text[2:].strip()))]
        if text.startswith("报表") or low.startswith("/report"):
            return [self.reply_text(self._report(text[2:].strip()))]

        # ---- 口语化入口：微信用户不会说「记一笔 午餐 28元」----
        # 「午饭28」「打车花了35」「晚上吃了火锅200」直接识别成消费
        spoken = extract_expense(raw)
        if spoken:
            item, amount = spoken
            return [self._expense(f"{item} {amount:g}", msg)]
        # 「工资12000」「收入 12000」这类收入
        m = re.match(r"^(工资|薪水|奖金|红包|收入|报销|赚了)\s*(\d+(?:\.\d+)?)?\s*$", raw)
        if m:
            amount = m.group(2)
            if amount:
                return [self._income(f"{m.group(1)} {amount}", msg)]
        # 「收入 兼职 500」这类带项目名的
        m = re.match(r"^(工资|薪水|奖金|红包|收入|报销|赚了)\s+(\S+?)\s+(\d+(?:\.\d+)?)$", raw)
        if m:
            return [self._income(f"{m.group(2)} {m.group(3)}", msg)]
        # 「28 午饭」这种金额在前
        m = re.match(r"^(\d+(?:\.\d+)?)\s*(\S+)$", raw)
        if m and parse_amount(m.group(1)) is not None:
            return [self._expense(f"{m.group(2)} {m.group(1)}", msg)]

        # 直接「项目 金额」形式
        m = re.match(r"^\S+\s+\d", raw)
        if m and parse_amount(raw.split()[-1]) is not None:
            return [self._expense(raw, msg)]
        return [self.reply_text("未识别指令。\n" + self.help_text)]

    # ------------------------------------------------------------ 记账
    def _expense(self, arg: str, msg):
        parts = arg.split()
        if not parts:
            return self.reply_text("用法：记一笔 午餐 28元 [备注]")
        item = parts[0]
        amount = parse_amount(parts[1]) if len(parts) > 1 else None
        if amount is None:
            # 「午餐花了28.5元」形式：从整句取最后一个数字
            amount = parse_amount(arg)
            if amount is None:
                return self.reply_text("未能识别金额。示例：记一笔 午餐 28元")
        note = " ".join(parts[2:]) if len(parts) > 2 else ""
        category = guess_category(item)
        rid = self.db.add_record(self.bot_id, "expense", {
            "item": item, "amount": amount, "category": category,
            "date": date.today().isoformat(), "note": note, "payer": msg.user_name,
        })
        return self.reply_text(f"💸 已记账 #{rid}：{item} ¥{amount:g}（{category}）{date.today().isoformat()}")

    def _income(self, arg: str, msg):
        parts = arg.split()
        if len(parts) < 2:
            return self.reply_text("用法：收入 工资 12000")
        item, amount = parts[0], parse_amount(parts[1])
        if amount is None:
            return self.reply_text("未能识别金额。")
        category = "收入-" + guess_category(item) if item not in ("工资", "奖金", "红包", "理财") else "收入"
        rid = self.db.add_record(self.bot_id, "income", {
            "item": item, "amount": amount, "category": "收入",
            "date": date.today().isoformat(), "payer": msg.user_name,
        })
        return self.reply_text(f"💰 已记收入 #{rid}：{item} ¥{amount:g}")

    def _aa(self, arg: str, msg):
        parts = arg.split()
        if len(parts) < 3:
            return self.reply_text("用法：AA 聚餐 200 4人  或  AA 午餐 100 张三 李四 王五 我")
        item, amount = parts[0], parse_amount(parts[1])
        if amount is None:
            return self.reply_text("未能识别金额。")
        rest = parts[2:]
        head_m = re.match(r"^(\d+)\s*人$", rest[0])
        if head_m:
            heads = int(head_m.group(1))
            participants = [msg.user_name] * heads  # 简化：按人数
            per_head = amount / heads
        else:
            participants = [p for p in rest if p]
            if msg.user_name not in participants:
                participants.insert(0, msg.user_name)
            per_head = amount / len(participants) if participants else amount
        rid = self.db.add_record(self.bot_id, "aa", {
            "item": item, "amount": amount, "per_head": round(per_head, 2),
            "participants": participants, "payer": msg.user_name,
            "date": date.today().isoformat(),
        })
        names = "、".join(participants[:8]) + ("…" if len(participants) > 8 else "")
        return self.reply_text(
            f"🧮 AA 已记录 #{rid}：{item} 总计 ¥{amount:g}，{len(participants)} 人，人均 ¥{per_head:.2f}\n参与：{names}"
        )

    # ------------------------------------------------------------ 查询
    def _records(self, type_: str | None = None, month: str | None = None) -> list[dict]:
        rows = self.db.find_records(self.bot_id, type_, limit=1000) if type_ else self.db.find_records(self.bot_id, limit=1000)
        if month:
            rows = [r for r in rows if (r["data"].get("date") or "")[:7] == month]
        return rows

    def _month_of(self, arg: str) -> str:
        arg = arg.strip()
        today = date.today()
        if not arg or "本月" in arg:
            return today.isoformat()[:7]
        m = re.search(r"(\d{4})[-/年](\d{1,2})", arg)
        if m:
            return f"{m.group(1)}-{int(m.group(2)):02d}"
        m = re.search(r"(\d{1,2})月", arg)
        if m:
            return f"{today.year}-{int(m.group(1)):02d}"
        return today.isoformat()[:7]

    def _bill(self, arg: str) -> str:
        month = self._month_of(arg)
        rows = self._records(month=month)
        expenses = [r for r in rows if r["type"] == "expense"]
        incomes = [r for r in rows if r["type"] == "income"]
        aa = [r for r in rows if r["type"] == "aa"]
        total_out = sum(r["data"]["amount"] for r in expenses) + sum(r["data"]["amount"] for r in aa)
        total_in = sum(r["data"]["amount"] for r in incomes)
        lines = [f"📖 账单（{month}）：支出 {len(expenses) + len(aa)} 笔 ¥{total_out:g} ｜ 收入 {len(incomes)} 笔 ¥{total_in:g} ｜ 净 ¥{total_in - total_out:g}"]
        for r in sorted(rows, key=lambda x: x["data"].get("date", ""), reverse=True)[:15]:
            t = r["data"]
            icon = {"expense": "💸", "income": "💰", "aa": "🧮"}.get(r["type"], "·")
            lines.append(f"  #{r['id']} {icon} {t.get('date')} {t['item']} ¥{t['amount']:g}" +
                         (f"（AA人均¥{t['per_head']:g}）" if r["type"] == "aa" else ""))
        if len(rows) > 15:
            lines.append(f"  … 共 {len(rows)} 条")
        return "\n".join(lines)

    def _balance(self, arg: str) -> str:
        rows = self._records("aa")
        if arg.strip():
            target = arg.strip()
            rows = [r for r in rows if target in r["data"].get("participants", [])]
            if not rows:
                return f"未找到与 {target} 的 AA 往来。"
            owed = sum(r["data"]["per_head"] for r in rows)
            lines = [f"🤝 与 {target} 的往来（我垫付）："]
            for r in rows:
                t = r["data"]
                lines.append(f"  {t.get('date')} {t['item']}：{target} 应分摊 ¥{t['per_head']:g}")
            lines.append(f"合计 {target} 应付：¥{owed:g}")
            return "\n".join(lines)
        # 汇总所有人
        balance: dict = {}
        for r in rows:
            for p in r["data"].get("participants", []):
                if p == r["data"].get("payer"):
                    continue
                balance[p] = balance.get(p, 0) + r["data"]["per_head"]
        if not balance:
            return "暂无 AA 往来记录。"
        lines = ["🤝 AA 往来汇总（我垫付，他人应付）："]
        for p, v in sorted(balance.items(), key=lambda x: -x[1]):
            lines.append(f"  {p}：¥{v:.2f}")
        return "\n".join(lines)

    def _report(self, arg: str) -> str:
        month = self._month_of(arg)
        rows = self._records(month=month)
        expenses = [r for r in rows if r["type"] in ("expense", "aa")]
        incomes = [r for r in rows if r["type"] == "income"]
        cat_totals: dict = {}
        for r in expenses:
            cat = r["data"].get("category", "其他")
            cat_totals[cat] = cat_totals.get(cat, 0) + r["data"]["amount"]
        total_out = sum(cat_totals.values())
        total_in = sum(r["data"]["amount"] for r in incomes)
        lines = [f"📊 月度报表（{month}）"]
        lines.append(f"总支出 ¥{total_out:g} ｜ 总收入 ¥{total_in:g} ｜ 结余 ¥{total_in - total_out:g}")
        if cat_totals:
            lines.append("—— 分类占比 ——")
            for cat, v in sorted(cat_totals.items(), key=lambda x: -x[1]):
                pct = v / total_out * 100 if total_out else 0
                bar = "█" * max(1, int(pct / 5))
                lines.append(f"  {cat} ¥{v:g} {pct:.0f}% {bar}")
        top = sorted(expenses, key=lambda x: -x["data"]["amount"])[:5]
        if top:
            lines.append("—— 最大支出 TOP5 ——")
            for r in top:
                lines.append(f"  {r['data']['item']} ¥{r['data']['amount']:g}（{r['data'].get('category')}）")
        return "\n".join(lines)
