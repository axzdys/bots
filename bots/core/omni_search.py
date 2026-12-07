"""core-omni-search：全局搜索。

跨全部机器人、全部记录类型做 FTS5 检索（CJK 双字切分 + LIKE 兜底），
支持按机器人/类型过滤，结果按来源分组并带高亮片段。
"""
import re

from core.bus import BaseBot
from core.utils import truncate


class CoreOmniSearch(BaseBot):
    bot_id = "core-omni-search"
    name = "全局搜索"
    platform = "core"
    description = "跨所有模块搜索记录，按机器人/类型过滤并高亮"
    help_text = (
        "🔍 全局搜索：\n"
        "· 搜 域名                       全库检索\n"
        "· 搜 张三 bot=wx-social-crm     限定某个机器人\n"
        "· 搜 合同 type=record           限定记录类型\n"
        "· 搜索统计                      各模块收录量排行"
    )

    def handle(self, msg):
        text = (msg.text or "").strip()
        low = text.lower()
        if low in ("/help", "帮助", "/start"):
            return [self.reply_text(self.help_text)]
        if text.startswith("搜索统计") or low in ("/search/stats",):
            return [self.reply_text(self._stats())]
        if text.startswith("搜 ") or text.startswith("搜索 "):
            arg = text[2:].strip() if text.startswith("搜 ") else text[3:].strip()
            return [self.reply_text(self._search(arg))]
        return [self.reply_text("未识别指令。\n" + self.help_text)]

    def _search(self, arg: str) -> str:
        if not arg:
            return "用法：搜 域名"
        bot = None
        rtype = None
        m = re.search(r"\bbot=(\S+)", arg)
        if m:
            bot = m.group(1)
            arg = arg.replace(m.group(0), "").strip()
        m2 = re.search(r"\btype=(\S+)", arg)
        if m2:
            rtype = m2.group(1)
            arg = arg.replace(m2.group(0), "").strip()
        if not arg:
            return "搜索词不能为空。"
        rows = self.db.search_records(bot, arg, type=rtype, limit=40)
        if not rows:
            scope = f"（机器人 {bot}）" if bot else ""
            return f"🔍 没有找到和「{arg}」相关的记录{scope}。"
        by_bot: dict[str, list] = {}
        for r in rows:
            by_bot.setdefault(r["bot"], []).append(r)
        lines = [f"🔍 「{arg}」命中 {len(rows)} 条，来自 {len(by_bot)} 个模块："]
        names = {b.bot_id: b.name for b in (getattr(self, "bus", None).bots.values() if getattr(self, "bus", None) else [])}
        for bot_id, items in sorted(by_bot.items(), key=lambda x: -len(x[1])):
            lines.append(f"\n【{names.get(bot_id, bot_id)}】{len(items)} 条")
            for r in items[:4]:
                snippet = (r.get("highlight") or truncate(r.get("raw_text") or "", 60)).replace("\n", " ")
                lines.append(f"  #{r['id']} {snippet}")
            if len(items) > 4:
                lines.append(f"  …还有 {len(items) - 4} 条")
        return "\n".join(lines)

    def _stats(self) -> str:
        bus = getattr(self, "bus", None)
        bots = list(bus.bots.values()) if bus else []
        counts = []
        for b in bots:
            n = self.db.count_records(b.bot_id)
            if n:
                counts.append((b.name, b.bot_id, n))
        if not counts:
            return "还没有任何记录。"
        counts.sort(key=lambda x: -x[2])
        total = sum(c[2] for c in counts)
        lines = [f"📊 各模块收录量（共 {total} 条）"]
        for name, bot_id, n in counts[:15]:
            bar = "█" * min(20, n)
            lines.append(f"  {truncate(name, 12):<14} {bar} {n}")
        return "\n".join(lines)
