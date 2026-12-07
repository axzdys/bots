"""wx-work-copilot：工作待办提取、状态变更与早晚工作简报。"""
import re
from datetime import date, timedelta

from core.utils import extract_priority, is_water_post, parse_cn_date, truncate
from .wx_base import WxBot

ACTION_VERB_RE = re.compile(
    r"(完成|提交|发送|发出|回复|跟进|上线|部署|发布|确认|整理|检查|评审|review|发版|准备|采购|预约|报名|联系|审批|同步|写|修复|更新|参加|开会)", re.I
)
TODO_HINT_RE = re.compile(r"(待办|需要|记得|别忘|务必|麻烦|请|帮忙|todo|task)", re.I)


class WxWorkCopilot(WxBot):
    bot_id = "wx-work-copilot"
    name = "工作待办管家"
    description = "从聊天文本提取待办/截止/优先级，早晚简报"
    help_text = (
        "📋 工作待办管家：直接粘贴聊天记录自动提取待办（识别截止时间与优先级）。\n"
        "· 待办列表            查看未完成待办\n"
        "· 完成 <id> | 取消 <id>\n"
        "· 简报 早 | 简报 晚    生成工作简报\n"
        "· 清空已完成          清理已完成记录"
    )

    # ------------------------------------------------------------ 提取
    def extract_todos(self, text: str, source: str = "聊天记录") -> list[dict]:
        todos = []
        for line in (text or "").splitlines():
            line = line.strip().lstrip("-•* ").strip()
            # 剥离「发送者: 」前缀，让待办文本更干净
            m = re.match(r"^[^:：]{1,20}[:：]\s*(.+)$", line)
            if m and m.group(1).strip():
                line = m.group(1).strip()
            if not line or is_water_post(line):
                continue
            due = parse_cn_date(line)
            priority = extract_priority(line)
            has_action = bool(ACTION_VERB_RE.search(line))
            has_hint = bool(TODO_HINT_RE.search(line))
            if not (due or priority or has_action or has_hint):
                continue
            if len(line) < 4:
                continue
            todos.append({
                "text": truncate(line, 80),
                "due": due.isoformat() if due else None,
                "priority": priority or "P2",
                "status": "open",
                "source": source,
            })
        return todos

    # ------------------------------------------------------------ 指令
    def handle(self, msg):
        raw = (msg.text or "").strip()
        # 口语归一化：把「帮我查一下XX」还原成「XX」，让下面的匹配能命中
        text = self.parse_spoken(raw)
        low = raw.lower()
        if low in ("/help", "帮助", "/start"):
            return [self.reply_text(self.help_text)]
        if low.startswith("/todo") or text.startswith("待办列表"):
            return [self.reply_text(self.list_todos())]
        if text.startswith("完成") or low.startswith("done"):
            return [self._set_status(text, "done")]
        if text.startswith("取消"):
            return [self._set_status(text, "cancelled")]
        if text.startswith("简报") or low.startswith("/brief"):
            which = "晚" if "晚" in text else "早"
            return [self.reply_text(self.brief(which))]
        if text.startswith("清空已完成"):
            n = 0
            for r in self.db.find_records(self.bot_id, "todo", filters={"status": "done"}, limit=500):
                self.db.delete_record(r["id"])
                n += 1
            return [self.reply_text(f"🗑️ 已清理 {n} 条已完成待办。")]
        # 其余输入 => 提取待办
        todos = self.extract_todos(text, source=msg.user_name)
        if not todos:
            return [self.reply_text("未从文本中识别出待办事项（需包含动作/截止时间/优先级）。")]
        for t in todos:
            self.db.add_record(self.bot_id, "todo", t)
        return [self.reply_text(self._fmt_extracted(todos))]

    def _fmt_extracted(self, todos: list[dict]) -> str:
        lines = [f"✅ 已提取 {len(todos)} 条待办："]
        for t in todos:
            due_str = f" ⏰{t['due']}" if t["due"] else ""
            prio = {"P0": "🔴P0", "P1": "🟠P1", "P2": "⚪P2"}.get(t["priority"], "")
            lines.append(f"  {prio} {t['text']}{due_str}")
        lines.append("发送「待办列表」查看全部；「简报 早」生成简报。")
        return "\n".join(lines)

    def _open_todos(self) -> list[dict]:
        return self.db.find_records(self.bot_id, "todo", limit=500)

    def list_todos(self) -> str:
        rows = self._open_todos()
        open_rows = [r for r in rows if r["data"]["status"] == "open"]
        if not open_rows:
            return "🎉 当前没有未完成待办。"
        today = date.today().isoformat()

        def sort_key(r):
            d = r["data"].get("due") or "9999-12-31"
            return (d, r["data"].get("priority", "P2"))

        open_rows.sort(key=sort_key)
        lines = [f"📋 未完成待办 {len(open_rows)} 条："]
        for r in open_rows:
            t = r["data"]
            due = t.get("due")
            due_str = ""
            if due:
                if due < today:
                    due_str = f" ⏰{due}（已逾期）"
                elif due == today:
                    due_str = f" ⏰{due}（今天）"
                else:
                    due_str = f" ⏰{due}"
            prio = {"P0": "🔴", "P1": "🟠", "P2": "⚪"}.get(t.get("priority", ""), "")
            lines.append(f"  #{r['id']} {prio} {t['text']}{due_str}")
        return "\n".join(lines)

    def _set_status(self, text: str, status: str):
        import re as _re

        m = _re.search(r"(\d+)", text)
        if not m:
            return self.reply_text(f"用法：{'完成' if status == 'done' else '取消'} <id>")
        rid = int(m.group(1))
        rows = {r["id"]: r for r in self._open_todos()}
        if rid not in rows:
            return self.reply_text(f"待办 #{rid} 不存在。")
        patch = {"status": status}
        if status == "done":
            patch["done_at"] = date.today().isoformat()
        self.db.update_record(rid, patch)
        label = "✅ 已完成" if status == "done" else "🚫 已取消"
        return self.reply_text(f"{label}：{rows[rid]['data']['text']}")

    # ------------------------------------------------------------ 简报
    def brief(self, which: str = "早") -> str:
        today = date.today()
        rows = self._open_todos()
        open_rows = [r["data"] | {"id": r["id"]} for r in rows if r["data"]["status"] == "open"]
        done_today = [r["data"] | {"id": r["id"]} for r in rows
                      if r["data"]["status"] == "done" and r["data"].get("done_at") == today.isoformat()]
        overdue = [t for t in open_rows if t.get("due") and t["due"] < today.isoformat()]
        due_today = [t for t in open_rows if t.get("due") == today.isoformat()]
        tomorrow = (today + timedelta(days=1)).isoformat()
        due_tomorrow = [t for t in open_rows if t.get("due") == tomorrow]
        p0 = [t for t in open_rows if t.get("priority") == "P0" and not t.get("due")]

        lines = ["🌅 早间工作简报" if which == "早" else "🌆 晚间工作简报"]
        if which == "早":
            lines.append(f"—— 今日待办（{len(due_today)}）——")
            lines += [f"  ⏰ {t['text']}" for t in due_today] or ["  （无）"]
            if overdue:
                lines.append(f"—— 逾期（{len(overdue)}）——")
                lines += [f"  🔴 {t['text']}（{t['due']}）" for t in overdue]
            if p0:
                lines.append("—— 高优先级 ——")
                lines += [f"  🔴P0 {t['text']}" for t in p0[:5]]
            lines.append(f"剩余未完成：{len(open_rows)} 条，加油！")
        else:
            lines.append(f"—— 今日完成（{len(done_today)}）——")
            lines += [f"  ✅ {t['text']}" for t in done_today] or ["  （今天暂无完成记录）"]
            lines.append(f"—— 明日待办（{len(due_tomorrow)}）——")
            lines += [f"  ⏰ {t['text']}" for t in due_tomorrow] or ["  （无）"]
            lines.append(f"未完成存量：{len(open_rows)} 条")
        return "\n".join(lines)

    def scheduled_jobs(self) -> list[dict]:
        return [
            {"id": "wx_morning_brief", "desc": "每天 09:00 早间工作简报"},
            {"id": "wx_evening_brief", "desc": "每天 18:00 晚间工作简报"},
        ]

    def scheduled(self, now=None) -> list:
        return [self.reply_text(self.brief("早"))]
