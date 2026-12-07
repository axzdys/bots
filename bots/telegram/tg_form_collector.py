"""tg-form-collector：报名接龙。

在群里发起活动（聚餐、球局、拼单），成员回复口令报名，自动统计名额与名单。
"""
import re
from datetime import date

from core.utils import parse_cn_date, truncate
from .tg_base import TgBot


class TgFormCollector(TgBot):
    bot_id = "tg-form-collector"
    name = "报名接龙"
    description = "发起活动、群内报名、人数上限与截止时间、名单统计"
    commands = [
        ("create", "发起一个新活动"),
        ("signup", "报名参加活动"),
        ("cancel", "取消报名"),
        ("roster", "查看报名名单"),
        ("events", "进行中的活动列表"),
        ("close", "结束活动报名"),
    ]
    help_text = (
        "📋 报名接龙：\n"
        "· 发起 周五聚餐 限10人 截止11-27    创建活动\n"
        "· 报名 周五聚餐                     占一个名额\n"
        "· 取消报名 周五聚餐                 释放名额\n"
        "· 名单 周五聚餐                     查看报名名单\n"
        "· 活动列表                          进行中的活动\n"
        "· 结束 周五聚餐                     关闭报名"
    )

    def __init__(self, db, bus=None, cfg: dict | None = None):
        super().__init__(db, bus, cfg)
        self.user = "成员"  # 由 handle() 按消息发送者覆盖

    def handle(self, msg):
        text = (msg.text or "").strip()
        low = text.lower()
        self.user = getattr(msg, "user_name", "成员") or "成员"

        arg = self.cmd_arg(text, "/events")
        if arg is not None or text.startswith("活动列表"):
            return [self._events_reply()]

        arg = self.cmd_arg(text, "/signup")
        if arg is not None:
            return [self._signup(arg)]
        if text.startswith("取消报名"):
            return [self._signup(text[4:].strip(), cancel=True)]
        if text.startswith("报名"):
            return [self._signup(text[2:].strip())]

        arg = self.cmd_arg(text, "/roster")
        if arg is not None:
            return [self._roster_reply(arg)]
        if text.startswith("名单"):
            return [self._roster_reply(text[2:].strip())]

        arg = self.cmd_arg(text, "/close")
        if arg is not None:
            return [self._close(arg)]
        if text.startswith("结束"):
            return [self._close(text[2:].strip())]

        arg = self.cmd_arg(text, "/create")
        if arg is not None:
            return [self._create(arg)]
        if text.startswith("发起"):
            return [self._create(text[2:].strip())]

        if self.is_help(text):
            return [self._help_reply()]
        return [self.reply_text("未识别指令。\n" + self.help_text)]

    # ------------------------------------------------------------ 带键盘的回复
    def _help_reply(self):
        """帮助 + 命令菜单。"""
        cmds = self.set_my_commands()
        menu = "  ".join(f"/{c['command']}" for c in cmds) if cmds else "（无）"
        kb = self.kb()
        kb.row("📋 进行中的活动", {"action": "events"})
        return self.reply_kb(f"{self.help_text}\n\n命令菜单：{menu}", kb)

    def _events_reply(self):
        """活动列表：每个活动挂「报名 / 名单」按钮，群里点一下即可参与。"""
        rows = self._events()
        if not rows:
            kb = self.kb()
            kb.row("➕ 发起活动", {"action": "create"}, style="primary")
            return self.reply_kb("当前没有进行中的活动。发「发起 周五聚餐 限10人」开始。", kb)
        lines = [f"📋 进行中的活动（{len(rows)}）："]
        kb = self.kb()
        for r in rows:
            d = r["data"]
            n = len(self._signups(d["name"]))
            limit = f"/{d['limit']}" if d.get("limit") else ""
            dl = f" 截止 {d['deadline']}" if d.get("deadline") else ""
            lines.append(f"  · {truncate(d['name'], 18)}：{n}{limit} 人{dl}")
            # 按钮的 callback_data 长度受限，活动名只取前 12 字并用序号索引
            kb.row(f"➕ 报名 {truncate(d['name'], 12)}", {"action": "signup", "id": str(r["id"])},
                   f"📋 名单 {truncate(d['name'], 12)}", {"action": "roster", "id": str(r["id"])})
        kb.row("➕ 发起新活动", {"action": "create"}, style="primary")
        return self.reply_kb("\n".join(lines), kb)

    def _roster_reply(self, name: str):
        """报名名单：附带取消按钮。"""
        ev = self._find_event(name) if name else None
        if not ev:
            return self.reply_text(f"没有找到活动「{name}」。")
        d = ev["data"]
        rows = sorted(self._signups(d["name"]), key=lambda r: r["id"])
        limit = d.get("limit")
        head = f"📋 {d['name']}（{len(rows)}" + (f"/{limit}" if limit else "") + " 人）"
        lines = [head]
        if d.get("deadline"):
            lines.append(f"   截止 {d['deadline']}")
        if not rows:
            lines.append("   还没有人报名。")
        for i, r in enumerate(rows, 1):
            lines.append(f"   {i}. {r['data']['user']}（{r['data'].get('time', '-')}）")
        if limit and len(rows) >= int(limit):
            lines.append("   ⚠️ 名额已满")
        kb = self.kb()
        if any(r["data"].get("user") == self.user for r in rows):
            kb.row("✖️ 取消我的报名", {"action": "cancel", "id": str(ev["id"])}, style="danger")
        else:
            kb.row("➕ 我要报名", {"action": "signup", "id": str(ev["id"])}, style="primary")
        kb.row("📋 全部活动", {"action": "events"})
        return self.reply_kb("\n".join(lines), kb)

    # ------------------------------------------------------------ 卡片回调
    def handle_callback(self, cb: dict, user_name: str = "用户"):
        """内联键盘回调。"""
        action = cb.get("action") or ""
        args = cb.get("args") or []
        self.user = user_name or "成员"
        rid = args[0] if args else ""
        if action == "events":
            return [self._events_reply()]
        if action == "roster":
            ev = self._by_id(rid)
            return [self._roster_reply(ev["data"]["name"] if ev else "")]
        if action == "signup":
            ev = self._by_id(rid)
            if not ev:
                return [self.reply_text("活动不存在或已结束。")]
            # 报名后直接返回刷新后的名单——Telegram 里点完按钮就该看到最新状态
            out = self._signup(ev["data"]["name"])
            name = ev["data"]["name"]
            return [out, self._roster_reply(name)]
        if action == "cancel":
            ev = self._by_id(rid)
            if not ev:
                return [self.reply_text("活动不存在或已结束。")]
            out = self._signup(ev["data"]["name"], cancel=True)
            return [out, self._roster_reply(ev["data"]["name"])]
        if action == "create":
            return [self.reply_text("请发送：发起 活动名 限10人 截止12-31")]
        return [self.reply_text("未知操作。")]

    def _by_id(self, rid: str):
        """按记录 ID 找活动（内联按钮回调用）。"""
        if not rid.isdigit():
            return None
        for r in self._events():
            if r["id"] == int(rid):
                return r
        return None

    # ------------------------------------------------------------ 数据
    def _events(self) -> list[dict]:
        return self.db.find_records(self.bot_id, "event", limit=200)

    def _signups(self, event: str | None = None) -> list[dict]:
        rows = self.db.find_records(self.bot_id, "signup", limit=2000)
        if event is not None:
            rows = [r for r in rows if r["data"].get("event") == event]
        return rows

    def _find_event(self, name: str) -> dict | None:
        rows = self._events()
        if name.isdigit():
            for r in rows:
                if r["id"] == int(name):
                    return r
        for r in rows:
            if r["data"].get("name") == name:
                return r
        hits = [r for r in rows if name and name in r["data"].get("name", "")]
        return hits[0] if hits else None

    # ------------------------------------------------------------ 创建
    def _create(self, arg: str):
        parts = arg.split()
        if not parts:
            return self.reply_text("用法：发起 周五聚餐 限10人 截止11-27")
        name = parts[0]
        rest = " ".join(parts[1:])
        lm = re.search(r"限\s*(\d+)\s*人", rest)
        limit = int(lm.group(1)) if lm else None
        dm = re.search(r"截止\s*(\S+)", rest)
        deadline = None
        if dm:
            d = parse_cn_date(dm.group(1), date.today())
            deadline = d.isoformat() if d else None
        if not lm and not dm:
            # 名字可能带空格，允许「发起 周五 聚餐」这种，取到关键词为止
            name = arg
        exists = [r for r in self._events() if r["data"].get("name") == name and r["data"].get("status") == "open"]
        if exists:
            return self.reply_text(f"活动「{name}」已经在进行中了。")
        rid = self.db.add_record(self.bot_id, "event", {
            "name": name, "limit": limit, "deadline": deadline,
            "status": "open", "created": date.today().isoformat(),
        })
        cond = []
        if limit:
            cond.append(f"限 {limit} 人")
        if deadline:
            cond.append(f"截止 {deadline}")
        cond_str = "｜".join(cond) if cond else "不限人数、不设截止"
        # 发起后直接给出报名入口按钮——Telegram 里点一下就能报名，
        # 比让用户再手打「报名 活动名」自然得多
        kb = self.kb()
        kb.row("➕ 我要报名", {"action": "signup", "id": str(rid)}, style="primary")
        kb.row("📋 查看名单", {"action": "roster", "id": str(rid)})
        kb.row("📋 全部活动", {"action": "events"})
        return self.reply_kb(
            f"📋 已发起活动 #{rid}：{name}（{cond_str}）\n"
            f"   点下方按钮报名，或回复：报名 {name}",
            kb,
        )

    # ------------------------------------------------------------ 报名
    def _signup(self, name: str, cancel: bool = False):
        if not name:
            return self.reply_text("用法：报名 周五聚餐")
        ev = self._find_event(name)
        if not ev:
            return self.reply_text(f"没有找到活动「{name}」。")
        real = ev["data"]["name"]
        mine = [r for r in self._signups(real) if r["data"].get("user") == self.user]
        if cancel:
            if not mine:
                return self.reply_text(f"你没有报名「{real}」。")
            self.db.delete_record(mine[0]["id"])
            left = len(self._signups(real))
            return self.reply_text(f"✅ 已取消报名：{real}（当前 {left} 人）")
        d = ev["data"]
        if d.get("status") != "open":
            return self.reply_text(f"「{real}」报名已结束。")
        if d.get("deadline") and d["deadline"] < date.today().isoformat():
            return self.reply_text(f"「{real}」已于 {d['deadline']} 截止。")
        if mine:
            return self.reply_text(f"你已经报名过「{real}」了。回复「取消报名 {real}」可释放名额。")
        current = self._signups(real)
        if d.get("limit") and len(current) >= int(d["limit"]):
            return self.reply_text(f"「{real}」名额已满（{len(current)}/{d['limit']}）。")
        self.db.add_record(self.bot_id, "signup", {
            "event": real, "user": self.user, "time": date.today().isoformat(),
        })
        n = len(current) + 1
        limit = d.get("limit")
        tail = f"（{n}/{limit}）" if limit else f"（当前 {n} 人）"
        return self.reply_text(f"✅ 报名成功：{self.user} → {real}{tail}")

    # ------------------------------------------------------------ 查看
    def _roster(self, name: str) -> str:
        ev = self._find_event(name) if name else None
        if not ev:
            return self.reply_text(f"没有找到活动「{name}」。")
        d = ev["data"]
        rows = sorted(self._signups(d["name"]), key=lambda r: r["id"])
        limit = d.get("limit")
        head = f"📋 {d['name']}（{len(rows)}" + (f"/{limit}" if limit else "") + " 人）"
        lines = [head]
        if d.get("deadline"):
            lines.append(f"   截止 {d['deadline']}")
        if not rows:
            lines.append("   还没有人报名。")
        for i, r in enumerate(rows, 1):
            lines.append(f"   {i}. {r['data']['user']}（{r['data'].get('time', '-')}）")
        if limit and len(rows) >= int(limit):
            lines.append("   ⚠️ 名额已满")
        return "\n".join(lines)

    def _list_events(self) -> str:
        rows = [r for r in self._events() if r["data"].get("status") == "open"]
        if not rows:
            return "当前没有进行中的活动。发「发起 周五聚餐 限10人」开始。"
        lines = [f"📋 进行中的活动（{len(rows)}）："]
        for r in rows:
            d = r["data"]
            n = len(self._signups(d["name"]))
            limit = f"/{d['limit']}" if d.get("limit") else ""
            dl = f" 截止 {d['deadline']}" if d.get("deadline") else ""
            lines.append(f"  · {truncate(d['name'], 18)}：{n}{limit} 人{dl}")
        return "\n".join(lines)

    def _close(self, name: str):
        ev = self._find_event(name)
        if not ev:
            return self.reply_text(f"没有找到活动「{name}」。")
        self.db.update_record(ev["id"], {"status": "closed"})
        n = len(self._signups(ev["data"]["name"]))
        return self.reply_text(f"✅ 已结束「{ev['data']['name']}」，最终 {n} 人报名。")
