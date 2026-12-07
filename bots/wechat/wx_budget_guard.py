"""wx-budget-guard：预算守门员。

只做「预算控制」这件事：月度总额、分类额度、执行进度、超支预警、月底预测。
消费明细由 wx-quick-ledger 负责记录，本模块直接读它的数据，不重复记账。
"""
import calendar
import re
from datetime import date

from core.utils import fmt_money
from .wx_base import WxBot

# 与 wx-quick-ledger 的 CATEGORY_MAP 保持同一套分类口径
CATEGORIES = ["餐饮", "交通", "购物", "娱乐", "居住", "医疗", "教育", "通讯", "其他"]


class WxBudgetGuard(WxBot):
    bot_id = "wx-budget-guard"
    name = "预算守门员"
    description = "月度/分类预算、执行进度、超支预警与月底预测"
    help_text = (
        "🛡️ 预算守门员：\n"
        "· 预算 总 3000                设置本月总预算\n"
        "· 预算 餐饮 800               设置分类预算\n"
        "· 预算                        本月各预算执行情况\n"
        "· 预算分析                    消费结构、日均与月底预测\n"
        "· 预算 删 餐饮                删除某条分类预算\n"
        "数据来自「快速记账本」，先记账才有力气守预算。"
    )

    def handle(self, msg):
        raw = (msg.text or "").strip()
        # 口语归一化：把「帮我查一下XX」还原成「XX」，让下面的匹配能命中
        text = self.parse_spoken(raw)
        low = raw.lower()
        if low in ("/help", "帮助", "/start"):
            return [self.reply_text(self.help_text)]
        if text.startswith("预算分析") or low in ("/budget/analysis",):
            return [self.reply_text(self.analysis())]
        if text.startswith("预算"):
            arg = text[2:].strip()
            if not arg:
                return [self.reply_text(self.status())]
            return [self._set_budget(arg)]
        return [self.reply_text("未识别指令。\n" + self.help_text)]

    # ------------------------------------------------------------ 数据
    def _budgets(self) -> dict[str, float]:
        out = {}
        for r in self.db.find_records(self.bot_id, "budget", limit=100):
            out[r["data"]["scope"]] = float(r["data"]["amount"])
        return out

    def _month_spend(self) -> tuple[dict[str, float], float, str]:
        """返回（分类合计，总支出，月份字符串）。"""
        month = date.today().strftime("%Y-%m")
        cats: dict[str, float] = {}
        total = 0.0
        for rtype in ("expense", "aa"):
            for r in self.db.find_records("wx-quick-ledger", rtype, limit=3000):
                if (r.get("created_at") or "")[:7] != month:
                    continue
                d = r["data"]
                amount = float(d.get("amount") or 0)
                cat = d.get("category") or "其他"
                cats[cat] = cats.get(cat, 0.0) + amount
                total += amount
        return cats, total, month

    # ------------------------------------------------------------ 设置
    def _set_budget(self, arg: str):
        parts = arg.split()
        if parts and parts[0] in ("删", "删除", "取消"):
            scope = parts[1] if len(parts) > 1 else ""
            hit = [r for r in self.db.find_records(self.bot_id, "budget", limit=100)
                   if r["data"]["scope"] == scope]
            if not hit:
                return self.reply_text(f"没有「{scope}」的预算。")
            self.db.delete_record(hit[0]["id"])
            return self.reply_text(f"🗑 已删除「{scope}」预算")
        if len(parts) < 2:
            return self.reply_text("用法：预算 总 3000 ｜ 预算 餐饮 800 ｜ 预算 删 餐饮")
        scope = parts[0] if parts[0] != "总" else "总"
        m = re.search(r"(\d+(?:\.\d+)?)", parts[1])
        if not m:
            return self.reply_text("预算金额要填数字，例如「预算 餐饮 800」")
        amount = float(m.group(1))
        if amount <= 0:
            return self.reply_text("预算得大于 0。")
        existing = [r for r in self.db.find_records(self.bot_id, "budget", limit=100)
                    if r["data"]["scope"] == scope]
        if existing:
            self.db.update_record(existing[0]["id"], {"amount": amount, "date": date.today().isoformat()})
            action = "已更新"
        else:
            self.db.add_record(self.bot_id, "budget", {
                "scope": scope, "amount": amount, "date": date.today().isoformat(),
            })
            action = "已设置"
        warn = ""
        cats, total, _ = self._month_spend()
        spent = total if scope == "总" else cats.get(scope, 0.0)
        if spent > amount:
            warn = f"\n⚠️ 注意：本月「{scope}」已花 {fmt_money(spent)}，已经超了。"
        return self.reply_text(f"🛡️ {action}「{scope}」预算：¥{fmt_money(amount)}/月{warn}")

    # ------------------------------------------------------------ 执行情况
    def status(self) -> str:
        budgets = self._budgets()
        if not budgets:
            return "还没设预算。先来一条「预算 总 3000」。"
        cats, total, month = self._month_spend()
        today = date.today()
        days_in_month = calendar.monthrange(today.year, today.month)[1]
        lines = [f"🛡️ 预算执行（{month}，已过 {today.day}/{days_in_month} 天）"]
        for scope, amount in budgets.items():
            spent = total if scope == "总" else cats.get(scope, 0.0)
            left = amount - spent
            pct = round(spent / amount * 100) if amount else 0
            bar = "█" * min(10, pct // 10) + "░" * max(0, 10 - pct // 10)
            flag = "🔴 超支" if left < 0 else ("🟠 接近" if pct >= 80 else "🟢")
            lines.append(f"  {flag} {scope}：¥{fmt_money(spent)}/¥{fmt_money(amount)} {bar} {pct}%")
            lines.append(f"      {'超支 ¥' + fmt_money(-left) if left < 0 else '剩余 ¥' + fmt_money(left)}")
        # 未设预算但已产生的分类，提示一下
        unbudgeted = {c: v for c, v in cats.items() if c not in budgets and v > 0}
        if unbudgeted:
            top = sorted(unbudgeted.items(), key=lambda x: -x[1])[:3]
            lines.append("  （未设预算：" + "、".join(f"{c} ¥{fmt_money(v)}" for c, v in top) + "）")
        return "\n".join(lines)

    def analysis(self) -> str:
        cats, total, month = self._month_spend()
        if total <= 0:
            return f"{month} 还没有支出记录。先发「记一笔 午餐 28元」。"
        today = date.today()
        days = today.day
        daily = total / days
        lines = [f"📊 消费分析（{month}）", f"  本月已花：¥{fmt_money(total)} ｜ 日均 ¥{fmt_money(daily)}"]
        if cats:
            lines.append("  分类占比：")
            for cat, amount in sorted(cats.items(), key=lambda x: -x[1])[:6]:
                pct = round(amount / total * 100)
                bar = "█" * max(1, pct // 5)
                lines.append(f"    {cat:<4} ¥{fmt_money(amount):>9}  {bar} {pct}%")
        budgets = self._budgets()
        total_budget = budgets.get("总")
        days_in_month = calendar.monthrange(today.year, today.month)[1]
        if total_budget:
            projected = daily * days_in_month
            lines.append(f"  月底预测：¥{fmt_money(projected)}（预算 ¥{fmt_money(total_budget)}）")
            if projected > total_budget:
                over = projected - total_budget
                remain_days = max(1, days_in_month - days)
                save_per_day = over / remain_days
                lines.append(f"  ⚠️ 按当前节奏会超 ¥{fmt_money(over)}，接下来每天控制在 ¥{fmt_money(max(0, daily - save_per_day))} 以内")
            else:
                lines.append("  ✅ 按当前节奏月底不会超预算")
        return "\n".join(lines)

    def scheduled_jobs(self) -> list[dict]:
        return [{"id": "wx_budget_daily", "desc": "每天 21:00 预算执行检查"}]

    def scheduled(self, now=None) -> list:
        budgets = self._budgets()
        if not budgets:
            return []
        cats, total, _ = self._month_spend()
        total_budget = budgets.get("总")
        if total_budget and total > total_budget:
            return [self.reply_text(
                f"🔴 预算提醒：本月已花 ¥{fmt_money(total)}，超出总预算 ¥{fmt_money(total - total_budget)}。"
            )]
        return []
