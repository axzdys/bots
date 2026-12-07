"""wx-social-crm：好友档案（生日/喜好/借还/约饭备忘）与临期主动提醒。"""
import re
from datetime import date, timedelta

from core.utils import parse_cn_date, truncate
from .wx_base import WxBot


def next_birthday(mmdd: str, today: date) -> tuple[date | None, int]:
    """生日(MM-DD 或 YYYY-MM-DD) -> (今年/明年生日日, 距今天数)。"""
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})$", mmdd) or re.match(r"^(\d{2})-(\d{2})$", mmdd)
    if not m:
        return None, 9999
    groups = m.groups()
    if len(groups) == 3:
        month, day = int(groups[1]), int(groups[2])
    else:
        month, day = int(groups[0]), int(groups[1])
    try:
        d = date(today.year, month, day)
    except ValueError:
        return None, 9999
    if d < today:
        try:
            d = date(today.year + 1, month, day)
        except ValueError:
            d = date(today.year + 1, month, 28)
    return d, (d - today).days


class WxSocialCrm(WxBot):
    bot_id = "wx-social-crm"
    name = "好友关系管家"
    description = "好友档案、生日喜好、借还往来、约饭备忘与临期提醒"
    help_text = (
        "👥 好友管家：\n"
        "· 好友添加 张三 生日05-20 喜好=咖啡,摄影 备注=大学室友\n"
        "· 好友 张三          查看好友档案\n"
        "· 好友列表          全部好友\n"
        "· 借出 张三 《深入理解计算机系统》 [期限30天]\n"
        "· 归还 张三 <物品>\n"
        "· 备忘 约饭 张三 下周五\n"
        "· 提醒              临期生日/逾期借还/近期备忘"
    )

    def handle(self, msg):
        raw = (msg.text or "").strip()
        # 口语归一化：把「帮我查一下XX」还原成「XX」，让下面的匹配能命中
        text = self.parse_spoken(raw)
        low = raw.lower()
        if low in ("/help", "帮助", "/start"):
            return [self.reply_text(self.help_text)]
        if text.startswith("好友添加") or text.startswith("添加好友"):
            return [self._add_friend(text[4:].strip())]
        if text.startswith("好友列表"):
            return [self.reply_text(self._list_friends())]
        if text.startswith("好友 "):
            return [self.reply_text(self._friend_profile(text[3:].strip()))]
        if text.startswith("借出"):
            return [self._borrow(text[2:].strip())]
        if text.startswith("归还"):
            return [self._giveback(text[2:].strip())]
        if text.startswith("备忘"):
            return [self._memo(text[2:].strip())]
        if text.startswith("提醒"):
            return [self.reply_text(self.reminders())]
        return [self.reply_text("未识别指令。\n" + self.help_text)]

    # ------------------------------------------------------------ 档案
    def _add_friend(self, arg: str):
        parts = arg.split()
        if not parts:
            return self.reply_text("用法：好友添加 张三 生日05-20 喜好=咖啡,摄影 备注=大学室友")
        name = parts[0]
        birthday, likes, note = None, [], ""
        for token in parts[1:]:
            if token.startswith(("喜好=", "爱好=")):
                likes = [x.strip() for x in re.split(r"[,，、]", token.split("=", 1)[1]) if x.strip()]
            elif token.startswith("备注="):
                note = token.split("=", 1)[1]
            elif token.startswith("生日"):
                birthday = token[2:].lstrip("=") or None
            else:
                m = re.match(r"^生日(\d{1,2}-\d{1,2}|\d{4}-\d{2}-\d{2})$", token)
                if m:
                    birthday = m.group(1)
        exists = [r for r in self._friends() if r["data"]["name"] == name]
        data = {"name": name, "birthday": birthday, "likes": likes, "note": note}
        if exists:
            self.db.update_record(exists[0]["id"], data)
            rid = exists[0]["id"]
            action = "已更新"
        else:
            rid = self.db.add_record(self.bot_id, "friend", data)
            action = "已添加"
        like_str = "、".join(likes) if likes else "-"
        b_str = birthday or "-"
        return self.reply_text(f"✅ {action}好友档案：{name}（生日 {b_str} ｜ 喜好 {like_str} ｜ 备注 {note or '-'}）档案 #{rid}")

    def _friends(self) -> list[dict]:
        return self.db.find_records(self.bot_id, "friend", limit=500)

    def _find_friend(self, name: str) -> dict | None:
        for r in self._friends():
            if r["data"]["name"] == name:
                return r
        return None

    def _list_friends(self) -> str:
        rows = self._friends()
        if not rows:
            return "暂无好友档案。用「好友添加 张三 生日05-20」创建。"
        today = date.today()
        lines = [f"👥 好友档案（{len(rows)}）："]
        for r in rows:
            f = r["data"]
            _, bdays = next_birthday(f.get("birthday") or "", today)
            b_str = f"🎂{f['birthday']}({bdays}天)" if f.get("birthday") and bdays < 9999 else "-"
            lines.append(f"  #{r['id']} {f['name']} {b_str} 喜好:{('、'.join(f['likes']) or '-')}")
        return "\n".join(lines)

    def _friend_profile(self, name: str) -> str:
        fr = self._find_friend(name)
        if not fr:
            return f"未找到好友「{name}」档案。"
        f = fr["data"]
        today = date.today()
        lines = [f"👥 {name} 的档案（#{fr['id']}）"]
        if f.get("birthday"):
            d, n = next_birthday(f["birthday"], today)
            lines.append(f"  🎂 生日：{f['birthday']}（下次 {d}，还有 {n} 天）")
        lines.append(f"  ❤️ 喜好：{'、'.join(f.get('likes') or []) or '-'}")
        if f.get("note"):
            lines.append(f"  📝 备注：{f['note']}")
        borrows = [r for r in self._borrows() if r["data"]["friend"] == name]
        if borrows:
            lines.append("  📚 借还记录：")
            for b in borrows:
                status = "✅已还" if b["data"].get("returned") else f"⏳外借中（{b['data'].get('due', '-')} 到期）"
                lines.append(f"    · {b['data']['item']}（{b['data']['date_out']} 借出，{status}）")
        memos = [r for r in self._memos() if r["data"].get("friend") == name]
        for mrec in memos:
            t = mrec["data"]
            lines.append(f"  📌 备忘：{t['title']}（{t.get('due', '-')}）")
        return "\n".join(lines)

    # ------------------------------------------------------------ 借还
    def _borrows(self) -> list[dict]:
        return self.db.find_records(self.bot_id, "borrow", limit=500)

    def _borrow(self, arg: str):
        parts = arg.split()
        if len(parts) < 2:
            return self.reply_text("用法：借出 张三 <物品> [期限30天]")
        name, item = parts[0], " ".join(parts[1:])
        due = None
        m = re.search(r"期限(\d+)天", item)
        if m:
            due = (date.today() + timedelta(days=int(m.group(1)))).isoformat()
            item = re.sub(r"\s*期限\d+天\s*", " ", item).strip()
        rid = self.db.add_record(self.bot_id, "borrow", {
            "friend": name, "item": item, "date_out": date.today().isoformat(),
            "due": due, "returned": False,
        })
        return self.reply_text(f"📚 已登记借出：{item} → {name}（{due or '未设期限'}到期）记录 #{rid}")

    def _giveback(self, arg: str):
        parts = arg.split()
        if len(parts) < 2:
            return self.reply_text("用法：归还 张三 <物品>")
        name, item = parts[0], " ".join(parts[1:])
        for r in self._borrows():
            d = r["data"]
            if d["friend"] == name and not d.get("returned") and (item in d["item"] or d["item"] in item):
                self.db.update_record(r["id"], {"returned": True, "date_back": date.today().isoformat()})
                return self.reply_text(f"✅ 已登记归还：{d['item']} ← {name}")
        return self.reply_text(f"未找到 {name} 的外借记录「{item}」。")

    # ------------------------------------------------------------ 备忘
    def _memos(self) -> list[dict]:
        return self.db.find_records(self.bot_id, "memo", limit=500)

    def _memo(self, arg: str):
        parts = arg.split()
        if len(parts) < 2:
            return self.reply_text("用法：备忘 约饭 张三 下周五")
        title = parts[0]
        friend = parts[1] if len(parts) > 1 else ""
        due = parse_cn_date(arg)
        rid = self.db.add_record(self.bot_id, "memo", {
            "title": title, "friend": friend, "due": due.isoformat() if due else None, "done": False,
        })
        return self.reply_text(f"📌 已登记备忘：{title}（{friend} {due or '未定日期'}）记录 #{rid}")

    # ------------------------------------------------------------ 提醒
    def reminders(self) -> str:
        today = date.today()
        lines = ["🔔 临期提醒："]
        n = 0
        # 生日（14 天内）
        for r in self._friends():
            f = r["data"]
            if f.get("birthday"):
                d, n_days = next_birthday(f["birthday"], today)
                if n_days <= 14:
                    lines.append(f"  🎂 {f['name']} 的生日还有 {n_days} 天（{d}）——可以准备礼物啦")
                    n += 1
        # 逾期借还
        for r in self._borrows():
            d = r["data"]
            if not d.get("returned") and d.get("due") and d["due"] < today.isoformat():
                lines.append(f"  📚 {d['friend']} 借的《{truncate(d['item'], 30)}》已于 {d['due']} 到期未还")
                n += 1
        # 近期备忘（7 天内）
        for r in self._memos():
            t = r["data"]
            if not t.get("done") and t.get("due"):
                delta = (date.fromisoformat(t["due"]) - today).days
                if -1 <= delta <= 7:
                    when = "今天" if delta == 0 else f"{delta} 天后"
                    lines.append(f"  📌 备忘：{t['title']}（{t['friend']}）{when}（{t['due']}）")
                    n += 1
        if n == 0:
            lines.append("  ✅ 近期无生日/逾期借还/备忘提醒。")
        return "\n".join(lines)

    def scheduled_jobs(self) -> list[dict]:
        return [{"id": "wx_crm_daily_reminder", "desc": "每天 10:00 检查临期生日/逾期借还/备忘"}]

    def scheduled(self, now=None) -> list:
        return [self.reply_text(self.reminders())]
