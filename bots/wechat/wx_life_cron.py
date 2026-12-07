"""wx-life-cron：周期性/一次性生活提醒（保养、缴费、体检、习惯打卡）与顺延。"""
import re
from datetime import date, timedelta

from core.utils import add_months, parse_cn_date, truncate
from .wx_base import WxBot
from .wx_ui import extract_reminder

WEEK_CN = {"一": 0, "二": 1, "三": 2, "四": 3, "五": 4, "六": 5, "日": 6, "天": 6}


def next_occurrence(kind: str, today: date, weekday: int | None = None, monthday: int | None = None,
                    base_due: date | None = None) -> date | None:
    """按周期类型计算下一次到期日。"""
    if kind == "daily":
        return today + timedelta(days=1)
    if kind == "weekly":
        wd = weekday if weekday is not None else today.weekday()
        delta = (wd - today.weekday()) % 7 or 7
        return today + timedelta(days=delta)
    if kind == "monthly":
        md = monthday if monthday is not None else (base_due.day if base_due else 1)
        nxt = add_months(base_due or today, 1)
        try:
            return nxt.replace(day=md)
        except ValueError:
            return nxt.replace(day=28)
    return None


class WxLifeCron(WxBot):
    bot_id = "wx-life-cron"
    name = "生活提醒管家"
    description = "周期/一次性提醒、打卡、顺延"
    help_text = (
        "⏰ 生活提醒：\n"
        "· 提醒 2026-11-25 体检            一次性提醒\n"
        "· 提醒 每天 健身打卡              每日习惯\n"
        "· 提醒 每周一 写周报              每周提醒\n"
        "· 提醒 每月1号 交房租             每月提醒\n"
        "· 打卡 <标题|id>                  完成打卡（自动排下次）\n"
        "· 顺延 <id> <N天>                 推迟提醒\n"
        "· 清单                            全部提醒（含逾期/今日）"
    )

    def handle(self, msg):
        raw = (msg.text or "").strip()
        text = self.parse_spoken(raw)
        low = raw.lower()
        if low in ("/help", "帮助", "/start"):
            return [self.reply_text(self.help_text)]

        # ---- 口语化入口（优先于字面前缀）----
        # 「提醒我明天下午三点交房租」「别忘了周五还信用卡」
        # 必须放在 startswith("提醒") 之前，否则口语句会被当成规范指令解析，
        # 结果标题里留下「我明天下午三点交房租」这种带主语的碎片。
        spoken = extract_reminder(raw)
        if spoken and not raw.startswith(("提醒 ", "提醒每", "提醒周", "提醒月", "提醒2")):
            time_part, body = spoken
            from core.utils import parse_cn_date
            d = parse_cn_date(time_part) if time_part else None
            if d:
                return [self._add_reminder(f"{d.isoformat()} {body}")]
            if time_part:
                return [self._add_reminder(f"{time_part} {body}")]
            return [self._add_reminder(body)]

        if text.startswith("提醒"):
            return [self._add_reminder(text[2:].strip())]
        if text.startswith("打卡"):
            return [self._checkin(text[2:].strip())]
        if text.startswith("顺延"):
            return [self._postpone(text[2:].strip())]
        if text.startswith("清单") or low.startswith("/list"):
            return [self.reply_text(self.list_reminders())]

        # 「每天健身」「每周一写周报」——省掉「提醒」二字
        m = re.match(r"^(每天|每周[一二三四五六日天]|每月\d{1,2}号?)\s*(.+)$", text)
        if m:
            return [self._add_reminder(f"{m.group(1)} {m.group(2)}")]
        return [self.reply_text("未识别指令。\n" + self.help_text)]

    # ------------------------------------------------------------ 新建
    def _add_reminder(self, arg: str):
        parts = arg.split()
        if not parts:
            return self.reply_text("用法：提醒 每天 健身打卡 ｜ 提醒 2026-11-25 体检")
        expr, title = parts[0], " ".join(parts[1:]) or parts[0]
        today = date.today()
        data = {"title": title, "kind": "once", "due": None, "weekday": None,
                "monthday": None, "time": None, "done_count": 0, "streak": 0,
                "last_done": None, "status": "open", "created": today.isoformat()}

        m = re.match(r"^每天(?:\s*(\d{1,2}:\d{2}))?$", expr)
        if m:
            data.update(kind="daily", time=m.group(1))
        elif re.match(r"^每周([一二三四五六日天])$", expr):
            data.update(kind="weekly", weekday=WEEK_CN[expr[-1]])
        elif re.match(r"^每月(\d{1,2})号?$", expr):
            day = int(re.match(r"^每月(\d{1,2})号?$", expr).group(1))
            if not 1 <= day <= 31:
                return self.reply_text("每月几号需在 1-31 之间。")
            data.update(kind="monthly", monthday=day)
        else:
            d = parse_cn_date(expr, today)
            if d is None:
                return self.reply_text("未能识别提醒时间。支持：日期 / 每天 / 每周X / 每月N号")
            data["due"] = d.isoformat()  # 允许过去日期（登记已知逾期事项）
        rid = self.db.add_record(self.bot_id, "reminder", data)
        kind_str = {"once": "一次性", "daily": "每天", "weekly": "每周", "monthly": "每月"}[data["kind"]]
        due_str = data.get("due") or {"weekly": "每周" + ("一二三四五六日天"[data["weekday"]] if data["weekday"] is not None else "一"),
                                      "monthly": f"每月{data['monthday']}号", "daily": ""}.get(data["kind"], "")
        time_str = f" {data['time']}" if data.get("time") else ""
        return self.reply_text(f"⏰ 已创建提醒 #{rid}：{title}（{kind_str}{due_str}{time_str}）")

    def _find(self, key: str) -> dict | None:
        rows = self.db.find_records(self.bot_id, "reminder", limit=500)
        if key.isdigit():
            for r in rows:
                if r["id"] == int(key):
                    return r
        for r in rows:
            if r["data"]["title"] == key:
                return r
        hits = [r for r in rows if key and key in r["data"]["title"]]
        return hits[0] if hits else None

    # ------------------------------------------------------------ 打卡 / 顺延
    def _checkin(self, key: str):
        r = self._find(key)
        if not r:
            return self.reply_text(f"未找到提醒：{key}")
        today = date.today()
        d = r["data"]
        d["done_count"] = d.get("done_count", 0) + 1
        prev_done = d.get("last_done")
        d["last_done"] = today.isoformat()
        if d["kind"] == "once":
            d["status"] = "done"
        else:
            if prev_done == (today - timedelta(days=1)).isoformat():
                d["streak"] = d.get("streak", 0) + 1
            else:
                d["streak"] = 1
            nxt = next_occurrence(d["kind"], today, d.get("weekday"), d.get("monthday"), today)
            d["due"] = nxt.isoformat() if nxt else d.get("due")
        self.db.update_record(r["id"], d)
        if d["kind"] == "once":
            return self.reply_text(f"✅ 已完成：{d['title']}（一次性提醒结束）")
        return self.reply_text(f"✅ 打卡成功：{d['title']} 已完成 {d['done_count']} 次，连续 {d.get('streak', 1)} 天，下次 {d.get('due')}")

    def _postpone(self, arg: str):
        parts = arg.split()
        if not parts:
            return self.reply_text("用法：顺延 <id> <N天>")
        r = self._find(parts[0])
        if not r:
            return self.reply_text(f"未找到提醒：{parts[0]}")
        days = 1
        if len(parts) > 1:
            m = re.search(r"(\d+)", parts[1])
            if m:
                days = int(m.group(1))
        d = r["data"]
        base = date.fromisoformat(d["due"]) if d.get("due") else date.today()
        new_due = base + timedelta(days=days)
        d["due"] = new_due.isoformat()
        if d.get("status") == "done":
            d["status"] = "open"
        self.db.update_record(r["id"], d)
        return self.reply_text(f"⏩ 已顺延：{d['title']} → {d['due']}（+{days} 天）")

    # ------------------------------------------------------------ 清单
    def list_reminders(self) -> str:
        rows = self.db.find_records(self.bot_id, "reminder", limit=500)
        open_rows = [r for r in rows if r["data"].get("status") != "done"]
        if not open_rows:
            return "🎉 没有进行中的提醒。"
        today = date.today().isoformat()

        def sort_key(r):
            return r["data"].get("due") or "9999-99-99"

        open_rows.sort(key=sort_key)
        lines = [f"⏰ 提醒清单（{len(open_rows)} 项）："]
        for r in open_rows:
            d = r["data"]
            kind_str = {"once": "一次", "daily": "每天", "weekly": "每周", "monthly": "每月"}[d["kind"]]
            due = d.get("due")
            flag = ""
            if due:
                if due < today:
                    flag = " 🔴已逾期"
                elif due == today:
                    flag = " 🟠今天"
            streak = f" 🔥连{d['streak']}" if d.get("streak") else ""
            lines.append(f"  #{r['id']} [{kind_str}] {truncate(d['title'], 24)} → {due or '-'}{flag}{streak}")
        return "\n".join(lines)

    def scheduled_jobs(self) -> list[dict]:
        return [{"id": "wx_life_daily_digest", "desc": "每天 08:30 汇总今日到期提醒"}]

    def scheduled(self, now=None) -> list:
        today = date.today().isoformat()
        rows = self.db.find_records(self.bot_id, "reminder", limit=500)
        due_rows = [r for r in rows
                    if r["data"].get("status") != "done" and r["data"].get("due") and r["data"]["due"] <= today]
        if not due_rows:
            return [self.reply_text("☀️ 今天没有到期提醒。")]
        lines = [f"⏰ 今日到期提醒（{len(due_rows)}）："]
        for r in due_rows:
            overdue = r["data"]["due"] < today
            lines.append(f"  {'🔴逾期 ' if overdue else '· '}{r['data']['title']}（{r['data']['due']}）——回复「打卡 {r['data']['title']}」完成")
        return [self.reply_text("\n".join(lines))]
