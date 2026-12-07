"""wx-habit-coach：习惯打卡教练。

记录习惯、每日打卡、连续天数（streak）、本周完成率、断卡分析与周报。
与 wx-life-cron 的分工：life-cron 负责「到点提醒」，本模块负责「长期统计与趋势」。
"""
import re
from datetime import date, timedelta

from core.utils import truncate
from .wx_base import WxBot


def _streak(dates: list[str], today: date) -> int:
    """从今天（或昨天）往前数连续打卡天数。今天还没打卡时，允许从昨天起算。"""
    if not dates:
        return 0
    pool = set(dates)
    cursor = today if today.isoformat() in pool else today - timedelta(days=1)
    n = 0
    while cursor.isoformat() in pool:
        n += 1
        cursor -= timedelta(days=1)
    return n


def _week_start(today: date) -> date:
    return today - timedelta(days=today.weekday())


class WxHabitCoach(WxBot):
    bot_id = "wx-habit-coach"
    name = "习惯打卡教练"
    description = "习惯养成、连续打卡、周完成率、断卡提醒与周报"
    help_text = (
        "🎯 习惯教练：\n"
        "· 习惯 早起                    新建（默认每周 7 次）\n"
        "· 习惯 跑步 每周3次            设定周目标\n"
        "· 打卡 早起                    完成今日打卡\n"
        "· 习惯列表                     全部习惯与今日状态\n"
        "· 习惯 早起                    查看连击/完成率/最近记录\n"
        "· 周报                         本周完成情况汇总"
    )

    def handle(self, msg):
        raw = (msg.text or "").strip()
        # 口语归一化：把「帮我查一下XX」还原成「XX」，让下面的匹配能命中
        text = self.parse_spoken(raw)
        low = raw.lower()
        if low in ("/help", "帮助", "/start"):
            return [self.reply_text(self.help_text)]
        if text.startswith("习惯列表") or low in ("/habits", "习惯们"):
            return [self.reply_text(self._list_habits())]
        if text.startswith("打卡"):
            return [self._checkin(text[2:].strip())]
        if text.startswith("习惯 "):
            arg = text[3:].strip()
            hit = self._find(arg)
            if hit and " " not in arg:
                return [self.reply_text(self._detail(hit))]
            return [self._create(arg)]
        if text.startswith("周报") or low in ("/week", "习惯周报"):
            return [self.reply_text(self.weekly_report())]
        if low in ("/habits/all", "习惯列表全部"):
            return [self.reply_text(self._list_habits())]
        return [self.reply_text("未识别指令。\n" + self.help_text)]

    # ------------------------------------------------------------ 数据
    def _habits(self) -> list[dict]:
        return self.db.find_records(self.bot_id, "habit", limit=300)

    def _find(self, key: str) -> dict | None:
        rows = self._habits()
        if key.isdigit():
            for r in rows:
                if r["id"] == int(key):
                    return r
        for r in rows:
            if r["data"].get("name") == key:
                return r
        hits = [r for r in rows if key and key in r["data"].get("name", "")]
        return hits[0] if hits else None

    # ------------------------------------------------------------ 新建
    def _create(self, arg: str):
        parts = arg.split()
        if not parts:
            return self.reply_text("用法：习惯 早起 ｜ 习惯 跑步 每周3次")
        name = parts[0]
        target = 7
        m = re.search(r"每周\s*(\d+)\s*次", arg)
        if m:
            target = max(1, min(7, int(m.group(1))))
        exists = self._find(name)
        if exists and exists["data"].get("name") == name:
            self.db.update_record(exists["id"], {"target": target})
            return self.reply_text(f"✅ 已更新习惯「{name}」：每周目标 {target} 次")
        rid = self.db.add_record(self.bot_id, "habit", {
            "name": name, "target": target, "checkins": [],
            "created": date.today().isoformat(), "archived": False,
        })
        return self.reply_text(
            f"🎯 已创建习惯 #{rid}：{name}（每周 {target} 次）\n发「打卡 {name}」开始记录。"
        )

    # ------------------------------------------------------------ 打卡
    def _checkin(self, name: str):
        if not name:
            return self.reply_text("用法：打卡 早起")
        r = self._find(name)
        if not r:
            return self.reply_text(f"没有找到习惯「{name}」。先发「习惯 {name}」创建。")
        d = r["data"]
        today = date.today()
        tstr = today.isoformat()
        checkins = list(d.get("checkins") or [])
        if tstr in checkins:
            return self.reply_text(f"✅ 「{d['name']}」今天已经打过卡了（连续 {_streak(checkins, today)} 天）")
        checkins.append(tstr)
        checkins.sort()
        self.db.update_record(r["id"], {"checkins": checkins})
        streak = _streak(checkins, today)
        week_done = len([x for x in checkins if x >= _week_start(today).isoformat()])
        target = int(d.get("target") or 7)
        left = max(0, target - week_done)
        tail = "本周目标已达成 🎉" if left == 0 else f"本周还差 {left} 次"
        return self.reply_text(
            f"✅ 打卡成功：{d['name']}\n"
            f"   🔥 连续 {streak} 天 ｜ 本周 {week_done}/{target}（{tail}）"
        )

    # ------------------------------------------------------------ 查看
    def _list_habits(self) -> str:
        rows = [r for r in self._habits() if not r["data"].get("archived")]
        if not rows:
            return "还没有习惯。发「习惯 早起」创建第一个。"
        today = date.today()
        tstr = today.isoformat()
        lines = [f"🎯 习惯列表（{len(rows)}）："]
        for r in rows:
            d = r["data"]
            checkins = d.get("checkins") or []
            done = "✅" if tstr in checkins else "⬜"
            streak = _streak(checkins, today)
            week_done = len([x for x in checkins if x >= _week_start(today).isoformat()])
            target = int(d.get("target") or 7)
            bar = "█" * min(week_done, target) + "░" * max(0, target - week_done)
            lines.append(f"  {done} #{r['id']} {truncate(d['name'], 12)} {bar} {week_done}/{target}  🔥{streak}")
        return "\n".join(lines)

    def _detail(self, r: dict) -> str:
        d = r["data"]
        checkins = sorted(d.get("checkins") or [])
        today = date.today()
        streak = _streak(checkins, today)
        ws = _week_start(today)
        week_done = len([x for x in checkins if x >= ws.isoformat()])
        target = int(d.get("target") or 7)
        last30 = [x for x in checkins if x >= (today - timedelta(days=29)).isoformat()]
        rate = round(len(last30) / 30 * 100)
        lines = [
            f"🎯 {d['name']}（#{r['id']}）",
            f"  连续打卡：{streak} 天",
            f"  本周进度：{week_done}/{target}",
            f"  近 30 天：{len(last30)} 次（{rate}%）",
        ]
        if checkins:
            lines.append("  最近记录：" + "、".join(checkins[-5:]))
        if streak == 0 and checkins:
            gap = (today - date.fromisoformat(checkins[-1])).days
            lines.append(f"  ⚠️ 已断卡 {gap} 天，今天补上就能续上")
        return "\n".join(lines)

    # ------------------------------------------------------------ 周报
    def weekly_report(self) -> str:
        rows = [r for r in self._habits() if not r["data"].get("archived")]
        if not rows:
            return "还没有习惯，先创建几个吧。"
        today = date.today()
        ws, we = _week_start(today), today
        lines = [f"📊 习惯周报（{ws.isoformat()} ~ {we.isoformat()}）"]
        total_done = total_target = 0
        for r in rows:
            d = r["data"]
            checkins = d.get("checkins") or []
            done = len([x for x in checkins if ws.isoformat() <= x <= we.isoformat()])
            target = int(d.get("target") or 7)
            total_done += done
            total_target += target
            mark = "🎉" if done >= target else ("⚠️" if done == 0 else "·")
            lines.append(f"  {mark} {truncate(d['name'], 12)}：{done}/{target}（{round(done / target * 100)}%）")
        rate = round(total_done / total_target * 100) if total_target else 0
        lines.append(f"\n总体完成率 {rate}%（{total_done}/{total_target}）")
        if rate >= 80:
            lines.append("这周很稳，保持住。")
        elif rate >= 50:
            lines.append("过半了，挑一两个补一补就能拉满。")
        else:
            lines.append("这周偏松，下周从最容易的那个习惯开始。")
        return "\n".join(lines)

    def scheduled_jobs(self) -> list[dict]:
        return [{"id": "wx_habit_weekly", "desc": "每周日 20:00 习惯周报"}]

    def scheduled(self, now=None) -> list:
        return [self.reply_text(self.weekly_report())]
