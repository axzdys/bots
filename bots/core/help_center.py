"""core-help-center：帮助中心。

把所有机器人的能力汇总到一处：按平台分组列出、按关键词检索、按机器人查看完整指令。
这是「一个机器人承载全部功能」的门面——用户只需要记住「帮助」两个字。
"""
from core.bus import BaseBot

PLATFORM_LABEL = {
    "wechat": ("💬", "微信"),
    "telegram": ("✈️", "Telegram"),
    "feishu": ("🐦", "飞书"),
    "core": ("🧩", "通用"),
}


class CoreHelpCenter(BaseBot):
    bot_id = "core-help-center"
    name = "帮助中心"
    platform = "core"
    description = "汇总全部机器人能力，按平台浏览、按关键词检索"
    help_text = (
        "🧭 帮助中心：\n"
        "· 帮助                     按平台列出全部能力\n"
        "· 帮助 <关键词>            搜索相关机器人（如「帮助 记账」）\n"
        "· 帮助 <机器人ID>          查看某个机器人的完整指令\n"
        "· 功能清单                 精简能力清单（一行一个）"
    )

    def handle(self, msg):
        text = (msg.text or "").strip()
        low = text.lower()
        if low in ("/help", "帮助", "/start", "能做什么", "有什么功能"):
            return [self.reply_text(self.overview())]
        if text.startswith("功能清单") or low in ("/features",):
            return [self.reply_text(self._compact())]
        if text.startswith("帮助"):
            arg = text[2:].strip()
            if not arg:
                return [self.reply_text(self.overview())]
            return [self.reply_text(self._lookup(arg))]
        return [self.reply_text("未识别指令。\n" + self.help_text)]

    # ------------------------------------------------------------ 汇总
    def _bots(self) -> list:
        bus = getattr(self, "bus", None)
        if not bus:
            return [self]
        return list(bus.bots.values())

    def _group(self) -> dict[str, list]:
        groups: dict[str, list] = {}
        for b in self._bots():
            groups.setdefault(getattr(b, "platform", "core"), []).append(b)
        for items in groups.values():
            items.sort(key=lambda x: x.name)
        return groups

    def overview(self) -> str:
        groups = self._group()
        total = sum(len(v) for v in groups.values())
        lines = [f"🧭 能力总览（共 {total} 个机器人）", ""]
        for pf in ("wechat", "telegram", "feishu", "core"):
            items = groups.get(pf) or []
            if not items:
                continue
            icon, label = PLATFORM_LABEL.get(pf, ("·", pf))
            lines.append(f"{icon} {label}（{len(items)}）")
            for b in items:
                lines.append(f"  · {b.name}  `{b.bot_id}`")
                if getattr(b, "description", ""):
                    lines.append(f"      {b.description}")
            lines.append("")
        lines.append("发「帮助 <机器人ID>」看它的完整指令，或「帮助 <关键词>」直接搜。")
        return "\n".join(lines)

    def _compact(self) -> str:
        groups = self._group()
        lines = ["🧭 功能清单"]
        for pf in ("wechat", "telegram", "feishu", "core"):
            items = groups.get(pf) or []
            if not items:
                continue
            icon, label = PLATFORM_LABEL.get(pf, ("·", pf))
            lines.append(f"\n{icon} {label}")
            for b in items:
                lines.append(f"  {b.name}：{b.description}")
        return "\n".join(lines)

    # ------------------------------------------------------------ 检索
    def _lookup(self, key: str) -> str:
        bots = self._bots()
        # 先按 bot_id 精确匹配
        for b in bots:
            if b.bot_id == key:
                return f"{b.name}（{b.bot_id}）\n\n{b.help_text}"
        low = key.lower()
        hits = [b for b in bots
                if b.bot_id != self.bot_id
                and (low in b.bot_id.lower()
                     or low in (b.name or "").lower()
                     or low in (b.description or "").lower()
                     or low in (b.help_text or "").lower())]
        if not hits:
            return f"没有找到和「{key}」相关的机器人。发「帮助」看全部能力。"
        if len(hits) == 1:
            b = hits[0]
            return f"{b.name}（{b.bot_id}）\n\n{b.help_text}"
        lines = [f"🧭 与「{key}」相关（{len(hits)} 个）："]
        for b in hits[:12]:
            lines.append(f"  · {b.name} `{b.bot_id}`：{b.description}")
        lines.append("\n发「帮助 <机器人ID>」看具体指令。")
        return "\n".join(lines)
