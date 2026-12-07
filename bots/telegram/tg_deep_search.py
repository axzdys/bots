"""tg-deep-search：/s 指令 FTS5 全文检索已收集资源，支持标签过滤与片段高亮。"""
import re

from .tg_base import TgBot


def split_query(text: str) -> tuple[str, list[str]]:
    """从查询中拆出 tag:xxx / #xxx 标签过滤与剩余关键词。"""
    tags = []
    rest_parts = []
    for token in (text or "").split():
        m = re.match(r"^(?:tag:|#)(.+)$", token)
        if m:
            tags.append(m.group(1))
        else:
            rest_parts.append(token)
    return " ".join(rest_parts), tags


class TgDeepSearch(TgBot):
    bot_id = "tg-deep-search"
    name = "深度检索"
    description = "FTS5 全文检索 + 标签过滤 + 匹配片段"
    commands = [
        ("s", "全文检索已收藏的资源"),
        ("tags", "查看高频标签"),
        ("help", "查看指令说明"),
    ]
    help_text = (
        "🔎 深度检索：/s <关键词> [tag:标签|#标签]\n"
        "示例：/s 域名预警 tag:运维   /s sqlite 索引\n"
        "· /tags 高频标签列表"
    )

    def handle(self, msg):
        text = (msg.text or "").strip()
        low = text.lower()

        arg = self.cmd_arg(text, "/tags")
        if arg is not None or text.startswith("标签列表"):
            return [self._tags_reply()]

        # /s 与 /search 都支持，参数里可带 tag:xxx
        query = ""
        for c in ("/s", "/search"):
            arg = self.cmd_arg(text, c)
            if arg is not None:
                query = arg
                break
        if not query and text.startswith("搜索"):
            query = text[2:].strip()
        elif not query and text and not text.startswith("/"):
            query = text  # 直接发关键词也可搜
        if not query:
            return [self._help_reply()]

        if self.is_help(text):
            return [self._help_reply()]
        return [self._search_reply(query)]

    # ------------------------------------------------------------ 带键盘的回复
    def _help_reply(self):
        cmds = self.set_my_commands()
        menu = "  ".join(f"/{c['command']}" for c in cmds) if cmds else "（无）"
        kb = self.kb()
        kb.row("🏷️ 高频标签", {"action": "tags"})
        return self.reply_kb(f"{self.help_text}\n\n命令菜单：{menu}", kb)

    def _tags_reply(self):
        tags = self._popular_tags_list()
        if not tags:
            return self.reply_text("暂无标签数据。")
        lines = ["🏷️ 高频标签："]
        kb = self.kb()
        cells = []
        for t, c in tags[:8]:
            cells.append((f"#{t}×{c}", {"action": "search_tag", "tag": t}))
        # 一行放 2 个标签按钮
        for i in range(0, len(cells), 2):
            kb.row(*cells[i:i + 2])
        for t, c in tags:
            lines.append(f"  #{t} × {c}")
        return self.reply_kb("\n".join(lines), kb)

    def _search_reply(self, query: str):
        q, tags = split_query(query)
        rows = self._search_rows(q, tags)
        if not rows:
            return self.reply_text(f"🔍 未找到与「{q or tags}」相关的资源。试试其他关键词？")
        lines = [f"🔍 检索「{q}{' tag:' + ','.join(tags) if tags else ''}」共 {len(rows)} 条："]
        kb = self.kb()
        for i, r in enumerate(rows[:10], 1):
            d = r["data"]
            title = d.get("title") or d.get("name") or d.get("item") or "(记录)"
            tags_str = " ".join(f"#{t}" for t in (d.get("tags") or []))
            lines.append(f"{i}. 《{title}》{(' ' + tags_str) if tags_str else ''}")
            if r.get("highlight"):
                lines.append(f"   ↳ {r['highlight']}")
            # 每条结果挂一个「看详情」按钮
            kb.row(f"🔎 详情 {i}", {"action": "detail", "id": str(r["id"])})
        lines.append("点「详情」按钮查看完整内容。")
        return self.reply_kb("\n".join(lines), kb)

    # ------------------------------------------------------------ 卡片回调
    def handle_callback(self, cb: dict, user_name: str = "用户"):
        action = cb.get("action") or ""
        args = cb.get("args") or []
        if action == "tags":
            return [self._tags_reply()]
        if action == "search_tag":
            tag = args[0] if args else ""
            return [self._search_reply(f"tag:{tag}")]
        if action == "detail":
            rid = args[0] if args else ""
            row = self.db.get_record(int(rid)) if rid.isdigit() else None
            if not row:
                return [self.reply_text("记录不存在。")]
            d = row["data"]
            title = d.get("title") or d.get("name") or d.get("item") or "(记录)"
            url = d.get("url") or ""
            tags = " ".join(f"#{t}" for t in (d.get("tags") or []))
            kb = self.kb()
            if url:
                kb.row("🔗 打开链接", {"action": "noop"}, url=url)
            kb.row("🔍 继续搜索", {"action": "tags"})
            return self.reply_kb(
                f"📄 《{title}》\n\n{d.get('summary') or '(无摘要)'}\n\n标签：{tags or '-'}\n"
                f"链接：{url or '-'}",
                kb,
            )
        return [self.reply_text("未知操作。")]

    def search(self, query: str) -> str:
        q, tags = split_query(query)
        if not q and tags:
            rows = self.db.find_records(bot="tg-omni-collector", type="resource", limit=200)
            rows = [r for r in rows if set(r["data"].get("tags", [])) & set(tags)]
            return self._format([], tags, fallback=rows, q=q)
        # 跨机器人检索（收集器 + 其他业务记录）
        rows = self.db.search_records(None, q, limit=40)
        if tags:
            rows = [r for r in rows if set(r["data"].get("tags", [])) & set(tags)]
        if not rows and tags:
            return self.search(" ".join(tags)) if not q else f"未找到匹配「{q}」且带标签 {tags} 的资源。"
        return self._format(rows, tags, q=q)

    def _search_rows(self, q: str, tags: list[str]) -> list[dict]:
        """执行检索：先按标签过滤，再按关键词全文检索。"""
        if not q and tags:
            rows = self.db.find_records(bot="tg-omni-collector", type="resource", limit=200)
            return [r for r in rows if set(r["data"].get("tags", [])) & set(tags)]
        rows = self.db.search_records(None, q, limit=40) if q else []
        if tags:
            rows = [r for r in rows if set(r["data"].get("tags", [])) & set(tags)]
        if not rows and tags and q:
            return self._search_rows("", tags)
        return rows

    def _popular_tags_list(self, limit: int = 15) -> list[tuple[str, int]]:
        """高频标签 -> [(标签, 次数)]。"""
        rows = self.db.find_records(bot="tg-omni-collector", type="resource", limit=1000)
        counter: dict = {}
        for r in rows:
            for t in r["data"].get("tags", []):
                counter[t] = counter.get(t, 0) + 1
        return sorted(counter.items(), key=lambda x: -x[1])[:limit]
