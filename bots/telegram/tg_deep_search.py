"""tg-deep-search：/s 指令 FTS5 全文检索已收集资源，支持标签过滤与片段高亮。"""
import re
from core.bus import BaseBot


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


class TgDeepSearch(BaseBot):
    bot_id = "tg-deep-search"
    name = "深度检索"
    platform = "telegram"
    description = "FTS5 全文检索 + 标签过滤 + 匹配片段"
    help_text = (
        "🔎 深度检索：/s <关键词> [tag:标签|#标签]\n"
        "示例：/s 域名预警 tag:运维   /s sqlite 索引\n"
        "· /tags 高频标签列表"
    )

    def handle(self, msg):
        text = (msg.text or "").strip()
        low = text.lower()
        if low in ("/help", "帮助", "/start"):
            return [self.reply_text(self.help_text)]
        if low.startswith("/tags") or text.startswith("标签列表"):
            return [self.reply_text(self._popular_tags())]
        query = ""
        if low.startswith("/s ") or low.startswith("/search "):
            query = text.split(" ", 1)[1].strip()
        elif text.startswith("搜索"):
            query = text[2:].strip()
        elif text:
            query = text  # 直接发关键词也可搜
        if not query:
            return [self.reply_text(self.help_text)]
        return [self.reply_text(self.search(query))]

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

    def _format(self, rows, tags, fallback=None, q="") -> str:
        if fallback is not None:
            rows = fallback[:10]
        if not rows:
            return f"🔍 未找到与「{q or tags}」相关的资源。试试其他关键词？"
        lines = [f"🔍 检索「{q}{' tag:' + ','.join(tags) if tags else ''}」共 {len(rows)} 条："]
        for i, r in enumerate(rows[:10], 1):
            d = r["data"]
            title = d.get("title") or d.get("name") or d.get("item") or "(记录)"
            tags_str = " ".join(f"#{t}" for t in (d.get("tags") or []))
            lines.append(f"{i}. 《{title}》{(' ' + tags_str) if tags_str else ''}")
            if r.get("highlight"):
                lines.append(f"   ↳ {r['highlight']}")
        lines.append("回复序号可获取详情（如：详情 2）")
        return "\n".join(lines)

    def _popular_tags(self, limit: int = 15) -> str:
        rows = self.db.find_records(bot="tg-omni-collector", type="resource", limit=1000)
        counter: dict = {}
        for r in rows:
            for t in r["data"].get("tags", []):
                counter[t] = counter.get(t, 0) + 1
        if not counter:
            return "暂无标签数据。"
        top = sorted(counter.items(), key=lambda x: -x[1])[:limit]
        return "🏷️ 高频标签：" + " ".join(f"#{t}×{c}" for t, c in top)
