"""feishu-oncall-roster：值班排班。

按周轮换的值班表：设定成员顺序后，按「本周一」为起点自动推算每周值班人。
支持今日/下周查询、未来四周预览、两人换班。
"""
from datetime import date, timedelta

from core.bus import BaseBot

from .cards import CardBuilder

ROSTER_TYPE = "roster"
WEEK_CN = "一二三四五六日"


def week_start(today: date) -> date:
    return today - timedelta(days=today.weekday())


def parse_members(arg: str) -> list[str]:
    raw = arg.replace("，", ",").replace("、", ",").replace(" ", ",")
    return [x.strip() for x in raw.split(",") if x.strip()]


class FeishuOncallRoster(BaseBot):
    bot_id = "feishu-oncall-roster"
    name = "值班排班"
    platform = "feishu"
    description = "按周轮换的值班表、今日/下周查询与换班"
    help_text = (
        "🗓 值班排班：\n"
        "· 排班 张三,李四,王五        设定轮值成员（从本周一开始按周轮换）\n"
        "· 今日值班                   今天谁值班\n"
        "· 下周值班                   下周谁值班\n"
        "· 排班表                     未来 4 周安排\n"
        "· 换班 张三 李四             互换两人在轮值序列中的位置"
    )

    def handle(self, msg):
        text = (msg.text or "").strip()
        low = text.lower()
        if low in ("/help", "帮助", "/start"):
            return [self.reply_text(self.help_text)]
        if text.startswith("排班表") or low in ("/roster",):
            return [self.reply_card(self._table_card(), text="值班表")]
        if text.startswith("今日值班") or text.startswith("今天谁值班"):
            return [self.reply_text(self._today())]
        if text.startswith("下周值班") or text.startswith("下周谁值班"):
            return [self.reply_text(self._next_week())]
        if text.startswith("换班"):
            return [self._swap(text[2:].strip())]
        if text.startswith("排班"):
            return [self._set(text[2:].strip())]
        return [self.reply_text("未识别指令。\n" + self.help_text)]

    # ------------------------------------------------------------ 数据
    def _get(self) -> dict | None:
        rows = self.db.find_records(self.bot_id, ROSTER_TYPE, limit=1)
        return rows[0] if rows else None

    def _set(self, arg: str):
        members = parse_members(arg)
        if len(members) < 2:
            return self.reply_text("至少要两个人，例如：排班 张三,李四,王五")
        start = week_start(date.today()).isoformat()
        cur = self._get()
        data = {"members": members, "start": start, "created": date.today().isoformat()}
        if cur:
            self.db.update_record(cur["id"], data)
            action = "已更新"
        else:
            self.db.add_record(self.bot_id, ROSTER_TYPE, data)
            action = "已设置"
        return self.reply_text(
            f"🗓 {action}值班表（{len(members)} 人，按周轮换）：\n"
            f"   {' → '.join(members)} → (循环)\n"
            f"   本周值班：{members[0]}（起始 {start}）"
        )

    def _member_for(self, week_index: int) -> str | None:
        cur = self._get()
        if not cur:
            return None
        members = cur["data"].get("members") or []
        if not members:
            return None
        return members[week_index % len(members)]

    def _week_index(self, d: date) -> int:
        cur = self._get()
        if not cur:
            return 0
        start = date.fromisoformat(cur["data"]["start"])
        return (week_start(d) - start).days // 7

    # ------------------------------------------------------------ 查询
    def _today(self) -> str:
        if not self._get():
            return "还没排班。发「排班 张三,李四,王五」设定。"
        who = self._member_for(self._week_index(date.today()))
        ws = week_start(date.today())
        return (f"🗓 本周值班：{who}\n"
                f"   （{ws.isoformat()} ~ {(ws + timedelta(days=6)).isoformat()}）")

    def _next_week(self) -> str:
        if not self._get():
            return "还没排班。发「排班 张三,李四,王五」设定。"
        nxt = week_start(date.today()) + timedelta(days=7)
        who = self._member_for(self._week_index(nxt))
        return f"🗓 下周值班：{who}（{nxt.isoformat()} 起）"

    def _table_card(self) -> dict:
        cur = self._get()
        if not cur:
            cb = CardBuilder("🗓 值班排班", "grey")
            cb.markdown("还没有排班。")
            cb.markdown("用「排班 张三,李四,王五」设定轮值顺序。")
            return cb.build()
        members = cur["data"].get("members") or []
        today_idx = self._week_index(date.today())
        cb = CardBuilder("🗓 值班排班", "blue")
        cb.fields([
            ("本周值班", f"**{self._member_for(today_idx)}**"),
            ("下周值班", f"**{self._member_for(today_idx + 1)}**"),
        ], columns=2)
        cb.divider()
        base = week_start(date.today())
        rows = []
        for i in range(4):
            ws = base + timedelta(days=7 * i)
            we = ws + timedelta(days=6)
            rows.append([
                f"{ws.isoformat()} ~ {we.isoformat()}",
                self._member_for(today_idx + i),
                "本周" if i == 0 else ("下周" if i == 1 else ""),
            ])
        cb.table(["日期", "值班人", "备注"], rows, aligns=["left", "left", "center"])
        cb.markdown("**轮值顺序**\n" + " → ".join(members) + " → (循环)")
        cb.note("换班用「换班 张三 李四」；每周一 09:00 自动推送本周值班")
        return cb.build()

    def _table(self) -> str:
        cur = self._get()
        if not cur:
            return "还没排班。发「排班 张三,李四,王五」设定。"
        members = cur["data"].get("members") or []
        lines = [f"🗓 值班表（{' → '.join(members)}）", ""]
        base = week_start(date.today())
        today_idx = self._week_index(date.today())
        for i in range(4):
            ws = base + timedelta(days=7 * i)
            we = ws + timedelta(days=6)
            who = self._member_for(today_idx + i)
            mark = " ← 本周" if i == 0 else ""
            lines.append(f"  {ws.isoformat()} ~ {we.isoformat()}  {who}{mark}")
        lines.append("")
        lines.append("换班用：换班 张三 李四")
        return "\n".join(lines)

    def _swap(self, arg: str):
        parts = arg.split()
        if len(parts) < 2:
            return self.reply_text("用法：换班 张三 李四")
        cur = self._get()
        if not cur:
            return self.reply_text("还没排班。")
        a, b = parts[0], parts[1]
        members = list(cur["data"].get("members") or [])
        if a not in members or b not in members:
            return self.reply_text(f"值班表里没有「{a if a not in members else b}」。")
        ia, ib = members.index(a), members.index(b)
        members[ia], members[ib] = members[ib], members[ia]
        self.db.update_record(cur["id"], {"members": members})
        return self.reply_text(
            f"✅ 已换班：{a} ↔ {b}\n   新的轮值顺序：{' → '.join(members)}"
        )

    def scheduled_jobs(self) -> list[dict]:
        return [{"id": "feishu_oncall_weekly", "desc": "每周一 09:00 推送本周值班"}]

    def scheduled(self, now=None) -> list:
        if not self._get():
            return []
        return [self.reply_text(self._today() + "\n" + self._next_week())]
