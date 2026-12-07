"""tg-keyword-radar：关键词雷达。

订阅关键词，扫描已收录的全部记录（收藏、资源、笔记），命中即汇总。
适合盯「漏洞 / 招聘 / 二手 / 特定技术栈」这类你关心但不想天天翻的消息。
"""
from datetime import date

from core.utils import truncate
from .tg_base import TgBot


class TgKeywordRadar(TgBot):
    bot_id = "tg-keyword-radar"
    name = "关键词雷达"
    description = "订阅关键词，扫描全库记录并汇总命中内容"
    help_text = (
        "📡 关键词雷达：\n"
        "· 关键词 加 漏洞                 订阅一个词\n"
        "· 关键词 删 漏洞                 取消订阅\n"
        "· 关键词 列表                    当前订阅的词\n"
        "· 雷达 [条数]                    扫描最近 N 条记录（默认 300）\n"
        "· 雷达 全部                      扫描全部记录\n"
        "命中的记录会带上所属机器人和摘要。"
    )
    commands = [
        ("radar", "扫描关键词命中"),
        ("keywords", "查看订阅的关键词"),
    ]

    def handle(self, msg):
        text = (msg.text or "").strip()
        low = text.lower()

        arg = self.cmd_arg(text, "/keywords")
        if arg is not None:
            return [self._keyword(arg)]
        if text.startswith("关键词"):
            return [self._keyword(text[3:].strip())]
        arg = self.cmd_arg(text, "/radar")
        if arg is not None:
            return [self._radar_reply(arg)
                    ]
        if text.startswith("雷达"):
            return [self._radar_reply(text[2:].strip())]
        if self.is_help(text):
            return [self._help_reply()]
        return [self.reply_text("未识别指令。\n" + self.help_text)]

    # ------------------------------------------------------------ 带键盘的回复
    def _help_reply(self):
        cmds = self.set_my_commands()
        menu = "  ".join(f"/{c['command']}" for c in cmds) if cmds else "（无）"
        kb = self.kb()
        kb.row("📡 扫描雷达", {"action": "radar"})
        kb.row("📋 关键词列表", {"action": "keywords"})
        return self.reply_kb(f"{self.help_text}\n\n命令菜单：{menu}", kb)

    def _radar_reply(self, arg: str):
        limit = 100000 if "全部" in (arg or "") else 300
        text = self._scan(limit)
        kb = self.kb()
        kb.row("📡 再扫一次", {"action": "radar"})
        kb.row("📋 关键词列表", {"action": "keywords"})
        return self.reply_kb(text, kb)

    # ------------------------------------------------------------ 卡片回调
    def handle_callback(self, cb: dict, user_name: str = "用户"):
        action = cb.get("action") or ""
        args = cb.get("args") or []
        if action == "radar":
            return [self._radar_reply("")]
        if action == "keywords":
            return [self._keyword("列表")]
        return [self.reply_text("未知操作。")]

    # ------------------------------------------------------------ 关键词管理
    def _keywords(self) -> list[dict]:
        return self.db.find_records(self.bot_id, "keyword", limit=200)

    def _keyword(self, arg: str):
        parts = arg.split()
        if not parts or parts[0] in ("列表", "list"):
            return self.reply_text(self._list_keywords())
        action = parts[0]
        word = " ".join(parts[1:]).strip()
        if not word:
            return self.reply_text("用法：关键词 加 漏洞 ｜ 关键词 删 漏洞")
        exists = [r for r in self._keywords() if r["data"].get("word") == word]
        if action in ("加", "add", "订阅"):
            if exists:
                return self.reply_text(f"「{word}」已经在雷达里了。")
            self.db.add_record(self.bot_id, "keyword", {
                "word": word, "created": date.today().isoformat(), "hits": 0,
            })
            kb = self.kb()
            kb.row("📡 扫描雷达", {"action": "radar"}, style="primary")
            kb.row("📋 关键词列表", {"action": "keywords"})
            return self.reply_kb(f"📡 已订阅关键词「{word}」。点「扫描雷达」看看历史记录里有没有。", kb)
        if action in ("删", "del", "取消", "退订"):
            if not exists:
                return self.reply_text(f"没有订阅「{word}」。")
            self.db.delete_record(exists[0]["id"])
            return self.reply_text(f"🗑 已取消关键词「{word}」")
        return self.reply_text("用法：关键词 加 漏洞 ｜ 关键词 删 漏洞 ｜ 关键词 列表")

    def _list_keywords(self) -> str:
        rows = self._keywords()
        if not rows:
            return "雷达里还没有关键词。发「关键词 加 漏洞」订阅第一个。"
        lines = [f"📡 已订阅（{len(rows)}）："]
        for r in rows:
            d = r["data"]
            hits = d.get("hits") or 0
            lines.append(f"  · {d['word']}" + (f"（历史命中 {hits}）" if hits else ""))
        return "\n".join(lines)

    # ------------------------------------------------------------ 扫描
    def _scan(self, limit: int) -> str:
        kws = [r for r in self._keywords()]
        if not kws:
            return "还没订阅关键词。先发「关键词 加 漏洞」。"
        rows = self.db.find_records(None, None, limit=limit)
        # 排除雷达自己的关键词记录，否则「漏洞」会命中「订阅了词『漏洞』」这条
        rows = [r for r in rows if r.get("bot") != self.bot_id]
        matched: list[tuple[str, dict, str]] = []
        for r in rows:
            haystack = (r.get("raw_text") or "").lower()
            if not haystack:
                continue
            for k in kws:
                word = k["data"]["word"]
                if word.lower() in haystack:
                    matched.append((word, r, haystack))
                    break
        if not matched:
            return f"📡 扫了 {len(rows)} 条记录，没有命中「{'、'.join(k['data']['word'] for k in kws)}」。"
        # 更新命中计数
        counts: dict[str, int] = {}
        for word, _, _ in matched:
            counts[word] = counts.get(word, 0) + 1
        for k in kws:
            word = k["data"]["word"]
            if word in counts:
                self.db.update_record(k["id"], {"hits": int(k["data"].get("hits") or 0) + counts[word]})
        lines = [f"📡 扫描 {len(rows)} 条，命中 {len(matched)} 条："]
        by_word: dict[str, list] = {}
        for word, r, _ in matched:
            by_word.setdefault(word, []).append(r)
        for word, items in sorted(by_word.items(), key=lambda x: -len(x[1])):
            lines.append(f"\n【{word}】{len(items)} 条")
            for r in items[:5]:
                snippet = truncate((r.get("raw_text") or "").replace("\n", " "), 50)
                lines.append(f"  · [{r['bot']}] {snippet}")
            if len(items) > 5:
                lines.append(f"  …还有 {len(items) - 5} 条")
        return "\n".join(lines)

    def scheduled_jobs(self) -> list[dict]:
        return [{"id": "tg_radar_daily", "desc": "每天 09:30 扫描关键词命中"}]

    def scheduled(self, now=None) -> list:
        if not self._keywords():
            return []
        text = self._scan(200)
        if "没有命中" in text:
            return []
        return [self.reply_text(text)]
