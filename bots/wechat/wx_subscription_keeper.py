"""wx-subscription-keeper：订阅管家。

管理各类会员/服务订阅：到期日、月付年付、年化支出、自动续费状态与临期提醒。
"""
import re
from datetime import date, timedelta

from core.utils import fmt_money, parse_cn_date, truncate
from .wx_base import WxBot


def _annual(amount: float, cycle: str) -> float:
    if cycle == "year":
        return amount
    if cycle == "quarter":
        return amount * 4
    return amount * 12


class WxSubscriptionKeeper(WxBot):
    bot_id = "wx-subscription-keeper"
    name = "订阅管家"
    description = "会员订阅到期管理、年化支出统计、自动续费提醒"
    help_text = (
        "🔁 订阅管家：\n"
        "· 订阅 Netflix 68/月 到期12-05      新建（周期支持 /月 /季 /年）\n"
        "· 订阅列表                          全部订阅与状态\n"
        "· 订阅支出                          年化总支出与占比\n"
        "· 即将到期 [天数]                   默认 14 天内\n"
        "· 退订 Netflix                      标记为已取消（保留记录）"
    )

    def handle(self, msg):
        raw = (msg.text or "").strip()
        # 口语归一化：把「帮我查一下XX」还原成「XX」，让下面的匹配能命中
        text = self.parse_spoken(raw)
        low = raw.lower()
        if low in ("/help", "帮助", "/start"):
            return [self.reply_text(self.help_text)]
        if text.startswith("订阅列表") or low in ("/subs", "订阅"):
            return [self.reply_text(self._list())]
        if text.startswith("订阅支出") or low in ("/subs/cost", "年费"):
            return [self.reply_text(self.cost_report())]
        if text.startswith("即将到期") or low in ("/subs/due",):
            m = re.search(r"(\d+)", text)
            days = int(m.group(1)) if m else 14
            return [self.reply_text(self._due_soon(days))]
        if text.startswith("退订"):
            return [self._cancel(text[2:].strip())]
        if text.startswith("订阅 "):
            return [self._create(text[3:].strip())]
        return [self.reply_text("未识别指令。\n" + self.help_text)]

    # ------------------------------------------------------------ 数据
    def _subs(self) -> list[dict]:
        return self.db.find_records(self.bot_id, "subscription", limit=300)

    def _find(self, key: str) -> dict | None:
        rows = self._subs()
        if key.isdigit():
            for r in rows:
                if r["id"] == int(key):
                    return r
        for r in rows:
            if r["data"].get("name", "").lower() == key.lower():
                return r
        hits = [r for r in rows if key and key.lower() in r["data"].get("name", "").lower()]
        return hits[0] if hits else None

    # ------------------------------------------------------------ 新建
    def _create(self, arg: str):
        parts = arg.split()
        if not parts:
            return self.reply_text("用法：订阅 Netflix 68/月 到期12-05")
        name = parts[0]
        rest = " ".join(parts[1:])
        m = re.search(r"(\d+(?:\.\d+)?)\s*(?:元)?\s*/\s*(月|季|年)", rest)
        amount, cycle = (float(m.group(1)), {"月": "month", "季": "quarter", "年": "year"}[m.group(2)]) if m else (0.0, "month")
        dm = re.search(r"到期\s*(\S+)", rest)
        due = None
        if dm:
            d = parse_cn_date(dm.group(1), date.today())
            due = d.isoformat() if d else None
        else:
            d = parse_cn_date(rest, date.today())
            due = d.isoformat() if d else None
        auto = "自动续费" in rest or "自动" in rest
        exists = self._find(name)
        data = {
            "name": name, "amount": amount, "cycle": cycle, "due": due,
            "auto_renew": auto, "status": "active", "note": "",
            "created": date.today().isoformat(),
        }
        if exists and exists["data"].get("name", "").lower() == name.lower():
            self.db.update_record(exists["id"], data)
            rid, action = exists["id"], "已更新"
        else:
            rid, action = self.db.add_record(self.bot_id, "subscription", data), "已添加"
        cycle_cn = {"month": "月", "quarter": "季", "year": "年"}[cycle]
        price = f"¥{fmt_money(amount)}/{cycle_cn}" if amount else "未填价格"
        return self.reply_text(
            f"🔁 {action}订阅 #{rid}：{name}（{price}｜到期 {due or '未设'}｜"
            f"{'自动续费' if auto else '手动续费'}）"
        )

    def _cancel(self, key: str):
        r = self._find(key)
        if not r:
            return self.reply_text(f"没有找到订阅「{key}」。")
        self.db.update_record(r["id"], {"status": "cancelled", "cancelled_at": date.today().isoformat()})
        return self.reply_text(f"✅ 已标记退订：{r['data']['name']}（记录保留，年支出统计不再计入）")

    # ------------------------------------------------------------ 查看
    def _list(self) -> str:
        rows = self._subs()
        if not rows:
            return "还没有订阅记录。发「订阅 Netflix 68/月 到期12-05」试试。"
        active = [r for r in rows if r["data"].get("status") != "cancelled"]
        cancelled = [r for r in rows if r["data"].get("status") == "cancelled"]
        today = date.today()
        lines = [f"🔁 订阅列表（{len(active)} 个在用）"]
        for r in sorted(active, key=lambda x: x["data"].get("due") or "9999"):
            d = r["data"]
            due = d.get("due")
            flag = ""
            if due:
                left = (date.fromisoformat(due) - today).days
                if left < 0:
                    flag = " 🔴已过期"
                elif left <= 7:
                    flag = f" 🟠{left}天"
            cycle_cn = {"month": "月", "quarter": "季", "year": "年"}[d.get("cycle", "month")]
            price = f"¥{fmt_money(d['amount'])}/{cycle_cn}" if d.get("amount") else "-"
            auto = "自动" if d.get("auto_renew") else "手动"
            lines.append(f"  #{r['id']} {truncate(d['name'], 14)}  {price}  {due or '-'}{flag}  {auto}")
        if cancelled:
            lines.append(f"  （另有 {len(cancelled)} 个已退订）")
        return "\n".join(lines)

    def cost_report(self) -> str:
        rows = [r for r in self._subs() if r["data"].get("status") != "cancelled"]
        if not rows:
            return "还没有在用订阅。"
        total = 0.0
        items = []
        for r in rows:
            d = r["data"]
            annual = _annual(float(d.get("amount") or 0), d.get("cycle", "month"))
            total += annual
            items.append((d["name"], annual, d.get("cycle", "month"), float(d.get("amount") or 0)))
        lines = [f"💰 订阅年化支出：¥{fmt_money(total)}/年（均摊 ¥{fmt_money(total / 12)}/月）", ""]
        for name, annual, cycle, amount in sorted(items, key=lambda x: -x[1]):
            if annual <= 0:
                continue
            pct = round(annual / total * 100) if total else 0
            cycle_cn = {"month": "月", "quarter": "季", "year": "年"}[cycle]
            lines.append(f"  {truncate(name, 14):<16} ¥{fmt_money(amount)}/{cycle_cn}  → ¥{fmt_money(annual)}/年（{pct}%）")
        expensive = [x for x in items if x[1] > 0]
        if expensive:
            top = max(expensive, key=lambda x: x[1])
            lines.append(f"\n最贵的是「{top[0]}」，占 {round(top[1] / total * 100)}%。")
        return "\n".join(lines)

    def _due_soon(self, days: int) -> str:
        today = date.today()
        rows = [r for r in self._subs()
                if r["data"].get("status") != "cancelled" and r["data"].get("due")]
        hit = []
        for r in rows:
            left = (date.fromisoformat(r["data"]["due"]) - today).days
            if left <= days:
                hit.append((left, r))
        if not hit:
            return f"未来 {days} 天内没有到期的订阅。"
        hit.sort(key=lambda x: x[0])
        lines = [f"🔔 {days} 天内到期（{len(hit)}）："]
        for left, r in hit:
            d = r["data"]
            state = f"已过期 {abs(left)} 天" if left < 0 else ("今天" if left == 0 else f"{left} 天后")
            tip = "会自动扣费" if d.get("auto_renew") else "需要手动续"
            lines.append(f"  · {d['name']}（{d.get('due')}，{state}，{tip}）")
        return "\n".join(lines)

    def scheduled_jobs(self) -> list[dict]:
        return [{"id": "wx_sub_daily", "desc": "每天 10:00 检查 7 天内到期的订阅"}]

    def scheduled(self, now=None) -> list:
        text = self._due_soon(7)
        if "没有到期" in text:
            return []
        return [self.reply_text(text)]
